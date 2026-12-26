# Story demo: bridge, garage and park (T14, T15)

A demo for people who have not seen the project before. On one virtual site, the Munro carrier works on its own:

1. it **surveys** the site, driving once around the structures (the LiDAR sweep is drawn for illustration);
2. it **places four imaging pods** under the bridge and the garage, leaves them measuring for 10 hours, then moves them to the next positions, round after round;
3. while the pods measure, it takes a fifth pod on its deck and **measures soil moisture** across the park, stop by stop, and is back in time for the next round;
4. at the end it collects the pods and returns to the depot.

The left view is the **real world** as you would see it on site: the defects and the soil moisture are invisible.
The right side is split. The upper half is the **reference**: the real defects and the real soil moisture of the scene, for comparison only. The lower half shows only **what Munro reconstructs from the raw detector data**, with its **overlap** with the reference as the survey goes on. All three views share one camera. The whole campaign would take about 10 days of real time; the player compresses it into minutes.

**With one pod** (`--pods 1`, T15) there is nothing to relocate: the pod stays on the carrier's deck, and the carrier drives it from position to position under the bridge and the garage, then through the park, measuring muons and neutrons at every stop. The same work takes about six weeks (QUESTIONS.md Q59).

No Isaac Sim, ROS, Docker or GPU is needed: a plain `uv` environment and an ordinary browser (Firefox, Chrome, Safari).

## Start

```bash
cd python
uv sync
uv run cosmic-live story
```

- The **first start records** the mission with the emulator (about 245 h of real time). Each pod runs in its own process, so this takes about five minutes on a CPU with five or more cores (about half an hour in one process); progress is printed. The recording is cached under `~/.cache/munro/story/<key>`; later starts replay it at once, without planning. A changed scene, table, setting, backend or planner or recorder version records again; `--rebuild` forces it.
- Then the browser opens `http://localhost:8080`. Use `--no-browser` to open it yourself, `--port` to change the port, `--host 0.0.0.0` to watch from another machine on your network.
- `--record-only` records and exits. `--pods N` (1–5, default 5) sets the number of pods: N − 1 imaging pods and one neutron pod, or with N = 1 a single pod that never leaves the deck. `--measure-h` (exposure per imaging position, default 10 h), `--park-stop-h` (per park stop, default 2 h) and `--time-acceleration` change the mission. Every setting is recorded and cached separately. `--workers N` limits the recording to N processes; the recording is the same for any N.
- With one pod the recording runs in a single process: about 16 minutes for the 1 019 h mission on a 20-core CPU.

## The site

| Part | Where | What is hidden inside |
| --- | --- | --- |
| Bridge deck, 36 m × 10 m, 6.0–6.8 m up, on two abutments | x −18…18 m, y −5…5 m | an air void, honeycombed concrete and a steel plate over the open span; a water-filled pocket and a thin delamination above the garage |
| Garage roof, 14 m × 14 m, 3.0–3.3 m up, on nine columns | x 2…16 m, y −11…3 m: half under the bridge, half beside it | an air void and honeycombed concrete under the bridge; an air void beside it |
| Park, 200 m × 200 m | around the structures | dry sandy west (0.07 m³/m³), a wet stream band in the south (0.40), a wet meadow in the north-east (0.38), wet soil under the west half of the bridge deck (0.35, x −18…2 m), elsewhere 0.18 |

The exact list is `SITE_DEFECTS` in `python/cosmic_scene/src/cosmic_scene/scenes.py`; the scene is `scenes/bridge_garage_park`.
The carrier is the concept model `assets/munro_carrier_v0` (QUESTIONS.md Q55).

## Controls

- **Play / pause** (or the space bar). **Timeline:** click or drag to jump; blue bars are imaging rounds, green bars park stops.
- **Speed:** *Auto* slows down while the carrier drives or handles a pod and speeds up while the pods measure. Fixed speeds: 1 s of the page = 1 s, 1 min, 10 min, 1 h, 6 h or 1 day of real time. The header shows the **real time elapsed** since the start of the mission and the current speed.
- **Muons / Neutrons:** show particles arriving at the pods. Their number per second follows the measured rates times the speed, but never more than **Max per second** (5–400), so fast playback does not turn into noise. Muon directions come from detected events; neutron paths are illustrative (the page says so).
- **Bridge deck / Garage roof / Soil moisture:** show or hide each map. The deck map covers the roof map when seen from above; hide the deck to see the roof.
- **Truth outlines** draws the defect outlines over Munro's map as well (the reference always shows them).
- **Camera:** *Bridge & garage*, *Park*, *Follow robot*. Drag to rotate, scroll to zoom, right-drag to pan, in any of the three views; they share the camera.
- The header shows the **pod count** of the recording. The **defect list** folds away with a click on its heading, to free the map.
- **HU / EN:** interface language.

## Reading the maps

- **Layer maps (muons).** One map per structure, in the middle of its thickness. Red: more muons than the as-designed structure lets through, so material is missing (a void, honeycombed concrete, water instead of concrete). Blue: fewer muons, so extra material (the steel plate). Opacity grows with the amount of data behind each cell. The maps compare the counts with the design (outer boxes, nominal materials) and back-project each direction onto both planes; a defect focuses in its own plane and smears in the other (laminography, Q56).
- **Moisture map (neutrons).** 10 m cells, light = dry, dark blue = wet, opacity by exposure. Each neutron measurement averages the soil over a footprint of about 190 m, so the map is smooth by nature (Q53). Under a structure, fewer neutrons are produced in the soil (the concrete above absorbs part of the cosmic rays that make them, `docs/physics_models.md` §4.8); the mapper knows the drawings and corrects for that, so a pod under the bridge does not read the soil as wetter than it is.
- **Reference (upper half).** Truth minus design, per layer, in kg/m² (red = missing material), and the scene's moisture raster.
- **Overlap (IoU).** Per layer: the cells where the map stands out by at least 3σ (red or blue), compared with the cells where the reference has a defect (more than 4 kg/m² missing or extra). A cell in both with the same colour counts as a hit. The overlap is the hits divided by the cells marked by either of them (intersection over union). 0 % = the map shows nothing yet, 100 % = it marks exactly the defect cells. The map's overall offset and a 1 m band along the edges are left out (QUESTIONS.md Q60). For the soil moisture, the page shows the RMS difference between the map and the reference on the 10 m cells, in m³/m³: the moisture map has no sharp zones to overlap. A small curve beside each value shows its course so far.
- **Defect list.** Each defect with its significance in standard deviations over its footprint. ✓ = found (≥ 3σ with the sign the gold predicts), … = not yet, ✗ = not found at the end. Click a defect to fly the camera to it.

## What to expect

Results of the two recordings made with the default exposures (10 h per imaging position, 2 h per park stop), recorded again with muon model 0.5.0 (T16: every muon is scattered before the 3-plane test, `docs/physics_models.md` §2.4). Times are real time; "first found" is when the map first showed the defect at ≥ 3σ.

| | 5 pods (default) | 1 pod on the deck |
| --- | --- | --- |
| Mission | 245 h (10.2 days) | 1 019 h (42.5 days) |
| Imaging positions | 93 | 89 (4 left out: the carrier does not fit next to the abutments and columns) |
| Recording time (20-core CPU, shared with other jobs) | about 11 min (5 processes) | about 30 min (1 process) |
| Defects found at the end | 7 of 8 | 6 of 8 |
| Overlap (IoU) at the end, deck / roof | 26 % / 36 % | 20 % / 38 % |
| Soil moisture at the end: RMS against the reference, correlation | 0.066 m³/m³, 0.78 | 0.084 m³/m³, 0.49 |
| Soil moisture: RMS of a constant map (the reference's mean over the same cells) | 0.084 m³/m³ | 0.084 m³/m³ |
| Shared fit of the layer maps, coefficient c of ln T_design (QUESTIONS.md Q56) | 0.030 (0.132 with model 0.4.0) | 0.047 |

| Defect | Where | 5 pods: result, first found | 1 pod: result, first found |
| --- | --- | --- | --- |
| Air void, 1.6 m × 1.2 m × 0.4 m | deck, open span | +14.6σ, day 3.4 | +15.1σ, day 2.8 |
| Steel plate, 1.2 m × 1.2 m × 8 cm | deck, open span | −9.6σ (fewer muons), day 3.2 | −8.0σ, day 0.8 |
| Water-filled pocket | deck, above the garage | +6.5σ, day 6.1 | +5.8σ, day 9.3 |
| Thin delamination, 6 cm | deck, above the garage | +3.5σ, day 4.8 | +2.5σ: not found at the end (≥ 3σ for a while from day 25.5) |
| Air void | roof, under the bridge | +6.2σ, day 6.1 | +4.2σ, day 9.3 |
| Air void | roof, beside the bridge | +10.9σ, day 0.6 | +10.3σ, day 17.3 |
| Honeycombed concrete, 2 m × 2 m | deck, open span | +4.1σ, day 5.3 | +4.0σ, day 31.4 |
| Honeycombed concrete, 1.6 m × 1.6 m | roof, under the bridge | +2.1σ, not found | +2.6σ, not found (≥ 3σ for a while from day 13.1) |

Before T16 (model 0.4.0) the two honeycombed patches were not found (+2.3σ and +1.3σ with five pods), nor was the delamination (+2.95σ). The emulator then lost the muons that scattering carries into the tracker's acceptance. Those are mostly low-energy muons, and the honeycombs let through just such muons, so their signal was weakened most.

- **Overlap.** It starts at 0 % and rises in steps as defects appear. With five pods, the deck reaches 19 % on day 4 and 27 % on day 7, then settles at 26 %. The roof reaches 24 % on day 1 (the void beside the bridge) and 36 % at the end. It stays well below 100 % for two reasons, both visible on the page (end of the five-pod recording):
  - **Defects found over their footprint, not cell by cell.** The map covers the strong defects almost cell for cell: the deck void 24 of 24 cells, the steel plate 16 of 16, the water pocket 16 of 24, the roof voids 16 of 16 and 23 of 24. The two honeycombed patches and the thin delamination make up 144 of the deck's 208 defect cells and 36 of the roof's 76. The deck honeycomb and the delamination now reach 3σ over their whole footprint, but only 14 of their 144 cells reach it alone, and the roof honeycomb none of its 36.
  - **Blurred outlines.** Of the 62 deck cells the map flags outside any defect, 47 lie within 1 m of one: the strong spots come out wider than the defect, because of the ±0.5 m smoothing and the angular spread of the muons.
  - With one pod, the delamination reaches 3σ over its whole footprint for a while but ends below it.
- **One pod against five.** With the same 10 h per position, one pod ends with about the same image quality but takes four times as long. It finds the defects in a different order: it measures the nearest positions first, so the open span comes first and the garage later.
- **Stacked defects separate.** The water pocket in the deck and the void in the roof below it sit on the same vertical line; each shows in its own layer map.
- **The honeycombed patches are at the limit.** Lighter concrete lets through mostly muons that would have barely made it anyway; they arrive at the pod with little energy and scatter. The deck patch (2 m × 2 m, under nothing else) shows at 4σ over its footprint but hardly in single cells. The roof patch is smaller (1.6 m × 1.6 m) and lies under the deck as well, so its muons cross 1.1 m of concrete; it stays at 2–2.6σ (QUESTIONS.md Q56).
- **The park map, five pods.** The neutron pod maps the park while it rides on the deck between the imaging rounds. The map shows the dry sandy west, the wet meadow in the north-east and the wet stream band in the south; each neutron count averages the soil over about 190 m, so the zones come out smooth and their contrast reduced (map 0.10–0.33 against 0.07–0.40 in the reference).
- **The park map, one pod.** The single pod also feeds the moisture map during the 890 h it spends under and around the structures, seven times its 128 h in the park. Those readings average the soil over the same 190 m and pull the whole map towards the site's middle: the map spans only 0.14–0.25, correlation 0.49. Its RMS error, 0.084 m³/m³, is the same as that of a constant map at the reference's mean, so as a number it is no better than knowing the average; only the correlation shows that the zones point the right way. With five pods the error, 0.066, is a fifth below the constant map's. More park time per stop (`--park-stop-h`) or a mapper that weighs each location once would balance it; the T14 choice to map the park only with the pod on the deck (Q57) avoids this with five pods.

### Wet soil under the bridge: do its neutrons reach the detector?

Yes, but weakened. The deck (0.8 m of concrete, 6 m up) absorbs part of the high-energy cosmic rays that produce the neutrons in the soil below it, so less is produced there (`docs/physics_models.md` §4.8):

- Right under the deck the shielding factor is 0.43: the soil there produces 43 % of the neutrons it would in the open (0.27 under the deck and the garage roof together).
- For a pod on the carrier in the middle of the wet patch (x = −8 m, y = 0), the wet patch would give 36 % of the signal without the deck; with the deck it gives 21 %. The pod reads a footprint moisture of 0.21 m³/m³ instead of the 0.24 it would read without the deck (open park 0.18). The detector does see the wet soil, at about half its weight.
- **In the map.** With one pod, which measures there for days, the four 10 m cells over the patch read 0.21–0.24 against 0.21 around the structures; the reference is 0.25 against 0.18. The patch shows as a slight rise, a quarter of its true contrast. With five pods the neutron pod never stops under the bridge, and the patch does not show (0.13–0.16 against 0.17 around).
- Without the onboard correction the shielded pod would read fewer neutrons and take the soil for wetter than it is. The mapper knows the drawings and corrects for the deck; it never sees the truth (Q58 item 5).
- The model leaves out the neutrons produced and slowed down in the concrete itself and reflected by it (Q58 item 3): a real reading under a structure is a model estimate until it is compared with measurements.

## Known limits

- Navigation is a grid A* around the known structures (a stand-in for the robot team's stack, Q56); there is no SLAM, no unknown obstacle and no localisation error. Speed, turn rate and arm times are placeholders (Q39, Q55).
- One horizontal plane per structure, not a 3D reconstruction.
- Defects much smaller than about 0.5 m across, or thinner than a few centimetres, are below what ten days of cosmic muons can show; the list says so honestly.
- Maps are stored every 4 s of simulation time (about 1.1 h of real time) and quantised to 8 bits; they are smoothed over ±0.5 m for display and for the overlap (the defect scores use the unsmoothed sums).
- The gold reference reads the scene's truth; only `cosmic_live.story.gold` does that, and the reconstruction never sees it (CLAUDE.md §5 rule 8).

## How it fits the real software

The planner (`cosmic_planner`), the emulator (`cosmic_emulator`) and the mappers (`cosmic_analysis`) are the same packages the ROS 2 nodes and the Isaac Sim extension use. The recorder replaces ROS with direct calls, so the demo runs anywhere; with Isaac Sim (T11) the same mission can drive the carrier in the simulator.
