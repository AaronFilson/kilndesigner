"""The gas's path through a box gas kiln, burner port to chimney top, and the pressures on it.

**The path** (Olsen p.136, Fig. 5-19). The left wall's burners fire across the space in front
of the setting, the right wall's across the space behind it, so the flames turn the same way
round the setting. The shelves fill the setting's plan, so the gases pass round it, in the
clearance between the setting and the walls, down to the floor. They leave by the slot across
the front of the floor slab, turn under the slab into the channels, run under the floor and the
back wall to the collecting channel, and rise in the chimney behind the back wall.

**What moves it.** The burners are forced-air burners: each one's blower brings all its air, so
the chimney doesn't have to draw it in (combustion-and-masonry.md §3.3). What the chimney does is
set the chamber's pressure. The balance is the project's own draft solver (``v2.heat.draft``):
each hot column's buoyancy against Darcy friction (Clamond's Colebrook, by ``fluids``) and
Idelchik's fittings, with Cantera's gas densities and viscosities. At the design's flow the
chimney's lift less the path's losses is the suction it would put on the chamber with the damper
open; the damper takes that up to hold the chamber at the room's pressure.

**The chimney's own heat** (``chimney``). The gases enter the chimney at the chamber's
temperature and cool against its walls on the way up, so each piece of it lifts and rubs at its
own temperature. Warmed through, as after a long hold, the walls take only what they conduct
to the air; cold, at the start of a firing, they take far more and the chimney lifts less.

**What it leaves out**, each of which makes the real suction weaker than this says: the gases
are taken at the chamber's temperature through the flues under the floor (no cooling before the
stack); the ware and shelves' own resistance to cross-flow is left out (no source gives a
setting's, fittings-and-kiln-convection.md §2); the gas from the outer channels is taken to
share the collecting channel evenly with the middle one's.

**Heat to the ware along the path** is given as two coefficients in the clearance round the
setting at the rated temperature: convection (laminar flow between plates or Gnielinski, as
``v2.heat.zone.passage_h``) and the gas's own radiation (Bordbar's 2014 weighted-sum-of-grey-gases
set for the products' H₂O and CO₂, over a mean beam length 3.6 V/A, radiation-exchange.md),
linearised about the chamber's temperature: h_r = 4 ε_g σ T³.
"""

from __future__ import annotations

from dataclasses import dataclass

from scipy.optimize import brentq

from kilndesigner import library
from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry
from kilndesigner.resolved.box_gas_heat import Flame, burner_count, flame, power_burner
from kilndesigner.resolved.chimney import Settled, Stack, Warming
from kilndesigner.v2.heat import draft, gasrad
from kilndesigner.v2.heat.zone import passage_h

SIGMA = 5.670374419e-8  # W/(m²·K⁴)
ZONES = ("chamber", "flue")
CLEARANCE = "round the setting"
CHIMNEY = "chimney"
CHIMNEY_HEIGHT = "chimney, its height"
PIECES = 4  # the chimney's, up its height
FIRST_MINUTE = 60.0  # s: a cold chimney is taken a minute after the gases reach it


@dataclass(frozen=True)
class Leg:
    """One piece of the path at the design's flow."""

    name: str
    zone: str
    area: float  # m², all its branches together; 0 for a column
    velocity: float  # m/s
    buoyancy: float  # Pa, a column's lift (+) or drag (−)
    loss: float  # Pa


@dataclass(frozen=True)
class GasPath:
    """The path with the chamber at one temperature and the burners at the design's full fire."""

    chamber: float  # K
    air_ratio: float  # the design's
    fuel: float  # kg/s
    air: float  # kg/s at the design's air ratio
    legs: tuple[Leg, ...]
    surplus: float  # Pa: the chimney's lift less the path's losses, which the damper takes up
    blower_air: float  # m³/s of room air each burner's blower must bring
    blower_rating: float  # m³/s, the maker's
    residence: float  # s in the chamber, taken empty
    flame_temperature: float  # K, adiabatic at the design's air ratio
    clearance_velocity: float  # m/s round the setting
    convection: float  # W/(m²·K) in the clearance
    gas_emissivity: float
    radiation: float  # W/(m²·K), the gas's own, linearised
    stack: float = 0.0  # K, the gas's mean up the chimney
    top: float = 0.0  # K, the gas leaving the chimney

    @property
    def gas(self) -> float:
        return self.air + self.fuel


def _clearance(g: BoxGeometry) -> tuple[float, float]:
    """The clearance round the setting: its plan area (m²) and its wetted edge (m)."""
    area = g.width * g.depth - g.setting_width * g.setting_depth
    if area <= 0:
        raise ValueError("the setting fills the chamber: the gases have no way past it")
    return area, 2 * (g.width + g.depth) + 2 * (g.setting_width + g.setting_depth)


def stack(kiln: BoxGasKiln) -> Stack:
    """The chimney as the heat model takes it, from the channels' middle to its top: its
    front is the kiln's back wall up to the arch's top. The foot of it, below the floor,
    stands in the base and is taken as chimney wall."""
    g = BoxGeometry.of(kiln)
    under = g.slab + g.flue_height / 2
    return Stack(
        g.chimney_height + under,
        g.chimney_width,
        g.chimney_depth,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        shared=g.chimney_width,
        shared_to=g.top + under,
        pieces=PIECES,
    )


def flues(kiln: BoxGasKiln) -> draft.Path:
    """The kiln's gas path as the draft solver's elements, in the gas's order, from the
    chamber at the burner ports' mean height."""
    g = BoxGeometry.of(kiln)
    if not g.ports:
        raise ValueError("a kiln with no burner ports has no gas path")
    mean_port = sum(p.z for p in g.ports) / len(g.ports)
    clearance, wetted = _clearance(g)
    end_space = g.width * (g.depth - g.setting_depth) / 2
    slot = g.width * g.gap
    channel = g.flue_width * g.flue_height
    under = g.slab + g.flue_height / 2  # the floor down to the channels' middle
    up = stack(kiln)
    cw, cd = g.chimney_width, g.chimney_depth
    elements = (
        draft.Element(
            CLEARANCE, "duct", "chamber", clearance, length=g.height, dh=4 * clearance / wetted
        ),
        draft.column("the ports down to the floor", "chamber", -mean_port),
        draft.contraction("into the floor's front slot", "chamber", slot, max(end_space, slot)),
        draft.duct("the slot, past the slab", "flue", g.width, g.gap, g.slab),
        draft.turn("turn under the slab", "flue", g.width, g.gap, g.flue_height),
        draft.contraction(
            "into the channels", "flue", channel, g.width * g.flue_height / g.flues, g.flues
        ),
        draft.duct(
            "channels under the floor", "flue", g.flue_width, g.flue_height, g.back, g.flues
        ),
        draft.column("the floor down to the channels", "flue", -under),
        draft.duct(
            "collecting channel, each side", "flue", cd, g.flue_height, g.flue_width + g.web, 2
        ),
        draft.turn_up(
            "up into the chimney", "flue", cd, g.flue_height, cw, cd * g.flue_height, cw * cd, 2
        ),
        *up.elements(),
        draft.outlet("chimney top", up.zones[-1], cw * cd),
    )
    return draft.Path(elements, t_room=kiln.site.ambient.kelvin())


def flame_temperature(burning: Flame) -> float:
    """The adiabatic flame temperature (K): where the products hold all the reactants' heat."""
    hot = brentq(burning.products.released, 500.0, 2900.0)
    assert isinstance(hot, float)
    return hot


def gas_path(kiln: BoxGasKiln, chamber: float, cold: bool = False) -> GasPath:
    """The path's flows, pressures and heat-transfer coefficients with the chamber at a
    temperature (K), the burners at the design's full fire. The chimney is warmed through, as
    after a long hold; or ``cold``, its brick at the room's temperature and the gases in
    their first minute up it."""
    g = BoxGeometry.of(kiln)
    burning = flame(kiln)
    prod = burning.products
    route = flues(kiln)
    up = stack(kiln)
    ambient = kiln.site.ambient.kelvin()
    fuel = burning.fuel_rate
    air = fuel * prod.air
    if cold:
        walls = Warming(up, ambient)
        walls.prepare(FIRST_MINUTE)
        rise = walls.rise(prod, air + fuel, chamber)
    else:
        rise = Settled(up, ambient).rise(prod, air + fuel, chamber)
    temps: dict[str, float] = {**dict.fromkeys(ZONES, chamber), **rise.temps(up)}
    held = draft.balance(route, air, temps, prod, lambda a: a + fuel)
    rho, mu, k, cp = prod.props(chamber)
    legs: list[Leg] = []
    rubbed = lifted = 0.0
    for element, (name, buoyancy, loss) in zip(route.elements, held.terms, strict=True):
        if element.zone in up.zones and element.name.startswith(element.zone):
            rubbed, lifted = rubbed + loss, lifted + buoyancy
            continue
        if element.kind == "column":
            legs.append(Leg(name, element.zone, 0.0, 0.0, buoyancy, 0.0))
            continue
        area = element.area * element.branches
        density = prod.props(temps[element.zone])[0]
        legs.append(Leg(name, element.zone, area, held.gas / (density * area), buoyancy, loss))
    top = legs.pop()
    speed = held.gas / (prod.props(rise.mean)[0] * up.area)
    legs += [
        Leg(CHIMNEY, "chimney", up.area, speed, 0.0, rubbed),
        Leg(CHIMNEY_HEIGHT, "chimney", 0.0, 0.0, lifted, 0.0),
        top,
    ]
    clearance = next(leg for leg in legs if leg.name == CLEARANCE)
    area, wetted = _clearance(g)
    partial, ratio = prod.radiating(chamber)
    # The clearance as a gas volume between the walls and the setting: L = 3.6 V / A
    emissivity = gasrad.bordbar2014(ratio).emissivity(chamber, partial * 3.6 * area / wetted)
    return GasPath(
        chamber=chamber,
        air_ratio=prod.air_ratio,
        fuel=fuel,
        air=air,
        legs=tuple(legs),
        surplus=sum(leg.buoyancy for leg in legs) - sum(leg.loss for leg in legs),
        blower_air=air / (route.room_density * burner_count(kiln)),
        blower_rating=power_burner(kiln.burners.model.text()).blower,
        residence=g.chamber_volume * rho / held.gas,
        flame_temperature=flame_temperature(burning),
        clearance_velocity=clearance.velocity,
        convection=passage_h(rho, mu, k, cp, clearance.velocity, 4 * area / wetted),
        gas_emissivity=emissivity,
        radiation=4 * emissivity * SIGMA * chamber**3,
        stack=rise.mean,
        top=rise.leaving,
    )
