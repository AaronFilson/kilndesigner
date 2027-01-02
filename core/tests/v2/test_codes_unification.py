"""Tests for unified engineering codes shared across ``kilndesigner.v2`` and ``resolved``."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path

import pytest

from kilndesigner.resolved import (
    box_electric,
    box_electric_report,
    box_gas,
    box_gas_report,
    updraft_box,
    updraft_report,
)
from kilndesigner.resolved.build import load
from kilndesigner.resolved.doors import (
    HingedDoorSpec,
    check_hinged_door,
)
from kilndesigner.resolved.steel import angle
from kilndesigner.thermal.concrete import concrete_cp
from kilndesigner.v2 import codes
from kilndesigner.v2.codes import (
    A36_FY_PA,
    DENSE_BRICK_THRESHOLD_KG_M3,
    NEC_CONDUCTORS,
    SLURRY_CLAY_PARTS,
    SLURRY_DRY_KG_PER_M2,
    SLURRY_GROG_PARTS,
    STANDARD_BREAKERS,
    ZINC_MELT_C,
    BrickedDoorSetback,
    HingedDoorMechanics,
    NecBranchCircuit,
    SlabSpallingCheck,
    check_bricked_door_setback,
    check_hinged_door_mechanics,
    evaluate_slab_spalling,
    size_nec_branch_circuit,
    steel_yield_factor,
)
from kilndesigner.v2.hardware import hardware_from_spec
from kilndesigner.v2.openings_hybrid import door_headers_from_spec
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    BurnersSpec,
    ChamberSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OpeningSpec,
    ShellSpec,
    load_spec,
)

ROOT = Path(__file__).resolve().parents[3]
SRC_V2 = ROOT / "core" / "src" / "kilndesigner" / "v2"
EXAMPLES_RESOLVED = ROOT / "examples" / "resolved"


def _b(val: float) -> Band:
    return Band(lo=val, hi=val, nominal=val)


def _empty_spec(**overrides: object) -> KilnSpec:
    defaults: dict[str, object] = {
        "id": "codes-test-kiln",
        "name": "Codes Test Kiln",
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
    return KilnSpec(**defaults)  # type: ignore[arg-type]


def _chamber(wall_mat: str = "ifb-k23", wall_t: float = 0.1143, z_top: float = 1.6) -> ChamberSpec:
    return ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_b(1.0),
        width=_b(0.8),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(z_top),
        stations=(),
        floor_surface="flat",
        floor_thickness=_b(0.1143),
        floor_below=(),
        walls=(
            LiningSpec(
                name="all",
                faces=("all",),
                z_from=_b(0.0),
                z_to=_b(z_top),
                total_thickness=_b(wall_t),
                layers=(LayerSpec(wall_mat, wall_mat, None, _b(wall_t), "face", None),),
                backing_by=None,
                backing_part=None,
            ),
        ),
        within=(),
        holds="ware",
        volume=None,
    )


def test_codes_module_is_pure_python_no_occ_or_resolved() -> None:
    tree = ast.parse((SRC_V2 / "codes.py").read_text(encoding="utf-8"))
    forbidden = (
        "build123d",
        "OCP",
        "kilndesigner.resolved",
        "kilndesigner.results",
        "kilndesigner_cli",
        "kilndesigner_api",
        "kilndesigner_worker",
        "kilndesigner_mcp",
        "duckdb",
        "pyarrow",
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            assert not node.module.startswith(forbidden)


def test_nec_branch_circuit_sizing_and_edge_cases() -> None:
    assert STANDARD_BREAKERS[0] == 15
    assert STANDARD_BREAKERS[-1] == 400
    assert NEC_CONDUCTORS[0] == ("14 AWG", 15.0)
    assert NEC_CONDUCTORS[-1] == ("500 kcmil", 380.0)

    # Single-phase 11,520 W at 240 V -> 48 A line, 60 A continuous -> 60 A breaker, 4 AWG Cu (70 A)
    c1 = size_nec_branch_circuit(11_520.0, 240.0, phase=1)
    assert isinstance(c1, NecBranchCircuit)
    assert c1.line_current_a == pytest.approx(48.0)
    assert c1.continuous_current_a == pytest.approx(60.0)
    assert c1.breaker_amps == 60
    assert c1.conductor_awg == "4 AWG"
    assert c1.conductor_ampacity_a == pytest.approx(70.0)
    assert json.dumps(c1.to_dict(), allow_nan=False)

    # Three-phase 24,000 W at 208 V
    c3 = size_nec_branch_circuit(24_000.0, 208.0, phase=3)
    expected_line = 24_000.0 / (math.sqrt(3.0) * 208.0)
    assert c3.line_current_a == pytest.approx(expected_line)
    assert c3.continuous_current_a == pytest.approx(expected_line * 1.25)
    assert c3.breaker_amps == 90
    assert c3.conductor_awg == "2 AWG"

    # Oversized load exceeding 400 A breaker table and 500 kcmil conductor table
    c_big = size_nec_branch_circuit(100_000.0, 240.0, phase=1)
    assert c_big.breaker_amps >= 500
    assert c_big.breaker_amps % 50 == 0
    assert c_big.conductor_awg == "500 kcmil+"
    assert c_big.conductor_ampacity_a is None

    # Input validation
    with pytest.raises(ValueError, match="power_w"):
        size_nec_branch_circuit(0.0, 240.0)
    with pytest.raises(ValueError, match="voltage_v"):
        size_nec_branch_circuit(5000.0, -240.0)
    with pytest.raises(ValueError, match="phase"):
        size_nec_branch_circuit(5000.0, 240.0, phase=2)


def test_evaluate_slab_spalling_all_branches() -> None:
    na = evaluate_slab_spalling(180.0, is_concrete_slab=False)
    assert isinstance(na, SlabSpallingCheck)
    assert na.spalling_risk == "not_applicable"
    assert na.concrete_cp_j_kg_k is None
    assert na.air_gap_recommended is False
    assert json.dumps(na.to_dict(), allow_nan=False)

    low = evaluate_slab_spalling(85.0, moisture_pct=3.0)
    assert low.spalling_risk == "none"
    assert low.air_gap_recommended is False
    assert low.clamped is False
    assert low.concrete_cp_j_kg_k == pytest.approx(concrete_cp(85.0, 3.0))

    mid = evaluate_slab_spalling(150.0, moisture_pct=3.0)
    assert mid.spalling_risk == "caution"
    assert mid.air_gap_recommended is True
    assert mid.concrete_cp_j_kg_k == pytest.approx(concrete_cp(150.0, 3.0))
    assert any("100–200 °C" in n for n in mid.notes)

    high = evaluate_slab_spalling(260.0, moisture_pct=2.0)
    assert high.spalling_risk == "high"
    assert high.air_gap_recommended is True
    assert high.concrete_cp_j_kg_k == pytest.approx(concrete_cp(260.0, 2.0))

    clamped_lo = evaluate_slab_spalling(5.0)
    assert clamped_lo.clamped is True
    assert clamped_lo.underside_temp_c == pytest.approx(20.0)

    clamped_hi = evaluate_slab_spalling(1400.0)
    assert clamped_hi.clamped is True
    assert clamped_hi.underside_temp_c == pytest.approx(1200.0)
    assert clamped_hi.spalling_risk == "high"

    with pytest.raises(ValueError, match="EN 1992-1-2"):
        evaluate_slab_spalling(100.0, moisture_pct=12.0)
    with pytest.raises(ValueError, match="finite"):
        evaluate_slab_spalling(math.nan)


def test_hinged_door_mechanics_matches_resolved_doors_and_covers_branches() -> None:
    # Parity check against resolved/doors.py masonry & hinge load math (IFB door)
    ref_sec = angle("L2x2x1/4")
    ref = check_hinged_door(
        HingedDoorSpec(
            door_width_m=0.60,
            door_height_m=0.90,
            door_thickness_m=0.1143,
            door_material="ifb-k23",
            frame_section=ref_sec,
            hinge_count=3,
            hinge_length_m=9.0 * 0.0254,
            hinge_pin_diameter_m=0.75 * 0.0254,
            seal_distance_m=12.0 * 0.0254,
            gasket_thickness_m=0.0127,
        )
    )
    rho = ref.masonry_weight_kg / (0.60 * 0.90 * 0.1143)
    pure = check_hinged_door_mechanics(
        0.60,
        0.90,
        0.1143,
        rho,
        hinge_count=3,
        frame_kg_per_m=ref_sec.weight,
        seal_distance_m=12.0 * 0.0254,
        gasket_thickness_m=0.0127,
    )
    assert isinstance(pure, HingedDoorMechanics)
    assert pure.masonry_weight_kg == pytest.approx(ref.masonry_weight_kg, rel=1e-9)
    assert pure.steel_weight_kg == pytest.approx(ref.steel_weight_kg, rel=1e-9)
    assert pure.per_hinge_shear_n == pytest.approx(ref.per_hinge_shear_n or 0.0, rel=1e-9)
    assert pure.per_hinge_moment_force_n == pytest.approx(
        ref.per_hinge_moment_force_n or 0.0, rel=1e-9
    )
    assert pure.hinge_combined_n == pytest.approx(ref.hinge_combined_n or 0.0, rel=1e-9)
    assert pure.pin_allowable_shear_pa == pytest.approx(0.40 * A36_FY_PA)
    assert pure.hard_brick_warning is False
    assert pure.seal_distance_ok is True
    assert pure.status == "pass"
    assert any("gasket" in n.lower() for n in pure.notes)
    assert json.dumps(pure.to_dict(), allow_nan=False)

    # Dense firebrick warning + mid seal distance note + double leaf + custom weld length
    dense = check_hinged_door_mechanics(
        1.20,
        1.00,
        0.1143,
        DENSE_BRICK_THRESHOLD_KG_M3 + 400.0,
        hinge_count=4,
        double_leaf=True,
        seal_distance_m=6.0 * 0.0254,
        weld_length_m=0.10,
        steel_temp_c=550.0,
    )
    assert dense.hard_brick_warning is True
    assert dense.seal_distance_ok is False
    assert dense.yield_factor_ky == pytest.approx(steel_yield_factor(550.0))
    assert dense.pin_allowable_shear_pa == pytest.approx(
        0.40 * A36_FY_PA * steel_yield_factor(550.0)
    )
    assert any("12 in" in n for n in dense.notes)
    assert any("EN 1993-1-2" in n for n in dense.notes)
    assert dense.status in ("warning", "overloaded")

    # Warp zone seal (< 2.5 in) and overloaded pin at 1200 °C
    hot_warp = check_hinged_door_mechanics(
        0.80,
        0.80,
        0.1143,
        550.0,
        seal_distance_m=1.5 * 0.0254,
        steel_temp_c=1200.0,
    )
    assert hot_warp.status == "overloaded"
    assert math.isinf(hot_warp.pin_utilization)
    assert any("2.5 in" in w for w in hot_warp.warnings)

    # Validation errors
    with pytest.raises(ValueError, match="positive"):
        check_hinged_door_mechanics(0.0, 1.0, 0.1, 550.0)
    with pytest.raises(ValueError, match="2 hinges"):
        check_hinged_door_mechanics(0.5, 1.0, 0.1, 550.0, hinge_count=1)
    with pytest.raises(ValueError, match="hinge and weld"):
        check_hinged_door_mechanics(0.5, 1.0, 0.1, 550.0, hinge_pin_diameter_m=0.0)
    with pytest.raises(ValueError, match="non-negative"):
        check_hinged_door_mechanics(0.5, 1.0, 0.1, 550.0, frame_kg_per_m=-1.0)
    with pytest.raises(ValueError, match="weld_length_m"):
        check_hinged_door_mechanics(0.5, 1.0, 0.1, 550.0, weld_length_m=0.0)


def test_bricked_door_setback_and_slurry() -> None:
    ok = check_bricked_door_setback(
        0.80, 1.00, 0.1143, jamb_thickness_m=0.1143, density_kg_m3=550.0
    )
    assert isinstance(ok, BrickedDoorSetback)
    assert ok.setback_adequate is True
    assert ok.area_m2 == pytest.approx(0.80)
    expected_dry = 0.80 * SLURRY_DRY_KG_PER_M2
    assert ok.slurry_dry_kg == pytest.approx(expected_dry)
    assert ok.slurry_clay_kg == pytest.approx(
        expected_dry * SLURRY_CLAY_PARTS / (SLURRY_CLAY_PARTS + SLURRY_GROG_PARTS)
    )
    assert ok.slurry_grog_kg == pytest.approx(
        expected_dry * SLURRY_GROG_PARTS / (SLURRY_CLAY_PARTS + SLURRY_GROG_PARTS)
    )
    assert json.dumps(ok.to_dict(), allow_nan=False)

    shallow = check_bricked_door_setback(
        0.80,
        1.00,
        0.0635,
        jamb_thickness_m=0.1143,
        setback_m=0.050,
        opening_area_reduction_m2=0.10,
    )
    assert shallow.setback_adequate is False
    assert shallow.area_m2 == pytest.approx(0.70)
    assert any("shallower" in n for n in shallow.notes)

    with pytest.raises(ValueError, match="positive"):
        check_bricked_door_setback(-0.5, 1.0, 0.1)
    with pytest.raises(ValueError, match="non-negative"):
        check_bricked_door_setback(0.5, 1.0, 0.1, density_kg_m3=-1.0)
    with pytest.raises(ValueError, match="setback_m"):
        check_bricked_door_setback(0.5, 1.0, 0.1, setback_m=-0.01)


def test_hardware_wires_codes_blower_and_zinc_hazard() -> None:
    # Low-BTU forced burner triggers blower surge warning + Tier-2 interlock note + zinc flag
    spec_forced = _empty_spec(
        chambers=(_chamber(),),
        fuels=(FuelSpec("propane", "propane", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec("b", "chamber", "power", _b(1.0), None, None, (), "propane", "MB100"),
        ),
        shells=(ShellSpec("skin", ("chamber",), "galvanized", "galvanized sheet"),),
    )
    hw_norm = hardware_from_spec(spec_forced, steel_temp_c=150.0)
    assert hw_norm.gas is not None
    assert hw_norm.gas.blower_cfm is not None
    assert hw_norm.gas.blower_cfm > 0.0
    assert hw_norm.gas.blower_static_in_wc is not None
    assert hw_norm.gas.zinc_fume_warning is False
    assert hw_norm.zinc_fume_warning is False
    assert any("AFS-222-112" in n for n in hw_norm.gas.notes)
    assert any("ASCO 8214G030" in n for n in hw_norm.gas.notes)
    assert any(str(ZINC_MELT_C) in n for n in hw_norm.gas.notes)
    assert any("surge" in n.lower() for n in hw_norm.gas.notes)

    hw_hot = hardware_from_spec(
        load_spec(DEFAULT_DESIGN2_DIR / "kahler-salt.yaml"),
        steel_temp_c=450.0,
    )
    assert hw_hot.steel is not None
    assert hw_hot.steel.steel_temp_c == pytest.approx(450.0)
    assert hw_hot.steel.yield_factor_ky == pytest.approx(steel_yield_factor(450.0))
    assert hw_hot.zinc_fume_warning is True
    assert hw_hot.to_dict()["zinc_fume_warning"] is True
    assert hw_hot.steel.to_dict()["steel_temp_c"] == pytest.approx(450.0)
    assert hw_hot.gas is not None
    assert hw_hot.gas.zinc_fume_warning is True


def test_openings_hybrid_populates_door_checks() -> None:
    leaf_layers = LiningSpec(
        name="leaf",
        faces=("front",),
        z_from=None,
        z_to=None,
        total_thickness=_b(0.0762),
        layers=(LayerSpec("ifb-k23", "ifb-k23", None, _b(0.0762), "leaf", None),),
        backing_by=None,
        backing_part=None,
    )
    leaf_known_only = LiningSpec(
        name="leaf2",
        faces=("front",),
        z_from=None,
        z_to=None,
        total_thickness=_b(0.1143),
        layers=(),
        backing_by=None,
        backing_part=None,
    )
    d_hinged = OpeningSpec(
        name="hinged-door",
        role="door",
        also=(),
        host="chamber",
        face="front",
        joins=("outside", "chamber"),
        shape="rectangle",
        width=_b(0.60),
        height=_b(0.90),
        length=None,
        diameter=None,
        area=None,
        total_area=None,
        count=_b(1.0),
        x=None,
        y=None,
        z=_b(0.0),
        z_point="foot",
        z_foot=_b(0.0),
        behaviour="hinged",
        closure="double-hinged",
        states=(),
        leaf=leaf_layers,
    )
    d_bricked = OpeningSpec(
        name="bricked-door",
        role="door",
        also=(),
        host="chamber",
        face="front",
        joins=("outside", "chamber"),
        shape="rectangle",
        width=_b(0.75),
        height=_b(1.0),
        length=None,
        diameter=None,
        area=None,
        total_area=None,
        count=_b(1.0),
        x=None,
        y=None,
        z=_b(0.0),
        z_point="foot",
        z_foot=_b(0.0),
        behaviour=None,
        closure="bricked",
        states=(),
        leaf=leaf_known_only,
    )
    analysis = door_headers_from_spec(
        _empty_spec(chambers=(_chamber(),), openings=(d_hinged, d_bricked))
    )
    assert len(analysis.door_checks) == 2
    assert isinstance(analysis.door_checks[0], HingedDoorMechanics)
    assert isinstance(analysis.door_checks[1], BrickedDoorSetback)
    payload = analysis.to_dict()
    assert len(payload["door_checks"]) == 2
    assert json.dumps(payload, allow_nan=False)


def test_resolved_reports_include_nec_and_slab_spalling() -> None:
    # Box electric report
    be_kiln = load(EXAMPLES_RESOLVED / "example-electric-front-loader.yaml")
    assert isinstance(be_kiln, box_electric.BoxElectricKiln)
    be_rep = box_electric_report.report(be_kiln, box_electric.build(be_kiln), limit_hours=4.0)
    assert be_rep.nec_circuit is not None
    assert be_rep.slab_spalling is not None
    assert any(r.name == "NEC branch circuit" for r in be_rep.rules)
    be_dict = be_rep.to_dict()
    assert "nec_circuit" in be_dict
    assert "slab_spalling" in be_dict
    assert "NEC branch circuit" in be_rep.markdown()
    assert "Concrete slab spalling check" in be_rep.markdown()

    # Updraft box report
    ub_kiln = load(EXAMPLES_RESOLVED / "olsen-50-patent.yaml")
    assert isinstance(ub_kiln, updraft_box.UpdraftBoxKiln)
    ub_rep = updraft_report.report(ub_kiln, updraft_box.build(ub_kiln))
    assert ub_rep.slab_spalling is not None
    assert "slab_spalling" in ub_rep.to_dict()
    assert "Concrete slab spalling check" in ub_rep.markdown()

    # Box gas report
    bg_kiln = load(EXAMPLES_RESOLVED / "kahler-salt.yaml")
    assert isinstance(bg_kiln, box_gas.BoxGasKiln)
    bg_rep = box_gas_report.report(bg_kiln, box_gas.build(bg_kiln))
    if "floor" in bg_rep.loss.parts:
        assert bg_rep.slab_spalling is not None
        assert "slab_spalling" in bg_rep.to_dict()
        assert "Concrete slab spalling check" in bg_rep.markdown()
    else:
        assert bg_rep.slab_spalling is None
        assert "slab_spalling" not in bg_rep.to_dict()

    # Sanity check codes module exports
    assert callable(codes.size_nec_branch_circuit)
