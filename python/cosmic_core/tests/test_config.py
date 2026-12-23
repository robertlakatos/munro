"""Environment configuration (spec section 7)."""

from __future__ import annotations

import dataclasses
import math
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from cosmic_core import config
from cosmic_core.config import ConfigError, EnvironmentConfig, Issue

DATA = Path(__file__).parent / "data" / "config"
VALID_FILES = sorted((DATA / "valid").glob("*.yaml"))
INVALID_FILES = sorted((DATA / "invalid").glob("*.yaml"))
EXPECT = re.compile(r"^# expect: (.+)$", re.MULTILINE)


def spec_example_text(repo_root: Path) -> str:
    """Return the YAML example of spec section 7."""
    spec = (repo_root / "docs" / "spec.md").read_text(encoding="utf-8")
    match = re.search(r"```yaml\n(.*?)```", spec.split("## 7. Environment", 1)[1], re.DOTALL)
    assert match is not None
    return match.group(1)


@pytest.fixture
def example() -> EnvironmentConfig:
    """The spec example, loaded (per test, so mutmut links every test to the loader)."""
    return config.load_config(DATA / "valid" / "spec_example.yaml")


def test_example_file_is_the_spec_example(repo_root: Path) -> None:
    assert (DATA / "valid" / "spec_example.yaml").read_text(encoding="utf-8") == spec_example_text(repo_root)


def test_example_values(example: EnvironmentConfig) -> None:
    assert example.interface_version == "0.3.0"
    assert example.site == config.Site(47.5, 19.0, 150.0, 101325.0)
    assert example.atmosphere == config.Atmosphere(101325.0, 15.0, 8.0)
    assert example.capsule_ids == ("c01", "c02")
    assert example.cosmic_ray.muon_generator == "ecomug_sea_level"
    assert example.cosmic_ray.muon_energy_max_gev == 1000.0
    assert example.neutron == config.Neutron("tables/neutron_kernel_v0.h5", 1000.0)
    assert example.muon_detector.energy_threshold_table == "tables/muon_emin_v0.h5"
    assert example.simulation == config.Simulation(100.0, 20261123, deterministic=True)


def test_config_is_frozen(example: EnvironmentConfig) -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        example.simulation.rng_seed = 1  # type: ignore[misc]


def test_example_files_exist() -> None:
    assert VALID_FILES
    assert len(INVALID_FILES) >= len(config.RULES)


@pytest.mark.parametrize("path", VALID_FILES, ids=lambda path: path.name)
def test_valid_files(path: Path) -> None:
    parsed, issues = config.check_file(path)
    assert issues == []
    assert parsed is not None
    assert config.violations(parsed) == []


@pytest.mark.parametrize("path", INVALID_FILES, ids=lambda path: path.name)
def test_invalid_files(path: Path) -> None:
    match = EXPECT.search(path.read_text(encoding="utf-8"))
    assert match is not None, f"{path.name} lacks an '# expect:' header"
    expected = [rule.strip() for rule in match.group(1).split(",")]
    with pytest.raises(ConfigError) as caught:
        config.load_config(path)
    rules = [issue.rule for issue in caught.value.issues]
    if expected in (["schema"], ["yaml"]):
        assert rules, path.name
        assert set(rules) == set(expected), rules
    else:
        assert rules == expected
    assert str(path) in str(caught.value)


def test_every_rule_has_an_invalid_example() -> None:
    expected: set[str] = set()
    for path in INVALID_FILES:
        match = EXPECT.search(path.read_text(encoding="utf-8"))
        assert match is not None
        expected |= {rule.strip() for rule in match.group(1).split(",")}
    assert {rule.rule_id for rule in config.RULES} <= expected


def test_missing_capsules_means_one_pod_with_the_empty_id() -> None:
    parsed = config.load_config(DATA / "valid" / "single_pod_no_capsules.yaml")
    assert parsed.capsule_ids == ("",)
    assert parsed.interface_version == "0.1.0"


def test_readable_rule_messages() -> None:
    _, issues = config.check_file(DATA / "invalid" / "rng_seed_too_large.yaml")
    assert [str(issue) for issue in issues] == [
        "simulation.rng_seed: must be a uint32, 0..4294967295, got 4294967296 [simulation.rng_seed]"
    ]


def test_schema_messages_name_the_key() -> None:
    _, issues = config.check_file(DATA / "invalid" / "wrong_type.yaml")
    assert issues == [Issue("simulation.time_acceleration", "schema", "'fast' is not of type 'number'")]
    _, issues = config.check_file(DATA / "invalid" / "unknown_key.yaml")
    assert [issue.location for issue in issues] == ["simulation"]
    assert "determinstic" in issues[0].message


def test_duplicate_keys_are_rejected() -> None:
    _, issues = config.check_file(DATA / "invalid" / "duplicate_key.yaml")
    assert len(issues) == 1
    assert "duplicate key 'temperature_c'" in issues[0].message


def test_non_mapping_documents() -> None:
    for text in ("", "- 1\n- 2\n", "just a string\n"):
        parsed, issues = config.check_text(text)
        assert parsed is None
        assert [issue.rule for issue in issues] == ["schema"]
        assert issues[0].location == "<root>"


def test_unreadable_files(tmp_path: Path) -> None:
    missing = tmp_path / "missing.yaml"
    parsed, issues = config.check_file(missing)
    assert parsed is None
    assert [issue.rule for issue in issues] == ["io"]
    binary = tmp_path / "binary.yaml"
    binary.write_bytes(b"\xff\xfe\x00")
    assert [issue.rule for issue in config.check_file(binary)[1]] == ["io"]
    with pytest.raises(ConfigError, match=re.escape("missing.yaml")):
        config.load_config(missing)


def test_schema_is_draft_2020_12_and_closed() -> None:
    document = config.schema()
    assert document["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert document["additionalProperties"] is False
    assert document["properties"]["interface_version"]["enum"] == list(config.SUPPORTED_INTERFACE_VERSIONS)


def test_rules_follow_the_spec_table(repo_root: Path) -> None:
    spec = (repo_root / "docs" / "spec.md").read_text(encoding="utf-8")
    table = spec.split("## 7. Environment", 1)[1].split("## Appendix", 1)[0]
    keys = re.findall(r"^\| `([a-z0-9_.\[\]]+)` \|", table, re.MULTILINE)
    assert keys[0] == "site.latitude_deg"
    rule_keys = [rule.rule_id for rule in config.RULES if not rule.rule_id.startswith("capsules.")]
    assert rule_keys == [key for key in keys if not key.startswith("capsules")]


# --- Properties -------------------------------------------------------------------------------------
@given(st.floats(allow_nan=True, allow_infinity=True))
def test_latitude_rule_is_the_closed_interval(latitude_deg: float) -> None:
    base = config.load_config(DATA / "valid" / "spec_example.yaml")
    changed = dataclasses.replace(base, site=dataclasses.replace(base.site, latitude_deg=latitude_deg))
    inside = config.LATITUDE_MIN_DEG <= latitude_deg <= config.LATITUDE_MAX_DEG
    assert ("site.latitude_deg" in config.violations(changed)) == (not inside)  # NaN: never inside


@given(st.integers(-(2**40), 2**40))
def test_seed_rule_is_uint32(rng_seed: int) -> None:
    base = config.load_config(DATA / "valid" / "spec_example.yaml")
    changed = dataclasses.replace(base, simulation=dataclasses.replace(base.simulation, rng_seed=rng_seed))
    assert ("simulation.rng_seed" in config.violations(changed)) == (not 0 <= rng_seed < 2**32)


@given(st.lists(st.sampled_from(["", "c00", "c01", "c42", "c99", "c1", "x"]), max_size=4))
def test_capsule_rules(ids: list[str]) -> None:
    base = config.load_config(DATA / "valid" / "spec_example.yaml")
    changed = dataclasses.replace(base, capsules=tuple(config.Capsule(i) for i in ids))
    broken = {rule for rule in config.violations(changed) if rule.startswith("capsules.")}
    assert ("capsules.non_empty" in broken) == (not ids)
    assert ("capsules.capsule_id_pattern" in broken) == any(i in {"c1", "x"} for i in ids)
    assert ("capsules.unique" in broken) == (len(set(ids)) != len(ids))
    assert ("capsules.empty_id_alone" in broken) == ("" in ids and ids != [""])


@given(st.floats(min_value=-(2**31), max_value=2**31))
def test_check_text_agrees_with_violations(altitude_m: float) -> None:
    text = (DATA / "valid" / "spec_example.yaml").read_text(encoding="utf-8")
    text = text.replace("altitude_m: 150.0", f"altitude_m: {altitude_m!r}")
    parsed, issues = config.check_text(text)
    assert parsed is not None
    assert parsed.site.altitude_m == altitude_m
    assert [issue.rule for issue in issues] == config.violations(parsed)


# --- YAML 1.2 core schema (QUESTION(Q12)) -----------------------------------------------------------
@pytest.mark.parametrize(
    ("scalar", "value"),
    [
        ("1e-05", 1e-05),
        ("+1E3", 1000.0),
        ("1.5", 1.5),
        (".5", 0.5),
        ("5.", 5.0),
        ("-.inf", -math.inf),
        ("+.INF", math.inf),
        ("017", 17),
        ("-42", -42),
        ("0o17", 15),
        ("0x1F", 31),
        ("true", True),
        ("FALSE", False),
        ("~", None),
        ("null", None),
        ("", None),
        ("yes", "yes"),
        ("on", "on"),
        ("1:30", "1:30"),
        ("1_000", "1_000"),
        ("2001-12-14", "2001-12-14"),
        ("<<", "<<"),
        ("!!float 3", 3.0),
        ("!!int 0x10", 16),
        ("!!str 1", "1"),
    ],
)
def test_yaml_core_schema_scalars(scalar: str, value: object) -> None:
    parsed = config.parse_yaml(f"key: {scalar}\n")
    assert isinstance(parsed, dict)
    assert parsed["key"] == value
    assert type(parsed["key"]) is type(value)


def test_yaml_nan() -> None:
    for scalar in (".nan", ".NaN", ".NAN"):
        parsed = config.parse_yaml(f"key: {scalar}\n")
        assert isinstance(parsed, dict)
        assert math.isnan(parsed["key"])


@pytest.mark.parametrize(
    "scalar", ["!!bool yes", "!!int 1.5", "!!float abc", "!!null x", "!!int [1]", "!!float {a: 1}", "!!map abc"]
)
def test_yaml_malformed_tagged_scalars(scalar: str) -> None:
    parsed, issues = config.check_text(f"key: {scalar}\n")
    assert parsed is None
    assert [issue.rule for issue in issues] == ["yaml"]


def test_yaml_1_1_boolean_is_a_schema_error() -> None:
    text = (DATA / "valid" / "spec_example.yaml").read_text(encoding="utf-8")
    _, issues = config.check_text(text.replace("deterministic: true", "deterministic: yes"))
    assert issues == [Issue("simulation.deterministic", "schema", "'yes' is not of type 'boolean'")]


def test_exponent_numbers_are_numbers() -> None:
    text = (DATA / "valid" / "spec_example.yaml").read_text(encoding="utf-8")
    parsed, issues = config.check_text(text.replace("n0_counts_per_hour: 1000.0", "n0_counts_per_hour: 1e3"))
    assert issues == []
    assert parsed is not None
    assert parsed.neutron.n0_counts_per_hour == 1000.0


# --- Readable errors ----------------------------------------------------------------------------------
def test_config_error_message(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    text = (DATA / "invalid" / "several_rules.yaml").read_text(encoding="utf-8")
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError) as caught:
        config.load_config(path)
    error = caught.value
    assert error.source == str(path)
    assert str(error).splitlines() == [
        f"invalid environment configuration {path}:",
        "  site.latitude_deg: must be in [-90.0, 90.0] degree, got -91.0 [site.latitude_deg]",
        "  capsules.unique: capsule ids must be unique, got ['c01', 'c01'] [capsules.unique]",
        "  simulation.rng_seed: must be a uint32, 0..4294967295, got 4294967296 [simulation.rng_seed]",
    ]


def test_schema_issues_are_sorted_by_location() -> None:
    text = (DATA / "valid" / "spec_example.yaml").read_text(encoding="utf-8")
    text = text.replace("time_acceleration: 100.0", 'time_acceleration: "fast"')
    text = text.replace("temperature_c: 15.0", "temperature_c: true").replace("  latitude_deg: 47.5\n", "")
    _, issues = config.check_text(text)
    assert [issue.location for issue in issues] == ["atmosphere.temperature_c", "simulation.time_acceleration", "site"]
    assert issues[2].message == "'latitude_deg' is a required property"


def test_yaml_issue_names_the_source_and_position(tmp_path: Path) -> None:
    _, issues = config.check_text("a: 1\na: 2\n")
    assert issues[0].location == "<string>"
    path = tmp_path / "dup.yaml"
    path.write_text("a: 1\na: 2\n", encoding="utf-8")
    _, issues = config.check_file(path)
    assert issues[0].location == str(path)
    assert "\n" not in issues[0].message
    assert issues[0].message.startswith("while constructing a mapping")
    assert "line 1, column 1" in issues[0].message
    assert "found duplicate key 'a'" in issues[0].message
    assert "line 2, column 1" in issues[0].message


@pytest.mark.parametrize(
    ("scalar", "message"),
    [
        ("!!bool yes", "invalid boolean 'yes'"),
        ("!!int 1.5", "invalid integer '1.5'"),
        ("!!float abc", "invalid float 'abc'"),
        ("!!null x", "invalid null 'x'"),
        ("!!int [1]", "expected a scalar for tag tag:yaml.org,2002:int"),
        ("!!map abc", "expected a mapping for tag tag:yaml.org,2002:map"),
    ],
)
def test_yaml_constructor_messages(scalar: str, message: str) -> None:
    _, issues = config.check_text(f"key: {scalar}\n")
    assert issues[0].message.startswith(message)
    assert "line 1, column 6" in issues[0].message


def test_io_issue(tmp_path: Path) -> None:
    missing = tmp_path / "missing.yaml"
    _, issues = config.check_file(missing)
    assert issues[0].location == str(missing)
    assert "No such file or directory" in issues[0].message


def test_all_values_are_kept(example: EnvironmentConfig) -> None:
    assert example.cosmic_ray == config.CosmicRay(1.0, "ecomug_sea_level", 80.0, 0.1, 1000.0)
    assert example.muon_detector == config.MuonDetector("tables/muon_response_v0.h5", "tables/muon_emin_v0.h5")
