"""Scripted pod trajectories for ``cosmic_pose_scripts`` (T07), read from YAML.

A scenario gives the clock rate, the duration and, per capsule, waypoints of
``map → <p>capsule_footprint`` (spec section 3)::

    clock_period_s: 0.01      # /clock and dynamic /tf are published on this grid of simulation time
    duration_s: 30.0          # 0: run until stopped
    capsules:
      c01:
        static: true          # one waypoint, published once on /tf_static (pod deployed)
        waypoints:
          - {time_s: 0.0, position_m: [0.0, 0.0, 0.0], yaw_deg: 0.0}
      c02:                    # dynamic: published on /tf every clock period (pod carried)
        waypoints:
          - {time_s: 0.0, position_m: [-4.0, 0.0, 0.40], yaw_deg: 0.0}
          - {time_s: 8.0, position_m: [1.0, 0.0, 0.40]}

``yaw_deg`` is the rotation about +Z and defaults to 0. Between waypoints the pose is interpolated as in
:class:`cosmic_emulator.poses.Trajectory`; after the last one it is held.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

from cosmic_core.capsule_ids import is_valid_capsule_id
from cosmic_core.units import s_to_ns
from cosmic_emulator.poses import Pose, Trajectory

TOP_KEYS: Final = frozenset({"clock_period_s", "duration_s", "capsules"})
CAPSULE_KEYS: Final = frozenset({"static", "waypoints"})
WAYPOINT_KEYS: Final = frozenset({"time_s", "position_m", "yaw_deg"})
POSITION_SIZE: Final = 3


class ScenarioError(ValueError):
    """A scenario file is malformed."""


@dataclass(frozen=True)
class CapsuleScript:
    """The scripted pose of one capsule."""

    static: bool
    trajectory: Trajectory


@dataclass(frozen=True)
class Scenario:
    """A complete scenario."""

    clock_period_ns: int
    duration_ns: int | None
    capsules: Mapping[str, CapsuleScript]


def yaw_pose(position_m: tuple[float, float, float], yaw_deg: float) -> Pose:
    """Return the pose with a rotation about +Z."""
    half_rad = math.radians(yaw_deg) / 2.0
    return Pose(position_m, (0.0, 0.0, math.sin(half_rad), math.cos(half_rad)))


def _number(value: object, where: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise ScenarioError(f"{where}: expected a finite number, got {value!r}")
    return float(value)


def _mapping(value: object, where: str, allowed: frozenset[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ScenarioError(f"{where}: expected a mapping")
    unknown = sorted(str(key) for key in value if key not in allowed)
    if unknown:
        raise ScenarioError(f"{where}: unknown keys {unknown}; allowed {sorted(allowed)}")
    return value


def _waypoint(value: object, where: str) -> tuple[int, Pose]:
    entry = _mapping(value, where, WAYPOINT_KEYS)
    if "time_s" not in entry or "position_m" not in entry:
        raise ScenarioError(f"{where}: time_s and position_m are required")
    position = entry["position_m"]
    if not isinstance(position, list) or len(position) != POSITION_SIZE:
        raise ScenarioError(f"{where}: position_m must be a list of {POSITION_SIZE} numbers")
    x, y, z = (_number(component, f"{where}.position_m") for component in position)
    time_s = _number(entry["time_s"], f"{where}.time_s")
    if time_s < 0.0:
        raise ScenarioError(f"{where}: time_s must be >= 0")
    return s_to_ns(time_s), yaw_pose((x, y, z), _number(entry.get("yaw_deg", 0.0), f"{where}.yaw_deg"))


def _capsule(capsule_id: str, value: object) -> CapsuleScript:
    where = f"capsules.{capsule_id}"
    entry = _mapping(value, where, CAPSULE_KEYS)
    static = entry.get("static", False)
    if not isinstance(static, bool):
        raise ScenarioError(f"{where}.static: expected true or false")
    waypoints = entry.get("waypoints")
    if not isinstance(waypoints, list) or not waypoints:
        raise ScenarioError(f"{where}.waypoints: expected a non-empty list")
    if static and len(waypoints) != 1:
        raise ScenarioError(f"{where}: a static capsule has exactly one waypoint")
    rows = [_waypoint(item, f"{where}.waypoints[{index}]") for index, item in enumerate(waypoints)]
    times = [time for time, _ in rows]
    if any(later <= earlier for earlier, later in itertools.pairwise(times)):
        raise ScenarioError(f"{where}.waypoints: time_s must increase strictly")
    return CapsuleScript(static, Trajectory(tuple(times), tuple(pose for _, pose in rows)))


def scenario_from_document(document: object) -> Scenario:
    """Build a scenario from a parsed YAML document.

    Raises:
        ScenarioError: if the document is malformed.
    """
    top = _mapping(document, "scenario", TOP_KEYS)
    period_s = _number(top.get("clock_period_s"), "clock_period_s")
    duration_s = _number(top.get("duration_s", 0.0), "duration_s")
    if period_s <= 0.0 or duration_s < 0.0:
        raise ScenarioError("clock_period_s must be > 0 and duration_s >= 0")
    capsules = top.get("capsules")
    if not isinstance(capsules, Mapping) or not capsules:
        raise ScenarioError("capsules: expected a non-empty mapping")
    scripts = {}
    for capsule_id, value in capsules.items():
        if not isinstance(capsule_id, str) or not is_valid_capsule_id(capsule_id):
            raise ScenarioError(f"capsules: invalid capsule id {capsule_id!r}")
        scripts[capsule_id] = _capsule(capsule_id, value)
    return Scenario(s_to_ns(period_s), s_to_ns(duration_s) if duration_s > 0.0 else None, scripts)


def load_scenario(path: Path) -> Scenario:
    """Read a scenario file.

    Raises:
        ScenarioError: if the file is not valid YAML or not a valid scenario.
        OSError: if the file cannot be read.
    """
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ScenarioError(f"{path}: {error}") from error
    try:
        return scenario_from_document(document)
    except ScenarioError as error:
        raise ScenarioError(f"{path}: {error}") from error
