"""Environment configuration ``cosmic_environment.yaml`` (spec section 7, interface 0.3.0).

Two layers of checks:

1. **Structure and types** with the JSON Schema ``schemas/cosmic_environment.schema.json``: required
   keys, no unknown keys, value types.
2. **Range rules** of spec section 7, a port of ``formal/MunroFormal/Config.lean``. Rule ids, order and
   IEEE 754 comparison semantics (NaN fails every range) match the Lean model exactly. This module
   reproduces ``tests/vectors/config_rules.json``.

:func:`load_config` returns frozen dataclasses or raises :class:`ConfigError` with every problem found.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any, Final

import yaml
from jsonschema import Draft202012Validator

from cosmic_core.capsule_ids import EMPTY_CAPSULE_ID, is_valid_capsule_id
from cosmic_core.rng import SEED_BITS

# --- Bounds of spec section 7 (inclusive unless noted) ---------------------------------------------
LATITUDE_MIN_DEG: Final = -90.0
LATITUDE_MAX_DEG: Final = 90.0
ALTITUDE_MIN_M: Final = -500.0
ALTITUDE_MAX_M: Final = 5000.0
PRESSURE_MIN_PA: Final = 50_000.0
PRESSURE_MAX_PA: Final = 110_000.0
INTENSITY_SCALE_MIN: Final = 0.5
INTENSITY_SCALE_MAX: Final = 1.5
MUON_THETA_MAX_MIN_DEG: Final = 0.0
MUON_THETA_MAX_MAX_DEG: Final = 89.0
#: ``n0_counts_per_hour`` must be strictly greater than this.
N0_COUNTS_PER_HOUR_MIN: Final = 0.0
TIME_ACCELERATION_MIN: Final = 1.0
TIME_ACCELERATION_MAX: Final = 10_000.0
#: ``rng_seed`` is a uint32 (ADR-0006).
RNG_SEED_LIMIT: Final = 1 << SEED_BITS

SUPPORTED_INTERFACE_VERSIONS: Final = ("0.1.0", "0.2.0", "0.3.0")
SCHEMA_RESOURCE: Final = "cosmic_environment.schema.json"


# --- Data model -------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class Site:
    """Site of the scene."""

    latitude_deg: float
    longitude_deg: float
    altitude_m: float
    reference_pressure_pa: float


@dataclass(frozen=True, slots=True)
class Atmosphere:
    """Current atmospheric state."""

    # QUESTION(Q13): a constant value; the time series file of the spec example is not specified yet.
    pressure_pa: float
    temperature_c: float
    absolute_humidity_g_m3: float


@dataclass(frozen=True, slots=True)
class Capsule:
    """One pod served by the emulator."""

    capsule_id: str


@dataclass(frozen=True, slots=True)
class CosmicRay:
    """Primary cosmic-ray and muon-generator settings."""

    intensity_scale: float
    muon_generator: str
    muon_theta_max_deg: float
    muon_energy_min_gev: float
    muon_energy_max_gev: float


@dataclass(frozen=True, slots=True)
class Neutron:
    """Neutron model settings."""

    kernel_table: str
    n0_counts_per_hour: float


@dataclass(frozen=True, slots=True)
class MuonDetector:
    """Muon detector tables."""

    response_table: str
    energy_threshold_table: str


@dataclass(frozen=True, slots=True)
class Simulation:
    """Simulation control."""

    time_acceleration: float
    rng_seed: int
    deterministic: bool


@dataclass(frozen=True, slots=True)
class EnvironmentConfig:
    """Parsed ``cosmic_environment.yaml``."""

    interface_version: str
    site: Site
    atmosphere: Atmosphere
    capsules: tuple[Capsule, ...]
    cosmic_ray: CosmicRay
    neutron: Neutron
    muon_detector: MuonDetector
    simulation: Simulation

    @property
    def capsule_ids(self) -> tuple[str, ...]:
        """Capsule ids in configuration order."""
        return tuple(capsule.capsule_id for capsule in self.capsules)


@dataclass(frozen=True, slots=True)
class Issue:
    """One problem in a configuration file.

    ``location`` is a dotted key path (``simulation.rng_seed``) or ``<file>``; ``rule`` is the rule id
    of spec section 7 (``simulation.rng_seed``), ``schema`` for structural errors, or ``yaml``/``io``.
    """

    location: str
    rule: str
    message: str

    def __str__(self) -> str:
        """Return ``location: message [rule]``."""
        return f"{self.location}: {self.message} [{self.rule}]"


class ConfigError(ValueError):
    """Raised when a configuration file is invalid; ``issues`` lists every problem found."""

    def __init__(self, source: str, issues: Sequence[Issue]) -> None:
        """Store the issues and build a readable message."""
        self.source = source
        self.issues = tuple(issues)
        lines = "\n".join(f"  {issue}" for issue in self.issues)
        super().__init__(f"invalid environment configuration {source}:\n{lines}")


# --- Range rules (port of formal/MunroFormal/Config.lean) -------------------------------------------
def _within(value: float, low: float, high: float) -> bool:
    # IEEE comparison: False for NaN, exactly as Lean's Float.
    return low <= value <= high


def _capsules_non_empty(ids: Sequence[str]) -> bool:
    return len(ids) > 0


def _capsule_ids_valid(ids: Sequence[str]) -> bool:
    return all(is_valid_capsule_id(capsule_id) for capsule_id in ids)


def _capsule_ids_unique(ids: Sequence[str]) -> bool:
    return len(set(ids)) == len(ids)


def _empty_id_alone(ids: Sequence[str]) -> bool:
    return EMPTY_CAPSULE_ID not in ids or list(ids) == [EMPTY_CAPSULE_ID]


@dataclass(frozen=True, slots=True)
class Rule:
    """One range rule of spec section 7."""

    rule_id: str
    holds: Callable[[EnvironmentConfig], bool]
    requirement: str
    value: Callable[[EnvironmentConfig], object]


#: The rules in the order of the table in spec section 7 (and of ``ruleResults`` in Lean).
RULES: Final[tuple[Rule, ...]] = (
    Rule(
        "site.latitude_deg",
        lambda c: _within(c.site.latitude_deg, LATITUDE_MIN_DEG, LATITUDE_MAX_DEG),
        f"must be in [{LATITUDE_MIN_DEG}, {LATITUDE_MAX_DEG}] degree",
        lambda c: c.site.latitude_deg,
    ),
    Rule(
        "site.altitude_m",
        lambda c: _within(c.site.altitude_m, ALTITUDE_MIN_M, ALTITUDE_MAX_M),
        f"must be in [{ALTITUDE_MIN_M}, {ALTITUDE_MAX_M}] m",
        lambda c: c.site.altitude_m,
    ),
    Rule(
        "atmosphere.pressure_pa",
        lambda c: _within(c.atmosphere.pressure_pa, PRESSURE_MIN_PA, PRESSURE_MAX_PA),
        f"must be in [{PRESSURE_MIN_PA}, {PRESSURE_MAX_PA}] Pa",
        lambda c: c.atmosphere.pressure_pa,
    ),
    Rule(
        "capsules.non_empty",
        lambda c: _capsules_non_empty(c.capsule_ids),
        "must list at least one capsule",
        lambda c: list(c.capsule_ids),
    ),
    Rule(
        "capsules.capsule_id_pattern",
        lambda c: _capsule_ids_valid(c.capsule_ids),
        "every capsule_id must match ^(c[0-9]{2})?$",
        lambda c: [i for i in c.capsule_ids if not is_valid_capsule_id(i)],
    ),
    Rule(
        "capsules.unique",
        lambda c: _capsule_ids_unique(c.capsule_ids),
        "capsule ids must be unique",
        lambda c: list(c.capsule_ids),
    ),
    Rule(
        "capsules.empty_id_alone",
        lambda c: _empty_id_alone(c.capsule_ids),
        "the empty capsule_id is allowed only as the single entry",
        lambda c: list(c.capsule_ids),
    ),
    Rule(
        "cosmic_ray.intensity_scale",
        lambda c: _within(c.cosmic_ray.intensity_scale, INTENSITY_SCALE_MIN, INTENSITY_SCALE_MAX),
        f"must be in [{INTENSITY_SCALE_MIN}, {INTENSITY_SCALE_MAX}]",
        lambda c: c.cosmic_ray.intensity_scale,
    ),
    Rule(
        "cosmic_ray.muon_theta_max_deg",
        lambda c: _within(c.cosmic_ray.muon_theta_max_deg, MUON_THETA_MAX_MIN_DEG, MUON_THETA_MAX_MAX_DEG),
        f"must be in [{MUON_THETA_MAX_MIN_DEG}, {MUON_THETA_MAX_MAX_DEG}] degree",
        lambda c: c.cosmic_ray.muon_theta_max_deg,
    ),
    Rule(
        "neutron.n0_counts_per_hour",
        lambda c: c.neutron.n0_counts_per_hour > N0_COUNTS_PER_HOUR_MIN,
        f"must be > {N0_COUNTS_PER_HOUR_MIN} counts/h",
        lambda c: c.neutron.n0_counts_per_hour,
    ),
    Rule(
        "simulation.time_acceleration",
        lambda c: _within(c.simulation.time_acceleration, TIME_ACCELERATION_MIN, TIME_ACCELERATION_MAX),
        f"must be in [{TIME_ACCELERATION_MIN}, {TIME_ACCELERATION_MAX}]",
        lambda c: c.simulation.time_acceleration,
    ),
    Rule(
        "simulation.rng_seed",
        lambda c: 0 <= c.simulation.rng_seed < RNG_SEED_LIMIT,
        f"must be a uint32, 0..{RNG_SEED_LIMIT - 1}",
        lambda c: c.simulation.rng_seed,
    ),
)


def violations(config: EnvironmentConfig) -> list[str]:
    """Return the ids of the broken range rules, in table order (empty if the config is valid)."""
    return [rule.rule_id for rule in RULES if not rule.holds(config)]


def rule_issues(config: EnvironmentConfig) -> list[Issue]:
    """Return one readable :class:`Issue` per broken range rule."""
    return [
        Issue(rule.rule_id, rule.rule_id, f"{rule.requirement}, got {rule.value(config)!r}")
        for rule in RULES
        if not rule.holds(config)
    ]


# --- Schema and parsing -----------------------------------------------------------------------------
def schema() -> dict[str, Any]:
    """Return the JSON Schema of the environment file."""
    text = resources.files("cosmic_core.schemas").joinpath(SCHEMA_RESOURCE).read_text(encoding="utf-8")
    loaded: dict[str, Any] = json.loads(text)
    return loaded


def schema_issues(document: object) -> list[Issue]:
    """Return the structural problems of a parsed document, sorted by location."""
    validator = Draft202012Validator(schema())
    issues = []
    for error in validator.iter_errors(document):
        location = ".".join(str(part) for part in error.absolute_path) or "<root>"
        issues.append(Issue(location, "schema", error.message))
    return sorted(issues, key=lambda issue: (issue.location, issue.message))


def _number(value: object) -> float:
    # Schema-checked: an int or float (bool excluded). Large ints round like the YAML float would.
    assert isinstance(value, int | float)  # noqa: S101  (guaranteed by the schema)
    return float(value)


def _integer(value: object) -> int:
    # Schema-checked: JSON Schema "integer" also admits finite floats with zero fraction, e.g. 5.0.
    if isinstance(value, float):
        return int(value)
    assert isinstance(value, int)  # noqa: S101  (guaranteed by the schema)
    return value


def _string(value: object) -> str:
    assert isinstance(value, str)  # noqa: S101  (guaranteed by the schema)
    return value


def _section(document: Mapping[str, Any], name: str) -> Mapping[str, Any]:
    section: Mapping[str, Any] = document[name]
    return section


def build_config(document: Mapping[str, Any]) -> EnvironmentConfig:
    """Build the data model from a schema-valid document (range rules are not checked here).

    A missing ``capsules`` list means one pod with the empty id (0.1.0 behaviour, spec section 7).
    """
    site, atmosphere = _section(document, "site"), _section(document, "atmosphere")
    cosmic_ray, neutron = _section(document, "cosmic_ray"), _section(document, "neutron")
    muon_detector, simulation = _section(document, "muon_detector"), _section(document, "simulation")
    capsules_doc: Sequence[Mapping[str, Any]] = document.get("capsules", [{"capsule_id": EMPTY_CAPSULE_ID}])
    return EnvironmentConfig(
        interface_version=_string(document["interface_version"]),
        site=Site(
            latitude_deg=_number(site["latitude_deg"]),
            longitude_deg=_number(site["longitude_deg"]),
            altitude_m=_number(site["altitude_m"]),
            reference_pressure_pa=_number(site["reference_pressure_pa"]),
        ),
        atmosphere=Atmosphere(
            pressure_pa=_number(atmosphere["pressure_pa"]),
            temperature_c=_number(atmosphere["temperature_c"]),
            absolute_humidity_g_m3=_number(atmosphere["absolute_humidity_g_m3"]),
        ),
        capsules=tuple(Capsule(_string(entry["capsule_id"])) for entry in capsules_doc),
        cosmic_ray=CosmicRay(
            intensity_scale=_number(cosmic_ray["intensity_scale"]),
            muon_generator=_string(cosmic_ray["muon_generator"]),
            muon_theta_max_deg=_number(cosmic_ray["muon_theta_max_deg"]),
            muon_energy_min_gev=_number(cosmic_ray["muon_energy_min_gev"]),
            muon_energy_max_gev=_number(cosmic_ray["muon_energy_max_gev"]),
        ),
        neutron=Neutron(
            kernel_table=_string(neutron["kernel_table"]),
            n0_counts_per_hour=_number(neutron["n0_counts_per_hour"]),
        ),
        muon_detector=MuonDetector(
            response_table=_string(muon_detector["response_table"]),
            energy_threshold_table=_string(muon_detector["energy_threshold_table"]),
        ),
        simulation=Simulation(
            time_acceleration=_number(simulation["time_acceleration"]),
            rng_seed=_integer(simulation["rng_seed"]),
            deterministic=bool(simulation["deterministic"]),
        ),
    )


# QUESTION(Q12): the spec does not name a YAML version. The file is read with the YAML 1.2 core
# schema (https://yaml.org/spec/1.2.2/#1023-core-schema), which C++ readers such as yaml-cpp also
# follow. PyYAML's default YAML 1.1 rules would read ``1e-05`` as a string, ``yes``/``on`` as
# booleans, ``1:30`` as the base-60 integer 90 and ``017`` as octal.
_CORE_NULL: Final = re.compile(r"(?:~|null|Null|NULL|)\Z")
_CORE_BOOL: Final = re.compile(r"(?:true|True|TRUE|false|False|FALSE)\Z")
_CORE_INT: Final = re.compile(r"(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)\Z")
_CORE_FLOAT: Final = re.compile(
    r"(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?|[-+]?\.(?:inf|Inf|INF)|\.(?:nan|NaN|NAN))\Z"
)
_NULL_TAG: Final = "tag:yaml.org,2002:null"
_BOOL_TAG: Final = "tag:yaml.org,2002:bool"
_INT_TAG: Final = "tag:yaml.org,2002:int"
_FLOAT_TAG: Final = "tag:yaml.org,2002:float"
_OCTAL_PREFIX: Final = "0o"
_HEX_PREFIX: Final = "0x"
_OCTAL_BASE: Final = 8
_HEX_BASE: Final = 16
_DECIMAL_BASE: Final = 10


class _StrictLoader(yaml.SafeLoader):
    """Safe YAML loader with the YAML 1.2 core schema that rejects duplicate keys.

    PyYAML silently keeps the last of two equal keys; here that is an error. Merge keys (``<<``),
    timestamps and the other YAML 1.1 implicit types are not resolved: such scalars stay strings.
    """

    yaml_implicit_resolvers: dict[str | None, list[tuple[str, re.Pattern[str]]]] = {}  # noqa: RUF012


def _node_error(node: yaml.Node, expected: str) -> yaml.constructor.ConstructorError:
    return yaml.constructor.ConstructorError(None, None, f"expected {expected} for tag {node.tag}", node.start_mark)


def _scalar(loader: _StrictLoader, node: yaml.Node) -> str:
    if not isinstance(node, yaml.ScalarNode):
        raise _node_error(node, "a scalar")
    value: str = loader.construct_scalar(node)
    return value


def _construct_null(loader: _StrictLoader, node: yaml.Node) -> None:
    value = _scalar(loader, node)
    if not _CORE_NULL.match(value):
        raise yaml.constructor.ConstructorError(None, None, f"invalid null {value!r}", node.start_mark)


def _construct_bool(loader: _StrictLoader, node: yaml.Node) -> bool:
    value = _scalar(loader, node)
    if not _CORE_BOOL.match(value):
        raise yaml.constructor.ConstructorError(None, None, f"invalid boolean {value!r}", node.start_mark)
    return value.lower() == "true"


def _construct_int(loader: _StrictLoader, node: yaml.Node) -> int:
    value = _scalar(loader, node)
    if not _CORE_INT.match(value):
        raise yaml.constructor.ConstructorError(None, None, f"invalid integer {value!r}", node.start_mark)
    if value.startswith(_OCTAL_PREFIX):
        return int(value[len(_OCTAL_PREFIX) :], _OCTAL_BASE)
    if value.startswith(_HEX_PREFIX):
        return int(value[len(_HEX_PREFIX) :], _HEX_BASE)
    return int(value, _DECIMAL_BASE)  # YAML 1.2: leading zeros are decimal, not octal


def _construct_float(loader: _StrictLoader, node: yaml.Node) -> float:
    value = _scalar(loader, node)
    if not _CORE_FLOAT.match(value):
        raise yaml.constructor.ConstructorError(None, None, f"invalid float {value!r}", node.start_mark)
    return float(value.replace(".", "", 1) if value.lower().lstrip("+-") in {".inf", ".nan"} else value)


def _construct_mapping(loader: _StrictLoader, node: yaml.Node) -> dict[Any, Any]:
    if not isinstance(node, yaml.MappingNode):
        raise _node_error(node, "a mapping")
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping", node.start_mark, f"found duplicate key {key!r}", key_node.start_mark
            )
        mapping[key] = loader.construct_object(value_node, deep=True)
    return mapping


for _tag, _pattern, _first in (
    (_NULL_TAG, _CORE_NULL, ["~", "n", "N", ""]),
    (_BOOL_TAG, _CORE_BOOL, list("tTfF")),
    (_INT_TAG, _CORE_INT, list("-+0123456789")),
    (_FLOAT_TAG, _CORE_FLOAT, list("-+.0123456789")),
):
    _StrictLoader.add_implicit_resolver(_tag, _pattern, _first)
_StrictLoader.add_constructor(_NULL_TAG, _construct_null)
_StrictLoader.add_constructor(_BOOL_TAG, _construct_bool)
_StrictLoader.add_constructor(_INT_TAG, _construct_int)
_StrictLoader.add_constructor(_FLOAT_TAG, _construct_float)
_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def parse_yaml(text: str) -> object:
    """Parse YAML text with the YAML 1.2 core schema; duplicate keys are an error.

    Raises:
        yaml.YAMLError: on syntax errors, duplicate keys or malformed explicitly tagged scalars.
    """
    return yaml.load(text, Loader=_StrictLoader)  # noqa: S506  (SafeLoader subclass)


def validate_document(document: object) -> tuple[EnvironmentConfig | None, list[Issue]]:
    """Check a parsed document; return the config (if structurally valid) and all issues."""
    issues = schema_issues(document)
    if issues:
        return None, issues
    assert isinstance(document, Mapping)  # noqa: S101  (the schema requires an object)
    config = build_config(document)
    return config, rule_issues(config)


def check_text(text: str, source: str = "<string>") -> tuple[EnvironmentConfig | None, list[Issue]]:
    """Check YAML text; return the config (if structurally valid) and all issues."""
    try:
        document = parse_yaml(text)
    except yaml.YAMLError as error:
        return None, [Issue(source, "yaml", str(error).replace("\n", " "))]
    return validate_document(document)


def check_file(path: Path) -> tuple[EnvironmentConfig | None, list[Issue]]:
    """Check a configuration file; return the config (if structurally valid) and all issues."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        return None, [Issue(str(path), "io", str(error))]
    return check_text(text, str(path))


def load_config(path: Path) -> EnvironmentConfig:
    """Load and fully validate ``cosmic_environment.yaml``.

    Raises:
        ConfigError: with every problem found, if the file cannot be read or is invalid.
    """
    config, issues = check_file(path)
    if issues or config is None:
        raise ConfigError(str(path), issues)
    return config
