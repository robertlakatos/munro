"""The pixel-pair telescope (T12): offsets, the open-sky expectation and its agreement with the emulator."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from cosmic_analysis.telescope import (
    BOTTOM_PLANE,
    LAYER_X,
    LAYER_Y,
    MAX_OFFSET,
    OFFSETS,
    SEPARATION_M,
    TOP_PLANE,
    Hit,
    IntegralFlux,
    TransmissionHistogram,
    offset_index,
    open_sky_rate_hz,
    pixel_offset,
)
from cosmic_emulator import records
from cosmic_emulator.loader import build_emulator, load_inputs
from cosmic_emulator.poses import Pose
from cosmic_emulator.tables import EnergyThresholdTables

NS_PER_S = 1_000_000_000
#: Exposure of the emulator comparison, s (about 2·10⁴ events).
EXPOSURE_S = 4000.0
#: Cells compared with the emulator need this many expected events.
MIN_EXPECTED = 20.0
SIGNIFICANCE = 4.0


@pytest.fixture(scope="module")
def expected(threshold_tables: EnergyThresholdTables) -> np.ndarray:
    return open_sky_rate_hz(threshold_tables, 0.1, 1000.0)


def test_pixel_offset_uses_the_strongest_bar_of_top_and_bottom() -> None:
    hits = [
        Hit(TOP_PLANE, LAYER_X, 8, 20.0),
        Hit(TOP_PLANE, LAYER_X, 9, 5.0),
        Hit(TOP_PLANE, LAYER_Y, 2, 10.0),
        Hit(1, LAYER_X, 0, 99.0),
        Hit(BOTTOM_PLANE, LAYER_X, 3, 10.0),
        Hit(BOTTOM_PLANE, LAYER_Y, 7, 10.0),
    ]
    assert pixel_offset(hits) == (5, -5)
    assert pixel_offset(hits[:-1]) is None
    assert offset_index((-MAX_OFFSET, MAX_OFFSET)) == (0, OFFSETS - 1)
    assert pytest.approx(0.30) == SEPARATION_M


def test_integral_flux() -> None:
    flux = IntegralFlux(0.2, 1000.0)
    total = float(flux.cumulative(1.0)[0])
    above = flux.above(np.array([0.1, 0.2, 5.0, 2000.0, math.inf]), 1.0)
    assert above[0] == pytest.approx(total)
    assert above[1] == pytest.approx(total)
    assert 0.0 < above[2] < total
    assert above[3] == 0.0
    assert above[4] == 0.0
    assert flux.cumulative(1.0) is flux.cumulative(1.0)
    with pytest.raises(ValueError, match="empty energy range"):
        IntegralFlux(10.0, 1.0)


def test_open_sky_expectation_is_symmetric_and_peaks_vertically(expected: np.ndarray) -> None:
    assert expected.shape == (OFFSETS, OFFSETS)
    assert np.all(expected > 0.0)
    assert np.allclose(expected, expected[::-1, :])
    assert np.allclose(expected, expected[:, ::-1])
    assert np.allclose(expected, expected.T)
    peak = np.unravel_index(np.argmax(expected), expected.shape)
    assert (int(peak[0]), int(peak[1])) == offset_index((0, 0))


def test_histogram_transmission() -> None:
    histogram = TransmissionHistogram.empty(np.full((OFFSETS, OFFSETS), 0.01))
    assert math.isnan(histogram.overall())
    histogram.exposure_s = 1000.0
    for _ in range(5):
        histogram.add((0, 0))
    ratio, error, valid = histogram.transmission(min_expected=5.0)
    assert valid.all()
    assert ratio[offset_index((0, 0))] == pytest.approx(0.5)
    assert error[offset_index((0, 0))] == pytest.approx(math.sqrt(5) / 10.0)
    assert ratio[offset_index((1, 0))] == 0.0
    assert not histogram.transmission(min_expected=11.0)[2].any()
    histogram.reset()
    assert histogram.exposure_s == 0.0
    assert int(histogram.counts.sum()) == 0


def test_open_sky_expectation_agrees_with_the_emulator(
    expected: np.ndarray,
    repo_root: Path,
    tables_dir: Path,
) -> None:
    """Open sky: total and per-cell counts of the emulated events against the expectation."""
    inputs = load_inputs(repo_root / "scenes" / "open_sky" / "scene.usda", tables_root=tables_dir)
    emulator = build_emulator(inputs)
    poses = {"c01": Pose((0.0, 0.0, 0.0))}
    emulator.step(0, poses)
    stamp_ns = round(EXPOSURE_S / float(inputs.config.simulation.time_acceleration) * NS_PER_S)
    messages = emulator.step(stamp_ns, poses)
    histogram = TransmissionHistogram.empty(expected)
    histogram.exposure_s = emulator.exposure_ns(stamp_ns) / NS_PER_S
    events = 0
    for message in messages:
        if message.topic != records.topic("c01", records.MUON_EVENTS):
            continue
        assert isinstance(message.record, records.MuonEvent)
        events += 1
        offset = pixel_offset(Hit(h.plane, h.layer, h.bar, h.amplitude_pe) for h in message.record.hits)
        if offset is not None:
            histogram.add(offset)
    counted = int(histogram.counts.sum())
    expected_total = float(expected.sum()) * histogram.exposure_s
    # The expectation ignores scattering and bar thresholds (Q50): a few per cent fewer events are counted.
    assert counted / expected_total == pytest.approx(1.0, abs=0.03)
    assert counted / events > 0.9
    mean = histogram.counts / (expected * histogram.exposure_s)
    cells = expected * histogram.exposure_s >= MIN_EXPECTED
    pulls = (histogram.counts - expected * histogram.exposure_s * counted / expected_total) / np.sqrt(
        expected * histogram.exposure_s
    )
    assert np.max(np.abs(pulls[cells])) < SIGNIFICANCE + 1.0
    chi2_per_cell = float(np.mean(pulls[cells] ** 2))
    assert 0.6 < chi2_per_cell < 1.6, f"chi2 per cell {chi2_per_cell:.2f}; ratios {np.nanmin(mean)}..{np.nanmax(mean)}"
