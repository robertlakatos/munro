# T15 – Story demo 2: reference beside the map, pod count, shielded neutrons

**Goal:** make the T14 story demo easier to judge and more instructive, following the user's review. The page compares Munro's map with the real site directly and states its error as it shrinks. The number of pods can be chosen: with one pod, the carrier keeps it on its deck and surveys the whole site stop by stop. The neutron model learns that structures above the soil shield it, so the demo can show honestly whether wet soil under the bridge reaches the detector. The park shrinks to a quarter of its area.
**Depends on:** T14  **Labels:** `physics`, `docs`

## Deliverables
1. **Reference beside the map:** the right-hand view is split. The upper half shows the gold reference (the real defects), the lower half shows what Munro reconstructs, with a shared camera. The left-hand world view stays. Per layer, the page shows a **map error** that shrinks as the survey goes on: the distance between the confident part of Munro's map (≥ 3σ, offset removed, edge band left out) and the gold map, relative to the gold map, after the best scale fit, with both smoothed alike (0 % = perfect, 100 % = no information; QUESTIONS.md Q60). For the soil moisture, the RMS difference from the reference. It also shows the defects found so far and a small curve of the error over time.
2. **Pod count:** `cosmic-live story --pods N`, N = 1…5.
   - With N ≥ 2, N − 1 imaging pods are placed round by round, and one pod rides on the deck for the park, as in T14.
   - With N = 1, the carrier keeps the only pod on its deck. It drives through the imaging positions it can reach and the park stops, measuring muons and neutrons on the way.
   - `--measure-h` and `--park-stop-h` set the exposure per stop. Each setting is recorded and cached separately.
3. **Shielded neutron model** (`docs/physics_models.md` §4.8): a structure above the soil reduces the high-energy cosmic-ray flux that produces the neutrons there.
   - The local shielding factor is S(p) = ∫ I(e) exp(−X(p, e, φ)/Λ) dΩ / ∫ I(e) dΩ. Here I(e) ∝ sin^m(e) with m = 2.3, where e is the elevation (Dunne et al. 1999; Balco 2007). X is the mass thickness of the scene solids along the ray, and Λ = 160 g/cm² (Gosse & Phillips 2001; Balco et al. 2008).
   - S scales each soil point's contribution in the footprint weighting (§4.3). The expected rate is multiplied by the footprint mean of S.
   - Proven in Lean: the elevation weights are exact cell integrals that sum to one, and 0 < S ≤ 1 with S monotone in X. Test vectors are generated from the Lean model.
   - Neglected effects are documented: neutrons produced or moderated in the structure itself, reflection, and the structure between soil and detector.
4. **Onboard correction:** the moisture mapper knows the as-designed structures. It weights each cell by the design's shielding factor and divides the expected count by the footprint mean of it. This reads only the design, not the defects or the truth.
5. **Park:** 200 m × 200 m with fewer, larger moisture zones and a wet patch under the bridge.
6. Guide, QUESTIONS entries, STATUS.

## Acceptance criteria
- [ ] The right-hand view shows the gold reference above Munro's map. The map error per layer falls over the recording, and its final value is reported in the guide.
- [ ] `cosmic-live story --pods 1` records a single-pod mission in which the pod never leaves the deck. `--pods 5` reproduces the T14 mission structure.
- [ ] The emulator's neutron rate under the bridge deck is below the open-field rate by the shielding factor (test). Far from any structure, the rate is unchanged (test, and the existing golden data).
- [ ] Lean: `lake build` passes without `sorry`. Python reproduces the new physics vectors.
- [ ] The guide states, with numbers from the recordings, how much of the neutron signal under the bridge comes from the soil beneath it, and whether the wet patch there shows in the map.
- [ ] All CLAUDE.md §7 gates pass.

## Out of scope
- Neutron transport through the structure (production, moderation and reflection in concrete): it would need a Monte Carlo code (ADR-0005 keeps it out of the product).
- Isaac Sim (T11).
