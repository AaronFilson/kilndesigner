"""A kiln as built: named solid parts, whatever the kind of kiln.

Lengths in the models are metres; the solids are built in millimetres, as CAD files are.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property

import build123d as bd

MM = 1000.0  # millimetres in a metre


@dataclass(frozen=True)
class KilnPart:
    """One piece of the kiln as built: a brick, a slab, a wall."""

    name: str
    kind: str  # what it is drawn and counted as
    material: str
    solid: bd.Part


@dataclass(frozen=True)
class Solid[G]:
    """A kiln's parts with the geometry they were built from."""

    geometry: G
    parts: tuple[KilnPart, ...]

    @cached_property
    def compound(self) -> bd.Compound:
        return bd.Compound(children=[p.solid for p in self.parts], label="kiln")

    def volume(self, kind: str | None = None) -> float:
        """The solid volume of the parts of a kind, or of all (m³)."""
        return sum(p.solid.volume for p in self.parts if kind in (None, p.kind)) / MM**3

    def count(self, *kinds: str) -> int:
        return sum(1 for p in self.parts if p.kind in kinds)


def prism(points: list[tuple[float, float]], z: float, height: float) -> bd.Part:
    """A plan polygon (m) raised from ``z`` by ``height``, as a solid in mm."""
    face = bd.make_face(bd.Polyline(*[(x * MM, y * MM) for x, y in points], close=True))
    return bd.Pos(0, 0, z * MM) * bd.extrude(face, amount=height * MM)


def box(low: tuple[float, float, float], high: tuple[float, float, float]) -> bd.Part:
    """A block between two corners (m), as a solid in mm."""
    (x0, y0, z0), (x1, y1, _) = low, high
    return prism([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, high[2] - z0)


def less(solid: bd.Part, cutter: bd.Part) -> bd.Part:
    out = solid - cutter
    assert isinstance(out, bd.Part)
    return out
