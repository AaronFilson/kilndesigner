"""Engineering and printed-figure report for Kei Fujiwara's Bizen kiln."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner.resolved import bizen_heat
from kilndesigner.resolved.bizen import BizenGeometry, BizenKiln
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.report import (
    FT3,
    IN,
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
class BizenReport:
    """Printed-figure verification, draft path, and multi-day thermal firing report."""

    kiln: BizenKiln
    geometry: BizenGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    path: SettledPath
    airs: tuple[SettledPath, ...]
    firing: StokedFiring
    empty: StokedFiring
    paced: StokedFiring

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        return {
            "name": self.kiln.name,
            "geometry": {
                "brick_length_total_m": g.brick_length_total,
                "overall_length_m": g.overall_length,
                "outer_width_m": g.outer_width,
                "dogi_back_width_m": g.dogi_back_width,
                "ch1_width_m": g.ch1_width,
                "kedo_width_m": g.kedo_width,
                "chimney_top_z_m": g.chimney_top_z,
                "total_volume_m3": g.total_volume,
                "himitsu_in_area_m2": g.himitsu_in_area,
                "himitsu_out_area_m2": g.himitsu_out_area,
                "ch1_exit_area_m2": g.ch1_exit_area,
                "kedo_exit_area_m2": g.kedo_exit_area,
                "chimney_bore_area_m2": g.chimney_bore_area,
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
        lines = [
            f"# {self.kiln.name}",
            "",
            f"- Boat-nosed dogi ({g.dogi_outer_length / IN:.0f} in outer, "
            f"{g.dogi_crown / IN:.0f} in crown), "
            f"himitsu ({g.himitsu_length / IN:.0f} × {g.himitsu_height / IN:.0f} in), "
            f"1st chamber ({g.ch1_length / IN:.0f} × {g.ch1_width / IN:.0f} in), "
            f"kedo ({g.kedo_length / IN:.0f} × {g.kedo_width / IN:.0f} in), "
            f"converging stack ({g.stack_length / IN:.0f} in), and "
            f"{g.top_above_ch1 / IN:.0f} in round chimney; "
            f"total interior volume {g.total_volume / FT3:.1f} cu ft.",
            f"- Openings & flues: {g.in_flue_count} himitsu entrance "
            f"({g.in_flue_width / IN:g}×{g.in_flue_height / IN:g} in), "
            f"{g.out_flue_count} exit ({g.out_flue_width / IN:g}×{g.out_flue_height / IN:g} in), "
            f"{g.mid_flue_count} 1st-kedo "
            f"({g.mid_flue_width / IN:g}×{g.mid_flue_height / IN:g} in), "
            f"{g.exit_flue_count} kedo exit "
            f"({g.exit_flue_width / IN:g}×{g.exit_flue_height / IN:g} in); "
            "right-side doors, takiguchi plugs, and mempo ana ports.",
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


def report(kiln: BizenKiln, solid: object) -> BizenReport:
    """Compare printed Olsen dimensions & evaluate draft/thermal performance."""
    _ = solid
    g = BizenGeometry.of(kiln)
    pr = kiln.printed
    checks: list[Check] = []
    printed_pairs = (
        (
            "Dogi 8 ft length",
            pr.dogi_length,
            g.dogi_outer_length,
            "Outer nose to dogi/himitsu line.",
        ),
        (
            "Dogi 10 ft inside width",
            pr.dogi_width,
            g.dogi_back_width,
            "Back inside span of boat-nose dogi.",
        ),
        (
            "Dogi 9 ft crown",
            pr.dogi_crown,
            g.dogi_crown,
            "Peak inside arch height above front base.",
        ),
        (
            "Dogi-himitsu pier wall",
            pr.himitsu_wall,
            g.wall_in,
            "Wall holding 8 entrance flues (Fig. 4-53).",
        ),
        (
            "Himitsu length",
            pr.himitsu_length,
            g.himitsu_length,
            "Chamber plan length between pier walls.",
        ),
        (
            "Himitsu height",
            pr.himitsu_height,
            g.himitsu_height,
            "Clear floor-to-cap soffit height.",
        ),
        ("1st chamber length", pr.ch1_length, g.ch1_length, "Ichi no ma axial span."),
        ("1st chamber crown", pr.ch1_crown, g.ch1_crown, "Inside crown above 1st chamber floor."),
        ("Kedo length", pr.kedo_length, g.kedo_length, "Second chamber axial span."),
        ("Kedo crown", pr.kedo_crown, g.kedo_crown, "Inside crown above kedo floor."),
        (
            "Collector stack length",
            pr.stack_length,
            g.stack_length,
            "Converging duct behind kedo exit wall.",
        ),
        (
            "Chimney height above ch1",
            pr.chimney_height,
            g.top_above_ch1,
            "Olsen p.101 printed 25 ft height.",
        ),
        (
            "Chimney bore diameter",
            pr.chimney_bore,
            g.bore_diameter,
            "Olsen p.101 10 in round chimney entry.",
        ),
    )
    for title, val, actual_m, note in printed_pairs:
        if val is not None:
            checks.append(size_check(title, val.metres() / IN, actual_m / IN, "in", note))

    rating = kiln.rating.temperature.kelvin()
    loss = bizen_heat.steady_loss(kiln, rating)
    path = bizen_heat.gas_path(kiln, rating)
    airs = tuple(bizen_heat.gas_path(kiln, rating, r) for r in AIR_RATIOS)
    fired = bizen_heat.fire(kiln)
    empty = bizen_heat.fire(kiln, loaded=False)
    paced = bizen_heat.fire(kiln, paced=True)

    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.0f} kW, fire leaves {path.kept / 1000:.0f} kW",
            "agrees" if path.kept > loss.total else "differs",
            "Whole-kiln single-zone shell loss vs. flue-gas heat retained on the 10 in round "
            "chimney alone; real Bizen firing heats dogi, 1st chamber, and kedo sequentially with "
            "takiguchi side stoking and mempo ana flame relief.",
        ),
        cone_check(
            kiln.rating.cone.text(),
            fired,
            empty,
            "Whole-kiln single-zone climb on the 10 in chimney alone; sequential 7-day chamber "
            "firing in Olsen pp.103–105.",
        ),
        draft_rate_check(
            path,
            g.brick_length_total,
            g.chimney_top_z - g.kedo_floor,
            "dogi through himitsu, 1st chamber, and kedo to 25 ft chimney top",
        ),
        brick_limit("dogi", kiln.dogi.material.text(), rating),
        brick_limit("chambers", kiln.chambers.material.text(), rating),
    )

    return BizenReport(
        kiln=kiln,
        geometry=g,
        checks=tuple(checks),
        rules=rules,
        loss=loss,
        path=path,
        airs=airs,
        firing=fired,
        empty=empty,
        paced=paced,
    )


def heat_chart(kiln: BizenKiln, result: BizenReport) -> Figure:
    """Loss against kept heat, and full-draft / empty climbs."""
    return chart(
        lambda t: bizen_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        lambda t: bizen_heat.gas_path(kiln, t).kept,
        "fire at the design's air ratio",
    )
