# cosmic_core

Discrete core of Munro, pure Python without ROS dependencies, interface version 0.3.0 ([docs/spec.md](../../docs/spec.md)).
Every function that the Lean model in [formal/](../../formal) specifies reproduces its test vectors in [tests/vectors/](../../tests/vectors) exactly.

| Module | Content | Spec | Lean model |
| --- | --- | --- | --- |
| `cosmic_core.channels` | `channel_id = 26·plane + 13·layer + bar`, `encode`/`decode`, bar and layer centres | §4 | `ChannelMap.lean` |
| `cosmic_core.capsule_ids` | capsule id pattern `^(c[0-9]{2})?$`, capsule index, frame/topic prefix | §3 | `Seed.lean` (`capsuleIndex`) |
| `cosmic_core.frames` | pod frame tree, prefixed frame names (`c01/imu_link`), translations along a frame chain | §3 | – |
| `cosmic_core.units` | integer nanoseconds, SI conversions (deg/rad, °C/K, g/m³ → kg/m³) | §3 | – |
| `cosmic_core.rng` | stream key `(rng_seed, component, capsule)`, SplitMix64 stream seed, NumPy `Generator` factory, component registry | §3, ADR-0006 | `Seed.lean` |
| `cosmic_core.config` | JSON Schema and range rules of `cosmic_environment.yaml`, loader returning frozen dataclasses | §7 | `Config.lean` |

## Usage

```python
from pathlib import Path

from cosmic_core import channels, frames, rng
from cosmic_core.config import load_config

config = load_config(Path("cosmic_environment.yaml"))  # raises ConfigError listing every problem
for capsule_id in config.capsule_ids:
    generator = rng.make_generator(config.simulation.rng_seed, "muon_source", capsule_id)
    frame_id = frames.prefixed(frames.MUON_DETECTOR_LINK, capsule_id)  # "c01/muon_detector_link"

channels.decode(40)  # BarAddress(plane=1, layer=1, bar=1)
```

Command line:

```bash
cosmic-config check scenes/*/cosmic_environment.yaml   # exit status 0 valid, 1 invalid, 2 usage error
cosmic-config schema                                   # print the JSON Schema
```

## Environment file

Checking happens in two layers:

1. **Structure and types:** the JSON Schema `schemas/cosmic_environment.schema.json` (draft 2020-12) checks required keys, unknown keys and value types.
2. **Range rules:** the table of spec §7, ported from `formal/MunroFormal/Config.lean` with the same rule ids, order and IEEE 754 semantics (NaN fails every range).

The YAML is read with the YAML 1.2 core schema and duplicate keys are an error (QUESTIONS.md Q12). A missing `capsules` list means one pod with the empty id, the 0.1.0 behaviour. Examples of valid and invalid files are in `tests/data/config/`; each invalid file names the issues it must produce in an `# expect:` header.

## Random streams

All randomness comes from `rng.make_generator(rng_seed, component, capsule_id)`. Components are registered in `rng.COMPONENTS`. That registry is append-only, because changing an index changes every recorded stream, and a test pins it. A new emulator component takes the next free index.

## Development

From `python/`:

```bash
uv sync --locked
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest --cov --cov-branch            # HYPOTHESIS_PROFILE=ci for 200 examples per property
```

Mutation testing (nightly in CI, gate 80 %), from `python/cosmic_core/`:

```bash
uv run --no-sync mutmut run
uv run --no-sync mutmut export-cicd-stats
python3 ../../tools/mutation_score.py mutants/mutmut-cicd-stats.json
```

The surviving mutants are equivalent mutants, such as changing `encoding="utf-8"` to `"UTF-8"`; run `mutmut results` to list them.
