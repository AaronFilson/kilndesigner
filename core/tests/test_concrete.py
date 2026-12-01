"""Tests for EN 1992-1-2 concrete c_p and thermal package re-exports."""

from __future__ import annotations

import pytest

from kilndesigner.thermal import concrete_cp as exported_concrete_cp
from kilndesigner.thermal import concrete_cp_step as exported_concrete_cp_step
from kilndesigner.thermal.concrete import (
    CONCRETE_CP_SOURCE,
    concrete_cp,
    concrete_cp_step,
)


def test_thermal_package_reexports() -> None:
    assert exported_concrete_cp is concrete_cp
    assert exported_concrete_cp_step is concrete_cp_step


@pytest.mark.parametrize(
    ("temp_c", "expected"),
    [
        (20.0, 900.0),
        (60.0, 900.0),
        (100.0, 900.0),
        (115.0, 915.0),
        (150.0, 950.0),
        (200.0, 1000.0),
        (300.0, 1050.0),
        (400.0, 1100.0),
        (800.0, 1100.0),
        (1200.0, 1100.0),
    ],
)
def test_concrete_cp_dry_curve(temp_c: float, expected: float) -> None:
    assert concrete_cp(temp_c) == pytest.approx(expected)
    assert concrete_cp(temp_c, moisture_pct=0.0) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("temp_c", "moisture_pct", "expected"),
    [
        (100.0, 1.5, 900.0),
        (100.5, 1.5, 1470.0),
        (110.0, 1.5, 1470.0),
        (115.0, 1.5, 1470.0),
        (157.5, 1.5, 1235.0),
        (200.0, 1.5, 1000.0),
        (300.0, 1.5, 1050.0),
        (100.0, 3.0, 900.0),
        (100.1, 3.0, 2020.0),
        (115.0, 3.0, 2020.0),
        (157.5, 3.0, 1510.0),
        (200.0, 3.0, 1000.0),
        (110.0, 0.75, 1185.0),
        (110.0, 2.25, 1745.0),
        (110.0, 4.5, 2570.0),
        (110.0, 10.0, 1470.0 + 550.0 * (8.5 / 1.5)),
    ],
)
def test_concrete_cp_with_moisture_peak(
    temp_c: float, moisture_pct: float, expected: float
) -> None:
    assert concrete_cp(temp_c, moisture_pct=moisture_pct) == pytest.approx(expected)


@pytest.mark.parametrize("bad_temp", [19.9, -10.0, 1200.1, float("nan"), float("inf")])
def test_concrete_cp_rejects_out_of_range_temperature(bad_temp: float) -> None:
    with pytest.raises(ValueError, match="outside EN 1992-1-2"):
        concrete_cp(bad_temp)


@pytest.mark.parametrize("bad_moisture", [-0.1, 10.01, float("nan"), float("inf")])
def test_concrete_cp_rejects_invalid_moisture(bad_moisture: float) -> None:
    with pytest.raises(ValueError, match="outside valid range"):
        concrete_cp(100.0, moisture_pct=bad_moisture)


def test_concrete_cp_step_working_provenance() -> None:
    dry = concrete_cp_step(150.0)
    assert dry.name == "Concrete specific heat"
    assert dry.value == "950.0 J/(kg·K)"
    assert dry.reference == CONCRETE_CP_SOURCE
    assert dry.inputs == {"temperature": "150.0 °C", "moisture": "0 %"}
    assert dry.note == "dry concrete (u = 0 %)"

    moist = concrete_cp_step(110.0, moisture_pct=3.0)
    assert moist.value == "2020.0 J/(kg·K)"
    assert moist.formula is not None
    assert "moisture peak" in moist.formula
    assert moist.note is not None
    assert "2020.0 J/(kg·K)" in moist.note

    with pytest.raises(ValueError, match="outside EN 1992-1-2"):
        concrete_cp_step(1300.0)
