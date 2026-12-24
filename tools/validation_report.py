#!/usr/bin/env python3
"""Run the reference checks of ``physics/validation/`` and write ``docs/validation/report.md`` (T10).

Example (from ``python/``)::

    uv run python ../physics/validation/reference_data.py fetch     # once: download-only datasets
    uv run python ../tools/validation_report.py --tables-root ..

The report lists every check with model value, reference value, deviation, tolerance and verdict, embeds
the figures (``docs/validation/figures/*.svg``) and summarises the golden data of ``tests/golden/``,
including the effect of people near a pod (ADR-0001). The exit code is 1 if any check fails without a
deviation recorded in ``QUESTIONS.md``.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "physics" / "validation"))

import validation_checks as vc  # noqa: E402

from cosmic_emulator.tables import ENERGY_THRESHOLD_FILE, read_energy_threshold_tables  # noqa: E402

#: Scenes with people and the scene they are compared with (the same pod without people).
PEOPLE_SCENES: Final = ("person_near_detector", "crowd")
BASELINE_SCENE: Final = "open_sky"


def _cell(text: str) -> str:
    return text.replace("|", "\\|") if text else "—"


def checks_table(section: vc.Section) -> list[str]:
    """Markdown table of a section's checks."""
    lines = [
        "| Check | Quantity | Model | Reference | Deviation | Tolerance | Verdict |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for check in section.checks:
        verdict = check.status.value
        if check.question:
            verdict += f" (see {check.question})" if check.status is vc.Status.PASS else f" ({check.question})"
        lines.append(
            "| "
            + " | ".join(
                _cell(text)
                for text in (
                    check.check_id,
                    check.title,
                    check.model,
                    check.reference,
                    check.deviation,
                    check.tolerance,
                    verdict,
                )
            )
            + " |"
        )
    notes = [f"- **{check.check_id}:** {check.note}" for check in section.checks if check.note]
    return lines + (["", *notes] if notes else [])


def load_golden(golden_dir: Path) -> dict[str, dict[str, Any]]:
    """Golden records by scene name."""
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(golden_dir.glob("*.json"))}


def golden_section(golden: dict[str, dict[str, Any]]) -> list[str]:
    """Summary of the golden data and the effect of people near the pod."""
    lines = [
        "## Golden data (`tests/golden/`)",
        "",
        "Expected rates of every test scene at the suggested pod positions, by deterministic quadrature of the models "
        "above (`tools/make_golden.py`); `python/cosmic_emulator/tests/test_golden.py` requires the emulator's Monte "
        "Carlo to agree within 4σ (Poisson or binomial variance plus the quadrature uncertainty, the difference of a "
        "fine and a coarse quadrature). *Accepted*: lines crossing a bar in all three planes; *reached*: of those, "
        "muons with enough energy for the material above (`MuonTruth.reached_detector`). No line above θ ≈ 60° "
        "crosses all three planes.",
        "",
        "| Scene | Pod | Accepted (Hz) | Reached (Hz) | Transmission | Neutron pulses (Hz) | R86 (m) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for scene, record in golden.items():
        for capsule_id, capsule in record["capsules"].items():
            muon = capsule["muon"]
            neutron = capsule["neutron"]
            lines.append(
                f"| {scene} | {capsule_id} | {vc.g4(muon['accepted_rate_hz'])} ± {muon['accepted_rate_unc_hz']:.1g} "
                f"| {vc.g4(muon['reached_rate_hz'])} ± {muon['reached_rate_unc_hz']:.1g} "
                f"| {muon['reached_rate_hz'] / muon['accepted_rate_hz']:.4f} "
                f"| {vc.g4(neutron['pulse_rate_hz']) if neutron else '—'} "
                f"| {vc.g4(neutron['footprint_radius_m']) if neutron else '—'} |"
            )
    lines += ["", *people_section(golden)]
    return lines


def people_section(golden: dict[str, dict[str, Any]]) -> list[str]:
    """Effect of people (water cylinders, QUESTIONS.md Q17) on the pod's rates, against the open sky."""
    if BASELINE_SCENE not in golden or not all(scene in golden for scene in PEOPLE_SCENES):
        return []
    base = golden[BASELINE_SCENE]["capsules"]["c01"]
    lines = [
        "### Effect of people near a pod (ADR-0001)",
        "",
        "Both scenes keep the open-sky pod at (0, 0); people are 1.8 m water cylinders (Q17). The difference of the "
        "reached rate is computed from the same quadrature, so its uncertainty is that of the people's own shadow, "
        "not the sum of both quadrature uncertainties.",
        "",
        "| Scene | Reached (Hz) | Change against open sky | Largest change of a bin transmission "
        "| Neutron rate change |",
        "| --- | --- | --- | --- | --- |",
    ]
    for scene in PEOPLE_SCENES:
        capsule = golden[scene]["capsules"]["c01"]
        reached = capsule["muon"]["reached_rate_hz"]
        change = reached / base["muon"]["reached_rate_hz"] - 1.0
        worst = max(
            (
                abs(bin_["transmission"] - base_bin["transmission"])
                for bin_, base_bin in zip(capsule["muon"]["bins"], base["muon"]["bins"], strict=True)
            ),
            default=0.0,
        )
        neutron_change = (
            capsule["neutron"]["expected_rate_hz"] / base["neutron"]["expected_rate_hz"] - 1.0
            if capsule["neutron"] and base["neutron"]
            else math.nan
        )
        lines.append(
            f"| {scene} | {vc.g4(reached)} | {100.0 * change:+.3f} % | {worst:.2e} | {100.0 * neutron_change:+.1f} % |"
        )
    lines += [
        "",
        "**Result.** People standing 1–8 m from a pod change its muon rate by less than 0.1 %: below θ ≈ 60°, "
        "where the pod accepts muons, they cover a negligible solid angle. A person standing over a pod is not a v0 "
        "scene and is not quantified here. The neutron model of v0 "
        "ignores every prim except the terrain (`docs/physics_models.md` §4.7), so people do not change the neutron "
        "rate; their real effect (hydrogen near the module) is not modelled and is recorded as Q47.",
    ]
    return lines


def render(sections: list[vc.Section], golden: dict[str, dict[str, Any]]) -> str:
    """The Markdown report."""
    checks = [check for section in sections for check in section.checks]
    counts = {status: sum(check.status is status for check in checks) for status in vc.Status}
    lines = [
        "# Validation report (T10)",
        "",
        "Generated by `tools/validation_report.py` from `physics/validation/` and `tests/golden/`; "
        "do not edit by hand.",
        "The reference datasets and their terms are described in `physics/reference/`. Tolerances are proposed in "
        "QUESTIONS.md Q43; deviations beyond them are explained in Q44–Q45. No Geant4, PROPOSAL or OpenMC result is "
        "used (ADR-0005).",
        "",
        "| Verdict | Checks |",
        "| --- | --- |",
        *[f"| {status.value} | {count} |" for status, count in counts.items() if count],
        "",
    ]
    for section in sections:
        lines += [f"## {section.section_id} {section.title}", "", section.intro, "", *checks_table(section), ""]
        for figure in section.figures:
            lines += [f"![{figure.caption}]({figure.file})", "", f"*{figure.caption}*", ""]
    lines += golden_section(golden)
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    """Run the checks, write the report and return 1 if any check fails."""
    parser = argparse.ArgumentParser(description="Run the T10 reference checks and write the validation report.")
    parser.add_argument("--tables-root", type=Path, default=REPO_ROOT, help="directory that contains tables/")
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "docs" / "validation", help="report directory")
    parser.add_argument("--golden", type=Path, default=REPO_ROOT / "tests" / "golden", help="golden data directory")
    args = parser.parse_args(argv)
    tables = read_energy_threshold_tables(args.tables_root / "tables" / ENERGY_THRESHOLD_FILE)
    sections = vc.run_all(tables, args.out / "figures")
    report = render(sections, load_golden(args.golden))
    (args.out / "report.md").write_text(report, encoding="utf-8")
    failed = [check for section in sections for check in section.checks if check.status is vc.Status.FAIL]
    for check in failed:
        print(
            f"FAIL {check.check_id}: {check.title}: model {check.model}, reference {check.reference}", file=sys.stderr
        )
    print(f"{args.out / 'report.md'}: {len(failed)} failed checks")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
