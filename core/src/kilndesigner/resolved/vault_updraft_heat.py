"""Thermal loss, natural updraft buoyancy, and stoked wood firing for vaulted updraft kilns."""

from __future__ import annotations

import math

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.firing import Charge, Region, SteadyLoss
from kilndesigner.resolved.stoked import (
    Atmosphere,
    Drawn,
    Hearth,
    SettledPath,
    Stoked,
    StokedFiring,
)
from kilndesigner.resolved.vault_updraft import VaultUpdraftGeometry, VaultUpdraftKiln
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import draft, gas, ground

SOIL = ground.DRY
PIECES = 4


def regions(kiln: VaultUpdraftKiln) -> tuple[Region, ...]:
    """Chamber walls, vaulted/sail-dome roof, firebox brickwork, and sub-floor earth."""
    g = VaultUpdraftGeometry.of(kiln)
    em = kiln.shell.brick_emissivity.number()
    w_mat = library.material(kiln.chamber.material.text())
    r_mat = library.material(kiln.chamber.roof_material.text())
    fl_mat = library.material(kiln.chamber.floor_material.text())
    fb_mat = library.material(kiln.firebox.material.text())

    h_avg = 0.5 * (g.height_front + g.height_back) + g.below_height * 0.65
    wall_area = max(0.4, 2.0 * (g.width + g.length) * h_avg)
    roof_area = max(0.3, g.width * g.length * 1.15 - g.exhaust_area)
    pit_area = g.width * g.length
    earth = ground.EarthSurface(SOIL, 16.0 * 3600.0, pit_area)

    return (
        Region(
            "chamber & firebox walls",
            w_mat,
            g.wall,
            lambda _x: wall_area,
            StillAirSurface("vertical", h_avg, em),
        ),
        Region(
            "vault / sail dome",
            r_mat,
            g.wall,
            lambda _x: roof_area,
            StillAirSurface("facing_up", g.width, em),
        ),
        Region(
            "firebox & sub-floor earth",
            fb_mat if g.mode != "ring-arches" else fl_mat,
            g.floor_thickness,
            lambda _x: pit_area,
            earth,
        ),
    )


def steady_loss(kiln: VaultUpdraftKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: VaultUpdraftKiln) -> tuple[Charge, ...]:
    """Suspended perforated brick floor & ring-arch / bagwall masonry heated inside gas stream."""
    g = VaultUpdraftGeometry.of(kiln)
    fl_mat = library.material(kiln.chamber.floor_material.text())
    if fl_mat.specific_heat is None:
        raise ValueError(f"{fl_mat.id} has no sourced specific heat")
    fl_dens = si(parse_quantity(fl_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
    fl_vol = max(0.05, (g.width * g.length - g.floor_inlet_area) * g.floor_thickness)
    return (Charge(fl_vol * fl_dens, HeatCapacity(*fl_mat.specific_heat.to_points())),)


def stack(kiln: VaultUpdraftKiln) -> Stack:
    g = VaultUpdraftGeometry.of(kiln)
    c_avg = 0.5 * (g.crown_front + g.crown_back)
    col_h = max(1.5, g.below_height + c_avg + g.floor_rise + g.wall)
    eq_side = max(0.20, math.sqrt(g.exhaust_area))
    return Stack(
        col_h,
        eq_side,
        eq_side,
        library.material(kiln.chamber.roof_material.text()),
        g.wall,
        kiln.shell.brick_emissivity.number(),
        shared=0.5 * eq_side,
        shared_to=0.5 * col_h,
        pieces=PIECES,
    )


def route(kiln: VaultUpdraftKiln) -> draft.Path:
    """Updraft flow from firebox mouths -> under-floor flues -> perforated floor -> vault exits."""
    g = VaultUpdraftGeometry.of(kiln)
    up = stack(kiln)
    mouth_a = max(0.06, g.fb_count * g.mouth_width * g.mouth_height)
    ins = draft.Intakes(
        (mouth_a * 0.45, mouth_a * 0.45),
        (mouth_a * 0.55, mouth_a * 0.55),
        "Firebox mouth & air supplies",
    )
    elems = [
        draft.intakes(ins, max(0.25, g.fb_width * g.fb_length * 0.45), None, g.fb_count),
        draft.duct("firebox / sub-chamber", "chamber", g.fb_width, g.below_height, g.fb_length),
        draft.entrance("into floor flues", "chamber", g.floor_inlet_area),
        draft.duct(
            "perforated floor flues",
            "chamber",
            g.floor_flue_width,
            g.floor_flue_length,
            g.floor_thickness,
            g.floor_flue_count,
        ),
        draft.duct(
            "ware chamber updraft",
            "chamber",
            g.width * 0.85,
            0.5 * (g.crown_front + g.crown_back),
            0.5 * (g.crown_front + g.crown_back),
        ),
        draft.entrance("into roof exits", up.zones[0], g.exhaust_area),
        *up.elements(0.25),
        draft.outlet("vault roof exhaust", up.zones[-1], g.exhaust_area),
    ]
    return draft.Path(tuple(elems), t_room=kiln.site.ambient.kelvin())


def wood(kiln: VaultUpdraftKiln) -> gas.Fuel:
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def hearth(kiln: VaultUpdraftKiln) -> Hearth:
    g = VaultUpdraftGeometry.of(kiln)
    c_avg = 0.5 * (g.crown_front + g.crown_back)
    area = 2.0 * (g.width + g.length) * c_avg + 2.0 * g.width * g.length
    open_plan = max(0.10, g.width * g.length - g.shelf_width * g.shelf_depth)
    edge = 2.0 * (g.width + g.length + g.shelf_width + g.shelf_depth)
    return Hearth(
        area, g.chamber_volume, kiln.shell.brick_emissivity.number(), (open_plan, edge, c_avg)
    )


def stoker(kiln: VaultUpdraftKiln) -> Stoked:
    f = kiln.fire
    atm = Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())
    return Stoked(
        regions(kiln),
        hearth(kiln),
        stack(kiln),
        route(kiln),
        wood(kiln),
        atm,
        kiln.site.ambient.kelvin(),
        inside(kiln),
    )


def wood_path(
    kiln: VaultUpdraftKiln, chamber: float, air_ratio: float | None = None
) -> SettledPath:
    g = VaultUpdraftGeometry.of(kiln)
    return stoked.settled_path(stoker(kiln), chamber, air_ratio, volume=g.chamber_volume)


def wood_settled(kiln: VaultUpdraftKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def fire(
    kiln: VaultUpdraftKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float = 96.0,
) -> StokedFiring:
    pace_rate = si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace_rate if paced else None,
        limit_hours=limit_hours,
    )
