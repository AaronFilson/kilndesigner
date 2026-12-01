"""Decoupled constants for v2 heat."""

from __future__ import annotations

# NEC 210.20(A) continuous loads at 125%, as applied by L&L; electric-and-thermal.md §3 [S25]
CONTINUOUS_FRACTION = 0.8
CONTINUOUS_SOURCE = (
    "NEC 210.20(A) continuous loads at 125%, as applied by L&L; electric-and-thermal.md §3 [S25]"
)

__all__ = ["CONTINUOUS_FRACTION", "CONTINUOUS_SOURCE"]
