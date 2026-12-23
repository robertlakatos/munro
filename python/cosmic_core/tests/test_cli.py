"""Command-line interface ``cosmic-config``."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from cosmic_core import cli, config

DATA = Path(__file__).parent / "data" / "config"
VALID = DATA / "valid" / "spec_example.yaml"
INVALID = DATA / "invalid" / "several_rules.yaml"


def test_check_valid(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", str(VALID)]) == cli.EXIT_OK
    assert capsys.readouterr().out == f"{VALID}: ok\n"


def test_check_invalid_reports_every_problem(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["check", str(VALID), str(INVALID)]) == cli.EXIT_INVALID
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"{VALID}: ok"
    assert lines[1] == f"{INVALID}: INVALID (3 problem(s))"
    assert [line.split(":")[0].strip() for line in lines[2:]] == [
        "site.latitude_deg",
        "capsules.unique",
        "simulation.rng_seed",
    ]


def test_usage_errors(capsys: pytest.CaptureFixture[str]) -> None:
    for argv in ([], ["check"], ["frobnicate"]):
        with pytest.raises(SystemExit) as caught:
            cli.main(argv)
        assert caught.value.code == 2
    assert "usage: cosmic-config" in capsys.readouterr().err


def test_schema_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["schema"]) == cli.EXIT_OK
    assert json.loads(capsys.readouterr().out) == config.schema()


def test_module_entry_point() -> None:
    result = subprocess.run(  # noqa: S603  (fixed arguments)
        [sys.executable, "-m", "cosmic_core.cli", "check", str(INVALID)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == cli.EXIT_INVALID
    assert "INVALID" in result.stdout
