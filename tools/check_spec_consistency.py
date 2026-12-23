#!/usr/bin/env python3
"""Check that the interface is defined identically everywhere (task T01).

Sources compared:
    docs/spec.md                        sections 3, 5 and 7, without the changelog
    docs/decisions/ADR-0003-*.md        topics, frames, capsule-id pattern
    docs/decisions/ADR-0004-*.md        pod frame list
    ros2/cosmic_sensor_msgs/msg/*.msg   message fields and INTERFACE_VERSION
    ros2/cosmic_sensor_msgs/package.xml package version
    ros2/cosmic_sensor_msgs/README.md   topics, QoS, interface version

Checks:
    messages  Every field (type and name) in the spec's message definitions equals the .msg files, in order.
    topics    Topic names agree between spec, ADR-0003 and the package README; types and QoS between spec and README.
    frames    Pod frame names agree between spec, ADR-0003 and ADR-0004; every frame named in .msg comments exists.
    versions  One interface version everywhere.
    pattern   One capsule-id pattern in spec and ADR-0003.
    legacy    No Geant4 and no "step N" references in the spec outside its changelog (ADR-0005).

Usage:
    python3 tools/check_spec_consistency.py

Only the Python standard library is used.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC = REPO_ROOT / "docs/spec.md"
DECISIONS = REPO_ROOT / "docs/decisions"
MSG_PACKAGE = REPO_ROOT / "ros2/cosmic_sensor_msgs"
CORE_PACKAGE = REPO_ROOT / "python/cosmic_core/src/cosmic_core"

ROOT_FRAME = "map"
PREFIX_PLACEHOLDER = "<p>"
EXAMPLE_PREFIX = "c01/"
TOPIC_NAMESPACE = "cosmic/"

MSG_HEADER = re.compile(r"^#\s*(\w+)\.msg\b")
FIELD = re.compile(r"^([A-Za-z_][\w/]*(?:\[\])?)\s+([a-z_][a-z0-9_]*)\s*(?:#.*)?$")
CONSTANT = re.compile(r"^[A-Za-z_][\w/]*\s+[A-Z][A-Z0-9_]*\s*=")
SEMVER = r"(\d+\.\d+\.\d+)"
TOPIC_IN_TABLE = re.compile(r"^\|\s*`/<p>(cosmic/[a-z0-9_/]+)`\s*\|([^|]*)\|(.*)\|\s*$")
ADR_TOPIC = re.compile(r"`/<capsule_id>/(cosmic/[a-z0-9_/]+)`")
SPEC_FRAME_ROW = re.compile(r"^\|\s*`<p>([a-z_]+)`\s*\|\s*`([^`]+)`\s*\|")
ADR_FRAME = re.compile(r"`c01/([a-z_]+)`")
BACKTICK_NAME = re.compile(r"`([a-z_]+)`")
MSG_FRAME_COMMENT = re.compile(r'"(?:<capsule_id>/)?([a-z_]+)"')
PATTERN = re.compile(r"`(\^[^`]*\$)`")
LEGACY = re.compile(r"Geant4|\b[Ss]teps? \d+")


def read(path: Path) -> str:
    """Return a UTF-8 text file."""
    return path.read_text(encoding="utf-8")


def adr(number: int) -> Path:
    """Return the path of the ADR with the given number."""
    matches = sorted(DECISIONS.glob(f"ADR-{number:04d}-*.md"))
    if len(matches) != 1:
        raise FileNotFoundError(f"expected one ADR-{number:04d}-*.md, found {len(matches)}")
    return matches[0]


def spec_body() -> str:
    """Return the specification without its changelog."""
    return read(SPEC).split("\n## Changelog", 1)[0]


def section(text: str, number: int) -> str:
    """Return numbered section ``## <number>.`` of the specification."""
    match = re.search(rf"^## {number}\. .*?(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    if not match:
        raise ValueError(f"spec section {number} not found")
    return match.group(0)


def fenced_block(text: str, language: str) -> str:
    """Return the first fenced code block with the given language tag."""
    match = re.search(rf"^```{language}\n(.*?)^```", text, re.MULTILINE | re.DOTALL)
    if not match:
        raise ValueError(f"no ```{language} block found")
    return match.group(1)


def parse_fields(lines: list[str]) -> list[tuple[str, str]]:
    """Return (type, name) of every field line; constants and comments are skipped."""
    fields: list[tuple[str, str]] = []
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or CONSTANT.match(line):
            continue
        match = FIELD.match(line)
        if not match:
            raise ValueError(f"cannot parse message line: {raw!r}")
        fields.append((match.group(1), match.group(2)))
    return fields


def spec_messages() -> dict[str, list[tuple[str, str]]]:
    """Return the message definitions of spec section 5."""
    block = fenced_block(section(spec_body(), 5), "text")
    messages: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in block.splitlines():
        header = MSG_HEADER.match(line.strip())
        if header:
            current = messages.setdefault(header.group(1), [])
        elif current is not None:
            current.append(line)
    return {name: parse_fields(lines) for name, lines in messages.items()}


def package_messages() -> dict[str, list[tuple[str, str]]]:
    """Return the fields of every .msg file in the message package."""
    return {path.stem: parse_fields(read(path).splitlines()) for path in sorted((MSG_PACKAGE / "msg").glob("*.msg"))}


def check_messages() -> list[str]:
    """Compare message fields between the spec and the .msg files."""
    errors: list[str] = []
    in_spec, in_package = spec_messages(), package_messages()
    for name in sorted(set(in_spec) | set(in_package)):
        if name not in in_spec:
            errors.append(f"{name}.msg is not defined in spec section 5")
        elif name not in in_package:
            errors.append(f"{name} in spec section 5 has no .msg file")
        elif in_spec[name] != in_package[name]:
            errors.append(f"{name}: spec fields {in_spec[name]} != .msg fields {in_package[name]}")
    return errors


def topic_table(text: str) -> dict[str, tuple[str, str]]:
    """Return topic -> (message type, QoS) from a Markdown topics table."""
    topics: dict[str, tuple[str, str]] = {}
    for line in text.splitlines():
        match = TOPIC_IN_TABLE.match(line.strip())
        if match:
            cells = [c.strip() for c in match.group(3).split("|")]
            message_type = match.group(2).strip().strip("`").split("/")[-1]
            topics[match.group(1)] = (message_type, cells[-1].lower())
    return topics


def check_topics() -> list[str]:
    """Compare topic names, types and QoS between spec, ADR-0003 and the package README."""
    errors: list[str] = []
    in_spec = topic_table(section(spec_body(), 5))
    in_readme = topic_table(read(MSG_PACKAGE / "README.md"))
    in_adr = set(ADR_TOPIC.findall(read(adr(3))))
    if not in_spec:
        errors.append("no topics found in spec section 5")
    if set(in_spec) != in_adr:
        errors.append(f"topics differ: spec {sorted(in_spec)} vs ADR-0003 {sorted(in_adr)}")
    if set(in_spec) != set(in_readme):
        errors.append(f"topics differ: spec {sorted(in_spec)} vs README {sorted(in_readme)}")
    for topic in sorted(set(in_spec) & set(in_readme)):
        if in_spec[topic] != in_readme[topic]:
            errors.append(f"{topic}: spec (type, QoS) {in_spec[topic]} != README {in_readme[topic]}")
    errors.extend(f"topic outside the cosmic namespace: {t}" for t in in_spec if not t.startswith(TOPIC_NAMESPACE))
    return errors


def spec_frames() -> dict[str, str]:
    """Return pod frame -> parent from the frame table of spec section 3."""
    frames: dict[str, str] = {}
    for line in section(spec_body(), 3).splitlines():
        match = SPEC_FRAME_ROW.match(line.strip())
        if match:
            frames[match.group(1)] = match.group(2).removeprefix(PREFIX_PLACEHOLDER)
    return frames


def check_frames() -> list[str]:
    """Compare pod frames between spec, ADR-0003, ADR-0004 and the .msg comments."""
    errors: list[str] = []
    frames = spec_frames()
    known = set(frames) | {ROOT_FRAME}
    in_adr3 = set(ADR_FRAME.findall(read(adr(3))))
    pod_line = next((ln for ln in read(adr(4)).splitlines() if "The pod frames are" in ln), "")
    in_adr4 = set(BACKTICK_NAME.findall(pod_line.split("The pod frames are", 1)[-1].split(";", 1)[0]))
    if not frames:
        errors.append("no frames found in spec section 3")
    if set(frames) != in_adr3:
        errors.append(f"frames differ: spec {sorted(frames)} vs ADR-0003 {sorted(in_adr3)}")
    if set(frames) != in_adr4:
        errors.append(f"frames differ: spec {sorted(frames)} vs ADR-0004 {sorted(in_adr4)}")
    for frame, parent in frames.items():
        if parent not in known:
            errors.append(f"frame {frame} has unknown parent {parent}")
    for path in sorted((MSG_PACKAGE / "msg").glob("*.msg")):
        for line in read(path).splitlines():
            if line.startswith("#") and "frame_id" in line:
                for name in MSG_FRAME_COMMENT.findall(line):
                    if name not in known:
                        errors.append(f"{path.name}: unknown frame '{name}' in comment")
    return errors


def check_versions() -> list[str]:
    """Check that every place states the same interface version."""
    body = spec_body()
    sources: dict[str, list[str]] = {
        "spec interface version": re.findall(rf"`cosmic_interface {SEMVER}`", body),
        "spec message package": re.findall(rf"`cosmic_sensor_msgs` {SEMVER}", body),
        "spec environment example": re.findall(
            rf'interface_version: "{SEMVER}"', fenced_block(section(body, 7), "yaml")
        ),
        "INTERFACE_VERSION": re.findall(
            rf'INTERFACE_VERSION = "{SEMVER}"', read(MSG_PACKAGE / "msg/DetectorHousekeeping.msg")
        ),
        "package.xml version": re.findall(rf"<version>{SEMVER}</version>", read(MSG_PACKAGE / "package.xml")),
        "package.xml description": re.findall(rf"cosmic_interface {SEMVER}", read(MSG_PACKAGE / "package.xml")),
        "package README": re.findall(rf"`cosmic_interface {SEMVER}`", read(MSG_PACKAGE / "README.md")),
        "cosmic_core INTERFACE_VERSION": re.findall(
            rf'^INTERFACE_VERSION: Final = "{SEMVER}"$', read(CORE_PACKAGE / "__init__.py"), re.MULTILINE
        ),
        "cosmic_core schema versions": re.findall(
            rf'"enum": \[[^\]]*"{SEMVER}"\]', read(CORE_PACKAGE / "schemas/cosmic_environment.schema.json")
        ),
    }
    errors = [
        f"{name}: expected exactly one version, found {found}" for name, found in sources.items() if len(found) != 1
    ]
    versions = {name: found[0] for name, found in sources.items() if len(found) == 1}
    if len(set(versions.values())) > 1:
        errors.append(f"interface versions differ: {versions}")
    return errors


def check_pattern() -> list[str]:
    """Check that spec and ADR-0003 state the same capsule-id pattern."""
    in_spec = {p for p in PATTERN.findall(spec_body()) if "c[0-9]" in p}
    in_adr = {p for p in PATTERN.findall(read(adr(3))) if "c[0-9]" in p}
    if len(in_spec) != 1 or in_spec != in_adr:
        return [f"capsule-id patterns differ: spec {sorted(in_spec)} vs ADR-0003 {sorted(in_adr)}"]
    return []


def check_legacy() -> list[str]:
    """Report Geant4 and "step N" references left in the spec body."""
    errors: list[str] = []
    for line_no, line in enumerate(spec_body().splitlines(), start=1):
        errors.extend(f"docs/spec.md:{line_no}: legacy reference '{m.group(0)}'" for m in LEGACY.finditer(line))
    return errors


CHECKS: dict[str, Callable[[], list[str]]] = {
    "messages": check_messages,
    "topics": check_topics,
    "frames": check_frames,
    "versions": check_versions,
    "pattern": check_pattern,
    "legacy": check_legacy,
}


def main() -> int:
    """Run all checks and return a process exit code."""
    failed = False
    for name, check in CHECKS.items():
        try:
            errors = check()
        except (OSError, ValueError) as exc:
            errors = [f"could not run: {exc}"]
        for error in errors:
            print(f"::error::spec-consistency/{name}: {error}")
        print(f"{name}: {'FAIL' if errors else 'ok'} ({len(errors)} problem(s))")
        failed = failed or bool(errors)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
