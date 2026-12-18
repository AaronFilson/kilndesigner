"""Engineering and printed-figure report for circular coal downdraft kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import round_downdraft_heat
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.ironwork import PSI_TO_PA, HoopBandCheckResult, check_hoop_band
from kilndesigner.resolved.report import FT3, IN, Check, chart, cone_check, fahrenheit, size_check
from kilndesigner.resolved.round_downdraft import (
    RoundDowndraftGeometry,
    RoundDowndraftKiln,
    RoundDowndraftSolid,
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
class RoundDowndraftReport:
    kiln: RoundDowndraftKiln
    geometry: RoundDowndraftGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    firing: StokedFiring
    empty: StokedFiring
    paced: StokedFiring
    path: SettledPath
    airs: tuple[SettledPath, ...]
    hoop_check: HoopBandCheckResult | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "diameter_m": g.diameter,
                "height_m": g.height,
                "dome_rise_m": g.dome_rise,
                "chamber_volume_m3": g.chamber_volume,
                "firebox_count": g.fb_count,
                "exit_area_m2": g.exit_area,
                "chimney_height_m": g.chimney_height,
                "chimney_area_m2": g.chimney_area,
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
            f"- {g.diameter / IN:.0f} in ID × {g.height / IN:.0f} in springing + "
            f"{g.dome_rise / IN:.0f} in dome ({g.chamber_volume / FT3:.1f} cu ft), "
            f"{g.fb_count} radial coal fireboxes, {g.chimney_width / IN:.0f} × "
            f"{g.chimney_depth / IN:.0f} in × {g.chimney_height / IN:.0f} in stack.",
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
            *path_lines(self.path, "Gas residence time"),
            "",
            "## Fired from cold",
            "",
            fired_text(self.firing, water),
            fired_text(self.empty, water),
            fired_text(self.paced, water),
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


def report(kiln: RoundDowndraftKiln, solid: RoundDowndraftSolid) -> RoundDowndraftReport:
    _ = solid
    g = RoundDowndraftGeometry.of(kiln)
    pr = kiln.printed
    checks: list[Check] = []
    if pr.chamber_diameter is not None:
        checks.append(
            size_check(
                "Chamber diameter",
                pr.chamber_diameter.metres() / IN,
                g.diameter / IN,
                "in",
                "Interior circular chamber diameter.",
            )
        )
    if pr.chamber_height is not None:
        checks.append(
            size_check(
                "Chamber springing",
                pr.chamber_height.metres() / IN,
                g.height / IN,
                "in",
                "Wall height to dome springline.",
            )
        )
    if pr.dome_rise is not None:
        checks.append(
            size_check(
                "Dome rise",
                pr.dome_rise.metres() / IN,
                g.dome_rise / IN,
                "in",
                "Spherical brick dome rise above springline.",
            )
        )
    if pr.chimney_height is not None:
        checks.append(
            size_check(
                "Chimney height",
                pr.chimney_height.metres() / IN,
                g.chimney_height / IN,
                "in",
                "Freestanding brick stack height.",
            )
        )
    if pr.chimney_width is not None:
        checks.append(
            size_check(
                "Chimney bore width",
                pr.chimney_width.metres() / IN,
                g.chimney_width / IN,
                "in",
                "Inside flue dimension.",
            )
        )

    rating = kiln.rating.temperature.kelvin()
    loss = round_downdraft_heat.steady_loss(kiln, rating)
    cp = round_downdraft_heat.coal_path(kiln, rating)
    airs = tuple(round_downdraft_heat.coal_path(kiln, rating, r) for r in AIR_RATIOS)
    firing_c = round_downdraft_heat.fire(kiln)
    empty_c = round_downdraft_heat.fire(kiln, loaded=False)
    paced_c = round_downdraft_heat.fire(kiln, paced=True)

    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.1f} kW, fire leaves {cp.kept / 1000:.1f} kW",
            "agrees" if cp.kept > loss.total else "differs",
            "Steady shell heat loss vs. coal-fired draft heat retained.",
        ),
        cone_check(kiln.rating.cone.text(), firing_c, empty_c, "Coal downdraft climb to cone."),
        draft_rate_check(
            cp,
            g.chimney_back_y + g.r_out,
            g.chimney_height,
            "4 radial fireboxes through downdraft floor & connecting tunnel to chimney top",
        ),
        brick_limit("chamber walls", kiln.chamber.material.text(), rating),
    )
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
    return RoundDowndraftReport(
        kiln=kiln,
        geometry=g,
        checks=tuple(checks),
        rules=rules,
        loss=loss,
        firing=firing_c,
        empty=empty_c,
        paced=paced_c,
        path=cp,
        airs=airs,
        hoop_check=hoop_check,
    )


def heat_chart(kiln: RoundDowndraftKiln, result: RoundDowndraftReport) -> Figure:
    return chart(
        lambda t: round_downdraft_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        lambda t: round_downdraft_heat.coal_path(kiln, t).kept,
        "coal fire, 4 radial fireboxes",
    )
