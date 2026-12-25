# formal/ – Lean 4 executable specification and physics proofs

This Lean project defines the discrete logic of Munro once, proves its properties, and generates
JSON test vectors from it. The Python implementation (T03, T08) must reproduce every vector
exactly. This is how the proofs carry over to the production language (ADR-0002).
For the physics models (T05) it proves properties of the models on real numbers and generates
vectors with stated tolerances from `Float` versions of the same formulas (T06 reproduces them).

The project has three libraries:

| Library | Content | Dependencies |
| --- | --- | --- |
| `MunroFormal` | Discrete core (T02) and the executable `Float` physics models in `MunroFormal/Phys/` | Core Lean only |
| `Physics` | Proofs about the physics models on ℝ ([`Physics/`](Physics)) | Mathlib |
| `Audit` | Axiom audit over both | `MunroFormal`, `Physics` |

- Lean `v4.37.1`, pinned in [`lean-toolchain`](lean-toolchain). Mathlib is pinned to tag
  `v4.37.1` in [`lake-manifest.json`](lake-manifest.json); `lake exe cache get` downloads its
  prebuilt files, so Mathlib is never compiled locally or in CI.
- `gen_vectors` imports only `MunroFormal`, so the executable never links Mathlib.
- Floating-point code is not proven here. The configuration rules compare IEEE 754 doubles; they
  are specified and tested, but not proven about real numbers. The `Float` physics functions mirror
  the ℝ definitions of `Physics/` term for term; that correspondence is checked by review, and the
  vectors are cross-checked against an independent implementation in the PR of T05.

## Build and regenerate

```bash
cd formal
lake exe cache get     # once: prebuilt Mathlib (about 5 GB unpacked)
lake build             # all proofs + axiom audit + vector generator
lake exe gen_vectors   # writes ../tests/vectors/*.json
```

Install the toolchain with [elan](https://github.com/leanprover/elan). `lake` then picks the
version from `lean-toolchain`.

CI (`.github/workflows/ci.yml`, job `lean`) fetches the Mathlib cache, runs `lake build`,
regenerates the vectors into a temporary directory and compares them with
[`tools/compare_vectors.py`](../tools/compare_vectors.py). Discrete vectors must be byte-identical.
Physics vectors may differ in the last bit between CPU architectures (libm, fused multiply-add), so
they must agree within one hundredth of their stated tolerance. The `repo-checks` job also greps
`formal/` for `sorry`, `admit` and `axiom`.

## Trusted base: axiom audit

[`Audit.lean`](Audit.lean) runs in every `lake build`. It fails if any theorem under `Munro`
depends on an axiom other than Lean's three standard axioms: `propext`, `Classical.choice` and
`Quot.sound`.

- This catches `sorry` (`sorryAx`), new `axiom` declarations, and tactics that trust compiled
  code, such as `native_decide` and `bv_decide`.
- For that reason, the bit-level lemmas of SplitMix64 are proven bit by bit in the kernel, not
  with `bv_decide`.

## Theorems

### Channel map – [`MunroFormal/ChannelMap.lean`](MunroFormal/ChannelMap.lean)

`channel_id = 26·plane + 13·layer + bar` (spec §4).

| Theorem | Meaning |
| --- | --- |
| `decode_encode` | Decoding an encoded (plane, layer, bar) gives it back (`decode ∘ encode = id`). |
| `encode_decode` | Encoding a decoded channel gives it back (`encode ∘ decode = id`); with `decode_encode`, the map is a bijection onto 0..77. |
| `encode_injective` | Two different bars never share a channel id. |
| `encodeNat_isSome_iff`, `decodeNat_isSome_iff` | The integer versions used for the vectors reject exactly the inputs outside the declared ranges. |
| `numChannels_eq`, `planeStride_eq`, `layerStride_eq` | The named constants are 78, 26 and 13. |

### Capsule and round counts – [`MunroFormal/CapsuleCount.lean`](MunroFormal/CapsuleCount.lean)

`capsulesNeeded n tPos tMove tWindow = ⌈n·(tPos+tMove)/tWindow⌉` and `roundsNeeded n k = ⌈n/k⌉`, on
natural numbers, with times in integer seconds.

| Theorem | Meaning |
| --- | --- |
| `ceilDiv_le_iff` | `ceilDiv a b` is the least `k` with `a ≤ k·b` (for `b > 0`), i.e. it really is the ceiling. |
| `le_ceilDiv_mul`, `mul_lt_of_lt_ceilDiv` | Its upper-bound and minimality halves. |
| `capsulesNeeded_lt` | `k < n` whenever `tPos + tMove > 0`, `tWindow ≥ 2·(tPos + tMove)` and `n ≥ 2`. |
| `one_le_capsulesNeeded` | At least one capsule for `n ≥ 1`, **provided** `tPos + tMove > 0` and `tWindow > 0`. The card states `n ≥ 1` alone, but the formula gives 0 without the other two hypotheses; the vectors include those cases. |
| `capsulesNeeded_suffices` | That many capsules cover the total work `n·(tPos+tMove)` within the window. |
| `roundsNeeded_suffices`, `roundsNeeded_minimal` | `⌈n/k⌉` rounds of `k` capsules cover all positions, and one round fewer does not. |

The card also names `positionsNeeded`; here the number of positions `n` is an input
(QUESTIONS.md Q10).

### Schedule model and plan validator – [`MunroFormal/Schedule.lean`](MunroFormal/Schedule.lean)

A plan is a list of `(round, capsule, position)` assignments. `ValidPlan n k p` requires three
things:
- every capsule `< k`, every position `< n` and every round `< ⌈n/k⌉`;
- every position `0..n-1` measured exactly once;
- no capsule twice in one round.

| Theorem | Meaning |
| --- | --- |
| `checkPlan_iff` | The executable validator `checkPlan` returns `true` exactly for valid plans. |
| `checkBounds_iff`, `checkPositions_iff`, `checkSlots_iff` | Each of its three checks decides one rule. The Python port must also reproduce these per-check results. |
| `nodupB_iff` | The written-out duplicate test is correct. |
| `roundRobinPlan_valid` | The round-robin plan (position `i` → round `i/k`, capsule `i%k`) is valid for every `k ≥ 1`. |
| `roundRobinPlan_uses_round` | It uses every round below `⌈n/k⌉`, so it has exactly `⌈n/k⌉` rounds. |
| `roundRobinPlan_length`, `div_lt_roundsNeeded` | Helpers: one assignment per position; each position's round is in range. |

### Seed-stream derivation – [`MunroFormal/Seed.lean`](MunroFormal/Seed.lean)

Key `(seed < 2^32, component < 2^16, capsule < 2^16)`, packed as `seed·2^32 + component·2^16 + capsule`.
The stream seed is SplitMix64 `mix64(packed + γ)` (ADR-0006).

| Theorem | Meaning |
| --- | --- |
| `pack_lt`, `pack_injective` | The packed key fits in 64 bits, and different keys in range pack differently. |
| `unmix64_mix64`, `mix64_injective` | The SplitMix64 finaliser has an explicit inverse, so it never maps two inputs to one output. |
| `unshift30_spec`, `unshift27_spec`, `unshift31_spec`, `bitvec_unshift*` | Each xorshift step is undone by its inverse (proven bit by bit). |
| `mul1_mul1Inv`, `mul2_mul2Inv`, `mul_cancel` | The multipliers are invertible modulo 2^64 with the stated inverses. |
| `streamSeed_injective` | **Different stream keys never get the same stream seed.** |
| `capsuleIndex_lt`, `capsuleIndex_lt_pow` | A capsule index is below 100, so it fits its 16 bits. |
| `capsuleIndex_injective` | Different non-empty capsule ids have different indices. |
| `isDigit_lt`, `zero_toNat` | Helpers about ASCII digits. |

### Configuration rules – [`MunroFormal/Config.lean`](MunroFormal/Config.lean)

These are the range rules of spec §7 as a decidable predicate `ConfigValid`, plus `violations`, the
list of broken rule ids in table order.

| Theorem | Meaning |
| --- | --- |
| `violations_eq_nil_iff`, `checkConfig_iff` | A configuration has no violations exactly when it is valid. |
| `capsule_rules_of_valid`, `rngSeed_lt_of_valid` | A valid configuration satisfies the capsule-id rules and the 32-bit seed range. |
| `capsuleIndices_nodup` | The capsules of a valid configuration have pairwise distinct capsule indices. |
| `streamKey_inRange` | Every stream key of a valid configuration lies in the proven range of the seed derivation. With `streamSeed_injective`, **all random streams of one valid configuration are distinct**. |

### Physics models – [`Physics/`](Physics) (T05, Mathlib)

The models are specified in [`docs/physics_models.md`](../docs/physics_models.md). The theorems
are about the real-number models; they guarantee that the formulas T06 implements have these
properties, so a Python result that violates one of them is a bug in the code, not in the model.

| Theorem | Meaning |
| --- | --- |
| `Opacity.opacity_add` | Opacity is additive over consecutive path segments. |
| `Opacity.opacity_nonneg`, `Opacity.opacity_mono` | Opacity is non-negative, and extending a path never lowers it. |
| `Opacity.segmentOpacity_append`, `Opacity.segmentOpacity_nonneg` | The emulator's sum Σ ρᵢ Lᵢ is additive under path concatenation and non-negative. |
| `EnergyLoss.hasDerivAt_energy` | The closed form `E(X) = (E₀ + a/b) e^{-bX} - a/b` solves the loss equation `dE/dX = -(a + bE)`. |
| `EnergyLoss.energy_strictAnti`, `EnergyLoss.energy_add` | Energy strictly decreases along a path, and crossing two segments equals crossing their sum. |
| `EnergyLoss.eMin_strictMono`, `EnergyLoss.eMin_nonneg` | `E_min(ϱ)` is strictly increasing in opacity and non-negative. |
| `EnergyLoss.energy_eMin`, `EnergyLoss.range_eMin`, `EnergyLoss.energy_eMin_add` | A muon with `E_min(ϱ)` stops exactly after `ϱ`; this is consistent with the PDG range formula and with stacking segments. |
| `EnergyLoss.csdaRange_strictMono` | A continuous positive stopping power gives a strictly increasing CSDA range (the table form). |
| `EnergyLoss.eMin_strictMono_of_range` | Any inverse of such a range is strictly increasing: more opacity needs more energy. |
| `EnergyLoss.energy_along_path_antitone`, `EnergyLoss.entry_energy_mono` | In the table form, energy never increases along a path, and the energy needed at a segment entry is monotone in exit energy and opacity, so multi-material `E_min` is monotone in each segment. |
| `Survival.survival_antitone`, `Survival.survival_mem`, `Survival.survival_zero` | Survival probability is non-increasing in opacity, lies in [0, 1] and is 1 at zero opacity. |
| `Zenith.integral_density`, `Zenith.cdf_zero`, `Zenith.cdf_max` | The CDF `(1 - cos^{n+1}θ)/(1 - cos^{n+1}θmax)` is the integral of the normalised `cosⁿθ sin θ` density, from 0 to 1. |
| `Zenith.cdf_strictMonoOn`, `Zenith.cdf_invCdf`, `Zenith.invCdf_cdf` | The CDF is strictly increasing and the arccos formula is its exact inverse on both sides. |
| `Zenith.sampler_cdf` | For `U` uniform on [0, 1], `P(F⁻¹(U) ≤ θ) = F(θ)`: the sampler produces exactly the target density (cos²θ sin θ for `n = 2`). |
| `Highland.theta0_pos`, `Highland.theta0_strictMonoOn` | The Highland width is positive and strictly increases with thickness on its domain. |
| `Footprint.weight_nonneg`, `Footprint.weight_normalised` | The normalised radial footprint weight is non-negative and integrates to 1 over its truncation [0, 600 m]. |
| `Footprint.twoExp_pos`, `Footprint.nearField_mem` | The branches of Schrön et al. (2017) Eq. 6 are positive when their amplitudes are. |
| `Footprint.weights_sum_one`, `Footprint.weightedMean_mem` | Raster weights sum to 1, and the footprint average lies between the smallest and largest cell value. |
| `Neutron.waterEquivalent_relativeRate`, `Neutron.relativeRate_waterEquivalent` | The forward calibration function `N/N₀ = a₀/(θ + a₂) + a₁` is the exact inverse of the published one. |
| `Neutron.relativeRate_strictAntiOn`, `Neutron.relativeRate_gt` | More water means fewer neutrons; the rate stays above `a₁ N₀`. |
| `Neutron.*Factor_pos`, `Neutron.*Factor_ref`, `Neutron.combinedFactor_*` | Pressure, water-vapour and intensity factors are positive multiplicative factors, each 1 at reference conditions. |
| `Neutron.pressureFactor_strictAnti`, `Neutron.vapourFactor_strictAntiOn` | Higher pressure and more water vapour lower the expected rate. |
| `Shielding.hasDerivAt_cdf`, `Shielding.cdf_zero`, `Shielding.cdf_half_pi`, `Shielding.cdf_monotoneOn` | The share sin^(m+1)(e) of the flux below elevation e is the integral of the flux density (m+1) sin^m e cos e, from 0 to 1 (T15, §4.8). |
| `Shielding.invCdf_mem`, `Shielding.cdf_invCdf`, `Shielding.cell_share` | The inverse maps [0, 1] into [0, π/2] and inverts the share, so each of the J elevation cells carries 1/J of the flux. |
| `Shielding.factor_pos`, `Shielding.factor_le_one`, `Shielding.factor_zero`, `Shielding.factor_antitone` | The shielding factor is in (0, 1], equals 1 without matter, and never rises with more matter. |
| `Shielding.footprint_mean_mem` | The footprint mean of factors in (0, 1] lies in (0, 1]. |

## Test vectors – `tests/vectors/`

`lake exe gen_vectors` writes the files below. Every expected value is computed by the Lean
definitions above, and the generator stops if a case meant to be invalid is accepted, or the
reverse. Output is deterministic: objects keep their key order, and floats are written as the exact
decimal expansion of the double, so Python's `json` reads back the identical value.

| File | Content |
| --- | --- |
| `channel_map.json` | All 78 `encode` and `decode` pairs, plus out-of-range inputs that must be rejected. |
| `capsules_needed.json` | `capsules_needed` on a grid of `n`, `t_pos_s`, `t_move_s`, `t_window_s` (including zeros), and `rounds_needed` for `n ≤ 12`, `k ≤ 5`. |
| `plans.json` | Round-robin plans as `[round, capsule, position]` lists. |
| `check_plan.json` | Valid and invalid plans with the overall result and each of the three checks. |
| `seed_streams.json` | SplitMix64 reference outputs for state 0 (`0xe220a8397b1dcdaf`, …), `mix64` values, packed keys and stream seeds, out-of-range keys, and valid and invalid `capsule_id` strings with their indices. |
| `config_rules.json` | The spec §7 example and its mutations: each bound exactly, one double outside each bound, the capsule-list rules and multiple violations, with the expected `violations` list. |

Python tests (T03) load these files and compare with `==`, never with a tolerance.

The physics vectors (T05, reproduced by T06) are grouped; every group states its formula and its
tolerance, and a value matches when `|actual - expected| <= max(absolute, relative * |expected|)`
(relative 1e-12 for direct formulas, 1e-9 for integrals, roots and table interpolation; the
generator checks each integral by doubling its Simpson intervals).

| File | Content |
| --- | --- |
| `physics_muon_flux.json` | `cos θ*`, the Guan et al. flux on an energy × zenith grid, the charge fraction, intensities and plane rates. |
| `physics_zenith_sampler.json` | CDF, density and inverse CDF for `n = 1, 2, 3` and `θmax` up to 90°. |
| `physics_muon_energy_loss.json` | Closed-form energy, `E_min` and range; log-log interpolation of PDG CSDA rows and its inverse. |
| `physics_highland.json` | Muon kinematics and the Highland width, including thicknesses below its domain. |
| `physics_neutron_calibration.json` | Gravimetric conversion, forward calibration function and its inverse, dry to saturated soil. |
| `physics_neutron_corrections.json` | Pressure, water-vapour, intensity and combined factors, including 50 000 and 110 000 Pa. |
| `physics_neutron_footprint.json` | `W_r` at branch ends, scaled distance, `D86`, normalisation integral and `R86`. |
