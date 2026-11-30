"""One consistency pass when a design is read (ADR 0018): every fact a design states twice, as a
word and as geometry or as two numbers, is checked against itself, and every qualifier is one its
field can apply. Bands agree where they overlap; a fact not given is never checked against.

Checked: where a firebox lies against its place; a vault's span against its springings; a roof's
rise against its crown over its springline; a sloped firebox roof's slope against its ends; a
chimney's height against its foot and top; a ring's pitch against its radius and count; a row
against its member's own place; an opening's place against its face; a wall against the faces of
what it separates; a floor's stretches tiling it; one lining a face at a height; a lining's total
against its layers; the stages' order; an opening's states; the frame's zero; a printed area or
volume against its sizes (B0.6); a part's one width against the stations that give its plan, and
every side face read at its place along the run (c1-3); and where readings, ``faces``,
``measured`` and a reading's own datum may stand.

And revision 3's A9: a pattern's members on their face; states over overlapping temperature
bands; half-open linings that overlap; a firebox's shared face against its host's; every reading's
own datum on its position's axis, the readings not taken included; a sloped firebox roof's slope
against its left and right too; a slope or a climb over 100 % unless said steep, and no negative
slope; one wall recorded twice (a part's own lining where a Wall part stands). A target's place
along its zone, a region running forward (c1-16); and the front rule by the gas path (c2-46): where
the front is the firing end, the gas leaves a chamber in its back half, after it enters.

Not checked: the burners' ``sized_for`` against ``Firing.target_time``. Firing speed is adjustable
(Olsen's own fast-fire is cone 10 in 3½ h, p.139), and a firing's physics is the engine's: where
both are given, ``facts()`` reports both for the engine, and no threshold comes in from a source the
design doesn't cite.
"""

from __future__ import annotations

import itertools
import math
import re
from typing import TYPE_CHECKING, Any

from kilndesigner.design2.derive import NotGivenError, Q, Resolver, add, sub
from kilndesigner.design2.fitting import fitting_problems
from kilndesigner.design2.frame import FACE_AXIS, Axis, Offset
from kilndesigner.design2.members import member_problems
from kilndesigner.design2.outline import outline_problems, plan_area, polygon_area
from kilndesigner.design2.parts import (
    PLACE_ON,
    BagWall,
    Chamber,
    Chimney,
    Damper,
    Evenly,
    Firebox,
    Flue,
    Grid,
    Lining,
    Opening,
    Ring,
    Roof,
    Row,
    Wall,
)
from kilndesigner.design2.values import (
    Reading,
    Sourced,
    Valued,
    field_type,
    named,
    one_named,
    settled,
    takes_of,
)
from kilndesigner.design2.walk import nodes

if TYPE_CHECKING:
    from kilndesigner.design2.design import Design

TOLERANCE = 0.05
"""Inches two readings of one fact may differ by and still agree (a drawing's line)."""

BY = re.compile(r"\.by\.readings\[\d+\]$")
Z_BY = re.compile(r"^[a-z][a-z0-9-]*\.z\.by\.readings\[\d+\]$")


def _inch(q: Q) -> tuple[float, float]:
    lo, hi, _ = q.bounds()
    k = 0.0254  # metres an inch: Q's floats are in root units
    return lo / k, hi / k


def _agree(a: Q, b: Q, tol: float = TOLERANCE) -> bool:
    lo, hi = _inch(sub(a, b))
    return lo - tol <= 0 <= hi + tol


def _try(f: Any) -> Any:
    try:
        return f()
    except NotGivenError:
        return None


def _gap(r: Resolver, high: Any, low: Any) -> Q | None:
    """One position over another, worked out together, so a place not given that both rest on
    cancels (B0.10, a box drawn apart); None where either, or their difference, isn't given."""
    with r.relative():
        a, b = _try(high), _try(low)
    if a is None or b is None:
        return None
    gap = sub(a, b)
    return gap if _try(lambda: (gap.placed(), gap)[1]) is not None else None


def consistency_problems(d: Design) -> list[str]:
    r = Resolver(d)
    out: list[str] = []
    out += _qualifiers(d)
    out += _frame(d, r)
    out += _reading_datums(d, r)
    out += _slopes(d)
    out += _twice(d, r)
    out += _targets(d, r)
    out += _front(d, r)
    for name, p in d.parts.items():
        if isinstance(p, Firebox):
            out += _firebox(d, r, name, p)
        elif isinstance(p, Roof):
            out += _roof(r, name, p)
        elif isinstance(p, Wall):
            out += _wall(d, r, name, p)
        elif isinstance(p, Chimney):
            out += _chimney(r, name, p)
        elif isinstance(p, Opening):
            out += _opening(d, r, name, p)
            out += _joins(d, name, p)
            out += _along_face(d, r, name, p)
            out += _in_plane(d, name, p)
            out += _members_on_face(d, r, name, p)
        if isinstance(p, Opening | Damper) and p.states:
            out += _states(name, p.states)
        if isinstance(p, Chamber | Firebox) and p.floor is not None:
            out += _stretches(d, r, name, p)
        if isinstance(p, Chamber | Firebox):
            out += _plan_width(r, name)
        if isinstance(p, Chamber):
            out += _floor_profile(r, name, p)
        walls = getattr(p, "walls", None)
        if isinstance(walls, dict):
            out += _linings(r, name, walls)  # pyright: ignore[reportUnknownArgumentType]
    out += _printed(d, r)
    out += _host_fit(d, r)
    out += _through(d, r)
    out += _stage_order(d)
    out += outline_problems(d, r)
    out += member_problems(d, r, _states)  # a member's own states, as its part's (B0.3)
    out += fitting_problems(d, r)
    return out


# ---- a printed area or volume against its sizes (B0.6) -------------------------------------------

type Worked = tuple[Q, float]
"""A worked area or volume, and the tolerance it carries (square or cubic inches)."""


def _product(sides: list[Q], k: float = 1.0) -> Worked:
    """Sides multiplied (times ``k``), and the tolerance the product carries: each side agrees to
    TOLERANCE, so the product to TOLERANCE times the sum of the other sides' products."""
    from kilndesigner.design2.derive import const, mul
    from kilndesigner.units import Q_

    q = const(Q_(k, ""))
    for s in sides:
        q = mul(q, s)
    most = [abs(_inch(s)[1]) for s in sides]
    tol = k * TOLERANCE * sum(math.prod(most[:i] + most[i + 1 :]) for i in range(len(most)))
    return q, tol


def _rect_or_circle(diameter: Q | None, a: Q | None, b: Q | None, round_: bool) -> Worked | None:
    if round_ and diameter is not None:
        return _product([diameter, diameter], math.pi / 4)
    if not round_ and a is not None and b is not None:
        return _product([a, b])
    return None


def _shown(q: Q, power: int) -> str:
    lo, hi, _ = q.bounds()
    k = 0.0254**power
    unit = "sq in" if power == 2 else "cu in"
    return f"{lo / k:.4g} {unit}" if math.isclose(lo, hi) else f"{lo / k:.4g}–{hi / k:.4g} {unit}"


def _against(
    d: Design,
    r: Resolver,
    where: str,
    printed: Valued[Any] | None,
    measures: Valued[Any] | None,
    want: str,
    worked: Worked | list[Worked] | None,
    power: int = 2,
) -> list[str]:
    """A printed area or volume against the one its sizes give, where it measures what they give
    (``want``) and both are given; any of several worked ones agreeing is enough. The printed
    value holds half its last printed digit (R5-8: 38 sq ft is 37.5-38.5 sq ft). A book that
    disagrees with itself beyond that enters the printed value and the worked one as readings,
    and one of them agreeing is enough. A printed value marked approximate isn't held to its
    sizes."""
    from kilndesigner.design2.design import effective

    if printed is None or worked is None or measures is None:
        return []
    if not isinstance(measures, Sourced) or settled(measures) != want:
        return []
    if effective(d, printed).get("approx"):
        return []
    ways = worked if isinstance(worked, list) else [worked]
    k = 0.0254**power
    readings = printed.readings if isinstance(printed, Sourced) else None
    first: Q | None = None
    for one in readings or [printed]:
        said_at = f"{where}#{one.id}" if isinstance(one, Reading) else where
        p = _try(lambda one=one, w=said_at: r.value(one, w))
        if p is None:
            continue
        first = first if first is not None else p
        half = _half_digit(one)
        plo, phi, _ = p.bounds()
        for q, tol in ways:
            lo, hi, _ = q.bounds()
            if plo - half <= hi + tol * k and lo - tol * k <= phi + half:
                return []
    if first is None:
        return []
    said = ", or ".join(_shown(q, power) for q, _ in ways)
    return [f"{where}, {_shown(first, power)}, isn't what its sizes give, {said}"]


def _half_digit(v: Valued[Any]) -> float:
    """Half the last digit a printed value prints, in SI units (R5-8): its number's shortest form
    as written (38 sq ft holds 37.5-38.5 sq ft, 37.5 sq ft 37.45-37.55); 0 for none."""
    import decimal

    import pint

    from kilndesigner.units import Q_

    out = 0.0
    for x in (v.value, v.least, v.most):
        if isinstance(x, pint.Quantity):
            exponent = decimal.Decimal(f"{float(x.magnitude):.12g}").as_tuple().exponent
            places = -exponent if isinstance(exponent, int) and exponent < 0 else 0
            half = Q_(0.5 * 10.0**-places, x.units)
            out = max(out, float(half.to_base_units().magnitude))
    return out


def _size(r: Resolver, path: str, v: Valued[Any] | None) -> Q | None:
    """A size as its path reads it (resolved, A2), or None where it isn't given."""
    return None if v is None else _try(lambda: r.path(path))


def _value(r: Resolver, where: str, v: Valued[Any] | None) -> Q | None:
    """A value as written, or None where it isn't given."""
    return None if v is None else _try(lambda: r.value(v, where))


def _plan(r: Resolver, name: str, c: Chamber) -> Worked | None:
    """A chamber's plan area: its outline's (B0.4), its stations' widths over its run where its
    plan changes along it (c1-3), a polygon's (c4-12), else its rectangle's or its circle's."""
    plan = settled(c.plan)
    if plan == "outline":
        return _try(lambda: plan_area(r, name))
    if plan == "polygon":
        area = _try(lambda: polygon_area(r, name))
        width = _size(r, f"{name}.diameter", c.diameter)
        if area is None or width is None:
            return None
        return area, math.pi * TOLERANCE * _inch(width)[1]  # a line's width round it
    if r.plan_changes(name) is not None:
        area = _try(lambda: r.plan_area(name))
        run = _try(lambda: sub(r.face(name, "back"), r.face(name, "front")))
        widths = _try(lambda: [s.width for s in r.plan(name) or []])
        if area is None or run is None or not widths:
            return None
        widest = max(abs(_inch(w)[1]) for w in widths)
        return area, TOLERANCE * (abs(_inch(run)[1]) + widest)
    return _rect_or_circle(
        _size(r, f"{name}.diameter", c.diameter),
        _size(r, f"{name}.length", c.length),
        _size(r, f"{name}.width", c.width),
        settled(c.plan) == "circle",
    )


def _opening_areas(d: Design, r: Resolver, name: str, p: Opening) -> list[str]:
    """An opening's area against its sizes (a rectangle's sides, a circle's diameter), and a
    set's total against its count times each (printed, or worked)."""
    from kilndesigner.design2.derive import const, mul
    from kilndesigner.units import Q_

    shape = settled(p.shape)
    across = p.height if p.height is not None else p.length
    each = _rect_or_circle(
        _value(r, f"{name}.diameter", p.diameter),
        _value(r, f"{name}.width", p.width),
        _value(r, f"{name}.height", across) if shape == "rectangle" else None,
        shape == "circle",
    )
    out = _against(d, r, f"{name}.area", p.area, p.area_is, "clear", each)
    n = settled(p.count)
    printed = _value(r, f"{name}.area", p.area)
    one: Worked | None = (printed, 0.0) if printed is not None else each
    if isinstance(n, int) and one is not None:
        total = (mul(const(Q_(float(n), "")), one[0]), n * one[1])
        out += _against(d, r, f"{name}.total_area", p.total_area, p.area_is, "clear", total)
    return out


def _times(area: Worked, length: Q) -> Worked:
    """An area times a length, and the tolerance the volume carries."""
    from kilndesigner.design2.derive import mul

    q, tol = area
    square_inches = abs(_inch(q)[1]) / 0.0254
    return mul(q, length), tol * abs(_inch(length)[1]) + TOLERANCE * square_inches


def _springline_box(d: Design, r: Resolver, name: str, plan: Worked) -> list[Worked]:
    """A chamber's box below each springing of the roofs over it: its plan times its height."""
    out: list[Worked] = []
    floor = _try(lambda: r.face(name, "floor"))
    if floor is None:
        return out
    for rname, roof in d.parts.items():
        if not isinstance(roof, Roof) or name not in named(roof.over):
            continue
        for key, s in (roof.springings or {}).items():
            where = f"{rname}.springings.{key}.z"
            z = _try(lambda s=s, where=where: r.coord(s.z, "z", where))
            if z is not None:
                out.append(_times(plan, sub(z, floor)))
    return out


def _printed(d: Design, r: Resolver) -> list[str]:
    """Every printed area or volume beside its sizes, compared where both are given (B0.6, c2-53,
    c3-5, c1-10): an opening's area (a rectangle's or a circle's) and a set's total (its count
    times each); a flue's area and its volume inside (its area times its length); a chimney
    section's (one flue); a grate's plan; a floor's plan; a chamber's volume to its springline
    (its plan times its height to a springing over it); the whole kiln's as its chambers' printed
    volumes, where each measures the same. What a volume measures beyond the springline, a curved
    head's area and a value printed as approximate aren't held to the sizes."""
    out: list[str] = []
    for name, p in d.parts.items():
        if isinstance(p, Opening):
            out += _opening_areas(d, r, name, p)
        elif isinstance(p, Flue):
            across = p.height if p.height is not None else p.depth
            section = _rect_or_circle(
                _size(r, f"{name}.diameter", p.diameter),
                _size(r, f"{name}.width", p.width),
                _size(r, f"{name}.{'height' if p.height is not None else 'depth'}", across),
                p.diameter is not None,
            )
            out += _against(d, r, f"{name}.area", p.area, p.area_is, "clear", section)
            length = _value(r, f"{name}.length", p.length)
            if section is not None and length is not None:
                inside = _times(section, length)
                out += _against(d, r, f"{name}.volume", p.volume, p.volume_is, "inside", inside, 3)
        elif isinstance(p, Chimney):
            for key, s in (p.sections or {}).items():
                n = settled(s.count) if s.count is not None else 1
                if n != 1:
                    continue
                where = f"{name}.sections.{key}"
                section = _rect_or_circle(
                    _size(r, f"{where}.diameter", s.diameter),
                    _size(r, f"{where}.width", s.width),
                    _size(r, f"{where}.depth", s.depth),
                    s.diameter is not None,
                )
                out += _against(d, r, f"{where}.area", s.area, s.area_is, "clear", section)
        if isinstance(p, Firebox) and p.grate is not None:
            g = p.grate
            inside = [
                v
                for v in (g.length, g.width)
                if v is not None and not v.open and v.taken.faces in (None, "inside")
            ]
            sides = [q for v in inside if (q := _value(r, f"{name}.grate", v)) is not None]
            if len(sides) == 2:
                out += _against(
                    d, r, f"{name}.grate.area", g.area, g.area_is, "plan", _product(sides)
                )
        if isinstance(p, Chamber):
            plan = _plan(r, name, p)
            out += _against(d, r, f"{name}.floor.area", p.floor.area, p.floor.area_is, "plan", plan)
            if plan is not None:
                boxes = _springline_box(d, r, name, plan)
                out += _against(
                    d, r, f"{name}.volume", p.volume, p.volume_is, "to-springline", boxes or None, 3
                )
    out += _kiln_volume(d, r)
    return out


def _kiln_volume(d: Design, r: Resolver) -> list[str]:
    """The whole kiln's printed volume against its chambers' printed volumes, where each chamber
    prints one measuring what the kiln's measures."""
    from kilndesigner.design2.derive import add

    if d.volume is None or d.volume_is is None:
        return []
    chambers = [(n, c) for n, c in d.parts.items() if isinstance(c, Chamber) and c.of is None]
    want = settled(d.volume_is)
    if not chambers or any(
        c.volume is None or c.volume_is is None or settled(c.volume_is) != want for _, c in chambers
    ):
        return []
    total: Q | None = None
    for n, c in chambers:
        q = _try(lambda n=n, c=c: r.value(c.volume, f"{n}.volume"))  # type: ignore[arg-type]
        if q is None:
            return []
        total = q if total is None else add(total, q)
    if total is None:
        return []
    return _against(d, r, "volume", d.volume, d.volume_is, str(want), (total, 0.0), 3)


def _qualifiers(d: Design) -> list[str]:
    """Where a reading's own datum and its point may stand; and a varying value's stations, each
    taking only what its field's type takes (B0.2). Every other qualifier with no rule on its
    field's type (a size's, a section's, an opening's faces; arc or chord off a ring) is refused by
    the type itself when the design is read (``values.Takes``), never by a list here."""
    out: list[str] = []
    for node in nodes(d):
        v = node.value
        if isinstance(v, Reading) and v.from_ is not None and not BY.search(node.path):
            out.append(f"{node.path}: a reading's own datum (from) is a position's distance's")
        if isinstance(v, Reading) and v.point is not None and not Z_BY.search(node.path):
            out.append(f"{node.path}: a reading's point is an opening's height's")
        if isinstance(v, Sourced) and node.parent is not None:
            out += _stations_take(node.path, v, node.parent, node.field)
    return out


def _stations_take(path: str, v: Sourced[Any], parent: Any, field: str) -> list[str]:
    """A varying value's stations (B0.2) take what its field's type takes."""
    info = type(parent).model_fields.get(field)
    takes = takes_of(field_type(info)) if info is not None else None
    if takes is None:
        return []
    out: list[str] = []
    for r in v.every():
        for key, st in (r.varies.stations if r.varies is not None else {}).items():
            try:
                takes.check(st.value)
            except ValueError as e:
                out.append(f"{path}.varies.stations.{key}.value: {e}")
    return out


def _frame(d: Design, r: Resolver) -> list[str]:
    out: list[str] = []
    for axis, path in (d.frame.zero or {}).items():
        try:
            q = r.position(path, axis, f"frame.zero.{axis}")
        except NotGivenError:
            out.append(f"frame.zero.{axis}: {path} isn't given, so the origin isn't checked")
            continue
        except ValueError as e:
            out.append(f"frame.zero.{axis}: {e}")
            continue
        lo, hi = _inch(q)
        if not lo - TOLERANCE <= 0 <= hi + TOLERANCE:
            out.append(f"frame.zero.{axis}: {path} is at {lo:g}–{hi:g} in, not the origin")
    return out


def _firebox(d: Design, r: Resolver, name: str, p: Firebox) -> list[str]:
    out: list[str] = []
    lies = settled(p.lies)
    if lies is not None and (lies == "inside") != (p.within is not None):
        out.append(
            f"{name} lies {lies}: a firebox within a chamber's walls lies inside, and only it"
        )
    roof = p.roof
    if roof is not None and settled(roof.form) == "chamber-roof" and roof.under is not None:
        under = d.parts.get(roof.under)
        over = under.over if isinstance(under, Roof) else None
        if isinstance(over, list) and name not in over and p.within not in over:
            out.append(f"{name}.roof is under {roof.under}, which isn't over it or its chamber")
    if roof is not None and settled(roof.form) == "chamber-floor" and isinstance(p.fires, list):
        # B0.5, c2-28: a floor over several fireboxes names each below it
        floors = [d.parts.get(c) for c in p.fires]
        if not any(isinstance(c, Chamber) and name in c.floor.below_parts() for c in floors):
            out.append(
                f"{name}'s roof is its chamber's floor, but no floor it fires names it below "
                "(floor.below, a list where several lie under it)"
            )
        out += _under_floor_rise(d, r, name, p)
    if p.height is not None:  # c1-19: its height, its floor to its roof's top, stated twice
        height = _try(lambda: r.value(p.height, f"{name}.height"))  # type: ignore[arg-type]
        inside = _gap(
            r, lambda: r.firebox_top(name), lambda: r.floor_at(name, None, f"{name}'s floor")
        )
        if height is not None and inside is not None and not _agree(inside, height):
            out.append(
                f"{name}: its height isn't its roof's top over its floor ({_shown_in(inside)})"
            )
    pit, grate = p.ash_pit, p.grate
    if pit is not None and pit.depth is not None and grate is not None:  # B0.10, stated twice
        depth = _try(lambda: r.value(pit.depth, f"{name}.ash_pit.depth"))  # type: ignore[arg-type]
        under = _gap(
            r,
            lambda: r.coord(grate.z, "z", f"{name}.grate.z"),
            lambda: r.coord(pit.z_floor, "z", f"{name}.ash_pit.z_floor"),
        )
        if depth is not None and under is not None and not _agree(under, depth):
            out.append(
                f"{name}.ash_pit: its depth isn't its grate over its floor ({_shown_in(under)})"
            )
    rises = roof.rises_toward if roof is not None else None
    rises = rises if isinstance(rises, str) else None  # the face, not given (B0.9): not checked
    # a sloped roof's slope against its ends' levels: front to back, or right to left (A9)
    ends = {"front": ("front", "back"), "back": ("front", "back")}
    ends |= {"left": ("right", "left"), "right": ("right", "left")}
    if roof is not None and roof.slope is not None and rises in ends:
        low, high = ends[str(rises)]
        z0, z1 = getattr(roof, f"z_{low}"), getattr(roof, f"z_{high}")
        if z0 is not None and z1 is not None:
            rise = _try(
                lambda: sub(
                    r.coord(z1, "z", f"{name}.roof.z_{high}"),
                    r.coord(z0, "z", f"{name}.roof.z_{low}"),
                )
            )
            run = _try(lambda: sub(r.face(name, high), r.face(name, low)))
            slope = _try(lambda: r.value(roof.slope, f"{name}.roof.slope"))  # type: ignore[arg-type]
            if rise is not None and run is not None and slope is not None:
                from kilndesigner.design2.derive import div, mul

                sign = 1.0 if rises == high else -1.0
                lo, hi, _ = sub(div(rise, run), mul(slope, _const(sign))).bounds()
                if not lo - 0.01 <= 0 <= hi + 0.01:
                    out.append(f"{name}.roof: its slope and its ends' levels disagree")
    out += _shared(r, name, p)
    return out


def _shared(r: Resolver, name: str, p: Firebox) -> list[str]:
    """A firebox's shared faces are its host's (A9): each face it shares with the chamber it lies
    within stands where the chamber's does."""
    out: list[str] = []
    host = p.within
    for face in p.shares or []:
        if host is None or face not in ("front", "back", "left", "right"):
            continue
        mine = _try(lambda f=face: r.face(name, f))
        theirs = _try(lambda f=face: r.face(host, f))
        if mine is not None and theirs is not None and not _agree(mine, theirs):
            out.append(
                f"{name} shares its {face} with {host}, but stands {_shown_in(sub(mine, theirs))} "
                f"off {host}'s {face}"
            )
    return out


def _under_floor_rise(d: Design, r: Resolver, name: str, p: Firebox) -> list[str]:
    """A firebox roofed by the floor over it takes the floor's underside as its top (c2-41,
    c2-43): a rise its own roof gives is the floor's underside's rise, stated twice, so it is
    checked against the floor's (none under a flat floor)."""
    assert p.roof is not None
    if p.roof.rise is None:
        return []
    chamber = r.floor_over(name)
    c = d.parts.get(chamber)
    own = _try(lambda: r.value(p.roof.rise, f"{name}.roof.rise"))  # type: ignore[union-attr, arg-type]
    if not isinstance(c, Chamber) or own is None or c.floor.surface is None:
        return []
    floor = c.floor
    surface = settled(floor.surface)
    if surface == "flat":
        from kilndesigner.design2.derive import const
        from kilndesigner.units import Q_

        if _agree(own, const(Q_(0.0, "inch"))):
            return []
        return [f"{name}.roof is {chamber}'s floor, which is flat: its underside has no rise"]
    if surface not in ("domed", "arched"):
        return []
    face = settled(floor.face)
    if face is None or (
        face == "top" and _try(lambda: r.floor_thickness(chamber, "crown")) is None
    ):
        return []  # a top's rise is its underside's only where its thickness is one number
    rise = _floor_rise(r, chamber, c)
    if rise is None or _agree(own, rise):
        return []
    return [f"{name}.roof is {chamber}'s floor, but its rise isn't the floor's ({_shown_in(rise)})"]


def _floor_rise(r: Resolver, name: str, c: Chamber) -> Q | None:
    """A domed or arched floor's rise: its own, or its crown over its springing (c2-9)."""
    floor = c.floor
    if floor.rise is not None:
        return _try(lambda: r.value(floor.rise, f"{name}.floor.rise"))  # type: ignore[arg-type]
    crown = _try(lambda: r.floor_crown(name))
    spring = _try(lambda: r.springing(name))
    return None if crown is None or spring is None else sub(crown, spring)


def _floor_profile(r: Resolver, name: str, c: Chamber) -> list[str]:
    """A domed or arched floor's rise against its crown over its springing, where all three are
    given (c2-9), as a roof's."""
    floor = c.floor
    if floor.rise is None or floor.z_crown is None or floor.face is None:
        return []
    rise = _try(lambda: r.value(floor.rise, f"{name}.floor.rise"))  # type: ignore[arg-type]
    crown = _try(lambda: r.floor_crown(name))
    spring = _try(lambda: r.springing(name))
    if rise is None or crown is None or spring is None or _agree(sub(crown, spring), rise):
        return []
    return [
        f"{name}.floor: its crown is {_shown_in(sub(crown, spring))} over its springing, not its "
        f"rise ({_shown_in(rise)})"
    ]


def _const(v: float) -> Q:
    from kilndesigner.design2.derive import const
    from kilndesigner.units import Q_

    return const(Q_(v, ""))


def _roof(r: Resolver, name: str, p: Roof) -> list[str]:
    out: list[str] = []
    spans = settled(p.spans)
    faces = {s.face for s in (p.springings or {}).values() if isinstance(s.face, str)}
    if spans == "across" and faces & {"front", "back"}:
        out.append(f"{name} spans across, but springs from its front or back")
    if spans == "along" and faces & {"left", "right"}:
        out.append(f"{name} spans along, but springs from its left or right")
    springs = list((p.springings or {}).values())
    if p.rise is not None and p.z_crown is not None and springs:
        levels = [_try(lambda s=s: r.coord(s.z, "z", f"{name}.springings")) for s in springs]
        crown = _try(lambda: r.coord(p.z_crown, "z", f"{name}.z_crown"))  # type: ignore[arg-type]
        rise = _try(lambda: r.value(p.rise, f"{name}.rise"))  # type: ignore[arg-type]
        if crown is not None and rise is not None and all(x is not None for x in levels):
            level = levels[0]
            same = all(_agree(level, x, 1e-6) for x in levels[1:])
            if same and not _agree(sub(crown, level), rise):
                lo, hi = _inch(sub(crown, level))
                out.append(
                    f"{name}: its crown is {lo:.4g}–{hi:.4g} in over its springline, not its rise"
                )
    for key, st in (p.stations or {}).items():
        if st.rise is None or st.z_crown is None or not st.springings:
            continue
        where = f"{name}.stations.{key}"
        crown = _try(lambda st=st, w=where: r.coord(st.z_crown, "z", f"{w}.z_crown"))  # type: ignore[arg-type]
        rise = _try(lambda st=st, w=where: r.value(st.rise, f"{w}.rise"))  # type: ignore[arg-type]
        levels = [
            _try(lambda s=s, w=where: r.coord(s.z, "z", f"{w}.springings"))
            for s in st.springings.values()
        ]
        if crown is None or rise is None or any(x is None for x in levels):
            continue
        level = levels[0]
        assert level is not None
        if all(x is not None and _agree(level, x, 1e-6) for x in levels) and not _agree(
            sub(crown, level), rise
        ):
            out.append(f"{where}: its crown over its springings isn't its rise")
    return out


def _wall(d: Design, r: Resolver, name: str, p: Wall) -> list[str]:
    out: list[str] = []
    runs = settled(p.runs)
    near, far = ("front", "back") if runs == "across" else ("right", "left")
    mine = [_try(lambda f=f: r.face(name, f)) for f in (near, far)]
    if any(x is None for x in mine):
        return out
    assert mine[0] is not None
    assert mine[1] is not None
    # a wall along meets a space's side faces at its own ends, where the space's plan changes
    # along the run (c1-3); one that gives no end meets them as they are all along
    ends = [p.x_from, p.x_to] if runs == "along" else []
    places = [q for o in ends if o is not None and (q := _try(lambda o=o: r.coord(o, "x", name)))]
    between = named(p.between)  # not given (B0.9): nothing to check it against
    for other in between:
        if other == "outside" or other not in d.parts:
            continue
        meets: list[bool] = []
        for at in places or [None]:
            theirs = [
                _try(lambda f=f, o=other, at=at: _face_at(r, o, f, at, name)) for f in (near, far)
            ]
            if theirs[0] is None or theirs[1] is None:
                continue
            # the wall touches a space on the face that faces it: its near face on the space's
            # far face (the space before it), or its far face on the space's near face (after)
            meets.append(_agree(mine[0], theirs[1]) or _agree(mine[1], theirs[0]))
        if meets and not all(meets):
            out.append(
                f"{name} stands between {', '.join(between)}, but its faces don't meet "
                f"{other}'s facing face"
            )
    return out


def _chimney(r: Resolver, name: str, p: Chimney) -> list[str]:
    if p.height is None or p.z_foot is None or p.z_top is None:
        return []
    foot = _try(lambda: r.coord(p.z_foot, "z", f"{name}.z_foot"))  # type: ignore[arg-type]
    top = _try(lambda: r.coord(p.z_top, "z", f"{name}.z_top"))  # type: ignore[arg-type]
    height = _try(lambda: r.value(p.height, f"{name}.height"))  # type: ignore[arg-type]
    if foot is None or top is None or height is None:
        return []
    if not _agree(sub(top, foot), height):
        return [f"{name}: its height and its foot and top disagree"]
    return []


def _opening(d: Design, r: Resolver, name: str, p: Opening) -> list[str]:
    out: list[str] = []
    pat = p.pattern
    if isinstance(pat, Row) and getattr(p, pat.axis) is not None:
        out.append(f"{name} is a row along {pat.axis}: its members' {pat.axis} is the row's")
    if isinstance(pat, Ring):
        if p.x is not None or p.y is not None:
            out.append(f"{name} is a ring: its members' x and y are the ring's")
        if pat.pitch is not None and p.count is not None:
            out += _ring_pitch(r, name, pat, p)
    face, part = p.on, p.host
    if part is None or face is None:
        return out  # its surface or face isn't given (B0.9): nothing to check it against
    host = d.parts.get(part)
    if face in FACE_AXIS and isinstance(host, Chamber | Firebox) and face != "floor":
        axis = FACE_AXIS[face]
        own: Offset | None = getattr(p, axis)
        if own is not None:
            here = _try(lambda: r.coord(own, axis, f"{name}.{axis}"))
            there = _try(lambda: _face_at(r, part, face, p.x, f"{name}.x"))
            if here is not None and there is not None and not _agree(here, there):
                out.append(f"{name} is in {part}'s {face}, but its {axis} isn't there")
    if face in ("bricking", "leaf") and isinstance(host, Opening):  # on the door's own face (R5-5)
        door_face, door_part = host.on, host.host
        door_host = d.parts.get(door_part) if door_part is not None else None
        if (
            door_face in FACE_AXIS
            and door_face != "floor"
            and isinstance(door_host, Chamber | Firebox)
        ):
            assert door_face is not None
            assert door_part is not None
            door_axis = FACE_AXIS[door_face]
            mine: Offset | None = getattr(p, door_axis)
            if mine is not None:
                here = _try(lambda: r.coord(mine, door_axis, f"{name}.{door_axis}"))
                there = _try(lambda: _face_at(r, door_part, door_face, p.x, f"{name}.x"))
                if here is not None and there is not None and not _agree(here, there):
                    out.append(
                        f"{name} is in {part}'s {face}, in {door_part}'s {door_face}, but its "
                        f"{door_axis} isn't there (R5-5)"
                    )
    return out


def _face_at(r: Resolver, part: str, face: str, x: Offset | Q | None, where: str) -> Q:
    """A part's face; a side face at a place along the run (``x``), where its plan changes along
    it (c1-3)."""
    if face not in ("left", "right") or x is None:
        return r.face(part, face)
    return r.side(part, face, r.coord(x, "x", where) if isinstance(x, Offset) else x)


def _ring_pitch(r: Resolver, name: str, ring: Ring, p: Opening) -> list[str]:
    radius = _try(lambda: r.value(ring.radius, f"{name}.pattern.radius"))
    pitch = _try(lambda: r.pitch(name, ring.pitch, None, f"{name}.pattern.pitch"))  # type: ignore[arg-type]
    count = settled(p.count)
    if radius is None or pitch is None or not isinstance(count, int) or count < 2:
        return []
    assert ring.pitch is not None
    measured = None if ring.pitch.open else ring.pitch.taken.measured
    rlo, rhi = _inch(radius)
    plo, phi = _inch(pitch)
    chord = (2 * math.sin(math.pi / count), "chord")
    arc = (2 * math.pi / count, "arc")
    ways = {"chord": [chord], "arc": [arc]}.get(str(measured), [chord, arc])
    for k, _ in ways:
        if rlo * k - TOLERANCE <= phi and plo <= rhi * k + TOLERANCE:
            return []
    return [f"{name}: its pitch, {plo:.4g}–{phi:.4g} in, doesn't fit {count} round its radius"]


def _states(name: str, states: list[Any]) -> list[str]:
    """Two states over one span, over overlapping hours, or over overlapping temperature bands
    read in one zone the same way (rising, falling, or either), contradict each other (A9)."""
    seen: dict[tuple[str, object], int] = {}
    out: list[str] = []
    hours: list[tuple[float, float, int]] = []
    temperatures: list[tuple[float, float, int, Any]] = []
    for i, s in enumerate(states):
        key = s.when.key()
        if key in seen:
            out.append(f"{name}.states[{i}] covers the same span as states[{seen[key]}]")
            seen[key] = i
            continue
        seen[key] = i
        if s.when.hours is not None:
            a, b = (float(t.to("hour").magnitude) for t in s.when.hours)
            for c, e, j in hours:
                if a < e and c < b:
                    out.append(f"{name}.states[{i}]'s hours overlap states[{j}]'s")
            hours.append((a, b, i))
        if s.when.temperature is not None:
            a, b = (float(t.to("degC").magnitude) for t in s.when.temperature)
            for c, e, j, other in temperatures:
                ways = {s.when.direction, other.direction}
                if (
                    other.zone == s.when.zone
                    and (None in ways or len(ways) == 1)
                    and a < e
                    and c < b
                ):
                    out.append(f"{name}.states[{i}]'s temperatures overlap states[{j}]'s")
            temperatures.append((a, b, i, s.when))
    return out


def _joins(d: Design, name: str, p: Opening) -> list[str]:
    """An opening joins its host's space to another: one of the two it joins is the part it is
    in (or the space a wall or a roof it is in stands over or between)."""
    part = p.host
    if not p.joins or part is None:
        return []
    host = d.parts.get(part)
    spaces = {part}
    relation = host.between if isinstance(host, Wall) else getattr(host, "over", None)
    if isinstance(host, Wall | Roof) and not isinstance(relation, list):
        return []  # what the wall stands between, or the roof is over, isn't given (B0.9)
    if isinstance(host, Wall | Roof):
        spaces |= set(named(relation))
    if isinstance(host, Opening):  # built into a door: the door's own host
        spaces |= {*([host.host] if host.host else []), *(host.joins or [])}
    if isinstance(host, Chimney | Flue):
        spaces.add("outside")
    if isinstance(host, BagWall):  # a bag wall isn't a space: its openings join the space it's in
        if not isinstance(host.in_, str):
            return []  # where the bag wall stands isn't given (B0.9)
        spaces.add(host.in_)
    if not spaces & set(p.joins):
        return [f"{name} joins {', '.join(p.joins)}, neither of which is {part}, where it is"]
    return []


def _along_face(d: Design, r: Resolver, name: str, p: Opening) -> list[str]:
    """An opening's place along its face lies on the face: in a front or back wall, its y between
    the part's right and left; in a side wall, its x between its front and back."""
    part, face = p.host, p.on
    if part is None:
        return []
    host = d.parts.get(part)
    if not isinstance(host, Chamber | Firebox) or face not in ("front", "back", "left", "right"):
        return []
    axis, ends = ("y", ("right", "left")) if face in ("front", "back") else ("x", ("front", "back"))
    own: Offset | None = getattr(p, axis)
    if own is None:
        return []
    here = _try(lambda: r.coord(own, axis, f"{name}.{axis}"))
    at = _try(lambda: r.face(part, face)) if axis == "y" else None  # the side faces there (c1-3)
    lo = _try(lambda: _face_at(r, part, ends[0], at, f"{part}.{face}"))
    hi = _try(lambda: _face_at(r, part, ends[1], at, f"{part}.{face}"))
    if here is None or lo is None or hi is None:
        return []
    h0, h1 = _inch(here)
    l0, _ = _inch(lo)
    _, e1 = _inch(hi)
    if h1 < l0 - TOLERANCE or h0 > e1 + TOLERANCE:
        return [
            f"{name}'s {axis}, {h0:.4g}–{h1:.4g} in, isn't on {part}'s {face} ({l0:.4g} to "
            f"{e1:.4g} in)"
        ]
    return []


type Run = tuple[tuple[float, float], tuple[float, float], str]
"""A stretch's (or a firebox's) run: its start's band and its end's band, inches, and its name."""


def _apart(a: tuple[float, float], b: tuple[float, float], tol: float = 0.5) -> bool:
    """Whether two bands lie apart, beyond the tolerance: compared as intervals (an overlap
    agrees), never by their middles (c1-25)."""
    return a[0] > b[1] + tol or b[0] > a[1] + tol


EXTENTS: dict[str, dict[str, tuple[str, str]]] = {
    "front": {"y": ("right", "left")},
    "back": {"y": ("right", "left")},
    "left": {"x": ("front", "back")},
    "right": {"x": ("front", "back")},
    "floor": {"x": ("front", "back"), "y": ("right", "left")},
}
"""A face's extent along the axes that place an opening on it: between the part's right and left
on a front or a back, its front and back on a side, both in a floor."""


def _count(v: Valued[Any] | None) -> int | None:
    """A count as one whole number, or None (not given, a band, an open conflict, derived)."""
    if not isinstance(v, Sourced) or v.open:
        return None
    n = v.taken.value
    return n if isinstance(n, int) else None


def plane_of(
    d: Design, p: Opening, depth: int = 0
) -> tuple[str | None, str | None, tuple[str, ...] | None]:
    """The face an opening lies in, the part that face is of, and the face's in-plane axes, the
    two that place an opening on it (``parts.PLACE_ON``; revision 5, R5-5): a door's bricking or
    leaf lies in the door's own face (a side-wall door's in x and z), a Wall part's or a straight
    bag wall's 'wall' in its run and z. The axes are None where they can't be told: a face not
    given, or a wall whose bearing isn't one axis (a round wall's, a chimney's)."""
    face, part = p.on, p.host
    if face is None or part is None:
        return face, part, None
    host = d.parts.get(part)
    if face in ("bricking", "leaf") and isinstance(host, Opening) and depth < 8:
        return plane_of(d, host, depth + 1)
    if face == "wall":
        runs = settled(host.runs) if isinstance(host, Wall | BagWall) else None
        axes = {"across": ("y", "z"), "along": ("x", "z")}.get(str(runs))
        return face, part, axes
    return face, part, PLACE_ON.get(face)


def _curved(d: Design, part: str | None) -> bool:
    """Whether a part's walls are curved in plan (a round or outlined chamber, a firebox that isn't
    a box, a ring bag wall, a chimney): a ring in plan lies on its wall's face (R5-5)."""
    host = d.parts.get(part) if part is not None else None
    if isinstance(host, Chamber):
        return settled(host.plan) in ("circle", "outline", "polygon")
    if isinstance(host, Firebox):
        return host.plan is not None and settled(host.plan) in (
            "semicircular-front",
            "round",
            "half-round",
        )
    if isinstance(host, BagWall):
        return settled(host.plan) == "ring"
    return isinstance(host, Chimney)


WALL_FACES = frozenset({"front", "back", "left", "right", "wall"})


def _in_plane(d: Design, name: str, p: Opening) -> list[str]:
    """A pattern lies in its face's plane (revision 4, R4-4; revision 5, R5-5, for every holder):
    a row or an evenly spread pattern along one of the face's in-plane axes (``plane_of``), a grid
    or a ring (laid in plan, x and y) on a face in plan; one along any other axis runs off the face
    and is refused. A ring in plan lies on a curved wall's face (a round chamber's)."""
    pat = p.pattern
    face, part, axes = plane_of(d, p)
    if pat is None or axes is None or face is None:
        return []
    if isinstance(pat, Row | Evenly):
        need = [pat.axis]
    elif isinstance(pat, Grid):
        need = ["x", "y"]
    elif isinstance(pat, Ring):
        need = [] if face in WALL_FACES and _curved(d, part) else ["x", "y"]
    else:
        return []
    off = [a for a in need if a not in axes]
    if not off:
        return []
    kind = type(pat).__name__.lower()
    normal = FACE_AXIS.get(face)
    if normal in off and p.on == face:
        return [
            f"{name}'s {kind} lies along {normal}, {p.host}'s {face}'s own normal: a pattern lies "
            "in its face's plane, its members on the face (R4-4)"
        ]
    where = f"{p.host}'s {p.on}" + ("" if p.on == face else f", in {part}'s {face}")
    return [
        f"{name}'s {kind} lies along {' and '.join(off)}, off {where}, whose plane is "
        f"{' and '.join(axes)}: a pattern lies in its face's plane, its members on the face (R5-5)"
    ]


def _extent(r: Resolver, name: str, axis: str) -> Q | None:
    """A part's inside extent along an axis of the frame (its back less its front, its left less
    its right), or None where its place or size isn't given."""
    lo, hi = ("front", "back") if axis == "x" else ("right", "left")
    try:
        return sub(r.face(name, hi), r.face(name, lo))
    except NotGivenError, ValueError:
        return None


def _through(d: Design, r: Resolver) -> list[str]:
    """A length varying through a wall (revision 4, R4-5) is an opening's or a wall's, each station
    from the wall's hot face (0) to its cold face, the wall's thickness there (revision 5, R5-7,
    r4-10): a station out of the hot face or past the cold one is refused, and so is a value of
    any other part varying through a wall."""
    from functools import partial

    out: list[str] = []
    for node in nodes(d):
        v = node.value
        varies = getattr(v, "varies", None)
        if not isinstance(v, Valued) or varies is None or varies.along != "through":
            continue
        head = re.split(r"[.\[#]", node.path, maxsplit=1)[0]
        part = d.parts.get(head)
        if not isinstance(part, Opening | Wall | BagWall):
            out.append(
                f"{node.path} varies through a wall: only an opening's or a wall's value does "
                "(R5-7)"
            )
            continue
        thick: Q | None = None
        wall = "its wall"
        if isinstance(part, Opening) and part.host is not None and part.on is not None:
            host, face = part.host, part.on
            thick = _try(lambda h=host, f=face: r.wall(h, f))
            wall = f"{host}'s {face} wall"
        elif isinstance(part, Wall):
            thick = _try(partial(r.thickness, part.lining, f"{head}.lining"))
            wall = f"{head}'s lining"
        for key, st in varies.stations.items():
            if st.depth is None:
                continue
            where = f"{node.path}.varies.stations.{key}.depth"
            q = _try(lambda s=st.depth, w=where: r.value(s, w))
            if q is None:
                continue
            lo, hi = _inch(q)
            if hi < -TOLERANCE:
                out.append(
                    f"{node.path}'s station {key} lies {lo:.4g} in deep, out of {wall}'s hot face "
                    "(R5-7)"
                )
            elif thick is not None and lo > _inch(thick)[1] + TOLERANCE:
                out.append(
                    f"{node.path}'s station {key} lies {lo:.4g} in deep, past {wall}, "
                    f"{_inch(thick)[1]:.4g} in thick (R5-7)"
                )
    return out


def _at(r: Resolver, name: str, face: str) -> tuple[float, float] | None:
    """A part's face's place, inches (least, most); None where it isn't given or the frame can't
    place it (a firebox turned by its bearing)."""
    try:
        return _inch(r.face(name, face))
    except NotGivenError, ValueError:
        return None


_AXIS_FACES: tuple[tuple[Axis, str, str], ...] = (
    ("x", "front", "back"),
    ("y", "right", "left"),
    ("z", "floor", "top"),
)
"""Each axis of the frame and a box-like part's faces at its low and its high end."""


def _box(
    d: Design, r: Resolver, name: str, *, crown: bool = False
) -> dict[Axis, tuple[tuple[float, float] | None, tuple[float, float] | None, str]]:
    """A box-like part's ends along each axis, and its high end's name: a chamber's top is the
    crown of the roof over it (``crown``, R5-6), a firebox's its own top."""
    out: dict[Axis, tuple[tuple[float, float] | None, tuple[float, float] | None, str]] = {}
    for axis, lo, hi in _AXIS_FACES:
        if axis == "z" and crown:
            c = _crown_over(d, r, name)
            out[axis] = (_inside_foot(d, r, name), None if c is None else (c, c), "crown")
        else:
            out[axis] = (_at(r, name, lo), _at(r, name, hi), hi)
    return out


def _inside_foot(d: Design, r: Resolver, name: str) -> tuple[float, float] | None:
    """A chamber's inside's lowest level (R5-6): its floor's, or a wall's foot where one stands
    lower (Ellington's front wall, from its dug-out firebox's floor 42 in under the ware)."""
    feet = [f for f in (_at(r, name, "floor"),) if f is not None]
    part = d.parts.get(name)
    if isinstance(part, Chamber):
        for key, wall in (part.walls or {}).items():
            z = getattr(wall, "z_from", None)
            if isinstance(z, Offset):
                q = _try(lambda z=z, k=key: r.coord(z, "z", f"{name}.walls.{k}.z_from"))
                if q is not None:
                    feet.append(_inch(q))
    return min(feet, key=lambda f: f[0]) if feet else None


def _fits_within(d: Design, r: Resolver, name: str, host: str) -> list[str]:
    """A firebox within a chamber lies inside it on all three axes by its place (R5-6): its front,
    right and floor no lower than the chamber's, its back, left and top no higher, the top under
    the crown of the roof over the chamber; each refused where it certainly passes."""
    out: list[str] = []
    mine, its = _box(d, r, name), _box(d, r, host, crown=True)
    for axis, lo_face, _ in _AXIS_FACES:
        lo, hi, hi_face = mine[axis]
        h_lo, h_hi, h_name = its[axis]
        if lo is not None and h_lo is not None and lo[1] < h_lo[0] - TOLERANCE:
            out.append(
                f"{name} lies within {host}, but its {lo_face} stands at {lo[1]:.4g} in along "
                f"{axis}, past {host}'s {lo_face} at {h_lo[0]:.4g} in (R5-6)"
            )
        if hi is not None and h_hi is not None and hi[0] > h_hi[1] + TOLERANCE:
            out.append(
                f"{name} lies within {host}, but its {hi_face} stands at {hi[0]:.4g} in along "
                f"{axis}, past {host}'s {h_name} at {h_hi[1]:.4g} in (R5-6)"
            )
    return out


def _stands_beside(d: Design, r: Resolver, name: str, host: str) -> list[str]:
    """A firebox that lies outside the chamber it fires stands beside it, never in it (R5-6):
    refused where it certainly overlaps the chamber's inside on all three axes."""
    mine, its = _box(d, r, name), _box(d, r, host, crown=True)
    for axis, _, _ in _AXIS_FACES:
        lo, hi, _ = mine[axis]
        h_lo, h_hi, _ = its[axis]
        if lo is None or hi is None or h_lo is None or h_hi is None:
            return []
        if not (lo[1] < h_hi[0] - TOLERANCE and hi[0] > h_lo[1] + TOLERANCE):
            return []
    return [f"{name} lies outside {host}, but stands inside it on every axis (R5-6)"]


def _springing_on(d: Design, r: Resolver, part: str, face: str) -> float | None:
    """The top of a wall a roof over the part springs from (R5-6): the highest of the springings
    on that face, inches; None where no roof over it springs from that face."""
    found: list[float] = []
    for x in d.parts.values():
        if not isinstance(x, Roof) or part not in named(x.over):
            continue
        for s in (x.springings or {}).values():
            if not isinstance(s.face, str) or s.face != face:  # a face not given springs nowhere
                continue
            z = _try(lambda s=s: r.coord(s.z, "z", f"{part}'s springing on its {face}"))
            if z is not None:
                found.append(_inch(z)[1])
    return max(found) if found else None


def _opening_fit(d: Design, r: Resolver, name: str, p: Opening, host: str) -> list[str]:
    """A lone opening fits its face on that face's own axes (R5-6): its centre less and plus half
    its width (in a floor, its width across y and its length along x) within the face's extent
    (``_face_extents``); in a plumb wall its head under the springing of a roof springing from
    that wall, else under the crown over its host (or its own top)."""
    from kilndesigner.design2.derive import const, mul
    from kilndesigner.units import Q_

    out: list[str] = []
    face = p.on
    if face is None or p.pattern is not None or p.members:
        return out
    extents = _face_extents(d, r, p)
    half = const(Q_(0.5, ""))
    width = p.width if p.width is not None else p.diameter
    level: Axis = "y" if face in ("front", "back", "floor") else "x"
    spans: list[tuple[Axis, Offset | None, Valued[Any] | None, str]] = [
        (level, p.y if level == "y" else p.x, width, "width")
    ]
    if face == "floor":
        spans.append(("x", p.x, p.length if p.length is not None else p.diameter, "length"))
    names: dict[str, tuple[str, str]] = {"x": ("front", "back"), "y": ("right", "left")}

    def coord(o: Offset, a: Axis) -> Q | None:
        return _try(lambda: r.coord(o, a, f"{name}.{a}"))

    for axis, centre, size, field in spans:
        if centre is None or size is None or axis not in extents:
            continue
        c = coord(centre, axis)
        w = _try(lambda v=size, f=field: r.value(v, f"{name}.{f}"))
        if c is None or w is None:
            continue
        low, high = extents[axis]
        near, far = names[axis]
        lo, hi = _inch(sub(c, mul(w, half))), _inch(add(c, mul(w, half)))
        said_lo, said_hi = f"{near} edge", f"{far} edge"
        if face == "floor":  # its centre on the floor: an exit at a wall's foot may run under it
            lo = hi = _inch(c)
            said_lo = said_hi = "centre"
        if low is not None and lo[1] < low - TOLERANCE:
            out.append(
                f"{name}'s {said_lo}, at {lo[1]:.4g} in along {axis}, is past {host}'s {face}'s "
                f"{near} end, at {low:.4g} in (R5-6)"
            )
        if high is not None and hi[0] > high + TOLERANCE:
            out.append(
                f"{name}'s {said_hi}, at {hi[0]:.4g} in along {axis}, is past {host}'s {face}'s "
                f"{far} end, at {high:.4g} in (R5-6)"
            )
    if face in ("front", "back", "left", "right"):
        foot = _try(lambda: r.opening_foot(name))
        height = _try(lambda: r.opening_height(name))
        if foot is not None and height is not None:
            head = _inch(add(foot, height))[0]
            limit, what = _springing_on(d, r, host, face), "springing"
            if limit is None:
                limit, what = _crown_over(d, r, host), "crown"
            if limit is not None and head > limit + TOLERANCE:
                out.append(
                    f"{name}'s head, at least {head:.4g} in, is over {host}'s {what} on its "
                    f"{face}, at most {limit:.4g} in (R5-6)"
                )
    return out


def _host_fit(d: Design, r: Resolver) -> list[str]:
    """A part fits its host (revision 4, R4-7, c1-2's decision; revision 5, R5-6, on every axis by
    its place), refused where the part's least passes its host's most:

    - a firebox within a chamber: no larger than its inside along x and y, and its faces within
      the chamber's on all three axes, its top under the crown over it (``_fits_within``); one
      that lies outside the chamber it fires never stands in it (``_stands_beside``);
    - an opening in a chamber's or a firebox's face: no wider than the face (in a plumb wall its
      width along the wall, in a floor its width across y and its length along x), and a lone
      one's edges and head on the face (``_opening_fit``);
    - a setting: no larger than its chamber by its length and width, its top (its foot and its
      height) under the crown over the chamber."""
    out: list[str] = []

    def over(part: Q | None, host: Q | None) -> tuple[float, float] | None:
        if part is None or host is None:
            return None
        least, most = _inch(part)[0], _inch(host)[1]
        return (least, most) if least > most + TOLERANCE else None

    for name, p in d.parts.items():
        if isinstance(p, Firebox):
            fires = named(p.fires)  # a list (one_named takes a single name only)
            outside = settled(p.lies) == "outside" and len(fires) == 1
            if outside and isinstance(d.parts.get(fires[0]), Chamber):
                out += _stands_beside(d, r, name, fires[0])
            host = one_named(p.within)
            if host is None or not isinstance(d.parts.get(host), Chamber):
                continue
            for axis in ("x", "y"):
                bad = over(_extent(r, name, axis), _extent(r, host, axis))
                if bad is not None:
                    out.append(
                        f"{name} lies within {host}, but is at least {bad[0]:.1f} in along {axis}, "
                        f"more than {host}'s inside, at most {bad[1]:.1f} in (R4-7)"
                    )
            out += _fits_within(d, r, name, host)
        if isinstance(p, Opening) and p.host is not None and p.on in EXTENTS:
            host = p.host
            if not isinstance(d.parts.get(host), Chamber | Firebox):
                continue
            level = "y" if p.on in ("front", "back", "floor") else "x"
            sizes = [("width", p.width, level, "wide", "across")]
            if p.on == "floor":
                sizes.append(("length", p.length, "x", "long", "along x"))
            for field, v, axis, said, way in sizes:
                if v is None:
                    continue
                size = _try(lambda v=v, f=field, n=name: r.value(v, f"{n}.{f}"))
                bad = over(size, _extent(r, host, axis))
                if bad is not None:
                    out.append(
                        f"{name} is at least {bad[0]:.1f} in {said}, more than {host}'s {p.on} "
                        f"{way}, at most {bad[1]:.1f} in (R4-7)"
                    )
            out += _opening_fit(d, r, name, p, host)
    for key, s in ((d.firing.settings or {}) if d.firing is not None else {}).items():
        host = one_named(s.chamber)
        if host is None or not isinstance(d.parts.get(host), Chamber):
            continue
        for field, axis in (("length", "x"), ("width", "y")):
            v: Sourced[Any] | None = getattr(s, field, None)
            if v is None:
                continue
            where = f"firing.settings.{key}.{field}"
            size = _try(lambda v=v, where=where: r.value(v, where))
            bad = over(size, _extent(r, host, axis))
            if bad is not None:
                out.append(
                    f"the setting {key} is at least {bad[0]:.1f} in by its {field}, more than "
                    f"{host}'s inside, at most {bad[1]:.1f} in (R4-7)"
                )
        if s.height is not None:
            where = f"firing.settings.{key}"
            tall = _try(lambda h=s.height, w=where: r.value(h, f"{w}.height"))
            foot = (
                _try(lambda o=s.z_from, w=where: r.coord(o, "z", f"{w}.z_from"))
                if s.z_from is not None
                else _try(lambda h=host: r.face(h, "floor"))
            )
            crown = _crown_over(d, r, host)
            if tall is not None and foot is not None and crown is not None:
                top = _inch(foot)[0] + _inch(tall)[0]
                if top > crown + TOLERANCE:
                    out.append(
                        f"the setting {key}'s top, at least {top:.4g} in, is over {host}'s crown, "
                        f"at most {crown:.4g} in (R5-6)"
                    )
    return out


type Ends = tuple[float | None, float | None]
"""A face's extent along an axis, inches: its least end's least and its most end's most, an end
None where it isn't given."""


def _crown_over(d: Design, r: Resolver, part: str) -> float | None:
    """The highest a roof over a part reaches (its crown's most), or the part's own top: the top
    of a wall's face under it (R5-5); None where neither is given."""
    tops = [
        _try(lambda roof=roof: r.face(roof, "crown"))
        for roof, x in d.parts.items()
        if isinstance(x, Roof) and part in named(x.over)
    ]
    found = [_inch(q)[1] for q in tops if q is not None]
    if found:
        return max(found)
    own = _try(lambda: r.face(part, "top"))
    return None if own is None else _inch(own)[1]


def _face_extents(d: Design, r: Resolver, p: Opening) -> dict[str, Ends]:
    """The extent of an opening's face along each axis that places an opening on it (R5-5): a
    chamber's or a firebox's face between its other faces (both of a floor's), a plumb face up
    from its floor to the crown of the roof over it (or its own top); a Wall part's or a straight
    bag wall's face between its ends (along its run) and from its foot to its top."""
    part, face = p.host, p.on
    host = d.parts.get(part) if part is not None else None
    out: dict[str, Ends] = {}
    if part is None or face is None:
        return out
    if isinstance(host, Firebox) and host.bearing is not None:
        return out  # turned by its bearing: its faces aren't the frame's

    def at(o: Offset | None, axis: Axis) -> Q | None:
        return None if o is None else _try(lambda: r.coord(o, axis, f"{part}'s {face}"))

    def least(q: Q | None) -> float | None:
        return None if q is None else _inch(q)[0]

    def most(q: Q | None) -> float | None:
        return None if q is None else _inch(q)[1]

    if isinstance(host, Chamber | Firebox) and face in EXTENTS:
        where = _try(lambda: r.face(part, face)) if face in ("front", "back") else None
        for axis, (lo_face, hi_face) in EXTENTS[face].items():
            lo = _try(lambda f=lo_face: _face_at(r, part, f, where, f"{part}.{face}"))
            hi = _try(lambda f=hi_face: _face_at(r, part, f, where, f"{part}.{face}"))
            if lo is not None and hi is not None:
                out[axis] = (least(lo), most(hi))
        if face != "floor":
            out["z"] = (least(_try(lambda: r.face(part, "floor"))), _crown_over(d, r, part))
    elif isinstance(host, Wall | BagWall) and face in WALL_FACES:
        runs = settled(host.runs) if host.runs is not None else None
        if runs == "across":
            out["y"] = (least(at(host.y_from, "y")), most(at(host.y_to, "y")))
        elif runs == "along":
            out["x"] = (least(at(host.x_from, "x")), most(at(host.x_to, "x")))
        foot = at(host.z_foot, "z")
        out["z"] = (least(foot), most(at(host.z_top, "z")))
    elif isinstance(host, Roof) and face in ROOF_FACES:
        out.update(_roof_extents(d, r, part, host, face))
    elif isinstance(host, Opening) and face in ("bricking", "leaf"):
        out.update(_door_extents(r, part, host))
    return out


ROOF_FACES = frozenset({"crown", "flank-left", "flank-right", "flank-front", "flank-back"})


def _roof_extents(d: Design, r: Resolver, name: str, roof: Roof, face: str) -> dict[str, Ends]:
    """A roof's face's extent (R5-5, a vault's or a dome's): its crown over the plan of the part
    it is over, between that part's front and back and its right and left; a flank along the side
    it runs on and up from the lowest springing to the crown."""
    over = named(roof.over)
    under = over[0] if len(over) == 1 else None
    if under is None or not isinstance(d.parts.get(under), Chamber | Firebox):
        return {}
    box = _box(d, r, under)
    plan: dict[str, Ends] = {}
    for axis in ("x", "y"):
        lo, hi, _ = box[axis]  # pyright: ignore[reportArgumentType]
        plan[axis] = (None if lo is None else lo[0], None if hi is None else hi[1])
    if face == "crown":
        return plan
    feet = [
        _try(lambda s=s: r.coord(s.z, "z", f"{name}'s springing"))
        for s in (roof.springings or {}).values()
    ]
    low = min((_inch(q)[0] for q in feet if q is not None), default=None)
    crown = _try(lambda: r.face(name, "crown"))
    z: Ends = (low, None if crown is None else _inch(crown)[1])
    along = "x" if face in ("flank-left", "flank-right") else "y"
    return {along: plan[along], "z": z}


def _door_extents(r: Resolver, name: str, door: Opening) -> dict[str, Ends]:
    """A door's bricking's or leaf's extent (R5-5): the door's own opening, its width along the
    wall it is in (round its centre) and its height up from its foot; nothing where the door's
    wall, place or size isn't given."""
    out: dict[str, Ends] = {}
    if door.on not in ("front", "back", "left", "right"):
        return out
    axis: Axis = "y" if door.on in ("front", "back") else "x"
    centre = door.y if axis == "y" else door.x
    size = door.width if door.width is not None else door.diameter
    if centre is not None and size is not None:
        c = _try(lambda: r.coord(centre, axis, f"{name}.{axis}"))
        w = _try(lambda: r.value(size, f"{name}.width"))
        if c is not None and w is not None:
            half = _inch(w)[1] / 2
            out[axis] = (_inch(c)[0] - half, _inch(c)[1] + half)
    foot = _try(lambda: r.opening_foot(name))
    height = _try(lambda: r.opening_height(name))
    if foot is not None and height is not None:
        out["z"] = (_inch(foot)[0], _inch(add(foot, height))[1])
    return out


def _members_on_face(d: Design, r: Resolver, name: str, p: Opening) -> list[str]:
    """A pattern's members lie on their face (A9; revision 5, R5-5, for every holder whose face's
    extent is given, ``_face_extents``): a row's first and last member, an evenly pattern's ends,
    a grid's corners, a ring's reach round its centre and each member's own place lie within the
    face's extent along them, a plumb face's up to the crown over it; so does a lone opening's own
    height on a plumb face (along its face, ``_along_face``); a member's own place on the face's
    own axis is the face's."""
    from kilndesigner.design2.derive import const, mul
    from kilndesigner.units import Q_

    part, face = p.host, p.on
    host = d.parts.get(part) if part is not None else None
    if part is None or face is None:
        return []
    extents = _face_extents(d, r, p)
    if not extents:
        return []
    places: list[tuple[str, str, Q]] = []

    def place(what: str, axis: str, o: Offset | None) -> Q | None:
        q = None if o is None else _try(lambda: r.coord(o, axis, f"{name}'s {what}"))  # type: ignore[arg-type]
        if q is not None and axis in extents:
            places.append((what, axis, q))
        return q

    if p.pattern is None and not p.members:
        place("place", "z", p.z)  # a lone opening: its height on a plumb face (R5-5)
        if not isinstance(host, Chamber | Firebox):
            place("place", "x", p.x)
            place("place", "y", p.y)
        return _off_face(name, part, face, places, extents)
    if not (isinstance(p.pattern, Row) and p.pattern.axis == "z"):
        place("members' place", "z", p.z)

    def last(what: str, axis: str, first: Q | None, pitch: Any, n: int | None) -> None:
        if first is None or n is None or n < 2 or pitch is None:
            return
        step = _try(lambda: r.pitch(name, pitch, axis, f"{name}.pattern.pitch"))  # type: ignore[arg-type]
        if step is not None and axis in extents:
            places.append((what, axis, add(first, mul(step, const(Q_(float(n - 1), ""))))))

    pat = p.pattern
    if isinstance(pat, Row):
        first = place("first member", pat.axis, pat.first)
        last("last member", pat.axis, first, pat.pitch, _count(p.count))
    elif isinstance(pat, Evenly):
        place("pattern's start", pat.axis, pat.start)
        place("pattern's end", pat.axis, pat.end)
    elif isinstance(pat, Grid):
        fx = place("first member", "x", pat.first_x)
        fy = place("first member", "y", pat.first_y)
        last("last member along x", "x", fx, pat.pitch_x, _count(pat.along_x))
        last("last member along y", "y", fy, pat.pitch_y, _count(pat.along_y))
    elif isinstance(pat, Ring) and "x" in extents and "y" in extents:  # in plan: its reach
        radius = _try(lambda: r.value(pat.radius, f"{name}.pattern.radius"))
        reach: tuple[tuple[Axis, Offset, tuple[str, str]], ...] = (
            ("x", pat.x_centre, ("front", "back")),
            ("y", pat.y_centre, ("right", "left")),
        )

        def centre_at(o: Offset, a: Axis) -> Q | None:
            return _try(lambda: r.coord(o, a, f"{name}.pattern.{a}_centre"))

        for axis, centre, (near, far) in reach:
            c = centre_at(centre, axis)
            if c is None or radius is None:
                continue
            places.append((f"ring's {near}most member", axis, sub(c, radius)))
            places.append((f"ring's {far}most member", axis, add(c, radius)))
    out: list[str] = []
    own = FACE_AXIS.get(face)
    for m in p.members or []:
        for axis in ("x", "y", "z"):
            place(f"member {m.n}", axis, getattr(m, axis))
        o = getattr(m, own) if own is not None else None
        if isinstance(host, Chamber | Firebox) and face != "floor" and isinstance(o, Offset):
            here = _try(lambda o=o: r.coord(o, own, f"{name}.members"))  # type: ignore[arg-type]
            there = _try(lambda m=m: _face_at(r, part, face, m.x, f"{name}.members"))
            if here is not None and there is not None and not _agree(here, there):
                out.append(
                    f"{name}'s member {m.n} is in {part}'s {face}, but its {own} isn't there"
                )
    return out + _off_face(name, part, face, places, extents)


def _off_face(
    name: str, part: str, face: str, places: list[tuple[str, str, Q]], extents: dict[str, Ends]
) -> list[str]:
    """Each place that lies off its face's extent along its axis (R5-5)."""
    out: list[str] = []
    for what, axis, q in places:
        l0, e1 = extents[axis]
        h0, h1 = _inch(q)
        if (l0 is not None and h1 < l0 - TOLERANCE) or (e1 is not None and h0 > e1 + TOLERANCE):
            span = f"{'…' if l0 is None else f'{l0:.4g}'} to {'…' if e1 is None else f'{e1:.4g}'}"
            out.append(
                f"{name}'s {what}, {h0:.4g}–{h1:.4g} in along {axis}, isn't on {part}'s {face} "
                f"({span} in)"
            )
    return out


def _reading_datums(d: Design, r: Resolver) -> list[str]:
    """Every reading of a position's distance measured from its own datum (c3-14) is measured
    along the position's axis, the readings not taken included (A9): a datum on another axis, or
    one that isn't the design's, is refused."""
    from kilndesigner.design2.derive import axis_of

    out: list[str] = []
    for node in nodes(d):
        o = node.value
        if not isinstance(o, Offset) or o.by is None or o.by.readings is None:
            continue
        try:
            axis = axis_of(node.field, node.parent)
        except ValueError:
            continue
        for x in o.by.readings:
            if x.from_ is None:
                continue
            try:
                r.position(x.from_, axis, f"{node.path}.by#{x.id}")
            except NotGivenError:
                continue
            except ValueError as e:
                out.append(f"{node.path}.by#{x.id} is measured from {x.from_!r}: {e}")
    return out


def _slopes(d: Design) -> list[str]:
    """A slope or a climb over 100 % (steeper than 45°) is refused unless the design says it is
    steep (``steep``), beside its printed words; a slope is positive towards the face it names
    (``rises_toward``, ``falls_toward``), so a negative one is refused (A9, r2-29)."""
    from kilndesigner.design2.values import dimension_of, kind_of

    out: list[str] = []
    for node in nodes(d):
        v = node.value
        if not isinstance(v, Sourced) or node.field not in ("slope", "climb"):
            continue
        if dimension_of(kind_of(v)) != ("ratio", "ratio"):
            continue
        for x in v.every():
            ends = [q for q in (x.value, x.least, x.most, x.nominal) if q is not None]
            pct = [float(q.to("percent").magnitude) for q in ends]
            said = f"{node.path}#{x.id}" if isinstance(x, Reading) else node.path
            if node.field == "slope" and any(p < 0 for p in pct):
                out.append(
                    f"{said} is negative: a slope is positive towards the face it names "
                    "(rises_toward, falls_toward)"
                )
            if any(abs(p) > 100 + 1e-9 for p in pct) and not x.steep:
                out.append(
                    f"{said} is over 100 % (steeper than 45°): say it is steep (steep: true), "
                    "beside its printed words"
                )
    return out


def _twice(d: Design, r: Resolver) -> list[str]:
    """One wall recorded twice is refused (A9, r2-25): a part's own lining on a face where a Wall
    part stands, so a size over that face can't take one wall's thickness for the other's."""
    out: list[str] = []
    for wname, w in d.parts.items():
        if not isinstance(w, Wall) or w.runs.open:
            continue
        near, far = ("front", "back") if settled(w.runs) == "across" else ("right", "left")
        mine = tuple(_try(lambda f=f, w=wname: r.face(w, f)) for f in (near, far))
        if mine[0] is None or mine[1] is None:
            continue  # a wall not placed: which faces it stands on isn't known
        for other in named(w.between):
            walls = getattr(d.parts.get(other), "walls", None)
            if not isinstance(walls, dict):
                continue
            for face, wall_face in ((far, mine[0]), (near, mine[1])):
                theirs = _try(lambda f=face, o=other: r.face(o, f))
                if theirs is None or not _agree(wall_face, theirs):
                    continue
                lined = [
                    str(k)  # pyright: ignore[reportUnknownArgumentType]
                    for k, x in walls.items()  # pyright: ignore[reportUnknownVariableType]
                    if isinstance(x, Lining) and x.covers(face)
                ]
                if lined:
                    out.append(
                        f"{other}.walls.{lined[0]} lines its {face}, where the wall {wname} "
                        f"stands: one wall recorded twice; give it as {wname}'s lining alone"
                    )
    return out


def _targets(d: Design, r: Resolver) -> list[str]:
    """A target's place along the kiln (c1-16): a region runs forward, from its x to its x_to,
    and a place in a part's zone lies between that part's front and back (compared as bands)."""
    f = d.firing
    if f is None:
        return []
    held = [("firing.targets", f.targets or {})] + [
        (f"firing.runs.{k}.targets", run.targets or {}) for k, run in (f.runs or {}).items()
    ]
    out: list[str] = []
    for prefix, targets in held:
        for key, t in targets.items():
            where = f"{prefix}.{key}"
            places = [(n, o) for n, o in (("x", t.x), ("x_to", t.x_to)) if o is not None]
            qs = [
                (n, _try(lambda n=n, o=o, w=where: r.coord(o, "x", f"{w}.{n}"))) for n, o in places
            ]
            given = {n: q for n, q in qs if q is not None}
            back = "x" in given and "x_to" in given
            if back and _inch(given["x_to"])[1] < _inch(given["x"])[0] - TOLERANCE:
                out.append(f"{where}: its region runs back, from its x to its x_to")
            zone = t.zone if isinstance(t.zone, str) else None
            if zone is None or zone not in d.parts:
                continue
            front = _try(lambda z=zone: r.face(z, "front"))
            back = _try(lambda z=zone: r.face(z, "back"))
            if front is None or back is None:
                continue
            lo, hi = _inch(front)[0], _inch(back)[1]
            for n, q in given.items():
                q0, q1 = _inch(q)
                if q1 < lo - TOLERANCE or q0 > hi + TOLERANCE:
                    out.append(
                        f"{where}.{n}, {q0:.4g}–{q1:.4g} in along x, isn't in {zone} "
                        f"({lo:.4g} to {hi:.4g} in)"
                    )
    return out


FRONT_DRAFTS = frozenset({"cross", "down", "climbing"})
"""The drafts whose gas runs from the front, where it enters, to the back, where it leaves."""


def _x_of(d: Design, r: Resolver, name: str) -> Q | None:
    """A part's place along x, for the gas path: an opening's x, or the front or back face it is
    in; a firebox's middle; a chimney's centre. None where it isn't given."""
    from kilndesigner.design2.derive import const, mul
    from kilndesigner.units import Q_

    p = d.parts[name]
    if isinstance(p, Opening):
        if p.x is not None:
            return _try(lambda: r.coord(p.x, "x", f"{name}.x"))  # type: ignore[arg-type]
        host, face = p.host, p.on
        if host is not None and face in ("front", "back") and host in d.parts:
            return _try(lambda: r.face(host, face))  # type: ignore[arg-type]
        return None
    if isinstance(p, Firebox):
        ends = _try(lambda: (r.face(name, "front"), r.face(name, "back")))
        if ends is None:
            return None
        return add(ends[0], mul(sub(ends[1], ends[0]), const(Q_(0.5, ""))))
    if isinstance(p, Chimney) and p.x_centre is not None:
        return _try(lambda: r.coord(p.x_centre, "x", f"{name}.x_centre"))  # type: ignore[arg-type]
    return None


def _front(d: Design, r: Resolver) -> list[str]:
    """The front rule, by the gas path (c2-46): the front is where the fire enters the ware
    chamber, the back where the gas leaves it for the flue. Where ``front_is`` names the firing
    end and the draft is a cross, down or climbing one, every exit flue out of a chamber, and
    every chimney its gas rises to, lies in the chamber's back half, and the fire's way in (an
    inlet flue into the chamber, or the main firebox that fires it where no inlet is given) lies
    before its way out. Compared as bands: refused only where it can't hold."""
    from kilndesigner.design2.derive import const, mul
    from kilndesigner.units import Q_

    f = d.firing
    if d.frame.front_rule() != "firing-end" or f is None:
        return []
    if not set(f.draft.taken_kinds or []) & FRONT_DRAFTS:
        return []
    out: list[str] = []
    rule = "the front is where the fire enters the ware chamber, the back where the gas leaves it"
    for name, c in d.parts.items():
        if not isinstance(c, Chamber) or c.of is not None:
            continue
        ends = _try(lambda n=name: (r.face(n, "front"), r.face(n, "back")))
        if ends is None:
            continue
        middle = add(ends[0], mul(sub(ends[1], ends[0]), const(Q_(0.5, ""))))
        ins: list[tuple[str, Q]] = []
        outs: list[tuple[str, Q]] = []
        for n, p in d.parts.items():
            role = p.role.taken.value if isinstance(p, Opening) and not p.role.open else None
            here = isinstance(p, Opening) and p.host == name
            if (here and role == "exit-flue") or (isinstance(p, Chimney) and p.rises_from == name):
                q = _x_of(d, r, n)
                if q is not None:
                    outs.append((n, q))
            elif here and role == "inlet-flue" and (q := _x_of(d, r, n)) is not None:
                ins.append((n, q))
        for n, p in d.parts.items() if not ins else []:
            if not isinstance(p, Firebox) or p.role.open or name not in named(p.fires):
                continue
            if settled(p.role) == "main" and (q := _x_of(d, r, n)) is not None:
                ins.append((n, q))
        for n, q in outs:
            ahead = _try(lambda q=q, m=middle: _inch(sub(q, m))[1])
            if ahead is not None and ahead < -TOLERANCE:
                out.append(
                    f"frame.front_is is firing-end, but {n} leaves {name} in its front half "
                    f"({_shown_in(q)} along x): {rule}"
                )
        for a, qa in ins:
            for b, qb in outs:
                behind = _try(lambda qa=qa, qb=qb: _inch(sub(qb, qa))[1])
                if behind is not None and behind < -TOLERANCE:
                    out.append(
                        f"frame.front_is is firing-end, but the fire enters {name} at {a} behind "
                        f"where it leaves at {b}: {rule}"
                    )
    return out


def _stretches(d: Design, r: Resolver, name: str, p: Chamber | Firebox) -> list[str]:
    """A floor's stretches tile it front to back; where a firebox lies within the chamber, its
    run is the firebox's floor. Their ends are bands, compared as intervals: two ends agree where
    they overlap (a printed band's end and a face's band, c1-25)."""
    assert p.floor is not None
    found: list[Run] = []
    for key, s in p.floor.stretches.items():
        ends = _try(lambda s=s, key=key: r.stretch_ends(name, key, s))
        if ends is None:
            return []
        found.append((_inch(ends[0]), _inch(ends[1]), key))
    for box, b in d.parts.items():
        if isinstance(b, Firebox) and b.within == name:
            ends = _try(lambda box=box: (r.face(box, "front"), r.face(box, "back")))
            if ends is None:
                continue
            start, end = _inch(ends[0]), _inch(ends[1])
            # a firebox's run fills a gap in the floor, never overlaps it
            if not any(s[1] < end[0] - 0.5 and start[1] < e[0] - 0.5 for s, e, _ in found):
                found.append((start, end, box))
    found.sort(key=lambda run: sum(run[0]))  # in order along the run (an order, not a check)
    out: list[str] = []
    surfaces = {settled(p.floor.surface)} | {settled(s.surface) for s in p.floor.stretches.values()}
    clear = "slab-clear" in surfaces  # a slab clear of the walls leaves gaps by design
    for (_, end, a), (start, _, b) in itertools.pairwise(found):
        if start[1] < end[0] - 0.5:
            out.append(f"{name}'s floor has an overlap between its stretches {a} and {b}")
        elif start[0] > end[1] + 0.5 and not clear:
            out.append(f"{name}'s floor has a gap between its stretches {a} and {b}")
    front = _try(lambda: r.face(name, "front"))
    back = _try(lambda: r.face(name, "back"))
    if not clear and front is not None and found and _apart(_inch(front), found[0][0]):
        out.append(f"{name}'s floor's first stretch doesn't start at its front")
    if not clear and back is not None and found and _apart(_inch(back), found[-1][1]):
        out.append(f"{name}'s floor's last stretch doesn't end at its back")
    return out


def _plan_width(r: Resolver, name: str) -> list[str]:
    """Where stations (or a width varying along the run) give a part's plan, its one width is a
    width one of them holds (c1-3), compared as bands (overlap allowed, c1-25); a station not
    given may hold it, so it isn't checked against."""
    changes = r.plan_changes(name)
    if changes is None:
        return []
    width = _try(lambda: r.path(f"{name}.width"))
    stations = _try(lambda: r.plan(name))
    if width is None or stations is None or any(_agree(width, s.width) for s in stations):
        return []
    held = ", ".join(f"{s.where} {_shown_in(s.width)}" for s in stations)
    return [
        f"{name}.width, {_shown_in(width)}, is no station's width ({held}): where {changes} "
        "give its plan, its width is one of theirs"
    ]


def _shown_in(q: Q) -> str:
    lo, hi = _inch(q)
    return f"{lo:.4g} in" if math.isclose(lo, hi) else f"{lo:.4g}–{hi:.4g} in"


def _linings(r: Resolver, name: str, walls: dict[str, Lining]) -> list[str]:
    out: list[str] = []
    by_face: dict[str, list[tuple[str, Lining]]] = {}
    for key, lining in walls.items():
        for face in lining.faces or []:
            by_face.setdefault(str(face), []).append((key, lining))
    alls = by_face.pop("all", [])
    for face, found in by_face.items():
        found = found + alls
        unbanded = [k for k, x in found if x.z_from is None and x.z_to is None]
        if len(found) > 1 and unbanded:
            keys = ", ".join(k for k, _ in found)
            out.append(f"{name}'s {face} has two linings over one height ({keys})")
        bands: list[tuple[float, float, str]] = []
        for key, lining in found:  # a half-open band (a foot or a head alone) runs on (A9)
            if lining.z_from is None and lining.z_to is None:
                continue
            z0 = (
                None
                if lining.z_from is None
                else _try(lambda o=lining.z_from: r.coord(o, "z", f"{name}.walls"))
            )
            z1 = (
                None
                if lining.z_to is None
                else _try(lambda o=lining.z_to: r.coord(o, "z", f"{name}.walls"))
            )
            if (z0 is None and lining.z_from is not None) or (
                z1 is None and lining.z_to is not None
            ):
                continue  # an end given but not placed: nothing to check
            a = -math.inf if z0 is None else _inch(z0)[1]
            b = math.inf if z1 is None else _inch(z1)[0]
            for c, e, other in bands:
                if a < e - TOLERANCE and c < b - TOLERANCE:
                    out.append(f"{name}'s {face}: the linings {other} and {key} overlap in height")
            bands.append((a, b, key))
    for key, lining in walls.items():
        given = lining.thickness
        if given is not None and lining.layers:
            where = f"{name}.walls.{key}"
            alone = lining.model_copy(update={"thickness": None})
            total = _try(lambda g=given, w=where: r.value(g, w))
            layers = _try(lambda a=alone, w=where: r.thickness(a, w))
            if total is not None and layers is not None and not _agree(total, layers):
                out.append(f"{name}.walls.{key}: its thickness isn't its layers' sum")
    return out


def _stage_order(d: Design) -> list[str]:
    if d.firing is None or not d.firing.stages:
        return []
    stages = d.firing.stages
    out: list[str] = []
    firsts = [k for k, s in stages.items() if s.after is None]
    if len(firsts) != 1:
        out.append(f"the firing's stages have {len(firsts)} first stages; one follows none")
    for key in stages:
        seen = [key]
        here = stages[key].after
        while here is not None and here in stages:
            if here in seen:
                out.append(f"the stages follow each other round: {' → '.join([*seen, here])}")
                return out
            seen.append(here)
            here = stages[here].after
    followers: dict[str, list[str]] = {}
    for key, s in stages.items():
        if s.after is not None:
            followers.setdefault(s.after, []).append(key)
    for key, after in followers.items():
        if len(after) > 1:
            out.append(f"{', '.join(after)} all follow {key}: give the stages one order")
    return out


__all__ = ["consistency_problems"]

_ = (Flue, add)
