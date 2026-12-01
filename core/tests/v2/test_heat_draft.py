"""v2's draft (`heat/draft.py`): the pressure balance round the gas path, against a closed form,
the survey's probe of the fast-fire (`scratch/toolsets/gas-path/gas_path.py`) on its own inputs,
and the paths built from `KilnSpec` (`from_spec.draft_path_from_spec`)."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest
from fluids.filters import round_edge_grill  # pyright: ignore[reportMissingTypeStubs]
from fluids.fittings import (  # pyright: ignore[reportMissingTypeStubs]
    bend_miter,
    contraction_sharp,
    diffuser_sharp,
)

from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import gas
from kilndesigner.v2.heat.from_spec import HeatNotModelledError, draft_path_from_spec
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    BurnersSpec,
    ChimneySectionSpec,
    ChimneySpec,
    SiteSpec,
    load_spec,
)

IN, FT = 0.0254, 0.3048
ROOM = (70 - 32) / 1.8 + 273.15
WOOD = gas.products(gas.wood(0.12, 19e6), 1.0, ROOM)


def test_a_chimney_alone_draws_bernoullis_flow() -> None:
    """A hot column H tall that only loses its velocity head at the top:
    (ρ_a − ρ_g)·g·H = K·ρ_g·v²/2, so m_gas = ρ_g·A·√(2(ρ_a − ρ_g)gH/(K·ρ_g)), K 1.0 at the
    band's most-air end (a uniform jet) and 1.06 at its least (Idelchik 11-1)."""
    h, a, t = 4.0, 0.05, 1200.0
    path = dr.Path((dr.column("stack", "chimney", h), dr.outlet("top", "chimney", a)), ROOM)
    rho_g = WOOD.props(t)[0]
    want = rho_g * a * math.sqrt(2 * (path.room_density - rho_g) * dr.G * h / rho_g)
    d = dr.draw(path.most(), {"chimney": t}, WOOD)
    assert d.gas == pytest.approx(want, rel=1e-8)
    assert d.air == pytest.approx(want * WOOD.air / WOOD.mass, rel=1e-8)
    least = dr.draw(path, {"chimney": t}, WOOD)
    assert least.gas == pytest.approx(want / math.sqrt(1.06), rel=1e-8)
    fixed = dr.draw(path.most(), {"chimney": t}, WOOD, fuel=0.001)
    assert fixed.gas == pytest.approx(want, rel=1e-8)
    assert fixed.air == pytest.approx(want - 0.001, rel=1e-8)


def test_no_buoyancy_no_flow() -> None:
    path = dr.Path((dr.column("down", "chimney", -1.0), dr.outlet("top", "chimney", 0.05)), ROOM)
    assert dr.draw(path, {"chimney": 1200.0}, WOOD).air == 0.0


def test_the_pressure_balance_as_a_row() -> None:
    """The DAE's row for the draft's air at max fire: zero at the air the path draws, buoyancy
    above it, and a flow pushed backwards is pushed back."""
    path = dr.Path((dr.column("stack", "chimney", 4.0), dr.outlet("top", "chimney", 0.05)), ROOM)
    temps = {"chimney": 1200.0}
    air = dr.draw(path, temps, WOOD).air
    assert dr.pressure(path, air, temps, WOOD) == pytest.approx(0.0, abs=1e-6)
    assert dr.pressure(path, 0.0, temps, WOOD) > 0
    assert dr.pressure(path, -air, temps, WOOD) > dr.pressure(path, 0.0, temps, WOOD)
    burners = dr.draw(path, temps, WOOD, fuel=0.001).air
    assert dr.pressure(path, burners, temps, WOOD, 0.001) == pytest.approx(0.0, abs=1e-6)


def _eq(area: float) -> float:
    return math.sqrt(4 * area / math.pi)


def _probe_duct(name: str, zone: str, w: float, h: float, length: float, n: int = 1) -> dr.Element:
    """The probe's friction: a round pipe's on D_h (k₁ 1), as fluids gives it."""
    return dr.Element(name, "duct", zone, w * h, n, length=length, dh=dr.hydraulic(w, h))


def _probe_path() -> dr.Path:
    """gas_path.py's fast-fire path, element for element, on its own fittings (fluids' round-pipe
    forms: Blevins' grill, Rennels' contraction and expansion, a mitre) and inputs (the chimney's
    14 ft from the firebox top, a 12 in firebox run, ¾ in round bars at 1½ in, 1 mm roughness):
    the solver against the survey's probe, not the fittings the engine now takes."""
    a_fb, a_in, a_ex, a_ch = 13.5 * 6 * IN**2, 13.5 * 4.5 * IN**2, 9 * 7.5 * IN**2, 81 * IN**2
    z_exit, z_top = 20.75 * IN, 12.5 * IN + 14 * FT
    into = float(contraction_sharp(_eq(a_fb), _eq(a_in))) + float(bend_miter(90))
    up = float(bend_miter(90)) + float(diffuser_sharp(_eq(a_ex), _eq(a_ch)))
    els = (
        dr.Element("ash pit", "inlet", "room", 13.5 * 6.5 * IN**2, 2, k=0.5),
        dr.Element("grate", "grate", "room", 12 * 24 * IN**2, 2, k=float(round_edge_grill(0.5))),
        dr.column("firebox", "firebox", 10.5 * IN),
        _probe_duct("firebox run", "firebox", 13.5 * IN, 6 * IN, 12 * IN, 2),
        dr.Element("into the inlet", "fitting", "firebox", a_in, 2, k=into),
        _probe_duct("inlet", "firebox", 13.5 * IN, 4.5 * IN, 4.5 * IN, 2),
        dr.Element("inlet out", "fitting", "firebox", a_in, 2, k=1.0),
        dr.column("chamber", "chamber", 3.75 * IN),
        dr.Element("exit in", "fitting", "chamber", a_ex, k=0.5),
        _probe_duct("exit", "chamber", 9 * IN, 7.5 * IN, 4.5 * IN),
        dr.Element("turn up", "fitting", "chimney", a_ex, k=up),
        dr.column("chimney", "chimney", z_top - z_exit),
        _probe_duct("chimney", "chimney", 9 * IN, 9 * IN, z_top - z_exit),
        dr.Element("top", "fitting", "chimney", a_ch, k=1.0),
    )
    return dr.Path(els, 21.1 + 273.15, rough=1e-3)


# gas_path.py at λ 1, adiabatic chimney, firebox at T + 50 K (scratch/v2-heat/probe_draft.py)
PROBE = {350.0: 0.076094, 600.0: 0.105947, 1000.0: 0.096880, 1600.0: 0.082203}


@pytest.mark.parametrize("t", sorted(PROBE))
def test_the_surveys_fast_fire_probe_on_its_own_inputs(t: float) -> None:
    d = dr.draw(_probe_path(), {"firebox": t + 50, "chamber": t, "chimney": t}, WOOD)
    assert d.air == pytest.approx(PROBE[t], rel=2e-3)


# --- Idelchik's fittings (fittings-and-kiln-convection.md [D1], its Derived checks) -------------


def test_the_bar_grating_against_the_files_derived_values() -> None:
    """8-9 for ¾ in round bars at 1½ in: case (a) 1.73 × 1.00 = 1.73; case (b) with 8-4's τ 0.97
    at l/d_h 0.5, ζ′ 3.41, × β₂ 0.74 = 2.5: 3–4 × Blevins' 0.6, as the file says."""
    lo, hi = dr.bar_grate(0.75 * IN, 0.75 * IN)
    assert lo == pytest.approx(1.73)
    assert hi == pytest.approx(0.74 * 3.41, rel=2e-3)
    assert dr.grid_tau(0.5) == pytest.approx(0.97)
    assert dr.grid_tau(1.0) == pytest.approx(0.24)
    g = dr.grate("g", 12 * IN, 24 * IN, 0.75 * IN, 0.75 * IN)
    assert (g.coefficient(False), g.coefficient(True)) == (hi, lo)
    assert g.area == pytest.approx(12 * 24 * IN**2)


@pytest.mark.parametrize(
    ("b1_b0", "a0_b0", "zeta"),
    [(1.0, 1.0, 1.15), (0.8, 0.25, 1.43), (2.0, 1e9, 0.55), (1.2, 4.0, 0.81), (0.6, 1.0, 1.70),
     (0.7, 1.0, (1.70 + 1.36) / 2), (2.5, 1.0, 0.84), (0.4, 0.1, 1.76)],
)  # fmt: skip
def test_the_sharp_elbows_table(b1_b0: float, a0_b0: float, zeta: float) -> None:
    """6-6's grid, bilinear between its points, held at its edges."""
    assert dr.elbow(b1_b0, a0_b0) == pytest.approx(zeta)


def test_the_elbows_reynolds_factor() -> None:
    """6-7's k_Re = 45·λ_Re: 1.54 at Re 8,300, 1.21 at 19,900, 1.0 from 4·10⁴ (the file's
    Derived); held at its 3·10³ value, 2.11, below."""
    assert dr.k_re(8_300) == pytest.approx(1.54, abs=0.01)
    assert dr.k_re(19_900) == pytest.approx(1.21, abs=0.01)
    assert dr.k_re(4e4) == 1.0
    assert dr.k_re(500) == dr.k_re(3e3) == pytest.approx(2.11, abs=0.01)


def test_laminar_friction_in_a_rectangle() -> None:
    """Diagram 2-1: λ = k₁·64/Re, k₁ 0.89 for a square, 1.50 for a slot; Colebrook above 2000."""
    assert dr.laminar_k1(1.0, 1.0) == pytest.approx(0.89)
    assert dr.laminar_k1(1.0, 1e-6) == pytest.approx(1.50, abs=1e-4)
    assert dr.darcy(1000, 0.0, 0.89) == pytest.approx(0.89 * 0.064)
    assert dr.darcy(1e5, 0.0) == pytest.approx(0.018, abs=1e-3)
    assert dr.duct("d", "chimney", 0.2, 0.1, 1.0).sides == (0.2, 0.1)


def test_a_flue_into_a_much_deeper_chimney_is_a_band() -> None:
    """Idelchik's own stack example takes the sudden expansion alone; 6-6 stops at b₁/b₀ 2: past
    it the two are the band's ends, the expansion without 6-7's Reynolds factor."""
    flue, stack = 0.1 * 0.1, 0.4 * 0.4
    e = dr.turn_up("t", "chimney", 0.1, 0.1, 0.4, flue, stack)
    assert e.k == pytest.approx(dr.elbow(2.0, 1.0))
    assert e.k_lo == pytest.approx((1 - flue / stack) ** 2)
    assert e.by_re(False)
    assert not e.by_re(True)
    near = dr.turn_up("t", "chimney", 0.1, 0.1, 0.15, flue, 0.1 * 0.15)
    assert near.k_lo is None
    assert near.by_re(True)
    temps = {"chimney": 1200.0}
    path = dr.Path((dr.column("stack", "chimney", 4.0), e, dr.outlet("top", "chimney", stack)),
                   ROOM)  # fmt: skip
    assert dr.draw(path.most(), temps, WOOD).air > dr.draw(path, temps, WOOD).air
    assert path.most().rough == 0.0
    assert dr.outlet("o", "chimney", 1.0).coefficient(True) == 1.0


def _exact(v: float) -> Band:
    return Band(v, v, v)


def test_the_fast_fires_own_path_and_draft_table() -> None:
    """From `KilnSpec` (`fast-fire.yaml`): the draft table rises near 600 K and falls as the gas
    thins, and reports both rough and smooth ends plus any `left_out` note."""
    path = draft_path_from_spec(load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml"))
    assert path.elements[-1].name == "chimney top"
    tab = dr.table(path, WOOD)
    peak = tab.temps[int(tab.air.argmax())]
    assert 500 <= peak <= 700
    assert tab.at(1573.15) > 0.0
    assert all(tab.smooth > tab.air)
    step = tab.steps[-1]
    assert "Rough concrete" in (step.note or "")
    assert "Idel'chik" in (step.reference or "")
    assert "the band's most-air end at 1300 °C" in step.inputs

    bounded = replace(path, left_out=("grate",))
    tab_bounded = dr.table(bounded, WOOD, zones=("chamber", "stack"))
    assert "for want of: grate" in (tab_bounded.steps[-1].note or "")
    assert tab_bounded.at(1573.15) == pytest.approx(tab.at(1573.15))


def test_a_turn_past_the_diagrams_edge_is_held_and_said() -> None:
    """A firebox 12 in tall turning up into a 4½ in flue: b₁/b₀ 0.375, under 6-6's 0.6."""
    e = dr.turn("t", "firebox", 13.5 * IN, 12 * IN, 4.5 * IN)
    assert e.k == pytest.approx(dr.elbow(0.6, 13.5 / 12))
    assert "held at the diagram's edge" in e.note
    assert e.re_dh == pytest.approx(dr.hydraulic(13.5 * IN, 12 * IN))


# The fast-fire's intakes, the dataset's (firebox-air-intakes.md §3): two mouths below the grate,
# 162–216 in², and above it, 121.5–175.5 in²
FAST_FIRE_INTAKES = dr.Intakes(
    (162 * IN**2, 216 * IN**2), (121.5 * IN**2, 175.5 * IN**2), "the dataset's, derived"
)


def test_the_intakes_in_parallel() -> None:
    """Below the grate a mouth (0.5) and the grate's ζ on its own area; above it an orifice,
    1/C²; the two at one pressure drop: K_eq = A_ref²/(Σ A_i/√K_i)² on the most primary area."""
    g = 2 * 12 * 24 * IN**2
    e = dr.intakes(FAST_FIRE_INTAKES, g, (1.73, 2.52), 2)
    a_p, a_s = 162 * IN**2, 121.5 * IN**2
    k_p = 0.5 + 2.52 * (a_p / g) ** 2
    want = (216 * IN**2 / (a_p / math.sqrt(k_p) + a_s * 0.65)) ** 2
    assert e.k == pytest.approx(want)
    assert e.k_lo is not None
    assert e.k_lo < e.k
    assert e.area * e.branches == pytest.approx(216 * IN**2)
    shut = dr.intakes(dr.Intakes((0.0, 0.0), (0.01, 0.01)), 0.0, None, 1)
    assert shut.k == pytest.approx(1 / 0.65**2)
    with pytest.raises(ValueError, match="needs an air intake"):
        dr.Intakes((0.0, 0.0))
    with pytest.raises(ValueError, match="least to its most"):
        dr.Intakes((0.2, 0.1))


def test_the_intakes_open_the_fast_fires_draft() -> None:
    """With the openings above the grate as well, the path draws more than through the ash-pit
    mouths alone; closing the intakes to half draws less; a share outside (0, 1] is refused."""
    g_area = 2 * 12 * 24 * IN**2
    bare_intake = dr.intakes(FAST_FIRE_INTAKES, g_area, None, 2)
    assert bare_intake.k is not None
    grate_k = dr.bar_grate(0.75 * IN, 0.75 * IN)
    combined_intake = dr.intakes(FAST_FIRE_INTAKES, g_area, grate_k, 2)
    alone_inlet = dr.inlet("ash-pit mouth", 13.5 * 6.5 * IN**2, branches=2)
    downstream = (
        dr.column("firebox", "firebox", 10.5 * IN),
        dr.column("chamber", "chamber", 3.75 * IN),
        dr.column("chimney", "chimney", 14 * FT),
        dr.duct("chimney", "chimney", 9 * IN, 9 * IN, 14 * FT),
        dr.outlet("top", "chimney", 81 * IN**2),
    )
    alone = dr.Path((alone_inlet, *downstream), ROOM)
    parallel_in = dr.Element(
        "intakes",
        "parallel",
        "",
        1.0,
        parts=((combined_intake,), (dr.inlet("auxiliary", 40 * IN**2),)),
    )
    alt_els = (
        replace(parallel_in, parts=((bare_intake,), (dr.inlet("auxiliary", 40 * IN**2),))),
        *downstream,
    )
    both = dr.Path((parallel_in, *downstream), ROOM, alt=alt_els)
    t = {"firebox": 1500.0, "chamber": 1400.0, "chimney": 1000.0}
    assert dr.draw(both, t, WOOD).air > dr.draw(alone, t, WOOD).air
    half = both.opened(0.5)
    assert dr.draw(half, t, WOOD).air < dr.draw(both, t, WOOD).air
    assert half.alt is not None
    assert both.opened(1.0) is both
    with pytest.raises(ValueError, match="share"):
        both.opened(0.0)


def test_thinner_air_up_high_draws_less() -> None:
    """At 6000 ft elevation (`SiteSpec.elevation`), US Standard Atmosphere 81.2 kPa draws less."""
    ff = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    low = draft_path_from_spec(ff)
    high_site = SiteSpec(
        ambient=ff.site.ambient if ff.site is not None else None,
        coldest=None,
        elevation=_exact(6000 * FT),
        wood_species=None,
        wood_moisture=None,
        wood_moisture_basis=None,
        wood_heating_value=None,
        wood_heating_value_basis=None,
        wood_library=None,
    )
    high = draft_path_from_spec(replace(ff, site=high_site))
    assert high.pressure == pytest.approx(81_200, rel=2e-3)
    t = {"firebox": 1500.0, "chamber": 1500.0, "stack": 1500.0}
    assert dr.draw(high, t, WOOD).air < 0.9 * dr.draw(low, t, WOOD).air


def _crossdraft_with_chimney(*, round_flue: bool = False, round_chimney: bool = False) -> dr.Path:
    base = load_spec(DEFAULT_DESIGN2_DIR / "example-gas-crossdraft.yaml")
    door, ports, exit_flue = base.openings
    sized_ports = replace(
        ports,
        shape="circle",
        diameter=_exact(3 * IN),
        count=_exact(6),
        z_foot=_exact(2.5 * IN),
    )
    sized_exit = replace(
        exit_flue,
        shape="circle" if round_flue else "rectangle",
        diameter=_exact(6 * IN) if round_flue else None,
        width=None if round_flue else _exact(9 * IN),
        height=None if round_flue else _exact(4.5 * IN),
        count=_exact(1),
        z_foot=_exact(3 * IN),
    )
    sec = ChimneySectionSpec(
        "shaft",
        None,
        "circle" if round_chimney else "rectangle",
        None if round_chimney else _exact(9 * IN),
        None if round_chimney else _exact(9 * IN),
        _exact(10 * IN) if round_chimney else None,
        None,
        _exact(1),
    )
    cm = ChimneySpec(
        "stack",
        "back",
        "exit-flue",
        None,
        "uniform",
        None,
        None,
        _exact(12 * FT),
        (sec,),
        (),
        None,
        None,
        None,
    )
    burner = replace(base.burners[0], count=_exact(6), rating=_exact(36_000 * 0.29307107))
    spec = replace(
        base,
        openings=(door, sized_ports, sized_exit),
        burners=(burner,),
        chimneys=(cm,),
    )
    return draft_path_from_spec(spec)


def test_a_burner_kilns_path_draws_through_its_ports() -> None:
    """A cross-draft gas kiln (`KilnSpec`) draws air through its sized burner ports."""
    path = _crossdraft_with_chimney()
    ng = gas.products(gas.natural_gas(), 1.0, ROOM)
    fuel = 6 * 36_000 * 0.29307107 / gas.natural_gas().hhv
    d = dr.draw(path, {"chamber": 1500.0, "stack": 1500.0}, ng, fuel=fuel)
    assert d.air > 0
    assert d.gas == pytest.approx(d.air + fuel)


def test_round_passages_take_their_circles_area() -> None:
    d = dr.duct("pipe", "chimney", 0.2, 0.2, 3.0, rnd=True)
    assert d.area == pytest.approx(math.pi * 0.01)
    assert d.dh == pytest.approx(0.2)
    path = _crossdraft_with_chimney(round_flue=True, round_chimney=True)
    els = {e.name: e for e in path.elements}
    assert els["stack"].area == pytest.approx(math.pi * (10 * IN) ** 2 / 4)
    assert els["stack"].dh == pytest.approx(10 * IN)


def test_paths_v2_doesnt_build_are_refused() -> None:
    """Unsized burner ports and mixing burners with fireboxes raise `HeatNotModelledError`."""
    with pytest.raises(HeatNotModelledError, match="intake"):
        draft_path_from_spec(load_spec(DEFAULT_DESIGN2_DIR / "olsen-crossdraft-36.yaml"))
    ff = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    burner = BurnersSpec("b", "chamber", "venturi", _exact(2), None, None, (), "natural_gas", None)
    with pytest.raises(HeatNotModelledError, match="one kind of heat"):
        draft_path_from_spec(replace(ff, burners=(burner,)))


def test_draw_warm_start_matches_cold_start() -> None:
    path = _probe_path()
    temps = {"firebox": 1250.0, "chamber": 1200.0, "chimney": 1200.0}
    expected = dr.draw(path, temps, WOOD).air
    assert dr.draw(path, temps, WOOD, guess=0.5 * expected).air == pytest.approx(
        expected, rel=1e-12
    )
    assert dr.draw(path, temps, WOOD, guess=2.0 * expected).air == pytest.approx(
        expected, rel=1e-12
    )


def test_parallel_branch_with_re_elbow_and_nested_parallel() -> None:
    """Parallel split handles Re-dependent elbows and nested parallel groups accurately."""
    inner = dr.Element(
        "nested",
        "parallel",
        "chamber",
        1.0,
        parts=(
            (dr.column("c1", "chamber", 1.0), dr.outlet("o1", "chamber", 0.04)),
            (dr.column("c2", "chamber", 1.0), dr.outlet("o2", "chamber", 0.06)),
        ),
    )
    outer = dr.Element(
        "outer",
        "parallel",
        "chamber",
        1.0,
        parts=(
            (
                dr.column("ca", "chamber", 1.5),
                dr.turn_up("re-turn", "chamber", 0.15, 0.15, 0.25, 0.0225, 0.06),
                dr.duct("da", "chamber", 0.15, 0.15, 1.0),
            ),
            (inner,),
        ),
    )
    path = dr.Path(
        (
            dr.Element("in", "inlet", "room", 0.08, k=0.5),
            outer,
            dr.column("stack", "chimney", 3.0),
            dr.outlet("top", "chimney", 0.09),
        ),
        ROOM,
    )
    temps = {"chamber": 1200.0, "chimney": 1000.0}
    d = dr.draw(path, temps, WOOD)
    assert d.air > 0.0
    assert dr.pressure(path, d.air, temps, WOOD) == pytest.approx(0.0, abs=1e-6)


def test_zone_temperature_sequence_mapping_and_prod_none_profile() -> None:
    """`zone_temperature`, sequence temperature mapping (with and without aliases), and
    `neutral_plane` / `outflow_openings` with `prod=None` across `<= 1000 K` and `> 1000 K`."""
    path = dr.Path(
        (
            dr.inlet("mouth", 0.04),
            dr.column("chamber", "chamber", 1.5),
            dr.column("stack", "stack", 3.0),
            dr.outlet("top", "stack", 0.05),
        ),
        ROOM,
        alias=(("stack", "chamber"),),
    )
    with pytest.raises(KeyError, match="missing"):
        dr.zone_temperature(path, "missing", {"chamber": 1200.0})

    # prod=None exercises the air viscosity + Sutherland branches and _gas_flow(None, ...)
    z_np_seq = dr.neutral_plane(path, (800.0, 1400.0), 0.05)
    z_np_alias = dr.neutral_plane(path, (1400.0,), 0.05, fuel=0.002)
    assert z_np_seq is not None
    assert z_np_alias is not None
    with pytest.raises(ValueError, match="expected 2 temperatures"):
        dr.neutral_plane(path, (800.0, 1400.0, 900.0), 0.05)

    # An inlet positioned above a hot column has dp > 0 and is reported by outflow_openings
    hot_with_upper_inlet = dr.Path(
        (
            dr.inlet("low", 0.05),
            dr.column("rise", "chamber", 2.0),
            dr.inlet("upper", 0.01),
            dr.column("stack", "stack", 2.0),
            dr.outlet("top", "stack", 0.05),
        ),
        ROOM,
    )
    outs = dr.outflow_openings(hot_with_upper_inlet, {"chamber": 1200.0, "stack": 1200.0}, 0.02)
    assert [o.name for o in outs] == ["upper"]
    assert outs[0].height == pytest.approx(2.0)
    assert outs[0].pressure > 0.0


def test_free_parallel_branch_outflow_and_reverse_inlets() -> None:
    """Lossless parallel branch (`free` holding junction draft), zero-flow branch with nested
    parallel inlets above/below ambient pressure, and zero-flow parallel `neutral_plane`."""
    # 1. Free branch (column only) whose buoyancy exceeds the lossy branch's at low flow
    free_group = dr.Element(
        "free_split",
        "parallel",
        "chamber",
        1.0,
        parts=(
            (dr.column("free_col", "chamber", 1.5),),
            (dr.column("lossy_col", "chamber", 1.5), dr.inlet("tight", 0.002)),
        ),
    )
    free_path = dr.Path(
        (
            free_group,
            dr.column("stack", "chimney", 1.0),
            dr.outlet("top", "chimney", 0.02),
        ),
        ROOM,
    )
    d_free = dr.draw(free_path, {"chamber": 1200.0, "chimney": 1200.0}, WOOD)
    assert d_free.shares[0][1][0] > 0.0

    # 2. Zero-flow side branch with nested parallel inlets (one above ambient dp, one at dp <= 0)
    nested_side = dr.Element(
        "side_nested",
        "parallel",
        "chamber",
        1.0,
        parts=(
            (dr.inlet("side_high", 0.01),),
            (
                dr.column("drop", "chamber", -5.0),
                dr.inlet("side_low", 0.01),
                dr.column("re_up", "chamber", 5.0),
            ),
        ),
    )
    rev_path = dr.Path(
        (
            dr.Element(
                "split",
                "parallel",
                "chamber",
                1.0,
                parts=(
                    (dr.inlet("main_in", 0.08), dr.column("main_col", "chamber", 4.0)),
                    (nested_side, dr.column("side_col", "chamber", 1.0)),
                ),
            ),
            dr.column("stack", "chimney", 3.0),
            dr.outlet("top", "chimney", 0.08),
        ),
        ROOM,
    )
    d_rev = dr.draw(rev_path, {"chamber": 1200.0, "chimney": 1200.0}, WOOD)
    assert d_rev.shares[0][1][1] == 0.0
    assert any(o.name == "side_high" for o in d_rev.outflows)
    assert not any(o.name == "side_low" for o in d_rev.outflows)
    assert any(s.name == "Outflow above the neutral plane" for s in d_rev.steps)

    # 3. Zero flow (m_air == 0) across a path with a parallel element
    no_flow_par = dr.Path(
        (
            free_group,
            dr.column("down", "chimney", -5.0),
            dr.outlet("top", "chimney", 0.05),
        ),
        ROOM,
    )
    assert dr.draw(no_flow_par, {"chamber": 1200.0, "chimney": 1200.0}, WOOD).air == 0.0


def test_contraction_expansion_and_gaps() -> None:
    """Idelchik 3-9 contraction, 4-1 expansion, 3-1 entrance, and 8-4 through-wall gaps."""
    c = dr.contraction("c", "chamber", 0.04, 0.16)
    assert c.k == pytest.approx(0.5 * (1.0 - 0.25))
    assert dr.contraction("c0", "chamber", 0.04, 0.0).k == pytest.approx(0.5)
    assert dr.expansion("e", "chamber", 0.04, 0.16).k == pytest.approx((1.0 - 0.25) ** 2)
    assert dr.entrance("in", "chamber", 0.04).k == pytest.approx(0.5)
    jet, through = dr.gaps("holes", "chamber", 4, 0.1, 0.1, 0.1143, 0.2)
    assert jet.branches == 4
    assert through.kind == "duct"
