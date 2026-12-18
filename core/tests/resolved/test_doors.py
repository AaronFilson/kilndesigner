"""Tests for kiln doors: mechanics, thermal clearances, CAD hardware, and rollouts."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from kilndesigner.resolved import (
    box_electric,
    box_electric_report,
    box_gas,
    box_gas_report,
    catenary,
    catenary_report,
    crossdraft,
    crossdraft_report,
    doors,
    fast_fire,
    fast_fire_report,
    steel,
    updraft_car,
    updraft_report,
)
from kilndesigner.resolved.build import load
from kilndesigner.resolved.solid import Solid, overlaps, pieces
from kilndesigner.resolved.steel import IN
from kilndesigner.resolved.updraft_box import UpdraftBoxKiln
from kilndesigner.resolved.updraft_box import build as build_updraft_box

ROOT = Path(__file__).resolve().parents[3]
OLSEN_50 = ROOT / "examples" / "resolved" / "olsen-50-patent.yaml"
OLSEN_CAR = ROOT / "examples" / "resolved" / "olsen-50-car.yaml"
ELECTRIC_BOX = ROOT / "examples" / "resolved" / "example-electric-front-loader.yaml"
KAHLER = ROOT / "examples" / "resolved" / "kahler-salt.yaml"
CROSSDRAFT = ROOT / "examples" / "resolved" / "pnw-hybrid-crossdraft.yaml"
CATENARY = ROOT / "examples" / "resolved" / "example-catenary-gas-kiln.yaml"
FAST_FIRE = ROOT / "examples" / "resolved" / "olsen-fast-fire.yaml"


def test_hinged_door_checks_and_validation() -> None:
    ang = steel.angle("L3x3x1/4")
    bar = steel.flat_bar("1/4x2")
    with pytest.raises(ValueError, match="positive"):
        doors.check_hinged_door(doors.HingedDoorSpec(0.0, 1.0, 0.1, "ifb-k26", ang))
    with pytest.raises(ValueError, match="at least 2 hinges"):
        doors.check_hinged_door(
            doors.HingedDoorSpec(1.0, 1.2, 0.114, "ifb-k26", ang, hinge_count=1)
        )
    zero_sx = steel.Angle("bad", 0.05, 0.005, 2.0, area=1e-4, sx=0.0)
    with pytest.raises(ValueError, match="non-positive section modulus"):
        doors.check_hinged_door(
            doors.HingedDoorSpec(
                1.0, 1.2, 0.114, "ifb-k26", ang, header_section=zero_sx, header_load_n=500.0
            )
        )

    ok_res = doors.check_hinged_door(
        doors.HingedDoorSpec(
            door_width_m=42 * IN,
            door_height_m=56 * IN,
            door_thickness_m=4.5 * IN,
            door_material="ifb-k26",
            frame_section=ang,
            hinge_count=3,
            double_leaf=False,
            seal_distance_m=12.0 * IN,
            gasket_thickness_m=0.5 * IN,
            backup_thickness_m=2.5 * IN,
            backup_material="ifb-bnz20",
            clamp_bar=bar,
            header_section=steel.angle("L4x4x1/4"),
            header_span_m=1.1,
            header_load_n=1200.0,
        )
    )
    assert ok_res.status == "pass"
    assert ok_res.seal_distance_ok is True
    assert ok_res.hard_brick_hinged_warning is False
    assert ok_res.to_dict()["door_type"] == "hinged"
    md = ok_res.markdown()
    assert "Swing clearance radius" in md
    assert "Hinge resultant load" in md

    # Double leaf with warp-zone distance (< 2.5 in) and hard brick warning
    hard_warn = doors.check_hinged_door(
        doors.HingedDoorSpec(
            door_width_m=48 * IN,
            door_height_m=60 * IN,
            door_thickness_m=4.5 * IN,
            door_material="firebrick-high-duty-jet-dp",
            frame_section=ang,
            hinge_count=4,
            double_leaf=True,
            seal_distance_m=2.0 * IN,
        )
    )
    assert hard_warn.door_type == "double-hinged"
    assert hard_warn.hard_brick_hinged_warning is True
    assert hard_warn.status == "warning"
    assert any("Hard brick" in w for w in hard_warn.warnings)
    assert any("warp" in w for w in hard_warn.warnings)

    # Moderate seal distance (between 2.5 and 12 in) + overloaded hinge & header
    over = doors.check_hinged_door(
        doors.HingedDoorSpec(
            door_width_m=72 * IN,
            door_height_m=72 * IN,
            door_thickness_m=9.0 * IN,
            door_material="firebrick-high-duty-jet-dp",
            frame_section=ang,
            hinge_count=2,
            hinge_pin_diameter_m=0.375 * IN,
            seal_distance_m=6.0 * IN,
            header_section=steel.angle("L2x2x3/16"),
            header_load_n=25_000.0,
            steel_temp_c=1300.0,
        )
    )
    assert over.status == "overloaded"
    assert over.seal_distance_ok is False
    assert any("Olsen 12 in" in n for n in over.notes)


def test_trolley_and_bricked_door_checks() -> None:
    ang = steel.angle("L3x3x1/4")
    rail = steel.i_beam("S6x12.5")
    with pytest.raises(ValueError, match="positive"):
        doors.check_trolley_door(
            doors.OverheadTrolleyDoorSpec(0.0, 1.5, 0.2, "ifb-k26", ang, rail, 2.0)
        )
    with pytest.raises(ValueError, match="at least 2 trolley hangers"):
        doors.check_trolley_door(
            doors.OverheadTrolleyDoorSpec(1.0, 1.5, 0.2, "ifb-k26", ang, rail, 2.0, trolley_count=1)
        )

    ok_trolley = doors.check_trolley_door(
        doors.OverheadTrolleyDoorSpec(1.1, 1.6, 0.18, "ifb-k26", ang, rail, 2.5)
    )
    assert ok_trolley.status == "pass"
    assert ok_trolley.swing_radius_m == 0.0
    assert "Trolley rail utilization" in ok_trolley.markdown()

    over_trolley = doors.check_trolley_door(
        doors.OverheadTrolleyDoorSpec(
            2.0,
            2.2,
            0.23,
            "firebrick-high-duty-jet-dp",
            ang,
            steel.i_beam("S4x7.7"),
            4.0,
            steel_temp_c=1250.0,
        )
    )
    assert over_trolley.status == "overloaded"

    with pytest.raises(ValueError, match="positive"):
        doors.check_bricked_door(doors.BrickedDoorSpec(0.0, 1.0, 0.1, "ifb-k26"))

    for orient in ("rowlock", "stretcher", "header"):
        res = doors.check_bricked_door(
            doors.BrickedDoorSpec(
                opening_width_m=0.8,
                opening_height_m=1.4,
                door_thickness_m=0.2286 if orient == "header" else 0.1143,
                door_material="ifb-k26",
                course_orientation=orient,
                opening_area_reduction_m2=0.02,
            )
        )
        assert res.status == "pass"
        assert res.brick_count is not None
        assert res.brick_count > 0
        assert res.slurry_dry_kg is not None
        assert res.slurry_dry_kg > 0.0
        assert "Pitelka 4:6" in res.markdown()


def test_door_cad_builders_have_no_overlaps() -> None:
    single = doors.hinged_door_parts(
        x_hinge=-0.5,
        x_latch=0.5,
        y_face=-0.20,
        y_jamb=0.0,
        z_low=0.0,
        z_high=1.2,
        hinge_zs=(0.2, 0.6, 1.0),
        latch_zs=(0.4, 0.8),
        gasket_thickness_m=0.025,
        clamp_bar=steel.flat_bar("1/4x2"),
    )
    assert len(single) == 7
    assert overlaps(Solid(None, tuple(single))) == []

    dbl = doors.double_hinged_door_parts(
        x_left=-0.6,
        x_right=0.6,
        y_face=-0.20,
        y_jamb=0.0,
        z_low=0.0,
        z_high=1.2,
        hinge_zs=(0.2, 0.6, 1.0),
        latch_zs=(0.4, 0.8),
        clamp_bar=steel.flat_bar("1/4x2"),
        gasket_thickness_m=0.025,
    )
    assert any(p.name == "center astragal clamp" for p in dbl)
    assert overlaps(Solid(None, tuple(dbl))) == []

    trolley = doors.trolley_door_parts(
        x_center=0.0,
        y_face=-0.18,
        door_width_m=0.95,
        door_low_z=0.0,
        door_high_z=1.5,
        door_thickness_m=0.18,
        door_material="ifb-k26",
        frame_section=steel.angle("L3x3x1/4"),
        rail_section=steel.i_beam("S6x12.5"),
        rail_span_m=2.2,
    )
    trolley_solid = Solid(None, tuple(trolley))
    assert overlaps(trolley_solid) == []
    assert len(pieces([p.solid for p in trolley])) == 1


def test_door_rollouts_across_kiln_families() -> None:
    # Updraft box & car
    u50 = load(OLSEN_50)
    assert isinstance(u50, UpdraftBoxKiln)
    r50 = updraft_report.report(u50, build_updraft_box(u50))
    assert r50.door_check is not None
    assert "door_check" in r50.to_dict()
    assert "## Door mechanics & clearances" in r50.markdown()

    uc = load(OLSEN_CAR)
    assert isinstance(uc, updraft_car.UpdraftCarKiln)
    rc = updraft_report.report(uc, updraft_car.build(uc))
    assert rc.door_check is not None
    assert rc.door_check.door_type == "bricked-stretcher"

    # Box electric with optional hinged hardware + perimeter gasket
    be_base = load(ELECTRIC_BOX)
    assert isinstance(be_base, box_electric.BoxElectricKiln)
    raw_be = copy.deepcopy(be_base.model_dump())
    raw_be["door"]["hinged"] = {"value": 1, "choice": "test hinged door hardware"}
    raw_be["door"]["gasket"] = {"value": "0.5 in", "choice": "test ceramic fiber gasket"}
    be_hinged = box_electric.BoxElectricKiln.model_validate(raw_be)
    s_be = box_electric.build(be_hinged)
    assert s_be.count("hardware") == 5
    assert s_be.count("gasket") == 1
    assert overlaps(s_be) == []
    assert len(pieces([p.solid for p in s_be.parts])) == 1
    r_be = box_electric_report.report(be_hinged, s_be)
    assert r_be.door_check is not None
    assert "door_check" in r_be.to_dict()
    assert "## Door mechanics & clearances" in r_be.markdown()

    # Negative gasket rejected cleanly
    raw_bad = copy.deepcopy(be_base.model_dump())
    raw_bad["door"]["gasket"] = {"value": "-0.5 in", "choice": "bad"}
    with pytest.raises(ValueError, match="non-negative"):
        box_electric.BoxElectricGeometry.of(box_electric.BoxElectricKiln.model_validate(raw_bad))

    # Bricked doors across box_gas, crossdraft, catenary, fast_fire
    kg = load(KAHLER)
    assert isinstance(kg, box_gas.BoxGasKiln)
    rg = box_gas_report.report(kg, box_gas.build(kg))
    assert rg.door_check is not None
    assert "door_check" in rg.to_dict()

    kc = load(CROSSDRAFT)
    assert isinstance(kc, crossdraft.CrossdraftKiln)
    rcd = crossdraft_report.report(kc, crossdraft.build(kc))
    assert rcd.door_check is not None
    assert "door_check" in rcd.to_dict()

    kcat = load(CATENARY)
    assert isinstance(kcat, catenary.CatenaryKiln)
    rcat = catenary_report.report(kcat, catenary.build(kcat))
    assert rcat.door_check is not None
    assert "door_check" in rcat.to_dict()

    kff = load(FAST_FIRE)
    assert isinstance(kff, fast_fire.FastFireKiln)
    rff = fast_fire_report.report(kff, fast_fire.build(kff))
    assert rff.door_check is not None
    assert rff.door_check.door_type == "bricked-rowlock"
    assert "door_check" in rff.to_dict()
