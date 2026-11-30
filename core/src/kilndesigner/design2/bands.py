"""Band arithmetic for ``derive.py`` (ADR 0018, revision 2): a value as a function of the
design's banded inputs, its band worked out soundly.

A ``Q`` is a function of the design's banded values (its *inputs*), with the count of each
input's uses and whether the expression is linear in them. Its band is

- the least and most over its inputs' joint corners, where that is exact: the expression is
  linear (sums and differences, scaled by exact numbers), or uses each banded input once (a
  composition of +, −, ×, ÷ by a band that doesn't hold zero, tan, atan, sqrt, min and max, each
  monotone in each input, takes its extremes at the corners);
- otherwise its interval band, worked out by interval arithmetic over its inputs' bands cut into
  equal slices (up to four banded inputs; the union of the slices' bands): sound (it holds every
  value the inputs can give), and possibly a little wider than the values reached (a circular
  segment's radius (s·s + 4h·h)/(8h) over a rise that straddles the semicircle's), never
  narrower; over the whole bands past four banded inputs, and past 14 for the corners too.

Interval ends are worked out only when needed, and clamped to a function's domain (a square's
least is never below zero), so they can't refuse what the corners hold. A point (the design's
single number) is worked out at its inputs' points, none where an input names none, and refused
where it falls outside its own band.

A place the design doesn't give (B0.10) is an *unknown* input: it has no band, so a value that
still rests on it can't be read (``NotGivenError``), but it cancels in a difference, so two
positions measured from one unplaced datum keep the distance between them.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

import pint

from kilndesigner.design2.values import NotGivenError, is_angle
from kilndesigner.units import Q_

type Axis = Literal["x", "y", "z"]
type Env = dict[str, float]
type Inputs = dict[str, tuple[float, float, float | None]]
type Box = dict[str, tuple[float, float]]
"""A band for each input: the inputs' own, or a slice of them (``Q.tight``)."""

CORNERS = 14
"""The most banded inputs a value is worked out at the joint corners of."""

EPS = 1e-9

UNKNOWN = "unknown:"
"""The key an unknown input's name starts with; the rest says what isn't given."""

PROBES = (1.0, -0.618034)
"""The values an unknown is moved to, to see whether a value still rests on it."""


@dataclass(frozen=True)
class Span:
    """A value's band and point in its unit, for a reader of the record."""

    lo: pint.Quantity
    hi: pint.Quantity
    point: pint.Quantity | None

    def magnitudes(self, unit: str) -> tuple[float, float, float | None]:
        return (
            float(self.lo.to(unit).magnitude),
            float(self.hi.to(unit).magnitude),
            None if self.point is None else float(self.point.to(unit).magnitude),
        )

    @property
    def exact(self) -> bool:
        return bool(self.lo == self.hi)


@dataclass(frozen=True)
class Q:
    """A value as a function of the design's banded inputs, in root units (metre, radian)."""

    f: Callable[[Env], float]
    inputs: Inputs
    iv: Callable[[Box], tuple[float, float]]
    """Its interval band over a box of its inputs' bands, worked out when asked for."""
    unit: Any
    """The unit it is shown in (pint's)."""
    root: Any
    """Its root unit (pint's): the unit of the floats ``f`` returns."""
    axis: Axis | None = None
    """The axis of the frame it is a position along; None for a distance or any other value."""
    uses: tuple[tuple[str, int], ...] = ()
    """How many times each input is used."""
    linear: bool = True

    @property
    def rep(self) -> pint.Quantity:
        return Q_(1.0, self.unit)

    def box(self) -> Box:
        return {k: (lo, hi) for k, (lo, hi, _) in self.inputs.items()}

    def interval(self, box: Box | None = None) -> tuple[float, float]:
        return self.iv(self.box() if box is None else box)

    def tight(self, banded: list[str]) -> tuple[float, float]:
        """The interval band over the inputs' box cut in slices (a few banded inputs, each cut
        into equal slices): the union of the slices' interval bands, sound and tighter than the
        whole box's."""
        cuts = {1: 32, 2: 12, 3: 6, 4: 4}.get(len(banded), 1)
        whole = self.box()
        if cuts == 1 or any(math.isinf(whole[k][0]) or math.isinf(whole[k][1]) for k in banded):
            return self.interval(whole)
        pieces = []
        for k in banded:
            a, b = whole[k]
            step = (b - a) / cuts
            pieces.append([(a + i * step, a + (i + 1) * step) for i in range(cuts)])
        lo, hi = math.inf, -math.inf
        for sub in itertools.product(*pieces):
            box = dict(whole)
            box.update(zip(banded, sub, strict=True))
            a, b = self.interval(box)
            lo, hi = min(lo, a), max(hi, b)
        return lo, hi

    @property
    def corner_exact(self) -> bool:
        used = dict(self.uses)
        banded = [k for k, (lo, hi, _) in self.inputs.items() if lo != hi]
        return len(banded) <= CORNERS and (self.linear or all(used.get(k, 0) <= 1 for k in banded))

    def placed(self) -> None:
        """Refuse (not given) where it still rests on an unknown: moving the unknown moves it. A
        value worked out at no finite place can't say, so it isn't refused here."""
        unknown = [k for k in self.inputs if k.startswith(UNKNOWN)]
        if not unknown:
            return
        env: Env = {k: _finite(lo, hi, p) for k, (lo, hi, p) in self.inputs.items()}
        try:
            base = _call(self.f, env)
            for k in unknown:
                for probe in PROBES:
                    moved = _call(self.f, {**env, k: probe})
                    if abs(moved - base) > EPS * (1 + abs(base)):
                        name = k.removeprefix(UNKNOWN).rsplit("#", 1)[0]
                        raise NotGivenError(f"{name} is not given")
        except NotGivenError:
            raise
        except ValueError:
            return

    def bounds(self) -> tuple[float, float, float | None]:
        """Its least, most and point, in root units (see the module's docstring); not given
        where it still rests on an unknown."""
        self.placed()
        banded = [k for k, (lo, hi, _) in self.inputs.items() if lo != hi]
        env: Env = {k: (lo if p is None else p) for k, (lo, _, p) in self.inputs.items()}
        point = None if any(self.inputs[k][2] is None for k in banded) else _call(self.f, env)
        if not banded:
            v = _call(self.f, env)
            return v, v, v
        if self.corner_exact:
            lo, hi = math.inf, -math.inf
            for ends in itertools.product(*[self.inputs[k][:2] for k in banded]):
                corner = dict(env)
                corner.update(zip(banded, ends, strict=True))
                v = _at_corner(self.f, corner, banded, self.inputs)
                lo, hi = min(lo, v), max(hi, v)
        else:
            lo, hi = self.tight(banded)
        if point is not None and not lo - EPS * (1 + abs(lo)) <= point <= hi + EPS * (1 + abs(hi)):
            raise ValueError("its point lies outside its own band")
        return lo, hi, point

    def span(self) -> Span:
        lo, hi, point = self.bounds()

        def shown(v: float) -> pint.Quantity:
            return Q_(v, self.root).to(self.unit)

        return Span(shown(lo), shown(hi), None if point is None else shown(point))

    def corners(self) -> Span:
        """Its band over its banded inputs' joint corners, and its point: the band a record
        works out by hand over its inputs' bands, which the audit compares with a row (R5-4).
        Where the band is worked at the corners (``corner_exact``) it is the band; otherwise it
        may be narrower than the sound band the interval arithmetic gives; past ``CORNERS``
        banded inputs, the band."""
        lo, hi, point = self.bounds()
        banded = [k for k, (a, b, _) in self.inputs.items() if a != b]
        if banded and not self.corner_exact and len(banded) <= CORNERS:
            env: Env = {k: (a if p is None else p) for k, (a, _, p) in self.inputs.items()}
            lo, hi = math.inf, -math.inf
            for ends in itertools.product(*[self.inputs[k][:2] for k in banded]):
                corner = dict(env)
                corner.update(zip(banded, ends, strict=True))
                v = _at_corner(self.f, corner, banded, self.inputs)
                lo, hi = min(lo, v), max(hi, v)

        def shown(v: float) -> pint.Quantity:
            return Q_(v, self.root).to(self.unit)

        return Span(shown(lo), shown(hi), None if point is None else shown(point))


REACH = 1e6
"""How far past a band's finite end, in units of its size, an open end is run out to find the
limit a value takes there (R5-10)."""


def _at_corner(f: Callable[[Env], float], corner: Env, banded: list[str], inputs: Inputs) -> float:
    """A value at a corner of its inputs' bands, an open end among them (R5-10): where the
    arithmetic at an infinite end is undefined (an open band less itself, ∞ − ∞), the limit it
    takes as each open end runs out, found at two far places: equal there, that value (the
    open ends cancel); else open, the way it runs (an open end stays open). Sound for the
    expressions worked at the corners, each monotone in each input."""
    v = _call(f, corner)
    if not math.isnan(v):
        return v
    far = [k for k in banded if math.isinf(corner[k])]

    def out_to(reach: float) -> float:
        moved = dict(corner)
        for k in far:
            lo, hi, _ = inputs[k]
            finite = hi if math.isinf(lo) else lo
            scale = max(1.0, abs(finite) if math.isfinite(finite) else 1.0)
            moved[k] = finite + math.copysign(reach * scale, corner[k])
        return _call(f, moved)

    a, b = out_to(REACH), out_to(2 * REACH)
    if math.isnan(a) or math.isnan(b):
        raise ValueError("an open-ended band can't be carried through this arithmetic")
    if math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9 * max(1.0, abs(a))):
        return b + (b - a)  # its limit, the far value's drift carried on
    return math.inf if b > a else -math.inf


def _finite(lo: float, hi: float, point: float | None) -> float:
    """A finite value within a band, to work a value out at."""
    if point is not None:
        return point
    if math.isinf(lo) and math.isinf(hi):
        return 0.0
    if math.isinf(lo) or math.isinf(hi):
        return hi if math.isinf(lo) else lo
    return (lo + hi) / 2


def unknown(name: str, tag: int, unit: Any, axis: Axis | None = None) -> Q:
    """A place (or a distance) the design doesn't give (B0.10), named for the refusal and told
    apart by its tag (one unknown for one record): it cancels in a difference, and can't be read
    otherwise."""
    key = f"{UNKNOWN}{name}#{tag}"
    root = Q_(1.0, unit).to_root_units().units
    return Q(
        lambda env: env[key],
        {key: (0.0, 0.0, 0.0)},
        lambda box: box.get(key, (0.0, 0.0)),
        unit,
        root,
        axis,
        uses=((key, 1),),
    )


def _call(f: Callable[[Env], float], env: Env) -> float:
    try:
        return f(env)
    except ZeroDivisionError:
        raise ValueError("the arithmetic divides by zero") from None
    except (ValueError, OverflowError) as e:  # math domain errors
        raise ValueError(f"the arithmetic leaves its domain ({e})") from None


def _uses(*qs: Q) -> tuple[tuple[str, int], ...]:
    total: dict[str, int] = {}
    for q in qs:
        for k, n in q.uses:
            total[k] = total.get(k, 0) + n
    return tuple(sorted(total.items()))


def _merge(*qs: Q) -> Inputs:
    out: Inputs = {}
    for q in qs:
        out.update(q.inputs)
    return out


def _exact(q: Q) -> bool:
    return all(lo == hi for lo, hi, _ in q.inputs.values())


def const(q: pint.Quantity, axis: Axis | None = None) -> Q:
    m = float(q.to_root_units().magnitude)
    return Q(lambda _: m, {}, lambda _: (m, m), q.units, q.to_root_units().units, axis)


def band(
    key: str, lo: pint.Quantity | None, hi: pint.Quantity | None, point: pint.Quantity | None
) -> Q:
    one = lo if lo is not None else hi
    assert one is not None
    unit, root = one.units, one.to_root_units().units

    def m(q: pint.Quantity | None, missing: float) -> float:
        return missing if q is None else float(q.to(root).magnitude)

    a, b = m(lo, -math.inf), m(hi, math.inf)
    p = None if point is None else m(point, 0.0)
    return Q(
        lambda env: env[key],
        {key: (a, b, p)},
        lambda box: box.get(key, (a, b)),
        unit,
        root,
        uses=((key, 1),),
    )


def choice(key: str) -> Q:
    """An unknown choice between 0 and 1, with no point: a qualifier the book leaves unstated."""
    one = Q_(1, "").units
    return Q(
        lambda env: env[key],
        {key: (0.0, 1.0, None)},
        lambda box: box.get(key, (0.0, 1.0)),
        one,
        one,
        uses=((key, 1),),
    )


def _same_kind(a: Q, b: Q, what: str) -> None:
    ra, rb = a.rep, b.rep
    if ra.dimensionality != rb.dimensionality:
        raise ValueError(f"{what} a {kind_name(ra)} and a {kind_name(rb)}")
    if is_angle(ra) != is_angle(rb):
        raise ValueError(f"{what} an angle and a ratio")


def kind_name(q: pint.Quantity) -> str:
    if is_angle(q):
        return "angle"
    if q.dimensionless:
        return "number"
    return str(q.dimensionality)


def add(a: Q, b: Q) -> Q:
    _same_kind(a, b, "adds")
    if a.axis is not None and b.axis is not None:
        raise ValueError("adds two positions: a position less a position is a distance")
    fa, fb = a.f, b.f
    return Q(
        lambda env: fa(env) + fb(env),
        _merge(a, b),
        lambda box: _sum(a.interval(box), b.interval(box), 1.0),
        a.unit if a.axis is not None or b.axis is None else b.unit,
        a.root,
        a.axis or b.axis,
        _uses(a, b),
        a.linear and b.linear,
    )


def neg(a: Q) -> Q:
    if a.axis is not None:
        raise ValueError("negates a position")
    fa = a.f
    return Q(
        lambda env: -fa(env),
        a.inputs,
        lambda box: (-a.interval(box)[1], -a.interval(box)[0]),
        a.unit,
        a.root,
        None,
        a.uses,
        a.linear,
    )


def sub(a: Q, b: Q) -> Q:
    _same_kind(a, b, "subtracts")
    if b.axis is not None and a.axis is None:
        raise ValueError("subtracts a position from a distance")
    if a.axis is not None and b.axis is not None and a.axis != b.axis:
        raise ValueError(f"subtracts a position in {b.axis} from one in {a.axis}")
    fa, fb = a.f, b.f
    return Q(
        lambda env: fa(env) - fb(env),
        _merge(a, b),
        lambda box: _sum(a.interval(box), b.interval(box), -1.0),
        a.unit,
        a.root,
        a.axis if b.axis is None else None,
        _uses(a, b),
        a.linear and b.linear,
    )


def _sum(a: tuple[float, float], b: tuple[float, float], sign: float) -> tuple[float, float]:
    """a + b (sign 1) or a − b (sign −1), as interval bands."""
    if sign > 0:
        return a[0] + b[0], a[1] + b[1]
    return a[0] - b[1], a[1] - b[0]


def _no_position(*qs: Q) -> None:
    if any(q.axis is not None for q in qs):
        raise ValueError(
            "scales a position or takes a function of it: subtract the position it's measured "
            "from first"
        )


def _ends(
    op: Callable[[float, float], float], a: tuple[float, float], b: tuple[float, float]
) -> tuple[float, float]:
    vs = [op(x, y) for x in a for y in b]
    vs = [v for v in vs if not math.isnan(v)]
    return (min(vs), max(vs)) if vs else (-math.inf, math.inf)


def apart(a: Q, b: Q) -> float:
    """The most two values differ by, in root units, worked out at their inputs' joint corners
    (``Q.corners``): one value read twice is 0 however it is banded, where the interval arithmetic
    would give a band about 0 (two springings on one banded datum, Phase 4)."""
    s = sub(a, b).corners()
    return max(
        abs(float(s.lo.to_root_units().magnitude)), abs(float(s.hi.to_root_units().magnitude))
    )


def _plain(q: Q) -> bool:
    """A plain number: dimensionless and no angle."""
    return bool(q.rep.dimensionless) and not is_angle(q.rep)


def mul(a: Q, b: Q) -> Q:
    _no_position(a, b)
    rep = (a.rep * b.rep).to_reduced_units()
    unit, root = rep.units, (Q_(1.0, a.root) * Q_(1.0, b.root)).units
    for angle, by in ((a, b), (b, a)):  # an angle scaled by a number stays an angle (tan(2 * a))
        if is_angle(angle.rep) and _plain(by):
            unit, root = angle.rep.units, angle.root
    fa, fb = a.f, b.f
    return Q(
        lambda env: fa(env) * fb(env),
        _merge(a, b),
        lambda box: _ends(lambda x, y: x * y, a.interval(box), b.interval(box)),
        unit,
        root,
        None,
        _uses(a, b),
        (a.linear and _exact(b)) or (b.linear and _exact(a)),
    )


def div(a: Q, b: Q) -> Q:
    _no_position(a, b)
    blo, bhi, _ = b.bounds()
    if blo <= 0 <= bhi:
        raise ValueError("divides by a band that holds zero")
    rep = (a.rep / b.rep).to_reduced_units()
    unit, root = rep.units, (Q_(1.0, a.root) / Q_(1.0, b.root)).units
    if is_angle(a.rep) and _plain(b):  # an angle over a number stays an angle (tan(a / 4))
        unit, root = a.rep.units, a.root
    fa, fb = a.f, b.f

    def iv(box: Box) -> tuple[float, float]:
        lo, hi = b.interval(box)
        if lo <= 0 <= hi:
            return -math.inf, math.inf
        return _ends(lambda x, y: x / y, a.interval(box), (lo, hi))

    return Q(
        lambda env: fa(env) / fb(env),
        _merge(a, b),
        iv,
        unit,
        root,
        None,
        _uses(a, b),
        a.linear and _exact(b),
    )


def _monotone(
    a: Q, g: Callable[[float], float], unit: Any, root: Any, domain: tuple[float, float]
) -> Q:
    fa = a.f

    def iv(box: Box) -> tuple[float, float]:
        lo, hi = a.interval(box)
        lo, hi = max(lo, domain[0]), min(hi, domain[1])
        if lo > hi:
            return math.nan, math.nan
        ends = (g(lo), g(hi))
        return min(ends), max(ends)

    return Q(lambda env: g(fa(env)), a.inputs, iv, unit, root, None, a.uses, False)


def tan(a: Q) -> Q:
    _no_position(a)
    if not is_angle(a.rep):
        raise ValueError("tan() takes an angle")
    if a.corner_exact:
        lo, hi, _ = a.bounds()
        if not -math.pi / 2 < lo <= hi < math.pi / 2:
            raise ValueError("tan() takes an angle between −90 and 90 degrees")
    one = Q_(1.0, "").units
    return _monotone(a, math.tan, one, one, (-math.pi / 2 + EPS, math.pi / 2 - EPS))


def atan(a: Q) -> Q:
    _no_position(a)
    if not a.rep.dimensionless or is_angle(a.rep):
        raise ValueError("atan() takes a ratio")
    return _monotone(
        a, math.atan, Q_(1.0, "degree").units, Q_(1.0, "radian").units, (-math.inf, math.inf)
    )


def sqrt(a: Q) -> Q:
    _no_position(a)
    if a.corner_exact:
        lo, _, _ = a.bounds()
        if lo < 0:
            raise ValueError("sqrt() takes a band that doesn't fall below zero")
    rep = (a.rep**0.5).to_reduced_units()
    return _monotone(a, math.sqrt, rep.units, (Q_(1.0, a.root) ** 0.5).units, (0.0, math.inf))


def power(a: Q, n: Q) -> Q:
    """``a ** n`` (c3-8, c1-11): to a whole number, or to a sourced constant's power (a cube's side
    as its volume to ⅓), which takes a band that doesn't fall below zero. The exponent is one exact
    number. A whole power is monotone where the band keeps its sign (worked at the corners), and
    over a band that holds zero an even one is worked out as a product, soundly."""
    _no_position(a, n)
    if not n.rep.dimensionless or is_angle(n.rep) or not _exact(n):
        raise ValueError("raises to a power that isn't one exact number")
    k = n.f({})
    if k == 0:
        return const(Q_(1.0, ""))
    whole = float(k).is_integer()
    rep = (a.rep**k).to_reduced_units()
    root = (Q_(1.0, a.root) ** k).units
    lo, hi, _ = a.bounds()
    if not whole:
        if lo < 0:
            raise ValueError("raises a band that falls below zero to a power that isn't whole")
        return _monotone(a, lambda x: math.pow(x, k), rep.units, root, (0.0, math.inf))
    m = int(k)
    if m < 0:
        return div(const(Q_(1.0, "")), power(a, const(Q_(float(-m), ""))))
    if m % 2 == 0 and lo < 0 < hi:
        out = a
        for _ in range(m - 1):
            out = mul(out, a)
        return out
    return _monotone(a, lambda x: x**m, rep.units, root, (-math.inf, math.inf))


def cbrt(a: Q) -> Q:
    """A cube root (c3-8): a cube's side from its volume; monotone, so worked at the corners."""
    _no_position(a)
    rep = (a.rep ** (1 / 3)).to_reduced_units()
    root = (Q_(1.0, a.root) ** (1 / 3)).units
    return _monotone(a, math.cbrt, rep.units, root, (-math.inf, math.inf))


ROUNDING: dict[str, Callable[[float], float]] = {
    "floor": lambda x: float(math.floor(x + 1e-9)),
    "ceil": lambda x: float(math.ceil(x - 1e-9)),
    "round": lambda x: float(math.floor(x + 0.5)),
}
"""Down, up and to the nearest (a half up), within a float's rounding of a whole number."""


def rounded(a: Q, how: str, step: Q | None = None) -> Q:
    """``floor``, ``ceil`` or ``round`` (c1-11, c2-45): a number to a whole one (a count: as many
    5 in flues as fit across, 9 in apart), or a quantity to a multiple of a step of its kind (a
    half brick, ``ceil(w, half)``). Monotone, so worked at the corners."""
    _no_position(a)
    g = ROUNDING[how]
    one = Q_(1.0, "").units
    if step is None:
        if not a.rep.dimensionless or is_angle(a.rep):
            raise ValueError(
                f"{how}() of a {kind_name(a.rep)} takes the step it rounds to: {how}(x, step)"
            )
        return _monotone(a, g, one, one, (-math.inf, math.inf))
    _no_position(step)
    _same_kind(a, step, f"{how}() rounds")
    if not _exact(step) or step.f({}) <= 0:
        raise ValueError(f"{how}()'s step is one number, more than zero")
    return mul(_monotone(div(a, step), g, one, one, (-math.inf, math.inf)), step)


def end(a: Q, which: str) -> Q:
    """``least(x)`` or ``most(x)``: a band's end (c1-11), one number. An "up to" band's least, and
    an "at least" band's most, aren't given: refused (never −inf or +inf)."""
    lo, hi, _ = a.bounds()
    v = lo if which == "least" else hi
    if math.isinf(v):
        raise NotGivenError(f"the band's {which} isn't given (it gives one end only)")
    return Q(lambda _: v, {}, lambda _: (v, v), a.unit, a.root, a.axis)


def extreme(args: list[Q], pick: str) -> Q:
    if not args:
        raise ValueError(f"{pick}() takes its values")
    for x in args[1:]:
        _same_kind(args[0], x, f"{pick}() compares")
    if len({x.axis for x in args}) > 1:
        raise ValueError(f"{pick}() compares positions and distances")
    g = min if pick == "min" else max
    fs = [x.f for x in args]

    def iv(box: Box) -> tuple[float, float]:
        ends = [x.interval(box) for x in args]
        return g(e[0] for e in ends), g(e[1] for e in ends)

    return Q(
        lambda env: g(f(env) for f in fs),
        _merge(*args),
        iv,
        args[0].unit,
        args[0].root,
        args[0].axis,
        _uses(*args),
        False,
    )


__all__ = [
    "CORNERS",
    "EPS",
    "UNKNOWN",
    "NotGivenError",
    "Q",
    "Span",
    "add",
    "atan",
    "band",
    "choice",
    "const",
    "div",
    "extreme",
    "kind_name",
    "mul",
    "neg",
    "sqrt",
    "sub",
    "tan",
    "unknown",
]
