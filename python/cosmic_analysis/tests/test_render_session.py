"""Heat-map rendering and the per-pod viewer session (T12)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from cosmic_analysis import render
from cosmic_analysis.session import NS_PER_S, PlanarPose, PodSession
from cosmic_analysis.telescope import BOTTOM_PLANE, LAYER_X, LAYER_Y, OFFSETS, TOP_PLANE, Hit


def vertical_event(bar_x: int = 6, bar_y: int = 6) -> list[Hit]:
    return [Hit(plane, layer, bar_x if layer == LAYER_X else bar_y, 10.0) for plane in range(3) for layer in (0, 1)]


def test_hex_and_ramp_ends() -> None:
    assert render.hex_to_rgb("#257de0") == (0x25, 0x7D, 0xE0)
    ends = render.colors(np.array([-1.0, 0.0, 1.0, 2.0]), 0.0, 1.0) * 255
    assert np.allclose(ends[0], render.hex_to_rgb(render.SEQUENTIAL[0]))
    assert np.allclose(ends[1], render.hex_to_rgb(render.SEQUENTIAL[0]))
    assert np.allclose(ends[2], render.hex_to_rgb(render.SEQUENTIAL[-1]))
    assert np.allclose(ends[3], render.hex_to_rgb(render.SEQUENTIAL[-1]))
    # A degenerate scale does not divide by zero.
    assert np.all(np.isfinite(render.colors(np.array([0.5]), 1.0, 1.0)))


def test_auto_scale() -> None:
    values = np.linspace(0.0, 1.0, 101)
    low, high = render.auto_scale(values, np.ones(101, dtype=bool))
    assert low == pytest.approx(0.02)
    assert high == pytest.approx(0.98)
    assert render.auto_scale(values, np.zeros(101, dtype=bool)) == (0.0, 1.0)
    flat = render.auto_scale(np.full(4, 0.9), np.ones(4, dtype=bool))
    assert flat == pytest.approx((0.89, 0.91))


def test_heatmap_orientation_mask_and_colour_bar() -> None:
    values = np.zeros((3, 2))
    values[2, 1] = 1.0  # largest x, largest y: top right of the grid
    valid = np.ones((3, 2), dtype=bool)
    valid[0, 0] = False  # smallest x, smallest y: bottom left
    image = render.heatmap(values, valid, low=0.0, high=1.0, cell_px=4)
    assert image.shape == (2 * 4, (3 + 2) * 4, 3)
    assert image.dtype == np.uint8
    assert tuple(image[0, 2 * 4]) == render.hex_to_rgb(render.SEQUENTIAL[-1])
    assert tuple(image[-1, 0]) == render.hex_to_rgb(render.MASKED)
    assert tuple(image[0, 3 * 4]) == render.hex_to_rgb(render.BACKGROUND)
    assert tuple(image[0, 4 * 4]) == render.hex_to_rgb(render.SEQUENTIAL[-1])  # colour bar: high on top
    assert tuple(image[-1, 4 * 4]) == render.hex_to_rgb(render.SEQUENTIAL[0])


def test_pose_tolerances() -> None:
    pose = PlanarPose(1.0, 2.0, 0.0, 0.0)
    assert not pose.differs(PlanarPose(1.04, 2.0, 0.0, math.radians(1.9)))
    assert pose.differs(PlanarPose(1.06, 2.0, 0.0, 0.0))
    assert pose.differs(PlanarPose(1.0, 2.0, 0.0, math.radians(2.1)))
    # Headings wrap around: 359.5 degrees is 0.5 degrees from 0.
    assert not pose.differs(PlanarPose(1.0, 2.0, 0.0, math.radians(359.5)))


def test_session_restarts_when_the_pod_moves() -> None:
    session = PodSession.create(np.ones((OFFSETS, OFFSETS)))
    assert session.on_pose(PlanarPose(0.0, 0.0, 0.0, 0.0))
    session.on_event(vertical_event())
    session.on_event([Hit(TOP_PLANE, LAYER_X, 3, 1.0)])  # no offset: plane 0 did not fire
    session.on_housekeeping(0, 100.0, 0.5)
    session.on_housekeeping(2 * NS_PER_S, 100.0, 0.7)
    session.on_housekeeping(NS_PER_S, 100.0, 0.7)  # out of order: no exposure added
    assert session.histogram.exposure_s == pytest.approx(200.0)
    assert int(session.histogram.counts.sum()) == 1
    assert session.events == 2
    assert session.events_without_offset == 1
    assert [point.neutron_rate_hz for point in session.trail] == [0.5, 0.7, 0.7]
    summary = session.summary(min_expected=1.0, scale=(0.9, 1.0))
    assert summary["events_in_histogram"] == 1
    assert summary["exposure_s"] == pytest.approx(200.0)
    assert summary["overall_transmission"] == pytest.approx(1.0 / (OFFSETS * OFFSETS * 200.0), rel=1e-3)
    assert not session.on_pose(PlanarPose(0.01, 0.0, 0.0, 0.0))
    assert session.on_pose(PlanarPose(1.0, 0.0, 0.0, 0.0))
    assert session.positions == 2
    assert int(session.histogram.counts.sum()) == 0
    assert session.histogram.exposure_s == 0.0


def test_trail_needs_a_pose() -> None:
    session = PodSession.create(np.ones((OFFSETS, OFFSETS)))
    session.on_housekeeping(0, 1.0, 0.5)
    assert len(session.trail) == 0
    assert math.isnan(session.histogram.overall())
    assert BOTTOM_PLANE == 0
    assert LAYER_Y == 1
