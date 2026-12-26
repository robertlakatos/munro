# Golden data (T10)

One file per test scene, written by `tools/make_golden.py` (do not edit by hand):

```bash
cd python && uv run python ../tools/make_golden.py --tables-root ..     # about 20 minutes for all scenes
```

Each file holds, for every pod at its suggested position (`scenes/README.md`, yaw 0):

- `muon.accepted_rate_hz`: the rate of `MuonTruth` messages whose unscattered line crosses a bar in all three
  planes (since T16 truth also covers muons scattered into the acceptance, QUESTIONS.md Q33; the test selects these);
- `muon.reached_rate_hz`: the rate of those with `reached_detector` true;
- `muon.event_rate_hz`: the rate of `MuonEvent` messages after scattering (T16): every muon is slowed down to the
  tracker, scattered, and counted with the exact probability that its scattered line fires a bar in every plane;
  the average over entry point, energy and scattering angles uses a deterministic Kronecker sequence;
- `muon.bins[]`: the accepted and reached rates per zenith and azimuth bin of the arrival direction, with the transmission;
- `neutron`: the expected neutron rate, the gamma background rate and their sum, the expected pulse rate;

every value with its quadrature uncertainty (the difference of a fine and a coarse quadrature). The values come
from a deterministic integration of the validated models (`physics/validation/`, `docs/validation/report.md`),
not from a Monte Carlo run. Provenance `own_model`.

`python/cosmic_emulator/tests/test_golden.py` runs the emulator for 2000 s of exposure per scene and requires
every count to agree within 4σ (QUESTIONS.md Q43). The test fails as stale when the scene, its environment file
or the model version differs from the one recorded in the file; regenerate the file in that case.
