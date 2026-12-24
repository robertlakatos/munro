"""PDG muon stopping-power and range tables (``docs/physics_models.md`` section 3.2).

The 2024 files of Groom, Mokhov and Striganov (2001) as distributed by the Particle Data Group are not
committed (QUESTIONS.md Q27): they are downloaded once into a cache directory and checked against the
SHA-256 checksums recorded in the model document before use.
"""

from __future__ import annotations

import hashlib
import re
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Final

import numpy as np
import numpy.typing as npt

FloatArray = npt.NDArray[np.float64]

PDG_EDITION: Final = "2024"
PDG_BASE_URL: Final = "https://pdg.lbl.gov/2024/AtomicNuclearProperties/MUE/"
#: Rows below this kinetic energy are "not dependable" (header of every file).
MIN_DEPENDABLE_MEV: Final = 10.0
#: Columns of a data row: T, p, ionisation, brems, pair, photonuclear, radiative, dE/dx, CSDA range,
#: delta, beta, restricted dE/dx.
ROW_COLUMNS: Final = 12
KINETIC_ENERGY_COLUMN: Final = 0
CSDA_RANGE_COLUMN: Final = 8
DOWNLOAD_TIMEOUT_S: Final = 60.0
_Z_OVER_A: Final = re.compile(r"<Z/A>\s*=\s*([0-9.]+)")
#: Element files state Z and A instead, e.g. "Z =  26,  A = 55.845(2)".
_Z_AND_A: Final = re.compile(r"Z\s*=\s*([0-9]+),\s*A\s*=\s*([0-9.]+)")
_MASS: Final = re.compile(r"M\s*=\s*([0-9.]+)\s*MeV")


@dataclass(frozen=True, slots=True)
class PdgFile:
    """One PDG muon table and how a library material uses it."""

    file_name: str
    sha256: str
    proxy: bool
    """True if the material has no table of its own (QUESTIONS.md Q26)."""
    z_over_a_scaled: bool
    """True if the range is scaled by (Z/A)_proxy / (Z/A)_material."""


_ROCK: Final = "muE_standard_rock.txt"
_ROCK_SHA: Final = "a2b4e79d3e7e39d23ae302d5672793c7b429c970a74bf47780c276a94d69dc82"

#: materialId (spec section 6) -> PDG file, copied from docs/physics_models.md section 3.2.
MATERIAL_FILES: Final[Mapping[str, PdgFile]] = MappingProxyType(
    {
        "air": PdgFile(
            "muE_air_dry_1_atm.txt", "10a3e0117087e3ca3bb942caceeccaa0cf5684f4ee2ca9171bf2d8731fe1af57", False, False
        ),
        "water": PdgFile(
            "muE_water_liquid.txt", "2cebc6a422ad9f8fa90b0e06a2e3c6e9ae68c2ecbe49d0717f85514b698599c2", False, False
        ),
        "concrete": PdgFile(
            "muE_shielding_concrete.txt",
            "03a9d6194aa8812256c2b399583d641eff6bf5e695c79a6676587792519acb57",
            False,
            False,
        ),
        "standard_rock": PdgFile(_ROCK, _ROCK_SHA, False, False),
        "steel": PdgFile(
            "muE_iron_Fe.txt", "8d92bef9bb26301ff81dd43473c5f90c7b202d32f421a551151196820a56ab4b", True, False
        ),
        "aluminium": PdgFile(
            "muE_aluminum_Al.txt", "8875f4af5c9177e45ff419d90c3f98f5e029a0174446d315b310d88c76f268d1", False, False
        ),
        "lead": PdgFile(
            "muE_lead_Pb.txt", "9e2b538859da1e055e81d250f45f70fb74ab1c2621a20986e57ca299c55f4bfc", False, False
        ),
        "polystyrene_scintillator": PdgFile(
            "muE_polystyrene.txt", "b73a6bde692ae081939f6b274c43a3e09cf422d23edf303353385a55252e65c4", False, False
        ),
        "hdpe": PdgFile(
            "muE_polyethylene.txt", "6b9ded41f2bb001c07cac0fa27088708219de80ae8c12e07104c78464a50fc9d", False, False
        ),
        "polycarbonate": PdgFile(
            "muE_polycarbonate_Lexan.txt",
            "7e4ac5877dc9b6b75ef0a887dc713099873e458632eb4aed3c6590a7eeabc3a5",
            False,
            False,
        ),
        "fr4_pcb": PdgFile(
            "muE_G10.txt", "ec005e651ab4b5ba957d658d086dad7c97cce563065092c0230a0df05f9c1b7b", True, False
        ),
        "rubber": PdgFile(
            "muE_rubber_natural.txt", "5ff4bd219a4c9111d0cae3e20136eb59ccb962afcd5b191e14a771b93d0145a5", False, False
        ),
        "lif_zns_scintillator": PdgFile(
            "muE_lithium_fluoride_LiF.txt",
            "c12f31165d38d7b2849b64678d4e482c6aec6b5deaccd124b05d54c947159e24",
            True,
            True,
        ),
        "soil_dry": PdgFile(_ROCK, _ROCK_SHA, True, True),
        "lifepo4_battery": PdgFile(_ROCK, _ROCK_SHA, True, True),
    }
)


class PdgTableError(ValueError):
    """A PDG table is missing, corrupt or cannot be parsed."""


@dataclass(frozen=True, slots=True)
class ParsedTable:
    """The dependable rows of one PDG muon table."""

    file_name: str
    sha256: str
    muon_mass_mev: float
    z_over_a: float
    kinetic_energy_mev: FloatArray
    csda_range_g_cm2: FloatArray


def sha256_of(path: Path) -> str:
    """Return the hex SHA-256 of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(file_name: str, cache_dir: Path) -> Path:
    """Download one table into ``cache_dir`` unless it is already there; return its path."""
    target = cache_dir / file_name
    if not target.is_file():
        cache_dir.mkdir(parents=True, exist_ok=True)
        url = PDG_BASE_URL + file_name
        if not url.startswith("https://"):  # pragma: no cover - constant URL
            raise PdgTableError(f"refusing non-HTTPS URL {url}")
        with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_S) as response:  # noqa: S310 - fixed HTTPS URL
            data = response.read()
        partial = target.with_suffix(".part")
        partial.write_bytes(data)
        partial.replace(target)
    return target


def verified_path(material_id: str, cache_dir: Path, *, fetch: bool) -> Path:
    """Return the cached table of a material after checking its checksum.

    Raises:
        PdgTableError: if the material has no table, the file is missing (and ``fetch`` is false) or
            its checksum differs from the recorded one.
    """
    try:
        entry = MATERIAL_FILES[material_id]
    except KeyError:
        raise PdgTableError(f"material {material_id!r} has no PDG table assignment") from None
    path = download(entry.file_name, cache_dir) if fetch else cache_dir / entry.file_name
    if not path.is_file():
        raise PdgTableError(f"{path} is missing; run tools/build_tables.py with network access")
    digest = sha256_of(path)
    if digest != entry.sha256:
        raise PdgTableError(f"{path}: SHA-256 {digest} differs from the recorded {entry.sha256}")
    return path


def parse(path: Path) -> ParsedTable:
    """Parse the rows with T ≥ 10 MeV of a PDG muon table (T in MeV, CSDA range in g/cm²)."""
    text = path.read_text(encoding="ascii")
    mass = _MASS.search(text)
    z_over_a = header_z_over_a(text)
    if z_over_a is None or mass is None:
        raise PdgTableError(f"{path}: header without Z/A or muon mass")
    rows = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != ROW_COLUMNS:
            continue
        try:
            values = [float(field) for field in fields]
        except ValueError:
            continue
        if values[KINETIC_ENERGY_COLUMN] >= MIN_DEPENDABLE_MEV:
            rows.append((values[KINETIC_ENERGY_COLUMN], values[CSDA_RANGE_COLUMN]))
    if not rows:
        raise PdgTableError(f"{path}: no data rows at or above {MIN_DEPENDABLE_MEV} MeV")
    table = np.array(rows, dtype=np.float64)
    energy, csda = table[:, 0], table[:, 1]
    if np.any(np.diff(energy) <= 0.0) or np.any(np.diff(csda) <= 0.0) or csda[0] <= 0.0:
        raise PdgTableError(f"{path}: kinetic energy and CSDA range must increase strictly")
    return ParsedTable(path.name, sha256_of(path), float(mass.group(1)), z_over_a, energy, csda)


def header_z_over_a(text: str) -> float | None:
    """Return Z/A from a table header: ``<Z/A> = ...`` for compounds, ``Z = .., A = ..`` for elements."""
    compound = _Z_OVER_A.search(text)
    if compound is not None:
        return float(compound.group(1))
    element = _Z_AND_A.search(text)
    if element is not None:
        return int(element.group(1)) / float(element.group(2))
    return None
