"""v2's target times (`heat/target.py`): the time at a steady input, and the input for a time,
found by Brent's method around whole firings, on a synthetic IFB 36 ft³ box kiln."""

from __future__ import annotations

import pytest

from kilndesigner.v2.heat import target as tg
from kilndesigner.v2.heat.from_spec import Load, heat_model_from_spec, rated_fuel_from_spec
from kilndesigner.v2.heat.zone import ZoneModel
from kilndesigner.v2.spec import (
    Band,
    BurnersSpec,
    ChamberSpec,
    FiringSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    RoofSpec,
)

pytestmark = [pytest.mark.slow, pytest.mark.geometry]
HOUR = 3600.0
IN = 0.0254
CUBE = 39.6 * IN
CONE_10 = 1285.0 + 273.15


def _exact(v: float) -> Band:
    return Band(v, v, v)


def _ifb_lining(name: str, faces: tuple[str, ...]) -> LiningSpec:
    t = 4.5 * IN
    return LiningSpec(
        name=name,
        faces=faces,
        z_from=_exact(0.0),
        z_to=_exact(CUBE),
        total_thickness=_exact(2.0 * t),
        layers=(
            LayerSpec("ifb-k26", "ifb-k26", None, _exact(t), None, None),
            LayerSpec("ifb-k23", "ifb-k23", None, _exact(t), None, None),
        ),
        backing_by=None,
        backing_part=None,
    )


def _w15_ifb_spec() -> KilnSpec:
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_exact(CUBE),
        width=_exact(CUBE),
        diameter=None,
        sides=None,
        x_from=_exact(0.0),
        x_centre=_exact(0.5 * CUBE),
        y_centre=_exact(0.0),
        z_floor=_exact(0.0),
        z_top=_exact(CUBE),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact(9.0 * IN),
        floor_below=("legs",),
        walls=(_ifb_lining("walls", ("all",)),),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=_ifb_lining("floor", ("floor",)),
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=_exact(CUBE),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(_ifb_lining("roof", ("roof",)),),
        crosses=None,
    )
    return KilnSpec(
        id="synth-w15-ifb",
        name="Synthetic 36 ft³ IFB box",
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
        fuels=(FuelSpec("natural-gas", "natural-gas", ("chamber",), None, None, None, None),),
        burners=(
            BurnersSpec(
                name="burners",
                fires="chamber",
                burner_type=None,
                count=_exact(10.0),
                rating=_exact(36_000 * 1055.05585 / 3600.0),
                pressure=None,
                ports=(),
                fuel="natural-gas",
                model=None,
            ),
        ),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(("up",), None, None, None, (), (), (), ()),
        missing=(),
    )


@pytest.fixture(scope="module")
def w15() -> tuple[ZoneModel, float]:
    spec = _w15_ifb_spec()
    load = Load(
        150.0,
        (-CUBE / 2 + 4.5 * IN, -CUBE / 2 + 4.5 * IN, 4.5 * IN),
        (CUBE / 2 - 4.5 * IN, CUBE / 2 - 4.5 * IN, 36 * IN),
        0.8,
        "TEST INPUT: 4.5 in clear of walls, 150 kg, eps 0.8",
    )
    m = heat_model_from_spec(spec, load, air_ratio=1.15, n_rays=2_000)
    rated = rated_fuel_from_spec(spec, m.products.fuel)
    assert rated is not None
    return m, rated


def test_more_input_is_sooner(w15: tuple[ZoneModel, float]) -> None:
    m, rated = w15
    slow = tg.time_at(m, rated, CONE_10, 12 * HOUR)
    fast = tg.time_at(m, 1.5 * rated, CONE_10, 12 * HOUR)
    assert slow is not None
    assert fast is not None
    assert fast < slow
    assert tg.time_at(m, 0.2 * rated, CONE_10, 4 * HOUR) is None


def test_the_input_for_a_time_gives_that_time(w15: tuple[ZoneModel, float]) -> None:
    """The input for cone 10 in 6 h (starting above) and 3 h (starting below), fired again,
    takes the target time to within 0.5 % (the solve stops at 0.2 % of the fuel rate's bracket)."""
    m, rated = w15
    r = tg.input_for(m, CONE_10, 6 * HOUR, rated)
    assert r.fuel < rated  # ten 36,000 BTU/hr burners do it in under 6 h
    t = tg.time_at(m, r.fuel, CONE_10, 12 * HOUR)
    assert t is not None
    assert t == pytest.approx(6 * HOUR, rel=0.005)
    assert r.steps[0].name == "The input for the time"
    assert r.firings >= 3

    r_fast = tg.input_for(m, CONE_10, 3 * HOUR, 0.4 * rated)
    assert r_fast.fuel > r.fuel
    t_fast = tg.time_at(m, r_fast.fuel, CONE_10, 9 * HOUR)
    assert t_fast is not None
    assert t_fast == pytest.approx(3 * HOUR, rel=0.005)


def test_targets_out_of_reach_are_refused(w15: tuple[ZoneModel, float]) -> None:
    m, rated = w15
    with pytest.raises(tg.TargetError, match="isn't reached"):
        tg.input_for(m, CONE_10, 0.5 * HOUR, rated, most=2.0)
    with pytest.raises(tg.TargetError, match="is reached in under"):
        tg.input_for(m, CONE_10, 11 * HOUR, rated, most=1.5)
