"""The ``kilndesigner`` command."""

from __future__ import annotations

import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Annotated, Any, Literal

import typer
import yaml
from pydantic import ValidationError

from kilndesigner.design2 import Design as Design2
from kilndesigner.design2.follows import link, merged
from kilndesigner.design2.loader import safe_sibling_yaml
from kilndesigner.resolved.build import build_kiln
from kilndesigner.resolved.surface import resolved_bom, resolved_dxf, verify_resolved_model
from kilndesigner.resolved.synthesize import synthesize_resolved
from kilndesigner.results import write_v2_firing
from kilndesigner.units import UnitError, parse_quantity, si
from kilndesigner.v2 import (
    DoorHeaderAnalysis,
    FiringSchedule,
    FoundationAnalysis,
    FurnitureLayout,
    HybridFiringAnalysis,
    KilnSpec,
    V2Bom,
    V2BrickSchedule,
    V2CheckFinding,
    V2HardwareSizing,
    V2Report,
    bom_from_spec,
    bricks_from_spec,
    build_plan_dxf,
    build_plan_html,
    build_plan_svg,
    check_sheets_from_report,
    checks_from_report,
    design_spec,
    design_spec_with_firing,
    door_headers_from_spec,
    envelope_from_spec,
    evaluate_schedule,
    foundation_from_spec,
    furniture_from_spec,
    hardware_from_spec,
    hybrid_from_spec,
    load_spec,
    preset_schedules,
)
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR
from kilndesigner.v2.synthesize import KilnDesignBrief, synthesize_kiln

app = typer.Typer(no_args_is_help=True, help="Design kilns from YAML design files.")

DesignPath = Annotated[
    Path, typer.Argument(exists=True, dir_okay=False, readable=True, help="A design file (YAML)")
]

# Kiln reports use °, Ω and ² everywhere; make sure the console can print them.
for stream in (sys.stdout, sys.stderr):
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


@app.command()
def check(design: DesignPath) -> None:
    """Check that an ADR 0018 (design2) design file is valid."""
    v2_check(design)


@app.command()
def kiln(
    design: DesignPath,
    out: Annotated[Path, typer.Option(help="Folder for the drawings, model and report")] = Path(
        "out"
    ),
) -> None:
    """Build a resolved kiln: its solid, its drawings and its checks against the maker's figures."""
    result, written = build_kiln(design, out)
    typer.echo(result.markdown())
    typer.echo("Wrote " + ", ".join(str(p) for p in written))


@app.command()
def schema() -> None:
    """Print the design file's JSON Schema, for editors and validators."""
    typer.echo(json.dumps(Design2.model_json_schema(by_alias=True), indent=2))


def _seconds(text: str) -> float:
    """'4h', '30 min' or '120 s' as positive finite seconds."""
    short = re.fullmatch(r"\s*([-+]?\d+(?:\.\d+)?)\s*h\s*", text)
    qty = parse_quantity(f"{short.group(1)} hour" if short else text, "[time]")
    seconds = si(qty, "second")
    if not math.isfinite(seconds) or seconds <= 0.0:
        raise UnitError(f"{text!r} must be a positive duration")
    return seconds


def _firing_limit_seconds(design: Path, firing_limit: str | None) -> float | None:
    if firing_limit is None:
        return None
    try:
        return _seconds(firing_limit)
    except UnitError as e:
        typer.echo(f"{design}: {e}", err=True)
        raise typer.Exit(code=2) from e


def _load_v2(path: Path) -> KilnSpec:
    try:
        raw_text = path.read_text(encoding="utf-8")
        parsed_yaml = yaml.safe_load(raw_text)
        if isinstance(parsed_yaml, dict) and parsed_yaml.get("schema") == 3:
            from kilndesigner.resolved.to_spec import spec_from_resolved

            return spec_from_resolved(raw_text, is_yaml=True)
        return load_spec(path)
    except (yaml.YAMLError, ValidationError, ValueError, KeyError, TypeError) as e:
        typer.echo(f"{path}: the design is not valid\n{e}", err=True)
        raise typer.Exit(code=2) from e


def _stand_label(value: bool | None) -> str:
    if value is None:
        return "not modelled"
    return "stands" if value else "fails"


def _format_metrics(numbers: dict[str, float], units: dict[str, str]) -> list[str]:
    lines: list[str] = []
    for key, value in numbers.items():
        unit = units.get(key, "")
        suffix = f" {unit}" if unit else ""
        lines.append(f"    {key}: {value:.4g}{suffix}")
    return lines


def v2_summary(report: V2Report) -> str:
    """Format a human-readable summary of a ``V2Report`` (ADR 0009 / ADR 0018)."""
    lines = [f"{report.name} ({report.id}, mode={report.mode})"]
    if report.statics is None:
        lines.append("  Statics:  not modelled")
    else:
        stands = (
            ", ".join(
                f"{state}: {_stand_label(val)}" for state, val in report.statics.stands.items()
            )
            or "none"
        )
        lines.append(f"  Statics ({report.statics.kind}): {stands}")
        lines.extend(_format_metrics(report.statics.numbers, report.statics.units))
    if report.heat is None:
        lines.append("  Heat:     not modelled")
    else:
        lines.append(f"  Heat ({report.heat.kind}): {report.heat.message}")
        lines.extend(_format_metrics(report.heat.numbers, report.heat.units))
    if report.resolved:
        lines.append(f"  Resolved choices: {len(report.choices)}")
    if report.benchmarks:
        matched = sum(
            1 for b in report.benchmarks if b.get("status") in ("match", "lower_bound_ok")
        )
        lines.append(f"  Benchmarks: {matched}/{len(report.benchmarks)} match printed facts")
    if report.spatial_cones is not None:
        sc = report.spatial_cones
        lines.append(
            f"  Spatial cones (2.5D): ΔCone={sc.get('delta_cone')} "
            f"({sc.get('min_cone')}–{sc.get('max_cone')})"
        )
    lines.append(f"  Steps (provenance): {len(report.steps)}")
    if report.missing:
        lines.append(f"  Missing ({len(report.missing)}):")
        lines.extend(f"    {item.path}: {item.reason}" for item in report.missing)
    else:
        lines.append("  Missing:  none")
    return "\n".join(lines)


@app.command("v2-check")
def v2_check(design: DesignPath) -> None:
    """Check an ADR 0018 (design2) YAML file and report its resolved KilnSpec."""
    spec = _load_v2(design)
    chambers = ", ".join(c.name for c in spec.chambers) or "none"
    roofs = ", ".join(r.name for r in spec.roofs) or "none"
    fuels = ", ".join(f.name for f in spec.fuels) or "none"
    typer.echo(f"{design}: {spec.name} ({spec.id}) is valid")
    typer.echo(f"  Chambers: {chambers}")
    typer.echo(f"  Roofs:    {roofs}")
    typer.echo(f"  Fuels:    {fuels}")
    if spec.missing:
        typer.echo(f"  Missing ({len(spec.missing)}):")
        for item in spec.missing:
            typer.echo(f"    {item.path}: {item.reason}")
    else:
        typer.echo("  Missing:  none")


def _v2_firing_missing_reason(report: V2Report) -> str:
    for target in ("heat.firing", "heat"):
        for item in report.missing:
            if item.path == target:
                return item.reason
    return "transient firing is not modelled for this design"


def _format_checks(findings: tuple[V2CheckFinding, ...]) -> str:
    if not findings:
        return "  Engineering checks (0): none"
    lines = [f"  Engineering checks ({len(findings)}):"]
    for item in findings:
        metric = f" [{item.metric}]" if item.metric else ""
        lines.append(
            f"    [{item.severity.upper()}] {item.code}: {item.title}{metric} — {item.detail}"
        )
    return "\n".join(lines)


@app.command("v2-design")
def v2_design(
    design: DesignPath,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the full V2Report as JSON")
    ] = False,
    out: Annotated[
        Path | None, typer.Option(help="Folder in which to write v2-report.json")
    ] = None,
    run_firing: Annotated[
        bool,
        typer.Option(
            "--run-firing",
            help="Run transient v2 DAE firing and feed hot profiles into statics",
        ),
    ] = False,
    firing_limit: Annotated[
        str | None,
        typer.Option(
            "--firing-limit",
            help="Firing duration cap when running transient firing, e.g. '4h' or '30 min'",
        ),
    ] = None,
    checks: Annotated[
        bool,
        typer.Option(
            "--checks/--no-checks",
            help="Include principled engineering checks from the V2Report",
        ),
    ] = False,
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Run engine v2 statics and heat on an ADR 0018 (design2) YAML file."""
    spec = _load_v2(design)
    limit_s = _firing_limit_seconds(design, firing_limit)
    if resolve:
        report = design_spec(spec, run_firing=run_firing, firing_limit_s=limit_s, resolve=True)
    else:
        report = design_spec(spec, run_firing=run_firing, firing_limit_s=limit_s)
    findings = checks_from_report(spec, report) if checks else ()
    report_dict = report.to_dict()
    if checks:
        report_dict["checks"] = [f.to_dict() for f in findings]
    payload = json.dumps(report_dict, indent=2)
    written_path: Path | None = None
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        written_path = out / "v2-report.json"
        written_path.write_text(payload, encoding="utf-8")
    if as_json:
        typer.echo(payload)
        return
    typer.echo(v2_summary(report))
    if checks:
        typer.echo(_format_checks(findings))
    if written_path is not None:
        typer.echo(f"Wrote {written_path}")


@app.command("v2-simulate")
def v2_simulate(
    design: DesignPath,
    out: Annotated[Path, typer.Option(help="Folder for the v2 firing and Parquet results")] = Path(
        "out/firing"
    ),
    firing_limit: Annotated[
        str | None,
        typer.Option("--firing-limit", help="Firing duration cap, e.g. '4h' or '30 min'"),
    ] = None,
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Run transient v2 DAE firing on an ADR 0018 (design2) YAML file and write Parquet results."""
    spec = _load_v2(design)
    limit_s = _firing_limit_seconds(design, firing_limit)
    if resolve:
        report, firing = design_spec_with_firing(
            spec, run_firing=True, firing_limit_s=limit_s, resolve=True
        )
    else:
        report, firing = design_spec_with_firing(spec, run_firing=True, firing_limit_s=limit_s)
    out.mkdir(parents=True, exist_ok=True)
    report_path = out / "v2-report.json"
    report_path.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    if firing is None:
        typer.echo(f"{design}: {_v2_firing_missing_reason(report)}", err=True)
        raise typer.Exit(code=2)
    written = write_v2_firing(firing, out, run_id=design.stem)
    typer.echo(v2_summary(report))
    typer.echo("Wrote " + ", ".join(str(p) for p in [report_path, *written]))


def _resolve_design2_dir(examples_dir: Path | None) -> Path:
    if examples_dir is not None:
        nested = examples_dir / "archive" / "design2"
        if not nested.is_dir():
            nested = examples_dir / "design2"
        if nested.is_dir() and not any(examples_dir.glob("*.yaml")):
            return nested
        return examples_dir
    configured = os.environ.get("KILNDESIGNER_EXAMPLES")
    if not configured:
        return DEFAULT_DESIGN2_DIR
    base = Path(configured)
    archived = base / "archive" / "design2"
    return archived if archived.is_dir() else base / "design2"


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
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        raw_cache[path] = yaml.load(path.read_text(encoding="utf-8"), Loader=loader)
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


def _filter_catalog(
    entries: list[dict[str, Any]],
    *,
    category: str | None,
    fuel: str | None,
    search: str | None,
) -> list[dict[str, Any]]:
    out = entries
    if category is not None:
        cat_q = category.strip().lower()
        out = [e for e in out if str(e["category"]).lower() == cat_q]
    if fuel is not None:
        fuel_q = fuel.strip().lower()
        out = [e for e in out if any(fuel_q in f.lower() for f in e["fuels"])]
    if search is not None:
        q = search.strip().lower()
        out = [
            e
            for e in out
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
    return out


@app.command("v2-catalog")
def v2_catalog(
    category: Annotated[
        str | None,
        typer.Option("--category", help="Filter by category: reference, template, or user"),
    ] = None,
    fuel: Annotated[
        str | None,
        typer.Option("--fuel", help="Filter by fuel name (e.g. wood, propane, electric)"),
    ] = None,
    search: Annotated[
        str | None, typer.Option("--search", help="Case-insensitive substring search")
    ] = None,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the catalog entries as JSON")
    ] = False,
    examples_dir: Annotated[
        Path | None,
        typer.Option("--examples-dir", help="Path to examples/design2 (or examples/)"),
    ] = None,
) -> None:
    """List ADR 0018 (design2) catalog entries from examples/design2/."""
    folder = _resolve_design2_dir(examples_dir)
    if not folder.is_dir():
        msg = f"No design2 catalog found at {folder} (set KILNDESIGNER_EXAMPLES or --examples-dir)."
        if as_json:
            typer.echo(json.dumps({"entries": [], "count": 0, "note": msg}, indent=2))
        else:
            typer.echo(msg)
        return

    raw_cache: dict[Path, Any] = {}
    entries = [
        entry
        for path in sorted(folder.glob("*.yaml"))
        if (entry := _catalog_entry(path, folder, raw_cache)) is not None
    ]
    filtered = _filter_catalog(entries, category=category, fuel=fuel, search=search)
    if as_json:
        typer.echo(json.dumps({"entries": filtered, "count": len(filtered)}, indent=2))
        return
    if not filtered:
        typer.echo("No design2 catalog entries found.")
        return
    typer.echo(f"Design2 catalog ({len(filtered)}):")
    for entry in filtered:
        fuels_txt = ", ".join(entry["fuels"]) or "none"
        cone_txt = f", cone {entry['target_cone']}" if entry["target_cone"] else ""
        typer.echo(
            f"  [{entry['category']}] {entry['id']} — {entry['name']} "
            f"(fuels: {fuels_txt}{cone_txt})"
        )


@app.command("v2-geometry")
def v2_geometry(
    design: DesignPath,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the full EnvelopePreview as JSON")
    ] = False,
    svg: Annotated[
        Path | None, typer.Option("--svg", help="Write the dimensioned 2D blueprint SVG to PATH")
    ] = None,
    dxf: Annotated[
        Path | None, typer.Option("--dxf", help="Write the AutoCAD R12 DXF blueprint to PATH")
    ] = None,
    units: Annotated[
        Literal["metric", "imperial"],
        typer.Option("--units", help="Units for DXF output (metric or imperial)"),
    ] = "metric",
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Extract 2D plan and cross-section geometry preview from an ADR 0018 design."""
    raw_spec = _load_v2(design)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    preview = envelope_from_spec(spec)
    if svg is not None:
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(build_plan_svg(spec, preview=preview, units=units), encoding="utf-8")
    if dxf is not None:
        dxf.parent.mkdir(parents=True, exist_ok=True)
        dxf.write_text(build_plan_dxf(spec, units=units, preview=preview), encoding="utf-8")
    if as_json:
        typer.echo(json.dumps(preview.to_dict(), indent=2))
        return
    lines = [
        f"{preview.name} ({preview.id}, units={preview.units})",
        f"  Chambers:  {len(preview.chambers)}",
        f"  Roofs:     {len(preview.roofs)}",
        f"  Fireboxes: {len(preview.fireboxes)}",
        f"  Bag walls: {len(preview.bag_walls)}",
        f"  Chimneys:  {len(preview.chimneys)}",
    ]
    if preview.plan_bounds is not None:
        b = preview.plan_bounds
        lines.append(
            f"  Plan bounds (m):    x=[{b['min_x']:.3f}, {b['max_x']:.3f}], "
            f"y=[{b['min_y']:.3f}, {b['max_y']:.3f}]"
        )
    if preview.section_bounds is not None:
        b = preview.section_bounds
        lines.append(
            f"  Section bounds (m): x=[{b['min_x']:.3f}, {b['max_x']:.3f}], "
            f"z=[{b['min_z']:.3f}, {b['max_z']:.3f}]"
        )
    if preview.dimensions:
        lines.append(f"  Dimensions ({len(preview.dimensions)}):")
        for dim in preview.dimensions:
            lines.append(
                f"    {dim.label} ({dim.view}): {dim.value_m:.3f} m ({dim.value_m * 1000.0:.0f} mm)"
            )
    else:
        lines.append("  Dimensions: none")
    if preview.missing:
        lines.append(f"  Missing ({len(preview.missing)}):")
        lines.extend(f"    {m['path']}: {m['reason']}" for m in preview.missing)
    typer.echo("\n".join(lines))
    if svg is not None:
        typer.echo(f"Wrote {svg}")
    if dxf is not None:
        typer.echo(f"Wrote {dxf}")


def _format_bom_summary(bom: V2Bom) -> str:
    lines = [
        f"{bom.name} ({bom.id}) — Bill of Materials",
        f"  Total bricks: {bom.total_bricks} net / {bom.total_bricks_with_waste} (+10% waste)",
        f"  Total mass:   {bom.total_mass_kg:.1f} kg",
        f"  Total volume: {bom.total_volume_m3:.4f} m³",
    ]
    if bom.totals_by_material:
        lines.append("  Material totals:")
        for tot in bom.totals_by_material:
            mass_txt = f"{tot.mass_kg:.1f} kg" if tot.mass_kg is not None else "n/a"
            brick_txt = (
                f", {tot.net_bricks} net / {tot.bricks_with_waste} (+10%) bricks"
                if tot.net_bricks
                else ""
            )
            lines.append(
                f"    {tot.material}: {tot.volume_m3:.4f} m³, "
                f"{tot.area_m2:.2f} m², {mass_txt}{brick_txt}"
            )
    if bom.castables:
        lines.append("  Castable batches:")
        for item in bom.castables:
            mix_txt = f" ({item.mix_name})" if item.mix_name else ""
            ing_txt = f" [{', '.join(item.ingredients)}]" if item.ingredients else ""
            lines.append(
                f"    {item.part}: {item.material}{mix_txt}, {item.dry_mass_kg:.1f} kg "
                f"({item.bags_25kg} x 25 kg bags), "
                f"water {item.water_liters_lo:.1f}-{item.water_liters_hi:.1f} L{ing_txt}"
            )
    if bom.missing:
        lines.append(f"  Missing ({len(bom.missing)}):")
        lines.extend(f"    {m.path}: {m.reason}" for m in bom.missing)
    return "\n".join(lines)


@app.command("v2-bom")
def v2_bom(
    design: DesignPath,
    as_json: Annotated[bool, typer.Option("--json", help="Print the full V2Bom as JSON")] = False,
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Compute the Bill of Materials and castable batch sheet for an ADR 0018 design."""
    raw_spec = _load_v2(design)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    bom = bom_from_spec(spec)
    if as_json:
        typer.echo(json.dumps(bom.to_dict(), indent=2))
        return
    typer.echo(_format_bom_summary(bom))


@app.command("v2-plan")
def v2_plan(
    design: DesignPath,
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Write printable HTML build sheet (or SVG if .svg) to PATH"),
    ] = None,
    svg: Annotated[
        Path | None, typer.Option("--svg", help="Write dimensioned SVG blueprint to PATH")
    ] = None,
    dxf: Annotated[
        Path | None, typer.Option("--dxf", help="Write AutoCAD R12 DXF blueprint to PATH")
    ] = None,
    units: Annotated[
        Literal["metric", "imperial"],
        typer.Option("--units", help="Units for DXF output (metric or imperial)"),
    ] = "metric",
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Generate printable HTML build sheets, SVG blueprints, and/or DXF drawings."""
    raw_spec = _load_v2(design)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    preview = envelope_from_spec(spec)
    bom = bom_from_spec(spec, preview=preview)
    if svg is not None:
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(
            build_plan_svg(spec, preview=preview, bom=bom, units=units), encoding="utf-8"
        )
        typer.echo(f"Wrote {svg}")
    if dxf is not None:
        dxf.parent.mkdir(parents=True, exist_ok=True)
        dxf.write_text(build_plan_dxf(spec, units=units, preview=preview), encoding="utf-8")
        typer.echo(f"Wrote {dxf}")
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.suffix.lower() == ".svg":
            out.write_text(
                build_plan_svg(spec, preview=preview, bom=bom, units=units), encoding="utf-8"
            )
        else:
            report = design_spec(raw_spec, resolve=True) if resolve else design_spec(raw_spec)
            hardware = hardware_from_spec(spec, report=report, preview=preview)
            bricks = bricks_from_spec(spec, preview=preview, bom=bom)
            foundation = foundation_from_spec(spec, preview=preview, bom=bom, report=report)
            out.write_text(
                build_plan_html(
                    spec,
                    report=report,
                    preview=preview,
                    bom=bom,
                    hardware=hardware,
                    bricks=bricks,
                    foundation=foundation,
                    units=units,
                ),
                encoding="utf-8",
            )
        typer.echo(f"Wrote {out}")
    if out is None and svg is None and dxf is None:
        report = design_spec(raw_spec, resolve=True) if resolve else design_spec(raw_spec)
        findings = checks_from_report(spec, report, preview=preview)
        typer.echo(
            f"{spec.name} ({spec.id}) — build plan summary: "
            f"{bom.total_bricks_with_waste} bricks (+10%), "
            f"{bom.total_mass_kg:.1f} kg, {bom.total_volume_m3:.4f} m³, "
            f"{len(findings)} engineering check(s). "
            "Pass --out <file.html>, --svg <file.svg>, or --dxf <file.dxf>."
        )


def _format_hardware_summary(hw: V2HardwareSizing) -> str:
    lines = [f"{hw.name} ({hw.id}, firing_kind={hw.firing_kind}) — Hardware & Supply Sizing"]
    if hw.steel is None:
        lines.append("  Steel Restraint: none required")
    else:
        st = hw.steel
        lines.append(
            f"  Steel Restraint ({st.restraint_kind}, allowable {st.allowable_stress_mpa:.1f} MPa):"
        )
        lines.append(f"    Design thrust: {st.thrust_n_per_m:.1f} N/m")
        if st.buckstay_section is not None:
            spacing_txt = (
                f" @ {st.buckstay_spacing_m:.2f} m spacing" if st.buckstay_spacing_m else ""
            )
            lines.append(
                f"    Buckstays:     {st.buckstay_count} × {st.buckstay_section}{spacing_txt}"
            )
        if st.tie_rod_nominal is not None and st.tie_rod_diameter_mm is not None:
            lines.append(
                f"    Tie rods:      {st.tie_rod_count} × {st.tie_rod_nominal} "
                f"({st.tie_rod_diameter_mm:.1f} mm), {st.tie_rod_tension_n:.0f} N tension"
            )
        if st.bands is not None:
            bd = st.bands
            lines.append(
                f"    Bands:         {bd.count} × {bd.section} "
                f"({bd.width_mm:.1f} × {bd.thickness_mm:.2f} mm), {bd.tension_n:.0f} N hoop"
            )
        lines.extend(f"    Note: {note}" for note in st.notes)

    if hw.electric is None:
        lines.append("  Electric Element / NEC Supply: none")
    else:
        el = hw.electric
        lines.extend(
            [
                f"  Electric Element / NEC Supply ({el.power_w:.0f} W @ "
                f"{el.voltage_v:.0f} V, {el.phases}-phase):",
                f"    Alloy & wire:  {el.alloy_id}, {el.awg} AWG "
                f"({el.wire_diameter_mm:.2f} mm), {el.wire_length_m:.1f} m/element",
                f"    Elements:      {el.element_count} × {el.element_resistance_ohm:.2f} Ω cold "
                f"({el.surface_load_w_cm2:.2f} W/cm²)",
                f"    NEC supply:    {el.line_current_a:.1f} A line, "
                f"{el.required_ampacity_a:.1f} A (125%), {el.breaker_amps} A breaker, "
                f"{el.supply_awg} Cu",
            ]
        )
        lines.extend(f"    Note: {note}" for note in el.notes)

    if hw.gas is None:
        lines.append("  Gas Burner / Propane Tank Supply: none")
    else:
        gs = hw.gas
        burner_label = gs.burner_model or gs.burner_type
        p_txt = (
            f"{gs.manifold_pressure_psi:.2f} psi ({gs.manifold_pressure_in_wc:.1f} in. w.c.)"
            if gs.manifold_pressure_psi is not None and gs.manifold_pressure_in_wc is not None
            else "n/a"
        )
        lines.extend(
            [
                f"  Gas Burner / Propane Tank Supply ({gs.fuel_kind}):",
                f"    Burners:       {gs.burner_count} × {burner_label} "
                f"({gs.rated_btu_hr_each:,.0f} BTU/hr each)",
                f"    Total input:   {gs.total_btu_hr:,.0f} BTU/hr @ {p_txt}",
            ]
        )
        if gs.cylinders_100lb is not None and gs.cylinder_capacity_btu_hr is not None:
            lines.append(
                f"    100 lb cyls:   {gs.cylinders_100lb} cylinder(s) "
                f"({gs.cylinder_capacity_btu_hr:,.0f} BTU/hr each @ {gs.ambient_temp_f:g} °F)"
            )
        if gs.recommended_tank_gallons is not None and gs.tank_capacity_btu_hr is not None:
            lines.append(
                f"    ASME tank:     {gs.recommended_tank_gallons} gal (1/3 full: "
                f"{gs.tank_capacity_btu_hr:,.0f} BTU/hr @ {gs.ambient_temp_f:g} °F)"
            )
        lines.extend(f"    Note: {note}" for note in gs.notes)

    if hw.notes:
        lines.append("  Notes:")
        lines.extend(f"    {note}" for note in hw.notes)
    return "\n".join(lines)


@app.command("v2-hardware")
def v2_hardware(
    design: DesignPath,
    ambient_temp_f: Annotated[
        float,
        typer.Option("--ambient-temp-f", help="Ambient propane supply temperature (°F)"),
    ] = 40.0,
    voltage: Annotated[
        float,
        typer.Option("--voltage", help="Supply line voltage (V)"),
    ] = 240.0,
    phases: Annotated[
        Literal["1", "3"],
        typer.Option("--phases", help="Electrical supply phases (1 or 3)"),
    ] = "1",
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the full V2HardwareSizing as JSON")
    ] = False,
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Size structural steel restraints, electric elements/NEC supply, and gas tanks."""
    if not math.isfinite(ambient_temp_f):
        typer.echo(f"{design}: --ambient-temp-f must be a finite number", err=True)
        raise typer.Exit(code=2)
    if not math.isfinite(voltage) or voltage <= 0.0:
        typer.echo(f"{design}: --voltage must be a positive finite number", err=True)
        raise typer.Exit(code=2)
    raw_spec = _load_v2(design)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    hw = hardware_from_spec(
        spec,
        ambient_temp_f=ambient_temp_f,
        voltage_v=voltage,
        phases=int(phases),
    )
    if as_json:
        typer.echo(json.dumps(hw.to_dict(), indent=2))
        return
    typer.echo(_format_hardware_summary(hw))


def _compare_reports(
    left_spec: KilnSpec,
    left_report: V2Report,
    left_bom: V2Bom,
    right_spec: KilnSpec,
    right_report: V2Report,
    right_bom: V2Bom,
) -> dict[str, Any]:
    l_stands = dict(left_report.statics.stands) if left_report.statics is not None else None
    r_stands = dict(right_report.statics.stands) if right_report.statics is not None else None
    l_heat = left_report.heat.numbers if left_report.heat is not None else {}
    r_heat = right_report.heat.numbers if right_report.heat is not None else {}
    l_units = left_report.heat.units if left_report.heat is not None else {}
    r_units = right_report.heat.units if right_report.heat is not None else {}

    heat_deltas: dict[str, dict[str, Any]] = {}
    for key in sorted(set(l_heat) | set(r_heat)):
        lv = l_heat.get(key)
        rv = r_heat.get(key)
        heat_deltas[key] = {
            "left": lv,
            "right": rv,
            "delta": (rv - lv) if (lv is not None and rv is not None) else None,
            "unit": r_units.get(key) or l_units.get(key, ""),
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
        "delta": {
            "statics": {"left": l_stands, "right": r_stands, "changed": l_stands != r_stands},
            "heat": heat_deltas,
            "bom": bom_deltas,
        },
    }


@app.command("v2-compare")
def v2_compare(
    left: DesignPath,
    right: DesignPath,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the comparison payload as JSON")
    ] = False,
) -> None:
    """Compare two ADR 0018 (design2) YAML designs across statics, heat, and BOM."""
    left_spec = _load_v2(left)
    right_spec = _load_v2(right)
    left_report = design_spec(left_spec)
    right_report = design_spec(right_spec)
    left_bom = bom_from_spec(left_spec)
    right_bom = bom_from_spec(right_spec)
    comparison = _compare_reports(
        left_spec, left_report, left_bom, right_spec, right_report, right_bom
    )
    if as_json:
        typer.echo(json.dumps(comparison, indent=2))
        return

    lines = [
        f"Compare: {left_spec.name} ({left_spec.id}) vs {right_spec.name} ({right_spec.id})",
        "  Statics (Left | Right):",
    ]
    l_stands = comparison["delta"]["statics"]["left"] or {}
    r_stands = comparison["delta"]["statics"]["right"] or {}
    states = list(dict.fromkeys(["cold", "hot", *l_stands.keys(), *r_stands.keys()]))
    for state in states:
        lines.append(
            f"    {state}: {_stand_label(l_stands.get(state))} | "
            f"{_stand_label(r_stands.get(state))}"
        )

    heat_deltas: dict[str, dict[str, Any]] = comparison["delta"]["heat"]
    if heat_deltas:
        lines.append("  Heat metrics:")
        for key, item in heat_deltas.items():
            unit = f" {item['unit']}" if item["unit"] else ""
            l_txt = f"{item['left']:.4g}" if item["left"] is not None else "n/a"
            r_txt = f"{item['right']:.4g}" if item["right"] is not None else "n/a"
            d_txt = f" (delta {item['delta']:+.4g}{unit})" if item["delta"] is not None else ""
            lines.append(f"    {key}: {l_txt}{unit} -> {r_txt}{unit}{d_txt}")
    else:
        lines.append("  Heat metrics: none")

    bd = comparison["delta"]["bom"]
    lines.extend(
        [
            "  BOM:",
            f"    total_bricks (net):  {bd['total_bricks']['left']} -> "
            f"{bd['total_bricks']['right']} ({bd['total_bricks']['delta']:+d})",
            f"    total_bricks (+10%): {bd['total_bricks_with_waste']['left']} -> "
            f"{bd['total_bricks_with_waste']['right']} "
            f"({bd['total_bricks_with_waste']['delta']:+d})",
            f"    total_mass_kg:       {bd['total_mass_kg']['left']:.1f} kg -> "
            f"{bd['total_mass_kg']['right']:.1f} kg ({bd['total_mass_kg']['delta']:+.1f} kg)",
            f"    total_volume_m3:     {bd['total_volume_m3']['left']:.4f} m³ -> "
            f"{bd['total_volume_m3']['right']:.4f} m³ ({bd['total_volume_m3']['delta']:+.4f} m³)",
        ]
    )
    typer.echo("\n".join(lines))


def _format_bricks_summary(sched: V2BrickSchedule) -> str:
    lines = [f"{sched.name} ({sched.id}) — Brick & Mortar Schedule"]
    if sched.arches:
        lines.append(f"  Arch Taper Schedule ({len(sched.arches)}):")
        for arch in sched.arches:
            prof = f" [{arch.profile}]" if arch.profile else ""
            mix = ", ".join(f"{k}: {v}" for k, v in arch.bricks_per_ring.items()) or "none"
            lines.extend(
                [
                    f"    {arch.name}{prof}: span {arch.span_m:.3f} m, rise {arch.rise_m:.3f} m, "
                    f"thickness {arch.thickness_m * 1000.0:.0f} mm",
                    f"      Geometry: inside R={arch.inside_radius_m:.3f} m, "
                    f"central {arch.central_angle_deg:.1f}°, "
                    f"skewback {arch.skewback_angle_deg:.1f}°, arc {arch.arch_length_m:.3f} m",
                    f"      Rings:    {arch.ring_count} × {arch.total_per_ring}/ring = "
                    f"{arch.total_bricks} bricks ({mix})",
                    f"      Table:    {arch.source_table}",
                ]
            )
    else:
        lines.append("  Arch Taper Schedule: none")

    if sched.rings:
        lines.append(f"  Ring Brick Schedule ({len(sched.rings)}):")
        for ring in sched.rings:
            mix = ", ".join(f"{k}: {v}" for k, v in ring.counts_per_course.items()) or "none"
            lines.extend(
                [
                    f"    {ring.name}: ID {ring.inside_diameter_m:.3f} m, "
                    f"thickness {ring.thickness_m * 1000.0:.0f} mm",
                    f"      Courses:  {ring.courses} × {ring.total_per_course}/course = "
                    f"{ring.total_bricks} bricks ({mix})",
                    f"      Table:    {ring.source_table}",
                ]
            )
    else:
        lines.append("  Ring Brick Schedule: none")

    if sched.courses:
        lines.append(f"  Course Layouts ({len(sched.courses)}):")
        for course in sched.courses:
            lines.append(
                f"    {course.part}: {course.width_or_circumference_m:.3f} × "
                f"{course.height_m:.3f} m, {course.courses} courses × "
                f"{course.bricks_per_course}/course = {course.total_bricks} bricks ({course.bond})"
            )
    else:
        lines.append("  Course Layouts: none")

    m = sched.mortar
    lines.extend(
        [
            f"  BNZ Mortar Estimate ({m.brick_count} bricks):",
            f"    Mass: {m.mortar_kg_lo:.1f}–{m.mortar_kg_hi:.1f} kg "
            f"({m.bags_25kg_lo}–{m.bags_25kg_hi} × 25 kg bags)",
            f"    Ref:  {m.reference}",
        ]
    )
    if sched.notes:
        lines.append("  Notes:")
        lines.extend(f"    {note}" for note in sched.notes)
    return "\n".join(lines)


@app.command("v2-bricks")
def v2_bricks(
    design: DesignPath,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the full V2BrickSchedule as JSON")
    ] = False,
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Compute arch/ring brick taper schedules, course layouts, and BNZ mortar estimates."""
    raw_spec = _load_v2(design)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    sched = bricks_from_spec(spec)
    if as_json:
        typer.echo(json.dumps(sched.to_dict(), indent=2))
        return
    typer.echo(_format_bricks_summary(sched))


def _format_schedule_summary(
    sched: FiringSchedule,
    furn: FurnitureLayout | None,
    *,
    show_controller: bool,
) -> str:
    cone_txt = f"Orton Cone {sched.estimated_cone}" if sched.estimated_cone else "none"
    lines = [
        f"{sched.name} — Firing Schedule",
        f"  Peak temp:  {sched.peak_temp_c:.0f} °C ({cone_txt})",
        f"  Duration:   {sched.total_duration_hr:.2f} hr ({len(sched.points)} points)",
    ]
    if sched.notes:
        lines.append("  Notes:")
        lines.extend(f"    {note}" for note in sched.notes)
    if show_controller:
        lines.append("  Bartlett/Skutt Controller Program:")
        lines.extend(f"    {line}" for line in sched.controller_program.splitlines())
    if furn is not None:
        lines.extend(
            [
                "  Kiln Furniture Layout:",
                f"    Shelves:       {furn.shelves_per_layer}/layer × {furn.shelf_layers} layers = "
                f"{furn.total_shelves} ({furn.shelf_width_m * 1000.0:.0f} × "
                f"{furn.shelf_depth_m * 1000.0:.0f} mm)",
                f"    Posts:         {furn.post_count}",
                f"    Stacking vol:  {furn.stacking_volume_m3:.3f} m³",
                f"    Thermal load:  {furn.total_thermal_load_kg:.1f} kg "
                f"(furniture {furn.furniture_mass_kg:.1f} kg + ware {furn.ware_mass_kg:.1f} kg)",
            ]
        )
        lines.extend(f"    Note: {note}" for note in furn.notes)
    return "\n".join(lines)


@app.command("v2-schedule")
def v2_schedule(
    design: Annotated[
        Path | None,
        typer.Argument(help="Optional design YAML file for kiln furniture & load sizing"),
    ] = None,
    preset: Annotated[
        str,
        typer.Option("--preset", help="Preset firing schedule name"),
    ] = "glaze_cone_10_reduction",
    ambient_c: Annotated[
        float,
        typer.Option("--ambient-c", help="Starting ambient temperature (°C)"),
    ] = 20.0,
    controller: Annotated[
        bool,
        typer.Option("--controller", help="Print the Bartlett/Skutt controller program"),
    ] = False,
    as_json: Annotated[
        bool,
        typer.Option("--json", help="Print the evaluated schedule (and furniture) as JSON"),
    ] = False,
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Evaluate a firing schedule preset and optional kiln furniture layout."""
    if not math.isfinite(ambient_c):
        typer.echo("--ambient-c must be a finite number", err=True)
        raise typer.Exit(code=2)
    presets = preset_schedules()
    if preset not in presets:
        available = ", ".join(sorted(presets))
        typer.echo(
            f"Unknown firing schedule preset {preset!r}. Available: {available}",
            err=True,
        )
        raise typer.Exit(code=2)

    furn: FurnitureLayout | None = None
    if design is not None:
        if not design.is_file():
            typer.echo(f"{design}: design file not found", err=True)
            raise typer.Exit(code=2)
        raw_spec = _load_v2(design)
        spec = resolve_spec(raw_spec).spec if resolve else raw_spec
        furn = furniture_from_spec(spec)

    sched = evaluate_schedule(
        presets[preset],
        name=preset.replace("_", " ").title(),
        ambient_c=ambient_c,
    )
    if as_json:
        payload = {
            "schedule": sched.to_dict(),
            "furniture": None if furn is None else furn.to_dict(),
        }
        typer.echo(json.dumps(payload, indent=2))
        return
    typer.echo(_format_schedule_summary(sched, furn, show_controller=controller))


def _format_engineering_summary(
    spec: KilnSpec,
    found: FoundationAnalysis,
    doors: DoorHeaderAnalysis,
    hyb: HybridFiringAnalysis | None,
    sheets: list[dict[str, Any]],
) -> str:
    lines = [
        f"{spec.name} ({spec.id}) — Engineering Assessment",
        "  Foundation / Slab:",
        f"    Floor support:    {found.floor_below or 'unspecified'}",
        f"    Concrete slab:    {'yes' if found.is_concrete_slab else 'no'}",
    ]
    if found.footprint_m2 is not None:
        lines.append(f"    Footprint:        {found.footprint_m2:.2f} m²")
    if found.estimated_dead_load_kg is not None:
        lines.append(f"    Dead load:        {found.estimated_dead_load_kg:.1f} kg")
    if found.bearing_pressure_kpa is not None:
        lines.append(f"    Bearing pressure: {found.bearing_pressure_kpa:.2f} kPa")
    if found.underside_temp_c is not None:
        lines.append(f"    Slab temp:        {found.underside_temp_c:.1f} °C")
    if found.concrete_cp_j_kg_k is not None:
        lines.append(
            f"    Concrete cp:      {found.concrete_cp_j_kg_k:.0f} J/(kg·K) "
            f"({found.moisture_pct:g}% moisture)"
        )
    lines.append(
        f"    Spalling risk:    {found.spalling_risk} "
        f"(air gap recommended: {'yes' if found.air_gap_recommended else 'no'})"
    )
    lines.extend(f"    Missing ({m.path}): {m.reason}" for m in found.missing)
    lines.extend(f"    Note: {note}" for note in found.notes)

    if doors.doors:
        lines.append(f"  Door Headers ({len(doors.doors)}):")
        for d in doors.doors:
            span_txt = f"{d.effective_span_m:.3f} m eff." if d.effective_span_m else "n/a"
            sec_txt = d.recommended_section or "unmodelled"
            sx_txt = f" (Sx req {d.required_sx_in3:.2f} in³)" if d.required_sx_in3 else ""
            lines.append(
                f"    {d.name}: {d.load_model}, span {span_txt}, section {sec_txt}{sx_txt}"
            )
            lines.extend(f"      Note: {note}" for note in d.notes)
    else:
        lines.append("  Door Headers: none")
    lines.extend(f"    Missing ({m.path}): {m.reason}" for m in doors.missing)
    lines.extend(f"    Note: {note}" for note in doors.notes)

    if hyb is None:
        lines.append("  Hybrid Firing: none (not a hybrid electric + combustion kiln)")
    else:
        el_txt = f"{hyb.electric_kw:.1f} kW" if hyb.electric_kw is not None else "n/a"
        bn_txt = (
            f"{hyb.burner_btu_hr:,.0f} BTU/hr ({hyb.burner_kw:.1f} kW)"
            if hyb.burner_btu_hr is not None and hyb.burner_kw is not None
            else "n/a"
        )
        pk_share = (
            f"{hyb.electric_peak_share:.1%}" if hyb.electric_peak_share is not None else "n/a"
        )
        late_share = (
            f"{hyb.late_electric_share:.1%}" if hyb.late_electric_share is not None else "n/a"
        )
        lines.extend(
            [
                f"  Hybrid Firing ({hyb.alloy_name}, handover {hyb.handover_temp_c:.0f} °C / "
                f"limit {hyb.endothermic_limit_c:.0f} °C):",
                f"    Inputs: electric {el_txt}, burner {bn_txt}",
                f"    Shares: peak electric {pk_share}, late firing electric {late_share}",
            ]
        )
        lines.extend(f"    Missing ({m.path}): {m.reason}" for m in hyb.missing)
        lines.extend(f"    Note: {note}" for note in hyb.notes)

    if sheets:
        lines.append(f"  Evaluable Check Sheets ({len(sheets)}):")
        for sheet in sheets:
            lines.append(f"    [{str(sheet['status']).upper()}] {sheet['id']}: {sheet['title']}")
    else:
        lines.append("  Evaluable Check Sheets (0): none")

    return "\n".join(lines)


@app.command("v2-engineering")
def v2_engineering(
    design: DesignPath,
    moisture_pct: Annotated[
        float,
        typer.Option("--moisture-pct", help="Concrete slab moisture content (0-10 %)"),
    ] = 3.0,
    handover_temp_c: Annotated[
        float,
        typer.Option("--handover-temp-c", help="Hybrid element switch-off / handover temp (°C)"),
    ] = 900.0,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the engineering assessment as JSON")
    ] = False,
    resolve: Annotated[
        bool,
        typer.Option(
            "--resolve/--strict",
            help="Fill missing values with labelled explicit engineering choices",
        ),
    ] = False,
) -> None:
    """Evaluate foundation/slab spalling, door headers, hybrid firing, and ADR 0013 check sheets."""
    if not math.isfinite(moisture_pct) or not (0.0 <= moisture_pct <= 10.0):
        typer.echo(
            f"{design}: --moisture-pct must be a finite percentage in [0, 10]",
            err=True,
        )
        raise typer.Exit(code=2)
    if not math.isfinite(handover_temp_c):
        typer.echo(f"{design}: --handover-temp-c must be a finite number", err=True)
        raise typer.Exit(code=2)

    raw_spec = _load_v2(design)
    spec = resolve_spec(raw_spec).spec if resolve else raw_spec
    geom = envelope_from_spec(spec)
    report = design_spec(raw_spec, resolve=True) if resolve else design_spec(raw_spec)
    found = foundation_from_spec(spec, preview=geom, report=report, moisture_pct=moisture_pct)
    doors = door_headers_from_spec(spec, preview=geom)
    hyb = hybrid_from_spec(spec, handover_temp_c=handover_temp_c, report=report)
    sheets = check_sheets_from_report(
        spec,
        report,
        preview=geom,
        foundation=found,
        door_headers=doors,
        hybrid=hyb,
    )
    if as_json:
        payload = {
            "id": spec.id,
            "name": spec.name,
            "foundation": found.to_dict(),
            "door_headers": doors.to_dict(),
            "hybrid": None if hyb is None else hyb.to_dict(),
            "check_sheets": sheets,
        }
        typer.echo(json.dumps(payload, indent=2))
        return
    typer.echo(_format_engineering_summary(spec, found, doors, hyb, sheets))


@app.command("kiln-verify")
def kiln_verify(
    target: Annotated[
        str,
        typer.Argument(help="Resolved catalog id (e.g. skutt-km-1227-3) or schema: 3 YAML path"),
    ],
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the full verification report as JSON")
    ] = False,
) -> None:
    """Verify overlaps, connectivity, doors, frame, plumbing, and BOM on a ``schema: 3`` kiln."""
    path = Path(target)
    try:
        if path.is_file():
            report = verify_resolved_model(path.read_text(encoding="utf-8"), is_yaml=True)
        else:
            report = verify_resolved_model(target)
    except (FileNotFoundError, ValueError, KeyError) as exc:
        typer.echo(f"{target}: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    if as_json:
        typer.echo(json.dumps(report, indent=2))
        return
    totals = report["bom"]["totals"]
    typer.echo(
        f"Verified: {report['name']} ({report['kind']}) | "
        f"parts={totals['part_count']} | overlaps={report['overlaps_count']} | "
        f"components={report['connected_components']}"
    )


@app.command("kiln-bom")
def kiln_bom(
    model_id: Annotated[str, typer.Argument(help="Resolved catalog model id")],
    as_json: Annotated[bool, typer.Option("--json", help="Print the CAD BOM as JSON")] = False,
) -> None:
    """Print the exact OpenCascade solid BOM (masonry, steel, plumbing) for a ``schema: 3`` kiln."""
    try:
        bom = resolved_bom(model_id)
    except FileNotFoundError as exc:
        typer.echo(f"{model_id}: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    if as_json:
        typer.echo(json.dumps(bom, indent=2))
        return
    totals = bom["totals"]
    typer.echo(
        f"CAD BOM: {bom['name']} ({bom['kind']}) | parts={totals['part_count']} | "
        f"vol={totals['total_volume_m3']:.4f} m^3 | mass={totals['estimated_mass_kg']} kg"
    )
    for row in bom["rows"]:
        typer.echo(
            f"  - [{row['kind']}] {row['material']}: {row['part_count']} parts, "
            f"{row['volume_m3']:.4f} m^3, {row['mass_kg']} kg"
        )


@app.command("kiln-dxf")
def kiln_dxf(
    model_id: Annotated[str, typer.Argument(help="Resolved catalog model id")],
    units: Annotated[
        Literal["imperial", "metric"],
        typer.Option("--units", help="Drawing units: imperial or metric"),
    ] = "imperial",
    out: Annotated[
        Path | None, typer.Option("--out", help="Write DXF output to this path instead of stdout")
    ] = None,
) -> None:
    """Export an AutoCAD R12 DXF sheet projected from the ``schema: 3`` OpenCascade B-Rep."""
    try:
        dxf_text = resolved_dxf(model_id, units=units)
    except FileNotFoundError as exc:
        typer.echo(f"{model_id}: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(dxf_text, encoding="utf-8")
        typer.echo(f"Wrote {out}")
        return
    typer.echo(dxf_text)


@app.command("v2-synthesize")
def v2_synthesize(
    volume_l: Annotated[
        float, typer.Option("--volume-l", help="Target ware stack volume (liters)")
    ],
    cone: Annotated[
        str, typer.Option("--cone", help="Target pyrometric cone (e.g. '6', '10')")
    ] = "10",
    fuel: Annotated[
        Literal["electric", "propane", "natural_gas", "wood", "oil", "hybrid_electric_gas"],
        typer.Option("--fuel", help="Heating fuel kind"),
    ] = "propane",
    draft: Annotated[
        Literal["none", "updraft", "downdraft", "crossdraft", "catenary"],
        typer.Option("--draft", help="Draft configuration"),
    ] = "downdraft",
    atmosphere: Annotated[
        Literal["oxidation", "reduction", "salt_soda"],
        typer.Option("--atmosphere", help="Target firing atmosphere"),
    ] = "reduction",
    roof: Annotated[
        Literal["auto", "vault", "catenary", "dome", "flat"],
        typer.Option("--roof", help="Roof form preference"),
    ] = "auto",
    max_width_m: Annotated[
        float | None, typer.Option("--max-width-m", help="Optional outer width cap in meters")
    ] = None,
    target_hours: Annotated[
        float | None,
        typer.Option("--target-hours", help="Optional target firing duration in hours"),
    ] = None,
    name: Annotated[str, typer.Option("--name", help="Kiln design name")] = "Synthesized Kiln",
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Folder in which to write design2.yaml & v2-report.json"),
    ] = None,
    no_firing: Annotated[
        bool, typer.Option("--no-firing", help="Skip cold-to-cone firing simulation")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print the full synthesis JSON")] = False,
    resolved: Annotated[
        bool,
        typer.Option("--resolved", help="Synthesize schema: 3 brick-by-brick CAD via OpenCascade"),
    ] = False,
) -> None:
    """Synthesize a buildable schema-2 kiln from an engineering brief and reference precedents."""
    if not math.isfinite(volume_l) or volume_l <= 0:
        typer.echo("--volume-l must be positive and finite", err=True)
        raise typer.Exit(code=2)
    brief = KilnDesignBrief(
        ware_volume_l=volume_l,
        target_cone=cone,
        fuel_kind=fuel,
        draft_kind=draft,
        atmosphere=atmosphere,
        max_outer_width_m=max_width_m,
        target_firing_hours=target_hours,
        roof_preference=roof,
        name=name,
    )
    if resolved:
        res = synthesize_resolved(brief)
        if out is not None:
            out.mkdir(parents=True, exist_ok=True)
            (out / "resolved.yaml").write_text(res.yaml_text, encoding="utf-8")
            (out / "resolved-report.json").write_text(
                json.dumps(res.detail["report"], indent=2), encoding="utf-8"
            )
            (out / "resolved-sheet.svg").write_text(res.sheet_svg, encoding="utf-8")
        if as_json:
            typer.echo(json.dumps(res.to_dict(), indent=2))
            return
        typer.echo(
            f"Resolved CAD: {res.detail['name']} ({res.kind}) | "
            f"parts={res.detail['part_count']} | vol={res.detail['total_volume_m3']:.4f} m^3"
        )
        typer.echo("Nearest Precedents: " + ", ".join(p.kiln_id for p in res.precedents))
        return
    synthesized = synthesize_kiln(brief, run_firing=not no_firing)
    payload = synthesized.to_dict()
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "design2.yaml").write_text(synthesized.yaml_text, encoding="utf-8")
        (out / "v2-report.json").write_text(
            json.dumps(synthesized.report.to_dict(), indent=2), encoding="utf-8"
        )
    if as_json:
        typer.echo(json.dumps(payload, indent=2))
        return
    typer.echo(v2_summary(synthesized.report))
    typer.echo("  Nearest Precedents:")
    for prec in synthesized.precedents:
        typer.echo(
            f"    - {prec.kiln_id} ({prec.similarity_score:.2f}): {', '.join(prec.shared_traits)}"
        )


@app.command("calibrate-log")
def calibrate_log(
    design: DesignPath,
    log_file: Annotated[Path, typer.Argument(help="Controller firing log (.json or .csv)")],
    format_hint: Annotated[
        Literal[
            "auto",
            "kiln_controller_json",
            "kiln_controller_csv",
            "bartlett_genesis_csv",
            "kilnlink_csv",
        ],
        typer.Option("--format", help="Controller log format hint"),
    ] = "auto",
    no_calibrate: Annotated[
        bool, typer.Option("--no-calibrate", help="Compare only without fitting wall/loss scales")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json", help="Print full comparison JSON")] = False,
) -> None:
    """Compare a controller firing log against Engine v2 and optionally calibrate wall scales."""
    from kilndesigner.v2.firing_logs import compare_and_calibrate_firing_log, parse_firing_log

    spec = _load_v2(design)
    log_text = log_file.read_text(encoding="utf-8")
    try:
        parsed_log = parse_firing_log(log_text, format_hint=format_hint)
        comp = compare_and_calibrate_firing_log(spec, parsed_log, calibrate=not no_calibrate)
    except ValueError as exc:
        typer.echo(f"{log_file}: {exc}", err=True)
        raise typer.Exit(code=2) from exc
    if as_json:
        typer.echo(json.dumps(comp.to_dict(), indent=2))
        return
    typer.echo(
        f"Log format: {comp.format_name} | points={comp.point_count} | "
        f"duration={comp.duration_hours:.2f} h"
    )
    typer.echo(f"Baseline RMSE: {comp.rmse_k:.1f} K ({comp.rmse_f:.1f} °F)")
    if comp.calibrated:
        typer.echo(
            f"Calibrated RMSE: {comp.calibrated_rmse_k:.1f} K ({comp.calibrated_rmse_f:.1f} °F) "
            f"(k_scale={comp.conductivity_scale:.3f}, loss_scale={comp.loss_scale:.3f})"
        )


@app.command("export-burner-molds")
def export_burner_molds(
    out: Annotated[Path, typer.Option("--out", help="Output folder for STEP/STL/README/ZIP")],
    kind: Annotated[
        Literal["main", "pilot", "all"],
        typer.Option("--kind", help="Mold kit to export: main, pilot, or all"),
    ] = "all",
    bed: Annotated[
        Literal["standard", "compact_180mm", "both"],
        typer.Option("--bed", help="Printer bed edition"),
    ] = "both",
    write_zip: Annotated[
        bool, typer.Option("--zip/--no-zip", help="Package exported files into a zip archive")
    ] = True,
    as_json: Annotated[bool, typer.Option("--json", help="Print export manifest JSON")] = False,
) -> None:
    """Export parametric v4.3 cast Mizzou burner & Ransome P8SSC pilot 3D-print mold kits."""
    from kilndesigner.resolved.burner_molds import export_burner_mold_kit

    manifest = export_burner_mold_kit(out, kind=kind, bed=bed, write_zip=write_zip)
    if as_json:
        typer.echo(json.dumps(manifest.to_dict(), indent=2))
        return
    typer.echo(
        f"Exported {len(manifest.parts)} mold parts across {len(manifest.kits)} kit(s) to {out}"
    )
    if manifest.zip_path:
        typer.echo(f"Archive: {manifest.zip_path}")
