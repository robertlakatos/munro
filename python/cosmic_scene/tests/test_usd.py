"""USD loading and cosmic:* resolution (spec section 6)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
import trimesh
from pxr import Gf, Sdf, UsdGeom, Vt

from cosmic_scene import materials, usd

Builder = Callable[[str], object]


def test_library_defaults_and_overrides(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("defaults")
    builder.mesh("/World/plain", material_id="concrete")
    builder.mesh("/World/dense", material_id="concrete", density_kg_m3=2500.0)
    scene = usd.load_scene(builder.save())
    plain, dense = scene.geometry
    assert plain.material == materials.LIBRARY["concrete"]
    assert dense.material is not None
    assert dense.material.density_kg_m3 == 2500.0
    assert dense.material.radiation_length_m == materials.LIBRARY["concrete"].radiation_length_m
    assert dense.sources[materials.DENSITY] == "/World/dense"


def test_attributes_are_inherited(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("inherit")
    group = builder.xform("/World/building")
    group.CreateAttribute(materials.MATERIAL_ID, Sdf.ValueTypeNames.Token).Set("steel")
    group.CreateAttribute(materials.DENSITY, Sdf.ValueTypeNames.Float).Set(7800.0)
    builder.mesh("/World/building/beam", material_id=None)
    builder.mesh("/World/building/wall", material_id="concrete")
    scene = usd.load_scene(builder.save())
    beam, wall = scene.geometry
    assert beam.material_id == "steel"
    assert beam.material is not None
    assert beam.material.density_kg_m3 == 7800.0
    assert beam.sources[materials.MATERIAL_ID] == "/World/building"
    # Rule 1: each attribute separately; the wall keeps its own id but inherits the density.
    assert wall.material_id == "concrete"
    assert wall.material is not None
    assert wall.material.density_kg_m3 == 7800.0


def test_guide_prims_are_ignored(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("guide")
    builder.mesh("/World/solid")
    reserved = builder.mesh("/World/reserved", material_id=None)
    UsdGeom.Imageable(reserved).CreatePurposeAttr(UsdGeom.Tokens.guide)
    group = builder.xform("/World/guides")
    UsdGeom.Imageable(group).CreatePurposeAttr(UsdGeom.Tokens.guide)
    builder.mesh("/World/guides/child", material_id=None)  # inherits the guide purpose
    scene = usd.load_scene(builder.save())
    assert [prim.path for prim in scene.geometry] == ["/World/solid"]


def test_world_transform(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("transform")
    builder.xform("/World/a", (10.0, 0.0, 0.0))
    rotated = UsdGeom.Xform.Define(builder.stage, "/World/a/b")
    rotated.AddRotateZOp().Set(90.0)
    builder.mesh("/World/a/b/box", trimesh.creation.box((2.0, 1.0, 1.0)))
    scene = usd.load_scene(builder.save())
    [box] = scene.geometry
    low, high = box.vertices_m.min(axis=0), box.vertices_m.max(axis=0)
    assert low == pytest.approx((9.5, -1.0, -0.5), abs=1e-6)
    assert high == pytest.approx((10.5, 1.0, 0.5), abs=1e-6)


def test_time_sampled_pose(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("moving")
    xform = UsdGeom.Xform.Define(builder.stage, "/World/cart")
    op = xform.AddTranslateOp()
    op.Set(Gf.Vec3d(0.0, 0.0, 0.0), 0.0)
    op.Set(Gf.Vec3d(4.0, 0.0, 0.0), 10.0)
    builder.mesh("/World/cart/box")
    path = builder.save()
    at_start = usd.load_scene(path, time_s=0.0).geometry[0].vertices_m.mean(axis=0)
    halfway = usd.load_scene(path, time_s=5.0).geometry[0].vertices_m.mean(axis=0)
    assert at_start == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert halfway == pytest.approx((2.0, 0.0, 0.0), abs=1e-9)


def test_quads_are_triangulated_and_left_handed_flipped(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("quads")
    mesh = UsdGeom.Mesh.Define(builder.stage, "/World/quad")
    mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(0, 0, 0), Gf.Vec3f(1, 0, 0), Gf.Vec3f(1, 1, 0), Gf.Vec3f(0, 1, 0)]))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray([4]))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray([0, 1, 2, 3]))
    mesh.CreateOrientationAttr(UsdGeom.Tokens.leftHanded)
    mesh.GetPrim().CreateAttribute(materials.MATERIAL_ID, Sdf.ValueTypeNames.Token).Set("steel")
    mesh.GetPrim().CreateAttribute(materials.SHELL_THICKNESS, Sdf.ValueTypeNames.Float).Set(0.01)
    scene = usd.load_scene(builder.save())
    [quad] = scene.geometry
    assert quad.faces.tolist() == [[2, 1, 0], [3, 2, 0]]
    assert quad.shell_thickness_m == pytest.approx(0.01)


@pytest.mark.parametrize(
    ("counts", "indices", "problem"),
    [
        ([], [], "no faces"),
        ([2], [0, 1], "fewer than 3"),
        ([3], [0, 1], "do not match"),
        ([3], [0, 1, 7], "out of range"),
    ],
)
def test_broken_topology(make_stage, counts: list[int], indices: list[int], problem: str) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("broken")
    mesh = UsdGeom.Mesh.Define(builder.stage, "/World/bad")
    mesh.CreatePointsAttr(Vt.Vec3fArray([Gf.Vec3f(0, 0, 0), Gf.Vec3f(1, 0, 0), Gf.Vec3f(1, 1, 0)]))
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray(counts))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray(indices))
    scene = usd.load_scene(builder.save())
    [bad] = scene.geometry
    assert bad.mesh_problem is not None
    assert problem in bad.mesh_problem
    assert bad.faces.shape == (0, 3)


def test_hole_indices_are_reported(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("holes")
    prim = builder.mesh("/World/box")
    UsdGeom.Mesh(prim).CreateHoleIndicesAttr(Vt.IntArray([0]))
    [box] = usd.load_scene(builder.save()).geometry
    assert box.mesh_problem == "holeIndices are not supported"


def test_meshes_by_material(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("groups")
    builder.mesh("/World/a", trimesh.creation.box((1, 1, 1)), "concrete")
    builder.mesh("/World/b", trimesh.creation.box((2, 2, 2)), "steel")
    builder.mesh("/World/c", trimesh.creation.box((3, 3, 3)), "concrete")
    builder.mesh("/World/untagged", material_id=None)
    groups = usd.load_scene(builder.save()).meshes_by_material()
    assert [(g.material.material_id, g.prim_paths) for g in groups] == [
        ("concrete", ("/World/a", "/World/c")),
        ("steel", ("/World/b",)),
    ]
    concrete = groups[0]
    assert concrete.vertices_m.shape == (16, 3)
    assert concrete.faces.shape == (24, 3)
    assert concrete.faces.max() == 15
    assert np.abs(concrete.vertices_m[concrete.faces[12:]]).max() == pytest.approx(1.5)


def test_unsupported_geometry_and_terrain(make_stage, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("terrain")
    UsdGeom.Cube.Define(builder.stage, "/World/cube")
    terrain = builder.mesh("/World/ground", trimesh.creation.box((10.0, 6.0, 1.0)), "soil_dry")
    terrain.CreateAttribute(usd.SOIL_MOISTURE_DEFAULT, Sdf.ValueTypeNames.Float).Set(0.2)
    terrain.CreateAttribute(usd.SOIL_MOISTURE_MAP, Sdf.ValueTypeNames.Asset).Set(Sdf.AssetPath("./missing.npz"))
    scene = usd.load_scene(builder.save())
    assert scene.unsupported == (("/World/cube", "Cube"),)
    [ground] = scene.terrains
    assert ground.local_extent_m == pytest.approx((-5.0, -3.0, 5.0, 3.0))
    assert ground.default_m3_m3 == pytest.approx(0.2)
    assert ground.moisture_map == "./missing.npz"
    assert ground.moisture_map_resolved is None
    assert ground.bulk_density_kg_m3 is None


def test_stage_metadata_and_environment(make_stage) -> None:  # type: ignore[no-untyped-def]
    builder = make_stage("metadata")
    scene = usd.load_scene(builder.save())
    assert scene.meters_per_unit == 1.0
    assert scene.up_axis == "Z"
    assert scene.kilograms_per_unit == 1.0
    assert scene.default_prim == "/World"
    assert scene.environment_config == "./cosmic_environment.yaml"
    assert scene.environment_config_resolved == builder.directory / "cosmic_environment.yaml"


def test_unreadable_stage(tmp_path: Path) -> None:
    bad = tmp_path / "bad.usda"
    bad.write_text("this is not usd", encoding="utf-8")
    with pytest.raises(ValueError, match="cannot open USD stage"):
        usd.load_scene(bad)
    with pytest.raises(ValueError, match="cannot open USD stage"):
        usd.load_scene(tmp_path / "missing.usda")


def test_to_world_uses_row_vectors() -> None:
    matrix = np.array(Gf.Matrix4d().SetTranslate(Gf.Vec3d(1.0, 2.0, 3.0)))
    assert usd.to_world(np.zeros((1, 3)), matrix).tolist() == [[1.0, 2.0, 3.0]]
