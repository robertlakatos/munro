#!/usr/bin/env bash
# Source ROS 2 Jazzy and the Munro workspace, then run the command (default: the static-pods demo).
set -e
source /opt/ros/jazzy/setup.bash
source /munro/install/setup.bash
exec "$@"
