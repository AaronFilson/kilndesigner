"""The kiln's one frame and its datums (ADR 0018).

Every kiln has one frame, the same for every part, and its axes are fixed by the format:

- **x** runs along the draft, from the firing end (the **front**) towards the flue end (the
  **back**). The front rule, by the gas path (revision 3, c2-46): the front is where the fire
  enters the ware chamber, the back where the gas leaves it for the flue. In order, where that
  leaves a choice: in an updraft, where the draft rises, the stoking side; where several fireboxes
  are alike and stand at an end (a round kiln's ring of fireboxes, troughs stoked from both
  sides), the one the book draws at the foot of its plan, or names first; where nothing is fired
  from an end (an electric kiln, a car kiln), the loading end. ``frame.front_is`` names the rule
  applied, and the consistency pass checks it against the parts (a cross, down or climbing
  draft's exits lie towards +x).
- **y** runs across, positive to the **left** looking along +x (from the front towards the back);
  the **right** is −y.
- **z** is up, plumb. A height is never measured along a slope.

So the frame is right-handed (x forward, y left, z up, as a vehicle's frame in ISO 8855). Front,
back, left and right mean these sides of the kiln everywhere, whatever the book calls them; the
book's names are mapped to them once, in ``frame.book_names``. Only the origin is the design's: a
sentence says which physical point is x = y = z = 0, and ``frame.zero`` names, for each axis, the
position that is 0 there, so the sentence is checked when the design is read.

Every position is an ``Offset`` (``values.py``): a signed distance along one axis from a named
datum, a part's face, another position, or the origin; or not given, an unknown that cancels in
differences (B0.10). Its axis is its field's: an Offset in a field whose name starts with x, y or z
runs along that axis (``x_from``, ``y_centre``, ``z_top``), one in a pattern runs along the
pattern's axis, and a datum's along the datum's. A plan bearing (``bearing``) is an angle about a
vertical line, from +x towards +y (counter-clockwise seen from above).
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from kilndesigner.design2.values import FieldSourced, Offset, Prose, Source, Sourced, absent

type Axis = Literal["x", "y", "z"]

AXES = (
    "x along the draft from the firing end (front) to the flue end (back); y across, positive "
    "to the left looking along +x; z up, plumb"
)

FACE_AXIS: dict[str, Axis] = {
    "front": "x",
    "back": "x",
    "left": "y",
    "right": "y",
    "floor": "z",
    "top": "z",
    "crown": "z",
    "foot": "z",
}
"""A part's faces that are positions in the frame, and their axes (``derive.py`` works them out
from the part's place and size): its front and back are x, its left and right y; its floor (a
chamber's, a firebox's, a flue's floor level), its top (a wall's, a chimney's, a bag wall's), a
roof's crown and a chimney's or a bag wall's foot are z."""


class Datum(FieldSourced):
    """A named level or line the book measures from: the grate bars' underside, a chamber's floor,
    the pit's floor, the dome's springline. Its place is an Offset from another datum, a part's
    face or the origin, or not given (a box drawn apart from the kiln: the positions measured from
    it keep their distances, B0.10)."""

    axis: Axis
    is_: Prose = Field(alias="is", min_length=1, description="The feature it is, in words")
    at: Offset = Field(description="Its place: 'origin' where it is the origin's")
    source: Source | None = absent("Why it is where it is", "a user's datum, unsourced")


type View = Literal["from-front", "from-back", "from-left", "from-right", "plan"]
"""Where a figure is seen from: from the front (standing at −x looking along +x, so its left is
the frame's left), from the back (its left the frame's right), from the left (+y, its left the
frame's back), from the right (−y, its left the frame's front), or a plan from above."""


class BookName(FieldSourced):
    """What the book calls a side or a dimension, and what it is in the frame: the Kannofen's
    book 'back' is the frame's front; Kitade's printed '4' WIDE' runs along x. A figure's own left
    and right map by the view it is drawn from (``view``)."""

    book: Prose = Field(min_length=1)
    frame: Prose = Field(min_length=1)
    view: View | None = absent("The figure's view, for its sides", "a name that isn't a side's")
    source: Source | None = absent("Why the book's name is this side", "a user's name, unsourced")


type FrontRule = Literal["firing-end", "stoking-side", "first-of-alike", "loading-end"]


class Frame(FieldSourced):
    """The kiln's frame: the axes are the format's (``AXES``); the origin is the design's. Its
    front rule (``front_is``) and its zeros may each name their source (``field_sources``)."""

    origin: Prose = Field(min_length=1, description="The physical point that is x = y = z = 0")
    zero: dict[Axis, str] | None = absent(
        "For each axis, the position that is 0 there ('chamber-1.front', 'floor'): the origin's "
        "sentence, checked",
        "the origin's sentence unchecked (a user's design)",
    )
    front: Prose = Field(min_length=1, description="What the frame's front is on this kiln")
    front_is: FrontRule | Sourced[FrontRule] | None = absent(
        "Which of the format's front rules places it: the rule, or its readings where the book "
        "can be read two ways, one taken or none (Phase 4's gap)",
        "a user's design, its front its own",
    )

    def front_rule(self) -> FrontRule | None:
        """The front rule the frame is placed by: its own, or its taken reading's; None where it
        isn't given or its readings are an open conflict."""
        rule = self.front_is
        if isinstance(rule, Sourced):
            return None if rule.open else rule.taken.value
        return rule

    book_names: list[BookName] = absent(
        "The book's names for the frame's sides and dimensions",
        "the book names no side otherwise than the frame does",
        default=[],
    )


__all__ = ["AXES", "FACE_AXIS", "Axis", "BookName", "Datum", "Frame", "FrontRule", "Offset", "View"]
