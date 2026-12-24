"""``pose_player``: publishes ``/clock`` and the pod poses of a scenario (spec section 3, ADR-0003).

The player is the simulation clock of a run without Isaac Sim. It runs on wall time and does not use
simulation time itself. Its phases are:

1. **Waiting:** static pods go out once on ``/tf_static``. The player then waits, so that the emulator
   and a recorder see the run from simulation time 0:
   - until every topic in ``wait_for_topics`` has a publisher (the emulator creates its publishers only
     after loading the scene, which can take seconds);
   - until every node in ``wait_for_nodes`` subscribes to ``/clock`` (the emulator);
   - until every node in ``wait_for_subscribers`` subscribes to every ``wait_for_topics`` topic (a recorder);
   - then a further ``start_delay_s`` of wall time.
2. **Running:** every ``clock_period_s / real_time_factor`` of wall time it advances simulation time by
   ``clock_period_s``. It publishes the dynamic pods on ``/tf`` with that stamp, then ``/clock``.
   Simulation times are multiples of the period, so they do not depend on timer jitter.
   With ``plan`` instead of ``scenario`` the player animates a ``cosmic-plan`` campaign (T08): pods are
   carried, placed, measure for ``plan_measure_s`` per round, and are collected at the end.
3. **Lingering:** after ``duration_s`` (0: never) it stops the clock. It waits ``linger_s`` so that
   subscribers can catch up, then exits; launch files shut the run down when it does.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import rclpy
from geometry_msgs.msg import TransformStamped
from rclpy.executors import ExternalShutdownException
from rclpy.logging import get_logger
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from rosgraph_msgs.msg import Clock
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster

from cosmic_core.frames import CAPSULE_FOOTPRINT, ROOT_FRAME, prefixed
from cosmic_core.units import NS_PER_S, s_to_ns
from cosmic_emulator.poses import Pose
from cosmic_emulator.scenario import Scenario, ScenarioError, load_scenario, scenario_from_document

EXIT_ERROR: Final = 1
CLOCK_DEPTH: Final = 10
WAIT_LOG_PERIOD_S: Final = 5.0
SPIN_TIMEOUT_S: Final = 0.1


def plan_scenario(path: Path, *, measure_s: float, time_scale: float) -> Scenario:
    """The campaign of a ``cosmic-plan`` file as a scenario (T08): carried, placed, measuring, collected."""
    from cosmic_planner.campaign import scenario_document  # noqa: PLC0415 - only needed for plans
    from cosmic_planner.plan_io import read_plan  # noqa: PLC0415

    return scenario_from_document(scenario_document(read_plan(path), measure_s=measure_s, time_scale=time_scale))


def _names(text: str) -> set[str]:
    return {name.strip() for name in text.split(",") if name.strip()}


def transform(capsule_id: str, pose: Pose, stamp_ns: int) -> TransformStamped:
    """``map → <p>capsule_footprint`` as a stamped transform."""
    message = TransformStamped()
    message.header.stamp.sec = stamp_ns // NS_PER_S
    message.header.stamp.nanosec = stamp_ns % NS_PER_S
    message.header.frame_id = ROOT_FRAME
    message.child_frame_id = prefixed(CAPSULE_FOOTPRINT, capsule_id)
    x, y, z = pose.translation_m
    qx, qy, qz, qw = pose.rotation_xyzw
    message.transform.translation.x, message.transform.translation.y, message.transform.translation.z = x, y, z
    rotation = message.transform.rotation
    rotation.x, rotation.y, rotation.z, rotation.w = qx, qy, qz, qw
    return message


class PosePlayer(Node):
    """Plays one scenario."""

    def __init__(self) -> None:
        """Declare the parameters, read the scenario and start the timer."""
        super().__init__("cosmic_pose_player")
        scenario_path = str(self.declare_parameter("scenario", "").value)
        plan_path = str(self.declare_parameter("plan", "").value)
        measure_s = float(self.declare_parameter("plan_measure_s", 20.0).value)
        time_scale = float(self.declare_parameter("plan_time_scale", 0.05).value)
        if plan_path:
            self.scenario: Scenario = plan_scenario(Path(plan_path), measure_s=measure_s, time_scale=time_scale)
            scenario_path = plan_path
        elif scenario_path:
            self.scenario = load_scenario(Path(scenario_path))
        else:
            raise ScenarioError("parameter 'scenario' (YAML file) or 'plan' (cosmic-plan output) is required")
        duration_s = float(self.declare_parameter("duration_s", -1.0).value)
        self.duration_ns = self.scenario.duration_ns if duration_s < 0.0 else (s_to_ns(duration_s) or None)
        real_time_factor = float(self.declare_parameter("real_time_factor", 1.0).value)
        if real_time_factor <= 0.0:
            raise ValueError("real_time_factor must be > 0")
        self.wait_for_nodes = _names(str(self.declare_parameter("wait_for_nodes", "").value))
        self.wait_for_topics = _names(str(self.declare_parameter("wait_for_topics", "").value))
        self.wait_for_subscribers = _names(str(self.declare_parameter("wait_for_subscribers", "").value))
        self.start_delay_ns = s_to_ns(float(self.declare_parameter("start_delay_s", 1.0).value))
        self.linger_ns = s_to_ns(float(self.declare_parameter("linger_s", 2.0).value))

        clock_qos = QoSProfile(
            history=HistoryPolicy.KEEP_LAST, depth=CLOCK_DEPTH, reliability=ReliabilityPolicy.RELIABLE
        )
        self.clock_publisher = self.create_publisher(Clock, "/clock", clock_qos)
        # Keep every sample until the emulator has it: a slow emulator then slows the player down
        # instead of losing poses (QUESTIONS.md Q37).
        self.tf_broadcaster = TransformBroadcaster(
            self, qos=QoSProfile(history=HistoryPolicy.KEEP_ALL, reliability=ReliabilityPolicy.RELIABLE)
        )
        self.static_broadcaster = StaticTransformBroadcaster(self)
        static = [
            transform(capsule_id, script.trajectory.at(0), 0)
            for capsule_id, script in self.scenario.capsules.items()
            if script.static
        ]
        if static:
            self.static_broadcaster.sendTransform(static)
        scripts = self.scenario.capsules
        self.dynamic = {capsule_id: script for capsule_id, script in scripts.items() if not script.static}
        self.step = 0
        self.done = False
        self._ready_at_ns: int | None = None
        self._stopped_at_ns: int | None = None
        self._last_wait_log_ns = self._wall_ns()
        self.create_timer(self.scenario.clock_period_ns / NS_PER_S / real_time_factor, self._tick)
        self.get_logger().info(
            f"scenario {scenario_path}: pods {sorted(self.scenario.capsules)}, clock every "
            f"{self.scenario.clock_period_ns / NS_PER_S} s, duration "
            f"{'unlimited' if self.duration_ns is None else f'{self.duration_ns / NS_PER_S} s'}"
        )

    def _wall_ns(self) -> int:
        return self.get_clock().now().nanoseconds

    def _ready(self) -> bool:
        present = {info.node_name for info in self.get_subscriptions_info_by_topic("/clock")}
        missing = [f"node {name} on /clock" for name in sorted(self.wait_for_nodes - present)]
        for topic in sorted(self.wait_for_topics):
            if not self.count_publishers(topic):
                missing.append(f"publisher of {topic}")
            subscribers = {info.node_name for info in self.get_subscriptions_info_by_topic(topic)}
            missing += [f"node {name} on {topic}" for name in sorted(self.wait_for_subscribers - subscribers)]
        if missing and self._wall_ns() - self._last_wait_log_ns > s_to_ns(WAIT_LOG_PERIOD_S):
            self.get_logger().info(f"waiting for {', '.join(missing)}")
            self._last_wait_log_ns = self._wall_ns()
        return not missing

    def _tick(self) -> None:
        if self._stopped_at_ns is not None:
            if self._wall_ns() - self._stopped_at_ns >= self.linger_ns:
                self.done = True
            return
        if self._ready_at_ns is None:
            if self._ready():
                self._ready_at_ns = self._wall_ns()
            return
        if self._wall_ns() - self._ready_at_ns < self.start_delay_ns:
            return
        stamp_ns = self.step * self.scenario.clock_period_ns
        if self.dynamic:
            self.tf_broadcaster.sendTransform(
                [
                    transform(capsule_id, script.trajectory.at(stamp_ns), stamp_ns)
                    for capsule_id, script in self.dynamic.items()
                ]
            )
        clock = Clock()
        clock.clock.sec = stamp_ns // NS_PER_S
        clock.clock.nanosec = stamp_ns % NS_PER_S
        self.clock_publisher.publish(clock)
        self.step += 1
        if self.duration_ns is not None and stamp_ns >= self.duration_ns:
            self.get_logger().info(f"scenario finished at {stamp_ns / NS_PER_S} s of simulation time")
            self._stopped_at_ns = self._wall_ns()


def main(args: list[str] | None = None) -> None:
    """Play the scenario until it ends or the node is shut down."""
    rclpy.init(args=args)
    node = None
    try:
        node = PosePlayer()
        while rclpy.ok() and not node.done:
            rclpy.spin_once(node, timeout_sec=SPIN_TIMEOUT_S)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except (ValueError, OSError) as error:
        get_logger("cosmic_pose_player").fatal(f"cannot start: {error}")
        raise SystemExit(EXIT_ERROR) from error
    finally:
        if node is not None:
            node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
