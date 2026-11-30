"""C1: a design in the format of ADR 0018 turned into today's ``Kiln`` (model.py), so v1 and v2
keep running while the designs are re-entered (Phase 4) and until v2 reads the new format (Phase 7).

The present schema can't say much of what the new one says, so the translation bends things. Every
bend is recorded as data (``Approximation``: what, what v1 gets instead, why); nothing is dropped
or bent without a record, and nothing the design leaves not given becomes a number: a value v1
needs and the design doesn't give is left to v1's own default, said so, or the translation
refuses. Relations (which chamber comes first, whether a hole is below the grate, which wall a
firebox stands against) are decided on the design's bands, worked out jointly, before any single
point is taken from a band; a point taken from a band with no nominal is its middle, said so.

The translation refuses only where model.py can't hold the kiln: a fired space under another's
floor, roofs of different forms over one row, gas or elements without the supply model.py
requires, and whatever model.py's own validators refuse (that refusal is recorded, never raised).
One fallback is tried: a door model.py refuses is dropped for the whole front wall, and said so.

This is the one module of ``kilndesigner.design2`` that imports model.py (the import-linter
contract names it). It reads the design only through ``derive.Resolver``, the format's one way of
working out a value or a position. The translation is v1's bent copy, never the design.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from kilndesigner.design2 import members, outline
from kilndesigner.design2.derive import NotGivenError, OpenConflictError, Q, Resolver, add, sub
from kilndesigner.design2.design import Design, effective
from kilndesigner.design2.firing import (
    NO_ZONE,
    Target,
    conditional,
    end_targets,
    last_stages,
    zone_of,
)
from kilndesigner.design2.frame import Axis, Offset
from kilndesigner.design2.parts import (
    BagWall,
    Between,
    Burners,
    Chamber,
    Chimney,
    ChimneySection,
    Damper,
    Elements,
    Firebox,
    Flue,
    Fuel,
    GasSupply,
    Grid,
    Layer,
    Lining,
    Loop,
    Moving,
    OilDrip,
    Opening,
    Restraint,
    Ring,
    Roof,
    Row,
    Shell,
    Wall,
    round_shape,
    second_size,
)
from kilndesigner.design2.values import (
    STATUS_RANK,
    Sourced,
    Valued,
    cone_order,
    named,
    one_named,
)
from kilndesigner.design2.walk import nodes
from kilndesigner.model import Kiln

INCH = "inch"
WALLS = ("front", "back", "left", "right")
MASONRY = ("earth", "hillside", "buttresses", "battered-walls", "mortared-masonry")
EPS = 1e-6
M = 0.0254  # metres an inch: a Q's floats are in root units


def _part(o: Opening) -> str:
    """The part an opening is in; '' where its surface isn't given (B0.9), a part v1 never holds,
    so the opening is left out where it is looked for, and said in the sweep."""
    return o.host or ""


def _within(w: Wall, row: set[str]) -> bool:
    """Whether a wall stands between the row's own spaces: what it stands between given, each of
    them the row's (a wall whose spaces aren't given, B0.9, stands between none of them)."""
    return isinstance(w.between, list) and set(w.between) <= row


@dataclass(frozen=True)
class Approximation:
    """One thing the translation bent: the design's fact, what v1 gets instead, and why."""

    what: str
    v1: str
    why: str


@dataclass(frozen=True)
class Translation:
    design: str
    kiln: Kiln | None
    """The Kiln model.py accepted, or None where the translation or model.py refused."""
    refused: str | None
    approximations: tuple[Approximation, ...]
    document: dict[str, Any] | None
    """The v1 document handed to model.py (also when model.py refused it)."""


class UntranslatableError(Exception):
    """The design can't be put into today's Kiln: the reason, which is model.py's limit."""


def _q(value: float, unit: str = INCH) -> str:
    return f"{value + 0.0:.6g} {unit}"  # + 0.0: no negative zero


def _n(value: float) -> float:
    """A plain number for v1, to six figures (as ``_q``): a share's percent, say."""
    return float(f"{value + 0.0:.6g}")


def _place(through: str, dx: float, dy: float) -> dict[str, str]:
    """A hole's place for v1, from the chamber's middle (dx along x, dy across y). In a floor or a
    roof: along and across in plan (across +y to the left). In a wall: across only, to your right
    standing outside facing it (A10, r2-8); in a side wall the place along the wall is its across,
    never v1's 'along'."""
    if through in WALLS:
        across = {"right": dx, "left": -dx, "front": -dy, "back": dy}[through]
        return {"across": _q(across)}
    return {"along": _q(dx), "across": _q(-dy)}


def _inches(q: Q) -> tuple[float, float]:
    lo, hi, _ = q.bounds()
    return lo / M, hi / M


def _placed(*qs: Q) -> bool:
    """Whether each rests on no place the design doesn't give (B0.10)."""
    try:
        for q in qs:
            q.placed()
    except NotGivenError:
        return False
    return True


def _halfway(a: Q, b: Q) -> Q:
    """The place halfway from one position to another."""
    from kilndesigner.design2.derive import add, const, mul
    from kilndesigner.units import Q_

    return add(a, mul(sub(b, a), const(Q_(0.5, ""))))


@dataclass
class _Translator:
    design: Design
    r: Resolver = field(init=False)
    bent: list[Approximation] = field(default_factory=list[Approximation])
    used: set[str] = field(default_factory=set[str])
    varied: set[str] = field(default_factory=set[str])
    paths: dict[int, str] = field(default_factory=dict[int, str])
    cast: dict[str, dict[str, Any] | str] = field(default_factory=dict[str, dict[str, Any] | str])
    """Each mix of the design's as v1's castable, or why it can't be one (c4-3)."""

    def __post_init__(self) -> None:
        self.r = Resolver(self.design, self.take)
        self.paths = {id(n.value): n.path for n in nodes(self.design)}

    # ---- reading values ---------------------------------------------------------------------

    def bend(self, what: str, v1: str, why: str) -> None:
        self.bent.append(Approximation(what, v1, why))

    def take(self, v: Sourced[Any], where: str) -> str:
        """An open conflict (readings with none taken, B0.1): v1 needs one value, so the
        translation takes one and says which and why: the first of the readings whose status
        ranks best (``STATUS_RANK``: the owner's, then printed over scaled over drawn over
        assumed). The record still takes none: the conversion to v1 is temporary (the owner's
        rule), so its choice never becomes the design's."""
        readings = v.readings or []
        ranks = [
            STATUS_RANK.get(str(effective(self.design, x).get("status", "user")), len(STATUS_RANK))
            for x in readings
        ]
        chosen = readings[ranks.index(min(ranks))]
        others = ", ".join(x.id for x in readings if x is not chosen)
        self.bend(
            self.paths.get(id(v), where),
            f"its reading {chosen.id}",
            f"an open conflict (question {v.question}), none of its readings taken: v1 needs one "
            f"value, so the translation takes {chosen.id}, the first of the best-ranked, over "
            f"{others}; the record still takes none, the conversion to v1 being temporary (the "
            "owner's rule)",
        )
        return chosen.id

    def one(self, v: Valued[Any], what: str) -> Valued[Any]:
        """The value v1 runs on: the value, its taken reading, or the reading taken of an open
        conflict (``take``, said)."""
        return self.r.reading(v, self.paths.get(id(v), what))

    def pick(self, q: Q, what: str, unit: str = INCH) -> float:
        """The one number v1 takes: the design's point, or a band's middle (said so)."""
        span = q.span()
        lo, hi, point = span.magnitudes(unit)
        if point is not None:
            return point
        if abs(hi - lo) <= 1e-9 * (1 + abs(lo)):
            return lo  # a band of no width is its value
        if math.isinf(lo) or math.isinf(hi):
            one = hi if math.isinf(lo) else lo
            self.bend(
                what, _q(one, unit), "a band open at one end, with no point: v1 takes its end"
            )
            return one
        middle = (lo + hi) / 2
        self.bend(
            what,
            _q(middle, unit),
            f"a band, {lo:.4g}–{hi:.4g} {unit}, with no point: v1 takes its middle",
        )
        return middle

    def qv(self, v: Valued[Any] | None, what: str) -> Q | None:
        if v is None:
            return None
        try:
            q = self.r.value(v, what)
        except NotGivenError:
            return None
        varies = self.one(v, what).varies
        if varies is not None and what not in self.varied:
            # B0.2: v1 reads one number; the variation is approximated here, and said
            self.varied.add(what)
            self.bend(
                what,
                "its value",
                f"it varies along {varies.along} over {len(varies.stations)} station(s); v1 "
                "takes one number, the value as given",
            )
        return q

    def solved(self, v: Valued[Any] | None, what: str, own: str | None) -> bool:
        """Whether the value is the tool's to find (``solve``, A5): v1's own sizing where v1 has one
        (``own``), said; otherwise refused, naming the cause. The design stores no number for it."""
        taken = None if v is None else self.one(v, what)
        if taken is None or taken.solve is None:
            return False
        rule = taken.solve.rule
        if own is None:
            raise UntranslatableError(
                f"{what} is the tool's to find ({rule}), and the design stores no number: "
                "model.py needs one, and v1 has no sizing of its own for it"
            )
        self.bend(what, own, f"the tool's to find ({rule}): v1's own sizing stands in")
        return True

    def num(self, v: Valued[Any] | None, what: str, unit: str = INCH) -> float | None:
        q = self.qv(v, what)
        return None if q is None else self.pick(q, what, unit)

    def pos(self, o: Offset | None, axis: Axis, what: str) -> Q | None:
        if o is None:
            return None
        try:
            return self.r.coord(o, axis, what)
        except NotGivenError:
            return None

    def at(self, o: Offset | None, axis: Axis, what: str) -> float | None:
        q = self.pos(o, axis, what)
        return None if q is None else self.pick(q, what)

    def fq(self, name: str, face: str, x: Q | None = None) -> Q | None:
        """A part's face; a side face at ``x`` where the part's plan changes along the run
        (c1-3)."""
        try:
            if x is not None and face in ("left", "right"):
                return self.r.side(name, face, x)
            return self.r.face(name, face)
        except NotGivenError:
            return None

    def dist(self, a: Q | None, b: Q | None, what: str) -> float | None:
        """a − b, worked out jointly, as one number."""
        if a is None or b is None:
            return None
        return self.pick(sub(a, b), what)

    def word(self, v: Valued[Any] | None) -> Any:
        """A word's taken value (an open conflict's reading taken, said; a word written same_as,
        the word it names, c1-9), or None where it isn't given (never a guess)."""
        if v is None:
            return None
        one = self.one(v, "a word")
        if one.same_as is None:
            return one.value
        try:
            return self.r.word(one, self.paths.get(id(v), "a word"))
        except NotGivenError:
            return None

    def size(self, name: str, fieldname: str, axis: Axis) -> Q | None:
        """A part's inside size, its faces and measured applied. Where the size is given but a
        qualifier can't be applied (the walls an outside size needs aren't given, a length along
        a slope with no climb), v1 can't be given the inside size the design means: the
        translation refuses, naming the qualifier, rather than pass the size as written."""
        try:
            return self.r.size(name, fieldname, axis)
        except NotGivenError as e:
            v = getattr(self.design.parts[name], fieldname)
            if v is None or self.qv(v, f"{name}.{fieldname}") is None:
                return None
            taken = self.one(v, f"{name}.{fieldname}")
            if taken.ends is not None:
                named_ends = ", ".join(f"{k}: {x}" for k, x in taken.ends.items())
                qualifier = f"ends ({named_ends})"
            elif taken.faces not in (None, "inside", "clear"):
                qualifier = f"faces {taken.faces}"
            else:
                qualifier = f"measured {taken.measured}"
            raise UntranslatableError(
                f"{name}.{fieldname}'s {qualifier} can't be applied ({e}): the inside size v1 "
                "takes isn't known"
            ) from None

    def meant(self, v: Valued[Any] | None, where: str) -> float | None:
        """A length's resolved meaning (A2, by its type's rule) as v1's one number: a grate's size
        by its firebox's walls, its bars' clear gap. Where its qualifier can't be applied, left to
        v1 and said so, never passed as written."""
        if v is None or self.qv(v, where) is None:
            return None
        try:
            q = self.r.path(where)
        except NotGivenError as e:
            self.bend(where, "left to v1", f"its qualifier can't be applied ({e})")
            return None
        return self.pick(q, where)

    def inner(
        self, owner: str, v: Valued[Any] | None, where: str, at_z: Q | None = None
    ) -> float | None:
        """A section's inside size (a chimney's, a flue's, an opening's), its faces applied; where
        they can't be, left to v1 and said so, never passed as written."""
        if v is None or self.qv(v, where) is None:
            return None
        try:
            q = self.r.section(owner, v, where, at_z)  # type: ignore[arg-type]
        except NotGivenError as e:
            faces = self.one(v, where).faces
            self.bend(where, "left to v1", f"its faces ({faces}) can't be applied ({e})")
            return None
        return self.pick(q, where)

    # ---- the parts ----------------------------------------------------------------------------

    def parts[P](self, kind: type[P]) -> list[tuple[str, P]]:
        """The design's parts of a kind; a neighbour's (context, B0.15) are never v1's."""
        return [
            (n, p)
            for n, p in self.design.parts.items()
            if isinstance(p, kind) and getattr(p, "of", None) is None
        ]

    def openings(self, on: str, role: str) -> list[tuple[str, Opening]]:
        """The openings of a role in a part, or in an opening (a door) that is in it."""
        out: list[tuple[str, Opening]] = []
        for name, o in self.parts(Opening):
            host = self.design.parts.get(_part(o))
            in_door = isinstance(host, Opening) and host.host == on
            if (o.host == on or in_door) and self.word(o.role) == role:
                out.append((name, o))
        return out

    def host_face(self, o: Opening) -> tuple[str, str]:
        """The part and face an opening (or the door it is built into) is in; '' for what isn't
        given (B0.9), a part and a face v1 never holds."""
        host = self.design.parts.get(_part(o))
        if isinstance(host, Opening):
            return _part(host), host.on or ""
        return _part(o), o.on or ""

    def chamber_part(self, name: str) -> Chamber:
        part = self.design.parts[name]
        if not isinstance(part, Chamber):  # pragma: no cover - relations check it
            raise UntranslatableError(f"{name} is a {part.kind}, not a chamber")
        return part

    def top_band(self, linings: dict[str, Lining]) -> tuple[str, Lining]:
        """The band of height that starts highest (a band with no foot given starts lowest)."""

        def foot(item: tuple[str, Lining]) -> float:
            q = self.pos(item[1].z_from, "z", f"linings.{item[0]}.z_from")
            return -math.inf if q is None else q.bounds()[0]

        return max(linings.items(), key=foot)

    def refuse_what_v1_cant_hold(self) -> list[str]:
        out: list[str] = []
        for name, p in self.parts(Chamber):
            if p.within is not None:
                out.append(f"{name} sits within {p.within}: model.py has no space inside another")
            below = self.word(p.floor.below)
            under = self.design.parts.get(str(below))
            if isinstance(under, Chamber):
                out.append(
                    f"{below} is a space under {name}'s floor: model.py has no space under a floor"
                )
        return out

    # ---- the kiln -----------------------------------------------------------------------------

    def kiln(self) -> dict[str, Any]:
        """v1's document; where the translation refuses, every cause it finds is collected first
        (A10, r2-23): each section is tried on its own, and the refusal names them all."""
        causes = self.refuse_what_v1_cant_hold()
        try:
            chambers = self.row()
        except UntranslatableError as e:
            raise UntranslatableError("; ".join([*causes, str(e)])) from None
        doc: dict[str, Any] = {"schema": 1, "name": self.design.name, "units": self.design.units}

        def tried[T](make: Callable[[], T]) -> T | None:
            try:
                return make()
            except UntranslatableError as e:
                causes.append(str(e))
                return None
            except KeyError, TypeError, IndexError, AttributeError:
                if not causes:
                    raise
                return None  # a section resting on one already refused: its cause is named
            except ValueError as e:  # the design's arithmetic, refused with its cause (R5-10)
                if isinstance(e, NotGivenError):
                    raise  # a value not given or an open conflict: as before, named at the top
                causes.append(f"its arithmetic can't be carried for v1 ({e})")
                return None

        roofs = [tried(lambda n=n: self.roof_over(n)) for n, _ in chambers]
        doc["chamber"] = tried(lambda: self.chamber(chambers, roofs))
        doc["roof"] = tried(lambda: self.roof(chambers, roofs))
        doc["lining"] = tried(lambda: self.lining(chambers, roofs))
        doc["heat"] = tried(lambda: self.heat(chambers, roofs))
        doc["loading"] = tried(lambda: self.loading(chambers, roofs))
        tried(lambda: self.door_lining(doc))
        doc.update(tried(lambda: self.holes_into_chambers(chambers)) or {})
        doc["spy_holes"] = tried(lambda: self.spy_holes(chambers))
        doc["openings"] = tried(lambda: self.other_openings(chambers))
        if doc["chamber"] is not None:
            self.unread(doc["chamber"])
        doc["draft"] = tried(lambda: self.draft(chambers))
        doc["firing"] = tried(lambda: self.firing(chambers))
        doc["site"] = tried(self.site)
        doc["shell"] = tried(self.shell)
        doc["castables"] = tried(self.castables)
        if causes:
            raise UntranslatableError("; ".join(dict.fromkeys(causes)))
        self.sweep()
        return {k: v for k, v in doc.items() if v is not None}

    def unread(self, chamber: dict[str, Any]) -> None:
        """The fields model.py holds that v1's engine doesn't read (r1-42): passed, and lost."""
        lost: set[str] = set()
        for s in chamber.get("sizes", []):
            lost |= {f"sizes' {k}" for k in ("step", "fall", "widths", "peak_at") if k in s}
        widths = list(chamber.get("widths", [])) + [
            w for s in chamber.get("sizes", []) for w in s.get("widths", [])
        ]
        lost |= {f"widths' {k}" for w in widths for k in ("floor", "crown") if k in w}
        if lost:
            self.bend(
                "the chamber's " + ", ".join(sorted(lost)),
                "passed to model.py, which holds them",
                "v1's engine doesn't read them: it lays the row out level and keeps one arch shape",
            )

    def sweep(self) -> None:
        """Every part v1 got nothing of, said so."""
        for name, p in self.design.parts.items():
            if isinstance(p, Opening) and p.serves:  # p2-11
                self.bend(f"{name}.serves", "left out", "v1 doesn't hold what an opening serves")
        bent = {a.what.split(".")[0].split("'")[0] for a in self.bent}
        for name, p in self.design.parts.items():
            if name not in self.used and name not in bent:
                if p.of is not None:
                    why = f"context: {p.of}'s, a neighbouring structure, fired apart"
                    self.bend(name, "left out", why)
                elif isinstance(p, Opening) and p.on is None:
                    self.bend(name, "left out", "its surface isn't given; v1 cuts holes in walls")
                else:
                    self.bend(name, "left out", f"v1 has no field for this {p.kind}")

    def row(self) -> list[tuple[str, Chamber]]:
        found = self.parts(Chamber)
        if not found:
            raise UntranslatableError("the design has no chamber, and model.py's kiln is one")
        fronts: list[tuple[float, float, str, Chamber]] = []
        for name, c in found:
            self.used.add(name)
            front = self.fq(name, "front")
            if front is None:
                raise UntranslatableError(
                    f"{name}'s place along the run isn't given; model.py's row is in order"
                )
            lo, hi = _inches(front)
            fronts.append((lo, hi, name, c))
        fronts.sort(key=lambda t: (t[0], t[1]))
        for (_, hi, a, _), (lo, _, b, _) in itertools.pairwise(fronts):
            if lo < hi - EPS:
                self.bend(
                    "the chambers",
                    f"{a} before {b}",
                    "their fronts' bands overlap: the order is their least",
                )
        if len(found) > 1:
            self.bend(
                "the chambers",
                "a row front to back: " + ", ".join(n for _, _, n, _ in fronts),
                "v1's row is a list; the design places each chamber in the frame",
            )
        return [(n, c) for _, _, n, c in fronts]

    def floor_levels(self, name: str, c: Chamber) -> list[tuple[Q, Q, Q, Q]]:
        """A chamber's stretches front to back: (x0, x1, z0, z1)."""
        out: list[tuple[Q, Q, Q, Q]] = []
        for key, s in c.floor.stretches.items():
            where = f"{name}.floor.stretches.{key}"
            try:
                z0 = self.r.coord(s.z, "z", f"{where}.z")
            except NotGivenError:
                self.bend(
                    where,
                    "left out",
                    "its level isn't given; v1's floor takes the stretches whose levels are",
                )
                continue
            z1 = self.pos(s.z_end, "z", f"{where}.z_end")
            if z1 is None:
                self.bend(f"{where}.z_end", "level", "its end's level isn't given")
                z1 = z0
            x0 = (
                self.fq(name, "front")
                if s.x_from is None
                else self.pos(s.x_from, "x", f"{where}.x_from")
            )
            x1 = self.pos(s.x_to, "x", f"{where}.x_to") if s.x_to is not None else self.back(name)
            if x0 is None or x1 is None:
                raise UntranslatableError(f"{name}'s floor's stretches aren't placed along the run")
            out.append((x0, x1, z0, z1))
        if not out:
            raise UntranslatableError(
                f"{name}'s floor's level isn't given; model.py's height is from the floor"
            )
        out.sort(key=lambda t: _inches(t[0])[0])
        return out

    def back(self, name: str) -> Q | None:
        """A chamber's back: its front plus its length, the length as written where its faces
        can't be applied (said so)."""
        back = self.fq(name, "back")
        if back is not None:
            return back
        front, length = self.fq(name, "front"), self.size(name, "length", "x")
        if front is None or length is None:
            return None
        from kilndesigner.design2.derive import add

        return add(front, length)

    def roof_over(self, name: str) -> tuple[str, Roof] | None:
        """The roof over a chamber; two vaults crossing at right angles are v1's sprung arch and
        its crossing (the second kept in ``self.crossing``)."""
        over = [(n, r) for n, r in self.parts(Roof) if name in named(r.over)]
        if len(over) == 2 and all(self.word(r.form) == "vault" for _, r in over):
            spans = {self.word(r.spans): (n, r) for n, r in over}
            if set(spans) == {"across", "along"}:
                self.crossing = (name, *spans["along"])
                self.used.update(n for n, _ in over)
                (a, ra), (b, rb) = over
                said = ra.crosses if ra.crosses and ra.crosses.roof == b else rb.crosses
                if said is None or said.roof not in (a, b):
                    self.bend(
                        f"{a} and {b}",
                        "v1's crossing vaults, meeting in a groin",
                        "nothing says the two cross (crosses): their spans, across and along, do",
                    )
                elif (meets := self.word(said.meets)) != "groin":
                    self.bend(
                        f"{a} and {b}",
                        "v1's crossing vaults, meeting in a groin",
                        f"they meet {meets}; v1's crossing vaults meet in a groin",
                    )
                return spans["across"]
        if len(over) > 1:
            raise UntranslatableError(
                f"{name} has {len(over)} roofs over it: model.py takes one, or a vault and its "
                "crossing"
            )
        if over:
            self.used.add(over[0][0])
            return over[0]
        return None

    crossing: tuple[str, str, Roof] | None = None
    from_floor: set[str] = field(default_factory=set[str])
    """The roofs that spring from the floor: v1's catenary arch."""
    inside_runs: dict[str, float] = field(default_factory=dict[str, float])
    """A chamber's run taken by a firebox inside it, which v1 lays in front: v1's chamber is
    shorter by it, so its holes are placed from v1's front."""

    def crossing_of(self) -> dict[str, Any] | None:
        if self.crossing is None:
            return None
        chamber, rn, rf = self.crossing
        span = self.size(chamber, "length", "x")
        width = self.size(chamber, "width", "y")
        spring = self.springline(rn, rf)
        crown = self.crown(rn, rf, spring)
        rise = None if crown is None else self.dist(crown, spring, f"{rn}'s rise")
        if span is None or width is None or rise is None:
            raise UntranslatableError(
                f"{rn}'s span or rise isn't given; model.py's crossing needs both"
            )
        self.bend(
            f"{rn}'s length",
            "the chamber's width",
            "how far the crossing tube runs out past the chamber's walls isn't given",
        )
        out: dict[str, Any] = {
            "span": _q(self.pick(span, f"{chamber}.length")),
            "rise": _q(rise),
            "length": _q(self.pick(width, f"{chamber}.width")),
        }
        if rf.x_crown is not None:
            x = self.pos(rf.x_crown, "x", f"{rn}.x_crown")
            front = self.fq(chamber, "front")
            if x is not None and front is not None:
                out["at"] = _q(self.pick(sub(x, front), f"{rn}.x_crown"))
        return out

    def springline(self, roof_name: str, roof: Roof, x: Q | None = None) -> Q:
        """A roof's springline: its springings' level where they are one; where they differ, an
        arch along's back springing (v1's chamber height, its front's v1's front_springline), or
        the one its rise is over (c3-19), else the first (said)."""
        springs = list((roof.springings or {}).items())
        if not springs and roof.stations:
            first = next(iter(roof.stations.values()))
            springs = list((first.springings or {}).items())
            if springs:
                self.bend(
                    f"{roof_name}.stations",
                    "its first station's springings",
                    "v1 springs a roof at one level",
                )
        along = self.word(roof.spans) == "along"
        springs.sort(key=lambda kv: kv[1].face != "back" if along else kv[0] != roof.rise_from)
        qs: list[tuple[str, Q]] = []
        for key, s in springs:
            try:
                qs.append((key, self.r.coord(s.z, "z", f"{roof_name}.springings.{key}.z")))
            except NotGivenError:
                continue
            except ValueError:
                if x is None:
                    raise
        if not qs:
            raise UntranslatableError(
                f"{roof_name}'s springings aren't given; model.py's height is the springline's"
            )
        if len(qs) > 1:
            for _, other in qs[1:]:
                lo, hi = _inches(sub(other, qs[0][1]))
                if abs(lo) > EPS or abs(hi) > EPS:
                    self.bend(
                        f"{roof_name}.springings",
                        f"one springline, {qs[0][0]}'s",
                        f"they differ by {lo:.4g}–{hi:.4g} in; v1 springs a roof level, but for "
                        "one chamber's arch along its depth",
                    )
                    break
        return qs[0][1]

    def inside_front(self, name: str) -> float:
        """The run of a firebox lying inside the chamber at its front, which v1 lays in front of
        the chamber instead: the chamber's v1 depth is the rest."""
        front = self.fq(name, "front")
        for box_name, b in self.parts(Firebox):
            if b.within != name or front is None:
                continue
            x0, x1 = self.fq(box_name, "front"), self.fq(box_name, "back")
            if x0 is None or x1 is None:
                continue
            lo, hi = _inches(sub(x0, front))
            if abs(lo) < EPS and abs(hi) < EPS:
                run = self.pick(sub(x1, x0), f"{box_name}'s run")
                self.bend(
                    f"{name}.length",
                    f"less {box_name}'s {run:g} in run",
                    f"{box_name} lies inside {name} at its front; v1 lays it in front of the "
                    "chamber, so the chamber's v1 depth is the rest",
                )
                self.inside_runs[name] = run
                return run
        return 0.0

    def chamber(
        self, chambers: list[tuple[str, Chamber]], roofs: list[tuple[str, Roof] | None]
    ) -> dict[str, Any]:
        out: dict[str, Any] = {}
        first_name, first = chambers[0]
        plan = self.word(first.plan)
        round_plan = plan in ("circle", "polygon")
        if round_plan:
            if len(chambers) > 1:
                raise UntranslatableError("a round chamber in a row: model.py's rows are boxes")
            dq = self.size(first_name, "diameter", "x")
            if dq is not None and plan == "polygon":  # c4-12: v1's round chamber is a circle
                apothem, corner, n = outline.polygon(self.r, first_name)
                dq = add(apothem, corner)
                self.bend(
                    first_name,
                    "a round chamber, its diameter the mean of its flats and corners",
                    f"a polygon of {n} sides; v1's round chamber is a circle",
                )
            if dq is None:
                raise UntranslatableError(
                    f"{first_name}'s diameter isn't given; model.py's round chamber is its diameter"
                )
            d = self.pick(dq, f"{first_name}.diameter")
            out.update(shape="round", width=_q(d), depth=_q(d))
            rings = self.rings(first_name, first)
            if rings is not None:
                out["rings"] = rings
        sizes: list[dict[str, Any]] = []
        floors: list[Q] = []
        for (name, c), roof in zip(chambers, roofs, strict=True):
            levels = self.floor_levels(name, c)
            floor = levels[0][2]
            size: dict[str, Any] = {}
            top = self.chamber_top(name, c, roof, floor)
            if top is not None:
                size["height"] = _q(top)
            if not round_plan:
                if c.outline is not None:  # B0.4: its run, and its widest
                    lq, wq = self.outline_box(name)
                else:
                    lq, wq = self.size(name, "length", "x"), self.size(name, "width", "y")
                if lq is None or wq is None:
                    raise UntranslatableError(
                        f"{name}'s length or width isn't given; model.py's chamber needs both"
                    )
                inside = self.inside_front(name)
                length = self.pick(lq, f"{name}.length") - inside
                width = self.pick(wq, f"{name}.width")
                size.update(depth=_q(length), width=_q(width))
                widths = self.widths(name, c, roof, width, inside, levels)
                if widths:
                    size["widths"] = widths
            if roof is not None:
                rise = self.num(roof[1].rise, f"{roof[0]}.rise")
                if rise is not None:
                    size["rise"] = _q(rise)
                peak = self.peak(roof[0], roof[1], name) if len(chambers) > 1 else None
                if peak is not None:  # r2-17: each chamber's arch's peak, set back
                    size["peak_at"] = _q(peak, "percent")
            if len(levels) == 1:
                fall = self.dist(levels[0][2], levels[0][3], f"{name}'s floor's fall")
                if fall is not None and abs(fall) > EPS:
                    size["fall"] = _q(fall)
            if floors:
                size["step"] = _q(self.dist(floor, floors[-1], f"{name}'s step") or 0.0)
            floors.append(floor)
            sizes.append(size)
        top = sizes[0]
        if "shape" not in out:
            out.update(width=top["width"], depth=top["depth"])
        if "height" not in top:
            raise UntranslatableError(
                f"{first_name}'s height isn't given; model.py's chamber needs one"
            )
        out["height"] = top["height"]
        if len(chambers) == 1:
            if "widths" in top:
                out["widths"] = top["widths"]
            if "fall" in top:
                self.one_slope(first_name, top, out)
        else:
            out["chambers"] = len(chambers)
            if not self.alike(chambers, sizes, floors, out):
                rows: list[dict[str, Any]] = []
                for i, s in enumerate(sizes):
                    row = dict(s)
                    if row.get("width") == top["width"]:
                        row.pop("width")
                    if i > 0 and row.get("rise") == top.get("rise"):
                        row.pop("rise", None)
                    rows.append(row)
                out["sizes"] = rows
                if self.design.climb is not None:
                    self.used.add("climb")
                    self.bend(
                        "climb",
                        "not passed; each chamber's step is",
                        "v1 would step the floors by its own walls between from a slope",
                    )
        below = self.word(first.floor.below)
        out["on_ground"] = below == "ground"
        if below not in ("ground", "air"):
            self.bend(
                f"{first_name}.floor.below",
                "air under the floor (on_ground false)",
                f"the floor's underside faces {below}; v1 has the ground or air",
            )
        return out

    def one_slope(self, name: str, top: dict[str, Any], out: dict[str, Any]) -> None:
        """One chamber's sloping floor: v1's slope, as an angle, over its depth."""
        fall = float(str(top["fall"]).split()[0])
        depth = (
            float(str(top["depth"]).split()[0])
            if "depth" in top
            else float(str(out["depth"]).split()[0])
        )
        slope = math.degrees(math.atan(-fall / depth))
        if slope >= 0:
            out["slope"] = _q(slope, "degree")
            out["floors"] = "sloped"
            self.bend(
                f"{name}.floor",
                f"a slope of {slope:.4g}° from its front",
                "v1 gives one chamber's floor a slope, not its levels",
            )
        else:
            self.bend(
                f"{name}.floor",
                "level",
                f"it falls {fall:g} in to its back; v1's slope only climbs",
            )

    def chamber_top(
        self, name: str, c: Chamber, roof: tuple[str, Roof] | None, floor: Q
    ) -> float | None:
        """v1's height: floor to the springline (a sprung vault or a dome), to the crown (a
        catenary or a vault from the floor), or to the rim of an open top."""
        if roof is None:
            if c.z_top is None:
                return None
            return self.dist(self.pos(c.z_top, "z", f"{name}.z_top"), floor, f"{name}'s height")
        rn, rf = roof
        form = self.word(rf.form)
        if form == "open":
            if c.z_top is not None:
                return self.dist(self.pos(c.z_top, "z", f"{name}.z_top"), floor, f"{name}'s height")
            return self.dist(self.springline(rn, rf), floor, f"{name}'s height")
        if form == "flat":
            z = self.pos(rf.z_crown, "z", f"{rn}.z_crown") if rf.z_crown is not None else None
            if z is None:
                z = self.springline(rn, rf)
            return self.dist(z, floor, f"{name}'s height")
        spring = self.springline(rn, rf)
        h = self.dist(spring, floor, f"{name}'s height to its springline")
        if self.catenary(rn, rf) and h is not None:
            crown = self.crown(rn, rf, spring)
            if crown is not None:
                return self.dist(crown, floor, f"{name}'s height to its crown")
        if h is not None and h <= EPS:
            self.from_floor.add(rn)
            self.bend(
                f"{rn}.springings",
                "a catenary arch from the floor",
                "it springs from the floor, with no walls; v1's only vault from the floor is the "
                "catenary arch",
            )
            crown = self.crown(rn, rf, spring)
            return None if crown is None else self.dist(crown, floor, f"{name}'s height")
        return h

    def crown(self, rn: str, rf: Roof, spring: Q) -> Q | None:
        if rf.z_crown is not None:
            return self.pos(rf.z_crown, "z", f"{rn}.z_crown")
        rise = self.qv(rf.rise, f"{rn}.rise")
        if rise is None:
            if rf.profile is not None and rf.profile.outline is not None:
                return self.fq(rn, "crown")  # B0.4: the section's highest level
            return None
        over = (rf.springings or {}).get(rf.rise_from or "")  # c3-19: the one its rise is over
        if over is not None:
            spring = self.pos(over.z, "z", f"{rn}.springings.{rf.rise_from}.z") or spring
        return add(spring, rise)

    def catenary(self, rn: str, rf: Roof) -> bool:
        profile = rf.profile.name if rf.profile is not None else None
        return self.word(profile) == "catenary"

    def peak(self, rn: str, rf: Roof, chamber: str) -> float | None:
        """A vault spanning along whose peak is set back from the middle (its x_crown, r2-17): how
        far along the chamber's run the peak stands, in percent, as v1's peak_at."""
        from kilndesigner.design2.derive import div

        if rf.x_crown is None or self.word(rf.spans) != "along":
            return None
        x = self.pos(rf.x_crown, "x", f"{rn}.x_crown")
        front, back = self.fq(chamber, "front"), self.fq(chamber, "back")
        if x is None or front is None or back is None:
            return None
        return 100 * self.pick(div(sub(x, front), sub(back, front)), f"{rn}.x_crown", "")

    def along(self, rn: str, rf: Roof, chamber: str, c: Chamber) -> dict[str, Any]:
        """One chamber's arch along its depth: its front springing where it isn't the back's (v1's
        front_springline, c3-19) and its peak where it is set back (v1's peak_at, r2-17)."""
        out: dict[str, Any] = {}
        faces = {  # a springing whose face isn't given (B0.9) is neither its front nor its back
            s.face: (k, s) for k, s in (rf.springings or {}).items() if isinstance(s.face, str)
        }
        if "front" in faces and "back" in faces:
            (fk, fs), (bk, bs) = faces["front"], faces["back"]
            front = self.pos(fs.z, "z", f"{rn}.springings.{fk}.z")
            back = self.pos(bs.z, "z", f"{rn}.springings.{bk}.z")
            if front is not None and back is not None and not _equal(front, back):
                floor = self.floor_levels(chamber, c)[0][2]
                height = self.dist(front, floor, f"{rn}.springings.{fk}")
                if height is not None:
                    out["front_springline"] = _q(height)
        peak = self.peak(rn, rf, chamber)
        if peak is not None:
            out["peak_at"] = _q(peak, "percent")
        return out

    def roof_ring(self, rn: str, rf: Roof) -> dict[str, Any]:
        """A roof's layers' roles (c4-24) as v1's ring: how many layers from the hot face carry
        the arch, and whether they are bonded through as one; nothing where no layer says."""
        lining, where = rf.lining, f"{rn}.lining"
        if lining is None and rf.linings:
            key, lining = self.top_band(rf.linings)
            where = f"{rn}.linings.{key}"
        layers = (lining.layers or []) if lining is not None else []
        roles = [self.word(x.role) for x in layers]
        rings = [i for i, role in enumerate(roles) if role == "ring"]
        if not rings:
            return {}
        out: dict[str, Any] = {"ring": rings[-1] + 1}
        if rings[0] != 0:
            self.bend(
                f"{where}.layers",
                f"a ring of the {rings[-1] + 1} layers from the inside",
                "v1 counts an arch's ring from its inside layer: its face is counted in it",
            )
        if len(rings) > 1 and all(self.word(layers[i].bonded) is True for i in rings[1:]):
            out["rings_bonded"] = True
        return out

    def alike(
        self,
        chambers: list[tuple[str, Chamber]],
        sizes: list[dict[str, Any]],
        floors: list[Q],
        out: dict[str, Any],
    ) -> bool:
        """Chambers of one size, each a step up the last by the same: v1 takes them as one size and
        a slope, its step (depth + the wall between) × tan(slope), set to the design's step."""
        shapes = [{k: v for k, v in s.items() if k not in ("step",)} for s in sizes]
        steps = [sub(b, a) for a, b in itertools.pairwise(floors)]
        if any(s != shapes[0] for s in shapes) or {"widths", "fall", "peak_at"} & set(shapes[0]):
            return False
        first = steps[0]
        if any(not _equal(first, s) for s in steps[1:]):
            return False
        lo, hi = _inches(first)
        if abs(lo) < EPS and abs(hi) < EPS:
            return True
        row = {n for n, _ in chambers}
        walls = [w for _, w in self.parts(Wall) if _within(w, row)]
        if not walls or lo < 0:
            return False
        try:
            wall = self.r.thickness(walls[0].lining, "the wall between")
        except NotGivenError:
            return False
        t = self.pick(wall, "the wall between's thickness")
        step = self.pick(first, "the chambers' step")
        depth = float(str(sizes[0]["depth"]).split()[0])
        slope = math.degrees(math.atan(step / (depth + t)))
        out.update(slope=_q(slope, "degree"), floors="stepped")
        self.bend(
            "the chambers' floors",
            f"one size, stepped at {slope:.4g}° over the depth and the wall between",
            "v1 takes a row of one size with a slope; its step, (depth + wall) × tan(slope), is "
            f"the design's {step:.4g} in only while v1 takes the wall between as {t:g} in",
        )
        return True

    def widths(
        self,
        name: str,
        c: Chamber,
        roof: tuple[str, Roof] | None,
        width: float,
        inside: float,
        levels: list[tuple[Q, Q, Q, Q]],
    ) -> list[dict[str, str]] | None:
        """Stations (the plan's width), roof stations (a crown over the floor) and steps inside
        the chamber (its stretches' levels) as v1's widths, from its v1 front wall."""
        front = self.fq(name, "front")
        if front is None:
            return None
        base = levels[0][2]
        stations: dict[float, dict[str, str]] = {}

        def at(x: Q, what: str) -> float:
            return self.pick(sub(x, front), what) - inside

        for key, st in (c.stations or {}).items():
            x = self.pos(st.x, "x", f"{name}.stations.{key}.x")
            w = self.station_width(name, key)
            if x is None or w is None:
                self.bend(f"{name}.stations.{key}", "left out", "its place or width isn't given")
                continue
            a = at(x, f"{name}.stations.{key}.x")
            if a < -EPS:
                continue
            stations.setdefault(round(a, 6), {"at": _q(a), "width": _q(w)})
            if st.curve is not None and self.word(st.curve) in ("convex", "concave"):
                self.bend(
                    f"{name}.stations.{key}.curve",
                    "straight to the next station",
                    "v1's widths run straight between stations",
                )
        if c.outline is not None:  # B0.4: its widths where its segments meet, and mid-arc
            for x, wq in self.outline_widths(name):
                a = at(x, f"{name}.outline")
                w = self.pick(wq, f"{name}.outline's width")
                if a >= -EPS and w > EPS:
                    stations.setdefault(round(a, 6), {"at": _q(a), "width": _q(w)})
            self.bend(
                f"{name}.outline",
                "v1's widths at its segments' ends and its arcs' middles, straight between",
                "v1's plan is a box whose width changes along its run, set on its centre line",
            )
        for x0, _, z0, _ in levels[1:]:
            a = at(x0, f"{name}'s step")
            entry = stations.setdefault(round(a, 6), {"at": _q(a)})
            entry["floor"] = _q(self.pick(sub(z0, base), f"{name}'s step"))
        if roof is not None:
            rn, rf = roof
            for key, st in (rf.stations or {}).items():
                x = self.pos(st.x, "x", f"{rn}.stations.{key}.x")
                crown = (
                    self.pos(st.z_crown, "z", f"{rn}.stations.{key}.z_crown")
                    if st.z_crown is not None
                    else None
                )
                if x is None or crown is None:
                    continue
                a = at(x, f"{rn}.stations.{key}.x")
                floor = self._floor_at(name, st.x)
                if floor is None:
                    continue
                entry = stations.setdefault(round(a, 6), {"at": _q(a)})
                entry["crown"] = _q(self.pick(sub(crown, floor), f"{rn}.stations.{key}.z_crown"))
                if st.profile is not None or st.springings is not None:
                    self.bend(
                        f"{rn}.stations.{key}",
                        "its crown only",
                        "v1 keeps one arch shape along the chamber, scaled by its width",
                    )
        if not stations:
            return None
        stations.setdefault(0.0, {"at": _q(0.0)})
        out: list[dict[str, str]] = []
        last_width = width
        for a in sorted(stations):
            entry = stations[a]
            entry.setdefault("width", _q(last_width))
            last_width = float(entry["width"].split()[0])
            out.append(entry)
        if len(out) < 2:
            return None
        self.bend(
            f"{name}'s stations",
            "v1's widths from its front wall, straight between",
            "v1's widths run straight between stations; a width not given at a station is the one "
            "before",
        )
        return out

    def station_width(self, name: str, key: str) -> float | None:
        """A station's width as its inside, the chamber's walls applied to its faces as the
        checks read it (c1-3); None where it isn't given."""
        c = self.design.parts[name]
        assert isinstance(c, Chamber)
        assert c.stations is not None
        where = f"{name}.stations.{key}.width"
        try:
            q = self.r.inside(name, c.stations[key].width, where, "y")
        except NotGivenError:
            return None
        return self.pick(q, where)

    def _floor_at(self, name: str, x: Offset) -> Q | None:
        try:
            return self.r.floor_at(name, x, f"{name}'s floor")
        except NotGivenError, ValueError:
            return None

    def outline_widths(self, name: str) -> list[tuple[Q, Q]]:
        """An outlined plan's width (B0.4) at each place along the run where its segments meet,
        at each arc's middle and where an arc reaches its widest: where v1's widths are set."""
        from kilndesigner.design2.derive import const
        from kilndesigner.units import Q_

        chain = outline.plan_edges(self.r, name)
        xs = {e.p0[0] for e in chain} | {(e.p0[0] + e.p1[0]) / 2 for e in chain if e.arc}
        for e in chain:
            if e.arc and e.pr is not None:
                cu, cv = e.centre()
                xs |= {cu for s in (1.0, -1.0) if e.on_arc(cu, cv + s * e.pr)}
        out: list[tuple[Q, Q]] = []
        for x in sorted(xs):
            at = const(Q_(x, "metre"), "x")
            try:
                width = sub(self.r.side(name, "left", at), self.r.side(name, "right", at))
            except NotGivenError:
                continue
            out.append((at, width))
        return out

    def outline_box(self, name: str) -> tuple[Q | None, Q | None]:
        """An outlined plan's run, front to back, and its width side to side (B0.4): v1's depth
        and width."""
        front, back = self.fq(name, "front"), self.fq(name, "back")
        if front is None or back is None:
            return None, None
        chain = outline.plan_edges(self.r, name)
        return sub(back, front), sub(
            outline.extent(chain, 1, True), outline.extent(chain, 1, False)
        )

    def rings(self, name: str, c: Chamber) -> str | None:
        """A round wall's rings (c4-12) as v1's chamber.rings: how its courses turn, the hot face
        layer's that says it; its courses' bond, which v1 doesn't hold, said."""
        turned: list[tuple[str, str]] = []
        for key, lining in (c.walls or {}).items():
            for i, layer in enumerate(lining.layers or []):
                where = f"{name}.walls.{key}.layers[{i}]"
                if layer.bond is not None:
                    self.bend(f"{where}.bond", "left out", "v1 has no field for the courses' bond")
                word = self.word(layer.rings)
                if word is not None:
                    turned.append((where, str(word)))
        if not turned:
            return None
        if len({w for _, w in turned}) > 1:
            self.bend(
                f"{name}.walls",
                f"{turned[0][0]}'s rings",
                "its layers' rings turn differently; v1 turns a round wall's rings one way",
            )
        return turned[0][1]

    # ---- roofs ------------------------------------------------------------------------------

    def roof(
        self, chambers: list[tuple[str, Chamber]], roofs: list[tuple[str, Roof] | None]
    ) -> dict[str, Any]:
        given = [r for r in roofs if r is not None]
        if not given:
            raise UntranslatableError(
                "no roof over the chambers is given; model.py's roof needs its form"
            )
        names = {n for n, _ in given}
        forms = {self.word(r.form) for _, r in given}
        unformed = sorted(n for n, r in given if self.word(r.form) is None)
        if unformed:
            raise UntranslatableError(
                f"the roof's form isn't given ({', '.join(unformed)}): model.py's roof needs its "
                "form"
            )
        if len(forms) != 1:
            raise UntranslatableError(
                f"the chambers' roofs differ in form ({sorted(map(str, forms))}): model.py has "
                "one roof form"
            )
        form = forms.pop()
        roof_name, roof = given[0]
        if roof.profile is not None and roof.profile.outline is not None:  # B0.4, c1-17
            self.bend(
                f"{roof_name}.profile.outline",
                "its crown and rise",
                "v1 keeps one arch shape by its form; a section's own outline isn't one of v1's",
            )
        held = [  # what a restraint holds not given (B0.9): it holds nothing named here
            self.word(rs.by)
            for _, rs in self.parts(Restraint)
            if {h.split(".")[0] for h in named(rs.holds)} & names
        ]
        for n, rs in self.parts(Restraint):
            if {h.split(".")[0] for h in named(rs.holds)} & names:
                self.used.add(n)
            elif not isinstance(rs.holds, list):
                self.bend(n, "left out", "what it holds isn't given (B0.9)")
        buttressed = any(b in MASONRY for b in held)
        if not buttressed and form not in ("flat", "open"):
            self.bend(
                "what holds the roof",
                "v1's steel, sized by the engine",
                f"the design gives {', '.join(map(str, held)) or 'nothing'}; v1 sizes steel "
                "unless masonry holds it",
            )
        if form == "vault":
            if self.catenary(roof_name, roof) or roof_name in self.from_floor:
                if not self.catenary(roof_name, roof):
                    name = self.word(roof.profile.name) if roof.profile is not None else None
                    self.bend(
                        f"{roof_name}.profile",
                        "v1's catenary arch",
                        f"its profile ({name or 'not given'}) from the floor: v1 has no other "
                        "vault from the floor",
                    )
                return {"type": "catenary_arch", "buttressed": buttressed}
            rise = self.num(roof.rise, f"{roof_name}.rise")
            if rise is None or roof.rise_from is not None:  # v1's rise is over its springline
                spring = self.springline(roof_name, roof)
                crown = self.crown(roof_name, roof, spring)
                rise = None if crown is None else self.dist(crown, spring, f"{roof_name}'s rise")
            if rise is None:
                raise UntranslatableError(
                    f"{roof_name}'s rise isn't given; model.py's sprung arch needs it"
                )
            out: dict[str, Any] = {
                "type": "sprung_arch",
                "rise": _q(rise),
                "buttressed": buttressed,
            }
            crossing = self.crossing_of()
            if crossing is not None:
                out["crossing"] = crossing
            spans = self.word(roof.spans)
            if len(names) == 1 and len(chambers) > 1:
                out["tube"] = True
            elif spans == "across" and len(chambers) > 1:
                out["across"] = True
            elif spans == "along" and len(chambers) == 1:
                out["along"] = True
                out.update(self.along(roof_name, roof, *chambers[0]))
            elif spans is None:
                self.bend(
                    f"{roof_name}.spans", "v1's default span", "which way it spans isn't given"
                )
            out.update(self.roof_ring(roof_name, roof))
            return out
        if form == "dome":
            rise = self.num(roof.rise, f"{roof_name}.rise")
            if rise is None:
                raise UntranslatableError(
                    f"{roof_name}'s rise isn't given; model.py's dome needs it"
                )
            boxes = [o for o in named(roof.over) if o not in {n for n, _ in chambers}]
            if boxes:
                self.bend(
                    f"{roof_name}.over",
                    "the dome over the chamber alone",
                    f"it also covers {', '.join(boxes)}, which v1 lays outside the chamber",
                )
            dome = {"type": "dome", "rise": _q(rise), "buttressed": buttressed}
            return dome | self.roof_ring(roof_name, roof)
        if form == "flat":
            return {"type": "flat"}
        if form == "open":
            out = {"type": "open"}
            cover = roof.cover
            if cover is not None:
                t = self.num(cover.thickness, f"{roof_name}.cover.thickness")
                share = self.num(cover.covers_area, f"{roof_name}.cover.covers_area", "percent")
                if t is not None:
                    out["cover"] = _q(t)
                    if share is not None:
                        out["covered"] = _q(share, "percent")
                if (
                    cover.covers_width is not None
                    or cover.layers is not None
                    or cover.exhaust is not None
                ):
                    self.bend(
                        f"{roof_name}.cover",
                        "its thickness and share of the top",
                        "v1's open top has no cover layers, width share or exhaust",
                    )
            return out
        raise UntranslatableError(f"a roof of form {form!r}: model.py has no such roof")

    def layers(
        self, lining: Lining | None, what: str, *, needed: bool = False
    ) -> list[dict[str, str]] | None:
        """A lining's layers for v1. Where v1 can do without (a floor's, a roof's, a door's), a
        layer it can't compute with leaves the lining out, said so; where it can't (the walls'),
        the translation refuses."""
        if lining is None or lining.not_given is not None:
            return None
        if lining.layers is None:
            t = self.num(lining.thickness, f"{what}.thickness")
            if needed:
                raise UntranslatableError(
                    f"{what}: only its total thickness ({t} in) is given; model.py's lining is "
                    "its layers"
                )
            self.bend(
                what,
                "left out",
                f"only its total thickness ({t} in) is given; v1's lining is its layers",
            )
            return None
        out: list[dict[str, str]] = []
        for i, layer in enumerate(lining.layers):
            why = self.layer_gap(layer)
            if why is not None:  # that layer alone is left out; the others are kept
                self.bend(f"{what}.layers[{i}]", "left out", why)
                continue
            out.append(self.layer(layer, f"{what}.layers[{i}]"))
        if not out:
            if needed:
                raise UntranslatableError(
                    f"{what}: none of its layers has what model.py's lining needs"
                )
            self.bend(what, "v1's default lining", "none of its layers can be given to v1")
            return None
        self.backed(lining, what)
        return out

    def backed(self, lining: Lining, what: str) -> None:
        """A lining's backing beyond its layers (B0.12): v1's lining faces the air, said where
        the design's is the earth, a hill or another part (or isn't given)."""
        b = lining.backing
        if b is None:
            return
        by = self.word(b.by)
        if by == "air":
            return
        beyond = b.part if by == "part" else (by or "a backing not given")
        self.bend(
            f"{what}.backing",
            "the air beyond its layers",
            f"its layers are backed by {beyond}; v1's lining faces the air",
        )

    def layer_gap(self, layer: Layer) -> str | None:
        if layer.mix is not None:
            got = self.mix(layer.mix)
            if isinstance(got, str):
                return f"its mix, {layer.mix}, can't be given to v1: {got}"
        elif self.word(layer.library) is None:
            return "model.py computes with a library material, and the design names none"
        if self.qv(layer.thickness, "a layer's thickness") is None:
            return "its thickness isn't given; model.py's layer needs one"
        return None

    def layer(self, layer: Layer, what: str) -> dict[str, str]:
        thickness = self.num(layer.thickness, f"{what}.thickness")
        assert thickness is not None
        material = layer.mix if layer.mix is not None else str(self.word(layer.library))
        return {"material": material, "thickness": _q(thickness)}

    # ---- the user's castable mixes (c4-3) -------------------------------------------------------

    def mix(self, key: str) -> dict[str, Any] | str:
        """A mix of the design's as v1's castable, or why it can't be one (worked out once)."""
        if key not in self.cast:
            self.cast[key] = self.castable(key)
        return self.cast[key]

    def castable(self, key: str) -> dict[str, Any] | str:
        mix = self.design.mixes[key]
        where = f"mixes.{key}"
        water = self.num(mix.water, f"{where}.water", "lb")
        if water is None:
            return "its water isn't given; model.py's castable needs it"
        ingredients: list[dict[str, str]] = []
        for i, part in enumerate(mix.ingredients):
            at = f"{where}.ingredients[{i}]"
            name = self.word(part.ingredient)
            mass = self.num(part.mass, f"{at}.mass", "lb")
            if name is None or mass is None:
                what = "name" if name is None else "mass"
                return f"its ingredient {i}'s {what} isn't given; model.py's castable needs it"
            one = {"ingredient": str(name), "mass": _q(mass, "lb")}
            density = self.num(part.density, f"{at}.density", "lb/ft**3")
            if density is not None:
                one["density"] = _q(density, "lb/ft**3")
            price = self.num(part.price, f"{at}.price", "USD/lb")
            if price is not None:
                one["price"] = _q(price, "USD/lb")
            ingredients.append(one)
        name = self.word(mix.name)
        out: dict[str, Any] = {
            "id": key,
            "name": str(name or key),
            "ingredients": ingredients,
            "water": _q(water, "lb"),
        }
        foam = self.num(mix.foam, f"{where}.foam", "percent")
        if foam is not None:
            out["foam"] = _n(foam)
        m = mix.measured
        if m is not None:
            measured: dict[str, Any] = {}
            fired = self.num(m.fired_density, f"{where}.measured.fired_density", "lb/ft**3")
            if fired is not None:
                measured["fired_density"] = _q(fired, "lb/ft**3")
            shrinkage = self.num(m.shrinkage, f"{where}.measured.shrinkage", "percent")
            if shrinkage is not None:
                measured["linear_shrinkage"] = _n(shrinkage)
            to = self.num(m.fired_to, f"{where}.measured.fired_to", "degF")
            if to is not None:
                measured["fired_to"] = _q(to, "degF")
            if measured:
                out["measured"] = measured
        return out

    def castables(self) -> list[dict[str, Any]] | None:
        """The design's mixes as v1's castables; one v1 can't hold is left out, said, and so is
        every layer that cites it."""
        out: list[dict[str, Any]] = []
        for key in self.design.mixes:
            got = self.mix(key)
            if isinstance(got, str):
                self.bend(f"mixes.{key}", "left out", got)
            else:
                out.append(got)
        return out or None

    def wall_lining(
        self, name: str, walls: dict[str, Lining] | None, face: str
    ) -> tuple[str, Lining] | None:
        found = [(k, x) for k, x in (walls or {}).items() if x.covers(face)]
        if not found:
            return None
        banded = [(k, x) for k, x in found if x.z_from is not None or x.z_to is not None]
        if banded and len(found) > 1:
            self.bend(
                f"{name}.walls ({face})",
                f"{found[0][0]}'s layers over its height",
                "v1 lines a wall one way over its height",
            )
        return found[0]

    def lining(
        self, chambers: list[tuple[str, Chamber]], roofs: list[tuple[str, Roof] | None]
    ) -> dict[str, Any]:
        name, c = chambers[0]
        side = None
        for face in ("left", "right", "wall", "front", "back"):
            side = self.wall_lining(name, c.walls, face)
            if side is not None and side[1].not_given is None:
                break
        if side is None:
            raise UntranslatableError(
                f"{name}'s walls' layers aren't given; model.py's lining needs them"
            )
        walls = self.layers(side[1], f"{name}.walls.{side[0]}", needed=True)
        if walls is None:
            raise UntranslatableError(
                f"{name}'s walls' layers aren't given; model.py's lining needs them"
            )
        out: dict[str, Any] = {"walls": walls}
        for face in ("left", "right", "front"):
            other = self.wall_lining(name, c.walls, face)
            if other is not None and other[0] != side[0]:
                self.bend(
                    f"{name}.walls.{other[0]}",
                    f"{side[0]}'s layers",
                    "v1 gives the side and front walls one lining (only the back may differ)",
                )
        back = self.wall_lining(name, c.walls, "back")
        if back is not None and back[0] != side[0]:
            layers = self.layers(back[1], f"{name}.walls.{back[0]}")
            if layers is not None:
                out["back"] = layers
        floor = self.layers(c.floor.lining, f"{name}.floor.lining")
        if floor is None:
            self.bend(f"{name}.floor.lining", "the walls' layers", "not given; v1's default")
        else:
            out["floor"] = floor
        surface = self.word(c.floor.surface)
        if surface in ("domed", "arched"):  # c2-9: its profile, which v1 can't hold
            article = "an" if surface == "arched" else "a"
            self.bend(
                f"{name}.floor",
                "level at its walls",
                f"{article} {surface} floor; v1's floor is level",
            )
        given = [r for r in roofs if r is not None]
        if given:
            roof_name, roof = given[0]
            roof_lining, where = roof.lining, f"{roof_name}.lining"
            if roof_lining is None and roof.linings:
                key, roof_lining = self.top_band(roof.linings)
                where = f"{roof_name}.linings.{key}"
                if len(roof.linings) > 1:
                    self.bend(
                        f"{roof_name}.linings",
                        f"{key}'s layers",
                        "linings banded by height; v1 gives a roof one lining: the highest band's",
                    )
            roof_layers = self.layers(roof_lining, where)
            if roof_layers is not None:
                out["roof"] = roof_layers
            elif self.word(roof.form) != "open":
                self.bend(f"{roof_name}.lining", "the walls' layers", "not given; v1's default")
        row = {n for n, _ in chambers}
        between = [(n, w) for n, w in self.parts(Wall) if _within(w, row)]
        if between:
            wall_name, wall = between[0]
            layers = self.layers(wall.lining, f"{wall_name}.lining")
            if layers is not None:
                out["between"] = layers
            for n, _ in between:
                self.used.add(n)
            if len(between) > 1:
                self.bend("the walls between", f"{wall_name}'s for every one", "v1 has one")
        for n, w in self.parts(Wall):
            if n not in {b for b, _ in between}:
                self.used.add(n)
                self.bend(
                    n,
                    "left out",
                    f"a wall between {', '.join(named(w.between)) or 'spaces not given'}: v1's "
                    "walls are its chambers' and the walls between them",
                )
        if len(chambers) > 1:
            self.bend("the other chambers' walls", f"{name}'s", "v1 lines a row's chambers alike")
        return out

    def door_lining(self, doc: dict[str, Any]) -> None:
        """What closes a door (c4-10), its bricking or its leaf, as v1's lining.door where the door
        is the whole wall; a door in part of a wall v1 lays in the wall's own layers (model.py's
        rule), said. Its reveals, which v1 doesn't hold, are said too."""
        lining, loading = doc.get("lining"), doc.get("loading")
        done = False
        for name, o in self.parts(Opening):
            if self.word(o.role) != "door":
                continue
            if o.reveals is not None:
                self.bend(f"{name}.reveals", "the wall's own lining", "v1's door has no reveals")
            for key, closes in (("bricking", o.bricking), ("leaf", o.leaf)):
                if closes is None:
                    continue
                where = f"{name}.{key}"
                if done or lining is None or loading is None or "opening" in loading:
                    self.bend(
                        where,
                        "the wall's own layers",
                        "v1 lays a door in part of a wall, or a second door, in the wall's layers",
                    )
                    continue
                layers = self.layers(closes, where)
                if layers is not None:
                    lining["door"] = layers
                    done = True

    def head_ring(self, name: str, door: Opening, head: str) -> float | None:
        """A door's arched head's own ring (c4-10) as v1's ring depth; where it isn't given, v1
        takes the roof's ring, said, never a ring the design doesn't give."""
        where = f"{name}.head_ring"
        ring = door.head_ring
        if head != "arch":
            if ring is not None:
                self.bend(
                    where, "left out", f"v1's door ring is an arched head's; this is a {head}"
                )
            return None
        if ring is None:
            self.bend(where, "v1's default, the roof's ring", "the door's head ring isn't given")
            return None
        try:
            depth = self.pick(self.r.thickness(ring, where), where)
        except NotGivenError as e:
            self.bend(where, "v1's default, the roof's ring", f"its depth isn't given ({e})")
            return None
        self.bend(where, f"a {_q(depth)} ring", "v1 holds a door's ring by its depth alone")
        return depth

    # ---- heat ---------------------------------------------------------------------------------

    def heat(
        self, chambers: list[tuple[str, Chamber]], roofs: list[tuple[str, Roof] | None]
    ) -> dict[str, Any]:
        out: dict[str, Any] = {}
        index = {n: i + 1 for i, (n, _) in enumerate(chambers)}
        fire = self.fire(index)
        if fire is not None:
            out["fire"] = fire
        gas = self.gas(chambers, index)
        if gas is not None:
            out["gas"] = gas
        electric = self.electric(chambers)
        if electric is not None:
            out["electric"] = electric
        if not out:
            raise UntranslatableError(
                "no heat source is given (a firebox, burners or elements): model.py's kiln needs "
                "one"
            )
        return out

    def fuels(self, where: set[str]) -> list[tuple[str, Fuel]]:
        return [
            (n, f)
            for n, f in self.parts(Fuel)
            if set(f.burns_in if isinstance(f.burns_in, list) else []) & where
        ]

    def fire(self, index: dict[str, int]) -> dict[str, Any] | None:
        boxes = self.parts(Firebox)
        drips = self.parts(OilDrip)
        if not boxes:
            if drips:
                raise UntranslatableError(
                    "oil drips with no firebox: model.py's oil burns in fireboxes"
                )
            return None
        fuels = self.fuels(
            {n for n, _ in boxes} | {d.in_ for _, d in drips if isinstance(d.in_, str)}
        )
        solid = [(n, f) for n, f in fuels if self.word(f.fuel) in ("wood", "coal", "oil")]
        for n, _ in fuels:
            self.used.add(n)
        if not solid:
            gas_fired = any(self.word(f.fuel) in ("propane", "natural-gas") for _, f in fuels)
            if gas_fired:
                return None  # burners fire into the firebox: gas()
            raise UntranslatableError(
                "the fireboxes' fuel isn't given: model.py's fire needs wood, coal or oil"
            )
        kinds = {self.word(f.fuel) for _, f in solid}
        fuel = self.word(solid[0][1].fuel)
        if len(kinds) > 1:
            self.bend(
                "the fuels",
                f"{fuel} in every firebox",
                f"the design burns {', '.join(sorted(map(str, kinds)))}; v1's fire burns one fuel",
            )
        ordered = sorted(
            boxes,
            key=lambda t: (min((index.get(c, 99) for c in named(t[1].fires)), default=99), t[0]),
        )
        fireboxes: list[dict[str, Any]] = []
        for n, b in ordered:
            try:
                fireboxes.append(self.firebox(n, b, index))
            except UntranslatableError as e:
                if len(ordered) == 1:
                    raise
                self.bend(n, "left out", f"model.py's firebox can't take it ({e})")
        if not fireboxes:
            raise UntranslatableError("none of the fireboxes has what model.py's firebox needs")
        out: dict[str, Any] = {"fuel": fuel, "fireboxes": fireboxes}
        if any(self.word(b.role) == "smoke" for _, b in boxes):
            out["purpose"] = "smoke"
        if len(fireboxes) > 1:
            self.bend(
                "the fireboxes",
                "in the order of the chambers they fire",
                "v1 lays its fireboxes by their order in its list",
            )
        if drips:
            if fuel != "oil":
                self.bend(
                    "the oil drips",
                    "left out",
                    f"v1's oil burners are an oil fire's; this fire burns {fuel}",
                )
            else:
                n0, d0 = drips[0]
                count = sum(self.count_of(d.count, n) or 1 for n, d in drips)
                out["oil_burners"] = count
                rate = self.num(d0.rate, f"{n0}.rate", "gallon/hour")
                if rate is not None:
                    out["oil_rate"] = _q(rate, "gallon/hour")
                for n, _ in drips:
                    self.used.add(n)
                if d0.plates is not None or d0.slope is not None:
                    self.bend(
                        n0, "its count and flow", "v1's oil burners have no plates, slope or head"
                    )
        return out

    def count_of(self, v: Valued[Any] | None, what: str) -> int | None:
        if v is None:
            return None
        n = self.num(v, what, "")
        return None if n is None else round(n)

    def firebox_place(self, name: str, b: Firebox, chamber: str) -> str:
        """Which wall of the chamber the firebox stands against, decided on its faces' bands."""
        lies = self.word(b.lies)
        if lies == "under-floor":
            return "under"
        if b.bearing is not None or b.x_centre is not None:
            cx, cy = self._centre(chamber)
            x = self.pos(b.x_centre, "x", f"{name}.x_centre")
            y = self.pos(b.y_centre, "y", f"{name}.y_centre")
            if x is not None and y is not None and cx is not None and cy is not None:
                fx = "front" if _inches(sub(x, cx))[1] < 0 else "back"
                fy = "left" if _inches(sub(y, cy))[0] > 0 else "right"
                return f"{fx}-{fy}"
        faces = {f: self.fq(name, f) for f in WALLS}
        x0, x1 = faces["front"], faces["back"]
        middle = None if x0 is None or x1 is None else _halfway(x0, x1)
        mine = {f: self.fq(chamber, f, middle) for f in WALLS}  # its sides where the box is

        def beyond(a: Q | None, b2: Q | None) -> bool:
            return a is not None and b2 is not None and _inches(sub(a, b2))[1] <= EPS

        if beyond(faces["back"], mine["front"]):
            return "front"
        if beyond(mine["back"], faces["front"]):
            return "back"
        if beyond(mine["left"], faces["right"]):
            return "left"
        if beyond(faces["left"], mine["right"]):
            return "right"
        if lies == "inside":
            self.bend(
                f"{name}.lies",
                "a box in front of the chamber",
                f"it lies inside {b.within}'s walls; v1 lays a firebox outside a wall",
            )
            return "front"
        self.bend(
            f"{name}'s place",
            "in front of the chamber",
            "which wall it stands against isn't decided by its place",
        )
        return "front"

    def _centre(self, chamber: str) -> tuple[Q | None, Q | None]:
        from kilndesigner.design2.derive import add, const, mul
        from kilndesigner.units import Q_

        half = const(Q_(0.5, ""))
        out: list[Q | None] = []
        for a, b in (("front", "back"), ("right", "left")):
            x = out[0] if out else None  # its sides at its middle along the run (c1-3)
            qa, qb = self.fq(chamber, a, x), self.fq(chamber, b, x)
            out.append(None if qa is None or qb is None else add(qa, mul(sub(qb, qa), half)))
        inside = self.inside_runs.get(chamber, 0.0)
        if inside and out[0] is not None:  # v1's chamber starts behind the firebox inside it
            out[0] = add(out[0], const(Q_(inside / 2, "inch")))
        return out[0], out[1]

    def firebox(self, name: str, b: Firebox, index: dict[str, int]) -> dict[str, Any]:
        self.used.add(name)
        out: dict[str, Any] = {}
        if not isinstance(b.fires, list):
            raise UntranslatableError(
                f"which chamber {name} fires isn't given (B0.9): model.py's firebox fires one of "
                "the row's"
            )
        fires = [c for c in b.fires if c in index]
        if not fires:
            raise UntranslatableError(
                f"{name} fires {', '.join(b.fires)}, none of the row's chambers"
            )
        k = index[fires[0]]
        if len(b.fires) > 1:
            self.bend(f"{name}.fires", f"chamber {k} alone", "v1's firebox fires one chamber")
        position = self.firebox_place(name, b, fires[0])
        out["position"] = position
        if k > 1:
            out["chambers"] = [k]
        axis = self.word(b.axis)
        if axis is None:
            raise UntranslatableError(
                f"{name}'s axis isn't given; model.py's firebox needs its width across its mouth"
            )
        mouths = b.stoking.names
        if not mouths:
            raise UntranslatableError(
                f"{name}'s stoking faces aren't given; v1's firebox needs them"
            )
        if axis == "none":
            dq = self.size(name, "diameter", "x")
            if dq is None:
                raise UntranslatableError(
                    f"{name}'s diameter isn't given; model.py's firebox needs its size"
                )
            d = self.pick(dq, f"{name}.diameter")
            across, deep = d, d
            self.bend(
                f"{name}.plan", f"a box {d:g} in square", "a round firebox; v1's firebox is a box"
            )
        else:
            along = axis == "along"
            lq = self.size(name, "length", "x" if along else "y")
            wq = self.size(name, "width", "y" if along else "x")
            if lq is None or wq is None:
                raise UntranslatableError(
                    f"{name}'s length or width isn't given; model.py's firebox needs both"
                )
            length, width = self.pick(lq, f"{name}.length"), self.pick(wq, f"{name}.width")
            ends = ("front", "back") if along else ("left", "right")
            at_end = mouths[0] in ends
            across, deep = (width, length) if at_end else (length, width)
            narrow = self.num((b.width_at or {}).get(mouths[0]), f"{name}.width_at.{mouths[0]}")
            if narrow is not None:
                across = narrow
                self.bend(
                    f"{name}.width_at",
                    f"a box {narrow:g} in across its mouth",
                    f"its plan widens from its mouth to {width:g} in; v1's firebox is a box",
                )
            elif b.width_top is not None:
                self.bend(f"{name}.width_top", "a box of its width at the grate", "its sides slope")
        out["width"], out["length"] = _q(across), _q(deep)
        if position == "under":
            out["runs"] = "along" if axis == "along" else "across"
            out["mouth"] = mouths if len(mouths) > 1 else mouths[0]
        elif len(mouths) > 1 or mouths[0] != {
            "front-left": "front",
            "front-right": "front",
            "back-left": "back",
            "back-right": "back",
        }.get(position, position):
            if mouths[0] not in ("front",) or len(mouths) > 1:
                self.bend(
                    f"{name}.stoking",
                    "fed from its outer end",
                    f"it is fed from its {', '.join(mouths)}; v1 feeds a firebox from its end "
                    "away from the chamber",
                )
        grate_z = self.grate(name, b, out, axis == "along")
        top = self.firebox_top(name, b)
        if top is not None and grate_z is not None:
            out["height"] = _q(self.pick(sub(top, grate_z), f"{name}'s height"))
        if b.ash_pit is not None and grate_z is not None:
            pit = self.pos(b.ash_pit.z_floor, "z", f"{name}.ash_pit.z_floor")
            if pit is not None:
                out["ash_pit"] = _q(self.pick(sub(grate_z, pit), f"{name}'s ash pit"))
        if "ash_pit" not in out and b.ash_pit is not None:
            depth = self.num(b.ash_pit.depth, f"{name}.ash_pit.depth")
            if depth is not None:
                out["ash_pit"] = _q(depth)
        self.own_heights(name, b, out)
        if position != "under" and grate_z is not None:
            floor = self.floor_levels(fires[0], self.chamber_part(fires[0]))[0][2]
            out["step"] = _q(self.pick(sub(floor, grate_z), f"{name}'s step"))
        self.firebox_roof(name, b, out)
        self.firebox_openings(name, b, out, grate_z, index)
        side, lining = "left", self.wall_lining(name, b.walls, "left")
        if lining is None:
            side, lining = "front", self.wall_lining(name, b.walls, "front")
        layers = None if lining is None else self.layers(lining[1], f"{name}.walls.{lining[0]}")
        if layers is None:
            self.bend(f"{name}.walls", "the chamber's walls' layers", "not given; v1's default")
        else:
            out["lining"] = layers
            assert lining is not None
            others = [k for k in b.walls or {} if k != lining[0]]
            if others or "all" not in (lining[1].faces or []):  # A10, r2-22: which face's, said
                self.bend(
                    f"{name}.walls",
                    f"{lining[0]}'s layers, its {side} face's, on every face",
                    "v1 lines a firebox one way all round: its left face's lining, else its "
                    "front's" + (f"; {', '.join(others)} left out" if others else ""),
                )
        if b.floor is not None and len(b.floor.stretches) > 1:
            self.bend(
                f"{name}.floor", "one level, its first stretch's", "v1's firebox floor is one level"
            )
        return out

    def own_heights(self, name: str, b: Firebox, out: dict[str, Any]) -> None:
        """A box's height over its grate and its ash pit under it, from its own levels where
        they rest on a place the design doesn't give (B0.10, a box drawn apart): the place
        cancels, so they stand, said; its place in the kiln is never invented."""
        if "height" in out and "ash_pit" in out:
            return

        def raw(f: Callable[[], Q]) -> Q | None:
            try:
                return f()
            except NotGivenError:
                return None

        g, pit_ = b.grate, b.ash_pit
        with self.r.relative():
            if g is not None:
                grate = raw(lambda: self.r.coord(g.z, "z", f"{name}.grate.z"))
            else:
                grate = raw(lambda: self.r.floor_at(name, None, f"{name}.floor"))
            top = raw(lambda: self.r.firebox_top(name))
            pit = None
            if pit_ is not None:
                pit = raw(lambda: self.r.coord(pit_.z_floor, "z", f"{name}.ash_pit.z_floor"))
        for key, high, low, what in (
            ("height", top, grate, "its roof's top over its grate"),
            ("ash_pit", grate, pit, "its grate over its ash pit's floor"),
        ):
            if key in out or high is None or low is None or _placed(high, low):
                continue  # placed, it is v1's from its levels in the kiln, or not given
            try:
                v = self.pick(sub(high, low), f"{name}'s {key}")
            except NotGivenError:
                continue
            out[key] = _q(v)
            self.bend(
                f"{name}'s {key.replace('_', ' ')}",
                _q(v),
                f"{what}, from its own levels: its place in the kiln isn't given (B0.10)",
            )

    def grate(self, name: str, b: Firebox, out: dict[str, Any], along: bool) -> Q | None:
        g = b.grate
        if g is None:
            if b.z_floor is not None:
                return self.pos(b.z_floor, "z", f"{name}.z_floor")
            if b.floor is not None:
                try:
                    return self.r.floor_at(name, None, f"{name}.floor")
                except NotGivenError, ValueError:
                    first = next(iter(b.floor.stretches.values()))
                    return self.pos(first.z, "z", f"{name}.floor")
            return None
        z = self.pos(g.z, "z", f"{name}.grate.z")
        face = self.word(g.z_face)
        if face != "top":
            self.bend(
                f"{name}.grate.z_face",
                f"v1's heights from the grate taken from the bars' {face or 'unstated face'}",
                "v1 doesn't say which face of the bars its heights start from",
            )
        length = self.meant(g.length, f"{name}.grate.length")
        width = self.meant(g.width, f"{name}.grate.width")
        if length is not None and width is not None:
            grate: dict[str, Any] = {"width": _q(width), "length": _q(length)}
            gap = self.meant(g.bars.gap if g.bars else None, f"{name}.grate.bars.gap")
            if gap is not None:
                grate["gap"] = _q(gap)
            out["grate"] = grate
            if not along:
                self.bend(
                    f"{name}.grate",
                    "its length along v1's firebox, from the mouth",
                    "v1's grate runs from the mouth back",
                )
        if g.bars is not None and (g.bars.pitch is not None or g.bars.material is not None):
            self.bend(
                f"{name}.grate.bars",
                "the clear gap only",
                "v1's grate has no bars' pitch, material or direction",
            )
        if g.width_at or g.strip is not None or (g.bars is not None and g.bars.angle is not None):
            self.bend(  # c1-14: a fanned grate
                f"{name}.grate",
                "a rectangle of its width",
                "v1's grate is a rectangle of parallel bars: its widths at its ends, its bars' fan "
                "and an unbarred strip aren't v1's",
            )
        shape = self.word(g.shape)
        if shape in ("brick-arch-with-holes", "ring-arches"):
            self.bend(f"{name}.grate.shape", "bars", f"a {shape} grate; v1's grate is bars")
        return z

    def firebox_top(self, name: str, b: Firebox) -> Q | None:
        roof = b.roof
        if roof is None:
            return None
        form = self.word(roof.form)
        if form == "sloped":
            return self.pos(roof.z_back, "z", f"{name}.roof.z_back")
        if form == "chamber-roof" and roof.under is not None:
            under = self.design.parts[roof.under]
            assert isinstance(under, Roof)
            top = self.springline(roof.under, under)
            self.bend(
                f"{name}.roof",
                "its own roof at the chamber roof's springline",
                f"it lies under {roof.under}; v1 gives a firebox a roof of its own",
            )
            return top
        if form == "chamber-floor":
            return self.under_floor_top(name, b)
        if form in ("corbel", "roman", "dome", "vault"):  # c2-41: an arched roof's top, z_crown
            try:
                top = self.r.firebox_top(name)
            except NotGivenError:
                return None
            if form in ("corbel", "roman"):
                self.bend(
                    f"{name}.roof.z_crown",
                    "its height, to the crown",
                    f"a {form} roof's top is its crown (z_crown); v1's {form} roof has its crown "
                    "at the top of its height"
                    + (", a semicircle across its width" if form == "roman" else ""),
                )
            return top
        if form == "open":
            return None
        return self.pos(roof.z, "z", f"{name}.roof.z")

    def under_floor_top(self, name: str, b: Firebox) -> Q | None:
        """The top of a firebox under the floor: the floor's underside over it, at its crown under
        an arched or domed floor (c2-41); at its walls, said, where the floor's crown or the
        surface its profile describes isn't given; the floor's level, said, where its thickness
        isn't given."""
        over = self.r.floor_over(name)
        try:
            return self.r.underside(over)
        except NotGivenError as e:
            why = str(e)
        chamber = self.chamber_part(over)
        floor = self.floor_levels(over, chamber)[0][2]
        try:
            t = self.r.floor_thickness(over)
        except NotGivenError:
            self.bend(
                f"{name}.roof", "the chamber's floor level", "the floor's thickness isn't given"
            )
            return floor
        self.bend(
            f"{name}.roof",
            "the floor's underside at its walls",
            f"the floor over it is its top, and {why}",
        )
        return sub(floor, t)

    def firebox_roof(self, name: str, b: Firebox, out: dict[str, Any]) -> None:
        roof = b.roof
        if roof is None:
            return
        form = self.word(roof.form)
        if out["position"] == "under":  # c2-42: v1's floor-roofed box takes a Roman arch
            if form == "roman":
                out["roof"] = "roman"
            elif form not in (None, "chamber-floor", "flat"):
                self.bend(
                    f"{name}.roof",
                    "the floor over it, flat",
                    f"a {form} roof under the floor; v1's under the floor is roofed by the floor "
                    "or a Roman arch",
                )
            return
        if form == "sloped":
            ratio = self.num(roof.slope, f"{name}.roof.slope", "")
            if ratio is not None:
                out.update(roof="sloped", roof_slope=_q(math.degrees(math.atan(ratio)), "degree"))
        elif form in ("flat", "corbel", "roman"):
            out["roof"] = form
        elif form in ("dome", "vault"):
            crowned = "height" in out
            self.bend(
                f"{name}.roof",
                "flat, its height to the crown" if crowned else "flat, at v1's default height",
                f"a firebox roof of form {form}; v1's are flat, corbelled, Roman or sloped"
                + ("" if crowned else "; its crown isn't given"),
            )

    def port(self, o: Opening, what: str) -> dict[str, str] | None:
        d = self.num(o.diameter, f"{what}.diameter")
        if d is not None:
            return {"diameter": _q(d)}
        w = self.num(o.width, f"{what}.width")
        tall = o.height if o.height is not None else o.length
        if tall is None and round_shape(o):  # a round one by its width: its diameter
            return {"diameter": _q(w)} if w is not None else None
        h = self.num(tall, f"{what}.height")
        if w is None or h is None:
            return None
        port = {"width": _q(w), "height": _q(h)}
        shape = self.word(o.shape)
        if shape in ("triangle", "pointed"):
            port["shape"] = str(shape)
        elif shape == "round-head":
            port["shape"] = "round_head"
        return port

    def flues(self, s: ChimneySection, where: str) -> int:
        """How many flues a chimney's section carries (r2-14): its count, or a grid's along_x ×
        along_y; a pattern with neither is refused, never taken as one."""
        n = self.count_of(s.count, f"{where}.count")
        if n is None and isinstance(s.pattern, Grid):
            nx = self.count_of(s.pattern.along_x, f"{where}.pattern.along_x")
            ny = self.count_of(s.pattern.along_y, f"{where}.pattern.along_y")
            n = None if nx is None or ny is None else nx * ny
        if n is None and s.pattern is not None:
            raise UntranslatableError(
                f"{where} is a pattern of flues with no count: its draft area isn't known"
            )
        return 1 if n is None else n

    def count(self, o: Opening, what: str) -> int | None:
        if o.count is None:
            self.bend(f"{what}.count", "one", "its count isn't given")
            return 1
        return self.count_of(o.count, f"{what}.count")

    def foot(self, name: str) -> Q | None:
        try:
            return self.r.opening_foot(name)
        except NotGivenError:
            return None

    def states(self, o: Opening, what: str, index: dict[str, int]) -> list[dict[str, Any]] | None:
        if not o.states:
            return None
        stages = (self.design.firing.stages if self.design.firing else None) or {}
        out: list[dict[str, Any]] = []
        for i, s in enumerate(o.states):
            state: dict[str, Any] = {}
            if s.when.stage is not None:
                stage = stages[s.when.stage]
                k = index.get(stage.brings_up[0]) if stage.brings_up else None
                if k is None:
                    self.bend(
                        f"{what}.states[{i}]", "left out", "its stage fires no chamber of the row"
                    )
                    continue
                state["stage"] = k
            elif s.when.hours is not None:
                state["hours"] = [f"{t.to('hour').magnitude:g} hour" for t in s.when.hours]
            elif s.when.temperature is not None or s.when.event is not None:
                self.bend(f"{what}.states[{i}]", "left out", "v1 keys states by stage or hours")
                continue
            q = self.qv(s.open, f"{what}.states[{i}].open")
            if q is None:
                self.bend(f"{what}.states[{i}]", "left out", "how far open isn't given")
                continue
            lo, hi, _ = q.span().magnitudes("percent")
            state["least"] = _q(lo, "percent")
            if hi != lo:
                state["most"] = _q(hi, "percent")
            out.append(state)
        return out or None

    def sized(self, found: list[tuple[str, Opening]]) -> list[tuple[str, Opening, dict[str, str]]]:
        out: list[tuple[str, Opening, dict[str, str]]] = []
        for n, o in found:
            self.used.add(n)
            port = self.port(o, n)
            if port is None:
                self.bend(n, "left out", "unsized: a v1 hole needs its size")
            else:
                out.append((n, o, port))
        return out

    def firebox_openings(
        self, name: str, b: Firebox, out: dict[str, Any], grate_z: Q | None, index: dict[str, int]
    ) -> None:
        stokes = self.sized(self.openings(name, "stoke-hole"))
        mouth_holes = self.openings(name, "mouth")
        if not stokes and mouth_holes:
            stokes = self.sized(mouth_holes)
            if stokes:
                self.bend(
                    f"{name}'s mouth", "its stoke hole", "v1's stoke hole is the firebox's mouth"
                )
        if stokes:
            n0, o0, port = stokes[0]
            states = self.states(o0, n0, index)
            out["stoke_hole"] = {**port, "states": states} if states else port
            out["stoke_holes"] = sum(self.count(o, n) or 1 for n, o, _ in stokes)
            faces = {self.host_face(o)[1] for _, o, _ in stokes}
            if len(faces) > 1 or faces != {b.stoking.names[0]}:
                self.bend(
                    f"{name}'s stoke holes",
                    "side by side in its mouth wall",
                    f"they are in its {', '.join(sorted(faces))} faces; v1 cuts them in one wall",
                )
            foot = self.foot(n0)
            if foot is not None and grate_z is not None:
                lo, hi = _inches(sub(foot, grate_z))
                if lo >= -EPS:
                    out["sill"] = _q(self.pick(sub(foot, grate_z), f"{n0}'s sill"))
                elif hi > EPS:
                    self.bend(
                        f"{n0}'s sill",
                        "at the grate",
                        f"its foot is {lo:.4g}–{hi:.4g} in from the grate: whether above it isn't "
                        "decided",
                    )
        for n, _ in mouth_holes:
            self.used.add(n)
        # a brick-arch grate's holes (c1-14) are the air's way up through it, not v1's air inlet
        airs = self.sized([(n, o) for n, o in self.openings(name, "air-inlet") if o.on != "grate"])
        open_mouths = [n for n, o in mouth_holes if self.word(o.behaviour) == "open-while-firing"]
        if not airs and open_mouths:
            self.bend(
                f"{name}'s air",
                "v1's default: the air through its mouth",
                f"its open mouth ({', '.join(open_mouths)}) is its air inlet, as v1 takes a "
                "floor-fired firebox's mouth",
            )
        elif not airs:
            self.bend(
                f"{name}'s air",
                "v1's default, the air through its mouth",
                "no air inlet is given; a stoke hole is covered after stoking and isn't the air's "
                "way in (the owner, 11-17-26-inputs.md §3)",
            )
        if airs:
            n0, o0, port = airs[0]
            states = self.states(o0, n0, index)
            out["air"] = {**port, "states": states} if states else port
            count = self.count(o0, n0) or 1
            if count != 1:
                out["airs"] = count
            out["air_at"] = self.air_at(n0, grate_z, b, "grate" in out)
            for n, _, _ in airs[1:]:
                self.bend(n, "left out", f"v1 takes one size of air inlet a firebox ({n0}'s)")
        for n, o in self.inlets_into(name):
            self.used.add(n)
            port = self.port(o, n)
            count = self.count(o, n)
            if port is None or count is None:
                self.bend(n, "left out", "its size or count isn't given; v1's inlet needs both")
            else:
                out.update(inlet=port, inlets=count)
        for n, _ in self.openings(name, "ash-pit-mouth"):
            self.used.add(n)
            self.bend(n, "left out", "v1 takes a firebox's ash pit mouth from its position")

    def inlets_into(self, firebox: str) -> list[tuple[str, Opening]]:
        return [
            (n, o)
            for n, o in self.parts(Opening)
            if self.word(o.role) == "inlet-flue" and firebox in (o.joins or [])
        ]

    def air_at(self, name: str, grate_z: Q | None, b: Firebox, has_grate: bool = True) -> str:
        """Below the grate or above it, decided on the hole's foot and head against the grate."""
        if b.grate is None:
            return "above"
        if not has_grate:
            self.bend(
                f"{name}.z",
                "above the floor",
                "v1's firebox has no grate (the grate isn't sized), so its air comes in over the "
                "floor",
            )
            return "above"
        foot = self.foot(name)
        if foot is None or grate_z is None:
            self.bend(f"{name}.z", "below the grate", "its height isn't given; v1 takes one level")
            return "below"
        try:
            h = self.r.opening_height(name)
        except NotGivenError:
            h = None
        _, foot_hi = _inches(sub(foot, grate_z))
        if h is not None:
            from kilndesigner.design2.derive import add

            _, head_hi = _inches(sub(add(foot, h), grate_z))
            if head_hi <= EPS:
                return "below"
        foot_lo, _ = _inches(sub(foot, grate_z))
        if foot_lo >= -EPS:
            return "above"
        self.bend(
            f"{name}.z",
            "below the grate",
            f"its foot lies {foot_lo:.4g}–{foot_hi:.4g} in from the grate and it may span it; v1 "
            "takes one level",
        )
        return "below"

    # ---- gas and elements ---------------------------------------------------------------------

    def gas(
        self, chambers: list[tuple[str, Chamber]], index: dict[str, int]
    ) -> dict[str, Any] | None:
        found = self.parts(Burners)
        if not found:
            return None
        name, b = found[0]
        for n, _ in found:
            self.used.add(n)
        if len(found) > 1:
            self.bend("the burners", f"{name}'s, all of them", "v1 has one set of burners")
        fuel_part = one_named(b.fuel)  # not given (B0.9): no gas to give v1
        gas = self.design.parts.get(fuel_part) if fuel_part else None
        fuel = self.word(gas.fuel) if isinstance(gas, Fuel) else None
        if fuel_part:
            self.used.add(fuel_part)
        if fuel not in ("propane", "natural-gas"):
            raise UntranslatableError(
                f"{name} burns {fuel or 'a gas not given'}: model.py's burners burn propane or "
                "natural gas"
            )
        out: dict[str, Any] = {"fuel": "natural_gas" if fuel == "natural-gas" else "propane"}
        burners: dict[str, Any] = {}
        kind = self.word(b.type)
        if kind is None:
            self.bend(f"{name}.type", "venturi (v1's default)", "the burners' type isn't given")
        else:
            burners["type"] = "power" if kind in ("forced", "power") else "venturi"
        count = self.count_of(b.count, f"{name}.count")
        if count is not None:
            burners["count"] = count
        model = self.word(b.model)
        rating = self.num(b.rating, f"{name}.rating", "BTU/hour")
        if model is not None and rating is not None:
            self.bend(
                f"{name}.rating", "left out", "v1 takes a model or a rating, not both: the model"
            )
            burners["model"] = str(model)
        elif model is not None:
            burners["model"] = str(model)
        elif rating is not None:
            burners["rating"] = _q(rating, "BTU/hour")
            self.rated(name, b)
        ports = [(p, self.design.parts[p]) for p in (b.ports or [])]
        walls: list[str] = []
        for p, o in ports:
            self.used.add(p)
            if isinstance(o, Opening) and isinstance(o.pattern, Loop):  # c3-10
                self.bend(
                    f"{p}.pattern",
                    "round the floor's edge, spread by v1",
                    "v1 spreads floor burners round the edge itself: the loop's inset, phase and "
                    "spacing aren't v1's",
                )
            if isinstance(o, Opening):
                part, face = self.host_face(o)
                if part in index and face in (*WALLS, "floor") and face not in walls:
                    walls.append(face)
        if len(walls) == 1:
            burners["wall"] = walls[0]
        elif len(walls) > 1:
            burners["walls"] = [w for w in walls if w != "floor"]
        if ports and isinstance(ports[0][1], Opening):
            port = self.port(ports[0][1], ports[0][0])
            if port is not None:
                burners["port"] = port
            places = self.port_places(ports, index)
            if (
                places is not None
                and (count is None or count == len(places))
                and "walls" not in burners
                and burners.get("wall") != "floor"
            ):
                burners["places"] = places
                burners.pop("wall", None)
            elif burners.get("wall") != "floor":
                self.bend(
                    f"{name}.ports",
                    "spread evenly along the wall by v1",
                    "the ports' places aren't all given, or don't match the count",
                )
        out["burners"] = burners
        supply = self.supply(name, b)
        if supply is None:
            raise UntranslatableError(
                f"{name}'s gas supply isn't given: model.py's gas needs its supply (cylinders, a "
                "tank or a line)"
            )
        out["supply"] = supply
        atmosphere = self.word(self.design.firing.atmosphere) if self.design.firing else None
        if atmosphere == "oxidation":
            out["reduction"] = False
        elif atmosphere is None:
            stages = (self.design.firing.stages or {}) if self.design.firing else {}
            if any(self.word(s.atmosphere) == "reduction" for s in stages.values()):
                out["reduction"] = True
            else:
                self.bend(
                    "firing.atmosphere",
                    "reduction (v1's default)",
                    "the firing's atmosphere isn't given",
                )
        speed = self.word(b.sized_for)
        if speed is not None:
            out["firing_speed"] = str(speed)
        on_from = self.num(b.on_from, f"{name}.on_from", "degF")
        if on_from is not None:
            out["on_from"] = _q(on_from, "degF")
        if self.parts(Firebox):
            self.bend(
                name,
                "firing straight into the chamber",
                "v1's burners fire into a gas firebox only when it has no grate; the fireboxes "
                "stay the fire's",
            )
        return out

    def rated(self, name: str, b: Burners) -> None:
        """A burner's rating carries the pressure it is rated at (c3-20): v1 takes a rating at
        the supply's pressure, so where they differ (or the supply's isn't given), it says so."""
        if b.rated_at is None:
            return
        at = self.num(b.rated_at, f"{name}.rated_at", "inch_H2O")
        supply = self.num(b.pressure, f"{name}.pressure", "inch_H2O")
        if at is None or (supply is not None and abs(at - supply) <= 1e-6):
            return
        against = (
            "the supply's isn't given" if supply is None else f"the supply's is {supply:g} in. w.c."
        )
        self.bend(
            f"{name}.rating",
            "the rating, as at the supply's pressure",
            f"rated at {at:g} in. w.c. and {against}: v1 takes a burner's rating at the supply's "
            "pressure",
        )

    def port_places(
        self, ports: list[tuple[str, Any]], index: dict[str, int]
    ) -> list[dict[str, str]] | None:
        """The burners' ports as v1's places (wall, across, up to the centre), each member of a
        row along z or a single port; None where any isn't placed."""
        places: list[dict[str, str]] = []
        for pname, o in ports:
            if not isinstance(o, Opening):
                return None
            chamber, face = self.host_face(o)
            if chamber not in index or face not in WALLS:
                return None
            floor = self.floor_levels(chamber, self.chamber_part(chamber))[0][2]
            x = self.pos(o.x, "x", f"{pname}.x")
            y = self.pos(o.y, "y", f"{pname}.y")
            across = _q(self.across(chamber, face, x, y))
            point = self.word(o.z_point)
            tall = o.diameter if o.diameter is not None else second_size(o, "height")
            h = self.num(tall, f"{pname}'s height")
            lift = {"centre": 0.0, "foot": (h or 0.0) / 2, "head": -(h or 0.0) / 2}.get(str(point))
            if lift is None or (point != "centre" and h is None):
                return None
            row = o.pattern
            if isinstance(row, Row) and row.axis == "z":
                first = self.pos(row.first, "z", f"{pname}.pattern.first")
                pitch = self.pitch(pname, row)
                n = self.count_of(o.count, f"{pname}.count")
                if first is None or pitch is None or n is None:
                    return None
                base = self.pick(sub(first, floor), f"{pname}.pattern.first")
                places += [
                    {"wall": face, "across": across, "up": _q(base + i * pitch + lift)}
                    for i in range(n)
                ]
            elif row is None and o.z is not None:
                z = self.pos(o.z, "z", f"{pname}.z")
                if z is None:
                    return None
                places.append(
                    {
                        "wall": face,
                        "across": across,
                        "up": _q(self.pick(sub(z, floor), f"{pname}.z") + lift),
                    }
                )
            else:
                return None
        return places

    def supply(self, name: str, b: Burners) -> dict[str, Any] | None:
        named_supply = one_named(b.supply)
        found = [(n, s) for n, s in self.parts(GasSupply) if named_supply in (None, n)]
        if not found:
            return None
        n, s = found[0]
        self.used.add(n)
        if b.supply is not None and named_supply is None:
            self.bend(
                f"{name}.supply",
                f"the design's {n}",
                "which supply feeds the burners isn't given (B0.9); model.py's gas needs one, so "
                f"the translation takes {n}, the design's"
                + (" first" if len(found) > 1 else " only")
                + " gas supply",
            )
        form = self.word(s.form)
        if form == "cylinders":
            self.solved(s.count, f"{n}.count", None)
            count = self.count_of(s.count, f"{n}.count")
            if count is None:
                raise UntranslatableError(f"{n}'s count isn't given: model.py's cylinders need it")
            size = self.word(s.size)
            if size not in (None, "100 lb"):
                self.bend(
                    f"{n}.size", "100 lb", f"v1's cylinders are 100 lb; the design's are {size}"
                )
            return {"type": "cylinders", "count": count}
        if form == "tank":
            cap = self.word(s.capacity)
            gallons = None if cap is None else round(float(str(cap).split()[0]))
            if gallons not in (120, 150, 250, 325, 500, 1000):
                raise UntranslatableError(
                    f"{n}'s tank holds {cap}: model.py's tanks are 120 to 1000 gallons, as sold"
                )
            return {"type": "tank", "gallons": gallons}
        if form == "line":
            p = self.num(s.pressure, f"{n}.pressure", "inch_H2O")
            if p is None:
                raise UntranslatableError(f"{n}'s pressure isn't given: model.py's line needs it")
            return {"type": "line", "pressure": _q(p, "inch_H2O")}
        return None

    def electric(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any] | None:
        found = self.parts(Elements)
        if not found:
            return None
        name, e = found[0]
        for n, _ in found:
            self.used.add(n)
        row = {n for n, _ in chambers}
        walls: list[str] = []
        floor: list[str] = []
        for n, el in found:
            if not isinstance(el.in_, list):  # B0.9: the surfaces they line aren't given
                self.bend(f"{n}.in", "v1's own walls", "the surfaces they line aren't given")
            for s in el.in_ if isinstance(el.in_, list) else []:
                face = s.named
                if s.part in row and face in WALLS and face not in walls:
                    walls.append(face)
                elif face == "floor":
                    floor.append(n)
        if floor:
            self.bend(
                ", ".join(floor),
                "left out",
                "v1's elements are in the walls; it has no floor elements",
            )
        if e.supply is None:
            raise UntranslatableError(
                f"{name}'s supply isn't given: model.py's elements need the voltage and the breaker"
            )
        volts = self.num(e.supply.voltage, f"{name}.supply.voltage", "V")
        phase = self.word(e.supply.phase)
        if phase is None:
            self.bend(
                f"{name}.supply.phase",
                "single-phase (v1's default)",
                "the supply's phases aren't given",
            )
        self.solved(e.supply.breaker, f"{name}.supply.breaker", None)
        breaker = self.num(e.supply.breaker, f"{name}.supply.breaker", "A")
        if volts is None or breaker is None:
            raise UntranslatableError(
                f"{name}'s voltage or breaker isn't given: model.py's supply needs both"
            )
        out: dict[str, Any] = {"supply": {"voltage": _q(volts, "V"), "breaker": _q(breaker, "A")}}
        if phase is not None:
            out["supply"]["phase"] = phase
        if walls:
            out["walls"] = walls
        count = self.count_of(e.count, f"{name}.count")
        if count is not None:
            out["elements"] = count
        self.solved(e.count, f"{name}.count", "left out: v1 chooses the count")
        self.solved(
            e.power, f"{name}.power", "left out: v1's power, the circuit's continuous limit"
        )
        power = self.num(e.power, f"{name}.power", "kW")
        if power is not None:
            out["power"] = _q(power, "kW")
        alloy = self.word(e.alloy)
        if alloy is not None:
            out["alloy"] = str(alloy)
        off = self.num(e.off_above, f"{name}.off_above", "degF")
        if off is not None:
            out["off_above"] = _q(off, "degF")
        if len(found) > 1:
            self.bend("the elements", f"{name}'s supply and power", "v1 has one set of elements")
        return out

    # ---- loading, holes and the draft ---------------------------------------------------------

    def across(self, chamber: str, wall: str, x: Q | None, y: Q | None) -> float:
        """v1's 'across': from the wall's middle to the hole's centre, to your right standing
        outside and facing the wall (the right wall's right is +x, the front's −y)."""
        cx, cy = self._centre(chamber)
        if wall in ("left", "right"):
            u = 0.0 if x is None or cx is None else self.pick(sub(x, cx), f"across {wall}")
            return u if wall == "right" else -u
        v = 0.0 if y is None or cy is None else self.pick(sub(y, cy), f"across {wall}")
        return -v if wall == "front" else v

    def loading(
        self, chambers: list[tuple[str, Chamber]], roofs: list[tuple[str, Roof] | None]
    ) -> dict[str, Any]:
        names = {n for n, _ in chambers}
        out: dict[str, Any] = {"type": "door", "face": "front"}
        moving = self.parts(Moving)
        for n, m in moving:
            self.used.add(n)
            form = self.word(m.form)
            if form == "car":
                out["type"] = "car"
            elif form == "lid":
                out["type"] = "lid"
            elif form == "hung-door":
                carriers = self.count_of(m.carriers, f"{n}.carriers")
                rating = self.num(m.rating, f"{n}.rating", "lb")
                if carriers is not None and rating is not None:
                    out["hung"] = {"trolleys": carriers, "trolley_rating": _q(rating, "lb")}
                else:
                    self.bend(
                        n, "hinged (v1's default)", "the trolleys' count or rating isn't given"
                    )
            else:  # c3-9: a box over a fixed hearth, a sliding or hinged door
                self.bend(
                    n,
                    "left out",
                    f"a moving {form}: v1's moving parts are a car, a lid and a hung door",
                )
        if (
            any(r is not None and self.word(r[1].form) == "open" for r in roofs)
            and out["type"] == "door"
        ):
            doors_in = [
                o
                for _, o in self.parts(Opening)
                if self.word(o.role) == "door" and _part(o) in names
            ]
            if not doors_in:
                out["type"] = "top"
        doors = [(n, o) for n, o in self.parts(Opening) if self.word(o.role) == "door"]
        into = [(n, o) for n, o in doors if _part(o) in names]
        for n, o in doors:
            self.used.add(n)
            if _part(o) not in names:
                self.bend(n, "not a v1 door", "v1's door is in a chamber's wall")
        if not into:
            if out["type"] == "door":
                self.bend(
                    "the door",
                    "the chamber's whole front wall",
                    "no door in a chamber wall is given",
                )
            return out
        name, door = into[0]
        face = door.on
        closure = self.word(door.closure)
        if closure == "bricked":
            out["door"] = "bricked"
        elif closure == "hinged-door":
            out["door"] = "hinged"
        elif closure == "hung-door" and "hung" not in out:
            self.bend(
                f"{name}.closure",
                "hinged",
                "a hung door whose trolleys aren't given; v1's door is bricked, hinged or hung",
            )
            out["door"] = "hinged"
        elif closure is None:
            self.bend(f"{name}.closure", "v1's default", "how the door is closed isn't given")
        if face is None:
            self.bend(name, "the whole front wall", "which face it is in isn't given")
            return out
        if face not in WALLS:
            self.bend(name, "the whole front wall", f"it is in the {face}; v1's door is in a wall")
            return out
        out["face"] = face
        port = self.port(door, name)
        if port is None or "diameter" in port:
            self.bend(name, "the whole wall as the door", "the door isn't sized")
            return out
        chamber_name = _part(door)
        foot = self.foot(name)
        floor = self.floor_levels(chamber_name, self.chamber_part(chamber_name))[0][2]
        x = self.pos(door.x, "x", f"{name}.x")
        y = self.pos(door.y, "y", f"{name}.y")
        if foot is None:
            self.bend(f"{name}.z", "the sill at the floor", "its height isn't given")
        shape = self.word(door.shape)
        arch = ("round-head", "segmental-head", "pointed", "arched")
        if shape == "arched":  # an arched head whose profile isn't given (final-fixes 1)
            self.bend(
                f"{name}.shape",
                "v1's arch head, round",
                "an arched head whose profile isn't given: v1 takes its arch as a round head",
            )
        opening: dict[str, Any] = {
            "width": port["width"],
            "height": port["height"],
            "sill": _q(0.0 if foot is None else self.pick(sub(foot, floor), f"{name}'s sill")),
            "across": _q(self.across(chamber_name, face, x, y)),
            "head": "arch" if shape in arch else "flat",
        }
        if shape == "rectangle":
            opening["head"] = "lintel"
        ring = self.head_ring(name, door, opening["head"])
        if ring is not None:
            opening["ring"] = _q(ring)
        if len(into) == len(chambers) > 1 and len({o.on for _, o in into}) == 1:
            opening["each_chamber"] = True
            self.bend("the doors", f"{name}'s in every chamber", "v1 repeats one door")
        out["opening"] = opening
        return out

    def placed(self, name: str, o: Opening, index: dict[str, int]) -> dict[str, Any] | None:
        """A hole in a chamber's wall or roof as v1's placed hole, or None (said why)."""
        part, face = self.host_face(o)
        host = self.design.parts.get(part)
        roof_hole = isinstance(host, Roof)
        chamber = part
        if roof_hole:
            assert isinstance(host, Roof)
            over = [c for c in named(host.over) if c in index]
            if not over:
                self.bend(
                    name, "left out", f"it is in {part}, which isn't over a chamber of the row"
                )
                return None
            chamber = over[0]
        if chamber not in index:
            return None
        port = self.port(o, name)
        if port is None:
            self.bend(name, "left out", "unsized: a v1 hole needs its size")
            return None
        x = self.pos(o.x, "x", f"{name}.x")
        y = self.pos(o.y, "y", f"{name}.y")
        hole: dict[str, Any] = {"port": port, "chamber": index[chamber]}
        if roof_hole:
            cx, cy = self._centre(chamber)
            hole["wall"] = "roof"
            hole["along"] = _q(
                0.0 if x is None or cx is None else self.pick(sub(x, cx), f"{name}.x")
            )
            hole["across"] = _q(
                0.0 if y is None or cy is None else -self.pick(sub(y, cy), f"{name}.y")
            )
            unplaced = [
                axis
                for axis, q, c in (("along", x, cx), ("across", y, cy))
                if q is None or c is None
            ]
            where = (
                "at its place"
                if not unplaced
                else f"at the chamber's centre {' and '.join(unplaced)}"
            )
            unsaid = f"its place {' and '.join(unplaced)} isn't given: v1 puts it at 0"
            if face.startswith("flank"):
                self.bend(
                    name,
                    f"through the roof {where}",
                    f"it is in the roof's {face}; v1's roof holes go straight up"
                    + (f"; {unsaid}" if unplaced else ""),
                )
            elif unplaced:  # "at its place" only where its place is given (r3-12)
                self.bend(name, f"through the roof {where}", unsaid)
            return hole
        if face not in WALLS:
            self.bend(
                name, "left out", f"it is in {part}'s {face}; v1's holes are in walls or the roof"
            )
            return None
        foot = self.foot(name)
        if foot is None:
            self.bend(name, "left out", "its height isn't given; a v1 hole in a wall needs it")
            return None
        h = self.r.opening_height(name) if (o.height or o.diameter) is not None else None
        floor = self.floor_levels(chamber, self.chamber_part(chamber))[0][2]
        up = sub(foot, floor)
        if h is not None:
            from kilndesigner.design2.derive import add, const, mul
            from kilndesigner.units import Q_

            up = add(up, mul(h, const(Q_(0.5, ""))))
        if x is None and y is None:
            self.bend(name, "at its wall's middle", "its place along the wall isn't given")
        hole.update(
            wall=face,
            up=_q(self.pick(up, f"{name}'s height")),
            across=_q(self.across(chamber, face, x, y)),
        )
        return hole

    def holes_into_chambers(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any]:
        index = {n: i + 1 for i, (n, _) in enumerate(chambers)}
        out: dict[str, list[dict[str, Any]]] = {"stoke_holes": [], "air_inlets": []}
        keys = {"stoke-hole": "stoke_holes", "air-inlet": "air_inlets"}
        for name, o in self.parts(Opening):
            key = keys.get(str(self.word(o.role)))
            part, _ = self.host_face(o)
            if key is None or (
                part not in index and not isinstance(self.design.parts.get(part), Roof)
            ):
                continue
            self.used.add(name)
            hole = self.placed(name, o, index)
            if hole is not None:
                n = self.count(o, name) or 1
                out[key] += [hole] * n
                if n > 1:
                    self.bend(
                        name,
                        f"{n} holes at one place",
                        "v1 places each hole; the pattern's members aren't laid out",
                    )
        return {k: v for k, v in out.items() if v}

    def other_openings(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any] | None:
        """Salt ports and vents as v1's openings (Kiln.openings): their size, count and the wall,
        floor or roof they go through."""
        names = {n for n, _ in chambers}
        keys = {"salt-port": "salt_ports", "vent": "vents"}
        out: dict[str, list[dict[str, Any]]] = {}
        for name, o in self.parts(Opening):
            key = keys.get(str(self.word(o.role)))
            if key is None:
                continue
            self.used.add(name)
            part, face = self.host_face(o)
            if not part:
                self.bend(name, "left out", "its surface isn't given; v1 cuts holes in walls")
                continue
            host = self.design.parts.get(part)
            through = "roof" if isinstance(host, Roof) else face
            port = self.port(o, name)
            n = self.count(o, name)
            if port is None or n is None or (part not in names and not isinstance(host, Roof)):
                self.bend(
                    name, "left out", "unsized, uncounted, or not in a chamber's wall or roof"
                )
                continue
            if through not in (*WALLS, "roof", "floor"):
                self.bend(
                    name,
                    "left out",
                    f"it is in {part}'s {face}; v1's openings go through a wall, the floor or the "
                    "roof",
                )
                continue
            out.setdefault(key, []).append({"through": through, "port": port, "count": n})
            self.bend(
                name,
                f"{n} through the {through}",
                "the translation passes no places, so v1 spreads them evenly",
            )
        return out or None

    def spy_holes(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any] | None:
        index = {n: i + 1 for i, (n, _) in enumerate(chambers)}
        spies = [(n, o) for n, o in self.parts(Opening) if self.word(o.role) == "spy-hole"]
        holes: list[dict[str, Any]] = []
        for n, o in spies:
            self.used.add(n)
            hole = self.placed(n, o, index)
            if hole is not None:
                holes += [hole] * (self.count(o, n) or 1)
        if holes:
            return {"holes": holes}
        if spies:
            self.bend("the spy holes", "v1's default three in the door", "none could be placed")
            return None
        if any(g.role == "spy-hole" and g.kind == "none-drawn" for g in self.design.gaps):
            self.bend("spy holes", "none (count 0)", "the book draws none; v1 would cut three")
            return {"count": 0}
        self.bend("spy holes", "v1's default three in the door", "the design gives none")
        return None

    def draft(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any] | None:
        f = self.design.firing
        kinds = (f.draft.kinds or []) if f is not None else []
        v1 = next((k for k in kinds if k in ("cross", "down", "up")), None)
        if "none" in kinds and len(kinds) == 1:
            for n, _ in self.parts(Chimney) + self.parts(Flue) + self.parts(Damper):
                self.used.add(n)
            return None
        if v1 is None:
            v1 = "cross"
            self.bend(
                "firing.draft",
                "cross",
                "v1's drafts are cross, down and up; the design's is "
                f"{', '.join(kinds) or 'not given'}",
            )
        elif len(kinds) > 1:
            self.bend("firing.draft", v1, f"the design's draft is {', '.join(kinds)}; v1 takes one")
        out: dict[str, Any] = {"type": v1}
        exits = [(n, o) for n, o in self.parts(Opening) if self.word(o.role) == "exit-flue"]
        holes = [h for n, o in exits if (h := self.exit_holes(n, o, chambers)) is not None]
        if holes:
            out["exits"] = holes
            faces = {h["through"] for h in holes} - {"roof", "floor"}
            if len(faces) == 1:
                out["flue_wall"] = faces.pop()
        elif v1 != "up":
            self.bend("the exit flues", "v1's Ward's area at the back wall's foot", "not given")
        chimney = self.chimney(chambers)
        if chimney is not None:
            out.update(chimney)
        between = self.between(chambers)
        if between is not None:
            out["between"] = between
        elif len(chambers) > 1:
            self.bend("the flues between chambers", "Olsen's standard 4½ × 9 in", "not given")
        dampers = self.parts(Damper)
        for n, dmp in dampers:
            self.used.add(n)
            if any(m.states or m.at for m in dmp.members or []):  # B0.3, c2-3
                self.bend(
                    f"{n}.members",
                    "left out",
                    "v1's damper is one, over the chimney's one flue: what each member closes and "
                    "its own states aren't v1's",
                )
            form = self.word(dmp.form)
            kind = {"slot-shelf": "slot", "top-slab": "top", "stack-top": "top"}.get(str(form))
            if kind is not None and "damper" not in out:
                out["damper"] = {"kind": kind}
            else:
                self.bend(
                    n,
                    "v1's default damper",
                    f"a {form} damper; v1's damper is a slot or a slab on top",
                )
        chimneys = {n for n, _ in self.parts(Chimney)}
        for n, fl in self.parts(Flue):
            self.used.add(n)
            to_chimney = bool(set(named(fl.joins)) & chimneys) and self.word(fl.form) in (
                "connection",
                "throat",
                "duct",
                "tube",
            )
            if to_chimney and "connection" not in out:
                d = self.inner(n, fl.diameter, f"{n}.diameter")
                w = self.inner(n, fl.width, f"{n}.width")
                h = self.inner(n, fl.height if fl.height is not None else fl.depth, f"{n}.height")
                if d is not None:
                    out["connection"] = {"diameter": _q(d)}
                elif w is not None and h is not None:
                    out["connection"] = {"width": _q(w), "height": _q(h)}
                run = self.num(fl.length, f"{n}.length")
                if run is not None:
                    out["run_to_chimney"] = _q(run)
                if "connection" in out or run is not None:
                    continue
            self.bend(
                n,
                "left out",
                "v1's draft takes one connection to the chimney, its section and run; this flue "
                "isn't it or isn't sized",
            )
        return out

    def exit_holes(
        self, name: str, o: Opening, chambers: list[tuple[str, Chamber]]
    ) -> dict[str, Any] | None:
        self.used.add(name)
        port = self.port(o, name)
        n = self.count(o, name)
        if port is None or n is None:
            self.bend(name, "left out", "its size or count isn't given")
            return None
        part, face = self.host_face(o)
        host = self.design.parts[part]
        through = "roof" if isinstance(host, Roof) else face
        if through not in (*WALLS, "roof", "floor"):
            self.bend(name, f"through the {face} as v1's back", f"it is in {part}'s {face}")
            through = "back"
        hole: dict[str, Any] = {"through": through, "port": port, "count": n}
        if isinstance(o.pattern, Ring):
            places = self.ring(name, o.pattern, n, chambers[0][0])
            if places is not None:
                hole["places"] = places
                hole["count"] = len(places)
        elif isinstance(o.pattern, Row) and o.pattern.axis in ("x", "y"):
            places = self.row_places(name, o, o.pattern, n, chambers[0][0], through)
            if places is not None:
                hole["places"] = places
        elif isinstance(o.pattern, Between):  # c2-8: in the gaps between another's members
            places = self.between_places(name, o, o.pattern, chambers[0][0], through)
            if places is not None:
                hole["places"] = places
                hole["count"] = len(places)
        elif o.pattern is not None:
            self.bend(
                f"{name}.pattern",
                "spread evenly by v1",
                f"v1 places a row's, a ring's or a gap's members; a {o.pattern.type}'s are left "
                "to it",
            )
        elif o.pattern is None and (o.x is not None or o.y is not None):
            mx, my = self._centre(chambers[0][0])
            x = self.pos(o.x, "x", f"{name}.x")
            y = self.pos(o.y, "y", f"{name}.y")
            if mx is not None and my is not None and n == 1:
                dx = 0.0 if x is None else self.pick(sub(x, mx), f"{name}.x")
                dy = 0.0 if y is None else self.pick(sub(y, my), f"{name}.y")
                hole["places"] = [_place(through, dx, dy)]
        return hole

    def pitch(self, name: str, row: Row) -> float | None:
        """A row's pitch centre to centre, as v1 places its members (c3-1): a clear gap plus the
        members' size along the row, said; None where it isn't given."""
        where = f"{name}.pattern.pitch"
        try:
            q = self.r.pitch(name, row.pitch, row.axis, where)
        except NotGivenError:
            return None
        faces = self.one(row.pitch, where).faces
        if faces in ("clear", "not-stated"):
            self.bend(
                where,
                "centre to centre",
                f"its faces {faces}: v1 places members by their centres, the gap plus their size",
            )
        return self.pick(q, where)

    def row_places(
        self, name: str, o: Opening, row: Row, n: int, chamber: str, through: str = "floor"
    ) -> list[dict[str, str]] | None:
        """A row's members' places in v1's plan, from v1's own centre."""
        mx, my = self._centre(chamber)
        first = self.pos(row.first, row.axis, f"{name}.pattern.first")
        pitch = self.pitch(name, row)
        other = self.pos(
            o.y if row.axis == "x" else o.x, "y" if row.axis == "x" else "x", f"{name}'s place"
        )
        if mx is None or my is None or first is None or pitch is None:
            self.bend(f"{name}.pattern", "spread evenly by v1", "the row's place isn't given")
            return None
        start = self.pick(sub(first, mx if row.axis == "x" else my), f"{name}.pattern.first")
        across = (
            0.0
            if other is None
            else self.pick(sub(other, my if row.axis == "x" else mx), f"{name}'s place")
        )
        places: list[dict[str, str]] = []
        for i in range(n):
            u = start + i * pitch
            dx, dy = (u, across) if row.axis == "x" else (across, u)
            places.append(_place(through, dx, dy))
        return places

    def between_places(
        self, name: str, o: Opening, pattern: Between, chamber: str, through: str
    ) -> list[dict[str, str]] | None:
        """Members laid in the gaps between another's (c2-8) as v1's places, from v1's centre."""
        try:
            axis, centres = members.between_centres(self.r, f"{name}.pattern", pattern)
        except NotGivenError as e:
            self.bend(f"{name}.pattern", "spread evenly by v1", f"its gaps aren't placed ({e})")
            return None
        mx, my = self._centre(chamber)
        other = self.pos(o.y if axis == "x" else o.x, "y" if axis == "x" else "x", name)
        if mx is None or my is None:
            return None
        across = 0.0 if other is None else self.pick(sub(other, my if axis == "x" else mx), name)
        places: list[dict[str, str]] = []
        for c in centres:
            u = self.pick(sub(c, mx if axis == "x" else my), f"{name}'s gap")
            dx, dy = (u, across) if axis == "x" else (across, u)
            places.append(_place(through, dx, dy))
        return places

    def ring(self, name: str, ring: Ring, n: int, chamber: str) -> list[dict[str, str]] | None:
        """A ring's members' places in v1's plan: their centres (the radius to the point it
        reaches, moved to the centres by half a member's radial size), the members that aren't
        there left out."""
        radius = self.num(ring.radius, f"{name}.pattern.radius")
        if radius is None:
            return None
        o = self.design.parts[name]
        assert isinstance(o, Opening)
        reach = self.word(ring.radius_to)
        radial = self.num(
            o.diameter if o.diameter is not None else o.length, f"{name}'s radial size"
        )
        if reach in ("inner-face", "outer-face"):
            if radial is None:
                self.bend(
                    f"{name}.pattern.radius_to",
                    "the radius to the centres",
                    "the members' radial size isn't given",
                )
            else:
                radius += radial / 2 if reach == "inner-face" else -radial / 2
        elif reach != "centre":
            self.bend(
                f"{name}.pattern.radius_to",
                "the radius to the centres",
                f"which point the radius reaches is {reach or 'not given'}: the translator's "
                "choice",
            )
        phase = self.num(ring.phase, f"{name}.pattern.phase", "radian")
        if phase is None:
            phase = 0.0
            self.bend(
                f"{name}.pattern.phase",
                "the first on +x (the translator's choice)",
                "the ring's phase isn't given",
            )
        absent = {m.n for m in o.members or [] if m.not_given is not None}
        cx = self.pos(ring.x_centre, "x", f"{name}.pattern.x_centre")
        cy = self.pos(ring.y_centre, "y", f"{name}.pattern.y_centre")
        mx, my = self._centre(chamber)
        if cx is None or cy is None or mx is None or my is None:
            return None
        dx = self.pick(sub(cx, mx), f"{name}.pattern.x_centre")
        dy = self.pick(sub(cy, my), f"{name}.pattern.y_centre")
        places: list[dict[str, str]] = []
        for i in range(n):
            if i + 1 in absent:
                continue
            a = phase + 2 * math.pi * i / n
            x, y = dx + radius * math.cos(a), dy + radius * math.sin(a)
            places.append({"across": _q(-y), "along": _q(x)})
        if absent:
            self.bend(name, f"{len(places)} of its {n}", f"members {sorted(absent)} aren't there")
        return places

    def chimney(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any] | None:
        found = self.parts(Chimney)
        if not found:
            none = any(
                "chimney" in g.what.lower() and g.kind in ("none", "none-drawn")
                for g in self.design.gaps
            )
            self.bend(
                "the chimney",
                "v1's own, sized by its engine",
                "the design has none (its gaps say so)" if none else "the design gives no chimney",
            )
            return None
        name, c = found[0]
        for n, _ in found:
            self.used.add(n)
        floor = self.floor_levels(*chambers[0])[0][2]
        top = self.pos(c.z_top, "z", f"{name}.z_top")
        height: float | None = None
        if top is not None:
            height = self.pick(sub(top, floor), f"{name}'s height")
        elif c.height is not None and c.z_foot is not None:
            foot = self.pos(c.z_foot, "z", f"{name}.z_foot")
            h = self.qv(c.height, f"{name}.height")
            if foot is not None and h is not None:
                height = self.pick(sub(foot, floor), f"{name}'s foot") + self.pick(
                    h, f"{name}.height"
                )
        if height is None:
            self.bend(
                name,
                "left to v1, which sizes its own chimney",
                "its top isn't given and v1's chimney needs its height",
            )
            return None
        out: dict[str, Any] = {"height": _q(height)}
        sections = self.by_level(name, c)
        picks = [("inside", sections[0])] if sections else []
        if len(sections) > 1:
            picks.append(("top", sections[-1]))
        for slot, (key, s) in picks:
            where = f"{name}.sections.{key}"
            sizes = {
                f: self.meant(getattr(s, f), f"{where}.{f}") for f in ("diameter", "width", "depth")
            }
            sided = [
                f
                for f in ("width", "depth")
                if sizes[f] is not None
                and self.one(getattr(s, f), f"{where}.{f}").faces not in (None, "inside", "clear")
            ]
            if sided:  # A10, r2-22: a rectangular section's sides from its linings face by face
                self.bend(
                    f"{where} ({', '.join(sided)})",
                    "its inside, by its walls face by face",
                    "a rectangular chimney's width is taken less its right and left walls and its "
                    "depth less its front and back, each face's own lining at the section's level",
                )
            flues = self.flues(s, where)
            if sizes["diameter"] is not None:
                out[slot] = {"diameter": _q(sizes["diameter"] * math.sqrt(flues))}
            elif sizes["width"] is not None and sizes["depth"] is not None:
                out[slot] = {"width": _q(sizes["width"] * flues), "depth": _q(sizes["depth"])}
            if flues > 1 and slot in out:
                self.bend(
                    where,
                    f"one flue of {flues} flues' area",
                    "v1's chimney has one flue: the section is widened (a round one's diameter "
                    "by √count) to carry count × each flue's area",
                )
        if len(sections) > 2:
            self.bend(
                f"{name}.sections",
                "its foot's section and its top's, straight between",
                "v1's chimney has a foot and a top section",
            )
        through = "crown" if self.word(c.stands) in ("on-dome", "over-crown") else "beside"
        result: dict[str, Any] = {"chimney": out, "chimney_through": through}
        if len(found) > 1:
            result["chimneys"] = len(found)
            self.bend(
                "the chimneys", f"{len(found)} chimneys of {name}'s size", "v1's chimneys are alike"
            )
        return result

    def by_level(self, name: str, c: Chimney) -> list[tuple[str, ChimneySection]]:
        """A chimney's sections ordered by their levels (c1-18), never by the file: one without
        its level, among several, can't be ordered and is left out, said; a section held to the
        next level (a step), or with its own centre, is said, v1's chimney tapering straight
        from its foot's section to its top's about one centre."""
        sections = list((c.sections or {}).items())
        if len(sections) < 2:
            return sections
        placed: list[tuple[float, str, ChimneySection]] = []
        for key, s in sections:
            z = self.pos(s.z, "z", f"{name}.sections.{key}.z") if s.z is not None else None
            if z is None:
                self.bend(
                    f"{name}.sections.{key}",
                    "left out",
                    "its level (z) isn't given, so it can't be ordered by its height; v1's chimney "
                    "takes its foot's section and its top's",
                )
                continue
            lo, hi = _inches(z)
            placed.append(((lo + hi) / 2, key, s))
        placed.sort(key=lambda t: t[0])
        out = [(k, s) for _, k, s in placed]
        for k, s in out[:-1]:
            if self.word(s.to_next) == "holds":
                self.bend(
                    f"{name}.sections.{k}.to_next",
                    "tapering to the next",
                    "v1's chimney tapers straight from its foot's section to its top's: a step "
                    "isn't v1's",
                )
        if any(s.x_centre is not None or s.y_centre is not None for _, s in sections):
            self.bend(
                f"{name}.sections",
                "about the chimney's centre",
                "v1's chimney has one centre: a section's own isn't v1's",
            )
        return out

    def between(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any] | None:
        row = {n for n, _ in chambers}
        walls = {n: w for n, w in self.parts(Wall) if _within(w, row)}
        flues = [(n, o) for n, o in self.parts(Opening) if _part(o) in walls]
        sized = self.sized(flues)
        if not sized:
            return None
        n0, o0, port = sized[0]
        floors = [
            self.floor_levels(c, self.chamber_part(c))[0][2]
            for c in named(walls[_part(o0)].between)
        ]
        out: dict[str, Any] = {"count": self.count(o0, n0) or 1, "port": port}
        foot = self.foot(n0)
        if foot is not None:
            highest = max(floors, key=lambda q: _inches(q)[1])
            out["sill"] = _q(self.pick(sub(foot, highest), f"{n0}'s sill"))
        if len(walls) > 1:
            self.bend("the flues between chambers", f"{n0}'s in every wall", "v1 has one set")
        return out

    def runs(self) -> tuple[str, dict[str, Target]] | None:
        """The recorded firings (B0.7): v1 holds one firing, so it takes the typical one and says
        so; the others, and every log, are left out and said. The typical firing's own targets,
        where it gives them, are v1's (its path's prefix and its targets); else None."""
        f = self.design.firing
        if f is None:
            return None
        if f.log:
            self.bend(
                "firing.log", "left out", "a firing's log is its record, a check: v1 has none"
            )
        fuels = [f"firing.fuel.{k}" for k in f.fuel or {}]
        fuels += [
            f"firing.runs.{r}.fuel.{k}" for r, run in (f.runs or {}).items() for k in run.fuel or {}
        ]
        for where in fuels:  # B0.8: the fuel as the book gives it, a check on the fuel burned
            self.bend(
                where, "left out", "the fuel a firing used is a check, not an input: v1 has none"
            )
        took: tuple[str, dict[str, Target]] | None = None
        for key, run in (f.runs or {}).items():
            where = f"firing.runs.{key}"
            if key == f.typical:
                own = "its own targets" if run.targets else "the firing's own schedule"
                self.bend(
                    where,
                    "v1's firing",
                    f"the typical firing (firing.typical): v1 holds one firing, and takes {own}",
                )
                if run.targets:
                    took = (f"{where}.targets", run.targets)
            else:
                none = "" if f.typical else ", and none is named typical"
                self.bend(
                    where,
                    "left out",
                    f"a recorded firing, not the typical one{none}: v1 holds one firing",
                )
            if run.time is not None:
                self.bend(f"{where}.time", "left out", "a recorded firing's time is a check")
            if run.log:
                self.bend(
                    f"{where}.log", "left out", "a firing's log is its record, a check: v1 has none"
                )
        return took

    def firing(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any]:
        f = self.design.firing
        targets = (f.targets or {}) if f else {}
        prefix = "firing.targets"
        typical = self.runs()
        if typical is not None:
            prefix, targets = typical
        # a zone's end target (A6): the one with no during, or during the stage no other follows;
        # a target reached during an earlier stage (the hand-over) is the stage's, never v1's
        ends = end_targets(f.model_copy(update={"targets": targets})) if f else {}
        ending = {k for keys in ends.values() for k in keys}
        for key, t in targets.items():
            if key not in ending:
                self.bend(
                    f"{prefix}.{key}",
                    "left out",
                    f"a target during the stage {t.during}, which another stage follows: not "
                    f"{zone_of(t) or 'its zone'}'s end target, and v1 takes the firing's end",
                )
        last = last_stages(f) if f and f.stages else []
        cones: dict[str, str] = {}
        tops: dict[str, float] = {}
        for key in ends.pop(NO_ZONE, []):
            self.bend(
                f"{prefix}.{key}",
                "left out",
                "the zone it is for isn't given (B0.9): v1's targets are its chambers' or the "
                "kiln's",
            )
        all_conditional: list[str] = []
        for zone, keys in ends.items():
            for k in [k for k in keys if conditional(targets[k])]:
                self.bend(
                    f"{prefix}.{k}",
                    "left out",
                    f"a target under a condition, beside {zone}'s own (r3-11): v1's target holds "
                    "always",
                )
            always = [k for k in keys if not conditional(targets[k])]
            if keys and not always:
                all_conditional.append(zone)
            got = [(k, self.target_cone(k, targets[k], prefix)) for k in always]
            with_cone = [(k, c) for k, c in got if c is not None]
            temps = [
                (k, self.num(targets[k].temperature, f"{prefix}.{k}.temperature", "degF"))
                for k in always
            ]
            with_temp = [(k, x) for k, x in temps if x is not None]
            for k in always:
                if targets[k].hold is not None:
                    self.bend(f"{prefix}.{k}.hold", "left out", "v1 has no hold per chamber")
            if with_cone:
                key, cone = max(with_cone, key=lambda kc: cone_order(kc[1]))
                cones[zone] = cone
                # the hottest only where cones were compared with cones (r3-12)
                several = " the hottest of its end targets at their places," * (len(with_cone) > 1)
                self.bend(
                    f"{prefix}.{key}",
                    f"v1's cone {cone} for {zone}",
                    f"{zone}'s end target,{several} {self._why_end(targets[key], last)}",
                )
                coned = {k for k, _ in with_cone}
                for k, _ in with_temp:
                    if k not in coned:  # a temperature alone, never compared with a cone
                        self.bend(
                            f"{prefix}.{k}",
                            "left out",
                            f"v1 takes {zone}'s cone; a temperature isn't compared with a cone "
                            "without a cited chart",
                        )
            if with_temp:
                key, top = max(with_temp, key=lambda kx: kx[1])
                tops[zone] = top
                if not with_cone:
                    several = " the hottest of its end targets at their places," * (
                        len(with_temp) > 1
                    )
                    self.bend(
                        f"{prefix}.{key}",
                        f"v1's top temperature for {zone}",
                        f"{zone}'s end target,{several} {self._why_end(targets[key], last)}",
                    )
        out: dict[str, Any] = {}
        order = [cones.get(n, cones.get("kiln")) for n, _ in chambers]
        first = next((c for c in order if c is not None), None)
        top = next((tops[n] for n, _ in chambers if n in tops), tops.get("kiln"))
        if first is not None:
            out["cone"] = first
        elif top is not None:
            out["top_temperature"] = _q(top, "degF")
        elif all_conditional:  # say why none holds always (R5-7, r4-12)
            raise UntranslatableError(
                f"all of {', '.join(all_conditional)}'s end targets are conditional, so none "
                "holds always; model.py's firing needs one"
            )
        else:
            raise UntranslatableError(
                "no target cone or temperature is given; model.py's firing needs one"
            )
        if len(chambers) > 1 and len({c for c in order if c is not None}) > 1:
            out["chamber_cones"] = order
        if f is not None and f.time is not None:
            self.bend("firing.time", "left out", "a printed firing time is a check, not an input")
        hours = self.num(f.target_time, "firing.target_time", "hour") if f else None
        if hours is not None:
            out["target_time"] = _q(hours, "hour")
        setting = self.setting(chambers)
        if setting is not None:
            out["setting"] = setting
        return out

    def target_cone(self, key: str, t: Target, prefix: str = "firing.targets") -> str | None:
        """A target's one cone for v1: its value, or a band's nominal or hotter end (said)."""
        if t.cone is None:
            return None
        v = self.one(t.cone, f"{prefix}.{key}.cone")
        cone = v.value
        if cone is None and (v.least is not None or v.most is not None):
            cone = v.nominal or v.most or v.least
            why = "its nominal" if v.nominal else ("its hotter end" if v.most else "its given end")
            self.bend(f"{prefix}.{key}.cone", f"cone {cone}", f"a band of cones: v1 takes {why}")
        return None if cone is None else str(cone)

    @staticmethod
    def _why_end(t: Target, last: list[str]) -> str:
        if t.during is None:
            return "with no during"
        return f"during {t.during}, the stage no other follows ({', '.join(last)})"

    def setting(self, chambers: list[tuple[str, Chamber]]) -> dict[str, Any] | None:
        f = self.design.firing
        for key, s in ((f.settings or {}) if f else {}).items():
            if s.shelves is None:
                self.bend(
                    f"firing.settings.{key}",
                    "left out",
                    "its shelves aren't given (v1's setting is its shelves)",
                )
                continue
            sh = s.shelves
            nums = {
                "length": self.num(sh.length, f"firing.settings.{key}.shelves.length"),
                "width": self.num(sh.width, f"firing.settings.{key}.shelves.width"),
                "thickness": self.num(sh.thickness, f"firing.settings.{key}.shelves.thickness"),
            }
            per = self.count_of(sh.per_layer, f"firing.settings.{key}.shelves.per_layer")
            layers = self.count_of(sh.layers, f"firing.settings.{key}.shelves.layers")
            material = self.word(sh.material)
            if (
                any(v is None for v in nums.values())
                or per is None
                or layers is None
                or material is None
            ):
                self.bend(f"firing.settings.{key}", "left out", "its shelves aren't given in full")
                return None
            shelves = {k: _q(v) for k, v in nums.items() if v is not None}
            shelves.update(material=str(material), per_layer=str(per), layers=str(layers))
            out: dict[str, Any] = {"shelves": shelves}
            if s.posts is not None:
                p = s.posts
                post = {
                    k: self.num(getattr(p, k), f"firing.settings.{key}.posts.{k}")
                    for k in ("width", "depth", "height")
                }
                per_p = self.count_of(p.per_layer, f"firing.settings.{key}.posts.per_layer")
                mat = self.word(p.material)
                if (
                    all(v is not None for v in post.values())
                    and per_p is not None
                    and mat is not None
                ):
                    out["posts"] = {
                        **{k: _q(v) for k, v in post.items() if v is not None},
                        "material": str(mat),
                        "per_layer": per_p,
                    }
            ratio = self.num(s.ware_ratio, f"firing.settings.{key}.ware_ratio", "")
            if ratio is not None:
                out["ware_ratio"] = ratio
            if len(chambers) > 1:
                self.bend(f"firing.settings.{key}", "the kiln's setting", "v1 has one setting")
            return out
        return None

    def site(self) -> dict[str, Any] | None:
        s = self.design.site
        stood = self.stood()
        if s is None:
            if stood is not None:
                return stood
            self.bend("site", "v1's defaults (70 °F at sea level)", "no site is given")
            return None
        out: dict[str, Any] = {}
        if s.elevation is None and stood is not None:
            out.update(stood)
        for key, v1, unit in (
            ("ambient", "ambient", "degF"),
            ("coldest", "coldest_ambient", "degF"),
            ("elevation", "elevation", "ft"),
            ("electricity_price", "electricity_price", "USD/kWh"),
            ("propane_price", "propane_price", "USD/gallon"),
            ("natural_gas_price", "natural_gas_price", "USD/therm"),
            ("budget", "materials_budget", "USD"),
        ):
            v = self.num(getattr(s, key), f"site.{key}", unit)
            if v is not None:
                out[v1] = _q(v, unit)
        if s.ambient is None:
            self.bend(
                "site.ambient",
                "v1's default, 70 °F",
                "the site's usual air temperature isn't given",
            )
        if s.wood is not None:
            wood = self.wood(s.wood)
            if wood is not None:
                out["wood"] = wood
        for key in ("oil_price", "wood_price", "coal_price", "butane_price"):
            if getattr(s, key) is not None:
                self.bend(f"site.{key}", "left out", "v1's site has no field for it")
        return out or None

    def wood(self, w: Any) -> dict[str, Any] | None:
        """The user's own wood (c4-4), a fuel spec, as v1's site.wood: the dry wood's net heating
        value, the moisture on the wet basis and the firebox's efficiency, each as the user gives
        it, and the cord's weight and price where given. A value on another basis, or one v1
        needs that isn't given, leaves the wood out, said; a basis not said is taken as v1's,
        said."""
        where = "site.wood"
        hv = self.num(w.heating_value, f"{where}.heating_value", "MJ/kg")
        moisture = self.num(w.moisture, f"{where}.moisture", "percent")
        efficiency = self.num(w.firebox_efficiency, f"{where}.firebox_efficiency", "percent")
        needed = (("heating value", hv), ("moisture", moisture), ("firebox efficiency", efficiency))
        why = [f"its {n} isn't given; v1's wood needs it" for n, v in needed if v is None]
        basis, state = self.word(w.heating_value_basis), self.word(w.heating_value_state)
        if basis == "gross":
            why.append("its heating value is gross; v1's is net")
        if state not in (None, "dry"):
            why.append(f"its heating value is the {state} wood's; v1's is the oven-dry wood's")
        if self.word(w.moisture_basis) == "dry":
            why.append("its moisture is on the dry basis; v1's is on the wet")
        if why:
            self.bend(where, "left out", "; ".join(why))
            return None
        assert hv is not None
        assert moisture is not None
        assert efficiency is not None
        unsaid = [
            said
            for said, v in (
                ("its heating value as net", basis),
                ("of the oven-dry wood", state),
                ("its moisture on the wet basis", self.word(w.moisture_basis)),
            )
            if v is None
        ]
        if unsaid:
            self.bend(where, "v1's wood", f"its basis isn't said: v1 takes {', '.join(unsaid)}")
        out: dict[str, Any] = {
            "heating_value": _q(hv, "MJ/kg"),
            "moisture": _q(moisture, "percent"),
            "firebox_efficiency": _q(efficiency, "percent"),
        }
        cord = self.num(w.cord_weight, f"{where}.cord_weight", "lb/cord")
        if cord is not None:
            out["cord_weight"] = _q(cord, "lb/cord")
        price = self.num(w.price, f"{where}.price", "USD/cord")
        if price is not None and cord is not None:
            out["price"] = _q(price, "USD/cord")
        elif price is not None:
            self.bend(f"{where}.price", "left out", "v1's price per cord needs the cord's weight")
        return out

    def stood(self) -> dict[str, Any] | None:
        """A reference kiln's own elevation (c2-37), where the book gives it: v1's site's, the
        draft depending on it (p.140), said; and each variant that applies under a condition
        (c2-39), which v1 doesn't get: the design as written."""
        ref = self.design.reference
        for key, var in self.design.variants.items():
            if var.applies is not None:
                self.bend(
                    f"variants.{key}",
                    "the design as written",
                    f"it applies under a condition ({var.applies.says}); v1 gets one design",
                )
        if ref is None or ref.elevation is None:
            return None
        feet = self.num(ref.elevation, "reference.elevation", "ft")
        if feet is None:
            return None
        self.bend(
            "reference.elevation",
            f"v1's site elevation, {_q(feet, 'ft')}",
            "the reference kiln stood there, and its draft depends on it (p.140)",
        )
        return {"elevation": _q(feet, "ft")}

    def shell(self) -> dict[str, Any] | None:
        found = self.parts(Shell)
        if not found:
            return None
        name, s = found[0]
        self.used.add(name)
        finish = self.word(s.finish)
        v1 = {
            "painted": "painted",
            "oxidised-steel": "oxidised_steel",
            "rolled-steel-sheet": "rolled_steel_sheet",
        }.get(str(finish))
        if v1 is None:
            self.bend(
                f"{name}.finish",
                "v1's default, oxidised steel",
                f"a {finish} finish; v1's are painted, oxidised or rolled steel",
            )
            return None
        return {"finish": v1}


def _equal(a: Q, b: Q) -> bool:
    lo, hi = _inches(sub(a, b))
    return abs(lo) < EPS and abs(hi) < EPS


def _validate(doc: dict[str, Any]) -> tuple[Kiln | None, str | None]:
    try:
        return Kiln.model_validate(doc), None
    except ValidationError as e:
        return None, "; ".join(str(err["msg"]) for err in e.errors())


def translate(design: Design) -> Translation:
    """The design as today's Kiln, with every approximation; or a refusal with its reason."""
    t = _Translator(design)
    try:
        doc = t.kiln()
    except UntranslatableError as e:
        return Translation(design.name, None, str(e), tuple(dict.fromkeys(t.bent)), None)
    except OpenConflictError as e:  # met outside the resolver, where no reading can be taken
        why = f"{e}: model.py needs one value there, and the translation can't take one"
        return Translation(design.name, None, why, tuple(dict.fromkeys(t.bent)), None)
    except ValueError as e:  # the design's arithmetic, or a value v1 needs (R5-10): refused
        why = (
            f"{e}: model.py needs it, and the design doesn't give it"
            if isinstance(e, NotGivenError)
            else f"its arithmetic can't be carried for v1 ({e})"
        )
        return Translation(design.name, None, why, tuple(dict.fromkeys(t.bent)), None)
    kiln, why = _validate(doc)
    loading = doc.get("loading", {})
    if (
        kiln is None
        and why is not None
        and "door" in why
        and ("opening" in loading or loading.get("face") != "front")
    ):
        t.bend(
            "the door",
            "the chamber's whole front wall",
            f"model.py refused the door as translated ({why}); the translation moves it",
        )
        doc = {**doc, "loading": {k: v for k, v in loading.items() if k != "opening"}}
        doc["loading"]["face"] = "front"
        kiln, why = _validate(doc)
    bent = tuple(dict.fromkeys(t.bent))  # each approximation once, in the order made
    if kiln is None:
        return Translation(design.name, None, f"model.py refuses it: {why}", bent, doc)
    return Translation(design.name, kiln, None, bent, doc)


__all__ = ["Approximation", "Translation", "UntranslatableError", "translate"]

_ = (BagWall,)
