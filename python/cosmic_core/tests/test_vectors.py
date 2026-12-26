"""The Python core reproduces the Lean test vectors exactly (CLAUDE.md section 8, ADR-0002)."""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from cosmic_core import channels, config, rng
from cosmic_core.capsule_ids import capsule_index, is_valid_capsule_id

LoadVector = Callable[[str], Any]

#: Which task reproduces which vector file. Every file in tests/vectors/ must be listed, so no
#: vector is silently left untested; the planner vectors belong to T08 (cosmic_planner) and the
#: physics vectors to T06 (cosmic_emulator).
VECTOR_OWNERS = {
    "channel_map.json": "T03",
    "seed_streams.json": "T03",
    "config_rules.json": "T03",
    "capsules_needed.json": "T08",
    "plans.json": "T08",
    "check_plan.json": "T08",
    "physics_muon_flux.json": "T06",
    "physics_zenith_sampler.json": "T06",
    "physics_muon_energy_loss.json": "T06",
    "physics_highland.json": "T06",
    "physics_neutron_calibration.json": "T06",
    "physics_neutron_corrections.json": "T06",
    "physics_neutron_footprint.json": "T06",
    "physics_neutron_shielding.json": "T15",
}

#: Largest tolerance a physics vector may state (task card T05: 1e-12 for direct formulas,
#: 1e-9 for integrals, roots and table interpolation).
MAX_PHYSICS_RELATIVE_TOLERANCE = 1e-9


def test_every_vector_file_has_an_owner(repo_root: Path) -> None:
    files = {path.name for path in (repo_root / "tests" / "vectors").glob("*.json")}
    assert files == set(VECTOR_OWNERS)


def test_physics_vectors_state_their_tolerances(load_vector: LoadVector) -> None:
    names = [name for name in VECTOR_OWNERS if name.startswith("physics_")]
    for name in names:
        data = load_vector(name)
        assert data["provenance"], name
        assert data["groups"], name
        for group in data["groups"]:
            tolerance = group["tolerance"]
            assert 0 < tolerance["relative"] <= MAX_PHYSICS_RELATIVE_TOLERANCE, (name, group["name"])
            assert tolerance["absolute"] >= 0, (name, group["name"])
            assert group["cases"], (name, group["name"])


# --- channel_map.json -------------------------------------------------------------------------------
def test_channel_map_constants(load_vector: LoadVector) -> None:
    assert load_vector("channel_map.json")["num_channels"] == channels.NUM_CHANNELS


def test_channel_map_encode(load_vector: LoadVector) -> None:
    cases = load_vector("channel_map.json")["encode"]
    assert len(cases) == channels.NUM_CHANNELS
    for case in cases:
        assert channels.encode(case["plane"], case["layer"], case["bar"]) == case["channel_id"]


def test_channel_map_decode(load_vector: LoadVector) -> None:
    for case in load_vector("channel_map.json")["decode"]:
        assert channels.decode(case["channel_id"]) == channels.BarAddress(case["plane"], case["layer"], case["bar"])


def test_channel_map_invalid(load_vector: LoadVector) -> None:
    vectors = load_vector("channel_map.json")
    for case in vectors["encode_invalid"]:
        with pytest.raises(ValueError, match="must be in"):
            channels.encode(case["plane"], case["layer"], case["bar"])
    for channel_id in vectors["decode_invalid"]:
        with pytest.raises(ValueError, match="must be in"):
            channels.decode(channel_id)


# --- seed_streams.json ------------------------------------------------------------------------------
def test_splitmix64_reference(load_vector: LoadVector) -> None:
    reference = load_vector("seed_streams.json")["splitmix64_reference"]
    state, outputs = reference["state"], []
    for _ in reference["outputs"]:
        state, output = rng.splitmix64_next(state)
        outputs.append(output)
    assert outputs == reference["outputs"]


def test_mix64(load_vector: LoadVector) -> None:
    for case in load_vector("seed_streams.json")["mix64"]:
        assert rng.mix64(case["input"]) == case["output"]


def test_stream_keys(load_vector: LoadVector) -> None:
    for case in load_vector("seed_streams.json")["streams"]:
        assert rng.pack_key(case["seed"], case["component"], case["capsule"]) == case["packed"]
        assert rng.stream_seed(case["seed"], case["component"], case["capsule"]) == case["stream_seed"]


def test_stream_keys_out_of_range(load_vector: LoadVector) -> None:
    for case in load_vector("seed_streams.json")["streams_invalid"]:
        with pytest.raises(ValueError, match="must be in"):
            rng.pack_key(case["seed"], case["component"], case["capsule"])


def test_capsule_index(load_vector: LoadVector) -> None:
    vectors = load_vector("seed_streams.json")
    for case in vectors["capsule_index"]:
        assert is_valid_capsule_id(case["capsule_id"])
        assert capsule_index(case["capsule_id"]) == case["capsule_index"]
    for capsule_id in vectors["capsule_index_invalid"]:
        assert not is_valid_capsule_id(capsule_id)
        with pytest.raises(ValueError, match="invalid capsule_id"):
            capsule_index(capsule_id)


# --- config_rules.json ------------------------------------------------------------------------------
def spec_example_document(repo_root: Path) -> dict[str, Any]:
    """Return the environment-file example of spec section 7 as a parsed document."""
    spec = (repo_root / "docs" / "spec.md").read_text(encoding="utf-8")
    section = spec.split("## 7. Environment", 1)[1]
    match = re.search(r"```yaml\n(.*?)```", section, re.DOTALL)
    assert match is not None
    document = config.parse_yaml(match.group(1))
    assert isinstance(document, dict)
    return document


def merged(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Return ``base`` with the keys of ``override`` replaced recursively (lists replaced whole)."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merged(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def test_config_rule_order(load_vector: LoadVector) -> None:
    assert [rule.rule_id for rule in config.RULES] == load_vector("config_rules.json")["rules"]


def test_config_rules(load_vector: LoadVector, repo_root: Path) -> None:
    base = spec_example_document(repo_root)
    cases = load_vector("config_rules.json")["cases"]
    assert cases
    for case in cases:
        document = merged(base, case["config"])
        parsed, issues = config.validate_document(document)
        assert parsed is not None, (case["name"], issues)
        assert config.violations(parsed) == case["violations"], case["name"]
        assert [issue.rule for issue in issues] == case["violations"], case["name"]
        assert (not issues) == case["valid"], case["name"]
