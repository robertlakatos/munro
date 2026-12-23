"""Pod frame tree (spec section 3)."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from cosmic_core import frames
from cosmic_core.frames import POD_FRAMES

ROW = re.compile(
    r"^\| `(?:<p>)?(?P<frame>\w+)` \| `(?:<p>)?(?P<parent>\w+)` \| (?P<translation>[^|]+) \|", re.MULTILINE
)
#: The spec writes negative numbers with U+2212 MINUS SIGN.
MINUS_SIGN = "\u2212"
NUMBER = re.compile(r"[\u2212-]?[0-9.]+")


def spec_frames(repo_root: Path) -> dict[str, tuple[str, tuple[float, ...] | None]]:
    """Parse the frame table of spec section 3."""
    spec = (repo_root / "docs" / "spec.md").read_text(encoding="utf-8")
    section = spec.split("## 3.", 1)[1].split("## 4.", 1)[0]
    table: dict[str, tuple[str, tuple[float, ...] | None]] = {}
    for row in ROW.finditer(section):
        cell = row["translation"].strip()
        translation = None
        if cell.startswith("("):
            translation = tuple(float(value.replace(MINUS_SIGN, "-")) for value in NUMBER.findall(cell))
        table[row["frame"]] = (row["parent"], translation)
    return table


def test_frame_tree_matches_spec(repo_root: Path) -> None:
    table = spec_frames(repo_root)
    assert set(table) == set(POD_FRAMES)
    for name, definition in POD_FRAMES.items():
        parent, translation = table[name]
        assert definition.parent == parent, name
        assert definition.translation_m == translation, name


def test_frame_names_and_root() -> None:
    assert frames.ROOT_FRAME == "map"
    assert POD_FRAMES[frames.CAPSULE_FOOTPRINT].parent == frames.ROOT_FRAME
    assert POD_FRAMES[frames.CAPSULE_FOOTPRINT].translation_m is None


@pytest.mark.parametrize(
    ("frame", "capsule_id", "expected"),
    [
        ("imu_link", "c01", "c01/imu_link"),
        ("capsule_footprint", "", "capsule_footprint"),
        ("muon_detector_link", "c99", "c99/muon_detector_link"),
    ],
)
def test_prefixed(frame: str, capsule_id: str, expected: str) -> None:
    assert frames.prefixed(frame, capsule_id) == expected


def test_prefixed_rejects_unknown_frames_and_ids() -> None:
    with pytest.raises(ValueError, match="unknown pod frame"):
        frames.prefixed("map", "c01")
    with pytest.raises(ValueError, match="invalid capsule_id"):
        frames.prefixed("imu_link", "c1")


@pytest.mark.parametrize(
    ("frame", "height_m"),
    [("detector_mount", 0.070), ("neutron_detector_link", 0.126), ("muon_detector_link", 0.210)],
)
def test_heights_above_the_foot(frame: str, height_m: float) -> None:
    # Spec sections 3 and 4 state these heights above the foot explicitly.
    x_m, y_m, z_m = frames.translation_m(frame, frames.CAPSULE_FOOTPRINT)
    assert (x_m, y_m) == (0.0, 0.0)
    assert math.isclose(z_m, height_m)


def test_translation_chain() -> None:
    assert frames.translation_m("imu_link", "imu_link") == (0.0, 0.0, 0.0)
    x_m, y_m, z_m = frames.translation_m("imu_link", "detector_mount")
    assert (x_m, y_m) == (-0.14, -0.14)
    assert math.isclose(z_m, 0.135)


def test_translation_errors() -> None:
    with pytest.raises(ValueError, match="unknown pod frame 'map'"):
        frames.translation_m("imu_link", "map")
    with pytest.raises(ValueError, match="unknown pod frame 'nope'"):
        frames.translation_m("nope", "detector_mount")
    with pytest.raises(ValueError, match="is not an ancestor"):
        frames.translation_m("neutron_detector_link", "muon_detector_link")
