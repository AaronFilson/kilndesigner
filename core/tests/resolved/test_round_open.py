"""Tests for circular open-top updraft & exterior-muffle kilns (Wave 2)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import round_open, round_open_drawing, round_open_heat, round_open_report
from kilndesigner.resolved.build import geometry, kind_of, load, solid
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.round_open import RoundOpenGeometry, RoundOpenKiln, build
from kilndesigner.resolved.solid import overlaps, pieces

ROOT = Path(__file__).resolve().parents[3]
MOVEROS = ROOT / "examples" / "resolved" / "moveros-umbrella.yaml"
NINODAGUIA = ROOT / "examples" / "resolved" / "ninodaguia.yaml"
SINGH_LOW = ROOT / "examples" / "resolved" / "singh-lowfire.yaml"
KENZAN = ROOT / "examples" / "resolved" / "kenzan-muffle.yaml"


def _variant(path: Path, **changes: Any) -> RoundOpenKiln:
    kiln = load(path)
    assert isinstance(kiln, RoundOpenKiln)
    raw = copy.deepcopy(kiln.model_dump())
    for key_path, val in changes.items():
        section, field = key_path.split("__")
        if val is None:
            raw[section][field] = None
        else:
            raw[section][field] = {"value": val, "choice": "test override"}
    return RoundOpenKiln.model_validate(raw)


def test_round_open_all_kilns_geometry_heat_and_drawings() -> None:
    for path in (MOVEROS, NINODAGUIA, SINGH_LOW, KENZAN):
        kiln = load(path)
        assert isinstance(kiln, RoundOpenKiln)
        kind = kind_of(kiln)
        assert kind.draft is not None
        g = geometry(kiln)
        assert isinstance(g, RoundOpenGeometry)
        assert g.chamber_volume > 0.0
        assert g.inlet_area > 0.0
        assert g.exhaust_area > 0.0
        assert g.front_y < 0.0
        assert g.top_z > 0.0

        built = build(kiln)
        assert len(solid(kiln).parts) == len(built.parts)
        assert overlaps(built) == []
        assert len(pieces([p.solid for p in built.parts])) == 1

        rep = kind.report(kiln, built)
        assert isinstance(rep, round_open_report.RoundOpenReport)
        assert rep.firing.reached is True
        assert rep.empty.reached is True
        assert round_open_heat.wood_settled(kiln, 1000.0).kept > 0.0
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


def test_round_open_variants_refusals_and_missing_cp(monkeypatch: pytest.MonkeyPatch) -> None:
    # Rectangle mouth without printed checks
    rect_mouth = _variant(
        NINODAGUIA,
        firebox__mouth_shape="rectangle",
        printed__chamber_diameter=None,
        printed__chamber_height=None,
        printed__firebox_height=None,
        printed__mouth_width=None,
        printed__mouth_height=None,
    )
    built_rm = build(rect_mouth)
    assert overlaps(built_rm) == []
    rep_rm = round_open_report.report(rect_mouth, built_rm)
    assert rep_rm.checks == ()
    assert round_open_drawing.draw(rect_mouth, built_rm).axes

    # Missing cp guards on floor / chamber / cap materials
    nino = load(NINODAGUIA)
    assert isinstance(nino, RoundOpenKiln)
    fl_mat = library.material(nino.floor.material.text())
    no_cp = fl_mat.model_copy(update={"specific_heat": None})
    real_mat = library.material

    def _drop_cp(mid: str) -> library.Material:
        return no_cp if mid == fl_mat.id else real_mat(mid)

    monkeypatch.setattr(library, "material", _drop_cp)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        round_open_heat.inside(nino)
    monkeypatch.undo()

    # Refusal branches across modes
    for base, patch in (
        (MOVEROS, {"chamber__floor_mode": "square"}),
        (MOVEROS, {"firebox__mouth_shape": "oval"}),
        (MOVEROS, {"brick__length": "0 in"}),
        (MOVEROS, {"chamber__diameter": "0 in"}),
        (MOVEROS, {"firebox__height": "0 in"}),
        (MOVEROS, {"floor__inlet_count": 0}),
        (MOVEROS, {"cap__cover_thickness": "0 in"}),
        (MOVEROS, {"cap__exhaust_diameter": "59 in"}),
        (MOVEROS, {"floor__spoke_count": 2}),
        (SINGH_LOW, {"firebox__trench_length": "0 in"}),
        (KENZAN, {"cap__muffle_diameter": "0 in"}),
        (KENZAN, {"cap__muffle_diameter": "29 in"}),
        (KENZAN, {"firebox__bar_count": 0}),
        (MOVEROS, {"setting__tiers": 0}),
        (MOVEROS, {"setting__shelf_diameter": "80 in"}),
    ):
        with pytest.raises(ValueError, match=r".+"):
            RoundOpenGeometry.of(_variant(base, **patch))

    # Muffle floor_material missing cp guard
    kenzan = load(KENZAN)
    assert isinstance(kenzan, RoundOpenKiln)
    k_mat = library.material(kenzan.cap.muffle_material.text())  # type: ignore[union-attr]
    no_m_cp = k_mat.model_copy(update={"specific_heat": None})

    def _no_m_mat(mid: str) -> library.Material:
        return no_m_cp if mid == k_mat.id else real_mat(mid)

    monkeypatch.setattr(library, "material", _no_m_mat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        round_open_heat.inside(kenzan)
    monkeypatch.undo()

    assert round_open.__name__.endswith("round_open")
