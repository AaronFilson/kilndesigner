"""Tests for rich reduction (0.6 <= λ < 1.0) in `heat/gas.py` and two-way opening flow in
`heat/draft.py`."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from kilndesigner.v2.errors import OutOfRangeError
from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import gas, sources

ROOM = 298.15
WOOD = gas.wood(0.12, 19e6)
COAL = gas.solid(
    "test coal", "coal", (0.715, 0.045, 0.11, 0.013, 0.0047, 0.14), 0.10, 27.9e6, "test"
)
DIESEL = gas.solid("#2 diesel", "oil", (0.8645, 0.1335, 0.0, 0.0, 0.002, 0.0), 0.0, 42.7e6, "test")


# --- Reduction (λ < 1) in gas.py ---------------------------------------------------------------


def test_reduction_range_bounds_and_refusals() -> None:
    """λ >= 0.6 is supported; λ < 0.6 or non-finite raises RangeError (OutOfRangeError)."""
    assert pytest.approx(0.6) == gas.LAMBDA_MIN
    for bad in (0.59, 0.5, 0.0, -0.5, math.nan, math.inf):
        with pytest.raises(gas.RangeError, match=r"below 0\.6"):
            gas.products(gas.propane(), bad, ROOM)
        with pytest.raises(OutOfRangeError):
            gas.products(WOOD, bad, ROOM)
    p = gas.products(WOOD, 0.65, ROOM)
    p.check(1500.0)
    with pytest.raises(gas.RangeError, match="tables span"):
        p.check(3100.0)
    with pytest.raises(gas.RangeError, match="moisture"):
        gas.wood(0.6, 19e6)
    with pytest.raises(gas.RangeError, match="not wood"):
        gas.wood(0.12, 30e6)


@pytest.mark.parametrize(
    "fuel",
    [gas.propane(), gas.natural_gas(), WOOD, COAL, DIESEL],
    ids=["propane", "natural_gas", "wood", "coal", "diesel"],
)
def test_reduction_composition_heat_and_continuity(fuel: gas.Fuel) -> None:
    """Across 0.6 <= λ < 1.0, compositions are non-negative with CO/H2 carrying unburned heat,
    heat released increases monotonically with λ, and properties are continuous across λ = 1.0."""
    lams = [0.6, 0.7, 0.8, 0.9, 1.0]
    prods = [gas.products(fuel, lam, ROOM) for lam in lams]

    # Non-negative mole fractions across the full temperature table and reducing CO/H2 at 1300 °C
    t_hot = 1573.15
    for p in prods[:-1]:
        for vec in (p.x_co2, p.x_h2o, p.x_co, p.x_h2, p.x_o2, p.x_n2):
            assert np.all(np.isfinite(vec))
            assert float(vec.min()) >= 0.0
        i_hot = int(np.argmin(abs(p.temps - t_hot)))
        assert p.x_co[i_hot] > 0.01
        assert p.x_h2[i_hot] > 0.005
        assert p.x_o2[i_hot] < 1e-8
        assert p.x_n2[i_hot] > 0.5

    # Monotonic in-chamber heat release at 25 °C and 1300 °C as λ rises from 0.6 -> 1.0
    net_heats = [p.net_heat for p in prods]
    hot_heats = [p.released(t_hot) for p in prods]
    assert all(a < b for a, b in itertools.pairwise(net_heats))
    assert all(a < b for a, b in itertools.pairwise(hot_heats))

    # Smooth continuity at λ = 1.0 across enthalpy, released heat, props, and radiating gas
    p_rich = gas.products(fuel, 1.0 - 1e-5, ROOM)
    p_stoich = prods[-1]
    p_lean = gas.products(fuel, 1.0 + 1e-5, ROOM)

    assert p_rich.h(t_hot) == pytest.approx(p_stoich.h(t_hot), rel=1e-4)
    assert p_lean.h(t_hot) == pytest.approx(p_stoich.h(t_hot), rel=1e-4)
    assert p_rich.released(t_hot) == pytest.approx(p_stoich.released(t_hot), rel=1e-4)
    assert p_lean.released(t_hot) == pytest.approx(p_stoich.released(t_hot), rel=1e-4)
    for g_r, g_s, g_l in zip(
        p_rich.props(t_hot), p_stoich.props(t_hot), p_lean.props(t_hot), strict=True
    ):
        assert g_r == pytest.approx(g_s, rel=1e-4)
        assert g_l == pytest.approx(g_s, rel=1e-4)
    pwc_r, mr_r = p_rich.radiating(t_hot)
    pwc_s, mr_s = p_stoich.radiating(t_hot)
    assert pwc_r == pytest.approx(pwc_s, rel=1e-4)
    assert mr_r == pytest.approx(mr_s, rel=1e-4)


def test_reduction_provenance_and_electric_unaffected() -> None:
    """Reduction records a Step documenting incomplete combustion and water-gas shift equilibrium;
    λ >= 1.0 keeps the standard 3 steps, and ELECTRIC still_air is unchanged."""
    p_red = gas.products(WOOD, 0.65, ROOM)
    assert [s.name for s in p_red.steps] == [
        "The fuel",
        "Air and products per kg of fuel",
        "Heat kept per kg of fuel",
        "Reducing atmosphere (incomplete combustion)",
    ]
    red_step = p_red.steps[-1]
    assert "incomplete combustion" in red_step.value
    assert "GRI-Mech 3.0" in (red_step.reference or "")
    assert "water-gas shift" in (red_step.reference or "")
    assert "CO and H" in (red_step.note or "")

    p_ox = gas.products(WOOD, 1.0, ROOM)
    assert len(p_ox.steps) == 3

    still = gas.still_air(ROOM)
    assert still.fuel is gas.ELECTRIC
    assert still.net_heat == pytest.approx(1.0)
    assert still.air == 0.0
    assert still.mass == 0.0
    assert np.all(still.x_co == 0.0)
    assert np.all(still.x_h2 == 0.0)
    assert np.allclose(still.x_o2, sources.O2_IN_AIR.value)
    assert np.allclose(still.x_n2, 1.0 - sources.O2_IN_AIR.value)


# --- Two-way opening flow in draft.py ----------------------------------------------------------


def _closed_form_inflow(
    width: float,
    z_sill: float,
    z_top: float,
    z_neutral: float,
    rho_room: float,
    rho_gas: float,
    cd: float,
) -> float:
    delta = rho_room - rho_gas
    if delta <= 0.0 or z_neutral <= z_sill:
        return 0.0
    return (
        (2.0 / 3.0)
        * cd
        * width
        * rho_room
        * math.sqrt(2.0 * dr.G * delta / rho_room)
        * ((z_neutral - z_sill) ** 1.5 - max(0.0, z_neutral - z_top) ** 1.5)
    )


def _closed_form_outflow(
    width: float,
    z_sill: float,
    z_top: float,
    z_neutral: float,
    rho_room: float,
    rho_gas: float,
    cd: float,
) -> float:
    delta = rho_room - rho_gas
    if delta <= 0.0 or z_top <= z_neutral:
        return 0.0
    return (
        (2.0 / 3.0)
        * cd
        * width
        * rho_gas
        * math.sqrt(2.0 * dr.G * delta / rho_gas)
        * ((z_top - z_neutral) ** 1.5 - max(0.0, z_sill - z_neutral) ** 1.5)
    )


@pytest.mark.parametrize(
    ("z_neutral", "want_regime"),
    [
        (2.5, "inflow"),
        (1.4, "inflow"),
        (1.0, "two-way"),
        (0.4, "outflow"),
        (0.1, "outflow"),
    ],
)
def test_two_way_flow_matches_closed_form_across_regimes(
    z_neutral: float, want_regime: str
) -> None:
    """Pure inflow, two-way exchange, and pure outflow all match the analytical hydrostatic
    integrals and emit Karlsson & Quintiere / Drysdale Step citations."""
    width, height, z_sill = 0.5, 1.0, 0.4
    z_top = z_sill + height
    rho_room = 1.18
    rho_gas = gas.products(WOOD, 0.7, ROOM).props(1500.0)[0]

    res = dr.two_way_flow(width, height, z_sill, z_neutral, rho_room, rho_gas)
    want_in = _closed_form_inflow(width, z_sill, z_top, z_neutral, rho_room, rho_gas, 0.61)
    want_out = _closed_form_outflow(width, z_sill, z_top, z_neutral, rho_room, rho_gas, 0.61)

    assert res.regime == want_regime
    assert res.z_sill == pytest.approx(z_sill)
    assert res.z_top == pytest.approx(z_top)
    assert res.z_neutral == pytest.approx(z_neutral)
    assert res.inflow_kg_s == pytest.approx(want_in, rel=1e-12)
    assert res.outflow_kg_s == pytest.approx(want_out, rel=1e-12)
    assert res.net_inflow_kg_s == pytest.approx(want_in - want_out, rel=1e-12)

    assert len(res.steps) == 1
    step = res.steps[0]
    assert step.name == "Two-way opening flow"
    assert "Karlsson & Quintiere" in (step.reference or "")
    assert "Drysdale" in (step.reference or "")

    # Custom discharge coefficient scales flows linearly
    res_cd = dr.two_way_flow(width, height, z_sill, z_neutral, rho_room, rho_gas, cd=0.68)
    assert res_cd.inflow_kg_s == pytest.approx(res.inflow_kg_s * (0.68 / 0.61), rel=1e-12)
    assert res_cd.outflow_kg_s == pytest.approx(res.outflow_kg_s * (0.68 / 0.61), rel=1e-12)


@pytest.mark.parametrize("rho_gas", [1.18, 1.35])
@pytest.mark.parametrize("z_neutral", [0.1, 0.9, 2.0])
def test_two_way_flow_zero_when_gas_not_lighter_than_room(rho_gas: float, z_neutral: float) -> None:
    """When rho_gas >= rho_room, upward buoyancy exchange is zero in every regime."""
    res = dr.two_way_flow(0.4, 0.8, 0.5, z_neutral, 1.18, rho_gas)
    assert res.inflow_kg_s == 0.0
    assert res.outflow_kg_s == 0.0
    assert res.net_inflow_kg_s == 0.0
    assert "no upward buoyancy" in (res.steps[0].note or "")


def test_two_way_flow_rejects_invalid_inputs() -> None:
    """Non-positive or non-finite geometry, densities, or discharge coefficients raise
    OutOfRangeError (a ValueError)."""
    cases = [
        (0.0, 1.0, 0.0, 0.5, 1.2, 0.3, 0.61),
        (-0.2, 1.0, 0.0, 0.5, 1.2, 0.3, 0.61),
        (math.inf, 1.0, 0.0, 0.5, 1.2, 0.3, 0.61),
        (0.5, 0.0, 0.0, 0.5, 1.2, 0.3, 0.61),
        (0.5, math.nan, 0.0, 0.5, 1.2, 0.3, 0.61),
        (0.5, 1.0, math.nan, 0.5, 1.2, 0.3, 0.61),
        (0.5, 1.0, 0.0, math.inf, 1.2, 0.3, 0.61),
        (0.5, 1.0, 0.0, 0.5, 0.0, 0.3, 0.61),
        (0.5, 1.0, 0.0, 0.5, 1.2, 0.0, 0.61),
        (0.5, 1.0, 0.0, 0.5, 1.2, math.nan, 0.61),
        (0.5, 1.0, 0.0, 0.5, 1.2, 0.3, 0.0),
        (0.5, 1.0, 0.0, 0.5, 1.2, 0.3, 1.05),
        (0.5, 1.0, 0.0, 0.5, 1.2, 0.3, math.nan),
    ]
    for w, h, zs, zn, rr, rg, cd in cases:
        with pytest.raises(OutOfRangeError, match=r"must|lie"):
            dr.two_way_flow(w, h, zs, zn, rr, rg, cd=cd)
        with pytest.raises(ValueError, match=r"must|lie"):
            dr.two_way_flow(w, h, zs, zn, rr, rg, cd=cd)
