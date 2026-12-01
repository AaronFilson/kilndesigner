"""v2's ground (`heat/ground.py`): scikit-fem's axisymmetric soil under a floor, against the
survey's probe (`scratch/thermal-survey/soil_probe.py`, 1,548 nodes, consistent mass), the steady
disc (Incropera Table 4.1 case 10) and the semi-infinite slab; then coupled to a firing."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest

from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import ground as gr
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

IN = 0.0254
CUBE = 39.6 * IN
DISC = math.pi * 0.6**2  # the survey's D 1.2 m disc
# The survey's 2-D, the ground round the disc adiabatic: Q/(kΔT) in m (thermal-software.md §4.2)
SURVEY = {0.25: 39.12, 1.0: 20.37, 6.0: 9.49, 12.0: 7.27, 48.0: 4.70, 72.0: 4.25, 720.0: 2.98}


@pytest.fixture(scope="module")
def soil() -> gr.Ground:
    return gr.ground(DISC)


def test_the_step_response_is_the_surveys(soil: gr.Ground) -> None:
    """A 1 K step on the disc, dry soil (k 1, so W/K reads as Q/(kΔT) in m): within 1.5 % of the
    survey's finer mesh from 15 min to 30 days (this one is lumped and coarser, 700 nodes)."""
    got = gr.step_response(soil, [h * 3600 for h in SURVEY])
    for (h, want), q in zip(SURVEY.items(), got, strict=True):
        assert q == pytest.approx(want, rel=0.015), h


def test_early_and_late_limits(soil: gr.Ground) -> None:
    """Early the floor's middle is the semi-infinite slab, A k ΔT/√(παt), and the edge adds to it;
    late the steady disc, S = 2D on a half-space (Incropera case 10), a few per cent more in the
    finite 8 m domain (the survey's 2.541 m)."""
    alpha = gr.DRY.k / (gr.DRY.rho * gr.DRY.c)
    t = 900.0
    slab = DISC * gr.DRY.k / math.sqrt(math.pi * alpha * t)
    (q,) = gr.step_response(soil, [t])
    assert slab < q < 1.15 * slab
    s = gr.steady(soil)
    assert s == pytest.approx(2.541, rel=0.015)
    assert 1.0 < s / (2 * 1.2) < 1.08


def test_the_rows_hold_at_steady_state(soil: gr.Ground) -> None:
    """The DAE's rows vanish on the steady field, and the heat into the soil is its conductance."""
    k = soil.stiffness
    u = np.zeros(soil.nodes)
    u[soil.disc] = 1.0
    import scipy.sparse as sp
    import scipy.sparse.linalg as spla

    kff = sp.csc_matrix(k[soil.free][:, soil.free])
    solved: Any = spla.spsolve(kff, -(k[soil.free][:, soil.disc] @ np.ones(len(soil.disc))))
    u[soil.free] = np.asarray(solved)
    free = u[soil.free]
    assert np.abs(soil.rows(free, np.zeros(len(free)), 1.0, 0.0)).max() < 1e-9
    assert soil.into(free, 1.0, 0.0, 0.0) == pytest.approx(gr.steady(soil), rel=1e-9)
    assert soil.disc_capacity > 0
    assert soil.into(free, 1.0, 0.0, 1.0) - soil.into(free, 1.0, 0.0, 0.0) == pytest.approx(
        soil.disc_capacity
    )


def test_a_ground_too_small_is_refused() -> None:
    with pytest.raises(ValueError, match="four of the disc's radii"):
        gr.ground(DISC, extent=1.0)
    assert gr.DAMP.k == 1.5


def _exact(v: float) -> Band:
    return Band(v, v, v)


def _lining(name: str, faces: tuple[str, ...], mat: str, thick: float) -> LiningSpec:
    return LiningSpec(
        name=name,
        faces=faces,
        z_from=_exact(0.0),
        z_to=_exact(CUBE),
        total_thickness=_exact(thick),
        layers=(
            LayerSpec(
                material=mat, library=mat, mix=None, thickness=_exact(thick), role=None, bonded=None
            ),
        ),
        backing_by=None,
        backing_part=None,
    )


def _thin_floor_spec(on_ground: bool) -> KilnSpec:
    floor_t = 2.5 * IN
    wall_t = 9.0 * IN
    floor_lin = _lining("floor", ("floor",), "firebrick-medium-duty-smithfield", floor_t)
    wall_lin = _lining("walls", ("all",), "ifb-k23", wall_t)
    roof_lin = _lining("roof", ("roof",), "ifb-k23", wall_t)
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
        floor_thickness=_exact(floor_t),
        floor_below=("ground",) if on_ground else ("legs",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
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
        linings=(roof_lin,),
        crosses=None,
    )
    return KilnSpec(
        id=f"synth-ground-{int(on_ground)}",
        name="Synthetic thin-floor box",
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
                count=_exact(6.0),
                rating=_exact(36_000 * 1055.05585 / 3600.0),
                pressure=None,
                ports=(),
                fuel="natural-gas",
                model=None,
            ),
        ),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(("cross",), None, None, None, (), (), (), ()),
        missing=(),
    )


_LOAD = Load(
    150.0,
    (-CUBE / 2 + 4.5 * IN, -CUBE / 2 + 4.5 * IN, 4.5 * IN),
    (CUBE / 2 - 4.5 * IN, CUBE / 2 - 4.5 * IN, 36 * IN),
    0.8,
    "TEST INPUT: 4.5 in clear of walls, 150 kg, eps 0.8",
)


@pytest.mark.slow
@pytest.mark.geometry
def test_a_thin_floor_on_the_ground_fires() -> None:
    """A 36 ft³ box with a 2½ in dense floor, on the ground and on a stand: the coupled soil
    runs, the balance closes, and the floor on dry soil loses less than one hot underneath in
    still air over 20 h, so the setting ends hotter."""
    ends = {}
    for on in (False, True):
        spec = _thin_floor_spec(on)
        m = heat_model_from_spec(spec, _LOAD, air_ratio=1.0, n_rays=2_000)
        assert (m.ground is not None) == on
        rated = rated_fuel_from_spec(spec, m.products.fuel)
        assert rated is not None
        f = fi.fire(m, fi.FixedInput(rated), 20 * 3600.0, sample=1800.0)
        e = f.energy
        closure = e["fuel heat"] - e["flue"] - e["walls"] - e["setting"] - e["openings"]
        assert abs(closure) < 1e-9 * e["fuel heat"]
        ends[on] = f.t_setting[-1]
    assert ends[True] > ends[False] + 20


@pytest.mark.slow
@pytest.mark.geometry
def test_a_ground_needs_its_wall() -> None:
    m_off = heat_model_from_spec(_thin_floor_spec(False), _LOAD, air_ratio=1.0, n_rays=500)
    with pytest.raises(ValueError, match="a ground needs one wall"):
        ZoneModel(
            m_off.products,
            m_off.exchange,
            m_off.names,
            m_off.faces,
            m_off.settings,
            m_off.openings,
            m_off.gas,
            m_off.t_room,
            ground=gr.ground(1.0),
        )
    m_on = heat_model_from_spec(_thin_floor_spec(True), _LOAD, air_ratio=1.0, n_rays=500)
    with pytest.raises(ValueError, match="a ground needs one wall"):
        ZoneModel(
            m_on.products,
            m_on.exchange,
            m_on.names,
            m_on.faces,
            m_on.settings,
            m_on.openings,
            m_on.gas,
            m_on.t_room,
            ground=None,
        )
