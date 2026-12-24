# Story demo: bridge, garage and park (T14)

A demo for people who have not seen the project before. On one virtual site, the Munro carrier works on its own:

1. it **surveys** the site, driving once around the structures (the LiDAR sweep is drawn for illustration);
2. it **places four imaging pods** under the bridge and the garage, leaves them measuring for 10 hours, then moves them to the next positions, round after round;
3. while the pods measure, it takes a fifth pod on its deck and **measures soil moisture** across the park, stop by stop, and is back in time for the next round;
4. at the end it collects the pods and returns to the depot.

The left view is the **real world** as you would see it on site: the defects and the soil moisture are invisible.
The right view shows only **what Munro reconstructs from the raw detector data**, and, on request, the **gold** reference map (the truth of the scene) for comparison. The whole campaign would take about 10 days of real time; the player compresses it into minutes.

No Isaac Sim, ROS, Docker or GPU is needed: a plain `uv` environment and an ordinary browser (Firefox, Chrome, Safari).

## Start

```bash
cd python
uv sync
uv run cosmic-live story
```

- The **first start records** the mission with the emulator (about 245 h of real time). Each pod runs in its own process, so this takes about five minutes on a CPU with five or more cores (about half an hour in one process); progress is printed. The recording is cached under `~/.cache/munro/story/<key>`; later starts replay it at once, without planning. A changed scene, table, setting, backend or planner or recorder version records again; `--rebuild` forces it.
- Then the browser opens `http://localhost:8080`. Use `--no-browser` to open it yourself, `--port` to change the port, `--host 0.0.0.0` to watch from another machine on your network.
- `--record-only` records and exits. `--measure-h`, `--park-stop-h` and `--time-acceleration` change the mission (and record again). `--workers N` limits the recording to N processes; the recording is the same for any N.

## The site

| Part | Where | What is hidden inside |
| --- | --- | --- |
| Bridge deck, 36 m × 10 m, 6.0–6.8 m up, on two abutments | x −18…18 m, y −5…5 m | an air void, honeycombed concrete and a steel plate over the open span; a water-filled pocket and a thin delamination above the garage |
| Garage roof, 14 m × 14 m, 3.0–3.3 m up, on nine columns | x 2…16 m, y −11…3 m: half under the bridge, half beside it | an air void and honeycombed concrete under the bridge; an air void beside it |
| Park, 400 m × 400 m | around the structures | dry sandy west, a wet stream band in the south, a wet meadow in the north-east, a dry knoll |

The exact list is `SITE_DEFECTS` in `python/cosmic_scene/src/cosmic_scene/scenes.py`; the scene is `scenes/bridge_garage_park`.
The carrier is the concept model `assets/munro_carrier_v0` (QUESTIONS.md Q55).

## Controls

- **Play / pause** (or the space bar). **Timeline:** click or drag to jump; blue bars are imaging rounds, green bars park stops.
- **Speed:** *Auto* slows down while the carrier drives or handles a pod and speeds up while the pods measure. Fixed speeds: 1 s of the page = 1 s, 1 min, 10 min, 1 h, 6 h or 1 day of real time. The header shows the **real time elapsed** since the start of the mission and the current speed.
- **Muons / Neutrons:** show particles arriving at the pods. Their number per second follows the measured rates times the speed, but never more than **Max per second** (5–400), so fast playback does not turn into noise. Muon directions come from detected events; neutron paths are illustrative (the page says so).
- **Bridge deck / Garage roof / Soil moisture:** show or hide each map. The deck map covers the roof map when seen from above; hide the deck to see the roof.
- **Munro's map / Gold (truth):** switch the right view between the reconstruction and the gold reference. **Truth outlines** draws the defect outlines over the reconstruction.
- **Camera:** *Bridge & garage*, *Park*, *Follow robot*. Drag to rotate, scroll to zoom, right-drag to pan; both views share the camera.
- **HU / EN:** interface language.

## Reading the maps

- **Layer maps (muons).** One map per structure, in the middle of its thickness. Red: more muons than the as-designed structure lets through, so material is missing (a void, honeycombed concrete, water instead of concrete). Blue: fewer muons, so extra material (the steel plate). Opacity grows with the amount of data behind each cell. The maps compare the counts with the design (outer boxes, nominal materials) and back-project each direction onto both planes; a defect focuses in its own plane and smears in the other (laminography, Q56).
- **Moisture map (neutrons).** 20 m cells, light = dry, dark blue = wet, opacity by exposure. Each neutron measurement averages the soil over a footprint of about 190 m, so the map is smooth by nature (Q53).
- **Gold.** Truth minus design, per layer, in kg/m² (red = missing material), and the scene's moisture raster.
- **Defect list.** Each defect with its significance in standard deviations over its footprint. ✓ = found (≥ 3σ with the sign the gold predicts), … = not yet, ✗ = not found at the end. Click a defect to fly the camera to it.

## What to expect

Results of the recording made with the default settings (245 h of real time, 93 imaging positions, 64 park stops, 21.5 million detected muons). The time is the real time at which the map first showed the defect at ≥ 3σ.

| Defect | Where | Result | First found |
| --- | --- | --- | --- |
| Air void, 1.6 m × 1.2 m × 0.4 m | deck, open span | found, +14.5σ | day 3.4 |
| Steel plate, 1.2 m × 1.2 m × 8 cm | deck, open span | found, −10.8σ (fewer muons) | day 3.1 |
| Water-filled pocket | deck, above the garage | found, +6.0σ | day 6.1 |
| Thin delamination, 6 cm | deck, above the garage | found, +3.0σ (just) | day 4.1 |
| Air void | roof, under the bridge | found, +6.1σ | day 6.1 |
| Air void | roof, beside the bridge | found, +10.5σ | day 0.5 |
| Honeycombed concrete, 2 m × 2 m | deck, open span | not found, +1.8σ | – |
| Honeycombed concrete | roof, under the bridge | not found, +1.1σ | – |

- **Stacked defects separate.** The water pocket in the deck and the void in the roof below it sit on the same vertical line; each shows in its own layer map.
- **The two honeycombed patches are out of reach.** Lighter concrete lets through only muons that would have barely made it anyway; they arrive at the pod with little energy and scatter, so they no longer point back at the patch (QUESTIONS.md Q56). The gold map shows them; Munro's map does not. That is the honest answer for a ten-day campaign.
- **The park map** shows the dry sandy west (about 0.12 m³/m³ against 0.07 in the gold), the wet meadow in the north-east (up to about 0.29 against 0.38) and a trace of the stream band in the south. Every neutron count averages the soil over about 190 m, so the zones come out smooth and their contrast reduced; the small dry knoll is below that resolution. Against the gold raster on 20 m cells: correlation 0.77, RMSE 0.054 m³/m³. Only the neutron pod riding on the carrier feeds this map (Q57).
- The bands along the long edges of the deck map (−2 % to −3 %) come from rays that leave the deck through its side faces near the edge; read the map inside them.

## Known limits

- Navigation is a grid A* around the known structures (a stand-in for the robot team's stack, Q56); there is no SLAM, no unknown obstacle and no localisation error. Speed, turn rate and arm times are placeholders (Q39, Q55).
- One horizontal plane per structure, not a 3D reconstruction.
- Defects much smaller than about 0.5 m across, or thinner than a few centimetres, are below what ten days of cosmic muons can show; the list says so honestly.
- Maps are stored every 4 s of simulation time (about 1.1 h of real time) and quantised to 8 bits; they are smoothed over ±0.5 m for display (the scores use the unsmoothed sums).
- The gold reference reads the scene's truth; only `cosmic_live.story.gold` does that, and the reconstruction never sees it (CLAUDE.md §5 rule 8).

## How it fits the real software

The planner (`cosmic_planner`), the emulator (`cosmic_emulator`) and the mappers (`cosmic_analysis`) are the same packages the ROS 2 nodes and the Isaac Sim extension use. The recorder replaces ROS with direct calls, so the demo runs anywhere; with Isaac Sim (T11) the same mission can drive the carrier in the simulator.
