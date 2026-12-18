"""Engineering and printed-figure report for circular wood-fired bottle kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import round_fuel_heat
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.ironwork import PSI_TO_PA, HoopBandCheckResult, check_hoop_band
from kilndesigner.resolved.report import FT3, IN, Check, chart, cone_check, fahrenheit, size_check
from kilndesigner.resolved.round_fuel import (
    RoundFuelGeometry,
    RoundFuelKiln,
    RoundFuelSolid,
)
from kilndesigner.resolved.steel import FlatBar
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
from kilndesigner.units import parse_quantity, si


@dataclass(frozen=True)
class RoundFuelReport:
    kiln: RoundFuelKiln
    geometry: RoundFuelGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    path: SettledPath
    airs: tuple[SettledPath, ...]
    firing: StokedFiring
    empty: StokedFiring
    paced: StokedFiring
    hoop_check: HoopBandCheckResult | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "diameter_m": g.diameter,
                "height_m": g.height,
                "dome_top_m": g.dome_top_z,
                "bottle_top_m": g.bottle_top_z,
                "chamber_volume_m3": g.chamber_volume,
                "inlet_area_m2": g.inlet_area,
                "exit_area_m2": g.exit_area,
                "cone_top_area_m2": g.cone_top_area,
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
        }
        if self.hoop_check is not None:
            out["hoop_check"] = self.hoop_check.to_dict()
        return out

    def markdown(self) -> str:
        g = self.geometry
        water = 1.0 / (1.0 - self.kiln.fire.moisture.number())
        lines = [
            f"# {self.kiln.name}",
            "",
            f"- Circular chamber {g.diameter / IN:.0f} in ID × {g.height / IN:.0f} in walls, "
            f"{g.dome_rise / IN:.1f} in dome ({g.chamber_volume / FT3:.0f} cu ft).",
            f"- {g.bar_count} grate bars over "
            f"{g.ash_pit_width / IN:.0f} × {g.below_grate / IN:.0f} in pit; "
            f"{g.inlet_count} floor inlets; {g.perim_exits}+{g.center_exits} dome exits; "
            f"{g.chimney_height / IN:.0f} in bottle cone ({g.cone_holes} cone holes).",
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
            *path_lines(self.path, "Gas time in chamber"),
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
            *(
                (
                    "## Hoop tension & iron bands",
                    "",
                    f"- {g.band_count} bands ({g.band_thickness / IN:.3g} × "
                    f"{g.band_width / IN:.3g} in): {self.hoop_check.band_tension_n / 1000:.2f} kN "
                    f"per band, {self.hoop_check.band_stress_pa / PSI_TO_PA:,.0f} psi stress "
                    f"({self.hoop_check.utilization:.0%} allowable) — **{self.hoop_check.status}**",
                    "",
                )
                if self.hoop_check is not None
                else ()
            ),
            "## Chosen, not from a source",
            "",
            *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def report(kiln: RoundFuelKiln, solid: RoundFuelSolid) -> RoundFuelReport:
    _ = solid
    g = RoundFuelGeometry.of(kiln)
    pr = kiln.printed
    checks: list[Check] = []
    if pr.chamber_diameter is not None:
        checks.append(
            size_check(
                "Chamber inside diameter",
                pr.chamber_diameter.metres() / IN,
                g.diameter / IN,
                "in",
                "15 ft round chamber ID.",
            )
        )
    if pr.chamber_height is not None:
        checks.append(
            size_check(
                "Chamber wall height",
                pr.chamber_height.metres() / IN,
                g.height / IN,
                "in",
                "7 ft cylindrical wall height.",
            )
        )
    if pr.chimney_height is not None:
        checks.append(
            size_check(
                "Bottle cone height",
                pr.chimney_height.metres() / IN,
                g.chimney_height / IN,
                "in",
                "25 ft conical chimney height.",
            )
        )
    if pr.perimeter_exits is not None:
        checks.append(
            size_check(
                "Perimeter exit flues",
                float(pr.perimeter_exits.count()),
                float(g.perim_exits),
                "count",
                "Perimeter dome exits at cone foot.",
            )
        )
    if pr.cone_holes is not None:
        checks.append(
            size_check(
                "Cone holes",
                float(pr.cone_holes.count()),
                float(g.cone_holes),
                "count",
                "Chimney cone flame-observation holes.",
            )
        )

    rating = kiln.rating.temperature.kelvin()
    loss = round_fuel_heat.steady_loss(kiln, rating)
    path = round_fuel_heat.gas_path(kiln, rating)
    airs = tuple(round_fuel_heat.gas_path(kiln, rating, r) for r in AIR_RATIOS)
    firing = round_fuel_heat.fire(kiln)
    empty = round_fuel_heat.fire(kiln, loaded=False)
    paced = round_fuel_heat.fire(kiln, paced=True)

    dome_dens = si(
        parse_quantity(library.material(kiln.dome.material.text()).density, "[density]"),
        "kg/m**3",
    )
    band_bar = FlatBar(
        name=f"{g.band_thickness / IN:.3g}x{g.band_width / IN:.3g}",
        thickness=g.band_thickness,
        width=g.band_width,
        weight=7850.0 * g.band_thickness * g.band_width,
        area=g.band_thickness * g.band_width,
    )
    hoop_check = check_hoop_band(
        diameter_m=g.diameter,
        rise_m=g.dome_rise,
        thickness_m=g.dome_thickness,
        density_kg_m3=dome_dens,
        band_bar=band_bar,
        band_count=g.band_count,
    )

    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.0f} kW, fire leaves {path.kept / 1000:.0f} kW",
            "agrees" if path.kept > loss.total else "differs",
            "Steady shell heat loss vs. wood-gas heat retained.",
        ),
        cone_check(kiln.rating.cone.text(), firing, empty, "Updraft bottle kiln climb."),
        draft_rate_check(
            path,
            g.fb_length + g.height,
            g.chimney_height,
            "ash pit & grate through chamber & dome exits to bottle top",
        ),
        brick_limit("chamber walls", kiln.chamber.material.text(), rating),
    )
    return RoundFuelReport(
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
        hoop_check=hoop_check,
    )


def heat_chart(kiln: RoundFuelKiln, result: RoundFuelReport) -> Figure:
    """Loss against kept heat, and full-draft / empty climbs."""
    return chart(
        lambda t: round_fuel_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        lambda t: round_fuel_heat.gas_path(kiln, t).kept,
        "fire at the design's air ratio",
    )
