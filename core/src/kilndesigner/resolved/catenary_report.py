"""Engineering report, rule checks, and firing chart for catenary gas kilns."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import catenary_heat
from kilndesigner.resolved.box_gas_heat import BTU_HR, Flame
from kilndesigner.resolved.catenary import CatenaryGeometry, CatenaryKiln, CatenarySolid
from kilndesigner.resolved.catenary_heat import CatenaryPath
from kilndesigner.resolved.doors import BrickedDoorSpec, DoorCheckResult, check_bricked_door
from kilndesigner.resolved.firing import Firing, SteadyLoss
from kilndesigner.resolved.model import Value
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
    within_check,
)
from kilndesigner.units import si

IN_WC = 249.0889


@dataclass(frozen=True)
class CatenaryReport:
    kiln: CatenaryKiln
    geometry: CatenaryGeometry
    checks: tuple[Check, ...]
    rules: tuple[Check, ...]
    loss: SteadyLoss
    flame: Flame
    path: CatenaryPath
    firing: Firing
    empty: Firing
    door_check: DoorCheckResult | None = None
    plumbing_check: PlumbingCheckResult | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        rating = self.loss.chamber
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "outside_width_m": g.outside_width,
                "body_depth_m": g.body_depth,
                "crown_m": g.height,
                "top_m": g.top,
                "chimney_height_m": g.chimney_height,
                "chamber_volume_m3": g.chamber_volume,
                "setting_volume_m3": g.setting_volume,
                "exit_area_m2": g.exit_area,
                "port_area_m2": g.port_area,
                "chimney_area_m2": g.chimney_area,
            },
            "checks": [asdict(c) for c in self.checks],
            "rules": [asdict(c) for c in self.rules],
            "steady_loss": {
                "chamber_K": rating,
                "total_W": self.loss.total,
                "parts_W": {k: v.heat_flow for k, v in self.loss.parts.items()},
                "outside_face_K": {k: v.surface for k, v in self.loss.parts.items()},
            },
            "path": {
                "chamber_K": self.path.chamber,
                "fuel_kg_per_s": self.path.fuel,
                "air_kg_per_s": self.path.air,
                "draft_left_over_Pa": self.path.surplus,
                "chimney_mean_K": self.path.stack,
                "chimney_top_K": self.path.top,
                "residence_s": self.path.residence,
                "flame_K": self.path.flame_temperature,
                "clearance_velocity_m_per_s": self.path.clearance_velocity,
                "convection_W_per_m2K": self.path.convection,
                "gas_emissivity": self.path.gas_emissivity,
                "gas_radiation_W_per_m2K": self.path.radiation,
                "legs": [asdict(leg) for leg in self.path.legs],
            },
            "flame": {
                "gross_W": self.flame.gross,
                "fuel_kg_per_h": self.flame.fuel_rate * 3600,
                "air_ratio": self.flame.products.air_ratio,
                "kept_share_at_rating": self.flame.available(rating),
                "kept_W_at_rating": self.flame.kept(rating),
            },
            "firing": firing_dict(self.firing),
            "firing_empty": firing_dict(self.empty),
            "choices": [
                {"path": p, "value": v.value, "why": v.choice} for p, v in self.kiln.choices()
            ],
        }
        if self.door_check is not None:
            out["door_check"] = self.door_check.to_dict()
        if self.plumbing_check is not None:
            out["plumbing_check"] = self.plumbing_check.to_dict()
        return out

    def markdown(self) -> str:
        loss, flame, p = self.loss, self.flame, self.path
        table = "| {} | {} | {} | {} | {} |"
        path_rows = [
            f"| {leg.name} | "
            + (f"{leg.area / IN**2:.1f} in² | {leg.velocity:.2f} m/s" if leg.area else "| ")
            + f" | {leg.buoyancy:+.1f} | {leg.loss:.2f} |"
            for leg in p.legs
        ]
        balance = (
            f"surplus lift {p.surplus:.1f} Pa ({p.surplus / IN_WC:.3f} in w.c.) held by damper."
            if p.surplus >= 0
            else f"deficit {-p.surplus:.1f} Pa (burners push or positive chamber pressure)."
        )
        lines = [
            f"# {self.kiln.name}",
            "",
            "## Checked against what the source prints",
            "",
            "| Check | Printed | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(table.format(c.name, c.printed, c.model, c.verdict, c.note) for c in self.checks),
            "",
            "## Checked against published rules and its own rating",
            "",
            "| Check | Rule | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(table.format(c.name, c.printed, c.model, c.verdict, c.note) for c in self.rules),
            "",
            f"## Heat lost with the chamber held at {fahrenheit(loss.chamber):.0f} °F",
            "",
            "| Part | Loss | Outside face | Between its layers |",
            "|---|---|---|---|",
            *(
                f"| {name} | {r.heat_flow:.0f} W | {fahrenheit(r.surface):.0f} °F | "
                + (", ".join(f"{fahrenheit(t):.0f} °F" for t in r.interfaces) or "one layer")
                + " |"
                for name, r in loss.parts.items()
            ),
            f"| total | {loss.total:.0f} W | | |",
            "",
            "## The flame and gas path",
            "",
            f"- {flame.gross / BTU_HR:,.0f} BTU/hr ({flame.gross / 1000:.1f} kW) of "
            f"{flame.products.fuel.name}, {flame.fuel_rate * 3600:.2f} kg/hr, air ratio "
            f"{flame.products.air_ratio:g}; keeps {flame.available(loss.chamber):.0%} at rating.",
            f"- Draft balance at {fahrenheit(p.chamber):.0f} °F: {balance}",
            f"- Chimney mean {fahrenheit(p.stack):.0f} °F, top {fahrenheit(p.top):.0f} °F; "
            f"residence {p.residence:.1f} s.",
            "",
            "| Piece of the path | Flow area | Velocity | Lift | Loss |",
            "|---|---|---|---|---|",
            *path_rows,
            "",
            "## Fired with the burners full on from cold",
            "",
            f"- {climb_text(self.firing)}",
            f"- {climb_text(self.empty)}",
            "",
            *(
                ("## Door mechanics & clearances", "", self.door_check.markdown(), "")
                if self.door_check is not None
                else ()
            ),
            *(
                ("## Burner plumbing & BOM", "", self.plumbing_check.markdown(), "")
                if self.plumbing_check is not None
                else ()
            ),
            "## Chosen, not from a source",
            "",
            *(f"- `{path}` = {v.value}: {v.choice}" for path, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def _brick_limits(kiln: CatenaryKiln, loss: SteadyLoss) -> list[Check]:
    rating = loss.chamber
    checks_in: list[tuple[str, Value, float]] = [
        ("arch", kiln.arch.material, rating),
        ("end walls", kiln.end_walls.material, rating),
        ("floor", kiln.floor.material, rating),
        ("door", kiln.door.material, rating),
    ]
    if kiln.arch.backup_material is not None and loss.parts["catenary arch"].interfaces:
        checks_in.append(
            ("arch's backup", kiln.arch.backup_material, loss.parts["catenary arch"].interfaces[0])
        )
    if kiln.end_walls.backup_material is not None and loss.parts["back wall"].interfaces:
        checks_in.append(
            (
                "end walls' backup",
                kiln.end_walls.backup_material,
                loss.parts["back wall"].interfaces[0],
            )
        )
    if kiln.floor.backup_material is not None and loss.parts["floor"].interfaces:
        checks_in.append(
            ("floor's backup", kiln.floor.backup_material, loss.parts["floor"].interfaces[0])
        )
    out: list[Check] = []
    for part, val, hottest in checks_in:
        limit = library.material(val.text()).max_service_temperature
        if limit is not None:
            lim_k = si(limit, "K")
            out.append(
                Check(
                    f"Brick limit, {part}",
                    f"at {fahrenheit(hottest):.0f} °F",
                    f"{val.text()} to {fahrenheit(lim_k):.0f} °F",
                    "agrees" if lim_k >= hottest - 1e-6 else "differs",
                    "Service limit against steady temperature.",
                )
            )
    return out


def report(
    kiln: CatenaryKiln,
    solid: CatenarySolid,
    *,
    limit_hours: float = 24.0,
) -> CatenaryReport:
    """Evaluate catenary checks, flue ratios, burner margin, draft, and transient firing."""
    g = solid.geometry
    p = kiln.printed
    rating = kiln.rating.temperature.kelvin()
    loss = catenary_heat.steady_loss(kiln, rating)
    flame = catenary_heat.flame(kiln)
    path = catenary_heat.gas_path(kiln, rating)
    fired = catenary_heat.fire(kiln, limit_hours=limit_hours)
    empty = catenary_heat.fire(kiln, loaded=False, limit_hours=limit_hours)

    checks: list[Check] = []
    if p.volume is not None:
        checks.append(
            size_check(
                "Chamber volume",
                si(p.volume.quantity("[length] ** 3"), "ft**3"),
                g.chamber_volume / FT3,
                "cu ft",
                "Interior volume under the catenary vault.",
            )
        )
    if p.outside_width is not None:
        checks.append(
            size_check(
                "Outside width",
                p.outside_width.metres() / IN,
                g.outside_width / IN,
                "in",
                "At base.",
            )
        )
    if p.outside_depth is not None:
        checks.append(
            size_check(
                "Outside depth",
                p.outside_depth.metres() / IN,
                g.body_depth / IN,
                "in",
                "Over end walls.",
            )
        )
    if p.exit_area is not None:
        checks.append(
            size_check(
                "Exit flue area",
                si(p.exit_area.quantity("[length] ** 2"), "in**2"),
                g.exit_area / IN**2,
                "sq in",
                f"{g.exits_count} exits in back wall.",
            )
        )
    if p.chimney_section is not None:
        checks.append(
            size_check(
                "Chimney section",
                si(p.chimney_section.quantity("[length] ** 2"), "in**2"),
                g.chimney_area / IN**2,
                "sq in",
                "Inside flue area.",
            )
        )
    if p.gas_input is not None:
        checks.append(
            size_check(
                "Gas input",
                si(p.gas_input.quantity("[power]"), "Btu/hr"),
                flame.gross / BTU_HR,
                "BTU/hr",
                f"{g.burner_count} burners.",
            )
        )

    kept = flame.kept(rating)
    rules: list[Check] = [
        within_check(
            "Catenary height over span",
            0.9,
            1.4,
            g.height / g.width,
            "H/W",
            "Balanced catenary arch self-supporting aspect ratio.",
        ),
        within_check(
            "Burner input for IFB catenary volume",
            7000.0,
            11000.0,
            flame.gross / BTU_HR / (g.chamber_volume / FT3),
            "BTU/cu ft/hr",
            "Olsen Rule 1 for IFB gas kilns (pp.226-228).",
        ),
        within_check(
            "Exit flues against ports",
            0.75,
            1.25,
            g.exit_area / g.port_area,
            "to 1",
            "1:1 inlet-to-outlet rule (Olsen p.151, p.236).",
        ),
        within_check(
            "Chimney section against exit flues",
            0.75,
            3.0,
            g.chimney_area / g.exit_area,
            "to 1",
            "Chimney bore relative to exit flue area.",
        ),
        Check(
            "Holds its rated temperature",
            f"keeps over {loss.total / 1000:.1f} kW",
            f"keeps {kept / 1000:.1f} kW",
            "agrees" if kept > loss.total else "differs",
            "Available combustion heat minus shell steady loss.",
        ),
        cone_check(
            kiln.rating.cone.text(), fired, empty, "Full on from cold with setting and ware load."
        ),
        Check(
            "Draft carries the gases away",
            "chimney lift >= path loss",
            f"{path.surplus:+.1f} Pa",
            "agrees" if path.surplus >= -5.0 else "differs",
            "Chimney buoyancy balance at rated temperature.",
        ),
        *_brick_limits(kiln, loss),
    ]
    door_check = check_bricked_door(
        BrickedDoorSpec(
            opening_width_m=g.door_width,
            opening_height_m=g.door_height,
            door_thickness_m=g.door_thickness,
            door_material=kiln.door.material.text(),
            brick_length_m=g.brick_length,
            brick_width_m=g.brick_width,
            brick_thickness_m=g.brick_thickness,
            course_orientation="stretcher",
        )
    )
    b_model = kiln.burners.model.text() if kiln.burners.model is not None else ""
    plumbing_check = check_plumbing(
        spec_from_config(
            kiln.plumbing,
            default_topology="power-burner" if "MB" in b_model.upper() else "venturi",
            fuel=kiln.burners.fuel.text(),
            burner_count=g.burner_count,
            total_btu_hr=flame.gross / BTU_HR,
            ambient_f=fahrenheit(kiln.site.ambient.kelvin()),
            air_ratio=kiln.burners.air_ratio.number(),
        )
    )
    return CatenaryReport(
        kiln,
        g,
        tuple(checks),
        tuple(rules),
        loss,
        flame,
        path,
        fired,
        empty,
        door_check=door_check,
        plumbing_check=plumbing_check,
    )


def heat_chart(kiln: CatenaryKiln, res: CatenaryReport) -> Figure:
    return chart(
        lambda t: catenary_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        res.loss.chamber,
        res.firing,
        res.empty,
        res.flame.kept,
        f"{res.flame.gross / BTU_HR:,.0f} BTU/hr",
    )
