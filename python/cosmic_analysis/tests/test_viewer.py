"""The ROS-free viewer core (T12): expectation from an environment file, frames and neutron trails."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from cosmic_analysis.render import SEQUENTIAL, hex_to_rgb
from cosmic_analysis.session import PlanarPose
from cosmic_analysis.telescope import BOTTOM_PLANE, LAYER_X, LAYER_Y, OFFSETS, TOP_PLANE, Hit
from cosmic_analysis.viewer import DEFAULT_CELL_PX, Viewer, environment_file_of, load_expectation, yaw_rad

NS_PER_S = 1_000_000_000
#: A scene without cosmic:environmentConfig.
BARE_SCENE = """#usda 1.0
(
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Z"
)

def Xform "World"
{
}
"""
VERTICAL = [
    Hit(TOP_PLANE, LAYER_X, 6, 10.0),
    Hit(TOP_PLANE, LAYER_Y, 6, 10.0),
    Hit(BOTTOM_PLANE, LAYER_X, 6, 10.0),
    Hit(BOTTOM_PLANE, LAYER_Y, 6, 10.0),
]


def test_load_expectation_reads_the_environment_file(repo_root: Path, tables_dir: Path) -> None:
    expected = load_expectation(repo_root / "scenes" / "open_sky" / "cosmic_environment.yaml", tables_dir)
    assert expected.shape == (OFFSETS, OFFSETS)
    # Spec section 4: 3-6 Hz of muons through the tracker under open sky.
    assert 3.0 < float(expected.sum()) < 6.0


def test_environment_file_of_a_scene(repo_root: Path, tmp_path: Path) -> None:
    scene = repo_root / "scenes" / "slab_void"
    assert environment_file_of(scene / "scene.usda") == (scene / "cosmic_environment.yaml").resolve()
    bare = tmp_path / "bare.usda"
    bare.write_text(BARE_SCENE)
    with pytest.raises(ValueError, match="names no environment file"):
        environment_file_of(bare)


def test_yaw_of_a_quaternion() -> None:
    assert yaw_rad((0.0, 0.0, 0.0, 1.0)) == 0.0
    half = math.radians(30.0)
    assert yaw_rad((0.0, 0.0, math.sin(half), math.cos(half))) == pytest.approx(math.radians(60.0))


def test_frame_and_trails() -> None:
    viewer = Viewer(["c01", "c02"], np.full((OFFSETS, OFFSETS), 0.01), min_expected=5.0)
    assert viewer.on_pose("c01", PlanarPose(0.0, 0.0, 0.0, 0.0))
    assert not viewer.on_pose("c01", PlanarPose(0.01, 0.0, 0.0, 0.0))
    viewer.on_pose("c02", PlanarPose(1.0, 0.0, 0.0, 0.0))
    viewer.on_housekeeping("c01", 0, 100.0, 40.0)
    viewer.on_housekeeping("c01", 10 * NS_PER_S, 100.0, 60.0)
    viewer.on_housekeeping("c02", 0, 100.0, 50.0)
    for _ in range(7):
        viewer.on_event("c01", VERTICAL)
    viewer.on_event("c01", VERTICAL[:3])

    frame = viewer.frame("c01")
    assert frame.image.shape == (OFFSETS * DEFAULT_CELL_PX, (OFFSETS + 2) * DEFAULT_CELL_PX, 3)
    assert frame.summary["exposure_s"] == pytest.approx(1000.0)
    assert frame.summary["events_in_histogram"] == 7
    assert frame.summary["events_without_offset"] == 1
    assert frame.summary["cells_shown"] == OFFSETS * OFFSETS
    assert frame.summary["overall_transmission"] == pytest.approx(7 / (0.01 * OFFSETS * OFFSETS * 1000.0))

    trails = viewer.trails()
    assert [len(trails[c].points) for c in ("c01", "c02")] == [2, 1]
    lowest, highest = (np.array(hex_to_rgb(color)) / 255.0 for color in (SEQUENTIAL[0], SEQUENTIAL[-1]))
    assert np.allclose(trails["c01"].rgb[0], lowest, atol=0.05)
    assert np.allclose(trails["c01"].rgb[1], highest, atol=0.05)
    assert trails["c02"].rgb.shape == (1, 3)


def test_empty_viewer_renders() -> None:
    viewer = Viewer(["c01"], np.full((OFFSETS, OFFSETS), 0.01))
    frame = viewer.frame("c01")
    assert frame.summary["cells_shown"] == 0
    assert math.isnan(frame.summary["overall_transmission"])
    assert viewer.trails()["c01"].rgb.shape == (0, 3)
