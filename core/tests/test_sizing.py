"""Tests for the pure leaf sizing schemas and constants in ``kilndesigner.sizing``."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

from kilndesigner import electric, fire, gas, sizing
from kilndesigner.sizing import (
    FLUE_SOURCE,
    SLIGHTLY_UNDER,
    BurnerOption,
    ElectricDesign,
    ElementResult,
    FireDesign,
    GasDesign,
    SupplyCase,
    gas_data,
    named_model,
)
from kilndesigner.working import Finding, Step

SRC_DIR = Path(__file__).parents[1] / "src" / "kilndesigner"

FORBIDDEN_V1_HEAT = frozenset(
    {"gas", "electric", "fire", "heatloss", "simulation", "target", "slow", "hybrid", "wood"}
)
FORBIDDEN_FOR_SIZING = FORBIDDEN_V1_HEAT | frozenset(
    {
        "model",
        "designfile",
        "kilndesigner_cli",
        "kilndesigner_api",
        "kilndesigner_worker",
        "kilndesigner_mcp",
        "mcp",
        "fastapi",
        "sqlalchemy",
        "arq",
        "typer",
    }
)


def _imported_modules(path: Path) -> set[str]:
    """Collect every imported module and ``from kilndesigner import <name>`` target via AST."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
            if node.module == "kilndesigner":
                for alias in node.names:
                    mods.add(f"kilndesigner.{alias.name}")
    return mods


def _forbidden_imports(mods: set[str], forbidden: frozenset[str]) -> set[str]:
    return {
        m
        for m in mods
        if any(
            m == name
            or m == f"kilndesigner.{name}"
            or m.startswith((f"kilndesigner.{name}.", f"{name}."))
            for name in forbidden
        )
    }


def test_reexport_identity_and_all() -> None:
    assert gas.FLUE_SOURCE is FLUE_SOURCE
    assert gas.SLIGHTLY_UNDER is SLIGHTLY_UNDER
    assert gas.BurnerOption is BurnerOption
    assert gas.SupplyCase is SupplyCase
    assert gas.GasDesign is GasDesign
    assert gas.gas_data is gas_data
    assert gas.named_model is named_model
    assert electric.ElementResult is ElementResult
    assert electric.ElectricDesign is ElectricDesign
    assert fire.FireDesign is FireDesign
    assert "FireDesign" in fire.__all__
    assert set(sizing.__all__) == {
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
    }


def test_constants_and_models_instantiate_and_are_frozen() -> None:
    assert "Olsen" in FLUE_SOURCE
    assert SLIGHTLY_UNDER == 0.9

    step = Step(name="Input", value="100,000 BTU/hr")
    finding = Finding(level="info", message="All clear.")

    burner = BurnerOption(
        model="MR100",
        type="venturi",
        count=4,
        pressure="5.0 psi",
        each="25,000 BTU/hr",
        total_cost=400.0,
    )
    supply = SupplyCase(
        case="full",
        capacity="120,000 BTU/hr",
        capacity_btu_hr=120_000.0,
        meets_demand=True,
        source="tank chart",
    )
    gas_design = GasDesign(
        fuel="propane",
        construction="insulating brick",
        ward_volume="10 ft³",
        demand_range="90,000–110,000 BTU/hr",
        design_input="100,000 BTU/hr",
        design_input_btu_hr=100_000.0,
        full_fire_btu_hr=100_000.0,
        propane_at_full_fire="1.09 gal/hr",
        burners=burner,
        burner_options=[burner],
        supply_temperature="40 °F",
        supply=[supply],
        tank_suggestion=None,
        chimney_height="6.0 ft",
        chimney_height_in=72.0,
        flue_area="25 in²",
        flue_area_in2=25.0,
        inlet_area_in2=28.0,
        draft=["0.05 in. w.c."],
        working=[step],
        findings=[finding],
    )
    assert gas_design.burners is burner
    assert gas_design.full_fire_btu_hr == 100_000.0

    element = ElementResult(
        count=4,
        wiring="series-parallel",
        gauge="14 AWG",
        wire_diameter="1.63 mm",
        length_each="20 ft",
        cold_resistance_each="10 Ω",
        hot_resistance_each="10.2 Ω",
        power_each="2.5 kW",
        current_each="10.4 A",
        surface_load="8.5 W/in²",
        coil_outside_diameter="0.35 in",
        coil_outside_diameter_mm=8.89,
        turns_each="120",
        close_wound_length_each="8 in",
        stretched_length_each="20 in",
        pitch="2.5 d",
        groove_rows=2,
        groove_length_each="24 in",
        wire_mass_total="2.1 lb",
    )
    electric_design = ElectricDesign(
        alloy="Kanthal A-1",
        supply="240 V 1-phase",
        continuous_current_limit="40 A",
        installed_power="10.0 kW",
        installed_watts=10_000.0,
        line_current="41.7 A",
        elements=element,
        power_per_volume="1.0 kW/ft³",
        working=[step],
        findings=[finding],
    )
    assert electric_design.elements is element

    fire_design = FireDesign(
        fuel="wood",
        fireboxes=["2 × 18 × 24 in at the front wall, a 18 × 18 in grate"],
        grate_area="648 in²",
        grate_area_in2=648.0,
        chimney_height="12.0 ft",
        chimney_height_in=144.0,
        chimney_range="10–15 ft",
        chimney_area_in2=81.0,
        flue_area="60 in²",
        flue_area_in2=60.0,
        inlet_area_in2=80.0,
        full_fire_btu_hr=0.0,
        draft=["0.08 in. w.c."],
        working=[step],
        findings=[finding],
    )
    assert fire_design.full_fire_btu_hr == 0.0

    for obj, field, val in [
        (burner, "count", 2),
        (supply, "meets_demand", False),
        (gas_design, "fuel", "natural gas"),
        (element, "count", 6),
        (electric_design, "alloy", "Nikrothal"),
        (fire_design, "fuel", "oil"),
    ]:
        with pytest.raises(ValidationError, match="frozen"):
            setattr(obj, field, val)


@pytest.mark.parametrize(
    "module_name",
    ["sizing", "bom", "firing_holes", "hardware", "openings"],
)
def test_no_v1_heat_physics_imports(module_name: str) -> None:
    mods = _imported_modules(SRC_DIR / f"{module_name}.py")
    bad = _forbidden_imports(mods, FORBIDDEN_V1_HEAT)
    assert bad == set(), f"{module_name}.py imports forbidden v1 heat module(s): {sorted(bad)}"


def test_gas_data_and_named_model() -> None:
    data = gas_data()
    assert data is gas_data()
    assert {"venturi_burners", "power_burners", "vapour_pressure"} <= set(data)
    assert named_model("venturi", "MR100") == "GACO MR100"
    assert named_model("venturi", "GACO MR100") == "GACO MR100"
    assert named_model("power", "MB400") == "MB400"
    assert named_model("power", "Ward MB400") == "MB400"
    assert named_model("venturi", "NoSuchBurner") is None
    assert named_model("power", "NoSuchBurner") is None


def test_sizing_is_a_pure_leaf_module() -> None:
    mods = _imported_modules(SRC_DIR / "sizing.py")
    bad = _forbidden_imports(mods, FORBIDDEN_FOR_SIZING)
    assert bad == set(), f"sizing.py imports forbidden module(s): {sorted(bad)}"
    assert mods <= {
        "__future__",
        "functools",
        "importlib",
        "pydantic",
        "typing",
        "yaml",
        "kilndesigner.working",
    }
