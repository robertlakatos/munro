# cosmic_bringup

Launch files for an end-to-end run without Isaac Sim. Each one starts:
- `pose_player`, which provides `/clock` and the pod poses;
- `cosmic_emulator_node`;
- optionally a rosbag2 recording in MCAP format (spec section 5);
- optionally `cosmic_viewer` and `foxglove_bridge` (T12, `docs/guides/viewer.md`).

The run ends when the scenario ends.

```bash
export MUNRO_ROOT=/path/to/munro      # scenes/ and tables/ are found here (or pass munro_root:=...)
ros2 launch cosmic_bringup emulate_static_pods.launch.py record:=true duration_s:=60
ros2 launch cosmic_bringup emulate_static_pods.launch.py scenario:=carry_and_place.yaml duration_s:=30
ros2 launch cosmic_bringup emulate_field_drive.launch.py record:=true bag:=field_drive
ros2 launch cosmic_bringup demo.launch.py                         # viewer demo; Foxglove on ws://localhost:8765
```

| Launch file | Scene | Default scenario |
| --- | --- | --- |
| `emulate_static_pods.launch.py` | `scenes/slab_void` | `static_pods.yaml` (runs until stopped) |
| `emulate_field_drive.launch.py` | `scenes/soil_patchy` | `field_drive.yaml` (272 s) |
| `demo.launch.py` | `scenes/slab_void` | `static_pods.yaml` (runs until stopped), with `viewer:=true foxglove:=true` |

## Arguments

| Argument | Default | Meaning |
| --- | --- | --- |
| `munro_root` | `$MUNRO_ROOT` or the current directory | Base of the scene, the environment file and the tables |
| `scene` | per launch file | USD scene |
| `environment_file` | `""` | Environment file instead of the scene's |
| `tables_root` | `.` | Base of relative table paths such as `tables/muon_emin_v0.h5` in the environment file |
| `scenario` | per launch file | File in `cosmic_pose_scripts/scenarios`, or an absolute path |
| `plan` | `""` | `cosmic-plan` file to animate instead of the scenario (T08) |
| `plan_measure_s` | `20.0` | Simulated measurement time per round of a plan |
| `plan_time_scale` | `0.05` | Simulated seconds per second of carrier work in a plan |
| `capsule_ids` | `""` | Subset of the pods; by default those of the scenario or plan |
| `duration_s` | per launch file | Simulated duration; `0` runs until stopped |
| `real_time_factor` | `1.0` | Simulation seconds per wall-clock second |
| `step_period_s` | `0.1` | Emulator step |
| `backend`, `warp_device`, `warp_rng` | `reference`, `auto`, `host` | Computation backend of the emulator (T09, `docs/guides/performance.md`) |
| `start_delay_s` | `1.0` | Wall-clock wait before the clock starts |
| `linger_s` | `3.0` | Wall-clock wait after the end |
| `record` | `false` | Record every topic, including `/tf`, `/tf_static` and `/clock`, with rosbag2 (MCAP). Headers carry simulation time; the bag's log time is the wall-clock receive time, because rosbag2 with `--use-sim-time` subscribes only after the first non-zero `/clock` and would lose the first messages |
| `viewer` | `false` (`true` in `demo.launch.py`) | Run `cosmic_viewer` for the pods of the run |
| `foxglove` | `false` (`true` in `demo.launch.py`) | Run `foxglove_bridge` |
| `foxglove_port` | `8765` | WebSocket port of `foxglove_bridge` |
| `bag` | `""` | Bag directory; by default `rosbag2_<date>` in the current directory |
| `log_level` | `info` | ROS log level |

The clock starts only when the emulator's publishers exist, the emulator (and the viewer, if it runs) subscribes to `/clock` and the recorder subscribes to every pod topic. Every run is therefore recorded from simulation time 0, so two runs with the same seed record identical message streams.

## Launch test

`test/test_emulation_launch.py` runs `carry_and_place.yaml` on `slab_void` twice, for 30 s of simulation time each, and checks:
- the topic list against the spec;
- types, frame ids and message counts;
- that truth exists only under `sim/truth`;
- that both bags hold identical messages.

The best-effort IMU topic is compared by content only.

`test/test_demo_launch.py` runs `demo.launch.py` without `foxglove_bridge` for 20 s of simulation time and checks the viewer outputs: the heat-map size, the summary (exposure from the housekeeping, overall transmission below open sky) and the neutron trail.

CI sets `MUNRO_REQUIRE_TABLES=1`, so missing tables fail the test instead of skipping it.
