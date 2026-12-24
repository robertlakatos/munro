#!/usr/bin/env python3
"""Load the reference datasets of ``physics/reference/`` (T10).

Datasets whose terms allow it are committed as ``values.json`` beside their ``SOURCE.md``. The others
are download-only: this module fetches them into a cache and checks their SHA-256 (CLAUDE.md T10,
deliverable 1). Run it to fill the cache before the validation, e.g. from ``python/``::

    uv run python ../physics/validation/reference_data.py fetch

The cache is ``$MUNRO_REFERENCE_CACHE`` or ``~/.cache/munro/reference``; the PDG muon tables use the
emulator's PDG cache (``$MUNRO_PDG_CACHE``).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from cosmic_emulator import pdg

LOGGER: Final = logging.getLogger("validation")
REPO_ROOT: Final = Path(__file__).resolve().parents[2]
REFERENCE_DIR: Final = REPO_ROOT / "physics" / "reference"
REFERENCE_CACHE: Final = Path(os.environ.get("MUNRO_REFERENCE_CACHE", Path.home() / ".cache" / "munro" / "reference"))
PDG_CACHE: Final = Path(os.environ.get("MUNRO_PDG_CACHE", Path.home() / ".cache" / "munro" / "pdg" / pdg.PDG_EDITION))
DOWNLOAD_TIMEOUT_S: Final = 60.0

# --- BESS-TeV (Haino et al. 2004), download-only -------------------------------------------------------
BESS_URL: Final = "https://arxiv.org/pdf/astro-ph/0403704v1"
BESS_PDF: Final = "haino2004_astro-ph_0403704v1.pdf"
BESS_PDF_SHA256: Final = "0454411ac9cbcf4d4eeb4a9ef5dcedc4aceb7e32884003d588eb20cea89dc0e6"
#: SHA-256 of the CSV this module extracts (the check that holds even if arXiv re-renders the PDF).
BESS_CSV_SHA256: Final = "db852fc78ff5749a227fad1a0f90259b1b58c08e6e1fce24c29090751a32603b"
BESS_CSV: Final = "bess_tev_2004_muon_flux.csv"
BESS_ROWS: Final = 65
_NUMBER = r"([0-9]+\.?[0-9]*)"
_SIDE = _NUMBER + r"\s+" + _NUMBER + r"\s*±\s*" + _NUMBER + r"\s*±\s*" + _NUMBER + r"(?:\s*×10([−-]?[0-9]+))?"
BESS_ROW: Final = re.compile(r"^\s*" + _NUMBER + r"–\s*" + _NUMBER + r"\s+" + _SIDE + r"\s+" + _SIDE + r"\s*$")
BESS_HEADER: Final = "p_lo_gev_c,p_hi_gev_c,charge,p_gev_c,flux_m2_sr_s_gev_c,stat_m2_sr_s_gev_c,sys_m2_sr_s_gev_c"

#: PDG muon tables used by the range checks (materials of the T10 card).
RANGE_MATERIALS: Final = ("water", "concrete", "standard_rock")


class ReferenceDataError(RuntimeError):
    """A reference dataset is missing or does not match its checksum."""


@dataclass(frozen=True)
class BessRow:
    """One row of Table 3 of Haino et al. (2004): one momentum bin and charge."""

    p_lo_gev_c: float
    p_hi_gev_c: float
    charge: str
    p_gev_c: float
    flux_m2_sr_s_gev_c: float
    stat_m2_sr_s_gev_c: float
    sys_m2_sr_s_gev_c: float


def values(dataset: str) -> dict[str, Any]:
    """The committed ``values.json`` of a dataset."""
    path = REFERENCE_DIR / dataset / "values.json"
    result: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return result


def sha256_of(data: bytes) -> str:
    """Hex SHA-256 of bytes."""
    return hashlib.sha256(data).hexdigest()


def _download(url: str, target: Path) -> None:
    if not url.startswith("https://"):  # pragma: no cover - constant URLs
        raise ReferenceDataError(f"refusing non-HTTPS URL {url}")
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "munro-validation/1.0"})  # noqa: S310 - fixed HTTPS URL
    with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_S) as response:  # noqa: S310 - fixed HTTPS URL
        data = response.read()
    target.write_bytes(data)


def _exponent(text: str | None) -> int:
    return 0 if text is None else int(text.replace("−", "-"))


def parse_bess_text(text: str) -> str:
    """CSV of Table 3 from ``pdftotext -layout`` output; flux and errors carry the row's factor 10^n.

    Raises:
        ReferenceDataError: unless exactly the 65 rows of the table are found.
    """
    lines = [BESS_HEADER]
    for line in text.splitlines():
        match = BESS_ROW.match(line)
        if match is None:
            continue
        g = match.groups()
        for charge, (p, flux, stat, sys_, n) in (("+", g[2:7]), ("-", g[7:12])):
            scale = 10.0 ** _exponent(n)
            scaled = ",".join(f"{float(value) * scale:.6g}" for value in (flux, stat, sys_))
            lines.append(f"{g[0]},{g[1]},{charge},{p},{scaled}")
    if len(lines) - 1 != 2 * BESS_ROWS:
        raise ReferenceDataError(f"BESS-TeV table: found {(len(lines) - 1) // 2} rows, expected {BESS_ROWS}")
    return "\n".join(lines) + "\n"


def bess_csv(cache: Path = REFERENCE_CACHE, *, fetch: bool = False) -> Path:
    """The extracted BESS-TeV table in the cache, made from the arXiv PDF if needed.

    Raises:
        ReferenceDataError: if the table is missing and ``fetch`` is false, or a checksum differs.
    """
    directory = cache / "bess_tev_2004"
    csv_path = directory / BESS_CSV
    if csv_path.is_file() and sha256_of(csv_path.read_bytes()) == BESS_CSV_SHA256:
        return csv_path
    pdf_path = directory / BESS_PDF
    if not pdf_path.is_file():
        if not fetch:
            raise ReferenceDataError(f"{csv_path} missing; run physics/validation/reference_data.py fetch")
        _download(BESS_URL, pdf_path)
    pdf_digest = sha256_of(pdf_path.read_bytes())
    if pdf_digest != BESS_PDF_SHA256:
        LOGGER.warning(
            "%s: SHA-256 %s differs from the recorded PDF; checking the extracted table", pdf_path, pdf_digest
        )
    pdftotext = shutil.which("pdftotext")
    if pdftotext is None:
        raise ReferenceDataError("pdftotext (poppler-utils) is needed to extract the BESS-TeV table")
    text = subprocess.run(  # noqa: S603 - fixed program and arguments
        [pdftotext, "-layout", str(pdf_path), "-"], check=True, capture_output=True
    ).stdout.decode("utf-8")
    csv_text = parse_bess_text(text)
    digest = sha256_of(csv_text.encode("utf-8"))
    if digest != BESS_CSV_SHA256:
        raise ReferenceDataError(f"extracted BESS-TeV table has SHA-256 {digest}, expected {BESS_CSV_SHA256}")
    csv_path.write_text(csv_text, encoding="utf-8")
    return csv_path


def bess_rows(cache: Path = REFERENCE_CACHE, *, fetch: bool = False) -> list[BessRow]:
    """Rows of the BESS-TeV table (see :func:`bess_csv`)."""
    lines = bess_csv(cache, fetch=fetch).read_text(encoding="utf-8").splitlines()
    rows = []
    for line in lines[1:]:
        p_lo, p_hi, charge, p, flux, stat, sys_ = line.split(",")
        rows.append(BessRow(float(p_lo), float(p_hi), charge, float(p), float(flux), float(stat), float(sys_)))
    return rows


def pdg_table(material_id: str, cache: Path = PDG_CACHE, *, fetch: bool = False) -> pdg.ParsedTable:
    """A PDG muon table, checked against the SHA-256 of ``docs/physics_models.md`` section 3.2."""
    return pdg.parse(pdg.verified_path(material_id, cache, fetch=fetch))


def main(argv: list[str] | None = None) -> int:
    """``fetch``: download every download-only dataset into the caches."""
    parser = argparse.ArgumentParser(description="Fetch the download-only reference datasets.")
    parser.add_argument("command", choices=["fetch"])
    parser.add_argument("--cache", type=Path, default=REFERENCE_CACHE)
    parser.add_argument("--pdg-cache", type=Path, default=PDG_CACHE)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    print(bess_csv(args.cache, fetch=True))
    for material_id in RANGE_MATERIALS:
        print(pdg.verified_path(material_id, args.pdg_cache, fetch=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
