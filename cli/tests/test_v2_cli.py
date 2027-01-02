from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import kilndesigner_cli.main
from kilndesigner.results import read_v2_series, read_v2_summary
from kilndesigner.v2 import (
    FiringSchedule,
    KilnSpec,
    MissingField,
    V2Report,
    V2StaticsReport,
)
from kilndesigner_cli.main import app, v2_summary

EXAMPLES = Path(__file__).parents[2] / "examples"
DESIGN2 = EXAMPLES / "archive" / "design2"
FAST_FIRE = DESIGN2 / "fast-fire.yaml"
OLSEN_24 = DESIGN2 / "olsen-kit-24.yaml"
ROUND_ELECTRIC = DESIGN2 / "example-round-electric.yaml"
GAS_CROSSDRAFT = DESIGN2 / "example-gas-crossdraft.yaml"
PNW_HYBRID = DESIGN2 / "pnw-hybrid-crossdraft.yaml"
CASTABLE_TEST = DESIGN2 / "example-diy-castable-test-kiln.yaml"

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


def test_v2_design_checks_option(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text_res = runner.invoke(app, ["v2-design", str(OLSEN_24), "--checks"])
    assert text_res.exit_code == 0, text_res.output
    assert "Engineering checks (" in text_res.output
    assert "STATICS_UNMODELLED" in text_res.output

    out_dir = tmp_path / "checks-out"
    json_res = runner.invoke(
        app, ["v2-design", str(FAST_FIRE), "--checks", "--json", "--out", str(out_dir)]
    )
    assert json_res.exit_code == 0, json_res.output
    parsed = json.loads(json_res.output)
    assert isinstance(parsed["checks"], list)
    assert parsed["checks"]
    assert {"code", "severity", "category", "title", "detail"} <= parsed["checks"][0].keys()
    assert json.loads((out_dir / "v2-report.json").read_text(encoding="utf-8")) == parsed

    plain_json = json.loads(runner.invoke(app, ["v2-design", str(FAST_FIRE), "--json"]).output)
    assert "checks" not in plain_json

    def _no_checks(spec: KilnSpec, report: V2Report) -> tuple[()]:
        del spec, report
        return ()

    monkeypatch.setattr(kilndesigner_cli.main, "checks_from_report", _no_checks)
    empty_res = runner.invoke(app, ["v2-design", str(FAST_FIRE), "--checks"])
    assert empty_res.exit_code == 0, empty_res.output
    assert "Engineering checks (0): none" in empty_res.output


def test_v2_catalog_lists_filters_and_handles_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    full = runner.invoke(app, ["v2-catalog"])
    assert full.exit_code == 0, full.output
    assert "Design2 catalog (" in full.output
    assert "[reference] fast-fire" in full.output
    assert "[template] template-electric-front-loader" in full.output

    filtered_json = runner.invoke(
        app,
        [
            "v2-catalog",
            "--category",
            "template",
            "--fuel",
            "electric",
            "--search",
            "front-loader",
            "--json",
        ],
    )
    assert filtered_json.exit_code == 0, filtered_json.output
    payload = json.loads(filtered_json.output)
    assert payload["count"] >= 1
    assert all(e["category"] == "template" for e in payload["entries"])
    assert any(e["id"] == "template-electric-front-loader" for e in payload["entries"])

    via_parent = runner.invoke(
        app, ["v2-catalog", "--examples-dir", str(EXAMPLES), "--search", "fast-fire"]
    )
    assert via_parent.exit_code == 0, via_parent.output
    assert "fast-fire" in via_parent.output

    via_direct = runner.invoke(
        app, ["v2-catalog", "--examples-dir", str(DESIGN2), "--search", "fast-fire"]
    )
    assert via_direct.exit_code == 0, via_direct.output
    assert "fast-fire" in via_direct.output

    no_match = runner.invoke(app, ["v2-catalog", "--search", "definitely-no-such-kiln-999"])
    assert no_match.exit_code == 0
    assert "No design2 catalog entries found." in no_match.output

    missing_dir = tmp_path / "does-not-exist"
    miss_text = runner.invoke(app, ["v2-catalog", "--examples-dir", str(missing_dir)])
    assert miss_text.exit_code == 0
    assert "No design2 catalog found" in miss_text.output

    miss_json = runner.invoke(app, ["v2-catalog", "--examples-dir", str(missing_dir), "--json"])
    assert miss_json.exit_code == 0
    miss_payload = json.loads(miss_json.output)
    assert miss_payload["entries"] == []
    assert miss_payload["count"] == 0
    assert "note" in miss_payload

    synth = tmp_path / "synth_examples"
    d2 = synth / "design2"
    d2.mkdir(parents=True)
    (d2 / "template-parent.yaml").write_text(
        """\
schema: 2
name: Parent Template
mode: user
parts:
  ignored_non_dict: just-a-string
  chamber:
    kind: chamber
  roof:
    kind: roof
    form: {readings: [{value: dome, taken: true}, {value: vault}]}
  wood:
    kind: fuel
    fuel: {value: wood}
firing:
  targets:
    not_dict: skip
    no_cone: {}
    mid: {during: firing, cone: {readings: [{value: "06"}]}}
    end: {cone: "10"}
""",
        encoding="utf-8",
    )
    (d2 / "user-child.yaml").write_text(
        """\
schema: 2
name: Child User Kiln
mode: user
follows: template-parent
parts:
  elements:
    kind: elements
firing:
  targets:
    end: {during: soak, cone: {value: "11"}}
""",
        encoding="utf-8",
    )
    (d2 / "ref-kiln.yaml").write_text(
        """\
schema: 2
mode: reference
parts:
  fuel_a:
    kind: fuel
    fuel: {readings: [{note: empty}, {value: propane}]}
  roof_a:
    kind: roof
    form: {readings: [{note: no-value}]}
firing: not_a_dict
""",
        encoding="utf-8",
    )
    (d2 / "fallback-cone.yaml").write_text(
        """\
schema: 2
name: Fallback Cone Kiln
mode: user
firing:
  targets:
    hold: {during: soak, cone: {value: "11"}}
""",
        encoding="utf-8",
    )
    (d2 / "cyclic-a.yaml").write_text("schema: 2\nfollows: cyclic-b\n", encoding="utf-8")
    (d2 / "cyclic-b.yaml").write_text("schema: 2\nfollows: cyclic-a\n", encoding="utf-8")
    (d2 / "missing-parent.yaml").write_text("schema: 2\nfollows: nonexistent\n", encoding="utf-8")
    (d2 / "nondict.yaml").write_text("- not a mapping\n", encoding="utf-8")
    (d2 / "follows-nondict.yaml").write_text("schema: 2\nfollows: nondict\n", encoding="utf-8")

    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(synth))
    synth_res = runner.invoke(app, ["v2-catalog", "--json"])
    assert synth_res.exit_code == 0, synth_res.output
    entries_by_id = {e["id"]: e for e in json.loads(synth_res.output)["entries"]}
    assert "nondict" not in entries_by_id
    assert entries_by_id["template-parent"]["category"] == "template"
    assert entries_by_id["template-parent"]["roof_forms"] == ["dome"]
    assert entries_by_id["template-parent"]["target_cone"] == "10"
    assert entries_by_id["user-child"]["category"] == "user"
    assert entries_by_id["user-child"]["fuels"] == ["wood", "electric"]
    assert entries_by_id["user-child"]["target_cone"] == "06"
    assert entries_by_id["fallback-cone"]["target_cone"] == "11"
    assert entries_by_id["ref-kiln"]["category"] == "reference"
    assert entries_by_id["ref-kiln"]["name"] == "ref-kiln"
    assert entries_by_id["ref-kiln"]["fuels"] == ["propane"]
    assert entries_by_id["cyclic-a"]["id"] == "cyclic-a"
    assert entries_by_id["missing-parent"]["id"] == "missing-parent"
    assert entries_by_id["follows-nondict"]["id"] == "follows-nondict"


def test_v2_geometry_summary_json_and_svg(tmp_path: Path) -> None:
    text_res = runner.invoke(app, ["v2-geometry", str(FAST_FIRE)])
    assert text_res.exit_code == 0, text_res.output
    assert "Chambers:" in text_res.output
    assert "Roofs:" in text_res.output
    assert "Fireboxes:" in text_res.output
    assert "Bag walls:" in text_res.output
    assert "Chimneys:" in text_res.output
    assert "Plan bounds (m):" in text_res.output
    assert "Section bounds (m):" in text_res.output
    assert "Dimensions (" in text_res.output

    svg_path = tmp_path / "nested" / "fast-fire.svg"
    json_res = runner.invoke(app, ["v2-geometry", str(FAST_FIRE), "--json", "--svg", str(svg_path)])
    assert json_res.exit_code == 0, json_res.output
    preview = json.loads(json_res.output)
    assert preview["id"] == "fast-fire"
    assert preview["units"] == "m"
    assert len(preview["chambers"]) == 1
    assert svg_path.is_file()
    assert "<svg" in svg_path.read_text(encoding="utf-8")

    # Minimal design with incomplete geometry covers "Dimensions: none" and "Missing ("
    no_dim = tmp_path / "nodim.yaml"
    no_dim.write_text(
        """\
schema: 2
name: Unbounded box
mode: user
frame:
  origin: front bottom centre
  zero: {x: chamber.front, y: chamber.y_centre, z: floor}
  front: loading end
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    kind: chamber
    plan: rectangle
    length: {not_given: {kind: not-printed, says: 'not given'}}
    width: {not_given: {kind: not-printed, says: 'not given'}}
    x_from: origin
    y_centre: origin
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: ground
""",
        encoding="utf-8",
    )
    svg2 = tmp_path / "nodim.svg"
    nodim_res = runner.invoke(app, ["v2-geometry", str(no_dim), "--svg", str(svg2)])
    assert nodim_res.exit_code == 0, nodim_res.output
    assert "Dimensions: none" in nodim_res.output
    assert "Missing (" in nodim_res.output
    assert f"Wrote {svg2}" in nodim_res.output

    clean = tmp_path / "clean.yaml"
    clean.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    clean_res = runner.invoke(app, ["v2-geometry", str(clean)])
    assert clean_res.exit_code == 0, clean_res.output
    assert "Missing (" not in clean_res.output


def test_v2_bom_summary_json_and_castables(tmp_path: Path) -> None:
    text_res = runner.invoke(app, ["v2-bom", str(FAST_FIRE)])
    assert text_res.exit_code == 0, text_res.output
    assert "Bill of Materials" in text_res.output
    assert "Total bricks:" in text_res.output
    assert "(+10% waste)" in text_res.output
    assert "Total mass:" in text_res.output
    assert "Total volume:" in text_res.output
    assert "Material totals:" in text_res.output

    json_res = runner.invoke(app, ["v2-bom", str(FAST_FIRE), "--json"])
    assert json_res.exit_code == 0, json_res.output
    bom_data = json.loads(json_res.output)
    assert bom_data["id"] == "fast-fire"
    assert bom_data["total_bricks_with_waste"] >= bom_data["total_bricks"] > 0

    castable_kiln = DESIGN2 / "example-diy-castable-test-kiln.yaml"
    cast_res = runner.invoke(app, ["v2-bom", str(castable_kiln)])
    assert cast_res.exit_code == 0, cast_res.output
    assert "Castable batches:" in cast_res.output
    assert "25 kg bags" in cast_res.output

    minimal = tmp_path / "minimal.yaml"
    minimal.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    min_res = runner.invoke(app, ["v2-bom", str(minimal)])
    assert min_res.exit_code == 0, min_res.output
    assert "Total bricks: 0 net / 0 (+10% waste)" in min_res.output


def test_v2_plan_writes_html_svg_and_summary(tmp_path: Path) -> None:
    html_out = tmp_path / "plans" / "fast-fire.html"
    svg_out = tmp_path / "plans" / "fast-fire.svg"
    res_both = runner.invoke(
        app, ["v2-plan", str(FAST_FIRE), "--out", str(html_out), "--svg", str(svg_out)]
    )
    assert res_both.exit_code == 0, res_both.output
    assert f"Wrote {svg_out}" in res_both.output
    assert f"Wrote {html_out}" in res_both.output
    assert "<!DOCTYPE html>" in html_out.read_text(encoding="utf-8")
    assert "<svg" in svg_out.read_text(encoding="utf-8")

    svg_via_out = tmp_path / "via-out.svg"
    res_svg_out = runner.invoke(app, ["v2-plan", str(FAST_FIRE), "--out", str(svg_via_out)])
    assert res_svg_out.exit_code == 0, res_svg_out.output
    assert f"Wrote {svg_via_out}" in res_svg_out.output
    assert "<svg" in svg_via_out.read_text(encoding="utf-8")

    summary_res = runner.invoke(app, ["v2-plan", str(FAST_FIRE)])
    assert summary_res.exit_code == 0, summary_res.output
    assert "build plan summary:" in summary_res.output


def test_v2_compare_text_and_json(tmp_path: Path) -> None:
    text_res = runner.invoke(app, ["v2-compare", str(FAST_FIRE), str(OLSEN_24)])
    assert text_res.exit_code == 0, text_res.output
    assert "Compare:" in text_res.output
    assert "Statics (Left | Right):" in text_res.output
    assert "cold: stands | not modelled" in text_res.output
    assert "hot: stands | not modelled" in text_res.output
    assert "Heat metrics:" in text_res.output
    assert "BOM:" in text_res.output
    assert "total_bricks (net):" in text_res.output
    assert "total_mass_kg:" in text_res.output

    json_res = runner.invoke(app, ["v2-compare", str(FAST_FIRE), str(OLSEN_24), "--json"])
    assert json_res.exit_code == 0, json_res.output
    cmp_data = json.loads(json_res.output)
    assert cmp_data["left"]["id"] == "fast-fire"
    assert cmp_data["right"]["id"] == "olsen-kit-24"
    assert cmp_data["delta"]["statics"]["changed"] is True
    assert "volume" in cmp_data["delta"]["heat"]
    assert "total_bricks" in cmp_data["delta"]["bom"]

    minimal = tmp_path / "minimal.yaml"
    minimal.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    min_cmp = runner.invoke(app, ["v2-compare", str(minimal), str(minimal)])
    assert min_cmp.exit_code == 0, min_cmp.output
    assert "Heat metrics: none" in min_cmp.output


def test_v2_hardware_electric_gas_wood_and_options(tmp_path: Path) -> None:
    # Electric round kiln (flat lid, no bands) covers NEC electric sizing & no steel restraint
    round_text = runner.invoke(app, ["v2-hardware", str(ROUND_ELECTRIC)])
    assert round_text.exit_code == 0, round_text.output
    assert "Hardware & Supply Sizing" in round_text.output
    assert "Steel Restraint: none required" in round_text.output
    assert "Electric Element / NEC Supply" in round_text.output
    assert "NEC supply:" in round_text.output
    assert "Gas Burner / Propane Tank Supply: none" in round_text.output

    # Round kiln with iron-bands restraint covers circular steel bands output
    banded_round = tmp_path / "banded_round.yaml"
    banded_round.write_text(
        """\
schema: 2
name: Banded round dome kiln
mode: user
frame:
  origin: axis bottom centre
  zero: {x: chamber.x_centre, y: chamber.y_centre, z: floor}
  front: door
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    kind: chamber
    plan: circle
    diameter: 30 in
    x_centre: origin
    y_centre: origin
    z_top: {from: floor, by: 27 in}
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: ground
  roof:
    kind: roof
    over: [chamber]
    form: dome
    rise: 6 in
  bands:
    kind: restraint
    holds: [chamber]
    by: iron-bands
  elements:
    kind: elements
    in:
    - {part: chamber, face: wall}
    power: 9600 W
    alloy: kanthal-a1
""",
        encoding="utf-8",
    )
    banded_res = runner.invoke(app, ["v2-hardware", str(banded_round)])
    assert banded_res.exit_code == 0, banded_res.output
    assert "Steel Restraint (circular_bands" in banded_res.output
    assert "Bands:" in banded_res.output

    # Custom --voltage and --phases on an electric kiln without hardcoded supply voltage
    custom_el = tmp_path / "custom_electric.yaml"
    custom_el.write_text(
        """\
schema: 2
name: Custom 3-phase electric
mode: user
frame:
  origin: front bottom centre
  zero: {x: chamber.front, y: chamber.y_centre, z: floor}
  front: loading end
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    kind: chamber
    plan: rectangle
    length: 24 in
    width: 24 in
    x_from: origin
    y_centre: origin
    z_top: {from: floor, by: 24 in}
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: ground
  elements:
    kind: elements
    in:
    - {part: chamber, face: left}
    - {part: chamber, face: right}
    power: 12000 W
    alloy: kanthal-a1
""",
        encoding="utf-8",
    )
    el_json_res = runner.invoke(
        app,
        ["v2-hardware", str(custom_el), "--voltage", "208", "--phases", "3", "--json"],
    )
    assert el_json_res.exit_code == 0, el_json_res.output
    el_data = json.loads(el_json_res.output)
    assert el_data["firing_kind"] == "electric"
    assert el_data["electric"]["voltage_v"] == pytest.approx(208.0)
    assert el_data["electric"]["phases"] == 3
    assert el_data["electric"]["breaker_amps"] > 0

    # Gas cross-draft kiln covers buckstays, tie rods, burners, 100-lb cylinders, and ASME tank
    gas_text = runner.invoke(app, ["v2-hardware", str(GAS_CROSSDRAFT)])
    assert gas_text.exit_code == 0, gas_text.output
    assert "Steel Restraint (" in gas_text.output
    assert "Buckstays:" in gas_text.output
    assert "Tie rods:" in gas_text.output
    assert "Electric Element / NEC Supply: none" in gas_text.output
    assert "Gas Burner / Propane Tank Supply (propane):" in gas_text.output
    assert "100 lb cyls:" in gas_text.output
    assert "ASME tank:" in gas_text.output

    gas_cold = json.loads(
        runner.invoke(
            app, ["v2-hardware", str(GAS_CROSSDRAFT), "--ambient-temp-f", "0", "--json"]
        ).output
    )
    gas_warm = json.loads(
        runner.invoke(
            app, ["v2-hardware", str(GAS_CROSSDRAFT), "--ambient-temp-f", "80", "--json"]
        ).output
    )
    assert gas_cold["gas"]["ambient_temp_f"] == pytest.approx(0.0)
    assert gas_warm["gas"]["ambient_temp_f"] == pytest.approx(80.0)
    assert gas_cold["gas"]["cylinders_100lb"] >= gas_warm["gas"]["cylinders_100lb"]

    # Natural gas kiln covers omitted propane cylinders / ASME tank & manifold pressure fallback
    ng_yaml = tmp_path / "ng.yaml"
    ng_yaml.write_text(
        """\
schema: 2
name: Natural gas box
mode: user
frame:
  origin: front bottom centre
  zero: {x: chamber.front, y: chamber.y_centre, z: floor}
  front: loading end
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    kind: chamber
    plan: rectangle
    length: 30 in
    width: 24 in
    x_from: origin
    y_centre: origin
    z_top: {from: floor, by: 30 in}
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: ground
  fuel:
    kind: fuel
    fuel: natural-gas
    burns_in: [chamber]
""",
        encoding="utf-8",
    )
    ng_res = runner.invoke(app, ["v2-hardware", str(ng_yaml)])
    assert ng_res.exit_code == 0, ng_res.output
    assert "Gas Burner / Propane Tank Supply (natural_gas):" in ng_res.output
    assert "100 lb cyls:" not in ng_res.output
    assert "ASME tank:" not in ng_res.output
    assert "Note:" in ng_res.output

    # Wood kiln (fast-fire) covers solid fuel notes and steel buckstay restraint
    wood_text = runner.invoke(app, ["v2-hardware", str(FAST_FIRE)])
    assert wood_text.exit_code == 0, wood_text.output
    assert "firing_kind=wood" in wood_text.output
    assert "Notes:" in wood_text.output

    # Minimal unrestrained box covers "Steel Restraint: none required"
    minimal = tmp_path / "minimal.yaml"
    minimal.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    min_res = runner.invoke(app, ["v2-hardware", str(minimal)])
    assert min_res.exit_code == 0, min_res.output
    assert "Steel Restraint: none required" in min_res.output

    # Error paths: bad flags, invalid design, missing file
    assert runner.invoke(app, ["v2-hardware", str(minimal), "--phases", "2"]).exit_code == 2
    bad_v = runner.invoke(app, ["v2-hardware", str(minimal), "--voltage", "0"])
    assert bad_v.exit_code == 2
    assert "--voltage" in bad_v.stderr
    bad_t = runner.invoke(app, ["v2-hardware", str(minimal), "--ambient-temp-f", "nan"])
    assert bad_t.exit_code == 2
    assert "--ambient-temp-f" in bad_t.stderr
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("schema: 2\nname: broken\n", encoding="utf-8")
    assert runner.invoke(app, ["v2-hardware", str(bad_yaml)]).exit_code == 2
    assert runner.invoke(app, ["v2-hardware", str(tmp_path / "missing.yaml")]).exit_code == 2


def test_v2_plan_and_geometry_dxf_and_html_hardware(tmp_path: Path) -> None:
    dxf_metric = tmp_path / "out" / "fast-fire-metric.dxf"
    res_metric = runner.invoke(app, ["v2-plan", str(FAST_FIRE), "--dxf", str(dxf_metric)])
    assert res_metric.exit_code == 0, res_metric.output
    assert f"Wrote {dxf_metric}" in res_metric.output
    metric_txt = dxf_metric.read_text(encoding="utf-8")
    assert "$ACADVER\n  1\nAC1009" in metric_txt
    assert "$LUNITS\n 70\n2" in metric_txt
    assert "EOF" in metric_txt

    dxf_imp = tmp_path / "out" / "fast-fire-imp.dxf"
    html_out = tmp_path / "out" / "fast-fire.html"
    res_imp = runner.invoke(
        app,
        [
            "v2-plan",
            str(FAST_FIRE),
            "--dxf",
            str(dxf_imp),
            "--units",
            "imperial",
            "--out",
            str(html_out),
        ],
    )
    assert res_imp.exit_code == 0, res_imp.output
    assert f"Wrote {dxf_imp}" in res_imp.output
    assert f"Wrote {html_out}" in res_imp.output
    imp_txt = dxf_imp.read_text(encoding="utf-8")
    assert "$LUNITS\n 70\n4" in imp_txt
    html_txt = html_out.read_text(encoding="utf-8")
    assert "Hardware &amp; Supply Sizing" in html_txt
    assert "Steel Restraint" in html_txt
    assert "Arch Taper, Ring Courses &amp; Mortar" in html_txt
    assert "Foundation &amp; Slab Assessment" in html_txt

    geom_dxf = tmp_path / "out" / "geom-imp.dxf"
    res_geom = runner.invoke(
        app,
        ["v2-geometry", str(FAST_FIRE), "--dxf", str(geom_dxf), "--units", "imperial"],
    )
    assert res_geom.exit_code == 0, res_geom.output
    assert f"Wrote {geom_dxf}" in res_geom.output
    assert "$LUNITS\n 70\n4" in geom_dxf.read_text(encoding="utf-8")

    # Invalid units rejected cleanly
    bad_units = runner.invoke(
        app, ["v2-plan", str(FAST_FIRE), "--dxf", str(dxf_metric), "--units", "cubits"]
    )
    assert bad_units.exit_code == 2


def test_v2_bricks_arch_ring_course_and_errors(tmp_path: Path) -> None:
    fast_text = runner.invoke(app, ["v2-bricks", str(FAST_FIRE)])
    assert fast_text.exit_code == 0, fast_text.output
    assert "Brick & Mortar Schedule" in fast_text.output
    assert "Arch Taper Schedule (" in fast_text.output
    assert "skewback" in fast_text.output
    assert "Course Layouts (" in fast_text.output
    assert "BNZ Mortar Estimate (" in fast_text.output
    assert "25 kg bags" in fast_text.output

    fast_json = runner.invoke(app, ["v2-bricks", str(FAST_FIRE), "--json"])
    assert fast_json.exit_code == 0, fast_json.output
    fast_data = json.loads(fast_json.output)
    assert fast_data["id"] == "fast-fire"
    assert fast_data["arches"]
    assert fast_data["courses"]
    assert fast_data["mortar"]["brick_count"] > 0

    round_ifb = tmp_path / "round_ifb.yaml"
    round_ifb.write_text(
        """\
schema: 2
name: Round IFB kiln
mode: user
frame:
  origin: axis bottom centre
  zero: {x: chamber.x_centre, y: chamber.y_centre, z: floor}
  front: door
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    kind: chamber
    plan: circle
    diameter: 30 in
    x_centre: origin
    y_centre: origin
    z_top: {from: floor, by: 27 in}
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: ground
    walls:
      all:
        faces: [all]
        layers:
        - material: ifb-jm26
          library: ifb-jm26
          thickness: 4.5 in
""",
        encoding="utf-8",
    )
    round_text = runner.invoke(app, ["v2-bricks", str(round_ifb)])
    assert round_text.exit_code == 0, round_text.output
    assert "Ring Brick Schedule (" in round_text.output

    cast_text = runner.invoke(app, ["v2-bricks", str(CASTABLE_TEST)])
    assert cast_text.exit_code == 0, cast_text.output
    assert "Notes:" in cast_text.output

    minimal = tmp_path / "minimal.yaml"
    minimal.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    min_text = runner.invoke(app, ["v2-bricks", str(minimal)])
    assert min_text.exit_code == 0, min_text.output
    assert "Arch Taper Schedule: none" in min_text.output
    assert "Ring Brick Schedule: none" in min_text.output
    assert "Course Layouts: none" in min_text.output

    bad = tmp_path / "bad.yaml"
    bad.write_text("schema: 2\nname: broken\n", encoding="utf-8")
    assert runner.invoke(app, ["v2-bricks", str(bad)]).exit_code == 2
    assert runner.invoke(app, ["v2-bricks", str(tmp_path / "missing.yaml")]).exit_code == 2


def test_v2_schedule_presets_controller_furniture_and_errors(tmp_path: Path) -> None:
    standalone = runner.invoke(app, ["v2-schedule"])
    assert standalone.exit_code == 0, standalone.output
    assert "Firing Schedule" in standalone.output
    assert "Peak temp:" in standalone.output
    assert "Orton Cone" in standalone.output
    assert "Bartlett/Skutt Controller Program:" not in standalone.output
    assert "Kiln Furniture Layout:" not in standalone.output

    ctrl_res = runner.invoke(
        app,
        ["v2-schedule", "--preset", "bisque_cone_06", "--ambient-c", "25", "--controller"],
    )
    assert ctrl_res.exit_code == 0, ctrl_res.output
    assert "Bisque Cone 06" in ctrl_res.output
    assert "Bartlett/Skutt Controller Program:" in ctrl_res.output
    assert "KILN CONTROLLER PROGRAM:" in ctrl_res.output
    assert "STEP 1" in ctrl_res.output

    with_design = runner.invoke(
        app, ["v2-schedule", str(FAST_FIRE), "--preset", "fast_fire_cone_10", "--controller"]
    )
    assert with_design.exit_code == 0, with_design.output
    assert "Kiln Furniture Layout:" in with_design.output
    assert "Shelves:" in with_design.output
    assert "Posts:" in with_design.output
    assert "Thermal load:" in with_design.output

    small_box = tmp_path / "small_box.yaml"
    small_box.write_text(FIREABLE_DESIGN2, encoding="utf-8")
    small_res = runner.invoke(app, ["v2-schedule", str(small_box)])
    assert small_res.exit_code == 0, small_res.output
    assert "Note:" in small_res.output

    json_standalone = runner.invoke(app, ["v2-schedule", "--preset", "glaze_cone_6", "--json"])
    assert json_standalone.exit_code == 0, json_standalone.output
    payload_standalone = json.loads(json_standalone.output)
    assert payload_standalone["schedule"]["peak_temp_c"] == pytest.approx(1222.0)
    assert payload_standalone["furniture"] is None

    json_design = runner.invoke(app, ["v2-schedule", str(ROUND_ELECTRIC), "--json"])
    assert json_design.exit_code == 0, json_design.output
    payload_design = json.loads(json_design.output)
    assert payload_design["furniture"]["total_shelves"] > 0

    bad_preset = runner.invoke(app, ["v2-schedule", "--preset", "unknown_cone_99"])
    assert bad_preset.exit_code == 2
    assert "Unknown firing schedule preset" in bad_preset.stderr

    missing_file = runner.invoke(app, ["v2-schedule", str(tmp_path / "missing.yaml")])
    assert missing_file.exit_code == 2
    assert "design file not found" in missing_file.stderr

    bad_ambient = runner.invoke(app, ["v2-schedule", "--ambient-c", "nan"])
    assert bad_ambient.exit_code == 2
    assert "--ambient-c" in bad_ambient.stderr

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("schema: 2\nname: broken\n", encoding="utf-8")
    assert runner.invoke(app, ["v2-schedule", str(bad_yaml)]).exit_code == 2

    plain_sched = FiringSchedule(
        name="Plain",
        peak_temp_c=400.0,
        total_duration_hr=2.0,
        estimated_cone=None,
        points=({"time_hr": 0.0, "temp_c": 20.0, "segment_index": 0.0},),
        controller_program="STEP 1",
        notes=(),
    )
    format_sched_fn = kilndesigner_cli.main.__dict__["_format_schedule_summary"]
    plain_txt = format_sched_fn(plain_sched, None, show_controller=False)
    assert "(none)" in plain_txt
    assert "Notes:" not in plain_txt


def test_v2_engineering_slab_doors_hybrid_and_errors(tmp_path: Path) -> None:
    hybrid_text = runner.invoke(
        app, ["v2-engineering", str(PNW_HYBRID), "--handover-temp-c", "850"]
    )
    assert hybrid_text.exit_code == 0, hybrid_text.output
    assert "Engineering Assessment" in hybrid_text.output
    assert "Foundation / Slab:" in hybrid_text.output
    assert "Hybrid Firing (" in hybrid_text.output
    assert "Evaluable Check Sheets (" in hybrid_text.output

    hybrid_json = runner.invoke(
        app, ["v2-engineering", str(PNW_HYBRID), "--handover-temp-c", "850", "--json"]
    )
    assert hybrid_json.exit_code == 0, hybrid_json.output
    hyb_data = json.loads(hybrid_json.output)
    assert hyb_data["id"] == "pnw hybrid cross-draft, cone 10, bricked door"
    assert hyb_data["hybrid"]["handover_temp_c"] == pytest.approx(850.0)
    assert hyb_data["check_sheets"]
    assert all(s["status"] != "error" for s in hyb_data["check_sheets"])

    slab_door = tmp_path / "slab_door.yaml"
    slab_door.write_text(
        """\
schema: 2
name: Concrete slab door box
mode: user
frame:
  origin: front bottom centre
  zero: {x: chamber.front, y: chamber.y_centre, z: floor}
  front: door
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    kind: chamber
    plan: rectangle
    length: 30 in
    width: 24 in
    x_from: origin
    y_centre: origin
    z_top: {from: floor, by: 36 in}
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: concrete-slab
      lining:
        layers:
        - material: ifb-jm26
          library: ifb-jm26
          thickness: 4.5 in
    walls:
      all:
        faces: [all]
        layers:
        - material: ifb-jm26
          library: ifb-jm26
          thickness: 4.5 in
  door:
    kind: opening
    role: door
    in: {part: chamber, face: front}
    shape: rectangle
    width: 18 in
    height: 22 in
    z: {from: floor, by: 2 in}
    z_point: foot
  concrete-slab:
    kind: post
    in: chamber
  elements:
    kind: elements
    in:
    - {part: chamber, face: left}
    - {part: chamber, face: right}
    power: 9600 W
    alloy: kanthal-a1
firing:
  draft:
    kinds: [none]
  targets:
    top:
      zone: chamber
      cone: '10'
      temperature: 2345 degF
""",
        encoding="utf-8",
    )
    slab_res = runner.invoke(app, ["v2-engineering", str(slab_door), "--moisture-pct", "4.5"])
    assert slab_res.exit_code == 0, slab_res.output
    assert "Concrete slab:    yes" in slab_res.output
    assert "Slab temp:" in slab_res.output
    assert "Concrete cp:" in slab_res.output
    assert "4.5% moisture" in slab_res.output
    assert "Door Headers (1):" in slab_res.output
    assert "Hybrid Firing: none" in slab_res.output

    minimal = tmp_path / "minimal.yaml"
    minimal.write_text(MINIMAL_DESIGN2, encoding="utf-8")
    min_res = runner.invoke(app, ["v2-engineering", str(minimal)])
    assert min_res.exit_code == 0, min_res.output
    assert "Door Headers: none" in min_res.output
    assert "Hybrid Firing: none" in min_res.output
    assert "Evaluable Check Sheets (0): none" in min_res.output

    unbounded = tmp_path / "unbounded.yaml"
    unbounded.write_text(
        """\
schema: 2
name: Unbounded box
mode: user
frame:
  origin: front bottom centre
  zero: {x: chamber.front, y: chamber.y_centre, z: floor}
  front: loading end
datums:
  floor: {axis: z, is: floor top, at: origin}
parts:
  chamber:
    kind: chamber
    plan: rectangle
    length: {not_given: {kind: not-printed, says: 'not given'}}
    width: {not_given: {kind: not-printed, says: 'not given'}}
    x_from: origin
    y_centre: origin
    floor:
      stretches:
        floor: {z: floor, z_end: floor}
      below: ground
""",
        encoding="utf-8",
    )
    unb_res = runner.invoke(app, ["v2-engineering", str(unbounded)])
    assert unb_res.exit_code == 0, unb_res.output
    assert "Footprint:" not in unb_res.output
    assert "Dead load:" not in unb_res.output
    assert "Bearing pressure:" not in unb_res.output

    # Error paths
    bad_moist = runner.invoke(app, ["v2-engineering", str(minimal), "--moisture-pct", "12"])
    assert bad_moist.exit_code == 2
    assert "--moisture-pct" in bad_moist.stderr

    bad_handover = runner.invoke(app, ["v2-engineering", str(minimal), "--handover-temp-c", "inf"])
    assert bad_handover.exit_code == 2
    assert "--handover-temp-c" in bad_handover.stderr

    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("schema: 2\nname: broken\n", encoding="utf-8")
    assert runner.invoke(app, ["v2-engineering", str(bad_yaml)]).exit_code == 2


def test_v2_resolve_and_synthesize_cli(tmp_path: Path) -> None:
    res = runner.invoke(
        app,
        ["v2-design", str(FAST_FIRE), "--resolve", "--run-firing", "--firing-limit", "30 min"],
    )
    assert res.exit_code == 0, res.output
    assert "Resolved choices:" in res.output
    assert "Benchmarks:" in res.output
    assert "Spatial cones (2.5D):" in res.output

    sim_out = tmp_path / "sim-resolve"
    sim_res = runner.invoke(
        app,
        [
            "v2-simulate",
            str(FAST_FIRE),
            "--resolve",
            "--firing-limit",
            "30 min",
            "--out",
            str(sim_out),
        ],
    )
    assert sim_res.exit_code == 0, sim_res.output
    assert (sim_out / "v2_firing.json").is_file()

    synth_out = tmp_path / "synth"
    synth_res = runner.invoke(
        app,
        [
            "v2-synthesize",
            "--volume-l",
            "180",
            "--cone",
            "6",
            "--fuel",
            "electric",
            "--draft",
            "none",
            "--atmosphere",
            "oxidation",
            "--name",
            "CLI Electric",
            "--out",
            str(synth_out),
            "--no-firing",
        ],
    )
    assert synth_res.exit_code == 0, synth_res.output
    assert "Nearest Precedents:" in synth_res.output
    assert (synth_out / "design2.yaml").is_file()
    assert (synth_out / "v2-report.json").is_file()

    synth_json = runner.invoke(
        app,
        [
            "v2-synthesize",
            "--volume-l",
            "180",
            "--cone",
            "6",
            "--fuel",
            "electric",
            "--draft",
            "none",
            "--atmosphere",
            "oxidation",
            "--no-firing",
            "--json",
        ],
    )
    assert synth_json.exit_code == 0, synth_json.output
    parsed = json.loads(synth_json.output)
    assert "schema: 2" in parsed["yaml_text"]
    assert len(parsed["precedents"]) == 3

    bad_vol = runner.invoke(app, ["v2-synthesize", "--volume-l", "-5", "--no-firing"])
    assert bad_vol.exit_code == 2

    res_out = tmp_path / "synth-resolved"
    res_synth = runner.invoke(
        app,
        [
            "v2-synthesize",
            "--volume-l",
            "180",
            "--cone",
            "6",
            "--fuel",
            "electric",
            "--draft",
            "none",
            "--atmosphere",
            "oxidation",
            "--name",
            "CLI Resolved",
            "--out",
            str(res_out),
            "--resolved",
        ],
    )
    assert res_synth.exit_code == 0, res_synth.output
    assert "Resolved CAD:" in res_synth.output
    assert "Nearest Precedents:" in res_synth.output
    assert (res_out / "resolved.yaml").is_file()
    assert (res_out / "resolved-report.json").is_file()
    assert (res_out / "resolved-sheet.svg").is_file()

    res_synth_json = runner.invoke(
        app,
        [
            "v2-synthesize",
            "--volume-l",
            "180",
            "--cone",
            "6",
            "--fuel",
            "electric",
            "--draft",
            "none",
            "--atmosphere",
            "oxidation",
            "--resolved",
            "--json",
        ],
    )
    assert res_synth_json.exit_code == 0, res_synth_json.output
    res_parsed = json.loads(res_synth_json.output)
    assert "schema: 3" in res_parsed["yaml_text"]

    ver_txt = runner.invoke(app, ["kiln-verify", "skutt-km-1227-3"])
    assert ver_txt.exit_code == 0, ver_txt.output
    assert "overlaps=0" in ver_txt.output

    ver_yaml = runner.invoke(app, ["kiln-verify", str(res_out / "resolved.yaml"), "--json"])
    assert ver_yaml.exit_code == 0, ver_yaml.output
    assert json.loads(ver_yaml.output)["overlaps_count"] == 0

    assert runner.invoke(app, ["kiln-verify", "no-such-kiln"]).exit_code == 2

    bom_txt = runner.invoke(app, ["kiln-bom", "skutt-km-1227-3"])
    assert bom_txt.exit_code == 0, bom_txt.output
    assert "CAD BOM:" in bom_txt.output

    bom_json = runner.invoke(app, ["kiln-bom", "skutt-km-1227-3", "--json"])
    assert bom_json.exit_code == 0, bom_json.output
    assert json.loads(bom_json.output)["totals"]["part_count"] > 50

    assert runner.invoke(app, ["kiln-bom", "no-such-kiln"]).exit_code == 2

    dxf_out = tmp_path / "skutt.dxf"
    dxf_res = runner.invoke(
        app, ["kiln-dxf", "skutt-km-1227-3", "--units", "metric", "--out", str(dxf_out)]
    )
    assert dxf_res.exit_code == 0, dxf_res.output
    assert "AC1009" in dxf_out.read_text(encoding="utf-8")

    dxf_stdout = runner.invoke(app, ["kiln-dxf", "skutt-km-1227-3"])
    assert dxf_stdout.exit_code == 0, dxf_stdout.output
    assert "PLAN CUT (in)" in dxf_stdout.output

    assert runner.invoke(app, ["kiln-dxf", "no-such-kiln"]).exit_code == 2


def test_v2_cli_resolve_flag_parity() -> None:
    bom_res = runner.invoke(app, ["v2-bom", str(FAST_FIRE), "--resolve", "--json"])
    assert bom_res.exit_code == 0, bom_res.output
    bom_data = json.loads(bom_res.output)
    assert bom_data["total_bricks"] > 0

    eng_res = runner.invoke(app, ["v2-engineering", str(FAST_FIRE), "--resolve", "--json"])
    assert eng_res.exit_code == 0, eng_res.output
    eng_data = json.loads(eng_res.output)
    assert "foundation" in eng_data
    assert "check_sheets" in eng_data


def test_calibrate_log_and_export_burner_molds_cli(tmp_path: Path) -> None:
    log_path = tmp_path / "firing.csv"
    log_path.write_text(
        "time_min,temp_c\n0,20\n60,200\n120,450\n180,750\n240,1050\n",
        encoding="utf-8",
    )
    cal_res = runner.invoke(app, ["calibrate-log", str(FAST_FIRE), str(log_path), "--json"])
    assert cal_res.exit_code == 0, cal_res.output
    assert json.loads(cal_res.output)["point_count"] == 5

    txt_res = runner.invoke(app, ["calibrate-log", str(FAST_FIRE), str(log_path)])
    assert txt_res.exit_code == 0, txt_res.output
    assert "Baseline RMSE:" in txt_res.output

    bad_log = tmp_path / "bad.csv"
    bad_log.write_text("x\n", encoding="utf-8")
    assert runner.invoke(app, ["calibrate-log", str(FAST_FIRE), str(bad_log)]).exit_code == 2

    skutt_s3 = Path(__file__).parents[2] / "examples" / "resolved" / "skutt-km-1227-3.yaml"
    s3_check = runner.invoke(app, ["v2-check", str(skutt_s3)])
    assert s3_check.exit_code == 0, s3_check.output
    s3_bom = runner.invoke(app, ["v2-bom", str(skutt_s3), "--json"])
    assert s3_bom.exit_code == 0, s3_bom.output
    assert json.loads(s3_bom.output)["total_bricks"] > 0
    s3_cal = runner.invoke(
        app, ["calibrate-log", str(skutt_s3), str(log_path), "--no-calibrate", "--json"]
    )
    assert s3_cal.exit_code == 0, s3_cal.output
    assert json.loads(s3_cal.output)["point_count"] == 5

    bad_s3 = tmp_path / "bad-s3.yaml"
    bad_s3.write_text("schema: 3\nname: bad\n", encoding="utf-8")
    assert runner.invoke(app, ["v2-check", str(bad_s3)]).exit_code == 2

    molds_out = tmp_path / "molds"
    exp_res = runner.invoke(
        app,
        [
            "export-burner-molds",
            "--out",
            str(molds_out),
            "--kind",
            "pilot",
            "--bed",
            "standard",
            "--json",
        ],
    )
    assert exp_res.exit_code == 0, exp_res.output
    exp_data = json.loads(exp_res.output)
    assert exp_data["zip_path"] is not None
    assert Path(exp_data["zip_path"]).is_file()
