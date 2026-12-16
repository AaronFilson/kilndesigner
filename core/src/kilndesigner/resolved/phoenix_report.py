"""Engineering and printed-figure report for Phoenix-style wood kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner.resolved import phoenix_heat
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.phoenix import PhoenixGeometry, PhoenixKiln, PhoenixSolid
from kilndesigner.resolved.report import (
    FT3,
    IN,
    Check,
    chart,
    cone_check,
    fahrenheit,
    size_check,
    within_check,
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
from kilndesigner.units import parse_quantity, si


@dataclass(frozen=True)
class PhoenixReport:
    kiln: PhoenixKiln
    geometry: PhoenixGeometry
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
                "outside_width_m": g.outside_width,
                "body_depth_m": g.body_depth,
                "overall_depth_m": g.overall_depth,
                "crown_m": g.crown,
                "top_m": g.top,
                "pit_floor_m": g.pit_floor,
                "chimney_height_m": g.chimney_height,
                "chamber_volume_m3": g.chamber_volume,
                "inlet_area_m2": g.inlet_area,
                "exit_area_m2": g.exit_area,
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

    def markdown(self) -> str:
        g = self.geometry
        water = 1.0 / (1.0 - self.kiln.fire.moisture.number())
        lines = [
            f"# {self.kiln.name}",
            "",
            f"- Chamber {g.width / IN:.1f} × {g.depth / IN:.1f} in, "
            f"springing {g.height / IN:.1f} in, crown {g.crown / IN:.1f} in "
            f"({g.chamber_volume / FT3:.1f} cu ft).",
            f"- Roman firebox {g.fb_width / IN:.1f} in wide under floor "
            f"({g.below_grate / IN:.1f} in below, {g.above_grate / IN:.1f} in above grate); "
            f"inlet {g.inlet_width / IN:.1f} × {g.inlet_length / IN:.1f} in; "
            f"exit {g.exit_width / IN:.1f} × {g.exit_height / IN:.1f} in; "
            f"chimney {g.chimney_width / IN:.1f} × {g.chimney_depth / IN:.1f} in, "
            f"{g.chimney_height / IN:.0f} in tall.",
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
            "## Chosen, not from a source",
            "",
            *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def report(kiln: PhoenixKiln, solid: PhoenixSolid) -> PhoenixReport:
    _ = solid
    g = PhoenixGeometry.of(kiln)
    pr = kiln.printed
    checks: list[Check] = []
    if pr.volume is not None:
        if pr.volume.band is not None:
            v0 = si(parse_quantity(str(pr.volume.band[0]), "[length] ** 3"), "m ** 3") / FT3
            v1 = si(parse_quantity(str(pr.volume.band[1]), "[length] ** 3"), "m ** 3") / FT3
            checks.append(
                within_check(
                    "Chamber volume",
                    v0,
                    v1,
                    g.chamber_volume / FT3,
                    "cu ft",
                    "Olsen p. 147 chamber volume band.",
                )
            )
        else:
            checks.append(
                size_check(
                    "Chamber volume",
                    si(pr.volume.quantity("[length] ** 3"), "m ** 3") / FT3,
                    g.chamber_volume / FT3,
                    "cu ft",
                    "Chamber volume under longitudinal vault.",
                )
            )
    if pr.chimney_section is not None:
        checks.append(
            size_check(
                "Chimney flue area",
                pr.chimney_section.metres() ** 2 / IN**2,
                g.chimney_area / IN**2,
                "sq in",
                "Inside flue area vs. nominal reference section.",
            )
        )
    if pr.chimney_height is not None:
        checks.append(
            size_check(
                "Chimney height",
                pr.chimney_height.metres() / IN,
                g.chimney_height / IN,
                "in",
                "Chimney top over chamber floor.",
            )
        )

    rating = kiln.rating.temperature.kelvin()
    loss = phoenix_heat.steady_loss(kiln, rating)
    path = phoenix_heat.gas_path(kiln, rating)
    airs = tuple(phoenix_heat.gas_path(kiln, rating, r) for r in AIR_RATIOS)
    firing = phoenix_heat.fire(kiln)
    empty = phoenix_heat.fire(kiln, loaded=False)
    paced = phoenix_heat.fire(kiln, paced=True)

    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.0f} kW, fire leaves {path.kept / 1000:.0f} kW",
            "agrees" if path.kept > loss.total else "differs",
            "Steady shell heat loss vs. wood-gas heat retained.",
        ),
        cone_check(
            kiln.rating.cone.text(),
            firing,
            empty,
            "Chamber climb to rated cone.",
        ),
        draft_rate_check(
            path,
            g.firebox_length + g.depth,
            g.chimney_height,
            "rear firebox mouth through chamber to chimney top",
        ),
        brick_limit("chamber walls", kiln.chamber.material.text(), rating),
        brick_limit("firebox", kiln.firebox.material.text(), rating),
    )

    return PhoenixReport(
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
    )


def heat_chart(kiln: PhoenixKiln, result: PhoenixReport) -> Figure:
    """Loss against kept heat, and full-draft / empty climbs."""
    return chart(
        lambda t: phoenix_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        lambda t: phoenix_heat.gas_path(kiln, t).kept,
        "fire at the design's air ratio",
    )
