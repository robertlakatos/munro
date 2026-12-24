"""``cosmic_emulator_node``: the emulator core in the ROS 2 loop (T07; ADR-0001, ADR-0003).

The node loads the USD scene, its environment file and the tables once, then follows the simulation:

* ``/clock`` drives the work. Emulator steps and IMU samples run on fixed grids of simulation time
  (``cosmic_emulator.schedule``), so the output does not depend on how often the clock is published.
* ``/tf`` and ``/tf_static`` give each pod's pose ``map → <p>capsule_footprint`` at each grid time. Work
  waits until the transform for its time is available, so the recorded streams are reproducible.
* Every topic of spec section 5 is published for every pod, with the QoS of the spec table, and the
  fixed pod frames of spec section 3 are published on ``/tf_static``.

If the clock jumps back (simulation reset) the emulator restarts from scratch.
"""

from __future__ import annotations

import dataclasses
import logging
from collections import deque
from pathlib import Path
from typing import Any, Final

import rclpy
from geometry_msgs.msg import TransformStamped
from rclpy.clock import Clock, ClockType
from rclpy.duration import Duration
from rclpy.executors import ExternalShutdownException
from rclpy.logging import get_logger
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from rosgraph_msgs.msg import Clock as ClockMessage
from tf2_ros import Buffer, StaticTransformBroadcaster, TransformListener

from cosmic_core.frames import CAPSULE_FOOTPRINT, POD_FRAMES, ROOT_FRAME, prefixed
from cosmic_core.units import NS_PER_S, s_to_ns
from cosmic_emulator import records
from cosmic_emulator.backends import make_backend
from cosmic_emulator.emulator import Emulator
from cosmic_emulator.imu import ImuEmulator
from cosmic_emulator.loader import Inputs, build_emulator, load_inputs
from cosmic_emulator.poses import Pose
from cosmic_emulator.schedule import Schedule
from cosmic_emulator_node.convert import TOPIC_QOS, MessageTypes, imu_message, to_message

EXIT_ERROR: Final = 1
STEP: Final = "step"
IMU: Final = "imu"
CLOCK_DEPTH: Final = 100
#: /tf without loss while a step runs (the default keeps only the last 100 samples).
TF_QOS: Final = QoSProfile(
    history=HistoryPolicy.KEEP_ALL, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE
)
#: Wall-clock period of the retry of waiting work (the simulation clock may have stopped).
DRAIN_PERIOD_S: Final = 0.05
WAIT_WARNING_PERIOD_S: Final = 5.0
LOG_LEVELS: Final = {
    logging.DEBUG: "debug",
    logging.INFO: "info",
    logging.WARNING: "warning",
    logging.ERROR: "error",
    logging.CRITICAL: "fatal",
}


class _RosLogHandler(logging.Handler):
    """Forward the ``cosmic_emulator`` Python log (start-up parameters, warnings) to the ROS log."""

    def __init__(self, node: Node) -> None:
        super().__init__()
        self._logger = node.get_logger()

    def emit(self, record: logging.LogRecord) -> None:
        level = max((value for value in LOG_LEVELS if value <= record.levelno), default=logging.DEBUG)
        getattr(self._logger, LOG_LEVELS[level])(self.format(record))


def qos_profile(suffix: str) -> QoSProfile:
    """QoS of a topic suffix (spec section 5)."""
    reliable, depth = TOPIC_QOS[suffix]
    return QoSProfile(
        history=HistoryPolicy.KEEP_LAST,
        depth=depth,
        reliability=ReliabilityPolicy.RELIABLE if reliable else ReliabilityPolicy.BEST_EFFORT,
        durability=DurabilityPolicy.VOLATILE,
    )


class EmulatorNode(Node):
    """One emulator for every pod of the environment file."""

    def __init__(self) -> None:
        """Declare the parameters, load the inputs and create publishers and subscriptions."""
        super().__init__("cosmic_emulator")
        self._log_handler = _RosLogHandler(self)
        logging.getLogger("cosmic_emulator").addHandler(self._log_handler)
        logging.getLogger("cosmic_emulator").setLevel(logging.INFO)
        scene = str(self.declare_parameter("scene", "").value)
        if not scene:
            raise ValueError("parameter 'scene' (USD scene file) is required")
        environment_file = str(self.declare_parameter("environment_file", "").value)
        tables_root = str(self.declare_parameter("tables_root", "").value)
        pod_asset = str(self.declare_parameter("pod_asset", "").value)
        use_pod_geometry = bool(self.declare_parameter("use_pod_geometry", True).value)
        wanted = str(self.declare_parameter("capsule_ids", "").value)
        step_ns = s_to_ns(float(self.declare_parameter("step_period_s", 0.1).value))
        imu_ns = s_to_ns(float(self.declare_parameter("imu_period_s", 0.01).value))
        tf_cache_s = float(self.declare_parameter("tf_cache_s", 60.0).value)
        publish_pod_frames = bool(self.declare_parameter("publish_pod_frames", True).value)
        backend = str(self.declare_parameter("backend", "reference").value)
        warp_device = str(self.declare_parameter("warp_device", "auto").value)
        warp_rng = str(self.declare_parameter("warp_rng", "host").value)

        inputs = load_inputs(
            Path(scene),
            config_path=Path(environment_file) if environment_file else None,
            tables_root=Path(tables_root) if tables_root else Path(),
            pod_asset=Path(pod_asset) if pod_asset else None,
            use_pod_geometry=use_pod_geometry,
        )
        self._inputs = _select_capsules(inputs, [part.strip() for part in wanted.split(",") if part.strip()])
        self.capsule_ids = self._inputs.config.capsule_ids
        self._backend = make_backend(backend, device=warp_device, rng=warp_rng)
        self.emulator: Emulator = build_emulator(self._inputs, self._backend)
        self._types = MessageTypes.from_ros()
        self._topic_publishers: dict[str, Any] = {}
        for capsule_id in self.capsule_ids:
            for suffix in records.TOPIC_SUFFIXES:
                name = records.topic(capsule_id, suffix)
                self._topic_publishers[name] = self.create_publisher(
                    self._types.type_of(suffix), name, qos_profile(suffix)
                )
        self._imus = {capsule_id: ImuEmulator(capsule_id) for capsule_id in self.capsule_ids}
        self._schedule = Schedule({STEP: step_ns, IMU: imu_ns})
        self._pending: deque[tuple[int, str]] = deque()
        self._last_clock_ns: int | None = None
        self._tf_buffer = Buffer(cache_time=Duration(seconds=tf_cache_s))
        # Every pose sample must reach the buffer: a lost sample makes tf2 interpolate between its
        # neighbours, and the run would no longer be reproducible (QUESTIONS.md Q37).
        self._tf_listener = TransformListener(self._tf_buffer, self, qos=TF_QOS)
        if publish_pod_frames:
            self._static_broadcaster = StaticTransformBroadcaster(self)
            self._static_broadcaster.sendTransform(self._pod_frames())
        self.create_subscription(
            ClockMessage,
            "/clock",
            self._on_clock,
            QoSProfile(history=HistoryPolicy.KEEP_LAST, depth=CLOCK_DEPTH, reliability=ReliabilityPolicy.BEST_EFFORT),
        )
        self.create_timer(DRAIN_PERIOD_S, self._drain, clock=Clock(clock_type=ClockType.STEADY_TIME))
        self._waiting_since: Time | None = None
        self.get_logger().info(
            f"emulating pods {list(self.capsule_ids)} in {scene}; steps every {step_ns / NS_PER_S} s, "
            f"IMU every {imu_ns / NS_PER_S} s of simulation time"
        )

    # QUESTION(Q38): the emulator publishes the fixed pod frames on /tf_static.
    def _pod_frames(self) -> list[TransformStamped]:
        transforms = []
        for capsule_id in self.capsule_ids:
            for frame, definition in POD_FRAMES.items():
                if definition.translation_m is None:
                    continue
                transform = TransformStamped()
                transform.header.frame_id = prefixed(definition.parent, capsule_id)
                transform.child_frame_id = prefixed(frame, capsule_id)
                x, y, z = definition.translation_m
                transform.transform.translation.x = x
                transform.transform.translation.y = y
                transform.transform.translation.z = z
                transform.transform.rotation.w = 1.0
                transforms.append(transform)
        return transforms

    def _on_clock(self, message: Any) -> None:
        now_ns = message.clock.sec * NS_PER_S + message.clock.nanosec
        if self._last_clock_ns is not None and now_ns < self._last_clock_ns:
            self.get_logger().warning(
                f"simulation clock jumped back from {self._last_clock_ns} ns to {now_ns} ns: restarting the emulator"
            )
            self._restart()
        self._last_clock_ns = now_ns
        self._pending.extend(self._schedule.due(now_ns))
        self._drain()

    def _restart(self) -> None:
        self.emulator = build_emulator(self._inputs, self._backend)
        self._schedule.reset()
        self._pending.clear()
        self._tf_buffer.clear()
        for imu in self._imus.values():
            imu.reset()

    def _poses_at(self, time_ns: int) -> dict[str, Pose] | None:
        when = Time(nanoseconds=time_ns, clock_type=ClockType.ROS_TIME)
        poses = {}
        for capsule_id in self.capsule_ids:
            frame = prefixed(CAPSULE_FOOTPRINT, capsule_id)
            if not self._tf_buffer.can_transform(ROOT_FRAME, frame, when):
                self._warn_waiting(frame, time_ns)
                return None
            transform = self._tf_buffer.lookup_transform(ROOT_FRAME, frame, when).transform
            translation, rotation = transform.translation, transform.rotation
            poses[capsule_id] = Pose(
                (translation.x, translation.y, translation.z), (rotation.x, rotation.y, rotation.z, rotation.w)
            )
        self._waiting_since = None
        return poses

    def _warn_waiting(self, frame: str, time_ns: int) -> None:
        steady = Clock(clock_type=ClockType.STEADY_TIME).now()
        if self._waiting_since is None:
            self._waiting_since = steady
        elif (steady - self._waiting_since).nanoseconds > s_to_ns(WAIT_WARNING_PERIOD_S):
            self.get_logger().warning(
                f"waiting for the transform {ROOT_FRAME} -> {frame} at {time_ns / NS_PER_S:.3f} s "
                f"({len(self._pending)} pending steps)"
            )
            self._waiting_since = steady

    def _drain(self) -> None:
        while self._pending:
            time_ns, kind = self._pending[0]
            poses = self._poses_at(time_ns)
            if poses is None:
                return
            self._pending.popleft()
            if kind == STEP:
                for message in self.emulator.step(time_ns, poses):
                    self._topic_publishers[message.topic].publish(to_message(self._types, message.record))
            else:
                for capsule_id, pose in poses.items():
                    sample = self._imus[capsule_id].sample(time_ns, pose)
                    self._topic_publishers[records.topic(capsule_id, records.IMU)].publish(
                        imu_message(self._types, sample)
                    )

    def destroy_node(self) -> None:
        """Detach the log handler and destroy the node."""
        logging.getLogger("cosmic_emulator").removeHandler(self._log_handler)
        super().destroy_node()


def _select_capsules(inputs: Inputs, wanted: list[str]) -> Inputs:
    """Keep only the wanted pods of the environment file (all if ``wanted`` is empty)."""
    if not wanted:
        return inputs
    unknown = sorted(set(wanted) - set(inputs.config.capsule_ids))
    if unknown:
        raise ValueError(f"capsule_ids {unknown} are not in the environment file {inputs.config_path}")
    capsules = tuple(capsule for capsule in inputs.config.capsules if capsule.capsule_id in wanted)
    return dataclasses.replace(inputs, config=dataclasses.replace(inputs.config, capsules=capsules))


def main(args: list[str] | None = None) -> None:
    """Run the node until shutdown; exit with status 1 if the inputs cannot be loaded."""
    rclpy.init(args=args)
    node = None
    try:
        node = EmulatorNode()
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except (ValueError, OSError, ImportError) as error:
        get_logger("cosmic_emulator").fatal(f"cannot start: {error}")
        raise SystemExit(EXIT_ERROR) from error
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
