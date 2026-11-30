"""The kiln's named parts (ADR 0018).

A kiln is a set of named parts: chambers, roofs, walls, fireboxes, openings, bag walls, posts,
flues, chimneys, dampers, restraints, the shell, the fuels and the heat sources (burners and their
gas supply, elements, oil drips), and the parts that move (a car, a hung door, a lid). Each is
placed in the kiln's one frame (``frame.py``) and refers to the others by name, never by its place
in a list. A part may belong to a neighbouring structure (``of``, B0.15): context, not this kiln.

The words, each for one thing (ADR 0018, "Words"):

- a part's **size** is inside unless its value's ``faces`` or ``ends`` say otherwise (each end
  measured to the part's inner face, its outer face, a named wall's far face, an open end or a step,
  B0.11); a chamber's ``width`` and a station's are the floor's, at the floor's level;
- a box-like part's ``length`` runs along its ``axis`` and its ``width`` across it, level; its
  ``x_from`` is its front face and ``y_centre`` its centre line, so its faces are worked out one
  way (``derive.py``): front = x_from, back = x_from + its size along x, right = y_centre − half its
  size along y (at x, where stations or an outline give its plan), left = y_centre + half;
- a **vault** is a roof whose arched section runs along a line (across or along the kiln), a
  **dome** one curved both ways; an **arch** is an opening's or a firebox's arched head, never a
  roof's form; the curve itself is the **profile**;
- a roof's **crown** is its inside's highest line (a vault) or point (a dome), and the region about
  it; its **flanks** are its sides between the springings and the crown; a part's **top** is its
  upper end (a wall's, a chimney's, a bag wall's), never a roof's;
- a firebox's **stoking faces** (``stoking.faces``) are the faces fuel goes in through; its
  **air inlets** are the openings the air comes in by (role ``air-inlet``, an ash pit's open
  mouth ``ash-pit-mouth``, or a ``mouth`` left open while firing); the two are apart: a **stoke
  hole** is a hole fuel is put through (in a door, a wall or a mouth's bricking), covered after
  each stoking, and never the air's way in (the owner, 11-17-26-inputs.md §3); a firebox's
  **mouth** (role ``mouth``) is the opening of its stoking face as a whole;
- a firebox's **width** is its inside across its axis, its mouth's width the mouth opening's; its
  **top** is its roof's inside top: ``z`` for a flat roof, ``z_crown`` for an arched one, the
  floor's underside for a firebox under the chamber's floor;
- a **wall** part stands between spaces (or a space and the outside); a part's **walls** are its
  own enclosing linings by face and by height; a lining ends in its **backing** (the earth, a hill,
  the air, another part), apart from its layers.

Every length field's type says which qualifiers it takes and the rule that applies each
(``values.Takes``: a part's size, ``SizeX``, ``SizeY``, ``SizeAlong``, ``SizeAcross`` or
``SizeRound`` by the way it runs (``values.Runs``), a ``Section``, an opening's ``Clear`` size, a
``Pitch``, a ``Height``, a ``Plain`` length); every field with a default says what reference mode
asks of it.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

import pint
from pydantic import Field, model_validator

from kilndesigner.design2.firing import State
from kilndesigner.design2.frame import Axis
from kilndesigner.design2.values import (
    ACROSS_AXIS,
    ACROSS_Y,
    ALONG_AXIS,
    ALONG_PATTERN,
    ALONG_SPAN,
    ALONG_X,
    DISTANCE,
    GAP,
    HEIGHT,
    NAME,
    OPENING,
    PITCH,
    PITCH_LINE,
    PLAIN,
    ROUND,
    SECTION,
    SIZE,
    WITHIN,
    Angle,
    Area,
    FieldSourced,
    Gap,
    NotGiven,
    Number,
    Offset,
    Prose,
    Ratio,
    Share,
    Source,
    Sourced,
    Spec,
    Volume,
    ZPoint,
    absent,
    addressed,
    presentation,
    settled,
)
from kilndesigner.units import (
    Current,
    Density,
    Flow,
    HeatingValue,
    Length,
    Mass,
    Power,
    Pressure,
    QuantityField,
    Temperature,
    Voltage,
)

type Face = Literal[
    "front",
    "back",
    "left",
    "right",
    "floor",
    "top",
    "crown",
    "wall",
    "surface",
    "flank-front",
    "flank-back",
    "flank-left",
    "flank-right",
    "bricking",
    "leaf",
    "foot",
    "grate",
]
"""A part's faces, named in the frame: a firebox's left face is the one at +y, whichever way it
runs. 'wall' is a round plan's curved wall; 'crown', 'surface' (anywhere on it, placed by x and y)
and the flanks are a roof's; 'bricking' is a door's bricking (the openings built into it), 'leaf'
its door leaf (the openings through a hinged, hung or cased door: its spy holes); 'top' a part's
upper end; 'foot' a chimney's or a bag wall's foot; 'grate' a firebox's grate (a brick-arch grate's
holes)."""

type Run = Literal["along", "across"]
"""Along the draft (x), or across it (y)."""

SizeX = Annotated[Sourced[Length], SIZE, ALONG_X]
"""A part's size along x: its ends its front and back."""
SizeY = Annotated[Sourced[Length], SIZE, ACROSS_Y]
"""A part's size across y: its ends its right and left."""
SizeAlong = Annotated[Sourced[Length], SIZE, ALONG_AXIS]
"""A firebox's size along its axis."""
SizeAcross = Annotated[Sourced[Length], SIZE, ACROSS_AXIS]
"""A firebox's size across its axis."""
SizeRound = Annotated[Sourced[Length], SIZE, ROUND]
"""A round part's diameter."""
Section = Annotated[Sourced[Length], SECTION]
"""A flue's section: less its walls on its one face (``wall``)."""
SectionX = Annotated[Sourced[Length], SECTION, ALONG_X]
"""A chimney section's depth along x: less its front and back walls."""
SectionY = Annotated[Sourced[Length], SECTION, ACROSS_Y]
"""A chimney section's width across y: less its right and left walls."""
SectionRound = Annotated[Sourced[Length], SECTION, ROUND]
"""A round section's diameter: less its round wall."""
Clear = Annotated[Sourced[Length], OPENING]
Pitch = Annotated[Sourced[Length], PITCH]
"""A pattern's spacing along no axis of the frame (round a ring or a loop, a grate's bars')."""
PitchAlong = Annotated[Sourced[Length], PITCH_LINE, ALONG_PATTERN]
"""A row's spacing, along its pattern's axis."""
PitchX = Annotated[Sourced[Length], PITCH_LINE, ALONG_X]
PitchY = Annotated[Sourced[Length], PITCH_LINE, ACROSS_Y]
ClearGap = Annotated[Sourced[Length], GAP]
"""The clear gap between a pattern's members (a grate's bars')."""
Height = Annotated[Sourced[Length], HEIGHT]
Plain = Annotated[Sourced[Length], PLAIN]
WithinAlong = Annotated[Sourced[Length], WITHIN, ALONG_AXIS]
"""A size laid between its host's walls along its firebox's axis (a grate's, an ash pit's)."""
WithinAcross = Annotated[Sourced[Length], WITHIN, ACROSS_AXIS]
"""A size laid between its host's walls across its firebox's axis."""
WithinSpan = Annotated[Sourced[Length], WITHIN, ALONG_SPAN]
"""A roof station's span, between the walls of what the roof is over."""
Len = Plain
Ang = Sourced[Angle]
Rat = Sourced[Ratio]
Pct = Sourced[Share]
Num = Sourced[int]
Txt = Sourced[str]

EnergyPerVolume = Annotated[
    pint.Quantity,
    QuantityField("[energy] / [length] ** 3", "1000 BTU/ft**3", "heating value per volume"),
]

type VolumeIs = Literal[
    "inside", "to-crown", "to-springline", "stacking", "bounding-box", "outside", "not-stated"
]
"""What a printed volume measures (c1-10, c2-18): the inside to the crown (``inside`` and
``to-crown`` alike), the box below the springline, the stacking space, a bounding box, the
outside, or not stated."""

type AreaIs = Literal["clear", "outside", "plan", "open", "not-stated"]
"""What a printed area measures (B0.6): an opening's or a section's clear area (as its sizes run),
over its walls, a floor's or a grate's plan, the open area between a grate's bars, or not
stated."""


class PartBase(FieldSourced):
    says: Prose | None = presentation("What the part is, in words")
    source: Source | None = addressed("Why the part is in the design: printed, drawn, the owner's")
    like: str | None = absent(
        "Another part of the same kind this one copies, its own fields given here replacing the "
        "copy's: one record, so a correction to it reaches both; the copy's own source says why "
        "it is taken as its base (A4), and the base's name in what it inherits becomes its own",
        "a part written in full",
    )
    mirror: Literal["y"] | None = absent(
        "With like: the copy reflected across the frame's centre line (y = 0), its left and right "
        "swapped",
        "not reflected",
    )
    of: str | None = absent(
        "The neighbouring structure it belongs to (the design's neighbours): context that bounds "
        "this kiln, not fired with it (B0.15)",
        "this kiln's own part",
    )
    inherited: tuple[str, ...] = Field(
        default=(),
        exclude=True,
        description="Set when the design is read: the fields a copy takes from the part it copies",
        json_schema_extra={"reference": "presentation"},
    )


# ---- linings -------------------------------------------------------------------------------

type Construction = Literal[
    "stretchers",
    "headers",
    "rowlocks",
    "soldiers",
    "cast",
    "rammed",
    "folded-fibre",
    "blanket",
    "rolled-tatami",
    "raw-blocks",
    "stone",
    "plaster",
    "earth",
]


class LayerUnit(Spec):
    """A layer's unit as laid (a brick, a block, a tile; final-fixes): its shape in words and its
    sizes, where the book gives them."""

    shape: Txt | None = absent(
        "Its shape, as drawn or named: 'conical, a hole along its axis'", "not said"
    )
    length: Plain | None = absent("Its length", "not given")
    width: Plain | None = absent("Its width", "not given")
    height: Plain | None = absent("Its height as laid (a brick's thickness)", "not given")


class Layer(FieldSourced):
    """One layer, from the hot face out: the book's material, and the library material the engine
    computes with (a stand-in where the book names none or the library lacks it), never one taken
    for the other; or a user's castable mix (``mix``). Its unit as laid, its part in an arch
    (``role``), a round wall's ring turning and the courses' bond, where given."""

    material: Txt = Field(description="The material as the book (or the user) names it")
    library: Txt | None = absent(
        "The library material computed with, and why it stands in", "none named for the engine"
    )
    mix: str | None = absent("A castable mix of the design's (mixes)", "not a user's mix")
    thickness: Plain
    unit: LayerUnit | None = absent(
        "Its unit as laid: a brick's, a block's or a tile's shape and sizes", "not said"
    )
    construction: Sourced[Construction] | None = absent("How it is laid", "not said")
    mortar: Txt | None = absent("Its joints' mortar, as named", "not said")
    role: Sourced[Literal["ring", "load", "insulation", "face"]] | None = absent(
        "In a roof or an arched head (c4-24): the layer is its hot face, the arch's ring, its "
        "load only, or insulation; they run in that order from the hot face out",
        "not said",
    )
    bonded: Sourced[bool] | None = absent(
        "Whether it is bonded to the layer inside it as one ring", "not said"
    )
    rings: Sourced[Literal["cut", "mortar", "featheredge", "arch"]] | None = absent(
        "A round wall's rings: how each course turns (cut straights, mortar, featheredge, arch "
        "bricks)",
        "not said",
    )
    bond: Sourced[Literal["stacked", "staggered"]] | None = absent("The courses' bond", "not said")
    courses: Num | None = absent("How many courses it is", "not counted")

    @model_validator(mode="after")
    def _one_material_computed_with(self) -> Self:
        if self.library is not None and self.mix is not None:
            raise ValueError(
                "a layer is computed with a library material or with a mix of the design's "
                "(mix), not both"
            )
        return self


class Backing(FieldSourced):
    """What a lining ends in beyond its layers (B0.12): the ground or earth, a hill, the air, or
    another part (by name). It is apart from its layers, so a backing of unbounded or unknown
    extent (its thickness not given) doesn't make the layers' total not given: the anagama's 9 in
    of fired clay stands against the hill it is dug into."""

    by: Sourced[Literal["earth", "ground", "hillside", "air", "part"]]
    part: str | None = absent("The part, where it is a part", "not a part")
    thickness: Plain | None = absent("Its own thickness, where it is bounded", "unbounded")

    @model_validator(mode="after")
    def _a_part_by_name(self) -> Self:
        by = settled(self.by)
        if by is not None and (by == "part") != (self.part is not None):
            raise ValueError("a lining backed by another part names it (part), and only it does")
        return self


class Lining(FieldSourced):
    """A part's layers, hot face first, on the faces it names (``[all]``: every face the part
    has; a part's ``walls`` name them, a floor's, a roof's or an opening's lining is its one
    surface's) and over the band of height it covers; or its total thickness alone; or not
    given; and what it ends in (``backing``)."""

    faces: list[Face | Literal["all"]] | None = absent(
        "The faces it lines (a part's walls name them)", "its part's one surface", default=None
    )
    z_from: Offset | None = addressed(
        "Its foot: the band of height it covers starts here", when="has:faces"
    )
    z_to: Offset | None = addressed("Its head: the band ends here", when="has:faces")
    thickness: Plain | None = addressed(
        "Its total, where the book gives it (with or without layers; else its layers' sum)",
        group="lining",
    )
    layers: list[Layer] | None = addressed("Its layers, hot face out", group="lining", min_length=1)
    backing: Backing | None = absent("What it ends in beyond its layers", "the air")
    not_given: NotGiven | None = addressed("The book doesn't give it", group="lining")

    @model_validator(mode="after")
    def _layers_or_a_gap(self) -> Self:
        given = self.layers is not None or self.thickness is not None
        if given == (self.not_given is not None):
            raise ValueError("give a lining its layers or its thickness, or say it is not_given")
        if self.faces is not None and "all" in self.faces and len(self.faces) > 1:
            raise ValueError("a lining on all faces names no others")
        return self

    def covers(self, face: str) -> bool:
        return self.faces is not None and (face in self.faces or "all" in self.faces)


# ---- patterns: members on any repeated thing (B0.3) -----------------------------------------


class Row(FieldSourced):
    """Members in a row along one axis, at a pitch from the first one's centre (its ``faces``:
    centres, or clear between them, plus the members' size). A row along x in a sloping floor's
    wall may follow the floor (``follows``), each member's z read off the floor at its own x."""

    type: Literal["row"]
    axis: Axis
    first: Offset
    pitch: PitchAlong
    follows: Literal["floor"] | None = absent("Follows the floor's slope", "level")


class Evenly(FieldSourced):
    """Members spread evenly over a stretch, with equal gaps at both ends and between them."""

    type: Literal["evenly"]
    axis: Axis
    start: Offset
    end: Offset


class Ring(FieldSourced):
    """Members evenly round a ring, their centres on its radius, at bearings from ``phase``."""

    type: Literal["ring"]
    radius: Plain
    radius_to: Sourced[Literal["inner-face", "centre", "outer-face", "not-stated"]] = Field(
        description="Which point of a hole through a thick wall the radius reaches"
    )
    x_centre: Offset
    y_centre: Offset
    phase: Ang | None = addressed("The first one's bearing from +x towards +y")
    pitch: Pitch | None = absent(
        "Their spacing round the ring, where the book prints it (measured arc or chord)",
        "worked from the count",
    )


class Grid(FieldSourced):
    """Members in a grid: ``along_x`` along x and ``along_y`` along y, each at its pitch from the
    first one's centre."""

    type: Literal["grid"]
    first_x: Offset
    first_y: Offset
    pitch_x: PitchX
    pitch_y: PitchY
    along_x: Num
    along_y: Num


class Loop(FieldSourced):
    """Members evenly round a closed path (c3-10): round a part's inside faces at an inset from
    them (a rectangle's four sides, a circle's wall), at a level, starting from a face
    (``phase``), by its count; its spacing along the path, where the book prints it, is checked
    against the path's length over the count."""

    type: Literal["loop"]
    around: str = Field(description="The part whose faces the path runs round")
    inset: Plain = Field(description="How far in from the faces the members' centres run")
    z: Offset | None = addressed("The path's level")
    phase: Face | None = absent("The face the first member stands on", "not said")
    first: Plain | None = absent(
        "The first member's distance along the path from the corner its face starts at (p.171's "
        "6 to 12 in from the corners; R5-10)",
        "spread evenly from the path's start",
    )
    pitch: Pitch | None = absent(
        "Their spacing along the path, where the book prints it", "worked from the count"
    )


class Between(FieldSourced):
    """Members laid in the gaps between another repeated thing's members (c2-8): one at the
    middle of each gap between its successive members, so the floor's flue holes lie between the
    ring arches that carry it. ``of`` is the path to the thing whose gaps they lie in (a floor's
    supports, ``chamber.floor.supports``, or a part with a row): its pattern a row, along whose
    axis they lie."""

    type: Literal["between"]
    of: str = Field(description="The path to the repeated thing whose gaps they lie in")


type Pattern = Annotated[Row | Evenly | Ring | Grid | Loop | Between, Field(discriminator="type")]


class Member(FieldSourced):
    """One member of a repeated thing where it differs from the rest, or where others name it
    (B0.3): its number in the pattern's order (from 1), its name (a chimney's flue, which its
    damper, its passive air and the firing's states name as ``<part>.<name>``), and what is its
    own (a size, a place, its states, what it closes, its source, or that it isn't there). A
    member's own place replaces the pattern's on that axis; it doesn't offset it."""

    n: int = Field(ge=1)
    name: str | None = absent(
        "Its name, by which others name it as <part>.<name>: never one of its part's faces",
        "named by its number alone",
        pattern=NAME,
    )
    at: list[str] | None = absent(
        "A damper's member: the openings, parts or named members it closes (a chimney's flue)",
        "the damper's own",
    )
    width: Clear | None = absent("Its own width", "the pattern's")
    height: Clear | None = absent("Its own height", "the pattern's")
    length: Clear | None = absent(
        "Its own length along x, in plan (a floor opening's; never on a plumb wall)",
        "the pattern's",
    )
    depth: Clear | None = absent("Its own depth (a flue's, along x)", "the pattern's")
    diameter: Clear | None = absent("Its own diameter", "the pattern's")
    x: Offset | None = absent("Its own x", "the pattern's")
    y: Offset | None = absent("Its own y", "the pattern's")
    z: Offset | None = absent("Its own z", "the pattern's")
    bearing: Ang | None = absent("Its own bearing (a ring's)", "the pattern's")
    states: list[State] | None = absent("Its own states", "the opening's")
    not_given: NotGiven | None = absent("It isn't there, or isn't known", "it is there")
    says: Prose | None = presentation()
    source: Source | None = absent("Why it differs", "the opening's source")


def members_of(holder: Any, *, closes: bool = False) -> None:
    """One rule for the members of every repeated thing (B0.3): they are a pattern's, or a
    count's where nothing lays them out (a chimney segmented in thirds); ``at`` (what a member
    closes) is a damper's member's."""
    members: list[Member] = getattr(holder, "members", None) or []
    if members and holder.pattern is None and holder.count is None:
        raise ValueError("members are a pattern's or a count's: give the pattern, or the count")
    if not closes and any(m.at is not None for m in members):
        raise ValueError("a member's at is what a damper's member closes: this isn't a damper")


# ---- chambers ------------------------------------------------------------------------------

type Plan = Literal["rectangle", "circle", "polygon", "outline"]
type FloorSurface = Literal[
    "flat",
    "domed",
    "arched",
    "ring-arches",
    "umbrella",
    "shelves-over-channels",
    "hearth-with-channels",
    "slab-clear",
    "setter-tiles",
    "sand",
    "tiered",
]
type Holds = Literal["ware", "fire", "ware-and-fire", "nothing"]


class Station(Spec):
    """A chamber's plan width at a place along the run (frame x), where the plan changes; the
    width is the floor's, as the chamber's own (its faces by the chamber's walls there). Between
    stations the width runs straight, or on an arc (``curve``, by its radius)."""

    x: Offset
    width: SizeY
    y_centre: Offset | None = addressed("Its centre line at the station")
    curve: Sourced[Literal["straight", "convex", "concave"]] | None = absent(
        "How the side runs from this station to the next", "straight"
    )
    radius: Plain | None = addressed(
        "The arc's radius to the next station", when="curve!=straight&has:curve"
    )


class Segment(Spec):
    """One named segment of an outline (B0.4), a plan's or a section's: straight or an arc, from
    its start to its end, each end placed in the frame on the outline's two axes (a plan's x and
    y; a section's z and the axis across its span: y for a vault spanning across or a dome, x for
    a vault spanning along). An arc runs on its radius (a radius fitted to printed sizes is a
    sourced value like any other) and bows out of the outline or into it; it is the shorter arc
    of its radius through its ends, so an arc of more than a half circle is written as two. The
    segments chain end to start, found by their ends, never by their order in the file: a plan's
    round the plan, a section's from one springing over the crown to the other."""

    shape: Sourced[Literal["straight", "arc"]]
    x_from: Offset | None = absent("Its start's x", "a section across the span: on y and z")
    y_from: Offset | None = absent("Its start's y", "a section along the span: on x and z")
    z_from: Offset | None = absent("Its start's z", "a plan's segment: on x and y")
    x_to: Offset | None = absent("Its end's x", "a section across the span: on y and z")
    y_to: Offset | None = absent("Its end's y", "a section along the span: on x and z")
    z_to: Offset | None = absent("Its end's z", "a plan's segment: on x and y")
    radius: Plain | None = addressed("An arc's radius", when="shape=arc")
    bows: Sourced[Literal["out", "in"]] | None = addressed(
        "Whether an arc bows out of the outline (convex) or into it (concave)", when="shape=arc"
    )

    @model_validator(mode="after")
    def _ends_on_two_axes(self) -> Self:
        start = tuple(a for a in "xyz" if getattr(self, f"{a}_from") is not None)
        end = tuple(a for a in "xyz" if getattr(self, f"{a}_to") is not None)
        if start != end or len(start) != 2:
            raise ValueError(
                "a segment's start and end are each placed on the outline's two axes: x and y "
                "in a plan, z and y (or x) in a section"
            )
        shapes = {r.value for r in self.shape.every()}
        if shapes == {"straight"} and (self.radius is not None or self.bows is not None):
            raise ValueError("radius and bows are an arc's: a straight segment has neither")
        return self

    @property
    def plane(self) -> tuple[Axis, Axis]:
        """The outline's two axes, in the frame's order: (x, y) in plan; (y, z) or (x, z) in a
        section, its level second."""
        found: list[Axis] = [a for a in ("x", "y", "z") if getattr(self, f"{a}_from") is not None]
        return (found[0], found[1])


class Stretch(Spec):
    """A stretch of floor along the run: its level at its start and at its end, both positions in
    z (one sign rule: up is +z), the floor's level at its walls. Steps are where one stretch's level
    meets the next's; a step inside a chamber is two stretches. The stretches tile the chamber front
    to back."""

    x_from: Offset | None = absent("Its start", "the chamber's front")
    x_to: Offset | None = absent("Its end", "the chamber's back")
    z: Offset = Field(description="Its level at its start")
    z_end: Offset = Field(description="Its level at its end: the same as z for a level stretch")
    surface: Sourced[FloorSurface] | None = absent("Its surface", "the floor's")
    says: Prose | None = presentation()
    source: Source | None = addressed("Why its levels are as given")


class Supports(Spec):
    """What carries a floor over what lies below it (c2-8): ring arches, piers, bars, shelves or
    a slab, as a repeated thing (its count, pattern and members), each its width, rise and
    thickness. The floor's holes may lie in the gaps between them (an opening's pattern
    ``between``, ``of`` the floor's supports); a row's clear pitch adds each one's width."""

    form: Sourced[Literal["ring-arches", "piers", "bars", "shelves", "slab"]]
    spans: Sourced[Run] | None = absent("Which way each spans", "not said")
    count: Num | None = addressed("How many")
    pattern: Pattern | None = absent("How they are laid out", "not laid out")
    members: list[Member] | None = absent("The ones that differ", "none differs")
    width: Plain | None = absent("Each one's width along its pattern (the run)", "not given")
    rise: Height | None = absent("Each arch's rise", "not given")
    thickness: Plain | None = absent("Each one's thickness", "not given")

    @model_validator(mode="after")
    def _members_of_a_pattern(self) -> Self:
        members_of(self)
        return self


class Floor(Spec):
    """A floor: its stretches (its level at the walls, its top there), what lies under it, its
    surface, its profile where it is domed or arched (as a roof's, c2-9: the surface it
    describes, top or underside; where that surface springs at the walls; its rise over the
    springing and its crown, the rise derived where both are given), its lining, and what
    carries it. Its thickness is one field, its lining's (its total, or its layers' sum, c2-10),
    varying from crown to edge by ``varies``."""

    stretches: dict[str, Stretch] = Field(min_length=1)
    surface: Sourced[FloorSurface] | None = addressed("Its surface")
    face: Sourced[Literal["top", "underside"]] | None = addressed(
        "Which surface its profile, springing, rise and crown describe: its top or its underside",
        when="surface=domed|arched",
    )
    profile: Profile | None = absent("Its dome's or arch's curve", "not given")
    z_springing: Offset | None = addressed(
        "Where the surface its profile describes springs, at its walls (its top's: the floor's "
        "level there; its underside's: that less its thickness at its edge)",
        when="surface=domed|arched",
    )
    rise: Height | None = addressed(
        "Its profile's rise over its springing",
        group="floor-rise",
        when="surface=domed|arched",
    )
    z_crown: Offset | None = addressed(
        "Its profile's crown: the surface it describes at its highest",
        group="floor-rise",
        when="surface=domed|arched",
    )
    keystone: Plain | None = absent("A dome's keystone, as printed", "none printed")
    below: Sourced[list[str] | str] = Field(
        description="What lies under it: 'ground', 'air', or the parts (a firebox, two "
        "fireboxes, a flue, a sub-chamber, a car)"
    )
    lining: Lining | None = addressed(
        "Its lining: its layers, or its total alone; its one thickness, from its top to its "
        "underside (varying from crown to edge by varies)"
    )
    supports: Supports | None = absent("What carries it", "what lies below")
    area: Sourced[Area] | None = absent("Its printed area ('30 sq ft')", "none printed")
    area_is: Sourced[AreaIs] | None = addressed(
        "What its printed area measures (its plan)", when="has:area"
    )

    @model_validator(mode="before")
    @classmethod
    def _one_thickness(cls, data: Any) -> Any:
        """A floor's thickness is its lining's (c2-10): a second field for it is refused."""
        if isinstance(data, dict) and "thickness" in data:
            raise ValueError(
                "a floor's thickness is one field, its lining's: give lining: {thickness: ...} "
                "(its total, alone or beside its layers), or its layers"
            )
        return data

    @model_validator(mode="after")
    def _a_profile_for_a_dome(self) -> Self:
        surface = settled(self.surface)
        shaped = ("face", "profile", "z_springing", "rise", "z_crown", "keystone")
        given = [f for f in shaped if getattr(self, f) is not None]
        if given and surface not in ("domed", "arched", None):
            raise ValueError(
                f"{', '.join(given)}: a domed or arched floor's profile, not a {surface} one's"
            )
        return self

    def below_parts(self) -> list[str]:
        """The parts named below it, readings included."""
        out: list[str] = []
        for r in self.below.readings or [self.below]:
            v = r.value
            out += [v] if isinstance(v, str) else list(v or [])
        return out


class Chamber(PartBase):
    """A space that holds ware (or fire): its plan (a rectangle, a circle, a polygon of equal sides,
    or an outline of segments), floor, walls and what it sits within. Its roof is a roof part over
    it; a chamber whose roof springs from its floor has no side walls (the roof's lining is its
    wall there)."""

    kind: Literal["chamber"]
    plan: Sourced[Plan]
    sides: Num | None = addressed("A polygon's number of sides", when="plan=polygon")
    across: Sourced[Literal["flats", "corners"]] | None = addressed(
        "What a polygon's diameter measures: across its flats or its corners", when="plan=polygon"
    )
    outline: dict[str, Segment] | None = addressed("Its plan's segments", when="plan=outline")
    length: SizeX | None = addressed("A rectangle's inside, along x", when="plan=rectangle")
    width: SizeY | None = addressed(
        "A rectangle's inside, across y, at the floor's level (where stations give its plan, the "
        "width one of them holds)",
        when="plan=rectangle",
    )
    diameter: SizeRound | None = addressed(
        "A circle's or a polygon's inside, at the floor", when="plan=circle|polygon"
    )
    x_from: Offset | None = addressed(
        "A rectangle's or an outline's front inside face", when="plan=rectangle"
    )
    x_centre: Offset | None = addressed(
        "A circle's or a polygon's centre", when="plan=circle|polygon"
    )
    y_centre: Offset | None = addressed("Its centre line", when="plan!=outline")
    z_top: Offset | None = absent("An open top's rim, where it has no roof", "it has a roof")
    stations: dict[str, Station] | None = absent(
        "Its width where the plan changes along the run (the side faces at each x)",
        "one width all along",
    )
    floor: Floor
    walls: dict[str, Lining] | None = addressed(
        "Its walls' linings, each on the faces and the heights it names"
    )
    within: str | list[str] | None = absent(
        "The spaces it sits inside (a muffle, a himitsu in a flue)", "it sits within no other"
    )
    holds: Sourced[Holds] | None = addressed("What it holds")
    volume: Sourced[Volume] | None = absent("Its printed volume", "none printed")
    volume_is: Sourced[VolumeIs] | None = addressed(
        "What its printed volume measures", when="has:volume"
    )

    @model_validator(mode="after")
    def _a_plan_and_its_sizes(self) -> Self:
        plan = settled(self.plan)
        if plan in ("circle", "polygon"):
            if self.diameter is None or self.x_centre is None:
                raise ValueError(f"a {plan} chamber takes its diameter and x_centre")
            if self.length is not None or self.width is not None or self.x_from is not None:
                raise ValueError(f"a {plan} chamber is its diameter: no length, width or x_from")
            if self.stations:
                raise ValueError(f"a {plan} chamber has no stations: its plan is its diameter")
            if plan == "polygon" and (self.sides is None or self.across is None):
                raise ValueError("a polygon gives its sides and what its diameter is across")
            sides = [r.value for r in self.sides.every()] if self.sides is not None else []
            if any(isinstance(n, int) and n < 3 for n in sides):
                raise ValueError("a polygon has three sides or more")
        elif plan == "rectangle":
            if self.length is None or self.width is None or self.x_from is None:
                raise ValueError("a rectangular chamber takes its length, width and x_from")
            if self.diameter is not None or self.x_centre is not None:
                raise ValueError("a rectangular chamber has no diameter or x_centre")
        elif plan == "outline":
            if not self.outline:
                raise ValueError("an outlined chamber gives its outline's segments")
            sized = ("length", "width", "diameter", "x_from", "x_centre", "y_centre", "stations")
            if given := [f for f in sized if getattr(self, f) is not None]:
                raise ValueError(
                    f"an outlined chamber is its outline's segments, their ends in the frame: no "
                    f"{', '.join(given)}"
                )
            if bad := [k for k, s in self.outline.items() if s.plane != ("x", "y")]:
                raise ValueError(
                    f"a plan's outline is placed on x and y: {', '.join(bad)} isn't a plan's"
                )
        if plan != "polygon" and (self.sides is not None or self.across is not None):
            raise ValueError("sides and across are a polygon's")
        if plan != "outline" and self.outline is not None:
            raise ValueError("an outline is an outlined plan's")
        return self


# ---- roofs ---------------------------------------------------------------------------------

type RoofForm = Literal["vault", "dome", "flat", "open", "floor-above"]
"""'vault': an arched section run along a line; 'dome': curved both ways; 'flat'; 'open': no roof
(an open top, covered for each firing, or not); 'floor-above': the floor of the part above
(``floor_of``), as a sub-chamber's roof is the arched floor over it."""

type ProfileName = Literal[
    "circular-segment",
    "semicircle",
    "catenary",
    "pointed",
    "stilted",
    "round-head-on-legs",
    "two-arc",
    "sail-dome",
    "dome-on-level-walls",
    "dome-on-round-plan",
    "flat",
    "teardrop",
    "ogive",
    "points",
]


class ProfilePoint(Spec):
    """A point of a drawn curve: its place across the span and its level."""

    y: Offset | None = absent("Across the span (or x for a vault spanning along)", "at the middle")
    x: Offset | None = absent("Along x, for a curve drawn along", "not along")
    z: Offset


class Profile(Spec):
    """A roof's (or a section's, or a floor's) curve, by name, with the parameters it needs: a
    circular segment by its span and rise; a round head on legs by the head's diameter, its
    centre's level and its legs' splay; a catenary by its span and rise; a two-arc curve by each
    side's radius; a drawn curve by its points."""

    name: Sourced[ProfileName]
    radius: Plain | None = absent("A segment's or a head's radius", "worked from its span and rise")
    radii: dict[str, Plain] | None = absent("A two-arc curve's radius on each side", "one radius")
    head_diameter: Plain | None = absent("A round head's diameter", "not given")
    z_head_centre: Offset | None = absent("A round head's centre", "not given")
    splay: Ang | None = absent("Each leg's lean out from plumb, foot to head", "plumb")
    foot_width: Plain | None = absent("The legs' span at their feet", "not given")
    angle: Ang | None = absent("The angle a segment subtends", "worked from span and rise")
    points: dict[str, ProfilePoint] | None = absent("A drawn curve's points", "a named curve")
    z_widest: Offset | None = absent("A teardrop's widest level", "not given")
    outline: dict[str, Segment] | None = absent(
        "The section's segments (B0.4), straight and arcs, from one springing over the crown to "
        "the other: a teardrop, a shell rising from the floor; their ends on z and the axis "
        "across the span, their fitted radii sourced",
        "a named curve",
    )

    @model_validator(mode="after")
    def _a_section_s_segments(self) -> Self:
        if bad := [k for k, s in (self.outline or {}).items() if "z" not in s.plane]:
            raise ValueError(
                f"a section's outline is placed on z and the axis across its span: "
                f"{', '.join(bad)} is a plan's"
            )
        return self


class Springing(FieldSourced):
    """Where a roof springs: the face it springs from and its level, and the skewback it bears on.
    A roof springing from the floor (a vault with no side walls) springs at the floor's level."""

    face: Face | Gap = Field(
        description="The face it springs from; not_given (with its candidates) where the book "
        "doesn't say (B0.9)"
    )
    z: Offset
    source: Source | None = addressed("Why it springs from that face")
    skewback: Txt | None = absent("Its skewback, as named: 'featheredge'", "not named")


class RoofStation(Spec):
    """A roof's section at a place along the run: its own profile, springings, rise, crown and
    span, each where the book gives it. Between stations each runs straight (linear in x), or the
    crown on an arc (``curve``); before the first and after the last it is the nearest station's."""

    x: Offset
    profile: Profile | None = absent("Its curve here", "the roof's")
    springings: dict[str, Springing] | None = absent("Its springings here", "the roof's")
    rise: Height | None = absent("Its rise here", "the roof's")
    z_crown: Offset | None = absent("Its crown's level here", "the roof's")
    span: WithinSpan | None = absent("Its inside span at its springings", "the chamber's width")
    curve: Sourced[Literal["straight", "convex", "concave"]] | None = absent(
        "How the crown runs from here to the next station", "straight"
    )
    radius: Plain | None = absent("The crown's arc to the next station", "straight")


class Cover(Spec):
    """An open top's cover for each firing: its sizes and layers, and whether it is porous (a
    cover of shards, letting the smoke and flame through)."""

    thickness: Plain | None = absent("Its thickness", "not given")
    covers_area: Pct | None = absent("The share of the top it covers", "not given")
    covers_width: Pct | None = absent("The share of the width it covers", "not given")
    layers: list[Layer] | None = absent("Its layers, where given", "not given")
    porous: Sourced[bool] | None = absent(
        "Whether it lets the smoke and flame through (a cover of shards), and how it changes "
        "from firing to firing, in its reason",
        "not said",
    )
    exhaust: Txt | None = absent("Where the opening left lies", "not said")


class Crossing(FieldSourced):
    """Where a roof meets another (c2-1): the roof and how (a groin, one butting the other, one
    over the other); the consistency pass checks they span different ways."""

    roof: str
    meets: Sourced[Literal["groin", "butts", "over", "under"]]


class Roof(PartBase):
    """A roof over named chambers (and fireboxes): its form, profile and span direction, each
    springing's level, and its crown (its rise named from one springing where they differ); or its
    sections at stations along the run; its lining (or linings banded by height, as a chamber's
    walls'), and the roof it meets."""

    kind: Literal["roof"]
    over: list[str] | Gap = Field(
        description="The parts it is over; not_given where the book doesn't say (B0.9)"
    )
    form: Sourced[RoofForm]
    floor_of: str | Gap | None = addressed(
        "With form floor-above: the part whose floor it is; not_given where the book doesn't say "
        "(B0.9)",
        when="form=floor-above",
    )
    profile: Profile | None = addressed("Its curve", when="form=vault|dome")
    spans: Sourced[Run] | None = addressed(
        "A vault's span: along x, springing from the front and back faces, or across y, from the "
        "left and right",
        when="form=vault&!has:stations",
    )
    springings: dict[str, Springing] | None = addressed(
        "Each springing's face and level", when="form=vault|dome&!has:stations"
    )
    rise: Height | None = addressed(
        "The inside's rise over the springline", group="rise", when="form=vault|dome&!has:stations"
    )
    rise_from: str | None = absent(
        "The springing its rise is measured from, where the springings differ in level",
        "the springings share one level",
    )
    x_crown: Offset | None = absent(
        "Where a dome's crown stands; on a vault spanning along, its peak's place (each side's "
        "curve not given), passed as v1's peak_at",
        "at the middle of what it is over",
    )
    y_crown: Offset | None = absent("Where a dome's crown stands across", "on the centre line")
    z_crown: Offset | None = addressed(
        "The inside crown's level", group="rise", when="form=vault|dome&!has:stations"
    )
    stations: dict[str, RoofStation] | None = absent(
        "Its sections where they change along the run", "one section all along"
    )
    cover: Cover | None = addressed("An open top's cover", when="form=open")
    lining: Lining | None = addressed("Its lining", group="lining", when="form!=open")
    linings: dict[str, Lining] | None = addressed(
        "Its linings banded by height (z_from, z_to), as a chamber's walls'",
        group="lining",
        when="form!=open",
    )
    crosses: Crossing | None = absent("The roof it meets", "it meets no other roof")

    @model_validator(mode="after")
    def _form_and_fields(self) -> Self:
        form = settled(self.form)
        if (form == "floor-above") != (self.floor_of is not None):
            raise ValueError("a roof that is the floor above names it (floor_of), and only it")
        if self.cover is not None and form != "open":
            raise ValueError("a cover is an open top's")
        if form == "vault" and self.spans is None and not self.stations:
            raise ValueError("a vault says which way it spans (spans: across or along)")
        if self.lining is not None and self.linings is not None:
            raise ValueError("give a roof one lining, or its linings banded by height, not both")
        if self.rise_from is not None and self.rise_from not in (self.springings or {}):
            raise ValueError(f"rise_from names {self.rise_from!r}, which isn't a springing")
        return self


class Wall(PartBase):
    """A wall standing between spaces (chambers in a row, a firebox and a chamber, a flue and the
    outside; a common wall facing more than two, B0.15). It runs across the kiln (its faces front
    and back, at ``x_face``) or along it (its faces right and left, at ``y_face``), over the extent
    its other fields give. Its thickness is its lining's."""

    kind: Literal["wall"]
    between: list[str] | Gap = Field(
        description="The spaces it stands between: parts, 'outside'; not_given where the book "
        "doesn't say (B0.9)"
    )
    runs: Sourced[Run]
    x_face: Offset | None = addressed("A wall across: its front face", when="runs=across")
    y_face: Offset | None = addressed("A wall along: its right face", when="runs=along")
    x_from: Offset | None = addressed("A wall along: its front end", when="runs=along")
    x_to: Offset | None = addressed("A wall along: its back end", when="runs=along")
    y_from: Offset | None = addressed("A wall across: its right end", when="runs=across")
    y_to: Offset | None = addressed("A wall across: its left end", when="runs=across")
    z_foot: Offset | None = addressed("Its foot")
    z_top: Offset | None = addressed("Its top")
    lining: Lining

    @model_validator(mode="after")
    def _a_face_for_its_run(self) -> Self:
        runs = settled(self.runs)
        across = (self.x_face, self.y_from, self.y_to)
        along = (self.y_face, self.x_from, self.x_to)
        if runs == "across" and (self.x_face is None or any(o is not None for o in along)):
            raise ValueError(
                "a wall across gives its x_face (and its extent, y_from and y_to), not y_face"
            )
        if runs == "along" and (self.y_face is None or any(o is not None for o in across)):
            raise ValueError(
                "a wall along gives its y_face (and its extent, x_from and x_to), not x_face"
            )
        if isinstance(self.between, list) and len(self.between) < 2:
            raise ValueError("a wall stands between two spaces or more")
        return self


# ---- fireboxes ------------------------------------------------------------------------------

type FireboxPlace = Literal[
    "outside", "inside", "under-floor", "apart", "between-chambers", "row-foot", "in-wall"
]
"""Where it lies against the chamber it fires: outside a wall; inside the chamber's walls
(``within``); under its floor; apart (a separate box, its place perhaps not given, B0.10); between
chambers in a row; at a row's foot; in a wall's thickness."""

type FireboxPlan = Literal[
    "box", "tapered", "semicircular-front", "round", "half-round", "sloped-sides"
]
type GrateShape = Literal[
    "level", "sloped", "fanned", "wedged", "brick-arch-with-holes", "ring-arches"
]
type FireboxRoofForm = Literal[
    "flat",
    "corbel",
    "roman",
    "sloped",
    "dome",
    "vault",
    "open",
    "chamber-roof",
    "chamber-floor",
]
"""'chamber-roof': the chamber's own roof over it (a firebox inside the chamber); 'chamber-floor':
the chamber's floor over it (a firebox under the floor: its top the floor's underside, checked
against the floor's rise); 'open': none (an open pit)."""

ARCHED = frozenset({"corbel", "roman", "dome", "vault"})
"""A firebox roof's arched forms: their inside top is ``z_crown``; a flat roof's is ``z``."""

type Axial = Literal["along", "across", "none"]
"""A firebox's axis: the direction its ``length`` runs, along the draft (x) or across it (y);
'none' for a round box, sized by its diameter."""


class Bars(Spec):
    """A grate's bars, read in its firebox's own axes (``runs``: along or across its axis, so a
    turned firebox's bars turn with it, c2-58); a ring-arch grate's arches are its bars, their
    spacing its bars' (c1-14). A fanned grate's bars spread like spokes: ``angle`` is the
    outermost's to its firebox's axis, checked against the grate's widths at its ends over its
    length."""

    count: Num | None = absent("How many", "not given")
    runs: Sourced[Run] | None = absent("Along or across its firebox's axis", "not said")
    pitch: Pitch | None = absent("Their spacing: centres, or clear plus a bar", "not given")
    gap: ClearGap | None = absent("Clear between bars, or centres less a bar", "not given")
    width: Plain | None = absent("A bar's width", "not given")
    depth: Plain | None = absent("A bar's depth, underside to top", "not given")
    length: Plain | None = absent("A bar's length, its span", "not given")
    angle: Ang | None = absent(
        "A fanned grate's outermost bar's angle to its firebox's axis (they spread like spokes)",
        "parallel to it",
    )
    material: Txt | None = absent("Its material", "not named")
    spacers: Txt | None = absent(
        "What spaces the bars and wedges them, as named (broken shelves, wadding)", "not said"
    )


type BarFace = Literal["top", "underside", "not-stated"]


class Grate(Spec):
    """A grate as a part of its firebox: its level and which face of the bars that is (a reading
    may give its own face), which point of a sloping grate its level is, where it starts and ends,
    its bars, its shape, which way it falls, what carries it. A fanned grate (c1-14) gives its
    width at each end of its firebox's axis, its bars' angle and an unbarred strip where it leaves
    one; a brick-arch grate's holes are openings in its firebox's ``grate`` face."""

    z: Offset
    z_face: Sourced[BarFace] = Field(description="Which face of the bars z is")
    z_point: Sourced[Literal["middle", "inner-end", "outer-end", "not-stated"]] | None = addressed(
        "Which point of a sloping grate z is", when="has:slope"
    )
    length: WithinAlong | None = absent("Along its firebox's axis", "not given")
    width: WithinAcross | None = absent("Across its firebox's axis", "not given")
    width_at: dict[str, WithinAcross] | None = absent(
        "Its width at an end of its firebox's axis (front, back; left, right), where it fans or "
        "narrows",
        "its width all along",
    )
    strip: Plain | None = absent("An unbarred strip's width, along its firebox's axis", "none")
    strip_at: Sourced[Literal["centre-line", "side", "not-stated"]] | None = addressed(
        "Where the unbarred strip lies across the grate: on its centre line (in line with the "
        "mouth) or at a side",
        when="has:strip",
    )
    x_from: Offset | None = absent("Its start along x", "the firebox's")
    x_to: Offset | None = absent("Its end along x", "the firebox's")
    y_from: Offset | None = absent("Its right edge", "the firebox's")
    y_to: Offset | None = absent("Its left edge", "the firebox's")
    bars: Bars | None = absent("Its bars", "not given")
    shape: Sourced[GrateShape] | None = absent("Its shape", "not said")
    slope: Rat | None = absent(
        "A sloping grate's fall over its run, positive towards falls_toward (never negative)",
        "level",
    )
    falls_toward: Sourced[Face] | None = addressed("The face it falls toward", when="has:slope")
    support: Sourced[Literal["legs", "ledges", "walls", "bars-in-walls"]] | None = absent(
        "What carries it", "not said"
    )
    removable: Sourced[bool] | None = absent("Pulled out after each firing", "not said")
    area: Sourced[Area] | None = absent("Its printed area", "none printed")
    area_is: Sourced[AreaIs] | None = addressed(
        "What its printed area measures (its plan, or the open area between its bars)",
        when="has:area",
    )

    @model_validator(mode="after")
    def _a_fan_for_an_angle(self) -> Self:
        shapes = set[object]() if self.shape is None else {r.value for r in self.shape.every()}
        if self.bars is not None and self.bars.angle is not None and shapes - {"fanned", None}:
            raise ValueError("a bars' angle is a fanned grate's: its shape isn't fanned")
        if self.strip_at is not None and self.strip is None:
            raise ValueError("strip_at places an unbarred strip: give its width (strip)")
        return self


class Ledge(FieldSourced):
    """A ledge in an ash pit: the face it stands out from (not_given, with its candidates, where
    the book doesn't say which, B0.9) and its width."""

    face: Face | Gap
    width: Plain


class AshPit(Spec):
    """A firebox's ash pit: its floor, its sizes (its length along its firebox's axis, its width
    across), its depth below the grate where that alone is given (B0.10), its ledges, sides and
    walkway."""

    z_floor: Offset
    width: WithinAcross | None = absent("Across its firebox's axis", "the firebox's")
    length: WithinAlong | None = absent("Along its firebox's axis", "the firebox's")
    depth: Height | None = absent("Below the grate", "worked from its floor and the grate")
    ledges: dict[str, Ledge] | None = absent("Its ledges", "none")
    sides: Sourced[Literal["upright", "sloping"]] | None = absent("Its sides", "not said")
    walkway: Sourced[bool] | None = absent("A walkway in front", "not said")


class RoofPoint(Spec):
    """A point of a firebox's roof the book dimensions."""

    x: Offset | None = absent("Its x", "not placed along x")
    y: Offset | None = absent("Its y", "not placed across")
    z: Offset
    says: Prose | None = presentation()


class FireboxRoof(FieldSourced):
    """A firebox's roof: its form and its one inside top by form (c2-41): ``z`` for a flat roof,
    ``z_crown`` for an arched one (corbel, roman, dome, vault), the ends' levels for a sloped one,
    and neither for the chamber's roof or floor over it (its top is theirs); its own lining where
    the book gives it apart from the firebox's walls (a dome of tiles)."""

    form: Sourced[FireboxRoofForm]
    under: str | None = absent("The roof part it is, if the chamber's", "not the chamber's roof")
    profile: Profile | None = absent("Its curve", "the form's own")
    slope: Rat | None = absent(
        "A sloped roof's rise over its run, positive towards rises_toward (never negative)",
        "level",
    )
    rises_toward: Face | Gap | None = addressed(
        "The face it rises toward; not_given, with its candidates, where the book doesn't say "
        "(B0.9)",
        when="has:slope",
    )
    source: Source | None = addressed("Why its shape is as given: which way it rises, its points")
    z: Offset | None = absent("A flat roof's inside level", "not a flat roof")
    z_front: Offset | None = absent("A sloped roof's level at its front", "not given")
    z_back: Offset | None = absent("A sloped roof's level at its back", "not given")
    z_left: Offset | None = absent("A sloped roof's level at its left", "not given")
    z_right: Offset | None = absent("A sloped roof's level at its right", "not given")
    springings: dict[str, Springing] | None = absent(
        "An arched roof's springings (a corbel's: where the stepping starts)", "not given"
    )
    rise: Height | None = absent("An arched roof's rise", "not given")
    z_crown: Offset | None = absent("An arched roof's inside top", "not an arched roof")
    points: dict[str, RoofPoint] | None = absent("Points the book dimensions", "none")
    lining: Lining | None = absent(
        "Its own lining (a dome of tiles over the box), or not given with what is known",
        "none given apart from the firebox's walls",
    )

    @model_validator(mode="after")
    def _one_top_by_form(self) -> Self:
        form = settled(self.form)
        if self.z is not None and form != "flat":
            top = {
                "sloped": "its ends' levels",
                "chamber-floor": "the floor's underside over it",
                "chamber-roof": "the roof's over it",
                "open": "none",
            }.get(str(form), "z_crown" if form in ARCHED else "not given")
            raise ValueError(f"a {form} firebox roof's top is {top}: z is a flat roof's")
        if self.z_crown is not None and form not in ARCHED:
            raise ValueError(f"z_crown is an arched firebox roof's top, not a {form} one's")
        if self.slope is not None:  # each reading, an open conflict's among them (R5-10)
            ways = self.slope.every()
            ends = [q for w in ways for q in (w.value, w.least, w.most) if q is not None]
            if any(float(q.to("percent").magnitude) < 0 for q in ends):
                raise ValueError(
                    "a slope is positive towards rises_toward: give the face it rises to"
                )
        return self


class Stoking(Spec):
    """The faces a firebox's fuel goes in through, and why (a drawing's stoke holes, the book's
    words); readings, or not given with its candidates, where the book doesn't say which (c4-13).
    The air's way in is its air inlets (openings), never these faces as such."""

    faces: Sourced[list[Face]]
    source: Source | None = absent(
        "Why it is stoked from those faces, where the faces' own source doesn't say (plain faces "
        "take it as theirs)",
        "the faces' own source says why, or they are not given",
    )

    @model_validator(mode="after")
    def _the_faces_rest_on_the_source(self) -> Self:
        """Plain faces beside a ``source`` take that source: it is theirs (why it is stoked from
        those faces), so they aren't the user's."""
        f = self.faces
        if self.source is not None and f.status is None and f.src is None and f.readings is None:
            given = self.source.model_dump(exclude_none=True, by_alias=False)
            object.__setattr__(self, "faces", f.model_copy(update=given))
            object.__setattr__(self, "source", None)
        return self

    @property
    def sourced(self) -> bool:
        """Whether the faces say where they come from (their own source, or readings)."""
        f = self.faces
        return (
            f.readings is not None
            or f.not_given is not None
            or (f.status is not None or f.src is not None)
        )

    @property
    def names(self) -> list[str]:
        """The faces the design runs on (the taken reading's), or none where not given."""
        return [str(x) for x in (settled(self.faces) or [])]


class Firebox(PartBase):
    """A firebox: the chambers it fires, where it lies, its axis in the frame and its sizes along
    and across it, the faces it is stoked from, its height, its grate, ash pit and roof. Its
    openings (the mouth, stoke holes, air inlets, inlet flues) are opening parts on its faces.

    Its faces are the frame's: a side-stoked box running along x is stoked from its left or
    right; troughs stoked from both ends from two faces; a box inside a chamber names the faces
    it shares with the chamber's walls (``shares``), which are the chamber's: its walls' linings
    there are the chamber's, and an opening on a shared face is in the chamber's wall. A box
    drawn apart from the kiln keeps its own geometry where its place isn't given (B0.10)."""

    kind: Literal["firebox"]
    fires: list[str] | Gap = Field(
        description="The chambers it fires; not_given where the book doesn't say (B0.9)"
    )
    fed_from: str | None = absent(
        "Another firebox it is fed from (an ember pit's)", "fed from none"
    )
    role: Sourced[Literal["main", "trough", "side", "smoke", "ember-pit"]]
    lies: Sourced[FireboxPlace] = Field(description="Where it lies against the chamber")
    within: str | None = absent("The chamber whose walls enclose it", "within none")
    shares: list[Face] | None = absent(
        "Its faces that are its host chamber's walls' faces", "it shares none"
    )
    axis: Sourced[Axial] = Field(description="The direction its length runs")
    stoking: Stoking = Field(description="The faces its fuel goes in through")
    length: SizeAlong | None = addressed("Inside, along its axis", when="axis!=none")
    width: SizeAcross | None = addressed("Inside, across its axis, level", when="axis!=none")
    diameter: SizeRound | None = addressed("A round box's inside (axis none)", when="axis=none")
    width_at: dict[str, SizeAcross] | None = absent(
        "Its width at an end face of its axis, where its plan narrows", "its width all along"
    )
    width_top: SizeAcross | None = absent("Its width at its top (sloped sides)", "its width")
    height: Height | None = absent(
        "Inside, from its floor to its roof's inside top (z for a flat roof, z_crown for an "
        "arched one, the floor's underside over it)",
        "its floor's and roof's levels give it",
    )
    plan: Sourced[FireboxPlan] | None = absent("Its plan's shape", "a box")
    bearing: Ang | None = absent(
        "Where its axis is turned off the frame's (a firebox on a diagonal): the bearing its "
        "length runs to from its mouth, placed by x_centre and y_centre",
        "its axis the frame's",
    )
    x_from: Offset | None = addressed("Its front inside face", group="place-x")
    x_centre: Offset | None = addressed("Its centre, for a turned or round box", group="place-x")
    y_centre: Offset | None = addressed("Its centre line")
    z_floor: Offset | None = addressed("Its floor, where it is one level", group="foot")
    floor: Floor | None = addressed("Its floor's stretches, at levels", group="foot")
    grate: Grate | None = addressed("Its grate", group="foot")
    ash_pit: AshPit | None = absent("Its ash pit", "none")
    roof: FireboxRoof | None = addressed("Its roof")
    walls: dict[str, Lining] | None = addressed("Its walls' linings")
    volume: Sourced[Volume] | None = absent("Its printed volume", "none printed")
    volume_is: Sourced[VolumeIs] | None = addressed(
        "What its printed volume measures", when="has:volume"
    )

    @model_validator(mode="after")
    def _sized_by_its_axis(self) -> Self:
        axis = settled(self.axis)
        if axis == "none":
            if self.diameter is None or self.length is not None or self.width is not None:
                raise ValueError("a firebox with no axis is round: give its diameter alone")
        elif self.diameter is not None:
            raise ValueError("a firebox with an axis gives its length and width, not a diameter")
        if self.z_floor is not None and self.floor is not None:
            raise ValueError("give a firebox's floor as one level (z_floor) or as stretches")
        if self.shares and self.within is None:
            raise ValueError("a firebox shares faces with the chamber it lies within: give within")
        if self.x_from is not None and self.x_centre is not None:
            raise ValueError("place a firebox by its front (x_from) or its centre, not both")
        if self.bearing is not None and self.x_from is not None:
            raise ValueError("a turned firebox is placed by its centre (x_centre, y_centre)")
        return self


# ---- openings -------------------------------------------------------------------------------

type Role = Literal[
    "door",
    "stoke-hole",
    "air-inlet",
    "spy-hole",
    "draw-hole",
    "salt-port",
    "vent",
    "exit-flue",
    "inlet-flue",
    "flue",
    "burner-port",
    "damper-slot",
    "passive-air",
    "cone-hole",
    "mouth",
    "ash-pit-mouth",
    "recess",
    "flame-hole",
    "unknown",
]
"""An opening's role; 'flame-hole': a hole through a roof or a wall for the flame (Bidai's, left by
sticks set in the overcoat and fired out, p.95)."""
type Behaviour = Literal[
    "covered-after-stoking",
    "open-while-firing",
    "bricked-for-firing",
    "closed-for-firing",
    "set-by-states",
]
type OpeningShape = Literal[
    "rectangle",
    "circle",
    "triangle",
    "round-head",
    "segmental-head",
    "arched",
    "pointed",
    "gable",
    "flat-head-rounded",
    "oval",
    "slot",
    "annulus",
]
type ClosureKind = Literal[
    "bricked",
    "hinged-door",
    "hung-door",
    "sliding-door",
    "lid",
    "plug",
    "bricks",
    "damper-blocks",
    "car-end",
    "cover",
    "fill",
    "none",
]


class Surface(FieldSourced):
    """The surface an opening (or an element) is in: a part and its face (the face may be not
    given, or not given with its candidates: a side, not said, B0.9), and why."""

    part: str
    face: Face | Gap = Field(
        description="Its face; not_given, with its candidates, where the book doesn't say which"
    )
    source: Source | None = addressed("Why it is on that surface")

    @property
    def named(self) -> Face | None:
        """Its face, or None where it isn't given."""
        return None if isinstance(self.face, Gap) else self.face

    @property
    def candidates(self) -> list[str]:
        """The faces it may be: its own, or the not-given face's candidates."""
        if isinstance(self.face, Gap):
            return [str(c) for c in self.face.not_given.candidates or []]
        return [self.face]


def round_shape(holder: Any) -> bool:
    """Whether an opening or a section is round: its diameter given, or its taken shape a circle
    (an open conflict over its shape is no shape)."""
    if getattr(holder, "diameter", None) is not None:
        return True
    shape = getattr(holder, "shape", None)
    if not isinstance(shape, Sourced) or shape.open:
        return False
    return getattr(shape.taken, "value", None) == "circle"


def second_size(holder: Any, field: str) -> Any:
    """A size's second dimension (an opening's height or plan length, a section's depth); a round
    one's is its diameter, or its width where only that is given: a round shape's second dimension
    isn't asked (final-fixes item 6)."""
    own = getattr(holder, field, None)
    if own is not None or not round_shape(holder):
        return own
    diameter = getattr(holder, "diameter", None)
    return diameter if diameter is not None else getattr(holder, "width", None)


PLACE_ON: dict[str, tuple[str, ...]] = {
    "front": ("y", "z"),
    "back": ("y", "z"),
    "left": ("x", "z"),
    "right": ("x", "z"),
    "floor": ("x", "y"),
    "crown": ("x", "y"),
    "surface": ("x", "y"),
    "top": ("x", "y"),
    "grate": ("x", "y"),
    "wall": ("bearing", "z"),
    "flank-front": ("y", "z"),
    "flank-back": ("y", "z"),
    "flank-left": ("x", "z"),
    "flank-right": ("x", "z"),
    "bricking": ("y", "z"),
    "leaf": ("y", "z"),
    "foot": ("x", "y"),
}
"""An opening's place on each face (A3): the two coordinates that place it there (the face's own
axis is the face's place). A pattern along one of them places its members there."""


class Opening(PartBase):
    """A hole (or a recess: ``depth`` less than its host's thickness) on a named surface of a named
    part: its role apart from its geometry, its shape and sizes (each optional: an unsized opening
    is known, not dropped), its count or pattern, where it is, the opening or flue it serves, its
    head's ring, reveals and bricking (or a door's leaf), each its own field (c4-10), and its
    states over the firing.

    Its size is its section where it meets the hot face (``varies: {along: through}`` where it
    splays, each station at its depth from the hot face, revision 4's R4-5). In a
    plumb wall its ``width`` runs level along the wall (on a round wall, round its arc) and its
    ``height`` plumb; in a floor, a flat roof, a crown or a dome's surface its ``width`` runs across
    y and its ``length`` along x, in plan; in a flank its ``width`` runs level along the flank and
    its ``height`` up the flank's curve; a ring member's width round the ring and its length out
    along the radius. An opening's ``length`` on a plumb wall is refused. Its ``z`` locates the
    point ``z_point`` names."""

    kind: Literal["opening"]
    role: Sourced[Role]
    also: list[Role] | None = absent("Other roles it serves", "none")
    in_: Surface | Gap = Field(
        alias="in",
        description="The surface it pierces: a part and its face; not_given where the book "
        "doesn't place it (B0.9), and in a user's design, for the tool to place",
    )
    joins: list[str] | None = absent(
        "The spaces it joins: parts, or 'outside'", "its host's space and what lies beyond the face"
    )
    serves: list[str] | None = absent(
        "The openings or flues it serves (a cone hole behind an exit, a salt port into a flue)",
        "none",
    )
    shape: Sourced[OpeningShape] | None = addressed("Its shape")
    width: Clear | None = addressed(
        "Its width in its surface's plane: in a plumb wall level along the wall (in a round wall "
        "round its arc, never the chord); in a floor, a flat roof, a crown or a dome's surface "
        "across y, in plan; in a flank level along it",
        group="size-1",
    )
    height: Clear | None = addressed(
        "Its height in its surface's plane: in a plumb wall plumb; in a flank up its curve (a "
        "round one's isn't asked: its diameter, or its width, is it)",
        group="size-2",
        when="!has:diameter&shape!=circle",
    )
    length: Clear | None = addressed(
        "Its length along x, in plan (in a floor, a flat roof, a crown or a dome's surface; never "
        "on a plumb wall; a round one's isn't asked)",
        group="size-2",
        when="!has:diameter&shape!=circle",
    )
    diameter: Clear | None = addressed("A round one's diameter", group="size-1")
    area: Sourced[Area] | None = absent("Each one's printed area", "worked from its sizes")
    total_area: Sourced[Area] | None = absent("The set's printed area in all", "not printed")
    area_is: Sourced[AreaIs] | None = addressed(
        "What its printed area (or the set's) measures", when="has:area|total_area"
    )
    depth: Plain | None = absent(
        "How deep a recess runs into its host (it doesn't pass through)", "it passes through"
    )
    run: Plain | None = absent(
        "How far a hole that passes through runs through its host, where the book gives it apart "
        "from the host's thickness there (a flue inlet's 9 in through its wall)",
        "its host's thickness there",
    )
    head_rise: Height | None = absent("An arched head's rise over its jambs", "its shape's")
    count: Num | None = addressed("How many; a reference design gives it")
    z_point: Sourced[ZPoint] | None = addressed(
        "Which point of the opening z locates", when="has:z"
    )
    x: Offset | None = addressed(
        "Its centre's x (a ring's or a row's along x is its pattern's: not asked)",
        group="place",
        when="!pattern.type=ring&!pattern.axis=x",
    )
    y: Offset | None = addressed(
        "Its centre's y (a ring's or a row's along y is its pattern's: not asked)",
        group="place",
        when="!pattern.type=ring&!pattern.axis=y",
    )
    z: Offset | None = addressed(
        "Its height (the point z_point names; a row's along z is its pattern's: not asked)",
        group="place",
        when="!pattern.axis=z",
    )
    bearing: Ang | None = addressed(
        "In a round wall: its centre's bearing about the wall's centre, from +x towards +y",
        group="place",
    )
    proud: Plain | None = absent(
        "How far its frame stands out from the wall's outside face", "flush"
    )
    pattern: Pattern | None = absent("How the openings are laid out", "one, or not laid out")
    members: list[Member] | None = absent("The members that differ", "none differs")
    behaviour: Sourced[Behaviour] | None = absent("How it behaves in firing", "not said")
    closure: Sourced[ClosureKind] | None = absent("What closes it", "not said")
    fill: Txt | None = absent("A fill in it (pot shards, porous)", "none")
    states: list[State] | None = absent("Its states over the firing", "not given")
    lining: Lining | None = absent(
        "Its own lining (a port's ring); a door's is its head_ring, reveals and bricking", "none"
    )
    head_ring: Lining | None = absent(
        "Its arched head's own ring (c4-10): its layers, thickness and construction",
        "none: a flat head or none drawn",
    )
    reveals: Lining | None = absent("Its reveals' lining", "the wall's own lining")
    bricking: Lining | None = absent(
        "Its bricking for the firing: the closure's layers and construction", "not bricked"
    )
    leaf: Lining | None = absent(
        "Its door leaf's own layers (a hinged, hung or cased door that closes it)", "no leaf"
    )

    @property
    def host(self) -> str | None:
        """The part it is in; None where its surface isn't given."""
        return self.in_.part if isinstance(self.in_, Surface) else None

    @property
    def on(self) -> Face | None:
        """The face it is in; None where its surface or its face isn't given."""
        return self.in_.named if isinstance(self.in_, Surface) else None

    @model_validator(mode="after")
    def _a_point_for_its_height(self) -> Self:
        pattern_z = isinstance(self.pattern, Row | Evenly) and self.pattern.axis == "z"
        member_z = any(m.z is not None for m in self.members or [])
        if (self.z is not None or pattern_z or member_z) and self.z_point is None:
            raise ValueError(
                "say which point of the opening its heights locate (z_point): its z, a pattern "
                "along z or a member's z"
            )
        members_of(self)
        if self.lining is not None and any(r.value == "door" for r in self.role.every()):
            raise ValueError(
                "a door's lining is three, each its own field (c4-10): its arched head's ring "
                "(head_ring), its reveals (reveals) and what closes it, its bricking for the "
                "firing (bricking) or its door leaf (leaf)"
            )
        if isinstance(self.pattern, Row | Evenly) and getattr(self, self.pattern.axis) is not None:
            raise ValueError(
                f"a pattern along {self.pattern.axis} places its members there: the opening "
                f"gives no {self.pattern.axis} of its own (a member's own place replaces it)"
            )
        face = self.on
        lengths = [self.length, *(m.length for m in self.members or [])]
        if any(x is not None for x in lengths) and face in (
            "front",
            "back",
            "left",
            "right",
            "wall",
            "bricking",
            "leaf",
        ):
            raise ValueError(
                "an opening's length runs in plan: in a plumb wall give its width and height (a "
                "recess's depth into the wall is depth)"
            )
        if self.depth is not None and self.run is not None:
            raise ValueError(
                "a recess's depth runs into its host and stops; a run passes through it: give one"
            )
        return self


# ---- the gas path ---------------------------------------------------------------------------


class BagWall(PartBase):
    """A wall standing in a space to turn the flame: a bag wall in front of a firebox's mouth, a
    baffle in a flue or a chimney, a target wall. A straight one runs along or across (``runs``):
    running along, its ``y_from`` and ``y_to`` are its right and left faces and ``x_from``, ``x_to``
    its extent; running across, ``x_from`` and ``x_to`` its front and back faces and ``y_from``,
    ``y_to`` its extent; its thickness the difference between its faces, checked."""

    kind: Literal["bag-wall"]
    role: Sourced[Literal["bag-wall", "baffle", "target-wall"]] | None = absent(
        "Its role", "a bag wall"
    )
    in_: str | Gap = Field(
        alias="in",
        description="The chamber, firebox, flue or chimney it stands in; not_given where the book "
        "doesn't say (B0.9)",
    )
    plan: Sourced[Literal["straight", "ring"]]
    runs: Sourced[Run] | None = addressed("A straight one's run", when="plan=straight")
    radius: Plain | None = addressed("A ring's radius", when="plan=ring")
    x_from: Offset | None = absent("Along: its front end; across: its front face", "not given")
    x_to: Offset | None = absent("Along: its back end; across: its back face", "not given")
    y_from: Offset | None = absent("Along: its right face; across: its right end", "not given")
    y_to: Offset | None = absent("Along: its left face; across: its left end", "not given")
    z_foot: Offset | None = absent("Its foot", "the floor")
    z_top: Offset | None = addressed("Its top", group="top")
    height: Height | None = addressed("Its height over its foot", group="top")
    thickness: Plain | None = addressed("Its thickness")
    material: Txt | None = absent("Its material", "not named")


class PostHead(Spec):
    """A post's head: a lintel or a bar across it, its width across and its underside's level."""

    width: Plain | None = absent("Its width across", "not given")
    z_underside: Offset | None = absent("Its underside's level", "not given")
    material: Txt | None = absent("Its material", "not named")


class Post(PartBase):
    """A post or pier (c1-24): standing in a space or a wall, its section, its foot and top, a head
    (a lintel or bar), and the openings it stands before."""

    kind: Literal["post"]
    in_: str | Gap = Field(
        alias="in",
        description="The space or wall it stands in; not_given where the book doesn't say (B0.9)",
    )
    x: Offset | None = addressed("Its centre's x")
    y: Offset | None = addressed("Its centre's y")
    width: Plain | None = addressed("Its section across y")
    depth: Plain | None = addressed("Its section along x")
    z_foot: Offset | None = addressed("Its foot")
    z_top: Offset | None = addressed("Its top")
    head: PostHead | None = absent("Its head", "none")
    before: list[str] | None = absent("The openings it stands before", "none")
    material: Txt | None = absent("Its material", "not named")


class Flue(PartBase):
    """A passage of the gas path: a channel under a floor, a duct, the connection to the chimney,
    a collection box, a throat. Its axis is the way the gas runs; its section is across it: a
    level flue's width level and its height plumb, an upright flue's width across y and its depth
    along x. It may lie within other spaces (B0.5)."""

    kind: Literal["flue"]
    form: Sourced[Literal["channel", "duct", "connection", "collection-box", "throat", "tube"]]
    joins: list[str] | Gap = Field(
        description="The spaces it joins; not_given where the book doesn't say (B0.9)"
    )
    within: str | list[str] | None = absent("The spaces it lies within", "within none")
    axis: Sourced[Axis] | None = absent("The way the gas runs in it", "not said")
    width: Section | None = addressed("Its section's width", group="section-1")
    height: Section | None = addressed(
        "Its section's height", group="section-2", when="!has:diameter"
    )
    depth: Section | None = addressed(
        "Its section's depth", group="section-2", when="!has:diameter"
    )
    diameter: Section | None = addressed("A round one's diameter", group="section-1")
    area: Sourced[Area] | None = absent("Its printed area", "worked from its section")
    area_is: Sourced[AreaIs] | None = addressed("What its printed area measures", when="has:area")
    volume: Sourced[Volume] | None = absent("Its printed volume", "none printed")
    volume_is: Sourced[VolumeIs] | None = addressed(
        "What its printed volume measures", when="has:volume"
    )
    length: Annotated[Sourced[Length], DISTANCE, ALONG_AXIS] | None = absent(
        "Its length along its axis", "not given"
    )
    count: Num | None = absent("How many alike", "one")
    x_from: Offset | None = absent("Its front", "not placed")
    x_to: Offset | None = absent("Its back", "not placed")
    x_centre: Offset | None = absent("Its centre along x", "not placed")
    y_centre: Offset | None = absent("Its centre across", "not placed")
    z_floor: Offset | None = absent("Its floor", "not placed")
    z_top: Offset | None = absent("Its top", "not placed")
    pattern: Pattern | None = absent("How the alike ones are laid out", "one")
    members: list[Member] | None = absent("The ones that differ", "none differs")
    walls: dict[str, Lining] | None = absent("Its walls' linings", "not given")

    @model_validator(mode="after")
    def _members_of_a_pattern(self) -> Self:
        members_of(self)
        return self


type ChimneyPlace = Literal[
    "beside",
    "over-crown",
    "on-dome",
    "over-back-wall",
    "row-top",
    "neck-end",
    "hill-flue",
    "away",
    "full-width-back",
    "shared",
]
type ChimneyProfile = Literal["straight", "taper", "cone-frustum", "stepped", "pipe-on-stack"]


class ChimneySection(Spec):
    """A chimney's inside section at a level: its width across y and its depth along x, or its
    diameter; several flues alike (``count``, ``pattern``, ``members``: B0.3), each of this size;
    its own centre where it isn't the chimney's; and how it holds to the next section up."""

    z: Offset | None = addressed("Where along its height")
    shape: Sourced[Literal["rectangle", "circle"]] | None = addressed("Its shape")
    width: SectionY | None = addressed("Its width across y (each flue's)", group="section-1")
    depth: SectionX | None = addressed(
        "Its depth along x (each flue's; a round one's isn't asked)",
        group="section-2",
        when="!has:diameter&shape!=circle",
    )
    diameter: SectionRound | None = addressed("A round one's diameter", group="section-1")
    area: Sourced[Area] | None = absent("Its printed area (each flue's)", "worked from its sizes")
    area_is: Sourced[AreaIs] | None = addressed("What its printed area measures", when="has:area")
    x_centre: Offset | None = absent("Its own centre along x", "the chimney's")
    y_centre: Offset | None = absent("Its own centre across", "the chimney's")
    to_next: Sourced[Literal["holds", "tapers"]] | None = absent(
        "How it runs to the next section up: held to it (a step there), or tapering",
        "the profile's",
    )
    count: Num | None = absent("How many flues of this size", "one")
    pattern: Pattern | None = absent("How the flues are laid out", "one")
    members: list[Member] | None = absent("The flues that differ", "none differs")

    @model_validator(mode="after")
    def _members_of_a_pattern(self) -> Self:
        members_of(self)
        return self


class Chimney(PartBase):
    """A chimney: the part it rises from and what it stands over, its foot and top in the frame
    (each from its stated datum) or its height foot to top where only that is given, its sections
    along its height (ordered by z, never by the file), each of one flue or several. Its faces
    aren't worked out: other parts are placed by its centre, its foot and its top (c2-50,
    r3-18)."""

    kind: Literal["chimney"]
    rises_from: str | None = absent("The part the gas comes from", "not said")
    stands_over: str | None = absent("The part it stands over", "not said")
    stands: Sourced[ChimneyPlace]
    x_centre: Offset | None = addressed("Its centre along x")
    y_centre: Offset | None = addressed("Its centre across")
    z_foot: Offset | None = addressed("Its foot")
    z_top: Offset | None = addressed("Its top", group="top")
    height: Height | None = addressed("Foot to top, where the book gives it", group="top")
    sections: dict[str, ChimneySection] | None = addressed("Its sections")
    profile: Sourced[ChimneyProfile] | None = absent("Its profile", "straight")
    walls: dict[str, Lining] | None = addressed("Its walls' linings")
    cap: Txt | None = absent("Its cap", "none said")


type DamperForm = Literal[
    "slot-shelf",
    "top-slab",
    "flue-damper",
    "atmosphere",
    "connection",
    "blocks-over-exits",
    "bricks-in-port",
    "stack-top",
    "trick-brick",
    "passive-air",
]


class Damper(PartBase):
    """A damper: what it closes, its blade's size (``width``, ``height``; the opening it closes is
    its own part's size), its level, its states; one member per flue it closes, each with its own
    states (B0.3)."""

    kind: Literal["damper"]
    form: Sourced[DamperForm]
    at: list[str] | Gap = Field(
        description="The openings or parts it closes; not_given where the book doesn't place it "
        "(B0.9)"
    )
    count: Num | None = absent("How many", "one")
    width: Plain | None = absent("The blade's width", "not given")
    height: Plain | None = absent("The blade's height", "not given")
    z: Offset | None = absent("Its level", "not given")
    z_point: Sourced[ZPoint] | None = addressed("Which point z locates", when="has:z")
    states: list[State] | None = absent("Its states", "not given")
    pattern: Pattern | None = absent("How its members are laid out", "one")
    members: list[Member] | None = absent("Its members that differ (their states)", "none")
    reached_through: list[str] | None = absent(
        "The openings it is worked through (Breda's damper blocks, reached through the cone holes)",
        "worked where it stands",
    )

    @model_validator(mode="after")
    def _a_point_for_its_height(self) -> Self:
        if self.z is not None and self.z_point is None:
            raise ValueError("say which point of the damper z locates (z_point)")
        members_of(self, closes=True)
        return self


type RestraintKind = Literal[
    "earth",
    "hillside",
    "buttresses",
    "battered-walls",
    "mortared-masonry",
    "iron-bands",
    "bracing",
    "steel-frame",
    "tie-rods",
    "building-frame",
    "wedges",
    "end-wall",
    "not-shown",
]


class Restraint(PartBase):
    """What holds a roof or a wall as the book shows it, or that it isn't shown. ``holds`` names
    parts, or a part's face ('chamber.left'); ``against`` the parts that bear it."""

    kind: Literal["restraint"]
    holds: list[str] | Gap = Field(
        description="The parts, or a part's faces, it holds; not_given where the book doesn't say "
        "(B0.9)"
    )
    by: Sourced[RestraintKind]
    against: list[str] | None = absent("The parts or faces that bear its thrust", "not said")
    size: Txt | None = absent("Its size, as printed", "not printed")
    count: Num | None = absent(
        "How many (bands, ties, buttresses), where the book says", "not said"
    )
    z_levels: dict[str, Offset] | None = absent(
        "The heights it holds at, by name (a band at the springline, one at the foot; R5-10)",
        "not said",
    )


type Finish = Literal[
    "painted", "oxidised-steel", "rolled-steel-sheet", "bare-brick", "plastered", "earth"
]


class Shell(PartBase):
    """The kiln's outside: its finish, and the frame or casing that carries it."""

    kind: Literal["shell"]
    covers: list[str] | Gap = Field(
        description="The parts it covers; not_given where the book doesn't say (B0.9)"
    )
    finish: Sourced[Finish]
    casing: Txt | None = absent("A steel casing or frame, as named", "none")


# ---- fuels and heat sources -----------------------------------------------------------------

type FuelKind = Literal[
    "wood", "coal", "oil", "propane", "butane", "lp", "natural-gas", "charcoal", "sawdust"
]
"""'lp': propane or butane, not said."""


class FuelUnit(Spec):
    """One unit of a fuel as burned (a bundle, a split, a shovelful): its shape, sizes and mass."""

    shape: Txt | None = absent("Its shape: 'bundle', 'split', 'slat'", "not said")
    diameter: Plain | None = absent("Its diameter", "not given")
    length: Plain | None = absent("Its length", "not given")
    thickness: Plain | None = absent("A split's or a stick's thickness", "not given")
    mass: Sourced[Mass] | None = absent("Its mass", "not given")


class FuelSpec(Spec):
    """What the book or the user says of a fuel (B1, c2-6, c4-4, c3-16): its grade, dryness and
    moisture (and the basis), its heating value (net or gross, its basis, per mass or per volume),
    density or specific gravity and composition, its unit, each sourced, as printed or said; and
    the library entry the properties nobody states come from, cited (``library``), never copied
    into the design. One spec serves wood, coal, oil and gas."""

    species: Txt | None = absent("A wood's species", "not named")
    grade: Txt | None = absent("A coal's rank and grade, an oil's grade", "not named")
    dryness: Txt | None = absent("Its dryness, as said: 'well seasoned'", "not said")
    moisture: Pct | None = absent("Its moisture", "not given")
    moisture_basis: Sourced[Literal["wet", "dry"]] | None = addressed(
        "The moisture's basis", when="has:moisture"
    )
    heating_value: Sourced[HeatingValue] | None = absent("Its heating value per mass", "not given")
    heating_value_volume: Sourced[EnergyPerVolume] | None = absent(
        "Its heating value per volume (a gas, an oil)", "not given"
    )
    heating_value_basis: Sourced[Literal["net", "gross"]] | None = addressed(
        "Net or gross: a heating value says which", when="has:heating_value|heating_value_volume"
    )
    heating_value_state: Sourced[Literal["dry", "as-fired", "equilibrated"]] | None = absent(
        "Per dry mass or as fired", "not said"
    )
    density: Sourced[Density] | None = absent("Its density", "not given")
    specific_gravity: Sourced[Number] | None = absent(
        "Its specific gravity (to water), as printed: '0.85 specific gravity'", "not given"
    )
    composition: dict[str, Pct] | None = absent(
        "Its composition: carbon, hydrogen, oxygen, nitrogen, sulphur, ash (in all no more than "
        "the whole)",
        "not given",
    )
    composition_basis: Sourced[Literal["dry", "as-fired"]] | None = addressed(
        "The composition's basis", when="has:composition"
    )
    unit: FuelUnit | None = absent("One unit as burned", "not given")
    library: Txt | None = absent(
        "The library entry the properties nobody states come from, cited", "none"
    )

    @model_validator(mode="after")
    def _a_composition_within_the_whole(self) -> Self:
        least = 0.0
        for v in (self.composition or {}).values():
            if v.open:
                continue
            x = v.taken
            end = x.value if x.value is not None else x.least
            least += 0.0 if end is None else float(end.to("percent").magnitude)
        if least > 100 + 1e-6:
            raise ValueError(f"its composition comes to {least:g} % at the least: over the whole")
        return self


class Fuel(PartBase, FuelSpec):
    """A fuel burned in fireboxes, channels or chambers, as the book (or the user) gives it."""

    kind: Literal["fuel"]
    fuel: Sourced[FuelKind]
    burns_in: list[str] | Gap = Field(
        description="The fireboxes, channels or chambers it burns in; not_given where the book "
        "doesn't say (B0.9)"
    )
    form: Txt | None = absent("'chestnut slats 3 ft long', 'bundles'", "not said")


type BurnerType = Literal["atmospheric", "venturi", "forced", "power"]
"""'atmospheric' and 'venturi': natural draft, the gas drawing its air; 'forced' and 'power': a
blower drives the air."""


class Burners(PartBase):
    """Gas burners: what they fire, their type, count and model or rating (at the pressure it is
    rated at, apart from the supply's), the ports they fire through, the fuel and the supply that
    feeds them, what they are sized for, and where they come on in a hybrid."""

    kind: Literal["burners"]
    fires: str | Gap = Field(
        description="The chamber or firebox they fire; not_given where the book doesn't say (B0.9)"
    )
    type: Sourced[BurnerType] | None = addressed("Their type")
    count: Num | None = addressed("How many")
    model: Txt | None = addressed("Their model", group="rating")
    rating: Sourced[Power] | None = addressed("Each burner's input", group="rating")
    rated_at: Sourced[Pressure] | None = absent("The pressure the rating is at", "not said")
    orifice: Txt | None = absent("Their orifice: a drill size or a diameter", "not given")
    mount: Txt | None = absent("Their mounting: 'a removable rack of welded steel'", "not said")
    ports: list[str] | None = absent("The opening parts they fire into", "not named")
    fuel: str | Gap | None = addressed("The fuel part they burn; not_given where not said (B0.9)")
    supply: str | Gap | None = addressed(
        "The gas-supply part that feeds them; not_given where not said (B0.9)"
    )
    pressure: Sourced[Pressure] | None = absent("The supply's pressure at the burners", "not given")
    sized_for: Sourced[Literal["slow", "fast"]] | None = absent(
        "The firing they are sized for", "not said"
    )
    on_from: Sourced[Temperature] | None = absent(
        "In a hybrid, where they are lit while the elements are on", "not a hybrid"
    )

    @model_validator(mode="after")
    def _a_rating_at_its_pressure(self) -> Self:
        """The pressure a rating is at is the rating's (c3-20): with readings, each reading's, by
        its id."""
        if self.rated_at is None:
            return self
        if self.rating is None:
            raise ValueError("rated_at is the pressure the rating is at: give the rating")
        pressures = {r.id for r in self.rated_at.readings or []}
        ratings = {r.id for r in self.rating.readings or []}
        if pressures and pressures != ratings:
            raise ValueError(
                "rated_at's readings are the rating's, each at its own pressure: give them the "
                "rating's readings' ids"
            )
        return self


type SupplyForm = Literal["cylinders", "tank", "line"]


class GasSupply(PartBase):
    """Where the gas comes from: cylinders on a manifold, a tank, or a line."""

    kind: Literal["gas-supply"]
    form: Sourced[SupplyForm]
    fuel: str | Gap = Field(
        description="The fuel part it holds; not_given where the book doesn't say (B0.9)"
    )
    count: Num | None = absent("Cylinders: how many", "not given")
    size: Txt | None = absent("Cylinders: each one's size, '100 lb'", "not given")
    capacity: Txt | None = absent("A tank's, as named: '500 gallon'", "not given")
    pressure: Sourced[Pressure] | None = absent("A line's, at the burners", "not given")
    tank_pressure: Sourced[Pressure] | None = absent("At the tank or the regulator", "not given")


class ElectricSupply(Spec):
    voltage: Sourced[Voltage]
    phase: Sourced[Literal[1, 3]] | None = absent("Its phase", "not given")
    current: Sourced[Current] | None = absent("The current it carries (the load)", "not given")
    breaker: Sourced[Current] | None = absent("Its breaker", "not given")


class Elements(PartBase):
    """Electric elements in the walls and the floor they line, their supply and control, and where
    they hand over to the fuel in a hybrid kiln (``off_above``)."""

    kind: Literal["elements"]
    in_: list[Surface] | Gap = Field(
        alias="in",
        description="The surfaces they line; not_given where the book doesn't say (B0.9), and in a "
        "user's design, for the tool to place",
    )
    count: Num | None = absent("How many", "not given")
    power: Sourced[Power] | None = addressed("Their power")
    alloy: Txt | None = absent("Their alloy", "not named")
    supply: ElectricSupply | None = addressed("Their supply")
    control: Txt | None = absent("What controls them: 'a digital controller'", "not said")
    off_above: Sourced[Temperature] | None = absent(
        "The hand-over: the elements off above it", "not a hybrid"
    )


class OilFeed(Spec):
    """An oil drip's feed (c3-13): the vessel and its capacity, the valves (as named, and how
    many), the tubing, and the oil's head: its level from its own datum (the drip's top plate,
    ``z_top``, or a valve), each reading of it measured from its own where the book gives two
    (c3-14)."""

    vessel: Txt | None = absent("The vessel: 'a 55 gallon drum'", "not said")
    capacity: Sourced[Volume] | None = absent("Its capacity", "not given")
    valves: Txt | None = absent("The valves, as named: 'gate valves'", "not said")
    valve_count: Num | None = absent("How many valves", "not counted")
    tubing: Txt | None = absent("The tubing, as named: '1/4 in brass tube'", "not said")
    z_head: Offset | None = absent(
        "The oil's level, from its datum (the drip's top plate, z_top; a valve)", "not given"
    )


class OilDrip(PartBase):
    """An oil drip unit (c3-12, c3-13): the channel or firebox it drips into, the face of it the
    unit stands in (its own faces may hold openings: its air) and the opening it fires through;
    its plates, counted per unit (``plates``) and in all (``plates_total``, checked against the
    units' count), each plate's width across and length along, their spacing as the vertical drop
    from one to the next (``plate_spacing``) or their pitch along the line of plates
    (``plate_pitch``), their overlap (less than their length), lip and slope; its top plate's
    level (``z_top``: the feed's head is measured from it, and stands above it); its flow and its
    feed."""

    kind: Literal["oil-drip"]
    in_: str | Gap = Field(
        alias="in",
        description="The channel or firebox it drips into; not_given where the book doesn't say "
        "(B0.9)",
    )
    through: str | None = absent("The opening it fires through", "not named")
    face: Sourced[Face] | None = absent("The face of the channel it stands in", "not said")
    fuel: str | Gap | None = addressed(
        "The fuel part it burns; not_given where the book doesn't say (B0.9)"
    )
    count: Num | None = addressed("How many units")
    plates: Num | None = absent("Plates per unit", "not given")
    plates_total: Num | None = absent(
        "Plates in all, where the book counts them so ('a total of nine')", "not counted in all"
    )
    plate_width: Plain | None = absent("Each plate's width across", "not given")
    plate_length: Plain | None = absent("Each plate's length along", "not given")
    plate_spacing: Height | None = absent(
        "The vertical drop from one plate to the next", "not given"
    )
    plate_pitch: Pitch | None = absent(
        "The plates' spacing along the line of plates, centre to centre", "not given"
    )
    overlap: Plain | None = absent("How far each plate overlaps the next", "not given")
    lip: Txt | None = absent("A lip on the plates, as named: 'a lip along the side'", "none said")
    slope: Rat | None = absent("The plates' slope", "not given")
    z_top: Offset | None = absent(
        "Its top plate's level: the feed's head is measured from it", "not placed"
    )
    rate: Sourced[Flow] | None = absent("Each unit's flow at full fire", "not given")
    feed: OilFeed | None = absent("Its feed", "not given")


type Carrier = Literal["rails", "wheels", "trolleys", "hinge", "track", "hoist", "hand"]


class Moving(PartBase):
    """Parts that move: a car carrying the floor, a box over a fixed hearth, a hung door, a lid.
    ``moves`` names parts, or parts of parts (``chamber.floor``, ``chamber.left``: a car carrying
    only the floor, a box moving its walls, c3-9)."""

    kind: Literal["moving"]
    form: Sourced[Literal["car", "hung-door", "hinged-door", "lid", "box", "sliding-door"]]
    moves: list[str] | Gap = Field(
        description="The parts, or parts of parts, that move with it; not_given where the book "
        "doesn't say (B0.9)"
    )
    runs_on: Sourced[Carrier] | None = addressed("What it runs on")
    carriers: Num | None = absent("How many trolleys or wheels", "not given")
    rating: Sourced[Mass] | None = absent("Each carrier's rating", "not given")
    width: Plain | None = absent("Its width", "not given")
    length: Plain | None = absent("Its length", "not given")


type Part = Annotated[
    Chamber
    | Roof
    | Wall
    | Firebox
    | Opening
    | BagWall
    | Post
    | Flue
    | Chimney
    | Damper
    | Restraint
    | Shell
    | Fuel
    | Burners
    | GasSupply
    | Elements
    | OilDrip
    | Moving,
    Field(discriminator="kind"),
]

FACES: dict[str, frozenset[str]] = {
    "chamber": frozenset({"front", "back", "left", "right", "floor", "wall", "top"}),
    "roof": frozenset(
        {"crown", "surface", "flank-front", "flank-back", "flank-left", "flank-right"}
    ),
    "wall": frozenset({"front", "back", "left", "right", "top"}),
    "firebox": frozenset({"front", "back", "left", "right", "top", "floor", "wall", "grate"}),
    "opening": frozenset({"bricking", "leaf"}),
    "chimney": frozenset({"wall", "top", "foot", "front", "back", "left", "right"}),
    "flue": frozenset({"wall", "top", "floor", "front", "back", "left", "right"}),
    "bag-wall": frozenset({"front", "back", "left", "right", "top", "wall", "foot"}),
    "post": frozenset({"front", "back", "left", "right", "top", "foot"}),
    "oil-drip": frozenset({"front", "back", "left", "right", "top"}),
}
"""The faces an opening, a lining or a springing can be on, by the kind of part."""

Floor.model_rebuild()
