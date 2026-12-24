# cosmic_emulator

Detector emulator core of Munro: (scene, capsule poses, time step) → raw detector records exactly as defined in [docs/spec.md](../../docs/spec.md) section 5. This is the CPU reference implementation (T06); the Warp backend (T09) must reproduce it. The physics is that of [docs/physics_models.md](../../docs/physics_models.md); every module docstring names the section it implements.

| Module | Content |
| --- | --- |
| `cosmic_emulator.models.muon` | Sea-level flux (Guan 2015), charge ratio, zenith proposal and its inverse CDF, closed-form energy loss, log-log table interpolation, Highland formula (sections 2-3) |
| `cosmic_emulator.models.neutron` | Calibration function, correction factors, Schrön 2017 footprint W_r, R86, D86 (section 4) |
| `cosmic_emulator.models.quadrature` | Simpson rule and bisection shared by the models |
| `cosmic_emulator.pdg` | Download and SHA-256 check of the PDG 2024 muon tables, parser |
| `cosmic_emulator.tables` | Range tables, detector response placeholders, neutron kernel; HDF5 with provenance metadata |
| `cosmic_emulator.muon_source` | Exact joint rejection sampler of (θ, E) through a horizontal plane (section 2.4) |
| `cosmic_emulator.geometry` | Ray queries: closed meshes and open shells, per-material path segments |
| `cosmic_emulator.transport` | Opacity column, energy needed, energy at arrival, scattering width (section 3) |
| `cosmic_emulator.detector` | Tracker bar geometry, path length per bar, geometric acceptance, threshold column, hit model |
| `cosmic_emulator.backends` | `reference` (numpy) and `warp` (NVIDIA Warp kernels, CPU or CUDA) backends of the costly parts of a step (T09, `docs/guides/performance.md`) |
| `cosmic_emulator.neutron_field` | Footprint-weighted soil moisture and expected neutron rate |
| `cosmic_emulator.emulator` | `Emulator.step(stamp_ns, poses, object_poses=None)`: muons, neutrons, housekeeping for every capsule |
| `cosmic_emulator.records` | Plain dataclasses mirroring `cosmic_sensor_msgs` (no ROS types) and the topic names |
| `cosmic_emulator.poses` | Poses, trajectories, the pose CSV format |
| `cosmic_emulator.output` | Parquet recording of a run (one row per message) |
| `cosmic_emulator.loader` | Scene, environment file, tables and pod asset → `Emulator` |
| `cosmic_emulator.cli` | `cosmic-emulate` (`--backend reference|warp --device auto|cpu|cuda --rng host|device`) |

## Tables

The emulator needs the HDF5 tables of physics_models.md sections 3.2, 4.6 and 5. They are not committed (QUESTIONS.md Q02); build them once, byte for byte reproducible:

```bash
python3 tools/build_tables.py            # downloads the PDG muon files into ~/.cache/munro/pdg/2024, writes tables/
python3 tools/build_tables.py --offline  # only use the cache
```

Each table is looked up next to the environment file first, then under `--tables-root` (QUESTIONS.md Q30).

## Command line

```bash
cosmic-emulate --scene scenes/slab_void/scene.usda --poses tests/poses/two_pods_static.csv \
    --duration-s 60 --tables-root . --out run.parquet
```

`--poses` is a CSV file with the header `time_s,capsule_id,x_m,y_m,z_m,qx,qy,qz,qw`: the pose of each capsule's `capsule_footprint` in `map`, interpolated linearly (rotation by normalised lerp) and held after the last row. Other options: `--config` (environment file instead of the scene's), `--step-s` (default 0.1), `--pod-asset`, `--no-pod-geometry`, `--log-level`.

The output is a Parquet file with the columns `topic`, `stamp_ns`, `frame_id` and one nullable struct per message type. Two runs with the same inputs give byte-identical files; CI checks this.

## Tests

`pytest` in `python/` runs the physics vectors of T05, unit tests and the end-to-end sanity tests (open-sky rate against an independent acceptance integral, slab shadow, `slab_void` excess, wet against dry soil, pressure sign, determinism). The table-dependent tests need the PDG files: they are skipped unless the cache `MUNRO_PDG_CACHE` (default `~/.cache/munro/pdg/2024`) holds them, and CI sets `MUNRO_REQUIRE_TABLES=1` so that they fail instead.
