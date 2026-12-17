"""Thermal loss, cross-draft slope buoyancy, and stoked wood firing for tube kilns."""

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
from kilndesigner.resolved.tube_kiln import TubeKiln, TubeKilnGeometry
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import draft, gas, ground

SOIL = ground.DRY
PIECES = 4


def regions(kiln: TubeKiln) -> tuple[Region, ...]:
    """Arch vault crown, lower tunnel side walls, front/end brickwork, and sub-floor earth."""
    g = TubeKilnGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    w_mat = library.material(kiln.chamber.material.text())
    fl_mat = library.material(kiln.chamber.floor_material.text())
    fb_mat = library.material(kiln.firebox.material.text())

    w_avg = (g.width_front + g.width_mid + g.width_back) / 3.0
    c_avg = (g.crown_front + g.crown_mid + g.crown_back) / 3.0
    arch_arc = math.pi * math.sqrt(
        0.5 * ((w_avg / 2.0) ** 2 + max(0.2, c_avg - g.wall_height) ** 2)
    )
    vault_area = max(0.4, arch_arc * g.length)
    side_h = max(0.15, g.wall_height + 0.35 * c_avg)
    side_area = 2.0 * g.wall_height * g.length
    end_area = max(0.3, 2.0 * w_avg * c_avg)
    floor_area = max(0.5, w_avg * g.length)
    earth = ground.EarthSurface(SOIL, 12.0 * 3600.0, floor_area)

    regs: list[Region] = [
        Region(
            "tube vault",
            w_mat,
            g.wall,
            lambda x: vault_area + math.pi * x * g.length,
            StillAirSurface("facing_up", w_avg, brick),
        ),
        Region(
            "front and rear walls",
            fb_mat,
            g.wall,
            lambda _x: end_area,
            StillAirSurface("vertical", max(0.5, c_avg), brick),
        ),
        Region(
            "tube floor ground",
            fl_mat,
            g.floor_thickness,
            lambda _x: floor_area,
            earth,
        ),
    ]
    if side_area > 0.35:
        regs.append(
            Region(
                "tunnel side walls",
                w_mat,
                g.wall,
                lambda _x: side_area,
                StillAirSurface("vertical", side_h, brick),
            )
        )
    return tuple(regs)


def steady_loss(kiln: TubeKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: TubeKiln) -> tuple[Charge, ...]:
    """Internal baffle walls & bagwall masonry fired inside the gas stream."""
    g = TubeKilnGeometry.of(kiln)
    charges: list[Charge] = []
    if g.baffle_count > 0:
        b_mat = library.material(
            kiln.baffles.material.text() if kiln.baffles else kiln.chamber.material.text()
        )
        if b_mat.specific_heat is None:
            raise ValueError(f"{b_mat.id} has no sourced specific heat")
        b_dens = si(parse_quantity(b_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
        w_avg = (g.width_front + g.width_back) / 2.0
        c_avg = (g.crown_front + g.crown_back) / 2.0
        solid_area = max(
            0.05,
            0.75 * w_avg * c_avg - g.baffle_flue_count * g.baffle_flue_width * g.baffle_flue_height,
        )
        vol = g.baffle_count * solid_area * g.baffle_thickness
        charges.append(Charge(vol * b_dens, HeatCapacity(*b_mat.specific_heat.to_points())))
    if g.bagwall_height > 0.01 and g.bagwall_thickness > 0.01:
        fb_mat = library.material(kiln.firebox.material.text())
        if fb_mat.specific_heat is None:
            raise ValueError(f"{fb_mat.id} has no sourced specific heat")
        fb_dens = si(parse_quantity(fb_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
        bag_vol = 0.65 * g.width_front * g.bagwall_height * g.bagwall_thickness
        charges.append(Charge(bag_vol * fb_dens, HeatCapacity(*fb_mat.specific_heat.to_points())))
    return tuple(charges)


def stack(kiln: TubeKiln) -> Stack:
    """Effective draft stack combining vertical stack height and climbing slope gain."""
    g = TubeKilnGeometry.of(kiln)
    eff_h = max(g.chimney_height + g.total_slope_rise, g.total_slope_rise + 1.5)
    w_eff = g.chimney_width + g.chimney_width_right if g.chimney_mode == "twin" else g.chimney_width
    return Stack(
        eff_h,
        w_eff,
        g.chimney_depth,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        shared=0.5 * w_eff,
        shared_to=0.5 * g.crown_back,
        pieces=PIECES,
    )


def route(kiln: TubeKiln) -> draft.Path:
    """Gas path from primary firebox air intakes through tube & baffles to stack."""
    g = TubeKilnGeometry.of(kiln)
    ch = stack(kiln)
    a_tot = max(0.06, g.air_area)
    ins = draft.Intakes(
        (a_tot * 0.45, a_tot * 0.45),
        (a_tot * 0.55, a_tot * 0.55),
        "Primary under-grate / ash-pit and over-fire stoke air inlets",
    )
    grate_k = (
        draft.bar_grate(max(0.02, g.grate_pitch - g.grate_bar_width), g.grate_bar_thickness)
        if g.fb_mode == "pit-inside"
        else None
    )
    w_avg = (g.width_front + g.width_mid + g.width_back) / 3.0
    c_avg = (g.crown_front + g.crown_mid + g.crown_back) / 3.0
    n_bays = max(1, g.baffle_count + 1)
    bay_len = g.length / n_bays
    elems: list[draft.Element] = [
        draft.intakes(ins, max(0.12, g.grate_area), grate_k, 1),
        draft.duct(
            "firebox arch", "chamber", g.fb_width, max(0.35, g.crown_front * 0.8), g.fb_length
        ),
    ]
    for bi in range(n_bays):
        elems.append(
            draft.duct(f"tube bay {bi + 1}", "chamber", w_avg * 0.72, c_avg * 0.55, bay_len)
        )
        if g.baffle_count > 0 and bi < g.baffle_count:
            elems.append(
                draft.duct(
                    f"baffle {bi + 1} flues",
                    "chamber",
                    g.baffle_flue_width,
                    g.baffle_flue_height,
                    g.baffle_thickness,
                    g.baffle_flue_count,
                )
            )
    elems.extend(
        [
            draft.entrance("into throat/stack", ch.zones[0], g.exit_area),
            *ch.elements(0.25),
            draft.outlet("stack top", ch.zones[-1], g.exit_area),
        ]
    )
    return draft.Path(tuple(elems), t_room=kiln.site.ambient.kelvin())


def wood(kiln: TubeKiln) -> gas.Fuel:
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def hearth(kiln: TubeKiln) -> Hearth:
    g = TubeKilnGeometry.of(kiln)
    w_avg = (g.width_front + g.width_mid + g.width_back) / 3.0
    c_avg = (g.crown_front + g.crown_mid + g.crown_back) / 3.0
    area = 2.0 * (w_avg + c_avg) * g.length * 0.65
    open_plan = max(0.1, g.grate_area * 0.45)
    edge = 2.0 * (g.fb_width + g.fb_length)
    return Hearth(
        area,
        g.chamber_volume,
        kiln.shell.brick_emissivity.number(),
        (open_plan, edge, max(0.4, c_avg)),
    )


def stoker(kiln: TubeKiln) -> Stoked:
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


def wood_path(kiln: TubeKiln, chamber: float, air_ratio: float | None = None) -> SettledPath:
    g = TubeKilnGeometry.of(kiln)
    return stoked.settled_path(stoker(kiln), chamber, air_ratio, volume=g.chamber_volume)


def wood_settled(kiln: TubeKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def fire(
    kiln: TubeKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float = 96.0,
) -> StokedFiring:
    pace_rate = si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")
    g = TubeKilnGeometry.of(kiln)
    lim = max(limit_hours, 160.0 if g.length > 5.0 else 96.0)
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace_rate if paced else None,
        limit_hours=lim,
    )
