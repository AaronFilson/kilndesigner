"""Reference designs: every value sourced in full, and the dataset's facts as a view of the design
(ADR 0018).

A user's design may write plain values (the user's own choice). A reference design records a
built kiln from the book, so it may not: every value, reading, band end, derivation constant,
qualifier and part says where it comes from, with what that kind of source needs (a page for a
printed value; the figure, the printed dimension scaled against and the spread for a scaled one; a
reason for an assumption; the owner's record for an owner's answer), cited in full or by key
(``src``, ``owner``). A reference design states what a user's may leave to the format's rules:
each opening's count, each part's centre line, what a chamber holds, each datum's place, and where
every part is (or that the book doesn't say).
"""

from __future__ import annotations

import contextlib
import math
import re
from collections.abc import Callable
from typing import Any

import pint

from kilndesigner.design2.derive import (
    NotGivenError,
    OpenConflictError,
    Q,
    Resolver,
    axis_of,
    working,
)
from kilndesigner.design2.design import Design, effective, sourced_values
from kilndesigner.design2.frame import Offset
from kilndesigner.design2.mirror import PAIRS
from kilndesigner.design2.parts import Chamber, Firebox, FireboxRoof, Floor, Opening, Station
from kilndesigner.design2.provenance import provenance_problems
from kilndesigner.design2.sources import (
    addressed_problems,
    against,
    copy_problems,
    input_if_problems,
    measured_problems,
    prints_point,
    qualifier_problems,
    resolves,
    rule_of,
    same_end,
    series_problems,
    status_problems,
    text_problems,
)
from kilndesigner.design2.values import (
    STATUS_RANK,
    Confirm,
    Constant,
    NotGiven,
    OwnerAnswer,
    Reading,
    Rule,
    Source,
    Sourced,
    Valued,
    is_word,
    kind_of,
)
from kilndesigner.design2.walk import nodes
from kilndesigner.units import format_quantity


def _source_problems(path: str, s: dict[str, Any], band: bool | None) -> list[str]:
    """What a source of its status lacks. ``band`` is whether the value is a band (None for a
    part's or a stage's source, which has no value)."""
    out: list[str] = []
    status = s.get("status", "user")
    match status:
        case "user":
            out.append(f"{path} is the user's (a plain value): a reference design sources it")
        case "printed":
            if s.get("page") is None:
                out.append(f"{path} is printed: give its page")
        case "scaled":
            if s.get("page") is None or s.get("figure") is None:
                out.append(f"{path} is scaled: give its page and figure")
            if s.get("against") is None:
                out.append(f"{path} is scaled: give the printed dimension it was scaled against")
            if band is False and s.get("spread") is None:
                out.append(
                    f"{path} is scaled: give its spread as a band (least, most), or say in spread "
                    "why none is recorded"
                )
        case "drawing":
            if s.get("page") is None or s.get("figure") is None:
                out.append(f"{path} is read off a drawing: give its page and figure")
        case "owner":
            if s.get("owner") is None:
                out.append(f"{path} is the owner's: give the answer (owner)")
        case _:
            pass
    owner = s.get("owner")
    if isinstance(owner, OwnerAnswer) and owner.kind != "instruction" and status != "owner":
        out.append(
            f"{path}: an owner's {owner.kind} is a value of status owner; on a {status} value the "
            "owner's words can only be an instruction"
        )
    if (s.get("against") is not None or s.get("spread") is not None) and status != "scaled":
        out.append(f"{path}: against and spread are a scaled value's")
    return out


MEASURED = frozenset({"scaled", "drawing", "inferred"})
"""The statuses of a band that is a reading's spread: its point is the reading's own (a measure,
or an inference with its evidence), so a nominal rests on the band's source (R4-2)."""

POINT_SOURCES = frozenset({"printed", "owner", "scaled", "drawing", "inferred"})
"""The statuses a nominal's own source may have (R4-1): the book's point, the owner's, or one read
or inferred off the book with its evidence; never an assumption or a proposal, which choose."""


def nominal_problems(d: Design, path: str, v: Valued[Any] | Constant) -> list[str]:
    """A band's nominal rests on a structured source (R4-1, R4-2): its own (``nominal_source``,
    the book's or the owner's point), or, on a measurement's spread (a scaled or drawn band), the
    reading's own point. A point chosen inside a printed range, an owner's band, a rule's or a
    type's range (its middle, its top, a 'typical' value) is a choice, not a source: the value is
    the band, its nominal not given, and a consumer that needs a point says so. ``nominal_why``
    is words for people, never the point's source."""
    if v.nominal is None:
        return []
    own = v.nominal_source
    for s in (own, v):  # the rule's own words may give the point (R4-1), where they print it
        rule = effective(d, s).get("rule") if s is not None else None
        if isinstance(rule, Rule):
            r = rule_of(d, rule)
            said, words = r.get("nominal"), r.get("words")
            if (
                said is not None
                and same_end(v.nominal, said)
                and isinstance(words, str)
                and prints_point(words, said)
            ):
                return []
    if own is not None:
        status = effective(d, own).get("status")
        if status in POINT_SOURCES:
            return []
        return [
            f"{path}: its nominal's source is {status}: a point chosen inside a band is a "
            "choice, not a source (R4-1); give the book's or the owner's point, or leave the "
            "nominal out"
        ]
    status = effective(d, v).get("status")
    if status in MEASURED:
        return []
    return [
        f"{path}: its nominal has no source of its own, and its band is {status}: a point chosen "
        "inside a printed range, an owner's band or a rule's (the middle, the top, a typical "
        "value) isn't a source (R4-1); give the book's or the owner's point (nominal_source), or "
        "leave the nominal out"
    ]


def value_problems(d: Design, path: str, v: Valued[Any]) -> list[str]:
    out: list[str] = []
    s = effective(d, v)
    band = v.least is not None or v.most is not None or v.derive is not None  # its band, worked
    status = s.get("status")
    if v.input is not None:  # A5, r3-18: a template's value is each user's to set
        out.append(f"{path} is an input, a user's to set: a reference design records the book's")
    if v.derive is None and status == "derived":
        out.append(f"{path} is derived: give derive")
    if v.derive is not None and status not in (
        "derived",
        "assumed",
        "owner",
        "inferred",
        "proposed",
        "scaled",
        "drawing",
    ):
        out.append(f"{path} is a derivation of status {status}")
    out += _source_problems(path, s, band)
    out += nominal_problems(d, path, v)
    for end in ("least", "most", "faces"):  # a band's ends' and the faces' own sources
        bound: Source | None = getattr(v, f"{end}_source")
        if bound is not None:
            out += _source_problems(f"{path}.{end}_source", effective(d, bound), None)
    for key, named in (v.ends_source or {}).items():  # each named end's own source
        out += _source_problems(f"{path}.ends_source.{key}", effective(d, named), None)
    if v.derive is not None:
        for name, ref in v.derive.inputs.items():
            if isinstance(ref, Constant):  # every field of its source, its against among them
                where = f"{path}.derive.inputs.{name}"
                out += _source_problems(where, effective(d, ref), None)
                out += nominal_problems(d, where, ref)
    return out


_BARE_NOT_GIVEN = frozenset(
    {
        "not printed",
        "not drawn",
        "drawn unsized",
        "not scalable",
        "illegible",
        "none",
        "hidden",
        "none drawn",
        "undecided",
    }
)


def _not_given_problems(d: Design) -> list[str]:
    """Every ``not_given`` in a reference design says what the book does or doesn't show, never
    empty and never echoing its bare kind (r5a-5)."""
    out: list[str] = []
    for node in nodes(d):
        v = node.value
        if not isinstance(v, NotGiven):
            continue
        says = (v.says or "").strip()
        low = says.lower()
        if not says or low.replace(" ", "-") == v.kind or low in _BARE_NOT_GIVEN:
            out.append(
                f"{node.path} is not_given ({v.kind}), but says nothing: state what the book does "
                "or doesn't show (r5a-5)"
            )
    return out


def reference_problems(design: Design, *, variant: bool = False, sources: bool = True) -> list[str]:
    """What keeps the design from being a reference design: every value sourced in full, and
    (``sources``) revision 3's checks, each worked out from the schema: what each status requires
    on every source and the prose checks (A1), every field a consumer reads addressed (A3), each
    copy's basis (A4), every qualifier a value's type asks (a size's faces or its ends, a pitch's,
    a cone's series, c3-15) and, where the kiln climbs, how each length along x is measured (A2)."""
    d = design
    out: list[str] = []
    if sources:
        out += (
            status_problems(d, variant=variant)
            + text_problems(d)
            + addressed_problems(d)
            + copy_problems(d)
        )
        out += qualifier_problems(d) + measured_problems(d) + series_problems(d)
        out += input_if_problems(d)  # in reference mode too (r5a-2)
    if d.mode != "reference":
        out.append("a reference design says mode: reference")
    if d.reference is None:
        out.append("a reference design names its kiln: give reference (book, pages, kiln)")
    if d.frame.zero is None or set(d.frame.zero) != {"x", "y", "z"}:
        out.append("frame.zero: name the position that is 0 on each axis (x, y and z)")
    if d.frame.front_is is None:
        out.append("frame.front_is: name the front rule that places the front")
    for key, c in d.constants.items():  # a shared constant's nominal, as a value's (R4-1)
        out += nominal_problems(d, f"constants.{key}", c)
    for path, v in sourced_values(d):
        if isinstance(v, Sourced) and v.readings is not None:
            continue  # each reading is checked as a value of its own
        if v.not_given is not None:
            continue  # a gap says its kind
        if v.solve is not None:
            # the tool's to find (A5): no number of its own, so the rule's place is its source
            if v.solve.page is None and v.solve.src is None:
                out.append(f"{path} is the tool's to find: give its rule's page (or src)")
            continue
        out += value_problems(d, path, v)
    for name, part in d.parts.items():
        if part.source is None:
            out.append(f"{name}: say why the part is in the design (its source)")
        else:
            out += _source_problems(f"{name}.source", effective(d, part.source), None)
    for key, datum in d.datums.items():
        if "at" not in datum.model_fields_set:
            out.append(f"{key}: give the datum's place (at), even where it is the origin")
    if d.firing is not None:
        for kind, items in (("stages", d.firing.stages or {}), ("events", d.firing.events or {})):
            for key, item in items.items():
                if item.source is None:
                    out.append(f"firing.{kind}.{key}: give its source")
                else:
                    out += _source_problems(
                        f"firing.{kind}.{key}.source", effective(d, item.source), None
                    )
        if d.firing.draft.source is None and d.firing.draft.not_given is None:
            out.append("firing.draft: give its source")
    for i, nm in enumerate(d.not_modelled):
        if nm.source is None:
            out.append(f"not_modelled[{i}] ({nm.fact}): give where the book shows it")
    for node in nodes(d):
        s = node.value
        if isinstance(s, Source) and s.confirm is not None and s.confirm.pending is None:
            out.append(f"{node.path} is pending: name the check it awaits (confirm.pending)")
    out += _not_given_problems(d)
    out += _stated(d)
    out += provenance_problems(d)
    if not variant:
        own = set(out)
        for key in d.variants:
            try:
                other = d.with_variant(key)
            except ValueError as e:  # pragma: no cover - the design's validator works each out
                out.append(f"variants.{key}: {e}")
                continue
            dropped = _dropped(d, key)
            out += [
                f"variants.{key}: {p}"
                for p in reference_problems(other, variant=True, sources=sources)
                if p not in own and not _rests_on_dropped(p, dropped)
            ]
    return out


def _dropped(d: Design, key: str) -> set[str]:
    """The parts a variant drops, with those of the variants it builds on (``on``)."""
    out: set[str] = set()
    seen: set[str] = set()
    at: str | None = key
    while at is not None and at in d.variants and at not in seen:
        seen.add(at)
        out |= set(d.variants[at].drop)
        at = d.variants[at].on
    return out


_RESTS = re.compile(r"its input rests on ([^, ]+), which isn't a value$")


def _rests_on_dropped(problem: str, dropped: set[str]) -> bool:
    """An input resting on a part the variant drops (r5a-2): in that variant nothing burns that
    fuel, so its input is never asked, and that is no slip (Bowen's prices, its gas dropped for
    the oil and wood options)."""
    m = _RESTS.search(problem)
    return m is not None and m.group(1).split(".", 1)[0] in dropped


def _stated(d: Design) -> list[str]:
    """What a reference design states rather than leaving to a rule: counts, centre lines, what a
    chamber holds, and every part's place (or that it isn't given). A place resting on an open
    conflict is worked out on each of its readings (B0.1), as ``facts()`` reports it: given on
    each, it is given, never read as not given (final-fixes 10 and 16: Singh's trench on its ring
    wall's thickness)."""
    out: list[str] = []
    r = Resolver(d)
    for name, p in d.parts.items():
        if isinstance(p, Opening) and p.count is None:
            out.append(f"{name}: give its count (1 too)")
        if isinstance(p, Chamber):
            if p.holds is None:
                out.append(f"{name}: say what it holds (holds)")
            if p.y_centre is None and p.outline is None:  # an outline's ends place it (B0.4)
                out.append(f"{name}: give its centre line (y_centre)")
        if isinstance(p, Firebox) and p.y_centre is None:
            out.append(f"{name}: give its centre line (y_centre)")
        if isinstance(p, Chamber | Firebox):
            for face in ("front", "left"):
                try:
                    r.each(_placing(name, face))
                except OpenConflictError as e:  # one it can't work reading by reading
                    out.append(
                        f"{name}: its place rests on an open conflict it can't be worked out on "
                        f"reading by reading ({e}); give it on each reading"
                    )
                except NotGivenError as e:
                    if "not given" not in str(e) or "isn't given" in str(e):
                        out.append(
                            f"{name}: its place isn't given ({e}); give it, or say the book doesn't"
                        )
                except ValueError:
                    pass
    return out


def _placing(name: str, face: str) -> Callable[[Resolver], Q]:
    """The work of placing a part's face: its front, or its left at its front where its plan
    changes along the run (c1-3)."""

    def work(r: Resolver) -> Q:
        if face == "left" and r.plan_changes(name) is not None:
            return r.side(name, face, r.face(name, "front"))
        return r.face(name, face)

    return work


def require_reference(design: Design) -> Design:
    """The design, or a refusal listing every value a reference design must source."""
    problems = reference_problems(design)
    if problems:
        raise ValueError(
            f"{design.name} isn't a reference design yet ({len(problems)}):\n- "
            + "\n- ".join(problems)
        )
    return design


def _text(x: object) -> object:
    if isinstance(x, pint.Quantity):
        return format_quantity(x)
    return x


def _weakest(statuses: list[str]) -> str:
    return max(statuses, key=lambda x: STATUS_RANK.get(x, 9)) if statuses else "derived"


def copies_of(d: Design, path: str) -> list[tuple[str, str]]:
    """The copies (``like``) a path's value is taken through, nearest first: each copy's name and
    the part it is like, where the path's field is one the copy takes from that part (A4, r2-5)."""
    head, _, rest = path.partition(".")
    field = re.split(r"[.\[#]", rest, maxsplit=1)[0]
    out: list[tuple[str, str]] = []
    while field and head in d.parts and len(out) <= len(d.parts):
        part = d.parts[head]
        if part.like is None or field not in part.inherited:
            break
        out.append((head, part.like))
        if part.mirror == "y":
            field = PAIRS.get(field, field)
        head = part.like
    return out


def copy_status(d: Design, name: str) -> str:
    """A copy's own source's status: why it is taken as the part it is like."""
    source = d.parts[name].source
    return str(effective(d, source).get("status", "user")) if source is not None else "user"


def _taken(d: Design, path: str) -> list[str]:
    """The statuses of the copies' own sources a path's value is taken through."""
    return [copy_status(d, name) for name, _ in copies_of(d, path)]


def source_rank(
    d: Design, source: Source, r: Resolver, seen: frozenset[str] = frozenset()
) -> list[str]:
    """The statuses a source rests on: its own, and, for a scaled one, what it is scaled against
    (c2-7, B0.13): a key of the sources table by its status, a path by its rank, so a value scaled
    on an assumed brick rests on the assumption. A reference that names nothing of the design is
    refused by the status checks (``sources.status_problems``), and adds nothing here."""
    s = effective(d, source)
    status = str(s.get("status", "user"))
    out = [status]
    if status != "scaled":
        return out
    for ref in against(s):
        if ref in d.sources:
            out.append(str(effective(d, d.sources[ref]).get("status", "user")))
        elif ref not in seen and resolves(d, ref):
            out.append(rank_path(d, ref, r, seen | {ref}))
    return out


def constant_rank(d: Design, c: Constant, r: Resolver, seen: frozenset[str] = frozenset()) -> str:
    """A derivation's constant's weakest status: its own (with what it is scaled against), and
    its band's ends' and nominal's own sources."""
    statuses = source_rank(d, c, r, seen)
    for end in (c.least_source, c.most_source, c.nominal_source):
        if end is not None:
            statuses += source_rank(d, end, r, seen)
    return _weakest(statuses)


def rank(
    d: Design, path: str, v: Valued[Any], r: Resolver, seen: frozenset[str] = frozenset()
) -> str:
    """The weakest status a value rests on: its own (with what a scaled one is scaled against)
    and its band's ends' (each end's own source), or for exact arithmetic its inputs', positions
    and faces included (a datum by its own source and its place, a face by the fields it is
    worked out from); and, on a value a copy takes from the part it is like, the copy's own
    source (A4). A value not given ranks not given (c1-12), never as the user's."""
    if v.not_given is not None:
        return "not given"
    statuses = source_rank(d, v, r, seen | {path})
    if statuses[0] == "derived":
        statuses = statuses[1:]
    statuses += _taken(d, path)
    qualifiers = [v.faces_source, *(v.ends_source or {}).values()]  # its meaning rests on them
    for end in (v.least_source, v.most_source, *qualifiers):
        if end is not None:
            statuses += source_rank(d, end, r, seen | {path})
    if v.derive is None and v.same_as is None:
        return _weakest(statuses)
    refs: list[str] = []
    if v.same_as is not None:
        refs.append(v.same_as)
    if v.derive is not None:
        for ref in v.derive.inputs.values():
            if isinstance(ref, Constant):
                statuses.append(constant_rank(d, ref, r, seen | {path}))
            else:
                refs.append(ref)
    for ref in refs:
        if ref not in seen:
            statuses.append(rank_path(d, ref, r, seen | {path}))
    return _weakest(statuses)


FACE_FIELDS: dict[str, tuple[str, ...]] = {
    "front": ("x_from", "x_centre", "x_face"),
    "back": ("x_from", "x_centre", "x_face", "x_to"),
    "right": ("y_centre", "y_face", "y_from"),
    "left": ("y_centre", "y_face", "y_to"),
    "floor": ("z_floor", "floor"),
    "top": ("z_top", "z_foot", "height", "roof"),
    "crown": ("z_crown", "rise", "springings"),
    "foot": ("z_foot",),
}
"""The fields a part's face is worked out from (c1-12): its place on the face's own axis, and its
size along that axis where the face lies a size from its place (``FACE_SIZES``); never an unrelated
size, so an x reads nothing of a width."""

FACE_SIZES: dict[str, tuple[str, ...]] = {
    "front": ("length", "width", "diameter"),
    "back": ("length", "width", "diameter"),
    "right": ("length", "width", "diameter", "stations"),
    "left": ("length", "width", "diameter", "stations"),
}


def _along(part: Any, face: str) -> set[str]:
    """The sizes a box-like part's face lies along: its length or width by the face's axis and the
    part's own axis, its diameter where it is round. A front or a back placed by its front face
    (``x_from``) takes no size for its front."""
    axis = "x" if face in ("front", "back") else "y"
    run = getattr(getattr(part, "axis", None), "taken", None)
    turned = getattr(run, "value", None) == "across"
    own = {"x": "width" if turned else "length", "y": "length" if turned else "width"}[axis]
    sizes = {own, "diameter", "stations"} & set(FACE_SIZES.get(face, ()))
    if face == "front" and getattr(part, "x_from", None) is not None:
        return set()
    return sizes


def rank_path(d: Design, ref: str, r: Resolver, seen: frozenset[str] = frozenset()) -> str:
    """The weakest status a path rests on: a value's, a position's, a datum's, a constant's or a
    face's (a face by the fields it is worked out from, c1-12)."""
    head, _, face = ref.partition(".")
    if head in d.datums and not face:
        datum = d.datums[head]
        statuses = source_rank(d, datum.source, r, seen) if datum.source else ["user"]
        statuses.append(rank_offset(d, datum.at, r, seen | {ref}))
        return _weakest(statuses)
    part = d.parts.get(head)
    if part is not None and face in FACE_FIELDS:
        statuses: list[str] = []
        for f in (*FACE_FIELDS[face], *_along(part, face)):
            for x, where in _ranked_fields(getattr(part, f, None), f"{head}.{f}"):
                if isinstance(x, Offset):
                    statuses.append(rank_offset(d, x, r, seen | {ref}, where))
                else:
                    statuses.append(rank(d, where, x, r, seen | {ref}))
        return _weakest(statuses)
    try:
        found, _, _ = r.find(ref)
    except ValueError:
        return "user"
    if isinstance(found, Sourced) and found.readings is not None:
        return _weakest([rank(d, ref, x, r, seen) for x in _ranked(found)])
    if isinstance(found, Valued):
        return rank(d, ref, found, r, seen)
    if isinstance(found, Offset):
        return rank_offset(d, found, r, seen, ref)
    if isinstance(found, Constant):
        return constant_rank(d, found, r, seen | {ref})
    return "derived"


def _ranked_fields(x: Any, where: str) -> list[tuple[Offset | Valued[Any], str]]:
    """The positions and values a face's field holds: itself, a floor's stretches' levels, a
    roof's springings' levels, a chamber's stations' places and widths."""
    if isinstance(x, Offset | Valued):
        return [(x, where)]
    out: list[tuple[Offset | Valued[Any], str]] = []
    if isinstance(x, Floor):
        for k, s in x.stretches.items():
            out += [(s.z, f"{where}.stretches.{k}.z"), (s.z_end, f"{where}.stretches.{k}.z_end")]
    elif isinstance(x, FireboxRoof):
        for f in ("z", "z_crown", "z_front", "z_back", "z_left", "z_right", "rise"):
            o = getattr(x, f)
            if o is not None:
                out.append((o, f"{where}.{f}"))
    elif isinstance(x, dict):
        for k, item in x.items():  # pyright: ignore[reportUnknownVariableType]
            if isinstance(item, Station):
                out += [(item.x, f"{where}.{k}.x"), (item.width, f"{where}.{k}.width")]
            elif isinstance(getattr(item, "z", None), Offset):
                out.append((item.z, f"{where}.{k}.z"))  # pyright: ignore[reportUnknownMemberType]
    return out


def rank_offset(
    d: Design, o: Offset, r: Resolver, seen: frozenset[str] = frozenset(), path: str = ""
) -> str:
    """A position's weakest status: its datum's or face's, its distance's, its own source's (with
    what a scaled one is scaled against), and where a copy takes it from the part it is like, the
    copy's own source (A4). A place not given ranks not given (c1-12)."""
    if o.not_given is not None:
        return "not given"
    statuses: list[str] = _taken(d, path) if path else []
    if o.source is not None:
        statuses += source_rank(d, o.source, r, seen)
    if o.from_ != "origin" and o.from_ not in seen:
        statuses.append(rank_path(d, o.from_, r, seen | {o.from_}))
    if o.by is not None:
        statuses += [rank(d, "by", by, r, seen) for by in _ranked(o.by)]
    return _weakest(statuses)


def _ranked(v: Sourced[Any]) -> list[Valued[Any]]:
    """The values a value's rank rests on: its taken reading, or every reading of an open
    conflict, or the value itself."""
    return v.every() if v.open else [v.taken]


def _end(x: pint.Quantity) -> object:
    """A band's end for a reader: an end the band doesn't give (an "up to" band's least, c1-11)
    is not given, never infinite."""
    return "not given" if math.isinf(float(x.magnitude)) else _text(x)


def _span(q: Q) -> dict[str, object]:
    s = q.span()
    out: dict[str, object] = {"least": _end(s.lo), "most": _end(s.hi)}
    if s.point is not None:
        out["value"] = _text(s.point)
    return out


def facts(design: Design) -> list[dict[str, Any]]:
    """The dataset's view of the design: one fact per value (and per reading) with its source and
    the weakest status it rests on, and one per position with its datum and its place in the
    frame. The dataset's facts and the kiln docs are generated from the design, so they can't
    drift from it (R-provenance-one-record)."""
    d = design
    r = Resolver(d)
    out: list[dict[str, Any]] = []
    for node in nodes(d):
        v = node.value
        path = node.path
        if isinstance(v, Offset):
            fact: dict[str, Any] = {"what": path, "from": v.from_}
            if v.at_x is not None:
                fact["at_x"] = v.at_x.from_
            try:
                fact["frame"] = _span(r.coord(v, axis_of(node.field, node.parent), path))
            except NotGivenError:
                fact["frame"] = "not given"
            except ValueError:
                continue
            fact.update(_copy_fact(d, path))
            fact["rests_on"] = rank_offset(d, v, r, path=path)
            out.append(fact)
            continue
        if isinstance(v, Source) and not isinstance(v, Valued):
            # a part's, a position's or a table's source awaiting its check (A8)
            s = effective(d, v)
            if isinstance(s.get("confirm"), Confirm):
                status = str(s.get("status", "user"))
                out.append(
                    {
                        "what": path,
                        "pending": s["confirm"].check,
                        "status": status,
                        "rests_on": status,
                    }
                )
            continue
        if isinstance(v, Sourced) and v.open:
            # an open conflict (B0.1): its readings are facts each (below), none taken
            out.append(
                {
                    "what": path,
                    "status": "open conflict",
                    "readings": [x.id for x in v.readings or []],
                    "question": v.question,
                    "rests_on": _weakest([rank(d, path, x, r) for x in v.every()]),
                }
            )
            continue
        if not isinstance(v, Valued) or (isinstance(v, Sourced) and v.readings is not None):
            continue
        fact = {"what": path}
        if isinstance(v, Reading):
            fact["reading_id"] = v.id
            fact["taken"] = v.taken
            if v.from_ is not None:
                fact["from"] = v.from_
        if v.not_given is not None:
            fact.update(status="not given", kind=v.not_given.kind)
            if v.not_given.says:
                fact["says"] = v.not_given.says
            out.append(fact)
            continue
        if v.solve is not None:
            fact.update(status="solved by the tool", solve=v.solve.rule, rests_on="solve")
            if v.solve.until is not None:
                fact["until"] = v.solve.until
            out.append(fact)
            continue
        for key in ("value", "least", "most", "nominal", "faces", "measured", "same_as"):
            x = getattr(v, key)
            if x is not None:
                fact[key] = _text(x)
        if v.same_as is not None and is_word(kind_of(v)):  # the word it names (c1-9)
            with contextlib.suppress(ValueError):
                fact["value"] = _text(r.word(v, path))
        elif v.derive is not None or v.same_as is not None:
            if v.derive is not None:
                fact["derive"] = v.derive.expr
            with contextlib.suppress(ValueError):
                worked = r.each(working(v, path))
                if list(worked) == [""]:
                    fact.update(_span(worked[""]))
                else:  # resting on an open conflict: its value on each reading
                    fact["on_readings"] = {on: _span(q) for on, q in worked.items()}
        src = effective(d, v)
        fact.update({k: _text(x) for k, x in src.items() if k not in ("owner", "confirm")})
        if isinstance(src.get("confirm"), Confirm):
            fact["pending"] = src["confirm"].check
        if isinstance(src.get("owner"), OwnerAnswer):
            a = src["owner"]
            fact["owner"] = f"{a.record}, {a.date.isoformat()}"
        if v.borrowed is not None:
            lent = v.borrowed if isinstance(v.borrowed, list) else [v.borrowed]
            fact["borrowed"] = "; ".join(f"{b.kiln}: {b.path or b.value}" for b in lent)
        for end in ("least_source", "most_source", "faces_source"):
            s_end = getattr(v, end)
            if s_end is not None:
                fact[end] = {k: _text(x) for k, x in effective(d, s_end).items() if k != "owner"}
        if v.ends_source:
            fact["ends_source"] = {
                key: {k: _text(x) for k, x in effective(d, s).items() if k != "owner"}
                for key, s in v.ends_source.items()
            }
        fact.update(_copy_fact(d, path))
        fact["rests_on"] = rank(d, path, v, r)
        out.append(fact)
    return out


def _copy_fact(d: Design, path: str) -> dict[str, str]:
    """On a value a copy takes from the part it is like: that part, and the copy's own source's
    status, which the value rests on too (A4, r2-5)."""
    found = copies_of(d, path)
    if not found:
        return {}
    name, like = found[0]
    return {"taken_as": like, "taken_status": copy_status(d, name)}
