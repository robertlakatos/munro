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
