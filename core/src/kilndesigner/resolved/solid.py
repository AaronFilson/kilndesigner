"""A kiln as built: named solid parts, whatever the kind of kiln.

Lengths in the models are metres; the solids are built in millimetres, as CAD files are.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property
from typing import Any

import build123d as bd
import numpy as np
from OCP.Bnd import Bnd_OBB  # pyright: ignore[reportAttributeAccessIssue]
from OCP.BRep import BRep_Tool  # pyright: ignore[reportAttributeAccessIssue]
from OCP.BRepAdaptor import (
    BRepAdaptor_Curve,  # pyright: ignore[reportAttributeAccessIssue]
    BRepAdaptor_Surface,  # pyright: ignore[reportAttributeAccessIssue]
)
from OCP.BRepBndLib import BRepBndLib  # pyright: ignore[reportAttributeAccessIssue]
from OCP.GeomAbs import (
    GeomAbs_BSplineSurface,  # pyright: ignore[reportAttributeAccessIssue]
    GeomAbs_Line,  # pyright: ignore[reportAttributeAccessIssue]
    GeomAbs_Plane,  # pyright: ignore[reportAttributeAccessIssue]
)
from OCP.TopAbs import (
    TopAbs_EDGE,  # pyright: ignore[reportAttributeAccessIssue]
    TopAbs_FACE,  # pyright: ignore[reportAttributeAccessIssue]
    TopAbs_VERTEX,  # pyright: ignore[reportAttributeAccessIssue]
)
from OCP.TopExp import TopExp_Explorer  # pyright: ignore[reportAttributeAccessIssue]
from OCP.TopoDS import TopoDS
from scipy.spatial import KDTree

MM = 1000.0  # millimetres in a metre


DEFAULT_PART_COLOR = "#e2d3b5"
PART_COLORS: dict[str, str] = {
    "wall-brick": "#f3e3c3",
    "peep-brick": "#f3e3c3",
    "floor": "#e2d3b5",
    "lid": "#e2d3b5",
    "wall": "#f3e3c3",
    "door": "#ead9b0",
    "arch": "#e2d3b5",
    "base": "#d9d2c4",
    "skewback": "#e9b98a",
    "port-block": "#9aa5b1",
    "firebox": "#e9b98a",
    "chimney-base": "#d9d2c4",
    "bag-wall": "#d9a38c",
    "shelf": "#9aa5b1",
    "post": "#64748b",
    "fill": "#f1f5d8",
    "bank": "#d8d4cc",
    "hillside": "#cfc7b8",
    "overcoat": "#d8c3a5",
    "grate": "#6b7280",
    "pier": "#e0a97b",
    "plug": "#b45309",
    "cap": "#d6c7b2",
    "surround": "#f6ecd9",
    "chimney": "#d9a38c",
    "damper": "#374151",
    "wall-backup": "#cfdbe6",
    "floor-backup": "#cfdbe6",
    "arch-backup": "#cfdbe6",
    "front": "#f6ecd9",
    "face-arch": "#e9b98a",
    "extension": "#d9a38c",
    "steel": "#374151",
    "rail": "#374151",
    "hardware": "#7c3aed",
    "gasket": "#d1d5db",
    "burner": "#92400e",
    "manifold": "#4b5563",
    "plumbing": "#334155",
    "blower": "#2563eb",
}


@dataclass(frozen=True)
class KilnPart:
    """One piece of the kiln as built: a brick, a slab, a wall."""

    name: str
    kind: str  # what it is drawn and counted as
    material: str
    solid: bd.Part

    def __post_init__(self) -> None:
        self.solid.label = self.name
        self.solid.color = bd.Color(PART_COLORS.get(self.kind, DEFAULT_PART_COLOR))


@dataclass(frozen=True)
class Solid[G]:
    """A kiln's parts with the geometry they were built from."""

    geometry: G
    parts: tuple[KilnPart, ...]

    @cached_property
    def compound(self) -> bd.Compound:
        """All the parts as one, for projecting and for the file written. A body belongs to
        one compound at a time, so a part already in another solid's is refused: taking it
        would empty that solid without a word (``fresh`` makes a part a new body)."""
        taken = [p.name for p in self.parts if p.solid.parent is not None]
        if taken:
            raise ValueError(
                f"{', '.join(taken[:3])}{' and others' if len(taken) > 3 else ''}: already "
                "part of another solid; give a second solid fresh() parts"
            )
        return bd.Compound(children=[p.solid for p in self.parts], label="kiln")

    def volume(self, kind: str | None = None) -> float:
        """The solid volume of the parts of a kind, or of all (m³)."""
        return sum(p.solid.volume for p in self.parts if kind in (None, p.kind)) / MM**3

    def count(self, *kinds: str) -> int:
        return sum(1 for p in self.parts if p.kind in kinds)


def fresh(part: KilnPart, place: bd.Location | None = None) -> KilnPart:
    """The same part as a new body, moved if a place is given. A body belongs to one compound
    at a time: a second solid made of a kiln's own parts (a view with the door off, or open)
    would take them out of the kiln's compound, and out of the file written from it.

    The new body wraps the same shape and belongs to nothing. (Copying or moving a body that
    is already in a compound copies the whole compound with it, to be the copy's parent.)"""
    body = bd.Part(part.solid.wrapped)
    if place is not None:
        body = body.moved(place)
    return KilnPart(part.name, part.kind, part.material, body)


@dataclass(frozen=True, slots=True)
class _PartBox:
    index: int
    name: str
    body: bd.Part
    bounds: tuple[tuple[float, float], tuple[float, float], tuple[float, float]]
    is_box: bool


def _part_box(index: int, name: str, body: bd.Part) -> _PartBox:
    bb = body.bounding_box()
    bounds = (
        (float(bb.min.X), float(bb.max.X)),
        (float(bb.min.Y), float(bb.max.Y)),
        (float(bb.min.Z), float(bb.max.Z)),
    )
    bbox_vol = max(
        0.0,
        (bounds[0][1] - bounds[0][0])
        * (bounds[1][1] - bounds[1][0])
        * (bounds[2][1] - bounds[2][0]),
    )
    # Any solid filling its AABB to within 1e-3 mm^3 (1e-12 m^3) equals its AABB for overlap/gap.
    is_box = bbox_vol > 1e-6 and abs(float(body.volume) - bbox_vol) <= max(1e-3, 1e-6 * bbox_vol)
    return _PartBox(index=index, name=name, body=body, bounds=bounds, is_box=is_box)


def _sweep_axis(entries: Sequence[_PartBox]) -> int:
    spans = [
        max(e.bounds[axis][1] for e in entries) - min(e.bounds[axis][0] for e in entries)
        for axis in (0, 1, 2)
    ]
    return spans.index(max(spans))


@dataclass(frozen=True, slots=True)
class _PartGeom:
    obb: Any
    pts: np.ndarray
    normals: np.ndarray
    max_face_area_mm2: float


def _obb_of(shape: Any, enlarge: float = 0.0) -> Any:
    obb = Bnd_OBB()
    BRepBndLib.AddOBB_s(shape, obb, False, False, False)
    if enlarge > 0.0:
        obb.Enlarge(enlarge)
    return obb


def _obb_corners(obb: Any) -> np.ndarray:
    c = obb.Center()
    xd, yd, zd = obb.XDirection(), obb.YDirection(), obb.ZDirection()
    hx, hy, hz = obb.XHSize(), obb.YHSize(), obb.ZHSize()
    cx, cy, cz = float(c.X()), float(c.Y()), float(c.Z())
    xx, xy, xz = float(xd.X()) * hx, float(xd.Y()) * hx, float(xd.Z()) * hx
    yx, yy, yz = float(yd.X()) * hy, float(yd.Y()) * hy, float(yd.Z()) * hy
    zx, zy, zz = float(zd.X()) * hz, float(zd.Y()) * hz, float(zd.Z()) * hz
    return np.array(
        [
            (
                cx + sx * xx + sy * yx + sz * zx,
                cy + sx * xy + sy * yy + sz * zy,
                cz + sx * xz + sy * yz + sz * zz,
            )
            for sx in (-1.0, 1.0)
            for sy in (-1.0, 1.0)
            for sz in (-1.0, 1.0)
        ],
        dtype=np.float64,
    )


def _vertex_coords(shape: Any) -> list[tuple[float, float, float]]:
    pts: list[tuple[float, float, float]] = []
    v_exp = TopExp_Explorer(shape, TopAbs_VERTEX)
    while v_exp.More():
        p = BRep_Tool.Pnt_s(TopoDS.Vertex(v_exp.Current()))  # pyright: ignore[reportAttributeAccessIssue]
        pts.append((float(p.X()), float(p.Y()), float(p.Z())))
        v_exp.Next()
    return pts


def _face_count(shape: Any) -> int:
    n = 0
    f_exp = TopExp_Explorer(shape, TopAbs_FACE)
    while f_exp.More():
        n += 1
        f_exp.Next()
    return n


def _part_geom(entry: _PartBox) -> _PartGeom:
    shape = entry.body.wrapped
    obb = _obb_of(shape)
    face_pts: list[np.ndarray] = []
    normals: list[tuple[float, float, float]] = []

    f_exp = TopExp_Explorer(shape, TopAbs_FACE)
    while f_exp.More():
        face = TopoDS.Face(f_exp.Current())  # pyright: ignore[reportAttributeAccessIssue]
        adapt = BRepAdaptor_Surface(face, False)
        stype = adapt.GetType()
        pts_arr: np.ndarray | None = None
        if stype == GeomAbs_Plane:
            d = adapt.Plane().Axis().Direction()
            normals.append((float(d.X()), float(d.Y()), float(d.Z())))
            all_lines = True
            e_exp = TopExp_Explorer(face, TopAbs_EDGE)
            while e_exp.More():
                edge = TopoDS.Edge(e_exp.Current())  # pyright: ignore[reportAttributeAccessIssue]
                if BRepAdaptor_Curve(edge).GetType() != GeomAbs_Line:
                    all_lines = False
                    break
                e_exp.Next()
            if all_lines:
                v_pts = _vertex_coords(face)
                if v_pts:  # pragma: no branch
                    pts_arr = np.array(v_pts, dtype=np.float64)
        elif stype == GeomAbs_BSplineSurface:
            bspl = adapt.BSpline()
            poles = bspl.Poles()
            nu, nv = bspl.NbUPoles(), bspl.NbVPoles()
            pts_arr = np.array(
                [
                    (
                        float(poles.Value(iu, iv).X()),
                        float(poles.Value(iu, iv).Y()),
                        float(poles.Value(iu, iv).Z()),
                    )
                    for iu in range(1, nu + 1)
                    for iv in range(1, nv + 1)
                ],
                dtype=np.float64,
            )
            p00, p10, p01 = poles.Value(1, 1), poles.Value(nu, 1), poles.Value(1, nv)
            du = (p10.X() - p00.X(), p10.Y() - p00.Y(), p10.Z() - p00.Z())
            dv = (p01.X() - p00.X(), p01.Y() - p00.Y(), p01.Z() - p00.Z())
            nx = du[1] * dv[2] - du[2] * dv[1]
            ny = du[2] * dv[0] - du[0] * dv[2]
            nz = du[0] * dv[1] - du[1] * dv[0]
            mag = math.hypot(nx, ny, nz)
            if mag > 1e-9:  # pragma: no branch
                normals.append((nx / mag, ny / mag, nz / mag))

        if pts_arr is None:
            pts_arr = _obb_corners(_obb_of(face))
        face_pts.append(pts_arr)
        f_exp.Next()

    for ax_vec in (obb.XDirection(), obb.YDirection(), obb.ZDirection()):
        normals.append((float(ax_vec.X()), float(ax_vec.Y()), float(ax_vec.Z())))
    uniq_n: list[tuple[float, float, float]] = []
    seen_q: set[tuple[int, int, int]] = set()
    for nx, ny, nz in normals:
        if nx < -1e-6 or (abs(nx) <= 1e-6 and (ny < -1e-6 or (abs(ny) <= 1e-6 and nz < 0.0))):
            nx, ny, nz = -nx, -ny, -nz
        key = (round(nx * 1e4), round(ny * 1e4), round(nz * 1e4))
        if key not in seen_q:
            seen_q.add(key)
            uniq_n.append((nx, ny, nz))

    dx = max(0.0, entry.bounds[0][1] - entry.bounds[0][0])
    dy = max(0.0, entry.bounds[1][1] - entry.bounds[1][0])
    dz = max(0.0, entry.bounds[2][1] - entry.bounds[2][0])
    return _PartGeom(
        obb=obb,
        pts=np.vstack(face_pts),
        normals=np.array(uniq_n, dtype=np.float64),
        max_face_area_mm2=max(dx * dy, dy * dz, dz * dx, 1.0),
    )


def _separated_by_normals(pa: np.ndarray, pb: np.ndarray, dirs: np.ndarray, eps: float) -> bool:
    proj_a = pa @ dirs.T
    proj_b = pb @ dirs.T
    return bool(
        np.any(proj_a.max(axis=0) <= proj_b.min(axis=0) + eps)
        or np.any(proj_b.max(axis=0) <= proj_a.min(axis=0) + eps)
    )


def overlaps(solid: Solid[Any], least: float = 1e-12) -> list[tuple[str, str, float]]:
    """Every pair of parts that share space, with the volume they share (m³), over ``least``.
    Parts of a kiln only touch; two in one place is a mistake in the layout, or a size that
    doesn't fit. Uses sweep-and-prune on bounding boxes, exact box arithmetic, and lazy OBB/
    separating-plane pruning before OpenCascade booleans."""
    if not solid.parts:
        return []
    ordered = [_part_box(i, p.name, p.solid) for i, p in enumerate(solid.parts)]
    sweep = _sweep_axis(ordered)
    o1, o2 = (ax for ax in (0, 1, 2) if ax != sweep)
    ordered.sort(key=lambda e: e.bounds[sweep][0])
    geom_cache: dict[int, _PartGeom] = {}
    hits: list[tuple[int, int, str, str, float]] = []
    for i, a in enumerate(ordered):
        a_min_s, a_max_s = a.bounds[sweep]
        a_min_1, a_max_1 = a.bounds[o1]
        a_min_2, a_max_2 = a.bounds[o2]
        for b in ordered[i + 1 :]:
            b_min_s, b_max_s = b.bounds[sweep]
            if b_min_s >= a_max_s - 1e-6:
                break
            b_min_1, b_max_1 = b.bounds[o1]
            if a_max_1 <= b_min_1 + 1e-6 or b_max_1 <= a_min_1 + 1e-6:
                continue
            b_min_2, b_max_2 = b.bounds[o2]
            if a_max_2 <= b_min_2 + 1e-6 or b_max_2 <= a_min_2 + 1e-6:
                continue
            if a.is_box and b.is_box:
                dx = max(0.0, min(a_max_s, b_max_s) - max(a_min_s, b_min_s))
                dy = max(0.0, min(a_max_1, b_max_1) - max(a_min_1, b_min_1))
                dz = max(0.0, min(a_max_2, b_max_2) - max(a_min_2, b_min_2))
                shared = (dx * dy * dz) / MM**3
            else:
                ga = geom_cache.get(a.index)
                if ga is None:
                    ga = _part_geom(a)
                    geom_cache[a.index] = ga
                gb = geom_cache.get(b.index)
                if gb is None:
                    gb = _part_geom(b)
                    geom_cache[b.index] = gb
                if ga.obb.IsOut(gb.obb):
                    continue
                dirs = np.vstack((ga.normals, gb.normals))
                eps = min(
                    1e-7,
                    (least * MM**3) / (2.0 * min(ga.max_face_area_mm2, gb.max_face_area_mm2)),
                )
                if _separated_by_normals(ga.pts, gb.pts, dirs, eps):
                    continue
                shared = float(getattr(a.body & b.body, "volume", 0.0)) / MM**3
            if shared > least:
                lo, hi = (a, b) if a.index < b.index else (b, a)
                hits.append((lo.index, hi.index, lo.name, hi.name, shared))
    hits.sort(key=lambda item: (item[0], item[1]))
    return [(n1, n2, vol) for _, _, n1, n2, vol in hits]


def _uf_find(parent: list[int], x: int) -> int:
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def _uf_union(parent: list[int], a: int, b: int) -> None:
    ra, rb = _uf_find(parent, a), _uf_find(parent, b)
    if ra == rb:
        return
    if ra < rb:
        parent[rb] = ra
    else:
        parent[ra] = rb


def pieces(bodies: Sequence[bd.Part], gap: float = 1e-6) -> list[list[int]]:
    """The bodies gathered into pieces: each a list of indexes whose bodies touch one another,
    directly or through others, within ``gap`` (m). A frame is one piece; a member alone in
    a piece of its own touches no other steel."""
    if not bodies:
        return []
    tol = gap * MM
    tol_sq = tol * tol
    ordered = [_part_box(i, "", body) for i, body in enumerate(bodies)]
    sweep = _sweep_axis(ordered)
    o1, o2 = (ax for ax in (0, 1, 2) if ax != sweep)
    ordered.sort(key=lambda e: e.bounds[sweep][0])
    n = len(bodies)
    parent = list(range(n))
    non_box_pairs: list[tuple[_PartBox, _PartBox]] = []
    for i, a in enumerate(ordered):
        a_min_s, a_max_s = a.bounds[sweep]
        a_min_1, a_max_1 = a.bounds[o1]
        a_min_2, a_max_2 = a.bounds[o2]
        for b in ordered[i + 1 :]:
            b_min_s, b_max_s = b.bounds[sweep]
            if b_min_s > a_max_s + tol:
                break
            b_min_1, b_max_1 = b.bounds[o1]
            if a_max_1 + tol < b_min_1 or b_max_1 + tol < a_min_1:
                continue
            b_min_2, b_max_2 = b.bounds[o2]
            if a_max_2 + tol < b_min_2 or b_max_2 + tol < a_min_2:
                continue
            if a.is_box and b.is_box:
                ds = max(0.0, a_min_s - b_max_s, b_min_s - a_max_s)
                d1 = max(0.0, a_min_1 - b_max_1, b_min_1 - a_max_1)
                d2 = max(0.0, a_min_2 - b_max_2, b_min_2 - a_max_2)
                if (ds * ds + d1 * d1 + d2 * d2) < tol_sq:
                    _uf_union(parent, a.index, b.index)
            else:
                non_box_pairs.append((a, b))
    if non_box_pairs:
        candidate_indices = sorted({e.index for pair in non_box_pairs for e in pair})
        v_coords: list[tuple[float, float, float]] = []
        v_owners: list[int] = []
        for idx in candidate_indices:
            pts = _vertex_coords(bodies[idx].wrapped)
            v_coords.extend(pts)
            v_owners.extend([idx] * len(pts))
        tree = KDTree(np.array(v_coords, dtype=np.float64))
        for i_v, j_v in tree.query_pairs(r=tol * 0.999):
            oi, oj = v_owners[i_v], v_owners[j_v]
            if oi != oj:
                _uf_union(parent, oi, oj)

        remaining = [
            (a, b)
            for a, b in non_box_pairs
            if _uf_find(parent, a.index) != _uf_find(parent, b.index)
        ]
        face_counts: dict[int, int] = {}
        obb_tol_cache: dict[int, Any] = {}
        obb_raw_cache: dict[int, Any] = {}

        def _faces_for(idx: int) -> int:
            fc = face_counts.get(idx)
            if fc is None:
                fc = _face_count(bodies[idx].wrapped)
                face_counts[idx] = fc
            return fc

        remaining.sort(key=lambda pair: _faces_for(pair[0].index) + _faces_for(pair[1].index))
        for a, b in remaining:
            if _uf_find(parent, a.index) == _uf_find(parent, b.index):
                continue
            oa = obb_tol_cache.get(a.index)
            if oa is None:
                oa = _obb_of(a.body.wrapped, enlarge=tol)
                obb_tol_cache[a.index] = oa
            ob = obb_raw_cache.get(b.index)
            if ob is None:
                ob = _obb_of(b.body.wrapped)
                obb_raw_cache[b.index] = ob
            if oa.IsOut(ob):
                continue
            if a.body.distance_to(b.body) < tol:
                _uf_union(parent, a.index, b.index)
    groups: dict[int, list[int]] = {}
    for idx in range(n):
        groups.setdefault(_uf_find(parent, idx), []).append(idx)
    return list(groups.values())


def prism(points: list[tuple[float, float]], z: float, height: float) -> bd.Part:
    """A plan polygon (m) raised from ``z`` by ``height``, as a solid in mm."""
    face = bd.make_face(bd.Polyline(*[(x * MM, y * MM) for x, y in points], close=True))
    return bd.Pos(0, 0, z * MM) * bd.extrude(face, amount=height * MM)


def box(low: tuple[float, float, float], high: tuple[float, float, float]) -> bd.Part:
    """A block between two corners (m), as a solid in mm."""
    (x0, y0, z0), (x1, y1, _) = low, high
    return prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, high[2] - z0)


def less(solid: bd.Part, cutter: bd.Part) -> bd.Part:
    out = solid - cutter
    assert isinstance(out, bd.Part)
    return out


def plus(a: bd.Part, b: bd.Part) -> bd.Part:
    out = a + b
    assert isinstance(out, bd.Part)
    return out


def common(a: bd.Part, b: bd.Part) -> bd.Part:
    out = a & b
    assert isinstance(out, bd.Part)
    return out


def along_profile(points: Sequence[tuple[float, float]], x0: float, x1: float) -> bd.Part:
    """Shape drawn in a longitudinal plane as (y, z) points (m), extruded x0 to x1."""
    deduped: list[tuple[float, float]] = []
    for y, z in points:
        pt = (y * MM, z * MM)
        if not deduped or math.hypot(pt[0] - deduped[-1][0], pt[1] - deduped[-1][1]) > 1e-6:
            deduped.append(pt)
    if (
        len(deduped) > 1
        and math.hypot(deduped[0][0] - deduped[-1][0], deduped[0][1] - deduped[-1][1]) <= 1e-6
    ):
        deduped.pop()
    face = bd.make_face(bd.Polyline(*deduped, close=True))
    prism_xy = bd.extrude(face, amount=(x1 - x0) * MM)
    assert isinstance(prism_xy, bd.Part)
    out = bd.Plane.YZ.offset(x0 * MM).location * prism_xy
    assert isinstance(out, bd.Part)
    return out


def cylinder_at(
    origin: tuple[float, float, float],
    axis: tuple[float, float, float],
    radius: float,
    length: float,
) -> bd.Part:
    """A solid cylinder starting at ``origin`` (m) and extending ``length`` (m) along ``axis``."""
    plane = bd.Plane(origin=(origin[0] * MM, origin[1] * MM, origin[2] * MM), z_dir=axis)
    out = plane * bd.Cylinder(
        radius * MM, length * MM, align=(bd.Align.CENTER, bd.Align.CENTER, bd.Align.MIN)
    )
    assert isinstance(out, bd.Part)
    return out


def profile(points: list[tuple[float, float]], y0: float, y1: float) -> bd.Part:
    """A shape drawn in the plane across the kiln, as (x, z) points (m), run from y0 to y1."""
    face = bd.make_face(bd.Polyline(*[(x * MM, z * MM) for x, z in points], close=True))
    # Drawn flat and stood up: the drawing's second axis becomes z, its height runs to −y
    return bd.Pos(0, y1 * MM, 0) * bd.Rot(90, 0, 0) * bd.extrude(face, amount=(y1 - y0) * MM)


@dataclass(frozen=True)
class AsymmetricArch:
    """Two quarter-ellipses joined smoothly at an offset crown (m) above a span ``0..span``."""

    span: float
    springing: float
    rise: float
    crown_at: float

    @property
    def segment_area(self) -> float:
        """The area between the springing line and the inside curve (m²)."""
        return math.pi * self.span * self.rise / 4.0

    def inside(self, u: float) -> float:
        """z of the curve at u along the span (0 to span)."""
        clamped = min(max(u, 0.0), self.span)
        if clamped <= self.crown_at:
            ratio = (self.crown_at - clamped) / self.crown_at
        else:
            ratio = (clamped - self.crown_at) / (self.span - self.crown_at)
        return self.springing + self.rise * math.sqrt(max(0.0, 1.0 - ratio**2))

    def point_and_normal(
        self, theta: float, offset: float = 0.0
    ) -> tuple[float, float, tuple[float, float]]:
        """Point (u, z) at theta in [0, pi] shifted outward by ``offset`` (m), plus normal."""
        if theta <= math.pi / 2:
            a = self.crown_at
            u0 = a * (1.0 - math.cos(theta))
            z0 = self.springing + self.rise * math.sin(theta)
            du, dz = a * math.sin(theta), self.rise * math.cos(theta)
        else:
            phi = theta - math.pi / 2
            b = self.span - self.crown_at
            u0 = self.crown_at + b * math.sin(phi)
            z0 = self.springing + self.rise * math.cos(phi)
            du, dz = b * math.cos(phi), -self.rise * math.sin(phi)
        scale = math.hypot(du, dz)
        nu, nz = -dz / scale, du / scale
        return u0 + offset * nu, z0 + offset * nz, (nu, nz)

    def ring_points(
        self,
        theta0: float,
        theta1: float,
        inner_offset: float,
        outer_offset: float,
        steps: int = 8,
    ) -> list[tuple[float, float]]:
        """Closed (u, z) polygon of an arch slice from ``theta0`` to ``theta1``."""
        thetas = [theta0 + (theta1 - theta0) * i / steps for i in range(steps + 1)]
        inner = [self.point_and_normal(t, inner_offset)[:2] for t in thetas]
        outer = [self.point_and_normal(t, outer_offset)[:2] for t in reversed(thetas)]
        return inner + outer


@dataclass(frozen=True)
class Curve:
    """A sprung arch's inside: a chord of the span with the rise as its sagitta (m)."""

    span: float
    springing: float  # z of the springing line
    rise: float

    @property
    def radius(self) -> float:
        return (self.span**2 / 4 + self.rise**2) / (2 * self.rise)

    @property
    def half_angle(self) -> float:
        """The angle from the crown to a springing, at the centre: a quarter turn for a
        half-circle, where rounding mustn't carry the sine past one."""
        return math.asin(min(self.span / (2 * self.radius), 1.0))

    @property
    def centre(self) -> float:
        """z of the centre."""
        return self.springing + self.rise - self.radius

    @property
    def segment_area(self) -> float:
        """The area between the springing line and the curve (m²)."""
        r, t = self.radius, self.half_angle
        return r**2 * (t - math.sin(t) * math.cos(t))

    def inside(self, x: float) -> float:
        """z of the curve above a point x from the centre line; at a half-circle's very foot
        it is the springing."""
        return self.centre + math.sqrt(max(self.radius**2 - x**2, 0.0))


def barrel(curve: Curve, beyond: float, y0: float, y1: float) -> bd.Part:
    """A cylinder about an arch's axis, ``beyond`` outside its inside radius, from y0 to y1."""
    return (
        bd.Pos(0, (y0 + y1) / 2 * MM, curve.centre * MM)
        * bd.Rot(90, 0, 0)
        * bd.Cylinder((curve.radius + beyond) * MM, (y1 - y0) * MM)
    )


def under_arch(curve: Curve, half: float, top: float, y0: float, y1: float) -> bd.Part:
    """The space under an arch's inside and over its springing line, from y0 to y1."""
    above = box((-half, y0, curve.springing), (half, y1, top))
    return common(barrel(curve, 0.0, y0, y1), above)


def revolve_profile(
    points_rz: Sequence[tuple[float, float]],
    angle_deg: float = 360.0,
    start_deg: float = 0.0,
) -> bd.Part:
    """Revolve an ``(r, z)`` meridional polygon (m) about the Z axis by ``angle_deg``."""
    deduped: list[tuple[float, float, float]] = []
    for r, z in points_rz:
        pt = (max(0.0, r) * MM, 0.0, z * MM)
        if not deduped or math.hypot(pt[0] - deduped[-1][0], pt[2] - deduped[-1][2]) > 1e-6:
            deduped.append(pt)
    if (
        len(deduped) > 1
        and math.hypot(deduped[0][0] - deduped[-1][0], deduped[0][2] - deduped[-1][2]) <= 1e-6
    ):
        deduped.pop()
    if len(deduped) < 3 or angle_deg <= 0.0:
        raise ValueError("revolve_profile requires at least 3 distinct points and angle_deg > 0")
    face = bd.make_face(bd.Polyline(*deduped, close=True))
    body = bd.revolve(face.faces()[0], axis=bd.Axis.Z, revolution_arc=angle_deg)
    assert isinstance(body, bd.Part)
    if abs(start_deg) > 1e-9:
        rotated = bd.Rot(0, 0, start_deg) * body
        assert isinstance(rotated, bd.Part)
        return rotated
    return body
