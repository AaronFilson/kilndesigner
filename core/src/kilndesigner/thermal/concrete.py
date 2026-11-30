"""Specific heat of siliceous/calcareous-aggregate concrete per BS EN 1992-1-2:2004 §3.3.2.

Used for transient thermal modelling of concrete kiln pads and foundations
(``docs/planning/11-17-26-inputs.md`` §15, ``docs/research/blocked-items.md`` [K31]).
"""

from __future__ import annotations

from kilndesigner.working import Step

CONCRETE_CP_SOURCE = (
    "BS EN 1992-1-2:2004 §3.3.2(1)–(2), pp.26–27 (siliceous and calcareous aggregates); "
    "docs/planning/11-17-26-inputs.md §15 [K31]"
)

_MIN_TEMP_C = 20.0
_MAX_TEMP_C = 1200.0
_MAX_MOISTURE_PCT = 10.0


def _cp_peak(moisture_pct: float) -> float:
    """Peak specific heat c_p,peak (J/(kg·K)) over 100–115 °C from EN 1992-1-2 §3.3.2(2)."""
    if moisture_pct <= 1.5:
        return 900.0 + (1470.0 - 900.0) * (moisture_pct / 1.5)
    return 1470.0 + (2020.0 - 1470.0) * ((moisture_pct - 1.5) / 1.5)


def concrete_cp(temp_c: float, moisture_pct: float = 0.0) -> float:
    """Specific heat c_p(θ) in J/(kg·K) for siliceous/calcareous concrete (EN 1992-1-2 §3.3.2).

    Valid for ``20 <= temp_c <= 1200`` °C and ``0 <= moisture_pct <= 10`` % by weight.
    For ``moisture_pct > 0``, replaces the 100–200 °C segment with the moisture evaporation peak
    ``c_p,peak`` over 100–115 °C tapering linearly to 1000 J/(kg·K) at 200 °C.
    """
    if not (_MIN_TEMP_C <= temp_c <= _MAX_TEMP_C):
        raise ValueError(
            f"concrete temperature {temp_c!r} °C is outside EN 1992-1-2 §3.3.2 range "
            f"[{_MIN_TEMP_C:g}, {_MAX_TEMP_C:g}] °C"
        )
    if not (0.0 <= moisture_pct <= _MAX_MOISTURE_PCT):
        raise ValueError(
            f"moisture content {moisture_pct!r} % is outside valid range "
            f"[0, {_MAX_MOISTURE_PCT:g}] %"
        )

    if temp_c <= 100.0:
        return 900.0
    if temp_c <= 200.0:
        if moisture_pct > 0.0:
            peak = _cp_peak(moisture_pct)
            if temp_c <= 115.0:
                return peak
            return peak + (1000.0 - peak) * ((temp_c - 115.0) / 85.0)
        return 900.0 + (temp_c - 100.0)
    if temp_c <= 400.0:
        return 1000.0 + (temp_c - 200.0) / 2.0
    return 1100.0


def concrete_cp_step(temp_c: float, moisture_pct: float = 0.0) -> Step:
    """Working step recording the EN 1992-1-2 §3.3.2 concrete specific heat evaluation."""
    cp = concrete_cp(temp_c, moisture_pct)
    if moisture_pct > 0.0:
        peak = _cp_peak(moisture_pct)
        formula = "EN 1992-1-2 §3.3.2(2): c_p(θ) with moisture peak c_p,peak over 100–115 °C"
        note = (
            f"c_p,peak = {peak:.1f} J/(kg·K) for 100 °C < θ ≤ 115 °C, tapering linearly to "
            "1000 J/(kg·K) at 200 °C"
        )
    else:
        formula = "EN 1992-1-2 §3.3.2(1): dry concrete c_p(θ) (siliceous/calcareous aggregates)"
        note = "dry concrete (u = 0 %)"
    return Step(
        name="Concrete specific heat",
        value=f"{cp:.1f} J/(kg·K)",
        formula=formula,
        inputs={"temperature": f"{temp_c:.1f} °C", "moisture": f"{moisture_pct:g} %"},
        reference=CONCRETE_CP_SOURCE,
        note=note,
    )


__all__ = ["CONCRETE_CP_SOURCE", "concrete_cp", "concrete_cp_step"]
