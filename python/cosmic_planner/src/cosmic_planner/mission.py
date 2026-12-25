"""A whole site mission for one carrier: muon imaging rounds interleaved with a neutron survey of the park (T14).

The imaging plan (:mod:`cosmic_planner.schedule`) says which pod goes where in which round. While the
placed pods measure, the carrier is free. The mission planner uses that time: it takes one extra pod,
the neutron pod, on its deck and measures the soil moisture of the park stop by stop, and comes back in
time to relocate the imaging pods for the next round. Times are real seconds.

**Order of work.**
1. **Survey:** drive once around the structures (the site survey a real robot makes with its LiDAR; in
   the demo the site model is known in advance, so this is the route only).
2. **Imaging rounds**, for each round of the plan:
   - if the neutron pod is on the deck, park it at its depot slot (the carrier carries one pod at a time);
   - do the round's pick and place actions;
   - while the round measures (``measure_s``), do park stops as long as the carrier can still be back at
     the depot by the end of the round, then wait there.
3. **Recovery:** bring the imaging pods back to the depot (the plan's recovery route).
4. **Rest of the park:** finish the park stops that are left, then return to the depot.

**One pod (T15, :func:`plan_deck_mission`).** With a single pod there is nothing to relocate: the pod
stays on the deck the whole time and the carrier drives it from position to position, measuring muons and
neutrons at once. After the survey loop it visits the imaging positions (nearest first, straight-line
distance), stopping so that the pod on the deck stands right above each position
(:func:`deck_stand`), then the park stops, then returns to the depot. A position where the carrier body
does not fit is left out (:func:`deck_stands`).

**Handling a pod.** The carrier stops ``PLACE_REACH_M`` before the pod's spot, facing it, and picks or
places it with the arm. A pod on the deck stands ``POD_ON_DECK_X_M`` from the carrier's axis with its
foot at the deck height (``munro_carrier_v0``). Pods keep yaw 0 (the cradle turns with the pod; in v0
the pod orientation is not modelled).

**Driving.** Paths come from :class:`~cosmic_planner.navigation.Navigator` (a demo stand-in for the
robot's navigation stack). The carrier turns on the spot at every waypoint, then drives straight.
Speed, turn rate, and pick and place times are placeholders (``needs_measurement``, QUESTIONS.md Q39).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Final

from cosmic_planner.navigation import Navigator, path_length_m
from cosmic_planner.plan_io import PlanFile
from cosmic_planner.route import CarrierModel, Point
from cosmic_planner.schedule import depot_slots

# QUESTION(Q55): carrier geometry from the concept model munro_carrier_v0; motion values are placeholders.
#: Radius of the carrier body with its bumper ring (munro_carrier_v0).
CARRIER_RADIUS_M: Final = 0.462
#: Height of the deck top above the ground (munro_carrier_v0: deck 0.470 m + 0.004 m plate).
DECK_TOP_M: Final = 0.474
#: Pod resting position on the deck, along the carrier's +X axis (munro_carrier_v0 cradle).
POD_ON_DECK_X_M: Final = -0.12
#: Distance from the carrier's axis to the spot where the arm sets a pod down (concept value).
PLACE_REACH_M: Final = 0.95
#: Turn rate of the carrier turning on the spot (placeholder, needs_measurement).
TURN_RATE_RAD_S: Final = 0.8
#: Extra clearance around obstacles beyond the carrier radius.
NAVIGATION_CLEARANCE_M: Final = 0.15
#: Safety margin when deciding whether a park stop still fits before the end of a round.
RETURN_MARGIN_S: Final = 300.0
DECIMALS: Final = 6
APPROACH_DIRECTIONS: Final = 16
#: Lengths and angles below these are treated as zero.
TINY_M: Final = 1e-6
TINY_RAD: Final = 1e-9


@dataclass(frozen=True)
class CarrierKey:
    """Carrier pose at a time (linear interpolation in between, yaw along the shorter arc)."""

    time_s: float
    x_m: float
    y_m: float
    yaw_rad: float


@dataclass(frozen=True)
class PodKey:
    """Pod foot position at a time (linear interpolation in between)."""

    time_s: float
    x_m: float
    y_m: float
    z_m: float


@dataclass(frozen=True)
class Activity:
    """What the carrier does in an interval, for narration and the timeline."""

    start_s: float
    end_s: float
    kind: str
    label: str
    capsule: str | None = None


@dataclass(frozen=True)
class ParkStop:
    """One neutron measurement stop of the park survey."""

    start_s: float
    end_s: float
    x_m: float
    y_m: float


@dataclass(frozen=True)
class Mission:
    """The planned mission: carrier and pod motion, activities, imaging rounds and park stops."""

    carrier: tuple[CarrierKey, ...]
    pods: dict[str, tuple[PodKey, ...]]
    activities: tuple[Activity, ...]
    rounds: tuple[tuple[float, float], ...]
    park_stops: tuple[ParkStop, ...]
    imaging_capsules: tuple[str, ...]
    neutron_capsule: str
    duration_s: float

    def scenario_document(self, time_acceleration: float, *, clock_period_s: float = 0.01) -> dict[str, Any]:
        """Pose scenario for the emulator (:mod:`cosmic_emulator.scenario`): simulated s = real s / acceleration.

        Raises:
            ValueError: if the acceleration is not positive.
        """
        if not time_acceleration > 0.0:
            raise ValueError("time_acceleration must be > 0")
        capsules: dict[str, Any] = {}
        for capsule, keys in self.pods.items():
            waypoints: list[dict[str, Any]] = []
            for key in keys:
                time_s = round(key.time_s / time_acceleration, DECIMALS)
                if waypoints and time_s <= waypoints[-1]["time_s"]:
                    continue
                position = [round(key.x_m, DECIMALS), round(key.y_m, DECIMALS), round(key.z_m, DECIMALS)]
                waypoints.append({"time_s": time_s, "position_m": position})
            capsules[capsule] = {"waypoints": waypoints}
        duration = round(self.duration_s / time_acceleration, DECIMALS)
        return {"clock_period_s": clock_period_s, "duration_s": duration, "capsules": capsules}


@dataclass(frozen=True)
class MissionSettings:
    """Inputs of the mission planner besides the imaging plan."""

    measure_s: float
    park_stops_m: tuple[Point, ...]
    park_stop_s: float
    survey_loop_m: tuple[Point, ...] = ()
    neutron_capsule: str = "c99"
    speed_m_s: float | None = None
    turn_rate_rad_s: float = TURN_RATE_RAD_S


def _wrap(angle_rad: float) -> float:
    return (angle_rad + math.pi) % (2.0 * math.pi) - math.pi


@dataclass
class _State:
    navigator: Navigator
    speed_m_s: float
    turn_rate_rad_s: float
    pick_s: float
    place_s: float
    time_s: float
    x_m: float
    y_m: float
    yaw_rad: float = 0.0
    deck: str | None = None
    pods: dict[str, Point] = field(default_factory=dict)
    carrier: list[CarrierKey] = field(default_factory=list)
    pod_keys: dict[str, list[PodKey]] = field(default_factory=dict)
    activities: list[Activity] = field(default_factory=list)

    def key(self) -> None:
        if self.carrier and self.carrier[-1].time_s == self.time_s:
            self.carrier[-1] = CarrierKey(self.time_s, self.x_m, self.y_m, self.yaw_rad)
        else:
            self.carrier.append(CarrierKey(self.time_s, self.x_m, self.y_m, self.yaw_rad))
        if self.deck is not None:
            x, y = self.deck_point()
            self.pod_key(self.deck, x, y, DECK_TOP_M)

    def pod_key(self, capsule: str, x_m: float, y_m: float, z_m: float) -> None:
        keys = self.pod_keys.setdefault(capsule, [])
        if keys and keys[-1].time_s == self.time_s:
            keys[-1] = PodKey(self.time_s, x_m, y_m, z_m)
        else:
            keys.append(PodKey(self.time_s, x_m, y_m, z_m))

    def deck_point(self) -> Point:
        return (
            self.x_m + POD_ON_DECK_X_M * math.cos(self.yaw_rad),
            self.y_m + POD_ON_DECK_X_M * math.sin(self.yaw_rad),
        )

    def activity(self, start_s: float, kind: str, label: str, capsule: str | None = None) -> None:
        if self.time_s > start_s:
            self.activities.append(Activity(start_s, self.time_s, kind, label, capsule))

    def turn_to(self, yaw_rad: float) -> None:
        change = abs(_wrap(yaw_rad - self.yaw_rad))
        if change < TINY_RAD:
            return
        self.key()
        self.time_s += change / self.turn_rate_rad_s
        self.yaw_rad = _wrap(yaw_rad)
        self.key()

    def drive_to(self, goal_m: Point, kind: str, label: str) -> None:
        start = self.time_s
        path = self.navigator.path((self.x_m, self.y_m), goal_m)
        for a, b in itertools.pairwise(path):
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            if length < TINY_M:
                continue
            self.turn_to(math.atan2(b[1] - a[1], b[0] - a[0]))
            self.key()
            self.time_s += length / self.speed_m_s
            self.x_m, self.y_m = b
            self.key()
        self.activity(start, kind, label)

    def travel_s(self, a_m: Point, b_m: Point) -> float:
        return path_length_m(self.navigator.path(a_m, b_m)) / self.speed_m_s

    def stand_point(self, spot_m: Point) -> Point:
        """Where to stop to handle a pod at ``spot_m``: approach along the current bearing if free."""
        bearing = math.atan2(spot_m[1] - self.y_m, spot_m[0] - self.x_m)
        for k in range(APPROACH_DIRECTIONS):
            step = (k + 1) // 2 * (1 if k % 2 else -1)
            angle = bearing + step * 2.0 * math.pi / APPROACH_DIRECTIONS
            point = (spot_m[0] - PLACE_REACH_M * math.cos(angle), spot_m[1] - PLACE_REACH_M * math.sin(angle))
            if self.navigator.is_free(point):
                return point
        raise ValueError(f"no free place to stand next to ({spot_m[0]:.2f}, {spot_m[1]:.2f}) m")

    def handle(self, kind: str, capsule: str, spot_m: Point, label: str) -> None:
        stand = self.stand_point(spot_m)
        if math.hypot(stand[0] - self.x_m, stand[1] - self.y_m) > TINY_M:
            self.drive_to(stand, "drive", f"drive to {capsule}" if kind == "pick" else f"carry {capsule}")
        self.turn_to(math.atan2(spot_m[1] - self.y_m, spot_m[0] - self.x_m))
        start = self.time_s
        self.key()
        if kind == "pick":
            self.pod_key(capsule, spot_m[0], spot_m[1], 0.0)
            self.time_s += self.pick_s
            self.deck = capsule
            self.key()
            self.pods.pop(capsule, None)
        else:
            if self.deck != capsule:
                raise ValueError(f"cannot place {capsule}: the deck holds {self.deck}")
            self.key()
            self.time_s += self.place_s
            self.deck = None
            self.pod_key(capsule, spot_m[0], spot_m[1], 0.0)
            self.pods[capsule] = spot_m
            self.key()
        self.activity(start, kind, label, capsule)

    def wait_until(self, time_s: float, label: str) -> None:
        if time_s <= self.time_s:
            return
        start = self.time_s
        self.key()
        self.time_s = time_s
        self.key()
        self.activity(start, "wait", label)


@dataclass
class _ParkSurvey:
    """The park stops left and the ones done; fills the carrier's free time with them."""

    state: _State
    settings: MissionSettings
    home_m: Point
    stops: list[Point]
    done: list[ParkStop] = field(default_factory=list)

    def fits(self, needed_s: float, deadline_s: float) -> bool:
        return self.state.time_s + needed_s + RETURN_MARGIN_S <= deadline_s

    def take_pod(self, deadline_s: float) -> bool:
        """Pick the neutron pod up if one stop still fits before the deadline."""
        state, neutron = self.state, self.settings.neutron_capsule
        if state.deck == neutron:
            return True
        first = self.stops[0]
        needed = (
            state.travel_s((state.x_m, state.y_m), self.home_m)
            + state.pick_s
            + 2.0 * state.travel_s(self.home_m, first)
            + self.settings.park_stop_s
            + state.place_s
        )
        if not self.fits(needed, deadline_s):
            return False
        state.handle("pick", neutron, self.home_m, "take the neutron pod")
        return True

    def measure_next(self, deadline_s: float) -> bool:
        """Drive to the next stop and measure there if the way back still fits."""
        state, stop = self.state, self.stops[0]
        needed = (
            state.travel_s((state.x_m, state.y_m), stop)
            + self.settings.park_stop_s
            + state.travel_s(stop, self.home_m)
            + state.place_s
        )
        if not self.fits(needed, deadline_s):
            return False
        state.drive_to(stop, "drive", "drive to the next park stop")
        start = state.time_s
        state.wait_until(start + self.settings.park_stop_s, "measure soil moisture")
        state.activities[-1] = Activity(
            start, state.time_s, "park_stop", "measure soil moisture", self.settings.neutron_capsule
        )
        self.done.append(ParkStop(start, state.time_s, stop[0], stop[1]))
        self.stops.pop(0)
        return True

    def until(self, deadline_s: float) -> None:
        """Measure park stops until ``deadline_s`` (``inf``: all that are left), then park the pod."""
        if self.stops and self.take_pod(deadline_s):
            while self.stops and self.measure_next(deadline_s):
                pass
            if math.isfinite(deadline_s) or not self.stops:
                self.park_pod()
        if math.isfinite(deadline_s):
            self.state.wait_until(deadline_s, "wait at the depot")

    def park_pod(self) -> None:
        if self.state.deck == self.settings.neutron_capsule:
            self.state.handle("place", self.settings.neutron_capsule, self.home_m, "park the neutron pod")


def _start(plan: PlanFile, settings: MissionSettings, navigator: Navigator) -> _ParkSurvey:
    """The carrier at the depot with every pod in its depot slot (the neutron pod in the last one)."""
    carrier = plan.carrier
    slots = depot_slots(plan.depot_m, len(plan.capsules) + 1)
    state = _State(
        navigator,
        settings.speed_m_s or carrier.speed_m_s,
        settings.turn_rate_rad_s,
        carrier.pick_time_s,
        carrier.place_time_s,
        0.0,
        *plan.depot_m,
    )
    home = {capsule: slots[index] for index, capsule in enumerate(plan.capsules)}
    home[settings.neutron_capsule] = slots[len(plan.capsules)]
    for capsule, (x, y) in home.items():
        state.pods[capsule] = (x, y)
        state.pod_key(capsule, x, y, 0.0)
    state.key()
    return _ParkSurvey(state, settings, home[settings.neutron_capsule], list(settings.park_stops_m))


def plan_mission(plan: PlanFile, settings: MissionSettings, navigator: Navigator) -> Mission:
    """Interleave the imaging plan with the park survey (module docstring).

    Raises:
        ValueError: if a time is negative or a pod cannot be handled.
        NavigationError: if a stop or a pod spot cannot be reached.
    """
    if settings.measure_s < 0.0 or settings.park_stop_s < 0.0:
        raise ValueError("measurement times must be >= 0")
    park = _start(plan, settings, navigator)
    state = park.state
    rounds: list[tuple[float, float]] = []
    for corner in settings.survey_loop_m:
        state.drive_to(corner, "survey", "survey the site")
    for index, route in enumerate(plan.routes):
        park.park_pod()
        for action in route.actions:
            capsule = plan.capsules[action.capsule]
            verb = "pick up" if action.kind == "pick" else "place"
            state.handle(action.kind, capsule, action.at_m, f"round {index + 1}: {verb} {capsule}")
        start = state.time_s
        rounds.append((start, start + settings.measure_s))
        park.until(start + settings.measure_s)
    park.park_pod()
    for action in plan.recovery.actions:
        capsule = plan.capsules[action.capsule]
        verb = "pick up" if action.kind == "pick" else "return"
        state.handle(action.kind, capsule, action.at_m, f"recovery: {verb} {capsule}")
    park.until(math.inf)
    if (state.x_m, state.y_m) != plan.depot_m:
        state.drive_to(plan.depot_m, "drive", "return to the depot")
    state.key()
    return Mission(
        tuple(state.carrier),
        {capsule: tuple(keys) for capsule, keys in sorted(state.pod_keys.items())},
        tuple(state.activities),
        tuple(rounds),
        tuple(park.done),
        tuple(plan.capsules),
        settings.neutron_capsule,
        state.time_s,
    )


def deck_stand(navigator: Navigator, spot_m: Point, bearing_rad: float) -> tuple[Point, float] | None:
    """Carrier centre and heading that put the pod on the deck right above ``spot_m``, or None.

    Headings are tried from ``bearing_rad`` outwards in ``APPROACH_DIRECTIONS`` steps; the first one whose
    centre is free wins.
    """
    for k in range(APPROACH_DIRECTIONS):
        step = (k + 1) // 2 * (1 if k % 2 else -1)
        yaw = _wrap(bearing_rad + step * 2.0 * math.pi / APPROACH_DIRECTIONS)
        centre = (spot_m[0] - POD_ON_DECK_X_M * math.cos(yaw), spot_m[1] - POD_ON_DECK_X_M * math.sin(yaw))
        if navigator.is_free(centre):
            return centre, yaw
    return None


def deck_stands(positions_m: Sequence[Point], navigator: Navigator) -> tuple[tuple[Point, ...], tuple[Point, ...]]:
    """(positions the pod on the deck can reach, positions where the carrier does not fit)."""
    reached = tuple(p for p in positions_m if deck_stand(navigator, p, 0.0) is not None)
    return reached, tuple(p for p in positions_m if p not in reached)


def _nearest_first(points: Sequence[Point], start_m: Point) -> list[Point]:
    left = list(points)
    order: list[Point] = []
    here = start_m
    while left:
        index = min(range(len(left)), key=lambda i: (math.hypot(left[i][0] - here[0], left[i][1] - here[1]), i))
        here = left.pop(index)
        order.append(here)
    return order


# QUESTION(Q59): one pod stays on the deck; positions where the carrier does not fit are left out.
def plan_deck_mission(
    positions_m: Sequence[Point],
    depot_m: Point,
    carrier: CarrierModel,
    settings: MissionSettings,
    navigator: Navigator,
) -> Mission:
    """The one-pod mission: the pod rides on the deck to every position and park stop (module docstring).

    ``settings.neutron_capsule`` is the pod; ``settings.measure_s`` the exposure per imaging position.

    Raises:
        ValueError: if a time is negative or the carrier does not fit at a position.
        NavigationError: if a position or stop cannot be reached.
    """
    if settings.measure_s < 0.0 or settings.park_stop_s < 0.0:
        raise ValueError("measurement times must be >= 0")
    pod = settings.neutron_capsule
    state = _State(
        navigator,
        settings.speed_m_s or carrier.speed_m_s,
        settings.turn_rate_rad_s,
        carrier.pick_time_s,
        carrier.place_time_s,
        0.0,
        *depot_m,
    )
    state.deck = pod
    state.key()
    for corner in settings.survey_loop_m:
        state.drive_to(corner, "survey", "survey the site")
    rounds: list[tuple[float, float]] = []
    order = _nearest_first(positions_m, (state.x_m, state.y_m))
    for index, spot in enumerate(order):
        stand = deck_stand(navigator, spot, math.atan2(spot[1] - state.y_m, spot[0] - state.x_m))
        if stand is None:
            raise ValueError(f"the carrier does not fit at ({spot[0]:.2f}, {spot[1]:.2f}) m")
        centre, yaw = stand
        label = f"position {index + 1}: measure muons and neutrons"
        state.drive_to(centre, "drive", f"drive to position {index + 1}")
        state.turn_to(yaw)
        start = state.time_s
        state.wait_until(start + settings.measure_s, label)
        if state.time_s > start:
            state.activities[-1] = Activity(start, state.time_s, "measure", label, pod)
        rounds.append((start, state.time_s))
    stops: list[ParkStop] = []
    for stop in settings.park_stops_m:
        state.drive_to(stop, "drive", "drive to the next park stop")
        start = state.time_s
        state.wait_until(start + settings.park_stop_s, "measure soil moisture")
        if state.time_s > start:
            state.activities[-1] = Activity(start, state.time_s, "park_stop", "measure soil moisture", pod)
        stops.append(ParkStop(start, state.time_s, stop[0], stop[1]))
    if (state.x_m, state.y_m) != depot_m:
        state.drive_to(depot_m, "drive", "return to the depot")
    state.key()
    return Mission(
        tuple(state.carrier),
        {capsule: tuple(keys) for capsule, keys in sorted(state.pod_keys.items())},
        tuple(state.activities),
        tuple(rounds),
        tuple(stops),
        (pod,),
        pod,
        state.time_s,
    )


def serpentine_stops(low_m: Point, high_m: Point, spacing_m: float, start_m: Point) -> tuple[Point, ...]:
    """Grid stops over a rectangle in a serpentine order, starting at the corner nearest ``start_m``.

    Raises:
        ValueError: if the spacing is not positive.
    """
    if not spacing_m > 0.0:
        raise ValueError("spacing must be > 0")
    nx = max(1, math.floor((high_m[0] - low_m[0]) / spacing_m + 1e-9) + 1)
    ny = max(1, math.floor((high_m[1] - low_m[1]) / spacing_m + 1e-9) + 1)
    xs = [low_m[0] + i * spacing_m for i in range(nx)]
    ys = [low_m[1] + j * spacing_m for j in range(ny)]
    if abs(start_m[0] - xs[-1]) < abs(start_m[0] - xs[0]):
        xs.reverse()
    if abs(start_m[1] - ys[-1]) < abs(start_m[1] - ys[0]):
        ys.reverse()
    stops: list[Point] = []
    for row, y in enumerate(ys):
        line = xs if row % 2 == 0 else xs[::-1]
        stops.extend((x, y) for x in line)
    return tuple(stops)


def reachable(stops: Sequence[Point], navigator: Navigator) -> tuple[Point, ...]:
    """The stops where the carrier can stand."""
    return tuple(stop for stop in stops if navigator.is_free(stop))
