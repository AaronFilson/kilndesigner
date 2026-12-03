"""The gas's path through a box gas kiln, burner port to chimney top, and what moves it.

**The path.** Air enters at the burner ports and burns in the end spaces in front of and behind
the setting. The shelves fill the setting's plan, so the gases pass round it, in the clearance
between the setting and the walls, down to the floor. They leave past the front and back edges
of the floor slab, turn under it into the exit-flue channels, run to the collecting channel
under the back wall, and rise behind the wall into the chimney. The front and back floor gaps
are two branches in parallel: the gas divides between them so that both lose the same pressure.

**What moves it.** The burners are venturi burners, with no fan: the chimney's draft draws the
air. The balance is the project's own draft solver (``v2.heat.draft``): each hot column's
buoyancy against Darcy friction (Clamond's Colebrook, by ``fluids``) and Idelchik's fittings,
with Cantera's gas densities and viscosities. Solved with the damper open it gives the most air
the kiln can draw; at the design's air it gives the draft left over, which the damper takes up.

**What it leaves out**, each of which makes the real draft weaker than this says: the gases are
taken at the chamber's temperature all the way to the chimney's top (no cooling in the flues or
the stack); the ware and shelves' own resistance to cross-flow is left out (no source gives a
setting's, fittings-and-kiln-convection.md §2); a burner's head partly blocks its port.

**Heat to the ware along the path** is given as two coefficients in the clearance round the
setting at the rated temperature: convection (laminar flow between plates or Gnielinski, as
``v2.heat.zone.passage_h``) and the gas's own radiation (Bordbar's 2014 weighted-sum-of-grey-gases
set for the products' H₂O and CO₂, over a mean beam length 3.6 V/A, radiation-exchange.md),
linearised about the chamber's temperature: h_r = 4 ε_g σ T³.
"""

from __future__ import annotations

from dataclasses import dataclass

from scipy.optimize import brentq

from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry
from kilndesigner.resolved.box_gas_heat import Flame, flame
from kilndesigner.v2.heat import draft, gasrad
from kilndesigner.v2.heat.zone import passage_h

SIGMA = 5.670374419e-8  # W/(m²·K⁴)
ZONES = ("chamber", "flue", "chimney")
GROUP = "front and back floor gaps, each to the channels"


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
    """The path with the chamber at one temperature and the burners full on."""

    chamber: float  # K
    air_ratio: float  # the design's
    fuel: float  # kg/s
    air: float  # kg/s at the design's air ratio
    legs: tuple[Leg, ...]
    front_share: float  # the share of the gas leaving by the front floor gap
    surplus: float  # Pa: the draft left over at the design's flow, for the damper to take up
    most_air_ratio: float  # the most the chimney can draw, damper open
    residence: float  # s in the chamber, taken empty
    flame_temperature: float  # K, adiabatic at the design's air ratio
    clearance_velocity: float  # m/s round the setting
    convection: float  # W/(m²·K) in the clearance
    gas_emissivity: float
    radiation: float  # W/(m²·K), the gas's own, linearised

    @property
    def gas(self) -> float:
        return self.air + self.fuel


def flues(kiln: BoxGasKiln) -> draft.Path:
    """The kiln's gas path as the draft solver's elements, in the gas's order."""
    g = BoxGeometry.of(kiln)
    f = kiln.flue
    if f.route.text() != "back":
        raise ValueError(f"no flue route {f.route.text()!r}: only 'back' is worked")
    ports = len(g.ports)
    if not ports:
        raise ValueError("a kiln with no burner ports has no gas path")
    mean_port = sum(p.z for p in g.ports) / ports
    clearance = g.width * g.depth - g.setting_width * g.setting_depth
    if clearance <= 0:
        raise ValueError("the setting fills the chamber: the gases have no way past it")
    wetted = 2 * (g.width + g.depth) + 2 * (g.setting_width + g.setting_depth)
    end_space = g.width * (g.depth - g.setting_depth) / 2
    gap = g.width * g.gap
    cw, ch = f.collector_width.metres(), f.collector_height.metres()
    sw, sd = f.chimney_width.metres(), f.chimney_depth.metres()
    under = g.slab + g.flue_height / 2  # the floor down to the channels' middle
    stack = f.chimney_height.metres() + under

    def down(where: str) -> tuple[draft.Element, ...]:
        return (
            draft.contraction(f"into the {where} floor gap", "chamber", gap, max(end_space, gap)),
            draft.duct(f"{where} floor gap, past the slab", "flue", g.width, g.gap, g.slab),
            draft.turn(f"turn under the slab, {where}", "flue", g.width, g.gap, g.flue_height),
        )

    front = (
        *down("front"),
        draft.duct(
            "exit-flue channels, front to back",
            "flue",
            g.flue_width,
            g.flue_height,
            g.depth - g.gap,
            g.flues,
        ),
    )
    elements = (
        draft.inlet("burner ports", g.port_width * g.port_height, ports),
        draft.Element(
            "round the setting",
            "duct",
            "chamber",
            clearance,
            length=g.height,
            dh=4 * clearance / wetted,
        ),
        draft.column("the ports down to the floor", "chamber", -mean_port),
        draft.Element(GROUP, "parallel", "flue", parts=(front, down("back"))),
        draft.column("the floor down to the channels", "flue", -under),
        draft.duct("collecting channel, each half", "flue", cw, ch, g.width / 2, 2),
        draft.turn_up("up into the riser", "flue", cw, ch, sd, cw * ch, sw * sd, 2),
        draft.duct("riser and chimney", "chimney", sw, sd, stack),
        draft.column("riser and chimney, its height", "chimney", stack),
        draft.outlet("chimney top", "chimney", sw * sd),
    )
    return draft.Path(elements, t_room=kiln.site.ambient.kelvin())


def flame_temperature(burning: Flame) -> float:
    """The adiabatic flame temperature (K): where the products hold all the reactants' heat."""
    hot = brentq(burning.products.released, 500.0, 2900.0)
    assert isinstance(hot, float)
    return hot


def gas_path(kiln: BoxGasKiln, chamber: float) -> GasPath:
    """The path's flows, pressures and heat-transfer coefficients with the chamber at a
    temperature (K), burners full on."""
    g = BoxGeometry.of(kiln)
    burning = flame(kiln)
    prod = burning.products
    route = flues(kiln)
    temps: dict[str, float] = dict.fromkeys(ZONES, chamber)
    fuel = burning.fuel_rate
    air = fuel * prod.air
    stoichiometric = prod.air / prod.air_ratio  # kg of air a kg of fuel needs
    most = draft.draw(route, temps, prod, fuel).air / (fuel * stoichiometric)
    held = draft.balance(route, air, temps, prod, lambda a: a + fuel)
    rho, mu, k, cp = prod.props(chamber)
    room = route.room_density
    shares = dict(held.shares)[GROUP]
    front_share = shares[0] / sum(shares)
    legs: list[Leg] = []
    for element, (name, buoyancy, loss) in zip(route.elements, held.terms, strict=True):
        if element.kind == "column":
            legs.append(Leg(name, element.zone, 0.0, 0.0, buoyancy, 0.0))
            continue
        if element.kind == "parallel":
            for part, share in zip(element.parts, (front_share, 1 - front_share), strict=True):
                for piece in part:
                    area = piece.area * piece.branches
                    velocity = held.gas * share / (rho * area)
                    legs.append(Leg(piece.name, piece.zone, area, velocity, 0.0, 0.0))
            legs.append(Leg(name, element.zone, 0.0, 0.0, buoyancy, loss))
            continue
        area = element.area * element.branches
        flow, density = (air, room) if element.zone == "room" else (held.gas, rho)
        legs.append(Leg(name, element.zone, area, flow / (density * area), buoyancy, loss))
    surplus = sum(leg.buoyancy for leg in legs) - sum(leg.loss for leg in legs)
    clearance = next(leg for leg in legs if leg.name == "round the setting")
    wetted = 2 * (g.width + g.depth) + 2 * (g.setting_width + g.setting_depth)
    hydraulic = 4 * clearance.area / wetted
    partial, ratio = prod.radiating(chamber)
    # The clearance as a gas volume between the walls and the setting: L = 3.6 V / A
    beam = 3.6 * clearance.area / wetted
    emissivity = gasrad.bordbar2014(ratio).emissivity(chamber, partial * beam)
    return GasPath(
        chamber=chamber,
        air_ratio=prod.air_ratio,
        fuel=fuel,
        air=air,
        legs=tuple(legs),
        front_share=front_share,
        surplus=surplus,
        most_air_ratio=most,
        residence=g.chamber_volume * rho / held.gas,
        flame_temperature=flame_temperature(burning),
        clearance_velocity=clearance.velocity,
        convection=passage_h(rho, mu, k, cp, clearance.velocity, hydraulic),
        gas_emissivity=emissivity,
        radiation=4 * emissivity * SIGMA * chamber**3,
    )
