"""Muon source sampler, PDG table handling and HDF5 tables."""

from __future__ import annotations

import io
import math
from pathlib import Path

import h5py
import numpy as np
import pytest

from cosmic_emulator import MODEL_VERSION, detector, pdg, tables
from cosmic_emulator.models import muon
from cosmic_emulator.muon_source import EnvelopeError, MuonSource

THETA_MAX_RAD = math.radians(80.0)
SAMPLES = 40_000


@pytest.fixture(scope="module")
def source() -> MuonSource:
    return MuonSource(THETA_MAX_RAD, 0.1, 1000.0)


def test_source_rate_is_the_plane_rate_above_the_muon_mass(source: MuonSource) -> None:
    assert source.energy_lo_gev == pytest.approx(muon.MUON_MASS_MEV / 1000.0)
    expected = muon.plane_rate_m2_s(THETA_MAX_RAD, source.energy_lo_gev, 1000.0, 1024, 4096)
    assert source.rate_m2_s == pytest.approx(expected, rel=1e-12)
    assert 0.5 < source.efficiency <= 1.0


def binomial_ok(observed: float, expected: float, n: int, sigmas: float = 4.0) -> bool:
    return abs(observed - expected) <= sigmas * math.sqrt(expected * (1 - expected) / n)


def test_samples_follow_the_joint_density(source: MuonSource) -> None:
    sampled = source.sample(SAMPLES, np.random.default_rng(7))
    assert len(sampled.theta_rad) == SAMPLES
    assert np.all((sampled.theta_rad >= 0) & (sampled.theta_rad <= THETA_MAX_RAD))
    assert np.all((sampled.energy_gev >= source.energy_lo_gev) & (sampled.energy_gev <= 1000.0))
    for theta_cut_deg in (20.0, 45.0, 60.0):
        expected = (
            muon.plane_rate_m2_s(math.radians(theta_cut_deg), source.energy_lo_gev, 1000.0, 512, 2048)
            / source.rate_m2_s
        )
        assert binomial_ok(float(np.mean(sampled.theta_rad < math.radians(theta_cut_deg))), expected, SAMPLES)
    for energy_cut_gev in (0.5, 2.0, 20.0):
        expected = muon.plane_rate_m2_s(THETA_MAX_RAD, energy_cut_gev, 1000.0, 512, 2048) / source.rate_m2_s
        assert binomial_ok(float(np.mean(sampled.energy_gev > energy_cut_gev)), expected, SAMPLES)
    assert binomial_ok(float(np.mean(sampled.positive)), muon.positive_fraction(), SAMPLES)
    assert binomial_ok(float(np.mean(sampled.phi_rad < math.pi)), 0.5, SAMPLES)
    travel = sampled.travel_direction
    assert np.linalg.norm(travel, axis=1) == pytest.approx(np.ones(SAMPLES))
    assert np.all(travel[:, 2] < 0.0)
    assert np.all(sampled.kinetic_energy_mev >= 0.0)


def test_sampling_is_deterministic(source: MuonSource) -> None:
    first = source.sample(100, np.random.default_rng(3))
    second = source.sample(100, np.random.default_rng(3))
    assert np.array_equal(first.energy_gev, second.energy_gev)


def test_envelope_violation_is_loud(source: MuonSource) -> None:
    broken = MuonSource(THETA_MAX_RAD, 0.1, 1000.0)
    broken.envelope = broken.envelope * 1e-3
    with pytest.raises(EnvelopeError):
        broken.sample(10, np.random.default_rng(1))
    del source


def test_empty_ranges_are_refused() -> None:
    with pytest.raises(ValueError, match="empty muon range"):
        MuonSource(0.0, 0.1, 1000.0)
    with pytest.raises(ValueError, match="empty muon range"):
        MuonSource(THETA_MAX_RAD, 2000.0, 1000.0)


# --- PDG ---------------------------------------------------------------------------------------------
def test_every_material_has_a_verified_table(pdg_cache: Path) -> None:
    for material_id in pdg.MATERIAL_FILES:
        parsed = pdg.parse(pdg.verified_path(material_id, pdg_cache, fetch=False))
        assert parsed.kinetic_energy_mev[0] == pdg.MIN_DEPENDABLE_MEV
        assert parsed.muon_mass_mev == muon.MUON_MASS_MEV


def test_vector_rows_match_the_pdg_files(pdg_cache: Path, load_vector: object) -> None:
    document = load_vector("physics_muon_energy_loss.json")  # type: ignore[operator]
    files = {"standard_rock": "standard_rock", "water_liquid": "water"}
    for table in document["tables"]:
        parsed = pdg.parse(pdg.verified_path(files[table["material"]], pdg_cache, fetch=False))
        rows = dict(zip(parsed.kinetic_energy_mev.tolist(), parsed.csda_range_g_cm2.tolist(), strict=True))
        for energy, csda in zip(table["kinetic_energy_mev"], table["csda_range_g_cm2"], strict=True):
            assert rows[energy] == csda


def test_checksum_and_missing_file_errors(tmp_path: Path, pdg_cache: Path) -> None:
    with pytest.raises(pdg.PdgTableError, match="missing"):
        pdg.verified_path("water", tmp_path, fetch=False)
    with pytest.raises(pdg.PdgTableError, match="no PDG table"):
        pdg.verified_path("unobtainium", tmp_path, fetch=False)
    corrupt = tmp_path / pdg.MATERIAL_FILES["water"].file_name
    corrupt.write_bytes((pdg_cache / corrupt.name).read_bytes() + b"\n")
    with pytest.raises(pdg.PdgTableError, match="SHA-256"):
        pdg.verified_path("water", tmp_path, fetch=False)


def test_parse_rejects_malformed_files(tmp_path: Path) -> None:
    no_header = tmp_path / "a.txt"
    no_header.write_text("nothing here\n", encoding="ascii")
    with pytest.raises(pdg.PdgTableError, match="header"):
        pdg.parse(no_header)
    header = " Incident particle is a   Muon with M =   105.65839 MeV\n Absorber with <Z/A> =  0.50000\n"
    no_rows = tmp_path / "b.txt"
    no_rows.write_text(header + "  1.0E+00 " * 12 + "\n", encoding="ascii")
    with pytest.raises(pdg.PdgTableError, match="no data rows"):
        pdg.parse(no_rows)
    row = "{:.3E} 1 1 1 1 1 1 1 {:.3E} 0 0.5 1\n"
    decreasing = tmp_path / "c.txt"
    decreasing.write_text(header + row.format(10.0, 2.0) + row.format(20.0, 1.0) + "x y\n", encoding="ascii")
    with pytest.raises(pdg.PdgTableError, match="increase"):
        pdg.parse(decreasing)
    assert pdg.header_z_over_a("Absorber with Z =  26,  A = 52.0(2)") == pytest.approx(0.5)
    assert pdg.header_z_over_a("none") is None


def test_download_writes_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_urlopen(url: str, timeout: float) -> io.BytesIO:
        calls.append(url)
        assert timeout == pdg.DOWNLOAD_TIMEOUT_S
        return io.BytesIO(b"data")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    path = pdg.download("muE_test.txt", tmp_path / "cache")
    assert path.read_bytes() == b"data"
    assert pdg.download("muE_test.txt", tmp_path / "cache") == path
    assert calls == [pdg.PDG_BASE_URL + "muE_test.txt"]


# --- HDF5 tables ------------------------------------------------------------------------------------
def test_tables_round_trip_and_rebuild_byte_identically(tables_dir: Path, pdg_cache: Path, tmp_path: Path) -> None:
    built = tables_dir / "tables"
    rebuilt = tables.build_all(tmp_path, pdg_cache, fetch=False, kernel=False)
    for path in rebuilt:
        assert path.read_bytes() == (built / path.name).read_bytes()
    threshold = tables.read_energy_threshold_tables(built / tables.ENERGY_THRESHOLD_FILE)
    assert threshold.attributes["provenance"] == "reference_data"
    assert threshold.attributes["model_version"] == MODEL_VERSION
    assert set(threshold.materials) == set(pdg.MATERIAL_FILES)
    assert threshold.tracker_stack == detector.threshold_stack()
    soil = threshold.table("soil_dry").csda_range_kg_m2 / threshold.table("standard_rock").csda_range_kg_m2
    assert soil == pytest.approx(np.full(soil.shape, 0.5 / 0.5))
    lif = threshold.table("lif_zns_scintillator").csda_range_kg_m2[0]
    assert lif == pytest.approx(0.8595 * 10.0 * 0.46262 / 0.48)
    response = tables.read_response(built / tables.RESPONSE_FILE)
    assert response.parameters() == tables.DetectorResponse().parameters()
    assert response.attributes["provenance"] == "own_model"
    kernel = tables.read_neutron_kernel(built / tables.KERNEL_FILE)
    widths = np.diff(kernel.axes.r_m)
    integral = np.sum((kernel.weight_per_m[..., 1:] + kernel.weight_per_m[..., :-1]) / 2 * widths, axis=-1)
    assert np.all(np.abs(integral - 1.0) < 0.05)
    assert np.all((kernel.r86_m > 50.0) & (kernel.r86_m < 400.0))


def test_stale_or_foreign_tables_are_refused(tables_dir: Path, tmp_path: Path) -> None:
    source = tables_dir / "tables" / tables.RESPONSE_FILE
    stale = tmp_path / "stale.h5"
    stale.write_bytes(source.read_bytes())
    with h5py.File(stale, "a") as handle:
        handle.attrs["model_version"] = "0.0.1"
    with pytest.raises(tables.TableError, match="model_version"):
        tables.read_response(stale)
    with pytest.raises(tables.TableError, match="format"):
        tables.read_energy_threshold_tables(source)
    with pytest.raises(tables.TableError, match="not found"):
        tables.read_response(tmp_path / "missing.h5")
    garbage = tmp_path / "garbage.h5"
    garbage.write_text("not hdf5", encoding="ascii")
    with pytest.raises(tables.TableError, match="cannot read"):
        tables.read_response(garbage)
    partial = tmp_path / "partial.h5"
    partial.write_bytes(source.read_bytes())
    with h5py.File(partial, "a") as handle:
        del handle["parameters"].attrs["light_yield_pe_per_mm"]
    with pytest.raises(tables.TableError, match="missing parameters"):
        tables.read_response(partial)
    moved = tmp_path / "moved.h5"
    moved.write_bytes((tables_dir / "tables" / tables.ENERGY_THRESHOLD_FILE).read_bytes())
    with h5py.File(moved, "a") as handle:
        handle.attrs["geometry_hash"] = "0" * 64
    with pytest.raises(tables.TableError, match="geometry"):
        tables.read_energy_threshold_tables(moved)


def test_mass_mismatch_is_refused(pdg_cache: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(muon, "MUON_MASS_MEV", 100.0)
    with pytest.raises(tables.TableError, match="muon mass"):
        tables.build_energy_threshold_tables(pdg_cache, fetch=False)
