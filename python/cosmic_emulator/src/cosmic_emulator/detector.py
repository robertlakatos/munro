"""Tracker geometry of spec section 4 and the hit model of ``docs/physics_models.md`` section 5.1.

All coordinates are in ``<p>muon_detector_link``: the origin is the centre of the bottom face of the
plane 0 support plate, X forward, Y left, Z up.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_core.channels import (
    BAR_THICKNESS_M,
    BAR_WIDTH_M,
    LAYER_MEASURES_X,
    LAYER_MEASURES_Y,
    NUM_BARS,
    NUM_LAYERS,
    NUM_PLANES,
    PLANE_HALF_SIZE_M,
    PLANE_PITCH_M,
    PLANE_SIZE_M,
    SUPPORT_PLATE_THICKNESS_M,
    encode,
)

FloatArray = npt.NDArray[np.float64]

# --- Spec section 4 (geometry constants from cosmic_core.channels) ----------------------------------
PLANES: Final = NUM_PLANES
LAYERS: Final = NUM_LAYERS
BARS: Final = NUM_BARS
SUPPORT_PLATE_M: Final = SUPPORT_PLATE_THICKNESS_M
LAYER_THICKNESS_M: Final = BAR_THICKNESS_M
BAR_PITCH_M: Final = BAR_WIDTH_M
BAR_LENGTH_M: Final = PLANE_SIZE_M
HALF_WIDTH_M: Final = PLANE_HALF_SIZE_M
SUPPORT_MATERIAL: Final = "aluminium"
BAR_MATERIAL: Final = "polystyrene_scintillator"
GAP_MATERIAL: Final = "air"
#: Layer 0 measures X (bars run along Y), layer 1 measures Y (bars run along X).
MEASURED_AXIS: Final = {LAYER_MEASURES_X: 0, LAYER_MEASURES_Y: 1}
M_PER_MM: Final = 1.0e-3
MM_PER_M: Final = 1000.0
PS_PER_S: Final = 1.0e12
#: Speed of light in vacuum, m/s (exact by definition, SI).
SPEED_OF_LIGHT_M_S: Final = 299_792_458.0


def layer_bottom_m(plane: int, layer: int) -> float:
    """Return the bottom z of a scintillator layer (support plate, then layer 0, then layer 1)."""
    return PLANE_PITCH_M * plane + SUPPORT_PLATE_M + LAYER_THICKNESS_M * layer


#: Top face of the top plane: the horizontal plane through which muons are generated (section 2.4).
TOP_FACE_M: Final = layer_bottom_m(PLANES - 1, LAYERS - 1) + LAYER_THICKNESS_M
#: Bottom of the active volume of the top plane (layer 0 of plane 2).
TOP_PLANE_BOTTOM_M: Final = layer_bottom_m(PLANES - 1, 0)


@dataclass(frozen=True, slots=True)
class BarBoxes:
    """Axis-aligned boxes of the 78 bars, indexed by channel id."""

    low_m: FloatArray
    high_m: FloatArray
    plane: npt.NDArray[np.int64]
    layer: npt.NDArray[np.int64]
    bar: npt.NDArray[np.int64]


def bar_boxes() -> BarBoxes:
    """Return the bar boxes of spec section 4 (bar centre at −0.1625 + 0.025 (b + 0.5) m)."""
    count = PLANES * LAYERS * BARS
    low = np.empty((count, 3))
    high = np.empty((count, 3))
    planes, layers, bars = (np.empty(count, dtype=np.int64) for _ in range(3))
    for plane in range(PLANES):
        for layer in range(LAYERS):
            for bar in range(BARS):
                index = encode(plane, layer, bar)
                measured = MEASURED_AXIS[layer]
                along = 1 - measured
                low[index, measured] = -HALF_WIDTH_M + BAR_PITCH_M * bar
                high[index, measured] = low[index, measured] + BAR_PITCH_M
                low[index, along], high[index, along] = -HALF_WIDTH_M, HALF_WIDTH_M
                low[index, 2] = layer_bottom_m(plane, layer)
                high[index, 2] = low[index, 2] + LAYER_THICKNESS_M
                planes[index], layers[index], bars[index] = plane, layer, bar
    return BarBoxes(low, high, planes, layers, bars)


def plane_corners(plane: int) -> FloatArray:
    """Return the 8 corners (tracker frame) of the box around the bars of one plane."""
    boxes = bar_boxes()
    selected = boxes.plane == plane
    low = boxes.low_m[selected].min(axis=0)
    high = boxes.high_m[selected].max(axis=0)
    return np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])


def threshold_stack() -> tuple[tuple[str, float], ...]:
    """Return the vertical material column from the top face down to the bottom plane (section 3.2).

    A muon must cross it to reach plane 0: layers and plate of planes 2 and 1 and the air gaps between
    the planes. The layers of plane 0 itself are not part of the column.
    """
    stack: list[tuple[str, float]] = []
    for plane in range(PLANES - 1, 0, -1):
        stack += [(BAR_MATERIAL, LAYER_THICKNESS_M)] * LAYERS + [(SUPPORT_MATERIAL, SUPPORT_PLATE_M)]
        gap_m = PLANE_PITCH_M * plane - layer_bottom_m(plane - 1, LAYERS - 1) - LAYER_THICKNESS_M
        stack.append((GAP_MATERIAL, gap_m))
    return tuple(stack)


def geometry_hash() -> str:
    """Return a SHA-256 over the tracker geometry constants (table metadata ``geometry_hash``)."""
    description = {
        "planes": PLANES,
        "layers": LAYERS,
        "bars": BARS,
        "plane_pitch_m": PLANE_PITCH_M,
        "support_plate_m": SUPPORT_PLATE_M,
        "layer_thickness_m": LAYER_THICKNESS_M,
        "bar_pitch_m": BAR_PITCH_M,
        "bar_length_m": BAR_LENGTH_M,
        "stack": threshold_stack(),
    }
    return hashlib.sha256(json.dumps(description, sort_keys=True).encode()).hexdigest()


def box_chords(
    origin_m: FloatArray, direction: FloatArray, low_m: FloatArray, high_m: FloatArray
) -> tuple[FloatArray, FloatArray]:
    """Return entry and exit parameters of lines through boxes (slab method).

    Args:
        origin_m: (N, 3) points on the lines.
        direction: (N, 3) unit directions.
        low_m: (M, 3) lower box corners.
        high_m: (M, 3) upper box corners.

    Returns:
        ``(t_in, t_out)``, each (N, M); the line crosses a box where ``t_out > t_in``.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        inverse = 1.0 / direction
        t1 = (low_m[np.newaxis, :, :] - origin_m[:, np.newaxis, :]) * inverse[:, np.newaxis, :]
        t2 = (high_m[np.newaxis, :, :] - origin_m[:, np.newaxis, :]) * inverse[:, np.newaxis, :]
    parallel = direction[:, np.newaxis, :] == 0.0
    inside = (origin_m[:, np.newaxis, :] >= low_m[np.newaxis]) & (origin_m[:, np.newaxis, :] <= high_m[np.newaxis])
    lo = np.where(parallel, np.where(inside, -np.inf, np.inf), np.minimum(t1, t2))
    hi = np.where(parallel, np.where(inside, np.inf, -np.inf), np.maximum(t1, t2))
    return np.max(lo, axis=2), np.min(hi, axis=2)


def bar_path_lengths(origin_m: FloatArray, direction: FloatArray, boxes: BarBoxes) -> tuple[FloatArray, FloatArray]:
    """Return the path length in every bar and the line parameter at the middle of each crossing.

    Returns:
        ``(length_m, t_mid_m)``, each (N, 78); ``length_m`` is 0 where a line misses a bar.
    """
    t_in, t_out = box_chords(origin_m, direction, boxes.low_m, boxes.high_m)
    crossed = t_out > t_in
    length = np.where(crossed, t_out - t_in, 0.0)
    middle = np.where(crossed, 0.5 * (np.where(crossed, t_in, 0.0) + np.where(crossed, t_out, 0.0)), 0.0)
    return length, middle


def in_acceptance(length_m: FloatArray, boxes: BarBoxes) -> npt.NDArray[np.bool_]:
    """Return whether each line crosses at least one bar in every plane (geometric 3-plane coincidence)."""
    crossed = length_m > 0.0
    return np.all([np.any(crossed[:, boxes.plane == plane], axis=1) for plane in range(PLANES)], axis=0)


@dataclass(frozen=True, slots=True)
class HitModel:
    """Parameters of the hit model of section 5.1 (from the detector-response table)."""

    light_yield_pe_per_mm: float
    threshold_pe: float
    time_jitter_ps: float


#: Fired bars of one muon: channel ids, amplitudes (photoelectrons) and time offsets (ps).
Fired = tuple[npt.NDArray[np.int64], npt.NDArray[np.int64], npt.NDArray[np.int64]]


def fire(
    length_m: FloatArray,
    t_mid_m: FloatArray,
    speed_m_s: FloatArray,
    boxes: BarBoxes,
    *,
    model: HitModel,
    rng: np.random.Generator,
) -> list[Fired | None]:
    """Turn the bar crossings of each muon into hits (section 5.1), muon by muon in a fixed order.

    Per muon: Poisson photoelectrons with mean light yield × path length in every crossed bar, a
    threshold, Gaussian time jitter for the bars that fired, and the 3-plane coincidence. ``None``
    marks a muon without a coincidence.
    """
    result: list[Fired | None] = []
    for position in range(len(length_m)):
        crossed = np.flatnonzero(length_m[position] > 0.0)
        amplitudes = rng.poisson(model.light_yield_pe_per_mm * length_m[position, crossed] * MM_PER_M)
        keep = amplitudes >= model.threshold_pe
        fired = crossed[keep]
        jitter = rng.normal(0.0, model.time_jitter_ps, size=len(fired))
        if len(set(boxes.plane[fired].tolist())) < PLANES:
            result.append(None)
            continue
        times_ps = np.rint(t_mid_m[position, fired] / speed_m_s[position] * PS_PER_S + jitter).astype(np.int64)
        result.append((fired.astype(np.int64), amplitudes[keep].astype(np.int64), times_ps))
    return result
