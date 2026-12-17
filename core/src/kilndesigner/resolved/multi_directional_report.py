"""Engineering and printed-figure report for twin-vault multi-directional wood kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner.resolved import multi_directional_heat
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.multi_directional import (
    MultiDirectionalGeometry,
    MultiDirectionalKiln,
    MultiDirectionalSolid,
)
from kilndesigner.resolved.report import FT3, IN, Check, chart, cone_check, fahrenheit, size_check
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
class MultiDirectionalReport:
    kiln: MultiDirectionalKiln
    geometry: MultiDirectionalGeometry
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
                "size_m": g.size,
                "crown_height_m": g.crown_height,
                "groundhog_side": g.gh_side,
                "chamber_volume_m3": g.chamber_volume,
                "anagama_exit_area_m2": g.anagama_exit_area,
                "groundhog_exit_area_m2": g.groundhog_exit_area,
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
            f"- {g.size / IN:.1f} × {g.size / IN:.1f} in twin-vault fire zone "
            f"({g.crown_height / IN:.1f} in crown, "
            f"{g.chamber_volume / FT3:.1f} cu ft), groundhog firebox on `{g.gh_side}`.",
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


def _checks(kiln: MultiDirectionalKiln, g: MultiDirectionalGeometry) -> tuple[Check, ...]:
    pr = kiln.printed
    out: list[Check] = []
    if pr.zone_size is not None:
        out.append(
            size_check(
                "Fire-zone span",
                pr.zone_size.metres() / IN,
                g.size / IN,
                "in",
                "Square crossing zone span.",
            )
        )
    if pr.crown_height is not None:
        out.append(
            size_check(
                "Groin vault crown",
                pr.crown_height.metres() / IN,
                g.crown_height / IN,
                "in",
                "Crossing crown height.",
            )
        )
    if pr.anagama_chimney_width is not None:
        out.append(
            size_check(
                "Anagama chimney width",
                pr.anagama_chimney_width.metres() / IN,
                g.ana_ch_width / IN,
                "in",
                "Single stack width.",
            )
        )
    if pr.groundhog_exit_count is not None:
        out.append(
            size_check(
                "Groundhog exit count",
                float(pr.groundhog_exit_count.count()),
                float(g.gh_exit_count),
                "exits",
                "Flue openings into groundhog stack.",
            )
        )
    return tuple(out)


def report(kiln: MultiDirectionalKiln, solid: MultiDirectionalSolid) -> MultiDirectionalReport:
    _ = solid
    g = MultiDirectionalGeometry.of(kiln)
    rating = kiln.rating.temperature.kelvin()
    loss = multi_directional_heat.steady_loss(kiln, rating)
    wp = multi_directional_heat.wood_path(kiln, rating)
    airs = tuple(multi_directional_heat.wood_path(kiln, rating, r) for r in AIR_RATIOS)
    firing_w = multi_directional_heat.fire(kiln)
    empty_w = multi_directional_heat.fire(kiln, loaded=False)
    paced_w = multi_directional_heat.fire(kiln, paced=True)
    ch = multi_directional_heat.stack(kiln)

    rules = (
        Check(
            "Holds rated temperature",
            f"zone at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.1f} kW, fire leaves {wp.kept / 1000:.1f} kW",
            "agrees" if wp.kept > loss.total else "differs",
            "Steady shell heat loss vs. twin-system wood heat retained.",
        ),
        cone_check(
            kiln.rating.cone.text(), firing_w, empty_w, "Multi-directional climb to rated cone."
        ),
        draft_rate_check(
            wp,
            g.size,
            ch.height,
            "twin orthogonal fireboxes through crossing fire zone to dual chimneys",
        ),
        brick_limit("groin vaults", kiln.zone.roof_material.text(), rating),
    )
    return MultiDirectionalReport(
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


def heat_chart(kiln: MultiDirectionalKiln, rep: MultiDirectionalReport) -> Figure:
    return chart(
        lambda t: multi_directional_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        rep.firing,
        rep.empty,
        lambda t: multi_directional_heat.wood_path(kiln, t).kept,
        "multi-directional dual-draft wood firing",
    )
