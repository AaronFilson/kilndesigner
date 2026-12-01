"""Tests for V2 setting bands (`v2/heat/setting.py`), shared errors, `v2/sources.py`, and
reference fuel bands in `v2/heat/gas.py`."""

from __future__ import annotations

import ast
import math
from dataclasses import replace
from pathlib import Path

import fuel as test_fuel
import pytest

from kilndesigner import v2
from kilndesigner.v2.errors import NotModelledError, OutOfRangeError
from kilndesigner.v2.heat import chamber as ch_mod
from kilndesigner.v2.heat import draft as dr_mod
from kilndesigner.v2.heat import from_spec as fs_mod
from kilndesigner.v2.heat import gas
from kilndesigner.v2.heat import kiln as hk_mod
from kilndesigner.v2.heat import setting as st
from kilndesigner.v2.heat import sources as heat_sources
from kilndesigner.v2.sources import Sourced, hydraulic
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    ChamberSpec,
    FiringSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OutlineSegmentSpec,
    RoofSpec,
    RoofStationSpec,
    SettingSpec,
    SpringingSpec,
    load_spec,
)
from kilndesigner.v2.statics import section as sec_mod
from kilndesigner.v2.statics import sources as statics_sources

SETTING_PATH = (
    Path(__file__).resolve().parents[2] / "src" / "kilndesigner" / "v2" / "heat" / "setting.py"
)


def _exact(v: float) -> Band:
    return Band(lo=v, hi=v, nominal=v)


def _synthetic_spec(
    kid: str = "synth",
    *,
    plan: str | None = "rectangle",
    length: Band | None = None,
    width: Band | None = None,
    diameter: Band | None = None,
    sides: int | None = None,
    z_floor: Band | None = None,
    z_top: Band | None = None,
    walls: tuple[LiningSpec, ...] = (),
    roofs: tuple[RoofSpec, ...] | None = None,
    draft_kinds: tuple[str, ...] = ("down",),
    settings: tuple[SettingSpec, ...] = (),
    chambers: tuple[ChamberSpec, ...] | None = None,
) -> KilnSpec:
    if z_floor is None:
        z_floor = _exact(0.0)
    if length is None and plan in ("rectangle", None):
        length = _exact(1.0)
    if width is None and plan in ("rectangle", None):
        width = _exact(1.0)
    ch = ChamberSpec(
        name="chamber",
        plan=plan,
        length=length,
        width=width,
        diameter=diameter,
        sides=sides,
        x_from=_exact(0.0),
        x_centre=_exact(0.0),
        y_centre=_exact(0.0),
        z_floor=z_floor,
        z_top=z_top,
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact(0.1),
        floor_below=("ground",),
        walls=walls,
        within=(),
        holds="ware",
        volume=None,
    )
    if roofs is None:
        roofs = (
            RoofSpec(
                name="roof",
                over=("chamber",),
                form="vault",
                floor_of=None,
                profile="circular-segment",
                spans="across",
                springings=(SpringingSpec("left", "left", _exact(0.9)),),
                rise=_exact(0.15),
                z_crown=None,
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(),
                crosses=None,
            ),
        )
    return KilnSpec(
        id=kid,
        name=kid,
        mode="user",
        climb=None,
        chambers=(ch,) if chambers is None else chambers,
        roofs=roofs,
        walls=(),
        fireboxes=(),
        openings=(),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=(),
        fuels=(),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(
            draft_kinds=draft_kinds,
            atmosphere=None,
            time=None,
            time_is=None,
            targets=(),
            stages=(),
            settings=settings,
            fuel_uses=(),
        ),
        missing=(),
    )


def test_setting_has_zero_model_or_designfile_imports() -> None:
    tree = ast.parse(SETTING_PATH.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    forbidden = {
        "kilndesigner.model",
        "kilndesigner.designfile",
        "kilndesigner.frame",
        "kilndesigner.vault",
        "kilndesigner.band",
        "kilndesigner.v2.heat.kiln",
    }
    assert imported.isdisjoint(forbidden)


def test_setting_constants_and_single_chamber_rectangular_specs() -> None:
    assert st.WARE_DENSITY == (60.0, 260.0)
    assert st.kg_per_m2(8.0) == pytest.approx(19.53, abs=0.01)
    assert st.kg_per_m2(22.0) == pytest.approx(53.71, abs=0.01)

    fast = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    least = st.load_from_spec(fast, end="least")
    nom = st.load_from_spec(fast, end="nominal")
    most = st.load_from_spec(fast, end="most")
    assert least.mass < nom.mass < most.mass
    assert least.emissivity < nom.emissivity < most.emissivity
    assert nom.emissivity == st.EMISSIVITY_NOMINAL
    assert least.gap == st.SETTING_GAP[1]
    assert most.gap == st.SETTING_GAP[0]
    assert nom.lo == least.lo
    assert nom.hi == most.hi
    assert all(nom.hi[i] > nom.lo[i] for i in range(3))
    assert len(nom.steps) == 4
    assert "kiln-settings.md" in nom.reference
    assert "radiation-exchange.md" in nom.reference

    narrow = st.load_from_spec(fast, wide=False)
    assert (narrow.hi[0] - narrow.lo[0]) == pytest.approx((nom.hi[0] - nom.lo[0]) - 3.0 * st.IN)

    # Resulting Load feeds cleanly into heat_model_from_spec
    ifb = LiningSpec(
        name="all",
        faces=("floor", "left", "right", "front", "back", "roof"),
        z_from=_exact(0.0),
        z_to=_exact(0.9),
        total_thickness=_exact(0.1143),
        layers=(LayerSpec("ifb-k23", "ifb-k23", None, _exact(0.1143), None, None),),
        backing_by=None,
        backing_part=None,
    )
    box_spec = replace(
        _synthetic_spec(
            "synth-heat",
            walls=(ifb,),
            roofs=(
                replace(
                    _synthetic_spec().roofs[0],
                    linings=(ifb,),
                ),
            ),
        ),
        fuels=(FuelSpec("wood", "wood", (), _exact(0.15), _exact(19e6), None, None),),
    )
    box_ch = replace(box_spec.chambers[0], floor_lining=ifb)
    box_spec = replace(box_spec, chambers=(box_ch,))
    box_load = st.load_from_spec(box_spec, end="nominal")
    model = fs_mod.heat_model_from_spec(box_spec, box_load, n_rays=500, seed=1)
    assert model.settings[0].mass == pytest.approx(box_load.mass)


def test_circular_dome_oval_polygon_and_roof_variants() -> None:
    singh = load_spec(DEFAULT_DESIGN2_DIR / "singh-coal.yaml")
    s_load = st.load_from_spec(singh, end="nominal")
    assert s_load.lo[0] == pytest.approx(-s_load.hi[0])
    assert s_load.lo[1] == pytest.approx(-s_load.hi[1])
    r_ch = float(singh.chambers[0].diameter.point) / 2.0  # type: ignore[union-attr]
    assert math.hypot(s_load.hi[0], s_load.hi[1]) <= r_ch - st.COMBUSTION_SPACE[0] + 1e-9

    # Oval with explicit length/width and oval with diameter fallback
    oval_lw = _synthetic_spec(
        "oval-lw",
        plan="oval",
        length=_exact(1.4),
        width=_exact(1.0),
        z_top=_exact(1.0),
        roofs=(
            RoofSpec(
                name="dome",
                over=("chamber",),
                form="dome",
                floor_of=None,
                profile=None,
                spans=None,
                springings=(),
                rise=_exact(0.25),
                z_crown=None,
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(),
                crosses=None,
            ),
        ),
    )
    ov_load = st.load_from_spec(oval_lw)
    assert (ov_load.hi[0] - ov_load.lo[0]) > (ov_load.hi[1] - ov_load.lo[1])

    oval_d = _synthetic_spec(
        "oval-d",
        plan="oval",
        diameter=_exact(1.2),
        z_top=_exact(1.0),
        roofs=(),
    )
    assert st.load_from_spec(oval_d).mass > 0.0

    # Polygon plan
    poly = _synthetic_spec(
        "poly",
        plan="polygon",
        diameter=_exact(1.2),
        sides=8,
        z_top=_exact(1.0),
        roofs=(
            RoofSpec(
                name="top",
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
            ),
        ),
    )
    assert st.load_from_spec(poly).mass > 0.0

    # Updraft stops at springline; vault along; parabolic vault (rise > span/2); z_crown-derived
    up_along = _synthetic_spec(
        "up-along",
        draft_kinds=("up",),
        roofs=(
            RoofSpec(
                name="arch",
                over=("chamber",),
                form="vault",
                floor_of=None,
                profile=None,
                spans="along",
                springings=(),
                rise=None,
                z_crown=_exact(1.6),
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(),
                crosses=None,
            ),
        ),
        walls=(
            LiningSpec(
                name="w",
                faces=("all",),
                z_from=_exact(0.0),
                z_to=_exact(0.9),
                total_thickness=_exact(0.1),
                layers=(LayerSpec("ifb-k23", "ifb-k23", None, _exact(0.1), None, None),),
                backing_by=None,
                backing_part=None,
            ),
        ),
    )
    up_load = st.load_from_spec(up_along)
    assert up_load.hi[2] == pytest.approx(0.9)

    parabolic = _synthetic_spec(
        "parabolic",
        length=_exact(1.0),
        width=_exact(0.8),
        roofs=(
            RoofSpec(
                name="arch",
                over=("chamber",),
                form="vault",
                floor_of=None,
                profile="catenary",
                spans="across",
                springings=(),
                rise=_exact(0.6),
                z_crown=_exact(0.6),
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(),
                crosses=None,
            ),
        ),
    )
    p_load = st.load_from_spec(parabolic)
    assert p_load.hi[2] > st.UNDER_SHELF + st.MIN_HEIGHT

    # Dome over wide rectangle where pushed corner is outside r_base (hits rho >= r_base branch)
    wide_rect_dome = _synthetic_spec(
        "wide-rect-dome",
        length=_exact(2.0),
        width=_exact(1.0),
        z_top=_exact(1.0),
        roofs=(
            RoofSpec(
                name="dome",
                over=("chamber",),
                form="dome",
                floor_of=None,
                profile=None,
                spans=None,
                springings=(),
                rise=_exact(0.3),
                z_crown=None,
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(),
                crosses=None,
            ),
        ),
    )
    assert st.load_from_spec(wide_rect_dome).hi[2] <= 1.0 - st.COMBUSTION_SPACE[0] + 1e-9

    # falcone-pompeii lacks a printed vault rise in design2 (refused honestly), and with a
    # bounded rise it uses its printed firing.settings ware mass band (18,000–18,144 kg)
    falcone = load_spec(DEFAULT_DESIGN2_DIR / "falcone-pompeii.yaml")
    with pytest.raises(NotModelledError, match="rise is not given"):
        st.load_from_spec(falcone, end="least")
    falcone_bounded = replace(
        falcone,
        roofs=(replace(falcone.roofs[0], rise=_exact(0.5)),),
    )
    f_least = st.load_from_spec(falcone_bounded, end="least")
    f_most = st.load_from_spec(falcone_bounded, end="most")
    assert f_least.mass >= 18_000.0
    assert f_most.mass >= 18_144.0

    # Unbounded SettingSpec.mass is ignored in favor of chamber-volume ware density
    flat_zero = _synthetic_spec(
        "flat-zero",
        z_top=_exact(0.9),
        roofs=(
            RoofSpec(
                name="arch",
                over=("chamber",),
                form="vault",
                floor_of=None,
                profile=None,
                spans="across",
                springings=(),
                rise=_exact(0.0),
                z_crown=None,
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(),
                crosses=None,
            ),
        ),
        settings=(
            SettingSpec("none-mass", "other", None, None),
            SettingSpec("unbounded", "chamber", Band(100.0, math.inf, None), None),
            SettingSpec("other-finite", "other", _exact(50.0), None),
        ),
    )
    assert st.load_from_spec(flat_zero).mass > 0.0

    # Spec with firing=None defaults to updraft/springline rule and computes ware from volume
    no_firing = replace(_synthetic_spec("no-firing"), firing=None)
    assert st.load_from_spec(no_firing).hi[2] == pytest.approx(0.9)


def test_multichamber_hollyweird_and_olsen_kit_24() -> None:
    holly = load_spec(DEFAULT_DESIGN2_DIR / "hollyweird.yaml")
    loads = st.loads_from_spec(holly, end="nominal")
    assert len(loads) == 2
    assert loads[0] == st.load_from_spec(holly, chamber_name="chamber-1")
    assert loads[1] == st.load_from_spec(holly, chamber_name="chamber-2")
    assert loads[1].mass > loads[0].mass  # chamber-2 is longer than chamber-1

    # Olsen 24 default spec has unbounded springline.z (least 2.5 in under shelf, hi=inf):
    # setting.py refuses honestly with NotModelledError rather than fabricating a height.
    kit24 = load_spec(DEFAULT_DESIGN2_DIR / "olsen-kit-24.yaml")
    with pytest.raises(NotModelledError, match="unbounded"):
        st.load_from_spec(kit24)
    with pytest.raises(NotModelledError, match="unbounded"):
        st.loads_from_spec(kit24)

    # When springline height is bounded (e.g. cube reading springline = 2.5 + 34.6 in), it succeeds
    bounded_ch = replace(kit24.chambers[0], z_top=_exact(37.1 * st.IN))
    bounded_kit24 = replace(kit24, chambers=(bounded_ch,))
    k24_least, k24_nom, k24_most = (
        st.load_from_spec(bounded_kit24, end=e)  # pyright: ignore[reportArgumentType]
        for e in ("least", "nominal", "most")
    )
    assert k24_least.mass < k24_nom.mass < k24_most.mass
    assert k24_nom.hi[2] == pytest.approx(37.1 * st.IN)


def test_setting_refusals_and_out_of_range() -> None:
    fast = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")

    with pytest.raises(OutOfRangeError, match="end must be"):
        st.load_from_spec(fast, end="bad")  # pyright: ignore[reportArgumentType]
    with pytest.raises(OutOfRangeError, match="end must be"):
        st.loads_from_spec(fast, end="bad")  # pyright: ignore[reportArgumentType]

    empty = _synthetic_spec("empty", chambers=())
    with pytest.raises(NotModelledError, match="no chambers"):
        st.load_from_spec(empty)
    with pytest.raises(NotModelledError, match="no chambers"):
        st.loads_from_spec(empty)

    with pytest.raises(NotModelledError, match="no chamber named"):
        st.load_from_spec(fast, chamber_name="missing")

    # Missing/unbounded/non-positive dimensions
    no_len = _synthetic_spec(
        "no-len",
        chambers=(replace(_synthetic_spec().chambers[0], length=None),),
    )
    with pytest.raises(NotModelledError, match="missing"):
        st.load_from_spec(no_len)
    with pytest.raises(NotModelledError, match="must be positive"):
        st.load_from_spec(_synthetic_spec("zero-w", width=_exact(0.0)))
    with pytest.raises(NotModelledError, match="unsupported chamber plan"):
        st.load_from_spec(_synthetic_spec("lshape", plan="L-shape"))
    with pytest.raises(NotModelledError, match="chamber outline is missing"):
        st.load_from_spec(_synthetic_spec("empty-outline", plan="outline"))

    # Electric car has missing roof form & height
    ecar = load_spec(DEFAULT_DESIGN2_DIR / "electric-car-45.yaml")
    with pytest.raises(NotModelledError, match="roof form"):
        st.load_from_spec(ecar)

    # Multi-roof, crossing roof, unsupported roof form, missing rise, negative height/rise
    rf = _synthetic_spec().roofs[0]
    with pytest.raises(NotModelledError, match="multi-part"):
        st.load_from_spec(_synthetic_spec("two-roofs", roofs=(rf, rf)))
    with pytest.raises(NotModelledError, match="crossing"):
        st.load_from_spec(_synthetic_spec("cross", roofs=(replace(rf, crosses="other"),)))
    with pytest.raises(NotModelledError, match="unsupported roof form"):
        st.load_from_spec(_synthetic_spec("weird-rf", roofs=(replace(rf, form="cone"),)))
    with pytest.raises(NotModelledError, match="rise is not given"):
        st.load_from_spec(_synthetic_spec("no-rise", roofs=(replace(rf, rise=None),)))
    with pytest.raises(NotModelledError, match="non-negative"):
        st.load_from_spec(_synthetic_spec("neg-rise", roofs=(replace(rf, rise=_exact(-0.1)),)))

    # Too narrow / too short for clearances
    with pytest.raises(NotModelledError, match="too small"):
        st.load_from_spec(_synthetic_spec("tiny-w", width=_exact(0.15)))
    with pytest.raises(NotModelledError, match="no setting envelope fits"):
        st.load_from_spec(
            _synthetic_spec(
                "tiny-h",
                z_top=_exact(0.08),
                roofs=(replace(rf, form="flat", rise=None, springings=()),),
            )
        )


def test_unified_errors_and_sources() -> None:
    # Unified NotModelledError hierarchy
    for mod in (ch_mod, dr_mod, hk_mod, fs_mod, sec_mod):
        assert issubclass(mod.NotModelledError, NotModelledError)
        assert issubclass(mod.NotModelledError, ValueError)
    assert hk_mod.NotModelledError is NotModelledError
    assert v2.NotModelledError is NotModelledError
    assert issubclass(OutOfRangeError, ValueError)
    assert issubclass(gas.RangeError, OutOfRangeError)

    with pytest.raises(NotModelledError):
        raise ch_mod.NotModelledError("chamber")
    with pytest.raises(NotModelledError):
        raise dr_mod.NotModelledError("draft")
    with pytest.raises(NotModelledError):
        raise sec_mod.NotModelledError("section")

    # Shared Sourced & hydraulic helper
    s = Sourced(1.0, "ref", "note")
    assert s.value == 1.0
    assert s.reference == "ref"
    assert s.note == "note"
    assert hasattr(heat_sources, "Sourced")
    assert hasattr(statics_sources, "Sourced")
    assert hydraulic(0.3, 0.6) == pytest.approx(2 * 0.3 * 0.6 / 0.9)
    assert dr_mod.hydraulic is hydraulic
    assert hk_mod.hydraulic is hydraulic
    with pytest.raises(OutOfRangeError):
        hydraulic(-0.1, 0.5)
    with pytest.raises(OutOfRangeError):
        hydraulic(0.0, 0.0)


def test_gas_reference_fuel_bands_and_not_silently_substituted() -> None:
    assert gas.WOOD_NET_DRY_MJ_KG == test_fuel.WOOD_NET_DRY_MJ_KG
    assert gas.AIR_DRY_MOISTURE == test_fuel.AIR_DRY_MOISTURE
    assert gas.DIESEL_BTU_GAL == test_fuel.DIESEL_BTU_GAL
    assert gas.WOOD_REFERENCE_BAND.net_dry_j_kg == (18.4e6, 19.2e6)
    assert gas.COAL_REFERENCE_BAND.net_dry_j_kg == (22.0e6, 28.0e6)
    assert gas.OIL_REFERENCE_BAND.net_dry_j_kg == (42.1e6, 43.3e6)

    assert gas.net_mj_per_kg_dry(0.15, 19.0) == pytest.approx(
        test_fuel.net_mj_per_kg_dry(0.15, 19.0)
    )
    assert gas.net_mj_per_kg_as_fired(0.15, 19.0) == pytest.approx(
        test_fuel.net_mj_per_kg_as_fired(0.15, 19.0)
    )
    with pytest.raises(OutOfRangeError):
        gas.net_mj_per_kg_dry(1.0, 19.0)
    with pytest.raises(OutOfRangeError):
        gas.net_mj_per_kg_as_fired(-0.1, 19.0)

    w_least = gas.reference_fuel(gas.WOOD_REFERENCE_BAND, "least")
    w_mid = gas.reference_fuel(gas.WOOD_REFERENCE_BAND, "mid")
    w_most = gas.reference_fuel(gas.WOOD_REFERENCE_BAND, "most")
    assert w_least.net_dry < w_mid.net_dry < w_most.net_dry
    assert w_least.moisture > w_mid.moisture > w_most.moisture

    coal = gas.reference_fuel(gas.COAL_REFERENCE_BAND, "mid")
    oil = gas.reference_fuel(gas.OIL_REFERENCE_BAND, "most")
    assert coal.kind == "coal"
    assert oil.kind == "oil"
    assert gas.still_air(298.15).fuel is gas.ELECTRIC

    with pytest.raises(OutOfRangeError):
        gas.reference_fuel(gas.WOOD_REFERENCE_BAND, "invalid")  # pyright: ignore[reportArgumentType]

    # Reference fuel bands are NEVER silently substituted into user specs missing fuel data
    missing_wood_spec = replace(
        _synthetic_spec("user-wood"),
        fuels=(FuelSpec("wood", "wood", (), None, None, None, None),),
    )
    with pytest.raises(NotModelledError, match="wood moisture and net dry heating value"):
        fs_mod.fuel_from_spec(missing_wood_spec)


def _line_seg(
    name: str, x0: float, y0: float, x1: float, y1: float, shape: str = "straight"
) -> OutlineSegmentSpec:
    return OutlineSegmentSpec(
        name=name,
        shape=shape,
        x_from=_exact(x0),
        y_from=_exact(y0),
        z_from=None,
        x_to=_exact(x1),
        y_to=_exact(y1),
        z_to=None,
        radius=None,
        bows=None,
    )


def test_outline_plan_geometry_and_errors() -> None:
    # 2.0 m x 1.0 m rectangle built via "straight" and "line" outline segments, shifted off-origin
    rect_segs = (
        _line_seg("front", 0.0, -0.5, 2.0, -0.5, shape="straight"),
        _line_seg("right", 2.0, -0.5, 2.0, 0.5, shape="line"),
        _line_seg("back", 2.0, 0.5, 0.0, 0.5, shape="straight"),
        _line_seg("left", 0.0, 0.5, 0.0, -0.5, shape="line"),
    )
    rect_out = _synthetic_spec(
        "out-rect",
        plan="outline",
        length=None,
        width=None,
        chambers=(
            replace(
                _synthetic_spec().chambers[0],
                plan="outline",
                length=None,
                width=None,
                outline=rect_segs,
            ),
        ),
    )
    rect_load = st.load_from_spec(rect_out, end="nominal")
    assert rect_load.mass > 0.0
    assert "outline plan" in rect_load.reference

    # Bowed-out lens + bowed-in concave outline + zero-chord full-circle arc
    lens_segs = (
        OutlineSegmentSpec(
            "a1",
            "arc",
            _exact(0.0),
            _exact(-1.0),
            None,
            _exact(0.0),
            _exact(1.0),
            None,
            _exact(1.2),
            "out",
        ),
        OutlineSegmentSpec(
            "a2",
            "arc",
            _exact(0.0),
            _exact(1.0),
            None,
            _exact(0.0),
            _exact(-1.0),
            None,
            _exact(1.2),
            "out",
        ),
    )
    lens_ch = replace(rect_out.chambers[0], outline=lens_segs)
    lens_geom = st._chamber_geometry(  # pyright: ignore[reportPrivateUsage]
        replace(rect_out, chambers=(lens_ch,)), lens_ch
    )
    assert lens_geom.plan_kind == "outline"
    assert lens_geom.width == pytest.approx(2.0, abs=1e-4)
    assert lens_geom.length == pytest.approx(2.0 * (1.2 - math.sqrt(1.2**2 - 1.0)), abs=1e-4)
    expected_lens_area = 2.0 * (1.2**2 * math.asin(1.0 / 1.2) - math.sqrt(1.2**2 - 1.0))
    assert lens_geom.plan_area == pytest.approx(expected_lens_area, rel=1e-6)

    concave_segs = (
        _line_seg("bottom", -1.0, -1.0, 1.0, -1.0),
        _line_seg("right", 1.0, -1.0, 1.0, 1.0),
        OutlineSegmentSpec(
            "top",
            "arc",
            _exact(1.0),
            _exact(1.0),
            None,
            _exact(-1.0),
            _exact(1.0),
            None,
            _exact(1.5),
            "in",
        ),
        _line_seg("left", -1.0, 1.0, -1.0, -1.0),
    )
    conc_ch = replace(rect_out.chambers[0], outline=concave_segs)
    conc_geom = st._chamber_geometry(  # pyright: ignore[reportPrivateUsage]
        replace(rect_out, chambers=(conc_ch,)), conc_ch
    )
    assert conc_geom.plan_area < 4.0

    circle_seg = (
        OutlineSegmentSpec(
            "c1",
            "arc",
            _exact(0.0),
            _exact(0.0),
            None,
            _exact(0.0),
            _exact(0.0),
            None,
            _exact(1.0),
            "out",
        ),
    )
    circ_ch = replace(rect_out.chambers[0], outline=circle_seg)
    circ_geom = st._chamber_geometry(  # pyright: ignore[reportPrivateUsage]
        replace(rect_out, chambers=(circ_ch,)), circ_ch
    )
    assert circ_geom.length == pytest.approx(2.0, abs=1e-4)
    assert circ_geom.width == pytest.approx(2.0, abs=1e-4)
    assert circ_geom.plan_area == pytest.approx(math.pi, rel=1e-6)

    # Outline error branches: missing/unbounded coords, missing/small radius, unsupported shape,
    # invalid loop
    for field_name in ("x_from", "y_from", "x_to", "y_to"):
        bad = replace(rect_segs[0], **{field_name: None})
        bad_ch = replace(rect_out.chambers[0], outline=(bad,))
        with pytest.raises(NotModelledError, match=field_name):
            st.load_from_spec(replace(rect_out, chambers=(bad_ch,)))

    unbounded_coord = replace(rect_segs[0], x_from=Band(0.0, math.inf, None))
    with pytest.raises(NotModelledError, match="unbounded"):
        st.load_from_spec(
            replace(rect_out, chambers=(replace(rect_out.chambers[0], outline=(unbounded_coord,)),))
        )

    no_rad = replace(lens_segs[0], radius=None)
    with pytest.raises(NotModelledError, match="radius"):
        st.load_from_spec(
            replace(rect_out, chambers=(replace(rect_out.chambers[0], outline=(no_rad,)),))
        )

    small_rad = OutlineSegmentSpec(
        "tiny-r",
        "arc",
        _exact(0.0),
        _exact(0.0),
        None,
        _exact(2.0),
        _exact(0.0),
        None,
        _exact(0.5),
        "out",
    )
    with pytest.raises(NotModelledError, match="under half its chord"):
        st.load_from_spec(
            replace(rect_out, chambers=(replace(rect_out.chambers[0], outline=(small_rad,)),))
        )

    bad_shape = replace(rect_segs[0], shape="spline")
    with pytest.raises(NotModelledError, match="unsupported outline segment shape"):
        st.load_from_spec(
            replace(rect_out, chambers=(replace(rect_out.chambers[0], outline=(bad_shape,)),))
        )

    open_loop = (rect_segs[0], rect_segs[1])
    with pytest.raises(NotModelledError, match="invalid outline"):
        st.load_from_spec(
            replace(rect_out, chambers=(replace(rect_out.chambers[0], outline=open_loop),))
        )


def test_station_defined_roofs_and_conrad_teardrop_refusal() -> None:
    # La Borne: tunnel-arch has 3 stations (near, mid, back) with rising springings & rise
    la_borne = load_spec(DEFAULT_DESIGN2_DIR / "la-borne.yaml")
    lb_least = st.load_from_spec(la_borne, end="least")
    lb_nom = st.load_from_spec(la_borne, end="nominal")
    lb_most = st.load_from_spec(la_borne, end="most")
    assert lb_least.mass < lb_nom.mass < lb_most.mass
    lb_geom = st._chamber_geometry(  # pyright: ignore[reportPrivateUsage]
        la_borne, la_borne.chambers[0]
    )
    assert lb_geom.wall_h == pytest.approx(2.1066, abs=1e-3)
    assert lb_geom.roof_rise == pytest.approx(0.4193, abs=1e-3)

    # Kannofen: top-level rise (0.525 m) + 4 stations (s1..s4) with springings & z_crown
    kannofen = load_spec(DEFAULT_DESIGN2_DIR / "kannofen.yaml")
    kn_least = st.load_from_spec(kannofen, end="least")
    kn_nom = st.load_from_spec(kannofen, end="nominal")
    kn_most = st.load_from_spec(kannofen, end="most")
    assert kn_least.mass < kn_nom.mass < kn_most.mass
    kn_geom = st._chamber_geometry(  # pyright: ignore[reportPrivateUsage]
        kannofen, kannofen.chambers[0]
    )
    assert kn_geom.wall_h == pytest.approx((1.295 + 2 * 1.32 + 2 * 1.285 + 1.285) / 6.0, abs=1e-4)
    assert kn_geom.roof_rise == pytest.approx(0.525, abs=1e-4)

    # Conrad's teardrop:
    # 1) Plan outline has unprinted arc radii (not_given) -> refused honestly.
    # 2) Even if a bounded plan (e.g. oval of its 117 in x 51.5 in bbox) is supplied,
    #    conrad-teardrop.yaml explicitly documents brick side walls (`walls.sides.z_to: not_given`)
    #    and dome springings (`springings.left/right.z: not_given`, rejecting an unprinted 35 in
    #    springline), with `rise: not_given` at stations -> must refuse honestly rather than
    #    fabricating `wall_h = 0`.
    conrad = load_spec(DEFAULT_DESIGN2_DIR / "conrad-teardrop.yaml")
    with pytest.raises(NotModelledError, match="radius: missing"):
        st.load_from_spec(conrad)
    bounded_conrad_ch = replace(
        conrad.chambers[0],
        plan="oval",
        length=_exact(117.0 * st.IN),
        width=_exact(51.5 * st.IN),
    )
    with pytest.raises(NotModelledError, match="rise is not given"):
        st.load_from_spec(replace(conrad, chambers=(bounded_conrad_ch,)))

    # Synthetic station edge cases:
    # - top-level rise + z_crown without springings resolves wall_h directly
    base_rf = _synthetic_spec().roofs[0]
    top_crown_rf = replace(base_rf, springings=(), rise=_exact(0.2), z_crown=_exact(1.1))
    assert st._single_roof_height(  # pyright: ignore[reportPrivateUsage]
        _synthetic_spec(), _synthetic_spec().chambers[0], top_crown_rf
    )[0] == pytest.approx(0.9)

    # - top-level wall_h known (z_top) + station z_crown without station springings resolves rise
    st_rise_only = (
        RoofStationSpec("a", None, None, (), None, _exact(1.1), None, None, None),
        RoofStationSpec("b", None, None, (), None, _exact(1.3), None, None, None),
    )
    rf_st_rise = replace(base_rf, springings=(), rise=None, z_crown=None, stations=st_rise_only)
    sp_st_rise = _synthetic_spec("st-rise", z_top=_exact(0.9), roofs=(rf_st_rise,))
    assert st.load_from_spec(sp_st_rise).mass > 0.0

    # - arithmetic mean when stations lack x, skipping incomplete/unbounded stations and sp.z=None
    mixed_stations = (
        RoofStationSpec(
            "ok",
            None,
            None,
            (SpringingSpec("l", "left", None), SpringingSpec("r", "right", _exact(0.9))),
            _exact(0.2),
            None,
            None,
            None,
            None,
        ),
        RoofStationSpec(
            "unbounded-sp",
            _exact(1.0),
            None,
            (SpringingSpec("l", "left", Band(0.5, math.inf, None)),),
            _exact(0.2),
            None,
            None,
            None,
            None,
        ),
        RoofStationSpec(
            "no-crown-or-rise",
            _exact(2.0),
            None,
            (SpringingSpec("l", "left", _exact(0.9)),),
            None,
            None,
            None,
            None,
            None,
        ),
    )
    rf_mixed = replace(base_rf, springings=(), rise=None, z_crown=None, stations=mixed_stations)
    wh_m, _, rise_m, _ = st._single_roof_height(  # pyright: ignore[reportPrivateUsage]
        _synthetic_spec("mixed-st", roofs=(rf_mixed,)),
        _synthetic_spec().chambers[0],
        rf_mixed,
    )
    assert wh_m == pytest.approx(0.9)
    assert rise_m == pytest.approx(0.2)

    # - negative station height/rise rejected
    neg_st = (
        RoofStationSpec(
            "neg",
            _exact(0.0),
            None,
            (SpringingSpec("l", "left", _exact(1.0)),),
            None,
            _exact(0.8),
            None,
            None,
            None,
        ),
    )
    rf_neg = replace(base_rf, springings=(), rise=None, z_crown=None, stations=neg_st)
    with pytest.raises(NotModelledError, match="non-negative"):
        st.load_from_spec(_synthetic_spec("neg-st", roofs=(rf_neg,)))

    # - rise given at top level, wall_h missing everywhere -> wall/springline height error
    rf_no_wall = replace(base_rf, springings=(), rise=_exact(0.2), z_crown=None, stations=())
    with pytest.raises(NotModelledError, match="wall/springline height is not given"):
        st.load_from_spec(_synthetic_spec("no-wall", roofs=(rf_no_wall,)))


def test_multichamber_default_selection_fujiwara_bizen() -> None:
    fuji = load_spec(DEFAULT_DESIGN2_DIR / "fujiwara-bizen.yaml")
    # Default selection skips `dogi` (z_floor=None) and nested `himitsu` (within="draft-flue")
    # and selects primary ware chamber `chamber-1`.
    f_least = st.load_from_spec(fuji, end="least")
    f_nom = st.load_from_spec(fuji, end="nominal")
    f_most = st.load_from_spec(fuji, end="most")
    assert f_least.mass < f_nom.mass < f_most.mass
    assert f_nom == st.load_from_spec(fuji, end="nominal", chamber_name="chamber-1")

    # Explicit chamber_name still strictly selects that chamber
    with pytest.raises(NotModelledError, match=r"dogi\.z_floor"):
        st.load_from_spec(fuji, chamber_name="dogi")
    with pytest.raises(NotModelledError, match=r"roof-kedo\.rise"):
        st.load_from_spec(fuji, chamber_name="kedo")
    with pytest.raises(NotModelledError, match=r"dogi\.z_floor"):
        st.loads_from_spec(fuji)

    # Fallback to nested ware chamber if no top-level ware chamber has finite z_floor,
    # and fallback to chambers[0] if no ware chamber has finite z_floor at all.
    base = _synthetic_spec("multi")
    ch0_none = replace(base.chambers[0], name="fb", holds="ware-and-fire", z_floor=None)
    ch1_nested = replace(base.chambers[0], name="nested", holds="ware", within=("flue",))
    rf_nested = replace(base.roofs[0], over=("nested",))
    nested_sp = replace(base, chambers=(ch0_none, ch1_nested), roofs=(rf_nested,))
    assert st.load_from_spec(nested_sp).mass > 0.0

    ch1_fire = replace(base.chambers[0], name="aux", holds="fire", z_floor=_exact(0.0))
    no_ware_sp = replace(
        base,
        chambers=(ch0_none, ch1_fire),
        roofs=(replace(base.roofs[0], over=("fb",)),),
    )
    with pytest.raises(NotModelledError, match=r"fb\.z_floor"):
        st.load_from_spec(no_ware_sp)
