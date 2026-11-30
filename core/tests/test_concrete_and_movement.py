"""Tests for EN 1992-1-2 concrete c_p, HWI Fig. 3.4 growth, and thermal_bridge decoupling."""

from __future__ import annotations

import ast
import itertools
from pathlib import Path

import pytest

from kilndesigner import hardware
from kilndesigner.designfile import parse_design
from kilndesigner.firebox_parts import burner_port_in
from kilndesigner.movement import (
    GROWTH_IN_PER_FT,
    expansion,
    fireclay_growth_in_per_ft,
    ifb_notes,
)
from kilndesigner.thermal import concrete_cp as exported_concrete_cp
from kilndesigner.thermal import concrete_cp_step as exported_concrete_cp_step
from kilndesigner.thermal.concrete import (
    CONCRETE_CP_SOURCE,
    concrete_cp,
    concrete_cp_step,
)
from kilndesigner.thermal_bridge import BURNER_PORTS
from kilndesigner.units import Q_, si
from kilndesigner.v2.heat.constants import kiln_top_in
from kilndesigner.v2.statics.sources import profile_growth

SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "kilndesigner"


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


@pytest.mark.parametrize(
    ("temp_f", "expected_in_per_ft"),
    [
        (70.0, 0.0),
        (200.0, 0.0005 * 12.0),
        (300.0, 0.0009 * 12.0),
        (400.0, 0.0013 * 12.0),
        (1200.0, 0.0040 * 12.0),
        (2382.0, 0.0077 * 12.0),
        (2391.0, 0.5 * (0.0077 * 12.0 + GROWTH_IN_PER_FT)),
        (2400.0, GROWTH_IN_PER_FT),
    ],
)
def test_fireclay_growth_in_per_ft_curve_and_sources_parity(
    temp_f: float, expected_in_per_ft: float
) -> None:
    got = fireclay_growth_in_per_ft(temp_f)
    assert got == pytest.approx(expected_in_per_ft)
    temp_k = float(si(Q_(temp_f, "degF"), "K"))
    strain, _ = profile_growth("hard-firebrick-kx99", [temp_k, temp_k])
    assert got == pytest.approx(strain * 12.0, rel=1e-9, abs=1e-9)


def test_fireclay_growth_is_monotone_and_rejects_out_of_range() -> None:
    temps = [70.0 + 50.0 * k for k in range(47)] + [2400.0]
    vals = [fireclay_growth_in_per_ft(t) for t in temps]
    assert all(b > a for a, b in itertools.pairwise(vals))

    for bad in (69.9, 0.0, 2400.1, float("nan")):
        with pytest.raises(ValueError, match=r"HWI Fig\. 3\.4"):
            fireclay_growth_in_per_ft(bad)


def _imported_names(path: Path) -> set[tuple[str | None, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out: set[tuple[str | None, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                out.add((node.module, alias.name))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                out.add((None, alias.name))
    return out


def test_decoupled_modules_use_thermal_bridge_and_v2_constants() -> None:
    movement_imports = _imported_names(SRC_ROOT / "movement.py")
    assert all(mod != "kilndesigner.heatloss" for mod, _ in movement_imports)
    assert ("kilndesigner.thermal_bridge", "hot_face_temperature") in movement_imports

    firebox_imports = _imported_names(SRC_ROOT / "firebox_parts.py")
    assert all(mod != "kilndesigner.gas" for mod, _ in firebox_imports)
    assert ("kilndesigner.thermal_bridge", "BURNER_PORTS") in firebox_imports

    hardware_imports = _imported_names(SRC_ROOT / "hardware.py")
    assert ("kilndesigner.gas", "BURNER_PORTS") not in hardware_imports
    assert ("kilndesigner.gas", "kiln_top_in") not in hardware_imports
    assert ("kilndesigner.thermal_bridge", "BURNER_PORTS") in hardware_imports
    assert ("kilndesigner.v2.heat.constants", "kiln_top_in") in hardware_imports
    assert hardware.PORTS is BURNER_PORTS


def test_burner_port_in_and_movement_work_via_thermal_bridge() -> None:
    kiln = parse_design(
        """
schema: 1
name: Gas firebox + IFB seam check
units: us
firing: {cone: "10"}
chamber: {shape: box, width: 24 in, depth: 24 in, height: 24 in}
roof: {type: flat}
lining:
  walls: [{material: ifb-k26, thickness: 4.5 in}]
heat:
  gas:
    fuel: propane
    burners: {model: "GACO MR750", count: 2}
    supply: {type: line, pressure: 11 inch_H2O}
    firebox: {position: front, width: 14 in, length: 18 in}
draft: {type: down, flue_wall: back, chimney: {height: 8 ft}}
"""
    )
    assert burner_port_in(kiln) == (3.5, 3.5, True)
    assert kiln_top_in(kiln) == pytest.approx(28.5)
    steps, findings = expansion(kiln, "welded case")
    assert steps
    assert findings
    assert ifb_notes(kiln)


def test_movement_handles_castable_walls_and_empty_open_roof() -> None:
    kiln = parse_design(
        """
schema: 1
name: Open-roof castable box
units: us
firing: {top_temperature: 2200 degF}
chamber: {shape: box, width: 18 in, depth: 18 in, height: 18 in}
roof: {type: open}
lining:
  walls: [{material: kast-o-lite-26-li-plus, thickness: 4.5 in}]
heat:
  fire:
    fuel: wood
    fireboxes: [{position: front, width: 12 in, length: 18 in}]
draft: {type: up}
"""
    )
    assert expansion(kiln, "arch frame") == ([], [])
    assert ifb_notes(kiln) == []
    kiln_empty_roof = kiln.model_copy(
        update={"lining": kiln.lining.model_copy(update={"roof": []})}
    )
    assert ifb_notes(kiln_empty_roof) == []
