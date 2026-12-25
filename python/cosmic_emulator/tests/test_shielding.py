"""Shielding of the neutron-producing flux by structures above the soil (physics_models.md §4.8, T15)."""

from __future__ import annotations

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest

from cosmic_emulator import shielding
from cosmic_emulator.emulator import Emulator
from cosmic_emulator.geometry import Solid, make_solid
from cosmic_emulator.loader import Inputs, build_emulator, load_inputs
from cosmic_emulator.poses import Pose

CONCRETE_KG_M3 = 2400.0
CONCRETE_X0_M = 0.1155
#: Quadrature tolerance of S against the analytic slab (16 × 32 directions).
SLAB_TOLERANCE = 0.01
#: Farther than the footprint quadrature (600 m) reaches from the structures.
FAR_M = 1000.0
#: Midpoints of the analytic slab integral.
SLAB_NODES = 200_000

#: The 12 triangles of a unit cube's faces, as corner index triples.
CUBE_FACES = (
    (0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
    (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3),
)  # fmt: skip


def box(path: str, low: tuple[float, float, float], high: tuple[float, float, float]) -> Solid:
    corners = np.array(
        [[(low, high)[i][0], (low, high)[j][1], (low, high)[k][2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    )
    return make_solid(
        path,
        "concrete",
        density_kg_m3=CONCRETE_KG_M3,
        radiation_length_m=CONCRETE_X0_M,
        shell_thickness_m=None,
        triangles_m=corners[np.array(CUBE_FACES)],
    )


def slab_factor(mass_thickness_kg_m2: float) -> float:
    """S under an infinite horizontal slab: with u = sin^(m+1) e, S = ∫₀¹ exp(−X/(Λ u^(1/(m+1)))) du (midpoints)."""
    u = (np.arange(SLAB_NODES) + 0.5) / SLAB_NODES
    sin_e = u ** (1.0 / (shielding.ELEVATION_EXPONENT + 1.0))
    return float(np.mean(np.exp(-mass_thickness_kg_m2 / (shielding.ATTENUATION_LENGTH_KG_M2 * sin_e))))


def test_equal_share_directions() -> None:
    edges = shielding.elevation_inverse_cdf(np.linspace(0.0, 1.0, shielding.ELEVATION_CELLS + 1))
    shares = np.diff(shielding.elevation_cdf(edges))
    assert np.allclose(shares, 1.0 / shielding.ELEVATION_CELLS)
    assert edges[0] == 0.0
    assert edges[-1] == pytest.approx(math.pi / 2)
    sky = shielding.directions()
    assert sky.shape == (shielding.ELEVATION_CELLS * shielding.AZIMUTH_SECTORS, 3)
    assert np.allclose(np.linalg.norm(sky, axis=1), 1.0)
    assert np.all(sky[:, 2] > 0.0)
    # (sin e)^3.3 below the horizon angle e: the share of Balco's skyline.m
    assert float(shielding.elevation_cdf(math.radians(30.0))) == pytest.approx(0.5**3.3)


def test_factor_bounds_and_monotonicity() -> None:
    assert float(shielding.shielding_factor(np.zeros(8))) == 1.0
    thin, thick = shielding.shielding_factor(np.full(8, 100.0)), shielding.shielding_factor(np.full(8, 1000.0))
    assert 0.0 < float(thick) < float(thin) < 1.0


@pytest.mark.parametrize("thickness_m", [0.3, 0.8])
def test_wide_slab_matches_the_analytic_factor(thickness_m: float) -> None:
    slab = box("/slab", (-500.0, -500.0, 6.0), (500.0, 500.0, 6.0 + thickness_m))
    raster = shielding.shielding_raster([slab], ground_z_m=0.0, cell_m=250.0, margin_m=0.0)
    assert raster is not None
    centre = float(raster.at(np.array([0.0]), np.array([0.0]))[0])
    assert centre == pytest.approx(slab_factor(CONCRETE_KG_M3 * thickness_m), abs=SLAB_TOLERANCE)


def test_raster_edges_and_interpolation() -> None:
    deck = box("/deck", (-5.0, -2.0, 4.0), (5.0, 2.0, 4.5))
    raster = shielding.shielding_raster([deck], ground_z_m=0.0)
    assert raster is not None
    under, beside, far = raster.at(np.array([0.0, 0.0, 500.0]), np.array([0.0, 8.0, 0.0]))
    assert under < beside < far == 1.0
    assert shielding.shielding_raster([], ground_z_m=0.0) is None
    with pytest.raises(ValueError, match="ground"):
        shielding.shielding_raster([deck])


@pytest.fixture(scope="module")
def underpass(repo_root: Path, tables_dir: Path) -> Inputs:
    return load_inputs(repo_root / "scenes" / "bridge_underpass" / "scene.usda", tables_root=tables_dir)


def neutron_rate(emulator: Emulator, pose: Pose) -> tuple[float, float]:
    capsule_id = next(iter(emulator.capsules))
    poses = dict.fromkeys(emulator.capsules, pose)
    scene = emulator._ray_scene(poses, {})
    state = emulator._neutron_state(emulator.capsules[capsule_id], pose, scene)
    assert state is not None
    return state.expected_rate_hz, state.shielding


def test_the_bridge_shields_the_soil_beneath(underpass: Inputs) -> None:
    """Under the deck the rate falls by the footprint mean of S; far away the model is unshielded."""
    emulator = build_emulator(underpass)
    under_hz, under_s = neutron_rate(emulator, Pose((0.0, 0.0, 0.0)))
    far_hz, far_s = neutron_rate(emulator, Pose((FAR_M, 0.0, 0.0)))
    assert far_s == 1.0
    assert 0.5 < under_s < 1.0
    assert under_hz < far_hz
    open_terrain = dataclasses.replace(underpass, scene=dataclasses.replace(underpass.scene, geometry=()))
    unshielded = build_emulator(open_terrain)
    assert neutron_rate(unshielded, Pose((0.0, 0.0, 0.0)))[1] == 1.0
