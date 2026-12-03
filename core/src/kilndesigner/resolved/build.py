"""Build everything for one resolved kiln: its solid, drawings, heat chart and report."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import build123d as bd
import yaml
from matplotlib.figure import Figure

from kilndesigner.resolved import box_gas, box_gas_drawing, box_gas_report, drawing, round_electric
from kilndesigner.resolved import report as round_report
from kilndesigner.resolved.box_gas import BoxGasKiln
from kilndesigner.resolved.box_gas_report import BoxReport
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.resolved.report import Report

type Kiln = RoundElectricKiln | BoxGasKiln
KINDS: dict[str, type[RoundElectricKiln] | type[BoxGasKiln]] = {
    "round-electric": RoundElectricKiln,
    "box-gas": BoxGasKiln,
}


def load(path: Path) -> Kiln:
    """Read a resolved kiln of whichever kind its file says it is."""
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema", None)
    kind = data.get("kind")
    if kind not in KINDS:
        raise ValueError(f"{path.name}: no kind of kiln {kind!r}; there are: {', '.join(KINDS)}")
    return KINDS[kind].model_validate(data)


def _work(kiln: Kiln) -> tuple[Report | BoxReport, bd.Compound, Figure, Figure]:
    """The report, the solid, the sheet and the heat chart of a kiln of either kind."""
    if isinstance(kiln, BoxGasKiln):
        boxed = box_gas.build(kiln)
        result = box_gas_report.report(kiln, boxed)
        return (
            result,
            boxed.compound,
            box_gas_drawing.draw(kiln, boxed),
            box_gas_report.heat_chart(kiln, result),
        )
    solid = round_electric.build(kiln)
    worked = round_report.report(kiln, solid)
    return worked, solid.compound, drawing.draw(kiln, solid), round_report.heat_chart(kiln, worked)


def build_kiln(design: Path, out: Path) -> tuple[Report | BoxReport, list[Path]]:
    """Read ``design``, write its files under ``out`` and return the report and the files."""
    result, compound, sheet, heat = _work(load(design))
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for suffix in ("png", "pdf", "svg"):
        path = out / f"drawing.{suffix}"
        sheet.savefig(path)
        written.append(path)
    chart = out / "heat.png"
    heat.savefig(chart)
    step = out / "kiln.step"
    bd.export_step(compound, str(step))
    text = out / "report.md"
    text.write_text(result.markdown(), encoding="utf-8")
    data = out / "report.json"
    data.write_text(json.dumps(result.to_dict(), indent=2), encoding="utf-8")
    return result, [*written, chart, step, text, data]
