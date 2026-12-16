"""A groundhog kiln: one low vault on the ground, a firebox at its front and a chimney across
its back, fired with wood.

The model, its geometry and its solid, after David Meaders's kiln as Olsen draws it (The Kiln
Book, 4th ed., p.115, Fig. 4-105) and the type as he describes it (pp.111-112). The ledger is
docs/modeling/meaders-groundhog-figures.md.

**The vault** is one sprung arch the kiln's whole length, springing at the ware floor's level:
a half-circle where its crown is half its span. It runs over the firebox, the ware floor and
both end walls. Over its ring a second course of the same brick may be laid (``over``): the
solid and the heat model take the two as one thickness, the arch's own check the ring alone.

**The firebox** is the front of the kiln under the same vault. Its floor is a step lower than
the ware floor, so under the vault's springing it has a low wall each side. The wood burns on
its floor: there is no grate and no ash pit. The side walls run the kiln's whole length at that
depth, as the vault's footing.

**The riser** is the wall across the kiln at the step, its top the ware floor's front edge.
Nothing passes through it: the flame goes over it. Behind it the ware floor lies on fill.

**The front wall** closes the vault's front end, standing on the firebox floor's level. In it
are the door, bricked up for a firing, and along its foot the inlet flues that bring the air
in at the firebox floor. Some of the inlets are in the door's bricking; the rest stand in the
fixed wall, the same number each side of the door.

**The back wall** closes the vault's back end. The exit flues stand along its foot on the
ware floor, each at its own place, and open into the chimney behind it.

**The chimney** is a flue as wide as the chamber and a few inches front to back, standing
behind the back wall from the ware floor's level. Its front wall is the kiln's back wall and,
above the vault, a wall of its own standing on the vault's end.

The frame of reference: x runs across the width (the kiln's right, seen from the front, is
+x), y from the front wall's inside (0) to the back, z up from the ware floor's top. Lengths
here are metres.

**The bank** is the stone heaped against the kiln's two sides, from the ground to a little
over the vault's feet: a buttress. It is in the solid as two whole prisms, not stone by stone.

Not modelled: earth or rock work over the vault, the roof over the kiln, a damper, and
mortar joints. What holds the vault's thrust is not worked: the bank is drawn, not checked.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd

from kilndesigner.resolved import laid
from kilndesigner.resolved.model import Load, Rating, Resolved, Site, Strict, Value
from kilndesigner.resolved.solid import (
    Curve,
    KilnPart,
    Solid,
    barrel,
    box,
    common,
    less,
    plus,
    under_arch,
)

FILL = "earth fill"  # behind the riser, under the ware floor; the library holds no soil as brick
EVEN = "even"


class HogChamber(Strict):
    width: Value  # inside, across the ware floor
    length: Value  # the ware floor, from the riser's face to the back wall
    crown: Value  # the ware floor to the vault's inside at its crown
    vault: Value  # the vault's ring, radially: the arch itself
    over: Value  # a course of the same brick laid over the ring, radially (none: 0)
    material: Value


class HogFirebox(Strict):
    length: Value  # the front wall's inside to the riser's face
    step: Value  # the ware floor above the firebox floor
    riser: Value  # the riser wall, front to back
    wall: Value  # the side walls under the vault's springing


class HogEnds(Strict):
    """The front wall and the back wall, under the vault's two ends."""

    thickness: Value
    material: Value


class HogDoor(Strict):
    width: Value
    height: Value  # above the firebox floor, which is its sill
    left: Value  # its middle, left of the kiln's centre line


class HogInlets(Strict):
    """The air's way in: openings along the front wall's foot, on the firebox floor."""

    count: Value  # in all
    in_door: Value  # of them, in the door's bricking
    width: Value
    height: Value
    spacing: Value  # how they are set along the wall: "even"


class HogExits(Strict):
    """The exit flues along the back wall's foot, on the ware floor."""

    width: Value
    height: Value
    places: list[Value]  # each one's middle from the kiln's centre line, to its right (+)


class HogChimney(Strict):
    depth: Value  # inside, front to back; it is as wide inside as the chamber
    height: Value  # its top above the ware floor
    wall: Value
    material: Value


class HogFloor(Strict):
    """The firebox floor and the ware floor: one layer of brick on the ground or on fill."""

    thickness: Value
    material: Value
    # The age at which the ground's response to the hot floor is taken (hours)
    ground_hours: Value


class HogSetting(Strict):
    """The ware on the ware floor: round pieces standing in rows, not a block. The gas goes
    between them as well as beside and over them. ``width`` and ``depth`` are the floor the
    rows take up. The ware is set up to the vault (the owner, 2026-12-08: "stack closer to the
    crown and ceiling"): each piece stands as tall as leaves ``under`` between its top's outer
    corner and the vault, so the middle pieces are tall and the outer ones short."""

    width: Value
    depth: Value
    under: Value  # the room kept between a piece's top and the vault, along the vault's radius
    piece: Value  # each piece's width: it is round, and stands as tall as that room lets it
    across: Value  # how many stand side by side in a row
    along: Value  # how many rows, front to back


class HogBank(Strict):
    """The rubble stone banked against the kiln's two sides from the ground up: what
    buttresses the vault's feet (Olsen pp.111-112; Fig. 4-107). In the solid and the drawing;
    the heat model leaves it out."""

    height: Value  # its top above the vault's foot, which is the ware floor's level
    width: Value  # out from the side wall's face; 0: no bank
    material: Value


class WoodFire(Strict):
    """The wood, and how the stoker fires: the air ratio is the stoker's, not the kiln's."""

    moisture: Value  # the wood's water, wet basis, as a share
    heating_value: Value  # net, of the oven-dry wood
    air_ratio: Value  # held while the fire is kept clear
    reducing_ratio: Value  # held from ``reduce_from`` up
    reduce_from: Value  # the chamber's temperature at which the stoker starts to reduce
    climb: Value  # the rate of climb held where the kiln could go faster


class HogShell(Strict):
    brick_emissivity: Value


class GroundhogKiln(Resolved):
    kind: Literal["groundhog"]
    chamber: HogChamber
    firebox: HogFirebox
    ends: HogEnds
    door: HogDoor
    inlets: HogInlets
    exits: HogExits
    chimney: HogChimney
    floor: HogFloor
    bank: HogBank
    setting: HogSetting
    fire: WoodFire
    shell: HogShell
    load: Load
    site: Site
    rating: Rating


@dataclass(frozen=True)
class HogGeometry:
    """The kiln's sizes, all worked from the model's values (m)."""

    width: float
    length: float
    crown: float
    ring: float  # the arch itself
    vault: float  # the ring and the course laid over it: the vault's whole thickness
    firebox: float
    step: float
    riser: float
    pit_wall: float
    end: float
    door_width: float
    door_height: float
    door_left: float
    inlets: int
    inlets_in_door: int
    inlet_width: float
    inlet_height: float
    exit_width: float
    exit_height: float
    exit_places: tuple[float, ...]
    chimney_depth: float
    chimney_height: float
    chimney_wall: float
    floor: float
    bank_height: float
    bank_width: float
    setting_width: float
    setting_depth: float
    setting_under: float
    setting_piece: float
    setting_across: int
    setting_along: int

    @staticmethod
    def of(kiln: GroundhogKiln) -> HogGeometry:
        c, f = kiln.chamber, kiln.firebox
        if kiln.inlets.spacing.text() != EVEN:
            raise ValueError(
                f"inlets.spacing {kiln.inlets.spacing.text()!r}: the inlets are set {EVEN!r}, "
                "the door's at its jambs and the wall's evenly each side of it"
            )
        g = HogGeometry(
            width=c.width.metres(),
            length=c.length.metres(),
            crown=c.crown.metres(),
            ring=c.vault.metres(),
            vault=c.vault.metres() + c.over.metres(),
            firebox=f.length.metres(),
            step=f.step.metres(),
            riser=f.riser.metres(),
            pit_wall=f.wall.metres(),
            end=kiln.ends.thickness.metres(),
            door_width=kiln.door.width.metres(),
            door_height=kiln.door.height.metres(),
            door_left=kiln.door.left.metres(),
            inlets=kiln.inlets.count.count(),
            inlets_in_door=kiln.inlets.in_door.count(),
            inlet_width=kiln.inlets.width.metres(),
            inlet_height=kiln.inlets.height.metres(),
            exit_width=kiln.exits.width.metres(),
            exit_height=kiln.exits.height.metres(),
            exit_places=tuple(p.metres() for p in kiln.exits.places),
            chimney_depth=kiln.chimney.depth.metres(),
            chimney_height=kiln.chimney.height.metres(),
            chimney_wall=kiln.chimney.wall.metres(),
            floor=kiln.floor.thickness.metres(),
            bank_height=kiln.bank.height.metres(),
            bank_width=kiln.bank.width.metres(),
            setting_width=kiln.setting.width.metres(),
            setting_depth=kiln.setting.depth.metres(),
            setting_under=kiln.setting.under.metres(),
            setting_piece=kiln.setting.piece.metres(),
            setting_across=kiln.setting.across.count(),
            setting_along=kiln.setting.along.count(),
        )
        g.refuse()
        return g

    def refuse(self) -> None:
        """Say why, rather than build a kiln that can't stand, be loaded or draw."""
        if not 0 < self.crown <= self.width / 2 + 1e-9:
            raise ValueError("a sprung arch rises more than nothing and no more than half its span")
        if self.ring <= 0 or self.vault < self.ring or self.pit_wall < self.vault - 1e-9:
            raise ValueError(
                "the vault's foot must stand on the wall under it: a side wall at least as "
                "thick as the vault's ring and the course laid over it"
            )
        if min(self.step, self.firebox, self.length, self.riser, self.end, self.floor) <= 0:
            raise ValueError(
                "a groundhog has a firebox a step below its ware floor, a riser between them, "
                "two end walls and a floor: each more than nothing"
            )
        if self.riser >= self.length:
            raise ValueError("the riser leaves no ware floor behind it")
        low, high = self.door_edges
        if low < -self.half or high > self.half or self.door_width <= 0:
            raise ValueError("the door must stand in the front wall, between the vault's feet")
        if self.door_height > self.headroom(max(abs(low), abs(high))):
            raise ValueError("the door's head must stand under the vault")
        fixed = self.inlets - self.inlets_in_door
        if self.inlets < 1 or not 0 <= self.inlets_in_door <= self.inlets or fixed % 2:
            raise ValueError(
                "the inlets: at least one, those in the door no more than all, and the rest "
                "the same number each side of the door"
            )
        if self.inlets_in_door * self.inlet_width > self.door_width:
            raise ValueError("the door's inlets are wider than the door")
        beside = min(low + self.half, self.half - high)
        if fixed and fixed / 2 * self.inlet_width >= beside:
            raise ValueError("the inlets don't fit the front wall beside the door")
        if self.inlet_height > min(self.step, self.door_height):
            raise ValueError(
                "an inlet stands no higher than the firebox's low wall, nor than the door it is in"
            )
        places = sorted(self.exit_places)
        if not places:
            raise ValueError("a kiln with no exit flue can't draw")
        if any(b - a < self.exit_width for a, b in itertools.pairwise(places)):
            raise ValueError("two exit flues stand in one place")
        outer = max(abs(places[0]), abs(places[-1])) + self.exit_width / 2
        if outer > self.half or self.exit_height > self.curve.inside(outer):
            raise ValueError("an exit flue must stand in the back wall, under the vault")
        if self.chimney_depth <= 0 or self.chimney_wall <= 0:
            raise ValueError("the chimney's flue and its walls are each more than nothing")
        if self.chimney_height <= self.top:
            raise ValueError("the chimney must stand above the vault")
        if min(self.bank_height, self.bank_width) < 0 or self.bank_height >= self.top:
            raise ValueError(
                "the stone is banked against the kiln's sides: no less than nothing out from "
                "the wall, and its top below the vault's crown"
            )
        if self.setting_width >= self.width or self.setting_depth > self.length - self.riser:
            raise ValueError("the setting must stand on the ware floor, between the vault's feet")
        if (
            self.setting_piece <= 0
            or min(self.setting_across, self.setting_along) < 1
            or self.setting_across * self.setting_piece > self.setting_width + 1e-9
            or self.setting_along * self.setting_piece > self.setting_depth + 1e-9
        ):
            raise ValueError(
                "the setting's pieces: at least one across and one row, and no more of them "
                "than stand side by side in the setting's width and its depth"
            )
        if self.setting_under <= 0 or min(self.setting_heights) < 1e-6:
            raise ValueError(
                "the setting's pieces stand under the vault with room over them: more than "
                "nothing, and not so much that the outer pieces have no height left"
            )

    # --- the outline ---------------------------------------------------------------------------

    @property
    def half(self) -> float:
        return self.width / 2

    @property
    def curve(self) -> Curve:
        """The vault's inside: it springs at the ware floor's level."""
        return Curve(self.width, 0.0, self.crown)

    def headroom(self, x: float) -> float:
        """The vault's inside over the firebox floor, a distance x from the centre line."""
        return self.step + self.curve.inside(x)

    @property
    def front(self) -> float:
        """y of the front wall's outside."""
        return -self.end

    @property
    def back_inside(self) -> float:
        """y of the back wall's inside: the ware floor's far end."""
        return self.firebox + self.length

    @property
    def back(self) -> float:
        """y of the back wall's outside: the chimney flue's front."""
        return self.back_inside + self.end

    @property
    def flue_back(self) -> float:
        """y of the chimney flue's back."""
        return self.back + self.chimney_depth

    @property
    def pit(self) -> float:
        """z of the firebox floor's top."""
        return -self.step

    @property
    def bottom(self) -> float:
        """z of the firebox floor's underside: the ground the kiln is built on."""
        return -(self.step + self.floor)

    @property
    def top(self) -> float:
        """z of the vault's outside at its crown."""
        return self.crown + self.vault

    @property
    def outside_width(self) -> float:
        """Across the kiln over its side walls."""
        return self.width + 2 * self.pit_wall

    @property
    def overall_width(self) -> float:
        """Across everything: the side walls and the stone banked against them, or the
        chimney where its walls reach further."""
        return self.width + 2 * max(self.pit_wall + self.bank_width, self.chimney_wall)

    @property
    def overall_depth(self) -> float:
        """The front wall's outside to the chimney's back."""
        return self.flue_back + self.chimney_wall - self.front

    @property
    def overall_height(self) -> float:
        """The ground to the chimney's top."""
        return self.chimney_height - self.bottom

    # --- the spaces and the openings -------------------------------------------------------------

    @property
    def section_area(self) -> float:
        """The cross-section over the ware floor: under the vault."""
        return self.curve.segment_area

    @property
    def firebox_section(self) -> float:
        """The cross-section over the firebox floor: the vault's and the step's below it."""
        return self.section_area + self.width * self.step

    @property
    def arch_length(self) -> float:
        """The vault's inside, springing to springing along the curve."""
        return 2 * self.curve.radius * self.curve.half_angle

    @property
    def chamber_volume(self) -> float:
        """The space over the ware floor, the riser's top counted with it."""
        return self.section_area * self.length

    @property
    def firebox_volume(self) -> float:
        return self.firebox_section * self.firebox

    @property
    def setting_pieces(self) -> int:
        return self.setting_across * self.setting_along

    @property
    def setting_heights(self) -> tuple[float, ...]:
        """How tall each piece of a row stands, left to right (m): its top's outer corner the
        setting's ``under`` inside the vault, measured along the vault's radius. Nothing where
        that room reaches down to the floor (the geometry refuses it)."""
        c, d = self.curve, self.setting_piece
        reach = c.radius - self.setting_under
        row = self.setting_places[: self.setting_across]
        return tuple(
            max(c.centre + math.sqrt(max(reach**2 - (abs(x) + d / 2) ** 2, 0.0)), 0.0)
            for x, _ in row
        )

    @property
    def setting_height(self) -> float:
        """The tallest piece's (m)."""
        return max(self.setting_heights)

    @property
    def setting_volume(self) -> float:
        """The space the pieces themselves take, each a closed round body (m³)."""
        across = sum(self.setting_heights)
        return self.setting_along * math.pi * self.setting_piece**2 / 4 * across

    @property
    def setting_open(self) -> float:
        """The share of the setting's own space, its rows' width and depth to its tallest
        piece's top, that is open to the gas between and over the pieces."""
        return 1 - self.setting_volume / (
            self.setting_width * self.setting_depth * self.setting_height
        )

    @property
    def setting_faces(self) -> float:
        """What the pieces show the gas: each one's side and its top (m²)."""
        d = self.setting_piece
        return self.setting_along * sum(math.pi * d * (h + d / 4) for h in self.setting_heights)

    @property
    def setting_gaps(self) -> tuple[float, float]:
        """The room between two pieces side by side, and between two rows (m): the pieces
        spread evenly over the setting's width and its depth, the outer ones at its edges.
        One alone stands in the middle, with no gap to give."""

        def gap(room: float, count: int) -> float:
            return (room - count * self.setting_piece) / (count - 1) if count > 1 else 0.0

        return (
            gap(self.setting_width, self.setting_across),
            gap(self.setting_depth, self.setting_along),
        )

    @property
    def setting_places(self) -> tuple[tuple[float, float], ...]:
        """Each piece's middle, x from the centre line and y from the front wall's inside,
        row by row from the front."""

        def middles(start: float, room: float, count: int, gap: float) -> list[float]:
            d = self.setting_piece
            if count == 1:
                return [start + room / 2]
            return [start + d / 2 + i * (d + gap) for i in range(count)]

        side, between = self.setting_gaps
        xs = middles(-self.setting_width / 2, self.setting_width, self.setting_across, side)
        ys = middles(self.setting_front, self.setting_depth, self.setting_along, between)
        return tuple((x, y) for y in ys for x in xs)

    @property
    def inlet_area(self) -> float:
        """All the inlets together (m²)."""
        return self.inlets * self.inlet_width * self.inlet_height

    @property
    def exit_area(self) -> float:
        """All the exit flues together (m²)."""
        return len(self.exit_places) * self.exit_width * self.exit_height

    @property
    def chimney_area(self) -> float:
        """The chimney's flue (m²): the chamber's width by its depth."""
        return self.width * self.chimney_depth

    @property
    def firebox_floor_area(self) -> float:
        """What the wood burns on: Olsen sets it against the chimney's section as a grate."""
        return self.width * self.firebox

    @property
    def door_edges(self) -> tuple[float, float]:
        """x of the door's two jambs, left then right."""
        middle = -self.door_left
        return middle - self.door_width / 2, middle + self.door_width / 2

    @property
    def door_top(self) -> float:
        """z of the door's head."""
        return self.pit + self.door_height

    @property
    def door_inlets(self) -> tuple[float, ...]:
        """x of the middle of each inlet in the door: one alone in its middle, two at its
        jambs, more evenly between those."""
        low, high = self.door_edges
        n, w = self.inlets_in_door, self.inlet_width
        if n == 0:
            return ()
        if n == 1:
            return ((low + high) / 2,)
        first, last = low + w / 2, high - w / 2
        return tuple(first + i * (last - first) / (n - 1) for i in range(n))

    @property
    def wall_inlets(self) -> tuple[float, ...]:
        """x of the middle of each inlet in the fixed wall: the same number each side of the
        door, set evenly between its jamb and the vault's foot."""
        low, high = self.door_edges
        n, w = (self.inlets - self.inlets_in_door) // 2, self.inlet_width
        out: list[float] = []
        for start, room in ((-self.half, low + self.half), (high, self.half - high)):
            gap = (room - n * w) / (n + 1)
            out += [start + gap + w / 2 + i * (gap + w) for i in range(n)]
        return tuple(out)

    @property
    def setting_front(self) -> float:
        """y of the setting's front: it stands midway on the ware floor behind the riser."""
        room = self.length - self.riser - self.setting_depth
        return self.firebox + self.riser + room / 2

    @property
    def clearance(self) -> tuple[float, float]:
        """The gas's way through and past one row of the setting: the chamber's section less
        the row's pieces, its area (m²) and its wetted edge (m): the vault's inside, the
        floor between and beside the pieces, and each piece's two sides and its top."""
        across, d = self.setting_across, self.setting_piece
        tall = sum(self.setting_heights)
        area = self.section_area - d * tall
        edge = self.arch_length + self.width - across * d + 2 * tall + across * d
        return area, edge


HogSolid = Solid[HogGeometry]
"""Parts' kinds: arch (the vault), wall (the side walls and the riser), front (the two end
walls), door, floor, fill, bank (the stone at the sides), chimney."""


def _opening(x: float, wide: float, y0: float, y1: float, z0: float, z1: float) -> bd.Part:
    """A square opening through an end wall, a little longer than the wall is thick."""
    return box((x - wide / 2, y0 - 0.1, z0), (x + wide / 2, y1 + 0.1, z1))


def _vault(g: HogGeometry) -> bd.Part:
    """The vault's ring from the front wall's outside to the back wall's, its feet cut level
    at the ware floor's height."""
    c = g.curve
    ring = less(barrel(c, g.vault, g.front, g.back), barrel(c, 0.0, g.front - 1.0, g.back + 1.0))
    reach = c.radius + g.vault + 1.0
    return common(ring, box((-reach, g.front - 1.0, 0.0), (reach, g.back + 1.0, g.top + 1.0)))


def _end_wall(g: HogGeometry, y0: float, y1: float) -> bd.Part:
    """An end wall whole: what fills the vault's end and the step's depth under it."""
    under = under_arch(g.curve, g.half, g.top, y0, y1)
    return plus(under, box((-g.half, y0, g.bottom), (g.half, y1, 0.0)))


def _front(g: HogGeometry, ends: str) -> tuple[list[KilnPart], list[KilnPart]]:
    """The front wall and bricked door laid course by course, with door opening and inlets."""
    low, high = g.door_edges
    door_cut = box((low, g.front - 0.1, g.pit), (high, 0.1, g.door_top))
    wall_cutters = [
        door_cut,
        *(
            _opening(x, g.inlet_width, g.front, 0.0, g.pit, g.pit + g.inlet_height)
            for x in g.wall_inlets
        ),
    ]
    wall = laid.coursed_wall_parts(
        "front wall",
        "front",
        ends,
        (-g.half, g.front, g.bottom),
        (g.half, 0.0, g.crown),
        "x",
        cutters=wall_cutters,
        mask=_end_wall(g, g.front, 0.0),
    )
    door_cutters = [
        _opening(x, g.inlet_width, g.front, 0.0, g.pit, g.pit + g.inlet_height)
        for x in g.door_inlets
    ]
    door = laid.coursed_wall_parts(
        "door",
        "door",
        ends,
        (low, g.front, g.pit),
        (high, 0.0, g.door_top),
        "x",
        cutters=door_cutters,
    )
    return wall, door


def _back(g: HogGeometry, ends: str) -> list[KilnPart]:
    """The back wall laid course by course with the exit flues along its foot."""
    exits = [
        _opening(x, g.exit_width, g.back_inside, g.back, 0.0, g.exit_height) for x in g.exit_places
    ]
    return laid.coursed_wall_parts(
        "back wall",
        "front",
        ends,
        (-g.half, g.back_inside, g.bottom),
        (g.half, g.back, g.crown),
        "x",
        cutters=exits,
        mask=_end_wall(g, g.back_inside, g.back),
    )


def _chimney(g: HogGeometry, material: str) -> list[KilnPart]:
    """The chimney's walls laid course by course: sides, back, and arch-hugging front wall."""
    out = g.half + g.chimney_wall
    high = g.chimney_height
    y_back = g.flue_back + g.chimney_wall
    arch_cut = barrel(g.curve, g.vault, g.back - g.chimney_wall - 0.1, g.back + 0.1)
    return [
        *laid.coursed_wall_parts(
            "chimney left",
            "chimney",
            material,
            (-out, g.back, 0.0),
            (-g.half, y_back, high),
            "y",
        ),
        *laid.coursed_wall_parts(
            "chimney right",
            "chimney",
            material,
            (g.half, g.back, 0.0),
            (out, y_back, high),
            "y",
        ),
        *laid.coursed_wall_parts(
            "chimney back",
            "chimney",
            material,
            (-g.half, g.flue_back, 0.0),
            (g.half, y_back, high),
            "x",
        ),
        *laid.coursed_wall_parts(
            "chimney front",
            "chimney",
            material,
            (-out, g.back - g.chimney_wall, 0.0),
            (out, g.back, high),
            "x",
            cutters=[arch_cut],
        ),
    ]


def _bank(g: HogGeometry, side: int) -> bd.Part:
    """The stone banked against one side: beside the wall from the ground to the bank's top,
    and over the wall's top in to the vault's outside. It stops short of the chimney's own
    front wall, which stands on the vault's end."""
    wall, y1 = g.half + g.pit_wall, g.back - g.chimney_wall
    x0, x1 = sorted((side * wall, side * (wall + g.bank_width)))
    heap = box((x0, g.front, g.bottom), (x1, y1, g.bank_height))
    if g.bank_height > 0:
        xa, xb = sorted((0.0, side * wall))
        above = box((xa, g.front, 0.0), (xb, y1, g.bank_height))
        heap = plus(heap, less(above, barrel(g.curve, g.vault, g.front - 1.0, g.back + 1.0)))
    return heap


def build(kiln: GroundhogKiln) -> HogSolid:
    """The kiln's solid, part by part."""
    g = HogGeometry.of(kiln)
    brick, ends = kiln.chamber.material.text(), kiln.ends.material.text()
    floor = kiln.floor.material.text()
    behind = g.firebox + g.riser
    front, door = _front(g, ends)
    parts: list[KilnPart] = [
        KilnPart(
            "firebox floor",
            "floor",
            floor,
            box((-g.half, 0.0, g.bottom), (g.half, g.firebox, g.pit)),
        ),
        KilnPart(
            "ware floor",
            "floor",
            floor,
            box((-g.half, behind, -g.floor), (g.half, g.back_inside, 0.0)),
        ),
        KilnPart(
            "fill",
            "fill",
            FILL,
            box((-g.half, behind, g.bottom), (g.half, g.back_inside, -g.floor)),
        ),
        *laid.coursed_wall_parts(
            "riser",
            "wall",
            brick,
            (-g.half, g.firebox, g.bottom),
            (g.half, behind, 0.0),
            "x",
        ),
    ]
    for side, name in ((-1, "left"), (1, "right")):
        x0, x1 = sorted((side * g.half, side * (g.half + g.pit_wall)))
        parts += laid.coursed_wall_parts(
            f"{name} wall",
            "wall",
            brick,
            (x0, g.front, g.bottom),
            (x1, g.back, 0.0),
            "y",
        )
        if g.bank_width > 0:
            stone = kiln.bank.material.text()
            parts.append(KilnPart(f"{name} bank", "bank", stone, _bank(g, side)))
    sweep = math.acos(max(-1.0, min(1.0, -g.curve.centre / (g.curve.radius + g.vault))))
    parts += [
        *front,
        *_back(g, ends),
        *door,
        *laid.radial_arch_parts(
            "vault",
            "arch",
            brick,
            _vault(g),
            g.curve.centre,
            sweep,
            g.curve.radius + g.vault,
            g.front,
            g.back,
        ),
        *_chimney(g, kiln.chimney.material.text()),
    ]
    return Solid(g, tuple(parts))
