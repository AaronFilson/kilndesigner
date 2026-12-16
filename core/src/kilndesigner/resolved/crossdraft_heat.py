"""Heat transfer, combustion, draft path, and transient firing for cross-draft kilns."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved import firing
from kilndesigner.resolved.box_gas_heat import BTU_HR, FUELS, Flame
from kilndesigner.resolved.chimney import Settled, Stack
from kilndesigner.resolved.crossdraft import CrossdraftGeometry, CrossdraftKiln
from kilndesigner.resolved.firing import Backing, Firing, Region, SteadyLoss
from kilndesigner.resolved.gas_path import SIGMA, Leg, flame_temperature
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import si
from kilndesigner.v2.heat import burners as venturi
from kilndesigner.v2.heat import draft, gas, gasrad
from kilndesigner.v2.heat.zone import passage_h

PIECES = 4
CLEARANCE = "round the setting"
CHIMNEY = "chimney"
CHIMNEY_HEIGHT = "chimney, its height"


def _face(
    a: float, b: float, grow_a: float, grow_b: float, through: float, extra: float = 0.0
) -> Callable[[float], float]:
    """Rectangular hot face growing linearly along mitres to outside."""
    return lambda x: (a + x * grow_a / through) * (b + x * grow_b / through) + extra


def regions(kiln: CrossdraftKiln) -> tuple[Region, ...]:
    """Shell regions (side walls, front wall, back wall, door, arch, floor) with optional backup."""
    g = CrossdraftGeometry.of(kiln)
    brick = kiln.shell.brick_emissivity.number()
    wall_mat = library.material(kiln.chamber.material.text())
    wall_bak = (
        ()
        if g.backup <= 1e-6 or kiln.chamber.backup_material is None
        else (Backing(library.material(kiln.chamber.backup_material.text()), g.backup),)
    )
    arch_mat = library.material(kiln.arch.material.text())
    arch_bak = (
        ()
        if g.arch_backup <= 1e-6 or kiln.arch.backup_material is None
        else (Backing(library.material(kiln.arch.backup_material.text()), g.arch_backup),)
    )
    floor_mat = library.material(kiln.floor.material.text())
    floor_bak = (
        ()
        if g.floor_backup <= 1e-6 or kiln.floor.backup_material is None
        else (Backing(library.material(kiln.floor.backup_material.text()), g.floor_backup),)
    )
    door_mat = library.material(kiln.door.material.text())

    tot_w = g.total_wall
    tot_f = g.floor + g.floor_backup
    tot_a = g.arch_total
    up_down = tot_a + tot_f
    plan = g.outside_width * g.body_depth
    tall = StillAirSurface("vertical", g.top - g.bottom, brick)

    side_area = 2 * (g.depth * g.height + (g.arch_section_area if g.spans == "along" else 0.0))
    front_area = g.width * (g.height + g.pit_depth) + (
        g.arch_section_area if g.spans == "across" else 0.0
    )
    door_area = g.door_width * g.door_height

    if g.door_side == "front":
        front_eff = max(0.05, front_area - door_area)
        side_eff = side_area
    else:
        front_eff = front_area
        side_eff = max(0.05, side_area - door_area)

    arch_len = 2 * g.arch_curve.half_angle * g.arch_curve.radius
    arch_extrude = g.depth if g.spans == "across" else g.width
    arch_face = _face(arch_len, arch_extrude, 2 * tot_w, 2 * tot_w, tot_a)

    return (
        Region(
            "side walls",
            wall_mat,
            g.wall,
            _face(
                side_eff / max(g.height, 0.1),
                g.height,
                4 * tot_w,
                up_down,
                tot_w,
            ),
            tall,
            wall_bak,
        ),
        Region(
            "front wall",
            wall_mat,
            g.wall,
            _face(g.width * front_eff / front_area, g.height, 2 * tot_w, up_down, tot_w),
            tall,
            wall_bak,
        ),
        Region(
            "back wall",
            wall_mat,
            g.wall,
            _face(g.width, g.height, 2 * tot_w, up_down, tot_w),
            tall,
            wall_bak,
        ),
        Region("door", door_mat, g.door_thickness, lambda _x: door_area, tall),
        Region(
            "arch",
            arch_mat,
            g.arch_thickness,
            arch_face,
            StillAirSurface("facing_up", plan / (2 * (g.outside_width + g.body_depth)), brick),
            arch_bak,
        ),
        Region(
            "floor",
            floor_mat,
            g.floor,
            _face(g.width, g.depth, 2 * tot_w, 2 * tot_w, tot_f),
            StillAirSurface("facing_down", 2 * math.sqrt(plan / math.pi) / math.pi, brick),
            floor_bak,
        ),
    )


def steady_loss(kiln: CrossdraftKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def burner_count(kiln: CrossdraftKiln) -> int:
    return kiln.ports.burner_count.count()


def design_input(kiln: CrossdraftKiln) -> float:
    """Total gross burner heat input (W, HHV)."""
    b = kiln.burners
    if b.firing_rate is not None:
        rate = si(b.firing_rate.quantity("[power] / [length] ** 3"), "W/m**3")
        return rate * CrossdraftGeometry.of(kiln).chamber_volume
    if b.rating_each is not None:
        return burner_count(kiln) * si(b.rating_each.quantity("[power]"), "W")
    if b.model is None:
        raise ValueError("burners must supply firing_rate, rating_each, or a library model")
    model = b.model.text()
    curve = venturi.curve(model)
    fuel = b.fuel.text()
    if fuel != "natural-gas" or curve.natural_gas is None:
        raise ValueError(
            f"{model} has a single natural-gas rating only; "
            "specify burners.firing_rate or rating_each"
        )
    return burner_count(kiln) * curve.natural_gas[1] * BTU_HR


def flame(kiln: CrossdraftKiln) -> Flame:
    """Combustion equilibrium at the design's firing rate and air ratio."""
    b = kiln.burners
    name = b.fuel.text()
    if name not in FUELS:
        raise ValueError(f"no fuel {name!r}; supported fuels: {', '.join(sorted(FUELS))}")
    fuel_obj = FUELS[name]()
    gross = design_input(kiln)
    if b.model is not None and b.firing_rate is not None:
        curve = venturi.curve(b.model.text())
        each_btu = gross / burner_count(kiln) / BTU_HR
        if name == "natural-gas" and curve.natural_gas is not None:
            in_wc, rated_btu = curve.natural_gas
            most = venturi.carried(
                rated_btu, in_wc / venturi.IN_WC_PER_PSI, venturi.LOW_PRESSURE_PSI, "natural_gas"
            )
            if each_btu > most * (1 + 1e-6):
                raise ValueError(
                    f"each {b.model.text()} needs {each_btu:,.0f} BTU/hr, "
                    f"exceeding low-pressure limit {most:,.0f}"
                )
        elif name == "propane":
            curve.pressure_for(each_btu)
    products = gas.products(fuel_obj, b.air_ratio.number(), kiln.site.ambient.kelvin())
    return Flame(gross, gross / fuel_obj.hhv, products)


def stack(kiln: CrossdraftKiln) -> Stack:
    g = CrossdraftGeometry.of(kiln)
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


def route(kiln: CrossdraftKiln) -> draft.Path:
    """Gas path from inlet ports across chamber, through exit flues and collection box, up stack."""
    g = CrossdraftGeometry.of(kiln)
    up = stack(kiln)
    cw, cd = g.chimney_width, g.chimney_depth
    ch_area = max(
        0.25 * g.width * g.height, g.width * g.height - g.setting_width * g.setting_height
    )
    wetted = 2 * (g.width + g.height) + 2 * (g.setting_width + g.setting_height)
    box_depth = max(g.box_depth, 0.1)
    elements = (
        draft.inlet("into the burner ports", g.port_width * g.port_height, g.flue_groups),
        draft.duct(
            "burner ports, through front wall",
            "chamber",
            g.port_width,
            g.port_height,
            g.total_wall,
            g.flue_groups,
        ),
        draft.Element(
            CLEARANCE, "duct", "chamber", ch_area, length=g.depth, dh=4 * ch_area / wetted
        ),
        draft.contraction(
            "into the exit flues", "chamber", g.exit_width * g.exit_height, ch_area, g.exits_count
        ),
        draft.duct(
            "exit flues, through back wall",
            "flue",
            g.exit_width,
            g.exit_height,
            g.total_wall,
            g.exits_count,
        ),
        draft.turn("into collection box", "flue", g.width, g.exit_height, box_depth),
        draft.turn_up(
            "up into the chimney", "flue", g.width, box_depth, cw, g.width * box_depth, cw * cd, 1
        ),
        *up.elements(),
        draft.outlet("chimney top", up.zones[-1], cw * cd),
    )
    return draft.Path(elements, t_room=kiln.site.ambient.kelvin(), pressure=kiln.site.pressure())


@dataclass(frozen=True)
class CrossdraftPath:
    """Draft, gas flow, and heat transfer state at ``chamber`` temperature (K)."""

    chamber: float
    air_ratio: float
    fuel: float
    air: float
    legs: tuple[Leg, ...]
    surplus: float
    residence: float
    flame_temperature: float
    clearance_velocity: float
    convection: float
    gas_emissivity: float
    radiation: float
    stack: float
    top: float

    @property
    def gas(self) -> float:
        return self.air + self.fuel


def gas_path(kiln: CrossdraftKiln, chamber: float) -> CrossdraftPath:
    """Evaluate steady chimney draft and heat transfer coefficients at ``chamber`` (K)."""
    g = CrossdraftGeometry.of(kiln)
    burning = flame(kiln)
    prod = burning.products
    path = route(kiln)
    up = stack(kiln)
    ambient = kiln.site.ambient.kelvin()
    fuel = burning.fuel_rate
    air = fuel * prod.air
    rise = Settled(up, ambient).rise(prod, air + fuel, chamber)
    temps: dict[str, float] = {"chamber": chamber, "flue": chamber, **rise.temps(up)}
    held = draft.balance(path, air, temps, prod, lambda a: a + fuel)
    rho, mu, k, cp = prod.props(chamber)
    legs: list[Leg] = []
    rubbed = lifted = 0.0
    total_lift = total_loss = 0.0
    for elem, (name, buoyancy, loss) in zip(path.elements, held.terms, strict=True):
        total_lift += buoyancy
        total_loss += loss
        if elem.zone in up.zones and elem.name.startswith(elem.zone):
            rubbed, lifted = rubbed + loss, lifted + buoyancy
            continue
        area = elem.area * elem.branches
        z_temp = ambient if elem.zone == "room" else temps.get(elem.zone, chamber)
        z_rho = path.room_density if elem.zone == "room" else prod.props(z_temp)[0]
        z_flow = held.air if elem.zone == "room" else held.gas
        vel_elem = z_flow / (z_rho * area)
        legs.append(Leg(name, elem.zone, area, vel_elem, buoyancy, loss))
    legs.append(
        Leg(CHIMNEY, up.zones[-1], g.chimney_area, held.gas / (rho * g.chimney_area), 0.0, rubbed)
    )
    legs.append(Leg(CHIMNEY_HEIGHT, up.zones[-1], 0.0, 0.0, lifted, 0.0))

    ch_area = max(
        0.25 * g.width * g.height, g.width * g.height - g.setting_width * g.setting_height
    )
    wetted = 2 * (g.width + g.height) + 2 * (g.setting_width + g.setting_height)
    dh = 4 * ch_area / wetted
    vel = (air + fuel) / (rho * ch_area)
    h_conv = passage_h(rho, mu, k, cp, vel, dh)
    t_adiab = flame_temperature(burning)
    beam = (
        3.6
        * g.chamber_volume
        / max(2 * (g.width * g.depth + g.width * g.height + g.depth * g.height), 0.1)
    )
    partial, ratio = prod.radiating(chamber)
    eps = gasrad.bordbar2014(ratio).emissivity(chamber, partial * beam)
    h_rad = 4.0 * eps * SIGMA * chamber**3
    res_s = g.chamber_volume * rho / (air + fuel)
    return CrossdraftPath(
        chamber=chamber,
        air_ratio=kiln.burners.air_ratio.number(),
        fuel=fuel,
        air=air,
        legs=tuple(legs),
        surplus=total_lift - total_loss,
        residence=res_s,
        flame_temperature=t_adiab,
        clearance_velocity=vel,
        convection=h_conv,
        gas_emissivity=eps,
        radiation=h_rad,
        stack=rise.mean,
        top=rise.leaving,
    )


def fire(kiln: CrossdraftKiln, *, loaded: bool = True, limit_hours: float = 24.0) -> Firing:
    """Transient climb from ambient to rated temperature at full fire."""
    return firing.fire(
        regions(kiln),
        flame(kiln),
        ambient=kiln.site.ambient.kelvin(),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        limit_hours=limit_hours,
    )


def wall_cold_face(kiln: CrossdraftKiln, hot_face: float) -> float:
    """Cold-face temperature (K) of the side wall at ``hot_face`` (K)."""
    g = CrossdraftGeometry.of(kiln)
    hot = library.material(kiln.chamber.material.text())
    slabs = [Slab(hot.id, g.wall, hot.k)]
    if g.backup > 1e-6 and kiln.chamber.backup_material is not None:
        bak = library.material(kiln.chamber.backup_material.text())
        slabs.append(Slab(bak.id, g.backup, bak.k))
    surface = StillAirSurface("vertical", g.top - g.bottom, kiln.shell.brick_emissivity.number())
    return solve_wall(slabs, hot_face, kiln.site.ambient.kelvin(), surface).surface
