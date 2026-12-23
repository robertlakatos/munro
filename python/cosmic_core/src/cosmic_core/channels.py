"""Channel map and bar geometry of the muon tracker (spec section 4).

``channel_id = 26 * plane + 13 * layer + bar``. Port of ``formal/MunroFormal/ChannelMap.lean``, where
``encode`` and ``decode`` are proven mutually inverse; reproduces ``tests/vectors/channel_map.json``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

NUM_PLANES: Final = 3
NUM_LAYERS: Final = 2
NUM_BARS: Final = 13
NUM_CHANNELS: Final = NUM_PLANES * NUM_LAYERS * NUM_BARS
LAYER_STRIDE: Final = NUM_BARS
PLANE_STRIDE: Final = NUM_LAYERS * NUM_BARS

#: Layer 0 measures X (bars run along Y); layer 1 measures Y (bars run along X).
LAYER_MEASURES_X: Final = 0
LAYER_MEASURES_Y: Final = 1

# Geometry of spec section 4, in muon_detector_link.
BAR_WIDTH_M: Final = 0.025
BAR_THICKNESS_M: Final = 0.010
PLANE_SIZE_M: Final = 0.325
PLANE_PITCH_M: Final = 0.15
SUPPORT_PLATE_THICKNESS_M: Final = 0.003
#: Half the plane size; the bar centres of spec section 4 start at ``-PLANE_HALF_SIZE_M``.
PLANE_HALF_SIZE_M: Final = PLANE_SIZE_M / 2


@dataclass(frozen=True, slots=True)
class BarAddress:
    """Plane, layer and bar of one tracker channel."""

    plane: int
    layer: int
    bar: int


def _check_index(name: str, value: int, limit: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    if not 0 <= value < limit:
        raise ValueError(f"{name} must be in 0..{limit - 1}, got {value}")


def encode(plane: int, layer: int, bar: int) -> int:
    """Return the global channel id of a bar.

    Raises:
        TypeError: if an argument is not an ``int``.
        ValueError: if an argument is out of range.
    """
    _check_index("plane", plane, NUM_PLANES)
    _check_index("layer", layer, NUM_LAYERS)
    _check_index("bar", bar, NUM_BARS)
    return PLANE_STRIDE * plane + LAYER_STRIDE * layer + bar


def decode(channel_id: int) -> BarAddress:
    """Return plane, layer and bar of a channel id.

    Raises:
        TypeError: if ``channel_id`` is not an ``int``.
        ValueError: if ``channel_id`` is not in 0..77.
    """
    _check_index("channel_id", channel_id, NUM_CHANNELS)
    return BarAddress(
        plane=channel_id // PLANE_STRIDE,
        layer=channel_id % PLANE_STRIDE // LAYER_STRIDE,
        bar=channel_id % LAYER_STRIDE,
    )


def bar_centre_m(bar: int) -> float:
    """Return the centre of a bar along its measured axis: ``-0.1625 + 0.025 * (bar + 0.5)`` m.

    Raises:
        TypeError: if ``bar`` is not an ``int``.
        ValueError: if ``bar`` is not in 0..12.
    """
    _check_index("bar", bar, NUM_BARS)
    return -PLANE_HALF_SIZE_M + BAR_WIDTH_M * (bar + 0.5)


def layer_centre_z_m(plane: int, layer: int) -> float:
    """Return the z of the centre of a layer in ``muon_detector_link``.

    The plane's support plate starts at ``z = 0.15 * plane``. On top of it lie layer 0 and then
    layer 1, each ``BAR_THICKNESS_M`` thick (spec section 4).

    Raises:
        TypeError: if an argument is not an ``int``.
        ValueError: if an argument is out of range.
    """
    _check_index("plane", plane, NUM_PLANES)
    _check_index("layer", layer, NUM_LAYERS)
    return PLANE_PITCH_M * plane + SUPPORT_PLATE_THICKNESS_M + BAR_THICKNESS_M * (layer + 0.5)
