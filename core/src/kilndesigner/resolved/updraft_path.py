"""The gas's path through an Olsen updraft, burner port to exit flue, and the draft on it: the
car kiln's and the box kiln's alike.

**The path** (Olsen pp.170-174, Figs 6-63, 6-67, 6-68). A burner stands under each port in the
floor beside the setting and fires straight up the channel between the setting and the side wall.
The gases rise round the setting to the arch and leave by the exit flues in its key-brick row,
under a damper. There is no chimney (p.80): the hot chamber is its own stack.

**What moves it.** The burners are atmospheric. The gas jet carries its primary air into the
burner's venturi; the rest of the air comes up the port round the flame, drawn by the chamber.
The balance is the project's draft solver (``v2.heat.draft``): the buoyancy of the chamber's hot
column, from the floor to the flues' tops, against Idelchik's fittings and Darcy friction down
the path. Here all the design's air is taken to come in cold through the ports with nothing
pushing it: the entrance to each port, its bore through the hearth, and the jet's velocity lost
into the channel; then the channel beside the setting, the entrance to the exit flues, their
bore through the arch and the free exit. At the design's flow, the lift less the losses is what
the damper takes up. Where nothing is left over the chamber stands above the room's pressure at
the floor, and flame comes out round the burners instead of air going in.

Two more figures say how much room there is: the air the draft would draw with the damper off
(as a ratio to what the gas needs), and, where the draft can't carry the full fire's gases, the
share of full fire it can carry.

**What it leaves out.** The push of the gas jets and the primary air they bring, which helps;
the burner's own body standing in the port's mouth, the setting's resistance to the flow (no
source gives a setting's, fittings-and-kiln-convection.md §2) and any cooling of the gases on
the way up, which all hinder; the hood over the kiln, which Olsen stands 12 to 18 in clear of the
top (p.241), so it draws room air and adds no draft to the chamber.

**Heat to the ware** is given as in ``gas_path``: convection in the channel round the setting
and the gas's own radiation there, at the chamber's temperature.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from scipy.optimize import brentq

from kilndesigner.resolved.gas_path import SIGMA, Leg, flame_temperature
from kilndesigner.resolved.updraft_heat import flame
from kilndesigner.resolved.updraft_kinds import Geometry, UpdraftKiln, geometry
from kilndesigner.v2.heat import draft, gasrad
from kilndesigner.v2.heat.zone import passage_h

CLEARANCE = "round the setting"
PORTS = "burner ports, through the hearths"
FLUES = "exit flues, through the arch"


@dataclass(frozen=True)
class UpdraftPath:
    """The path with the chamber at one temperature and the burners at the design's full fire."""

    chamber: float  # K
    air_ratio: float  # the design's
    fuel: float  # kg/s
    air: float  # kg/s at the design's air ratio
    legs: tuple[Leg, ...]
    surplus: float  # Pa: the chamber's lift less the path's losses, which the damper takes up
    open_air_ratio: float  # the air the draft draws with the damper off, over what the gas needs
    carried: float  # the share of full fire whose gases the draft carries: 1 where all of it
    residence: float  # s in the chamber, taken empty
    flame_temperature: float  # K, adiabatic at the design's air ratio
    clearance_velocity: float  # m/s round the setting
    convection: float  # W/(m²·K) in the clearance
    gas_emissivity: float
    radiation: float  # W/(m²·K), the gas's own, linearised

    @property
    def gas(self) -> float:
        return self.air + self.fuel

    def leg(self, name: str) -> Leg:
        return next(leg for leg in self.legs if leg.name == name)


def _clearance(g: Geometry) -> tuple[float, float]:
    """The channel round the setting: its plan area (m²) and its wetted edge (m). The setting
    is narrower than the chamber (the car kiln's rides in through a narrower door opening, the
    box kiln's is refused otherwise), so there is always a channel."""
    area = g.width * g.depth - g.setting_width * g.setting_depth
    return area, 2 * (g.width + g.depth) + 2 * (g.setting_width + g.setting_depth)


def route(kiln: UpdraftKiln) -> draft.Path:
    """The kiln's gas path as the draft solver's elements, in the gas's order."""
    g = geometry(kiln)
    ports = 2 * g.per_side
    port = math.pi * g.port_diameter**2 / 4
    clearance, wetted = _clearance(g)
    flue = g.flue_width * g.flue_length
    elements = (
        draft.inlet("into the burner ports", port, ports),
        draft.duct(PORTS, "room", g.port_diameter, 0.0, -g.bottom, ports, rnd=True),
        draft.expansion(
            "out of the ports into the channel", "room", port, clearance / ports, ports
        ),
        draft.Element(
            CLEARANCE,
            "duct",
            "chamber",
            clearance,
            length=g.setting_height,
            dh=4 * clearance / wetted,
        ),
        draft.column("the floor up to the flues' tops", "chamber", g.top),
        draft.entrance("into the exit flues", "chamber", flue, g.flues),
        draft.duct(FLUES, "chamber", g.flue_width, g.flue_length, g.arch_thickness, g.flues),
        draft.outlet("out of the flues", "chamber", flue, g.flues),
    )
    return draft.Path(elements, t_room=kiln.site.ambient.kelvin())


def gas_path(kiln: UpdraftKiln, chamber: float) -> UpdraftPath:
    """The path's flows, pressures and heat-transfer coefficients with the chamber at a
    temperature (K), the burners at the design's full fire."""
    g = geometry(kiln)
    burning = flame(kiln)
    prod = burning.products
    path = route(kiln)
    temps = {"chamber": chamber}
    fuel = burning.fuel_rate
    air = fuel * prod.air
    held = draft.balance(path, air, temps, prod, lambda a: a + fuel)
    rho, mu, k, cp = prod.props(chamber)
    legs: list[Leg] = []
    for element, (name, buoyancy, loss) in zip(path.elements, held.terms, strict=True):
        if element.kind == "column":
            legs.append(Leg(name, element.zone, 0.0, 0.0, buoyancy, 0.0))
            continue
        area = element.area * element.branches
        # Before the flame the ports carry the air alone, cold; after it, all the products
        flow, density = (air, path.room_density) if element.zone == "room" else (held.gas, rho)
        legs.append(Leg(name, element.zone, area, flow / (density * area), buoyancy, loss))
    surplus = sum(leg.buoyancy for leg in legs) - sum(leg.loss for leg in legs)

    def left_over(share: float) -> float:
        return draft.pressure(path, share * air, temps, prod, share * fuel)

    carried = 1.0
    if surplus < 0:
        root = brentq(left_over, 1e-6, 1.0)
        assert isinstance(root, float)
        carried = root
    drawn = draft.draw(path, temps, prod, fuel).air
    clearance = next(leg for leg in legs if leg.name == CLEARANCE)
    area, wetted = _clearance(g)
    partial, ratio = prod.radiating(chamber)
    # The channel as a gas volume between the walls and the setting: L = 3.6 V / A
    emissivity = gasrad.bordbar2014(ratio).emissivity(chamber, partial * 3.6 * area / wetted)
    return UpdraftPath(
        chamber=chamber,
        air_ratio=prod.air_ratio,
        fuel=fuel,
        air=air,
        legs=tuple(legs),
        surplus=surplus,
        open_air_ratio=drawn / (fuel * prod.air / prod.air_ratio),
        carried=carried,
        residence=g.chamber_volume * rho / held.gas,
        flame_temperature=flame_temperature(burning),
        clearance_velocity=clearance.velocity,
        convection=passage_h(rho, mu, k, cp, clearance.velocity, 4 * area / wetted),
        gas_emissivity=emissivity,
        radiation=4 * emissivity * SIGMA * chamber**3,
    )
