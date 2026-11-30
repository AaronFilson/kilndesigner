"""A design in the format of ADR 0018: a kiln as named parts in one frame, every value with its
source, the firing as the book gives it, and what the book leaves open.

Reading a design checks its own record only: names, relations, faces, qualifiers, the arithmetic
of its derivations and positions, the facts it states twice, and every variant, each worked out
as a design of its own. It never calls the engine, so an engine limit can't become a design
refusal (the present schema's validators call layout code; this one doesn't).
"""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, Field, PrivateAttr, model_validator

from kilndesigner.design2.derive import check, path_tokens
from kilndesigner.design2.firing import Firing, When
from kilndesigner.design2.frame import Datum, Frame
from kilndesigner.design2.mirror import expand_parts
from kilndesigner.design2.parts import FuelSpec, Layer, Part, Pct, Role, Txt, VolumeIs
from kilndesigner.design2.values import (
    HEIGHT,
    LEDGER_ROW,
    NAME,
    Constant,
    NotGiven,
    NotGivenKind,
    OwnerAnswer,
    Prose,
    Ratio,
    RuleEntry,
    Source,
    Sourced,
    Spec,
    Valued,
    Volume,
    absent,
    presentation,
)
from kilndesigner.design2.walk import nodes
from kilndesigner.units import (
    Density,
    EnergyPrice,
    GasPrice,
    Length,
    Mass,
    MassPrice,
    Money,
    Temperature,
    VolumePrice,
)

SCHEMA = 2

RESERVED = frozenset({"origin", "outside", "ground", "air", "all", "kiln", "constants"})
"""Words a design gives a meaning of their own, so no part or datum is named by them."""


class Related(Spec):
    """Another kiln this one is related to: adapted from it, duplicating it, the plan of it."""

    kiln: str = Field(min_length=1)
    how: Literal["adapted-from", "duplicates", "plan-of", "variant-of"]
    source: Source | None = absent("Where the book says so", "a user's note")


class Reference(Spec):
    """A reference design: the kiln it records, from the book (a built kiln, a type or a family),
    and where it stood (its elevation and place, which the draft depends on, c2-37)."""

    book: Prose = Field(min_length=1)
    pages: str = Field(min_length=1)
    figures: list[str] = presentation("The figures it is read off", default=[])
    kiln: str = Field(min_length=1, description="Its dataset id (core/tests/v2/reference_kilns)")
    is_: Literal["built", "type", "family"] | None = Field(
        default=None,
        alias="is",
        description="A built kiln, a type the book gives sizes for, or a family of kilns",
        json_schema_extra={"reference": "absent", "means": "a built kiln"},
    )
    built: Sourced[str] | None = absent("When, where and by whom", "not said")
    elevation: Annotated[Sourced[Length], HEIGHT] | None = absent(
        "The elevation it stood at", "not given"
    )
    place: Sourced[str] | None = absent("Where it stood", "not said")
    related: list[Related] | None = absent("Kilns it is related to", "none named")


class Question(Spec):
    """An open question for the owner's copy: what was read, the readings found, what the design
    runs on meanwhile, and who chooses (the owner, or the engine). The owner's answer closes it:
    ``took`` names the choice it made, and that reading becomes the taken one, its source the
    answer."""

    ask: Prose = Field(min_length=1)
    read: Prose | None = presentation("What was read, and at what zoom")
    chooses: list[str] | None = absent(
        "What it decides between: a value's readings ('firebox.width#fig-8-11') or a "
        "variant ('variant:p202-text')",
        "it decides nothing in the record yet",
    )
    chooser: Literal["owner", "engine"] | None = absent("Who chooses", "the owner")
    meanwhile: Prose | None = presentation("What the design runs on until then")
    record: Prose | None = presentation("Where it is listed for the owner")
    findings: list[str] | None = presentation("The review's findings it rests on")
    ledger: list[Annotated[str, Field(pattern=LEDGER_ROW)]] | None = absent(
        "The fact ledger's rows of the owner's questions it asks (rows not given, the owner's to "
        "answer), which the audit checks (final-fixes)",
        "it cites no row",
        min_length=1,
    )
    answer: OwnerAnswer | str | None = absent(
        "The owner's answer, inline or by key in the design's answers", "open"
    )
    took: str | None = absent("With an answer: the choice it made", "open")

    @model_validator(mode="after")
    def _an_answer_takes_a_choice(self) -> Self:
        if self.ledger is not None and len(set(self.ledger)) != len(self.ledger):
            twice = sorted({r for r in self.ledger if self.ledger.count(r) > 1})
            raise ValueError(f"it cites the ledger's {', '.join(twice)} twice")
        if (self.answer is None) != (self.took is None):
            raise ValueError("an answered question names the choice it took (took), and only it")
        if self.took is not None and self.chooses and self.took not in self.chooses:
            raise ValueError(f"the answer took {self.took!r}, which isn't among its choices")
        return self


class Applies(Spec):
    """When a variant applies (c2-39): a sourced condition, such as an elevation band."""

    says: Prose = Field(min_length=1)
    elevation: Annotated[Sourced[Length], HEIGHT] | None = absent(
        "The elevations it applies at (a band)", "any"
    )
    source: Source | None = absent("Where the book gives the condition", "a user's condition")


class Variant(Spec):
    """An alternative that changes several values at once (which book reading, which version of
    the kiln), each runnable: the values it sets by path, the readings it takes, the parts it adds
    and drops, over the design's own (or over another variant's, ``on``), and when it applies.
    Each is worked out as a design when the design is read."""

    says: Prose = Field(min_length=1)
    question: str | None = absent("The question it answers", "none")
    source: Source | None = absent("Where it comes from", "a user's variant")
    on: str | None = absent("Another variant it builds on, applied first", "the design itself")
    applies: Applies | None = absent("When it applies", "always, as an alternative")
    set: dict[str, Any] = absent(
        "Path: the value it takes", "it sets no value", default_factory=dict[str, Any]
    )
    takes: dict[str, str] = absent(
        "A value's path: the reading it takes", "it takes no other reading", default_factory=dict
    )
    add: dict[str, Any] = absent(
        "Parts it adds, by name", "it adds no part", default_factory=dict[str, Any]
    )
    drop: list[str] = absent("Parts it drops", "it drops no part", default_factory=list[str])

    @model_validator(mode="after")
    def _changes_something(self) -> Self:
        if not (self.set or self.takes or self.add or self.drop):
            raise ValueError("a variant sets, takes, adds or drops something")
        return self


class Missing(Spec):
    """A part the book doesn't give, with what is known of it: no chimney drawn, no spy holes
    drawn. Never a silent default."""

    what: Prose = Field(min_length=1)
    role: Role | None = absent("Its role", "not said")
    kind: NotGivenKind
    says: Prose | None = presentation("What is known of it")
    source: Source | None = absent("Where the book shows what it says of it", "a user's gap")


class NotModelled(Spec):
    """A fact of the book this design doesn't carry, and why; where the why is a format limit, the
    probe that shows it (A7). The audit checks each fact of the kiln's ledger is entered, given as
    not_given, or listed here."""

    fact: Prose = Field(min_length=1)
    why: Prose = Field(min_length=1)
    limit: Literal["format", "engine", "none"] | None = absent(
        "What keeps it out: a limit of the format (with its probe), of the engine, or none (the "
        "engine doesn't read it)",
        "not said",
    )
    probe: str | None = absent("The probe or test that shows the format's limit", "none")
    source: Source | None = absent("Where the book shows it", "a user's note")


class Ingredient(Spec):
    """One ingredient of a castable mix: its name (the library's ingredient), its mass in one
    batch, its price and its true density, each sourced."""

    ingredient: Txt = Field(description="The ingredient, by the library's name: 'kyanite'")
    mass: Sourced[Mass] | None = absent("Its mass in one batch", "not given")
    price: Sourced[MassPrice] | None = absent("Its price", "not given")
    density: Sourced[Density] | None = absent(
        "Its true (particle) density, where the library lacks it", "the library's"
    )


class MixMeasured(Spec):
    """What fired test pieces of a mix measured: these replace the estimates."""

    fired_density: Sourced[Density] | None = absent("Its density fired", "not measured")
    shrinkage: Sourced[Ratio] | None = absent(
        "Its linear shrinkage fired, a percent (negative: it grows)", "not measured"
    )
    fired_to: Sourced[Temperature] | None = absent("The test pieces' firing", "not said")


class Mix(Spec):
    """A user's own castable mix (c4-3): its recipe for one batch (its ingredients, water and
    foam) and what its fired test pieces measured, every value sourced. A layer cites it by its
    key (``Layer.mix``)."""

    name: Txt
    ingredients: list[Ingredient] = Field(min_length=1)
    water: Sourced[Mass] | None = absent("The water added to one batch", "not given")
    foam: Pct | None = absent("Air folded in as foam, a share of the cast volume", "none")
    measured: MixMeasured | None = absent("What its fired test pieces measured", "nothing")
    says: Prose | None = presentation()
    source: Source | None = absent("Where it is recorded", "the user's own")


class PartSet(Spec):
    """A fact about an unidentified member of a set of parts (B0.14): 'the largest of the seven
    chambers' attaches to the set, its member not given, never to a part the design chooses."""

    of: list[str] = Field(min_length=2, description="The parts of the set")
    which: Sourced[Literal["largest", "smallest", "longest", "tallest", "one"]]
    member: NotGiven | str = Field(description="Which part it is: not given, or one named")
    field: str = Field(min_length=1, description="The field the fact is of: 'width'")
    value: Sourced[Any]
    says: Prose | None = presentation()


class Neighbour(Spec):
    """A neighbouring structure that isn't this kiln (B0.15, c1-26): its parts (``of``) bound this
    kiln and are fired apart."""

    says: Prose = Field(min_length=1)
    source: Source | None = absent("Where the book shows it", "a user's note")


class WoodSpec(FuelSpec):
    """The user's own wood (c4-4), a case of the one fuel spec: its properties, its cord's weight
    and price, and the firebox's efficiency the estimate runs on."""

    cord_weight: Sourced[Density] | None = absent("A cord's weight (a mass per cord)", "not given")
    price: Sourced[VolumePrice] | None = absent("Its price per cord", "not given")
    firebox_efficiency: Pct | None = absent("The firebox's efficiency", "not given")


class Site(Spec):
    """The site and the user's economics: a record apart from the kiln as built, each value
    attributed. A reference kiln's own elevation and place are its reference's."""

    ambient: Sourced[Temperature] | None = absent("The site's usual temperature", "not given")
    coldest: Sourced[Temperature] | None = absent("The coldest day it fires on", "not given")
    elevation: Annotated[Sourced[Length], HEIGHT] | None = absent("Its elevation", "not given")
    natural_gas_price: Sourced[GasPrice] | None = absent("The user's price", "not given")
    propane_price: Sourced[VolumePrice] | None = absent("The user's price", "not given")
    oil_price: Sourced[VolumePrice] | None = absent("The user's price", "not given")
    electricity_price: Sourced[EnergyPrice] | None = absent("The user's price", "not given")
    wood_price: Sourced[VolumePrice] | None = absent("The user's price", "not given")
    coal_price: Sourced[MassPrice] | None = absent("The user's price, by its weight", "not given")
    butane_price: Sourced[VolumePrice] | None = absent(
        "The user's price, by the gallon as propane's", "not given"
    )
    budget: Sourced[Money] | None = absent("The user's budget", "not given")
    wood: WoodSpec | None = absent("The user's own wood", "not given")


class Follows(Spec):
    """The design this one follows (A4): a template's reference kiln, a version's base. Its values
    are worked into this design when it is read from its folder (``follows.py``), each keeping its
    own source, this design's own values over them; the parts it leaves out are named. Written
    plainly, it is the design's name (``follows: tamba``)."""

    design: str = Field(
        min_length=1, description="The design it follows: its file's name, beside this one"
    )
    drop: list[str] = absent(
        "What this one leaves out of it: a part by its name, anything else by its path (a "
        "part's field 'box.walls.ends', a table's entry 'questions.ring' or 'variants.fast', a "
        "list's entry 'not_modelled[2]', counted in the other's list; R5-9)",
        "it leaves none out",
        default_factory=list[str],
    )
    source: Source | None = absent(
        "Where the record says this design follows the other (a version of it, a template on "
        "it): its status and the ledger rows it is entered from (R5-9)",
        "a user's link",
    )

    @model_validator(mode="before")
    @classmethod
    def _plain(cls, data: Any) -> Any:
        return {"design": data} if isinstance(data, str) else data


class Design(Spec):
    schema_version: Literal[2] = Field(alias="schema")
    name: str = Field(min_length=1)
    mode: Literal["reference", "user"] = Field(
        description="'reference': a built kiln from the book, every value sourced in full "
        "(reference.py checks it); 'user': a user's design, plain values its own"
    )
    follows: Follows | None = absent(
        "The design this one follows (worked in when read): a template's kiln, a version's base",
        "a design of its own",
    )
    reference: Reference | None = absent("The kiln a reference design records", "a user's design")
    units: Literal["us", "metric"] = presentation("How results are shown", default="us")
    frame: Frame
    climb: Sourced[Ratio] | None = absent(
        "The kiln's overall rise over its run ('SLOPE 33%', or an angle, converted by tan), as the "
        "book gives it: apart from any floor's own slope, which the floors' stretches carry",
        "the kiln doesn't climb",
    )
    sources: dict[str, Source] = absent(
        "Source blocks values cite by key (src)", "none", default={}
    )
    answers: dict[str, OwnerAnswer] = absent(
        "The owner's answers values cite by key (owner)", "none", default={}
    )
    constants: dict[str, Constant] = absent(
        "Shared sourced constants (a figure's scale, a rule's range), cited by path "
        "(constants.<key>)",
        "none",
        default={},
    )
    rules: dict[str, RuleEntry] = absent(
        "Rules of thumb as printed (page, words, condition, a printed range), cited by key from "
        "a value's rule, which says how this kiln meets the condition (revision 4, R4-1)",
        "none",
        default={},
    )
    mixes: dict[str, Mix] = absent("The user's castable mixes, cited by key", "none", default={})
    datums: dict[str, Datum] = absent("Named datums", "none", default={})
    parts: dict[str, Part] = Field(min_length=1)
    neighbours: dict[str, Neighbour] = absent(
        "Neighbouring structures, whose parts are context (of)", "none", default={}
    )
    sets: dict[str, PartSet] = absent(
        "Facts about an unidentified member of a set of parts", "none", default={}
    )
    volume: Sourced[Volume] | None = absent("A whole kiln's printed volume", "none printed")
    volume_is: Sourced[VolumeIs] | None = absent(
        "What the kiln's printed volume measures", "no volume printed"
    )
    firing: Firing | None = absent("The firing", "not given")
    questions: dict[str, Question] = absent("Open questions", "none", default={})
    variants: dict[str, Variant] = absent("Alternatives", "none", default={})
    gaps: list[Missing] = absent("Parts the book doesn't give", "none", default=[])
    not_modelled: list[NotModelled] = absent("Facts not carried", "none", default=[])
    site: Site | None = absent("The site and the user's economics", "not given")
    _folder: Path | None = PrivateAttr(default=None)
    _problems: tuple[str, ...] = PrivateAttr(default=())
    _own: tuple[frozenset[str], frozenset[str]] | None = PrivateAttr(default=None)
    _worked: dict[str, Design] = PrivateAttr(default_factory=dict)
    """Each variant worked out as a design, once: a design is frozen, so its variants are too."""

    def owning(self, own: tuple[frozenset[str], frozenset[str]] | None) -> Self:
        """The design, with the paths that are its own where it follows another (``follows``,
        R5-9): every other record it takes from the design it follows."""
        self._own = own
        self._worked = {}  # worked out again with it
        return self

    def inherited(self, path: str) -> bool:
        """Whether a record is taken from the design this one follows (R5-9): its findings and
        rows are that design's, never cited again here nor asked of this one. A design that
        follows none, or was read alone, takes nothing."""
        if self._own is None or not path:
            return False
        keys, wholes = self._own
        if path in keys:
            return False
        tokens = re.split(r"(?=[.\[#])", path)
        prefix = ""
        for tok in tokens:
            prefix += tok
            if prefix in wholes:
                return False
        return True

    @property
    def folder(self) -> Path | None:
        """The folder it was read from, where the designs it follows and borrows from are found
        (A4); None for a design read alone."""
        return self._folder

    def read_from(self, folder: Path | None) -> Self:
        """The design, placed in the folder it was read from."""
        self._folder = folder
        self._worked = {}  # its variants worked out again, beside their folder
        return self

    @property
    def problems(self) -> tuple[str, ...]:
        """What A1 found on a user's design when it was last read or written
        (``sources.user_problems``): each value that claims a status without what its status
        needs. The design isn't refused for them, and a plain value, the user's own, is free; a
        reference design's are its ``reference_problems``."""
        return self._problems

    def found(self, problems: list[str]) -> Self:
        """The design, with what its checks found on it (``problems``)."""
        self._problems = tuple(problems)
        return self

    @model_validator(mode="before")
    @classmethod
    def _copies(cls, data: Any) -> Any:
        """Parts written as another's copy (``like``, ``mirror``) are worked out in full."""
        if isinstance(data, dict) and isinstance(data.get("parts"), dict):
            full: dict[str, Any] = dict(data)  # pyright: ignore[reportUnknownArgumentType]
            full["parts"] = expand_parts(full["parts"])
            return full
        return data

    @model_validator(mode="after")
    def _its_own_record_holds(self) -> Self:
        from kilndesigner.design2.consistency import consistency_problems

        if self.mode == "user" and self.reference is not None:
            raise ValueError(
                "reference is a reference design's (the kiln it records): a user's design made "
                "from one follows it (follows)"
            )
        problems = relation_problems(self)
        if problems:
            raise ValueError("; ".join(problems))
        check(self)
        problems = consistency_problems(self)
        if problems:
            raise ValueError("; ".join(problems))
        for name in self.variants:
            try:
                self.with_variant(name)
            except ValueError as e:
                raise ValueError(f"the variant {name} doesn't hold: {e}") from None
        return self

    def data(self) -> dict[str, Any]:
        """The design as data, as it would be read back."""
        return self.model_dump(by_alias=True, exclude_none=True)

    def with_variant(self, name: str, _seen: frozenset[str] = frozenset()) -> Design:
        """The design with a variant's changes in place of its own values: put into the parts as
        written, a copy (``like``) still a copy, so a change to a part reaches its copies. A variant
        built on another (``on``) takes that one's changes first (revision 4's minors: Tamba's
        eight segments build on its seven)."""
        from kilndesigner.design2.writer import design_data

        if not _seen and name in self._worked:
            return self._worked[name]
        variant = self.variants[name]
        start: Design = self
        if variant.on is not None:
            if variant.on in _seen or variant.on == name:
                raise ValueError(f"the variant {name} builds on itself round ({variant.on})")
            if variant.on not in self.variants:
                raise ValueError(
                    f"the variant {name} builds on {variant.on}, which isn't a variant"
                )
            start = self.with_variant(variant.on, _seen | {name})
        data = design_data(start, canonical=False)
        data["variants"] = {}
        for q in data.get("questions", {}).values():
            kept = [c for c in q.get("chooses", []) if not c.startswith("variant:")]
            if kept:
                q["chooses"] = kept
            else:
                q.pop("chooses", None)
        for path, value in variant.set.items():
            put(data, path, copy.deepcopy(value), f"the variant {name}")
        for path, reading in variant.takes.items():
            take(data, path, reading, f"the variant {name}")
        for part in variant.drop:
            if part not in data["parts"]:
                raise ValueError(f"it drops {part}, which isn't a part")
            del data["parts"][part]
        for part, spec in variant.add.items():
            if part in data["parts"]:
                raise ValueError(f"it adds {part}, which is already a part")
            data["parts"][part] = copy.deepcopy(spec)
        out = Design.model_validate(data).read_from(self.folder)
        if self._own is not None:  # a follower's variant: its own if the variant is (R5-9)
            keys, wholes = self._own
            mine = f"variants.{name}" in keys
            added = {*variant.set, *variant.add} if mine else set[str]()
            out.owning((keys | added, wholes | added))
        if not _seen:
            self._worked[name] = out
        return out


def _locate(data: dict[str, Any], path: str, what: str) -> tuple[Any, str | int]:
    """The container and key a path names in a design's data (``walk.py``'s syntax)."""
    tokens = path_tokens(path)
    head = tokens[0]
    if head in data.get("parts", {}):
        here: Any = data["parts"]
    elif head in data.get("datums", {}):
        here = data["datums"]
    else:
        here = data
    for tok in tokens[:-1]:
        if isinstance(tok, int):
            if not isinstance(here, list) or not -len(here) <= tok < len(here):  # pyright: ignore[reportUnknownArgumentType]
                raise ValueError(f"{what} names {path}, but there is no item [{tok}] there")
            here = here[tok]
        elif isinstance(here, dict) and tok in here:
            here = here[tok]
        else:
            raise ValueError(f"{what} names {path}, but {tok!r} isn't in the design")
    return here, tokens[-1]


def put(data: dict[str, Any], path: str, value: object, what: str) -> None:
    here, key = _locate(data, path, what)
    if isinstance(key, int):
        if not isinstance(here, list) or not -len(here) <= key < len(here):  # pyright: ignore[reportUnknownArgumentType]
            raise ValueError(f"{what} sets {path}, but there is no item [{key}] there")
        here[key] = value
    elif isinstance(here, dict):
        here[key] = value
    else:
        raise ValueError(f"{what} sets {path}, which isn't a field")


def take(data: dict[str, Any], path: str, reading: str, what: str) -> None:
    here, key = _locate(data, path, what)
    value: Any = None
    if isinstance(here, dict):
        value = here.get(key)  # pyright: ignore[reportUnknownMemberType]
    elif isinstance(here, list) and isinstance(key, int) and -len(here) <= key < len(here):  # pyright: ignore[reportUnknownArgumentType]
        value = here[key]
    readings: Any = value.get("readings") if isinstance(value, dict) else None
    if not isinstance(readings, list) or not any(
        isinstance(r, dict) and r.get("id") == reading
        for r in readings  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]
    ):
        raise ValueError(f"{what} takes {path}#{reading}, which isn't one of its readings")
    for r in readings:  # pyright: ignore[reportUnknownVariableType]
        r["taken"] = r.get("id") == reading  # pyright: ignore[reportUnknownMemberType]


def relation_problems(d: Design) -> list[str]:
    """Every relation, by name: each part, face, stage, event, source, answer and question it
    names exists and is of a kind it can be; and a block of the sources table, which values share,
    cites no ledger row (A11): each value cites its own, and the audit checks them."""
    from kilndesigner.design2.relations import relations

    out = relations(d)
    for node in nodes(d):
        v: BaseModel = node.value
        if isinstance(v, When):
            stages = set((d.firing.stages or {}) if d.firing else {})
            events = set((d.firing.events or {}) if d.firing else {})
            runs = set((d.firing.runs or {}) if d.firing else {})
            if v.run is not None and v.run not in runs:
                out.append(
                    f"{node.path} is on the clock of {v.run!r}, which isn't a recorded firing"
                )
            if v.stage is not None and v.stage not in stages:
                out.append(f"{node.path} is keyed to the stage {v.stage!r}, which isn't one")
            if v.event is not None and v.event not in events:
                out.append(f"{node.path} is keyed to the event {v.event!r}, which isn't one")
            if v.zone is not None and v.zone not in d.parts:
                out.append(f"{node.path} reads its temperature in {v.zone!r}, which isn't a part")
        if isinstance(v, Source):
            if v.src is not None and v.src not in d.sources:
                out.append(f"{node.path} cites the source {v.src!r}, which isn't in sources")
            if isinstance(v.owner, str) and v.owner not in d.answers:
                out.append(f"{node.path} cites the answer {v.owner!r}, which isn't in answers")
            key = v.rule.key if v.rule is not None else None
            if key is not None and key not in d.rules:
                out.append(f"{node.path} cites the rule {key!r}, which isn't in rules")
        if isinstance(v, NotGiven) and isinstance(v.owner, str) and v.owner not in d.answers:
            out.append(f"{node.path} cites the answer {v.owner!r}, which isn't in answers")
        if isinstance(v, Sourced) and v.question is not None and v.question not in d.questions:
            out.append(f"{node.path} asks {v.question!r}, which isn't a question")
        if isinstance(v, Layer) and v.mix is not None and v.mix not in d.mixes:
            out.append(f"{node.path} cites the mix {v.mix!r}, which isn't in mixes")
    for key in [*d.sources, *d.answers, *d.mixes, *d.rules]:
        if not re.match(NAME, key):
            out.append(f"{key!r} isn't a name: a letter first, then lower case, digits, hyphens")
    for key in d.sources:
        rows = d.sources[key].ledger
        if rows:  # A11: values share a block; each cites its own rows
            out.append(
                f"sources.{key} cites {', '.join(rows)} on a block of the sources table, which "
                "values share: a row is one fact, cited on its value"
            )
        seen = [key]
        here = d.sources[key].src
        while here is not None and here in d.sources:
            if here in seen:
                out.append(f"sources.{key} cites itself round: {' → '.join([*seen, here])}")
                break
            seen.append(here)
            here = d.sources[here].src
    return out


def sourced_values(d: Design) -> list[tuple[str, Valued[Any]]]:
    """Every value of the design, with its path, readings included."""
    return [(n.path, n.value) for n in nodes(d) if isinstance(n.value, Valued)]


def effective(d: Design, s: Source) -> dict[str, Any]:
    """A source's fields with its cited blocks' (``src``, followed through a block that cites
    another) under them: what it says in full. A chain that comes back on itself is refused when
    the design is read (``relation_problems``)."""
    fields = list(Source.model_fields)
    own = {k: getattr(s, k) for k in fields if getattr(s, k) is not None}
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    key = s.src
    while key is not None and key in d.sources and key not in seen:
        seen.add(key)
        cited = d.sources[key]
        chain.append({k: getattr(cited, k) for k in fields if getattr(cited, k) is not None})
        key = cited.src
    base: dict[str, Any] = {}
    for block in reversed(chain):  # the nearer block's fields over the farther's
        base.update(block)
    merged = {**base, **own}
    merged.pop("src", None)
    owner = merged.get("owner")
    if isinstance(owner, str):
        merged["owner_key"] = owner
        merged["owner"] = d.answers.get(owner)
    merged.setdefault("status", "user")
    return merged
