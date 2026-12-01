"""Tests for ``kilndesigner.thermal_bridge`` (V1 sizing-vs-physics thermal seam)."""

from __future__ import annotations

import ast
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kilndesigner import cones, thermal_bridge
from kilndesigner.designfile import load_design
from kilndesigner.model import Firing, Kiln
from kilndesigner.thermal_bridge import (
    BURNER_PORTS,
    FaceResult,
    HeatLoss,
    LayerResult,
    hot_face_temperature,
    input_watts,
    outside_face_temperature_k,
    steady_heat_loss,
    top_temperature_quantity,
)
from kilndesigner.units import Q_, si
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.report import V2HeatReport, V2Report

SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "kilndesigner"
SRC_THERMAL_BRIDGE = SRC_ROOT / "thermal_bridge.py"


def _electric_kiln(
    *,
    cone: str | None = "10",
    top_temperature: str | None = None,
    power: str | None = None,
    phase: int = 1,
) -> Kiln:
    wall = [{"material": "ifb-k26", "thickness": "4.5 in"}]
    firing: dict[str, Any] = {}
    if cone is not None:
        firing["cone"] = cone
    if top_temperature is not None:
        firing["top_temperature"] = top_temperature
    electric: dict[str, Any] = {
        "supply": {"voltage": "240 V", "phase": phase, "breaker": "50 A"},
        "walls": ["left", "right"],
    }
    if power is not None:
        electric["power"] = power
    return Kiln.model_validate(
        {
            "schema": 1,
            "name": "Bridge electric",
            "units": "us",
            "firing": firing,
            "chamber": {"shape": "box", "width": "18 in", "depth": "18 in", "height": "18 in"},
            "roof": {"type": "flat"},
            "lining": {"walls": wall, "floor": wall, "roof": wall},
            "heat": {"electric": electric},
        }
    )


def _gas_kiln(*, rating: str | None = None, count: int | None = None) -> Kiln:
    wall = [{"material": "ifb-k26", "thickness": "4.5 in"}]
    burners: dict[str, Any] = {}
    if rating is not None:
        burners["rating"] = rating
    if count is not None:
        burners["count"] = count
    return Kiln.model_validate(
        {
            "schema": 1,
            "name": "Bridge gas",
            "units": "us",
            "firing": {"cone": "10"},
            "chamber": {"shape": "box", "width": "24 in", "depth": "24 in", "height": "24 in"},
            "roof": {"type": "flat"},
            "lining": {"walls": wall, "floor": wall, "roof": wall},
            "heat": {
                "gas": {
                    "fuel": "propane",
                    "burners": burners,
                    "supply": {"type": "line", "pressure": "11 inch_H2O"},
                }
            },
        }
    )


def _fire_kiln(
    *, fuel: str = "wood", oil_burners: int | None = None, oil_rate: str | None = None
) -> Kiln:
    wall = [{"material": "ifb-k26", "thickness": "9 in"}]
    fire: dict[str, Any] = {
        "fuel": fuel,
        "fireboxes": [{"position": "front", "width": "12 in", "length": "18 in"}],
    }
    if oil_burners is not None:
        fire["oil_burners"] = oil_burners
    if oil_rate is not None:
        fire["oil_rate"] = oil_rate
    return Kiln.model_validate(
        {
            "schema": 1,
            "name": "Bridge fire",
            "units": "us",
            "firing": {"cone": "10"},
            "chamber": {"shape": "box", "width": "24 in", "depth": "24 in", "height": "24 in"},
            "roof": {"type": "flat"},
            "lining": {"walls": wall, "floor": wall, "roof": wall},
            "heat": {"fire": fire},
        }
    )


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.add(node.module)
            for alias in node.names:
                imported.add(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
    return imported


def test_thermal_bridge_does_not_import_v1_physics() -> None:
    imported = _imported_modules(SRC_THERMAL_BRIDGE)
    forbidden = {
        "kilndesigner.heatloss",
        "kilndesigner.heatloss_checks",
        "kilndesigner.simulation",
        "kilndesigner.target",
        "kilndesigner.slow",
        "kilndesigner.gas",
        "kilndesigner.electric",
        "kilndesigner.fire",
        "kilndesigner.hybrid",
        "kilndesigner.report",
    }
    assert imported.isdisjoint(forbidden)


def test_kept_v1_modules_do_not_import_heatloss_or_gas_directly() -> None:
    for filename in (
        "shell.py",
        "castable.py",
        "foundation.py",
        "band.py",
        "movement.py",
        "firebox_parts.py",
        "frame.py",
    ):
        imported = _imported_modules(SRC_ROOT / filename)
        assert "kilndesigner.heatloss" not in imported, f"{filename} imports kilndesigner.heatloss"
        assert all(not mod.startswith("kilndesigner.heatloss.") for mod in imported), (
            f"{filename} imports kilndesigner.heatloss submodule"
        )
    for filename in ("firebox_parts.py", "frame.py"):
        gas_imported = _imported_modules(SRC_ROOT / filename)
        assert "kilndesigner.gas" not in gas_imported, f"{filename} imports kilndesigner.gas"
        assert all(not mod.startswith("kilndesigner.gas.") for mod in gas_imported), (
            f"{filename} imports kilndesigner.gas submodule"
        )


def test_burner_ports_table() -> None:
    assert {
        "GACO MR750",
        "GACO MR100",
        "Ransome B1",
        "Ransome B2",
        "Ransome B3",
        "Ransome B4",
        "Ransome B5",
    } <= set(BURNER_PORTS)
    assert "BURNER_PORTS" in thermal_bridge.__all__


def test_hot_face_temperature_from_v2_reports() -> None:
    kiln = _electric_kiln()
    v2_face = V2Report(
        id="k1",
        name="k1",
        mode="user",
        heat=V2HeatReport(
            numbers={"roof_hot_face_temperature": 1480.0, "target_temperature": 1558.15}
        ),
    )
    assert hot_face_temperature(kiln, "roof", report=v2_face) == pytest.approx(1480.0)
    assert hot_face_temperature(kiln, "walls", report=v2_face) == pytest.approx(1558.15)

    v2_direct = V2HeatReport(numbers={"hot_face_floor": 1410.5})
    assert hot_face_temperature(kiln, "floor", report=v2_direct) == pytest.approx(1410.5)

    v2_empty = V2Report(id="k1", name="k1", mode="user", heat=V2HeatReport(numbers={}))
    expected_cone_10_k = float(si(cones.cone_temperature("10", 60), "K"))
    assert hot_face_temperature(kiln, "walls", report=v2_empty) == pytest.approx(expected_cone_10_k)


def test_hot_face_temperature_from_v1_reports_and_firing_fallback() -> None:
    kiln_cone = _electric_kiln(cone="10")
    v1_like = SimpleNamespace(
        heat_loss=SimpleNamespace(
            faces=[
                SimpleNamespace(face="floor", layers=[]),
                SimpleNamespace(face="walls", layers=[SimpleNamespace(hot_side_k=1520.25)]),
            ],
            top_temperature="2300 degF",
        )
    )
    assert hot_face_temperature(kiln_cone, "walls", report=v1_like) == pytest.approx(1520.25)
    assert hot_face_temperature(kiln_cone, "floor", report=v1_like) == pytest.approx(
        float(si(Q_(2300.0, "degF"), "K"))
    )

    v1_no_temp = SimpleNamespace(heat_loss=SimpleNamespace(faces=[], top_temperature="   "))
    assert hot_face_temperature(kiln_cone, "roof", report=v1_no_temp) == pytest.approx(
        float(si(cones.cone_temperature("10", 60), "K"))
    )

    kiln_top = _electric_kiln(cone=None, top_temperature="1200 degC")
    assert hot_face_temperature(kiln_top) == pytest.approx(1473.15)

    kiln_neither = kiln_top.model_copy(
        update={"firing": Firing.model_construct(cone=None, final_rate=60, top_temperature=None)}
    )
    with pytest.raises(NotModelledError, match="neither top_temperature nor cone"):
        hot_face_temperature(kiln_neither)


def test_input_watts_from_reports_and_kiln_specs() -> None:
    kiln_el = _electric_kiln(power="9600 W")
    v2_rep = V2Report(
        id="k1", name="k1", mode="user", heat=V2HeatReport(numbers={"input_watts": 9100.0})
    )
    assert input_watts(kiln_el, report=v2_rep) == pytest.approx(9100.0)

    v2_heat_only = V2HeatReport(numbers={"installed_watts": 8400.0})
    assert input_watts(kiln_el, report=v2_heat_only) == pytest.approx(8400.0)

    v2_no_watts = V2HeatReport(numbers={"target_temperature": 1500.0})
    assert input_watts(kiln_el, report=v2_no_watts) == pytest.approx(9600.0)

    v1_el = SimpleNamespace(electric=SimpleNamespace(installed_watts=7777.0), gas=None, fire=None)
    assert input_watts(kiln_el, report=v1_el) == pytest.approx(7777.0)

    v1_gas = SimpleNamespace(
        electric=None, gas=SimpleNamespace(design_input_btu_hr=100_000.0), fire=None
    )
    assert input_watts(kiln_el, report=v1_gas) == pytest.approx(
        float(si(Q_(100_000.0, "BTU/hr"), "W"))
    )

    v1_fire = SimpleNamespace(
        electric=None, gas=None, fire=SimpleNamespace(full_fire_btu_hr=132_000.0)
    )
    assert input_watts(kiln_el, report=v1_fire) == pytest.approx(
        float(si(Q_(132_000.0, "BTU/hr"), "W"))
    )

    v1_fire_zero = SimpleNamespace(
        electric=None, gas=None, fire=SimpleNamespace(full_fire_btu_hr=0.0)
    )
    assert input_watts(kiln_el, report=v1_fire_zero) == pytest.approx(9600.0)

    # Fallback: electric explicit power, 1-phase continuous limit, 3-phase continuous limit
    assert input_watts(kiln_el) == pytest.approx(9600.0)
    assert input_watts(_electric_kiln(phase=1)) == pytest.approx(240.0 * 0.8 * 50.0)
    assert input_watts(_electric_kiln(phase=3)) == pytest.approx(math.sqrt(3) * 240.0 * 0.8 * 50.0)

    # Fallback: gas explicit rating * count vs missing
    assert input_watts(_gas_kiln(rating="50000 BTU/hr", count=2)) == pytest.approx(
        float(si(Q_(100_000.0, "BTU/hr"), "W"))
    )
    with pytest.raises(NotModelledError, match="gas input watts"):
        input_watts(_gas_kiln())

    # Fallback: oil vs wood
    oil_w = input_watts(_fire_kiln(fuel="oil", oil_burners=2, oil_rate="1.5 gallon/hour"))
    assert oil_w == pytest.approx(float(si(Q_(2 * 1.5 * 132_000.0, "BTU/hr"), "W")))

    with pytest.raises(NotModelledError, match="heat input watts is not modelled"):
        input_watts(_fire_kiln(fuel="wood"))


def test_top_temperature_quantity_precedence_and_provenance() -> None:
    kiln_cone = _electric_kiln(cone="10")
    v2_rep = V2Report(
        id="k1",
        name="k1",
        mode="user",
        heat=V2HeatReport(numbers={"target_temperature": 1558.15}),
    )
    qty, source = top_temperature_quantity(kiln_cone, report=v2_rep)
    assert si(qty, "K") == pytest.approx(1558.15)
    assert source == "v2 report target_temperature"

    v2_empty = V2HeatReport(numbers={})
    qty_empty, source_empty = top_temperature_quantity(kiln_cone, report=v2_empty)
    assert si(qty_empty, "K") == pytest.approx(float(si(cones.cone_temperature("10", 60), "K")))
    assert source_empty == cones.CONE_SOURCE

    v1_rep = SimpleNamespace(heat_loss=SimpleNamespace(top_temperature="2300 degF"))
    qty_v1, source_v1 = top_temperature_quantity(kiln_cone, report=v1_rep)
    assert si(qty_v1, "degF") == pytest.approx(2300.0)
    assert source_v1 == "v1 report top_temperature"

    v1_blank = SimpleNamespace(top_temperature="   ")
    qty_blank, source_blank = top_temperature_quantity(kiln_cone, report=v1_blank)
    assert si(qty_blank, "K") == pytest.approx(float(si(cones.cone_temperature("10", 60), "K")))
    assert source_blank == cones.CONE_SOURCE

    kiln_top = _electric_kiln(cone=None, top_temperature="1200 degC")
    qty_top, source_top = top_temperature_quantity(kiln_top)
    assert si(qty_top, "degC") == pytest.approx(1200.0)
    assert source_top == "kiln.firing.top_temperature"

    kiln_neither = kiln_top.model_copy(
        update={"firing": Firing.model_construct(cone=None, final_rate=60, top_temperature=None)}
    )
    with pytest.raises(NotModelledError, match="neither top_temperature nor cone"):
        top_temperature_quantity(kiln_neither)


def test_steady_heat_loss_solves_and_reuses_given_loss() -> None:
    assert HeatLoss.__module__ == "kilndesigner.thermal_bridge"
    assert FaceResult.__module__ == "kilndesigner.thermal_bridge"
    assert LayerResult.__module__ == "kilndesigner.thermal_bridge"
    assert {
        "FaceResult",
        "HeatLoss",
        "LayerResult",
        "steady_heat_loss",
        "top_temperature_quantity",
    }.issubset(set(thermal_bridge.__all__))

    kiln = _electric_kiln(cone="6")
    solved = steady_heat_loss(kiln)
    assert isinstance(solved, HeatLoss)
    assert len(solved.faces) == 6
    assert all(isinstance(face, FaceResult) for face in solved.faces)
    assert all(isinstance(layer, LayerResult) for face in solved.faces for layer in face.layers)
    assert steady_heat_loss(kiln, loss=solved) is solved

    custom = steady_heat_loss(kiln, ambient=Q_(25.0, "degC"), inside=Q_(1000.0, "degC"))
    assert isinstance(custom, HeatLoss)
    assert custom.total_watts < solved.total_watts


def test_steady_heat_loss_covers_metric_grounded_and_over_fire() -> None:
    examples = Path(__file__).resolve().parents[2] / "examples"

    # Metric units branch ("degC", "m**2", "mm")
    kannofen = load_design(examples / "olsen" / "kannofen.yaml")
    metric_loss = steady_heat_loss(kannofen)
    assert metric_loss.top_temperature.endswith("°C")
    assert metric_loss.ambient.endswith("°C")
    assert metric_loss.faces[0].inside_area.endswith("m²")
    assert metric_loss.faces[0].layers[0].thickness.endswith("mm")

    # On-ground without foundation platform
    kiln = _electric_kiln(cone="6")
    grounded_kiln = kiln.model_copy(
        update={"chamber": kiln.chamber.model_copy(update={"on_ground": True})}
    )
    grounded_loss = steady_heat_loss(grounded_kiln)
    assert any(s.name == "Ground under the floor" for s in grounded_loss.working)
    assert any(s.name == "The ground's top face under the floor" for s in grounded_loss.working)
    assert "loses heat into the ground" in (grounded_loss.working[-1].note or "")
    assert any("built on the ground" in f.message for f in grounded_loss.findings)
    assert not any("own layer is left out" in f.message for f in grounded_loss.findings)

    # Over-fire floor skip ("under" firebox)
    breda = load_design(examples / "olsen" / "breda-bottle.yaml")
    over_fire_loss = steady_heat_loss(breda)
    assert all(f.face != "floor" for f in over_fire_loss.faces)
    assert "stands over its fireboxes" in (over_fire_loss.working[-1].note or "")


def test_outside_face_temperature_k_solves_reuses_loss_and_refuses_empty() -> None:
    assert "outside_face_temperature_k" in set(thermal_bridge.__all__)
    kiln = _electric_kiln(cone="6")
    solved = steady_heat_loss(kiln)
    expected = max(
        f.layers[-1].cold_side_k for f in solved.faces if f.face in ("left", "right") and f.layers
    )
    assert outside_face_temperature_k(kiln, ("left", "right")) == pytest.approx(expected)

    synthetic_loss: Any = SimpleNamespace(
        faces=[
            SimpleNamespace(face="roof", layers=[SimpleNamespace(cold_side_k=600.0)]),
            SimpleNamespace(face="left", layers=[]),
            SimpleNamespace(
                face="right",
                layers=[
                    SimpleNamespace(cold_side_k=500.0),
                    SimpleNamespace(cold_side_k=395.5),
                ],
            ),
            SimpleNamespace(face="front", layers=[SimpleNamespace(cold_side_k=410.25)]),
        ]
    )
    assert outside_face_temperature_k(
        kiln, ("left", "right", "front"), loss=synthetic_loss
    ) == pytest.approx(410.25)

    with pytest.raises(NotModelledError, match="at least one face"):
        outside_face_temperature_k(kiln, ())

    with pytest.raises(NotModelledError, match="no solved outside face temperatures"):
        outside_face_temperature_k(kiln, ("left", "unknown"), loss=synthetic_loss)
