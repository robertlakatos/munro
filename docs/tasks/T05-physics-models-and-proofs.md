# T05 – Physics models: specification, Lean proofs and test vectors

**Goal:** our own muon and neutron physics (ADR-0005), written down once, proven where proofs make sense, and turned into test vectors that the Python implementation (T06) must reproduce.
**Depends on:** T02  **Labels:** `formal`, `physics`

## 1. Model specification – `docs/physics_models.md`
For each model: formula, symbols with units, validity range, source (full citation, DOI), and what is deliberately left out. Read and check every source yourself before using it; if a source cannot be accessed, say so in `QUESTIONS.md` instead of quoting from memory.
- **Muon source:** sea-level differential flux in energy and zenith angle (a published parametrisation valid down to ≈ 1 GeV and to large zenith angles, e.g. Guan et al. 2015 – verify); altitude and latitude handling; μ+/μ− ratio.
- **Muon transport:** continuous energy loss dE/dX = a(E) + b(E)·E from the PDG/Groom–Mokhov–Striganov muon tables per material; range integral and E_min(ϱ); Highland multiple-scattering width. State explicitly that stochastic losses, decay in flight and secondary particles are neglected and why this is acceptable for opacities up to the stated limit.
- **Neutron model (no transport code):** cosmic-ray neutron sensing response as used in the literature – calibration function (Desilets et al. 2010), horizontal footprint weighting and penetration depth (Köhli et al. 2015, Schrön et al. 2017), corrections for pressure, humidity and incoming intensity (e.g. Zreda et al. 2012, Rosolem et al. 2013), dependence on detector height above ground.
- **Detector response:** tracker efficiency and position resolution model; neutron-layer capture and PSD distributions as parameterised placeholders, flagged `needs_measurement`.

## 2. Lean proofs (`formal/Physics/`, Mathlib allowed here)
On real numbers (ℝ), for the abstract models:
- opacity is additive over consecutive path segments and non-negative;
- along a path, energy never increases; E_min(ϱ) is monotonically increasing in ϱ;
- survival probability is monotonically non-increasing in opacity and lies in [0, 1];
- the zenith-angle sampler by inverse CDF produces exactly the target cos²θ·sinθ density on [0, θ_max] (prove the CDF and its inverse);
- the Highland width is positive and increases with thickness;
- the footprint weighting function is non-negative and normalised to 1 over the plane (or to its stated truncation), and the corrections are positive multiplicative factors equal to 1 at reference conditions.
No `sorry`, `admit` or new `axiom`.

## 3. Executable versions and vectors
Implement the same formulas with Lean `Float` (IEEE 754 double) and extend `lake exe gen_vectors` with `tests/vectors/physics_*.json`: inputs, outputs and the tolerance per vector (direct formulas: relative 1e-12; numerical integrals and table interpolation: relative 1e-9 or a documented bound). Include edge cases (θ = 0, θ_max, zero opacity, very large opacity, dry and saturated soil, extreme pressures).

## Acceptance criteria
- [ ] `docs/physics_models.md` complete, every formula cited, every neglected effect named.
- [ ] Lean theorems of §2 proven; CI greps for `sorry`/`admit`/`axiom`.
- [ ] Physics vectors generated and committed; CI fails on stale vectors.
- [ ] `formal/README.md` lists each theorem in one sentence and what it guarantees for the Python code.
