"""A kiln's heat, whatever its shape or fuel: what its shell loses, and how it climbs.

The shell is a set of regions, each a wall of one or more layers (a hot face and what backs it)
whose area grows from the hot face outward. The steady loss is ASTM C680's method
(``thermal.wall``); the climb is the transient wall (``thermal.transient``), stepped a minute at
a time. Each minute the chamber's temperature is the one at which the heat the source leaves in
the kiln equals the heat going into the hot faces and the load. The hot faces are taken at the
chamber's temperature.

A source is what heats the kiln: elements, whose every watt stays in it, or a flame, whose
products leave at the chamber's temperature and carry the rest of the fuel's heat up the flue.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from scipy.optimize import brentq

from kilndesigner import library
from kilndesigner.resolved.model import Load
from kilndesigner.thermal.surface import Surface
from kilndesigner.thermal.transient import HeatCapacity, Layer, TransientWall
from kilndesigner.thermal.wall import Slab, WallResult, solve_wall
from kilndesigner.units import parse_quantity, si

STEP_SECONDS = 60.0
HOTTEST = 3000.0  # K: no kiln's chamber is looked for above this


@dataclass(frozen=True)
class Backing:
    """A layer behind a region's hot face: a backup brick, or a door closed against a wall."""

    material: library.Material
    thickness: float  # m


@dataclass(frozen=True)
class Region:
    """One piece of the shell: a hot-face layer, and any layers behind it, whose area grows from
    the hot face outward. ``area`` takes the depth from the hot face through all the layers."""

    name: str
    material: library.Material
    thickness: float  # m, the hot-face layer's
    area: Callable[[float], float]  # m² at a depth (m) from the hot face
    surface: Surface  # what its outside face stands in: still air, or the ground
    behind: tuple[Backing, ...] = ()  # hot side first

    @property
    def depth(self) -> float:
        """The whole thickness, hot face to outside face (m)."""
        return self.thickness + sum(b.thickness for b in self.behind)

    @property
    def _layers(self) -> tuple[Backing, ...]:
        return (Backing(self.material, self.thickness), *self.behind)

    @property
    def slabs(self) -> list[Slab]:
        """The layers for the steady solver, hot face first."""
        if len(self._layers) == 1:
            return [Slab(self.name, self.thickness, self.material.k)]
        return [
            Slab(f"{self.name}: {b.material.id}", b.thickness, b.material.k) for b in self._layers
        ]

    @property
    def layers(self) -> list[Layer]:
        """The layers for the transient solver, hot face first."""
        out: list[Layer] = []
        for b in self._layers:
            heat = b.material.specific_heat
            if heat is None:
                raise ValueError(
                    f"{b.material.id} has no sourced specific heat, so its firing can't be worked"
                )
            out.append(
                Layer(
                    self.name,
                    b.thickness,
                    b.material.k,
                    si(parse_quantity(b.material.density, "[mass] / [length] ** 3"), "kg/m**3"),
                    HeatCapacity(*heat.to_points()),
                )
            )
        return out


@dataclass(frozen=True)
class SteadyLoss:
    """The heat the shell loses with the chamber held at one temperature."""

    chamber: float  # K
    parts: dict[str, WallResult]

    @property
    def total(self) -> float:
        """W"""
        return sum(r.heat_flow for r in self.parts.values())


def steady(regions: Sequence[Region], chamber: float, ambient: float) -> SteadyLoss:
    return SteadyLoss(
        chamber,
        {r.name: solve_wall(r.slabs, chamber, ambient, r.surface, area=r.area) for r in regions},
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


def charge(load: Load) -> Charge:
    material = library.material(load.material.text())
    heat = material.specific_heat
    if heat is None:
        raise ValueError(f"{material.id} has no sourced specific heat to stand for the load")
    mass = sum(si(v.quantity("[mass]"), "kg") for v in (load.ware, load.shelves))
    return Charge(mass, HeatCapacity(*heat.to_points()))


class Source(Protocol):
    """What heats the kiln."""

    @property
    def gross(self) -> float:
        """W as bought: the elements' power, or the fuel's heat as it is burned."""
        ...

    def kept(self, chamber: float) -> float:
        """W left in the kiln with the chamber at a temperature (K)."""
        ...


@dataclass(frozen=True)
class Elements:
    """Electric elements: all their power stays in the kiln."""

    gross: float

    def kept(self, chamber: float) -> float:
        return self.gross


@dataclass(frozen=True)
class FiringPoint:
    time: float  # s
    chamber: float  # K
    surface: float  # K, the first region's outside face
    stored: float  # W going into the shell
    lost: float  # W leaving the outside faces
    load: float  # W going into the ware and shelves
    flue: float = 0.0  # W leaving with the flame's products


@dataclass(frozen=True)
class Firing:
    """A kiln fired with its source full on from cold, empty or with its load."""

    power: float  # W, the source's gross input
    target: float  # K
    load_mass: float  # kg; 0 for the empty kiln
    points: tuple[FiringPoint, ...]

    @property
    def reached(self) -> bool:
        return self.points[-1].chamber >= self.target

    @property
    def time_to_target(self) -> float | None:
        """Seconds, or None where the source can't bring the kiln to its target."""
        return self.points[-1].time if self.reached else None

    @property
    def final_rate(self) -> float:
        """The climb over the last 100 K before the end, K/h: what a cone's last stretch needs."""
        end = self.points[-1]
        start = next(p for p in self.points if p.chamber >= end.chamber - 100.0)
        if end.time == start.time:
            return 0.0
        return (end.chamber - start.chamber) / (end.time - start.time) * 3600.0


def fire(
    regions: Sequence[Region],
    source: Source,
    *,
    ambient: float,
    target: float,
    held: Charge | None = None,
    inside: Sequence[Charge] = (),
    limit_hours: float = 24.0,
) -> Firing:
    """The climb from cold with the source full on, to the target or the time limit.

    ``held`` is the load. ``inside`` are parts of the kiln that stand wholly within the hot gas
    (a floor slab over its flues): they lose nothing outward, and take their heat as the load
    does, counted with the shell's.
    """
    walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regions]
    points = [FiringPoint(0.0, ambient, ambient, 0.0, 0.0, 0.0)]
    steps = round(limit_hours * 3600.0 / STEP_SECONDS)
    for step in range(1, steps + 1):
        results = [w.prepare(STEP_SECONDS) for w in walls]
        lines = [w.heat_in_line(STEP_SECONDS) for w in walls]
        offset = float(sum(a for a, _ in lines))
        slope = float(sum(b for _, b in lines))
        before = points[-1].chamber

        def spare(
            t: float, before: float = before, offset: float = offset, slope: float = slope
        ) -> float:
            """J the source leaves in the kiln this step, less what the shell and load take."""
            taken = held.taken(before, t) if held is not None else 0.0
            taken += sum(part.taken(before, t) for part in inside)
            return source.kept(t) * STEP_SECONDS - offset - slope * t - taken

        low, high = ambient - 1.0, before + 10.0
        while spare(high) > 0.0 and high < HOTTEST:
            high = min(HOTTEST, high + 2.0 * (high - before))
        if spare(high) > 0.0:
            raise ValueError(f"the chamber would pass {HOTTEST:.0f} K: the source is far too big")
        chamber = brentq(spare, low, high, xtol=1e-10)
        assert isinstance(chamber, float)
        outcomes = [result(chamber) for result in results]
        for wall, outcome in zip(walls, outcomes, strict=True):
            wall.commit(chamber, outcome.surface)
        taken = held.taken(before, chamber) if held is not None else 0.0
        within = sum(part.taken(before, chamber) for part in inside)
        points.append(
            FiringPoint(
                step * STEP_SECONDS,
                chamber,
                outcomes[0].surface,
                (sum(o.stored for o in outcomes) + within) / STEP_SECONDS,
                sum(o.heat_out for o in outcomes) / STEP_SECONDS,
                taken / STEP_SECONDS,
                source.gross - source.kept(chamber),
            )
        )
        if chamber >= target:
            break
    return Firing(source.gross, target, held.mass if held else 0.0, tuple(points))
