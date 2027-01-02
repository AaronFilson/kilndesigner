"""Internal pure-Python ``KilnSpec`` structural envelope extractor.

Extracts SI-meter plan (x-y) and cross-section (x-z) structural envelope bounds, polygons,
arch/dome intrados & extrados curves, and dimension callouts directly from ``KilnSpec`` for
downstream v2 solvers and schedules (not a public 2D/3D procedural drawing preview API).
Does not import v1 geometry, OpenCascade, or surface packages; missing or unbounded fields
are handled gracefully without raising.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

from kilndesigner.catenary import CatenaryCurve
from kilndesigner.v2.spec import (
    BagWallSpec,
    Band,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    FireboxSpec,
    KilnSpec,
    LiningSpec,
    OutlineSegmentSpec,
    RoofSpec,
)

_CIRCLE_STEPS = 32
_ARC_STEPS = 32
_OUTLINE_ARC_STEPS = 12


@dataclass(frozen=True)
class WallLayerPreview:
    """One lining layer in a chamber wall or roof section."""

    material: str
    role: str | None
    thickness_m: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "material": self.material,
            "role": self.role,
            "thickness_m": self.thickness_m,
        }


@dataclass(frozen=True)
class PlanChamberPreview:
    """Resolved 2D plan footprint and elevation summary for one chamber."""

    name: str
    plan: str | None
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_floor: float
    z_top: float | None
    width_m: float | None
    length_m: float | None
    diameter_m: float | None
    sides: int | None
    polygon: tuple[tuple[float, float], ...]
    wall_layers: tuple[WallLayerPreview, ...]
    wall_front_m: float = 0.0
    wall_back_m: float = 0.0
    wall_left_m: float = 0.0
    wall_right_m: float = 0.0
    floor_thickness_m: float = 0.0
    floor_profile: tuple[tuple[float, float], ...] = ()
    spandrel_top_z: float | None = None
    within: tuple[str, ...] = ()

    @property
    def wall_thickness_m(self) -> float:
        return sum(layer.thickness_m for layer in self.wall_layers)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "plan": self.plan,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "z_floor": self.z_floor,
            "z_top": self.z_top,
            "width_m": self.width_m,
            "length_m": self.length_m,
            "diameter_m": self.diameter_m,
            "sides": self.sides,
            "polygon": [[p[0], p[1]] for p in self.polygon],
            "wall_layers": [layer.to_dict() for layer in self.wall_layers],
            "wall_front_m": self.wall_front_m,
            "wall_back_m": self.wall_back_m,
            "wall_left_m": self.wall_left_m,
            "wall_right_m": self.wall_right_m,
            "floor_thickness_m": self.floor_thickness_m,
            "floor_profile": [[p[0], p[1]] for p in self.floor_profile],
            "spandrel_top_z": self.spandrel_top_z,
            "within": list(self.within),
        }


@dataclass(frozen=True)
class SectionRoofPreview:
    """Resolved x-z cross-section intrados/extrados curves for one roof."""

    name: str
    form: str | None
    profile: str | None
    over: tuple[str, ...]
    span_m: float | None
    rise_m: float | None
    z_springing: float | None
    z_crown: float | None
    thickness_m: float
    intrados: tuple[tuple[float, float], ...]
    extrados: tuple[tuple[float, float], ...]
    layers: tuple[WallLayerPreview, ...]
    spans: str | None = None
    transverse_intrados: tuple[tuple[float, float], ...] = ()
    transverse_extrados: tuple[tuple[float, float], ...] = ()
    x_crown: float | None = None
    cover_share: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "form": self.form,
            "profile": self.profile,
            "over": list(self.over),
            "span_m": self.span_m,
            "rise_m": self.rise_m,
            "z_springing": self.z_springing,
            "z_crown": self.z_crown,
            "thickness_m": self.thickness_m,
            "intrados": [[p[0], p[1]] for p in self.intrados],
            "extrados": [[p[0], p[1]] for p in self.extrados],
            "layers": [layer.to_dict() for layer in self.layers],
            "spans": self.spans,
            "transverse_intrados": [[p[0], p[1]] for p in self.transverse_intrados],
            "transverse_extrados": [[p[0], p[1]] for p in self.transverse_extrados],
            "x_crown": self.x_crown,
            "cover_share": self.cover_share,
        }


@dataclass(frozen=True)
class WallPreview:
    """Standalone partition or end masonry wall (``WallSpec``)."""

    name: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_foot: float
    z_top: float
    runs: str | None = None
    between: tuple[str, ...] = ()
    layers: tuple[WallLayerPreview, ...] = ()
    chosen: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "z_foot": self.z_foot,
            "z_top": self.z_top,
            "runs": self.runs,
            "between": list(self.between),
            "layers": [layer.to_dict() for layer in self.layers],
            "chosen": self.chosen,
        }


@dataclass(frozen=True)
class SubstructurePreview:
    """Ground hillside bank, hearth floor slab, pedestal, pier, or kiln car substructure."""

    name: str
    kind: Literal["hillside", "floor", "pedestal", "pier", "car-deck", "car-frame", "rail"]
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float
    polygon_xz: tuple[tuple[float, float], ...] = ()
    material: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "z_min": self.z_min,
            "z_max": self.z_max,
            "polygon_xz": [[p[0], p[1]] for p in self.polygon_xz],
            "material": self.material,
        }


@dataclass(frozen=True)
class FireboxPreview:
    """Resolved 2D bounding box for a firebox."""

    name: str
    role: str | None
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_floor: float | None
    z_top: float | None
    plan: str | None = None
    lies: str | None = None
    wall_thickness_m: float = 0.0
    wall_z_top: float | None = None
    grate_z: float | None = None
    polygon: tuple[tuple[float, float], ...] = ()
    floor_profile: tuple[tuple[float, float], ...] = ()
    roof_intrados: tuple[tuple[float, float], ...] = ()
    roof_extrados: tuple[tuple[float, float], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "role": self.role,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "z_floor": self.z_floor,
            "z_top": self.z_top,
            "plan": self.plan,
            "lies": self.lies,
            "wall_thickness_m": self.wall_thickness_m,
            "wall_z_top": self.wall_z_top,
            "grate_z": self.grate_z,
            "polygon": [[p[0], p[1]] for p in self.polygon],
            "floor_profile": [[p[0], p[1]] for p in self.floor_profile],
            "roof_intrados": [[p[0], p[1]] for p in self.roof_intrados],
            "roof_extrados": [[p[0], p[1]] for p in self.roof_extrados],
        }


@dataclass(frozen=True)
class BagWallPreview:
    """Resolved 2D bounding box for a bag wall or baffle."""

    name: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_foot: float | None
    z_top: float | None
    thickness_m: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "z_foot": self.z_foot,
            "z_top": self.z_top,
            "thickness_m": self.thickness_m,
        }


@dataclass(frozen=True)
class ChimneyPreview:
    """Resolved 2D plan and vertical extent for a chimney."""

    name: str
    shape: str | None
    x_centre: float | None
    y_centre: float | None
    width_m: float | None
    depth_m: float | None
    diameter_m: float | None
    z_foot: float | None
    z_top: float | None
    height_m: float | None
    top_width_m: float | None = None
    top_depth_m: float | None = None
    top_diameter_m: float | None = None
    wall_thickness_m: float = 0.1143
    stands: str | None = None
    flue_count: int | None = None
    has_cap: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "shape": self.shape,
            "x_centre": self.x_centre,
            "y_centre": self.y_centre,
            "width_m": self.width_m,
            "depth_m": self.depth_m,
            "diameter_m": self.diameter_m,
            "z_foot": self.z_foot,
            "z_top": self.z_top,
            "height_m": self.height_m,
            "top_width_m": self.top_width_m,
            "top_depth_m": self.top_depth_m,
            "top_diameter_m": self.top_diameter_m,
            "wall_thickness_m": self.wall_thickness_m,
            "stands": self.stands,
            "flue_count": self.flue_count,
            "has_cap": self.has_cap,
        }


@dataclass(frozen=True)
class DimensionCallout:
    """A labeled SI-meter dimension callout for plan or section views."""

    label: str
    value_m: float
    view: Literal["plan", "section"]
    chosen: bool = False
    x0: float | None = None
    x1: float | None = None
    y0: float | None = None
    y1: float | None = None
    axis: Literal["h", "v"] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "value_m": self.value_m,
            "view": self.view,
            "chosen": self.chosen,
            "x0": self.x0,
            "x1": self.x1,
            "y0": self.y0,
            "y1": self.y1,
            "axis": self.axis,
        }


@dataclass(frozen=True)
class OpeningPreview:
    """Resolved 2D/3D placement summary for a door, stoke hole, burner port, or air inlet."""

    name: str
    kind: str
    on_part: str | None
    face: str | None
    x_centre: float | None
    y_centre: float | None
    z_foot: float | None
    z_top: float | None
    width_m: float | None
    height_m: float | None
    diameter_m: float | None
    wall_thickness_m: float = 0.2286
    shape: str | None = None
    in_section: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "on_part": self.on_part,
            "face": self.face,
            "x_centre": self.x_centre,
            "y_centre": self.y_centre,
            "z_foot": self.z_foot,
            "z_top": self.z_top,
            "width_m": self.width_m,
            "height_m": self.height_m,
            "diameter_m": self.diameter_m,
            "wall_thickness_m": self.wall_thickness_m,
            "shape": self.shape,
            "in_section": self.in_section,
        }


@dataclass(frozen=True)
class FluePreview:
    """Resolved 2D/3D placement summary for a flue or inter-chamber passage."""

    name: str
    form: str | None
    x_min: float | None
    x_max: float | None
    y_min: float | None
    y_max: float | None
    z_floor: float | None
    z_top: float | None
    width_m: float | None
    height_m: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "form": self.form,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "z_floor": self.z_floor,
            "z_top": self.z_top,
            "width_m": self.width_m,
            "height_m": self.height_m,
        }


@dataclass(frozen=True)
class SettingPreview:
    """Resolved 3D bounding box for a chamber's stacked ware and shelves."""

    chamber: str
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_foot: float
    z_top: float
    shelf_layers: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "chamber": self.chamber,
            "x_min": self.x_min,
            "x_max": self.x_max,
            "y_min": self.y_min,
            "y_max": self.y_max,
            "z_foot": self.z_foot,
            "z_top": self.z_top,
            "shelf_layers": self.shelf_layers,
        }


@dataclass(frozen=True)
class EnvelopePreview:
    """Internal structural envelope (x-y plan and x-z section bounds/curves) from a ``KilnSpec``."""

    id: str
    name: str
    units: Literal["m"] = "m"
    plan_bounds: dict[str, float] | None = None
    section_bounds: dict[str, float] | None = None
    chambers: tuple[PlanChamberPreview, ...] = ()
    roofs: tuple[SectionRoofPreview, ...] = ()
    fireboxes: tuple[FireboxPreview, ...] = ()
    bag_walls: tuple[BagWallPreview, ...] = ()
    chimneys: tuple[ChimneyPreview, ...] = ()
    dimensions: tuple[DimensionCallout, ...] = ()
    missing: tuple[dict[str, str], ...] = ()
    openings: tuple[OpeningPreview, ...] = ()
    flues: tuple[FluePreview, ...] = ()
    settings: tuple[SettingPreview, ...] = ()
    front_section_bounds: dict[str, float] | None = None
    walls: tuple[WallPreview, ...] = ()
    substructures: tuple[SubstructurePreview, ...] = ()
    ground_profile: tuple[tuple[float, float], ...] = ()
    chosen_summary: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize the 2D geometry preview to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "units": self.units,
            "plan_bounds": dict(self.plan_bounds) if self.plan_bounds is not None else None,
            "section_bounds": (
                dict(self.section_bounds) if self.section_bounds is not None else None
            ),
            "front_section_bounds": (
                dict(self.front_section_bounds) if self.front_section_bounds is not None else None
            ),
            "chambers": [ch.to_dict() for ch in self.chambers],
            "roofs": [rf.to_dict() for rf in self.roofs],
            "fireboxes": [fb.to_dict() for fb in self.fireboxes],
            "bag_walls": [bw.to_dict() for bw in self.bag_walls],
            "chimneys": [chm.to_dict() for chm in self.chimneys],
            "dimensions": [dim.to_dict() for dim in self.dimensions],
            "missing": [dict(m) for m in self.missing],
            "openings": [op.to_dict() for op in self.openings],
            "flues": [fl.to_dict() for fl in self.flues],
            "settings": [st.to_dict() for st in self.settings],
            "walls": [w.to_dict() for w in self.walls],
            "substructures": [sub.to_dict() for sub in self.substructures],
            "ground_profile": [[p[0], p[1]] for p in self.ground_profile],
            "chosen_summary": list(self.chosen_summary),
        }


def offset_polygon_miter(
    poly: tuple[tuple[float, float], ...], offset: float
) -> tuple[tuple[float, float], ...]:
    """Offset a 2D closed polygon outward by perpendicular wall thickness using miter joins."""
    if offset <= 0.0 or len(poly) < 3:
        return poly
    pts = list(poly)
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
        pts = pts[:-1]
    if len(pts) < 3:
        return poly
    n = len(pts)
    area2 = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area2 += x0 * y1 - x1 * y0
    sign = 1.0 if area2 >= 0.0 else -1.0
    normals: list[tuple[float, float]] = []
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        elen = math.hypot(dx, dy)
        if elen < 1e-9:
            normals.append((0.0, 0.0))
        else:
            normals.append((sign * dy / elen, -sign * dx / elen))
    out: list[tuple[float, float]] = []
    for i in range(n):
        np_ = normals[(i - 1) % n]
        nn_ = normals[i]
        if math.hypot(np_[0], np_[1]) < 1e-9:
            out.append((pts[i][0] + nn_[0] * offset, pts[i][1] + nn_[1] * offset))
            continue
        if math.hypot(nn_[0], nn_[1]) < 1e-9:
            out.append((pts[i][0] + np_[0] * offset, pts[i][1] + np_[1] * offset))
            continue
        bx, by = np_[0] + nn_[0], np_[1] + nn_[1]
        blen = math.hypot(bx, by)
        if blen < 1e-6:
            out.append((pts[i][0] + nn_[0] * offset, pts[i][1] + nn_[1] * offset))
            continue
        ux, uy = bx / blen, by / blen
        denom = ux * nn_[0] + uy * nn_[1]
        miter_len = offset / denom if abs(denom) > 1e-6 else offset
        miter_len = min(miter_len, 2.2 * offset)
        out.append((pts[i][0] + ux * miter_len, pts[i][1] + uy * miter_len))
    out.append(out[0])
    return tuple(out)


def _band_point(band: Band | None) -> float | None:
    """Return a finite SI float from ``band.point``, or ``None`` if absent or unbounded."""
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


def _add_missing(
    missing_list: list[dict[str, str]],
    seen_paths: set[str],
    path: str,
    reason: str,
) -> None:
    if path not in seen_paths:
        seen_paths.add(path)
        missing_list.append({"path": path, "reason": reason})


def _layers_from_lining(lining: LiningSpec) -> tuple[WallLayerPreview, ...]:
    out: list[WallLayerPreview] = []
    for layer in lining.layers:
        t = _band_positive(layer.thickness)
        if t is None:
            continue
        mat = layer.library or layer.material or lining.name
        out.append(WallLayerPreview(material=mat, role=layer.role, thickness_m=t))
    if not out:
        total = _band_positive(lining.total_thickness)
        if total is not None:
            out.append(WallLayerPreview(material=lining.name, role=None, thickness_m=total))
    return tuple(out)


def _select_wall_layers(ch: ChamberSpec) -> tuple[WallLayerPreview, ...]:
    if not ch.walls:
        return ()
    for preferred in ("all", "wall", "left", "right"):
        for w in ch.walls:
            if preferred in w.faces or not w.faces:
                layers = _layers_from_lining(w)
                if layers:
                    return layers
    for w in ch.walls:
        layers = _layers_from_lining(w)
        if layers:
            return layers
    return ()


def _close_ring(pts: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    if not pts:
        return ()
    if math.dist(pts[0], pts[-1]) > 1e-9:
        return (*pts, pts[0])
    return tuple(pts)


def _sample_ellipse(
    cx: float, cy: float, rx: float, ry: float, steps: int = _CIRCLE_STEPS
) -> tuple[tuple[float, float], ...]:
    pts = [
        (
            cx + rx * math.cos(2.0 * math.pi * i / steps),
            cy + ry * math.sin(2.0 * math.pi * i / steps),
        )
        for i in range(steps)
    ]
    return _close_ring(pts)


def _sample_regular_polygon(
    cx: float, cy: float, diameter: float, sides: int, across: str | None
) -> tuple[tuple[float, float], ...]:
    half = 0.5 * diameter
    radius = half if across == "corners" else half / math.cos(math.pi / sides)
    pts = [
        (
            cx + radius * math.cos(-math.pi / 2.0 + (2.0 * k + 1.0) * math.pi / sides),
            cy + radius * math.sin(-math.pi / 2.0 + (2.0 * k + 1.0) * math.pi / sides),
        )
        for k in range(sides)
    ]
    return _close_ring(pts)


def _sample_outline_segments(
    segments: tuple[OutlineSegmentSpec, ...],
) -> tuple[tuple[float, float], ...]:
    raw_items: list[tuple[OutlineSegmentSpec, float, float, float, float]] = []
    area2 = 0.0
    for seg in segments:
        x0 = _band_point(seg.x_from)
        y0 = _band_point(seg.y_from)
        x1 = _band_point(seg.x_to)
        y1 = _band_point(seg.y_to)
        if x0 is None or y0 is None or x1 is None or y1 is None:
            return ()
        area2 += x0 * y1 - x1 * y0
        raw_items.append((seg, x0, y0, x1, y1))
    if area2 < -1e-9:
        raw_items = [(seg, x1, y1, x0, y0) for seg, x0, y0, x1, y1 in reversed(raw_items)]
    pts: list[tuple[float, float]] = []
    for seg, x0, y0, x1, y1 in raw_items:
        if seg.shape == "arc":
            rad = _band_positive(seg.radius)
            chord = math.hypot(x1 - x0, y1 - y0)
            if rad is not None and chord < 1e-9:
                return _sample_ellipse(x0, y0, rad, rad)
            if rad is not None and rad >= 0.5 * chord - 1e-6:
                half_c = 0.5 * chord
                h_sag = math.sqrt(max(rad * rad - half_c * half_c, 0.0))
                mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
                nx, ny = -(y1 - y0) / chord, (x1 - x0) / chord
                inward = seg.bows in ("in", "left")
                sign = -1.0 if inward else 1.0
                cx, cy = mx + sign * h_sag * nx, my + sign * h_sag * ny
                a0 = math.atan2(y0 - cy, x0 - cx)
                a1 = math.atan2(y1 - cy, x1 - cx)
                sweep = -((a0 - a1) % (2.0 * math.pi)) if inward else ((a1 - a0) % (2.0 * math.pi))
                for k in range(_OUTLINE_ARC_STEPS + 1):
                    if pts and k == 0 and math.dist(pts[-1], (x0, y0)) < 1e-9:
                        continue
                    ang = a0 + sweep * k / _OUTLINE_ARC_STEPS
                    pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
                continue
        if not pts or math.dist(pts[-1], (x0, y0)) > 1e-9:
            pts.append((x0, y0))
        pts.append((x1, y1))
    return _close_ring(pts)


def _station_polygon(
    ch: ChamberSpec, x_min: float, x_max: float, cy: float, fallback_w: float
) -> tuple[tuple[float, float], ...]:
    pairs: list[tuple[float, float]] = []
    for st in ch.stations:
        sx = _band_point(st.x)
        sw = _band_positive(st.width)
        if sx is not None and sw is not None:
            pairs.append((sx, sw))
    pairs.sort(key=lambda item: item[0])
    if len(pairs) < 2:
        hw = 0.5 * fallback_w
        return _close_ring([(x_min, cy - hw), (x_max, cy - hw), (x_max, cy + hw), (x_min, cy + hw)])
    if pairs[0][0] > x_min + 1e-6:
        pairs.insert(0, (x_min, pairs[0][1]))
    if pairs[-1][0] < x_max - 1e-6:
        pairs.append((x_max, pairs[-1][1]))
    bottom = [(sx, cy - 0.5 * sw) for sx, sw in pairs]
    top = [(sx, cy + 0.5 * sw) for sx, sw in reversed(pairs)]
    return _close_ring([*bottom, *top])


def _chamber_wall_faces(
    spec: KilnSpec, ch: ChamberSpec, wall_t: float
) -> tuple[float, float, float, float]:
    """Return ``(front, back, left, right)`` thicknesses, omitting faces covered by WallSpec."""
    has_all = any("all" in w.faces or "wall" in w.faces or not w.faces for w in ch.walls)
    face_t: dict[str, float] = {}
    for w in ch.walls:
        layers = _layers_from_lining(w)
        lt = sum(ly.thickness_m for ly in layers)
        if lt <= 0.0:
            continue
        for f in w.faces or ("all",):
            face_t[f] = lt
    default_t = wall_t if has_all else 0.0
    front = face_t.get("front", default_t)
    back = face_t.get("back", default_t)
    left = face_t.get("left", default_t)
    right = face_t.get("right", default_t)
    if spec.walls:
        ch_idx = next((i for i, c in enumerate(spec.chambers) if c.name == ch.name), -1)
        prev_name = spec.chambers[ch_idx - 1].name if ch_idx > 0 else None
        next_name = spec.chambers[ch_idx + 1].name if 0 <= ch_idx + 1 < len(spec.chambers) else None
        for w in spec.walls:
            if ch.name not in w.between or w.runs == "along":
                continue
            others = set(w.between) - {ch.name}
            if (prev_name and prev_name in others) or any(
                fb.name in others for fb in spec.fireboxes
            ):
                front = 0.0
            if (
                (next_name and next_name in others)
                or any(cm.name in others for cm in spec.chimneys)
                or "outside" in others
            ):
                back = 0.0
    return front, back, left, right


def _chamber_floor_thickness(ch: ChamberSpec) -> float:
    if ch.floor_lining is not None:
        layers = _layers_from_lining(ch.floor_lining)
        if layers:
            return sum(ly.thickness_m for ly in layers)
        kt = _band_positive(ch.floor_lining.known_thickness)
        if kt is not None:
            return kt
    ft = _band_positive(ch.floor_thickness)
    return ft if ft is not None else 0.0


def _chamber_floor_profile(
    spec: KilnSpec, ch: ChamberSpec, x_min: float, x_max: float, z_floor: float
) -> tuple[tuple[float, float], ...]:
    pts: list[tuple[float, float]] = []
    for st in ch.floor_stretches:
        sx0 = _band_point(st.x_from)
        sx1 = _band_point(st.x_to)
        sz0 = _band_point(st.z)
        sz1 = _band_point(st.z_end)
        x0 = sx0 if sx0 is not None else x_min
        x1 = sx1 if sx1 is not None else x_max
        z0 = sz0 if sz0 is not None else z_floor
        z1 = sz1 if sz1 is not None else z0
        if not pts or math.dist(pts[-1], (x0, z0)) > 1e-6:
            pts.append((x0, z0))
        if abs(x1 - x0) > 1e-6 or abs(z1 - z0) > 1e-6:
            pts.append((x1, z1))
    climb = _band_point(spec.climb)
    if (
        len(pts) <= 2
        and climb is not None
        and climb > 1e-4
        and len(spec.chambers) == 1
        and (not pts or abs(pts[-1][1] - pts[0][1]) < 1e-4)
    ):
        return ((x_min, z_floor), (x_max, z_floor + (x_max - x_min) * climb))
    return tuple(pts)


def _chamber_z_top(
    spec: KilnSpec, ch: ChamberSpec, z_floor: float
) -> tuple[float | None, float | None]:
    """Return ``(wall_springline_z, spandrel_top_z)`` separating gable spandrels."""
    roofs = spec.roofs_over(ch.name)
    crown_vals = [c for rf in roofs if (c := _band_point(rf.z_crown)) is not None]
    max_crown = max(crown_vals) if crown_vals else None
    spandrel_z: float | None = None

    if ch.z_top is not None:
        zt = _band_point(ch.z_top)
        if zt is not None:
            return zt, max_crown
    sp_zs = [z for rf in roofs for sp in rf.springings if (z := _band_point(sp.z)) is not None]
    if sp_zs:
        return sum(sp_zs) / len(sp_zs), max_crown

    is_along_vault = any(rf.form == "vault" and rf.spans == "along" for rf in roofs)
    w_zs = [z for w in ch.walls if (z := _band_point(w.z_to)) is not None]
    if w_zs:
        w_avg = sum(w_zs) / len(w_zs)
        if is_along_vault and (
            (max_crown is not None and abs(w_avg - max_crown) < 0.05)
            or all(set(w.faces) <= {"left", "right"} for w in ch.walls if w.z_to is not None)
        ):
            spandrel_z = w_avg
        else:
            return w_avg, max_crown
    if ch.z_floor is not None:
        # Check non-crown chamber_height sources only
        h_band = spec.chamber_height(ch.name)
        h = _band_point(h_band)
        if h is not None:
            candidate = z_floor + max(0.0, h)
            if max_crown is None or candidate < max_crown - 1e-3:
                return candidate, max_crown
            spandrel_z = spandrel_z or candidate
    return None, spandrel_z


def _inferred_stretch_length(ch: ChamberSpec) -> float | None:
    xs_from = [v for st in ch.floor_stretches if (v := _band_point(st.x_from)) is not None]
    xs_to = [v for st in ch.floor_stretches if (v := _band_point(st.x_to)) is not None]
    if xs_from and xs_to:
        span = max(xs_to) - min(xs_from)
        return span if span > 0.0 else None
    return None


def _extract_chambers(
    spec: KilnSpec,
    missing_out: list[dict[str, str]],
    seen_missing: set[str],
) -> tuple[PlanChamberPreview, ...]:
    out: list[PlanChamberPreview] = []
    cursor_x = 0.0

    for idx, ch in enumerate(spec.chambers):
        wall_layers = _select_wall_layers(ch)
        wall_t = sum(layer.thickness_m for layer in wall_layers)
        wf, wb, wl, wr = _chamber_wall_faces(spec, ch, wall_t)
        floor_t = _chamber_floor_thickness(ch)
        z_floor = _band_point(ch.z_floor)
        if z_floor is None:
            z_floor = 0.0
        z_top, spandrel_z = _chamber_z_top(spec, ch, z_floor)

        if ch.plan == "outline" or (ch.plan is None and ch.outline):
            poly = _sample_outline_segments(ch.outline)
            if not poly:
                _add_missing(
                    missing_out,
                    seen_missing,
                    f"{ch.name}.outline",
                    "chamber outline segments lack finite coordinates",
                )
                continue
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            x_min, x_max = min(xs), max(xs)
            y_min, y_max = min(ys), max(ys)
            out.append(
                PlanChamberPreview(
                    name=ch.name,
                    plan=ch.plan or "outline",
                    x_min=x_min,
                    x_max=x_max,
                    y_min=y_min,
                    y_max=y_max,
                    z_floor=z_floor,
                    z_top=z_top,
                    width_m=y_max - y_min,
                    length_m=x_max - x_min,
                    diameter_m=None,
                    sides=None,
                    polygon=poly,
                    wall_layers=wall_layers,
                    wall_front_m=wf,
                    wall_back_m=wb,
                    wall_left_m=wl,
                    wall_right_m=wr,
                    floor_thickness_m=floor_t,
                    floor_profile=_chamber_floor_profile(spec, ch, x_min, x_max, z_floor),
                    spandrel_top_z=spandrel_z,
                    within=ch.within,
                )
            )
            cursor_x = max(cursor_x, x_max + wall_t)
            continue

        if ch.plan in ("circle", "polygon"):
            dia = (
                _band_positive(ch.diameter)
                or _band_positive(ch.written_diameter)
                or _band_positive(ch.width)
                or _band_positive(ch.written_width)
            )
            if dia is None:
                _add_missing(
                    missing_out,
                    seen_missing,
                    f"{ch.name}.diameter",
                    "round/polygonal chamber diameter is not given",
                )
                continue
            radius = 0.5 * dia
            cx = _band_point(ch.x_centre)
            if cx is None:
                x_from = _band_point(ch.x_from)
                if x_from is not None:
                    cx = x_from + radius
                else:
                    cx = cursor_x + radius
                    if len(spec.chambers) > 1 and not ch.within:
                        _add_missing(
                            missing_out,
                            seen_missing,
                            f"{ch.name}.x_centre",
                            "chamber position is not given; laid out sequentially",
                        )
            cy = _band_point(ch.y_centre)
            if cy is None:
                cy = 0.0
            if ch.plan == "polygon" and ch.sides is not None and ch.sides >= 3:
                poly = _sample_regular_polygon(cx, cy, dia, ch.sides, ch.across)
            else:
                poly = _sample_ellipse(cx, cy, radius, radius)
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            x_min, x_max = min(xs), max(xs)
            y_min, y_max = min(ys), max(ys)
            out.append(
                PlanChamberPreview(
                    name=ch.name,
                    plan=ch.plan,
                    x_min=x_min,
                    x_max=x_max,
                    y_min=y_min,
                    y_max=y_max,
                    z_floor=z_floor,
                    z_top=z_top,
                    width_m=dia,
                    length_m=dia,
                    diameter_m=dia,
                    sides=ch.sides,
                    polygon=poly,
                    wall_layers=wall_layers,
                    wall_front_m=wf,
                    wall_back_m=wb,
                    wall_left_m=wl,
                    wall_right_m=wr,
                    floor_thickness_m=floor_t,
                    floor_profile=_chamber_floor_profile(spec, ch, x_min, x_max, z_floor),
                    spandrel_top_z=spandrel_z,
                    within=ch.within,
                )
            )
            cursor_x = max(cursor_x, x_max + wall_t)
            continue

        # Rectangle / square / oval / stations / fallback
        length_m = (
            _band_positive(ch.length)
            or _band_positive(ch.written_length)
            or _inferred_stretch_length(ch)
        )
        width_m = _band_positive(ch.width) or _band_positive(ch.written_width)
        if width_m is None and ch.stations:
            st_widths = [w for st in ch.stations if (w := _band_positive(st.width)) is not None]
            if st_widths:
                width_m = max(st_widths)
        if ch.plan == "square":
            length_m = length_m or width_m
            width_m = width_m or length_m
        if length_m is None and idx + 1 < len(spec.chambers):
            x_cur = _band_point(ch.x_from)
            x_nxt = _band_point(spec.chambers[idx + 1].x_from)
            if x_cur is not None and x_nxt is not None and x_nxt > x_cur:
                length_m = x_nxt - x_cur

        if length_m is None or width_m is None:
            _add_missing(
                missing_out,
                seen_missing,
                f"{ch.name}.geometry",
                "chamber length or width is not given",
            )
            continue

        x_from = _band_point(ch.x_from)
        x_centre = _band_point(ch.x_centre)
        if x_from is not None:
            x_min = x_from
        elif x_centre is not None:
            x_min = x_centre - 0.5 * length_m
        else:
            x_min = cursor_x
            if len(spec.chambers) > 1 and not ch.within:
                _add_missing(
                    missing_out,
                    seen_missing,
                    f"{ch.name}.x_from",
                    "chamber x position is not given; laid out sequentially",
                )
        x_max = x_min + length_m

        cy = _band_point(ch.y_centre)
        if cy is None:
            cy = 0.0
        y_min = cy - 0.5 * width_m
        y_max = cy + 0.5 * width_m

        if ch.plan == "oval":
            poly = _sample_ellipse(0.5 * (x_min + x_max), cy, 0.5 * length_m, 0.5 * width_m)
        elif ch.stations:
            poly = _station_polygon(ch, x_min, x_max, cy, width_m)
            ys = [p[1] for p in poly]
            y_min, y_max = min(ys), max(ys)
        else:
            poly = _close_ring([(x_min, y_min), (x_max, y_min), (x_max, y_max), (x_min, y_max)])

        out.append(
            PlanChamberPreview(
                name=ch.name,
                plan=ch.plan or "rectangle",
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
                z_floor=z_floor,
                z_top=z_top,
                width_m=width_m,
                length_m=length_m,
                diameter_m=None,
                sides=ch.sides,
                polygon=poly,
                wall_layers=wall_layers,
                wall_front_m=wf,
                wall_back_m=wb,
                wall_left_m=wl,
                wall_right_m=wr,
                floor_thickness_m=floor_t,
                floor_profile=_chamber_floor_profile(spec, ch, x_min, x_max, z_floor),
                spandrel_top_z=spandrel_z,
                within=ch.within,
            )
        )
        cursor_x = max(cursor_x, x_max + wb)

    return tuple(out)


def _roof_thickness_and_layers(rf: RoofSpec) -> tuple[float, tuple[WallLayerPreview, ...]]:
    layers: list[WallLayerPreview] = []
    thickness = 0.0
    if rf.linings:
        for lin in rf.linings:
            lin_layers = _layers_from_lining(lin)
            if lin_layers and not layers:
                layers.extend(lin_layers)
            kt = _band_positive(lin.known_thickness)
            if kt is not None and thickness == 0.0:
                thickness = kt
        if thickness == 0.0 and layers:
            thickness = sum(layer.thickness_m for layer in layers)
    if thickness == 0.0 and rf.cover_thickness is not None:
        cov = _band_positive(rf.cover_thickness)
        if cov is not None:
            thickness = cov
    return thickness, tuple(layers)


def _sample_circular_arch(
    x_min: float,
    x_max: float,
    z_spring: float,
    rise: float,
    thickness: float,
    *,
    profile: str | None = None,
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    span = x_max - x_min
    half = 0.5 * span
    x_mid = 0.5 * (x_min + x_max)
    if span <= 1e-9 or rise <= 1e-9:
        intr = ((x_min, z_spring), (x_max, z_spring))
        extr = ((x_min, z_spring + thickness), (x_max, z_spring + thickness))
        return intr, extr

    if profile == "stilted" and rise > half + 1e-9:
        stilt = rise - half
        intr_pts: list[tuple[float, float]] = [(x_min, z_spring)]
        extr_pts: list[tuple[float, float]] = [(x_min - thickness, z_spring)]
        zc = z_spring + stilt
        for i in range(_ARC_STEPS + 1):
            th = math.pi - math.pi * i / _ARC_STEPS
            c, s = math.cos(th), math.sin(th)
            intr_pts.append((x_mid + half * c, zc + half * s))
            extr_pts.append((x_mid + (half + thickness) * c, zc + (half + thickness) * s))
        intr_pts.append((x_max, z_spring))
        extr_pts.append((x_max + thickness, z_spring))
        return tuple(intr_pts), tuple(extr_pts)

    if rise <= half + 1e-9:
        r = (half * half + rise * rise) / (2.0 * rise)
        zc = z_spring + rise - r
        half_theta = math.asin(min(1.0, half / r))
        intr_pts = []
        extr_pts = []
        for i in range(_ARC_STEPS + 1):
            th = (math.pi / 2.0 + half_theta) - 2.0 * half_theta * i / _ARC_STEPS
            c, s = math.cos(th), math.sin(th)
            intr_pts.append((x_mid + r * c, zc + r * s))
            extr_pts.append((x_mid + (r + thickness) * c, zc + (r + thickness) * s))
        return tuple(intr_pts), tuple(extr_pts)

    # High arch fallback (rise > half, not stilted/catenary/pointed): smooth parabolic arch.
    a = rise / (half * half)
    intr_pts = []
    extr_pts = []
    for i in range(_ARC_STEPS + 1):
        u = -half + span * i / _ARC_STEPS
        z_in = z_spring + rise - a * u * u
        dz_du = -2.0 * a * u
        norm = math.hypot(dz_du, 1.0)
        nx, nz = -dz_du / norm, 1.0 / norm
        intr_pts.append((x_mid + u, z_in))
        extr_pts.append((x_mid + u + thickness * nx, z_in + thickness * nz))
    return tuple(intr_pts), tuple(extr_pts)


def _sample_pointed_arch(
    x_min: float, x_max: float, z_spring: float, rise: float, thickness: float
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    span = x_max - x_min
    half = 0.5 * span
    if rise < half - 1e-9:
        return _sample_circular_arch(x_min, x_max, z_spring, rise, thickness)
    x_mid = 0.5 * (x_min + x_max)
    r = span / 4.0 + (rise * rise) / span
    ro = r + thickness
    cx_right_arc = x_mid + half - r
    cx_left_arc = x_mid - (half - r)
    alpha = math.atan2(rise, r - half)
    alpha_o = math.acos(max(-1.0, min(1.0, (r - half) / ro)))
    half_steps = _ARC_STEPS // 2

    intr_pts: list[tuple[float, float]] = []
    extr_pts: list[tuple[float, float]] = []
    for i in range(half_steps + 1):
        th = math.pi - alpha * i / half_steps
        c, s = math.cos(th), math.sin(th)
        intr_pts.append((cx_right_arc + r * c, z_spring + r * s))
        th_o = math.pi - alpha_o * i / half_steps
        extr_pts.append((cx_right_arc + ro * math.cos(th_o), z_spring + ro * math.sin(th_o)))
    for i in range(1, half_steps + 1):
        th = alpha * (1.0 - i / half_steps)
        c, s = math.cos(th), math.sin(th)
        intr_pts.append((cx_left_arc + r * c, z_spring + r * s))
        th_o = alpha_o * (1.0 - i / half_steps)
        extr_pts.append((cx_left_arc + ro * math.cos(th_o), z_spring + ro * math.sin(th_o)))
    return tuple(intr_pts), tuple(extr_pts)


def _sample_catenary_arch(
    x_min: float, x_max: float, z_spring: float, rise: float, thickness: float
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    span = x_max - x_min
    if span <= 1e-9 or rise <= 1e-9:
        intr = ((x_min, z_spring), (x_max, z_spring))
        extr = ((x_min, z_spring + thickness), (x_max, z_spring + thickness))
        return intr, extr
    x_mid = 0.5 * (x_min + x_max)
    half = 0.5 * span
    curve = CatenaryCurve(span=span, height=rise)
    intr_pts = tuple(
        (x_mid + (-half + span * i / _ARC_STEPS), z_spring + curve.z(-half + span * i / _ARC_STEPS))
        for i in range(_ARC_STEPS + 1)
    )
    if thickness <= 0.0:
        return intr_pts, intr_pts
    extr_pts = tuple(
        (x_mid + ox, z_spring + oz) for ox, oz in curve.offset(thickness, steps=_ARC_STEPS)
    )
    return intr_pts, extr_pts


def _resolve_roof_springing_and_crown(
    rf: RoofSpec,
    covered: list[PlanChamberPreview],
) -> tuple[float | None, float | None, float | None]:
    sp_zs = [z for sp in rf.springings if (z := _band_point(sp.z)) is not None]
    if not sp_zs and rf.stations:
        sp_zs = [
            z for st in rf.stations for sp in st.springings if (z := _band_point(sp.z)) is not None
        ]
    z_spring = sum(sp_zs) / len(sp_zs) if sp_zs else None
    if z_spring is None and covered:
        z_tops = [c.z_top for c in covered if c.z_top is not None]
        z_spring = sum(z_tops) / len(z_tops) if z_tops else min(c.z_floor for c in covered)

    rise = _band_point(rf.rise)
    z_crown = _band_point(rf.z_crown)
    if rise is None and z_crown is not None and z_spring is not None:
        rise = max(0.0, z_crown - z_spring)
    if z_crown is None and z_spring is not None and rise is not None:
        z_crown = z_spring + rise
    if (rise is None or z_crown is None) and rf.stations:
        st_rises = [r for st in rf.stations if (r := _band_point(st.rise)) is not None]
        st_crowns = [zc for st in rf.stations if (zc := _band_point(st.z_crown)) is not None]
        if z_crown is None and st_crowns:
            z_crown = max(st_crowns)
        if rise is None and st_rises:
            rise = max(st_rises)
        if rise is None and z_crown is not None and z_spring is not None:
            rise = max(0.0, z_crown - z_spring)
        if z_crown is None and z_spring is not None and rise is not None:
            z_crown = z_spring + rise
    return z_spring, rise, z_crown


def _station_crown_curve(
    rf: RoofSpec, z_crown: float | None, thickness: float
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]] | None:
    pts: list[tuple[float, float]] = []
    for st in rf.stations:
        sx = _band_point(st.x)
        if sx is None:
            continue
        zc = _band_point(st.z_crown)
        if zc is None:
            st_r = _band_point(st.rise)
            sp_zs = [z for sp in st.springings if (z := _band_point(sp.z)) is not None]
            if st_r is not None and sp_zs:
                zc = sum(sp_zs) / len(sp_zs) + st_r
        if zc is None:
            zc = z_crown
        if zc is not None:
            pts.append((sx, zc))
    pts.sort(key=lambda item: item[0])
    if len(pts) < 2:
        return None
    intr = tuple(pts)
    extr = tuple((x, z + thickness) for x, z in pts)
    return intr, extr


def _sample_asymmetric_arch(
    p_min: float,
    p_max: float,
    p_crown: float,
    z_spring: float,
    rise: float,
    thickness: float,
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    """Sample an asymmetric arch with crown shifted to ``p_crown`` (smooth zero-slope peak)."""
    half_steps = max(8, _ARC_STEPS // 2)
    w_left = p_crown - p_min
    w_right = p_max - p_crown
    intr_pts: list[tuple[float, float]] = []
    extr_pts: list[tuple[float, float]] = []

    def _side_pt(
        x_val: float, hw: float, _is_left: bool
    ) -> tuple[tuple[float, float], tuple[float, float]]:
        u = x_val - p_crown
        if rise <= hw + 1e-6:
            r = (hw * hw + rise * rise) / (2.0 * rise)
            zc = z_spring + rise - r
            dx = u
            rad_part = math.sqrt(max(0.0, r * r - dx * dx))
            z_in = zc + rad_part
            nx = dx / r
            nz = rad_part / r
        else:
            a = rise / (hw * hw)
            z_in = z_spring + rise - a * u * u
            dz_dx = -2.0 * a * u
            norm = math.hypot(dz_dx, 1.0)
            nx, nz = -dz_dx / norm, 1.0 / norm
        return (x_val, z_in), (x_val + thickness * nx, z_in + thickness * nz)

    for i in range(half_steps + 1):
        xv = p_min + w_left * i / half_steps
        pi, pe = _side_pt(xv, w_left, True)
        intr_pts.append(pi)
        extr_pts.append(pe)
    for i in range(1, half_steps + 1):
        xv = p_crown + w_right * i / half_steps
        pi, pe = _side_pt(xv, w_right, False)
        intr_pts.append(pi)
        extr_pts.append(pe)
    return tuple(intr_pts), tuple(extr_pts)


def _sample_arch_pair(
    p_min: float,
    p_max: float,
    z_spring: float,
    rise: float,
    thickness: float,
    profile: str | None,
    p_crown: float | None = None,
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    span = p_max - p_min
    if (
        p_crown is not None
        and span > 1e-6
        and rise > 1e-6
        and (p_min + 0.12 * span) < p_crown < (p_max - 0.12 * span)
        and abs(p_crown - 0.5 * (p_min + p_max)) > 1e-3
    ):
        return _sample_asymmetric_arch(p_min, p_max, p_crown, z_spring, rise, thickness)
    if profile == "catenary":
        return _sample_catenary_arch(p_min, p_max, z_spring, rise, thickness)
    if profile == "pointed":
        return _sample_pointed_arch(p_min, p_max, z_spring, rise, thickness)
    return _sample_circular_arch(p_min, p_max, z_spring, rise, thickness, profile=profile)


def _extract_roofs(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
) -> tuple[tuple[SectionRoofPreview, ...], tuple[PlanChamberPreview, ...]]:
    ch_map = {c.name: c for c in chambers}
    sibling_ratios: list[float] = []
    for rf in spec.roofs:
        cov = [ch_map[name] for name in rf.over if name in ch_map]
        sp_zs = [z for sp in rf.springings if (z := _band_point(sp.z)) is not None]
        zc = _band_point(rf.z_crown)
        if cov and sp_zs and zc is not None:
            zf0 = cov[0].z_floor
            zs0 = sum(sp_zs) / len(sp_zs)
            if zc > zf0 + 0.15 and zf0 < zs0 < zc - 0.05:
                sibling_ratios.append((zs0 - zf0) / (zc - zf0))
    spring_ratio = sum(sibling_ratios) / len(sibling_ratios) if sibling_ratios else None

    out: list[SectionRoofPreview] = []
    updated_chambers: dict[str, PlanChamberPreview] = dict(ch_map)
    for rf in spec.roofs:
        covered = [updated_chambers[name] for name in rf.over if name in updated_chambers]
        if not covered and not rf.over and len(chambers) == 1:
            covered = [updated_chambers[chambers[0].name]]

        thickness, layers = _roof_thickness_and_layers(rf)
        z_spring, rise, z_crown = _resolve_roof_springing_and_crown(rf, covered)
        x_crown = _band_point(rf.x_crown)
        cov_share = _band_point(rf.cover_share)

        rx_min = min(c.x_min for c in covered) if covered else None
        rx_max = max(c.x_max for c in covered) if covered else None
        ry_min = min(c.y_min for c in covered) if covered else None
        ry_max = max(c.y_max for c in covered) if covered else None
        x_span = (rx_max - rx_min) if (rx_min is not None and rx_max is not None) else None
        y_span = (ry_max - ry_min) if (ry_min is not None and ry_max is not None) else None

        span_m: float | None = None
        if rf.form == "vault":
            span_m = x_span if rf.spans == "along" else (y_span or x_span)
        elif rf.form == "dome":
            span_m = x_span if x_span is not None else y_span
        elif covered:
            span_m = x_span

        # Recover true springing height when spandrel wall top collapsed springline onto crown
        if (
            rf.form in ("vault", "dome")
            and z_crown is not None
            and (z_spring is None or (z_spring >= z_crown - 1e-3 and _band_point(rf.rise) is None))
        ):
            base_z = min(c.z_floor for c in covered) if covered else 0.0
            if spring_ratio is not None and z_crown > base_z + 0.15:
                z_spring = base_z + spring_ratio * (z_crown - base_z)
            else:
                est_span = span_m or 0.9
                est_rise = min(0.45 * est_span, 0.42 * max(z_crown - base_z, 0.25))
                z_spring = max(base_z, z_crown - est_rise)
            rise = max(0.05, z_crown - z_spring)
            for c in covered:
                old = updated_chambers[c.name]
                if old.z_top is None or old.z_top >= z_crown - 1e-3:
                    updated_chambers[c.name] = replace(
                        old, z_top=z_spring, spandrel_top_z=old.spandrel_top_z or z_crown
                    )
        elif rf.form in ("vault", "dome") and z_crown is not None and covered:
            for c in covered:
                old = updated_chambers[c.name]
                if (
                    old.z_top is not None
                    and old.z_top <= old.z_floor + 1e-4
                    and z_crown > old.z_floor
                ):
                    updated_chambers[c.name] = replace(old, spandrel_top_z=z_crown)

        intrados: tuple[tuple[float, float], ...] = ()
        extrados: tuple[tuple[float, float], ...] = ()
        trans_intrados: tuple[tuple[float, float], ...] = ()
        trans_extrados: tuple[tuple[float, float], ...] = ()

        if rf.form in ("flat", "floor-above"):
            rise = 0.0 if rise is None else rise
            if z_crown is None:
                z_crown = z_spring
            if rx_min is not None and rx_max is not None and z_spring is not None:
                intrados = ((rx_min, z_spring), (rx_max, z_spring))
                extrados = ((rx_min, z_spring + thickness), (rx_max, z_spring + thickness))
            if ry_min is not None and ry_max is not None and z_spring is not None:
                trans_intrados = ((ry_min, z_spring), (ry_max, z_spring))
                trans_extrados = ((ry_min, z_spring + thickness), (ry_max, z_spring + thickness))
        elif rf.form == "open":
            rise = 0.0 if rise is None else rise
            if z_crown is None:
                z_crown = z_spring
            if (
                thickness > 0.0
                and rx_min is not None
                and rx_max is not None
                and z_spring is not None
            ):
                intrados = ((rx_min, z_spring), (rx_max, z_spring))
                extrados = ((rx_min, z_spring + thickness), (rx_max, z_spring + thickness))
                if ry_min is not None and ry_max is not None:
                    trans_intrados = ((ry_min, z_spring), (ry_max, z_spring))
                    trans_extrados = (
                        (ry_min, z_spring + thickness),
                        (ry_max, z_spring + thickness),
                    )
        elif rx_min is not None and rx_max is not None and z_spring is not None:
            station_curves = _station_crown_curve(rf, z_crown, thickness) if rf.stations else None
            is_arched_in_x = rf.form == "dome" or (
                rf.form == "vault"
                and (rf.spans == "along" or (rf.spans is None and len(covered) <= 1))
            )
            if station_curves is not None:
                intrados, extrados = station_curves
            elif is_arched_in_x and rise is not None and rise > 0.0:
                intrados, extrados = _sample_arch_pair(
                    rx_min, rx_max, z_spring, rise, thickness, rf.profile, p_crown=x_crown
                )
            elif len(covered) > 1 and rise is not None:
                cov_sorted = sorted(covered, key=lambda c: c.x_min)
                if any(
                    c.z_top is not None and c2.z_top is not None and abs(c.z_top - c2.z_top) > 1e-3
                    for c, c2 in itertools.pairwise(cov_sorted)
                ):
                    pts_in: list[tuple[float, float]] = []
                    pts_ex: list[tuple[float, float]] = []
                    for c in cov_sorted:
                        cz = (c.z_top if c.z_top is not None else z_spring) + rise
                        pts_in.extend(((c.x_min, cz), (c.x_max, cz)))
                        pts_ex.extend(((c.x_min, cz + thickness), (c.x_max, cz + thickness)))
                    intrados = tuple(pts_in)
                    extrados = tuple(pts_ex)
                elif z_crown is not None:
                    intrados = ((rx_min, z_crown), (rx_max, z_crown))
                    extrados = ((rx_min, z_crown + thickness), (rx_max, z_crown + thickness))
            elif z_crown is not None:
                intrados = ((rx_min, z_crown), (rx_max, z_crown))
                extrados = ((rx_min, z_crown + thickness), (rx_max, z_crown + thickness))

            is_trans_vault = rf.form == "vault" and not (
                rf.spans == "along" or (rf.spans is None and len(covered) <= 1)
            )
            if (
                (rf.form == "dome" or is_trans_vault)
                and ry_min is not None
                and ry_max is not None
                and rise is not None
                and rise > 0.0
            ):
                trans_intrados, trans_extrados = _sample_arch_pair(
                    ry_min, ry_max, z_spring, rise, thickness, rf.profile
                )
            elif ry_min is not None and ry_max is not None and z_crown is not None:
                trans_intrados = ((ry_min, z_crown), (ry_max, z_crown))
                trans_extrados = (
                    (ry_min, z_crown + thickness),
                    (ry_max, z_crown + thickness),
                )

        out.append(
            SectionRoofPreview(
                name=rf.name,
                form=rf.form,
                profile=rf.profile,
                over=rf.over,
                span_m=span_m,
                rise_m=rise,
                z_springing=z_spring,
                z_crown=z_crown,
                thickness_m=thickness,
                intrados=intrados,
                extrados=extrados,
                layers=layers,
                spans=rf.spans,
                transverse_intrados=trans_intrados,
                transverse_extrados=trans_extrados,
                x_crown=x_crown,
                cover_share=cov_share,
            )
        )
    return tuple(out), tuple(updated_chambers[c.name] for c in chambers)


def _firebox_sizes_xy(fb: FireboxSpec) -> tuple[float | None, float | None]:
    dia = _band_positive(fb.diameter)
    if dia is not None:
        return dia, dia
    length = _band_positive(fb.length)
    width = _band_positive(fb.width)
    if fb.axis == "across":
        return width, length
    return length, width


def _semicircular_front_polygon(
    x_min: float, x_max: float, y_min: float, y_max: float
) -> tuple[tuple[float, float], ...]:
    """D-shaped chamber/firebox polygon with semicircular front at ``x_min``."""
    cy = 0.5 * (y_min + y_max)
    r = max(0.05, 0.5 * (y_max - y_min))
    cx = min(x_min + r, x_max)
    pts: list[tuple[float, float]] = [(x_max, y_min)]
    steps = max(12, _ARC_STEPS // 2)
    for i in range(steps + 1):
        ang = -0.5 * math.pi - math.pi * i / steps
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    pts.append((x_max, y_max))
    return _close_ring(pts)


def _extract_fireboxes(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
    missing_out: list[dict[str, str]],
    seen_missing: set[str],
) -> tuple[FireboxPreview, ...]:
    ch_map = {c.name: c for c in chambers}
    out: list[FireboxPreview] = []
    for fb in spec.fireboxes:
        sx, sy = _firebox_sizes_xy(fb)
        if sx is None or sy is None:
            _add_missing(
                missing_out,
                seen_missing,
                f"{fb.name}.geometry",
                "firebox plan dimensions are not given",
            )
            continue

        host = (
            ch_map.get(fb.within) if fb.within else (ch_map.get(fb.fires[0]) if fb.fires else None)
        )
        fb_wall_t = 0.0
        for w_lin in fb.walls:
            layers = _layers_from_lining(w_lin)
            lt = sum(ly.thickness_m for ly in layers) or (
                _band_positive(w_lin.known_thickness) or 0.0
            )
            if lt > 0.0 and w_lin.faces and "top" not in w_lin.faces:
                fb_wall_t = max(fb_wall_t, lt)
        if fb_wall_t <= 0.0 and fb.walls:
            for w_lin in fb.walls:
                layers = _layers_from_lining(w_lin)
                lt = sum(ly.thickness_m for ly in layers) or (
                    _band_positive(w_lin.known_thickness) or 0.0
                )
                if lt > 0.0:
                    fb_wall_t = max(fb_wall_t, lt)
        if fb_wall_t <= 0.0 and fb.lies == "outside":
            fb_wall_t = 0.2286

        x_from = _band_point(fb.x_from)
        x_centre = _band_point(fb.x_centre)
        if x_from is not None:
            x_min, x_max = x_from, x_from + sx
        elif x_centre is not None:
            x_min, x_max = x_centre - 0.5 * sx, x_centre + 0.5 * sx
        elif host is not None and fb.lies in ("inside", "under-floor"):
            hx_mid = 0.5 * (host.x_min + host.x_max)
            x_min, x_max = hx_mid - 0.5 * sx, hx_mid + 0.5 * sx
        elif (
            host is not None
            and fb.lies == "outside"
            and (fb.z_floor is not None or fb.z_top is not None or bool(fb.floor_stretches))
        ):
            gap_w = 0.2286
            x_max = host.x_min - gap_w
            x_min = x_max - sx
        else:
            _add_missing(
                missing_out,
                seen_missing,
                f"{fb.name}.x_from",
                "firebox x position is not given",
            )
            continue

        y_centre = _band_point(fb.y_centre)
        if y_centre is None:
            y_centre = 0.5 * (host.y_min + host.y_max) if host is not None else 0.0
        y_min, y_max = y_centre - 0.5 * sy, y_centre + 0.5 * sy

        z_floor = _band_point(fb.z_floor)
        z_top = _band_point(fb.z_top)
        h = _band_point(fb.height)
        if z_top is None and fb.lies == "under-floor" and host is not None:
            z_top = host.z_floor
        if z_top is None and z_floor is not None and h is not None:
            z_top = z_floor + h
        if z_floor is None and z_top is not None and h is not None:
            z_floor = z_top - h

        wall_z_top: float | None = None
        w_tops = [
            z
            for w_lin in fb.walls
            if "top" not in w_lin.faces and (z := _band_point(w_lin.z_to)) is not None
        ]
        if w_tops:
            wall_z_top = max(w_tops)
        elif fb.roof_z_springing is not None:
            wall_z_top = _band_point(fb.roof_z_springing)

        grate_z = _band_point(fb.grate_z)
        floor_pts: list[tuple[float, float]] = []
        for st in fb.floor_stretches:
            sx0 = _band_point(st.x_from)
            sx1 = _band_point(st.x_to)
            sz0 = _band_point(st.z)
            sz1 = _band_point(st.z_end)
            fx0 = sx0 if sx0 is not None else x_min
            fx1 = sx1 if sx1 is not None else x_max
            fz0 = sz0 if sz0 is not None else (z_floor if z_floor is not None else 0.0)
            fz1 = sz1 if sz1 is not None else fz0
            if not floor_pts or math.dist(floor_pts[-1], (fx0, fz0)) > 1e-6:
                floor_pts.append((fx0, fz0))
            if abs(fx1 - fx0) > 1e-6 or abs(fz1 - fz0) > 1e-6:
                floor_pts.append((fx1, fz1))

        if fb.plan == "semicircular-front":
            poly = _semicircular_front_polygon(x_min, x_max, y_min, y_max)
        elif fb.plan in ("round", "circle"):
            poly = _sample_ellipse(
                0.5 * (x_min + x_max),
                y_centre,
                0.5 * (x_max - x_min),
                0.5 * (y_max - y_min),
            )
        else:
            poly = _close_ring([(x_min, y_min), (x_max, y_min), (x_max, y_max), (x_min, y_max)])

        roof_in: tuple[tuple[float, float], ...] = ()
        roof_ex: tuple[tuple[float, float], ...] = ()
        if z_top is not None and fb.lies != "under-floor":
            zf_eff = z_floor if z_floor is not None else 0.0
            sp_z = (
                wall_z_top
                if (wall_z_top is not None and wall_z_top < z_top - 0.05)
                else (zf_eff + 0.65 * (z_top - zf_eff))
            )
            has_arched_fb_roof = (
                fb.roof_form in ("vault", "dome", "corbel", "roman")
                or fb.plan == "semicircular-front"
            )
            if z_top > sp_z + 0.04 and has_arched_fb_roof:
                roof_in, roof_ex = _sample_arch_pair(
                    x_min, x_max, sp_z, z_top - sp_z, max(fb_wall_t * 0.75, 0.15), None
                )
            elif fb_wall_t > 0.0:
                fb_rt = max(fb_wall_t * 0.75, 0.15)
                roof_in = ((x_min, z_top), (x_max, z_top))
                roof_ex = ((x_min, z_top + fb_rt), (x_max, z_top + fb_rt))

        out.append(
            FireboxPreview(
                name=fb.name,
                role=fb.role,
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
                z_floor=z_floor,
                z_top=z_top,
                plan=fb.plan,
                lies=fb.lies,
                wall_thickness_m=fb_wall_t,
                wall_z_top=wall_z_top,
                grate_z=grate_z,
                polygon=poly,
                floor_profile=tuple(floor_pts),
                roof_intrados=roof_in,
                roof_extrados=roof_ex,
            )
        )
    return tuple(out)


def _bag_wall_bounds(
    bw: BagWallSpec, ch_map: dict[str, PlanChamberPreview]
) -> tuple[float, float, float, float] | None:
    if bw.plan == "ring":
        rad = _band_positive(bw.radius)
        if rad is None:
            return None
        host = ch_map.get(bw.in_part) if bw.in_part else None
        cx = 0.5 * (host.x_min + host.x_max) if host is not None else 0.0
        cy = 0.5 * (host.y_min + host.y_max) if host is not None else 0.0
        return cx - rad, cx + rad, cy - rad, cy + rad

    x0 = _band_point(bw.x_from)
    x1 = _band_point(bw.x_to)
    y0 = _band_point(bw.y_from)
    y1 = _band_point(bw.y_to)
    thick = _band_positive(bw.thickness)
    if x0 is not None and x1 is None and thick is not None and bw.runs == "across":
        x1 = x0 + thick
    if y0 is not None and y1 is None and thick is not None and bw.runs == "along":
        y1 = y0 + thick
    if x0 is None or x1 is None or y0 is None or y1 is None:
        return None
    return min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)


def _extract_bag_walls(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
    missing_out: list[dict[str, str]],
    seen_missing: set[str],
) -> tuple[BagWallPreview, ...]:
    ch_map = {c.name: c for c in chambers}
    out: list[BagWallPreview] = []
    for bw in spec.bag_walls:
        bounds = _bag_wall_bounds(bw, ch_map)
        if bounds is None:
            _add_missing(
                missing_out,
                seen_missing,
                f"{bw.name}.geometry",
                "bag wall extent is not given",
            )
            continue
        x_min, x_max, y_min, y_max = bounds
        thick = _band_positive(bw.thickness)
        z_foot = _band_point(bw.z_foot)
        if z_foot is None and bw.in_part and bw.in_part in ch_map:
            z_foot = ch_map[bw.in_part].z_floor
        z_top = _band_point(bw.z_top)
        h = _band_point(bw.height)
        if z_top is None and z_foot is not None and h is not None:
            z_top = z_foot + h
        out.append(
            BagWallPreview(
                name=bw.name,
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
                z_foot=z_foot,
                z_top=z_top,
                thickness_m=thick,
            )
        )
    return tuple(out)


def _chimney_section_summary(
    chm: ChimneySpec,
) -> tuple[
    str | None,
    float | None,
    float | None,
    float | None,
    float | None,
    float | None,
    float | None,
]:
    shape: str | None = None
    secs = sorted(
        chm.sections,
        key=lambda s: _band_point(s.z) or 0.0,
    )

    def _sec_dims(
        sec: ChimneySectionSpec,
    ) -> tuple[str | None, float | None, float | None, float | None]:
        w = _band_positive(sec.width)
        d = _band_positive(sec.depth)
        dia = _band_positive(sec.diameter)
        if dia is None and w is None and d is None:
            area = _band_positive(sec.area)
            if area is not None and area > 0.0:
                if sec.shape == "circle":
                    dia = 2.0 * math.sqrt(area / math.pi)
                else:
                    w = d = math.sqrt(area)
        sh = sec.shape or ("circle" if dia is not None else ("rectangle" if (w or d) else None))
        return sh, w, d, dia

    width_m: float | None = None
    depth_m: float | None = None
    diameter_m: float | None = None
    top_width_m: float | None = None
    top_depth_m: float | None = None
    top_diameter_m: float | None = None
    has_missing_top_size = False
    for idx_s, sec in enumerate(secs):
        sh, w, d, dia = _sec_dims(sec)
        if shape is None and sh is not None:
            shape = sh
        if width_m is None and w is not None:
            width_m = w
        if depth_m is None and d is not None:
            depth_m = d
        if diameter_m is None and dia is not None:
            diameter_m = dia
        if idx_s > 0:
            if w is not None:
                top_width_m = w
            if d is not None:
                top_depth_m = d
            if dia is not None:
                top_diameter_m = dia
            if idx_s == len(secs) - 1 and w is None and d is None and dia is None:
                has_missing_top_size = True
    if shape is None:
        if diameter_m is not None:
            shape = "circle"
        elif width_m is not None or depth_m is not None:
            shape = "rectangle"
    is_tapering = chm.profile in ("tapered", "bottle", "cone") or (
        has_missing_top_size
        and diameter_m is not None
        and top_diameter_m is not None
        and top_diameter_m < diameter_m - 1e-3
    )
    if is_tapering and (
        (len(secs) <= 1 and top_width_m is None and top_depth_m is None and top_diameter_m is None)
        or has_missing_top_size
    ):
        factor = 0.34 if chm.profile == "bottle" or (diameter_m or 0.0) > 2.5 else 0.55
        if width_m is not None:
            top_width_m = factor * width_m
        if depth_m is not None:
            top_depth_m = factor * depth_m
        if diameter_m is not None:
            top_diameter_m = factor * diameter_m
    return shape, width_m, depth_m, diameter_m, top_width_m, top_depth_m, top_diameter_m


def _chimney_wall_thickness(chm: ChimneySpec) -> float:
    wall_t = 0.0
    for w in chm.walls:
        kt = _band_positive(w.known_thickness)
        if kt is not None:
            wall_t = max(wall_t, kt)
    return wall_t if wall_t > 0.0 else 0.1143


def _should_hide_resolved_chimney(spec: KilnSpec, chm: ChimneySpec) -> bool:
    if chm.name != "resolved-chimney":
        return False
    if any(r.form == "open" for r in spec.roofs):
        return True
    dk_set = set(spec.firing.draft_kinds) if spec.firing is not None else set()
    if "up" in dk_set and not ("down" in dk_set or "cross" in dk_set):
        return True
    if "climbing" in dk_set and spec.chambers:
        last_ch = spec.chambers[-1]
        last_rf = {r.name for r in spec.roofs if last_ch.name in r.over}
        last_wl = {
            w.name
            for w in spec.walls
            if last_ch.name in w.between and any(x in w.between for x in ("outside",))
        }
        exit_roles = {"exit-flue", "flue", "vent", "damper"}
        has_exit = any(
            (op.role in exit_roles or bool(set(op.also) & exit_roles))
            and (
                op.host == last_ch.name
                or op.host in last_rf
                or op.host in last_wl
                or last_ch.name in op.joins
            )
            for op in spec.openings
        )
        if has_exit:
            return True
    return False


def _extract_chimneys(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...] = (),
) -> tuple[ChimneyPreview, ...]:
    ch_map = {c.name: c for c in chambers}
    out: list[ChimneyPreview] = []
    for chm in spec.chimneys:
        if _should_hide_resolved_chimney(spec, chm):
            continue
        (
            shape,
            width_m,
            depth_m,
            diameter_m,
            top_width_m,
            top_depth_m,
            top_diameter_m,
        ) = _chimney_section_summary(chm)
        wall_t = _chimney_wall_thickness(chm)
        z_foot = _band_point(chm.z_foot)
        z_top = _band_point(chm.z_top)
        height_m = _band_positive(chm.height)
        if height_m is None and z_foot is not None and z_top is not None and z_top > z_foot:
            height_m = z_top - z_foot
        if z_top is None and z_foot is not None and height_m is not None:
            z_top = z_foot + height_m
        if z_foot is None and z_top is not None and height_m is not None:
            z_foot = z_top - height_m
        xc = _band_point(chm.x_centre)
        yc = _band_point(chm.y_centre)
        host = ch_map.get(chm.rises_from or "") or ch_map.get(chm.stands_over or "")
        flue_count: int | None = None
        if chm.sections:
            cnts = [c for s in chm.sections if (c := _band_positive(s.count)) is not None]
            if cnts:
                flue_count = max(1, round(cnts[0]))
        if host is not None:
            if chm.stands == "full-width-back" and host.width_m:
                cell_w = width_m or 0.2286
                if flue_count is None:
                    flue_count = max(1, round(host.width_m / max(cell_w + 0.114, 0.2)))
                width_m = host.width_m
                top_width_m = host.width_m
            if z_foot is None:
                z_foot = (
                    (host.spandrel_top_z or host.z_top or host.z_floor)
                    if chm.stands in ("on-roof", "over")
                    else host.z_floor
                )
                if z_top is None and height_m is not None:
                    z_top = z_foot + height_m
            if xc is None:
                if chm.stands in ("on-roof", "over", "inside") or chm.stands_over:
                    xc = 0.5 * (host.x_min + host.x_max)
                else:
                    outer_depth = (depth_m or diameter_m or 0.3) + 2.0 * wall_t
                    xc = host.x_max + max(host.wall_back_m, 0.22) + 0.5 * outer_depth
            if yc is None:
                yc = 0.5 * (host.y_min + host.y_max)
        out.append(
            ChimneyPreview(
                name=chm.name,
                shape=shape,
                x_centre=xc,
                y_centre=yc,
                width_m=width_m,
                depth_m=depth_m,
                diameter_m=diameter_m,
                z_foot=z_foot,
                z_top=z_top,
                height_m=height_m,
                top_width_m=top_width_m,
                top_depth_m=top_depth_m,
                top_diameter_m=top_diameter_m,
                wall_thickness_m=wall_t,
                stands=chm.stands,
                flue_count=flue_count,
                has_cap=bool(chm.cap),
            )
        )
    return tuple(out)


def _part_outer_y_span(
    part: PlanChamberPreview | FireboxPreview,
) -> tuple[float, float]:
    if isinstance(part, PlanChamberPreview):
        wl = part.wall_left_m or part.wall_thickness_m
        wr = part.wall_right_m or part.wall_thickness_m
        return part.y_min - wr, part.y_max + wl
    wt = part.wall_thickness_m if part.lies != "inside" else 0.0
    return part.y_min - wt, part.y_max + wt


def _part_top_z(
    part: PlanChamberPreview | FireboxPreview,
    roof_by_part: dict[str, SectionRoofPreview],
) -> float | None:
    if isinstance(part, PlanChamberPreview):
        rf = roof_by_part.get(part.name)
        rf_top = (
            (rf.z_crown + rf.thickness_m) if (rf is not None and rf.z_crown is not None) else None
        )
        cands = [z for z in (part.spandrel_top_z, part.z_top, rf_top) if z is not None]
        return max(cands) if cands else None
    cands = [z for z in (part.wall_z_top, part.z_top) if z is not None]
    return max(cands) if cands else None


def _extract_walls(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
    roofs: tuple[SectionRoofPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
    chosen_paths: set[str],
) -> tuple[WallPreview, ...]:
    part_map: dict[str, PlanChamberPreview | FireboxPreview] = {
        **{c.name: c for c in chambers},
        **{fb.name: fb for fb in fireboxes},
    }
    roof_by_part: dict[str, SectionRoofPreview] = {}
    for rf in roofs:
        for ch_name in rf.over:
            roof_by_part[ch_name] = rf

    out: list[WallPreview] = []
    for w in spec.walls:
        layers = _layers_from_lining(w.lining)
        t = (
            _band_positive(w.thickness)
            or _band_positive(w.lining.known_thickness)
            or sum(ly.thickness_m for ly in layers)
            or 0.2286
        )
        between_parts = [part_map[name] for name in w.between if name in part_map]

        x_from = _band_point(w.x_from)
        x_to = _band_point(w.x_to)
        x_face = _band_point(w.x_face)
        y_from = _band_point(w.y_from)
        y_to = _band_point(w.y_to)
        y_face = _band_point(w.y_face)

        runs = w.runs
        if runs is None and len(between_parts) >= 2:
            p0, p1 = between_parts[0], between_parts[1]
            dx_sep = max(p1.x_min - p0.x_max, p0.x_min - p1.x_max)
            dy_sep = max(p1.y_min - p0.y_max, p0.y_min - p1.y_max)
            runs = "along" if dy_sep > dx_sep + 0.05 else "across"
        elif runs is None and x_face is not None and y_face is None:
            runs = "across"
        elif runs is None and y_face is not None and x_face is None:
            runs = "along"

        x_min: float | None = None
        x_max: float | None = None
        if x_from is not None and x_to is not None:
            x_min, x_max = min(x_from, x_to), max(x_from, x_to)
        elif x_face is not None:
            x_min, x_max = x_face, x_face + t
        elif runs == "across" and len(between_parts) >= 2:
            ps_x = sorted(between_parts, key=lambda p: p.x_min)
            gap = ps_x[1].x_min - ps_x[0].x_max
            if gap >= 0.05:
                x_min, x_max = ps_x[0].x_max, ps_x[1].x_min
            else:
                cx = 0.5 * (ps_x[0].x_max + ps_x[1].x_min)
                x_min, x_max = cx - 0.5 * t, cx + 0.5 * t
        elif runs == "across" and len(between_parts) == 1:
            p0 = between_parts[0]
            x_min, x_max = p0.x_max, p0.x_max + t
        elif between_parts:
            x_min = min(p.x_min for p in between_parts)
            x_max = max(p.x_max for p in between_parts)

        y_min: float | None = None
        y_max: float | None = None
        if y_from is not None and y_to is not None:
            y_min, y_max = min(y_from, y_to), max(y_from, y_to)
        elif y_face is not None:
            y_min, y_max = y_face - 0.5 * t, y_face + 0.5 * t
        elif runs == "along" and len(between_parts) >= 2:
            ps_y = sorted(between_parts, key=lambda p: p.y_min)
            gap = ps_y[1].y_min - ps_y[0].y_max
            if gap >= 0.05:
                y_min, y_max = ps_y[0].y_max, ps_y[1].y_min
            else:
                cy = 0.5 * (ps_y[0].y_max + ps_y[1].y_min)
                y_min, y_max = cy - 0.5 * t, cy + 0.5 * t
        elif between_parts:
            y_spans = [_part_outer_y_span(p) for p in between_parts]
            y_min = min(s[0] for s in y_spans)
            y_max = max(s[1] for s in y_spans)

        if x_min is None or x_max is None or y_min is None or y_max is None:
            continue

        z_foot = _band_point(w.z_foot)
        if z_foot is None:
            floor_cands = [p.z_floor for p in between_parts if p.z_floor is not None]
            z_foot = min(floor_cands) if floor_cands else 0.0

        z_top = _band_point(w.z_top)
        if z_top is None:
            top_cands = [
                zt for p in between_parts if (zt := _part_top_z(p, roof_by_part)) is not None
            ]
            z_top = max(top_cands) if top_cands else z_foot + 1.0

        chosen = any(
            p == w.name or p.startswith((f"walls.{w.name}.", f"{w.name}.")) for p in chosen_paths
        )
        out.append(
            WallPreview(
                name=w.name,
                x_min=x_min,
                x_max=x_max,
                y_min=y_min,
                y_max=y_max,
                z_foot=z_foot,
                z_top=max(z_top, z_foot + 0.05),
                runs=runs,
                between=w.between,
                layers=layers,
                chosen=chosen,
            )
        )
    return tuple(out)


def _extract_substructures_and_ground(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
    chimneys: tuple[ChimneyPreview, ...],
) -> tuple[tuple[SubstructurePreview, ...], tuple[tuple[float, float], ...]]:
    ch_map = {c.name: c for c in chambers}
    chm_map = {c.name: c for c in chimneys}
    subs: list[SubstructurePreview] = []

    for ch in chambers:
        if ch.floor_thickness_m <= 0.0:
            continue
        fx0 = ch.x_min - (ch.wall_front_m or ch.wall_thickness_m)
        fx1 = ch.x_max + (ch.wall_back_m or ch.wall_thickness_m)
        fy0 = ch.y_min - (ch.wall_right_m or ch.wall_thickness_m)
        fy1 = ch.y_max + (ch.wall_left_m or ch.wall_thickness_m)
        poly_xz: tuple[tuple[float, float], ...] = ()
        z_min = ch.z_floor - ch.floor_thickness_m
        z_max = ch.z_floor
        if len(ch.floor_profile) >= 2:
            top_pts = list(ch.floor_profile)
            bot_pts = [(px, pz - ch.floor_thickness_m) for px, pz in reversed(top_pts)]
            poly_xz = _close_ring(top_pts + bot_pts)
            z_min = min(p[1] for p in poly_xz)
            z_max = max(p[1] for p in poly_xz)
        subs.append(
            SubstructurePreview(
                name=f"{ch.name}-floor",
                kind="floor",
                x_min=fx0,
                x_max=fx1,
                y_min=fy0,
                y_max=fy1,
                z_min=z_min,
                z_max=z_max,
                polygon_xz=poly_xz,
                material="brick",
            )
        )

    for post in spec.posts:
        kind: Literal["pier", "pedestal"] = "pier" if "pier" in post.name.lower() else "pedestal"
        host_ch = ch_map.get(post.in_part or "")
        host_chm = chm_map.get(post.in_part or "")
        pw = _band_positive(post.width) or 0.23
        pd = _band_positive(post.depth) or pw
        px = _band_point(post.x)
        py = _band_point(post.y)
        if px is None:
            if host_ch is not None:
                px = 0.5 * (host_ch.x_min + host_ch.x_max)
            elif host_chm is not None:
                px = host_chm.x_centre
        if py is None:
            if host_ch is not None:
                py = 0.5 * (host_ch.y_min + host_ch.y_max)
            elif host_chm is not None:
                py = host_chm.y_centre
            else:
                py = 0.0
        if px is None or py is None:
            continue
        zf = _band_point(post.z_foot)
        zt = _band_point(post.z_top)
        if zf is None:
            zf = 0.0
        if zt is None:
            if host_ch is not None:
                zt = host_ch.z_floor
            elif host_chm is not None and host_chm.z_foot is not None:
                zt = host_chm.z_foot
            else:
                zt = zf + 0.5
        subs.append(
            SubstructurePreview(
                name=post.name,
                kind=kind,
                x_min=px - 0.5 * pd,
                x_max=px + 0.5 * pd,
                y_min=py - 0.5 * pw,
                y_max=py + 0.5 * pw,
                z_min=min(zf, zt),
                z_max=max(zf, zt),
                material=post.material,
            )
        )

    for mv in spec.movings:
        moved = [ch_map[m] for m in mv.moves if m in ch_map]
        if not moved and chambers:
            moved = [chambers[0]]
        if not moved:
            continue
        car_x0 = min(c.x_min - (c.wall_front_m or c.wall_thickness_m) for c in moved)
        car_x1 = max(c.x_max + (c.wall_back_m or c.wall_thickness_m) for c in moved)
        car_y0 = min(c.y_min - (c.wall_right_m or c.wall_thickness_m) for c in moved)
        car_y1 = max(c.y_max + (c.wall_left_m or c.wall_thickness_m) for c in moved)
        mw = _band_positive(mv.width)
        ml = _band_positive(mv.length)
        if ml is not None:
            cx = 0.5 * (car_x0 + car_x1)
            car_x0, car_x1 = cx - 0.5 * ml, cx + 0.5 * ml
        if mw is not None:
            cy = 0.5 * (car_y0 + car_y1)
            car_y0, car_y1 = cy - 0.5 * mw, cy + 0.5 * mw
        top_z = min(c.z_floor for c in moved)
        deck_bot = top_z - 0.15
        frame_bot = deck_bot - 0.18
        rail_bot = frame_bot - 0.12
        subs.append(
            SubstructurePreview(
                name=f"{mv.name}-deck",
                kind="car-deck",
                x_min=car_x0,
                x_max=car_x1,
                y_min=car_y0,
                y_max=car_y1,
                z_min=deck_bot,
                z_max=top_z,
                material="ifb",
            )
        )
        subs.append(
            SubstructurePreview(
                name=f"{mv.name}-frame",
                kind="car-frame",
                x_min=car_x0,
                x_max=car_x1,
                y_min=car_y0,
                y_max=car_y1,
                z_min=frame_bot,
                z_max=deck_bot,
                material="steel",
            )
        )
        cy = 0.5 * (car_y0 + car_y1)
        gauge = max(0.35, 0.34 * (car_y1 - car_y0))
        for side, ry in (("left", cy + gauge), ("right", cy - gauge)):
            subs.append(
                SubstructurePreview(
                    name=f"{mv.name}-rail-{side}",
                    kind="rail",
                    x_min=car_x0 - 0.4,
                    x_max=car_x1 + 0.4,
                    y_min=ry - 0.03,
                    y_max=ry + 0.03,
                    z_min=rail_bot,
                    z_max=frame_bot,
                    material="steel",
                )
            )

    spans: list[tuple[float, float, float, float]] = []
    for fb in fireboxes:
        if fb.lies == "below" or fb.z_floor is None:
            continue
        pad_x = fb.wall_thickness_m if fb.lies == "outside" else 0.0
        base_z = fb.floor_profile[0][1] if fb.floor_profile else fb.z_floor
        end_z = fb.floor_profile[-1][1] if fb.floor_profile else fb.z_floor
        spans.append((fb.x_min - pad_x, fb.x_max + pad_x, base_z - 0.11, end_z - 0.11))
    for ch in chambers:
        ft = ch.floor_thickness_m
        bx0 = ch.x_min - (ch.wall_front_m or ch.wall_thickness_m)
        bx1 = ch.x_max + (ch.wall_back_m or ch.wall_thickness_m)
        z0 = (ch.floor_profile[0][1] if ch.floor_profile else ch.z_floor) - ft
        z1 = (ch.floor_profile[-1][1] if ch.floor_profile else ch.z_floor) - ft
        spans.append((bx0, bx1, z0, z1))
    for chm in chimneys:
        if (
            chm.x_centre is None
            or chm.z_foot is None
            or chm.stands in ("on-roof", "over", "inside")
        ):
            continue
        hx = 0.5 * (chm.depth_m or chm.diameter_m or 0.3) + chm.wall_thickness_m
        spans.append((chm.x_centre - hx, chm.x_centre + hx, chm.z_foot - 0.11, chm.z_foot - 0.11))

    ground_pts: list[tuple[float, float]] = []
    if spans:
        spans.sort(key=lambda item: item[0])
        min_x = min(s[0] for s in spans)
        max_x = max(s[1] for s in spans)
        min_z = min(min(s[2], s[3]) for s in spans)
        max_z = max(max(s[2], s[3]) for s in spans)
        climb_slope = _band_point(spec.climb) or 0.0
        is_climbing = (max_z - min_z) > 0.15 or abs(climb_slope) > 0.02
        if is_climbing:
            ground_pts.append((min_x - 0.65, spans[0][2]))
            for bx0, bx1, z0, z1 in spans:
                if abs(bx0 - ground_pts[-1][0]) > 1e-4 or abs(z0 - ground_pts[-1][1]) > 1e-4:
                    ground_pts.append((bx0, z0))
                if abs(bx1 - ground_pts[-1][0]) > 1e-4 or abs(z1 - ground_pts[-1][1]) > 1e-4:
                    ground_pts.append((bx1, z1))
            ground_pts.append((max_x + 0.65, spans[-1][3]))
            bot_z = min_z - 0.35
            poly_earth = _close_ring([*ground_pts, (max_x + 0.65, bot_z), (min_x - 0.65, bot_z)])
            all_y = [
                *(c.y_min for c in chambers),
                *(c.y_max for c in chambers),
                *(fb.y_min for fb in fireboxes),
                *(fb.y_max for fb in fireboxes),
            ]
            y_lo = min(all_y) - 0.3 if all_y else -0.6
            y_hi = max(all_y) + 0.3 if all_y else 0.6
            subs.append(
                SubstructurePreview(
                    name="hillside",
                    kind="hillside",
                    x_min=min_x - 0.65,
                    x_max=max_x + 0.65,
                    y_min=y_lo,
                    y_max=y_hi,
                    z_min=bot_z,
                    z_max=max(p[1] for p in ground_pts),
                    polygon_xz=poly_earth,
                    material="earth",
                )
            )
        else:
            ground_pts = [(min_x - 0.6, min_z), (max_x + 0.6, min_z)]

    return tuple(subs), tuple(ground_pts)


def _compute_plan_bounds(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
    chimneys: tuple[ChimneyPreview, ...],
    walls: tuple[WallPreview, ...] = (),
) -> dict[str, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for ch in chambers:
        wf = ch.wall_front_m or ch.wall_thickness_m
        wb = ch.wall_back_m or ch.wall_thickness_m
        wr = ch.wall_right_m or ch.wall_thickness_m
        wl = ch.wall_left_m or ch.wall_thickness_m
        xs.extend((ch.x_min - wf, ch.x_max + wb))
        ys.extend((ch.y_min - wr, ch.y_max + wl))
    for w in walls:
        xs.extend((w.x_min, w.x_max))
        ys.extend((w.y_min, w.y_max))
    for fb in fireboxes:
        pad = fb.wall_thickness_m if fb.lies != "inside" else 0.0
        xs.extend((fb.x_min - pad, fb.x_max + pad))
        ys.extend((fb.y_min - pad, fb.y_max + pad))
    chm_spec_map = {c.name: c for c in spec.chimneys}
    for chm in chimneys:
        if chm.x_centre is None or chm.y_centre is None:
            continue
        chm_spec = chm_spec_map.get(chm.name)
        wall_t = 0.0
        if chm_spec is not None:
            for w in chm_spec.walls:
                kt = _band_positive(w.known_thickness)
                if kt is not None:
                    wall_t = max(wall_t, kt)
        dx = chm.depth_m or chm.diameter_m or 0.0
        dy = chm.width_m or chm.diameter_m or 0.0
        xs.extend((chm.x_centre - 0.5 * dx - wall_t, chm.x_centre + 0.5 * dx + wall_t))
        ys.extend((chm.y_centre - 0.5 * dy - wall_t, chm.y_centre + 0.5 * dy + wall_t))
    if not xs or not ys:
        return None
    return {"min_x": min(xs), "max_x": max(xs), "min_y": min(ys), "max_y": max(ys)}


def _compute_section_bounds(
    chambers: tuple[PlanChamberPreview, ...],
    roofs: tuple[SectionRoofPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
    bag_walls: tuple[BagWallPreview, ...],
    chimneys: tuple[ChimneyPreview, ...],
    walls: tuple[WallPreview, ...] = (),
    substructures: tuple[SubstructurePreview, ...] = (),
) -> dict[str, float] | None:
    xs: list[float] = []
    zs: list[float] = []
    for ch in chambers:
        wf = ch.wall_front_m or ch.wall_thickness_m
        wb = ch.wall_back_m or ch.wall_thickness_m
        xs.extend((ch.x_min - wf, ch.x_max + wb))
        zs.append(ch.z_floor)
        if ch.z_top is not None:
            zs.append(ch.z_top)
        if ch.spandrel_top_z is not None:
            zs.append(ch.spandrel_top_z)
    for w in walls:
        xs.extend((w.x_min, w.x_max))
        zs.extend((w.z_foot, w.z_top))
    for rf in roofs:
        for px, pz in (*rf.intrados, *rf.extrados):
            xs.append(px)
            zs.append(pz)
        if rf.z_springing is not None:
            zs.append(rf.z_springing)
        if rf.z_crown is not None:
            zs.extend((rf.z_crown, rf.z_crown + rf.thickness_m))
    for fb in fireboxes:
        pad = fb.wall_thickness_m if fb.lies != "inside" else 0.0
        xs.extend((fb.x_min - pad, fb.x_max + pad))
        if fb.z_floor is not None:
            zs.append(fb.z_floor)
        if fb.z_top is not None:
            zs.append(fb.z_top)
        for px, pz in (*fb.roof_intrados, *fb.roof_extrados):
            xs.append(px)
            zs.append(pz)
    for bw in bag_walls:
        xs.extend((bw.x_min, bw.x_max))
        if bw.z_foot is not None:
            zs.append(bw.z_foot)
        if bw.z_top is not None:
            zs.append(bw.z_top)
    for chm in chimneys:
        if chm.x_centre is not None:
            dx = chm.depth_m or chm.diameter_m or 0.0
            xs.extend((chm.x_centre - 0.5 * dx, chm.x_centre + 0.5 * dx))
        if chm.z_foot is not None:
            zs.append(chm.z_foot)
        if chm.z_top is not None:
            zs.append(chm.z_top)
    for sub in substructures:
        if sub.kind != "hillside":
            xs.extend((sub.x_min, sub.x_max))
        zs.extend((sub.z_min, sub.z_max))
    if not xs or not zs:
        return None
    return {"min_x": min(xs), "max_x": max(xs), "min_z": min(zs), "max_z": max(zs)}


def _compute_front_section_bounds(
    chambers: tuple[PlanChamberPreview, ...],
    roofs: tuple[SectionRoofPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
    chimneys: tuple[ChimneyPreview, ...],
    openings: tuple[OpeningPreview, ...],
    walls: tuple[WallPreview, ...] = (),
    substructures: tuple[SubstructurePreview, ...] = (),
) -> dict[str, float] | None:
    ys: list[float] = []
    zs: list[float] = []
    for ch in chambers:
        wr = ch.wall_right_m or ch.wall_thickness_m
        wl = ch.wall_left_m or ch.wall_thickness_m
        ys.extend((ch.y_min - wr, ch.y_max + wl))
        zs.append(ch.z_floor)
        if ch.z_top is not None:
            zs.append(ch.z_top)
        if ch.spandrel_top_z is not None:
            zs.append(ch.spandrel_top_z)
    for w in walls:
        ys.extend((w.y_min, w.y_max))
        zs.extend((w.z_foot, w.z_top))
    for rf in roofs:
        for py, pz in (*rf.transverse_intrados, *rf.transverse_extrados):
            ys.append(py)
            zs.append(pz)
        if rf.z_springing is not None:
            zs.append(rf.z_springing)
        if rf.z_crown is not None:
            zs.extend((rf.z_crown, rf.z_crown + rf.thickness_m))
    for fb in fireboxes:
        pad = fb.wall_thickness_m if fb.lies != "inside" else 0.0
        ys.extend((fb.y_min - pad, fb.y_max + pad))
        if fb.z_floor is not None:
            zs.append(fb.z_floor)
        if fb.z_top is not None:
            zs.append(fb.z_top)
    for chm in chimneys:
        if chm.y_centre is not None:
            dy = (chm.width_m or chm.diameter_m or 0.0) + 2.0 * chm.wall_thickness_m
            ys.extend((chm.y_centre - 0.5 * dy, chm.y_centre + 0.5 * dy))
        if chm.z_foot is not None:
            zs.append(chm.z_foot)
        if chm.z_top is not None:
            zs.append(chm.z_top)
    for op in openings:
        if op.y_centre is not None:
            hw = 0.5 * (op.width_m or op.diameter_m or 0.0)
            ys.extend((op.y_centre - hw, op.y_centre + hw))
        if op.z_foot is not None:
            zs.append(op.z_foot)
        if op.z_top is not None:
            zs.append(op.z_top)
    for sub in substructures:
        if sub.kind != "hillside":
            ys.extend((sub.y_min, sub.y_max))
            zs.extend((sub.z_min, sub.z_max))
    if not ys or not zs:
        return None
    return {"min_y": min(ys), "max_y": max(ys), "min_z": min(zs), "max_z": max(zs)}


def _is_chosen(chosen_paths: set[str], name: str, *suffixes: str) -> bool:
    for suf in suffixes:
        if f"{name}.{suf}" in chosen_paths or f"chambers.{name}.{suf}" in chosen_paths:
            return True
    return any(p.startswith(f"{name}.") and any(s in p for s in suffixes) for p in chosen_paths)


def _build_dimensions(
    chambers: tuple[PlanChamberPreview, ...],
    roofs: tuple[SectionRoofPreview, ...],
    chimneys: tuple[ChimneyPreview, ...],
    chosen_paths: set[str] | None = None,
) -> tuple[DimensionCallout, ...]:
    cpaths = chosen_paths or set()
    dims: list[DimensionCallout] = []
    multi_ch = len(chambers) > 1
    ch_map = {c.name: c for c in chambers}
    for ch in chambers:
        prefix = f"{ch.name} " if multi_ch else "Chamber "
        cy = 0.5 * (ch.y_min + ch.y_max)
        if ch.diameter_m is not None:
            dims.append(
                DimensionCallout(
                    f"{prefix}diameter",
                    ch.diameter_m,
                    "plan",
                    chosen=_is_chosen(cpaths, ch.name, "diameter"),
                    x0=ch.x_min,
                    x1=ch.x_max,
                    y0=cy,
                    y1=cy,
                    axis="h",
                )
            )
        else:
            if ch.length_m is not None:
                dims.append(
                    DimensionCallout(
                        f"{prefix}length",
                        ch.length_m,
                        "plan",
                        chosen=_is_chosen(cpaths, ch.name, "length"),
                        x0=ch.x_min,
                        x1=ch.x_max,
                        y0=ch.y_min - (ch.wall_right_m or ch.wall_thickness_m) - 0.18,
                        y1=ch.y_min - (ch.wall_right_m or ch.wall_thickness_m) - 0.18,
                        axis="h",
                    )
                )
            if ch.width_m is not None:
                dims.append(
                    DimensionCallout(
                        f"{prefix}width",
                        ch.width_m,
                        "plan",
                        chosen=_is_chosen(cpaths, ch.name, "width"),
                        x0=ch.x_min - (ch.wall_front_m or ch.wall_thickness_m) - 0.18,
                        x1=ch.x_min - (ch.wall_front_m or ch.wall_thickness_m) - 0.18,
                        y0=ch.y_min,
                        y1=ch.y_max,
                        axis="v",
                    )
                )
        if ch.wall_thickness_m > 0.0:
            dims.append(
                DimensionCallout(
                    f"{prefix}wall thickness",
                    ch.wall_thickness_m,
                    "plan",
                    chosen=_is_chosen(cpaths, ch.name, "wall", "lining"),
                    x0=ch.x_max,
                    x1=ch.x_max + (ch.wall_back_m or ch.wall_thickness_m),
                    y0=ch.y_max,
                    y1=ch.y_max,
                    axis="h",
                )
            )
        if ch.z_top is not None and ch.z_top > ch.z_floor:
            dims.append(
                DimensionCallout(
                    f"{prefix}height",
                    ch.z_top - ch.z_floor,
                    "section",
                    chosen=_is_chosen(cpaths, ch.name, "z_top", "height"),
                    x0=ch.x_min - (ch.wall_front_m or ch.wall_thickness_m) - 0.15,
                    x1=ch.x_min - (ch.wall_front_m or ch.wall_thickness_m) - 0.15,
                    y0=ch.z_floor,
                    y1=ch.z_top,
                    axis="v",
                )
            )
    multi_rf = len(roofs) > 1
    for rf in roofs:
        prefix = f"{rf.name} " if multi_rf else "Roof "
        covered = [ch_map[name] for name in rf.over if name in ch_map]
        rf_x0 = min((c.x_min for c in covered), default=0.0)
        rf_x1 = max((c.x_max for c in covered), default=(rf.span_m or 0.0))
        rf_xm = rf.x_crown if rf.x_crown is not None else 0.5 * (rf_x0 + rf_x1)
        if rf.span_m is not None and rf.span_m > 0.0:
            dims.append(
                DimensionCallout(
                    f"{prefix}span",
                    rf.span_m,
                    "section",
                    chosen=_is_chosen(cpaths, rf.name, "span"),
                    x0=rf_x0,
                    x1=rf_x1,
                    y0=rf.z_springing,
                    y1=rf.z_springing,
                    axis="h",
                )
            )
        if rf.rise_m is not None and rf.rise_m > 0.0:
            dims.append(
                DimensionCallout(
                    f"{prefix}rise",
                    rf.rise_m,
                    "section",
                    chosen=_is_chosen(cpaths, rf.name, "rise", "springing"),
                    x0=rf_xm,
                    x1=rf_xm,
                    y0=rf.z_springing,
                    y1=rf.z_crown,
                    axis="v",
                )
            )
        if rf.thickness_m > 0.0:
            dims.append(
                DimensionCallout(
                    f"{prefix}thickness",
                    rf.thickness_m,
                    "section",
                    chosen=_is_chosen(cpaths, rf.name, "thickness", "cover"),
                )
            )
    multi_chm = len(chimneys) > 1
    for chm in chimneys:
        prefix = f"{chm.name} " if multi_chm else "Chimney "
        if chm.height_m is not None and chm.height_m > 0.0:
            hx = 0.5 * (chm.depth_m or chm.diameter_m or 0.3) + chm.wall_thickness_m + 0.18
            xc = (chm.x_centre + hx) if chm.x_centre is not None else None
            dims.append(
                DimensionCallout(
                    f"{prefix}height",
                    chm.height_m,
                    "section",
                    chosen=_is_chosen(cpaths, chm.name, "height", "z_top"),
                    x0=xc,
                    x1=xc,
                    y0=chm.z_foot,
                    y1=chm.z_top,
                    axis="v",
                )
            )
    return tuple(dims)


def _extract_openings(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
    walls: tuple[WallPreview, ...] = (),
    roofs: tuple[SectionRoofPreview, ...] = (),
    chimneys: tuple[ChimneyPreview, ...] = (),
    bag_walls: tuple[BagWallPreview, ...] = (),
) -> tuple[OpeningPreview, ...]:
    ch_map = {c.name: c for c in chambers}
    fb_map = {fb.name: fb for fb in fireboxes}
    wall_map = {w.name: w for w in walls}
    rf_map = {r.name: r for r in roofs}
    chm_map = {c.name: c for c in chimneys}
    bw_map = {b.name: b for b in bag_walls}
    ch_specs = {c.name: c for c in spec.chambers}
    op_map: dict[str, OpeningPreview] = {}
    out: list[OpeningPreview] = []

    default_cy = (
        sum(0.5 * (c.y_min + c.y_max) for c in chambers) / len(chambers) if chambers else 0.0
    )

    for op in spec.openings:
        w = _band_positive(op.width)
        h = _band_positive(op.height)
        d = _band_positive(op.diameter)
        host_name = op.host
        host_ch = ch_map.get(host_name) if host_name else None
        host_fb = fb_map.get(host_name) if host_name else None
        host_wall = wall_map.get(host_name) if host_name else None
        host_rf = rf_map.get(host_name) if host_name else None
        host_chm = chm_map.get(host_name) if host_name else None
        host_bw = bw_map.get(host_name) if host_name else None
        host_op = op_map.get(host_name) if host_name else None

        wall_t = 0.2286
        if host_ch is not None:
            if op.face == "front" and host_ch.wall_front_m > 0.0:
                wall_t = host_ch.wall_front_m
            elif op.face == "back" and host_ch.wall_back_m > 0.0:
                wall_t = host_ch.wall_back_m
            elif op.face == "left" and host_ch.wall_left_m > 0.0:
                wall_t = host_ch.wall_left_m
            elif op.face == "right" and host_ch.wall_right_m > 0.0:
                wall_t = host_ch.wall_right_m
            elif host_ch.wall_thickness_m > 0.0:
                wall_t = host_ch.wall_thickness_m
            if op.face and host_ch.name in ch_specs:
                for w_lin in ch_specs[host_ch.name].walls:
                    if op.face in w_lin.faces or "all" in w_lin.faces:
                        lt = _band_positive(w_lin.known_thickness)
                        if lt is not None and lt > 0.0:
                            wall_t = lt
                            break
        elif host_wall is not None:
            wall_t = (
                (host_wall.y_max - host_wall.y_min)
                if host_wall.runs == "along"
                else (host_wall.x_max - host_wall.x_min)
            )
        elif host_fb is not None and host_fb.wall_thickness_m > 0.0:
            wall_t = host_fb.wall_thickness_m
        elif host_rf is not None and host_rf.thickness_m > 0.0:
            wall_t = host_rf.thickness_m
        elif host_chm is not None:
            wall_t = host_chm.wall_thickness_m
        elif host_bw is not None and host_bw.thickness_m is not None:
            wall_t = host_bw.thickness_m
        elif host_op is not None:
            wall_t = host_op.wall_thickness_m

        xc = _band_point(op.x)
        yc = _band_point(op.y)
        zf = _band_point(op.z_foot)
        zc = _band_point(op.z)
        if h is None and d is None and host_rf is not None and host_rf.thickness_m > 0.0:
            h = host_rf.thickness_m
        eff_h = h if h is not None else d
        if zf is None and zc is not None and eff_h is not None:
            zf = zc - 0.5 * eff_h
        zt = (zf + eff_h) if (zf is not None and eff_h is not None) else None

        brg = _band_point(op.bearing)
        if brg is not None and host_ch is not None and (xc is None or yc is None):
            rad = math.radians(brg) if abs(brg) > 2.0 * math.pi + 1e-3 else brg
            hx = 0.5 * (host_ch.x_min + host_ch.x_max)
            hy = 0.5 * (host_ch.y_min + host_ch.y_max)
            rx = 0.5 * (host_ch.x_max - host_ch.x_min)
            ry = 0.5 * (host_ch.y_max - host_ch.y_min)
            if xc is None:
                xc = hx + rx * math.cos(rad)
            if yc is None:
                yc = hy + ry * math.sin(rad)

        if xc is None:
            if host_ch is not None:
                if op.face == "front":
                    xc = host_ch.x_min
                elif op.face == "back":
                    xc = host_ch.x_max
                else:
                    xc = 0.5 * (host_ch.x_min + host_ch.x_max)
            elif host_fb is not None:
                xc = host_fb.x_min if op.face == "front" else 0.5 * (host_fb.x_min + host_fb.x_max)
            elif host_wall is not None:
                xc = 0.5 * (host_wall.x_min + host_wall.x_max)
            elif host_rf is not None:
                if host_rf.x_crown is not None:
                    xc = host_rf.x_crown
                elif host_rf.intrados:
                    xc = 0.5 * (host_rf.intrados[0][0] + host_rf.intrados[-1][0])
            elif host_chm is not None:
                xc = host_chm.x_centre
            elif host_bw is not None:
                xc = 0.5 * (host_bw.x_min + host_bw.x_max)
            elif host_op is not None:
                xc = host_op.x_centre

        if yc is None:
            if host_ch is not None:
                if op.face == "left":
                    yc = host_ch.y_max
                elif op.face == "right":
                    yc = host_ch.y_min
                else:
                    yc = 0.5 * (host_ch.y_min + host_ch.y_max)
            elif host_fb is not None:
                yc = 0.5 * (host_fb.y_min + host_fb.y_max)
            elif host_wall is not None:
                yc = 0.5 * (host_wall.y_min + host_wall.y_max)
            elif host_rf is not None:
                covered_y = [ch_map[c] for c in host_rf.over if c in ch_map]
                yc = (
                    sum(0.5 * (c.y_min + c.y_max) for c in covered_y) / len(covered_y)
                    if covered_y
                    else default_cy
                )
            elif host_chm is not None:
                yc = host_chm.y_centre
            elif host_bw is not None:
                yc = 0.5 * (host_bw.y_min + host_bw.y_max)
            elif host_op is not None:
                yc = host_op.y_centre

        if zf is None:
            if host_ch is not None:
                zf = host_ch.z_floor
            elif host_wall is not None:
                zf = host_wall.z_foot
            elif host_fb is not None and host_fb.z_floor is not None:
                zf = host_fb.z_floor
            elif host_rf is not None and host_rf.z_crown is not None:
                zf = host_rf.z_crown
            elif host_chm is not None and host_chm.z_foot is not None:
                zf = host_chm.z_foot
            elif host_bw is not None and host_bw.z_foot is not None:
                zf = host_bw.z_foot
            elif host_op is not None and host_op.z_foot is not None:
                host_mid = 0.5 * (host_op.z_foot + (host_op.z_top or host_op.z_foot + 0.5))
                zf = host_mid - 0.5 * (eff_h or 0.1)
            if zf is not None and eff_h is not None:
                zt = zf + eff_h

        host_cy = (
            0.5 * (host_ch.y_min + host_ch.y_max)
            if host_ch is not None
            else (
                0.5 * (host_wall.y_min + host_wall.y_max) if host_wall is not None else default_cy
            )
        )
        host_hy = (
            0.5 * (host_ch.y_max - host_ch.y_min)
            if host_ch is not None
            else (0.5 * (host_wall.y_max - host_wall.y_min) if host_wall is not None else 0.5)
        )

        def _in_sec(
            py: float | None,
            _face: str | None = op.face,
            _hw_runs: str | None = host_wall.runs if host_wall is not None else None,
            _cy: float = host_cy,
            _hy: float = host_hy,
        ) -> bool:
            if _face in ("left", "right") or _hw_runs == "along":
                return False
            return not (py is not None and abs(py - _cy) > max(0.35, 0.35 * _hy))

        def _record(
            item: OpeningPreview,
            *,
            primary: bool = False,
            _op_name: str = op.name,
        ) -> None:
            out.append(item)
            if primary and _op_name not in op_map:
                op_map[_op_name] = item

        if op.members:
            emitted_member = False
            for idx_m, m in enumerate(op.members):
                mw = _band_positive(m.width) or w
                mh = _band_positive(m.height) or h
                md = _band_positive(m.diameter) or d
                if mw is None and mh is None and md is None:
                    continue
                m_eff_h = mh if mh is not None else md
                mxf = _band_point(m.x) if m.x is not None else xc
                myf = _band_point(m.y) if m.y is not None else yc
                mzf = zf
                if m.z is not None:
                    mz_p = _band_point(m.z)
                    if mz_p is not None and m_eff_h is not None:
                        mzf = mz_p - 0.5 * m_eff_h
                mzt = (mzf + m_eff_h) if (mzf is not None and m_eff_h is not None) else zt
                n_rep = max(1, min(int(m.n), 12))
                for k_m in range(n_rep):
                    mx_k, my_k = mxf, myf
                    if n_rep > 1 and m.x is None and m.y is None and host_ch is not None:
                        frac = (k_m + 1.0) / (n_rep + 1.0)
                        if op.face in ("left", "right", "roof"):
                            mx_k = host_ch.x_min + frac * (host_ch.x_max - host_ch.x_min)
                        else:
                            my_k = host_ch.y_min + frac * (host_ch.y_max - host_ch.y_min)
                    op_name = (
                        f"{op.name}-{idx_m + 1}-{k_m + 1}"
                        if n_rep > 1 or len(op.members) > 1
                        else op.name
                    )
                    _record(
                        OpeningPreview(
                            name=op_name,
                            kind=op.role or "opening",
                            on_part=host_name,
                            face=op.face,
                            x_centre=mx_k,
                            y_centre=my_k,
                            z_foot=mzf,
                            z_top=mzt,
                            width_m=mw,
                            height_m=mh,
                            diameter_m=md,
                            wall_thickness_m=wall_t,
                            shape=op.shape,
                            in_section=_in_sec(my_k),
                        ),
                        primary=(idx_m == 0 and k_m == 0),
                    )
                    emitted_member = True
            if emitted_member:
                continue

        if w is None and h is None and d is None:
            continue

        cnt_pt = _band_positive(op.count)
        cnt_n = round(cnt_pt) if cnt_pt is not None else 1
        if (
            2 <= cnt_n <= 24
            and op.pattern is not None
            and op.pattern.kind == "ring"
            and host_ch is not None
        ):
            hx = 0.5 * (host_ch.x_min + host_ch.x_max)
            hy = 0.5 * (host_ch.y_min + host_ch.y_max)
            rx = _band_positive(op.pattern.radius) or 0.5 * (host_ch.x_max - host_ch.x_min)
            ry = _band_positive(op.pattern.radius) or 0.5 * (host_ch.y_max - host_ch.y_min)
            phase = _band_point(op.pattern.phase) or 0.0
            for k_c in range(cnt_n):
                ang = phase + (2.0 * math.pi * k_c) / cnt_n
                kx = hx + rx * math.cos(ang)
                ky = hy + ry * math.sin(ang)
                _record(
                    OpeningPreview(
                        name=f"{op.name}-{k_c + 1}",
                        kind=op.role or "opening",
                        on_part=host_name,
                        face=op.face,
                        x_centre=kx,
                        y_centre=ky,
                        z_foot=zf,
                        z_top=zt,
                        width_m=w,
                        height_m=h,
                        diameter_m=d,
                        wall_thickness_m=wall_t,
                        shape=op.shape,
                        in_section=_in_sec(ky),
                    ),
                    primary=(k_c == 0),
                )
            continue

        span_host = host_ch or host_wall
        if 2 <= cnt_n <= 24 and span_host is not None and op.x is None and op.y is None:
            for k_c in range(cnt_n):
                frac = (k_c + 1.0) / (cnt_n + 1.0)
                kx, ky = xc, yc
                if op.face in ("left", "right", "roof"):
                    kx = span_host.x_min + frac * (span_host.x_max - span_host.x_min)
                else:
                    ky = span_host.y_min + frac * (span_host.y_max - span_host.y_min)
                _record(
                    OpeningPreview(
                        name=f"{op.name}-{k_c + 1}",
                        kind=op.role or "opening",
                        on_part=host_name,
                        face=op.face,
                        x_centre=kx,
                        y_centre=ky,
                        z_foot=zf,
                        z_top=zt,
                        width_m=w,
                        height_m=h,
                        diameter_m=d,
                        wall_thickness_m=wall_t,
                        shape=op.shape,
                        in_section=_in_sec(ky),
                    ),
                    primary=(k_c == 0),
                )
            continue

        _record(
            OpeningPreview(
                name=op.name,
                kind=op.role or "opening",
                on_part=host_name,
                face=op.face,
                x_centre=xc,
                y_centre=yc,
                z_foot=zf,
                z_top=zt,
                width_m=w,
                height_m=h,
                diameter_m=d,
                wall_thickness_m=wall_t,
                shape=op.shape,
                in_section=_in_sec(yc),
            ),
            primary=True,
        )
    return tuple(out)


def _extract_flues(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
) -> tuple[FluePreview, ...]:
    ch_map = {c.name: c for c in chambers}
    out: list[FluePreview] = []
    for fl in spec.flues:
        w = _band_positive(fl.width) or _band_positive(fl.diameter)
        h = _band_positive(fl.height) or _band_positive(fl.diameter)
        d = _band_positive(fl.depth) or _band_positive(fl.length)
        x0 = _band_point(fl.x_from)
        x1 = _band_point(fl.x_to)
        xc = _band_point(fl.x_centre)
        yc = _band_point(fl.y_centre)
        if x0 is None and x1 is None and xc is not None and (d or w):
            dx = d or w or 0.15
            x0, x1 = xc - 0.5 * dx, xc + 0.5 * dx
        elif x0 is None and x1 is None and fl.joins:
            joined = [ch_map[j] for j in fl.joins if j in ch_map]
            if joined:
                x0 = joined[0].x_max
                x1 = joined[1].x_min if len(joined) > 1 else x0 + (d or 0.23)
        if x0 is None or x1 is None:
            continue
        if yc is None:
            yc = 0.0
        wy = w or 0.15
        zf = _band_point(fl.z_floor)
        zt = _band_point(fl.z_top)
        if zf is None and chambers:
            zf = chambers[0].z_floor
        if zt is None and zf is not None and h is not None:
            zt = zf + h
        out.append(
            FluePreview(
                name=fl.name,
                form=fl.form,
                x_min=min(x0, x1),
                x_max=max(x0, x1),
                y_min=yc - 0.5 * wy,
                y_max=yc + 0.5 * wy,
                z_floor=zf,
                z_top=zt,
                width_m=w,
                height_m=h,
            )
        )
    return tuple(out)


def _extract_settings(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
) -> tuple[SettingPreview, ...]:
    ch_spec_map = {c.name: c for c in spec.chambers}
    out: list[SettingPreview] = []
    clearance = 0.1143  # 4.5 in side/front combustion clearance (Olsen p. 171)
    floor_clear = 0.0635  # 2.5 in under setter (Olsen p. 172)
    for ch in chambers:
        cs = ch_spec_map.get(ch.name)
        if cs is not None and cs.holds in ("fire", "combustion"):
            continue
        if ch.x_max - ch.x_min <= 2.0 * clearance or ch.y_max - ch.y_min <= 2.0 * clearance:
            continue
        z_top = ch.z_top if (ch.z_top is not None and ch.z_top > ch.z_floor) else ch.z_floor + 0.75
        z_foot = ch.z_floor + floor_clear
        z_hi = max(z_foot + 0.15, z_top - clearance)
        layers = max(1, int((z_hi - z_foot) // 0.2032))
        out.append(
            SettingPreview(
                chamber=ch.name,
                x_min=ch.x_min + clearance,
                x_max=ch.x_max - clearance,
                y_min=ch.y_min + clearance,
                y_max=ch.y_max - clearance,
                z_foot=z_foot,
                z_top=z_hi,
                shelf_layers=layers,
            )
        )
    return tuple(out)


def envelope_from_spec(
    spec: KilnSpec,
    *,
    choices: Sequence[Any] = (),
) -> EnvelopePreview:
    """Extract an internal pure-``KilnSpec`` structural envelope in SI meters."""
    missing_out: list[dict[str, str]] = []
    seen_missing: set[str] = set()
    for m in spec.missing:
        _add_missing(missing_out, seen_missing, m.path, m.reason)

    chosen_paths = {getattr(c, "path", str(c)) for c in choices}
    chosen_summary = tuple(
        f"{getattr(c, 'path', str(c))}: {getattr(c, 'rationale', '')}".strip(": ") for c in choices
    )

    chambers = _extract_chambers(spec, missing_out, seen_missing)
    roofs, chambers = _extract_roofs(spec, chambers)
    fireboxes = _extract_fireboxes(spec, chambers, missing_out, seen_missing)
    bag_walls = _extract_bag_walls(spec, chambers, missing_out, seen_missing)
    chimneys = _extract_chimneys(spec, chambers)
    walls = _extract_walls(spec, chambers, roofs, fireboxes, chosen_paths)
    substructures, ground_profile = _extract_substructures_and_ground(
        spec, chambers, fireboxes, chimneys
    )
    openings = _extract_openings(
        spec,
        chambers,
        fireboxes,
        walls=walls,
        roofs=roofs,
        chimneys=chimneys,
        bag_walls=bag_walls,
    )
    flues = _extract_flues(spec, chambers)
    settings = _extract_settings(spec, chambers)

    plan_bounds = _compute_plan_bounds(spec, chambers, fireboxes, chimneys, walls=walls)
    section_bounds = _compute_section_bounds(
        chambers,
        roofs,
        fireboxes,
        bag_walls,
        chimneys,
        walls=walls,
        substructures=substructures,
    )
    front_section_bounds = _compute_front_section_bounds(
        chambers,
        roofs,
        fireboxes,
        chimneys,
        openings,
        walls=walls,
        substructures=substructures,
    )
    dimensions = _build_dimensions(chambers, roofs, chimneys, chosen_paths=chosen_paths)

    return EnvelopePreview(
        id=spec.id,
        name=spec.name,
        units="m",
        plan_bounds=plan_bounds,
        section_bounds=section_bounds,
        front_section_bounds=front_section_bounds,
        chambers=chambers,
        roofs=roofs,
        fireboxes=fireboxes,
        bag_walls=bag_walls,
        chimneys=chimneys,
        dimensions=dimensions,
        missing=tuple(missing_out),
        openings=openings,
        flues=flues,
        settings=settings,
        walls=walls,
        substructures=substructures,
        ground_profile=ground_profile,
        chosen_summary=chosen_summary,
    )
