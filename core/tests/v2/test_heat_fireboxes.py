"""C3a's engine pieces (`docs/planning/11-10-26.md` §C, "C3a as built"):

- **several fireboxes burning**: where the fireboxes stand on more than one side they are gas zones
  side by side (`chamber._plan`), each with its own faces, and the fuel and its air split among
  them by their grates' areas (`kiln.fire_shares`; `zone.Balance.released`), the chamber taking
  their products together; a staged firing's stream passes through them as air, shared the same;
- **Olsen's Rule 6 seeding p.78** (`paths.Inputs.rule6`; C1's question 8, answered 2026-11-17,
  `11-17-26-inputs.md` §1, applied 2026-11-18): where nothing on a gas path is sized or drawn to
  a scale, the chimney's side ¼ of the chamber's width, Rule 6's large side, and at least 9 in,
  every path on it saying so.
"""

from __future__ import annotations

from dataclasses import replace

import fuel
import loads
import numpy as np
import path_inputs as pi
import pytest

from kilndesigner.v2.heat import chamber as ch
from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import draft_kiln as dk
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import kiln as hk
from kilndesigner.v2.heat import series
from kilndesigner.v2.heat.air import burnt
from kilndesigner.v2.heat.draft import Element
from kilndesigner.v2.heat.gas import T_MIN
from kilndesigner.v2.heat.zone import Balance, Layout, ZoneModel, layout

IN = 0.0254
HOUR = 3600.0


def test_a_firebox_zones_surfaces_name_their_part_and_side() -> None:
    assert ch.fire_part("grate") == ("grate", "")
    assert ch.fire_part("firebox roof left") == ("firebox roof", "left")
    assert ch.fire_part("inlet flues front") == ("inlet flues", "front")
    assert ch.fire_part("floor 2") == ("", "")


@pytest.mark.geometry
def test_fireboxes_on_two_sides_are_two_zones_each_with_its_faces() -> None:
    """Kato's two coal fireboxes against the left and right walls (p.131): two gas zones, each
    its grate (the fire), its walls and roof of the firebox's own brick, and its mouth through
    its wall; the fuel shared half and half by their equal grates (30 × 22 in each)."""
    k = loads.design("kato-coal")
    c = ch.chamber(k, path=True)
    assert [g.name for g in c.gas] == ["firebox left", "firebox right", "chamber"]
    names = {z.name for z in c.zones}
    assert {"grate left", "grate right", "firebox walls left", "firebox walls right",
            "firebox roof left", "firebox roof right", "inlet flues left",
            "inlet flues right"} <= names  # fmt: skip
    assert c.built["grate right"] == ("grate", 1)
    assert c.built["firebox roof left"] == ("firebox", 0)
    assert c.built["inlet flues right"] == ("walls", 1)
    assert hk.fire_shares(k, c) == ((0, 0.5), (1, 0.5))


def test_a_firebox_fired_on_its_floor_shares_by_its_hearth() -> None:
    """No grate (the anagama's 2 × 2 ft firebox, fired on its floor): its hearth's area."""
    fb = loads.design("anagama-hole").heat.fire.fireboxes[0]  # pyright: ignore[reportOptionalMemberAccess]
    assert hk._grate_area(fb) == pytest.approx((24 * IN) ** 2)  # pyright: ignore[reportPrivateUsage]


@pytest.fixture(scope="module")
def kato() -> ZoneModel:
    k = loads.design("kato-coal")
    return hk.heat_model(k, loads.loads("kato-coal"), 1.0, fuel.own_fuels("kato-coal")[0],
                         n_rays=2_000, path=True, path_inputs=pi.inputs("kato-coal"))  # fmt: skip


@pytest.mark.geometry
def test_the_stream_splits_among_the_firebox_zones(kato: ZoneModel) -> None:
    """Each firebox zone takes its share of the air and the fuel; what the chamber takes is their
    products together, so the zones release what one zone would: the room's air and the fuel in,
    the last zone's stream out (`air.burnt` is linear in the fuel and air together)."""
    m = kato
    assert m.fires == ((0, 0.5), (1, 0.5))
    assert m.burns == 0
    zones = next(s for s in m.steps if s.name == "The gas zones")
    assert zones.inputs == {"firebox left": "50% of the fuel and its air",
                            "firebox right": "50% of the fuel and its air"}  # fmt: skip
    assert zones.note == hk.SHARES_NOTE
    # Each firebox zone's section over its share: the whole stream gives each its own velocity
    assert m.gas[0].flow.area == pytest.approx(2 * 30 * 26 * IN**2)
    bal = Balance(m)
    p = m.products
    tg = np.array([1700.0, 1650.0, 1500.0])
    fuel_rate, air = 0.03, 0.03 * p.air * 1.2
    q = bal.released(tg, fuel_rate, air)
    room = air * p.h_air(p.t_air)
    assert q.sum() == pytest.approx(room + fuel_rate * p.fuel_enthalpy
                                    - burnt(p, fuel_rate, air, 1500.0).flow, rel=1e-12)  # fmt: skip
    half = 0.5 * room + 0.5 * fuel_rate * p.fuel_enthalpy
    assert q[0] == pytest.approx(half - burnt(p, fuel_rate / 2, air / 2, 1700.0).flow, rel=1e-12)
    into = burnt(p, fuel_rate / 2, air / 2, 1700.0).flow + burnt(p, fuel_rate / 2, air / 2,
                                                                 1650.0).flow  # fmt: skip
    assert q[2] == pytest.approx(into - burnt(p, fuel_rate, air, 1500.0).flow, rel=1e-12)


@pytest.mark.slow
@pytest.mark.geometry
def test_both_fireboxes_burn_and_the_energy_closes(kato: ZoneModel) -> None:
    """A fixed rate for an hour: both firebox zones hot and alike (their fireboxes are), the
    chamber cooler; the heat balance closes to round-off."""
    f = fi.fire(kato, fi.FixedInput(0.03), HOUR, sample=600.0)
    left, right, room = f.t_gases[-1]
    assert min(left, right) > room > 700.0
    assert left == pytest.approx(right, rel=0.05)
    e = f.energy
    closure = e["fuel heat"] - e["flue"] - e["walls"] - e["setting"] - e["openings"]
    assert abs(closure) < 1e-9 * e["fuel heat"]
    assert e["walls: firebox left"] > 0
    assert e["walls: firebox right"] > 0


@pytest.mark.slow
@pytest.mark.geometry
def test_a_stage_in_the_chamber_passes_air_through_both_fireboxes(kato: ZoneModel) -> None:
    """The fuel burning in the chamber's zone (a stage, `series.stage_model`): the firebox zones
    side by side carry the room's air, half each, cooler than the chamber; the balance closes."""
    m = series.stage_model(kato, 0)
    assert m.burns == 2
    f = fi.fire(m, fi.FixedInput(0.03), HOUR / 2, sample=600.0)
    left, right, room = f.t_gases[-1]
    assert max(left, right) < room
    e = f.energy
    closure = e["fuel heat"] - e["flue"] - e["walls"] - e["setting"] - e["openings"]
    assert abs(closure) < 1e-9 * e["fuel heat"]


@pytest.mark.geometry
def test_fireboxes_side_by_side_are_the_paths_first_zones(kato: ZoneModel) -> None:
    with pytest.raises(ValueError, match="side by side"):
        replace(kato, fires=((1, 0.5), (2, 0.5)))
    with pytest.raises(ValueError, match="side by side"):
        replace(kato, fires=((0, 0.5), (1, 0.6)))
    with pytest.raises(ValueError, match="not among them"):  # neither is before the other
        replace(kato, enters=1)


@pytest.mark.geometry
def test_a_stream_entering_past_the_fireboxes_passes_none_of_them(kato: ZoneModel) -> None:
    """A stage with the fire mouth shut, its air through the chamber's side holes
    (`series.stage_model`, C3b): the firebox zones side by side carry no stream, and the chamber
    takes the room's air and the fuel."""
    m = series.stage_model(kato, 0, front_open=False)
    assert (m.burns, m.enters) == (2, 2)
    p = m.products
    fuel_rate, air = 0.03, 0.03 * p.air * 1.2
    q = Balance(m).released(np.array([900.0, 900.0, 1500.0]), fuel_rate, air)
    assert q[0] == 0.0
    assert q[1] == 0.0
    assert q[2] == pytest.approx(air * p.h_air(p.t_air) + fuel_rate * p.fuel_enthalpy
                                 - burnt(p, fuel_rate, air, 1500.0).flow, rel=1e-12)  # fmt: skip


def test_a_start_is_tried_from_each_guess_in_turn() -> None:
    """A max fire's first consistent state: where the root finders can't converge from the first
    guess (here a residual with a minimum short of zero near it), the next is tried; with none
    converging, the firing is refused (`firing._consistent`)."""

    def resfn(t: float, y: np.ndarray, yp: np.ndarray, res: np.ndarray) -> None:
        x = float(y[0])
        res[0] = x * x + 1.0 if x < 5.0 else x - 6.0

    got = fi._consistent(resfn, np.array([0.0]), [0], 0.0, 1, (np.array([7.0]),))  # pyright: ignore[reportPrivateUsage]
    assert got[0] == pytest.approx(6.0)
    with pytest.raises(fi.FiringError, match="no consistent start"):
        fi._consistent(resfn, np.array([0.0]), [0], 0.0, 1, (np.array([1.0]),))  # pyright: ignore[reportPrivateUsage]


@pytest.mark.geometry
def test_a_max_fire_from_a_start_takes_the_starts_air(
    kato: ZoneModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """From cold a max fire's air is guessed from the draft with the gas at each of `START_GAS`;
    from a start (a stage's, lit by `series._lit`) the start's own air and fuel are the guess, not
    overwritten: on the merge with C3b, overwriting them sent Olsen's two-chamber kiln's front
    stage to the fire-out branch of the draft's balance, its nominal never reaching its cone."""
    seen: list[float] = []
    real = fi._start_air  # pyright: ignore[reportPrivateUsage]

    def spy(model: ZoneModel, lay: Layout, y: np.ndarray, t_gas: float) -> np.ndarray:
        seen.append(t_gas)
        return real(model, lay, y, t_gas)

    monkeypatch.setattr(fi, "_start_air", spy)
    fi.fire(kato, fi.MaxFire(), 60.0, sample=60.0)
    assert seen == list(fi.START_GAS)
    seen.clear()
    lit = series._lit(kato, layout(kato, True), None)  # pyright: ignore[reportPrivateUsage]
    fi.fire(kato, fi.MaxFire(), 60.0, sample=60.0, start=lit)
    assert seen == []


@pytest.mark.geometry
def test_a_face_has_one_balance_the_exchange_held_at_the_floor(kato: ZoneModel) -> None:
    """T⁴ rises again below absolute zero, so a face's balance had a second root there: on the
    merge with C3b, Olsen's two-chamber kiln's firebox roof started its max fire at −2247 K, and
    the stage after it found no consistent start. The exchange and the convection now take a
    face, its outer face where it has a zone behind it, and a setting at least `gas.T_MIN`, and
    the wall's own conduction keeps the face's row monotonic below it."""
    bal = Balance(kato)
    lay = bal.lay
    y = np.full(lay.size, 1200.0)
    hot = lay.walls[0][0]
    y[hot] = -2000.0
    y[lay.settings[0]] = -50.0
    t, eps = bal.temps(y, np.full(len(kato.gas), 1500.0))
    assert t[bal.i_face[0]] == T_MIN
    assert t[bal.i_set[0]] == T_MIN
    assert t[bal.i_face[1]] == pytest.approx(1200.0)
    assert np.all((eps > 0) & (eps <= 1))


def test_the_friction_factor_has_no_step_at_transition() -> None:
    """Darcy's friction: Idelchik's laminar k₁·64/Re below Re 2000, Colebrook from 2300, straight
    between (a bridge, so the max fire's Newton iteration has no step to fail on: Miravet's)."""
    rough, k1 = 0.02, 0.89
    below, at, mid = dr.darcy(1999.999, rough, k1), dr.darcy(2000.0, rough, k1), dr.darcy(
        2150.0, rough, k1)  # fmt: skip
    top = dr.darcy(2300.0, rough, k1)
    assert at == pytest.approx(below, rel=1e-5)
    assert at == pytest.approx(k1 * 64 / 2000)
    assert mid == pytest.approx((at + top) / 2)
    assert dr.darcy(2299.999, rough, k1) == pytest.approx(top, rel=1e-5)
    assert top > at  # Colebrook's rough pipe lies above the laminar value there


# --- Rule 6 seeding p.78 -------------------------------------------------------------------------


def _named(path: dr.Path, name: str) -> Element:
    def flat(els: tuple[Element, ...]) -> list[Element]:
        out: list[Element] = []
        for e in els:
            out += [x for b in e.parts for x in flat(b)] if e.kind == "parallel" else [e]
        return out

    return next(e for e in flat(path.elements) if e.name == name and e.kind != "column")


@pytest.mark.geometry
def test_rule_6_seeds_p78_where_nothing_on_the_path_is_sized() -> None:
    """La Borne (p.110): two chimneys, nothing sized, so C1 refuses its path. Asked for, Rule 6
    (pp.79–80) sizes the whole chimney section from the 11 ft (132 in) width, its side 33 in, the
    large side (the owner's answer, 2026-11-17), the two chimneys sharing it; and every path on it
    says so, naming that answer."""
    k = loads.design("la-borne")
    with pytest.raises(dr.NotModelledError, match=r"p\.78"):
        dk.kiln_path(k, inputs=pi.inputs("la-borne"))
    path = dk.kiln_path(k, inputs=pi.inputs("la-borne", rule6=True))
    note = path.steps[0].note or ""
    assert "Rule 6" in note
    assert "11-17-26-inputs.md §1" in note
    for end in (path, path.most()):
        chimney = _named(end, "chimney")
        assert chimney.branches == 2
        assert chimney.area == pytest.approx((132 / 4 * IN) ** 2 / 2)


@pytest.mark.geometry
def test_rule_6_is_never_under_nine_inches() -> None:
    """The Kannofen's 1.05 m (41.3 in) tunnel: a quarter of it is 10.3 in. A kiln under 36 in wide
    would get the 9 × 9 in a chimney is seldom under (p.80); an updraft, its exit flue p.78's of
    that section."""
    path = dk.kiln_path(loads.design("kannofen"), inputs=pi.inputs("kannofen", rule6=True))
    assert _named(path, "exit flue, sharp entrance").area == pytest.approx((1.05 / 4) ** 2)
    narrow = loads.design("kannofen")
    narrow = narrow.model_copy(update={"chamber": narrow.chamber.model_copy(
        update={"width": narrow.chamber.width * 30 / 41.3})})  # fmt: skip
    small = dk.kiln_path(narrow, inputs=pi.inputs("kannofen", rule6=True))
    assert _named(small, "exit flue, sharp entrance").area == pytest.approx((9 * IN) ** 2)
    assert {"la-borne", "kannofen"} <= pi.RULE_6
