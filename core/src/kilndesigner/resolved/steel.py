"""Steel in a resolved kiln: rolled angle as named members, each a solid with a weight.

A kiln's frame is angle iron: posts up the corners, ties between them, an angle behind each
skewback, an angle round the floor. A member here is one straight length of equal-leg angle laid
along one of the kiln's axes; a diagonal is one laid aslant on a door's face, as its brace. A
section's size and weight are the AISC Shapes Database's (v16.0), as read in
docs/research/kiln-hardware.md §4.7.1.

Not worked here: whether a member is strong enough. The frame's forces (the arch's thrust, the
brick's growth against the steel, the door's weight on its post) are not yet carried from the
kiln's model to its steel, so a frame is checked only against the sizes its source prints.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import build123d as bd

from kilndesigner.resolved.solid import MM, box

IN = 0.0254
LB_PER_FT = 0.45359237 / 0.3048  # kg/m
REFERENCE = "AISC Shapes Database v16.0 (docs/research/kiln-hardware.md §4.7.1)"
# Equal-leg angles: the leg and the thickness (in) and the weight (lb/ft)
_ANGLES: dict[str, tuple[float, float, float]] = {
    "L2x2x3/16": (2.0, 0.1875, 2.44),
    "L2x2x1/4": (2.0, 0.25, 3.19),
    "L2x2x3/8": (2.0, 0.375, 4.70),
    "L2-1/2x2-1/2x1/4": (2.5, 0.25, 4.10),
    "L3x3x3/16": (3.0, 0.1875, 3.71),
    "L3x3x1/4": (3.0, 0.25, 4.90),
    "L3x3x5/16": (3.0, 0.3125, 6.10),
    "L3x3x3/8": (3.0, 0.375, 7.20),
    "L4x4x1/4": (4.0, 0.25, 6.60),
    "L4x4x5/16": (4.0, 0.3125, 8.20),
    "L4x4x3/8": (4.0, 0.375, 9.80),
}

type Axis = Literal["x", "y", "z"]
# The two axes a member's legs lie along, in the order its heel's signs are given
_ACROSS: dict[Axis, tuple[int, int]] = {"x": (1, 2), "y": (0, 2), "z": (0, 1)}
_ALONG: dict[Axis, int] = {"x": 0, "y": 1, "z": 2}


@dataclass(frozen=True)
class Angle:
    """An equal-leg angle's section (m, kg/m)."""

    name: str
    leg: float
    thickness: float
    weight: float

    def at_least(self, other: Angle) -> bool:
        """No smaller than another: its leg and its thickness both."""
        return self.leg >= other.leg - 1e-9 and self.thickness >= other.thickness - 1e-9


def angle(name: str) -> Angle:
    """A rolled angle by its name, as 'L3x3x1/4'."""
    size = _ANGLES.get(name)
    if size is None:
        raise ValueError(f"no angle {name!r}; the sections held are: {', '.join(_ANGLES)}")
    leg, thickness, weight = size
    return Angle(name, leg * IN, thickness * IN, weight * LB_PER_FT)


@dataclass(frozen=True)
class Member:
    """One length of angle along an axis. ``heel`` is the corner where the legs' outside faces
    meet, at the member's start; ``legs`` says which way each leg runs from it, along the two
    other axes in x, y, z order (+1 or −1). Each leg's thickness lies toward the other leg."""

    name: str
    role: str  # what it does in the frame: its members are sized and counted together
    section: Angle
    heel: tuple[float, float, float]
    axis: Axis
    length: float
    legs: tuple[int, int]

    @property
    def weight(self) -> float:
        """kg"""
        return self.section.weight * self.length

    def _block(self, reach: tuple[float, float]) -> bd.Part:
        """A block from the heel: so far along each of the two leg axes, the member's length
        along its own."""
        low, high = list(self.heel), list(self.heel)
        high[_ALONG[self.axis]] += self.length
        for index, sign, far in zip(_ACROSS[self.axis], self.legs, reach, strict=True):
            ends = sorted((self.heel[index], self.heel[index] + sign * far))
            low[index], high[index] = ends
        return box((low[0], low[1], low[2]), (high[0], high[1], high[2]))

    @property
    def solid(self) -> bd.Part:
        leg, t = self.section.leg, self.section.thickness
        # One leg whole; the other from where the first one's thickness ends
        first = self._block((leg, t))
        second = bd.Pos(*self._offset(t)) * self._stub(leg - t, t)
        out = first + second
        assert isinstance(out, bd.Part)
        return out

    def _offset(self, t: float) -> tuple[float, float, float]:
        """The second leg starts the first leg's thickness along its own axis (mm)."""
        shift = [0.0, 0.0, 0.0]
        shift[_ACROSS[self.axis][1]] = self.legs[1] * t * MM
        return shift[0], shift[1], shift[2]

    def _stub(self, far: float, t: float) -> bd.Part:
        return self._block((t, far))


@dataclass(frozen=True)
class Diagonal:
    """One length of angle laid aslant on a flat face square to y: a door's brace. ``start``
    and ``end`` are the ends of its centre line on the face, as (x, z); one leg lies flat on
    the face at ``y``, centred on that line, and the other stands off it along y toward
    ``off`` (+1 or −1), down one edge. The solid is cut off by the box ``within``, the
    rectangle the brace is welded into, so its ends are mitred to what it meets. Its length,
    and so its weight, are the centre line's."""

    name: str
    role: str
    section: Angle
    start: tuple[float, float]
    end: tuple[float, float]
    y: float
    off: int
    within: tuple[tuple[float, float], tuple[float, float]]  # (x, z) low and high

    @property
    def length(self) -> float:
        return math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1])

    @property
    def weight(self) -> float:
        """kg"""
        return self.section.weight * self.length

    @property
    def solid(self) -> bd.Part:
        leg, t = self.section.leg, self.section.thickness
        dx, dz = self.end[0] - self.start[0], self.end[1] - self.start[1]
        # Drawn along its own length with the face as the ground, a little over-long, then
        # turned onto the face: the brace's width lies in the face, its standing leg off it
        reach = self.length + 2 * leg
        flat = box((-leg, -leg / 2, 0.0), (reach - leg, leg / 2, t))
        standing = box((-leg, -leg / 2, t), (reach - leg, -leg / 2 + t, leg))
        along = bd.Vector(dx, 0.0, dz).normalized()
        plane = bd.Plane(
            origin=(self.start[0] * MM, self.y * MM, self.start[1] * MM),
            x_dir=(along.X, along.Y, along.Z),
            z_dir=(0.0, float(self.off), 0.0),
        )
        (x0, z0), (x1, z1) = self.within
        y0, y1 = sorted((self.y, self.y + self.off * leg))
        out = (plane.location * (flat + standing)) & box((x0, y0, z0), (x1, y1, z1))
        assert isinstance(out, bd.Part)
        return out


type Steel = Member | Diagonal


def weight(members: tuple[Steel, ...]) -> float:
    """kg of steel in a set of members."""
    return sum(m.weight for m in members)
