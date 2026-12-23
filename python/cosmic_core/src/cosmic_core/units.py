"""Unit constants and conversions (spec section 3).

Interfaces use SI units; internal time values are ``int`` nanoseconds. Names carry their unit as a
suffix (CLAUDE.md section 5). Conversion factors are exact by definition (SI brochure, 9th edition,
BIPM 2019); the Celsius offset is the definition of the degree Celsius.
"""

from __future__ import annotations

import math
from typing import Final, NewType

#: Simulation time and exposure time in integer nanoseconds.
Nanoseconds = NewType("Nanoseconds", int)

NS_PER_S: Final = 1_000_000_000
PS_PER_NS: Final = 1_000
#: 0 °C in kelvin (definition of the degree Celsius).
ZERO_CELSIUS_K: Final = 273.15
#: Grams per kilogram.
G_PER_KG: Final = 1_000


def s_to_ns(time_s: float) -> Nanoseconds:
    """Convert seconds to integer nanoseconds, rounding half to even.

    Raises:
        ValueError: if ``time_s`` is not finite.
    """
    if not math.isfinite(time_s):
        raise ValueError(f"time must be finite, got {time_s}")
    return Nanoseconds(round(time_s * NS_PER_S))


def ns_to_s(time_ns: int) -> float:
    """Convert integer nanoseconds to seconds."""
    return time_ns / NS_PER_S


def deg_to_rad(angle_deg: float) -> float:
    """Convert degrees (configuration files only) to radians (all data)."""
    return math.radians(angle_deg)


def rad_to_deg(angle_rad: float) -> float:
    """Convert radians to degrees."""
    return math.degrees(angle_rad)


def celsius_to_kelvin(temperature_c: float) -> float:
    """Convert °C (housekeeping and configuration) to K (physics)."""
    return temperature_c + ZERO_CELSIUS_K


def kelvin_to_celsius(temperature_k: float) -> float:
    """Convert K to °C."""
    return temperature_k - ZERO_CELSIUS_K


def g_m3_to_kg_m3(density_g_m3: float) -> float:
    """Convert g/m³ (absolute humidity in configuration and housekeeping) to kg/m³."""
    return density_g_m3 / G_PER_KG
