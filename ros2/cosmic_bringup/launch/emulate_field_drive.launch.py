"""One pod on the carrier deck driving across the patchy field (scenes/soil_patchy); see README.md.

Example: ros2 launch cosmic_bringup emulate_field_drive.launch.py record:=true
"""

from launch import LaunchDescription

from cosmic_bringup.emulation import emulation_description


def generate_launch_description() -> LaunchDescription:
    return emulation_description(scene="scenes/soil_patchy/scene.usda", scenario="field_drive.yaml", duration_s=272.0)
