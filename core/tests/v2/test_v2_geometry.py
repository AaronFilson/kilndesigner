"""Tests for pure-``KilnSpec`` 2D geometry preview extraction (``kilndesigner.v2.geometry``)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.v2 import GeometryPreview, geometry_preview_from_spec
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    BagWallSpec,
    Band,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    FireboxSpec,
    FloorStretchSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    MissingField,
    OutlineSegmentSpec,
    PlanStationSpec,
    RoofSpec,
    RoofStationSpec,
    SpringingSpec,
    load_spec,
)

ALL_DESIGN2_FILES = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))


def _b(val: float) -> Band:
    return Band(lo=val, hi=val, nominal=val)


def _empty_spec(**overrides: Any) -> KilnSpec:
    defaults: dict[str, Any] = {
        "id": "synthetic",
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


def _yaml_id(path: Path) -> str:
    return path.stem


@pytest.mark.parametrize("yaml_path", ALL_DESIGN2_FILES, ids=_yaml_id)
def test_geometry_preview_never_raises_on_all_85_design2_files(yaml_path: Path) -> None:
    spec = load_spec(yaml_path)
    preview = geometry_preview_from_spec(spec)
    assert isinstance(preview, GeometryPreview)
    data = preview.to_dict()

    # Must serialize strictly as valid JSON with zero NaN / Inf values.
    serialized = json.dumps(data, allow_nan=False)
    assert serialized

    assert data["id"] == spec.id
    assert data["name"] == spec.name
    assert data["units"] == "m"

    if data["plan_bounds"] is not None:
        pb = data["plan_bounds"]
        assert pb["min_x"] <= pb["max_x"]
        assert pb["min_y"] <= pb["max_y"]
    if data["section_bounds"] is not None:
        sb = data["section_bounds"]
        assert sb["min_x"] <= sb["max_x"]
        assert sb["min_z"] <= sb["max_z"]

    for ch in data["chambers"]:
        poly = ch["polygon"]
        assert len(poly) >= 4
        assert math.dist(poly[0], poly[-1]) < 1e-6
        assert ch["x_min"] <= ch["x_max"]
        assert ch["y_min"] <= ch["y_max"]


def test_design2_file_count_is_85() -> None:
    assert len(ALL_DESIGN2_FILES) == 85


def test_empty_spec_and_unbounded_bands() -> None:
    spec = _empty_spec(
        missing=(
            MissingField("a.b", "not printed"),
            MissingField("a.b", "duplicate"),
        ),
        chimneys=(
            ChimneySpec(
                name="stack",
                rises_from=None,
                stands_over=None,
                stands=None,
                profile=None,
                z_foot=Band(lo=-math.inf, hi=math.inf, nominal=None),
                z_top=Band(lo=1.0, hi=math.inf, nominal=None),
                height=Band(lo=0.0, hi=math.inf, nominal=2.5),
                sections=(
                    ChimneySectionSpec(
                        name="s0",
                        z=None,
                        shape=None,
                        width=None,
                        depth=None,
                        diameter=None,
                        area=None,
                        count=None,
                    ),
                ),
                walls=(),
                x_centre=None,
                y_centre=None,
            ),
        ),
    )
    data = geometry_preview_from_spec(spec).to_dict()
    assert data["plan_bounds"] is None
    assert data["section_bounds"] is None
    assert data["chimneys"][0]["height_m"] == pytest.approx(2.5)
    assert data["chimneys"][0]["z_foot"] is None
    assert data["missing"] == [{"path": "a.b", "reason": "not printed"}]

    # Unbounded nominal=None with finite bounds uses Band.point (mid); chimney-only section bounds
    bounded_chm = _empty_spec(
        chimneys=(
            ChimneySpec(
                name="s",
                rises_from=None,
                stands_over=None,
                stands=None,
                profile=None,
                z_foot=_b(0.0),
                z_top=None,
                height=Band(lo=2.0, hi=4.0, nominal=None),
                sections=(),
                walls=(),
                x_centre=_b(1.0),
                y_centre=None,
            ),
        )
    )
    bounded_data = geometry_preview_from_spec(bounded_chm).to_dict()
    assert bounded_data["plan_bounds"] is None
    assert bounded_data["section_bounds"] == {
        "min_x": 1.0,
        "max_x": 1.0,
        "min_z": 0.0,
        "max_z": 3.0,
    }


def test_chamber_plans_walls_stations_and_outlines() -> None:
    wall_total_only = LiningSpec(
        name="side",
        faces=("left",),
        z_from=None,
        z_to=_b(1.1),
        total_thickness=_b(0.23),
        layers=(LayerSpec("brick", None, None, None, None, None),),
        backing_by=None,
        backing_part=None,
    )
    wall_empty = LiningSpec(
        name="empty",
        faces=("right",),
        z_from=None,
        z_to=None,
        total_thickness=None,
        layers=(),
        backing_by=None,
        backing_part=None,
    )
    c_rect_seq = ChamberSpec(
        name="c1",
        plan="square",
        length=None,
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=None,
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(wall_empty, wall_total_only),
        within=(),
        holds=None,
        volume=None,
    )
    c_oval = ChamberSpec(
        name="c2",
        plan="oval",
        length=_b(2.0),
        width=_b(1.2),
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=_b(3.0),
        y_centre=_b(0.5),
        z_floor=_b(0.0),
        z_top=_b(1.0),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    c_stations_few = ChamberSpec(
        name="c3",
        plan="rectangle",
        length=_b(1.0),
        width=None,
        diameter=None,
        sides=None,
        x_from=_b(5.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(PlanStationSpec("s1", _b(5.5), _b(0.8)),),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    c_stations_many = ChamberSpec(
        name="c4",
        plan="rectangle",
        length=_b(2.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(6.5),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(
            PlanStationSpec("s1", _b(7.0), _b(1.2)),
            PlanStationSpec("s2", _b(8.0), _b(0.6)),
        ),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    c_poly_corners = ChamberSpec(
        name="c5",
        plan="polygon",
        length=None,
        width=None,
        diameter=_b(1.2),
        sides=6,
        x_from=_b(9.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
        across="corners",
    )
    c_circle_seq = ChamberSpec(
        name="c6",
        plan="circle",
        length=None,
        width=None,
        diameter=_b(1.0),
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    c_circle_missing = ChamberSpec(
        name="c7",
        plan="circle",
        length=None,
        width=None,
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=None,
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    c_stretch_infer = ChamberSpec(
        name="c8",
        plan="rectangle",
        length=None,
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
        floor_stretches=(FloorStretchSpec("f1", _b(0.0), _b(1.5), _b(0.0), _b(0.0), None),),
    )
    c_next_infer = ChamberSpec(
        name="c9",
        plan="rectangle",
        length=None,
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(15.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    c_next_ref = ChamberSpec(
        name="c10",
        plan="rectangle",
        length=_b(1.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(16.5),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    c_empty_walls = ChamberSpec(
        name="c11",
        plan="rectangle",
        length=None,
        width=None,
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(wall_empty,),
        within=(),
        holds=None,
        volume=None,
    )
    spec = _empty_spec(
        chambers=(
            c_rect_seq,
            c_oval,
            c_stations_few,
            c_stations_many,
            c_poly_corners,
            c_circle_seq,
            c_circle_missing,
            c_stretch_infer,
            c_next_infer,
            c_next_ref,
            c_empty_walls,
        )
    )
    data = geometry_preview_from_spec(spec).to_dict()
    names = [c["name"] for c in data["chambers"]]
    assert names == ["c1", "c2", "c3", "c4", "c5", "c6", "c8", "c9", "c10"]
    by_name = {c["name"]: c for c in data["chambers"]}
    assert by_name["c1"]["z_top"] == pytest.approx(1.1)
    assert by_name["c1"]["wall_layers"][0]["thickness_m"] == pytest.approx(0.23)
    assert len(by_name["c2"]["polygon"]) == 33
    assert len(by_name["c5"]["polygon"]) == 7
    assert by_name["c9"]["length_m"] == pytest.approx(1.5)
    assert any(m["path"] == "c7.diameter" for m in data["missing"])
    assert any(m["path"] == "c11.geometry" for m in data["missing"])


def test_outline_chamber_branches() -> None:
    c_arc = ChamberSpec(
        name="out1",
        plan="outline",
        length=None,
        width=None,
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
        outline=(
            OutlineSegmentSpec(
                "s1", "line", _b(0.0), _b(-0.5), None, _b(1.0), _b(-0.5), None, None, None
            ),
            OutlineSegmentSpec(
                "s2", "arc", _b(1.0), _b(-0.5), None, _b(1.0), _b(0.5), None, _b(0.6), "out"
            ),
            OutlineSegmentSpec(
                "s3", "line", _b(1.0), _b(0.5), None, _b(0.0), _b(0.5), None, None, None
            ),
            OutlineSegmentSpec(
                "s4", "arc", _b(0.0), _b(0.5), None, _b(0.0), _b(-0.5), None, _b(0.6), "in"
            ),
        ),
    )
    c_full_arc = ChamberSpec(
        name="out2",
        plan="outline",
        length=None,
        width=None,
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
        outline=(
            OutlineSegmentSpec(
                "loop", "arc", _b(0.0), _b(0.0), None, _b(0.0), _b(0.0), None, _b(0.8), None
            ),
        ),
    )
    c_bad = ChamberSpec(
        name="out3",
        plan="outline",
        length=None,
        width=None,
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
        outline=(
            OutlineSegmentSpec(
                "bad", "line", None, _b(0.0), None, _b(1.0), _b(0.0), None, None, None
            ),
        ),
    )
    data = geometry_preview_from_spec(_empty_spec(chambers=(c_arc, c_full_arc, c_bad))).to_dict()
    assert [c["name"] for c in data["chambers"]] == ["out1", "out2"]
    assert len(data["chambers"][1]["polygon"]) == 33
    assert any(m["path"] == "out3.outline" for m in data["missing"])


def test_roof_profiles_catenary_pointed_stilted_flat_open_and_stations() -> None:
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_b(1.2),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=_b(0.8),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    lining = LiningSpec(
        name="lining",
        faces=(),
        z_from=None,
        z_to=None,
        total_thickness=None,
        layers=(LayerSpec("ifb-k23", "ifb-k23", None, _b(0.114), "ring", True),),
        backing_by=None,
        backing_part=None,
    )
    lining_total_only = LiningSpec(
        name="lining2",
        faces=(),
        z_from=None,
        z_to=None,
        total_thickness=_b(0.15),
        layers=(),
        backing_by=None,
        backing_part=None,
    )

    cat_rf = RoofSpec(
        name="cat",
        over=(),
        form="vault",
        floor_of=None,
        profile="catenary",
        spans="along",
        springings=(SpringingSpec("front", "front", _b(0.0)),),
        rise=_b(1.2),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
    )
    cat_zero_thick = RoofSpec(
        name="cat0",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="catenary",
        spans="along",
        springings=(SpringingSpec("front", "front", _b(0.0)),),
        rise=_b(1.0),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    cat_flat_deg = RoofSpec(
        name="catflat",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="catenary",
        spans="along",
        springings=(SpringingSpec("front", "front", _b(0.5)),),
        rise=_b(0.0),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
    )
    pointed_hi = RoofSpec(
        name="pt_hi",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="pointed",
        spans="along",
        springings=(),
        rise=_b(0.8),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining_total_only,),
        crosses=None,
    )
    pointed_lo = RoofSpec(
        name="pt_lo",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="pointed",
        spans="along",
        springings=(),
        rise=_b(0.3),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
    )
    stilted = RoofSpec(
        name="stilt",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="stilted",
        spans="along",
        springings=(),
        rise=_b(0.9),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
    )
    parabolic_hi = RoofSpec(
        name="para",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="along",
        springings=(),
        rise=_b(0.9),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
    )
    circ_zero = RoofSpec(
        name="circ0",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="along",
        springings=(),
        rise=_b(0.0),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
    )
    # circ_zero has rise=0 so it hits the crown line; helper handles rise<=0 directly too.
    dome = RoofSpec(
        name="dome",
        over=("chamber",),
        form="dome",
        floor_of=None,
        profile="sail-dome",
        spans=None,
        springings=(),
        rise=None,
        z_crown=_b(1.1),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
    )
    flat_rf = RoofSpec(
        name="flat",
        over=("chamber",),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
    )
    open_cov = RoofSpec(
        name="open_cov",
        over=("chamber",),
        form="open",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=_b(0.05),
        cover_share=None,
        linings=(),
        crosses=None,
    )
    open_bare = RoofSpec(
        name="open_bare",
        over=("chamber",),
        form="open",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    stationed = RoofSpec(
        name="stationed",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(lining,),
        crosses=None,
        stations=(
            RoofStationSpec(
                "s1",
                _b(0.0),
                None,
                (SpringingSpec("l", "left", _b(0.8)),),
                _b(0.2),
                None,
                None,
                None,
                None,
            ),
            RoofStationSpec(
                "s2",
                _b(1.2),
                None,
                (SpringingSpec("l", "left", _b(0.8)),),
                None,
                _b(1.1),
                None,
                None,
                None,
            ),
            RoofStationSpec("s_skip", None, None, (), None, None, None, None, None),
        ),
    )

    spec = _empty_spec(
        chambers=(ch,),
        roofs=(
            cat_rf,
            cat_zero_thick,
            cat_flat_deg,
            pointed_hi,
            pointed_lo,
            stilted,
            parabolic_hi,
            circ_zero,
            dome,
            flat_rf,
            open_cov,
            open_bare,
            stationed,
        ),
    )
    data = geometry_preview_from_spec(spec).to_dict()
    by_name = {r["name"]: r for r in data["roofs"]}

    assert len(by_name["cat"]["intrados"]) == 33
    assert max(p[1] for p in by_name["cat"]["intrados"]) == pytest.approx(1.2, abs=1e-3)
    assert by_name["cat0"]["intrados"] == by_name["cat0"]["extrados"]
    assert len(by_name["pt_hi"]["intrados"]) == 33
    assert len(by_name["pt_lo"]["intrados"]) == 33
    assert len(by_name["stilt"]["intrados"]) == 35
    assert len(by_name["para"]["intrados"]) == 33
    assert len(by_name["dome"]["intrados"]) == 33
    assert len(by_name["flat"]["intrados"]) == 2
    assert len(by_name["open_cov"]["intrados"]) == 2
    assert by_name["open_bare"]["intrados"] == []
    assert by_name["stationed"]["intrados"] == [[0.0, 1.0], [1.2, 1.1]]


def test_fireboxes_bag_walls_and_chimneys_branches() -> None:
    ch = ChamberSpec(
        name="ch",
        plan="rectangle",
        length=_b(2.0),
        width=_b(1.5),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.2),
        z_top=_b(1.2),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    fb_round = FireboxSpec(
        name="fb_round",
        fires=("ch",),
        role="main",
        lies="inside",
        within="ch",
        shares=(),
        axis="none",
        stoking_faces=(),
        length=None,
        width=None,
        diameter=_b(0.5),
        height=_b(0.4),
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=None,
        z_top=_b(0.6),
        grate_z=None,
        grate_area=None,
        bar_thickness=None,
        walls=(),
    )
    fb_centred = FireboxSpec(
        name="fb_c",
        fires=("ch",),
        role="side",
        lies="outside",
        within=None,
        shares=(),
        axis="across",
        stoking_faces=(),
        length=_b(0.6),
        width=_b(0.4),
        diameter=None,
        height=_b(0.3),
        x_from=None,
        x_centre=_b(1.0),
        y_centre=_b(1.0),
        z_floor=_b(0.0),
        z_top=None,
        grate_z=None,
        grate_area=None,
        bar_thickness=None,
        walls=(),
    )
    fb_unpos = FireboxSpec(
        name="fb_unpos",
        fires=("ch",),
        role="main",
        lies="outside",
        within=None,
        shares=(),
        axis="along",
        stoking_faces=(),
        length=_b(0.5),
        width=_b(0.4),
        diameter=None,
        height=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=None,
        z_top=None,
        grate_z=None,
        grate_area=None,
        bar_thickness=None,
        walls=(),
    )
    fb_unsized = FireboxSpec(
        name="fb_unsized",
        fires=("ch",),
        role="main",
        lies="outside",
        within=None,
        shares=(),
        axis="along",
        stoking_faces=(),
        length=None,
        width=None,
        diameter=None,
        height=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=None,
        z_top=None,
        grate_z=None,
        grate_area=None,
        bar_thickness=None,
        walls=(),
    )
    bw_across = BagWallSpec(
        name="bw_across",
        in_part="ch",
        thickness=_b(0.1),
        height=_b(0.5),
        role="bag-wall",
        plan="straight",
        runs="across",
        x_from=_b(0.3),
        x_to=None,
        y_from=_b(-0.4),
        y_to=_b(0.4),
    )
    bw_along = BagWallSpec(
        name="bw_along",
        in_part="ch",
        thickness=_b(0.1),
        height=_b(0.5),
        role="bag-wall",
        plan="straight",
        runs="along",
        x_from=_b(0.2),
        x_to=_b(0.8),
        y_from=_b(0.3),
        y_to=None,
    )
    bw_ring_valid = BagWallSpec(
        name="bw_ring",
        in_part="ch",
        thickness=None,
        height=_b(0.6),
        plan="ring",
        radius=_b(0.4),
    )
    bw_ring_missing = BagWallSpec(
        name="bw_ring_miss",
        in_part="ch",
        thickness=None,
        height=None,
        plan="ring",
        radius=None,
    )
    bw_missing = BagWallSpec(
        name="bw_miss",
        in_part="ch",
        thickness=None,
        height=None,
        plan="straight",
    )
    chm_round = ChimneySpec(
        name="chm_round",
        rises_from="ch",
        stands_over=None,
        stands="beside",
        profile="straight",
        z_foot=None,
        z_top=_b(4.0),
        height=_b(3.5),
        sections=(ChimneySectionSpec("s1", None, None, None, None, _b(0.3), None, None),),
        walls=(
            LiningSpec(
                "w",
                ("all",),
                None,
                None,
                _b(0.11),
                (),
                None,
                None,
            ),
        ),
        x_centre=_b(2.5),
        y_centre=_b(0.0),
    )
    spec = _empty_spec(
        chambers=(ch,),
        fireboxes=(fb_round, fb_centred, fb_unpos, fb_unsized),
        bag_walls=(bw_across, bw_along, bw_ring_valid, bw_ring_missing, bw_missing),
        chimneys=(chm_round,),
    )
    data = geometry_preview_from_spec(spec).to_dict()
    assert [f["name"] for f in data["fireboxes"]] == ["fb_round", "fb_c"]
    assert data["fireboxes"][0]["z_floor"] == pytest.approx(0.2)
    assert data["fireboxes"][1]["z_top"] == pytest.approx(0.3)
    assert [b["name"] for b in data["bag_walls"]] == ["bw_across", "bw_along", "bw_ring"]
    assert data["bag_walls"][0]["z_top"] == pytest.approx(0.7)
    assert data["chimneys"][0]["shape"] == "circle"
    assert data["chimneys"][0]["z_foot"] == pytest.approx(0.5)
    assert any(m["path"] == "fb_unpos.x_from" for m in data["missing"])
    assert any(m["path"] == "fb_unsized.geometry" for m in data["missing"])
    assert any(m["path"] == "bw_ring_miss.geometry" for m in data["missing"])
    assert any(m["path"] == "bw_miss.geometry" for m in data["missing"])


def test_direct_sampling_helpers_edge_cases() -> None:
    from kilndesigner.v2.geometry import (
        _sample_catenary_arch,  # pyright: ignore[reportPrivateUsage]
        _sample_circular_arch,  # pyright: ignore[reportPrivateUsage]
    )

    intr_c, extr_c = _sample_circular_arch(0.0, 1.0, 0.5, 0.0, 0.1)
    assert intr_c == ((0.0, 0.5), (1.0, 0.5))
    assert extr_c == ((0.0, 0.6), (1.0, 0.6))

    intr_k, extr_k = _sample_catenary_arch(0.0, 1.0, 0.5, 0.0, 0.1)
    assert intr_k == ((0.0, 0.5), (1.0, 0.5))
    assert extr_k == ((0.0, 0.6), (1.0, 0.6))


def test_miter_offset_transverse_climbing_taper_and_openings() -> None:
    from kilndesigner.v2.geometry import offset_polygon_miter
    from kilndesigner.v2.spec import MemberSpec, OpeningSpec

    def _wall(name: str, faces: tuple[str, ...], thick: float) -> LiningSpec:
        return LiningSpec(
            name=name,
            faces=faces,
            z_from=None,
            z_to=None,
            total_thickness=_b(thick),
            layers=(),
            backing_by=None,
            backing_part=None,
        )

    # Degenerate, duplicate closing vertex, zero-length edge, and 180-deg reversal edge cases
    assert offset_polygon_miter(((0.0, 0.0), (1.0, 0.0)), 0.1) == ((0.0, 0.0), (1.0, 0.0))
    sq_cw = ((0.0, 0.0), (0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0))
    out_cw = offset_polygon_miter(sq_cw, 0.2)
    assert min(p[0] for p in out_cw) == pytest.approx(-0.2)
    assert max(p[0] for p in out_cw) == pytest.approx(1.2)
    zero_edge = ((0.0, 0.0), (0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    assert len(offset_polygon_miter(zero_edge, 0.1)) == 6
    rev_spike = ((0.0, 0.0), (1.0, 0.0), (0.0, 0.0), (0.5, 1.0))
    assert len(offset_polygon_miter(rev_spike, 0.1)) == 5

    # Two stepped chambers under one transverse vault + tapered chimney + openings
    ch1 = ChamberSpec(
        "c1",
        "rectangle",
        _b(1.0),
        _b(1.0),
        None,
        None,
        _b(0.0),
        None,
        _b(0.0),
        _b(0.0),
        _b(0.8),
        (),
        None,
        None,
        (),
        (_wall("w1", ("all",), 0.15),),
        (),
        None,
        None,
    )
    ch2 = ChamberSpec(
        "c2",
        "rectangle",
        _b(1.0),
        _b(1.0),
        None,
        None,
        _b(1.2),
        None,
        _b(0.0),
        _b(0.3),
        _b(1.1),
        (),
        None,
        None,
        (),
        (_wall("w2", ("all",), 0.15),),
        (),
        None,
        None,
    )
    rf = RoofSpec(
        "vault",
        ("c1", "c2"),
        "vault",
        None,
        "circular",
        "across",
        (),
        _b(0.25),
        _b(1.05),
        None,
        None,
        None,
        (_wall("rw", ("all",), 0.12),),
        None,
    )
    taper_chm = ChimneySpec(
        "stack",
        "c2",
        None,
        None,
        "bottle",
        _b(0.3),
        _b(3.3),
        _b(3.0),
        (
            ChimneySectionSpec("bot", _b(0.0), None, None, None, None, _b(0.36), None),
            ChimneySectionSpec("top", _b(3.0), None, None, None, None, _b(0.16), None),
        ),
        (_wall("cw", ("all",), 0.114),),
    )
    cone_chm = ChimneySpec(
        "cone",
        "c1",
        None,
        "on-roof",
        "tapered",
        _b(1.0),
        _b(2.0),
        _b(1.0),
        (ChimneySectionSpec("only", None, "circle", None, None, None, _b(0.12), None),),
        (),
    )
    mem = MemberSpec(3, "m", (), None, None, None, None, None, None, None, _b(0.3), None, ())
    op_mem = OpeningSpec(
        "ports",
        "burner-port",
        (),
        "c1",
        "left",
        (),
        "rectangle",
        _b(0.12),
        _b(0.12),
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
        members=(mem,),
    )
    op_cnt = OpeningSpec(
        name="stokes",
        role="stoke-hole",
        also=(),
        host="c2",
        face="front",
        joins=(),
        shape="rectangle",
        width=_b(0.15),
        height=_b(0.15),
        length=None,
        diameter=None,
        area=None,
        total_area=None,
        count=_b(2.0),
        x=None,
        y=None,
        z=None,
        z_point=None,
        z_foot=None,
        behaviour=None,
        closure=None,
        states=(),
    )
    spec = _empty_spec(
        chambers=(ch1, ch2),
        roofs=(rf,),
        chimneys=(taper_chm, cone_chm),
        openings=(op_mem, op_cnt),
    )
    prev = geometry_preview_from_spec(spec)
    assert prev.front_section_bounds is not None
    assert len(prev.roofs[0].transverse_intrados) > 2
    assert prev.roofs[0].intrados[-1][1] > prev.roofs[0].intrados[0][1]
    assert prev.chimneys[0].x_centre is not None
    assert prev.chimneys[0].top_width_m == pytest.approx(0.4)
    assert prev.chimneys[1].top_diameter_m is not None
    assert len(prev.openings) == 5
    assert prev.openings[0].wall_thickness_m == pytest.approx(0.15)


def test_all_reference_and_template_resolved_geometry_integrity() -> None:
    from kilndesigner.v2.reference_data import reference_kiln_ids
    from kilndesigner.v2.resolve import resolve_spec
    from kilndesigner.v2.spec import (
        DEFAULT_DESIGN2_DIR,
        MovingSpec,
        PatternSpec,
        PostSpec,
        WallSpec,
        load_spec,
        reference_specs,
    )

    ref_ids = set(reference_kiln_ids())
    specs_by_id = reference_specs()
    assert len(ref_ids) == 52

    all_paths = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
    checked = 0
    for path in all_paths:
        raw = load_spec(path)
        checked += 1
        res = resolve_spec(raw)
        prev = geometry_preview_from_spec(res.spec, choices=res.choices)
        assert prev.chambers, path.name
        assert prev.plan_bounds is not None, path.name
        assert prev.section_bounds is not None, path.name
        assert prev.front_section_bounds is not None, path.name

        # Zero interior chamber overlap on same axis & floor
        chs = prev.chambers
        for i in range(len(chs)):
            for j in range(i + 1, len(chs)):
                a, b = chs[i], chs[j]
                if a.name in b.within or b.name in a.within:
                    continue
                if abs(a.z_floor - b.z_floor) >= 0.35:
                    continue
                x_ov = min(a.x_max, b.x_max) - max(a.x_min, b.x_min)
                y_ov = min(a.y_max, b.y_max) - max(a.y_min, b.y_min)
                assert not (x_ov > 1e-3 and y_ov > 1e-3), f"{path.name}: {a.name} overlaps {b.name}"

        # No fake resolved-chimney drawn on open, pure updraft, or exit-flue climbing kilns
        dk = set(res.spec.firing.draft_kinds) if res.spec.firing is not None else set()
        if any(r.form == "open" for r in res.spec.roofs) or (
            "up" in dk and not ("down" in dk or "cross" in dk)
        ):
            assert all(c.name != "resolved-chimney" for c in prev.chimneys), path.name

    assert checked >= 70

    # Specific primary-book checks on Bidai, Conrad, Breda, Tamba
    bidai_res = resolve_spec(specs_by_id["bidai"])
    bidai = geometry_preview_from_spec(bidai_res.spec, choices=bidai_res.choices)
    assert len(bidai.chambers) == 3
    assert all((r.rise_m or 0.0) > 0.15 for r in bidai.roofs)
    assert bidai.roofs[1].x_crown is not None
    assert len(bidai.walls) >= 4
    assert any(fb.plan == "semicircular-front" and len(fb.polygon) > 6 for fb in bidai.fireboxes)
    assert any(
        cm.stands == "full-width-back" and (cm.flue_count or 1) >= 2 for cm in bidai.chimneys
    )
    assert any(sub.kind == "hillside" for sub in bidai.substructures)
    assert len(bidai.ground_profile) >= 4
    assert bidai.chosen_summary

    conrad = geometry_preview_from_spec(resolve_spec(specs_by_id["conrad-teardrop"]).spec)
    assert any(len(r.intrados) > 2 for r in conrad.roofs)

    breda = geometry_preview_from_spec(resolve_spec(specs_by_id["breda-bottle"]).spec)
    assert breda.chimneys[0].top_diameter_m is not None
    assert breda.chimneys[0].diameter_m is not None
    assert breda.chimneys[0].top_diameter_m < breda.chimneys[0].diameter_m

    tamba_prev = geometry_preview_from_spec(resolve_spec(specs_by_id["tamba"]).spec)
    assert all(c.name != "resolved-chimney" for c in tamba_prev.chimneys)

    # Unit check for car kiln / posts / piers / along-wall / radial bearing / ring / nested opening
    from kilndesigner.v2.spec import OpeningSpec

    def _wlin(name: str, faces: tuple[str, ...], t: float) -> LiningSpec:
        return LiningSpec(name, faces, None, None, _b(t), (), None, None)

    c1 = ChamberSpec(
        "c1",
        "circle",
        None,
        None,
        _b(1.2),
        None,
        _b(0.0),
        None,
        _b(0.0),
        _b(0.45),
        _b(1.4),
        (),
        None,
        _b(0.12),
        (),
        (_wlin("wl", ("all",), 0.114),),
        (),
        None,
        None,
    )
    c2 = ChamberSpec(
        "c2",
        "rectangle",
        _b(1.0),
        _b(1.2),
        None,
        None,
        _b(0.0),
        None,
        _b(2.0),
        _b(0.45),
        _b(1.4),
        (),
        None,
        _b(0.12),
        (),
        (_wlin("wr", ("all",), 0.114),),
        (),
        None,
        None,
    )
    along_w = WallSpec(
        "mid",
        ("c1", "c2"),
        "along",
        _b(0.22),
        _wlin("mw", ("all",), 0.22),
    )
    across_w = WallSpec(
        "end",
        ("c2",),
        "across",
        _b(0.22),
        _wlin("ew", ("all",), 0.22),
    )
    post = PostSpec("ped1", "c1", None, None, None, None, None, None, "ifb")
    pier = PostSpec("pier1", None, _b(2.5), _b(0.0), _b(0.3), _b(0.3), _b(0.0), _b(0.4), "brick")
    car = MovingSpec("car", "car", ("c2",), "rail", None, _b(1.4), _b(1.2))
    op_brg = OpeningSpec(
        "radial",
        "burner-port",
        (),
        "c1",
        "wall",
        (),
        "circle",
        None,
        None,
        None,
        _b(0.08),
        None,
        None,
        None,
        None,
        None,
        _b(0.6),
        None,
        None,
        None,
        None,
        (),
        bearing=_b(90.0),
    )
    op_ring = OpeningSpec(
        "ring_ports",
        "burner-port",
        (),
        "c1",
        "wall",
        (),
        "circle",
        None,
        None,
        None,
        _b(0.08),
        None,
        None,
        _b(4.0),
        None,
        None,
        _b(0.7),
        None,
        None,
        None,
        None,
        (),
        pattern=PatternSpec(kind="ring"),
    )
    op_wall = OpeningSpec(
        "spy_mid",
        "spy-hole",
        (),
        "mid",
        None,
        (),
        "circle",
        None,
        None,
        None,
        _b(0.05),
        None,
        None,
        None,
        None,
        None,
        _b(0.9),
        None,
        None,
        None,
        None,
        (),
    )
    op_door = OpeningSpec(
        "door",
        "door",
        (),
        "end",
        "back",
        (),
        "rectangle",
        _b(0.5),
        _b(1.0),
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
    )
    op_nested = OpeningSpec(
        "wicket",
        "stoke-hole",
        (),
        "door",
        "bricking",
        (),
        "rectangle",
        _b(0.2),
        _b(0.2),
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
    )
    extra_spec = _empty_spec(
        chambers=(c1, c2),
        walls=(along_w, across_w),
        posts=(post, pier),
        movings=(car,),
        openings=(op_brg, op_ring, op_wall, op_door, op_nested),
    )
    extra_prev = geometry_preview_from_spec(extra_spec)
    assert len(extra_prev.walls) == 2
    assert any(s.kind == "car-deck" for s in extra_prev.substructures)
    assert any(s.kind == "rail" for s in extra_prev.substructures)
    assert any(s.kind == "pier" for s in extra_prev.substructures)
    assert any(s.kind == "pedestal" for s in extra_prev.substructures)
    assert any(o.name == "wicket" and o.z_foot is not None for o in extra_prev.openings)
    assert any(o.name == "ring_ports-1" for o in extra_prev.openings)
