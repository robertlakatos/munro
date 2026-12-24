# T13 – Live mapping demo

**Goal:** watch, in accelerated time, a carrier place pods under a structure or drive a pod across a field, and see the muon density map and the soil-moisture map form from the raw detector data. Runs without Isaac Sim, without ROS and without Docker (a plain `uv` environment), so it can be validated by a human before T11.
**Depends on:** T06, T08, T12  **Labels:** `physics`, `docs`

## Deliverables
1. `cosmic_analysis.mapping`: map reconstruction from raw records only. It never reads truth.
   - **Soil moisture:** neutron counts per housekeeping interval are corrected (pressure, humidity, module height; `docs/physics_models.md` §4) and inverted with the calibration function. N0 comes from the environment file and is `needs_measurement`. The soil bulk density and lattice water are site calibration data. Each θ estimate is spread on a grid with the footprint's radial weight. Outputs are the θ map and a weight (confidence) map.
   - **Muon density:** at every measurement position, each telescope cell (T12) is back-projected along its direction onto a horizontal plane at the structure height. The transmission deficit or excess is accumulated, weighted by the expected counts. Positions combine into one map. Outputs are the relative transmission map and its coverage.
2. A ROS-free live runner, `cosmic-live`:
   - It runs the emulator on a scenario or a `cosmic-plan` campaign, paced by a speed factor (simulation seconds per wall-clock second).
   - It feeds the records to the mappers and serves Foxglove over WebSocket with the `foxglove-sdk` (MIT). Optionally it writes an MCAP file.
   - Content: a 3D scene with the structures, a placeholder carrier, the pods, both maps and the neutron trail; per-pod heat maps; rates and summaries.
   - It comes with a Foxglove layout.
3. Demo scenarios:
   - (a) imaging under `slab_void` with a k-pod campaign from `cosmic-plan`;
   - (b) a lawn-mower drive over `soil_patchy`.
   - Both use demo environment files with a higher `time_acceleration`, so the maps form within minutes.
4. The placeholder carrier is drawn at the pod it carries (ADR-0004: the real carrier comes from the robot team).
5. Checks against truth, in test code only:
   - θ map against the scene's moisture raster, weighted by the footprint along the track (Q53);
   - muon map maximum against the void position.
   The demo may show a truth overlay, clearly labelled, loaded by the runner, not by the mappers.
6. `docs/guides/live_demo.md`: how to start it, what the panels show, how to read the maps, known limits.

## Acceptance criteria
- [ ] `uv run cosmic-live imaging` and `uv run cosmic-live field` start on a machine without ROS, Docker or a GPU. Foxglove at `ws://localhost:8765` shows the carrier moving and the maps forming within five minutes of wall-clock time.
- [ ] Field demo (fixed seed): RMSE of the θ map against the footprint-weighted truth along the track ≤ 0.05 m³/m³ (QUESTIONS.md Q53: the footprint of ≈ 190 m smooths the raster, so its own RMSE is ≈ 0.07 at any cell size).
- [ ] Imaging demo (fixed seed): the maximum of the muon map lies within 0.5 m (horizontal) of the void centre.
- [ ] Determinism: same seed, scene and scenario ⇒ identical maps (maps depend on simulation time only, never on wall-clock pacing).
- [ ] `cosmic_analysis.mapping` imports nothing from truth records; coverage of `cosmic_analysis` ≥ 90 %.
- [ ] All CLAUDE.md §7 gates pass.

## Out of scope
- The ROS 2 variant of the maps (the same mappers in `cosmic_viewer`): after the human validation.
- Isaac Sim (T11).
