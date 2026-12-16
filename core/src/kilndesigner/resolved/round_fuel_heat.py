"""Thermal loss, natural draft path, and stoked wood firing for circular bottle kilns."""

from __future__ import annotations

import math

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.firing import Charge, Region, SteadyLoss
from kilndesigner.resolved.round_fuel import RoundFuelGeometry, RoundFuelKiln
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


def regions(kiln: RoundFuelKiln) -> tuple[Region, ...]:
    """Cylindrical wall, bricked door, spherical dome ceiling, firebox plinth & earth pit."""
    g = RoundFuelGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    w_mat = library.material(kiln.chamber.material.text())
    d_mat = library.material(kiln.door.material.text())
    dm_mat = library.material(kiln.dome.material.text())
    fb_mat = library.material(kiln.firebox.material.text())
    fl_mat = library.material(kiln.floor.material.text())

    door_area = g.door_width * g.door_height
    wall_in_area = math.pi * g.diameter * g.height - door_area
    wall_grow = 2.0 * math.pi * (g.diameter / 2.0 + g.wall) * g.height - wall_in_area
    tall = StillAirSurface("vertical", g.height, brick)

    dome_arc_len = sum(
        math.hypot(r1 - r0, z1 - z0)
        for r0, z0, r1, z1 in (
            (
                g.r_in * math.sin(math.pi / 2 * i / 12),
                g.dome_in_z(g.r_in * math.sin(math.pi / 2 * i / 12)),
                g.r_in * math.sin(math.pi / 2 * (i + 1) / 12),
                g.dome_in_z(g.r_in * math.sin(math.pi / 2 * (i + 1) / 12)),
            )
            for i in range(12)
        )
    )
    _ = dome_arc_len
    dome_in_area = max(0.2, 2.0 * math.pi * g.dome_radius * g.dome_rise - g.exit_area)
    plan_char = g.r_out / 2.0

    pit_area = g.ash_pit_width * g.fb_length
    fb_h = g.above_grate + g.below_grate
    fb_walls_area = 2.0 * g.fb_length * fb_h + g.mouth_width * fb_h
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
            StillAirSurface("facing_up", plan_char, brick),
        ),
        Region(
            "firebox walls",
            fb_mat,
            g.wall,
            lambda _x: fb_walls_area,
            StillAirSurface("vertical", fb_h, brick),
        ),
        Region("ash pit ground", fl_mat, g.floor_thickness, lambda _x: pit_area, earth),
    )


def steady_loss(kiln: RoundFuelKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: RoundFuelKiln) -> tuple[Charge, ...]:
    """Perforated 14 in floor slab and 2 ft circular bagwall heated inside the kiln."""
    g = RoundFuelGeometry.of(kiln)
    fl_mat = library.material(kiln.floor.material.text())
    bg_mat = library.material(kiln.bagwall.material.text())
    if fl_mat.specific_heat is None or bg_mat.specific_heat is None:
        raise ValueError("floor and bagwall materials require specific heat")
    fl_dens = si(parse_quantity(fl_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
    bg_dens = si(parse_quantity(bg_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
    fl_vol = max(0.05, (math.pi * g.r_in**2 - g.inlet_area) * g.floor_thickness)
    bg_vol = (
        2.0
        * math.pi
        * (g.bag_radius + 0.5 * g.bag_thickness)
        * g.bag_thickness
        * g.bag_height
        * 0.7
    )
    return (
        Charge(fl_vol * fl_dens, HeatCapacity(*fl_mat.specific_heat.to_points())),
        Charge(bg_vol * bg_dens, HeatCapacity(*bg_mat.specific_heat.to_points())),
    )


def wood(kiln: RoundFuelKiln) -> gas.Fuel:
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def stack(kiln: RoundFuelKiln) -> Stack:
    """Equivalent square flue area matching the conical bottle chimney mean cross-section."""
    g = RoundFuelGeometry.of(kiln)
    d_eq = math.sqrt(math.pi * 0.25 * g.foot_diameter * g.top_diameter)
    return Stack(
        g.chimney_height,
        d_eq,
        d_eq,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        shared=0.0,
        shared_to=0.0,
        pieces=PIECES,
    )


def hearth(kiln: RoundFuelKiln) -> Hearth:
    g = RoundFuelGeometry.of(kiln)
    area = (
        math.pi * g.r_in**2
        + math.pi * g.diameter * g.height
        + 2.0 * math.pi * g.dome_radius * g.dome_rise
    )
    open_plan = max(0.25, math.pi * g.r_in**2 - g.shelf_width * g.shelf_depth)
    edge = math.pi * g.diameter + 2.0 * (g.shelf_width + g.shelf_depth)
    return Hearth(
        area, g.chamber_volume, kiln.shell.brick_emissivity.number(), (open_plan, edge, g.height)
    )


def atmosphere(kiln: RoundFuelKiln) -> Atmosphere:
    f = kiln.fire
    return Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())


def pace(kiln: RoundFuelKiln) -> float:
    return si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")


def route(kiln: RoundFuelKiln) -> draft.Path:
    """Ash pit -> 37-bar grate -> sub-floor plenum -> 24 inlets -> chamber -> 29 exits -> bottle."""
    g = RoundFuelGeometry.of(kiln)
    up = stack(kiln)
    below = g.ash_pit_width * g.below_grate * 0.65
    above = g.mouth_width * g.mouth_height
    grate_area = g.ash_pit_width * g.fb_length
    bars = draft.bar_grate(g.bar_gap, g.bar_width)
    ins = draft.Intakes(
        (below, below),
        (above, above),
        "Olsen pp. 166-168 Figs. 6-50/6-51: preheated ash pit + stoking mouth over 37-bar grate",
    )
    return draft.Path(
        (
            draft.intakes(ins, grate_area, bars, 1),
            draft.duct("sub-floor firebox", "chamber", g.ash_pit_width, g.above_grate, g.fb_length),
            draft.duct(
                "floor inlet flues",
                "chamber",
                g.inlet_width,
                g.inlet_length,
                g.floor_thickness,
                g.inlet_count,
            ),
            draft.duct(
                "updraft circular chamber", "chamber", g.diameter, g.diameter * 0.78, g.height
            ),
            draft.entrance("into dome exit flues", "chamber", g.exit_area),
            draft.duct(
                "dome exit flues",
                "chamber",
                g.exit_width,
                g.exit_length,
                g.dome_thickness,
                g.perim_exits + g.center_exits,
            ),
            draft.turn_up(
                "up into bottle cone",
                up.zones[0],
                up.width,
                up.depth,
                up.width,
                g.exit_area,
                up.area,
            ),
            *up.elements(g.dome_thickness),
            draft.outlet("bottle chimney top", up.zones[-1], g.cone_top_area),
        ),
        t_room=kiln.site.ambient.kelvin(),
    )


def stoker(kiln: RoundFuelKiln) -> Stoked:
    return Stoked(
        regions(kiln),
        hearth(kiln),
        stack(kiln),
        route(kiln),
        wood(kiln),
        atmosphere(kiln),
        kiln.site.ambient.kelvin(),
        inside(kiln),
    )


def settled(kiln: RoundFuelKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def gas_path(kiln: RoundFuelKiln, chamber: float, air_ratio: float | None = None) -> SettledPath:
    return stoked.settled_path(
        stoker(kiln), chamber, air_ratio, volume=RoundFuelGeometry.of(kiln).chamber_volume
    )


def fire(
    kiln: RoundFuelKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float = 24.0,
) -> StokedFiring:
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace(kiln) if paced else None,
        limit_hours=limit_hours,
    )
