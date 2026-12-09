"""The heat a groundhog loses, the fire its chimney draws, and how it climbs.

**The shell.** Five regions, each one layer of brick:

- the vault, over the firebox and the ware floor alike, its area growing from its inside to
  its outside as the ring's radius does, and to the end walls' outsides along the kiln. Its
  ring and the course laid over it are one thickness of the same brick. Its outside is taken
  bare in still air, as under the kiln's roof: the stone banked against the kiln's sides
  (``bank``) is left out, here and at the firebox's walls, so the loss is an upper bound;
- the front wall, the vault's end and the step's depth under it, the door's bricking taken
  as wall;
- the firebox's two low walls under the vault's springing, their outsides in still air;
- the firebox floor, lying on the ground;
- the ware floor, lying on fill, which is taken as ground.

**The ground** is the project's semi-infinite soil (``v2.heat.ground``; Holman's step
response, never under the steady disc of Incropera's Table 4.1): dry mineral soil, taken at
one age, the design's ``floor.ground_hours``. A floor heats its ground for the whole firing,
so one age is a simplification: early on the ground takes more than this, later less.

**The back wall** stands between the chamber and the chimney's flue, hot both sides: it loses
nothing outward and takes its heat as the load does. Left out: what radiates out of the
inlets and the open chimney, the riser and the fill behind it as masses, and the heat the
vault's footing takes below the ware floor behind the firebox.

**The fire** is a stoked one on the kiln's own draft (``stoked``). No burn rate is printed
for any groundhog, and wood has no burner whose rating could stand for full fire. What the
kiln fixes is its air: the path (``route``) is the air's way in through the inlets, the
flame's over the riser and past the setting, out through the exit flues and up the chimney,
as the draft solver's elements, the chimney in pieces each at its own gas temperature
(``chimney``). What the stoker fixes is the wood, and with it the air ratio: the design's
``fire`` section says how the kiln is fired (a clear fire, then a reducing one from a set
temperature, at a set rate of climb), each a labelled choice of use, none a property of the
kiln. The products are Cantera's for wood by its dry analysis, moisture and net heating value
(``v2.heat.gas``); heat is counted on the wood's net heating value as fired.

**The chimney** (``stack``) is as wide as the kiln and as deep as the figure prints, in one
thickness of its own brick. Its front, up to the back wall's mean height, is the kiln's back
wall, hot from the kiln's side: only its two sides and its back lose heat there, and all four
above.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved import chimney, firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.firing import Charge, Region, SteadyLoss
from kilndesigner.resolved.gas_path import Leg
from kilndesigner.resolved.groundhog import GroundhogKiln, HogGeometry
from kilndesigner.resolved.stoked import Atmosphere, Drawn, Hearth, Stoked, StokedFiring
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import draft, gas, gasrad, ground

INLETS = "inlets, through the front wall"
CLEARANCE = "through and past the setting's rows"
EXITS = "exit flues, through the back wall"
CHIMNEY = "chimney, its flue"
CHIMNEY_HEIGHT = "chimney, its height"
SOIL = ground.DRY
PIECES = 4  # the chimney's, up its height: eight give the same draft to under 1 %


def regions(kiln: GroundhogKiln) -> tuple[Region, ...]:
    g = HogGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    c = g.curve
    inside = g.firebox + g.length  # the hot faces run from the front wall to the back wall
    angle = 2 * c.half_angle
    plan = (g.width + 2 * g.vault) * (inside + 2 * g.end)
    edge = 2 * (g.width + 2 * g.vault + inside + 2 * g.end)
    age = si(kiln.floor.ground_hours.quantity("[time]"), "s")
    earth = ground.EarthSurface(SOIL, age, g.width * inside)
    ring = library.material(kiln.chamber.material.text())
    floor = library.material(kiln.floor.material.text())
    return (
        Region(
            "vault",
            ring,
            g.vault,
            lambda x: (c.radius + x) * angle * (inside + 2 * g.end * x / g.vault),
            # A face up: L = area / perimeter of its plan
            StillAirSurface("facing_up", plan / edge, brick),
        ),
        Region(
            "front wall",
            library.material(kiln.ends.material.text()),
            g.end,
            lambda x: g.firebox_section,
            StillAirSurface("vertical", g.top - g.bottom, brick),
        ),
        Region(
            "firebox walls",
            ring,
            g.pit_wall,
            lambda x: 2 * g.firebox * g.step,
            StillAirSurface("vertical", g.step + g.floor, brick),
        ),
        Region("firebox floor", floor, g.floor, lambda x: g.width * g.firebox, earth),
        Region("ware floor", floor, g.floor, lambda x: g.width * g.length, earth),
    )


def steady_loss(kiln: GroundhogKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def back_wall(kiln: GroundhogKiln) -> Charge:
    """The back wall's own heat: it stands between the chamber and the chimney's flue."""
    g = HogGeometry.of(kiln)
    material = library.material(kiln.ends.material.text())
    heat = material.specific_heat
    if heat is None:
        raise ValueError(f"{material.id} has no sourced specific heat, so the wall can't be fired")
    density = si(parse_quantity(material.density, "[mass] / [length] ** 3"), "kg/m**3")
    volume = (g.section_area - g.exit_area) * g.end
    return Charge(volume * density, HeatCapacity(*heat.to_points()))


def wood(kiln: GroundhogKiln) -> gas.Fuel:
    """The wood as fired: its moisture and its net heating value, on the surrogate analysis."""
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def stack(kiln: GroundhogKiln) -> Stack:
    """The chimney as the heat model takes it."""
    g = HogGeometry.of(kiln)
    return Stack(
        g.chimney_height,
        g.width,
        g.chimney_depth,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        shared=g.width,
        # The back wall's mean height; the chimney stands above the vault (the geometry
        # refuses any other), so above this
        shared_to=g.section_area / g.width + g.vault,
        pieces=PIECES,
    )


def hearth(kiln: GroundhogKiln) -> Hearth:
    """The chamber as its gas sees it: the vault, the floors, the end walls, the firebox's
    low walls and the riser's face, and every piece of the setting, its side and its top
    (the floor under a piece is counted with the floor: a small overcount); the gas's volume
    the firebox's and the chamber's less the pieces'; its way through and past a row."""
    g = HogGeometry.of(kiln)
    inside = g.firebox + g.length
    brick = (
        g.arch_length * inside
        + g.width * inside
        + g.firebox_section
        + g.section_area
        + 2 * g.firebox * g.step
        + g.width * g.step
    )
    area, edge = g.clearance
    return Hearth(
        brick + g.setting_faces,
        g.chamber_volume + g.firebox_volume - g.setting_volume,
        kiln.shell.brick_emissivity.number(),
        (area, edge, g.setting_depth),
    )


def rows(g: HogGeometry) -> draft.Element:
    """The setting's rows as the draft solver's fitting. Each row of pieces across the
    chamber is taken as a thick grid across a passage (Idelchik's 8-4, as `draft.gaps`): on
    the velocity through the row's open section, ζ = (0.5 + τ√(1 − f))(1 − f) + (1 − f)² +
    λ·l/d_h, with f the open share of the chamber's section at a row, l a piece's width and
    d_h the open section's own. The rows stand in line, each in the last one's wake, so the
    band runs from one row's loss (the rest sheltered) to every row's as if it stood alone;
    the higher is drawn. The diagram is for a grid of like holes at Re ≥ 10⁵: a row of pots
    under a vault is neither, and no source here gives a setting's own loss."""
    area, edge = g.clearance
    f = area / g.section_area
    l_dh = g.setting_piece / (4 * area / edge)
    tau = draft.grid_tau(l_dh)
    one = (0.5 + tau * math.sqrt(1 - f)) * (1 - f) + (1 - f) ** 2 + draft.GRID_FRICTION * l_dh
    note = (
        f"8-4 at f {f:.2f}, l/d_h {l_dh:.2f} (τ {tau:.2f}): ζ {one:.2f} a row on the open "
        f"section's velocity; {g.setting_along} rows, from one's loss to all of them"
    )
    return draft.Element(
        CLEARANCE, "fitting", "chamber", area, k=g.setting_along * one, k_lo=one, note=note
    )


def atmosphere(kiln: GroundhogKiln) -> Atmosphere:
    """How the design says the kiln is fired."""
    f = kiln.fire
    return Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())


def pace(kiln: GroundhogKiln) -> float:
    """The design's rate of climb (K/s)."""
    return si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")


def route(kiln: GroundhogKiln) -> draft.Path:
    """The kiln's gas path as the draft solver's elements, in the gas's order, from the
    inlets' middle to the chimney's top."""
    g = HogGeometry.of(kiln)
    up = stack(kiln)
    inlet = g.inlet_width * g.inlet_height
    flue = g.exit_width * g.exit_height
    exits = len(g.exit_places)
    rise = g.step - g.inlet_height / 2 + g.exit_height / 2
    elements = (
        draft.inlet("into the inlets", inlet, g.inlets),
        draft.duct(INLETS, "room", g.inlet_width, g.inlet_height, g.end, g.inlets),
        draft.expansion(
            "out of the inlets into the firebox",
            "room",
            inlet,
            g.firebox_section / g.inlets,
            g.inlets,
        ),
        draft.contraction("over the riser", "chamber", g.section_area, g.firebox_section),
        rows(g),
        draft.column("the inlets up to the exit flues", "chamber", rise),
        draft.entrance("into the exit flues", "chamber", flue, exits),
        draft.duct(EXITS, "chamber", g.exit_width, g.exit_height, g.end, exits),
        draft.turn_up(
            "up into the chimney",
            up.zones[0],
            g.exit_width,
            g.exit_height,
            g.chimney_depth,
            flue,
            g.chimney_area,
            exits,
        ),
        *up.elements(g.exit_height / 2),
        draft.outlet("chimney top", up.zones[-1], g.chimney_area),
    )
    return draft.Path(elements, t_room=kiln.site.ambient.kelvin())


def stoker(kiln: GroundhogKiln) -> Stoked:
    """The kiln as a stoked one: its shell, its chamber, its chimney, its path and its fire."""
    return Stoked(
        regions(kiln),
        hearth(kiln),
        stack(kiln),
        route(kiln),
        wood(kiln),
        atmosphere(kiln),
        kiln.site.ambient.kelvin(),
        (back_wall(kiln),),
    )


def settled(kiln: GroundhogKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    """What the chimney draws, nothing held back and the wood keeping pace with the air, with
    the chamber held at a temperature (K) and the chimney warmed through; at the air ratio the
    design fires with there, or at one given."""
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def fire(
    kiln: GroundhogKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    open_up: bool = False,
    limit_hours: float = 48.0,
) -> StokedFiring:
    """The kiln's climb from cold to its rated temperature: flat out, nothing held back and
    the wood keeping pace with the air; or ``paced``, at the design's rate of climb wherever
    the kiln can do better than it, the air held to the fire's need by bricks or a damper;
    or paced and ``open_up``, the climb held by the fuel alone, everything open, until the
    fire is to reduce."""
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace(kiln) if paced else None,
        open_up=open_up,
        limit_hours=limit_hours,
    )


@dataclass(frozen=True)
class HogPath:
    """The path with the chamber held at a temperature, the chimney warmed through and
    nothing held back: the most the kiln can draw and burn there."""

    chamber: float  # K, the brick and the ware
    gas_temperature: float  # K, the gas in the chamber
    stack: float  # K, the gas's mean up the chimney
    top: float  # K, the gas leaving the chimney
    air_ratio: float
    fuel: float  # kg/s of oven-dry wood
    air: float  # kg/s drawn
    gas: float  # kg/s of products
    heat: float  # W, the wood's net heat as fired
    kept: float  # W of it left in the kiln
    legs: tuple[Leg, ...]
    lift: float  # Pa, the columns' buoyancy; the losses take all of it
    residence: float  # s over the ware floor, the chamber taken empty
    flame_temperature: float  # K, adiabatic at the air ratio
    clearance_velocity: float  # m/s past the setting
    convection: float  # W/(m²·K) on the chamber's faces
    gas_emissivity: float  # over the chamber's mean beam length
    radiation: float  # W/(m²·K), the gas's own to the faces, over the difference it has

    def leg(self, name: str) -> Leg:
        return next(leg for leg in self.legs if leg.name == name)

    @property
    def left_over(self) -> float:
        """Pa of lift the losses don't take: nothing, to the solver's tolerance, since the
        flow is the one at which they balance."""
        return self.lift - sum(leg.loss for leg in self.legs)


def gas_path(kiln: GroundhogKiln, chamber: float, air_ratio: float | None = None) -> HogPath:
    """The path's flows, pressures and heat-transfer coefficients with the chamber held at a
    temperature (K)."""
    g = HogGeometry.of(kiln)
    burning = stoker(kiln)
    drawn = stoked.settled(burning, chamber, air_ratio)
    prod, path, up = drawn.products, burning.path, burning.stack
    hot = {"chamber": drawn.gas, **drawn.rise.temps(up)}
    legs: list[Leg] = []
    flue_loss = stack_lift = 0.0
    for element, (name, buoyancy, loss) in zip(path.elements, drawn.terms, strict=True):
        if element.zone in up.zones and element.name.startswith(element.zone):
            flue_loss, stack_lift = flue_loss + loss, stack_lift + buoyancy
            continue
        if element.kind == "column":
            legs.append(Leg(name, element.zone, 0.0, 0.0, buoyancy, 0.0))
            continue
        area = element.area * element.branches
        # Before the fire the inlets carry the air alone, cold; after it, all the products
        if element.zone == "room":
            flow, density = drawn.air, path.room_density
        else:
            flow, density = drawn.flow, prod.props(hot[element.zone])[0]
        legs.append(Leg(name, element.zone, area, flow / (density * area), buoyancy, loss))
    speed = drawn.flow / (prod.props(drawn.rise.mean)[0] * up.area)
    top = legs.pop()
    legs += [
        Leg(CHIMNEY, "chimney", up.area, speed, 0.0, flue_loss),
        Leg(CHIMNEY_HEIGHT, "chimney", 0.0, 0.0, stack_lift, 0.0),
        top,
    ]
    past = next(leg for leg in legs if leg.name == CLEARANCE)
    h = stoked.convection(burning.hearth, prod, drawn.flow, drawn.gas)
    partial, ratio = prod.radiating(drawn.gas)
    emissivity = gasrad.bordbar2014(ratio).emissivity(drawn.gas, partial * burning.hearth.beam)
    lit = chimney.glow(prod, burning.hearth.beam, drawn.gas, chamber, burning.hearth.emissivity)
    over = drawn.gas - chamber
    return HogPath(
        chamber=chamber,
        gas_temperature=drawn.gas,
        stack=drawn.rise.mean,
        top=drawn.rise.leaving,
        air_ratio=prod.air_ratio,
        fuel=drawn.fuel,
        air=drawn.air,
        gas=drawn.flow,
        heat=drawn.fuel * burning.heat_of_fuel,
        kept=drawn.kept,
        legs=tuple(legs),
        lift=sum(leg.buoyancy for leg in legs),
        residence=g.chamber_volume * prod.props(drawn.gas)[0] / drawn.flow,
        flame_temperature=stoked.hottest(prod.fuel, prod.air_ratio, prod.t_air),
        clearance_velocity=past.velocity,
        convection=h,
        gas_emissivity=emissivity,
        radiation=lit / over if over > 1e-6 else 0.0,
    )
