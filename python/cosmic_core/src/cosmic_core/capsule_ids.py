"""Capsule identifiers (spec section 3, ADR-0003).

A `capsule_id` matches ``^(c[0-9]{2})?$``: ``c01`` .. ``c99`` (``c00`` included) or the empty string,
which is allowed only for a single pod and reproduces the 0.1.0 names.

Port of ``capsuleIndex`` in ``formal/MunroFormal/Seed.lean``; reproduces ``tests/vectors/seed_streams.json``.
"""

from __future__ import annotations

import re
from typing import Final

#: The pattern of spec section 3. Always used with :func:`re.fullmatch`: with ``re.match`` the ``$``
#: would also accept a trailing newline (``"c01\n"``), which the specification rejects.
CAPSULE_ID_PATTERN: Final = re.compile(r"(c[0-9]{2})?", re.ASCII)

#: Capsule id of the single-pod case.
EMPTY_CAPSULE_ID: Final = ""

#: Number of characters after the ``c`` prefix.
_DIGITS: Final = 2


def is_valid_capsule_id(capsule_id: str) -> bool:
    """Return whether ``capsule_id`` matches ``^(c[0-9]{2})?$``."""
    return CAPSULE_ID_PATTERN.fullmatch(capsule_id) is not None


def capsule_index(capsule_id: str) -> int:
    """Return the capsule index used in the random-stream key.

    Args:
        capsule_id: ``""`` or ``"cNN"``.

    Returns:
        ``0`` for the empty id, ``NN`` for ``cNN``.

    Raises:
        ValueError: if ``capsule_id`` does not match the pattern.
    """
    if not is_valid_capsule_id(capsule_id):
        raise ValueError(f"invalid capsule_id {capsule_id!r}: expected 'c00'..'c99' or ''")
    if capsule_id == EMPTY_CAPSULE_ID:
        return 0
    return int(capsule_id[-_DIGITS:])


def prefix(capsule_id: str) -> str:
    """Return the frame and topic prefix of a capsule: ``"c01/"``, or ``""`` for the empty id.

    Raises:
        ValueError: if ``capsule_id`` does not match the pattern.
    """
    if not is_valid_capsule_id(capsule_id):
        raise ValueError(f"invalid capsule_id {capsule_id!r}: expected 'c00'..'c99' or ''")
    return f"{capsule_id}/" if capsule_id else ""
