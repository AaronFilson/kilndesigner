"""Engineering and printed-figure report for cross-draft tube, anagama & tunnel kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner.resolved import tube_kiln_heat
from kilndesigner.resolved.firing import SteadyLoss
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
from kilndesigner.resolved.tube_kiln import TubeKiln, TubeKilnGeometry, TubeKilnSolid


@dataclass(frozen=True)
class TubeKilnReport:
    kiln: TubeKiln
    geometry: TubeKilnGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    firing: StokedFiring
    empty: StokedFiring
    paced: StokedFiring
    path: SettledPath
    airs: tuple[SettledPath, ...]

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        return {
            "name": self.kiln.name,
            "geometry": {
                "length_m": g.length,
                "width_front_m": g.width_front,
                "width_back_m": g.width_back,
                "slope_deg": g.slope_deg,
                "chamber_volume_m3": g.chamber_volume,
                "grate_area_m2": g.grate_area,
                "exit_area_m2": g.exit_area,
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
            f"- {g.length / IN:.1f} in long × {g.width_front / IN:.1f}→{g.width_back / IN:.1f} "
            f"in wide (`{g.vault_shape}`, {g.slope_deg:.1f}° climb), "
            f"{g.chamber_volume / FT3:.1f} cu ft.",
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
            "## Chosen, not from a source",
            "",
            *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def _checks(kiln: TubeKiln, g: TubeKilnGeometry) -> tuple[Check, ...]:
    pr = kiln.printed
    out: list[Check] = []
    if pr.chamber_length is not None:
        out.append(
            size_check(
                "Chamber length",
                pr.chamber_length.metres() / IN,
                g.length / IN,
                "in",
                "Tunnel length.",
            )
        )
    if pr.chamber_width is not None:
        out.append(
            size_check(
                "Chamber width",
                pr.chamber_width.metres() / IN,
                g.width_front / IN,
                "in",
                "Front inside span.",
            )
        )
    if pr.crown_height is not None:
        out.append(
            size_check(
                "Crown height",
                pr.crown_height.metres() / IN,
                g.crown_front / IN,
                "in",
                "Vault crown height.",
            )
        )
    if pr.chimney_height is not None:
        out.append(
            size_check(
                "Chimney height",
                pr.chimney_height.metres() / IN,
                g.chimney_height / IN,
                "in",
                "Rear stack height.",
            )
        )
    if pr.slope_deg is not None:
        s_p = pr.slope_deg.number()
        out.append(
            within_check(
                "Tunnel climb slope",
                s_p - 0.5,
                s_p + 0.5,
                g.slope_deg,
                "deg",
                f"{g.total_slope_rise / IN:.1f} in climb.",
            )
        )
    return tuple(out)


def report(kiln: TubeKiln, solid: TubeKilnSolid) -> TubeKilnReport:
    """Assemble geometry, steady heat loss, natural draft, and firing report."""
    _ = solid
    g = TubeKilnGeometry.of(kiln)
    rating = kiln.rating.temperature.kelvin()
    loss = tube_kiln_heat.steady_loss(kiln, rating)
    wp = tube_kiln_heat.wood_path(kiln, rating)
    airs = tuple(tube_kiln_heat.wood_path(kiln, rating, r) for r in AIR_RATIOS)
    firing_w = tube_kiln_heat.fire(kiln)
    empty_w = tube_kiln_heat.fire(kiln, loaded=False)
    paced_w = tube_kiln_heat.fire(kiln, paced=True)
    ch = tube_kiln_heat.stack(kiln)

    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.1f} kW, fire leaves {wp.kept / 1000:.1f} kW",
            "agrees" if wp.kept > loss.total else "differs",
            "Steady shell heat loss vs. cross-draft heat retained.",
        ),
        cone_check(kiln.rating.cone.text(), firing_w, empty_w, "Tunnel climb to rated cone."),
        draft_rate_check(
            wp,
            g.length,
            ch.height,
            "firebox through tube tunnel & baffles to chimney top",
        ),
        brick_limit("tube vault", kiln.chamber.material.text(), rating),
    )
    return TubeKilnReport(
        kiln=kiln,
        geometry=g,
        checks=_checks(kiln, g),
        rules=rules,
        loss=loss,
        firing=firing_w,
        empty=empty_w,
        paced=paced_w,
        path=wp,
        airs=airs,
    )


def heat_chart(kiln: TubeKiln, rep: TubeKilnReport) -> Figure:
    """Loss against kept heat, and full-fire / empty climbs."""
    return chart(
        lambda t: tube_kiln_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        rep.firing,
        rep.empty,
        lambda t: tube_kiln_heat.wood_path(kiln, t).kept,
        "cross-draft tube wood firing",
    )
