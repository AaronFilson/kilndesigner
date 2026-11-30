"""Pure Pydantic data types for hybrid kiln analysis.

Kept separate from :mod:`kilndesigner.hybrid` so reporting and plans can type-check and format
hybrid analyses without importing the v1 hybrid solver or heat-loss engine.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from kilndesigner.working import Finding, Step


class CostPoint(BaseModel):
    model_config = ConfigDict(frozen=True)

    temperature_f: float
    temperature_c: float
    electric_per_kwh: float
    propane_per_kwh: float
    propane_reducing_per_kwh: float | None
    element_surplus_kw: float


class HybridAnalysis(BaseModel):
    model_config = ConfigDict(frozen=True)

    element_power: str
    electric_ceiling: str
    electric_ceiling_c: float
    cost_crossover: str | None
    switch_over: str
    switch_over_c: float
    switch_over_reason: str
    points: list[CostPoint]
    working: list[Step]
    findings: list[Finding]


__all__ = ["CostPoint", "HybridAnalysis"]
