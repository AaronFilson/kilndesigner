"""Olsen's fast-fire wood kiln laid brick by brick (``resolved.fast_fire``), set against what
The Kiln Book's figures print (docs/modeling/olsen-fast-fire-figures.md)."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.resolved import fast_fire, laid, steel
from kilndesigner.resolved.fast_fire import FastFireGeometry, FastFireKiln
from kilndesigner.resolved.laid import IN, Brick
from kilndesigner.resolved.model import read
from kilndesigner.resolved.solid import overlaps

ROOT = Path(__file__).resolve().parents[3]
DESIGN = ROOT / "examples" / "resolved" / "olsen-fast-fire.yaml"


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


@pytest.fixture(scope="module")
def bricks(kiln: FastFireKiln) -> list[Brick]:
    return fast_fire.bricks(kiln)


def spans(bricks: list[Brick], axis: int) -> list[tuple[float, float]]:
    return sorted((round(b.low[axis] / IN, 3), round(b.high[axis] / IN, 3)) for b in bricks)


def covers(b: Brick, x: float, y: float, z: float) -> bool:
    point = (x * IN, y * IN, z * IN)
    return all(b.low[k] < point[k] < b.high[k] for k in range(3))


def ring_by_hand(g: FastFireGeometry) -> float:
    """The arch's volume: twelve arch bricks and five straights, each a flat-faced slice
    between two radii, taking its share of the arch's angle by its inside face."""
    faces = [2.125] * 12 + [2.5] * 5
    slices = sum(math.sin(2 * g.skew * f / sum(faces)) for f in faces) / 2
    return slices * ((g.radius + g.wide) ** 2 - g.radius**2) * 31.5 * IN


def test_the_file_says_where_every_value_comes_from(kiln: FastFireKiln) -> None:
    assert kiln.kind == "fast-fire"
    assert len(kiln.values()) == 80
    assert [path for path, _ in kiln.choices()] == [
        "foundation.courses",
        "foundation.material",
        "chimney_base.width",
        "chimney_base.depth",
        "floor.thickness",
        "chamber.courses",
        "chamber.material",
        "exit.lintel",
        "door.courses",
        "door.material",
        "bag_wall.gap",
        "bag_wall.material",
        "shelves.material",
        "chimney.wall",
        "chimney.material",
        "frame.rail",
        "grate.height",
        "fire.moisture",
        "fire.heating_value",
        "fire.air_ratio",
        "fire.reducing_ratio",
        "fire.reduce_from",
        "fire.climb",
        "load.ware",
        "load.shelves",
        "load.material",
        "site.ambient",
        "rating.temperature",
    ]


def test_the_sizes_close_on_the_figures(g: FastFireGeometry) -> None:
    # Fig. 5-37's 45 by 40½ in, one brick's wall all round
    assert (g.inside_width / IN, g.inside_depth / IN) == pytest.approx((36, 31.5))
    # Five courses of 2½ in and a 1 in shelf; sixteen courses of wall
    assert g.firebox_top / IN == pytest.approx(12.5)
    assert g.floor / IN == pytest.approx(13.5)
    assert (g.springing - g.floor) / IN == pytest.approx(40)
    # The arch springs at the featheredge's slope: 2⅜ in over 4½ in, stood on edge
    assert math.tan(g.skew) == pytest.approx(2.375 / 4.5)
    assert g.radius / IN == pytest.approx(18 / math.sin(math.atan(2.375 / 4.5)))
    # Its rise is then 1.49 in to the foot of span: HarbisonWalker's 1½ in arch
    assert g.rise / IN == pytest.approx(4.459, abs=0.001)
    assert g.rise / IN / 3 == pytest.approx(1.5, abs=0.02)
    assert g.crown == pytest.approx(g.springing + g.rise)
    # The back wall passes the arch's top (rise and one brick): four courses more
    assert g.upper_courses == 4
    assert g.top / IN == pytest.approx(63.5)
    assert g.exit_courses == 3
    # Two rows of 18 in shelves midway on 40½ in: 2¼ in on the wall each side of a channel
    assert g.shelf_edge / IN == pytest.approx(2.25)
    # The inlet flues: 4½ by 13½ in (Fig. 5-39), at the channels' closed ends
    left, right = g.inlet_flues
    assert [v / IN for v in left] == pytest.approx([-18, 4.5, -13.5, 18])
    assert [v / IN for v in right] == pytest.approx([13.5, 22.5, 18, 36])
    # The chamber's space, by hand: its box and the segment under the arch
    r, a = g.radius / IN, g.skew
    by_hand = (36 * 40 + r * r * (a - math.sin(a) * math.cos(a))) * 31.5
    assert g.chamber_volume / IN**3 == pytest.approx(by_hand)
    assert g.chamber_volume / 0.3048**3 == pytest.approx(28.2, abs=0.05)
    # The door: eleven courses on edge are 49½ in, past the arch's top (40 + 4.46 + 4½ in
    # over the floor) and ½ in under the piers' top
    assert (g.door_top - g.floor) / IN == pytest.approx(49.5)
    assert (g.crown + g.wide - g.floor) / IN == pytest.approx(48.96, abs=0.005)
    assert (g.top - g.door_top) / IN == pytest.approx(0.5)
    # The shelves, 24 in across 36 in: 6 in each side for the fire to come up. Two of 12 in
    # with 1 in between and 1 in behind leave 5½ in in front (p.142 asks 4½ in or more)
    assert g.side_space / IN == pytest.approx(6)
    assert g.shelves_deep == 2
    assert (g.shelves_front - g.wide) / IN == pytest.approx(5.5)
    # A row of the bag wall and its shelf: 4½ and 1 in
    assert g.tier / IN == pytest.approx(5.5)
    # The chimney: seven two-foot liners, 9 in inside, standing on the platform (12½ in up)
    assert g.liners == 7
    assert g.chimney_outside / IN == pytest.approx(10.26)
    assert g.chimney_top / IN == pytest.approx(12.5 + 14 * 12)


def test_the_foundation_is_the_figures_bricks(g: FastFireGeometry, bricks: list[Brick]) -> None:
    firebox = [b for b in bricks if b.part == "firebox"]
    first = [b for b in firebox if b.course == 1]
    # Fig. 5-37, one course: the front and back walls five bricks, the middle wall four
    # between the two short walls of two bricks each. Eighteen.
    assert len(first) == 18
    assert not any(b.cut for b in first)
    across = [b for b in first if b.high[0] - b.low[0] > 5 * IN]
    assert Counter(round(b.low[1] / IN, 2) for b in across) == {0: 5, 18: 4, 36: 5}
    middle = [b for b in across if round(b.low[1] / IN, 2) == 18]
    assert spans(middle, 0) == [(-18, -9), (-9, 0), (0, 9), (9, 18)]
    along = [b for b in first if b.high[1] - b.low[1] > 5 * IN]
    # The front channel is closed at the kiln's left, the back channel at its right
    assert [(round(b.low[0] / IN, 2), *spans([b], 1)[0]) for b in along] == [
        (-22.5, 4.5, 13.5),
        (-22.5, 13.5, 22.5),
        (18, 18, 27),
        (18, 27, 36),
    ]
    # The second course turns each corner the other way: still eighteen, two of them halves
    second = [b for b in firebox if b.course == 2]
    assert (len(second), sum(b.cut for b in second)) == (19, 2)
    assert laid.count(second, "firebox") == 18
    # The mouths stay open in every course: nothing at the front channel's right end or the
    # back channel's left
    for z in (1, 3.5, 6, 8.5, 11):
        assert not any(covers(b, 20, 11, z) or covers(b, -20, 29, z) for b in firebox)
        assert any(covers(b, -20, 11, z) for b in firebox)
        assert any(covers(b, 20, 29, z) for b in firebox)


def test_the_counts_are_the_ones_the_figures_print(
    kiln: FastFireKiln, g: FastFireGeometry, bricks: list[Brick]
) -> None:
    # Fig. 5-39: "LOW DUTY FIREBRICK 90 required"
    assert kiln.printed.firebricks is not None
    assert laid.count(bricks, "firebox") == kiln.printed.firebricks.count() == 90
    # Fig. 5-37: "40 BRICKS FOR CHIMNEY FOUNDATION"
    assert kiln.printed.chimney_base_bricks is not None
    assert laid.count(bricks, "chimney-base") == kiln.printed.chimney_base_bricks.count() == 40
    # Fig. 5-39: "Add 6th row for high altitude 109 bricks required". Six courses of
    # eighteen are 108: one fewer than printed.
    six = fast_fire.foundation(g, "x", 6)
    assert laid.count(six, "firebox") == 108
    assert kiln.printed.firebricks_with_sixth_row is not None
    assert kiln.printed.firebricks_with_sixth_row.count() - 108 == 1
    # The whole bill
    assert [(n.material, n.shape, n.whole, n.pieces, n.bricks) for n in laid.bill(bricks)] == [
        ("firebrick-medium-duty-smithfield", "9 in straight", 136, 14, 146),
        ("ifb-k23", "13½ in straight", 1, 0, 1),
        ("ifb-k23", "9 in 2 in brick", 6, 2, 7),
        ("ifb-k23", "9 in featheredge", 6, 2, 7),
        ("ifb-k23", "9 in straight", 256, 84, 298),
        ("ifb-k23", "No. 1 arch", 36, 12, 42),
        ("mullite kiln shelf", "12 by 24 in shelf", 6, 0, 6),
        ("mullite kiln shelf", "18 in shelf", 4, 8, 6),
    ]
    # By part: the door is three bricks a course, the bag walls 25 in a row in the first
    # row and 22 in (a 3 in opening left) in each row of the two above it
    assert laid.count(bricks, "wall") == 249
    assert laid.count(bricks, "door") == 33
    assert laid.count(bricks, "bag-wall") == 16


def test_the_floor_is_shelves_with_the_inlet_flues_left_open(
    g: FastFireGeometry, bricks: list[Brick]
) -> None:
    floor = [b for b in bricks if b.part == "floor"]
    shelves = [b for b in floor if not b.cut]
    assert (len(shelves), len(floor)) == (4, 12)
    # The front row stops a brick short of the left short wall, the back row of the right
    assert spans(shelves, 0) == [(-22.5, -4.5), (-13.5, 4.5), (-4.5, 13.5), (4.5, 22.5)]
    assert spans(shelves, 1) == [(2.25, 20.25)] * 2 + [(20.25, 38.25)] * 2
    # All of the foundation's top is covered but the two flues
    covered = sum((b.high[0] - b.low[0]) * (b.high[1] - b.low[1]) for b in floor) / IN**2
    assert covered == pytest.approx(45 * 40.5 - 2 * 4.5 * 13.5)
    for x0, y0, x1, y1 in g.inlet_flues:
        x, y = (x0 + x1) / 2 / IN, (y0 + y1) / 2 / IN
        assert not any(covers(b, x, y, 13) for b in floor)
        assert not any(covers(b, x, y, 6) for b in bricks)  # the channel under it


def test_the_walls_leave_the_door_and_the_exit_flue(
    g: FastFireGeometry, bricks: list[Brick]
) -> None:
    walls = [b for b in bricks if b.part == "wall"]
    assert max(b.course for b in walls) == 20
    floor = g.floor / IN
    for course in range(1, 21):
        z = floor + 2.5 * course - 1.25
        row = [b for b in walls if b.course == course]
        # The door, 27 in clear between the piers, in every course
        assert not any(covers(b, x, 2.25, z) for b in row for x in (-13, 0, 13))
        assert all(any(covers(b, x, 2.25, z) for b in row) for x in (-14, 14))
        # The exit flue, 9 by 7½ in at the back wall's foot
        open_here = not any(covers(b, x, 38, z) for b in row for x in (-4, 0, 4))
        assert open_here == (course <= 3)
        assert all(any(covers(b, x, 38, z) for b in row) for x in (-5, 5))
        # Side walls to the springing only; the back wall and the piers past the arch
        assert any(covers(b, -20, 20, z) for b in row) == (course <= 16)
    (lintel,) = [b for b in walls if b.shape is laid.LONG_STRAIGHT]
    assert lintel.course == 4
    assert spans([lintel], 0) == [(-6.75, 6.75)]


def test_the_arch_is_arch_bricks_and_straights_on_featheredge_skewbacks(
    g: FastFireGeometry, bricks: list[Brick]
) -> None:
    # HarbisonWalker's method for 36 in at this rise: 12 No. 1 arch and 5 straights a ring
    assert fast_fire.arch_mix(g) == (12, 5)
    arch = [b for b in bricks if b.part == "arch"]
    assert len(arch) == 17 * 4  # each row three bricks and a half along 31½ in
    rows = [next(b for b in arch if b.course == i) for i in range(1, 18)]
    assert [b.shape is laid.STRAIGHT for b in rows].count(True) == 5
    assert [i for i, b in enumerate(rows) if b.shape is laid.STRAIGHT] == [3, 6, 10, 13, 16]
    # It springs from the side walls' inside faces at their top, and ends there
    first, last = rows[0].outline, rows[-1].outline
    assert first is not None
    assert last is not None
    assert first[0] == pytest.approx((-18 * IN, g.springing))
    assert last[1] == pytest.approx((18 * IN, g.springing))
    # Each brick is flat-faced: the slice between its two joints, the arch's length long
    assert sum(b.volume for b in arch) == pytest.approx(ring_by_hand(g))
    r = g.radius
    # The bricks' inside faces add up to 1.4 % more than the arch's inside: trimmed to fit
    faces = 12 * 2.125 + 5 * 2.5
    assert faces / (2 * g.skew * r / IN) == pytest.approx(1.014, abs=0.001)
    # The rows break joint: alternate rows start with a half
    assert [b.cut for b in arch if b.course == 1] == [False, False, False, True]
    assert [b.cut for b in arch if b.course == 2] == [True, False, False, False]
    # A skewback each side: a 2 in brick on edge and a featheredge on edge, 3½ of each
    skews = [b for b in bricks if b.part == "skewback"]
    assert Counter(b.shape.name for b in skews) == {"9 in 2 in brick": 8, "9 in featheredge": 8}
    edge = next(b for b in skews if b.outline is not None and b.low[0] > 0)
    assert edge.outline is not None
    # The featheredge's slope runs up and out from the wall's inside edge
    assert edge.outline[1] == pytest.approx((18 * IN, g.springing))
    assert edge.outline[2] == pytest.approx((20.375 * IN, g.springing + 4.5 * IN))
    # The arch's last brick lies on that slope
    top = last[2]
    slope = (top[0] - 18 * IN) / (top[1] - g.springing)
    assert slope == pytest.approx(2.375 / 4.5)
    assert sum(b.volume for b in skews) == pytest.approx(
        2 * 3.5 * (laid.TWO_INCH.volume + laid.FEATHEREDGE.volume)
    )
    # A narrower kiln's arch wants a shape that is not laid here: refused
    with pytest.raises(ValueError, match=r"only No\. 1 arch bricks and straights are laid"):
        fast_fire.arch_mix(replace(g, width=27 * IN))


def test_the_door_is_bricks_on_edge_with_a_hole_at_its_top(
    g: FastFireGeometry, bricks: list[Brick]
) -> None:
    door = [b for b in bricks if b.part == "door"]
    assert max(b.course for b in door) == 11
    # 2½ in thick, flush with the piers' inside; 4½ in a course from the floor
    assert {(round(b.low[1] / IN, 3), round(b.high[1] / IN, 3)) for b in door} == {(2, 4.5)}
    first = [b for b in door if b.course == 1]
    assert spans(first, 0) == [(-13.5, -4.5), (-4.5, 4.5), (4.5, 13.5)]
    assert spans(first, 2) == [(13.5, 18)] * 3
    # The next course begins with a half, so every joint breaks
    second = [b for b in door if b.course == 2]
    assert spans(second, 0) == [(-13.5, -9), (-9, 0), (0, 9), (9, 13.5)]
    assert [b.cut for b in second] == [True, False, False, True]
    # The hole, 2½ in square at the top centre (p.141), and nowhere else
    top = g.door_top / IN
    assert not any(covers(b, 0, 3.25, top - 1.25) for b in door)
    assert any(covers(b, 0, 3.25, top - 3.5) for b in door)
    assert all(any(covers(b, x, 3.25, top - 1.25) for b in door) for x in (-1.5, 1.5))
    brick = laid.STRAIGHT.volume
    assert sum(b.volume for b in door) == pytest.approx(33 * brick - 2.5**3 * IN**3)
    # It closes the arch's open end: its top is over the arch's
    assert g.door_top > g.crown + g.wide


def test_the_bag_walls_carry_the_first_shelves(g: FastFireGeometry, bricks: list[Brick]) -> None:
    rows = [b for b in bricks if b.part == "bag-wall"]
    shelves = [b for b in bricks if b.part == "shelf"]
    floor = g.floor / IN
    # Fig. 5-44: a brick on edge at each side, under the shelves' ends
    low = [b for b in rows if b.course == 1]
    assert {(round(b.low[0] / IN, 3), round(b.high[0] / IN, 3)) for b in low} == {
        (-12, -9.5),
        (9.5, 12),
    }
    assert spans(low, 2) == [(floor, floor + 4.5)] * 6
    # Fig. 5-35: the rows end where the shelves do, front and back; the first row is tight
    for side in (-1, 1):
        first_row = [b for b in low if b.low[0] * side > 0]
        assert spans(first_row, 1) == [(10, 19), (19, 28), (28, 35)]
    # Two shelves on them, across the kiln, 1 in apart and 1 in off the back wall
    first = [b for b in shelves if b.course == 1]
    assert spans(first, 0) == [(-12, 12)] * 2
    assert spans(first, 1) == [(10, 22), (23, 35)]
    assert spans(first, 2) == [(floor + 4.5, floor + 5.5)] * 2
    # The rows above stand on the shelves, over the first. Fig. 5-35 draws the left ones
    # open in one place toward the back, away from their inlet flue at the front: a half
    # brick at the back, 3 in open, and the row tight from there to the front
    for course in (2, 3):
        left = [b for b in rows if b.course == course and b.low[0] < 0]
        assert spans(left, 0) == [(-12, -9.5)] * 3
        assert spans(left, 1) == [(10, 19), (19, 27.5), (30.5, 35)]
        assert [b.cut for b in sorted(left, key=lambda b: b.low[1])] == [False, True, True]
        # The right ones (not drawn) turned end for end: their flue is at the back
        right = [b for b in rows if b.course == course and b.low[0] > 0]
        assert spans(right, 0) == [(9.5, 12)] * 3
        assert spans(right, 1) == [(10, 14.5), (17.5, 26.5), (26.5, 35)]
        z = floor + (course - 1) * 5.5
        assert spans(left + right, 2) == [(z, z + 4.5)] * 6
        # Through the opening, and nowhere else along the row
        assert not any(covers(b, -11, 29, z + 2) for b in bricks)
        assert not any(covers(b, 11, 16, z + 2) for b in bricks)
        assert all(any(covers(b, -11, y, z + 2) for b in bricks) for y in (11, 20, 27, 31, 34))
    second = [b for b in shelves if b.course == 2]
    assert spans(second, 1) == [(10, 22), (23, 35)]
    assert spans(second, 2) == [(floor + 10, floor + 11)] * 2
    # Fig. 5-35 draws a third row and its shelves: six shelves in all, the top ones' top
    # 16½ in over the floor
    assert g.bag_rows == 3
    assert len(shelves) == 6
    assert max(b.high[2] for b in shelves) / IN == pytest.approx(floor + 16.5)
    # Fig. 5-47: under the first shelves, between the rows, the way to the exit flue is open
    # (4½ in high, 19 in wide), and so is the 6 in at each side where the fire comes up
    assert not any(covers(b, x, y, floor + 2) for b in bricks for x in (-9, 0, 9) for y in (6, 35))
    assert not any(covers(b, x, 20, floor + z) for b in bricks for x in (-15, 15) for z in (2, 30))
    # One row only: the shelves on it and nothing over them
    one = fast_fire.setting(replace(g, bag_rows=1), "brick", "shelf")
    assert Counter(b.part for b in one) == {"bag-wall": 6, "shelf": 2}
    # No opening asked for: every row tight
    tight = fast_fire.setting(replace(g, bag_gap=0.0), "brick", "shelf")
    assert Counter(b.part for b in tight) == {"bag-wall": 18, "shelf": 6}
    assert spans([b for b in tight if b.course == 3 and b.low[0] > 0], 1) == [
        (10, 19),
        (19, 28),
        (28, 35),
    ]


def test_the_frame_is_the_sketchs_uprights_and_rails(g: FastFireGeometry) -> None:
    section = steel.angle("L2x2x3/16")
    members = fast_fire.frame(g, section)
    assert Counter(m.role for m in members) == {"upright": 4, "top rail": 5, "half-way rail": 4}
    t, leg = 0.1875, 2.0
    # An upright wraps each corner outside the brick, from the ground to the piers' top
    uprights = [m for m in members if m.role == "upright"]
    assert {(round(m.heel[0] / IN, 4), round(m.heel[1] / IN, 4)) for m in uprights} == {
        (-22.5 - t, -t),
        (22.5 + t, -t),
        (-22.5 - t, 40.5 + t),
        (22.5 + t, 40.5 + t),
    }
    assert all(m.axis == "z" and m.length / IN == pytest.approx(63.5) for m in uprights)
    # The rails' tops: the uprights' top, and 36 in (0.57 of it: Fig. 5-36 draws 0.55 to 0.6)
    assert {round(m.heel[2] / IN, 3) for m in members if m.role == "top rail"} == {63.5}
    assert {round(m.heel[2] / IN, 3) for m in members if m.role == "half-way rail"} == {36.0}
    by_name = {m.name: m for m in members}
    # Round the top: the front's one length over both uprights, each side's the same
    assert by_name["front top rail"].length / IN == pytest.approx(45 + 2 * t)
    assert by_name["left top rail"].length / IN == pytest.approx(40.5 + 2 * t)
    # The back's rails stop either side of the chimney's liner, which stands on the wall
    for name in ("back top rail", "back half-way rail"):
        left, right = by_name[f"{name}, left"], by_name[f"{name}, right"]
        assert (left.heel[0] + left.length) / IN == pytest.approx(-10.26 / 2)
        assert right.heel[0] / IN == pytest.approx(10.26 / 2)
        assert (right.heel[0] + right.length) / IN == pytest.approx(22.5 + t)
    # No half-way rail across the front, where the door is
    assert "front half-way rail" not in by_name
    # 44 ft of angle at the AISC's 2.44 lb a foot
    length = 4 * 63.5 + (45 + 2 * t) + 4 * (22.5 + t - 5.13) + 4 * (40.5 + 2 * t)
    assert sum(m.length for m in members) / IN == pytest.approx(length)
    assert steel.weight(members) / 0.45359237 == pytest.approx(length / 12 * 2.44)
    assert leg * IN == pytest.approx(section.leg)
    with pytest.raises(ValueError, match="no angle 'L9x9x1'"):
        steel.angle("L9x9x1")


def test_the_kiln_stands_as_a_mason_would_check_it(
    g: FastFireGeometry, bricks: list[Brick]
) -> None:
    assert laid.overlaps(bricks) == []
    assert laid.unsupported(bricks) == []
    assert laid.stacked(bricks) == []
    # Why the exit flue has a 13½ in brick over it: a 9 in brick laid across the 9 in flue
    # bears on nothing, and the check finds it
    bare = fast_fire.walls(replace(g, lintel=9 * IN), "ifb-k23")
    (hanging,) = laid.unsupported([*fast_fire.floor(g, "shelf"), *bare], ground=g.firebox_top)
    assert (hanging.course, spans([hanging], 0)) == (4, [(-4.5, 4.5)])
    # A sixth course of foundation (high altitude) is laid and bonded the same way
    six = fast_fire.foundation(g, "x", 6)
    assert laid.overlaps(six) == laid.unsupported(six) == laid.stacked(six) == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"brick__length": "8 in"}, "the bricks are the standard 9 by 4½ by 2½ in"),
        ({"foundation__depth": "45 in"}, "the foundation's depth is its three walls"),
        ({"floor__shelf": "12 in"}, "two shelves side by side must leave one brick's width"),
        (
            {"foundation__channel": "18 in", "foundation__depth": "49.5 in"},
            "each shelf must be longer",
        ),
        ({"chamber__door": "36 in"}, "the door stands between two piers"),
        ({"foundation__courses": 0}, "a foundation of one course or more"),
        ({"exit__height": "8 in"}, "the exit flue is whole courses high"),
        ({"exit__lintel": "9 in"}, "spanned by the 13½ in straight"),
        ({"chamber__courses": 3}, "lower than the wall"),
        ({"chimney_base__depth": "13.5 in"}, "the chimney's base is whole bricks each way"),
        ({"door__courses": 10}, "the door's bricks, on edge, go up past the arch's top"),
        ({"door__courses": 12}, "no higher than the piers"),
        ({"door__hole": "4.5 in"}, "a hole at the top centre smaller than a course is high"),
        ({"shelves__thickness": "0 in"}, "the shelves lie across the kiln on the bag walls"),
        ({"shelves__gap": "-1 in"}, "the shelves lie across the kiln on the bag walls"),
        ({"bag_wall__rows": 0}, "one row or more of bricks on edge"),
        ({"bag_wall__rows": 8}, "all under the arch's springing"),
        ({"bag_wall__gap": "4 in"}, "no wider than the shelf less a brick"),
        ({"bag_wall__gap": "-1 in"}, "no wider than the shelf less a brick"),
        ({"frame__rail": "10 in"}, "over the fireboxes' mouths and under the arch's springing"),
        ({"frame__rail": "60 in"}, "over the fireboxes' mouths and under the arch's springing"),
        ({"shelves__length": "30 in"}, "a brick's width or more clear at each side"),
        ({"shelves__width": "30 in"}, "room for one shelf or more front to back"),
        ({"chimney__wall": "0 in"}, "the chimney is whole flue liners"),
        ({"chimney__height": "13 ft"}, "the chimney is whole flue liners"),
        ({"chimney__inside": "18 in"}, "no wider outside than the platform"),
        ({"chimney__inside": "8 in"}, "wide enough inside to take the exit flue"),
        ({"chimney__liner": "6 in", "chimney__height": "14 ft"}, "enters within the first liner"),
    ],
)
def test_a_kiln_that_cannot_be_laid_is_refused(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        FastFireGeometry.of(variant(**change))


@pytest.mark.geometry
def test_the_solid_is_the_bricks(kiln: FastFireKiln, g: FastFireGeometry) -> None:
    built = fast_fire.build(kiln)
    assert built.geometry == g
    assert len(built.parts) == 593
    assert Counter(p.kind for p in built.parts) == {
        "steel": 13,
        "chimney": 7,
        "firebox": 92,
        "chimney-base": 40,
        "floor": 12,
        "wall": 281,
        "skewback": 16,
        "arch": 68,
        "door": 40,
        "bag-wall": 18,
        "shelf": 6,
    }
    brick = laid.STRAIGHT.volume
    # Ninety bricks of foundation and forty of chimney base, by hand
    assert built.volume("firebox") == pytest.approx(90 * brick)
    assert built.volume("chimney-base") == pytest.approx(40 * brick)
    assert built.volume("arch") == pytest.approx(ring_by_hand(g))
    # Seven liners, each a tube 10.26 in outside and 9 in inside, less the exit flue's
    # 9 by 7½ in through the first one's front
    tube = (10.26**2 - 9**2) * 24
    assert built.volume("chimney") / IN**3 == pytest.approx(7 * tube - 9 * 7.5 * 0.63)
    first = next(p for p in built.parts if p.name == "chimney 1")
    assert first.material == "firebrick-medium-duty-smithfield"
    assert first.solid.volume / 25.4**3 == pytest.approx(tube - 9 * 7.5 * 0.63)
    # The outside is the foundation's 45 in with the frame's rails round it (3/16 in of
    # upright and a 2 in leg each way), the chimney's base behind it, the chimney's top
    box = built.compound.bounding_box()
    low, high = [v / 25.4 for v in box.min], [v / 25.4 for v in box.max]
    assert low == pytest.approx([-22.5 - 2.1875, -2.1875, 0], abs=1e-6)
    assert high == pytest.approx([22.5 + 2.1875, 58.5, 180.5], abs=1e-6)
    # The frame's thirteen lengths are its members' own solids: 381 cu in of angle
    assert built.volume("steel") / IN**3 == pytest.approx(381.1, abs=0.5)
    # No two bricks in one place, the arch against its skewbacks and the walls included;
    # and no length of the frame in a brick, a liner or another length
    assert overlaps(built) == []


def test_site_pressure_altitude_and_bounds() -> None:
    from kilndesigner.resolved.model import Site, Value

    sea = Site(ambient=Value(value="70 degF", choice="room"))
    assert sea.pressure() == pytest.approx(101325.0)
    aspen = Site(
        ambient=Value(value="70 degF", choice="room"),
        elevation=Value(value="8600 ft", choice="Aspen"),
    )
    assert aspen.pressure() == pytest.approx(73440.0, rel=0.01)
    with pytest.raises(ValueError, match="troposphere"):
        Site(
            ambient=Value(value="70 degF", choice="room"),
            elevation=Value(value="-100 m", choice="below"),
        ).pressure()
    with pytest.raises(ValueError, match="troposphere"):
        Site(
            ambient=Value(value="70 degF", choice="room"),
            elevation=Value(value="12000 m", choice="above"),
        ).pressure()


@pytest.mark.geometry
def test_anderson_high_altitude_fast_fire_builds_and_lays_cleanly() -> None:
    from pathlib import Path

    from kilndesigner.resolved.model import read

    design = Path(__file__).parents[3] / "examples" / "resolved" / "fast-fire-anderson.yaml"
    kiln = FastFireKiln.model_validate(read(design))
    g = FastFireGeometry.of(kiln)
    assert (g.courses, round(g.exit_width / IN, 2), round(g.lintel / IN, 2)) == (6, 13.5, 18.0)
    assert round(g.chimney_inside / IN, 2) == 13.5
    assert round(g.chimney_height / 0.3048, 2) == 18.0
    bricks = fast_fire.bricks(kiln)
    assert [b.shape for b in bricks if b.shape is laid.LINTEL_18] == [
        next(b.shape for b in bricks if b.shape is laid.LINTEL_18)
    ]
    assert laid.overlaps(bricks) == []
    assert laid.unsupported(bricks) == []
    assert laid.stacked(bricks) == []
    built = fast_fire.build(kiln)
    assert overlaps(built) == []
