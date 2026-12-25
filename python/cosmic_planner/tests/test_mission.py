"""Navigation stand-in and the whole-site mission planner (T14)."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_planner import mission as missions
from cosmic_planner.coverage import Box, Site, plan_coverage
from cosmic_planner.navigation import NavigationError, Navigator, path_length_m
from cosmic_planner.plan_io import PlanFile, capsule_id
from cosmic_planner.route import CarrierModel
from cosmic_planner.schedule import plan_campaign

SLAB = Box((-2.0, -2.0, 2.6), (2.0, 2.0, 3.0))
COLUMNS = tuple(Box((x - 0.2, y - 0.2, 0.0), (x + 0.2, y + 0.2, 2.6)) for x in (-1.8, 1.8) for y in (-1.8, 1.8))
WALL = Box((-0.25, -5.0, 0.0), (0.25, 5.0, 2.0))
DEPOT = (-6.0, -6.0)
INFLATION_M = missions.CARRIER_RADIUS_M + missions.NAVIGATION_CLEARANCE_M
HOUR_S = 3600.0


def grid(*obstacles: Box, half_m: float = 12.0) -> Navigator:
    return Navigator.from_obstacles(obstacles, (-half_m, -half_m), (half_m, half_m), inflation_m=INFLATION_M)


def segments_free(navigator: Navigator, path: tuple[tuple[float, float], ...]) -> bool:
    return all(navigator.line_is_free(a, b) for a, b in itertools.pairwise(path))


# --- navigation ----------------------------------------------------------------------------------------
def test_cells_and_free_space() -> None:
    navigator = grid(WALL)
    assert navigator.centre(navigator.cell((1.1, -3.3))) == pytest.approx((1.125, -3.375))
    assert navigator.is_free((5.0, 0.0))
    assert not navigator.is_free((0.0, 0.0))
    assert not navigator.is_free((0.6, 0.0))  # inside the inflation
    assert not navigator.is_free((50.0, 0.0))  # off the grid
    assert navigator.line_is_free((-5.0, 6.0), (5.0, 6.0))
    assert not navigator.line_is_free((-5.0, 0.0), (5.0, 0.0))


def test_straight_line_when_free() -> None:
    navigator = grid(WALL)
    assert navigator.path((-5.0, 8.0), (5.0, 8.0)) == ((-5.0, 8.0), (5.0, 8.0))


def test_detour_around_a_wall() -> None:
    navigator = grid(WALL)
    start, goal = (-3.0, 0.0), (3.0, 0.0)
    path = navigator.path(start, goal)
    assert path[0] == start
    assert path[-1] == goal
    assert len(path) > 2
    assert segments_free(navigator, path)
    # it goes around an end of the wall, and smoothing keeps it close to the shortest detour
    shortest = 2.0 * math.hypot(3.0, 5.0 + INFLATION_M)
    assert shortest <= path_length_m(path) <= 1.1 * shortest


def test_path_errors() -> None:
    navigator = grid(WALL)
    with pytest.raises(NavigationError, match="start"):
        navigator.path((0.0, 0.0), (3.0, 0.0))
    with pytest.raises(NavigationError, match="goal"):
        navigator.path((3.0, 0.0), (99.0, 0.0))
    ring = (
        Box((4.0, 4.0, 0.0), (8.0, 4.4, 1.0)),
        Box((4.0, 7.6, 0.0), (8.0, 8.0, 1.0)),
        Box((4.0, 4.0, 0.0), (4.4, 8.0, 1.0)),
        Box((7.6, 4.0, 0.0), (8.0, 8.0, 1.0)),
    )
    with pytest.raises(NavigationError, match="no path"):
        grid(*ring).path((-5.0, -5.0), (6.0, 6.0))


@given(
    st.floats(-10.0, -1.0),
    st.floats(-10.0, 10.0),
    st.floats(1.0, 10.0),
    st.floats(-10.0, 10.0),
)
def test_paths_avoid_obstacles(x0: float, y0: float, x1: float, y1: float) -> None:
    navigator = grid(WALL)
    path = navigator.path((x0, y0), (x1, y1))
    assert segments_free(navigator, path)
    assert path_length_m(path) >= math.hypot(x1 - x0, y1 - y0) - 1e-9


def test_path_length() -> None:
    assert path_length_m([(0.0, 0.0), (3.0, 4.0), (3.0, 0.0)]) == pytest.approx(9.0)
    assert path_length_m([(1.0, 1.0)]) == 0.0


# --- park stops ----------------------------------------------------------------------------------------
def test_serpentine_stops_start_at_the_nearest_corner() -> None:
    stops = missions.serpentine_stops((0.0, 0.0), (20.0, 10.0), 10.0, (25.0, -5.0))
    assert stops == ((20.0, 0.0), (10.0, 0.0), (0.0, 0.0), (0.0, 10.0), (10.0, 10.0), (20.0, 10.0))
    assert missions.serpentine_stops((0.0, 0.0), (0.0, 0.0), 5.0, (0.0, 0.0)) == ((0.0, 0.0),)
    with pytest.raises(ValueError, match="spacing"):
        missions.serpentine_stops((0.0, 0.0), (1.0, 1.0), 0.0, (0.0, 0.0))


def test_reachable_drops_blocked_stops() -> None:
    assert missions.reachable(((0.0, 0.0), (5.0, 0.0), (99.0, 0.0)), grid(WALL)) == ((5.0, 0.0),)


# --- mission -------------------------------------------------------------------------------------------
def small_plan(pods: int = 2) -> PlanFile:
    site = Site(0.0, (-math.inf, -math.inf), (math.inf, math.inf), (SLAB,), COLUMNS)
    coverage = plan_coverage(site, theta_max_rad=math.radians(40.0), fold=1, spacing_m=1.5, cell_m=1.0, clearance_m=0.1)
    carrier = CarrierModel()
    campaign = plan_campaign(coverage.positions_m, pods, depot_m=DEPOT, carrier=carrier, row_m=1.5)
    return PlanFile(
        tuple(capsule_id(index) for index in range(pods)),
        tuple((float(x), float(y)) for x, y in campaign.positions_m),
        0.0,
        campaign.depot_m,
        campaign.assignments,
        carrier,
        campaign.routes,
        campaign.recovery,
    )


def run(
    plan: PlanFile, *, measure_h: float = 2.0, stop_h: float = 0.25, stops: tuple[tuple[float, float], ...] = ()
) -> missions.Mission:
    settings = missions.MissionSettings(
        measure_s=measure_h * HOUR_S,
        park_stops_m=stops,
        park_stop_s=stop_h * HOUR_S,
        survey_loop_m=((-5.0, 5.0), (5.0, 5.0), (5.0, -5.0)),
        neutron_capsule="c09",
    )
    return missions.plan_mission(plan, settings, grid(*COLUMNS))


PARK = ((8.0, 8.0), (-8.0, 8.0), (8.0, -8.0), (10.0, 0.0), (-10.0, 0.0))


def test_mission_timeline_is_consistent() -> None:
    plan = small_plan()
    mission = run(plan, stops=PARK)
    times = [k.time_s for k in mission.carrier]
    assert times == sorted(times)
    assert len(set(times)) == len(times)
    for a, b in zip(mission.activities, mission.activities[1:], strict=False):
        assert a.start_s < a.end_s <= b.start_s + 1e-9
    assert mission.activities[0].kind == "survey"
    assert mission.duration_s == pytest.approx(times[-1])
    assert (mission.carrier[-1].x_m, mission.carrier[-1].y_m) == DEPOT
    assert len(mission.rounds) == len(plan.routes)
    for start, end in mission.rounds:
        assert end - start == pytest.approx(2.0 * HOUR_S)
    assert mission.imaging_capsules == plan.capsules
    assert mission.neutron_capsule == "c09"


def test_every_position_is_measured_for_a_whole_round() -> None:
    plan = small_plan()
    mission = run(plan, stops=PARK)
    for index, (start, end) in enumerate(mission.rounds):
        for assignment in plan.assignments:
            if assignment.round != index:
                continue
            capsule = plan.capsules[assignment.capsule]
            x, y = plan.positions_m[assignment.position]
            keys = mission.pods[capsule]
            before = [k for k in keys if k.time_s <= start + 1e-9][-1]
            after = [k for k in keys if k.time_s <= end][-1]
            assert (before.x_m, before.y_m, before.z_m) == pytest.approx((x, y, 0.0))
            assert (after.x_m, after.y_m, after.z_m) == pytest.approx((x, y, 0.0))


def test_park_stops_fill_the_free_time() -> None:
    plan = small_plan()
    mission = run(plan, stops=PARK)
    assert [(s.x_m, s.y_m) for s in mission.park_stops] == list(PARK)
    first_round_start, first_round_end = mission.rounds[0]
    assert first_round_start < mission.park_stops[0].start_s < first_round_end
    for stop in mission.park_stops:
        assert stop.end_s - stop.start_s == pytest.approx(0.25 * HOUR_S)
        carrier = [k for k in mission.carrier if k.time_s <= stop.start_s][-1]
        assert (carrier.x_m, carrier.y_m) == pytest.approx((stop.x_m, stop.y_m))
        # the neutron pod rides on the deck
        pod = [k for k in mission.pods["c09"] if k.time_s <= stop.start_s][-1]
        assert pod.z_m == pytest.approx(missions.DECK_TOP_M)
    assert sum(a.kind == "park_stop" for a in mission.activities) == len(PARK)
    # back in its depot slot at the end
    last = mission.pods["c09"][-1]
    assert last.z_m == 0.0
    assert math.hypot(last.x_m - DEPOT[0], last.y_m - DEPOT[1]) < 2.0


def test_short_rounds_leave_the_park_for_the_end() -> None:
    plan = small_plan()
    mission = run(plan, measure_h=0.05, stops=PARK)
    last_round_end = mission.rounds[-1][1]
    assert all(stop.start_s > last_round_end for stop in mission.park_stops)
    assert len(mission.park_stops) == len(PARK)


def test_no_park_stops_waits_at_the_depot() -> None:
    mission = run(small_plan())
    assert mission.park_stops == ()
    assert any(a.label == "wait at the depot" for a in mission.activities)
    assert "c09" in mission.pods
    assert len(mission.pods["c09"]) == 1


def test_scenario_document() -> None:
    mission = run(small_plan(), stops=PARK[:2])
    document = mission.scenario_document(100.0)
    assert document["duration_s"] == pytest.approx(mission.duration_s / 100.0)
    for capsule, entry in document["capsules"].items():
        times = [w["time_s"] for w in entry["waypoints"]]
        assert times == sorted(set(times)), capsule
        assert all(t <= document["duration_s"] + 1e-6 for t in times)
    with pytest.raises(ValueError, match="time_acceleration"):
        mission.scenario_document(0.0)


def test_invalid_inputs() -> None:
    plan = small_plan()
    navigator = grid(*COLUMNS)
    with pytest.raises(ValueError, match=">= 0"):
        missions.plan_mission(
            plan, missions.MissionSettings(measure_s=-1.0, park_stops_m=(), park_stop_s=0.0), navigator
        )
    state = missions._State(navigator, 1.0, 1.0, 1.0, 1.0, 0.0, *DEPOT)
    with pytest.raises(ValueError, match="deck holds"):
        state.handle("place", "c01", (-3.0, -6.0), "place c01")
    boxed = Navigator(DEPOT, 0.25, np.ones((4, 4), dtype=np.bool_))
    with pytest.raises(ValueError, match="no free place"):
        missions._State(boxed, 1.0, 1.0, 1.0, 1.0, 0.0, *DEPOT).stand_point((0.0, 0.0))


def test_turning_takes_time() -> None:
    state = missions._State(grid(), 1.0, missions.TURN_RATE_RAD_S, 1.0, 1.0, 0.0, 0.0, 0.0)
    state.turn_to(math.pi / 2)
    assert state.time_s == pytest.approx(math.pi / 2 / missions.TURN_RATE_RAD_S)
    state.turn_to(math.pi / 2)  # no change, no time
    assert state.time_s == pytest.approx(math.pi / 2 / missions.TURN_RATE_RAD_S)
    state.drive_to((0.0, 0.0), "drive", "stay")  # zero length
    assert state.activities == []


# --- one pod on the deck (T15) ---------------------------------------------------------------------------
def run_deck(positions: tuple[tuple[float, float], ...], *, measure_h: float = 2.0) -> missions.Mission:
    settings = missions.MissionSettings(
        measure_s=measure_h * HOUR_S,
        park_stops_m=PARK,
        park_stop_s=0.25 * HOUR_S,
        survey_loop_m=((-5.0, 5.0), (5.0, 5.0)),
        neutron_capsule="c01",
    )
    return missions.plan_deck_mission(positions, DEPOT, CarrierModel(), settings, grid(*COLUMNS))


def test_deck_mission_keeps_the_pod_on_the_deck_above_every_position() -> None:
    navigator = grid(*COLUMNS)
    reached, skipped = missions.deck_stands((*small_plan().positions_m, (1.8, 1.8)), navigator)
    assert skipped == ((1.8, 1.8),)  # inside a column
    mission = run_deck(reached)
    assert mission.imaging_capsules == ("c01",)
    assert mission.neutron_capsule == "c01"
    assert set(mission.pods) == {"c01"}
    assert all(k.z_m == pytest.approx(missions.DECK_TOP_M) for k in mission.pods["c01"])
    assert not any(a.kind in ("pick", "place") for a in mission.activities)
    assert len(mission.rounds) == len(reached)
    measured = []
    for start, end in mission.rounds:
        assert end - start == pytest.approx(2.0 * HOUR_S)
        before = [k for k in mission.pods["c01"] if k.time_s <= start + 1e-9][-1]
        after = [k for k in mission.pods["c01"] if k.time_s <= end][-1]
        assert (before.x_m, before.y_m) == pytest.approx((after.x_m, after.y_m))
        measured.append((before.x_m, before.y_m))
    for got, want in zip(sorted(measured), sorted(reached), strict=True):
        assert got == pytest.approx(want)
    assert [(s.x_m, s.y_m) for s in mission.park_stops] == list(PARK)
    assert mission.park_stops[0].start_s > mission.rounds[-1][1]
    times = [k.time_s for k in mission.carrier]
    assert times == sorted(times)
    assert sum(a.kind == "measure" for a in mission.activities) == len(reached)
    assert (mission.carrier[-1].x_m, mission.carrier[-1].y_m) == DEPOT


def test_deck_mission_errors() -> None:
    with pytest.raises(ValueError, match=">= 0"):
        run_deck((), measure_h=-1.0)
    with pytest.raises(ValueError, match="does not fit"):
        run_deck(((1.8, 1.8),))
    assert missions.deck_stand(grid(*COLUMNS), (1.8, 1.8), 0.0) is None
    centre, yaw = missions.deck_stand(grid(), (0.0, 0.0), 0.5) or ((0.0, 0.0), 0.0)
    assert yaw == pytest.approx(0.5)
    assert centre == pytest.approx(
        (-missions.POD_ON_DECK_X_M * math.cos(0.5), -missions.POD_ON_DECK_X_M * math.sin(0.5))
    )
