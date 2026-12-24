# Open questions

Add one entry per question. The user answers here or in the linked issue.

<!-- Template
## Qnn – <short title> (task TNN, date)
- Question:
- Options:
- Recommendation:
- Temporary choice in code (marked `# QUESTION(Qnn)`):
- Answer:
-->

## Q01 – Licence and maintainer (T00/T01)
- Question: which licence and which maintainer name/e-mail go into `package.xml` and `LICENSE`?
- Temporary choice: "All rights reserved", maintainer "TBD".
- Answer: deferred by the user (2026-12-23) until the system works end to end; placeholders stay.

## Q02 – Are physics tables (`*.h5`) versioned in git? (T00, 2026-12-23)
- Question: T00 ignores `*.h5` outside `tests/golden/` and `physics/reference/`, but CLAUDE.md §3 says precomputed tables are "stored as versioned HDF5", and the environment file references `tables/*.h5`. Should built tables be committed?
- Options: (a) do not commit tables; they are rebuilt by `tools/build_tables.py` (T06) and published as release assets; (b) commit them under a dedicated folder (e.g. `physics/tables/`) and un-ignore it; (c) store them with Git LFS.
- Recommendation: (a) while tables are small and fully reproducible from our own code; revisit in T06.
- Temporary choice in code (marked `# QUESTION(Q02)` in `.gitignore`): T00 rule as written.
- Answer:

## Q03 – Domain of the seed-derivation proof (T02, 2026-12-23)
- Question: spec §3/§7 declare `rng_seed` as `uint64`; T02 proves injectivity of the stream-key packing only for `seed < 2^32` (16 + 16 + 32 bits). Which is right?
- Options: (a) restrict `rng_seed` to `uint32` in spec 0.2 and the config validator; (b) keep `uint64` and prove injectivity of a 96-bit key (seed, component, capsule) before mixing; (c) keep both and document that seeds ≥ 2^32 are not covered.
- Recommendation (revised 2026-12-23): (a). With (b) the 96-bit key must be compressed to 64 bits, which can never be injective, so (b) gives only a probabilistic guarantee.
- Answer: (a), `rng_seed` is a `uint32` (user, 2026-12-23; ADR-0006, applied in T02).

## Q04 – Empty `capsule_id` vs. its pattern (T01, 2026-12-23)
- Question: ADR-0003 says an empty `capsule_id` gives the 0.1.0 names, but the pattern `^c[0-9]{2}$` does not allow an empty string.
- Options: (a) pattern `^(c[0-9]{2})?$`; (b) drop the empty case and always use a prefix.
- Recommendation: (a), keeps backward compatibility explicit; fix in T01.
- Answer: (a), pattern `^(c[0-9]{2})?$`; the empty id only for a single pod (user, 2026-12-23; applied in T01).

## Q05 – Parent frame of the pods: `map` or `world` (T01, 2026-12-23)
- Question: spec §3 parents `capsule_footprint` to `world`; ADR-0003 has the carrier publish `map → <capsule_id>/capsule_footprint`.
- Options: (a) `map` (REP 105 name, matches what a carrier's localisation publishes); (b) `world`; (c) `world → map` static identity, pods under `map`.
- Recommendation: (a) or (c); decide in T01.
- Answer: (a) `map` (user, 2026-12-23; applied in T01: spec §3, ADR-0003, CLAUDE.md §5).

## Q06 – Frame list and versioning of interface 0.2.0 (T01, 2026-12-23)
- Question: ADR-0003 prefixes only five frames (no `vehicle_mount`, `top_sensor_mount`, `front_sensor_mount`), while ADR-0004 removes the vehicle bay; it also calls the namespace move and the new `DetectorHousekeeping.capsule_id` field "additive", although under spec §2 changed topic names and a changed message definition would count as breaking. Spec §2 also requires "all topics under `/cosmic`".
- Options: (a) prefix every capsule frame, drop `vehicle_mount` from the pod, keep 0.2.0 as a minor bump because the empty-id default reproduces 0.1.0; (b) treat it as breaking and go to 1.0.0.
- Recommendation: (a), with the spec §2 namespace rule rewritten as `/<capsule_id>/cosmic`; decide in T01.
- Answer: (a): every pod frame prefixed, `vehicle_mount` and the sensor mounts dropped, 0.2.0 stays a minor version, spec §2 namespace rule rewritten (user, 2026-12-23; applied in T01).

## Q07 – Python version for the shared core (T01/T03, 2026-12-23)
- Question: spec §2 says the library runs on "the interpreter bundled with Isaac Sim"; CLAUDE.md §6 says Python 3.12 (system Python of Jazzy). If the Isaac Sim 6.2 interpreter differs, which is the floor?
- Recommendation: support both; set `requires-python` to the lower of the two once the Isaac Sim 6.2 version is checked in its documentation (T03/T11).
- Finding (T03, 2026-12-23): the Isaac Sim 6.2 documentation states "Isaac Sim requires Python 3.12" (https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_python.html), the same as ROS 2 Jazzy. T03 therefore sets `requires-python = ">=3.12"` and the ruff target to py312; T11 re-checks this against the installed Isaac Sim.
- Answer: Python 3.12 as the floor for ROS 2 Jazzy and Isaac Sim 6.2 (user, 2026-12-23); T11 re-checks it against the installed Isaac Sim.

## Q08 – Deck height of the pod (T01, 2026-12-23)
- Question: ADR-0004 replaces the vehicle bay with a 0.06 m base skirt but does not give the deck height above the foot.
- Options: (a) deck underside at 0.06 m (skirt replaces the bay; pod 0.825 m tall; neutron module 0.126 m above ground; neutron height range widened to 0.1–1.5 m); (b) deck stays at 0.215 m (all frame offsets unchanged); (c) ask the robot team first.
- Recommendation: (a).
- Answer: (a) (user, 2026-12-23; applied in T01: spec §3/§4, ADR-0004 amendments).

## Q09 – How are pods identified in a USD stage? (T04/T11, 2026-12-23)
- Question: the Isaac Sim extension (T11) reads pods "directly from the open stage", and the emulator must include each pod's own geometry (shell, dome) at its pose. Spec 0.2 does not say how a pod prim and its `capsule_id` are recognised in a stage.
- Options: (a) a token attribute `cosmic:capsuleId` on the pod root prim (additive schema change, minor version); (b) a naming convention for the prim path (e.g. `/World/pods/c01`); (c) only the emulator configuration lists pods, the stage is not inspected.
- Recommendation: (a), decided with an ADR in T04 before the extension needs it.
- Temporary choice: spec 0.2 is silent; listed as an open item in the spec appendix.
- Answer:

## Q10 – What is `positionsNeeded` in T02? (T02, 2026-12-23)
- Question: the T02 card lists `positionsNeeded` next to `capsulesNeeded`, but defines neither its inputs nor its formula. The number of positions n comes from the coverage planner (T08, greedy set cover), which is geometric and not a discrete formula.
- Options: (a) no `positionsNeeded` in Lean; n is an input, and the round count `roundsNeeded n k = ⌈n/k⌉` is defined and proven instead; (b) a lower bound such as `⌈v · A / a⌉` (coverage fold × area / field of view) on integers; (c) positions per capsule `⌈n/k⌉` (equal to `roundsNeeded` for the round-robin plan).
- Recommendation: (a); (b) can be added in T08 if the planner needs it.
- Temporary choice in code (marked `-- QUESTION(Q10)` in `formal/MunroFormal/CapsuleCount.lean`): (a).
- Answer: (a) (user, 2026-12-23): `n` is an input; the planner (T08) may add a geometric lower bound.

## Q11 – Version number of the seed-range change (T02, 2026-12-23)
- Question: ADR-0006 narrows the environment file (`rng_seed` to `uint32`, at least one capsule). Under spec §2 a narrowing is breaking, so it would raise the major version (1.0.0). No existing file is affected.
- Options: (a) 0.3.0 and a note in spec §2 that 0.x interfaces are drafts; (b) 1.0.0 now; (c) 0.3.0 as an exception recorded only in the changelog.
- Recommendation: (a). 1.0.0 is planned for the validated release (T12).
- Temporary choice: 0.3.0, with the breaking nature stated in the changelog and ADR-0006.
- Answer: (a) (user, 2026-12-23): 0.3.0; spec §2 states that 0.x interfaces are drafts.

## Q12 – YAML version of the environment file (T03, 2026-12-23)
- Question: spec §7 says the environment file is YAML but names no version. YAML 1.1 (PyYAML's default) and YAML 1.2 read some plain scalars differently: `1e-05` is a string in 1.1 and a float in 1.2; `yes`/`no`/`on`/`off` are booleans in 1.1 and strings in 1.2; `1:30` is the base-60 integer 90 in 1.1; `017` is octal in 1.1 and decimal in 1.2. A C++ reader (yaml-cpp) follows 1.2. Which rules apply?
- Options: (a) YAML 1.2 core schema; (b) YAML 1.1 as PyYAML reads it; (c) only values on which both agree, everything else is an error.
- Recommendation: (a), stated in spec §7 at the next interface change. Every file that is valid today reads the same; only files that rely on a 1.1 quirk change.
- Temporary choice in code (marked `# QUESTION(Q12)` in `cosmic_core/config.py`): (a); the loader also rejects duplicate keys.
- Answer: (a), YAML 1.2 core schema; duplicate keys are an error (user, 2026-12-23). Spec §7 states it at the next interface change.

## Q13 – Pressure as a time series file (T03, 2026-12-23)
- Question: the spec §7 example says `atmosphere.pressure_pa` "may be a time series file instead", but no file format, interpolation or time base is specified.
- Options: (a) only a number in interface 0.3; the time series format is specified with the emulator task that needs it (T06/T07) together with a minor version bump; (b) accept a string path now and leave its format open.
- Recommendation: (a). Accepting an unspecified file would make the interface depend on a format nobody has defined.
- Temporary choice in code (marked `QUESTION(Q13)` in the JSON Schema `$comment` and in `cosmic_core/config.py`): (a), the schema accepts only a number.
- Answer: (a), a number only in interface 0.3; the time series format comes with the task that needs it (user, 2026-12-23).

## Q14 – Which task reproduces the planner vectors? (T03, 2026-12-23)
- Question: the T03 acceptance criterion says "All Lean vectors reproduced exactly", but `capsules_needed.json`, `plans.json` and `check_plan.json` test the capsule count, schedule and plan validator, which belong to `cosmic_planner` (T08), not to `cosmic_core`.
- Options: (a) T03 reproduces the core vectors (`channel_map`, `seed_streams`, `config_rules`); T08 reproduces the planner vectors; a T03 test lists the owner of every vector file so none is forgotten; (b) put the plan validator into `cosmic_core` now.
- Recommendation: (a): it keeps the package boundaries of CLAUDE.md §4.
- Temporary choice: (a); `python/cosmic_core/tests/test_vectors.py::VECTOR_OWNERS` fails when a vector file has no owner.
- Answer: (a), the planner vectors are reproduced in T08 (user, 2026-12-23).

## Q15 – Skirt, foot and grip band geometry of the pod (T04, 2026-12-23)
- Question: spec §4 leaves the exact foot and grip band geometry to T04 "with the robot team", who are not involved yet. What goes into `cosmic_pod_v0.usda`?
- Options: (a) placeholders now: the skirt is a 10 mm aluminium ring (r 0.240–0.250 m, z 0–0.060 m) whose bottom face is the annular foot, and the grip band is a 6 mm aluminium ring outside the shell (r 0.250–0.256 m, z 0.42–0.48 m); replace them when the robot team decides; (b) leave skirt and band out until then.
- Recommendation: (a). The parts add ≈ 4 kg of aluminium and do not touch the view upward. All solids are watertight and touch their neighbours only at faces, so ray crossings pair up.
- Temporary choice in code (marked `QUESTION(Q15)` in `cosmic_scene/assets/pod.py`): (a).
- Answer:

## Q16 – Soil-moisture raster format and terrain conventions (T04, 2026-12-23)
- Question: spec §6 asks for "a single-band raster of volumetric water content (m³/m³), aligned to the terrain" but defines no file format and no georeference. It also does not say whether the raster is mandatory, which prim is the terrain, or which prim is the "stage root prim" for `cosmic:environmentConfig` (§7).
- Options: (a) a NumPy `.npz` archive with `vwc_m3_m3 [iy, ix]`, `origin_m` (lower-left corner in the terrain prim's own frame), `resolution_m` and `metadata_json`, written uncompressed with fixed timestamps; (b) GeoTIFF (needs GDAL or rasterio and a CRS convention).
- Further conventions in code: a terrain is any prim that carries one of the terrain attributes; `cosmic:soilMoistureDefault`, `cosmic:soilBulkDensity_kg_m3` and `cosmic:latticeWater_kg_kg` are required on it; the raster is optional and must lie inside the terrain's own xy extent with the cell size given by `cosmic:soilMoistureMapResolution_m`; the "stage root prim" is the default prim.
- Recommendation: (a) for v0, written into spec §6 with the next interface change; (b) only if real field data arrive as GeoTIFF (a converter can then produce (a)).
- Temporary choice in code (marked `QUESTION(Q16)` in `cosmic_scene/raster.py`): (a) and the conventions above.
- Answer:

## Q17 – Material of people in the test scenes (T04, 2026-12-23)
- Question: `person_near_detector` and `crowd` need a body material, but the library of spec §6 has no tissue entry.
- Options: (a) `water` (a body is ≈ 60–70 % water; soft tissue has a density of ≈ 1.03 g/cm³ and ≈ 10 % hydrogen by mass, close to water's 11.2 %); (b) add an ICRU soft-tissue entry to the library, which is an interface change (spec §6, minor version, ADR).
- Recommendation: (a) for the v0 test scenes; consider (b) with the neutron model in T05/T06 if the hydrogen difference matters.
- Temporary choice in code (marked `QUESTION(Q17)` in `cosmic_scene/scenes.py`): (a), a water cylinder of radius 0.11 m and height 1.75 m (≈ 66 kg).
- Answer:
