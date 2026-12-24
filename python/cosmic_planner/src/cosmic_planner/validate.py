"""Plan validator and count formulas: a line-by-line port of the Lean model (CLAUDE.md section 8, ADR-0002).

Lean sources: ``formal/MunroFormal/CapsuleCount.lean`` (``ceilDiv``, ``capsulesNeeded``, ``roundsNeeded``)
and ``formal/MunroFormal/Schedule.lean`` (``checkPlan`` and its three checks, ``roundRobinPlan``). There
``checkPlan_iff`` proves that ``checkPlan`` accepts exactly the valid plans:

1. every assignment uses a capsule ``< k``, a position ``< n`` and a round ``< ⌈n / k⌉``;
2. every position ``0 .. n-1`` is measured exactly once;
3. no (round, capsule) slot is used twice (no capsule at two places at once).

All quantities are natural numbers; division by zero gives 0 as in Lean. The Python reproduces every
vector of ``tests/vectors/capsules_needed.json``, ``plans.json`` and ``check_plan.json``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Assignment:
    """In round ``round``, capsule ``capsule`` measures at position ``position``."""

    round: int
    capsule: int
    position: int

    @property
    def slot(self) -> tuple[int, int]:
        """The (round, capsule) slot."""
        return (self.round, self.capsule)


Plan = Sequence[Assignment]


def _natural(value: int, name: str) -> None:
    if value < 0:
        raise ValueError(f"{name} must be a natural number, got {value}")


def ceil_div(a: int, b: int) -> int:
    """``ceilDiv a b = (a + b - 1) / b`` on natural numbers; 0 when ``b = 0``."""
    _natural(a, "a")
    _natural(b, "b")
    if b == 0:
        return 0
    return (a + b - 1) // b


def capsules_needed(n: int, t_pos_s: int, t_move_s: int, t_window_s: int) -> int:
    """``capsulesNeeded = ⌈n·(tPos + tMove) / tWindow⌉`` (integer seconds)."""
    for value, name in ((n, "n"), (t_pos_s, "t_pos_s"), (t_move_s, "t_move_s"), (t_window_s, "t_window_s")):
        _natural(value, name)
    return ceil_div(n * (t_pos_s + t_move_s), t_window_s)


def rounds_needed(n: int, k: int) -> int:
    """``roundsNeeded n k = ⌈n / k⌉``."""
    return ceil_div(n, k)


def check_bounds(n: int, k: int, plan: Plan) -> bool:
    """Check 1: capsule ``< k``, position ``< n`` and round ``< ⌈n/k⌉`` for every assignment."""
    rounds = rounds_needed(n, k)
    return all(0 <= a.capsule < k and 0 <= a.position < n and 0 <= a.round < rounds for a in plan)


def times_measured(plan: Plan, position: int) -> int:
    """Number of assignments that measure ``position``."""
    return sum(1 for a in plan if a.position == position)


def check_positions(n: int, plan: Plan) -> bool:
    """Check 2: every position ``0 .. n-1`` measured exactly once."""
    return all(times_measured(plan, q) == 1 for q in range(n))


def check_slots(plan: Plan) -> bool:
    """Check 3: no (round, capsule) slot used twice."""
    slots = [a.slot for a in plan]
    return len(set(slots)) == len(slots)


def check_plan(n: int, k: int, plan: Plan) -> bool:
    """The plan validator: ``checkBounds ∧ checkPositions ∧ checkSlots``."""
    return check_bounds(n, k, plan) and check_positions(n, plan) and check_slots(plan)


def plan_problems(n: int, k: int, plan: Plan) -> list[str]:
    """Readable reasons why a plan fails the validator; empty exactly when :func:`check_plan` holds."""
    problems = []
    rounds = rounds_needed(n, k)
    problems += [
        f"assignment {a} out of range (capsule < {k}, position < {n}, round < {rounds})"
        for a in plan
        if not (0 <= a.capsule < k and 0 <= a.position < n and 0 <= a.round < rounds)
    ]
    problems += [f"position {q} measured {count} times" for q in range(n) if (count := times_measured(plan, q)) != 1]
    seen: set[tuple[int, int]] = set()
    for a in plan:
        if a.slot in seen:
            problems.append(f"capsule {a.capsule} used twice in round {a.round}")
        seen.add(a.slot)
    return problems


def round_robin_plan(n: int, k: int) -> list[Assignment]:
    """``roundRobinPlan``: position ``i`` goes to round ``i / k`` and capsule ``i % k`` (needs ``k ≥ 1``)."""
    if k < 1:
        raise ValueError("round-robin needs at least one capsule")
    _natural(n, "n")
    return [Assignment(i // k, i % k, i) for i in range(n)]
