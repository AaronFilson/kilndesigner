"""Thermal loss, natural draft path, and stoked firing model for Kei Fujiwara's Bizen kiln."""

from __future__ import annotations

import math

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.bizen import BizenGeometry, BizenKiln
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.firing import Backing, Charge, Region, SteadyLoss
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


def regions(kiln: BizenKiln) -> tuple[Region, ...]:
    """Shell heat-loss regions: insulated dogi & chambers, doors, himitsu, and earth floors."""
    g = BizenGeometry.of(kiln)
    emiss = kiln.shell.brick_emissivity.number()
    dg_mat = library.material(kiln.dogi.material.text())
    hm_mat = library.material(kiln.himitsu.material.text())
    ch_mat = library.material(kiln.chambers.material.text())
    dr_mat = library.material(kiln.chambers.door_material.text())
    ov_mat = library.material(kiln.overcoat.material.text())
    ov_back = (Backing(ov_mat, g.overcoat),) if g.overcoat > 0.0 else ()

    dg_door_area = 0.25 * math.pi * g.dogi_door_width * g.dogi_door_height
    n_dg = 8
    dy_dg = (g.y_dh0 - g.y_front) / n_dg
    dg_arch_area = 0.0
    for i in range(n_dg):
        ym = g.y_front + (i + 0.5) * dy_dg
        hw_i = g.dogi_half_width(ym)
        h_eff = max(0.3, g.dogi_crown_z(ym) - g.dogi_floor_z(ym))
        dg_arch_area += math.pi * math.hypot(hw_i, h_eff) / math.sqrt(2.0) * dy_dg
    dg_front_area = max(
        0.1,
        0.25 * math.pi * g.dogi_front_width * g.dogi_front_crown - dg_door_area,
    )
    dg_vault_area = max(0.5, dg_arch_area + dg_front_area)
    hm_area = (g.dogi_back_width + 2.0 * g.himitsu_height) * g.himitsu_length
    ch1_door_area = (
        g.ch1_door_width * (g.ch1_door_height - g.ch1_door_width / 2)
        + 0.5 * math.pi * (g.ch1_door_width / 2) ** 2
    )
    kedo_door_area = (
        g.kedo_door_width * (g.kedo_door_height - g.kedo_door_width / 2)
        + 0.5 * math.pi * (g.kedo_door_width / 2) ** 2
    )
    ch1_side = max(
        0.2, 2.0 * (g.ch1_length * g.ch1_springing + g.ch1_arch.segment_area) - ch1_door_area
    )
    ch1_arch = (
        math.pi
        * math.hypot(g.ch1_length / 2, g.ch1_crown - g.ch1_springing)
        / math.sqrt(2.0)
        * g.ch1_width
    )
    kedo_side = max(
        0.2, 2.0 * (g.kedo_length * g.kedo_springing + g.kedo_arch.segment_area) - kedo_door_area
    )
    kedo_arch = (
        math.pi
        * math.hypot(g.kedo_length / 2, g.kedo_crown - g.kedo_springing)
        / math.sqrt(2.0)
        * g.kedo_width
    )
    door_area = dg_door_area + ch1_door_area + kedo_door_area
    floor_area = (
        0.5 * (g.dogi_front_width + g.dogi_back_width) * (g.y_dh0 - g.y_front)
        + g.ch1_width * g.ch1_length
        + g.kedo_width * g.kedo_length
    )
    age = si(kiln.overcoat.ground_hours.quantity("[time]"), "s")
    earth = ground.EarthSurface(SOIL, age, floor_area)

    return (
        Region(
            "dogi arch & front",
            dg_mat,
            g.arch_thickness,
            lambda x: dg_vault_area * (1.0 + 0.1 * x / max(g.arch_thickness, 1e-3)),
            StillAirSurface("facing_up", g.dogi_back_width * 0.45, emiss),
            behind=ov_back,
        ),
        Region(
            "himitsu roof & sides",
            hm_mat,
            g.himitsu_roof,
            lambda x: hm_area,
            StillAirSurface("facing_up", g.himitsu_length, emiss),
            behind=ov_back,
        ),
        Region(
            "chamber vaults & walls",
            ch_mat,
            g.arch_thickness,
            lambda x: ch1_side + ch1_arch + kedo_side + kedo_arch,
            StillAirSurface("facing_up", (g.ch1_width + g.kedo_width) * 0.25, emiss),
            behind=ov_back,
        ),
        Region(
            "closed doors",
            dr_mat,
            g.door_brick,
            lambda x: door_area,
            StillAirSurface("vertical", g.ch1_door_height, emiss),
        ),
        Region(
            "chamber floors",
            ch_mat,
            g.floor_thickness,
            lambda x: floor_area,
            earth,
        ),
    )


def steady_loss(kiln: BizenKiln, chamber: float) -> SteadyLoss:
    """Steady conduction + convection + radiation heat loss at rated temperature."""
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def _charge(material_id: str, volume: float) -> Charge:
    mat = library.material(material_id)
    heat = mat.specific_heat
    if heat is None:
        raise ValueError(f"{mat.id} has no sourced specific heat")
    rho = si(parse_quantity(mat.density, "[mass] / [length] ** 3"), "kg/m**3")
    return Charge(volume * rho, HeatCapacity(*heat.to_points()))


def inside(kiln: BizenKiln) -> tuple[Charge, ...]:
    """Internal pier cross-walls heated on both faces inside the gas stream."""
    g = BizenGeometry.of(kiln)
    p_vol = (
        g.dogi_back_width * g.wall_in * g.himitsu_height
        + g.dogi_back_width * g.wall_out * g.himitsu_height
        + g.ch1_width * g.wall_between * g.ch1_springing
        + g.kedo_width * g.wall_exit * g.kedo_springing
    )
    return (_charge(kiln.chambers.material.text(), p_vol),)


def wood(kiln: BizenKiln) -> gas.Fuel:
    """Wood fuel defined by dry net heating value and wet-basis moisture."""
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def stack(kiln: BizenKiln) -> Stack:
    """Hydraulic & thermal equivalent chimney over the 25 ft round masonry bore."""
    g = BizenGeometry.of(kiln)
    height = max(0.5, g.chimney_top_z - g.kedo_floor)
    eq_side = g.bore_diameter * math.sqrt(math.pi) / 2.0
    return Stack(
        height,
        eq_side,
        eq_side,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.brick_emissivity.number(),
        pieces=PIECES,
    )


def hearth(kiln: BizenKiln) -> Hearth:
    """Interior radiant/convective gas-contact area & volume across the kiln."""
    g = BizenGeometry.of(kiln)
    area = (
        g.ch1_width * g.ch1_length
        + 2.0 * g.ch1_length * g.ch1_springing
        + g.ch1_width * (g.ch1_crown - g.ch1_springing) * 2.1
        + g.kedo_width * g.kedo_length
        + 2.0 * g.kedo_length * g.kedo_springing
        + g.kedo_width * (g.kedo_crown - g.kedo_springing) * 2.1
        + 0.5 * (g.dogi_front_width + g.dogi_back_width) * (g.y_dh0 - g.y_front) * 1.8
    )
    total_len = (g.y_dh0 - g.y_front) + g.ch1_length + g.kedo_length
    mean_w = (g.dogi_back_width + g.ch1_width + g.kedo_width) / 3.0
    mean_h = (g.dogi_crown + g.ch1_crown + g.kedo_crown) / 3.0
    open_plan = max(0.5, mean_w * total_len * 0.45)
    edge = 2.0 * (mean_w + total_len) + 4.0 * (g.shelf_length + g.shelf_width)
    return Hearth(
        area,
        g.total_volume,
        kiln.shell.brick_emissivity.number(),
        (open_plan, edge, mean_h),
    )


def atmosphere(kiln: BizenKiln) -> Atmosphere:
    """Clear early fire then reduction ratio from target temperature."""
    f = kiln.fire
    return Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())


def pace(kiln: BizenKiln) -> float:
    """Rate of temperature climb (K/s)."""
    return si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")


def route(kiln: BizenKiln) -> draft.Path:
    """Gas flow path from dogi front air/fire intakes through himitsu, ch1, kedo & 25 ft chimney."""
    g = BizenGeometry.of(kiln)
    up = stack(kiln)
    intake_a = g.air_width * g.air_height + g.fire_width * g.fire_height
    inlet_flue = g.in_flue_width * g.in_flue_height
    exit_hm_flue = g.out_flue_width * g.out_flue_height
    mid_flue = g.mid_flue_width * g.mid_flue_height
    exit_flue = g.exit_flue_width * g.exit_flue_height

    elements: list[draft.Element] = [
        draft.inlet("into dogi air & fire holes", intake_a, 1),
        draft.duct(
            "dogi front door bricking",
            "room",
            g.air_width,
            g.air_height + g.fire_height,
            g.dogi_door_brick,
        ),
        draft.duct(
            "dogi fire mouth",
            "chamber",
            0.5 * (g.dogi_front_width + g.dogi_back_width),
            0.65 * g.dogi_crown,
            g.y_dh0 - g.y_front,
        ),
        draft.column("dogi incline climb", "chamber", max(0.05, g.ch1_floor)),
        draft.entrance("himitsu entrance flues", "chamber", inlet_flue, branches=g.in_flue_count),
        draft.duct(
            "wall-d-h flues",
            "chamber",
            g.in_flue_width,
            g.in_flue_height,
            g.wall_in,
            branches=g.in_flue_count,
        ),
        draft.duct("himitsu", "chamber", g.dogi_back_width, g.himitsu_height, g.himitsu_length),
        draft.entrance("himitsu exit flues", "chamber", exit_hm_flue, branches=g.out_flue_count),
        draft.duct(
            "wall-h-1 flues",
            "chamber",
            g.out_flue_width,
            g.out_flue_height,
            g.wall_out,
            branches=g.out_flue_count,
        ),
        draft.duct("1st chamber", "chamber", g.ch1_width, 0.7 * g.ch1_crown, g.ch1_length),
        draft.column("step up to kedo", "chamber", max(0.05, g.kedo_step)),
        draft.entrance("wall-1-kedo flues", "chamber", mid_flue, branches=g.mid_flue_count),
        draft.duct(
            "wall-1-kedo flues",
            "chamber",
            g.mid_flue_width,
            g.mid_flue_height,
            g.wall_between,
            branches=g.mid_flue_count,
        ),
        draft.duct("kedo", "chamber", g.kedo_width, 0.7 * g.kedo_crown, g.kedo_length),
        draft.entrance("kedo exit flues", "chamber", exit_flue, branches=g.exit_flue_count),
        draft.duct(
            "wall-k-stack flues",
            "chamber",
            g.exit_flue_width,
            g.exit_flue_height,
            g.wall_exit,
            branches=g.exit_flue_count,
        ),
        draft.duct(
            "converging flue stack",
            "chamber",
            0.5 * (g.kedo_width + g.bore_diameter),
            g.throat_height,
            g.stack_length,
        ),
        draft.turn_up(
            "turn into 25 ft round chimney",
            up.zones[0],
            g.bore_diameter,
            g.throat_height,
            g.bore_diameter,
            g.bore_diameter * g.throat_height,
            up.area,
        ),
        *up.elements(g.throat_height / 2),
        draft.outlet("round chimney top", up.zones[-1], g.chimney_bore_area),
    ]
    return draft.Path(tuple(elements), t_room=kiln.site.ambient.kelvin())


def stoker(kiln: BizenKiln) -> Stoked:
    """Thermal + hydraulic model of the Bizen kiln."""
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


def settled(kiln: BizenKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    """Steady chimney draft settled at ``chamber`` temperature (K)."""
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def gas_path(kiln: BizenKiln, chamber: float, air_ratio: float | None = None) -> SettledPath:
    """Detailed leg-by-leg draft, heat transfer, and velocity path."""
    return stoked.settled_path(
        stoker(kiln), chamber, air_ratio, volume=BizenGeometry.of(kiln).total_volume
    )


def fire(
    kiln: BizenKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float = 16.0,
) -> StokedFiring:
    """Transient multi-day Bizen firing simulation from ambient to rated temperature."""
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace(kiln) if paced else None,
        limit_hours=limit_hours,
    )
