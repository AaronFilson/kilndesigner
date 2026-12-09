"""A groundhog's report: the kiln set against Olsen's rules for the type, and its heat.

Nothing is printed of David Meaders's finished kiln to check a model against: every size the
figure prints is one of the model's own. So the first table is short, and the second carries
the work: the type's ranges (pp.111-112), the flue rule for natural draft (p.78), the
firebox against the chimney (p.77), the vault's least thickness, and the kiln against its own
rating. A check never passes by leaving something out.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import groundhog_heat
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.groundhog import GroundhogKiln, HogGeometry, HogSolid
from kilndesigner.resolved.groundhog_heat import HogPath
from kilndesigner.resolved.report import (
    FT3,
    IN,
    LB,
    Check,
    chart,
    cone_check,
    fahrenheit,
    firing_dict,
    within_check,
)
from kilndesigner.resolved.stoked import OPEN_STEP, STEP_SECONDS, Stoke, StokedFiring, opening
from kilndesigner.units import parse_quantity, si

FT = 0.3048
# The air ratios the fire at the rating is shown at: hard reduction, reducing, neutral, clear
AIR_RATIOS = (0.8, 0.9, 1.0, 1.2)
IN_WC = 249.0889  # Pa
CORD = 3.6245563638  # m³: 128 cu ft of stacked wood
# Olsen pp.111-112, Fig. 4-85, "Basic groundhog dimensions" (kiln-reference.md, Groundhog kilns)
HEIGHT = (29.0, 48.0)  # in, the chamber's
WIDTH = (5.0, 10.0)  # ft: the drawing's 5 to 10; the text says 7 to 10
LENGTH = (12.0, 24.0)  # ft
RISE = (12.0, 15.0)  # in, from a shallow firebox up to the ware floor
CHIMNEY_HEIGHT = (5.0, 10.0)  # ft, the text's (p.112); the drawing's is 5 to 12
CHIMNEY_INSIDE = (9.0, 30.0)  # in
FIREBOX_SHARE = 1 / 3  # of the plan, with a shallow firebox (p.112)
# Olsen pp.76-77: a wood grate 10 times the chimney's section, "now about 7 to 1"; groundhogs
# run about 4 to 1 (Fig. 3-10). A firebox floor with no grate is counted as he counts a grate
GRATE_TO_CHIMNEY = (4.0, 10.0)
# Olsen p.78, natural draft: total inlet flue area = exit flue area = chimney cross-section.
# His own example enters a 162 sq in chimney through 121½ sq in, three quarters of it
FLUES_EQUAL = 0.25
# A half-circle of voussoirs stands on itself down to a ring 0.1075 of its centre line's
# radius thick, and no thinner (Couplet and Heyman; engine-v2-negative-cases.md §1)
LEAST_RING = 0.1075
# A cord of air-dried wood, by species: 2,000 to 4,200 lb (wood-fuel.md §1, USU Table 1)
CORD_LB = (2000.0, 4200.0)


def _climb(kiln: GroundhogKiln) -> str:
    """The design's rate of climb, as a potter says it."""
    return f"{groundhog_heat.pace(kiln) * 3600:g} °C an hour"


def _fired(air_ratio: float) -> str:
    """What potters call a fire at an air ratio."""
    if air_ratio < 0.85:
        return "hard reduction"
    if air_ratio < 0.99:
        return "reducing"
    return "neutral" if air_ratio < 1.05 else "clear"


@dataclass(frozen=True)
class HogReport:
    kiln: GroundhogKiln
    geometry: HogGeometry
    checks: tuple[Check, ...]  # against what the source prints of the finished kiln
    rules: tuple[Check, ...]  # against published rules, and the kiln against its own rating
    loss: SteadyLoss
    path: HogPath  # at the rated temperature, fired as the design fires there
    airs: tuple[HogPath, ...]  # at the rated temperature, at each of several air ratios
    firing: StokedFiring  # flat out, with the load
    empty: StokedFiring  # flat out, empty
    paced: StokedFiring  # at the design's rate of climb, with the load
    opened: StokedFiring  # the same climb held by the wood alone while the fire is clear

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        return {
            "name": self.kiln.name,
            "geometry": {
                "outside_width_m": g.outside_width,
                "overall_width_m": g.overall_width,
                "overall_depth_m": g.overall_depth,
                "overall_height_m": g.overall_height,
                "chamber_volume_m3": g.chamber_volume,
                "firebox_volume_m3": g.firebox_volume,
                "setting_volume_m3": g.setting_volume,
                "setting_pieces": g.setting_pieces,
                "setting_open_share": g.setting_open,
                "setting_faces_m2": g.setting_faces,
                "inlet_area_m2": g.inlet_area,
                "exit_flue_area_m2": g.exit_area,
                "chimney_area_m2": g.chimney_area,
                "firebox_floor_area_m2": g.firebox_floor_area,
            },
            "checks": [asdict(c) for c in self.checks],
            "rules": [asdict(c) for c in self.rules],
            "steady_loss": {
                "chamber_K": self.loss.chamber,
                "total_W": self.loss.total,
                "parts_W": {k: v.heat_flow for k, v in self.loss.parts.items()},
                "outside_face_K": {k: v.surface for k, v in self.loss.parts.items()},
            },
            "path": _path_dict(self.path),
            "by_air_ratio": [_path_dict(p, legs=False) for p in self.airs],
            "firing": _firing_dict(self.firing),
            "firing_empty": _firing_dict(self.empty),
            "firing_paced": _firing_dict(self.paced),
            "firing_open": _firing_dict(self.opened),
            "choices": [
                {"path": p, "value": v.value, "why": v.choice} for p, v in self.kiln.choices()
            ],
        }

    def _fire_lines(self) -> list[str]:
        p, loss = self.path, self.loss
        water = 1 / (1 - self.kiln.fire.moisture.number())
        rows = [
            f"| {a.air_ratio:g}, {_fired(a.air_ratio)} | {a.air * 3600:.0f} kg/h | "
            f"{a.fuel * 3600 * water / LB:.0f} lb/h | {a.heat / 1000:.0f} kW | "
            f"{fahrenheit(a.gas_temperature):.0f} °F | {a.kept / 1000:.0f} kW | "
            f"{(a.kept - loss.total) / 1000:+.0f} kW |"
            for a in self.airs
        ]
        best = max(self.airs, key=lambda a: a.kept)
        return [
            f"## The fire at {fahrenheit(p.chamber):.0f} °F",
            "",
            "The chimney sets the most air the kiln can have; the stoker sets the wood, and so "
            "the air ratio. Each row is the kiln held at its rated temperature with the chimney "
            "warmed through and nothing held back, the wood stoked to keep that air ratio. "
            "Wood is as stoked, with its water. The last column is what the fire leaves in the "
            f"kiln over the {loss.total / 1000:.0f} kW the shell loses: what is left to heat "
            "ware and brick.",
            "",
            "| Air ratio | Air drawn | Wood | Fire | Gas over the ware | Kept | Over the loss |",
            "|---|---|---|---|---|---|---|",
            *rows,
            "",
            f"- The kiln does best near a neutral fire: {best.kept / 1000:.0f} kW kept at an "
            f"air ratio of {best.air_ratio:g}. Reducing, the air is short and unburnt gas "
            "leaves with its heat; with spare air, the spare leaves hot.",
            f"- The design reduces at {p.air_ratio:g} here: it burns "
            f"{p.fuel * 3600 * water / LB:.0f} lb of wood an hour and keeps "
            f"{p.kept / p.heat:.0%} of its heat.",
            "- The air ratio is how the kiln is fired, not a limit of the kiln: a stoker who "
            "lets the fire run lean loses heat to the spare air, and closes the inlets or "
            "stokes harder.",
            "",
        ]

    def _setting_lines(self) -> list[str]:
        """How the ware stands in the gas's way: pieces apart, not a block."""
        g = self.geometry
        side, between = (gap / IN for gap in g.setting_gaps)
        area, _ = g.clearance
        ware = si(self.kiln.load.ware.quantity("[mass]"), "kg") / LB
        leg = self.path.leg(groundhog_heat.CLEARANCE)
        return [
            f"- **The setting** is {g.setting_pieces} round pieces {g.setting_piece / IN:g} in "
            f"across, {g.setting_across} side by side in {g.setting_along} rows, each standing "
            f"to {g.setting_under / IN:g} in of the vault: "
            f"{', '.join(f'{h / IN:.1f}' for h in g.setting_heights)} in tall across a row. "
            f"They stand {side:.1f} in apart in a row and {between:.1f} in between rows, with "
            f"{(g.width - g.setting_width) / 2 / IN:g} in clear at each side on the floor and "
            f"{(g.crown - g.setting_height) / IN:.1f} in over the tallest to the crown. "
            f"{g.setting_open:.0%} of the rows' own space is open, and at a row "
            f"{area / g.section_area:.0%} of the chamber's section: the gas goes between the "
            "pieces as well as beside and over them. The pieces show the gas "
            f"{g.setting_faces / FT**2:.0f} sq ft. The load's {ware:.0f} lb is "
            f"{ware / g.setting_pieces:.0f} lb a piece.",
            f"- **The rows' loss**, {leg.loss:.2f} Pa, is every row's as if it stood alone in "
            "the flow; with the rows behind sheltered by the first it is one part in "
            f"{g.setting_along} of that. At its most it is {leg.loss / self.path.lift:.0%} of "
            "the lift, so how the ware is set changes the kiln's air little; what it changes "
            "is where the heat goes, which this model, with one temperature for all the ware, "
            "does not see.",
        ]

    def _path_lines(self) -> list[str]:
        p = self.path
        rows = [
            f"| {leg.name} | "
            + (f"{leg.area / IN**2:.0f} in² | {leg.velocity:.2f} m/s" if leg.area else "| ")
            + f" | {leg.buoyancy:+.1f} | {leg.loss:.2f} |"
            for leg in p.legs
        ]
        return [
            f"## The gas's path at {fahrenheit(p.chamber):.0f} °F",
            "",
            f"Fired at an air ratio of {p.air_ratio:g}, the chimney draws {p.air * 3600:.0f} kg "
            f"of air an hour, which burns {p.fuel * 3600:.1f} kg of oven-dry wood and makes "
            f"{p.gas * 3600:.0f} kg of products. Lift and loss are in pascals (249 Pa is "
            "1 in w.c.).",
            "",
            "| Piece of the path | Flow area | Velocity | Lift | Loss |",
            "|---|---|---|---|---|",
            *rows,
            "",
            f"- **The lift**, {p.lift:.1f} Pa ({p.lift / IN_WC:.3f} in w.c.), is all taken up "
            "by the path's losses at this flow: that is what sets the flow.",
            f"- **The gas** is {fahrenheit(p.gas_temperature):.0f} °F in the chamber, "
            f"{(p.gas_temperature - p.chamber) * 1.8:.0f} °F above the ware it heats. It "
            f"enters the chimney at that, averages {fahrenheit(p.stack):.0f} °F on the way up "
            f"and leaves the top at {fahrenheit(p.top):.0f} °F.",
            f"- **Time over the ware floor:** {p.residence:.1f} s, the chamber taken empty.",
            f"- **Flame:** {fahrenheit(p.flame_temperature):.0f} °F at its hottest (adiabatic).",
            f"- **Heat to the ware and brick:** the gas moves at {p.clearance_velocity:.2f} m/s "
            f"past the setting and gives {p.convection:.1f} W/(m²·K) by convection; its own "
            f"radiation (emissivity {p.gas_emissivity:.2f}) gives {p.radiation:.0f}.",
            *self._setting_lines(),
            "",
            "Left out: the fire's own resistance on the firebox floor and the wood in the "
            "inlets' way, which draw less than this; air leaking into the chimney; the pulse "
            "between stokes; the flame's soot, which would bring the gas nearer the ware's "
            "temperature. The air here is the most this path can draw.",
            "",
        ]

    def _chimney_lines(self) -> list[str]:
        f = self.paced
        water = 1 / (1 - self.kiln.fire.moisture.number())
        every = round(3600 / STEP_SECONDS)
        picked = [*f.stokes[every - 1 :: every]]
        if picked[-1] is not f.stokes[-1]:
            picked.append(f.stokes[-1])
        burning = groundhog_heat.stoker(self.kiln)
        g = self.geometry

        def gap(flow: float, density: float, hold: float, whole: float) -> str:
            """The opening that takes the hold, in sq in at the middle of the orifice's band."""
            middle = sum(opening(flow, density, hold)) / 2
            return "all" if middle >= whole else f"{middle / IN**2:.0f}"

        def gaps(s: Stoke) -> tuple[str, str]:
            """The inlets' open area, or the gap at a damper on the chimney's top, either
            taking the lift this fire has no use for."""
            prod = burning.products(s.air_ratio)
            return (
                gap(s.air, burning.path.room_density, s.hold, g.inlet_area),
                gap(s.fuel * prod.mass, prod.props(s.top)[0], s.hold, g.chimney_area),
            )

        rows = [
            f"| {s.time / 3600:.1f} | {fahrenheit(s.chamber):.0f} °F | "
            f"{fahrenheit(s.gas):.0f} °F | {fahrenheit(s.stack):.0f} °F | "
            f"{fahrenheit(s.top):.0f} °F | {s.lift:.1f} | {s.air * 3600:.0f} | "
            f"{s.share:.0%} | {' | '.join(gaps(s))} | {s.air_ratio:g} | "
            f"{s.fuel * 3600 * water / LB:.0f} |"
            for s in picked
        ]
        first, last = f.stokes[0], f.stokes[-1]
        most = max(f.stokes, key=lambda s: s.most_air)
        full = next((s for s in f.stokes if s.share >= 0.995 and s.time > 600), None)
        climb = _climb(self.kiln)
        return [
            "## The chimney through a firing",
            "",
            f"The loaded kiln climbed at {climb} from cold wherever it can do better than "
            "that, the stoker keeping the design's air ratio and holding back the air the "
            "fire doesn't need. The chimney's brick starts cold. Lift is in pascals, air in "
            "kg an hour, wood in lb an hour as stoked.",
            "",
            "A groundhog is held back three ways, and all are used: bricks in the inlets, a "
            "damper, or a small fire with everything open. The first two give this firing, "
            "and the table says how far each would be shut: the inlets' open area of their "
            f"{g.inlet_area / IN**2:.0f} sq in, or the gap left at a damper on the chimney's "
            f"{g.chimney_area / IN**2:.0f} sq in, either as a sharp-edged opening taking the "
            "lift the fire has no use for (the orifice coefficient is the one for an opening "
            "in a kiln's wall, 0.65 to 0.70; a damper's own is not in the sources, and the "
            "design draws none). The third way sends its spare air through the kiln hot, so "
            "it burns more wood for the same climb: it follows this table.",
            "",
            "| Hour | Ware | Gas in the chamber | Gas in the chimney | At its top | Lift | "
            "Air taken | Of what it would draw | Inlets open, sq in | Or damper gap, sq in | "
            "Air ratio | Wood |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|",
            *rows,
            "",
            f"- **The pull grows as the chimney heats:** {first.lift:.1f} Pa in the first "
            f"minute, its gas averaging {fahrenheit(first.stack):.0f} °F, to "
            f"{last.lift:.1f} Pa at the end, its gas averaging {fahrenheit(last.stack):.0f} °F.",
            f"- **By weight** the chimney would draw the most air, {most.most_air * 3600:.0f} kg "
            f"an hour, with its gas averaging {fahrenheit(most.stack):.0f} °F; hotter gas "
            f"pulls harder but is thinner, and at the end it would draw "
            f"{last.most_air * 3600:.0f}. What grows all the way is the fire's need for air.",
            (
                f"- **The reserve runs out** at {fahrenheit(full.chamber):.0f} °F, "
                f"{full.time / 3600:.1f} h in: from there the fire takes all the air the "
                "chimney draws, and the climb is the chimney's, not the stoker's."
                if full is not None
                else "- **The reserve never runs out:** the fire takes at most "
                f"{max(s.share for s in f.stokes):.0%} of the air the chimney would draw."
            ),
            "",
            *self._open_lines(),
        ]

    def _open_lines(self) -> list[str]:
        """The slow start made the third way, beside the held firing, while they differ."""
        water = 1 / (1 - self.kiln.fire.moisture.number())
        pairs = [
            (a, b)
            for a, b in zip(self.paced.stokes, self.opened.stokes, strict=False)
            if b.air_ratio > a.air_ratio
        ]
        if not pairs:
            return []
        every = round(3600 / STEP_SECONDS)
        rows = [
            f"| {b.time / 3600:.1f} | {fahrenheit(b.chamber):.0f} °F | {b.air * 3600:.0f} | "
            f"{b.air_ratio:.1f} | {fahrenheit(b.top):.0f} °F | "
            f"{b.fuel * 3600 * water / LB:.0f} | {a.fuel * 3600 * water / LB:.0f} |"
            for a, b in pairs[every - 1 :: every]
        ]
        held, opened = (sum(s[i].fuel for s in pairs) * STEP_SECONDS * water / LB for i in (0, 1))
        last = pairs[-1][1]
        return [
            "### A small fire with everything open",
            "",
            f"The same climb at {_climb(self.kiln)}, held by the wood alone: inlets and damper "
            "open, and the fire kept as small as makes the climb. The chimney's air is then "
            "several times what the fire needs, and it leaves hot. From where the fire is to "
            "reduce the air has to be held, and the firing goes on as in the table above.",
            "",
            "| Hour | Ware | Air drawn | Air ratio | Gas at the chimney's top | Wood | "
            "Wood with the air held |",
            "|---|---|---|---|---|---|---|",
            *rows,
            "",
            f"- **The wood:** over the first {last.time / 3600:.1f} h, to "
            f"{fahrenheit(last.chamber):.0f} °F, {opened:,.0f} lb as stoked against "
            f"{held:,.0f} lb with the air held, {opened / held:.1f} times as much.",
            f"- The air ratio is found to the nearest {OPEN_STEP - 1:.0%}, so the fire takes "
            "a little less than all the chimney draws and the wood is a few per cent low.",
            "",
        ]

    def markdown(self) -> str:
        loss = self.loss
        table = "| {} | {} | {} | {} | {} |"
        water = 1 / (1 - self.kiln.fire.moisture.number())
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
            "The floors' outside face is the ground under them, taken as dry mineral soil at "
            f"the age the design gives ({self.kiln.floor.ground_hours.value}). The vault and "
            "the firebox's walls are taken bare in still air: the stone banked against the "
            f"sides, to {self.geometry.bank_height / IN:g} in over the vault's foot, is left "
            "out of the heat, so the loss is an upper bound.",
            "",
            *self._fire_lines(),
            *self._path_lines(),
            *self._chimney_lines(),
            "## Fired from cold",
            "",
            *(_fired_text(f, water) for f in (self.paced, self.opened, self.firing, self.empty)),
            "",
            "Flat out is a measure of what the chimney can do, not a firing: nothing is held "
            "back and the wood keeps pace with the air from the first minute. The ware and the "
            "brick's hot faces are taken at one temperature, and the gas as well stirred.",
            "",
            "## Chosen, not from a source",
            "",
            *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def _fired_text(firing: StokedFiring, water: float) -> str:
    """One firing in a line: how it was fired, how long it took, and the wood it burned."""
    what = f"with {firing.load_mass / LB:.0f} lb of ware" if firing.load_mass else "empty"
    how = (
        "Flat out"
        if firing.pace is None
        else f"Held to {firing.pace * 3600:.0f} °C an hour where it can do better"
        + (
            ", by the wood alone with everything open until the fire reduces"
            if firing.opened
            else ", the air held to the fire's need"
        )
    )
    if not firing.reached:
        return (
            f"- {how}, {what}: does not reach {fahrenheit(firing.target):.0f} °F in "
            f"{firing.points[-1].time / 3600:.0f} h."
        )
    burned = firing.fuel_burned * water / LB
    return (
        f"- {how}, {what}: {fahrenheit(firing.target):.0f} °F in "
        f"{(firing.time_to_target or 0) / 3600:.1f} h, the last 100 °C at "
        f"{firing.final_rate:.0f} °C an hour, on {burned:,.0f} lb of wood as stoked "
        f"({burned / CORD_LB[1]:.2f} to {burned / CORD_LB[0]:.2f} of a cord by the wood's "
        f"weight to the cord, wood-fuel.md §1); the fire at its hardest "
        f"{firing.power / 1000:.0f} kW."
    )


def _firing_dict(firing: StokedFiring) -> dict[str, Any]:
    return {
        **firing_dict(firing),
        "pace_K_per_h": None if firing.pace is None else firing.pace * 3600,
        "dry_fuel_kg": firing.fuel_burned,
        "first_lift_Pa": firing.stokes[0].lift,
        "last_lift_Pa": firing.stokes[-1].lift,
        "largest_air_share": max(s.share for s in firing.stokes),
    }


def _path_dict(path: HogPath, legs: bool = True) -> dict[str, Any]:
    out: dict[str, Any] = {
        "chamber_K": path.chamber,
        "gas_K": path.gas_temperature,
        "chimney_mean_K": path.stack,
        "chimney_top_K": path.top,
        "air_ratio": path.air_ratio,
        "fuel_kg_per_s": path.fuel,
        "air_kg_per_s": path.air,
        "heat_W": path.heat,
        "kept_W": path.kept,
        "lift_Pa": path.lift,
        "residence_s": path.residence,
        "flame_K": path.flame_temperature,
        "clearance_velocity_m_per_s": path.clearance_velocity,
        "convection_W_per_m2K": path.convection,
        "gas_emissivity": path.gas_emissivity,
        "gas_radiation_W_per_m2K": path.radiation,
    }
    if legs:
        out["legs"] = [asdict(leg) for leg in path.legs]
    return out


def type_rules(g: HogGeometry) -> list[Check]:
    """The kiln against Olsen's "basic groundhog dimensions" (pp.111-112, Fig. 4-85)."""
    whole = g.firebox + g.length
    share = g.firebox / whole
    return [
        within_check(
            "Chamber's height",
            *HEIGHT,
            g.crown / IN,
            "in",
            "The ware floor to the vault's crown (Olsen p.112, Fig. 4-85).",
        ),
        within_check(
            "Chamber's width",
            *WIDTH,
            g.width / FT,
            "ft",
            "Fig. 4-85 draws 5 to 10 ft; the text says 7 to 10 (p.112).",
        ),
        within_check(
            "Kiln's length inside",
            *LENGTH,
            whole / FT,
            "ft",
            "The firebox and the ware floor together (Olsen p.112: 12 to 24 ft; Fig. 4-85 "
            "gives the ware platform alone 10 to 20).",
        ),
        Check(
            "Firebox's share of the plan",
            "a third, with a shallow firebox",
            f"{share:.0%}: {g.firebox / FT:.3g} ft of {whole / FT:.3g}",
            "note",
            "Olsen p.112: one third firebox to two thirds ware platform with a shallow "
            "firebox, a quarter with a dug-out one. He gives no band to hold it to.",
        ),
        within_check(
            "Rise from the firebox to the ware floor",
            *RISE,
            g.step / IN,
            "in",
            "Fig. 4-85, of a shallow firebox; a dug-out firebox is 42 to 48 in deep.",
        ),
        within_check(
            "Chimney's height",
            *CHIMNEY_HEIGHT,
            g.chimney_height / FT,
            "ft",
            "Olsen p.112; Fig. 4-85 gives 5 to 12 ft. Taken here from the ware floor's level: "
            "the figure doesn't print the chimney's foot.",
        ),
        within_check(
            "Chimney inside, front to back",
            *CHIMNEY_INSIDE,
            g.chimney_depth / IN,
            "in",
            "Fig. 4-85; the chimney is as wide as the kiln.",
        ),
    ]


def draft_rules(g: HogGeometry) -> list[Check]:
    """The inlets, the exit flues, the chimney and the firebox floor against one another."""
    inlet, exits, stack = g.inlet_area / IN**2, g.exit_area / IN**2, g.chimney_area / IN**2
    off = inlet / exits - 1
    ratio = g.firebox_floor_area / g.chimney_area
    return [
        Check(
            "Inlets against the exit flues",
            "equal",
            f"{inlet:.4g} sq in of inlet, {exits:.4g} sq in of exit",
            "agrees" if abs(off) <= FLUES_EQUAL else "differs",
            f"{off:+.0%}. Olsen p.78, natural draft: total inlet flue area = exit flue area = "
            "chimney cross-section. He gives no tolerance; his own example enters a chimney "
            f"through three quarters of its section, so within {FLUES_EQUAL:.0%} is taken as "
            f"equal. {g.inlets} inlets of {g.inlet_height / IN:.3g} x {g.inlet_width / IN:.3g} "
            f"in, {len(g.exit_places)} exits of {g.exit_width / IN:.3g} x "
            f"{g.exit_height / IN:.3g} in.",
        ),
        Check(
            "Chimney's section against the exit flues",
            "larger than the exit flues where they enter it",
            f"{stack:.4g} sq in, {stack / exits:.2g} times the exits",
            "agrees" if stack > exits else "differs",
            "Olsen p.78. He adds that a chimney much larger than its flues must be tapered; "
            "this one is drawn straight.",
        ),
        within_check(
            "Firebox floor over the chimney's section",
            *GRATE_TO_CHIMNEY,
            ratio,
            "to 1",
            "Olsen sets a wood grate at 10 times the chimney's section, now about 7, and says "
            "groundhogs run about 4 (pp.76-77, Fig. 3-10). This firebox has no grate: its "
            f"floor, {g.firebox_floor_area / IN**2:,.0f} sq in, is counted as one.",
        ),
    ]


def vault_rule(g: HogGeometry) -> Check:
    """The vault's ring against the least a half-circle can be and stand on itself."""
    c = g.curve
    ring = g.ring / (c.radius + g.ring / 2)  # the arch alone: a course laid over it is load
    name = "Vault's ring against a half-circle's least"
    printed = f"at least {LEAST_RING:g} of its centre line's radius"
    if c.rise < c.span / 2 - 1e-9:
        return Check(
            name,
            printed,
            f"{ring:.3f}, on an arch flatter than a half-circle",
            "note",
            "The figure is for a half-circle; a flatter arch stands thinner and thrusts "
            "harder. Neither its ring nor its thrust is worked here.",
        )
    return Check(
        name,
        printed,
        f"{ring:.3f}: {g.ring / IN:.3g} in on a radius of {c.radius / IN:.3g} in",
        "agrees" if ring >= LEAST_RING else "differs",
        "Couplet's and Heyman's figure for an arch of dry voussoirs under its own weight "
        f"(engine-v2-negative-cases.md §1): this ring is {ring / LEAST_RING:.2f} times the "
        "least. What buttresses the vault's feet, and the vault hot, are not worked.",
    )


def _brick_limits(kiln: GroundhogKiln, rating: float) -> list[Check]:
    """Each brick at a hot face against the chamber's temperature."""
    out: list[Check] = []
    faces = (
        ("vault and walls", kiln.chamber.material),
        ("end walls", kiln.ends.material),
        ("floors", kiln.floor.material),
    )
    for part, value in faces:
        limit = library.material(value.text()).max_service_temperature
        if limit is None:
            out.append(
                Check(
                    f"Brick limit, {part}",
                    f"at {fahrenheit(rating):.0f} °F",
                    f"{value.text()}: no rated limit",
                    "note",
                    "No maker or standard rates this material for kiln heat.",
                )
            )
            continue
        limit_k = si(limit, "K")
        out.append(
            Check(
                f"Brick limit, {part}",
                f"at {fahrenheit(rating):.0f} °F",
                f"{value.text()} to {fahrenheit(limit_k):.0f} °F",
                "agrees" if limit_k >= rating - 1e-6 else "differs",
                "The hot face is at the chamber's temperature.",
            )
        )
    return out


def _weight(solid: HogSolid, stone: bool) -> float:
    total = 0.0
    for part in solid.parts:
        if part.kind != "fill" and (part.kind == "bank") == stone:
            density = parse_quantity(
                library.material(part.material).density, "[mass] / [length] ** 3"
            )
            total += part.solid.volume / 1000**3 * si(density, "kg/m**3")
    return total


def brick_weight(solid: HogSolid) -> float:
    """The brick in the solid (kg), each part at its maker's density: everything but the
    fill, which is earth, and the stone banked at the sides. No mortar, no waste."""
    return _weight(solid, stone=False)


def stone_weight(solid: HogSolid) -> float:
    """The stone banked at the sides (kg), as if it were solid rock at the library's
    density: a heap has voids and weighs less, by a share no source here gives."""
    return _weight(solid, stone=True)


def report(kiln: GroundhogKiln, solid: HogSolid, limit_hours: float = 48.0) -> HogReport:
    """The kiln's report; each firing is given ``limit_hours`` to reach the rating."""
    g = solid.geometry
    rating = kiln.rating.temperature.kelvin()
    loss = groundhog_heat.steady_loss(kiln, rating)
    own = groundhog_heat.atmosphere(kiln).at(rating)
    ratios = sorted({*AIR_RATIOS, own})
    airs = tuple(groundhog_heat.gas_path(kiln, rating, ratio) for ratio in ratios)
    path = airs[ratios.index(own)]
    firing = groundhog_heat.fire(kiln, limit_hours=limit_hours)
    empty = groundhog_heat.fire(kiln, loaded=False, limit_hours=limit_hours)
    paced = groundhog_heat.fire(kiln, paced=True, limit_hours=limit_hours)
    opened = groundhog_heat.fire(kiln, paced=True, open_up=True, limit_hours=limit_hours)
    best = max(airs, key=lambda a: a.kept)
    checks = (
        Check(
            "The finished kiln",
            "nothing: no outside, volume, wood, time or cone",
            f"{g.overall_width / FT:.3g} ft wide, {g.overall_depth / FT:.3g} ft front to "
            f"back and {g.overall_height / FT:.3g} ft to the chimney's top; "
            f"{g.chamber_volume / FT3:.1f} cu ft over the ware floor; "
            f"{brick_weight(solid) / LB:,.0f} lb of brick; the stone banked at its sides "
            f"under {stone_weight(solid) / LB:,.0f} lb (that is solid rock: a heap has voids)",
            "note",
            "Every size Fig. 4-105 prints is one of the model's own, so there is nothing of "
            "the finished kiln to hold the model to. The brick is at its makers' densities, "
            "with no mortar or waste; the fill behind the riser is not weighed.",
        ),
    )
    rules = [
        *type_rules(g),
        *draft_rules(g),
        vault_rule(g),
        Check(
            "Holds its rated temperature",
            f"{fahrenheit(rating):.0f} °F on the air the chimney draws there, fired as the "
            f"design fires it (air ratio {path.air_ratio:g})",
            f"keeps {path.kept / 1000:.1f} kW of a {path.heat / 1000:.0f} kW fire, loses "
            f"{loss.total / 1000:.1f} kW",
            "agrees" if path.kept > loss.total else "differs",
            f"{(path.kept - loss.total) / 1000:.1f} kW is left to heat ware and brick. Fired "
            f"neutral it would keep {best.kept / 1000:.1f} kW. The air is the most the "
            "chimney draws, warmed through; the bed and the wood in the inlets' way are "
            "left out.",
        ),
        cone_check(
            kiln.rating.cone.text(),
            firing,
            empty,
            "Flat out: nothing held back, the wood keeping pace with the air. No cone and no "
            "firing time are printed for this kiln.",
        ),
        Check(
            "Follows the design's firing",
            f"{_climb(kiln)} to {fahrenheit(rating):.0f} °F",
            f"reaches it in {(paced.time_to_target or 0) / 3600:.1f} h, taking at most "
            f"{max(s.share for s in paced.stokes):.0%} of the air the chimney would draw"
            if paced.reached
            else "does not reach it",
            "agrees" if paced.reached else "differs",
            "Where the fire needs all the chimney's air the climb falls behind the rate set; "
            f"the last 100 °C go at {paced.final_rate:.0f} °C an hour.",
        ),
        *_brick_limits(kiln, rating),
    ]
    return HogReport(kiln, g, checks, tuple(rules), loss, path, airs, firing, empty, paced, opened)


def heat_chart(kiln: GroundhogKiln, result: HogReport) -> Figure:
    """The loss against chamber temperature beside what the fire flat out leaves in the kiln
    (read from the flat-out firing's own record), and the firing's climb."""
    stokes = result.firing.stokes
    chambers = [s.chamber for s in stokes]
    kept = [s.kept for s in stokes]
    return chart(
        lambda t: groundhog_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        lambda t: float(np.interp(t, chambers, kept)),
        "what the fire flat out leaves in the kiln",
    )
