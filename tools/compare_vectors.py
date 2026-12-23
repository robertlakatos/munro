#!/usr/bin/env python3
"""Compare regenerated test vectors with the committed ones (CI job ``lean``).

Usage: ``compare_vectors.py COMMITTED_DIR REGENERATED_DIR``

* Discrete vectors (every file not named ``physics_*.json``) must be byte-identical: they hold
  integers, strings and exactly representable doubles.
* Physics vectors (T05) come from IEEE 754 arithmetic and the C maths library, whose last bit may
  differ between CPU architectures (fused multiply-add, libm variants). They must have the same
  structure, identical non-numeric values, and numbers that agree within one hundredth of the
  tolerance each group states, so a vector is "stale" long before it could change a test
  verdict.

Exit code 0 if everything matches, 1 otherwise; differences are printed.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

#: The stale check is this factor tighter than the tolerance stated in the vector group.
STALE_FACTOR = 0.01

#: Number of command-line arguments including the program name.
NUM_ARGS = 3


def _compare(  # noqa: PLR0917 - a recursive helper; the tolerance pair travels together
    path: str, old: Any, new: Any, rel: float, abs_: float, problems: list[str]
) -> None:
    if isinstance(old, bool) or isinstance(new, bool):
        if old != new:
            problems.append(f"{path}: {old!r} != {new!r}")
    elif isinstance(old, (int, float)) and isinstance(new, (int, float)):
        if not math.isclose(old, new, rel_tol=rel, abs_tol=abs_):
            problems.append(f"{path}: {old!r} != {new!r}")
    elif isinstance(old, dict) and isinstance(new, dict):
        if list(old) != list(new):
            problems.append(f"{path}: keys {list(old)} != {list(new)}")
            return
        for key in old:
            _compare(f"{path}.{key}", old[key], new[key], rel, abs_, problems)
    elif isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            problems.append(f"{path}: length {len(old)} != {len(new)}")
            return
        for i, (a, b) in enumerate(zip(old, new, strict=True)):
            _compare(f"{path}[{i}]", a, b, rel, abs_, problems)
    elif old != new:
        problems.append(f"{path}: {old!r} != {new!r}")


def compare_physics(name: str, old: Any, new: Any) -> list[str]:
    """Structural and numerical comparison of one physics vector file."""
    problems: list[str] = []
    old_groups = old.get("groups", [])
    new_groups = new.get("groups", [])
    rest_old = {k: v for k, v in old.items() if k != "groups"}
    rest_new = {k: v for k, v in new.items() if k != "groups"}
    # Header values and tables outside the groups: direct-formula precision.
    _compare(name, rest_old, rest_new, 1e-12 * STALE_FACTOR, 0.0, problems)
    if len(old_groups) != len(new_groups):
        return [*problems, f"{name}: {len(old_groups)} groups != {len(new_groups)}"]
    for g_old, g_new in zip(old_groups, new_groups, strict=True):
        tol = g_old["tolerance"]
        rel = tol["relative"] * STALE_FACTOR
        abs_ = tol["absolute"] * STALE_FACTOR
        _compare(f"{name}:{g_old['name']}", g_old, g_new, rel, abs_, problems)
    return problems


def main(argv: list[str]) -> int:
    """Compare the two directories given on the command line; return the exit code."""
    if len(argv) != NUM_ARGS:
        print(__doc__)
        return 2
    committed, regenerated = Path(argv[1]), Path(argv[2])
    names_old = {p.name for p in committed.glob("*.json")}
    names_new = {p.name for p in regenerated.glob("*.json")}
    problems = [f"{missing}: present in only one directory" for missing in sorted(names_old ^ names_new)]
    for name in sorted(names_old & names_new):
        old_bytes = (committed / name).read_bytes()
        new_bytes = (regenerated / name).read_bytes()
        if old_bytes == new_bytes:
            continue
        if not name.startswith("physics_"):
            problems.append(f"{name}: differs (discrete vectors must be byte-identical)")
            continue
        problems.extend(compare_physics(name, json.loads(old_bytes), json.loads(new_bytes)))
    for line in problems:
        print(line)
    print(f"compare_vectors: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
