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
from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry, BoxSolid
from kilndesigner.resolved.box_gas_heat import Flame
from kilndesigner.resolved.firing import Firing, SteadyLoss
from kilndesigner.resolved.gas_path import GasPath, gas_path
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

BTU_HR = 0.29307107  # W
IN_WC = 249.0889  # Pa
COLD_START = 100.0  # K above the room: the gases early in a firing, when the draft is weakest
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

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        rating = self.loss.chamber
        return {
            "name": self.kiln.name,
            "geometry": {
                "outside_width_m": g.outside_width,
                "outside_depth_m": g.outside_depth,
                "crown_m": g.crown,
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
                "most_air_ratio": self.path.most_air_ratio,
                "front_share": self.path.front_share,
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
            f"- **Draft:** {p.surplus:.1f} Pa ({p.surplus / IN_WC:.3f} in w.c.) is left over at "
            "this flow, for the damper to take up. Wide open, the chimney would draw "
            f"{p.most_air_ratio:.1f} times the air the gas needs.",
            f"- **Split:** {p.front_share:.0%} of the gas leaves by the front floor gap, "
            f"{1 - p.front_share:.0%} by the back.",
            f"- **Time in the chamber:** {p.residence:.1f} s, the chamber taken empty.",
            f"- **Flame:** {fahrenheit(p.flame_temperature):.0f} °F at its hottest (adiabatic), "
            f"{fahrenheit(p.flame_temperature) - fahrenheit(p.chamber):.0f} °F above the chamber.",
            f"- **Heat to the ware round the setting:** the gas moves at "
            f"{p.clearance_velocity:.2f} m/s and gives {p.convection:.1f} W/(m²·K) by "
            f"convection; its own radiation (emissivity {p.gas_emissivity:.2f}) gives "
            f"{p.radiation:.0f}. The ware is heated by radiation, from the gas and from the "
            "walls it has heated, far more than by the gas's touch.",
            "",
            "The gases are taken at the chamber's temperature to the chimney's top, and the "
            "ware's own resistance to the flow is left out: the real draft is weaker than this.",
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
        checks.append(
            size_check(
                "Outside width",
                printed.outside_width.metres() / IN,
                solid.compound.bounding_box().size.X / 1000 / IN,
                "in",
                "The chamber's width and two walls, measured on the solid.",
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
                (g.depth + g.door) / IN,
                "in",
                "The figure doesn't say what this dimension spans; it is taken as the chamber's "
                "depth and the door's thickness.",
            )
        )
    rating = kiln.rating.temperature.kelvin()
    loss = box_gas_heat.steady_loss(kiln, rating)
    flame = box_gas_heat.flame(kiln)
    firing = box_gas_heat.fire(kiln)
    empty = box_gas_heat.fire(kiln, loaded=False)
    cone = kiln.rating.cone.text()
    kept = flame.kept(rating)
    rules = [
        within_check(
            "Burner input for the chamber's size",
            *RULE_1,
            flame.gross / BTU_HR / (g.chamber_volume / FT3),
            "BTU/cu ft/hr",
            f"{RULE_1_REFERENCE}. The input is itself a choice made by this rule.",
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
    cold = gas_path(kiln, kiln.site.ambient.kelvin() + COLD_START)
    rules.append(
        Check(
            "Chimney draws the burners' air",
            f"{path.air_ratio:g} times the air the gas needs, burners full on",
            f"draws up to {path.most_air_ratio:.1f} times at {fahrenheit(rating):.0f} °F, "
            f"{cold.most_air_ratio:.1f} times with the gases only {COLD_START:.0f} °C above "
            "the room",
            "agrees"
            if min(path.most_air_ratio, cold.most_air_ratio) >= path.air_ratio
            else "differs",
            "Venturi burners have no fan. The gases are taken uncooled to the chimney's top "
            "and the ware's resistance is left out, so this is the most the draft could do.",
        )
    )
    for part, value in (
        ("walls", kiln.chamber.material),
        ("arch", kiln.arch.material),
        ("door", kiln.door.material),
        ("hearth", kiln.hearth.material),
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
    return BoxReport(kiln, g, tuple(checks), tuple(rules), loss, flame, path, firing, empty)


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
