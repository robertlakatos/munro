#!/usr/bin/env python3
"""Check mutmut results against the mutation-score gate (CLAUDE.md section 7).

Reads one or more ``mutmut-cicd-stats.json`` files (written by ``mutmut export-cicd-stats``), prints
the score of each and of all together, and exits with status 1 if any score is below the threshold.

Score = (killed + timeout) / (total - skipped). A timeout counts as detected: the mutant made the
tests hang. Surviving, untested ("no_tests") and suspicious mutants count as not detected.

Usage: python3 tools/mutation_score.py [--threshold PERCENT] STATS.json [STATS.json ...]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DEFAULT_THRESHOLD_PERCENT = 80.0
PERCENT = 100.0
EXIT_OK = 0
EXIT_BELOW_THRESHOLD = 1
COUNTED_KEYS = ("killed", "survived", "total", "no_tests", "skipped", "suspicious", "timeout")


def load_stats(path: Path) -> dict[str, int]:
    """Return the counters of one stats file.

    Raises:
        ValueError: if a counter is missing or not a non-negative integer.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    stats: dict[str, int] = {}
    for key in COUNTED_KEYS:
        value = raw.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            msg = f"{path}: counter {key!r} must be a non-negative integer, got {value!r}"
            raise ValueError(msg)
        stats[key] = value
    return stats


def score_percent(stats: dict[str, int]) -> float | None:
    """Return the mutation score in percent, or ``None`` if no mutant was tested."""
    tested = stats["total"] - stats["skipped"]
    if tested <= 0:
        return None
    return PERCENT * (stats["killed"] + stats["timeout"]) / tested


def describe(name: str, stats: dict[str, int]) -> str:
    """Return a one-line summary of one stats file."""
    score = score_percent(stats)
    score_text = "n/a" if score is None else f"{score:.1f} %"
    return (
        f"{name}: {score_text} (killed {stats['killed']}, timeout {stats['timeout']}, "
        f"survived {stats['survived']}, no tests {stats['no_tests']}, suspicious {stats['suspicious']}, "
        f"skipped {stats['skipped']}, total {stats['total']})"
    )


def main(argv: list[str] | None = None) -> int:
    """Print the scores and return the exit status."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD_PERCENT, help="minimum score in percent")
    parser.add_argument("stats", nargs="+", type=Path, help="mutmut-cicd-stats.json files")
    args = parser.parse_args(argv)

    status = EXIT_OK
    totals = dict.fromkeys(COUNTED_KEYS, 0)
    for path in args.stats:
        stats = load_stats(path)
        for key in COUNTED_KEYS:
            totals[key] += stats[key]
        print(describe(str(path), stats))
        score = score_percent(stats)
        if score is None or score < args.threshold:
            status = EXIT_BELOW_THRESHOLD
    print(describe("all", totals))
    verdict = "passed" if status == EXIT_OK else "FAILED"
    print(f"mutation score gate ({args.threshold:.1f} %): {verdict}")
    return status


if __name__ == "__main__":
    sys.exit(main())
