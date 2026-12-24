# cosmic_emulator_node

ROS 2 wrapper of the detector emulator (`python/cosmic_emulator`, ADR-0001). One node serves every pod of the environment file (ADR-0003).

It **reads**:
- `/clock` (simulation time; the node runs with `use_sim_time`);
- `/tf` and `/tf_static`, for `map → <p>capsule_footprint` of each pod;
- the USD scene, its environment file and the tables (read-only).

It **publishes**, for each pod, every topic of [spec](../../docs/spec.md) section 5, with the QoS of the spec table:

| Topic | Type |
| --- | --- |
| `/<p>cosmic/muon/events` | `MuonEvent` |
| `/<p>cosmic/neutron/pulses` | `NeutronPulse` |
| `/<p>cosmic/housekeeping` | `DetectorHousekeeping` |
| `/<p>cosmic/imu` | `sensor_msgs/Imu` |
| `/<p>cosmic/sim/truth/muon` | `MuonTruth` |
| `/<p>cosmic/sim/truth/neutron` | `NeutronTruth` |

It also publishes the fixed pod frames of spec section 3 on `/tf_static`.

**Reproducible timing.** Emulator steps (`step_period_s`) and IMU samples (`imu_period_s`) run on fixed grids of simulation time. A step waits until the pose for its time is available. The output therefore depends only on the seed, the scene and the trajectory, not on how often `/clock` arrives. If the clock jumps back, the emulator restarts.

## Parameters

| Name | Default | Meaning |
| --- | --- | --- |
| `scene` | (required) | USD scene file |
| `environment_file` | `""` | Environment file instead of the one the scene names |
| `tables_root` | `""` | Base of relative table paths, used after the directory of the environment file (QUESTIONS.md Q30) |
| `pod_asset` | `""` | Pod USD asset; by default `assets/cosmic_v0/cosmic_pod_v0.usda` above the scene |
| `use_pod_geometry` | `true` | Trace the pods' own geometry (QUESTIONS.md Q32) |
| `capsule_ids` | `""` | Comma-separated subset of the pods; empty means all |
| `step_period_s` | `0.1` | Emulator step in simulation seconds |
| `backend` | `reference` | `reference` (numpy) or `warp` (NVIDIA Warp kernels, T09); `warp` needs `cosmic-emulator[warp]` |
| `warp_device` | `auto` | `auto` (CUDA if present), `cpu` or `cuda` |
| `warp_rng` | `host` | `host`: the reference's event stream; `device`: random numbers on the device, statistically equivalent |
| `imu_period_s` | `0.01` | IMU sample period (100 Hz, spec section 5) |
| `tf_cache_s` | `60.0` | Length of the transform buffer |
| `publish_pod_frames` | `true` | Publish the fixed pod frames on `/tf_static` |

## Python environment

The node imports the pure packages of `python/`. Install them into a virtual environment with the system site packages of ROS 2 Jazzy, and put it on `PYTHONPATH`:

```bash
eval "$(tools/setup_ros_venv.sh ~/.venvs/munro-ros)"
source /opt/ros/jazzy/setup.bash
colcon build --base-paths ros2
```

`ros2/constraints-jazzy.txt` keeps the system NumPy 1.26, against which the Jazzy message packages are compiled (QUESTIONS.md Q35).
