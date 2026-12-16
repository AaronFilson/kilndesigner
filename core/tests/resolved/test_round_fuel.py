"""Tests for circular updraft wood-fired bottle kilns (`breda-bottle`)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import (
    round_fuel,
    round_fuel_heat,
    round_fuel_report,
)
from kilndesigner.resolved.build import geometry, kind_of, load, solid
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.laid import IN
from kilndesigner.resolved.round_fuel import RoundFuelGeometry, RoundFuelKiln, build
from kilndesigner.resolved.solid import overlaps, pieces

ROOT = Path(__file__).resolve().parents[3]
BREDA = ROOT / "examples" / "resolved" / "breda-bottle.yaml"


def _variant(**changes: Any) -> RoundFuelKiln:
    kiln = load(BREDA)
    assert isinstance(kiln, RoundFuelKiln)
    raw = copy.deepcopy(kiln.model_dump())
    for key_path, val in changes.items():
        section, field = key_path.split("__")
        if val is None:
            raw[section][field] = None
        else:
            raw[section][field] = {"value": val, "choice": "test override"}
    return RoundFuelKiln.model_validate(raw)


@pytest.fixture(scope="module")
def breda_kiln() -> RoundFuelKiln:
    kiln = load(BREDA)
    assert isinstance(kiln, RoundFuelKiln)
    return kiln


@pytest.fixture(scope="module")
def breda_solid(breda_kiln: RoundFuelKiln) -> round_fuel.RoundFuelSolid:
    return build(breda_kiln)


@pytest.fixture(scope="module")
def breda_rep(
    breda_kiln: RoundFuelKiln, breda_solid: round_fuel.RoundFuelSolid
) -> round_fuel_report.RoundFuelReport:
    return round_fuel_report.report(breda_kiln, breda_solid)


def test_breda_geometry_and_solid(
    breda_kiln: RoundFuelKiln, breda_solid: round_fuel.RoundFuelSolid
) -> None:
    g = geometry(breda_kiln)
    assert isinstance(g, RoundFuelGeometry)
    assert g.diameter / IN == pytest.approx(180.0)
    assert g.height / IN == pytest.approx(84.0)
    assert g.chimney_height / IN == pytest.approx(300.0)
    assert g.perim_exits == 21
    assert g.center_exits == 8
    assert g.cone_holes == 21
    assert g.inlet_count == 24
    assert g.bar_count == 37
    assert g.bar_pitch / IN == pytest.approx(96.0 / 37.0)
    assert g.chamber_volume > 35.0
    assert g.cone_top_area > 1.5

    assert overlaps(breda_solid) == []
    assert len(pieces([p.solid for p in breda_solid.parts])) == 1
    masonry = [p.solid for p in breda_solid.parts if p.kind not in ("steel", "damper")]
    assert len(pieces(masonry)) == 1
    assert breda_solid.count("damper") == 21
    assert breda_solid.count("grate") == 37
    assert len(solid(breda_kiln).parts) == len(breda_solid.parts)


def test_breda_physics_report_and_sheet(
    breda_kiln: RoundFuelKiln,
    breda_solid: round_fuel.RoundFuelSolid,
    breda_rep: round_fuel_report.RoundFuelReport,
) -> None:
    kind = kind_of(breda_kiln)
    assert kind.draft is not None
    assert breda_rep.firing.reached is True
    assert breda_rep.empty.reached is True
    t_rate = breda_kiln.rating.temperature.kelvin()
    assert kind.loss(breda_kiln, t_rate).total > 0.0
    assert kind.fire(breda_kiln).reached is True
    assert kind.draft(breda_kiln, t_rate) > -1e-3
    assert round_fuel_heat.settled(breda_kiln, 1300.0).kept > 0.0

    data = breda_rep.to_dict()
    assert data["name"] == breda_kiln.name
    assert data["firing"]["reached"] is True
    md = breda_rep.markdown()
    assert breda_kiln.name in md
    assert "37 grate bars" in md

    fig = kind.sheet(breda_kiln, breda_solid)
    try:
        assert isinstance(fig, Figure)
        assert label_clashes(fig) == []
        assert geometry_label_clashes(fig) == []
    finally:
        fig.clear()

    hc = kind.heat_chart(breda_kiln, breda_rep)
    hc.clear()


def test_round_fuel_refusals_and_edge_branches(
    breda_kiln: RoundFuelKiln,
    breda_solid: round_fuel.RoundFuelSolid,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Exercise optional printed fields all None branch cleanly
    no_pr = _variant(
        printed__chamber_diameter=None,
        printed__chamber_height=None,
        printed__chimney_height=None,
        printed__perimeter_exits=None,
        printed__cone_holes=None,
    )
    rep_none = round_fuel_report.report(no_pr, breda_solid)
    assert rep_none.checks == ()

    # Missing specific heat guard
    mat = library.material(breda_kiln.floor.material.text())
    no_heat = mat.model_copy(update={"specific_heat": None})

    def _no_heat(_id: str) -> library.Material:
        return no_heat

    monkeypatch.setattr(library, "material", _no_heat)
    with pytest.raises(ValueError, match="require specific heat"):
        round_fuel_heat.inside(breda_kiln)
    monkeypatch.undo()

    # Validate geometry refusal branches
    for patch in (
        {"brick__length": "0 in"},
        {"chamber__diameter": "0 in"},
        {"floor__inlet_count": 2},
        {"firebox__mouth_width": "0 in"},
        {"firebox__bar_count": 1},
        {"bagwall__radius": "80 in"},
        {"door__width": "120 in"},
        {"door__spy_diameter": "30 in"},
        {"dome__rise": "0 in"},
        {"dome__center_radius": "80 in"},
        {"dome__perimeter_exits": 2},
        {"chimney__top_diameter": "0 in"},
        {"chimney__top_diameter": "160 in"},
        {"chimney__cone_holes": 2},
        {"setting__tiers": 0},
        {"setting__shelf_width": "150 in"},
        {"bands__count": 0},
    ):
        with pytest.raises(ValueError, match=r".+"):
            RoundFuelGeometry.of(_variant(**patch))
