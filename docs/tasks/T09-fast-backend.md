# T09 – Fast backend (NVIDIA Warp) with equivalence tests

**Goal:** the same physics as T06, fast enough for time acceleration ≥ 100 with several pods, without changing results.
**Depends on:** T06  **Labels:** `emulator`

## Deliverables
- Warp kernels for muon sampling, BVH ray traversal and hit generation; backend selectable (`reference` | `warp`), Warp running on `cpu` in CI and `cuda` when available.
- Equivalence tests: identical event streams for identical RNG input where the algorithm is deterministic; statistical equivalence tests (rates, angular histograms, chi-square/KS with fixed thresholds) where ordering differs.
- The Warp kernels are shared with the Isaac Sim extension (T11); keep them free of ROS and of Isaac Sim imports.
- Benchmark script and a results table in `docs/guides/performance.md`.

## Acceptance criteria
- [ ] Equivalence tests green on CPU in CI.
- [ ] Documented speed-up; reference backend stays the default in tests.
