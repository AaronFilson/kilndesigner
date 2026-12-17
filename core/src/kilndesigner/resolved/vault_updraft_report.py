"""Engineering and printed-figure report for vaulted updraft & sub-chamber kilns (Wave 4)."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner.resolved import vault_updraft_heat
from kilndesigner.resolved.firing import SteadyLoss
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
from kilndesigner.resolved.vault_updraft import (
    VaultUpdraftGeometry,
    VaultUpdraftKiln,
    VaultUpdraftSolid,
)


@dataclass(frozen=True)
class VaultUpdraftReport:
    kiln: VaultUpdraftKiln
    geometry: VaultUpdraftGeometry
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
                "mode": g.mode,
                "width_m": g.width,
                "length_m": g.length,
                "below_height_m": g.below_height,
                "chamber_volume_m3": g.chamber_volume,
                "floor_inlet_area_m2": g.floor_inlet_area,
                "exhaust_area_m2": g.exhaust_area,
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
            f"- {g.width / IN:.1f} × {g.length / IN:.1f} in × {g.crown_front / IN:.1f} in crown "
            f"(`{g.mode}`, {g.chamber_volume / FT3:.1f} cu ft), "
            f"under-floor height {g.below_height / IN:.1f} in.",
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


def _checks(kiln: VaultUpdraftKiln, g: VaultUpdraftGeometry) -> tuple[Check, ...]:
    pr = kiln.printed
    out: list[Check] = []
    if pr.chamber_width is not None:
        out.append(
            size_check(
                "Chamber width", pr.chamber_width.metres() / IN, g.width / IN, "in", "Inside width."
            )
        )
    if pr.chamber_length is not None:
        out.append(
            size_check(
                "Chamber length",
                pr.chamber_length.metres() / IN,
                g.length / IN,
                "in",
                "Inside length.",
            )
        )
    if pr.crown_height is not None:
        out.append(
            size_check(
                "Crown height",
                pr.crown_height.metres() / IN,
                g.crown_front / IN,
                "in",
                "Chamber crown above floor.",
            )
        )
    if pr.below_height is not None:
        out.append(
            size_check(
                "Sub-chamber / firebox height",
                pr.below_height.metres() / IN,
                g.below_height / IN,
                "in",
                "Under-floor height.",
            )
        )
    if pr.exit_count is not None:
        out.append(
            size_check(
                "Vault exit flues",
                float(pr.exit_count.count()),
                float(g.exit_count),
                "flues",
                "Roof exit flue count.",
            )
        )
    return tuple(out)


def report(kiln: VaultUpdraftKiln, solid: VaultUpdraftSolid) -> VaultUpdraftReport:
    _ = solid
    g = VaultUpdraftGeometry.of(kiln)
    rating = kiln.rating.temperature.kelvin()
    loss = vault_updraft_heat.steady_loss(kiln, rating)
    wp = vault_updraft_heat.wood_path(kiln, rating)
    airs = tuple(vault_updraft_heat.wood_path(kiln, rating, r) for r in AIR_RATIOS)
    firing_w = vault_updraft_heat.fire(kiln)
    empty_w = vault_updraft_heat.fire(kiln, loaded=False)
    paced_w = vault_updraft_heat.fire(kiln, paced=True)
    ch = vault_updraft_heat.stack(kiln)

    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.1f} kW, fire leaves {wp.kept / 1000:.1f} kW",
            "agrees" if wp.kept > loss.total else "differs",
            "Steady shell heat loss vs. natural updraft heat retained.",
        ),
        cone_check(kiln.rating.cone.text(), firing_w, empty_w, "Updraft climb to rated cone."),
        draft_rate_check(
            wp, g.length, ch.height, "firebox through floor flues & ware chamber to roof exits"
        ),
        brick_limit("chamber walls", kiln.chamber.material.text(), rating),
    )
    return VaultUpdraftReport(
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


def heat_chart(kiln: VaultUpdraftKiln, rep: VaultUpdraftReport) -> Figure:
    return chart(
        lambda t: vault_updraft_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        rep.firing,
        rep.empty,
        lambda t: vault_updraft_heat.wood_path(kiln, t).kept,
        "updraft firing with vault exits",
    )
