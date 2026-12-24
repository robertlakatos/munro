"""Ray queries: closed meshes, cavities, rays starting inside, open shells, shared edges."""

from __future__ import annotations

import numpy as np
import pytest
import trimesh

from cosmic_emulator import geometry
from cosmic_emulator.geometry import RayScene, make_solid, placed, solid_from_prim
from cosmic_scene.materials import LIBRARY
from cosmic_scene.usd import GeometryPrim

UP = np.array([[0.0, 0.0, 1.0]])


def box_solid(
    size: tuple[float, float, float], centre: tuple[float, float, float], material: str = "concrete"
) -> geometry.Solid:
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(centre)
    return make_solid(
        f"/{material}",
        material,
        density_kg_m3=LIBRARY[material].density_kg_m3,
        radiation_length_m=LIBRARY[material].radiation_length_m,
        shell_thickness_m=None,
        triangles_m=np.asarray(mesh.triangles),
    )


def test_box_is_crossed_between_its_faces() -> None:
    scene = RayScene([box_solid((2.0, 2.0, 0.4), (0.0, 0.0, 3.0))])
    segments = scene.segments(np.array([[0.1, 0.2, 0.0]]), UP)
    assert segments.t_in_m[0, 0] == pytest.approx(2.8)
    assert segments.t_out_m[0, 0] == pytest.approx(3.2)
    assert segments.t_top_m[0] == pytest.approx(3.2)


def test_ray_starting_inside_starts_at_zero() -> None:
    scene = RayScene([box_solid((2.0, 2.0, 2.0), (0.0, 0.0, 0.0))])
    segments = scene.segments(np.array([[0.1, 0.1, 0.0]]), UP)
    assert segments.t_in_m[0, 0] == 0.0
    assert segments.t_out_m[0, 0] == pytest.approx(1.0)


def test_cavity_with_inverted_faces_splits_the_path() -> None:
    outer = trimesh.creation.box(extents=(2.0, 2.0, 1.0))
    inner = trimesh.creation.box(extents=(0.5, 0.5, 0.2))
    inner.invert()
    merged = trimesh.util.concatenate([outer, inner])
    assert isinstance(merged, trimesh.Trimesh)
    solid = make_solid(
        "/slab",
        "concrete",
        density_kg_m3=2300.0,
        radiation_length_m=0.1155,
        shell_thickness_m=None,
        triangles_m=np.asarray(merged.triangles),
    )
    segments = RayScene([solid]).segments(np.array([[0.05, 0.05, -2.0]]), UP)
    lengths = segments.t_out_m - segments.t_in_m
    assert lengths[0].sum() == pytest.approx(0.8)
    assert list(segments.solid[0]) == [0, 0]


def test_open_shell_uses_its_thickness_per_crossing() -> None:
    plane = np.array(
        [[[-1.0, -1.0, 1.0], [1.0, -1.0, 1.0], [1.0, 1.0, 1.0]], [[-1.0, -1.0, 1.0], [1.0, 1.0, 1.0], [-1.0, 1.0, 1.0]]]
    )
    shell = make_solid(
        "/dome",
        "polycarbonate",
        density_kg_m3=1200.0,
        radiation_length_m=0.3455,
        shell_thickness_m=0.004,
        triangles_m=plane,
    )
    direction = np.array([[0.6, 0.0, 0.8]])
    segments = RayScene([shell]).segments(np.array([[0.0, 0.1, 0.0]]), direction)
    assert segments.t_out_m[0, 0] - segments.t_in_m[0, 0] == pytest.approx(0.004 / 0.8)


def test_ray_through_a_shared_edge_counts_once() -> None:
    scene = RayScene([box_solid((2.0, 2.0, 1.0), (0.0, 0.0, 2.0))])
    # The box top and bottom faces are split along a diagonal through the origin.
    segments = scene.segments(np.array([[0.0, 0.0, 0.0]]), UP)
    assert segments.solid.shape[1] == 1
    assert segments.t_out_m[0, 0] - segments.t_in_m[0, 0] == pytest.approx(1.0)


def test_misses_empty_scene_and_first_hit() -> None:
    scene = RayScene([box_solid((1.0, 1.0, 1.0), (5.0, 0.0, 0.0))])
    segments = scene.segments(np.array([[0.0, 0.0, 0.0]]), UP)
    assert segments.solid.shape == (1, 0)
    empty = RayScene([]).segments(np.zeros((2, 3)), np.repeat(UP, 2, axis=0))
    assert empty.solid.shape == (2, 0)
    ground = box_solid((10.0, 10.0, 2.0), (0.0, 0.0, -1.0), "soil_dry")
    hit = RayScene([ground]).first_hit_m(np.array([[0.0, 0.0, 0.3], [20.0, 0.0, 0.3]]), -UP, {"/soil_dry"})
    assert hit[0] == pytest.approx(0.3)
    assert np.isinf(hit[1])


def test_large_solids_are_chunked_and_placement_moves_them() -> None:
    sphere = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
    solid = make_solid(
        "/ball",
        "water",
        density_kg_m3=1000.0,
        radiation_length_m=0.3608,
        shell_thickness_m=None,
        triangles_m=np.asarray(sphere.triangles),
    )
    assert len(solid.chunk_low_m) > 1
    moved = placed(solid, np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 10, 1]], dtype=float), "/moved")
    segments = RayScene([moved]).segments(np.array([[0.0, 0.0, 0.0]]), UP)
    assert segments.t_out_m[0, 0] - segments.t_in_m[0, 0] == pytest.approx(2.0, rel=1e-2)


def test_solid_from_prim_skips_untagged_prims() -> None:
    vertices = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    faces = np.array([[0, 1, 2]])
    untagged = GeometryPrim("/x", None, None, None, vertices, faces)
    assert solid_from_prim(untagged) is None
    tagged = GeometryPrim("/y", "water", LIBRARY["water"], None, vertices, faces)
    solid = solid_from_prim(tagged)
    assert solid is not None
    assert solid.material_id == "water"
