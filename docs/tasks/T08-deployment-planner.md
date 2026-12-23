# T08 – Deployment planner for k capsules

**Goal:** given a site, plan where the k pods go and in which order, provably consistent with the Lean model.
**Depends on:** T03, T04 (T07 for the ROS part)  **Labels:** `planner`

## Deliverables
1. `cosmic_planner.coverage`: candidate positions on a grid inside the free floor area (from the scene or a 2D occupancy map), field of view a ≈ π(h·tanθ_max)² at structure height h, greedy set cover for v-fold coverage → n positions.
2. `cosmic_planner.schedule`: k from the Lean formula, round-robin baseline plan, and an improved plan (fewer carrier metres per round) that must still pass the validator.
3. `cosmic_planner.route`: carrier route per round (nearest neighbour + 2-opt), pick/place actions, time estimate.
4. `cosmic_planner.validate`: Python port of `checkPlan`; must match the Lean vectors.
5. CLI `cosmic-plan --scene ... --window-h ... --out plan.yaml`; plan YAML consumed by `cosmic_pose_scripts` to animate a full campaign (ties into T07).
6. Visual check: a PNG/SVG plot of positions, coverage and route generated in tests.

## Acceptance criteria
- [ ] Every generated plan passes `validate`; Hypothesis generates random sites and parameters.
- [ ] Validator reproduces all `check_plan` vectors, including invalid ones.
- [ ] Mutation score ≥ 80 % on `validate` (nightly).
