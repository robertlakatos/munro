#!/usr/bin/env python3
"""Benchmark the emulator backends (T09): wall-clock time per simulated second.

Example (from ``python/``)::

    uv run python ../tools/benchmark_backends.py --scene ../scenes/slab_void/scene.usda --pods 1 2 4 8

For each backend and pod count the emulator steps every 0.1 s of simulation time for ``--duration-s``
after one warm-up second (kernel compilation, scene upload). Pods stand 1 m apart in a row, each
turned by a different yaw, at the environment file's time acceleration. The result is a Markdown table
for ``docs/guides/performance.md``: the wall time per simulated second and the largest real-time
factor the backend keeps up with (1 / wall time per simulated second).
"""

from __future__ import annotations

import argparse
import dataclasses
import math
import platform
import sys
import time
from pathlib import Path
from typing import Final

from cosmic_core.config import Capsule
from cosmic_emulator.backends import make_backend
from cosmic_emulator.loader import Inputs, build_emulator, load_inputs
from cosmic_emulator.poses import Pose

STEP_NS: Final = 100_000_000
NS_PER_S: Final = 1_000_000_000
WARM_UP_S: Final = 1.0
POD_SPACING_M: Final = 1.0
#: Backend configurations: (label, backend, device, rng).
CONFIGURATIONS: Final = (
    ("reference", "reference", "cpu", "host"),
    ("warp cpu, host rng", "warp", "cpu", "host"),
    ("warp cpu, device rng", "warp", "cpu", "device"),
    ("warp cuda, host rng", "warp", "cuda", "host"),
    ("warp cuda, device rng", "warp", "cuda", "device"),
)


def with_pods(inputs: Inputs, pods: int) -> Inputs:
    """The inputs with pods c01..cNN."""
    capsules = tuple(Capsule(f"c{index + 1:02d}") for index in range(pods))
    return dataclasses.replace(inputs, config=dataclasses.replace(inputs.config, capsules=capsules))


def poses(pods: int) -> dict[str, Pose]:
    """Pods in a row along x, 1 m apart, each turned 15 degrees more than the previous one."""
    result = {}
    for index in range(pods):
        half_yaw = 0.5 * math.radians(15.0 * index)
        result[f"c{index + 1:02d}"] = Pose(
            (POD_SPACING_M * index, 0.0, 0.0), (0.0, 0.0, math.sin(half_yaw), math.cos(half_yaw))
        )
    return result


def wall_s_per_sim_s(  # noqa: D103 - see the module docstring
    inputs: Inputs, backend_args: tuple[str, str, str], pods: int, duration_s: float
) -> float:
    name, device, rng = backend_args
    emulator = build_emulator(with_pods(inputs, pods), make_backend(name, device=device, rng=rng))
    placement = poses(pods)
    stamp = 0
    while stamp <= round(WARM_UP_S * NS_PER_S):
        emulator.step(stamp, placement)
        stamp += STEP_NS
    start = time.perf_counter()
    steps = round(duration_s * NS_PER_S / STEP_NS)
    for _ in range(steps):
        emulator.step(stamp, placement)
        stamp += STEP_NS
    return (time.perf_counter() - start) / duration_s


def main() -> int:
    """Print the benchmark table."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scene", type=Path, required=True)
    parser.add_argument("--tables-root", type=Path, default=Path(".."))
    parser.add_argument("--pods", type=int, nargs="+", default=[1, 2, 4, 8])
    parser.add_argument("--duration-s", type=float, default=5.0)
    parser.add_argument("--no-cuda", action="store_true", help="skip the CUDA configurations")
    args = parser.parse_args()
    import warp  # noqa: PLC0415 - only to report the version and devices

    warp.config.quiet = True
    warp.init()
    cuda = warp.is_cuda_available() and not args.no_cuda
    inputs = load_inputs(args.scene, tables_root=args.tables_root)
    acceleration = inputs.config.simulation.time_acceleration
    print(f"Scene `{args.scene.name}` in `{args.scene.parent.name}`, time acceleration {acceleration:g}, ")
    print(f"{platform.machine()}, Python {platform.python_version()}, Warp {warp.__version__}, ")
    print(f"devices {[str(d) for d in warp.get_devices()]}.\n")
    header = "| Backend | " + " | ".join(f"{pods} pod{'s' if pods > 1 else ''}" for pods in args.pods) + " |"
    print(header)
    print("|" + " --- |" * (len(args.pods) + 1))
    for label, name, device, rng in CONFIGURATIONS:
        if device == "cuda" and not cuda:
            continue
        cells = []
        for pods in args.pods:
            seconds = wall_s_per_sim_s(inputs, (name, device, rng), pods, args.duration_s)
            cells.append(f"{seconds * 1000:.0f} ms (x{1.0 / seconds:.1f})")
        print(f"| {label} | " + " | ".join(cells) + " |", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
