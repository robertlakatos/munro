"""Channel map and bar geometry (spec section 4)."""

from __future__ import annotations

import itertools
import math
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_core import channels
from cosmic_core.channels import BarAddress

planes = st.integers(0, channels.NUM_PLANES - 1)
layers = st.integers(0, channels.NUM_LAYERS - 1)
bars = st.integers(0, channels.NUM_BARS - 1)
channel_ids = st.integers(0, channels.NUM_CHANNELS - 1)


@given(planes, layers, bars)
def test_decode_inverts_encode(plane: int, layer: int, bar: int) -> None:
    assert channels.decode(channels.encode(plane, layer, bar)) == BarAddress(plane, layer, bar)


@given(channel_ids)
def test_encode_inverts_decode(channel_id: int) -> None:
    address = channels.decode(channel_id)
    assert channels.encode(address.plane, address.layer, address.bar) == channel_id


def test_encode_is_a_bijection_onto_the_channel_range() -> None:
    ids = [
        channels.encode(plane, layer, bar)
        for plane in range(channels.NUM_PLANES)
        for layer in range(channels.NUM_LAYERS)
        for bar in range(channels.NUM_BARS)
    ]
    assert sorted(ids) == list(range(channels.NUM_CHANNELS))
    assert channels.NUM_CHANNELS == 78


@given(st.integers().filter(lambda value: not 0 <= value < channels.NUM_CHANNELS))
def test_decode_rejects_out_of_range(channel_id: int) -> None:
    with pytest.raises(ValueError, match=re.escape("channel_id must be in 0..77")):
        channels.decode(channel_id)


@pytest.mark.parametrize(
    ("plane", "layer", "bar", "name"),
    [
        (-1, 0, 0, "plane"),
        (3, 0, 0, "plane"),
        (0, -1, 0, "layer"),
        (0, 2, 0, "layer"),
        (0, 0, -1, "bar"),
        (0, 0, 13, "bar"),
    ],
)
def test_encode_rejects_out_of_range(plane: int, layer: int, bar: int, name: str) -> None:
    with pytest.raises(ValueError, match=f"^{name} must be in"):
        channels.encode(plane, layer, bar)


@pytest.mark.parametrize("value", [True, 1.0, "1", None])
def test_non_int_arguments_are_rejected(value: object) -> None:
    with pytest.raises(TypeError, match=f"^plane must be an int, got {type(value).__name__}$"):
        channels.encode(value, 0, 0)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must be an int"):
        channels.decode(value)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="must be an int"):
        channels.bar_centre_m(value)  # type: ignore[arg-type]


def test_plane_is_thirteen_bars_wide() -> None:
    assert math.isclose(channels.NUM_BARS * channels.BAR_WIDTH_M, channels.PLANE_SIZE_M)


def test_bar_centres_match_spec_formula(repo_root: Path) -> None:
    spec = (repo_root / "docs" / "spec.md").read_text(encoding="utf-8")
    formula = r"centre of bar b in its measured axis is at \u2212([0-9.]+) \+ ([0-9.]+) · \(b \+ 0\.5\) m"
    match = re.search(formula, spec)
    assert match is not None
    offset_m, width_m = float(match.group(1)), float(match.group(2))
    for bar in range(channels.NUM_BARS):
        assert math.isclose(channels.bar_centre_m(bar), -offset_m + width_m * (bar + 0.5), abs_tol=1e-15)


def test_bar_centres_are_symmetric_and_inside_the_plane() -> None:
    centres = [channels.bar_centre_m(bar) for bar in range(channels.NUM_BARS)]
    middle = channels.NUM_BARS // 2
    assert math.isclose(centres[middle], 0.0, abs_tol=1e-15)
    for bar in range(channels.NUM_BARS):
        assert math.isclose(centres[bar], -centres[-1 - bar], abs_tol=1e-15)
    half_bar_m = channels.BAR_WIDTH_M / 2
    assert math.isclose(centres[0] - half_bar_m, -channels.PLANE_HALF_SIZE_M)
    assert math.isclose(centres[-1] + half_bar_m, channels.PLANE_HALF_SIZE_M)
    assert all(b > a for a, b in itertools.pairwise(centres))


def test_bar_centre_rejects_out_of_range() -> None:
    with pytest.raises(ValueError, match=re.escape("bar must be in 0..12")):
        channels.bar_centre_m(channels.NUM_BARS)


def test_layer_centres() -> None:
    # Spec section 4: plane p support plate bottom at 0.15 p, 3 mm plate, then layer 0, then layer 1.
    assert math.isclose(channels.layer_centre_z_m(0, 0), 0.008)
    assert math.isclose(channels.layer_centre_z_m(0, 1), 0.018)
    assert math.isclose(channels.layer_centre_z_m(2, 1), 0.318)
    with pytest.raises(ValueError, match=re.escape("plane must be in 0..2")):
        channels.layer_centre_z_m(3, 0)
    with pytest.raises(ValueError, match=re.escape("layer must be in 0..1")):
        channels.layer_centre_z_m(0, 2)


@given(planes, layers)
def test_layers_are_stacked_upwards(plane: int, layer: int) -> None:
    z_m = channels.layer_centre_z_m(plane, layer)
    plate_bottom_m = channels.PLANE_PITCH_M * plane
    assert plate_bottom_m + channels.SUPPORT_PLATE_THICKNESS_M < z_m < plate_bottom_m + channels.PLANE_PITCH_M
