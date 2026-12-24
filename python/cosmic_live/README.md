# cosmic_live

Live mapping demo (T13): runs the emulator on a demo scenario, builds the muon density map and the soil-moisture map
from the raw records (`cosmic_analysis.mapping`) and serves everything to Foxglove over WebSocket. No ROS, Docker or
GPU needed.

```bash
uv run cosmic-live imaging   # slab_void, two pods, a cosmic-plan campaign
uv run cosmic-live field     # soil_patchy, one pod on a lawn-mower drive
```

Connect Foxglove to `ws://localhost:8765` and import a layout from `layouts/`. Full guide:
[docs/guides/live_demo.md](../../docs/guides/live_demo.md).

**Story demo (T14)** in an ordinary browser: the carrier surveys a bridge, a garage and a park on its own, and the
maps form beside a gold reference. It records the mission once (about five minutes, one process per pod), then replays it:

```bash
uv run cosmic-live story     # then open http://localhost:8080
```

Full guide: [docs/guides/story_demo.md](../../docs/guides/story_demo.md). The player (`src/cosmic_live/web/`) uses
Three.js r188 (MIT), vendored in `web/vendor/three/` with its licence.
