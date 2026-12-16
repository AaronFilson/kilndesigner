"""Olsen's fast-fire wood kiln, laid brick by brick.

The model and its bricks, after The Kiln Book, 4th ed., pp.139-142 (Figs. 5-35 to 5-47). The
ledger is docs/modeling/olsen-fast-fire-figures.md. This is the first kiln here whose masonry
is its bricks (``laid``), not whole walls.

**The foundation** is the firebox: hard firebrick laid flat in an S, as Fig. 5-37 draws one
course. Three walls run across the kiln (front, middle, back) with a channel between each
pair, and each channel is closed at one end by a short wall: the front channel at the kiln's
left, the back channel at its right. The open ends are the two firebox mouths, one on each
side of the kiln. The courses alternate so that every joint breaks; the second course is this
model's (the figure draws one): each corner turned the other way, which the owner confirmed
is how it is laid (2026-12-08).

**The chimney's base** is a block of the same brick behind the back wall, as high as the
foundation.

**The floor** is kiln shelves laid over the channels, two to each, set so each bears the same
on the wall at either side of its channel. They stop one brick short of each channel's closed
end: that slot, as long as the channel is wide, is the inlet flue into the chamber. Round the
shelves the foundation's top is made up level with pieces of shelf.

**The chamber** stands on the floor, one insulating brick thick, its outside the foundation's.
The front is two piers with the door between them. The exit flue is an opening at the back
wall's foot on the centre line, with a longer brick over it. The back wall and the front
piers rise past the arch: p.140 says so of the back wall and the door's bricks, and the
owner of the piers (2026-12-08).

**The door** is bricked up for each firing "in rowlock" (Fig. 5-35): bricks on edge, 2½ in
thick and 4½ in a course, end to end across the opening, alternate courses begun with a
half. This model stands it flush with the piers' inside, where it closes the arch's open end
(the figures do not say where in the piers' 4½ in it stands). The hole p.141 leaves "at the
top center of the door" is notched out of the top course.

**The bag walls and the shelves** (Figs. 5-35 and 5-44, pp.141-142): at each side a row of bricks
on edge under the shelves' ends, a shelf's length apart over all, so the shelves laid
across them bear on a row's whole top at each end, as the figures draw it. The space between
a row and the side wall is where the fire comes up from the inlet flue; the space under the
shelves, between the rows, is the floor's exit channel to the exit flue (Fig. 5-47). Each row
after the first stands on the shelves over the row below and carries the next shelves; the
design's file says how many rows (Fig. 5-35 draws three). The shelves lie one
behind another with the printed gap between them and behind the last, as many as leave a
brick's width clear in front. The rows are as long as the shelves' plan and laid as
Fig. 5-35 draws them (the owner, 2026-12-09: "it shows where the gaps and cut off is. Use
it"): the first tight, each one above it with one opening away from its inlet flue
(``setting``).

**The arch** springs from featheredge skewbacks stood on the side walls, each backed by a 2 in
brick (HarbisonWalker's skew for a 4½ in arch at 1½ in a foot). Its rise is what the
featheredge's slope gives. It is one brick thick, of No. 1 arch bricks and straights in the
mix HarbisonWalker's method gives, the rows along the kiln breaking joint. It runs between the
front piers' backs and the back wall's face.

The frame of reference: x across the kiln (its right, seen from the front, is +x), y from the
foundation's front face (0) to the back, z up from the ground the foundation stands on.
Lengths are metres.

**The chimney** is "made from chimney flues" (Fig. 5-37): clay flue liners stood one on
another on the platform, against the back wall, on the centre line. The printed 9 by 9 in is
taken as its inside and the printed 14 ft as the liners' height from the platform. The exit
flue is cut through the first liner's front, opposite the opening in the back wall. Each
liner is one part of the solid, not a brick.

**The grates** are in the model for the air's way in (``grate``); they are not in the solid.

**The frame** is angle iron bolted together (Fig. 5-36): four corner uprights, a rail round
the top and one half way up (``frame``). It is in the solid and the bill; it carries nothing
in the heat or the draft.

Not laid yet: the ware (no piece is sized), shelves on posts (no post is sized), the frame's
board. The heat and the draft are ``fast_fire_heat``'s, the report ``fast_fire_report``'s
and the sheet ``fast_fire_drawing``'s.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from kilndesigner.resolved import laid
from kilndesigner.resolved.groundhog import WoodFire
from kilndesigner.resolved.laid import Brick, Shape, row, without
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.solid import KilnPart, Solid, box, less
from kilndesigner.resolved.steel import Angle, Member, angle
from kilndesigner.v2 import bricks as hwi

FIREBOX, BASE, FLOOR, WALL, SKEWBACK, ARCH = (
    "firebox",
    "chimney-base",
    "floor",
    "wall",
    "skewback",
    "arch",
)
DOOR, BAG, SHELF, CHIMNEY = "door", "bag-wall", "shelf", "chimney"
STEEL = "steel"  # the frame's parts' kind
ANGLE_IRON = "angle iron"  # Fig. 5-36's words; no grade is printed
UPRIGHT, TOP_RAIL, RAIL = "upright", "top rail", "half-way rail"


class FfBrick(Strict):
    """The standard brick everything is laid in."""

    length: Value
    width: Value
    thickness: Value


class FfFoundation(Strict):
    width: Value  # across the kiln
    depth: Value  # front to back
    channel: Value  # each firebox channel, front to back
    courses: Value
    material: Value


class FfChimneyBase(Strict):
    width: Value
    depth: Value


class FfFloor(Strict):
    shelf: Value  # each shelf is square
    thickness: Value
    material: Value


class FfChamber(Strict):
    courses: Value  # the side walls, floor to springing
    door: Value  # clear, between the two front piers
    material: Value


class FfExit(Strict):
    width: Value
    height: Value
    lintel: Value  # the brick that spans it


class FfDoor(Strict):
    courses: Value  # of bricks on edge, from the floor
    hole: Value  # square, left open at its top centre
    material: Value


class FfBagWall(Strict):
    rows: Value  # one over another, each carrying shelves
    gap: Value  # the opening left in each row above the first, away from its inlet flue
    material: Value


class FfShelves(Strict):
    """The setting's shelves, laid across the kiln on the bag walls."""

    length: Value  # across the kiln
    width: Value  # front to back
    thickness: Value
    gap: Value  # between one and the next, and behind the last
    weight: Value  # one shelf's
    material: Value


class FfGrate(Strict):
    """Each firebox's grate: round bars across a frame on legs, pushed to the channel's
    closed end. Not in the solid; the air's way in is worked from it."""

    length: Value
    width: Value
    bar: Value  # each bar's thickness
    pitch: Value  # from one bar's middle to the next
    height: Value  # the bars' top above the firebox's floor


class FfShell(Strict):
    brick_emissivity: Value


class FfChimney(Strict):
    """Clay flue liners stood on the platform."""

    inside: Value  # square
    height: Value  # of the liners, from the platform
    wall: Value
    liner: Value  # one liner's length
    material: Value


class FfFrame(Strict):
    """The angle-iron frame round the kiln (Fig. 5-36)."""

    angle: Value  # the rolled section, by its name
    rail: Value  # the half-way rail's top, over the ground


class FfPrinted(Strict):
    """What the figures print of the finished kiln: checked, never used."""

    firebricks: Value | None = None
    firebricks_with_sixth_row: Value | None = None
    chimney_base_bricks: Value | None = None
    setting_space: Value | None = None
    capable: Value | None = None  # the time to its cone the book says it can fire in
    fastest: Value | None = None  # the fastest firing of the design the book records
    log_first: Value | None = None  # the logged firing's first reading, after lighting
    log_step: Value | None = None  # from each reading to the next
    log_times: list[Value] = Field(default_factory=list)  # explicit times for irregular logs
    log: list[Value] = Field(default_factory=list)  # chamber temperature at each reading


class FastFireKiln(Resolved):
    kind: Literal["fast-fire"]
    brick: FfBrick
    foundation: FfFoundation
    chimney_base: FfChimneyBase
    floor: FfFloor
    chamber: FfChamber
    exit: FfExit
    door: FfDoor
    bag_wall: FfBagWall
    shelves: FfShelves
    chimney: FfChimney
    frame: FfFrame
    grate: FfGrate
    fire: WoodFire
    shell: FfShell
    load: Load
    site: Site
    rating: Rating
    printed: FfPrinted = FfPrinted()


def _whole(length: float, unit: float) -> bool:
    """Whether a length is a whole number of a unit, to the hair."""
    return abs(length / unit - round(length / unit)) < 1e-6


@dataclass(frozen=True)
class FastFireGeometry:
    """The kiln's sizes, all worked from the model's values (m)."""

    brick: float
    wide: float
    thick: float
    width: float
    depth: float
    channel: float
    courses: int
    base_width: float
    base_depth: float
    shelf: float
    shelf_thickness: float
    wall_courses: int
    door: float
    exit_width: float
    exit_height: float
    lintel: float
    door_courses: int
    door_hole: float
    bag_rows: int
    bag_gap: float
    shelf_long: float
    shelf_wide: float
    shelf_thick: float
    shelf_gap: float
    chimney_inside: float
    chimney_height: float
    chimney_wall: float
    liner: float
    frame_rail: float
    grate_length: float
    grate_width: float
    grate_bar: float
    grate_pitch: float
    grate_height: float

    @classmethod
    def of(cls, kiln: FastFireKiln) -> FastFireGeometry:
        g = FastFireGeometry(
            brick=kiln.brick.length.metres(),
            wide=kiln.brick.width.metres(),
            thick=kiln.brick.thickness.metres(),
            width=kiln.foundation.width.metres(),
            depth=kiln.foundation.depth.metres(),
            channel=kiln.foundation.channel.metres(),
            courses=kiln.foundation.courses.count(),
            base_width=kiln.chimney_base.width.metres(),
            base_depth=kiln.chimney_base.depth.metres(),
            shelf=kiln.floor.shelf.metres(),
            shelf_thickness=kiln.floor.thickness.metres(),
            wall_courses=kiln.chamber.courses.count(),
            door=kiln.chamber.door.metres(),
            exit_width=kiln.exit.width.metres(),
            exit_height=kiln.exit.height.metres(),
            lintel=kiln.exit.lintel.metres(),
            door_courses=kiln.door.courses.count(),
            door_hole=kiln.door.hole.metres(),
            bag_rows=kiln.bag_wall.rows.count(),
            bag_gap=kiln.bag_wall.gap.metres(),
            shelf_long=kiln.shelves.length.metres(),
            shelf_wide=kiln.shelves.width.metres(),
            shelf_thick=kiln.shelves.thickness.metres(),
            shelf_gap=kiln.shelves.gap.metres(),
            chimney_inside=kiln.chimney.inside.metres(),
            chimney_height=kiln.chimney.height.metres(),
            chimney_wall=kiln.chimney.wall.metres(),
            liner=kiln.chimney.liner.metres(),
            frame_rail=kiln.frame.rail.metres(),
            grate_length=kiln.grate.length.metres(),
            grate_width=kiln.grate.width.metres(),
            grate_bar=kiln.grate.bar.metres(),
            grate_pitch=kiln.grate.pitch.metres(),
            grate_height=kiln.grate.height.metres(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        """Say why a kiln of these sizes can't be laid."""
        standard = laid.STRAIGHT
        if (self.brick, self.wide, self.thick) != (
            standard.length,
            standard.width,
            standard.thickness,
        ):
            raise ValueError(
                "the bricks are the standard 9 by 4½ by 2½ in: no other series is laid"
            )
        if abs(self.depth - (3 * self.wide + 2 * self.channel)) > laid.HAIR:
            raise ValueError(
                "the foundation's depth is its three walls, one brick wide each, and the two "
                "channels between them"
            )
        if abs(self.width - 2 * (self.shelf + self.wide)) > laid.HAIR or self.shelf <= self.channel:
            raise ValueError(
                "two shelves side by side must leave one brick's width of each channel open "
                "as its inlet flue, next the short wall that closes it, and each shelf must "
                "be longer than a channel is wide to bear on both its walls"
            )
        if not 0 < self.door < self.inside_width or self.courses < 1:
            raise ValueError(
                "the door stands between two piers, narrower than the chamber is wide, on a "
                "foundation of one course or more"
            )
        if (
            not self.exit_width < self.lintel <= self.inside_width
            or not (
                abs(self.lintel - laid.LONG_STRAIGHT.length) <= laid.HAIR
                or abs(self.lintel - laid.LINTEL_18.length) <= laid.HAIR
            )
            or not _whole(self.exit_height, self.thick)
            or self.wall_courses <= self.exit_courses
            or not (_whole(self.base_width, self.brick) and _whole(self.base_depth, self.brick))
        ):
            raise ValueError(
                "the exit flue is whole courses high, lower than the wall, and spanned by "
                "the 13½ in straight or 18 in lintel; the chimney's base is whole bricks each way"
            )
        if (
            not self.crown + self.wide - laid.HAIR <= self.door_top <= self.top + laid.HAIR
            or not 0 < self.door_hole < self.wide
        ):
            raise ValueError(
                "the door's bricks, on edge, go up past the arch's top and no higher than "
                "the piers, with a hole at the top centre smaller than a course is high"
            )
        if (
            min(self.shelf_thick, self.shelf_wide) <= 0
            or self.shelf_gap < 0
            or not 1 <= self.bag_rows < (self.springing - self.floor) / self.tier
            or (self.inside_width - self.shelf_long) / 2 < self.wide - laid.HAIR
            or self.shelves_deep < 1
        ):
            raise ValueError(
                "the shelves lie across the kiln on the bag walls: one row or more of "
                "bricks on edge with its shelves, all under the arch's springing, a brick's "
                "width or more clear at each side for the inlet flues, and room for one "
                "shelf or more front to back"
            )
        if not 0 <= self.bag_gap <= self.shelf_wide - self.brick + laid.HAIR:
            raise ValueError(
                "the opening in a bag wall's upper rows is left under one shelf, between two "
                "half bricks that carry that shelf's end: no wider than the shelf less a brick"
            )
        if (
            min(self.chimney_wall, self.liner) <= 0
            or not _whole(self.chimney_height, self.liner)
            or self.chimney_outside > min(self.base_width, self.base_depth) + laid.HAIR
            or self.exit_width > self.chimney_inside + laid.HAIR
            or self.floor + self.exit_height > self.firebox_top + self.liner
        ):
            raise ValueError(
                "the chimney is whole flue liners standing on its platform, no wider "
                "outside than the platform, wide enough inside to take the exit flue, "
                "which enters within the first liner"
            )
        if not self.firebox_top < self.frame_rail < self.springing:
            raise ValueError(
                "the frame's half-way rail stands over the fireboxes' mouths and under the "
                "arch's springing"
            )
        if (
            not 0 < self.grate_bar < self.grate_pitch
            or not 0 < self.grate_width <= self.channel + laid.HAIR
            or not 0 < self.grate_length <= self.channel_length + laid.HAIR
            or not self.grate_bar < self.grate_height < self.firebox_top
        ):
            raise ValueError(
                "the grate stands in its firebox: no wider or longer than the channel, its "
                "bars thinner than their pitch, their top above the floor and under the "
                "shelves"
            )

    @property
    def channel_length(self) -> float:
        """A firebox channel from its closed end to its mouth in the kiln's side."""
        return self.width - self.wide

    @property
    def segment_area(self) -> float:
        """The section under the arch, above the springing."""
        r, a = self.radius, self.skew
        return r * r * (a - math.sin(a) * math.cos(a))

    @property
    def setting_depth(self) -> float:
        """The shelves' plan, front to back."""
        n = self.shelves_deep
        return n * self.shelf_wide + (n - 1) * self.shelf_gap

    @property
    def chimney_outside(self) -> float:
        return self.chimney_inside + 2 * self.chimney_wall

    @property
    def liners(self) -> int:
        return round(self.chimney_height / self.liner)

    @property
    def chimney_top(self) -> float:
        """z of the chimney's top: its liners stand on the platform."""
        return self.firebox_top + self.chimney_height

    @property
    def door_top(self) -> float:
        """z of the door's top course's top: its courses are bricks on edge."""
        return self.floor + self.door_courses * self.wide

    @property
    def tier(self) -> float:
        """One row of the bag wall and the shelf on it."""
        return self.wide + self.shelf_thick

    @property
    def shelves_deep(self) -> int:
        """The shelves one behind another: as many as leave the gap behind the last and a
        brick's width clear in front (p.142: "a 4½in. space on both sides… and in front")."""
        room = self.inside_depth - self.wide
        return int((room + laid.HAIR) // (self.shelf_wide + self.shelf_gap))

    @property
    def shelves_front(self) -> float:
        """y of the first shelf's front edge."""
        back = self.depth - self.wide
        return back - self.shelves_deep * (self.shelf_wide + self.shelf_gap)

    @property
    def side_space(self) -> float:
        """Between a side wall and the bag wall: where the fire comes up."""
        return (self.inside_width - self.shelf_long) / 2

    @property
    def half(self) -> float:
        return self.width / 2

    @property
    def firebox_top(self) -> float:
        return self.courses * self.thick

    @property
    def floor(self) -> float:
        """z of the chamber's floor: the shelves' top."""
        return self.firebox_top + self.shelf_thickness

    @property
    def inside_width(self) -> float:
        return self.width - 2 * self.wide

    @property
    def inside_depth(self) -> float:
        return self.depth - 2 * self.wide

    @property
    def springing(self) -> float:
        """z of the side walls' top, where the skewbacks stand and the arch springs."""
        return self.floor + self.wall_courses * self.thick

    @property
    def skew(self) -> float:
        """The arch's half angle (rad): the featheredge's slope from plumb, stood on edge."""
        f = laid.FEATHEREDGE
        assert f.thin is not None
        return math.atan((f.thickness - f.thin) / f.width)

    @property
    def radius(self) -> float:
        """The arch's inside radius: its span, sprung at the skewback's slope."""
        return self.inside_width / 2 / math.sin(self.skew)

    @property
    def rise(self) -> float:
        return self.radius * (1 - math.cos(self.skew))

    @property
    def crown(self) -> float:
        """z of the arch's inside at its crown."""
        return self.springing + self.rise

    @property
    def upper_courses(self) -> int:
        """The courses the back wall and the front piers rise above the springing, to pass
        the arch's top."""
        return math.ceil((self.rise + self.wide) / self.thick - 1e-9)

    @property
    def top(self) -> float:
        return self.springing + self.upper_courses * self.thick

    @property
    def exit_courses(self) -> int:
        return round(self.exit_height / self.thick)

    @property
    def shelf_edge(self) -> float:
        """y of the shelves' front edge: the two rows stand midway on the foundation, so each
        shelf bears the same on the wall each side of its channel."""
        return (self.depth - 2 * self.shelf) / 2

    @property
    def inlet_flues(self) -> tuple[tuple[float, float, float, float], ...]:
        """The two inlet flues through the floor, each (x0, y0, x1, y1): the front channel's
        at the kiln's left, the back channel's at its right."""
        w, c, h = self.wide, self.channel, self.half
        return ((-h + w, w, -h + 2 * w, w + c), (h - 2 * w, 2 * w + c, h - w, 2 * (w + c)))

    @property
    def chamber_volume(self) -> float:
        """The chamber's space: its box to the springing and the segment under the arch."""
        box = self.inside_width * (self.springing - self.floor)
        return (box + self.segment_area) * self.inside_depth


def foundation(g: FastFireGeometry, material: str, courses: int | None = None) -> list[Brick]:
    """The firebox's courses. The odd ones are Fig. 5-37's: the front and back walls the whole
    width, the middle wall between the two short walls. The even ones turn each corner the
    other way, so no joint stands on a joint."""
    w, h, mid, back = g.wide, g.half, g.wide + g.channel, g.depth - g.wide
    out: list[Brick] = []
    for k in range(1, (g.courses if courses is None else courses) + 1):
        z = (k - 1) * g.thick

        def lay(axis: laid.Axis, a: float, b: float, across: float, k: int = k, z: float = z,
                first: float | None = None) -> list[Brick]:  # fmt: skip
            return row(FIREBOX, k, material, axis, a, b, across, z, first=first)

        if k % 2:
            out += lay("x", -h, h, 0.0) + lay("x", -h + w, h - w, mid) + lay("x", -h, h, back)
            out += lay("y", w, mid + w, -h) + lay("y", mid, back, h - w)
        else:
            out += lay("y", 0.0, mid, -h) + lay("x", -h + w, h, 0.0) + lay("x", -h, h, mid)
            out += lay("y", mid + w, g.depth, h - w)
            out += lay("x", -h, h - w, back, first=g.brick / 2)
    return out


def chimney_base(g: FastFireGeometry, material: str) -> list[Brick]:
    """The block behind the back wall: each course laid across the one under it."""
    x0, y0 = -g.base_width / 2, g.depth
    out: list[Brick] = []
    for k in range(1, g.courses + 1):
        z = (k - 1) * g.thick
        for j in range(round((g.base_depth if k % 2 else g.base_width) / g.wide)):
            if k % 2:
                out += row(BASE, k, material, "x", x0, -x0, y0 + j * g.wide, z)
            else:
                out += row(BASE, k, material, "y", y0, y0 + g.base_depth, x0 + j * g.wide, z)
    return out


def floor(g: FastFireGeometry, material: str) -> list[Brick]:
    """The shelves over the channels and the pieces of shelf that make up the rest of the
    foundation's top to their level, leaving the two inlet flues open."""
    s, w, h, e, z = g.shelf, g.wide, g.half, g.shelf_edge, g.firebox_top
    shape = Shape(f"{s / laid.IN:g} in shelf", s, s, g.shelf_thickness)

    def slab(x0: float, y0: float, x1: float, y1: float, whole: bool = False) -> Brick:
        top = z + g.shelf_thickness
        return Brick(FLOOR, 1, material, shape, (x0, y0, z), (x1, y1, top), not whole)

    out = [slab(-h + 2 * w + i * s, e, -h + 2 * w + (i + 1) * s, e + s, True) for i in (0, 1)]
    out += [slab(-h + i * s, e + s, -h + (i + 1) * s, e + 2 * s, True) for i in (0, 1)]
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = g.inlet_flues
    fillers = (
        (-h, 0.0, h, e),  # along the front
        (-h, g.depth - e, h, g.depth),  # along the back
        (-h, e, ax0, e + s),  # over the front channel's short wall
        (ax0, e, ax1, ay0),  # before the left flue
        (ax0, ay1, ax1, e + s),  # behind it
        (bx1, e + s, h, g.depth - e),  # over the back channel's short wall
        (bx0, e + s, bx1, by0),  # before the right flue
        (bx0, by1, bx1, g.depth - e),  # behind it
    )
    out.extend(
        slab(x0, y0, x1, y1)
        for x0, y0, x1, y1 in fillers
        if x1 - x0 > laid.HAIR and y1 - y0 > laid.HAIR
    )
    return out


def walls(g: FastFireGeometry, material: str) -> list[Brick]:
    """The chamber's walls in stretcher courses: the side walls through the corners in the odd
    courses, the back wall and the front piers' returns through them in the even ones. The
    exit flue is left out of the back wall's foot and a long brick laid over it. Above the
    springing only the back wall and the front piers go on."""
    w, h, t, d = g.wide, g.half, g.thick, g.depth
    inner, jamb, back = h - w, g.door / 2, d - w
    out: list[Brick] = []
    for k in range(1, g.wall_courses + g.upper_courses + 1):
        z = g.floor + (k - 1) * t

        def lay(axis: laid.Axis, a: float, b: float, across: float, k: int = k, z: float = z,
                first: float | None = None) -> list[Brick]:  # fmt: skip
            return row(WALL, k, material, axis, a, b, across, z, first=first)

        half = g.brick / 2 if k % 2 else None
        if k > g.wall_courses:
            course = lay("x", -h, h, back, first=half)
            course += lay("x", -h, -jamb, 0.0, first=half) + lay("x", jamb, h, 0.0, first=half)
        elif k % 2:
            course = lay("y", 0.0, d, -h) + lay("y", 0.0, d, inner) + lay("x", -inner, inner, back)
            course += lay("x", -inner, -jamb, 0.0) + lay("x", jamb, inner, 0.0)
        else:
            course = lay("x", -h, h, back) + lay("x", -h, -jamb, 0.0) + lay("x", jamb, h, 0.0)
            course += lay("y", w, back, -h) + lay("y", w, back, inner)
        if k <= g.exit_courses:
            e = g.exit_width / 2
            course = without(course, (-e, back, z), (e, d, z + t), "x")
        if k == g.exit_courses + 1:
            low, high = (-g.lintel / 2, back, z), (g.lintel / 2, d, z + t)
            course = without(course, low, high, "x")
            lintel = (
                laid.LONG_STRAIGHT
                if abs(g.lintel - laid.LONG_STRAIGHT.length) <= laid.HAIR
                else laid.LINTEL_18
            )
            course.append(Brick(WALL, k, material, lintel, low, high))
        out += course
    return out


def skewbacks(g: FastFireGeometry, material: str) -> list[Brick]:
    """A featheredge stood on edge along each side wall's top, its slope to the arch, and a
    2 in brick on edge behind it: together one wall's thickness."""
    two, f = laid.TWO_INCH, laid.FEATHEREDGE
    assert f.thin is not None
    y0, y1, z = g.wide, g.depth - g.wide, g.springing
    out: list[Brick] = []
    for side in (-1, 1):
        outer = side * g.half
        near = min(outer, outer - side * two.thickness)
        out += row(SKEWBACK, 1, material, "y", y0, y1, near, z, shape=two, on_edge=True)
        foot, toe = outer - side * two.thickness, outer - side * g.wide
        tip = foot - side * f.thin
        for b in row(SKEWBACK, 1, material, "y", y0, y1, min(foot, toe), z, first=g.brick / 2):
            outline = ((foot, z), (toe, z), (tip, z + f.width), (foot, z + f.width))
            low = (min(foot, toe), b.low[1], z)
            high = (max(foot, toe), b.high[1], z + f.width)
            out.append(Brick(SKEWBACK, 1, material, f, low, high, b.cut, outline))
    return out


def arch_mix(g: FastFireGeometry) -> tuple[int, int]:
    """The arch bricks and the straights round one ring, by HarbisonWalker's method."""
    schedule = hwi.arch_brick_schedule(
        name="arch",
        span_m=g.inside_width,
        rise_m=g.rise,
        thickness_m=g.wide,
        brick_thickness_in=g.thick / laid.IN,
    )
    mix = dict(schedule.bricks_per_ring)
    tapered, straight = mix.pop("No. 1 arch", 0), mix.pop("Straight", 0)
    if mix:
        raise ValueError(
            f"an arch of this span wants {', '.join(mix)}: only No. 1 arch bricks and "
            "straights are laid"
        )
    return tapered, straight


def arch(g: FastFireGeometry, material: str) -> list[Brick]:
    """The arch's bricks: rows along the kiln from one springing to the other, the straights
    spread evenly among the arch bricks, each row breaking joint with the next. The bricks'
    inside faces together are a little more than the arch's inside (they are trimmed or the
    ring is keyed to fit): each takes its share of the angle."""
    tapered, straight = arch_mix(g)
    n = tapered + straight
    shapes = [
        laid.STRAIGHT if (i + 1) * straight // n > i * straight // n else laid.ARCH_1
        for i in range(n)
    ]
    faces = [s.thickness if s.thin is None else s.thin for s in shapes]
    r, deep, centre = g.radius, g.wide, g.springing - g.radius * math.cos(g.skew)

    def at(radius: float, angle: float) -> tuple[float, float]:
        return radius * math.sin(angle), centre + radius * math.cos(angle)

    out: list[Brick] = []
    a0 = -g.skew
    for i, (shape, face) in enumerate(zip(shapes, faces, strict=True)):
        a1 = a0 + 2 * g.skew * face / sum(faces)
        outline = (at(r, a0), at(r, a1), at(r + deep, a1), at(r + deep, a0))
        xs, zs = [p[0] for p in outline], [p[1] for p in outline]
        first = g.brick / 2 if i % 2 else None
        for b in row(ARCH, i + 1, material, "y", g.wide, g.depth - g.wide, 0.0, 0.0, first=first):
            low, high = (min(xs), b.low[1], min(zs)), (max(xs), b.high[1], max(zs))
            out.append(Brick(ARCH, i + 1, material, shape, low, high, b.cut, outline))
        a0 = a1
    return out


def door(g: FastFireGeometry, material: str) -> list[Brick]:
    """The door's bricking: bricks on edge across the opening, flush with the piers' inside,
    alternate courses begun with a half. The hole at the top centre is notched out of the top
    course: the brick it falls in is cut each side of it and a piece left under it."""
    jamb, y0 = g.door / 2, g.wide - g.thick
    out: list[Brick] = []
    for k in range(1, g.door_courses + 1):
        z = g.floor + (k - 1) * g.wide
        first = None if k % 2 else g.brick / 2
        course = row(DOOR, k, material, "x", -jamb, jamb, y0, z, first=first, on_edge=True)
        if k == g.door_courses:
            e, sill = g.door_hole / 2, z + g.wide - g.door_hole
            course = without(course, (-e, y0, z), (e, g.wide, z + g.wide), "x")
            under = Brick(DOOR, k, material, laid.STRAIGHT, (-e, y0, z), (e, g.wide, sill), True)
            course.append(under)
        out += course
    return out


def setting(g: FastFireGeometry, brick: str, shelf: str) -> list[Brick]:
    """The bag walls and the shelves on them, as Fig. 5-35 draws them: at each side a row of
    bricks on edge as long as the shelves' plan, the first on the floor and each one above on
    the shelves under it, every row carrying a layer of shelves across the kiln.

    The first row is tight. Each row above it has one opening (``bag_gap``), a half brick in
    from the row's end that is away from its side's inlet flue: the figure draws the left
    rows, whose flue is at the front, open toward the back, and p.141 has the bag wall "tight
    along the inlet flue area with more open spacing between bricks away from the flue". The
    right rows are not drawn; their flue is at the back, so they are laid the same turned
    end for end, open toward the front."""
    long, wide, n = g.shelf_long, g.shelf_wide, g.shelves_deep
    name = f"{wide / laid.IN:g} by {long / laid.IN:g} in shelf"
    shape = Shape(name, long, wide, g.shelf_thick)
    front, back = g.shelves_front, g.depth - g.wide - g.shelf_gap
    bat = g.brick / 2
    out: list[Brick] = []
    for k in range(1, g.bag_rows + 1):
        z = g.floor + (k - 1) * g.tier

        def lay(a: float, b: float, near: float, k: int = k, z: float = z) -> list[Brick]:
            return row(BAG, k, brick, "y", a, b, near, z, on_edge=True)

        left, right = -long / 2, long / 2 - g.thick
        if k == 1 or g.bag_gap < laid.HAIR:
            out += lay(front, back, left) + lay(front, back, right)
        else:
            out += lay(front, back - bat - g.bag_gap, left) + lay(back - bat, back, left)
            out += lay(front, front + bat, right) + lay(front + bat + g.bag_gap, back, right)
        for i in range(n):
            y = front + i * (wide + g.shelf_gap)
            low, high = (-long / 2, y, z + g.wide), (long / 2, y + wide, z + g.tier)
            out.append(Brick(SHELF, k, shelf, shape, low, high))
    return out


def bricks(kiln: FastFireKiln) -> list[Brick]:
    """Every brick and shelf of the kiln as laid."""
    g = FastFireGeometry.of(kiln)
    hard, light = kiln.foundation.material.text(), kiln.chamber.material.text()
    return [
        *foundation(g, hard),
        *chimney_base(g, hard),
        *floor(g, kiln.floor.material.text()),
        *walls(g, light),
        *skewbacks(g, light),
        *arch(g, light),
        *door(g, kiln.door.material.text()),
        *setting(g, kiln.bag_wall.material.text(), kiln.shelves.material.text()),
    ]


def chimney(g: FastFireGeometry, material: str) -> list[KilnPart]:
    """The chimney's liners, each a square tube, the first with the exit flue cut through
    its front, which stands against the back wall."""
    half, t, y0 = g.chimney_outside / 2, g.chimney_wall, g.depth
    y1 = y0 + 2 * half
    out: list[KilnPart] = []
    for k in range(g.liners):
        z0, z1 = g.firebox_top + k * g.liner, g.firebox_top + (k + 1) * g.liner
        tube = less(
            box((-half, y0, z0), (half, y1, z1)),
            box((-half + t, y0 + t, z0), (half - t, y1 - t, z1)),
        )
        if k == 0:
            e = g.exit_width / 2
            tube = less(tube, box((-e, y0, g.floor), (e, y0 + t, g.floor + g.exit_height)))
        out.append(KilnPart(f"chimney {k + 1}", CHIMNEY, material, tube))
    return out


def frame(g: FastFireGeometry, section: Angle) -> tuple[Member, ...]:
    """The angle-iron frame, member by member, as Fig. 5-36 sketches it: an upright at each
    of the kiln's four corners, wrapping the corner from the ground to the top of the back
    wall and the piers (the figure's section draws the top bar on the walls' top); a rail
    round the top, lapped outside the uprights with one leg down against them; and a rail
    half way up, the same.

    The sketch draws a bare box, with no door and no chimney in it. Here the back's rails
    are each two lengths, stopping either side of the chimney's liner, which stands against
    the back wall; and no half-way rail crosses the front, where it would cross the door.
    Both are this model's. No rail is drawn at the ground and none is laid. The board the
    sketch letters on a panel is not laid: nothing sizes it."""
    t, half, back = section.thickness, g.half, g.depth
    liner = g.chimney_outside / 2
    out = [
        Member("front left upright", UPRIGHT, section, (-half - t, -t, 0.0), "z", g.top, (1, 1)),
        Member("front right upright", UPRIGHT, section, (half + t, -t, 0.0), "z", g.top, (-1, 1)),
        Member(
            "back left upright", UPRIGHT, section, (-half - t, back + t, 0.0), "z", g.top, (1, -1)
        ),
        Member(
            "back right upright", UPRIGHT, section, (half + t, back + t, 0.0), "z", g.top, (-1, -1)
        ),
    ]
    wide, deep = g.width + 2 * t, back + 2 * t
    for name, role, z, front in (
        ("top", TOP_RAIL, g.top, True),
        ("half-way", RAIL, g.frame_rail, False),
    ):
        if front:
            out.append(
                Member(f"front {name} rail", role, section, (-half - t, -t, z), "x", wide, (-1, -1))
            )
        run = half + t - liner
        for side, x in (("left", -half - t), ("right", liner)):
            heel = (x, back + t, z)
            out.append(Member(f"back {name} rail, {side}", role, section, heel, "x", run, (1, -1)))
        for side, sign in (("left", -1), ("right", 1)):
            heel = (sign * (half + t), -t, z)
            out.append(Member(f"{side} {name} rail", role, section, heel, "y", deep, (sign, -1)))
    return tuple(out)


FastFireSolid = Solid[FastFireGeometry]
"""Parts' kinds: firebox, chimney-base, floor, wall, skewback, arch, door, bag-wall, shelf
(each part one brick or one shelf), chimney (each part one flue liner) and steel (each part
one length of the frame's angle)."""


def build(kiln: FastFireKiln) -> FastFireSolid:
    g = FastFireGeometry.of(kiln)
    liners = chimney(g, kiln.chimney.material.text())
    steel = [
        KilnPart(m.name, STEEL, ANGLE_IRON, m.solid)
        for m in frame(g, angle(kiln.frame.angle.text()))
    ]
    return Solid(g, (*laid.parts(bricks(kiln)), *liners, *steel))
