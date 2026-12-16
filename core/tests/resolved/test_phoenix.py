"""Tests for Phoenix Roman-firebox wood kilns, thermal/draft physics, and revolved masonry."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import build123d as bd
import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import (
    laid,
    phoenix,
    phoenix_drawing,
    phoenix_heat,
    phoenix_report,
)
from kilndesigner.resolved.build import (
    geometry,
    kind_of,
    load,
    solid,
)
from kilndesigner.resolved.drawing import geometry_label_clashes, inches, label_clashes
from kilndesigner.resolved.phoenix import PhoenixGeometry, PhoenixKiln, build
from kilndesigner.resolved.report import FT3
from kilndesigner.resolved.solid import (
    MM,
    box,
    cylinder_at,
    overlaps,
    pieces,
    revolve_profile,
)

ROOT = Path(__file__).resolve().parents[3]
WRIGHT = ROOT / "examples" / "resolved" / "phoenix-wright.yaml"
NH = ROOT / "examples" / "resolved" / "phoenix-nh.yaml"


def _variant(path: Path, **changes: Any) -> PhoenixKiln:
    kiln = load(path)
    assert isinstance(kiln, PhoenixKiln)
    raw = copy.deepcopy(kiln.model_dump())
    for key_path, val in changes.items():
        section, field = key_path.split("__")
        if val is None:
            raw[section][field] = None
        else:
            raw[section][field] = {"value": val, "choice": "test override"}
    return PhoenixKiln.model_validate(raw)


@pytest.fixture(scope="module")
def wright_kiln() -> PhoenixKiln:
    kiln = load(WRIGHT)
    assert isinstance(kiln, PhoenixKiln)
    return kiln


@pytest.fixture(scope="module")
def nh_kiln() -> PhoenixKiln:
    kiln = load(NH)
    assert isinstance(kiln, PhoenixKiln)
    return kiln


@pytest.fixture(scope="module")
def wright_solid(wright_kiln: PhoenixKiln) -> phoenix.PhoenixSolid:
    return build(wright_kiln)


@pytest.fixture(scope="module")
def nh_solid(nh_kiln: PhoenixKiln) -> phoenix.PhoenixSolid:
    return build(nh_kiln)


def test_phoenix_wright_and_nh_geometry_and_solids(
    wright_kiln: PhoenixKiln,
    nh_kiln: PhoenixKiln,
    wright_solid: phoenix.PhoenixSolid,
    nh_solid: phoenix.PhoenixSolid,
) -> None:
    gw = geometry(wright_kiln)
    gn = geometry(nh_kiln)
    assert isinstance(gw, PhoenixGeometry)
    assert isinstance(gn, PhoenixGeometry)

    # Hand-checked volumes (cu ft) matching Olsen p. 147 (8-10 cu ft Wright; 40 cu ft NH)
    assert gw.chamber_volume / FT3 == pytest.approx(9.358, rel=1e-2)
    assert gn.chamber_volume / FT3 == pytest.approx(39.458, rel=1e-2)
    assert gw.inlet_area == pytest.approx(13.5 * 4.5 * laid.IN**2)
    assert gn.exit_area == pytest.approx(13.5 * 7.5 * laid.IN**2)
    assert gn.chimney_area == pytest.approx(20.0 * 5.0 * laid.IN**2)
    assert gw.grate_bars >= 6
    assert gn.grate_bars >= 10

    for built in (wright_solid, nh_solid):
        assert overlaps(built) == []
        assert len(pieces([p.solid for p in built.parts])) == 1
        masonry = [p.solid for p in built.parts if p.kind != "steel"]
        assert len(pieces(masonry)) == 1
        assert built.count("damper") == 1
        assert built.count("plug") == 1
        assert built.count("chimney-base") > 0
        assert built.volume() > 0.0

    # Verify build dispatcher returns valid compound for Phoenix
    assert len(solid(wright_kiln).parts) == len(wright_solid.parts)


def test_phoenix_variants_door_sides_and_edge_branches() -> None:
    for side in ("front", "right"):
        kiln = _variant(WRIGHT, door__side=side)
        built = build(kiln)
        assert overlaps(built) == []
        assert len(pieces([p.solid for p in built.parts])) == 1
        assert len(phoenix_heat.regions(kiln)) == 5
        fig = phoenix_drawing.draw(kiln, built)
        try:
            assert label_clashes(fig) == []
        finally:
            fig.clear()

    # Exercise branch when wide chimney omits narrow rear tie rails & steep arch trims at wall face
    tight = _variant(
        WRIGHT,
        chimney__width="25 in",
        exit__width="4.5 in",
        arch__rise="10 in",
        arch__thickness="9 in",
    )
    built_tight = build(tight)
    assert overlaps(built_tight) == []
    assert any(p.kind == "steel" for p in built_tight.parts)
    assert not any(p.name.startswith("back left rail") for p in built_tight.parts)

    # Exercise grate bar rear clearance skip when chimney back wall is thin
    thin_ch = _variant(
        WRIGHT, chimney__wall="0.2 in", grate__bar_width="1.5 in", grate__pitch="1.8 in"
    )
    built_thin = build(thin_ch)
    assert overlaps(built_thin) == []
    assert phoenix_heat.settled(thin_ch, 1400.0).kept > 0.0


def test_phoenix_physics_report_and_drawings(
    wright_kiln: PhoenixKiln,
    nh_kiln: PhoenixKiln,
    wright_solid: phoenix.PhoenixSolid,
    nh_solid: phoenix.PhoenixSolid,
) -> None:
    for kiln, built in ((wright_kiln, wright_solid), (nh_kiln, nh_solid)):
        kind = kind_of(kiln)
        assert kind.draft is not None
        rep = kind.report(kiln, built)
        assert isinstance(rep, phoenix_report.PhoenixReport)
        assert rep.firing.reached is True
        assert rep.empty.reached is True
        assert kind.draft(kiln, kiln.rating.temperature.kelvin()) > -1e-3
        assert kind.loss(kiln, kiln.rating.temperature.kelvin()).total > 0.0
        assert kind.fire(kiln).reached is True

        data = rep.to_dict()
        assert data["name"] == kiln.name
        assert data["firing"]["reached"] is True
        md = rep.markdown()
        assert kiln.name in md
        assert "Roman firebox" in md

        fig = kind.sheet(kiln, built)
        try:
            assert isinstance(fig, Figure)
            assert label_clashes(fig) == []
            assert geometry_label_clashes(fig) == []
        finally:
            fig.clear()

        hc = kind.heat_chart(kiln, rep)
        hc.clear()

    # Exercise optional chimney_section check + missing volume/chimney_height branches
    with_sec = _variant(
        NH, printed__chimney_section="10 in", printed__volume=None, printed__chimney_height=None
    )
    rep_sec = phoenix_report.report(with_sec, build(with_sec))
    assert any(c.name == "Chimney flue area" for c in rep_sec.checks)
    assert not any(c.name == "Chamber volume" for c in rep_sec.checks)


def test_phoenix_geometry_and_heat_refusals(
    wright_kiln: PhoenixKiln, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad_cases: list[dict[str, Any]] = [
        {"door__side": "back"},
        {"brick__length": "0 in"},
        {"chamber__width": "0 in"},
        {"arch__rise": "0 in"},
        {"firebox__above_grate": "4 in"},
        {"firebox__below_grate": "2 in"},
        {"firebox__inlet_length": "40 in"},
        {"grate__bar_width": "3 in"},
        {"door__width": "30 in"},
        {"door__spy_diameter": "10 in"},
        {"exit__width": "30 in"},
        {"chimney__wall": "0 in"},
        {"chimney__height": "4 in"},
        {"setting__tiers": 0},
        {"setting__shelf_depth": "25 in"},
    ]
    for patch in bad_cases:
        with pytest.raises(ValueError, match=r".+"):
            PhoenixGeometry.of(_variant(WRIGHT, **patch))

    # Specific heat missing guard
    mat = library.material(wright_kiln.floor.material.text())
    no_heat = mat.model_copy(update={"specific_heat": None})

    def _no_heat(_id: str) -> library.Material:
        return no_heat

    monkeypatch.setattr(library, "material", _no_heat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        phoenix_heat.inside(wright_kiln)


def test_revolve_profile_and_circular_laid_primitives() -> None:
    # Full 360 revolution with duplicate closing point
    cyl = revolve_profile([(0.0, 0.0), (0.1, 0.0), (0.1, 0.2), (0.0, 0.2), (0.0, 0.0)])
    assert isinstance(cyl, bd.Part)
    assert cyl.volume > 0.0

    # Partial arc with non-zero start angle
    wedge = revolve_profile(
        [(0.1, 0.0), (0.2, 0.0), (0.2, 0.1), (0.1, 0.1)], angle_deg=90.0, start_deg=45.0
    )
    assert wedge.volume > 0.0

    with pytest.raises(ValueError, match=r".+"):
        revolve_profile([(0.0, 0.0), (0.1, 0.0)])
    with pytest.raises(ValueError, match=r".+"):
        revolve_profile([(0.1, 0.0), (0.2, 0.0), (0.2, 0.1)], angle_deg=0.0)

    # Ring, taper, and dome courses including cutters and apex cap
    cut_box = box((0.35, -0.08, 0.0), (0.65, 0.08, 0.15))
    ring = laid.ring_course_parts(
        "ring", "wall", "ifb-k26", 0.4, 0.5, 0.0, 0.1, 8, cutters=(cut_box,)
    )
    assert len(ring) >= 8

    taper = laid.taper_ring_parts(
        "cone", "chimney", "ifb-k26", 0.4, 0.5, 0.0, 0.3, 0.4, 0.2, 8, angle_offset=15.0
    )
    assert len(taper) == 8

    hole = cylinder_at((0.25, 0.0, 0.0), (0.0, 0.0, 1.0), 0.03, 0.3)
    dome_ring = laid.dome_course_parts(
        "dome r1", "arch", "ifb-k26", 0.4, 0.0, 0.2, 0.1, 0.5, 0.0, 0.28, 0.14, 8, cutters=(hole,)
    )
    assert len(dome_ring) >= 8
    dome_cap = laid.dome_course_parts(
        "dome cap", "arch", "ifb-k26", 0.2, 0.1, 0.0, 0.15, 0.28, 0.14, 0.0, 0.2, 8
    )
    assert len(dome_cap) == 8
    assert inches(ring[0].solid.bounding_box().max.Z / MM * laid.IN) > 0.0

    for bad_call in (
        lambda: laid.ring_course_parts("r", "wall", "ifb-k26", 0.4, 0.5, 0.0, 0.1, 2),
        lambda: laid.ring_course_parts("r", "wall", "ifb-k26", 0.5, 0.4, 0.0, 0.1, 6),
        lambda: laid.taper_ring_parts("t", "chimney", "ifb-k26", 0.5, 0.4, 0.0, 0.3, 0.4, 0.1, 6),
        lambda: laid.dome_course_parts(
            "d", "arch", "ifb-k26", 0.5, 0.0, 0.2, 0.1, 0.4, 0.0, 0.3, 0.1, 6
        ),
    ):
        with pytest.raises(ValueError, match=r".+"):
            bad_call()
