"""Tracker geometry, the hit model's building blocks and the transport recursion."""

from __future__ import annotations

import numpy as np
import pytest

from cosmic_core.channels import bar_centre_m, decode, layer_centre_z_m
from cosmic_emulator import detector, transport
from cosmic_emulator.geometry import NO_SOLID, Segments, make_solid
from cosmic_emulator.models import muon
from cosmic_emulator.tables import EnergyThresholdTables, TableError

DOWN = np.array([[0.0, 0.0, -1.0]])


def test_bar_boxes_follow_the_channel_map() -> None:
    boxes = detector.bar_boxes()
    for channel in range(78):
        address = decode(channel)
        centre = (boxes.low_m[channel] + boxes.high_m[channel]) / 2
        axis = 0 if address.layer == 0 else 1
        assert centre[axis] == pytest.approx(bar_centre_m(address.bar))
        assert centre[2] == pytest.approx(layer_centre_z_m(address.plane, address.layer))
        assert (boxes.plane[channel], boxes.layer[channel], boxes.bar[channel]) == (
            address.plane,
            address.layer,
            address.bar,
        )


def test_vertical_line_crosses_one_bar_per_layer() -> None:
    boxes = detector.bar_boxes()
    lengths, t_mid = detector.bar_path_lengths(np.array([[0.01, 0.02, detector.TOP_FACE_M]]), DOWN, boxes)
    crossed = np.flatnonzero(lengths[0] > 0)
    assert len(crossed) == 6
    assert lengths[0, crossed] == pytest.approx(0.010)
    assert t_mid[0, crossed].min() == pytest.approx(0.005)
    assert detector.in_acceptance(lengths, boxes)[0]
    outside, _ = detector.bar_path_lengths(np.array([[0.5, 0.0, detector.TOP_FACE_M]]), DOWN, boxes)
    assert not detector.in_acceptance(outside, boxes)[0]


def test_parallel_lines_inside_and_outside_a_box() -> None:
    low, high = np.array([[0.0, 0.0, 0.0]]), np.array([[1.0, 1.0, 1.0]])
    t_in, t_out = detector.box_chords(
        np.array([[0.5, 0.5, 2.0], [2.0, 0.5, 2.0]]), np.repeat(DOWN, 2, axis=0), low, high
    )
    assert t_out[0, 0] - t_in[0, 0] == pytest.approx(1.0)
    assert t_out[1, 0] <= t_in[1, 0]


def test_threshold_stack_is_the_column_down_to_the_bottom_plane() -> None:
    stack = detector.threshold_stack()
    assert sum(thickness for _, thickness in stack) == pytest.approx(detector.TOP_FACE_M - 0.023)
    assert len(detector.geometry_hash()) == 64


def column_for(threshold_tables: EnergyThresholdTables, lengths: list[float], material: str) -> transport.Column:
    solids = [
        make_solid(
            "/s",
            material,
            density_kg_m3=2300.0,
            radiation_length_m=0.1155,
            shell_thickness_m=None,
            triangles_m=np.zeros((1, 3, 3)),
        )
    ]
    t_in = np.array([[1.0]])
    t_out = t_in + np.array([lengths])
    segments = Segments(t_in, t_out, np.zeros((1, 1), dtype=np.int64), np.array([5.0]))
    del threshold_tables
    return transport.build_column(segments, solids)


def test_column_has_air_gaps_up_to_the_top(threshold_tables: EnergyThresholdTables) -> None:
    column = column_for(threshold_tables, [0.4], "concrete")
    assert column.length_m[0] == pytest.approx([1.0, 0.4, 3.6])
    assert column.material_ids[column.material[0, 1]] == "concrete"
    assert column.solid[0, 0] == NO_SOLID
    assert column.opacity_kg_m2[0] == pytest.approx(0.4 * 2300.0 + 4.6 * 1.205)
    assert column.thickness_x0[0] > 0.4 / 0.1155


def test_energy_recursion_is_self_consistent(threshold_tables: EnergyThresholdTables) -> None:
    column = column_for(threshold_tables, [0.4], "concrete")
    threshold = transport.detector_threshold_mev(threshold_tables, np.array([1.0]))
    needed = transport.energy_needed_mev(column, threshold_tables, threshold)
    arrived = transport.arrival(column, threshold_tables, needed)
    assert arrived.kinetic_energy_mev[0] == pytest.approx(threshold[0], rel=1e-9)
    below = transport.arrival(column, threshold_tables, np.array([needed[0] * 0.5]))
    assert below.kinetic_energy_mev[0] == -np.inf
    width = transport.scattering_width_rad(column, arrived)
    assert width[0] > 0.0
    assert transport.scattering_width_rad(column, below)[0] == 0.0


def test_detector_threshold_grows_with_inclination(threshold_tables: EnergyThresholdTables) -> None:
    vertical, inclined = transport.detector_threshold_mev(threshold_tables, np.array([1.0, 0.5]))
    assert 20.0 < vertical < 60.0
    assert inclined > vertical


def test_range_table_refuses_energies_above_its_last_row(threshold_tables: EnergyThresholdTables) -> None:
    table = threshold_tables.table("water")
    with pytest.raises(TableError):
        table.range_at(np.array([2.0e9]))
    with pytest.raises(TableError):
        table.energy_at(np.array([1.0e12]))
    with pytest.raises(TableError):
        threshold_tables.table("unobtainium")


def test_rotation_keeps_unit_length_and_turns_by_the_angle() -> None:
    directions = np.array([[0.0, 0.0, -1.0], [1.0, 0.0, 0.0]])
    turned = transport.rotate_directions(directions, np.array([0.01, 0.0]), np.array([0.0, 0.02]))
    assert np.linalg.norm(turned, axis=1) == pytest.approx([1.0, 1.0])
    angles = np.arccos(np.sum(turned * directions, axis=1))
    assert angles == pytest.approx([0.01, 0.02], rel=1e-3)


def test_highland_mean_equals_constant_momentum_case() -> None:
    p, beta = muon.momentum_beta(1000.0)
    constant = muon.highland_theta0_rad(p, beta, 0.5)
    varying = muon.highland_theta0_varying_rad(1.0 / (beta * p) ** 2, beta, 0.5)
    assert varying == pytest.approx(constant)
