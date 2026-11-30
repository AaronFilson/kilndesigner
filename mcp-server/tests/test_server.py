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
        "list_templates",
        "get_template",
        "list_examples",
        "get_example",
        "validate_design",
        "build_design",
        "simulate_firing",
        "start_design",
        "compare_designs",
        "list_design2_examples",
        "get_design2_example",
        "list_design2_templates",
        "get_design2_template",
        "validate_design2",
        "analyze_design2",
    }
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    assert mcp.instructions is not None
    for needle in (
        "schema: 2",
        "ADR 0018",
        "list_design2_templates",
        "get_design2_template",
        "list_design2_examples",
        "validate_design2",
        "analyze_design2",
    ):
        assert needle in mcp.instructions


def test_templates_and_one_template() -> None:
    listed = ok("list_templates")["templates"]
    crossdraft = next(t for t in listed if t["id"] == "gas-crossdraft")
    assert crossdraft["fuel"] == "gas"
    assert crossdraft["cone"] == "10"
    assert {t["fuel"] for t in listed} >= {"electric", "gas", "hybrid", "wood", "coal", "oil"}
    design = ok("get_template", {"id": "gas-crossdraft"})["design"]
    assert ok("validate_design", {"design": design})["valid"]
    is_error, text = call("get_template", {"id": "nope"})
    assert is_error
    assert "gas-crossdraft" in text


def test_examples(monkeypatch: pytest.MonkeyPatch) -> None:
    names = [e["name"] for e in ok("list_examples")["examples"]]
    assert "electric-front-loader" in names
    design = ok("get_example", {"name": "electric-front-loader"})["design"]
    assert design == (EXAMPLES / "electric-front-loader.yaml").read_text(encoding="utf-8")
    assert call("get_example", {"name": "../pyproject"})[0]
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(EXAMPLES / "missing"))
    assert ok("list_examples")["examples"] == []
    assert call("get_example", {"name": "electric-front-loader"})[0]


def test_validate_refuses_with_the_reason() -> None:
    assert ok("validate_design", {"design": "name: [unclosed"})["valid"] is False
    result = ok("validate_design", {"design": "schema: 1\nname: x\n"})
    assert result["valid"] is False
    assert any(e.startswith("chamber") for e in result["errors"])


def test_build_carries_the_working() -> None:
    design = (EXAMPLES / "electric-front-loader.yaml").read_text(encoding="utf-8")
    report = ok("build_design", {"design": design})
    steps = report["heat_loss"]["working"]
    assert steps
    assert {"name", "value"} <= steps[0].keys()
    assert report["electric"]["installed_power"]
    is_error, text = call("build_design", {"design": "name: [unclosed"})
    assert is_error
    assert "YAML" in text
    assert call("build_design", {"design": "schema: 1\n"})[0]


def test_build_refuses_what_the_engine_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_: object) -> None:
        raise ValueError("outside the checked range")

    monkeypatch.setattr(server, "design_report", refuse)
    design = (EXAMPLES / "electric-front-loader.yaml").read_text(encoding="utf-8")
    is_error, text = call("build_design", {"design": design})
    assert is_error
    assert "outside the checked range" in text
    start = {"fuel": "gas", "cone": "10", "stacking_volume": "12 ft**3", "budget_usd": 3000}
    assert call("start_design", start)[0]


@pytest.mark.slow
def test_simulate_a_firing() -> None:
    design = (EXAMPLES / "electric-front-loader.yaml").read_text(encoding="utf-8")
    result = ok("simulate_firing", {"design": design})
    assert result["working"]
    assert "points" not in result
    assert result["duration_h"] > 0
    is_error, text = call("simulate_firing", {"design": design, "switch_over": "12 in"})
    assert is_error
    assert "temperature" in text


def test_start_a_cone_10_gas_kiln_for_12_cubic_feet_under_3000() -> None:
    result = ok(
        "start_design",
        {
            "fuel": "gas",
            "cone": "10",
            "stacking_volume": "12 ft**3",
            "kind": "cross-draft",
            "budget_usd": 3000,
        },
    )
    assert result["template"] == "gas-crossdraft"
    assert isinstance(result["within_budget"], bool)
    names = [s["name"] for s in result["working"]]
    assert names[:3] == [
        "Kind",
        "Nearest template by chamber volume",
        "Chamber volume against the volume asked for",
    ]
    assert "Priced materials against the budget" in names
    assert ok("validate_design", {"design": result["design"]})["cone"] == "10"


def test_start_design_sets_the_cone_and_falls_back_on_kind() -> None:
    result = ok(
        "start_design",
        {"fuel": "electric", "cone": "6", "stacking_volume": "7 ft**3", "kind": "zzz"},
    )
    assert result["cone"] == "6"
    assert result["working"][0]["value"] == "none matched"
    assert any(s["name"] == "Cone" for s in result["working"])
    assert "within_budget" not in result


def test_start_design_refusals() -> None:
    base = {"fuel": "gas", "cone": "10", "stacking_volume": "12 ft**3"}
    assert "volume" in call("start_design", {**base, "stacking_volume": "12 in"})[1]
    assert call("start_design", {**base, "stacking_volume": "0 ft**3"})[0]
    assert call("start_design", {**base, "cone": "99"})[0]
    assert call("start_design", {**base, "fuel": "steam"})[0]


def test_start_design_with_no_template_of_the_fuel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_template_facts", tuple)
    assert (
        "No template"
        in call("start_design", {"fuel": "gas", "cone": "10", "stacking_volume": "12 ft**3"})[1]
    )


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


def test_compare_two_designs_with_the_working() -> None:
    gas = (EXAMPLES / "gas-crossdraft.yaml").read_text(encoding="utf-8")
    result = ok("compare_designs", {"designs": ["example:electric-front-loader", gas]})
    assert result["rows"][0] == "Chamber volume"
    assert len(result["table"]["Chamber volume"]) == 2
    assert result["table"]["Installed power"][1] is None
    electric, burners = result["designs"]
    assert electric["design"] == "electric-front-loader"
    assert electric["working"]["Heat loss at top"]
    assert electric["working"]["Installed power"]
    assert burners["working"]["Burner input"]
    assert "lines" in burners["working"]["Materials (priced)"]
    assert "firing" not in electric
    hybrid = ok(
        "compare_designs",
        {"designs": ["example:pnw-hybrid-crossdraft", "template:gas-crossdraft"]},
    )["designs"][0]
    assert hybrid["working"]["Switch to burners at"]


def test_compare_refusals(monkeypatch: pytest.MonkeyPatch) -> None:
    assert "two or more" in call("compare_designs", {"designs": ["template:gas-crossdraft"]})[1]
    assert call("compare_designs", {"designs": ["template:nope", "template:gas-crossdraft"]})[0]
    assert call("compare_designs", {"designs": ["example:nope", "template:gas-crossdraft"]})[0]

    def refuse(_: object) -> None:
        raise ValueError("outside the checked range")

    monkeypatch.setattr(server, "design_report", refuse)
    is_error, text = call(
        "compare_designs", {"designs": ["template:gas-crossdraft", "template:gas-crossdraft"]}
    )
    assert is_error
    assert "outside the checked range" in text


def test_compare_with_a_firing_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_: object) -> None:
        raise ValueError("not simulated here")

    monkeypatch.setattr(server, "simulate_firing_run", refuse)
    result = ok(
        "compare_designs",
        {"designs": ["template:gas-crossdraft", "example:electric-front-loader"], "simulate": True},
    )
    assert result["designs"][0]["firing"] == {"refused": "not simulated here"}


@pytest.mark.slow
def test_compare_with_the_firings() -> None:
    result = ok(
        "compare_designs",
        {"designs": ["example:electric-front-loader", "example:round-electric"], "simulate": True},
    )
    firing = result["designs"][0]["firing"]
    assert firing["duration_h"] > 0
    assert firing["energy_kwh"] > 0
    assert firing["working"]
    assert "points" not in firing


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
        "kilndesigner://materials",
        "kilndesigner://alloys",
    }
    assert templates == {
        "kilndesigner://materials/{id}",
        "kilndesigner://templates/{id}/checks",
        "kilndesigner://examples/{name}/checks",
    }
    assert prompts == {"design_from_brief", "explain_finding"}


def test_the_schema_materials_and_alloys() -> None:
    assert "chamber" in read("kilndesigner://schema/design")["properties"]
    listed = read("kilndesigner://materials")["materials"]
    assert all(m["source"] for m in listed)
    one = read(f"kilndesigner://materials/{listed[0]['id']}")
    assert one == listed[0]
    assert "the library has" in read_fails("kilndesigner://materials/nope")
    assert all(a["source"] for a in read("kilndesigner://alloys")["alloys"])


def test_the_formula_sheets_behind_the_checks(monkeypatch: pytest.MonkeyPatch) -> None:
    sheets = [
        read(f"kilndesigner://examples/{p.stem}/checks") for p in sorted(EXAMPLES.glob("*.yaml"))
    ]
    checks = [c for s in sheets for c in s["checks"]]
    assert checks
    # A formula sheet, or a stated rule where there is no formula (ADR 0013)
    assert {c["level"] for c in checks} >= {"warning"}
    assert all(c["check"]["cells"] or c["check"]["rule"] for c in checks)
    assert read("kilndesigner://templates/gas-crossdraft/checks")["design"]
    assert "No template" in read_fails("kilndesigner://templates/nope/checks")
    assert "No example" in read_fails("kilndesigner://examples/nope/checks")

    def refuse(_: object) -> None:
        raise ValueError("outside the checked range")

    monkeypatch.setattr(server, "design_report", refuse)
    failed = read_fails("kilndesigner://templates/gas-crossdraft/checks")
    assert "outside the checked range" in failed


def test_the_prompts() -> None:
    async def run() -> tuple[str, str]:
        async with Client(mcp) as client:
            brief = await client.get_prompt(
                "design_from_brief", {"brief": "cone 10 gas, 12 cu ft, under $3000"}
            )
            explain = await client.get_prompt(
                "explain_finding", {"design": "name: x", "finding": "W1"}
            )
        texts: list[str] = []
        for result in (brief, explain):
            content = result.messages[0].content
            assert isinstance(content, TextContent)
            texts.append(content.text)
        return texts[0], texts[1]

    brief, explain = anyio.run(run)
    assert "cone 10 gas, 12 cu ft" in brief
    for tool in ("start_design", "build_design", "compare_designs"):
        assert tool in brief
    assert "W1" in explain
    assert "name: x" in explain


def test_design2_examples_and_traversal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    examples = ok("list_design2_examples")["examples"]
    by_name = {e["name"]: e["kiln"] for e in examples}
    assert by_name["fast-fire"] == "Olsen fast-fire wood kiln"
    assert by_name["olsen-kit-24"] == "Olsen 24 kit"

    source = ok("get_design2_example", {"name": "fast-fire"})["design"]
    assert source == (EXAMPLES / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")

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
    fast = (EXAMPLES / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")
    res = ok("validate_design2", {"design": fast})
    assert res["valid"] is True
    assert res["id"] == "fast-fire"
    assert res["name"] == "Olsen fast-fire wood kiln"
    assert res["chambers"] == ["chamber"]
    assert res["roofs"] == ["arch"]
    assert res["fuels"] == ["wood"]
    assert isinstance(res["missing"], list)

    olsen = (EXAMPLES / "design2" / "olsen-kit-24.yaml").read_text(encoding="utf-8")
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
    fast = (EXAMPLES / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")
    report = ok("analyze_design2", {"design": fast})
    assert report["id"] == "fast-fire"
    assert report["statics"]["stands"] == {"cold": True, "hot": True}
    assert report["heat"]["numbers"]["volume"] > 0
    assert report["steps"]
    assert report["units"]["temperature"] == "K"

    olsen = (EXAMPLES / "design2" / "olsen-kit-24.yaml").read_text(encoding="utf-8")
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
    assert source == (EXAMPLES / "design2" / "template-electric-front-loader.yaml").read_text(
        encoding="utf-8"
    )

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
    (d2_dir / "template-research.yaml").write_text(
        "schema: 2\nname: Research Draft\nmode: research\n", encoding="utf-8"
    )
    (d2_dir / "template-nondict.yaml").write_text("- not a mapping\n", encoding="utf-8")
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "examples"))
    filtered = ok("list_design2_templates")
    assert filtered["templates"] == [{"name": "template-user", "kiln": "User Template"}]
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
