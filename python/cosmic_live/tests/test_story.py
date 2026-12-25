"""The story demo (T14, T15): mission plan on the design site, gold reference, a short recording and the server."""

from __future__ import annotations

import ast
import dataclasses
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from cosmic_analysis.mapping import GridSpec
from cosmic_analysis.telescope import MAX_OFFSET, TransmissionHistogram
from cosmic_live import cli
from cosmic_live.story import gold, pods, record, server, site
from cosmic_scene.scenes import SITE_DEFECTS

NS_PER_S = 1_000_000_000
#: A short mission keeps the test fast: half-hour positions, few park stops.
MEASURE_H = 0.5
PARK_STOP_H = 0.25
PARK_SPACING_M = 175.0
#: Simulated seconds of the mission the recording test runs (survey and the first placements).
RECORD_SIM_S = 6.0


@pytest.fixture(scope="module")
def plan(repo_root: Path, tables_dir: Path) -> site.StoryPlan:
    del tables_dir  # the tables must exist under the repository root
    return site.build_plan(repo_root, measure_h=MEASURE_H, park_stop_h=PARK_STOP_H, park_spacing_m=PARK_SPACING_M)


@pytest.fixture(scope="module")
def recording(plan: site.StoryPlan, tmp_path_factory: pytest.TempPathFactory) -> tuple[site.StoryPlan, Path]:
    short = dataclasses.replace(
        plan, scenario=dataclasses.replace(plan.scenario, duration_ns=round(RECORD_SIM_S * NS_PER_S))
    )
    out = tmp_path_factory.mktemp("story")
    (out / "story.json").write_text("stale", encoding="utf-8")
    seen: list[float] = []
    record.record(short, out, seen.append)  # one process
    assert seen[-1] == 1.0
    assert seen == sorted(seen)
    return short, out


# --- plan ----------------------------------------------------------------------------------------------
def test_the_plan_uses_the_design_only(plan: site.StoryPlan) -> None:
    assert not [b for b in plan.design if "/defects/" in b.path]
    assert [layer.name for layer in plan.layers] == [name for name, _ in site.LAYER_PRIMS]
    assert len(plan.site.structures) == len(site.LAYER_PRIMS)
    assert plan.duration_ns == plan.scenario.duration_ns
    assert plan.time_acceleration == site.TIME_ACCELERATION


def test_the_mission(plan: site.StoryPlan) -> None:
    mission = plan.mission
    assert len(mission.rounds) == len(plan.plan.routes)
    assert mission.imaging_capsules == plan.plan.capsules
    assert len(mission.imaging_capsules) == site.PODS - 1
    assert plan.pods == site.PODS
    assert plan.skipped_m == ()
    assert mission.park_stops
    assert mission.activities[0].kind == "survey"
    assert set(plan.scenario.capsules) == {*mission.imaging_capsules, mission.neutron_capsule}
    loop = site.survey_loop(plan.site)
    assert loop[0] == loop[-1]


def test_layers_need_their_structures(plan: site.StoryPlan) -> None:
    with pytest.raises(ValueError, match="no structure"):
        site.layers_of(tuple(b for b in plan.design if not b.path.endswith("/garage_roof")))


def test_too_few_pods(repo_root: Path, tables_dir: Path) -> None:
    del tables_dir
    with pytest.raises(ValueError, match="needed"):
        site.build_plan(repo_root, pods=9)
    with pytest.raises(ValueError, match="at least one"):
        site.build_plan(repo_root, pods=0)


@pytest.fixture(scope="module")
def one_pod(repo_root: Path, tables_dir: Path) -> site.StoryPlan:
    del tables_dir
    return site.build_plan(
        repo_root, measure_h=MEASURE_H, park_stop_h=PARK_STOP_H, park_spacing_m=PARK_SPACING_M, pods=1
    )


def test_one_pod_rides_on_the_deck(one_pod: site.StoryPlan, plan: site.StoryPlan) -> None:
    mission = one_pod.mission
    pod = one_pod.inputs.config.capsule_ids[0]
    assert one_pod.pods == 1
    assert mission.imaging_capsules == (pod,)
    assert mission.neutron_capsule == pod
    assert set(one_pod.scenario.capsules) == {pod}
    assert all(k.z_m > pods.SURVEY_MIN_Z_M for k in mission.pods[pod])
    assert len(mission.rounds) == len(one_pod.plan.positions_m) > 0
    assert len(one_pod.plan.positions_m) + len(one_pod.skipped_m) == len(plan.plan.positions_m)
    assert mission.park_stops
    assert one_pod.plan.routes == ()


# --- gold ----------------------------------------------------------------------------------------------
def test_gold_layers_show_every_defect(plan: site.StoryPlan) -> None:
    golden = gold.layer_gold(plan.inputs.scene, plan.design, plan.layers, plan.density_grid)
    assert golden.shape == (len(plan.layers), plan.density_grid.nx, plan.density_grid.ny)
    names = [layer.name for layer in plan.layers]
    for defect in gold.defects():
        cells = gold.footprint(plan.density_grid, defect)
        assert cells.any(), defect.name
        mean = float(golden[names.index(defect.structure)][cells].mean())
        if defect.fill_material == "steel":
            assert mean > 0.0, defect.name
        else:
            assert mean < 0.0, defect.name
    # far from every defect the truth equals the design
    x, y = plan.density_grid.centres()
    clear = np.ones_like(x, dtype=bool)
    for defect in SITE_DEFECTS:
        clear &= np.hypot(x - defect.centre_m[0], y - defect.centre_m[1]) > max(defect.size_m) + 0.5
    assert np.allclose(golden[:, clear], 0.0, atol=1e-6)


def test_scores(plan: site.StoryPlan) -> None:
    grid = GridSpec.around((-20.0, 20.0), (-12.0, 8.0), 0.5)
    layers = plan.layers
    shape = (len(layers), grid.nx, grid.ny)
    void = gold.defects()[0]
    golden = np.zeros(shape)
    golden[0][gold.footprint(grid, void)] = -400.0
    weights = np.full(shape, 4.0)
    sums = np.zeros(shape)
    sums[0][gold.footprint(grid, void)] = 4.0  # 2σ per cell, more over the footprint
    found = gold.score(void, layers, grid, sums=sums, weights=weights, gold=golden)
    assert found.found
    assert found.expected_sign == 1
    missed = gold.score(void, layers, grid, sums=-sums, weights=weights, gold=golden)
    assert not missed.found
    nothing = gold.score(void, layers, grid, sums=sums, weights=np.zeros(shape), gold=golden)
    assert nothing.significance == 0.0


def test_map_overlap() -> None:
    grid = GridSpec.around((-10.0, 10.0), (-10.0, 10.0), 0.5)
    mask = np.ones((grid.nx, grid.ny), dtype=bool)
    golden = np.zeros((grid.nx, grid.ny))
    golden[16:24, 16:24] = -400.0  # a void: 64 cells
    golden[30:34, 30:34] = 300.0  # a steel plate: 16 cells
    weights = np.full(golden.shape, 400.0)  # smoothed σ = 1 / √(25 · 400) = 1 %
    zero = np.zeros_like(golden)
    assert gold.map_overlap(zero, zero, golden, mask) == 0.0  # nothing measured
    assert gold.map_overlap(zero, zero, zero, mask) == 1.0  # nothing to find, nothing flagged
    exact = np.where(golden < 0.0, 0.5, np.where(golden > 0.0, -0.5, 0.0)) * weights  # ±50 %
    # a 50 % excess spreads 2 cells around each defect at ≥ 3σ: those cells count in the union only
    overlap = gold.map_overlap(exact, weights, golden, mask)
    assert 0.0 < overlap < 1.0
    assert gold.map_overlap(exact + 0.02 * weights, weights, golden, mask) == pytest.approx(overlap, abs=0.05)
    assert gold.map_overlap(-exact, weights, golden, mask) == 0.0  # the wrong sign flags no defect cell
    noise = np.random.default_rng(1).normal(0.0, 1.0, golden.shape) * np.sqrt(weights)  # w·r, r ~ N(0, 1/w)
    assert gold.map_overlap(noise, weights, golden, mask) < 0.05  # noise alone stays below 3σ
    void_only = np.where(golden < 0.0, 0.05, 0.0) * weights  # 5 %: only the void's centre passes 3σ
    seen = gold.map_overlap(void_only, weights, golden, mask)
    assert 0.0 < seen <= 64 / 80
    assert gold.box_sum(np.ones((3, 3)), 1)[1, 1] == 9.0
    assert gold.box_sum(np.ones((3, 3)), 1)[0, 0] == 4.0


def test_layer_mask(plan: site.StoryPlan) -> None:
    layer = plan.layers[0]
    full = gold.layer_mask(layer, plan.density_grid)
    inner = gold.layer_mask(layer, plan.density_grid, gold.EDGE_INSET_M)
    assert inner.sum() < full.sum()
    assert not (inner & ~full).any()


def test_moisture_gold_and_error(plan: site.StoryPlan) -> None:
    raster = plan.inputs.raster
    assert raster is not None
    golden = gold.moisture_gold(raster, plan.moisture_grid)
    assert golden.shape == (plan.moisture_grid.nx, plan.moisture_grid.ny)
    assert float(golden.min()) >= float(raster.vwc_m3_m3.min()) - 1e-12
    assert float(golden.max()) <= float(raster.vwc_m3_m3.max()) + 1e-12
    assert gold.moisture_error(np.full(golden.shape, np.nan), golden) is None
    half = np.where(np.arange(golden.size).reshape(golden.shape) % 2 == 0, golden + 0.02, np.nan)
    error = gold.moisture_error(half, golden)
    assert error is not None
    assert error[0] == pytest.approx(0.02)
    assert error[1] == pytest.approx(0.5)


def test_design_shielding(plan: site.StoryPlan) -> None:
    shielding = record.design_shielding(plan)
    assert shielding is not None
    centre = plan.moisture_grid.nx // 2, plan.moisture_grid.ny // 2
    assert 0.0 < shielding[centre] < 1.0  # the cell around the origin holds the bridge
    assert shielding[0, 0] == 1.0


# --- recording -----------------------------------------------------------------------------------------
def test_recording_files(recording: tuple[site.StoryPlan, Path]) -> None:
    plan, out = recording
    assert record.finished(out)
    site_doc = json.loads((out / "site.json").read_text(encoding="utf-8"))
    story = json.loads((out / "story.json").read_text(encoding="utf-8"))
    frames = len(story["frames"]["times_s"])
    assert frames == record.frames_expected(plan)
    assert (out / "maps.bin").stat().st_size == frames * record.frame_bytes(plan)
    assert len(story["scores"]["significance"]) == frames
    assert story["scores"]["names"] == [d.name for d in SITE_DEFECTS]
    assert story["duration_s"] == pytest.approx(plan.mission.duration_s)
    events = np.fromfile(out / "events.bin", dtype=record.EVENT_DTYPE)
    assert len(events) == story["events"]["count"] > 0
    assert story["events"]["detected"] >= len(events)
    assert np.all(np.diff(events["time_s"][events["pod"] == 0]) >= 0.0)
    assert set(site_doc["all_capsules"]) == set(story["rates"])
    assert site_doc["models"]["carrier"].lstrip("/") in server.ASSETS
    assert len(site_doc["gold"]["layers"]) == len(plan.layers)
    assert site_doc["gold"]["moisture"]["nx"] > 0
    assert site_doc["telescope"]["separation_m"] > 0.0
    assert site_doc["pods"] == plan.pods
    accuracy = story["accuracy"]
    assert len(accuracy["layer_overlap"]) == len(accuracy["moisture_rms"]) == frames
    assert accuracy["layer_overlap"][0] == [0.0] * len(plan.layers)  # nothing measured yet
    assert all(0.0 <= e <= 1.0 for frame in accuracy["layer_overlap"] for e in frame)
    assert accuracy["moisture_rms"][0] is None
    assert accuracy["moisture_rms"][-1] is not None  # the neutron pod rode on the deck on the survey loop


def test_cache_key(repo_root: Path) -> None:
    key = record.cache_key(repo_root, {"measure_h": 10.0})
    assert key == record.cache_key(repo_root, {"measure_h": 10.0})
    assert key != record.cache_key(repo_root, {"measure_h": 9.0})


def test_story_modules_do_not_read_truth() -> None:
    """CLAUDE.md section 5 rule 8: only ``gold`` reads the defects; no story module touches ``sim/truth``."""
    for module in (site, pods, record, server):
        tree = ast.parse(Path(str(module.__file__)).read_text(encoding="utf-8"))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        names |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
        names |= {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        assert "SITE_DEFECTS" not in names, module.__name__
        assert not [name for name in names if "truth" in name.lower()], module.__name__


# --- server --------------------------------------------------------------------------------------------
@pytest.fixture
def served(recording: tuple[site.StoryPlan, Path], repo_root: Path) -> Iterator[str]:
    _, out = recording
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(server.Handler, root=repo_root, data=out))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _get(url: str) -> tuple[int, bytes, Any]:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310 - local test server
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, b"", error.headers


def test_server_serves_only_the_allowed_files(served: str) -> None:
    status, body, headers = _get(served + "/")
    assert status == 200
    assert b"app.js" in body
    assert headers["Cache-Control"] == "no-store"
    assert _get(served + "/app.js")[0] == 200
    assert _get(served + "/vendor/three/three.module.js")[0] == 200
    assert _get(served + "/data/site.json")[0] == 200
    assert _get(served + "/data/site.json?x=1")[0] == 200
    assert _get(served + "/assets/" + record.CARRIER_MODEL.removeprefix("assets/"))[0] == 200
    for refused in (
        "/data/secret.txt",
        "/data/../story.json",
        "/assets/cosmic_v0/build_assets.py",
        "/assets/../CLAUDE.md",
        "/../CLAUDE.md",
    ):
        assert _get(served + refused)[0] == 404, refused


def test_story_command_line(
    plan: site.StoryPlan, recording: tuple[site.StoryPlan, Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _, out = recording
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert server.cache_dir() == tmp_path / "munro" / "story"
    monkeypatch.setattr(server, "build_plan", lambda *_args, **_kwargs: plan)
    written: list[Path] = []

    def fake_record(_plan: site.StoryPlan, data: Path, progress: Any, *, backend: str, workers: int) -> None:
        assert backend in pods.BACKENDS
        assert workers >= 1
        progress(0.0)
        progress(0.5)
        progress(1.0)
        data.mkdir(parents=True)
        for name in server.DATA_FILES:
            (data / name).write_bytes((out / name).read_bytes())
        written.append(data)

    monkeypatch.setattr(record, "record", fake_record)  # server calls it through the module
    assert cli.main(["story", "--record-only", "--workers", "2"]) == 0
    assert len(written) == 1
    monkeypatch.setattr(server, "build_plan", lambda *_args, **_kwargs: pytest.fail("planned again"))
    assert cli.main(["story", "--record-only"]) == 0  # cached: neither planned nor recorded again
    assert len(written) == 1
    monkeypatch.setattr(server, "build_plan", lambda *_args, **_kwargs: plan)
    assert cli.main(["story", "--record-only", "--backend", "reference"]) == 0  # another backend: recorded
    assert len(written) == 2
    assert cli.main(["story", "--record-only", "--pods", "1"]) == 0  # another pod count: recorded
    assert len(written) == 3

    def interrupted(_self: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(ThreadingHTTPServer, "serve_forever", interrupted)
    assert server.main(["--no-browser", "--port", "0"]) == 0
    monkeypatch.setattr(server, "build_plan", lambda *_args, **_kwargs: (_ for _ in ()).throw(ValueError("bad")))
    assert server.main(["--record-only", "--rebuild"]) == server.EXIT_ERROR
    with pytest.raises(SystemExit):
        cli.main(["story", "--help"])


def test_exposure_follows_the_emulator_steps(plan: site.StoryPlan) -> None:
    """Exposure counted per step at a pose, not in whole housekeeping periods (Q56)."""
    neutron = plan.mission.neutron_capsule  # stays in its depot slot at the start
    job = next(j for j in record.pod_jobs(plan, "warp") if j.capsule_id == neutron)
    run = pods.start_pod(job)
    steps = 6
    for _ in range(steps):
        run.step()
    expected_s = (steps - 1) * plan.step_ns / NS_PER_S * plan.time_acceleration
    assert run.histogram().exposure_s == pytest.approx(expected_s)
    assert run.histogram().counts is run.viewer.sessions[neutron].histogram.counts
    with pytest.raises(ValueError, match="unknown backend"):
        pods.make_story_backend("gpu")


def test_pods_merge_in_step_and_pod_order(plan: site.StoryPlan) -> None:
    """Positions and moisture samples enter the maps before the first frame after their step, pod by pod."""
    capsules = plan.inputs.config.capsule_ids
    expected = np.ones((2 * MAX_OFFSET + 1, 2 * MAX_OFFSET + 1))
    histogram = TransmissionHistogram(expected, np.zeros(expected.shape, dtype=np.int64), exposure_s=1.0)

    def finished(step: int, x_m: float) -> pods.FinishedPosition:
        return pods.FinishedPosition(step, step * 10.0, x_m, 0.0, (x_m, 0.0, 0.5), 0.0, histogram)

    sample = pods.MoistureSample(2, 0.0, 0.0, 100.0, 1000.0, 101_325.0, 8.0, 1.0)
    tracks = [pods.PodTrack(c, frame_steps=[0, 5, 9], frames=[None, None, None]) for c in capsules]
    tracks[1].finished.append(finished(3, 1.0))
    tracks[0].finished += [finished(3, 0.0), finished(7, 2.0)]
    tracks[-1].moisture.append(sample)
    merge = record.PodMerge(plan, tracks)
    merge.advance(0)
    assert merge.positions == []
    assert merge.moisture.exposure_s.max() == 0.0
    merge.advance(5)
    assert [(p[1], p[2]) for p in merge.positions] == [(capsules[0], 0.0), (capsules[1], 1.0)]
    assert merge.moisture.exposure_s.max() > 0.0
    merge.advance(9)
    assert [p[2] for p in merge.positions] == [0.0, 1.0, 2.0]
    assert not any(p[4] for p in merge.positions)  # too short for the map
    tracks[1].frame_steps = [0, 4]
    with pytest.raises(RuntimeError, match="frames"):
        record.PodMerge(plan, tracks)


def test_recording_is_deterministic(
    recording: tuple[site.StoryPlan, Path], tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Same inputs ⇒ byte-identical recording, whether the pods run in one process or several (rule 4)."""
    short, first = recording
    second = tmp_path_factory.mktemp("story_again")
    record.record(short, second, workers=2)
    for name in (*server.DATA_FILES, record.HISTOGRAM_FILE):
        if (first / name).exists():
            assert (first / name).read_bytes() == (second / name).read_bytes(), name
