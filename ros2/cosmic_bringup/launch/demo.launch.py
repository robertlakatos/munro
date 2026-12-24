"""The viewer demo (T12): two pods under the slab with a void, the viewer and foxglove_bridge.

Example: ros2 launch cosmic_bringup demo.launch.py   # then open Foxglove on ws://localhost:8765
Runs until stopped; docs/guides/viewer.md explains the layout and the numbers.
"""

from launch import LaunchDescription

from cosmic_bringup.emulation import emulation_description


def generate_launch_description() -> LaunchDescription:
    return emulation_description(
        scene="scenes/slab_void/scene.usda", scenario="static_pods.yaml", viewer=True, foxglove=True
    )
