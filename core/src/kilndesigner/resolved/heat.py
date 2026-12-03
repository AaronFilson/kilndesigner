"""The heat a round electric kiln loses, and how fast its elements can fire it.

The shell is cut into three pieces along the mitres from each inside edge to the outside edge
above it: the ring wall, the lid and the floor. The three fill the shell exactly, and each is a
layered wall whose area grows with depth, which is what the steady solver (ASTM C680's method,
``thermal.wall``) and the transient one (``thermal.transient``) take. Heat crossing the mitres is
left out: the usual one-dimensional treatment of a box's edges.

The hot face is taken at the chamber's temperature: the elements lie in the wall and radiate
across the chamber, and no film stands between them and the brick.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.resolved.round_electric import Geometry
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer, TransientWall
from kilndesigner.thermal.wall import Slab, WallResult, solve_wall
from kilndesigner.units import parse_quantity, si

STEP_SECONDS = 60.0
LOAD_PASSES = 6  # the load's balance settles to well under a joule in three


@dataclass(frozen=True)
class Region:
    """One piece of the shell: a single layer whose area grows from its hot face outward."""

    name: str
    material: library.Material
    thickness: float  # m
    area: Callable[[float], float]  # m² at a depth (m) from the hot face
    surface: StillAirSurface

    @property
    def slab(self) -> Slab:
        return Slab(self.name, self.thickness, self.material.k)

    @property
    def layer(self) -> Layer:
        heat = self.material.specific_heat
        if heat is None:
            raise ValueError(
                f"{self.material.id} has no sourced specific heat, so its firing can't be worked"
            )
        return Layer(
            self.name,
            self.thickness,
            self.material.k,
            si(parse_quantity(self.material.density, "[mass] / [length] ** 3"), "kg/m**3"),
            HeatCapacity(*heat.to_points()),
        )


def regions(kiln: RoundElectricKiln) -> tuple[Region, Region, Region]:
    """The ring wall, the lid and the floor, each with its area at depth and its outside face."""
    g = Geometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()

    def wall_area(x: float) -> float:
        height = g.depth + x * (g.floor + g.lid) / g.wall
        return g.perimeter(g.inner_apothem + x) * height

    def slab_area(thickness: float) -> Callable[[float], float]:
        return lambda x: g.plan_area(g.inner_apothem + x * g.wall / thickness)

    plan_out = g.plan_area(g.outer_apothem)
    # A face up: L = area / perimeter. A face down: 2R/π of the disc of the same area (Jaffer).
    up = plan_out / g.perimeter(g.outer_apothem)
    down = 2 * (plan_out / 3.141592653589793) ** 0.5 / 3.141592653589793
    return (
        Region(
            "wall",
            library.material(kiln.chamber.material.text()),
            g.wall,
            wall_area,
            StillAirSurface("vertical", g.height, kiln.shell.wall_emissivity.number()),
        ),
        Region(
            "lid",
            library.material(kiln.lid.material.text()),
            g.lid,
            slab_area(g.lid),
            StillAirSurface("facing_up", up, brick),
        ),
        Region(
            "floor",
            library.material(kiln.floor.material.text()),
            g.floor,
            slab_area(g.floor),
            StillAirSurface("facing_down", down, brick),
        ),
    )


@dataclass(frozen=True)
class SteadyLoss:
    """The heat the shell loses with the chamber held at one temperature."""

    chamber: float  # K
    parts: dict[str, WallResult]

    @property
    def total(self) -> float:
        """W"""
        return sum(r.heat_flow for r in self.parts.values())


def steady_loss(kiln: RoundElectricKiln, chamber: float) -> SteadyLoss:
    ambient = kiln.site.ambient.kelvin()
    return SteadyLoss(
        chamber,
        {
            r.name: solve_wall([r.slab], chamber, ambient, r.surface, area=r.area)
            for r in regions(kiln)
        },
    )


@dataclass(frozen=True)
class Charge:
    """The ware and shelves as one mass at the chamber's temperature.

    Real ware lags the chamber, so it takes its heat later than this says: the chamber of a real
    kiln climbs a little faster early on and the ware finishes a little behind it.
    """

    mass: float  # kg
    heat: HeatCapacity

    def taken(self, start: float, end: float) -> float:
        """J to bring the charge from one temperature to another."""
        return self.mass * (self.heat.enthalpy(end) - self.heat.enthalpy(start))


def charge(kiln: RoundElectricKiln) -> Charge:
    material = library.material(kiln.load.material.text())
    heat = material.specific_heat
    if heat is None:
        raise ValueError(f"{material.id} has no sourced specific heat to stand for the load")
    mass = sum(si(v.quantity("[mass]"), "kg") for v in (kiln.load.ware, kiln.load.shelves))
    return Charge(mass, HeatCapacity(*heat.to_points()))


@dataclass(frozen=True)
class FiringPoint:
    time: float  # s
    chamber: float  # K
    surface: float  # K, the ring wall's outside face
    stored: float  # W going into the brick
    lost: float  # W leaving the outside faces
    load: float  # W going into the ware and shelves


@dataclass(frozen=True)
class Firing:
    """A kiln fired at full power from cold, empty or with its load."""

    power: float  # W
    target: float  # K
    load_mass: float  # kg; 0 for the empty kiln
    points: tuple[FiringPoint, ...]

    @property
    def reached(self) -> bool:
        return self.points[-1].chamber >= self.target

    @property
    def time_to_target(self) -> float | None:
        """Seconds, or None where the elements can't bring the kiln to its target."""
        return self.points[-1].time if self.reached else None

    @property
    def final_rate(self) -> float:
        """The climb over the last 100 K before the end, K/h: what a cone's last stretch needs."""
        end = self.points[-1]
        start = next(p for p in self.points if p.chamber >= end.chamber - 100.0)
        if end.time == start.time:
            return 0.0
        return (end.chamber - start.chamber) / (end.time - start.time) * 3600.0


def fire_at_full_power(
    kiln: RoundElectricKiln, *, loaded: bool = True, limit_hours: float = 24.0
) -> Firing:
    """The kiln's climb with the elements full on, to its rated temperature.

    Each minute the chamber's temperature is the one at which the heat going into the three hot
    faces, and into the load if there is one, equals the elements' power.
    """
    ambient = kiln.site.ambient.kelvin()
    power = si(kiln.elements.power.quantity("[power]"), "W")
    target = kiln.rating.temperature.kelvin()
    held = charge(kiln) if loaded else None
    walls = [
        TransientWall([r.layer], r.surface, ambient, ambient, area=r.area) for r in regions(kiln)
    ]
    points = [FiringPoint(0.0, ambient, ambient, 0.0, 0.0, 0.0)]
    steps = round(limit_hours * 3600.0 / STEP_SECONDS)
    for step in range(1, steps + 1):
        results = [w.prepare(STEP_SECONDS) for w in walls]
        lines = [w.heat_in_line(STEP_SECONDS) for w in walls]
        offset = sum(a for a, _ in lines)
        slope = sum(b for _, b in lines)
        before = points[-1].chamber
        chamber = float((power * STEP_SECONDS - offset) / slope)
        taken = 0.0
        if held is not None:
            # The load's heat is not a straight line in temperature, so the balance is closed by
            # repeating it with the load's mean heat capacity over the step.
            capacity = held.taken(before, before + 1.0)
            for _ in range(LOAD_PASSES):
                chamber = float(
                    (power * STEP_SECONDS - offset + capacity * before) / (slope + capacity)
                )
                taken = held.taken(before, chamber)
                if abs(chamber - before) > 1e-9:
                    capacity = taken / (chamber - before)
        outcomes = [result(chamber) for result in results]
        for wall, outcome in zip(walls, outcomes, strict=True):
            wall.commit(chamber, outcome.surface)
        points.append(
            FiringPoint(
                step * STEP_SECONDS,
                chamber,
                outcomes[0].surface,
                sum(o.stored for o in outcomes) / STEP_SECONDS,
                sum(o.heat_out for o in outcomes) / STEP_SECONDS,
                taken / STEP_SECONDS,
            )
        )
        if chamber >= target:
            break
    return Firing(power, target, held.mass if held else 0.0, tuple(points))
