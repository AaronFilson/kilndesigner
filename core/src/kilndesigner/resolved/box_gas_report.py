"""A box gas kiln's report: the model checked against what its source prints, and its heat.

A check never passes by leaving something out. Each compares one printed figure or published
rule with the model's own, and says "agrees" or "differs" by a rule stated on the check.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import box_gas_heat
from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry, BoxSolid, frame_steel
from kilndesigner.resolved.box_gas_heat import Flame
from kilndesigner.resolved.doors import BrickedDoorSpec, DoorCheckResult, check_bricked_door
from kilndesigner.resolved.firing import Firing, SteadyLoss
from kilndesigner.resolved.gas_path import GasPath, gas_path
from kilndesigner.resolved.ironwork import (
    ArchThrustInput,
    FrameCheckResult,
    check_buckstay_frame,
    cut_list_markdown,
    steel_cut_list,
)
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
from kilndesigner.resolved.steel import Steel, angle, default_valve_spring, tie_rod_spec
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.codes import SlabSpallingCheck, evaluate_slab_spalling

NON_MASONRY_KINDS = frozenset(
    {"steel", "hardware", "gasket", "burner", "manifold", "plumbing", "blower", "damper"}
)

BTU_HR = box_gas_heat.BTU_HR
CFM = box_gas_heat.CFM
IN_WC = 249.0889  # Pa
COLD_START = 100.0  # K above the room: the gases early in a firing, when the chimney is weakest
# Olsen's Rule 1 (p.226, p.228; kiln-reference.md): an insulating-brick kiln takes about 10,000
# BTU per cubic foot of interior an hour at peak, and "low figures of 7000"
RULE_1 = (7000.0, 10000.0)
RULE_1_REFERENCE = "Olsen's Rule 1 for insulating brick (pp.226, 228; kiln-reference.md)"


@dataclass(frozen=True)
class BoxReport:
    kiln: BoxGasKiln
    geometry: BoxGeometry
    checks: tuple[Check, ...]  # against what the source prints
    rules: tuple[Check, ...]  # against published rules, and the kiln against its own rating
    loss: SteadyLoss
    flame: Flame
    path: GasPath  # at the rated temperature
    firing: Firing  # with the load
    empty: Firing
    frame: tuple[Steel, ...] = ()
    frame_check: FrameCheckResult | None = None
    door_check: DoorCheckResult | None = None
    plumbing_check: PlumbingCheckResult | None = None
    slab_spalling: SlabSpallingCheck | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        rating = self.loss.chamber
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "outside_width_m": g.outside_width,
                "body_length_m": g.body_length,
                "chimney_top_m": g.chimney_height,
                "crown_m": g.crown,
                "top_m": g.top,
                "door_width_m": g.width + 2 * g.lap,
                "door_height_m": g.door_top + g.lap,
                "door_top_m": g.door_top,
                "arch_radius_m": g.radius,
                "chamber_volume_m3": g.chamber_volume,
                "setting_volume_m3": g.setting_volume,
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
                "blower_air_m3_per_s": self.path.blower_air,
                "blower_rating_m3_per_s": self.path.blower_rating,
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
        if self.frame:
            out["frame"] = {
                "cut_list": [r.to_dict() for r in steel_cut_list(self.frame)],
                "structural_check": (
                    None if self.frame_check is None else self.frame_check.to_dict()
                ),
            }
        if self.door_check is not None:
            out["door_check"] = self.door_check.to_dict()
        if self.plumbing_check is not None:
            out["plumbing_check"] = self.plumbing_check.to_dict()
        if self.slab_spalling is not None:
            out["slab_spalling"] = self.slab_spalling.to_dict()
        return out

    def _path_lines(self) -> list[str]:
        """The gas's path, port to chimney top, as the report's section."""
        p = self.path
        rows = [
            f"| {leg.name} | "
            + (f"{leg.area / IN**2:.0f} in² | {leg.velocity:.2f} m/s" if leg.area else "| ")
            + f" | {leg.buoyancy:+.1f} | {leg.loss:.2f} |"
            for leg in p.legs
        ]
        return [
            f"## The gas's path at {fahrenheit(p.chamber):.0f} °F, burners full on",
            "",
            f"{p.fuel * 3600:.2f} kg of gas and {p.air * 3600:.0f} kg of air an hour, "
            f"{p.gas * 3600:.0f} kg of products. Lift and loss are in pascals (249 Pa is 1 in "
            "w.c.).",
            "",
            "| Piece of the path | Flow area | Velocity | Lift | Loss |",
            "|---|---|---|---|---|",
            *rows,
            "",
            f"- **Chimney:** its lift is {p.surplus:.1f} Pa ({p.surplus / IN_WC:.3f} in w.c.) "
            "more than the path loses at this flow. With the damper open it would pull the "
            "chamber that far below the room's pressure at the burner ports' height; the damper "
            "takes it up.",
            f"- **Blowers:** each burner's blower brings {p.blower_air / CFM:.0f} cu ft of air a "
            f"minute, of the {p.blower_rating / CFM:.0f} it is rated for.",
            f"- **Time in the chamber:** {p.residence:.1f} s, the chamber taken empty.",
            f"- **Flame:** {fahrenheit(p.flame_temperature):.0f} °F at its hottest (adiabatic), "
            f"{fahrenheit(p.flame_temperature) - fahrenheit(p.chamber):.0f} °F above the chamber.",
            f"- **Heat to the ware round the setting:** the gas moves at "
            f"{p.clearance_velocity:.2f} m/s and gives {p.convection:.1f} W/(m²·K) by "
            f"convection; its own radiation (emissivity {p.gas_emissivity:.2f}) gives "
            f"{p.radiation:.0f}. The ware is heated by radiation, from the gas and from the "
            "walls it has heated, far more than by the gas's touch.",
            "",
            "The gases enter the chimney at the chamber's temperature and cool against its "
            f"walls: warmed through, they average {fahrenheit(p.stack):.0f} °F on the way up "
            f"and leave its top at {fahrenheit(p.top):.0f} °F. The ware's own resistance to "
            "the flow is left out, and the gases' cooling in the flues under the floor: the "
            "real chimney pulls less than this.",
            "",
        ]

    def markdown(self) -> str:
        loss, flame = self.loss, self.flame
        table = "| {} | {} | {} | {} | {} |"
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
            "| Part | Loss | Outside face |",
            "|---|---|---|",
            *(
                f"| {name} | {r.heat_flow:.0f} W | {fahrenheit(r.surface):.0f} °F |"
                for name, r in loss.parts.items()
            ),
            f"| total | {loss.total:.0f} W | |",
            "",
            "## The flame",
            "",
            f"- {flame.gross / BTU_HR:,.0f} BTU/hr ({flame.gross / 1000:.1f} kW) of "
            f"{flame.products.fuel.name}, {flame.fuel_rate * 3600:.2f} kg an hour, at "
            f"{flame.products.air_ratio:g} times the air it needs.",
            f"- With the gases leaving at {fahrenheit(loss.chamber):.0f} °F the kiln keeps "
            f"{flame.available(loss.chamber):.0%} of the fuel's heat, "
            f"{flame.kept(loss.chamber) / 1000:.1f} kW; the rest goes up the flue.",
            "",
            *self._path_lines(),
            "## Fired with the burners full on from cold",
            "",
            f"- {climb_text(self.firing)}",
            f"- {climb_text(self.empty)}",
            "",
            "The load is taken at the chamber's temperature throughout, and the chamber as well "
            "stirred: the gases leave at its temperature.",
            "",
            *(
                [
                    "## Steel frame & tie-rod check",
                    "",
                    self.frame_check.markdown() if self.frame_check is not None else "",
                    "",
                    cut_list_markdown(self.frame),
                    "",
                ]
                if self.frame
                else []
            ),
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
            *(
                (
                    "## Concrete slab spalling check",
                    "",
                    f"- Risk: **{self.slab_spalling.spalling_risk}**"
                    + (
                        f" at {self.slab_spalling.underside_temp_c:.1f} °C"
                        if self.slab_spalling.underside_temp_c is not None
                        else ""
                    ),
                    *(f"  - {n}" for n in self.slab_spalling.notes),
                    "",
                )
                if self.slab_spalling is not None
                else ()
            ),
            "## Chosen, not from a source",
            "",
            *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def report(kiln: BoxGasKiln, solid: BoxSolid) -> BoxReport:
    g = solid.geometry
    printed = kiln.printed
    checks: list[Check] = []
    if printed.outside_width is not None:
        masonry_w = max(
            p.solid.bounding_box().max.X for p in solid.parts if p.kind not in NON_MASONRY_KINDS
        ) - min(
            p.solid.bounding_box().min.X for p in solid.parts if p.kind not in NON_MASONRY_KINDS
        )
        checks.append(
            size_check(
                "Outside width",
                printed.outside_width.metres() / IN,
                masonry_w / 1000 / IN,
                "in",
                "The chamber's width and two walls, measured on the masonry solid.",
            )
        )
    if printed.stacking is not None:
        checks.append(
            size_check(
                "Stacking space",
                si(printed.stacking.quantity("[length] ** 3"), "ft**3"),
                g.setting_volume / FT3,
                "cu ft",
                "The setting's plan between the dashed lines, from the floor to the arch line. "
                f"The whole chamber holds {g.chamber_volume / FT3:.1f}.",
            )
        )
    if printed.door_to_back is not None:
        checks.append(
            size_check(
                "Door to the back wall's inside",
                printed.door_to_back.metres() / IN,
                g.door_to_back / IN,
                "in",
                "The chamber's depth and the reveal the door closes on.",
            )
        )
    rating = kiln.rating.temperature.kelvin()
    loss = box_gas_heat.steady_loss(kiln, rating)
    flame = box_gas_heat.flame(kiln)
    firing = box_gas_heat.fire(kiln)
    empty = box_gas_heat.fire(kiln, loaded=False)
    cone = kiln.rating.cone.text()
    kept = flame.kept(rating)
    burner = box_gas_heat.power_burner(kiln.burners.model.text())
    count = box_gas_heat.burner_count(kiln)
    rules = [
        within_check(
            "Burner input for the chamber's size",
            *RULE_1,
            # In the rule's own units, so the design's figure is compared as it was written
            si(kiln.burners.firing_rate.quantity("[power] / [length] ** 3"), "Btu/hr/ft**3"),
            "BTU/cu ft/hr",
            f"{RULE_1_REFERENCE}. The design's firing rate is this rule's figure.",
        ),
        Check(
            "Burners within their rating",
            f"{burner.model}: up to {burner.most / BTU_HR:,.0f} BTU/hr each",
            f"{count} burners at {flame.gross / count / BTU_HR:,.0f} BTU/hr each, "
            f"{flame.gross / count / burner.most:.0%} of the rating",
            "agrees" if flame.gross / count <= burner.most else "differs",
            "Forced-air burners are throttled to the firing rate. The maker gives no least "
            "input, so how far down this one turns isn't checked.",
        ),
        Check(
            "Holds its rated temperature",
            f"{fahrenheit(rating):.0f} °F on {flame.gross / BTU_HR:,.0f} BTU/hr",
            f"keeps {kept / 1000:.1f} kW there, loses {loss.total / 1000:.1f} kW",
            "agrees" if kept > loss.total else "differs",
            f"{(kept - loss.total) / 1000:.1f} kW is left to heat ware and brick.",
        ),
        cone_check(cone, firing, empty, "No firing time is printed for this kiln to compare with."),
    ]
    path = gas_path(kiln, rating)
    cold = gas_path(kiln, kiln.site.ambient.kelvin() + COLD_START, cold=True)
    rules += [
        Check(
            "Blowers bring the air",
            f"{burner.model}'s blower: {burner.blower / CFM:.0f} cu ft a minute",
            f"{path.blower_air / CFM:.0f} cu ft a minute each at {path.air_ratio:g} times the "
            "air the gas needs",
            "agrees" if path.blower_air <= burner.blower else "differs",
            "Room air; the blower's rating is taken as what it delivers into the burner.",
        ),
        Check(
            "Chimney carries the gases away",
            "its lift at least the path's losses, burners full on",
            f"{path.surplus:.1f} Pa over at {fahrenheit(rating):.0f} °F with the chimney warmed "
            f"through, {cold.surplus:.1f} Pa with the gases only {COLD_START:.0f} °C above the "
            "room and the chimney's brick cold",
            "agrees" if min(path.surplus, cold.surplus) >= 0 else "differs",
            "What is over, the damper takes up. Where the lift falls short the blowers must "
            "push the gases out and the chamber runs above the room's pressure. The gases "
            "cool on the chimney's own walls on the way up; the ware's resistance is left out, "
            "so this is the most the chimney could do.",
        ),
    ]
    for part, value in (
        ("walls", kiln.chamber.material),
        ("arch", kiln.arch.material),
        ("door", kiln.door.material),
        ("hearth", kiln.hearth.material),
        ("port blocks", kiln.burners.block_material),
    ):
        limit = library.material(value.text()).max_service_temperature
        if limit is not None:
            limit_k = si(limit, "K")
            rules.append(
                Check(
                    f"Brick limit, {part}",
                    f"rated {fahrenheit(rating):.0f} °F",
                    f"{value.text()} to {fahrenheit(limit_k):.0f} °F",
                    "agrees" if limit_k >= rating - 1e-6 else "differs",
                    "The hot face is at the chamber's temperature.",
                )
            )
    members = frame_steel(kiln, g)
    f_check: FrameCheckResult | None = None
    if kiln.frame is not None:
        arch_rho = si(
            parse_quantity(library.material(kiln.arch.material.text()).density, "[density]"),
            "kg/m**3",
        )
        fill_rho = si(
            parse_quantity(library.material(kiln.arch.fill_material.text()).density, "[density]"),
            "kg/m**3",
        )
        rod = tie_rod_spec(kiln.frame.tie_rod.text()) if kiln.frame.tie_rod is not None else None
        spring = (
            default_valve_spring(kiln.frame.spring.text())
            if kiln.frame.spring is not None and kiln.frame.spring.text() != "none"
            else None
        )
        f_check = check_buckstay_frame(
            ArchThrustInput(
                span_m=g.width,
                rise_m=g.rise,
                thickness_m=g.arch,
                density_kg_m3=arch_rho,
                arch_length_m=g.back,
                spring_height_m=g.height - g.bottom,
                buckstay_span_m=g.top - g.bottom,
                buckstay_section=angle(kiln.frame.corner.text()),
                buckstay_count_per_side=2,
                tie_rod=rod,
                tie_rod_count=2 if rod is not None else 0,
                spring=spring,
                overburden_thickness_m=g.cover,
                overburden_density_kg_m3=fill_rho,
            )
        )
        rules.append(
            Check(
                "Steel frame & arch tie rods",
                "stress <= 12,000 psi hot binding limit",
                f"buckstay {f_check.buckstay_utilization:.0%}"
                + (
                    f", rod {f_check.tie_rod_utilization:.0%}"
                    if f_check.tie_rod_utilization is not None
                    else ""
                ),
                "agrees" if f_check.status == "pass" else "differs",
                "HarbisonWalker 12,000 psi hot-binding limit (kiln-hardware.md §4.7.4).",
            )
        )
    door_check = check_bricked_door(
        BrickedDoorSpec(
            opening_width_m=g.width,
            opening_height_m=g.door_top,
            door_thickness_m=g.door,
            door_material=kiln.door.material.text(),
            course_orientation="stretcher",
        )
    )
    b_model = kiln.burners.model.text()
    plumbing_check = check_plumbing(
        spec_from_config(
            kiln.plumbing,
            default_topology="power-burner" if "MB" in b_model.upper() else "venturi",
            fuel=kiln.burners.fuel.text(),
            burner_count=len(kiln.burners.left) + len(kiln.burners.right),
            total_btu_hr=flame.gross / BTU_HR,
            ambient_f=fahrenheit(kiln.site.ambient.kelvin()),
            air_ratio=kiln.burners.air_ratio.number(),
        )
    )
    slab_spalling = (
        evaluate_slab_spalling(loss.parts["floor"].surface - 273.15, is_concrete_slab=True)
        if "floor" in loss.parts
        else None
    )
    return BoxReport(
        kiln,
        g,
        tuple(checks),
        tuple(rules),
        loss,
        flame,
        path,
        firing,
        empty,
        frame=members,
        frame_check=f_check,
        door_check=door_check,
        plumbing_check=plumbing_check,
        slab_spalling=slab_spalling,
    )


def heat_chart(kiln: BoxGasKiln, result: BoxReport) -> Figure:
    """The loss against chamber temperature beside what the flame leaves in the kiln, and the
    firing's climb."""
    return chart(
        lambda t: box_gas_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        result.flame.kept,
        "what the flame leaves in the kiln",
    )
