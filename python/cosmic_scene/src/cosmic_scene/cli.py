"""Command-line interface ``cosmic-scene``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from cosmic_scene import assets, scenes
from cosmic_scene.validate import Kind, has_errors, validate_stage

EXIT_OK = 0
EXIT_INVALID = 1


def _check(paths: Sequence[Path], kind: Kind) -> int:
    status = EXIT_OK
    for path in paths:
        issues = validate_stage(path, kind)
        failed = has_errors(issues)
        status = EXIT_INVALID if failed else status
        verdict = f"INVALID ({len(issues)} issue(s))" if failed else ("ok" if not issues else "ok with warnings")
        print(f"{path}: {verdict}")
        for issue in issues:
            print(f"  {issue}")
    return status


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the exit code (0 ok, 1 errors found, 2 usage error)."""
    parser = argparse.ArgumentParser(prog="cosmic-scene", description="Munro scene tools.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="validate USD stages")
    check.add_argument("stages", nargs="+", type=Path)
    check.add_argument("--asset", action="store_true", help="the stages are assets: no environment file needed")
    build_assets = commands.add_parser("build-assets", help="generate the pod and detector head files")
    build_assets.add_argument("out_dir", type=Path)
    build_scenes = commands.add_parser("build-scenes", help="generate the test scenes")
    build_scenes.add_argument("out_dir", type=Path)
    args = parser.parse_args(argv)
    if args.command == "check":
        return _check(args.stages, Kind.ASSET if args.asset else Kind.SCENE)
    if args.command == "build-assets":
        pod = assets.write_all(args.out_dir)
        print(f"wrote pod and detector head to {args.out_dir} (pod mass {pod.mass_kg:.2f} kg)")
        return EXIT_OK
    scenes.write_all(args.out_dir)
    print(f"wrote {len(scenes.SCENES)} scenes to {args.out_dir}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
