"""Tests for kept leaf modules: __init__, catenary, ingredients, numeric, and thermal/__init__."""

from __future__ import annotations

import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

import kilndesigner
from kilndesigner import thermal
from kilndesigner.catenary import CatenaryCurve
from kilndesigner.ingredients import WATER_DENSITY, Ingredient, ingredients
from kilndesigner.library import (
    ConductivityData,
    Material,
    SpecificHeatData,
    alloy,
    awg_diameter,
)
from kilndesigner.numeric import find_root, integrate
from kilndesigner.sheet import ExpressionError, Sheet, cell_text, number, parse
from kilndesigner.thermal.concrete import concrete_cp, concrete_cp_step
from kilndesigner.thermal.transient import HeatCapacity
from kilndesigner.units import si


def test_package_init_is_empty_and_does_not_import_v2() -> None:
    assert kilndesigner.__all__ == []
    src_dir = str(Path(__file__).resolve().parents[1] / "src")
    env = {**os.environ, "PYTHONPATH": src_dir}
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, kilndesigner; assert 'kilndesigner.v2' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_thermal_init_exports() -> None:
    assert thermal.__all__ == ["concrete_cp", "concrete_cp_step"]
    assert thermal.concrete_cp is concrete_cp
    assert thermal.concrete_cp_step is concrete_cp_step


def test_catenary_curve_geometry_and_offset() -> None:
    # Tall catenary (gap(half) < 0) and flat catenary (gap(half) > 0 triggers hi *= 2 loop)
    tall = CatenaryCurve(span=2.0, height=2.0)
    assert tall.z(0.0) == pytest.approx(2.0)
    assert tall.z(1.0) == pytest.approx(0.0, abs=1e-10)
    assert tall.arc_length > 2.0
    assert 0.0 < tall.area < 4.0

    flat = CatenaryCurve(span=10.0, height=1.0)
    assert flat.a > 5.0
    assert flat.z(5.0) == pytest.approx(0.0, abs=1e-10)

    # Zero/negative depth returns springing foot directly; positive depth expands hi if needed
    pts0 = tall.offset(0.0, steps=16)
    assert len(pts0) == 17
    assert pts0[0][0] == pytest.approx(-1.0)
    assert pts0[-1][0] == pytest.approx(1.0)
    assert tall.half_width(0.0) == pytest.approx(1.0)

    # Large depth relative to span and shallow arch trigger the while above(hi) > 0 expansion loop
    wide_offset = CatenaryCurve(span=1.0, height=2.0)
    pts_out = wide_offset.offset(2.0, steps=20)
    assert pts_out[0][1] == 0.0
    assert pts_out[-1][1] == 0.0
    assert pts_out[10][1] == pytest.approx(4.0)
    assert wide_offset.half_width(2.0) > 0.5
    assert wide_offset.length(0.5) > wide_offset.arc_length

    shallow_offset = CatenaryCurve(span=2.0, height=0.1)
    assert shallow_offset.half_width(0.5) > 1.0


def test_ingredients_catalog_loads_and_validates() -> None:
    assert WATER_DENSITY == 1000.0
    catalog = ingredients()
    assert catalog
    first = next(iter(catalog.values()))
    assert isinstance(first, Ingredient)
    assert first.id in catalog


def test_numeric_wrappers() -> None:
    root = find_root(lambda x: x * x - 2.0, 1.0, 2.0)
    assert root == pytest.approx(math.sqrt(2.0))
    area = integrate(math.sin, 0.0, math.pi)
    assert area == pytest.approx(2.0)


def test_library_specific_heat_alloy_and_awg() -> None:
    cp_data = SpecificHeatData(
        unit="J/(kg*K)",
        temperature_unit="degC",
        points=[(20.0, 900.0), (500.0, 1050.0)],
        source="test",
        status="verified",
    )
    temps, vals = cp_data.to_points()
    assert temps == pytest.approx((293.15, 773.15))
    assert vals == pytest.approx((900.0, 1050.0))

    mat = Material(
        id="earth-test",
        name="Packed earth",
        kind="earth",
        density="1800 kg/m**3",
        max_service=None,
        conductivity=ConductivityData(
            unit="W/(m*K)",
            temperature_unit="degC",
            points=[(20.0, 1.0)],
        ),
        source="test",
        status="verified",
    )
    assert mat.max_service_temperature is None

    kanthal = alloy("kanthal-a1")
    assert si(kanthal.max_reducing_temperature, "degC") > 0.0
    assert si(awg_diameter(10), "mm") == pytest.approx(2.588, abs=1e-3)


def test_transient_heat_capacity_enthalpy() -> None:
    hc = HeatCapacity((300.0, 500.0, 700.0), (800.0, 900.0, 1000.0))
    assert hc.enthalpy(250.0) == pytest.approx(-40_000.0)
    assert hc.enthalpy(400.0) == pytest.approx(82_500.0)
    assert hc.enthalpy(600.0) == pytest.approx(170_000.0 + 92_500.0)
    assert hc.enthalpy(800.0) == pytest.approx(360_000.0 + 100_000.0)


def test_sheet_extra_branches() -> None:
    with pytest.raises(ExpressionError, match="expected '\\)'"):
        parse("(1 2)")

    assert number(1.0 - 1e-16) == "1"
    assert number(9.9999e6) == "1 × 10⁷"

    s = Sheet("test.extra", "Extra branches")
    s.fact("note", "brick")
    s.given("a", "numerator", 1.0)
    s.given("b", "zero", 0.0)
    s.require("a", "<=", "b")
    c = s.check()
    assert c.requirements[0].margin == "a = 1 against b = 0"
    assert cell_text(c.cells[0]) == "brick"
    assert cell_text(c.cells[1]) == "1"
