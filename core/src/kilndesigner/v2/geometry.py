"""Pure-``KilnSpec`` 2D plan (x-y) and cross-section (x-z) preview geometry extractor.

Extracts SI-meter polygons, arch/dome intrados & extrados curves, bounds, and dimension
callouts directly from ``KilnSpec`` without importing v1 geometry, OpenCascade, or surface
packages. Missing or unbounded fields are handled gracefully without raising.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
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
        }


@dataclass(frozen=True)
class DimensionCallout:
    """A labeled SI-meter dimension callout for plan or section views."""

    label: str
    value_m: float
    view: Literal["plan", "section"]

    def to_dict(self) -> dict[str, Any]:
        return {"label": self.label, "value_m": self.value_m, "view": self.view}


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
class GeometryPreview:
    """Complete 2D plan (x-y) and cross-section (x-z) preview extracted from a ``KilnSpec``."""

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


def _chamber_z_top(spec: KilnSpec, ch: ChamberSpec, z_floor: float) -> float | None:
    if ch.z_top is not None:
        zt = _band_point(ch.z_top)
        if zt is not None:
            return zt
    h_band = spec.chamber_height(ch.name)
    h = _band_point(h_band)
    if h is not None:
        return z_floor + max(0.0, h)
    sp_zs = [
        z
        for rf in spec.roofs_over(ch.name)
        for sp in rf.springings
        if (z := _band_point(sp.z)) is not None
    ]
    if sp_zs:
        return sum(sp_zs) / len(sp_zs)
    w_zs = [z for w in ch.walls if (z := _band_point(w.z_to)) is not None]
    if w_zs:
        return sum(w_zs) / len(w_zs)
    return None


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
        z_floor = _band_point(ch.z_floor)
        if z_floor is None:
            z_floor = 0.0
        z_top = _chamber_z_top(spec, ch, z_floor)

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
                )
            )
            cursor_x = max(cursor_x, x_max + wall_t)
            continue

        if ch.plan in ("circle", "polygon"):
            dia = _band_positive(ch.diameter) or _band_positive(ch.width)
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
                )
            )
            cursor_x = max(cursor_x, x_max + wall_t)
            continue

        # Rectangle / square / oval / stations / fallback
        length_m = _band_positive(ch.length) or _inferred_stretch_length(ch)
        width_m = _band_positive(ch.width)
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
            )
        )
        cursor_x = max(cursor_x, x_max + wall_t)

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


def _sample_arch_pair(
    p_min: float,
    p_max: float,
    z_spring: float,
    rise: float,
    thickness: float,
    profile: str | None,
) -> tuple[tuple[tuple[float, float], ...], tuple[tuple[float, float], ...]]:
    if profile == "catenary":
        return _sample_catenary_arch(p_min, p_max, z_spring, rise, thickness)
    if profile == "pointed":
        return _sample_pointed_arch(p_min, p_max, z_spring, rise, thickness)
    return _sample_circular_arch(p_min, p_max, z_spring, rise, thickness, profile=profile)


def _extract_roofs(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
) -> tuple[SectionRoofPreview, ...]:
    ch_map = {c.name: c for c in chambers}
    out: list[SectionRoofPreview] = []
    for rf in spec.roofs:
        covered = [ch_map[name] for name in rf.over if name in ch_map]
        if not covered and not rf.over and len(chambers) == 1:
            covered = [chambers[0]]

        thickness, layers = _roof_thickness_and_layers(rf)
        z_spring, rise, z_crown = _resolve_roof_springing_and_crown(rf, covered)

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
            is_arched_in_x = rf.form == "dome" or (
                rf.form == "vault"
                and (rf.spans == "along" or (rf.spans is None and len(covered) <= 1))
            )
            if is_arched_in_x and rise is not None and rise > 0.0:
                intrados, extrados = _sample_arch_pair(
                    rx_min, rx_max, z_spring, rise, thickness, rf.profile
                )
                if rf.form == "dome" and ry_min is not None and ry_max is not None:
                    trans_intrados, trans_extrados = _sample_arch_pair(
                        ry_min, ry_max, z_spring, rise, thickness, rf.profile
                    )
                elif ry_min is not None and ry_max is not None and z_crown is not None:
                    trans_intrados = ((ry_min, z_crown), (ry_max, z_crown))
                    trans_extrados = (
                        (ry_min, z_crown + thickness),
                        (ry_max, z_crown + thickness),
                    )
            else:
                station_curves = (
                    _station_crown_curve(rf, z_crown, thickness) if rf.stations else None
                )
                if station_curves is not None:
                    intrados, extrados = station_curves
                elif len(covered) > 1 and rise is not None:
                    cov_sorted = sorted(covered, key=lambda c: c.x_min)
                    if any(
                        c.z_top is not None
                        and c2.z_top is not None
                        and abs(c.z_top - c2.z_top) > 1e-3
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
                        extrados = (
                            (rx_min, z_crown + thickness),
                            (rx_max, z_crown + thickness),
                        )
                elif z_crown is not None:
                    intrados = ((rx_min, z_crown), (rx_max, z_crown))
                    extrados = ((rx_min, z_crown + thickness), (rx_max, z_crown + thickness))
                if (
                    rf.form == "vault"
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
            )
        )
    return tuple(out)


def _firebox_sizes_xy(fb: FireboxSpec) -> tuple[float | None, float | None]:
    dia = _band_positive(fb.diameter)
    if dia is not None:
        return dia, dia
    length = _band_positive(fb.length)
    width = _band_positive(fb.width)
    if fb.axis == "across":
        return width, length
    return length, width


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
        x_from = _band_point(fb.x_from)
        x_centre = _band_point(fb.x_centre)
        if x_from is not None:
            x_min, x_max = x_from, x_from + sx
        elif x_centre is not None:
            x_min, x_max = x_centre - 0.5 * sx, x_centre + 0.5 * sx
        elif host is not None and fb.lies in ("inside", "under-floor"):
            hx_mid = 0.5 * (host.x_min + host.x_max)
            x_min, x_max = hx_mid - 0.5 * sx, hx_mid + 0.5 * sx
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
    if shape is None:
        if diameter_m is not None:
            shape = "circle"
        elif width_m is not None or depth_m is not None:
            shape = "rectangle"
    if (
        len(secs) <= 1
        and chm.profile in ("tapered", "bottle", "cone")
        and top_width_m is None
        and top_depth_m is None
        and top_diameter_m is None
    ):
        if width_m is not None:
            top_width_m = 0.55 * width_m
        if depth_m is not None:
            top_depth_m = 0.55 * depth_m
        if diameter_m is not None:
            top_diameter_m = 0.55 * diameter_m
    return shape, width_m, depth_m, diameter_m, top_width_m, top_depth_m, top_diameter_m


def _chimney_wall_thickness(chm: ChimneySpec) -> float:
    wall_t = 0.0
    for w in chm.walls:
        kt = _band_positive(w.known_thickness)
        if kt is not None:
            wall_t = max(wall_t, kt)
    return wall_t if wall_t > 0.0 else 0.1143


def _extract_chimneys(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...] = (),
) -> tuple[ChimneyPreview, ...]:
    ch_map = {c.name: c for c in chambers}
    out: list[ChimneyPreview] = []
    for chm in spec.chimneys:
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
        if host is not None:
            if xc is None:
                if chm.stands in ("on-roof", "over", "inside") or chm.stands_over:
                    xc = 0.5 * (host.x_min + host.x_max)
                else:
                    outer_depth = (depth_m or diameter_m or 0.3) + 2.0 * wall_t
                    xc = host.x_max + host.wall_thickness_m + 0.5 * outer_depth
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
            )
        )
    return tuple(out)


def _compute_plan_bounds(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
    chimneys: tuple[ChimneyPreview, ...],
) -> dict[str, float] | None:
    xs: list[float] = []
    ys: list[float] = []
    for ch in chambers:
        wt = ch.wall_thickness_m
        xs.extend((ch.x_min - wt, ch.x_max + wt))
        ys.extend((ch.y_min - wt, ch.y_max + wt))
    for fb in fireboxes:
        xs.extend((fb.x_min, fb.x_max))
        ys.extend((fb.y_min, fb.y_max))
    for chm_spec, chm in zip(spec.chimneys, chimneys, strict=True):
        if chm.x_centre is None or chm.y_centre is None:
            continue
        wall_t = 0.0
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
) -> dict[str, float] | None:
    xs: list[float] = []
    zs: list[float] = []
    for ch in chambers:
        wt = ch.wall_thickness_m
        xs.extend((ch.x_min - wt, ch.x_max + wt))
        zs.append(ch.z_floor)
        if ch.z_top is not None:
            zs.append(ch.z_top)
    for rf in roofs:
        for px, pz in (*rf.intrados, *rf.extrados):
            xs.append(px)
            zs.append(pz)
        if rf.z_springing is not None:
            zs.append(rf.z_springing)
        if rf.z_crown is not None:
            zs.extend((rf.z_crown, rf.z_crown + rf.thickness_m))
    for fb in fireboxes:
        xs.extend((fb.x_min, fb.x_max))
        if fb.z_floor is not None:
            zs.append(fb.z_floor)
        if fb.z_top is not None:
            zs.append(fb.z_top)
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
    if not xs or not zs:
        return None
    return {"min_x": min(xs), "max_x": max(xs), "min_z": min(zs), "max_z": max(zs)}


def _compute_front_section_bounds(
    chambers: tuple[PlanChamberPreview, ...],
    roofs: tuple[SectionRoofPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
    chimneys: tuple[ChimneyPreview, ...],
    openings: tuple[OpeningPreview, ...],
) -> dict[str, float] | None:
    ys: list[float] = []
    zs: list[float] = []
    for ch in chambers:
        wt = ch.wall_thickness_m
        ys.extend((ch.y_min - wt, ch.y_max + wt))
        zs.append(ch.z_floor)
        if ch.z_top is not None:
            zs.append(ch.z_top)
    for rf in roofs:
        for py, pz in (*rf.transverse_intrados, *rf.transverse_extrados):
            ys.append(py)
            zs.append(pz)
        if rf.z_springing is not None:
            zs.append(rf.z_springing)
        if rf.z_crown is not None:
            zs.extend((rf.z_crown, rf.z_crown + rf.thickness_m))
    for fb in fireboxes:
        ys.extend((fb.y_min, fb.y_max))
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
    if not ys or not zs:
        return None
    return {"min_y": min(ys), "max_y": max(ys), "min_z": min(zs), "max_z": max(zs)}


def _build_dimensions(
    chambers: tuple[PlanChamberPreview, ...],
    roofs: tuple[SectionRoofPreview, ...],
    chimneys: tuple[ChimneyPreview, ...],
) -> tuple[DimensionCallout, ...]:
    dims: list[DimensionCallout] = []
    multi_ch = len(chambers) > 1
    for ch in chambers:
        prefix = f"{ch.name} " if multi_ch else "Chamber "
        if ch.diameter_m is not None:
            dims.append(DimensionCallout(f"{prefix}diameter", ch.diameter_m, "plan"))
        else:
            if ch.length_m is not None:
                dims.append(DimensionCallout(f"{prefix}length", ch.length_m, "plan"))
            if ch.width_m is not None:
                dims.append(DimensionCallout(f"{prefix}width", ch.width_m, "plan"))
        if ch.wall_thickness_m > 0.0:
            dims.append(DimensionCallout(f"{prefix}wall thickness", ch.wall_thickness_m, "plan"))
        if ch.z_top is not None and ch.z_top > ch.z_floor:
            dims.append(DimensionCallout(f"{prefix}height", ch.z_top - ch.z_floor, "section"))
    multi_rf = len(roofs) > 1
    for rf in roofs:
        prefix = f"{rf.name} " if multi_rf else "Roof "
        if rf.span_m is not None and rf.span_m > 0.0:
            dims.append(DimensionCallout(f"{prefix}span", rf.span_m, "section"))
        if rf.rise_m is not None and rf.rise_m > 0.0:
            dims.append(DimensionCallout(f"{prefix}rise", rf.rise_m, "section"))
        if rf.thickness_m > 0.0:
            dims.append(DimensionCallout(f"{prefix}thickness", rf.thickness_m, "section"))
    multi_chm = len(chimneys) > 1
    for chm in chimneys:
        prefix = f"{chm.name} " if multi_chm else "Chimney "
        if chm.height_m is not None and chm.height_m > 0.0:
            dims.append(DimensionCallout(f"{prefix}height", chm.height_m, "section"))
    return tuple(dims)


def _extract_openings(
    spec: KilnSpec,
    chambers: tuple[PlanChamberPreview, ...],
    fireboxes: tuple[FireboxPreview, ...],
) -> tuple[OpeningPreview, ...]:
    ch_map = {c.name: c for c in chambers}
    fb_map = {fb.name: fb for fb in fireboxes}
    ch_specs = {c.name: c for c in spec.chambers}
    out: list[OpeningPreview] = []
    for op in spec.openings:
        w = _band_positive(op.width)
        h = _band_positive(op.height)
        d = _band_positive(op.diameter)
        host_name = op.host
        host_ch = ch_map.get(host_name) if host_name else None
        host_fb = fb_map.get(host_name) if host_name else None
        wall_t = (
            host_ch.wall_thickness_m if (host_ch and host_ch.wall_thickness_m > 0.0) else 0.2286
        )
        if host_ch is not None and op.face and host_ch.name in ch_specs:
            for w_lin in ch_specs[host_ch.name].walls:
                if op.face in w_lin.faces or "all" in w_lin.faces:
                    lt = _band_positive(w_lin.known_thickness)
                    if lt is not None and lt > 0.0:
                        wall_t = lt
                        break

        xc = _band_point(op.x)
        yc = _band_point(op.y)
        zf = _band_point(op.z_foot)
        zc = _band_point(op.z)
        eff_h = h if h is not None else d
        if zf is None and zc is not None and eff_h is not None:
            zf = zc - 0.5 * eff_h
        zt = (zf + eff_h) if (zf is not None and eff_h is not None) else None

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
        if zf is None and host_ch is not None:
            zf = host_ch.z_floor
            zt = (zf + eff_h) if eff_h is not None else None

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
                    out.append(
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
                        )
                    )
                    emitted_member = True
            if emitted_member:
                continue

        if w is None and h is None and d is None:
            continue

        cnt_pt = _band_positive(op.count)
        cnt_n = round(cnt_pt) if cnt_pt is not None else 1
        if 2 <= cnt_n <= 24 and host_ch is not None and op.x is None and op.y is None:
            for k_c in range(cnt_n):
                frac = (k_c + 1.0) / (cnt_n + 1.0)
                kx, ky = xc, yc
                if op.face in ("left", "right", "roof"):
                    kx = host_ch.x_min + frac * (host_ch.x_max - host_ch.x_min)
                else:
                    ky = host_ch.y_min + frac * (host_ch.y_max - host_ch.y_min)
                out.append(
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
                    )
                )
            continue

        out.append(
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
            )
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


def geometry_preview_from_spec(spec: KilnSpec) -> GeometryPreview:
    """Extract a pure-``KilnSpec`` 2D plan (x-y) and cross-section (x-z) preview in SI meters."""
    missing_out: list[dict[str, str]] = []
    seen_missing: set[str] = set()
    for m in spec.missing:
        _add_missing(missing_out, seen_missing, m.path, m.reason)

    chambers = _extract_chambers(spec, missing_out, seen_missing)
    roofs = _extract_roofs(spec, chambers)
    fireboxes = _extract_fireboxes(spec, chambers, missing_out, seen_missing)
    bag_walls = _extract_bag_walls(spec, chambers, missing_out, seen_missing)
    chimneys = _extract_chimneys(spec, chambers)
    openings = _extract_openings(spec, chambers, fireboxes)
    flues = _extract_flues(spec, chambers)
    settings = _extract_settings(spec, chambers)

    plan_bounds = _compute_plan_bounds(spec, chambers, fireboxes, chimneys)
    section_bounds = _compute_section_bounds(chambers, roofs, fireboxes, bag_walls, chimneys)
    front_section_bounds = _compute_front_section_bounds(
        chambers, roofs, fireboxes, chimneys, openings
    )
    dimensions = _build_dimensions(chambers, roofs, chimneys)

    return GeometryPreview(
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
    )
