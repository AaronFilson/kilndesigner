"""Outlines (B0.4): a plan's or a section's named segments, straight and arcs, chained end to
start by their ends; the arcs a plan's sides run on between stations; a regular polygon's plan.

They are worked out over the design's bands, as every position is (``bands.Q``), so an outline
gives the faces wherever the checks read a part's faces: a plan's front and back are its least
and most x, its left and right at a place along the run its greatest and least y there; a
section's crown is its highest level. An arc is the shorter arc of its radius through its ends,
bowing out of the outline or into it.

What an outline's structure is (which segment a line at a place crosses, which side of its chord
an arc's centre lies) is found at the design's points (a band's middle where it names none); the
values along it are each segment's own arithmetic over the bands, so a band carries through to
the faces it gives, and a place given as a band takes the band over the segments it reaches.

A regular polygon's plan (c4-12) is its diameter across its flats or its corners and its count of
sides; which way it is turned isn't a field, so its faces in x and y lie between its flats and
its corners (a band with no point)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from kilndesigner.design2.bands import (
    NotGivenError,
    Q,
    add,
    atan,
    choice,
    const,
    div,
    extreme,
    mul,
    sqrt,
    sub,
)
from kilndesigner.design2.values import settled
from kilndesigner.units import Q_

if TYPE_CHECKING:
    from kilndesigner.design2.derive import Resolver
    from kilndesigner.design2.design import Design
    from kilndesigner.design2.frame import Axis
    from kilndesigner.design2.parts import Segment
    from kilndesigner.design2.values import Offset

TOL = 0.05 * 0.0254
"""Metres two ends may lie apart and still meet: a drawing's line (consistency's tolerance)."""

AREA = 1e-12
"""Square metres an outline's vertices may enclose and still count as none (arcs alone)."""

type Branch = Literal["line", "start", "end", "high", "low"]
"""Where a line at a place crosses a segment: a straight one's one point; a segment along the line
its two ends; an arc's crossing above its centre or below it."""


def _number(v: float) -> Q:
    return const(Q_(v, ""))


def _point(q: Q) -> float:
    """A value's point, or its band's middle, in root units: the outline's structure is found
    there."""
    lo, hi, p = q.bounds()
    if p is not None:
        return p
    if math.isinf(lo) or math.isinf(hi):
        if math.isinf(lo) and math.isinf(hi):
            return 0.0
        return hi if math.isinf(lo) else lo
    return (lo + hi) / 2


def _nonneg(q: Q) -> Q:
    return extreme([q, const(Q_(0.0, q.unit))], "max")


@dataclass(frozen=True)
class Edge:
    """A segment worked out: its ends (along the outline's two axes, u and v), an arc's radius
    and the side of its chord its centre lies on (+1 left, walking from its start to its end,
    −1 right), and the same at the design's points."""

    key: str
    where: str
    u0: Q
    v0: Q
    u1: Q
    v1: Q
    radius: Q | None
    side: float
    p0: tuple[float, float]
    p1: tuple[float, float]
    pr: float | None

    @property
    def arc(self) -> bool:
        return self.radius is not None

    @property
    def chord(self) -> float:
        return math.dist(self.p0, self.p1)

    def centre(self) -> tuple[float, float]:
        """An arc's centre, at the design's points."""
        assert self.pr is not None
        (a0, b0), (a1, b1) = self.p0, self.p1
        c = self.chord
        h = math.sqrt(max(self.pr * self.pr - c * c / 4, 0.0))
        nu, nv = -(b1 - b0) / c, (a1 - a0) / c
        return (a0 + a1) / 2 + self.side * h * nu, (b0 + b1) / 2 + self.side * h * nv

    def centre_q(self) -> tuple[Q, Q]:
        """An arc's centre, over the bands."""
        assert self.radius is not None
        return arc_centre(self.u0, self.v0, self.u1, self.v1, self.radius, self.side)

    def on_arc(self, u: float, v: float) -> bool:
        """Whether a point of the arc's circle is on the arc: on the side of its chord away from
        its centre (a shorter arc's whole run)."""
        (a0, b0), (a1, b1) = self.p0, self.p1
        left = ((a1 - a0) * (v - b0) - (b1 - b0) * (u - a0)) / self.chord
        return -self.side * left >= -TOL

    def crossings(self, u: float) -> list[tuple[float, Branch]]:
        """Where a line across the outline at ``u`` crosses the segment, at the design's points."""
        (a0, b0), (a1, b1) = self.p0, self.p1
        if not self.arc:
            lo, hi = min(a0, a1), max(a0, a1)
            if u < lo - TOL or u > hi + TOL:
                return []
            if hi - lo <= TOL:  # along the line: its whole run
                return [(b0, "start"), (b1, "end")]
            return [(b0 + (b1 - b0) * (u - a0) / (a1 - a0), "line")]
        assert self.pr is not None
        cu, cv = self.centre()
        d2 = self.pr * self.pr - (u - cu) ** 2
        if d2 < -(TOL * TOL):
            return []
        rad = math.sqrt(max(d2, 0.0))
        out: list[tuple[float, Branch]] = []
        sides: tuple[tuple[float, Branch], ...] = ((1.0, "high"), (-1.0, "low"))
        for s, branch in sides:
            v = cv + s * rad
            if self.on_arc(u, v) and not any(abs(v - w) <= TOL for w, _ in out):
                out.append((v, branch))
        return out

    def at(self, u: Q, branch: Branch) -> Q:
        """The segment's other coordinate where a line at ``u`` crosses it, over the bands."""
        if branch == "start":
            return self.v0
        if branch == "end":
            return self.v1
        if branch == "line":
            t = div(sub(u, self.u0), sub(self.u1, self.u0))
            return add(self.v0, mul(sub(self.v1, self.v0), t))
        assert self.radius is not None
        return arc_at(self.centre_q(), self.radius, u, 1.0 if branch == "high" else -1.0)

    def extremes(self, which: int) -> list[tuple[float, Q]]:
        """The places along one of its two axes (0: u, 1: v) where it may reach farthest: its
        ends, and an arc's farthest points that lie on it."""
        out: list[tuple[float, Q]] = [
            (self.p0[which], self.u0 if which == 0 else self.v0),
            (self.p1[which], self.u1 if which == 0 else self.v1),
        ]
        if self.arc:
            assert self.pr is not None
            assert self.radius is not None
            c = self.centre()
            cq = self.centre_q()
            for s in (1.0, -1.0):
                far = (c[0] + s * self.pr, c[1]) if which == 0 else (c[0], c[1] + s * self.pr)
                if self.on_arc(*far):
                    out.append((far[which], add(cq[which], mul(_number(s), self.radius))))
        return out

    def segment_area(self) -> Q:
        """The area between an arc and its chord, over the bands: R²·θ/2 less c·h/2."""
        assert self.radius is not None
        assert self.pr is not None
        du, dv = sub(self.u1, self.u0), sub(self.v1, self.v0)
        c2 = add(mul(du, du), mul(dv, dv))
        if self.pr * self.pr - self.chord**2 / 4 <= (TOL * TOL):  # a half circle
            return mul(c2, _number(math.pi / 8))
        r2 = mul(self.radius, self.radius)
        h = sqrt(_nonneg(sub(r2, mul(c2, _number(0.25)))))
        c = sqrt(c2)
        half_angle = div(atan(div(c, mul(h, _number(2.0)))), const(Q_(1.0, "radian")))
        return sub(mul(r2, half_angle), mul(mul(c, h), _number(0.5)))

    def length(self) -> float:
        """Its length along the outline, at the design's points."""
        if not self.arc:
            return self.chord
        assert self.pr is not None
        return 2 * self.pr * math.asin(min(1.0, self.chord / (2 * self.pr)))


def arc_centre(u0: Q, v0: Q, u1: Q, v1: Q, radius: Q, side: float) -> tuple[Q, Q]:
    """The centre of the arc of ``radius`` from (u0, v0) to (u1, v1), on the ``side`` of its
    chord (+1 left, walking from its start to its end), over the bands."""
    du, dv = sub(u1, u0), sub(v1, v0)
    c2 = add(mul(du, du), mul(dv, dv))
    c = sqrt(c2)
    h = sqrt(_nonneg(sub(mul(radius, radius), mul(c2, _number(0.25)))))
    half = _number(0.5)
    cu = add(add(u0, mul(du, half)), mul(_number(-side), div(mul(h, dv), c)))
    cv = add(add(v0, mul(dv, half)), mul(_number(side), div(mul(h, du), c)))
    return cu, cv


def arc_at(centre: tuple[Q, Q], radius: Q, u: Q, s: float) -> Q:
    """The arc's other coordinate at ``u``: above its centre (``s`` +1) or below it (−1)."""
    cu, cv = centre
    du = sub(u, cu)
    return add(cv, mul(_number(s), sqrt(_nonneg(sub(mul(radius, radius), mul(du, du))))))


# ---- an outline's segments, chained ------------------------------------------------------------


def edges(r: Resolver, segments: dict[str, Segment], where: str, *, closed: bool) -> list[Edge]:
    """The segments worked out and chained end to start, by their ends (never by their order in
    the file): round the outline where it is ``closed`` (a plan), else from one free end to the
    other (a section, from springing to springing). Refused where they don't chain, where an arc's
    radius is less than half its chord, or where a segment has no length; not given where an
    arc's radius or the way it bows isn't."""
    raw: list[tuple[str, Edge]] = []
    for key in sorted(segments):
        s = segments[key]
        w = f"{where}.{key}"
        u, v = s.plane

        def at(axis: Axis, end: str, s: Segment = s, w: str = w) -> Q:
            o: Offset | None = getattr(s, f"{axis}_{end}")
            assert o is not None  # the model asks both ends on its two axes
            return r.coord(o, axis, f"{w}.{axis}_{end}")

        u0, v0, u1, v1 = at(u, "from"), at(v, "from"), at(u, "to"), at(v, "to")
        p0, p1 = (_point(u0), _point(v0)), (_point(u1), _point(v1))
        if math.dist(p0, p1) <= TOL:
            raise ValueError(f"{w} has no length: its start and its end are one place")
        shape = r.reading(s.shape, f"{w}.shape").value
        radius: Q | None = None
        pr: float | None = None
        if shape == "arc":
            if s.radius is None or s.bows is None:
                missing = "radius" if s.radius is None else "bows"
                raise NotGivenError(f"{w} is an arc, and its {missing} isn't given")
            radius = r.value(s.radius, f"{w}.radius")
            pr = _point(radius)
            chord = math.dist(p0, p1)
            if pr < chord / 2 - TOL:
                raise ValueError(
                    f"{w}: its radius, {pr / 0.0254:.4g} in, is less than half its chord, "
                    f"{chord / 0.0254:.4g} in: no arc of it joins its ends"
                )
        raw.append((key, Edge(key, w, u0, v0, u1, v1, radius, 0.0, p0, p1, pr)))
    chain = _chain([e for _, e in raw], where, closed)
    turn = _orientation(chain)
    out: list[Edge] = []
    for e in chain:
        if e.arc:
            s = segments[e.key]
            bows = r.reading(s.bows, f"{e.where}.bows").value  # type: ignore[arg-type]
            side = turn if bows == "out" else -turn
            e = Edge(e.key, e.where, e.u0, e.v0, e.u1, e.v1, e.radius, side, e.p0, e.p1, e.pr)
        out.append(e)
    return out


def _chain(found: list[Edge], where: str, closed: bool) -> list[Edge]:
    def meets(a: tuple[float, float], b: tuple[float, float]) -> bool:
        return math.dist(a, b) <= TOL

    for e in found:
        after = [f for f in found if f is not e and meets(e.p1, f.p0)]
        if len(after) > 1:
            raise ValueError(
                f"{where}: {e.key}'s end meets the starts of {', '.join(f.key for f in after)}: "
                "an outline's segments chain end to start, one after another"
            )
    firsts = [e for e in found if not any(meets(f.p1, e.p0) for f in found if f is not e)]
    if closed and firsts:
        raise ValueError(
            f"{where}: {firsts[0].key}'s start meets no segment's end: a plan's outline closes, "
            "its segments chained end to start round it"
        )
    if not closed and len(firsts) != 1:
        raise ValueError(
            f"{where}: a section's outline runs from one springing to the other, its segments "
            f"chained end to start ({len(firsts)} of them start it)"
        )
    chain = [firsts[0] if firsts else found[0]]
    while len(chain) < len(found):
        nxt = [f for f in found if f not in chain and meets(chain[-1].p1, f.p0)]
        if not nxt:
            break
        chain.append(nxt[0])
    if len(chain) != len(found):
        left = ", ".join(e.key for e in found if e not in chain)
        raise ValueError(
            f"{where}: {left} don't chain on from {chain[-1].key}'s end: an outline is one run of "
            "segments, each starting where the one before ends"
        )
    if closed and not meets(chain[-1].p1, chain[0].p0):  # pragma: no cover - firsts catches it
        raise ValueError(f"{where}: the outline doesn't close")
    return chain


def _orientation(chain: Sequence[Edge]) -> float:
    """+1 where the chain runs anticlockwise round what it encloses (its inside on its left), −1
    clockwise: its vertices' area, closed by the chord from its last end to its first start; an
    outline of arcs alone (its vertices enclosing nothing) is taken anticlockwise."""
    points = [e.p0 for e in chain] + [chain[-1].p1]
    pairs = zip(points, points[1:] + points[:1], strict=True)
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in pairs)
    return 1.0 if area >= -AREA else -1.0


# ---- what an outline gives -------------------------------------------------------------------


def _probes(q: Q, chain: Sequence[Edge], which: int) -> list[float]:
    lo, hi, p = q.bounds()
    if lo == hi:
        return [lo]
    out = [lo, hi, _point(q)] if p is None else [lo, hi, p]
    out += [e.p0[which] for e in chain if lo < e.p0[which] < hi]
    return out


def across(chain: Sequence[Edge], u: Q, most: bool, what: str) -> Q:
    """The outline's greatest (``most``) or least other coordinate where a line at ``u`` crosses
    it: a plan's left face (its greatest y) or its right (its least) at a place along the run.
    Not given where the line misses the outline; refused where it crosses it more than twice (the
    outline isn't one span there)."""
    found: dict[tuple[str, Branch], Q] = {}
    for probe in _probes(u, chain, 0):
        hits: list[tuple[float, Edge, Branch]] = [
            (v, e, b) for e in chain for v, b in e.crossings(probe)
        ]
        if not hits:
            raise NotGivenError(f"{what}: the place lies off the outline")
        runs = [  # segments along the line: their run is the outline's own there
            (min(v for v, ee, _ in hits if ee is e), max(v for v, ee, _ in hits if ee is e))
            for e in {id(e): e for _, e, b in hits if b in ("start", "end")}.values()
        ]
        distinct: list[float] = []
        for v, _, b in sorted(hits, key=lambda h: h[0]):
            if b in ("start", "end") or any(lo - TOL <= v <= hi + TOL for lo, hi in runs):
                continue
            if not distinct or v - distinct[-1] > TOL:
                distinct.append(v)
        if len(distinct) > 2:
            raise ValueError(
                f"{what}: the outline crosses the line there {len(distinct)} times, so it isn't "
                "one span there and its faces there aren't one place"
            )
        far = max(v for v, _, _ in hits) if most else min(v for v, _, _ in hits)
        for v, e, b in hits:
            if abs(v - far) <= TOL and (e.key, b) not in found:
                found[(e.key, b)] = e.at(u, b)
    qs = list(found.values())
    return qs[0] if len(qs) == 1 else extreme(qs, "max" if most else "min")


def extent(chain: Sequence[Edge], which: int, most: bool) -> Q:
    """How far the outline reaches along one of its axes (0: u, 1: v): its least or its most, at
    the segments' ends or an arc's farthest point."""
    candidates = [c for e in chain for c in e.extremes(which)]
    far = max(p for p, _ in candidates) if most else min(p for p, _ in candidates)
    qs: list[Q] = []
    seen: set[int] = set()
    for p, q in candidates:
        if abs(p - far) <= TOL and id(q) not in seen:
            seen.add(id(q))
            qs.append(q)
    return qs[0] if len(qs) == 1 else extreme(qs, "max" if most else "min")


def area(chain: Sequence[Edge]) -> Q:
    """The area a closed outline encloses, over the bands: its vertices' polygon, and each arc's
    segment added where it bows out, taken away where it bows in."""
    turn = _orientation(chain)
    total: Q | None = None
    for e in chain:
        u0 = sub(e.u0, const(Q_(0.0, "inch"), e.u0.axis))
        v0 = sub(e.v0, const(Q_(0.0, "inch"), e.v0.axis))
        u1 = sub(e.u1, const(Q_(0.0, "inch"), e.u1.axis))
        v1 = sub(e.v1, const(Q_(0.0, "inch"), e.v1.axis))
        term = mul(sub(mul(u0, v1), mul(u1, v0)), _number(0.5 * turn))
        if e.arc:
            bulge = e.segment_area()
            term = add(term, bulge) if e.side == turn else sub(term, bulge)
        total = term if total is None else add(total, term)
    assert total is not None
    return total


def perimeter(chain: Sequence[Edge]) -> float:
    """The outline's length round, in metres, at the design's points."""
    return sum(e.length() for e in chain)


# ---- a chamber's plan and a section ------------------------------------------------------------


def plan_edges(r: Resolver, name: str) -> list[Edge]:
    from kilndesigner.design2.parts import Chamber

    part = r.design.parts[name]
    assert isinstance(part, Chamber)
    assert part.outline is not None
    return edges(r, part.outline, f"{name}.outline", closed=True)


def plan_face(r: Resolver, name: str, face: str) -> Q:
    """An outlined plan's front or back: its least or most x. Its left and right change along the
    run, so they are read at a place (``plan_side``)."""
    if face in ("left", "right"):
        raise NotGivenError(
            f"{name}'s {face} face changes along the run ({name}'s outline): read it at a place "
            "(at_x)"
        )
    return extent(plan_edges(r, name), 0, face == "back")


def plan_side(r: Resolver, name: str, face: str, x: Q) -> Q:
    """An outlined plan's left or right face at a place along the run (c1-3, B0.4)."""
    return across(plan_edges(r, name), x, face == "left", f"{name}'s {face} face at that place")


def plan_area(r: Resolver, name: str) -> tuple[Q, float]:
    """An outlined plan's area, and the tolerance it carries (square inches): each face agrees to
    a drawing's line, so the area to that line round its perimeter."""
    chain = plan_edges(r, name)
    return area(chain), TOL / 0.0254 * perimeter(chain) / 0.0254


def section_crown(r: Resolver, segments: dict[str, Segment], where: str) -> Q:
    """A section's crown: the highest level its outline reaches."""
    return extent(edges(r, segments, where, closed=False), 1, True)


# ---- a plan's sides on arcs between stations (c1-13) --------------------------------------------


def between_stations(
    a: tuple[Q, Q, Q], b: tuple[Q, Q, Q], radius: Q, convex: bool, x: Q
) -> tuple[Q, Q]:
    """The plan's width and centre line at ``x`` between two stations, each (its x, its width,
    its centre line), its sides on arcs of ``radius`` bowing out (``convex``) or in, alike on
    both sides: the left side's arc above its chord where it bows out, the right's below."""
    half = _number(0.5)
    sides: list[Q] = []
    for s in (1.0, -1.0):  # the left side, then the right
        va = add(a[2], mul(mul(a[1], half), _number(s)))
        vb = add(b[2], mul(mul(b[1], half), _number(s)))
        out = s if convex else -s  # the way it bulges in y
        # walking along +x, left of the chord is +y: the centre lies away from the bulge
        centre = arc_centre(a[0], va, b[0], vb, radius, -out)
        sides.append(arc_at(centre, radius, x, out))
    left, right = sides
    width = sub(left, right)
    return width, sub(left, mul(width, half))


def stations_bulge(a: tuple[Q, Q, Q], b: tuple[Q, Q, Q], radius: Q) -> Q:
    """The area between both sides' arcs and their chords from one station to the next: the
    segments a curved run adds to (convex) or takes from (concave) the straight run's area."""
    half = _number(0.5)
    total: Q | None = None
    for s in (1.0, -1.0):
        va = add(a[2], mul(mul(a[1], half), _number(s)))
        vb = add(b[2], mul(mul(b[1], half), _number(s)))
        e = Edge(
            "",
            "",
            a[0],
            va,
            b[0],
            vb,
            radius,
            1.0,
            (_point(a[0]), _point(va)),
            (_point(b[0]), _point(vb)),
            _point(radius),
        )
        seg = e.segment_area()
        total = seg if total is None else add(total, seg)
    assert total is not None
    return total


# ---- a regular polygon's plan (c4-12) ------------------------------------------------------------


def polygon(r: Resolver, name: str) -> tuple[Q, Q, int]:
    """A polygon's apothem (to its flats) and circumradius (to its corners), inside, and its count
    of sides."""
    from kilndesigner.design2.parts import Chamber

    part = r.design.parts[name]
    assert isinstance(part, Chamber)
    if part.sides is None or part.across is None:  # pragma: no cover - the model asks both
        raise NotGivenError(f"{name}'s sides aren't given")
    n = r.reading(part.sides, f"{name}.sides").value
    across = r.reading(part.across, f"{name}.across").value
    if not isinstance(n, int):
        raise NotGivenError(f"{name}'s count of sides isn't given")
    half = mul(r.size(name, "diameter", "x"), _number(0.5))
    k = math.cos(math.pi / n)
    if across == "flats":
        return half, div(half, _number(k)), n
    return mul(half, _number(k)), half, n


def polygon_face(r: Resolver, name: str, face: str) -> Q:
    """A polygon's face in x or y: its centre less or plus how far its plan reaches that way,
    between its flats and its corners (which way it is turned isn't a field), a band with no
    point; one with as many sides as a circle's courses (a dozen and more) lies close to both."""
    from kilndesigner.design2.parts import Chamber

    part = r.design.parts[name]
    assert isinstance(part, Chamber)
    apothem, corner, _ = polygon(r, name)
    reach = add(apothem, mul(choice(f"turned:{name}:{face}"), sub(corner, apothem)))
    if face in ("front", "back"):
        assert part.x_centre is not None
        centre = r.coord(part.x_centre, "x", f"{name}.x_centre")
    else:
        if part.y_centre is None:
            raise NotGivenError(f"{name}'s y_centre isn't given")
        centre = r.coord(part.y_centre, "y", f"{name}.y_centre")
    return add(centre, reach) if face in ("back", "left") else sub(centre, reach)


def polygon_area(r: Resolver, name: str) -> Q:
    """A regular polygon's area: its sides times its apothem squared times tan(π/n)."""
    apothem, _, n = polygon(r, name)
    return mul(mul(apothem, apothem), _number(n * math.tan(math.pi / n)))


# ---- the checks ---------------------------------------------------------------------------------

ROUND_FACES = frozenset({"wall", "all"})


def outline_problems(d: Design, r: Resolver) -> list[str]:
    """An outline's segments chain end to start (a plan's closing round it, a section's from
    springing to springing), each arc's radius at least half its chord; a section's crown, where
    the roof gives its z_crown too, is the outline's highest level; a vault's section lies across
    its span; a round wall's rings are a round wall's."""
    from kilndesigner.design2.parts import Chamber, Firebox, Profile, Roof

    out: list[str] = []

    def tried(work: Any, *args: Any, **kw: Any) -> Any:
        try:
            return work(*args, **kw)
        except NotGivenError:
            return None
        except ValueError as e:
            out.append(str(e))
            return None

    profiles: list[tuple[str, Profile, Roof | None]] = []  # every profile, by where it stands
    for name, p in d.parts.items():
        if isinstance(p, Chamber) and p.outline is not None:
            tried(plan_edges, r, name)
        if isinstance(p, Roof):
            if p.profile is not None:
                profiles.append((f"{name}.profile", p.profile, p))
            for key, st in (p.stations or {}).items():
                if st.profile is not None:
                    profiles.append((f"{name}.stations.{key}.profile", st.profile, None))
        if isinstance(p, Firebox) and p.roof is not None and p.roof.profile is not None:
            profiles.append((f"{name}.roof.profile", p.roof.profile, None))
        floor = getattr(p, "floor", None)
        if isinstance(p, Chamber | Firebox) and floor is not None and floor.profile is not None:
            profiles.append((f"{name}.floor.profile", floor.profile, None))
    for path, prof, roof in profiles:
        if prof.outline is None:
            continue
        where = f"{path}.outline"
        chain: list[Edge] | None = tried(edges, r, prof.outline, where, closed=False)
        if not chain or roof is None:
            continue
        spans = settled(roof.spans)
        planes = {s.plane for s in prof.outline.values()}
        want = {"across": ("y", "z"), "along": ("x", "z")}.get(str(spans))
        if want is not None and planes != {want}:
            out.append(
                f"{where}: a vault spanning {spans} has its section on {want[0]} and z, across "
                "its span"
            )
        top = roof.z_crown
        if top is not None:
            crown: Q | None = tried(extent, chain, 1, True)
            given: Q | None = tried(r.coord, top, "z", f"{path.removesuffix('.profile')}.z_crown")
            if crown is not None and given is not None and not _agree(crown, given):
                lo, hi, _ = sub(crown, given).bounds()
                out.append(
                    f"{where}: its highest level isn't the roof's z_crown ({lo / 0.0254:+.4g} to "
                    f"{hi / 0.0254:+.4g} in off it)"
                )
    for name, p in d.parts.items():
        round_ = (isinstance(p, Chamber) and settled(p.plan) in ("circle", "polygon")) or (
            isinstance(p, Firebox) and settled(p.axis) == "none"
        )
        walls = getattr(p, "walls", None) or {}
        for key, lining in walls.items():
            turned = [i for i, layer in enumerate(lining.layers or []) if layer.rings is not None]
            on_round = round_ and bool(set(lining.faces or []) & ROUND_FACES)
            if turned and not on_round:
                out.append(
                    f"{name}.walls.{key}.layers[{turned[0]}]: rings say how a round wall's courses "
                    "turn on its curve; this lining isn't a round wall's"
                )
    return out


def _agree(a: Q, b: Q) -> bool:
    lo, hi, _ = sub(a, b).bounds()
    return lo - TOL <= 0 <= hi + TOL


__all__ = [
    "Edge",
    "across",
    "arc_at",
    "arc_centre",
    "area",
    "between_stations",
    "edges",
    "extent",
    "outline_problems",
    "perimeter",
    "plan_area",
    "plan_edges",
    "plan_face",
    "plan_side",
    "polygon",
    "polygon_area",
    "polygon_face",
    "section_crown",
    "stations_bulge",
]
