"""``cosmic-emulate``: run the emulator without ROS and record the messages as Parquet (T06).

Example::

    cosmic-emulate --scene scenes/slab_void/scene.usda --poses poses.csv --duration-s 10 --out run.parquet

The run starts at simulation time 0 and steps every ``--step-s`` seconds up to ``--duration-s``; the
poses come from the CSV file (``cosmic_emulator.poses``).
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from cosmic_core.config import ConfigError
from cosmic_core.units import s_to_ns
from cosmic_emulator.backends import BACKENDS, DEVICES, RNG_MODES, make_backend
from cosmic_emulator.loader import build_emulator, load_inputs
from cosmic_emulator.output import RunWriter
from cosmic_emulator.pdg import PdgTableError
from cosmic_emulator.poses import PoseFileError, poses_at, read_pose_csv
from cosmic_emulator.tables import TableError

DEFAULT_STEP_S: Final = 0.1
EXIT_ERROR: Final = 1
EXIT_USAGE: Final = 2


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser."""
    parser = argparse.ArgumentParser(prog="cosmic-emulate", description="Run the Munro detector emulator without ROS.")
    parser.add_argument("--scene", type=Path, required=True, help="USD scene file")
    parser.add_argument("--poses", type=Path, required=True, help="pose CSV: time_s,capsule_id,x_m,y_m,z_m,qx,qy,qz,qw")
    parser.add_argument("--duration-s", type=float, required=True, help="simulated duration in seconds")
    parser.add_argument("--out", type=Path, required=True, help="output Parquet file")
    parser.add_argument("--config", type=Path, help="environment file (default: the one named by the scene)")
    parser.add_argument("--step-s", type=float, default=DEFAULT_STEP_S, help="simulation step in seconds")
    parser.add_argument("--tables-root", type=Path, default=Path(), help="base of relative table paths")
    parser.add_argument("--pod-asset", type=Path, help="pod USD asset (default: found above the scene)")
    parser.add_argument("--no-pod-geometry", action="store_true", help="do not trace the pods' own geometry")
    parser.add_argument("--backend", default="reference", choices=BACKENDS, help="computation backend (T09)")
    parser.add_argument("--device", default="auto", choices=DEVICES, help="Warp device (backend warp)")
    parser.add_argument(
        "--rng", default="host", choices=RNG_MODES, help="random numbers of the warp backend: host streams or device"
    )
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the emulator; return the exit code."""
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(levelname)s %(name)s: %(message)s")
    if not (args.duration_s >= 0.0 and args.step_s > 0.0):
        print("cosmic-emulate: --duration-s must be >= 0 and --step-s > 0", file=sys.stderr)
        return EXIT_USAGE
    try:
        inputs = load_inputs(
            args.scene,
            config_path=args.config,
            tables_root=args.tables_root,
            pod_asset=args.pod_asset,
            use_pod_geometry=not args.no_pod_geometry,
        )
        trajectories = read_pose_csv(args.poses)
        emulator = build_emulator(inputs, make_backend(args.backend, device=args.device, rng=args.rng))
        step_ns = s_to_ns(args.step_s)
        end_ns = s_to_ns(args.duration_s)
        capsule_ids = inputs.config.capsule_ids
        with RunWriter(args.out) as writer:
            stamp_ns = 0
            while True:
                writer.write(emulator.step(stamp_ns, poses_at(trajectories, capsule_ids, stamp_ns)))
                if stamp_ns >= end_ns:
                    break
                stamp_ns = min(stamp_ns + step_ns, end_ns)
    except (ConfigError, TableError, PdgTableError, PoseFileError, ValueError, OSError, ImportError) as error:
        print(f"cosmic-emulate: {error}", file=sys.stderr)
        return EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main())
