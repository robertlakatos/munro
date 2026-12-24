"""The plan file: YAML written by ``cosmic-plan`` and read by ``cosmic_pose_scripts`` (T08 deliverable 5).

Layout (``plan_format_version`` 0.1.0)::

    plan_format_version: "0.1.0"
    scene: scenes/slab_void/scene.usda
    parameters: {...}                         # inputs of the planner, for the record
    floor_z_m: 0.0
    depot_m: [x, y]
    capsules: [c01, c02]                      # capsule index i -> id c<i+1>
    positions: [{id: 0, x_m: .., y_m: ..}, ...]
    rounds: 3
    strategy: improved                        # or round_robin
    assignments: [[round, capsule, position], ...]   # the Lean plan, validated on read
    carrier: {speed_m_s: .., pick_time_s: .., place_time_s: ..}
    routes:                                   # per round; actions are timed from the start of the round
      - {round: 0, distance_m: .., duration_s: .., actions: [{kind: pick, capsule: 0, x_m: .., y_m: .., time_s: ..}]}
    recovery: {...}                           # all pods back to the depot
    estimate: {carrier_distance_m: .., campaign_duration_s: .., window_s: .., fits_window: true}
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

from cosmic_planner import PLAN_FORMAT_VERSION
from cosmic_planner.route import Action, CarrierModel, Route
from cosmic_planner.schedule import Campaign
from cosmic_planner.validate import Assignment, check_plan, plan_problems

MAX_CAPSULES: Final = 99


class PlanFileError(ValueError):
    """A plan file is malformed or its plan fails the validator."""


def capsule_id(index: int) -> str:
    """Capsule index ``i`` → id ``c<i+1>`` (spec section 3: ``c01`` … ``c99``).

    Raises:
        PlanFileError: if the index is outside 0 … 98.
    """
    if not 0 <= index < MAX_CAPSULES:
        raise PlanFileError(f"capsule index {index} outside 0..{MAX_CAPSULES - 1}")
    return f"c{index + 1:02d}"


@dataclass(frozen=True)
class PlanFile:
    """The content of a plan file needed to animate it."""

    capsules: tuple[str, ...]
    positions_m: tuple[tuple[float, float], ...]
    floor_z_m: float
    depot_m: tuple[float, float]
    assignments: tuple[Assignment, ...]
    carrier: CarrierModel
    routes: tuple[Route, ...]
    recovery: Route


def _route_document(route: Route, label: int | str) -> dict[str, Any]:
    return {
        "round": label,
        "distance_m": round(route.distance_m, 6),
        "duration_s": round(route.duration_s, 6),
        "actions": [
            {
                "kind": action.kind,
                "capsule": action.capsule,
                "x_m": round(action.at_m[0], 6),
                "y_m": round(action.at_m[1], 6),
                "time_s": round(action.time_s, 6),
            }
            for action in route.actions
        ],
    }


def plan_document(
    campaign: Campaign,
    *,
    scene: str,
    floor_z_m: float,
    carrier: CarrierModel,
    parameters: Mapping[str, Any],
    window_s: float,
    measure_s: float,
    fits_window: bool,
) -> dict[str, Any]:
    """The YAML document of a campaign."""
    duration = sum(route.duration_s for route in campaign.routes) + campaign.rounds * measure_s
    return {
        "plan_format_version": PLAN_FORMAT_VERSION,
        "scene": scene,
        "parameters": dict(parameters),
        "floor_z_m": floor_z_m,
        "depot_m": [round(campaign.depot_m[0], 6), round(campaign.depot_m[1], 6)],
        "capsules": [capsule_id(index) for index in range(campaign.capsules)],
        "positions": [
            {"id": index, "x_m": round(float(x), 6), "y_m": round(float(y), 6)}
            for index, (x, y) in enumerate(campaign.positions_m)
        ],
        "rounds": campaign.rounds,
        "strategy": campaign.strategy,
        "assignments": [[a.round, a.capsule, a.position] for a in campaign.assignments],
        "carrier": {
            "speed_m_s": carrier.speed_m_s,
            "pick_time_s": carrier.pick_time_s,
            "place_time_s": carrier.place_time_s,
            "needs_measurement": True,
        },
        "routes": [_route_document(route, index) for index, route in enumerate(campaign.routes)],
        "recovery": _route_document(campaign.recovery, "recovery"),
        "estimate": {
            "carrier_distance_m": round(campaign.distance_m, 6),
            "campaign_duration_s": round(duration, 6),
            "window_s": window_s,
            "fits_window": fits_window,
        },
    }


def write_plan(path: Path, document: Mapping[str, Any]) -> None:
    """Write a plan document as YAML (key order kept)."""
    path.write_text(yaml.safe_dump(dict(document), sort_keys=False, allow_unicode=False), encoding="utf-8")


def _route(entry: Mapping[str, Any]) -> Route:
    actions = tuple(
        Action(str(a["kind"]), int(a["capsule"]), (float(a["x_m"]), float(a["y_m"])), float(a["time_s"]))
        for a in entry["actions"]
    )
    end = actions[-1].at_m if actions else (0.0, 0.0)
    return Route(actions, float(entry["distance_m"]), float(entry["duration_s"]), end)


def read_plan(path: Path) -> PlanFile:
    """Read a plan file and validate its plan with the Lean checker.

    Raises:
        PlanFileError: if the file is malformed, of another format version, or its plan is invalid.
    """
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise PlanFileError(f"{path}: {error}") from error
    if not isinstance(document, Mapping) or document.get("plan_format_version") != PLAN_FORMAT_VERSION:
        raise PlanFileError(f"{path}: not a plan file of format version {PLAN_FORMAT_VERSION}")
    try:
        capsules = tuple(str(c) for c in document["capsules"])
        positions = tuple((float(p["x_m"]), float(p["y_m"])) for p in document["positions"])
        assignments = tuple(Assignment(int(r), int(c), int(q)) for r, c, q in document["assignments"])
        carrier_entry = document["carrier"]
        carrier = CarrierModel(
            float(carrier_entry["speed_m_s"]), float(carrier_entry["pick_time_s"]), float(carrier_entry["place_time_s"])
        )
        routes = tuple(_route(entry) for entry in document["routes"])
        recovery = _route(document["recovery"])
        depot = (float(document["depot_m"][0]), float(document["depot_m"][1]))
        floor_z = float(document["floor_z_m"])
    except (KeyError, TypeError, ValueError) as error:
        raise PlanFileError(f"{path}: malformed plan ({error})") from error
    if [capsule_id(index) for index in range(len(capsules))] != list(capsules):
        raise PlanFileError(f"{path}: capsules must be c01, c02, ... in order")
    if not check_plan(len(positions), len(capsules), assignments):
        raise PlanFileError(f"{path}: invalid plan: {plan_problems(len(positions), len(capsules), assignments)}")
    return PlanFile(capsules, positions, floor_z, depot, assignments, carrier, routes, recovery)
