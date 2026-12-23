# T04 – Pod asset, scene tools and test scenes

**Goal:** the pod asset (ADR-0004), a USD scene validator, and the test scenes all later tests use.
**Depends on:** T03  **Labels:** `scene`

## Deliverables
1. Refactor `assets/cosmic_v0/build_*.py` into `python/cosmic_scene/assets/` (typed, tested); generate `cosmic_pod_v0.usda/.glb/.stl` (no vehicle bay, base skirt, grip band). Keep the old files.
2. `cosmic_scene.usd`: load a stage, resolve `cosmic:*` attributes with inheritance and library defaults (spec §6), world-space triangle meshes per material, guide prims ignored, open shells with `shellThickness_m`, terrain moisture raster.
3. `cosmic_scene.validate` + CLI `cosmic-scene check <stage>`: untagged geometry, non-watertight meshes without thickness, unknown material ids, bad units/up-axis, missing environment file, raster misalignment. Exit code ≠ 0 on errors.
4. `scenes/`: `open_sky`, `slab` (0.40 m concrete), `slab_void` (same with a 1.0 × 0.5 × 0.2 m void), `bridge_underpass`, `soil_dry`, `soil_wet`, `soil_patchy` (rasters as GeoTIFF or NumPy `.npz` with metadata), `person_near_detector`, `crowd`. Each with `cosmic_environment.yaml` and a README line describing its purpose.

## Acceptance criteria
- [ ] Validator passes on all scenes and on the pod asset; a deliberately broken scene triggers every error class (tests).
- [ ] Assets regenerate byte-identically from the scripts (CI check).
