"""Capsule identifiers (spec section 3, ADR-0003)."""

from __future__ import annotations

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_core.capsule_ids import CAPSULE_ID_PATTERN, capsule_index, is_valid_capsule_id, prefix

SPEC_PATTERN = re.compile(r"^(c[0-9]{2})?$")


@given(st.integers(0, 99))
def test_cnn_round_trip(index: int) -> None:
    capsule_id = f"c{index:02d}"
    assert is_valid_capsule_id(capsule_id)
    assert capsule_index(capsule_id) == index
    assert prefix(capsule_id) == f"{capsule_id}/"


def test_empty_id() -> None:
    assert is_valid_capsule_id("")
    assert capsule_index("") == 0
    assert prefix("") == ""


@given(st.text(max_size=5))
def test_pattern_agrees_with_the_spec_regex(text: str) -> None:
    # fullmatch must consume the whole string, so "$" cannot stop before a trailing newline.
    assert is_valid_capsule_id(text) == (SPEC_PATTERN.fullmatch(text) is not None)


@pytest.mark.parametrize("capsule_id", ["c1", "c001", "C01", "c0a", "01", "c01\n", " c01", "c\u0660\u0661", "c01/"])
def test_invalid_ids(capsule_id: str) -> None:
    assert not is_valid_capsule_id(capsule_id)
    with pytest.raises(ValueError, match="invalid capsule_id"):
        capsule_index(capsule_id)
    with pytest.raises(ValueError, match="invalid capsule_id"):
        prefix(capsule_id)


def test_pattern_is_ascii_only() -> None:
    # Defence in depth: [0-9] already excludes non-ASCII digits (U+0660, U+0661).
    assert CAPSULE_ID_PATTERN.flags & re.ASCII
