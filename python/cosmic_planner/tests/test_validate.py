"""The plan validator and the count formulas reproduce the Lean vectors exactly (CLAUDE.md section 8)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_planner.validate import (
    Assignment,
    capsules_needed,
    ceil_div,
    check_bounds,
    check_plan,
    check_positions,
    check_slots,
    plan_problems,
    round_robin_plan,
    rounds_needed,
    times_measured,
)

#: Search upwards: mutmut runs these tests from a copy in ``cosmic_planner/mutants/``.
VECTORS = next(d for d in Path(__file__).resolve().parents if (d / "docs" / "spec.md").is_file()) / "tests" / "vectors"


def load(name: str) -> Any:
    return json.loads((VECTORS / name).read_text(encoding="utf-8"))


def as_plan(rows: list[list[int]]) -> list[Assignment]:
    return [Assignment(r, c, q) for r, c, q in rows]


def test_capsules_needed_vectors() -> None:
    cases = load("capsules_needed.json")["capsules_needed"]
    assert cases
    for case in cases:
        assert (
            capsules_needed(case["n"], case["t_pos_s"], case["t_move_s"], case["t_window_s"]) == case["capsules_needed"]
        ), case


def test_rounds_needed_vectors() -> None:
    document = load("capsules_needed.json")
    cases = document["rounds_needed"]
    assert cases
    for case in cases:
        assert rounds_needed(case["n"], case["k"]) == case["rounds_needed"], case


def test_round_robin_vectors() -> None:
    cases = load("plans.json")["round_robin"]
    assert cases
    for case in cases:
        assert rounds_needed(case["n"], case["k"]) == case["rounds_needed"]
        assert round_robin_plan(case["n"], case["k"]) == as_plan(case["plan"]), case


def test_check_plan_vectors() -> None:
    cases = load("check_plan.json")["cases"]
    assert any(case["valid"] for case in cases)
    assert any(not case["valid"] for case in cases)
    for case in cases:
        n, k, plan = case["n"], case["k"], as_plan(case["plan"])
        assert check_bounds(n, k, plan) == case["checks"]["bounds"], case["name"]
        assert check_positions(n, plan) == case["checks"]["positions"], case["name"]
        assert check_slots(plan) == case["checks"]["slots"], case["name"]
        assert check_plan(n, k, plan) == case["valid"], case["name"]
        assert (plan_problems(n, k, plan) == []) == case["valid"], case["name"]


def test_ceil_div_edges() -> None:
    assert ceil_div(0, 0) == 0
    assert ceil_div(5, 0) == 0
    assert ceil_div(0, 3) == 0
    assert ceil_div(6, 3) == 2
    assert ceil_div(7, 3) == 3
    assert ceil_div(1, 1) == 1
    with pytest.raises(ValueError, match="natural"):
        ceil_div(-1, 2)
    with pytest.raises(ValueError, match="natural"):
        ceil_div(1, -2)
    with pytest.raises(ValueError, match="t_window_s"):
        capsules_needed(1, 1, 1, -1)
    with pytest.raises(ValueError, match="at least one"):
        round_robin_plan(3, 0)
    with pytest.raises(ValueError, match="natural"):
        round_robin_plan(-1, 2)


def test_negative_entries_are_out_of_bounds() -> None:
    """Lean has no negative numbers; a plan read from a file might."""
    assert not check_bounds(2, 2, [Assignment(-1, 0, 0)])
    assert not check_bounds(2, 2, [Assignment(0, -1, 0)])
    assert not check_bounds(2, 2, [Assignment(0, 0, -1)])
    assert check_bounds(2, 2, [Assignment(0, 1, 1)])
    assert not check_bounds(2, 2, [Assignment(1, 0, 0)])
    assert not check_bounds(2, 2, [Assignment(0, 2, 0)])
    assert not check_bounds(2, 2, [Assignment(0, 0, 2)])
    assert plan_problems(2, 2, [Assignment(0, 0, -1), Assignment(0, 1, 1)]) == [
        "assignment Assignment(round=0, capsule=0, position=-1) out of range (capsule < 2, position < 2, round < 1)",
        "position 0 measured 0 times",
    ]


def test_problem_messages() -> None:
    plan = [Assignment(0, 0, 0), Assignment(0, 0, 1), Assignment(1, 1, 1)]
    assert plan_problems(2, 2, plan) == [
        "assignment Assignment(round=1, capsule=1, position=1) out of range (capsule < 2, position < 2, round < 1)",
        "position 1 measured 2 times",
        "capsule 0 used twice in round 0",
    ]
    assert times_measured(plan, 1) == 2
    assert times_measured(plan, 5) == 0
    assert Assignment(3, 1, 0).slot == (3, 1)


assignment = st.builds(Assignment, st.integers(0, 6), st.integers(0, 6), st.integers(0, 8))


@given(st.integers(0, 8), st.integers(1, 6), st.lists(assignment, max_size=12))
def test_validator_matches_its_specification(n: int, k: int, plan: list[Assignment]) -> None:
    """``checkPlan_iff``: the three checks hold exactly when the plan is valid, by direct definition."""
    rounds = -(-n // k)
    in_bounds = all(a.capsule < k and a.position < n and a.round < rounds for a in plan)
    exactly_once = all(sum(a.position == q for a in plan) == 1 for q in range(n))
    no_double = len({a.slot for a in plan}) == len(plan)
    assert check_plan(n, k, plan) == (in_bounds and exactly_once and no_double)
    assert (plan_problems(n, k, plan) == []) == check_plan(n, k, plan)


@given(st.integers(0, 40), st.integers(1, 9))
def test_round_robin_is_valid(n: int, k: int) -> None:
    """``roundRobinPlan_valid`` and ``roundRobinPlan_uses_round``."""
    plan = round_robin_plan(n, k)
    assert check_plan(n, k, plan)
    assert {a.round for a in plan} == set(range(rounds_needed(n, k)))


@pytest.mark.parametrize(
    ("call", "name"),
    [
        (lambda: ceil_div(-1, 2), "a"),
        (lambda: ceil_div(1, -2), "b"),
        (lambda: capsules_needed(-1, 1, 1, 1), "n"),
        (lambda: capsules_needed(1, -1, 1, 1), "t_pos_s"),
        (lambda: capsules_needed(1, 1, -1, 1), "t_move_s"),
        (lambda: capsules_needed(1, 1, 1, -1), "t_window_s"),
        (lambda: round_robin_plan(-1, 1), "n"),
        (lambda: round_robin_plan(1, 0), "capsule"),
    ],
)
def test_errors_name_the_argument(call: Any, name: str) -> None:
    with pytest.raises(ValueError, match=rf"^(round-robin needs at least one )?{name}\b"):
        call()


def test_plan_problems_lists_every_kind() -> None:
    """A plan with a bound, a position and a slot problem reports all three."""
    plan = [Assignment(0, 0, 0), Assignment(0, 0, 0), Assignment(0, 5, 1)]
    problems = plan_problems(3, 1, plan)
    assert any("out of range" in p for p in problems)
    assert "position 0 measured 2 times" in problems
    assert "position 2 measured 0 times" in problems
    assert "capsule 0 used twice in round 0" in problems
