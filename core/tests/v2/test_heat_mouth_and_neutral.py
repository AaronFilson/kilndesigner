"""Tests for neutral plane & outflow reporting (`draft.py`) and per-stage fire-mouth open
fraction & front-chamber cooling (`series.py`, `zone.py`)."""

from __future__ import annotations

from dataclasses import replace
from functools import cache
from pathlib import Path

import loads
import numpy as np
import path_inputs as pi
import pytest

from kilndesigner.designfile import load_design
from kilndesigner.model import PlacedHole, Port
from kilndesigner.units import Q_
from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import draft_kiln as dk
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import gas
from kilndesigner.v2.heat import kiln as hk
from kilndesigner.v2.heat import series as se
from kilndesigner.v2.heat.air import burnt
from kilndesigner.v2.heat.zone import Balance, ZoneModel
from kilndesigner.working import Step

ROOT = Path(__file__).resolve().parents[3]
OLSEN = ROOT / "examples" / "olsen"
IN = 0.0254
HOUR = 3600.0
ROOM = (70 - 32) / 1.8 + 273.15
WOOD_FUEL = gas.wood(0.12, 19e6)
WOOD = gas.products(WOOD_FUEL, 1.0, ROOM)
WOOD_HK = hk.Wood(0.12, 19e6, "TEST INPUT: air-dried 12 %, 19 MJ/kg")


# --- Neutral plane & outflow reporting (draft.py) -----------------------------------------------


def test_neutral_plane_matches_closed_form_hydrostatics() -> None:
    """Inlet at z=0, hot column H, outlet at z=H: Δp(0+) = −Δp_in and Δp(H−) = +Δp_out, so
    the neutral plane lies at z = Δp_in / ((ρ_room − ρ_gas)·g); throttling the inlet raises it,
    excessive flow removes it, and Sequence[float] / Mapping / prod=None all work."""
    h, a_in, a_out, t = 4.0, 0.04, 0.06, 1200.0
    path = dr.Path(
        (
            dr.inlet(dr.INTAKE, a_in),
            dr.column("stack", "chimney", h),
            dr.outlet("top", "chimney", a_out),
        ),
        ROOM,
    )
    temps = {"chimney": t}
    d = dr.draw(path, temps, WOOD)
    rho_g = WOOD.props(t)[0]
    dp_in = dr.SHARP_ENTRANCE * path.room_density * (d.air / (path.room_density * a_in)) ** 2 / 2
    want = dp_in / ((path.room_density - rho_g) * dr.G)

    assert 0.0 < want < h
    assert d.neutral_plane == pytest.approx(want, rel=1e-9)
    assert d.outflows == ()
    assert d.steps == ()
    assert dr.neutral_plane(path, temps, d.air, WOOD) == pytest.approx(want, rel=1e-9)
    assert dr.neutral_plane(path, [t], d.air, WOOD) == pytest.approx(want, rel=1e-9)
    assert dr.neutral_plane(path, [t], d.air, WOOD, z0=1.5) == pytest.approx(want + 1.5, rel=1e-9)

    # Throttling the inlet increases Δp_in and raises the neutral plane toward the top
    throttled = path.opened(0.5)
    d_half = dr.draw(throttled, temps, WOOD)
    assert d_half.neutral_plane is not None
    assert d_half.neutral_plane > want

    # Excessive forced flow keeps internal pressure below ambient everywhere -> None
    assert dr.neutral_plane(path, temps, 5.0 * d.air, WOOD) is None
    # Zero flow on a hot open column puts the neutral plane at the bottom opening (z0)
    assert dr.neutral_plane(path, temps, 0.0, WOOD) == pytest.approx(0.0)

    # prod=None fallback (ideal-gas density + Sutherland/air viscosity) for both T<=1000 and T>1000
    assert dr.neutral_plane(path, [800.0], 0.05) is not None
    assert dr.neutral_plane(path, [1400.0], 0.05, fuel=0.002) is not None


def test_neutral_plane_edge_cases_and_alias_sequences() -> None:
    """Negative buoyancy, empty paths, aliased zone sequences, and mismatched sequence length."""
    empty = dr.Path((), ROOM)
    assert dr.neutral_plane(empty, [], 0.0) is None

    down = dr.Path(
        (
            dr.inlet("in", 0.05),
            dr.column("down", "chimney", -2.0),
            dr.outlet("out", "chimney", 0.05),
        ),
        ROOM,
    )
    d_down = dr.draw(down, {"chimney": 1200.0}, WOOD)
    assert d_down.air == 0.0
    assert dr.neutral_plane(down, [1200.0], 0.05, WOOD) is None

    aliased = dr.Path(
        (
            dr.inlet("in", 0.04),
            dr.column("c", "chamber", 2.0),
            dr.column("s", "stack", 2.0),
            dr.outlet("top", "stack", 0.06),
        ),
        ROOM,
        alias=(("stack", "chamber"),),
    )
    z_both = dr.neutral_plane(aliased, [1200.0, 1200.0], 0.05, WOOD)
    z_prim = dr.neutral_plane(aliased, [1200.0], 0.05, WOOD)
    assert z_both == pytest.approx(z_prim)
    with pytest.raises(ValueError, match="expected 2 temperatures"):
        dr.neutral_plane(aliased, [1200.0, 1200.0, 1200.0], 0.05, WOOD)


def test_outflow_openings_sequential_and_parallel() -> None:
    """Openings sitting above the neutral plane where Δp > 0 are identified explicitly with
    height, overpressure, and area; diverging parallel exits also report neutral plane."""
    seq_path = dr.Path(
        (
            dr.inlet("lower intake", 0.08),
            dr.column("lower", "chamber", 2.5),
            dr.inlet("upper peep", 0.01),
            dr.column("upper", "chimney", 1.5),
            dr.outlet("top", "chimney", 0.04),
        ),
        ROOM,
    )
    temps = {"chamber": 1300.0, "chimney": 1100.0}
    d_seq = dr.draw(seq_path, temps, WOOD)
    assert d_seq.neutral_plane is not None
    assert d_seq.neutral_plane < 2.5
    assert len(d_seq.outflows) == 1
    out = d_seq.outflows[0]
    assert out.name == "upper peep"
    assert out.height == pytest.approx(2.5)
    assert out.pressure > 0.0
    assert out.area == pytest.approx(0.01)
    assert dr.outflow_openings(seq_path, temps, d_seq.air, WOOD) == d_seq.outflows
    assert d_seq.steps[0].name == "Outflow above the neutral plane"

    div_path = dr.Path(
        (
            dr.inlet("in", 0.04),
            dr.Element(
                "exits",
                "parallel",
                "chimney",
                parts=(
                    (dr.column("c1", "chimney", 4.0), dr.outlet("o1", "chimney", 0.03)),
                    (dr.column("c2", "chimney", 3.0), dr.outlet("o2", "chimney", 0.03)),
                ),
            ),
        ),
        ROOM,
    )
    d_div = dr.draw(div_path, {"chimney": 1200.0}, WOOD)
    assert d_div.neutral_plane is not None
    assert 0.0 < d_div.neutral_plane < 4.0
    assert dr.neutral_plane(div_path, [1200.0], d_div.air, WOOD) == pytest.approx(
        d_div.neutral_plane
    )


def test_tamba_high_side_inlet_reports_outflow_above_neutral_plane() -> None:
    """Tamba's chamber 3 stoke holes left open as air inlets (32 in up) sit above the neutral
    plane: draw() preserves shares == 0.0 and explicitly reports the outflow opening and Step."""
    k = load_design(OLSEN / "tamba.yaml")
    holes = [h for h in (k.stoke_holes or []) if h.chamber == 3]
    v = k.model_copy(update={"air_inlets": holes})
    opened = dk.kiln_path(v, inputs=pi.inputs("tamba", stage=2))
    temps = dict.fromkeys(("firebox", "chamber", "chimney", *opened.zones), 1300 + 273.15)
    d = dr.draw(opened, temps, WOOD)
    assert d.shares[0][1][1] == 0.0
    assert len(d.outflows) == 1
    assert "chamber 3" in d.outflows[0].name
    assert d.outflows[0].pressure > 0.0
    assert d.steps
    assert d.steps[0].name == "Outflow above the neutral plane"
    assert dr.outflow_openings(opened, temps, d.air, WOOD) == d.outflows

    # Zero flow also flags the elevated branch as an outflow
    zero_out = dr.outflow_openings(opened, temps, 0.0, WOOD)
    assert len(zero_out) == 1
    assert zero_out[0].pressure > 0.0

    # Nested parallel side inlets at two heights are both reported if above the neutral plane
    assert holes[0].up is not None
    two_holes = [
        holes[0],
        holes[0].model_copy(update={"up": holes[0].up * 1.1}),
    ]
    v2 = k.model_copy(update={"air_inlets": two_holes})
    opened2 = dk.kiln_path(v2, inputs=pi.inputs("tamba", stage=2))
    d2 = dr.draw(opened2, temps, WOOD)
    assert len(d2.outflows) == 2
    assert all(o.pressure > 0.0 for o in d2.outflows)


# --- Per-stage mouth_open & front-chamber cooling (series.py, zone.py) --------------------------


@cache
def _two_chamber_with_side() -> tuple[ZoneModel, dr.Path]:
    """Olsen's two-chamber kiln with a side air inlet on chamber 2 so open, half-open, and shut
    fire-mouth states are all draft-driven."""
    k = loads.design("olsen-two-chamber")
    side = PlacedHole(
        port=Port(width=Q_(12, "in"), height=Q_(12, "in")),
        wall="left",
        chamber=2,
        up=Q_(6, "in"),
    )
    k_side = k.model_copy(update={"air_inlets": [side]})
    inputs = pi.inputs("olsen-two-chamber")
    m = hk.heat_model(
        k_side,
        loads.loads("olsen-two-chamber", "mid"),
        1.0,
        WOOD_HK,
        n_rays=2_000,
        path=True,
        path_inputs=inputs,
    )
    p1 = dk.kiln_path(k_side, inputs=pi.inputs("olsen-two-chamber", stage=1, front_open=True))
    return m, p1


def test_stage_and_model_mouth_open_validation_and_area_scaling() -> None:
    """mouth_open validates [0, 1], syncs cleanly with front_open, and scales front intake area
    while leaving side inlets unscaled."""
    m, p1 = _two_chamber_with_side()
    assert se.Stage(0, fi.MaxFire(), 1200.0, HOUR).mouth_open == 1.0
    shut_flag = se.Stage(1, fi.MaxFire(), 1400.0, HOUR, front_open=False)
    assert shut_flag.mouth_open == 0.0
    assert not shut_flag.front_open
    shut_frac = se.Stage(1, fi.MaxFire(), 1400.0, HOUR, mouth_open=0.0)
    assert shut_frac.mouth_open == 0.0
    assert not shut_frac.front_open
    half = se.Stage(1, fi.MaxFire(), 1400.0, HOUR, mouth_open=0.5)
    assert half.mouth_open == 0.5
    assert half.front_open

    for bad in (-0.1, 1.1):
        with pytest.raises(fi.FiringError, match="open fraction"):
            se.Stage(1, fi.MaxFire(), 1400.0, HOUR, mouth_open=bad)
        with pytest.raises(fi.FiringError, match="open fraction"):
            se.stage_model(m, 1, p1, mouth_open=bad)
        with pytest.raises(ValueError, match="open fraction"):
            replace(m, mouth_open=bad)
    with pytest.raises(fi.FiringError, match="conflicts"):
        se.Stage(1, fi.MaxFire(), 1400.0, HOUR, front_open=False, mouth_open=0.5)
    with pytest.raises(fi.FiringError, match="conflicts"):
        se.stage_model(m, 1, p1, front_open=False, mouth_open=0.5)
    with pytest.raises(fi.FiringError, match="no gas zone 99"):
        se.stage_model(m, 1, burns=98)

    # Front-only path (including alt band + nested parallel fireboxes) scales k by 1 / mouth_open**2
    assert m.path is not None
    with_alt = replace(m.path, alt=m.path.elements)
    half_front = se.stage_model(replace(m, path=with_alt), 1, mouth_open=0.5)
    assert half_front.path is not None
    assert half_front.path.elements[0].k == pytest.approx(m.path.elements[0].k * 4.0)
    assert half_front.path.alt is not None
    assert half_front.path.alt[0].k == pytest.approx(m.path.elements[0].k * 4.0)
    shut_front = se.stage_model(m, 1, mouth_open=0.0)
    assert shut_front.path is None
    assert shut_front.enters == 2
    prebuilt_shut = replace(
        m.path,
        steps=(
            Step(
                name="The gas path", value="side", note="the front's intakes closed for the stage"
            ),
        ),
    )
    assert se.stage_model(m, 1, prebuilt_shut, front_open=False).path is prebuilt_shut

    nested_front = dr.Path(
        (
            dr.Element(
                "boxes",
                "parallel",
                "room",
                parts=(
                    (dr.inlet("left", 0.02),),
                    (dr.inlet("right", 0.02),),
                ),
            ),
            dr.column("c", "chamber", 2.0),
            dr.outlet("o", "chamber", 0.04),
        ),
        ROOM,
    )
    scaled_nested = se.stage_model(m, 1, nested_front, mouth_open=0.5)
    assert scaled_nested.path is not None
    assert scaled_nested.path.elements[0].parts[0][0].k == pytest.approx(2.0)
    assert scaled_nested.path.elements[0].parts[1][0].k == pytest.approx(2.0)

    # Parallel path [front, side]: mouth_open=0.5 scales front branch only; 0.0 keeps side only
    m_open = se.stage_model(m, 1, p1, mouth_open=1.0)
    m_half = se.stage_model(m, 1, p1, mouth_open=0.5)
    m_shut = se.stage_model(m, 1, p1, mouth_open=0.0)
    assert m_half.path is not None
    assert m_shut.path is not None
    temps = {"firebox": 1000.0, "chamber 1": 1200.0, "chamber 2": 1400.0, "stack": 1100.0}
    d_open = dr.draw(m_open.path, temps, WOOD)  # type: ignore[arg-type]
    d_half = dr.draw(m_half.path, temps, WOOD)
    d_shut = dr.draw(m_shut.path, temps, WOOD)
    assert m_half.path.elements[0].parts[1] == p1.elements[0].parts[1]
    front_open = d_open.shares[0][1][0] / d_open.air
    front_half = d_half.shares[0][1][0] / d_half.air
    assert 0.0 < front_half < front_open < 1.0
    assert m_shut.enters == 2
    assert d_shut.air < d_open.air


def test_zone_balance_splits_front_and_side_air_with_exact_conservation() -> None:
    """Balance.released and Balance.convection distribute air between front and side inlets
    according to mouth_open, conserving total enthalpy to machine precision."""
    m, p1 = _two_chamber_with_side()
    tg = np.array([900.0, 1200.0, 1450.0])
    surf = np.full(len(m.names), 1000.0)
    fuel_rate = 0.015
    p = m.products
    air_tot = fuel_rate * p.air

    m_open = se.stage_model(m, 1, p1, mouth_open=1.0)
    m_half = se.stage_model(m, 1, p1, mouth_open=0.5)
    m_shut = se.stage_model(m, 1, p1, mouth_open=0.0)

    bal_open = Balance(m_open)
    bal_half = Balance(m_half)
    bal_shut = Balance(m_shut)

    q_open = bal_open.released(tg, fuel_rate, air_tot)
    q_half = bal_half.released(tg, fuel_rate, air_tot)
    q_shut = bal_shut.released(tg, fuel_rate, air_tot)

    want_sum = (
        air_tot * p.h_air(p.t_air)
        + fuel_rate * p.fuel_enthalpy
        - burnt(p, fuel_rate, air_tot, float(tg[-1])).flow
    )
    assert q_open.sum() == pytest.approx(want_sum, rel=1e-12)
    assert q_half.sum() == pytest.approx(want_sum, rel=1e-12)
    assert q_shut.sum() == pytest.approx(want_sum, rel=1e-12)

    assert abs(q_open[1]) > abs(q_half[1]) > abs(q_shut[1]) == 0.0
    i_set1 = m.names.index("setting 1")
    h_open = bal_open.convection(tg, fuel_rate, surf, air_tot)
    h_half = bal_half.convection(tg, fuel_rate, surf, air_tot)
    h_shut = bal_shut.convection(tg, fuel_rate, surf, air_tot)
    assert h_open[i_set1] >= h_half[i_set1] >= h_shut[i_set1]

    # Zero fuel & zero air edge case
    assert bal_open.released(tg, 0.0, 0.0).sum() == pytest.approx(0.0)


def test_front_chamber_cooling_varies_monotonically_with_mouth_open() -> None:
    """Staged firing (front preheat, then chamber 2 at MaxFire) with mouth_open in {1.0, 0.5, 0.0}:
    closing the mouth retains more heat in chamber 1 (higher final setting 1 temperature), while
    opening cools chamber 1 faster; all runs close energy cleanly and report mouth fraction."""
    m, p1 = _two_chamber_with_side()
    red = 900 + 273.15
    target_c2 = 1150 + 273.15
    front_stage = se.Stage(0, fi.MaxFire(), red, 15 * HOUR, m.path, m.burns, True, "front")

    end_front_temps: dict[float, float] = {}
    labels: dict[float, str] = {}
    for frac in (1.0, 0.5, 0.0):
        st2 = se.Stage(1, fi.MaxFire(), target_c2, 10 * HOUR, p1, mouth_open=frac)
        staged = se.fire_stages(m, [front_stage, st2], sample=1800.0, rtol=1e-4)
        assert staged.times[0] is not None
        assert staged.times[1] is not None
        assert staged.total is not None
        e = staged.firing.energy
        closure = e["fuel heat"] - e["flue"] - e["walls"] - e["setting"] - e["openings"]
        assert abs(closure) < 1e-6 * e["fuel heat"]
        end_front_temps[frac] = float(staged.firing.t_settings[-1, 0])
        labels[frac] = staged.steps[0].value

    assert end_front_temps[1.0] < end_front_temps[0.5] < end_front_temps[0.0]
    assert "the fire mouth 50% open" in labels[0.5]
    assert "the fire mouth shut" in labels[0.0]


def test_staged_ramp_schedule_and_layout_carryover() -> None:
    """Ramp, Schedule, FixedInput, and already-reached stage carry over cleanly across layouts."""
    m, p1 = _two_chamber_with_side()
    red = 750 + 273.15
    stages = [
        se.Stage(0, fi.MaxFire(), red, 10 * HOUR, m.path, m.burns, True, "front"),
        se.Stage(0, fi.FixedInput(0.01), 400.0, HOUR, p1),  # already past 400 K -> skipped
        se.Stage(1, se.Ramp(1.0 * HOUR, "stoker"), 850 + 273.15, 0.0, p1, mouth_open=0.5),
        se.Stage(
            1,
            fi.Schedule("gas", ((0.0, 1200.0), (0.5 * HOUR, 1250.0)), zone=2),
            1500.0,
            0.5 * HOUR,
            p1,
        ),
        se.Stage(1, fi.MaxFire(), 1500.0, 0.5 * HOUR, p1),
    ]
    staged = se.fire_stages(m, stages, sample=1800.0, rtol=1e-4)
    assert staged.times[1] == 0.0
    assert staged.fuel[1] == 0.0
    assert staged.parts[1] is None
    assert staged.times[2] == pytest.approx(HOUR, rel=1e-2)
    assert "held to a 1.0 h ramp" in staged.steps[0].value
    assert "a schedule" in staged.steps[0].value
    assert staged.total is None

    with pytest.raises(fi.FiringError, match="every stage's chamber was at its target"):
        se.fire_stages(m, [se.Stage(0, fi.FixedInput(0.01), 200.0, HOUR)])
