"""The design report: everything calculated from a design, with its working and findings."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from kilndesigner.bom import Bom, bill_of_materials
from kilndesigner.castable import CastableReport, castable_reports
from kilndesigner.frame import FrameDesign, design_frame
from kilndesigner.geometry import GeometryNotSupportedError, lining_parts, not_drawn
from kilndesigner.hardware import build_hardware, floor_and_roof_holes
from kilndesigner.masonry import Masonry, plan_masonry
from kilndesigner.model import Kiln
from kilndesigner.shape import chamber_shape
from kilndesigner.thermal_bridge import input_watts, steady_heat_loss
from kilndesigner.units import Q_
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.working import Finding, show

ENGINE_VERSION = "0.1.0"


class Report(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    engine_version: str
    chamber_volume: str
    frame: FrameDesign
    castables: list[CastableReport]
    masonry: Masonry | None
    bom: Bom | None
    findings: list[Finding]

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.level == "error"]


def _unique_checks(findings: list[Finding]) -> list[Finding]:
    """Label each finding's check (E1, E2, W1 in report order) and number a check that fires more
    than once (``frame.slice``, ``frame.slice-2``), so the page, the plans and the workbook can link
    each finding to its own sheet."""
    seen: dict[str, int] = {}
    counts = {"error": 0, "warning": 0}
    out: list[Finding] = []
    for f in findings:
        if f.check is not None and f.level != "info":
            n = seen[f.check.id] = seen.get(f.check.id, 0) + 1
            counts[f.level] += 1
            label = f"{'E' if f.level == 'error' else 'W'}{counts[f.level]}"
            check_id = f.check.id if n == 1 else f"{f.check.id}-{n}"
            check = f.check.model_copy(update={"id": check_id, "label": label})
            f = f.model_copy(update={"check": check})
        out.append(f)
    return out


def design_report(kiln: Kiln) -> Report:
    frame = design_frame(kiln)
    drawn = not_drawn(kiln) is None
    hardware = build_hardware(kiln, frame) if drawn else None
    findings: list[Finding] = [
        *frame.findings,
        *(hardware.findings if hardware is not None else []),
    ]
    castables: list[CastableReport] = []
    if kiln.castables:
        loss = steady_heat_loss(kiln)
        try:
            heat_watts: float | None = input_watts(kiln)
        except NotModelledError:
            heat_watts = None
        placed: dict[str, float] = {}
        for part in lining_parts(kiln) if drawn else []:
            if kiln.castable(part.material) is not None:
                placed[part.material] = placed.get(part.material, 0.0) + part.volume * 1e-9
        castables = castable_reports(kiln, loss, heat_watts, placed)
        for c in castables:
            findings += c.findings
    masonry: Masonry | None = None
    bom: Bom | None = None
    try:
        holes = floor_and_roof_holes(hardware) if hardware is not None else []
        masonry = plan_masonry(kiln, holes).result
    except GeometryNotSupportedError as e:
        findings.append(Finding(level="info", message=f"No masonry plan or bill of materials: {e}"))
    if masonry is not None:
        bricks = hardware.chimney_bricks if hardware is not None else 0
        bom = bill_of_materials(kiln, masonry, frame, bricks, castables)
        findings += [*masonry.findings, *bom.findings]
    order = {"error": 0, "warning": 1, "info": 2}
    findings = list({(f.level, f.message): f for f in findings}.values())  # once each
    findings.sort(key=lambda f: order[f.level])
    findings = _unique_checks(findings)
    volume = Q_(chamber_shape(kiln).volume, "m**3")
    return Report(
        name=kiln.name,
        engine_version=ENGINE_VERSION,
        chamber_volume=show(volume, "ft**3" if kiln.units == "us" else "m**3", 3),
        frame=frame,
        castables=castables,
        masonry=masonry,
        bom=bom,
        findings=findings,
    )
