"""Precomputed tables as versioned HDF5 with provenance metadata (spec section 7, CLAUDE.md section 3).

Three files, named in the environment file:

* ``muon_detector.energy_threshold_table`` (:class:`EnergyThresholdTables`): CSDA range per library
  material from the PDG muon tables (provenance ``reference_data``) and the tracker column a muon must
  cross to reach the bottom plane (``docs/physics_models.md`` section 3.2);
* ``muon_detector.response_table`` (:class:`DetectorResponse`): the detector placeholders of section 5
  (provenance ``own_model``, every value ``needs_measurement``);
* ``neutron.kernel_table`` (:class:`NeutronKernel`): normalised radial weights and R86 on the axes of
  section 4.6 (provenance ``own_model``). The reference backend evaluates the model directly and only
  checks this file's version; the fast backend (T09) interpolates it (QUESTIONS.md Q30).

Every file carries ``format``, ``format_version``, ``provenance``, ``model_version``, ``sources`` (JSON)
and ``geometry_hash`` attributes. Files are written without timestamps, so rebuilding gives the same bytes.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final

import h5py
import numpy as np
import numpy.typing as npt

from cosmic_emulator import MODEL_VERSION, detector, pdg
from cosmic_emulator.models import muon, neutron
from cosmic_scene.materials import LIBRARY

FloatArray = npt.NDArray[np.float64]

FORMAT_VERSION: Final = 1
ENERGY_THRESHOLD_FORMAT: Final = "munro_muon_energy_threshold"
RESPONSE_FORMAT: Final = "munro_muon_response"
KERNEL_FORMAT: Final = "munro_neutron_kernel"
PROVENANCE_VALUES: Final = ("own_model", "reference_data", "cross_check", "measured")
NO_GEOMETRY: Final = "none"
MODEL_DOCUMENT: Final = "docs/physics_models.md"


class TableError(ValueError):
    """A table file is missing, malformed or does not match this software."""


# --- Range tables -----------------------------------------------------------------------------------
@dataclass(frozen=True)
class RangeTable:
    """CSDA range R(T) of one material in kg/m², log-log interpolated (section 3.2)."""

    material_id: str
    kinetic_energy_mev: FloatArray
    csda_range_kg_m2: FloatArray

    def range_at(self, kinetic_energy_mev: FloatArray) -> FloatArray:
        """R(T); raises above the last row (section 3.2)."""
        result = muon.log_log_interp(self.kinetic_energy_mev, self.csda_range_kg_m2, kinetic_energy_mev)
        if np.any(np.isnan(result)):
            raise TableError(f"{self.material_id}: kinetic energy outside 0..{self.kinetic_energy_mev[-1]} MeV")
        return result

    def energy_at(self, range_kg_m2: FloatArray) -> FloatArray:
        """T(R), the exact inverse; raises above the last row."""
        result = muon.log_log_interp(self.csda_range_kg_m2, self.kinetic_energy_mev, range_kg_m2)
        if np.any(np.isnan(result)):
            raise TableError(f"{self.material_id}: range outside 0..{self.csda_range_kg_m2[-1]} kg/m²")
        return result


@dataclass(frozen=True)
class EnergyThresholdTables:
    """Range tables per material and the tracker threshold column."""

    materials: Mapping[str, RangeTable]
    tracker_stack: tuple[tuple[str, float], ...]
    attributes: Mapping[str, str] = field(default_factory=dict)

    def table(self, material_id: str) -> RangeTable:
        """Return the range table of a material.

        Raises:
            TableError: if the material has no table.
        """
        try:
            return self.materials[material_id]
        except KeyError:
            raise TableError(f"no range table for material {material_id!r}") from None


def build_energy_threshold_tables(cache_dir: Path, *, fetch: bool) -> EnergyThresholdTables:
    """Build the range tables of every library material from the (verified) PDG files."""
    tables: dict[str, RangeTable] = {}
    per_material: dict[str, dict[str, object]] = {}
    for material_id, entry in pdg.MATERIAL_FILES.items():
        parsed = pdg.parse(pdg.verified_path(material_id, cache_dir, fetch=fetch))
        if parsed.muon_mass_mev != muon.MUON_MASS_MEV:
            raise TableError(f"{parsed.file_name}: muon mass {parsed.muon_mass_mev} MeV differs from the model")
        scale = parsed.z_over_a / LIBRARY[material_id].z_over_a if entry.z_over_a_scaled else 1.0
        csda = parsed.csda_range_g_cm2 * muon.KG_M2_PER_G_CM2 * scale
        tables[material_id] = RangeTable(material_id, parsed.kinetic_energy_mev, csda)
        per_material[material_id] = {
            "pdg_file": parsed.file_name,
            "sha256": parsed.sha256,
            "proxy": entry.proxy,
            "z_over_a_pdg": parsed.z_over_a,
            "range_scale": scale,
            "estimate": entry.proxy,
        }
    sources = {
        "range": f"PDG {pdg.PDG_EDITION} muon tables (Groom, Mokhov and Striganov 2001), {pdg.PDG_BASE_URL}",
        "proxies": "QUESTIONS.md Q26; range scaled by (Z/A)_proxy/(Z/A)_material where z_over_a_scaled",
        "stack": "spec section 4 tracker geometry",
        "model": f"{MODEL_DOCUMENT} section 3.2",
        "materials": per_material,
    }
    attributes = _attributes(ENERGY_THRESHOLD_FORMAT, "reference_data", sources, detector.geometry_hash())
    return EnergyThresholdTables(MappingProxyType(tables), detector.threshold_stack(), attributes)


# --- Detector response (section 5) ------------------------------------------------------------------
@dataclass(frozen=True)
class DetectorResponse:
    """Placeholders of ``docs/physics_models.md`` section 5; every value is ``needs_measurement``."""

    light_yield_pe_per_mm: float = 2.0
    muon_threshold_pe: float = 2.5
    muon_time_jitter_ps: float = 500.0
    muon_dark_rate_hz: float = 0.0
    neutron_channel0_probability: float = 0.5
    neutron_amplitude_mean_pe: float = 100.0
    neutron_amplitude_sigma_pe: float = 30.0
    neutron_psd_mean: float = 0.6
    neutron_psd_sigma: float = 0.05
    gamma_rate_hz: float = 0.0
    gamma_psd_mean: float = 0.2
    gamma_psd_sigma: float = 0.05
    sipm_bias_v: float = 0.0  # QUESTION(Q31)
    """Not simulated in v0; published as 0.0 (QUESTIONS.md Q31)."""
    attributes: Mapping[str, str] = field(default_factory=dict)

    def parameters(self) -> dict[str, float]:
        """Return the numeric placeholders by name."""
        values = asdict(self)
        values.pop("attributes")
        return {name: float(value) for name, value in values.items()}


def default_response() -> DetectorResponse:
    """Return the section 5 placeholders with their table metadata."""
    sources = {"parameters": f"{MODEL_DOCUMENT} section 5 placeholders", "needs_measurement": "all"}
    attributes = _attributes(RESPONSE_FORMAT, "own_model", sources, detector.geometry_hash())
    return DetectorResponse(attributes=attributes)


# --- Neutron kernel (section 4.6) -------------------------------------------------------------------
#: Grid sizes of the kernel axes: r on [0, 1] m linear, (1, 50] m geometric, (50, 600] m linear.
KERNEL_NEAR_POINTS: Final = 11
KERNEL_MIDDLE_POINTS: Final = 41
KERNEL_FAR_POINTS: Final = 111
KERNEL_HUMIDITY_POINTS: Final = 6
KERNEL_MOISTURE_POINTS: Final = 13
#: Pressure axis: 500-1100 hPa, the range of spec section 7 (50 000-110 000 Pa).
KERNEL_PRESSURE_MIN_HPA: Final = 500.0
KERNEL_PRESSURE_MAX_HPA: Final = 1100.0
KERNEL_PRESSURE_POINTS: Final = 7


@dataclass(frozen=True)
class KernelAxes:
    """Axes of the neutron kernel table."""

    r_m: FloatArray
    humidity_g_m3: FloatArray
    soil_moisture_m3_m3: FloatArray
    pressure_hpa: FloatArray
    height_m: FloatArray


def default_kernel_axes() -> KernelAxes:
    """Return the axes of section 4.6: r 0-600 m, h 0-25 g/m³, θ 0.02-0.50, p 500-1100 hPa, two heights."""
    near = np.linspace(0.0, neutron.BRANCH_NEAR_M, KERNEL_NEAR_POINTS)
    middle = np.geomspace(neutron.BRANCH_NEAR_M, neutron.BRANCH_FAR_M, KERNEL_MIDDLE_POINTS)[1:]
    far = np.linspace(neutron.BRANCH_FAR_M, neutron.R_MAX_M, KERNEL_FAR_POINTS)[1:]
    return KernelAxes(
        r_m=np.concatenate([near, middle, far]),
        humidity_g_m3=np.linspace(neutron.HUMIDITY_MIN_G_M3, neutron.HUMIDITY_MAX_G_M3, KERNEL_HUMIDITY_POINTS),
        soil_moisture_m3_m3=np.linspace(
            neutron.SOIL_MOISTURE_MIN_M3_M3, neutron.SOIL_MOISTURE_MAX_M3_M3, KERNEL_MOISTURE_POINTS
        ),
        pressure_hpa=np.linspace(KERNEL_PRESSURE_MIN_HPA, KERNEL_PRESSURE_MAX_HPA, KERNEL_PRESSURE_POINTS),
        height_m=np.array([neutron.HEIGHT_MIN_M, neutron.HEIGHT_MAX_M]),
    )


@dataclass(frozen=True)
class NeutronKernel:
    """Normalised radial weight w(r) (1/m) and R86 (m) on :class:`KernelAxes`."""

    axes: KernelAxes
    weight_per_m: FloatArray
    """Shape (height, h, θ, p, r)."""
    r86_m: FloatArray
    """Shape (height, h, θ, p)."""
    attributes: Mapping[str, str] = field(default_factory=dict)


def build_neutron_kernel(axes: KernelAxes, intervals: int) -> NeutronKernel:
    """Evaluate w(r) = W_r/∫₀^600 W_r and R86 on the axes (vegetation height 0; f_h = 1 in v0)."""
    shape = (len(axes.humidity_g_m3), len(axes.soil_moisture_m3_m3), len(axes.pressure_hpa))
    weight = np.empty((*shape, len(axes.r_m)))
    r86 = np.empty(shape)
    for i, h in enumerate(axes.humidity_g_m3):
        for j, theta in enumerate(axes.soil_moisture_m3_m3):
            for k, p in enumerate(axes.pressure_hpa):
                args = (float(h), float(theta), float(p), 0.0)
                total = neutron.cumulative_weight(neutron.R_MAX_M, *args, intervals=intervals)
                weight[i, j, k] = np.asarray(neutron.radial_weight(axes.r_m, *args)) / total
                r86[i, j, k] = neutron.footprint_radius_m(*args, intervals)
    heights = len(axes.height_m)
    sources = {
        "w_r": "Schroen et al. 2017, Eq. 6 and Appendix A, Table A1",
        "r86": "Koehli et al. 2015, Eq. 2, truncated at 600 m",
        "height": "f_h = 1 and footprint independent of height in v0 (QUESTIONS.md Q23)",
        "model": f"{MODEL_DOCUMENT} sections 4.3 and 4.6",
    }
    return NeutronKernel(
        axes,
        np.broadcast_to(weight, (heights, *weight.shape)).copy(),
        np.broadcast_to(r86, (heights, *r86.shape)).copy(),
        _attributes(KERNEL_FORMAT, "own_model", sources, NO_GEOMETRY),
    )


# --- HDF5 I/O ---------------------------------------------------------------------------------------
def _attributes(format_name: str, provenance: str, sources: Mapping[str, Any], geometry: str) -> dict[str, str]:
    return {
        "format": format_name,
        "format_version": str(FORMAT_VERSION),
        "provenance": provenance,
        "model_version": MODEL_VERSION,
        "sources": json.dumps(sources, sort_keys=True),
        "geometry_hash": geometry,
        "generator": "tools/build_tables.py (cosmic_emulator.tables)",
    }


def _write_attributes(target: Any, attributes: Mapping[str, str]) -> None:
    for name in sorted(attributes):
        target.attrs[name] = attributes[name]


def _dataset(group: Any, name: str, data: npt.ArrayLike) -> None:
    group.create_dataset(name, data=np.asarray(data), track_times=False)


def _open_for_write(path: Path) -> Any:
    path.parent.mkdir(parents=True, exist_ok=True)
    return h5py.File(path, "w", track_order=True, libver="earliest")


def write_energy_threshold_tables(path: Path, tables: EnergyThresholdTables) -> None:
    """Write :class:`EnergyThresholdTables` to HDF5."""
    with _open_for_write(path) as handle:
        _write_attributes(handle, tables.attributes)
        materials = handle.create_group("materials", track_order=True)
        for material_id in sorted(tables.materials):
            table = tables.materials[material_id]
            group = materials.create_group(material_id, track_order=True)
            _dataset(group, "kinetic_energy_mev", table.kinetic_energy_mev)
            _dataset(group, "csda_range_kg_m2", table.csda_range_kg_m2)
        tracker = handle.create_group("tracker", track_order=True)
        _dataset(tracker, "material_id", np.array([m for m, _ in tables.tracker_stack], dtype="S"))
        _dataset(tracker, "thickness_m", np.array([t for _, t in tables.tracker_stack]))


def write_response(path: Path, response: DetectorResponse) -> None:
    """Write :class:`DetectorResponse` to HDF5 (one attribute per placeholder)."""
    with _open_for_write(path) as handle:
        _write_attributes(handle, response.attributes)
        group = handle.create_group("parameters", track_order=True)
        for name, value in sorted(response.parameters().items()):
            group.attrs[name] = value
        group.attrs["needs_measurement"] = json.dumps(sorted(response.parameters()))


def write_neutron_kernel(path: Path, kernel: NeutronKernel) -> None:
    """Write :class:`NeutronKernel` to HDF5."""
    with _open_for_write(path) as handle:
        _write_attributes(handle, kernel.attributes)
        axes = handle.create_group("axes", track_order=True)
        for name in ("r_m", "humidity_g_m3", "soil_moisture_m3_m3", "pressure_hpa", "height_m"):
            _dataset(axes, name, getattr(kernel.axes, name))
        _dataset(handle, "weight_per_m", kernel.weight_per_m)
        _dataset(handle, "r86_m", kernel.r86_m)


def _read_attributes(handle: Any, path: Path, expected_format: str) -> dict[str, str]:
    attributes = {str(name): str(value) for name, value in handle.attrs.items()}
    problems = []
    if attributes.get("format") != expected_format:
        problems.append(f"format {attributes.get('format')!r} is not {expected_format!r}")
    if attributes.get("format_version") != str(FORMAT_VERSION):
        problems.append(f"format_version {attributes.get('format_version')!r} is not {FORMAT_VERSION}")
    if attributes.get("model_version") != MODEL_VERSION:
        problems.append(f"model_version {attributes.get('model_version')!r} is not {MODEL_VERSION}")
    if attributes.get("provenance") not in PROVENANCE_VALUES:
        problems.append(f"provenance {attributes.get('provenance')!r} is not one of {PROVENANCE_VALUES}")
    if problems:
        raise TableError(f"{path}: " + "; ".join(problems) + " (rebuild with tools/build_tables.py)")
    return attributes


def _open_for_read(path: Path) -> Any:
    if not path.is_file():
        raise TableError(f"table {path} not found (build it with tools/build_tables.py)")
    try:
        return h5py.File(path, "r")
    except OSError as error:
        raise TableError(f"cannot read table {path}: {error}") from error


def read_energy_threshold_tables(path: Path) -> EnergyThresholdTables:
    """Read and check an energy-threshold table file."""
    with _open_for_read(path) as handle:
        attributes = _read_attributes(handle, path, ENERGY_THRESHOLD_FORMAT)
        if attributes.get("geometry_hash") != detector.geometry_hash():
            raise TableError(f"{path}: tracker geometry hash differs from this software (rebuild the tables)")
        materials = {
            str(name): RangeTable(
                str(name), np.array(group["kinetic_energy_mev"][()]), np.array(group["csda_range_kg_m2"][()])
            )
            for name, group in handle["materials"].items()
        }
        stack = tuple(
            (bytes(m).decode(), float(t))
            for m, t in zip(handle["tracker/material_id"][()], handle["tracker/thickness_m"][()], strict=True)
        )
    return EnergyThresholdTables(MappingProxyType(materials), stack, attributes)


def read_response(path: Path) -> DetectorResponse:
    """Read and check a detector-response table file."""
    with _open_for_read(path) as handle:
        attributes = _read_attributes(handle, path, RESPONSE_FORMAT)
        stored = {str(name): value for name, value in handle["parameters"].attrs.items()}
    names = DetectorResponse().parameters()
    missing = sorted(set(names) - set(stored))
    if missing:
        raise TableError(f"{path}: missing parameters {missing}")
    values = {name: float(stored[name]) for name in names}
    return DetectorResponse(**values, attributes=attributes)


def read_neutron_kernel(path: Path) -> NeutronKernel:
    """Read and check a neutron kernel table file."""
    with _open_for_read(path) as handle:
        attributes = _read_attributes(handle, path, KERNEL_FORMAT)
        axes = KernelAxes(*(np.array(handle["axes"][name][()]) for name in KernelAxes.__dataclass_fields__))
        return NeutronKernel(axes, np.array(handle["weight_per_m"][()]), np.array(handle["r86_m"][()]), attributes)


# --- Building every table ---------------------------------------------------------------------------
ENERGY_THRESHOLD_FILE: Final = "muon_emin_v0.h5"
RESPONSE_FILE: Final = "muon_response_v0.h5"
KERNEL_FILE: Final = "neutron_kernel_v0.h5"
#: Simpson intervals per branch for the kernel table (as the Lean footprint vectors).
KERNEL_INTERVALS: Final = 4000


def build_all(out_dir: Path, cache_dir: Path, *, fetch: bool, kernel: bool = True) -> list[Path]:
    """Build the three tables of the environment file into ``out_dir``; return the written paths."""
    written = [out_dir / ENERGY_THRESHOLD_FILE, out_dir / RESPONSE_FILE]
    write_energy_threshold_tables(written[0], build_energy_threshold_tables(cache_dir, fetch=fetch))
    write_response(written[1], default_response())
    if kernel:
        written.append(out_dir / KERNEL_FILE)
        write_neutron_kernel(written[2], build_neutron_kernel(default_kernel_axes(), KERNEL_INTERVALS))
    return written
