"""Command-line interface ``cosmic-scene``."""

from __future__ import annotations

from pathlib import Path

import pytest
import trimesh
from pxr import Sdf

from cosmic_scene import cli, materials, scenes


def test_check_scenes(repo_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stage = repo_root / "scenes" / "slab" / "scene.usda"
    assert cli.main(["check", str(stage)]) == cli.EXIT_OK
    assert capsys.readouterr().out == f"{stage}: ok\n"


def test_check_asset_mode(repo_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    stage = repo_root / "assets" / "cosmic_v0" / "cosmic_pod_v0.usda"
    assert cli.main(["check", str(stage)]) == cli.EXIT_INVALID
    assert "missing_environment_file" in capsys.readouterr().out
    assert cli.main(["check", "--asset", str(stage)]) == cli.EXIT_OK


def test_check_reports_warnings_and_errors(make_stage, capsys: pytest.CaptureFixture[str]) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("warn")
    group = builder.xform("/World/group")
    group.CreateAttribute(materials.DENSITY, Sdf.ValueTypeNames.Float).Set(9000.0)
    builder.mesh("/World/group/child", material_id="aluminium")
    warned = builder.save()
    assert cli.main(["check", str(warned)]) == cli.EXIT_OK
    assert "ok with warnings" in capsys.readouterr().out
    other = make_stage("error")
    other.mesh("/World/open", trimesh.Trimesh(vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0]], faces=[[0, 1, 2]]))
    failed = other.save()
    assert cli.main(["check", str(warned), str(failed)]) == cli.EXIT_INVALID
    out = capsys.readouterr().out
    assert f"{failed}: INVALID (1 issue(s))" in out
    assert "error open_mesh_without_thickness /World/open" in out


def test_build_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["build-assets", str(tmp_path / "assets")]) == cli.EXIT_OK
    assert (tmp_path / "assets" / "cosmic_pod_v0.usda").is_file()
    assert cli.main(["build-scenes", str(tmp_path / "scenes")]) == cli.EXIT_OK
    assert (tmp_path / "scenes" / "crowd" / "scene.usda").is_file()
    out = capsys.readouterr().out
    assert "pod mass" in out
    assert f"wrote {len(scenes.SCENES)} scenes" in out


def test_usage_error() -> None:
    with pytest.raises(SystemExit) as caught:
        cli.main([])
    assert caught.value.code == 2
