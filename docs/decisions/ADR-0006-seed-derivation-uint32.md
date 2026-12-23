# ADR-0006: 32-bit `rng_seed` and the stream-seed derivation (interface 0.3.0)

- Status: Proposed (to be accepted with the T02 pull request)
- Changes: spec sections 3 and 7; interface version 0.2.0 → 0.3.0
- Resolves: QUESTIONS.md Q03 (user decision, 2026-12-23)

## Context
Every random stream is derived from (`rng_seed`, component, capsule). The Lean model (T02) packs this key into 64 bits so that the SplitMix64 state is a single word. With a 64-bit `rng_seed` the key has 96 bits; no function from 96 to 64 bits is injective, so two streams could get the same seed and no proof could exclude it.

## Decision
- `simulation.rng_seed` is a `uint32` (0 to 4 294 967 295). The configuration validator rejects larger values.
- Stream key: (`rng_seed` < 2^32, component index < 2^16, capsule index < 2^16). The capsule index is 0 for the empty `capsule_id` and NN for `cNN`; component indices come from a fixed, append-only registry in `cosmic_core.rng` (T03).
- Packing: `rng_seed · 2^32 + component · 2^16 + capsule`.
- Stream seed: the first SplitMix64 output for the packed state, `mix64(packed + 0x9e3779b97f4a7c15 mod 2^64)` (Steele, Lea, Flood, OOPSLA 2014, doi:10.1145/2660193.2660195; constants of `splitmix64.c`, https://prng.di.unimi.it/splitmix64.c).
- The `capsules` list of the environment file must have at least one entry. The Lean rule set needs a definite answer, and an emulator without pods has nothing to do.

## Consequences
- Lean proves that the packing is injective on the declared ranges and that `mix64` has an inverse. Together these give the theorem that different stream keys never share a stream seed (`Munro.Seed.streamSeed_injective`). Within one valid configuration the capsules have distinct indices (`Munro.Config.capsuleIndices_nodup`).
- 4 294 967 296 distinct seeds remain; the current example seed 20261123 is unchanged.
- Environment files with `rng_seed ≥ 2^32` or `capsules: []` become invalid. Under spec §2 this is strictly a breaking change; no such file exists. It is released as 0.3.0 under the draft rule for 0.x interfaces added to spec §2 (QUESTIONS.md Q11, user decision).
