"""Engineering and printed-figure report for rectangular gas, coal & drip-oil downdraft kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner.resolved import downdraft_fuel_heat
from kilndesigner.resolved.downdraft_fuel import (
    DowndraftFuelGeometry,
    DowndraftFuelKiln,
    DowndraftFuelSolid,
    frame_steel,
)
from kilndesigner.resolved.downdraft_fuel_heat import DowndraftGasPath
from kilndesigner.resolved.firing import Firing, SteadyLoss
from kilndesigner.resolved.ironwork import cut_list_markdown, steel_cut_list
from kilndesigner.resolved.plumbing import (
    PlumbingCheckResult,
    check_plumbing,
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
)
from kilndesigner.resolved.steel import Steel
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
class DowndraftFuelReport:
    kiln: DowndraftFuelKiln
    geometry: DowndraftFuelGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    firing: Firing | StokedFiring
    empty: Firing | StokedFiring
    paced: StokedFiring | None = None
    gas_path: DowndraftGasPath | None = None
    solid_path: SettledPath | None = None
    airs: tuple[SettledPath, ...] = ()
    frame: tuple[Steel, ...] = ()
    plumbing_check: PlumbingCheckResult | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "mode": g.mode,
                "width_m": g.width,
                "length_m": g.length,
                "height_m": g.height,
                "chamber_volume_m3": g.chamber_volume,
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
            "choices": [
                {"path": p, "value": v.value, "why": v.choice} for p, v in self.kiln.choices()
            ],
        }
        if self.frame:
            out["frame"] = {"cut_list": [r.to_dict() for r in steel_cut_list(self.frame)]}
        if isinstance(self.firing, StokedFiring):
            assert isinstance(self.empty, StokedFiring)
            out["firing"] = stoked_dict(self.firing)
            out["firing_empty"] = stoked_dict(self.empty)
            if self.paced is not None:
                out["firing_paced"] = stoked_dict(self.paced)
            if self.solid_path is not None:
                out["path"] = path_dict(self.solid_path)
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
            f"- {g.width / IN:.1f} × {g.length / IN:.1f} × {g.height / IN:.1f} in "
            f"(`{g.mode}`, {g.chamber_volume / FT3:.1f} cu ft), "
            f"chimney {g.chimney_height / IN:.0f} in tall.",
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
        if isinstance(self.firing, StokedFiring) and self.solid_path is not None:
            water = 1.0 / (
                1.0
                - (
                    self.kiln.firing_system.moisture.number()
                    if self.kiln.firing_system.moisture
                    else 0.0
                )
            )
            lines.extend(fire_lines(self.solid_path, self.airs, self.loss, water))
            lines.extend(path_lines(self.solid_path, "Gas residence time"))
            lines.extend(["", "## Fired from cold", "", fired_text(self.firing, water)])
            if isinstance(self.empty, StokedFiring):
                lines.append(fired_text(self.empty, water))
            if self.paced is not None:
                lines.append(fired_text(self.paced, water))
        elif self.gas_path is not None and not isinstance(self.firing, StokedFiring):
            lines.extend(
                ["## Fired from cold", "", climb_text(self.firing), climb_text(self.empty)]
            )  # type: ignore[arg-type]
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
                    ["## Steel frame & track cut list", "", cut_list_markdown(self.frame), ""]
                    if self.frame
                    else []
                ),
                *(
                    ["## Burner plumbing & BOM", "", self.plumbing_check.markdown(), ""]
                    if self.plumbing_check is not None
                    else []
                ),
                "## Chosen, not from a source",
                "",
                *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
                "",
            ]
        )
        return "\n".join(lines)


def _checks(kiln: DowndraftFuelKiln, g: DowndraftFuelGeometry) -> tuple[Check, ...]:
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
        crown = g.height + (0.0 if g.roof_shape == "flat" else g.roof_rise)
        out.append(
            size_check(
                "Crown height", pr.crown_height.metres() / IN, crown / IN, "in", "Interior height."
            )
        )
    if pr.chimney_height is not None:
        out.append(
            size_check(
                "Chimney height",
                pr.chimney_height.metres() / IN,
                g.chimney_height / IN,
                "in",
                "Stack height.",
            )
        )
    if pr.exit_count is not None:
        out.append(
            size_check(
                "Floor exit holes",
                float(pr.exit_count.count()),
                float(g.exit_count),
                "holes",
                "Floor exit count.",
            )
        )
    return tuple(out)


def report(kiln: DowndraftFuelKiln, solid: DowndraftFuelSolid) -> DowndraftFuelReport:
    _ = solid
    g = DowndraftFuelGeometry.of(kiln)
    rating = kiln.rating.temperature.kelvin()
    loss = downdraft_fuel_heat.steady_loss(kiln, rating)
    checks = _checks(kiln, g)

    if g.mode == "gas-venturi":
        gp = downdraft_fuel_heat.gas_path(kiln, rating)
        fw = downdraft_fuel_heat.fire(kiln)
        ew = downdraft_fuel_heat.fire(kiln, loaded=False)
        assert not isinstance(fw, StokedFiring)
        assert not isinstance(ew, StokedFiring)
        rules = (
            Check(
                "Holds rated temperature",
                f"chamber at {fahrenheit(rating):.0f} °F",
                f"loses {loss.total / 1000:.1f} kW, burners leave {gp.kept / 1000:.1f} kW",
                "agrees" if gp.kept > loss.total else "differs",
                "Steady shell heat loss vs. net burner heat.",
            ),
            cone_check(kiln.rating.cone.text(), fw, ew, "Downdraft gas climb to rated cone."),
            Check(
                "Natural draft margin",
                "> 0 Pa suction at rated cone",
                f"{gp.surplus:+.1f} Pa surplus",
                "agrees" if gp.surplus > 0.0 else "differs",
                "Hot chimney buoyancy less sub-floor & flue losses.",
            ),
            brick_limit("roof", kiln.chamber.roof_material.text(), rating),
        )
        gas_flame = downdraft_fuel_heat.flame(kiln)
        plumbing_check = check_plumbing(
            spec_from_config(
                kiln.plumbing,
                default_topology="venturi",
                fuel=kiln.firing_system.fuel.text(),
                burner_count=max(1, g.fb_count),
                total_btu_hr=max(1.0, gas_flame.gross / 0.29307107),
                ambient_f=fahrenheit(kiln.site.ambient.kelvin()),
                air_ratio=kiln.firing_system.air_ratio.number(),
            )
        )
        return DowndraftFuelReport(
            kiln=kiln,
            geometry=g,
            checks=checks,
            rules=rules,
            loss=loss,
            firing=fw,
            empty=ew,
            gas_path=gp,
            frame=frame_steel(g),
            plumbing_check=plumbing_check,
        )

    sp = downdraft_fuel_heat.solid_path(kiln, rating)
    airs = tuple(downdraft_fuel_heat.solid_path(kiln, rating, r) for r in AIR_RATIOS)
    firing_s = downdraft_fuel_heat.fire(kiln)
    empty_s = downdraft_fuel_heat.fire(kiln, loaded=False)
    paced_s = downdraft_fuel_heat.fire(kiln, paced=True)
    assert isinstance(firing_s, StokedFiring)
    assert isinstance(empty_s, StokedFiring)
    assert isinstance(paced_s, StokedFiring)
    rules = (
        Check(
            "Holds rated temperature",
            f"chamber at {fahrenheit(rating):.0f} °F",
            f"loses {loss.total / 1000:.1f} kW, fire leaves {sp.kept / 1000:.1f} kW",
            "agrees" if sp.kept > loss.total else "differs",
            "Steady shell heat loss vs. solid/oil draft heat retained.",
        ),
        cone_check(kiln.rating.cone.text(), firing_s, empty_s, "Downdraft climb to rated cone."),
        draft_rate_check(
            sp,
            g.length,
            g.chimney_height,
            "ports/grates through chamber & sub-floor flues to chimney top",
        ),
        brick_limit("roof", kiln.chamber.roof_material.text(), rating),
    )
    plumbing_check: PlumbingCheckResult | None = None
    if g.mode == "oil-drip":
        plumbing_check = check_plumbing(
            spec_from_config(
                kiln.plumbing,
                default_topology="oil-drip",
                fuel=kiln.firing_system.fuel.text(),
                burner_count=max(1, g.fb_count),
                total_btu_hr=max(1.0, sp.heat / 0.29307107),
                ambient_f=fahrenheit(kiln.site.ambient.kelvin()),
                air_ratio=kiln.firing_system.air_ratio.number(),
            )
        )
    return DowndraftFuelReport(
        kiln=kiln,
        geometry=g,
        checks=checks,
        rules=rules,
        loss=loss,
        firing=firing_s,
        empty=empty_s,
        paced=paced_s,
        solid_path=sp,
        airs=airs,
        frame=frame_steel(g),
        plumbing_check=plumbing_check,
    )


def heat_chart(kiln: DowndraftFuelKiln, rep: DowndraftFuelReport) -> Figure:
    g = DowndraftFuelGeometry.of(kiln)

    def _kept_gas(t: float) -> float:
        return downdraft_fuel_heat.gas_path(kiln, t).kept

    def _kept_solid(t: float) -> float:
        return downdraft_fuel_heat.solid_path(kiln, t).kept

    return chart(
        lambda t: downdraft_fuel_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        rep.firing,
        rep.empty,
        _kept_gas if g.mode == "gas-venturi" else _kept_solid,
        "downdraft firing at rated input",
    )
