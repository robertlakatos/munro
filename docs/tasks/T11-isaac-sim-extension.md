# T11 – Isaac Sim extension

**Goal:** the same emulator running inside Isaac Sim as an extension, for the Isaac Sim team, while the external ROS 2 node (T07) remains the tested reference path.
**Depends on:** T07, T09  **Labels:** `isaac`

## Deliverables
1. `isaac/munro.cosmic/` extension following the Isaac Sim 6.2 extension template (check the installed version's documentation; do not guess API names): reads pods and materials directly from the open stage, takes pod poses from their prims each physics step, runs the shared core with the Warp backend on the GPU, and publishes the same topics through the Isaac Sim ROS 2 bridge (names and QoS per spec §5 and ADR-0003).
2. A thin adapter layer is the only code that imports `omni.*`/`isaacsim.*`; everything else is the shared core. Unit tests run with these modules mocked.
3. UI panel: capsule list, rates, start/stop, time acceleration, seed.
4. Equivalence: with the same seed and trajectory, the extension and the external node produce statistically equivalent streams (same tests as T09).
5. Packaging and install guide `docs/guides/isaac_sim_extension.md`.

## Acceptance criteria
- [ ] CI: lint, mypy and mocked unit tests pass without Isaac Sim.
- [ ] On a machine with Isaac Sim 6.2 (yours or the Isaac Sim team's): the extension loads, the sample scene publishes data, and the equivalence script passes. Attach a screenshot and the script output to the PR; if no such machine is available, mark this criterion as pending and hand the guide to the user.
