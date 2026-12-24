#!/usr/bin/env python3
"""Build the emulator tables of the environment file (T06; spec section 7).

Downloads the PDG muon tables into a cache (once), checks their SHA-256 checksums against
docs/physics_models.md section 3.2, and writes ``muon_emin_v0.h5``, ``muon_response_v0.h5`` and
``neutron_kernel_v0.h5`` into the output directory (default ``tables/`` at the repository root).

Run from ``python/``: ``uv run python ../tools/build_tables.py [--out DIR] [--pdg-cache DIR] [--offline]``.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from cosmic_emulator import pdg, tables

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE = Path(os.environ.get("MUNRO_PDG_CACHE", Path.home() / ".cache" / "munro" / "pdg" / pdg.PDG_EDITION))


def main(argv: list[str] | None = None) -> int:
    """Build the tables; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "tables", help="output directory")
    parser.add_argument("--pdg-cache", type=Path, default=DEFAULT_CACHE, help="cache of the PDG muon tables")
    parser.add_argument("--offline", action="store_true", help="do not download; use the cache only")
    parser.add_argument("--no-kernel", action="store_true", help="skip the neutron kernel table (slow)")
    args = parser.parse_args(argv)
    try:
        written = tables.build_all(args.out, args.pdg_cache, fetch=not args.offline, kernel=not args.no_kernel)
    except (pdg.PdgTableError, tables.TableError, OSError) as error:
        print(f"build_tables: {error}", file=sys.stderr)
        return 1
    for path in written:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
