"""Working out a design's values: bands, derivations and positions in the frame (ADR 0018).

This is arithmetic over the design's own record, not the engine. Every value and position is a
``Q``: a function of the design's banded values (its *inputs*), so that an expression using one
input twice, or two positions resting on one value, are worked out together and never widen
twice. A ``Q``'s band is its least and most over the corners of its inputs' bands (exact for an
expression monotone in each input over the bands, as sums, differences, products and quotients of
bands that don't cross zero are, and tan, atan, sqrt, min and max are); beyond 14 banded inputs it
falls back to interval arithmetic, which can only widen. Its point (the design's single number)
is worked out at its inputs' points, and is none where an input names none.

A ``Q`` knows whether it is a position (along an axis of the frame) or a distance: a position
less a position is a distance, a position plus a distance a position; a derivation's result, and a
size, must be a distance. Its kind is checked as it is built (a length isn't added to an angle,
an angle isn't a ratio) and a derived value's against its field's when the design is read, with
the value's path in the refusal.

The qualifiers a value carries are applied here, never ignored: a size's ``faces`` (outside, over
a wall, between centres, not stated), a length's ``measured`` (along the slope or the floor, not
stated), an opening's ``z_point``. A qualifier the book leaves unstated is an unknown choice, so
the value is the band over the choices and has no point. A value the design says is not given
raises ``NotGivenError`` where a number is needed; it never becomes a definite value.

A place the design doesn't give (a position not given, or its distance from its datum not given)
is an unknown, never a place invented (B0.10): a position resting on it is not given, but inside
a derivation (or ``Resolver.relative``) two positions resting on one unknown keep the distance
between them, as a box drawn apart from the kiln keeps its own heights.
"""

from __future__ import annotations

import ast
import contextlib
import itertools
import math
from collections.abc import Callable, Generator
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

import pint
from pydantic import BaseModel

from kilndesigner.design2 import fitting, outline
from kilndesigner.design2.bands import (
    CORNERS,
    EPS,
    NotGivenError,
    Q,
    Span,
    add,
    apart,
    atan,
    band,
    cbrt,
    choice,
    const,
    div,
    end,
    extreme,
    kind_name,
    mul,
    neg,
    power,
    rounded,
    sqrt,
    sub,
    tan,
    unknown,
)
from kilndesigner.design2.frame import FACE_AXIS, Axis, Datum, Offset
from kilndesigner.design2.parts import (
    ARCHED,
    BagWall,
    Bars,
    Chamber,
    Chimney,
    ChimneySection,
    Evenly,
    Firebox,
    Flue,
    Lining,
    OilDrip,
    Opening,
    Ring,
    Roof,
    Row,
    Stretch,
    Supports,
    Wall,
    second_size,
)
from kilndesigner.design2.values import (
    QUALIFIER_RULES,
    Constant,
    Derivation,
    OpenConflictError,
    Reading,
    Runs,
    Sourced,
    Valued,
    VaryStation,
    dimension_of,
    field_type,
    fits_kind,
    is_angle,
    is_word,
    kind_of,
    named,
    runs_of,
    takes_of,
)
from kilndesigner.design2.walk import nodes
from kilndesigner.units import Q_, parse_quantity

if TYPE_CHECKING:
    from kilndesigner.design2.design import Design


class SolvedError(NotGivenError):
    """A value the tool finds on each run (``solve``, A5): the design stores no number for it."""


type Env = dict[str, float]


def evaluate(expr: str, inputs: dict[str, Q]) -> Q:
    """An expression over its inputs: + − × ÷ and ``**`` (to a whole number or a sourced constant's
    power), integers, and the allowed functions (``values.FUNCTIONS``): tan, atan, sqrt, cbrt, min,
    max, floor, ceil and round (of a number, or to a multiple of a step), least and most (a band's
    ends)."""
    return _eval(ast.parse(expr, mode="eval").body, inputs)


def _eval(node: ast.expr, env: dict[str, Q]) -> Q:
    match node:
        case ast.Constant(value=bool()):
            raise ValueError("a derivation's numbers are numbers, not true or false")
        case ast.Constant(value=int() | float() as v):
            return const(Q_(float(v), ""))
        case ast.Name(id=name):
            if name == "pi" and name not in env:
                return const(Q_(math.pi, ""))
            return env[name]
        case ast.UnaryOp(op=ast.USub(), operand=x):
            return neg(_eval(x, env))
        case ast.UnaryOp(op=ast.UAdd(), operand=x):
            return _eval(x, env)
        case ast.BinOp(left=left, op=op, right=right):
            a, b = _eval(left, env), _eval(right, env)
            match op:
                case ast.Add():
                    return add(a, b)
                case ast.Sub():
                    return sub(a, b)
                case ast.Mult():
                    return mul(a, b)
                case ast.Div():
                    return div(a, b)
                case ast.Pow():
                    return power(a, b)
                case _:
                    pass
        case ast.Call(func=ast.Name(id=f), args=args, keywords=[]):
            qs = [_eval(x, env) for x in args]
            if f in ("min", "max"):
                return extreme(qs, f)
            if f in ("floor", "ceil", "round") and len(qs) in (1, 2):
                return rounded(qs[0], f, qs[1] if len(qs) == 2 else None)
            if len(qs) == 1:
                one = {"tan": tan, "atan": atan, "sqrt": sqrt, "cbrt": cbrt}.get(f)
                if one is not None:
                    return one(qs[0])
                if f in ("least", "most"):
                    return end(qs[0], f)
        case _:
            pass
    raise ValueError(f"{ast.unparse(node)!r} isn't arithmetic a derivation can use")


def _number(x: object, where: str) -> pint.Quantity:
    if isinstance(x, pint.Quantity):
        return x
    if isinstance(x, int | float) and not isinstance(x, bool):
        return Q_(float(x), "")
    raise ValueError(f"{where} is {x!r}, not a number")


def literal(text: str) -> pint.Quantity:
    """A constant's value: a number ('0.33') or a quantity ('2.75 in/ft', '5:12' as a ratio)."""
    try:
        return Q_(float(text), "")
    except ValueError:
        pass
    if ":" in text:
        rise, _, run = text.partition(":")
        return Q_(float(rise) / float(run), "")
    return parse_quantity(text)


def axis_of(field: str, parent: BaseModel | None) -> Axis:
    """An Offset's axis: its field's first letter, or the pattern's or the datum's axis."""
    if isinstance(parent, Datum):
        return parent.axis
    if isinstance(parent, Row | Evenly):
        return parent.axis
    if isinstance(parent, VaryStation):
        return parent.axis
    for letter in (field[:1], field[-1:] if field[-2:-1] == "_" else ""):
        if letter == "x" or letter == "y" or letter == "z":
            return letter
    raise ValueError(f"the position in {field!r} doesn't say its axis (x, y or z)")


def _level(off: Offset) -> tuple[str, str]:
    """An Offset's record, to tell two that are the same position."""
    return (off.from_, off.model_dump_json(exclude={"from_"}))


@dataclass(frozen=True)
class PlanStation:
    """A place along the run where a part's plan width is given (c1-3): its place in x, its
    inside width, its centre line where it gives its own, its path, and how the side runs on to
    the next ('straight' or 'stepped'; an arc, 'convex' or 'concave'; None, not given)."""

    x: Q
    width: Q
    y_centre: Q | None
    where: str
    runs: str | None
    radius: Q | None = None
    """An arc's radius, where the side runs on to the next station on one (c1-13)."""

    @property
    def centre(self) -> Q:
        assert self.y_centre is not None
        return self.y_centre


def _middle(q: Q) -> float:
    """A place's point, or its band's middle, to put places in order."""
    lo, hi, point = q.bounds()
    if point is not None:
        return point
    if math.isinf(lo) or math.isinf(hi):
        return 0.0 if math.isinf(lo) and math.isinf(hi) else (hi if math.isinf(lo) else lo)
    return (lo + hi) / 2


def _varies(lining: Lining) -> bool:
    """Whether a lining's thickness varies (B0.2): its total's, or a layer's (any reading's)."""
    values = [lining.thickness, *(layer.thickness for layer in lining.layers or [])]
    return any(v is not None and any(x.varies is not None for x in v.every()) for v in values)


AT_FLOOR = 0.05 * 0.0254
"""Metres a roof's springing may lie from a part's floor and still spring from it (a drawing's
line, as the consistency pass's tolerance)."""


def end_faces(axis: Axis) -> tuple[str, str]:
    """The faces a size along an axis ends at, near then far: its front and back along x, its
    right and left across y (B0.11: the keys of a size's ``ends``)."""
    return ("front", "back") if axis == "x" else ("right", "left")


def size_axis(
    d: Design, name: str, runs: Runs | None, holder: BaseModel | None = None
) -> Axis | None:
    """The frame axis a length of a part runs along, by the way its field's type says it runs
    (``values.Runs``): x or y; along its part's axis or across it (a firebox's, a flue's; a
    grate's and an ash pit's, their firebox's); along its roof's span; along its pattern's axis
    (``holder``, the pattern holding it); None for a round size, a length whose type says no way,
    or where the part's axis or span isn't given, or is turned off the frame's (a bearing)."""
    if runs is None or runs.way == "round":
        return None
    if runs.way == "x":
        return "x"
    if runs.way == "y":
        return "y"
    if runs.way == "pattern":
        axis = getattr(holder, "axis", None)
        return axis if axis in ("x", "y", "z") else None
    part = d.parts.get(name)
    if runs.way == "span":
        spans = part.spans if isinstance(part, Roof) else None
        if spans is None or spans.open or spans.taken.value is None:
            return None
        return "y" if spans.taken.value == "across" else "x"
    axis = getattr(part, "axis", None)
    if not isinstance(axis, Sourced) or axis.open or getattr(part, "bearing", None) is not None:
        return None
    run: object = axis.taken.value  # pyright: ignore[reportUnknownMemberType]
    if run in ("x", "y", "z"):  # a flue's axis is the frame's
        if runs.way != "axis":
            return None
        return "x" if run == "x" else "y" if run == "y" else "z"
    if run not in ("along", "across"):
        return None
    return "x" if (run == "along") != (runs.way == "across") else "y"


def _hull(qs: list[Q], key: str) -> Q:
    """One of several values, not said which: the band over them all, with no point where they
    differ (each a choice between it and the ones before)."""
    out = qs[0]
    for i, q in enumerate(qs[1:], start=1):
        out = add(out, mul(choice(f"{key}#{i}"), sub(q, out)))
    return out


@dataclass
class Resolver:
    """Works out values and positions over one design. An open conflict (readings with none
    taken, B0.1) is reported reading by reading (``each``); a reader that needs one value is
    refused, naming it (``OpenConflictError``), unless the resolver is given ``take``, a reader's
    own choice of reading (the translator's, said)."""

    design: Design
    take: Callable[[Sourced[Any], str], str] | None = None
    """For an open conflict, the id of the reading this resolver runs on (the reader says which,
    and why); None: the conflict is refused where one value is needed."""
    _took: dict[int, str] = field(default_factory=dict[int, str])
    """The reading taken for each open conflict met (by the value's id)."""
    _busy: list[str] = field(default_factory=list[str])
    _values: dict[int, Q] = field(default_factory=dict[int, Q])
    _faces: dict[tuple[str, str], Q] = field(default_factory=dict[tuple[str, str], Q])
    _unknowns: dict[int, Q] = field(default_factory=dict[int, Q])
    _relative: int = 0
    """Inside a derivation (or ``relative``), positions may rest on a place not given (B0.10)."""
    _named: dict[int, str] = field(default_factory=dict[int, str])
    """The reading a path names (``datum#reading``) for a value, while its path is worked out:
    the named reading, never the taken one (final-fixes item 18)."""

    def _enter(self, key: str, what: str) -> None:
        if key in self._busy:
            raise ValueError(f"{what} rests on itself: {' → '.join([*self._busy, key])}")
        self._busy.append(key)

    def _out(self, q: Q) -> Q:
        """What a reader gets: refused (not given) where it still rests on a place not given,
        except inside a derivation, where the place may cancel (B0.10)."""
        if self._relative == 0:
            q.placed()
        return q

    @contextlib.contextmanager
    def relative(self) -> Generator[None]:
        """Positions worked out inside it may rest on a place the design doesn't give (B0.10):
        a difference between two resting on one such place stands, and is the only thing to
        read of them (reading one alone is refused, not given)."""
        self._relative += 1
        try:
            yield
        finally:
            self._relative -= 1

    # ---- values -----------------------------------------------------------------------------

    def reading(self, v: Valued[Any], where: str) -> Valued[Any]:
        """The value a single-number reader runs on: the value itself, its taken reading, or, for
        an open conflict, the reading this resolver takes (``take``); with none to take, refused,
        naming the conflict."""
        if not isinstance(v, Sourced) or v.readings is None:
            return v
        named = self._named.get(id(v))
        if named is not None:  # a path names this reading (final-fixes item 18)
            return next(r for r in v.readings if r.id == named)
        if not v.open:
            return v.taken
        chosen = self._took.get(id(v))
        if chosen is None:
            if self.take is None:
                raise OpenConflictError(v, where)
            chosen = self._took[id(v)] = self.take(v, where)
        return next(r for r in v.readings if r.id == chosen)

    def copied(self, v: Valued[Any], where: str) -> bool:
        """Whether a value is another's resolved meaning (A2): its reading is written ``same_as``
        a path read resolved, not ``.written``, so its number is that value's with its qualifiers
        applied, once, where that value is worked out. Its own say what the meaning is (``check``
        refuses one that would change it) and are never applied again: La Borne's chamber width,
        the same as its bag wall station's 10 ft, the faces not stated on both, is the station's
        8.5-10 ft, never 7-10 ft (Phase 5, c1c-B-38)."""
        same = self.reading(v, where).same_as
        return same is not None and not same.endswith(".written")

    def each(self, work: Callable[[Resolver], Q]) -> dict[str, Q]:
        """What ``work`` gives on every reading of the open conflicts it rests on (B0.1), keyed
        by the readings it ran on ('path#id', joined by ' and '); on none, its one value (keyed
        ''). So an open conflict is reported in full, never as one reading or a blend of them."""
        out: dict[str, Q] = {}

        def run(r: Resolver, said: tuple[str, ...]) -> None:
            try:
                out[" and ".join(said)] = work(r)
            except OpenConflictError as e:
                if id(e.value) in r._took or e.value.readings is None:
                    raise  # a reader of it outside the resolver: it can't be run reading by reading
                for one in e.value.readings:
                    fresh = Resolver(self.design, self.take)
                    fresh._took = {**r._took, id(e.value): one.id}
                    run(fresh, (*said, f"{e.where}#{one.id}"))

        run(self, ())
        return out

    def value(self, v: Valued[Any], where: str) -> Q:
        """A value: its taken reading's (or the reading this resolver takes of an open conflict),
        its point or band, its derivation, or what it is the same as. Its ``measured`` is the
        field's business (``level``)."""
        if isinstance(v, Sourced) and v.readings is not None:
            one = self.reading(v, where)
            assert isinstance(one, Reading)
            said = f"{where}#{one.id}" if v.open else f"{where} (its taken reading)"
            return self.value(one, said)
        cached = self._values.get(id(v))
        if cached is None:
            cached = self._value(v, where)
            self._values[id(v)] = cached
        return self._out(cached)

    def _value(self, v: Valued[Any], where: str) -> Q:
        if v.not_given is not None:
            raise NotGivenError(f"{where} is not given")
        if v.solve is not None:
            raise SolvedError(f"{where} is the tool's to find on each run ({v.solve.rule})")
        if v.derive is not None:
            q = self._derived(v.derive, where)
        elif v.same_as is not None:
            self._enter(f"same_as {id(v)}", where)
            try:
                q = self.path(v.same_as)
            finally:
                self._busy.pop()
            if q.axis is not None:
                raise ValueError(f"{where} is the same as {v.same_as}, a position, not a value")
        elif v.value is not None:
            q = const(_number(v.value, where))
        elif v.least is None and v.most is None:  # pragma: no cover - the model refuses it
            raise NotGivenError(f"{where} has no value")
        else:
            lo = None if v.least is None else _number(v.least, where)
            hi = None if v.most is None else _number(v.most, where)
            point = None if v.nominal is None else _number(v.nominal, where)
            q = band(f"{where}#{id(v)}", lo, hi, point)
        return q

    def word(self, v: Valued[Any], where: str) -> Any:
        """A word's value (a material, a choice, a cone, c1-9): its own, its taken reading's (or
        the reading this resolver takes of an open conflict), or, written ``same_as``, the word of
        the value it names, followed through, and checked a value of this one's kind (never
        evaluated as a number). Not given, refused (``NotGivenError``)."""
        one = self.reading(v, where)
        if one.not_given is not None:
            raise NotGivenError(f"{where} is not given")
        if one.solve is not None:
            raise SolvedError(f"{where} is the tool's to find on each run ({one.solve.rule})")
        if one.same_as is None:
            return one.value
        self._enter(f"same_as {id(one)}", where)
        try:
            other, _, _ = self.find(one.same_as)
            if not isinstance(other, Valued):
                raise ValueError(f"{where} is the same as {one.same_as}, which isn't a value")
            word = self.word(other, one.same_as)
        finally:
            self._busy.pop()
        kind = kind_of(one)
        if kind is not None and not fits_kind(kind, word):
            raise ValueError(
                f"{where} is the same as {one.same_as}, {word!r}, which isn't a value its field "
                "takes"
            )
        return word

    def constant(self, ref: Constant, where: str) -> Q:
        """A constant's number, or a rule's printed range (A7) carried as a band of its own: one
        band per constant, so a shared constant used twice is worked out jointly."""
        if ref.value is not None:
            return const(literal(ref.value))
        cached = self._values.get(id(ref))
        if cached is None:
            cached = band(
                f"constant:{where}#{id(ref)}",
                None if ref.least is None else literal(ref.least),
                None if ref.most is None else literal(ref.most),
                None if ref.nominal is None else literal(ref.nominal),
            )
            self._values[id(ref)] = cached
        return cached

    def _derived(self, d: Derivation, where: str) -> Q:
        """A derivation's value, its inputs worked out together: positions resting on one place
        not given cancel in it (B0.10); a value that still rests on one is not given."""
        self._enter(f"derived {id(d)}", where)
        try:
            env: dict[str, Q] = {}
            with self.relative():
                for name, ref in d.inputs.items():
                    if isinstance(ref, Constant):
                        env[name] = self.constant(ref, f"{where}.{name}")
                    else:
                        env[name] = self.path(ref)
            try:
                q = evaluate(d.expr, env)
            except pint.errors.DimensionalityError as e:
                raise ValueError(f"{where}: {d.expr} mixes units ({e})") from None
            except NotGivenError:
                raise
            except ValueError as e:
                raise ValueError(f"{where}: {d.expr} {e}") from None
            if q.axis is not None:
                raise ValueError(
                    f"{where}: {d.expr} works out a position in {q.axis}, not a distance: "
                    "subtract the position it is measured from"
                )
            return q
        finally:
            self._busy.pop()

    def level(self, v: Valued[Any], q: Q, axis: Axis, where: str) -> Q:
        """A length along ``axis`` as the frame reads it, its ``measured`` applied: along the
        kiln's climb to level, or the band over level and the slope where it isn't stated. A
        copy read resolved is levelled where its value is worked out (``copied``)."""
        if self.copied(v, where):
            return q
        m = self.reading(v, where).measured
        if m is None or m in ("level", "plumb", "arc", "chord"):
            return q
        if axis == "z":
            raise ValueError(f"{where} is a height measured {m}: heights are plumb")
        climb = self.design.climb
        if m == "along-floor":
            raise NotGivenError(
                f"{where} is measured along the floor: give it level, or as the part's own "
                "length where its floor is one stretch"
            )
        if climb is None:
            if m == "not-stated":
                return q
            raise NotGivenError(f"{where} is measured along the slope, and the climb isn't given")
        r = self.value(climb, "climb")
        cos = div(const(Q_(1.0, "")), sqrt(add(const(Q_(1.0, "")), mul(r, r))))
        if m == "along-slope":
            return mul(q, cos)
        # not stated: between the slope's level run and the length as given
        s = choice(f"measured:{where}")
        one = const(Q_(1.0, ""))
        return mul(q, sub(one, mul(s, sub(one, cos))))

    # ---- positions ----------------------------------------------------------------------------

    def coord(self, o: Offset, axis: Axis, where: str) -> Q:
        """An Offset's position in the frame along ``axis``. A place not given (the Offset's
        own, or its distance from its datum) is an unknown (B0.10): never a place invented, and
        cancelling where two positions rest on it."""
        if o.not_given is not None:
            return self._out(self._unknown(o, where, axis))
        ref = o.from_
        by = o.by
        if isinstance(by, Sourced) and by.readings is not None:
            taken = self.reading(by, f"{where}.by")
            if isinstance(taken, Reading) and taken.from_ is not None:
                ref = taken.from_
        base = self.position(ref, axis, where, o.at_x)
        if by is None:
            return self._out(base)
        if self.reading(by, f"{where}.by").not_given is not None:
            return self._out(add(base, self._unknown(by, f"{where}.by", None)))
        d = self.level(by, self.value(by, f"{where}.by"), axis, f"{where}.by")
        if d.axis is not None:  # pragma: no cover - a value is a distance
            raise ValueError(f"{where}.by is a position")
        return self._out(add(base, d))

    def _unknown(self, record: object, where: str, axis: Axis | None) -> Q:
        """The one unknown a record not given stands for, wherever it is reached from."""
        q = self._unknowns.get(id(record))
        if q is None:
            q = unknown(where, id(record), Q_(1.0, "inch").units, axis)
            self._unknowns[id(record)] = q
        return q

    def position(self, ref: str, axis: Axis, where: str, at_x: Offset | None = None) -> Q:
        if ref == "origin":
            return const(Q_(0.0, "inch"), axis)
        datum = self.design.datums.get(ref)
        if datum is not None:
            if datum.axis != axis:
                raise ValueError(f"{where} runs in {axis}, but {ref!r} is a datum in {datum.axis}")
            return self.datum(ref)
        part, _, face = ref.partition(".")
        if part in self.design.parts and face in FACE_AXIS:
            if FACE_AXIS[face] != axis:
                raise ValueError(
                    f"{where} runs in {axis}, but {ref!r} is a position in {FACE_AXIS[face]}"
                )
            if face == "floor":
                return self.floor_at(part, at_x, where)
            if face in ("left", "right") and at_x is not None:
                return self.side(part, face, self.coord(at_x, "x", f"{where}.at_x"))
            return self.face(part, face)
        q = self.path(ref)
        if q.axis is None:
            raise ValueError(f"{where} is measured from {ref!r}, which isn't a position")
        if q.axis != axis:
            raise ValueError(f"{where} runs in {axis}, but {ref!r} is a position in {q.axis}")
        return q

    def datum(self, name: str) -> Q:
        d = self.design.datums[name]
        self._enter(f"datum {name}", f"the datum {name}")
        try:
            return self.coord(d.at, d.axis, name)
        finally:
            self._busy.pop()

    def datum_on(self, name: str, reading: str, where: str) -> Q:
        """A datum's place on one reading of its distance (``tube-end#fig-4-7``): the reading the
        path names, its own datum (``from``) and measure applied, never the taken one (final-fixes
        item 18)."""
        by = self.design.datums[name].at.by
        if not isinstance(by, Sourced) or by.readings is None:
            raise ValueError(f"{where!r}: the datum's place has no readings")
        if not any(r.id == reading for r in by.readings):
            raise ValueError(f"{where!r}: the datum's place has no reading {reading!r}")
        before = self._named.get(id(by))
        self._named[id(by)] = reading
        try:
            return self.datum(name)
        finally:
            if before is None:
                self._named.pop(id(by), None)
            else:
                self._named[id(by)] = before

    # ---- linings ----------------------------------------------------------------------------

    def thickness(self, lining: Lining, where: str) -> Q:
        """A lining's thickness: its total where given, or its layers' sum."""
        if lining.thickness is not None:
            return self.value(lining.thickness, f"{where}.thickness")
        if lining.layers is None:
            raise NotGivenError(f"{where}'s layers are not given")
        total = const(Q_(0.0, "inch"))
        for i, layer in enumerate(lining.layers):
            total = add(total, self.value(layer.thickness, f"{where}.layers[{i}].thickness"))
        return total

    def section(
        self,
        owner: str,
        v: Valued[Any] | None,
        where: str,
        at_z: Q | None = None,
        sides: tuple[str, str] | None = None,
    ) -> Q:
        """A section's inside size (a chimney's, a flue's, an opening's), its ``faces`` applied:
        outside less both walls of the part (the linings at the section's height), not stated the
        band between; an opening's size is its clear opening (it has no walls of its own), so a
        faces it has no rule for is refused. The walls are those on ``sides``, the two faces the
        size runs between (a rectangular chimney's width its right and left, its depth its front
        and back, each lined on its own, r2-22); else its round wall twice."""
        if v is None:
            raise NotGivenError(f"{where} isn't given")
        q = self.value(v, where)
        if self.copied(v, where):
            return q  # its value's inside, worked out there (A2)
        faces = self.reading(v, where).faces
        if faces is None or faces in ("inside", "clear"):
            return q
        if isinstance(self.design.parts.get(owner), Opening):
            if faces == "not-stated":
                return q
            raise ValueError(
                f"{where} runs between {faces}: an opening's size is its clear opening"
            )
        two = const(Q_(2.0, ""))
        if sides is None:
            walls = mul(self.wall(owner, "wall", at_z), two)
        else:
            walls = add(self.wall(owner, sides[0], at_z), self.wall(owner, sides[1], at_z))
        match faces:
            case "outside":
                return sub(q, walls)
            case "centres":
                return sub(q, div(walls, two))
            case "not-stated":
                return sub(q, mul(choice(f"faces:{where}"), walls))
            case _:
                raise ValueError(f"{where} runs between {faces}, which isn't a section's")

    def wall(self, name: str, face: str, at_z: Q | None = None) -> Q:
        """The thickness of a part's own wall on a face, at its floor's level (the lining whose
        band of height holds the floor's level; refused where none or two do, never chosen by the
        order they are written in): a shared face's is its host's. Where the part has no wall of
        its own there (no lining on the face, or one the book says is none) and a roof over it
        springs from its floor on that face, the roof's lining: an arch springing from the floor
        serves as its own wall (B0.11). A Wall part standing on the face is never found by its
        place: a size measured over it names it (``ends``)."""
        part = self.design.parts[name]
        if isinstance(part, Firebox) and part.shares and face in part.shares:
            assert part.within is not None
            return self.wall(part.within, face)
        walls = getattr(part, "walls", None)
        found: list[tuple[str, Lining]] = []
        if isinstance(walls, dict):
            for key, lining in walls.items():  # pyright: ignore[reportUnknownVariableType]
                if isinstance(lining, Lining) and lining.covers(face):
                    found.append((str(key), lining))  # pyright: ignore[reportUnknownArgumentType]
        if len(found) > 1:
            found = self._at_floor(name, found, at_z)
        if found:
            key, lining = found[0]
            gap = lining.not_given
            if gap is None or gap.kind != "none":
                return self.thickness(lining, f"{name}.walls.{key}")
        roof = self._roof_wall(name, face)
        if roof is not None:
            return roof
        if found:
            raise NotGivenError(
                f"{name} has no {face} wall ({name}.walls.{found[0][0]} says none), and no roof "
                "over it springs from its floor there"
            )
        raise NotGivenError(
            f"{name}'s {face} wall's lining isn't given (a size measured over a Wall part names "
            "it: ends)"
        )

    def _roof_wall(self, name: str, face: str) -> Q | None:
        """The lining of the roof over a part that springs from its floor on a face (B0.11: the
        arch serves as the part's wall there), at its springing; found by what the roof is over
        and the face it springs from, its springing at the part's floor level. None where no roof
        does, or the part's floor isn't one level."""
        try:
            floor = self.floor_at(name, None, f"{name}'s floor")
        except NotGivenError, ValueError:
            return None
        found: list[tuple[str, Roof, Q]] = []
        for rname, roof in self.design.parts.items():
            if not isinstance(roof, Roof) or name not in named(roof.over):
                continue
            springings = [s for s in (roof.springings or {}).values() if s.face == face]
            for st in (roof.stations or {}).values():
                springings += [s for s in (st.springings or {}).values() if s.face == face]
            for s in springings:
                try:
                    level = self.coord(s.z, "z", f"{rname}'s springing on {face}")
                    lo, hi, _ = sub(level, floor).bounds()
                except NotGivenError:
                    continue
                if abs(lo) <= AT_FLOOR and abs(hi) <= AT_FLOOR:
                    found.append((rname, roof, level))
                    break
        if not found:
            return None
        if len(found) > 1:
            raise NotGivenError(
                f"which roof springs from {name}'s floor on its {face} isn't one: "
                + ", ".join(n for n, _, _ in found)
            )
        rname, roof, level = found[0]
        if roof.lining is not None:
            return self.thickness(roof.lining, f"{rname}.lining")
        if roof.linings:
            key, lining = self._at_floor(rname, list(roof.linings.items()), level)[0]
            return self.thickness(lining, f"{rname}.linings.{key}")
        raise NotGivenError(f"{rname} springs from {name}'s floor, and its lining isn't given")

    def _at_floor(
        self, name: str, found: list[tuple[str, Lining]], at_z: Q | None = None
    ) -> list[tuple[str, Lining]]:
        floor = at_z
        if floor is None:
            try:
                floor = self.floor_at(name, None, f"{name}'s floor")
            except NotGivenError, ValueError:
                floor = None
        holding: list[tuple[str, Lining]] = []
        for key, lining in found:
            lo = -math.inf if lining.z_from is None else None
            hi = math.inf if lining.z_to is None else None
            try:
                if lo is None:
                    assert lining.z_from is not None
                    lo = self.coord(lining.z_from, "z", f"{name}.walls.{key}.z_from").bounds()[0]
                if hi is None:
                    assert lining.z_to is not None
                    hi = self.coord(lining.z_to, "z", f"{name}.walls.{key}.z_to").bounds()[1]
            except NotGivenError:
                continue
            if floor is None:
                continue
            f0, f1, _ = floor.bounds()
            if lo <= f0 + 1e-9 and f1 < hi:
                holding.append((key, lining))
        if len(holding) != 1:
            raise NotGivenError(
                f"which of {name}'s linings stands at its floor isn't given "
                f"({', '.join(k for k, _ in found)})"
            )
        return holding

    # ---- sizes and faces ----------------------------------------------------------------------

    def size(self, name: str, fieldname: str, axis: Axis) -> Q:
        """A part's inside size, its value's ``faces`` or ``ends`` applied (``inside``)."""
        part = self.design.parts[name]
        v = getattr(part, fieldname)
        where = f"{name}.{fieldname}"
        if v is None:
            raise NotGivenError(f"{where} isn't given")
        return self.inside(name, v, where, axis, round_=fieldname == "diameter")

    def inside(
        self,
        name: str,
        v: Valued[Any],
        where: str,
        axis: Axis,
        of: Valued[Any] | None = None,
        *,
        round_: bool = False,
    ) -> Q:
        """A size of a part (its own, a station's width, a varying width's value at a station) as
        its inside: levelled (a length along a single sloping stretch of its floor, its level run
        under the slope), and its ``ends`` or its ``faces`` (or, where it says neither, those of
        ``of``, the value it is a station of) applied by what stands at each end: outside less both
        walls, between centres less half of each, not stated the band between the inside and the
        outside; each end as it is named (B0.11, ``end``)."""
        if self.copied(v, where):
            return self.value(v, where)  # its value's inside, worked out there (A2)
        one = self.reading(v, where)
        floor = getattr(self.design.parts[name], "floor", None)
        if (
            one.measured == "along-floor"
            and axis == "x"
            and floor is not None
            and len(floor.stretches) == 1
        ):
            ((key, s),) = floor.stretches.items()
            z0 = self.coord(s.z, "z", f"{name}.floor.stretches.{key}.z")
            z1 = self.coord(s.z_end, "z", f"{name}.floor.stretches.{key}.z_end")
            along, fall = self.value(v, where), sub(z1, z0)
            q = sqrt(sub(mul(along, along), mul(fall, fall)))  # its level run under its slope
        else:
            q = self.level(v, self.value(v, where), axis, where)
        faces, ends = one.faces, one.ends
        if faces is None and ends is None and of is not None:
            other = self.reading(of, where)
            faces, ends = other.faces, other.ends
        if ends is not None:
            return self._ends(name, q, ends, where, axis, round_)
        return self._inside(name, q, faces, where, axis, round_)

    def _inside(
        self, name: str, q: Q, faces: str | None, where: str, axis: Axis, round_: bool
    ) -> Q:
        if faces is None or faces in ("inside", "clear"):
            return q
        near, far = end_faces(axis)
        if round_:
            near = far = "wall"
        match faces:
            case "outside":
                return sub(q, add(self.wall(name, near), self.wall(name, far)))
            case "inner-to-outer":
                return sub(q, self.wall(name, far))
            case "outer-to-inner":
                return sub(q, self.wall(name, near))
            case "centres":
                two = const(Q_(2.0, ""))
                return sub(q, div(add(self.wall(name, near), self.wall(name, far)), two))
            case "not-stated":
                walls = add(self.wall(name, near), self.wall(name, far))
                return sub(q, mul(choice(f"faces:{where}"), walls))
            case _:
                raise ValueError(f"{where} runs between {faces}, which isn't a part's size")

    def _ends(
        self, name: str, q: Q, ends: dict[str, str], where: str, axis: Axis, round_: bool
    ) -> Q:
        """A size named end to end (B0.11): less what lies between each end and the part's inner
        face there, each end as it is named; an end not named is its inner face."""
        if round_:
            raise ValueError(f"{where}: a round size has no named ends (its ends are its one wall)")
        near, far = end_faces(axis)
        if stray := sorted(set(ends) - {near, far}):
            raise ValueError(
                f"{where}.ends names {', '.join(stray)}: a size along {axis} ends at its {near} "
                f"and its {far}"
            )
        for face in (near, far):
            q = sub(q, self.end(name, face, ends.get(face, "inner"), f"{where}.ends.{face}"))
        return q

    def end(self, name: str, face: str, end: str, where: str) -> Q:
        """What lies between one named end of a part's size and its inner face there (B0.11):
        nothing at its inner face, an open end or a step of the floor; its own wall at its outer
        face (or the lining of a roof springing from its floor there), half of it at the wall's
        centre, the band between none and all of it where not stated; a named Wall part's
        thickness at that wall's far face. Never found by searching positions."""
        match end:
            case "inner" | "open" | "step":
                return const(Q_(0.0, "inch"))
            case "outer":
                return self.wall(name, face)
            case "centre":
                return mul(self.wall(name, face), const(Q_(0.5, "")))
            case "not-stated":
                return mul(choice(f"ends:{where}"), self.wall(name, face))
            case _:
                wall = self.design.parts.get(end)
                if not isinstance(wall, Wall):
                    raise ValueError(
                        f"{where} names {end!r}, which isn't a Wall part (an end is inner, outer, "
                        "centre, open, step, not-stated or a Wall part standing there)"
                    )
                return self.thickness(wall.lining, f"{end}.lining")

    def _size_in(self, name: str, axis: Axis) -> Q:
        """A box-like part's inside size along x or along y."""
        part = self.design.parts[name]
        if isinstance(part, Chamber):
            return self.size(name, "length", "x") if axis == "x" else self.size(name, "width", "y")
        assert isinstance(part, Firebox)
        run = self.reading(part.axis, f"{name}.axis").value  # an open conflict: each (R5-10)
        if run is None:
            raise NotGivenError(f"{name}'s axis isn't given, so its faces aren't")
        if part.bearing is not None:
            raise ValueError(f"{name} is turned by its bearing: its faces aren't the frame's")
        if run == "none":
            return self.size(name, "diameter", axis)
        along = (run == "along") == (axis == "x")
        return self.size(name, "length" if along else "width", axis)

    # ---- a plan that changes along the run (c1-3) ---------------------------------------------

    def plan_changes(self, name: str) -> str | None:
        """What changes a part's plan width along the run, in words (its stations, or its width
        varying along x or the slope, B0.2); None where its one width runs all along."""
        part = self.design.parts.get(name)
        if isinstance(part, Chamber) and part.stations:
            return f"{name}'s stations"
        if isinstance(part, Chamber) and part.outline is not None:
            return f"{name}'s outline"
        v = self._plan_width(name)
        ways = [] if v is None else v.every()  # an open conflict's: any reading's
        varies = next((x.varies for x in ways if x.varies is not None), None)
        if varies is not None and varies.along in ("x", "slope"):
            return f"{name}.width, varying along {varies.along}"
        return None

    def _plan_width(self, name: str) -> Sourced[Any] | None:
        """The field that is a part's plan width across y: a rectangle's, or a firebox's that
        runs along x."""
        part = self.design.parts.get(name)
        if (
            isinstance(part, Chamber)
            and self.reading(part.plan, f"{name}.plan").value == "rectangle"
        ):
            return part.width
        if (
            isinstance(part, Firebox)
            and self.reading(part.axis, f"{name}.axis").value == "along"
            and part.bearing is None
        ):
            return part.width
        return None

    def plan(self, name: str) -> list[PlanStation] | None:
        """The places along the run where a part's plan width is given (c1-3), in x order: a
        chamber's stations, or a width varying along x (or the slope's run, B0.2); each width
        its inside, the part's walls applied to its faces as to its own size. None where its one
        width runs all along; a station not given leaves the plan there not given."""
        if self.plan_changes(name) is None:
            return None
        part = self.design.parts[name]
        if isinstance(part, Chamber) and part.outline is not None:
            return None  # an outline's plan isn't stations (``outline.plan_side``)
        out: list[PlanStation] = []
        if isinstance(part, Chamber) and part.stations:
            for key, st in part.stations.items():
                where = f"{name}.stations.{key}"
                curve = "straight" if st.curve is None else self.reading(st.curve, where).value
                centre = st.y_centre
                radius = None
                if curve != "straight" and st.radius is not None:
                    with contextlib.suppress(NotGivenError):  # the arc's run alone not given
                        radius = self.value(st.radius, f"{where}.radius")
                out.append(
                    PlanStation(
                        self.coord(st.x, "x", f"{where}.x"),
                        self.inside(name, st.width, f"{where}.width", "y"),
                        None if centre is None else self.coord(centre, "y", f"{where}.y_centre"),
                        where,
                        curve,
                        radius,
                    )
                )
        else:
            v = self._plan_width(name)
            assert v is not None
            one = self.reading(v, f"{name}.width")
            varies = one.varies
            assert varies is not None
            runs = "stepped" if varies.between == "stepped" else "straight"
            for key, st in varies.stations.items():
                where = f"{name}.width.varies.stations.{key}"
                assert st.at is not None
                out.append(
                    PlanStation(
                        self.coord(st.at, "x", f"{where}.at"),
                        self.inside(name, st.value, f"{where}.value", "y", one),
                        None,
                        where,
                        runs,
                    )
                )
        out.sort(key=lambda s: _middle(s.x))
        return out

    def side(self, name: str, face: str, x: Q) -> Q:
        """A part's left or right face at a place along the run (c1-3): its centre line plus or
        less half its plan's width there, straight between its stations (or stepped, as a
        varying width says), the nearest station's before the first and after the last; its one
        width all along where its plan doesn't change. A place whose band reaches over a station
        takes the band over the pieces it reaches."""
        part = self.design.parts.get(name)
        if isinstance(part, Chamber) and part.outline is not None:
            return outline.plan_side(self, name, face, x)
        stations = self.plan(name)
        if stations is None:
            return self.face(name, face)
        if any(s.y_centre is None for s in stations):
            middle = self._y_centre(name, getattr(self.design.parts[name], "y_centre", None))
            stations = [
                s if s.y_centre is not None else replace(s, y_centre=middle) for s in stations
            ]
        pieces = self._pieces(name, stations, x)
        width = _hull([w for w, _ in pieces], f"plan:{name}@{id(x)}")
        centre = _hull([c for _, c in pieces], f"centre:{name}@{id(x)}")
        half = mul(width, const(Q_(0.5, "")))
        return add(centre, half) if face == "left" else sub(centre, half)

    def _pieces(self, name: str, stations: list[PlanStation], x: Q) -> list[tuple[Q, Q]]:
        """The plan's width and centre line at ``x``, for each piece of the run its band reaches
        (one, for a place that is a point)."""
        xlo, xhi, _ = x.bounds()
        point = xlo == xhi
        first, last = stations[0], stations[-1]
        out: list[tuple[Q, Q]] = []
        if xlo < first.x.bounds()[1] - EPS:
            out.append((first.width, first.centre))
        for a, b in itertools.pairwise(stations):
            if point and out:
                return out
            if xhi >= a.x.bounds()[0] - EPS and xlo <= b.x.bounds()[1] + EPS:
                out.append(self._between(a, b, x))
        if (xhi > last.x.bounds()[0] + EPS or len(stations) == 1) and not (point and out):
            out.append((last.width, last.centre))
        if not out:  # pragma: no cover - the pieces cover the whole run
            raise NotGivenError(f"{name}'s plan at that place isn't given")
        return out

    def _between(self, a: PlanStation, b: PlanStation, x: Q) -> tuple[Q, Q]:
        """The width and the centre line at ``x`` between two stations, as the first says the
        side runs on to the next."""
        if a.runs == "stepped":
            return a.width, a.centre
        if a.runs in ("convex", "concave") and a.radius is not None:  # c1-13: on an arc
            return outline.between_stations(
                (a.x, a.width, a.centre), (b.x, b.width, b.centre), a.radius, a.runs == "convex", x
            )
        if a.runs != "straight":
            raise NotGivenError(
                f"{a.where}: the side runs on to the next station "
                + ("as not given" if a.runs is None else f"on a {a.runs} arc, its radius not given")
                + ", so the faces between them aren't worked out"
            )
        run = sub(b.x, a.x)
        lo, hi, _ = run.bounds()
        if lo <= EPS and hi >= -EPS:
            raise NotGivenError(
                f"{a.where} and {b.where} stand at one place: the plan steps there, so read the "
                "side off one of them"
            )
        t = div(sub(x, a.x), run)
        width = add(a.width, mul(sub(b.width, a.width), t))
        return width, add(a.centre, mul(sub(b.centre, a.centre), t))

    def plan_area(self, name: str) -> Q | None:
        """A part's plan area where its width changes along the run (c1-3): its stations' widths
        over its run from its front to its back, straight (or stepped) between them, the nearest
        station's before the first and after the last; None where its width runs all along."""
        part = self.design.parts.get(name)
        if isinstance(part, Chamber) and part.outline is not None:
            return outline.plan_area(self, name)[0]
        stations = self.plan(name)
        if stations is None:
            return None
        arcs = any(s.radius is not None for s in stations)
        if arcs and any(s.y_centre is None for s in stations):
            middle = self._y_centre(name, getattr(part, "y_centre", None))
            stations = [replace(s, y_centre=s.y_centre or middle) for s in stations]
        front, back = self.face(name, "front"), self.face(name, "back")
        first, last = stations[0], stations[-1]
        area = add(mul(first.width, sub(first.x, front)), mul(last.width, sub(back, last.x)))
        half = const(Q_(0.5, ""))
        for a, b in itertools.pairwise(stations):
            curved = a.runs in ("convex", "concave") and a.radius is not None
            if a.runs not in ("straight", "stepped") and not curved:
                raise NotGivenError(f"{a.where}: the side's run to the next station isn't given")
            mean = a.width if a.runs == "stepped" else mul(add(a.width, b.width), half)
            area = add(area, mul(mean, sub(b.x, a.x)))
            if curved:  # both sides' arcs add to the straight run's area, or take from it
                assert a.radius is not None
                bulge = outline.stations_bulge(
                    (a.x, a.width, a.centre), (b.x, b.width, b.centre), a.radius
                )
                area = add(area, bulge) if a.runs == "convex" else sub(area, bulge)
        return area

    def face(self, name: str, face: str) -> Q:
        """A part's face as a position in the frame, worked out from its place and size."""
        key = (name, face)
        cached = self._faces.get(key)
        if cached is not None:
            return self._out(cached)
        self._enter(f"face {name}.{face}", f"{name}'s {face}")
        try:
            q = self._face(name, face)
        finally:
            self._busy.pop()
        self._faces[key] = q
        return self._out(q)

    def _face(self, name: str, face: str) -> Q:
        part = self.design.parts[name]
        half = const(Q_(0.5, ""))
        axis = FACE_AXIS[face]
        if axis == "z":
            return self._z_face(name, face)
        plan = self.reading(part.plan, f"{name}.plan").value if isinstance(part, Chamber) else None
        if plan == "outline":
            return outline.plan_face(self, name, face)  # B0.4: its least or most x
        if plan == "polygon":
            return outline.polygon_face(self, name, face)  # c4-12: between flats and corners
        if isinstance(part, Chamber) and plan == "circle":
            assert part.diameter is not None
            assert part.x_centre is not None
            r = mul(self.size(name, "diameter", "x"), half)
            centre = (
                self.coord(part.x_centre, "x", f"{name}.x_centre")
                if axis == "x"
                else self._y_centre(name, part.y_centre)
            )
            return add(centre, r) if face in ("back", "left") else sub(centre, r)
        if isinstance(part, Chamber | Firebox):
            if axis == "x":
                if isinstance(part, Firebox) and part.x_centre is not None:
                    centre = self.coord(part.x_centre, "x", f"{name}.x_centre")
                    front = sub(centre, mul(self._size_in(name, "x"), half))
                else:
                    if part.x_from is None:
                        raise NotGivenError(f"{name}'s x_from isn't given")
                    front = self.coord(part.x_from, "x", f"{name}.x_from")
                return front if face == "front" else add(front, self._size_in(name, "x"))
            changes = self.plan_changes(name)
            if changes is not None:
                raise NotGivenError(
                    f"{name}'s {face} face changes along the run ({changes}): read it at a place "
                    "(at_x)"
                )
            middle = self._y_centre(name, part.y_centre)
            halfway = mul(self._size_in(name, "y"), half)
            return add(middle, halfway) if face == "left" else sub(middle, halfway)
        if isinstance(part, Wall):
            runs = self.reading(part.runs, f"{name}.runs").value
            at = part.x_face if runs == "across" else part.y_face
            near, far = ("front", "back") if runs == "across" else ("right", "left")
            if face in (near, far):
                assert at is not None
                low = self.coord(
                    at, FACE_AXIS[near], f"{name}.{'x' if runs == 'across' else 'y'}_face"
                )
                return (
                    low if face == near else add(low, self.thickness(part.lining, f"{name}.lining"))
                )
            ends = {
                "front": part.x_from,
                "back": part.x_to,
                "right": part.y_from,
                "left": part.y_to,
            }
            end = ends[face]
            if end is None:
                raise NotGivenError(f"{name}'s {face} end isn't given")
            return self.coord(end, axis, f"{name}.{face}")
        if isinstance(part, Flue):
            if axis == "x" and part.x_from is not None:
                start = self.coord(part.x_from, "x", f"{name}.x_from")
                if face == "front":
                    return start
                if part.x_to is not None:
                    return self.coord(part.x_to, "x", f"{name}.x_to")
                if part.length is not None:
                    return add(start, self.value(part.length, f"{name}.length"))
            centre = part.x_centre if axis == "x" else part.y_centre
            size = part.diameter or (part.depth if axis == "x" else part.width)
            if centre is None or size is None:
                raise NotGivenError(f"{name}'s {face} isn't given")
            mid = self.coord(centre, axis, f"{name}.{axis}_centre")
            h = mul(self.value(size, f"{name} size"), half)
            return add(mid, h) if face in ("back", "left") else sub(mid, h)
        if isinstance(part, BagWall):
            return fitting.bag_wall_face(self, name, face)  # c2-31: its faces and its extent
        raise NotGivenError(
            f"{name} is a {part.kind}: its {face} isn't worked out (place things by its centre)"
        )

    def _y_centre(self, name: str, y: Offset | None) -> Q:
        if y is None:
            raise NotGivenError(f"{name}'s y_centre isn't given")
        return self.coord(y, "y", f"{name}.y_centre")

    def _z_face(self, name: str, face: str) -> Q:
        part = self.design.parts[name]
        if face == "floor":
            return self.floor_at(name, None, name)
        fields: dict[tuple[type, str], str] = {
            (Wall, "top"): "z_top",
            (Wall, "foot"): "z_foot",
            (Chimney, "top"): "z_top",
            (Chimney, "foot"): "z_foot",
            (Flue, "top"): "z_top",
            (BagWall, "foot"): "z_foot",
            (Chamber, "top"): "z_top",
            (Roof, "crown"): "z_crown",
        }
        for (kind, f), attr in fields.items():
            if isinstance(part, kind) and face == f:
                o = getattr(part, attr)
                if o is None:
                    break
                return self.coord(o, "z", f"{name}.{attr}")
        if isinstance(part, BagWall) and face == "top":
            if part.z_top is not None:
                return self.coord(part.z_top, "z", f"{name}.z_top")
            if part.z_foot is not None and part.height is not None:
                foot = self.coord(part.z_foot, "z", f"{name}.z_foot")
                return add(foot, self.value(part.height, f"{name}.height"))
        if isinstance(part, Chimney) and face == "top" and part.z_foot is not None and part.height:
            foot = self.coord(part.z_foot, "z", f"{name}.z_foot")
            return add(foot, self.value(part.height, f"{name}.height"))
        if isinstance(part, Firebox) and face == "top":
            return self.firebox_top(name)
        if isinstance(part, Roof) and face == "crown" and part.profile and part.profile.outline:
            # B0.4: the section's outline gives the crown where the roof doesn't say it
            return outline.section_crown(self, part.profile.outline, f"{name}.profile.outline")
        if isinstance(part, Roof) and face == "crown" and part.rise is not None and part.springings:
            return self._crown_by_rise(name, part)
        raise NotGivenError(f"{name}'s {face} isn't given")

    def _crown_by_rise(self, name: str, roof: Roof) -> Q:
        """A roof's crown worked from its springing and its rise (r3-14): the rise over the
        springing it is measured from (``rise_from``), or over the one level its springings
        share; where they differ and none is named, not given."""
        springs = roof.springings or {}
        keys = [roof.rise_from] if roof.rise_from is not None else list(springs)
        levels = [self.coord(springs[k].z, "z", f"{name}.springings.{k}.z") for k in keys]
        if any(apart(x, levels[0]) > EPS for x in levels[1:]):  # at the joint corners
            raise NotGivenError(
                f"{name}'s springings differ in level: give its z_crown, or the springing its "
                "rise is from (rise_from)"
            )
        assert roof.rise is not None
        return add(levels[0], self.value(roof.rise, f"{name}.rise"))

    # ---- a firebox's top, a floor's underside (c2-41, c4-21, c2-43) ---------------------------

    def firebox_top(self, name: str) -> Q:
        """A firebox's top, its roof's one inside top by form (c2-41): ``z`` for a flat roof;
        ``z_crown`` for an arched one (corbel, roman, dome, vault), or its springing and rise;
        the floor's underside over it for a firebox under the floor (at its crown, under an
        arched or domed floor); the crown of the chamber's roof over a firebox inside it. A
        sloped roof's top isn't one level, and an open box has none."""
        part = self.design.parts[name]
        assert isinstance(part, Firebox)
        roof = part.roof
        if roof is None:
            raise NotGivenError(f"{name}'s roof isn't given")
        where = f"{name}.roof"
        form = self.reading(roof.form, f"{where}.form").value
        if form == "flat":
            if roof.z is None:
                raise NotGivenError(f"{where}.z isn't given")
            return self.coord(roof.z, "z", f"{where}.z")
        if form in ARCHED:
            if roof.z_crown is not None:
                return self.coord(roof.z_crown, "z", f"{where}.z_crown")
            levels = [
                self.coord(s.z, "z", f"{where}.springings.{k}.z")
                for k, s in (roof.springings or {}).items()
            ]
            if not levels or roof.rise is None:
                raise NotGivenError(f"{where}.z_crown isn't given (nor its springing and rise)")
            if any(max(map(abs, sub(x, levels[0]).bounds()[:2])) > EPS for x in levels[1:]):
                raise NotGivenError(f"{where}'s springings differ in level: give its z_crown")
            return add(levels[0], self.value(roof.rise, f"{where}.rise"))
        if form == "chamber-floor":
            return self.underside(self.floor_over(name))
        if form == "chamber-roof":
            if roof.under is None:
                raise NotGivenError(f"{where}.under isn't given: which roof is over it")
            return self.face(roof.under, "crown")
        if form == "sloped":
            raise NotGivenError(f"{name}'s roof slopes: its top isn't one level (z_front, z_back)")
        if form == "open":
            raise NotGivenError(f"{name} is open: it has no roof's top")
        raise NotGivenError(f"{where}.form isn't given")

    def floor_over(self, name: str) -> str:
        """The chamber whose floor is a firebox's roof: the one it fires whose floor names it
        below (c2-28), else the first it fires."""
        part = self.design.parts[name]
        assert isinstance(part, Firebox)
        fires = named(part.fires)
        for c in fires:
            chamber = self.design.parts.get(c)
            if isinstance(chamber, Chamber) and name in chamber.floor.below_parts():
                return c
        if not fires:
            raise NotGivenError(f"which chamber {name} fires isn't given, so its floor isn't")
        return fires[0]

    def floor_thickness(self, name: str, at: str = "") -> Q:
        """A floor's thickness: its lining's total, or its layers' sum (one field, c2-10). Where
        it varies (from crown to edge, B0.2), one number for a place (``at``: its crown, its
        edge) isn't worked out here: not given, said."""
        part = self.design.parts[name]
        floor = part.floor if isinstance(part, Chamber | Firebox) else None
        if floor is None:
            raise NotGivenError(f"{name}'s floor isn't given")
        if floor.lining is None:
            raise NotGivenError(f"{name}.floor's lining isn't given")
        if at and _varies(floor.lining):
            raise NotGivenError(
                f"{name}.floor's thickness varies, so its thickness at its {at} isn't one number "
                "here: give the surface's own level there"
            )
        return self.thickness(floor.lining, f"{name}.floor.lining")

    def underside(self, name: str) -> Q:
        """A chamber's floor's underside at its highest: a flat floor's level at its walls less
        its thickness; an arched or domed floor's crown, as its profile describes it (its top's
        crown less its thickness, or its underside's own)."""
        part = self.design.parts[name]
        if not isinstance(part, Chamber):
            raise NotGivenError(f"{name} has no floor over a firebox")
        floor = part.floor
        where = f"{name}.floor"
        surface = (
            None if floor.surface is None else self.reading(floor.surface, f"{where}.surface").value
        )
        if surface not in ("domed", "arched"):
            return sub(self.floor_at(name, None, where), self.floor_thickness(name, "walls"))
        face = None if floor.face is None else self.reading(floor.face, f"{where}.face").value
        if face is None:
            raise NotGivenError(
                f"{where} is {surface}, and which surface its profile describes (face) isn't "
                "given, so its underside's crown isn't"
            )
        crown = self.floor_crown(name)
        if face == "underside":
            return crown
        return sub(crown, self.floor_thickness(name, "crown"))

    def floor_crown(self, name: str) -> Q:
        """A domed or arched floor's crown, the surface its profile describes at its highest: its
        z_crown, or its rise over its springing (c2-9)."""
        part = self.design.parts[name]
        assert isinstance(part, Chamber)
        floor, where = part.floor, f"{name}.floor"
        if floor.z_crown is not None:
            return self.coord(floor.z_crown, "z", f"{where}.z_crown")
        if floor.rise is None:
            raise NotGivenError(f"{where}'s crown isn't given (z_crown, or its rise)")
        return add(self.springing(name), self.value(floor.rise, f"{where}.rise"))

    def springing(self, name: str) -> Q:
        """Where a domed or arched floor's profile springs (c2-9): its z_springing; else the
        surface it describes at the walls, its top the floor's level there, its underside that
        less its thickness at its edge."""
        part = self.design.parts[name]
        assert isinstance(part, Chamber)
        floor = part.floor
        if floor.z_springing is not None:
            return self.coord(floor.z_springing, "z", f"{name}.floor.z_springing")
        level = self.floor_at(name, None, f"{name}.floor")
        face = None if floor.face is None else self.reading(floor.face, f"{name}.floor.face").value
        if face == "underside":
            return sub(level, self.floor_thickness(name, "edge"))
        return level

    def floor_at(self, name: str, at_x: Offset | None, where: str) -> Q:
        """A part's floor level: one level, or the stretch's level at ``at_x``, straight between
        its start and its end."""
        part = self.design.parts[name]
        if isinstance(part, Firebox) and part.z_floor is not None:
            return self.coord(part.z_floor, "z", f"{name}.z_floor")
        if isinstance(part, Flue) and part.z_floor is not None:
            return self.coord(part.z_floor, "z", f"{name}.z_floor")
        floor = part.floor if isinstance(part, Chamber | Firebox) else None
        if floor is None:
            raise NotGivenError(f"{name}'s floor isn't given")
        stretches = list(floor.stretches.items())
        if at_x is None:
            levels = {_level(s.z) for _, s in stretches} | {_level(s.z_end) for _, s in stretches}
            if len(levels) == 1:
                key, s = stretches[0]
                return self.coord(s.z, "z", f"{name}.floor.stretches.{key}.z")
            raise NotGivenError(
                f"{where} is read off {name}'s floor, which isn't one level: say where (at_x)"
            )
        x = self.coord(at_x, "x", f"{where}.at_x")
        xlo, xhi, _ = x.bounds()
        found: list[tuple[str, Stretch, Q, Q]] = []
        for key, s in stretches:
            x0, x1 = self.stretch_ends(name, key, s)
            lo, _, _ = x0.bounds()
            _, hi, _ = x1.bounds()
            if lo - 1e-9 <= xlo and xhi <= hi + 1e-9:
                found.append((key, s, x0, x1))
        if not found:
            raise NotGivenError(f"{where}.at_x doesn't lie on one of {name}'s floor's stretches")
        if len(found) > 1:
            raise ValueError(
                f"{where}.at_x lies where {name}'s floor steps: read it off one stretch's end"
            )
        key, s, x0, x1 = found[0]
        z0 = self.coord(s.z, "z", f"{name}.floor.stretches.{key}.z")
        if _level(s.z) == _level(s.z_end):
            return z0
        z1 = self.coord(s.z_end, "z", f"{name}.floor.stretches.{key}.z_end")
        t = div(sub(x, x0), sub(x1, x0))
        return add(z0, mul(sub(z1, z0), t))

    def stretch_ends(self, name: str, key: str, s: Stretch) -> tuple[Q, Q]:
        where = f"{name}.floor.stretches.{key}"
        x0 = (
            self.face(name, "front")
            if s.x_from is None
            else self.coord(s.x_from, "x", f"{where}.x_from")
        )
        x1 = self.face(name, "back") if s.x_to is None else self.coord(s.x_to, "x", f"{where}.x_to")
        return x0, x1

    def opening_foot(self, name: str) -> Q:
        """An opening's foot in z, its z_point applied: a foot as is, a centre less half its
        height, a head less its height; not stated, the band between."""
        o = self.design.parts[name]
        assert isinstance(o, Opening)
        if o.z is None:
            raise NotGivenError(f"{name}'s height isn't given")
        z = self.coord(o.z, "z", f"{name}.z")
        point = None if o.z_point is None else self.reading(o.z_point, f"{name}.z_point").value
        by = o.z.by
        if isinstance(by, Sourced) and by.readings is not None:
            taken = self.reading(by, f"{name}.z.by")
            if isinstance(taken, Reading) and taken.point is not None:
                point = taken.point
        if point == "foot":
            return z
        if point is None:
            raise NotGivenError(f"{name}'s z_point isn't given")
        h = self.opening_height(name)
        match point:
            case "centre":
                return sub(z, mul(h, const(Q_(0.5, ""))))
            case "head":
                return sub(z, h)
            case _:
                return sub(z, mul(choice(f"z_point:{name}"), h))

    def pitch(
        self,
        name: str,
        v: Valued[Any],
        axis: Axis | None,
        where: str,
        holder: BaseModel | None = None,
    ) -> Q:
        """A pattern's spacing centre to centre (c3-1, A2): as written where it runs between
        centres; a clear gap plus the members' size along the pattern (``axis``; None, round a
        ring); not stated, the band between. Measured along the slope, it is levelled. The
        members are the part's, or those of the repeated thing in it that holds the pattern
        (``holder``: a floor's supports, a chimney's section, B0.3)."""
        q = self.value(v, where)
        if self.copied(v, where):
            return q  # its value's centres, worked out there (A2)
        if axis is not None:
            q = self.level(v, q, axis, where)
        faces = self.reading(v, where).faces
        if faces is None or faces == "centres":
            return q
        size = self.member_size(name, axis, where, holder)
        if faces == "clear":
            return add(q, size)
        if faces == "not-stated":
            return add(q, mul(choice(f"faces:{where}"), size))
        raise ValueError(f"{where} runs between {faces}, which isn't a pitch's")  # pragma: no cover

    def gap(
        self,
        name: str,
        v: Valued[Any],
        axis: Axis | None,
        where: str,
        holder: BaseModel | None = None,
    ) -> Q:
        """The clear gap between a pattern's members (a grate's bars', A2): as written where it
        is clear; between centres, less the members' size along the pattern; not stated, the band
        between. Measured along the slope, it is levelled."""
        q = self.value(v, where)
        if self.copied(v, where):
            return q  # its value's clear gap, worked out there (A2)
        if axis is not None:
            q = self.level(v, q, axis, where)
        faces = self.reading(v, where).faces
        if faces is None or faces == "clear":
            return q
        size = self.member_size(name, axis, where, holder)
        if faces == "centres":
            return sub(q, size)
        return sub(q, mul(choice(f"faces:{where}"), size))  # not stated

    def member_size(
        self, name: str, axis: Axis | None, where: str, holder: BaseModel | None = None
    ) -> Q:
        """A pattern's member's size along the pattern: a round one's diameter; in a plumb wall
        its width level along the wall (its height up it); in a floor or a roof, in plan, its
        length along x and its width across y; round a ring, its width round it. A floor's
        supports' size along their row is each one's width; a flue's or a chimney section's, its
        depth along x and its width across y; a grate's bars', a bar's width; an oil drip's plates',
        a plate's length along their line."""
        part: BaseModel = self.design.parts[name] if holder is None else holder
        if isinstance(part, Supports | ChimneySection | Flue | Bars | OilDrip):
            if isinstance(part, Supports | Bars):
                size = part.width
            elif isinstance(part, OilDrip):
                size = part.plate_length
            elif part.diameter is not None:
                size = part.diameter
            else:
                size = second_size(part, "depth") if axis == "x" else part.width
            if size is None:
                raise NotGivenError(f"{where}: its members' size along the pattern isn't given")
            return self.value(size, f"{where} (the members' size)")
        if not isinstance(part, Opening):
            raise NotGivenError(
                f"{where}: {name}'s members' size along the pattern isn't worked out"
            )
        if part.diameter is not None:
            return self.value(part.diameter, f"{name}.diameter")
        plan = part.on in ("floor", "crown", "surface", "top", "grate", "foot")
        if axis == "z":
            field = "height"
        elif axis is None or not plan:
            field = "width"
        else:
            field = "length" if axis == "x" else "width"
        size = second_size(part, field) if field in ("height", "length") else getattr(part, field)
        if size is None:
            raise NotGivenError(
                f"{where}: {name}.{field}, its members' size along the pattern, isn't given"
            )
        return self.value(size, f"{name}.{field}")

    def opening_height(self, name: str) -> Q:
        o = self.design.parts[name]
        assert isinstance(o, Opening)
        h = o.diameter if o.diameter is not None else second_size(o, "height")
        if h is None:
            raise NotGivenError(f"{name}'s height isn't given")
        return self.value(h, f"{name}.{'diameter' if o.diameter is not None else 'height'}")

    # ---- paths ------------------------------------------------------------------------------

    def path(self, path: str) -> Q:
        """The value or position at a path (``walk.py``'s one syntax). A path to a length field
        means its resolved meaning (A2), by the rule its type declares (``resolved``): its
        qualifiers applied, a band where one is not stated, not given where one can't be applied.
        ``.written`` after it reads the number as written."""
        if path.endswith(".written"):
            obj, _, _ = self.find(path.removesuffix(".written"))
            if not isinstance(obj, Valued):
                raise ValueError(f"{path!r}: .written reads a value as it is written")
            return self.value(obj, path)
        obj, trail, fieldname = self.locate(path)
        if isinstance(obj, Q):
            return self._out(obj)
        if isinstance(obj, Valued):
            if not trail:
                return self.value(obj, path)
            return self._out(self.resolved(path, obj, trail, fieldname))
        if isinstance(obj, Constant):
            return self.constant(obj, path)
        if isinstance(obj, Offset):
            return self.coord(obj, axis_of(fieldname, trail[-1][0] if trail else None), path)
        raise ValueError(f"{path!r} isn't a value or a position")

    # ---- a length's resolved meaning, by its type (A2) --------------------------------------

    def resolved(
        self, path: str, v: Valued[Any], trail: list[tuple[BaseModel, str]], fieldname: str
    ) -> Q:
        """A value's resolved meaning by the kind of length its field's type declares
        (``values.Takes``): each kind's rule is ``_resolve_<kind>``, and the way it runs is its
        type's too (``values.Runs``). A field of no length kind is its value. ``trail``: the models
        the path runs through, each with the field it takes from it (``locate``)."""
        info = type(trail[-1][0]).model_fields.get(fieldname)
        kind = field_type(info) if info is not None else None
        takes = takes_of(kind)
        if takes is None:
            return self.value(v, path)
        rule: Callable[..., Q] = getattr(self, f"_resolve_{takes.kind}")
        head = path_tokens(path.partition("#")[0])[0]
        part = head if isinstance(head, str) and head in self.design.parts else None
        return rule(part, v, trail, runs_of(kind), path)

    def _as_written(self, v: Valued[Any], where: str, why: str) -> Q:
        """A length whose rule needs what isn't given (which way it runs, its host): its value
        where it carries no qualifier that needs it; else not given, saying why."""
        one = self.reading(v, where)
        needs = [x for x in (one.faces, one.measured) if x not in (None, "inside", "level")]
        needs += ["its ends"] if one.ends is not None else []
        if not needs or self.copied(v, where):
            return self.value(v, where)
        raise NotGivenError(f"{where}: {why}, so {', '.join(map(str, needs))} can't be applied")

    def _resolve_size(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """A part's size (its own, a station's width, a firebox's width at an end): its inside by
        the part's walls along the way it runs, levelled, its ends or faces applied."""
        round_ = runs is not None and runs.way == "round"
        axis: Axis | None = "x" if round_ else size_axis(self.design, part or "", runs)
        if part is None or axis is None:
            return self._as_written(v, where, "which way it runs isn't given")
        return self.inside(part, v, where, axis, round_=round_)

    def _resolve_within(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """A size laid between its host's walls (a grate's, an ash pit's: its firebox; a roof
        station's span: the one part the roof is over): its inside by the host's walls along the
        way it runs, levelled by the host's sloping stretch."""
        host = part
        roof = self.design.parts.get(part or "")
        if isinstance(roof, Roof):
            over = named(roof.over)
            host = over[0] if len(over) == 1 else None
        axis = size_axis(self.design, part or "", runs)
        if host is None or axis is None:
            return self._as_written(v, where, "its host or which way it runs isn't given")
        return self.inside(host, v, where, axis)

    def _resolve_section(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """A flue's or a chimney section's size: its inside, less the part's walls at its level
        (the section's own, where it gives one), on the two faces it runs between by the way its
        type says it runs (a width across y its right and left, a depth along x its front and
        back); a round one's, or a flue's, its one wall."""
        if part is None:
            return self.value(v, where)
        at_z = None
        z = getattr(trail[-1][0], "z", None)
        if isinstance(z, Offset):
            with contextlib.suppress(NotGivenError):
                at_z = self.coord(z, "z", f"{where}'s level")
        axis = size_axis(self.design, part, runs)
        sides = None if axis is None else end_faces(axis)
        return self.section(part, v, where, at_z, sides)

    def _resolve_opening(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """An opening's clear size: as written (an opening has no walls of its own)."""
        return self.value(v, where)

    def _holder(
        self, part: str | None, trail: list[tuple[BaseModel, str]], runs: Runs | None
    ) -> tuple[BaseModel, Axis | None]:
        """A spacing's members' holder (the model holding the pattern it is a pattern's, else the
        model that holds it: a grate's bars, an oil drip) and the axis it runs along."""
        model = trail[-1][0]
        holder = model
        if len(trail) >= 2 and getattr(trail[-2][0], "pattern", None) is model:
            holder = trail[-2][0]
        return holder, size_axis(self.design, part or "", runs, model)

    def _resolve_pitch(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """A pattern's spacing: centre to centre (a clear gap plus the members' size), levelled
        along the way it runs; round a ring, a chord converted to its arc on the ring's radius."""
        holder, axis = self._holder(part, trail, runs)
        q = self.pitch(part or "", v, axis, where, holder)
        ring = trail[-1][0]
        chord = not self.copied(v, where) and self.reading(v, where).measured == "chord"
        if isinstance(ring, Ring) and chord:
            r = self.value(ring.radius, f"{where} (the ring's radius)")
            two, one = const(Q_(2.0, "")), const(Q_(1.0, ""))
            half = div(q, mul(two, r))  # sin of half the angle between centres
            angle = atan(div(half, sqrt(sub(one, mul(half, half)))))
            q = mul(mul(two, r), div(angle, const(Q_(1.0, "radian"))))
        return q

    def _resolve_gap(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """The clear gap between a pattern's members: as written where clear, centres less the
        members' size along it, levelled along the way it runs."""
        holder, axis = self._holder(part, trail, runs)
        return self.gap(part or "", v, axis, where, holder)

    def _resolve_distance(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """A position's distance (its axis the position's) or a flue's length (its axis the
        flue's): levelled where it is measured along the slope."""
        model = trail[-1][0]
        axis: Axis | None = None
        if isinstance(model, Offset):
            holder, field = trail[-2] if len(trail) >= 2 else (None, "")
            with contextlib.suppress(ValueError):  # a position that doesn't say its axis
                axis = axis_of(field, holder)
        else:
            axis = size_axis(self.design, part or "", runs, model)
        if axis is None:
            return self._as_written(v, where, "which way it runs isn't given")
        return self.level(v, self.value(v, where), axis, where)

    def _resolve_height(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """A plumb height: as written."""
        return self.value(v, where)

    def _resolve_plain(
        self,
        part: str | None,
        v: Valued[Any],
        trail: list[tuple[BaseModel, str]],
        runs: Runs | None,
        where: str,
    ) -> Q:
        """A thickness, a radius, a bar's size: no qualifier, as written."""
        return self.value(v, where)

    def find(self, path: str) -> tuple[Any, BaseModel | None, str]:
        """What a path names: a model, a value, a position, or a face's or lining's ``Q``; the
        model that holds it and the field it sits in."""
        obj, trail, fieldname = self.locate(path)
        return obj, trail[-1][0] if trail else None, fieldname

    def locate(self, path: str) -> tuple[Any, list[tuple[BaseModel, str]], str]:
        """What a path names, with the models it runs through, each with the field it takes from
        it (the last holds what it names), and the field it sits in. A reading of a position is its
        distance's: the position is the model that holds it."""
        name, _, reading = path.partition("#")
        tokens = path_tokens(name)
        head = tokens[0]
        if not isinstance(head, str):
            raise ValueError(f"{path!r} starts with a list's index")
        d = self.design
        if head in d.parts and len(tokens) == 2 and tokens[1] in FACE_AXIS and not reading:
            face = str(tokens[1])
            if face == "floor":
                return self.floor_at(head, None, path), [], face
            return self.face(head, face), [], face
        if head in d.datums and len(tokens) == 1:
            if reading:  # the datum's place on the reading the path names (final-fixes 18)
                return self.datum_on(head, reading, path), [], head
            return self.datum(head), [], head
        obj: Any
        if head in d.parts:
            obj = d.parts[head]
        elif head in d.datums:
            obj = d.datums[head]
        elif head in type(d).model_fields and head not in ("parts", "datums"):
            obj = getattr(d, head)
        else:
            raise ValueError(f"{path!r}: no part, datum or field of the design is named {head!r}")
        trail: list[tuple[BaseModel, str]] = []
        fieldname = head
        for i, tok in enumerate(tokens[1:], start=1):
            if obj is None:
                raise NotGivenError(f"{path} is left out")
            last = i == len(tokens) - 1
            # a lining's total; a reading named is its total's own reading (final-fixes 18)
            if isinstance(obj, Lining) and tok == "thickness" and last and not reading:
                return self.thickness(obj, name), [], "thickness"
            if isinstance(tok, int):
                if not isinstance(obj, list) or not -len(obj) <= tok < len(obj):  # pyright: ignore[reportUnknownArgumentType]
                    raise ValueError(f"{path!r}: there is no item [{tok}] there")
                obj = obj[tok]  # pyright: ignore[reportUnknownVariableType]
            elif isinstance(obj, BaseModel):
                attr = field_named(obj, tok)
                if attr is None:
                    raise ValueError(f"{path!r}: {tok!r} isn't a field there")
                trail.append((obj, attr))
                obj, fieldname = getattr(obj, attr), attr
            elif isinstance(obj, dict) and tok in obj:
                obj = obj[tok]  # pyright: ignore[reportUnknownVariableType]
            else:
                raise ValueError(f"{path!r}: there is no {tok!r} there")
        if obj is None:
            raise NotGivenError(f"{path} is left out")
        if reading:
            if isinstance(obj, Offset) and obj.by is not None:
                trail.append((obj, "by"))  # a position's readings are its distance's
                obj, fieldname = obj.by, "by"
            if not isinstance(obj, Sourced) or obj.readings is None:
                raise ValueError(f"{path!r}: the value has no readings")
            found = next((r for r in obj.readings if r.id == reading), None)
            if found is None:
                raise ValueError(f"{path!r}: the value has no reading {reading!r}")
            obj = found
        return obj, trail, fieldname


def path_tokens(path: str) -> list[str | int]:
    """A path's names and list indices, in order."""
    out: list[str | int] = []
    for part in path.split("."):
        name, _, rest = part.partition("[")
        if not name:
            raise ValueError(f"{path!r} has an empty name")
        out.append(name)
        while rest:
            index, _, rest = rest.partition("]")
            try:
                out.append(int(index))
            except ValueError:
                raise ValueError(f"{path!r}: [{index}] isn't a list's index") from None
            rest = rest.removeprefix("[")
    return out


def field_named(model: BaseModel, token: str) -> str | None:
    """A model's field by its name or its alias ('from', 'in', 'is')."""
    fields = type(model).model_fields
    if token in fields:
        return token
    return next((name for name, f in fields.items() if f.alias == token), None)


def fits(q: Q, kind: Any) -> str | None:
    """Why a value's working-out doesn't fit its field's kind, or None."""
    check = dimension_of(kind)
    rep = q.rep
    if check is None:
        if kind is int or kind is float:
            if not rep.dimensionless or is_angle(rep):
                return f"a {kind_name(rep)}, not a number"
            if kind is int and not _whole(q):
                return "a number that isn't whole, where the field takes a count (floor, ceil)"
            return None
        return "a number, where the field takes words"
    dim, name = check
    if dim == "angle":
        return None if is_angle(rep) else f"a {kind_name(rep)}, not an angle"
    if dim in ("ratio", "share"):
        return (
            None if rep.dimensionless and not is_angle(rep) else f"a {kind_name(rep)}, not a {name}"
        )
    return None if rep.check(dim) else f"a {kind_name(rep)}, not a {name}"


def _whole(q: Q) -> bool:
    """Whether a count works out whole: its point and its band's given ends (c1-11)."""
    lo, hi, point = q.bounds()
    ends = [x for x in (lo, hi, point) if x is not None and not math.isinf(x)]
    return all(abs(x - round(x)) < 1e-9 for x in ends)


def working(v: Valued[Any], where: str) -> Callable[[Resolver], Q]:
    """A value's working-out, for ``Resolver.each``."""
    return lambda r: r.value(v, where)


def check(design: Design) -> None:
    """Work out every derivation and position once, so a bad path, a cycle, a position used as a
    distance or a unit that doesn't fit is refused when the design is read, with the value's
    path. A derivation can't rest on a value not given; a position may (it is then not given
    itself). One resting on an open conflict is worked out on each of its readings."""
    r = Resolver(design)
    held: dict[int, tuple[BaseModel | None, str]] = {}
    for node in nodes(design):
        v = node.value
        held[id(v)] = (node.parent, node.field)
        if isinstance(v, Valued) and v.same_as is not None:
            holder, field = node.parent, node.field
            if isinstance(v, Reading):  # a reading's field is its value's
                holder, field = held.get(id(node.parent), (None, ""))
            _copy_qualifiers(r, v, node.path, holder, field)
        if isinstance(v, Valued) and (v.derive is not None or v.same_as is not None):
            if isinstance(v, Sourced) and v.readings is not None:
                continue
            if v.same_as is not None and is_word(kind_of(v)):  # a word's, never a number (c1-9)
                try:
                    r.word(v, node.path)
                except NotGivenError as e:
                    raise ValueError(
                        f"{node.path} is the same as a value that isn't given ({e}): say it is "
                        "not_given instead"
                    ) from None
                continue
            try:
                worked = r.each(working(v, node.path))
            except NotGivenError as e:
                raise ValueError(
                    f"{node.path} is worked out from a value that isn't given ({e}): say it is "
                    "not_given instead"
                ) from None
            kind = kind_of(v)
            for on, q in worked.items():
                why = fits(q, kind) if kind is not None else None
                if why is not None:
                    reading = f" on {on}" if on else ""
                    raise ValueError(f"{node.path} works out as {why}{reading}")
        elif isinstance(v, Offset) and node.field != "at_x":
            with contextlib.suppress(NotGivenError):
                r.coord(v, axis_of(node.field, node.parent), node.path)


def _copy_qualifiers(
    r: Resolver, v: Valued[Any], where: str, holder: BaseModel | None, field: str
) -> None:
    """A value the same as another, read resolved, is that value's resolved meaning, its
    qualifiers applied there once (A2, ``Resolver.copied``). Its own may say what that meaning is,
    a qualifier its field's kind applies as written (a size's inside, an opening's clear, level:
    ``values.QUALIFIER_RULES``), or its value's own again (La Borne's chamber width, faces not
    stated as its station's are); one its rule would apply to the resolved number is refused,
    never applied twice or dropped unsaid. ``.written`` reads the number as written, its own
    qualifiers applied to it. ``holder`` and ``field``: the model holding the value (a reading's,
    the value it is a reading of) and its field there."""
    same = v.same_as
    if same is None or same.endswith(".written") or holder is None:
        return
    info = type(holder).model_fields.get(field)
    takes = takes_of(field_type(info)) if info is not None else None
    if takes is None:
        return
    rules = QUALIFIER_RULES.get(takes.kind, {})
    try:
        target, _, _ = r.find(same)
    except ValueError:
        return  # the working-out says why
    theirs: list[Any] = [target]
    if isinstance(target, Sourced) and target.readings:
        theirs = list(target.readings)
    for q in ("faces", "measured", "ends"):
        mine = getattr(v, q, None)
        if mine is None or (q != "ends" and "as written" in rules.get(str(mine), "")):
            continue
        if all(getattr(t, q, None) == mine for t in theirs):
            continue  # its value's own, said again
        raise ValueError(
            f"{where} is the same as {same}, read resolved: its {q} {mine} would be applied again "
            f"to {same}'s resolved meaning, its qualifiers applied there (A2): give them on "
            f"{same}, or read {same}.written to apply them to its number as written"
        )


__all__ = [
    "CORNERS",
    "NotGivenError",
    "OpenConflictError",
    "Q",
    "Resolver",
    "Span",
    "add",
    "axis_of",
    "check",
    "const",
    "div",
    "evaluate",
    "field_named",
    "fits",
    "literal",
    "mul",
    "sub",
]
