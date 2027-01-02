"""An Olsen updraft's report, the car kiln's or the patent's: the model checked against what
its source prints, and its heat.

A check never passes by leaving something out. Each compares one printed figure or published
rule with the model's own, and says "agrees" or "differs" by a rule stated on the check.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import updraft_heat
from kilndesigner.resolved.box_gas_heat import BTU_HR, Flame
from kilndesigner.resolved.box_gas_report import COLD_START, RULE_1, RULE_1_REFERENCE
from kilndesigner.resolved.doors import (
    BrickedDoorSpec,
    DoorCheckResult,
    HingedDoorSpec,
    check_bricked_door,
    check_hinged_door,
)
from kilndesigner.resolved.firing import Firing, SteadyLoss
from kilndesigner.resolved.ironwork import (
    ArchThrustInput,
    FrameCheckResult,
    check_buckstay_frame,
    cut_list_markdown,
    steel_cut_list,
)
from kilndesigner.resolved.model import Value
from kilndesigner.resolved.plumbing import (
    PlumbingCheckResult,
    check_plumbing,
    spec_from_config,
)
from kilndesigner.resolved.report import (
    FT3,
    IN,
    SIZE_TOLERANCE,
    Check,
    chart,
    climb_text,
    cone_check,
    fahrenheit,
    firing_dict,
    size_check,
    within_check,
)
from kilndesigner.resolved.steel import LB_PER_FT, Angle, Steel, angle
from kilndesigner.resolved.steel import weight as steel_weight
from kilndesigner.resolved.updraft_box import BoxGeometry
from kilndesigner.resolved.updraft_heat import IN_WC, PSI, Burners, WallSample
from kilndesigner.resolved.updraft_kinds import Geometry, UpdraftKiln, UpdraftSolid, all_steel
from kilndesigner.resolved.updraft_path import UpdraftPath, gas_path
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.codes import SlabSpallingCheck, evaluate_slab_spalling

BTU_FT2_HR = 3.15459075  # W/m²
BTU_FT2 = 11356.5267  # J/m²
# A printed heat figure agrees within 10 %: the table that prints these gives no room
# temperature and no method, so a closer rule would test the guess at them
HEAT_TOLERANCE = 0.10
# Olsen p.174. From 50 cu ft of stacking up the exit flue is "about 20%" larger than the inlet,
# and his 100 cu ft kit's is 120 to 140 sq in over 100 of inlet. Up to 40 cu ft (p.173; p.174
# says 36) it is equal to the inlet or slightly under: his 24 cu ft kit's is 45 sq in under 50
# of inlet. Between 40 and 50 he gives no rule
LARGE_STACKING = 50.0  # cu ft
SMALL_STACKING = 40.0  # cu ft
FLUE_OVER_INLET = (20.0, 40.0)  # % larger
FLUE_UNDER_INLET = (-10.0, 0.0)
# Olsen p.171: side-channel burners 1 to 6 in from the corners, then 9 to 12 in apart
PORT_SPACING = (9.0, 12.0)  # in
PORT_FROM_CORNER = (1.0, 6.0)  # in
COMBUSTION_SPACE = 4.5  # in at least beside the setting, for 2½ to 3 in burner tips (p.171)
# Olsen p.171, Fig. 6-63: with side-channel burners, the circulation space at the back wall
CIRCULATION_SPACE = (2.0, 4.5)  # in
# Olsen p.174, Fig. 6-69: angle-iron bracing for an updraft 5 × 5 × 6 ft outside, which "can be
# larger (stronger), but not smaller" for that size. A kiln is held to the roles it has: the
# car kiln's model has no floor joists and no door frame
OLSEN_FRAME = {
    "corner": "L3x3x1/4",
    "top tie": "L2x2x1/4",
    "bottom tie": "L2x2x1/4",
    "floor perimeter": "L4x4x1/4",
    "skewback brace": "L2x2x1/4",
    "floor joist": "L2x2x1/4",
    "door frame": "L3x3x1/4",
}
# Olsen p.175: his kits' door bracing has "a 12in. seal distance between the hot face and the
# metal of the door frame"; frames 2½ in from the hot face burned away and warped
SEAL_DISTANCE = 12.0  # in
# Olsen Fig. 6-70, "proper door-frame construction": the door laps the wall's end 4½ to 6 in
# in one plan, 8 to 9 in in the other
DOOR_LAP = (4.5, 9.0)  # in
# Olsen p.175: "For a door 4ft in height by 4ft in length, I recommend 3 hinges at least 9in."
HINGES = (3, 9.0)  # the least count, and the least length (in)
HINGE_DOOR = 48.0  # in: the door he says it of, each way
# Olsen p.239: floor joists deflect and lose strength above 400 °F (kiln-reference.md §2)
STEEL_UNDER_FLOOR = (400.0 - 32.0) / 1.8 + 273.15  # K
LB = 0.45359237  # kg
# A weight its maker prints as "approx." agrees within 10 %
ABOUT_TOLERANCE = 0.10
# Parts' kinds that are not the kit's insulating brick; the damper slab is a kiln shelf
NOT_BRICK = frozenset(
    {"steel", "hardware", "burner", "manifold", "damper", "plumbing", "blower", "gasket", "rail"}
)


@dataclass(frozen=True)
class UpdraftReport:
    kiln: UpdraftKiln
    geometry: Geometry
    checks: tuple[Check, ...]  # against what the source prints
    rules: tuple[Check, ...]  # against published rules, and the kiln against its own rating
    loss: SteadyLoss
    sample: WallSample | None  # the wall's build-up at the printed hot face, where one is printed
    flame: Flame
    burners: Burners
    path: UpdraftPath  # at the rated temperature
    cold: UpdraftPath  # early in a firing
    firing: Firing  # with the load
    empty: Firing
    frame: tuple[Steel, ...] = ()
    frame_check: FrameCheckResult | None = None
    door_check: DoorCheckResult | None = None
    plumbing_check: PlumbingCheckResult | None = None
    slab_spalling: SlabSpallingCheck | None = None

    def _steel_rows(self) -> list[tuple[str, str, int, float, float]]:
        """The frame by what each member does: role, section, count, metres and kilograms."""
        rows: dict[tuple[str, str], list[Steel]] = {}
        for member in self.frame:
            rows.setdefault((member.role, member.section.name), []).append(member)
        return [
            (role, section, len(group), sum(m.length for m in group), steel_weight(tuple(group)))
            for (role, section), group in rows.items()
        ]

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        rating = self.loss.chamber
        sample = self.sample
        return {
            "name": self.kiln.name,
            "geometry": {
                "outside_width_m": g.outside_width,
                "length_m": g.back - g.front,
                "frame_width_m": g.frame_width,
                "frame_depth_m": g.frame_depth,
                "frame_height_m": g.frame_height,
                "overall_width_m": g.overall_width,
                "overall_depth_m": g.overall_depth,
                "top_m": g.top,
                "front_top_m": g.front_top,
                "bottom_m": g.bottom,
                "chamber_volume_m3": g.chamber_volume,
                "setting_volume_m3": g.setting_volume,
                "exit_flue_area_m2": g.flue_area,
                "burner_port_area_m2": g.port_area,
                "burner_port_pitch_m": g.port_pitch,
            },
            "checks": [asdict(c) for c in self.checks],
            "rules": [asdict(c) for c in self.rules],
            "steady_loss": {
                "chamber_K": rating,
                "total_W": self.loss.total,
                "parts_W": {k: v.heat_flow for k, v in self.loss.parts.items()},
                "outside_face_K": {k: v.surface for k, v in self.loss.parts.items()},
                "between_layers_K": {k: list(v.interfaces) for k, v in self.loss.parts.items()},
            },
            "wall_sample": None if sample is None else asdict(sample),
            "burners": {
                "model": self.burners.model,
                "count": self.burners.count,
                "each_W": self.burners.each,
                "gas_pressure_Pa": self.burners.pressure,
                "most_each_W": self.burners.most,
            },
            "frame": {
                "weight_kg": steel_weight(self.frame),
                "members": [
                    {
                        "name": m.name,
                        "role": m.role,
                        "section": m.section.name,
                        "length_m": m.length,
                        "weight_kg": m.weight,
                    }
                    for m in self.frame
                ],
                "cut_list": [r.to_dict() for r in steel_cut_list(self.frame)],
                **(
                    {"buckstay_check": self.frame_check.to_dict()}
                    if self.frame_check is not None
                    else {}
                ),
            },
            **({"door_check": self.door_check.to_dict()} if self.door_check is not None else {}),
            **(
                {"plumbing_check": self.plumbing_check.to_dict()}
                if self.plumbing_check is not None
                else {}
            ),
            **(
                {"slab_spalling": self.slab_spalling.to_dict()}
                if self.slab_spalling is not None
                else {}
            ),
            "path": _path_dict(self.path),
            "path_cold": _path_dict(self.cold),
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

    def _path_lines(self) -> list[str]:
        """The gas's path, port to exit flue, as the report's section."""
        p, cold = self.path, self.cold
        rows = [
            f"| {leg.name} | "
            + (f"{leg.area / IN**2:.0f} in² | {leg.velocity:.2f} m/s" if leg.area else "| ")
            + f" | {leg.buoyancy:+.1f} | {leg.loss:.2f} |"
            for leg in p.legs
        ]
        if p.surplus >= 0:
            balance = (
                f"its lift is {p.surplus:.1f} Pa ({p.surplus / IN_WC:.3f} in w.c.) more than "
                "the path loses at this flow; the damper takes that up."
            )
        else:
            balance = (
                f"its lift is {-p.surplus:.1f} Pa ({-p.surplus / IN_WC:.3f} in w.c.) less than "
                f"the path loses at this flow. On its own draft the kiln carries {p.carried:.0%} "
                "of full fire's gases; the rest must be pushed by the burners' jets, and the "
                "chamber stands above the room's pressure at the floor."
            )
        return [
            f"## The gas's path at {fahrenheit(p.chamber):.0f} °F, burners full on, damper off",
            "",
            f"{p.fuel * 3600:.2f} kg of gas and {p.air * 3600:.0f} kg of air an hour, "
            f"{p.gas * 3600:.0f} kg of products. Lift and loss are in pascals (249 Pa is 1 in "
            "w.c.).",
            "",
            "| Piece of the path | Flow area | Velocity | Lift | Loss |",
            "|---|---|---|---|---|",
            *rows,
            "",
            f"- **The chamber as its own chimney:** {balance}",
            f"- **Air the draft draws:** with the damper off and the gas at full fire, "
            f"{p.open_air_ratio:.2f} times the air the gas needs; the design burns at "
            f"{p.air_ratio:g}.",
            f"- **Early in a firing**, the gases {COLD_START:.0f} °C above the room: the draft "
            f"carries {cold.carried:.0%} of full fire and draws {cold.open_air_ratio:.2f} times "
            "the air the gas needs. A kiln is turned up as it heats.",
            f"- **Time in the chamber:** {p.residence:.1f} s, the chamber taken empty.",
            f"- **Flame:** {fahrenheit(p.flame_temperature):.0f} °F at its hottest (adiabatic), "
            f"{fahrenheit(p.flame_temperature) - fahrenheit(p.chamber):.0f} °F above the chamber.",
            f"- **Heat to the ware round the setting:** the gas moves at "
            f"{p.clearance_velocity:.2f} m/s and gives {p.convection:.1f} W/(m²·K) by "
            f"convection; its own radiation (emissivity {p.gas_emissivity:.2f}) gives "
            f"{p.radiation:.0f}.",
            "",
            "All the air is taken to come in cold through the burner ports with nothing pushing "
            "it. The burners' jets and the primary air they carry help; the burners' bodies in "
            "the ports' mouths, the ware's resistance and the gases' cooling hinder. None of "
            "the four is worked.",
            "",
        ]

    def markdown(self) -> str:
        loss, flame, b = self.loss, self.flame, self.burners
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
            "## The flame",
            "",
            f"- {flame.gross / BTU_HR:,.0f} BTU/hr ({flame.gross / 1000:.1f} kW) of "
            f"{flame.products.fuel.name}, {flame.fuel_rate * 3600:.2f} kg an hour, at "
            f"{flame.products.air_ratio:g} times the air it needs.",
            f"- {b.count} {b.model} burners at {b.each / BTU_HR:,.0f} BTU/hr each, "
            f"{pressure_text(b.pressure)} of gas at the burner.",
            f"- With the gases leaving at {fahrenheit(loss.chamber):.0f} °F the kiln keeps "
            f"{flame.available(loss.chamber):.0%} of the fuel's heat, "
            f"{flame.kept(loss.chamber) / 1000:.1f} kW; the rest goes out of the exit flues.",
            "",
            *self._path_lines(),
            "## Fired with the burners full on from cold",
            "",
            f"- {climb_text(self.firing)}",
            f"- {climb_text(self.empty)}",
            "",
            "The load is taken at the chamber's temperature throughout, and the chamber as well "
            "stirred: the gases leave at its temperature. Full on from cold is a measure of what "
            "the burners can do, not a firing schedule.",
            "",
            "## The steel frame",
            "",
            "| Members | Section | Count | Length in all | Weight |",
            "|---|---|---|---|---|",
            *(
                f"| {role} | {section} | {count} | {length / 0.3048:.1f} ft | "
                f"{kilograms / LB:.0f} lb |"
                for role, section, count, length, kilograms in self._steel_rows()
            ),
            f"| total | | {len(self.frame)} | "
            f"{sum(m.length for m in self.frame) / 0.3048:.1f} ft | "
            f"{steel_weight(self.frame) / LB:.0f} lb |",
            "",
            *_steel_notes(self.geometry),
            "",
            *(
                (
                    "### Arch thrust & shop cut list",
                    "",
                    self.frame_check.markdown(),
                    "",
                    cut_list_markdown(self.frame),
                    "",
                )
                if self.frame_check is not None
                else ("### Shop cut list", "", cut_list_markdown(self.frame), "")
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


def _steel_notes(g: Geometry) -> list[str]:
    """What the steel's table is and is not, under it."""
    unsized = (
        "No member is sized here for this kiln's own loads: the arch's thrust, the brick's "
        "growth and the door's weight are not yet carried to the steel."
    )
    if isinstance(g, BoxGeometry):
        return [
            "The layout is the frame of Olsen's design patent (US Des. 251,248) and the sizes "
            f"his least for a kiln of 5 x 5 x 6 ft (p.174). {unsized} The {len(g.joist_rows)} "
            "joists stand midway between the burner ports, so no port opens over steel; "
            "their number is not printed. The door's brace is weighed along its centre "
            f"line. Drawn but not weighed: {g.hinges} hinges and {g.latches} latches, as "
            f"plain round bar. A latch's {g.latch_sleeve / IN:.3g} in sleeve is longer than "
            f"the post's {g.corner.leg / IN:.3g} in leg it is welded to, so it and its rod "
            f"pass the kiln's corner by {g.latch_proud / IN:.3g} in. Not modelled: the sheet "
            "metal, the damper's guide, the gas train.",
        ]
    return [
        "The layout is Olsen's Fig. 6-69 and the sizes his least for a kiln of 5 x 5 x 6 ft "
        f"(p.174). {unsized} Not modelled: the door's frame, hinges and locks, the floor "
        "joists, the car.",
    ]


def _path_dict(path: UpdraftPath) -> dict[str, Any]:
    return {
        "chamber_K": path.chamber,
        "fuel_kg_per_s": path.fuel,
        "air_kg_per_s": path.air,
        "draft_left_over_Pa": path.surplus,
        "air_ratio_drawn_damper_off": path.open_air_ratio,
        "share_of_full_fire_carried": path.carried,
        "residence_s": path.residence,
        "flame_K": path.flame_temperature,
        "clearance_velocity_m_per_s": path.clearance_velocity,
        "convection_W_per_m2K": path.convection,
        "gas_emissivity": path.gas_emissivity,
        "gas_radiation_W_per_m2K": path.radiation,
        "legs": [asdict(leg) for leg in path.legs],
    }


def pressure_text(pascals: float) -> str:
    """A gas pressure as it is read on a gauge: inches of water below 1 psi, psi above."""
    if pascals < PSI:
        return f"{pascals / IN_WC:.1f} in w.c."
    return f"{pascals / PSI:.1f} psi"


def heat_check(name: str, printed: float, model: float, unit: str, note: str) -> Check:
    off = (model - printed) / printed
    verdict = "agrees" if abs(off) <= HEAT_TOLERANCE else "differs"
    return Check(
        name, f"{printed:,.4g} {unit}", f"{model:,.4g} {unit}", verdict, f"{off:+.0%}. {note}"
    )


def wall_checks(kiln: UpdraftKiln, sample: WallSample) -> list[Check]:
    """The wall's build-up against the table that prints it."""
    printed = kiln.printed
    room = kiln.site.ambient.kelvin()
    at = f"at a {fahrenheit(sample.hot_face):.0f} °F hot face"
    basis = (
        "A flat wall in still air at the site's temperature; the table prints no room "
        f"temperature and no method. Agreement is within {HEAT_TOLERANCE:.0%}."
    )
    out: list[Check] = []
    if printed.wall_loss is not None:
        loss = si(printed.wall_loss.quantity("[power] / [length] ** 2"), "W/m**2")
        out.append(
            heat_check(
                f"Wall's heat loss {at}",
                loss / BTU_FT2_HR,
                sample.loss / BTU_FT2_HR,
                "BTU/ft²·h",
                basis + f" The model's wall is {kiln.chamber.material.text()} backed by "
                f"{kiln.chamber.backup_material.text()}, each on its maker's current sheet "
                "(kiln-reference.md §5 sets the table's bricks beside theirs).",
            )
        )
    if printed.wall_cold_face is not None:
        cold = printed.wall_cold_face.kelvin()
        off = (sample.cold_face - cold) / (cold - room)
        out.append(
            Check(
                f"Wall's cold face {at}",
                f"{fahrenheit(cold):.0f} °F",
                f"{fahrenheit(sample.cold_face):.0f} °F",
                "agrees" if abs(off) <= HEAT_TOLERANCE else "differs",
                f"{off:+.0%} of its rise over the room. {basis}",
            )
        )
    if printed.wall_storage is not None:
        stored = si(printed.wall_storage.quantity("[energy] / [length] ** 2"), "J/m**2")
        out.append(
            heat_check(
                f"Wall's stored heat {at}",
                stored / BTU_FT2,
                sample.stored / BTU_FT2,
                "BTU/ft²",
                basis + " Counted above the room's temperature, on one vendor's specific heat "
                "for a 26-class brick, taken the same at every temperature.",
            )
        )
    return out


def flue_rule(g: Geometry) -> Check:
    """The exit flues against the burner ports (Olsen p.174)."""
    name = "Exit flues against the burner ports"
    over = (g.flue_area / g.port_area - 1) * 100
    stacking = round(g.setting_volume / FT3)
    areas = (
        f"{g.flue_area / IN**2:.0f} sq in of exit over {g.port_area / IN**2:.1f} sq in of ports."
    )
    if SMALL_STACKING < stacking < LARGE_STACKING:
        return Check(
            name,
            "no rule printed",
            f"{over:.3g} % larger",
            "note",
            "Olsen sets the exit flue equal to the inlet or slightly under up to 40 cu ft of "
            "stacking, and about 20 % larger from 50 (pp.173-174); between them he gives no "
            f"rule. {areas}",
        )
    large = stacking >= LARGE_STACKING
    band = FLUE_OVER_INLET if large else FLUE_UNDER_INLET
    said = (
        "From 50 cu ft of stacking up the exit flue is about 20 % larger than the inlet; the "
        "100 cu ft kit's is 120 to 140 sq in over 100"
        if large
        else "Up to 40 cu ft of stacking the exit flue equals the inlet or is slightly under: "
        "the 24 cu ft kit's is 45 sq in under 50"
    )
    return within_check(name, *band, over, "% larger", f"{said} (Olsen p.174). {areas}")


def _brick_limits(kiln: UpdraftKiln, loss: SteadyLoss) -> list[Check]:
    """Each brick against the hottest it gets: the chamber's temperature for a hot face, the
    temperature between the layers for what backs it."""
    rating = loss.chamber
    hot_faces: tuple[tuple[str, Value, float, str], ...] = (
        ("walls", kiln.chamber.material, rating, "The hot face is at the chamber's temperature."),
        ("arch", kiln.arch.material, rating, "The hot face is at the chamber's temperature."),
        ("floor", kiln.floor.material, rating, "The hot face is at the chamber's temperature."),
        ("door", kiln.door.material, rating, "The hot face is at the chamber's temperature."),
    )
    between = "Its hot side is the joint with the brick in front, the chamber held at its rating."
    backups: tuple[tuple[str, Value, float, str], ...] = (
        (
            "walls' backup",
            kiln.chamber.backup_material,
            max(loss.parts[name].interfaces[0] for name in ("side walls", "back wall")),
            between,
        ),
        ("arch's backup", kiln.arch.backup_material, loss.parts["arch"].interfaces[0], between),
        ("floor's backup", kiln.floor.backup_material, loss.parts["floor"].interfaces[0], between),
    )
    out: list[Check] = []
    for part, value, hottest, note in (*hot_faces, *backups):
        limit = library.material(value.text()).max_service_temperature
        if limit is not None:
            limit_k = si(limit, "K")
            out.append(
                Check(
                    f"Brick limit, {part}",
                    f"at {fahrenheit(hottest):.0f} °F",
                    f"{value.text()} to {fahrenheit(limit_k):.0f} °F",
                    "agrees" if limit_k >= hottest - 1e-6 else "differs",
                    note,
                )
            )
    return out


def door_rules(g: BoxGeometry) -> list[Check]:
    """A hinged door against what Olsen prints of his kits' doors (pp.175-176, Fig. 6-70)."""
    lap, seal = g.door_lap / IN, g.seal_distance / IN
    wide = 2 * (g.door_edge + g.door_frame.thickness) / IN
    tall = (g.front_top - g.sill_gap) / IN
    enough = g.hinges >= HINGES[0] and g.hinge_length / IN >= HINGES[1] - 1e-9
    return [
        within_check(
            "Door's lap on the walls' ends",
            *DOOR_LAP,
            lap,
            "in",
            "Olsen's two plans of a proper door frame lap the door 4½ to 6 in and 8 to 9 in "
            f"over the wall's end (Fig. 6-70). Here the wall's hot face is {g.wall / IN:.3g} "
            f"in; the backup brick beside the door, the {g.side_gap / IN:.3g} in the door "
            "needs to swing and its frame's steel take the rest.",
        ),
        Check(
            "Hot face to the door frame's steel",
            f"{SEAL_DISTANCE:g} in",
            f"{seal:.3g} in",
            "agrees" if seal >= SEAL_DISTANCE - 1e-9 else "differs",
            "Olsen: his kits' door bracing has a 12 in seal distance between the hot face and "
            "the metal of the door frame; frames 2½ in away burned and warped (p.175). "
            f"Measured here along the joint: {lap:.3g} in across the wall's end to the door's "
            f"edge, then forward along that edge to the frame's {g.door_frame.leg / IN:.3g} in "
            "leg. How he measures it isn't said. This is how far the metal is from the heat, "
            f"not a seal: the {g.side_gap / IN:.3g} in beside the door and the "
            f"{g.sill_gap / IN:.3g} in under and over it are open joints in this model.",
        ),
        Check(
            "Door hinges",
            f"at least {HINGES[0]} of {HINGES[1]:g} in, for a door {HINGE_DOOR:g} in each way",
            f"{g.hinges} of {g.hinge_length / IN:.3g} in, for a door {wide:.3g} in wide and "
            f"{tall:.3g} in tall",
            "agrees" if enough else "differs",
            "Olsen p.175, post-and-sleeve hinges (Fig. 6-73). He gives no rule for a larger "
            "door, and the door's weight is not yet carried to its hinges: this holds the "
            "count and the length to his least, no more.",
        ),
    ]


def _frame_rules(g: Geometry, loss: SteadyLoss, frame_check: FrameCheckResult) -> list[Check]:
    """The frame against the sizes Olsen prints, and the steel under the floor against the
    heat he warns of."""
    used = {m.role: m.section for m in all_steel(g) if isinstance(m.section, Angle)}
    out = [
        Check(
            f"Frame angle, {role}",
            f"no smaller than {least}",
            f"{used[role].name}, {used[role].weight / LB_PER_FT:.2f} lb/ft",
            "agrees" if used[role].at_least(angle(least)) else "differs",
            "Olsen's size for an updraft 5 × 5 × 6 ft outside, 'larger (stronger), but not "
            f"smaller' (p.174). This kiln is {g.outside_width / IN / 12:.1f} × "
            f"{(g.back - g.front) / IN / 12:.1f} ft in plan; he says larger kilns may need "
            "thicker. Not sized for this kiln's loads.",
        )
        for role, least in OLSEN_FRAME.items()
        if role in used
    ]
    if g.frame_width > 60 * IN + 1e-6:
        ok = frame_check.status == "pass"
        out.append(
            Check(
                "Frame sizing above Olsen's 5 ft kit (p.174)",
                "buckstay & tie capacity under 12,000 psi hot-binding limit (larger kilns > 5 ft)",
                f"corner {g.corner.name}: {frame_check.buckstay_utilization:.0%} utilization "
                f"({frame_check.buckstay_stress_pa / PSI:,.0f} psi)",
                "agrees" if ok else "differs",
                f"Outside width {g.frame_width / IN:.1f} in exceeds Olsen's 60 in kit baseline "
                "(p.174 note to check thicker steel); checked with Heyman arch thrust.",
            )
        )
    under = loss.parts["floor"].surface
    out.append(
        Check(
            "Steel under the floor",
            f"below {fahrenheit(STEEL_UNDER_FLOOR):.0f} °F",
            f"the floor's underside at {fahrenheit(under):.0f} °F, the chamber at its rating",
            "agrees" if under < STEEL_UNDER_FLOOR else "differs",
            "Floor joists deflect and lose strength above 400 °F (Olsen p.239). The brick's "
            "underside in still air; what the burners and any pilot add under the kiln isn't "
            "worked.",
        )
    )
    return out


def brick_weight(solid: UpdraftSolid) -> float:
    """The brick in the solid (kg): every part but the steel, the burners and the damper slab,
    each at its maker's density. No mortar, no cutting waste and no spares."""
    total = 0.0
    for part in solid.parts:
        if part.kind not in NOT_BRICK:
            density = parse_quantity(
                library.material(part.material).density, "[mass] / [length] ** 3"
            )
            total += part.solid.volume / 1000**3 * si(density, "kg/m**3")
    return total


def about_check(name: str, printed: float, model: float, unit: str, note: str) -> Check:
    """A figure its maker prints as "approx.": agrees within 10 %."""
    off = (model - printed) / printed
    verdict = "agrees" if abs(off) <= ABOUT_TOLERANCE else "differs"
    return Check(
        name, f"about {printed:,.0f} {unit}", f"{model:,.0f} {unit}", verdict, f"{off:+.0%}. {note}"
    )


def kit_checks(kiln: UpdraftKiln, solid: UpdraftSolid, input_w: float) -> list[Check]:
    """The kiln against what its maker prints of the kit as sold: the outside, the shelves'
    layout, the gas and the shipping weights."""
    g, printed = solid.geometry, kiln.printed
    box = isinstance(g, BoxGeometry)
    sizes: tuple[tuple[str, Value | None, float, str], ...] = (
        (
            "Outside width",
            printed.outside_width,
            g.frame_width,
            f"Over the posts' steel; the brick is {g.outside_width / IN:.4g} in. Over "
            f"everything it is {g.overall_width / IN:.4g} in: "
            + (
                "the skewback braces' level legs stand outside the posts, and the latches "
                "pass the right corner."
                if box
                else "the skewback braces' level legs stand outside the posts."
            ),
        ),
        (
            "Outside, front to back",
            printed.outside_depth,
            g.frame_depth,
            (
                "Over the posts' steel; the closed door's steel is flush with the front posts'. "
                if box
                else "Over the posts' steel, the door closed: the front right post stands on "
                "the door's extension. "
            )
            + f"The brick without the door is {(g.back - g.face) / IN:.4g} in. Over everything "
            f"it is {g.overall_depth / IN:.4g} in: "
            + (
                "the back's upper members' level legs stand behind the posts, the door "
                "brace's leg and the hinges and latches in front."
                if box
                else "the back top tie's level leg stands behind the posts."
            ),
        ),
        (
            "Outside height",
            printed.outside_height,
            g.frame_height,
            f"The ground to the frame's top. The floor's underside is {g.stand / IN:.4g} in up "
            f"and the arch's outside at the crown {(g.top - g.ground) / IN:.4g} in; the damper "
            f"slab lies {g.damper / IN:.3g} in over that.",
        ),
        (
            "Setting's width",
            printed.setting_width,
            g.setting_width,
            "The shelves abreast." if box else "The shelves abreast, against the car's width.",
        ),
        (
            "Setting's depth",
            printed.setting_depth,
            g.setting_depth,
            "The shelves deep.",
        ),
    )
    out = [
        size_check(name, value.metres() / IN, model / IN, "in", note)
        for name, value, model, note in sizes
        if value is not None
    ]
    if printed.gas_input is not None:
        asked = si(printed.gas_input.quantity("[power]"), "Btu/hr")
        off = (input_w / BTU_HR - asked) / asked
        out.append(
            Check(
                "Gas at full fire",
                f"{asked:,.0f} BTU/hr",
                f"{input_w / BTU_HR:,.0f} BTU/hr",
                "agrees" if abs(off) <= SIZE_TOLERANCE else "differs",
                f"{off:+.1%}. "
                + (
                    "The model's is every burner at its published rating."
                    if kiln.burners.firing_rate is None
                    else "The model's is the design's firing rate over the chamber."
                ),
            )
        )
    if printed.brick_weight is not None:
        out.append(
            about_check(
                "Insulating brick",
                si(printed.brick_weight.quantity("[mass]"), "lb"),
                brick_weight(solid) / LB,
                "lb",
                "The model's brick at its makers' densities, with no mortar, waste or spares; "
                "the maker's is a shipping weight.",
            )
        )
    if printed.steel_weight is not None:
        steel = steel_weight(all_steel(g)) / LB
        out.append(
            about_check(
                "Frame, burners and the rest",
                si(printed.steel_weight.quantity("[mass]"), "lb"),
                steel,
                "lb",
                "The model's is the angle of the frame, the joists and the door's frame. Not "
                "weighed: the burners and manifolds, the hinges and latches, the sheet metal, "
                "the damper guide and the gas train. The maker's figure is for the car kiln, "
                "with its cart and tracks."
                if box
                else "The model's is the frame's angle alone. Not weighed, because not "
                "modelled: the burners and manifolds, the door's frame, the car and its "
                "tracks, the floor joists, the sheet metal, the damper guide and the gas train.",
            )
        )
    return out


def report(kiln: UpdraftKiln, solid: UpdraftSolid) -> UpdraftReport:
    g = solid.geometry
    box = isinstance(g, BoxGeometry)
    printed = kiln.printed
    checks: list[Check] = []
    if printed.exit_flue_area is not None:
        checks.append(
            size_check(
                "Exit flues",
                si(printed.exit_flue_area.quantity("[length] ** 2"), "in**2"),
                g.flue_area / IN**2,
                "sq in",
                f"{g.flues} flues through the arch's key-brick row.",
            )
        )
    if printed.stacking is not None:
        checks.append(
            size_check(
                "Stacking space",
                si(printed.stacking.quantity("[length] ** 3"), "ft**3"),
                g.setting_volume / FT3,
                "cu ft",
                (
                    "The setting on the floor, its top corners under the arch. "
                    if box
                    else "The setting on the car, as high as passes under the door arch's "
                    "springing. "
                )
                + f"The whole chamber holds {g.chamber_volume / FT3:.1f}.",
            )
        )
    sample = None
    if printed.wall_hot_face is not None:
        sample = updraft_heat.wall_sample(kiln, printed.wall_hot_face.kelvin())
        checks += wall_checks(kiln, sample)
    rating = kiln.rating.temperature.kelvin()
    loss = updraft_heat.steady_loss(kiln, rating)
    flame = updraft_heat.flame(kiln)
    burners = updraft_heat.burners(kiln)
    checks += kit_checks(kiln, solid, flame.gross)
    firing = updraft_heat.fire(kiln)
    empty = updraft_heat.fire(kiln, loaded=False)
    path = gas_path(kiln, rating)
    cold = gas_path(kiln, kiln.site.ambient.kelvin() + COLD_START)
    kept = flame.kept(rating)
    beside = (g.width - g.setting_width) / 2 / IN
    ends = (g.depth - g.setting_depth) / 2 / IN
    arch_dens = si(
        parse_quantity(library.material(kiln.arch.material.text()).density, "[density]"),
        "kg/m**3",
    )
    backup_dens = si(
        parse_quantity(library.material(kiln.arch.backup_material.text()).density, "[density]"),
        "kg/m**3",
    )
    frame_check = check_buckstay_frame(
        ArchThrustInput(
            span_m=g.width,
            rise_m=g.rise,
            thickness_m=g.arch,
            density_kg_m3=arch_dens,
            arch_length_m=g.depth,
            spring_height_m=g.height - g.bottom,
            buckstay_span_m=g.frame_height,
            buckstay_section=g.corner,
            buckstay_count_per_side=2,
            overburden_thickness_m=g.arch_backup,
            overburden_density_kg_m3=backup_dens,
        )
    )
    door_check: DoorCheckResult
    if isinstance(g, BoxGeometry):
        door_check = check_hinged_door(
            HingedDoorSpec(
                door_width_m=2.0 * g.door_edge,
                door_height_m=g.door_top - g.door_bottom,
                door_thickness_m=g.door,
                door_material=kiln.door.material.text(),
                frame_section=g.door_frame,
                hinge_count=g.hinges,
                hinge_length_m=g.hinge_length,
                latch_count=g.latches,
                seal_distance_m=g.seal_distance,
                header_section=g.top_tie,
            )
        )
    else:
        door_check = check_bricked_door(
            BrickedDoorSpec(
                opening_width_m=g.opening,
                opening_height_m=g.opening_height,
                door_thickness_m=g.door,
                door_material=kiln.door.material.text(),
                course_orientation="stretcher",
            )
        )
    rules = [
        within_check(
            "Burner input for the chamber's size",
            *RULE_1,
            flame.gross / BTU_HR / (g.chamber_volume / FT3),
            "BTU/cu ft/hr",
            f"{RULE_1_REFERENCE}. "
            + (
                "Full fire here is every burner at its published rating, "
                if kiln.burners.firing_rate is None
                else "Full fire here is the design's firing rate, "
            )
            + f"{flame.gross / BTU_HR:,.0f} BTU/hr over the chamber's "
            f"{g.chamber_volume / FT3:.0f} cu ft.",
        ),
        Check(
            "Burners against their ratings",
            f"{burners.model}: up to {burners.most / BTU_HR:,.0f} BTU/hr each at "
            f"{pressure_text(burners.most_pressure)}",
            f"{burners.count} burners at {burners.each / BTU_HR:,.0f} BTU/hr each, "
            f"{pressure_text(burners.pressure)} of gas",
            # A burner asked for more is refused before a report is made
            "agrees",
            f"The most is read from {burners.basis}. How far down it turns isn't checked.",
        ),
        flue_rule(g),
        within_check(
            "Burner ports apart",
            *PORT_SPACING,
            g.port_pitch / IN,
            "in",
            "Side-channel burners, centre to centre (Olsen p.171, Fig. 6-63).",
        ),
        within_check(
            "End ports from the corners",
            *PORT_FROM_CORNER,
            g.from_end / IN,
            "in",
            "To the port's centre (Olsen p.171).",
        ),
        Check(
            "Combustion space beside the setting",
            f"at least {COMBUSTION_SPACE:g} in",
            f"{beside:.3g} in",
            "agrees" if beside >= COMBUSTION_SPACE - 1e-9 else "differs",
            "For 2½ to 3 in burner tips; up to 9 in for burner blocks (Olsen p.171).",
        ),
        within_check(
            "Circulation space at the setting's ends",
            *CIRCULATION_SPACE,
            ends,
            "in",
            "What a side-channel updraft leaves at its back wall, and space is left in front of "
            "the shelves too (Olsen p.171, Fig. 6-63). The setting is taken midway in the "
            "chamber's depth, so the same at each end.",
        ),
        Check(
            "Holds its rated temperature",
            f"{fahrenheit(rating):.0f} °F on {flame.gross / BTU_HR:,.0f} BTU/hr",
            f"keeps {kept / 1000:.1f} kW there, loses {loss.total / 1000:.1f} kW",
            "agrees" if kept > loss.total else "differs",
            f"{(kept - loss.total) / 1000:.1f} kW is left to heat ware and brick.",
        ),
        cone_check(
            kiln.rating.cone.text(),
            firing,
            empty,
            "No firing time is printed for this kiln to compare with.",
        ),
        Check(
            "Draft carries the gases away",
            "the chamber's lift at least the path's losses, burners full on, damper off",
            f"{path.surplus:+.1f} Pa at {fahrenheit(rating):.0f} °F: the draft carries "
            f"{path.carried:.0%} of full fire and draws {path.open_air_ratio:.2f} times the air "
            "the gas needs",
            "agrees" if path.surplus >= 0 else "differs",
            "Olsen's own test (p.173): with the damper backed off the kiln should go oxidising "
            "at once; flame at the exit flues with the damper full open means too much gas, or "
            "too small a flue. The burners' push and the ware's resistance are left out.",
        ),
        *_brick_limits(kiln, loss),
        *_frame_rules(g, loss, frame_check),
        *(door_rules(g) if isinstance(g, BoxGeometry) else ()),
    ]
    slab_spalling = (
        evaluate_slab_spalling(loss.parts["floor"].surface - 273.15, is_concrete_slab=True)
        if "floor" in loss.parts
        else None
    )
    return UpdraftReport(
        kiln,
        g,
        tuple(checks),
        tuple(rules),
        loss,
        sample,
        flame,
        burners,
        path,
        cold,
        firing,
        empty,
        all_steel(g),
        frame_check,
        door_check,
        check_plumbing(
            spec_from_config(
                kiln.plumbing,
                default_topology="venturi",
                fuel=kiln.burners.fuel.text(),
                burner_count=burners.count
                + (
                    kiln.burners.center_burners.count()
                    if kiln.burners.center_burners is not None
                    else 0
                ),
                total_btu_hr=flame.gross / BTU_HR,
                default_pressure_in_wc=burners.pressure / IN_WC,
                ambient_f=fahrenheit(kiln.site.ambient.kelvin()),
                air_ratio=kiln.burners.air_ratio.number(),
            )
        ),
        slab_spalling=slab_spalling,
    )


def heat_chart(kiln: UpdraftKiln, result: UpdraftReport) -> Figure:
    """The loss against chamber temperature beside what the flame leaves in the kiln, and the
    firing's climb."""
    return chart(
        lambda t: updraft_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        result.flame.kept,
        "what the flame leaves in the kiln",
    )
