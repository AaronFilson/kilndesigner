"""Shared error types for engine v2."""

from __future__ import annotations


class NotModelledError(ValueError):
    """Raised when a kiln feature, fuel, geometry, or adapter is not modelled in v2."""


class OutOfRangeError(ValueError):
    """Raised when a physical input or parameter falls outside a sourced or tabulated range."""


__all__ = ["NotModelledError", "OutOfRangeError"]
