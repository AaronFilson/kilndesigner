"""Thermal loss, natural draft, and gas / coal / drip-oil firing for rectangular downdrafts."""

from __future__ import annotations

from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved import firing, stoked
from kilndesigner.resolved.box_gas_heat import Flame
from kilndesigner.resolved.chimney import Settled, Stack
from kilndesigner.resolved.downdraft_fuel import DowndraftFuelGeometry, DowndraftFuelKiln
from kilndesigner.resolved.firing import Charge, Firing, Region, SteadyLoss
from kilndesigner.resolved.gas_path import Leg
from kilndesigner.resolved.stoked import (
    Atmosphere,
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
FUELS = {"natural-gas": gas.natural_gas, "propane": gas.propane}


def regions(kiln: DowndraftFuelKiln) -> tuple[Region, ...]:
    """Chamber walls, door, vaulted or flat roof, fireboxes & sub-floor ground."""
    g = DowndraftFuelGeometry.of(kiln)
    em = kiln.shell.emissivity.number()
    w_mat = library.material(kiln.chamber.material.text())
    r_mat = library.material(kiln.chamber.roof_material.text())
    fl_mat = library.material(kiln.chamber.floor_material.text())
    fb_mat = library.material(kiln.firing_system.material.text())

    door_area = g.door_width * g.door_height if (g.door_width > 0 and g.mode != "oil-drip") else 0.0
    side_area = max(0.2, 2.0 * (g.width + g.length) * g.height - door_area)
    tall = StillAirSurface("vertical", g.height, em)
    roof_area = g.width * g.length * (1.15 if g.roof_shape != "flat" else 1.0)
    floor_area = g.width * g.length
    earth = ground.EarthSurface(SOIL, 12.0 * 3600.0, floor_area)

    regs: list[Region] = [
        Region(
            "chamber walls",
            w_mat,
            g.battered_base_wall if g.mode == "coal-sides" else g.wall,
            lambda _x: side_area,
            tall,
        ),
        Region(
            "roof / vault",
            r_mat,
            g.roof_thickness,
            lambda _x: roof_area,
            StillAirSurface("facing_up", g.width, em),
        ),
        Region(
            "hearth & sub-floor ground",
            fl_mat,
            g.floor_thickness,
            lambda _x: floor_area,
            earth,
        ),
    ]
    if door_area > 0.05 and kiln.door is not None:
        regs.append(
            Region(
                "door",
                library.material(kiln.door.material.text()),
                g.wall,
                lambda _x: door_area,
                tall,
            )
        )
    if g.mode == "coal-sides":
        fb_area = g.fb_count * (2.0 * g.fb_depth * g.fb_height + g.fb_width * g.fb_depth)
        regs.append(
            Region(
                "coal fireboxes",
                fb_mat,
                g.fb_wall,
                lambda _x: fb_area,
                StillAirSurface("vertical", g.fb_height, em),
            )
        )
    return tuple(regs)


def steady_loss(kiln: DowndraftFuelKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def inside(kiln: DowndraftFuelKiln) -> tuple[Charge, ...]:
    """Perforated floor and interior bagwall masonry heated inside gas stream."""
    g = DowndraftFuelGeometry.of(kiln)
    fl_mat = library.material(kiln.chamber.floor_material.text())
    fb_mat = library.material(kiln.firing_system.material.text())
    if fl_mat.specific_heat is None:
        raise ValueError(f"{fl_mat.id} has no sourced specific heat")
    fl_dens = si(parse_quantity(fl_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
    fl_vol = max(0.02, (g.width * g.length - g.exit_area) * g.floor_thickness)
    charges = [Charge(fl_vol * fl_dens, HeatCapacity(*fl_mat.specific_heat.to_points()))]
    if g.bagwall_height > 0.01 and g.bagwall_thickness > 0.01:
        if fb_mat.specific_heat is None:
            raise ValueError(f"{fb_mat.id} has no sourced specific heat")
        fb_dens = si(parse_quantity(fb_mat.density, "[mass] / [length] ** 3"), "kg/m**3")
        bg_len = (g.length - 0.5) * g.fb_count if g.mode == "coal-sides" else g.width
        bag_vol = bg_len * g.bagwall_thickness * g.bagwall_height
        charges.append(Charge(bag_vol * fb_dens, HeatCapacity(*fb_mat.specific_heat.to_points())))
    return tuple(charges)


def stack(kiln: DowndraftFuelKiln) -> Stack:
    g = DowndraftFuelGeometry.of(kiln)
    return Stack(
        g.chimney_height,
        g.chimney_width,
        g.chimney_depth,
        library.material(kiln.chimney.material.text()),
        g.chimney_wall,
        kiln.shell.emissivity.number(),
        shared=0.0,
        shared_to=0.0,
        pieces=PIECES,
    )


def route(kiln: DowndraftFuelKiln) -> draft.Path:
    """Flue draft path from ports/fireboxes down through floor exits & channels to chimney."""
    g = DowndraftFuelGeometry.of(kiln)
    ch = stack(kiln)
    in_a = max(0.04, g.fb_count * g.port_width * g.port_height)
    elems: list[draft.Element] = []
    if g.mode == "gas-venturi":
        elems.append(draft.entrance("injector burner ports", "chamber", in_a))
    else:
        ins = draft.Intakes(
            (in_a * 0.45, in_a * 0.45),
            (in_a * 0.55, in_a * 0.55),
            "Primary & secondary firing inlets",
        )
        grate_k = (
            draft.bar_grate(
                max(0.02, g.fb_depth / max(1, g.grate_bar_count) - g.grate_bar_size),
                g.grate_bar_size,
            )
            if g.mode == "coal-sides"
            else None
        )
        elems.append(
            draft.intakes(ins, max(0.08, g.fb_width * g.fb_depth * 0.5), grate_k, g.fb_count)
        )
    elems.extend(
        [
            draft.duct("chamber downdraft", "chamber", g.width * 0.85, g.height * 0.75, g.height),
            draft.entrance("into floor exits", "chamber", g.exit_area),
            draft.duct(
                "floor exit flues",
                "chamber",
                g.hole_width,
                g.hole_length,
                g.floor_thickness,
                g.exit_count,
            ),
            draft.duct(
                "sub-floor channels",
                "chamber",
                g.flue_channel_width,
                g.flue_channel_height,
                g.length,
                g.channel_count,
            ),
            draft.duct(
                "connecting flue",
                "chamber",
                g.connection_width,
                g.connection_height,
                g.connection_length,
            ),
            draft.turn_up(
                "up into stack",
                ch.zones[0],
                g.chimney_width,
                g.chimney_depth,
                g.chimney_width,
                g.connection_width * g.connection_height,
                ch.area,
            ),
            *ch.elements(g.connection_height / 2.0),
            draft.outlet("chimney top", ch.zones[-1], g.chimney_area),
        ]
    )
    return draft.Path(tuple(elems), t_room=kiln.site.ambient.kelvin())


def fuel_model(kiln: DowndraftFuelKiln) -> gas.Fuel:
    fs = kiln.firing_system
    fname = fs.fuel.text()
    if kiln.firing_system.mode.text() == "coal-sides":
        net = si(fs.heating_value.quantity("[energy] / [mass]"), "J/kg")  # type: ignore[union-attr]
        moist = fs.moisture.number() if fs.moisture is not None else 0.05
        return gas.solid(
            "bituminous steam coal",
            "coal",
            gas.COAL_REFERENCE_BAND.composition,
            moist,
            net,
            gas.COAL_REFERENCE_BAND.reference,
        )
    if kiln.firing_system.mode.text() == "oil-drip":
        net = si(fs.heating_value.quantity("[energy] / [mass]"), "J/kg")  # type: ignore[union-attr]
        return gas.solid(
            "#2 diesel drip oil",
            "oil",
            gas.OIL_REFERENCE_BAND.composition,
            0.0,
            net,
            gas.OIL_REFERENCE_BAND.reference,
        )
    if fname not in FUELS:
        raise ValueError(f"unsupported gas fuel {fname!r}")
    return FUELS[fname]()


def hearth(kiln: DowndraftFuelKiln) -> Hearth:
    g = DowndraftFuelGeometry.of(kiln)
    area = 2.0 * (g.width + g.length) * g.height + g.width * g.length * 1.5
    open_plan = max(0.08, g.width * g.length - g.shelf_width * g.shelf_depth)
    edge = 2.0 * (g.width + g.length + g.shelf_width + g.shelf_depth)
    return Hearth(
        area, g.chamber_volume, kiln.shell.emissivity.number(), (open_plan, edge, g.height)
    )


def stoker(kiln: DowndraftFuelKiln) -> Stoked:
    fs = kiln.firing_system
    red = fs.reducing_ratio.number() if fs.reducing_ratio is not None else 0.95
    r_from = fs.reduce_from.kelvin() if fs.reduce_from is not None else 1200.0
    atm = Atmosphere(fs.air_ratio.number(), red, r_from)
    return Stoked(
        regions(kiln),
        hearth(kiln),
        stack(kiln),
        route(kiln),
        fuel_model(kiln),
        atm,
        kiln.site.ambient.kelvin(),
        inside(kiln),
    )


def solid_path(
    kiln: DowndraftFuelKiln, chamber: float, air_ratio: float | None = None
) -> SettledPath:
    g = DowndraftFuelGeometry.of(kiln)
    return stoked.settled_path(stoker(kiln), chamber, air_ratio, volume=g.chamber_volume)


@dataclass(frozen=True)
class DowndraftGasPath:
    chamber: float
    fuel: float
    air: float
    surplus: float
    kept: float
    stack: float
    top: float
    legs: tuple[Leg, ...]


def flame(kiln: DowndraftFuelKiln) -> Flame:
    fs = kiln.firing_system
    fuel = fuel_model(kiln)
    if fs.input_each is None:
        raise ValueError("gas-venturi mode requires input_each burner rating")
    gross = fs.count.count() * fs.input_each.quantity("[power]").to("W").magnitude
    products = gas.products(fuel, fs.air_ratio.number(), kiln.site.ambient.kelvin())
    return Flame(gross, gross / fuel.hhv, products)


def gas_path(kiln: DowndraftFuelKiln, chamber: float) -> DowndraftGasPath:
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
    return DowndraftGasPath(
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
    kiln: DowndraftFuelKiln,
    *,
    loaded: bool = True,
    paced: bool = False,
    limit_hours: float = 72.0,
) -> Firing | StokedFiring:
    g = DowndraftFuelGeometry.of(kiln)
    if g.mode == "gas-venturi":
        return firing.fire(
            regions(kiln),
            flame(kiln),
            ambient=kiln.site.ambient.kelvin(),
            target=kiln.rating.temperature.kelvin(),
            held=firing.charge(kiln.load) if loaded else None,
            inside=inside(kiln),
            limit_hours=24.0,
        )
    pace_rate = si(kiln.firing_system.climb.quantity("[temperature] / [time]"), "K/s")
    return stoked.fire(
        stoker(kiln),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        pace=pace_rate if paced else None,
        limit_hours=limit_hours,
    )


def draft_surplus(kiln: DowndraftFuelKiln, chamber: float) -> float:
    if DowndraftFuelGeometry.of(kiln).mode == "gas-venturi":
        return gas_path(kiln, chamber).surplus
    return solid_path(kiln, chamber).left_over
