# cosmic_analysis

Analysis of raw detector records, as the onboard software and the viewer compute it (T12). No ROS and no
simulation truth (CLAUDE.md §5 rule 8): the inputs are muon hits, housekeeping messages and pod poses.

| Module | Content |
| --- | --- |
| `telescope` | The tracker as a pixel-pair muon telescope: pixel offset (Δi, Δj) of an event from the top and bottom planes, the open-sky expected rate of every offset (étendue × flux model above the detector threshold), the transmission histogram |
| `session` | Per-pod state: a histogram per measurement position (restarts when the pod moves), exposure from housekeeping, the neutron rate trail |
| `render` | Heat maps as RGB arrays with a sequential colour scale and a colour bar |

The transmission of a cell is observed / expected counts: 1 under the open sky (minus the detector
efficiency), lower where material shadows the pod. Approximations of the expectation: QUESTIONS.md Q50.

```python
from cosmic_analysis.telescope import open_sky_rate_hz, TransmissionHistogram, Hit, pixel_offset

expected = open_sky_rate_hz(tables, energy_min_gev=0.1, energy_max_gev=1000.0)  # (25, 25), Hz
histogram = TransmissionHistogram.empty(expected)
```
