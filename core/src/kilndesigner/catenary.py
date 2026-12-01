"""Catenary arch curve geometry (combustion-and-masonry.md §6.6)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise

from scipy.optimize import brentq


def _float(value: object) -> float:
    return float(value)  # pyright: ignore[reportArgumentType]  # SciPy's root, a float


@dataclass(frozen=True)
class CatenaryCurve:
    """A catenary arch springing from the floor, ``span`` wide there and ``height`` high at the
    crown, inside: z = height + a − a·cosh(x / a), with a found from the span and height
    (combustion-and-masonry.md §6.6). Any one length unit."""

    span: float
    height: float

    @cached_property
    def a(self) -> float:
        half, h = self.span / 2, self.height

        def gap(a: float) -> float:
            return a * (math.cosh(half / a) - 1) - h

        lo, hi = half / 700, half  # cosh(700) is near the largest a float holds
        while gap(hi) > 0:
            hi *= 2
        return _float(brentq(gap, lo, hi, xtol=1e-12 * half))

    def z(self, x: float) -> float:
        return self.height + self.a - self.a * math.cosh(x / self.a)

    @property
    def arc_length(self) -> float:
        return 2 * self.a * math.sinh(self.span / 2 / self.a)

    @property
    def area(self) -> float:
        """The area between the arch and the floor."""
        a = self.a
        return self.span * (self.height + a) - 2 * a * a * math.sinh(self.span / 2 / a)

    def _foot(self, depth: float) -> float:
        """Where along the inside curve (its x) the curve moved out by ``depth`` meets the floor."""
        if depth <= 0:
            return self.span / 2

        def above(t: float) -> float:
            return self.z(t) + depth / math.cosh(t / self.a)

        hi = self.span / 2 + depth
        while above(hi) > 0:
            hi += depth
        return _float(brentq(above, self.span / 2, hi))

    def offset(self, depth: float, steps: int = 64) -> list[tuple[float, float]]:
        """The inside curve moved out by ``depth`` along its normal, from foot to foot, ending on
        the floor at both. Its points are evenly spaced along the curve."""
        a, foot = self.a, self._foot(depth)
        s1 = a * math.sinh(foot / a)
        points: list[tuple[float, float]] = []
        for i in range(steps + 1):
            s = -s1 + 2 * s1 * i / steps  # along the inside curve, from the left foot
            t = a * math.asinh(s / a)
            x = t + depth * math.tanh(t / a)
            z = self.z(t) + depth / math.cosh(t / a)
            points.append((x, 0.0 if i in (0, steps) else max(0.0, z)))
        return points

    def half_width(self, depth: float) -> float:
        """Half the width of the curve moved out by ``depth``, at the floor."""
        foot = self._foot(depth)
        return foot + depth * math.tanh(foot / self.a)

    def length(self, depth: float) -> float:
        """The length of the curve moved out by ``depth``, foot to foot."""
        points = self.offset(depth, 400)
        return sum(math.dist(p, q) for p, q in pairwise(points))
