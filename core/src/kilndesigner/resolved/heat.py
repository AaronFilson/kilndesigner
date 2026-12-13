"""The heat a round electric kiln loses, and how fast its elements can fire it.

The shell is cut into three pieces along the mitres from each inside edge to the outside edge
above it: the ring wall, the lid and the floor. The three fill the shell exactly, and each is a
wall whose area grows with depth, which is what ``firing`` takes. Heat crossing the mitres is
left out: the usual one-dimensional treatment of a box's edges.

The hot face is taken at the chamber's temperature: the elements lie in the wall and radiate
across the chamber, and no film stands between them and the brick.
"""

from __future__ import annotations

from collections.abc import Callable

from kilndesigner import library
from kilndesigner.resolved import firing
from kilndesigner.resolved.firing import (
    STEP_SECONDS,
    Charge,
    Elements,
    Firing,
    FiringPoint,
    Region,
    SteadyLoss,
)
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.resolved.round_electric import Geometry
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.units import si

__all__ = [
    "STEP_SECONDS",
    "Charge",
    "Firing",
    "FiringPoint",
    "Region",
    "SteadyLoss",
    "charge",
    "fire_at_full_power",
    "regions",
    "steady_loss",
]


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


def steady_loss(kiln: RoundElectricKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def charge(kiln: RoundElectricKiln) -> Charge:
    return firing.charge(kiln.load)


def fire_at_full_power(
    kiln: RoundElectricKiln, *, loaded: bool = True, limit_hours: float = 24.0
) -> Firing:
    """The kiln's climb with the elements full on, to its rated temperature."""
    return firing.fire(
        regions(kiln),
        Elements(si(kiln.elements.power.quantity("[power]"), "W")),
        ambient=kiln.site.ambient.kelvin(),
        target=kiln.rating.temperature.kelvin(),
        held=charge(kiln) if loaded else None,
        limit_hours=limit_hours,
    )
