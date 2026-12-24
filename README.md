# Munro – Muon–Neutron Robot

Simulation and onboard software for a robot system that uses natural cosmic rays: detector capsules (pods) placed by a carrier robot image structures from below with muons, and a carried pod maps soil moisture with cosmic-ray neutrons.

**Milestone 1** delivers a detector emulator that publishes realistic raw detector data over ROS 2 (Jazzy), in exactly the format the real hardware will use, plus the deployment planner, tools, tests and documentation. Everything except the final Isaac Sim 6.2 smoke test runs without Isaac Sim and without a GPU.

## Where to look

| What | Where |
| --- | --- |
| Project brief for contributors and coding agents | [CLAUDE.md](CLAUDE.md) |
| Interface specification (frames, units, messages, USD schema, environment file) | [docs/spec.md](docs/spec.md) |
| Architecture decisions | [docs/decisions](docs/decisions) |
| Task cards and progress | [docs/tasks](docs/tasks), [docs/STATUS.md](docs/STATUS.md) |
| Open questions | [QUESTIONS.md](QUESTIONS.md) |
| ROS 2 messages | [ros2/cosmic_sensor_msgs](ros2/cosmic_sensor_msgs) |
| Lean model and test vectors | [formal](formal), [tests/vectors](tests/vectors) |
| Python core (channel map, frames, seeds, environment file) | [python/cosmic_core](python/cosmic_core) |
| Scene tools, pod asset generator, scene validator | [python/cosmic_scene](python/cosmic_scene) |
| Test scenes | [scenes](scenes) |
| Onboard-style analysis (muon telescope, heat maps) | [python/cosmic_analysis](python/cosmic_analysis) |
| Viewer node and Foxglove layout | [ros2/cosmic_viewer](ros2/cosmic_viewer) |
| Live mapping demo without ROS (`uv run cosmic-live imaging` / `field`) | [python/cosmic_live](python/cosmic_live) |
| Story demo in the browser: bridge, garage and park (`uv run cosmic-live story`) | [docs/guides/story_demo.md](docs/guides/story_demo.md) |
| Guides: demo (`docker compose up demo`), viewer, live mapping demo, story demo, Isaac Sim quick-start | [docs/guides](docs/guides) |
| 3D assets (USD, GLB, STL) | [assets/cosmic_v0](assets/cosmic_v0), carrier concept model [assets/munro_carrier_v0](assets/munro_carrier_v0) |

## Working on a task

Each task card in `docs/tasks/` is a GitHub issue on the project board (milestone *M1 – Emulator in the loop*). One task = one branch `task/TNN-short-slug` = one pull request; CI must pass and the maintainer merges.

Repository checks that CI runs on every pull request:

```bash
python3 tools/check_repo.py all             # Lean sorry/admit/axiom, Markdown links, layout
python3 tools/check_spec_consistency.py     # spec, ADRs, messages and Python core agree
(cd formal && lake build && lake exe gen_vectors)   # proofs, axiom audit, test vectors
(cd python && uv sync --locked && uv run ruff check . && uv run mypy && uv run pytest --cov)
```

## Licence

All rights reserved until a licence is chosen (see [LICENSE](LICENSE) and [QUESTIONS.md](QUESTIONS.md), Q01).
