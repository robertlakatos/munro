"""``cosmic_viewer``: heat maps, summaries and the neutron trail of every pod (T12).

The node reads only what onboard software would read (CLAUDE.md section 5 rule 8): the raw muon events
and the housekeeping of every pod, and the pod poses ``map → <p>capsule_footprint`` from ``/tf``. It does
not subscribe to ``*/cosmic/sim/truth/*``. The analysis is ``cosmic_analysis.viewer``; this module only
moves messages. Every ``publish_period_s`` of wall-clock time it publishes, per pod, the transmission
heat map of the current measurement position and its summary, and the neutron trail of all pods.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import Any, Final

import rclpy
from cosmic_sensor_msgs.msg import DetectorHousekeeping, MuonEvent
from rclpy.clock import Clock, ClockType
from rclpy.executors import ExternalShutdownException
from rclpy.logging import get_logger
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener

from cosmic_analysis.session import PlanarPose
from cosmic_analysis.viewer import (
    DEFAULT_CELL_PX,
    DEFAULT_MIN_EXPECTED,
    Viewer,
    environment_file_of,
    load_expectation,
    yaw_rad,
)
from cosmic_core.frames import CAPSULE_FOOTPRINT, ROOT_FRAME, prefixed
from cosmic_emulator import records
from cosmic_viewer.convert import (
    NEUTRON_TRAIL_TOPIC,
    SUMMARY,
    TRANSMISSION,
    MessageTypes,
    hits,
    image_message,
    stamp_ns,
    summary_message,
    trail_message,
    viewer_topic,
)

EXIT_ERROR: Final = 1
#: QoS of the subscribed raw topics: that of spec section 5 (reliable, keep last).
RAW_DEPTH: Final = {records.MUON_EVENTS: 1000, records.HOUSEKEEPING: 10}
#: Viewer outputs: the latest state matters; transient local lets a late Foxglove client see it at once.
OUTPUT_QOS: Final = QoSProfile(
    history=HistoryPolicy.KEEP_LAST,
    depth=1,
    reliability=ReliabilityPolicy.RELIABLE,
    durability=DurabilityPolicy.TRANSIENT_LOCAL,
)


def _raw_qos(suffix: str) -> QoSProfile:
    return QoSProfile(
        history=HistoryPolicy.KEEP_LAST,
        depth=RAW_DEPTH[suffix],
        reliability=ReliabilityPolicy.RELIABLE,
        durability=DurabilityPolicy.VOLATILE,
    )


class ViewerNode(Node):
    """One viewer for the pods named by the ``capsule_ids`` parameter."""

    def __init__(self) -> None:
        """Declare the parameters, compute the open-sky expectation and create the topics."""
        super().__init__("cosmic_viewer")
        wanted = str(self.declare_parameter("capsule_ids", "").value)
        capsule_ids = [part.strip() for part in wanted.split(",") if part.strip()]
        if not capsule_ids:
            raise ValueError("parameter 'capsule_ids' (comma-separated pods) is required")
        scene = str(self.declare_parameter("scene", "").value)
        environment_file = str(self.declare_parameter("environment_file", "").value)
        tables_root = str(self.declare_parameter("tables_root", "").value)
        min_expected = float(self.declare_parameter("min_expected", DEFAULT_MIN_EXPECTED).value)
        cell_px = int(self.declare_parameter("cell_px", DEFAULT_CELL_PX).value)
        publish_period_s = float(self.declare_parameter("publish_period_s", 1.0).value)
        if environment_file:
            config = Path(environment_file)
        elif scene:
            config = environment_file_of(Path(scene))
        else:
            raise ValueError("parameter 'environment_file' or 'scene' is required (open-sky expectation)")
        expected = load_expectation(config, Path(tables_root) if tables_root else Path())
        self.viewer = Viewer(capsule_ids, expected, min_expected=min_expected, cell_px=cell_px)
        self._types = MessageTypes.from_ros()
        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, self)
        self._image_publishers: dict[str, Any] = {}
        self._summary_publishers: dict[str, Any] = {}
        for capsule_id in capsule_ids:
            self.create_subscription(
                MuonEvent,
                records.topic(capsule_id, records.MUON_EVENTS),
                partial(self._on_event, capsule_id),
                _raw_qos(records.MUON_EVENTS),
            )
            self.create_subscription(
                DetectorHousekeeping,
                records.topic(capsule_id, records.HOUSEKEEPING),
                partial(self._on_housekeeping, capsule_id),
                _raw_qos(records.HOUSEKEEPING),
            )
            self._image_publishers[capsule_id] = self.create_publisher(
                self._types.Image, viewer_topic(capsule_id, TRANSMISSION), OUTPUT_QOS
            )
            self._summary_publishers[capsule_id] = self.create_publisher(
                self._types.String, viewer_topic(capsule_id, SUMMARY), OUTPUT_QOS
            )
        self._trail_publisher = self.create_publisher(self._types.MarkerArray, NEUTRON_TRAIL_TOPIC, OUTPUT_QOS)
        self._last_stamp_ns = 0
        # Wall-clock period: the viewer refreshes at a steady pace whatever the simulation speed.
        self.create_timer(publish_period_s, self._publish, clock=Clock(clock_type=ClockType.STEADY_TIME))
        self.get_logger().info(
            f"viewing pods {capsule_ids}; open-sky expectation from {config} "
            f"({float(expected.sum()):.3f} Hz of telescope events)"
        )

    # QUESTION(Q50): the latest pose at each housekeeping message and refresh, not at each event stamp.
    def _update_pose(self, capsule_id: str) -> None:
        """Latest pose of a pod from /tf; a new measurement position restarts its histogram."""
        frame = prefixed(CAPSULE_FOOTPRINT, capsule_id)
        try:
            transform = self._tf_buffer.lookup_transform(ROOT_FRAME, frame, Time()).transform
        except TransformException:
            return
        t, q = transform.translation, transform.rotation
        pose = PlanarPose(t.x, t.y, t.z, yaw_rad((q.x, q.y, q.z, q.w)))
        if self.viewer.on_pose(capsule_id, pose):
            self.get_logger().info(
                f"{capsule_id or 'pod'}: measurement position {self.viewer.sessions[capsule_id].positions} "
                f"at ({t.x:.2f}, {t.y:.2f}) m"
            )

    def _on_event(self, capsule_id: str, message: Any) -> None:
        self.viewer.on_event(capsule_id, hits(message))
        self._last_stamp_ns = max(self._last_stamp_ns, stamp_ns(message.header))

    def _on_housekeeping(self, capsule_id: str, message: Any) -> None:
        self._update_pose(capsule_id)
        time_ns = stamp_ns(message.header)
        self.viewer.on_housekeeping(
            capsule_id, time_ns, float(message.time_acceleration), float(message.neutron_rate_hz)
        )
        self._last_stamp_ns = max(self._last_stamp_ns, time_ns)

    def _publish(self) -> None:
        for capsule_id in self.viewer.sessions:
            self._update_pose(capsule_id)
            frame = self.viewer.frame(capsule_id)
            self._image_publishers[capsule_id].publish(
                image_message(self._types, frame.image, self._last_stamp_ns, records.muon_frame(capsule_id))
            )
            self._summary_publishers[capsule_id].publish(summary_message(self._types, capsule_id, frame.summary))
        self._trail_publisher.publish(trail_message(self._types, self.viewer.trails(), self._last_stamp_ns))


def main(args: list[str] | None = None) -> None:
    """Run the node until shutdown; exit with status 1 if the inputs cannot be loaded."""
    rclpy.init(args=args)
    node = None
    try:
        node = ViewerNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except (ValueError, OSError, ImportError) as error:
        get_logger("cosmic_viewer").fatal(f"cannot start: {error}")
        raise SystemExit(EXIT_ERROR) from error
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
