# cosmic_planner

Deployment planner of Munro (T08). It decides where the k pods go under a structure, in which rounds, and how the carrier moves them.

The plan validator is a line-by-line port of the Lean model (`formal/MunroFormal/Schedule.lean`, `CapsuleCount.lean`), and it reproduces every vector in `tests/vectors/capsules_needed.json`, `plans.json` and `check_plan.json`.

| Module | Content |
| --- | --- |
| `cosmic_planner.validate` | `check_plan` and its three checks, `capsules_needed`, `rounds_needed`, `round_robin_plan`, readable `plan_problems` |
| `cosmic_planner.coverage` | Site from a USD scene (overhead structure, obstacles, floor) or an occupancy grid; field of view r = h·tan θ_max; candidate grid; greedy v-fold set cover |
| `cosmic_planner.schedule` | k from the Lean formula (capped at n, or fixed); round-robin baseline; improved plan (serpentine sweep, minimal-distance matching), kept only if not longer; always validated |
| `cosmic_planner.route` | Carrier routes per round: one pod at a time, nearest neighbour + 2-opt, pick/place actions with times (placeholders, `needs_measurement`, QUESTIONS.md Q39) |
| `cosmic_planner.plan_io` | The plan YAML (format 0.1.0); reading it runs the validator |
| `cosmic_planner.campaign` | A plan as a pose scenario for `cosmic_pose_scripts` |
| `cosmic_planner.svg` | Plot of positions, fields of view, target cells and routes |
| `cosmic_planner.cli` | `cosmic-plan` |

## Command line

```bash
cd python
uv run cosmic-plan --scene ../scenes/slab_void/scene.usda --window-h 72 --out plan.yaml --svg plan.svg
uv run cosmic-plan animate --plan plan.yaml --out campaign.yaml --measure-s 20 --time-scale 0.05
```

Main options:

| Option | Default | Meaning |
| --- | --- | --- |
| `--window-h` | (required) | Time window of the campaign |
| `--measure-h` | 24 | Measurement time per position |
| `--move-s` | 600 | Assumed move time per position, used in the capsule formula |
| `--fold` | 2 | Positions that must see each target cell (v) |
| `--theta-max-deg` | environment file | Half-angle of the field of view |
| `--spacing-m` | 0.5 | Spacing of the candidate grid |
| `--cell-m` | 0.25 | Size of the target cells |
| `--clearance-m` | 0.10 | Clearance between the pod and an obstacle |
| `--capsules` | from the formula | Fix k, e.g. to the pods that exist |
| `--floor-map` | none | Occupancy grid `.npz` with arrays `free`, `origin_m`, `resolution_m` |
| `--depot` | 1 m west of the westernmost position | Carrier depot |
| `--speed-m-s`, `--pick-s`, `--place-s` | 0.5, 60, 60 | Carrier model (placeholders) |

The defaults are planning choices, not physics (QUESTIONS.md Q39, Q40).

To animate a plan in ROS 2:

```bash
ros2 launch cosmic_bringup emulate_static_pods.launch.py plan:=$PWD/plan.yaml record:=true
```

The pods are carried, placed, measure for `plan_measure_s` per round and are collected at the end. The environment file must list the plan's pods (`c01` … `ck`).

## Tests

- **Vectors:** every Lean vector, including the invalid plans.
- **Hypothesis:**
  - the validator against its specification;
  - random point sets and random sites, where every generated plan must pass `check_plan`.
- **Command line:** CLI, plan file, animation and SVG.
- **Mutation testing:** runs nightly on `validate.py`, with a threshold of 80 %.
