"""Thermal loss, natural draft path, and stoked coal firing for circular downdraft kilns."""

from __future__ import annotations

import math

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.firing import Charge, Region, SteadyLoss
from kilndesigner.resolved.round_downdraft import RoundDowndraftGeometry, RoundDowndraftKiln
from kilndesigner.resolved.stoked import (
    Atmosphere,
    Drawn,
    Hearth,
    SettledPath,
    Stoked,
    StokedFiring,
)
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import draft, gas, ground

SOIL = ground.DRY
PIECES = 4


def regions(kiln: RoundDowndraftKiln) -> tuple[Region, ...]:
    """Chamber wall, bricked door, brick dome, 4 coal fireboxes & sub-floor pit ground."""
    g = RoundDowndraftGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    w_mat = library.material(kiln.chamber.material.text())
    d_mat = library.material(kiln.door.material.text())
    dm_mat = library.material(kiln.dome.material.text())
    fb_mat = library.material(kiln.fireboxes.material.text())
    fl_mat = library.material(kiln.chamber.floor_material.text())

    door_area = g.door_width * g.door_height
    inlets_area = g.inlet_area
    wall_in_area = max(0.2, math.pi * g.diameter * g.height - door_area - inlets_area)
    wall_grow = 2.0 * math.pi * (g.diameter / 2 + g.wall) * g.height - wall_in_area
    tall = StillAirSurface("vertical", g.height, brick)

    dome_in_area = max(0.2, 2.0 * math.pi * g.dome_radius * g.dome_rise)
    fb_h = g.above_grate + g.below_grate
    fb_area = g.fb_count * (2.0 * g.fb_depth * fb_h + g.fb_width * fb_h + g.fb_width * g.fb_depth)
    pit_area = math.pi * g.r_in**2
    earth = ground.EarthSurface(SOIL, 10.0 * 3600.0, pit_area)

    return (
        Region(
            "chamber wall",
            w_mat,
            g.wall,
            lambda x: wall_in_area + wall_grow * (x / g.wall),
            tall,
        ),
        Region("door", d_mat, g.wall, lambda _x: door_area, tall),
        Region(
            "dome ceiling",
            dm_mat,
            g.dome_thickness,
            lambda x: dome_in_area + 2.0 * math.pi * x * g.r_in,
            StillAirSurface("facing_up", g.r_out / 2.0, brick),
        ),
        Region(
            "fireboxes",
            fb_mat,
            g.fb_wall,
            lambda _x: fb_area,
            StillAirSurface("vertical", fb_h, brick),
        ),
        Region(
            "sub-floor ground",
            fl_mat,
            g.floor_thickness,
            lambda _x: pit_area,
            earth,
        ),
    )


def steady_loss(kiln: RoundDowndraftKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: RoundDowndraftKiln) -> tuple[Charge, ...]:
    """Perforated brick floor & interior bagwall curbing heated on both faces inside gas."""
    g = RoundDowndraftGeometry.of(kiln)
    fl_mat = library.material(kiln.chamber.floor_material.text())
    fb_mat = library.material(kiln.fireboxes.material.text())
    if fl_mat.specific_heat is None:
        raise ValueError(f"{fl_mat.id} has no sourced specific heat")
    if fb_mat.specific_heat is None:
        raise ValueError(f"{fb_mat.id} has no sourced specific heat")
    fl_dens = si(parse_quantity(fl_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
    fb_dens = si(parse_quantity(fb_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
    floor_vol = max(0.05, (math.pi * g.r_in**2 - g.exit_area) * g.floor_thickness)
    bag_vol = g.fb_count * (g.inlet_width * 1.3 * 0.114 * g.bagwall_height)
    return (
        Charge(floor_vol * fl_dens, HeatCapacity(*fl_mat.specific_heat.to_points())),
        Charge(bag_vol * fb_dens, HeatCapacity(*fb_mat.specific_heat.to_points())),
    )


def stack(kiln: RoundDowndraftKiln) -> Stack:
    g = RoundDowndraftGeometry.of(kiln)
    return Stack(
        g.chimney_height,
        g.chimney_width,
        g.chimney_depth,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        shared=0.0,
        shared_to=0.0,
        pieces=PIECES,
    )


def route(kiln: RoundDowndraftKiln) -> draft.Path:
    """Four radial coal fireboxes -> bagwalls -> chamber downdraft -> floor exits -> 30 ft stack."""
    g = RoundDowndraftGeometry.of(kiln)
    up = stack(kiln)
    pit_open = g.fb_width * g.below_grate
    stoke_open = g.stoke_width * g.stoke_height
    grate_area = g.fb_width * g.fb_depth
    pitch = max(g.bar_size + 0.02, g.fb_depth / max(1, g.bar_count))
    bars = draft.bar_grate(pitch - g.bar_size, g.bar_size)
    ins = draft.Intakes(
        (pit_open, pit_open),
        (stoke_open, stoke_open),
        "Singh Fig. 5-11: 4 radial coal fireboxes with under-grate ash pits & stoke ports",
    )
    elems: list[draft.Element] = [
        draft.intakes(ins, grate_area, bars, g.fb_count),
        draft.duct("firebox inlets", "chamber", g.inlet_width, g.inlet_height, g.wall, g.fb_count),
        draft.duct("chamber downdraft", "chamber", g.diameter, g.height * 0.75, g.height),
        draft.entrance("into floor exit flues", "chamber", g.exit_area),
        draft.duct(
            "floor exits", "chamber", g.exit_width, g.exit_length, g.floor_thickness, g.exit_count
        ),
        draft.duct(
            "connecting flue tunnel",
            "chamber",
            g.channel_width,
            g.channel_height,
            g.channel_length,
        ),
        draft.turn_up(
            "up into 30 ft stack",
            up.zones[0],
            g.chimney_width,
            g.chimney_depth,
            g.chimney_width,
            g.channel_width * g.channel_height,
            up.area,
        ),
        *up.elements(g.channel_height / 2),
        draft.outlet("chimney top", up.zones[-1], g.chimney_area),
    ]
    return draft.Path(tuple(elems), t_room=kiln.site.ambient.kelvin())


def coal(kiln: RoundDowndraftKiln) -> gas.Fuel:
    """Bituminous Grade-B coal using real Cantera solid combustion products."""
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.solid(
        "bituminous steam coal",
        "coal",
        gas.COAL_REFERENCE_BAND.composition,
        kiln.fire.moisture.number(),
        net,
        gas.COAL_REFERENCE_BAND.reference,
    )


def hearth(kiln: RoundDowndraftKiln) -> Hearth:
    g = RoundDowndraftGeometry.of(kiln)
    area = math.pi * g.diameter * g.height + 2.0 * math.pi * g.r_in**2
    sr = g.shelf_diameter / 2
    open_plan = max(0.25, math.pi * (g.r_in**2 - sr**2))
    edge = 2.0 * math.pi * (g.r_in + sr)
    return Hearth(
        area,
        g.chamber_volume,
        kiln.shell.brick_emissivity.number(),
        (open_plan, edge, g.height),
    )


def stoker(kiln: RoundDowndraftKiln) -> Stoked:
    f = kiln.fire
    atm = Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())
    return Stoked(
        regions(kiln),
        hearth(kiln),
        stack(kiln),
        route(kiln),
        coal(kiln),
        atm,
        kiln.site.ambient.kelvin(),
        inside(kiln),
    )


def coal_path(
    kiln: RoundDowndraftKiln, chamber: float, air_ratio: float | None = None
) -> SettledPath:
    g = RoundDowndraftGeometry.of(kiln)
    return stoked.settled_path(stoker(kiln), chamber, air_ratio, volume=g.chamber_volume)


def coal_settled(kiln: RoundDowndraftKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def fire(
    kiln: RoundDowndraftKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float = 24.0,
) -> StokedFiring:
    pace_rate = si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace_rate if paced else None,
        limit_hours=limit_hours,
    )
