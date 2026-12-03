"""The heat a box gas kiln loses, what its flame leaves in it, and how it climbs.

**The shell.** Five regions: the two side walls, the back wall, the door, the arch and the base
under the flue channels. Each is a wall whose area grows from its hot face outward along the
mitres to the outside corners, by the thicknesses of the walls it meets. Heat crossing the mitres
is left out, the usual one-dimensional treatment of a box's edges. The base's hot face is the
flue channels' floor, taken at the chamber's temperature (the gases leave through them), and its
underside is taken to stand in still air, as on a stand or blocks: on a slab on the ground it
would lose less. The floor slab stands wholly inside the hot gas: it loses nothing outward and
takes its heat as the load does.

**The flame.** The gas burns at the design's air ratio; its products are Cantera's equilibrium
mixture (GRI-Mech 3.0), which ``v2.heat.gas`` tabulates. The chamber is taken as well stirred:
the products leave at the chamber's temperature, so of each kilogram of fuel the kiln keeps

    q(T) = H_reactants − m_products · h_products(T)

and the rest goes up the flue. The burners' rating is on the gas's higher heating value.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved import firing
from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry
from kilndesigner.resolved.firing import Charge, Firing, Region, SteadyLoss
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import burners, gas

BTU_HR = 0.29307107  # W
FUELS = {"natural-gas": gas.natural_gas, "propane": gas.propane}


def regions(kiln: BoxGasKiln) -> tuple[Region, ...]:
    g = BoxGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    ends = g.wall + g.door  # the two walls a side wall, the arch or the base runs between
    up_down = g.arch + g.base
    plan = g.outside_width * g.outside_depth
    tall = StillAirSurface("vertical", g.crown - g.bottom, brick)
    wall = library.material(kiln.chamber.material.text())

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
            lambda x: 2 * face(g.depth, g.height, ends, up_down, g.wall)(x),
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
            face(g.width, g.height, 2 * g.wall, up_down, g.door, g.segment_area),
            tall,
        ),
        Region(
            "arch",
            library.material(kiln.arch.material.text()),
            g.arch,
            face(g.arch_length, g.depth, 2 * g.wall, ends, g.arch),
            # A face up: L = area / perimeter
            StillAirSurface("facing_up", plan / (2 * (g.outside_width + g.outside_depth)), brick),
        ),
        Region(
            "base",
            library.material(kiln.hearth.material.text()),
            g.base,
            face(g.width, g.depth, 2 * g.wall, ends, g.base),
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
    volume = g.width * (g.depth - 2 * g.gap) * g.slab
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


def burner_rating(kiln: BoxGasKiln) -> float:
    """One burner's input (W, on the higher heating value) at the design's gas pressure, from
    its maker's published ratings: on natural gas the one rating Olsen gives, carried to another
    low pressure through the same orifice by √pressure (p.216); on propane the maker's curve."""
    b = kiln.burners
    curve = burners.curve(b.model.text())
    psi = si(b.pressure.quantity("[pressure]"), "psi")
    if b.fuel.text() == "natural-gas":
        if curve.natural_gas is None:
            raise ValueError(f"{curve.model} has no published rating on natural gas")
        in_wc, btu_hr = curve.natural_gas
        at = in_wc / burners.IN_WC_PER_PSI
        # At the published pressure the rating is the published one, to the last BTU
        rated = btu_hr
        if not math.isclose(psi, at, rel_tol=1e-4):
            rated = burners.carried(btu_hr, at, psi, "natural_gas")
    else:
        rated = curve.at(psi)
    return rated * BTU_HR


def flame(kiln: BoxGasKiln) -> Flame:
    b = kiln.burners
    name = b.fuel.text()
    if name not in FUELS:
        raise ValueError(f"no fuel {name!r}; the fuels worked are: {', '.join(sorted(FUELS))}")
    fuel = FUELS[name]()
    gross = burner_rating(kiln) * (len(b.left) + len(b.right))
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
