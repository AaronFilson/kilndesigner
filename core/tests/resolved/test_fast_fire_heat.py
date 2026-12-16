"""Olsen's fast-fire kiln's heat and draft (``resolved.fast_fire_heat``), set against what The
Kiln Book prints of its firings (docs/modeling/olsen-fast-fire-figures.md)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from kilndesigner import library
from kilndesigner.resolved import fast_fire_heat as heat
from kilndesigner.resolved import stoked
from kilndesigner.resolved.fast_fire import FastFireGeometry, FastFireKiln
from kilndesigner.resolved.laid import IN
from kilndesigner.resolved.model import read
from kilndesigner.units import si
from kilndesigner.v2.heat import draft

ROOT = Path(__file__).resolve().parents[3]
DESIGN = ROOT / "examples" / "resolved" / "olsen-fast-fire.yaml"
LB = 0.45359237
SQ_IN = IN**2


def variant(**changes: Any) -> FastFireKiln:
    data = read(DESIGN)
    for path, new in changes.items():
        section, key = path.split("__")
        data[section][key] = {"value": new, "choice": "a test's value"}
    return FastFireKiln.model_validate(data)


@pytest.fixture(scope="module")
def kiln() -> FastFireKiln:
    return variant()


@pytest.fixture(scope="module")
def g(kiln: FastFireKiln) -> FastFireGeometry:
    return FastFireGeometry.of(kiln)


def test_the_shell_is_six_regions_each_to_its_outside(
    kiln: FastFireKiln, g: FastFireGeometry
) -> None:
    regions = {r.name: r for r in heat.regions(kiln)}
    assert list(regions) == [
        "arch",
        "side walls",
        "back wall",
        "front piers",
        "door",
        "firebox walls",
    ]
    segment = g.segment_area / SQ_IN
    flue = 9 * 7.5

    def faces(name: str) -> tuple[float, float]:
        r = regions[name]
        return r.area(0.0) / SQ_IN, r.area(r.thickness) / SQ_IN

    # The walls, floor to springing: inside 36 by 31½ in, outside 45 by 40½ in, 40 in high
    assert faces("side walls") == pytest.approx((2 * 31.5 * 40, 2 * 40.5 * 40))
    assert faces("back wall") == pytest.approx((36 * 40 + segment - flue, 45 * 40 + segment - flue))
    assert faces("front piers") == pytest.approx((9 * 40 + segment / 4, 18 * 40 + segment / 4))
    # The door: 27 in of the front, 2½ in thick, with its share of the section under the arch
    assert regions["door"].thickness == pytest.approx(2.5 * IN)
    assert faces("door") == pytest.approx((27 * 40 + 0.75 * segment,) * 2)
    # The arch: its inside 36.9 in round, its outside 4½ in further out and 40½ in long
    r, a = g.radius / IN, g.skew
    assert faces("arch") == pytest.approx((2 * a * r * 31.5, 2 * a * (r + 4.5) * 40.5))
    # Each firebox: its 40½ in outer wall and the 13½ in wall that closes it, 12½ in high
    assert faces("firebox walls") == pytest.approx((2 * 54 * 12.5,) * 2)
    assert regions["firebox walls"].material.id == "firebrick-medium-duty-smithfield"
    assert regions["arch"].material.id == "ifb-k23"


def test_the_loss_at_cone_ten_is_half_the_hard_bricks(kiln: FastFireKiln) -> None:
    loss = heat.steady_loss(kiln, kiln.rating.temperature.kelvin())
    assert loss.total == pytest.approx(19_840, abs=40)
    parts = {name: part.heat_flow for name, part in loss.parts.items()}
    assert parts["firebox walls"] / loss.total == pytest.approx(0.47, abs=0.01)
    assert parts["door"] > parts["back wall"] > parts["arch"] > parts["front piers"]
    assert parts["side walls"] == pytest.approx(3_550, abs=20)


def test_what_stands_in_the_gas_takes_its_heat_as_the_load_does(kiln: FastFireKiln) -> None:
    middle, bag, floor = heat.inside(kiln)
    brick = 2086.0  # kg/m³, the Smithfield brick's
    # The wall between the fireboxes: 36 by 4½ by 12½ in
    assert middle.mass == pytest.approx(36 * 4.5 * 12.5 * IN**3 * brick, rel=1e-3)
    # The bag walls: at each side a row 25 in long and two of 22 in (a 3 in opening in
    # each), 2½ by 4½ in
    assert bag.mass == pytest.approx(2 * (25 + 2 * 22) * 2.5 * 4.5 * IN**3 * brick, rel=1e-3)
    # The floor within the walls, less the two flues, at a 12 by 24 by 1 in shelf's 20.5 lb
    assert floor.mass == pytest.approx((36 * 31.5 - 2 * 4.5 * 13.5) / 288 * 20.5 * LB)
    assert heat.shelf_weight(kiln) == pytest.approx(20.5 * LB)
    assert heat.shelves_in_load(kiln) == pytest.approx(6)


def test_the_kiln_as_its_gas_sees_it(kiln: FastFireKiln, g: FastFireGeometry) -> None:
    hearth = heat.hearth(kiln)
    segment = g.segment_area / SQ_IN
    chamber = (
        36 * 31.5
        - 2 * 4.5 * 13.5
        + 2 * 31.5 * 40
        + 2 * (36 * 40 + segment)
        + 2 * g.skew * g.radius / IN * 31.5
    )
    box = 2 * 13.5 * 40.5 + 2 * 40.5 * 12.5 + 13.5 * 12.5
    shelves = 6 * 2 * 12 * 24
    assert hearth.area / SQ_IN == pytest.approx(chamber + 2 * box + shelves)
    assert hearth.area == pytest.approx(10.2, abs=0.01)
    assert hearth.volume == pytest.approx(g.chamber_volume + 2 * 13.5 * 40.5 * 12.5 * IN**3)
    # Past the setting: the chamber's plan less the shelves' 24 by 25 in
    area, edge, length = hearth.way
    assert area / SQ_IN == pytest.approx(36 * 31.5 - 24 * 25)
    assert edge / IN == pytest.approx(2 * (36 + 31.5) + 2 * (24 + 25))
    assert length / IN == pytest.approx(40)
    # The chimney: 9 in square in a 0.63 in wall, its front against the kiln for 51 in
    up = heat.stack(kiln)
    assert (up.height / IN, up.width / IN, up.depth / IN) == pytest.approx((168, 9, 9))
    assert (up.thickness / IN, up.shared / IN, up.shared_to / IN) == pytest.approx((0.63, 9, 51))
    # The wood: air-dried, any kind
    assert heat.wood(kiln).moisture == pytest.approx(0.12)
    assert heat.pace(kiln) * 3600 == pytest.approx(360)
    assert heat.atmosphere(kiln).at(1000.0) == 1.2
    assert heat.atmosphere(kiln).at(1200.0) == 0.9


def test_the_airs_way_from_the_mouths_to_the_chimneys_top(
    kiln: FastFireKiln, g: FastFireGeometry
) -> None:
    path = heat.route(kiln)
    names = [e.name for e in path.elements]
    assert names[:11] == [
        "air intakes, below and above the grate, in parallel",
        heat.CHANNELS,
        "up into the inlet flues",
        heat.INLET_FLUES,
        "out of the inlet flues, beside the bag walls",
        "into the floor's exit channel",
        heat.EXIT_CHANNEL,
        "the mouths up to the exit flue",
        "into the exit flue",
        heat.EXIT,
        "up into the chimney",
    ]
    assert names[-1] == "chimney top"
    by_name = {e.name: e for e in path.elements}
    # The mouths: 13½ in wide, 6¼ in under the bars and 5½ in over them, two of them
    intake = heat.intakes(g)
    assert intake.name.startswith(draft.INTAKE)
    assert "below the grate 169–169 in², above it 148–148 in²" in intake.note
    assert intake.area * intake.branches / SQ_IN == pytest.approx(2 * 13.5 * 6.25)
    # Two fireboxes, each its channel and its 4½ by 13½ in flue through the 1 in floor
    channel, flue = by_name[heat.CHANNELS], by_name[heat.INLET_FLUES]
    assert (channel.area / SQ_IN, channel.branches) == pytest.approx((13.5 * 12.5, 2))
    assert channel.length / IN == pytest.approx(40.5)
    assert (flue.area / SQ_IN, flue.length / IN) == pytest.approx((4.5 * 13.5, 1))
    # Under the first shelves, between the bag walls: 19 by 4½ in, the shelves' 25 in long
    under = by_name[heat.EXIT_CHANNEL]
    assert (under.area / SQ_IN, under.length / IN) == pytest.approx((19 * 4.5, 25))
    # The exit flue through the back wall and the liner's front
    out = by_name[heat.EXIT]
    assert (out.area / SQ_IN, out.length / IN) == pytest.approx((9 * 7.5, 4.5 + 0.63))
    # The mouths' middle is 6¼ in up, the exit flue's 17¼ in
    assert by_name["the mouths up to the exit flue"].rise / IN == pytest.approx(11)
    rises = sum(e.rise for e in path.elements if e.zone.startswith("chimney"))
    assert rises / IN == pytest.approx(168 - 4.75)


def test_at_cone_ten_the_chimney_draws_a_fire_of_three_hundred_kilowatts(
    kiln: FastFireKiln,
) -> None:
    rating = kiln.rating.temperature.kelvin()
    drawn = heat.settled(kiln, rating)
    assert drawn.products.air_ratio == 0.9
    assert drawn.air * 3600 == pytest.approx(284.1, abs=0.5)
    assert drawn.fuel * 3600 == pytest.approx(53.6, abs=0.2)
    assert drawn.gas - 273.15 == pytest.approx(1367, abs=2)
    assert drawn.lift == pytest.approx(40.6, abs=0.1)
    assert drawn.kept / 1000 == pytest.approx(70.8, abs=0.3)
    # The losses take all the lift; the turn up into the chimney takes two fifths of it
    losses = {name: lost for name, _, lost in drawn.terms}
    assert sum(losses.values()) == pytest.approx(drawn.lift, abs=0.01)
    assert losses["up into the chimney"] / drawn.lift == pytest.approx(0.40, abs=0.01)
    assert max(losses, key=lambda name: losses[name]) == "up into the chimney"
    # The fire kept clear draws a little less wood on the same chimney
    clear = heat.settled(kiln, rating, 1.2)
    assert clear.fuel < drawn.fuel
    assert clear.kept < drawn.kept


def test_the_firer_holds_the_air_at_the_mouths_and_at_the_damper(
    kiln: FastFireKiln, g: FastFireGeometry
) -> None:
    rating = kiln.rating.temperature.kelvin()
    wide_open = heat.gas_path(kiln, rating, 0.9)
    # The mouths are five times the exit flue (337½ against 67½ sq in): covered to a quarter
    # they still pass nearly all the air. A cover saves the mouths' glow, not the draft
    quarter = heat.gas_path(kiln, rating, 0.9, mouths=0.25)
    assert quarter.air / wide_open.air == pytest.approx(0.987, abs=0.003)
    intake = heat.route(kiln, mouths=0.25).elements[0]
    assert intake.k == pytest.approx(heat.intakes(g).k * 16)
    # The damper is what holds the air: a slab leaving half the flue draws 78 % of it, a
    # quarter 44 %
    half = heat.gas_path(kiln, rating, 0.9, damper=0.5)
    assert half.air / wide_open.air == pytest.approx(0.782, abs=0.005)
    assert heat.gas_path(kiln, rating, 0.9, damper=0.25).air / wide_open.air == pytest.approx(
        0.436, abs=0.005
    )
    assert half.kept < wide_open.kept
    # It stands in the chimney's second piece, at the back wall's top (63½ in up, the
    # pieces 42 in from the platform at 12½ in): a slot the flue's width and half its depth
    # through a shelf's thickness
    assert heat.damper_piece(kiln) == 1
    names = [e.name for e in heat.route(kiln, damper=0.5).elements]
    at = names.index(heat.DAMPER)
    assert names[at - 1 : at + 3] == [
        "chimney 2, its height",
        heat.DAMPER,
        f"{heat.DAMPER}, through the wall",
        "chimney 3, its flue",
    ]
    slot = heat.route(kiln, damper=0.5).elements[at]
    assert (slot.zone, slot.area / SQ_IN) == ("chimney 2", pytest.approx(9 * 4.5))
    assert half.leg(heat.DAMPER).loss > 0
    assert half.left_over == pytest.approx(0, abs=0.01)
    assert heat.DAMPER not in [e.name for e in heat.route(kiln).elements]
    # The most the open mouths can radiate: black at the ware's 1285 °C over 337½ sq in.
    # More than the fire leaves in the kiln over the shell's loss, so it is not taken off
    ambient = kiln.site.ambient.kelvin()
    by_hand = 5.670374e-8 * 337.5 * SQ_IN * (rating**4 - ambient**4)
    assert heat.mouths_glow(kiln, rating) == pytest.approx(by_hand)
    assert heat.mouths_glow(kiln, rating) / 1000 == pytest.approx(72.7, abs=0.1)
    assert heat.mouths_glow(kiln, rating, 0.5) == pytest.approx(by_hand / 2)
    assert heat.mouths_glow(kiln, rating) > wide_open.kept - heat.steady_loss(kiln, rating).total
    with pytest.raises(ValueError, match="a damper leaves a share of the flue open"):
        heat.route(kiln, damper=0.0)
    with pytest.raises(ValueError, match="the intakes are open by a share"):
        heat.route(kiln, mouths=1.5)


@pytest.mark.slow
def test_flat_out_it_beats_the_books_fastest_firing(kiln: FastFireKiln) -> None:
    # Table A-1: "in 1 hour and 55 minutes to Cone 10 flat", at 6000 ft. The model at sea
    # level, with the ground, the mouths' glow and the stoking by turns left out: sooner
    flat = heat.fire(kiln)
    assert flat.time_to_target is not None
    assert flat.time_to_target / 3600 == pytest.approx(1.48, abs=0.03)
    assert kiln.printed.fastest is not None
    fastest = si(kiln.printed.fastest.quantity("[time]"), "s")
    assert flat.time_to_target / fastest == pytest.approx(0.77, abs=0.02)
    assert flat.fuel_burned == pytest.approx(77, abs=2)
    assert all(s.hold == 0.0 and s.share > 0.99 for s in flat.stokes)
    assert not flat.followed
    empty = heat.fire(kiln, loaded=False)
    assert empty.time_to_target is not None
    assert empty.time_to_target / 3600 == pytest.approx(1.03, abs=0.03)


@pytest.mark.slow
def test_held_to_the_books_three_and_a_half_hours(kiln: FastFireKiln) -> None:
    # p.139: "capable of firing to Cone 10 in 3½ hours using a quarter of a cord of wood"
    paced = heat.fire(kiln, paced=True)
    assert paced.time_to_target is not None
    assert kiln.printed.capable is not None
    capable = si(kiln.printed.capable.quantity("[time]"), "s")
    assert paced.time_to_target / capable == pytest.approx(1.0, abs=0.01)
    # 76 kg of oven-dry wood: 190 lb as stoked at 12 % water. A cord of firewood is 2,000 to
    # 3,000 lb (combustion-and-masonry.md, [S49]): under four tenths of a quarter cord
    assert paced.fuel_burned == pytest.approx(76, abs=2)
    stoked_lb = paced.fuel_burned / (1 - 0.12) / LB
    assert stoked_lb == pytest.approx(190, abs=5)
    assert stoked_lb / (2000 / 4) < 0.4
    # The fire takes a quarter of the chimney's air at 500 °C and all of it at the end
    assert paced.at(773.15).share == pytest.approx(0.28, abs=0.02)
    assert paced.stokes[-1].share == pytest.approx(1.0, abs=0.02)


@pytest.mark.slow
def test_the_books_logged_firing_is_well_within_the_kiln(
    kiln: FastFireKiln, g: FastFireGeometry
) -> None:
    readings = heat.log(kiln)
    assert len(readings) == 17
    assert (readings[0][0], readings[-1][0]) == (300.0, 245 * 60.0)
    logged = heat.fire(kiln, logged=True)
    assert logged.followed
    assert logged.pace is None
    # Cone 10 down at 9:00, four hours and five minutes after lighting
    assert logged.time_to_target == pytest.approx(245 * 60, abs=60)

    def at(when: float) -> stoked.Stoke:
        return next(s for s in logged.stokes if s.time >= when - 1)

    # The first reading, 190 °C five minutes in, is more than the kiln's brick can do
    assert at(readings[0][0]).chamber < readings[0][1] - 5
    assert at(readings[0][0]).share == 1.0
    # From the second reading on the model keeps to the log, on a part of the chimney's air
    for when, wanted in readings[1:]:
        step = at(when)
        assert step.chamber == pytest.approx(wanted, abs=1.0)
        assert 0.2 < step.share < 0.7
        assert step.hold > 20
    assert logged.fuel_burned == pytest.approx(96, abs=2)
    # "Start with ¾-closed damper": to pass the fire's gas and take the lift it has no use
    # for, the model wants an opening of 0.19 to 0.31 of the flue at the readings from 20 to
    # 50 minutes
    flue = g.chimney_inside**2
    moist = kiln.fire.moisture.number()
    for when, _ in readings[1:4]:
        step = at(when)
        flow = step.air + step.fuel / (1 - moist)
        density = 101_325 * 0.029 / (8.314 * step.stack)
        least, most = stoked.opening(flow, density, step.hold)
        assert 0.17 < least / flue < most / flue < 0.33


def test_a_firing_follows_a_curve_or_holds_a_pace(kiln: FastFireKiln) -> None:
    burning = heat.stoker(kiln)
    ambient = kiln.site.ambient.kelvin()
    # A curve that asks nothing: the fire only keeps the kiln where it is
    still = stoked.curve([(600.0, ambient)], ambient)
    assert still(0.0) == still(300.0) == still(9000.0) == ambient
    held = stoked.fire(burning, target=1558.0, follow=still, limit_hours=0.05)
    assert held.followed
    assert all(s.chamber == pytest.approx(ambient, abs=0.5) for s in held.stokes)
    # A curve too steep for the kiln: flat out, all the chimney's air
    steep = stoked.curve([(60.0, 1500.0)], ambient)
    assert steep(30.0) == pytest.approx((ambient + 1500.0) / 2)
    hard = stoked.fire(burning, target=1558.0, follow=steep, limit_hours=0.05)
    flat = stoked.fire(burning, target=1558.0, limit_hours=0.05)
    assert [s.chamber for s in hard.stokes] == pytest.approx([s.chamber for s in flat.stokes])
    with pytest.raises(ValueError, match="follows a curve or holds a pace, not both"):
        stoked.fire(burning, target=1558.0, follow=still, pace=0.1)
    with pytest.raises(ValueError, match="in order of time"):
        stoked.curve([(600.0, 400.0), (600.0, 500.0)], ambient)


def test_a_brick_with_no_specific_heat_cant_stand_in_the_fire(kiln: FastFireKiln) -> None:
    bare = next(m.id for m in library.materials().values() if m.specific_heat is None)
    with pytest.raises(ValueError, match="has no sourced specific heat, so it can't be fired"):
        heat.inside(variant(bag_wall__material=bare))
    assert kiln.bag_wall.material.text() != bare


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"grate__bar": "2 in"}, "its bars thinner than their pitch"),
        ({"grate__width": "14 in"}, "no wider or longer than the channel"),
        ({"grate__length": "48 in"}, "no wider or longer than the channel"),
        ({"grate__height": "13 in"}, "their top above the floor and under the shelves"),
    ],
)
def test_a_grate_that_doesnt_fit_its_firebox_is_refused(
    change: dict[str, Any], reason: str
) -> None:
    with pytest.raises(ValueError, match=reason):
        FastFireGeometry.of(variant(**change))


def test_the_arch_segment_is_the_circles(g: FastFireGeometry) -> None:
    r, a = g.radius, g.skew
    assert g.segment_area == pytest.approx(r * r * (a - math.sin(a) * math.cos(a)))
    assert g.channel_length / IN == pytest.approx(40.5)
    assert g.setting_depth / IN == pytest.approx(25)


def test_gas_temperature_at_adiabatic_flame_boundary(
    kiln: FastFireKiln, monkeypatch: pytest.MonkeyPatch
) -> None:
    burning = heat.stoker(kiln)
    prod = burning.products(1.2)
    true_top = stoked.hottest(prod.fuel, prod.air_ratio, prod.t_air)
    assert stoked.gas_temperature(burning.hearth, prod, 0.01, 10.0, true_top) == pytest.approx(
        true_top, abs=1e-2
    )

    def _fake_hottest(*_args: object) -> float:
        return true_top - 1e-9

    monkeypatch.setattr(stoked, "hottest", _fake_hottest)
    assert stoked.gas_temperature(burning.hearth, prod, 0.01, 10.0, true_top - 1e-9) == (
        pytest.approx(true_top, abs=1e-2)
    )


def test_optional_and_invalid_logs(kiln: FastFireKiln) -> None:
    from kilndesigner.resolved import fast_fire
    from kilndesigner.resolved.model import Value

    empty = kiln.model_copy(update={"printed": fast_fire.FfPrinted()})
    assert heat.log(empty) == ()
    with pytest.raises(ValueError, match="no logged firing"):
        heat.fire(empty, logged=True)
    mismatch = kiln.model_copy(
        update={
            "printed": fast_fire.FfPrinted(
                log_times=[Value(value="1 h", choice="test")],
                log=[],
            )
        }
    )
    with pytest.raises(ValueError, match="differ"):
        heat.log(mismatch)


@pytest.mark.slow
def test_anderson_altitude_draft_and_table_5_2_log() -> None:
    from pathlib import Path

    from kilndesigner.resolved.model import read

    design = Path(__file__).parents[3] / "examples" / "resolved" / "fast-fire-anderson.yaml"
    kiln = FastFireKiln.model_validate(read(design))
    assert heat.route(kiln).pressure == pytest.approx(kiln.site.pressure())
    readings = heat.log(kiln)
    assert len(readings) == 7
    assert (readings[0][0], readings[-1][0]) == (1.5 * 3600, 10.0 * 3600)
    assert heat.fire(kiln).reached
    assert heat.fire(kiln, paced=True).reached
    logged = heat.fire(kiln, logged=True)
    assert logged.followed
    assert logged.reached
