"""The heat Olsen's fast-fire kiln loses, the fire its chimney draws, and how it climbs.

**The shell.** Six regions, each one layer of brick with its outside in still air:

- the arch, its area growing from its inside to its outside as its radius does, and to the
  piers' and the back wall's outsides along the kiln;
- the two side walls, the back wall and the front piers, floor to springing, each growing to
  its outside length through its thickness (so the four together reach the kiln's outside all
  round); the back wall and the front each take the section under the arch, the front's
  shared between the piers and the door by their widths;
- the door, 2½ in of brick on edge;
- the firebox's outer walls: for each channel its long outer wall and the short wall that
  closes it, five courses high.

**Inside the hot gas** and losing nothing outward, taking their heat as the load does
(``inside``): the wall between the two fireboxes, the bag walls, and the floor's shelves
within the chamber's walls.

**Left out,** so the loss is a lower bound: the ground under the fireboxes (no floor is drawn
or counted: the fire lies on the ground, which no region here can stand for without a brick
over it), what radiates out of the two open mouths and up the chimney, the chimney's platform,
and the strip of the back wall the chimney stands against (taken as losing to the air).

**The fire** is a stoked one on the kiln's own draft (``stoked``), as the groundhog's. The two
fireboxes are taken as one fire: p.142 has them stoked in turn, "never full-stoke both sides
at once", which a steady fire does not show. The gas in the fireboxes and the chamber is one
well-stirred zone, so the firebox's walls are taken at the chamber's temperature, cooler than
a firebox runs.

**The air's way** (``route``): in at the two mouths, under the grate and up through it or
over it (``draft.intakes``; the mouths stay open while firing, the owner, 2026-11-18), along
the channels, up through the inlet flues in the floor, out beside the bag walls; then down
into the space before the shelves, along the floor's exit channel under the first shelves,
through the exit flue in the back wall and the liner's front, and up the chimney, in pieces
each at its own gas temperature (``chimney``). The fuel bed's and the ware's own resistance
have no source and are left out, so the air is an upper bound.

**The chimney** (``stack``) is the liners' flue, 9 in square, in their own thin wall. Its
front, up to the back wall's top, stands against the kiln and is taken to give and take
nothing there.

**The firer's two holds on the air** (``route``'s ``mouths`` and ``damper``; the owner,
2026-12-09: the book does not say how much of a mouth is covered, "some people will close
the mouth up partially to control the intake of air. That in combination with different
damper settings needs to be taken into account"). A mouth part covered is its intakes that
share open (``draft.Path.opened``). The damper is in both of the book's logs by its setting
(p.142, p.309) and in no figure: it is taken as a slab a shelf thick across the flue at the
height of the back wall's top, open across the flue's whole width for a share of its depth
(Idelchik's 8-4, ``draft.gaps``); its kind and place are this model's. Neither is part of
the kiln as built, so both are open unless asked for.

**The mouths' glow** (``mouths_glow``) is what the open part of the two mouths radiates to
the room if it is black and as hot as the chamber's faces: an opening into a deep hot box.
It is the most the mouths can radiate, not what they do: a firebox's faces near an open
mouth are cooler than the chamber's, and wood stands in the mouth. It is reported beside
the heat the fire leaves in the kiln and is not taken from it (``fluid-dynamics.md`` §5.7
and §5.8 have a flow model's figure for the same thing).
"""

from __future__ import annotations

from kilndesigner import library
from kilndesigner.resolved import fast_fire, firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.fast_fire import FastFireGeometry, FastFireKiln
from kilndesigner.resolved.firing import Charge, Region, SteadyLoss
from kilndesigner.resolved.stoked import (
    Atmosphere,
    Drawn,
    Hearth,
    SettledPath,
    Stoked,
    StokedFiring,
)
from kilndesigner.thermal.surface import STEFAN_BOLTZMANN, StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import draft, gas

CHANNELS = "firebox channels, under the floor"
INLET_FLUES = "inlet flues, through the floor"
EXIT_CHANNEL = "floor's exit channel, under the first shelves"
EXIT = "exit flue, through the back wall"
DAMPER = "damper, a slab across the flue"
FIREBOXES = 2
PIECES = 4  # the chimney's, up its height


def regions(kiln: FastFireKiln) -> tuple[Region, ...]:
    g = FastFireGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    light = library.material(kiln.chamber.material.text())
    w, high = g.wide, g.springing - g.floor
    tall = StillAirSurface("vertical", g.top - g.firebox_top, brick)
    plan, edge = g.width * g.depth, 2 * (g.width + g.depth)
    share = g.door / g.inside_width
    flue = g.exit_width * g.exit_height
    return (
        Region(
            "arch",
            light,
            w,
            lambda x: (g.radius + x) * 2 * g.skew * (g.inside_depth + 2 * x),
            # A face up: L = area / perimeter of its plan
            StillAirSurface("facing_up", plan / edge, brick),
        ),
        Region("side walls", light, w, lambda x: 2 * (g.inside_depth + 2 * x) * high, tall),
        Region(
            "back wall",
            light,
            w,
            lambda x: (g.inside_width + 2 * x) * high + g.segment_area - flue,
            tall,
        ),
        Region(
            "front piers",
            light,
            w,
            lambda x: (g.inside_width - g.door + 2 * x) * high + (1 - share) * g.segment_area,
            tall,
        ),
        Region(
            "door",
            library.material(kiln.door.material.text()),
            g.thick,
            lambda x: g.door * high + share * g.segment_area,
            tall,
        ),
        Region(
            "firebox walls",
            library.material(kiln.foundation.material.text()),
            w,
            lambda x: FIREBOXES * (g.channel_length + g.channel) * g.firebox_top,
            StillAirSurface("vertical", g.firebox_top, brick),
        ),
    )


def steady_loss(kiln: FastFireKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def _brick(material_id: str, volume: float) -> Charge:
    """A volume of a library brick as a mass with its own heat."""
    material = library.material(material_id)
    heat = material.specific_heat
    if heat is None:
        raise ValueError(f"{material.id} has no sourced specific heat, so it can't be fired")
    density = si(parse_quantity(material.density, "[mass] / [length] ** 3"), "kg/m**3")
    return Charge(volume * density, HeatCapacity(*heat.to_points()))


def shelf_weight(kiln: FastFireKiln) -> float:
    """One setting shelf's (kg)."""
    return si(kiln.shelves.weight.quantity("[mass]"), "kg")


def inside(kiln: FastFireKiln) -> tuple[Charge, ...]:
    """What stands wholly in the hot gas: the wall between the fireboxes (taken its length
    between the two short walls), the bag walls' bricks, and the floor's shelves within the
    chamber's walls, weighed as the setting's shelves are by their volume, their heat the
    load's stand-in's."""
    g = FastFireGeometry.of(kiln)
    middle = (g.width - 2 * g.wide) * g.wide * g.firebox_top
    bag = sum(b.volume for b in fast_fire.setting(g, "", "") if b.part == fast_fire.BAG)
    floor = (g.inside_width * g.inside_depth - FIREBOXES * g.wide * g.channel) * g.shelf_thickness
    per_volume = shelf_weight(kiln) / (g.shelf_long * g.shelf_wide * g.shelf_thick)
    stand_in = _brick(kiln.load.material.text(), 1.0)
    return (
        _brick(kiln.foundation.material.text(), middle),
        _brick(kiln.bag_wall.material.text(), bag),
        Charge(floor * per_volume, stand_in.heat),
    )


def wood(kiln: FastFireKiln) -> gas.Fuel:
    """The wood as fired: its moisture and its net heating value, on the surrogate analysis."""
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def stack(kiln: FastFireKiln) -> Stack:
    """The chimney as the heat model takes it."""
    g = FastFireGeometry.of(kiln)
    return Stack(
        g.chimney_height,
        g.chimney_inside,
        g.chimney_inside,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        shared=g.chimney_inside,
        shared_to=g.top - g.firebox_top,
        pieces=PIECES,
    )


def shelves_in_load(kiln: FastFireKiln) -> float:
    """How many shelves the load's weight of shelves is."""
    return si(kiln.load.shelves.quantity("[mass]"), "kg") / shelf_weight(kiln)


def hearth(kiln: FastFireKiln) -> Hearth:
    """The kiln as its gas sees it: the chamber's floor (less the two inlet flues), walls,
    ends and arch; each firebox's floor, roof, two long walls and closed end; and both faces
    of every shelf in the load. The ware's own faces are left out (no piece is sized), so the
    gas has less to give its heat to than in a set kiln. The gas's volume is the chamber's
    and the fireboxes'; its way past the setting is the chamber's plan less the shelves'."""
    g = FastFireGeometry.of(kiln)
    high = g.springing - g.floor
    plan = g.inside_width * g.inside_depth
    chamber = (
        plan
        - FIREBOXES * g.wide * g.channel
        + 2 * g.inside_depth * high
        + 2 * (g.inside_width * high + g.segment_area)
        + 2 * g.skew * g.radius * g.inside_depth
    )
    box = (
        2 * g.channel * g.channel_length
        + 2 * g.channel_length * g.firebox_top
        + g.channel * g.firebox_top
    )
    shelves = 2 * shelves_in_load(kiln) * g.shelf_long * g.shelf_wide
    volume = g.chamber_volume + FIREBOXES * g.channel * g.channel_length * g.firebox_top
    open_plan = plan - g.shelf_long * g.setting_depth
    edge = 2 * (g.inside_width + g.inside_depth) + 2 * (g.shelf_long + g.setting_depth)
    return Hearth(
        chamber + FIREBOXES * box + shelves,
        volume,
        kiln.shell.brick_emissivity.number(),
        (open_plan, edge, high),
    )


def atmosphere(kiln: FastFireKiln) -> Atmosphere:
    """How the design says the kiln is fired."""
    f = kiln.fire
    return Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())


def pace(kiln: FastFireKiln) -> float:
    """The design's rate of climb (K/s)."""
    return si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")


def intakes(g: FastFireGeometry) -> draft.Element:
    """The two mouths as the air's way in: each open its whole width, under the grate's bars
    and over them, the air under them going up through the grate."""
    below = FIREBOXES * g.channel * (g.grate_height - g.grate_bar)
    above = FIREBOXES * g.channel * (g.firebox_top - g.grate_height)
    grate = FIREBOXES * g.grate_width * g.grate_length
    bars = draft.bar_grate(g.grate_pitch - g.grate_bar, g.grate_bar)
    reference = "the mouths open while firing (the owner, 2026-11-18); Olsen p.204, Fig. 8-13"
    ins = draft.Intakes((below, below), (above, above), reference)
    return draft.intakes(ins, grate, bars, FIREBOXES)


def damper_piece(kiln: FastFireKiln) -> int:
    """Which piece of the chimney a damper at the back wall's top stands in (from 0)."""
    g = FastFireGeometry.of(kiln)
    up = stack(kiln)
    return min(up.pieces - 1, int((g.top - g.firebox_top) / up.piece))


def route(kiln: FastFireKiln, *, mouths: float = 1.0, damper: float = 1.0) -> draft.Path:
    """The kiln's gas path as the draft solver's elements, in the gas's order, from the
    mouths' middle to the chimney's top. ``mouths``: the share of each mouth left open.
    ``damper``: the share of the flue a damper leaves open."""
    if not 0 < damper <= 1:
        raise ValueError("a damper leaves a share of the flue open: more than 0, at most 1")
    g = FastFireGeometry.of(kiln)
    up = stack(kiln)
    rising = list(up.elements(g.floor + g.exit_height / 2 - g.firebox_top))
    if damper < 1:
        piece = damper_piece(kiln)
        slot = draft.gaps(
            DAMPER,
            up.zones[piece],
            1,
            g.chimney_inside,
            damper * g.chimney_inside,
            g.shelf_thick,
            up.area,
        )
        rising[2 * (piece + 1) : 2 * (piece + 1)] = slot
    inlet = g.wide * g.channel
    under = g.shelf_long - 2 * g.thick  # the exit channel's width, between the bag walls
    before = g.inside_width * (g.shelves_front - g.wide)  # the space before the shelves
    flue = g.exit_width * g.exit_height
    middle = g.floor + g.exit_height / 2  # the exit flue's, above the ground
    elements = (
        intakes(g),
        draft.duct(CHANNELS, "chamber", g.channel, g.firebox_top, g.channel_length, FIREBOXES),
        draft.turn(
            "up into the inlet flues", "chamber", g.channel, g.firebox_top, g.wide, FIREBOXES
        ),
        draft.duct(INLET_FLUES, "chamber", g.wide, g.channel, g.shelf_thickness, FIREBOXES),
        draft.expansion(
            "out of the inlet flues, beside the bag walls",
            "chamber",
            inlet,
            g.side_space * g.inside_depth,
            FIREBOXES,
        ),
        draft.contraction("into the floor's exit channel", "chamber", under * g.wide, before),
        draft.duct(EXIT_CHANNEL, "chamber", under, g.wide, g.setting_depth),
        draft.column("the mouths up to the exit flue", "chamber", middle - g.firebox_top / 2),
        draft.entrance("into the exit flue", "chamber", flue),
        draft.duct(EXIT, "chamber", g.exit_width, g.exit_height, g.wide + g.chimney_wall),
        draft.turn_up(
            "up into the chimney",
            up.zones[0],
            g.exit_width,
            g.exit_height,
            g.chimney_inside,
            flue,
            up.area,
        ),
        *rising,
        draft.outlet("chimney top", up.zones[-1], up.area),
    )
    return draft.Path(
        elements, t_room=kiln.site.ambient.kelvin(), pressure=kiln.site.pressure()
    ).opened(mouths)


def stoker(kiln: FastFireKiln, *, mouths: float = 1.0, damper: float = 1.0) -> Stoked:
    """The kiln as a stoked one: its shell, its chamber, its chimney, its path and its fire;
    with each mouth and the flue a share open (``route``)."""
    return Stoked(
        regions(kiln),
        hearth(kiln),
        stack(kiln),
        route(kiln, mouths=mouths, damper=damper),
        wood(kiln),
        atmosphere(kiln),
        kiln.site.ambient.kelvin(),
        inside(kiln),
    )


def settled(
    kiln: FastFireKiln,
    chamber: float,
    air_ratio: float | None = None,
    *,
    mouths: float = 1.0,
    damper: float = 1.0,
) -> Drawn:
    """What the chimney draws through what is open, the wood keeping pace with the air, with
    the chamber held at a temperature (K) and the chimney warmed through; at the air ratio the
    design fires with there, or at one given."""
    return stoked.settled(stoker(kiln, mouths=mouths, damper=damper), chamber, air_ratio)


def gas_path(
    kiln: FastFireKiln,
    chamber: float,
    air_ratio: float | None = None,
    *,
    mouths: float = 1.0,
    damper: float = 1.0,
) -> SettledPath:
    """The path's flows, pressures and heat-transfer coefficients with the chamber held at a
    temperature (K). The gas's speed past the setting is over the chamber's plan less the
    shelves' (``hearth``)."""
    volume = FastFireGeometry.of(kiln).chamber_volume
    burning = stoker(kiln, mouths=mouths, damper=damper)
    return stoked.settled_path(burning, chamber, air_ratio, volume=volume)


def mouths_glow(kiln: FastFireKiln, chamber: float, mouths: float = 1.0) -> float:
    """W the open part of the two mouths radiates to the room at the most: black, and as hot
    as the chamber's faces (K). ``mouths``: the share of each left open."""
    g = FastFireGeometry.of(kiln)
    area = FIREBOXES * g.channel * g.firebox_top * mouths
    return STEFAN_BOLTZMANN * area * (chamber**4 - kiln.site.ambient.kelvin() ** 4)


def log(kiln: FastFireKiln) -> tuple[tuple[float, float], ...]:
    """The book's logged firing as its readings: (s after lighting, K)."""
    p = kiln.printed
    if p.log_times:
        if len(p.log_times) != len(p.log):
            raise ValueError(
                f"printed.log_times ({len(p.log_times)}) and printed.log ({len(p.log)}) differ"
            )
        return tuple(
            (si(t.quantity("[time]"), "s"), reading.kelvin())
            for t, reading in zip(p.log_times, p.log, strict=True)
        )
    if p.log_first is None or p.log_step is None or not p.log:
        return ()
    first = si(p.log_first.quantity("[time]"), "s")
    step = si(p.log_step.quantity("[time]"), "s")
    return tuple((first + i * step, reading.kelvin()) for i, reading in enumerate(p.log))


def fire(
    kiln: FastFireKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    logged: bool = False,
    open_up: bool = False,
    limit_hours: float = 48.0,
) -> StokedFiring:
    """The kiln's climb from cold to its rated temperature: flat out, nothing held back and
    the wood keeping pace with the air; or ``paced``, at the design's rate of climb wherever
    the kiln can do better than it; or ``logged``, along the book's logged firing wherever
    the kiln can keep to it; or paced and ``open_up``, the climb held by the fuel alone,
    everything open, until the fire is to reduce."""
    ambient = kiln.site.ambient.kelvin()
    follow = None
    if logged:
        points = log(kiln)
        if not points:
            raise ValueError("the design has no logged firing to follow")
        follow = stoked.curve(points, ambient)
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace(kiln) if paced else None,
        open_up=open_up,
        limit_hours=limit_hours,
        follow=follow,
    )
