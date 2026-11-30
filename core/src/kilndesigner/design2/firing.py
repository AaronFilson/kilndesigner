"""The firing, as the book gives it, as part of the design (ADR 0018): the draft as the book names
it beside the kinds the engine knows, the stages in order (each lasting a time or until an event),
the targets per chamber, the settings, the fuel, additions such as salt, the firing's options, the
log, the recorded firings (``runs``) and what the book reports of the kiln in use. Openings and
dampers key their states to the stages, moments and events named here.

A zone's **end target** (revision 3, A6) is its target with no ``during``, or the one reached during
the stage no other stage follows (stages are ordered by ``after``); a cone and a temperature for one
zone at one place are one target, so two end targets at one place are refused. ``target_time`` is
the time the user wants and the engine solves the burners for; ``time`` is a recorded firing's,
a check."""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from kilndesigner.design2.values import (
    HEIGHT,
    NAME,
    PLAIN,
    Cone,
    FieldSourced,
    Gap,
    NotGiven,
    Number,
    Offset,
    Prose,
    Share,
    Source,
    Sourced,
    Spec,
    Volume,
    absent,
    addressed,
    candidates_fit,
    presentation,
)
from kilndesigner.units import Duration, Length, Mass, Temperature

type DraftKind = Literal[
    "cross", "down", "up", "climbing", "tunnel", "multi-directional", "muffle", "none"
]
"""The kinds of draft: 'none' for a kiln with no draft (an electric kiln, 'a no-draft kiln')."""

type Atmosphere = Literal["oxidation", "reduction", "neutral", "varied"]


class When(FieldSourced):
    """A moment or span of the firing, keyed as the book keys it: a stage, clock hours from the
    firing's start (a span), a moment (``at``, B0.7), a temperature band (where it is read and
    whether rising or falling), or a named event; on a recorded firing's clock (``run``). Empty: the
    whole firing."""

    stage: str | None = absent("A stage's name", "not keyed to a stage")
    hours: list[Duration] | None = absent(
        "A span: from and to, from the start", "not keyed to a span of hours"
    )
    at: Duration | None = absent("A moment: the time from the start", "not keyed to a moment")
    temperature: list[Temperature] | None = absent(
        "A temperature band, lower to higher", "not keyed to a temperature"
    )
    zone: str | None = absent("The part a temperature is read in", "the firing's own reading")
    direction: Literal["rising", "falling"] | None = absent(
        "Which way the temperature is going", "either way"
    )
    event: str | None = absent("An event's name: 'after each stoking'", "not keyed to an event")
    run: str | None = absent(
        "The recorded firing (firing.runs) whose clock the hours or moment are on",
        "the firing's own schedule",
    )

    @model_validator(mode="after")
    def _one_key(self) -> Self:
        keys = [
            k
            for k in (self.stage, self.hours, self.at, self.temperature, self.event)
            if k is not None
        ]
        if len(keys) > 1:
            raise ValueError("key a state by one of stage, hours, at, temperature or event")
        if self.hours is not None and (len(self.hours) != 2 or not self.hours[0] < self.hours[1]):
            raise ValueError(
                f"hours are a span, from the earlier to the later, not {self.hours}: a moment is at"
            )
        if self.temperature is not None and (
            len(self.temperature) != 2 or not self.temperature[0] < self.temperature[1]
        ):
            raise ValueError("a temperature band runs from the lower to the higher")
        if (self.zone is not None or self.direction is not None) and self.temperature is None:
            raise ValueError("zone and direction say where and which way a temperature is read")
        return self

    def key(self) -> tuple[str, object]:
        """What it is keyed by, to compare two states' spans."""
        if self.stage is not None:
            return ("stage", self.stage)
        if self.hours is not None:
            return ("hours", (self.run, tuple(str(h) for h in self.hours)))
        if self.at is not None:
            return ("at", (self.run, str(self.at)))
        if self.temperature is not None:
            return ("temperature", (tuple(str(t) for t in self.temperature), self.direction))
        if self.event is not None:
            return ("event", self.event)
        return ("whole", self.run)


class State(Spec):
    """How far an opening or a damper stands open over part of the firing: a share of its area,
    as a point or a band (11-17-26-inputs.md §2: closed, partly open, open).

    A band is uncertainty about one state, never a range of choices (revision 4, R4-6): 0–100 %
    is every state, so it is refused. The firer's choice is a user's ``input`` with ``accepts``, or
    in a reference design the book's words for each stage, keyed to the stage, not given where the
    book gives no share; the owner's 'report every state' is a run note (``Firing.run_notes``)."""

    when: When = absent("When it stands so", "the whole firing", default_factory=When)
    open: Sourced[Share]
    says: Prose | None = presentation()
    source: Source | None = absent("Why it stands so", "the open share's own source")

    @model_validator(mode="after")
    def _one_state_not_every(self) -> Self:
        one_state(self.open)
        return self


NEAR_EVERY = 0.05
"""How near both shut and open a band on an open share may reach before it is every state but a
sliver, the firer's choice (R5-7: 0–95 %, 5–100 %)."""


def one_state(share: Sourced[Share]) -> None:
    """A band on an open share is an uncertainty about one state, never a range of choices (R4-6):
    one reaching within 5 % of both shut and open (0–100 %, 0–95 %, 5–100 %, R5-7) is every state,
    the firer's choice, and is refused, on the value and on each reading; so in a state and in a
    log row's settings. Its readings are two sources' (R5-7, r4-7): two citing one source (its
    status, block, page, figure, printed or drawn words and owner the same) are the firer's choice
    entered as a conflict, and are refused too."""
    seen: dict[tuple[object, ...], str] = {}
    for one in share.readings or []:
        if one.status is None and one.src is None:
            continue  # a reading that claims no source of its own
        key = (one.status, one.src, one.page, one.figure, one.printed, one.drawn, str(one.owner))
        if key in seen:
            raise ValueError(
                f"the open share's readings {seen[key]} and {one.id} cite one source: two "
                "readings of one share are two sources' (R5-7); the firer's choice is an input "
                "with accepts (a user's design), or the book's words for each stage"
            )
        seen[key] = one.id
    for v in share.every():
        lo, hi = v.least, v.most
        if lo is None or hi is None:
            continue
        low, high = float(lo.to("").magnitude), float(hi.to("").magnitude)
        if low <= NEAR_EVERY and high >= 1.0 - NEAR_EVERY:
            raise ValueError(
                f"an open share of {low * 100:g}–{high * 100:g} % is every state, not an "
                "uncertainty about one (R4-6; within 5 % of shut and of open, R5-7): give the "
                "firer's choice as an input with accepts (a user's design), or the book's words "
                "for each stage, not given where it gives no share; the owner's 'report every "
                "state' is a run note on the firing (run_notes)"
            )


class RunNote(Spec):
    """An instruction for the engine's run (revision 4, R4-6): the owner's 'report every state'
    of an opening the book leaves open, naming the openings and dampers it concerns. Never a
    design value: their states stay as the book gives them, not given where it gives no share,
    and the engine reads the note when it runs."""

    says: Prose = Field(min_length=1, description="What the run is to do")
    about: list[Annotated[str, Field(pattern=NAME)]] = Field(
        min_length=1,
        description="The parts it concerns: openings and dampers, a firebox, burners (any part)",
    )
    source: Source | None = addressed(
        "Whose instruction it is: the owner's answer by key (status owner); asked in a reference "
        "design (R5-7, r4-7), a user's own otherwise"
    )


class Until(FieldSourced):
    """What ends a stage: an event, a cone down, a temperature, or the book's words."""

    event: str | None = absent("An event", "not ended by an event")
    cone: Sourced[Cone] | None = absent("A cone down (its series with it)", "not ended by a cone")
    temperature: Sourced[Temperature] | None = absent("A temperature", "not ended by a temperature")
    says: Prose | None = presentation()

    @model_validator(mode="after")
    def _one_end(self) -> Self:
        if sum(x is not None for x in (self.event, self.cone, self.temperature)) > 1:
            raise ValueError("a stage ends at one of an event, a cone or a temperature")
        if self.event is None and self.cone is None and self.temperature is None and not self.says:
            raise ValueError("say what ends the stage")
        return self


class Stoking(FieldSourced):
    """How a stage is stoked: the holes or fireboxes stoked in turn, and how often."""

    alternates: list[str] | None = absent(
        "Stoked in turn, in this order", "not stoked in turn", default=None
    )
    interval: Sourced[Duration] | None = absent("How often", "the interval isn't recorded")
    says: Prose | None = presentation()


class Stage(FieldSourced):
    """One stage of the firing: what is fired, through what, for how long or until what. Stages
    are ordered by ``after``, never by their place in the file; the first follows none."""

    after: str | None = absent("The stage this one follows", "the first stage")
    brings_up: list[str] = absent("The chambers it fires", "none named", default=[])
    fires: list[str] = absent("The fireboxes or heat sources in use", "none named", default=[])
    fires_one_of: list[str] | None = absent(
        "The fireboxes or heat sources it fires one of, the book not saying which", "none"
    )
    stoked_through: list[str] | None = absent("The openings stoked", "none named")
    stoking: Stoking | None = absent("How it is stoked", "not recorded")
    duration: Sourced[Duration] | None = absent("How long", "until its end, not a time")
    until: Until | None = absent("What ends it", "its duration ends it")
    atmosphere: Sourced[Atmosphere] | None = absent("Its atmosphere", "the firing's own")
    says: Prose | None = presentation()
    source: Source | None = absent("Why it is a stage", "a user's stage")


class Event(Spec):
    """A moment the book names: 'once the first chamber is done', 'after each stoking'."""

    says: Prose = Field(min_length=1)
    source: Source | None = absent("Where the book names it", "a user's event")


class Target(FieldSourced):
    """What a zone reaches: a cone (with its series), a temperature, a hold, or a band of them, or
    not given; at a place (words, a position along the kiln, or a region, c1-16); the whole kiln
    where ``zone`` is ``kiln``."""

    zone: str | Gap = Field(
        description="The part (a chamber) the target is for, or 'kiln' (the whole kiln); "
        "not_given where the book doesn't say which (B0.9)"
    )
    position: Prose | None = absent("'by the firebox', 'at the rear'", "the zone as a whole")
    x: Offset | None = absent("A place along the kiln (with x_to, a region's start)", "no place")
    x_to: Offset | None = absent("A region's end along the kiln", "a place, not a region")
    cone: Sourced[Cone] | None = absent("A cone", "no cone")
    temperature: Sourced[Temperature] | None = absent("A temperature", "no temperature")
    hold: Sourced[Duration] | None = absent("A hold at the top", "no hold")
    during: str | None = absent("The stage it is reached in", "the firing's end")
    purpose: Sourced[str] | None = absent("'bisque only'", "the firing's own")
    condition: Sourced[str] | None = absent("When it applies: 'if the pots are saggared'", "always")

    @model_validator(mode="after")
    def _a_region_from_its_start(self) -> Self:
        if self.x_to is not None and self.x is None:
            raise ValueError("a target's region runs from its x to its x_to: give its x too")
        return self

    def place(self) -> tuple[object, ...]:
        """Where it stands: its position's words, written alike however cased or punctuated ('at
        the top', 'at the top.' and 'At the top!' are one place, r3-11, R5-7), and its x and
        x_to."""
        words = None
        if self.position is not None:
            words = " ".join(re.sub(r"[^\w\s]", " ", self.position.lower()).split())
        return (
            words,
            None if self.x is None else self.x.model_dump_json(),
            None if self.x_to is None else self.x_to.model_dump_json(),
        )


ALWAYS = re.compile(
    r"^(?:always|at all times|every time|in every firing|every firing|each firing|all firings|"
    r"whatever the firing|in any case|regardless)$"
)
"""A condition's words that say it always holds: no condition (R5-7, r4-12)."""


def conditional(t: Target) -> bool:
    """Whether a target holds under a condition of its own, beside its zone's end target (r3-11):
    one naming when it applies. A condition whose words say it always holds ('always') names
    none, so its target is an end target like any other (R5-7, r4-12)."""
    c = t.condition
    if c is None:
        return False
    words = None if c.open else c.taken.value
    if not isinstance(words, str):
        return True
    return ALWAYS.match(" ".join(re.sub(r"[^\w\s]", " ", words.lower()).split())) is None


class Shelves(Spec):
    """A setting's shelves: each shelf's long side (``length``) and short side (``width``), its
    thickness and material, how many a layer, how many layers, and the gap between them. A
    reference design addresses each (a value, or not_given); a user's may give what it knows, the
    translator leaving out shelves not given in full (final-fixes)."""

    length: Annotated[Sourced[Length], PLAIN] | None = addressed("A shelf's long side")
    width: Annotated[Sourced[Length], PLAIN] | None = addressed("A shelf's short side")
    thickness: Annotated[Sourced[Length], PLAIN] | None = addressed("A shelf's thickness")
    material: Sourced[str] | None = addressed("The shelves' material")
    per_layer: Sourced[int] | None = addressed("How many shelves a layer")
    layers: Sourced[int] | None = addressed("How many layers")
    gap: Annotated[Sourced[Length], PLAIN] | None = absent(
        "The gap between shelves side by side", "not recorded"
    )


class Posts(Spec):
    width: Annotated[Sourced[Length], PLAIN]
    depth: Annotated[Sourced[Length], PLAIN]
    height: Annotated[Sourced[Length], HEIGHT]
    material: Sourced[str]
    per_layer: Sourced[int]


class Setting(FieldSourced):
    """The setting in one chamber as the book (or the user) describes it: its furniture, the ware
    to furniture ratio, its clearances from the chamber's faces, the parts its first shelf rests
    on, and its envelope (the stacking space) where it is sized apart from the chamber, as Olsen's
    kits are."""

    chamber: str | Gap = Field(
        description="The chamber it is set in; not_given where the book doesn't say (B0.9)"
    )
    says: Sourced[str] | None = absent("In words", "nothing more is said")
    mass: Sourced[Mass] | None = absent(
        "Its mass: given, not_given, solved for, or derived from the design's own volume and a "
        "sourced density band (never an engine's trace)",
        "not given",
    )
    shelves: Shelves | None = absent("Its shelves", "none given")
    posts: Posts | None = absent("Its posts", "none given")
    ware_ratio: Sourced[float] | None = absent(
        "The ware's weight over the furniture's", "not given"
    )
    fill: Sourced[Share] | None = absent(
        "The share of its chamber the setting fills ('about two thirds of the chamber')",
        "not given",
    )
    clearances: dict[str, Annotated[Sourced[Length], PLAIN]] | None = absent(
        "From a face of the chamber (its name) to the setting", "none given"
    )
    channels: Sourced[str] | None = absent("Flame paths left in it", "none given")
    rests_on: list[str] | None = absent(
        "The parts its first shelf rests on (bag walls, rowlocks)", "the floor"
    )
    length: Annotated[Sourced[Length], PLAIN] | None = absent(
        "The stacking space along x", "the chamber's"
    )
    width: Annotated[Sourced[Length], PLAIN] | None = absent(
        "The stacking space across y", "the chamber's"
    )
    height: Annotated[Sourced[Length], HEIGHT] | None = absent(
        "The stacking space's height", "the chamber's"
    )
    z_from: Offset | None = absent("Its foot: a setter shelf, the floor", "the floor")
    volume: Sourced[Volume] | None = absent("A printed volume", "none printed")
    volume_is: (
        Sourced[
            Literal[
                "stacking",
                "inside",
                "to-springline",
                "to-crown",
                "bounding-box",
                "not-stated",
            ]
        ]
        | None
    ) = absent(
        "What a printed volume measures: the stacking space, the inside (to the crown), the box "
        "below the springline, a bounding box",
        "no volume printed",
    )


class FuelUse(FieldSourced):
    """Fuel as the book gives it (B0.8): a mass, a stacked or liquid volume (a quarter cord, 60
    gallons) or a count of units (shovels, bundles) with the unit's mass as its sourced conversion;
    for a firing, a stage, a stoking or an hour, per firebox or for the kiln; fuel per stoking at
    its interval (c2-27, c2-54, c3-17). A validation datum, never an input; the user's own
    estimate belongs to the site."""

    fuel: str | Gap = Field(
        description="The fuel part burned; not_given where the book doesn't say (B0.9)"
    )
    amount: Sourced[Mass] | None = absent("A mass", "not given as a mass")
    volume: Sourced[Volume] | None = absent(
        "A stacked volume (a quarter cord) or a liquid one (60–75 gallons)", "not given as a volume"
    )
    count: Sourced[Number] | None = absent(
        "How many of its unit (a number: three and a half shovels)", "not given as a count"
    )
    unit: Sourced[str] | None = absent("What one is: 'shovelful', 'bundle'", "no unit")
    unit_mass: Sourced[Mass] | None = absent(
        "One unit's mass: the count's conversion to a mass, sourced", "not given"
    )
    per: Sourced[Literal["firing", "stage", "stoking", "hour"]] | None = absent(
        "What the amount is for", "the firing (or its stage)"
    )
    each: Sourced[Literal["firebox", "kiln"]] | None = absent(
        "Per firebox, or for the kiln", "for the kiln"
    )
    interval: Sourced[Duration] | None = absent(
        "Fuel per stoking's interval: how often it is put in", "not stoked at an interval"
    )
    form: Sourced[str] | None = absent("As printed: 'bundles', 'cords'", "not printed")
    stage: str | None = absent("The stage it is for", "the whole firing")
    rate: Sourced[str] | None = absent("The stoking rate as printed", "not printed")

    @model_validator(mode="after")
    def _a_quantity_of_its_kind(self) -> Self:
        if self.unit_mass is not None and self.count is None:
            raise ValueError("unit_mass converts a count to a mass: give the count and its unit")
        if self.amount is None and self.volume is None and self.count is None and not self.rate:
            raise ValueError(
                "give the fuel's quantity: a mass (amount), a stacked or liquid volume (volume) "
                "or a count of its unit (count), or its rate as printed (rate)"
            )
        if self.count is not None and self.unit is None and self.form is None:
            raise ValueError("a count says what one is (unit: 'shovelful'), or its form as printed")
        per = self.per.every() if self.per is not None else []
        stoking = any(p.value == "stoking" for p in per)
        if stoking and self.interval is None:
            raise ValueError(
                "fuel per stoking says its interval (interval: how often; not_given where the "
                "book doesn't give it)"
            )
        if self.interval is not None and not stoking:
            raise ValueError("interval is fuel per stoking's: say per: stoking")
        return self


class Addition(FieldSourced):
    """Something put into the kiln as it fires that isn't fuel: salt, soda, ash; through openings,
    into a part, or onto one (coals on a roof), or by a way not given."""

    what: Sourced[Literal["salt", "soda", "ash", "coals", "other"]]
    through: list[str] | Gap | None = absent(
        "The openings it goes in by; not_given where the book doesn't say which (B0.9)",
        "into or onto a part",
    )
    into: str | None = absent("The part it is poured into", "through openings")
    onto: str | None = absent("The part it is put on", "through openings")
    when: When = absent("When it goes in", "not said: the whole firing", default_factory=When)
    amount: Sourced[Mass] | None = absent("How much", "not given")
    says: Prose | None = presentation()
    source: Source | None = absent("Where the book gives it", "a user's addition")

    @model_validator(mode="after")
    def _a_way_in(self) -> Self:
        if self.through is None and self.into is None and self.onto is None:
            raise ValueError(
                "say how it goes in: through openings, into or onto a part, or not_given"
            )
        return self


class FiringOption(Spec):
    """A choice the book gives the firer (a flue left open or shut, a damper set for reduction):
    the states it sets on openings and dampers by name."""

    says: Prose = Field(min_length=1)
    sets: dict[str, list[State]] | None = absent("The states it sets", "none")
    source: Source | None = absent("Where the book gives it", "a user's option")


class ConeReading(FieldSourced):
    """A cone seen in a firing: which (its series with it), its state, and where it stood."""

    cone: Sourced[Cone]
    state: Sourced[Literal["bending", "soft", "touching", "down", "flat", "not-down"]] | None = (
        absent("Its state, as printed", "not printed")
    )
    zone: str | None = absent("The part it stood in", "the kiln")
    place: Prose | None = absent("Where it stood, as printed: 'bottom', 'top front'", "not said")
    x: Offset | None = absent("Where along the kiln", "not placed")


class LogEntry(Spec):
    """One row of a logged firing (B0.7): when (a moment, or a span), the temperature, the cones
    seen by place with their state, the openings' and dampers' settings, the fuel put in, notes,
    and the row's source."""

    when: When
    temperature: Sourced[Temperature] | None = absent("The temperature read", "none read")
    cones: list[ConeReading] | None = absent("The cones seen", "none")
    sets: dict[str, Sourced[Share]] | None = absent(
        "An opening's or damper's name: its open share", "none set"
    )
    fuel: list[FuelUse] | None = absent("The fuel put in", "none recorded")
    says: Sourced[str] | None = absent("The row's notes", "none")
    source: Source | None = absent("The row's source (its table, its line)", "a user's log")

    @model_validator(mode="after")
    def _each_setting_one_state(self) -> Self:
        for share in (self.sets or {}).values():
            one_state(share)  # a log row's settings are states (R5-7)
        return self


class Observation(FieldSourced):
    """What the book reports of the kiln in use, tied to the parts and stages it concerns (a face
    is refused, c1-46, r3-18): a check for the engine's prediction, never an input. A firing's
    results are observations by place (cones at the top and bottom, their spread, c3-11), not
    words."""

    about: list[str] = Field(min_length=1, description="The parts or stages it concerns")
    when: When | None = absent("When", "the whole firing")
    says: Sourced[str]
    cones: list[ConeReading] | None = absent("The cones seen, by place", "none")
    spread: Sourced[Number] | None = absent(
        "The cones of difference between the places it is about (0 for even), never negative",
        "not given",
    )
    temperature: Sourced[Temperature] | None = absent("A temperature it reports", "none")
    duration: Sourced[Duration] | None = absent(
        "A time it reports: hours at top temperature over the kiln's years of firing", "none"
    )

    @model_validator(mode="after")
    def _a_spread_is_a_difference(self) -> Self:
        for x in self.spread.every() if self.spread is not None else []:
            ends = [v for v in (x.value, x.least, x.most, x.nominal) if v is not None]
            if any(float(v) < 0 for v in ends):
                raise ValueError("a spread is the cones of difference between places: not negative")
        return self


class DraftReading(FieldSourced):
    """One reading of the draft (c2-48: the text's cross-draft against the heading's downdraft)."""

    id: str = Field(pattern=NAME)
    taken: bool = absent("The reading the design runs on", "not the one taken", default=False)
    named: Prose | None = absent("The book's words for it", "not named")
    kinds: list[DraftKind] = Field(min_length=1)
    source: Source | None = absent("Where the book gives it", "a user's reading")


class Draft(FieldSourced):
    """The draft as the book names it ('an updraught tunnel'), beside the kinds of draft the
    engine knows; several where the kiln's draft changes or its chambers differ; or the book's
    readings side by side (``readings``, one taken)."""

    named: Prose | None = absent("The book's words for it", "not named")
    kinds: list[DraftKind] | None = addressed("The kinds of draft", group="draft", min_length=1)
    source: Source | None = absent("Where the book gives it", "a user's draft")
    readings: list[DraftReading] | None = addressed("Readings side by side", group="draft")
    not_given: NotGiven | None = addressed("The book doesn't give it", group="draft")

    @model_validator(mode="after")
    def _kinds_or_a_gap(self) -> Self:
        given = (
            (self.kinds is not None) + (self.not_given is not None) + (self.readings is not None)
        )
        if given != 1:
            raise ValueError("give the draft's kinds, its readings, or say it is not_given")
        if self.not_given is not None and self.not_given.candidates:
            candidates_fit(list[DraftKind], self.not_given.candidates)
        if self.readings is not None:
            ids = [r.id for r in self.readings]
            if (
                len(ids) < 2
                or len(set(ids)) != len(ids)
                or sum(r.taken for r in self.readings) != 1
            ):
                raise ValueError("give two or more readings of the draft, each its id, one taken")
        return self

    @property
    def taken_kinds(self) -> list[DraftKind] | None:
        if self.readings is not None:
            return next(r.kinds for r in self.readings if r.taken)
        return self.kinds


class FiringRun(Spec):
    """A recorded firing of the kiln (B0.7, c2-26): its time, start, fuel, log and results, and the
    conditions it was fired under (a place, an elevation)."""

    says: Prose = Field(min_length=1)
    time: Sourced[Duration] | None = absent("Its time", "not recorded")
    start: Prose | None = absent("Its clock start, as printed: 'approximately 2.30pm'", "not given")
    elevation: Annotated[Sourced[Length], HEIGHT] | None = absent(
        "The elevation it was fired at, where not the kiln's", "the kiln's own"
    )
    place: Sourced[str] | None = absent("Where it was fired, where not the kiln's", "the kiln's")
    fuel: dict[str, FuelUse] | None = absent("Its fuel", "not recorded")
    log: list[LogEntry] | None = absent("Its log", "not logged")
    observations: dict[str, Observation] | None = absent("Its results", "none recorded")
    targets: dict[str, Target] | None = absent("What it fired to", "the firing's targets")
    source: Source | None = absent("Where the book gives it", "a user's run")


class Firing(FieldSourced):
    draft: Draft = Field(
        description="The draft as the book names it, kept apart from the gas path the parts define"
    )
    atmosphere: Sourced[Atmosphere] | None = addressed("The firing's atmosphere")
    time: Sourced[Duration] | None = absent(
        "A recorded firing's time (a check, not an input)", "none recorded"
    )
    time_is: Sourced[Literal["heating", "cycle", "not-stated"]] | None = absent(
        "Whether the time is the heating only or the whole cycle with its cooling", "not said"
    )
    target_time: Sourced[Duration] | None = absent(
        "The time the user wants: the engine solves the burners for it", "none: the engine's own"
    )
    stages: dict[str, Stage] | None = absent("The stages, ordered by after", "one stage")
    events: dict[str, Event] | None = absent("The events it names", "none")
    targets: dict[str, Target] | None = addressed("The targets: a value or not_given each")
    settings: dict[str, Setting] | None = absent("The settings by chamber", "none given")
    fuel: dict[str, FuelUse] | None = absent("The fuel the book gives a firing", "none given")
    additions: dict[str, Addition] | None = absent("Salt, soda, ash", "none")
    options: dict[str, FiringOption] | None = absent("The firer's choices", "none")
    log: list[LogEntry] | None = absent("The firing's log", "not logged")
    observations: dict[str, Observation] | None = absent("What the book reports", "none")
    runs: dict[str, FiringRun] | None = absent("Recorded firings, by name", "none recorded")
    typical: str | None = absent(
        "The recorded firing (runs) the firing's own schedule is", "none named typical"
    )
    run_notes: dict[str, RunNote] | None = absent(
        "The owner's or the user's instructions for the engine's run (report every state of an "
        "opening the book leaves open), never a design value (revision 4, R4-6)",
        "none",
    )

    @model_validator(mode="after")
    def _one_end_target_a_place(self) -> Self:
        found: dict[tuple[object, ...], list[str]] = {}
        for zone, keys in end_targets(self).items():
            for key in keys:
                t = (self.targets or {})[key]
                if conditional(t) or t.purpose is not None:
                    continue  # a conditional target, or one with a purpose of its own (a maker's
                    # rated top, c4-19), stands beside the zone's own (r3-11, R5-7)
                found.setdefault((zone, *t.place()), []).append(key)
        for (zone, *_), keys in found.items():
            if len(keys) > 1 and zone != NO_ZONE:
                raise ValueError(
                    f"{zone} has {len(keys)} end targets at one place ({', '.join(keys)}): a cone "
                    "and a temperature for one zone at one place are one target; give them as one, "
                    "say where each stands, or the condition one holds under"
                )
        if self.typical is not None and self.typical not in (self.runs or {}):
            raise ValueError(f"typical names {self.typical!r}, which isn't one of the runs")
        return self


def last_stages(f: Firing) -> list[str]:
    """The stages no other stage follows (one, in a well-ordered firing)."""
    stages = f.stages or {}
    followed = {s.after for s in stages.values() if s.after is not None}
    return [k for k in stages if k not in followed]


NO_ZONE = ""
"""The zone key of a target whose zone isn't given (B0.9): no part's, and no reader's."""


def zone_of(t: Target) -> str:
    """A target's zone: its part, 'kiln', or ``NO_ZONE`` where it isn't given."""
    return t.zone if isinstance(t.zone, str) else NO_ZONE


def end_targets(f: Firing) -> dict[str, list[str]]:
    """Each zone's end targets, by key: the targets with no ``during``, or during the stage no
    other stage follows; never chosen by their order in the file. A target whose zone isn't given
    is keyed ``NO_ZONE``."""
    last = set(last_stages(f)) if f.stages else set[str]()
    out: dict[str, list[str]] = {}
    for key, t in (f.targets or {}).items():
        if t.during is None or (t.during in last and len(last) == 1):
            out.setdefault(zone_of(t), []).append(key)
    return out
