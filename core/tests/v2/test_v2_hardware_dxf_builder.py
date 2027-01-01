"""Tests for v2 hardware sizing, AutoCAD R12 DXF export, builder round-trip, and plan HTML."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.design2.loader import parse as parse_design2
from kilndesigner.v2 import (
    BuilderDraft,
    BuilderWallLayer,
    ElectricSizing,
    GasSupplySizing,
    SteelSizing,
    V2HardwareSizing,
    build_plan_dxf,
    build_plan_html,
    draft_from_spec,
    hardware_from_spec,
    yaml_from_draft,
)
from kilndesigner.v2.builder import PRESET_NAMES
from kilndesigner.v2.codes import (
    HWI_ALLOWABLE_PA,
    allowable_binding_stress_pa,
    check_forced_air_blower,
    select_nfpa54_pipe,
    size_orifice_drill,
    steel_yield_factor,
)
from kilndesigner.v2.dxf import _DxfWriter  # pyright: ignore[reportPrivateUsage]
from kilndesigner.v2.geometry import geometry_preview_from_spec
from kilndesigner.v2.hardware import SteelBandSizing
from kilndesigner.v2.report import V2Report, V2StaticsReport, design_spec
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    BagWallSpec,
    Band,
    BurnersSpec,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    ElementsSpec,
    FireboxSpec,
    FiringSpec,
    FlueSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OilDripSpec,
    RestraintSpec,
    RoofSpec,
    SiteSpec,
    SpringingSpec,
    TargetSpec,
    load_spec,
)

ALL_DESIGN2_FILES = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
SRC_V2 = Path(__file__).resolve().parents[2] / "src" / "kilndesigner" / "v2"


def _b(val: float) -> Band:
    return Band(lo=val, hi=val, nominal=val)


def _empty_spec(**overrides: Any) -> KilnSpec:
    defaults: dict[str, Any] = {
        "id": "synthetic-kiln",
        "name": "Synthetic Kiln",
        "mode": "user",
        "climb": None,
        "chambers": (),
        "roofs": (),
        "walls": (),
        "fireboxes": (),
        "openings": (),
        "bag_walls": (),
        "flues": (),
        "chimneys": (),
        "dampers": (),
        "restraints": (),
        "fuels": (),
        "burners": (),
        "elements": (),
        "oil_drips": (),
        "firing": None,
        "missing": (),
        "site": None,
        "shells": (),
    }
    defaults.update(overrides)
    return KilnSpec(**defaults)


def _rect_chamber(
    length: float = 0.9,
    width: float = 0.7,
    z_top: float | None = 0.9,
    backing_by: str | None = None,
) -> ChamberSpec:
    return ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_b(length),
        width=_b(width),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(z_top) if z_top is not None else None,
        stations=(),
        floor_surface=None,
        floor_thickness=_b(0.1143),
        floor_below=(),
        walls=(
            LiningSpec(
                name="all",
                faces=("all",),
                z_from=None,
                z_to=None,
                total_thickness=_b(0.1143),
                layers=(LayerSpec("ifb-jm26", "ifb-jm26", None, _b(0.1143), "face", None),),
                backing_by=backing_by,
                backing_part=None,
            ),
        ),
        within=(),
        holds=None,
        volume=None,
        floor_lining=LiningSpec(
            name="floor",
            faces=("floor",),
            z_from=None,
            z_to=None,
            total_thickness=_b(0.1143),
            layers=(LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), None, None),),
            backing_by=None,
            backing_part=None,
        ),
    )


def _vault_roof(
    span_dir: str = "across",
    profile: str = "circular-segment",
    rise: float = 0.14,
    z_spring: float = 0.9,
    mat: str = "ifb-jm26",
) -> RoofSpec:
    faces = ("front", "back") if span_dir == "along" else ("left", "right")
    return RoofSpec(
        name="roof",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile=profile,
        spans=span_dir,
        springings=tuple(SpringingSpec(f, f, _b(z_spring)) for f in faces),
        rise=_b(rise),
        z_crown=_b(z_spring + rise),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(
            LiningSpec(
                name="lining",
                faces=(),
                z_from=None,
                z_to=None,
                total_thickness=_b(0.1143),
                layers=(LayerSpec(mat, mat, None, _b(0.1143), "ring", None),),
                backing_by=None,
                backing_part=None,
            ),
        ),
        crosses=None,
    )


def test_isolation_from_v1_results_and_surfaces() -> None:
    forbidden = (
        "kilndesigner.model",
        "kilndesigner.build",
        "kilndesigner.results",
        "kilndesigner_cli",
        "kilndesigner_api",
        "kilndesigner_worker",
        "kilndesigner_mcp",
        "build123d",
        "duckdb",
        "pyarrow",
    )
    for mod in ("hardware.py", "dxf.py", "builder.py", "plans.py"):
        tree = ast.parse((SRC_V2 / mod).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith(forbidden)


@pytest.mark.parametrize("yaml_path", ALL_DESIGN2_FILES, ids=lambda p: p.stem)
def test_corpus_all_85_specs_hardware_dxf_and_builder_roundtrip(
    yaml_path: Path, tmp_path: Path
) -> None:
    spec = load_spec(yaml_path)
    preview = geometry_preview_from_spec(spec)
    report = design_spec(spec)

    # 1. Hardware sizing
    hw = hardware_from_spec(spec, report=report, preview=preview)
    assert isinstance(hw, V2HardwareSizing)
    assert json.dumps(hw.to_dict(), allow_nan=False)

    # 2. DXF export (metric & imperial)
    dxf_m = build_plan_dxf(spec, units="metric", preview=preview)
    assert "AC1009" in dxf_m
    assert "SECTION\n  2\nHEADER" in dxf_m
    assert "SECTION\n  2\nTABLES" in dxf_m
    assert "SECTION\n  2\nENTITIES" in dxf_m
    assert dxf_m.rstrip().endswith("EOF")

    # 3. Builder round-trip via YAML file and load_spec
    draft = draft_from_spec(spec, preview=preview)
    assert isinstance(draft, BuilderDraft)
    assert json.dumps(draft.to_dict(), allow_nan=False)

    yml = yaml_from_draft(draft)
    out_file = tmp_path / f"{yaml_path.stem}.yaml"
    out_file.write_text(yml, encoding="utf-8")
    reloaded = load_spec(out_file)
    assert reloaded.name == draft.name
    assert len(reloaded.chambers) == 1
    assert len(reloaded.roofs) == 1
    if draft.shape in ("circle", "polygon"):
        assert reloaded.chambers[0].plan == draft.shape
    else:
        assert reloaded.chambers[0].plan == "rectangle"
    assert reloaded.roofs[0].form == draft.roof_form


@pytest.mark.parametrize("preset", PRESET_NAMES)
def test_all_6_presets_roundtrip_hardware_dxf_and_html(preset: str, tmp_path: Path) -> None:
    if preset == "sprung_arch":
        draft = BuilderDraft(
            id="preset-sprung",
            name="Sprung Arch Preset",
            preset=preset,
            shape="rectangle",
            length_m=1.1,
            width_m=0.8,
            height_m=0.95,
            roof_form="vault",
            roof_profile="circular-segment",
            roof_spans="across",
            arch_rise_m=0.14,
            wall_layers=(BuilderWallLayer("ifb-jm26", 0.1143, "face", "ifb-jm26"),),
            crown_layers=(BuilderWallLayer("ifb-jm26", 0.1143, "ring", "ifb-jm26"),),
            floor_layers=(BuilderWallLayer("ifb-k23", 0.1143, None, "ifb-k23"),),
            heating_kind="gas",
            fuel_kind="propane",
            burner_type="venturi",
            burner_model="GACO MR750",
            burner_count=2,
            burner_pressure_pa=68_947.57,
            chimney_height_m=3.2,
            chimney_width_m=0.23,
            chimney_depth_m=0.23,
            chimney_shape="rectangle",
            draft_kind="down",
            target_cone="10",
            restraint_by="steel-frame",
            shell_finish="painted",
        )
    elif preset == "catenary":
        draft = BuilderDraft(
            id="preset-catenary",
            name="Catenary Preset",
            preset=preset,
            shape="rectangle",
            length_m=1.0,
            width_m=1.0,
            height_m=0.0,
            roof_form="vault",
            roof_profile="catenary",
            roof_spans="across",
            arch_rise_m=1.2,
            wall_layers=(BuilderWallLayer("ifb-jm26", 0.1143, "face", "ifb-jm26"),),
            crown_layers=(BuilderWallLayer("ifb-jm26", 0.1143, "ring", "ifb-jm26"),),
            heating_kind="gas",
            fuel_kind="propane",
            burner_type="venturi",
            burner_count=2,
            draft_kind="cross",
            target_cone="10",
        )
    elif preset == "box_electric":
        draft = BuilderDraft(
            id="preset-box-el",
            name="Box Electric Preset",
            preset=preset,
            shape="rectangle",
            length_m=0.6,
            width_m=0.6,
            height_m=0.65,
            roof_form="flat",
            roof_profile="flat",
            roof_spans=None,
            wall_layers=(BuilderWallLayer("ifb-k23", 0.1143, None, "ifb-k23"),),
            crown_layers=(BuilderWallLayer("ifb-k23", 0.1143, None, "ifb-k23"),),
            heating_kind="electric",
            element_alloy="kanthal-a1",
            element_power_w=9_600.0,
            element_voltage_v=240.0,
            element_faces=("left", "right", "back"),
            draft_kind="none",
            target_cone="6",
            atmosphere="oxidation",
        )
    elif preset == "round_electric":
        draft = BuilderDraft(
            id="preset-round-el",
            name="Round Electric Preset",
            preset=preset,
            shape="polygon",
            sides=12,
            diameter_m=0.71,
            height_m=0.68,
            roof_form="flat",
            roof_profile="flat",
            roof_spans=None,
            wall_layers=(BuilderWallLayer("ifb-k23", 0.0762, None, "ifb-k23"),),
            crown_layers=(BuilderWallLayer("ifb-k23", 0.0762, None, "ifb-k23"),),
            heating_kind="electric",
            element_alloy="kanthal-a1",
            element_power_w=11_520.0,
            element_voltage_v=240.0,
            element_current_a=48.0,
            element_faces=("wall",),
            draft_kind="none",
            target_cone="8",
        )
    elif preset == "dome":
        draft = BuilderDraft(
            id="preset-dome",
            name="Dome Preset",
            preset=preset,
            shape="circle",
            diameter_m=1.4,
            height_m=1.0,
            roof_form="dome",
            roof_profile="dome-on-round-plan",
            roof_spans=None,
            arch_rise_m=0.35,
            wall_layers=(BuilderWallLayer("ifb-jm26", 0.1143, None, "ifb-jm26"),),
            crown_layers=(BuilderWallLayer("ifb-jm26", 0.1143, "ring", "ifb-jm26"),),
            heating_kind="gas",
            fuel_kind="propane",
            burner_type="venturi",
            burner_model="Ransome B3",
            burner_count=2,
            burner_pressure_pa=68_947.57,
            chimney_height_m=3.5,
            chimney_diameter_m=0.25,
            chimney_shape="circle",
            draft_kind="down",
            target_cone="10",
        )
    else:  # car_kiln
        draft = BuilderDraft(
            id="preset-car",
            name="Car Kiln Preset",
            preset=preset,
            shape="rectangle",
            length_m=1.8,
            width_m=1.1,
            height_m=1.2,
            roof_form="vault",
            roof_profile="circular-segment",
            roof_spans="across",
            arch_rise_m=0.18,
            is_car_kiln=True,
            wall_layers=(BuilderWallLayer("ifb-jm26", 0.1143, None, "ifb-jm26"),),
            crown_layers=(BuilderWallLayer("ifb-jm26", 0.1143, "ring", "ifb-jm26"),),
            heating_kind="gas",
            fuel_kind="propane",
            burner_type="power",
            burner_model="MB200",
            burner_count=2,
            draft_kind="down",
            target_cone="10",
            restraint_by="steel-frame",
        )

    yml = yaml_from_draft(draft)
    path = tmp_path / f"{preset}.yaml"
    path.write_text(yml, encoding="utf-8")
    spec = load_spec(path)
    round_draft = draft_from_spec(spec)
    assert round_draft.name == draft.name
    assert round_draft.roof_form == draft.roof_form
    assert round_draft.heating_kind == draft.heating_kind

    hw = hardware_from_spec(spec)
    dxf_imp = build_plan_dxf(spec, units="imperial")
    assert "AC1009" in dxf_imp
    assert " in" in dxf_imp

    html_doc = build_plan_html(spec, hardware=hw)
    assert "Hardware &amp; Supply Sizing" in html_doc


def test_steel_sizing_variants_and_zero_thrust_guards() -> None:
    # 1. Empty spec -> steel is None
    hw_empty = hardware_from_spec(_empty_spec())
    assert hw_empty.steel is None
    assert hw_empty.electric is None
    assert hw_empty.gas is None

    # 2. Earth-backed / buttressed masonry -> steel is None
    earth_spec = _empty_spec(
        chambers=(_rect_chamber(backing_by="earth"),),
        roofs=(_vault_roof(),),
        restraints=(RestraintSpec("r", ("roof",), "buttresses", (), None, ()),),
    )
    assert hardware_from_spec(earth_spec).steel is None

    # 3. Unrestrained light fiber electric box -> steel is None
    fiber_box = _empty_spec(
        chambers=(_rect_chamber(0.5, 0.5, 0.5),),
        roofs=(
            RoofSpec(
                "rf",
                ("chamber",),
                "flat",
                None,
                "flat",
                None,
                (),
                None,
                _b(0.5),
                None,
                None,
                None,
                (),
                None,
            ),
        ),
        elements=(
            ElementsSpec(
                "el", (("chamber", "left"),), None, _b(4800.0), _b(240.0), None, None, "kanthal-a1"
            ),
        ),
    )
    hw_fiber = hardware_from_spec(fiber_box)
    assert hw_fiber.steel is None
    assert hw_fiber.electric is not None

    # 4. Tiny zero-thrust steel-framed kiln -> L2x2x1/4 without zero division
    tiny_zero = _empty_spec(
        chambers=(_rect_chamber(0.45, 0.45, 0.5),),
        roofs=(
            RoofSpec(
                "rf",
                ("chamber",),
                "flat",
                None,
                "flat",
                None,
                (),
                None,
                _b(0.5),
                None,
                None,
                None,
                (),
                None,
            ),
        ),
        restraints=(RestraintSpec("r", ("chamber",), "steel-frame", (), None, ()),),
    )
    rep_zero = V2Report(
        id=tiny_zero.id,
        name=tiny_zero.name,
        mode="user",
        statics=V2StaticsReport(
            kind="flat", stands={"cold": None}, numbers={"ring thermal growth, hot": 0.01}
        ),
    )
    hw_tiny = hardware_from_spec(tiny_zero, report=rep_zero)
    assert isinstance(hw_tiny.steel, SteelSizing)
    assert hw_tiny.steel.buckstay_section == "L2×2×1/4"
    assert hw_tiny.steel.tie_rod_diameter_mm == pytest.approx(9.525)

    # 5. Huge thrust exceeding all sections and tie-rods -> upper fallback
    huge_spec = _empty_spec(
        chambers=(_rect_chamber(3.0, 2.0, 2.0),),
        roofs=(_vault_roof(rise=0.3, z_spring=2.0),),
    )
    rep_huge = V2Report(
        id=huge_spec.id,
        name=huge_spec.name,
        mode="user",
        statics=V2StaticsReport(
            kind="arch",
            stands={"cold": True, "hot": True},
            numbers={"most on the frame, hot": 1_000_000.0},
            units={"most on the frame, hot": "N/m"},
        ),
    )
    hw_huge = hardware_from_spec(huge_spec, report=rep_huge)
    assert hw_huge.steel is not None
    assert hw_huge.steel.buckstay_section == "2×C8×11.5"
    assert hw_huge.steel.tie_rod_nominal == "1-1/2 in UNC"
    assert hw_huge.steel.buckstay_count >= 6

    # 6. Round dome with huge hoop tension -> largest band fallback
    round_ch = ChamberSpec(
        name="chamber",
        plan="circle",
        length=None,
        width=None,
        diameter=_b(3.0),
        sides=None,
        x_from=None,
        x_centre=_b(0.0),
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(2.0),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    round_dome = _empty_spec(
        chambers=(round_ch,),
        roofs=(
            RoofSpec(
                "dome",
                ("chamber",),
                "dome",
                None,
                "dome-on-round-plan",
                None,
                (),
                _b(0.6),
                _b(2.6),
                None,
                None,
                None,
                (),
                None,
            ),
        ),
    )
    rep_round_huge = V2Report(
        id=round_dome.id,
        name=round_dome.name,
        mode="user",
        statics=V2StaticsReport(
            kind="dome",
            stands={"cold": True, "hot": True},
            numbers={"springing push, hot": 200_000.0},
            units={"springing push, hot": "N/m"},
        ),
    )
    hw_round = hardware_from_spec(round_dome, report=rep_round_huge)
    assert hw_round.steel is not None
    assert isinstance(hw_round.steel.bands, SteelBandSizing)
    assert hw_round.steel.bands.section == "1/2×6 in flat bar"
    assert hw_round.steel.bands.count >= 4


def test_electric_sizing_variants() -> None:
    ch = _rect_chamber(0.6, 0.6, 0.6)
    flat = RoofSpec(
        "rf",
        ("chamber",),
        "flat",
        None,
        "flat",
        None,
        (),
        None,
        _b(0.6),
        None,
        None,
        None,
        (),
        None,
    )

    # 1. Explicit current + unknown alloy fallback + 3-phase inferred from P/(V*I)
    el_curr = _empty_spec(
        chambers=(ch,),
        roofs=(flat,),
        elements=(
            ElementsSpec(
                "el", (("chamber", "left"),), None, None, _b(240.0), _b(40.0), None, "unknown-alloy"
            ),
        ),
    )
    hw_curr = hardware_from_spec(el_curr)
    assert isinstance(hw_curr.electric, ElectricSizing)
    assert hw_curr.electric.alloy_id == "kanthal-a1"
    assert math.isclose(hw_curr.electric.power_w, 9600.0)
    assert hw_curr.electric.breaker_amps == 50

    # 2. Explicit breaker + normalized alloy name + 3-phase
    el_brk = _empty_spec(
        chambers=(ch,),
        roofs=(flat,),
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"), ("chamber", "right")),
                _b(2.0),
                None,
                _b(208.0),
                None,
                _b(50.0),
                "Kanthal APM",
            ),
        ),
    )
    hw_brk = hardware_from_spec(el_brk, phases=3)
    assert hw_brk.electric is not None
    assert hw_brk.electric.alloy_id == "kanthal-apm"
    assert hw_brk.electric.phases == 3
    assert hw_brk.electric.element_count % 3 == 0

    # 3. Missing power/current/breaker + missing volume + invalid voltage override
    el_min = _empty_spec(
        elements=(
            ElementsSpec(
                "el", (("chamber", "left"),), None, None, None, None, None, "nikrothal-80"
            ),
        )
    )
    hw_min = hardware_from_spec(el_min, voltage_v=-10.0)
    assert hw_min.electric is not None
    assert hw_min.electric.voltage_v == 240.0
    assert hw_min.electric.power_w == 4800.0
    assert hw_min.electric.alloy_id == "nikrothal-80"

    # 4. Very large power exceeding 400 A breaker and 500 kcmil wire, inferred 3-phase
    el_huge = _empty_spec(
        chambers=(ch,),
        roofs=(flat,),
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"),),
                None,
                _b(200_000.0),
                _b(240.0),
                _b(481.0),
                None,
                "kanthal-d",
            ),
        ),
    )
    hw_huge = hardware_from_spec(el_huge)
    assert hw_huge.electric is not None
    assert hw_huge.electric.phases == 3
    assert hw_huge.electric.breaker_amps >= 600
    assert hw_huge.electric.supply_awg == "500 kcmil+"


def test_gas_sizing_variants() -> None:
    ch = _rect_chamber(1.0, 0.8, 0.9)
    rf = _vault_roof()

    # 1. Library venturi burner via burners_input_from_spec + cold ambient 0 F vs 60 F
    spec_lib = _empty_spec(
        chambers=(ch,),
        roofs=(rf,),
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _b(2.0), None, _b(68_947.57), (), "propane", "GACO MR750"
            ),
        ),
    )
    hw_cold = hardware_from_spec(spec_lib, ambient_temp_f=0.0)
    hw_warm = hardware_from_spec(spec_lib, ambient_temp_f=60.0)
    assert isinstance(hw_cold.gas, GasSupplySizing)
    assert hw_warm.gas is not None
    assert hw_cold.gas.cylinders_100lb is not None
    assert hw_warm.gas.cylinders_100lb is not None
    assert hw_cold.gas.cylinders_100lb > hw_warm.gas.cylinders_100lb
    assert hw_cold.gas.recommended_tank_gallons is not None

    # 2. Normalized model name ("MR 750") with out-of-range pressure clamped
    spec_clamp = _empty_spec(
        chambers=(ch,),
        roofs=(rf,),
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _b(2.0), None, _b(500_000.0), (), "propane", "MR 750"
            ),
        ),
    )
    hw_clamp = hardware_from_spec(spec_clamp)
    assert hw_clamp.gas is not None
    assert hw_clamp.gas.burner_model == "GACO MR750"
    assert any("Clamped manifold pressure" in n for n in hw_clamp.gas.notes)

    # 3. Power burner MB700 + huge count exceeding 1000-gal tank
    spec_pwr = _empty_spec(
        chambers=(ch,),
        roofs=(rf,),
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec("b", "chamber", "power", _b(3.0), None, None, (), "propane", "MB700"),
        ),
    )
    hw_pwr = hardware_from_spec(spec_pwr, ambient_temp_f=0.0)
    assert hw_pwr.gas is not None
    assert hw_pwr.gas.burner_type == "power"
    assert hw_pwr.gas.recommended_tank_gallons == 1000
    assert any("1000-gal" in n for n in hw_pwr.gas.notes)
    assert hw_pwr.gas.nfpa54_pipe_size is not None
    assert hw_pwr.gas.recommended_orifice is not None
    assert any("AFS-222-112" in n for n in hw_pwr.gas.notes)
    assert "nfpa54_pipe_size" in hw_pwr.gas.to_dict()
    assert "recommended_orifice" in hw_pwr.gas.to_dict()

    # High-temperature A36 steel derating via v2.codes
    hot_arch = load_spec(DEFAULT_DESIGN2_DIR / "kahler-salt.yaml")
    hw_hot = hardware_from_spec(hot_arch, steel_temp_c=550.0)
    assert hw_hot.steel is not None
    assert hw_hot.steel.yield_factor == pytest.approx(steel_yield_factor(550.0), rel=1e-4)
    assert hw_hot.steel.yield_factor < 1.0
    assert any("EN 1993-1-2" in n for n in hw_hot.steel.notes)
    assert "yield_factor" in hw_hot.steel.to_dict()
    assert allowable_binding_stress_pa(200.0) == pytest.approx(
        min(HWI_ALLOWABLE_PA, 58_000.0 * 6_894.757_293_168_361 / 5.0)
    )
    assert allowable_binding_stress_pa(1250.0) == 0.0
    assert size_orifice_drill(75_000.0, 8.0, "natural_gas").drill_name
    assert select_nfpa54_pipe(200_000.0, 20.0, "propane", "11_wc") in ("1/2", "3/4")
    assert check_forced_air_blower(300_000.0, 2).required_air_cfm > 0.0

    # 4. Natural gas with unknown pressure fallback + explicit rating fallback
    spec_ng = _empty_spec(
        chambers=(ch,),
        roofs=(rf,),
        fuels=(FuelSpec("ng", "natural-gas", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _b(2.0), None, _b(200_000.0), (), "ng", "GACO MR100"
            ),
        ),
    )
    hw_ng = hardware_from_spec(spec_ng)
    assert hw_ng.gas is not None
    assert hw_ng.gas.fuel_kind == "natural_gas"
    assert hw_ng.gas.cylinders_100lb is None
    assert hw_ng.gas.recommended_tank_gallons is None

    # 5. Unknown burner model + no chambers (fallback 100,000 BTU/hr)
    spec_unk = _empty_spec(
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec("b", "chamber", "venturi", _b(2.0), None, None, (), "propane", "CustomX"),
        ),
    )
    hw_unk = hardware_from_spec(spec_unk)
    assert hw_unk.gas is not None
    assert hw_unk.gas.total_btu_hr == pytest.approx(100_000.0)
    assert any("not in data/gas.yaml" in n for n in hw_unk.gas.notes)

    # 6. Hybrid electric + gas kiln
    hybrid = load_spec(DEFAULT_DESIGN2_DIR / "pnw-hybrid-crossdraft.yaml")
    hw_hyb = hardware_from_spec(hybrid)
    assert hw_hyb.firing_kind == "hybrid"
    assert hw_hyb.electric is not None
    assert hw_hyb.gas is not None


def test_dxf_entities_and_edge_cases() -> None:
    with pytest.raises(ValueError, match="unsupported DXF units"):
        build_plan_dxf(_empty_spec(), units="metric_bad")  # type: ignore[arg-type]

    # Empty spec DXF
    empty_dxf = build_plan_dxf(_empty_spec())
    assert "NO RESOLVED GEOMETRY" in empty_dxf
    assert empty_dxf.rstrip().endswith("EOF")

    # Writer guard checks
    w = _DxfWriter()
    w.circle("0", 0.0, 0.0, 0.0)
    w.arc("0", 0.0, 0.0, 0.0, 0.0, 90.0)
    w.polyline("0", [(0.0, 0.0)])
    w.text("0", 0.0, 0.0, "  \n ", 10.0)
    assert w.entities == []
    assert w.extents() == (0.0, 0.0, 100.0, 100.0)

    # Rich spec with firebox, bag wall, chimney, catenary/vault roof, circle chamber
    rich_circle = _empty_spec(
        id="round-dxf",
        name="Round\nKiln",
        chambers=(
            ChamberSpec(
                name="chamber",
                plan="circle",
                length=None,
                width=None,
                diameter=_b(1.2),
                sides=None,
                x_from=None,
                x_centre=_b(0.0),
                y_centre=_b(0.0),
                z_floor=_b(0.0),
                z_top=_b(1.0),
                stations=(),
                floor_surface=None,
                floor_thickness=None,
                floor_below=(),
                walls=(
                    LiningSpec(
                        "wall",
                        ("wall",),
                        None,
                        None,
                        _b(0.1143),
                        (LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), None, None),),
                        None,
                        None,
                    ),
                ),
                within=(),
                holds=None,
                volume=None,
            ),
        ),
        roofs=(
            RoofSpec(
                "dome",
                ("chamber",),
                "dome",
                None,
                "dome-on-round-plan",
                None,
                (SpringingSpec("s", "wall", _b(1.0)),),
                _b(0.3),
                _b(1.3),
                None,
                _b(0.1143),
                None,
                (),
                None,
            ),
        ),
        fireboxes=(
            FireboxSpec(
                "fb",
                ("chamber",),
                "main",
                "outside",
                None,
                (),
                "along",
                (),
                _b(0.4),
                _b(0.3),
                None,
                _b(0.4),
                _b(-1.0),
                None,
                _b(0.0),
                _b(0.0),
                _b(0.4),
                None,
                None,
                None,
                (),
            ),
        ),
        bag_walls=(
            BagWallSpec(
                "bw",
                "chamber",
                _b(0.1),
                _b(0.5),
                "bag",
                "straight",
                "across",
                None,
                _b(-0.4),
                None,
                _b(-0.3),
                _b(0.3),
                _b(0.0),
                _b(0.5),
                "ifb-k23",
            ),
        ),
        chimneys=(
            ChimneySpec(
                "stack",
                "chamber",
                None,
                "beside",
                "straight",
                _b(0.0),
                _b(3.0),
                _b(3.0),
                (ChimneySectionSpec("s0", None, "circle", None, None, _b(0.25), None, None),),
                (),
                _b(1.4),
                _b(0.0),
            ),
        ),
    )
    dxf_circle = build_plan_dxf(rich_circle, units="metric")
    assert "CIRCLE" in dxf_circle
    assert "ARC" in dxf_circle
    assert "POLYLINE" in dxf_circle
    assert "VERTEX" in dxf_circle
    assert "SEQEND" in dxf_circle
    assert "KILN: Round Kiln" in dxf_circle


def test_builder_branches_and_plan_html_hardware(tmp_path: Path) -> None:
    # Exercise open roof, wood/oil heating, invalid roles, along vault, missing dims
    spec_open = _empty_spec(
        id="open-wood",
        name="Open Wood",
        chambers=(_rect_chamber(1.2, 0.8, 0.9),),
        roofs=(
            RoofSpec(
                "rf",
                ("chamber",),
                "open",
                None,
                None,
                None,
                (),
                None,
                None,
                None,
                None,
                None,
                (),
                None,
            ),
        ),
        fuels=(FuelSpec("wood", "wood", ("chamber",), None, None, None, None),),
        oil_drips=(),
        flues=(
            FlueSpec(
                "fl",
                "channel",
                ("chamber",),
                (),
                "along",
                _b(0.2),
                _b(0.2),
                None,
                None,
                _b(0.04),
                None,
                None,
                _b(0.0),
                _b(0.2),
            ),
        ),
        firing=FiringSpec(
            ("downdraft",),
            "reduction",
            _b(36000.0),
            None,
            (TargetSpec("t", "chamber", None, _b(1553.15), True),),
            (),
            (),
            (),
        ),
        site=SiteSpec(_b(293.15), None, _b(120.0), None, None, None, None, None, None),
    )
    d_open = draft_from_spec(spec_open)
    assert d_open.roof_form == "open"
    assert d_open.draft_kind == "down"
    assert d_open.heating_kind == "wood"
    yml_open = yaml_from_draft(d_open)
    assert parse_design2(yml_open).name == "Open Wood"

    # Oil kiln + along vault + out-of-order layer roles + no layers
    d_oil = BuilderDraft(
        id="oil-along",
        name="Oil Along",
        shape="rectangle",
        length_m=None,
        width_m=None,
        height_m=0.8,
        roof_form="vault",
        roof_profile="unknown-prof",
        roof_spans="along",
        arch_rise_m=None,
        crown_height_m=1.1,
        wall_layers=(),
        crown_layers=(
            BuilderWallLayer("ifb-jm26", 0.1143, "insulation", "ifb-jm26"),
            BuilderWallLayer("ifb-k23", 0.0635, "ring", "ifb-k23"),  # out of order -> role skipped
            BuilderWallLayer("ifb-k23", -0.1, None, None),  # negative -> skipped
        ),
        heating_kind="oil",
        fuel_kind=None,
        chimney_height_m=None,
        chimney_width_m=0.25,
        chimney_depth_m=0.25,
        chimney_shape="rectangle",
        target_cone=None,
        target_temp_c=1250.0,
        firing_time_hr=10.0,
        atmosphere="neutral",
    )
    yml_oil = yaml_from_draft(d_oil)
    p_oil = tmp_path / "oil.yaml"
    p_oil.write_text(yml_oil, encoding="utf-8")
    loaded_oil = load_spec(p_oil)
    assert loaded_oil.roofs[0].spans == "along"

    # Explicit hardware rendering in build_plan_html (circular bands + electric + gas + solid)
    hw_bands_gas = V2HardwareSizing(
        id="x",
        name="X",
        firing_kind="gas",
        steel=SteelSizing(
            restraint_kind="circular_bands",
            thrust_n_per_m=1200.0,
            buckstay_section=None,
            buckstay_count=0,
            buckstay_spacing_m=None,
            tie_rod_diameter_mm=None,
            tie_rod_nominal=None,
            tie_rod_tension_n=0.0,
            tie_rod_count=0,
            bands=SteelBandSizing(3, 50.8, 6.35, 900.0, "1/4×2 in flat bar"),
            allowable_stress_mpa=82.7,
        ),
        gas=GasSupplySizing(
            fuel_kind="propane",
            burner_model="GACO MR750",
            burner_type="venturi",
            burner_count=2,
            rated_btu_hr_each=72000.0,
            total_btu_hr=144000.0,
            manifold_pressure_psi=10.0,
            manifold_pressure_in_wc=276.8,
            ambient_temp_f=40.0,
            cylinder_capacity_btu_hr=61500.0,
            cylinders_100lb=3,
            recommended_tank_gallons=120,
            tank_capacity_btu_hr=247680.0,
        ),
    )
    html_bg = build_plan_html(spec_open, hardware=hw_bands_gas)
    assert "Circular Bands" in html_bg
    assert "100 lb Cylinders" in html_bg
    assert "ASME Tank" in html_bg
    assert "1/4×2 in flat bar" in html_bg

    # Oil drip detection in _heating_from_spec
    oil_spec = _empty_spec(oil_drips=(OilDripSpec("od", "chamber", None, None, None, None),))
    assert draft_from_spec(oil_spec).heating_kind == "oil"
    assert hardware_from_spec(oil_spec).firing_kind == "oil"


def test_extra_branch_coverage(tmp_path: Path) -> None:
    # 1. Builder: unmatched roof.over, unknown draft kind, coal solid fuel, z_floor=None
    ch_no_zfloor = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_b(1.0),
        width=_b(0.8),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=None,
        z_top=_b(0.9),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    solid_spec = _empty_spec(
        id="coal-kiln",
        name="Coal Kiln",
        chambers=(ch_no_zfloor,),
        roofs=(
            RoofSpec(
                "rf",
                ("other",),
                "open",
                None,
                None,
                None,
                (),
                None,
                None,
                None,
                None,
                None,
                (),
                None,
            ),
        ),
        fuels=(FuelSpec("coal", "coal", ("chamber",), None, None, None, None),),
        firing=FiringSpec(("unknown-draft",), None, None, None, (), (), (), ()),
    )
    d_solid = draft_from_spec(solid_spec)
    assert d_solid.heating_kind == "solid"
    assert d_solid.draft_kind == "down"
    assert d_solid.height_m == pytest.approx(0.9)

    d_rich = BuilderDraft(
        id="rich-draft",
        name="Rich Draft",
        notes="Custom builder notes",
        shape="rectangle",
        length_m=0.8,
        width_m=0.6,
        height_m=None,
        roof_form="open",
        heating_kind="electric",
        element_count=4,
        element_power_w=9600.0,
        element_voltage_v=240.0,
        element_breaker_a=50.0,
        draft_kind="none",
    )
    yml_rich = yaml_from_draft(d_rich)
    assert "Custom builder notes" in yml_rich
    p_rich = tmp_path / "rich.yaml"
    p_rich.write_text(yml_rich, encoding="utf-8")
    loaded_rich = load_spec(p_rich)
    assert loaded_rich.elements[0].breaker is not None

    # 2. Hardware: catenary zero thrust, statics=None, fuels-only gas, normalized mb200,
    #    explicit rating with count=None, in-range Ransome B3 with count=None, negative band.
    cat_spec = _empty_spec(
        chambers=(_rect_chamber(1.0, 1.0, 0.0),),
        roofs=(_vault_roof(profile="catenary", rise=1.1, z_spring=0.0),),
    )
    rep_cat_zero = V2Report(
        id=cat_spec.id,
        name=cat_spec.name,
        mode="user",
        statics=V2StaticsReport(
            kind="catenary arch",
            stands={"cold": True, "hot": True},
            numbers={"least peak push on the walls, hot": 0.0},
        ),
    )
    hw_cat = hardware_from_spec(cat_spec, report=rep_cat_zero)
    assert hw_cat.steel is not None
    assert any("catenary" in n.lower() for n in hw_cat.steel.notes)

    rep_no_statics = V2Report(id="no-st", name="No Statics", mode="user", statics=None)
    assert hardware_from_spec(solid_spec, report=rep_no_statics).steel is None

    fuels_only_gas = _empty_spec(
        chambers=(_rect_chamber(0.8, 0.8, 0.8),),
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
    )
    assert hardware_from_spec(fuels_only_gas, report=rep_no_statics).gas is not None

    mb_norm = _empty_spec(
        chambers=(_rect_chamber(0.8, 0.8, 0.8),),
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec("b", "chamber", "power", _b(1.0), None, None, (), "propane", "mb 200"),
        ),
    )
    hw_mb = hardware_from_spec(mb_norm, report=rep_no_statics)
    assert hw_mb.gas is not None
    assert hw_mb.gas.burner_model == "MB200"

    rating_no_cnt = _empty_spec(
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec("b", "chamber", "venturi", None, _b(20_000.0), None, (), "propane", None),
        ),
    )
    hw_rnc = hardware_from_spec(rating_no_cnt, report=rep_no_statics)
    assert hw_rnc.gas is not None
    assert hw_rnc.gas.burner_count == 2

    in_range_no_cnt = _empty_spec(
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", None, None, _b(68_947.57), (), "propane", "Ransome B3"
            ),
        ),
    )
    hw_ir = hardware_from_spec(in_range_no_cnt, report=rep_no_statics)
    assert hw_ir.gas is not None
    assert hw_ir.gas.burner_model == "Ransome B3"

    # 3. Plans HTML with natural gas (no cylinders/tank and no pressure)
    hw_ng_html = V2HardwareSizing(
        id="ng",
        name="NG Kiln",
        firing_kind="gas",
        steel=None,
        electric=None,
        gas=GasSupplySizing(
            fuel_kind="natural_gas",
            burner_model=None,
            burner_type="venturi",
            burner_count=2,
            rated_btu_hr_each=50_000.0,
            total_btu_hr=100_000.0,
            manifold_pressure_psi=None,
            manifold_pressure_in_wc=None,
            ambient_temp_f=40.0,
            cylinder_capacity_btu_hr=None,
            cylinders_100lb=None,
            recommended_tank_gallons=None,
            tank_capacity_btu_hr=None,
        ),
    )
    html_ng = build_plan_html(solid_spec, report=rep_no_statics, hardware=hw_ng_html)
    assert "100,000 BTU/hr" in html_ng
    assert "100 lb Cylinders" not in html_ng

    # DXF includes Front / Transverse Section (Y-Z), tapered chimney, flues, and openings
    from kilndesigner.v2.spec import OpeningSpec

    full_dxf_spec = _empty_spec(
        chambers=(_rect_chamber(1.0, 0.8, 0.8),),
        roofs=(
            RoofSpec(
                "r",
                ("chamber",),
                "vault",
                None,
                "circular",
                "across",
                (),
                _b(0.2),
                _b(1.0),
                None,
                None,
                None,
                (),
                None,
            ),
        ),
        chimneys=(
            ChimneySpec(
                "c",
                "chamber",
                None,
                None,
                "tapered",
                _b(0.0),
                _b(2.5),
                _b(2.5),
                (ChimneySectionSpec("s", None, "rectangle", _b(0.4), _b(0.4), None, None, None),),
                (),
            ),
        ),
        flues=(
            FlueSpec(
                "f",
                "duct",
                ("chamber",),
                (),
                "x",
                _b(0.2),
                _b(0.2),
                _b(0.3),
                None,
                None,
                _b(0.4),
                None,
                _b(0.0),
                _b(0.2),
            ),
        ),
        openings=(
            OpeningSpec(
                name="door",
                role="door",
                also=(),
                host="chamber",
                face="front",
                joins=(),
                shape="rectangle",
                width=_b(0.4),
                height=_b(0.6),
                length=None,
                diameter=None,
                area=None,
                total_area=None,
                count=None,
                x=None,
                y=None,
                z=_b(0.3),
                z_point=None,
                z_foot=_b(0.0),
                behaviour=None,
                closure=None,
                states=(),
            ),
        ),
    )
    dxf_txt = build_plan_dxf(full_dxf_spec)
    assert "FRONT / TRANSVERSE SECTION (Y-Z)" in dxf_txt
    assert "WIDTH Y:" in dxf_txt
    assert "POLYLINE" in dxf_txt
    svg_html = build_plan_html(full_dxf_spec, report=rep_no_statics)
    assert "<polygon" in svg_html
    assert "<rect" in svg_html

    from kilndesigner.v2.resolve import resolve_spec
    from kilndesigner.v2.spec import reference_specs

    bidai_res = resolve_spec(reference_specs()["bidai"])
    bidai_dxf = build_plan_dxf(bidai_res.spec, choices=bidai_res.choices)
    assert "SUBSTRUCTURE" in bidai_dxf
    assert "EARTH" in bidai_dxf
    assert "SETTINGS" in bidai_dxf
    assert "OPENINGS" in bidai_dxf


def test_groundhog_and_door_bagwall_firebox_builder_roundtrip(tmp_path: Path) -> None:
    from kilndesigner.v2.geometry import geometry_preview_from_spec
    from kilndesigner.v2.heat.from_spec import geometry_summary_from_spec
    from kilndesigner.v2.resolve import resolve_spec
    from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec

    # Groundhog-basic has zero sidewall (arch springs from floor): round-trip volume error < 5%
    gh_orig = resolve_spec(load_spec(DEFAULT_DESIGN2_DIR / "groundhog-basic.yaml")).spec
    gh_draft = draft_from_spec(gh_orig)
    assert gh_draft.height_m == pytest.approx(0.0, abs=1e-6)
    gh_yaml = yaml_from_draft(gh_draft)
    gh_file = tmp_path / "groundhog_rt.yaml"
    gh_file.write_text(gh_yaml, encoding="utf-8")
    gh_rt = resolve_spec(load_spec(gh_file)).spec
    v0 = geometry_summary_from_spec(gh_orig).volume
    v1 = geometry_summary_from_spec(gh_rt).volume
    assert abs(v1 - v0) / v0 < 0.05

    # Door opening, bag wall, and firebox round-trip cleanly
    rich_draft = BuilderDraft(
        id="wood-bag-door",
        name="Wood Crossdraft With Bag Wall",
        shape="rectangle",
        length_m=1.4,
        width_m=0.9,
        height_m=0.9,
        roof_form="vault",
        roof_profile="circular-segment",
        arch_rise_m=0.22,
        wall_layers=(
            BuilderWallLayer(
                material="firebrick-medium-duty-smithfield",
                thickness_m=0.23,
                library="firebrick-medium-duty-smithfield",
            ),
        ),
        crown_layers=(
            BuilderWallLayer(
                material="firebrick-medium-duty-smithfield",
                thickness_m=0.23,
                library="firebrick-medium-duty-smithfield",
            ),
        ),
        heating_kind="wood",
        fuel_kind="wood",
        draft_kind="cross",
        door_width_m=0.55,
        door_height_m=0.75,
        bag_wall_height_m=0.65,
        bag_wall_thickness_m=0.114,
        firebox_width_m=0.60,
        firebox_length_m=0.45,
    )
    rt_yaml = yaml_from_draft(rich_draft)
    rt_file = tmp_path / "wood_bag_rt.yaml"
    rt_file.write_text(rt_yaml, encoding="utf-8")
    rt_spec = load_spec(rt_file)
    rt_draft = draft_from_spec(rt_spec)
    assert rt_draft.door_width_m == pytest.approx(0.55, rel=1e-3)
    assert rt_draft.bag_wall_height_m == pytest.approx(0.65, rel=1e-3)
    assert rt_draft.firebox_length_m == pytest.approx(0.45, rel=1e-3)
    prev = geometry_preview_from_spec(rt_spec)
    assert len(prev.bag_walls) == 1
    assert any(op.kind == "door" for op in prev.openings)

    # Coal / solid-fuel kilns preserve heating_kind="solid" and fuel_kind="coal"
    coal_orig = load_spec(DEFAULT_DESIGN2_DIR / "singh-coal.yaml")
    coal_draft = draft_from_spec(coal_orig)
    assert coal_draft.heating_kind == "solid"
    assert coal_draft.fuel_kind == "coal"
    coal_default_fk = BuilderDraft(
        id="solid-default",
        name="Solid Default",
        shape="circle",
        diameter_m=1.5,
        height_m=1.2,
        roof_form="dome",
        heating_kind="solid",
        fuel_kind=None,
        draft_kind="down",
    )
    coal_yaml = yaml_from_draft(coal_default_fk)
    coal_file = tmp_path / "coal_rt.yaml"
    coal_file.write_text(coal_yaml, encoding="utf-8")
    coal_rt = load_spec(coal_file)
    assert coal_rt.fuels[0].fuel_kind == "coal"


def test_builder_castable_roundtrip_and_us_unit_yaml(tmp_path: Path) -> None:
    from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec

    # 1. Castable mixes, layer.mix, and construction="cast" round-trip losslessly
    diy_spec = load_spec(DEFAULT_DESIGN2_DIR / "example-diy-castable-test-kiln.yaml")
    diy_draft = draft_from_spec(diy_spec)
    assert "diy-hot-face" in diy_draft.mixes
    assert "diy-backup" in diy_draft.mixes
    assert diy_draft.wall_layers[0].mix == "diy-hot-face"
    assert diy_draft.wall_layers[0].construction == "cast"

    diy_yaml = yaml_from_draft(diy_draft)
    diy_file = tmp_path / "diy_rt.yaml"
    diy_file.write_text(diy_yaml, encoding="utf-8")
    diy_rt = load_spec(diy_file)
    assert {m.id for m in diy_rt.mixes} == {"diy-hot-face", "diy-backup"}
    assert diy_rt.chambers[0].walls[0].layers[0].mix == "diy-hot-face"
    assert diy_rt.chambers[0].walls[0].layers[0].library is None
    assert diy_rt.chambers[0].walls[0].layers[0].construction == "cast"

    # 2. US unit serialization (in & ft) + studio recipe auto-materialization
    us_in_draft = BuilderDraft(
        id="us-in-kiln",
        name="US Inch Kiln",
        shape="rectangle",
        units="us",
        length_unit="in",
        length_m=36.0 * 0.0254,
        width_m=24.0 * 0.0254,
        height_m=30.0 * 0.0254,
        arch_rise_m=6.0 * 0.0254,
        wall_layers=(
            BuilderWallLayer(
                material="studio-insulating-crushed-k26",
                thickness_m=4.5 * 0.0254,
                mix="studio-insulating-crushed-k26",
                construction="cast",
            ),
        ),
        heating_kind="gas",
        fuel_kind="propane",
        burner_rating_w=100_000.0 / 3.412141633,
        burner_pressure_pa=11.0 * 249.0889,
        target_cone="10",
        target_temp_c=(2345.0 - 32.0) * 5.0 / 9.0,
        ambient_temp_c=(70.0 - 32.0) * 5.0 / 9.0,
    )
    us_in_yaml = yaml_from_draft(us_in_draft)
    assert "36 in" in us_in_yaml
    assert "4.5 in" in us_in_yaml
    assert "2345 degF" in us_in_yaml
    assert "BTU/hour" in us_in_yaml
    assert "inch_H2O" in us_in_yaml
    assert "studio-insulating-crushed-k26:" in us_in_yaml
    us_in_file = tmp_path / "us_in.yaml"
    us_in_file.write_text(us_in_yaml, encoding="utf-8")
    us_in_spec = load_spec(us_in_file)
    assert us_in_spec.chambers[0].length is not None
    assert us_in_spec.chambers[0].length.point == pytest.approx(36.0 * 0.0254, abs=1e-4)
    assert us_in_spec.chambers[0].walls[0].layers[0].thickness is not None
    assert us_in_spec.chambers[0].walls[0].layers[0].thickness.point == pytest.approx(
        4.5 * 0.0254, abs=1e-4
    )

    us_ft_draft = BuilderDraft(
        id="us-ft-kiln",
        name="US Foot Kiln",
        shape="rectangle",
        units="us",
        length_unit="ft",
        length_m=3.0 * 0.3048,
        width_m=2.0 * 0.3048,
        height_m=2.5 * 0.3048,
        wall_layers=(
            BuilderWallLayer(
                material="ifb-k23",
                thickness_m=4.5 * 0.0254,
                library="ifb-k23",
            ),
        ),
        heating_kind="gas",
        fuel_kind="propane",
    )
    us_ft_yaml = yaml_from_draft(us_ft_draft)
    assert "3 ft" in us_ft_yaml
    assert "4.5 in" in us_ft_yaml
    us_ft_file = tmp_path / "us_ft.yaml"
    us_ft_file.write_text(us_ft_yaml, encoding="utf-8")
    us_ft_spec = load_spec(us_ft_file)
    assert us_ft_spec.chambers[0].length is not None
    assert us_ft_spec.chambers[0].length.point == pytest.approx(3.0 * 0.3048, abs=1e-4)
