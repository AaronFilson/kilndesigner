"""Bricks laid one by one: rows, openings, and the mason's checks (``resolved.laid``)."""

from __future__ import annotations

import pytest

from kilndesigner.resolved import laid
from kilndesigner.resolved.laid import IN, Brick, row, without

M = "firebrick"


def block(
    x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, cut: bool = False
) -> Brick:
    low, high = (x0 * IN, y0 * IN, z0 * IN), (x1 * IN, y1 * IN, z1 * IN)
    return Brick("wall", 1, M, laid.STRAIGHT, low, high, cut)


def inches(b: Brick) -> list[float]:
    return [round(v / IN, 3) for v in (*b.low, *b.high)]


def test_the_shapes_are_the_standard_nine_inch_series() -> None:
    # docs/research/brick-shapes.md: 9 x 4½ x 2½; No. 1 arch 2½ to 2⅛; featheredge 2½ to ⅛
    assert laid.STRAIGHT.volume == pytest.approx(9 * 4.5 * 2.5 * IN**3)
    assert laid.ARCH_1.volume == pytest.approx(9 * 4.5 * (2.5 + 2.125) / 2 * IN**3)
    assert laid.FEATHEREDGE.volume == pytest.approx(9 * 4.5 * (2.5 + 0.125) / 2 * IN**3)
    assert laid.TWO_INCH.thickness + laid.FEATHEREDGE.thickness == pytest.approx(
        laid.STRAIGHT.width
    )
    assert laid.LONG_STRAIGHT.length == pytest.approx(13.5 * IN)


def test_a_row_is_whole_bricks_and_what_is_left_over_is_cut() -> None:
    bricks = row("wall", 3, M, "x", 0.0, 40.5 * IN, 1 * IN, 5 * IN)
    assert [round((b.high[0] - b.low[0]) / IN, 3) for b in bricks] == [9, 9, 9, 9, 4.5]
    assert [b.cut for b in bricks] == [False, False, False, False, True]
    assert inches(bricks[0]) == [0, 1, 5, 9, 5.5, 7.5]  # flat: 4½ across, 2½ high
    assert {(b.part, b.course, b.material) for b in bricks} == {("wall", 3, M)}
    # A half brick first breaks the joints with the course under it
    led = row("wall", 4, M, "x", 0.0, 40.5 * IN, 0.0, 0.0, first=4.5 * IN)
    assert [round((b.high[0] - b.low[0]) / IN, 3) for b in led] == [4.5, 9, 9, 9, 9]
    assert [b.cut for b in led] == [True, False, False, False, False]
    # Along the kiln and on edge (a rowlock): 2½ across, 4½ high
    (rowlock,) = row("door", 1, M, "y", 0.0, 9 * IN, 2 * IN, 1 * IN, on_edge=True)
    assert inches(rowlock) == [2, 0, 1, 4.5, 9, 5.5]
    assert rowlock.volume == pytest.approx(laid.STRAIGHT.volume)
    assert rowlock.middle == pytest.approx((3.25 * IN, 4.5 * IN))
    with pytest.raises(ValueError, match=r"a row from .* has no length"):
        row("wall", 1, M, "x", 1.0, 1.0, 0.0, 0.0)


def test_an_opening_is_cut_out_of_a_course() -> None:
    course = row("wall", 1, M, "x", 0.0, 27 * IN, 0.0, 0.0)

    def cut(x0: float, x1: float, z0: float = 0.0) -> list[Brick]:
        low, high = (x0 * IN, -1 * IN, z0 * IN), (x1 * IN, 9 * IN, (z0 + 2.5) * IN)
        return without(course, low, high, "x")

    # Across a joint: each brick keeps its part outside the opening, as a cut piece
    left, right, last = cut(6, 12)
    assert (inches(left)[0], inches(left)[3], left.cut) == (0, 6, True)
    assert (inches(right)[0], inches(right)[3], right.cut) == (12, 18, True)
    assert (inches(last)[0], inches(last)[3], last.cut) == (18, 27, False)
    # Inside one brick: two pieces of it
    assert [(inches(b)[0], inches(b)[3]) for b in cut(2, 4)] == [(0, 2), (4, 9), (9, 18), (18, 27)]
    # A brick wholly in the opening is gone
    assert [(inches(b)[0], inches(b)[3]) for b in cut(9, 18)] == [(0, 9), (18, 27)]
    # An opening in another course touches nothing
    assert cut(6, 12, z0=2.5) == course
    # Along the kiln
    (side,) = row("wall", 1, M, "y", 0.0, 9 * IN, 0.0, 0.0)
    pieces = without([side], (-1.0, 3 * IN, 0.0), (1.0, 5 * IN, 1.0), "y")
    assert [(inches(b)[1], inches(b)[4]) for b in pieces] == [(0, 3), (5, 9)]
    # A brick with an outline (an arch brick) is not a block to cut
    wedge = Brick("arch", 1, M, laid.ARCH_1, (0, 0, 0), (1, 1, 1), outline=((0, 0), (1, 0), (0, 1)))
    assert without([wedge], (0.2, 0.2, 0.2), (0.4, 0.4, 0.4), "x") == [wedge]


def test_two_bricks_in_one_place_are_found() -> None:
    a = block(0, 0, 0, 9, 4.5, 2.5)
    beside = block(9, 0, 0, 18, 4.5, 2.5)  # touching, not sharing
    above = block(0, 0, 2.5, 9, 4.5, 5)
    into = block(8, 0, 1, 17, 4.5, 3.5)  # an inch into a and beside, and into above
    assert laid.overlaps([a, beside, above]) == []
    found = laid.overlaps([above, into, a, beside])
    assert {(inches(p)[0], inches(q)[0]) for p, q in found} == {(0, 8), (9, 8), (8, 0)}
    # A brick with an outline is left to the solid's own test
    wedge = Brick("arch", 1, M, laid.ARCH_1, a.low, a.high, outline=((0, 0), (1, 0), (0, 1)))
    assert laid.overlaps([a, wedge]) == []
    assert wedge.volume == pytest.approx(0.5 * 4.5 * IN)  # its outline's area by its length


def test_a_brick_that_would_not_stay_is_found() -> None:
    under = [block(0, 0, 0, 9, 4.5, 2.5), block(18, 0, 0, 27, 4.5, 2.5)]  # a 9 in opening
    over_opening = block(9, 0, 2.5, 18, 4.5, 5)  # bears on nothing
    half_on = block(4.5, 0, 2.5, 13.5, 4.5, 5)  # its middle over the opening's edge
    lintel = block(6.75, 0, 2.5, 20.25, 4.5, 5)  # 2¼ in on each side
    bonded = block(0, 0, 2.5, 9, 4.5, 5)
    assert laid.unsupported([*under, bonded, lintel]) == []
    assert laid.unsupported([*under, over_opening, half_on]) == [over_opening, half_on]
    # The ground holds what stands on it, wherever the ground is
    assert laid.unsupported(under, ground=1.0) == under
    # An arch brick holds itself up: not this check's to judge
    wedge = Brick("arch", 1, M, laid.ARCH_1, (0, 0, 1), (1, 1, 2), outline=((0, 1), (1, 1), (0, 2)))
    assert laid.unsupported([wedge]) == []


def test_a_joint_that_does_not_break_is_found() -> None:
    a, b = block(0, 0, 0, 9, 4.5, 2.5), block(9, 0, 0, 18, 4.5, 2.5)
    square_on = block(0, 0, 2.5, 9, 4.5, 5)
    lapped = block(4.5, 0, 2.5, 13.5, 4.5, 5)
    half = block(9, 0, 2.5, 13.5, 4.5, 5, cut=True)  # on one brick, larger than itself
    assert laid.stacked([a, b, square_on, lapped, half]) == [square_on]
    wedge = Brick("arch", 1, M, laid.ARCH_1, a.low, a.high, outline=((0, 0), (1, 0), (0, 1)))
    assert laid.stacked([wedge]) == []


def test_the_bill_counts_two_halves_as_one_brick() -> None:
    whole = row("wall", 1, M, "x", 0.0, 18 * IN, 0.0, 0.0)
    halves = row("wall", 2, M, "x", 0.0, 13.5 * IN, 0.0, 2.5 * IN, first=4.5 * IN)
    halves += row("pier", 1, "ifb", "x", 0.0, 4.5 * IN, 9 * IN, 0.0)
    lines = laid.bill([*whole, *halves])
    assert [(n.material, n.shape, n.whole, n.pieces, n.bricks) for n in lines] == [
        ("firebrick", "9 in straight", 3, 1, 4),
        ("ifb", "9 in straight", 0, 1, 1),
    ]
    assert laid.count([*whole, *halves], "wall") == 4
    assert laid.count([*whole, *halves], "pier") == 1
    # Two halves are one brick; three are two
    two = [block(0, 0, 0, 4.5, 4.5, 2.5, cut=True), block(4.5, 0, 0, 9, 4.5, 2.5, cut=True)]
    assert laid.bill(two)[0].bricks == 1
    assert laid.bill([*two, block(9, 0, 0, 13.5, 4.5, 2.5, cut=True)])[0].bricks == 2


@pytest.mark.geometry
def test_each_brick_is_a_part_of_the_solid() -> None:
    a, b = row("wall", 2, M, "x", 0.0, 18 * IN, 0.0, 0.0)
    outline = ((0.0, 0.0), (2.5 * IN, 0.0), (0.125 * IN, 4.5 * IN), (0.0, 4.5 * IN))
    skew = Brick("skewback", 1, "ifb", laid.FEATHEREDGE, (0, 0, 0), (2.5 * IN, 9 * IN, 4.5 * IN),
                 outline=outline)  # fmt: skip
    made = laid.parts([a, b, skew])
    assert [(p.name, p.kind, p.material) for p in made] == [
        ("wall 2.1", "wall", "firebrick"),
        ("wall 2.2", "wall", "firebrick"),
        ("skewback 1.1", "skewback", "ifb"),
    ]
    assert made[0].solid.volume / 1000**3 == pytest.approx(laid.STRAIGHT.volume)
    # A featheredge stood on edge: the solid is the shape's own volume
    assert made[2].solid.volume / 1000**3 == pytest.approx(laid.FEATHEREDGE.volume)
    assert skew.volume == pytest.approx(laid.FEATHEREDGE.volume)
