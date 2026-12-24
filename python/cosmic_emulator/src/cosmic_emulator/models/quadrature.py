"""Numerical integration and root finding used by the models.

The same composite Simpson rule as ``formal/MunroFormal/Phys/Quadrature.lean``, vectorised; it is a
numerical method, not physics, and needs no source beyond the rule itself.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

#: Simpson weights pattern: 1, 4, 2, 4, ..., 2, 4, 1 (times h/3).
SIMPSON_END_WEIGHT: Final = 1.0
SIMPSON_ODD_WEIGHT: Final = 4.0
SIMPSON_EVEN_WEIGHT: Final = 2.0
SIMPSON_DIVISOR: Final = 3.0
MIN_INTERVALS: Final = 2


def even_intervals(n: int) -> int:
    """Return ``n`` rounded up to an even number of at least 2 (as the Lean ``simpson``)."""
    return max(n, MIN_INTERVALS) if n % 2 == 0 else n + 1


def simpson_nodes(a: float, b: float, n: int) -> tuple[FloatArray, FloatArray]:
    """Return the nodes and weights of the composite Simpson rule on ``[a, b]`` with ``n`` intervals.

    ``sum(weights * f(nodes))`` is the Simpson approximation of the integral of ``f``.
    """
    m = even_intervals(n)
    h = (b - a) / m
    nodes = a + np.arange(m + 1, dtype=np.float64) * h
    weights = np.where(np.arange(m + 1) % 2 == 1, SIMPSON_ODD_WEIGHT, SIMPSON_EVEN_WEIGHT)
    weights[0] = weights[-1] = SIMPSON_END_WEIGHT
    return nodes, weights * h / SIMPSON_DIVISOR


def simpson(f: Callable[[FloatArray], FloatArray], a: float, b: float, n: int) -> float:
    """Composite Simpson rule for a vectorised ``f`` on ``[a, b]`` with ``n`` intervals."""
    nodes, weights = simpson_nodes(a, b, n)
    return float(np.sum(weights * f(nodes)))


def bisect(g: Callable[[float], float], lo: float, hi: float, steps: int) -> float:
    """Root of an increasing ``g`` with ``g(lo) <= 0 <= g(hi)`` after ``steps`` halvings."""
    a, b = lo, hi
    for _ in range(steps):
        mid = 0.5 * (a + b)
        if g(mid) < 0.0:
            a = mid
        else:
            b = mid
    return 0.5 * (a + b)
