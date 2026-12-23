# T02 – Formal core in Lean 4 and test vectors

**Goal:** an executable, proven specification of the discrete logic (ADR-0002) and a vector generator that Python must match.
**Depends on:** T01  **Labels:** `formal`

## Scope
`formal/` Lean 4 project (core Lean, no Mathlib unless you justify it in the PR):
1. **Channel map:** `encode : Fin 3 → Fin 2 → Fin 13 → Fin 78` and `decode`; prove `decode ∘ encode = id` and `encode ∘ decode = id`.
2. **Capsule count:** `positionsNeeded`, `capsulesNeeded n tPos tMove tWindow = ⌈n·(tPos+tMove)/tWindow⌉` on natural numbers (time in integer seconds); prove `capsulesNeeded < n` whenever `tPos + tMove > 0`, `tWindow ≥ 2·(tPos+tMove)` and `n ≥ 2`; prove `capsulesNeeded ≥ 1` for `n ≥ 1`.
3. **Schedule model:** a plan is a list of `(round, capsule, position)` assignments. Define `validPlan` (every position exactly once; no capsule twice in one round; capsule ids < k; rounds = ⌈n/k⌉ for the round-robin plan). Implement `roundRobinPlan n k` and prove `validPlan (roundRobinPlan n k)`. Implement the decidable checker `checkPlan` and prove `checkPlan p = true ↔ validPlan p`.
4. **Seed derivation:** define the stream key as a tuple (`seed`, component index, capsule index) and its 64-bit packing; prove injectivity over the declared ranges (component < 2^16, capsule < 2^16, seed < 2^32). The actual 64-bit mixing function (SplitMix64) is specified, not proven; its outputs go into the vectors.
5. **Config rules:** the range rules of spec section 7 as a decidable predicate.
6. `lake exe gen_vectors` writes `tests/vectors/{channel_map,capsules_needed,plans,check_plan,seed_streams,config_rules}.json`, including invalid cases for the checkers.

## Acceptance criteria
- [ ] `lake build` green; no `sorry`/`admit`/new `axiom` (CI check).
- [ ] Vectors committed; CI regenerates them and fails on diff.
- [ ] `formal/README.md` explains each theorem in one sentence and how vectors are used.

## Out of scope
Floating-point physics, geometry.
