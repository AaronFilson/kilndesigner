"""Comprehensive tests for M9 firing-log ingestion, comparison, and calibration."""

from __future__ import annotations

import json
import math
from typing import Any

import numpy as np
import pytest

from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.firing_logs import (
    CONDUCTIVITY_SCALE_BOUNDS,
    LOSS_SCALE_BOUNDS,
    FiringLogComparison,
    FiringLogTracePoint,
    ParsedFiringLog,
    compare_and_calibrate_firing_log,
    parse_firing_log,
    simulate_firing_log_response,
)
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    BurnersSpec,
    ChamberSpec,
    ElementsSpec,
    FiringSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OilDripSpec,
    RoofSpec,
    SettingSpec,
    load_spec,
)


def _b(val: float) -> Band:
    return Band(lo=val, hi=val, nominal=val)


def _minimal_electric_spec(
    *,
    with_elements: bool = True,
    with_voltage_current: bool = False,
    with_burners: bool = False,
    with_oil: bool = False,
    with_layers: bool = True,
    plan: str = "rectangle",
    roof_form: str = "flat",
    setting_mass_kg: float | None = None,
) -> KilnSpec:
    layers = (
        (
            LayerSpec(
                material="IFB K-23",
                library="ifb-k23",
                mix=None,
                thickness=_b(0.1143),
                role="hot_face",
                bonded=True,
            ),
        )
        if with_layers
        else ()
    )
    missing_layer = LayerSpec(
        material="mystery brick",
        library="nonexistent-library-entry",
        mix=None,
        thickness=_b(0.05),
        role=None,
        bonded=None,
    )
    wall_lin = LiningSpec(
        name="sides",
        faces=("left", "right", "front", "back"),
        z_from=_b(0.0),
        z_to=_b(0.6),
        total_thickness=_b(0.1143) if with_layers else None,
        layers=layers if with_layers else (missing_layer,),
        backing_by=None,
        backing_part=None,
    )
    roof_lin = LiningSpec(
        name="lid",
        faces=("roof",),
        z_from=None,
        z_to=None,
        total_thickness=_b(0.1143) if with_layers else None,
        layers=layers,
        backing_by=None,
        backing_part=None,
    )
    ch = ChamberSpec(
        name="chamber",
        plan=plan,
        length=_b(0.6) if plan == "rectangle" else None,
        width=_b(0.6) if plan == "rectangle" else None,
        diameter=_b(0.58) if plan == "circle" else None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(0.6),
        stations=(),
        floor_surface=None,
        floor_thickness=_b(0.1143) if with_layers else None,
        floor_below=(),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=wall_lin if with_layers else None,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form=roof_form,
        floor_of=None,
        profile=None,
        spans="across" if roof_form == "vault" else None,
        springings=(),
        rise=_b(0.12 if roof_form in ("vault", "dome") else 0.0),
        z_crown=_b(0.72 if roof_form in ("vault", "dome") else 0.6),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    elements: tuple[ElementsSpec, ...] = ()
    if with_elements:
        elements = (
            ElementsSpec(
                name="elements",
                surfaces=(("chamber", "left"),),
                count=_b(1.0),
                power=None if with_voltage_current else _b(8000.0),
                voltage=_b(240.0),
                current=_b(30.0) if with_voltage_current else None,
                breaker=None,
                alloy="kanthal-a1",
            ),
        )
    burners: tuple[BurnersSpec, ...] = ()
    if with_burners:
        burners = (
            BurnersSpec(
                name="burners",
                fires="chamber",
                burner_type="venturi",
                count=_b(2.0),
                rating=_b(15000.0),
                pressure=None,
                ports=(),
                fuel="propane",
                model=None,
            ),
        )
    oil_drips: tuple[OilDripSpec, ...] = ()
    if with_oil:
        oil_drips = (
            OilDripSpec(
                name="drip",
                host="chamber",
                through=None,
                fuel="oil",
                count=None,
                rate=_b(0.0005 / 840.0),
            ),
        )
    firing = (
        FiringSpec(
            draft_kinds=(),
            atmosphere="oxidation",
            time=_b(14400.0),
            time_is=None,
            targets=(),
            stages=(),
            settings=(
                SettingSpec(
                    name="ware",
                    chamber="chamber",
                    mass=_b(setting_mass_kg),
                    volume=None,
                ),
            ),
            fuel_uses=(),
        )
        if setting_mass_kg is not None
        else None
    )
    return KilnSpec(
        id="test-kiln",
        name="Test Kiln",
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
        burners=burners,
        elements=elements,
        oil_drips=oil_drips,
        firing=firing,
        missing=(),
    )


def test_parse_kiln_controller_json_variants() -> None:
    # 1. list of dicts inside "log" with explicit F scale
    payload_log = {
        "scale": "°F",
        "log": [
            {"time": 0, "temperature": 70, "target": 200, "heat": 100},
            {"time": 1800, "temperature": 350, "target": 600, "heat": 85},
            {"time": 3600, "temperature": 1050, "target": 1200, "heat": 60},
            {"time": 5400, "temperature": 1800, "target": 1800, "heat": 0.4},
        ],
    }
    parsed = parse_firing_log(json.dumps(payload_log))
    assert parsed.format_name == "kiln_controller_json"
    assert len(parsed.time_s) == 4
    assert math.isclose(parsed.temp_k[0], (70.0 - 32.0) * 5.0 / 9.0 + 273.15, abs_tol=1e-6)
    assert math.isclose(parsed.duty_fraction[1] or 0.0, 0.85, abs_tol=1e-6)
    assert math.isclose(parsed.duty_fraction[3] or 0.0, 0.4, abs_tol=1e-6)

    # 2. timestamp-keyed dict inside "temps" with auto-detected F (> 1450)
    payload_dict = {
        "temps": {
            "0": {"temp": 75, "setpoint": 150, "duty": "90%"},
            "600": {"temp": 500, "setpoint": 700, "duty": "80%"},
            "1200": {"temp": 1600, "setpoint": 1600, "duty": "N/A"},
        }
    }
    parsed_dict = parse_firing_log(json.dumps(payload_dict), format_hint="kiln_controller_json")
    assert len(parsed_dict.temp_k) == 3
    assert parsed_dict.temp_k[-1] == pytest.approx((1600.0 - 32.0) * 5.0 / 9.0 + 273.15)
    assert parsed_dict.duty_fraction[0] == pytest.approx(0.9)
    assert parsed_dict.duty_fraction[2] is None

    # 3. columnar dict with explicit K scale
    payload_col = {
        "unit": "kelvin",
        "data": {
            "time": ["0s", "10 min", "1 hr"],
            "temperature": [300, 600, 1200],
            "target": [350, 700, 1250],
            "heat": [0.5, 0.8, 1.0],
        },
    }
    parsed_col = parse_firing_log(json.dumps(payload_col))
    assert parsed_col.time_s == (0.0, 600.0, 3600.0)
    assert parsed_col.temp_k == (300.0, 600.0, 1200.0)

    # 4. bare list of dicts with per-sample scale
    payload_list = [
        {"elapsed": 0, "temp": 20, "scale": "C"},
        {"elapsed": 60, "temp": 80},
        {"elapsed": 120, "temp": 160},
    ]
    parsed_list = parse_firing_log(json.dumps(payload_list))
    assert parsed_list.temp_k[0] == pytest.approx(293.15)
    assert parsed_list.setpoint_k == (None, None, None)

    # 5. timestamp-keyed dict with item-level scale
    payload_keyed_scale = {
        "0": {"temp": 20, "unit": "C"},
        "600": {"temp": 200},
        "1200": {"temp": 450},
    }
    parsed_ks = parse_firing_log(json.dumps(payload_keyed_scale))
    assert parsed_ks.temp_k[2] == pytest.approx(723.15)

    # 6. BOM prefix + unknown scale ignored
    payload_unknown_scale = {
        "scale": "rankine",
        "log": [
            {"time": 0, "temp": 25},
            {"time": 60, "temp": 100},
            {"time": 120, "temp": 250},
        ],
    }
    parsed_bom = parse_firing_log("\ufeff" + json.dumps(payload_unknown_scale))
    assert parsed_bom.temp_k[0] == pytest.approx(298.15)


def test_parse_kiln_controller_csv() -> None:
    raw = """runtime,temperature (°C),target,heat
0,22,100,100
1800,150,250,75
3600,450,500,60
5400,900,900,30
"""
    parsed = parse_firing_log(raw)
    assert parsed.format_name == "kiln_controller_csv"
    assert parsed.time_s == (0.0, 1800.0, 3600.0, 5400.0)
    assert parsed.temp_k[0] == pytest.approx(295.15)
    assert parsed.duty_fraction == pytest.approx((1.0, 0.75, 0.60, 0.30))


def test_parse_bartlett_genesis_csv_averages_tcs_and_skips_preamble() -> None:
    raw = """# Bartlett Genesis Export
Kiln: Studio Test
Elapsed,Set Point,TC1 (°F),TC2 (°F),TC3 (°F),% Output
00:00:00,100,70,72,74,100%
00:30:00,400,380,400,420,90%
01:00:00,900,880,900,920,80%
01:30:00,1200,1190,1200,,70%
"""
    parsed = parse_firing_log(raw)
    assert parsed.format_name == "bartlett_genesis_csv"
    assert parsed.time_s == (0.0, 1800.0, 3600.0, 5400.0)
    # Average of (70, 72, 74) = 72 °F
    assert parsed.temp_k[0] == pytest.approx((72.0 - 32.0) * 5.0 / 9.0 + 273.15)
    # Missing TC3 on row 4 averages TC1 & TC2 -> 1195 °F
    assert parsed.temp_k[3] == pytest.approx((1195.0 - 32.0) * 5.0 / 9.0 + 273.15)
    assert parsed.duty_fraction == pytest.approx((1.0, 0.9, 0.8, 0.7))


def test_parse_kilnlink_csv_hhmmss_units_sort_and_dedup() -> None:
    raw = """Time,Temperature
01:00:00,300
00:00,20
00:30:00,150
00:30:00,170
badrow
01:30:00,badtemp
02:00:00,600
"""
    parsed = parse_firing_log(raw)
    assert parsed.format_name == "kilnlink_csv"
    assert parsed.time_s == (0.0, 1800.0, 3600.0, 7200.0)
    # Duplicate 00:30:00 averages 150 and 170 -> 160 °C
    assert parsed.temp_k[1] == pytest.approx(160.0 + 273.15)
    assert any("Sorted" in w for w in parsed.warnings)
    assert any("Deduplicated 1" in w for w in parsed.warnings)
    assert any("Skipped 2" in w for w in parsed.warnings)

    # Also test minutes & hours header units
    raw_min = "Minutes,Temp (K)\n0,300\n30,500\n60,800\n"
    p_min = parse_firing_log(raw_min)
    assert p_min.time_s == (0.0, 1800.0, 3600.0)
    assert p_min.temp_k == (300.0, 500.0, 800.0)

    raw_hr = "Hours,Temp (C)\n0,20\n1.5,400\n3.0,1000\n"
    p_hr = parse_firing_log(raw_hr)
    assert p_hr.time_s == (0.0, 5400.0, 10800.0)

    # Auto-detect fallback when unparseable header passed with explicit check
    raw_no_hdr = "foo,bar\n1,2\n3,4\n5,6\n"
    with pytest.raises(ValueError, match="header row"):
        parse_firing_log(raw_no_hdr)


@pytest.mark.parametrize(
    ("raw", "hint", "match"),
    [
        ("", "auto", "empty"),
        ("   \n\t ", "auto", "empty"),
        ("time,temp\n0,20\n10,30\n", "invalid_fmt", "unsupported format_hint"),
        ("{bad json", "auto", "invalid JSON"),
        ('{"log": "nope"}', "auto", "list or mapping"),
        ('{"log": [1, 2, 3]}', "auto", "expected object"),
        ('{"log": {"0": "bad"}}', "auto", "expected object"),
        ('{"log": [{"time": 0}]}', "auto", "missing time or temperature"),
        ('{"log": {"0": {"foo": 1}}}', "auto", "missing temperature"),
        ('{"time": [0, 10], "temperature": [20]}', "auto", "mismatched lengths"),
        ("time,temp\n0,20\n10,30\n", "auto", "at least 3 valid points"),
        ("time,temp\n0,20\n0,22\n0,24\n", "auto", "at least 3 unique timestamps"),
        ("time,temp\n0,-100\n10,20\n20,30\n", "auto", "outside valid range"),
        ("time,temp (°C)\n0,2500\n10,20\n20,30\n", "auto", "outside valid range"),
        ("time,temp,setpoint\n0,20,-100\n10,30,40\n20,40,50\n", "auto", "setpoint"),
        ("time,temp\n-5,20\n10,30\n20,40\n", "auto", "non-negative"),
        ("time,temp\n-5s,20\n10s,30\n20s,40\n", "auto", "non-negative"),
        ("time,temp\n,20\n10,30\n20,40\n", "auto", "empty timestamp"),
        ("time,temp\nabc,20\n10,30\n20,40\n", "auto", "invalid numeric"),
        ("time,temp,duty\n0,20,-50\n10,30,50\n20,40,50\n", "auto", "duty fraction"),
        ('{"log": [{"time": true, "temp": 20}]}', "auto", "boolean"),
        ('{"log": [{"time": 0, "temp": true}]}', "auto", "boolean"),
        ('{"log": [{"time": 0, "temp": ""}]}', "auto", "empty numeric"),
        ('{"log": [{"time": 0, "temp": []}]}', "auto", "unsupported value"),
        ('{"log": [{"time": 0, "temp": 1e999}]}', "auto", "non-finite"),
    ],
)
def test_parse_firing_log_refusals(raw: str, hint: Any, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        parse_firing_log(raw, format_hint=hint)


def test_parse_edge_cases_non_finite_duty_and_time_units() -> None:
    # duty boolean/NaN treated as None; setpoint NaN/bool treated as None; CSV duplicate timestamps
    payload = {
        "log": [
            {"time": "0 sec", "temperature": 25, "setpoint": True, "duty": False},
            {"time": "5m", "temperature": 120, "setpoint": "nan", "duty": "nan"},
            {"time": "0.5hr", "temperature": 350, "setpoint": 400, "duty": 50},
        ]
    }
    parsed = parse_firing_log(json.dumps(payload))
    assert parsed.setpoint_k[0] is None
    assert parsed.setpoint_k[1] is None
    assert parsed.duty_fraction[0] is None
    assert parsed.duty_fraction[1] is None
    assert parsed.duty_fraction[2] == pytest.approx(0.5)

    # float null duty
    raw_bad_duty = (
        '{"log": [{"time": 0, "temp": 20, "duty": null}, '
        '{"time": 10, "temp": 30}, {"time": 20, "temp": 40}]}'
    )
    p_nan = parse_firing_log(raw_bad_duty)
    assert p_nan.duty_fraction[0] is None

    # CSV missing temperature column caught cleanly by _find_csv_header
    with pytest.raises(ValueError, match="header row"):
        parse_firing_log("time,pressure\n0,1\n10,2\n20,3\n")

    # CSV blank lines + trailing empty row
    csv_blanks = "\n\ntime,temp\n\n0,20\n10,30\n20,40\n\n   \n"
    p_blanks = parse_firing_log(csv_blanks)
    assert len(p_blanks.time_s) == 3

    # Whitespace duty treated as None
    parsed_f = parse_firing_log(
        '{"scale":"c","log":['
        '{"time":0,"temp":20,"duty":" "},'
        '{"time":10,"temp":30},'
        '{"time":20,"temp":40}]}'
    )
    assert parsed_f.duty_fraction[0] is None

    # Single-line JSON or CSV with missing cols in one row
    csv_short = "time,temp\n0,20\n10\n20,40\n30,60\n"
    p_short = parse_firing_log(csv_short)
    assert len(p_short.time_s) == 3
    assert any("Skipped 1" in w for w in p_short.warnings)

    # Test _parse_duty non-finite float branch via direct import
    from kilndesigner.v2.firing_logs import _parse_duty  # pyright: ignore[reportPrivateUsage]

    assert _parse_duty(float("nan")) is None


def test_compare_and_calibrate_fast_fire_yaml() -> None:
    fast_fire = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    raw = """Elapsed,Set Point,TC1 (°C),TC2 (°C),% Output
00:00:00,100,25,27,100%
00:30:00,300,260,280,100%
01:00:00,550,510,530,95%
01:30:00,800,770,790,90%
02:00:00,1000,970,990,85%
02:30:00,1150,1120,1140,80%
03:00:00,1260,1235,1255,75%
03:30:00,1285,1275,1285,60%
"""
    log = parse_firing_log(raw)
    base = compare_and_calibrate_firing_log(fast_fire, log, calibrate=False)
    assert isinstance(base, FiringLogComparison)
    assert base.calibrated is False
    assert base.conductivity_scale == 1.0
    assert base.loss_scale == 1.0
    assert base.rmse_f == pytest.approx(base.rmse_k * 1.8)
    assert base.measured_peak_c == pytest.approx(1280.0)
    assert base.duration_hours == pytest.approx(3.5)
    assert len(base.trace) == 8
    assert isinstance(base.trace[0], FiringLogTracePoint)
    assert len(base.steps) == 3

    cal = compare_and_calibrate_firing_log(fast_fire, log, calibrate=True)
    assert cal.calibrated is True
    assert CONDUCTIVITY_SCALE_BOUNDS[0] <= cal.conductivity_scale <= CONDUCTIVITY_SCALE_BOUNDS[1]
    assert LOSS_SCALE_BOUNDS[0] <= cal.loss_scale <= LOSS_SCALE_BOUNDS[1]
    assert cal.calibrated_rmse_k <= cal.rmse_k + 1e-6
    assert cal.calibrated_rmse_f == pytest.approx(cal.calibrated_rmse_k * 1.8)
    assert len(cal.steps) == 4

    as_dict = cal.to_dict()
    assert json.dumps(as_dict, allow_nan=False)
    assert as_dict["format_name"] == "bartlett_genesis_csv"
    assert as_dict["trace"][0]["time_hr"] == 0.0
    assert len(as_dict["steps"]) == 4


def test_synthetic_recovery_reduces_rmse_and_recovers_scales() -> None:
    spec = _minimal_electric_spec(setting_mass_kg=45.0)
    times = np.linspace(0.0, 5.0 * 3600.0, 61)
    duties = np.where(times < 3.5 * 3600.0, 0.95, 0.25)
    seed_log = ParsedFiringLog(
        format_name="kiln_controller_json",
        time_s=tuple(float(t) for t in times),
        temp_k=tuple(295.15 for _ in times),
        setpoint_k=tuple(None for _ in times),
        duty_fraction=tuple(float(d) for d in duties),
    )

    true_cond = 1.35
    true_loss = 1.45
    synth_temp_k = simulate_firing_log_response(
        spec,
        seed_log,
        conductivity_scale=true_cond,
        loss_scale=true_loss,
        reference_peak_k=1250.0,
    )
    # Match the thermal-property evaluation peak to the generated curve's actual peak
    synth_temp_k = simulate_firing_log_response(
        spec,
        seed_log,
        conductivity_scale=true_cond,
        loss_scale=true_loss,
        reference_peak_k=max(synth_temp_k),
    )
    synth_log = ParsedFiringLog(
        format_name="kiln_controller_json",
        time_s=seed_log.time_s,
        temp_k=synth_temp_k,
        setpoint_k=seed_log.setpoint_k,
        duty_fraction=seed_log.duty_fraction,
    )

    result = compare_and_calibrate_firing_log(spec, synth_log, calibrate=True, max_trace_points=25)
    assert result.rmse_k > 10.0
    assert result.calibrated_rmse_k < 0.05 * result.rmse_k
    assert result.conductivity_scale == pytest.approx(true_cond, abs=0.05)
    assert result.loss_scale == pytest.approx(true_loss, abs=0.08)
    assert len(result.trace) >= 2
    assert len(result.trace) <= 25
    assert result.trace[0].time_hr == 0.0
    assert result.trace[-1].time_hr == pytest.approx(5.0)


def test_compare_branches_geometry_power_modes_and_refusals() -> None:
    times = tuple(float(i * 600) for i in range(10))
    temps_c = [25, 110, 220, 340, 460, 580, 680, 740, 700, 620]
    temps_k = tuple(t + 273.15 for t in temps_c)
    sps_k: tuple[float | None, ...] = tuple(t + 283.15 for t in temps_c)

    # Setpoint-driven (no duty)
    sp_log = ParsedFiringLog(
        format_name="kilnlink_csv",
        time_s=times,
        temp_k=temps_k,
        setpoint_k=sps_k,
        duty_fraction=tuple(None for _ in times),
    )
    # Generic (no duty, no setpoint)
    gen_log = ParsedFiringLog(
        format_name="kilnlink_csv",
        time_s=times,
        temp_k=temps_k,
        setpoint_k=tuple(None for _ in times),
        duty_fraction=tuple(None for _ in times),
    )

    # Circle dome + voltage*current elements
    circ_spec = _minimal_electric_spec(with_voltage_current=True, plan="circle", roof_form="dome")
    res_circ = compare_and_calibrate_firing_log(circ_spec, sp_log, calibrate=False)
    assert res_circ.point_count == 10

    # Circle flat + burners
    burner_spec = _minimal_electric_spec(
        with_elements=False, with_burners=True, plan="circle", roof_form="flat"
    )
    res_burner = compare_and_calibrate_firing_log(burner_spec, gen_log, calibrate=False)
    assert res_burner.duration_hours == pytest.approx(1.5)

    # Rectangle vault + oil drip
    oil_spec = _minimal_electric_spec(
        with_elements=False, with_oil=True, plan="rectangle", roof_form="vault"
    )
    res_oil = compare_and_calibrate_firing_log(oil_spec, gen_log, calibrate=False)
    assert res_oil.measured_peak_c == pytest.approx(740.0)

    # Refusal: no resolvable wall/roof/floor layers
    no_layers = _minimal_electric_spec(with_layers=False)
    with pytest.raises(NotModelledError, match="no resolvable"):
        compare_and_calibrate_firing_log(no_layers, gen_log)

    # Refusal: too few points
    tiny_log = ParsedFiringLog(
        format_name="kilnlink_csv",
        time_s=(0.0, 60.0),
        temp_k=(300.0, 350.0),
        setpoint_k=(None, None),
        duty_fraction=(None, None),
    )
    with pytest.raises(ValueError, match=">= 3"):
        compare_and_calibrate_firing_log(circ_spec, tiny_log)

    # Refusal: max_trace_points < 2
    with pytest.raises(ValueError, match="max_trace_points"):
        compare_and_calibrate_firing_log(circ_spec, gen_log, max_trace_points=1)
