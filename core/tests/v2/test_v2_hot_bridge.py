"""Tests for the heat-to-statics hot bridge (`v2/hot.py` and `v2/statics/sources.py`)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from kilndesigner.library import UnknownEntryError, material
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import gas, gasrad
from kilndesigner.v2.heat.from_spec import Load as HeatLoad
from kilndesigner.v2.heat.from_spec import heat_model_from_spec
from kilndesigner.v2.heat.walls import CellWall, Outside, linear_area
from kilndesigner.v2.heat.zone import (
    Elements,
    Face,
    Flow,
    Gas,
    Setting,
    ZoneModel,
    fired_clay,
    layout,
    line,
)
from kilndesigner.v2.hot import FaceThermalProfile, hot_profiles, profile_for_wall
from kilndesigner.v2.spec import (
    Band,
    ChamberSpec,
    ElementsSpec,
    FiringSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    RoofSpec,
    SpringingSpec,
    TargetSpec,
)
from kilndesigner.v2.statics import sources
from kilndesigner.v2.statics.arch import ArchRing, on_walls
from kilndesigner.v2.statics.from_spec import statics_band_from_spec, statics_from_spec
from kilndesigner.v2.statics.rigid import Body, Section
from kilndesigner.v2.statics.row import RowSection
from kilndesigner.v2.statics.row import conditions as row_conditions
from kilndesigner.v2.statics.section import CrossSection, analyse, conditions

T_ROOM = 294.15


def _layer(mat_id: str, thickness_m: float) -> Layer:
    mat = material(mat_id)
    assert mat.specific_heat is not None
    ts, cs = mat.specific_heat.to_points()
    rho = si(parse_quantity(mat.density), "kg/m**3")
    return Layer(mat_id, thickness_m, mat.k, rho, HeatCapacity(ts, cs))


def _synthetic_electric_model() -> ZoneModel:
    """Fast synthetic 3-surface electric kiln model (two walls + setting, no CAD/rays)."""
    a_wall, a_roof, a_set = 1.6, 0.4, 0.5
    areas = np.array([a_wall, a_roof, a_set], dtype=float)
    ss = np.outer(areas, areas) / areas.sum()
    gs = np.zeros(len(areas), dtype=float)
    ex = gasrad.GasExchange(areas, ((ss, gs),), wsgg=None, pwc=0.0)

    still = StillAirSurface("vertical", 0.5, 0.9)
    wall_layers = (
        _layer("firebrick-medium-duty-smithfield", 0.114),
        _layer("ifb-k23", 0.114),
    )
    roof_layers = (_layer("ifb-k23", 0.114),)
    faces = (
        Face(
            "wall",
            CellWall(
                "wall", wall_layers, linear_area(a_wall, 2.2, 0.228), Outside("air", still, T_ROOM)
            ),
            line("dense-medium"),
        ),
        Face(
            "roof",
            CellWall(
                "roof", roof_layers, linear_area(a_roof, 0.7, 0.114), Outside("air", still, T_ROOM)
            ),
            line("ifb-mpk125"),
        ),
    )
    setting = Setting(
        mass=25.0,
        emissivity=0.8,
        lo=(-0.2, -0.2, 0.05),
        hi=(0.2, 0.2, 0.35),
        heat_capacity=fired_clay(),
        reference="synthetic test load",
        name="setting",
    )
    elements = Elements(
        faces=((0, 1.0),),
        power=8000.0,
        design=1373.15,
        ct=((293.15, 1.0), (1373.15, 1.04)),
        voltage=240.0,
        reference="synthetic elements",
    )
    return ZoneModel(
        products=gas.still_air(T_ROOM),
        exchange=ex,
        names=("wall", "roof", "setting"),
        faces=faces,
        settings=(setting,),
        openings=(),
        gas=(Gas("chamber", Flow(0.25, 0.5, 0.5, 0.5)),),
        t_room=T_ROOM,
        elements=elements,
    )


def test_firing_to_hot_profiles_and_profile_growth() -> None:
    model = _synthetic_electric_model()
    firing = fi.fire(model, fi.FixedInput(8000.0), 1800.0, sample=300.0)
    assert firing.completed

    peak = hot_profiles(model, firing, at="peak")
    end = hot_profiles(model, firing, at="end")

    assert set(peak) == {"wall", "roof"}
    assert set(end) == {"wall", "roof"}

    for name in ("wall", "roof"):
        p_peak = peak[name]
        p_end = end[name]
        assert isinstance(p_peak, FaceThermalProfile)
        assert p_peak.face == name
        assert p_peak.t_cold_k < p_peak.t_mean_k < p_peak.t_hot_k
        assert p_peak.peak_time_s == pytest.approx(firing.times[-1])
        assert p_end.peak_time_s == pytest.approx(firing.times[-1])
        assert p_peak.t_hot_k == pytest.approx(p_end.t_hot_k)
        assert len(p_peak.steps) == 1
        assert "firing.state" in (p_peak.steps[0].note or "")
        assert "end of firing" in (p_end.steps[0].note or "")

    # Multi-layer wall: hot dense brick layer is hotter than backing IFB layer
    wall_prof = peak["wall"]
    assert len(wall_prof.layer_means_k) == 2
    assert wall_prof.layer_thicknesses_m == pytest.approx((0.114, 0.114))
    assert wall_prof.layer_means_k[0] > wall_prof.layer_means_k[1]
    weighted_mean = (
        wall_prof.layer_means_k[0] * wall_prof.layer_thicknesses_m[0]
        + wall_prof.layer_means_k[1] * wall_prof.layer_thicknesses_m[1]
    ) / sum(wall_prof.layer_thicknesses_m)
    assert wall_prof.t_mean_k == pytest.approx(weighted_mean)

    # Through-thickness profile growth is strictly less than uniform hot-face growth
    roof_prof = peak["roof"]
    grad_strain, grad_step = sources.profile_growth("ifb-k23", roof_prof.node_temps_k)
    uniform_strain, _ = sources.profile_growth("ifb-k23", [roof_prof.t_hot_k, roof_prof.t_hot_k])
    assert 0.0 < grad_strain < uniform_strain
    assert grad_step.name == "Through-thickness thermal growth (ifb-k23)"
    assert grad_step.reference is not None


def test_profile_for_wall_exact_math_and_validation() -> None:
    layers = (
        _layer("firebrick-medium-duty-smithfield", 0.10),
        _layer("ifb-k23", 0.20),
    )
    wall = CellWall("w", layers, linear_area(1.0, 1.0, 0.30), Outside("adiabatic"))
    n_l0 = int(np.sum(wall.owner == 0))
    n_l1 = int(np.sum(wall.owner == 1))
    temps = [1400.0] + [1200.0] * n_l0 + [600.0] * n_l1 + [350.0]

    prof = profile_for_wall("w", wall, temps, peak_time_s=3600.0)
    assert prof.t_hot_k == 1400.0
    assert prof.t_cold_k == 350.0
    assert prof.layer_thicknesses_m == pytest.approx((0.10, 0.20))
    assert prof.layer_means_k == pytest.approx((1200.0, 600.0))
    assert prof.t_mean_k == pytest.approx((1200.0 * 0.10 + 600.0 * 0.20) / 0.30)
    assert prof.peak_time_s == 3600.0
    assert prof.node_temps_k == pytest.approx(temps)

    with pytest.raises(ValueError, match="expects"):
        profile_for_wall("w", wall, temps[:-1])
    with pytest.raises(ValueError, match="finite"):
        profile_for_wall("w", wall, [float("nan"), *temps[1:]])
    with pytest.raises(ValueError, match="peak_time_s"):
        profile_for_wall("w", wall, temps, peak_time_s=float("inf"))


def test_hot_profiles_states_trajectory_and_air_row_and_errors() -> None:
    model = _synthetic_electric_model()
    lay = layout(model, air_row=False)
    hot0, _, out0 = lay.walls[0]
    hot1, _, out1 = lay.walls[1]

    s0 = np.full(lay.size, 300.0)
    s1 = np.full(lay.size, 300.0)
    s2 = np.full(lay.size, 300.0)
    # Wall 0 peaks at sample 1 (1500 K), cools by sample 2 (1100 K)
    s1[hot0 : out0 + 1] = np.linspace(1500.0, 400.0, out0 - hot0 + 1)
    s2[hot0 : out0 + 1] = np.linspace(1100.0, 350.0, out0 - hot0 + 1)
    # Wall 1 peaks at sample 2 (1300 K)
    s1[hot1 : out1 + 1] = np.linspace(900.0, 320.0, out1 - hot1 + 1)
    s2[hot1 : out1 + 1] = np.linspace(1300.0, 380.0, out1 - hot1 + 1)

    traj: Any = SimpleNamespace(
        times=np.array([0.0, 1800.0, 3600.0]),
        state=s2,
        states=np.vstack([s0, s1, s2]),
    )
    peak = hot_profiles(model, traj, at="peak")
    end = hot_profiles(model, traj, at="end")

    assert peak["wall"].t_hot_k == pytest.approx(1500.0)
    assert peak["wall"].peak_time_s == pytest.approx(1800.0)
    assert peak["roof"].t_hot_k == pytest.approx(1300.0)
    assert peak["roof"].peak_time_s == pytest.approx(3600.0)
    assert end["wall"].t_hot_k == pytest.approx(1100.0)
    assert end["wall"].peak_time_s == pytest.approx(3600.0)

    # Error cases for hot_profiles
    with pytest.raises(ValueError, match="at must be"):
        hot_profiles(model, traj, at="mid")  # type: ignore[arg-type]
    bad_states: Any = SimpleNamespace(
        times=np.array([0.0]), state=s2, states=np.zeros((0, lay.size))
    )
    with pytest.raises(ValueError, match="2-D"):
        hot_profiles(model, bad_states)
    bad_empty: Any = SimpleNamespace(times=np.array([]), state=np.zeros(0))
    with pytest.raises(ValueError, match="empty"):
        hot_profiles(model, bad_empty)
    bad_len: Any = SimpleNamespace(times=np.array([0.0]), state=np.zeros(lay.size + 2))
    with pytest.raises(ValueError, match="does not match"):
        hot_profiles(model, bad_len)

    # Model with a draft path (supports both air_row=False and air_row=True state lengths)
    path = dr.Path((dr.Element("flue", "duct", "chamber", area=0.04, length=1.0, dh=0.2),), T_ROOM)
    model_with_path = ZoneModel(
        products=model.products,
        exchange=model.exchange,
        names=model.names,
        faces=model.faces,
        settings=model.settings,
        openings=model.openings,
        gas=model.gas,
        t_room=model.t_room,
        elements=model.elements,
        path=path,
    )
    lay_air = layout(model_with_path, air_row=True)
    state_air = np.full(lay_air.size, 320.0)
    h0_air, _, o0_air = lay_air.walls[0]
    state_air[h0_air : o0_air + 1] = np.linspace(1200.0, 320.0, o0_air - h0_air + 1)
    air_firing: Any = SimpleNamespace(times=np.array([600.0]), state=state_air)
    air_res = hot_profiles(model_with_path, air_firing, at="end")
    assert air_res["wall"].t_hot_k == pytest.approx(1200.0)

    bad_air_firing: Any = SimpleNamespace(times=np.array([600.0]), state=np.zeros(lay_air.size + 5))
    with pytest.raises(ValueError, match=f"{lay.size} or {lay_air.size}"):
        hot_profiles(model_with_path, bad_air_firing)


def test_profile_growth_materials_curves_and_errors() -> None:
    # Dense firebrick: HWI Fig. 3.4 curve hits 3/32 in/ft at 2400 F (1588.71 K)
    t_2400f = (2400.0 - 32.0) * 5.0 / 9.0 + 273.15
    full_fc, _ = sources.profile_growth("firebrick-medium-duty-smithfield", [t_2400f])
    assert full_fc == pytest.approx(sources.FIRECLAY_GROWTH.value, rel=1e-9)

    grad_fc, step_fc = sources.profile_growth(
        "firebrick-medium-duty-smithfield",
        [1550.0, 1100.0, 700.0, 350.0],
        [0.02, 0.04, 0.04, 0.05],
    )
    unif_fc, _ = sources.profile_growth("firebrick-medium-duty-smithfield", [1550.0])
    assert 0.0 < grad_fc < unif_fc
    assert "HWI 2005 Handbook Fig. 3.4" in (step_fc.reference or "")

    # Above 2400 F clamps with note
    above_fc, step_above = sources.profile_growth("hard-firebrick-kx99", [1700.0, 1700.0])
    assert above_fc == pytest.approx(sources.FIRECLAY_GROWTH.value)
    assert "clamped" in (step_above.note or "")

    # IFB grades (K-23 vs K-25)
    g_k23, _ = sources.profile_growth("ifb-k23", [1273.15, 600.0])
    g_k25, _ = sources.profile_growth("ifb-k25", [1273.15, 600.0])
    assert 0.0 < g_k23 < g_k25 < sources.IFB_GROWTH.value

    # Material with no sourced reversible thermal expansion -> NotModelledError
    with pytest.raises(NotModelledError, match="no sourced reversible thermal expansion"):
        sources.profile_growth("kast-o-lite-30-li-plus", [1200.0, 500.0])

    # Unknown material -> UnknownEntryError
    with pytest.raises(UnknownEntryError):
        sources.profile_growth("unobtanium-brick", [1200.0, 500.0])

    # Invalid profile inputs
    with pytest.raises(ValueError, match="non-empty"):
        sources.profile_growth("ifb-k23", [])
    with pytest.raises(ValueError, match="finite"):
        sources.profile_growth("ifb-k23", [1200.0, float("nan")])
    with pytest.raises(ValueError, match="match"):
        sources.profile_growth("ifb-k23", [1200.0, 500.0], [0.1])
    with pytest.raises(ValueError, match="positive"):
        sources.profile_growth("ifb-k23", [1200.0, 500.0], [0.1, 0.0])


def test_profile_crushing_limit_ur19_and_honest_none() -> None:
    # IFB with cooler backing inside C16 ceiling (2200 F = 1477.59 K)
    lim_ifb, step_ifb = sources.profile_crushing_limit(
        "ifb-k23", [1500.0, 1100.0, 600.0, 350.0], [0.05, 0.05, 0.05, 0.05]
    )
    assert lim_ifb == pytest.approx(sources.C16_IFB.value)
    assert "UR-19" in (step_ifb.reference or "")

    # Dense firebrick with cooler backing inside C16 ceiling (2640 F = 1722.04 K)
    lim_dense, step_dense = sources.profile_crushing_limit(
        "firebrick-medium-duty-smithfield", [1550.0, 1000.0, 450.0]
    )
    assert lim_dense == pytest.approx(sources.C16_DENSE.value)
    assert "UR-19" in (step_dense.reference or "")

    # Entire wall above C16 ceiling -> honest None (never invent data)
    lim_hot, step_hot = sources.profile_crushing_limit("ifb-k23", [1600.0, 1550.0])
    assert lim_hot is None
    assert "exceeds the ASTM C16 test ceiling" in (step_hot.note or "")

    # Material with no printed hot crushing / C16 data -> honest None
    for mat_id in ("kast-o-lite-30-li-plus", "mizzou-castable-plus", "building-brick-common"):
        lim_none, step_none = sources.profile_crushing_limit(mat_id, [1300.0, 400.0])
        assert lim_none is None
        assert "None rather than guessed" in (step_none.note or "")


def test_existing_sources_and_section_conditions_compatibility() -> None:
    assert sources.growth("ifb-k23") == (
        sources.IFB_GROWTH_LOW,
        sources.IFB_GROWTH.value,
        sources.IFB_GROWTH,
    )
    assert sources.growth("firebrick-high-duty-jet-dp") == (
        sources.FIRECLAY_GROWTH.value / 2,
        sources.FIRECLAY_GROWTH.value,
        sources.FIRECLAY_GROWTH,
    )
    assert sources.growth("kast-o-lite-30-li-plus") is None
    assert sources.density("ifb-k23") == pytest.approx(513.0)
    assert "ifb-k23" in sources.density_reference("ifb-k23")
    assert sources.crushing("ifb-k23") is sources.C16_IFB
    assert sources.crushing("firebrick-high-duty-jet-dp") is sources.C16_DENSE
    assert sources.crushing("granite") is None

    # Verify section.conditions(...) remains 100% compatible
    ring = ArchRing.from_span_rise(0.6858, 0.085725, 0.1143, 513.0, 0.3048, voussoirs=8)
    sec = on_walls(ring, 0.1143, 0.6, 513.0, 6, "frame")
    xs = CrossSection((), sec, "frame", 0.25, 0.6, 8, 6, ())
    prob_cold = conditions(xs, "cold")
    prob_hot = conditions(xs, "hot")
    assert prob_cold.crush == ()
    assert len(prob_hot.crush) == len(sec.joints)
    res_cold = analyse(xs, "cold")
    assert res_cold.stands


def _material_section(mat_id: str) -> Section:
    ring = ArchRing.from_span_rise(0.6858, 0.085725, 0.1143, 513.0, 0.3048, voussoirs=8)
    raw = on_walls(ring, 0.1143, 0.6, 513.0, 6, "frame")
    bodies = tuple(
        Body(b.name, b.weight, b.centroid, b.fixed, b.tag, None if b.fixed else mat_id, b.loads)
        for b in raw.bodies
    )
    return Section(bodies, raw.joints, raw.depth)


def test_section_and_row_conditions_with_profile() -> None:
    sec = _material_section("ifb-k23")
    xs = CrossSection((), sec, "frame", 0.0, 0.6, 8, 6, (), ring_material="ifb-k23")
    rs = RowSection((), sec, "frame", (-0.1, 0.1), 0.0, 1, (8,), (), (), "ifb-k23")

    cool_back = FaceThermalProfile(
        face="roof",
        t_hot_k=1500.0,
        t_cold_k=400.0,
        t_mean_k=950.0,
        node_temps_k=(1500.0, 1100.0, 700.0, 400.0),
        layer_means_k=(950.0,),
        layer_thicknesses_m=(0.1143,),
        peak_time_s=1800.0,
    )
    above_c16 = FaceThermalProfile(
        face="roof",
        t_hot_k=1600.0,
        t_cold_k=1520.0,
        t_mean_k=1560.0,
        node_temps_k=(1600.0, 1520.0),
        layer_means_k=(1560.0,),
        layer_thicknesses_m=(0.05, 0.0643),
        peak_time_s=1800.0,
    )

    # Cold state ignores profile crushing
    assert conditions(xs, "cold", profile=cool_back).crush == ()
    assert row_conditions(rs, "cold", profile=cool_back).crush == ()

    # Hot state with cooler backing keeps C16 stand-in
    p_sec_cool = conditions(xs, "hot", profile=cool_back)
    p_row_cool = row_conditions(rs, "hot", profile=cool_back)
    assert any(c == pytest.approx(sources.C16_IFB.value) for c in p_sec_cool.crush)
    assert any(c == pytest.approx(sources.C16_IFB.value) for c in p_row_cool.crush)

    # Hot state with entire wall above C16 ceiling drops C16 stand-in honestly (None)
    p_sec_hot = conditions(xs, "hot", profile=above_c16)
    p_row_hot = row_conditions(rs, "hot", profile=above_c16)
    assert all(c is None for c in p_sec_hot.crush)
    assert all(c is None for c in p_row_hot.crush)

    # Row crushing=False overrides profile crushing
    assert row_conditions(rs, "hot", crushing=False, profile=cool_back).crush == ()


def test_end_to_end_heat_to_statics_from_spec() -> None:
    def exact(v: float) -> Band:
        return Band(v, v, v)

    layer = LayerSpec("ifb-k23", "ifb-k23", None, exact(0.1143), None, None)
    wall_lin = LiningSpec(
        "walls", ("all",), exact(0.0), exact(0.6), exact(0.1143), (layer,), None, None
    )
    floor_lin = LiningSpec(
        "floor", ("floor",), exact(0.0), None, exact(0.1143), (layer,), None, None
    )
    roof_lin = LiningSpec("roof", ("roof",), exact(0.0), None, exact(0.1143), (layer,), None, None)
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=exact(0.6),
        width=Band(0.6, 0.7, nominal=0.65),
        diameter=None,
        sides=None,
        x_from=exact(0.0),
        x_centre=exact(0.3),
        y_centre=exact(0.0),
        z_floor=exact(0.0),
        z_top=exact(0.6),
        stations=(),
        floor_surface="flat",
        floor_thickness=exact(0.1143),
        floor_below=("legs",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("left", "left", exact(0.6)),),
        rise=exact(0.12),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    el = ElementsSpec(
        "el", (("chamber", "left"), ("chamber", "right")), None, exact(8000.0), exact(240.0), None,
        None, "kanthal-a1",
    )  # fmt: skip
    firing_spec = FiringSpec(
        ("none",), None, None, None, (TargetSpec("top", "chamber", "6", None, True),), (), (), ()
    )
    spec = KilnSpec(
        id="e2e-electric-vault",
        name="e2e-electric-vault",
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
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
        elements=(el,),
        oil_drips=(),
        firing=firing_spec,
        missing=(),
    )

    model = heat_model_from_spec(
        spec,
        HeatLoad(8.0, (-0.15, -0.15, 0.05), (0.15, 0.15, 0.35), 0.9, "e2e test load"),
        n_rays=2_000,
        seed=42,
    )
    firing = fi.fire(model, fi.MaxFire(), 1200.0, (), sample=300.0)
    assert firing.completed

    profiles = hot_profiles(model, firing, at="peak")
    res_unif = statics_from_spec(spec)
    res_grad = statics_from_spec(spec, profiles=profiles)

    assert res_unif.all_stand is True
    assert res_grad.all_stand is True
    assert (
        0.0
        < res_grad.numbers["ring thermal growth, hot"]
        < res_unif.numbers["ring thermal growth, hot"]
    )

    step_names = [s.name for s in res_grad.steps]
    assert "Through-thickness thermal profile (roof)" in step_names
    assert "Through-thickness thermal growth (ifb-k23)" in step_names
    assert "Through-thickness crushing limit (ifb-k23)" in step_names
    assert "Through-thickness thermal profile (left)" in step_names

    band_grad = statics_band_from_spec(spec, profiles=profiles)
    assert set(band_grad) == {"lo", "point", "hi"}
    assert (
        band_grad["lo"].numbers["ring thermal growth, hot"]
        < band_grad["hi"].numbers["ring thermal growth, hot"]
    )
