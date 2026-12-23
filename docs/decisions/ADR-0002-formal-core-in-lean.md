# ADR-0002: Lean 4 as executable specification for the discrete core

- Status: Accepted (2026-12-23); extended by ADR-0005 (physics model proofs with Mathlib)

## Context
Code quality matters; the user asked whether logic can be proven correct in Lean and then carried into a production language.

## Decision
- Lean 4 covers the discrete logic only: channel map, deployment schedule invariants and plan validator, seed-stream derivation, configuration range rules.
- The Lean project is executable: `lake exe gen_vectors` produces JSON test vectors. Python must reproduce them exactly; CI fails on any mismatch or on stale vectors.
- Floating-point code itself is not proven. Physics model properties are proven on ℝ (ADR-0005); the code is checked by Lean `Float` vectors, an independent reference implementation, property-based tests and golden data from validated models.

## Consequences
- A manual port can drift from the proven model; the vectors catch that drift.
- No `sorry`, `admit` or new `axiom` may be merged.
