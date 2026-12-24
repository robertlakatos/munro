# cosmic_viewer

Viewer of the Munro detector data (T12). An rclpy node turns the raw topics of every pod into pictures and numbers; a Foxglove layout shows them. The analysis lives in `python/cosmic_analysis`; this package only moves messages.

The node reads only what onboard software would read: `/<p>/cosmic/muon/events`, `/<p>/cosmic/housekeeping` and the pod pose `map → <p>/capsule_footprint` from `/tf`. It never subscribes to `*/cosmic/sim/truth/*`.

## Outputs

All outputs sit outside the frozen `*/cosmic/*` namespace (QUESTIONS.md Q49). They use QoS reliable, keep last 1, transient local, so a client that connects late sees the latest state at once. They are refreshed once per wall-clock second.

| Topic | Type | Content |
| --- | --- | --- |
| `/viewer/<p>/transmission` | `sensor_msgs/Image` (rgb8, 432 × 400) | Muon transmission heat map of the pod's current measurement position |
| `/viewer/<p>/summary` | `std_msgs/String` (JSON) | Numbers beside the heat map (table below) |
| `/viewer/neutron_trail` | `visualization_msgs/MarkerArray` in `map` | One sphere list per pod: where it reported which neutron rate |

### The heat map

The tracker is used as a two-plane muon telescope: the strongest bar of each layer in the top plane (2) and the bottom plane (0) gives the pixel offset (Δi, Δj). One cell is one of the 25 × 25 offsets, i.e. one direction bin.

- **x to the right:** Δi. Positive Δi means the muon came from the +X side (forward) of the pod.
- **y upwards:** Δj. Positive Δj means the muon came from the +Y side (left).
- The centre cell is the vertical direction. Steep directions are near the centre; shallow ones are at the edge.

Each cell shows **observed / expected counts**. The expectation is open sky, from the flux model and the energy-threshold table named by the environment file. A cell below 1 lost muons to material along that direction. A void shows up as a patch that is brighter (higher) than its surroundings.

- Cells with fewer than `min_expected` expected counts are grey; they fill in as the exposure grows.
- The colour scale runs over the 2nd to 98th percentile of the shown cells; the bar on the right goes from low (bottom) to high (top). `scale_low` and `scale_high` in the summary give its ends.
- When the pod moves more than 5 cm or turns more than 2°, its histogram restarts: a new measurement position.

The approximations of the expectation are listed in QUESTIONS.md Q50.

### The summary

| Key | Meaning |
| --- | --- |
| `capsule_id` | Pod |
| `position_index` | Measurement positions so far (1 for a pod that never moved) |
| `exposure_s` | Physical exposure at this position: simulation time × `time_acceleration` of the housekeeping |
| `events_in_histogram` | Muon events with a pixel offset at this position |
| `events_without_offset` | Events since start that did not fire all four layers of planes 0 and 2 |
| `cells_shown` | Cells with at least `min_expected` expected counts |
| `overall_transmission` | All counts / all expected counts (`null` before any exposure) |
| `scale_low`, `scale_high` | Ends of the colour scale |

## Parameters

| Parameter | Default | Meaning |
| --- | --- | --- |
| `capsule_ids` | required | Comma-separated pods |
| `environment_file` | `""` | Environment file of the flux model and the threshold table |
| `scene` | `""` | USD scene whose environment file to use if `environment_file` is empty |
| `tables_root` | `""` | Base of relative table paths |
| `min_expected` | `20.0` | Expected counts below which a cell is masked |
| `cell_px` | `16` | Pixels per cell |
| `publish_period_s` | `1.0` | Wall-clock refresh period |

Run it with `ros2 launch cosmic_bringup demo.launch.py`, or alone:

```bash
ros2 run cosmic_viewer cosmic_viewer --ros-args -p use_sim_time:=true -p capsule_ids:=c01,c02 \
    -p scene:=$MUNRO_ROOT/scenes/slab_void/scene.usda -p tables_root:=$MUNRO_ROOT
```

## Foxglove layout

`layouts/munro_demo.json` (installed under `share/cosmic_viewer/layouts`) is laid out for the two pods `c01` and `c02` of the demo:
- a 3D panel that follows `map`, with the pod frames and the neutron trail;
- plots of `muon_rate_hz` and `neutron_rate_hz` from the housekeeping of both pods;
- the heat maps of both pods;
- their summaries.

Import it in Foxglove under *Layouts → Import from file*. For other pods, change the topic names in the panels. `docs/guides/viewer.md` explains how to connect.

## Tests

`test/test_convert.py` checks the conversions with stand-in message classes, and that the layout shows only topics that exist (and no truth). `cosmic_bringup/test/test_demo_launch.py` runs the node end to end.
