"""Heat transfer, combustion, draft path, and transient firing for catenary gas kilns."""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved import firing
from kilndesigner.resolved.box_gas_heat import BTU_HR, FUELS, Flame
from kilndesigner.resolved.catenary import CatenaryGeometry, CatenaryKiln, offset_pts
from kilndesigner.resolved.chimney import Settled, Stack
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


def _arc_len(pts: list[tuple[float, float]]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in itertools.pairwise(pts))


def _face(
    a: float, b: float, grow_a: float, grow_b: float, through: float
) -> Callable[[float], float]:
    return lambda x: (a + x * grow_a / through) * (b + x * grow_b / through)


def regions(kiln: CatenaryKiln) -> tuple[Region, ...]:
    """Thermal shell regions: catenary vault, front wall, back wall, bricked door, floor."""
    g = CatenaryGeometry.of(kiln)
    curve = g.curve
    eps_b = kiln.shell.brick_emissivity.number()
    eps_cov = (
        eps_b if kiln.shell.overcoat_emissivity is None else kiln.shell.overcoat_emissivity.number()
    )

    arch_mat = library.material(kiln.arch.material.text())
    arch_bak = (
        ()
        if g.arch_backup <= 1e-6 or kiln.arch.backup_material is None
        else (Backing(library.material(kiln.arch.backup_material.text()), g.arch_backup),)
    )
    end_mat = library.material(kiln.end_walls.material.text())
    end_bak = (
        ()
        if g.end_backup <= 1e-6 or kiln.end_walls.backup_material is None
        else (Backing(library.material(kiln.end_walls.backup_material.text()), g.end_backup),)
    )
    fl_mat = library.material(kiln.floor.material.text())
    fl_bak = (
        ()
        if g.floor_backup <= 1e-6 or kiln.floor.backup_material is None
        else (Backing(library.material(kiln.floor.backup_material.text()), g.floor_backup),)
    )
    door_mat = library.material(kiln.door.material.text())

    tot_end = g.total_end_wall
    tot_arch = g.arch_total
    tot_fl = g.floor + g.floor_backup
    arc_in = curve.arc_length
    arc_out = _arc_len(offset_pts(curve, tot_arch, g.arch_steps))
    grow_arc = max(0.0, arc_out - arc_in)
    grow_w = max(0.0, g.outside_width - g.width)
    plan = g.outside_width * g.body_depth

    tall = StillAirSurface("vertical", g.top - g.bottom, eps_b)
    vault_surf = StillAirSurface("vertical", g.height, eps_cov)
    door_area = g.door_width * g.door_height
    in_area = curve.area
    front_eff = max(0.05, in_area - door_area)
    out_end_area = in_area + g.width * tot_arch
    grow_end = max(0.0, out_end_area - in_area)

    return (
        Region(
            "catenary arch",
            arch_mat,
            g.arch_thickness,
            _face(arc_in, g.depth, grow_arc, 2 * tot_end, tot_arch),
            vault_surf,
            arch_bak,
        ),
        Region(
            "front wall",
            end_mat,
            g.end_wall,
            lambda x: front_eff + max(0.0, grow_end - door_area * 0.0) * (x / tot_end),
            tall,
            end_bak,
        ),
        Region(
            "back wall",
            end_mat,
            g.end_wall,
            lambda x: in_area + grow_end * (x / tot_end),
            tall,
            end_bak,
        ),
        Region("door", door_mat, g.door_thickness, lambda _x: door_area, tall),
        Region(
            "floor",
            fl_mat,
            g.floor,
            _face(g.width, g.depth, grow_w, 2 * tot_end, tot_fl),
            StillAirSurface("facing_down", 2 * math.sqrt(plan / math.pi) / math.pi, eps_b),
            fl_bak,
        ),
    )


def steady_loss(kiln: CatenaryKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def design_input(kiln: CatenaryKiln) -> float:
    b = kiln.burners
    g = CatenaryGeometry.of(kiln)
    if b.firing_rate is not None:
        return si(b.firing_rate.quantity("[power] / [length] ** 3"), "W/m**3") * g.chamber_volume
    if b.rating_each is not None:
        return g.burner_count * si(b.rating_each.quantity("[power]"), "W")
    if b.model is None:
        raise ValueError("burners must supply firing_rate, rating_each, or a library model")
    curve = venturi.curve(b.model.text())
    if b.fuel.text() != "natural-gas" or curve.natural_gas is None:
        raise ValueError(
            f"{b.model.text()} has a single natural-gas rating only; "
            "specify burners.firing_rate or rating_each"
        )
    return g.burner_count * curve.natural_gas[1] * BTU_HR


def flame(kiln: CatenaryKiln) -> Flame:
    b = kiln.burners
    name = b.fuel.text()
    if name not in FUELS:
        raise ValueError(f"no fuel {name!r}; supported fuels: {', '.join(sorted(FUELS))}")
    fuel_obj = FUELS[name]()
    gross = design_input(kiln)
    g = CatenaryGeometry.of(kiln)
    if b.model is not None and b.firing_rate is not None:
        curve = venturi.curve(b.model.text())
        each_btu = gross / g.burner_count / BTU_HR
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


def stack(kiln: CatenaryKiln) -> Stack:
    g = CatenaryGeometry.of(kiln)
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


def route(kiln: CatenaryKiln) -> draft.Path:
    """Gas path from inlet ports across catenary chamber, through exit flues and stack."""
    g = CatenaryGeometry.of(kiln)
    up = stack(kiln)
    cw, cd = g.chimney_width, g.chimney_depth
    ch_area = max(0.25 * g.curve.area, g.curve.area - g.setting_width * g.setting_height)
    wetted = g.curve.arc_length + g.width + 2 * (g.setting_width + g.setting_height)
    box_depth = max(g.box_depth, 0.1)
    elements = (
        draft.inlet("into the burner ports", g.port_width * g.port_height, g.burner_count),
        draft.duct(
            "burner ports, through front wall",
            "chamber",
            g.port_width,
            g.port_height,
            g.total_end_wall,
            g.burner_count,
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
            g.total_end_wall,
            g.exits_count,
        ),
        draft.turn("into collection box", "flue", g.width * 0.6, g.exit_height, box_depth),
        draft.turn_up(
            "up into the chimney",
            "flue",
            g.width * 0.6,
            box_depth,
            cd,
            g.width * 0.6 * box_depth,
            cw * cd,
            1,
        ),
        *up.elements(),
        draft.outlet("chimney top", up.zones[-1], cw * cd),
    )
    return draft.Path(elements, t_room=kiln.site.ambient.kelvin(), pressure=kiln.site.pressure())


@dataclass(frozen=True)
class CatenaryPath:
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


def gas_path(kiln: CatenaryKiln, chamber: float) -> CatenaryPath:
    """Evaluate steady chimney draft and convective/radiative coefficients at ``chamber`` (K)."""
    g = CatenaryGeometry.of(kiln)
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
    rubbed = lifted = total_lift = total_loss = 0.0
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
        legs.append(Leg(name, elem.zone, area, z_flow / (z_rho * area), buoyancy, loss))
    legs.append(
        Leg(CHIMNEY, up.zones[-1], g.chimney_area, held.gas / (rho * g.chimney_area), 0.0, rubbed)
    )
    legs.append(Leg(CHIMNEY_HEIGHT, up.zones[-1], 0.0, 0.0, lifted, 0.0))

    ch_area = max(0.25 * g.curve.area, g.curve.area - g.setting_width * g.setting_height)
    wetted = g.curve.arc_length + g.width + 2 * (g.setting_width + g.setting_height)
    dh = 4 * ch_area / wetted
    vel = (air + fuel) / (rho * ch_area)
    h_conv = passage_h(rho, mu, k, cp, vel, dh)
    t_adiab = flame_temperature(burning)
    beam = (
        3.6
        * g.chamber_volume
        / max(2 * g.curve.area + (g.curve.arc_length + g.width) * g.depth, 0.1)
    )
    partial, ratio = prod.radiating(chamber)
    eps = gasrad.bordbar2014(ratio).emissivity(chamber, partial * beam)
    h_rad = 4.0 * eps * SIGMA * chamber**3
    res_s = g.chamber_volume * rho / (air + fuel)
    return CatenaryPath(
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


def fire(kiln: CatenaryKiln, *, loaded: bool = True, limit_hours: float = 24.0) -> Firing:
    return firing.fire(
        regions(kiln),
        flame(kiln),
        ambient=kiln.site.ambient.kelvin(),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        limit_hours=limit_hours,
    )


def arch_cold_face(kiln: CatenaryKiln, hot_face: float) -> float:
    g = CatenaryGeometry.of(kiln)
    hot = library.material(kiln.arch.material.text())
    slabs = [Slab(hot.id, g.arch_thickness, hot.k)]
    if g.arch_backup > 1e-6 and kiln.arch.backup_material is not None:
        bak = library.material(kiln.arch.backup_material.text())
        slabs.append(Slab(bak.id, g.arch_backup, bak.k))
    eps = (
        kiln.shell.brick_emissivity.number()
        if kiln.shell.overcoat_emissivity is None
        else kiln.shell.overcoat_emissivity.number()
    )
    surface = StillAirSurface("vertical", g.height, eps)
    return solve_wall(slabs, hot_face, kiln.site.ambient.kelvin(), surface).surface
