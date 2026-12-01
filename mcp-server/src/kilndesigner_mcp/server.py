"""The MCP server: the engine's design, analysis and firing tools for AI assistants (ADR 0016).

Every tool runs the engine on what it is given and stores nothing. A result is the engine's own
model, dumped to JSON with its working (the steps, formulas, inputs and references) and its
explicit missing items, as structured content and as the same JSON in text. A design the engine
refuses comes back as a tool error with the engine's reason, never a guess (ADR 0009).
"""

from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path
from typing import Any

import yaml
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.types import ToolAnnotations
from pydantic import ValidationError

from kilndesigner.design2 import Design as Design2
from kilndesigner.design2 import parse as parse_design2
from kilndesigner.library import UnknownEntryError, alloys, material, materials
from kilndesigner.v2 import V2_ENGINE_VERSION, KilnSpec, design_spec, from_design

INSTRUCTIONS = """\
Kilndesigner designs kilns from ADR 0018 (schema: 2, design2) YAML files and works out SI
statics, heat, and transient firing. Every number comes with its provenance steps and published
sources, and anything absent or unmodelled is reported explicitly in missing.

For schema: 2 (ADR 0018) designs, use list_design2_templates and get_design2_template for starter
user templates, list_design2_examples and get_design2_example for reference examples,
validate_design2 to check a design (resolving follows: inheritance), and analyze_design2 (with
optional run_firing=True and firing_limit_s) to compute SI statics, heat, and transient firing.
The engine refuses what is invalid or not modelled with a reason: pass that reason on rather than
working around it. The resources hold the design2 JSON Schema and the materials and element alloy
libraries with their sources."""

mcp = MCPServer(
    "kilndesigner",
    title="Kilndesigner",
    instructions=INSTRUCTIONS,
    version=V2_ENGINE_VERSION,
    website_url="https://github.com/AaronFilson/kilndesigner",
)

READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=False)


def _examples_folder() -> Path | None:
    """The repository's examples/, or KILNDESIGNER_EXAMPLES; None when neither is there."""
    configured = os.environ.get("KILNDESIGNER_EXAMPLES")
    folder = Path(configured) if configured else Path(__file__).resolve().parents[3] / "examples"
    return folder if folder.is_dir() else None


def _design2_folder() -> Path | None:
    folder = _examples_folder()
    if folder is None:
        return None
    d2 = folder / "design2"
    return d2 if d2.is_dir() else None


def _load_yaml(text: str) -> Any:
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    return yaml.load(text, Loader=loader)


def _design2_entries(pattern: str, *, user_only: bool = False) -> list[dict[str, str]] | None:
    d2 = _design2_folder()
    if d2 is None:
        return None
    out: list[dict[str, str]] = []
    for path in sorted(d2.glob(pattern)):
        raw = _load_yaml(path.read_text(encoding="utf-8"))
        is_dict = isinstance(raw, dict)
        if user_only and (not is_dict or raw.get("mode") != "user"):
            continue
        title = raw.get("name") if is_dict else None
        out.append({"name": path.stem, "kiln": title if isinstance(title, str) else path.stem})
    return out


def _design2_source(name: str) -> str | None:
    d2 = _design2_folder()
    if d2 is None:
        return None
    root = d2.resolve()
    path = (root / f"{name}.yaml").resolve()
    if path.is_relative_to(root) and path.is_file():
        return path.read_text(encoding="utf-8")
    return None


@mcp.tool(annotations=READ_ONLY)
def list_design2_examples() -> dict[str, Any]:
    """The ADR 0018 (design2) example designs in ``examples/design2/``."""
    entries = _design2_entries("*.yaml")
    if entries is None:
        return {
            "examples": [],
            "note": "No examples/design2 folder here (set KILNDESIGNER_EXAMPLES).",
        }
    return {"examples": entries}


def _design2_example(name: str) -> str:
    text = _design2_source(name)
    if text is not None:
        return text
    raise ToolError(f"No design2 example {name!r}; list_design2_examples gives the names.")


@mcp.tool(annotations=READ_ONLY)
def get_design2_example(name: str) -> dict[str, Any]:
    """An ADR 0018 (design2) example's YAML source, by the name ``list_design2_examples`` gives."""
    return {"name": name, "design": _design2_example(name)}


@mcp.tool(annotations=READ_ONLY)
def list_design2_templates() -> dict[str, Any]:
    """The ADR 0018 (design2) user-mode templates in ``examples/design2/``."""
    entries = _design2_entries("template-*.yaml", user_only=True)
    if entries is None:
        return {
            "templates": [],
            "note": "No examples/design2 folder here (set KILNDESIGNER_EXAMPLES).",
        }
    return {"templates": entries}


def _design2_template(name: str) -> str:
    if name.startswith("template-"):
        text = _design2_source(name)
        if text is not None:
            raw = _load_yaml(text)
            if isinstance(raw, dict) and raw.get("mode") == "user":
                return text
    raise ToolError(f"No design2 template {name!r}; list_design2_templates gives the names.")


@mcp.tool(annotations=READ_ONLY)
def get_design2_template(name: str) -> dict[str, Any]:
    """An ADR 0018 (design2) user template's YAML source, by ``list_design2_templates`` name."""
    return {"name": name, "design": _design2_template(name)}


@mcp.tool(annotations=READ_ONLY)
def validate_design2(design: str) -> dict[str, Any]:
    """Check that an ADR 0018 (design2) YAML file is valid and return its resolved KilnSpec
    summary (id, name, chambers, roofs, fuels, missing) or validation errors."""
    try:
        spec = from_design(parse_design2(design, folder=_design2_folder()))
    except yaml.YAMLError as e:
        return {"valid": False, "errors": [f"not valid YAML: {e}"]}
    except ValidationError as e:
        errors = [
            f"{'.'.join(str(p) for p in err['loc']) or '(design)'}: {err['msg']}"
            for err in e.errors()
        ]
        return {"valid": False, "errors": errors}
    except ValueError as e:
        return {"valid": False, "errors": [str(e)]}
    return {
        "valid": True,
        "id": spec.id,
        "name": spec.name,
        "chambers": [c.name for c in spec.chambers],
        "roofs": [r.name for r in spec.roofs],
        "fuels": [f.name for f in spec.fuels],
        "missing": [{"path": m.path, "reason": m.reason} for m in spec.missing],
    }


def _parse_v2(design: str) -> KilnSpec:
    try:
        return from_design(parse_design2(design, folder=_design2_folder()))
    except yaml.YAMLError as e:
        raise ToolError(f"The design is not valid YAML: {e}") from e
    except ValidationError as e:
        raise ToolError(f"The design is not valid:\n{e}") from e
    except ValueError as e:
        raise ToolError(f"The design is not valid: {e}") from e


@mcp.tool(annotations=READ_ONLY)
def analyze_design2(
    design: str,
    run_firing: bool = False,
    firing_limit_s: float | None = None,
) -> dict[str, Any]:
    """Run engine v2 statics and heat (and optional transient firing) on a valid ADR 0018
    (design2) YAML file and return the unified V2Report (SI units, provenance steps, and
    explicit missing items)."""
    if firing_limit_s is not None and (not math.isfinite(firing_limit_s) or firing_limit_s <= 0):
        raise ToolError("firing_limit_s must be a positive finite number of seconds.")
    spec = _parse_v2(design)
    return design_spec(spec, run_firing=run_firing, firing_limit_s=firing_limit_s).to_dict()


# ---- Resources -------------------------------------------------------------------------------


@mcp.resource(
    "kilndesigner://schema/design",
    title="Design file JSON Schema",
    description="The JSON Schema of an ADR 0018 (schema: 2) design file.",
    mime_type="application/json",
)
def design_schema() -> str:
    return json.dumps(Design2.model_json_schema(by_alias=True), indent=2)


@mcp.resource(
    "kilndesigner://materials",
    title="Materials library",
    description=(
        "Every refractory and insulation material the engine knows, with its density, service "
        "limit, conductivity and specific heat points and the source each comes from."
    ),
    mime_type="application/json",
)
def materials_resource() -> str:
    return json.dumps(
        {"materials": [m.model_dump(mode="json") for m in materials().values()]}, indent=2
    )


@mcp.resource(
    "kilndesigner://materials/{id}",
    title="One material",
    description="A material from the library by its id, with its cited values.",
    mime_type="application/json",
)
def material_resource(id: str) -> str:
    try:
        return json.dumps(material(id).model_dump(mode="json"), indent=2)
    except UnknownEntryError as e:
        raise ResourceError(str(e)) from e


@mcp.resource(
    "kilndesigner://alloys",
    title="Element alloys",
    description="The element wire alloys, with resistivity, temperature limits and sources.",
    mime_type="application/json",
)
def alloys_resource() -> str:
    return json.dumps({"alloys": [a.model_dump(mode="json") for a in alloys().values()]}, indent=2)


# ---- Prompts ---------------------------------------------------------------------------------


@mcp.prompt(title="Design a kiln from a brief")
def design_from_brief(brief: str) -> str:
    """Walk through designing an ADR 0018 (design2) kiln from a potter's brief."""
    return f"""\
Design a kiln for this brief, with the kilndesigner schema: 2 (design2) tools:

{brief}

1. Read from the brief the fuel, the cone or target temperature, the chamber size, and any kind
   of kiln (front-loader, round, cross-draft, catenary, car). Ask for what the brief doesn't say
   rather than guessing; firing time is the potter's choice, not a fault.
2. Call list_design2_templates to see available user-mode templates, then call
   get_design2_template on the closest match.
3. Adapt the schema: 2 YAML (modifying dimensions, materials, elements, or burners as needed, or
   inheriting via follows:), then call validate_design2 and fix any validation errors it reports.
4. Call analyze_design2 (passing run_firing=True and optional firing_limit_s when transient firing
   is required). Report the statics, heat numbers, provenance steps, and every entry in missing
   with its SI units and sources. Don't work around an unmodelled field; pass its reason on."""


def main() -> None:
    """Run the server: over stdio, or with --http on a local stateless Streamable HTTP endpoint."""
    if "--http" in sys.argv[1:]:
        mcp.run("streamable-http", host="127.0.0.1", stateless_http=True, json_response=True)
    else:
        mcp.run()
