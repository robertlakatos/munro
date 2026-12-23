# T07 – ROS 2 node, scripted poses and end-to-end run without Isaac Sim

**Goal:** the emulator in the ROS 2 loop, driven by `/tf` and `/clock`, fully testable without Isaac Sim.
**Depends on:** T06  **Labels:** `ros2`

## Deliverables
1. `cosmic_emulator_node` (ament_python): parameters = scene path, environment file, capsule ids; subscribes `/tf`, `/tf_static`, `/clock`; publishes all topics of ADR-0003 with the QoS of spec §5; uses sim time.
2. `cosmic_pose_scripts`: publishes `/clock` and `/tf` from YAML trajectories – static pods, a pod being carried and placed, the carrier driving a field route.
3. `cosmic_bringup`: launch files `emulate_static_pods.launch.py`, `emulate_field_drive.launch.py`, rosbag2 (MCAP) recording option.
4. `Dockerfile` (`ros:jazzy` base) and `docker compose` service that builds the workspace and runs a demo.
5. CI job `ros2` in the `ros:jazzy` container: `colcon build`, `colcon test` incl. a launch test that runs 30 s of sim time and checks message counts, frame ids and that truth topics exist only under `sim/truth`.

## Acceptance criteria
- [ ] Recorded bag from the launch test is reproducible with a fixed seed.
- [ ] `ros2 topic list` matches the spec exactly (test).
