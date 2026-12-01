"""Pure sizing result schemas and shared flue constants (leaf data module)."""

from __future__ import annotations

from functools import cache
from importlib import resources
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict

from kilndesigner.working import Finding, Step


@cache
def gas_data() -> dict[str, Any]:
    text = resources.files("kilndesigner.data").joinpath("gas.yaml").read_text(encoding="utf-8")
    data: dict[str, Any] = yaml.safe_load(text)
    return data


def named_model(kind: Literal["venturi", "power"], named: str) -> str | None:
    """The library's name for the burner a design names: 'MR100' or 'Ward MB400' will do."""
    for name in gas_data()[f"{kind}_burners"]["models"]:
        if (name if kind == "venturi" else f"Ward {name}").endswith(named):
            return str(name)
    return None


FLUE_SOURCE = (
    "Olsen, The Kiln Book, 4th ed., p.151 (the exit flue as large as the burner ports, then "
    "restricted), p.173–174 (updrafts), p.236 (his three methods)"
)
SLIGHTLY_UNDER = 0.9
"""An exit flue "slightly under" the inlets, as the Olsen 24 kit's 45 in² against its 50 in² of
burner ports (p.174)."""


class BurnerOption(BaseModel):
    model_config = ConfigDict(frozen=True)

    model: str
    type: Literal["venturi", "power"]
    count: int
    pressure: str
    each: str
    total_cost: float


class SupplyCase(BaseModel):
    model_config = ConfigDict(frozen=True)

    case: str
    capacity: str
    capacity_btu_hr: float
    meets_demand: bool
    source: str


class GasDesign(BaseModel):
    model_config = ConfigDict(frozen=True)

    fuel: str
    construction: str
    ward_volume: str
    demand_range: str
    design_input: str
    design_input_btu_hr: float
    full_fire_btu_hr: float
    """What the burners put in at full fire: the design input, or their own when they differ."""
    propane_at_full_fire: str
    """The gas at full fire: gallons of propane, or cubic feet of natural gas, an hour."""
    burners: BurnerOption | None
    burner_options: list[BurnerOption]
    supply_temperature: str
    supply: list[SupplyCase]
    tank_suggestion: str | None
    chimney_height: str | None
    chimney_height_in: float | None
    flue_area: str
    flue_area_in2: float
    inlet_area_in2: float | None
    """The burner ports together, when their size is known."""
    draft: list[str]
    working: list[Step]
    findings: list[Finding]


class ElementResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    count: int
    wiring: str
    gauge: str
    wire_diameter: str
    length_each: str
    cold_resistance_each: str
    hot_resistance_each: str
    power_each: str
    current_each: str
    surface_load: str
    coil_outside_diameter: str
    coil_outside_diameter_mm: float
    turns_each: str
    close_wound_length_each: str
    stretched_length_each: str
    pitch: str
    groove_rows: int
    groove_length_each: str
    wire_mass_total: str


class ElectricDesign(BaseModel):
    model_config = ConfigDict(frozen=True)

    alloy: str
    supply: str
    continuous_current_limit: str
    installed_power: str
    installed_watts: float
    line_current: str
    elements: ElementResult | None
    power_per_volume: str
    working: list[Step]
    findings: list[Finding]


class FireDesign(BaseModel):
    model_config = ConfigDict(frozen=True)

    fuel: str
    fireboxes: list[str]
    grate_area: str | None
    grate_area_in2: float | None
    chimney_height: str | None
    chimney_height_in: float | None
    chimney_range: str | None
    chimney_area_in2: float
    flue_area: str
    flue_area_in2: float
    inlet_area_in2: float | None
    full_fire_btu_hr: float
    """An oil kiln's burners at full fire; 0 for wood and coal, whose rate is the stoker's."""
    draft: list[str]
    working: list[Step]
    findings: list[Finding]


__all__ = [
    "FLUE_SOURCE",
    "SLIGHTLY_UNDER",
    "BurnerOption",
    "ElectricDesign",
    "ElementResult",
    "FireDesign",
    "GasDesign",
    "SupplyCase",
    "gas_data",
    "named_model",
]
