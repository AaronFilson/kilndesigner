"""Engineering and printed-figure report for multi-chamber climbing kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner.resolved import climbing_heat
from kilndesigner.resolved.climbing import ClimbingGeometry, ClimbingKiln, steel_weight
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.report import (
    FT3,
    IN,
    LB,
    Check,
    chart,
    cone_check,
    fahrenheit,
    size_check,
)
from kilndesigner.resolved.stoked import SettledPath, StokedFiring
from kilndesigner.resolved.stoked_report import (
    AIR_RATIOS,
    brick_limit,
    draft_rate_check,
    fire_lines,
    fired_text,
    path_dict,
    path_lines,
    stoked_dict,
)


@dataclass(frozen=True)
class ClimbingReport:
    kiln: ClimbingKiln
    geometry: ClimbingGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    path: SettledPath
    airs: tuple[SettledPath, ...]
    firing: StokedFiring
    empty: StokedFiring
    paced: StokedFiring
    steel_kg: float

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        return {
            "name": self.kiln.name,
            "geometry": {
                "brick_length_total_m": g.brick_length_total,
                "overall_length_m": g.overall_length,
                "inside_width_m": g.width,
                "outer_width_m": g.outer_width,
                "chimney_base_z_m": g.chimney_base_z,
                "chimney_top_z_m": g.chimney_top_z,
                "total_chamber_volume_m3": g.total_chamber_volume,
                "inlet_area_m2": g.inlet_area,
                "exit_area_m2": g.exit_area,
                "chimney_flue_area_m2": g.chimney_flue_area,
                "steel_weight_kg": self.steel_kg,
            },
            "checks": [asdict(c) for c in self.checks],
            "rules": [asdict(c) for c in self.rules],
            "steady_loss": {
                "chamber_K": self.loss.chamber,
                "total_W": self.loss.total,
                "parts_W": {k: v.heat_flow for k, v in self.loss.parts.items()},
                "outside_face_K": {k: v.surface for k, v in self.loss.parts.items()},
            },
            "path": path_dict(self.path),
            "by_air_ratio": [path_dict(p, legs=False) for p in self.airs],
            "firing": stoked_dict(self.firing),
            "firing_empty": stoked_dict(self.empty),
            "firing_paced": stoked_dict(self.paced),
            "choices": [
                {"path": p, "value": v.value, "why": v.choice} for p, v in self.kiln.choices()
            ],
            "unmodeled": [u.model_dump(exclude_none=True) for u in self.kiln.unmodeled],
        }

    def markdown(self) -> str:
        g = self.geometry
        water = 1.0 / (1.0 - self.kiln.fire.moisture.number())
        mid_idx = 1 if g.n_chambers >= 2 else 0
        peep_note = (
            f", {g.door_count * g.cone_peeps_per_door} door cone peeps + plugs"
            if g.cone_peeps_per_door > 0
            else ""
        )
        door_desc = "lintel doors" if g.door_head == "lintel" else "arched doors"
        fb_ss_note = ", 2 dogi side stoke holes" if g.fb_side_stoke is not None else ""
        stoke_desc = "door-bricking stoke holes" if g.stoke_host == "door" else "side stoke holes"
        vap_note = (
            f", and {g.vapour_port_count} radial vault vapour ports"
            if g.vapour_port_count > 0
            else ""
        )
        lines = [
            f"# {self.kiln.name}",
            "",
            f"- {g.n_chambers} chambers stepping up from {g.floors[0] / IN:.0f} in to "
            f"{g.floors[-1] / IN:.0f} in; total volume {g.total_chamber_volume / FT3:.1f} cu ft.",
            f"- Openings built in solid: AIR {g.air_width / IN:g} × {g.air_height / IN:g} in, "
            f"STOKING {g.stoke_width / IN:g} × {g.stoke_height / IN:g} in{fb_ss_note}, "
            f"{2 * g.grate_bars_each_side} grate bars, {g.door_count} {door_desc} ({g.door_side})"
            f"{peep_note}, {g.spy_port_count} upper side-wall spy holes "
            f"({g.spy_sills[mid_idx] / IN:g} in sill in ch {mid_idx + 1}), "
            f"{g.stoke_port_count} {stoke_desc} + plugs{vap_note}.",
            "",
            "## Checked against printed book figures",
            "",
            "| Check | Printed | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(
                f"| {c.name} | {c.printed} | {c.model} | {c.verdict} | {c.note} |"
                for c in self.checks
            ),
            "",
            "## Checked against design rules",
            "",
            "| Check | Rule | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(
                f"| {c.name} | {c.printed} | {c.model} | {c.verdict} | {c.note} |"
                for c in self.rules
            ),
            "",
            *fire_lines(self.path, self.airs, self.loss, water),
            *path_lines(self.path, "Gas residence across chambers"),
            "",
            f"## Heat lost at {fahrenheit(self.loss.chamber):.0f} °F",
            "",
            "| Part | Loss | Outside face |",
            "|---|---|---|",
            *(
                f"| {name} | {r.heat_flow:.0f} W | {fahrenheit(r.surface):.0f} °F |"
                for name, r in self.loss.parts.items()
            ),
            f"| total | {self.loss.total:.0f} W | |",
            "",
            "## Fired from cold",
            "",
            fired_text(self.firing, water),
            fired_text(self.empty, water),
            fired_text(self.paced, water),
            "",
            (
                "Includes an enclosed D-plan tatami-brick firebox dome "
                "(Olsen pp. 95, 200; Figs. 8-5, 8-7)."
            ),
            "",
            f"Structural steel buckstays and cross-ties: "
            f"{self.steel_kg / LB:.0f} lb ({self.steel_kg:.0f} kg).",
            "",
            "## Chosen, not from a source",
            "",
            *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
            "",
        ]
        if self.kiln.unmodeled:
            lines += [
                "## Unmodeled observations",
                "",
                "| Fact | Source | Disposition | Why |",
                "|---|---|---|---|",
                *(
                    f"| {u.fact} | {u.source} | {u.disposition} | {u.why} |"
                    for u in self.kiln.unmodeled
                ),
                "",
            ]
        return "\n".join(lines)


def report(kiln: ClimbingKiln, solid: object) -> ClimbingReport:
    _ = solid
    g = ClimbingGeometry.of(kiln)
    pr = kiln.printed
    checks: list[Check] = []
    if pr.overall_length is not None:
        checks.append(
            size_check(
                "Overall brick length",
                pr.overall_length.metres() / IN,
                g.brick_length_total / IN,
                "in",
                "Front firebox outer nose to rear chimney brick outer face.",
            )
        )
    if pr.inside_width is not None:
        checks.append(
            size_check(
                "Inside chamber width",
                pr.inside_width.metres() / IN,
                g.width / IN,
                "in",
                "Continuous inside width across all chambers and chimney channel.",
            )
        )
    if pr.chimney_base is not None:
        checks.append(
            size_check(
                "Chimney base height",
                pr.chimney_base.metres() / IN,
                g.chimney_base_z / IN,
                "in",
                "Measured from front ash-pit foundation line.",
            )
        )
    if pr.chimney_top is not None:
        checks.append(
            size_check(
                "Chimney outlet top",
                pr.chimney_top.metres() / IN,
                g.chimney_top_z / IN,
                "in",
                "Chimney base + back wall + horizontal rear exhaust slot.",
            )
        )
    if pr.chamber_length is not None:
        checks.append(
            size_check(
                "Chamber inside length",
                pr.chamber_length.metres() / IN,
                g.lengths[0] / IN,
                "in",
                "Each ware chamber's front-to-back inside length.",
            )
        )
    if pr.chamber_crown is not None:
        checks.append(
            size_check(
                "Chamber inside crown",
                pr.chamber_crown.metres() / IN,
                g.crowns[0] / IN,
                "in",
                "Inside vault crown height above chamber floor.",
            )
        )
    if pr.firebox_crown is not None:
        checks.append(
            size_check(
                "Dogi crown height",
                pr.firebox_crown.metres() / IN,
                g.fb_crown / IN,
                "in",
                "Firebox (dogi) inside crown above ash-pit foundation.",
            )
        )

    rating = kiln.rating.temperature.kelvin()
    loss = climbing_heat.steady_loss(kiln, rating)
    path = climbing_heat.gas_path(kiln, rating)
    airs = tuple(climbing_heat.gas_path(kiln, rating, r) for r in AIR_RATIOS)
    firing = climbing_heat.fire(kiln)
    empty = climbing_heat.fire(kiln, loaded=False)
    paced = climbing_heat.fire(kiln, paced=True)

    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.0f} kW, fire leaves {path.kept / 1000:.0f} kW",
            "agrees" if path.kept > loss.total else "differs",
            "Steady kiln shell loss vs. flue-gas heat retained.",
        ),
        cone_check(
            kiln.rating.cone.text(),
            firing,
            empty,
            "Whole-kiln single-zone climb to target cone.",
        ),
        draft_rate_check(
            path,
            g.brick_length_total,
            g.chimney_back_height + g.chimney_outlet,
            "firebox through chambers to rear outlet slot",
        ),
        brick_limit(
            "chamber vault", (kiln.chambers.arch_material or kiln.chambers.material).text(), rating
        ),
        brick_limit("firebox", kiln.firebox.material.text(), rating),
        *(
            (brick_limit("firebox dome", kiln.firebox.dome_material.text(), rating),)
            if kiln.firebox.dome_material is not None
            else ()
        ),
    )

    return ClimbingReport(
        kiln=kiln,
        geometry=g,
        checks=tuple(checks),
        rules=rules,
        loss=loss,
        path=path,
        airs=airs,
        firing=firing,
        empty=empty,
        paced=paced,
        steel_kg=steel_weight(kiln),
    )


def heat_chart(kiln: ClimbingKiln, result: ClimbingReport) -> Figure:
    """Loss against kept heat, and full-draft / empty climbs."""
    return chart(
        lambda t: climbing_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        lambda t: climbing_heat.gas_path(kiln, t).kept,
        "fire at the design's air ratio",
    )
