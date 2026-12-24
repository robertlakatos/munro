"""Fixtures of the emulator tests: the tables, built once per session from the PDG muon tables."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from cosmic_emulator import pdg, tables

#: Set in CI: a missing PDG table is then an error instead of a skip.
REQUIRE_TABLES = os.environ.get("MUNRO_REQUIRE_TABLES") == "1"
PDG_CACHE = Path(os.environ.get("MUNRO_PDG_CACHE", Path.home() / ".cache" / "munro" / "pdg" / pdg.PDG_EDITION))


@pytest.fixture(scope="session")
def pdg_cache() -> Path:
    """Return the PDG cache, downloading the tables if needed (skips offline unless required)."""
    try:
        for material_id in pdg.MATERIAL_FILES:
            pdg.verified_path(material_id, PDG_CACHE, fetch=True)
    except (OSError, pdg.PdgTableError) as error:
        if REQUIRE_TABLES:
            raise
        pytest.skip(f"PDG muon tables unavailable: {error}")
    return PDG_CACHE


@pytest.fixture(scope="session")
def tables_dir(pdg_cache: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build every table into a session directory laid out like the repository (``tables/*.h5``)."""
    root = tmp_path_factory.mktemp("tables_root")
    tables.build_all(root / "tables", pdg_cache, fetch=False)
    return root


@pytest.fixture(scope="session")
def threshold_tables(tables_dir: Path) -> tables.EnergyThresholdTables:
    """Return the energy-threshold tables."""
    return tables.read_energy_threshold_tables(tables_dir / "tables" / tables.ENERGY_THRESHOLD_FILE)
