"""A kiln fired by hand on its own draft: what the chimney draws, minute by minute, and what
the stoker does with it.

A stoked kiln has no burner whose rating fixes its fire. Two things fix it, and they are
separate:

- **the air** is the chimney's. The draft solver (``v2.heat.draft``) balances the lift of the
  kiln's and the chimney's hot columns against the path's losses, with the chimney's gas at
  the temperatures its own walls leave it (``chimney``). With nothing held back this is the
  most air the kiln can have at that minute. A damper, or bricks in the inlets, gives less:
  either takes the pascals of lift the path has no use for at the smaller flow (``Stoke.hold``;
  ``opening`` sizes the gap that does it). A third way to go slowly is a small fire with
  everything open, which sends its spare air through hot and so burns more wood for the same
  climb (``fire``'s ``open_up``). All three are used on a groundhog (the owner, 2026-12-06;
  ``chimney-heat.md`` §3).
- **the fuel** is the stoker's. Stoked just as fast as the air burns it, the fire is neutral;
  stoked faster, the air is short, the fire reduces, and the unburnt gas leaves with its heat
  still in it; stoked slower, the spare air leaves hot and takes heat with it. The air ratio
  is how the kiln is fired (``Atmosphere``), not a property of the kiln: here the stoker
  holds a clear fire until the chamber reaches a set temperature and a reducing one from
  there, as potters do, and holds back whatever air that fire doesn't need.

So the kiln's limit is its air. ``fire`` climbs from cold either flat out (nothing held back,
the wood keeping pace with the air: the fastest the kiln can go) or at a set rate of climb
where the kiln can do better than that rate. It records the lift, and the share of the air
the chimney would draw that the fire takes: a small fire in a cold kiln warms its chimney
little and is drawn weakly; the pull grows as the kiln and the chimney heat.

**The chamber.** The gas is one well-stirred zone that holds no heat of its own (Hottel's
well-stirred furnace, as ``v2.heat.zone``). It is hotter than the brick and the ware it
heats: its temperature is the one at which the fire's heat left in the kiln equals what the
gas gives the faces round it, by its own radiation (Bordbar's grey gases over the chamber's
mean beam length) and by convection (flow in a duct along the way past the setting). The
faces and the ware are one temperature, the chamber's, as in ``firing``. The gas leaves for
the chimney at its own temperature, so the chimney is fed hotter gas than the ware has
reached, most of all early on.

**What it leaves out.** The flame's soot, which radiates more than the clear gas does, so the
gas here runs hotter over the ware than a luminous wood flame would; the bed's own resistance
and the wood standing in the inlets; the pulse between stokes; charcoal and smoke lost
unburnt in a clear fire. The convection's coefficient is the last minute's.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise

import numpy as np
from scipy.optimize import brentq

from kilndesigner.resolved import chimney
from kilndesigner.resolved.chimney import Rise, Stack
from kilndesigner.resolved.firing import Charge, Firing, FiringPoint, Region
from kilndesigner.resolved.gas_path import Leg
from kilndesigner.thermal.transient import TransientWall
from kilndesigner.v2.heat import draft, gas, gasrad
from kilndesigner.v2.heat.zone import duct_h

STEP_SECONDS = 60.0
# The two legs a settled path gathers a chimney's pieces into
CHIMNEY = "chimney, its flue"
CHIMNEY_HEIGHT = "chimney, its height"
LEAST_AIR = 1e-6  # kg/s: under this the chimney draws nothing worth the name
MOST_AIR = 1e3  # kg/s: no kiln's chimney is looked to for more
START_AIR = 1e-3  # kg/s: where to begin looking with no last flow to go by
OPEN_STEP = 1.05  # with everything open, each air ratio tried is this many times the last
OPEN_MOST = 40.0  # the thinnest fire tried: forty times the air it needs


@dataclass(frozen=True)
class Hearth:
    """The chamber as its gas sees it."""

    area: float  # m², every face the gas heats: the brick's hot faces and the setting's
    volume: float  # m³ of gas
    emissivity: float  # the faces'
    way: tuple[float, float, float]  # the gas's way past the setting: m², wetted m, length m

    @property
    def beam(self) -> float:
        """The gas's mean beam length (m)."""
        return chimney.BEAM * self.volume / self.area


@dataclass(frozen=True)
class Atmosphere:
    """How the stoker fires: the air ratio held below a chamber temperature, and from it."""

    clear: float
    reducing: float
    turn: float  # K

    def __post_init__(self) -> None:
        if min(self.clear, self.reducing) < gas.LAMBDA_MIN:
            raise ValueError(
                f"an air ratio under {gas.LAMBDA_MIN}: a fire that rich lays down soot, which "
                "the gas's chemistry here doesn't count"
            )

    def at(self, chamber: float) -> float:
        return self.reducing if chamber >= self.turn else self.clear


@dataclass(frozen=True)
class Stoked:
    """A kiln fired on its own draft. ``path`` carries the stack's pieces as its chimney."""

    regions: tuple[Region, ...]
    hearth: Hearth
    stack: Stack
    path: draft.Path
    fuel: gas.Fuel
    atmosphere: Atmosphere
    ambient: float  # K
    inside: tuple[Charge, ...] = ()  # parts wholly within the hot gas

    def products(self, air_ratio: float) -> gas.Products:
        return gas.products(self.fuel, air_ratio, self.ambient)

    @property
    def heat_of_fuel(self) -> float:
        """J per kg of oven-dry fuel as fired: its net heating value less its water's
        evaporation (FAO UBET eq. 3)."""
        return gas.net_mj_per_kg_dry(self.fuel.moisture, self.fuel.net_dry / 1e6) * 1e6


@cache
def hottest(fuel: gas.Fuel, air_ratio: float, t_air: float) -> float:
    """The adiabatic flame temperature (K): where the products hold all the fuel's heat."""
    hot = brentq(gas.products(fuel, air_ratio, t_air).released, 400.0, 2900.0)
    assert isinstance(hot, float)
    return hot


def convection(hearth: Hearth, prod: gas.Products, flow: float, t_gas: float) -> float:
    """The gas's convection on the chamber's faces, W/(m²·K): flow in a duct along its way
    past the setting."""
    area, edge, length = hearth.way
    rho, mu, k, cp = prod.props(t_gas)
    return duct_h(rho, mu, k, cp, flow / (rho * area), 4 * area / edge, length)


def exchange(hearth: Hearth, prod: gas.Products, h: float, t_gas: float, t_face: float) -> float:
    """W the gas gives the chamber's faces: its own radiation and convection."""
    lit = chimney.glow(prod, hearth.beam, t_gas, t_face, hearth.emissivity)
    return hearth.area * (lit + h * (t_gas - t_face))


def gas_temperature(
    hearth: Hearth, prod: gas.Products, fuel: float, h: float, t_face: float
) -> float:
    """The chamber's gas (K) burning ``fuel`` kg/s over faces at ``t_face``: where the heat
    the fire leaves in the kiln is what the gas gives the faces."""
    if fuel <= 0.0:
        return t_face

    def spare(t_gas: float) -> float:
        return fuel * prod.released(t_gas) - exchange(hearth, prod, h, t_gas, t_face)

    top = hottest(prod.fuel, prod.air_ratio, prod.t_air)
    # Faces hotter than the flame can be: the fire's gas cools them, and lies below them
    low, high = (t_face, top + 1.0) if spare(t_face) > 0.0 else (gas.T_MIN, t_face)
    t_gas = brentq(spare, low, high, xtol=1e-3)
    assert isinstance(t_gas, float)
    return t_gas


@dataclass(frozen=True)
class Drawn:
    """What the chimney draws at one moment with nothing held back, the wood keeping pace
    with the air."""

    products: gas.Products
    face: float  # K, the chamber's brick and ware
    air: float  # kg/s
    gas: float  # K, in the chamber
    rise: Rise  # up the chimney
    terms: tuple[tuple[str, float, float], ...]  # each element's (name, lift, loss), Pa

    @property
    def fuel(self) -> float:
        """kg/s of oven-dry fuel the air burns at the products' air ratio."""
        return self.air / self.products.air

    @property
    def flow(self) -> float:
        """kg/s of products."""
        return self.fuel * self.products.mass

    @property
    def lift(self) -> float:
        """Pa, the hot columns' buoyancy."""
        return sum(b for _, b, _ in self.terms)

    @property
    def kept(self) -> float:
        """W the fire leaves in the kiln, its gas leaving at the chamber gas's temperature."""
        return self.fuel * self.products.released(self.gas)


type Riser = Callable[[gas.Products, float, float], Rise]


def _carried(spare: Callable[[float], float], guess: float | None) -> float:
    """The most air (kg/s) the lift carries: the flow at which the losses take all of it.

    A fire too small to warm its gas draws nothing, for cold products are heavier than air; so
    below the flow sought there is a least fire, under which the lift is short again. Look
    from the last flow (or a small one) for a flow the lift carries: down first, then, with no
    last flow to go by, up; then up from there to where the losses take it all."""
    known = guess is not None and guess > LEAST_AIR
    low = guess if guess is not None and known else START_AIR
    high = 0.0
    if spare(low) <= 0.0:
        probe = low
        while probe > LEAST_AIR and spare(probe) <= 0.0:
            high, probe = probe, probe / 2.0
        if probe <= LEAST_AIR:
            high, probe = 0.0, low
            while not known and probe < MOST_AIR and spare(probe) <= 0.0:
                probe *= 2.0
            if known or probe >= MOST_AIR:
                return 0.0
        low = probe
    if high <= 0.0:
        high = 1.05 * low
        while spare(high) > 0.0:
            low, high = high, 1.5 * high
    found = brentq(spare, low, high, xtol=1e-7)
    assert isinstance(found, float)
    return found


def _draw(
    kiln: Stoked, prod: gas.Products, riser: Riser, face: float, h: float, guess: float | None
) -> Drawn:
    """The air the path draws, nothing held back, with the chamber's faces at a temperature."""

    def state(air: float) -> tuple[float, Rise, dict[str, float]]:
        t_gas = gas_temperature(kiln.hearth, prod, air / prod.air, h, face)
        rise = riser(prod, air * prod.mass / prod.air, t_gas)
        return t_gas, rise, {"chamber": t_gas, **rise.temps(kiln.stack)}

    def spare(air: float) -> float:
        return draft.pressure(kiln.path, air, state(air)[2], prod)

    air = _carried(spare, guess)
    t_gas, rise, temps = state(air)
    terms = draft.balance(kiln.path, air, temps, prod, lambda a: a * prod.mass / prod.air).terms
    return Drawn(prod, face, air, t_gas, rise, terms)


def settled(kiln: Stoked, chamber: float, air_ratio: float | None = None) -> Drawn:
    """What the chimney draws, nothing held back, with the chamber held at a temperature (K)
    long enough for the chimney to warm through; at the atmosphere's air ratio there, or at
    one given."""
    prod = kiln.products(kiln.atmosphere.at(chamber) if air_ratio is None else air_ratio)

    riser = chimney.Settled(kiln.stack, kiln.ambient).rise
    h = convection(kiln.hearth, prod, 0.0, chamber)
    out = _draw(kiln, prod, riser, chamber, h, None)
    for _ in range(2):  # the convection at the flow it brings
        h = convection(kiln.hearth, prod, out.flow, out.gas)
        out = _draw(kiln, prod, riser, chamber, h, out.air)
    return out


@dataclass(frozen=True)
class SettledPath:
    """A stoked kiln's path with the chamber held at a temperature, the chimney warmed through
    and nothing held back: the most the kiln can draw and burn there."""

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
    residence: float  # s in the chamber, taken empty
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


def settled_path(
    kiln: Stoked,
    chamber: float,
    air_ratio: float | None = None,
    *,
    volume: float,
    past: str | None = None,
) -> SettledPath:
    """The path's flows, pressures and heat-transfer coefficients with the chamber held at a
    temperature (K): each element a leg, the chimney's pieces as one flue and one height.
    ``volume``: the chamber's (m³), for the gas's time in it. ``past``: the leg that is the
    gas's way past the setting; with none, its speed is taken over the hearth's own way."""
    drawn = settled(kiln, chamber, air_ratio)
    prod, path, up = drawn.products, kiln.path, kiln.stack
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
    density = prod.props(drawn.gas)[0]
    if past is None:
        beside = drawn.flow / (density * kiln.hearth.way[0])
    else:
        beside = next(leg for leg in legs if leg.name == past).velocity
    h = convection(kiln.hearth, prod, drawn.flow, drawn.gas)
    partial, ratio = prod.radiating(drawn.gas)
    emissivity = gasrad.bordbar2014(ratio).emissivity(drawn.gas, partial * kiln.hearth.beam)
    lit = chimney.glow(prod, kiln.hearth.beam, drawn.gas, chamber, kiln.hearth.emissivity)
    over = drawn.gas - chamber
    return SettledPath(
        chamber=chamber,
        gas_temperature=drawn.gas,
        stack=drawn.rise.mean,
        top=drawn.rise.leaving,
        air_ratio=prod.air_ratio,
        fuel=drawn.fuel,
        air=drawn.air,
        gas=drawn.flow,
        heat=drawn.fuel * kiln.heat_of_fuel,
        kept=drawn.kept,
        legs=tuple(legs),
        lift=sum(leg.buoyancy for leg in legs),
        residence=volume * density / drawn.flow,
        flame_temperature=hottest(prod.fuel, prod.air_ratio, prod.t_air),
        clearance_velocity=beside,
        convection=h,
        gas_emissivity=emissivity,
        radiation=lit / over if over > 1e-6 else 0.0,
    )


@dataclass(frozen=True)
class Stoke:
    """One step of a stoked firing."""

    time: float  # s, at the step's end
    chamber: float  # K, the brick and the ware
    air_ratio: float
    fuel: float  # kg/s of oven-dry fuel burned
    air: float  # kg/s the fire takes
    most_air: float  # kg/s the chimney would draw at the gas's temperatures, nothing held back
    gas: float  # K, in the chamber
    stack: float  # K, the gas's mean up the chimney
    top: float  # K, the gas leaving the chimney
    lift: float  # Pa, the kiln's and the chimney's hot columns
    heat: float  # W, the fuel's net heat as fired
    kept: float  # W of it left in the kiln
    pieces: tuple[float, ...] = ()  # K, the gas's mean in each piece of the chimney, foot first
    faces: tuple[float, ...] = ()  # K, each piece's inside face
    hold: float = 0.0  # Pa of the lift the path doesn't use at this air: the stoker's to take

    @property
    def share(self) -> float:
        """The share of the chimney's air the fire takes; a damper or the stoker's bricks
        hold back the rest."""
        return min(1.0, self.air / self.most_air) if self.most_air > 0 else 1.0


@dataclass(frozen=True)
class StokedFiring(Firing):
    """A stoked firing: the climb, and the fire and the chimney at each step. ``power`` is
    the fire at its hardest (W)."""

    stokes: tuple[Stoke, ...] = ()
    pace: float | None = None  # K/s held where the kiln can do better; None: flat out
    opened: bool = False  # the pace held by the fuel alone while the fire is clear
    followed: bool = False  # the climb a logged curve's, held wherever the kiln can keep to it

    @property
    def fuel_burned(self) -> float:
        """kg of oven-dry fuel."""
        return sum(s.fuel for s in self.stokes) * STEP_SECONDS

    def at(self, chamber: float) -> Stoke:
        """The first step with the chamber at or above a temperature (the last if never)."""
        return next((s for s in self.stokes if s.chamber >= chamber), self.stokes[-1])


@dataclass(frozen=True)
class _Step:
    chamber: float
    fuel: float
    gas: float
    rise: Rise
    most_air: float
    lift: float
    hold: float = 0.0


def _hold(
    kiln: Stoked,
    prod: gas.Products,
    warming: chimney.Warming,
    wanted: float,
    aim: float,
    h: float,
    guess: float | None,
) -> tuple[_Step | None, bool]:
    """The fire that gives the faces ``wanted`` W and ends the step at ``aim``, where any
    gas can; and whether the chimney, at that fire's own temperatures, draws its air."""
    fuel, t_gas = 0.0, aim
    if wanted > 0.0:
        top = hottest(prod.fuel, prod.air_ratio, prod.t_air)
        if exchange(kiln.hearth, prod, h, top, aim) <= wanted:
            return None, False

        def short(t: float) -> float:
            return exchange(kiln.hearth, prod, h, t, aim) - wanted

        found = brentq(short, aim, top, xtol=1e-3)
        assert isinstance(found, float)
        fuel, t_gas = wanted / prod.released(found), found
    rise = warming.rise(prod, fuel * prod.mass, t_gas)
    temps = {"chamber": t_gas, **rise.temps(kiln.stack)}
    drawn = draft.draw(kiln.path, temps, prod, guess=guess)
    lift = sum(b for _, b, _ in drawn.terms)
    # What the path leaves of the lift at the fire's own air: the damper's or the bricks' to take
    left = max(0.0, draft.pressure(kiln.path, fuel * prod.air, temps, prod)) if fuel > 0.0 else 0.0
    step = _Step(aim, fuel, t_gas, rise, drawn.air, lift, left)
    return step, drawn.air >= fuel * prod.air


def _open_up(
    kiln: Stoked,
    warming: chimney.Warming,
    wanted: float,
    aim: float,
    h: float,
    guess: float | None,
    rung: int,
    clear: _Step,
) -> tuple[int, gas.Products, _Step]:
    """A small fire with everything open: the stoker holds the climb by the fuel alone, and
    the spare air goes through the kiln and takes heat with it.

    The fire is the thinnest whose air the chimney still draws at that fire's own
    temperatures, found on a ladder of air ratios up from the clear fire's, each
    ``OPEN_STEP`` times the last; so a little of the lift is still left over (``hold``),
    less than a rung's worth. ``rung``: the last step's, to start from; ``clear``: the clear
    fire's own step, rung 0, whose air the chimney is known to draw. Returns the rung, its
    products and its step."""
    least = kiln.atmosphere.clear
    if clear.fuel <= 0.0:  # no fire: nothing to thin
        return 0, kiln.products(least), clear

    def at(i: int) -> tuple[gas.Products, _Step | None]:
        prod = kiln.products(round(least * OPEN_STEP**i, 6))
        if i == 0:
            return prod, clear
        step, enough = _hold(kiln, prod, warming, wanted, aim, h, guess)
        return prod, step if enough else None

    prod, found = at(rung)
    while found is None:
        rung -= 1
        prod, found = at(rung)
    while least * OPEN_STEP ** (rung + 1) <= OPEN_MOST:
        thinner, step = at(rung + 1)
        if step is None:
            break
        rung, prod, found = rung + 1, thinner, step
    return rung, prod, found


def opening(flow: float, density: float, drop: float) -> tuple[float, float]:
    """The open area (m², its least and its most) a sharp-edged opening needs to pass
    ``flow`` kg/s of gas of a ``density`` (kg/m³) while taking ``drop`` Pa: an orifice,
    ṁ = C·A·√(2ρΔp), on the draft solver's band for an opening in a kiln's masonry
    (``draft.ORIFICE_C``). No drop: no size, however large."""
    if drop <= 0.0 or flow <= 0.0:
        return (float("inf"), float("inf"))
    least, most = (flow / (c * (2.0 * density * drop) ** 0.5) for c in reversed(draft.ORIFICE_C))
    return (least, most)


def fire(
    kiln: Stoked,
    *,
    target: float,
    held: Charge | None = None,
    pace: float | None = None,
    open_up: bool = False,
    limit_hours: float = 48.0,
    follow: Callable[[float], float] | None = None,
) -> StokedFiring:
    """The climb from cold to the target or the time limit. ``pace`` (K/s): the rate of climb
    the stoker holds where the kiln could go faster; None: flat out, nothing held back and the
    wood keeping pace with the air. ``open_up``, with a pace: while the fire is clear the
    stoker holds the climb by the fuel alone, inlets and damper open (`_open_up`); once the
    fire is to reduce, the air has to be held and the firing goes on as without it.
    ``follow``, in place of a pace: the chamber's temperature (K) the stoker aims at by each
    time (s), a logged firing's curve (`curve`); where the kiln is behind it, it goes flat
    out until it has caught up, and where it is ahead it holds."""
    if follow is not None and pace is not None:
        raise ValueError("a firing follows a curve or holds a pace, not both")
    dt = STEP_SECONDS
    ambient = kiln.ambient
    walls = [
        TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in kiln.regions
    ]
    warming = chimney.Warming(kiln.stack, ambient)
    points = [FiringPoint(0.0, ambient, ambient, 0.0, 0.0, 0.0)]
    stokes: list[Stoke] = []
    h = convection(kiln.hearth, kiln.products(kiln.atmosphere.at(ambient)), 0.0, ambient)
    guess: float | None = None
    rung = 0
    for step in range(1, round(limit_hours * 3600.0 / dt) + 1):
        before = points[-1].chamber
        prod = kiln.products(kiln.atmosphere.at(before))
        warming.prepare(dt)
        results = [w.prepare(dt) for w in walls]
        lines = [w.heat_in_line(dt) for w in walls]
        offset = float(sum(a for a, _ in lines))
        slope = float(sum(b for _, b in lines))

        def need(
            t: float, before: float = before, offset: float = offset, slope: float = slope
        ) -> float:
            """J the brick and the load take over the step to end it at t."""
            taken = held.taken(before, t) if held is not None else 0.0
            taken += sum(part.taken(before, t) for part in kiln.inside)
            return offset + slope * t + taken

        aim = before + (pace or 0.0) * dt
        if follow is not None:
            aim = max(before, follow(step * dt))
        paced, enough = (
            _hold(kiln, prod, warming, need(aim) / dt, aim, h, guess)
            if pace is not None or follow is not None
            else (None, False)
        )
        if paced is not None and enough:
            if open_up and before < kiln.atmosphere.turn:
                rung, prod, paced = _open_up(
                    kiln, warming, need(aim) / dt, aim, h, guess, rung, paced
                )
            took = paced
        else:
            most = _draw(kiln, prod, warming.rise, before, h, guess)

            def spare(
                t: float,
                prod: gas.Products = prod,
                fuel: float = most.fuel,
                h: float = h,
                need: Callable[[float], float] = need,
            ) -> float:
                t_gas = gas_temperature(kiln.hearth, prod, fuel, h, t)
                return fuel * prod.released(t_gas) * dt - need(t)

            top = hottest(prod.fuel, prod.air_ratio, prod.t_air)
            chamber = brentq(spare, ambient - 1.0, top, xtol=1e-6)
            assert isinstance(chamber, float)
            if paced is not None and chamber >= aim:
                # Lighting up: so small a fire's own gas wouldn't draw its air, but a fire
                # that can do better than the pace is burning
                took = paced
            else:
                t_gas = gas_temperature(kiln.hearth, prod, most.fuel, h, chamber)
                rise = warming.rise(prod, most.flow, t_gas)
                took = _Step(chamber, most.fuel, t_gas, rise, most.air, most.lift)
        outcomes = [result(took.chamber) for result in results]
        for wall, outcome in zip(walls, outcomes, strict=True):
            wall.commit(took.chamber, outcome.surface)
        warming.commit(took.rise)
        flow = took.fuel * prod.mass
        h = convection(kiln.hearth, prod, flow, took.gas)
        guess = took.most_air
        gross = took.fuel * kiln.heat_of_fuel
        kept = took.fuel * prod.released(took.gas)
        taken = held.taken(before, took.chamber) if held is not None else 0.0
        within = sum(part.taken(before, took.chamber) for part in kiln.inside)
        points.append(
            FiringPoint(
                step * dt,
                took.chamber,
                outcomes[0].surface,
                (sum(o.stored for o in outcomes) + within) / dt,
                sum(o.heat_out for o in outcomes) / dt,
                taken / dt,
                gross - kept,
            )
        )
        stokes.append(
            Stoke(
                step * dt,
                took.chamber,
                prod.air_ratio,
                took.fuel,
                took.fuel * prod.air,
                took.most_air,
                took.gas,
                took.rise.mean,
                took.rise.leaving,
                took.lift,
                gross,
                kept,
                took.rise.gas,
                took.rise.faces,
                took.hold,
            )
        )
        if took.chamber >= target:
            break
    return StokedFiring(
        max((s.heat for s in stokes), default=0.0),
        target,
        held.mass if held else 0.0,
        tuple(points),
        tuple(stokes),
        pace,
        open_up and pace is not None,
        follow is not None,
    )


def curve(readings: Sequence[tuple[float, float]], start: float) -> Callable[[float], float]:
    """A logged firing as the chamber's temperature (K) by time (s), for ``fire``'s
    ``follow``: straight from ``start`` (K) at time 0 through each reading (s, K) in turn,
    and held at the last."""
    times = [0.0, *(t for t, _ in readings)]
    temps = [start, *(k for _, k in readings)]
    if any(b <= a for a, b in pairwise(times)):
        raise ValueError("a log's readings are in order of time, each later than the last")
    return lambda t: float(np.interp(t, times, temps))
