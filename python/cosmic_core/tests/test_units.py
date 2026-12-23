"""Unit conversions (spec section 3)."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_core import units

#: Times up to 1e6 s (11.6 days), where a double in seconds resolves 0.12 ns. Beyond ~4e6 s the
#: spacing of doubles exceeds 0.5 ns, so a float in seconds no longer round-trips; this is why
#: internal times are integer nanoseconds (spec section 3).
times_ns = st.integers(-(10**15), 10**15)


@given(times_ns)
def test_ns_round_trip(time_ns: int) -> None:
    assert units.s_to_ns(units.ns_to_s(time_ns)) == time_ns


def test_s_to_ns() -> None:
    assert units.s_to_ns(1.5) == 1_500_000_000
    assert units.s_to_ns(0.0) == 0
    assert units.s_to_ns(2.5e-9) == 2  # half to even
    assert units.s_to_ns(3.5e-9) == 4
    assert isinstance(units.s_to_ns(1.0), int)


@pytest.mark.parametrize("value", [math.inf, -math.inf, math.nan])
def test_s_to_ns_rejects_non_finite(value: float) -> None:
    with pytest.raises(ValueError, match="must be finite"):
        units.s_to_ns(value)


@given(st.floats(-1e6, 1e6))
def test_angle_round_trip(angle_deg: float) -> None:
    assert math.isclose(units.rad_to_deg(units.deg_to_rad(angle_deg)), angle_deg, rel_tol=1e-12, abs_tol=1e-12)


@given(st.floats(-273.15, 1e4))
def test_temperature_round_trip(temperature_c: float) -> None:
    assert math.isclose(units.kelvin_to_celsius(units.celsius_to_kelvin(temperature_c)), temperature_c, abs_tol=1e-9)


def test_fixed_points() -> None:
    assert units.deg_to_rad(180.0) == math.pi
    assert units.celsius_to_kelvin(0.0) == 273.15
    assert units.celsius_to_kelvin(-273.15) == 0.0
    assert units.g_m3_to_kg_m3(8.0) == 0.008
    assert units.NS_PER_S == 10**9
    assert units.PS_PER_NS == 10**3
