# T03 – Python core package and configuration

**Goal:** `python/cosmic_core` with the discrete logic and configuration handling, proven equal to the Lean vectors.
**Depends on:** T02  **Labels:** `core`

## Deliverables
- uv workspace (`pyproject.toml` at `python/`), shared ruff/mypy/pytest config, CI job `python-quality` running all gates of CLAUDE.md §7.
- `cosmic_core.channels` (encode/decode, bar centre positions), `cosmic_core.frames` (frame names with capsule prefix per ADR-0003, frame-chain composition for translations), `cosmic_core.units` (typed helpers, no magic numbers), `cosmic_core.rng` (SplitMix64 stream derivation, numpy `Generator` factory), `cosmic_core.config` (JSON Schema for `cosmic_environment.yaml` 0.2.0, loader returning frozen dataclasses, validator with readable errors, CLI `cosmic-config check <file>`).
- Tests: vector tests against `tests/vectors/*.json`; Hypothesis properties (round trips, ranges, determinism); example config files valid and invalid.

## Acceptance criteria
- [ ] All Lean vectors reproduced exactly.
- [ ] Coverage ≥ 90 % (branch), mypy strict, ruff clean.
- [ ] Nightly workflow with `mutmut` on `channels`, `rng`, `config` (threshold 80 %).
