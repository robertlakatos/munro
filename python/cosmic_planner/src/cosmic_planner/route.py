"""Carrier routes: pick and place actions per round, ordered by nearest neighbour and 2-opt (T08 deliverable 3).

**Carrier model (QUESTIONS.md Q39).** The carrier starts at its depot and carries one pod at a time. It
drives straight lines between stops and does not plan around obstacles: path planning belongs to the
robot's navigation stack. A relocation moves one pod from where it stands (the depot before its first
round) to its next position: drive to the pod, pick it up, drive to the position, place it. The order
of the relocations in a round is chosen to shorten the round:
1. nearest neighbour: start from the carrier's position and repeatedly take the relocation whose pick
   point is closest;
2. 2-opt: reverse any segment of that order while doing so shortens the round (Croes 1958). Reversing
   the order of relocations keeps each relocation's own direction, pick before place.

**Time estimate.** Driving time is distance / speed, plus a fixed time per pick and per place. All three
values are placeholders, flagged ``needs_measurement``, until the robot team provides them.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

# QUESTION(Q39): one pod at a time, straight lines; placeholders ``needs_measurement`` (robot team).
CARRIER_SPEED_M_S: Final = 0.5
PICK_TIME_S: Final = 60.0
PLACE_TIME_S: Final = 60.0

Point = tuple[float, float]


@dataclass(frozen=True)
class Relocation:
    """Move one pod from ``start_m`` to ``end_m``."""

    capsule: int
    start_m: Point
    end_m: Point


@dataclass(frozen=True)
class Action:
    """One step of a route: the carrier drives to ``at_m`` and picks or places a pod there."""

    kind: str
    capsule: int
    at_m: Point
    time_s: float


@dataclass(frozen=True)
class Route:
    """The carrier's work in one round."""

    actions: tuple[Action, ...]
    distance_m: float
    duration_s: float
    end_m: Point


@dataclass(frozen=True)
class CarrierModel:
    """Speed and handling times of the carrier."""

    speed_m_s: float = CARRIER_SPEED_M_S
    pick_time_s: float = PICK_TIME_S
    place_time_s: float = PLACE_TIME_S

    def __post_init__(self) -> None:
        """Check the parameters.

        Raises:
            ValueError: if the speed is not positive or a handling time is negative.
        """
        if not self.speed_m_s > 0.0 or self.pick_time_s < 0.0 or self.place_time_s < 0.0:
            raise ValueError("carrier speed must be > 0 and handling times >= 0")


def distance_m(a: Point, b: Point) -> float:
    """Straight-line distance."""
    return math.hypot(b[0] - a[0], b[1] - a[1])


def order_length_m(start_m: Point, jobs: Sequence[Relocation]) -> float:
    """Driving distance of doing ``jobs`` in this order from ``start_m``."""
    total = 0.0
    here = start_m
    for job in jobs:
        total += distance_m(here, job.start_m) + distance_m(job.start_m, job.end_m)
        here = job.end_m
    return total


def nearest_neighbour(start_m: Point, jobs: Sequence[Relocation]) -> list[Relocation]:
    """Repeatedly take the job whose pick point is closest; ties keep the input order."""
    remaining = list(jobs)
    order = []
    here = start_m
    while remaining:
        best = min(range(len(remaining)), key=lambda i: distance_m(here, remaining[i].start_m))
        job = remaining.pop(best)
        order.append(job)
        here = job.end_m
    return order


def two_opt(start_m: Point, jobs: Sequence[Relocation]) -> list[Relocation]:
    """Reverse segments while that shortens the order (first improvement, deterministic sweep)."""
    order = list(jobs)
    best = order_length_m(start_m, order)
    improved = True
    while improved:
        improved = False
        for i in range(len(order) - 1):
            for j in range(i + 1, len(order)):
                candidate = order[:i] + order[i : j + 1][::-1] + order[j + 1 :]
                length = order_length_m(start_m, candidate)
                if length < best - 1e-9 * max(1.0, best):
                    order, best, improved = candidate, length, True
    return order


def plan_route(start_m: Point, jobs: Sequence[Relocation], carrier: CarrierModel) -> Route:
    """Order the relocations of one round and time the actions from the start of the round."""
    order = two_opt(start_m, nearest_neighbour(start_m, jobs))
    actions = []
    clock_s = 0.0
    here = start_m
    for job in order:
        clock_s += distance_m(here, job.start_m) / carrier.speed_m_s + carrier.pick_time_s
        actions.append(Action("pick", job.capsule, job.start_m, clock_s))
        clock_s += distance_m(job.start_m, job.end_m) / carrier.speed_m_s + carrier.place_time_s
        actions.append(Action("place", job.capsule, job.end_m, clock_s))
        here = job.end_m
    return Route(tuple(actions), order_length_m(start_m, order), clock_s, here)
