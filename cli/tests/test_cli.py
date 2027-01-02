from __future__ import annotations

import importlib
import io
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

import kilndesigner_cli.main
from kilndesigner_cli.main import app

DESIGN2 = Path(__file__).parents[2] / "examples" / "archive" / "design2"
FAST_FIRE = DESIGN2 / "fast-fire.yaml"
runner = CliRunner()


def test_check_accepts_a_valid_design() -> None:
    result = runner.invoke(app, ["check", str(FAST_FIRE)])
    assert result.exit_code == 0, result.output
    assert "is valid" in result.output


@pytest.mark.slow
@pytest.mark.geometry
def test_kiln_builds_a_resolved_kiln(tmp_path: Path) -> None:
    design = Path(__file__).parents[2] / "examples" / "resolved" / "skutt-km-1227-3.yaml"
    result = runner.invoke(app, ["kiln", str(design), "--out", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "| Opening width | 28 in | 28.08 in | agrees |" in result.output
    assert (tmp_path / "drawing.pdf").exists()
    assert (tmp_path / "kiln.step").exists()


def test_check_rejects_an_invalid_design(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema: 2\nname: x\n", encoding="utf-8")
    result = runner.invoke(app, ["check", str(bad)])
    assert result.exit_code == 2
    assert "the design is not valid" in result.stderr

    bad_yaml = tmp_path / "bad_yaml.yaml"
    bad_yaml.write_text("name: [unclosed\n", encoding="utf-8")
    r_yaml = runner.invoke(app, ["check", str(bad_yaml)])
    assert r_yaml.exit_code == 2
    assert "the design is not valid" in r_yaml.stderr

    v1 = tmp_path / "v1.yaml"
    v1.write_text("schema: 1\nname: x\n", encoding="utf-8")
    r_v1 = runner.invoke(app, ["check", str(v1)])
    assert r_v1.exit_code == 2
    assert "the design is not valid" in r_v1.stderr


def test_schema_is_json() -> None:
    result = runner.invoke(app, ["schema"])
    assert result.exit_code == 0
    schema = json.loads(result.output)
    assert schema["title"] == "Design"
    assert "schema" in schema["properties"]
    assert "parts" in schema["required"]


def test_importing_the_cli_switches_the_console_to_utf8(monkeypatch: pytest.MonkeyPatch) -> None:
    # A Windows console defaults to a code page with no Ω; a captured stream can't be switched.
    console = io.BytesIO()
    stdout = io.TextIOWrapper(console, encoding="cp1252", newline="\n")  # the same on Windows
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", io.StringIO())
    importlib.reload(kilndesigner_cli.main)
    assert stdout.encoding == "utf-8"
    stdout.write("12.3 Ω\n")
    stdout.flush()
    assert console.getvalue() == "12.3 Ω\n".encode()
