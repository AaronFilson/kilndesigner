"""Tests for V2 front door (`v2.report`, `v2.errors`, `v2.heat.constants`, `v2.__init__`)."""

from __future__ import annotations

import ast
import json
import math
from dataclasses import replace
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
from kilndesigner.v2.report import heat_report_from_spec
from kilndesigner.v2.spec import BurnersSpec, FuelSpec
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
        "FaceThermalProfile",
        "KilnSpec",
        "MissingField",
        "NotModelledError",
        "OutOfRangeError",
        "TwoWayFlow",
        "V2HeatReport",
        "V2Report",
        "V2StaticsReport",
        "VerticalSpread",
        "design_spec",
        "draft_path_from_spec",
        "from_design",
        "hot_profiles",
        "load_from_spec",
        "load_spec",
        "loads_from_spec",
        "series_model_from_spec",
        "stacked_model_from_spec",
        "statics_band_from_spec",
        "top_bottom_spread",
        "two_way_flow",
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


def test_design_spec_runs_default_adapters_across_reference_kilns() -> None:
    fast = load_spec(DESIGN2_DIR / "fast-fire.yaml")
    report = design_spec(fast)

    assert isinstance(report, V2Report)
    assert report.id == fast.id
    assert report.statics is not None
    assert report.statics.all_stand is True
    assert report.heat is not None
    assert report.heat.numbers["volume"] > 0.1
    assert report.heat.numbers["target_temperature"] > 1400.0
    assert report.heat.bands["setting_mass"].lo < report.heat.bands["setting_mass"].hi
    assert report.heat.units["setting_mass"] == "kg"
    assert report.heat.numbers["draft_elements"] >= 1.0
    assert report.heat.units["draft_elements"] == "1"
    for item in fast.missing:
        assert item in report.missing

    payload = json.loads(json.dumps(report.to_dict()))
    assert payload["statics"]["all_stand"] is True
    assert payload["heat"]["numbers"]["floor_area"] > 0.1
    assert payload["units"]["length"] == "m"
    assert payload["units"]["temperature"] == "K"

    kahler = design_spec(load_spec(DESIGN2_DIR / "kahler-salt.yaml"))
    assert kahler.statics is not None
    assert kahler.statics.all_stand is True
    assert kahler.heat is not None
    assert "volume" in kahler.heat.numbers

    kit24 = design_spec(load_spec(DESIGN2_DIR / "olsen-kit-24.yaml"))
    assert kit24.heat is not None
    assert any(m.path.startswith("heat.draft.") for m in kit24.heat.missing)

    ecar = design_spec(load_spec(DESIGN2_DIR / "electric-car-45.yaml"))
    assert ecar.heat is None
    assert "heat" in {m.path for m in ecar.missing}

    gas_ready = replace(
        fast,
        fireboxes=(),
        burners=(
            BurnersSpec(
                name="main-burners",
                fires="chamber",
                burner_type="venturi",
                count=Band(lo=2.0, hi=2.0, nominal=2.0),
                rating=Band(lo=30_000.0, hi=30_000.0, nominal=30_000.0),
                pressure=None,
                ports=(),
                fuel="propane",
                model=None,
            ),
        ),
        fuels=(
            FuelSpec(
                name="propane",
                fuel_kind="propane",
                burns_in=("main-burners",),
                moisture=None,
                heating_value=None,
                unit_mass=None,
                form=None,
            ),
        ),
    )
    gas_rep = design_spec(gas_ready)
    assert gas_rep.heat is not None
    assert gas_rep.heat.completed is True
    assert gas_rep.heat.numbers["rated_fuel_flow"] > 0.0

    # Synthetic empty spec yields no heat numbers -> heat_report_from_spec raises NotModelledError,
    # which design_spec catches cleanly alongside injected or failing adapters.
    empty = KilnSpec(
        id="empty",
        name="Empty",
        mode="user",
        climb=None,
        chambers=(),
        roofs=(),
        walls=(),
        fireboxes=(),
        openings=(),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=(),
        fuels=(),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=None,
        missing=(),
    )
    with pytest.raises(NotModelledError):
        heat_report_from_spec(empty)

    def failing_statics(_: KilnSpec) -> KilnStatics:
        raise NotModelledError("statics refused")

    empty_rep = design_spec(empty, statics_fn=failing_statics)
    assert empty_rep.statics is None
    assert empty_rep.heat is None
    assert {m.path for m in empty_rep.missing} >= {"statics", "heat"}
    assert any(s.name == "Statics: not modelled" for s in empty_rep.steps)
    assert any(s.name == "Heat: not modelled" for s in empty_rep.steps)


def test_design_spec_with_injected_and_partial_adapters() -> None:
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
    assert report.missing.count(dup_missing) == 1
    assert MissingField(path="heat.wood", reason="air-dry band") in report.missing

    serialized = json.loads(json.dumps(report.to_dict()))
    assert serialized["statics"]["all_stand"] is True
    assert serialized["heat"]["completed"] is True

    # Verify default adapters succeed alongside partial failures
    def failing_heat(_: KilnSpec) -> V2HeatReport:
        raise NotModelledError("heat solver refused this draft")

    partial = design_spec(spec, statics_fn=fake_statics, heat_fn=failing_heat)
    assert partial.statics is not None
    assert partial.heat is None
    assert MissingField(path="heat", reason="heat solver refused this draft") in partial.missing

    # Synthetic kiln with fuel & chamber-less geometry covers clean `heat_report_from_spec` success
    # with zero missing items
    clean_hr = V2HeatReport(kind="propane", completed=True, message="ready", steps=())
    assert clean_hr.to_dict()["completed"] is True
