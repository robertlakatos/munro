# cosmic_pose_scripts

The simulation clock and pod poses for runs without Isaac Sim (spec section 3, ADR-0003). `pose_player` publishes:
- `/clock`;
- `map → <p>capsule_footprint` of each pod from a YAML scenario. Pods marked static go out once on `/tf_static`; the others go out on `/tf` every clock period.

The scenario format is described in `python/cosmic_emulator/src/cosmic_emulator/scenario.py`.

| Scenario | Scene | Content |
| --- | --- | --- |
| `static_pods.yaml` | `slab_void` | Two pods deployed under the slab |
| `carry_and_place.yaml` | `slab_void` | c01 deployed. The carrier brings c02 on its deck, turns and places it at (1, 0) |
| `field_drive.yaml` | `soil_patchy` | One pod on the carrier deck driving across the field at 1 m/s and back |

The carrier deck height of 0.40 m is a placeholder until the robot team provides it (spec appendix).

## Parameters

| Name | Default | Meaning |
| --- | --- | --- |
| `scenario` | `""` | Scenario YAML file; required unless `plan` is given |
| `plan` | `""` | `cosmic-plan` file to animate instead (T08): pods are carried, placed, measure and are collected |
| `plan_measure_s` | `20.0` | Simulated measurement time per round of a plan |
| `plan_time_scale` | `0.05` | Simulated seconds per second of carrier work in a plan |
| `duration_s` | `-1` | Simulated duration: `-1` takes the scenario's value, `0` runs until stopped |
| `real_time_factor` | `1.0` | Simulation seconds per wall-clock second |
| `wait_for_topics` | `""` | Comma-separated topics that must have a publisher before the clock starts |
| `wait_for_nodes` | `""` | Comma-separated nodes that must subscribe to `/clock` before the clock starts |
| `wait_for_subscribers` | `""` | Comma-separated nodes (a recorder) that must subscribe to every `wait_for_topics` topic before the clock starts |
| `start_delay_s` | `1.0` | Extra wall-clock wait after everything is ready |
| `linger_s` | `2.0` | Wall-clock wait after the end before the node exits |

The player itself runs on wall time. Simulation times are multiples of the scenario's `clock_period_s`.
