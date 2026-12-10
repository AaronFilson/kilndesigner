"""The heat a box gas kiln loses, what its flame leaves in it, and how it climbs.

**The shell.** Six regions: the two side walls, the port blocks let into them, the back wall,
the door, the arch and the base under the flue channels. Each is a wall whose area grows from
its hot face outward along the mitres to the outside corners, by the thicknesses of the walls it
meets (the door's by its lap). Heat crossing the mitres is left out, the usual one-dimensional
treatment of a box's edges. The arch is taken at its ring's thickness all over: the skewbacks'
extra brick at the haunches and the level fill over the arch are left out, so the arch's loss is
an upper bound. The door surround is the walls' brick and counts with the walls: the hot faces
run from the door to the back wall. The base's hot face is the flue channels' floor, taken
at the chamber's temperature (the gases leave through them), and its underside is taken to stand
in still air, as on a stand or blocks: on a slab on the ground it would lose less. The floor slab
stands wholly inside the hot gas: it loses nothing outward and takes its heat as the load does.
Left out: what radiates out of open ports and spy holes, and the chimney's own loss (its gases
have already left the chamber).

**The flame.** Forced-air burners are throttled to the design's firing rate, heat for each
cubic foot of chamber; the maker's rating is only the most each can give. The gas burns at the
design's air ratio; its products are Cantera's equilibrium mixture (GRI-Mech 3.0), which
``v2.heat.gas`` tabulates. The chamber is taken as well stirred: the products leave at the
chamber's temperature, so of each kilogram of fuel the kiln keeps

    q(T) = H_reactants − m_products · h_products(T)

and the rest goes up the flue. Inputs are on the gas's higher heating value.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

import yaml

from kilndesigner import library
from kilndesigner.resolved import firing
from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry
from kilndesigner.resolved.firing import Charge, Firing, Region, SteadyLoss
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import gas

BTU_HR = 0.29307107  # W
CFM = 0.3048**3 / 60  # m³/s
FUELS = {"natural-gas": gas.natural_gas, "propane": gas.propane}


def regions(kiln: BoxGasKiln) -> tuple[Region, ...]:
    g = BoxGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    long = g.door_to_back  # the hot faces run from the door to the back wall
    up_down = g.arch + g.base
    plan = g.outside_width * g.body_length
    tall = StillAirSurface("vertical", g.top - g.bottom, brick)
    wall = library.material(kiln.chamber.material.text())
    blocks = len(g.ports) * g.block**2  # the port blocks' faces, taken out of the side walls

    def face(
        a: float, b: float, grow_a: float, grow_b: float, t: float, extra: float = 0.0
    ) -> Callable[[float], float]:
        """A rectangular hot face a × b, each side growing to its outside length through t."""
        return lambda x: (a + x * grow_a / t) * (b + x * grow_b / t) + extra

    return (
        Region(
            "side walls",
            wall,
            g.wall,
            lambda x: 2 * face(long, g.height, g.wall, up_down, g.wall)(x) - blocks,
            tall,
        ),
        Region(
            "port blocks",
            library.material(kiln.burners.block_material.text()),
            g.wall,
            lambda x: blocks,
            tall,
        ),
        Region(
            "back wall",
            wall,
            g.wall,
            face(g.width, g.height, 2 * g.wall, up_down, g.wall, g.segment_area),
            tall,
        ),
        Region(
            "door",
            library.material(kiln.door.material.text()),
            g.door,
            # Its outside face is the door's own: the laps at the sides, below and over the crown
            face(g.width, g.height, 2 * g.lap, g.lap + g.top_lap, g.door, g.segment_area),
            tall,
        ),
        Region(
            "arch",
            library.material(kiln.arch.material.text()),
            g.arch,
            face(g.arch_length, long, 2 * g.wall, g.wall, g.arch),
            # A face up: L = area / perimeter
            StillAirSurface("facing_up", plan / (2 * (g.outside_width + g.body_length)), brick),
        ),
        Region(
            "base",
            library.material(kiln.hearth.material.text()),
            g.base,
            face(g.width, long, 2 * g.wall, g.wall, g.base),
            # A face down: 2R/π of the disc of the same area (Jaffer)
            StillAirSurface("facing_down", 2 * math.sqrt(plan / math.pi) / math.pi, brick),
        ),
    )


def steady_loss(kiln: BoxGasKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def floor_slab(kiln: BoxGasKiln) -> Charge:
    """The floor slab's own heat: it stands in the hot gas, over its flues."""
    g = BoxGeometry.of(kiln)
    material = library.material(kiln.hearth.material.text())
    heat = material.specific_heat
    if heat is None:
        raise ValueError(f"{material.id} has no sourced specific heat, so the slab can't be fired")
    density = si(parse_quantity(material.density, "[mass] / [length] ** 3"), "kg/m**3")
    volume = g.width * (g.depth - g.gap) * g.slab
    return Charge(volume * density, HeatCapacity(*heat.to_points()))


@dataclass(frozen=True)
class Flame:
    """The burners full on: fuel at a steady rate, its products leaving at the chamber's
    temperature."""

    gross: float  # W, on the higher heating value
    fuel_rate: float  # kg/s
    products: gas.Products

    def kept(self, chamber: float) -> float:
        return self.fuel_rate * self.products.released(chamber)

    def available(self, chamber: float) -> float:
        """The share of the fuel's higher heating value the kiln keeps at a temperature."""
        return self.products.released(chamber) / self.products.fuel.hhv


@dataclass(frozen=True)
class PowerBurner:
    """A forced-air burner as its maker rates it."""

    model: str
    most: float  # W, on the higher heating value: the most it gives
    blower: float  # m³/s of air at the room's conditions, the blower's rating


@cache
def _power_burners() -> dict[str, Any]:
    text = resources.files("kilndesigner.data").joinpath("gas.yaml").read_text(encoding="utf-8")
    data: Any = yaml.safe_load(text)
    return data["power_burners"]["models"]


def power_burner(model: str) -> PowerBurner:
    """A forced-air burner's published rating (data/gas.yaml)."""
    spec = _power_burners().get(model)
    if spec is None:
        held = ", ".join(sorted(_power_burners()))
        raise ValueError(f"no published rating for the forced-air burner {model!r}; held: {held}")
    return PowerBurner(model, float(spec["btu_hr"]) * BTU_HR, float(spec["blower_cfm"]) * CFM)


def burner_count(kiln: BoxGasKiln) -> int:
    return len(kiln.burners.left) + len(kiln.burners.right)


def design_input(kiln: BoxGasKiln) -> float:
    """The heat the burners put in at full fire (W, on the higher heating value): the design's
    firing rate over the chamber's volume."""
    rate = si(kiln.burners.firing_rate.quantity("[power] / [length] ** 3"), "W/m**3")
    return rate * BoxGeometry.of(kiln).chamber_volume


def flame(kiln: BoxGasKiln) -> Flame:
    """The burners at the design's full fire. A burner asked for more than its maker's rating
    is refused."""
    b = kiln.burners
    name = b.fuel.text()
    if name not in FUELS:
        raise ValueError(f"no fuel {name!r}; the fuels worked are: {', '.join(sorted(FUELS))}")
    fuel = FUELS[name]()
    count = burner_count(kiln)
    if not count:
        raise ValueError("a gas kiln needs a burner")
    gross = design_input(kiln)
    burner = power_burner(b.model.text())
    if gross / count > burner.most:
        raise ValueError(
            f"each {burner.model} would have to give {gross / count / BTU_HR:,.0f} BTU/hr, more "
            f"than its rated {burner.most / BTU_HR:,.0f}"
        )
    products = gas.products(fuel, b.air_ratio.number(), kiln.site.ambient.kelvin())
    return Flame(gross, gross / fuel.hhv, products)


def fire(kiln: BoxGasKiln, *, loaded: bool = True, limit_hours: float = 24.0) -> Firing:
    """The kiln's climb with the burners full on, to its rated temperature."""
    return firing.fire(
        regions(kiln),
        flame(kiln),
        ambient=kiln.site.ambient.kelvin(),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        inside=(floor_slab(kiln),),
        limit_hours=limit_hours,
    )
