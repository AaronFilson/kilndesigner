"""Door mechanics, clearances, thermal/hinge safety checks, and CAD hardware for Design 3 kilns.

Covers:
- Single and double-leaf hinged IFB doors (pin-and-barrel hinges, eccentric cam latches,
  flat clamp bar, ceramic-fiber gasket, swing radius, Olsen p.175 12 in seal distance).
- Hard-brick hinged-door hazard (>1,500 kg/m³ dense firebrick warning / refusal advisory).
- Overhead trolley doors on S/W I-beam rails.
- Bricked-up doors laid in rowlock/stretcher/header courses with Pitelka 4:6 slurry wash.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

import build123d as bd

from kilndesigner import library
from kilndesigner.resolved.ironwork import PSI_TO_PA, allowable_binding_stress_pa
from kilndesigner.resolved.solid import KilnPart, box, cylinder_at, plus
from kilndesigner.resolved.steel import (
    IN,
    Angle,
    BarMember,
    Channel,
    FlatBar,
    IBeam,
    IBeamMember,
    Member,
)
from kilndesigner.units import parse_quantity, si

GRAVITY = 9.80665
LB_TO_KG = 0.45359237
DENSE_BRICK_THRESHOLD_KG_M3 = 1500.0  # above 1,500 kg/m³ dense brick is unsafe on hinges
OLSEN_SEAL_MIN_M = 12.0 * IN  # Olsen p.175 safe distance from hot face to door steel
OLSEN_WARP_ZONE_M = 2.5 * IN  # Olsen p.175: door frames 2½ in away burned and warped
DEFAULT_HINGE_CAPACITY_N = 3000.0  # conservative 3/4" A36 pin/barrel working capacity
SLURRY_CLAY_PARTS = 4  # Pitelka 4:6 fireclay:grog wash ratio
SLURRY_GROG_PARTS = 6
SLURRY_DRY_KG_PER_M2 = 0.85  # nominal coating dry mix coverage (kg/m²)


def _fuse(first: bd.Part, *rest: bd.Part) -> bd.Part:
    out = first
    for part in rest:
        out = plus(out, part)
    return out


def _material_density_kg_m3(material: str) -> float:
    return float(si(parse_quantity(library.material(material).density, "[density]"), "kg/m**3"))


@dataclass(frozen=True)
class HingedDoorSpec:
    """Sizing inputs for a single- or double-leaf hinged refractory door."""

    door_width_m: float
    door_height_m: float
    door_thickness_m: float
    door_material: str
    frame_section: Angle
    hinge_count: int = 3
    hinge_length_m: float = 9.0 * IN
    hinge_pin_diameter_m: float = 0.75 * IN
    latch_count: int = 2
    double_leaf: bool = False
    seal_distance_m: float = 12.0 * IN
    gasket_thickness_m: float = 0.0
    backup_thickness_m: float = 0.0
    backup_material: str | None = None
    clamp_bar: FlatBar | None = None
    header_section: Angle | Channel | IBeam | None = None
    header_span_m: float | None = None
    header_load_n: float = 0.0
    steel_temp_c: float = 150.0


@dataclass(frozen=True)
class OverheadTrolleyDoorSpec:
    """Sizing inputs for a guillotine/sliding refractory door hung from an overhead rail."""

    door_width_m: float
    door_height_m: float
    door_thickness_m: float
    door_material: str
    frame_section: Angle
    rail_section: IBeam | Channel
    rail_span_m: float
    trolley_count: int = 2
    steel_temp_c: float = 150.0


@dataclass(frozen=True)
class BrickedDoorSpec:
    """Inputs for a temporary dry-laid & washed bricked-up kiln doorway."""

    opening_width_m: float
    opening_height_m: float
    door_thickness_m: float
    door_material: str
    brick_length_m: float = 9.0 * IN
    brick_width_m: float = 4.5 * IN
    brick_thickness_m: float = 2.5 * IN
    course_orientation: Literal["rowlock", "stretcher", "header"] = "rowlock"
    opening_area_reduction_m2: float = 0.0


@dataclass(frozen=True)
class DoorCheckResult:
    """Unified mechanical, thermal-clearance, and shop summary for a kiln door."""

    door_type: str
    masonry_weight_kg: float
    steel_weight_kg: float
    total_weight_kg: float
    swing_radius_m: float
    per_hinge_shear_n: float | None = None
    per_hinge_moment_force_n: float | None = None
    hinge_combined_n: float | None = None
    hinge_utilization: float | None = None
    hard_brick_hinged_warning: bool = False
    seal_distance_ok: bool | None = None
    header_utilization: float | None = None
    rail_utilization: float | None = None
    brick_count: int | None = None
    courses: int | None = None
    slurry_dry_kg: float | None = None
    status: str = "pass"  # "pass" | "warning" | "overloaded"
    warnings: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "door_type": self.door_type,
            "masonry_weight_kg": self.masonry_weight_kg,
            "steel_weight_kg": self.steel_weight_kg,
            "total_weight_kg": self.total_weight_kg,
            "swing_radius_m": self.swing_radius_m,
            "per_hinge_shear_n": self.per_hinge_shear_n,
            "per_hinge_moment_force_n": self.per_hinge_moment_force_n,
            "hinge_combined_n": self.hinge_combined_n,
            "hinge_utilization": self.hinge_utilization,
            "hard_brick_hinged_warning": self.hard_brick_hinged_warning,
            "seal_distance_ok": self.seal_distance_ok,
            "header_utilization": self.header_utilization,
            "rail_utilization": self.rail_utilization,
            "brick_count": self.brick_count,
            "courses": self.courses,
            "slurry_dry_kg": self.slurry_dry_kg,
            "status": self.status,
            "warnings": list(self.warnings),
            "notes": list(self.notes),
        }

    def markdown(self) -> str:
        lines = [
            f"- **Door type:** {self.door_type} — **{self.status}**",
            f"- **Door weight:** {self.total_weight_kg / LB_TO_KG:.1f} lb "
            f"({self.total_weight_kg:.1f} kg: {self.masonry_weight_kg:.1f} kg brick + "
            f"{self.steel_weight_kg:.1f} kg steel)",
        ]
        if self.swing_radius_m > 0.0:
            lines.append(
                f"- **Swing clearance radius:** {self.swing_radius_m / IN:.1f} in "
                f"({self.swing_radius_m:.2f} m)"
            )
        if self.hinge_combined_n is not None and self.hinge_utilization is not None:
            lines.append(
                f"- **Hinge resultant load:** {self.hinge_combined_n / 4.44822:.0f} lbf/hinge "
                f"({self.hinge_utilization:.0%} capacity)"
            )
        if self.rail_utilization is not None:
            lines.append(f"- **Trolley rail utilization:** {self.rail_utilization:.0%}")
        if self.brick_count is not None and self.slurry_dry_kg is not None:
            lines.append(
                f"- **Bricked closure:** {self.brick_count} bricks across {self.courses} courses; "
                f"{self.slurry_dry_kg:.2f} kg Pitelka {SLURRY_CLAY_PARTS}:{SLURRY_GROG_PARTS} "
                "fireclay:grog wash"
            )
        for msg in (*self.warnings, *self.notes):
            lines.append(f"  - {msg}")
        return "\n".join(lines)


def _header_utilization(
    section: Angle | Channel | IBeam | None,
    span_m: float,
    load_n: float,
    steel_temp_c: float,
) -> float | None:
    if section is None or span_m <= 0.0 or load_n <= 0.0:
        return None
    sx = section.sx
    if sx <= 0.0:
        raise ValueError(f"header section {section.name!r} has non-positive section modulus")
    moment_nm = load_n * span_m / 8.0
    stress_pa = moment_nm / sx
    allowable = allowable_binding_stress_pa(steel_temp_c)
    return stress_pa / allowable if allowable > 0.0 else math.inf


def check_hinged_door(spec: HingedDoorSpec) -> DoorCheckResult:
    """Evaluate weights, hinge shear & moment, swing clearance, and thermal-warp risk."""
    if min(spec.door_width_m, spec.door_height_m, spec.door_thickness_m) <= 0.0:
        raise ValueError("door dimensions must be positive")
    if spec.hinge_count < 2:
        raise ValueError("a hinged door requires at least 2 hinges")

    hot_dens = _material_density_kg_m3(spec.door_material)
    area = spec.door_width_m * spec.door_height_m
    masonry_kg = area * spec.door_thickness_m * hot_dens
    if spec.backup_thickness_m > 0.0 and spec.backup_material is not None:
        masonry_kg += area * spec.backup_thickness_m * _material_density_kg_m3(spec.backup_material)

    leaf_count = 2 if spec.double_leaf else 1
    leaf_w = spec.door_width_m / leaf_count
    hinges_per_leaf = max(2, spec.hinge_count // leaf_count)
    perimeter_len = leaf_count * 2.0 * (leaf_w + spec.door_height_m)
    brace_len = leaf_count * math.hypot(leaf_w, spec.door_height_m) * 0.7
    steel_kg = (perimeter_len + brace_len) * spec.frame_section.weight
    if spec.clamp_bar is not None:
        steel_kg += spec.door_height_m * spec.clamp_bar.weight

    total_kg = masonry_kg + steel_kg
    leaf_weight_n = (total_kg / leaf_count) * GRAVITY
    v_shear = leaf_weight_n / hinges_per_leaf
    span_z = max(0.35 * spec.door_height_m, spec.door_height_m - spec.hinge_length_m)
    h_moment = leaf_weight_n * (leaf_w / 2.0) / span_z
    combined = math.hypot(v_shear, h_moment)

    pin_scale = (spec.hinge_pin_diameter_m / (0.75 * IN)) ** 2
    hinge_cap = DEFAULT_HINGE_CAPACITY_N * max(0.25, pin_scale)
    hinge_util = combined / hinge_cap

    hard_brick_warn = hot_dens > DENSE_BRICK_THRESHOLD_KG_M3
    seal_ok = spec.seal_distance_m >= OLSEN_SEAL_MIN_M - 1e-6

    span = spec.header_span_m if spec.header_span_m is not None else spec.door_width_m
    header_util = _header_utilization(
        spec.header_section, span, spec.header_load_n, spec.steel_temp_c
    )

    warnings: list[str] = []
    notes: list[str] = []
    if hard_brick_warn:
        warnings.append(
            f"Hard brick ({hot_dens:.0f} kg/m³ > {DENSE_BRICK_THRESHOLD_KG_M3:.0f}) on a hinged "
            "door overloads hinges and frame ('never hardbrick'); use bricked or trolley door."
        )
    if spec.seal_distance_m < OLSEN_WARP_ZONE_M - 1e-6:
        warnings.append(
            f"Seal distance {spec.seal_distance_m / IN:.2f} in < 2.5 in Olsen warp guide (p.175)."
        )
    elif not seal_ok:
        notes.append(
            f"Seal distance {spec.seal_distance_m / IN:.2f} in < Olsen 12 in guide (p.175)."
        )
    if spec.gasket_thickness_m > 0.0:
        notes.append(
            f"Fitted with {spec.gasket_thickness_m / IN:.2g} in ceramic-fiber perimeter gasket."
        )
    if header_util is not None and header_util > 1.0:
        lim_psi = allowable_binding_stress_pa(spec.steel_temp_c) / PSI_TO_PA
        warnings.append(f"Door header stress exceeds {lim_psi:,.0f} psi ({header_util:.0%}).")
    if hinge_util > 1.0:
        warnings.append(f"Hinge load exceeds working rating ({hinge_util:.0%}); add/upsize hinges.")

    overloaded = hinge_util > 1.0 or (header_util is not None and header_util > 1.0)
    status = "overloaded" if overloaded else ("warning" if warnings else "pass")

    return DoorCheckResult(
        door_type="double-hinged" if spec.double_leaf else "hinged",
        masonry_weight_kg=masonry_kg,
        steel_weight_kg=steel_kg,
        total_weight_kg=total_kg,
        swing_radius_m=leaf_w,
        per_hinge_shear_n=v_shear,
        per_hinge_moment_force_n=h_moment,
        hinge_combined_n=combined,
        hinge_utilization=hinge_util,
        hard_brick_hinged_warning=hard_brick_warn,
        seal_distance_ok=seal_ok,
        header_utilization=header_util,
        status=status,
        warnings=tuple(warnings),
        notes=tuple(notes),
    )


def check_trolley_door(spec: OverheadTrolleyDoorSpec) -> DoorCheckResult:
    """Evaluate total hung weight and overhead track rail stress for a sliding trolley door."""
    if min(spec.door_width_m, spec.door_height_m, spec.door_thickness_m, spec.rail_span_m) <= 0.0:
        raise ValueError("trolley door and rail dimensions must be positive")
    if spec.trolley_count < 2:
        raise ValueError("overhead trolley door requires at least 2 trolley hangers")

    dens = _material_density_kg_m3(spec.door_material)
    masonry_kg = spec.door_width_m * spec.door_height_m * spec.door_thickness_m * dens
    perimeter_len = 2.0 * (spec.door_width_m + spec.door_height_m) + spec.door_height_m
    steel_kg = perimeter_len * spec.frame_section.weight
    total_kg = masonry_kg + steel_kg

    # Two point loads spaced ~0.75 * door_width on rail_span -> max moment W*L/4 upper bound
    total_n = total_kg * GRAVITY
    moment_nm = total_n * spec.rail_span_m / 4.0
    stress_pa = moment_nm / spec.rail_section.sx
    allowable = allowable_binding_stress_pa(spec.steel_temp_c)
    rail_util = stress_pa / allowable if allowable > 0.0 else math.inf

    warnings: list[str] = []
    if rail_util > 1.0:
        warnings.append(
            f"Overhead rail {spec.rail_section.name} utilization {rail_util:.0%} exceeds allowable."
        )
    return DoorCheckResult(
        door_type="overhead-trolley",
        masonry_weight_kg=masonry_kg,
        steel_weight_kg=steel_kg,
        total_weight_kg=total_kg,
        swing_radius_m=0.0,
        rail_utilization=rail_util,
        status="overloaded" if rail_util > 1.0 else "pass",
        warnings=tuple(warnings),
        notes=(
            f"Hung from {spec.trolley_count} trolleys on {spec.rail_section.name} rail "
            "(0 swing intrusion).",
        ),
    )


def check_bricked_door(spec: BrickedDoorSpec) -> DoorCheckResult:
    """Estimate brick count, masonry mass, and Pitelka 4:6 slurry mix for a bricked doorway."""
    if min(spec.opening_width_m, spec.opening_height_m, spec.door_thickness_m) <= 0.0:
        raise ValueError("bricked door opening dimensions must be positive")
    dens = _material_density_kg_m3(spec.door_material)
    area = max(0.0, spec.opening_width_m * spec.opening_height_m - spec.opening_area_reduction_m2)
    masonry_kg = area * spec.door_thickness_m * dens

    if spec.course_orientation == "rowlock":
        course_h = spec.brick_width_m
        face_w = spec.brick_length_m
    elif spec.course_orientation == "header":
        course_h = spec.brick_thickness_m
        face_w = spec.brick_width_m
    else:
        course_h = spec.brick_thickness_m
        face_w = spec.brick_length_m

    courses = max(1, math.ceil(spec.opening_height_m / course_h))
    per_course = max(1, math.ceil(spec.opening_width_m / face_w))
    wythes = max(1, math.ceil(spec.door_thickness_m / spec.brick_width_m - 1e-6))
    brick_count = courses * per_course * wythes
    slurry_kg = area * SLURRY_DRY_KG_PER_M2
    return DoorCheckResult(
        door_type=f"bricked-{spec.course_orientation}",
        masonry_weight_kg=masonry_kg,
        steel_weight_kg=0.0,
        total_weight_kg=masonry_kg,
        swing_radius_m=0.0,
        brick_count=brick_count,
        courses=courses,
        slurry_dry_kg=slurry_kg,
        status="pass",
        notes=(
            f"Laid {spec.course_orientation} ({wythes} wythe); seal joints with "
            f"{SLURRY_CLAY_PARTS}:{SLURRY_GROG_PARTS} fireclay:grog wash.",
        ),
    )


def hinged_door_parts(
    *,
    x_hinge: float,
    x_latch: float,
    y_face: float,
    y_jamb: float,
    z_low: float,
    z_high: float,
    hinge_zs: tuple[float, ...],
    latch_zs: tuple[float, ...],
    hinge_length_m: float = 9.0 * IN,
    pin_diameter_m: float = 0.75 * IN,
    gasket_thickness_m: float = 0.0,
    clamp_bar: FlatBar | None = None,
    name_prefix: str = "door",
) -> list[KilnPart]:
    """Build detailed pin-and-barrel hinges, eccentric cam latches, clamp bar, and gasket."""
    parts: list[KilnPart] = []
    pin_r = pin_diameter_m / 2.0
    barrel_r = pin_r * 1.45
    hinge_y = y_face - barrel_r
    hinge_dir = -1.0 if x_latch > x_hinge else 1.0

    for i, hz in enumerate(hinge_zs, start=1):
        pin = cylinder_at(
            (x_hinge, hinge_y, hz - hinge_length_m / 2.0),
            (0.0, 0.0, 1.0),
            pin_r,
            hinge_length_m,
        )
        # Split barrel: lower/upper post barrels + center door-leaf barrel at y_face
        seg = hinge_length_m / 3.0
        b_bot = cylinder_at(
            (x_hinge, hinge_y, hz - hinge_length_m / 2.0),
            (0.0, 0.0, 1.0),
            barrel_r,
            seg - 0.002,
        )
        b_mid = cylinder_at(
            (x_hinge, hinge_y, hz - seg / 2.0),
            (0.0, 0.0, 1.0),
            barrel_r,
            seg - 0.002,
        )
        b_top = cylinder_at(
            (x_hinge, hinge_y, hz + hinge_length_m / 2.0 - seg + 0.002),
            (0.0, 0.0, 1.0),
            barrel_r,
            seg - 0.002,
        )
        strap_x0, strap_x1 = sorted((x_hinge, x_hinge - hinge_dir * 0.035))
        strap = box(
            (strap_x0, hinge_y - barrel_r * 0.4, hz - seg / 2.0),
            (strap_x1, y_face, hz + seg / 2.0),
        )
        hinge_solid = _fuse(pin, b_bot, b_mid, b_top, strap)
        parts.append(KilnPart(f"{name_prefix} hinge {i}", "hardware", "A36 steel", hinge_solid))

    cam_dir = 1.0 if x_latch > x_hinge else -1.0
    for i, lz in enumerate(latch_zs, start=1):
        # Eccentric cam latch anchored at y_face beside x_latch
        keeper_x0, keeper_x1 = sorted((x_latch, x_latch + cam_dir * 0.045))
        keeper = box((keeper_x0, y_face - 0.028, lz - 0.016), (keeper_x1, y_face, lz + 0.016))
        cam_x0, cam_x1 = sorted((x_latch - cam_dir * 0.020, x_latch + cam_dir * 0.030))
        cam = box((cam_x0, y_face - 0.044, lz - 0.012), (cam_x1, y_face - 0.028, lz + 0.012))
        handle = cylinder_at(
            (x_latch + cam_dir * 0.015, y_face - 0.036, lz + 0.012),
            (0.0, 0.0, 1.0),
            0.007,
            0.085,
        )
        parts.append(
            KilnPart(
                f"{name_prefix} cam latch {i}", "hardware", "A36 steel", _fuse(keeper, cam, handle)
            )
        )

    if clamp_bar is not None:
        bar_dir = -1.0 if x_latch > x_hinge else 1.0
        bx0 = x_latch + bar_dir * clamp_bar.width if bar_dir < 0 else x_latch
        bar = BarMember(
            f"{name_prefix} clamp bar",
            "door clamp bar",
            clamp_bar,
            (bx0, y_face - clamp_bar.thickness, z_low),
            "z",
            z_high - z_low,
            "y",
        )
        parts.append(KilnPart(bar.name, "steel", "A36 steel", bar.solid))

    if gasket_thickness_m > 0.0:
        gt = gasket_thickness_m
        gw = 0.038
        x0, x1 = sorted((x_hinge, x_latch))
        y0, y1 = y_jamb - gt, y_jamb
        g_left = box((x0, y0, z_low), (x0 + gw, y1, z_high))
        g_right = box((x1 - gw, y0, z_low), (x1, y1, z_high))
        g_top = box((x0, y0, z_high - gw), (x1, y1, z_high))
        g_bot = box((x0, y0, z_low), (x1, y1, z_low + gw))
        gasket = _fuse(g_left, g_top, g_right, g_bot)
        parts.append(KilnPart(f"{name_prefix} gasket", "gasket", "kaowool-blanket-8pcf", gasket))

    return parts


def double_hinged_door_parts(
    *,
    x_left: float,
    x_right: float,
    y_face: float,
    y_jamb: float,
    z_low: float,
    z_high: float,
    hinge_zs: tuple[float, ...],
    latch_zs: tuple[float, ...],
    clamp_bar: FlatBar,
    gasket_thickness_m: float = 0.0,
) -> list[KilnPart]:
    """Build left/right bi-parting hinged leaves hardware + center astragal clamp bar."""
    parts: list[KilnPart] = []
    parts.extend(
        hinged_door_parts(
            x_hinge=x_left,
            x_latch=-clamp_bar.width / 2.0,
            y_face=y_face,
            y_jamb=y_jamb,
            z_low=z_low,
            z_high=z_high,
            hinge_zs=hinge_zs,
            latch_zs=(),
            gasket_thickness_m=0.0,
            name_prefix="left leaf",
        )
    )
    parts.extend(
        hinged_door_parts(
            x_hinge=x_right,
            x_latch=clamp_bar.width / 2.0,
            y_face=y_face,
            y_jamb=y_jamb,
            z_low=z_low,
            z_high=z_high,
            hinge_zs=hinge_zs,
            latch_zs=(),
            gasket_thickness_m=0.0,
            name_prefix="right leaf",
        )
    )
    astragal = BarMember(
        "center astragal clamp",
        "door clamp bar",
        clamp_bar,
        (-clamp_bar.width / 2.0, y_face - clamp_bar.thickness, z_low),
        "z",
        z_high - z_low,
        "y",
    )
    parts.append(KilnPart(astragal.name, "steel", "A36 steel", astragal.solid))
    y_cam = y_face - clamp_bar.thickness
    for i, lz in enumerate(latch_zs, start=1):
        keeper = box((-0.025, y_cam - 0.024, lz - 0.015), (0.025, y_cam, lz + 0.015))
        handle = cylinder_at((0.0, y_cam - 0.014, lz + 0.015), (0.0, 0.0, 1.0), 0.007, 0.080)
        parts.append(
            KilnPart(f"center cam latch {i}", "hardware", "A36 steel", _fuse(keeper, handle))
        )
    if gasket_thickness_m > 0.0:
        gt = gasket_thickness_m
        gw = 0.038
        y0, y1 = y_jamb - gt, y_jamb
        gasket = _fuse(
            box((x_left, y0, z_low), (x_left + gw, y1, z_high)),
            box((x_left, y0, z_high - gw), (x_right, y1, z_high)),
            box((x_right - gw, y0, z_low), (x_right, y1, z_high)),
            box((x_left, y0, z_low), (x_right, y1, z_low + gw)),
        )
        parts.append(KilnPart("double door gasket", "gasket", "kaowool-blanket-8pcf", gasket))
    return parts


def trolley_door_parts(
    *,
    x_center: float,
    y_face: float,
    door_width_m: float,
    door_low_z: float,
    door_high_z: float,
    door_thickness_m: float,
    door_material: str,
    frame_section: Angle,
    rail_section: IBeam,
    rail_span_m: float,
    y_rail_shift: float = 0.0,
) -> list[KilnPart]:
    """Build an overhead I-beam trolley track, dual hanger straps, framed door leaf, and brick."""
    t = frame_section.thickness
    hw = door_width_m / 2.0
    parts: list[KilnPart] = []

    y_rail = y_face + y_rail_shift
    z_rail_c = door_high_z + t + 0.08 + rail_section.depth / 2.0
    rail = IBeamMember(
        "trolley track beam",
        "trolley rail",
        rail_section,
        (x_center - rail_span_m / 2.0, y_rail, z_rail_c),
        "x",
        rail_span_m,
    )
    parts.append(KilnPart(rail.name, "steel", "A36 steel", rail.solid))

    # Trolley door frame around brick leaf
    frame_members = (
        Member(
            "trolley left stile",
            "door frame",
            frame_section,
            (x_center - hw - t, y_face - t, door_low_z - t),
            "z",
            door_high_z - door_low_z + 2.0 * t,
            (1, 1),
        ),
        Member(
            "trolley right stile",
            "door frame",
            frame_section,
            (x_center + hw + t, y_face - t, door_low_z - t),
            "z",
            door_high_z - door_low_z + 2.0 * t,
            (-1, 1),
        ),
        Member(
            "trolley top rail",
            "door frame",
            frame_section,
            (x_center - hw - t + frame_section.leg, y_face - t, door_high_z + t),
            "x",
            2.0 * (hw + t - frame_section.leg),
            (1, -1),
        ),
        Member(
            "trolley bottom rail",
            "door frame",
            frame_section,
            (x_center - hw - t + frame_section.leg, y_face - t, door_low_z - t),
            "x",
            2.0 * (hw + t - frame_section.leg),
            (1, 1),
        ),
    )
    for fm in frame_members:
        parts.append(KilnPart(fm.name, "steel", "A36 steel", fm.solid))

    # Dual vertical hanger straps tying trolley track lower flange down onto trolley top rail
    strap_z0 = door_high_z + t
    strap_z1 = z_rail_c - rail_section.depth / 2.0
    for idx, sx in enumerate((-0.35 * door_width_m, 0.35 * door_width_m), start=1):
        cx = x_center + sx
        strap = box((cx - 0.025, y_face - t, strap_z0), (cx + 0.025, y_face, strap_z1))
        parts.append(KilnPart(f"trolley hanger {idx}", "hardware", "A36 steel", strap))

    # Door refractory panel
    leaf = box(
        (x_center - hw, y_face, door_low_z),
        (x_center + hw, y_face + door_thickness_m, door_high_z),
    )
    parts.append(KilnPart("trolley door leaf", "door", door_material, leaf))
    return parts
