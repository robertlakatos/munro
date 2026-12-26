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
- Answer: (a), decided by the agent under the user's delegation of 2026-12-24 (T06). The tables under `tables/` are not committed: `tools/build_tables.py` rebuilds them byte for byte from our own code and the checksummed PDG files (Q27), and CI rebuilds them in every run.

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
- Answer: recommendation accepted (user, 2026-12-24).

## Q16 – Soil-moisture raster format and terrain conventions (T04, 2026-12-23)
- Question: spec §6 asks for "a single-band raster of volumetric water content (m³/m³), aligned to the terrain" but defines no file format and no georeference. It also does not say whether the raster is mandatory, which prim is the terrain, or which prim is the "stage root prim" for `cosmic:environmentConfig` (§7).
- Options: (a) a NumPy `.npz` archive with `vwc_m3_m3 [iy, ix]`, `origin_m` (lower-left corner in the terrain prim's own frame), `resolution_m` and `metadata_json`, written uncompressed with fixed timestamps; (b) GeoTIFF (needs GDAL or rasterio and a CRS convention).
- Further conventions in code: a terrain is any prim that carries one of the terrain attributes; `cosmic:soilMoistureDefault`, `cosmic:soilBulkDensity_kg_m3` and `cosmic:latticeWater_kg_kg` are required on it; the raster is optional and must lie inside the terrain's own xy extent with the cell size given by `cosmic:soilMoistureMapResolution_m`; the "stage root prim" is the default prim.
- Recommendation: (a) for v0, written into spec §6 with the next interface change; (b) only if real field data arrive as GeoTIFF (a converter can then produce (a)).
- Temporary choice in code (marked `QUESTION(Q16)` in `cosmic_scene/raster.py`): (a) and the conventions above.
- Answer: recommendation accepted (user, 2026-12-24).

## Q17 – Material of people in the test scenes (T04, 2026-12-23)
- Question: `person_near_detector` and `crowd` need a body material, but the library of spec §6 has no tissue entry.
- Options: (a) `water` (a body is ≈ 60–70 % water; soft tissue has a density of ≈ 1.03 g/cm³ and ≈ 10 % hydrogen by mass, close to water's 11.2 %); (b) add an ICRU soft-tissue entry to the library, which is an interface change (spec §6, minor version, ADR).
- Recommendation: (a) for the v0 test scenes; consider (b) with the neutron model in T05/T06 if the hydrogen difference matters.
- Temporary choice in code (marked `QUESTION(Q17)` in `cosmic_scene/scenes.py`): (a), a water cylinder of radius 0.11 m and height 1.75 m (≈ 66 kg).
- Answer: recommendation accepted (user, 2026-12-24).

## Q18 – Total or kinetic energy in the muon flux formula (T05, 2026-12-23)
- Question: Guan et al. (2015) write the flux as a function of "the muon energy in GeV", without saying whether it is total or kinetic energy. The difference (0.106 GeV) matters below a few GeV.
- Options: (a) total energy E, as in the Gaisser formula this fit extends (PDG Eq. 30.4); transport converts with T = E − m_μc²; (b) kinetic energy.
- Recommendation: (a). The Gaisser form is a high-energy formula, where both readings agree. T10 compares the low-energy end with measured spectra.
- Temporary choice in code (marked `QUESTION(Q18)` in `formal/MunroFormal/Phys/Muon.lean`; T06 copies the marker): (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q19 – Name of the muon generator (T05, 2026-12-23)
- Question: the spec §7 example uses `muon_generator: "ecomug_sea_level"`, while the allowed names are defined in `docs/physics_models.md`. EcoMug is a third-party generator, but ADR-0005 requires our own implementation, here of Guan et al. (2015).
- Options: (a) canonical name `guan2015_sea_level`; accept `ecomug_sea_level` as an alias for the same model in interface 0.3.0, and change the spec example and the test scenes with the next interface change; (b) keep the name `ecomug_sea_level`; (c) change the example now (an interface edit).
- Recommendation: (a). It keeps every 0.3.0 file valid and stops implying that EcoMug is used.
- Temporary choice (documented in `docs/physics_models.md` §2.1; T06 implements it): (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q20 – Altitude and latitude dependence of the muon flux (T05, 2026-12-23)
- Question: the task card asks for altitude and latitude handling of the muon source. Guan et al. (2015) is a sea-level parametrisation, and none of the sources read gives a low-altitude or geomagnetic correction for muons.
- Options: (a) no correction in v0; a site normalisation factor flagged `needs_measurement`, set from an open-sky calibration run (T10); (b) find and verify a published altitude parametrisation in T10 and add it as a new model version.
- Recommendation: (a) now and (b) in T10. The default site (150 m, 47.5° N) is close to sea-level conditions.
- Temporary choice (`docs/physics_models.md` §2.2): (a). `site.altitude_m` and `site.latitude_deg` are not applied to muons, and `cosmic_ray.intensity_scale` scales only neutrons.
- Answer: recommendation accepted (user, 2026-12-24).

## Q21 – Pressure correction: direction and attenuation length (T05, 2026-12-23)
- Question: Zreda et al. (2012), Eq. 5, give f_P = exp((P₀ − P)/L) and say the raw count is multiplied by it. That contradicts their Sect. 2.1, where intensity falls with pressure. The corrigendum fixes only figure captions. L "varies progressively between ∼128 g cm⁻² at high latitudes and 142 g cm⁻² at the equator" (Desilets and Zreda 2003, not read).
- Options: direction: (a) use exp((P₀ − P)/L) as the *forward* factor on the expected rate, which matches the physical statement; (b) the literal reading. Value: (c) L = 135 g/cm², the midpoint, flagged `needs_measurement`; (d) a latitude-dependent L from Desilets and Zreda (2003) once that paper has been read.
- Recommendation: (a) and (c). Over the ±30 hPa of ordinary weather, 128 or 142 instead of 135 changes f_P by about 1.5 %.
- Temporary choice in code (marked `QUESTION(Q21)` in `formal/MunroFormal/Phys/Neutron.lean`): (a) and (c).
- Answer: recommendation accepted (user, 2026-12-24).

## Q22 – Reference humidity of N₀ (T05, 2026-12-23)
- Question: the water-vapour factor 1 + 0.0054 (ρ_v − ρ_v,ref) needs a reference humidity, but the environment file has only the current `atmosphere.absolute_humidity_g_m3`.
- Options: (a) ρ_v,ref = 0 g/m³, so `neutron.n0_counts_per_hour` refers to dry air; (b) a new key `atmosphere.reference_absolute_humidity_g_m3`, which is an interface change.
- Recommendation: (a) for v0. It keeps the interface unchanged, and a measured N₀ can be converted to dry air with the same factor.
- Temporary choice in code (marked `QUESTION(Q22)` in `formal/MunroFormal/Phys/Vectors.lean`): (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q23 – Dependence of the neutron signal on detector height (T05, 2026-12-23)
- Question: the spec indexes the neutron kernel by detector height (0.1–1.5 m), but no source read quantifies how count rate or footprint change with height. Köhli et al. (2015) simulated a detector at 2 m.
- Options: (a) height factor 1 and a height-independent footprint on [0.1, 1.5] m, flagged `needs_measurement`, with the height kept as a table axis; outside the range, clamp to the nearest end and warn once per pod; (b) raise an error outside the range; (c) wait for a source or measurement.
- Recommendation: (a). The table axis stays in place for measured or simulated values, and pods lifted briefly do not stop the emulator.
- Temporary choice (`docs/physics_models.md` §4.5 and §4.6; T06 marks it in code): (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q24 – Sources that could not be read (T05, 2026-12-23)
- Question: Desilets et al. (2010) and Rosolem et al. (2013) returned HTTP 403. Lynch and Dahl (1991) and Desilets and Zreda (2003) were not attempted (paywalled or not needed). Their content is used only as restated in accessible papers (Zreda et al. 2012, Schrön et al. 2017, PDG), and the restating paper is cited each time.
- Options: (a) accept the restatements; (b) the user supplies copies through institutional access, and T10 re-checks the numbers against the originals.
- Recommendation: (b) for T10; (a) until then.
- Temporary choice: (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q25 – Validity range of the Highland formula (T05, 2026-12-23)
- Question: the PDG 2024 (and 2020) review gives no numeric validity range in x/X₀ for Eq. 34.16. The original (Lynch and Dahl 1991) was not read.
- Options: (a) use the formula wherever its bracket is positive (t/β² > e^{−1/0.038}), set θ₀ = 0 below that, and validate thin and thick scatterers in T10; (b) read Lynch and Dahl (1991) and adopt their range.
- Recommendation: (a) now, (b) in T10.
- Temporary choice in code (`formal/MunroFormal/Phys/Muon.lean`, `highland`): (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q26 – Materials without their own PDG muon table (T05, 2026-12-23)
- Question: the PDG muon tables have no entry for `soil_dry`, `lif_zns_scintillator`, `lifepo4_battery` or exactly `steel` and `fr4_pcb`.
- Options: (a) proxies: steel → iron, fr4_pcb → G10, and for soil_dry, lifepo4_battery (both → standard rock) and lif_zns_scintillator (→ LiF) the proxy range scaled by the Z/A ratio, the leading dependence of the Bethe equation (PDG Eq. 34.5); (b) compute our own tables from the Bethe equation and the radiative cross sections (a much larger task).
- Recommendation: (a), flagged as estimates. These materials are thin or have densities close to their proxies; the spec already marks them ≈.
- Temporary choice (`docs/physics_models.md` §3.2; T06 implements and marks it): (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q27 – Redistribution of the PDG muon tables (T05, 2026-12-23)
- Question: may the PDG `muE_*.txt` files be committed to this public repository? Their licence was not checked.
- Options: (a) do not commit them; T06 downloads the 2024 files and checks the SHA-256 sums listed in `docs/physics_models.md` §3.2; (b) commit them once their licence allows it.
- Recommendation: (a). It is reproducible and needs no licence decision.
- Temporary choice: (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q28 – Unit of soil moisture in the footprint functions (T05, 2026-12-23)
- Question: Schrön et al. (2017) say their default unit is volumetric percent. Their Appendix A refers to Köhli et al. (2015), Appendix A, which states "g/m³ and m³/m³", and the fitted exponents only make sense for a fraction.
- Options: (a) θ in m³/m³ and h in g/m³; (b) volumetric percent.
- Recommendation: (a). With (a) the generated R86 (97–214 m) and D86 (≈ 89 cm in dry soil) agree with the ranges the papers report. With (b) the exponentials vanish.
- Temporary choice in code (marked `QUESTION(Q28)` in `formal/MunroFormal/Phys/Neutron.lean`): (a).
- Answer: recommendation accepted (user, 2026-12-24).

## Q29 – Lower energy limit of the muon source (T06, 2026-12-24)
- Question: the flux formula uses the total energy (Q18), but the default `cosmic_ray.muon_energy_min_gev` is 0.1 GeV, below the muon mass of 0.10566 GeV. What is the lower limit of generation?
- Options: (a) max(`muon_energy_min_gev`, m_μc²); (b) read the configured limit as kinetic energy; (c) reject configurations below m_μc².
- Recommendation: (a). It keeps the environment file valid and changes the plane rate by 0.2 % (134.06 instead of 134.33 m⁻² s⁻¹).
- Temporary choice in code (marked `QUESTION(Q29)` in `python/cosmic_emulator/src/cosmic_emulator/muon_source.py`): (a).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q30 – Where the tables are found, and the neutron kernel table (T06, 2026-12-24)
- Question: spec §7 names the tables by relative paths (`tables/neutron_kernel_v0.h5`) without saying relative to what. The reference backend also evaluates the footprint model directly, so it does not need the kernel table.
- Options: (a) relative to the environment file first, then to a tables root (CLI `--tables-root`, default the working directory); the kernel table is built and version-checked, used by the fast backend (T09); (b) relative to the environment file only; (c) relative to the repository root only.
- Recommendation: (a). The test scenes keep their environment files unchanged, and one `tables/` folder at the repository root serves every scene.
- Temporary choice in code (marked `QUESTION(Q30)` in `python/cosmic_emulator/src/cosmic_emulator/loader.py`): (a). A missing or stale kernel table is logged as a warning by the reference backend.
- Answer: (a), decided by the agent under the user's delegation (2026-12-24). T09 does not interpolate the kernel table either (Q41).

## Q31 – Housekeeping values without a model: relative humidity and SiPM bias (T06, 2026-12-24)
- Question: `DetectorHousekeeping` has `relative_humidity` and `sipm_bias_v`. The environment file gives absolute humidity and temperature, but converting them needs a saturation vapour pressure formula, and the WMO guide that defines one could not be read (its page did not render). The SiPM bias is a hardware value.
- Options: (a) `relative_humidity` = NaN (unknown, the ROS convention for missing values) and `sipm_bias_v` = 0.0, both logged as not simulated; (b) a Magnus-type formula quoted from memory; (c) a new configuration key.
- Recommendation: (a) until a readable source for the saturation formula is found (T10). (b) would be invented physics, and (c) changes a frozen interface.
- Temporary choice in code (marked `QUESTION(Q31)` in `emulator.py` and `tables.py`): (a).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q32 – Generation plane of the muons and the pods' own geometry (T06, 2026-12-24)
- Question: `docs/physics_models.md` §2.4 places the source plane "above everything that can shield the pod" and leaves the choice of the plane to T06. Spec §1 and Q09 say the emulator includes each pod's own geometry at its pose.
- Options: (a) generate on a horizontal plane through the top of the tracker, covering every line that crosses the top plane up to θ_max, and trace each line upward through the scene; place the pod asset at every capsule's pose as part of the scene; (b) one plane above the whole scene.
- Recommendation: (a). The sky flux is uniform over horizontal planes, so (a) samples the same lines as (b) but with a 0.3 m² instead of a ≥ 36 m² plane, which is about 100 times faster. Pods then shadow each other like other objects.
- Temporary choice in code (marked `QUESTION(Q32)` in `python/cosmic_emulator/src/cosmic_emulator/emulator.py`): (a); §2.4 of the model document now says so.
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).
- Correction (T16, 2026-12-26): the first implementation did not trace lines that miss the tracker's three planes, and §2.4 claimed this "changes nothing". That was wrong. Scattering (§3.4) turns a muon into the acceptance as well as out of it, so testing the acceptance on the unscattered line lost every muon scattered in: −2.5 %, −2.7 % and −3.4 % in event rate under 0.3, 0.4 and 0.8 m of concrete, found in the user's T15 review. Since model 0.5.0 every generated muon is traced and scattered first, then tested. The generation rectangle still holds every line that can pass, because scattering turns each line about its point on the plane and every line through the top and bottom planes is inclined by at most 58.7° (a margin for strongly tilted pods covers the rest; tested). Choice (a) itself stands.

## Q33 – `event_id` of truth messages without an event (T06, 2026-12-24)
- Question: spec §5 says `MuonTruth.event_id` "matches MuonEvent.event_id". Muons that are absorbed in the scene, or that give no 3-plane coincidence after scattering and thresholds, have truth but no event.
- Options: (a) events count 0, 1, 2, … without gaps; truth without an event uses 2⁶³ + its own counter; (b) one counter for both, so the event stream has gaps; (c) no truth for muons without an event.
- Recommendation: (a). With (b) onboard software could count absorbed muons from the gaps, which leaks simulation truth (CLAUDE.md §5 rule 8). With (c) `reached_detector = false` would never appear.
- Temporary choice in code (marked `QUESTION(Q33)` in `emulator.py`): (a). Truth is published for every muon whose straight line crosses all three planes.
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).
- Extension (T16, 2026-12-26): since every muon is scattered before the 3-plane test (Q32), an event can come from a muon whose straight line misses a plane. Truth is now published for every muon whose straight line crosses all three planes (as before) **and** for every muon that reaches the detector and whose scattered line crosses them. For such a scattered-in muon the fields keep their spec §5 meaning: `direction` is the travel through the scene before scattering (the line whose opacity the muon measured), `entry_point` is where that line crosses the top tracker plane (the point scattering turns it about), `reached_detector` is true, and `material_ids`, `path_lengths_m` and `opacity_kg_m2` describe that line. The message, the spec text and the topics are unchanged; only this selection rule changed. Consumers that want the old set select the truths whose straight line crosses all three planes (the golden test does).

## Q34 – Timing of housekeeping, neutron truth and the reported rates (T06, 2026-12-24)
- Question: spec §5 gives "1 Hz" for housekeeping and neutron truth and defines `muon_rate_hz` as the "raw coincidence rate over the last second", without saying which clock.
- Options: (a) publish at simulated seconds 0, 1, 2, …; rates are counts since the previous housekeeping message divided by the exposure time in between, i.e. physical rates as on the real detector; (b) rates per simulated second, i.e. `time_acceleration` times higher.
- Recommendation: (a). The real detector reports physical rates, and `time_acceleration` = 1 there.
- Temporary choice in code (marked `QUESTION(Q34)` in `emulator.py`): (a). The first step of a run starts the exposure clock and produces no events.
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q35 – NumPy of the ROS 2 Python (T07, 2026-12-24)
- Question: the pure packages declared `numpy>=2.5`. The ROS 2 Jazzy message packages, e.g. `sensor_msgs/Imu` with its fixed-size arrays, are compiled against the system NumPy 1.26 of Ubuntu 24.04. Extensions built for NumPy 1.x do not load under NumPy 2. CLAUDE.md §6 asks for a virtual environment with system site packages for the ROS side.
- Options: (a) lower the floor to `numpy>=1.26` and install into the ROS virtual environment with the constraints `numpy<2` and `pyarrow<26` (`ros2/constraints-jazzy.txt`; pyarrow 26 needs NumPy 2). The uv workspace keeps NumPy 2 for development, and CI runs the whole pure test suite on both; (b) rebuild the ROS message packages against NumPy 2 in a source workspace; (c) run the emulator in a separate process with NumPy 2 and bridge the messages.
- Recommendation: (a). There is no interface change and no rebuild of ROS. All 348 tests pass unchanged with NumPy 1.26.4 and pyarrow 25.
- Temporary choice in code: (a); `tools/setup_ros_venv.sh` creates the environment and fails if NumPy 2 shadows the system NumPy.
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q36 – Who publishes `/<p>cosmic/imu` in simulation (T07, 2026-12-24)
- Question: spec §5 lists `/<p>cosmic/imu` (100 Hz, `<p>imu_link`), published by the "IMU on tracker", and T07 asks for all topics of ADR-0003. No IMU model is specified, and without Isaac Sim nothing else could publish it.
- Options: (a) the emulator node publishes an ideal IMU derived from the pod pose on a 100 Hz grid of simulation time (orientation, body rate from consecutive orientations, specific force from the second difference of the `imu_link` origin plus standard gravity), without noise or bias (`needs_measurement`), and with zero covariances, which means "unknown" in `sensor_msgs/Imu`; (b) leave the IMU to Isaac Sim's sensor and omit the topic without it; (c) publish only orientation.
- Recommendation: (a). The topic list then matches the spec in every setup. The model is pure kinematics (`docs/physics_models.md` §5.4). T11 can switch it off in favour of Isaac Sim's IMU if the robot team prefers.
- Temporary choice in code: (a) (`cosmic_emulator.imu`).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q37 – What "reproducible bag" means (T07, 2026-12-24)
- Question: the T07 acceptance criterion asks for a reproducible recorded bag. A rosbag2 file holds receive timestamps and the interleaving of topics, and neither is deterministic. The IMU topic is best effort (spec §5), so the recorder may drop a sample.
- Options: (a) reproducible = every reliable pod topic carries identical messages in the same order, compared field by field after deserialization (the CDR serializer leaves its alignment padding bytes uninitialized, so the serialized bytes of equal messages can differ); the best-effort IMU topic is compared by content (≥ 95 % common messages); (b) a byte-identical bag file (not achievable with rosbag2); (c) compare message counts only.
- Recommendation: (a). The emulator side is made deterministic in three ways:
  - work runs on fixed grids of simulation time;
  - poses come from `/tf` at exactly those times;
  - the clock starts only after three things are true: the emulator's publishers exist, the emulator subscribes to `/clock`, and the recorder subscribes to every pod topic. The recorder runs without `--use-sim-time`, because with it rosbag2 subscribes only after the first non-zero `/clock`.
  - `/tf` is reliable with `KEEP_ALL` on the player and in the emulator: a lost pose sample would make tf2 interpolate between its neighbours, and the poses, and with them the events, would differ between runs.
- Temporary choice in code: (a) (`cosmic_bringup/test/test_emulation_launch.py`).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q38 – Who publishes the fixed pod frames on `/tf_static` (T07, 2026-12-24)
- Question: spec §3 says that "all other pod frames follow from the asset", but nothing publishes `<p>capsule_footprint → <p>detector_mount → …` on `/tf`. The `header.frame_id` values of the detector topics cannot be resolved without them.
- Options: (a) the emulator node publishes them on `/tf_static` from `cosmic_core.frames` (parameter `publish_pod_frames`, default true), as the real pod's driver would; (b) a `robot_state_publisher` with a pod URDF; (c) leave it to Isaac Sim.
- Recommendation: (a). The frames come from the single source that the emulator already uses, and the parameter lets T11 turn it off if Isaac Sim publishes them.
- Temporary choice in code: (a).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q39 – Carrier model and planning defaults of `cosmic-plan` (T08, 2026-12-24)
- Question: the carrier is owned by the robot team. Its capacity, speed and handling times are unknown, as are the survey's measurement time per position and the move time used in the capsule formula. T08 needs values to plan with.
- Options:
  - (a) the carrier carries one pod at a time and drives straight lines; obstacles are left to the robot's navigation. Placeholders, flagged `needs_measurement` in the plan file: 0.5 m/s, 60 s per pick, 60 s per place. Planning defaults: 24 h measurement per position, 600 s move per position, coverage fold v = 2, 0.5 m candidate grid, 0.25 m target cells, 0.10 m clearance. All of them are command-line options;
  - (b) a carrier that holds all k pods at once;
  - (c) no defaults; every value required on the command line.
- Recommendation: (a). One pod at a time is the conservative assumption: its routes are never shorter than those of a larger carrier. The defaults only make the command usable.
- Temporary choice in code (marked `QUESTION(Q39)`): (a) (`cosmic_planner.route`, `cosmic_planner.cli`).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q40 – Field of view and site model of the coverage step (T08, 2026-12-24)
- Question: T08 defines the field of view as a ≈ π(h·tan θ_max)² "at structure height h". It does not say which θ_max, from where h is measured, or how the structure to image is told apart from obstacles in a scene.
- Options: (a) the three choices below; (b) a separate imaging angle in the environment file (an interface change); (c) the user gives the target area by hand.
  - **θ_max:** the environment file's `cosmic_ray.muon_theta_max_deg` by default, overridable per plan. 80° gives very wide fields of view, so the README shows smaller values for imaging.
  - **h:** measured from `<p>muon_detector_link` of a pod on the floor (spec §3) to the lowest face of the structure.
  - **Structure:** prims whose lowest point is above the pod height (0.825 m) are the structure to image. Other prims that reach into the pod's height range are obstacles, enlarged by their bounding boxes, a conservative test.
- Recommendation: (a). No interface change is needed, and the parameters are explicit.
- Temporary choice in code (marked `QUESTION(Q40)` in `cosmic_planner.coverage`): (a).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q41 – Warp backend: equivalence, the neutron kernel table and static checks of kernels (T09, 2026-12-24)
- Question: T09 asks for "the same physics ... without changing results", with identical streams where possible and statistical equivalence elsewhere. It does not say:
  - which parts move to Warp;
  - whether the Warp backend interpolates the neutron kernel table (Q30 planned that);
  - how kernels, which are Warp's language rather than Python, pass `mypy --strict` and the coverage gate.
- Options:
  - (a) the scope set out below;
  - (b) the whole step on the device, with the neutron kernel table and the range tables in kernels: faster, but no identical stream;
  - (c) keep kernels out of the repository until T11.
- Option (a) in detail:
  - **Kernels:** ray hits on a bounding-volume hierarchy over the reference's triangle chunks, bar crossings, muon sampling and hit generation, all in float64 with the reference's formulas.
  - **Random numbers:** `rng=host` (default) draws them from the reference streams, so the stream is identical; `rng=device` draws them in kernels and is statistically equivalent.
  - **Neutron model:** stays the reference evaluation for every backend, cached per pose, instead of interpolating the kernel table, so `rng=host` keeps the identical stream.
  - **Static checks:** the kernel module has a mypy override (`ignore_errors`), and kernel bodies are excluded from coverage. Both are checked by the equivalence tests; the host-side backend stays strict and covered.
- Recommendation: (a). It meets "without changing results" literally where it can, and it keeps the kernels shareable with T11.
- Temporary choice in code (marked `QUESTION(Q41)` in `python/pyproject.toml`): (a).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q42 – Which reference data may be committed (T10, 2026-12-24)
- Question: T10 asks for reference datasets with their terms, and "if a dataset's terms do not allow redistribution, store only a download script and the checksum". The sources have different terms: BESS-TeV is © Elsevier, with arXiv's licence granted to arXiv only; PDG 2024 is CC BY 4.0; PDG 2022 is CC BY-NC 4.0; Köhli 2015 and Felsenkeller 2019 use arXiv's non-exclusive licence; Zreda 2012 is CC BY 3.0.
- Options:
  - (a) commit only the few published numbers a check needs, each in a `values.json` with citation and a `SOURCE.md`; whole tables that grant no redistribution (BESS-TeV), or that are large and already fetched by the emulator (PDG muon tables), stay download-only with SHA-256;
  - (b) commit every table as CSV;
  - (c) download everything at validation time.
- Recommendation: (a). Single published values with a citation are facts. Only the table whose terms are unclear stays outside the repository. The BESS-TeV download checks two digests: the arXiv PDF, and the CSV extracted from it (`pdftotext -layout` plus a parser that must find all 65 rows). The CSV digest still holds if arXiv re-renders the PDF.
- Temporary choice (in `physics/reference/README.md` and `physics/validation/reference_data.py`): (a).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q43 – Tolerances of the reference checks (T10, 2026-12-24)
- Question: T10 asks for tolerances "proposed in the PR and approved by the user". Most references state no uncertainty, or give their value only as "≈".
- Options: (a) the rules below; (b) one fixed tolerance for every check; (c) report the deviations without pass/fail.
- Option (a) in detail:
  - a statement written with "≈" and one significant digit (1 cm⁻² min⁻¹, 4 GeV, cos²θ, "≈ 20 %"): ±25 %, since rounding to one digit alone spans more than that;
  - the vertical intensity "≈ 70 m⁻² s⁻¹ sr⁻¹, recent measurements 10–15 % lower": the band 56–73.5, i.e. the stated value −20 %/+5 %;
  - BESS-TeV spectrum: ±15 % per momentum bin. The flux model states no accuracy, and the PDG puts the spread of normalisations at 10–15 %;
  - range tables: the PDG rows reproduced to 10⁻⁶; leave-one-out interpolation within 1 %; PDG 2022 Table 30.2 within 3 % plus half a unit of its last printed digit;
  - Felsenkeller surface exponent n: 2σ of the measurement; Felsenkeller underground intensity: ±25 %, a sanity check, because the effective overburden comes from the authors' own range model and the rock is not standard rock;
  - Köhli 2015 footprint statements: their stated total uncertainty, 6 %; D86 ±10 %, because the bulk density behind the stated depths is not given;
  - golden data: 4σ, with Poisson or binomial variance plus the quadrature uncertainty.
- Recommendation: (a). Every tolerance comes from the reference's own precision or the stated spread of the measurements, not from the model's result.
- Temporary choice (in `physics/validation/validation_checks.py` and `python/cosmic_emulator/tests/test_golden.py`): (a).
- Answer: (a), decided by the agent under the user's delegation (2026-12-24); the user may tighten any tolerance in review.

## Q44 – Deviations beyond tolerance in the reference checks (T10, 2026-12-24)
- Question: five checks of `docs/validation/report.md` deviate by more than their tolerance (Q43). One more passes only within its wide sanity tolerance. Are these deviations acceptable for v0?
- Findings:
  - **V1.2, range at 10 TeV:** +13 % against PDG 2022 Table 30.2. The table gives the *average* range, presumably including energy-loss fluctuations (radiative losses dominate above ε ≈ 500 GeV). The emulator uses the CSDA range. 10 TeV lies above the product's energy range of 1 TeV and its opacity limit of ≈ 100 GeV in rock (`docs/physics_models.md` §3.6). Agreement at 10 GeV to 1 TeV: −2.6 % to +0.1 %.
  - **V2.1, BESS-TeV spectrum:** the model lies 10–15 % above the data between 20 and 60 GeV/c; at 34.5 GeV/c it is +15.0 %, just outside ±15 %. Below 10 GeV/c it agrees within ±10 %. This is a shape difference of the Guan et al. (2015) model, not noise (χ² = 486 for 65 bins). The PDG notes that recent measurements, BESS-TeV among them, favour a 10–15 % lower normalisation.
  - **V3.3b, mean energy through a horizontal plane:** 6.2 GeV against "≈ 4 GeV". The vertical mean (V3.3a) is 4.4 GeV and passes. The PDG statement does not say how the mean is weighted; integrated over a plane, inclined, harder muons raise the mean.
  - **V4.1, Felsenkeller at 138 m w.e.:** 1.40 against the measured 1.73 m⁻² s⁻¹ sr⁻¹ (−19 %), inside the ±25 % sanity tolerance. The energy needed agrees with the authors' range relation to 1.2 % (V4.2), so the difference lies in the flux above ≈ 30 GeV or in the effective overburden. The model is not low against BESS-TeV in that range (V2).
  - **V5.1, R86 for purely dry bare soil:** 214 m against 240 m (−11 %). θ = 0 is outside the model's domain (θ ≥ 0.02, Schrön et al. 2017), which revises the Köhli 2015 functions.
  - **V5.3, R86 at h = 10 g/m³ over θ = 0.01–0.30:** 130–195 m against 168–220 m. Wet soil is −23 % and dry soil −11 %. The reference is a coastal-transect simulation (Köhli 2015, Sect. 4.6). The model follows the revised functions of Schrön et al. (2017); the paper's R86 matrix and Schrön's toolbox were not available for a direct comparison. V5.2 (h = 5 g/m³, θ = 0.05) agrees to −2 %.
- Options: (a) accept these for v0 as recorded deviations and keep the checks in the report; (b) change the models: a different flux model for V2, range with fluctuations for V1.2, footprint functions for V5; (c) widen the tolerances until the checks pass.
- Recommendation: (a). None of the deviations lies in the range Milestone 1 depends on: imaging uses ratios of muon rates at energies below 1 TeV, and the neutron rate model (Desilets/Zreda) is separate from the footprint radius. Option (c) would hide them. Option (b) belongs in a later physics task, with the toolbox values for V5.
- Temporary choice: (a); the checks carry the mark "deviation (recorded)" with this question id.
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q45 – Validation of the neutron calibration function (T10, 2026-12-24)
- Question: T10 asks for published calibration results of cosmic-ray neutron sensing as a reference. Validating θ(N/N₀) against nature needs pairs of sampled soil moisture and neutron counts.
- Findings: Zreda et al. (2012) report a mean absolute difference of 0.013 m³/m³ over nine sample sets at San Pedro. The pairs appear only in their Fig. 7, and no open pointwise dataset was found. The calibration constants themselves are verified against the paper by the Lean vectors (T05).
- Options: (a) record the check as "not checkable" until a measured dataset is available; (b) digitise Fig. 7; (c) use the project's own measurements later (`needs_measurement` for N₀ already).
- Recommendation: (a) now, then (c) once the hardware measures. Option (b) would produce numbers with an unknown reading error.
- Temporary choice: (a), check V6.1.
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q46 – Optional offline cross-check with PROPOSAL or OpenMC (T10, 2026-12-24)
- Question: deliverable 3 of T10 allows an optional cross-check of muon ranges with PROPOSAL and of neutron moderation with OpenMC.
- Options: (a) skip it in T10; (b) add the scripts now.
- Recommendation: (a). The range tables already agree with PDG 2022 Table 30.2 to 3 % up to 1 TeV (an independent calculation). OpenMC would need its own soil model, a project of its own. Neither is a dependency of the product, which imports neither (acceptance criterion 3).
- Temporary choice: (a); no reference has provenance `cross_check`.
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q47 – Effect of people near a pod on the neutron rate (T10, 2026-12-24)
- Question: T10 asks the person and crowd scenes to quantify the effect of people near a pod (ADR-0001). The muon effect follows from the transport. The v0 neutron model, however, sees only the terrain moisture (`docs/physics_models.md` §4.7).
- Findings (golden data): people at 1–8 m change the pod's muon rate by −0.03 % and −0.02 %, the largest bin transmission by 0.3 %; the neutron rate does not change, by construction.
- Options: (a) report the muon effect and state that the neutron effect is not modelled in v0; (b) add a hydrogen term for nearby prims, which no cited source quantifies for the module.
- Recommendation: (a). Option (b) would be invented physics (CLAUDE.md §5 rule 5).
- Temporary choice: (a), in the report section "Effect of people near a pod".
- Answer: (a), decided by the agent under the user's delegation (2026-12-24).

## Q48 – T12 parts that depend on T11 or on the user (T12, 2026-12-24)
- Question: T12 asks for the quick-start path (a) with the Isaac Sim extension, an Isaac Sim smoke test with a screenshot, spec 1.0 and the release v1.0.0. The user chose the order T12 → T13 → human validation → T11 (Isaac Sim last). The extension does not exist before T11, and Isaac Sim is not installed here.
- Options: (a) deliver now what does not depend on T11: the viewer, the Docker demo, the quick-start path (b) and the regenerated validation report. Defer path (a), the smoke test, spec 1.0 and the release until after T11. (b) Hold T12 open until T11 is done.
- Recommendation: (a). Spec 1.0 freezes the interfaces (CLAUDE.md §5 rule 7: spec update, version bump, ADR, user approval) and should follow the human validation and the Isaac Sim test, not precede them. A v1.0.0 tag without them would claim more than has been tested.
- Temporary choice: (a). `docs/guides/isaac_sim_quickstart.md` has path (b) and marks path (a) as coming with T11. The T12 issue stays referenced by the PR; the deferred items are listed in `docs/STATUS.md`.
- Answer: (a), following the user's order of 2026-12-24 (T12, T13, human validation, then T11).

## Q49 – Topics of the viewer (T12, 2026-12-24)
- Question: the viewer publishes derived data (heat maps, summaries, the neutron trail). The frozen namespace `/<capsule_id>/cosmic/*` is the detector contract (spec section 5), and the spec names no viewer topics.
- Options: (a) a separate namespace `/viewer/<capsule_id>/…` and `/viewer/neutron_trail`, outside the contract; (b) `/<capsule_id>/cosmic/viewer/*`, which would extend the frozen namespace (spec change, ADR); (c) no topics: render only inside Foxglove (user scripts).
- Recommendation: (a). It leaves the contract untouched, and the outputs can be recorded and tested. Foxglove user scripts (c) would put the analysis in TypeScript outside the tested Python core.
- Temporary choice: (a). QoS reliable, keep last 1, transient local: a client that connects late gets the latest state at once.
- Answer: (a), decided by the agent (T12).

## Q50 – Approximations of the viewer's muon telescope (T12, 2026-12-24)
- Question: the transmission heat map divides the observed counts per pixel offset by an open-sky expectation (`python/cosmic_analysis/telescope.py`). How exact must that expectation be?
- Approximations made:
  1. The two layers of a plane are taken at their mean height (0.30 m between planes 2 and 0).
  2. Multiple scattering, bar thresholds and the efficiency of the middle plane are ignored.
  3. The pod stands upright: its tilt is not applied.
  4. The flux is the model of the environment file (`docs/physics_models.md` §2.1) above the energy needed to reach the bottom plane (§3.2).
  5. The pod pose comes from the latest `/tf` at each housekeeping message and every viewer refresh, not at each event's stamp.
  6. The exposure is counted between housekeeping messages (1 Hz of simulation time), so a restart at a new position may misattribute up to one housekeeping period.
- Check: against the emulator under open sky (`test_telescope.py`, 4000 s exposure), the total counted/expected is within ±3 % (measured −0.7 %). The per-cell pulls are statistical (χ² per cell within 0.6–1.6).
- Options: (a) accept for the viewer, which shows a relative picture; (b) model the layers, the thresholds and the tilt now.
- Recommendation: (a). A void shows as a relative excess between neighbouring cells, and the approximations change the expectation smoothly. The quantitative imaging reconstruction (T13 and later) can refine it.
- Temporary choice: (a).
- Answer: (a), decided by the agent (T12).

## Q51 – A new pure package `cosmic_analysis` (T12, 2026-12-24)
- Question: the viewer's analysis (pixel offsets, the expectation, per-pod sessions, heat maps) needs a home. CLAUDE.md §4 lists four pure packages; the physics must stay out of the ROS wrappers (§3).
- Options: (a) a fifth pure package `python/cosmic_analysis`: onboard-style analysis of raw records, no ROS, no truth; (b) put it into `cosmic_emulator`; (c) put it into `ros2/cosmic_viewer`.
- Recommendation: (a). The analysis is what onboard software will do with real data, so it must not sit in the emulator (b). In the ROS package (c) it would escape the plain-pytest gates. The package reads the environment file and the threshold table (model inputs), never truth topics or emulator internals. It reaches the 90 % coverage gate (100 %).
- Temporary choice: (a), in the uv workspace, the ROS virtual environment (`tools/setup_ros_venv.sh`), mypy and the coverage gate.
- Answer: (a), decided by the agent (T12); CLAUDE.md §4 can list it when the user next edits the brief.

## Q52 – Muon density map of the live demo (T13, 2026-12-24)
- Question: T13 asks for a muon density map from the raw records of several positions. The spec and the physics models describe the detector, not an imaging reconstruction. How should the demo turn the telescope histograms into a map?
- Options: (a) per position, fit the histogram with a uniform-overburden model ln T = a + b(sec θ − 1), weighted by counts. Back-project each pixel offset's residual along its direction onto a horizontal plane at the structure height, and combine positions weighted by counts. (b) A full tomographic inversion (3D, with a material model), which needs a reconstruction method the project has not chosen yet. (c) Divide by the open-sky expectation only (the T12 heat map), without a structure model.
- Recommendation: (a). It uses only the raw records, the telescope geometry and the site survey of the structure: its outer box (outline, bottom and top; for `slab_void` ±3 m at 2.6–3.0 m), which the planner's `site_from_scene` already derives and which a carrier can measure. The interior (the void) is never used. The fit removes the overall slab attenuation, so only local deviations remain. Option (c) would be dominated by the slab's sec θ dependence.
- Details: only pixel offsets whose ray crosses the bottom and the top face inside the outline take part in the fit and the map. The first full run without this filter put the map maximum 2.9 m off, beyond the slab edge: rays leaving the slab sideways see open sky, which the uniform model cannot describe, and the planner places some positions near or outside the edge (θ_max coverage). The map plane is the middle of the box (2.8 m). A position counts only after at least 3600 s of exposure (`MIN_POSITION_EXPOSURE_S`), so samples taken while moving never enter the map. Pixel offsets with fewer than 20 expected counts are skipped. The demo needs exactly one overhead structure.
- Temporary choice: (a), in `cosmic_analysis.mapping.DensityMapper`. Acceptance: the maximum of the well-covered map lies within 0.5 m of the void centre.
- Answer: (a), decided by the agent (T13); a 3D reconstruction is later work.

## Q53 – Soil-moisture map of the live demo (T13, 2026-12-24)
- Question: (1) How fine can the moisture map be? (2) What should the acceptance criterion compare against? (3) Where do the site calibration values come from?
- Facts: each neutron count averages the soil over a footprint with R86 ≈ 190 m (`docs/physics_models.md` §4.3). A map on fine cells cannot be sharper than that. With point weights (singular at r → 0), the map was dominated by the nearest sample (RMSE 0.19).
- Options for (1): (a) 20 m cells with weights integrated over each cell (the module's own cell takes the cumulative weight inside the disc of equal area); (b) 4 m cells like the raster.
- Options for (2): (a) the RMSE against the footprint-weighted truth at the track positions, ≤ 0.05 m³/m³; (b) the RMSE against the raster itself, ≤ 0.05.
- Options for (3): (a) take the bulk density and lattice water from the scene's terrain (the site survey of a real campaign) and N0 and the intensity scale from the environment file (`needs_measurement`); (b) fit them from the data.
- Recommendation: (a) for all three. The footprint smoothing makes the raster RMSE ≈ 0.07 at any cell size, so criterion (b) would test the physics of the footprint, not the mapper. Fitting the calibration (3b) needs ground samples, as in a real campaign.
- Temporary choice: (a), (a), (a). The T13 card states the criterion against the footprint-weighted truth along the track. With 20 m cells the measured values are 0.041 (footprint truth) and 0.070 (raster).
- Answer: (a), (a), (a), decided by the agent (T13).

## Q54 – A new pure package `cosmic_live` with `foxglove-sdk` (T13, 2026-12-24)
- Question: the live demo must run without ROS, Docker or a GPU and serve Foxglove. Where does it live, and what may it depend on?
- Options: (a) a sixth pure package `python/cosmic_live` that depends on the other packages and on `foxglove-sdk` (MIT, abi3 wheels for x86_64 and aarch64, no further dependencies); (b) add the runner to `cosmic_analysis`, which would pull a WebSocket server into an analysis library; (c) only the ROS 2 path (`cosmic_viewer` + `foxglove_bridge`), which needs ROS.
- Recommendation: (a). The mappers stay in `cosmic_analysis` (onboard-style, no transport); the runner, the presets and the Foxglove messages are a tool. The demo also shows the scene geometry and, labelled and hidden by default, the truth moisture raster: the runner loads it from the scene for comparison only, and the mappers never see it (CLAUDE.md §5 rule 8). The demo topics (`/maps/*`, `/pods/*`, `/scene/*`, `/demo/status`) are not the detector contract and touch no frozen interface.
- Details: the imaging preset plans with `cosmic-plan` (`--theta-max-deg 40 --spacing-m 0.5 --capsules 2`, 15 positions in 8 rounds). Measurement and transfer times are scaled by 0.05 and the time acceleration is 1000, so the campaign fits into about 7 minutes of wall-clock time. The T13 card says "demo environment files": the presets instead override `simulation.time_acceleration` of the scene's own environment file in memory (and `--time-acceleration` on the command line), so no second copy of the environment file has to be kept in step.
- Temporary choice: (a), in the uv workspace, mypy, the coverage report and the ROS virtual environment (the workspace conftest imports every package).
- Answer: (a), decided by the agent (T13); CLAUDE.md §4 can list it when the user next edits the brief.

## Q55 – Carrier geometry and motion in the story demo (T14, 2026-12-24)
- Question: the mission planner needs the carrier's size, deck height, pod cradle and arm reach. ADR-0004 leaves the carrier to the robot team; the user supplied the concept model `munro_carrier_v0` (body Ø 0.90 m, deck top 0.474 m, cradle at x = −0.12 m). The T08 animation uses `campaign.DECK_HEIGHT_M` = 0.40 m.
- Options: (a) take the geometry from `munro_carrier_v0` for the story demo only, keep T08's animation as it is, and flag speed, turn rate, arm reach and pick/place times as placeholders; (b) change T08's deck height to 0.474 m as well; (c) wait for the robot team.
- Recommendation: (a). The concept model is the best source there is and is drawn in the demo, so the pods must sit on its deck. T08's value changes no interface, and touching it would change T08's golden animation for no gain. Speed and pick/place times stay those of T08's `CarrierModel` (Q39); the turn rate (0.8 rad/s), the arm reach (0.95 m) and the clearance (0.15 m) are placeholders.
- Temporary choice: (a), constants in `cosmic_planner.mission` marked `# QUESTION(Q55)`. The concept model lives in `assets/munro_carrier_v0` with its generator script; the browser loads its GLB.
- Answer: (a), decided by the agent (T14).

## Q56 – Muon imaging of stacked structures: laminography against the as-designed site (T14, 2026-12-24)
- Question: on the story site, a garage roof stands under the bridge deck and both end inside the field of view. T13's uniform-overburden fit (Q52) assumes one slab that fills the view. How should Munro map defects in each structure?
- Options: (a) compare the counts with the **as-designed** site (outer boxes of all structures and obstacles with library materials, as drawings or the site survey give them): per pixel offset, the emulator's own range tables give the transmission of the design; a smooth correction ln(N/N_design) = a + b(sec θ − 1) + c ln T_design, fitted over all positions at once, absorbs the flux normalisation and the smooth model errors; residuals are back-projected onto one plane per structure (laminography); (b) a full 3D tomographic inversion; (c) keep T13's mapper and accept wrong maps at edges and stacks.
- Recommendation: (a). It uses only raw counts, the telescope geometry and the design (never the interior or a defect). A defect focuses in its own plane and smears in the other, because different positions see it under different angles (unit test: the deck plane peaks 2.5 × higher than the roof plane over a stacked defect). Option (b) needs a reconstruction method the project has not chosen.
- Shared fit: the first full recording fitted (a, b) per position, as T13 does. Both honeycombed patches (2 m × 2 m and 1.6 m × 1.6 m, filled with lighter concrete) then vanished (+0.2 % and +0.04 % against an expected ≈ 2.6 % and 1.5 %), while the smaller voids showed at full contrast. A direct emulator probe confirmed the physics (+1.6 % in the central cells under the patch) and showed why: the patch raised the pod's total counts by 0.75 %, which the per-position normalisation absorbed. The correction parameters describe the telescope and the site, so they are now shared by all positions; the probe also showed that the design underestimates the attenuation by about 23 % in ln T (c ≈ 0.23, the expectation's approximations), so the shared model carries that term.
- Exposure: the shared fit exposed a second effect. The viewer counts exposure between housekeeping messages (Q50, item 6), 1 s of simulation time, which at a time acceleration of 1000 is 1000 s of real time: up to 3 % of a 10 h position. Neighbouring defect-free positions differed by 4 % in their total counts against the truth. A per-position normalisation hides this, the shared fit cannot, so the story recorder counts each position's exposure from the pose stream, emulator step by step (0.25 s of simulation time); the events of a step belong to the pose of that step, so counts and exposure match exactly.
- Result of the full recording (245 h, 21.5 M detected muons): found at ≥ 3σ: deck void +14.5σ, steel plate −10.8σ, water pocket above the garage +6.0σ, thin delamination +3.0σ, roof void under the bridge +6.1σ, roof void beside it +10.5σ. Not found: honeycombed deck +1.8σ, honeycombed roof +1.1σ. With noise-free counts from the true geometry and the mapper's own model, both honeycombs would show (+8.3σ and +4.1σ). The emulator's transport does give the contrast (vertical muons reaching the tracker: 0.868 against 0.847 under intact deck), but the extra muons are those that barely pass (310–370 MeV at the top) and arrive with tens of MeV: multiple scattering (`docs/physics_models.md` §3.4) spreads their directions over many pixels, so they no longer point back at the patch. The same effect makes the steel plate show stronger than the central-ray model predicts (−6.8 % against −2.6 %). This is physics, not a bug: low-contrast density changes inside a thick structure are out of reach in a ten-day campaign with this telescope; the demo shows them as not found next to the gold.
- Correction (T16, 2026-12-26): the explanation above was only partly right. The emulator then tested the 3-plane acceptance on the unscattered line and never added the muons that scattering carries into it (Q32). Those are mostly the low-energy muons the honeycombs let through, so the bug weakened exactly their signal, and the design's attenuation looked too weak (c ≈ 0.23 in the probe, 0.132 in the T15 recording). With model 0.5.0 the shared fit gives c = 0.030 (five pods) and 0.047 (one pod), close to zero as expected. The deck honeycomb is now found (+4.1σ, five pods; +4.0σ, one pod), and so is the delamination with five pods (+3.5σ). The roof honeycomb stays below 3σ (+2.1σ and +2.6σ): it is smaller (1.6 m × 1.6 m) and lies under 1.1 m of concrete (deck and roof), and its extra muons still arrive with little energy and scatter over many pixels. So scattering explains why it is at the limit, but it is not why both honeycombs vanished: that was the bug. The steel plate's stronger-than-predicted signal was measured with the old model and has not been re-measured.
- Details: the planner works on the same design site (defect prims removed before `site_from_scene`). With the design site the pod clearance of 0.3 m left 3 of 444 target cells uncovered, so the story uses 0.10 m. Defects below about 0.5 m across or 1 % contrast are out of reach in a 10-day campaign; the thin delamination (6 cm) is expected to be missed and is shown as not found. A defect counts as found when the weighted mean residual over its footprint reaches 3σ with the sign the gold predicts.
- Navigation: the robot team's stack plans real paths (Q39). The demo uses a grid A* with line-of-sight smoothing around inflated obstacles (`cosmic_planner.navigation`), so the carrier never drives through a column; the LiDAR survey is a drive around the site, drawn as a sweep.
- Temporary choice: (a), in `cosmic_analysis.layers` and `cosmic_planner.navigation`.
- Answer: (a), decided by the agent (T14).

## Q57 – Story demo player: display choices (T14, 2026-12-24)
- Question: the user asked for a browser demo with a gold map, time control, a real-time clock and optional particles. Several display choices are not physics and need a rule.
- Choices:
  1. **Recording, then replay.** The full mission (≈ 245 h of real time, ≈ 10 days) is recorded once with the emulator and cached under `~/.cache/munro/story/<key>`; the key hashes the scene files, the table sizes, the settings (backend included) and the planner and recorder code, and is computed without planning, so a cached start is immediate. The recording takes about five minutes: each pod runs in its own process (every pod has its own random streams and every pod's geometry stays in each emulator's scene, so a pod's records do not depend on the process), the emulator skips `sim/truth` it would only throw away (about a quarter of its time, spent building per-muon truth records), and the pods are merged in step and pod order. The result is byte-identical to the earlier single-process recording with truth (checked on the full mission). Profile of the remaining cost: per-muon Python objects in the emulator (hits, events), not the Warp kernels (about 8 %); vectorising them is left for later. The player then seeks freely. Maps are stored every 4 s of simulated time (≈ 1.1 h of real time), quantised to 8 bits.
  2. **Particles.** Muon tracks use the pixel offsets of detected events (a sample of 16 per pod per 500 s of real time); their number per second is the measured rate times the playback speed, capped by a user setting (default 60, at most 400). Neutron paths are **illustrative** random walks from the soil to the module, with the measured rate and the same cap, and the page says so.
  3. **Gold.** Truth minus design areal density per layer (kg/m²) and the scene's moisture raster, computed by `cosmic_live.story.gold`, the only module that reads the defects. It is shown on request, labelled, next to the reconstruction (CLAUDE.md §5 rule 8 is about the onboard path; the demo's analysis never sees it).
  4. **Three.js** r188 (MIT) is vendored under `python/cosmic_live/src/cosmic_live/web/vendor/three` with its licence, so the page works offline.
  5. **Language.** Interface text in English and Hungarian, kept as data in `app.js`; code and logs stay English.
  6. **Server.** Binds to 127.0.0.1 by default and serves only the player, the four recording files and the two GLB models (allow-list).
  7. **Moisture map source.** Only the neutron pod, while it rides on the carrier's deck, feeds the moisture map. The first full recording used every pod's neutron counts: the four imaging pods (240 h under the structures) and the neutron pod parked at the depot between rounds swamped the 2 h park stops in every cell through the ≈ 190 m footprint, and the map came out nearly uniform. The imaging pods also stand under concrete, which shields their soil footprint (not modelled by the neutron model, so their counts would mislead a real map too).
- Temporary choice: as listed.
- Answer: decided by the agent (T14), within the user's request.

## Q58 – Shielded neutron model: sources and approximations (T15, 2026-12-25)

- Question: how should the neutron model treat a structure above the soil, so the story demo can show whether wet soil under the bridge reaches the detector? The user chose to extend the model with a cited shielding term rather than keep it a documented limit.
- Options: (a) the cosmogenic-nuclide treatment of geometric shielding. Production follows the flux (Dunne et al. 1999), the angular distribution is sin^2.3 (Balco 2007, `skyline.m`), and attenuation is exp(−X/Λ) with Λ = 160 g/cm². The factor scales each soil point's contribution in the footprint. (b) Neutron transport through concrete with a Monte Carlo code (URANOS, MCNP). ADR-0005 keeps this out of the product. (c) No change.
- Recommendation: (a), `docs/physics_models.md` §4.8, model 0.4.0. Approximations and their effect:
  1. **Λ.** Λ = 160 g/cm² is taken from a secondary source (Davies 2022, citing Gosse and Phillips 2001 and Balco et al. 2008, neither readable here). Davies gives 121–170 g/cm² for rock. At the story deck S is 0.36 / 0.43 / 0.45 for Λ = 121 / 160 / 170.
  2. **Materials.** Concrete, steel and water use the rock Λ in g/cm². Concrete is close to rock in composition; the steel plate and the water pocket are small parts of the deck.
  3. **What stays out.** Neutrons produced, moderated or reflected in the structure (hydrogen in concrete adds a signal of its own), and the structure between the soil and the detector. A CRNS reading under a structure is therefore a model estimate, not validated against measurements.
  4. **Golden data.** The model change lowers the expected neutron rates of pods under structures: `bridge_underpass` by 21 %, `slab` and `slab_void` by 10 %, the people of `crowd` and `person_near_detector` by 0.3 %. The golden data were regenerated for model 0.4.0; the muon rates are unchanged. The tables must be rebuilt for the new model version (`tools/build_tables.py`).
  5. **Onboard correction.** The moisture mapper uses the same factor from the as-designed boxes (never the defects or the truth). It weights each cell by S and divides the counts by the footprint mean of S, so a shielded pod does not read the soil as wetter. The module's own cell uses the mean S of the cell.
- Temporary choice: (a).
- Answer: model extension chosen by the user (2026-12-25); the agent's recommendation for the details was accepted by the user (2026-12-25).

## Q59 – Pod count and the one-pod deck mission (T15, 2026-12-25)

- Question: how should the story mission work with a chosen number of pods, and in particular with a single pod? The user asked for a configurable pod count: with one pod, nothing needs relocating, and the robot should survey soil moisture and the structures step by step on its own. The exposure per stop should be configurable (`--measure-h`, `--park-stop-h`), with defaults that keep the T14 image quality.
- Options: (a) N ≥ 2: N − 1 imaging pods placed round by round and one neutron pod for the park, as in T14. N = 1: the pod stays on the deck. The carrier stops so that the pod stands right above each imaging position, measures there for `measure_h`, then does the park stops, then returns. (b) N = 1 places and picks the single pod at every position, as the imaging campaign does with k = 1. (c) N = 1 imaging only, no park.
- Recommendation: (a). It is what the user described, and it lets one pod measure neutrons under the bridge, which answers the user's second question (Q58, guide). Details:
  1. **Positions.** The same coverage plan as with more pods (93 positions, 2-fold coverage). A position where the carrier body (radius 0.46 m plus 0.15 m clearance) does not fit with the pod above it is left out: 4 of 93, next to the abutments and columns. Their cells stay covered once instead of twice.
  2. **Order.** Nearest position first by straight-line distance, starting after the survey loop; then the park stops in the serpentine order of T14.
  3. **Height.** The pod measures 0.474 m higher than on the ground. The muon mappers use the actual pose, so the maps need no change; the neutron module height enters the height correction (§4.4).
  4. **Moisture map.** The one pod rides on the deck all the time, so every housekeeping interval feeds the moisture map, including the 10 h stops under the structures. The design shielding correction (Q58 item 5) keeps those stops from reading the soil as wetter.
  5. **Duration.** 89 positions × 10 h + 64 park stops × 2 h + driving = 1 019 h (42.5 days) of real time, recorded in one process in about 16 minutes.
  6. **Result** (guide, "What to expect"): 6 of 8 defects found, against 5 of 8 with five pods. The moisture map is worse: the 890 h under and around the structures outweigh the 128 h in the park and pull the map towards the middle (RMS 0.084 m³/m³, correlation 0.49, against 0.066 and 0.78). Weighing each location once in the mapper, or longer park stops, would balance it; left for later.
- Temporary choice: (a).
- Answer: pod count and configurable exposure chosen by the user (2026-12-25); the one-pod deck mission as described was confirmed by the user (2026-12-25).

## Q60 – Map accuracy against the reference (T15, 2026-12-25)

- Question: what number should the page show for how well Munro's map agrees with the reference as the survey goes on? The task card first said: the weighted distance after the best scale fit, both smoothed alike.
- Options, final values of the five-pod recording (deck / roof):
  - (A) Relative L2 distance after the best scale fit, map smoothed like the display: 93 % / 93 % error. The map's statistical noise (0.5 % per smoothed cell after ten days, exactly as predicted from the counts) spread over the whole deck outweighs defects that cover a few square metres. The error barely moves.
  - (B) As (A), with the map's offset removed, a 1 m edge band left out, and only the ≥ 3σ cells compared: 67 % / 62 % error. It falls, but its meaning is indirect (it mixes position with a fitted scale).
  - (C) Overlap (IoU, intersection over union) of the cells the map flags at ≥ 3σ with the reference's defect cells, sign included.
- The agent first chose (B). The user asked for a number that measures the overlap exactly (2026-12-25), so the page now shows (C). Details:
  1. **Map cells.** The map is smoothed like the display (±0.5 m) and its weighted mean over the layer is removed, because the zero of the map is not calibrated. A cell is flagged where it reaches 3σ, the same threshold that counts a defect as found. It carries its sign: + more muons, − fewer.
  2. **Defect cells.** Truth and design differ by more than 4 kg/m², the value above which the player draws the reference opaque. Each cell carries the sign the map should show.
  3. **Overlap.** Cells in both with the same sign, divided by the cells in either. A 1 m band along the edges is left out, where rays that leave through the side faces bias the map by a few per cent.
  4. **Moisture.** The moisture map stays an RMS difference in m³/m³. Each neutron count averages the soil over about 190 m, so the map has no sharp zones. An overlap of wet and dry zones with fixed bounds (≥ 0.27 and ≤ 0.125 m³/m³) would be 5 % / 3 % with five pods and 0 % with one, which says little.
  5. **What keeps the overlap low.** The honeycombed patches and the thin delamination are defect cells the map never flags. The smoothing widens or narrows a flagged spot against the exact outline. The results are in the guide.
- Temporary choice: (C), `cosmic_live.story.gold.map_overlap`.
- Answer: an exact overlap measure was asked for by the user (2026-12-25); IoU with the details above was chosen by the agent.
