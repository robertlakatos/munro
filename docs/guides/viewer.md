# Watching the detector data in Foxglove

The viewer demo runs two pods under a concrete slab with a hidden void (`scenes/slab_void`). The viewer (`ros2/cosmic_viewer`) turns their raw data into a muon transmission heat map per pod, a summary and a neutron rate trail. Foxglove shows them, along with the detector rates and the pod frames.

## 1. Start the demo

With Docker (no ROS on the host):

```bash
docker compose up demo          # first run builds the image (tables included): several minutes
```

With ROS 2 Jazzy on the host (see `run-without-isaac-sim.md` for the virtual environment and the tables):

```bash
export MUNRO_ROOT=/path/to/munro
ros2 launch cosmic_bringup demo.launch.py
```

Either way the demo runs until stopped (Ctrl+C). `foxglove_bridge` listens on port 8765. Useful arguments, for `ros2 launch` or after `docker compose run --rm --service-ports demo ros2 launch cosmic_bringup demo.launch.py`:

| Argument | Effect |
| --- | --- |
| `real_time_factor:=5.0` | Simulation runs five times faster than the wall clock |
| `scenario:=carry_and_place.yaml` | The carrier brings pod `c01` and places it; its histogram restarts when it stops |
| `record:=true bag:=/bags/demo` | Also record everything to an MCAP bag (with Docker: in `./bags`) |
| `foxglove_port:=8766` | Another port |

## 2. Connect Foxglove

1. Install the Foxglove app (Linux, macOS, Windows; a `.deb` exists for arm64 too) or use the web app at `app.foxglove.dev`. It needs a free Foxglove account. Live WebSocket connections need a seat that allows them; a new account gets one.
2. *Open connection → Foxglove WebSocket*, URL `ws://localhost:8765` (or the host's address).
3. *Layouts → Import from file*: `ros2/cosmic_viewer/layouts/munro_demo.json`.

## 3. What you see

| Panel | Content |
| --- | --- |
| 3D (top left) | The frames of both pods in `map` and the neutron trail: one sphere per housekeeping message, coloured from light (low rate) to dark blue (high rate) |
| Muon / neutron rate (bottom left) | `muon_rate_hz` and `neutron_rate_hz` of the housekeeping of both pods, over simulation time |
| Heat maps (top right) | Transmission per direction bin of `c01` and `c02` |
| Summaries (bottom right) | Exposure, events, overall transmission and the colour scale of each heat map |

The scenes run at `time_acceleration` 100: one simulated second is 100 s of exposure. Cells stay grey until they have 20 expected counts: the central cells fill in within a few seconds of wall-clock time, the edges within minutes.

How to read a heat map (details in `ros2/cosmic_viewer/README.md`):
- the centre is the vertical; right is the pod's +X side (forward), up its +Y side (left);
- each cell is observed / expected counts against open sky, so below 1 means material absorbed muons from that direction;
- a void is a patch of higher transmission. In `slab_void` the void is centred at (0.5, 0.25) m, 2.8 m up, between the two pods (`scenes/README.md`). `c01` at (0, 0) sees it up and to the right of the centre (+X, slightly +Y); `c02` at (1, 0) sees it up and to the left (−X, slightly +Y). The effect is small, about +1.75 % in the best (θ, φ) bin of the golden data (`tests/golden/slab_void.json` against `slab.json`), so it stands out of the noise (3σ) only after roughly 30 000 counts in that bin: tens of minutes of wall-clock time at `real_time_factor:=1`. A larger `real_time_factor` shortens this as far as the machine keeps up. T13 adds a demo built for watching the image form.

The overall transmission under the slab is about 0.9. The statistical error of a cell is about 1/√(counts): 1000 counts give 3 %.

## 4. Troubleshooting

- **No connection:** check that port 8765 is published (`docker compose ps`) and that no firewall blocks it.
- **Empty heat maps:** the run waits until the viewer and the emulator are ready (scene and tables loaded); watch the log for `viewing pods`.
- **The layout shows no data for other pods:** it is made for `c01` and `c02`. Change the topic names in the panel settings.
