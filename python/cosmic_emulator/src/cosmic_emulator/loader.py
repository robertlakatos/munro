"""Assemble an :class:`~cosmic_emulator.emulator.Emulator` from files (used by the CLI and the ROS node).

Table paths of the environment file that are relative are looked up first next to the environment
file, then under ``tables_root`` (QUESTIONS.md Q30). The pod asset is looked up by default as
``assets/cosmic_v0/cosmic_pod_v0.usda`` in the directories above the scene file.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from cosmic_core.config import EnvironmentConfig, load_config
from cosmic_emulator.backends import Backend
from cosmic_emulator.emulator import LOGGER, Emulator, EmulatorTables
from cosmic_emulator.tables import TableError, read_energy_threshold_tables, read_neutron_kernel, read_response
from cosmic_scene.raster import MoistureRaster, read_raster
from cosmic_scene.usd import GeometryPrim, Scene, load_scene

POD_ASSET: Final = Path("assets") / "cosmic_v0" / "cosmic_pod_v0.usda"


@dataclass(frozen=True)
class Inputs:
    """Everything an emulator is built from."""

    config: EnvironmentConfig
    config_path: Path
    scene: Scene
    tables: EmulatorTables
    pod_prims: Sequence[GeometryPrim]
    raster: MoistureRaster | None


def resolve_table(configured: str, config_path: Path, tables_root: Path) -> Path:
    """Return the file of a configured table path.

    Raises:
        TableError: if the file exists in neither place.
    """
    # QUESTION(Q30): relative table paths: next to the environment file, then under tables_root.
    candidate = Path(configured)
    if candidate.is_absolute():
        if candidate.is_file():
            return candidate
        raise TableError(f"table {candidate} not found")
    for base in (config_path.parent, tables_root):
        if (base / candidate).is_file():
            return base / candidate
    raise TableError(
        f"table {configured!r} found neither next to {config_path} nor under {tables_root} "
        "(build it with tools/build_tables.py)"
    )


def find_pod_asset(start: Path) -> Path | None:
    """Return the pod asset in a directory at or above ``start``, if any."""
    for directory in (start, *start.parents):
        if (directory / POD_ASSET).is_file():
            return directory / POD_ASSET
    return None


def load_inputs(
    scene_path: Path,
    *,
    config_path: Path | None = None,
    tables_root: Path = Path(),
    pod_asset: Path | None = None,
    use_pod_geometry: bool = True,
) -> Inputs:
    """Load the scene, its environment file, the tables, the pod asset and the moisture raster.

    Raises:
        ValueError: if the scene names no environment file and none is given, or a file is invalid.
        TableError: if a table is missing or does not match this software.
    """
    scene = load_scene(scene_path)
    if config_path is None:
        if scene.environment_config_resolved is None:
            raise ValueError(f"{scene_path} names no environment file (cosmic:environmentConfig); pass one")
        config_path = scene.environment_config_resolved
    config = load_config(config_path)
    tables = EmulatorTables(
        read_energy_threshold_tables(
            resolve_table(config.muon_detector.energy_threshold_table, config_path, tables_root)
        ),
        read_response(resolve_table(config.muon_detector.response_table, config_path, tables_root)),
    )
    try:
        read_neutron_kernel(resolve_table(config.neutron.kernel_table, config_path, tables_root))
    except TableError as error:
        LOGGER.warning("neutron.kernel_table: %s; the reference backend does not need it (Q30)", error)
    pod_prims: Sequence[GeometryPrim] = ()
    if use_pod_geometry:
        asset = pod_asset or find_pod_asset(scene_path.resolve().parent)
        if asset is None:
            LOGGER.warning("pod asset %s not found above %s; pods are not traced", POD_ASSET, scene_path)
        else:
            pod_prims = load_scene(asset).geometry
    raster = None
    if scene.terrains and scene.terrains[0].moisture_map_resolved is not None:
        raster = read_raster(scene.terrains[0].moisture_map_resolved)
    return Inputs(config, config_path, scene, tables, pod_prims, raster)


def build_emulator(
    inputs: Inputs,
    backend: Backend | None = None,
    *,
    active: Collection[str] | None = None,
    truth: bool = True,
) -> Emulator:
    """Create the emulator from loaded inputs (on the reference backend unless one is given, T09).

    ``active`` and ``truth`` are passed to :class:`Emulator`.
    """
    return Emulator(
        inputs.config,
        inputs.scene,
        inputs.tables,
        pod_prims=inputs.pod_prims,
        raster=inputs.raster,
        backend=backend,
        active=active,
        truth=truth,
    )
