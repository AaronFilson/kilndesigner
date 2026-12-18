"""The fast-fire kiln's report: its bricks counted against the figures' counts, its firings
against the book's, and its heat.

The book prints two kinds of thing to hold the model to. The figures count bricks (Figs. 5-37
and 5-39), and the model, laid brick by brick, counts its own. And the text times the kiln:
what it is "capable of" (p.139), the fastest firing of the design, and a firing logged every
quarter of an hour with its damper's settings (p.309, Table A-1). The model fires itself three
ways to set beside them: flat out, at the pace the first names, and along the log. Where it
follows the log it says how much of the chimney's air the fire took and how far a damper would
be shut to hold the rest back, beside what the log says was done. A check never passes by
leaving something out.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any

import numpy as np
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import fast_fire, fast_fire_heat, laid
from kilndesigner.resolved.doors import BrickedDoorSpec, DoorCheckResult, check_bricked_door
from kilndesigner.resolved.fast_fire import FastFireGeometry, FastFireKiln, FastFireSolid
from kilndesigner.resolved.firing import SteadyLoss
from kilndesigner.resolved.laid import Brick
from kilndesigner.resolved.report import (
    FT3,
    IN,
    LB,
    SIZE_TOLERANCE,
    Check,
    chart,
    cone_check,
    fahrenheit,
    size_check,
    within_check,
)
from kilndesigner.resolved.steel import REFERENCE as STEEL_REFERENCE
from kilndesigner.resolved.steel import angle
from kilndesigner.resolved.steel import weight as steel_weight
from kilndesigner.resolved.stoked import SettledPath, Stoke, StokedFiring, opening
from kilndesigner.resolved.stoked_report import (
    AIR_RATIOS,
    CORD_LB,
    brick_limit,
    draft_rate_check,
    fire_lines,
    fired_text,
    path_dict,
    path_lines,
    stoked_dict,
)
from kilndesigner.units import parse_quantity, si

FT = 0.3048
# Olsen p.78, natural draft: total inlet flue area = exit flue area = chimney cross-section.
# His own example enters a 162 sq in chimney through 121½ sq in, three quarters of it
FLUES_EQUAL = 0.25
# Olsen pp.76-77: a wood grate 10 times the chimney's section at its base, "now about 7 to 1"
# (kiln-reference.md, Grate against chimney)
GRATE_TO_CHIMNEY = (7.0, 10.0)
# Olsen p.140, Fig. 5-36: "For high altitude increase exit flue to 13½ x 7½"
HIGH_EXIT = 13.5 * 7.5  # sq in
# HarbisonWalker's skew for a 4½ in arch: a rise of 1½ in to the foot of span (brick-shapes.md)
RISE_PER_FOOT = 1.5  # in
# Olsen p.309, Table A-1: the damper as the log has it, each from a time after lighting
# (min) with the share of it open
LOG_DAMPER = ((0.0, 0.25, "¾ closed"), (80.0, 0.5, "½ open"), (200.0, 0.75, "¾ open"))
KEPT_TO = 5.0  # K: the model keeps to a logged reading within this
# The shares of a mouth and of the flue the firer's two holds are shown at: the quarters the
# book's logs set the damper by (p.142, p.309)
OPEN = (1.0, 0.75, 0.5, 0.25)
PARTS = (
    (fast_fire.FIREBOX, "the firebox foundation"),
    (fast_fire.BASE, "the chimney's platform"),
    (fast_fire.BAG, "the bag walls"),
    (fast_fire.WALL, "the chamber's walls"),
    (fast_fire.DOOR, "the door"),
    (fast_fire.SKEWBACK, "the skewbacks"),
    (fast_fire.ARCH, "the arch"),
)


def hours(seconds: float) -> str:
    """A time as the book writes one."""
    minutes = round(seconds / 60)
    return f"{minutes // 60} h {minutes % 60} min" if minutes % 60 else f"{minutes // 60} h"


def _climb(kiln: FastFireKiln) -> str:
    return f"{fast_fire_heat.pace(kiln) * 3600:g} °C an hour"


@dataclass(frozen=True)
class Reading:
    """One reading of the book's logged firing beside the model following it."""

    time: float  # s after lighting
    logged: float  # K, as the log has it
    stoke: Stoke  # the model's step at that time
    gap: tuple[float, float]  # the damper's opening that holds back the spare air, as a
    # share of the flue: its least and its most (over 1: wide open is not enough to matter)

    @property
    def open(self) -> float:
        """The middle of the opening's band, as a share of the flue, no more than all of it."""
        return min(1.0, sum(self.gap) / 2)


@dataclass(frozen=True)
class Hold:
    """The kiln at its rated temperature with its mouths and its damper each a share open."""

    mouths: float
    damper: float
    path: SettledPath
    glow: float  # W, the most the mouths' open part can radiate to the room


@dataclass(frozen=True)
class FastFireReport:
    kiln: FastFireKiln
    geometry: FastFireGeometry
    bill: tuple[laid.Line, ...]
    counts: tuple[
        tuple[str, int], ...
    ]  # each part's bricks, pieces as the bricks they are cut from
    weights: tuple[float, float, float]  # kg: the brick, the shelves, the chimney's liners
    checks: tuple[Check, ...]  # against what the source prints of the finished kiln
    rules: tuple[Check, ...]  # against published rules, its laying and its own rating
    loss: SteadyLoss
    path: SettledPath  # at the rated temperature, fired as the design fires there
    airs: tuple[SettledPath, ...]  # at the rated temperature, at each of several air ratios
    firing: StokedFiring  # flat out, with the load
    empty: StokedFiring  # flat out, empty
    paced: StokedFiring  # at the design's rate of climb, with the load
    logged: StokedFiring | None  # along the book's logged firing, with the load
    readings: tuple[Reading, ...]
    holds: tuple[Hold, ...] = ()  # at the rated temperature, by what the firer leaves open
    door_check: DoorCheckResult | None = None

    def to_dict(self) -> dict[str, Any]:
        g = self.geometry
        brick, shelves, liners = self.weights
        out: dict[str, Any] = {
            "name": self.kiln.name,
            "geometry": {
                "outside_width_m": g.width,
                "outside_depth_m": g.depth + g.base_depth,
                "overall_height_m": g.chimney_top,
                "chamber_volume_m3": g.chamber_volume,
                "inside_width_m": g.inside_width,
                "inside_depth_m": g.inside_depth,
                "crown_m": g.crown - g.floor,
                "inlet_flue_area_m2": _inlets(g),
                "exit_flue_area_m2": g.exit_width * g.exit_height,
                "chimney_area_m2": g.chimney_inside**2,
            },
            "bill": [asdict(line) for line in self.bill],
            "bricks_by_part": dict(self.counts),
            "weight_kg": {"brick": brick, "shelves": shelves, "chimney_liners": liners},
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
            "firing_logged": None if self.logged is None else stoked_dict(self.logged),
            "logged_readings": [
                {
                    "time_s": r.time,
                    "logged_K": r.logged,
                    "model_K": r.stoke.chamber,
                    "dry_fuel_kg_per_s": r.stoke.fuel,
                    "air_share": r.stoke.share,
                    "lift_Pa": r.stoke.lift,
                    "held_Pa": r.stoke.hold,
                    "damper_open_share": r.open,
                }
                for r in self.readings
            ],
            "by_mouths_and_damper": [
                {
                    "mouths_open_share": h.mouths,
                    "damper_open_share": h.damper,
                    "mouths_glow_most_W": h.glow,
                    **path_dict(h.path, legs=False),
                }
                for h in self.holds
            ],
            "choices": [
                {"path": p, "value": v.value, "why": v.choice} for p, v in self.kiln.choices()
            ],
        }
        if self.door_check is not None:
            out["door_check"] = self.door_check.to_dict()
        return out

    def _bill_lines(self) -> list[str]:
        brick, shelves, liners = self.weights
        g = self.geometry
        section = angle(self.kiln.frame.angle.text())
        steel = fast_fire.frame(g, section)
        return [
            "## The bricks, as laid",
            "",
            "Every brick has its place in the model. A cut brick is a piece; the pieces of a "
            "shape are taken as cut from as few whole bricks as hold them.",
            "",
            "| Material | Shape | Laid whole | Pieces | To buy |",
            "|---|---|---|---|---|",
            *(
                f"| {line.material} | {line.shape} | {line.whole} | {line.pieces} | {line.bricks} |"
                for line in self.bill
            ),
            "",
            "- **By part:** " + "; ".join(f"{name} {n}" for name, n in self.counts) + ".",
            f"- **Weight:** {brick / LB:,.0f} lb of brick at its makers' densities, laid dry: "
            f"no mortar, no waste. The floor's and the setting's shelves {shelves / LB:,.0f} lb, "
            f"at the {fast_fire_heat.shelf_weight(self.kiln) / LB:g} lb the book gives a "
            f"{g.shelf_wide / IN:g} by {g.shelf_long / IN:g} in shelf. The chimney's "
            f"{g.liners} liners {liners / LB:,.0f} lb, taken at the density of the brick that "
            "stands for their clay.",
            f"- **The frame:** {len(steel)} lengths of {section.name} angle, "
            f"{sum(m.length for m in steel) / FT:.0f} ft and {steel_weight(steel) / LB:.0f} lb "
            f"in all ({STEEL_REFERENCE}): four corner uprights, a rail round the top and "
            "one half way up at the sides and the back, as Fig. 5-36 sketches it. The "
            "sketch prints no length; the lengths are the kiln's.",
            "- **Not laid:** the ware (no piece is sized), any shelf on posts, the "
            "grates, the frame's board, a damper, any cover on a mouth.",
            "",
        ]

    def _log_lines(self) -> list[str]:
        f = self.logged
        if f is None or not self.readings:
            return []
        water = 1 / (1 - self.kiln.fire.moisture.number())
        stages = [name for _, _, name in LOG_DAMPER]
        has_damper = self.kiln.printed.log_first is not None and not self.kiln.printed.log_times

        def said(reading: Reading) -> str:
            at = [name for start, _, name in LOG_DAMPER if reading.time / 60 >= start - 1e-6]
            return at[-1]

        def gap(reading: Reading) -> str:
            least, most = reading.gap
            if least >= 1.0:
                return "all"
            return f"{least:.2f} to {min(most, 1.0):.2f}"

        burned = f.fuel_burned * water / LB
        if has_damper:
            rows = [
                f"| {r.time / 60:.0f} | {r.logged - 273.15:.0f} | {r.stoke.chamber - 273.15:.0f} | "
                f"{r.stoke.fuel * 3600 * water / LB:.0f} | {r.stoke.share:.0%} | "
                f"{r.stoke.lift:.1f} | {r.stoke.hold:.1f} | {gap(r)} | {said(r)} |"
                for r in self.readings
            ]
            intro = (
                "Table A-1 (p.309) logs one firing of this design every quarter of an hour, with "
                f"what was done to the damper ({', then '.join(stages)}). The model is fired along "
                "it: at each minute the stoker aims at the log's temperature, the fire at the "
                "design's air ratio, and the air the fire doesn't need is held back. Minutes are "
                "from lighting, temperatures in °C as the log has them, wood in lb an hour as "
                "stoked, lift in pascals."
            )
            header = (
                "| Minute | Log | Model | Wood | Of the air it would draw | Lift | Held back | "
                "Damper open, of the flue | The log's damper |"
            )
            sep = "|---|---|---|---|---|---|---|---|---|"
        else:
            rows = [
                f"| {r.time / 60:.0f} | {r.logged - 273.15:.0f} | {r.stoke.chamber - 273.15:.0f} | "
                f"{r.stoke.fuel * 3600 * water / LB:.0f} | {r.stoke.share:.0%} | "
                f"{r.stoke.lift:.1f} | {r.stoke.hold:.1f} | {gap(r)} |"
                for r in self.readings
            ]
            intro = (
                "The book logs one firing of this design at the times printed (without damper "
                "positions). The model is fired along it: at each minute the stoker aims at the "
                "log's temperature, the fire at the design's air ratio, and the air the fire "
                "doesn't need is held back. Minutes are from lighting, temperatures in °C, wood "
                "in lb an hour as stoked, lift in pascals."
            )
            header = (
                "| Minute | Log | Model | Wood | Of the air it would draw | Lift | Held back | "
                "Damper open, of the flue |"
            )
            sep = "|---|---|---|---|---|---|---|---|"
        return [
            "## The book's logged firing, followed",
            "",
            intro,
            "",
            header,
            sep,
            *rows,
            "",
            "- **Held back** is the lift the path has no use for at the fire's own air: what a "
            "damper has to take. **Damper open** is the sharp-edged opening that takes it "
            "while passing the fire's gas at the chimney's mean temperature, as a share of the "
            "flue (the orifice coefficient is the one for an opening in a kiln's wall, 0.65 "
            "to 0.70; a damper's own is not in the sources). Where the damper sits, and what "
            "kind it is, are not printed, and a slab's open share is not its flow's: this "
            "sets the model's need beside the log's words, in kind.",
            f"- **The wood:** {burned:,.0f} lb as stoked over the {hours(f.time_to_target or 0)}"
            f" ({burned / CORD_LB[1]:.2f} to {burned / CORD_LB[0]:.2f} of a cord)."
            if f.reached
            else "- The model does not reach the log's last reading.",
            "",
        ]

    def _hold_lines(self) -> list[str]:
        if not self.holds:
            return []
        loss = self.loss.total
        water = 1 / (1 - self.kiln.fire.moisture.number())
        wide, g = self.holds[0], self.geometry
        times = _mouths(g) / (g.exit_width * g.exit_height)
        rows = [
            f"| {h.mouths:g} | {h.damper:g} | {h.path.air * 3600:.0f} | "
            f"{h.path.fuel * 3600 * water / LB:.0f} | {h.path.heat / 1000:.0f} | "
            f"{(h.path.kept - loss) / 1000:.0f} | {h.glow / 1000:.0f} |"
            for h in self.holds
        ]
        least = next((h for h in self.holds if h.damper == 1 and h.glow < h.path.kept - loss), None)
        fits = (
            f"With the damper open the fire's heat over the shell's loss covers that most only "
            f"with the mouths {least.mouths:g} open or less."
            if least is not None
            else "With the damper open no cover tried here brings that most under the fire's "
            "heat over the shell's loss."
        )
        return [
            f"## The mouths and the damper, at {fahrenheit(self.loss.chamber):.0f} °F",
            "",
            "The book does not say how much of a firebox's mouth is covered while firing, and "
            "it gives the damper only by its settings in two logs (p.142, p.309); a firer "
            "uses both. Each row is the kiln settled at its rated temperature, fired at air "
            f"ratio {wide.path.air_ratio:g}, with each mouth and the flue that share open. "
            "Air in kg an hour, wood in lb an hour as stoked, heat in kW.",
            "",
            "| Mouths open | Damper open | Air drawn | Wood | Fire | Kept, over the shell's "
            "loss | The mouths' glow, at most |",
            "|---|---|---|---|---|---|---|",
            *rows,
            "",
            "- **The damper holds the air; the mouths hardly do.** The two mouths together "
            f"are {times:.0f} times the exit flue, so covered to a quarter they still pass "
            "nearly all the air the chimney draws.",
            "- **A cover on the mouths saves what they radiate.** The glow is the most the "
            "open part can radiate to the room: black, and as hot as the chamber's faces. A "
            "firebox's faces near an open mouth are cooler than that and wood stands in the "
            "mouth, so the true figure is lower, by how much no source here says. It is not "
            f"taken from the heat kept. {fits}",
            "- **As modelled:** a mouth's cover is its intakes that share open; the damper is "
            "a slab a shelf thick across the flue at the height of the back wall's top, open "
            "the flue's whole width for that share of its depth (Idelchik's diagram 8-4). Its "
            "kind and place are printed nowhere: this model's.",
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
            "## Checked against published rules, its laying and its own rating",
            "",
            "| Check | Rule | Model | Verdict | Note |",
            "|---|---|---|---|---|",
            *(table.format(c.name, c.printed, c.model, c.verdict, c.note) for c in self.rules),
            "",
            *self._bill_lines(),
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
            "Every outside face is bare, in still air. Left out, so the loss is a lower "
            "bound: the ground under the fireboxes (no floor is drawn there: the fire lies on "
            "the ground), what radiates out of the two open mouths and up the chimney, and "
            "the chimney's platform. The firebox's walls are taken at the chamber's "
            "temperature, cooler than a firebox runs.",
            "",
            *fire_lines(self.path, self.airs, loss, water),
            *path_lines(self.path, "Time in the chamber"),
            "",
            "Left out: the fuel bed's own resistance on the grates and the ware's in the "
            "setting, which draw less than this; air leaking in at the door and the chimney; "
            "the pulse between stokes, and one firebox resting while the other is stoked "
            '(p.142: "never full-stoke both sides at once"); the flame\'s soot, which would '
            "bring the gas nearer the ware's temperature. The air here is the most this path "
            "can draw.",
            "",
            *self._hold_lines(),
            *self._log_lines(),
            "## Fired from cold",
            "",
            *(
                fired_text(f, water, "ware and shelves")
                for f in (self.paced, self.logged, self.firing, self.empty)
                if f is not None
            ),
            "",
            "Flat out is a measure of what the chimney can do, not a firing: nothing is held "
            "back and the wood keeps pace with the air from the first minute. The ware and the "
            "brick's hot faces are taken at one temperature, and the gas as well stirred. The "
            "two fireboxes are one fire.",
            "",
            *(
                ("## Door mechanics & clearances", "", self.door_check.markdown(), "")
                if self.door_check is not None
                else ()
            ),
            "## Chosen, not from a source",
            "",
            *(f"- `{p}` = {v.value}: {v.choice}" for p, v in self.kiln.choices()),
            "",
        ]
        return "\n".join(lines)


def _mouths(g: FastFireGeometry) -> float:
    """The two firebox mouths, together (m²)."""
    return fast_fire_heat.FIREBOXES * g.channel * g.firebox_top


def _inlets(g: FastFireGeometry) -> float:
    """The inlet flues through the floor, together (m²)."""
    return fast_fire_heat.FIREBOXES * g.wide * g.channel


def _grates(g: FastFireGeometry) -> float:
    return fast_fire_heat.FIREBOXES * g.grate_length * g.grate_width


def weights(kiln: FastFireKiln, bricks: Sequence[Brick]) -> tuple[float, float, float]:
    """The brick, the shelves and the chimney's liners (kg). A brick is weighed at its
    maker's density; a shelf, the floor's or the setting's, by its volume at the weight the
    book gives a setting shelf; the liners at the density of the brick that stands for them."""
    g = FastFireGeometry.of(kiln)
    per_volume = fast_fire_heat.shelf_weight(kiln) / (g.shelf_long * g.shelf_wide * g.shelf_thick)

    def density(material_id: str) -> float:
        own = library.material(material_id).density
        return si(parse_quantity(own, "[mass] / [length] ** 3"), "kg/m**3")

    brick = shelves = 0.0
    for b in bricks:
        if b.part in (fast_fire.FLOOR, fast_fire.SHELF):
            shelves += b.volume * per_volume
        else:
            brick += b.volume * density(b.material)
    wall = g.chimney_outside**2 - g.chimney_inside**2
    liners = wall * g.chimney_height * density(kiln.chimney.material.text())
    return brick, shelves, liners


def count_checks(kiln: FastFireKiln, bricks: Sequence[Brick]) -> list[Check]:
    """The model's bricks against the counts the figures print."""
    g = FastFireGeometry.of(kiln)
    p = kiln.printed
    rows: list[tuple[str, int, int, str]] = []
    if p.firebricks is not None:
        rows.append(
            (
                "Firebricks in the firebox foundation",
                p.firebricks.count(),
                laid.count(bricks, fast_fire.FIREBOX),
                f'Fig. 5-39: "LOW DUTY FIREBRICK {p.firebricks.count()} required". '
                f"{g.courses} courses, each laid as Fig. 5-37 draws one.",
            )
        )
    if p.firebricks_with_sixth_row is not None:
        hard = kiln.foundation.material.text()
        six = fast_fire.foundation(g, hard, courses=g.courses + 1)
        rows.append(
            (
                "Firebricks with a course more",
                p.firebricks_with_sixth_row.count(),
                laid.count(six, fast_fire.FIREBOX),
                'Fig. 5-39: "Add 6th row for high altitude". A course is '
                f"{laid.count(bricks, fast_fire.FIREBOX) // g.courses} bricks, so one more than "
                "the model's is this count, whatever the print says.",
            )
        )
    if p.chimney_base_bricks is not None:
        rows.append(
            (
                "Bricks in the chimney's platform",
                p.chimney_base_bricks.count(),
                laid.count(bricks, fast_fire.BASE),
                "Fig. 5-37. The platform's depth is chosen so that this count comes out: the "
                "figure draws it shallower, which is fewer bricks.",
            )
        )
    return [
        Check(name, str(printed), str(model), "agrees" if printed == model else "differs", note)
        for name, printed, model, note in rows
    ]


def firing_checks(
    kiln: FastFireKiln,
    firing: StokedFiring,
    paced: StokedFiring,
    logged: StokedFiring | None,
    readings: Sequence[Reading],
) -> list[Check]:
    """The model's firings against the book's printed timings and log."""
    p = kiln.printed
    water = 1 / (1 - kiln.fire.moisture.number())
    quarter = CORD_LB[0] / 4, CORD_LB[1] / 4
    burned = paced.fuel_burned * water / LB
    took = paced.time_to_target or 0.0
    flat = firing.time_to_target or 0.0
    most = max(s.share for s in paced.stokes)
    site_label = (
        "at sea level" if kiln.site.elevation is None else f"at {kiln.site.elevation.text()}"
    )
    out: list[Check] = []
    if p.capable is not None:
        capable = si(p.capable.quantity("[time]"), "s")
        in_time = paced.reached and took <= capable * (1 + SIZE_TOLERANCE)
        out.append(
            Check(
                f"Cone {kiln.rating.cone.text()} in {hours(capable)} on a quarter of a cord",
                f"{hours(capable)}; a quarter cord is {quarter[0]:,.0f} to {quarter[1]:,.0f} lb by "
                "the wood's weight to the cord",
                f"held to {_climb(kiln)}: {took / 3600:.2f} h on {burned:,.0f} lb of wood as stoked"
                if paced.reached
                else "does not reach it",
                "agrees" if in_time and burned <= quarter[0] else "differs",
                'p.139: "capable of firing to Cone 10 in 3½ hours using a quarter of a cord of '
                'wood of any kind"; p.143: "less than a quarter of a cord". The time is held, '
                "not found: the check is that the kiln keeps the pace and burns no more than the "
                f"lightest quarter cord. The fire takes at most {most:.0%} "
                "of the air the chimney would draw. The book does not say how much less than a "
                "quarter cord, so the wood is not held to a figure.",
            )
        )
    if p.fastest is not None:
        fastest = si(p.fastest.quantity("[time]"), "s")
        out.append(
            Check(
                "Fastest firing of the design",
                f"{hours(fastest)} to cone 10 flat, at 6000 ft",
                f"flat out with its load: {flat / 3600:.2f} h, {site_label}"
                if firing.reached
                else "does not reach it",
                "agrees" if firing.reached and flat <= fastest else "differs",
                "p.309, under Table A-1. Flat out the model can do no slower than a firing the "
                f"book records; it takes {flat / fastest:.2f} of that time. It should be the "
                "sooner: it is at sea level, it leaves out the ground under the fireboxes, the "
                "glow out of the two open mouths and the ware's own faces, and its two fireboxes "
                "burn together where the book stokes them in turn.",
            )
        )
    if logged is not None and readings:
        after = readings[1:]
        off = max((abs(r.stoke.chamber - r.logged) for r in after), default=0.0)
        shares = [r.stoke.share for r in after]
        has_damper = p.log_first is not None and not p.log_times
        first_t = readings[0].time
        first_str = hours(first_t) if first_t >= 3600 else f"{first_t / 60:.0f} min"
        out.append(
            Check(
                "Keeps to the logged firing",
                f"{len(readings)} readings, {readings[0].logged - 273.15:.0f} °C at "
                f"{first_str} to {readings[-1].logged - 273.15:.0f} °C at "
                f"{hours(readings[-1].time)}",
                f"every reading after the first within {off:.0f} °C, on "
                f"{min(shares, default=1.0):.0%} to {max(shares, default=1.0):.0%} of the air the "
                "chimney would draw",
                "agrees" if logged.reached and off <= KEPT_TO else "differs",
                (
                    'p.309, Table A-1, of which the book says "This time is slow". The first '
                    if has_damper
                    else "Logged firing at its recorded times. The first "
                )
                + f"reading the model is {readings[0].logged - readings[0].stoke.chamber:.0f} °C "
                "under: its temperature is the brick's and the ware's; where in the kiln the "
                "log's temperature was read is not printed.",
            )
        )
        if has_damper:
            stages: list[str] = []
            for i, (start, share, name) in enumerate(LOG_DAMPER):
                end = LOG_DAMPER[i + 1][0] if i + 1 < len(LOG_DAMPER) else float("inf")
                opens = [r.open for r in after if start - 1e-6 <= r.time / 60 < end - 1e-6]
                if opens:
                    stages.append(f"{name} ({share:g} open): {min(opens):.2f} to {max(opens):.2f}")
            out.append(
                Check(
                    "The log's damper",
                    "; ".join(f"{name} from {start:.0f} min" for start, _, name in LOG_DAMPER),
                    "the opening that holds back the spare air, of the flue: " + "; ".join(stages),
                    "note",
                    "Set beside each other in kind only: where the damper sits and what it is are "
                    "not printed, and a slab's open share is not its flow's share. Where the log's "
                    "damper is wider than the model's, the kiln as fired wanted more draft than "
                    "the model's fire does, which is the direction of everything the model leaves "
                    "out.",
                )
            )
    return out


def draft_rules(g: FastFireGeometry) -> list[Check]:
    """The inlet flues, the exit flue, the chimney and the grates against one another."""
    inlet, flue = _inlets(g) / IN**2, g.exit_width * g.exit_height / IN**2
    stack = g.chimney_inside**2 / IN**2
    off = inlet / flue - 1
    return [
        Check(
            "Inlet flues against the exit flue",
            "equal",
            f"{inlet:.4g} sq in of inlet, {flue:.4g} sq in of exit",
            "agrees" if abs(off) <= FLUES_EQUAL else "differs",
            f"{off:+.0%}. Olsen p.78, natural draft: total inlet flue area = exit flue area = "
            "chimney cross-section. He gives no tolerance; his own example enters a chimney "
            f"through three quarters of its section, so within {FLUES_EQUAL:.0%} is taken as "
            "equal. This kiln is the book's own and its figures print both sizes: two inlet "
            f"flues of {g.wide / IN:g} x {g.channel / IN:g} in (Fig. 5-37) and one exit of "
            f"{g.exit_width / IN:g} x {g.exit_height / IN:g} in (Fig. 5-36), which the book "
            f"widens to {HIGH_EXIT:.4g} sq in for altitude.",
        ),
        Check(
            "Chimney's section against the exit flue",
            "larger than the exit flue where it enters",
            f"{stack:.4g} sq in, {stack / flue:.2g} times the exit",
            "agrees" if stack > flue else "differs",
            "Olsen p.78.",
        ),
        within_check(
            "Grates over the chimney's section",
            *GRATE_TO_CHIMNEY,
            _grates(g) / g.chimney_inside**2,
            "to 1",
            "Olsen sets a wood grate at 10 times the chimney's section at its base, and now "
            f"uses about 7 (pp.76-77). Two grates of {g.grate_length / IN:g} x "
            f"{g.grate_width / IN:g} in, {_grates(g) / IN**2:,.0f} sq in.",
        ),
    ]


def shape_rules(g: FastFireGeometry) -> list[Check]:
    """The chimney's height by the book's own rule, and the arch's rise by its skewback."""
    chamber, firebox = g.crown - g.floor, g.firebox_top
    printed = g.chimney_height / FT
    one, both = (3 * chamber + firebox) / FT, 3 * (chamber + firebox) / FT
    run = (g.setting_depth + g.wide) / FT
    return [
        Check(
            "Chimney's height by the book's rule",
            f"{printed:g} ft (Fig. 5-36)",
            f"{one:.1f} ft read one way, {both:.1f} ft the other, before the level run",
            "note",
            "p.140: \"three times the height of the kiln's chamber plus the height of the "
            "firebox, plus an additional 1ft… for every 3ft… the flue gases travel "
            'horizontally". Three times the chamber and once the firebox, or three times '
            f"both; the chamber is taken floor to crown. The level run here is about {run:.1f} "
            f"ft, under the floor and through the back wall: {run / 3:.1f} ft more.",
        ),
        size_check(
            "Arch's rise to the foot of span",
            RISE_PER_FOOT,
            g.rise / (g.inside_width / FT) / IN,
            "in",
            "HarbisonWalker's featheredge skewback is cut for a 4½ in arch rising 1½ in to "
            "the foot (brick-shapes.md); the model's rise is what the featheredge's slope "
            f"gives on this span, {g.rise / IN:.2f} in.",
        ),
    ]


def laying_rules(bricks: Sequence[Brick]) -> list[Check]:
    """The kiln checked as a mason would check it."""

    def named(found: Sequence[Brick]) -> str:
        if not found:
            return "none"
        first = ", ".join(f"{b.part} course {b.course}" for b in found[:3])
        return f"{len(found)}: {first}" + (" and others" if len(found) > 3 else "")

    over = [a for a, _ in laid.overlaps(bricks)]
    rows = (
        (
            "No two bricks in one place",
            over,
            "Blocks only: an arch brick and a skewback are checked in the solid.",
        ),
        (
            "No brick hanging",
            laid.unsupported(bricks),
            "A brick off the ground has its middle over what it rests on. This is how an "
            "opening with nothing to span it shows.",
        ),
        (
            "Every joint broken",
            laid.stacked(bricks),
            "No brick stands square on one brick of its own plan.",
        ),
    )
    return [
        Check(name, "none", named(found), "agrees" if not found else "differs", note)
        for name, found, note in rows
    ]


def _limit(part: str, material_id: str, rating: float) -> Check:
    """A brick against the rating; where it falls short, that the book fires this brick so."""
    check = brick_limit(part, material_id, rating)
    if check.verdict != "differs":
        return check
    said = (
        ' The book builds this kiln of 2300 °F insulating brick (Fig. 5-35: "2300 IFB WALLS '
        "AND ARCH\") and fires it to cone 10: over the brick's rating by its maker's figure."
    )
    return replace(check, note=check.note + said)


def read_log(kiln: FastFireKiln, logged: StokedFiring) -> tuple[Reading, ...]:
    """Each of the log's readings with the model's step at its time and the damper opening
    that would hold back the air the fire has no use for there."""
    g = FastFireGeometry.of(kiln)
    burning = fast_fire_heat.stoker(kiln)
    flue = g.chimney_inside**2
    out: list[Reading] = []
    for when, temperature in fast_fire_heat.log(kiln):
        s = next((x for x in logged.stokes if x.time >= when - 1.0), logged.stokes[-1])
        prod = burning.products(s.air_ratio)
        least, most = opening(s.fuel * prod.mass, prod.props(s.stack)[0], s.hold)
        out.append(Reading(when, temperature, s, (least / flue, most / flue)))
    return tuple(out)


def report(kiln: FastFireKiln, solid: FastFireSolid, limit_hours: float = 48.0) -> FastFireReport:
    """The kiln's report; each firing is given ``limit_hours`` to reach the rating."""
    g = solid.geometry
    bricks = fast_fire.bricks(kiln)
    rating = kiln.rating.temperature.kelvin()
    loss = fast_fire_heat.steady_loss(kiln, rating)
    own = fast_fire_heat.atmosphere(kiln).at(rating)
    ratios = sorted({*AIR_RATIOS, own})
    airs = tuple(fast_fire_heat.gas_path(kiln, rating, ratio) for ratio in ratios)
    path = airs[ratios.index(own)]
    firing = fast_fire_heat.fire(kiln, limit_hours=limit_hours)
    empty = fast_fire_heat.fire(kiln, loaded=False, limit_hours=limit_hours)
    paced = fast_fire_heat.fire(kiln, paced=True, limit_hours=limit_hours)
    has_log = bool(fast_fire_heat.log(kiln))
    logged = fast_fire_heat.fire(kiln, logged=True, limit_hours=limit_hours) if has_log else None
    readings = read_log(kiln, logged) if logged is not None else ()
    best = max(airs, key=lambda a: a.kept)
    space = g.shelf_long * g.setting_depth * (g.springing - g.floor)
    setting_check = (
        size_check(
            "The setting's space",
            si(kiln.printed.setting_space.quantity("[length] ** 3"), "ft**3"),
            space / FT3,
            "cu ft",
            "Read as the shelves' plan to the side walls' top; "
            f"the chamber itself is {g.chamber_volume / FT3:.1f} cu ft.",
        )
        if kiln.printed.setting_space is not None
        else within_check(
            "The setting's space",
            12.0,
            16.0,
            space / FT3,
            "cu ft",
            "p.140: \"a 12 to 16cu.ft kiln\". Read as the shelves' plan to the side walls' "
            f"top; the chamber itself is {g.chamber_volume / FT3:.1f} cu ft.",
        )
    )
    checks = [
        *count_checks(kiln, bricks),
        setting_check,
        *firing_checks(kiln, firing, paced, logged, readings),
    ]
    faces = (
        ("walls and arch", kiln.chamber.material),
        ("door", kiln.door.material),
        ("firebox", kiln.foundation.material),
        ("bag walls", kiln.bag_wall.material),
    )
    rules = [
        *draft_rules(g),
        draft_rate_check(
            path,
            g.channel_length + 2 * (g.crown - g.floor) + g.setting_depth,
            g.chimney_height,
            "along a firebox, up to the arch, down to the floor and back under the first "
            "shelves, then up the chimney",
        ),
        *shape_rules(g),
        *laying_rules(bricks),
        Check(
            "Holds its rated temperature",
            f"{fahrenheit(rating):.0f} °F on the air the chimney draws there, fired as the "
            f"design fires it (air ratio {path.air_ratio:g})",
            f"keeps {path.kept / 1000:.1f} kW of a {path.heat / 1000:.0f} kW fire, loses "
            f"{loss.total / 1000:.1f} kW",
            "agrees" if path.kept > loss.total else "differs",
            f"{(path.kept - loss.total) / 1000:.1f} kW is left to heat ware and brick. Fired "
            f"neutral it would keep {best.kept / 1000:.1f} kW. The air is the most the "
            "chimney draws, warmed through; the bed on the grates is left out.",
        ),
        cone_check(
            kiln.rating.cone.text(),
            firing,
            empty,
            "Flat out: nothing held back, the wood keeping pace with the air.",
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
        *(_limit(part, value.text(), rating) for part, value in faces),
    ]
    counts = tuple((name, laid.count(bricks, part)) for part, name in PARTS)
    door_check = check_bricked_door(
        BrickedDoorSpec(
            opening_width_m=g.door,
            opening_height_m=g.door_courses * g.wide,
            door_thickness_m=g.thick,
            door_material=kiln.door.material.text(),
            brick_length_m=g.brick,
            brick_width_m=g.wide,
            brick_thickness_m=g.thick,
            course_orientation="rowlock",
            opening_area_reduction_m2=g.door_hole**2,
        )
    )
    return FastFireReport(
        kiln,
        g,
        tuple(laid.bill(bricks)),
        counts,
        weights(kiln, bricks),
        tuple(checks),
        tuple(rules),
        loss,
        path,
        airs,
        firing,
        empty,
        paced,
        logged,
        readings,
        by_holds(kiln, rating, own),
        door_check=door_check,
    )


def by_holds(kiln: FastFireKiln, chamber: float, air_ratio: float) -> tuple[Hold, ...]:
    """The kiln settled at a temperature (K) with its mouths and its damper each open by each
    of ``OPEN``'s shares, the wide-open kiln first."""
    return tuple(
        Hold(
            mouths,
            damper,
            fast_fire_heat.gas_path(kiln, chamber, air_ratio, mouths=mouths, damper=damper),
            fast_fire_heat.mouths_glow(kiln, chamber, mouths),
        )
        for mouths in OPEN
        for damper in OPEN
    )


def heat_chart(kiln: FastFireKiln, result: FastFireReport) -> Figure:
    """The loss against chamber temperature beside what the fire flat out leaves in the kiln
    (read from the flat-out firing's own record), and the firing's climb."""
    stokes = result.firing.stokes
    chambers = [s.chamber for s in stokes]
    kept = [s.kept for s in stokes]
    return chart(
        lambda t: fast_fire_heat.steady_loss(kiln, t),
        kiln.site.ambient.kelvin(),
        kiln.rating.temperature.kelvin(),
        result.firing,
        result.empty,
        lambda t: float(np.interp(t, chambers, kept)),
        "what the fire flat out leaves in the kiln",
    )
