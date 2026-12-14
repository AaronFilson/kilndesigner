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
    "hardware": "#7c3aed",
    "burner": "#92400e",
    "manifold": "#4b5563",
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


def overlaps(solid: Solid[Any], least: float = 1e-12) -> list[tuple[str, str, float]]:
    """Every pair of parts that share space, with the volume they share (m³), over ``least``.
    Parts of a kiln only touch; two in one place is a mistake in the layout, or a size that
    doesn't fit. Pairs whose boxes are apart are passed without asking the kernel."""
    boxes = [(p.name, p.solid, p.solid.bounding_box()) for p in solid.parts]
    out: list[tuple[str, str, float]] = []
    for i, (name, a, box_a) in enumerate(boxes):
        for other, b, box_b in boxes[i + 1 :]:
            apart = any(
                getattr(box_a.max, axis) <= getattr(box_b.min, axis) + 1e-6
                or getattr(box_b.max, axis) <= getattr(box_a.min, axis) + 1e-6
                for axis in ("X", "Y", "Z")
            )
            if apart:
                continue
            # The kernel gives nothing at all where two bodies don't meet
            shared = float(getattr(a & b, "volume", 0.0)) / MM**3
            if shared > least:
                out.append((name, other, shared))
    return out


def pieces(bodies: Sequence[bd.Part], gap: float = 1e-6) -> list[list[int]]:
    """The bodies gathered into pieces: each a list of indexes whose bodies touch one another,
    directly or through others, within ``gap`` (m). A frame is one piece; a member alone in
    a piece of its own touches no other steel."""
    tol = gap * MM
    boxes = [b.bounding_box() for b in bodies]
    left = list(range(len(bodies)))
    out: list[list[int]] = []
    while left:
        piece = [left.pop(0)]
        grew = True
        while grew:
            grew = False
            for i in list(left):
                bi = boxes[i]
                for j in piece:
                    bj = boxes[j]
                    if (
                        bi.max.X + tol < bj.min.X
                        or bj.max.X + tol < bi.min.X
                        or bi.max.Y + tol < bj.min.Y
                        or bj.max.Y + tol < bi.min.Y
                        or bi.max.Z + tol < bj.min.Z
                        or bj.max.Z + tol < bi.min.Z
                    ):
                        continue
                    if bodies[i].distance_to(bodies[j]) < tol:
                        piece.append(i)
                        left.remove(i)
                        grew = True
                        break
        out.append(sorted(piece))
    return out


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
