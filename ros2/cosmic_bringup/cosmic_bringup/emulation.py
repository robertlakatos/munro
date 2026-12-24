"""The launch description shared by the ``emulate_*`` launch files.

Paths are resolved against ``munro_root``: the launch argument, else the environment variable
``MUNRO_ROOT``, else the current directory. The scene and the tables live in the repository (or the
Docker image), not in the ROS packages.
"""

from __future__ import annotations

import os
from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchContext, LaunchDescription
from launch.actions import DeclareLaunchArgument, EmitEvent, ExecuteProcess, OpaqueFunction, RegisterEventHandler
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from cosmic_emulator.records import all_topics
from cosmic_emulator.scenario import load_scenario
from cosmic_planner.plan_io import read_plan

EMULATOR_NODE = "cosmic_emulator"
VIEWER_NODE = "cosmic_viewer"
RECORDER_NODE = "rosbag2_recorder"
TRUE_VALUES = frozenset({"true", "1", "yes"})


def _argument(context: LaunchContext, name: str) -> str:
    return LaunchConfiguration(name).perform(context)


def _resolve(root: Path, value: str) -> str:
    path = Path(value)
    return str(path if path.is_absolute() else root / path)


def _setup(context: LaunchContext) -> list[object]:
    root = Path(_argument(context, "munro_root") or os.environ.get("MUNRO_ROOT", os.getcwd()))
    scenario = _argument(context, "scenario")
    if not Path(scenario).is_absolute():
        scenario = str(Path(get_package_share_directory("cosmic_pose_scripts")) / "scenarios" / scenario)
    record = _argument(context, "record").lower() in TRUE_VALUES
    plan = _argument(context, "plan")
    plan = _resolve(Path.cwd(), plan) if plan else ""
    capsule_ids = [part.strip() for part in _argument(context, "capsule_ids").split(",") if part.strip()]
    if not capsule_ids and plan:
        capsule_ids = list(read_plan(Path(plan)).capsules)
    elif not capsule_ids:
        capsule_ids = sorted(load_scenario(Path(scenario)).capsules)
    # The clock starts once the emulator has loaded the scene (its publishers exist), listens to /clock,
    # and, when recording, the recorder subscribes to every pod topic: nothing at t = 0 is lost (Q37).
    ready_topics = all_topics(capsule_ids)
    log_level = _argument(context, "log_level")
    viewer = _argument(context, "viewer").lower() in TRUE_VALUES
    foxglove = _argument(context, "foxglove").lower() in TRUE_VALUES
    environment_file = _resolve(root, value) if (value := _argument(context, "environment_file")) else ""
    emulator = Node(
        package="cosmic_emulator_node",
        executable="cosmic_emulator_node",
        name=EMULATOR_NODE,
        output="screen",
        arguments=["--ros-args", "--log-level", log_level],
        parameters=[
            {
                "use_sim_time": True,
                "scene": _resolve(root, _argument(context, "scene")),
                "environment_file": environment_file,
                "tables_root": _resolve(root, _argument(context, "tables_root")),
                "capsule_ids": ",".join(capsule_ids),
                "step_period_s": float(_argument(context, "step_period_s")),
                "backend": _argument(context, "backend"),
                "warp_device": _argument(context, "warp_device"),
                "warp_rng": _argument(context, "warp_rng"),
            }
        ],
    )
    player = Node(
        package="cosmic_pose_scripts",
        executable="pose_player",
        name="cosmic_pose_player",
        output="screen",
        arguments=["--ros-args", "--log-level", log_level],
        parameters=[
            {
                "scenario": scenario,
                "plan": plan,
                "plan_measure_s": float(_argument(context, "plan_measure_s")),
                "plan_time_scale": float(_argument(context, "plan_time_scale")),
                "duration_s": float(_argument(context, "duration_s")),
                "real_time_factor": float(_argument(context, "real_time_factor")),
                "wait_for_topics": ",".join(ready_topics),
                # The viewer subscribes to /clock too (use_sim_time): it misses nothing at t = 0.
                "wait_for_nodes": ",".join([EMULATOR_NODE, VIEWER_NODE] if viewer else [EMULATOR_NODE]),
                "wait_for_subscribers": RECORDER_NODE if record else "",
                "start_delay_s": float(_argument(context, "start_delay_s")),
                "linger_s": float(_argument(context, "linger_s")),
            }
        ],
    )
    actions: list[object] = [
        emulator,
        player,
        RegisterEventHandler(
            OnProcessExit(target_action=player, on_exit=[EmitEvent(event=Shutdown(reason="scenario finished"))])
        ),
        # Without the emulator the player would wait for its publishers forever.
        RegisterEventHandler(
            OnProcessExit(target_action=emulator, on_exit=[EmitEvent(event=Shutdown(reason="emulator exited"))])
        ),
    ]
    if viewer:
        viewer_node = Node(
            package="cosmic_viewer",
            executable="cosmic_viewer",
            name=VIEWER_NODE,
            output="screen",
            arguments=["--ros-args", "--log-level", log_level],
            parameters=[
                {
                    "use_sim_time": True,
                    "scene": _resolve(root, _argument(context, "scene")),
                    "environment_file": environment_file,
                    "tables_root": _resolve(root, _argument(context, "tables_root")),
                    "capsule_ids": ",".join(capsule_ids),
                }
            ],
        )
        # The player waits for the viewer on /clock: without it the run would never start.
        actions += [
            viewer_node,
            RegisterEventHandler(
                OnProcessExit(target_action=viewer_node, on_exit=[EmitEvent(event=Shutdown(reason="viewer exited"))])
            ),
        ]
    if foxglove:
        # Foxglove connects to ws://<host>:<foxglove_port> (docs/guides/viewer.md).
        actions.append(
            Node(
                package="foxglove_bridge",
                executable="foxglove_bridge",
                name="foxglove_bridge",
                output="screen",
                arguments=["--ros-args", "--log-level", log_level],
                parameters=[{"use_sim_time": True, "port": int(_argument(context, "foxglove_port"))}],
            )
        )
    if record:
        # Not --use-sim-time: with it rosbag2 subscribes only after the first non-zero /clock and loses the
        # first messages. Headers carry simulation time; the bag's log time is the wall-clock receive time.
        command = ["ros2", "bag", "record", "--storage", "mcap", "--all"]
        if bag := _argument(context, "bag"):
            command += ["--output", _resolve(Path.cwd(), bag)]
        actions.append(ExecuteProcess(cmd=command, output="screen", sigterm_timeout="10", sigkill_timeout="10"))
    return actions


def emulation_description(
    *, scene: str, scenario: str, duration_s: float = 0.0, viewer: bool = False, foxglove: bool = False
) -> LaunchDescription:
    """Return the launch description with the given defaults."""
    defaults = {
        "munro_root": ("", "repository root (default: $MUNRO_ROOT, else the current directory)"),
        "scene": (scene, "USD scene, relative to munro_root"),
        "environment_file": ("", "environment file instead of the scene's, relative to munro_root"),
        "tables_root": (".", "base of relative table paths such as tables/..., relative to munro_root (Q30)"),
        "scenario": (scenario, "pose scenario: a file of cosmic_pose_scripts/scenarios or an absolute path"),
        "plan": ("", "cosmic-plan file to animate instead of the scenario (T08)"),
        "plan_measure_s": ("20.0", "simulated measurement time per round of a plan"),
        "plan_time_scale": ("0.05", "simulated seconds per second of carrier work in a plan"),
        "capsule_ids": ("", "comma-separated subset of the pods (default: those of the scenario or plan)"),
        "duration_s": (str(duration_s), "simulated duration in seconds; 0 runs until stopped"),
        "real_time_factor": ("1.0", "simulation seconds per wall-clock second"),
        "step_period_s": ("0.1", "emulator step in simulation seconds"),
        "backend": ("reference", "computation backend: reference or warp (T09)"),
        "warp_device": ("auto", "Warp device: auto, cpu or cuda"),
        "warp_rng": ("host", "random numbers of the warp backend: host (reference stream) or device"),
        "start_delay_s": ("1.0", "wall-clock wait after all subscribers are ready"),
        "linger_s": ("3.0", "wall-clock wait after the scenario ends, before shutdown"),
        "viewer": (str(viewer).lower(), "run cosmic_viewer: heat maps, summaries and the neutron trail (T12)"),
        "foxglove": (str(foxglove).lower(), "run foxglove_bridge for the Foxglove app"),
        "foxglove_port": ("8765", "WebSocket port of foxglove_bridge"),
        "record": ("false", "record every topic with rosbag2 (MCAP)"),
        "bag": ("", "bag directory (default: rosbag2_<date> in the current directory)"),
        "log_level": ("info", "ROS log level of the nodes"),
    }
    arguments = [
        DeclareLaunchArgument(name, default_value=value, description=text) for name, (value, text) in defaults.items()
    ]
    return LaunchDescription([*arguments, OpaqueFunction(function=_setup)])
