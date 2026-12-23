"""Deterministic random streams (spec section 3, ADR-0006).

Every stream is identified by ``(rng_seed, component, capsule)``:

* ``rng_seed``: ``simulation.rng_seed`` of the environment file, ``0 <= rng_seed < 2**32``;
* ``component``: index of the emulator component in :data:`COMPONENTS` (append-only), ``< 2**16``;
* ``capsule``: the capsule index (``0`` for ``""``, ``NN`` for ``cNN``), ``< 2**16``.

The key is packed as ``rng_seed * 2**32 + component * 2**16 + capsule``. The stream seed is the
first SplitMix64 output for that state, ``mix64(packed + GAMMA)``. ``formal/MunroFormal/Seed.lean``
proves that different keys never get the same stream seed; this module reproduces
``tests/vectors/seed_streams.json`` exactly.

SplitMix64: G. L. Steele Jr., D. Lea, C. H. Flood, "Fast splittable pseudorandom number generators",
OOPSLA 2014, doi:10.1145/2660193.2660195; constants of the reference implementation ``splitmix64.c``
by S. Vigna, https://prng.di.unimi.it/splitmix64.c.

No global random state and no wall-clock time are used (CLAUDE.md section 5, rule 4).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

import numpy as np

from cosmic_core.capsule_ids import capsule_index

SEED_BITS: Final = 32
COMPONENT_BITS: Final = 16
CAPSULE_BITS: Final = 16
WORD_BITS: Final = 64
WORD_MASK: Final = (1 << WORD_BITS) - 1

#: SplitMix64 state increment (golden ratio).
GAMMA: Final = 0x9E3779B97F4A7C15
#: SplitMix64 finaliser multipliers and shifts.
MUL1: Final = 0xBF58476D1CE4E5B9
MUL2: Final = 0x94D049BB133111EB
SHIFT1: Final = 30
SHIFT2: Final = 27
SHIFT3: Final = 31

#: Emulator components with their stream indices. Append-only: an index is never reused or changed,
#: because that would change every recorded event stream. A test pins this table.
COMPONENTS: Final[Mapping[str, int]] = MappingProxyType(
    {
        "muon_source": 0,
        "muon_transport": 1,
        "muon_detector": 2,
        "neutron_counts": 3,
        "neutron_pulse_shape": 4,
        "imu": 5,
        "housekeeping": 6,
    }
)


def mix64(z: int) -> int:
    """Return the SplitMix64 finaliser of a 64-bit word."""
    z = ((z ^ (z >> SHIFT1)) * MUL1) & WORD_MASK
    z = ((z ^ (z >> SHIFT2)) * MUL2) & WORD_MASK
    return z ^ (z >> SHIFT3)


def splitmix64_next(state: int) -> tuple[int, int]:
    """Advance SplitMix64 by one step; return ``(new_state, output)``."""
    next_state = (state + GAMMA) & WORD_MASK
    return next_state, mix64(next_state)


def _check_part(name: str, value: int, bits: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    if not 0 <= value < (1 << bits):
        raise ValueError(f"{name} must be in 0..2**{bits}-1, got {value}")


def pack_key(rng_seed: int, component: int, capsule: int) -> int:
    """Pack a stream key into 64 bits.

    Raises:
        TypeError: if a part is not an ``int``.
        ValueError: if a part is outside its declared range.
    """
    _check_part("rng_seed", rng_seed, SEED_BITS)
    _check_part("component", component, COMPONENT_BITS)
    _check_part("capsule", capsule, CAPSULE_BITS)
    return (rng_seed << (COMPONENT_BITS + CAPSULE_BITS)) | (component << CAPSULE_BITS) | capsule


def stream_seed(rng_seed: int, component: int, capsule: int) -> int:
    """Return the 64-bit seed of the stream with this key (first SplitMix64 output for it)."""
    return splitmix64_next(pack_key(rng_seed, component, capsule))[1]


def component_index(component: str) -> int:
    """Return the stream index of an emulator component.

    Raises:
        ValueError: if the component is not registered in :data:`COMPONENTS`.
    """
    try:
        return COMPONENTS[component]
    except KeyError:
        raise ValueError(f"unknown component {component!r}; registered: {sorted(COMPONENTS)}") from None


def stream_seed_for(rng_seed: int, component: str, capsule_id: str) -> int:
    """Return the stream seed for a named component of a capsule."""
    return stream_seed(rng_seed, component_index(component), capsule_index(capsule_id))


def make_generator(rng_seed: int, component: str, capsule_id: str) -> np.random.Generator:
    """Return a NumPy generator for one stream.

    The generator is PCG64 seeded with the stream seed through NumPy's ``SeedSequence``. NumPy keeps
    bit-generator streams stable across versions; distribution algorithms may change between NumPy
    versions, which is why the software version is part of the determinism contract (spec section 3).
    """
    return np.random.Generator(np.random.PCG64(stream_seed_for(rng_seed, component, capsule_id)))
