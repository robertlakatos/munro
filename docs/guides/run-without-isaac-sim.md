# Running the emulator without Isaac Sim

The emulator can run without Isaac Sim and without a GPU, in three ways. Each one uses the same physics core (`python/cosmic_emulator`).

| Way | Needs | Output |
| --- | --- | --- |
| `cosmic-emulate` (no ROS) | `uv` | Parquet file |
| ROS 2 launch files | ROS 2 Jazzy | Live topics, optional MCAP bag |
| Docker | Docker | MCAP bag in `./bags` |

## 1. Tables

Every way needs the emulator tables. Build them once, from the repository root:

```bash
cd python && uv sync && uv run python ../tools/build_tables.py   # downloads the PDG muon files once, writes ../tables
```

The tables are not committed (QUESTIONS.md Q02). The build is byte-for-byte reproducible, and CI checks this.

## 2. Without ROS: `cosmic-emulate`

```bash
cd python
uv run cosmic-emulate --scene ../scenes/slab_void/scene.usda --poses ../tests/poses/two_pods_static.csv \
    --duration-s 60 --tables-root .. --out run.parquet
```

See `python/cosmic_emulator/README.md` for the pose CSV format and the Parquet layout.

## 3. ROS 2 Jazzy

```bash
eval "$(tools/setup_ros_venv.sh ~/.venvs/munro-ros)"   # pure packages with the system NumPy (Q35)
source /opt/ros/jazzy/setup.bash
rosdep install --from-paths ros2 --ignore-src -y
colcon build --base-paths ros2
source install/setup.bash
export MUNRO_ROOT=$PWD
ros2 launch cosmic_bringup emulate_static_pods.launch.py record:=true duration_s:=60
```

Other scenarios:

```bash
ros2 launch cosmic_bringup emulate_static_pods.launch.py scenario:=carry_and_place.yaml duration_s:=30
ros2 launch cosmic_bringup emulate_field_drive.launch.py record:=true
```

A deployment plan from `cosmic-plan` (T08) plays as a campaign:

```bash
(cd python && uv run cosmic-plan --scene ../scenes/slab_void/scene.usda --window-h 72 --capsules 2 --out ../plan.yaml)
ros2 launch cosmic_bringup emulate_static_pods.launch.py plan:=$PWD/plan.yaml duration_s:=0
```

Inspect the topics with `ros2 topic list`, `ros2 topic echo /c01/cosmic/housekeeping`, or `ros2 bag info <bag>`. The launch arguments are listed in `ros2/cosmic_bringup/README.md`.

## 4. Docker

```bash
docker compose build demo
docker compose up demo                                           # viewer demo on ws://localhost:8765 (viewer.md)
docker compose run --rm demo ros2 launch cosmic_bringup emulate_static_pods.launch.py record:=true duration_s:=60
docker compose run --rm demo ros2 launch cosmic_bringup emulate_field_drive.launch.py record:=true
```

The image is based on `ros:jazzy`. It contains the workspace, the pure packages and the tables, and downloads the PDG files while it builds.

## With Isaac Sim

Isaac Sim takes the place of `pose_player`: it publishes `/clock`, and `/tf` with `map → <p>capsule_footprint`. Start only the emulator node:

```bash
ros2 run cosmic_emulator_node cosmic_emulator_node --ros-args -p use_sim_time:=true \
    -p scene:=$MUNRO_ROOT/scenes/slab_void/scene.usda -p tables_root:=$MUNRO_ROOT
```

`isaac_sim_quickstart.md` gives the Isaac Sim side step by step (clock and TF graphs, frame names). The Isaac Sim extension (T11) is the alternative that runs the same core inside the simulator. To watch the data, see `viewer.md`. To watch the maps form without ROS, see `live_demo.md`.
