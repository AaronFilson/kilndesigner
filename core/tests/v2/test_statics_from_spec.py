"""Tests for the V2-3 direct ``KilnSpec -> v2/statics`` adapter (``from_spec.py``)."""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from pathlib import Path

import pytest

from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    ChamberSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    PlanStationSpec,
    RestraintSpec,
    RoofSpec,
    RoofStationSpec,
    SpringingSpec,
    WallSpec,
    load_spec,
    reference_specs,
)
from kilndesigner.v2.statics.from_spec import statics_from_spec
from kilndesigner.v2.statics.kiln import ON_STAND_IN, STATES, KilnStatics

CORE_SRC = Path(__file__).resolve().parents[2] / "src"


def _band(v: float) -> Band:
    return Band(lo=v, hi=v, nominal=v)


def _layer(
    mat: str,
    thick: float | None,
    *,
    library: str | None = None,
    role: str | None = None,
    bonded: bool | None = None,
) -> LayerSpec:
    return LayerSpec(
        material=mat,
        library=library if library is not None else mat,
        mix=None,
        thickness=_band(thick) if thick is not None else None,
        role=role,
        bonded=bonded,
    )


def _lining(
    name: str,
    faces: tuple[str, ...],
    layers: tuple[LayerSpec, ...],
    *,
    backing_by: str | None = None,
    z_to: float | None = None,
) -> LiningSpec:
    return LiningSpec(
        name=name,
        faces=faces,
        z_from=_band(0.0),
        z_to=_band(z_to) if z_to is not None else None,
        total_thickness=None,
        layers=layers,
        backing_by=backing_by,
        backing_part=None,
    )


def _chamber(
    name: str = "chamber",
    *,
    plan: str | None = "rectangle",
    width: float | None = 1.2,
    length: float | None = 1.5,
    diameter: float | None = None,
    z_floor: float | None = 0.0,
    z_top: float | None = None,
    walls: tuple[LiningSpec, ...] = (),
    within: tuple[str, ...] = (),
    stations: tuple[PlanStationSpec, ...] = (),
) -> ChamberSpec:
    return ChamberSpec(
        name=name,
        plan=plan,
        length=_band(length) if length is not None else None,
        width=_band(width) if width is not None else None,
        diameter=_band(diameter) if diameter is not None else None,
        sides=None,
        x_from=_band(0.0),
        x_centre=None,
        y_centre=_band(0.0),
        z_floor=_band(z_floor) if z_floor is not None else None,
        z_top=_band(z_top) if z_top is not None else None,
        stations=stations,
        floor_surface="flat",
        floor_thickness=_band(0.1143),
        floor_below=("ground",),
        walls=walls,
        within=within,
        holds="ware",
        volume=None,
    )


def _roof(
    name: str = "roof",
    *,
    over: tuple[str, ...] = ("chamber",),
    form: str | None = "vault",
    profile: str | None = "circular-segment",
    spans: str | None = "across",
    springings: tuple[SpringingSpec, ...] = (),
    rise: float | None = 0.25,
    z_crown: float | None = None,
    linings: tuple[LiningSpec, ...] = (),
    crosses: str | None = None,
    stations: tuple[RoofStationSpec, ...] = (),
) -> RoofSpec:
    return RoofSpec(
        name=name,
        over=over,
        form=form,
        floor_of=None,
        profile=profile,
        spans=spans,
        springings=springings,
        rise=_band(rise) if rise is not None else None,
        z_crown=_band(z_crown) if z_crown is not None else None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=linings,
        crosses=crosses,
        stations=stations,
    )


def _spec(
    *,
    chambers: tuple[ChamberSpec, ...],
    roofs: tuple[RoofSpec, ...],
    walls: tuple[WallSpec, ...] = (),
    restraints: tuple[RestraintSpec, ...] = (),
    kid: str = "synthetic",
) -> KilnSpec:
    return KilnSpec(
        id=kid,
        name=kid,
        mode="user",
        climb=None,
        chambers=chambers,
        roofs=roofs,
        walls=walls,
        fireboxes=(),
        openings=(),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=restraints,
        fuels=(),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=None,
        missing=(),
    )


def test_from_spec_has_zero_model_imports() -> None:
    src = (CORE_SRC / "kilndesigner" / "v2" / "statics" / "from_spec.py").read_text(
        encoding="utf-8"
    )
    tree = ast.parse(src)
    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported.append(node.module)
    assert all("kilndesigner.model" not in mod for mod in imported)


def test_open_top_walls() -> None:
    wall_lin = _lining("wall", ("wall",), (_layer("firebrick-medium-duty-smithfield", 0.2286),))
    ch = _chamber(
        plan="circle", width=None, length=None, diameter=1.5, z_top=1.2, walls=(wall_lin,)
    )
    rf = _roof(name="top", form="open", profile=None, spans=None, rise=None)
    res = statics_from_spec(_spec(chambers=(ch,), roofs=(rf,)))
    assert res.kind == "no roof"
    assert res.stands == {"cold": True, "hot": True}
    assert res.all_stand is True
    assert res.numbers["base load"] > 0.0
    assert res.missing is None

    # Rectangular open-top with an unmapped outer layer that is noted & skipped
    rect_wall = _lining(
        "sides",
        ("left", "right", "front", "back"),
        (
            _layer("ifb-k23", 0.1143),
            LayerSpec("plaster", None, None, None, None, None),
        ),
    )
    ch_rect = _chamber(z_top=1.0, walls=(rect_wall,))
    res_rect = statics_from_spec(_spec(chambers=(ch_rect,), roofs=(rf,)))
    assert res_rect.all_stand is True
    assert res_rect.steps[0].note is not None

    # Tall IFB wall exceeding hot C16 crushing stand-in triggers ON_STAND_IN
    tall_ch = _chamber(
        plan="circle",
        width=None,
        length=None,
        diameter=1.5,
        z_top=20.0,
        walls=(_lining("wall", ("wall",), (_layer("ifb-jm28", 0.2286),)),),
    )
    res_tall = statics_from_spec(_spec(chambers=(tall_ch,), roofs=(rf,)))
    assert res_tall.stands == {"cold": True, "hot": None}
    assert res_tall.missing == ON_STAND_IN

    # Open-top error paths (missing chamber, missing height, missing/unmapped wall)
    assert "unknown chamber" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(replace(rf, over=("missing",)),))).missing
    )
    assert "height" in str(
        statics_from_spec(_spec(chambers=(replace(ch, z_top=None),), roofs=(rf,))).missing
    )
    assert "no wall lining" in str(
        statics_from_spec(_spec(chambers=(replace(ch, walls=()),), roofs=(rf,))).missing
    )


def test_flat_roof_refusal() -> None:
    tas = load_spec(DEFAULT_DESIGN2_DIR / "blakebrough-tasmania.yaml")
    res = statics_from_spec(tas)
    assert res.kind == "flat roof"
    assert res.stands == dict.fromkeys(STATES)
    assert res.all_stand is None
    assert res.missing is not None
    assert "fibre" in res.missing


def test_catenary_arch() -> None:
    cat = load_spec(DEFAULT_DESIGN2_DIR / "example-catenary-gas-kiln.yaml")
    res = statics_from_spec(cat)
    assert res.kind == "catenary arch"
    assert res.stands == {"cold": True, "hot": True}
    assert res.numbers["least push at the feet, cold"] > 0.0
    assert res.numbers["least push at the feet, hot"] > 0.0

    # Catenary along-draft with z_crown instead of rise
    ch = _chamber(width=1.2, length=1.0, z_floor=0.0)
    rf = _roof(
        form="vault",
        profile="catenary",
        spans="along",
        springings=(SpringingSpec("front", "front", _band(0.0)),),
        rise=None,
        z_crown=1.2,
        linings=(_lining("lin", (), (_layer("ifb-k23", 0.1143),)),),
    )
    res_along = statics_from_spec(_spec(chambers=(ch,), roofs=(rf,)))
    assert res_along.kind == "catenary arch"
    assert res_along.all_stand is True

    # Refusals for catenary edge cases
    assert "unknown chamber" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(replace(rf, over=("nope",)),))).missing
    )
    assert "no lining" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(replace(rf, linings=()),))).missing
    )
    res_unspanned = statics_from_spec(_spec(chambers=(ch,), roofs=(replace(rf, spans=None),)))
    assert res_unspanned.all_stand is None
    assert "span direction" in str(res_unspanned.missing)
    assert "span is not given" in str(
        statics_from_spec(_spec(chambers=(replace(ch, length=None),), roofs=(rf,))).missing
    )
    assert "floor level" in str(
        statics_from_spec(_spec(chambers=(replace(ch, z_floor=None),), roofs=(rf,))).missing
    )
    assert "rise is not given" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(replace(rf, z_crown=None),))).missing
    )

    rf_high = replace(rf, springings=(SpringingSpec("front", "front", _band(0.5)),))
    res_high = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_high,)))
    assert res_high.all_stand is None
    assert "above floor" in str(res_high.missing)

    res_multi = statics_from_spec(_spec(chambers=(ch,), roofs=(rf, replace(rf, name="roof-2"))))
    assert res_multi.all_stand is None
    assert "multiple catenary" in str(res_multi.missing)

    # Tall IFB catenary hitting hot crushing stand-in while standing cold
    rf_heavy = replace(
        rf,
        z_crown=_band(15.0),
        linings=(_lining("lin", (), (_layer("ifb-jm28", 0.3),)),),
    )
    res_si = statics_from_spec(_spec(chambers=(_chamber(length=10.0),), roofs=(rf_heavy,)))
    assert res_si.stands["cold"] is True
    assert res_si.stands["hot"] is None
    assert res_si.missing == ON_STAND_IN


def test_round_dome_and_sail_refusal() -> None:
    singh = load_spec(DEFAULT_DESIGN2_DIR / "singh-coal.yaml")
    res = statics_from_spec(singh)
    assert res.kind == "dome of revolution"
    assert res.stands == {"cold": True, "hot": True}
    assert res.numbers["springing push, cold"] > 0.0
    assert res.numbers["springing push, hot"] > 0.0

    # Ground-sprung dome (height == 0) with overburden
    wall_lin = _lining("wall", ("wall",), (_layer("firebrick-medium-duty-smithfield", 0.3),))
    ch_g = _chamber(
        plan="circle", width=None, length=None, diameter=2.0, z_floor=0.0, walls=(wall_lin,)
    )
    rf_g = _roof(
        form="dome",
        profile="dome-on-round-plan",
        spans=None,
        springings=(SpringingSpec("rim", "wall", _band(0.0)),),
        rise=0.6,
        linings=(
            _lining(
                "lin",
                (),
                (
                    _layer("firebrick-medium-duty-smithfield", 0.2286),
                    _layer("ifb-k23", 0.1143),
                ),
            ),
        ),
    )
    res_g = statics_from_spec(_spec(chambers=(ch_g,), roofs=(rf_g,)))
    assert res_g.kind == "dome of revolution"
    assert res_g.all_stand is True

    # Sail dome refusal (hollyweird) and multiple round domes refusal
    hw = load_spec(DEFAULT_DESIGN2_DIR / "hollyweird.yaml")
    res_hw = statics_from_spec(hw)
    assert res_hw.kind == "sail dome"
    assert res_hw.all_stand is None
    assert "sail dome" in str(res_hw.missing)

    res_sq = statics_from_spec(_spec(chambers=(replace(ch_g, plan="square"),), roofs=(rf_g,)))
    assert res_sq.kind == "sail dome"
    assert "sail dome" in str(res_sq.missing)

    res_two = statics_from_spec(_spec(chambers=(ch_g,), roofs=(rf_g, replace(rf_g, name="dome-2"))))
    assert res_two.kind == "dome"
    assert "multiple round domes" in str(res_two.missing)

    # Refusals: unknown chamber, missing plan/diameter/springing/rise, lining, wall
    assert "unknown chamber" in str(
        statics_from_spec(_spec(chambers=(ch_g,), roofs=(replace(rf_g, over=("nope",)),))).missing
    )
    res_no_plan = statics_from_spec(_spec(chambers=(replace(ch_g, plan=None),), roofs=(rf_g,)))
    assert "plan is not given" in str(res_no_plan.missing)
    assert "diameter" in str(
        statics_from_spec(_spec(chambers=(replace(ch_g, diameter=None),), roofs=(rf_g,))).missing
    )
    assert "floor level" in str(
        statics_from_spec(_spec(chambers=(replace(ch_g, z_floor=None),), roofs=(rf_g,))).missing
    )
    assert "rise is not given" in str(
        statics_from_spec(_spec(chambers=(ch_g,), roofs=(replace(rf_g, rise=None),))).missing
    )
    assert "no lining" in str(
        statics_from_spec(_spec(chambers=(ch_g,), roofs=(replace(rf_g, linings=()),))).missing
    )

    res_tall_rise = statics_from_spec(
        _spec(chambers=(ch_g,), roofs=(replace(rf_g, rise=_band(1.5)),))
    )
    assert "exceeds half" in str(res_tall_rise.missing)

    multi_wall = _lining(
        "wall",
        ("wall",),
        (_layer("firebrick-medium-duty-smithfield", 0.2), _layer("ifb-k23", 0.1)),
    )
    ch_multi = replace(ch_g, walls=(multi_wall,))
    rf_wall = replace(rf_g, springings=(SpringingSpec("rim", "wall", _band(1.2)),))
    res_multi_w = statics_from_spec(_spec(chambers=(ch_multi,), roofs=(rf_wall,)))
    assert "several materials" in str(res_multi_w.missing)
    assert "no wall lining" in str(
        statics_from_spec(_spec(chambers=(replace(ch_g, walls=()),), roofs=(rf_wall,))).missing
    )

    # Hot ON_STAND_IN on huge thin IFB dome
    ch_big = replace(ch_g, diameter=_band(18.0))
    rf_big = replace(
        rf_g,
        rise=_band(8.5),
        linings=(_lining("lin", (), (_layer("ifb-jm28", 0.8),)),),
    )
    res_dome_si = statics_from_spec(_spec(chambers=(ch_big,), roofs=(rf_big,)))
    assert res_dome_si.stands["cold"] is True
    assert res_dome_si.stands["hot"] is None
    assert res_dome_si.missing == ON_STAND_IN


def test_sprung_arch_fast_fire_stations_and_variants() -> None:
    ff = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    res = statics_from_spec(ff)
    assert res.kind == "cross-section"
    assert res.stands == {"cold": True, "hot": True}
    assert res.numbers["least on the frame, cold"] > 0.0
    assert res.numbers["most on the frame, hot"] > res.numbers["least on the frame, hot"]
    assert res.numbers["ring thermal growth, hot"] > 0.0

    # Stilted arch with rise > span/2, ground-sprung arch, RoofSpec.stations, ChamberSpec.stations
    wall_lin = _lining(
        "sides", ("left", "right"), (_layer("firebrick-medium-duty-smithfield", 0.35),)
    )
    ch = _chamber(width=1.2, walls=(wall_lin,))
    rf_stilted = _roof(
        profile="stilted",
        springings=(
            SpringingSpec("left", "left", _band(0.8)),
            SpringingSpec("right", "right", _band(0.8)),
        ),
        rise=0.85,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2286),)),),
    )
    re_but = RestraintSpec("b", ("roof",), "buttresses", (), None, ())
    res_st = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_stilted,), restraints=(re_but,)))
    assert res_st.kind == "cross-section"
    assert res_st.all_stand is True

    # Ground-sprung across arch (height == 0 -> held="none")
    rf_ground = replace(
        rf_stilted,
        profile="semicircle",
        springings=(SpringingSpec("left", "left", _band(0.0)),),
        rise=_band(0.6),
    )
    res_ground = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_ground,)))
    assert res_ground.all_stand is True
    assert "least push at the feet, cold" in res_ground.numbers

    # RoofSpec.stations variable width + station springings
    sts = (
        RoofStationSpec(
            "front",
            _band(0.0),
            "circular-segment",
            (SpringingSpec("left", "left", _band(0.9)),),
            _band(0.15),
            None,
            _band(1.0),
            None,
            None,
        ),
        RoofStationSpec("back", _band(1.5), None, (), None, _band(1.15), _band(1.4), None, None),
    )
    rf_sts = replace(rf_ground, profile="circular-segment", springings=(), rise=None, stations=sts)
    ch_sts = replace(ch, z_top=_band(0.9))
    res_sts = statics_from_spec(_spec(chambers=(ch_sts,), roofs=(rf_sts,), restraints=(re_but,)))
    assert res_sts.all_stand is True
    assert "least on the buttress at front, cold" in res_sts.numbers
    assert "least on the buttress at back, cold" in res_sts.numbers

    # ChamberSpec.stations variable width
    ch_plan_sts = replace(
        ch_sts,
        stations=(
            PlanStationSpec("s1", _band(0.0), _band(1.0)),
            PlanStationSpec("s2", _band(1.0), _band(1.3)),
        ),
    )
    rf_no_sts = replace(rf_ground, profile="circular-segment", springings=(), rise=_band(0.2))
    res_psts = statics_from_spec(
        _spec(chambers=(ch_plan_sts,), roofs=(rf_no_sts,), restraints=(re_but,))
    )
    assert res_psts.all_stand is True

    # role="ring" + bonded layers + growth missing on steel frame + hot ON_STAND_IN
    rf_role = replace(
        rf_ground,
        springings=(SpringingSpec("left", "left", _band(0.8)),),
        rise=_band(0.25),
        linings=(
            _lining(
                "lin",
                (),
                (
                    _layer("ifb-k23", 0.1143, role="ring"),
                    _layer("ifb-k23", 0.1143, role="ring"),
                    _layer("kaowool-blanket-8pcf", 0.0508, role="insulation"),
                ),
            ),
        ),
    )
    res_role = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_role,)))
    assert res_role.all_stand is True

    rf_bonded_diff = replace(
        rf_ground,
        springings=(SpringingSpec("left", "left", _band(0.8)),),
        linings=(
            _lining(
                "lin",
                (),
                (
                    _layer("ifb-k23", 0.1143),
                    _layer("firebrick-medium-duty-smithfield", 0.1143, bonded=True),
                ),
            ),
        ),
    )
    res_bdiff = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_bonded_diff,)))
    assert "different materials" in str(res_bdiff.missing)

    # Frame growth missing for castable arch in steel frame
    rf_cast = replace(
        rf_ground,
        springings=(SpringingSpec("left", "left", _band(0.8)),),
        rise=_band(0.25),
        linings=(_lining("lin", (), (_layer("kaolite-2600-li", 0.1143),)),),
    )
    res_nog = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_cast,)))
    assert "thermal growth is not sourced" in str(res_nog.missing)

    # Hot ON_STAND_IN on thin flat IFB arch carrying heavy load
    rf_crush = replace(
        rf_ground,
        springings=(SpringingSpec("left", "left", _band(0.5)),),
        rise=_band(0.12),
        linings=(
            _lining(
                "lin",
                (),
                (
                    _layer("ifb-k23", 0.05),
                    _layer("firebrick-high-duty-jet-dp", 1.5),
                ),
            ),
        ),
    )
    res_crush = statics_from_spec(
        _spec(
            chambers=(_chamber(width=3.5, walls=(wall_lin,)),),
            roofs=(rf_crush,),
            restraints=(re_but,),
        )
    )
    assert res_crush.stands["cold"] is True
    assert res_crush.stands["hot"] is None
    assert res_crush.missing == ON_STAND_IN

    # Multi-station arch: station 1 hits hot ON_STAND_IN, station 2 remains safe -> hot stays None
    rf_mix_si = replace(
        rf_crush,
        stations=(
            RoofStationSpec(
                "wide", _band(0.0), None, (), _band(0.12), None, _band(3.5), None, None
            ),
            RoofStationSpec(
                "calm", _band(1.0), None, (), _band(0.45), None, _band(1.0), None, None
            ),
        ),
    )
    res_mix_si = statics_from_spec(
        _spec(
            chambers=(_chamber(width=3.5, walls=(wall_lin,)),),
            roofs=(rf_mix_si,),
            restraints=(re_but,),
        )
    )
    assert isinstance(res_mix_si.stands["cold"], bool)
    assert res_mix_si.stands["hot"] is None
    assert res_mix_si.missing == ON_STAND_IN


def test_multi_chamber_rows_and_kitade_across_vs_along() -> None:
    # Real design2 kilns load and refuse cleanly without raising
    for kid in ("kitade-tojilo", "tamba", "fujiwara-bizen"):
        sp = load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml")
        r = statics_from_spec(sp)
        assert isinstance(r, KilnStatics)
        assert r.all_stand is None
        assert r.missing is not None

    # Kitade-like 2-chamber kiln spanning ACROSS: explicitly runs across-draft analysis
    side_wall = _lining("sides", ("left", "right"), (_layer("ifb-k23", 0.2286),))
    ch1 = _chamber("chamber-1", width=2.4, length=1.2, z_floor=0.3, walls=(side_wall,))
    ch2 = _chamber("chamber-2", width=2.4, length=1.2, z_floor=1.0, walls=(side_wall,))
    rf1_ac = _roof(
        "roof-1",
        over=("chamber-1",),
        spans="across",
        springings=(SpringingSpec("left", "left", _band(1.3)),),
        rise=0.5,
        linings=(_lining("lin", (), (_layer("ifb-k23", 0.2286),)),),
    )
    rf2_ac = _roof(
        "roof-2",
        over=("chamber-2",),
        spans="across",
        springings=(SpringingSpec("left", "left", _band(2.0)),),
        rise=0.5,
        linings=(_lining("lin", (), (_layer("ifb-k23", 0.2286),)),),
    )
    res_across = statics_from_spec(_spec(chambers=(ch1, ch2), roofs=(rf1_ac, rf2_ac)))
    assert res_across.kind == "cross-section"
    assert res_across.all_stand is True
    assert "roof-1: least on the frame, cold" in res_across.numbers
    assert "roof-2: least on the frame, cold" in res_across.numbers

    # 2-chamber stepped climbing row spanning ALONG (both frame and buttress)
    front_wall = _lining("front", ("front",), (_layer("firebrick-medium-duty-smithfield", 0.2286),))
    back_wall = _lining("back", ("back",), (_layer("firebrick-medium-duty-smithfield", 0.2286),))
    r_ch1 = _chamber("chamber-1", width=2.0, length=1.2, z_floor=0.0, walls=(front_wall,))
    r_ch2 = _chamber("chamber-2", width=2.0, length=1.2, z_floor=0.4, walls=(back_wall,))
    r_rf1 = _roof(
        "roof-1",
        over=("chamber-1",),
        spans="along",
        springings=(SpringingSpec("front", "front", _band(1.0)),),
        rise=0.45,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2286),)),),
    )
    r_rf2 = _roof(
        "roof-2",
        over=("chamber-2",),
        spans="along",
        springings=(SpringingSpec("front", "front", _band(1.4)),),
        rise=0.45,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2286),)),),
    )
    shared = WallSpec(
        "wall-1-2",
        ("chamber-1", "chamber-2"),
        "across",
        _band(0.2286),
        _lining("w12", (), (_layer("firebrick-medium-duty-smithfield", 0.2286),)),
    )
    res_row_frame = statics_from_spec(
        _spec(chambers=(r_ch1, r_ch2), roofs=(r_rf1, r_rf2), walls=(shared,))
    )
    assert res_row_frame.kind == "arches along the draft"
    assert res_row_frame.all_stand is True
    assert res_row_frame.numbers["least on the frame at the front, cold"] >= 0.0

    re_but = RestraintSpec("b", ("roof-1", "roof-2"), "buttresses", (), None, ())
    res_row_but = statics_from_spec(
        _spec(chambers=(r_ch1, r_ch2), roofs=(r_rf1, r_rf2), walls=(shared,), restraints=(re_but,))
    )
    assert res_row_but.all_stand is True
    assert "least on the buttress at the back, hot" in res_row_but.numbers

    # Mixed across + along kiln (like fujiwara-bizen with valid materials)
    m_ch1 = _chamber("dogi", width=1.6, length=1.4, z_floor=0.0, walls=(side_wall,))
    m_ch2 = _chamber("c1", width=1.6, length=1.2, z_floor=0.0, walls=(front_wall, back_wall))
    m_rf1 = replace(
        rf1_ac,
        name="r-dogi",
        over=("dogi",),
        springings=(SpringingSpec("left", "left", _band(0.8)),),
    )
    m_rf2 = replace(
        r_rf1, name="r-c1", over=("c1",), springings=(SpringingSpec("front", "front", _band(0.8)),)
    )
    res_mixed = statics_from_spec(_spec(chambers=(m_ch1, m_ch2), roofs=(m_rf1, m_rf2)))
    assert res_mixed.kind == "mixed across/along vaults"
    assert res_mixed.all_stand is True

    # Missing shared wall refusal, single-chamber ground-sprung along-draft, and row error paths
    res_noshared = statics_from_spec(_spec(chambers=(r_ch1, r_ch2), roofs=(r_rf1, r_rf2)))
    assert "no shared wall" in str(res_noshared.missing)

    # Single chamber along-draft ground-sprung + ON_STAND_IN + error paths
    s_ch = _chamber("s", width=1.2, length=3.5, z_floor=0.0, walls=(front_wall, back_wall))
    s_rf_g = _roof(
        "sr",
        over=("s",),
        spans="along",
        springings=(SpringingSpec("front", "front", _band(0.0)),),
        rise=1.2,
        linings=(_lining("lin", (), (_layer("ifb-k23", 0.25),)),),
    )
    res_sg = statics_from_spec(_spec(chambers=(s_ch,), roofs=(s_rf_g,)))
    assert res_sg.kind == "arches along the draft"
    assert res_sg.all_stand is True

    s_rf_si = replace(
        s_rf_g,
        springings=(SpringingSpec("front", "front", _band(0.5)),),
        rise=_band(0.15),
        linings=(
            _lining(
                "lin", (), (_layer("ifb-k23", 0.05), _layer("firebrick-high-duty-jet-dp", 1.5))
            ),
        ),
    )
    assert (
        statics_from_spec(
            _spec(
                chambers=(
                    replace(
                        s_ch,
                        walls=(
                            _lining(
                                "fb",
                                ("front", "back"),
                                (_layer("firebrick-medium-duty-smithfield", 0.35),),
                            ),
                        ),
                    ),
                ),
                roofs=(s_rf_si,),
                restraints=(RestraintSpec("b", ("sr",), "buttresses", (), None, ()),),
            )
        ).missing
        == ON_STAND_IN
    )
    assert "no wall lining" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(s_ch, walls=()),),
                roofs=(
                    replace(s_rf_si, linings=(_lining("l", (), (_layer("ifb-k23", 0.1143),)),)),
                ),
            )
        ).missing
    )
    assert "thermal growth" in str(
        statics_from_spec(
            _spec(
                chambers=(s_ch,),
                roofs=(
                    replace(
                        s_rf_si, linings=(_lining("l", (), (_layer("kaolite-2600-li", 0.15),)),)
                    ),
                ),
            )
        ).missing
    )

    # Multi-chamber semicircle row (no end skewbacks) + hot ON_STAND_IN + row error paths
    semi_rf1 = replace(
        r_rf1,
        profile="semicircle",
        springings=(SpringingSpec("f", "front", _band(0.6)),),
        rise=_band(0.6),
    )
    semi_rf2 = replace(
        r_rf2,
        profile="semicircle",
        springings=(SpringingSpec("f", "front", _band(0.6)),),
        rise=_band(0.6),
    )
    unrelated_wall = WallSpec("unrelated", ("a", "b"), "across", None, shared.lining)
    res_semi = statics_from_spec(
        _spec(chambers=(r_ch1, r_ch2), roofs=(semi_rf1, semi_rf2), walls=(unrelated_wall, shared))
    )
    assert res_semi.all_stand is True

    si_row_rf1 = replace(
        r_rf1,
        springings=(SpringingSpec("f", "front", _band(0.5)),),
        rise=_band(0.15),
        linings=(
            _lining("l", (), (_layer("ifb-k23", 0.05), _layer("firebrick-high-duty-jet-dp", 1.5))),
        ),
    )
    si_row_rf2 = replace(si_row_rf1, name="roof-2", over=("chamber-2",))
    res_row_si = statics_from_spec(
        _spec(
            chambers=(replace(r_ch1, length=_band(3.5)), replace(r_ch2, length=_band(3.5))),
            roofs=(si_row_rf1, si_row_rf2),
            walls=(shared,),
            restraints=(re_but,),
        )
    )
    assert res_row_si.stands["hot"] is None
    assert res_row_si.missing == ON_STAND_IN

    # Row validation refusals (front/back/shared wall missing, growth missing, mixed failure)
    assert "front" in str(
        statics_from_spec(
            _spec(chambers=(replace(r_ch1, walls=()), r_ch2), roofs=(r_rf1, r_rf2), walls=(shared,))
        ).missing
    )
    assert "back" in str(
        statics_from_spec(
            _spec(chambers=(r_ch1, replace(r_ch2, walls=())), roofs=(r_rf1, r_rf2), walls=(shared,))
        ).missing
    )
    bad_shared = WallSpec("w12", ("chamber-1", "chamber-2"), "across", None, _lining("w12", (), ()))
    assert "has no layers" in str(
        statics_from_spec(
            _spec(chambers=(r_ch1, r_ch2), roofs=(r_rf1, r_rf2), walls=(bad_shared,))
        ).missing
    )
    cast_rf1 = replace(r_rf1, linings=(_lining("l", (), (_layer("kaolite-2600-li", 0.2),)),))
    assert "thermal growth" in str(
        statics_from_spec(
            _spec(chambers=(r_ch1, r_ch2), roofs=(cast_rf1, r_rf2), walls=(shared,))
        ).missing
    )
    assert "unknown chamber" in str(
        statics_from_spec(
            _spec(chambers=(r_ch1, r_ch2), roofs=(replace(r_rf1, over=("nope",)), r_rf2))
        ).missing
    )
    assert "not modelled along" in str(
        statics_from_spec(
            _spec(chambers=(r_ch1, r_ch2), roofs=(replace(r_rf1, profile="pointed"), r_rf2))
        ).missing
    )
    assert "length is not given" in str(
        statics_from_spec(
            _spec(chambers=(replace(r_ch1, length=None), r_ch2), roofs=(r_rf1, r_rf2))
        ).missing
    )
    assert "floor level" in str(
        statics_from_spec(
            _spec(chambers=(replace(r_ch1, z_floor=None), r_ch2), roofs=(r_rf1, r_rf2))
        ).missing
    )
    assert "rise is not given" in str(
        statics_from_spec(
            _spec(chambers=(r_ch1, r_ch2), roofs=(replace(r_rf1, rise=None), r_rf2))
        ).missing
    )
    assert "exceeds half" in str(
        statics_from_spec(
            _spec(chambers=(r_ch1, r_ch2), roofs=(replace(r_rf1, rise=_band(1.0)), r_rf2))
        ).missing
    )
    assert "no lining" in str(
        statics_from_spec(
            _spec(chambers=(r_ch1, r_ch2), roofs=(replace(r_rf1, linings=()), r_rf2))
        ).missing
    )
    assert "no lining" in str(
        statics_from_spec(
            _spec(chambers=(m_ch1, m_ch2), roofs=(m_rf1, replace(m_rf2, linings=())))
        ).missing
    )


def test_missing_dimensions_and_edge_refusals() -> None:
    # Empty roofs / floor-above only / unknown form / crossing / unspanned / unsupported form
    assert statics_from_spec(_spec(chambers=(_chamber(),), roofs=())).kind == "no roof"
    rf_fa = _roof(form="floor-above", profile=None, spans=None, rise=None)
    assert "floor-above" in str(
        statics_from_spec(_spec(chambers=(_chamber(),), roofs=(rf_fa,))).missing
    )
    rf_none_form = _roof(form=None, profile=None, spans=None, rise=None)
    assert "no resolved form" in str(
        statics_from_spec(_spec(chambers=(_chamber(),), roofs=(rf_none_form,))).missing
    )
    rf_cross = _roof(crosses="other")
    assert (
        statics_from_spec(_spec(chambers=(_chamber(),), roofs=(rf_cross,))).kind == "crossing vault"
    )
    rf_unspan = _roof(spans=None)
    assert "span direction" in str(
        statics_from_spec(_spec(chambers=(_chamber(),), roofs=(rf_unspan,))).missing
    )
    rf_unk = _roof(form="corbel", profile=None, spans=None, rise=None)
    assert "unsupported roof form" in str(
        statics_from_spec(_spec(chambers=(_chamber(),), roofs=(rf_unk,))).missing
    )

    # Material fallback via LayerSpec.material when library=None, and rf.over=() on 1 chamber
    ch_earth = _chamber(
        walls=(
            _lining(
                "sides",
                ("left", "right"),
                (
                    LayerSpec("ifb-k23", None, None, _band(0.1143), None, None),
                    LayerSpec("mystery", None, None, _band(0.05), None, None),
                    LayerSpec("ifb-jm28", None, None, None, None, None),
                ),
                backing_by="earth",
            ),
        ),
        z_top=0.8,
    )
    rf_one_ch = _roof(
        over=(),
        linings=(
            _lining(
                "lin",
                (),
                (
                    LayerSpec("ifb-k23", None, None, _band(0.1143), None, None),
                    LayerSpec("blank", None, None, None, None, None),
                ),
            ),
        ),
    )
    res_earth = statics_from_spec(_spec(chambers=(ch_earth,), roofs=(rf_one_ch,)))
    assert res_earth.all_stand is True
    assert "least on the buttress, cold" in res_earth.numbers

    # Unbounded / non-positive geometry bands & invalid crowns/springings
    valid_lin = _lining("lin", (), (_layer("ifb-k23", 0.1143),))
    wall_lin = _lining("sides", ("left", "right"), (_layer("ifb-k23", 0.1143),))
    ch_ok = _chamber(walls=(wall_lin,), z_top=1.0)
    rf_ok = _roof(linings=(valid_lin,))

    assert "unbounded" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_ok, width=Band(1.0, math.inf)),), roofs=(rf_ok,))
        ).missing
    )
    assert "must be positive" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_ok, width=_band(0.0)),), roofs=(rf_ok,))
        ).missing
    )
    assert "must be non-negative" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(ch_ok, z_floor=_band(-1.0), z_top=_band(-2.0)),), roofs=(rf_ok,)
            )
        ).missing
    )
    assert "ring thickness" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_ok,),
                roofs=(replace(rf_ok, linings=(_lining("lin", (), (_layer("ifb-k23", 0.0),)),)),),
            )
        ).missing
    )
    assert "outer layer thickness" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_ok,),
                roofs=(
                    replace(
                        rf_ok,
                        linings=(
                            _lining("lin", (), (_layer("ifb-k23", 0.1143), _layer("ifb-k23", 0.0))),
                        ),
                    ),
                ),
            )
        ).missing
    )
    assert "springing 'l' level" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_ok,),
                roofs=(replace(rf_ok, springings=(SpringingSpec("l", "left", None),)),),
            )
        ).missing
    )
    assert "uneven springings" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_ok,),
                roofs=(
                    replace(
                        rf_ok,
                        springings=(
                            SpringingSpec("l", "left", _band(0.8)),
                            SpringingSpec("r", "right", _band(1.0)),
                        ),
                    ),
                ),
            )
        ).missing
    )
    assert "below chamber" in str(
        statics_from_spec(
            _spec(
                chambers=(_chamber(z_floor=1.0, walls=(wall_lin,)),),
                roofs=(replace(rf_ok, springings=(SpringingSpec("l", "left", _band(0.5)),)),),
            )
        ).missing
    )
    assert "not above springline" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_ok,),
                roofs=(replace(rf_ok, rise=None, z_crown=_band(0.5)),),
            )
        ).missing
    )
    assert "crown level" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_ok,),
                roofs=(replace(rf_ok, rise=None, z_crown=Band(1.0, math.inf)),),
            )
        ).missing
    )
    assert "exceeds half the span" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_ok,),
                roofs=(replace(rf_ok, rise=_band(0.9)),),
            )
        ).missing
    )
    assert "isn't cut into a plane section" in str(
        statics_from_spec(_spec(chambers=(replace(ch_ok, plan="outline"),), roofs=(rf_ok,))).missing
    )
    assert "not modelled as a circular ring" in str(
        statics_from_spec(
            _spec(chambers=(ch_ok,), roofs=(replace(rf_ok, profile="pointed"),))
        ).missing
    )
    assert "no wall lining" in str(
        statics_from_spec(_spec(chambers=(replace(ch_ok, walls=()),), roofs=(rf_ok,))).missing
    )
    # Multi-wall fallback: first wall fails thickness, second wall fails -> error propagated
    bad_w0 = _lining(
        "w0", ("left",), (LayerSpec("mystery", None, None, _band(0.1143), None, None),)
    )
    bad_w1 = _lining("w1", ("left",), (LayerSpec("ifb-k23", "ifb-k23", None, None, None, None),))
    bad_w2 = _lining("w2", ("right",), (_layer("ifb-k23", 0.0),))
    bad_w3 = _lining("w3", ("left",), ())
    assert "primary layer material" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_ok, walls=(bad_w0,)),), roofs=(rf_ok,))
        ).missing
    )
    assert "thickness is not given" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_ok, walls=(bad_w1,)),), roofs=(rf_ok,))
        ).missing
    )
    assert "thickness must be positive" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_ok, walls=(bad_w1, bad_w2)),), roofs=(rf_ok,))
        ).missing
    )
    assert "has no layers" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_ok, walls=(bad_w3,)),), roofs=(rf_ok,))
        ).missing
    )
    # Station error paths (RoofSpec.stations & ChamberSpec.stations)
    bad_st1 = (RoofStationSpec("s1", _band(0.0), None, (), None, None, None, None, None),)
    assert "station 's1' rise" in str(
        statics_from_spec(
            _spec(chambers=(ch_ok,), roofs=(replace(rf_ok, rise=None, stations=bad_st1),))
        ).missing
    )
    bad_st2 = (
        RoofStationSpec("s1", _band(0.0), None, (), _band(0.2), None, _band(0.0), None, None),
    )
    assert "station 's1' span" in str(
        statics_from_spec(
            _spec(chambers=(ch_ok,), roofs=(replace(rf_ok, stations=bad_st2),))
        ).missing
    )
    bad_st3 = (
        RoofStationSpec(
            "s1",
            _band(0.0),
            None,
            (SpringingSpec("l", "left", None),),
            _band(0.2),
            None,
            _band(1.0),
            None,
            None,
        ),
    )
    assert "station 's1' springing" in str(
        statics_from_spec(
            _spec(chambers=(ch_ok,), roofs=(replace(rf_ok, stations=bad_st3),))
        ).missing
    )
    bad_pst = (
        PlanStationSpec("p1", _band(0.0), _band(0.0)),
        PlanStationSpec("p2", _band(1.0), _band(1.0)),
    )
    assert "plan station 'p1' width" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_ok, stations=bad_pst),), roofs=(rf_ok,))
        ).missing
    )
    assert "unknown chamber" in str(
        statics_from_spec(_spec(chambers=(ch_ok,), roofs=(replace(rf_ok, over=("nope",)),))).missing
    )
    assert "not name the chamber" in str(
        statics_from_spec(
            _spec(chambers=(ch_ok, _chamber("c2")), roofs=(replace(rf_ok, over=()),))
        ).missing
    )
    # Outer layer with finite thickness but unmapped material is refused
    rf_bad_over = replace(
        rf_ok,
        linings=(
            _lining(
                "lin",
                (),
                (
                    _layer("ifb-k23", 0.1143),
                    LayerSpec("mystery", None, None, _band(0.05), None, None),
                ),
            ),
        ),
    )
    assert "outer layer material" in str(
        statics_from_spec(_spec(chambers=(ch_ok,), roofs=(rf_bad_over,))).missing
    )


def test_must_fail_thin_and_unstable_arches() -> None:
    """N1/N2 negative cases: thin semicircular arch (t/R < 0.1075) and thin dome collapse cold."""
    wall_lin = _lining(
        "sides", ("left", "right"), (_layer("firebrick-medium-duty-smithfield", 0.2286),)
    )
    ch = _chamber(width=2.0, walls=(wall_lin,))
    # t = 0.05 m on R_centre = 1.025 m -> t/R = 0.0488 < 0.1075 (cannot stand cold or hot)
    rf_thin = _roof(
        profile="semicircle",
        springings=(SpringingSpec("left", "left", _band(0.0)),),
        rise=1.0,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.05),)),),
    )
    res_arch = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_thin,)))
    assert res_arch.stands["cold"] is False
    assert res_arch.stands["hot"] is False
    assert res_arch.all_stand is False

    # Same thin semicircle in a multi-chamber row along the draft
    front_wall = _lining("front", ("front",), (_layer("firebrick-medium-duty-smithfield", 0.3),))
    back_wall = _lining("back", ("back",), (_layer("firebrick-medium-duty-smithfield", 0.3),))
    c1 = _chamber("c1", width=2.0, length=2.0, walls=(front_wall,))
    c2 = _chamber("c2", width=2.0, length=2.0, walls=(back_wall,))
    shared = WallSpec(
        "w12",
        ("c1", "c2"),
        "across",
        _band(0.3),
        _lining("w12", (), (_layer("firebrick-medium-duty-smithfield", 0.3),)),
    )
    r1 = replace(
        rf_thin,
        name="r1",
        over=("c1",),
        spans="along",
        springings=(SpringingSpec("f", "front", _band(0.5)),),
    )
    r2 = replace(
        rf_thin,
        name="r2",
        over=("c2",),
        spans="along",
        springings=(SpringingSpec("f", "front", _band(0.5)),),
    )
    res_row = statics_from_spec(_spec(chambers=(c1, c2), roofs=(r1, r2), walls=(shared,)))
    assert res_row.stands["cold"] is False

    # Thin hemisphere dome (t/R = 0.02 < 0.0428) collapses cold
    ch_d = _chamber(plan="circle", width=None, length=None, diameter=2.0, z_floor=0.0)
    rf_d = _roof(
        form="dome",
        profile="dome-on-round-plan",
        spans=None,
        springings=(SpringingSpec("rim", "wall", _band(0.0)),),
        rise=1.0,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.02),)),),
    )
    res_dome = statics_from_spec(_spec(chambers=(ch_d,), roofs=(rf_d,)))
    assert res_dome.stands["cold"] is False


@pytest.mark.slow
def test_all_52_reference_specs_sweep(capsys: pytest.CaptureFixture[str]) -> None:
    specs = reference_specs()
    assert len(specs) == 52
    passed: list[str] = []
    refused: dict[str, str] = {}
    failed: dict[str, dict[str, bool | None]] = {}

    for kid, sp in sorted(specs.items()):
        res = statics_from_spec(sp)
        assert isinstance(res, KilnStatics)
        assert set(res.stands) == set(STATES)
        if res.all_stand is True:
            passed.append(kid)
            assert res.missing is None
        elif res.all_stand is None:
            assert res.missing is not None
            refused[kid] = f"{res.kind}: {res.missing}"
        else:
            failed[kid] = res.stands

    print(
        f"\nreference_specs sweep: total={len(specs)} "
        f"PASS={len(passed)} REFUSED={len(refused)} FAIL={len(failed)}"
    )
    print(f"PASS: {passed}")
    for kid, why in sorted(refused.items()):
        print(f"REFUSED {kid}: {why}")

    assert failed == {}
    assert {
        "fast-fire",
        "fast-fire-anderson",
        "kahler-salt",
        "kato-coal",
        "olsen-crossdraft-36",
        "singh-coal",
    } <= set(passed)
    assert "blakebrough-tasmania" in refused
    assert "flat roof" in refused["blakebrough-tasmania"]
    assert "church-skaelskor" in refused
    assert "crossing vault" in refused["church-skaelskor"]
    assert "hollyweird" in refused
    assert "sail dome" in refused["hollyweird"]
