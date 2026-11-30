"""Values and their sources (ADR 0018).

Every value in a design is a ``Sourced`` value. It is exactly one of:

- a point (``value``);
- a band (``least`` and ``most``, or one of them alone), with the point a single-number check takes
  (``nominal``, and ``nominal_why``) and, where its ends come from different sources, a source for
  each end (``least_source``, ``most_source``, ``nominal_source``); an "up to" band (its most
  alone) has its least not given, never −inf: where the quantity can't be negative, the design
  says so by giving its least, 0, with that end's own source (c1-11);
- a derivation (``derive``): an expression over other values, never a stored number;
- ``same_as``: the same as another value, by path, with this value's own status for the identity
  ("taken as", "duplicated", "drawn the same"); on any value, words included (a material, a
  choice: the word it names, of this value's kind, never evaluated, c1-9);
- ``solve``: a value the tool finds on each run, by a named rule, never stored (revision 3, A5);
- two or more readings side by side, one marked ``taken``, or none where the record leaves the
  conflict open (an open conflict, naming the question that would settle it): every reader is
  shown every reading, and one that needs a single value refuses, naming the conflict; a reading
  may itself be not given;
- ``not_given``, with what is known of it (and the values it may be, ``candidates``).

A band is always uncertainty about one value, never a range of choices: a range the tool accepts is
``accepts``, and a value each user sets is an ``input``.

Where it came from travels with it (``Source``): a status from a closed list, and what that status
needs (revision 3, A1): a printed value its page and words; a scaled one its figure, the value it
was scaled against and its spread; a drawn one what is drawn; a derived one its derivation (with its
rule where it uses a rule of thumb's constant); an inferred one what it rests on and why; an assumed
one its basis (a rule whose condition the kiln meets, a borrowed value that resolves, or the owner's
answer); the owner's an answer key; a proposal its rule or run. A source may await a check
(``confirm``) and cite the fact ledger's rows (``ledger``). A design-level ``sources`` table holds
source blocks cited by key (``src: fig-8-11``).

A plain value written with its unit (``width: 8 ft``) is the user's own choice, status ``user``.

The kinds of fields (revision 3, "rules that follow from the types"): every length field's type
says which qualifiers it takes and the rule that applies each (``Takes``); every field with a
default says what reference mode asks of it (``addressed``, ``absent``, ``presentation``); every
field of prose is marked ``Prose``; and a field that would otherwise force a value the book
doesn't give takes a ``Gap`` (B0.9).

Units have kinds that never slip into each other: a length, an **angle** (degree, radian), a
**ratio** (a rise over a run: ``33 percent``, ``5:12``, ``2.75 in/ft``; an angle written for a
ratio is converted with tan), a **share** (a part of a whole, 0 to 100 %). Nothing here calls the
engine: a value's checks are about the value and its record only.
"""

from __future__ import annotations

import ast
import datetime
import math
import re
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Self, get_args, get_origin

import pint
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    GetJsonSchemaHandler,
    PrivateAttr,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from pydantic.json_schema import JsonSchemaValue
from pydantic_core import core_schema

from kilndesigner.units import (
    Q_,
    Length,
    QuantityField,
    UnitError,
    format_quantity,
    parse_quantity,
)

type Status = Literal[
    "printed", "scaled", "drawing", "derived", "assumed", "inferred", "owner", "user", "proposed"
]
"""Where a value comes from, and what each needs (A1):

- printed: printed in the book: its page and its words as printed (``printed``), its figure where
  the words are in one;
- scaled: scaled off a figure: its page and figure, the value it was scaled against (``against``,
  a path or key) and its spread (a band, or ``spread``);
- drawing: read off a drawing with no scale (a shape, a side, a count of drawn things): its page,
  figure and what is drawn (``drawn``);
- derived: worked by exact arithmetic from other values (``derive``; with its ``rule`` where it
  uses a rule of thumb's constant);
- assumed: an assumption with a basis: a rule (``rule``: its page, words and the condition this
  kiln meets), a borrowed value that resolves (``borrowed``), or the owner's answer (``owner``); a
  reason alone isn't a basis, and where there is none the value is not given;
- inferred: inferred from the built kiln or its figures: what it rests on (``evidence``) and why;
- owner: the owner's recorded answer or estimate (``owner``, an answer that resolves);
- user: the user's own choice (a plain value);
- proposed: a value the tool proposed and the user kept: its rule (``rule``) or run (``run``)."""

STATUS_RANK: dict[str, int] = {
    "owner": 0,
    "printed": 1,
    "scaled": 2,
    "drawing": 3,
    "derived": 3,
    "inferred": 4,
    "assumed": 5,
    "proposed": 5,
    "user": 6,
    "not given": 7,
}
"""How the statuses rank when readings disagree (11-18-26-designs.md, rule 1): the owner's answers
stand, then printed over scaled over drawn over assumed. A value's rank (``reference.rank``) is the
weaker of its own status's and its inputs'; ``derived`` alone (exact arithmetic) takes its
inputs'; a value resting on one not given ranks not given."""

type ReadingFlag = Literal["sure", "uncertain", "flagged"]
type Basis = Literal[
    "printed-range", "scaled-spread", "owner-band", "type-range", "assumed-range", "derived-range"
]
type Faces = Literal[
    "inside",
    "outside",
    "over-wall",
    "outer-to-inner",
    "inner-to-outer",
    "centres",
    "clear",
    "arrow-tips",
    "not-stated",
]
"""Which faces a dimension runs between, by the rule its field's type gives (``Takes``): on a part's
size, ``inside``, ``outside`` (less its walls at both ends), ``inner-to-outer`` and
``outer-to-inner``, ``centres`` (less half of each), ``not-stated`` (the band between inside and
outside); on a pitch, ``centres`` or ``clear`` (plus the members' size along the pattern) or
``not-stated``; on a section, ``inside``, ``clear``, ``outside``, ``centres``, ``not-stated``; on an
opening's size, ``inside`` or ``clear`` (its clear opening). A size measured over a wall to the next
part names that wall at its end (``ends``). Any other is refused by the field's type."""

type Measured = Literal[
    "level", "plumb", "along-floor", "along-slope", "arc", "chord", "not-stated"
]
"""How a length runs: ``level`` and ``plumb`` as the frame's axes; ``along-floor`` along its
part's sloping floor (a single stretch with its fall), ``along-slope`` along the kiln's climb;
``arc`` or ``chord`` round a ring. A length measured otherwise than the field reads it is converted
by its type's rule, and refused where its type has none."""

type End = str
"""What one end of a size is measured to (B0.11), applied as named (``derive.Resolver.end``):
``inner`` (the part's inside face: as is), ``outer`` (its outside face: less its own wall there,
or the roof's lining where the roof springs from the floor there), ``centre`` (the middle of its
own wall there: less half of it), ``open`` (an open end, nothing there: as is), ``step`` (a step of
the floor: as is), ``not-stated`` (the band between its inner and its outer face), or a named Wall
part standing at that end (its far face: less its thickness). An end not named is its inner face.
Nothing is found by its place: a size measured over a Wall part names it."""

ENDS = frozenset({"inner", "outer", "centre", "open", "step", "not-stated"})

type NotGivenKind = Literal[
    "not-printed",
    "drawn-unsized",
    "not-drawn",
    "none-drawn",
    "none",
    "hidden",
    "illegible",
    "not-scalable",
    "optional",
    "undecided",
    "user-sets",
]
"""What is known of a value or part the book doesn't give: not printed; drawn but not sized; not
drawn; the figures draw none; ``none``: the book says or shows there is none (with its source);
``hidden``: present but out of sight; illegible; drawn but no scale holds; optional;
``undecided``: the owner hasn't decided it yet (with the owner's record, ``owner``);
``user-sets``: a template's input with no starting value, each user's to set (R5-9)."""

type OwnerKind = Literal["answer", "estimate", "instruction"]

NAME = r"^[a-z][a-z0-9-]*$"
"""Names of parts, datums, sources, answers, readings, stages, questions and variants: a letter
first, then lower case, digits and hyphens (a name never reads as a quantity)."""

LEDGER_ROW = r"^[a-z][a-z0-9-]*#[1-9][0-9]*$"
"""A fact ledger's row as a source cites it (A11): the kiln's ledger, by its file's name, and the
row's number, ``kitade-tojilo#17``."""

FUNCTIONS = frozenset(
    {"tan", "atan", "sqrt", "cbrt", "min", "max", "floor", "ceil", "round", "least", "most"}
)
MATH_CONSTANTS = frozenset({"pi"})
"""Built-in mathematical constants a derivation may name without a constant input (r5a-7)."""
"""The functions a derivation may call (``derive.py`` evaluates them, checking their kinds):
``cbrt``, a cube root; ``floor``, ``ceil`` and ``round`` of a number, or of a quantity to a
multiple of a step (``ceil(w, half)``); ``least`` and ``most`` of a band, its ends (an end a band
doesn't give is refused, never infinite). ``**`` raises to a whole number or a sourced constant's
power (c3-8, c1-11). A count worked out is whole (floor, ceil or round it)."""

_RATIO = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*:\s*([0-9]*\.?[0-9]+)\s*$")
_CONE = re.compile(r"^(0[0-9]{1,2}|[0-9]{1,2})$")


class NotGivenError(ValueError):
    """A value the design says is not given (or leaves out), reached where a number is needed."""


class OpenConflictError(NotGivenError):
    """A value whose readings none is taken (an open conflict, B0.1), reached where one value is
    needed: the reader refuses, naming the conflict, its readings and its question."""

    def __init__(self, value: Sourced[Any], where: str | None = None) -> None:
        self.value = value
        self.where = where
        ids = ", ".join(r.id for r in value.readings or [])
        said = f"{where}: " if where else ""
        super().__init__(
            f"{said}an open conflict, none of its readings taken ({ids}; question "
            f"{value.question}): a reader that needs one value can't choose among them"
        )


# ---- the kinds of fields ----------------------------------------------------------------------


class _Prose:
    """Field metadata: words for people (reasons, notes, what is known), checked for what isn't a
    source of the kiln (A1), never read as a quantity."""

    def __repr__(self) -> str:
        return "PROSE"


PROSE = _Prose()
Prose = Annotated[str, PROSE]
"""A field of prose (``says``, ``reason``, ``why``, ``fact``, ``note``...)."""


@dataclass(frozen=True)
class Takes:
    """What a length field's qualifiers mean (A2): the ``faces`` and ``measured`` its type accepts,
    each applied by the rule its kind names (``derive.py``), and whether it may name its ends
    (B0.11). A qualifier the type has no rule for is refused when the design is read, on the value
    and on each of its readings.

    The kinds and their rules:

    - ``size``: a part's own size between its walls (a chamber's, a firebox's, a station's): faces
      as ``Faces`` says, ``ends`` per end; measured ``level``, ``along-floor`` (its one sloping
      stretch, levelled), ``along-slope`` (levelled by the climb), ``not-stated`` (the band);
    - ``section``: a flue's or a chimney's section: inside, clear, outside, centres, not-stated
      (less the walls on its own faces, at its level);
    - ``opening``: an opening's clear size: inside, clear, not-stated (as is: an opening has no
      walls of its own);
    - ``within``: a size laid between its host's walls (a grate's, an ash pit's, a roof station's
      span): inside (as is), outside (less the host's walls at both ends), not-stated (the band);
      measured level, along-floor, not-stated;
    - ``pitch``: a pattern's spacing: centres (as is), clear (plus the members' size along it),
      not-stated (the band between); measured level, along-slope, arc, chord, not-stated;
    - ``gap``: the clear gap between a pattern's members (a grate's bars'): clear (as is), centres
      (less the members' size along it), not-stated (the band between); measured as a pitch;
    - ``distance``: a position's distance (``Offset.by``): measured level, plumb, along-slope (an x
      distance levelled by the climb), not-stated;
    - ``height``: a plumb height: measured plumb;
    - ``plain``: a thickness, a radius, a bar's size: no qualifier."""

    kind: Literal[
        "size", "section", "opening", "within", "pitch", "gap", "distance", "height", "plain"
    ]
    faces: frozenset[str] = frozenset()
    measured: frozenset[str] = frozenset()
    ends: bool = False

    def check(self, v: Any, where: str = "") -> None:
        values = [v, *(getattr(v, "readings", None) or [])]
        for r in values:
            faces = getattr(r, "faces", None)
            measured = getattr(r, "measured", None)
            if faces is not None and faces not in self.faces:
                if faces == "over-wall" and self.ends:
                    raise ValueError(
                        "faces over-wall: name the wall the size runs over at that end (ends: "
                        "{back: <the wall part>}), so nothing is found by searching positions"
                    )
                allowed = ", ".join(sorted(self.faces)) or "none"
                raise ValueError(
                    f"faces {faces} on a {self.kind}: its type takes {allowed} (each with its rule)"
                )
            if measured is not None and measured not in self.measured:
                allowed = ", ".join(sorted(self.measured)) or "none"
                raise ValueError(f"measured {measured} on a {self.kind}: its type takes {allowed}")
            if getattr(r, "ends", None) is not None:
                if not self.ends:
                    raise ValueError(f"ends on a {self.kind}: only a part's size names its ends")
                if faces is not None:
                    raise ValueError("give a size's faces or its ends, not both")

    def __get_pydantic_core_schema__(
        self, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        def after(v: Any) -> Any:
            if v is not None:
                self.check(v)
            return v

        return core_schema.no_info_after_validator_function(after, handler(source))


@dataclass(frozen=True)
class Runs:
    """Which way a length runs (B0.11, A2), so its ends and its resolved meaning follow from its
    type: along the frame's x (its ends its part's front and back) or across it in y (its right and
    left); along its part's axis or across it (a firebox's or a flue's; a grate's and an ash pit's,
    their firebox's); along a roof's span; along its pattern's axis (a row's pitch); or round (a
    diameter, whose ends are its one wall). A length whose type says none runs along no axis of the
    frame (a ring's pitch, a bar's spacing): nothing it carries is levelled."""

    way: Literal["x", "y", "axis", "across", "span", "pattern", "round"]


ALONG_X = Runs("x")
ACROSS_Y = Runs("y")
ALONG_AXIS = Runs("axis")
ACROSS_AXIS = Runs("across")
ALONG_SPAN = Runs("span")
ALONG_PATTERN = Runs("pattern")
ROUND = Runs("round")

_SIZE_FACES = frozenset(
    {"inside", "outside", "inner-to-outer", "outer-to-inner", "centres", "not-stated"}
)
SIZE = Takes(
    "size",
    _SIZE_FACES,
    frozenset({"level", "along-floor", "along-slope", "not-stated"}),
    ends=True,
)
SECTION = Takes(
    "section",
    frozenset({"inside", "clear", "outside", "centres", "not-stated"}),
    frozenset({"level", "plumb"}),
)
OPENING = Takes(
    "opening", frozenset({"inside", "clear", "not-stated"}), frozenset({"level", "plumb"})
)
WITHIN = Takes(
    "within",
    frozenset({"inside", "outside", "not-stated"}),
    frozenset({"level", "along-floor", "not-stated"}),
)
PITCH = Takes(
    "pitch",
    frozenset({"centres", "clear", "not-stated"}),
    frozenset({"level", "along-slope", "arc", "chord", "not-stated"}),
)
PITCH_LINE = Takes("pitch", PITCH.faces, frozenset({"level", "along-slope", "not-stated"}))
"""A pitch along an axis of the frame (a row's, a grid's): measured round no ring."""
GAP = Takes("gap", PITCH.faces, PITCH.measured)
DISTANCE = Takes("distance", measured=frozenset({"level", "plumb", "along-slope", "not-stated"}))
HEIGHT = Takes("height", measured=frozenset({"plumb"}))
PLAIN = Takes("plain")
TAKES = (SIZE, SECTION, OPENING, WITHIN, PITCH, PITCH_LINE, GAP, DISTANCE, HEIGHT, PLAIN)

QUALIFIER_RULES: dict[str, dict[str, str]] = {
    "size": {
        "inside": "as written",
        "outside": "less the part's own walls at both ends",
        "inner-to-outer": "less the wall at its far end",
        "outer-to-inner": "less the wall at its near end",
        "centres": "less half of each end's wall",
        "not-stated": "the band from inside to outside",
        "level": "as written",
        "along-floor": "levelled by its one sloping stretch's fall",
        "along-slope": "levelled by the kiln's climb",
    },
    "section": {
        "inside": "as written",
        "clear": "as written",
        "outside": "less the part's walls on both faces, at the section's level",
        "centres": "less one wall",
        "not-stated": "the band from inside to outside",
        "level": "as written",
        "plumb": "as written",
    },
    "opening": {
        "inside": "as written",
        "clear": "as written",
        "not-stated": "as written: an opening has no walls of its own",
        "level": "as written",
        "plumb": "as written",
    },
    "within": {
        "inside": "as written",
        "outside": "less the host's walls at both ends",
        "not-stated": "the band from inside to outside",
        "level": "as written",
        "along-floor": "levelled by the host's sloping stretch",
    },
    "pitch": {
        "centres": "as written",
        "clear": "plus the members' size along the pattern",
        "not-stated": "the band from clear to centres",
        "level": "as written",
        "along-slope": "levelled by the kiln's climb",
        "arc": "round the ring, as written",
        "chord": "the chord converted to its arc on the ring's radius",
    },
    "gap": {
        "clear": "as written",
        "centres": "less the members' size along the pattern",
        "not-stated": "the band from centres less the members to clear",
        "level": "as written",
        "along-slope": "levelled by the kiln's climb",
        "arc": "round the ring, as written",
        "chord": "the chord converted to its arc on the ring's radius",
    },
    "distance": {
        "level": "as written",
        "plumb": "as written",
        "along-slope": "levelled by the kiln's climb",
        "not-stated": "the band from level to along the slope",
    },
    "height": {"plumb": "as written"},
    "plain": {},
}
"""The rule applying each qualifier a length's type accepts (A2), by the type's kind: the test
enumerates every length field and asserts each qualifier it takes has its rule here. ``not-stated``
as ``measured`` is a band between the readings it may be, on every kind that takes it."""


def addressed(
    description: str = "",
    *,
    when: str | None = None,
    group: str | None = None,
    default: Any = None,
    **kw: Any,
) -> Any:
    """A field a consumer reads, so reference mode asks it on every part where it applies: a value,
    or not_given (A3). ``when`` limits where it applies (``'plan=rectangle'``,
    ``'form=vault|dome'``, ``'axis!=none'``, conditions joined by ``&``); ``group`` names fields one
    of which addresses the same thing (``x_from`` or ``x_centre``)."""
    extra: dict[str, Any] = {"reference": "addressed"}
    if when:
        extra["when"] = when
    if group:
        extra["group"] = group
    return Field(default=default, description=description, json_schema_extra=extra, **kw)


def absent(description: str, means: str, *, default: Any = None, **kw: Any) -> Any:
    """A field whose absence is itself the record's statement, ``means`` (a relation to no other
    part, no member differing from its pattern): a fact, never a default standing for a value.
    ``default_factory`` stands for an empty container or an empty record."""
    if "default_factory" in kw:
        return Field(
            description=description,
            json_schema_extra={"reference": "absent", "means": means},
            **kw,
        )
    return Field(
        default=default,
        description=description,
        json_schema_extra={"reference": "absent", "means": means},
        **kw,
    )


def presentation(description: str = "", *, default: Any = None) -> Any:
    """A field no consumer reads: words for people, the order something is shown in."""
    return Field(
        default=default, description=description, json_schema_extra={"reference": "presentation"}
    )


def reference_rule(info: Any) -> dict[str, Any] | None:
    """A field's reference-mode rule (``addressed``, ``absent``, ``presentation``), from its
    metadata."""
    extra = getattr(info, "json_schema_extra", None)
    if isinstance(extra, dict) and "reference" in extra:
        return dict(extra)  # pyright: ignore[reportUnknownArgumentType]
    return None


def markers(annotation: Any) -> list[Any]:
    """Every metadata object in a field's annotation, through unions, lists, dicts and aliases."""
    out: list[Any] = []
    seen: set[int] = set()

    def walk(t: Any) -> None:
        if id(t) in seen:
            return
        seen.add(id(t))
        value = getattr(t, "__value__", None)  # a `type X = ...` alias
        if value is not None and type(t).__name__ == "TypeAliasType":
            walk(value)
            return
        args = get_args(t)
        if get_origin(t) is Annotated:
            out.extend(args[1:])
            walk(args[0])
            return
        for a in args:
            walk(a)

    walk(annotation)
    return out


def takes_of(annotation: Any) -> Takes | None:
    found = [m for m in markers(annotation) if isinstance(m, Takes)]
    return found[0] if found else None


def runs_of(annotation: Any) -> Runs | None:
    found = [m for m in markers(annotation) if isinstance(m, Runs)]
    return found[0] if found else None


def field_type(info: Any) -> Any:
    """A field's annotation with its markers (pydantic moves a required field's ``Annotated``
    markers to its metadata), for ``takes_of``, ``runs_of`` and ``is_prose``."""
    metadata = list(getattr(info, "metadata", None) or [])
    return Annotated[info.annotation, *metadata] if metadata else info.annotation


def is_prose(annotation: Any) -> bool:
    return any(m is PROSE for m in markers(annotation))


def is_angle(q: pint.Quantity) -> bool:
    """Whether a quantity is an angle (its root unit the radian), not a plain ratio or share."""
    return q.check("[]") and "radian" in str(q.to_root_units().units)


class _KindField:
    """Pydantic metadata for a dimensionless kind (an angle, a ratio, a share), written as text."""

    name = "number"
    example = "1"

    def validate(self, value: Any) -> pint.Quantity:  # pragma: no cover - each kind overrides
        raise NotImplementedError

    def _quantity(self, value: Any) -> pint.Quantity:
        if isinstance(value, pint.Quantity):
            return value
        if isinstance(value, bool):
            raise UnitError(f"{value!r} is not a {self.name}")
        if isinstance(value, int | float):
            return Q_(float(value), "")
        if isinstance(value, str):
            m = _RATIO.match(value)
            if m is not None:
                run = float(m.group(2))
                if run == 0:
                    raise UnitError(f"{value!r}: a ratio's run can't be 0")
                return Q_(float(m.group(1)) / run, "")
            try:
                return Q_(float(value), "")
            except ValueError:
                return parse_quantity(value)
        raise UnitError(f"{value!r} is not a {self.name}")

    def __get_pydantic_core_schema__(
        self, source: type[Any], handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.no_info_plain_validator_function(
            self.validate,
            serialization=core_schema.plain_serializer_function_ser_schema(format_quantity),
        )

    def __get_pydantic_json_schema__(
        self, schema: core_schema.CoreSchema, handler: GetJsonSchemaHandler
    ) -> JsonSchemaValue:
        return {"type": "string", "description": f"A {self.name}, for example '{self.example}'"}


class AngleField(_KindField):
    """An angle: degree or radian. A percent or a plain number is refused: it isn't an angle."""

    name = "angle"
    example = "30 degree"

    def validate(self, value: Any) -> pint.Quantity:
        q = self._quantity(value)
        if not is_angle(q):
            raise UnitError(f"{value!r} is not an angle: write it in degree or radian")
        return q


class RatioField(_KindField):
    """A ratio: a rise over a run, as printed ('SLOPE 33%', '5:12', '2.75 in/ft', 0.33). An angle
    written for a ratio ('18.26 degree') is converted with tan, so a slope read as an angle and a
    slope read as a percent come to the same ratio. ``5:12`` is rise to run: a book's '3 TO 1
    SLOPE' (run first) is written '1:3', beside its printed words."""

    name = "ratio"
    example = "33 percent"

    def validate(self, value: Any) -> pint.Quantity:
        q = self._quantity(value)
        if not q.check("[]"):
            raise UnitError(f"{value!r} is not a ratio (a rise over a run)")
        if is_angle(q):
            angle = float(q.to("radian").magnitude)
            if not -math.pi / 2 < angle < math.pi / 2:
                raise UnitError(f"{value!r}: a slope's angle lies between −90 and 90 degree")
            return Q_(math.tan(angle) * 100, "percent")
        return q.to("percent")


class ShareField(_KindField):
    """A share: a part of a whole, 0 to 100 %. An angle is refused: it isn't a share."""

    name = "share"
    example = "25 percent"

    def validate(self, value: Any) -> pint.Quantity:
        q = self._quantity(value)
        if not q.check("[]") or is_angle(q):
            raise UnitError(f"{value!r} is not a share: write it as a percent")
        share = float(q.to("").magnitude)
        if not -1e-12 <= share <= 1 + 1e-12:
            raise UnitError(f"{value!r}: a share runs from 0 to 100 %")
        return q.to("percent")


Angle = Annotated[pint.Quantity, AngleField()]
Ratio = Annotated[pint.Quantity, RatioField()]
Share = Annotated[pint.Quantity, ShareField()]
Area = Annotated[pint.Quantity, QuantityField("[length] ** 2", "500 in**2")]
Volume = Annotated[pint.Quantity, QuantityField("[length] ** 3", "120 ft**3")]
Number = float
"""A plain number (a count that may be fractional: three and a half shovels, a quarter cord)."""


class _ConeName:
    def __call__(self, name: str) -> str:
        if not _CONE.match(name):
            raise ValueError(
                f"{name!r} isn't a cone's name: write it quoted, as '10', '06' or '022'"
            )
        return name


CONE = _ConeName()
Cone = Annotated[str, AfterValidator(CONE)]
"""A pyrometric cone's name, quoted ('022' to '01', then '1' to '42'), ordered as the series orders
them; its series (Orton, Seger) is the value's ``series`` (c3-15)."""


def is_cone(kind: Any) -> bool:
    return any(getattr(m, "func", None) is CONE for m in markers(kind))


def cone_order(name: str) -> int:
    """The series' order: 022 < 021 < ... < 01 < 1 < 2 < ... (a leading 0 counts down)."""
    return -int(name) if name.startswith("0") else int(name)


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


class OwnerAnswer(Spec):
    """The owner's answer a value rests on, applied exactly as given and never re-derived
    (11-18-26-designs.md, rule 6). ``answer`` and ``estimate`` stand only on a value of status
    owner; an ``instruction`` (how to fill a value the book doesn't give) may stand on any."""

    record: str = Field(min_length=1, description="Where it is recorded: '11-17-26-inputs.md §8'")
    date: datetime.date
    words: Prose = Field(min_length=1, description="The owner's words, as recorded")
    kind: OwnerKind = "answer"
    about: list[str] | None = Field(
        default=None,
        description="What it answers for: parts, or values and sources by path; a source citing "
        "it by key lies within one of them (r3-16). An instruction an assumption rests on names "
        "them, so an unrelated one is refused",
    )


class Borrowed(Spec):
    """A value taken from another kiln's design: the kiln, the path to its fact, and the value as
    that design gives it, which must equal what the path resolves to there (A4), so a correction to
    the source reaches every borrower or refuses it."""

    kiln: str = Field(min_length=1, description="The other kiln's design (its file's name)")
    value: Prose = Field(min_length=1, description="What was taken, as that design gives it")
    path: str | None = Field(default=None, description="The fact's path in that kiln's design")
    why: Prose = Field(
        min_length=1, description="Why: the book's words ('duplicated') or the design's"
    )


class RuleEntry(Spec):
    """A rule of thumb as printed (revision 4, R4-1), in the design's ``rules`` table, cited by
    key: its page (and figure), its words quoted as printed, its condition (what a kiln must be for
    the rule to apply, as the words give it), and, where the words print a range, the range
    (``least``, ``most``, as text: '4 in/ft', '9', a cone's name); where the words give a point
    of its own, that point (``nominal``). Each is a number the words print, read in every wording
    the book uses (``rules.py``, revision 5's R5-1). A value assumed on a ranged rule is the band,
    never a point chosen inside it."""

    page: str = Field(min_length=1, description="'p.296', 'pp.94–95', or a research file's section")
    figure: str | None = None
    words: Prose = Field(min_length=1, description="The rule's words, quoted as printed")
    condition: Prose = Field(
        min_length=1, description="What a kiln must be for the rule to apply, as its words give it"
    )
    least: str | None = Field(default=None, description="The range its words print: its least")
    most: str | None = Field(default=None, description="The range its words print: its most")
    nominal: str | None = Field(
        default=None, description="A point within the range that the rule's own words give"
    )

    @model_validator(mode="after")
    def _a_range_holds_its_point(self) -> Self:
        if self.nominal is not None and self.least is None and self.most is None:
            raise ValueError("a rule's nominal is a point of its range: give the range")
        return self


class Rule(Spec):
    """A rule of thumb a value rests on (revision 4, R4-1): the rule, by its key in the design's
    ``rules`` table or written inline (its page, its words quoted as printed, its condition, and
    its range where its words print one), how this kiln meets the rule's condition (``meets``,
    words for people) and the kiln's features the condition is checked against (``on``, revision
    5's R5-1: parts or paths, each resolving; a condition printing a range of a quantity is checked
    against each of them of that quantity). A condition alone is no basis, and a point chosen
    inside a printed range is no rule: the value is the band."""

    key: str | None = Field(default=None, description="A key of the design's rules table")
    page: str | None = None
    figure: str | None = None
    words: Prose | None = Field(default=None, description="The rule's words, quoted as printed")
    condition: Prose | None = Field(
        default=None, description="What a kiln must be for the rule to apply, as its words give it"
    )
    least: str | None = Field(default=None, description="The range its words print: its least")
    most: str | None = Field(default=None, description="The range its words print: its most")
    nominal: str | None = Field(
        default=None, description="A point within the range that the rule's own words give"
    )
    meets: Prose | None = Field(
        default=None, description="How this kiln meets the rule's condition, stated"
    )
    on: list[str] | None = Field(
        default=None,
        min_length=1,
        description="The kiln's features the rule's condition is checked against: parts, or "
        "paths to values, positions or faces, each resolving ('roof-1', 'chamber-1.width'); a "
        "condition printing a range of a quantity is checked against each of them of that "
        "quantity (R5-1)",
    )

    @model_validator(mode="after")
    def _by_key_or_inline(self) -> Self:
        inline = [
            f
            for f in ("page", "figure", "words", "condition", "least", "most", "nominal")
            if getattr(self, f) is not None
        ]
        if self.key is not None and inline:
            raise ValueError(
                f"a rule cited by key takes its {', '.join(inline)} from the rules table: give "
                "the key and how this kiln meets the rule (meets), or the rule inline"
            )
        return self


class Confirm(Spec):
    """A reading awaiting a check (A8): which check (a blind reading, a question's key). Written
    ``confirm: pending`` it names no check, which reference mode refuses."""

    pending: Prose | None = Field(
        default=None,
        min_length=1,
        description="The check it awaits: 'a blind reading of Fig 2-45', a question",
    )

    @model_validator(mode="before")
    @classmethod
    def _bare(cls, data: Any) -> Any:
        if data == "pending":
            return {}
        return data

    @property
    def check(self) -> str:
        return self.pending or "no check named"


class Solve(Spec):
    """A value the tool finds on each run (A5): the rule it is found by, what it is worked from and
    the check it must pass, in the owner's or user's words; the design never stores the number."""

    rule: Prose = Field(min_length=1, description="The rule: 'NEC 210.20(A): 125 % of the load'")
    src: str | None = Field(default=None, description="A key of the sources table: the rule's")
    page: str | None = None
    on: list[str] = Field(
        default_factory=list[str], description="The paths it is worked from (each resolves)"
    )
    until: Prose | None = Field(
        default=None, description="The check it must pass: 'the cold-day check passes'"
    )
    owner: OwnerAnswer | str | None = Field(
        default=None, description="The owner's or user's instruction, inline or by key"
    )


class Source(Spec):
    """Where a value (or a part, a stage, an event, a position) comes from: a status and what that
    status needs (see ``Status``), or ``src``, a block of the design's ``sources`` table, the fields
    given here added to it or replacing its own. A source with neither a status nor ``src`` is
    refused (an empty source isn't a source); a value with no source fields is the user's own."""

    status: Status | None = None
    src: str | None = Field(default=None, description="A key of the design's sources table")
    page: str | None = Field(default=None, description="'p.202', 'pp.116–117'")
    figure: str | None = Field(default=None, description="'Fig 8-11'")
    region: Prose | None = Field(default=None, description="The region of the page read")
    printed: Prose | None = Field(
        default=None,
        description="The label or words as printed, in the printed unit, before any conversion",
    )
    against: str | list[str] | None = Field(
        default=None,
        description="A scaled value's reference: the path or key of the sourced value (a printed "
        "dimension, a datum, a figure's scale among the constants) it was scaled against, one per "
        "axis where a drawing isn't drawn to one scale; its status bears on the value's rank",
    )
    spread: Prose | None = Field(default=None, description="How a scaled value's spread was found")
    drawn: Prose | None = Field(
        default=None, description="A drawing's value: what is drawn that gives it"
    )
    reading: ReadingFlag | None = None
    reason: Prose | None = Field(default=None, description="Why (never a basis alone)")
    rule: Rule | None = Field(
        default=None,
        description="The rule of thumb it rests on, with the condition this kiln meets",
    )
    evidence: list[str] | None = Field(
        default=None, description="An inference's: the paths or sources keys it rests on"
    )
    run: Prose | None = Field(default=None, description="A proposal's: the run that proposed it")
    owner: OwnerAnswer | str | None = Field(
        default=None, description="The owner's answer, inline or by key in the design's answers"
    )
    borrowed: Borrowed | list[Borrowed] | None = None
    approx: bool | None = Field(
        default=None, description="Printed as approximate ('about', 'roughly', 'some')"
    )
    confirm: Confirm | None = Field(default=None, description="A check it awaits (A8)")
    read_by: str | None = None
    read_on: datetime.date | None = None
    findings: list[str] | None = Field(
        default=None, description="The review's findings it rests on: 'g1-2', 'g5-adv-3'"
    )
    ledger: list[Annotated[str, Field(pattern=LEDGER_ROW)]] | None = Field(
        default=None,
        min_length=1,
        description="The fact ledger's rows it is entered from, each '<kiln>#<n>' "
        "('kitade-tojilo#17'); the audit checks each against its row (A11)",
    )
    note: Prose | None = None

    @model_validator(mode="after")
    def _a_source_says_its_status(self) -> Self:
        if self.ledger is not None and len(set(self.ledger)) != len(self.ledger):
            twice = sorted({r for r in self.ledger if self.ledger.count(r) > 1})
            raise ValueError(f"it cites the ledger's {', '.join(twice)} twice")
        if isinstance(self, Valued) or self.status is not None or self.src is not None:
            return self
        raise ValueError(
            "a source says its status (or cites a block of the sources table, src): an empty "
            "source isn't a source"
        )


SOURCE_FIELDS = frozenset(Source.model_fields) - {"status", "src", "note"}
"""The fields that say where a value comes from: given on a value, its status (or src) is too."""


class NotGiven(Spec):
    """A value or part the book doesn't give, with what is known of it: never a silent default.
    ``candidates``: the values it may be, none chosen (a side, not said: [left, right])."""

    kind: NotGivenKind
    says: Prose | None = Field(default=None, description="What is known of it")
    page: str | None = None
    figure: str | None = None
    candidates: list[Any] | None = Field(
        default=None, min_length=2, description="The values it may be, none chosen"
    )
    owner: OwnerAnswer | str | None = Field(
        default=None,
        description="The owner's words on it: an instruction, or the record that it is undecided "
        "(inline or by key in the design's answers)",
    )
    ledger: list[Annotated[str, Field(pattern=LEDGER_ROW)]] | None = Field(
        default=None,
        min_length=1,
        description="The fact ledger's rows it is entered from, where nothing else of it cites "
        "them (a face, a relation or a lining not given; final-fixes item 15): a value not given "
        "cites its rows on itself",
    )

    @model_validator(mode="after")
    def _each_row_once(self) -> Self:
        if self.ledger is not None and len(set(self.ledger)) != len(self.ledger):
            twice = sorted({r for r in self.ledger if self.ledger.count(r) > 1})
            raise ValueError(f"it cites the ledger's {', '.join(twice)} twice")
        return self


class Gap(Spec):
    """A relation, a choice or a part of the record the book doesn't give (B0.9): ``not_given``
    with what is known of it, where the field would otherwise force a value."""

    not_given: NotGiven


def _plain_field(x: object) -> bool:
    """Whether a field's value is plain: words, names, numbers or flags written as they are, or a
    list or mapping of them, with no source of its own (a model has its own fields)."""
    if isinstance(x, BaseModel):
        return False
    if isinstance(x, list | tuple):
        return all(_plain_field(i) for i in x)  # pyright: ignore[reportUnknownVariableType]
    if isinstance(x, dict):
        return all(_plain_field(v) for v in x.values())  # pyright: ignore[reportUnknownVariableType]
    return True


class FieldSourced(Spec):
    """A model whose plain fields (a relation, a list, a word written as it is: a firebox's
    ``fires``, an opening's ``joins``, the frame's ``front_is``, a pattern's ``type``) may each take
    a source of their own, by the field's name (final-fixes item 4): its status, and the fact
    ledger's rows it is entered from, which the audit compares with the field's words. A value has
    its own source, and a model its own fields; a relation not given cites its rows on its
    ``not_given``."""

    field_sources: dict[str, Source] | None = absent(
        "A plain field's own source, by the field's name ('fires', 'joins', 'front_is', 'type'), "
        "where it isn't the model's own: its status and the ledger rows it is entered from",
        "the model's own source, or its part's",
    )

    @model_validator(mode="after")
    def _field_sources_are_plain_fields(self) -> Self:
        fields = type(self).model_fields
        for key in self.field_sources or {}:
            name = (
                key if key in fields else next((n for n, f in fields.items() if f.alias == key), "")
            )
            if name in ("", "field_sources"):
                raise ValueError(f"field_sources names {key!r}, which isn't a field here")
            x = getattr(self, name)
            if x is None:
                raise ValueError(f"field_sources names {key}, which isn't given")
            if isinstance(x, Gap):
                raise ValueError(
                    f"field_sources names {key}, which isn't given: cite its rows on its not_given"
                )
            if not _plain_field(x):
                raise ValueError(
                    f"field_sources names {key}, which carries sources of its own: cite its rows "
                    "there"
                )
        return self


def named(x: object) -> list[str]:
    """The parts (or faces) a relation names: a name or a list of them; none where the relation
    isn't given (a ``Gap``: its candidates are what it may be, never what it is, B0.9)."""
    if isinstance(x, str):
        return [x]
    if isinstance(x, list):
        return [str(n) for n in x]  # pyright: ignore[reportUnknownVariableType]
    return []


def one_named(x: object) -> str | None:
    """The one part a relation names, or None where it isn't given (B0.9)."""
    return x if isinstance(x, str) else None


class Constant(Source):
    """A derivation's constant with its source (a rule's number: 2¾ in per foot of span, p.51), or
    a band where the rule prints a range (4–6 in of rise a foot), each end with its own source where
    they differ. Its numbers are text (a quantity, a number or a ratio 'a:b'), read when the
    derivation is worked out. A design's ``constants`` table holds the shared ones (a figure's
    scale, B0.13), cited by path (``constants.fig-4-36-scale``), so every value worked from one
    moves with it."""

    value: str | None = Field(default=None, min_length=1)
    least: str | None = None
    most: str | None = None
    nominal: str | None = None
    nominal_why: Prose | None = None
    nominal_source: Source | None = Field(
        default=None, description="The nominal's own source, where it isn't the band's"
    )
    least_source: Source | None = None
    most_source: Source | None = None

    @model_validator(mode="after")
    def _a_value_or_a_band(self) -> Self:
        band = self.least is not None or self.most is not None
        if (self.value is not None) == band:
            raise ValueError("give a constant its value, or its band (least, most)")
        if self.status is None and self.src is None:
            raise ValueError("a constant says its status (or cites its source, src)")
        if self.nominal is not None and not band:
            raise ValueError("nominal names the point a band runs on: give the band")
        return self


class Derivation(Spec):
    """A derived value's arithmetic, kept with it: an expression over named inputs, each a path to
    another value or position of this design (a shared constant: ``constants.<key>``), a sourced
    constant, or an exact number; and, where a constant is a rule of thumb's, the rule in words."""

    expr: str = Field(min_length=1, description="For example 'crown - rise' or 'w / 4'")
    inputs: dict[str, str | Constant] = Field(
        default_factory=dict[str, str | Constant],
        description="Each name in expr: a path ('chamber-1.width', 'roof-1.sections.main.rise', "
        "'constants.k'), a sourced constant ({value: 2.75 in/ft, status: assumed, rule: ...}) or "
        "an exact number ('2', '0.5'); a number with a unit must be a sourced constant",
    )
    rule: Prose | None = Field(
        default=None, description="The rule the arithmetic applies, in words"
    )

    @model_validator(mode="after")
    def _an_expression_of_its_inputs(self) -> Self:
        try:
            tree = ast.parse(self.expr, mode="eval")
        except SyntaxError as e:
            raise ValueError(f"the derivation {self.expr!r} isn't an expression: {e.msg}") from e
        calls = [n.func for n in ast.walk(tree) if isinstance(n, ast.Call)]
        called = {f.id for f in calls if isinstance(f, ast.Name)}
        funcs = {id(f) for f in calls}
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in funcs}
        if bad := sorted(called - FUNCTIONS):
            raise ValueError(
                f"the derivation {self.expr!r} calls {', '.join(bad)}: only "
                f"{', '.join(sorted(FUNCTIONS))} are allowed"
            )
        if unknown := sorted(names - set(self.inputs) - MATH_CONSTANTS):
            raise ValueError(
                f"the derivation {self.expr!r} uses {', '.join(unknown)}, which aren't among its "
                "inputs"
            )
        if unused := sorted(set(self.inputs) - names):
            raise ValueError(f"the derivation {self.expr!r} doesn't use {', '.join(unused)}")
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and not (
                isinstance(n.value, int) and not isinstance(n.value, bool)
            ):
                raise ValueError(
                    f"the derivation {self.expr!r} writes {n.value!r}: only whole numbers are "
                    "exact arithmetic; give any other number as a sourced constant input"
                )
        for name, ref in self.inputs.items():
            if isinstance(ref, str) and (ref[:1].isdigit() or ref[:1] in ".+-"):
                raise ValueError(
                    f"the derivation's input {name} = {ref!r} is a number: write a whole number "
                    "in the expression, or give it as a sourced constant ({value: ..., status: "
                    "..., rule: ...})"
                )
        return self


class Range[T](Spec):
    """A range the tool accepts for a value each user sets (A5): never worked as uncertainty;
    its own source, where the record gives the range (its rows, R5-9)."""

    least: T | None = None
    most: T | None = None
    source: Source | None = Field(
        default=None, description="Where the range comes from: its status and its ledger rows"
    )


class InputIf(Spec):
    """The choice a user's input rests on (A5): the input is asked for only where the value at
    ``path`` (another of the design's, a word) is ``equals``, so a user gives the price of the gas
    they burn and no other (the owner, 2026-11-27)."""

    path: str = Field(description="The path to the value the input rests on (a word)")
    equals: str = Field(description="The word that value takes where the input is asked for")


type ZPoint = Literal["foot", "centre", "head", "not-stated"]
"""Which point of an opening (or a damper, a port) its height locates: its foot (sill), its
centre, its head (the top of its opening); ``not-stated``: the book doesn't say, so the opening's
foot is known only to lie between the readings (``derive.py`` carries the band)."""


class Valued[T](Source):
    """A value and its source: one kind of value (see the module's docstring), its qualifiers
    (``faces`` or ``ends``, ``measured``, a cone's ``series``), its variation along an axis
    (``varies``), and, on a template's value, whether each user sets it (``input``) and the range
    the tool accepts (``accepts``)."""

    value: T | None = None
    least: T | None = None
    most: T | None = None
    nominal: T | None = Field(
        default=None, description="The point of a band a single-number check takes"
    )
    nominal_why: Prose | None = None
    nominal_source: Source | None = Field(
        default=None, description="The nominal's own source, where it isn't the band's"
    )
    basis: Basis | None = None
    least_source: Source | None = Field(default=None, description="The band's least's own source")
    most_source: Source | None = Field(default=None, description="The band's most's own source")
    faces: Faces | None = None
    faces_source: Source | None = Field(
        default=None,
        description="The faces' own source, where it isn't the value's (a printed size whose "
        "faces are inferred from the sentence that gives another's, final-fixes item 5)",
    )
    ends: dict[str, End] | None = Field(
        default=None,
        description="What each end of a size is measured to, by the size's end faces ('front', "
        "'back' for a length along x; 'right', 'left' across): inner, outer, centre, open, step, "
        "not-stated, or a Wall part's name",
    )
    ends_source: dict[str, Source] | None = Field(
        default=None,
        description="Each named end's own source, by its end ('back'), where it isn't the value's "
        "(final-fixes item 5)",
    )
    measured: Measured | None = None
    series: Literal["orton", "seger", "not-stated"] | None = Field(
        default=None, description="A cone's series, as printed (never taken as Orton by default)"
    )
    derive: Derivation | None = None
    same_as: str | None = Field(
        default=None, description="A path to the value this one is taken as (its status says why)"
    )
    solve: Solve | None = Field(default=None, description="The tool finds it on each run (A5)")
    not_given: NotGiven | None = None
    varies: Varies | None = Field(
        default=None,
        description="Its variation along an axis (B0.2): its value at stations, straight or "
        "stepped between them; the value itself is what a single-number reader takes",
    )
    steep: Literal[True] | None = Field(
        default=None,
        description="A slope or a climb over 100 % (steeper than 45°), said to be so beside its "
        "printed words; without it, refused (A9)",
    )
    input: Literal["required", "optional"] | None = Field(
        default=None,
        description="A template's value each user sets (its value a proposal, or none: each user "
        "sets it, not_given user-sets); refused in a reference design, which records the book's "
        "(A5, r3-18)",
    )
    input_source: Source | None = Field(
        default=None,
        description="The input's own source: where the record says each user sets it (its rows, "
        "R5-9)",
    )
    accepts: Range[T] | None = Field(
        default=None, description="The range the tool accepts for it: never an uncertainty"
    )
    input_if: InputIf | None = Field(
        default=None,
        description="The choice the input rests on: asked for only where another value is a "
        "given word (A5)",
    )

    @model_validator(mode="before")
    @classmethod
    def _plain(cls, data: Any) -> Any:
        """A plain value (``8 ft``, ``3``, ``wood``) is the user's own; a mapping is the full form,
        a derivation's status derived unless it says otherwise, and an input with no starting
        value each user's to set (not given, ``user-sets``, R5-9)."""
        if isinstance(data, BaseModel):
            return data
        if isinstance(data, dict):
            full: dict[str, Any] = dict(data)  # pyright: ignore[reportUnknownArgumentType]
            if "derive" in full and "status" not in full and "src" not in full:
                full["status"] = "derived"
            kinds = ("value", "least", "most", "derive", "same_as", "solve", "not_given")
            if "input" in full and "readings" not in full and not any(k in full for k in kinds):
                full["not_given"] = {"kind": "user-sets"}
            return full
        return {"value": data}

    def kinds(self) -> int:
        """How many kinds of value it gives (one, for a well-formed value)."""
        band = self.least is not None or self.most is not None
        return (
            (self.value is not None)
            + band
            + (self.derive is not None)
            + (self.same_as is not None)
            + (self.solve is not None)
            + (self.not_given is not None)
        )

    @model_validator(mode="after")
    def _one_kind_of_value(self) -> Self:
        band = self.least is not None or self.most is not None
        if self.kinds() > 1:
            raise ValueError(
                "give one of a value, a band (least, most), a derivation (derive), same_as, solve "
                "or not_given"
            )
        if self.status == "derived" and self.derive is None:
            raise ValueError("status derived is a derivation's: give derive")
        if self.derive is not None and self.status in ("printed", "user"):
            raise ValueError(
                f"a derivation can't be {self.status}: its status is derived (exact arithmetic), "
                "its rule's (assumed, owner, inferred, proposed), or scaled or drawing (worked off "
                "a figure's scale or drawn ratio)"
            )
        if (
            self.same_as is not None
            and self.status in (None, "derived", "user")
            and (self.src is None)
        ):
            raise ValueError(
                "same_as says why the value is another's: give its status (assumed for 'taken "
                "as', printed for the book's 'the same', drawing for 'drawn the same', owner)"
            )
        if self.solve is not None and self.status not in (None, "proposed", "owner", "assumed"):
            raise ValueError("a value the tool solves for has no source of its own number")
        if self.least is not None and self.most is not None and less(self.most, self.least):
            raise ValueError(f"a band's least, {self.least}, is more than its most, {self.most}")
        if self.nominal is not None:
            if not band:
                raise ValueError("nominal names the point a band runs on: give the band")
            if (self.least is not None and less(self.nominal, self.least)) or (
                self.most is not None and less(self.most, self.nominal)
            ):
                raise ValueError(f"a band's nominal, {self.nominal}, lies outside it")
        if self.nominal_why is not None and self.nominal is None:
            raise ValueError("nominal_why is the nominal's reason: give the nominal")
        if self.nominal_source is not None and self.nominal is None:
            raise ValueError("nominal_source is the nominal's source: give the nominal")
        if not band and (
            self.basis is not None or self.least_source is not None or self.most_source is not None
        ):
            raise ValueError("basis, least_source and most_source are a band's: give the band")
        if self.least_source is not None and self.least is None:
            raise ValueError("least_source is the least's source: give the least")
        if self.most_source is not None and self.most is None:
            raise ValueError("most_source is the most's source: give the most")
        if self.status is None and self.src is None and self.not_given is None:
            # a value the tool solves cites its ledger rows and findings with no status of its
            # own: its source is its rule (final-fixes item 4)
            solved = {"ledger", "findings"} if self.solve is not None else set[str]()
            stray = sorted(k for k in SOURCE_FIELDS - solved if getattr(self, k) is not None)
            if stray:
                raise ValueError(
                    f"{', '.join(stray)} say where a value comes from: give its status too (or "
                    "cite its source, src)"
                )
        if self.not_given is not None and self.not_given.ledger is not None:
            raise ValueError(
                "a value not given cites its ledger rows on itself (ledger), not on its not_given"
            )
        if self.faces_source is not None and self.faces is None:
            raise ValueError("faces_source is the faces' own source: give faces")
        if self.ends_source is not None:
            if self.ends is None:
                raise ValueError("ends_source is the named ends' own source: give ends")
            stray_ends = sorted(set(self.ends_source) - set(self.ends))
            if stray_ends:
                raise ValueError(
                    f"ends_source names the end {', '.join(stray_ends)}, which ends doesn't name"
                )
        kind = kind_of(self)
        if self.series is not None and kind is not None and not is_cone(kind):
            raise ValueError("series is a cone's")
        if self.steep is not None and kind is not None and dimension_of(kind) != ("ratio", "ratio"):
            raise ValueError("steep is a slope's or a climb's: a ratio over 100 %")
        if (
            self.varies is not None
            and kind is not None
            and dimension_of(kind)
            != (
                "[length]",
                "length",
            )
        ):
            raise ValueError("varies is a length's: its value at stations along an axis")
        if self.accepts is not None and self.input is None:
            raise ValueError("accepts is the range a user's input may take: give input")
        if self.input_if is not None and self.input is None:
            raise ValueError("input_if is the choice a user's input rests on: give input")
        if self.input_source is not None and self.input is None:
            raise ValueError("input_source is an input's own source: give input")
        user_sets = self.not_given is not None and self.not_given.kind == "user-sets"
        if user_sets and self.input is None:
            raise ValueError("not given, user-sets, is a template's input: give input")
        if self.accepts is not None:
            lo, hi = self.accepts.least, self.accepts.most
            if lo is None and hi is None:
                raise ValueError("accepts gives its least, its most or both")
            if lo is not None and hi is not None and less(hi, lo):
                raise ValueError(f"accepts' least, {lo}, is more than its most, {hi}")
        if self.input is not None and self.solve is not None:
            raise ValueError("a value is the user's to set (input) or the tool's to find, not both")
        if self.not_given is not None and self.not_given.candidates and kind is not None:
            candidates_fit(kind, self.not_given.candidates)
        return self


class VaryStation(Spec):
    """A value at one station of its variation: where (a position along the axis it varies along,
    a bearing round a round wall, or a depth through a wall from its hot face) and the value
    there, with its own source."""

    at: Offset | None = Field(default=None, description="Along x, y, z or the slope: where")
    bearing: Sourced[Angle] | None = Field(
        default=None, description="Round a round wall: the bearing from which it holds"
    )
    depth: Annotated[Sourced[Length], PLAIN] | None = Field(
        default=None,
        description="Through a wall: how deep the station lies from the wall's hot face (0 at "
        "the hot face, the wall's thickness at its cold face), a plain length on no frame axis "
        "(revision 4, R4-5: a door's splay, a wall's lean through its thickness)",
    )
    value: Sourced[Length]
    _along: str | None = PrivateAttr(default=None)

    @property
    def axis(self) -> Literal["x", "y", "z"]:
        """The frame axis its ``at`` is a position on: its variation's; along the slope, x (the
        kiln's run, the slope's level projection)."""
        match self._along:
            case "x" | "y" | "z":
                return self._along
            case "slope":
                return "x"
            case _:
                raise ValueError(f"a station varying along {self._along} has no frame axis")


class Varies(Spec):
    """A length's variation along an axis (B0.2): along x, y or z, round a round wall's bearings,
    along the slope, or through a wall (from its hot face out); its stations, each sourced; straight
    (``linear``) or ``stepped`` between them (stepped: each station's value holds to the next). A
    consumer that can't read a variation refuses or approximates at its own end, and says so."""

    along: Literal["x", "y", "z", "bearing", "slope", "through"]
    stations: dict[str, VaryStation] = Field(min_length=1)
    between: Literal["linear", "stepped"] = absent(
        "Straight between stations, or stepped (each holds to the next)", "linear", default="linear"
    )

    @model_validator(mode="after")
    def _stations_say_where(self) -> Self:
        want = {"bearing": "bearing", "through": "depth"}.get(self.along, "at")
        said = {
            "bearing": "a bearing",
            "depth": "a depth from the hot face",
            "at": "a position (at)",
        }
        for key, st in self.stations.items():
            given = {"at": st.at, "bearing": st.bearing, "depth": st.depth}
            if given[want] is None or any(x is not None for k, x in given.items() if k != want):
                raise ValueError(f"varies along {self.along}: station {key} gives {said[want]}")
            st._along = self.along  # pyright: ignore[reportPrivateUsage]
        return self


class Reading[T](Valued[T]):
    """One reading of a value, side by side with the others: the book disagreeing with itself, two
    figures of one kiln, or two readers. One reading is marked taken, or none where the record
    leaves the conflict open (``Sourced.open``). A reading may be not given.

    A reading of a position's distance or of a length may be measured from its own datum (``from``,
    c3-14), a reading of an opening's height may locate its own point (``point``), and a reading of
    a grate's level its own face (``face``, c2-30). Its qualifiers are checked like a value's."""

    id: str = Field(pattern=NAME)
    taken: bool = False
    from_: str | None = Field(
        default=None,
        alias="from",
        description="Where this reading is measured from, where it isn't the value's own",
    )
    point: ZPoint | None = Field(
        default=None, description="Which point of the opening this reading's height locates"
    )
    face: Literal["top", "underside", "not-stated"] | None = Field(
        default=None, description="Which face of a grate's bars this reading's level is"
    )

    @model_validator(mode="after")
    def _a_reading_reads_something(self) -> Self:
        if self.kinds() != 1:
            raise ValueError(
                f"the reading {self.id} gives no value: give a value, a band, a derivation, "
                "same_as or not_given"
            )
        return self


class Sourced[T](Valued[T]):
    """A value with its source, or its readings: one taken (the one the design runs on), or none
    taken, where the record leaves the conflict open (``open``), naming the question that would
    settle it."""

    readings: list[Reading[T]] | None = None
    question: str | None = Field(default=None, description="An open question on it (its key)")

    @model_validator(mode="after")
    def _a_value_or_readings(self) -> Self:
        own = self.kinds() > 0
        if self.readings is not None:
            if own:
                raise ValueError(
                    "with readings the value is the taken reading's: give each reading its value"
                )
            ids = [r.id for r in self.readings]
            if len(ids) < 2 or len(set(ids)) != len(ids):
                raise ValueError("give two or more readings, each with its own id")
            taken = sum(r.taken for r in self.readings)
            if taken > 1:
                raise ValueError(
                    "mark one reading taken (the one the design runs on), or none where the "
                    "record leaves the conflict open"
                )
            if taken == 0 and self.question is None:
                raise ValueError(
                    "readings with none taken are a conflict the record leaves open: name the "
                    "question that would settle it (question)"
                )
        elif not own:
            raise ValueError(
                "give a value, a band, a derivation, same_as, solve, readings or not_given"
            )
        return self

    @property
    def open(self) -> bool:
        """Whether it is an open conflict: readings, none of them taken (B0.1)."""
        return self.readings is not None and not any(r.taken for r in self.readings)

    @property
    def taken(self) -> Valued[T]:
        """The reading the design runs on, or the value itself; an open conflict has none, so a
        reader that needs one value is refused (``OpenConflictError``), naming the conflict."""
        if self.readings is not None:
            found = next((r for r in self.readings if r.taken), None)
            if found is None:
                raise OpenConflictError(self)
            return found
        return self

    def every(self) -> list[Valued[T]]:
        """Every value it may be: its readings (taken or not), or the value itself."""
        return list(self.readings) if self.readings is not None else [self]


class Offset(Spec):
    """A position along one axis: a signed distance (+x back, +y left, +z up) from the origin, a
    named datum, a part's face (``chamber-1.back``, ``firebox.floor``) or another position by its
    path (``roof-1.springings.left.z``, ``firebox.grate.z``); or not given (``not_given``: a place
    the book doesn't give, kept as an unknown, so distances between positions resting on it stand,
    B0.10).

    Written plainly, a length is a distance from the origin (``x_from: 48 in``) and a name is the
    datum, face or position itself (``x_from: wall-1-2.back``). A level read off a floor that isn't
    level, or a side face read off a plan that changes along the run (its stations, c1-3), says
    where along the run it is read (``at_x``)."""

    from_: str = Field(
        default="origin",
        alias="from",
        description="'origin', a datum's name, a part's face ('chamber-1.back') or a position's "
        "path",
    )
    by: Annotated[Sourced[Length], DISTANCE] | None = Field(
        default=None,
        description="The signed distance from it; left out, none: the position is the datum's",
    )
    at_x: Offset | None = Field(
        default=None,
        description="Where along the run a floor's level is read, where the floor isn't level, or "
        "a side face, where the plan changes along the run",
    )
    source: Source | None = Field(
        default=None,
        description="Why the position is where it is, where it is a datum or a face alone (a "
        "part on the centre line as drawn); a distance's own source is its value's",
    )
    not_given: NotGiven | None = Field(
        default=None, description="Its place isn't given: an unknown that cancels in differences"
    )

    @model_validator(mode="before")
    @classmethod
    def _plain(cls, data: Any) -> Any:
        if isinstance(data, BaseModel | dict):
            return data
        if isinstance(data, str) and data[:1].isalpha():
            return {"from": data}
        return {"by": data}

    @model_validator(mode="after")
    def _a_place_or_none(self) -> Self:
        if self.not_given is not None and (
            self.by is not None or self.at_x is not None or "from_" in self.model_fields_set
        ):
            raise ValueError("a position not given has no datum or distance: give not_given alone")
        return self


def less(a: object, b: object) -> bool:
    """Whether a < b, for the values a band can order: quantities of one kind, numbers and cones.
    Other words aren't ordered, so a band of them is refused (``ordered``)."""
    if isinstance(a, pint.Quantity) and isinstance(b, pint.Quantity):
        if a.dimensionality != b.dimensionality or is_angle(a) != is_angle(b):
            raise ValueError(f"{a} and {b} aren't values of one kind")
        return bool(a < b)
    if isinstance(a, int | float) and isinstance(b, int | float):
        return a < b
    if isinstance(a, str) and isinstance(b, str):
        if _CONE.match(a) and _CONE.match(b):
            return cone_order(a) < cone_order(b)
        raise ValueError(f"a band of words ({a!r} to {b!r}) has no order: give readings instead")
    return False


_ADAPTERS: dict[Any, TypeAdapter[Any]] = {}


def fits_kind(kind: Any, x: object) -> bool:
    """Whether ``x`` is a value of the kind: a choice from its list, a quantity of its kind."""
    adapter = _ADAPTERS.get(kind)
    if adapter is None:
        adapter = _ADAPTERS[kind] = TypeAdapter(kind)
    try:
        adapter.validate_python(x)
    except ValidationError, ValueError:
        return False
    return True


def candidates_fit(kind: Any, candidates: list[Any]) -> None:
    """A value not given names the values it may be (B0.1), each a value its field takes: a
    choice's word from its list, a quantity of its dimension; on a list's field, a list or one of
    its items (a side, not said: [left, right])."""
    if kind is Any:
        return
    item = get_args(kind)[0] if get_origin(kind) is list else None
    for c in candidates:
        if not (fits_kind(kind, c) or (item is not None and fits_kind(item, c))):
            raise ValueError(f"not_given's candidate {c!r} isn't a value its field takes")


def settled(v: Valued[Any] | None) -> Any:
    """A field's one value where the design settles it: its own, or its taken reading's; None
    where it is left out, or an open conflict, none of its readings taken (R5-10). A check run
    when a design is read takes it, and skips what an open conflict leaves undecided; a consumer
    that needs one value refuses, naming the conflict (``Sourced.taken``)."""
    if v is None or (isinstance(v, Sourced) and v.open):
        return None
    return v.taken.value if isinstance(v, Sourced) else v.value  # pyright: ignore[reportUnknownMemberType]


def kind_of(v: BaseModel) -> Any:
    """The type a ``Sourced`` or ``Reading`` value holds (``Sourced[Length]`` → Length), or None."""
    meta: dict[str, Any] | None = getattr(type(v), "__pydantic_generic_metadata__", None)
    if not meta or not meta.get("args"):
        return None
    return meta["args"][0]


def is_word(kind: Any) -> bool:
    """Whether a value's kind is words (a material, a choice, a cone, a list of faces, a yes or
    no), not a number or a quantity: its ``same_as`` names a word, never evaluated (c1-9)."""
    return kind is not None and dimension_of(kind) is None and kind not in (int, float)


def dimension_of(kind: Any) -> tuple[str, str] | None:
    """A quantity kind's check: ('dimension', name) for a QuantityField, ('angle'|'ratio'|'share',
    name) for the dimensionless kinds; None for words and numbers."""
    for meta in get_args(kind)[1:] if get_args(kind) else ():
        if isinstance(meta, QuantityField):
            return (meta.dimensions[0], meta.name)
        if isinstance(meta, AngleField):
            return ("angle", "angle")
        if isinstance(meta, RatioField):
            return ("ratio", "ratio")
        if isinstance(meta, ShareField):
            return ("share", "share")
    return None


for _m in (Valued, Reading, Sourced, VaryStation, Varies, Offset):
    _m.model_rebuild()
