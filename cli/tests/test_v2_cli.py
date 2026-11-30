from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from kilndesigner.v2 import MissingField, V2Report, V2StaticsReport
from kilndesigner_cli.main import app, v2_summary

DESIGN2 = Path(__file__).parents[2] / "examples" / "design2"
FAST_FIRE = DESIGN2 / "fast-fire.yaml"
OLSEN_24 = DESIGN2 / "olsen-kit-24.yaml"

MINIMAL_DESIGN2 = """\
schema: 2
name: Minimal box
mode: user
frame:
  origin: front bottom centre
  zero: {x: chamber.front, y: chamber.y_centre, z: floor}
  front: loading end
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    says: minimal test chamber
    kind: chamber
    plan: {status: user, value: rectangle}
    length: {status: user, value: 24 in}
    width: {status: user, value: 24 in}
    x_from: origin
    y_centre: origin
    z_top: {from: floor, by: {status: user, value: 24 in}}
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: ground
"""

runner = CliRunner()


def test_v2_check_accepts_reference_designs() -> None:
    fast = runner.invoke(app, ["v2-check", str(FAST_FIRE)])
    assert fast.exit_code == 0, fast.output
    assert "Olsen fast-fire wood kiln (fast-fire) is valid" in fast.output
    assert "Chambers: chamber" in fast.output
    assert "Roofs:    arch" in fast.output
    assert "Fuels:    wood" in fast.output
    assert "Missing (" in fast.output

    olsen = runner.invoke(app, ["v2-check", str(OLSEN_24)])
    assert olsen.exit_code == 0, olsen.output
    assert "Olsen 24 kit (olsen-kit-24) is valid" in olsen.output


def test_v2_check_reports_no_missing_when_clean(tmp_path: Path) -> None:
    path = tmp_path / "minimal.yaml"
    path.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    result = runner.invoke(app, ["v2-check", str(path)])
    assert result.exit_code == 0, result.output
    assert "Minimal box (minimal box) is valid" in result.output
    assert "Roofs:    none" in result.output
    assert "Fuels:    none" in result.output
    assert "Missing:  none" in result.output


def test_v2_check_rejects_invalid_yaml_and_schema(tmp_path: Path) -> None:
    bad_yaml = tmp_path / "bad_yaml.yaml"
    bad_yaml.write_text("name: [unclosed\n", encoding="utf-8")
    r1 = runner.invoke(app, ["v2-check", str(bad_yaml)])
    assert r1.exit_code == 2
    assert "the design is not valid" in r1.stderr

    bad_schema = tmp_path / "bad_schema.yaml"
    bad_schema.write_text("schema: 2\nname: x\n", encoding="utf-8")
    r2 = runner.invoke(app, ["v2-check", str(bad_schema)])
    assert r2.exit_code == 2
    assert "the design is not valid" in r2.stderr

    dup_key = tmp_path / "dup.yaml"
    dup_key.write_text("schema: 2\nname: x\nname: y\n", encoding="utf-8")
    r3 = runner.invoke(app, ["v2-check", str(dup_key)])
    assert r3.exit_code == 2
    assert "the design is not valid" in r3.stderr


def test_v2_design_prints_human_summary() -> None:
    fast = runner.invoke(app, ["v2-design", str(FAST_FIRE)])
    assert fast.exit_code == 0, fast.output
    assert "Olsen fast-fire wood kiln (fast-fire, mode=reference)" in fast.output
    assert "Statics (cross-section): cold: stands, hot: stands" in fast.output
    assert "Heat (" in fast.output
    assert "m**3" in fast.output
    assert "Steps (provenance):" in fast.output
    assert "Missing (" in fast.output

    olsen = runner.invoke(app, ["v2-design", str(OLSEN_24)])
    assert olsen.exit_code == 0, olsen.output
    assert "Olsen 24 kit (olsen-kit-24, mode=reference)" in olsen.output
    assert "cold: not modelled" in olsen.output


def test_v2_design_json_and_out_options(tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    res_out = runner.invoke(app, ["v2-design", str(FAST_FIRE), "--out", str(out_dir)])
    assert res_out.exit_code == 0, res_out.output
    report_file = out_dir / "v2-report.json"
    assert report_file.is_file()
    assert f"Wrote {report_file}" in res_out.output
    data = json.loads(report_file.read_text(encoding="utf-8"))
    assert data["id"] == "fast-fire"
    assert data["statics"]["stands"] == {"cold": True, "hot": True}
    assert data["heat"]["numbers"]["volume"] > 0

    res_json = runner.invoke(app, ["v2-design", str(FAST_FIRE), "--json"])
    assert res_json.exit_code == 0, res_json.output
    parsed = json.loads(res_json.output)
    assert parsed == data


def test_v2_design_rejects_invalid_file(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("schema: 2\nname: x\n", encoding="utf-8")
    result = runner.invoke(app, ["v2-design", str(bad)])
    assert result.exit_code == 2
    assert "the design is not valid" in result.stderr


def test_v2_summary_handles_unmodelled_failing_and_clean_reports() -> None:
    unmodelled = V2Report(id="u", name="Unmodelled", mode="user")
    text = v2_summary(unmodelled)
    assert "Statics:  not modelled" in text
    assert "Heat:     not modelled" in text
    assert "Missing:  none" in text

    failing = V2Report(
        id="f",
        name="Failing",
        mode="user",
        statics=V2StaticsReport(
            kind="arch",
            stands={"cold": False},
            numbers={"ratio": 1.25},
            units={},
        ),
        missing=(MissingField(path="heat", reason="no fuel"),),
    )
    failing_text = v2_summary(failing)
    assert "Statics (arch): cold: fails" in failing_text
    assert "    ratio: 1.25" in failing_text
    assert "    heat: no fuel" in failing_text
