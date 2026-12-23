# ADR-0005: Own physics models instead of Geant4; Isaac Sim extension

- Status: Proposed (to be accepted with the T01 pull request)
- Extends: ADR-0001, ADR-0002

## Context
Geant4 is a large dependency, and the user wants the generator to run inside Isaac Sim as a module, with its correctness established as far as possible in Lean.

## Decision
1. **No Geant4 in the project.** We write our own:
   - muon source generator from a published sea-level parametrisation;
   - muon transport by continuous energy loss (PDG muon tables) and Highland multiple scattering;
   - neutron response from the published cosmic-ray neutron sensing models (calibration, footprint, depth, corrections), without a neutron transport code;
   - detector response models, with parameters awaiting measurement flagged `needs_measurement`.
2. **Geant4 source is reading material only.** Algorithms are implemented from the original papers and PDG tables. Adapting Geant4 code requires the user's approval because its licence then requires the licence notice and attribution in the product.
3. **Lean proves the models, data validates them.** Model properties are proven on ℝ with Mathlib; `Float` versions generate test vectors. Agreement with nature is established with independent references (PDG tables, measured spectra, published muography and neutron-sensing results). PROPOSAL and OpenMC may be used offline for cross-checks only.
4. **Two wrappers around one core:** the external ROS 2 node (reference path, CI-tested) and an Isaac Sim extension sharing the Warp kernels.

## Consequences
- Simpler toolchain; physics fidelity is limited to the stated models, and the neglected effects are documented in `docs/physics_models.md`.
- Validation quality depends on the reference datasets collected in T10.
- Task list: T05 (physics models and proofs), T10 (reference validation) and T11 (Isaac Sim extension) replace the former Geant4 task.
