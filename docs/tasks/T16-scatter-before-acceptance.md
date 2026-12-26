# T16 – Scatter before the acceptance test

**Goal:** fix a physics bug found in the T15 review, before T11. `Emulator._muons` applies the tracker's three-plane acceptance to the *unscattered* line, and scatters only the muons it accepted. Muons that scattering carries out of the acceptance are lost correctly, but muons that scattering carries *into* it are never added. Under concrete, this lowers the event rate by a few percent and biases the per-direction counts in a way that depends on the thickness. `docs/physics_models.md` §2.4 ("changes nothing") and QUESTIONS.md Q32 claim the opposite and are wrong on this point.
**Depends on:** T15  **Labels:** `physics`

## Deliverables
1. **Failing test first:** under a wide homogeneous concrete slab (0.3, 0.4 and 0.8 m), the emulator's event rate must match an independent calculation. That calculation scatters every muon entering the top plane, then applies the three-plane test. The expected ratio of the old rate to the correct rate is about 0.97.
2. **Fix** (reference and Warp backends share the ordering in `Emulator._muons`):
   - scatter first, then apply the acceptance;
   - if a prefilter is used for speed, it has a margin and a test shows that it does not bias the rate;
   - a test shows that the generation region covers every line that can pass after scattering.
3. **MuonTruth for scattered-in muons:** defined in QUESTIONS.md Q33; the message and the spec stay unchanged.
4. **Golden data** for the event rate after scattering; muon model version bumped; §2.4 and Q32 corrected.
5. **Story missions re-recorded** (5 pods and 1 pod). The guide reports:
   - the fitted coefficient c of the shared layer fit (≈ 0.23 before the fix, expected near 0);
   - the defect significances;
   - whether the Q56 explanation for the honeycombs still holds;
   - the RMS of a constant moisture map next to the moisture results.
6. **Neglected effects** (§3.6), with cited sources:
   - the electron/positron background;
   - the barometric effect on muons;
   - the unvalidated flux below 0.58 GeV/c.

## Acceptance criteria
- [ ] The slab test fails on the old code with ratios near 0.97, and passes after the fix within its statistical tolerance.
- [ ] A test shows that the prefilter (if any) does not bias the rate, and that the generation region covers the acceptance after scattering.
- [ ] Golden data contain the event rate after scattering; the model version is bumped; §2.4, Q32 and Q33 are corrected.
- [ ] Both story missions are re-recorded. The guide states c, the significances, the Q56 verdict and the constant-map RMS.
- [ ] The three neglected effects are in §3.6 with sources.
- [ ] All CLAUDE.md §7 gates pass.

## Out of scope
- Lateral displacement of scattered muons (§3.6; still neglected).
- Isaac Sim (T11).
