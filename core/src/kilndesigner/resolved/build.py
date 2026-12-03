"""Build everything for one resolved kiln: its solid, drawings, heat chart and report."""

from __future__ import annotations

import json
from pathlib import Path

import build123d as bd

from kilndesigner.resolved.drawing import draw
from kilndesigner.resolved.model import load
from kilndesigner.resolved.report import Report, heat_chart, report
from kilndesigner.resolved.round_electric import build


def build_kiln(design: Path, out: Path) -> tuple[Report, list[Path]]:
    """Read ``design``, write its files under ``out`` and return the report and the files."""
    kiln = load(design)
    solid = build(kiln)
    result = report(kiln, solid)
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    sheet = draw(kiln, solid)
    for suffix in ("png", "pdf", "svg"):
        path = out / f"drawing.{suffix}"
        sheet.savefig(path)
        written.append(path)
    chart = out / "heat.png"
    heat_chart(kiln, result).savefig(chart)
    step = out / "kiln.step"
    bd.export_step(solid.compound, str(step))
    text = out / "report.md"
    text.write_text(result.markdown(), encoding="utf-8")
    data = out / "report.json"
    data.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    return result, [*written, chart, step, text, data]
