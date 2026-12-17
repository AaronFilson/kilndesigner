"""Thermal loss, natural draft, wood stoking, and gas firing for multi-chamber kilns."""

from __future__ import annotations

import math
from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.box_gas_heat import BTU_HR, FUELS, Flame
from kilndesigner.resolved.chamber_kiln import ChamberKiln, ChamberKilnGeometry
from kilndesigner.resolved.chimney import Settled, Stack
from kilndesigner.resolved.firing import Backing, Charge, Firing, Region, SteadyLoss
from kilndesigner.resolved.gas_path import Leg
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


def regions(kiln: ChamberKiln) -> tuple[Region, ...]:
    """Exterior walls, stepped vaults, front/back walls, optional wood firebox, and floor ground."""
    g = ChamberKilnGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    w_mat = library.material(kiln.chambers.material.text())
    a_mat = library.material(kiln.arch.material.text())
    d_mat = library.material(kiln.door.material.text())
    fl_mat = library.material(kiln.chambers.floor_material.text())
    fb_mat = library.material(kiln.firebox.material.text())

    door_count = g.count * (2 if g.door_side == "both" else 1)
    door_area = door_count * g.door_width * g.door_height
    seg = g.vault_curve(0).segment_area
    gables_total = g.count * 2.0 * (g.depth * g.height + seg) - door_area
    front_area = max(0.05, g.width * g.height - g.inlet_area)
    back_area = max(0.05, g.width * g.height - g.exit_area)
    step_riser_area = max(0, g.count - 1) * g.width * g.step_rise
    tall = StillAirSurface("vertical", g.height + g.arch_rise, brick)

    plan = g.outside_width * (g.count * g.depth + max(0, g.count - 1) * g.wall)
    arc_len = sum(
        math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        for p0, p1 in zip(
            g.vault_curve(0).intrados_points(0.0, steps=20)[:-1],
            g.vault_curve(0).intrados_points(0.0, steps=20)[1:],
            strict=True,
        )
    )
    arch_area = g.count * g.width * arc_len
    earth = ground.EarthSurface(SOIL, 10.0 * 3600.0, g.width * g.depth * g.count)

    ov_backing: tuple[Backing, ...] = (
        (Backing(library.material(kiln.arch.overcoat_material.text()), g.arch_overcoat_thickness),)
        if g.arch_overcoat_thickness > 0.0 and kiln.arch.overcoat_material is not None
        else ()
    )
    regs: list[Region] = [
        Region(
            "chamber walls",
            w_mat,
            g.wall,
            lambda x: (
                max(0.05, gables_total + front_area + back_area + step_riser_area)
                + 4.0 * x * (g.height + g.arch_rise / 2)
            ),
            tall,
        ),
        Region("doors", d_mat, g.wall, lambda _x: door_area, tall),
        Region(
            "vaults",
            a_mat,
            g.arch_thickness,
            lambda x: arch_area + 2.0 * g.count * x * g.width,
            StillAirSurface(
                "facing_up", plan / (2.0 * (g.outside_width + g.count * g.depth)), brick
            ),
            behind=ov_backing,
        ),
        Region(
            "floors ground",
            fl_mat,
            g.floor_thickness,
            lambda _x: g.count * g.width * g.depth,
            earth,
        ),
    ]
    if g.fb_mode == "transverse-sloped":
        fb_h = g.below_grate + g.roof_back_height
        fb_area = g.width * g.fb_depth + 2.0 * g.fb_depth * fb_h + g.width * g.roof_back_height
        regs.append(
            Region(
                "firebox housing",
                fb_mat,
                g.fb_wall,
                lambda _x: fb_area,
                StillAirSurface("vertical", fb_h, brick),
            )
        )
    elif g.fb_mode == "dogi-dome":
        if kiln.firebox.dome_material is not None:
            fb_dome_mat = library.material(kiln.firebox.dome_material.text())
            fb_wall_h = g.below_grate + g.above_grate
            fb_wall_area = (g.fb_width + 2.0 * g.fb_depth) * fb_wall_h
            fb_dome_area = (
                g.fb_depth * math.pi * math.hypot(g.fb_width / 2.0, g.fb_dome_rise) / math.sqrt(2.0)
            )
            regs.append(
                Region(
                    "firebox walls",
                    fb_mat,
                    g.fb_wall,
                    lambda _x: fb_wall_area,
                    StillAirSurface("vertical", fb_wall_h, brick),
                )
            )
            regs.append(
                Region(
                    "firebox dome",
                    fb_dome_mat,
                    g.fb_wall,
                    lambda _x: fb_dome_area,
                    StillAirSurface(
                        "facing_up",
                        g.fb_width * g.fb_depth / (2.0 * (g.fb_width + g.fb_depth)),
                        brick,
                    ),
                )
            )
        else:
            fb_h = g.below_grate + g.above_grate + g.fb_dome_rise
            fb_area = g.fb_width * g.fb_depth + 2.0 * g.fb_depth * fb_h + g.fb_width * fb_h
            regs.append(
                Region(
                    "firebox housing",
                    fb_mat,
                    g.fb_wall,
                    lambda _x: fb_area,
                    StillAirSurface("vertical", fb_h, brick),
                )
            )
    return tuple(regs)


def steady_loss(kiln: ChamberKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: ChamberKiln) -> tuple[Charge, ...]:
    """Interior inter-chamber partition masonry and optional bagwall/riser mass."""
    g = ChamberKilnGeometry.of(kiln)
    charges: list[Charge] = []
    if g.count > 1:
        w_mat = library.material(kiln.chambers.material.text())
        if w_mat.specific_heat is None:
            raise ValueError(f"{w_mat.id} has no sourced specific heat")
        dens = si(parse_quantity(w_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
        p_vol = (
            (g.count - 1)
            * max(
                0.02,
                g.width * g.height - g.part_flue_count * g.part_flue_width * g.part_flue_height,
            )
            * g.wall
        )
        charges.append(Charge(p_vol * dens, HeatCapacity(*w_mat.specific_heat.to_points())))
    if g.fb_mode == "gas-burners":
        fb_mat = library.material(kiln.firebox.material.text())
        if fb_mat.specific_heat is None:
            raise ValueError(f"{fb_mat.id} has no sourced specific heat")
        fb_dens = si(parse_quantity(fb_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
        bag_vol = 2.0 * g.count * (0.22 * g.width) * g.bagwall_thickness * g.bagwall_height
        charges.append(Charge(bag_vol * fb_dens, HeatCapacity(*fb_mat.specific_heat.to_points())))
    return tuple(charges)


def stack(kiln: ChamberKiln) -> Stack:
    g = ChamberKilnGeometry.of(kiln)
    if g.chimney_shape == "round":
        eq = g.chimney_width * math.sqrt(math.pi) / 2.0
        w, d, wall = eq, eq, g.chimney_wall
    elif g.chimney_shape == "pipe-on-stack":
        eq = g.chimney_pipe_diameter * math.sqrt(math.pi) / 2.0
        w, d, wall = eq, eq, g.chimney_wall
    else:
        w, d, wall = g.chimney_width, g.chimney_depth, g.chimney_wall
    return Stack(
        g.chimney_height,
        w,
        d,
        library.material(kiln.chimney.material.text()),
        wall,
        kiln.shell.brick_emissivity.number(),
        shared=min(g.width, w),
        shared_to=min(g.chimney_height, g.height),
        pieces=PIECES,
    )


def route(kiln: ChamberKiln) -> draft.Path:
    """Draft path from intakes/burners through chamber 1..N + partition flues to chimney top."""
    g = ChamberKilnGeometry.of(kiln)
    up = stack(kiln)
    elems: list[draft.Element] = []

    if g.fb_mode == "transverse-sloped":
        ash_area = g.air_count * g.air_width * g.air_height
        over_area = max(0.02, g.air_count * g.air_width * g.air_height * 0.5)
        grate_area = g.width * g.fb_depth
        bars = draft.bar_grate(g.grate_pitch - g.grate_bar_width, g.grate_bar_width)
        ins = draft.Intakes(
            (ash_area, ash_area),
            (over_area, over_area),
            "Kitade Fig. 8-11: two air/ash draft holes across firebox front over bar grate",
        )
        elems.extend(
            [
                draft.intakes(ins, grate_area, bars, 1),
                draft.duct("firebox", "chamber", g.width, g.roof_back_height, g.fb_depth),
                draft.duct(
                    "front flue inlets",
                    "chamber",
                    g.inlet_width,
                    g.inlet_height,
                    g.wall,
                    g.inlet_count,
                ),
                draft.column("riser to chamber 1 floor", "chamber", g.riser_height),
            ]
        )
    elif g.fb_mode == "dogi-dome":
        ash_area = max(
            0.03,
            g.air_count * g.air_width * g.air_height
            if g.air_count > 0
            else g.fb_stoke_count * g.stoke_width * g.stoke_height,
        )
        over_area = max(0.02, g.fb_stoke_count * g.stoke_width * g.stoke_height)
        grate_area = g.fb_width * g.fb_depth
        bars = draft.bar_grate(g.grate_pitch - g.grate_bar_width, g.grate_bar_width)
        ins = draft.Intakes(
            (ash_area, ash_area),
            (over_area, over_area),
            "Domed front dogi main firebox with grate over ash pit feeding chamber 1 inlets",
        )
        elems.extend(
            [
                draft.intakes(ins, grate_area, bars, 1),
                draft.duct("firebox", "chamber", g.fb_width, g.above_grate, g.fb_depth),
                draft.duct(
                    "front flue inlets",
                    "chamber",
                    g.inlet_width,
                    g.inlet_height,
                    g.wall,
                    g.inlet_count,
                ),
            ]
        )
    elif g.fb_mode == "sunken-channel":
        inlet_area = g.inlet_count * g.inlet_width * g.inlet_height
        grate_area = g.width * g.fb_depth
        bars = draft.bar_grate(g.grate_pitch - g.grate_bar_width, g.grate_bar_width)
        ins = draft.Intakes(
            (inlet_area, inlet_area),
            (0.0, 0.0),
            "Blakebrough Fig. 8-15: upright inlet flues feeding under sunken grate channel",
        )
        elems.extend(
            [
                draft.intakes(ins, grate_area, bars, 1),
                draft.duct(
                    "sunken firebox channel",
                    "chamber",
                    g.width,
                    g.below_grate + g.above_grate,
                    g.fb_depth,
                ),
            ]
        )
    else:
        elems.append(draft.entrance("injector burner ports", "chamber", g.inlet_area))

    for idx in range(g.count):
        elems.append(draft.duct(f"chamber {idx + 1}", "chamber", g.width, g.height, g.depth))
        if idx < g.count - 1:
            elems.append(
                draft.duct(
                    f"partition {idx + 1}-{idx + 2} flues",
                    "chamber",
                    g.part_flue_width,
                    g.part_flue_height,
                    g.wall,
                    g.part_flue_count,
                )
            )
            elems.append(draft.column(f"step rise {idx + 1}-{idx + 2}", "chamber", g.step_rise))

    elems.extend(
        [
            draft.entrance("into rear exit flues", "chamber", g.exit_area),
            draft.duct("exit flues", "chamber", g.exit_width, g.exit_height, g.wall, g.exit_count),
            draft.turn_up(
                "up into chimney",
                up.zones[0],
                up.width,
                up.depth,
                up.width,
                g.exit_area,
                up.area,
            ),
            *up.elements(g.exit_height / 2),
            draft.outlet("chimney top", up.zones[-1], up.area),
        ]
    )
    return draft.Path(tuple(elems), t_room=kiln.site.ambient.kelvin())


# --- Wood-fired chamber kiln helpers (Kitade, Blakebrough) ---


def wood(kiln: ChamberKiln) -> gas.Fuel:
    net = si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg")
    return gas.wood(kiln.fire.moisture.number(), net)


def hearth(kiln: ChamberKiln) -> Hearth:
    g = ChamberKilnGeometry.of(kiln)
    seg = g.vault_curve(0).segment_area
    ch_area = (
        g.width * g.depth
        + 2.0 * (g.depth * g.height + seg)
        + 2.0 * g.width * g.height
        + g.width * (g.depth + 0.5 * g.arch_rise)
    )
    area = g.count * ch_area
    open_plan = max(0.08, g.width * g.depth - g.shelf_width * g.shelf_depth) * g.count
    edge = 2.0 * g.count * (g.width + g.depth + g.shelf_width + g.shelf_depth)
    return Hearth(
        area,
        g.total_chamber_volume,
        kiln.shell.brick_emissivity.number(),
        (open_plan, edge, g.height),
    )


def stoker(kiln: ChamberKiln) -> Stoked:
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


def wood_path(kiln: ChamberKiln, chamber: float, air_ratio: float | None = None) -> SettledPath:
    g = ChamberKilnGeometry.of(kiln)
    return stoked.settled_path(stoker(kiln), chamber, air_ratio, volume=g.total_chamber_volume)


def wood_settled(kiln: ChamberKiln, chamber: float, air_ratio: float | None = None) -> Drawn:
    return stoked.settled(stoker(kiln), chamber, air_ratio)


# --- Gas-fired chamber kiln helpers (Olsen 3-chamber TR-80 injectors) ---


@dataclass(frozen=True)
class ChamberGasPath:
    chamber: float
    fuel: float
    air: float
    surplus: float
    kept: float
    stack: float
    top: float
    legs: tuple[Leg, ...]


def flame(kiln: ChamberKiln) -> Flame:
    if kiln.burners is None:
        raise ValueError("gas-fired chamber kiln requires burners section")
    b = kiln.burners
    fname = b.fuel.text()
    if fname not in FUELS:
        raise ValueError(
            f"unsupported burner fuel {fname!r}; supported: {', '.join(sorted(FUELS))}"
        )
    fuel = FUELS[fname]()
    count = b.count.count()
    each_w = b.input_each.quantity("[power]").to("W").magnitude
    gross = count * each_w
    products = gas.products(fuel, b.air_ratio.number(), kiln.site.ambient.kelvin())
    return Flame(gross, gross / fuel.hhv, products)


def gas_path(kiln: ChamberKiln, chamber: float) -> ChamberGasPath:
    burning = flame(kiln)
    prod = burning.products
    up = stack(kiln)
    rt = route(kiln)
    ambient = kiln.site.ambient.kelvin()
    fuel = burning.fuel_rate
    air = fuel * prod.air
    rise = Settled(up, ambient).rise(prod, air + fuel, chamber)
    temps: dict[str, float] = {"chamber": chamber, **rise.temps(up)}
    held = draft.balance(rt, air, temps, prod, lambda a: a + fuel)
    legs: list[Leg] = []
    for element, (name, buoyancy, loss) in zip(rt.elements, held.terms, strict=True):
        if element.kind == "column":
            legs.append(Leg(name, element.zone, 0.0, 0.0, buoyancy, 0.0))
        else:
            area = element.area * element.branches
            density = prod.props(temps[element.zone])[0]
            legs.append(Leg(name, element.zone, area, held.gas / (density * area), buoyancy, loss))
    surplus = sum(leg.buoyancy for leg in legs) - sum(leg.loss for leg in legs)
    return ChamberGasPath(
        chamber=chamber,
        fuel=fuel,
        air=air,
        surplus=surplus,
        kept=burning.kept(chamber),
        stack=rise.mean,
        top=rise.leaving,
        legs=tuple(legs),
    )


def fire(
    kiln: ChamberKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float | None = None,
) -> Firing | StokedFiring:
    """Climb simulation in either wood-stoked or gas-injector mode."""
    g = ChamberKilnGeometry.of(kiln)
    hours = limit_hours if limit_hours is not None else (72.0 if g.count >= 5 else 24.0)
    if g.fire_mode == "gas":
        return firing.fire(
            regions(kiln),
            flame(kiln),
            ambient=kiln.site.ambient.kelvin(),
            target=kiln.rating.temperature.kelvin(),
            held=firing.charge(kiln.load) if loaded else None,
            inside=inside(kiln),
            limit_hours=hours,
        )
    pace_rate = si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s")
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace_rate if paced else None,
        limit_hours=hours,
    )


def draft_surplus(kiln: ChamberKiln, chamber: float) -> float:
    """Available draft surplus (Pa) at ``chamber`` temperature (K) for either fuel mode."""
    if ChamberKilnGeometry.of(kiln).fire_mode == "gas":
        return gas_path(kiln, chamber).surplus
    return wood_path(kiln, chamber).left_over


__all__ = [
    "BTU_HR",
    "PIECES",
    "ChamberGasPath",
    "draft_surplus",
    "fire",
    "flame",
    "gas_path",
    "hearth",
    "inside",
    "regions",
    "route",
    "stack",
    "steady_loss",
    "stoker",
    "wood",
    "wood_path",
    "wood_settled",
]
