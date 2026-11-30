"""Members on any repeated thing (B0.3): an opening's, a damper's, a flue's, a chimney section's
flues, the supports that carry a floor. One rule for all: the members are numbered within the
thing's count, in its pattern's order, and named where others name them (``<part>.<name>``: a
chimney's flue that its damper, its passive air and the firing's states name, c2-3). A pattern
lays them out in a row, evenly, round a ring, in a grid, round a closed loop at an inset from a
part's faces (c3-10), or in the gaps between another's members (c2-8: a floor's flue holes
between the ring arches that carry it).

Nothing here calls the engine: the checks are of the design's own record."""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from kilndesigner.design2.bands import NotGivenError, Q, add, const, div, mul, sub
from kilndesigner.design2.parts import (
    FACES,
    Between,
    Chamber,
    Firebox,
    Loop,
    Member,
    Row,
)
from kilndesigner.design2.values import settled
from kilndesigner.design2.walk import nodes
from kilndesigner.units import Q_

if TYPE_CHECKING:
    from kilndesigner.design2.derive import Resolver
    from kilndesigner.design2.design import Design

TOLERANCE = 0.05
"""Inches two readings of one fact may differ by and still agree (consistency's)."""


def _head(path: str) -> str:
    for i, ch in enumerate(path):
        if ch in ".[#":
            return path[:i]
    return path


def holders(d: Design, part: str | None = None) -> list[tuple[str, str, BaseModel]]:
    """Every repeated thing in the design (or in one part of it): its part, its path and the model
    that holds its count, pattern and members."""
    out: list[tuple[str, str, BaseModel]] = []
    if part is not None and part not in d.parts:
        return out
    walked = nodes(d) if part is None else nodes(d.parts[part], part, "parts", d)
    for node in walked:
        fields = type(node.value).model_fields
        if "members" in fields and "pattern" in fields and node.path:
            out.append((_head(node.path), node.path, node.value))
    return out


def named(d: Design, part: str) -> dict[str, tuple[str, Member]]:
    """A part's named members (B0.3), by name: each one's path and itself."""
    out: dict[str, tuple[str, Member]] = {}
    for owner, path, holder in holders(d, part):
        if owner != part:
            continue
        for i, m in enumerate(getattr(holder, "members", None) or []):
            if m.name is not None and m.name not in out:
                out[m.name] = (f"{path}.members[{i}]", m)
    return out


def member(d: Design, ref: str) -> tuple[str, Member] | None:
    """The member a reference ``<part>.<name>`` names, or None where it names none."""
    part, _, name = ref.partition(".")
    if part not in d.parts or not name or "." in name:
        return None
    return named(d, part).get(name)


def _count(holder: BaseModel) -> int | None:
    count: Any = getattr(holder, "count", None)
    if count is None:
        return None
    try:
        n = count.taken.value
    except NotGivenError:
        return None
    return n if isinstance(n, int) else None


def member_problems(
    d: Design, r: Resolver, states: Callable[[str, list[Any]], list[str]] | None = None
) -> list[str]:
    """Each repeated thing's members' names unique in their part and never one of its faces; a
    damper's members closing what resolves; a member's own states checked as its part's are
    (``states``, the consistency pass's check); a pattern between another's members lying in its
    gaps, as many as it has; a loop round a part's faces, its printed spacing its length over its
    count. Their numbers, once each and within the count (a band's most), are every repeated
    thing's relations' (``relations._members``), checked before these."""
    out: list[str] = []
    seen: dict[str, dict[str, str]] = {}
    for part, path, holder in holders(d):
        members: list[Member] = getattr(holder, "members", None) or []
        n = _count(holder)
        kind = getattr(d.parts.get(part), "kind", "")
        fields = set(type(d.parts[part]).model_fields) if part in d.parts else set[str]()
        for i, m in enumerate(members):
            where = f"{path}.members[{i}]"
            if m.name is not None:
                if m.name in FACES.get(kind, frozenset()) or m.name in fields:
                    out.append(
                        f"{where}: its name, {m.name!r}, is a {kind}'s face or field; name it "
                        "otherwise, so <part>.<name> names it alone"
                    )
                other = seen.setdefault(part, {}).get(m.name)
                if other is not None:
                    out.append(f"{where}: {part} has two members named {m.name!r} ({other})")
                seen[part][m.name] = where
            for ref in m.at or []:
                if ref not in d.parts and member(d, ref) is None:
                    out.append(f"{where}.at names {ref!r}, which isn't a part or a named member")
            if m.states and states is not None:
                out += states(where, m.states)
        pattern = getattr(holder, "pattern", None)
        if isinstance(pattern, Between):
            out += _between(d, r, part, path, holder, pattern)
        if isinstance(pattern, Loop):
            out += _loop(d, r, part, path, pattern, n)
    return out


def _other(d: Design, r: Resolver, of: str) -> BaseModel | None:
    try:
        found, _, _ = r.find(of)
    except NotGivenError, ValueError:
        return None
    if not isinstance(found, BaseModel) or "pattern" not in type(found).model_fields:
        return None
    return found


def _between(
    d: Design, r: Resolver, part: str, path: str, holder: BaseModel, pattern: Between
) -> list[str]:
    other = _other(d, r, pattern.of)
    if other is None:
        return [f"{path}.pattern.of names {pattern.of!r}, which isn't a repeated thing"]
    if not isinstance(getattr(other, "pattern", None), Row):
        return [f"{path}.pattern lies between {pattern.of}'s members: give that thing a row"]
    theirs, mine = _count(other), _count(holder)
    if theirs is not None and mine is not None and mine != theirs - 1:
        return [
            f"{path}: {mine} laid in the gaps between {pattern.of}'s {theirs}, which leave "
            f"{theirs - 1}"
        ]
    return []


def between_centres(r: Resolver, path: str, pattern: Between) -> tuple[str, list[Q]]:
    """The places of members laid between another's (c2-8): the middles of the gaps between its
    row's successive members, along its axis."""
    other = _other(r.design, r, pattern.of)
    row = getattr(other, "pattern", None)
    n = None if other is None else _count(other)
    if not isinstance(row, Row) or n is None:
        raise NotGivenError(f"{path}: the row it lies between isn't given in full")
    centres = row_centres(r, _head(pattern.of), other, row, n, f"{pattern.of}.pattern")
    half = const(Q_(0.5, ""))
    return row.axis, [add(a, mul(sub(b, a), half)) for a, b in itertools.pairwise(centres)]


def row_centres(
    r: Resolver, part: str, holder: BaseModel | None, row: Row, n: int, where: str
) -> list[Q]:
    """A row's members' centres along its axis: its first, then its pitch centre to centre."""
    first = r.coord(row.first, row.axis, f"{where}.first")
    pitch = r.pitch(part, row.pitch, row.axis, f"{where}.pitch", holder)
    return [add(first, mul(const(Q_(float(i), "")), pitch)) for i in range(n)]


def loop_length(r: Resolver, loop: Loop, where: str) -> Q:
    """A loop's length round the part it runs round (c3-10): a box's four inside faces less the
    inset at each, or a circle's wall less the inset; not given for another plan."""
    part = r.design.parts.get(loop.around)
    inset = r.value(loop.inset, f"{where}.inset")
    two = const(Q_(2.0, ""))
    plan = settled(part.plan) if isinstance(part, Chamber) else None
    if plan == "circle":
        radius = mul(r.size(loop.around, "diameter", "x"), const(Q_(0.5, "")))
        return mul(sub(radius, inset), const(Q_(2 * math.pi, "")))
    if plan == "rectangle" or (isinstance(part, Firebox) and part.bearing is None):
        run = sub(sub(r.face(loop.around, "back"), r.face(loop.around, "front")), mul(inset, two))
        span = sub(sub(r.face(loop.around, "left"), r.face(loop.around, "right")), mul(inset, two))
        return mul(add(run, span), two)
    raise NotGivenError(f"{where}: a loop round {loop.around}'s plan isn't worked out")


def _loop(d: Design, r: Resolver, part: str, path: str, loop: Loop, n: int | None) -> list[str]:
    host = d.parts.get(loop.around)
    if not isinstance(host, Chamber | Firebox):
        return [f"{path}.pattern runs round {loop.around!r}, which isn't a chamber or a firebox"]
    if loop.pitch is None or not n:
        return []
    where = f"{path}.pattern"
    try:
        length = loop_length(r, loop, where)
        pitch = r.pitch(part, loop.pitch, None, f"{where}.pitch")
    except NotGivenError:
        return []
    lo, hi, _ = sub(div(length, const(Q_(float(n), ""))), pitch).bounds()
    if lo / 0.0254 - TOLERANCE <= 0 <= hi / 0.0254 + TOLERANCE:
        return []
    llo, lhi, _ = length.bounds()
    return [
        f"{where}.pitch: {n} round a loop {llo / 0.0254:.4g}–{lhi / 0.0254:.4g} in long aren't "
        "spaced at its pitch"
    ]


__all__ = [
    "between_centres",
    "holders",
    "loop_length",
    "member",
    "member_problems",
    "named",
    "row_centres",
]
