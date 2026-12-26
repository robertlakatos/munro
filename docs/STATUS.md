# Status

Updated by every task PR. Issue numbers were filled in by T00.
Project board: [Munro](https://github.com/users/robertlakatos/projects/1) · milestone *M1 – Emulator in the loop*.

| Task | Title | Issue | Status | PR |
| --- | --- | --- | --- | --- |
| T00 | Repository and GitHub setup | – | Done | [#13](https://github.com/robertlakatos/munro/pull/13) |
| T01 | Specification 0.2: several capsules, pod concept, no Geant4 | [#1](https://github.com/robertlakatos/munro/issues/1) | Done | [#14](https://github.com/robertlakatos/munro/pull/14) |
| T02 | Formal core in Lean 4 and test vectors | [#2](https://github.com/robertlakatos/munro/issues/2) | Done | [#15](https://github.com/robertlakatos/munro/pull/15) |
| T03 | Python core package and configuration | [#3](https://github.com/robertlakatos/munro/issues/3) | Done | [#16](https://github.com/robertlakatos/munro/pull/16) |
| T04 | Pod asset, scene tools and test scenes | [#4](https://github.com/robertlakatos/munro/issues/4) | Done | [#17](https://github.com/robertlakatos/munro/pull/17) |
| T05 | Physics models: specification, Lean proofs and test vectors | [#5](https://github.com/robertlakatos/munro/issues/5) | Done | [#18](https://github.com/robertlakatos/munro/pull/18) |
| T06 | Emulator core, CPU reference implementation | [#6](https://github.com/robertlakatos/munro/issues/6) | Done | [#19](https://github.com/robertlakatos/munro/pull/19) |
| T07 | ROS 2 node, scripted poses, end-to-end without Isaac Sim | [#7](https://github.com/robertlakatos/munro/issues/7) | Done | [#20](https://github.com/robertlakatos/munro/pull/20) |
| T08 | Deployment planner for k capsules | [#8](https://github.com/robertlakatos/munro/issues/8) | Done | [#21](https://github.com/robertlakatos/munro/pull/21) |
| T09 | Fast backend (NVIDIA Warp) with equivalence tests | [#9](https://github.com/robertlakatos/munro/issues/9) | Done | [#22](https://github.com/robertlakatos/munro/pull/22) |
| T10 | Reference data and validation (no Geant4) | [#10](https://github.com/robertlakatos/munro/issues/10) | Done | [#23](https://github.com/robertlakatos/munro/pull/23) |
| T11 | Isaac Sim extension | [#11](https://github.com/robertlakatos/munro/issues/11) | Todo | |
| T12 | Viewer, Isaac Sim quick-start and release 1.0 | [#12](https://github.com/robertlakatos/munro/issues/12) | In review (part; see below) | [#24](https://github.com/robertlakatos/munro/pull/24) |
| T13 | Live mapping demo | [#25](https://github.com/robertlakatos/munro/issues/25) | Done | [#26](https://github.com/robertlakatos/munro/pull/26) |
| T14 | Story demo: bridge, garage and park | [#27](https://github.com/robertlakatos/munro/issues/27) | Done | [#28](https://github.com/robertlakatos/munro/pull/28) |
| T15 | Story demo 2: reference beside the map, pod count, shielded neutrons | [#29](https://github.com/robertlakatos/munro/issues/29) | Done | [#30](https://github.com/robertlakatos/munro/pull/30) |
| T16 | Scatter before the acceptance test | [#31](https://github.com/robertlakatos/munro/issues/31) | In review | [#32](https://github.com/robertlakatos/munro/pull/32) |

Suggested order: T00 → T01 → T02 → T03 → T04 → T05 → T06 → T07 → T08 → T09 → T10 → T11 → T12.
Order chosen by the user after T10 (2026-12-24): T12 → T13 (live mapping demo) → human validation → T11.
After the T13 validation the user asked for a story demo first (2026-12-24): T14 → human validation → T11.
After the T14 review the user asked for demo improvements first (2026-12-25): T15 → human validation → T11.
After the T15 validation the user asked for a physics fix first (2026-12-26): T16 → T11.
T05 can start right after T02; T08 can run in parallel with T06–T07.

## T12 – delivered and deferred (QUESTIONS.md Q48)

Delivered: `python/cosmic_analysis` (pixel-pair telescope, open-sky expectation, per-pod sessions, heat maps), `ros2/cosmic_viewer` (node and Foxglove layout), `cosmic_bringup/launch/demo.launch.py` with `foxglove_bridge`, `docker compose up demo`, `docs/guides/viewer.md`, `docs/guides/isaac_sim_quickstart.md` (path b), and the regenerated validation report (no change).

Deferred until after T11 and the human validation: quick-start path (a) with the extension, the Isaac Sim smoke test with a screenshot, spec 1.0 (interface freeze: ADR and user approval) and the release v1.0.0.
