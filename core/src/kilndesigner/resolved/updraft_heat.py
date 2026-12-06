"""The heat an Olsen updraft loses, what its burners leave in it, and how it climbs: the car
kiln (``updraft_car``) and the patent's kiln on a fixed floor (``updraft_box``), which differ
here only in their front (``_front``). The patent's kiln has five regions, its door the whole
front; the car kiln's six are described below.

**The shell.** Each region is a wall whose area grows from its hot face outward along the
mitres to the outside corners, by the thicknesses of the walls it meets:

- the two side walls and the back wall, a hot face and its backup (Olsen's Table 1-12);
- the front wall beside the door opening: the wall itself, and behind it the door's thickness
  of brick, so heat leaving through the front wall passes both. The door covers that face but
  for the strip at the right where the wall's own brick is carried forward as the door's
  extension, as thick as the door. The whole layer is taken as the door's material: where the
  door is of another brick than the walls, that strip (a tenth of this face) is counted as
  door;
- the door over the opening: the door's own thickness, the opening's area straight through;
- the arch, a hot ring and its backup, taken at their thickness all over (the skewbacks' extra
  brick at the haunches is left out, so the arch's loss is an upper bound). Its outside is
  grown to the box's outside corners like the other faces, 7 in each side and to the door's
  outside at the front, though the arch itself stops at the front wall: the tops of the walls
  and of the door are counted as arch;
- the floor, the car's deck and the hearths beside it as one, a hot layer and its backup, its
  underside in still air over the car's frame.

Heat crossing the mitres is left out, the usual one-dimensional treatment of a box's edges. Also
left out: the 9 in throat through the front wall (its jambs and the face arch's underside are
hot faces too), what radiates out of the open exit flues and burner ports, the gaps round the
car and the door, and the steel frame, which is a path round the brick wherever it touches it.

**The flame.** Atmospheric burners, one under each port, throttled by the gas pressure to the
design's firing rate, heat for each cubic foot of chamber; or, where the design gives no rate,
each at its published rating, which is what a maker's gas requirement adds up. A burner's
published rating says what it gives at one pressure; through one orifice the input goes as the
square root of the pressure (Olsen p.216), and on natural gas that is carried only within low
pressure, 11 in w.c. (p.215).
A burner asked for more than that covers is refused. The gas burns at the design's air ratio;
its products are Cantera's equilibrium mixture (``v2.heat.gas``) and leave at the chamber's
temperature, as in ``box_gas_heat``. Inputs are on the gas's higher heating value.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved import firing
from kilndesigner.resolved.box_gas_heat import BTU_HR, FUELS, Flame
from kilndesigner.resolved.firing import Backing, Firing, Region, SteadyLoss
from kilndesigner.resolved.updraft_box import BoxGeometry
from kilndesigner.resolved.updraft_kinds import Geometry, UpdraftKiln, geometry
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import burners as venturi
from kilndesigner.v2.heat import gas

IN_WC = 249.0889  # Pa
PSI = 6894.757293168361  # Pa
NATURAL_GAS = "natural-gas"
STORED_STEPS = 200  # temperature steps through a layer for the heat it holds


def _wall_layers(kiln: UpdraftKiln) -> tuple[library.Material, library.Material]:
    c = kiln.chamber
    return library.material(c.material.text()), library.material(c.backup_material.text())


def _face(
    a: float, b: float, grow_a: float, grow_b: float, through: float, extra: float = 0.0
) -> Callable[[float], float]:
    """A rectangular hot face a × b, each side growing to its outside length through the
    region's whole thickness."""
    return lambda x: (a + x * grow_a / through) * (b + x * grow_b / through) + extra


def _front(kiln: UpdraftKiln, g: Geometry, tall: StillAirSurface) -> tuple[Region, ...]:
    """What closes the front, as the heat sees it. The patent's kiln: its door, the whole
    front, taken at its own thickness all over like a wall. Counted as door, which they are
    not: the strips of the walls' backup brick carried forward beside it, and the end of the
    arch's backup ring over its top. Left out: the open gaps beside, under and over the door.
    The car kiln: the front wall with the door behind it, and the door alone over the
    opening."""
    door = library.material(kiln.door.material.text())
    up_down = g.arch_thickness + g.floor + g.floor_backup
    segment = g.curve.segment_area
    if isinstance(g, BoxGeometry):
        whole = _face(g.width, g.height, 2 * g.wall_thickness, up_down, g.door, segment)
        return (Region("door", door, g.door, whole, tall),)
    through = g.reveal + g.door  # the front wall and the door closed on it
    whole = _face(g.width, g.height, 2 * g.wall_thickness, up_down, through, segment)
    hot, _ = _wall_layers(kiln)
    return (
        Region(
            "front wall",
            hot,
            g.reveal,
            lambda x: whole(x) - g.opening_area,
            tall,
            (Backing(door, g.door),),
        ),
        Region("door", door, g.door, lambda x: g.opening_area, tall),
    )


def regions(kiln: UpdraftKiln) -> tuple[Region, ...]:
    """The shell: the side walls, the back wall, the front (``_front``), the arch, the floor."""
    g = geometry(kiln)
    brick = kiln.shell.brick_emissivity.number()
    hot, cold = _wall_layers(kiln)
    wall = g.wall_thickness
    # What the chamber's depth gains to the outside: the back wall, and the front to the
    # door's outside
    along = wall - g.front
    floor = g.floor + g.floor_backup
    up_down = g.arch_thickness + floor
    plan = g.outside_width * (g.back - g.front)
    tall = StillAirSurface("vertical", g.top - g.bottom, brick)
    one_side = _face(g.depth, g.height, along, up_down, wall)
    return (
        Region(
            "side walls", hot, g.wall, lambda x: 2 * one_side(x), tall, (Backing(cold, g.backup),)
        ),
        Region(
            "back wall",
            hot,
            g.wall,
            _face(g.width, g.height, 2 * wall, up_down, wall, g.curve.segment_area),
            tall,
            (Backing(cold, g.backup),),
        ),
        *_front(kiln, g, tall),
        Region(
            "arch",
            library.material(kiln.arch.material.text()),
            g.arch,
            _face(g.arch_length, g.depth, 2 * wall, along, g.arch_thickness),
            # A face up: L = area / perimeter
            StillAirSurface("facing_up", plan / (2 * (g.outside_width + g.back - g.front)), brick),
            (Backing(library.material(kiln.arch.backup_material.text()), g.arch_backup),),
        ),
        Region(
            "floor",
            library.material(kiln.floor.material.text()),
            g.floor,
            _face(g.width, g.depth, 2 * wall, along, floor),
            # A face down: 2R/π of the disc of the same area (Jaffer)
            StillAirSurface("facing_down", 2 * math.sqrt(plan / math.pi) / math.pi, brick),
            (Backing(library.material(kiln.floor.backup_material.text()), g.floor_backup),),
        ),
    )


def steady_loss(kiln: UpdraftKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


@dataclass(frozen=True)
class WallSample:
    """The side wall's build-up alone, flat, a unit of area, held at one hot-face temperature
    until it is steady: what a table of wall build-ups prints."""

    hot_face: float  # K
    cold_face: float  # K
    interface: float  # K, between the hot face's brick and its backup
    loss: float  # W/m²
    stored: float  # J/m² above the room's temperature


def _stored(
    material: library.Material, thickness: float, hot: float, cold: float, room: float
) -> float:
    """J/m² a layer holds above the room's temperature with its faces at two temperatures and a
    steady flow through it. Where k changes with temperature the profile isn't a straight line:
    with q the flow, dx = k dT / q, so the heat held is (ρ/q) ∫ (h(T) − h(room)) k(T) dT."""
    heat = material.specific_heat
    if heat is None:
        raise ValueError(
            f"{material.id} has no sourced specific heat, so the heat it holds isn't worked"
        )
    capacity = HeatCapacity(*heat.to_points())
    density = si(parse_quantity(material.density, "[mass] / [length] ** 3"), "kg/m**3")
    flow = material.k.integral(cold, hot) / thickness
    base = capacity.enthalpy(room)
    step = (hot - cold) / STORED_STEPS
    total = 0.0
    for i in range(STORED_STEPS):
        t = cold + (i + 0.5) * step
        total += (capacity.enthalpy(t) - base) * material.k.k(t) * step
    return density * total / flow


def wall_sample(kiln: UpdraftKiln, hot_face: float) -> WallSample:
    """The walls' two layers as a flat wall in still air at the site's temperature."""
    g = geometry(kiln)
    hot, cold = _wall_layers(kiln)
    room = kiln.site.ambient.kelvin()
    surface = StillAirSurface("vertical", g.top - g.bottom, kiln.shell.brick_emissivity.number())
    slabs = [Slab(hot.id, g.wall, hot.k), Slab(cold.id, g.backup, cold.k)]
    result = solve_wall(slabs, hot_face, room, surface)
    between = result.interfaces[0]
    stored = _stored(hot, g.wall, hot_face, between, room) + _stored(
        cold, g.backup, between, result.surface, room
    )
    return WallSample(hot_face, result.surface, between, result.heat_flow, stored)


def burner_count(kiln: UpdraftKiln) -> int:
    return 2 * kiln.burners.per_side.count()


def _fuel(kiln: UpdraftKiln) -> str:
    name = kiln.burners.fuel.text()
    if name not in FUELS:
        raise ValueError(f"no fuel {name!r}; the fuels worked are: {', '.join(sorted(FUELS))}")
    return name


def design_input(kiln: UpdraftKiln) -> float:
    """The heat the burners put in at full fire (W, on the higher heating value): the design's
    firing rate over the chamber's volume. Where the design gives no rate, every burner at its
    published rating: on natural gas a venturi burner has one, at one pressure. On propane its
    ratings are a range of pressures, so a design must say."""
    rate = kiln.burners.firing_rate
    if rate is not None:
        per_volume = si(rate.quantity("[power] / [length] ** 3"), "W/m**3")
        return per_volume * geometry(kiln).chamber_volume
    model = kiln.burners.model.text()
    rated = venturi.curve(model).natural_gas
    if _fuel(kiln) != NATURAL_GAS or rated is None:
        raise ValueError(
            f"{model} has one published rating only on natural gas; on another gas the design "
            "must give burners.firing_rate"
        )
    return burner_count(kiln) * rated[1] * BTU_HR


@dataclass(frozen=True)
class Burners:
    """The venturi burners at the design's full fire, against their published ratings."""

    model: str
    count: int
    each: float  # W, on the higher heating value
    pressure: float  # Pa of gas at the burner that gives it
    most: float  # W each: the most the published ratings cover on this gas
    most_pressure: float  # Pa, where it gives that
    basis: str  # how the ratings were read


def burners(kiln: UpdraftKiln) -> Burners:
    """Each burner's share of the design's input and the gas pressure that gives it. A burner
    with no published rating on the gas, or asked for more than its ratings cover, is refused."""
    model = kiln.burners.model.text()
    count = burner_count(kiln)
    each = design_input(kiln) / count
    curve = venturi.curve(model)
    if _fuel(kiln) == NATURAL_GAS:
        if curve.natural_gas is None:
            raise ValueError(f"{model}: no rating on natural gas is published")
        in_wc, rating = curve.natural_gas
        rated_psi = in_wc / venturi.IN_WC_PER_PSI
        low = venturi.LOW_PRESSURE_PSI
        most = venturi.carried(rating, rated_psi, low, "natural_gas") * BTU_HR
        psi = rated_psi * (each / (rating * BTU_HR)) ** 2
        basis = (
            f"{rating:,.0f} BTU/hr at {in_wc:g} in w.c. on natural gas (Olsen p.222), carried "
            "by the square root of the pressure (p.216) within low pressure, 11 in w.c. (p.215)"
        )
        most_psi = low
    else:
        least, most = curve.btu_hr[0] * BTU_HR, curve.btu_hr[-1] * BTU_HR
        most_psi = curve.psi[-1]
        basis = (
            f"its published propane ratings on one orifice, {curve.btu_hr[0]:,.0f} to "
            f"{curve.btu_hr[-1]:,.0f} BTU/hr at {curve.psi[0]:g} to {curve.psi[-1]:g} psi"
        )
        if each < least:
            raise ValueError(
                f"each {model} would give {each / BTU_HR:,.0f} BTU/hr, below {basis}: how far "
                "down it turns isn't published"
            )
        psi = curve.pressure_for(min(each, most) / BTU_HR)
    if each > most * (1 + 1e-9):
        raise ValueError(
            f"each {model} would have to give {each / BTU_HR:,.0f} BTU/hr, more than "
            f"{most / BTU_HR:,.0f}, the most its ratings cover: {basis}"
        )
    return Burners(model, count, each, psi * PSI, most, most_psi * PSI, basis)


def flame(kiln: UpdraftKiln) -> Flame:
    """The burners at the design's full fire. Burners asked for more than their published
    ratings cover are refused."""
    fuel = FUELS[_fuel(kiln)]()
    burners(kiln)
    gross = design_input(kiln)
    products = gas.products(fuel, kiln.burners.air_ratio.number(), kiln.site.ambient.kelvin())
    return Flame(gross, gross / fuel.hhv, products)


def fire(kiln: UpdraftKiln, *, loaded: bool = True, limit_hours: float = 24.0) -> Firing:
    """The kiln's climb with the burners full on, to its rated temperature."""
    return firing.fire(
        regions(kiln),
        flame(kiln),
        ambient=kiln.site.ambient.kelvin(),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        limit_hours=limit_hours,
    )
