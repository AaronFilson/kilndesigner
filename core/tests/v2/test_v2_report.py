"""Tests for V2 front door (`v2.report`, `v2.errors`, `v2.heat.constants`, `v2.__init__`)."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
from typing import Any

import pytest

from kilndesigner import electric as v1_electric
from kilndesigner import gas as v1_gas
from kilndesigner import v2
from kilndesigner.designfile import load_design
from kilndesigner.model import Kiln
from kilndesigner.v2 import (
    Band,
    KilnSpec,
    MissingField,
    NotModelledError,
    V2HeatReport,
    V2Report,
    V2StaticsReport,
    design_spec,
    from_design,
    load_spec,
)
from kilndesigner.v2.errors import NotModelledError as ErrorsNotModelledError
from kilndesigner.v2.heat import kiln as heat_kiln
from kilndesigner.v2.heat import paths as heat_paths
from kilndesigner.v2.heat.constants import CONTINUOUS_FRACTION, CONTINUOUS_SOURCE, kiln_top_in
from kilndesigner.v2.heat.kiln import NotModelledError as HeatKilnNotModelledError
from kilndesigner.v2.statics import kiln as statics_kiln
from kilndesigner.v2.statics.kiln import KilnStatics
from kilndesigner.working import Step

ROOT = Path(__file__).resolve().parents[3]
DESIGN2_DIR = ROOT / "examples" / "design2"
SRC_V2 = ROOT / "core" / "src" / "kilndesigner" / "v2"


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def _make_kiln(roof: dict[str, Any], shape: str = "box") -> Kiln:
    wall = [{"material": "ifb-k26", "thickness": "4.5 in"}]
    return Kiln.model_validate(
        {
            "schema": 1,
            "name": "Constants check kiln",
            "units": "us",
            "firing": {"cone": "10"},
            "chamber": {
                "shape": shape,
                "width": "24 in",
                "depth": "24 in",
                "height": "24 in",
            },
            "roof": roof,
            "lining": {"walls": wall, "floor": wall, "roof": wall},
            "heat": {
                "electric": {
                    "supply": {"voltage": "240 V", "phase": 1, "breaker": "60 A"},
                    "walls": ["left", "right"],
                }
            },
        }
    )


def test_v2_public_exports_and_shared_error() -> None:
    assert v2.KilnSpec is KilnSpec
    assert v2.Band is Band
    assert v2.MissingField is MissingField
    assert v2.V2Report is V2Report
    assert v2.V2StaticsReport is V2StaticsReport
    assert v2.V2HeatReport is V2HeatReport
    assert v2.NotModelledError is NotModelledError
    assert v2.design_spec is design_spec
    assert v2.from_design is from_design
    assert v2.load_spec is load_spec

    assert NotModelledError is ErrorsNotModelledError
    assert HeatKilnNotModelledError is NotModelledError
    assert issubclass(NotModelledError, ValueError)
    assert set(v2.__all__) == {
        "Band",
        "KilnSpec",
        "MissingField",
        "NotModelledError",
        "V2HeatReport",
        "V2Report",
        "V2StaticsReport",
        "design_spec",
        "from_design",
        "load_spec",
    }


def test_heat_constants_decoupled_from_v1_heat_and_model() -> None:
    forbidden = {
        "kilndesigner.electric",
        "kilndesigner.gas",
        "kilndesigner.heatloss",
        "kilndesigner.model",
    }
    const_imports = _imported_modules(SRC_V2 / "heat" / "constants.py")
    assert const_imports.isdisjoint(forbidden)

    kiln_imports = _imported_modules(Path(heat_kiln.__file__))
    assert "kilndesigner.electric" not in kiln_imports
    assert "kilndesigner.gas" not in kiln_imports

    paths_imports = _imported_modules(Path(heat_paths.__file__))
    assert "kilndesigner.gas" not in paths_imports
    assert "kilndesigner.electric" not in paths_imports

    assert math.isclose(CONTINUOUS_FRACTION, v1_electric.CONTINUOUS_FRACTION)
    assert "NEC 210.20(A)" in CONTINUOUS_SOURCE
    assert math.isclose(v1_electric.CONTINUOUS_FRACTION, 0.8)

    # Verify kiln_top_in matches v1 gas.kiln_top_in across roof types, including examples/olsen
    kilns = [
        load_design(ROOT / "examples" / "olsen" / "ninodaguia.yaml"),
        _make_kiln({"type": "flat"}),
        _make_kiln({"type": "sprung_arch", "rise": "6 in"}),
        _make_kiln({"type": "dome", "rise": "8 in"}, shape="round"),
        load_design(ROOT / "examples" / "olsen" / "blakebrough-sturt.yaml"),
        load_design(ROOT / "examples" / "olsen" / "fast-fire.yaml"),
    ]
    for kiln in kilns:
        assert kiln_top_in(kiln) == pytest.approx(v1_gas.kiln_top_in(kiln))


def test_statics_and_heat_report_serialization_and_all_stand() -> None:
    step = Step(name="Thrust", value="1200 N/m", formula="H = T", inputs={"w": "1"}, reference="R1")
    ks_ok = KilnStatics(
        kind="sprung arch",
        stands={"cold": True, "hot": True},
        numbers={"least on the frame, cold": 1200.0},
        steps=(step,),
    )
    sr_ok = V2StaticsReport.from_kiln_statics(ks_ok)
    assert sr_ok.all_stand is True
    assert sr_ok.units == {"least on the frame, cold": "N/m"}
    assert sr_ok.missing == ()
    d_ok = sr_ok.to_dict()
    assert d_ok["all_stand"] is True
    assert d_ok["steps"][0]["name"] == "Thrust"
    assert json.loads(json.dumps(d_ok))["units"] == {"least on the frame, cold": "N/m"}

    ks_missing = KilnStatics(
        kind="flat roof",
        stands={"cold": None, "hot": None},
        missing="not modelled",
    )
    sr_missing = V2StaticsReport.from_kiln_statics(ks_missing)
    assert sr_missing.all_stand is None
    assert sr_missing.missing == (MissingField(path="statics.flat roof", reason="not modelled"),)

    sr_fail = V2StaticsReport(kind="arch", stands={"cold": True, "hot": False})
    assert sr_fail.all_stand is False

    sr_empty = V2StaticsReport(kind="empty", stands={})
    assert sr_empty.all_stand is None

    hr = V2HeatReport(
        kind="wood",
        completed=True,
        message="reached cone 10",
        numbers={"firing_time": 36000.0},
        bands={"peak_temperature": Band(lo=1540.0, hi=1580.0, nominal=1560.0)},
        units={"firing_time": "s", "peak_temperature": "K"},
        missing=(MissingField(path="heat.intake", reason="estimated"),),
        steps=(Step(name="Firing", value="10 h"),),
    )
    hd = hr.to_dict()
    assert hd["bands"]["peak_temperature"] == {"lo": 1540.0, "hi": 1580.0, "nominal": 1560.0}
    assert json.loads(json.dumps(hd))["units"] == {"firing_time": "s", "peak_temperature": "K"}


def test_design_spec_defaults_catch_not_modelled_without_crashing() -> None:
    spec = load_spec(DESIGN2_DIR / "fast-fire.yaml")
    report = design_spec(spec)

    assert isinstance(report, V2Report)
    assert report.id == spec.id
    assert report.name == spec.name
    assert report.mode == spec.mode
    assert report.statics is None
    assert report.heat is None

    paths = {m.path for m in report.missing}
    assert "statics" in paths
    assert "heat" in paths
    for item in spec.missing:
        assert item in report.missing

    payload = json.loads(json.dumps(report.to_dict()))
    assert payload["statics"] is None
    assert payload["heat"] is None
    assert payload["units"]["length"] == "m"
    assert payload["units"]["temperature"] == "K"
    assert any(s["name"] == "Statics: not modelled" for s in payload["steps"])
    assert any(s["name"] == "Heat: not modelled" for s in payload["steps"])


def test_design_spec_with_injected_and_discovered_adapters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = load_spec(DESIGN2_DIR / "fast-fire.yaml")
    dup_missing = spec.missing[0] if spec.missing else MissingField(path="x", reason="y")

    def fake_statics(s: KilnSpec) -> KilnStatics:
        assert s is spec
        return KilnStatics(
            kind="sprung arch",
            stands={"cold": True, "hot": True},
            numbers={"springing push, hot": 2400.0},
            missing=dup_missing.reason,
            steps=(Step(name="Statics step", value="2400 N/m"),),
        )

    def fake_heat(s: KilnSpec) -> V2HeatReport:
        assert s is spec
        return V2HeatReport(
            kind="wood",
            completed=True,
            message="cone 10 reached",
            numbers={"energy_used": 1.2e9},
            bands={"firing_time": Band(lo=30_000.0, hi=42_000.0, nominal=36_000.0)},
            units={"energy_used": "J", "firing_time": "s"},
            missing=(dup_missing, MissingField(path="heat.wood", reason="air-dry band")),
            steps=(Step(name="Heat step", value="10 h"),),
        )

    report = design_spec(spec, statics_fn=fake_statics, heat_fn=fake_heat)
    assert report.statics is not None
    assert report.heat is not None
    assert report.statics.all_stand is True
    assert report.units["statics.springing push, hot"] == "N/m"
    assert report.units["heat.firing_time"] == "s"
    assert [s.name for s in report.steps] == ["Statics step", "Heat step"]
    # Duplicate missing field from spec/heat is deduplicated
    assert report.missing.count(dup_missing) == 1
    assert MissingField(path="heat.wood", reason="air-dry band") in report.missing

    serialized = json.loads(json.dumps(report.to_dict()))
    assert serialized["statics"]["all_stand"] is True
    assert serialized["heat"]["completed"] is True

    # Also verify default `from_spec` attribute discovery when modules expose `from_spec`
    monkeypatch.setattr(statics_kiln, "from_spec", fake_statics, raising=False)
    monkeypatch.setattr(heat_kiln, "from_spec", fake_heat, raising=False)
    discovered = design_spec(spec)
    assert discovered.statics is not None
    assert discovered.heat is not None
    assert discovered.statics.numbers == {"springing push, hot": 2400.0}

    # Partial failure: statics succeeds, heat raises NotModelledError
    def failing_heat(_: KilnSpec) -> V2HeatReport:
        raise NotModelledError("heat solver refused this draft")

    partial = design_spec(spec, statics_fn=fake_statics, heat_fn=failing_heat)
    assert partial.statics is not None
    assert partial.heat is None
    assert MissingField(path="heat", reason="heat solver refused this draft") in partial.missing
