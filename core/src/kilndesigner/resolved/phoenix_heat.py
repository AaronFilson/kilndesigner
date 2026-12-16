"""Thermal loss, natural draft path, and stoked wood firing for Phoenix-style kilns."""

from __future__ import annotations

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.firing import Charge, Region, SteadyLoss
from kilndesigner.resolved.phoenix import PhoenixGeometry, PhoenixKiln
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


def regions(kiln: PhoenixKiln) -> tuple[Region, ...]:
    """Chamber walls, door, longitudinal arch, firebox walls, and ground ash-pit floor."""
    g = PhoenixGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    ch_mat = library.material(kiln.chamber.material.text())
    arch_mat = library.material(kiln.arch.material.text())
    door_mat = library.material(kiln.door.material.text())
    fb_mat = library.material(kiln.firebox.material.text())
    fl_mat = library.material(kiln.floor.material.text())

    door_area = g.door_width * g.door_height
    seg = g.arch_curve.segment_area
    side_area = 2.0 * (g.depth * g.height + seg) - (
        door_area if g.door_side in ("left", "right") else 0.0
    )
    front_area = g.width * g.height - (door_area if g.door_side == "front" else 0.0)
    back_area = max(0.05, g.width * g.height - g.exit_area)
    plan = g.outside_width * g.body_depth
    tall = StillAirSurface("vertical", g.top - g.pit_floor, brick)
    fb_h = g.above_grate + g.below_grate
    fb_area = 2.0 * g.firebox_length * fb_h + g.fb_width * fb_h
    pit_plan = g.fb_width * g.firebox_length
    earth = ground.EarthSurface(SOIL, 10.0 * 3600.0, pit_plan)

    return (
        Region(
            "chamber walls",
            ch_mat,
            g.wall,
            lambda x: (
                max(0.05, side_area + front_area + back_area)
                + 4.0 * x * (g.height + g.arch_rise / 2)
            ),
            tall,
        ),
        Region(
            "door",
            door_mat,
            g.wall,
            lambda _x: door_area,
            tall,
        ),
        Region(
            "arch",
            arch_mat,
            g.arch_thickness,
            lambda x: (
                (g.arch_curve.radius + x) * 2.0 * g.arch_curve.half_angle * (g.width + 2.0 * x)
            ),
            StillAirSurface("facing_up", plan / (2.0 * (g.outside_width + g.body_depth)), brick),
        ),
        Region(
            "firebox walls",
            fb_mat,
            g.fb_wall,
            lambda _x: fb_area,
            StillAirSurface("vertical", fb_h, brick),
        ),
        Region(
            "ash pit ground",
            fl_mat,
            g.floor_thickness,
            lambda _x: pit_plan,
            earth,
        ),
    )


def steady_loss(kiln: PhoenixKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: PhoenixKiln) -> tuple[Charge, ...]:
    """Chamber floor slab separating the under-floor firebox from the ware chamber."""
    g = PhoenixGeometry.of(kiln)
    material = library.material(kiln.floor.material.text())
    heat = material.specific_heat
    if heat is None:
        raise ValueError(f"{material.id} has no sourced specific heat")
    density = si(parse_quantity(material.density, "[mass] / [length] ** 3"), "kg/m**3")
    vol = (g.width * g.depth - g.inlet_area) * g.floor_thickness
    return (Charge(vol * density, HeatCapacity(*heat.to_points())),)


def wood(kiln: PhoenixKiln) -> gas.Fuel:
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def stack(kiln: PhoenixKiln) -> Stack:
    g = PhoenixGeometry.of(kiln)
    return Stack(
        g.chimney_height,
        g.chimney_width,
        g.chimney_depth,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        shared=min(g.width, g.chimney_width),
        shared_to=min(g.chimney_height, g.crown),
        pieces=PIECES,
    )


def hearth(kiln: PhoenixKiln) -> Hearth:
    g = PhoenixGeometry.of(kiln)
    area = (
        g.width * g.depth
        + 2.0 * (g.depth * g.height + g.arch_curve.segment_area)
        + 2.0 * g.width * g.height
        + 2.0 * g.arch_curve.half_angle * g.arch_curve.radius * g.width
    )
    open_plan = max(0.05, g.width * g.depth - g.shelf_width * g.shelf_depth)
    edge = 2.0 * (g.width + g.depth) + 2.0 * (g.shelf_width + g.shelf_depth)
    return Hearth(
        area, g.chamber_volume, kiln.shell.brick_emissivity.number(), (open_plan, edge, g.height)
    )


def atmosphere(kiln: PhoenixKiln) -> Atmosphere:
    f = kiln.fire
    return Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())


def pace(kiln: PhoenixKiln) -> float:
    return si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")


def route(kiln: PhoenixKiln) -> draft.Path:
    """Air at rear arched mouth -> grate -> firebox -> front inlet -> chamber -> exit -> chimney."""
    g = PhoenixGeometry.of(kiln)
    up = stack(kiln)
    below = g.fb_width * (g.below_grate - g.bar_thickness)
    above = g.fb_width * g.above_grate
    grate_area = g.fb_width * (g.chimney_y1 - g.inlet_length * 0.4)
    bars = draft.bar_grate(g.bar_pitch - g.bar_width, g.bar_width)
    ins = draft.Intakes(
        (below, below),
        (above, above),
        "Olsen p.147 Fig. 5-67: rear arched firebox mouth under chimney over crosswise grate bars",
    )
    return draft.Path(
        (
            draft.intakes(ins, grate_area, bars, 1),
            draft.duct(
                "under-floor firebox",
                "chamber",
                g.fb_width,
                g.above_grate,
                g.firebox_length,
            ),
            draft.column("up inlet flue", "chamber", g.above_grate + g.floor_thickness),
            draft.turn_up(
                "into front inlet flue",
                "chamber",
                g.inlet_width,
                g.inlet_length,
                g.width,
                g.inlet_area,
                g.width * g.depth,
            ),
            draft.duct("inlet flue", "chamber", g.inlet_width, g.inlet_length, g.floor_thickness),
            draft.duct("chamber cross-flow", "chamber", g.width, g.height, g.depth),
            draft.entrance("into rear exit flue", "chamber", g.exit_area),
            draft.duct("exit flue", "chamber", g.exit_width, g.exit_height, g.wall),
            draft.turn_up(
                "up into chimney",
                up.zones[0],
                g.chimney_width,
                g.chimney_depth,
                g.chimney_width,
                g.exit_area,
                up.area,
            ),
            *up.elements(g.exit_height / 2),
            draft.outlet("chimney top", up.zones[-1], g.chimney_area),
        ),
        t_room=kiln.site.ambient.kelvin(),
    )


def stoker(kiln: PhoenixKiln) -> Stoked:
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


def settled(kiln: PhoenixKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def gas_path(kiln: PhoenixKiln, chamber: float, air_ratio: float | None = None) -> SettledPath:
    return stoked.settled_path(
        stoker(kiln), chamber, air_ratio, volume=PhoenixGeometry.of(kiln).chamber_volume
    )


def fire(
    kiln: PhoenixKiln,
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
