# CLAUDE.md – Munro project context for Claude Code

Read this file at the start of every session. It is the standing brief for all work in this repository.

## 1. What we are building

Munro (Muon–Neutron Robot) is an autonomous robot system that uses natural cosmic rays:

- **Muon imaging mode:** a carrier robot maps a site, plans optimal positions and places k detector capsules (pods) under a structure (bridge, slab, building). Each pod counts cosmic muons by direction; combining several positions gives a 2D, later 3D, density image of hidden voids.
- **Neutron field mode:** the carrier drives across farmland with one pod on its deck and maps topsoil moisture from cosmic-ray neutrons.

This repository holds the **simulation and onboard software**. Its first goal (Milestone 1) is a complete package that the Isaac Sim team can plug in: a detector emulator that publishes realistic raw detector data over ROS 2, in exactly the format the real hardware will use, plus the deployment planner and all tools, tests and documentation. Everything except the final Isaac Sim smoke test must run **without Isaac Sim and without a GPU**.

## 2. Sources of truth (in this order)

1. `docs/decisions/ADR-*.md` – architecture decisions. Accepted and proposed ADRs override older text in the spec; T01 brings the spec in line and marks the proposed ones accepted.
2. `docs/spec.md` – the interface specification (frames, units, data contract, USD material schema, environment file).
3. `ros2/cosmic_sensor_msgs/` – the message package; must always match section 5 of the spec.
4. `assets/cosmic_v0/` – 3D assets (USD master, GLB/STL copies) and the scripts that generate them.
5. `docs/physics_models.md` (created in T05) – the physics models with sources; code must match it.
6. `docs/tasks/T*.md` – task cards; each is mirrored as a GitHub issue.

If two sources disagree, or the spec is silent on something you need: **do not guess**. Add an entry to `QUESTIONS.md` (question, options, your recommendation), pick the safest option that keeps interfaces unchanged, mark it in code with `# QUESTION(Qnn)`, and continue.

## 3. Architecture (ADR-0001, ADR-0005)

```
Isaac Sim (scene + robot, ROS 2 bridge) ── /tf, /clock ──▶ cosmic_emulator_node ── /<capsule_id>/cosmic/* ──▶ onboard software, viewer, rosbag
                                         same USD scene ─▶ (loads it read-only)
```

- One physics core, two wrappers: a **standalone ROS 2 node beside Isaac Sim** (reads `/tf` and `/clock`, loads the same USD scene; the reference path, fully testable without Isaac Sim) and an **Isaac Sim extension** (T11) that runs the same core inside the simulator with the Warp backend.
- The physics lives in **pure Python libraries without ROS dependencies**; ROS 2 packages are thin wrappers. Every library is testable with plain `pytest`.
- Several capsules run at once (ADR-0003); each is a namespace and a frame prefix.
- Scene objects carry a pose that can change over time (moving objects are not simulated in v0, but the core API must not assume a static scene).
- **Our own physics, no Geant4** (ADR-0005): source generators, muon transport and the neutron response model are written from the cited literature (`docs/physics_models.md`), proven in Lean where possible, and validated against independent reference data. Precomputed tables are built by our own code and stored as versioned HDF5 with provenance metadata.

## 4. Repository layout (target)

```
CLAUDE.md  QUESTIONS.md  README.md
docs/            spec.md, STATUS.md, decisions/, tasks/, guides/
assets/cosmic_v0/  USD/GLB/STL + generator scripts
python/          pure Python packages (uv workspace)
  cosmic_core/       channel map, frames, units, seeds, config schema + validator
  cosmic_scene/      USD loading, material resolution, scene validator, ray queries
  cosmic_emulator/   own physics models, muon + neutron emulation, detector response (reference + Warp backend)
  cosmic_planner/    coverage, k-capsule schedule, routing, plan validator
ros2/            colcon workspace packages
  cosmic_sensor_msgs/  cosmic_emulator_node/  cosmic_pose_scripts/  cosmic_viewer/  cosmic_bringup/
formal/          Lean 4 project: discrete core + physics model proofs (Mathlib) + test-vector generator
isaac/           Isaac Sim extension (thin adapter over the shared core)
physics/         reference datasets, validation scripts, optional offline cross-checks
scenes/          test scenes (USD) and soil-moisture rasters
tests/           cross-package tests, vectors/ (from Lean), golden/ (from validated models)
tools/           helper scripts (release, validation report)
.github/         CI workflows, issue and PR templates
```

## 5. Non-negotiable rules

1. **English only in code:** identifiers, comments, docstrings, logs, config keys, commit messages, PR text. Talk to the user in the language they use.
2. **Units:** SI; any non-SI or ambiguous quantity carries a unit suffix (`_m`, `_s`, `_ns`, `_rad`, `_deg`, `_pa`, `_kg_m3`, `_gev`, `_pe`, `_c`). No unnamed numeric constants.
3. **Frames:** X forward, Y left, Z up; root frame `map` (ENU); frame names exactly as in the spec and ADR-0003.
4. **Determinism:** all randomness comes from streams derived from (`rng_seed`, component name, capsule id). Same seed + scene + trajectory + version ⇒ identical event stream. Never use global RNG state or wall-clock time in physics.
5. **No invented physics.** Every physical constant, formula or table cites its source (docstring and `docs/physics_models.md`) or comes from a table file whose metadata states provenance (`own_model`, `reference_data`, `cross_check`, `measured`). Parameters still awaiting measurement are flagged `needs_measurement` and logged at start-up.
6. **Geant4 code is not copied.** Its public source may be read to understand an algorithm, but implement from the original papers and PDG tables. If any code is ever adapted, stop and ask first: the Geant4 licence then requires its notice and attribution.
7. **Interfaces are frozen** (`cosmic_sensor_msgs`, USD `cosmic:*` schema, environment file, topic and frame names). Any change ⇒ spec update + version bump + ADR + a PR the user must approve. Never change them silently.
8. **Simulation truth is isolated:** only `*/cosmic/sim/truth/*` topics and test code may use ground truth; onboard modules must not import it.
9. **Small, reviewable steps:** one task card per branch and PR; no unrelated refactors.

## 6. Tooling and environment

- Ubuntu 24.04, ROS 2 Jazzy, Python 3.12 (system Python of Jazzy). Isaac Sim 6.2 only for the final smoke test.
- Python: `uv` workspace for the pure packages; ROS packages use the ROS Python with the workspace installed into a venv created with `--system-site-packages`.
- Quality tools: `ruff` (lint + format), `mypy --strict`, `pytest`, `pytest-cov` (branch coverage), `hypothesis`, `mutmut` (nightly).
- USD: `usd-core` (pip). Geometry: `numpy`, `trimesh`. Fast backend: NVIDIA Warp, which must also run on CPU.
- Lean 4 via `elan`, built with `lake`; core Lean for the discrete core (T02), Mathlib for the physics proofs (T05), pinned in `lake-manifest.json`.
- Optional, offline only: PROPOSAL and OpenMC for cross-checks in T10; never imported by product code.
- Isaac Sim 6.2 extension code (T11) imports `omni.*`/`isaacsim.*` only in its adapter layer.
- CI: GitHub Actions; ROS jobs run in the `ros:jazzy` container.

## 7. Quality gates (every PR, enforced by CI)

| Gate | Threshold |
| --- | --- |
| `ruff check`, `ruff format --check` | no findings |
| `mypy --strict` on `python/` | no errors |
| `pytest` | all green; branch coverage ≥ 90 % for `cosmic_core`, `cosmic_planner`, `cosmic_emulator` |
| Property tests | Hypothesis, `ci` profile ≥ 200 examples per property |
| Determinism test | two runs with the same seed give byte-identical recorded streams |
| Lean | `lake build` passes; no `sorry`, `admit` or new `axiom` (CI greps for them) |
| Test vectors | regenerating `tests/vectors/` from Lean gives no diff |
| ROS | `colcon build` and `colcon test` pass in `ros:jazzy` |
| Physics vectors | Python reproduces every `tests/vectors/physics_*.json` within the stated tolerance |
| Golden data | emulator matches `tests/golden/` per scene within the approved tolerance |
| Isaac Sim extension | lint, mypy and unit tests with mocked `omni`/`isaacsim` modules |
| Mutation score (nightly) | ≥ 80 % for channel map, seed derivation, plan validator, config validator |

## 8. Formal verification strategy (Lean)

Lean is used for the **discrete logic** where a silent bug would corrupt data, not for floating-point physics:

- channel map: `channel_id = 26·plane + 13·layer + bar` is a bijection onto 0..77;
- deployment schedule invariants and the plan validator (every position measured exactly once, no capsule at two places at once, capsule count and round count formulas, k < n condition);
- seed-stream derivation is injective over its declared domain;
- configuration range rules.

The Lean code is an **executable specification**: `lake exe gen_vectors` writes JSON test vectors to `tests/vectors/`. The Python implementation must reproduce every vector exactly. This is how proofs carry over to the production language. For physics (T05) Lean proves properties of the models on real numbers (monotonicity, normalisation, correct inverse-CDF sampling, additivity) and its `Float` versions generate vectors with explicit tolerances. Proofs show that the code computes the stated model (verification); agreement with nature is shown separately by reference data (validation, T10).

## 9. Working with GitHub (progress tracking)

- Every task card has a GitHub issue (label `task`, milestone `M1`). The project board shows Todo / In progress / In review / Done.
- Start a task: move the issue to In progress, create branch `task/TNN-short-slug` from `main`.
- Commits: Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `ci:`, `chore:`), small and focused.
- Finish a task: update `docs/STATUS.md`, open a PR titled `TNN: <title>` with body `Closes #<issue>`, the acceptance checklist ticked, the exact verification commands you ran and their summarized output, and open questions. Move the issue to In review.
- **Never merge to `main` and never force-push `main`.** The user merges after review.
- If blocked: label the issue `blocked`, explain in an issue comment and in `QUESTIONS.md`, then stop.

## 10. How to report at the end of a session

Reply with: what was done, which acceptance criteria pass (with the commands used), what remains open, and the next task you recommend. Keep it short.

## 11. Custom commands

- `/next-task` – find the next open task, set it up and start it.
- `/finish-task` – run all gates, update status and open the PR.
