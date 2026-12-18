"""Tests for multi-chamber & climbing kilns (Olsen 3-chamber gas, Kitade Tojilo, Blakebrough)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import (
    chamber_kiln,
    chamber_kiln_drawing,
    chamber_kiln_heat,
    chamber_kiln_report,
)
from kilndesigner.resolved.build import geometry, kind_of, load, solid
from kilndesigner.resolved.chamber_kiln import ChamberKiln, ChamberKilnGeometry, build
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.laid import IN
from kilndesigner.resolved.report import FT3
from kilndesigner.resolved.solid import overlaps, pieces

ROOT = Path(__file__).resolve().parents[3]
OLSEN = ROOT / "examples" / "resolved" / "olsen-three-chamber.yaml"
KITADE = ROOT / "examples" / "resolved" / "kitade-tojilo.yaml"
BLAKEBROUGH = ROOT / "examples" / "resolved" / "blakebrough-sturt.yaml"
KYOTO = ROOT / "examples" / "resolved" / "kyoto-climbing.yaml"
SUZUKI = ROOT / "examples" / "resolved" / "suzuki-kyoto.yaml"
TOBE = ROOT / "examples" / "resolved" / "tobe.yaml"
HOTCHKISS = ROOT / "examples" / "resolved" / "hotchkiss-raw-clay.yaml"


def _variant(path: Path, **changes: Any) -> ChamberKiln:
    kiln = load(path)
    assert isinstance(kiln, ChamberKiln)
    raw = copy.deepcopy(kiln.model_dump())
    for key_path, val in changes.items():
        section, field = key_path.split("__")
        if val is None:
            raw[section][field] = None
        else:
            raw[section][field] = {"value": val, "choice": "test override"}
    return ChamberKiln.model_validate(raw)


@pytest.fixture(scope="module")
def olsen_kiln() -> ChamberKiln:
    kiln = load(OLSEN)
    assert isinstance(kiln, ChamberKiln)
    return kiln


@pytest.fixture(scope="module")
def kitade_kiln() -> ChamberKiln:
    kiln = load(KITADE)
    assert isinstance(kiln, ChamberKiln)
    return kiln


@pytest.fixture(scope="module")
def blake_kiln() -> ChamberKiln:
    kiln = load(BLAKEBROUGH)
    assert isinstance(kiln, ChamberKiln)
    return kiln


@pytest.fixture(scope="module")
def olsen_solid(olsen_kiln: ChamberKiln) -> chamber_kiln.ChamberKilnSolid:
    return build(olsen_kiln)


@pytest.fixture(scope="module")
def kitade_solid(kitade_kiln: ChamberKiln) -> chamber_kiln.ChamberKilnSolid:
    return build(kitade_kiln)


@pytest.fixture(scope="module")
def blake_solid(blake_kiln: ChamberKiln) -> chamber_kiln.ChamberKilnSolid:
    return build(blake_kiln)


def test_wave_b_geometries_and_solids(
    olsen_kiln: ChamberKiln,
    kitade_kiln: ChamberKiln,
    blake_kiln: ChamberKiln,
    olsen_solid: chamber_kiln.ChamberKilnSolid,
    kitade_solid: chamber_kiln.ChamberKilnSolid,
    blake_solid: chamber_kiln.ChamberKilnSolid,
) -> None:
    go = geometry(olsen_kiln)
    gk = geometry(kitade_kiln)
    gb = geometry(blake_kiln)
    assert isinstance(go, ChamberKilnGeometry)
    assert isinstance(gk, ChamberKilnGeometry)
    assert isinstance(gb, ChamberKilnGeometry)

    # Olsen p. 224: 120 cu ft per chamber, 3 chambers, 17 in quarter-width chimney
    assert go.single_chamber_volume / FT3 == pytest.approx(120.06, rel=1e-2)
    assert go.total_chamber_volume == pytest.approx(3.0 * go.single_chamber_volume)
    assert go.chimney_area == pytest.approx(17.0 * 17.0 * IN**2)

    # Kitade pp. 202-203: 33% stepped climb slope, 12 in square chimney
    assert 100.0 * gk.step_rise / (gk.depth + gk.wall) == pytest.approx(32.89, rel=1e-2)
    assert gk.chimney_area == pytest.approx(12.0 * 12.0 * IN**2)

    # Blakebrough p. 205: pointed vault, sunken channel, 11.25 in chimney
    assert gb.arch_shape == "pointed"
    assert gb.vault_curve(0).radius > gb.depth * 0.5
    assert gb.chimney_area == pytest.approx(11.25 * 11.25 * IN**2)
    assert gb.inlet_area == pytest.approx(6.0 * 4.5 * 9.0 * IN**2)

    for built in (olsen_solid, kitade_solid, blake_solid):
        assert overlaps(built) == []
        masonry = [p.solid for p in built.parts if p.kind not in ("burner", "damper")]
        assert len(pieces(masonry)) == 1

    assert len(solid(blake_kiln).parts) == len(blake_solid.parts)


def test_wave_b_reports_physics_and_drawings(
    olsen_kiln: ChamberKiln,
    kitade_kiln: ChamberKiln,
    blake_kiln: ChamberKiln,
    olsen_solid: chamber_kiln.ChamberKilnSolid,
    kitade_solid: chamber_kiln.ChamberKilnSolid,
    blake_solid: chamber_kiln.ChamberKilnSolid,
) -> None:
    for kiln, built in (
        (olsen_kiln, olsen_solid),
        (kitade_kiln, kitade_solid),
        (blake_kiln, blake_solid),
    ):
        kind = kind_of(kiln)
        assert kind.draft is not None
        rep = kind.report(kiln, built)
        assert isinstance(rep, chamber_kiln_report.ChamberKilnReport)
        assert rep.firing.reached is True
        assert rep.empty.reached is True
        t_rate = kiln.rating.temperature.kelvin()
        assert kind.loss(kiln, t_rate).total > 0.0
        assert kind.fire(kiln).reached is True
        d_pa = kind.draft(kiln, t_rate)
        assert d_pa > (-1e-3 if kiln.fire.mode.text() == "wood" else 0.0)

        data = rep.to_dict()
        assert data["name"] == kiln.name
        assert data["firing"]["reached"] is True
        md = rep.markdown()
        assert kiln.name in md

        fig = kind.sheet(kiln, built)
        try:
            assert isinstance(fig, Figure)
            assert label_clashes(fig) == []
            assert geometry_label_clashes(fig) == []
        finally:
            fig.clear()

        hc = kind.heat_chart(kiln, rep)
        hc.clear()


def test_chamber_kiln_variants_and_refusals(
    olsen_kiln: ChamberKiln,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Rectangular door, both sides, door-centered spy hole, & wood chamber without printed checks
    rect = _variant(
        BLAKEBROUGH,
        door__shape="rectangular",
        door__side="both",
        door__spy_z=None,
        printed__chimney_width=None,
    )
    built_rect = build(rect)
    assert overlaps(built_rect) == []
    assert len(pieces([p.solid for p in built_rect.parts if p.kind != "damper"])) == 1
    assert chamber_kiln_heat.wood_settled(rect, 1400.0).kept > 0.0
    rep_rect = chamber_kiln_report.report(rect, built_rect)
    assert rep_rect.checks == ()
    fig = chamber_kiln_drawing.draw(rect, built_rect)
    fig.clear()

    # Single-chamber gas burner kiln (exercises count==1 gas chimney & inside() without partitions)
    gas1 = _variant(
        OLSEN,
        chambers__count=1,
        chambers__step_rise="0 in",
        burners__count=2,
        printed__chamber_volume=None,
        printed__gas_input=None,
        printed__chimney_width=None,
    )
    g1_solid = build(gas1)
    assert overlaps(g1_solid) == []
    assert len(chamber_kiln_heat.inside(gas1)) == 1
    rep_gas1 = chamber_kiln_report.report(gas1, g1_solid)
    assert rep_gas1.checks == ()

    # Flame & inside error guards
    raw_no_b = copy.deepcopy(olsen_kiln.model_dump())
    raw_no_b["burners"] = None
    no_b = ChamberKiln.model_validate(raw_no_b)
    with pytest.raises(ValueError, match=r".+"):
        chamber_kiln_heat.flame(no_b)
    with pytest.raises(ValueError, match="gas-burners mode requires"):
        ChamberKilnGeometry.of(no_b)

    bad_fuel = _variant(OLSEN, burners__fuel="kerosene")
    with pytest.raises(ValueError, match="unsupported burner fuel"):
        chamber_kiln_heat.flame(bad_fuel)

    mat = library.material(olsen_kiln.chambers.material.text())
    no_heat = mat.model_copy(update={"specific_heat": None})

    def _no_heat(_id: str) -> library.Material:
        return no_heat

    monkeypatch.setattr(library, "material", _no_heat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        chamber_kiln_heat.inside(olsen_kiln)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        chamber_kiln_heat.inside(gas1)
    monkeypatch.undo()

    # Validate geometry refusal branches cleanly across all 3 modes
    for base, patch in (
        (BLAKEBROUGH, {"arch__shape": "flat"}),
        (BLAKEBROUGH, {"firebox__mode": "rocket"}),
        (BLAKEBROUGH, {"door__side": "front"}),
        (BLAKEBROUGH, {"door__shape": "oval"}),
        (BLAKEBROUGH, {"door__spy_shape": "square"}),
        (BLAKEBROUGH, {"fire__mode": "coal"}),
        (BLAKEBROUGH, {"brick__length": "0 in"}),
        (BLAKEBROUGH, {"chambers__width": "0 in"}),
        (BLAKEBROUGH, {"arch__rise": "0 in"}),
        (BLAKEBROUGH, {"door__width": "60 in"}),
        (BLAKEBROUGH, {"door__spy_width": "0 in"}),
        (BLAKEBROUGH, {"door__spy_z": "80 in"}),
        (BLAKEBROUGH, {"partitions__flue_count": 0}),
        (BLAKEBROUGH, {"partitions__flue_width": "40 in"}),
        (BLAKEBROUGH, {"exit__count": 0}),
        (BLAKEBROUGH, {"exit__width": "15 in"}),
        (BLAKEBROUGH, {"chimney__wall": "0 in"}),
        (BLAKEBROUGH, {"chimney__height": "4 in"}),
        (BLAKEBROUGH, {"setting__tiers": 0}),
        (BLAKEBROUGH, {"setting__shelf_width": "80 in"}),
        (BLAKEBROUGH, {"firebox__inlet_width": "0 in"}),
        (BLAKEBROUGH, {"firebox__inlet_count": 20}),
        (BLAKEBROUGH, {"firebox__grate_bar_width": "12 in"}),
        (BLAKEBROUGH, {"firebox__depth": "42 in"}),
        (OLSEN, {"chambers__step_rise": "0 in"}),
        (OLSEN, {"burners__port_width": "0 in"}),
        (OLSEN, {"burners__bagwall_thickness": "30 in"}),
        (KITADE, {"firebox__trough_length": "0 in"}),
        (KITADE, {"firebox__roof_angle": 75}),
        (KITADE, {"firebox__trough_length": "45 in"}),
        (KITADE, {"firebox__air_count": 10}),
        (KYOTO, {"chimney__shape": "hexagonal"}),
        (KYOTO, {"firebox__dome_rise": "0 in"}),
        (KYOTO, {"firebox__inlet_width": "30 in"}),
        (KYOTO, {"firebox__air_width": "30 in"}),
        (KYOTO, {"firebox__stoke_width": "60 in"}),
        (KYOTO, {"arch__overcoat_material": None}),
        (KYOTO, {"arch__overcoat_thickness": "0 in"}),
        (HOTCHKISS, {"chimney__pipe_height": "360 in"}),
    ):
        with pytest.raises(ValueError, match=r".+"):
            ChamberKilnGeometry.of(_variant(base, **patch))


def test_wave1_climbing_reference_kilns() -> None:
    """Kyoto, Suzuki, Tobe, and Hotchkiss climbing kilns pass geometry, heat, report, & sheet."""
    for path in (KYOTO, SUZUKI, TOBE, HOTCHKISS):
        kiln = load(path)
        assert isinstance(kiln, ChamberKiln)
        kind = kind_of(kiln)
        g = geometry(kiln)
        assert isinstance(g, ChamberKilnGeometry)
        t_rate = kiln.rating.temperature.kelvin()
        assert kind.loss(kiln, t_rate).total > 0.0
        assert kind.draft is not None
        assert kind.draft(kiln, t_rate) > -1e-3

    # Circular vault with overcoat (exercises VaultCurve("circular", ...).ring_polygons offset path)
    kitade_ov = _variant(
        KITADE,
        arch__overcoat_thickness="2 in",
        arch__overcoat_material="clay-straw-earth-overcoat",
    )
    kitade_ov_solid = build(kitade_ov)
    assert overlaps(kitade_ov_solid) == []
    assert any(
        p.kind == "overcoat" and p.material == "clay-straw-earth-overcoat"
        for p in kitade_ov_solid.parts
    )

    # Full build, report, sheet & clash checks on fast multi-chamber fixtures covering all branches
    kyoto_2 = _variant(KYOTO, chambers__count=2)
    suzuki_2 = _variant(SUZUKI, chambers__count=2)
    hotchkiss_kiln = load(HOTCHKISS)
    assert isinstance(hotchkiss_kiln, ChamberKiln)
    for kiln in (hotchkiss_kiln, kyoto_2, suzuki_2):
        kind = kind_of(kiln)
        built = build(kiln)
        assert overlaps(built) == []
        masonry = [p.solid for p in built.parts if p.kind not in ("burner", "damper")]
        assert len(pieces(masonry)) == 1
        assert any(
            p.name.startswith("firebox arch v") and p.material == "tatami-fireclay-brick"
            for p in built.parts
        )
        assert any(
            p.name.startswith("firebox front wall") and p.material == "firebrick-high-duty-jet-dp"
            for p in built.parts
        )
        if kiln is not hotchkiss_kiln:
            assert any(
                p.kind == "arch" and p.material == "tatami-fireclay-brick" for p in built.parts
            )
            assert any(
                p.name.startswith("ch1 vault overcoat ")
                and p.kind == "overcoat"
                and p.material == "clay-straw-earth-overcoat"
                for p in built.parts
            )
        rep = kind.report(kiln, built)
        assert isinstance(rep, chamber_kiln_report.ChamberKilnReport)
        assert rep.firing.reached is True
        assert rep.empty.reached is True
        assert "firebox walls" in rep.loss.parts
        assert "firebox dome" in rep.loss.parts
        assert any(r.name == "Brick limit, firebox dome" for r in rep.rules)
        fig = kind.sheet(kiln, built)
        try:
            assert isinstance(fig, Figure)
            assert label_clashes(fig) == []
            assert geometry_label_clashes(fig) == []
        finally:
            fig.clear()
        hc = kind.heat_chart(kiln, rep)
        hc.clear()
