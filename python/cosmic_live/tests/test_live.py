"""The live demo (T13): presets, the run without truth, the Foxglove messages and the command line."""

from __future__ import annotations

import ast
import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from cosmic_analysis import mapping
from cosmic_analysis.mapping import GridSpec, StructureSurvey
from cosmic_emulator.backends import make_backend
from cosmic_emulator.poses import Pose, Trajectory
from cosmic_emulator.scenario import CapsuleScript, Scenario
from cosmic_live import presets
from cosmic_live.cli import Output, find_root, main, play
from cosmic_live.publish import (
    Publisher,
    grid_message,
    json_ready,
    pack_fields,
    raster_grid,
    structures_update,
    transforms,
)
from cosmic_live.run import LiveRun

NS_PER_S = 1_000_000_000


@pytest.fixture(scope="module")
def field_demo(repo_root: Path, tables_dir: Path) -> presets.Demo:
    del tables_dir  # the tables must exist under the repository root
    return presets.field(repo_root)


def test_lawn_mower() -> None:
    trajectory = presets.lawn_mower(10.0, 10.0, 2.0, 0.4)
    assert len(trajectory.poses) == 10  # three lanes and two connectors, start and end of each
    assert trajectory.times_ns[1] == 10 * NS_PER_S  # 20 m at 2 m/s
    assert trajectory.times_ns[2] == round((10 + presets.FIELD_TURN_S) * NS_PER_S)  # turn on the spot
    assert trajectory.poses[0].translation_m == (-10.0, -10.0, 0.4)
    assert trajectory.poses[1].translation_m == trajectory.poses[2].translation_m == (10.0, -10.0, 0.4)
    # Heading +X on the first lane, +Y on the connector, -X on the second lane.
    assert trajectory.poses[1].rotation_xyzw[3] == pytest.approx(1.0)
    assert trajectory.poses[2].rotation_xyzw[2] == pytest.approx(math.sin(math.pi / 4))
    assert abs(trajectory.poses[4].rotation_xyzw[2]) == pytest.approx(1.0)


def test_field_run_maps_moisture_without_truth(field_demo: presets.Demo) -> None:
    run = LiveRun(field_demo, make_backend("reference"))
    assert not any("truth" in topic for topic in run._routes)
    for _ in range(12):
        run.step()
    assert run.moisture is not None
    assert run.moisture.observations >= 10
    theta = run.moisture.moisture_m3_m3()
    start = field_demo.scenario.capsules[run.capsule_ids[0]].trajectory.poses[0].translation_m
    grid = field_demo.moisture_grid
    assert grid is not None
    ix = int((start[0] - grid.origin_x_m) // grid.cell_m)
    iy = int((start[1] - grid.origin_y_m) // grid.cell_m)
    # Spec section 4 / scenes/README.md: the west half of soil_patchy is at 0.10 m³/m³.
    assert 0.0 < theta[ix, iy] < 0.3
    assert run.carrier_xy_m is not None
    assert run.density_map() is None
    assert run.rates[run.capsule_ids[0]].neutron_rate_hz > 0.0
    assert run.time_s() == pytest.approx(12.0)


def test_maps_depend_on_simulation_time_only(field_demo: presets.Demo) -> None:
    """Two runs with the same seed give identical maps, however they are paced or published."""
    maps = []
    for _ in range(2):
        run = LiveRun(field_demo, make_backend("reference"))
        for _ in range(8):
            run.step()
        assert run.moisture is not None
        maps.append((run.moisture.moisture_m3_m3(), run.moisture.confidence()))
    np.testing.assert_array_equal(maps[0][0], maps[1][0])
    np.testing.assert_array_equal(maps[0][1], maps[1][1])


def test_mapping_does_not_import_truth() -> None:
    """CLAUDE.md section 5 rule 8: the mappers use raw records only."""
    tree = ast.parse(Path(mapping.__file__).read_text(encoding="utf-8"))
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            imported += [node.module or ""] + [alias.name for alias in node.names]
    assert imported
    assert not [name for name in imported if "truth" in name.lower()]


def test_a_standing_pod_becomes_a_measurement_position(repo_root: Path, tables_dir: Path) -> None:
    del tables_dir
    base = presets.field(repo_root, time_acceleration=1000.0)
    a, b = (-0.5, 0.0, 0.0), (1.5, 0.0, 0.0)
    identity = (0.0, 0.0, 0.0, 1.0)
    trajectory = Trajectory(
        (0, 6 * NS_PER_S, 6 * NS_PER_S + 1), (Pose(a, identity), Pose(a, identity), Pose(b, identity))
    )
    capsule_id = base.inputs.config.capsule_ids[0]
    demo = dataclasses.replace(
        base,
        name="test",
        scenario=Scenario(NS_PER_S, 8 * NS_PER_S, {capsule_id: CapsuleScript(static=False, trajectory=trajectory)}),
        step_ns=NS_PER_S,
        duration_ns=8 * NS_PER_S,
        density_grid=GridSpec.around((-3.0, 3.0), (-3.0, 3.0), 0.2),
        structure=StructureSurvey((-3.0, -3.0, 2.6), (3.0, 3.0, 3.0)),  # a virtual slab over the field
        moisture_grid=None,
        soil=None,
    )
    run = LiveRun(demo, make_backend("reference"))
    while not run.finished:
        run.step()
    assert run.density is not None
    assert run.density.positions == 1
    values, weight = run.density_map() or (np.zeros(1), np.zeros(1))
    assert np.any(weight > 0.0)
    assert np.all(np.isfinite(values[weight > 0.0]))
    assert run.carrier_xy_m is None  # the pod stood on the ground


def test_messages(field_demo: presets.Demo) -> None:
    values = np.arange(6, dtype=np.float64).reshape(3, 2)  # [ix, iy]: 3 columns, 2 rows
    data, cell_stride = pack_fields({"a": values, "b": -values})
    assert cell_stride == 8
    packed = np.frombuffer(data, dtype=np.float32).reshape(2, 3, 2)  # rows (y), columns (x), fields
    assert packed[1, 2, 0] == values[2, 1]
    assert packed[1, 2, 1] == -values[2, 1]
    grid = GridSpec.around((0.0, 3.0), (0.0, 2.0), 1.0)
    assert b"excess" in grid_message(grid, {"excess": values}, z_m=1.5, time_ns=2 * NS_PER_S).encode()
    assert structures_update(field_demo.inputs.scene).encode() == b""  # soil_patchy has only its terrain
    raster = field_demo.inputs.raster
    assert raster is not None
    assert b"theta_m3_m3" in raster_grid(raster, 0).encode()
    encoded = transforms({"c01": ((1.0, 2.0, 0.0), (0.0, 0.0, 0.0, 1.0))}, (1.0, 2.0, 0.4), 0).encode()
    assert b"c01/capsule_footprint" in encoded
    assert b"carrier" in encoded
    assert json_ready({"a": math.nan, "b": 1.0, "c": "x"}) == {"a": None, "b": 1.0, "c": "x"}


def test_structures_of_the_slab(repo_root: Path) -> None:
    from cosmic_scene.usd import load_scene  # noqa: PLC0415

    encoded = structures_update(load_scene(repo_root / "scenes" / "slab_void" / "scene.usda")).encode()
    assert b"/World/structures/slab" in encoded
    assert b"/World/terrain" not in encoded


def test_play_records_every_topic(field_demo: presets.Demo, tmp_path: Path) -> None:
    import foxglove  # noqa: PLC0415

    run = LiveRun(field_demo, make_backend("reference"))
    path = tmp_path / "run.mcap"
    recording = foxglove.open_mcap(path)
    output = Output(run, Publisher(run.capsule_ids))
    ticks = iter(float(i) for i in range(1000))
    play(
        run,
        output,
        speed=4.0,
        end_ns=5 * NS_PER_S,
        publish_period_s=1.0,
        clock=lambda: next(ticks),
        sleep=lambda _: None,
    )
    recording.close()
    content = path.read_bytes()
    for topic in ("/tf", "/scene/pods", "/maps/moisture", "/maps/neutron_trail", "/sim/truth/soil_moisture"):
        assert topic.encode() in content, topic
    assert b"/pods/c01/transmission" in content
    assert output.status()["moisture_observations"] >= 4


def test_command_line(
    repo_root: Path,
    tables_dir: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del tables_dir
    monkeypatch.delenv("MUNRO_ROOT", raising=False)
    path = tmp_path / "cli.mcap"
    arguments = ["field", "--root", str(repo_root), "--no-server", "--exit", "--duration-s", "3", "--mcap", str(path)]
    assert main([*arguments, "--backend", "reference", "--time-acceleration", "200"]) == 0
    assert "finished" in capsys.readouterr().out
    assert path.stat().st_size > 0
    assert main(["field", "--root", str(tmp_path), "--no-server", "--exit"]) == 1
    assert find_root(repo_root / "python") == repo_root


def test_imaging_preset_plans_a_two_pod_campaign(repo_root: Path, tables_dir: Path) -> None:
    del tables_dir
    demo = presets.imaging(repo_root, time_acceleration=1.0)
    assert demo.name == presets.IMAGING
    assert sorted(demo.scenario.capsules) == ["c01", "c02"]
    assert demo.inputs.config.simulation.time_acceleration == 1.0
    assert demo.density_grid is not None
    assert demo.moisture_grid is None
    # scenes/README.md: the slab spans ±3 m at 2.6-3.0 m; the survey is its outer box.
    assert demo.structure is not None
    assert demo.structure.low_m == pytest.approx((-3.0, -3.0, 2.6))
    assert demo.structure.high_m == pytest.approx((3.0, 3.0, 3.0))
    xs, ys = demo.density_grid.centres()
    # scenes/README.md: the void (centre 0.5, 0.25) lies inside the mapped area.
    assert xs.min() < 0.5 < xs.max()
    assert ys.min() < 0.25 < ys.max()
    assert demo.duration_ns > 0
    run = LiveRun(demo, make_backend("reference"))
    for _ in range(4):
        run.step()
    assert run.time_s() == pytest.approx(4 * presets.IMAGING_STEP_S)


def test_the_imaging_demo_needs_one_structure(field_demo: presets.Demo) -> None:
    with pytest.raises(ValueError, match="overhead structure"):
        presets.structure_survey(field_demo.inputs)
