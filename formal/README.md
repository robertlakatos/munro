# formal/ – Lean 4 executable specification of the discrete core

This Lean project defines the discrete logic of Munro once, proves its properties, and generates
JSON test vectors from it. The Python implementation (T03, T08) must reproduce every vector
exactly. This is how the proofs carry over to the production language (ADR-0002).

- Lean `v4.37.1`, pinned in [`lean-toolchain`](lean-toolchain). Core Lean only: no Mathlib and no
  other dependencies ([`lake-manifest.json`](lake-manifest.json) lists none). Mathlib is added for
  the physics proofs in T05.
- Floating-point code is not proven here. The configuration rules compare IEEE 754 doubles; they
  are specified and tested, but not proven about real numbers.

## Build and regenerate

```bash
cd formal
lake build             # all proofs + axiom audit + vector generator
lake exe gen_vectors   # writes ../tests/vectors/*.json
```

Install the toolchain with [elan](https://github.com/leanprover/elan). `lake` then picks the
version from `lean-toolchain`.

CI (`.github/workflows/ci.yml`, job `lean`) runs `lake build`, regenerates the vectors and fails
if `tests/vectors/` differs from the committed files. The `repo-checks` job also greps `formal/`
for `sorry`, `admit` and `axiom`.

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
