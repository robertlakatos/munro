"""Deterministic random streams (spec section 3, ADR-0006)."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_core import rng

seeds = st.integers(0, 2**32 - 1)
components = st.integers(0, 2**16 - 1)
capsules = st.integers(0, 2**16 - 1)
keys = st.tuples(seeds, components, capsules)

#: Pinned registry. Changing an existing entry changes every recorded stream: append only.
PINNED_COMPONENTS = {
    "muon_source": 0,
    "muon_transport": 1,
    "muon_detector": 2,
    "neutron_counts": 3,
    "neutron_pulse_shape": 4,
    "imu": 5,
    "housekeeping": 6,
}


def test_component_registry_is_append_only() -> None:
    registry = dict(rng.COMPONENTS)
    for name, index in PINNED_COMPONENTS.items():
        assert registry.pop(name) == index, name
    # New components must take the next free indices.
    assert sorted(registry.values()) == list(range(len(PINNED_COMPONENTS), len(rng.COMPONENTS)))
    assert len(set(rng.COMPONENTS.values())) == len(rng.COMPONENTS)


@given(keys, keys)
def test_stream_seeds_are_injective(a: tuple[int, int, int], b: tuple[int, int, int]) -> None:
    if a != b:
        assert rng.stream_seed(*a) != rng.stream_seed(*b)
        assert rng.pack_key(*a) != rng.pack_key(*b)


@given(keys)
def test_pack_key_fields(key: tuple[int, int, int]) -> None:
    seed, component, capsule = key
    packed = rng.pack_key(seed, component, capsule)
    assert 0 <= packed < 2**64
    assert (packed >> 32, (packed >> 16) & 0xFFFF, packed & 0xFFFF) == key


@given(st.integers(0, 2**64 - 1))
def test_mix64_stays_in_64_bits(word: int) -> None:
    assert 0 <= rng.mix64(word) < 2**64


@pytest.mark.parametrize(
    ("seed", "component", "capsule", "name"),
    [(-1, 0, 0, "rng_seed"), (2**32, 0, 0, "rng_seed"), (0, 2**16, 0, "component"), (0, 0, 2**16, "capsule")],
)
def test_pack_key_ranges(seed: int, component: int, capsule: int, name: str) -> None:
    with pytest.raises(ValueError, match=f"^{name} must be in"):
        rng.pack_key(seed, component, capsule)


@pytest.mark.parametrize("value", [True, 1.0, "1"])
def test_pack_key_types(value: object) -> None:
    with pytest.raises(TypeError, match=f"^rng_seed must be an int, got {type(value).__name__}$"):
        rng.pack_key(value, 0, 0)  # type: ignore[arg-type]


def test_named_streams() -> None:
    assert rng.stream_seed_for(7, "imu", "c03") == rng.stream_seed(7, 5, 3)
    assert rng.stream_seed_for(7, "imu", "") == rng.stream_seed(7, 5, 0)
    with pytest.raises(ValueError, match="unknown component 'magic'"):
        rng.stream_seed_for(7, "magic", "c01")
    with pytest.raises(ValueError, match="invalid capsule_id"):
        rng.stream_seed_for(7, "imu", "c1")


@given(seeds, st.sampled_from(sorted(rng.COMPONENTS)), st.integers(0, 99))
def test_generators_are_reproducible(seed: int, component: str, index: int) -> None:
    capsule_id = f"c{index:02d}"
    first = rng.make_generator(seed, component, capsule_id).integers(0, 2**63, size=8)
    second = rng.make_generator(seed, component, capsule_id).integers(0, 2**63, size=8)
    assert np.array_equal(first, second)


def test_generators_differ_between_streams() -> None:
    draws = {
        (component, capsule_id): tuple(rng.make_generator(20261123, component, capsule_id).integers(0, 2**63, size=4))
        for component in rng.COMPONENTS
        for capsule_id in ("", "c01", "c02")
    }
    assert len(set(draws.values())) == len(draws)


def test_generator_does_not_touch_global_state() -> None:
    before = np.random.get_state(legacy=False)["state"]
    rng.make_generator(1, "muon_source", "c01").random(16)
    after = np.random.get_state(legacy=False)["state"]
    assert np.array_equal(before["key"], after["key"])
    assert before["pos"] == after["pos"]
