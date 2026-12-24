"""Material library (spec section 6)."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from cosmic_scene import materials

ROW = re.compile(r"^\| `(?P<id>\w+)` \| (?P<cells>.+) \|$", re.MULTILINE)


def spec_library(repo_root: Path) -> dict[str, tuple[list[float], bool]]:
    """Parse the material library table of spec section 6: id -> (values, any value marked ≈)."""
    spec = (repo_root / "docs" / "spec.md").read_text(encoding="utf-8")
    section = spec.split("**Material library v0**", 1)[1].split("**Terrain attributes", 1)[0]
    table = {}
    for row in ROW.finditer(section):
        cells = [cell.strip() for cell in row["cells"].split("|")]
        values = [float(re.sub(r"[^0-9.]", "", cell.replace("(bulk)", ""))) for cell in cells]
        table[row["id"]] = (values, any("≈" in cell for cell in cells))
    return table


def test_library_matches_spec_table(repo_root: Path) -> None:
    table = spec_library(repo_root)
    assert list(table) == list(materials.LIBRARY)
    for material_id, (values, estimate) in table.items():
        material = materials.LIBRARY[material_id]
        actual = [
            material.density_kg_m3,
            material.radiation_length_m,
            material.z_over_a,
            material.hydrogen_mass_fraction,
        ]
        assert actual == pytest.approx(values, rel=1e-12), material_id
        assert material.estimate == estimate, material_id
        assert material.material_id == material_id


def test_library_lookup() -> None:
    assert materials.library_material("water") is materials.LIBRARY["water"]
    assert materials.library_material("unobtainium") is None


@pytest.mark.parametrize(
    ("attribute", "value", "valid"),
    [
        (materials.DENSITY, 1.0, True),
        (materials.DENSITY, 0.0, False),
        (materials.DENSITY, -1.0, False),
        (materials.DENSITY, math.inf, False),
        (materials.RADIATION_LENGTH, math.nan, False),
        (materials.Z_OVER_A, 0.99212, True),
        (materials.Z_OVER_A, 1.0, True),
        (materials.Z_OVER_A, 1.01, False),
        (materials.Z_OVER_A, 0.0, False),
        (materials.HYDROGEN_MASS_FRACTION, 0.0, True),
        (materials.HYDROGEN_MASS_FRACTION, 1.0, True),
        (materials.HYDROGEN_MASS_FRACTION, 1.5, False),
        (materials.HYDROGEN_MASS_FRACTION, -0.1, False),
        (materials.SHELL_THICKNESS, 0.004, True),
        (materials.SHELL_THICKNESS, 0.0, False),
    ],
)
def test_numeric_value_valid(attribute: str, value: float, valid: bool) -> None:
    assert materials.numeric_value_valid(attribute, value) == valid
