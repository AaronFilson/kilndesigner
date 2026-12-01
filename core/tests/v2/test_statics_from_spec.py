"""Tests for the V2-3 direct ``KilnSpec -> v2/statics`` adapter (``from_spec.py``)."""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from kilndesigner.v2.hot import FaceThermalProfile
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    ChamberSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OutlineSegmentSpec,
    PlanStationSpec,
    RestraintSpec,
    RoofSpec,
    RoofStationSpec,
    SpringingSpec,
    WallSpec,
    load_spec,
    reference_specs,
)
from kilndesigner.v2.statics.from_spec import statics_band_from_spec, statics_from_spec
from kilndesigner.v2.statics.types import ON_STAND_IN, STATES, KilnStatics
from kilndesigner.working import Step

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

    # Sail dome (hollyweird passes!) and multiple round domes refusal
    hw = load_spec(DEFAULT_DESIGN2_DIR / "hollyweird.yaml")
    res_hw = statics_from_spec(hw)
    assert res_hw.kind == "sail dome"
    assert res_hw.stands == {"cold": True, "hot": True}
    assert res_hw.all_stand is True
    assert res_hw.numbers["least on the walls' buttress, cold"] > 0.0
    assert res_hw.numbers["least on the walls' buttress, hot"] > 0.0

    # Square dome without width/length refuses width, and with width/length passes
    res_sq_missing = statics_from_spec(
        _spec(chambers=(replace(ch_g, plan="square"),), roofs=(rf_g,))
    )
    assert res_sq_missing.kind == "sail dome"
    assert "width is not given" in str(res_sq_missing.missing)

    sq_wall = _lining("sides", ("all",), (_layer("firebrick-medium-duty-smithfield", 0.3),))
    ch_sq = _chamber(
        plan="square", width=2.0, length=2.0, diameter=None, z_floor=0.0, walls=(sq_wall,)
    )
    rf_sq = replace(
        rf_g, profile="sail-dome", springings=(SpringingSpec("rim", "all", _band(1.0)),)
    )
    res_sq = statics_from_spec(_spec(chambers=(ch_sq,), roofs=(rf_sq,)))
    assert res_sq.kind == "sail dome"
    assert res_sq.all_stand is True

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

    # Castable round dome (kaolite-2600-li ring + ground-sprung / castable wall -> crushing=None)
    ch_cast_d = replace(
        ch_g,
        walls=(_lining("wall", ("wall",), (_layer("kaolite-2600-li", 0.3),)),),
    )
    rf_cast_d = replace(
        rf_g,
        springings=(SpringingSpec("rim", "wall", _band(0.8)),),
        linings=(_lining("lin", (), (_layer("kaolite-2600-li", 0.2),)),),
    )
    assert statics_from_spec(_spec(chambers=(ch_cast_d,), roofs=(rf_cast_d,))).all_stand is True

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
            _spec(chambers=(r_ch1, r_ch2), roofs=(replace(r_rf1, profile="parabolic"), r_rf2))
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
            _spec(chambers=(ch_ok,), roofs=(replace(rf_ok, profile="parabolic"),))
        ).missing
    )
    assert "below half the span" in str(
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


def test_pointed_arches_across_and_along() -> None:
    """Pointed two-centered arches across and along the draft (single and multi-chamber)."""
    wall_fb = _lining("fb", ("front", "back"), (_layer("firebrick-medium-duty-smithfield", 0.35),))
    wall_lr = _lining("lr", ("left", "right"), (_layer("firebrick-medium-duty-smithfield", 0.35),))
    ring_lin = _lining(
        "lin",
        (),
        (
            _layer("firebrick-medium-duty-smithfield", 0.2286),
            _layer("ifb-k23", 0.0762),
        ),
    )

    # Single chamber pointed arch across the draft on walls (buttressed and framed)
    ch_ac = _chamber(width=1.4, length=1.6, walls=(wall_lr,))
    rf_ac = _roof(
        profile="pointed",
        spans="across",
        springings=(SpringingSpec("left", "left", _band(0.8)),),
        rise=1.2,
        linings=(ring_lin,),
    )
    re_but = RestraintSpec("b", ("roof",), "buttresses", (), None, ())
    res_ac_but = statics_from_spec(_spec(chambers=(ch_ac,), roofs=(rf_ac,), restraints=(re_but,)))
    assert res_ac_but.kind == "cross-section"
    assert res_ac_but.stands == {"cold": True, "hot": True}
    assert res_ac_but.numbers["least on the buttress, cold"] >= 0.0

    res_ac_frm = statics_from_spec(_spec(chambers=(ch_ac,), roofs=(rf_ac,)))
    assert res_ac_frm.all_stand is True
    assert res_ac_frm.numbers["ring thermal growth, hot"] > 0.0

    # Ground-sprung pointed arch (height == 0 -> held="none")
    rf_g = replace(rf_ac, springings=(SpringingSpec("left", "left", _band(0.0)),))
    res_g = statics_from_spec(_spec(chambers=(ch_ac,), roofs=(rf_g,)))
    assert res_g.all_stand is True
    assert res_g.numbers["least push at the feet, cold"] >= 0.0

    # Single chamber pointed arch along the draft
    ch_al = _chamber(width=1.8, length=1.5, walls=(wall_fb,))
    rf_al = replace(
        rf_ac,
        spans="along",
        springings=(SpringingSpec("front", "front", _band(0.6)),),
        rise=_band(1.3),
    )
    res_al = statics_from_spec(_spec(chambers=(ch_al,), roofs=(rf_al,), restraints=(re_but,)))
    assert res_al.kind == "arches along the draft"
    assert res_al.all_stand is True

    # Multi-chamber stepped pointed row along the draft (frame and buttress)
    front_w = _lining("front", ("front",), (_layer("firebrick-medium-duty-smithfield", 0.35),))
    back_w = _lining("back", ("back",), (_layer("firebrick-medium-duty-smithfield", 0.35),))
    c1 = _chamber("c1", width=2.0, length=1.4, z_floor=0.0, walls=(front_w,))
    c2 = _chamber("c2", width=2.0, length=1.4, z_floor=0.4, walls=(back_w,))
    shared = WallSpec(
        "w12",
        ("c1", "c2"),
        "across",
        _band(0.35),
        _lining("w12", (), (_layer("firebrick-medium-duty-smithfield", 0.35),)),
    )
    r1 = replace(
        rf_al,
        name="r1",
        over=("c1",),
        springings=(SpringingSpec("f", "front", _band(0.7)),),
        rise=_band(1.1),
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2286),)),),
    )
    r2 = replace(
        r1,
        name="r2",
        over=("c2",),
        springings=(SpringingSpec("f", "front", _band(1.1)),),
    )
    res_row = statics_from_spec(_spec(chambers=(c1, c2), roofs=(r1, r2), walls=(shared,)))
    assert res_row.kind == "arches along the draft"
    assert res_row.all_stand is True

    # Real Kyoto climbing kilns refuse honestly on missing springing/material (never fabricate)
    for kid in ("kyoto-climbing", "suzuki-kyoto"):
        sp = load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml")
        r = statics_from_spec(sp)
        assert r.all_stand is None
        assert r.missing is not None
        assert "pointed" not in r.missing

    # Pointed arch with rise < span/2 refuses cleanly along the draft too
    res_shallow = statics_from_spec(
        _spec(chambers=(ch_al,), roofs=(replace(rf_al, rise=_band(0.3)),))
    )
    assert res_shallow.all_stand is None
    assert "below half the span" in str(res_shallow.missing)


def test_sail_domes_polygon_outline_y_walls_and_refusals() -> None:
    """Sail domes over rectangular (X or Y walls), polygonal, and outline plans."""
    shell_lin = _lining(
        "lin",
        (),
        (_layer("kaolite-2600-li", 0.1143), _layer("ifb-k23", 0.0508)),
    )
    wall_fb = _lining("fb", ("front", "back"), (_layer("firebrick-medium-duty-smithfield", 0.35),))
    wall_all = _lining("all", ("all",), (_layer("firebrick-medium-duty-smithfield", 0.35),))
    rf_base = _roof(
        form="dome",
        profile="sail-dome",
        spans=None,
        springings=(SpringingSpec("rim", "all", _band(0.9)),),
        rise=0.45,
        linings=(shell_lin,),
    )

    # Wide chamber with only front/back walls -> transposes to slice across Y
    ch_fb = _chamber(width=2.2, length=1.4, walls=(wall_fb,))
    res_fb = statics_from_spec(_spec(chambers=(ch_fb,), roofs=(rf_base,)))
    assert res_fb.kind == "sail dome"
    assert res_fb.all_stand is True

    # Wide chamber with all walls -> takes shorter span (l < w)
    ch_wide = _chamber(width=2.2, length=1.4, walls=(wall_all,))
    res_wide = statics_from_spec(_spec(chambers=(ch_wide,), roofs=(rf_base,)))
    assert res_wide.all_stand is True

    # Ground-sprung sail dome (springline == 0)
    rf_g = replace(rf_base, springings=(SpringingSpec("rim", "all", _band(0.0)),))
    res_g = statics_from_spec(_spec(chambers=(ch_wide,), roofs=(rf_g,)))
    assert res_g.all_stand is True

    # Regular polygon (octagon) sail dome
    ch_poly = replace(
        _chamber(plan="polygon", width=None, length=None, diameter=2.0, walls=(wall_all,)),
        sides=8,
    )
    res_poly = statics_from_spec(_spec(chambers=(ch_poly,), roofs=(rf_base,)))
    assert res_poly.kind == "sail dome"
    assert res_poly.all_stand is True

    # Outline plan using line + arc segments (bowed out and bowed in)
    segs_rect = (
        OutlineSegmentSpec(
            "s1", "line", _band(-1.0), _band(-1.0), None, _band(1.0), _band(-1.0), None, None, None
        ),
        OutlineSegmentSpec(
            "s2", "line", _band(1.0), _band(-1.0), None, _band(1.0), _band(1.0), None, None, None
        ),
        OutlineSegmentSpec(
            "s3", "line", _band(1.0), _band(1.0), None, _band(-1.0), _band(1.0), None, None, None
        ),
        OutlineSegmentSpec(
            "s4", "line", _band(-1.0), _band(1.0), None, _band(-1.0), _band(-1.0), None, None, None
        ),
    )
    ch_out = replace(
        _chamber(plan="outline", width=None, length=None, walls=(wall_all,)), outline=segs_rect
    )
    res_out = statics_from_spec(_spec(chambers=(ch_out,), roofs=(rf_base,)))
    assert res_out.kind == "sail dome"
    assert res_out.all_stand is True

    # Outline with bowed-out and bowed-in arcs (both bows branches) + full circle arc
    segs_arc = (
        OutlineSegmentSpec(
            "a1",
            "arc",
            _band(0.0),
            _band(-1.0),
            None,
            _band(0.0),
            _band(1.0),
            None,
            _band(1.2),
            "out",
        ),
        OutlineSegmentSpec(
            "a2",
            "arc",
            _band(0.0),
            _band(1.0),
            None,
            _band(0.0),
            _band(-1.0),
            None,
            _band(1.2),
            "out",
        ),
    )
    ch_arc = replace(ch_out, outline=segs_arc)
    res_arc = statics_from_spec(_spec(chambers=(ch_arc,), roofs=(rf_base,)))
    assert res_arc.all_stand is True

    segs_circle = (
        OutlineSegmentSpec(
            "c1",
            "arc",
            _band(0.0),
            _band(0.0),
            None,
            _band(0.0),
            _band(0.0),
            None,
            _band(1.0),
            "out",
        ),
    )
    assert (
        statics_from_spec(
            _spec(chambers=(replace(ch_out, outline=segs_circle),), roofs=(rf_base,))
        ).all_stand
        is True
    )

    # Sail dome hot ON_STAND_IN (wide flat dense-brick dome)
    ch_flat_si = _chamber(
        width=4.8,
        length=4.8,
        walls=(_lining("all", ("all",), (_layer("firebrick-medium-duty-smithfield", 0.9),)),),
    )
    rf_flat_si = replace(
        rf_base,
        rise=_band(0.3),
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2286),)),),
    )
    res_si = statics_from_spec(_spec(chambers=(ch_flat_si,), roofs=(rf_flat_si,)))
    assert res_si.stands["cold"] is True
    assert res_si.stands["hot"] is None
    assert res_si.missing == ON_STAND_IN

    # Sail dome refusal paths
    assert "catenary dome" in str(
        statics_from_spec(
            _spec(chambers=(ch_wide,), roofs=(replace(rf_base, profile="catenary"),))
        ).missing
    )
    assert "mixed round and sail" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_wide, _chamber("c2", plan="circle", diameter=2.0)),
                roofs=(rf_base, replace(rf_base, name="d2", over=("c2",))),
            )
        ).missing
    )
    assert "unknown chamber" in str(
        statics_from_spec(
            _spec(chambers=(ch_wide,), roofs=(replace(rf_base, over=("nope",)),))
        ).missing
    )
    assert "no lining" in str(
        statics_from_spec(_spec(chambers=(ch_wide,), roofs=(replace(rf_base, linings=()),))).missing
    )
    assert "floor level" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_wide, z_floor=None),), roofs=(rf_base,))
        ).missing
    )
    assert "rise is not given" in str(
        statics_from_spec(_spec(chambers=(ch_wide,), roofs=(replace(rf_base, rise=None),))).missing
    )
    assert "length is not given" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_wide, length=None),), roofs=(rf_base,))
        ).missing
    )
    assert "no wall lining" in str(
        statics_from_spec(_spec(chambers=(replace(ch_wide, walls=()),), roofs=(rf_base,))).missing
    )
    # Composite walls under a sail dome (mean density + conservative crushing + notes)
    multi_w = _lining(
        "w", ("all",), (_layer("firebrick-medium-duty-smithfield", 0.2), _layer("ifb-k23", 0.1))
    )
    res_multi = statics_from_spec(
        _spec(chambers=(replace(ch_wide, walls=(multi_w,)),), roofs=(rf_base,))
    )
    assert res_multi.kind == "sail dome"
    assert res_multi.stands == {"cold": True, "hot": True}
    assert res_multi.all_stand is True

    multi_w_noted = _lining(
        "w",
        ("all",),
        (
            _layer("firebrick-medium-duty-smithfield", 0.2),
            _layer("ifb-k23", 0.1),
            _layer("unmapped-outer-fibre", 0.025),
        ),
    )
    res_multi_noted = statics_from_spec(
        _spec(chambers=(replace(ch_wide, walls=(multi_w_noted,)),), roofs=(rf_base,))
    )
    assert res_multi_noted.all_stand is True
    assert res_multi_noted.steps[0].note is not None
    assert "unmapped-outer-fibre" in res_multi_noted.steps[0].note

    for dome_yaml in ("example-dome-castable-kiln.yaml", "template-dome-castable.yaml"):
        res_ex = statics_from_spec(load_spec(DEFAULT_DESIGN2_DIR / dome_yaml))
        assert res_ex.kind == "sail dome", dome_yaml
        assert res_ex.stands == {"cold": True, "hot": True}, dome_yaml
        assert res_ex.all_stand is True, dome_yaml
    assert "not modelled" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_wide, plan="oval"),), roofs=(rf_base,))
        ).missing
    )
    assert "sides must be >= 3" in str(
        statics_from_spec(_spec(chambers=(replace(ch_poly, sides=2),), roofs=(rf_base,))).missing
    )
    assert "polygon diameter" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_poly, diameter=None),), roofs=(rf_base,))
        ).missing
    )
    assert "no wall lining" in str(
        statics_from_spec(_spec(chambers=(replace(ch_poly, walls=()),), roofs=(rf_base,))).missing
    )
    assert "no outline segments" in str(
        statics_from_spec(_spec(chambers=(replace(ch_out, outline=()),), roofs=(rf_base,))).missing
    )
    assert "no wall lining" in str(
        statics_from_spec(_spec(chambers=(replace(ch_out, walls=()),), roofs=(rf_base,))).missing
    )
    # Rectangular sail dome falling back to secondary walls (w <= length with front/back walls)
    ch_sec = _chamber(width=1.4, length=2.2, walls=(wall_fb,))
    assert statics_from_spec(_spec(chambers=(ch_sec,), roofs=(rf_base,))).all_stand is True

    # Ground-sprung polygon and outline sail domes (wall is None branch)
    assert statics_from_spec(_spec(chambers=(ch_poly,), roofs=(rf_g,))).all_stand is True
    assert statics_from_spec(_spec(chambers=(ch_out,), roofs=(rf_g,))).all_stand is True

    # Second sail dome referencing unknown chamber (inside _sail_domes)
    assert "unknown chamber" in str(
        statics_from_spec(
            _spec(
                chambers=(ch_wide,),
                roofs=(rf_base, replace(rf_base, name="d2", over=("nope",))),
            )
        ).missing
    )

    # Asymmetric T-rotated outline: all x >= 0 geometry lies within |y| <= 0.01, so all 18
    # strip samples at |at| >= 0.0625 have half_width == 0 -> no valid strips span the plan
    h_pts = [
        (-2.0, -1.0),
        (-1.0, -1.0),
        (-1.0, -0.01),
        (2.0, -0.01),
        (2.0, 0.01),
        (-1.0, 0.01),
        (-1.0, 1.0),
        (-2.0, 1.0),
    ]
    h_shape = tuple(
        OutlineSegmentSpec(
            f"h{i}",
            "line",
            _band(x0),
            _band(y0),
            None,
            _band(x1),
            _band(y1),
            None,
            None,
            None,
        )
        for i, ((x0, y0), (x1, y1)) in enumerate(zip(h_pts, [*h_pts[1:], h_pts[0]], strict=True))
    )
    assert "does not span" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_out, outline=h_shape),), roofs=(rf_base,))
        ).missing
    )

    # Missing outline coordinate / arc radius bands
    for field_name in ("x_from", "y_from", "x_to", "y_to"):
        bad_seg = replace(segs_rect[0], **{field_name: None})
        assert field_name in str(
            statics_from_spec(
                _spec(chambers=(replace(ch_out, outline=(bad_seg,)),), roofs=(rf_base,))
            ).missing
        )
    bad_arc_rad = replace(segs_arc[0], radius=None)
    assert "radius" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_out, outline=(bad_arc_rad,)),), roofs=(rf_base,))
        ).missing
    )

    bad_arc = (
        OutlineSegmentSpec(
            "a1",
            "arc",
            _band(0.0),
            _band(0.0),
            None,
            _band(2.0),
            _band(0.0),
            None,
            _band(0.5),
            "in",
        ),
    )
    assert "under half its chord" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_out, outline=bad_arc),), roofs=(rf_base,))
        ).missing
    )
    bad_shape = (
        OutlineSegmentSpec(
            "x", "spline", _band(0.0), _band(0.0), None, _band(1.0), _band(0.0), None, None, None
        ),
    )
    assert "is not modelled" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_out, outline=bad_shape),), roofs=(rf_base,))
        ).missing
    )
    bad_open = (
        OutlineSegmentSpec(
            "l1", "line", _band(0.0), _band(0.0), None, _band(1.0), _band(0.0), None, None, None
        ),
        OutlineSegmentSpec(
            "l2", "line", _band(1.0), _band(0.0), None, _band(1.0), _band(1.0), None, None, None
        ),
    )
    assert "outline is invalid" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_out, outline=bad_open),), roofs=(rf_base,))
        ).missing
    )
    bad_inward = (
        OutlineSegmentSpec(
            "a1",
            "arc",
            _band(0.0),
            _band(-1.0),
            None,
            _band(0.0),
            _band(1.0),
            None,
            _band(1.2),
            "in",
        ),
        OutlineSegmentSpec(
            "a2",
            "arc",
            _band(0.0),
            _band(1.0),
            None,
            _band(0.0),
            _band(-1.0),
            None,
            _band(1.2),
            "out",
        ),
    )
    assert "outline is invalid" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_out, outline=bad_inward),), roofs=(rf_base,))
        ).missing
    )
    for field in ("x_from", "y_from", "x_to", "y_to"):
        bad_coord = (replace(segs_rect[0], **{field: None}), *segs_rect[1:])
        assert field in str(
            statics_from_spec(
                _spec(chambers=(replace(ch_out, outline=bad_coord),), roofs=(rf_base,))
            ).missing
        )
    bad_rad = (replace(segs_arc[0], radius=None), segs_arc[1])
    assert "radius is not given" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch_out, outline=bad_rad),), roofs=(rf_base,))
        ).missing
    )


def test_crossing_vaults_and_refusals() -> None:
    """Crossing vaults (Church kiln + overburden, hot stand-in, and honest refusals)."""
    church = load_spec(DEFAULT_DESIGN2_DIR / "church-skaelskor.yaml")
    res_church = statics_from_spec(church)
    assert res_church.kind == "crossing vault"
    assert res_church.stands == {"cold": True, "hot": True}
    assert res_church.numbers["least peak push on the walls, cold"] > 0.0
    assert res_church.numbers["least peak push on the walls, hot"] > 0.0
    assert res_church.missing is None

    fw = load_spec(DEFAULT_DESIGN2_DIR / "fireworks-edmonton.yaml")
    res_fw = statics_from_spec(fw)
    assert res_fw.kind == "crossing vault"
    assert res_fw.all_stand is None
    assert res_fw.missing is not None

    # Synthetic crossing vault with overburden + hot ON_STAND_IN
    ch = _chamber("fz", width=2.7432, length=2.7432, z_floor=0.0)
    dense_lin = _lining(
        "lin",
        (),
        (_layer("firebrick-medium-duty-smithfield", 0.1524), _layer("ifb-k23", 0.0508)),
    )
    rf_ac = _roof(
        "ac",
        over=("fz",),
        spans="across",
        springings=(SpringingSpec("l", "left", _band(0.7)),),
        rise=0.35,
        linings=(dense_lin,),
        crosses="al",
    )
    rf_al = _roof(
        "al",
        over=("fz",),
        spans="along",
        springings=(SpringingSpec("f", "front", _band(0.7)),),
        rise=0.45,
        linings=(dense_lin,),
    )
    re_but = RestraintSpec("b", ("ac", "al"), "buttresses", (), None, ())
    res_si = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_ac, rf_al), restraints=(re_but,)))
    assert res_si.stands["cold"] is True
    assert res_si.stands["hot"] is None
    assert res_si.missing == ON_STAND_IN

    # Crossing vault refusals
    assert "exactly two" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(rf_ac,), restraints=(re_but,))).missing
    )
    assert "exactly one" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(rf_ac, replace(rf_al, crosses="ac")), restraints=(re_but,))
        ).missing
    )
    assert "not found" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,), roofs=(replace(rf_ac, crosses="nope"), rf_al), restraints=(re_but,)
            )
        ).missing
    )
    assert "form 'vault'" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(rf_ac, replace(rf_al, form="dome")), restraints=(re_but,))
        ).missing
    )
    assert "unknown chamber" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_ac, over=("x",)), rf_al), restraints=(re_but,))
        ).missing
    )
    assert "unknown chamber" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(rf_ac, replace(rf_al, over=("x",))), restraints=(re_but,))
        ).missing
    )
    ch2 = replace(ch, name="fz2")
    assert "same chamber" in str(
        statics_from_spec(
            _spec(
                chambers=(ch, ch2),
                roofs=(rf_ac, replace(rf_al, over=("fz2",))),
                restraints=(re_but,),
            )
        ).missing
    )
    assert "plan is not modelled" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(ch, plan="circle"),), roofs=(rf_ac, rf_al), restraints=(re_but,)
            )
        ).missing
    )
    assert "orthogonally" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,), roofs=(rf_ac, replace(rf_al, spans="across")), restraints=(re_but,)
            )
        ).missing
    )
    assert "not circular" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,),
                roofs=(rf_ac, replace(rf_al, profile="pointed")),
                restraints=(re_but,),
            )
        ).missing
    )
    assert "width is not given" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch, width=None),), roofs=(rf_ac, rf_al), restraints=(re_but,))
        ).missing
    )
    assert "length is not given" in str(
        statics_from_spec(
            _spec(chambers=(replace(ch, length=None),), roofs=(rf_ac, rf_al), restraints=(re_but,))
        ).missing
    )
    assert "springing" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,),
                roofs=(replace(rf_ac, springings=(SpringingSpec("l", "left", None),)), rf_al),
                restraints=(re_but,),
            )
        ).missing
    )
    assert "springing" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,),
                roofs=(rf_ac, replace(rf_al, springings=(SpringingSpec("f", "front", None),))),
                restraints=(re_but,),
            )
        ).missing
    )
    assert "different springlines" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,),
                roofs=(
                    rf_ac,
                    replace(rf_al, springings=(SpringingSpec("f", "front", _band(0.9)),)),
                ),
                restraints=(re_but,),
            )
        ).missing
    )
    assert "frame isn't modelled" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(rf_ac, rf_al))).missing
    )
    assert "rise is not given" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_ac, rise=None), rf_al), restraints=(re_but,))
        ).missing
    )
    assert "rise is not given" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(rf_ac, replace(rf_al, rise=None)), restraints=(re_but,))
        ).missing
    )
    assert "exceeds half width" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,), roofs=(replace(rf_ac, rise=_band(2.0)), rf_al), restraints=(re_but,)
            )
        ).missing
    )
    assert "exceeds half length" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,), roofs=(rf_ac, replace(rf_al, rise=_band(2.0))), restraints=(re_but,)
            )
        ).missing
    )
    assert "no lining" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_ac, linings=()), rf_al), restraints=(re_but,))
        ).missing
    )
    assert "no lining" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(rf_ac, replace(rf_al, linings=())), restraints=(re_but,))
        ).missing
    )
    thin_lin = _lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.22),))
    assert "differing shell" in str(
        statics_from_spec(
            _spec(
                chambers=(ch,),
                roofs=(rf_ac, replace(rf_al, linings=(thin_lin,))),
                restraints=(re_but,),
            )
        ).missing
    )


def test_castable_mix_and_material_resolution() -> None:
    """Castable mixes on spec.castables resolve density via castable.py; 'brick' stays refused."""
    from kilndesigner.units import Q_

    # Generic 'brick' in groundhog-basic stays refused honestly
    gb = load_spec(DEFAULT_DESIGN2_DIR / "groundhog-basic.yaml")
    res_gb = statics_from_spec(gb)
    assert res_gb.all_stand is None
    assert "brick" in str(res_gb.missing)

    mix_layer = LayerSpec("castable", None, "home-ifb", _band(0.1143), None, None)
    wall_lin = _lining(
        "sides", ("left", "right"), (_layer("firebrick-medium-duty-smithfield", 0.3),)
    )
    ch = _chamber(width=1.4, length=1.6, walls=(wall_lin,))
    rf = _roof(
        springings=(SpringingSpec("l", "left", _band(0.8)),),
        rise=0.3,
        linings=(_lining("lin", (), (mix_layer,)),),
    )
    re_but = RestraintSpec("b", ("roof",), "buttresses", (), None, ())

    # Recipe-based mix via castable.py ingredients + foam + shrinkage
    recipe_mix = SimpleNamespace(
        id="home-ifb",
        ingredients=[
            SimpleNamespace(ingredient="greenstripe", mass=Q_(20, "lb"), density=None),
            SimpleNamespace(ingredient="secar-71", mass=Q_(10, "lb"), density=Q_(3000, "kg/m**3")),
        ],
        water=Q_(12, "lb"),
        foam=20.0,
        measured=SimpleNamespace(fired_density=None, linear_shrinkage=1.0),
    )
    sp_recipe: KilnSpec = SimpleNamespace(  # type: ignore[assignment]
        **_spec(chambers=(ch,), roofs=(rf,), restraints=(re_but,)).__dict__,
        castables=(recipe_mix,),
    )
    res_recipe = statics_from_spec(sp_recipe)
    assert res_recipe.kind == "cross-section"
    assert res_recipe.stands == {"cold": True, "hot": True}

    # Same mix in a steel frame refuses thermal growth honestly without UnknownEntryError
    sp_frame: KilnSpec = SimpleNamespace(  # type: ignore[assignment]
        **_spec(chambers=(ch,), roofs=(rf,)).__dict__,
        castables={"home-ifb": recipe_mix},
    )
    res_frame = statics_from_spec(sp_frame)
    assert res_frame.all_stand is None
    assert "thermal growth" in str(res_frame.missing)

    # Measured fired_density & Band fired_density & float fired_density
    for mix_obj in (
        SimpleNamespace(id="home-ifb", measured=SimpleNamespace(fired_density=Q_(900, "kg/m**3"))),
        SimpleNamespace(id="home-ifb", fired_density=_band(950.0)),
        SimpleNamespace(id="home-ifb", fired_density=920.0),
    ):
        sp_m: KilnSpec = SimpleNamespace(  # type: ignore[assignment]
            **_spec(chambers=(ch,), roofs=(rf,), restraints=(re_but,)).__dict__,
            castables=(mix_obj,),
        )
        assert statics_from_spec(sp_m).all_stand is True

    # Mix as outer overburden + wall layer
    rf_ob = replace(
        rf,
        linings=(
            _lining(
                "lin",
                (),
                (_layer("firebrick-medium-duty-smithfield", 0.2286), mix_layer),
            ),
        ),
    )
    ch_mix_w = replace(ch, walls=(_lining("sides", ("left", "right"), (mix_layer,)),))
    sp_ob: KilnSpec = SimpleNamespace(  # type: ignore[assignment]
        **_spec(chambers=(ch_mix_w,), roofs=(rf_ob,), restraints=(re_but,)).__dict__,
        castables=(recipe_mix,),
    )
    assert statics_from_spec(sp_ob).all_stand is True

    # Castable mix error paths
    assert "not defined on spec.castables" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(rf,), restraints=(re_but,))).missing
    )
    bad_over_rf = replace(
        rf,
        linings=(
            _lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2286), mix_layer)),
        ),
    )
    assert "not defined on spec.castables" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(bad_over_rf,), restraints=(re_but,))).missing
    )
    rf_std = replace(
        rf, linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2286),)),)
    )
    assert "not defined on spec.castables" in str(
        statics_from_spec(
            _spec(chambers=(ch_mix_w,), roofs=(rf_std,), restraints=(re_but,))
        ).missing
    )
    for bad_mix, expected in (
        (SimpleNamespace(id="home-ifb"), "no recipe"),
        (SimpleNamespace(id="home-ifb", fired_density=0.0), "must be positive"),
        (
            SimpleNamespace(
                id="home-ifb",
                ingredients=[
                    SimpleNamespace(ingredient="unknown-stuff", mass=Q_(10, "lb"), density=None)
                ],
                water=Q_(5, "lb"),
            ),
            "unknown ingredient",
        ),
        (
            SimpleNamespace(
                id="home-ifb",
                ingredients=[
                    SimpleNamespace(ingredient="perlite", mass=Q_(10, "lb"), density=None)
                ],
                water=Q_(5, "lb"),
            ),
            "no particle density",
        ),
        (
            SimpleNamespace(
                id="home-ifb",
                ingredients=[
                    SimpleNamespace(ingredient="greenstripe", mass=Q_(10, "lb"), density=None)
                ],
                water=Q_(5, "lb"),
                foam=100.0,
            ),
            "foam share",
        ),
        (
            SimpleNamespace(
                id="home-ifb",
                ingredients=[
                    SimpleNamespace(ingredient="greenstripe", mass=Q_(10, "lb"), density=None)
                ],
                water=Q_(5, "lb"),
                foam=10.0,
                measured=SimpleNamespace(fired_density=None, linear_shrinkage=100.0),
            ),
            "non-positive fired volume",
        ),
    ):
        sp_bad: KilnSpec = SimpleNamespace(  # type: ignore[assignment]
            **_spec(chambers=(ch,), roofs=(rf,), restraints=(re_but,)).__dict__,
            castables=(bad_mix,),
        )
        assert expected in str(statics_from_spec(sp_bad).missing)
    # Non-mapping/non-sequence castables attribute is safely ignored
    sp_weird: KilnSpec = SimpleNamespace(  # type: ignore[assignment]
        **_spec(chambers=(ch,), roofs=(rf,), restraints=(re_but,)).__dict__,
        castables=42,
    )
    assert "not defined on spec.castables" in str(statics_from_spec(sp_weird).missing)


def test_statics_band_from_spec() -> None:
    """statics_band_from_spec evaluates 'lo', 'point', 'hi' corners cleanly."""
    wall_lin = _lining(
        "sides",
        ("left", "right"),
        (_layer("ifb-k23", 0.1143),),
    )
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_band(1.5),
        width=Band(1.6, 2.0, nominal=1.8),
        diameter=None,
        sides=None,
        x_from=_band(0.0),
        x_centre=None,
        y_centre=_band(0.0),
        z_floor=_band(0.0),
        z_top=_band(1.2),
        stations=(),
        floor_surface="flat",
        floor_thickness=_band(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(),
        rise=Band(0.20, 0.30, nominal=0.25),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(_lining("lin", (), (_layer("ifb-k23", 0.1143),)),),
        crosses=None,
    )
    band_res = statics_band_from_spec(_spec(chambers=(ch,), roofs=(rf,)))
    assert set(band_res) == {"lo", "point", "hi"}
    assert all(r.all_stand is True for r in band_res.values())
    assert (
        band_res["lo"].numbers["least on the frame, cold"]
        != band_res["hi"].numbers["least on the frame, cold"]
    )

    # Unbounded band stays refused across all corners without fabricating numbers
    ch_inf = replace(ch, width=Band(1.0, math.inf))
    band_inf = statics_band_from_spec(_spec(chambers=(ch_inf,), roofs=(rf,)))
    assert all(r.all_stand is None and "unbounded" in str(r.missing) for r in band_inf.values())


def test_must_fail_n1_to_n6_from_spec() -> None:
    """N1–N6 negative cases directly through statics_from_spec."""
    wall_lin = _lining(
        "sides", ("left", "right"), (_layer("firebrick-medium-duty-smithfield", 0.2286),)
    )
    ch = _chamber(width=2.0, walls=(wall_lin,))

    # N1a: thin semicircular arch (t/R = 0.0488 < 0.1075) collapses cold and hot
    rf_thin = _roof(
        profile="semicircle",
        springings=(SpringingSpec("left", "left", _band(0.0)),),
        rise=1.0,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.05),)),),
    )
    res_arch = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_thin,)))
    assert res_arch.stands == {"cold": False, "hot": False}
    assert res_arch.all_stand is False

    # N1b: thin pointed arch (t = 0.02 m on 2.0 m span, 2.0 m rise) collapses cold and hot
    rf_thin_pt = _roof(
        profile="pointed",
        springings=(SpringingSpec("left", "left", _band(0.0)),),
        rise=2.0,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.02),)),),
    )
    res_pt_thin = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_thin_pt,)))
    assert res_pt_thin.stands == {"cold": False, "hot": False}

    # N1c: thin semicircle in a multi-chamber row along the draft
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

    # N2a: thin hemisphere round dome (t/R = 0.02 < 0.0428) collapses cold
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

    # N2b: thin sail dome (0.005 m shell over 2.4 x 2.4 m) collapses cold and hot
    ch_sail_thin = _chamber(
        plan="square",
        width=2.4384,
        length=2.4384,
        walls=(_lining("all", ("all",), (_layer("firebrick-medium-duty-smithfield", 0.4),)),),
    )
    rf_sail_thin = _roof(
        form="dome",
        profile="sail-dome",
        spans=None,
        springings=(SpringingSpec("rim", "all", _band(1.8)),),
        rise=0.9,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.005),)),),
    )
    res_sail_thin = statics_from_spec(_spec(chambers=(ch_sail_thin,), roofs=(rf_sail_thin,)))
    assert res_sail_thin.stands == {"cold": False, "hot": False}

    # N3: unbalanced thrust across a thin shared middle wall in a 2-chamber row overturns cold
    c_heavy = _chamber("c_heavy", width=1.5, length=3.0, walls=(front_wall,))
    c_light = _chamber("c_light", width=1.5, length=1.0, walls=(back_wall,))
    thin_shared = WallSpec(
        "w_thin",
        ("c_heavy", "c_light"),
        "across",
        _band(0.05),
        _lining("w_thin", (), (_layer("ifb-k23", 0.05),)),
    )
    r_heavy = _roof(
        "rh",
        over=("c_heavy",),
        spans="along",
        springings=(SpringingSpec("f", "front", _band(2.0)),),
        rise=0.25,
        linings=(
            _lining(
                "lin",
                (),
                (_layer("ifb-k23", 0.1143), _layer("firebrick-high-duty-jet-dp", 1.0)),
            ),
        ),
    )
    r_light = _roof(
        "rl",
        over=("c_light",),
        spans="along",
        springings=(SpringingSpec("f", "front", _band(2.0)),),
        rise=0.45,
        linings=(_lining("lin", (), (_layer("ifb-k23", 0.1143),)),),
    )
    res_n3 = statics_from_spec(
        _spec(chambers=(c_heavy, c_light), roofs=(r_heavy, r_light), walls=(thin_shared,))
    )
    assert res_n3.stands["cold"] is False

    # N4: excessive overburden load on thin IFB arch triggers hot crushing stand-in
    rf_n4 = _roof(
        springings=(SpringingSpec("left", "left", _band(0.5)),),
        rise=0.12,
        linings=(
            _lining(
                "lin",
                (),
                (_layer("ifb-k23", 0.05), _layer("firebrick-high-duty-jet-dp", 1.5)),
            ),
        ),
    )
    res_n4 = statics_from_spec(
        _spec(
            chambers=(_chamber(width=3.5, walls=(wall_lin,)),),
            roofs=(rf_n4,),
            restraints=(RestraintSpec("b", ("roof",), "buttresses", (), None, ()),),
        )
    )
    assert res_n4.stands["cold"] is True
    assert res_n4.stands["hot"] is None
    assert res_n4.missing == ON_STAND_IN

    # N5: heated arch held by steel frame reports positive ring thermal growth
    ff = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    res_n5 = statics_from_spec(ff)
    assert res_n5.numbers["ring thermal growth, hot"] > 0.0

    # N6: thin crossing vault (1.5 in shell over 7 x 7 ft crossing) collapses cold and hot
    ch_n6 = _chamber("fz", width=2.1336, length=2.1336, z_floor=0.0)
    thin_x = _lining("lin", (), (_layer("kast-o-lite-26-li-plus", 0.0381),))
    rf_n6_ac = _roof(
        "ac",
        over=("fz",),
        spans="across",
        springings=(SpringingSpec("l", "left", _band(0.7)),),
        rise=0.78,
        linings=(thin_x,),
        crosses="al",
    )
    rf_n6_al = _roof(
        "al",
        over=("fz",),
        spans="along",
        springings=(SpringingSpec("f", "front", _band(0.7)),),
        rise=0.86,
        linings=(thin_x,),
    )
    re_n6 = RestraintSpec("b", ("ac", "al"), "buttresses", (), None, ())
    res_n6 = statics_from_spec(
        _spec(chambers=(ch_n6,), roofs=(rf_n6_ac, rf_n6_al), restraints=(re_n6,))
    )
    assert res_n6.stands == {"cold": False, "hot": False}
    assert math.isnan(res_n6.numbers["least peak push on the walls, cold"])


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
            assert res.missing.strip()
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
    expected_pass = {
        "church-skaelskor",
        "fast-fire",
        "fast-fire-anderson",
        "hollyweird",
        "kahler-salt",
        "kato-coal",
        "olsen-crossdraft-36",
        "singh-coal",
    }
    assert set(passed) == expected_pass
    assert len(refused) == 52 - len(expected_pass)
    assert "blakebrough-tasmania" in refused
    assert "flat roof" in refused["blakebrough-tasmania"]
    assert "groundhog-basic" in refused
    assert "brick" in refused["groundhog-basic"]


def _make_profile(
    face: str,
    temps_k: tuple[float, ...],
    thicknesses: tuple[float, ...] = (0.1143,),
) -> FaceThermalProfile:
    t_mean = sum(temps_k) / len(temps_k)
    return FaceThermalProfile(
        face=face,
        t_hot_k=temps_k[0],
        t_cold_k=temps_k[-1],
        t_mean_k=t_mean,
        node_temps_k=temps_k,
        layer_means_k=(t_mean,),
        layer_thicknesses_m=thicknesses,
        peak_time_s=3600.0,
        steps=(Step(name=f"Through-thickness thermal profile ({face})", value=f"{t_mean:.1f} K"),),
    )


def test_statics_from_spec_with_thermal_profiles() -> None:
    """Through-thickness thermal profiles wire into every statics_from_spec kiln path."""
    cool_roof = _make_profile("roof", (1300.0, 900.0, 450.0), (0.04, 0.04, 0.0343))
    cool_wall = _make_profile("wall", (1250.0, 800.0, 400.0))
    above_c16_roof = _make_profile("roof", (1650.0, 1550.0))

    # 1. Across-vault frame-held (fast-fire): profile growth < uniform growth & profile steps logged
    ff = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    ff_unif = statics_from_spec(ff)
    ff_prof = statics_from_spec(ff, profiles={"roof": cool_roof, "wall": cool_wall})
    assert ff_prof.all_stand is True
    assert (
        0.0
        < ff_prof.numbers["ring thermal growth, hot"]
        < ff_unif.numbers["ring thermal growth, hot"]
    )
    assert any("Through-thickness thermal profile (roof)" in s.name for s in ff_prof.steps)
    assert any("Through-thickness thermal profile (wall)" in s.name for s in ff_prof.steps)

    # Unmatched keys fall back cleanly to default behaviour
    ff_unmatched = statics_from_spec(ff, profiles={"floor": cool_roof})
    assert ff_unmatched.numbers["ring thermal growth, hot"] == pytest.approx(
        ff_unif.numbers["ring thermal growth, hot"]
    )

    # Frame-held castable or mix with profile refuses honestly without crashing
    wall_lin = _lining("sides", ("left", "right"), (_layer("ifb-k23", 0.2286),))
    ch = _chamber(width=1.2, length=1.5, walls=(wall_lin,))
    rf_cast = _roof(
        springings=(SpringingSpec("l", "left", _band(0.6)),),
        rise=0.25,
        linings=(_lining("lin", (), (_layer("kast-o-lite-30-li-plus", 0.1143),)),),
    )
    res_cast_prof = statics_from_spec(
        _spec(chambers=(ch,), roofs=(rf_cast,)), profiles={"roof": cool_roof}
    )
    assert res_cast_prof.all_stand is None
    assert "reversible thermal expansion" in str(res_cast_prof.missing)

    mix_layer = LayerSpec("castable", None, "home-ifb", _band(0.1143), None, None)
    rf_mix = _roof(
        springings=(SpringingSpec("l", "left", _band(0.6)),),
        rise=0.25,
        linings=(_lining("lin", (), (mix_layer,)),),
    )
    sp_mix: KilnSpec = SimpleNamespace(  # type: ignore[assignment]
        **_spec(chambers=(ch,), roofs=(rf_mix,)).__dict__,
        castables=(SimpleNamespace(id="home-ifb", fired_density=900.0),),
    )
    res_mix_prof = statics_from_spec(sp_mix, profiles={"roof": cool_roof})
    assert res_mix_prof.all_stand is None
    assert "thermal growth" in str(res_mix_prof.missing)

    # Mix wall under buttressed brick arch with wall profile skips unmapped mix crushing cleanly
    sp_mix_wall: KilnSpec = SimpleNamespace(  # type: ignore[assignment]
        **_spec(
            chambers=(replace(ch, walls=(_lining("sides", ("left", "right"), (mix_layer,)),)),),
            roofs=(
                _roof(
                    springings=(SpringingSpec("l", "left", _band(0.6)),),
                    rise=0.25,
                    linings=(_lining("lin", (), (_layer("ifb-k23", 0.1143),)),),
                ),
            ),
            restraints=(RestraintSpec("b", ("roof",), "buttresses", (), None, ()),),
        ).__dict__,
        castables=(SimpleNamespace(id="home-ifb", fired_density=900.0),),
    )
    assert statics_from_spec(sp_mix_wall, profiles={"wall": cool_wall}).all_stand is True

    # Over-C16 wall profile drops C16 stand-in on open-top tall IFB wall honestly
    tall_ch = _chamber(
        plan="circle",
        width=None,
        length=None,
        diameter=1.5,
        z_top=20.0,
        walls=(_lining("wall", ("wall",), (_layer("ifb-jm28", 0.2286),)),),
    )
    rf_open = _roof(name="top", form="open", profile=None, spans=None, rise=None)
    res_open_cool = statics_from_spec(
        _spec(chambers=(tall_ch,), roofs=(rf_open,)), profiles={"wall": cool_wall}
    )
    assert res_open_cool.stands == {"cold": True, "hot": None}
    res_open_hot = statics_from_spec(
        _spec(chambers=(tall_ch,), roofs=(rf_open,)), profiles={"wall": above_c16_roof}
    )
    assert res_open_hot.stands == {"cold": True, "hot": True}

    # 2. Catenary arch with profile
    cat = load_spec(DEFAULT_DESIGN2_DIR / "example-catenary-gas-kiln.yaml")
    res_cat = statics_from_spec(cat, profiles={"roof": cool_roof})
    assert res_cat.all_stand is True
    assert any("Through-thickness thermal profile (roof)" in s.name for s in res_cat.steps)

    # 3. Round dome with and without walls
    ch_d = _chamber(plan="circle", width=None, length=None, diameter=1.6, z_floor=0.0)
    rf_d = _roof(
        form="dome",
        profile="dome-on-round-plan",
        spans=None,
        springings=(SpringingSpec("rim", "wall", _band(0.0)),),
        rise=0.6,
        linings=(_lining("lin", (), (_layer("ifb-k23", 0.1143),)),),
    )
    res_d0 = statics_from_spec(_spec(chambers=(ch_d,), roofs=(rf_d,)), profiles={"roof": cool_roof})
    assert res_d0.all_stand is True
    ch_dw = replace(ch_d, walls=(_lining("wall", ("wall",), (_layer("ifb-k23", 0.2286),)),))
    rf_dw = replace(rf_d, springings=(SpringingSpec("rim", "wall", _band(0.8)),))
    res_dw = statics_from_spec(
        _spec(chambers=(ch_dw,), roofs=(rf_dw,)), profiles={"roof": cool_roof, "wall": cool_wall}
    )
    assert res_dw.all_stand is True
    assert any("Through-thickness thermal profile (wall)" in s.name for s in res_dw.steps)

    # 4. Sail dome with profile
    ch_sail = _chamber(
        plan="square",
        width=1.4,
        length=1.4,
        walls=(_lining("all", ("all",), (_layer("firebrick-medium-duty-smithfield", 0.3),)),),
    )
    rf_sail = _roof(
        form="dome",
        profile="sail-dome",
        spans=None,
        springings=(SpringingSpec("rim", "all", _band(1.0)),),
        rise=0.45,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.1143),)),),
    )
    res_sail = statics_from_spec(
        _spec(chambers=(ch_sail,), roofs=(rf_sail,)),
        profiles={"roof": cool_roof, "wall": cool_wall},
    )
    assert res_sail.all_stand is True
    assert any("Through-thickness thermal profile (roof)" in s.name for s in res_sail.steps)

    # Composite multi-material wall under sail dome with hot profile -> conservative crushing limit
    ch_sail_multi = replace(
        ch_sail,
        walls=(
            _lining(
                "all",
                ("all",),
                (
                    _layer("firebrick-medium-duty-smithfield", 0.2),
                    _layer("ifb-k23", 0.1),
                    _layer("kaowool-blanket-8pcf", 0.0254),
                ),
            ),
        ),
    )
    res_sail_multi = statics_from_spec(
        _spec(chambers=(ch_sail_multi,), roofs=(rf_sail,)),
        profiles={"roof": cool_roof, "wall": cool_wall},
    )
    assert res_sail_multi.stands == {"cold": True, "hot": True}
    assert res_sail_multi.all_stand is True
    step_names = {s.name for s in res_sail_multi.steps}
    assert "Through-thickness thermal profile (wall)" in step_names
    assert "Through-thickness crushing limit (ifb-k23)" in step_names
    assert "Through-thickness crushing limit (firebrick-medium-duty-smithfield)" in step_names
    assert "Through-thickness crushing limit (kaowool-blanket-8pcf)" in step_names

    # Composite wall conservative crushing limit (IFB governs over dense firebrick -> ON_STAND_IN)
    ch_sail_si = _chamber(
        plan="square",
        width=4.8,
        length=4.8,
        walls=(
            _lining(
                "all",
                ("all",),
                (_layer("firebrick-medium-duty-smithfield", 0.6), _layer("ifb-k23", 0.3)),
            ),
        ),
    )
    rf_sail_si = _roof(
        form="dome",
        profile="sail-dome",
        spans=None,
        springings=(SpringingSpec("rim", "all", _band(0.9)),),
        rise=0.3,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2286),)),),
    )
    res_sail_si = statics_from_spec(
        _spec(chambers=(ch_sail_si,), roofs=(rf_sail_si,)),
        profiles={"roof": cool_roof, "wall": cool_wall},
    )
    assert res_sail_si.stands["cold"] is True
    assert res_sail_si.stands["hot"] is None
    assert res_sail_si.missing == ON_STAND_IN

    # 5. Single along-draft arch & multi-chamber row & mixed across/along
    ch_al = _chamber(
        width=1.2,
        length=1.0,
        walls=(_lining("ends", ("front", "back"), (_layer("ifb-k23", 0.2286),)),),
    )
    rf_al = _roof(
        name="along",
        spans="along",
        springings=(SpringingSpec("f", "front", _band(0.6)),),
        rise=0.22,
        linings=(_lining("lin", (), (_layer("ifb-k23", 0.1143),)),),
    )
    res_al_unif = statics_from_spec(_spec(chambers=(ch_al,), roofs=(rf_al,)))
    res_al_prof = statics_from_spec(
        _spec(chambers=(ch_al,), roofs=(rf_al,)),
        profiles={"along": cool_roof, "front": cool_wall, "back": cool_wall},
    )
    assert res_al_prof.all_stand is True
    assert (
        0.0
        < res_al_prof.numbers["ring thermal growth, hot"]
        < res_al_unif.numbers["ring thermal growth, hot"]
    )

    front_w = _lining("front", ("front",), (_layer("firebrick-medium-duty-smithfield", 0.3),))
    back_w = _lining("back", ("back",), (_layer("firebrick-medium-duty-smithfield", 0.3),))
    c1 = _chamber("c1", width=1.4, length=1.2, walls=(front_w,))
    c2 = _chamber("c2", width=1.4, length=1.2, walls=(back_w,))
    shared = WallSpec(
        "w12",
        ("c1", "c2"),
        "across",
        _band(0.3),
        _lining("w12", (), (_layer("firebrick-medium-duty-smithfield", 0.3),)),
    )
    r1 = replace(rf_al, name="r1", over=("c1",))
    r2 = replace(rf_al, name="r2", over=("c2",))
    r1_prof = _make_profile("r1", (1300.0, 900.0, 450.0))
    res_row = statics_from_spec(
        _spec(chambers=(c1, c2), roofs=(r1, r2), walls=(shared,)),
        profiles={"r1": r1_prof, "r2": cool_roof, "front": cool_wall, "back": cool_wall},
    )
    assert res_row.all_stand is True
    assert any("Through-thickness thermal profile (r1)" in s.name for s in res_row.steps)

    # 6. Crossing vault with profile
    ch_x = _chamber("fz", width=1.8, length=1.8, z_floor=0.0)
    x_lin = _lining("lin", (), (_layer("ifb-k23", 0.2286),))
    rf_x_ac = _roof(
        "ac",
        over=("fz",),
        spans="across",
        springings=(SpringingSpec("l", "left", _band(0.6)),),
        rise=0.5,
        linings=(x_lin,),
        crosses="al",
    )
    rf_x_al = _roof(
        "al",
        over=("fz",),
        spans="along",
        springings=(SpringingSpec("f", "front", _band(0.6)),),
        rise=0.5,
        linings=(x_lin,),
    )
    re_x = RestraintSpec("b", ("ac", "al"), "buttresses", (), None, ())
    res_x = statics_from_spec(
        _spec(chambers=(ch_x,), roofs=(rf_x_ac, rf_x_al), restraints=(re_x,)),
        profiles={"roof": cool_roof},
    )
    assert res_x.all_stand is True
    assert any("Through-thickness thermal profile (roof)" in s.name for s in res_x.steps)


def test_vault_span_direction_inference_and_la_borne() -> None:
    """Vault span direction is inferred from left/right or front/back springings or stations."""
    lr_wall = _lining("sides", ("left", "right"), (_layer("ifb-k23", 0.2286),))
    fb_wall = _lining("ends", ("front", "back"), (_layer("ifb-k23", 0.2286),))
    roof_lin = _lining("lin", (), (_layer("ifb-k23", 0.1143),))
    ch = _chamber(width=1.4, length=1.6, walls=(lr_wall, fb_wall))

    # Infer "across" from SpringingSpec.name == left/right and from .face == left/right
    rf_lr_name = _roof(
        spans=None,
        springings=(
            SpringingSpec("left", None, _band(0.8)),
            SpringingSpec("right", None, _band(0.8)),
        ),
        rise=0.3,
        linings=(roof_lin,),
    )
    res_lr = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_lr_name,)))
    assert res_lr.kind == "cross-section"
    assert res_lr.all_stand is True

    rf_lr_face = replace(
        rf_lr_name,
        springings=(
            SpringingSpec("side-1", "left", _band(0.8)),
            SpringingSpec("side-2", "right", _band(0.8)),
        ),
    )
    res_lr_face = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_lr_face,)))
    assert res_lr_face.kind == "cross-section"
    assert res_lr_face.all_stand is True

    # Infer "along" from SpringingSpec front/back
    rf_fb = replace(
        rf_lr_name,
        springings=(
            SpringingSpec("front", "front", _band(0.8)),
            SpringingSpec("back", "back", _band(0.8)),
        ),
    )
    res_fb = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_fb,)))
    assert res_fb.kind == "arches along the draft"
    assert res_fb.all_stand is True

    # Infer "across" from RoofSpec.stations along x with left/right springings
    sts = (
        RoofStationSpec(
            "s1",
            _band(0.0),
            None,
            (SpringingSpec("left", None, _band(0.8)), SpringingSpec("right", None, _band(0.8))),
            _band(0.3),
            None,
            _band(1.2),
            None,
            None,
        ),
        RoofStationSpec(
            "s2",
            _band(1.5),
            None,
            (SpringingSpec("left", None, _band(0.9)), SpringingSpec("right", None, _band(0.9))),
            _band(0.3),
            None,
            _band(1.4),
            None,
            None,
        ),
    )
    rf_sts = _roof(spans=None, springings=(), rise=None, stations=sts, linings=(roof_lin,))
    res_sts = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_sts,)))
    assert res_sts.kind == "cross-section"
    assert res_sts.all_stand is True

    # Ambiguous or incomplete cues stay honestly refused
    rf_both = replace(
        rf_lr_name,
        springings=(
            SpringingSpec("left", None, _band(0.8)),
            SpringingSpec("right", None, _band(0.8)),
            SpringingSpec("front", None, _band(0.8)),
            SpringingSpec("back", None, _band(0.8)),
        ),
    )
    assert "span direction" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(rf_both,))).missing
    )

    rf_side_ab = replace(
        rf_lr_name,
        springings=(
            SpringingSpec("side-a", None, _band(0.8)),
            SpringingSpec("side-b", None, _band(0.8)),
        ),
    )
    assert "span direction" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(rf_side_ab,))).missing
    )

    rf_st_nox = replace(rf_sts, stations=(replace(sts[0], x=None), sts[1]))
    assert "span direction" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(rf_st_nox,))).missing
    )

    rf_bad_span = replace(rf_lr_name, spans="diagonal")
    assert "span direction" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(rf_bad_span,))).missing
    )

    # Real design2 reference kilns: la-borne infers across (refuses on 'bricks' without
    # material_map); olsen-three-chamber and updraft-test-2 keep ambiguous span refusal
    lb = load_spec(DEFAULT_DESIGN2_DIR / "la-borne.yaml")
    lb_default = statics_from_spec(lb)
    assert lb_default.all_stand is None
    assert "bricks" in str(lb_default.missing)
    assert "span direction" not in str(lb_default.missing)

    lb_mapped = statics_from_spec(
        lb,
        material_map={
            "bricks": "firebrick-medium-duty-smithfield",
            "chamber.sides.0": "firebrick-medium-duty-smithfield",
        },
    )
    assert lb_mapped.kind == "cross-section"
    assert lb_mapped.stands == {"cold": True, "hot": True}
    assert lb_mapped.missing is None
    assert "least on the frame at mid, hot" in lb_mapped.numbers

    for kid in ("olsen-three-chamber", "updraft-test-2"):
        r = statics_from_spec(load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml"))
        assert "span direction" in str(r.missing)


def test_uneven_springing_circular_arches_and_bowen_mountain() -> None:
    """Uneven-springing circular arches match symmetric limit < 1e-9 and solve bowen-mountain."""
    from kilndesigner.v2.statics.from_spec import (
        _build_across_section,  # pyright: ignore[reportPrivateUsage]
        _build_uneven_circular_section,  # pyright: ignore[reportPrivateUsage]
        _RoofLining,  # pyright: ignore[reportPrivateUsage]
        _solve_arch_section,  # pyright: ignore[reportPrivateUsage]
        _WallLining,  # pyright: ignore[reportPrivateUsage]
    )

    # 1. Exact symmetric-limit equivalence (< 1e-9) for frame, buttress, and ground-sprung
    lin_data = _RoofLining("ifb-k23", 0.1143, 500.0, (), ())
    wl_data = _WallLining(0.2286, 500.0, ("ifb-k23",), ())
    for held, h in (("frame", 0.8), ("buttress", 0.8), ("none", 0.0)):
        sec_sym, err_sym = _build_across_section(
            1.6, 0.3, h, "circular-segment", lin_data, None if h == 0 else wl_data, held
        )
        sec_unv, u_crown, err_unv = _build_uneven_circular_section(
            1.6,
            h,
            h,
            h + 0.3,
            "circular-segment",
            lin_data,
            None if h == 0 else wl_data,
            None if h == 0 else wl_data,
            held,
        )
        assert err_sym is None
        assert err_unv is None
        assert sec_sym is not None
        assert sec_unv is not None
        assert abs(u_crown or 0.0) < 1e-12
        sup = "support" if held == "none" else held
        for st in STATES:
            ok1, l1, m1, si1 = _solve_arch_section(sec_sym, sup, None, None, st)
            ok2, l2, m2, si2 = _solve_arch_section(sec_unv, sup, None, None, st)
            assert ok1 is ok2
            assert si1 is si2
            assert abs(l1 - l2) < 1e-9
            if math.isfinite(m1) or math.isfinite(m2):
                assert abs(m1 - m2) < 1e-9

    # Direct builder refusal for non-circular profile with uneven springings
    _, _, bad_prof_err = _build_uneven_circular_section(
        1.6, 0.6, 0.8, 1.1, "pointed", lin_data, wl_data, wl_data, "frame"
    )
    assert "not modelled" in str(bad_prof_err)

    # 2. Real bowen-mountain reference kiln (default refuses on material; mapped passes cold & hot)
    bm = load_spec(DEFAULT_DESIGN2_DIR / "bowen-mountain.yaml")
    bm_default = statics_from_spec(bm)
    assert bm_default.kind == "arches along the draft"
    assert bm_default.all_stand is None
    assert "dense firebrick, low and medium duty" in str(bm_default.missing)

    bm_mapped = statics_from_spec(
        bm,
        material_map={"dense firebrick, low and medium duty": "firebrick-medium-duty-smithfield"},
    )
    assert bm_mapped.kind == "arches along the draft"
    assert bm_mapped.stands == {"cold": True, "hot": True}
    assert bm_mapped.missing is None
    assert bm_mapped.numbers["least on the buttress, hot"] > 0.0
    assert (
        bm_mapped.numbers["most on the buttress, hot"]
        > bm_mapped.numbers["least on the buttress, hot"]
    )

    # 3. Synthetic uneven across-draft arch (left=0.6, right=0.8, z_crown=1.2) on frame & buttress
    wall_lr = _lining(
        "sides", ("left", "right"), (_layer("firebrick-medium-duty-smithfield", 0.25),)
    )
    ch = _chamber(width=1.6, length=1.8, z_floor=0.0, walls=(wall_lr,))
    rf_unv = _roof(
        profile="circular-segment",
        spans="across",
        springings=(
            SpringingSpec("left", "left", _band(0.6)),
            SpringingSpec("right", "right", _band(0.8)),
        ),
        rise=None,
        z_crown=1.2,
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.1143),)),),
    )
    res_frm = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_unv,)))
    assert res_frm.kind == "cross-section"
    assert res_frm.all_stand is True
    assert res_frm.numbers["ring thermal growth, hot"] > 0.0

    re_but = RestraintSpec("b", ("roof",), "buttresses", (), None, ())
    res_but = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_unv,), restraints=(re_but,)))
    assert res_but.all_stand is True

    # Uneven across arch with rise + rise_from, one ground-sprung end (h_left=0), thin wall
    # skewback, distinct left/right walls with thermal profiles, RoofSpec/ChamberSpec stations
    rf_rise_from = replace(rf_unv, z_crown=None, rise=_band(0.4), rise_from="right")
    assert statics_from_spec(_spec(chambers=(ch,), roofs=(rf_rise_from,))).all_stand is True

    rf_one_ground = replace(
        rf_unv,
        springings=(
            SpringingSpec("left", "left", _band(0.0)),
            SpringingSpec("right", "right", _band(0.4)),
        ),
        z_crown=_band(0.75),
    )
    res_one_g = statics_from_spec(_spec(chambers=(ch,), roofs=(rf_one_ground,)))
    assert res_one_g.all_stand is True

    # Thin wall (t_wall < T * sin(psi)) + R == r_min exact equator springing (s_min == span)
    thin_w = _lining(
        "sides", ("left", "right"), (_layer("firebrick-medium-duty-smithfield", 0.05),)
    )
    rf_thin_w = replace(
        rf_unv,
        springings=(
            SpringingSpec("l", "left", _band(0.5)),
            SpringingSpec("r", "right", _band(0.7)),
        ),
        z_crown=_band(1.0),
        linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.2),)),),
    )
    assert (
        statics_from_spec(
            _spec(
                chambers=(replace(ch, walls=(thin_w,)),), roofs=(rf_thin_w,), restraints=(re_but,)
            )
        ).all_stand
        is not None
    )

    # Exact s_min == span case: a = 0.6, b = 0.3 -> s_min = 0.6 + sqrt(0.3 * 0.9)
    a_ex, b_ex = 0.6, 0.3
    s_exact = a_ex + math.sqrt(b_ex * (2.0 * a_ex - b_ex))
    rf_rmin = replace(
        rf_unv,
        springings=(
            SpringingSpec("left", "left", _band(0.4)),
            SpringingSpec("right", "right", _band(0.7)),
        ),
        z_crown=_band(1.0),
    )
    assert (
        statics_from_spec(
            _spec(
                chambers=(replace(ch, width=_band(s_exact)),),
                roofs=(rf_rmin,),
                restraints=(re_but,),
            )
        ).all_stand
        is True
    )

    # Distinct left & right walls with thermal profiles
    w_l = _lining("w_left", ("left",), (_layer("firebrick-medium-duty-smithfield", 0.30),))
    w_r = _lining("w_right", ("right",), (_layer("ifb-k23", 0.25),))
    prof_l = _make_profile("left", (1200.0, 700.0))
    res_lr_profs = statics_from_spec(
        _spec(chambers=(replace(ch, walls=(w_l, w_r)),), roofs=(rf_unv,), restraints=(re_but,)),
        profiles={"left": prof_l},
    )
    assert res_lr_profs.all_stand is True

    # Uneven RoofSpec.stations + ChamberSpec.stations
    sts_unv = (
        RoofStationSpec(
            "st1",
            _band(0.0),
            None,
            (SpringingSpec("l", "left", _band(0.6)), SpringingSpec("r", "right", _band(0.8))),
            None,
            _band(1.2),
            _band(1.5),
            None,
            None,
        ),
    )
    assert (
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_unv, stations=sts_unv),))
        ).all_stand
        is True
    )
    ch_psts = replace(
        ch,
        stations=(
            PlanStationSpec("p1", _band(0.0), _band(1.4)),
            PlanStationSpec("p2", _band(1.0), _band(1.8)),
        ),
    )
    assert statics_from_spec(_spec(chambers=(ch_psts,), roofs=(rf_unv,))).all_stand is True

    # y_crown / x_crown interactions (matching passes, mismatched or unbounded refuses)
    ch_xc = replace(ch, x_from=None, x_centre=_band(0.8))
    rf_along_xc = replace(
        rf_unv,
        spans="along",
        springings=(
            SpringingSpec("f", "front", _band(0.6)),
            SpringingSpec("b", "back", _band(0.8)),
        ),
        x_crown=_band(0.8),
    )
    fb_w = _lining("fb", ("front", "back"), (_layer("firebrick-medium-duty-smithfield", 0.3),))
    assert "does not match circular arc" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(ch_xc, length=_band(1.6), walls=(fb_w,)),), roofs=(rf_along_xc,)
            )
        ).missing
    )
    # Matching x_crown on uneven along-arch succeeds; x_from=None & x_centre=None skips check
    _, u_bm, _ = _build_uneven_circular_section(
        1.524, 0.4064, 0.4572, 0.9144, None, lin_data, wl_data, wl_data, "buttress"
    )
    assert u_bm is not None
    bm_xc_ok = replace(bm, roofs=(replace(bm.roofs[0], x_crown=_band(1.524 / 2.0 + u_bm)),))
    assert (
        statics_from_spec(
            bm_xc_ok,
            material_map={
                "dense firebrick, low and medium duty": "firebrick-medium-duty-smithfield"
            },
        ).all_stand
        is True
    )
    ch_nomid = replace(ch, x_from=None, x_centre=None, length=_band(1.6), walls=(fb_w,))
    assert statics_from_spec(_spec(chambers=(ch_nomid,), roofs=(rf_along_xc,))).all_stand is True

    assert "does not match circular arc" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_unv, y_crown=_band(0.3)),))
        ).missing
    )
    assert "unbounded" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_unv, y_crown=Band(0.0, math.inf)),))
        ).missing
    )
    rf_sym_yc = replace(
        _roof(
            springings=(SpringingSpec("left", "left", _band(0.8)),),
            rise=0.3,
            linings=(_lining("lin", (), (_layer("firebrick-medium-duty-smithfield", 0.1143),)),),
        ),
        y_crown=_band(0.25),
    )
    assert "does not match circular arc" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(rf_sym_yc,))).missing
    )

    # Honest refusals for uneven arches
    assert "not above both springings" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_unv, z_crown=_band(0.8)),))
        ).missing
    )
    assert "crown level is not given" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(replace(rf_unv, z_crown=None),))).missing
    )
    assert "crown level" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_unv, z_crown=Band(1.0, math.inf)),))
        ).missing
    )
    assert "rise" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_rise_from, rise=Band(0.1, math.inf)),))
        ).missing
    )
    assert "exceeds span" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_unv, z_crown=_band(3.0)),))
        ).missing
    )
    assert "with uneven springings is not modelled" in str(
        statics_from_spec(
            _spec(chambers=(ch,), roofs=(replace(rf_unv, profile="pointed"),))
        ).missing
    )
    assert "with uneven springings is not modelled" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(ch, walls=(fb_w,)),),
                roofs=(replace(rf_along_xc, profile="pointed"),),
            )
        ).missing
    )
    assert "not above both springings" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(ch, walls=(fb_w,)),),
                roofs=(replace(rf_along_xc, z_crown=_band(0.7)),),
            )
        ).missing
    )
    assert "below chamber" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(ch, z_floor=_band(0.7)),),
                roofs=(rf_unv,),
            )
        ).missing
    )
    assert "no wall lining" in str(
        statics_from_spec(_spec(chambers=(replace(ch, walls=(w_l,)),), roofs=(rf_unv,))).missing
    )
    # Uneven single-along arch with missing back wall lining
    assert "no wall lining" in str(
        statics_from_spec(
            _spec(
                chambers=(
                    replace(
                        ch,
                        walls=(
                            _lining(
                                "f", ("front",), (_layer("firebrick-medium-duty-smithfield", 0.3),)
                            ),
                        ),
                    ),
                ),
                roofs=(
                    replace(
                        rf_unv,
                        spans="along",
                        springings=(
                            SpringingSpec("f", "front", _band(0.6)),
                            SpringingSpec("b", "back", _band(0.8)),
                        ),
                    ),
                ),
            )
        ).missing
    )
    # Multi-chamber row with uneven springings stays refused honestly
    c1 = _chamber("c1", width=1.4, length=1.2, walls=(fb_w,))
    c2 = _chamber("c2", width=1.4, length=1.2, walls=(fb_w,))
    r1 = replace(rf_along_xc, name="r1", over=("c1",), x_crown=None)
    r2 = replace(rf_along_xc, name="r2", over=("c2",), x_crown=None)
    assert "uneven springings" in str(
        statics_from_spec(_spec(chambers=(c1, c2), roofs=(r1, r2))).missing
    )
    # Single-chamber along-draft refusals (unknown chamber, profile, length, floor, height, rise)
    assert "unknown chamber" in str(
        statics_from_spec(_spec(chambers=(ch,), roofs=(replace(r1, over=("nope",)),))).missing
    )
    assert "not modelled along" in str(
        statics_from_spec(_spec(chambers=(c1,), roofs=(replace(r1, profile="parabolic"),))).missing
    )
    assert "length is not given" in str(
        statics_from_spec(_spec(chambers=(replace(c1, length=None),), roofs=(r1,))).missing
    )
    assert "floor level" in str(
        statics_from_spec(_spec(chambers=(replace(c1, z_floor=None),), roofs=(r1,))).missing
    )
    rf_sym_al = replace(r1, springings=(), rise=_band(0.3), z_crown=None)
    assert "wall height" in str(
        statics_from_spec(_spec(chambers=(replace(c1, z_top=None),), roofs=(rf_sym_al,))).missing
    )
    assert "rise is not given" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(c1, z_top=_band(0.8)),),
                roofs=(replace(rf_sym_al, rise=None),),
            )
        ).missing
    )
    assert "exceeds half" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(c1, z_top=_band(0.8)),),
                roofs=(replace(rf_sym_al, rise=_band(1.0)),),
            )
        ).missing
    )
    assert "no lining" in str(
        statics_from_spec(
            _spec(
                chambers=(replace(c1, z_top=_band(0.8)),),
                roofs=(replace(rf_sym_al, linings=()),),
            )
        ).missing
    )
    # Uneven PlanStationSpec error path
    assert "plan station 'p1'" in str(
        statics_from_spec(
            _spec(
                chambers=(
                    replace(
                        ch,
                        stations=(
                            PlanStationSpec("p1", _band(0.0), _band(0.0)),
                            PlanStationSpec("p2", _band(1.0), _band(1.2)),
                        ),
                    ),
                ),
                roofs=(rf_unv,),
            )
        ).missing
    )
    # Unnamed small tolerance (< 1e-3) stays symmetric
    rf_tol = replace(
        rf_unv,
        springings=(
            SpringingSpec("side-a", None, _band(0.8)),
            SpringingSpec("side-b", None, _band(0.8004)),
        ),
        rise=_band(0.3),
        z_crown=None,
    )
    assert statics_from_spec(_spec(chambers=(ch,), roofs=(rf_tol,))).all_stand is True


def test_material_map_opt_in_and_strict_default() -> None:
    """Opt-in material_map resolves unmapped layers cleanly and validates library IDs."""
    from kilndesigner.v2.statics.from_spec import (
        _material_id,  # pyright: ignore[reportPrivateUsage]
    )

    unmapped_roof = _lining(
        "lining",
        (),
        (LayerSpec("  Dense Firebrick  ", None, None, _band(0.1143), None, None),),
    )
    unmapped_wall = _lining(
        "sides",
        ("left", "right"),
        (LayerSpec("", None, None, _band(0.2286), None, None),),
    )
    ch = _chamber(width=1.4, length=1.6, z_floor=0.0, walls=(unmapped_wall,))
    rf = _roof(
        springings=(SpringingSpec("left", "left", _band(0.8)),),
        rise=0.3,
        linings=(unmapped_roof,),
    )
    sp = _spec(chambers=(ch,), roofs=(rf,))

    # Strict default (material_map=None): refuses honestly without guessing
    res_default = statics_from_spec(sp)
    assert res_default.all_stand is None
    assert "Dense Firebrick" in str(res_default.missing)

    # Exact + normalized description & "<part>.<lining>.<idx>" path matching
    res_mapped = statics_from_spec(
        sp,
        material_map={
            "dense firebrick": "firebrick-medium-duty-smithfield",
            "CHAMBER.SIDES.0": "firebrick-medium-duty-smithfield",
        },
    )
    assert res_mapped.all_stand is True

    # Path key overrides generic description key; explicit layer.library is never overridden
    res_override = statics_from_spec(
        sp,
        material_map={
            "dense firebrick": "ifb-k23",
            "roof.lining.0": "firebrick-medium-duty-smithfield",
            "chamber.sides.0": "firebrick-medium-duty-smithfield",
        },
    )
    assert res_override.all_stand is True
    assert "firebrick-medium-duty-smithfield" in res_override.steps[0].value

    explicit_lib = LayerSpec("anything", "ifb-k23", None, _band(0.1143), None, None)
    assert _material_id(explicit_lib, {"anything": "bogus"}) == "ifb-k23"
    bad_lib = LayerSpec("anything", "not-in-library", None, _band(0.1143), None, None)
    assert _material_id(bad_lib, {"anything": "ifb-k23"}) is None
    empty_desc = LayerSpec("", None, None, _band(0.1143), None, None)
    assert _material_id(empty_desc, {"other": "ifb-k23"}) is None

    # Invalid mapped ID returns honest refusal on acting/primary and outer layers
    res_bad_act = statics_from_spec(
        sp,
        material_map={"dense firebrick": "nonexistent-brick", "chamber.sides.0": "ifb-k23"},
    )
    assert res_bad_act.all_stand is None
    assert "not a known library material" in str(res_bad_act.missing)

    rf_bad_outer = replace(
        rf,
        linings=(
            _lining(
                "lining",
                (),
                (
                    _layer("ifb-k23", 0.1143),
                    LayerSpec("outer mystery", None, None, _band(0.05), None, None),
                ),
            ),
        ),
    )
    ch_ok_w = replace(
        ch,
        walls=(_lining("sides", ("left", "right"), (_layer("ifb-k23", 0.2286),)),),
    )
    res_bad_outer = statics_from_spec(
        _spec(chambers=(ch_ok_w,), roofs=(rf_bad_outer,)),
        material_map={"outer mystery": "nonexistent-outer"},
    )
    assert res_bad_outer.all_stand is None
    assert "not a known library material" in str(res_bad_outer.missing)

    ch_bad_outer_w = replace(
        ch,
        walls=(
            _lining(
                "sides",
                ("left", "right"),
                (
                    _layer("ifb-k23", 0.2286),
                    LayerSpec("outer mystery", None, None, _band(0.05), None, None),
                ),
            ),
        ),
    )
    res_bad_wall_outer = statics_from_spec(
        _spec(
            chambers=(ch_bad_outer_w,),
            roofs=(replace(rf, linings=(_lining("l", (), (_layer("ifb-k23", 0.1143),)),)),),
        ),
        material_map={"outer mystery": "nonexistent-wall-outer"},
    )
    assert res_bad_wall_outer.all_stand is None
    assert "not a known library material" in str(res_bad_wall_outer.missing)

    # statics_band_from_spec forwards material_map to lo, point, hi corners
    ch_band = replace(ch, width=Band(1.3, 1.5, nominal=1.4))
    band_mapped = statics_band_from_spec(
        _spec(chambers=(ch_band,), roofs=(rf,)),
        material_map={
            "dense firebrick": "ifb-k23",
            "chamber.sides.0": "ifb-k23",
        },
    )
    assert set(band_mapped) == {"lo", "point", "hi"}
    assert all(r.all_stand is True for r in band_mapped.values())

    # Also verify material_map on multi-chamber row shared WallSpec
    fb_unmapped = _lining(
        "fb", ("front", "back"), (LayerSpec("old brick", None, None, _band(0.3), None, None),)
    )
    c1 = _chamber("c1", width=1.4, length=1.2, walls=(fb_unmapped,))
    c2 = _chamber("c2", width=1.4, length=1.2, walls=(fb_unmapped,))
    shared = WallSpec(
        "w12",
        ("c1", "c2"),
        "across",
        _band(0.3),
        _lining("shared", (), (LayerSpec("old brick", None, None, _band(0.3), None, None),)),
    )
    r_al = _roof(
        "r1",
        over=("c1",),
        spans="along",
        springings=(SpringingSpec("f", "front", _band(0.6)),),
        rise=0.3,
        linings=(unmapped_roof,),
    )
    res_row_map = statics_from_spec(
        _spec(
            chambers=(c1, c2), roofs=(r_al, replace(r_al, name="r2", over=("c2",))), walls=(shared,)
        ),
        material_map={
            "dense firebrick": "firebrick-medium-duty-smithfield",
            "old brick": "firebrick-medium-duty-smithfield",
        },
    )
    assert res_row_map.all_stand is True
