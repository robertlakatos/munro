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
- Answer:

## Q02 – Are physics tables (`*.h5`) versioned in git? (T00, 2026-12-23)
- Question: T00 ignores `*.h5` outside `tests/golden/` and `physics/reference/`, but CLAUDE.md §3 says precomputed tables are "stored as versioned HDF5", and the environment file references `tables/*.h5`. Should built tables be committed?
- Options: (a) do not commit tables; they are rebuilt by `tools/build_tables.py` (T06) and published as release assets; (b) commit them under a dedicated folder (e.g. `physics/tables/`) and un-ignore it; (c) store them with Git LFS.
- Recommendation: (a) while tables are small and fully reproducible from our own code; revisit in T06.
- Temporary choice in code (marked `# QUESTION(Q02)` in `.gitignore`): T00 rule as written.
- Answer:

## Q03 – Domain of the seed-derivation proof (T02, 2026-12-23)
- Question: spec §3/§7 declare `rng_seed` as `uint64`; T02 proves injectivity of the stream-key packing only for `seed < 2^32` (16 + 16 + 32 bits). Which is right?
- Options: (a) restrict `rng_seed` to `uint32` in spec 0.2 and the config validator; (b) keep `uint64` and prove injectivity of a 96-bit key (seed, component, capsule) before mixing; (c) keep both and document that seeds ≥ 2^32 are not covered.
- Recommendation: (b) — no interface restriction, and the proof stays simple; decide in T01/T02.
- Answer:

## Q04 – Empty `capsule_id` vs. its pattern (T01, 2026-12-23)
- Question: ADR-0003 says an empty `capsule_id` gives the 0.1.0 names, but the pattern `^c[0-9]{2}$` does not allow an empty string.
- Options: (a) pattern `^(c[0-9]{2})?$`; (b) drop the empty case and always use a prefix.
- Recommendation: (a), keeps backward compatibility explicit; fix in T01.
- Answer:

## Q05 – Parent frame of the pods: `map` or `world` (T01, 2026-12-23)
- Question: spec §3 parents `capsule_footprint` to `world`; ADR-0003 has the carrier publish `map → <capsule_id>/capsule_footprint`.
- Options: (a) `map` (REP 105 name, matches what a carrier's localisation publishes); (b) `world`; (c) `world → map` static identity, pods under `map`.
- Recommendation: (a) or (c); decide in T01.
- Answer:

## Q06 – Frame list and versioning of interface 0.2.0 (T01, 2026-12-23)
- Question: ADR-0003 prefixes only five frames (no `vehicle_mount`, `top_sensor_mount`, `front_sensor_mount`), while ADR-0004 removes the vehicle bay; it also calls the namespace move and the new `DetectorHousekeeping.capsule_id` field "additive", although under spec §2 changed topic names and a changed message definition would count as breaking. Spec §2 also requires "all topics under `/cosmic`".
- Options: (a) prefix every capsule frame, drop `vehicle_mount` from the pod, keep 0.2.0 as a minor bump because the empty-id default reproduces 0.1.0; (b) treat it as breaking and go to 1.0.0.
- Recommendation: (a), with the spec §2 namespace rule rewritten as `/<capsule_id>/cosmic`; decide in T01.
- Answer:

## Q07 – Python version for the shared core (T01/T03, 2026-12-23)
- Question: spec §2 says the library runs on "the interpreter bundled with Isaac Sim"; CLAUDE.md §6 says Python 3.12 (system Python of Jazzy). If the Isaac Sim 6.2 interpreter differs, which is the floor?
- Recommendation: support both; set `requires-python` to the lower of the two once the Isaac Sim 6.2 version is checked in its documentation (T03/T11).
- Answer:
