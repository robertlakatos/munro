"""Command-line interface: ``cosmic-config check <file>...``."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from cosmic_core.config import check_file, schema

EXIT_OK = 0
EXIT_INVALID = 1


def _check(paths: Sequence[Path]) -> int:
    status = EXIT_OK
    for path in paths:
        _, issues = check_file(path)
        if issues:
            status = EXIT_INVALID
            print(f"{path}: INVALID ({len(issues)} problem(s))")
            for issue in issues:
                print(f"  {issue}")
        else:
            print(f"{path}: ok")
    return status


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the exit code (0 valid, 1 invalid, 2 usage error)."""
    parser = argparse.ArgumentParser(prog="cosmic-config", description="Check cosmic_environment.yaml files.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="validate one or more environment files")
    check.add_argument("files", nargs="+", type=Path)
    commands.add_parser("schema", help="print the JSON Schema of the environment file")
    args = parser.parse_args(argv)
    if args.command == "check":
        return _check(args.files)
    json.dump(schema(), sys.stdout, indent=2)
    print()
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
