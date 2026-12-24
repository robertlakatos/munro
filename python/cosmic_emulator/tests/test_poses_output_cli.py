"""Pose files, the Parquet recording, the loader and the ``cosmic-emulate`` command."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest

from cosmic_emulator import cli, records
from cosmic_emulator.loader import find_pod_asset, load_inputs, resolve_table
from cosmic_emulator.output import SCHEMA, RunWriter, to_table
from cosmic_emulator.poses import Pose, PoseFileError, Trajectory, poses_at, read_pose_csv
from cosmic_emulator.tables import TableError

HEADER = "time_s,capsule_id,x_m,y_m,z_m,qx,qy,qz,qw\n"
YAW_90 = (0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4))


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_pose_matrices_agree() -> None:
    pose = Pose((1.0, 2.0, 3.0), YAW_90)
    points = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    assert pose.apply(points) == pytest.approx(np.array([[1.0, 3.0, 3.0], [1.0, 2.0, 4.0]]))
    row = pose.row_matrix()
    assert points @ row[:3, :3] + row[3, :3] == pytest.approx(pose.apply(points))
    with pytest.raises(ValueError, match="unit quaternion"):
        Pose((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 2.0)).rotation_matrix()


def test_trajectory_interpolates_and_holds(tmp_path: Path) -> None:
    path = write(
        tmp_path / "p.csv", HEADER + "0,c01,0,0,0,0,0,0,1\n2,c01,2,0,0,0,0,0.7071067811865476,0.7071067811865476\n\n"
    )
    trajectory = read_pose_csv(path)["c01"]
    middle = trajectory.at(1_000_000_000)
    assert middle.translation_m == pytest.approx((1.0, 0.0, 0.0))
    assert np.linalg.norm(middle.rotation_xyzw) == pytest.approx(1.0)
    assert trajectory.at(-5).translation_m == (0.0, 0.0, 0.0)
    assert trajectory.at(10**12).translation_m == (2.0, 0.0, 0.0)
    flipped = Trajectory((0, 10), (Pose((0, 0, 0), (0, 0, 0, 1)), Pose((0, 0, 0), (0, 0, 0, -1))))
    assert flipped.at(5).rotation_xyzw == pytest.approx((0.0, 0.0, 0.0, 1.0))
    assert poses_at({"c01": trajectory}, ["c01"], 0)["c01"] == trajectory.poses[0]
    with pytest.raises(PoseFileError, match="no poses for capsules"):
        poses_at({"c01": trajectory}, ["c01", "c02"], 0)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("a,b\n", "header"),
        (HEADER + "0,c01,0,0\n", "columns"),
        (HEADER + "x,c01,0,0,0,0,0,0,1\n", "could not convert"),
        (HEADER + "0,c01,0,0,0,0,0,0,3\n", "unit quaternion"),
        (HEADER + "1,c01,0,0,0,0,0,0,1\n0,c01,0,0,0,0,0,0,1\n", "increase strictly"),
        (HEADER, "no poses"),
    ],
)
def test_bad_pose_files(tmp_path: Path, text: str, message: str) -> None:
    with pytest.raises(PoseFileError, match=message):
        read_pose_csv(write(tmp_path / "bad.csv", text))


def sample_messages() -> list[records.Message]:
    header = records.Header(5, "c01/muon_detector_link")
    hit = records.MuonHit(1, 0, 0, 1, 12.0, -40)
    return [
        records.Message("/c01/cosmic/muon/events", records.MuonEvent(header, 0, 10, (hit,))),
        records.Message(
            "/c01/cosmic/sim/truth/muon",
            records.MuonTruth(
                records.Header(5, "map"), 0, (0.0, 0.0, -1.0), 3.0, (0.0, 0.0, 0.5), 9.0, True, ("air",), (1.0,)
            ),
        ),
        records.Message(
            "/c01/cosmic/neutron/pulses",
            records.NeutronPulse(records.Header(5, "c01/neutron_detector_link"), 0, 11, 1, 99.0, 0.6),
        ),
        records.Message(
            "/c01/cosmic/sim/truth/neutron", records.NeutronTruth(records.Header(5, "map"), 0.2, 0.1, 150.0)
        ),
        records.Message(
            "/c01/cosmic/housekeeping",
            records.DetectorHousekeeping(
                records.Header(5, "c01/detector_mount"),
                "0.3.0",
                "c01",
                15.0,
                101325.0,
                math.nan,
                8.0,
                0.0,
                100.0,
                5.0,
                0.2,
            ),
        ),
    ]


def test_parquet_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cosmic_emulator.output.ROWS_PER_GROUP", 2)
    messages = sample_messages()
    path = tmp_path / "run.parquet"
    with RunWriter(path) as writer:
        writer.write(messages)
    table = pq.read_table(path)
    assert table.schema.equals(SCHEMA, check_metadata=False)
    rows = table.to_pylist()
    assert [row["topic"] for row in rows] == [m.topic for m in messages]
    assert rows[0]["muon_event"]["hits"][0]["time_offset_ps"] == -40
    assert rows[0]["muon_truth"] is None
    assert rows[1]["muon_truth"]["direction"] == {"x": 0.0, "y": 0.0, "z": -1.0}
    assert rows[4]["housekeeping"]["capsule_id"] == "c01"
    assert to_table(messages).num_rows == len(messages)


def test_loader_resolution(tmp_path: Path, repo_root: Path) -> None:
    config = write(tmp_path / "env.yaml", "")
    write(tmp_path / "here.h5", "")
    (tmp_path / "root" / "tables").mkdir(parents=True)
    write(tmp_path / "root" / "tables" / "there.h5", "")
    assert resolve_table("here.h5", config, tmp_path / "root") == tmp_path / "here.h5"
    assert resolve_table("tables/there.h5", config, tmp_path / "root") == tmp_path / "root" / "tables" / "there.h5"
    assert resolve_table(str(tmp_path / "here.h5"), config, tmp_path) == tmp_path / "here.h5"
    with pytest.raises(TableError, match="found neither"):
        resolve_table("nowhere.h5", config, tmp_path)
    with pytest.raises(TableError, match="not found"):
        resolve_table(str(tmp_path / "nowhere.h5"), config, tmp_path)
    assert find_pod_asset(repo_root / "scenes" / "slab") == repo_root / "assets" / "cosmic_v0" / "cosmic_pod_v0.usda"
    assert find_pod_asset(tmp_path) is None


def test_loader_without_kernel_pod_or_environment(
    tmp_path: Path, repo_root: Path, tables_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    scene = repo_root / "scenes" / "open_sky" / "scene.usda"
    root = tmp_path / "root"
    (root / "tables").mkdir(parents=True)
    for name in ("muon_emin_v0.h5", "muon_response_v0.h5"):
        (root / "tables" / name).write_bytes((tables_dir / "tables" / name).read_bytes())
    inputs = load_inputs(scene, tables_root=root, use_pod_geometry=False)
    assert inputs.pod_prims == ()
    assert "kernel_table" in caplog.text
    copy = tmp_path / "scene.usda"
    copy.write_text(scene.read_text(encoding="utf-8").replace("cosmic:environmentConfig", "other:x"), encoding="utf-8")
    with pytest.raises(ValueError, match="environment file"):
        load_inputs(copy, tables_root=root)
    found = load_inputs(copy, config_path=scene.parent / "cosmic_environment.yaml", tables_root=root)
    assert found.pod_prims == ()
    assert "pod asset" in caplog.text


def test_cli_run_is_deterministic(tmp_path: Path, repo_root: Path, tables_dir: Path) -> None:
    poses = write(
        tmp_path / "poses.csv", HEADER + "0,c01,0,0,0,0,0,0,1\n0,c02,1,0,0,0,0,0,1\n".replace("0,c02", "0.0001,c02")
    )
    poses = write(tmp_path / "poses.csv", HEADER + "0,c01,0,0,0,0,0,0,1\n0,c02,1,0,0,0,0,0,1\n")
    arguments = [
        "--scene",
        str(repo_root / "scenes" / "slab_void" / "scene.usda"),
        "--poses",
        str(poses),
        "--duration-s",
        "1.05",
        "--tables-root",
        str(tables_dir),
        "--log-level",
        "WARNING",
    ]
    assert cli.main([*arguments, "--out", str(tmp_path / "a.parquet")]) == 0
    assert cli.main([*arguments, "--out", str(tmp_path / "b.parquet")]) == 0
    first = (tmp_path / "a.parquet").read_bytes()
    assert first == (tmp_path / "b.parquet").read_bytes()
    rows = pq.read_table(tmp_path / "a.parquet").to_pylist()
    assert rows[-1]["stamp_ns"] == 1_050_000_000
    assert {row["topic"] for row in rows} >= {"/c01/cosmic/muon/events", "/c02/cosmic/muon/events"}


def test_cli_errors(tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    scene = str(repo_root / "scenes" / "open_sky" / "scene.usda")
    poses = str(write(tmp_path / "poses.csv", HEADER + "0,c01,0,0,0,0,0,0,1\n"))
    base = ["--scene", scene, "--poses", poses, "--out", str(tmp_path / "x.parquet")]
    assert cli.main([*base, "--duration-s", "-1"]) == cli.EXIT_USAGE
    assert cli.main([*base, "--duration-s", "1", "--tables-root", str(tmp_path)]) == cli.EXIT_ERROR
    assert "build it with tools/build_tables.py" in capsys.readouterr().err
