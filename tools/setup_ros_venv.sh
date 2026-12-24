#!/usr/bin/env bash
# Create the Python environment of the ROS 2 packages (CLAUDE.md section 6, QUESTIONS.md Q35): a virtual
# environment with the system site packages of ROS 2 Jazzy (rclpy, the message packages, NumPy 1.26) plus
# python/cosmic_core, cosmic_scene, cosmic_emulator (with the Warp backend, T09), cosmic_planner, cosmic_analysis (T12) and cosmic_live (T13). Prints the PYTHONPATH line to use with ROS 2.
# QUESTION(Q35): NumPy 1.26 of the system is kept (ros2/constraints-jazzy.txt).
#
# Usage: tools/setup_ros_venv.sh VENV [EXTRA PIP REQUIREMENTS...]
#   eval "$(tools/setup_ros_venv.sh /opt/munro-venv)"   # then: source /opt/ros/jazzy/setup.bash; colcon build
set -euo pipefail
venv=${1:?usage: setup_ros_venv.sh VENV [EXTRA PIP REQUIREMENTS...]}
shift
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
python3 -m venv --system-site-packages "$venv"
"$venv/bin/pip" install --quiet --no-cache-dir -c "$root/ros2/constraints-jazzy.txt" \
  "$root/python/cosmic_core" "$root/python/cosmic_scene" "$root/python/cosmic_emulator[warp]" \
  "$root/python/cosmic_planner" "$root/python/cosmic_analysis" "$root/python/cosmic_live" "$@" >&2
"$venv/bin/python" - <<'PY'
import sys

import numpy

if not numpy.__version__.startswith("1."):
    sys.exit(f"NumPy {numpy.__version__} in the virtual environment shadows the NumPy of ROS 2 Jazzy")
PY
site=$("$venv/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
echo "export PYTHONPATH=$site\${PYTHONPATH:+:\$PYTHONPATH}"
