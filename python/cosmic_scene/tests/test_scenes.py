"""Test scenes in ``scenes/``."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import trimesh

from cosmic_core import config
from cosmic_scene import scenes, usd
from cosmic_scene.raster import read_raster
from cosmic_scene.validate import validate_stage

NAMES = [spec.name for spec in scenes.SCENES]
REQUIRED = {
    "open_sky",
    "slab",
    "slab_void",
    "bridge_underpass",
    "soil_dry",
    "soil_wet",
    "soil_patchy",
    "person_near_detector",
    "crowd",
    "bridge_garage_park",
}


@pytest.fixture(scope="module")
def generated(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Generate all scenes once into a temporary directory."""
    out_dir = tmp_path_factory.mktemp("scenes")
    scenes.write_all(out_dir)
    return out_dir


def test_the_card_scenes_exist() -> None:
    assert set(NAMES) == REQUIRED
    assert len(NAMES) == len(set(NAMES))


def test_scenes_regenerate_byte_identically(generated: Path, repo_root: Path) -> None:
    committed = repo_root / "scenes"
    new_files = sorted(p.relative_to(generated) for p in generated.rglob("*") if p.is_file())
    old_files = sorted(p.relative_to(committed) for p in committed.rglob("*") if p.is_file())
    assert new_files == old_files
    for relative in new_files:
        assert (generated / relative).read_bytes() == (committed / relative).read_bytes(), relative


@pytest.mark.parametrize("name", NAMES)
def test_scene_is_valid(repo_root: Path, name: str) -> None:
    directory = repo_root / "scenes" / name
    assert validate_stage(directory / scenes.SCENE_FILE) == []
    loaded = config.load_config(directory / scenes.ENVIRONMENT_FILE)
    spec = next(s for s in scenes.SCENES if s.name == name)
    assert loaded.capsule_ids == spec.capsules
    assert len(spec.pod_positions_m) == len(spec.capsules)
    assert spec.name in (repo_root / "scenes" / scenes.README_FILE).read_text(encoding="utf-8")


def test_slab_void_cavity(repo_root: Path) -> None:
    scene = usd.load_scene(repo_root / "scenes" / "slab_void" / scenes.SCENE_FILE)
    [slab] = [p for p in scene.geometry if p.path.endswith("/slab")]
    mesh = trimesh.Trimesh(slab.vertices_m, slab.faces)
    slab_volume = float(np.prod(scenes.SLAB_SIZE_M))
    void_volume = float(np.prod(scenes.VOID_SIZE_M))
    assert mesh.volume == pytest.approx(slab_volume - void_volume, rel=1e-6)
    without = usd.load_scene(repo_root / "scenes" / "slab" / scenes.SCENE_FILE)
    [plain] = [p for p in without.geometry if p.path.endswith("/slab")]
    assert trimesh.Trimesh(plain.vertices_m, plain.faces).volume == pytest.approx(slab_volume, rel=1e-6)


@pytest.mark.parametrize(("name", "value"), [("soil_dry", 0.05), ("soil_wet", 0.40)])
def test_uniform_soil_rasters(repo_root: Path, name: str, value: float) -> None:
    raster = read_raster(repo_root / "scenes" / name / scenes.RASTER_FILE)
    assert np.all(raster.vwc_m3_m3 == value)
    half = scenes.SOIL_TERRAIN_SIZE_M / 2
    assert raster.extent_m == (-half, -half, half, half)


def test_patchy_raster(repo_root: Path) -> None:
    raster = read_raster(repo_root / "scenes" / "soil_patchy" / scenes.RASTER_FILE)
    assert raster.value_at(100.0, 0.0, -1.0) == scenes.PATCHY_EAST_M3_M3
    assert raster.value_at(-100.0, 0.0, -1.0) == scenes.PATCHY_BASE_M3_M3
    assert raster.value_at(-80.0, 80.0, -1.0) == scenes.PATCHY_DISC_M3_M3
    assert raster.value_at(50.0, -100.0, -1.0) == scenes.PATCHY_STRIP_M3_M3
    assert len(np.unique(raster.vwc_m3_m3)) == 4
    assert raster.metadata["provenance"] == "synthetic"


def test_people(repo_root: Path) -> None:
    crowd = usd.load_scene(repo_root / "scenes" / "crowd" / scenes.SCENE_FILE)
    people = [p for p in crowd.geometry if "/people/" in p.path]
    assert len(people) == len(scenes.CROWD_RING_RADII_M) * scenes.CROWD_PER_RING
    distances = sorted(float(np.hypot(*p.vertices_m.mean(axis=0)[:2])) for p in people)
    assert distances[0] == pytest.approx(2.0, abs=0.01)
    assert distances[-1] == pytest.approx(8.0, abs=0.01)
    for person in people:
        assert person.material_id == scenes.PERSON_MATERIAL
        assert person.vertices_m[:, 2].min() == pytest.approx(0.0, abs=1e-6)
    near = usd.load_scene(repo_root / "scenes" / "person_near_detector" / scenes.SCENE_FILE)
    [person] = [p for p in near.geometry if "/people/" in p.path]
    assert person.vertices_m.mean(axis=0)[:2] == pytest.approx(scenes.PERSON_NEAR_DETECTOR_M, abs=1e-6)


def test_terrain_top_is_the_ground(repo_root: Path) -> None:
    for name in NAMES:
        scene = usd.load_scene(repo_root / "scenes" / name / scenes.SCENE_FILE)
        [terrain] = scene.terrains
        [ground] = [p for p in scene.geometry if p.path == terrain.path]
        assert ground.vertices_m[:, 2].max() == 0.0
        assert ground.material_id == scenes.TERRAIN_MATERIAL


# --- story site (T14) ----------------------------------------------------------------------------------
def test_story_site_structures_hold_their_cavities(repo_root: Path) -> None:
    scene = usd.load_scene(repo_root / "scenes" / "bridge_garage_park" / scenes.SCENE_FILE)
    boxes = {
        "bridge_deck": (scenes.SITE_BRIDGE_DECK_LOW_M, scenes.SITE_BRIDGE_DECK_HIGH_M),
        "garage_roof": (scenes.SITE_GARAGE_ROOF_LOW_M, scenes.SITE_GARAGE_ROOF_HIGH_M),
    }
    for name, (low, high) in boxes.items():
        [prim] = [p for p in scene.geometry if p.path.endswith("/" + name)]
        outer = float(np.prod(np.subtract(high, low)))
        cavities = sum(float(np.prod(d.size_m)) for d in scenes.SITE_DEFECTS if d.structure == name)
        volume = trimesh.Trimesh(prim.vertices_m, prim.faces).volume
        assert volume == pytest.approx(outer - cavities, rel=1e-5), name
    columns = [p for p in scene.geometry if "/garage_column_" in p.path]
    assert len(columns) == len(scenes.SITE_GARAGE_COLUMNS_X_M) * len(scenes.SITE_GARAGE_COLUMNS_Y_M)


def test_story_site_defect_fillers(repo_root: Path) -> None:
    scene = usd.load_scene(repo_root / "scenes" / "bridge_garage_park" / scenes.SCENE_FILE)
    fillers = {p.path.rsplit("/", 1)[-1]: p for p in scene.geometry if "/defects/" in p.path}
    for defect in scenes.SITE_DEFECTS:
        if defect.fill_material is None:
            assert defect.name not in fillers
            continue
        prim = fillers[defect.name]
        assert prim.material_id == defect.fill_material
        assert prim.material is not None
        if defect.fill_density_kg_m3 is not None:
            assert prim.material.density_kg_m3 == defect.fill_density_kg_m3
        low, high = prim.vertices_m.min(axis=0), prim.vertices_m.max(axis=0)
        assert (high - low) == pytest.approx(defect.size_m, abs=1e-6)
        assert (high + low) / 2 == pytest.approx(defect.centre_m, abs=1e-6)
    # every defect lies inside its structure, some under the bridge and some beside it
    under = [d for d in scenes.SITE_DEFECTS if d.structure == "garage_roof" and abs(d.centre_m[1]) < 5.0]
    beside = [d for d in scenes.SITE_DEFECTS if d.structure == "garage_roof" and abs(d.centre_m[1]) > 5.0]
    assert under
    assert beside


def test_story_site_park_raster(repo_root: Path) -> None:
    raster = read_raster(repo_root / "scenes" / "bridge_garage_park" / scenes.RASTER_FILE)
    values = set(np.unique(raster.vwc_m3_m3).round(6))
    expected = {
        scenes.PARK_BASE_M3_M3,
        scenes.PARK_DRY_M3_M3,
        scenes.PARK_STREAM_M3_M3,
        scenes.PARK_MEADOW_M3_M3,
        scenes.PARK_UNDER_BRIDGE_M3_M3,
    }
    assert values == {round(v, 6) for v in expected}
    assert raster.vwc_m3_m3.shape[0] * raster.resolution_m == scenes.SITE_TERRAIN_SIZE_M
