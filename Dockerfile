# Munro emulator without Isaac Sim (T07, viewer demo T12): ROS 2 Jazzy, the pure Python packages in a virtual environment
# with system site packages, the emulator tables and the colcon workspace.
# See docs/guides/run-without-isaac-sim.md.
FROM ros:jazzy

SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ENV DEBIAN_FRONTEND=noninteractive

WORKDIR /munro
COPY ros2/ ros2/
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3-venv python3-pip \
    && rosdep update --rosdistro jazzy \
    && rosdep install --from-paths ros2 --ignore-src -y --rosdistro jazzy \
    && rm -rf /var/lib/apt/lists/*

COPY python/ python/
COPY tools/ tools/
RUN tools/setup_ros_venv.sh /opt/munro-venv > /opt/munro-venv.env
ENV PYTHONPATH=/opt/munro-venv/lib/python3.12/site-packages \
    MUNRO_ROOT=/munro

# The PDG muon tables are downloaded unless tools/docker/pdg-cache/ already holds them (CI restores its
# cache there).
RUN /opt/munro-venv/bin/python tools/build_tables.py --out tables --pdg-cache tools/docker/pdg-cache

COPY assets/ assets/
COPY scenes/ scenes/
RUN source /opt/ros/jazzy/setup.bash && colcon build --base-paths ros2 && rm -rf build log

WORKDIR /bags
# foxglove_bridge of the viewer demo (docs/guides/viewer.md).
EXPOSE 8765
ENTRYPOINT ["/munro/tools/docker/entrypoint.sh"]
CMD ["ros2", "launch", "cosmic_bringup", "demo.launch.py"]
