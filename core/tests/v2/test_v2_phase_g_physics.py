"""Tests for Phase G v2 modules: foundation, door headers, hybrid firing, and check sheets."""

from __future__ import annotations

import ast
import concurrent.futures
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml

from kilndesigner.sheet import Check, evaluate, parse
from kilndesigner.thermal.concrete import concrete_cp
from kilndesigner.v2.check_sheets import check_sheets_from_report
from kilndesigner.v2.foundation import FoundationAnalysis, foundation_from_spec
from kilndesigner.v2.geometry import GeometryPreview, geometry_preview_from_spec
from kilndesigner.v2.openings_hybrid import (
    DoorHeaderAnalysis,
    HybridFiringAnalysis,
    door_headers_from_spec,
    hybrid_from_spec,
)
from kilndesigner.v2.report import V2HeatReport, V2Report, design_spec
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    BurnersSpec,
    ChamberSpec,
    ElementsSpec,
    FireboxSpec,
    FiringSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OpeningSpec,
    RoofSpec,
    SiteSpec,
    SpringingSpec,
    TargetSpec,
    load_spec,
)
from kilndesigner.working import Step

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


def _sample_chamber(
    *,
    floor_below: tuple[str, ...] = (),
    floor_layers: tuple[LayerSpec, ...] | None = None,
    wall_layers: tuple[LayerSpec, ...] | None = None,
    length_m: float = 1.2,
    width_m: float = 1.0,
    z_top_m: float | None = 1.4,
    floor_thickness_m: float | None = None,
) -> ChamberSpec:
    default_wall = (LayerSpec("ifb-jm26", "ifb-jm26", None, _b(0.1143), "hot-face", None),)
    default_floor = (LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), "floor", None),)
    f_layers = default_floor if floor_layers is None else floor_layers
    floor_lining = (
        LiningSpec(
            name="floor",
            faces=("floor",),
            z_from=_b(0.0),
            z_to=_b(0.0),
            total_thickness=_b(sum(la.thickness.point for la in f_layers if la.thickness)),
            layers=f_layers,
            backing_by=None,
            backing_part=None,
        )
        if f_layers
        else None
    )
    w_layers = default_wall if wall_layers is None else wall_layers
    return ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_b(length_m),
        width=_b(width_m),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(z_top_m) if z_top_m is not None else None,
        stations=(),
        floor_surface="flat",
        floor_thickness=_b(floor_thickness_m) if floor_thickness_m is not None else None,
        floor_below=floor_below,
        walls=(
            LiningSpec(
                name="all",
                faces=("all",),
                z_from=_b(0.0),
                z_to=_b(z_top_m) if z_top_m is not None else None,
                total_thickness=_b(
                    sum(la.thickness.point for la in w_layers if la.thickness is not None)
                )
                if w_layers
                else None,
                layers=w_layers,
                backing_by=None,
                backing_part=None,
            ),
        ),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lining,
    )


def _target_firing(temp_c: float = 1285.0) -> FiringSpec:
    return FiringSpec(
        draft_kinds=("cross",),
        atmosphere="oxidation",
        time=_b(8.0 * 3600.0),
        time_is="elapsed",
        targets=(TargetSpec("top", "chamber", "10", _b(temp_c + 273.15), True),),
        stages=(),
        settings=(),
        fuel_uses=(),
    )


def _assert_sheets_evaluate_consistently(sheets: list[dict[str, Any]]) -> None:
    for item in sheets:
        chk = Check.model_validate(item)
        env: dict[str, float] = {}
        for cell in chk.cells:
            if cell.expr is not None:
                got = evaluate(parse(cell.expr), env)
                assert cell.value is not None
                assert got == pytest.approx(cell.value, rel=1e-9, abs=1e-12)
                env[cell.symbol] = got
            elif cell.value is not None:
                env[cell.symbol] = cell.value


@pytest.fixture(scope="module")
def loaded_design2() -> list[tuple[Path, bool, KilnSpec]]:
    items: list[tuple[Path, bool, KilnSpec]] = []
    for path in ALL_DESIGN2_FILES:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        is_ref = isinstance(raw, dict) and raw.get("mode") == "reference"
        items.append((path, is_ref, load_spec(path)))
    return items


def test_52_reference_kilns_zero_false_failures_and_all_85_sweep(
    loaded_design2: list[tuple[Path, bool, KilnSpec]],
) -> None:
    assert len(loaded_design2) == 85
    ref_items = [(p, spec) for p, is_ref, spec in loaded_design2 if is_ref]
    assert len(ref_items) == 52

    for path, spec in ref_items:
        report = design_spec(spec)
        found = foundation_from_spec(spec, report=report)
        assert isinstance(found, FoundationAnalysis), path.name
        assert not found.is_concrete_slab, path.name
        assert found.spalling_risk == "not_applicable", path.name
        assert json.dumps(found.to_dict(), allow_nan=False)

        doors = door_headers_from_spec(spec)
        assert isinstance(doors, DoorHeaderAnalysis), path.name
        assert json.dumps(doors.to_dict(), allow_nan=False)

        hyb = hybrid_from_spec(spec, report=report)
        assert hyb is None, path.name

        sheets = check_sheets_from_report(
            spec,
            report,
            foundation=found,
            door_headers=doors,
            hybrid=hyb,
        )
        assert json.dumps(sheets, allow_nan=False)
        _assert_sheets_evaluate_consistently(sheets)
        errors = [s for s in sheets if s["status"] == "error"]
        assert errors == [], f"{path.name} emitted error sheets: {errors}"

    for _path, is_ref, spec in loaded_design2:
        if is_ref:
            continue
        report = design_spec(spec)
        found = foundation_from_spec(spec, report=report)
        doors = door_headers_from_spec(spec)
        hyb = hybrid_from_spec(spec, report=report)
        sheets = check_sheets_from_report(
            spec,
            report,
            foundation=found,
            door_headers=doors,
            hybrid=hyb,
        )
        assert json.dumps(found.to_dict(), allow_nan=False)
        assert json.dumps(doors.to_dict(), allow_nan=False)
        if hyb is not None:
            assert json.dumps(hyb.to_dict(), allow_nan=False)
        assert json.dumps(sheets, allow_nan=False)
        _assert_sheets_evaluate_consistently(sheets)


def test_phase_g_modules_respect_v2_isolation() -> None:
    forbidden_prefixes = (
        "kilndesigner.model",
        "kilndesigner.build",
        "kilndesigner.results",
        "kilndesigner_cli",
        "kilndesigner_api",
        "kilndesigner_worker",
        "kilndesigner_mcp",
        "duckdb",
        "pyarrow",
    )
    for mod_name in ("foundation.py", "openings_hybrid.py", "check_sheets.py"):
        tree = ast.parse((SRC_V2 / mod_name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith(forbidden_prefixes)


def test_foundation_concrete_slab_spalling_tiers_and_cp() -> None:
    # 1. None spalling risk (<= 100 C) via thick insulated floor
    thick_floor = (
        LayerSpec("ifb-k23", "ifb-k23", None, _b(0.2286), "floor", None),
        LayerSpec(
            "calcium-silicate-promasil-1100",
            "calcium-silicate-promasil-1100",
            None,
            _b(0.50),
            "backup",
            None,
        ),
    )
    spec_none = _empty_spec(
        chambers=(_sample_chamber(floor_below=("concrete-slab",), floor_layers=thick_floor),),
        firing=_target_firing(800.0),
    )
    rep_none = design_spec(spec_none)
    f_none = foundation_from_spec(spec_none, report=rep_none, moisture_pct=3.0)
    assert f_none.is_concrete_slab is True
    assert f_none.floor_below == "concrete-slab"
    assert f_none.footprint_m2 is not None
    assert f_none.footprint_m2 > 1.0
    assert f_none.estimated_dead_load_kg is not None
    assert f_none.estimated_dead_load_kg > 100.0
    assert f_none.bearing_pressure_kpa is not None
    assert f_none.bearing_pressure_kpa > 0.0
    assert f_none.underside_temp_c is not None
    assert f_none.underside_temp_c <= 100.0
    assert f_none.spalling_risk == "none"
    assert f_none.air_gap_recommended is False
    assert f_none.concrete_cp_j_kg_k == pytest.approx(concrete_cp(f_none.underside_temp_c, 3.0))

    # 2. Caution spalling risk (100-200 C EN 1992-1-2 moisture peak) via transient floor step
    spec_caution = _empty_spec(
        chambers=(_sample_chamber(floor_below=("concrete-pad",)),),
        firing=_target_firing(1285.0),
    )
    rep_caution = V2Report(
        id=spec_caution.id,
        name=spec_caution.name,
        mode="user",
        heat=V2HeatReport(
            numbers={"target_temperature": 1558.15, "ambient_temperature": 294.15},
            steps=(
                Step(
                    name="Wall mean temperature (floor)",
                    value="423.15 K",
                    inputs={"t_hot": "1550.0 K", "t_cold": "423.15 K"},
                ),
            ),
        ),
    )
    f_caution = foundation_from_spec(spec_caution, report=rep_caution, moisture_pct=3.0)
    assert f_caution.underside_temp_c == pytest.approx(150.0)
    assert f_caution.spalling_risk == "caution"
    assert f_caution.air_gap_recommended is True
    assert f_caution.concrete_cp_j_kg_k == pytest.approx(concrete_cp(150.0, 3.0))
    assert any("100–200 °C" in n for n in f_caution.notes)

    # 3. High spalling risk (> 200 C) via thin dense floor
    thin_dense_floor = (
        LayerSpec(
            "firebrick-medium-duty-smithfield",
            "firebrick-medium-duty-smithfield",
            None,
            _b(0.0635),
            "floor",
            None,
        ),
    )
    spec_high = _empty_spec(
        chambers=(_sample_chamber(floor_below=("slab",), floor_layers=thin_dense_floor),),
        firing=_target_firing(1285.0),
    )
    f_high = foundation_from_spec(spec_high, moisture_pct=2.0)
    assert f_high.spalling_risk == "high"
    assert f_high.air_gap_recommended is True
    assert f_high.underside_temp_c is not None
    assert f_high.underside_temp_c > 200.0
    assert f_high.concrete_cp_j_kg_k == pytest.approx(concrete_cp(f_high.underside_temp_c, 2.0))

    # 4. Clamping bounds (< 20 C and > 1200 C) from transient floor step
    rep_cold = V2Report(
        id="c",
        name="c",
        mode="user",
        heat=V2HeatReport(
            steps=(
                Step(name="Wall mean temperature (floor)", value="0", inputs={"t_cold": "280 K"}),
            )
        ),
    )
    f_cold = foundation_from_spec(spec_caution, report=rep_cold)
    assert f_cold.underside_temp_c == pytest.approx(20.0)
    assert f_cold.spalling_risk == "none"

    rep_very_hot = V2Report(
        id="h",
        name="h",
        mode="user",
        heat=V2HeatReport(
            steps=(
                Step(
                    name="Wall mean temperature (floor)",
                    value="0",
                    inputs={"t_cold": "1600.0 K"},
                ),
            )
        ),
    )
    f_very_hot = foundation_from_spec(spec_caution, report=rep_very_hot)
    assert f_very_hot.underside_temp_c == pytest.approx(1200.0)
    assert f_very_hot.spalling_risk == "high"


def test_foundation_edge_cases_and_missing_fields() -> None:
    with pytest.raises(ValueError, match="EN 1992-1-2"):
        foundation_from_spec(_empty_spec(), moisture_pct=-0.5)

    # Empty spec with no chambers
    f_empty = foundation_from_spec(_empty_spec())
    assert f_empty.is_concrete_slab is False
    assert f_empty.spalling_risk == "not_applicable"
    assert any(m.path == "chambers" for m in f_empty.missing)

    # Concrete slab on non-primary chamber, missing floor thickness & target temp, unknown layer k
    ch_fire = replace(
        _sample_chamber(floor_below=(), length_m=0.5, width_m=0.5), name="fb", holds="fire"
    )
    ch_slab = replace(
        _sample_chamber(floor_below=("pad",), floor_layers=()),
        name="main",
        floor_lining=LiningSpec(
            "fl",
            ("floor",),
            None,
            None,
            None,
            (LayerSpec("custom-brick", None, None, None, "floor", None),),
            None,
            None,
        ),
        floor_thickness=None,
    )
    spec_no_t = _empty_spec(chambers=(ch_fire, ch_slab))
    f_no_t = foundation_from_spec(spec_no_t)
    assert f_no_t.is_concrete_slab is True
    assert f_no_t.underside_temp_c is None
    assert f_no_t.spalling_risk == "not_applicable"
    assert any(m.path == "foundation.target_temperature" for m in f_no_t.missing)

    # Concrete slab with unknown material name and site ambient
    ch_unk = _sample_chamber(
        floor_below=("concrete",),
        floor_layers=(LayerSpec("mystery-brick", None, None, _b(0.1), "floor", None),),
    )
    spec_unk = _empty_spec(
        chambers=(ch_unk,),
        firing=_target_firing(1100.0),
        site=SiteSpec(_b(290.0), None, None, None, None, None, None, None, None),
    )
    f_unk = foundation_from_spec(spec_unk)
    assert f_unk.is_concrete_slab is True
    assert f_unk.underside_temp_c is not None
    assert any("fallback k" in n for n in f_unk.notes)

    # Floor thickness fallback (no layers) and unparseable floor step + missing footprint
    ch_thick_only = replace(
        _sample_chamber(floor_below=("concrete",), floor_layers=()),
        floor_thickness=_b(0.15),
    )
    spec_thick = _empty_spec(chambers=(ch_thick_only,), firing=_target_firing(1000.0))
    empty_geom = GeometryPreview(id=spec_thick.id, name=spec_thick.name, plan_bounds=None)
    bad_step_rep = V2Report(
        id=spec_thick.id,
        name=spec_thick.name,
        mode="user",
        heat=V2HeatReport(
            numbers={"target_temperature": 1273.15},
            steps=(
                Step(name="Wall mean temperature (floor)", value="?", inputs={"t_cold": "bad"}),
            ),
        ),
    )
    f_thick = foundation_from_spec(spec_thick, preview=empty_geom, report=bad_step_rep)
    assert f_thick.footprint_m2 is None
    assert f_thick.underside_temp_c is not None
    assert any("R-value" in n for n in f_thick.notes)

    # Concrete slab missing floor thickness altogether
    ch_no_thick = replace(
        _sample_chamber(floor_below=("concrete",), floor_layers=()),
        floor_thickness=None,
    )
    f_no_thick = foundation_from_spec(
        _empty_spec(chambers=(ch_no_thick,), firing=_target_firing(1000.0))
    )
    assert f_no_thick.underside_temp_c is None
    assert any("floor.thickness" in m.path for m in f_no_thick.missing)


def test_door_headers_arching_and_full_wall_and_missing() -> None:
    # 1. Arched triangle case: 24 in (0.6096 m) door, 4 in bearing -> L = 28 in (0.7112 m),
    # 4.5 in K-23 wall (513 kg/m3), tall wall (wall_above = 0.80 m >= 0.7112/2 + 0.2032 = 0.5588 m)
    door_arched = OpeningSpec(
        name="tall-door",
        role="door",
        also=(),
        host="chamber",
        face="front",
        joins=("outside", "chamber"),
        shape="rectangle",
        width=_b(0.6096),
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
    )
    ch_tall = _sample_chamber(
        wall_layers=(LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), "hot-face", None),),
        z_top_m=1.80,
    )
    res_arch = door_headers_from_spec(_empty_spec(chambers=(ch_tall,), openings=(door_arched,)))
    assert len(res_arch.doors) == 1
    d1 = res_arch.doors[0]
    assert d1.arching_applies is True
    assert d1.load_model == "arching_triangle"
    assert d1.effective_span_m == pytest.approx(0.6096 + 0.1016)
    assert d1.effective_span_m is not None
    expected_w = 0.25 * 513.0 * 9.80665 * 0.1143 * (d1.effective_span_m**2)
    assert d1.total_load_n == pytest.approx(expected_w, rel=1e-4)
    assert d1.max_moment_nm == pytest.approx(expected_w * d1.effective_span_m / 6.0, rel=1e-4)
    assert d1.recommended_section == "L2.5x2.5x1/4"
    assert any("cold building brick" in n for n in d1.notes)

    # 2. Full-wall unarched case: heavy dense brick 9 in (0.2286 m) wall, 30 in (0.762 m) wide,
    # only 0.3048 m (12 in) of wall above -> 0.3048 < 0.8636/2 + 0.2032 = 0.635 m
    door_short_wall = OpeningSpec(
        name="short-head-door",
        role=None,
        also=(),
        host="chamber",
        face="front",
        joins=(),
        shape="arched",
        width=_b(0.762),
        height=_b(1.0),
        length=None,
        diameter=None,
        area=None,
        total_area=None,
        count=None,
        x=None,
        y=None,
        z=_b(1.0),
        z_point="head",
        z_foot=None,
        behaviour=None,
        closure=None,
        states=(),
        bearing=_b(0.1016),
    )
    ch_dense = _sample_chamber(
        wall_layers=(
            LayerSpec(
                "firebrick-medium-duty-smithfield",
                "firebrick-medium-duty-smithfield",
                None,
                _b(0.2286),
                "hot-face",
                None,
            ),
        ),
        z_top_m=1.3048,
    )
    res_full = door_headers_from_spec(
        _empty_spec(chambers=(ch_dense,), openings=(door_short_wall,))
    )
    d2 = res_full.doors[0]
    assert d2.arching_applies is False
    assert d2.load_model == "full_wall"
    assert d2.wall_above_m == pytest.approx(0.3048)
    assert d2.required_sx_in3 is not None
    assert d2.required_sx_in3 > 0.0
    assert any("arched" in n for n in d2.notes)

    # 3. Missing door width/height + descriptive wall density + very large span (> C8x11.5)
    door_incomplete = OpeningSpec(
        name="missing-door",
        role="door",
        also=(),
        host="chamber",
        face="left",
        joins=(),
        shape=None,
        width=None,
        height=None,
        length=None,
        diameter=None,
        area=None,
        total_area=None,
        count=None,
        x=None,
        y=None,
        z=None,
        z_point=None,
        z_foot=None,
        behaviour=None,
        closure=None,
        states=(),
    )
    door_huge = replace(
        door_arched,
        name="huge-door",
        width=_b(4.0),
        height=_b(0.2),
        z=None,
        z_point=None,
        z_foot=None,
    )
    desc_layers = (
        LayerSpec("dense firebrick", None, None, _b(0.45), "hot-face", None),
        LayerSpec("ifb backup", None, None, _b(0.10), "backup", None),
        LayerSpec("fibre blanket", None, None, _b(0.05), "backup", None),
        LayerSpec("mystery", None, None, _b(0.05), "backup", None),
    )
    ch_desc = replace(
        _sample_chamber(wall_layers=desc_layers, z_top_m=3.0),
        walls=(
            LiningSpec("front_wall", ("front",), None, None, _b(0.65), desc_layers, None, None),
        ),
    )
    res_mixed = door_headers_from_spec(
        _empty_spec(chambers=(ch_desc,), openings=(door_incomplete, door_huge))
    )
    assert res_mixed.doors[0].load_model == "unmodelled"
    assert res_mixed.doors[1].recommended_section == "C8x11.5"
    assert any("double channels" in n for n in res_mixed.doors[1].notes)


def test_hybrid_firing_pnw_and_variants() -> None:
    # 1. Non-hybrid kilns return None
    assert hybrid_from_spec(_empty_spec()) is None
    assert (
        hybrid_from_spec(
            _empty_spec(
                elements=(ElementsSpec("el", (), None, _b(5000.0), _b(240.0), None, None, None),)
            )
        )
        is None
    )

    # 2. PNW hybrid cross-draft example
    pnw = load_spec(DEFAULT_DESIGN2_DIR / "pnw-hybrid-crossdraft.yaml")
    hyb_pnw = hybrid_from_spec(pnw)
    assert isinstance(hyb_pnw, HybridFiringAnalysis)
    assert hyb_pnw.electric_kw == pytest.approx(11.52, rel=1e-3)
    assert hyb_pnw.burner_btu_hr is not None
    assert hyb_pnw.burner_btu_hr > 400_000.0
    assert hyb_pnw.burner_kw is not None
    assert hyb_pnw.total_peak_input_kw is not None
    assert hyb_pnw.electric_peak_share is not None
    assert hyb_pnw.late_electric_share is not None
    assert hyb_pnw.late_electric_share > hyb_pnw.electric_peak_share
    assert hyb_pnw.endothermic_limit_c == pytest.approx(1050.0)
    assert any("900 °C" in n for n in hyb_pnw.notes)

    # 3. Synthetic electric (current/breaker) + rated natural-gas burners + high handover temp
    spec_ng = _empty_spec(
        chambers=(_sample_chamber(),),
        elements=(
            ElementsSpec("el", (("chamber", "left"),), None, None, _b(240.0), _b(40.0), None, None),
        ),
        burners=(
            BurnersSpec("b", "chamber", "venturi", _b(4.0), None, None, (), "ng", "GACO MR750"),
        ),
        fuels=(FuelSpec("ng", "natural-gas", ("chamber",), None, None, None, None),),
        firing=_target_firing(1220.0),
    )
    hyb_ng = hybrid_from_spec(spec_ng, handover_temp_c=1080.0)
    assert hyb_ng is not None
    assert hyb_ng.electric_kw == pytest.approx(9.6)
    assert hyb_ng.burner_btu_hr == pytest.approx(4.0 * 75_000.0)
    assert hyb_ng.alloy_id == "kanthal-a1"
    assert any("meets or exceeds" in n for n in hyb_ng.notes)

    # 4. Breaker-derived electric + Ward-estimated unknown burner
    spec_ward = _empty_spec(
        chambers=(_sample_chamber(),),
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"),),
                None,
                None,
                _b(240.0),
                None,
                _b(60.0),
                "unknown-alloy",
            ),
        ),
        burners=(BurnersSpec("b", "chamber", "venturi", _b(2.0), None, None, (), "gas", None),),
        fuels=(FuelSpec("gas", "propane", ("chamber",), None, None, None, None),),
    )
    rep_vol = V2Report(
        id=spec_ward.id,
        name=spec_ward.name,
        mode="user",
        heat=V2HeatReport(numbers={"volume": 1.2, "ambient_temperature": 295.0}),
    )
    hyb_ward = hybrid_from_spec(spec_ward, report=rep_vol)
    assert hyb_ward is not None
    assert hyb_ward.electric_kw == pytest.approx(240.0 * 0.8 * 60.0 / 1000.0)
    assert hyb_ward.burner_btu_hr is not None
    assert hyb_ward.burner_btu_hr > 0.0

    # 5. Wood firebox hybrid (no gas burners) + missing element power
    spec_wood_hyb = _empty_spec(
        chambers=(_sample_chamber(),),
        elements=(ElementsSpec("el", (), None, None, None, None, None, "Kanthal APM"),),
        fireboxes=(
            FireboxSpec(
                "fb",
                ("chamber",),
                None,
                None,
                None,
                (),
                None,
                (),
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                (),
            ),
        ),
    )
    hyb_wood = hybrid_from_spec(spec_wood_hyb)
    assert hyb_wood is not None
    assert hyb_wood.electric_kw is None
    assert hyb_wood.burner_btu_hr is None
    assert hyb_wood.alloy_id == "kanthal-apm"
    assert len(hyb_wood.missing) >= 2


def test_check_sheets_hot_face_arch_foundation_and_hybrid() -> None:
    # Build a kiln with concrete slab, arched roof, hot-face IFB, and hybrid firing
    ch = _sample_chamber(
        floor_below=("concrete-slab",),
        floor_layers=(
            LayerSpec(
                "firebrick-medium-duty-smithfield",
                "firebrick-medium-duty-smithfield",
                None,
                _b(0.0635),
                "floor",
                None,
            ),
        ),
        wall_layers=(LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), "hot-face", None),),
    )
    rf = RoofSpec(
        name="arch",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="catenary",
        spans="across",
        springings=(SpringingSpec("l", "left", _b(1.4)),),
        rise=_b(0.80),  # 0.80 / 1.0 = 0.80 > 0.55 -> warning only
        z_crown=_b(2.20),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(
            LiningSpec(
                "ring",
                ("roof",),
                None,
                None,
                _b(0.1143),
                (LayerSpec("ifb-jm28", "ifb-jm28", None, _b(0.1143), "ring", None),),
                None,
                None,
            ),
        ),
        crosses=None,
    )
    spec = _empty_spec(
        chambers=(ch,),
        roofs=(rf,),
        elements=(
            ElementsSpec(
                "el", (("chamber", "left"),), None, _b(8000.0), _b(240.0), None, None, "kanthal-a1"
            ),
        ),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _b(4.0), _b(30_000.0), _b(68947.57), (), "gas", None
            ),
        ),
        fuels=(FuelSpec("gas", "propane", ("chamber",), None, None, None, None),),
        firing=_target_firing(1350.0),
    )
    rep = V2Report(
        id=spec.id,
        name=spec.name,
        mode="user",
        heat=V2HeatReport(
            numbers={
                "target_temperature": 1623.15,
                "peak_setting_temperature": 1623.15,
                "ambient_temperature": 294.15,
            },
            steps=(
                Step(
                    name="Wall mean temperature (walls)",
                    value="1623.15 K",
                    inputs={"t_hot": "1623.15 K", "t_cold": "350.0 K"},
                ),
                Step(
                    name="Wall mean temperature (floor)",
                    value="523.15 K",
                    inputs={"t_hot": "1623.15 K", "t_cold": "523.15 K"},
                ),
            ),
        ),
    )
    hyb = hybrid_from_spec(spec, handover_temp_c=1100.0, report=rep)
    sheets = check_sheets_from_report(spec, rep, hybrid=hyb)
    by_id = {s["id"]: s for s in sheets}

    assert "hot-face-material" in by_id
    assert by_id["hot-face-material"]["status"] == "error"  # 1350 C > 1260 C (simulated)
    assert "hot-face-material.ifb-jm28" in by_id
    assert by_id["hot-face-material.ifb-jm28"]["status"] == "pass"  # 1350 C < 1540 C

    assert by_id["arch-proportion"]["status"] == "warning"  # steep catenary never errors
    assert by_id["foundation-slab"]["status"] == "error"  # 250 C > 200 C
    assert by_id["hybrid-elements"]["status"] == "error"  # 1100 C > 1050 C

    _assert_sheets_evaluate_consistently(sheets)
    assert json.dumps(sheets, allow_nan=False)

    # Also verify warning near limit and bearing-only foundation-slab
    rep_peak_warn = V2Report(
        id=spec.id,
        name=spec.name,
        mode="user",
        heat=V2HeatReport(numbers={"peak_setting_temperature": 1500.0}),
    )
    found_bearing_only = FoundationAnalysis(
        id=spec.id,
        name=spec.name,
        floor_below="concrete",
        is_concrete_slab=True,
        footprint_m2=2.0,
        estimated_dead_load_kg=2000.0,
        bearing_pressure_kpa=9.81,
        underside_temp_c=None,
        concrete_cp_j_kg_k=None,
        moisture_pct=3.0,
        air_gap_recommended=False,
        spalling_risk="not_applicable",
        missing=(),
        notes=(),
    )
    sheets_warn = check_sheets_from_report(
        spec,
        rep_peak_warn,
        foundation=found_bearing_only,
        hybrid=hybrid_from_spec(spec, handover_temp_c=1020.0, report=rep_peak_warn),
    )
    by_id_warn = {s["id"]: s for s in sheets_warn}
    assert by_id_warn["hot-face-material"]["status"] == "warning"
    assert by_id_warn["foundation-slab"]["status"] == "pass"
    assert by_id_warn["hybrid-elements"]["status"] == "warning"
    _assert_sheets_evaluate_consistently(sheets_warn)


def test_phase_g_branch_coverage_extras() -> None:
    # Foundation: non-concrete ("ground"), fire-only primary fallback, library=None material,
    # zero-width plan_bounds, empty lining with known_thickness, and to_dict()
    ch_ground = _sample_chamber(floor_below=("ground",))
    f_ground = foundation_from_spec(_empty_spec(chambers=(ch_ground,)))
    assert f_ground.is_concrete_slab is False
    assert f_ground.floor_below == "ground"
    assert json.dumps(f_ground.to_dict(), allow_nan=False)

    ch_fire_slab = replace(
        _sample_chamber(
            floor_below=("concrete",),
            floor_layers=(
                LayerSpec("ifb-k23", None, None, None, "floor", None),
                LayerSpec("ifb-k23", None, None, _b(0.1143), "floor", None),
            ),
        ),
        holds="fire",
    )
    bad_bounds = GeometryPreview(
        id="b",
        name="b",
        plan_bounds={"min_x": 0.0, "max_x": 0.0, "min_y": 0.0, "max_y": 1.0},
    )
    f_fire = foundation_from_spec(
        _empty_spec(chambers=(ch_fire_slab,), firing=_target_firing(1100.0)),
        preview=bad_bounds,
    )
    assert f_fire.footprint_m2 is None
    assert f_fire.underside_temp_c is not None

    ch_kt = replace(
        _sample_chamber(floor_below=("concrete",), floor_layers=()),
        floor_lining=LiningSpec("fl", ("floor",), None, None, _b(0.12), (), None, None),
        floor_thickness=None,
    )
    f_kt = foundation_from_spec(_empty_spec(chambers=(ch_kt,), firing=_target_firing(1100.0)))
    assert f_kt.underside_temp_c is not None

    ch_neg = replace(
        _sample_chamber(floor_below=("concrete",), floor_layers=()),
        floor_thickness=Band(-0.1, -0.1, -0.1),
    )
    f_neg = foundation_from_spec(_empty_spec(chambers=(ch_neg,), firing=_target_firing(1000.0)))
    assert f_neg.underside_temp_c is None
    f_fire_only = foundation_from_spec(
        _empty_spec(chambers=(replace(_sample_chamber(), holds="fire"),))
    )
    assert f_fire_only.is_concrete_slab is False

    # Door headers: no doors, "door" in also, library=None wall, fallback wall, no ch_prev
    no_doors = door_headers_from_spec(_empty_spec())
    assert no_doors.doors == ()
    assert json.dumps(no_doors.to_dict(), allow_nan=False)

    door_also = OpeningSpec(
        name="mouth",
        role="mouth",
        also=("door",),
        host="chamber",
        face="right",
        joins=(),
        shape="round-head",
        width=_b(0.5),
        height=_b(0.6),
        length=None,
        diameter=None,
        area=None,
        total_area=None,
        count=None,
        x=None,
        y=None,
        z=None,
        z_point=None,
        z_foot=None,
        behaviour=None,
        closure=None,
        states=(),
    )
    ch_wall_edges = replace(
        _sample_chamber(),
        walls=(
            LiningSpec(
                "side",
                ("left",),
                None,
                None,
                _b(0.1143),
                (
                    LayerSpec("ifb-k23", None, None, None, "hot-face", None),
                    LayerSpec("ifb-k23", None, None, _b(0.1143), "hot-face", None),
                ),
                None,
                None,
            ),
        ),
    )
    no_ch_prev = GeometryPreview(id="x", name="x", chambers=())
    res_also = door_headers_from_spec(
        _empty_spec(chambers=(ch_wall_edges,), openings=(door_also,)),
        preview=no_ch_prev,
    )
    assert res_also.doors[0].recommended_section is not None
    assert json.dumps(res_also.to_dict(), allow_nan=False)

    ch_kt_wall = replace(
        _sample_chamber(),
        walls=(LiningSpec("w", ("all",), None, None, _b(0.15), (), None, None),),
    )
    res_kt_wall = door_headers_from_spec(
        _empty_spec(chambers=(ch_kt_wall,), openings=(door_also,)),
        preview=no_ch_prev,
    )
    assert res_kt_wall.doors[0].wall_thickness_m == pytest.approx(0.15)

    res_no_walls = door_headers_from_spec(
        _empty_spec(chambers=(replace(_sample_chamber(), walls=()),), openings=(door_also,)),
        preview=no_ch_prev,
    )
    assert res_no_walls.doors[0].load_model == "unmodelled"

    # Chamber with empty walls, but preview carries wall_layers -> ch_prev.wall_thickness_m fallback
    res_prev_walls = door_headers_from_spec(
        _empty_spec(chambers=(replace(_sample_chamber(), walls=()),), openings=(door_also,)),
        preview=geometry_preview_from_spec(_empty_spec(chambers=(_sample_chamber(),))),
    )
    assert res_prev_walls.doors[0].wall_thickness_m == pytest.approx(0.1143)

    # Hybrid: exact burners_input_from_spec, normalized models, explicit rating without pressure,
    # missing burner count, no chambers with unknown burner, and no-fuel gas branch
    spec_lib_b = _empty_spec(
        chambers=(_sample_chamber(),),
        elements=(
            ElementsSpec(
                "el", (("chamber", "left"),), None, _b(6000.0), _b(240.0), None, None, "Kanthal A-1"
            ),
        ),
        burners=(
            BurnersSpec(
                "b", "chamber", "venturi", _b(2.0), None, _b(68_947.57), (), "gas", "Ransome B3"
            ),
        ),
        fuels=(FuelSpec("gas", "propane", ("chamber",), None, None, None, None),),
    )
    hyb_lib = hybrid_from_spec(spec_lib_b)
    assert hyb_lib is not None
    assert hyb_lib.burner_btu_hr == pytest.approx(2.0 * 175_900.0, rel=1e-2)
    assert hyb_lib.alloy_id == "kanthal-a1"
    assert json.dumps(hyb_lib.to_dict(), allow_nan=False)

    spec_power_b = replace(
        spec_lib_b,
        burners=(BurnersSpec("b", "chamber", "power", _b(1.0), None, None, (), "gas", "MB200"),),
    )
    hyb_pow = hybrid_from_spec(spec_power_b)
    assert hyb_pow is not None
    assert hyb_pow.burner_btu_hr == pytest.approx(270_000.0)

    spec_no_cnt = replace(
        spec_lib_b,
        burners=(
            BurnersSpec("b", "chamber", "venturi", None, None, None, (), "gas", "Ransome B3"),
        ),
    )
    hyb_no_cnt = hybrid_from_spec(spec_no_cnt)
    assert hyb_no_cnt is not None
    assert hyb_no_cnt.burner_btu_hr is None

    hyb_norm_v = hybrid_from_spec(
        replace(
            spec_lib_b,
            burners=(
                BurnersSpec("b", "chamber", "venturi", _b(2.0), None, None, (), None, "ransome-b3"),
            ),
            fuels=(),
        )
    )
    assert hyb_norm_v is not None
    assert hyb_norm_v.fuel_kinds == ("gas",)

    hyb_norm_p = hybrid_from_spec(
        replace(
            spec_lib_b,
            burners=(
                BurnersSpec("b", "chamber", "power", _b(1.0), None, None, (), "gas", "mb-200"),
            ),
        )
    )
    assert hyb_norm_p is not None
    assert hyb_norm_p.burner_btu_hr == pytest.approx(270_000.0)

    hyb_rated = hybrid_from_spec(
        replace(
            spec_lib_b,
            burners=(
                BurnersSpec(
                    "b", "chamber", "venturi", _b(2.0), _b(25_000.0), None, (), "gas", None
                ),
            ),
        )
    )
    assert hyb_rated is not None
    assert hyb_rated.burner_kw == pytest.approx(50.0)

    hyb_no_vol = hybrid_from_spec(
        _empty_spec(
            elements=(ElementsSpec("el", (), None, _b(5000.0), _b(240.0), None, None, None),),
            burners=(BurnersSpec("b", None, "venturi", _b(2.0), None, None, (), "ng", "unk-b"),),
            fuels=(FuelSpec("ng", "natural-gas", ("chamber",), None, None, None, None),),
        )
    )
    assert hyb_no_vol is not None
    assert hyb_no_vol.burner_btu_hr is None

    # Check sheets: no heat report, invalid t_hot string, untagged linings, no-max material,
    # target-only exceedance (warning), multiple arched roofs, and temp-only foundation slab
    ch_untagged = replace(
        _sample_chamber(
            floor_below=("concrete",),
            floor_layers=(LayerSpec("building-brick-common", None, None, _b(0.1143), None, None),),
            wall_layers=(LayerSpec("ifb-k23", None, None, _b(0.1143), None, None),),
        ),
        walls=(
            LiningSpec("empty", ("left",), None, None, None, (), None, None),
            LiningSpec(
                "backup_only",
                ("right",),
                None,
                None,
                _b(0.05),
                (
                    LayerSpec(
                        "kaowool-blanket-8pcf",
                        "kaowool-blanket-8pcf",
                        None,
                        _b(0.05),
                        "backup",
                        None,
                    ),
                ),
                None,
                None,
            ),
            LiningSpec(
                "untagged",
                ("front",),
                None,
                None,
                _b(0.1143),
                (LayerSpec("ifb-k23", None, None, _b(0.1143), None, None),),
                None,
                None,
            ),
            LiningSpec(
                "unknown_hot",
                ("back",),
                None,
                None,
                _b(0.05),
                (LayerSpec("unknown-brick", None, None, _b(0.05), "hot-face", None),),
                None,
                None,
            ),
        ),
    )
    rf1 = RoofSpec(
        "r1",
        ("chamber",),
        "vault",
        None,
        "circular-segment",
        "across",
        (SpringingSpec("l", "left", _b(1.4)),),
        _b(0.18),
        _b(1.58),
        None,
        None,
        None,
        (
            LiningSpec(
                "untagged_r",
                ("roof",),
                None,
                None,
                _b(0.1143),
                (LayerSpec("ifb-jm26", None, None, _b(0.1143), None, None),),
                None,
                None,
            ),
        ),
        None,
    )
    rf2 = replace(rf1, name="r2", rise=_b(0.20), z_crown=_b(1.60), linings=())
    spec_sheets = _empty_spec(chambers=(ch_untagged,), roofs=(rf1, rf2))
    assert check_sheets_from_report(spec_sheets, V2Report(id="n", name="n", mode="user", heat=None))

    rep_bad_thot = V2Report(
        id="b",
        name="b",
        mode="user",
        heat=V2HeatReport(
            numbers={"target_temperature": 1600.0},
            steps=(
                Step(name="Wall mean temperature (walls)", value="?", inputs={"t_hot": ""}),
                Step(name="Wall mean temperature (roof)", value="?", inputs={"t_hot": "bad"}),
            ),
        ),
    )
    found_temp_only = FoundationAnalysis(
        id="b",
        name="b",
        floor_below="concrete",
        is_concrete_slab=True,
        footprint_m2=None,
        estimated_dead_load_kg=None,
        bearing_pressure_kpa=None,
        underside_temp_c=120.0,
        concrete_cp_j_kg_k=1700.0,
        moisture_pct=3.0,
        air_gap_recommended=True,
        spalling_risk="caution",
        missing=(),
        notes=(),
    )
    sheets_multi = check_sheets_from_report(spec_sheets, rep_bad_thot, foundation=found_temp_only)
    by_id_multi = {s["id"]: s for s in sheets_multi}
    assert by_id_multi["hot-face-material"]["status"] == "warning"  # unsimulated target > 1260 C
    assert "arch-proportion" in by_id_multi
    assert "arch-proportion.r2" in by_id_multi
    assert by_id_multi["foundation-slab"]["status"] == "warning"
    _assert_sheets_evaluate_consistently(sheets_multi)

    # Empty concrete foundation (neither temp nor bearing) produces no foundation-slab sheet
    found_empty_slab = replace(found_temp_only, underside_temp_c=None)
    sheets_no_slab = check_sheets_from_report(
        spec_sheets,
        V2Report(id="e", name="e", mode="user", heat=V2HeatReport()),
        foundation=found_empty_slab,
    )
    assert all(s["id"] != "foundation-slab" for s in sheets_no_slab)


def test_check_sheets_uses_bound_q_and_is_thread_safe() -> None:
    tree = ast.parse((SRC_V2 / "check_sheets.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "kilndesigner.units":
            imported = {alias.name for alias in node.names}
            assert "Q_" in imported
            assert "Quantity" not in imported
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "Quantity"

    spec = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    rep = design_spec(spec)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(check_sheets_from_report, spec, rep) for _ in range(8)]
        results = [f.result() for f in futures]
    assert len(results) == 8
    baseline = results[0]
    assert len(baseline) >= 1
    for res in results[1:]:
        assert res == baseline
