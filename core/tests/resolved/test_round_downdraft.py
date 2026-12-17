"""Tests for circular multi-firebox coal downdraft kilns (Wave 2)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import (
    round_downdraft,
    round_downdraft_drawing,
    round_downdraft_heat,
    round_downdraft_report,
)
from kilndesigner.resolved.build import geometry, kind_of, load, solid
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.round_downdraft import (
    RoundDowndraftGeometry,
    RoundDowndraftKiln,
    build,
)
from kilndesigner.resolved.solid import overlaps, pieces

ROOT = Path(__file__).resolve().parents[3]
SINGH_COAL = ROOT / "examples" / "resolved" / "singh-coal.yaml"


def _variant(**changes: Any) -> RoundDowndraftKiln:
    kiln = load(SINGH_COAL)
    assert isinstance(kiln, RoundDowndraftKiln)
    raw = copy.deepcopy(kiln.model_dump())
    for key_path, val in changes.items():
        section, field = key_path.split("__")
        if val is None:
            raw[section][field] = None
        else:
            raw[section][field] = {"value": val, "choice": "test override"}
    return RoundDowndraftKiln.model_validate(raw)


def test_singh_coal_geometry_heat_and_drawing() -> None:
    kiln = load(SINGH_COAL)
    assert isinstance(kiln, RoundDowndraftKiln)
    kind = kind_of(kiln)
    assert kind.draft is not None
    g = geometry(kiln)
    assert isinstance(g, RoundDowndraftGeometry)
    assert g.chamber_volume > 0.0
    assert g.dome_in_z(0.5 * g.r_in) > g.height
    assert g.exit_area > 0.0
    assert g.exit_area > 0.0
    assert g.inlet_area > 0.0
    assert g.chimney_area > 0.0
    assert g.top_z > g.height

    built = build(kiln)
    assert len(solid(kiln).parts) == len(built.parts)
    assert overlaps(built) == []
    assert len(pieces([p.solid for p in built.parts if p.kind != "damper"])) == 1

    rep = kind.report(kiln, built)
    assert isinstance(rep, round_downdraft_report.RoundDowndraftReport)
    assert rep.firing.reached is True
    assert rep.empty.reached is True
    assert round_downdraft_heat.coal_settled(kiln, 1100.0).kept > 0.0
    t_rate = kiln.rating.temperature.kelvin()
    assert kind.loss(kiln, t_rate).total > 0.0
    assert kind.fire(kiln).reached is True
    assert kind.draft(kiln, t_rate) > -1e-3

    data = rep.to_dict()
    assert data["name"] == kiln.name
    assert kiln.name in rep.markdown()

    fig = kind.sheet(kiln, built)
    try:
        assert isinstance(fig, Figure)
        assert label_clashes(fig) == []
        assert geometry_label_clashes(fig) == []
    finally:
        fig.clear()
    hc = kind.heat_chart(kiln, rep)
    hc.clear()


def test_round_downdraft_variants_refusals_and_missing_cp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_prints = _variant(
        fireboxes__count=2,
        printed__chamber_diameter=None,
        printed__chamber_height=None,
        printed__dome_rise=None,
        printed__chimney_height=None,
        printed__chimney_width=None,
    )
    assert len(RoundDowndraftGeometry.of(no_prints).firebox_bearings) == 2
    rep = round_downdraft_report.report(no_prints, build(no_prints))
    assert rep.checks == ()
    round_downdraft_drawing.draw(no_prints, build(no_prints)).clear()

    real_mat = library.material
    kiln = load(SINGH_COAL)
    assert isinstance(kiln, RoundDowndraftKiln)
    fl_id = kiln.chamber.floor_material.text()
    fb_id = kiln.fireboxes.material.text()
    for bad_id in (fl_id, fb_id):
        no_cp = real_mat(bad_id).model_copy(update={"specific_heat": None})

        def _fake_mat(
            mid: str, target: str = bad_id, bad: library.Material = no_cp
        ) -> library.Material:
            return bad if mid == target else real_mat(mid)

        monkeypatch.setattr(library, "material", _fake_mat)
        with pytest.raises(ValueError, match="no sourced specific heat"):
            round_downdraft_heat.inside(kiln)
        monkeypatch.undo()

    for patch in (
        {"brick__length": "0 in"},
        {"chamber__diameter": "0 in"},
        {"dome__rise": "0 in"},
        {"fireboxes__count": 1},
        {"fireboxes__stoke_width": "0 in"},
        {"fireboxes__bar_count": 0},
        {"door__width": "80 in"},
        {"exits__channel_width": "0 in"},
        {"chimney__height": "0 in"},
        {"setting__tiers": 0},
        {"bands__count": 0},
    ):
        with pytest.raises(ValueError, match=r".+"):
            RoundDowndraftGeometry.of(_variant(**patch))

    assert round_downdraft.__name__.endswith("round_downdraft")
