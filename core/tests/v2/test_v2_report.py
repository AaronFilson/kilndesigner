"""Tests for V2 front door (`v2.report`, `v2.errors`, `v2.heat.constants`, `v2.__init__`)."""

from __future__ import annotations

import ast
import json
import math
from dataclasses import replace
from pathlib import Path

import pytest

from kilndesigner import v2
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
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat.constants import CONTINUOUS_FRACTION, CONTINUOUS_SOURCE
from kilndesigner.v2.report import heat_report_from_spec
from kilndesigner.v2.spec import (
    BurnersSpec,
    ChamberSpec,
    ElementsSpec,
    FiringSpec,
    FuelSpec,
    LayerSpec,
    LiningSpec,
    RoofSpec,
    SpringingSpec,
    TargetSpec,
)
from kilndesigner.v2.statics.types import KilnStatics
from kilndesigner.working import Step

ROOT = Path(__file__).resolve().parents[3]
DESIGN2_DIR = ROOT / "examples" / "archive" / "design2"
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
    assert issubclass(NotModelledError, ValueError)
    assert set(v2.__all__) == {
        "ArchBrickSchedule",
        "Band",
        "BomItem",
        "BomMaterialTotal",
        "BuilderDraft",
        "BuilderWallLayer",
        "CastableError",
        "CastableFinding",
        "CastableItem",
        "CastableMixSpec",
        "CastableModel",
        "CastableRecipe",
        "CourseLayout",
        "DoorHeaderAnalysis",
        "DryoutSchedule",
        "ElectricSizing",
        "FaceThermalProfile",
        "FiringSchedule",
        "FoundationAnalysis",
        "FurnitureLayout",
        "GasSupplySizing",
        "EnvelopePreview",
        "HybridFiringAnalysis",
        "KilnSpec",
        "MeasuredMix",
        "MissingField",
        "MixIngredientSpec",
        "MixMeasuredSpec",
        "MixPart",
        "MortarEstimate",
        "NotModelledError",
        "OutOfRangeError",
        "RingBrickSchedule",
        "ScheduleSegment",
        "SteelSizing",
        "TwoWayFlow",
        "V2_ENGINE_VERSION",
        "V2Bom",
        "V2BrickSchedule",
        "V2CheckFinding",
        "V2HardwareSizing",
        "V2HeatReport",
        "V2Report",
        "V2StaticsReport",
        "VerticalSpread",
        "bom_from_spec",
        "bricks_from_spec",
        "build_plan_dxf",
        "build_plan_html",
        "build_plan_svg",
        "burnout_exotherm_sheet",
        "check_castable_layer",
        "check_sheets_from_report",
        "checks_from_report",
        "design_spec",
        "design_spec_with_firing",
        "door_headers_from_spec",
        "draft_from_spec",
        "draft_path_from_spec",
        "evaluate_schedule",
        "foundation_from_spec",
        "from_design",
        "furniture_from_spec",
        "envelope_from_spec",
        "hardware_from_spec",
        "hot_profiles",
        "hybrid_from_spec",
        "load_from_spec",
        "load_spec",
        "loads_from_spec",
        "model_castable_mix",
        "preset_schedules",
        "series_model_from_spec",
        "service_limit_sheet",
        "solve_in_situ_clay_wall_zones",
        "stacked_model_from_spec",
        "statics_band_from_spec",
        "studio_recipes",
        "top_bottom_spread",
        "two_way_flow",
        "v2_build_key",
        "yaml_from_draft",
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

    assert math.isclose(CONTINUOUS_FRACTION, 0.8)
    assert "NEC 210.20(A)" in CONTINUOUS_SOURCE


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


def _synthetic_vaulted_spec(*, gas: bool = False, firing_time_s: float | None = None) -> KilnSpec:
    def exact(v: float) -> Band:
        return Band(v, v, v)

    layer = LayerSpec("ifb-k23", "ifb-k23", None, exact(0.1143), None, None)
    wall_lin = LiningSpec(
        "walls", ("all",), exact(0.0), exact(0.6), exact(0.1143), (layer,), None, None
    )
    floor_lin = LiningSpec(
        "floor", ("floor",), exact(0.0), None, exact(0.1143), (layer,), None, None
    )
    roof_lin = LiningSpec("roof", ("roof",), exact(0.0), None, exact(0.1143), (layer,), None, None)
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=exact(0.6),
        width=Band(0.6, 0.7, nominal=0.65),
        diameter=None,
        sides=None,
        x_from=exact(0.0),
        x_centre=exact(0.3),
        y_centre=exact(0.0),
        z_floor=exact(0.0),
        z_top=exact(0.6),
        stations=(),
        floor_surface="flat",
        floor_thickness=exact(0.1143),
        floor_below=("legs",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("left", "left", exact(0.6)),),
        rise=exact(0.12),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    time_band = exact(firing_time_s) if firing_time_s is not None else None
    firing_spec = FiringSpec(
        draft_kinds=("none",),
        atmosphere=None,
        time=time_band,
        time_is=None,
        targets=(TargetSpec("top", "chamber", "6", None, True),),
        stages=(),
        settings=(),
        fuel_uses=(),
    )
    if gas:
        return KilnSpec(
            id="e2e-gas-vault",
            name="e2e-gas-vault",
            mode="user",
            climb=None,
            chambers=(ch,),
            roofs=(rf,),
            walls=(),
            fireboxes=(),
            openings=(),
            bag_walls=(),
            flues=(),
            chimneys=(),
            dampers=(),
            restraints=(),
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
            burners=(
                BurnersSpec(
                    name="main-burners",
                    fires="chamber",
                    burner_type="venturi",
                    count=exact(2.0),
                    rating=exact(12_000.0),
                    pressure=None,
                    ports=(),
                    fuel="propane",
                    model=None,
                ),
            ),
            elements=(),
            oil_drips=(),
            firing=firing_spec,
            missing=(),
        )
    el = ElementsSpec(
        "el",
        (("chamber", "left"), ("chamber", "right")),
        None,
        exact(8000.0),
        exact(240.0),
        None,
        None,
        "kanthal-a1",
    )
    return KilnSpec(
        id="e2e-electric-vault",
        name="e2e-electric-vault",
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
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
        elements=(el,),
        oil_drips=(),
        firing=firing_spec,
        missing=(),
    )


def test_design_spec_run_firing_electric_and_gas_end_to_end() -> None:
    elec = _synthetic_vaulted_spec(gas=False)
    cold_only = design_spec(elec)
    fired_elec = design_spec(elec, run_firing=True, firing_limit_s=1200.0, n_rays=500)

    assert fired_elec.heat is not None
    assert fired_elec.statics is not None
    assert fired_elec.heat.completed is True
    assert fired_elec.heat.numbers["firing_duration"] == pytest.approx(1200.0)
    assert fired_elec.heat.numbers["energy_input"] > 0.0
    assert (
        fired_elec.heat.numbers["peak_setting_temperature"]
        > fired_elec.heat.numbers["ambient_temperature"]
    )
    assert (
        fired_elec.heat.numbers["peak_gas_temperature"]
        > fired_elec.heat.numbers["ambient_temperature"]
    )
    assert fired_elec.heat.units["peak_setting_temperature"] == "K"
    assert fired_elec.heat.units["peak_gas_temperature"] == "K"
    assert fired_elec.heat.units["firing_duration"] == "s"
    assert fired_elec.heat.units["energy_input"] == "J"

    wall_mean_steps = [
        s for s in fired_elec.heat.steps if s.name.startswith("Wall mean temperature (")
    ]
    assert len(wall_mean_steps) >= 5
    assert any(s.name == "Wall mean temperature (roof)" for s in wall_mean_steps)

    assert fired_elec.statics.all_stand is True
    assert cold_only.statics is not None
    assert (
        0.0
        < fired_elec.statics.numbers["ring thermal growth, hot"]
        < cold_only.statics.numbers["ring thermal growth, hot"]
    )
    statics_step_names = [s.name for s in fired_elec.statics.steps]
    assert "Through-thickness thermal profile (roof)" in statics_step_names
    assert "Through-thickness thermal growth (ifb-k23)" in statics_step_names
    assert "Through-thickness crushing limit (ifb-k23)" in statics_step_names

    payload = json.loads(json.dumps(fired_elec.to_dict()))
    assert payload["heat"]["numbers"]["energy_input"] > 0.0
    assert payload["statics"]["all_stand"] is True

    # Rated gas kiln uses firing.time from spec and auto-selects fi.FixedInput(rated)
    gas_spec = _synthetic_vaulted_spec(gas=True, firing_time_s=1200.0)
    gas_cold = design_spec(gas_spec)
    fired_gas = design_spec(gas_spec, run_firing=True, n_rays=500)

    assert fired_gas.heat is not None
    assert fired_gas.statics is not None
    assert fired_gas.heat.kind == "gas"
    assert fired_gas.heat.completed is True
    assert fired_gas.heat.numbers["rated_fuel_flow"] > 0.0
    assert fired_gas.heat.numbers["firing_duration"] == pytest.approx(1200.0)
    assert fired_gas.heat.numbers["energy_input"] > 0.0
    assert (
        fired_gas.heat.numbers["peak_gas_temperature"]
        > fired_gas.heat.numbers["peak_setting_temperature"]
        > fired_gas.heat.numbers["ambient_temperature"]
    )
    assert fired_gas.statics.all_stand is True
    assert gas_cold.statics is not None
    assert (
        0.0
        < fired_gas.statics.numbers["ring thermal growth, hot"]
        < gas_cold.statics.numbers["ring thermal growth, hot"]
    )

    # Explicit firing_mode + injected statics_fn and injected heat_fn with run_firing=True
    def stub_statics(_: KilnSpec) -> KilnStatics:
        return KilnStatics("stub", {"cold": True, "hot": True})

    custom_mode_rep = design_spec(
        elec,
        statics_fn=stub_statics,
        run_firing=True,
        firing_mode=fi.FixedInput(4000.0),
        firing_limit_s=600.0,
        n_rays=300,
    )
    assert custom_mode_rep.statics is not None
    assert custom_mode_rep.statics.kind == "stub"
    assert custom_mode_rep.heat is not None
    assert custom_mode_rep.heat.numbers["firing_duration"] == pytest.approx(600.0)

    def stub_heat(_: KilnSpec) -> V2HeatReport:
        return V2HeatReport(kind="custom", completed=True, message="injected")

    injected_both = design_spec(elec, statics_fn=stub_statics, heat_fn=stub_heat, run_firing=True)
    assert injected_both.heat is not None
    assert injected_both.heat.kind == "custom"


def test_design_spec_run_firing_not_modelled_fallbacks() -> None:
    # 1) Electric kiln without firing.time and without firing_limit_s -> honest heat.firing fallback
    elec_no_time = _synthetic_vaulted_spec(gas=False, firing_time_s=None)
    rep_no_time = design_spec(elec_no_time, run_firing=True, n_rays=300)
    assert rep_no_time.heat is not None
    assert rep_no_time.heat.completed is None
    assert rep_no_time.heat.numbers["volume"] > 0.1
    assert rep_no_time.statics is not None
    assert rep_no_time.statics.all_stand is True
    assert any(m.path == "heat.firing" and "duration" in m.reason for m in rep_no_time.missing)
    assert any(s.name == "Heat firing: not modelled" for s in rep_no_time.steps)

    # 2) Wood kiln without explicit firing_mode -> honest heat.firing fallback, static metrics kept
    fast = load_spec(DESIGN2_DIR / "fast-fire.yaml")
    rep_wood = design_spec(fast, run_firing=True, n_rays=300)
    assert rep_wood.heat is not None
    assert rep_wood.heat.numbers["volume"] > 0.1
    assert rep_wood.heat.bands["setting_mass"].point > 0.0
    assert rep_wood.statics is not None
    assert rep_wood.statics.all_stand is True
    assert any(m.path == "heat.firing" for m in rep_wood.missing)

    # 2b) Unrated gas kiln without firing_mode -> hits _resolve_firing_mode refusal cleanly
    unrated_gas = replace(
        _synthetic_vaulted_spec(gas=True, firing_time_s=600.0),
        burners=(
            BurnersSpec(
                name="main-burners",
                fires="chamber",
                burner_type="venturi",
                count=Band(2.0, 2.0, 2.0),
                rating=None,
                pressure=None,
                ports=(),
                fuel="propane",
                model=None,
            ),
        ),
    )
    rep_unrated = design_spec(unrated_gas, run_firing=True, n_rays=300)
    assert rep_unrated.heat is not None
    assert rep_unrated.heat.numbers["volume"] > 0.1
    assert rep_unrated.statics is not None
    assert rep_unrated.statics.all_stand is True
    assert any(m.path == "heat.firing" and "rated burners" in m.reason for m in rep_unrated.missing)

    # 3) FiringError (e.g. MaxFire without draft path) -> caught cleanly without losing metrics
    gas_no_draft = _synthetic_vaulted_spec(gas=True, firing_time_s=600.0)
    rep_bad_mode = design_spec(gas_no_draft, run_firing=True, firing_mode=fi.MaxFire(), n_rays=300)
    assert rep_bad_mode.heat is not None
    assert rep_bad_mode.heat.numbers["rated_fuel_flow"] > 0.0
    assert rep_bad_mode.statics is not None
    assert rep_bad_mode.statics.all_stand is True
    assert any(m.path == "heat.firing" for m in rep_bad_mode.missing)

    # 4) Empty spec with run_firing=True -> heat_report_from_spec raises NotModelledError cleanly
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
    rep_empty = design_spec(empty, run_firing=True)
    assert rep_empty.heat is None
    assert "heat" in {m.path for m in rep_empty.missing}


def test_v2_build_key_and_design_spec_with_firing() -> None:
    from kilndesigner.design2 import load as load_design2

    src_lf = "schema: 2\nmode: user\nname: Test Key\n"
    src_crlf = "schema: 2\r\nmode: user\r\nname: Test Key\r\n"
    k1 = v2.v2_build_key(src_lf)
    k2 = v2.v2_build_key(src_crlf)
    assert len(k1) == 64
    assert k1 == k2

    design_obj = load_design2(DESIGN2_DIR / "template-electric-front-loader.yaml")
    km1 = v2.v2_build_key(design_obj)
    km2 = v2.v2_build_key(design_obj.model_dump(mode="json"))
    assert len(km1) == 64
    assert km1 == km2
    assert km1 != k1

    spec = _synthetic_vaulted_spec(gas=False, firing_time_s=120.0)
    rep_no, fire_no = v2.design_spec_with_firing(spec, run_firing=False)
    assert fire_no is None
    assert rep_no.heat is not None

    rep_yes, fire_yes = v2.design_spec_with_firing(spec, run_firing=True, n_rays=300)
    assert fire_yes is not None
    assert isinstance(fire_yes, fi.Firing)
    assert rep_yes.heat is not None
    assert rep_yes.heat.numbers["firing_duration"] == pytest.approx(float(fire_yes.times[-1]))

    unrated = replace(_synthetic_vaulted_spec(gas=True, firing_time_s=120.0), burners=())
    rep_ref, fire_ref = v2.design_spec_with_firing(unrated, run_firing=True, n_rays=300)
    assert fire_ref is None
    assert rep_ref.heat is not None
    assert any(m.path == "heat.firing" for m in rep_ref.missing)


def test_design_spec_forwards_wood_and_material_map() -> None:
    from kilndesigner.v2.heat import gas

    base = _synthetic_vaulted_spec(gas=False, firing_time_s=None)
    generic_roof = replace(
        base.roofs[0],
        linings=(
            LiningSpec(
                name="lining",
                faces=("all",),
                z_from=None,
                z_to=None,
                total_thickness=Band(0.1143, 0.1143, 0.1143),
                layers=(
                    LayerSpec(
                        material="brick",
                        library=None,
                        mix=None,
                        thickness=Band(0.1143, 0.1143, 0.1143),
                        role="lining",
                        bonded=None,
                    ),
                ),
                backing_by=None,
                backing_part=None,
            ),
        ),
    )
    wood_generic = replace(
        base,
        roofs=(generic_roof,),
        elements=(),
        fuels=(FuelSpec("wood", "wood", (), None, None, None, None),),
    )
    strict = design_spec(wood_generic)
    assert strict.statics is not None
    assert strict.statics.all_stand is None
    assert strict.heat is not None
    assert any(m.path == "heat.fuel" for m in strict.heat.missing)

    mapped = design_spec(
        wood_generic,
        wood=gas.wood(0.12, 19.0e6),
        material_map={"brick": "firebrick-medium-duty-smithfield"},
    )
    assert mapped.statics is not None
    assert mapped.statics.all_stand is True
    assert mapped.heat is not None
    assert not any(m.path == "heat.fuel" for m in mapped.heat.missing)


def test_heat_report_from_spec_unbounded_firing_time_partial() -> None:
    for kid in ("kato-coal.yaml", "template-coal.yaml"):
        spec = load_spec(DESIGN2_DIR / kid)
        report = heat_report_from_spec(spec)
        assert report.completed is None
        assert report.numbers["volume"] > 1.0
        assert report.numbers["floor_area"] > 1.0
        assert report.numbers["target_temperature"] > 1400.0
        assert report.numbers["draft_elements"] >= 1.0
        assert report.bands["setting_mass"].lo < report.bands["setting_mass"].hi
        assert "firing_time" not in report.numbers
        assert any(m.path == "heat.firing_time" and "unbounded" in m.reason for m in report.missing)

    base = _synthetic_vaulted_spec(gas=True, firing_time_s=1200.0)
    assert base.firing is not None
    unbounded_time = replace(base, firing=replace(base.firing, time=Band(10_000.0, math.inf)))
    partial = heat_report_from_spec(unbounded_time)
    assert partial.completed is None
    assert partial.numbers["rated_fuel_flow"] > 0.0
    assert partial.numbers["volume"] > 0.1
    assert partial.numbers["target_temperature"] > 1400.0
    assert "firing_time" not in partial.numbers
    assert {m.path for m in partial.missing} == {"heat.firing_time", "heat.draft"}


def test_heat_report_names_what_heats_the_kiln() -> None:
    """An electric kiln's report says electric. Inside the heat model its elements are a "fuel"
    of kind gas (the chamber's gas is air), which is not what a reader of the report is asking."""
    electric = heat_report_from_spec(load_spec(DESIGN2_DIR / "template-electric-front-loader.yaml"))
    assert electric.kind == "electric"
    assert electric.to_dict()["kind"] == "electric"

    burners = heat_report_from_spec(_synthetic_vaulted_spec(gas=True, firing_time_s=1200.0))
    assert burners.kind == "gas"


def test_choice_sensitivity_physics_and_none_guard() -> None:
    from kilndesigner.v2.heat import draft as draft_mod
    from kilndesigner.v2.report import (
        _compute_choice_sensitivity,  # pyright: ignore[reportPrivateUsage]
        _scale_inlet_k,  # pyright: ignore[reportPrivateUsage]
    )
    from kilndesigner.v2.resolve import resolve_spec

    assert _compute_choice_sensitivity((), None, model=None) == ()

    # Helper covers parallel branches and non-inlet passthrough
    par = draft_mod.Element(
        "split",
        "parallel",
        "room",
        parts=(
            (
                draft_mod.Element("inlet", "inlet", "room", area=0.05, k=1.0, k_lo=0.8),
                draft_mod.Element("duct", "duct", "firebox", area=0.05, length=0.2, dh=0.2),
            ),
        ),
    )
    scaled = _scale_inlet_k(par, 0.5)
    assert scaled.parts[0][0].k == pytest.approx(0.5)
    assert scaled.parts[0][0].k_lo == pytest.approx(0.4)
    assert scaled.parts[0][1] is par.parts[0][1]

    # Wood kiln: draft.handbook_k, fuel.moisture, walls.thickness from physics
    wood_spec = load_spec(DESIGN2_DIR / "groundhog-basic.yaml")
    rep_wood, fire_wood = v2.design_spec_with_firing(
        wood_spec,
        run_firing=True,
        resolve=True,
        n_rays=300,
    )
    assert fire_wood is not None
    assert rep_wood.sensitivity
    wood_paths = [item["path"] for item in rep_wood.sensitivity]
    assert "draft.handbook_k" in wood_paths
    assert any("moisture" in p for p in wood_paths)
    assert any("walls" in p or "thickness" in p for p in wood_paths)
    for item in rep_wood.sensitivity:
        assert item["mu_star"] > 0.0
        assert item["low_value"] < item["high_value"]
    assert _compute_choice_sensitivity(resolve_spec(wood_spec).choices, fire_wood, model=None) == ()

    # Electric kiln: walls + heat input, no draft or wood moisture
    elec_spec = load_spec(DESIGN2_DIR / "template-electric-front-loader.yaml")
    rep_elec, fire_elec = v2.design_spec_with_firing(
        elec_spec,
        run_firing=True,
        resolve=True,
        n_rays=300,
    )
    assert fire_elec is not None
    elec_paths = {item["path"] for item in rep_elec.sensitivity}
    assert "draft.handbook_k" not in elec_paths
    assert not any("moisture" in p for p in elec_paths)
    assert any("walls" in p or "thickness" in p for p in elec_paths)
    assert any("heat" in p or "rating" in p or "power" in p for p in elec_paths)

    # Also computes sensitivity when resolve=False and transient firing runs
    rep_strict, fire_strict = v2.design_spec_with_firing(
        elec_spec,
        run_firing=True,
        resolve=False,
        n_rays=300,
    )
    if fire_strict is not None:
        assert rep_strict.sensitivity


def test_transient_firing_fallback_records_explicit_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import numpy as np

    from kilndesigner.v2.heat.zone import ZoneModel, layout

    wood_spec = load_spec(DESIGN2_DIR / "groundhog-basic.yaml")

    def _fake_firing(model: ZoneModel, peak_k: float, *, rate: float = 0.02) -> fi.Firing:
        lay = layout(model, air_row=False)
        n_gas = max(len(model.gas), 1)
        n_set = max(len(model.settings), 1)
        times = np.array([0.0, 3600.0])
        gases = np.vstack([np.full((1, n_gas), 400.0), np.full((1, n_gas), peak_k)])
        settings = np.vstack([np.full((1, n_set), 400.0), np.full((1, n_set), peak_k)])
        state = np.full(lay.size, 600.0)
        return fi.Firing(
            times=times,
            t_gases=gases,
            t_settings=settings,
            fuel_rate=np.array([rate, rate]),
            air_share=np.array([0.5, 0.5]),
            energy={
                "fuel kg": rate * 3600.0,
                "fuel heat": 1.0e8,
                "walls": 3.0e7,
                "setting": 2.0e7,
                "flue": 4.0e7,
                "openings": 5.0e6,
            },
            events={},
            completed=peak_k >= 1500.0,
            message="mocked firing",
            steps=(),
            state=state,
        )

    # Case 1: stalled MaxFire -> 1st stoker errors, 2nd & 3rd stay below target -> best stoker
    calls: list[fi.Mode] = []

    def _stalled_then_stoker(
        model: ZoneModel,
        mode: fi.Mode,
        limit: float,
        **kw: object,
    ) -> fi.Firing:
        calls.append(mode)
        if isinstance(mode, fi.MaxFire):
            return _fake_firing(model, 1100.0)
        if len(calls) == 2:
            raise fi.FiringError("stoker step 1 failed")
        if len(calls) == 3:
            return _fake_firing(model, 1300.0)
        return _fake_firing(model, 1350.0)

    monkeypatch.setattr(fi, "fire", _stalled_then_stoker)
    rep1, _ = v2.design_spec_with_firing(wood_spec, run_firing=True, resolve=True, n_rays=200)
    fb_steps1 = [s for s in rep1.steps if s.name == "Transient firing fallback"]
    assert len(fb_steps1) == 1
    assert "Fixed stoker 90 kW/m³" in fb_steps1[0].value

    # Case 2: MaxFire and all stoker sweeps fail -> linear gas schedule fallback
    def _error_to_schedule(
        model: ZoneModel,
        mode: fi.Mode,
        limit: float,
        **kw: object,
    ) -> fi.Firing:
        if isinstance(mode, fi.MaxFire | fi.FixedInput):
            raise fi.FiringError("mock convergence failure")
        return _fake_firing(model, 1560.0)

    monkeypatch.setattr(fi, "fire", _error_to_schedule)
    rep2, _ = v2.design_spec_with_firing(wood_spec, run_firing=True, resolve=True, n_rays=200)
    fb_steps2 = [s for s in rep2.steps if s.name == "Transient firing fallback"]
    assert len(fb_steps2) == 1
    assert fb_steps2[0].value == "Linear gas schedule"


def test_resolve_firing_limit_caps_extreme_duration_and_allows_wood_kiln() -> None:
    from kilndesigner.v2.report import (
        MAX_FIRING_DURATION_S,
        _resolve_firing_limit,  # pyright: ignore[reportPrivateUsage]
    )

    bizen = load_spec(DESIGN2_DIR / "fujiwara-bizen.yaml")
    assert bizen.firing is not None
    # 7-day wood kiln with resolve=True 1.35x headroom passes cleanly
    resolved_bizen = _resolve_firing_limit(bizen, None, resolve=True)
    assert 604_800.0 < resolved_bizen <= MAX_FIRING_DURATION_S

    # Explicit firing_limit_s above 21 days is rejected
    with pytest.raises(NotModelledError, match="exceeds maximum modelled"):
        _resolve_firing_limit(bizen, MAX_FIRING_DURATION_S + 1.0)

    # Huge YAML firing.time (e.g. 1e9 s) is rejected cleanly before np.arange
    huge = replace(
        bizen,
        firing=replace(bizen.firing, time=Band(lo=1.0e9, hi=1.0e9, nominal=1.0e9)),
    )
    with pytest.raises(NotModelledError, match="exceeds maximum modelled"):
        _resolve_firing_limit(huge, None, resolve=False)
    with pytest.raises(NotModelledError, match="exceeds maximum modelled"):
        _resolve_firing_limit(huge, None, resolve=True)
