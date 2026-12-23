# T01 – Specification 0.2: several capsules and the pod concept

**Goal:** bring `docs/spec.md`, the message package and the ADRs to interface version 0.2.0 so all later code builds on one consistent definition.
**Depends on:** T00  **Labels:** `docs`

## Deliverables
1. `docs/spec.md` updated per ADR-0003 and ADR-0004: section 3 (prefixed frames, who publishes capsule poses), section 4 rewritten as "Pod geometry and carrier interface", section 5 (namespaced topics, `capsule_id`), section 7 (environment file: `capsules:` list and neutron model parameters indexed by detector height). Remove every reference to Geant4 and to "step 8" tables (ADR-0005): physics tables now come from our own models (T05) and reference validation (T10); section 2 lists Mathlib instead of Geant4. Add a changelog section at the end.
2. `ros2/cosmic_sensor_msgs`: version 0.2.0, `DetectorHousekeeping.capsule_id`, `INTERFACE_VERSION = "0.2.0"`, README updated.
3. ADR-0003, ADR-0004 and ADR-0005 set to "Accepted" in the same PR.
4. Fill the two placeholders in `package.xml` only if the user has given maintainer and licence; otherwise list them in `QUESTIONS.md`.

## Acceptance criteria
- [ ] Every topic, frame and field name appears identically in spec, ADRs and `.msg` files (add a small script `tools/check_spec_consistency.py` and run it in CI).
- [ ] Changelog lists every change from 0.1.0.
- [ ] The PR states clearly that it changes the interface and needs the user's approval.

## Out of scope
Code. Asset regeneration (T04).
