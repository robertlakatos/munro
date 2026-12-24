"""Capsule count, round-robin baseline plan and an improved plan (T08 deliverable 2).

**Counts.** k = ``capsulesNeeded n tPos tMove tWindow`` and the number of rounds ``roundsNeeded n k``
(the Lean formulas, :mod:`cosmic_planner.validate`). k is capped at n, because a pod without a position
does no work. The user may also fix k, e.g. to the pods that exist; the plan then reports whether it
still fits the window.

**Plans.**
- **Baseline:** the proven round-robin plan, with the positions in the order the coverage step chose them.
- **Improved:**
  1. sort the positions along a serpentine sweep, so that each round's k positions are neighbours and
     consecutive rounds are close;
  2. inside a round, match each pod to a new position so that the summed move distance is minimal: an
     exact search over all matchings for k ≤ ``EXACT_MATCHING_MAX``, greedy above that;
  3. keep the improved plan only if its total carrier distance is not longer than the baseline's.

Every plan returned here has passed :func:`~cosmic_planner.validate.check_plan`.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_planner.route import CarrierModel, Point, Relocation, Route, distance_m, plan_route
from cosmic_planner.validate import (
    Assignment,
    capsules_needed,
    check_plan,
    plan_problems,
    round_robin_plan,
    rounds_needed,
)

FloatArray = npt.NDArray[np.float64]

EXACT_MATCHING_MAX: Final = 7
#: Spacing of pods waiting at the depot before their first round.
DEPOT_SLOT_M: Final = 0.6


class PlanError(ValueError):
    """No valid plan exists for the inputs."""


@dataclass(frozen=True)
class Campaign:
    """A validated plan with its routes."""

    positions_m: FloatArray
    capsules: int
    rounds: int
    assignments: tuple[Assignment, ...]
    routes: tuple[Route, ...]
    recovery: Route
    strategy: str
    depot_m: Point

    @property
    def distance_m(self) -> float:
        """Total carrier distance, recovery included."""
        return sum(route.distance_m for route in self.routes) + self.recovery.distance_m


def choose_capsules(n: int, *, t_pos_s: int, t_move_s: int, t_window_s: int, fixed: int | None = None) -> int:
    """K from the Lean formula capped at n, or the fixed number of pods.

    Raises:
        PlanError: if no positive k results.
    """
    k = fixed if fixed is not None else min(capsules_needed(n, t_pos_s, t_move_s, t_window_s), n)
    if k < 1:
        raise PlanError(f"no capsule count: n = {n}, window {t_window_s} s; positions and a window are needed")
    return k


def depot_slots(depot_m: Point, k: int) -> list[Point]:
    """Where the pods wait at the depot: a row along +Y."""
    return [(depot_m[0], depot_m[1] + DEPOT_SLOT_M * index) for index in range(k)]


def serpentine_order(positions_m: FloatArray, row_m: float) -> list[int]:
    """Indices sorted in rows of height ``row_m`` along Y, alternating direction along X."""
    rows = np.floor((positions_m[:, 1] - positions_m[:, 1].min()) / row_m).astype(np.int64)
    keys = [
        (int(row), float(x) if row % 2 == 0 else -float(x), index)
        for index, (row, x) in enumerate(zip(rows, positions_m[:, 0], strict=True))
    ]
    return [index for _, _, index in sorted(keys)]


def _match(previous: Sequence[Point], targets: Sequence[Point]) -> list[int]:
    """For each target, the pod (index into ``previous``) that goes there; minimal summed distance."""
    pods = range(len(previous))
    if len(previous) <= EXACT_MATCHING_MAX:
        best = min(
            itertools.permutations(pods, len(targets)),
            key=lambda chosen: (sum(distance_m(previous[p], t) for p, t in zip(chosen, targets, strict=True)), chosen),
        )
        return list(best)
    free = list(pods)
    result = []
    for target in targets:
        pod = min(free, key=lambda p: (distance_m(previous[p], target), p))
        free.remove(pod)
        result.append(pod)
    return result


def _routes(
    positions_m: FloatArray, k: int, assignments: Sequence[Assignment], depot_m: Point, carrier: CarrierModel
) -> tuple[tuple[Route, ...], Route]:
    location = depot_slots(depot_m, k)
    carrier_at = depot_m
    routes = []
    for round_index in range(max((a.round for a in assignments), default=-1) + 1):
        jobs = []
        for a in sorted((a for a in assignments if a.round == round_index), key=lambda a: a.capsule):
            target = (float(positions_m[a.position, 0]), float(positions_m[a.position, 1]))
            jobs.append(Relocation(a.capsule, location[a.capsule], target))
            location[a.capsule] = target
        route = plan_route(carrier_at, jobs, carrier)
        routes.append(route)
        carrier_at = route.end_m
    home = depot_slots(depot_m, k)
    recovery_jobs = [Relocation(c, location[c], home[c]) for c in range(k) if location[c] != home[c]]
    return tuple(routes), plan_route(carrier_at, recovery_jobs, carrier)


def improved_plan(positions_m: FloatArray, k: int, depot_m: Point, row_m: float) -> list[Assignment]:
    """Sweep order, k neighbours per round, minimal-distance matching of pods to positions."""
    order = serpentine_order(positions_m, row_m)
    location = depot_slots(depot_m, k)
    assignments = []
    for round_index in range(rounds_needed(len(order), k)):
        chunk = order[round_index * k : (round_index + 1) * k]
        targets = [(float(positions_m[i, 0]), float(positions_m[i, 1])) for i in chunk]
        for position, pod, target in zip(chunk, _match(location, targets), targets, strict=True):
            assignments.append(Assignment(round_index, pod, position))
            location[pod] = target
    return assignments


def plan_campaign(
    positions_m: FloatArray,
    k: int,
    *,
    depot_m: Point,
    carrier: CarrierModel,
    row_m: float,
    improve: bool = True,
) -> Campaign:
    """The baseline plan, or the improved one if it is not longer; both validated.

    Raises:
        PlanError: if a plan fails the validator (a bug) or k < 1.
    """
    n = len(positions_m)
    if k < 1:
        raise PlanError("at least one capsule is needed")
    candidates = [("round_robin", round_robin_plan(n, k))]
    if improve and n:
        candidates.append(("improved", improved_plan(positions_m, k, depot_m, row_m)))
    best: Campaign | None = None
    for strategy, assignments in candidates:
        if not check_plan(n, k, assignments):
            raise PlanError(f"{strategy} plan fails the validator: {plan_problems(n, k, assignments)}")
        routes, recovery = _routes(positions_m, k, assignments, depot_m, carrier)
        campaign = Campaign(
            positions_m, k, rounds_needed(n, k), tuple(assignments), routes, recovery, strategy, depot_m
        )
        if best is None or campaign.distance_m < best.distance_m - 1e-9:
            best = campaign
    assert best is not None  # noqa: S101 - the baseline is always a candidate
    return best


def window_fits(campaign: Campaign, *, t_pos_s: float, t_window_s: float) -> bool:
    """Whether measuring and moving fit the window: Σ over rounds of (route time + measurement time)."""
    total = sum(route.duration_s for route in campaign.routes) + campaign.rounds * t_pos_s
    return total <= t_window_s and math.isfinite(total)
