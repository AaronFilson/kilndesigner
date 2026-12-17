"""Thermal loss, natural draft path, and stoked firing model for multi-chamber climbing kilns."""

from __future__ import annotations

import math

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.chimney import Stack
from kilndesigner.resolved.climbing import ClimbingGeometry, ClimbingKiln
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


def regions(kiln: ClimbingKiln) -> tuple[Region, ...]:
    """Multi-layer shell regions: brick + overcoat, bare doors, and earth floors."""
    g = ClimbingGeometry.of(kiln)
    brick_emiss = kiln.shell.brick_emissivity.number()
    ch_mat = library.material(kiln.chambers.material.text())
    arch_mat = library.material((kiln.chambers.arch_material or kiln.chambers.material).text())
    fb_mat = library.material(kiln.firebox.material.text())
    fb_dome_mat = library.material((kiln.firebox.dome_material or kiln.firebox.material).text())
    door_mat = library.material(kiln.doors.material.text())
    ov_mat = library.material(kiln.overcoat.material.text())

    ov_backing = (Backing(ov_mat, g.overcoat),)
    one_door = (
        g.door_width * g.door_height
        if g.door_head == "lintel"
        else g.door_width * (g.door_height - g.door_width / 2)
        + math.pi * (g.door_width / 2) ** 2 / 2
    )
    door_area = g.door_count * one_door
    side_area = max(
        0.05,
        sum(
            2.0 * (g.lengths[i] * g.springings[i] + g.chamber_arch_at(i, g.width / 2).segment_area)
            for i in range(g.n_chambers)
        )
        - door_area,
    )
    arch_area = sum(
        g.width
        * math.pi
        * math.hypot(g.lengths[i] / 2, (g.crowns[i] - g.springings[i]) - g.side_drops[i] / 3.0)
        / math.sqrt(2)
        for i in range(g.n_chambers)
    )
    r_fb = g.width / 2
    l_cyl = max(0.0, g.fb_inside_length - r_fb)
    h_dome = g.fb_crown - g.fb_springing
    dome_area = math.pi * r_fb * h_dome + math.pi * (r_fb + h_dome) / 2 * l_cyl
    fb_wall_area = (2.0 * l_cyl + math.pi * r_fb) * g.fb_springing
    floor_area = g.width * sum(g.lengths)
    mean_h = sum(g.crowns) / g.n_chambers
    age = si(kiln.overcoat.ground_hours.quantity("[time]"), "s")
    earth = ground.EarthSurface(SOIL, age, floor_area)

    return (
        Region(
            "chamber vaults",
            arch_mat,
            g.arch_thickness,
            lambda x: arch_area * (1.0 + 0.12 * x / max(g.arch_thickness + g.overcoat, 1e-3)),
            StillAirSurface(
                "facing_up",
                sum(g.lengths) * g.outer_width / (2 * (sum(g.lengths) + g.outer_width)),
                brick_emiss,
            ),
            behind=ov_backing,
        ),
        Region(
            "chamber side walls",
            ch_mat,
            g.wall_side,
            lambda x: side_area,
            StillAirSurface("vertical", mean_h, brick_emiss),
            behind=ov_backing,
        ),
        Region(
            "closed doors",
            door_mat,
            g.door_brick,
            lambda x: door_area,
            StillAirSurface("vertical", g.door_height, brick_emiss),
        ),
        Region(
            "firebox walls",
            fb_mat,
            g.fb_front_wall,
            lambda x: fb_wall_area,
            StillAirSurface("vertical", g.fb_springing, brick_emiss),
            behind=ov_backing,
        ),
        Region(
            "firebox dome",
            fb_dome_mat,
            g.fb_arch,
            lambda x: dome_area,
            StillAirSurface(
                "facing_up",
                g.width * g.fb_length / (2.0 * (g.width + g.fb_length)),
                brick_emiss,
            ),
            behind=ov_backing,
        ),
        Region(
            "chamber floors",
            ch_mat,
            g.floor_thickness,
            lambda x: floor_area,
            earth,
        ),
    )


def steady_loss(kiln: ClimbingKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def _charge(material_id: str, volume: float) -> Charge:
    material = library.material(material_id)
    heat = material.specific_heat
    if heat is None:
        raise ValueError(f"{material.id} has no sourced specific heat")
    density = si(parse_quantity(material.density, "[mass] / [length] ** 3"), "kg/m**3")
    return Charge(volume * density, HeatCapacity(*heat.to_points()))


def inside(kiln: ClimbingKiln) -> tuple[Charge, ...]:
    """Interior partition walls and grate/back-block heated on both faces inside the gas stream."""
    g = ClimbingGeometry.of(kiln)
    p_vol = g.width * (
        g.front_partition * g.springings[0]
        + sum(g.partition_thicknesses[i] * g.springings[i] for i in range(g.n_chambers - 1))
        + g.wall_between * g.back_block
    )
    return (_charge(kiln.partitions.material.text(), p_vol),)


def wood(kiln: ClimbingKiln) -> gas.Fuel:
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def stack(kiln: ClimbingKiln) -> Stack:
    """Equivalent thermal & hydraulic stack representing all rear vertical chimney channels."""
    g = ClimbingGeometry.of(kiln)
    height = g.chimney_back_height + g.chimney_outlet
    eq_depth = g.chimney_flue_area / g.width
    shared_to = min(height, max(0.0, g.floors[-1] + g.springings[-1] - g.chimney_base_z))
    return Stack(
        height,
        g.width,
        eq_depth,
        library.material(kiln.chimney.material.text()),
        g.chimney_back_wall + g.overcoat,
        kiln.shell.brick_emissivity.number(),
        shared=g.width,
        shared_to=shared_to,
        pieces=PIECES,
    )


def hearth(kiln: ClimbingKiln) -> Hearth:
    """Gas-contact area & volume across the climbing kiln's firebox and N chambers."""
    g = ClimbingGeometry.of(kiln)
    area = 0.0
    for i in range(g.n_chambers):
        area += g.width * g.lengths[i]  # floor
        area += 2.0 * g.lengths[i] * g.springings[i]  # sides
        area += g.width * (g.crowns[i] - g.springings[i]) * 2.1  # arch underside approx
        area += g.width * g.springings[i] * 1.5  # end faces
    total_len = sum(g.lengths)
    mean_h = sum(g.crowns) / g.n_chambers
    open_plan = max(0.25, g.width * total_len * 0.45)
    edge = 2.0 * (g.width + total_len) + 2.0 * g.n_chambers * (g.shelf_length + g.shelf_width)
    return Hearth(
        area,
        g.total_chamber_volume,
        kiln.shell.brick_emissivity.number(),
        (open_plan, edge, mean_h),
    )


def atmosphere(kiln: ClimbingKiln) -> Atmosphere:
    f = kiln.fire
    return Atmosphere(f.air_ratio.number(), f.reducing_ratio.number(), f.reduce_from.kelvin())


def pace(kiln: ClimbingKiln) -> float:
    return si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")


def route(kiln: ClimbingKiln) -> draft.Path:
    """Air & flue-gas path from firebox intakes & grate up through all partitions to rear slot."""
    g = ClimbingGeometry.of(kiln)
    up = stack(kiln)
    below_grate = g.air_width * g.air_height
    above_grate = g.stoke_width * g.stoke_height
    grate_plan = (2 * g.grate_bars_each_side * g.grate_width + g.grate_strip) * g.pit_length
    pitch = max(g.grate_width + 0.03, (g.width * 0.6) / (2 * g.grate_bars_each_side))
    bars = draft.bar_grate(pitch - g.grate_width, g.grate_width)
    ins = draft.Intakes(
        (below_grate, below_grate),
        (above_grate, above_grate),
        "Olsen Fig. 8-7 & Fig. 4-36: AIR below lintel and STOKING above over fanned fireclay grate",
    )

    elements: list[draft.Element] = [
        draft.intakes(ins, grate_plan, bars, 1),
        draft.duct("firebox", "chamber", g.width * 0.75, g.fb_crown * 0.7, g.fb_inside_length),
        draft.column(
            "firebox climb to inlet flues", "chamber", max(0.05, g.floors[0] - g.pit_depth)
        ),
    ]
    part_lengths = (g.front_partition, *g.partition_thicknesses, g.wall_between)
    for idx in range(g.n_chambers + 1):
        cnt = g.flue_counts[idx]
        fw = g.flue_widths[idx]
        elements.append(
            draft.entrance(
                f"partition {idx + 1} flue inlets", "chamber", fw * g.flue_height, branches=cnt
            )
        )
        elements.append(
            draft.duct(
                f"partition {idx + 1} flues",
                "chamber",
                fw,
                g.flue_height,
                part_lengths[idx],
                branches=cnt,
            )
        )
        if idx < g.n_chambers:
            ch_h = g.crowns[idx] * 0.65
            elements.append(
                draft.duct(f"chamber {idx + 1} gas sweep", "chamber", g.width, ch_h, g.lengths[idx])
            )
            if idx + 1 < g.n_chambers:
                step_up = max(0.02, g.floors[idx + 1] - g.floors[idx])
                elements.append(
                    draft.column(f"slope step {idx + 1} to {idx + 2}", "chamber", step_up)
                )

    exit_area = g.flue_counts[-1] * g.flue_widths[-1] * g.flue_height
    elements.append(
        draft.column(
            "chamber 3 exit step to chimney base",
            "chamber",
            max(0.05, g.chimney_base_z - g.floors[-1]),
        )
    )
    elements.append(
        draft.turn_up(
            "turn into 6-flue channel chimney",
            up.zones[0],
            g.chimney_flue_width,
            g.chimney_flue_depth,
            g.width,
            exit_area,
            up.area,
        )
    )
    elements.extend(up.elements(g.flue_height / 2))
    elements.append(draft.outlet("rear chimney slot", up.zones[-1], g.width * g.chimney_outlet))
    return draft.Path(tuple(elements), t_room=kiln.site.ambient.kelvin())


def stoker(kiln: ClimbingKiln) -> Stoked:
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


def settled(kiln: ClimbingKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


def gas_path(kiln: ClimbingKiln, chamber: float, air_ratio: float | None = None) -> SettledPath:
    volume = ClimbingGeometry.of(kiln).total_chamber_volume
    return stoked.settled_path(stoker(kiln), chamber, air_ratio, volume=volume)


def fire(
    kiln: ClimbingKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float = 48.0,
) -> StokedFiring:
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace(kiln) if paced else None,
        limit_hours=limit_hours,
    )
