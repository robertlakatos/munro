# Live mapping demo (T13)

Watch, in accelerated time, pods measuring under a structure or a pod driving across a field, and see the muon
density map and the soil-moisture map form from the raw detector records. The demo needs neither ROS, Docker, a GPU
nor Isaac Sim: a plain `uv` environment and [Foxglove](https://foxglove.dev) (desktop app or browser) are enough.

## Start

```bash
cd python
uv sync                                  # once
uv run python ../tools/build_tables.py --out ../tables   # once, if tables/ is missing
uv run cosmic-live imaging               # or: uv run cosmic-live field
```

Then open Foxglove, choose **Open connection → Foxglove WebSocket**, enter `ws://localhost:8765`, and import the
layout `python/cosmic_live/layouts/live_imaging.json` or `live_field.json` (**Layouts → Import from file**).

When the run ends, the server keeps serving the final maps until you press Ctrl+C.

| Option | Meaning |
| --- | --- |
| `--speed S` | simulated seconds per wall-clock second; `0` (default) runs as fast as the machine allows |
| `--duration-s T` | stop after `T` simulated seconds |
| `--time-acceleration A` | detector exposure seconds per simulated second (default: 1000 imaging, 300 field) |
| `--mcap FILE` | also record every topic to an MCAP file (open it later in Foxglove) |
| `--no-server --exit` | headless run, for example with `--mcap` |
| `--host 0.0.0.0` | serve another machine on the network (the default serves only this one) |
| `--backend reference` | the reference emulator instead of the Warp CPU backend (slower) |

On a DGX Spark class machine (Warp on CPU), the imaging demo runs at about 1.2× real time, so the whole campaign takes
about 7 minutes. The field demo runs about 8× faster than real time and covers the field in about 2 minutes.

## What you see

### Imaging (`slab_void`)

- **Scene:** the slab (translucent grey), the pods (blue cylinders) and the placeholder carrier (orange box) at the pod
  it carries.
- **Campaign:** `cosmic-plan` places two pods on 15 positions in 8 rounds (spacing 0.5 m, θ_max 40°). The carrier
  moves a pod, the pod measures, and the next round starts. One simulated second is 1000 s of exposure, so each
  position collects about 11 hours of muons.
- **`/maps/muon`:** a grid at the structure height (2.8 m). The colour is the relative transmission excess: the share
  of muons above what a uniform slab would let through. A void lets more muons through, so it appears as a positive
  spot. The weight field shows how well a cell is covered. The map needs about 1 h of exposure per position before a
  position counts, so it appears after the first round.
- **Images:** each pod's transmission heat map over the 25×25 pixel offsets (from T12).
- **Plot:** the muon rate of each pod.
- **Status:** simulated time, wall time, speed, muon events and the number of measurement positions in the map.

How to read it: the void (x 0–1 m, y 0–0.5 m) shows as the brightest well-covered spot. Cells at the edge of the
covered area have few counts: there the colour is noise. Compare it with the weight field.

### Field (`soil_patchy`)

- **Drive:** one pod on the carrier's deck drives a lawn-mower pattern at 4 m/s, with lanes 50 m apart, over
  350 m × 350 m. It turns on the spot at the end of each lane.
- **`/maps/moisture`:** volumetric soil moisture θ in m³/m³, on 20 m cells. The confidence field is the accumulated
  footprint weight.
- **`/maps/neutron_trail`:** the points where the housekeeping neutron counts were taken.
- **Plot:** the neutron rate. It falls where the soil is wet.
- **`/sim/truth/soil_moisture`:** the scene's moisture raster, hidden by default. **This is simulation truth.** The
  runner loads it for comparison only; the mappers never see it. Toggle it in the 3D panel to compare.

How to read it: the west half of the field is dry (0.10), the east half wet (0.30), and a wet disc and a dry strip lie
inside. The map is smoother than the raster. Each count averages the soil over a footprint of about 190 m (86 % of the
signal), so sharp edges become gradual. That is physics, not a bug.

## How the maps are made

Both mappers live in `python/cosmic_analysis/src/cosmic_analysis/mapping.py`. They use only the raw records and
model inputs that an onboard computer would have: the environment file, the threshold table and the site survey.

- **Moisture** (`MoistureMapper`): each housekeeping interval gives counts = neutron rate × exposure. The counts are
  corrected for pressure, humidity and module height (`docs/physics_models.md` §4) and inverted with the calibration
  function (§4.1), which takes N0 from the environment file (`needs_measurement`) and the site's bulk density and
  lattice water. The counts are spread over the grid with the footprint's radial weight (§4.3). Each cell's θ comes
  from the summed counts and exposure. The footprint size depends on θ itself, so the mapper iterates three times.
  See Q53.
- **Muon density** (`DensityMapper`): for a position with at least 1 h of exposure, the telescope histogram is fitted
  with a uniform-overburden model, ln T = a + b(sec θ − 1), over the directions that cross the whole structure. The
  residual of each pixel offset is back-projected along its direction onto the middle plane of the structure. Positions are combined, weighted by counts. See Q52.

## Known limits

- The structure's outer box (outline, bottom and top) is site-survey input, taken from the scene's outer geometry
  as the planner takes it; its interior is never used. The back-projection puts a void in the middle plane of
  the box (2.8 m) only. Telescope directions that leave the structure sideways are ignored.
- The muon map is a relative 2D picture, not a 3D density reconstruction. Its resolution is about the plane
  separation times the height over the pixel pitch (≈ 0.25 m at 3 m).
- With 15 positions × 11 h, the void appears at about 4σ (the fixed-seed acceptance run: peak +8 % at 0.13 m from
  the void centre, 3.7σ). Single bright cells at the edge of coverage are noise.
- The moisture map cannot be sharper than the footprint. RMSE against the raster itself is ≈ 0.07 m³/m³; RMSE
  against the footprint-weighted truth along the track is below 0.05 (the acceptance criterion; Q53).
- The carrier is a placeholder box (ADR-0004). The robot model comes from the robot team.
- The demo runs the same mappers outside ROS. The ROS 2 variant in `cosmic_viewer` comes after human validation.

## Checks

The slow acceptance tests run nightly. To run them locally:

```bash
cd python
MUNRO_SLOW=1 uv run pytest cosmic_live/tests/test_acceptance.py -q -s --no-cov
```

They check, with fixed seeds:

- the field RMSE against the footprint-weighted truth (≤ 0.05 m³/m³);
- the imaging peak position (within 0.5 m of the void centre).
