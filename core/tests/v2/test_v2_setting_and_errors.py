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
    RoofSpec,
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
        st.load_from_spec(_synthetic_spec("outline", plan="outline"))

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
