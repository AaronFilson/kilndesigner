"""Tests for burner plumbing hydraulics, safety interlocks, CAD trains, and rollouts."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from kilndesigner.resolved import (
    box_gas,
    box_gas_report,
    catenary,
    catenary_report,
    chamber_kiln,
    chamber_kiln_report,
    crossdraft,
    crossdraft_report,
    downdraft_fuel,
    downdraft_fuel_report,
    plumbing,
    updraft_box,
    updraft_report,
)
from kilndesigner.resolved.build import load
from kilndesigner.resolved.model import Value
from kilndesigner.resolved.solid import Solid, overlaps, pieces

ROOT = Path(__file__).resolve().parents[3]
OLSEN_24 = ROOT / "examples" / "resolved" / "olsen-kit-24.yaml"
KAHLER = ROOT / "examples" / "resolved" / "kahler-salt.yaml"
CROSSDRAFT = ROOT / "examples" / "resolved" / "pnw-hybrid-crossdraft.yaml"
CATENARY = ROOT / "examples" / "resolved" / "example-catenary-gas-kiln.yaml"
THREE_CHAMBER = ROOT / "examples" / "resolved" / "olsen-three-chamber.yaml"
OIL_DRIP = ROOT / "examples" / "resolved" / "olsen-oil-drip.yaml"


def test_orifice_hydraulics_blower_nfpa54_and_tank_vaporization() -> None:
    with pytest.raises(ValueError, match="positive"):
        plumbing.orifice_flow_cfh(0.0, 11.0, 1.53)
    with pytest.raises(ValueError, match="positive"):
        plumbing.size_orifice_drill(0.0, 11.0)

    p_orif = plumbing.size_orifice_drill(200_000.0, 11.0, "propane")
    assert p_orif.drill_name in dict(plumbing.DRILL_SIZES_IN)
    assert p_orif.actual_btu_hr > 100_000.0

    ng_orif = plumbing.size_orifice_drill(75_000.0, 8.0, "natural-gas")
    assert ng_orif.actual_btu_hr > 40_000.0

    with pytest.raises(ValueError, match="non-negative"):
        plumbing.dayton_1tdt8_cfm(-0.1)
    assert plumbing.dayton_1tdt8_cfm(0.0, "high") == pytest.approx(797.0)
    assert plumbing.dayton_1tdt8_cfm(0.0, "low") == pytest.approx(549.0)
    assert plumbing.dayton_1tdt8_cfm(1.5, "high") == 0.0
    assert plumbing.dayton_1tdt8_cfm(0.45, "high") == pytest.approx(660.0)

    with pytest.raises(ValueError, match="positive"):
        plumbing.check_forced_air_blower(0.0, 2)
    run_pt = plumbing.check_forced_air_blower(
        350_000.0, 2, tee_mode="air-in-run", blower_speed="high", bleed_cfm=300.0
    )
    branch_pt = plumbing.check_forced_air_blower(
        350_000.0, 2, tee_mode="air-in-branch", blower_speed="high", bleed_cfm=300.0
    )
    assert branch_pt.tee_dp_in_wc > run_pt.tee_dp_in_wc
    assert run_pt.surge_warning is False
    assert run_pt.iso5167_orifice_in > 0.5

    low_flow = plumbing.check_forced_air_blower(80_000.0, 2, blower_speed="low")
    assert low_flow.surge_warning is True
    assert low_flow.motor_cooling_warning is True

    with pytest.raises(ValueError, match="positive"):
        plumbing.nfpa54_pipe_capacity_btu_hr("3/4", 0.0)
    with pytest.raises(ValueError, match="unknown nominal pipe size"):
        plumbing.nfpa54_pipe_capacity_btu_hr("9in", 20.0)
    assert plumbing.select_nfpa54_pipe(250_000.0, 20.0, "propane", "11_wc") in ("1/2", "3/4")
    assert plumbing.select_nfpa54_pipe(5_000_000.0, 50.0, "propane", "10_psig") == "1-1/4"
    assert plumbing.select_nfpa54_pipe(18_000_000.0, 50.0, "propane", "10_psig") == "2"
    assert plumbing.select_nfpa54_pipe(50_000_000.0, 100.0, "natural-gas", "11_wc") == "2"

    assert plumbing.tank_vaporization_btu_hr("100lb", -10.0) == pytest.approx(25_000.0)
    assert plumbing.tank_vaporization_btu_hr("100lb", 75.0) == pytest.approx(79_700.0)
    assert plumbing.tank_vaporization_btu_hr("250gal", 40.0) > 200_000.0
    assert plumbing.tank_vaporization_btu_hr("300gal", 40.0) > 200_000.0


def test_plumbing_safety_interlocks_galvanized_tank_and_bom() -> None:
    with pytest.raises(ValueError, match="positive"):
        plumbing.check_plumbing(plumbing.PlumbingSpec("venturi", "propane", 0, 100_000.0))

    # Passing forced-air pipe setup with Tier-2 interlock + bleed gate + black iron
    ok_fa = plumbing.check_plumbing(
        plumbing.PlumbingSpec(
            topology="forced-air-pipe",
            fuel="propane",
            burner_count=2,
            total_btu_hr=400_000.0,
            airflow_switch=True,
            solenoid_valve=True,
            pilot_safety=True,
            tank_type="250gal",
            ambient_f=40.0,
            bleed_cfm=280.0,
        )
    )
    assert ok_fa.status == "pass"
    assert ok_fa.tier2_interlock_ok is True
    assert ok_fa.galvanized_hazard is False
    assert "Dayton 1TDT8" in ok_fa.markdown()
    assert "AFS-222-112" in ok_fa.bom_markdown()
    assert ok_fa.to_dict()["status"] == "pass"

    # Insufficient blower + tank + galvanized zinc hazard + missing Tier-2 + air-in-branch
    bad_fa = plumbing.check_plumbing(
        plumbing.PlumbingSpec(
            topology="forced-air-pipe",
            fuel="propane",
            burner_count=4,
            total_btu_hr=2_000_000.0,
            galvanized=True,
            pipe_temp_c=500.0,
            airflow_switch=False,
            solenoid_valve=False,
            tank_type="100lb",
            ambient_f=20.0,
            tee_mode="air-in-branch",
            blower_speed="low",
        )
    )
    assert bad_fa.status == "insufficient"
    assert bad_fa.galvanized_hazard is True
    assert bad_fa.tier2_interlock_ok is False
    assert any("zinc" in w for w in bad_fa.warnings)
    assert any("Tier-2" in w for w in bad_fa.warnings)
    assert any("Propane tank" in w for w in bad_fa.warnings)
    assert any("air-in-RUN" in n or "Air-in-RUN" in n for n in bad_fa.notes)

    # Surge warning only (valid capacity, flow < 35% free-air peak, status == warning)
    surge = plumbing.check_plumbing(
        plumbing.PlumbingSpec(
            topology="forced-air-pipe",
            fuel="propane",
            burner_count=2,
            total_btu_hr=120_000.0,
            airflow_switch=True,
            solenoid_valve=True,
            tank_type="500gal",
        )
    )
    assert surge.status == "warning"
    assert any("surge" in w for w in surge.warnings)

    # 10 psig single-stage note + oil drip
    hp_vent = plumbing.check_plumbing(
        plumbing.PlumbingSpec(
            topology="venturi",
            fuel="natural-gas",
            burner_count=4,
            total_btu_hr=300_000.0,
            pressure_mode="10_psig",
            regulator_stage="single",
        )
    )
    assert hp_vent.status == "pass"
    assert hp_vent.tank_capacity_btu_hr is None
    assert any("UL 569" in n for n in hp_vent.notes)

    oil = plumbing.check_plumbing(
        plumbing.PlumbingSpec(
            topology="oil-drip", fuel="oil", burner_count=3, total_btu_hr=300_000.0
        )
    )
    assert oil.orifice is None
    assert oil.nfpa54_pipe_size == "1/2"
    assert oil.to_dict()["orifice"] is None


def test_plumbing_config_and_cad_trains() -> None:
    raw_cfg: dict[str, Any] = {
        "topology": {"value": "forced-air-pipe", "choice": "test"},
        "manifold_pressure": {"value": "11 in WC", "choice": "test"},
        "supply_run": {"value": "25 ft", "choice": "test"},
        "pressure_mode": {"value": "10 psig", "choice": "test"},
        "regulator_stage": {"value": "single", "choice": "test"},
        "galvanized": {"value": 1, "choice": "test"},
        "pipe_temp": {"value": "900 degF", "choice": "test"},
        "airflow_switch": {"value": 1, "choice": "test"},
        "solenoid_valve": {"value": 1, "choice": "test"},
        "pilot_safety": {"value": 1, "choice": "test"},
        "tank_type": {"value": "250gal", "choice": "test"},
        "tee_mode": {"value": "air-in-branch", "choice": "test"},
        "blower_speed": {"value": "low", "choice": "test"},
        "bleed_cfm": {"value": 250, "choice": "test"},
    }
    cfg = plumbing.PlumbingConfig.model_validate(raw_cfg)
    spec = plumbing.spec_from_config(
        cfg,
        default_topology="venturi",
        fuel="propane",
        burner_count=2,
        total_btu_hr=300_000.0,
    )
    assert spec.topology == "forced-air-pipe"
    assert spec.galvanized is True
    assert spec.blower_speed == "low"
    assert spec.tee_mode == "air-in-branch"
    assert plumbing.pressure_in_wc(Value(value="11 inch_H2O", choice="pint")) == pytest.approx(
        11.0, rel=1e-3
    )
    assert plumbing.pressure_in_wc(Value(value="10 in WC", choice="yaml")) == pytest.approx(
        10.0, rel=1e-3
    )

    bad_cfg = plumbing.PlumbingConfig.model_validate(
        {"topology": {"value": "plasma-arc", "choice": "bad"}}
    )
    with pytest.raises(ValueError, match="unknown plumbing topology"):
        plumbing.spec_from_config(
            bad_cfg,
            default_topology="venturi",
            fuel="propane",
            burner_count=2,
            total_btu_hr=100_000.0,
        )

    with pytest.raises(ValueError, match="positive"):
        plumbing.plumbing_parts(
            header_start=(0.0, 0.0, 0.5),
            header_axis="x",
            header_length=0.0,
            burner_anchors=(),
            topology="venturi",
        )

    # X-axis blower train + zero-dist spud + distant spud: zero overlaps, connected
    parts = plumbing.plumbing_parts(
        header_start=(-0.6, -0.2, 0.4),
        header_axis="x",
        header_length=1.2,
        burner_anchors=((-0.6, -0.2, 0.4), (0.0, 0.0, 0.4), (0.4, 0.0, 0.4)),
        topology="forced-air-pipe",
    )
    assert len(parts) == 2
    s_train = Solid(None, tuple(parts))
    assert overlaps(s_train) == []
    assert len(pieces([p.solid for p in parts])) == 1


def test_plumbing_rollouts_across_gas_and_oil_kilns() -> None:
    # 1. Olsen 24 with optional center_burners + CAD plumbing train
    raw24: dict[str, Any] = yaml.safe_load(OLSEN_24.read_text(encoding="utf-8"))
    raw24["schema_version"] = raw24.pop("schema")
    raw24["burners"]["center_burners"] = {"value": 2, "choice": "Olsen Fig. 6-63 center pair"}
    raw24["plumbing"] = {
        "topology": {"value": "venturi", "choice": "Olsen MR750 natural-gas venturi manifold"}
    }
    k24 = updraft_box.UpdraftBoxKiln.model_validate(raw24)
    s24 = updraft_box.build(k24)
    assert s24.count("plumbing") == 1
    assert overlaps(s24) == []
    r24 = updraft_report.report(k24, s24)
    assert r24.plumbing_check is not None
    assert "plumbing_check" in r24.to_dict()
    assert "## Burner plumbing & BOM" in r24.markdown()
    assert r24.plumbing_check.bom[-1].quantity == 10

    # 2. Box gas (Kahler MB200), Crossdraft, Catenary, Chamber kiln, Oil drip
    kg = load(KAHLER)
    assert isinstance(kg, box_gas.BoxGasKiln)
    raw_kg = copy.deepcopy(kg.model_dump())
    raw_kg["plumbing"] = {
        "topology": {"value": "power-burner", "choice": "MB200 packaged blower"},
        "airflow_switch": {"value": 1, "choice": "AFS-222-112"},
        "solenoid_valve": {"value": 1, "choice": "ASCO 8214G030"},
    }
    kg_p = box_gas.BoxGasKiln.model_validate(raw_kg)
    skg = box_gas.build(kg_p)
    assert skg.count("plumbing") == 1
    assert skg.count("blower") == 1
    assert overlaps(skg) == []
    rg = box_gas_report.report(kg_p, skg)
    assert rg.plumbing_check is not None
    assert rg.plumbing_check.topology == "power-burner"

    kc = load(CROSSDRAFT)
    assert isinstance(kc, crossdraft.CrossdraftKiln)
    rcd = crossdraft_report.report(kc, crossdraft.build(kc))
    assert rcd.plumbing_check is not None
    assert "plumbing_check" in rcd.to_dict()

    kcat = load(CATENARY)
    assert isinstance(kcat, catenary.CatenaryKiln)
    rcat = catenary_report.report(kcat, catenary.build(kcat))
    assert rcat.plumbing_check is not None
    assert "plumbing_check" in rcat.to_dict()

    k3c = load(THREE_CHAMBER)
    assert isinstance(k3c, chamber_kiln.ChamberKiln)
    r3c = chamber_kiln_report.report(k3c, chamber_kiln.build(k3c))
    assert r3c.plumbing_check is not None
    assert "plumbing_check" in r3c.to_dict()
    assert "## Burner plumbing & BOM" in r3c.markdown()

    koil = load(OIL_DRIP)
    assert isinstance(koil, downdraft_fuel.DowndraftFuelKiln)
    roil = downdraft_fuel_report.report(koil, downdraft_fuel.build(koil))
    assert roil.plumbing_check is not None
    assert roil.plumbing_check.topology == "oil-drip"
    assert "plumbing_check" in roil.to_dict()
    assert "## Burner plumbing & BOM" in roil.markdown()
