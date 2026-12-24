"""Coverage, schedule, routes, plan file, animation, plot and CLI of the planner (T08)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from cosmic_planner import campaign as animation
from cosmic_planner.cli import main
from cosmic_planner.coverage import (
    DETECTOR_HEIGHT_M,
    Box,
    CoverageError,
    FloorMap,
    Site,
    as_points,
    candidate_positions,
    coverage_counts,
    greedy_cover,
    plan_coverage,
    read_floor_map,
    site_from_scene,
    view_radius_m,
)
from cosmic_planner.plan_io import PlanFileError, capsule_id, read_plan
from cosmic_planner.route import CarrierModel, Relocation, nearest_neighbour, order_length_m, plan_route, two_opt
from cosmic_planner.schedule import (
    PlanError,
    choose_capsules,
    depot_slots,
    improved_plan,
    plan_campaign,
    serpentine_order,
    window_fits,
)
from cosmic_planner.svg import plan_svg
from cosmic_planner.validate import check_plan
from cosmic_scene.usd import load_scene

REPO = Path(__file__).resolve().parents[3]
SLAB = Box((-1.0, -1.0, 2.6), (2.0, 1.5, 3.0))
COLUMN = Box((-0.2, -0.2, 0.0), (0.2, 0.2, 2.6))


def slab_site(*obstacles: Box) -> Site:
    return Site(0.0, (-math.inf, -math.inf), (math.inf, math.inf), (SLAB,), obstacles)


# --- coverage ------------------------------------------------------------------------------------------
def test_view_radius_and_errors() -> None:
    assert view_radius_m(2.0, math.radians(45.0)) == pytest.approx(2.0)
    with pytest.raises(CoverageError, match="above"):
        view_radius_m(0.0, 0.5)
    with pytest.raises(CoverageError, match="theta_max"):
        view_radius_m(1.0, math.pi / 2.0)


def test_structure_height_is_measured_from_the_detector() -> None:
    assert slab_site().structure_height_m == pytest.approx(2.6 - DETECTOR_HEIGHT_M)


def test_candidates_avoid_obstacles_and_respect_the_floor_map() -> None:
    site = slab_site(COLUMN)
    points = candidate_positions(site, 1.0, 0.25, clearance_m=0.1)
    gap = np.maximum(np.abs(points) - 0.2, 0.0)
    assert np.all(np.hypot(gap[:, 0], gap[:, 1]) > 0.35)
    free = np.ones((40, 40), dtype=np.bool_)
    free[:, :20] = False
    floor = FloorMap((-5.0, -5.0), 0.25, free)
    east = candidate_positions(site, 1.0, 0.25, clearance_m=0.1, floor_map=floor)
    assert len(east) < len(points)
    assert np.all(east[:, 0] >= 0.0)
    assert not floor.is_free(as_points([[100.0, 0.0], [-5.1, 0.0]])).any()


def test_greedy_cover_is_v_fold() -> None:
    site = slab_site(COLUMN)
    result = plan_coverage(site, theta_max_rad=math.radians(30.0), fold=2, spacing_m=0.5, cell_m=0.25, clearance_m=0.1)
    counts = coverage_counts(result.positions_m, result.cells_m, result.radius_m)
    assert counts.min() >= 2
    assert result.candidates > len(result.positions_m)
    single = plan_coverage(site, theta_max_rad=math.radians(30.0), fold=1, spacing_m=0.5, cell_m=0.25, clearance_m=0.1)
    assert len(single.positions_m) <= len(result.positions_m)


def test_coverage_errors() -> None:
    cells = as_points([[0.0, 0.0], [10.0, 0.0]])
    with pytest.raises(CoverageError, match="cannot be covered"):
        greedy_cover(as_points([[0.0, 0.0]]), cells, 1.0, 1)
    with pytest.raises(CoverageError, match="at least 1"):
        greedy_cover(cells, cells, 1.0, 0)
    blocked = slab_site(Box((-20.0, -20.0, 0.0), (20.0, 20.0, 1.0)))
    with pytest.raises(CoverageError, match="no free candidate"):
        plan_coverage(blocked, theta_max_rad=0.5, fold=1, spacing_m=0.5, cell_m=0.5, clearance_m=0.0)
    with pytest.raises(CoverageError, match="spacing"):
        plan_coverage(slab_site(), theta_max_rad=0.5, fold=1, spacing_m=0.0, cell_m=0.5, clearance_m=0.0)


def test_site_from_scenes() -> None:
    site = site_from_scene(load_scene(REPO / "scenes" / "slab_void" / "scene.usda"))
    assert len(site.structures) >= 1
    assert len(site.obstacles) == 4  # the columns; the terrain is the floor
    assert site.structure_height_m == pytest.approx(2.6 - DETECTOR_HEIGHT_M, abs=1e-6)
    assert math.isfinite(site.area_low_m[0])
    with pytest.raises(CoverageError, match="no overhead structure"):
        site_from_scene(load_scene(REPO / "scenes" / "open_sky" / "scene.usda"))


def test_floor_map_file(tmp_path: Path) -> None:
    path = tmp_path / "floor.npz"
    np.savez(path, free=np.ones((3, 4), dtype=bool), origin_m=np.array([1.0, 2.0]), resolution_m=np.array(0.5))
    floor = read_floor_map(path)
    assert floor.free.shape == (3, 4)
    assert floor.is_free(as_points([[1.1, 2.1], [0.9, 2.1]])).tolist() == [True, False]
    np.savez(path, free=np.ones(3, dtype=bool), origin_m=np.array([1.0, 2.0]), resolution_m=np.array(0.5))
    with pytest.raises(ValueError, match="2D"):
        read_floor_map(path)
    np.savez(path, free=np.ones((3, 3), dtype=bool))
    with pytest.raises(ValueError, match="missing"):
        read_floor_map(path)


# --- routes ---------------------------------------------------------------------------------------------
def test_routes() -> None:
    jobs = [
        Relocation(0, (10.0, 0.0), (11.0, 0.0)),
        Relocation(1, (1.0, 0.0), (2.0, 0.0)),
        Relocation(2, (5.0, 0.0), (6.0, 0.0)),
    ]
    order = nearest_neighbour((0.0, 0.0), jobs)
    assert [job.capsule for job in order] == [1, 2, 0]
    assert order_length_m((0.0, 0.0), order) == pytest.approx(11.0)
    worse = [jobs[0], jobs[1], jobs[2]]
    assert order_length_m((0.0, 0.0), two_opt((0.0, 0.0), worse)) == pytest.approx(11.0)
    route = plan_route((0.0, 0.0), jobs, CarrierModel(1.0, 10.0, 20.0))
    assert [a.kind for a in route.actions] == ["pick", "place"] * 3
    assert route.actions[0].time_s == pytest.approx(1.0 + 10.0)
    assert route.actions[1].time_s == pytest.approx(11.0 + 1.0 + 20.0)
    assert route.duration_s == pytest.approx(11.0 + 3 * 30.0)
    assert route.end_m == (11.0, 0.0)
    empty = plan_route((3.0, 4.0), [], CarrierModel())
    assert (empty.distance_m, empty.duration_s, empty.end_m, empty.actions) == (0.0, 0.0, (3.0, 4.0), ())
    with pytest.raises(ValueError, match="speed"):
        CarrierModel(0.0)


# --- schedule -------------------------------------------------------------------------------------------
def test_counts() -> None:
    assert choose_capsules(10, t_pos_s=3600, t_move_s=0, t_window_s=7200) == 5
    assert choose_capsules(3, t_pos_s=3600, t_move_s=0, t_window_s=60) == 3  # capped at n
    assert choose_capsules(3, t_pos_s=3600, t_move_s=0, t_window_s=60, fixed=2) == 2
    with pytest.raises(PlanError, match="no capsule count"):
        choose_capsules(0, t_pos_s=1, t_move_s=1, t_window_s=10)
    with pytest.raises(PlanError, match="at least one"):
        plan_campaign(as_points([[0.0, 0.0]]), 0, depot_m=(0.0, 0.0), carrier=CarrierModel(), row_m=1.0)


def test_improved_plan_is_valid_and_not_longer() -> None:
    rng = np.random.default_rng(7)
    positions = rng.uniform(-10.0, 10.0, size=(13, 2))
    for k in (1, 3, 4, 9):
        base = plan_campaign(positions, k, depot_m=(-12.0, 0.0), carrier=CarrierModel(), row_m=2.0, improve=False)
        best = plan_campaign(positions, k, depot_m=(-12.0, 0.0), carrier=CarrierModel(), row_m=2.0)
        assert base.strategy == "round_robin"
        assert check_plan(13, k, best.assignments)
        assert best.distance_m <= base.distance_m
        assert len(best.routes) == best.rounds
    assert serpentine_order(as_points([[1.0, 0.0], [0.0, 0.0], [0.0, 1.0], [1.0, 1.0]]), 1.0) == [1, 0, 3, 2]
    assert depot_slots((0.0, 0.0), 2) == [(0.0, 0.0), (0.0, 0.6)]


@settings(deadline=None)
@given(
    st.integers(1, 12),
    st.integers(1, 9),
    st.lists(st.tuples(st.floats(-20, 20), st.floats(-20, 20)), min_size=1, max_size=14, unique=True),
)
def test_every_campaign_passes_the_validator(seed: int, k: int, points: list[tuple[float, float]]) -> None:
    positions = as_points(points)
    result = plan_campaign(positions, k, depot_m=(float(seed), 0.0), carrier=CarrierModel(), row_m=1.0)
    assert check_plan(len(points), k, result.assignments)
    assert check_plan(len(points), k, improved_plan(positions, k, (0.0, 0.0), 1.0))


@settings(deadline=None, max_examples=50)
@given(
    st.floats(1.5, 6.0),
    st.floats(1.0, 5.0),
    st.floats(1.0, 4.0),
    st.floats(15.0, 60.0),
    st.integers(1, 3),
    st.lists(st.tuples(st.floats(-4, 4), st.floats(-4, 4)), max_size=4),
)
def test_random_sites_give_valid_plans(  # noqa: PLR0917 - one argument per Hypothesis strategy
    height: float, length: float, width: float, theta_deg: float, fold: int, columns: list[tuple[float, float]]
) -> None:
    """Hypothesis sites: a slab of random size and height on random columns."""
    obstacles = tuple(Box((x - 0.2, y - 0.2, 0.0), (x + 0.2, y + 0.2, height)) for x, y in columns)
    site = Site(
        0.0,
        (-math.inf, -math.inf),
        (math.inf, math.inf),
        (Box((0.0, 0.0, height), (length, width, height + 0.3)),),
        obstacles,
    )
    try:
        result = plan_coverage(
            site, theta_max_rad=math.radians(theta_deg), fold=fold, spacing_m=0.5, cell_m=0.5, clearance_m=0.1
        )
    except CoverageError:
        return  # a legitimately infeasible site (for example every candidate blocked)
    assert coverage_counts(result.positions_m, result.cells_m, result.radius_m).min() >= fold
    n = len(result.positions_m)
    k = choose_capsules(n, t_pos_s=86400, t_move_s=600, t_window_s=3 * 86400)
    campaign = plan_campaign(result.positions_m, k, depot_m=(-1.0, -1.0), carrier=CarrierModel(), row_m=0.5)
    assert check_plan(n, k, campaign.assignments)


# --- CLI, plan file, animation, plot --------------------------------------------------------------------
def test_cli_plan_animate_and_svg(tmp_path: Path) -> None:
    plan_path, svg_path, scenario_path = tmp_path / "plan.yaml", tmp_path / "plan.svg", tmp_path / "campaign.yaml"
    scene = REPO / "scenes" / "slab_void" / "scene.usda"
    arguments = ["--scene", str(scene), "--window-h", "48", "--out", str(plan_path), "--svg", str(svg_path)]
    assert main([*arguments, "--theta-max-deg", "30", "--fold", "2"]) == 0
    document = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    plan = read_plan(plan_path)
    assert check_plan(len(plan.positions_m), len(plan.capsules), plan.assignments)
    assert document["rounds"] == -(-len(plan.positions_m) // len(plan.capsules))
    assert document["estimate"]["window_s"] == 48 * 3600
    assert svg_path.read_text(encoding="utf-8").startswith("<svg")
    assert main(["animate", "--plan", str(plan_path), "--out", str(scenario_path)]) == 0
    scenario = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))
    assert set(scenario["capsules"]) == set(plan.capsules)
    for track in scenario["capsules"].values():
        times = [waypoint["time_s"] for waypoint in track["waypoints"]]
        assert times == sorted(set(times))
    assert main([*arguments, "--capsules", "1", "--no-improve", "--depot=-3,0"]) == 0
    assert read_plan(plan_path).capsules == ("c01",)


def test_cli_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "plan.yaml"
    assert (
        main(["--scene", str(REPO / "scenes" / "open_sky" / "scene.usda"), "--window-h", "1", "--out", str(out)]) == 1
    )
    assert "no overhead structure" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(["--scene", "x.usda", "--window-h", "1", "--out", str(out), "--depot", "nonsense"])


def test_plan_file_errors(tmp_path: Path) -> None:
    path = tmp_path / "plan.yaml"
    path.write_text("plan_format_version: '9.9.9'\n", encoding="utf-8")
    with pytest.raises(PlanFileError, match="format version"):
        read_plan(path)
    path.write_text("plan_format_version: '0.1.0'\ncapsules: [c01]\n", encoding="utf-8")
    with pytest.raises(PlanFileError, match="malformed"):
        read_plan(path)
    path.write_text("[", encoding="utf-8")
    with pytest.raises(PlanFileError):
        read_plan(path)
    with pytest.raises(PlanFileError, match="capsule index"):
        capsule_id(99)
    assert capsule_id(0) == "c01"


def test_invalid_plans_in_files_are_rejected(tmp_path: Path) -> None:
    good = tmp_path / "good.yaml"
    scene = REPO / "scenes" / "slab" / "scene.usda"
    assert main(["--scene", str(scene), "--window-h", "48", "--out", str(good), "--theta-max-deg", "30"]) == 0
    document = yaml.safe_load(good.read_text(encoding="utf-8"))
    document["assignments"][0][2] = document["assignments"][1][2]
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(document), encoding="utf-8")
    with pytest.raises(PlanFileError, match="invalid plan"):
        read_plan(bad)
    document = yaml.safe_load(good.read_text(encoding="utf-8"))
    document["capsules"] = ["c02"] * len(document["capsules"])
    bad.write_text(yaml.safe_dump(document), encoding="utf-8")
    with pytest.raises(PlanFileError, match="in order"):
        read_plan(bad)


def test_animation_details(tmp_path: Path) -> None:
    path = tmp_path / "plan.yaml"
    assert (
        main(
            [
                "--scene",
                str(REPO / "scenes" / "bridge_underpass" / "scene.usda"),
                "--window-h",
                "72",
                "--out",
                str(path),
                "--theta-max-deg",
                "20",
            ]
        )
        == 0
    )
    plan = read_plan(path)
    document = animation.scenario_document(plan, measure_s=5.0, time_scale=0.01)
    assert document["duration_s"] > 5.0 * len(plan.routes)
    heights = {w["position_m"][2] for track in document["capsules"].values() for w in track["waypoints"]}
    assert heights == {0.0, animation.DECK_HEIGHT_M}
    with pytest.raises(ValueError, match="time_scale"):
        animation.scenario_document(plan, measure_s=1.0, time_scale=0.0)


def test_window_fit_and_svg_without_obstacles() -> None:
    site = slab_site()
    result = plan_coverage(site, theta_max_rad=math.radians(30.0), fold=1, spacing_m=0.5, cell_m=0.5, clearance_m=0.0)
    campaign = plan_campaign(result.positions_m, 2, depot_m=(-2.0, 0.0), carrier=CarrierModel(), row_m=0.5)
    assert window_fits(campaign, t_pos_s=10.0, t_window_s=1e9)
    assert not window_fits(campaign, t_pos_s=10.0, t_window_s=1.0)
    svg = plan_svg(site, result, campaign, title="a & b")
    assert "a &amp; b" in svg
    assert svg.count("<polyline") == campaign.rounds
