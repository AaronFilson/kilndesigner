"""The two Olsen updrafts as one: what the heat, the gas path and the report take from either.

The car kiln (``updraft_car``) and the patent's frame (``updraft_box``) share their box, their
arch, their ports and their flues (``updraft``), so one account of the heat, the draft and the
checks serves both. This is where that account asks which kiln it has.
"""

from __future__ import annotations

from kilndesigner.resolved.steel import Steel
from kilndesigner.resolved.updraft_box import BoxGeometry, BoxSolid, UpdraftBoxKiln
from kilndesigner.resolved.updraft_box import steel as box_steel
from kilndesigner.resolved.updraft_car import CarGeometry, CarSolid, UpdraftCarKiln, frame_members

type UpdraftKiln = UpdraftCarKiln | UpdraftBoxKiln
type Geometry = CarGeometry | BoxGeometry
type UpdraftSolid = CarSolid | BoxSolid


def geometry(kiln: UpdraftKiln) -> Geometry:
    """An Olsen updraft's geometry, whichever front it has."""
    if isinstance(kiln, UpdraftBoxKiln):
        return BoxGeometry.of(kiln)
    return CarGeometry.of(kiln)


def all_steel(g: Geometry) -> tuple[Steel, ...]:
    """All the angle in an Olsen updraft's solid."""
    if isinstance(g, BoxGeometry):
        return box_steel(g)
    return frame_members(g)
