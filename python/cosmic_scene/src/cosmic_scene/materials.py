"""Material library v0 (spec section 6).

Density, radiation length X0 and mean Z/A follow the Particle Data Group tables of atomic and nuclear
properties of materials (https://pdg.lbl.gov/2024/AtomicNuclearProperties/), as stated in spec section 6;
the hydrogen mass fraction follows from the same compositions. Entries marked ``estimate`` are written
with "≈" in the spec and are refined with the physics models (T05) and the reference data (T10).

Rule 2 of spec section 6: only ``cosmic:materialId`` is mandatory on geometry; missing numeric attributes
are taken from this library.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final


@dataclass(frozen=True, slots=True)
class Material:
    """Material properties used by the emulator (SI units)."""

    material_id: str
    density_kg_m3: float
    radiation_length_m: float
    z_over_a: float
    hydrogen_mass_fraction: float
    estimate: bool = False


def _entries(*materials: Material) -> Mapping[str, Material]:
    return MappingProxyType({material.material_id: material for material in materials})


#: The material library of spec section 6, in table order.
LIBRARY: Final[Mapping[str, Material]] = _entries(
    Material("air", 1.205, 303.9, 0.4992, 0.0),
    Material("water", 1000.0, 0.3608, 0.5551, 0.1119),
    Material("concrete", 2300.0, 0.1155, 0.5027, 0.0100),
    Material("standard_rock", 2650.0, 0.1002, 0.5000, 0.0),
    Material("soil_dry", 1400.0, 0.19, 0.50, 0.002, estimate=True),
    Material("steel", 7874.0, 0.01757, 0.4656, 0.0),
    Material("aluminium", 2699.0, 0.08897, 0.4818, 0.0),
    Material("lead", 11350.0, 0.005612, 0.3958, 0.0),
    Material("polystyrene_scintillator", 1060.0, 0.4131, 0.5377, 0.0774),
    Material("hdpe", 950.0, 0.4713, 0.5703, 0.1437),
    Material("polycarbonate", 1200.0, 0.3455, 0.5270, 0.0555),
    Material("lif_zns_scintillator", 2600.0, 0.10, 0.48, 0.0, estimate=True),
    Material("lifepo4_battery", 2000.0, 0.12, 0.49, 0.01, estimate=True),
    Material("fr4_pcb", 1850.0, 0.175, 0.52, 0.03, estimate=True),
    Material("rubber", 1100.0, 0.40, 0.55, 0.10, estimate=True),
)

# --- USD attribute names (spec section 6) -----------------------------------------------------------
MATERIAL_ID: Final = "cosmic:materialId"
DENSITY: Final = "cosmic:density_kg_m3"
RADIATION_LENGTH: Final = "cosmic:radiationLength_m"
Z_OVER_A: Final = "cosmic:zOverA"
HYDROGEN_MASS_FRACTION: Final = "cosmic:hydrogenMassFraction"
SHELL_THICKNESS: Final = "cosmic:shellThickness_m"
RESERVED_FOR: Final = "cosmic:reservedFor"

#: The numeric material attributes and the :class:`Material` field each one overrides.
NUMERIC_ATTRIBUTES: Final[Mapping[str, str]] = MappingProxyType(
    {
        DENSITY: "density_kg_m3",
        RADIATION_LENGTH: "radiation_length_m",
        Z_OVER_A: "z_over_a",
        HYDROGEN_MASS_FRACTION: "hydrogen_mass_fraction",
    }
)

# Physical bounds used by the scene validator. Z/A of any material lies in (0, 1] (hydrogen: 0.99212);
# a mass fraction lies in [0, 1]; density, X0 and a shell thickness are positive.
Z_OVER_A_MAX: Final = 1.0
MASS_FRACTION_MAX: Final = 1.0


def library_material(material_id: str) -> Material | None:
    """Return the library entry of ``material_id``, or ``None`` if it is unknown."""
    return LIBRARY.get(material_id)


def numeric_value_valid(attribute: str, value: float) -> bool:
    """Return whether a numeric ``cosmic:*`` attribute value is finite and physically possible."""
    if not math.isfinite(value):
        return False
    if attribute == Z_OVER_A:
        return 0.0 < value <= Z_OVER_A_MAX
    if attribute == HYDROGEN_MASS_FRACTION:
        return 0.0 <= value <= MASS_FRACTION_MAX
    return value > 0.0
