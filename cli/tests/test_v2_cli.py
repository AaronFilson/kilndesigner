from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import kilndesigner_cli.main
from kilndesigner.results import read_v2_series, read_v2_summary
from kilndesigner.v2 import KilnSpec, MissingField, V2Report, V2StaticsReport
from kilndesigner_cli.main import app, v2_summary

EXAMPLES = Path(__file__).parents[2] / "examples"
DESIGN2 = EXAMPLES / "design2"
FAST_FIRE = DESIGN2 / "fast-fire.yaml"
OLSEN_24 = DESIGN2 / "olsen-kit-24.yaml"

FIREABLE_DESIGN2 = """\
schema: 2
name: Fireable electric box
mode: user
frame:
  origin: front bottom centre
  zero: {x: chamber.front, y: chamber.y_centre, z: floor}
  front: loading end
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    says: electric chamber
    kind: chamber
    plan: rectangle
    length: {status: user, value: 22.5 in}
    width: {status: user, value: 22.5 in}
    x_from: origin
    y_centre: origin
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: ground
      lining:
        layers:
        - material: {status: user, value: ifb-jm26}
          library: {status: user, value: ifb-jm26}
          thickness: {status: user, value: 4.5 in}
    walls:
      all:
        faces: [all]
        layers:
        - material: {status: user, value: ifb-jm26}
          library: {status: user, value: ifb-jm26}
          thickness: {status: user, value: 4.5 in}
  roof:
    says: vaulted arch roof
    kind: roof
    over: [chamber]
    form: {status: user, value: vault}
    spans: across
    rise: {status: user, value: 4 in}
    z_crown:
      from: floor
      by: {status: user, value: 24 in}
    lining:
      layers:
      - material: {status: user, value: ifb-jm26}
        library: {status: user, value: ifb-jm26}
        thickness: {status: user, value: 4.5 in}
  elements:
    says: heating elements
    kind: elements
    in:
    - {part: chamber, face: left}
    - {part: chamber, face: right}
    power: {status: user, value: 8000 W}
    alloy: {status: user, value: kanthal-a1}
    supply:
      voltage: {status: user, value: 240 V}
      phase: 1
firing:
  draft:
    kinds: [none]
  targets:
    top:
      zone: chamber
      cone: {status: user, value: '10'}
      temperature: {status: user, value: 2345 degF}
"""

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


def test_v2_design_parses_positive_firing_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    design = tmp_path / "minimal.yaml"
    design.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    seen_limits: list[float | None] = []

    def stub_design_spec(
        spec: KilnSpec, *, run_firing: bool = False, firing_limit_s: float | None = None
    ) -> V2Report:
        del run_firing
        seen_limits.append(firing_limit_s)
        return V2Report(id=spec.id, name=spec.name, mode=spec.mode)

    monkeypatch.setattr(kilndesigner_cli.main, "design_spec", stub_design_spec)
    for text, expected in (("4h", 14400.0), ("30 min", 1800.0), ("2min", 120.0)):
        res = runner.invoke(app, ["v2-design", str(design), "--firing-limit", text])
        assert res.exit_code == 0, res.output
        assert seen_limits[-1] == pytest.approx(expected)


def test_v2_design_run_firing_and_firing_limit(tmp_path: Path) -> None:
    design = tmp_path / "fireable.yaml"
    design.write_text(FIREABLE_DESIGN2, encoding="utf-8")

    summary_res = runner.invoke(
        app, ["v2-design", str(design), "--run-firing", "--firing-limit", "2min"]
    )
    assert summary_res.exit_code == 0, summary_res.output
    assert "Fireable electric box (fireable electric box, mode=user)" in summary_res.output
    assert "Statics (cross-section): cold: stands, hot: stands" in summary_res.output
    assert "peak_setting_temperature:" in summary_res.output
    assert "firing_duration: 120 s" in summary_res.output

    json_res = runner.invoke(
        app, ["v2-design", str(design), "--run-firing", "--firing-limit", "2min", "--json"]
    )
    assert json_res.exit_code == 0, json_res.output
    payload = json.loads(json_res.output)
    assert payload["heat"]["completed"] is True
    assert payload["heat"]["numbers"]["firing_duration"] == pytest.approx(120.0)
    assert payload["heat"]["numbers"]["energy_input"] > 0.0
    assert payload["statics"]["stands"] == {"cold": True, "hot": True}


def test_v2_design_rejects_bad_firing_limit(tmp_path: Path) -> None:
    design = tmp_path / "minimal.yaml"
    design.write_text(MINIMAL_DESIGN2, encoding="utf-8")

    for bad_limit in ("-1h", "0 s", "-5 min", "1e400 s", "10 kg", "not-a-duration"):
        res = runner.invoke(
            app, ["v2-design", str(design), "--run-firing", "--firing-limit", bad_limit]
        )
        assert res.exit_code == 2
        assert str(design) in res.stderr


def test_v2_simulate_writes_report_and_parquet_series(tmp_path: Path) -> None:
    design = tmp_path / "fireable.yaml"
    design.write_text(FIREABLE_DESIGN2, encoding="utf-8")
    out_dir = tmp_path / "firing-out"

    res = runner.invoke(
        app,
        ["v2-simulate", str(design), "--out", str(out_dir), "--firing-limit", "2min"],
    )
    assert res.exit_code == 0, res.output
    report_file = out_dir / "v2-report.json"
    summary_file = out_dir / "v2_firing.json"
    series_file = out_dir / "v2_series.parquet"
    assert report_file.is_file()
    assert summary_file.is_file()
    assert series_file.is_file()
    assert f"Wrote {report_file}, {summary_file}, {series_file}" in res.output

    report_data = json.loads(report_file.read_text(encoding="utf-8"))
    assert report_data["heat"]["numbers"]["firing_duration"] == pytest.approx(120.0)

    firing_summary = read_v2_summary(out_dir)
    assert firing_summary.completed is True
    assert firing_summary.duration_s == pytest.approx(120.0)
    assert firing_summary.peak_setting_k > 290.0
    assert firing_summary.step_count > 0

    points = read_v2_series(out_dir)
    assert len(points) > 0
    assert points[-1].time_s == pytest.approx(120.0)
    assert points[0].t_gas_k > 290.0


def test_v2_simulate_refuses_unmodelled_firing_and_bad_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out_fast = tmp_path / "fast-out"
    fast_res = runner.invoke(app, ["v2-simulate", str(FAST_FIRE), "--out", str(out_fast)])
    assert fast_res.exit_code == 2
    assert str(FAST_FIRE) in fast_res.stderr
    assert (out_fast / "v2-report.json").is_file()
    assert not (out_fast / "v2_firing.json").exists()
    assert not (out_fast / "v2_series.parquet").exists()

    minimal = tmp_path / "minimal.yaml"
    minimal.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    out_min = tmp_path / "min-out"
    min_res = runner.invoke(app, ["v2-simulate", str(minimal), "--out", str(out_min)])
    assert min_res.exit_code == 2
    assert str(minimal) in min_res.stderr
    assert (out_min / "v2-report.json").is_file()
    assert not (out_min / "v2_firing.json").exists()

    bad_limit_res = runner.invoke(
        app, ["v2-simulate", str(minimal), "--out", str(tmp_path / "bad"), "--firing-limit", "-1h"]
    )
    assert bad_limit_res.exit_code == 2
    assert "must be a positive duration" in bad_limit_res.stderr

    def stub_no_firing(
        spec: KilnSpec, *, run_firing: bool = True, firing_limit_s: float | None = None
    ) -> tuple[V2Report, None]:
        del run_firing, firing_limit_s
        return V2Report(id=spec.id, name=spec.name, mode=spec.mode), None

    monkeypatch.setattr(kilndesigner_cli.main, "design_spec_with_firing", stub_no_firing)
    out_fallback = tmp_path / "fallback-out"
    fallback_res = runner.invoke(app, ["v2-simulate", str(minimal), "--out", str(out_fallback)])
    assert fallback_res.exit_code == 2
    assert "transient firing is not modelled for this design" in fallback_res.stderr
    assert (out_fallback / "v2-report.json").is_file()


def test_check_validates_schema_2_and_rejects_non_schema_2(tmp_path: Path) -> None:
    v2_fast = runner.invoke(app, ["check", str(FAST_FIRE)])
    assert v2_fast.exit_code == 0, v2_fast.output
    assert "Olsen fast-fire wood kiln (fast-fire) is valid" in v2_fast.output
    assert "Chambers: chamber" in v2_fast.output

    minimal = tmp_path / "minimal.yaml"
    minimal.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    v2_min = runner.invoke(app, ["check", str(minimal)])
    assert v2_min.exit_code == 0, v2_min.output
    assert "Minimal box (minimal box) is valid" in v2_min.output

    bad_v2 = tmp_path / "bad_v2.yaml"
    bad_v2.write_text("schema: 2\nname: x\n", encoding="utf-8")
    r_bad_v2 = runner.invoke(app, ["check", str(bad_v2)])
    assert r_bad_v2.exit_code == 2
    assert "the design is not valid" in r_bad_v2.stderr

    bad_yaml = tmp_path / "bad_yaml.yaml"
    bad_yaml.write_text("name: [unclosed\n", encoding="utf-8")
    r_bad_yaml = runner.invoke(app, ["check", str(bad_yaml)])
    assert r_bad_yaml.exit_code == 2
    assert "the design is not valid" in r_bad_yaml.stderr

    v1 = tmp_path / "v1.yaml"
    v1.write_text("schema: 1\nname: Legacy kiln\n", encoding="utf-8")
    r_v1 = runner.invoke(app, ["check", str(v1)])
    assert r_v1.exit_code == 2
    assert "the design is not valid" in r_v1.stderr
