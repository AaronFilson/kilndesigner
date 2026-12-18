"""Engineering and printed-figure report for multi-chamber & climbing chamber kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner.resolved import chamber_kiln_heat
from kilndesigner.resolved.box_gas_heat import BTU_HR
from kilndesigner.resolved.chamber_kiln import (
    ChamberKiln,
    ChamberKilnGeometry,
    ChamberKilnSolid,
)
from kilndesigner.resolved.chamber_kiln_heat import ChamberGasPath
from kilndesigner.resolved.firing import Firing, SteadyLoss
from kilndesigner.resolved.plumbing import (
    PlumbingCheckResult,
    check_plumbing,
    pressure_in_wc,
    spec_from_config,
)
from kilndesigner.resolved.report import (
    FT3,
    IN,
    Check,
    chart,
    climb_text,
    cone_check,
    fahrenheit,
    firing_dict,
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
from kilndesigner.units import si


@dataclass(frozen=True)
class ChamberKilnReport:
    kiln: ChamberKiln
    geometry: ChamberKilnGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    firing: Firing | StokedFiring
    empty: Firing | StokedFiring
    paced: Firing | StokedFiring | None = None
    gas_path: ChamberGasPath | None = None
    wood_path: SettledPath | None = None
    airs: tuple[SettledPath, ...] = ()
    plumbing_check: PlumbingCheckResult | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "count": g.count,
                "firebox_mode": g.fb_mode,
                "arch_shape": g.arch_shape,
                "outside_width_m": g.outside_width,
                "overall_length_m": g.overall_length,
                "single_chamber_volume_m3": g.single_chamber_volume,
                "total_chamber_volume_m3": g.total_chamber_volume,
                "chimney_height_m": g.chimney_height,
                "chimney_area_m2": g.chimney_area,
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
            "choices": [
                {"path": p, "value": v.value, "why": v.choice} for p, v in self.kiln.choices()
            ],
        }
        if isinstance(self.firing, StokedFiring):
            assert isinstance(self.empty, StokedFiring)
            out["firing"] = stoked_dict(self.firing)
            out["firing_empty"] = stoked_dict(self.empty)
            if self.paced is not None and isinstance(self.paced, StokedFiring):
                out["firing_paced"] = stoked_dict(self.paced)
            if self.wood_path is not None:
                out["path"] = path_dict(self.wood_path)
            if self.airs:
                out["by_air_ratio"] = [path_dict(p, legs=False) for p in self.airs]
        else:
            out["firing"] = firing_dict(self.firing)
            out["firing_empty"] = firing_dict(self.empty)  # type: ignore[arg-type]
            if self.gas_path is not None:
                out["path"] = {
                    "chamber_K": self.gas_path.chamber,
                    "fuel_kg_per_s": self.gas_path.fuel,
                    "air_kg_per_s": self.gas_path.air,
                    "draft_left_over_Pa": self.gas_path.surplus,
                    "kept_W": self.gas_path.kept,
                    "chimney_mean_K": self.gas_path.stack,
                    "chimney_top_K": self.gas_path.top,
                    "legs": [asdict(leg) for leg in self.gas_path.legs],
                }
        if self.plumbing_check is not None:
            out["plumbing_check"] = self.plumbing_check.to_dict()
        return out

    def markdown(self) -> str:
        g = self.geometry
        lines = [
            f"# {self.kiln.name}",
            "",
            f"- {g.count} chamber(s), {g.width / IN:.1f} × {g.depth / IN:.1f} in inside each, "
            f"{g.arch_shape} vault ({g.single_chamber_volume / FT3:.1f} cu ft/chamber, "
            f"{g.total_chamber_volume / FT3:.1f} cu ft total).",
            f"- Firebox mode: `{g.fb_mode}`; chimney {g.chimney_width / IN:.1f} × "
            f"{g.chimney_depth / IN:.1f} in, {g.chimney_height / IN:.0f} in tall.",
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
        ]
        if isinstance(self.firing, StokedFiring) and self.wood_path is not None:
            water = 1.0 / (1.0 - self.kiln.fire.moisture.number())
            lines.extend(fire_lines(self.wood_path, self.airs, self.loss, water))
            lines.extend(path_lines(self.wood_path, "Gas time in chamber"))
            lines.extend(["", "## Fired from cold", "", fired_text(self.firing, water)])
            if isinstance(self.empty, StokedFiring):
                lines.append(fired_text(self.empty, water))
            if isinstance(self.paced, StokedFiring):
                lines.append(fired_text(self.paced, water))
        elif self.gas_path is not None and not isinstance(self.firing, StokedFiring):
            lines.extend(
                [
                    "## Fired from cold",
                    "",
                    climb_text(self.firing),
                    climb_text(self.empty),  # type: ignore[arg-type]
                ]
            )
        lines.extend(
            [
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
                    ("## Burner plumbing & BOM", "", self.plumbing_check.markdown(), "")
                    if self.plumbing_check is not None
                    else ()
                ),
                "## Chosen, not from a source",
                "",
                *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
                "",
            ]
        )
        return "\n".join(lines)


def _brick_checks(kiln: ChamberKiln, rating: float) -> tuple[Check, ...]:
    checks = [brick_limit("chamber walls", kiln.chambers.material.text(), rating)]
    if kiln.arch.material.text() != kiln.chambers.material.text():
        checks.append(brick_limit("chamber vault", kiln.arch.material.text(), rating))
    if kiln.firebox.dome_material is not None:
        checks.append(brick_limit("firebox dome", kiln.firebox.dome_material.text(), rating))
    return tuple(checks)


def report(kiln: ChamberKiln, solid: ChamberKilnSolid) -> ChamberKilnReport:
    _ = solid
    g = ChamberKilnGeometry.of(kiln)
    pr = kiln.printed
    checks: list[Check] = []
    if pr.chamber_volume is not None:
        checks.append(
            size_check(
                "Chamber volume (each)",
                si(pr.chamber_volume.quantity("[length] ** 3"), "m ** 3") / FT3,
                g.single_chamber_volume / FT3,
                "cu ft",
                "Interior volume per chamber under vault.",
            )
        )
    if pr.gas_input is not None and g.fb_mode == "gas-burners":
        rated_btu = si(pr.gas_input.quantity("[power]"), "W") / BTU_HR
        model_btu = (g.burner_count * g.burner_input_w) / BTU_HR
        checks.append(
            size_check(
                "Total burner input",
                rated_btu,
                model_btu,
                "BTU/hr",
                f"{g.burner_count} injectors at rated orifice input.",
            )
        )
    if pr.slope is not None and g.count > 1:
        slope_pct = pr.slope.number() if pr.slope.number() > 1.0 else pr.slope.number() * 100.0
        actual_pct = 100.0 * g.step_rise / (g.depth + g.wall)
        checks.append(
            within_check(
                "Kiln floor climb slope",
                slope_pct - 2.0,
                slope_pct + 2.0,
                actual_pct,
                "%",
                "Stepped floor slope across chamber pitch.",
            )
        )
    if pr.chimney_width is not None:
        checks.append(
            size_check(
                "Chimney width",
                pr.chimney_width.metres() / IN,
                g.chimney_width / IN,
                "in",
                "Nominal inside chimney dimension.",
            )
        )

    rating = kiln.rating.temperature.kelvin()
    loss = chamber_kiln_heat.steady_loss(kiln, rating)

    if g.fire_mode == "gas":
        gp = chamber_kiln_heat.gas_path(kiln, rating)
        firing = chamber_kiln_heat.fire(kiln)
        empty = chamber_kiln_heat.fire(kiln, loaded=False)
        assert isinstance(firing, Firing)
        assert isinstance(empty, Firing)
        rules = (
            Check(
                "Holds rated temperature",
                f"chamber at {fahrenheit(rating):.0f} °F",
                f"loses {loss.total / 1000:.0f} kW, burners leave {gp.kept / 1000:.0f} kW",
                "agrees" if gp.kept > loss.total else "differs",
                "Steady shell heat loss vs. injector gas enthalpy retained.",
            ),
            cone_check(
                kiln.rating.cone.text(), firing, empty, "Multi-chamber climb to rated cone."
            ),
            Check(
                "Natural draft margin",
                "> 0 Pa suction at rated cone",
                f"{gp.surplus:+.1f} Pa surplus",
                "agrees" if gp.surplus > 0.0 else "differs",
                "Hot chamber + chimney column buoyancy less flue & bend losses.",
            ),
            *_brick_checks(kiln, rating),
        )
        plumbing_check = None
        if kiln.burners is not None:
            p_in_wc = pressure_in_wc(kiln.burners.pressure)
            total_btu_hr = g.burner_count * si(
                kiln.burners.input_each.quantity("[power]"), "Btu/hr"
            )
            plumbing_check = check_plumbing(
                spec_from_config(
                    kiln.plumbing,
                    default_topology="venturi",
                    fuel=kiln.burners.fuel.text(),
                    burner_count=g.burner_count,
                    total_btu_hr=total_btu_hr,
                    default_pressure_in_wc=p_in_wc,
                    ambient_f=fahrenheit(kiln.site.ambient.kelvin()),
                    air_ratio=kiln.burners.air_ratio.number(),
                )
            )
        return ChamberKilnReport(
            kiln=kiln,
            geometry=g,
            checks=tuple(checks),
            rules=rules,
            loss=loss,
            firing=firing,
            empty=empty,
            gas_path=gp,
            plumbing_check=plumbing_check,
        )

    wp = chamber_kiln_heat.wood_path(kiln, rating)
    airs = tuple(chamber_kiln_heat.wood_path(kiln, rating, r) for r in AIR_RATIOS)
    firing_w = chamber_kiln_heat.fire(kiln)
    empty_w = chamber_kiln_heat.fire(kiln, loaded=False)
    paced_w = chamber_kiln_heat.fire(kiln, paced=True)
    assert isinstance(firing_w, StokedFiring)
    assert isinstance(empty_w, StokedFiring)
    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.0f} kW, fire leaves {wp.kept / 1000:.0f} kW",
            "agrees" if wp.kept > loss.total else "differs",
            "Steady shell heat loss vs. wood-gas heat retained.",
        ),
        cone_check(kiln.rating.cone.text(), firing_w, empty_w, "Chamber climb to rated cone."),
        draft_rate_check(
            wp,
            g.overall_length,
            g.chimney_height,
            "firebox through chamber(s) to chimney top",
        ),
        *_brick_checks(kiln, rating),
    )
    return ChamberKilnReport(
        kiln=kiln,
        geometry=g,
        checks=tuple(checks),
        rules=rules,
        loss=loss,
        firing=firing_w,
        empty=empty_w,
        paced=paced_w,
        wood_path=wp,
        airs=airs,
    )


def heat_chart(kiln: ChamberKiln, result: ChamberKilnReport) -> Figure:
    """Loss against kept heat, and full-fire / empty climbs."""
    g = ChamberKilnGeometry.of(kiln)

    def _kept_gas(t: float) -> float:
        return chamber_kiln_heat.gas_path(kiln, t).kept

    def _kept_wood(t: float) -> float:
        return chamber_kiln_heat.wood_path(kiln, t).kept

    return chart(
        lambda t: chamber_kiln_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        _kept_gas if g.fire_mode == "gas" else _kept_wood,
        "fire at design input / air ratio",
    )
