"""The parts' own checks beside the consistency pass's (revision 3, stream A): each fact a part
states twice, or a relation it states, checked against itself. Bands agree where they overlap; a
fact not given is never checked against.

- A grate (c1-14): its widths at its ends are at its firebox's axis's ends; an unbarred strip is
  narrower than the grate; a fanned grate's bars' angle is its widths' spread over its length; a
  brick-arch grate's holes are in a firebox that has a grate.
- A roof: one that crosses another (a groin, c2-1) spans the other way over a part in common; a
  rise over springings that differ in level names the one it is over (c3-19), and is its crown
  over that one; ``x_crown`` is a dome's crown or the peak of a vault spanning along, within the
  run it is over (r2-17); its layers' roles (c4-24) run from the hot face out: a face, the ring,
  then its load and insulation, a layer bonded to the one inside it a ring's.
- The parts: a post stands in a space or a wall, before openings, its head's underside between
  its foot and its top (c1-24); a straight bag wall's thickness is the difference between its two
  faces (c2-31); a recess is shallower than its host's wall (c2-57); an opening serves another
  opening, a flue or a chimney (p2-11); a neighbour's parts are context, fired apart (B0.15); a
  fact about an unnamed member of a set stands on the set, none of its parts' own values past it
  (B0.14); a chimney's sections hold or taper to the next level as its profile does (c1-18).
- An oil drip (c3-12, c3-13): its plates per unit times its units are its plates in all; their
  overlap is less than their length; the face it stands in is its channel's; it fires through an
  opening; its feed's head stands above its top plate.

Nothing here calls the engine."""

from __future__ import annotations

import itertools
import math
from typing import TYPE_CHECKING, Any

from pydantic import TypeAdapter, ValidationError

from kilndesigner.design2.bands import NotGivenError, Q, add, apart, atan, const, div, mul, sub
from kilndesigner.design2.parts import (
    FACES,
    BagWall,
    Chimney,
    Firebox,
    Grate,
    Lining,
    OilDrip,
    Opening,
    Post,
    Roof,
    Wall,
)
from kilndesigner.design2.values import Gap, Valued, named, one_named, settled
from kilndesigner.units import Q_

if TYPE_CHECKING:
    from kilndesigner.design2.derive import Resolver
    from kilndesigner.design2.design import Design

TOLERANCE = 0.05
"""Inches two readings of one fact may differ by and still agree (consistency's)."""

ANGLE = math.radians(0.5)
"""Radians two readings of one angle may differ by and still agree (a drawn line's)."""

AXIS_ENDS = {"along": ("front", "back"), "across": ("left", "right"), "none": ()}


def _try(work: Any, *args: Any) -> Any:
    try:
        return work(*args)
    except NotGivenError:
        return None


def _word(v: Any) -> Any:
    """A choice's taken value; None where it isn't given or its readings are left open."""
    if v is None:
        return None
    try:
        return v.taken.value
    except NotGivenError:
        return None


def _inch(q: Q) -> tuple[float, float]:
    lo, hi, _ = q.bounds()
    return lo / 0.0254, hi / 0.0254


def _shown(q: Q, unit: str = "in") -> str:
    if unit == "in":
        lo, hi = _inch(q)
    else:
        a, b, _ = q.bounds()
        lo, hi = math.degrees(a), math.degrees(b)
    return f"{lo:.4g} {unit}" if math.isclose(lo, hi) else f"{lo:.4g}–{hi:.4g} {unit}"


def fitting_problems(d: Design, r: Resolver) -> list[str]:
    out: list[str] = []
    for name, p in d.parts.items():
        if isinstance(p, Firebox) and p.grate is not None:
            out += _grate(r, name, p, p.grate)
        if isinstance(p, Opening) and p.on == "grate":
            host = d.parts.get(p.host or "")
            if isinstance(host, Firebox) and host.grate is None:
                out.append(f"{name} is in {p.host}'s grate, which isn't given")
        if isinstance(p, Roof):
            out += _crossing(d, name, p)
            out += _rise_from(r, name, p)
            out += _peak(d, r, name, p)
        if isinstance(p, Post):
            out += _post(d, r, name, p)
        if isinstance(p, BagWall):
            out += _bag_wall(r, name, p)
        if isinstance(p, Opening):
            out += _recess(d, r, name, p)
            out += _serves(d, name, p)
        if isinstance(p, Chimney):
            out += _chimney(name, p)
        if isinstance(p, OilDrip):
            out += _oil_drip(d, r, name, p)
    out += _roles(d)
    out += _context(d)
    out += _sets(d, r)
    return out


# ---- roofs ---------------------------------------------------------------------------------------


def _spans(p: Roof) -> object:
    return settled(p.spans)


def _crossing(d: Design, name: str, p: Roof) -> list[str]:
    """c2-1: a roof names the roof it meets and how (a groin); crossing roofs span different
    ways, over a part in common."""
    if p.crosses is None:
        return []
    other = d.parts.get(p.crosses.roof)
    if not isinstance(other, Roof) or p.crosses.roof == name:
        return [f"{name}.crosses names {p.crosses.roof!r}, which isn't another roof"]
    out: list[str] = []
    mine, theirs = _spans(p), _spans(other)
    if mine is not None and mine == theirs:
        out.append(
            f"{name} crosses {p.crosses.roof}, but both span {mine}: crossing roofs span "
            "different ways"
        )
    over = [set(o) for o in (p.over, other.over) if isinstance(o, list)]
    if len(over) == 2 and not over[0] & over[1]:  # either not given (B0.9): not checked against
        out.append(f"{name} crosses {p.crosses.roof}, but they are over no part in common")
    return out


def springing_levels(r: Resolver, name: str, p: Roof) -> dict[str, Q]:
    """A roof's springings' levels, by key, where they are given."""
    out: dict[str, Q] = {}
    for key, s in (p.springings or {}).items():
        q = _try(r.coord, s.z, "z", f"{name}.springings.{key}.z")
        if q is not None:
            out[key] = q
    return out


def _differ(levels: list[Q]) -> bool:
    """Whether springings' levels differ: their differences worked out at their inputs' joint
    corners (``Q.corners``), so two springing from one datum whose level is a band, a worked one
    too, are one level (Phase 4's gap: the Olsen kits' and Phoenix's vaults named rise_from)."""
    return any(apart(q, levels[0]) * 39.37 > 1e-6 for q in levels[1:])


def _rise_from(r: Resolver, name: str, p: Roof) -> list[str]:
    """c3-19: a rise over springings that differ in level names the one it is over; where the
    roof gives its crown too, the rise is the crown over that springing (Bowen's 18 in over its
    back's, apart from its front's)."""
    if p.rise is None:
        return []
    levels = springing_levels(r, name, p)
    if p.rise_from is None:
        if len(levels) > 1 and _differ(list(levels.values())):
            return [
                f"{name}: its springings differ in level ({', '.join(levels)}), so name the one "
                "its rise is over (rise_from)"
            ]
        return []
    base = levels.get(p.rise_from)
    crown = _try(r.coord, p.z_crown, "z", f"{name}.z_crown") if p.z_crown is not None else None
    rise = _try(r.value, p.rise, f"{name}.rise")
    if base is None or crown is None or rise is None:
        return []
    over = sub(crown, base)
    lo, hi = _inch(sub(over, rise))
    if lo - TOLERANCE <= 0 <= hi + TOLERANCE:
        return []
    return [
        f"{name}: its crown is {_shown(over)} over its {p.rise_from} springing, not its rise "
        f"({_shown(rise)})"
    ]


def _peak(d: Design, r: Resolver, name: str, p: Roof) -> list[str]:
    """r2-17: x_crown is a dome's crown or a vault's peak where it spans along, within the run of
    what it is over."""
    if p.x_crown is None:
        return []
    form = settled(p.form)
    if form == "vault" and _spans(p) == "across":
        return [
            f"{name}.x_crown: a vault spanning across has its crown all along; x_crown is a "
            "dome's crown or the peak of a vault spanning along"
        ]
    x = _try(r.coord, p.x_crown, "x", f"{name}.x_crown")
    if x is None:
        return []
    out: list[str] = []
    for part in named(p.over):  # what it is over not given (B0.9): no run to check it within
        front = _try(r.face, part, "front")
        back = _try(r.face, part, "back")
        if front is None or back is None:
            continue
        if _inch(x)[1] < _inch(front)[0] - TOLERANCE or _inch(x)[0] > _inch(back)[1] + TOLERANCE:
            out.append(
                f"{name}.x_crown, {_shown(x)}, lies outside {part}'s run ({_shown(front)} to "
                f"{_shown(back)})"
            )
    return out


RANK = {"face": 0, "ring": 1, "load": 2, "insulation": 2}
"""The order a roof's layers' roles run from the hot face out (c4-24)."""


def _roles(d: Design) -> list[str]:
    """c4-24: a roof's (or an arched head's) layers' roles run from the hot face out, a face
    first, then the ring, then its load and insulation; a layer bonded to the one inside it is a
    ring's, the one inside a ring's too; a role is a roof's or an arched head's layers'."""
    from kilndesigner.design2.walk import nodes

    out: list[str] = []
    for node in nodes(d):
        lining = node.value
        if not isinstance(lining, Lining) or not lining.layers:
            continue
        roles = [_word(x.role) for x in lining.layers]
        bonded = [_word(x.bonded) is True for x in lining.layers]
        if not any(roles) and not any(bonded):
            continue
        arched = isinstance(node.parent, Roof) or (
            isinstance(node.parent, Opening) and node.field in ("head_ring", "lining")
        )
        if not arched:
            out.append(f"{node.path}: its layers' roles and bonds are a roof's or an arched head's")
            continue
        ranked = [(i, RANK[str(role)]) for i, role in enumerate(roles) if role is not None]
        for (i, a), (j, b) in itertools.pairwise(ranked):
            if b < a:
                out.append(
                    f"{node.path}.layers[{j}] is its {roles[j]}, outside its {roles[i]} "
                    f"(layers[{i}]): a roof's layers run face, ring, then its load and insulation"
                )
                break
        for i, b in enumerate(bonded):
            if b and (i == 0 or roles[i] != "ring" or roles[i - 1] != "ring"):
                out.append(
                    f"{node.path}.layers[{i}] is bonded to the layer inside it: both are the "
                    "ring's (role ring)"
                )
    return out


def _grate(r: Resolver, name: str, box: Firebox, g: Grate) -> list[str]:
    out: list[str] = []
    where = f"{name}.grate"
    axis = settled(box.axis)
    ends = AXIS_ENDS.get(str(axis), ())
    for key in g.width_at or {}:
        if key not in ends:
            out.append(
                f"{where}.width_at.{key} isn't an end of its firebox's axis "
                f"({', '.join(ends) or 'none'})"
            )
    widths = [(f"{where}.width", g.width)] + [
        (f"{where}.width_at.{k}", v) for k, v in (g.width_at or {}).items()
    ]
    given = [(w, q) for w, v in widths if v is not None and (q := _try(r.value, v, w)) is not None]
    strip = _try(r.value, g.strip, f"{where}.strip") if g.strip is not None else None
    if strip is not None:
        for w, q in given:
            if _inch(strip)[0] >= _inch(q)[1] - TOLERANCE:
                out.append(
                    f"{where}.strip, {_shown(strip)}, is as wide as {w} ({_shown(q)}): an "
                    "unbarred strip leaves bars beside it"
                )
    out += _fan(r, where, g, ends)
    return out


def _fan(r: Resolver, where: str, g: Grate, ends: tuple[str, ...]) -> list[str]:
    """A fanned grate's outermost bar's angle to its axis against its widths at its two ends
    over its length: tan(angle) = half their difference over its length."""
    bars, at = g.bars, g.width_at or {}
    if bars is None or bars.angle is None or g.length is None or len(ends) != 2:
        return []
    if any(e not in at for e in ends):
        return []
    for v in (g.length, *(at[e] for e in ends)):
        taken = _try(r.reading, v, where)
        if taken is None or taken.faces not in (None, "inside"):
            return []  # its sizes' faces, where not inside, are its host's to apply
    a = _try(r.value, at[ends[0]], f"{where}.width_at.{ends[0]}")
    b = _try(r.value, at[ends[1]], f"{where}.width_at.{ends[1]}")
    length = _try(r.value, g.length, f"{where}.length")
    angle = _try(r.value, bars.angle, f"{where}.bars.angle")
    if a is None or b is None or length is None or angle is None:
        return []
    spread = sub(a, b) if sum(_inch(sub(a, b))) >= 0 else sub(b, a)
    half = mul(spread, const(Q_(0.5, "")))
    worked = atan(div(half, length))
    lo, hi, _ = sub(worked, angle).bounds()
    if lo - ANGLE <= 0 <= hi + ANGLE:
        return []
    return [
        f"{where}.bars.angle, {_shown(angle, 'degree')}, isn't its widths' spread over its "
        f"length ({_shown(worked, 'degree')})"
    ]


# ---- the parts (c1-24, c2-31, c2-57, p2-11, B0.15, B0.14, c1-18) --------------------------------

POST_IN = ("chamber", "firebox", "flue", "chimney", "wall")


def _post(d: Design, r: Resolver, name: str, p: Post) -> list[str]:
    """c1-24: a post stands in a space or a wall, before openings; its top over its foot, its
    head's underside between them (a height is never read as a top)."""
    out: list[str] = []
    hosts = named(p.in_)
    if isinstance(p.in_, Gap):  # not given (B0.9): the ones it may be, each checked alike
        hosts = [str(c) for c in p.in_.not_given.candidates or []]
    for where in hosts:
        host = d.parts.get(where)
        if host is None or host.kind not in POST_IN:
            kind = "no part" if host is None else f"a {host.kind}"
            out.append(f"{name}.in names {where!r}, {kind}: a post stands in a space or a wall")
    for o in p.before or []:
        if not isinstance(d.parts.get(o), Opening):
            out.append(f"{name}.before names {o!r}, which isn't an opening")
    foot = _try(r.coord, p.z_foot, "z", f"{name}.z_foot") if p.z_foot is not None else None
    top = _try(r.coord, p.z_top, "z", f"{name}.z_top") if p.z_top is not None else None
    if foot is not None and top is not None and _inch(sub(top, foot))[1] <= 0:
        out.append(f"{name}'s top isn't above its foot")
    under = p.head.z_underside if p.head is not None else None
    if under is not None and foot is not None and top is not None:
        u = _try(r.coord, under, "z", f"{name}.head.z_underside")
        if u is not None and (
            _inch(sub(u, foot))[1] < -TOLERANCE or _inch(sub(top, u))[1] < -TOLERANCE
        ):
            out.append(f"{name}.head's underside, {_shown(u)}, isn't between its foot and top")
    return out


BAG_FIELDS = {"right": "y_from", "left": "y_to", "front": "x_from", "back": "x_to"}
OPPOSITE = {"right": "left", "left": "right", "front": "back", "back": "front"}


def bag_wall_face(r: Resolver, name: str, face: str) -> Q:
    """A straight bag wall's faces and ends (c2-31): y_from its right, y_to its left, x_from its
    front, x_to its back; running along, its right and left are its faces and its front and back
    its ends; running across, the other way about. A face not given is the other's less or plus
    its thickness, where that is given."""
    p = r.design.parts[name]
    assert isinstance(p, BagWall)
    if _word(p.plan) != "straight":
        raise NotGivenError(f"{name} is a ring: place things by its centre")
    axis = "y" if face in ("left", "right") else "x"
    own = getattr(p, BAG_FIELDS[face])
    if own is not None:
        return r.coord(own, axis, f"{name}.{BAG_FIELDS[face]}")
    faces_run = "along" if axis == "y" else "across"  # the run whose faces these are
    other = getattr(p, BAG_FIELDS[OPPOSITE[face]])
    if p.thickness is None or other is None or _word(p.runs) != faces_run:
        raise NotGivenError(f"{name}'s {face} isn't given")
    t = r.value(p.thickness, f"{name}.thickness")
    base = r.coord(other, axis, f"{name}.{BAG_FIELDS[OPPOSITE[face]]}")
    return add(base, t) if face in ("left", "back") else sub(base, t)


def _bag_wall(r: Resolver, name: str, p: BagWall) -> list[str]:
    """c2-31: a straight bag wall's thickness is the difference between its two faces (its right
    and left running along, its front and back running across)."""
    if _word(p.plan) != "straight" or p.thickness is None:
        return []
    pair = {"along": ("y_from", "y_to", "y"), "across": ("x_from", "x_to", "x")}.get(
        str(_word(p.runs))
    )
    if pair is None:
        return []
    a, b, axis = pair
    near, far = getattr(p, a), getattr(p, b)
    if near is None or far is None:
        return []
    with r.relative():
        q0 = _try(r.coord, near, axis, f"{name}.{a}")
        q1 = _try(r.coord, far, axis, f"{name}.{b}")
    t = _try(r.value, p.thickness, f"{name}.thickness")
    if q0 is None or q1 is None or t is None:
        return []
    apart = sub(q1, q0)
    if not _placed(apart):  # a place not given that both rest on cancels; one alone, not given
        return []
    lo, hi = _inch(sub(apart, t))
    if lo - TOLERANCE <= 0 <= hi + TOLERANCE:
        return []
    return [
        f"{name}'s faces are {_shown(apart)} apart ({a} to {b}), not its thickness ({_shown(t)})"
    ]


def _placed(q: Q) -> bool:
    try:
        q.placed()
    except NotGivenError:
        return False
    return True


def _recess(d: Design, r: Resolver, name: str, p: Opening) -> list[str]:
    """c2-57: a recess is an opening with a depth into its host less than the host's wall there
    (a hole through it gives no depth); its depth may taper (varies)."""
    roles = {x.value for x in p.role.every()}
    if p.depth is None:
        return [f"{name} is a recess: give its depth into its host"] if roles == {"recess"} else []
    if "recess" not in roles:
        return [
            f"{name} has a depth into its host, so it is a recess (role recess): a hole through "
            "it gives no depth"
        ]
    host, face = p.host, p.on
    if host is None or face is None:
        return []
    part = d.parts.get(host)
    wall = (
        _try(r.thickness, part.lining, f"{host}.lining")
        if isinstance(part, Wall)
        else _try(r.wall, host, face)
    )
    if wall is None:
        return []
    depths: list[tuple[str, Any]] = [(f"{name}.depth", p.depth)]
    for v in p.depth.every():
        for k, st in v.varies.stations.items() if v.varies is not None else []:
            depths.append((f"{name}.depth.varies.stations.{k}", st.value))
    out: list[str] = []
    for where, v in depths:
        q = _try(r.value, v, where)
        if q is not None and _inch(q)[1] >= _inch(wall)[0] - TOLERANCE:
            out.append(
                f"{where}, {_shown(q)}, reaches through {host}'s {face} wall ({_shown(wall)}): a "
                "recess is shallower than its host"
            )
    return out


def _serves(d: Design, name: str, p: Opening) -> list[str]:
    """p2-11: what an opening serves is another opening, a flue or a chimney, or a named member
    of one (a chimney's flue)."""
    from kilndesigner.design2.members import member

    out: list[str] = []
    for s in p.serves or []:
        target = d.parts.get(s)
        if s == name:
            out.append(f"{name}.serves names itself")
        elif target is None and member(d, s) is None:
            out.append(f"{name}.serves names {s!r}, which isn't a part or a named member")
        elif target is not None and target.kind not in ("opening", "flue", "chimney"):
            out.append(
                f"{name}.serves names {s!r}, a {target.kind}: it serves openings, flues and "
                "chimneys"
            )
    return out


def _context(d: Design) -> list[str]:
    """B0.15, c1-26: a part of a neighbouring structure names it (of); it is fired apart, so this
    kiln's firing names none."""
    out: list[str] = []
    apart = {n: p.of for n, p in d.parts.items() if p.of is not None}
    for n, of in apart.items():
        if of not in d.neighbours:
            out.append(f"{n}.of names {of!r}, which isn't one of the design's neighbours")
    f = d.firing
    if f is None or not apart:
        return out
    names: list[tuple[str, str]] = [  # a target's zone not given (B0.9) names no part
        (f"firing.targets.{k}.zone", z)
        for k, t in (f.targets or {}).items()
        if (z := one_named(t.zone)) is not None
    ]
    for k, st in (f.stages or {}).items():
        names += [(f"firing.stages.{k}.brings_up", c) for c in st.brings_up]
        names += [(f"firing.stages.{k}.fires", c) for c in st.fires]
    names += [  # a setting's chamber not given (B0.9) names no part
        (f"firing.settings.{k}.chamber", c)
        for k, s in (f.settings or {}).items()
        if (c := one_named(s.chamber)) is not None
    ]
    for where, n in names:
        if n in apart:
            out.append(
                f"{where} names {n!r}, context ({apart[n]}'s, fired apart): this kiln's firing "
                "names only its own parts"
            )
    return out


def _sets(d: Design, r: Resolver) -> list[str]:
    """B0.14, c1-22: a fact about an unidentified member of a set of parts ('the largest of the
    seven chambers') stands on the set: its parts of one kind, its member one of them or not
    given, its field one of theirs, its value of that field's kind; and none of the parts' own
    values goes past it (no larger than the largest's, no smaller than the smallest's)."""
    out: list[str] = []
    for key, s in d.sets.items():
        where = f"sets.{key}"
        missing = [n for n in s.of if n not in d.parts]
        if missing:
            out.append(f"{where}.of names {', '.join(missing)}, which isn't a part")
            continue
        found = [d.parts[n] for n in s.of]
        kinds = {p.kind for p in found}
        if len(kinds) != 1:
            out.append(f"{where}.of names parts of {len(kinds)} kinds: a set's parts are of one")
            continue
        if isinstance(s.member, str) and s.member not in s.of:
            out.append(f"{where}.member names {s.member!r}, which isn't one of the set's parts")
        info = type(found[0]).model_fields.get(s.field)
        if info is None or info.annotation is None:
            out.append(f"{where}.field: {s.field!r} isn't a {found[0].kind}'s field")
            continue
        try:
            typed: Any = TypeAdapter(info.annotation).validate_python(
                s.value.model_dump(by_alias=True, exclude_none=True)
            )
        except ValidationError, ValueError:
            out.append(f"{where}.value isn't a value of {s.field}'s kind")
            continue
        which = _word(s.which)
        ordered = ("largest", "longest", "tallest", "smallest")
        if not isinstance(typed, Valued) or which not in ordered:
            continue
        value = _try(r.value, typed, f"{where}.value")
        if value is None:
            continue
        for n in s.of:
            own = _try(r.path, f"{n}.{s.field}")
            if own is None:
                continue
            past = sub(value, own) if which == "smallest" else sub(own, value)
            if _inch(past)[0] > TOLERANCE:
                out.append(
                    f"{n}.{s.field}, {_shown(own)}, goes past the {which}'s ({_shown(value)}, "
                    f"{where})"
                )
    return out


def _chimney(name: str, p: Chimney) -> list[str]:
    """c1-18: a chimney's sections say how each holds to the next level, as its profile does: a
    stepped chimney's don't taper, a tapering one's aren't held to a step."""
    profile = _word(p.profile)
    out: list[str] = []
    for key, s in (p.sections or {}).items():
        to_next = _word(s.to_next)
        if (profile == "stepped" and to_next == "tapers") or (
            profile in ("taper", "cone-frustum") and to_next == "holds"
        ):
            out.append(
                f"{name}.sections.{key} {to_next} to the next level, but {name}'s profile is "
                f"{profile}"
            )
    return out


# ---- the oil drip (c3-12, c3-13) -----------------------------------------------------------------


def _oil_drip(d: Design, r: Resolver, name: str, p: OilDrip) -> list[str]:
    """c3-12, c3-13: an oil drip's plates per unit times its units are its plates in all; their
    overlap is less than their length; the face it stands in is its channel's; it fires through
    an opening; its feed's head stands above its top plate."""
    out: list[str] = []
    per, units, total = _word(p.plates), _word(p.count), _word(p.plates_total)
    counted = isinstance(per, int) and isinstance(units, int) and isinstance(total, int)
    if counted and per * units != total:
        out.append(
            f"{name}: {per} plates a unit in {units} units are {per * units} in all, not {total}"
        )
    overlap = _try(r.value, p.overlap, f"{name}.overlap") if p.overlap is not None else None
    plate = p.plate_length
    length = _try(r.value, plate, f"{name}.plate_length") if plate is not None else None
    if overlap is not None and length is not None and _inch(overlap)[0] >= _inch(length)[1]:
        out.append(f"{name}.overlap, {_shown(overlap)}, isn't less than its plates' length")
    host = d.parts.get(p.in_) if isinstance(p.in_, str) else None
    face = _word(p.face)
    if host is not None and face is not None and face not in FACES.get(host.kind, frozenset()):
        out.append(f"{name}.face names {p.in_}'s {face!r}, which a {host.kind} hasn't")
    if p.through is not None and not isinstance(d.parts.get(p.through), Opening):
        out.append(f"{name}.through names {p.through!r}, which isn't an opening")
    head = p.feed.z_head if p.feed is not None else None
    if head is not None and p.z_top is not None:
        with r.relative():  # the drip drawn apart: its head over its top plate still stands
            h = _try(r.coord, head, "z", f"{name}.feed.z_head")
            t = _try(r.coord, p.z_top, "z", f"{name}.z_top")
        if h is not None and t is not None:
            over = sub(h, t)
            if _placed(over) and _inch(over)[1] <= 0:
                out.append(f"{name}.feed.z_head: the oil's head isn't above its top plate")
    return out


__all__ = ["bag_wall_face", "fitting_problems"]
