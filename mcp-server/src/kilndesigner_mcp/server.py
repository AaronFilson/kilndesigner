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
from typing import Any, Literal

import yaml
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError
from mcp.types import ToolAnnotations
from pydantic import ValidationError

from kilndesigner.design2 import Design as Design2
from kilndesigner.design2 import parse as parse_design2
from kilndesigner.design2.follows import link, merged
from kilndesigner.design2.loader import safe_sibling_yaml
from kilndesigner.ingredients import ingredients
from kilndesigner.library import UnknownEntryError, alloys, material, materials
from kilndesigner.resolved.surface import (
    list_resolved_models,
    resolved_bom,
    resolved_detail,
    resolved_dxf,
    verify_resolved_model,
)
from kilndesigner.resolved.synthesize import synthesize_resolved
from kilndesigner.v2 import (
    V2_ENGINE_VERSION,
    KilnSpec,
    ScheduleSegment,
    bom_from_spec,
    bricks_from_spec,
    build_plan_dxf,
    build_plan_svg,
    check_sheets_from_report,
    checks_from_report,
    design_spec,
    door_headers_from_spec,
    envelope_from_spec,
    evaluate_schedule,
    foundation_from_spec,
    from_design,
    furniture_from_spec,
    hardware_from_spec,
    hybrid_from_spec,
    model_castable_mix,
    preset_schedules,
    studio_recipes,
)
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.synthesize import KilnDesignBrief, synthesize_kiln

INSTRUCTIONS = """\
Kilndesigner designs kilns from ADR 0018 (schema: 2, design2) YAML files and works out SI
statics, heat, transient firing, 2D geometry, Bills of Materials, brick/mortar schedules,
firing schedules & kiln furniture, hardware sizing, foundation/door/hybrid engineering, DXF
blueprints, and engineering checks. Every number comes with its provenance steps and published
sources, and anything absent or unmodelled is reported explicitly in missing.

For schema: 2 (ADR 0018) designs, use list_design2_catalog (or list_design2_templates /
get_design2_template for starter user templates, and list_design2_examples / get_design2_example
for reference examples), list_castable_library for raw castable ingredients and studio recipes,
validate_design2 to check a design (resolving follows: inheritance),
analyze_design2 (with optional run_firing=True and firing_limit_s) for SI statics, heat, and
transient firing, geometry_design2 for 2D plan/section geometry (and optional SVG), dxf_design2 for
AutoCAD R12 DXF blueprints, bom_design2 for brick/fibre/castable Bills of Materials,
bricks_design2 for arch/ring taper brick schedules and BNZ mortar estimates, schedule_design2 for
firing schedule curves, controller programs, and shelf furniture layouts, hardware_design2 for
steel restraint, electric element/NEC supply, and gas/propane tank sizing, engineering_design2 for
concrete slab spalling, door headers, hybrid firing handover, and evaluable check sheets,
checks_design2 for grounded engineering checks, and compare_design2 to compare two designs side by
side. The engine refuses what is invalid or not modelled with a reason: pass that reason on rather
than working around it. The resources hold the design2 JSON Schema and the materials and element
alloy libraries with their sources."""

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
    d2 = folder / "archive" / "design2"
    if not d2.is_dir():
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
    path = safe_sibling_yaml(d2, name)
    if path is not None:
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
    resolve: bool = False,
) -> dict[str, Any]:
    """Run engine v2 statics and heat (and optional transient firing) on a valid ADR 0018
    (design2) YAML file and return the unified V2Report (SI units, provenance steps, explicit
    missing items, and optional explicit-choice gap completion when resolve=True)."""
    if firing_limit_s is not None and (not math.isfinite(firing_limit_s) or firing_limit_s <= 0):
        raise ToolError("firing_limit_s must be a positive finite number of seconds.")
    spec = _parse_v2(design)
    if resolve:
        return design_spec(
            spec, run_firing=run_firing, firing_limit_s=firing_limit_s, resolve=True
        ).to_dict()
    return design_spec(spec, run_firing=run_firing, firing_limit_s=firing_limit_s).to_dict()


def _taken_word(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if value.get("value") is not None:
            return str(value["value"])
        readings = value.get("readings")
        if isinstance(readings, list):
            for reading in readings:
                if (
                    isinstance(reading, dict)
                    and reading.get("taken")
                    and reading.get("value") is not None
                ):
                    return str(reading["value"])
            for reading in readings:
                if isinstance(reading, dict) and reading.get("value") is not None:
                    return str(reading["value"])
    return None


def _load_raw_yaml(path: Path, raw_cache: dict[Path, Any]) -> Any:
    if path not in raw_cache:
        raw_cache[path] = _load_yaml(path.read_text(encoding="utf-8"))
    return raw_cache[path]


def _resolve_raw_follows(
    data: dict[str, Any],
    folder: Path,
    raw_cache: dict[Path, Any],
    busy: tuple[str, ...] = (),
) -> dict[str, Any]:
    found = link(data)
    if found is None:
        return data
    name, drop = found
    parent = safe_sibling_yaml(folder, name)
    if name in busy or parent is None:
        return data
    parent_raw = _load_raw_yaml(parent, raw_cache)
    if not isinstance(parent_raw, dict):
        return data
    base = _resolve_raw_follows(parent_raw, folder, raw_cache, (*busy, name))
    return merged(base, data, name, drop)


def _catalog_entry(path: Path, folder: Path, raw_cache: dict[Path, Any]) -> dict[str, Any] | None:
    raw = _load_raw_yaml(path, raw_cache)
    if not isinstance(raw, dict):
        return None
    resolved = _resolve_raw_follows(raw, folder, raw_cache)
    mode = resolved.get("mode")
    category: Literal["reference", "template", "user"]
    if mode == "reference":
        category = "reference"
    elif path.name.startswith("template-"):
        category = "template"
    else:
        category = "user"
    name = resolved.get("name")
    title = name if isinstance(name, str) else path.stem

    fuels: list[str] = []
    roof_forms: list[str] = []
    chamber_count = 0
    parts = resolved.get("parts")
    if isinstance(parts, dict):
        for part_name, part in parts.items():
            if not isinstance(part, dict):
                continue
            kind = part.get("kind")
            if kind == "chamber":
                chamber_count += 1
            elif kind == "fuel":
                fuel_label = _taken_word(part.get("fuel")) or str(part_name)
                if fuel_label not in fuels:
                    fuels.append(fuel_label)
            elif kind == "elements" and "electric" not in fuels:
                fuels.append("electric")
            elif kind == "roof":
                form_label = _taken_word(part.get("form"))
                if form_label and form_label not in roof_forms:
                    roof_forms.append(form_label)

    target_cone: str | None = None
    firing = resolved.get("firing")
    if isinstance(firing, dict) and isinstance(firing.get("targets"), dict):
        fallback_cone: str | None = None
        for target in firing["targets"].values():
            if not isinstance(target, dict):
                continue
            cone = _taken_word(target.get("cone"))
            if cone is None:
                continue
            if target.get("during") is None:
                target_cone = cone
                break
            if fallback_cone is None:
                fallback_cone = cone
        if target_cone is None:
            target_cone = fallback_cone

    return {
        "id": path.stem,
        "name": title,
        "category": category,
        "fuels": fuels,
        "roof_forms": roof_forms,
        "chamber_count": chamber_count,
        "target_cone": target_cone,
    }


@mcp.tool(annotations=READ_ONLY)
def list_design2_catalog(
    category: str | None = None,
    fuel: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    """List ADR 0018 (design2) catalog entries in ``examples/design2/``, optionally filtered
    by category (reference, template, user), fuel, or search text."""
    d2 = _design2_folder()
    if d2 is None:
        return {
            "entries": [],
            "count": 0,
            "note": "No examples/design2 folder here (set KILNDESIGNER_EXAMPLES).",
        }
    raw_cache: dict[Path, Any] = {}
    entries = [
        entry
        for path in sorted(d2.glob("*.yaml"))
        if (entry := _catalog_entry(path, d2, raw_cache)) is not None
    ]
    if category is not None:
        cat_q = category.strip().lower()
        entries = [e for e in entries if str(e["category"]).lower() == cat_q]
    if fuel is not None:
        fuel_q = fuel.strip().lower()
        entries = [e for e in entries if any(fuel_q in f.lower() for f in e["fuels"])]
    if search is not None:
        q = search.strip().lower()
        entries = [
            e
            for e in entries
            if q
            in " ".join(
                [
                    str(e["id"]),
                    str(e["name"]),
                    str(e["category"]),
                    *e["fuels"],
                    *e["roof_forms"],
                    str(e["target_cone"] or ""),
                ]
            ).lower()
        ]
    return {"entries": entries, "count": len(entries)}


@mcp.tool(annotations=READ_ONLY)
def geometry_design2(
    yaml_text: str, include_svg: bool = False, resolve: bool = False
) -> dict[str, Any]:
    """Extract 2D plan (x-y) and cross-section (x-z) geometry preview from a valid ADR 0018
    (design2) YAML design, optionally embedding the dimensioned SVG blueprint."""
    raw_spec = _parse_v2(yaml_text)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    preview = envelope_from_spec(spec)
    result = preview.to_dict()
    if include_svg:
        result["svg"] = build_plan_svg(spec, preview=preview)
    return result


@mcp.tool(annotations=READ_ONLY)
def bom_design2(yaml_text: str, resolve: bool = False) -> dict[str, Any]:
    """Compute a pure-KilnSpec Bill of Materials (bricks net and +10% waste, fibre rolls,
    castable batch sheets, totals, and provenance) from a valid ADR 0018 YAML design."""
    raw_spec = _parse_v2(yaml_text)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    return bom_from_spec(spec).to_dict()


@mcp.tool(annotations=READ_ONLY)
def hardware_design2(
    source: str,
    ambient_temp_f: float = 40.0,
    voltage_v: float = 240.0,
    phases: int = 1,
    resolve: bool = False,
) -> dict[str, Any]:
    """Size structural steel restraints, electric elements and NEC 125% supply circuits, and gas
    burner / propane tank supply from a valid ADR 0018 (design2) YAML design."""
    if not math.isfinite(ambient_temp_f):
        raise ToolError("ambient_temp_f must be a finite number.")
    if not math.isfinite(voltage_v) or voltage_v <= 0:
        raise ToolError("voltage_v must be a positive finite number.")
    if phases not in (1, 3):
        raise ToolError("phases must be 1 or 3.")
    raw_spec = _parse_v2(source)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    return hardware_from_spec(
        spec,
        ambient_temp_f=ambient_temp_f,
        voltage_v=voltage_v,
        phases=phases,
    ).to_dict()


@mcp.tool(annotations=READ_ONLY)
def dxf_design2(
    source: str,
    units: Literal["metric", "imperial"] = "metric",
    resolve: bool = False,
) -> dict[str, Any]:
    """Generate a pure-Python AutoCAD R12 (AC1009) ASCII DXF blueprint (plan and cross-section)
    from a valid ADR 0018 (design2) YAML design in metric or imperial units."""
    if units not in ("metric", "imperial"):
        raise ToolError("units must be 'metric' or 'imperial'.")
    raw_spec = _parse_v2(source)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    return {
        "id": spec.id,
        "name": spec.name,
        "units": units,
        "dxf": build_plan_dxf(spec, units=units),
    }


@mcp.tool(annotations=READ_ONLY)
def checks_design2(yaml_text: str, resolve: bool = False) -> dict[str, Any]:
    """Run grounded engineering checks (statics, material service temperature, arch proportions,
    thermal completion, and missing inputs) on a valid ADR 0018 YAML design."""
    raw_spec = _parse_v2(yaml_text)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    report = design_spec(raw_spec, resolve=True) if resolve else design_spec(raw_spec)
    findings = checks_from_report(spec, report)
    return {
        "id": spec.id,
        "name": spec.name,
        "findings": [f.to_dict() for f in findings],
    }


@mcp.tool(annotations=READ_ONLY)
def compare_design2(left_yaml: str, right_yaml: str) -> dict[str, Any]:
    """Compare two valid ADR 0018 (design2) YAML designs across statics, heat metrics, and
    Bill of Materials quantities."""
    left_spec = _parse_v2(left_yaml)
    right_spec = _parse_v2(right_yaml)
    left_report = design_spec(left_spec)
    right_report = design_spec(right_spec)
    left_bom = bom_from_spec(left_spec)
    right_bom = bom_from_spec(right_spec)

    l_statics = (
        None
        if left_report.statics is None
        else {
            "kind": left_report.statics.kind,
            "stands": dict(left_report.statics.stands),
            "all_stand": left_report.statics.all_stand,
        }
    )
    r_statics = (
        None
        if right_report.statics is None
        else {
            "kind": right_report.statics.kind,
            "stands": dict(right_report.statics.stands),
            "all_stand": right_report.statics.all_stand,
        }
    )
    l_stands = dict(left_report.statics.stands) if left_report.statics is not None else None
    r_stands = dict(right_report.statics.stands) if right_report.statics is not None else None

    l_heat = left_report.heat.numbers if left_report.heat is not None else {}
    r_heat = right_report.heat.numbers if right_report.heat is not None else {}
    l_units = left_report.heat.units if left_report.heat is not None else {}
    r_units = right_report.heat.units if right_report.heat is not None else {}
    heat_deltas = {
        key: {
            "left": l_heat.get(key),
            "right": r_heat.get(key),
            "delta": (r_heat[key] - l_heat[key] if (key in l_heat and key in r_heat) else None),
            "unit": r_units.get(key) or l_units.get(key, ""),
        }
        for key in sorted(set(l_heat) | set(r_heat))
    }

    bom_deltas = {
        "total_bricks": {
            "left": left_bom.total_bricks,
            "right": right_bom.total_bricks,
            "delta": right_bom.total_bricks - left_bom.total_bricks,
        },
        "total_bricks_with_waste": {
            "left": left_bom.total_bricks_with_waste,
            "right": right_bom.total_bricks_with_waste,
            "delta": right_bom.total_bricks_with_waste - left_bom.total_bricks_with_waste,
        },
        "total_mass_kg": {
            "left": left_bom.total_mass_kg,
            "right": right_bom.total_mass_kg,
            "delta": right_bom.total_mass_kg - left_bom.total_mass_kg,
        },
        "total_volume_m3": {
            "left": left_bom.total_volume_m3,
            "right": right_bom.total_volume_m3,
            "delta": right_bom.total_volume_m3 - left_bom.total_volume_m3,
        },
    }

    return {
        "left": {
            "id": left_spec.id,
            "name": left_spec.name,
            "mode": left_spec.mode,
            "report": left_report.to_dict(),
            "bom": left_bom.to_dict(),
        },
        "right": {
            "id": right_spec.id,
            "name": right_spec.name,
            "mode": right_spec.mode,
            "report": right_report.to_dict(),
            "bom": right_bom.to_dict(),
        },
        "statics": {
            "left": l_statics,
            "right": r_statics,
            "changed": l_stands != r_stands,
        },
        "heat_deltas": heat_deltas,
        "bom_deltas": bom_deltas,
    }


@mcp.tool(annotations=READ_ONLY)
def bricks_design2(source: str, resolve: bool = False) -> dict[str, Any]:
    """Compute HWI arch/ring brick taper schedules, wall course layouts, and BNZ refractory mortar
    estimates from a valid ADR 0018 (design2) YAML design."""
    raw_spec = _parse_v2(source)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    return bricks_from_spec(spec).to_dict()


def _parse_schedule_segments(segments: list[dict[str, Any]]) -> tuple[ScheduleSegment, ...]:
    if not segments:
        raise ToolError("segments must not be empty.")
    parsed: list[ScheduleSegment] = []
    for idx, raw in enumerate(segments):
        try:
            label = str(raw["label"])
            target_temp_c = float(raw["target_temp_c"])
            rate_raw = raw.get("rate_c_per_hr")
            dur_raw = raw.get("duration_hr")
            hold_raw = raw.get("hold_hr", 0.0)
            seg_type = raw.get("segment_type", "ramp")
            parsed.append(
                ScheduleSegment(
                    label=label,
                    target_temp_c=target_temp_c,
                    rate_c_per_hr=None if rate_raw is None else float(rate_raw),
                    duration_hr=None if dur_raw is None else float(dur_raw),
                    hold_hr=float(hold_raw),
                    segment_type=seg_type,
                )
            )
        except (KeyError, TypeError, ValueError) as e:
            raise ToolError(f"Invalid segment[{idx}]: {e}") from e
    return tuple(parsed)


@mcp.tool(annotations=READ_ONLY)
def schedule_design2(
    preset: str | None = None,
    segments: list[dict[str, Any]] | None = None,
    source: str | None = None,
    name: str | None = None,
    ambient_c: float = 20.0,
    resolve: bool = False,
) -> dict[str, Any]:
    """Evaluate a preset or custom firing schedule (Orton cone equivalence and Bartlett/Skutt
    controller program), optionally adding shelf/post furniture and thermal load sizing from an
    ADR 0018 (design2) YAML design."""
    if not math.isfinite(ambient_c):
        raise ToolError("ambient_c must be a finite number.")
    presets = preset_schedules()
    preset_key = preset or "glaze_cone_10_reduction"
    if segments is not None:
        segs = _parse_schedule_segments(segments)
        sched_name = name or "Custom Schedule"
    elif preset_key in presets:
        segs = presets[preset_key]
        sched_name = name or preset_key.replace("_", " ").title()
    else:
        available = ", ".join(sorted(presets))
        raise ToolError(f"Unknown firing schedule preset {preset_key!r}. Available: {available}.")

    try:
        sched = evaluate_schedule(segs, name=sched_name, ambient_c=ambient_c)
    except ValueError as e:
        raise ToolError(str(e)) from e

    furn = None
    if source is not None:
        raw_spec = _parse_v2(source)
        spec = resolve_spec(raw_spec).spec if resolve else raw_spec
        furn = furniture_from_spec(spec).to_dict()
    return {
        "schedule": sched.to_dict(),
        "furniture": furn,
    }


@mcp.tool(annotations=READ_ONLY)
def engineering_design2(
    source: str,
    moisture_pct: float = 3.0,
    handover_temp_c: float = 900.0,
    resolve: bool = False,
) -> dict[str, Any]:
    """Compute concrete foundation bearing/spalling analysis, BIA TN 31B door header lintel sizing,
    hybrid electric+combustion handover shares, and ADR 0013 evaluable check sheets for an
    ADR 0018 (design2) YAML design."""
    if not math.isfinite(moisture_pct) or not (0.0 <= moisture_pct <= 10.0):
        raise ToolError("moisture_pct must be a finite percentage between 0 and 10.")
    if not math.isfinite(handover_temp_c):
        raise ToolError("handover_temp_c must be a finite number.")

    raw_spec = _parse_v2(source)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    geom = envelope_from_spec(spec)
    rep = design_spec(raw_spec, resolve=True) if resolve else design_spec(raw_spec)
    found = foundation_from_spec(spec, preview=geom, report=rep, moisture_pct=moisture_pct)
    doors = door_headers_from_spec(spec, preview=geom)
    hyb = hybrid_from_spec(spec, handover_temp_c=handover_temp_c, report=rep)
    sheets = check_sheets_from_report(
        spec,
        rep,
        preview=geom,
        foundation=found,
        door_headers=doors,
        hybrid=hyb,
    )
    return {
        "id": spec.id,
        "name": spec.name,
        "foundation": found.to_dict(),
        "door_headers": doors.to_dict(),
        "hybrid": None if hyb is None else hyb.to_dict(),
        "check_sheets": sheets,
    }


@mcp.tool(annotations=READ_ONLY)
def synthesize_design2(
    ware_volume_l: float,
    target_cone: str = "10",
    fuel_kind: Literal[
        "electric", "propane", "natural_gas", "wood", "oil", "hybrid_electric_gas"
    ] = "propane",
    draft_kind: Literal["none", "updraft", "downdraft", "crossdraft", "catenary"] = "downdraft",
    atmosphere: Literal["oxidation", "reduction", "salt_soda"] = "reduction",
    roof_preference: Literal["auto", "vault", "catenary", "dome", "flat"] = "auto",
    max_outer_width_m: float | None = None,
    target_firing_hours: float | None = None,
    name: str = "Synthesized Kiln",
    run_firing: bool = True,
) -> dict[str, Any]:
    """Synthesize a buildable schema-2 kiln from an engineering brief and references."""
    if not math.isfinite(ware_volume_l) or ware_volume_l <= 0:
        raise ToolError("ware_volume_l must be positive and finite.")
    brief = KilnDesignBrief(
        ware_volume_l=ware_volume_l,
        target_cone=target_cone,
        fuel_kind=fuel_kind,
        draft_kind=draft_kind,
        atmosphere=atmosphere,
        roof_preference=roof_preference,
        max_outer_width_m=max_outer_width_m,
        target_firing_hours=target_firing_hours,
        name=name,
    )
    return synthesize_kiln(brief, run_firing=run_firing).to_dict()


@mcp.tool(annotations=READ_ONLY)
def list_resolved_kilns() -> dict[str, Any]:
    """List the ``schema: 3`` OpenCascade brick-by-brick CAD kilns."""
    return {"kilns": list_resolved_models()}


@mcp.tool(annotations=READ_ONLY)
def get_resolved_kiln(model_id: str) -> dict[str, Any]:
    """Return values ledger, solid part counts, and checks for a ``schema: 3`` CAD kiln."""
    try:
        return resolved_detail(model_id)
    except FileNotFoundError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(annotations=READ_ONLY)
def synthesize_resolved_kiln(
    ware_volume_l: float,
    target_cone: str = "10",
    fuel_kind: Literal[
        "electric", "propane", "natural_gas", "wood", "oil", "hybrid_electric_gas"
    ] = "propane",
    draft_kind: Literal["none", "updraft", "downdraft", "crossdraft", "catenary"] = "downdraft",
    atmosphere: Literal["oxidation", "reduction", "salt_soda"] = "reduction",
    roof_preference: Literal["auto", "vault", "catenary", "dome", "flat"] = "auto",
    max_outer_width_m: float | None = None,
    target_firing_hours: float | None = None,
    name: str = "Synthesized Resolved Kiln",
    tolerance_mm: float = 8.0,
) -> dict[str, Any]:
    """Synthesize a ``schema: 3`` brick-by-brick OpenCascade CAD kiln from a brief."""
    if not math.isfinite(ware_volume_l) or ware_volume_l <= 0:
        raise ToolError("ware_volume_l must be positive and finite.")
    try:
        brief = KilnDesignBrief(
            ware_volume_l=ware_volume_l,
            target_cone=target_cone,
            fuel_kind=fuel_kind,
            draft_kind=draft_kind,
            atmosphere=atmosphere,
            roof_preference=roof_preference,
            max_outer_width_m=max_outer_width_m,
            target_firing_hours=target_firing_hours,
            name=name,
        )
        res = synthesize_resolved(brief, tolerance_mm=tolerance_mm)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    return {
        "name": res.detail["name"],
        "kind": res.kind,
        "yaml_text": res.yaml_text,
        "part_count": res.detail["part_count"],
        "total_volume_m3": res.detail["total_volume_m3"],
        "counts_by_kind": res.detail["counts_by_kind"],
        "volumes_by_kind_m3": res.detail["volumes_by_kind_m3"],
        "values": res.detail["values"],
        "report": res.detail["report"],
        "report_markdown": res.detail["report_markdown"],
        "precedents": [p.to_dict() for p in res.precedents],
        "design_rationale": [dict(r) for r in res.design_rationale],
    }


@mcp.tool(annotations=READ_ONLY)
def verify_resolved_kiln(model_id_or_yaml: str, is_yaml: bool = False) -> dict[str, Any]:
    """Audit a ``schema: 3`` CAD kiln for overlaps, connectivity, doors, frame, plumbing, & BOM."""
    try:
        return verify_resolved_model(model_id_or_yaml, is_yaml=is_yaml)
    except (FileNotFoundError, ValueError, KeyError, yaml.YAMLError) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(annotations=READ_ONLY)
def get_resolved_kiln_bom(model_id: str) -> dict[str, Any]:
    """Return the exact OpenCascade solid BOM (masonry, steel, plumbing) for a schema: 3 kiln."""
    try:
        return resolved_bom(model_id)
    except FileNotFoundError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(annotations=READ_ONLY)
def export_resolved_kiln_dxf(
    model_id: str,
    units: Literal["imperial", "metric"] = "imperial",
) -> dict[str, Any]:
    """Export an AutoCAD R12 DXF sheet projected from a ``schema: 3`` OpenCascade B-Rep."""
    try:
        return {"id": model_id, "units": units, "dxf": resolved_dxf(model_id, units=units)}
    except FileNotFoundError as exc:
        raise ToolError(str(exc)) from exc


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


@mcp.tool(annotations=READ_ONLY)
def list_castable_library() -> dict[str, Any]:
    """List raw castable ingredients and cited studio/vernacular castable recipes with modeled
    density, porosity, max service temperature, and role mass shares."""
    ing_rows = [
        {
            "id": ing.id,
            "name": ing.name,
            "role": ing.role,
            "density": ing.density,
            "needs_density": ing.density is None,
            "max_service": ing.limit,
            "loi": ing.loi,
            "source": ing.source,
        }
        for ing in ingredients().values()
    ]
    recipe_rows: list[dict[str, Any]] = []
    for recipe in studio_recipes().values():
        modeled = model_castable_mix(recipe)
        recipe_rows.append(
            {
                "id": recipe.id,
                "name": recipe.name,
                "parts": [
                    {
                        "ingredient": p.ingredient,
                        "mass_kg": p.mass_kg,
                        "density_kg_m3": p.density_kg_m3,
                    }
                    for p in recipe.parts
                ],
                "water_kg": recipe.water_kg,
                "foam_pct": recipe.foam_pct,
                "source": recipe.source,
                "fired_density_kg_m3": round(modeled.fired_density_kg_m3, 1),
                "total_skeletal_porosity": round(modeled.total_skeletal_porosity, 3),
                "max_service_temperature_c": (
                    None
                    if modeled.max_service_temperature_k is None
                    else round(modeled.max_service_temperature_k - 273.15, 1)
                ),
                "material_kind": modeled.material_kind,
                "role_mass_shares": {k: round(v, 3) for k, v in modeled.role_mass_shares.items()},
            }
        )
    return {"ingredients": ing_rows, "studio_recipes": recipe_rows}


@mcp.resource(
    "kilndesigner://castables",
    title="Castable ingredients and studio recipes",
    description=(
        "Raw castable ingredients and cited studio/vernacular castable recipes with modeled "
        "properties and sources."
    ),
    mime_type="application/json",
)
def castables_resource() -> str:
    return json.dumps(list_castable_library(), indent=2)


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
