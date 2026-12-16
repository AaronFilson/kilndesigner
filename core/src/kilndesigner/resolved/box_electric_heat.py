"""Thermal loss, electric firing, NEC breaker sizing, and coil design for box electric kilns."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from kilndesigner import library
from kilndesigner.resolved import elements, firing
from kilndesigner.resolved.box_electric import BoxElectricGeometry, BoxElectricKiln
from kilndesigner.resolved.firing import Backing, Elements, Firing, Region, SteadyLoss
from kilndesigner.resolved.report import FT3, IN
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import si

NEC_BREAKERS = (
    15,
    20,
    25,
    30,
    35,
    40,
    45,
    50,
    60,
    70,
    80,
    90,
    100,
    110,
    125,
    150,
    175,
    200,
    225,
    250,
    300,
    350,
    400,
    450,
    500,
    600,
)


def _face(
    a: float, b: float, grow_a: float, grow_b: float, through: float
) -> Callable[[float], float]:
    return lambda x: (a + x * grow_a / through) * (b + x * grow_b / through)


def regions(kiln: BoxElectricKiln) -> tuple[Region, ...]:
    """Shell regions (side walls, back wall, door, roof, floor) with optional backup layers."""
    g = BoxElectricGeometry.of(kiln)
    eps = kiln.shell.steel_emissivity.number()
    w_mat = library.material(kiln.chamber.material.text())
    w_bak = (
        ()
        if g.backup <= 1e-6 or kiln.chamber.backup_material is None
        else (Backing(library.material(kiln.chamber.backup_material.text()), g.backup),)
    )
    rf_mat = library.material(kiln.roof.material.text())
    rf_bak = (
        ()
        if g.roof_backup <= 1e-6 or kiln.roof.backup_material is None
        else (Backing(library.material(kiln.roof.backup_material.text()), g.roof_backup),)
    )
    fl_mat = library.material(kiln.floor.material.text())
    fl_bak = (
        ()
        if g.floor_backup <= 1e-6 or kiln.floor.backup_material is None
        else (Backing(library.material(kiln.floor.backup_material.text()), g.floor_backup),)
    )
    d_mat = library.material(kiln.door.material.text())
    d_bak = (
        ()
        if g.door_backup <= 1e-6 or kiln.door.backup_material is None
        else (Backing(library.material(kiln.door.backup_material.text()), g.door_backup),)
    )

    tot_w = g.total_wall
    tot_r = g.total_roof
    tot_f = g.total_floor
    up_down = tot_r + tot_f
    plan = g.outside_width * g.body_depth
    tall = StillAirSurface("vertical", g.top - g.bottom, eps)

    return (
        Region(
            "side walls",
            w_mat,
            g.wall,
            _face(2 * g.depth, g.height, 2 * g.front_extent + 2 * tot_w, up_down, tot_w),
            tall,
            w_bak,
        ),
        Region(
            "back wall",
            w_mat,
            g.wall,
            _face(g.width, g.height, 2 * tot_w, up_down, tot_w),
            tall,
            w_bak,
        ),
        Region(
            "door", d_mat, g.door_thickness, lambda _x: g.door_width * g.door_height, tall, d_bak
        ),
        Region(
            "roof",
            rf_mat,
            g.roof_thickness,
            _face(g.width, g.depth, 2 * tot_w, g.front_extent + tot_w, tot_r),
            StillAirSurface("facing_up", plan / (2 * (g.outside_width + g.body_depth)), eps),
            rf_bak,
        ),
        Region(
            "floor",
            fl_mat,
            g.floor,
            _face(g.width, g.depth, 2 * tot_w, g.front_extent + tot_w, tot_f),
            StillAirSurface("facing_down", 2 * math.sqrt(plan / math.pi) / math.pi, eps),
            fl_bak,
        ),
    )


def steady_loss(kiln: BoxElectricKiln, chamber: float) -> SteadyLoss:
    return firing.steady(regions(kiln), chamber, kiln.site.ambient.kelvin())


def fire(kiln: BoxElectricKiln, *, loaded: bool = True, limit_hours: float = 24.0) -> Firing:
    g = BoxElectricGeometry.of(kiln)
    return firing.fire(
        regions(kiln),
        Elements(g.power),
        ambient=kiln.site.ambient.kelvin(),
        target=kiln.rating.temperature.kelvin(),
        held=firing.charge(kiln.load) if loaded else None,
        limit_hours=limit_hours,
    )


def wall_cold_face(kiln: BoxElectricKiln, hot_face: float) -> float:
    g = BoxElectricGeometry.of(kiln)
    hot = library.material(kiln.chamber.material.text())
    slabs = [Slab(hot.id, g.wall, hot.k)]
    if g.backup > 1e-6 and kiln.chamber.backup_material is not None:
        bak = library.material(kiln.chamber.backup_material.text())
        slabs.append(Slab(bak.id, g.backup, bak.k))
    surface = StillAirSurface("vertical", g.top - g.bottom, kiln.shell.steel_emissivity.number())
    return solve_wall(slabs, hot_face, kiln.site.ambient.kelvin(), surface).surface


@dataclass(frozen=True)
class BoxElementDesign:
    power_w: float
    voltage_v: float
    phase: int
    coil_count: int
    in_series: int
    branches: int
    line_current_a: float
    nec_continuous_a: float
    breaker_a: int
    coil_power_w: float
    coil_voltage_v: float
    coil_current_a: float
    wire_diameter_m: float
    wire_length_m: float
    resistance_hot_ohm: float
    resistance_cold_ohm: float
    coil_od_m: float
    groove_height_m: float
    groove_run_m: float
    turns: float
    pitch_ratio: float
    surface_load_w_in2: float
    kw_per_ft3: float
    w_per_in2_wall: float


def design_elements(kiln: BoxElectricKiln) -> BoxElementDesign:
    """Electrical circuit, NEC 210.20(A) breaker, coil geometry, and Olsen p.256 sizing."""
    g = BoxElectricGeometry.of(kiln)
    alloy = library.alloy(g.alloy)
    d_wire = si(library.awg_diameter(g.wire_gauge), "m")
    branches = g.coil_count // g.in_series
    line_i = g.power / g.voltage if g.phase == 1 else g.power / (math.sqrt(3.0) * g.voltage)

    nec_min = 1.25 * line_i
    breaker = next((b for b in NEC_BREAKERS if b >= nec_min - 1e-6), NEC_BREAKERS[-1])

    coil_p = g.power / g.coil_count
    coil_v = g.voltage / g.in_series
    coil_i = coil_p / coil_v
    worked = elements.wire(alloy, coil_p, coil_v, d_wire, kiln.rating.temperature.kelvin())
    coil_od = d_wire * (g.coil_ratio + 2.0)
    groove_h = coil_od * elements.GROOVE_OVER_COIL

    # Total horizontal groove length across heated walls vs total coils
    total_groove_len = 0.0
    for w in g.heated_walls:
        w_len = (g.depth if w in ("left", "right") else g.width) - 2 * 0.04
        grooves_on_wall = max(1, math.floor((g.height - 0.05) / (2.5 * groove_h)))
        total_groove_len += grooves_on_wall * w_len
    groove_run = total_groove_len / g.coil_count
    if worked.length <= groove_run:
        raise ValueError(
            f"element wire ({worked.length:.2f} m) is shorter than "
            f"its groove run ({groove_run:.2f} m)"
        )
    mean_d = coil_od - d_wire
    turns = math.sqrt(worked.length**2 - groove_run**2) / (math.pi * mean_d)
    pitch = groove_run / turns
    return BoxElementDesign(
        power_w=g.power,
        voltage_v=g.voltage,
        phase=g.phase,
        coil_count=g.coil_count,
        in_series=g.in_series,
        branches=branches,
        line_current_a=line_i,
        nec_continuous_a=nec_min,
        breaker_a=breaker,
        coil_power_w=coil_p,
        coil_voltage_v=coil_v,
        coil_current_a=coil_i,
        wire_diameter_m=d_wire,
        wire_length_m=worked.length,
        resistance_hot_ohm=worked.resistance_hot,
        resistance_cold_ohm=worked.resistance_cold,
        coil_od_m=coil_od,
        groove_height_m=groove_h,
        groove_run_m=groove_run,
        turns=turns,
        pitch_ratio=pitch / d_wire,
        surface_load_w_in2=worked.surface_load * IN**2,
        kw_per_ft3=(g.power / 1000.0) / (g.chamber_volume / FT3),
        w_per_in2_wall=g.power / (g.heated_area / IN**2),
    )
