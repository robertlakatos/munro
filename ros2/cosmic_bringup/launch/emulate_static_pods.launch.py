"""Two pods deployed under the slab with a void (scenes/slab_void); see cosmic_bringup/README.md.

Example: ros2 launch cosmic_bringup emulate_static_pods.launch.py record:=true duration_s:=60
Use scenario:=carry_and_place.yaml for the pod that the carrier brings and places.
"""

from launch import LaunchDescription

from cosmic_bringup.emulation import emulation_description


def generate_launch_description() -> LaunchDescription:
    return emulation_description(scene="scenes/slab_void/scene.usda", scenario="static_pods.yaml")
