"""Decoupled constants and geometry helpers for v2 heat without v1 heat/model imports."""

from __future__ import annotations

from typing import Any

from kilndesigner.units import si

# NEC 210.20(A) continuous loads at 125%, as applied by L&L; electric-and-thermal.md §3 [S25]
CONTINUOUS_FRACTION = 0.8
CONTINUOUS_SOURCE = (
    "NEC 210.20(A) continuous loads at 125%, as applied by L&L; electric-and-thermal.md §3 [S25]"
)


def kiln_top_in(kiln: Any) -> float:
    """The outside top of the kiln above the chamber floor (in): the crown of its roof, outside.

    An open top's is the top of its walls. Matches ``kilndesigner.gas.kiln_top_in`` without
    importing ``electric``, ``gas``, ``heatloss``, or ``model``.
    """
    layers = [] if kiln.roof.type == "open" else kiln.lining.for_face("roof")
    roof = sum(si(x.thickness, "in") for x in layers)
    top = si(kiln.chamber.height, "in") + roof
    if kiln.roof.type in ("sprung_arch", "dome"):
        top += si(kiln.roof.rise, "in")
    return float(top)


__all__ = ["CONTINUOUS_FRACTION", "CONTINUOUS_SOURCE", "kiln_top_in"]
