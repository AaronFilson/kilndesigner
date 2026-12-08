"""A chimney's own heat and a stoked fire on its draft (``chimney``, ``stoked``).

The checks are worked by hand or against another route to the same answer: a flue's sizes; the
one-face radiation form against the zone method it reduces from; the gas's fall up a piece
against the exponential law; a chimney warmed step by step against the steady one; the
chamber's gas against its own heat balance. The kiln is David Meaders's groundhog.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from kilndesigner import library
from kilndesigner.resolved import chimney, stoked
from kilndesigner.resolved import groundhog_heat as heat
from kilndesigner.resolved.build import load
from kilndesigner.resolved.chimney import Settled, Stack, Warming
from kilndesigner.resolved.firing import charge
from kilndesigner.resolved.groundhog import GroundhogKiln
from kilndesigner.resolved.stoked import Atmosphere, Stoked
from kilndesigner.thermal.surface import STEFAN_BOLTZMANN
from kilndesigner.thermal.wall import solve_wall
from kilndesigner.v2.heat import gas, gasrad
from kilndesigner.v2.heat.zone import duct_h

DESIGN = Path(__file__).parents[3] / "examples" / "resolved" / "meaders-groundhog.yaml"
ROOM = 294.0


@pytest.fixture(scope="module")
def kiln() -> GroundhogKiln:
    loaded = load(DESIGN)
    assert isinstance(loaded, GroundhogKiln)
    return loaded


@pytest.fixture(scope="module")
def burning(kiln: GroundhogKiln) -> Stoked:
    return heat.stoker(kiln)


@pytest.fixture(scope="module")
def smoke() -> gas.Products:
    return gas.products(gas.wood(0.18, 18.5e6), 1.2, ROOM)


def flue(**changes: float) -> Stack:
    """A flue 0.6 by 0.3 m and 2.4 m tall in 0.1 m of common brick, its 0.6 m front the
    kiln's wall for its first 0.9 m."""
    sizes: dict[str, float] = {
        "height": 2.4,
        "width": 0.6,
        "depth": 0.3,
        "thickness": 0.1,
        "shared": 0.6,
        "shared_to": 0.9,
        **changes,
    }
    return Stack(
        sizes["height"],
        sizes["width"],
        sizes["depth"],
        library.material("building-brick-common"),
        sizes["thickness"],
        0.9,
        shared=sizes["shared"],
        shared_to=sizes["shared_to"],
        pieces=round(sizes.get("pieces", 4)),
    )


# The flue


def test_a_flues_sizes_and_the_wall_each_piece_loses_through() -> None:
    stack = flue()
    assert stack.area == pytest.approx(0.18)
    assert stack.perimeter == pytest.approx(1.8)
    assert stack.hydraulic == pytest.approx(0.4)
    # The mean beam length of a long flue: 3.6 V/A is 0.9 of its hydraulic diameter
    assert stack.beam == pytest.approx(0.9 * 0.4)
    assert stack.piece == pytest.approx(0.6)
    assert stack.zones == ("chimney 1", "chimney 2", "chimney 3", "chimney 4")
    # The front is the kiln's for 0.9 m: all of the first piece, half of the second
    assert [stack.losing(i) for i in range(4)] == pytest.approx([1.2, 1.5, 1.8, 1.8])
    free = stack.wall(2, ROOM)
    assert free.area(0.0) == pytest.approx(1.8 * 0.6)
    # A free chimney's outside is eight thicknesses longer round than its inside
    assert free.area(0.1) == pytest.approx((1.8 + 0.8) * 0.6)
    assert stack.wall(0, ROOM).area(0.1) == pytest.approx((1.2 + 0.8 * 1.2 / 1.8) * 0.6)
    assert free.material.id == "building-brick-common"


def test_a_flue_is_the_draft_paths_pieces_each_its_own_zone() -> None:
    elements = flue().elements(0.1)
    assert [e.kind for e in elements] == ["duct", "column"] * 4
    assert [e.zone for e in elements[::2]] == list(flue().zones)
    assert [e.length for e in elements[::2]] == pytest.approx([0.6] * 4)
    # The gas comes in 0.1 m above the foot: that much less of the first piece lifts
    assert [e.rise for e in elements[1::2]] == pytest.approx([0.5, 0.6, 0.6, 0.6])
    assert sum(e.rise for e in flue().elements()) == pytest.approx(2.4)
    assert elements[0].name == "chimney 1, its flue"


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"height": 0.0}, "a height, a flue and walls"),
        ({"thickness": 0.0}, "a height, a flue and walls"),
        ({"pieces": 0}, "a height, a flue and walls"),
        ({"shared": 1.8}, "shares less than its whole perimeter"),
        ({"shared_to": 3.0}, "no higher than it stands"),
    ],
)
def test_a_flue_that_isnt_one_is_refused(changes: dict[str, float], why: str) -> None:
    with pytest.raises(ValueError, match=why):
        flue(**changes)


# The gas's radiation to the face round it


def test_one_faces_radiation_is_the_zone_method_for_one_surface() -> None:
    grey = gasrad.bordbar2014(1.2)
    area, eps, beam, partial = 3.0, 0.9, 0.5, 0.25
    through = np.exp(-grey.kappa * partial * beam)
    # The direct exchange areas by the mean beam length: the gas sees A(1 − τ) of the face,
    # the face sees Aτ of itself; the clear gas sees none and the face all of itself
    deas = (
        (np.array([[area]]), np.array([0.0])),
        *((np.array([[area * t]]), np.array([area * (1 - t)])) for t in through),
    )
    zone = gasrad.GasExchange(np.array([area]), deas, grey, partial)
    for t_gas, t_face in ((1500.0, 900.0), (700.0, 320.0), (1000.0, 1400.0)):
        by_zone = zone.net(t_gas, np.array([t_face]), np.array([eps]))[0]
        assert gasrad.enclosed(grey, partial * beam, t_gas, t_face, eps) * area == pytest.approx(
            by_zone
        )
    # A hotter face gives to the gas; equal temperatures exchange nothing
    assert gasrad.enclosed(grey, partial * beam, 1000.0, 1400.0, eps) < 0
    assert gasrad.enclosed(grey, partial * beam, 1200.0, 1200.0, eps) == pytest.approx(0.0)
    # To a cold black face it is the gas's emissivity times a black body's emission
    black = gasrad.enclosed(grey, partial * beam, 1500.0, 300.0, 1.0)
    emitted = grey.emissivity(1500.0, partial * beam) * STEFAN_BOLTZMANN * 1500.0**4
    assert black == pytest.approx(emitted, rel=5e-3)


def test_air_radiates_nothing_and_products_more_over_a_longer_beam(smoke: gas.Products) -> None:
    assert chimney.glow(gas.still_air(ROOM), 0.5, 1200.0, 600.0, 0.9) == 0.0
    near = chimney.glow(smoke, 0.2, 1200.0, 600.0, 0.9)
    far = chimney.glow(smoke, 0.8, 1200.0, 600.0, 0.9)
    assert 0 < near < far
    # The film is convection alone where nothing drives radiation, and more with a colder face
    stack = flue()
    rho, mu, k, cp = smoke.props(900.0)
    blown = duct_h(rho, mu, k, cp, 0.2 / (rho * stack.area), stack.hydraulic, stack.height)
    assert chimney.film(stack, smoke, 0.2, 900.0, 900.0) == pytest.approx(blown)
    lit = chimney.glow(smoke, stack.beam, 900.0, 400.0, 0.9) / 500.0
    assert chimney.film(stack, smoke, 0.2, 900.0, 400.0) == pytest.approx(blown + lit)


# The gas on its way up


def test_a_warmed_chimneys_gas_falls_by_the_exponential_law(smoke: gas.Products) -> None:
    stack = flue()
    flow, entering = 0.2, 1200.0
    rise = Settled(stack, ROOM).rise(smoke, flow, entering)
    assert entering > rise.gas[0] > rise.gas[1] > rise.gas[2] > rise.gas[3] > rise.leaving
    assert all(ROOM < face < mean for face, mean in zip(rise.faces, rise.gas, strict=True))
    assert rise.mean == pytest.approx(sum(rise.gas) / 4)
    assert rise.temps(stack) == dict(zip(stack.zones, rise.gas, strict=True))
    # The first piece by hand: NTU = hA/(ṁ c_p) at its own temperatures, and the gas leaves at
    # T_face + (T_in − T_face)e^(−NTU); its mean is the face's plus the fall over NTU
    face, mean = rise.faces[0], rise.gas[0]
    ntu = (
        chimney.film(stack, smoke, flow, mean, face)
        * stack.losing(0)
        * stack.piece
        / (flow * smoke.props(mean)[3])
    )
    leaves = face + (entering - face) * math.exp(-ntu)
    assert mean == pytest.approx(face + (entering - leaves) / ntu, rel=2e-3)
    # What the gas gives is what the walls conduct away, each at its own face's temperature
    lost = 0.0
    for i, at in enumerate(rise.faces):
        wall = stack.wall(i, ROOM)
        lost += solve_wall(wall.slabs, at, ROOM, wall.surface, area=wall.area).heat_flow
    assert rise.given == pytest.approx(lost, rel=0.01)
    assert rise.given == pytest.approx(flow * (smoke.h(entering) - smoke.h(rise.leaving)), rel=0.02)
    # No flow, or gas no warmer than the room: nothing to work
    for still in (Settled(stack, ROOM).rise(smoke, 0.0, 900.0), warmed(stack, smoke, 0.2, ROOM)):
        assert still.gas == (ROOM,) * 4
        assert still.given == 0.0


def warmed(stack: Stack, prod: gas.Products, flow: float, entering: float) -> chimney.Rise:
    return Settled(stack, ROOM).rise(prod, flow, entering)


def test_a_cold_chimney_takes_more_and_warms_to_the_steady_one(smoke: gas.Products) -> None:
    stack = flue()
    flow, entering = 0.2, 1200.0
    steady = warmed(stack, smoke, flow, entering)
    walls = Warming(stack, ROOM)
    assert walls.faces == (ROOM,) * 4
    walls.prepare(60.0)
    # Before any gas: the flue's air stands at its walls' temperature
    idle = walls.rise(smoke, 0.0, entering)
    assert idle.gas == pytest.approx((ROOM,) * 4)
    assert idle.given == 0.0
    first = walls.rise(smoke, flow, entering)
    assert first.given > 3 * steady.given
    assert first.leaving < steady.leaving - 50
    assert first.mean < steady.mean
    assert all(f < s for f, s in zip(first.faces, steady.faces, strict=True))
    walls.commit(first)
    assert walls.faces == first.faces
    # Held for days, the stepped chimney is the steady one
    last = first
    for _ in range(300):
        walls.prepare(1800.0)
        last = walls.rise(smoke, flow, entering)
        walls.commit(last)
    assert last.leaving == pytest.approx(steady.leaving, abs=3.0)
    assert last.faces == pytest.approx(steady.faces, abs=5.0)
    assert last.given == pytest.approx(steady.given, rel=0.03)


def test_the_build_sets_how_soon_a_chimney_warms(smoke: gas.Products) -> None:
    def after_an_hour(stack: Stack) -> chimney.Rise:
        walls = Warming(stack, ROOM)
        rise: chimney.Rise | None = None
        for _ in range(60):
            walls.prepare(60.0)
            rise = walls.rise(smoke, 0.05, 700.0)
            walls.commit(rise)
        assert rise is not None
        return rise

    brick = after_an_hour(flue())
    # A wall twice as thick is no different an hour in: the heat hasn't crossed the first
    thick = after_an_hour(flue(thickness=0.2))
    assert thick.leaving == pytest.approx(brick.leaving, abs=2.0)
    # Warmed through, the thicker wall loses less and its gas leaves hotter
    assert (
        warmed(flue(thickness=0.2), smoke, 0.05, 700.0).leaving
        > warmed(flue(), smoke, 0.05, 700.0).leaving
    )
    # A taller flue cools its gas further
    tall = after_an_hour(flue(height=4.8, shared_to=0.9))
    assert tall.leaving < brick.leaving - 20


# The stoker and the chamber's gas


def test_the_air_ratio_is_the_stokers() -> None:
    firing = Atmosphere(1.2, 0.9, 1173.15)
    assert firing.at(300.0) == 1.2
    assert firing.at(1173.15) == 0.9
    assert firing.at(1500.0) == 0.9
    with pytest.raises(ValueError, match="a fire that rich lays down soot"):
        Atmosphere(1.2, 0.5, 1173.15)


def test_the_chambers_gas_is_where_the_fires_heat_is_what_it_gives(burning: Stoked) -> None:
    hearth = burning.hearth
    assert hearth.beam == pytest.approx(3.6 * hearth.volume / hearth.area)
    # Wood at 18 % water: 18.5 MJ a dry kilogram less the heat to boil its water off (FAO)
    assert burning.heat_of_fuel / 1e6 == pytest.approx(18.5 - 2.44 * 0.18 / 0.82)
    prod = burning.products(1.2)
    assert prod.air == pytest.approx(1.2 * 5.9, rel=0.02)
    top = stoked.hottest(prod.fuel, 1.2, prod.t_air)
    assert prod.released(top) == pytest.approx(0.0, abs=1.0)
    assert stoked.hottest(prod.fuel, 1.0, prod.t_air) > top > 1800.0
    fuel, face = 0.03, 900.0
    still = stoked.convection(hearth, prod, 0.0, 1200.0)
    h = stoked.convection(hearth, prod, fuel * prod.mass, 1200.0)
    assert h > still > 0
    t_gas = stoked.gas_temperature(hearth, prod, fuel, h, face)
    assert face < t_gas < top
    given = stoked.exchange(hearth, prod, h, t_gas, face)
    assert fuel * prod.released(t_gas) == pytest.approx(given, rel=1e-4)
    by_hand = hearth.area * (
        chimney.glow(prod, hearth.beam, t_gas, face, hearth.emissivity) + h * (t_gas - face)
    )
    assert given == pytest.approx(by_hand)
    # A bigger fire runs its gas hotter over the same faces; no fire, and the gas is theirs
    assert stoked.gas_temperature(hearth, prod, 2 * fuel, h, face) > t_gas
    assert stoked.gas_temperature(hearth, prod, 0.0, h, face) == face
    # Faces hotter than the flame can be: the fire's gas cools them
    assert stoked.gas_temperature(hearth, prod, fuel, h, top + 100.0) < top + 100.0


def test_the_most_air_is_the_largest_flow_the_lift_carries() -> None:
    def spare(air: float) -> float:
        """Carried between 0.01 and 0.2 kg/s: too small a fire draws nothing."""
        return (air - 0.01) * (0.2 - air)

    carried = stoked._carried  # pyright: ignore[reportPrivateUsage]
    assert carried(spare, None) == pytest.approx(0.2)  # from a small flow up
    assert carried(spare, 0.05) == pytest.approx(0.2)  # from a flow it carries, up
    assert carried(spare, 0.5) == pytest.approx(0.2)  # from too large a flow, down
    assert carried(spare, 0.0) == pytest.approx(0.2)  # a last flow of nothing is no guide
    assert carried(lambda air: -1.0, None) == 0.0
    assert carried(lambda air: -1.0, 0.3) == 0.0


def test_held_at_a_temperature_the_losses_take_all_the_lift(burning: Stoked) -> None:
    drawn = stoked.settled(burning, 1400.0)
    prod = drawn.products
    assert prod.air_ratio == 0.9  # the design reduces from 900 °C
    assert drawn.fuel == pytest.approx(drawn.air / prod.air)
    assert drawn.flow == pytest.approx(drawn.air * prod.mass / prod.air)
    assert drawn.lift == pytest.approx(sum(loss for _, _, loss in drawn.terms), abs=1e-4)
    assert drawn.gas > 1400.0
    assert drawn.gas > drawn.rise.mean > drawn.rise.leaving > ROOM
    assert drawn.rise.entering == drawn.gas
    h = stoked.convection(burning.hearth, prod, drawn.flow, drawn.gas)
    given = stoked.exchange(burning.hearth, prod, h, drawn.gas, 1400.0)
    assert drawn.kept == pytest.approx(given, rel=0.01)
    # The lift by hand: each hot column's height times what its gas is lighter than the room
    room = burning.path.room_density
    columns = [e for e in burning.path.elements if e.kind == "column"]
    hot = {"chamber": drawn.gas, **drawn.rise.temps(burning.stack)}
    by_hand = sum(9.80665 * e.rise * (room - prod.props(hot[e.zone])[0]) for e in columns)
    assert drawn.lift == pytest.approx(by_hand, rel=1e-6)
    # Cooler, the stoker fires clear; any air ratio can be asked for
    assert stoked.settled(burning, 800.0).products.air_ratio == 1.2
    assert stoked.settled(burning, 1400.0, 1.0).kept > drawn.kept


def test_flat_out_nothing_is_held_back(kiln: GroundhogKiln, burning: Stoked) -> None:
    firing = stoked.fire(burning, target=1558.0, limit_hours=0.25)
    assert not firing.reached
    assert firing.pace is None
    assert len(firing.stokes) == 15
    assert len(firing.points) == 16
    assert [s.time for s in firing.stokes[:2]] == [60.0, 120.0]
    assert all(s.share == pytest.approx(1.0) for s in firing.stokes)
    assert all(s.air == pytest.approx(s.most_air) for s in firing.stokes)
    assert all(s.air_ratio == 1.2 for s in firing.stokes)
    first, last = firing.stokes[0], firing.stokes[-1]
    # A hard fire in a cold kiln: the gas far hotter than the ware, cooling up a cold chimney
    assert first.gas > first.chamber + 500
    assert first.gas > first.stack > first.top > ROOM
    # Each piece of the chimney, foot first: its gas, and its face still near the room's heat
    assert len(first.pieces) == len(first.faces) == burning.stack.pieces
    assert first.stack == pytest.approx(sum(first.pieces) / len(first.pieces))
    assert first.pieces[0] > first.pieces[-1] > first.faces[-1] > ROOM
    assert last.faces[0] > first.faces[0]
    assert last.chamber > first.chamber
    assert firing.power == max(s.heat for s in firing.stokes)
    assert first.heat == pytest.approx(first.fuel * burning.heat_of_fuel)
    assert 0 < first.kept < first.heat
    assert firing.points[1].flue == pytest.approx(first.heat - first.kept)
    assert firing.fuel_burned == pytest.approx(sum(s.fuel for s in firing.stokes) * 60.0)
    assert firing.at(first.chamber) is first
    assert firing.at(5000.0) is last
    # With a load in it the same fire climbs slower
    loaded = stoked.fire(burning, target=1558.0, limit_hours=0.25, held=charge(kiln.load))
    assert loaded.load_mass > 0
    assert loaded.stokes[-1].chamber < last.chamber
    assert loaded.points[-1].load > 0


def test_held_to_a_rate_the_fire_takes_a_share_of_the_air(burning: Stoked) -> None:
    rate = 100.0 / 3600
    firing = stoked.fire(burning, target=1558.0, pace=rate, limit_hours=1.0)
    assert firing.pace == rate
    assert firing.points[-1].chamber == pytest.approx(burning.ambient + 100.0)
    first, last = firing.stokes[0], firing.stokes[-1]
    # A small fire: a little of the air the chimney would draw, and the rest held back
    assert first.share < 0.1
    assert last.share < 0.2
    assert first.air < first.most_air
    # The chimney warms and pulls harder
    assert last.stack > first.stack + 50
    assert last.lift > 1.5 * first.lift
    assert last.fuel > first.fuel
    # Nearly all the lift is left for a damper or the stoker's bricks to take; either does it
    # as a sharp-edged opening, ṁ = C·A·√(2ρΔp) with C from 0.70 down to 0.65: bricks leaving
    # about a twentieth of the inlets' 243 sq in
    assert 0.8 * last.lift < last.hold < last.lift
    least, most = stoked.opening(last.air, burning.path.room_density, last.hold)
    by_hand = last.air / math.sqrt(2 * burning.path.room_density * last.hold)
    assert (least, most) == pytest.approx((by_hand / 0.70, by_hand / 0.65))
    assert 8 < least / 0.0254**2 < most / 0.0254**2 < 16
    assert stoked.opening(last.air, 1.2, 0.0) == (math.inf, math.inf)
    assert all(s.hold == 0.0 for s in stoked.fire(burning, target=1558.0, limit_hours=0.05).stokes)
    # The same climb held by the wood alone, inlets and damper open: the chimney's air is
    # several times the fire's need and leaves hot, so the fire is thinner and burns more
    # wood; it takes all the chimney draws but the last rung of the air ratio's ladder
    wide = stoked.fire(burning, target=1558.0, pace=rate, open_up=True, limit_hours=1.0)
    assert wide.opened
    assert not firing.opened
    assert [p.chamber for p in wide.points] == pytest.approx([p.chamber for p in firing.points])
    thin = wide.stokes[-1]
    assert thin.air_ratio > 3 * last.air_ratio
    assert thin.air > 5 * last.air
    assert thin.fuel > 2 * last.fuel
    assert 0.75 < thin.share <= 1.0
    assert thin.hold < 0.3 * last.hold
    assert thin.top > last.top + 100
    rungs = {
        round(math.log(s.air_ratio / 1.2) / math.log(stoked.OPEN_STEP), 3) for s in wide.stokes
    }
    assert all(r == round(r) for r in rungs)
    assert len(rungs) > 3
    # A rate no fire could give: flat out, as with none set
    hard = stoked.fire(burning, target=1558.0, pace=10.0, limit_hours=0.05)
    flat = stoked.fire(burning, target=1558.0, limit_hours=0.05)
    assert [s.chamber for s in hard.stokes] == pytest.approx([s.chamber for s in flat.stokes])
    # So slow a climb that the fire's own gas wouldn't draw its air: a fire is lit all the same
    slow = stoked.fire(burning, target=1558.0, pace=1.0 / 3600, limit_hours=0.05)
    assert slow.stokes[0].fuel > 0
    assert slow.stokes[0].share == 1.0
    assert slow.points[1].chamber == pytest.approx(burning.ambient + 1.0 / 60)
    # No climb asked for: no fire
    none = stoked.fire(burning, target=1558.0, pace=0.0, limit_hours=0.05)
    assert none.points[-1].chamber == pytest.approx(burning.ambient)
    unlit = stoked.fire(burning, target=1558.0, pace=0.0, open_up=True, limit_hours=0.05)
    assert [s.fuel for s in unlit.stokes] == [s.fuel for s in none.stokes]
    assert all(s.air_ratio == 1.2 for s in unlit.stokes)
    assert none.fuel_burned == pytest.approx(0.0, abs=1e-6)
    assert none.power == pytest.approx(0.0, abs=1.0)
    assert none.stokes[0].most_air == 0.0  # nothing is warm, so nothing is drawn
