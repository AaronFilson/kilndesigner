"""Thermal loss, natural updraft buoyancy, and stoked wood firing for circular open kilns."""

from __future__ import annotations

import math

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.firing import Charge, Region, SteadyLoss
from kilndesigner.resolved.round_open import RoundOpenGeometry, RoundOpenKiln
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


def regions(kiln: RoundOpenKiln) -> tuple[Region, ...]:
    """Chamber wall, firebox shell, bottom ground, and porous shard cap or muffle roof."""
    g = RoundOpenGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    w_mat = library.material(kiln.chamber.material.text())
    fb_mat = library.material(kiln.firebox.material.text())
    fl_mat = library.material(kiln.floor.material.text())
    c_mat = library.material(kiln.cap.cover_material.text())

    wall_in_area = math.pi * g.diameter * g.height
    wall_grow = 2.0 * math.pi * (g.diameter / 2 + g.wall) * g.height - wall_in_area
    tall = StillAirSurface("vertical", g.height, brick)

    cap_area = max(0.08, math.pi * (g.r_in**2 - (g.exhaust_diameter / 2) ** 2))
    fb_in_area = max(
        0.1,
        math.pi * g.fb_diameter * g.fb_height - g.mouth_width * g.mouth_height * 0.5,
    )
    pit_area = math.pi * g.fb_r_in**2
    earth = ground.EarthSurface(SOIL, 8.0 * 3600.0, pit_area)

    return (
        Region(
            "chamber wall",
            w_mat,
            g.wall,
            lambda x: wall_in_area + wall_grow * (x / g.wall),
            tall,
        ),
        Region(
            "firebox wall",
            fb_mat,
            g.fb_wall,
            lambda x: fb_in_area + 2.0 * math.pi * x * g.fb_height,
            StillAirSurface("vertical", g.fb_height, brick),
        ),
        Region(
            "top cover cap",
            c_mat,
            g.cover_thickness,
            lambda _x: cap_area,
            StillAirSurface("facing_up", g.r_out / 2.0, brick),
        ),
        Region(
            "firebox bottom ground",
            fl_mat,
            g.floor_thickness,
            lambda _x: pit_area,
            earth,
        ),
    )


def steady_loss(kiln: RoundOpenKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: RoundOpenKiln) -> tuple[Charge, ...]:
    """Perforated floor dome / spokes, central trunk, and inner muffle fired inside gas stream."""
    g = RoundOpenGeometry.of(kiln)
    fl_mat = library.material(kiln.floor.material.text())
    if fl_mat.specific_heat is None:
        raise ValueError(f"{fl_mat.id} has no sourced specific heat")
    fl_dens = si(parse_quantity(fl_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
    if g.floor_mode == "umbrella":
        fl_vol = math.pi * (g.trunk_diameter / 2) ** 2 * g.fb_height + max(
            0.02, 0.55 * math.pi * g.r_in**2 * g.floor_thickness
        )
        return (Charge(fl_vol * fl_dens, HeatCapacity(*fl_mat.specific_heat.to_points())),)
    if g.floor_mode == "muffle":
        m_mat = library.material(
            kiln.cap.muffle_material.text()
            if kiln.cap.muffle_material is not None
            else kiln.chamber.material.text()
        )
        if m_mat.specific_heat is None:
            raise ValueError(f"{m_mat.id} has no sourced specific heat")
        m_dens = si(parse_quantity(m_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
        r_mi = g.muffle_diameter / 2
        r_mo = r_mi + g.muffle_wall
        m_vol = math.pi * (r_mo**2 - r_mi**2) * g.muffle_height + math.pi * r_mo**2 * 0.03
        return (Charge(m_vol * m_dens, HeatCapacity(*m_mat.specific_heat.to_points())),)
    fl_vol = max(0.02, (math.pi * g.r_in**2 - g.inlet_area) * g.floor_thickness)
    return (Charge(fl_vol * fl_dens, HeatCapacity(*fl_mat.specific_heat.to_points())),)


def stack(kiln: RoundOpenKiln) -> Stack:
    """Equivalent vertical hot buoyancy column from firebox to top shard/muffle exhaust."""
    g = RoundOpenGeometry.of(kiln)
    col_h = max(0.8, g.top_z - g.pit_floor_z)
    eq_side = max(0.15, math.sqrt(g.exhaust_area))
    return Stack(
        col_h,
        eq_side,
        eq_side,
        library.material(kiln.chamber.material.text()),
        g.wall,
        kiln.shell.brick_emissivity.number(),
        shared=0.5 * eq_side,
        shared_to=0.5 * col_h,
        pieces=PIECES,
    )


def route(kiln: RoundOpenKiln) -> draft.Path:
    """Updraft buoyant path from firebox mouth through floor inlets / muffle annulus to top."""
    g = RoundOpenGeometry.of(kiln)
    up = stack(kiln)
    mouth_a = max(0.04, 0.7 * g.mouth_width * g.mouth_height)
    ins = draft.Intakes(
        (mouth_a * 0.45, mouth_a * 0.45),
        (mouth_a * 0.55, mouth_a * 0.55),
        "Open-firebox front mouth supplying primary & over-fire draft air",
    )
    grate_k = (
        draft.bar_grate(max(0.02, g.mouth_width / max(1, 2 * g.bar_count + 1)), g.bar_thickness)
        if g.floor_mode == "muffle"
        else None
    )
    elems: list[draft.Element] = [
        draft.intakes(ins, max(0.08, math.pi * g.fb_r_in**2 * 0.45), grate_k, 1),
    ]
    if g.floor_mode == "trench-pit":
        elems.append(
            draft.duct(
                "sloping trench mouth",
                "chamber",
                g.trench_width,
                g.mouth_height,
                g.trench_length * 0.5,
            )
        )
    if g.floor_mode == "muffle":
        ann_a = math.pi * (g.r_in**2 - (g.muffle_diameter / 2 + g.muffle_wall) ** 2)
        eq_ann = math.sqrt(max(0.02, ann_a))
        elems.extend(
            [
                draft.duct("firebox throat", "chamber", g.mouth_width, g.mouth_height, g.fb_wall),
                draft.duct("chamber annulus", "chamber", eq_ann, eq_ann, g.height),
            ]
        )
    else:
        elems.extend(
            [
                draft.duct(
                    "under-floor firebox",
                    "chamber",
                    max(0.25, 0.7 * g.fb_diameter),
                    g.fb_height * 0.65,
                    0.5 * g.fb_diameter,
                ),
                draft.entrance("into floor inlets", "chamber", g.inlet_area),
                draft.duct(
                    "floor inlets",
                    "chamber",
                    g.inlet_width,
                    g.inlet_length,
                    g.floor_thickness,
                    g.inlet_count,
                ),
                draft.duct("ware chamber", "chamber", g.diameter, g.diameter * 0.75, g.height),
            ]
        )
    elems.extend(
        [
            draft.entrance("into top exhaust", up.zones[0], g.exhaust_area),
            *up.elements(0.15),
            draft.outlet("top shard exhaust", up.zones[-1], g.exhaust_area),
        ]
    )
    return draft.Path(tuple(elems), t_room=kiln.site.ambient.kelvin())


def wood(kiln: RoundOpenKiln) -> gas.Fuel:
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def hearth(kiln: RoundOpenKiln) -> Hearth:
    g = RoundOpenGeometry.of(kiln)
    area = math.pi * g.diameter * g.height + 2.0 * math.pi * g.r_in**2
    sr = g.shelf_diameter / 2
    open_plan = max(0.05, math.pi * (g.r_in**2 - sr**2))
    edge = 2.0 * math.pi * (g.r_in + sr)
    return Hearth(
        area,
        g.chamber_volume,
        kiln.shell.brick_emissivity.number(),
        (open_plan, edge, g.height),
    )


def stoker(kiln: RoundOpenKiln) -> Stoked:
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


def wood_path(kiln: RoundOpenKiln, chamber: float, air_ratio: float | None = None) -> SettledPath:
    g = RoundOpenGeometry.of(kiln)
    return stoked.settled_path(stoker(kiln), chamber, air_ratio, volume=g.chamber_volume)


def wood_settled(kiln: RoundOpenKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def fire(
    kiln: RoundOpenKiln,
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
