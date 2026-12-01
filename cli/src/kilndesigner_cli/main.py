"""The ``kilndesigner`` command."""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Annotated, Any

import typer
import yaml
from pydantic import ValidationError

from kilndesigner import Kiln, load_design
from kilndesigner.build import DRAWINGS, build_design
from kilndesigner.castable import CastableError
from kilndesigner.compare import COMPARED, comparison_rows
from kilndesigner.design2 import load as load_design2
from kilndesigner.library import UnknownEntryError
from kilndesigner.report import Report, design_report
from kilndesigner.results import write_v2_firing
from kilndesigner.units import UnitError, parse_quantity, si
from kilndesigner.v2 import (
    KilnSpec,
    V2Report,
    design_spec,
    design_spec_with_firing,
    from_design,
)

app = typer.Typer(no_args_is_help=True, help="Design kilns from YAML design files.")

DesignPath = Annotated[
    Path, typer.Argument(exists=True, dir_okay=False, readable=True, help="A design file (YAML)")
]

# Kiln reports use °, Ω and ² everywhere; make sure the console can print them.
for stream in (sys.stdout, sys.stderr):
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8")


def _load(path: Path) -> Kiln:
    try:
        return load_design(path)
    except ValidationError as e:  # pydantic wraps a UnitError in this too
        typer.echo(f"{path}: the design is not valid\n{e}", err=True)
        raise typer.Exit(code=2) from e


def _report(kiln: Kiln, path: Path) -> Report:
    try:
        return design_report(kiln)
    except (UnknownEntryError, CastableError) as e:
        typer.echo(f"{path}: {e}", err=True)
        raise typer.Exit(code=2) from e


@app.command()
def check(design: DesignPath) -> None:
    """Check that a design file is valid."""
    try:
        raw: Any = yaml.safe_load(design.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        typer.echo(f"{design}: the design is not valid\n{e}", err=True)
        raise typer.Exit(code=2) from e
    if isinstance(raw, dict) and raw.get("schema") == 2:
        v2_check(design)
        return
    kiln = _load(design)
    typer.echo(f"{design}: {kiln.name} is valid")


@app.command()
def schema() -> None:
    """Print the design file's JSON Schema, for editors and validators."""
    typer.echo(json.dumps(Kiln.model_json_schema(by_alias=True), indent=2))


def summary(report: Report) -> str:
    lines = [
        report.name,
        f"  Chamber volume:   {report.chamber_volume}",
        f"  Top temperature:  {report.heat_loss.top_temperature}",
        f"  Heat loss at top: {report.heat_loss.total}",
    ]
    if report.electric is not None:
        e = report.electric
        lines.append(f"  Installed power:  {e.installed_power} ({e.power_per_volume})")
        if e.elements is not None:
            el = e.elements
            lines.append(
                f"  Elements:         {el.count} × {el.gauge} {e.alloy}, "
                f"{el.length_each} each, {el.wiring}"
            )
            lines.append(f"  Surface load:     {el.surface_load}; coil pitch {el.pitch}")
    if report.bom is not None:
        lines.append(f"  Materials:        ${report.bom.total:,.0f} (priced items)")
    # A warning or an error is marked as its sheet is in checks.xlsx and the plans: [W1 warning]
    lines.extend(
        f"  [{f.check.label + ' ' if f.check and f.check.label else ''}{f.level}] {f.message}"
        for f in report.findings
    )
    return "\n".join(lines)


@app.command()
def compare(
    designs: Annotated[
        list[Path], typer.Argument(exists=True, dir_okay=False, help="Two or more design files")
    ],
) -> None:
    """Compare designs side by side: size, heat loss, fuel, cost and problems."""
    columns = [(d.stem, comparison_rows(_report(_load(d), d))) for d in designs]
    # The same rows in the same order whichever design comes first, and each column as wide as
    # its widest cell, so long cells don't run into the next
    labels = [label for label in COMPARED if any(label in rows for _, rows in columns)]
    width = max(len(label) for label in labels) + 2
    widths = [
        max(len(name), *(len(rows.get(label, "—")) for label in labels)) + 2
        for name, rows in columns
    ]
    typer.echo(" " * width + "".join(n.ljust(w) for (n, _), w in zip(columns, widths, strict=True)))
    for label in labels:
        cells = (r.get(label, "—").ljust(w) for (_, r), w in zip(columns, widths, strict=True))
        typer.echo(label.ljust(width) + "".join(cells))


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


@app.command()
def build(
    design: DesignPath,
    out: Annotated[Path, typer.Option(help="Folder for everything written")] = Path("out"),
    model: Annotated[bool, typer.Option(help="Build the 3D model (STEP and glTF)")] = True,
    plans: Annotated[bool, typer.Option(help="Draw the plans (PDF and DXF)")] = True,
) -> None:
    """Calculate a design; write the report, the 3D model and the plans."""
    kiln = _load(design)
    try:
        result = build_design(kiln, out, model=model, plans=plans)
    except (UnknownEntryError, CastableError) as e:
        typer.echo(f"{design}: {e}", err=True)
        raise typer.Exit(code=2) from e
    for note in result.notes:
        typer.echo(note, err=True)
    typer.echo(summary(result.report))
    top = [p for p in result.written if p.parent == out]
    drawings = sum(1 for p in result.written if p.parent != out and p.suffix == ".svg")
    typer.echo(
        "Wrote "
        + ", ".join(str(p) for p in top)
        + (f", and {drawings} drawings in {out / DRAWINGS}" if drawings else "")
    )
    if result.report.errors:
        raise typer.Exit(code=1)


def _load_v2(path: Path) -> KilnSpec:
    try:
        design = load_design2(path)
        return from_design(design)
    except (yaml.YAMLError, ValidationError, ValueError) as e:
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
) -> None:
    """Run engine v2 statics and heat on an ADR 0018 (design2) YAML file."""
    spec = _load_v2(design)
    limit_s = _firing_limit_seconds(design, firing_limit)
    report = design_spec(spec, run_firing=run_firing, firing_limit_s=limit_s)
    payload = json.dumps(report.to_dict(), indent=2)
    written_path: Path | None = None
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        written_path = out / "v2-report.json"
        written_path.write_text(payload, encoding="utf-8")
    if as_json:
        typer.echo(payload)
        return
    typer.echo(v2_summary(report))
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
) -> None:
    """Run transient v2 DAE firing on an ADR 0018 (design2) YAML file and write Parquet results."""
    spec = _load_v2(design)
    limit_s = _firing_limit_seconds(design, firing_limit)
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
