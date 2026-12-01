"""v2's zones in series from pure `KilnSpec` (`heat/series.py`): chambers in a row and a tube
cut into segments as gas zones of one enclosure, the walls between chambers with a face in each,
and a staged firing with each chamber's stage time, modes, mouth opening, and carryover."""

from __future__ import annotations

from dataclasses import replace
from functools import cache
from typing import Literal

import numpy as np
import pytest

from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import series as se
from kilndesigner.v2.heat.from_spec import (
    HeatNotModelledError,
    Load,
    draft_path_from_spec,
    series_model_from_spec,
)
from kilndesigner.v2.heat.zone import ZoneModel
from kilndesigner.v2.spec import (
    Band,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    ElementsSpec,
    FireboxSpec,
    FiringSpec,
    FloorStretchSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OpeningSpec,
    RoofSpec,
    SpringingSpec,
    TargetSpec,
    WallSpec,
)
from kilndesigner.working import Step

pytestmark = [pytest.mark.slow, pytest.mark.geometry]
HOUR = 3600.0
CONE_10 = 1285.0 + 273.15
RED = 900.0 + 273.15


def _exact(v: float) -> Band:
    return Band(v, v, v)


def _brick_lining(
    name: str, faces: tuple[str, ...], mat: str = "ifb-k23", thick: float = 0.1143
) -> LiningSpec:
    return LiningSpec(
        name=name,
        faces=faces,
        z_from=_exact(0.0),
        z_to=_exact(0.9),
        total_thickness=_exact(thick),
        layers=(
            LayerSpec(
                material=mat, library=mat, mix=None, thickness=_exact(thick), role=None, bonded=None
            ),
        ),
        backing_by=None,
        backing_part=None,
    )


def _opening(
    name: str,
    role: str,
    host: str | None,
    face: str | None,
    joins: tuple[str, ...],
    *,
    width: float,
    height: float,
    count: float = 1.0,
    z_foot: float = 0.0,
) -> OpeningSpec:
    return OpeningSpec(
        name=name,
        role=role,
        also=(),
        host=host,
        face=face,
        joins=joins,
        shape="rectangle",
        width=_exact(width),
        height=_exact(height),
        length=None,
        diameter=None,
        area=None,
        total_area=None,
        count=_exact(count),
        x=None,
        y=None,
        z=None,
        z_point="foot",
        z_foot=_exact(z_foot),
        behaviour=None,
        closure=None,
        states=(),
        members=(),
    )


@cache
def _two_chamber_spec() -> KilnSpec:
    wall_lin = _brick_lining("walls", ("all",))
    floor_lin = _brick_lining("floor", ("floor",))
    roof_lin = _brick_lining("roof", ("roof",))
    bw_lin = _brick_lining("between", ("all",), thick=0.2286)

    len1, len2, w = 1.0, 1.0, 0.9
    t_bw = 0.2286
    x2_from = len1 + t_bw
    climb = 0.25
    z1 = 0.0
    z2 = x2_from * climb
    z1_end = z1 + len1 * climb

    ch1 = ChamberSpec(
        name="chamber-1",
        plan="rectangle",
        length=_exact(len1),
        width=_exact(w),
        diameter=None,
        sides=None,
        x_from=_exact(0.0),
        x_centre=_exact(0.5 * len1),
        y_centre=_exact(0.0),
        z_floor=_exact(z1),
        z_top=_exact(z1 + 0.9),
        stations=(),
        floor_surface="sloped",
        floor_thickness=_exact(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_stretches=(
            FloorStretchSpec("s1", _exact(0.0), _exact(len1), _exact(z1), _exact(z1_end), "sloped"),
        ),
        floor_lining=floor_lin,
    )
    ch2 = ChamberSpec(
        name="chamber-2",
        plan="rectangle",
        length=_exact(len2),
        width=_exact(w),
        diameter=None,
        sides=None,
        x_from=_exact(x2_from),
        x_centre=_exact(x2_from + 0.5 * len2),
        y_centre=_exact(0.0),
        z_floor=_exact(z2),
        z_top=_exact(z2 + 0.9),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf1 = RoofSpec(
        name="roof-1",
        over=("chamber-1",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("s", "left", _exact(z1 + 0.9)),),
        rise=_exact(0.18),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    rf2 = RoofSpec(
        name="roof-2",
        over=("chamber-2",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("s", "left", _exact(z2 + 0.9)),),
        rise=_exact(0.18),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    ops = (
        _opening(
            "front-air",
            "air-inlet",
            "firebox",
            "front",
            ("outside", "firebox"),
            width=0.25,
            height=0.25,
            count=2.0,
            z_foot=-0.2,
        ),
        _opening(
            "exit-2",
            "exit-flue",
            "chamber-2",
            "back",
            ("chamber-2", "chimney"),
            width=0.22,
            height=0.25,
            count=1.0,
            z_foot=z2,
        ),
        _opening(
            "flues-1-2",
            "flue",
            "wall-1-2",
            "back",
            ("chamber-1", "chamber-2"),
            width=0.15,
            height=0.25,
            count=3.0,
            z_foot=max(z1_end, z2) + 0.02,
        ),
        _opening(
            "side-2",
            "air-inlet",
            "chamber-2",
            "left",
            ("outside", "chamber-2"),
            width=0.20,
            height=0.20,
            count=2.0,
            z_foot=z2 + 0.1,
        ),
    )
    return KilnSpec(
        id="synth-two-chamber",
        name="Synthetic two-chamber",
        mode="user",
        climb=_exact(climb),
        chambers=(ch1, ch2),
        roofs=(rf1, rf2),
        walls=(WallSpec("wall-1-2", ("chamber-1", "chamber-2"), "across", _exact(t_bw), bw_lin),),
        fireboxes=(
            FireboxSpec(
                "firebox",
                ("chamber-1",),
                "main",
                "outside",
                None,
                (),
                "along",
                ("front",),
                _exact(0.6),
                _exact(0.5),
                None,
                _exact(0.4),
                None,
                None,
                None,
                _exact(-0.2),
                _exact(0.3),
                _exact(-0.15),
                None,
                None,
                (),
            ),
        ),
        openings=ops,
        bag_walls=(),
        flues=(),
        chimneys=(
            ChimneySpec(
                "chimney",
                "chamber-2",
                None,
                "beside",
                "uniform",
                _exact(z2),
                _exact(z2 + 4.0),
                _exact(4.0),
                (
                    ChimneySectionSpec(
                        "foot",
                        None,
                        "rectangle",
                        _exact(0.30),
                        _exact(0.30),
                        None,
                        None,
                        _exact(1.0),
                    ),
                ),
                (),
            ),
        ),
        dampers=(),
        restraints=(),
        fuels=(
            FuelSpec(
                "wood", "wood", ("chamber-1", "chamber-2"), _exact(0.12), _exact(19e6), None, None
            ),
        ),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(("climbing", "cross"), None, None, None, (), (), (), ()),
        missing=(),
    )


_LOADS_2 = (
    Load(25.0, (-0.3, -0.25, 0.30), (0.3, 0.25, 0.75), 0.8, "TEST INPUT: ch1"),
    Load(25.0, (-0.3, -0.25, 0.05), (0.3, 0.25, 0.70), 0.8, "TEST INPUT: ch2"),
)


@cache
def _two_chamber_model() -> ZoneModel:
    return series_model_from_spec(_two_chamber_spec(), _LOADS_2, air_ratio=1.0, n_rays=2_000)


@cache
def _stage2_path(mouth_open: float = 1.0) -> dr.Path:
    return draft_path_from_spec(_two_chamber_spec(), stage=1, mouth_open=mouth_open)


def test_two_chambers_in_a_row_fired_in_stages() -> None:
    """Two chambers in a row: the wall between them has a face in each; stoked in turn at a
    steady rate, the first chamber's gas preheats the second, whose stage is shorter; the
    stages' records join, and the energy balance closes over both."""
    m = _two_chamber_model()
    between = next(f for f in m.faces if f.back)
    assert (between.name, between.back, between.zone, between.back_zone) == (
        "back 1",
        "front 2",
        0,
        1,
    )
    rate = 40.0 / 3600.0
    stages = [se.Stage(i, fi.FixedInput(rate), CONE_10, 24 * HOUR) for i in (0, 1)]
    s = se.fire_stages(m, stages, sample=1800.0)
    first, second = s.times
    assert first is not None
    assert second is not None
    assert second < first
    assert s.total == pytest.approx(first + second)
    f = s.firing
    assert f.reached(CONE_10, 0) == pytest.approx(first, rel=1e-6)
    assert f.reached(CONE_10, 1) == pytest.approx(first + second, rel=1e-6)
    assert np.all(np.diff(f.times) > 0)
    e = f.energy
    closure = e["fuel heat"] - e["flue"] - e["walls"] - e["setting"] - e["openings"]
    assert abs(closure) < 1e-9 * e["fuel heat"]
    assert e["fuel kg"] == pytest.approx(rate * f.times[-1], rel=1e-6)
    assert s.steps[0].name == "The stages"
    assert se.stage_model(m, 1).burns == 1


def test_each_stage_at_max_fire_and_mouth_open_scaling() -> None:
    """Front chamber at MaxFire, then chamber 2 at MaxFire with mouth_open in {1.0, 0.5, 0.0}:
    closing the mouth retains more heat in chamber 1; all runs close energy cleanly."""
    m = _two_chamber_model()
    p_open = _stage2_path(1.0)
    assert se.stage_model(m, 1, p_open).path is p_open
    front_stage = se.Stage(0, fi.MaxFire(), RED, 15 * HOUR, m.path, 0, True, "front")
    target_c2 = 1150.0 + 273.15

    end_front_temps: dict[float, float] = {}
    labels: dict[float, str] = {}
    for frac in (1.0, 0.5, 0.0):
        st2 = se.Stage(1, fi.MaxFire(), target_c2, 15 * HOUR, p_open, mouth_open=frac)
        staged = se.fire_stages(m, [front_stage, st2], sample=1800.0, rtol=1e-4)
        assert staged.times[0] is not None
        assert staged.times[1] is not None
        assert staged.total is not None
        assert sum(staged.fuel) == pytest.approx(staged.firing.fuel_kg, rel=1e-9)
        assert np.allclose(staged.firing.lam, 1.0, atol=1e-3)
        e = staged.firing.energy
        closure = e["fuel heat"] - e["flue"] - e["walls"] - e["setting"] - e["openings"]
        assert abs(closure) < 1e-6 * e["fuel heat"]
        end_front_temps[frac] = float(staged.firing.t_settings[-1, 0])
        labels[frac] = staged.steps[0].value

    assert end_front_temps[1.0] < end_front_temps[0.5] < end_front_temps[0.0]
    assert "max fire on its draft" in labels[1.0]
    assert "the fire mouth 50% open" in labels[0.5]
    assert "the fire mouth shut" in labels[0.0]
    assert "the fire mouth open" in (staged.steps[0].note or "")


def test_a_tube_in_segments_cools_along_its_length() -> None:
    """A rectangular tube cut into four segments, the fire at its front: each segment's gas
    and setting cooler than the one before."""
    wall_lin = _brick_lining("walls", ("all",))
    floor_lin = _brick_lining("floor", ("floor",))
    roof_lin = _brick_lining("roof", ("roof",))
    length = 3.2
    tube = KilnSpec(
        id="synth-tube-4",
        name="Synthetic 4-segment tube",
        mode="user",
        climb=None,
        chambers=(
            ChamberSpec(
                name="chamber",
                plan="rectangle",
                length=_exact(length),
                width=_exact(0.8),
                diameter=None,
                sides=None,
                x_from=_exact(0.0),
                x_centre=_exact(0.5 * length),
                y_centre=_exact(0.0),
                z_floor=_exact(0.0),
                z_top=_exact(0.8),
                stations=(),
                floor_surface="flat",
                floor_thickness=_exact(0.1143),
                floor_below=("ground",),
                walls=(wall_lin,),
                within=(),
                holds="ware",
                volume=None,
                floor_lining=floor_lin,
            ),
        ),
        roofs=(
            RoofSpec(
                name="roof",
                over=("chamber",),
                form="flat",
                floor_of=None,
                profile=None,
                spans=None,
                springings=(),
                rise=None,
                z_crown=_exact(0.8),
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(roof_lin,),
                crosses=None,
            ),
        ),
        walls=(),
        fireboxes=(),
        openings=(),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=(),
        fuels=(FuelSpec("wood", "wood", ("chamber",), _exact(0.12), _exact(19e6), None, None),),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(("cross",), None, None, None, (), (), (), ()),
        missing=(),
    )
    seg_loads = [
        Load(15.0, (-1.5 + 0.8 * k, -0.25, 0.05), (-0.9 + 0.8 * k, 0.25, 0.65), 0.8, f"seg {k + 1}")
        for k in range(4)
    ]
    m = series_model_from_spec(tube, seg_loads, segments=4, air_ratio=1.0, n_rays=2_000)
    assert len(m.gas) == 4
    f = fi.fire(m, fi.FixedInput(30.0 / 3600.0), 4 * HOUR, sample=1800.0)
    assert np.all(np.diff(f.t_gases[-1]) < 0)
    assert np.all(np.diff(f.t_settings[-1]) < 0)


def test_ramps_schedule_short_target_and_layout_carryover() -> None:
    """A stage short of its target, a zone held by gas schedule, Ramp on both stoker and draft
    air, skipped preheated stage, and layout carryover across MaxFire and FixedInput."""
    m = _two_chamber_model()
    p1 = _stage2_path(1.0)

    # Short stage & zone held by gas schedule
    short = se.fire_stages(m, [se.Stage(0, fi.FixedInput(0.001), CONE_10, 600.0)], sample=300.0)
    assert short.times == (None,)
    assert short.total is None
    assert "not in" in short.steps[0].value

    pts = ((0.0, 500.0), (1800.0, 750.0))
    held_z1 = fi.fire(m, fi.Schedule("gas", pts, zone=1), 1800.0, sample=300.0)
    assert held_z1.t_gases[-1, 1] == pytest.approx(750.0, abs=0.01)

    # Ramp on stoker and draft air, skipped stage, Schedule stage, and MaxFire after FixedInput
    front = se.Stage(0, fi.MaxFire(), 650.0 + 273.15, 10 * HOUR, m.path, 0, True, "front")
    airs: tuple[Literal["stoker", "draft"], ...] = ("stoker", "draft")
    ramp_fuel: list[float] = []
    for air in airs:
        ramp = se.Stage(1, se.Ramp(1.5 * HOUR, air), 850.0 + 273.15, 0.0, p1)
        s_ramp = se.fire_stages(m, [front, ramp], sample=1800.0, rtol=1e-4)
        assert s_ramp.times[1] == pytest.approx(1.5 * HOUR, rel=1e-2)
        want_air = "the stoker's air" if air == "stoker" else "the draft's own air"
        assert f"held to a 1.5 h ramp, {want_air}" in s_ramp.steps[0].value
        ramp_fuel.append(s_ramp.fuel[1])
    assert ramp_fuel[1] > ramp_fuel[0]

    combo = se.fire_stages(
        m,
        [
            front,
            se.Stage(0, fi.FixedInput(0.01), 400.0, HOUR, p1),  # already past 400 K -> skipped
            se.Stage(
                1,
                fi.Schedule("gas", ((0.0, 1200.0), (0.5 * HOUR, 1250.0)), zone=1),
                1500.0,
                0.5 * HOUR,
                p1,
            ),
            se.Stage(1, fi.MaxFire(), 1500.0, 0.5 * HOUR, p1),
        ],
        sample=1800.0,
        rtol=1e-4,
    )
    assert combo.times[1] == 0.0
    assert combo.fuel[1] == 0.0
    assert combo.parts[1] is None
    assert "a schedule" in combo.steps[0].value
    assert combo.total is None

    # Electric segmented series covers empty lam branch in series._working
    el_tube = KilnSpec(
        id="synth-el-tube",
        name="Electric 2-segment tube",
        mode="user",
        climb=None,
        chambers=(
            ChamberSpec(
                name="chamber",
                plan="rectangle",
                length=_exact(2.0),
                width=_exact(0.8),
                diameter=None,
                sides=None,
                x_from=_exact(0.0),
                x_centre=_exact(1.0),
                y_centre=_exact(0.0),
                z_floor=_exact(0.0),
                z_top=_exact(0.8),
                stations=(),
                floor_surface="flat",
                floor_thickness=_exact(0.1143),
                floor_below=("legs",),
                walls=(_brick_lining("walls", ("all",)),),
                within=(),
                holds="ware",
                volume=None,
                floor_lining=_brick_lining("floor", ("floor",)),
            ),
        ),
        roofs=(
            RoofSpec(
                name="roof",
                over=("chamber",),
                form="flat",
                floor_of=None,
                profile=None,
                spans=None,
                springings=(),
                rise=None,
                z_crown=_exact(0.8),
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(_brick_lining("roof", ("roof",)),),
                crosses=None,
            ),
        ),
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
        elements=(
            ElementsSpec(
                "el",
                (("chamber", "left"),),
                None,
                _exact(8000.0),
                _exact(240.0),
                None,
                None,
                "kanthal-a1",
            ),
        ),
        oil_drips=(),
        firing=FiringSpec(
            ("none",),
            None,
            None,
            None,
            (TargetSpec("t", "chamber", "6", None, True),),
            (),
            (),
            (),
        ),
        missing=(),
    )
    m_el = series_model_from_spec(
        el_tube,
        [
            Load(10.0, (-0.9, -0.25, 0.05), (-0.1, 0.25, 0.5), 0.8, "s1"),
            Load(10.0, (0.1, -0.25, 0.05), (0.9, 0.25, 0.5), 0.8, "s2"),
        ],
        segments=2,
        n_rays=800,
    )
    s_el = se.fire_stages(m_el, [se.Stage(0, fi.MaxFire(), 600.0, 600.0)], sample=300.0)
    assert s_el.steps[0].inputs["λ"] == "not worked out"


def test_mouth_path_edge_cases_and_what_a_staged_firing_refuses() -> None:
    m = _two_chamber_model()
    p1 = _stage2_path(1.0)
    assert m.path is not None

    # Front_open=False sync, alt scaling, nested parallel inlets, prebuilt shut note, shut mouth
    shut_flag = se.Stage(1, fi.MaxFire(), 1400.0, HOUR, front_open=False)
    assert shut_flag.mouth_open == 0.0
    assert not shut_flag.front_open

    with_alt = replace(m.path, alt=m.path.elements)
    half_alt = se.stage_model(replace(m, path=with_alt), 1, mouth_open=0.5)
    assert half_alt.path is not None
    assert half_alt.path.alt is not None

    prebuilt_shut = replace(
        m.path,
        steps=(
            Step(
                name="The gas path", value="side", note="the front's intakes closed for the stage"
            ),
        ),
    )
    assert se.stage_model(m, 1, prebuilt_shut, front_open=False).path is prebuilt_shut
    assert se.stage_model(m, 1, mouth_open=0.0).path is None

    nested_front = dr.Path(
        (
            dr.Element(
                "boxes",
                "parallel",
                "room",
                parts=((dr.inlet("left", 0.02),), (dr.inlet("right", 0.02),)),
            ),
            dr.column("c", "chamber 1", 2.0),
            dr.outlet("o", "chamber 1", 0.04),
        ),
        m.t_room,
    )
    scaled_nested = se.stage_model(m, 1, nested_front, mouth_open=0.5)
    assert scaled_nested.path is not None
    assert scaled_nested.path.elements[0].parts[0][0].k == pytest.approx(2.0)

    # Validation errors on Stage, stage_model, fire_stages, fire, and series_model_from_spec
    for bad in (-0.1, 1.1):
        with pytest.raises(fi.FiringError, match="open fraction"):
            se.Stage(1, fi.MaxFire(), 1400.0, HOUR, mouth_open=bad)
        with pytest.raises(fi.FiringError, match="open fraction"):
            se.stage_model(m, 1, p1, mouth_open=bad)
    with pytest.raises(fi.FiringError, match="conflicts"):
        se.Stage(1, fi.MaxFire(), 1400.0, HOUR, front_open=False, mouth_open=0.5)
    with pytest.raises(fi.FiringError, match="conflicts"):
        se.stage_model(m, 1, p1, front_open=False, mouth_open=0.5)
    with pytest.raises(fi.FiringError, match="no chamber 3"):
        se.stage_model(m, 2)
    with pytest.raises(fi.FiringError, match="no gas zone 6"):
        se.stage_model(m, 0, burns=5)
    with pytest.raises(fi.FiringError, match="needs a stage"):
        se.fire_stages(m, [])
    with pytest.raises(fi.FiringError, match="every stage's chamber was at its target"):
        se.fire_stages(m, [se.Stage(0, fi.FixedInput(0.01), 200.0, HOUR)])
    with pytest.raises(fi.FiringError, match="carries on"):
        fi.fire(m, fi.FixedInput(0.01), 60.0, start=np.zeros(3))
    with pytest.raises(fi.FiringError, match="no setting 5 to hold"):
        fi.fire(m, fi.Schedule("setting", ((0.0, 300.0), (60.0, 310.0)), setting=4), 60.0)
    with pytest.raises(fi.FiringError, match="max fire needs the kiln's draft"):
        se.fire_stages(
            replace(m, path=None),
            [se.Stage(0, fi.FixedInput(0.01), RED, 600.0), se.Stage(1, fi.MaxFire(), RED, 600.0)],
            sample=300.0,
        )
    with pytest.raises(HeatNotModelledError, match="expected 2 loads"):
        series_model_from_spec(_two_chamber_spec(), _LOADS_2[:1], n_rays=500)
