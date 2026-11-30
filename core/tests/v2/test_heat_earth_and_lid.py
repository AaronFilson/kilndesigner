"""Tests for earth-backed/buried walls (`ground.py`, `walls.py`) and partial shard lids
(`partial_lid.py`) — V2-2 queued heat physics (`docs/planning/02-plan.md` lines 442–454).
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from numpy.typing import NDArray
from sksundae.ida import IDA  # pyright: ignore[reportMissingTypeStubs]

from kilndesigner.library import material
from kilndesigner.thermal.conductivity import Conductivity
from kilndesigner.thermal.surface import STEFAN_BOLTZMANN, StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import gas
from kilndesigner.v2.heat import ground as gr
from kilndesigner.v2.heat import partial_lid as pl
from kilndesigner.v2.heat import sources as src
from kilndesigner.v2.heat import walls as wl
from kilndesigner.v2.heat.zone import line

type Vector = NDArray[np.float64]

IN = 0.0254
ROOM = 294.15


def _porous_fireclay_layer(thickness: float) -> Layer:
    m = material("fireclay-brick-porous-norton")
    assert m.specific_heat is not None
    ts, cs = m.specific_heat.to_points()
    ts = (src.FIRED_CLAY_AT, *ts)
    cs = (src.FIRED_CLAY_CP.value, *cs)
    return Layer(
        m.id,
        thickness,
        m.k,
        si(parse_quantity(m.density), "kg/m**3"),
        HeatCapacity(ts, cs),
    )


def _run_wall(
    wall: wl.CellWall,
    t_end: float,
    t0: float,
    hot_temp: float,
) -> tuple[Vector, float, float, float]:
    """Integrate one ``CellWall`` on SUNDIALS IDA with its hot face held at ``hot_temp``.

    Returns ``(cells, t_out, heat_in_J, heat_out_J)``.
    """
    n = wall.cells
    idx_cells = slice(1, n + 1)
    idx_out = n + 1
    idx_qin = n + 2
    idx_qout = n + 3

    def res(_t: float, y: Vector, yp: Vector, r: Vector) -> None:
        th = float(y[0])
        cells = y[idx_cells]
        to = float(y[idx_out])
        q = wall.flows(th, cells, to)
        r[0] = th - hot_temp
        r[idx_cells] = wall.capacity(cells) * yp[idx_cells] - (q[:-1] - q[1:])
        r[idx_out] = q[-1] - wall.outer_loss(to)
        r[idx_qin] = yp[idx_qin] - q[0]
        r[idx_qout] = yp[idx_qout] - q[-1]

    y0 = np.full(n + 4, t0)
    y0[0] = hot_temp
    y0[idx_qin] = 0.0
    y0[idx_qout] = 0.0
    solver = IDA(
        res,
        algebraic_idx=[0, idx_out],
        calc_initcond="yp0",
        rtol=1e-7,
        atol=1e-6,
        max_num_steps=100_000,
    )
    sol = solver.solve(np.array([0.0, t_end]), y0, np.zeros(n + 4))
    assert sol.success, sol.message
    y_end = sol.y[-1]
    return y_end[idx_cells], float(y_end[idx_out]), float(y_end[idx_qin]), float(y_end[idx_qout])


# --- Earth-backed / buried wall conduction --------------------------------------------------------


def test_soil_diffusivity_penetration_and_conductance() -> None:
    """Checks against thermal-properties.md §8.3–8.5 (Holman eq. 4-12 & Incropera case 10)."""
    alpha = gr.soil_diffusivity(gr.DRY)
    assert alpha == pytest.approx(1.0 / (1500.0 * 1840.0))

    # 12 h -> ~0.125 m; 72 h -> ~0.306 m (thermal-properties.md §8.3)
    d_12h = gr.penetration_depth(gr.DRY, 12 * 3600.0)
    d_72h = gr.penetration_depth(gr.DRY, 72 * 3600.0)
    assert d_12h == pytest.approx(math.sqrt(alpha * 12 * 3600.0))
    assert 0.12 < d_12h < 0.13
    assert 0.30 < d_72h < 0.32

    # Transient semi-infinite conductance k / sqrt(pi * alpha * t)
    h_12h = gr.earth_conductance(gr.DRY, 12 * 3600.0)
    assert h_12h == pytest.approx(gr.DRY.k / math.sqrt(math.pi * alpha * 12 * 3600.0))
    assert h_12h == pytest.approx(4.51, abs=0.05)

    # With area = 1 m^2: transient dominates at 12 h; steady disc (2.257 W/m^2K) dominates at 72 h
    assert gr.earth_conductance(gr.DRY, 12 * 3600.0, area=1.0) == pytest.approx(h_12h)
    d_eq = math.sqrt(4.0 / math.pi)
    h_steady = 8.0 * gr.DRY.k / (math.pi * d_eq)
    assert gr.earth_conductance(gr.DRY, 72 * 3600.0, area=1.0) == pytest.approx(h_steady)


def test_buried_wall_outside_blends_earth_and_air() -> None:
    """Half-buried (Tamba), fully buried (anagama-hole), and unburied wall boundaries."""
    air_surf = StillAirSurface("vertical", 1.0, 0.9)
    duration = 50 * 3600.0  # Tamba: ~36 h firebox + 14–18 h side-stoking

    out_air = gr.buried_wall_outside(duration, buried_share=0.0, air_surface=air_surf)
    assert out_air.kind == "air"
    assert out_air.surface is air_surf
    assert len(out_air.steps) == 1

    out_half = gr.buried_wall_outside(
        duration,
        buried_share=gr.buried_fraction(0.5, 1.0),
        soil=gr.DRY,
        air_surface=air_surf,
        t_ambient=ROOM,
    )
    assert out_half.kind == "earth"
    assert isinstance(out_half.surface, gr.BuriedWallSurface)
    h_earth = gr.earth_conductance(gr.DRY, duration)
    h_air = air_surf.coefficient(450.0, ROOM)
    assert out_half.surface.coefficient(450.0, ROOM) == pytest.approx(0.5 * h_earth + 0.5 * h_air)
    assert h_earth < out_half.surface.coefficient(450.0, ROOM) < h_air
    assert "Holman" in (out_half.steps[0].reference or "")

    out_full = gr.buried_wall_outside(
        duration, buried_share=1.0, soil=gr.DAMP, t_ambient=ROOM, area=20.0
    )
    assert out_full.kind == "earth"
    assert isinstance(out_full.surface, gr.BuriedWallSurface)
    assert out_full.surface.coefficient(450.0, ROOM) == pytest.approx(
        gr.earth_conductance(gr.DAMP, duration, area=20.0)
    )
    assert "area" in out_full.steps[0].inputs


def test_tamba_and_anagama_earth_walls_in_transient_ida() -> None:
    """Comparing 0 % (room air), 50 % (Tamba half-buried), and 100 % (anagama-hole) on IDA:
    more earth backing keeps the outer face hotter and cuts total heat loss while conserving energy.
    """
    duration = 50 * 3600.0
    # Tamba tatami brick ~3.5 in (scaled 2.5–4.5 in in tamba.yaml), porous fireclay surrogate
    layers = (_porous_fireclay_layer(3.5 * IN),)
    area_fn = wl.linear_area(10.0, 11.0, 3.5 * IN)
    air_surf = StillAirSurface("vertical", 1.0, 0.9)

    results: dict[float, tuple[float, float]] = {}
    for share in (0.0, 0.5, 1.0):
        wall = wl.earth_wall(
            f"vault-{share:.1f}",
            layers,
            area_fn,
            duration=duration,
            buried_share=share,
            soil=gr.DRY,
            air_surface=air_surf if share < 1.0 else None,
            t_ambient=ROOM,
        )
        assert len(wall.steps) == 2
        cells, t_out, q_in, q_out = _run_wall(wall, duration, ROOM, hot_temp=1273.15)
        stored = wall.stored(cells, ROOM)
        assert q_in == pytest.approx(stored + q_out, rel=1e-4)
        results[share] = (t_out, q_out)

    # More soil contact -> hotter outer face, less total heat lost over the firing
    assert results[0.0][0] < results[0.5][0] < results[1.0][0]
    assert results[0.0][1] > results[0.5][1] > results[1.0][1]


def test_split_buried_wall_conserves_area_and_splits_parallel_paths() -> None:
    """Splitting a half-buried wall gives two parallel CellWalls whose areas sum to area(x),
    with independent outer face temperatures (buried face hotter than air-exposed face).
    """
    duration = 50 * 3600.0
    layers = (_porous_fireclay_layer(3.5 * IN),)
    area_fn = wl.linear_area(10.0, 11.0, 3.5 * IN)
    air_surf = StillAirSurface("vertical", 1.0, 0.9)

    pair = wl.split_buried_wall(
        "tamba-vault",
        layers,
        area_fn,
        duration=duration,
        buried_share=0.5,
        air_surface=air_surf,
        t_ambient=ROOM,
    )
    assert len(pair) == 2
    w_earth, w_air = pair
    assert w_earth.outside.kind == "earth"
    assert w_air.outside.kind == "air"
    assert w_earth.area_in + w_air.area_in == pytest.approx(10.0)
    assert w_earth.area_out + w_air.area_out == pytest.approx(11.0)

    _, t_earth, _, q_earth = _run_wall(w_earth, duration, ROOM, hot_temp=1273.15)
    _, t_air, _, q_air = _run_wall(w_air, duration, ROOM, hot_temp=1273.15)
    assert t_earth > t_air
    assert q_earth < q_air

    # Blended single wall vs split parallel walls: blended slightly overpredicts loss (Jensen)
    blended = wl.earth_wall(
        "tamba-blended", layers, area_fn, duration, buried_share=0.5, air_surface=air_surf
    )
    _, _, _, q_blended = _run_wall(blended, duration, ROOM, hot_temp=1273.15)
    assert q_blended > q_earth + q_air

    only_earth = wl.split_buried_wall("anagama", layers, area_fn, duration, buried_share=1.0)
    assert len(only_earth) == 1
    assert only_earth[0].outside.kind == "earth"

    only_air = wl.split_buried_wall(
        "exposed", layers, area_fn, duration, buried_share=0.0, air_surface=air_surf
    )
    assert len(only_air) == 1
    assert only_air[0].outside.kind == "air"


def test_earth_boundary_validation_errors() -> None:
    bad_soil = gr.Soil(0.0, 1500.0, 1840.0, "bad")
    with pytest.raises(ValueError, match="positive"):
        gr.soil_diffusivity(bad_soil)
    with pytest.raises(ValueError, match="positive"):
        gr.penetration_depth(gr.DRY, 0.0)
    with pytest.raises(ValueError, match="positive"):
        gr.earth_conductance(gr.DRY, -10.0)
    with pytest.raises(ValueError, match="positive"):
        gr.earth_conductance(gr.DRY, 3600.0, area=0.0)
    with pytest.raises(ValueError, match="wall_height"):
        gr.buried_fraction(0.5, 0.0)
    with pytest.raises(ValueError, match="buried_height"):
        gr.buried_fraction(1.2, 1.0)
    with pytest.raises(ValueError, match="buried_share"):
        gr.BuriedWallSurface(1.5, gr.EarthSurface(gr.DRY, 3600.0))
    with pytest.raises(ValueError, match="air surface"):
        gr.BuriedWallSurface(0.5, gr.EarthSurface(gr.DRY, 3600.0), air=None)
    with pytest.raises(ValueError, match="buried_share"):
        gr.buried_wall_outside(3600.0, buried_share=-0.1)
    with pytest.raises(ValueError, match="air_surface"):
        gr.buried_wall_outside(3600.0, buried_share=0.5, air_surface=None)

    def unit(_x: float) -> float:
        return 1.0

    with pytest.raises(ValueError, match="buried_share"):
        wl.split_buried_wall("x", (_porous_fireclay_layer(0.1),), unit, 3600.0, 1.1)
    with pytest.raises(ValueError, match="air_surface"):
        wl.split_buried_wall("x", (_porous_fireclay_layer(0.1),), unit, 3600.0, 0.5)


# --- Open-top partial shard lid -------------------------------------------------------------------


def test_singh_partial_shard_lid_geometry_properties_and_working() -> None:
    """Singh's 5 ft round open top with 3 in shards covering 80 % (`singh-lowfire.yaml`)."""
    d_in = 5.0 * 12.0 * IN
    open_area = math.pi * (d_in / 2.0) ** 2
    lid = pl.partial_lid(open_area, cover_share=0.80, thickness=3.0 * IN, t_ambient=ROOM)

    assert lid.covered_area == pytest.approx(0.80 * open_area)
    assert lid.exhaust_area == pytest.approx(0.20 * open_area)
    assert lid.exhaust_share == pytest.approx(0.20)
    assert lid.wall.area_in == pytest.approx(lid.covered_area)
    assert lid.wall.area_out == pytest.approx(lid.covered_area)
    assert lid.face.wall is lid.wall
    assert lid.exhaust.kind == "room"
    assert lid.material_id == pl.DEFAULT_SHARD_MATERIAL
    assert len(lid.steps) == 2
    assert "80%" in lid.steps[0].value
    assert "Norton" in (lid.steps[1].note or "")


def test_partial_lid_exchange_radiation_convection_and_void_scaling() -> None:
    """Verify radiative/convective exchange methods, void_fraction scaling, and full cover."""
    open_area = 1.80
    lid = pl.partial_lid(open_area, cover_share=0.80, thickness=3.0 * IN, t_ambient=ROOM)
    t_gas = 1350.0
    t_hot = 1280.0
    t_out = 480.0

    ex = lid.exchange(t_gas, t_hot, t_out, height=1.524)
    eps_hot = float(lid.emissivity(np.array([t_hot]))[0])
    assert ex.q_cover_rad == pytest.approx(
        eps_hot * lid.covered_area * STEFAN_BOLTZMANN * (t_gas**4 - t_hot**4)
    )
    assert ex.q_exhaust_rad == pytest.approx(
        lid.exhaust_area * STEFAN_BOLTZMANN * (t_gas**4 - ROOM**4)
    )
    assert ex.q_cover_conv == pytest.approx(lid.cover_convection(t_gas, t_hot, height=1.524))
    assert ex.q_cover_in == pytest.approx(ex.q_cover_rad + ex.q_cover_conv)
    assert ex.q_cover_out == pytest.approx(lid.cover_outer_loss(t_out))
    assert ex.q_total_loss == pytest.approx(ex.q_cover_out + ex.q_exhaust_rad)
    assert ex.h_cover_in > 0.0
    assert ex.h_cover_out > 0.0

    # Forced convection floor and explicit combustion Products
    wood = gas.wood(0.12, src.WOOD_NET_DRY.value)
    prod = gas.products(wood, 1.1, ROOM)
    h_prod = lid.cover_convection_h(t_gas, t_hot, height=1.524, products=prod, forced_h=25.0)
    assert h_prod == 25.0

    # Void fraction scales density and conductivity linearly, leaving cp untouched
    lid_void = pl.partial_lid(open_area, 0.80, 3.0 * IN, void_fraction=0.30)
    assert lid_void.wall.layers[0].density == pytest.approx(0.70 * lid.wall.layers[0].density)
    assert lid_void.wall.layers[0].conductivity.k(1000.0) == pytest.approx(
        0.70 * lid.wall.layers[0].conductivity.k(1000.0)
    )

    # Custom layer + custom emissivity + characteristic_length + cover_share=1.0
    custom = Layer(
        "custom-shard", 0.05, Conductivity.constant(0.8), 1600.0, HeatCapacity.constant(900.0)
    )
    lid_custom = pl.partial_lid(
        open_area,
        cover_share=1.0,
        thickness=0.05,
        layer=custom,
        void_fraction=0.25,
        emissivity=line("dense-low"),
        outer_emissivity=line("dense-low"),
        characteristic_length=0.4,
    )
    assert lid_custom.exhaust_radiation(t_gas) == 0.0
    assert lid_custom.wall.layers[0].density == pytest.approx(1200.0)
    assert lid_custom.characteristic_length == 0.4

    lid_custom_solid = pl.partial_lid(open_area, cover_share=0.8, thickness=0.05, layer=custom)
    assert lid_custom_solid.wall.layers[0].density == pytest.approx(1600.0)

    # Library material that is not dense_firebrick (building-brick-common)
    lid_red = pl.partial_lid(
        open_area, cover_share=0.8, thickness=3.0 * IN, material_id="building-brick-common"
    )
    assert lid_red.wall.layers[0].density == pytest.approx(1600.0)


def test_partial_lid_transient_reduces_loss_vs_uncovered_open_top() -> None:
    """Integrating the 3 in shard shield on IDA over Singh's 7 h firing conserves energy and
    loses far less than an uncovered open top of the same area.
    """
    d_in = 5.0 * 12.0 * IN
    open_area = math.pi * (d_in / 2.0) ** 2
    lid = pl.partial_lid(open_area, cover_share=0.80, thickness=3.0 * IN, t_ambient=ROOM)

    t_chamber = 1350.0  # ~1077 °C (below Singh's 2100 °F / 1149 °C top bound)
    cells, t_out, q_in, q_out = _run_wall(lid.wall, 7 * 3600.0, ROOM, hot_temp=t_chamber)
    stored = lid.wall.stored(cells, ROOM)
    assert q_in == pytest.approx(stored + q_out, rel=1e-4)
    assert ROOM < t_out < t_chamber

    # Instantaneous rate of loss with 80 % shard cover vs completely uncovered open top
    q_loss_partial = lid.cover_outer_loss(t_out) + lid.exhaust_radiation(t_chamber)
    q_loss_uncovered = open_area * STEFAN_BOLTZMANN * (t_chamber**4 - ROOM**4)
    assert q_loss_partial < 0.30 * q_loss_uncovered


def test_partial_lid_validation_errors() -> None:
    with pytest.raises(ValueError, match="open_area"):
        pl.partial_lid(0.0, 0.8, 0.05)
    with pytest.raises(ValueError, match="cover_share"):
        pl.partial_lid(1.0, 0.0, 0.05)
    with pytest.raises(ValueError, match="cover_share"):
        pl.partial_lid(1.0, 1.2, 0.05)
    with pytest.raises(ValueError, match="thickness"):
        pl.partial_lid(1.0, 0.8, 0.0)
    with pytest.raises(ValueError, match="void_fraction"):
        pl.partial_lid(1.0, 0.8, 0.05, void_fraction=-0.1)
    with pytest.raises(ValueError, match="void_fraction"):
        pl.partial_lid(1.0, 0.8, 0.05, void_fraction=1.0)
    with pytest.raises(ValueError, match="characteristic_length"):
        pl.partial_lid(1.0, 0.8, 0.05, characteristic_length=0.0)
    with pytest.raises(ValueError, match="specific heat"):
        pl.partial_lid(1.0, 0.8, 0.05, material_id="mizzou-castable-plus")
