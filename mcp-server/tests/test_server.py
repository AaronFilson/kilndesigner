"""The MCP server, through an in-memory MCP client: what an assistant sees."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import TextContent, TextResourceContents

from kilndesigner_mcp import server
from kilndesigner_mcp.server import mcp

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def call(name: str, arguments: dict[str, Any] | None = None) -> tuple[bool, Any]:
    """Call a tool; (is_error, the structured result or the error's text)."""

    async def run() -> tuple[bool, Any]:
        async with Client(mcp) as client:
            result = await client.call_tool(name, arguments or {})
        if result.is_error:
            text = result.content[0]
            assert isinstance(text, TextContent)
            return True, text.text
        # The same result as JSON text, for clients that read only text
        text = result.content[0]
        assert isinstance(text, TextContent)
        assert json.loads(text.text) == result.structured_content
        return False, result.structured_content

    return anyio.run(run)


def ok(name: str, arguments: dict[str, Any] | None = None) -> Any:
    is_error, value = call(name, arguments)
    assert not is_error, value
    return value


def test_lists_the_tools_all_read_only() -> None:
    async def run() -> list[Any]:
        async with Client(mcp) as client:
            return (await client.list_tools()).tools

    tools = anyio.run(run)
    assert {t.name for t in tools} == {
        "list_design2_examples",
        "get_design2_example",
        "list_design2_templates",
        "get_design2_template",
        "validate_design2",
        "analyze_design2",
        "list_design2_catalog",
        "list_castable_library",
        "geometry_design2",
        "bom_design2",
        "bricks_design2",
        "schedule_design2",
        "hardware_design2",
        "engineering_design2",
        "dxf_design2",
        "checks_design2",
        "compare_design2",
        "synthesize_design2",
        "list_resolved_kilns",
        "get_resolved_kiln",
        "synthesize_resolved_kiln",
        "verify_resolved_kiln",
        "analyze_resolved_kiln",
        "get_resolved_kiln_bom",
        "export_resolved_kiln_dxf",
        "get_resolved_kiln_sheet_svg",
        "compare_firing_log",
        "describe_cast_burner_mold_kits",
    }
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    assert mcp.instructions is not None
    for needle in (
        "schema: 2",
        "schema: 3",
        "ADR 0018",
        "list_design2_templates",
        "get_design2_template",
        "list_design2_examples",
        "validate_design2",
        "analyze_design2",
        "list_design2_catalog",
        "list_castable_library",
        "geometry_design2",
        "bom_design2",
        "bricks_design2",
        "schedule_design2",
        "hardware_design2",
        "engineering_design2",
        "dxf_design2",
        "checks_design2",
        "compare_design2",
        "analyze_resolved_kiln",
        "get_resolved_kiln_sheet_svg",
    ):
        assert needle in mcp.instructions


def test_main_picks_the_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[Any, ...]] = []

    def run(*a: Any, **k: Any) -> None:
        seen.append((a, k))

    monkeypatch.setattr(mcp, "run", run)
    monkeypatch.setattr("sys.argv", ["kilndesigner-mcp"])
    server.main()
    monkeypatch.setattr("sys.argv", ["kilndesigner-mcp", "--http"])
    server.main()
    assert seen[0] == ((), {})
    assert seen[1][0] == ("streamable-http",)
    assert seen[1][1]["stateless_http"] is True


def read(uri: str) -> Any:
    """Read a resource; its JSON."""

    async def run() -> str:
        async with Client(mcp) as client:
            result = await client.read_resource(uri)
        content = result.contents[0]
        assert isinstance(content, TextResourceContents)
        return content.text

    return json.loads(anyio.run(run))


def read_fails(uri: str) -> str:
    async def run() -> str:
        async with Client(mcp) as client:
            with pytest.raises(MCPError) as e:
                await client.read_resource(uri)
        return str(e.value)

    return anyio.run(run)


def test_lists_the_resources_and_prompts() -> None:
    async def run() -> tuple[set[str], set[str], set[str]]:
        async with Client(mcp) as client:
            resources = {str(r.uri) for r in (await client.list_resources()).resources}
            found = (await client.list_resource_templates()).resource_templates
            prompts = {p.name for p in (await client.list_prompts()).prompts}
        return resources, {t.uri_template for t in found}, prompts

    resources, templates, prompts = anyio.run(run)
    assert resources == {
        "kilndesigner://schema/design",
        "kilndesigner://schema/resolved",
        "kilndesigner://materials",
        "kilndesigner://alloys",
        "kilndesigner://castables",
    }
    assert templates == {"kilndesigner://materials/{id}"}
    assert prompts == {"design_from_brief"}


def test_the_schema_materials_and_alloys() -> None:
    schema = read("kilndesigner://schema/design")
    assert schema["title"] == "Design"
    assert "schema" in schema["properties"]
    assert "parts" in schema["required"]
    listed = read("kilndesigner://materials")["materials"]
    assert all(m["source"] for m in listed)
    one = read(f"kilndesigner://materials/{listed[0]['id']}")
    assert one == listed[0]
    assert "the library has" in read_fails("kilndesigner://materials/nope")
    assert all(a["source"] for a in read("kilndesigner://alloys")["alloys"])
    castables_res = read("kilndesigner://castables")
    assert castables_res["studio_recipes"]
    assert castables_res["ingredients"]
    castables_tool = ok("list_castable_library")
    assert castables_tool["studio_recipes"]
    assert castables_tool["ingredients"]


def test_the_prompts() -> None:
    async def run() -> str:
        async with Client(mcp) as client:
            brief = await client.get_prompt("design_from_brief", {"brief": "cone 10 gas, 12 cu ft"})
        content = brief.messages[0].content
        assert isinstance(content, TextContent)
        return content.text

    brief = anyio.run(run)
    assert "cone 10 gas, 12 cu ft" in brief
    for tool in (
        "synthesize_resolved_kiln",
        "verify_resolved_kiln",
        "analyze_resolved_kiln",
        "get_resolved_kiln_bom",
        "kilndesigner://schema/resolved",
        "list_design2_templates",
        "get_design2_template",
        "validate_design2",
        "analyze_design2",
    ):
        assert tool in brief


def test_design2_examples_and_traversal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    examples = ok("list_design2_examples")["examples"]
    by_name = {e["name"]: e["kiln"] for e in examples}
    assert by_name["fast-fire"] == "Olsen fast-fire wood kiln"
    assert by_name["olsen-kit-24"] == "Olsen 24 kit"

    source = ok("get_design2_example", {"name": "fast-fire"})["design"]
    assert source == (EXAMPLES / "archive" / "design2" / "fast-fire.yaml").read_text(
        encoding="utf-8"
    )

    # Path traversal outside examples/design2/ is refused
    assert call("get_design2_example", {"name": "../electric-front-loader"})[0]
    assert call("get_design2_example", {"name": "nope"})[0]

    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    assert ok("list_design2_examples")["examples"] == []
    assert call("get_design2_example", {"name": "fast-fire"})[0]

    no_d2 = tmp_path / "nod2"
    no_d2.mkdir()
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(no_d2))
    assert ok("list_design2_examples")["examples"] == []


def test_validate_design2() -> None:
    fast = (EXAMPLES / "archive" / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")
    res = ok("validate_design2", {"design": fast})
    assert res["valid"] is True
    assert res["id"] == "fast-fire"
    assert res["name"] == "Olsen fast-fire wood kiln"
    assert res["chambers"] == ["chamber"]
    assert res["roofs"] == ["arch"]
    assert res["fuels"] == ["wood"]
    assert isinstance(res["missing"], list)

    olsen = (EXAMPLES / "archive" / "design2" / "olsen-kit-24.yaml").read_text(encoding="utf-8")
    res24 = ok("validate_design2", {"design": olsen})
    assert res24["valid"] is True
    assert res24["id"] == "olsen-kit-24"

    bad_yaml = ok("validate_design2", {"design": "name: [unclosed"})
    assert bad_yaml["valid"] is False
    assert "YAML" in bad_yaml["errors"][0]

    bad_schema = ok("validate_design2", {"design": "schema: 2\nname: x\n"})
    assert bad_schema["valid"] is False
    assert bad_schema["errors"]

    dup_key = ok("validate_design2", {"design": "schema: 2\nname: x\nname: y\n"})
    assert dup_key["valid"] is False
    assert "twice" in dup_key["errors"][0]


def test_analyze_design2() -> None:
    fast = (EXAMPLES / "archive" / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")
    report = ok("analyze_design2", {"design": fast})
    assert report["id"] == "fast-fire"
    assert report["statics"]["stands"] == {"cold": True, "hot": True}
    assert report["heat"]["numbers"]["volume"] > 0
    assert report["steps"]
    assert report["units"]["temperature"] == "K"

    olsen = (EXAMPLES / "archive" / "design2" / "olsen-kit-24.yaml").read_text(encoding="utf-8")
    report24 = ok("analyze_design2", {"design": olsen})
    assert report24["id"] == "olsen-kit-24"
    assert report24["statics"]["stands"] == {"cold": None, "hot": None}
    assert report24["missing"]

    is_err_yaml, msg_yaml = call("analyze_design2", {"design": "name: [unclosed"})
    assert is_err_yaml
    assert "YAML" in msg_yaml
    assert call("analyze_design2", {"design": "schema: 2\nname: x\n"})[0]
    assert call("analyze_design2", {"design": "schema: 2\nname: x\nname: y\n"})[0]


def test_design2_templates_and_inheritance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    templates = ok("list_design2_templates")["templates"]
    by_name = {t["name"]: t["kiln"] for t in templates}
    assert len(templates) == 20
    assert by_name["template-electric-front-loader"] == "Electric front-loader, cone 10 (template)"
    assert all(name.startswith("template-") for name in by_name)

    source = ok("get_design2_template", {"name": "template-electric-front-loader"})["design"]
    tmpl_path = EXAMPLES / "archive" / "design2" / "template-electric-front-loader.yaml"
    assert source == tmpl_path.read_text(encoding="utf-8")

    # Inherited template (follows: example-electric-front-loader) parses via _design2_folder()
    validated = ok("validate_design2", {"design": source})
    assert validated["valid"] is True
    assert validated["chambers"] == ["chamber"]
    assert validated["roofs"] == ["roof"]

    analyzed = ok("analyze_design2", {"design": source})
    assert analyzed["mode"] == "user"
    assert analyzed["heat"]["numbers"]["volume"] > 0

    # Non-template names and traversal attempts are refused
    assert call("get_design2_template", {"name": "fast-fire"})[0]
    assert call("get_design2_template", {"name": "template-nope"})[0]
    assert call("get_design2_template", {"name": "../electric-front-loader"})[0]
    assert call("get_design2_template", {"name": "template-x/../../pyproject"})[0]

    # Filtering requires mode == "user" and a mapping root
    d2_dir = tmp_path / "examples" / "design2"
    d2_dir.mkdir(parents=True)
    (d2_dir / "template-user.yaml").write_text(
        "schema: 2\nname: User Template\nmode: user\n", encoding="utf-8"
    )
    (d2_dir / "template-noname.yaml").write_text("schema: 2\nmode: user\n", encoding="utf-8")
    (d2_dir / "template-research.yaml").write_text(
        "schema: 2\nname: Research Draft\nmode: research\n", encoding="utf-8"
    )
    (d2_dir / "template-nondict.yaml").write_text("- not a mapping\n", encoding="utf-8")
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "examples"))
    filtered = ok("list_design2_templates")
    assert filtered["templates"] == [
        {"name": "template-noname", "kiln": "template-noname"},
        {"name": "template-user", "kiln": "User Template"},
    ]
    assert call("get_design2_template", {"name": "template-research"})[0]
    assert call("get_design2_template", {"name": "template-nondict"})[0]

    # Missing folder returns empty list with note and refuses get_design2_template
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    missing = ok("list_design2_templates")
    assert missing["templates"] == []
    assert "note" in missing
    assert call("get_design2_template", {"name": "template-electric-front-loader"})[0]


def test_analyze_design2_firing_and_limit_validation() -> None:
    custom = """\
schema: 2
name: My electric front-loader
mode: user
follows: template-electric-front-loader
parts:
  elements:
    in:
      - {part: chamber, face: left}
      - {part: chamber, face: right}
      - {part: chamber, face: back}
    power: 11.5 kW
    alloy: kanthal-a1
"""
    fired = ok(
        "analyze_design2",
        {"design": custom, "run_firing": True, "firing_limit_s": 120.0},
    )
    assert fired["heat"]["completed"] is True
    assert fired["heat"]["numbers"]["firing_duration"] == pytest.approx(120.0)
    assert fired["heat"]["numbers"]["energy_input"] > 0

    for bad_limit in (0.0, -10.0):
        is_err, msg = call(
            "analyze_design2",
            {"design": custom, "run_firing": True, "firing_limit_s": bad_limit},
        )
        assert is_err
        assert "firing_limit_s" in msg

    for non_finite in (float("nan"), float("inf")):
        with pytest.raises(ToolError, match="firing_limit_s"):
            server.analyze_design2(custom, run_firing=True, firing_limit_s=non_finite)


def test_list_design2_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    full = ok("list_design2_catalog")
    assert full["count"] == len(full["entries"])
    assert full["count"] > 20
    by_id = {e["id"]: e for e in full["entries"]}
    assert by_id["fast-fire"]["category"] == "reference"
    assert by_id["template-electric-front-loader"]["category"] == "template"

    filtered = ok(
        "list_design2_catalog",
        {"category": "template", "fuel": "electric", "search": "front-loader"},
    )
    assert filtered["count"] >= 1
    assert all(e["category"] == "template" for e in filtered["entries"])
    assert any(e["id"] == "template-electric-front-loader" for e in filtered["entries"])

    # Synthetic catalog exercises follows:, readings, value:, during fallback, and non-dict guards
    d2_dir = tmp_path / "synth" / "design2"
    d2_dir.mkdir(parents=True)
    (d2_dir / "template-base.yaml").write_text(
        """\
schema: 2
name: Base Template
mode: user
parts:
  ignored: not-a-dict
  chamber: {kind: chamber}
  roof: {kind: roof, form: {readings: [{value: vault, taken: true}]}}
  fuel: {kind: fuel, fuel: {value: gas}}
firing:
  targets:
    ignored: not-a-dict
    empty: {}
    mid: {during: firing, cone: {readings: [{value: "06"}]}}
    end: {cone: "10"}
""",
        encoding="utf-8",
    )
    (d2_dir / "user-derived.yaml").write_text(
        """\
schema: 2
name: Derived User
mode: user
follows: template-base
parts:
  elements: {kind: elements}
firing:
  targets:
    end: {during: soak, cone: {value: "11"}}
""",
        encoding="utf-8",
    )
    (d2_dir / "ref-plain.yaml").write_text(
        """\
schema: 2
mode: reference
parts:
  fuel_x: {kind: fuel, fuel: {readings: [{note: empty}, {value: wood}]}}
  roof_x: {kind: roof, form: {readings: [{note: none}]}}
firing: not_a_dict
""",
        encoding="utf-8",
    )
    (d2_dir / "fallback-cone.yaml").write_text(
        """\
schema: 2
name: Fallback Cone
mode: user
firing:
  targets:
    hold: {during: soak, cone: {value: "11"}}
""",
        encoding="utf-8",
    )
    (d2_dir / "cycle-a.yaml").write_text("schema: 2\nfollows: cycle-b\n", encoding="utf-8")
    (d2_dir / "cycle-b.yaml").write_text("schema: 2\nfollows: cycle-a\n", encoding="utf-8")
    (d2_dir / "nondict.yaml").write_text("- list root\n", encoding="utf-8")
    (d2_dir / "follows-nondict.yaml").write_text("schema: 2\nfollows: nondict\n", encoding="utf-8")
    (d2_dir / "follows-missing.yaml").write_text("schema: 2\nfollows: missing\n", encoding="utf-8")

    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "synth"))
    synth = ok("list_design2_catalog")
    synth_by_id = {e["id"]: e for e in synth["entries"]}
    assert "nondict" not in synth_by_id
    assert synth_by_id["template-base"]["target_cone"] == "10"
    assert synth_by_id["user-derived"]["fuels"] == ["gas", "electric"]
    assert synth_by_id["user-derived"]["target_cone"] == "06"
    assert synth_by_id["fallback-cone"]["target_cone"] == "11"
    assert synth_by_id["ref-plain"]["category"] == "reference"
    assert synth_by_id["ref-plain"]["fuels"] == ["wood"]

    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    missing = ok("list_design2_catalog")
    assert missing["entries"] == []
    assert missing["count"] == 0
    assert "note" in missing


def test_geometry_bom_checks_and_compare_design2() -> None:
    fast = (EXAMPLES / "archive" / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")
    olsen = (EXAMPLES / "archive" / "design2" / "olsen-kit-24.yaml").read_text(encoding="utf-8")
    castable = (EXAMPLES / "archive" / "design2" / "example-diy-castable-test-kiln.yaml").read_text(
        encoding="utf-8"
    )

    # geometry_design2
    geom = ok("geometry_design2", {"yaml_text": fast})
    assert geom["id"] == "fast-fire"
    assert geom["units"] == "m"
    assert len(geom["chambers"]) == 1
    assert "svg" not in geom

    geom_svg = ok("geometry_design2", {"yaml_text": fast, "include_svg": True})
    assert "<svg" in geom_svg["svg"]
    assert call("geometry_design2", {"yaml_text": "name: [unclosed"})[0]

    # bom_design2
    bom = ok("bom_design2", {"yaml_text": fast})
    assert bom["id"] == "fast-fire"
    assert bom["total_bricks_with_waste"] >= bom["total_bricks"] > 0
    assert bom["total_mass_kg"] > 0
    cast_bom = ok("bom_design2", {"yaml_text": castable})
    assert cast_bom["castables"]
    assert call("bom_design2", {"yaml_text": "schema: 2\nname: x\n"})[0]

    # checks_design2
    checks = ok("checks_design2", {"yaml_text": olsen})
    assert checks["id"] == "olsen-kit-24"
    assert checks["findings"]
    assert any(f["code"] == "STATICS_UNMODELLED" for f in checks["findings"])
    assert call("checks_design2", {"yaml_text": "schema: 2\nname: x\n"})[0]

    # compare_design2
    cmp_res = ok("compare_design2", {"left_yaml": fast, "right_yaml": olsen})
    assert cmp_res["left"]["id"] == "fast-fire"
    assert cmp_res["right"]["id"] == "olsen-kit-24"
    assert cmp_res["statics"]["changed"] is True
    assert cmp_res["statics"]["left"]["all_stand"] is True
    assert cmp_res["statics"]["right"]["all_stand"] is None
    assert "volume" in cmp_res["heat_deltas"]
    assert "total_bricks" in cmp_res["bom_deltas"]

    minimal = """\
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
"""
    cmp_min = ok("compare_design2", {"left_yaml": minimal, "right_yaml": minimal})
    assert cmp_min["statics"]["left"]["kind"] == "no roof"
    assert cmp_min["statics"]["left"]["all_stand"] is None
    assert cmp_min["statics"]["right"]["all_stand"] is None
    assert cmp_min["statics"]["changed"] is False
    assert cmp_min["heat_deltas"] == {}
    assert call("compare_design2", {"left_yaml": "bad: [", "right_yaml": fast})[0]
    assert call("compare_design2", {"left_yaml": fast, "right_yaml": "bad: ["})[0]


def test_hardware_and_dxf_design2() -> None:
    fast = (EXAMPLES / "archive" / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")
    round_el = (EXAMPLES / "archive" / "design2" / "example-round-electric.yaml").read_text(
        encoding="utf-8"
    )
    gas = (EXAMPLES / "archive" / "design2" / "example-gas-crossdraft.yaml").read_text(
        encoding="utf-8"
    )

    # hardware_design2: electric, gas, wood, custom supply parameters, and validation errors
    hw_el = ok("hardware_design2", {"source": round_el})
    assert hw_el["id"] == "round electric, 12 sides of 3 in brick"
    assert hw_el["firing_kind"] == "electric"
    assert hw_el["steel"] is None
    assert hw_el["electric"]["breaker_amps"] > 0
    assert hw_el["gas"] is None

    banded_round = """\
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
"""
    hw_banded = ok("hardware_design2", {"source": banded_round})
    assert hw_banded["steel"]["restraint_kind"] == "circular_bands"
    assert hw_banded["steel"]["bands"]["count"] > 0

    custom_el = """\
schema: 2
name: Custom 3-phase box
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
"""
    hw_3p = ok(
        "hardware_design2",
        {"source": custom_el, "voltage_v": 208.0, "phases": 3},
    )
    assert hw_3p["electric"]["voltage_v"] == pytest.approx(208.0)
    assert hw_3p["electric"]["phases"] == 3

    hw_gas_cold = ok("hardware_design2", {"source": gas, "ambient_temp_f": 0.0})
    hw_gas_warm = ok("hardware_design2", {"source": gas, "ambient_temp_f": 80.0})
    assert hw_gas_cold["firing_kind"] == "gas"
    assert hw_gas_cold["steel"]["buckstay_section"] is not None
    assert hw_gas_cold["gas"]["ambient_temp_f"] == pytest.approx(0.0)
    assert hw_gas_cold["gas"]["cylinders_100lb"] >= hw_gas_warm["gas"]["cylinders_100lb"]

    hw_wood = ok("hardware_design2", {"source": fast})
    assert hw_wood["firing_kind"] == "wood"
    assert hw_wood["steel"] is not None
    assert hw_wood["electric"] is None
    assert hw_wood["gas"] is None

    # hardware_design2 error paths
    assert call("hardware_design2", {"source": "name: [unclosed"})[0]
    assert call("hardware_design2", {"source": "schema: 2\nname: x\n"})[0]
    assert call("hardware_design2", {"source": fast, "voltage_v": 0.0})[0]
    assert call("hardware_design2", {"source": fast, "voltage_v": -10.0})[0]
    assert call("hardware_design2", {"source": fast, "phases": 2})[0]
    hardware_fn: Any = server.__dict__["hardware_design2"]
    with pytest.raises(ToolError, match="ambient_temp_f"):
        hardware_fn(fast, ambient_temp_f=float("nan"))
    with pytest.raises(ToolError, match="voltage_v"):
        hardware_fn(fast, voltage_v=float("inf"))

    # dxf_design2: metric default, imperial, invalid YAML, and invalid units
    dxf_metric = ok("dxf_design2", {"source": fast})
    assert dxf_metric["id"] == "fast-fire"
    assert dxf_metric["units"] == "metric"
    assert "$ACADVER\n  1\nAC1009" in dxf_metric["dxf"]
    assert "$LUNITS\n 70\n2" in dxf_metric["dxf"]
    assert "EOF" in dxf_metric["dxf"]

    dxf_imp = ok("dxf_design2", {"source": fast, "units": "imperial"})
    assert dxf_imp["units"] == "imperial"
    assert "$LUNITS\n 70\n4" in dxf_imp["dxf"]

    assert call("dxf_design2", {"source": "name: [unclosed"})[0]
    assert call("dxf_design2", {"source": "schema: 2\nname: x\n"})[0]
    assert call("dxf_design2", {"source": fast, "units": "cubits"})[0]
    dxf_fn: Any = server.__dict__["dxf_design2"]
    with pytest.raises(ToolError, match="units"):
        dxf_fn(fast, units="cubits")


def test_bricks_schedule_and_engineering_design2() -> None:
    fast = (EXAMPLES / "archive" / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")
    round_el = (EXAMPLES / "archive" / "design2" / "example-round-electric.yaml").read_text(
        encoding="utf-8"
    )
    box_el = (EXAMPLES / "archive" / "design2" / "example-electric-front-loader.yaml").read_text(
        encoding="utf-8"
    )
    hybrid = (EXAMPLES / "archive" / "design2" / "pnw-hybrid-crossdraft.yaml").read_text(
        encoding="utf-8"
    )

    # bricks_design2: arch, round, box, and invalid input
    br_arch = ok("bricks_design2", {"source": fast})
    assert br_arch["id"] == "fast-fire"
    assert br_arch["arches"]
    assert br_arch["courses"]
    assert br_arch["mortar"]["brick_count"] > 0

    round_ifb = """\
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
"""
    br_round = ok("bricks_design2", {"source": round_ifb})
    assert br_round["rings"]

    br_box = ok("bricks_design2", {"source": box_el})
    assert br_box["courses"]
    assert br_box["mortar"]["bags_25kg_hi"] >= br_box["mortar"]["bags_25kg_lo"]

    assert call("bricks_design2", {"source": "name: [unclosed"})[0]
    assert call("bricks_design2", {"source": "schema: 2\nname: x\n"})[0]

    # schedule_design2: default preset, named preset + source, custom segments, error paths
    sched_default = ok("schedule_design2")
    assert sched_default["schedule"]["estimated_cone"] == "10"
    assert "KILN CONTROLLER PROGRAM:" in sched_default["schedule"]["controller_program"]
    assert sched_default["furniture"] is None

    sched_box = ok(
        "schedule_design2",
        {
            "preset": "bisque_cone_06",
            "source": box_el,
            "name": "Studio Bisque",
            "ambient_c": 25.0,
        },
    )
    assert sched_box["schedule"]["name"] == "Studio Bisque"
    assert sched_box["schedule"]["estimated_cone"] == "06"
    assert sched_box["furniture"]["total_shelves"] > 0

    sched_custom = ok(
        "schedule_design2",
        {
            "segments": [
                {
                    "label": "Climb",
                    "target_temp_c": 1000.0,
                    "rate_c_per_hr": 100.0,
                    "hold_hr": 0.25,
                },
                {
                    "label": "Cool",
                    "target_temp_c": 600.0,
                    "rate_c_per_hr": 100.0,
                    "segment_type": "cool",
                },
            ],
            "name": "Custom Curve",
        },
    )
    assert sched_custom["schedule"]["name"] == "Custom Curve"
    assert sched_custom["schedule"]["peak_temp_c"] == pytest.approx(1000.0)

    is_err_preset, msg_preset = call("schedule_design2", {"preset": "cone_99"})
    assert is_err_preset
    assert "Unknown firing schedule preset" in msg_preset

    assert call("schedule_design2", {"segments": []})[0]
    assert call("schedule_design2", {"segments": [{"label": "Bad"}]})[0]
    assert call(
        "schedule_design2",
        {
            "segments": [
                {
                    "label": "Bad Cool",
                    "target_temp_c": 500.0,
                    "rate_c_per_hr": 100.0,
                    "segment_type": "cool",
                }
            ]
        },
    )[0]
    assert call("schedule_design2", {"source": "schema: 2\nname: x\n"})[0]
    schedule_fn: Any = server.__dict__["schedule_design2"]
    with pytest.raises(ToolError, match="ambient_c"):
        schedule_fn(ambient_c=float("nan"))
    with pytest.raises(ToolError, match="Invalid segment\\[0\\]"):
        schedule_fn(segments=["not-a-dict"])

    # engineering_design2: arch, round, hybrid, concrete-slab + door, and error paths
    eng_fast = ok("engineering_design2", {"source": fast})
    assert eng_fast["id"] == "fast-fire"
    assert eng_fast["hybrid"] is None
    assert eng_fast["foundation"]["is_concrete_slab"] is False

    eng_round = ok("engineering_design2", {"source": round_el})
    assert eng_round["id"] == "round electric, 12 sides of 3 in brick"

    eng_hybrid = ok(
        "engineering_design2",
        {"source": hybrid, "handover_temp_c": 850.0},
    )
    assert eng_hybrid["hybrid"]["handover_temp_c"] == pytest.approx(850.0)
    assert any(s["id"] == "hybrid-elements" for s in eng_hybrid["check_sheets"])
    assert all(s["status"] != "error" for s in eng_hybrid["check_sheets"])

    slab_door_yaml = """\
schema: 2
name: Concrete slab door kiln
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
"""
    eng_slab = ok("engineering_design2", {"source": slab_door_yaml, "moisture_pct": 5.0})
    assert eng_slab["foundation"]["is_concrete_slab"] is True
    assert eng_slab["foundation"]["moisture_pct"] == pytest.approx(5.0)
    assert eng_slab["foundation"]["underside_temp_c"] is not None
    assert eng_slab["door_headers"]["doors"]
    assert any(s["id"] == "foundation-slab" for s in eng_slab["check_sheets"])

    assert call("engineering_design2", {"source": "name: [unclosed"})[0]
    assert call("engineering_design2", {"source": fast, "moisture_pct": -1.0})[0]
    assert call("engineering_design2", {"source": fast, "moisture_pct": 12.0})[0]
    eng_fn: Any = server.__dict__["engineering_design2"]
    with pytest.raises(ToolError, match="moisture_pct"):
        eng_fn(fast, moisture_pct=float("nan"))
    with pytest.raises(ToolError, match="handover_temp_c"):
        eng_fn(fast, handover_temp_c=float("inf"))

    # analyze_design2(resolve=True), synthesize_design2, list_resolved_kilns, get_resolved_kiln
    res_fast = ok(
        "analyze_design2",
        {"design": fast, "resolve": True, "run_firing": True, "firing_limit_s": 1200.0},
    )
    assert res_fast["resolved"] is True
    assert res_fast["choices"]
    assert res_fast["benchmarks"]

    synth = ok(
        "synthesize_design2",
        {
            "ware_volume_l": 180.0,
            "target_cone": "6",
            "fuel_kind": "electric",
            "draft_kind": "none",
            "atmosphere": "oxidation",
            "run_firing": False,
        },
    )
    assert "schema: 2" in synth["yaml_text"]
    assert len(synth["precedents"]) == 3

    synth_fn: Any = server.__dict__["synthesize_design2"]
    with pytest.raises(ToolError, match="ware_volume_l"):
        synth_fn(ware_volume_l=-10.0)

    from kilndesigner.resolved.surface import RESOLVED_TO_DESIGN2

    resolved_resp = ok("list_resolved_kilns")
    assert len(resolved_resp["kilns"]) == len(RESOLVED_TO_DESIGN2)
    resolved_detail_data = ok("get_resolved_kiln", {"model_id": "skutt-km-1227-3"})
    assert resolved_detail_data["id"] == "skutt-km-1227-3"
    assert resolved_detail_data["part_count"] > 0
    assert call("get_resolved_kiln", {"model_id": "missing-model"})[0]

    synth_res = ok(
        "synthesize_resolved_kiln",
        {
            "ware_volume_l": 180.0,
            "target_cone": "6",
            "fuel_kind": "electric",
            "draft_kind": "none",
            "atmosphere": "oxidation",
            "tolerance_mm": 10.0,
        },
    )
    assert synth_res["kind"] == "box-electric"
    assert "schema: 3" in synth_res["yaml_text"]
    assert synth_res["part_count"] > 40
    assert "mesh" not in synth_res
    assert call("synthesize_resolved_kiln", {"ware_volume_l": -5.0})[0]

    ver_res = ok("verify_resolved_kiln", {"model_id_or_yaml": "skutt-km-1227-3"})
    assert ver_res["overlaps_count"] == 0
    assert call("verify_resolved_kiln", {"model_id_or_yaml": "missing-model"})[0]

    bom_res = ok("get_resolved_kiln_bom", {"model_id": "skutt-km-1227-3"})
    assert bom_res["totals"]["part_count"] > 50
    assert call("get_resolved_kiln_bom", {"model_id": "missing-model"})[0]

    bom_strict = ok("bom_design2", {"yaml_text": fast, "resolve": False})
    bom_resolved = ok("bom_design2", {"yaml_text": fast, "resolve": True})
    assert bom_resolved["total_bricks"] >= bom_strict["total_bricks"]
    assert bom_resolved["total_mass_kg"] >= bom_strict["total_mass_kg"]

    dxf_res = ok("export_resolved_kiln_dxf", {"model_id": "skutt-km-1227-3", "units": "metric"})
    assert "AC1009" in dxf_res["dxf"]
    assert "PLAN CUT (mm)" in dxf_res["dxf"]
    assert call("export_resolved_kiln_dxf", {"model_id": "missing-model"})[0]

    # analyze_resolved_kiln: by model_id, with is_yaml=True, run_firing=True, and errors
    ar_res = ok("analyze_resolved_kiln", {"model_id_or_yaml": "skutt-km-1227-3"})
    assert ar_res["id"] == "skutt-km-1227-3"
    assert ar_res["report"]["heat"] is not None
    assert ar_res["hardware"] is not None
    assert ar_res["foundation"] is not None
    assert ar_res["door_headers"] is not None
    assert call("analyze_resolved_kiln", {"model_id_or_yaml": "missing-model"})[0]
    assert call("analyze_resolved_kiln", {"model_id_or_yaml": "bad: [", "is_yaml": True})[0]

    ar_yaml = ok(
        "analyze_resolved_kiln",
        {"model_id_or_yaml": synth_res["yaml_text"], "is_yaml": True, "run_firing": True},
    )
    assert ar_yaml["report"]["heat"] is not None
    assert ar_yaml["hardware"]["electric"] is not None

    # get_resolved_kiln_sheet_svg: valid, units validation, and missing model
    svg_res = ok("get_resolved_kiln_sheet_svg", {"model_id": "skutt-km-1227-3"})
    assert svg_res["id"] == "skutt-km-1227-3"
    assert svg_res["units"] == "imperial"
    assert "<svg" in svg_res["svg"]
    svg_metric = ok(
        "get_resolved_kiln_sheet_svg", {"model_id": "skutt-km-1227-3", "units": "metric"}
    )
    assert svg_metric["units"] == "metric"
    assert "<svg" in svg_metric["svg"]
    assert call("get_resolved_kiln_sheet_svg", {"model_id": "missing-model"})[0]
    assert call("get_resolved_kiln_sheet_svg", {"model_id": "skutt-km-1227-3", "units": "cubits"})[
        0
    ]
    sheet_fn: Any = server.__dict__["get_resolved_kiln_sheet_svg"]
    with pytest.raises(ToolError, match="units"):
        sheet_fn("skutt-km-1227-3", units="cubits")

    cast_lib = ok("list_castable_library")
    assert len(cast_lib["ingredients"]) >= 29
    assert any(r["id"] == "diy-foamed-dextrin-hot-face" for r in cast_lib["studio_recipes"])


def test_resolved_schema_resource_and_server_json() -> None:
    from kilndesigner.resolved import build

    schema = read("kilndesigner://schema/resolved")
    assert schema["schema_version"] == 3
    assert schema["kind_count"] == len(build.KINDS)
    assert set(schema["kinds"]) == set(build.KINDS)
    for meta in schema["kinds"].values():
        assert isinstance(meta["model"], str)
        assert meta["model"]
        assert isinstance(meta["fields"], list)
        assert "kind" in meta["fields"]
        assert isinstance(meta["has_draft"], bool)
        assert isinstance(meta["has_surface_load"], bool)

    manifest_path = Path(__file__).resolve().parents[1] / "server.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["name"] == "io.github.AaronFilson/kilndesigner-mcp"
    assert manifest["packages"][0]["registryType"] == "pypi"
    assert manifest["packages"][0]["runtimeHint"] == "uvx"
    assert manifest["remotes"][0] == {
        "type": "streamable-http",
        "url": "https://kilndesigner.glazecalcapp.com/mcp",
    }


def test_build_streamable_http_asgi_app() -> None:
    from starlette.testclient import TestClient

    app = server.build_streamable_http_asgi_app()
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        resp = client.post("/mcp", json=payload, headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["result"]["serverInfo"]["name"] == "kilndesigner"


def test_compare_firing_log_and_burner_mold_kits_tools() -> None:
    fast = (EXAMPLES / "archive" / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")
    csv_log = "time_min,temp_c\n0,20\n60,200\n120,450\n180,750\n240,1050\n"
    res = server.compare_firing_log(fast, csv_log, format_hint="auto", calibrate=False)
    assert res["point_count"] == 5
    assert res["rmse_k"] >= 0.0

    with pytest.raises(ToolError):
        server.compare_firing_log(fast, "not enough data", calibrate=False)

    resolved_src = (EXAMPLES / "resolved" / "skutt-km-1227-3.yaml").read_text(encoding="utf-8")
    res_s3 = server.compare_firing_log(resolved_src, csv_log, calibrate=False)
    assert res_s3["point_count"] == 5

    kits = server.describe_cast_burner_mold_kits(kind="pilot", bed="standard")
    assert kits["version"] == "v4.3"
    assert len(kits["kits"]) == 1
    assert kits["kits"][0]["assembly_overlap_mm3"] == 0.0
