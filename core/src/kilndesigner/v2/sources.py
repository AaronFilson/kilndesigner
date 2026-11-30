"""Shared provenance dataclass and geometry helpers for engine v2."""

from __future__ import annotations

from dataclasses import dataclass

from kilndesigner.v2.errors import OutOfRangeError


@dataclass(frozen=True)
class Sourced:
    """A value (SI) with where it comes from, and a note when it is a stand-in or flagged."""

    value: float
    reference: str
    note: str | None = None


def hydraulic(a: float, b: float) -> float:
    """A rectangle's hydraulic diameter, 4A/P = 2ab/(a + b) (Lienhard §7.5)."""
    if a < 0.0 or b < 0.0 or a + b <= 0.0:
        raise OutOfRangeError(
            f"hydraulic diameter requires non-negative sides with a + b > 0, got ({a}, {b})"
        )
    return 2.0 * a * b / (a + b)


__all__ = ["Sourced", "hydraulic"]
