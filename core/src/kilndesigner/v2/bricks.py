"""Pure-``KilnSpec`` brick layout, HWI ring/arch combination tables, and mortar estimates.

Loads the verified HarbisonWalker ring and arch combination tables from packaged
``kilndesigner/data/brick_tables.yaml`` when dimensions align with standard 4.5 in or 9 in
brickwork, and falls back to exact UR-28 circular-arc geometry and taper mixing for
arbitrary spans, diameters, and lining thicknesses. Estimates refractory mortar using BNZ
Materials' verified 200-400 lb per 1,000 9-in brick range (``blocked-items.md`` §6).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

import yaml

from kilndesigner.catenary import CatenaryCurve
from kilndesigner.library import Material, materials
from kilndesigner.v2.bom import (
    BRICK_HEIGHT_M,
    BRICK_LENGTH_M,
    BRICK_WIDTH_M,
    V2Bom,
    bom_from_spec,
)
from kilndesigner.v2.geometry import (
    GeometryPreview,
    PlanChamberPreview,
    SectionRoofPreview,
    geometry_preview_from_spec,
)
from kilndesigner.v2.spec import BagWallSpec, Band, ChamberSpec, KilnSpec, LayerSpec, LiningSpec

INCH_M = 0.0254
BRICK_HEIGHT_2_5_M = BRICK_HEIGHT_M  # 2.5 in (0.0635 m)
BRICK_HEIGHT_3_0_M = 3.0 * INCH_M  # 3.0 in (0.0762 m)

# BNZ Materials refractory mortars data sheet (blocked-items.md §6):
# 200-400 lb per 1,000 standard 9 x 4.5 x 2.5 in brick.
LB_TO_KG = 0.45359237
MORTAR_LB_PER_1000_LO = 200.0
MORTAR_LB_PER_1000_HI = 400.0
MORTAR_KG_PER_1000_LO = MORTAR_LB_PER_1000_LO * LB_TO_KG  # 90.718474 kg
MORTAR_KG_PER_1000_HI = MORTAR_LB_PER_1000_HI * LB_TO_KG  # 181.436948 kg
MORTAR_BAG_KG = 25.0
MORTAR_REFERENCE = (
    "BNZ Materials refractory mortars data sheet (200-400 lb per 1,000 9-in brick; "
    "docs/research/blocked-items.md §6)"
)

_BRICK_KINDS = frozenset({"insulating_firebrick", "dense_firebrick", "building_brick", "stone"})
_NON_BRICK_KEYWORDS = (
    "fibre",
    "fiber",
    "blanket",
    "board",
    "castable",
    "concrete",
    "earth",
    "clay",
    "mud",
    "plaster",
    "steel",
    "shell",
    "ramming",
    "paper",
    "straw",
)
_BRICK_KEYWORDS = (
    "brick",
    "ifb",
    "firebrick",
    "fireclay",
    "mullite",
    "alumina",
    "silica",
    "grog",
    "arch",
    "wedge",
    "jm",
    "k-2",
    "k2",
)
_RECT_FACE_KEYS = frozenset({"left", "right", "front", "back"})

# Standard HarbisonWalker 9-in brick taper families: (shape_name, thin_end_in) ascending.
_TAPER_FAMILIES: dict[tuple[float, float], tuple[tuple[str, float], ...]] = {
    (4.5, 2.5): (
        ("No. 3 arch", 1.0),
        ("No. 2 arch", 1.75),
        ("No. 1 arch", 2.125),
        ("Straight", 2.5),
    ),
    (4.5, 3.0): (
        ("No. 4 arch", 1.0),
        ("No. 3 arch", 2.0),
        ("No. 2 arch", 2.5),
        ("No. 1 arch", 2.75),
        ("Straight", 3.0),
    ),
    (9.0, 2.5): (
        ("No. 2 wedge", 1.5),
        ("No. 1 wedge", 1.875),
        ("No. 1-X wedge", 2.25),
        ("Straight", 2.5),
    ),
    (9.0, 3.0): (
        ("No. 3 wedge", 2.0),
        ("No. 2 wedge", 2.5),
        ("No. 1 wedge", 2.75),
        ("Straight", 3.0),
    ),
}

# Metadata for packaged ring tables: id -> (lining_in, brick_thickness_in, kind)
_RING_TABLE_META: dict[str, tuple[float, float, str]] = {
    "ir26-lining-4.5in-arch-brick-2.5in": (4.5, 2.5, "arch"),
    "ir27-28-lining-9in-wedge-brick-2.5in": (9.0, 2.5, "wedge"),
    "ir29-lining-4.5in-arch-brick-3in": (4.5, 3.0, "arch"),
    "ir30-lining-4.5in-circle-brick-3in": (4.5, 3.0, "circle"),
    "ir34-36-lining-9in-wedge-brick-3in": (9.0, 3.0, "wedge"),
    "ir36-37-lining-9in-key-brick-3in-9x4.5x3": (9.0, 3.0, "key"),
    "ir37-38-lining-9in-key-brick-3in-9x6x3": (9.0, 3.0, "key-6in"),
}


@dataclass(frozen=True)
class ArchBrickSchedule:
    """Brick combination schedule and UR-28 geometry for one sprung or barrel arch."""

    name: str
    profile: str | None
    span_m: float
    rise_m: float
    thickness_m: float
    inside_radius_m: float
    central_angle_deg: float
    skewback_angle_deg: float
    arch_length_m: float
    bricks_per_ring: dict[str, int]
    total_per_ring: int
    ring_count: int
    total_bricks: int
    source_table: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this arch brick schedule to a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "profile": self.profile,
            "span_m": self.span_m,
            "rise_m": self.rise_m,
            "thickness_m": self.thickness_m,
            "inside_radius_m": self.inside_radius_m,
            "central_angle_deg": self.central_angle_deg,
            "skewback_angle_deg": self.skewback_angle_deg,
            "arch_length_m": self.arch_length_m,
            "bricks_per_ring": dict(self.bricks_per_ring),
            "total_per_ring": self.total_per_ring,
            "ring_count": self.ring_count,
            "total_bricks": self.total_bricks,
            "source_table": self.source_table,
        }


@dataclass(frozen=True)
class RingBrickSchedule:
    """Circular wall brick combination schedule by course for a cylindrical lining."""

    name: str
    inside_diameter_m: float
    thickness_m: float
    counts_per_course: dict[str, int]
    total_per_course: int
    courses: int
    total_bricks: int
    source_table: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this ring brick schedule to a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "inside_diameter_m": self.inside_diameter_m,
            "thickness_m": self.thickness_m,
            "counts_per_course": dict(self.counts_per_course),
            "total_per_course": self.total_per_course,
            "courses": self.courses,
            "total_bricks": self.total_bricks,
            "source_table": self.source_table,
        }


@dataclass(frozen=True)
class CourseLayout:
    """Course-by-course masonry layout for one chamber wall, partition wall, or bag wall."""

    part: str
    width_or_circumference_m: float
    height_m: float
    brick_length_m: float
    course_height_m: float
    courses: int
    bricks_per_course: int
    bond: str
    total_bricks: int

    def to_dict(self) -> dict[str, Any]:
        """Serialize this course layout to a JSON-compatible dictionary."""
        return {
            "part": self.part,
            "width_or_circumference_m": self.width_or_circumference_m,
            "height_m": self.height_m,
            "brick_length_m": self.brick_length_m,
            "course_height_m": self.course_height_m,
            "courses": self.courses,
            "bricks_per_course": self.bricks_per_course,
            "bond": self.bond,
            "total_bricks": self.total_bricks,
        }


@dataclass(frozen=True)
class MortarEstimate:
    """Verified BNZ refractory mortar quantity estimate for the masonry brick count."""

    brick_count: int
    mortar_kg_lo: float
    mortar_kg_hi: float
    bags_25kg_lo: int
    bags_25kg_hi: int
    reference: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this mortar estimate to a JSON-compatible dictionary."""
        return {
            "brick_count": self.brick_count,
            "mortar_kg_lo": self.mortar_kg_lo,
            "mortar_kg_hi": self.mortar_kg_hi,
            "bags_25kg_lo": self.bags_25kg_lo,
            "bags_25kg_hi": self.bags_25kg_hi,
            "reference": self.reference,
        }


@dataclass(frozen=True)
class V2BrickSchedule:
    """Complete shop-floor masonry brick & mortar schedule for a ``KilnSpec``."""

    id: str
    name: str
    arches: tuple[ArchBrickSchedule, ...]
    rings: tuple[RingBrickSchedule, ...]
    courses: tuple[CourseLayout, ...]
    mortar: MortarEstimate
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full brick schedule to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "arches": [a.to_dict() for a in self.arches],
            "rings": [r.to_dict() for r in self.rings],
            "courses": [c.to_dict() for c in self.courses],
            "mortar": self.mortar.to_dict(),
            "notes": list(self.notes),
        }


@cache
def load_brick_tables() -> dict[str, Any]:
    """Load packaged HarbisonWalker ring and arch tables from ``data/brick_tables.yaml``."""
    text = (
        resources.files("kilndesigner.data")
        .joinpath("brick_tables.yaml")
        .read_text(encoding="utf-8")
    )
    loaded: Any = yaml.safe_load(text)
    if not isinstance(loaded, dict):  # pragma: no cover - defensive guard on packaged YAML
        raise ValueError("packaged brick_tables.yaml must deserialize to a mapping")
    return loaded


def estimate_mortar(brick_count: int) -> MortarEstimate:
    """Estimate BNZ refractory mortar mass and 25 kg bags for ``brick_count`` 9-in bricks."""
    if brick_count < 0:
        raise ValueError(f"brick_count must be non-negative, got {brick_count}")
    if brick_count == 0:
        return MortarEstimate(
            brick_count=0,
            mortar_kg_lo=0.0,
            mortar_kg_hi=0.0,
            bags_25kg_lo=0,
            bags_25kg_hi=0,
            reference=MORTAR_REFERENCE,
        )
    scale = brick_count / 1000.0
    kg_lo = scale * MORTAR_KG_PER_1000_LO
    kg_hi = scale * MORTAR_KG_PER_1000_HI
    return MortarEstimate(
        brick_count=brick_count,
        mortar_kg_lo=kg_lo,
        mortar_kg_hi=kg_hi,
        bags_25kg_lo=math.ceil(kg_lo / MORTAR_BAG_KG),
        bags_25kg_hi=math.ceil(kg_hi / MORTAR_BAG_KG),
        reference=MORTAR_REFERENCE,
    )


def _band_point(band: Band | None) -> float | None:
    if band is None:
        return None
    if band.nominal is not None:
        return float(band.nominal) if math.isfinite(band.nominal) else None
    if math.isfinite(band.lo) and math.isfinite(band.hi):
        return float(band.point)
    return None


def _band_positive(band: Band | None) -> float | None:
    val = _band_point(band)
    return val if val is not None and val > 0.0 else None


def _mix_taper_bricks(
    *,
    theta_rad: float,
    inside_radius_in: float,
    lining_in: float,
    brick_thickness_in: float,
    taper_family: tuple[tuple[str, float], ...] | None,
) -> tuple[dict[str, int], int]:
    """Compute brick counts for a circular arc or ring using UR-28 taper mixing + HWI 0.1 rule."""
    outside_arc_in = theta_rad * (inside_radius_in + lining_in)
    inside_arc_in = theta_rad * inside_radius_in
    total = max(1, math.ceil(outside_arc_in / brick_thickness_in - 0.1))
    if taper_family is None:
        t_in_req = brick_thickness_in * inside_radius_in / (inside_radius_in + lining_in)
        label = f"Custom taper ({lining_in:.1f} in, {t_in_req:.2f}-{brick_thickness_in:.1f} in)"
        return {label: total}, total

    t_req = inside_arc_in / total
    if t_req >= brick_thickness_in - 1e-9:
        return {"Straight": total}, total

    tightest_name, tightest_in = taper_family[0]
    if t_req < tightest_in - 1e-9:
        return {f"{tightest_name} (cut {t_req:.2f} in)": total}, total

    for (name_lo, t_lo), (name_hi, t_hi) in itertools.pairwise(taper_family):
        if t_lo - 1e-9 <= t_req <= t_hi + 1e-9:
            if name_hi == "Straight":
                n_lo = min(total, max(0, round((theta_rad * lining_in) / (t_hi - t_lo))))
                n_hi = total - n_lo
            else:
                n_hi = max(0, min(total, round((inside_arc_in - total * t_lo) / (t_hi - t_lo))))
                n_lo = total - n_hi
            counts: dict[str, int] = {}
            if n_lo > 0:
                counts[name_lo] = n_lo
            if n_hi > 0:
                counts[name_hi] = n_hi
            return counts, total

    return {"Straight": total}, total  # pragma: no cover - defensive fallback


def _select_taper_family(
    lining_in: float, brick_thickness_in: float
) -> tuple[tuple[str, float], ...] | None:
    for (std_lin, std_brick), fam in _TAPER_FAMILIES.items():
        if abs(lining_in - std_lin) <= 0.35 and abs(brick_thickness_in - std_brick) <= 0.15:
            return fam
    return None


def _match_hwi_arch_row(
    *,
    span_in: float,
    rise_in: float,
    thickness_in: float,
    brick_thickness_in: float,
) -> tuple[str, dict[str, int], int] | None:
    if abs(brick_thickness_in - 3.0) > 0.15 or span_in <= 0.0:
        return None
    if abs(thickness_in - 4.5) > 0.25 and abs(thickness_in - 9.0) > 0.35:
        return None
    rise_per_ft = rise_in / (span_in / 12.0)
    tables = load_brick_tables()
    for table in tables.get("arches", ()):
        if abs(float(table["arch_thickness_in"]) - thickness_in) > 0.35:
            continue
        if abs(float(table["rise_in_per_ft"]) - rise_per_ft) > 0.03:
            continue
        best_row: dict[str, Any] | None = None
        best_diff = float("inf")
        for row in table["rows"]:
            diff = abs(float(row["span_in"]) - span_in)
            if diff <= 0.25 and diff < best_diff:
                best_diff = diff
                best_row = row
        if best_row is not None:
            counts = {str(k): int(v) for k, v in best_row["counts"].items()}
            return str(table["id"]), counts, int(best_row["total"])
    return None


def _match_hwi_ring_row(
    *,
    inside_in: float,
    thickness_in: float,
    brick_thickness_in: float,
    prefer_circle_brick: bool,
) -> tuple[str, dict[str, int], int] | None:
    tables = load_brick_tables()
    target_kind = "circle" if prefer_circle_brick else ("arch" if thickness_in < 6.75 else "wedge")
    for table in tables.get("rings", ()):
        meta = _RING_TABLE_META.get(str(table["id"]))
        if meta is None:  # pragma: no cover - future table entries
            continue
        std_lin, std_brick, kind = meta
        if abs(std_lin - thickness_in) > 0.35 or abs(std_brick - brick_thickness_in) > 0.15:
            continue
        if kind != target_kind:
            continue
        best_row: dict[str, Any] | None = None
        best_diff = float("inf")
        for row in table["rows"]:
            diff = abs(float(row["inside_in"]) - inside_in)
            if diff <= 0.25 and diff < best_diff:
                best_diff = diff
                best_row = row
        if best_row is not None:
            counts = {str(k): int(v) for k, v in best_row["counts"].items()}
            return str(table["id"]), counts, int(best_row["total"])
    return None


def arch_brick_schedule(
    *,
    name: str,
    span_m: float,
    rise_m: float,
    thickness_m: float,
    run_length_m: float = BRICK_WIDTH_M,
    profile: str | None = "circular-segment",
    brick_thickness_in: float = 3.0,
) -> ArchBrickSchedule:
    """Compute brick counts and UR-28 arch geometry for one sprung or barrel arch."""
    if span_m <= 0.0 or rise_m <= 0.0 or thickness_m <= 0.0:
        raise ValueError("arch span_m, rise_m, and thickness_m must all be positive")

    if profile in ("stilted", "round-head-on-legs") and rise_m > 0.5 * span_m:
        inside_radius_m = 0.5 * span_m
        theta_rad = math.pi
        arch_length_m = math.pi * inside_radius_m
    elif profile == "catenary":
        inside_radius_m = (span_m * span_m) / (8.0 * rise_m) + 0.5 * rise_m
        theta_rad = 4.0 * math.atan2(2.0 * rise_m, span_m)
        arch_length_m = CatenaryCurve(span=span_m, height=rise_m).arc_length
    else:
        inside_radius_m = (span_m * span_m) / (8.0 * rise_m) + 0.5 * rise_m
        theta_rad = 4.0 * math.atan2(2.0 * rise_m, span_m)
        arch_length_m = inside_radius_m * theta_rad

    central_angle_deg = math.degrees(theta_rad)
    skewback_angle_deg = max(0.0, 90.0 - 0.5 * central_angle_deg)

    span_in = span_m / INCH_M
    rise_in = rise_m / INCH_M
    thick_in = thickness_m / INCH_M
    inside_r_in = inside_radius_m / INCH_M

    matched = (
        None
        if profile == "catenary"
        else _match_hwi_arch_row(
            span_in=span_in,
            rise_in=rise_in,
            thickness_in=thick_in,
            brick_thickness_in=brick_thickness_in,
        )
    )
    if matched is not None:
        source_table, bricks_per_ring, total_per_ring = matched
    else:
        family = _select_taper_family(thick_in, brick_thickness_in)
        if profile == "catenary":
            # Distribute arch bricks along the catenary arc length using UR-28 curvature.
            effective_r_in = (arch_length_m / INCH_M) / max(theta_rad, 1e-6)
        else:
            effective_r_in = inside_r_in
        bricks_per_ring, total_per_ring = _mix_taper_bricks(
            theta_rad=theta_rad,
            inside_radius_in=effective_r_in,
            lining_in=thick_in,
            brick_thickness_in=brick_thickness_in,
            taper_family=family,
        )
        source_table = "UR-28 taper fallback"

    ring_count = max(1, math.ceil(run_length_m / BRICK_WIDTH_M)) if run_length_m > 0.0 else 1
    return ArchBrickSchedule(
        name=name,
        profile=profile,
        span_m=span_m,
        rise_m=rise_m,
        thickness_m=thickness_m,
        inside_radius_m=inside_radius_m,
        central_angle_deg=central_angle_deg,
        skewback_angle_deg=skewback_angle_deg,
        arch_length_m=arch_length_m,
        bricks_per_ring=bricks_per_ring,
        total_per_ring=total_per_ring,
        ring_count=ring_count,
        total_bricks=total_per_ring * ring_count,
        source_table=source_table,
    )


def ring_brick_schedule(
    *,
    name: str,
    inside_diameter_m: float,
    thickness_m: float,
    height_m: float,
    brick_height_m: float = BRICK_HEIGHT_2_5_M,
    prefer_circle_brick: bool = False,
) -> RingBrickSchedule:
    """Compute per-course and total brick counts for a circular lining ring."""
    if inside_diameter_m <= 0.0 or thickness_m <= 0.0 or height_m <= 0.0:
        raise ValueError("ring inside_diameter_m, thickness_m, and height_m must be positive")
    inside_in = inside_diameter_m / INCH_M
    thick_in = thickness_m / INCH_M
    brick_h_in = brick_height_m / INCH_M

    matched = _match_hwi_ring_row(
        inside_in=inside_in,
        thickness_in=thick_in,
        brick_thickness_in=brick_h_in,
        prefer_circle_brick=prefer_circle_brick,
    )
    if matched is not None:
        source_table, counts_per_course, total_per_course = matched
    else:
        family = _select_taper_family(thick_in, brick_h_in)
        counts_per_course, total_per_course = _mix_taper_bricks(
            theta_rad=2.0 * math.pi,
            inside_radius_in=0.5 * inside_in,
            lining_in=thick_in,
            brick_thickness_in=brick_h_in,
            taper_family=family,
        )
        source_table = "UR-28 taper fallback"

    courses = max(1, math.ceil(height_m / brick_height_m))
    return RingBrickSchedule(
        name=name,
        inside_diameter_m=inside_diameter_m,
        thickness_m=thickness_m,
        counts_per_course=counts_per_course,
        total_per_course=total_per_course,
        courses=courses,
        total_bricks=total_per_course * courses,
        source_table=source_table,
    )


def _resolve_material(
    layer: LayerSpec, mats: Mapping[str, Material]
) -> tuple[str, Material | None]:
    if layer.library is not None and layer.library in mats:
        return layer.library, mats[layer.library]
    if layer.material in mats:
        return layer.material, mats[layer.material]
    return layer.library or layer.mix or layer.material or "unspecified", None


def _is_brick_layer(layer: LayerSpec, mats: Mapping[str, Material]) -> tuple[bool, str]:
    mat_label, mat_obj = _resolve_material(layer, mats)
    if mat_obj is not None:
        return (mat_obj.kind in _BRICK_KINDS), f"{mat_label} ({mat_obj.kind})"
    if layer.mix is not None:
        return False, f"{mat_label} (castable mix)"
    lower = mat_label.lower()
    if any(kw in lower for kw in _NON_BRICK_KEYWORDS):
        return False, mat_label
    if any(kw in lower for kw in _BRICK_KEYWORDS):
        return True, mat_label
    return False, mat_label


def _iter_resolved_layers(lining: LiningSpec) -> list[tuple[str, LayerSpec, float]]:
    out: list[tuple[str, LayerSpec, float]] = []
    if not lining.layers:
        total_t = _band_positive(lining.total_thickness)
        if total_t is not None:
            synthetic = LayerSpec(
                material=lining.name,
                library=None,
                mix=None,
                thickness=Band(total_t, total_t, total_t),
                role=None,
                bonded=None,
            )
            out.append((lining.name, synthetic, total_t))
        return out

    for idx, layer in enumerate(lining.layers):
        t = _band_positive(layer.thickness)
        if t is None and len(lining.layers) == 1:
            t = _band_positive(lining.total_thickness)
        if t is not None:
            suffix = lining.name if len(lining.layers) == 1 else f"{lining.name}.layer[{idx}]"
            out.append((suffix, layer, t))
    return out


def _polyline_length(pts: Sequence[tuple[float, float]]) -> float:
    return sum(math.dist(p0, p1) for p0, p1 in itertools.pairwise(pts))


def _chamber_wall_length(ch_prev: PlanChamberPreview, faces: tuple[str, ...]) -> float:
    full_perim = _polyline_length(ch_prev.polygon)
    if not faces or any(f in ("all", "wall", "walls") for f in faces):
        return full_perim
    if (
        ch_prev.plan in (None, "rectangle", "square")
        and ch_prev.length_m is not None
        and ch_prev.width_m is not None
        and any(f in _RECT_FACE_KEYS for f in faces)
    ):
        total = 0.0
        for face in faces:
            if face in ("left", "right"):
                total += ch_prev.length_m
            elif face in ("front", "back"):
                total += ch_prev.width_m
        if total > 0.0:
            return total
    return full_perim


def _chamber_wall_height(
    spec: KilnSpec, ch: ChamberSpec, ch_prev: PlanChamberPreview, lin: LiningSpec
) -> float | None:
    zf = _band_point(lin.z_from)
    zt = _band_point(lin.z_to)
    if zf is not None and zt is not None and zt > zf:
        return zt - zf
    if ch_prev.z_top is not None and ch_prev.z_top > ch_prev.z_floor:
        return ch_prev.z_top - ch_prev.z_floor
    return _band_positive(spec.chamber_height(ch.name))


def _course_layout_for_wall(
    part: str,
    length_m: float,
    height_m: float,
    thickness_m: float,
) -> CourseLayout:
    courses = max(1, math.ceil(height_m / BRICK_HEIGHT_2_5_M))
    wythes = max(1, round(thickness_m / BRICK_WIDTH_M))
    bricks_per_course = max(1, math.ceil(length_m / BRICK_LENGTH_M)) * wythes
    bond = "running" if wythes == 1 else "running/header"
    return CourseLayout(
        part=part,
        width_or_circumference_m=length_m,
        height_m=height_m,
        brick_length_m=BRICK_LENGTH_M,
        course_height_m=BRICK_HEIGHT_2_5_M,
        courses=courses,
        bricks_per_course=bricks_per_course,
        bond=bond,
        total_bricks=courses * bricks_per_course,
    )


def _process_chamber_masonry(
    spec: KilnSpec,
    ch_prev_map: Mapping[str, PlanChamberPreview],
    mats: Mapping[str, Material],
    rings_out: list[RingBrickSchedule],
    courses_out: list[CourseLayout],
    notes_out: list[str],
) -> None:
    for ch in spec.chambers:
        ch_prev = ch_prev_map.get(ch.name)
        if ch_prev is None:
            notes_out.append(f"{ch.name}: missing plan geometry; skipped wall course layout")
            continue

        cum_ring_t = 0.0
        for w in ch.walls:
            wall_len = _chamber_wall_length(ch_prev, w.faces)
            wall_h = _chamber_wall_height(spec, ch, ch_prev, w)
            if wall_len <= 0.0 or wall_h is None or wall_h <= 0.0:
                notes_out.append(f"{ch.name}.walls.{w.name}: missing length/height; skipped")
                continue

            is_full_circle = (
                ch_prev.plan == "circle"
                and ch_prev.diameter_m is not None
                and ch_prev.diameter_m > 0.0
                and (not w.faces or any(f in ("all", "wall", "walls") for f in w.faces))
            )
            for label, layer, t in _iter_resolved_layers(w):
                part = f"{ch.name}.walls.{label}"
                is_brick, desc = _is_brick_layer(layer, mats)
                if not is_brick:
                    notes_out.append(f"{part}: non-brick layer ({desc}); skipped masonry layout")
                    if is_full_circle:
                        cum_ring_t += t
                    continue
                if is_full_circle and ch_prev.diameter_m is not None:
                    d_in = ch_prev.diameter_m + 2.0 * cum_ring_t
                    ring = ring_brick_schedule(
                        name=part,
                        inside_diameter_m=d_in,
                        thickness_m=t,
                        height_m=wall_h,
                    )
                    rings_out.append(ring)
                    courses_out.append(
                        CourseLayout(
                            part=part,
                            width_or_circumference_m=math.pi * d_in,
                            height_m=wall_h,
                            brick_length_m=BRICK_LENGTH_M,
                            course_height_m=BRICK_HEIGHT_2_5_M,
                            courses=ring.courses,
                            bricks_per_course=ring.total_per_course,
                            bond="radial ring",
                            total_bricks=ring.total_bricks,
                        )
                    )
                    cum_ring_t += t
                else:
                    courses_out.append(_course_layout_for_wall(part, wall_len, wall_h, t))


def _process_roof_arches(
    spec: KilnSpec,
    ch_prev_map: Mapping[str, PlanChamberPreview],
    rf_prev_map: Mapping[str, SectionRoofPreview],
    mats: Mapping[str, Material],
    arches_out: list[ArchBrickSchedule],
    notes_out: list[str],
) -> None:
    all_chambers = list(ch_prev_map.values())
    for rf in spec.roofs:
        if rf.form == "dome":
            notes_out.append(
                f"{rf.name}: dome roof uses 2-D ring/conical courses rather than barrel arch "
                "rings (HWI arch tables apply to sprung vaults only)"
            )
            continue
        if rf.form != "vault":
            continue

        covered = [ch_prev_map[name] for name in rf.over if name in ch_prev_map]
        if not covered and not rf.over and len(all_chambers) == 1:
            covered = [all_chambers[0]]

        rf_prev = rf_prev_map.get(rf.name)
        span_m = rf_prev.span_m if rf_prev is not None else None
        rise_m = rf_prev.rise_m if rf_prev is not None else _band_point(rf.rise)
        if span_m is None or span_m <= 0.0 or rise_m is None or rise_m <= 0.0:
            notes_out.append(f"{rf.name}: missing vault span or rise; skipped arch brick schedule")
            continue

        x_span = (
            max(ch.x_max for ch in covered) - min(ch.x_min for ch in covered) if covered else span_m
        )
        y_span = max((ch.y_max - ch.y_min) for ch in covered) if covered else span_m
        if rf.spans == "along" or (
            rf.spans is None and len(covered) <= 1 and abs(span_m - x_span) < 1e-6
        ):
            run_length_m = y_span if y_span > 0.0 else BRICK_WIDTH_M
        else:
            run_length_m = x_span if x_span > 0.0 else BRICK_WIDTH_M

        cum_t = 0.0
        for lin in rf.linings:
            for label, layer, t in _iter_resolved_layers(lin):
                arch_name = (
                    rf.name if len(rf.linings) == 1 and label == lin.name else f"{rf.name}.{label}"
                )
                is_brick, desc = _is_brick_layer(layer, mats)
                if not is_brick:
                    notes_out.append(f"{arch_name}: non-brick roof layer ({desc}); skipped arch")
                    cum_t += t
                    continue
                eff_span = span_m + 2.0 * cum_t
                eff_rise = rise_m + cum_t
                arch = arch_brick_schedule(
                    name=arch_name,
                    span_m=eff_span,
                    rise_m=eff_rise,
                    thickness_m=t,
                    run_length_m=run_length_m,
                    profile=rf.profile,
                )
                arches_out.append(arch)
                if rf.profile == "catenary":
                    notes_out.append(
                        f"{arch_name}: catenary profile quantified using true catenary arc length "
                        f"({arch.arch_length_m:.3f} m) with UR-28 equivalent taper"
                    )
                cum_t += t


def _process_extra_walls(
    spec: KilnSpec,
    ch_prev_map: Mapping[str, PlanChamberPreview],
    mats: Mapping[str, Material],
    rings_out: list[RingBrickSchedule],
    courses_out: list[CourseLayout],
    notes_out: list[str],
) -> None:
    for w in spec.walls:
        x0, x1 = _band_point(w.x_from), _band_point(w.x_to)
        y0, y1 = _band_point(w.y_from), _band_point(w.y_to)
        length: float | None = None
        if x0 is not None and x1 is not None and y0 is not None and y1 is not None:
            dist = math.hypot(x1 - x0, y1 - y0)
            length = dist if dist > 0.0 else None
        elif x0 is not None and x1 is not None and abs(x1 - x0) > 0.0:
            length = abs(x1 - x0)
        elif y0 is not None and y1 is not None and abs(y1 - y0) > 0.0:
            length = abs(y1 - y0)
        else:
            for ch_name in w.between:
                if ch_name in ch_prev_map:
                    ch_p = ch_prev_map[ch_name]
                    cand = ch_p.width_m if w.runs == "across" else (ch_p.length_m or ch_p.width_m)
                    if cand is not None and cand > 0.0:
                        length = cand
                        break

        zf = _band_point(w.z_foot) if w.z_foot is not None else _band_point(w.lining.z_from)
        zt = _band_point(w.z_top) if w.z_top is not None else _band_point(w.lining.z_to)
        height = (zt - zf) if (zf is not None and zt is not None and zt > zf) else None
        if height is None:
            for ch_name in w.between:
                if ch_name in ch_prev_map:
                    ch_p = ch_prev_map[ch_name]
                    if ch_p.z_top is not None and ch_p.z_top > ch_p.z_floor:
                        height = ch_p.z_top - ch_p.z_floor
                        break

        if length is None or length <= 0.0 or height is None or height <= 0.0:
            notes_out.append(f"{w.name}: separating wall geometry incomplete; skipped")
            continue

        resolved = _iter_resolved_layers(w.lining)
        if not resolved and (fb_t := _band_positive(w.thickness)) is not None:
            resolved = [
                (
                    w.name,
                    LayerSpec(w.lining.name, None, None, Band(fb_t, fb_t, fb_t), None, None),
                    fb_t,
                )
            ]
        for label, layer, t in resolved:
            part = w.name if label == w.lining.name or label == w.name else f"{w.name}.{label}"
            is_brick, desc = _is_brick_layer(layer, mats)
            if not is_brick:
                notes_out.append(f"{part}: non-brick layer ({desc}); skipped")
                continue
            courses_out.append(_course_layout_for_wall(part, length, height, t))

    for bw in spec.bag_walls:
        _process_single_bag_wall(bw, mats, rings_out, courses_out, notes_out)


def _process_single_bag_wall(
    bw: BagWallSpec,
    mats: Mapping[str, Material],
    rings_out: list[RingBrickSchedule],
    courses_out: list[CourseLayout],
    notes_out: list[str],
) -> None:
    thick = _band_positive(bw.thickness)
    zf, zt = _band_point(bw.z_foot), _band_point(bw.z_top)
    height = _band_positive(bw.height) or (
        zt - zf if zf is not None and zt is not None and zt > zf else None
    )
    if thick is None or height is None or height <= 0.0:
        return
    mat_name = bw.material or "dense_firebrick"
    layer = LayerSpec(
        material=mat_name,
        library=mat_name if mat_name in mats else None,
        mix=None,
        thickness=Band(thick, thick, thick),
        role=bw.role or "bag-wall",
        bonded=None,
    )
    is_brick, desc = _is_brick_layer(layer, mats)
    if not is_brick:
        notes_out.append(f"{bw.name}: non-brick bag wall ({desc}); skipped")
        return

    if bw.plan == "ring":
        rad = _band_positive(bw.radius)
        if rad is not None:
            ring = ring_brick_schedule(
                name=bw.name,
                inside_diameter_m=2.0 * rad,
                thickness_m=thick,
                height_m=height,
            )
            rings_out.append(ring)
            courses_out.append(
                CourseLayout(
                    part=bw.name,
                    width_or_circumference_m=2.0 * math.pi * rad,
                    height_m=height,
                    brick_length_m=BRICK_LENGTH_M,
                    course_height_m=BRICK_HEIGHT_2_5_M,
                    courses=ring.courses,
                    bricks_per_course=ring.total_per_course,
                    bond="radial ring",
                    total_bricks=ring.total_bricks,
                )
            )
        return

    x0, x1 = _band_point(bw.x_from), _band_point(bw.x_to)
    y0, y1 = _band_point(bw.y_from), _band_point(bw.y_to)
    length: float | None = None
    if x0 is not None and x1 is not None and abs(x1 - x0) > 0.0:
        length = abs(x1 - x0)
    elif y0 is not None and y1 is not None and abs(y1 - y0) > 0.0:
        length = abs(y1 - y0)
    if length is not None:
        courses_out.append(_course_layout_for_wall(bw.name, length, height, thick))


def bricks_from_spec(
    spec: KilnSpec,
    *,
    preview: GeometryPreview | None = None,
    bom: V2Bom | None = None,
) -> V2BrickSchedule:
    """Build a complete arch, ring, course, and mortar schedule from a ``KilnSpec``."""
    mats = materials()
    geom = preview if preview is not None else geometry_preview_from_spec(spec)
    resolved_bom = bom if bom is not None else bom_from_spec(spec, preview=geom)

    ch_prev_map = {ch.name: ch for ch in geom.chambers}
    rf_prev_map = {rf.name: rf for rf in geom.roofs}

    arches_out: list[ArchBrickSchedule] = []
    rings_out: list[RingBrickSchedule] = []
    courses_out: list[CourseLayout] = []
    notes_out: list[str] = []

    _process_chamber_masonry(spec, ch_prev_map, mats, rings_out, courses_out, notes_out)
    _process_roof_arches(spec, ch_prev_map, rf_prev_map, mats, arches_out, notes_out)
    _process_extra_walls(spec, ch_prev_map, mats, rings_out, courses_out, notes_out)

    scheduled_total = sum(a.total_bricks for a in arches_out) + sum(
        c.total_bricks for c in courses_out
    )
    brick_count = resolved_bom.total_bricks if resolved_bom.total_bricks > 0 else scheduled_total
    mortar = estimate_mortar(brick_count)

    return V2BrickSchedule(
        id=spec.id,
        name=spec.name,
        arches=tuple(arches_out),
        rings=tuple(rings_out),
        courses=tuple(courses_out),
        mortar=mortar,
        notes=tuple(notes_out),
    )


__all__ = [
    "BRICK_HEIGHT_2_5_M",
    "BRICK_HEIGHT_3_0_M",
    "BRICK_LENGTH_M",
    "BRICK_WIDTH_M",
    "INCH_M",
    "MORTAR_KG_PER_1000_HI",
    "MORTAR_KG_PER_1000_LO",
    "MORTAR_REFERENCE",
    "ArchBrickSchedule",
    "CourseLayout",
    "MortarEstimate",
    "RingBrickSchedule",
    "V2BrickSchedule",
    "arch_brick_schedule",
    "bricks_from_spec",
    "estimate_mortar",
    "load_brick_tables",
    "ring_brick_schedule",
]
