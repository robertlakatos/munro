"""Soil-moisture raster files referenced by ``cosmic:soilMoistureMap`` (spec section 6).

QUESTION(Q16): spec section 6 asks for "a single-band raster of volumetric water content (m³/m³),
aligned to the terrain" but fixes no file format. Until it does, a raster is a NumPy ``.npz`` archive
with these members (no pickled objects):

* ``vwc_m3_m3``: float64 array ``(ny, nx)``; element ``[iy, ix]`` is the cell
  ``x ∈ [x0 + ix·r, x0 + (ix+1)·r)``, ``y ∈ [y0 + iy·r, y0 + (iy+1)·r)``;
* ``origin_m``: float64 ``(2,)``, the lower-left corner ``(x0, y0)`` in the terrain prim's own frame;
* ``resolution_m``: float64 scalar, the cell size ``r``;
* ``metadata_json``: a JSON object as a string with ``format``, ``format_version``, ``provenance`` and
  ``description``.

Files are written uncompressed with fixed zip timestamps, so the same raster always gives the same bytes
(compressed output could differ between zlib builds).
"""

from __future__ import annotations

import io
import json
import math
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import numpy as np
import numpy.typing as npt

FORMAT: Final = "cosmic_soil_moisture_raster"
FORMAT_VERSION: Final = 1
VALUES: Final = "vwc_m3_m3"
ORIGIN: Final = "origin_m"
RESOLUTION: Final = "resolution_m"
METADATA: Final = "metadata_json"
MEMBERS: Final = (VALUES, ORIGIN, RESOLUTION, METADATA)
#: Volumetric water content is a volume fraction.
VWC_MIN_M3_M3: Final = 0.0
VWC_MAX_M3_M3: Final = 1.0
#: Zip entries carry this timestamp (the zip epoch), so writing is deterministic.
ZIP_EPOCH: Final = (1980, 1, 1, 0, 0, 0)
RASTER_DIMENSIONS: Final = 2
XY_DIMENSIONS: Final = 2


class RasterError(ValueError):
    """Raised when a raster file is malformed."""


@dataclass(frozen=True)
class MoistureRaster:
    """A soil-moisture raster in the terrain prim's own frame."""

    vwc_m3_m3: npt.NDArray[np.float64]
    origin_m: tuple[float, float]
    resolution_m: float
    metadata: Mapping[str, object] = field(default_factory=dict)

    @property
    def shape(self) -> tuple[int, int]:
        """Number of cells ``(ny, nx)``."""
        ny, nx = self.vwc_m3_m3.shape
        return int(ny), int(nx)

    @property
    def extent_m(self) -> tuple[float, float, float, float]:
        """``(x_min, y_min, x_max, y_max)`` of the raster."""
        ny, nx = self.shape
        x0, y0 = self.origin_m
        return (x0, y0, x0 + nx * self.resolution_m, y0 + ny * self.resolution_m)

    def value_at(self, x_m: float, y_m: float, default_m3_m3: float) -> float:
        """Return the water content at a point of the terrain frame, or the default outside the raster."""
        x0, y0 = self.origin_m
        ix = math.floor((x_m - x0) / self.resolution_m)
        iy = math.floor((y_m - y0) / self.resolution_m)
        ny, nx = self.shape
        if 0 <= ix < nx and 0 <= iy < ny:
            return float(self.vwc_m3_m3[iy, ix])
        return default_m3_m3

    def problems(self) -> list[str]:
        """Return what makes this raster unusable (empty if it is valid)."""
        found = []
        if self.vwc_m3_m3.ndim != RASTER_DIMENSIONS or self.vwc_m3_m3.size == 0:
            found.append(f"{VALUES} must be a non-empty 2-D array, got shape {self.vwc_m3_m3.shape}")
        elif not np.all(np.isfinite(self.vwc_m3_m3)):
            found.append(f"{VALUES} contains NaN or infinite values")
        elif self.vwc_m3_m3.min() < VWC_MIN_M3_M3 or self.vwc_m3_m3.max() > VWC_MAX_M3_M3:
            found.append(f"{VALUES} must lie in [{VWC_MIN_M3_M3}, {VWC_MAX_M3_M3}] m³/m³")
        if not (math.isfinite(self.resolution_m) and self.resolution_m > 0.0):
            found.append(f"{RESOLUTION} must be positive, got {self.resolution_m}")
        if not all(math.isfinite(value) for value in self.origin_m):
            found.append(f"{ORIGIN} must be finite, got {self.origin_m}")
        if self.metadata.get("format") != FORMAT or self.metadata.get("format_version") != FORMAT_VERSION:
            found.append(f"metadata must name format {FORMAT!r} version {FORMAT_VERSION}")
        return found


def read_raster(path: Path) -> MoistureRaster:
    """Read a raster file.

    Raises:
        RasterError: if the file is not a readable raster archive.
    """
    try:
        with np.load(path, allow_pickle=False) as archive:
            missing = [name for name in MEMBERS if name not in archive.files]
            if missing:
                raise RasterError(f"{path}: missing members {missing}")
            values = np.asarray(archive[VALUES], dtype=np.float64)
            origin = np.asarray(archive[ORIGIN], dtype=np.float64)
            resolution = float(archive[RESOLUTION])
            metadata = json.loads(str(archive[METADATA]))
    except (OSError, ValueError, zipfile.BadZipFile, TypeError) as error:
        if isinstance(error, RasterError):
            raise
        raise RasterError(f"{path}: {error}") from error
    if origin.shape != (XY_DIMENSIONS,):
        raise RasterError(f"{path}: {ORIGIN} must have shape (2,), got {origin.shape}")
    if not isinstance(metadata, dict):
        raise RasterError(f"{path}: {METADATA} must be a JSON object")
    return MoistureRaster(values, (float(origin[0]), float(origin[1])), resolution, metadata)


def _array_bytes(array: npt.NDArray[np.generic]) -> bytes:
    buffer = io.BytesIO()
    np.lib.format.write_array(buffer, np.asarray(array), allow_pickle=False)
    return buffer.getvalue()


def write_raster(path: Path, raster: MoistureRaster) -> None:
    """Write a raster file deterministically (same raster, same bytes, independent of zlib)."""
    metadata = {"format": FORMAT, "format_version": FORMAT_VERSION, **raster.metadata}
    arrays: dict[str, npt.NDArray[np.generic]] = {
        VALUES: np.asarray(raster.vwc_m3_m3, dtype=np.float64),
        ORIGIN: np.asarray(raster.origin_m, dtype=np.float64),
        RESOLUTION: np.asarray(raster.resolution_m, dtype=np.float64),
        METADATA: np.asarray(json.dumps(metadata, sort_keys=True)),
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in MEMBERS:
            info = zipfile.ZipInfo(f"{name}.npy", date_time=ZIP_EPOCH)
            info.compress_type = zipfile.ZIP_STORED
            info.external_attr = 0o644 << 16
            archive.writestr(info, _array_bytes(arrays[name]))
