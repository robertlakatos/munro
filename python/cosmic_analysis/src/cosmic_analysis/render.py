"""Heat maps as RGB pixel arrays (no plotting dependency), for the viewer's image topics.

Magnitude uses one sequential hue, light (low) to dark (high), from the viewer's reference palette; cells
without enough data are drawn in the neutral surface grey. A colour bar strip on the right shows the scale
from ``low`` (bottom) to ``high`` (top); the numeric limits travel in the viewer's summary message.
"""

from __future__ import annotations

from typing import Final

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]
RgbImage = npt.NDArray[np.uint8]

#: Sequential blue ramp, light → dark (palette steps 100, 200, 300, 400, 500, 600, 700).
SEQUENTIAL: Final = ("#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e")
MASKED: Final = "#efefef"
BACKGROUND: Final = "#ffffff"
#: Percentiles of the valid values used as the automatic scale.
AUTO_SCALE_PERCENTILES: Final = (2.0, 98.0)
#: Half-width of the scale when every valid value is equal.
FLAT_SCALE_HALF_WIDTH: Final = 0.01
HEX_DIGITS: Final = 16
CHANNEL_MAX: Final = 255


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    """``#rrggbb`` → (r, g, b) in 0..255."""
    value = color.lstrip("#")
    return int(value[0:2], HEX_DIGITS), int(value[2:4], HEX_DIGITS), int(value[4:6], HEX_DIGITS)


_RAMP: Final = np.array([hex_to_rgb(color) for color in SEQUENTIAL], dtype=np.float64)


def colors(values: FloatArray, low: float, high: float) -> FloatArray:
    """RGB in 0..1 of every value on the sequential ramp (clipped to [low, high]; NaN takes the low end)."""
    span = high - low if high > low else 1.0
    finite = np.nan_to_num(np.asarray(values, dtype=np.float64), nan=low)
    t = np.clip((finite - low) / span, 0.0, 1.0) * (len(SEQUENTIAL) - 1)
    lower = np.minimum(np.floor(t).astype(np.int64), len(SEQUENTIAL) - 2)
    fraction = (t - lower)[..., np.newaxis]
    rgb: FloatArray = (_RAMP[lower] * (1.0 - fraction) + _RAMP[lower + 1] * fraction) / CHANNEL_MAX
    return rgb


def auto_scale(values: FloatArray, valid: npt.NDArray[np.bool_]) -> tuple[float, float]:
    """(low, high) from the 2nd and 98th percentile of the valid values; (0, 1) if there are none."""
    chosen = np.asarray(values)[valid]
    chosen = chosen[np.isfinite(chosen)]
    if chosen.size == 0:
        return 0.0, 1.0
    low, high = (float(v) for v in np.percentile(chosen, AUTO_SCALE_PERCENTILES))
    if high <= low:
        return low - FLAT_SCALE_HALF_WIDTH, high + FLAT_SCALE_HALF_WIDTH
    return low, high


def heatmap(values: FloatArray, valid: npt.NDArray[np.bool_], *, low: float, high: float, cell_px: int) -> RgbImage:
    """An image of a (nx, ny) grid indexed [x, y]: x to the right, y upwards, plus a colour bar.

    Each cell is ``cell_px`` square; the colour bar is one cell wide, one cell to the right of the grid.
    """
    nx, ny = values.shape
    grid = np.where(valid[..., np.newaxis], colors(values, low, high) * CHANNEL_MAX, hex_to_rgb(MASKED))
    rows = np.transpose(grid, (1, 0, 2))[::-1]  # row 0 is the largest y
    bar = colors(np.linspace(high, low, ny), low, high)[:, np.newaxis, :] * CHANNEL_MAX
    canvas = np.empty((ny, nx + 2, 3))
    canvas[:, :nx] = rows
    canvas[:, nx] = hex_to_rgb(BACKGROUND)
    canvas[:, nx + 1 :] = bar
    image = np.repeat(np.repeat(np.rint(canvas), cell_px, axis=0), cell_px, axis=1)
    result: RgbImage = image.astype(np.uint8)
    return result
