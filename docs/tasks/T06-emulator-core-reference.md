# T06 – Emulator core, CPU reference implementation

**Goal:** `python/cosmic_emulator` that turns (scene, capsule poses, time step) into raw events exactly as defined in spec §5 – simple, readable, correct first; fast later (T09).
**Depends on:** T04, T05  **Labels:** `emulator`

## Deliverables
1. **Physics models and tables:** implement exactly the models of `docs/physics_models.md` (T05) in `cosmic_emulator.models` – one function per model, typed, with the citation in the docstring. Precomputed tables (E_min per material, angular/energy sampling tables, neutron weighting) are built by `tools/build_tables.py` from these functions into HDF5 with metadata (`provenance: own_model`, `model_version`, `sources`, `geometry_hash`). Every function must reproduce the Lean physics vectors of T05 within the tolerances stated there.
2. **Muon pipeline:** sample (direction, energy) per capsule from its RNG stream → trace the ray upward through the scene (`cosmic_scene` ray queries) → opacity per material → survival from E_min → multiple scattering (Highland) → tracker hits per bar → `MuonEvent` + `MuonTruth` as plain dataclasses (no ROS types).
3. **Neutron pipeline:** footprint-weighted moisture around the module (height from the pose), expected rate with pressure/humidity/intensity corrections, Poisson sampling per time step, PSD values incl. background → `NeutronPulse` + `NeutronTruth`.
4. **Housekeeping** values, time acceleration and `exposure_time_ns` per spec §3.
5. **Scene object poses** may change between steps (API ready, unused in v0). Several capsules per emulator instance.
6. Command-line runner `cosmic-emulate --scene ... --poses poses.csv --duration-s ... --out run.parquet` for tests without ROS.

## Acceptance criteria
- [ ] Physics sanity tests: open-sky rate consistent with the source model; slab lowers the rate; `slab_void` shows a statistically significant excess in the void direction; wet soil gives fewer neutron counts than dry; pressure correction sign correct.
- [ ] Determinism test (byte-identical output for equal inputs).
- [ ] All T05 physics vectors reproduced within tolerance.
- [ ] Coverage ≥ 90 %, mypy strict.
