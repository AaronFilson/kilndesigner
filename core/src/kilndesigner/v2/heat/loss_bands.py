"""Low-Reynolds fitting loss correlations, multi-handbook bands, and Morris choice sensitivity."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import fluids.fittings as ff  # pyright: ignore[reportMissingTypeStubs]

HANDBOOK_ENTRANCE_METHODS: tuple[str, ...] = ("Rennels", "Swamee", "Idelchik", "Harris", "Blevins")


def thick_orifice_zeta(area_ratio: float, length_over_dh: float, re_bore: float) -> float:
    """Loss coefficient ``zeta`` of a sharp thick-edged masonry port/orifice at bore ``Re``.

    Uses a smooth Reynolds blend between the Lichtarowicz-Duggins-Markland (1965) laminar
    Hagen-Poiseuille entrance loss and the turbulent Borda-Carnot sharp-thick-orifice limit.
    """
    f = min(max(area_ratio, 0.02), 0.98)
    re = max(re_bore, 30.0)
    l_d = max(length_over_dh, 0.0)
    # Turbulent sharp-edged orifice (Idelchik / Lichtarowicz L/D = 2 limit ~ (1/Cc - 1)^2 + ...)
    cc = 0.61 + 0.39 * f * f
    k_inf = (1.0 / (cc * f) - 1.0) ** 2 + 0.025 * l_d / max(f * f, 1e-4)
    # Laminar developing core + Hagen-Poiseuille port friction scaled to duct dynamic head
    k_lam = (64.0 * max(l_d, 0.25) + 1.25 * 300.0) / (re * f * f)
    # Smooth transition centered around Re_bore ~ 1000
    w_turb = 1.0 / (1.0 + math.exp(-(re - 1000.0) / 350.0))
    return float(k_inf + (1.0 - 0.5 * w_turb) * k_lam)


def throat_k_re(
    re_throat: float,
    k_inf: float = 1.12,
    c_re: float = 140.0,
    exponent: float = 0.80,
) -> float:
    """Reynolds-dependent component loss coefficient ``K(Re) = k_inf + c_re / Re**exponent``."""
    return float(k_inf + max(c_re, 0.0) / (max(re_throat, 60.0) ** exponent))


def handbook_entrance_band() -> tuple[float, float]:
    """Return ``(min, max)`` sharp-entrance loss across ``fluids.fittings`` handbooks."""
    vals: list[float] = []
    for method in HANDBOOK_ENTRANCE_METHODS:
        try:
            vals.append(float(ff.entrance_sharp(method=method)))
        except ValueError, KeyError, TypeError:
            continue
    if not vals:  # pragma: no cover - defensive fallback if library methods change
        return (0.50, 0.57)
    return (min(vals), max(vals))


@dataclass(frozen=True)
class ChoiceSensitivity:
    """One-at-a-time / elementary-effect sensitivity of a metric to a resolved choice."""

    path: str
    label: str
    low_value: float
    high_value: float
    mu_star: float
    unit: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "label": self.label,
            "low_value": self.low_value,
            "high_value": self.high_value,
            "mu_star": self.mu_star,
            "unit": self.unit,
        }


def morris_choice_ranking(
    perturbations: Sequence[tuple[str, str, float, float, str]],
) -> tuple[ChoiceSensitivity, ...]:
    """Rank choice perturbations ``(path, label, low_val, high_val, unit)`` by ``|high - low|``."""
    items = [
        ChoiceSensitivity(
            path=path,
            label=label,
            low_value=lo,
            high_value=hi,
            mu_star=abs(hi - lo),
            unit=unit,
        )
        for path, label, lo, hi, unit in perturbations
    ]
    items.sort(key=lambda item: item.mu_star, reverse=True)
    return tuple(items)
