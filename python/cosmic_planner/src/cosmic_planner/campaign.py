"""A plan as a pose scenario: the campaign animated for ``cosmic_pose_scripts`` (T08 deliverable 5).

The scenario is the YAML document of :mod:`cosmic_emulator.scenario`, built here without importing the
emulator. Every pod is dynamic. Its waypoints are:
- before the campaign: its depot slot, on the ground;
- for each relocation in the routes:
  - lifted to the carrier deck when the pick ends;
  - carried in a straight line to the target;
  - lowered when the place ends;
- after each round: standing still for ``measure_s`` of simulation time while the pods measure.

The carrier's times are multiplied by ``time_scale``, so that a campaign of hours plays in minutes; the
measurement time is given directly in simulation seconds.
"""

from __future__ import annotations

from typing import Any, Final

from cosmic_planner.plan_io import PlanFile
from cosmic_planner.route import Route
from cosmic_planner.schedule import depot_slots

#: Placeholder deck height of the carrier, as in the scenarios of cosmic_pose_scripts (spec appendix).
DECK_HEIGHT_M: Final = 0.40
DEFAULT_CLOCK_PERIOD_S: Final = 0.01
DECIMALS: Final = 6


def _waypoint(time_s: float, x: float, y: float, z: float) -> dict[str, Any]:
    return {
        "time_s": round(time_s, DECIMALS),
        "position_m": [round(x, DECIMALS), round(y, DECIMALS), round(z, DECIMALS)],
    }


def scenario_document(
    plan: PlanFile,
    *,
    measure_s: float,
    time_scale: float,
    deck_height_m: float = DECK_HEIGHT_M,
    clock_period_s: float = DEFAULT_CLOCK_PERIOD_S,
) -> dict[str, Any]:
    """The pose scenario of a plan.

    Raises:
        ValueError: if ``measure_s`` is negative or ``time_scale`` not positive.
    """
    if measure_s < 0.0 or not time_scale > 0.0:
        raise ValueError("measure_s must be >= 0 and time_scale > 0")
    z0 = plan.floor_z_m
    tracks: dict[int, list[dict[str, Any]]] = {
        index: [_waypoint(0.0, x, y, z0)] for index, (x, y) in enumerate(depot_slots(plan.depot_m, len(plan.capsules)))
    }

    def add(index: int, time_s: float, x: float, y: float, z: float) -> None:
        if time_s > tracks[index][-1]["time_s"]:
            tracks[index].append(_waypoint(time_s, x, y, z))

    def play(route: Route, start_s: float) -> float:
        carrier = plan.carrier
        for action in route.actions:
            end_s = start_s + action.time_s * time_scale
            x, y = action.at_m
            if action.kind == "pick":
                add(action.capsule, end_s - carrier.pick_time_s * time_scale, x, y, z0)
                add(action.capsule, end_s, x, y, z0 + deck_height_m)
            else:
                add(action.capsule, end_s - carrier.place_time_s * time_scale, x, y, z0 + deck_height_m)
                add(action.capsule, end_s, x, y, z0)
        return start_s + route.duration_s * time_scale

    clock_s = 0.0
    for route in plan.routes:
        clock_s = play(route, clock_s) + measure_s
    clock_s = play(plan.recovery, clock_s)
    return {
        "clock_period_s": clock_period_s,
        "duration_s": round(clock_s + measure_s, DECIMALS) or clock_period_s,
        "capsules": {plan.capsules[index]: {"waypoints": track} for index, track in tracks.items()},
    }
