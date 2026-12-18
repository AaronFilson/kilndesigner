"""Tests for structural steel profiles, ironwork sizing/cut-lists, and Phase 1.3 rollouts."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from kilndesigner.resolved import (
    ironwork,
    round_downdraft,
    round_downdraft_report,
    round_electric,
    round_fuel,
    round_fuel_report,
    steel,
    updraft_car,
    updraft_report,
)
from kilndesigner.resolved.build import load
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.resolved.solid import overlaps, pieces
from kilndesigner.resolved.updraft_box import UpdraftBoxKiln
from kilndesigner.resolved.updraft_box import build as build_updraft_box
from kilndesigner.resolved.updraft_car import UpdraftCarKiln

ROOT = Path(__file__).resolve().parents[3]
OLSEN_100 = ROOT / "examples" / "resolved" / "olsen-kit-100.yaml"
OLSEN_CAR = ROOT / "examples" / "resolved" / "olsen-50-car.yaml"
SKUTT = ROOT / "examples" / "resolved" / "skutt-km-1227-3.yaml"
BREDA = ROOT / "examples" / "resolved" / "breda-bottle.yaml"
SINGH = ROOT / "examples" / "resolved" / "singh-coal.yaml"


def test_steel_section_catalog_lookups_and_errors() -> None:
    ang = steel.angle("L3x3x1/4")
    assert ang.sx > 0.0
    assert ang.area > 0.0
    ch = steel.channel("C4x5.4")
    assert ch.depth > 0.0
    assert ch.sx > 0.0
    bar = steel.flat_bar("1/4x2")
    assert bar.area > 0.0
    tube = steel.square_tube("1-1/2x1-1/2x1/8")
    assert tube.sx > 0.0
    bm = steel.i_beam("S6x12.5")
    assert bm.sx > 0.0
    rod = steel.tie_rod_spec("1/2-13")
    assert rod.tensile_area > 0.0
    spr = steel.default_valve_spring()
    assert spr.rate_n_per_m > 0.0

    for fn, bad in (
        (steel.channel, "C99x99"),
        (steel.flat_bar, "9x9"),
        (steel.square_tube, "9x9x1"),
        (steel.i_beam, "W99x99"),
        (steel.tie_rod_spec, "9/8-7"),
    ):
        with pytest.raises(ValueError, match="no "):
            fn(bad)


def test_new_steel_solid_builders_across_axes() -> None:
    ch = steel.channel("C3x4.1")
    bar = steel.flat_bar("1/4x1")
    tube = steel.square_tube("2x2x1/8")
    bm = steel.i_beam("S4x7.7")
    rod_spec = steel.tie_rod_spec("3/8-16")
    spr = steel.default_valve_spring()
    ang = steel.angle("L2x2x1/4")

    members: list[steel.Steel] = [
        steel.ChannelMember("cx", "buckstay", ch, (0.0, 0.0, 0.0), "x", 0.5, "y", 1),
        steel.ChannelMember("cy", "buckstay", ch, (0.0, 0.0, 0.0), "y", 0.5, "z", -1),
        steel.ChannelMember("cz", "buckstay", ch, (0.0, 0.0, 0.0), "z", 0.5, "x", 1),
        steel.BarMember("bx", "brace", bar, (0.0, 0.0, 0.0), "x", 0.4, "y"),
        steel.BarMember("by", "brace", bar, (0.0, 0.0, 0.0), "y", 0.4, "z"),
        steel.BarMember("bz", "brace", bar, (0.0, 0.0, 0.0), "z", 0.4, "x"),
        steel.TubeMember("tx", "stand", tube, (0.0, 0.0, 0.0), "x", 0.4),
        steel.TubeMember("ty", "stand", tube, (0.0, 0.0, 0.0), "y", 0.4),
        steel.TubeMember("tz", "stand", tube, (0.0, 0.0, 0.0), "z", 0.4),
        steel.IBeamMember("ix", "hoist", bm, (0.0, 0.0, 0.0), "x", 0.6),
        steel.IBeamMember("iy", "hoist", bm, (0.0, 0.0, 0.0), "y", 0.6),
        steel.IBeamMember("iz", "hoist", bm, (0.0, 0.0, 0.0), "z", 0.6),
        steel.TieRod("rx", "tie rod", rod_spec, (0.0, 0.0, 0.0), "x", 0.5, spr),
        steel.TieRod("ry", "tie rod", rod_spec, (0.0, 0.0, 0.0), "y", 0.5, None),
        steel.TieRod("rz", "tie rod", rod_spec, (0.0, 0.0, 0.0), "z", 0.5, spr),
        steel.HoopBand("h_full", "hoop", bar, (0.0, 0.0, 0.2), 0.5, 360.0, 0.0, False),
        steel.HoopBand("h_lugs", "hoop", bar, (0.0, 0.0, 0.4), 0.5, 300.0, 30.0, True),
        steel.TrackRail("tr_x", "rail", ang, (0.0, 0.0, 0.0), "x", 0.5),
        steel.TrackRail("tr_y", "rail", ang, (0.0, 0.0, 0.0), "y", 0.5),
    ]
    for m in members:
        assert m.solid.volume > 0.0
        assert m.weight > 0.0
    assert steel.weight(tuple(members)) == pytest.approx(sum(m.weight for m in members))

    with pytest.raises(ValueError, match="web_axis"):
        steel.ChannelMember("bad", "b", ch, (0.0, 0.0, 0.0), "x", 0.5, "x", 1)
    with pytest.raises(ValueError, match="thickness_axis"):
        steel.BarMember("bad", "b", bar, (0.0, 0.0, 0.0), "y", 0.5, "y")


def test_en1993_yield_and_buckstay_frame_sizing_branches() -> None:
    assert ironwork.steel_yield_factor(200.0) == 1.0
    assert ironwork.steel_yield_factor(1200.0) == 0.0
    assert ironwork.steel_yield_factor(550.0) == pytest.approx(0.625)
    assert ironwork.allowable_binding_stress_pa(150.0) == pytest.approx(
        min(ironwork.HWI_ALLOWABLE_PA, ironwork.A36_FU_PA / 5.0)
    )
    assert ironwork.allowable_binding_stress_pa(1300.0) == 0.0

    with pytest.raises(ValueError, match="positive"):
        ironwork.check_buckstay_frame(
            ironwork.ArchThrustInput(
                span_m=1.0,
                rise_m=0.15,
                thickness_m=0.114,
                density_kg_m3=900.0,
                arch_length_m=1.0,
                spring_height_m=1.0,
                buckstay_span_m=1.5,
                buckstay_section=steel.angle("L3x3x1/4"),
                buckstay_count_per_side=0,
            )
        )

    zero_sx = steel.Angle("bad", 0.05, 0.005, 2.0, area=1e-4, sx=0.0)
    with pytest.raises(ValueError, match="non-positive section modulus"):
        ironwork.check_buckstay_frame(
            ironwork.ArchThrustInput(
                span_m=1.0,
                rise_m=0.15,
                thickness_m=0.114,
                density_kg_m3=900.0,
                arch_length_m=1.0,
                spring_height_m=1.0,
                buckstay_span_m=1.5,
                buckstay_section=zero_sx,
                buckstay_count_per_side=2,
            )
        )

    # Passing sprung frame with valve springs + overburden
    ok_res = ironwork.check_buckstay_frame(
        ironwork.ArchThrustInput(
            span_m=1.1,
            rise_m=0.15,
            thickness_m=0.114,
            density_kg_m3=890.0,
            arch_length_m=1.4,
            spring_height_m=1.0,
            buckstay_span_m=1.5,
            buckstay_section=steel.channel("C4x5.4"),
            buckstay_count_per_side=2,
            tie_rod=steel.tie_rod_spec("1/2-13"),
            tie_rod_count=2,
            spring=steel.default_valve_spring(),
            steel_temp_c=110.0,
            overburden_thickness_m=0.064,
            overburden_density_kg_m3=510.0,
        )
    )
    assert ok_res.status == "pass"
    assert ok_res.spring_travel_ok is True
    assert ok_res.spring_temp_ok is True
    assert ok_res.to_dict()["status"] == "pass"
    assert "Buckstay bending stress" in ok_res.markdown()

    # Overstressed buckstay + overstressed small tie rod + hot spring warning + near-solid spring
    heavy = ironwork.check_buckstay_frame(
        ironwork.ArchThrustInput(
            span_m=2.5,
            rise_m=0.25,
            thickness_m=0.228,
            density_kg_m3=2300.0,
            arch_length_m=3.0,
            spring_height_m=1.0,
            buckstay_span_m=1.8,
            buckstay_section=steel.angle("L2x2x3/16"),
            buckstay_count_per_side=2,
            tie_rod=steel.tie_rod_spec("3/8-16"),
            tie_rod_count=1,
            spring=steel.default_valve_spring(),
            springs_per_rod=1,
            thermal_strain=0.02,
            steel_temp_c=650.0,
        )
    )
    assert heavy.status == "overstressed"
    assert heavy.spring_travel_ok is False
    assert heavy.spring_temp_ok is False
    assert any("near solid height" in n for n in heavy.notes)
    assert any("exceeds spring limit" in n for n in heavy.notes)
    assert any("Tie-rod stress exceeds" in n for n in heavy.notes)
    assert "Tie-rod tensile stress" in heavy.markdown()

    # Too hot to carry load at all (temp >= 1200 C)
    melted = ironwork.check_buckstay_frame(
        ironwork.ArchThrustInput(
            span_m=1.0,
            rise_m=0.15,
            thickness_m=0.114,
            density_kg_m3=890.0,
            arch_length_m=1.0,
            spring_height_m=0.8,
            buckstay_span_m=1.4,
            buckstay_section=steel.angle("L3x3x1/4"),
            buckstay_count_per_side=2,
            tie_rod=steel.tie_rod_spec("3/8-16"),
            steel_temp_c=1250.0,
        )
    )
    assert melted.status == "overstressed"


def test_hoop_band_cut_list_and_damper_guide_rails() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        ironwork.check_hoop_band(2.0, 0.5, 0.228, 2100.0, steel.flat_bar("1/4x2"), band_count=0)

    thin_bar = steel.FlatBar("1/8x1/2", 0.003, 0.012, 0.28, area=3.6e-5)
    over = ironwork.check_hoop_band(
        4.5, 0.9, 0.228, 2200.0, thin_bar, band_count=1, band_temp_c=650.0
    )
    assert over.status == "overstressed"
    assert over.to_dict()["status"] == "overstressed"

    melted = ironwork.check_hoop_band(
        2.0, 0.5, 0.228, 2100.0, thin_bar, band_count=1, band_temp_c=1250.0
    )
    assert melted.status == "overstressed"

    assert ironwork.cut_list_markdown(()) == "No steel members modeled."
    bar = steel.flat_bar("1/4x2")
    rails = ironwork.damper_guide_rails("flue damper", -0.2, 0.2, 0.0, 0.4, 1.5, bar)
    assert len(rails) == 3
    assert all(p.solid.volume > 0.0 for p in rails)


def test_olsen_100_oversize_frame_flag_and_updraft_car_rails_hoist() -> None:
    k100 = load(OLSEN_100)
    assert isinstance(k100, UpdraftBoxKiln)
    s100 = build_updraft_box(k100)
    rep100 = updraft_report.report(k100, s100)
    assert rep100.frame_check is not None
    rules = {r.name: r for r in rep100.rules}
    assert "Frame sizing above Olsen's 5 ft kit (p.174)" in rules
    assert "Arch thrust & shop cut list" in rep100.markdown()
    assert "cut_list" in rep100.to_dict()["frame"]

    raw_car: dict[str, Any] = yaml.safe_load(OLSEN_CAR.read_text(encoding="utf-8"))
    raw_car["schema_version"] = raw_car.pop("schema")
    raw_car["frame"]["car_rails"] = {"value": "L2x2x1/4", "choice": "test rails"}
    raw_car["frame"]["overhead_hoist"] = {"value": "S6x12.5", "choice": "test hoist beam"}
    car_kiln = UpdraftCarKiln.model_validate(raw_car)
    car_solid = updraft_car.build(car_kiln)
    assert overlaps(car_solid) == []
    assert len(pieces([p.solid for p in car_solid.parts if p.kind == "steel"])) == 1
    assert any("car rail" in p.name for p in car_solid.parts)
    assert any("hoist beam" in p.name for p in car_solid.parts)


def test_round_electric_stand_and_round_kiln_hoop_reports() -> None:
    kiln = load(SKUTT)
    assert isinstance(kiln, RoundElectricKiln)
    raw = copy.deepcopy(kiln.model_dump())
    raw["stand"]["section"] = {"value": "1-1/2x1-1/2x1/8", "choice": "test tubular stand"}
    k_stand = type(kiln).model_validate(raw)
    s_stand = round_electric.build(k_stand)
    assert s_stand.count("steel") == 8
    assert overlaps(s_stand) == []
    assert len(pieces([p.solid for p in s_stand.parts])) == 1

    breda = load(BREDA)
    assert isinstance(breda, round_fuel.RoundFuelKiln)
    breda_solid = round_fuel.build(breda)
    breda_rep = round_fuel_report.report(breda, breda_solid)
    assert breda_rep.hoop_check is not None
    assert "hoop_check" in breda_rep.to_dict()
    assert "## Hoop tension & iron bands" in breda_rep.markdown()

    singh = load(SINGH)
    assert isinstance(singh, round_downdraft.RoundDowndraftKiln)
    singh_solid = round_downdraft.build(singh)
    singh_rep = round_downdraft_report.report(singh, singh_solid)
    assert singh_rep.hoop_check is not None
    assert "hoop_check" in singh_rep.to_dict()
    assert "## Hoop tension & iron bands" in singh_rep.markdown()
