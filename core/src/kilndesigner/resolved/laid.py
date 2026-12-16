"""Bricks laid one by one: a kiln as its courses, each brick a piece of its own.

A resolved kiln's walls were whole slabs. Where the source draws a kiln down to the brick, the
model lays it that way: every brick has its place, its shape and its material, and the kiln is
then checked as a mason would check it. No two bricks in one place (``overlaps``). No brick
hanging in the air (``unsupported``): one whose middle is not over what it rests on, which is
how an opening with nothing to span it shows. No brick standing square on one like it
(``stacked``): the joints must break from course to course. And the count by shape and
material (``bill``), to set against the count the source prints.

The shapes are the standard 9 in series (``docs/research/brick-shapes.md``, HarbisonWalker's
list). Bricks are laid dry and tight: the joint is in the brick's nominal size, as Olsen's own
sums have it (five bricks are 45 in).

A brick is a block along the kiln's axes, or, for an arch brick and a skewback, an outline
across the kiln (x, z) run along y. Lengths are metres.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Literal, Protocol

import build123d as bd

from kilndesigner.resolved.solid import MM, KilnPart, box, profile, revolve_profile

IN = 0.0254
HAIR = 1e-6  # m: under any size a brick is cut to


@dataclass(frozen=True)
class Shape:
    """A standard shape: its length, its width and its thickness, and the thin edge of one
    that tapers across its width."""

    name: str
    length: float
    width: float
    thickness: float
    thin: float | None = None

    @property
    def volume(self) -> float:
        mean = self.thickness if self.thin is None else (self.thickness + self.thin) / 2
        return self.length * self.width * mean


STRAIGHT = Shape("9 in straight", 9 * IN, 4.5 * IN, 2.5 * IN)
LONG_STRAIGHT = Shape("13½ in straight", 13.5 * IN, 4.5 * IN, 2.5 * IN)
LINTEL_18 = Shape("18 in lintel", 18 * IN, 4.5 * IN, 2.5 * IN)
TWO_INCH = Shape("9 in 2 in brick", 9 * IN, 4.5 * IN, 2 * IN)
ARCH_1 = Shape("No. 1 arch", 9 * IN, 4.5 * IN, 2.5 * IN, 2.125 * IN)
FEATHEREDGE = Shape("9 in featheredge", 9 * IN, 4.5 * IN, 2.5 * IN, 0.125 * IN)

type Point = tuple[float, float, float]
type Axis = Literal["x", "y"]


@dataclass(frozen=True)
class Brick:
    """One brick as laid. ``low`` and ``high`` are its box's corners. ``cut`` says it is a
    piece of a whole one. ``outline``, for a brick that is not a block, is its section across
    the kiln as (x, z) points, run from the box's front to its back."""

    part: str  # what it belongs to: "firebox", "wall", "arch"
    course: int  # from 1 at the part's foot; round an arch, from its left springing
    material: str
    shape: Shape
    low: Point
    high: Point
    cut: bool = False
    outline: tuple[tuple[float, float], ...] | None = None

    @property
    def volume(self) -> float:
        (x0, y0, z0), (x1, y1, z1) = self.low, self.high
        if self.outline is None:
            return (x1 - x0) * (y1 - y0) * (z1 - z0)
        return _area(self.outline) * (y1 - y0)

    @property
    def middle(self) -> tuple[float, float]:
        """The middle of its bed, in plan."""
        return (self.low[0] + self.high[0]) / 2, (self.low[1] + self.high[1]) / 2


def _area(points: Sequence[tuple[float, float]]) -> float:
    """A polygon's area, whichever way round its points go."""
    twice = sum(
        x0 * z1 - x1 * z0
        for (x0, z0), (x1, z1) in zip(points, [*points[1:], points[0]], strict=True)
    )
    return abs(twice) / 2


def row(
    part: str,
    course: int,
    material: str,
    axis: Axis,
    start: float,
    end: float,
    across: float,
    z: float,
    *,
    first: float | None = None,
    shape: Shape = STRAIGHT,
    on_edge: bool = False,
) -> list[Brick]:
    """Bricks end to end along ``axis`` from ``start`` to ``end``, their near side at ``across``
    on the other axis and their bed at ``z``. The first is ``first`` long (a whole one if not
    given), the rest whole, the last what is left. Flat, a brick is its width across and its
    thickness high; on edge (a rowlock), its thickness across and its width high."""
    if end - start < HAIR:
        raise ValueError(
            f"{part}, course {course}: a row from {start:g} to {end:g} m has no length"
        )
    wide, high = (shape.thickness, shape.width) if on_edge else (shape.width, shape.thickness)
    out: list[Brick] = []
    at, length = start, shape.length if first is None else first
    while end - at > HAIR:
        to = min(at + length, end)
        low, top = (at, across, z), (to, across + wide, z + high)
        if axis == "y":
            low, top = (across, at, z), (across + wide, to, z + high)
        out.append(Brick(part, course, material, shape, low, top, to - at < shape.length - HAIR))
        at, length = to, shape.length
    return out


def without(bricks: Iterable[Brick], low: Point, high: Point, axis: Axis) -> list[Brick]:
    """The bricks with an opening taken out of them: a block that reaches into the box from
    ``low`` to ``high`` keeps what it has outside it along ``axis``, as cut pieces."""
    i = 0 if axis == "x" else 1
    out: list[Brick] = []
    for b in bricks:
        clear = any(b.high[k] <= low[k] + HAIR or b.low[k] >= high[k] - HAIR for k in range(3))
        if clear or b.outline is not None:
            out.append(b)
            continue
        if b.low[i] < low[i] - HAIR:
            out.append(replace(b, high=_moved(b.high, i, low[i]), cut=True))
        if b.high[i] > high[i] + HAIR:
            out.append(replace(b, low=_moved(b.low, i, high[i]), cut=True))
    return out


def wall_courses(
    part: str,
    courses: int,
    material: str,
    axis: Axis,
    start: float,
    end: float,
    across: float,
    z0: float,
    *,
    shape: Shape = STRAIGHT,
    on_edge: bool = False,
    openings: Sequence[tuple[Point, Point]] = (),
    course_start: int = 1,
) -> list[Brick]:
    """Running-bond courses along ``axis``, alternating half joints and cutting ``openings``."""
    step = shape.width if on_edge else shape.thickness
    out: list[Brick] = []
    for i in range(courses):
        first = None if i % 2 == 0 else shape.length / 2
        bricks = row(
            part,
            course_start + i,
            material,
            axis,
            start,
            end,
            across,
            z0 + i * step,
            first=first,
            shape=shape,
            on_edge=on_edge,
        )
        for low, high in openings:
            bricks = without(bricks, low, high, axis)
        out.extend(bricks)
    return out


def _moved(point: Point, i: int, to: float) -> Point:
    """A corner with one of its three coordinates changed."""
    x, y, z = point
    return (to, y, z) if i == 0 else (x, to, z)


def _shared(a: Brick, b: Brick) -> tuple[float, float, float]:
    """How far two bricks' boxes reach into each other on each axis (under nothing: apart)."""
    return (
        min(a.high[0], b.high[0]) - max(a.low[0], b.low[0]),
        min(a.high[1], b.high[1]) - max(a.low[1], b.low[1]),
        min(a.high[2], b.high[2]) - max(a.low[2], b.low[2]),
    )


def overlaps(bricks: Sequence[Brick]) -> list[tuple[Brick, Brick]]:
    """Every pair of blocks that share space. Bricks with an outline are passed: their boxes
    cross their neighbours' by their shape (the solid's own test covers them)."""
    blocks = sorted((b for b in bricks if b.outline is None), key=lambda b: b.low[2])
    out: list[tuple[Brick, Brick]] = []
    for i, a in enumerate(blocks):
        for b in blocks[i + 1 :]:
            if b.low[2] >= a.high[2] - HAIR:
                break  # sorted by their beds: every later one starts higher still
            if min(_shared(a, b)) > HAIR:
                out.append((a, b))
    return out


def _bearing(
    brick: Brick, under: Iterable[Brick]
) -> list[tuple[Brick, float, float, float, float]]:
    """What a block rests on: each brick whose top is its bed, with the bed they share."""
    out: list[tuple[Brick, float, float, float, float]] = []
    for u in under:
        dx, dy, _ = _shared(brick, u)
        if dx > HAIR and dy > HAIR:
            x0, y0 = max(brick.low[0], u.low[0]), max(brick.low[1], u.low[1])
            out.append((u, x0, y0, x0 + dx, y0 + dy))
    return out


def _beds(bricks: Sequence[Brick]) -> dict[int, list[Brick]]:
    """The blocks by the level of their tops, to the hair."""
    tops: dict[int, list[Brick]] = defaultdict(list)
    for b in bricks:
        if b.outline is None:
            tops[round(b.high[2] / HAIR)].append(b)
    return tops


def unsupported(bricks: Sequence[Brick], ground: float = 0.0) -> list[Brick]:
    """The blocks that would not stay where they are laid: off the ground, and their middle not
    within what they rest on (taken as the box round all they bear on). A brick laid across an
    opening as wide as itself is one; a brick half on a wall's end is one; a brick or a shelf
    bearing at both its ends is not."""
    tops = _beds(bricks)
    out: list[Brick] = []
    for b in bricks:
        if b.outline is not None or abs(b.low[2] - ground) < HAIR:
            continue
        held = _bearing(b, tops.get(round(b.low[2] / HAIR), ()))
        x, y = b.middle
        within = bool(held) and (
            min(h[1] for h in held) + HAIR < x < max(h[3] for h in held) - HAIR
            and min(h[2] for h in held) + HAIR < y < max(h[4] for h in held) - HAIR
        )
        if not within:
            out.append(b)
    return out


def stacked(bricks: Sequence[Brick]) -> list[Brick]:
    """The blocks that stand square on one brick of their own plan: a joint that does not
    break. (A brick resting on two, or on a larger one, is bonded.)"""
    tops = _beds(bricks)
    out: list[Brick] = []
    for b in bricks:
        if b.outline is not None:
            continue
        held = _bearing(b, tops.get(round(b.low[2] / HAIR), ()))
        if len(held) == 1:
            u = held[0][0]
            same = all(
                abs(b.low[k] - u.low[k]) < HAIR and abs(b.high[k] - u.high[k]) < HAIR
                for k in (0, 1)
            )
            if same:
                out.append(b)
    return out


@dataclass(frozen=True)
class Line:
    """One line of the bill: a shape in a material."""

    material: str
    shape: str
    whole: int  # laid whole
    pieces: int  # laid cut
    bricks: int  # to buy: the whole ones and as many again as the pieces are cut from


def bill(bricks: Iterable[Brick]) -> list[Line]:
    """The bricks by material and shape. The pieces of a shape are taken as cut from as few
    whole ones as hold their volume: two halves are one brick."""
    whole: dict[tuple[str, str], int] = defaultdict(int)
    pieces: dict[tuple[str, str], int] = defaultdict(int)
    cut: dict[tuple[str, str], float] = defaultdict(float)
    for b in bricks:
        key = (b.material, b.shape.name)
        if b.cut:
            pieces[key] += 1
            cut[key] += b.volume / b.shape.volume
        else:
            whole[key] += 1
    return [
        Line(*key, whole[key], pieces[key], whole[key] + math.ceil(cut[key] - 1e-9))
        for key in sorted({*whole, *pieces})
    ]


def count(bricks: Iterable[Brick], part: str) -> int:
    """The bricks one part takes, its pieces counted as the whole ones they are cut from."""
    return sum(line.bricks for line in bill(b for b in bricks if b.part == part))


def parts(bricks: Sequence[Brick]) -> tuple[KilnPart, ...]:
    """Each brick as a part of the solid, named by its part, its course and its place in it."""
    seen: dict[tuple[str, int], int] = defaultdict(int)
    out: list[KilnPart] = []
    for b in bricks:
        seen[b.part, b.course] += 1
        name = f"{b.part} {b.course}.{seen[b.part, b.course]}"
        body = (
            box(b.low, b.high)
            if b.outline is None
            else profile(list(b.outline), b.low[1], b.high[1])
        )
        out.append(KilnPart(name, b.part, b.material, body))
    return tuple(out)


class _HasSolids(Protocol):
    def solids(self) -> Iterable[bd.Solid]: ...


def _solid_pieces(shape: _HasSolids, min_vol_mm3: float = 10.0) -> list[bd.Part]:
    """Extract individual solid ``bd.Part`` bodies larger than ``min_vol_mm3``."""
    return [
        bd.Part(bd.Compound(children=[s]).wrapped)
        for s in shape.solids()
        if float(s.volume) > min_vol_mm3
    ]


def _aabb_intersects(
    a_min: tuple[float, float, float],
    a_max: tuple[float, float, float],
    b: bd.BoundBox,
    eps: float = 1e-3,
) -> bool:
    """Return True when two mm bounding boxes overlap beyond ``eps``."""
    return (
        a_max[0] > float(b.min.X) + eps
        and a_min[0] < float(b.max.X) - eps
        and a_max[1] > float(b.min.Y) + eps
        and a_min[1] < float(b.max.Y) - eps
        and a_max[2] > float(b.min.Z) + eps
        and a_min[2] < float(b.max.Z) - eps
    )


def _cut_pieces(
    initial: list[bd.Part],
    cutter_boxes: Sequence[tuple[bd.Part, bd.BoundBox]],
) -> list[bd.Part]:
    """Subtract intersecting cutters from ``initial`` solids while keeping split halves."""
    pieces = initial
    for cutter, c_bb in cutter_boxes:
        if not pieces:
            break
        next_pieces: list[bd.Part] = []
        for piece in pieces:
            p_bb = piece.bounding_box()
            p_min = (float(p_bb.min.X), float(p_bb.min.Y), float(p_bb.min.Z))
            p_max = (float(p_bb.max.X), float(p_bb.max.Y), float(p_bb.max.Z))
            if _aabb_intersects(p_min, p_max, c_bb):
                next_pieces.extend(_solid_pieces(piece - cutter))
            else:
                next_pieces.append(piece)
        pieces = next_pieces
    return pieces


def coursed_wall_parts(
    prefix: str,
    kind: str,
    material: str,
    low: Point,
    high: Point,
    axis: Axis,
    *,
    brick_length: float = 9 * IN,
    course_height: float = 2.5 * IN,
    cutters: Sequence[bd.Part] = (),
    mask: bd.Part | None = None,
    stagger: int = 0,
) -> list[KilnPart]:
    """Partition an axis-aligned masonry volume into running-bond courses of bricks."""
    x0, y0, z0 = low
    x1, y1, z1 = high
    span_start, span_end = (x0, x1) if axis == "x" else (y0, y1)
    mask_bb = mask.bounding_box() if mask is not None else None
    cutter_boxes = [(c, c.bounding_box()) for c in cutters]

    out: list[KilnPart] = []
    z = z0
    course = 1
    while z < z1 - HAIR:
        z_top = min(z + course_height, z1)
        first_len = brick_length if (course + stagger) % 2 == 1 else brick_length / 2.0
        pos = span_start
        step = first_len
        b_idx = 1
        while pos < span_end - HAIR:
            pos_end = min(pos + step, span_end)
            if axis == "x":
                c_lo, c_hi = (pos, y0, z), (pos_end, y1, z_top)
            else:
                c_lo, c_hi = (x0, pos, z), (x1, pos_end, z_top)
            lo_mm = (c_lo[0] * MM, c_lo[1] * MM, c_lo[2] * MM)
            hi_mm = (c_hi[0] * MM, c_hi[1] * MM, c_hi[2] * MM)
            if mask is not None and mask_bb is not None:
                if _aabb_intersects(lo_mm, hi_mm, mask_bb):
                    pieces = _solid_pieces(box(c_lo, c_hi) & mask)
                else:
                    pieces = []
            else:
                pieces = [box(c_lo, c_hi)]
            pieces = _cut_pieces(pieces, cutter_boxes)
            for s_idx, piece in enumerate(pieces, start=1):
                name = (
                    f"{prefix} c{course} b{b_idx}"
                    if len(pieces) == 1
                    else f"{prefix} c{course} b{b_idx}.{s_idx}"
                )
                out.append(KilnPart(name, kind, material, piece))
            pos = pos_end
            step = brick_length
            b_idx += 1
        z = z_top
        course += 1
    return out


def radial_arch_parts(
    prefix: str,
    kind: str,
    material: str,
    ring: bd.Part,
    centre_z: float,
    sweep_angle: float,
    outer_radius: float,
    y0: float,
    y1: float,
    *,
    course_width: float = 2.5 * IN,
    ring_length: float = 9.0 * IN,
    cutters: Sequence[bd.Part] = (),
    max_voussoirs: int = 19,
    max_y_rings: int = 8,
) -> list[KilnPart]:
    """Partition an arch ``ring`` solid into odd-count radial voussoirs with a central keystone."""
    max_odd = max_voussoirs if max_voussoirs % 2 == 1 else max_voussoirs - 1
    raw_v = max(7, round(2.0 * sweep_angle * outer_radius / course_width))
    n_v = min(max_odd, raw_v | 1)
    n_y = min(max_y_rings, max(1, round((y1 - y0) / ring_length)))
    reach = 2.5 * outer_radius
    cutter_boxes = [(c, c.bounding_box()) for c in cutters]

    out: list[KilnPart] = []
    for r_idx in range(n_y):
        ya = y0 + (y1 - y0) * r_idx / n_y
        yb = y0 + (y1 - y0) * (r_idx + 1) / n_y
        for v_idx in range(n_v):
            t0 = -sweep_angle + 2.0 * sweep_angle * v_idx / n_v
            t1 = -sweep_angle + 2.0 * sweep_angle * (v_idx + 1) / n_v
            tm = 0.5 * (t0 + t1)
            wedge = profile(
                [
                    (0.0, centre_z),
                    (reach * math.sin(t0), centre_z + reach * math.cos(t0)),
                    (reach * math.sin(tm), centre_z + reach * math.cos(tm)),
                    (reach * math.sin(t1), centre_z + reach * math.cos(t1)),
                ],
                ya,
                yb,
            )
            pieces = _cut_pieces(_solid_pieces(ring & wedge), cutter_boxes)
            for s_idx, piece in enumerate(pieces, start=1):
                name = (
                    f"{prefix} r{r_idx + 1} v{v_idx + 1}"
                    if len(pieces) == 1
                    else f"{prefix} r{r_idx + 1} v{v_idx + 1}.{s_idx}"
                )
                out.append(KilnPart(name, kind, material, piece))
    return out


def _circular_band_parts(
    prefix: str,
    kind: str,
    material: str,
    pts_rz: Sequence[tuple[float, float]],
    segments: int,
    *,
    angle_offset: float = 0.0,
    cutters: Sequence[bd.Part] = (),
) -> list[KilnPart]:
    """Partition an ``(r, z)`` meridional polygon into ``segments`` staggered arc bricks."""
    if segments < 3:
        raise ValueError("circular masonry ring requires at least 3 segments")
    arc = 360.0 / segments
    cutter_boxes = [(c, c.bounding_box()) for c in cutters]
    out: list[KilnPart] = []
    for idx in range(segments):
        piece = revolve_profile(pts_rz, angle_deg=arc, start_deg=angle_offset + idx * arc)
        pieces = _cut_pieces([piece], cutter_boxes)
        for s_idx, sub in enumerate(pieces, start=1):
            name = f"{prefix} s{idx + 1}" if len(pieces) == 1 else f"{prefix} s{idx + 1}.{s_idx}"
            out.append(KilnPart(name, kind, material, sub))
    return out


def ring_course_parts(
    prefix: str,
    kind: str,
    material: str,
    r_in: float,
    r_out: float,
    z0: float,
    z1: float,
    segments: int,
    *,
    angle_offset: float = 0.0,
    cutters: Sequence[bd.Part] = (),
) -> list[KilnPart]:
    """Partition a cylindrical annulus ``[r_in, r_out] x [z0, z1]`` into staggered bricks."""
    if r_in < 0.0 or r_out <= r_in or z1 <= z0:
        raise ValueError("ring course requires 0 <= r_in < r_out and z0 < z1")
    pts = [(r_in, z0), (r_out, z0), (r_out, z1), (r_in, z1)]
    return _circular_band_parts(
        prefix, kind, material, pts, segments, angle_offset=angle_offset, cutters=cutters
    )


def taper_ring_parts(
    prefix: str,
    kind: str,
    material: str,
    r0_in: float,
    r0_out: float,
    z0: float,
    r1_in: float,
    r1_out: float,
    z1: float,
    segments: int,
    *,
    angle_offset: float = 0.0,
    cutters: Sequence[bd.Part] = (),
) -> list[KilnPart]:
    """Partition a tapered conical frustum ring into staggered arc bricks."""
    if min(r0_in, r1_in) < 0.0 or r0_out <= r0_in or r1_out <= r1_in or z1 <= z0:
        raise ValueError("taper ring requires valid inner/outer radii and z0 < z1")
    pts = [(r0_in, z0), (r0_out, z0), (r1_out, z1), (r1_in, z1)]
    return _circular_band_parts(
        prefix, kind, material, pts, segments, angle_offset=angle_offset, cutters=cutters
    )


def dome_course_parts(
    prefix: str,
    kind: str,
    material: str,
    r0_in: float,
    z0_in: float,
    r1_in: float,
    z1_in: float,
    r0_out: float,
    z0_out: float,
    r1_out: float,
    z1_out: float,
    segments: int,
    *,
    angle_offset: float = 0.0,
    cutters: Sequence[bd.Part] = (),
) -> list[KilnPart]:
    """Partition a spherical/ovoid dome ring into staggered bricks (caps cleanly at r1==0)."""
    if min(r0_in, r1_in, r0_out, r1_out) < 0.0 or r0_out <= r0_in:
        raise ValueError("dome course requires non-negative radii with r0_out > r0_in")
    pts = (
        [(r0_in, z0_in), (r0_out, z0_out), (0.0, z1_out), (0.0, z1_in)]
        if r1_in <= 1e-6 and r1_out <= 1e-6
        else [(r0_in, z0_in), (r0_out, z0_out), (r1_out, z1_out), (r1_in, z1_in)]
    )
    return _circular_band_parts(
        prefix, kind, material, pts, segments, angle_offset=angle_offset, cutters=cutters
    )
