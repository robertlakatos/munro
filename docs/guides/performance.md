# Performance and the Warp backend (T09)

The emulator has two computation backends (`cosmic_emulator.backends`). Both compute the same physics (`docs/physics_models.md`).

| Backend | Where it runs | Results |
| --- | --- | --- |
| `reference` (default) | numpy on the CPU | The definition the other backend is tested against |
| `warp`, `rng=host` | NVIDIA Warp kernels on the CPU or a CUDA device, with the random numbers from the host streams | The reference's event stream; truth path lengths equal to about 1e-12 (fused multiply-adds) |
| `warp`, `rng=device` | as above, with muon sampling and hit generation also in kernels, using Warp's counter-based generator seeded from the host streams | The same distributions as the reference; reproducible on one device |

The kernels, all float64, are in `cosmic_emulator/backends/warp_kernels.py`. They have no ROS or Isaac Sim imports, so the Isaac Sim extension (T11) can share them:

| Kernel | What it does |
| --- | --- |
| `trace_rays` | Ray–triangle hits on a bounding-volume hierarchy over the reference's triangle chunks |
| `bar_chords` | Path lengths through the 78 bars |
| `sample_proposals` | Muon zenith angle, energy, azimuth and charge (rejection sampling of §2.4) |
| `fire_bars` | Photoelectrons, threshold and time jitter of §5.1 |

The rest of a step runs on the host for both backends:
- material columns and energy loss;
- multiple scattering;
- the neutron model, which is evaluated once per pose and reused while the pod stands still;
- building the messages.

## Selecting a backend

```bash
# without ROS
uv run cosmic-emulate --scene ../scenes/slab_void/scene.usda --poses ../tests/poses/two_pods_static.csv \
    --duration-s 60 --out run.parquet --backend warp --device cpu --rng host
# ROS 2
ros2 launch cosmic_bringup emulate_static_pods.launch.py backend:=warp warp_device:=auto warp_rng:=host
```

`--device auto` (ROS: `warp_device:=auto`) uses the first CUDA device if there is one, else the CPU.

The Warp backend needs the optional dependency `cosmic-emulator[warp]` (`warp-lang`). The workspace's dev group and `tools/setup_ros_venv.sh` install it. The first run compiles the kernels, which takes a few seconds; Warp then caches them in `~/.cache/warp`.

## Equivalence tests

`python/cosmic_emulator/tests/test_backends.py` runs in CI on the CPU:

- **Ray queries.** 2000 random rays in each of the seven test scenes, plus stacked plates with open shells and more hits per ray than the first buffer holds. The segments are identical, with parameters within 1e-12 m.
- **Bar crossings.** 3000 random lines, including lines parallel to two axes, give identical lengths.
- **`rng=host`.** On slab_void with two pods, one of them turned, every event, pulse and housekeeping message over 3 s is identical to the reference. Truth matches to a relative 1e-12.
- **`rng=device`.** All comparisons use fixed seeds and fixed thresholds:
  - sampling: two-sample Kolmogorov–Smirnov at α = 0.001 on cos θ, ln E and φ (60 000 muons each), and the charge fraction within 4σ;
  - hits: Kolmogorov–Smirnov on multiplicity and amplitude, the coincidence count within 4σ, and the width of the time jitter within 5 %;
  - whole emulator (open_sky, 3000 s of exposure): the event count within 4σ, and the hit multiplicity with a chi-square below its 0.999 quantile.

The reference backend stays the default in every other test.

## Benchmark

`tools/benchmark_backends.py` gives the wall-clock time per simulated second on slab_void at the environment file's time acceleration of 100. It steps every 0.1 s, after one warm-up second. Pods stand 1 m apart and are turned by 15° each. The parentheses give the largest real-time factor the backend keeps up with: at "x3.2" the emulator runs 3.2 times faster than the simulation clock. Equivalently, it could keep up with a time acceleration of 320.

```bash
cd python && uv run python ../tools/benchmark_backends.py --scene ../scenes/slab_void/scene.usda --pods 1 2 4 8 --duration-s 3
```

Measured on 2026-12-26 on an NVIDIA DGX Spark: Cortex-X925, 20 cores, aarch64; NVIDIA GB10 GPU; Python 3.12; Warp 1.20.1; muon model 0.5.0.

| Backend | 1 pod | 2 pods | 4 pods | 8 pods |
| --- | --- | --- | --- | --- |
| reference | 201 ms (x5.0) | 451 ms (x2.2) | 1093 ms (x0.9) | 3520 ms (x0.3) |
| warp cpu, host rng | 61 ms (x16.3) | 125 ms (x8.0) | 257 ms (x3.9) | 498 ms (x2.0) |
| warp cpu, device rng | 56 ms (x18.0) | 114 ms (x8.8) | 228 ms (x4.4) | 461 ms (x2.2) |
| warp cuda, host rng | 143 ms (x7.0) | 279 ms (x3.6) | 592 ms (x1.7) | 1140 ms (x0.9) |
| warp cuda, device rng | 137 ms (x7.3) | 267 ms (x3.7) | 563 ms (x1.8) | 1083 ms (x0.9) |

The results:
- **Warp on the CPU** is 3.3 to 7 times faster than the reference. It keeps up with time acceleration 100 for 8 pods with a margin of 2.
- **Since model 0.5.0 (T16)** every generated muon is traced through the scene and scattered before the 3-plane test (`docs/physics_models.md` §2.4), about 7 times as many rays as before, when only lines through the three planes were traced. Measured with model 0.4.0 (2026-12-24), Warp on the CPU with host random numbers needed 38, 77, 152 and 309 ms for 1, 2, 4 and 8 pods, and the reference 98, 197, 425 and 941 ms. The reference no longer keeps up with time acceleration 100 for four pods or more; use Warp there. No prefilter skips lines before transport, because any such cut would have to be proven not to bias the rate.
- **The pose cache** is part of both rows: the neutron model is evaluated once per pose.
- **CUDA** is slower than the CPU kernels at these sizes. Each 0.1 s step of a pod traces a few hundred rays, so the launch and copy overhead and the host-side transport dominate. The GPU pays off with larger batches: longer steps, higher acceleration, or the Isaac Sim extension (T11), which keeps the scene on the GPU.
- **What remains** for Warp on the CPU is the host-side transport (energy loss and scattering of every muon) and message building. Moving the range tables into kernels would be the next step.

The numbers depend on the machine. CI checks the equivalence, not the speed.
