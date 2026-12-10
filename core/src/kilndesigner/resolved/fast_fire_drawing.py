"""The fast-fire kiln's sheet: the kiln as its bricks, in the views the book draws it in.

The book draws this kiln in a cut-away view (Fig. 5-35), a section from the front (Fig. 5-36),
a plan of the firebox foundation's first course with every joint (Fig. 5-37) and a view of the
firebox (Fig. 5-39). The sheet has the same: a view with the arch and the door off, a section
across the kiln and one front to back, the foundation's first course and its second (which the
book does not draw), and a plan just over the floor. As for every kiln here the sections are
cut from the solid by the CAD kernel, and since the solid is the kiln's bricks, every joint in
a section is a joint as laid. Only the dimension lines and their labels are worked from the
geometry; a test holds them to the solid.

The chimney is fourteen feet of liners on a kiln five feet high: the sections stop a little
over the back wall and say how far it goes on, as the book's own drawing breaks it.
"""

from __future__ import annotations

import textwrap

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from kilndesigner.resolved import fast_fire, laid
from kilndesigner.resolved.drawing import (
    FLOW,
    HIDDEN,
    INK,
    PORT,
    SETTING,
    across,
    arrow,
    chosen_note,
    cut,
    fill,
    frame,
    hdim,
    inches,
    label,
    legend,
    notes_box,
    outside_view,
    short,
    vdim,
)
from kilndesigner.resolved.fast_fire import FastFireGeometry, FastFireKiln, FastFireSolid
from kilndesigner.resolved.solid import MM, Solid, fresh

VIEW = (96.0, 92.0)  # in: each section's and plan's window, so all are drawn to one scale
SHOWN = 78.0  # in over the ground: where the sections' window stops and the chimney goes on
OFF_CENTRE = 0.5 * laid.IN  # the side section's plane: bricks meet on the centre line itself
FT3 = 0.3048**3
NAMES = {
    fast_fire.FIREBOX: "firebox foundation",
    fast_fire.BASE: "chimney's platform",
    fast_fire.FLOOR: "floor: shelves and pieces of shelf",
    fast_fire.WALL: "walls, front piers and back wall",
    fast_fire.SKEWBACK: "skewbacks: a featheredge and a 2 in brick",
    fast_fire.ARCH: "arch",
    fast_fire.DOOR: "door, bricked up on edge",
    fast_fire.BAG: "bag walls, on edge",
    fast_fire.SHELF: "shelves, on the bag walls",
    fast_fire.CHIMNEY: "chimney: flue liners",
    fast_fire.STEEL: "frame: angle iron, bolted",
}
OPENED = (fast_fire.ARCH, fast_fire.DOOR)  # left off the view, to see in


def section_y(g: FastFireGeometry) -> float:
    """Where the section across the kiln is cut (m from the front): through the first shelf's
    middle, which is over the front firebox."""
    return g.shelves_front + g.shelf_wide / 2


def side_plane() -> bd.Plane:
    """The side section's plane: front to back, a little to the kiln's right of its centre
    line, seen from the kiln's right with the front to the left."""
    return bd.Plane(origin=(OFF_CENTRE * MM, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))


def plan_level(g: FastFireGeometry) -> float:
    """The floor plan's level (m over the ground): the exit flue's middle."""
    return g.floor + g.exit_height / 2


def _ground(ax: Axes, x0: float, x1: float) -> None:
    ax.plot([x0, x1], [0.0, 0.0], color=INK, lw=1.2)


def _dashed(ax: Axes, x0: float, y0: float, x1: float, y1: float, colour: str) -> None:
    ax.add_patch(
        Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, edgecolor=colour, ls="--", lw=0.9)
    )


def _chimney_note(ax: Axes, g: FastFireGeometry, x: float) -> None:
    ax.text(
        x,
        SHOWN - 1.0,
        f"chimney: {g.liners} liners of {short(g.liner)},\n{short(g.chimney_inside)} square "
        f"inside; it goes on to\n{label(g.chimney_top)} over the ground",
        fontsize=6,
        color=INK,
        ha="left",
        va="top",
    )


def _across(ax: Axes, solid: FastFireSolid) -> None:
    """Across the kiln through the first shelf, looking to the back: Fig. 5-36's section."""
    g = solid.geometry
    fill(ax, cut(solid, across(section_y(g))))
    half, inner = inches(g.half), inches(g.inside_width) / 2
    box, floor, spring = inches(g.firebox_top), inches(g.floor), inches(g.springing)
    crown, shelf = inches(g.crown), inches(g.shelf_long) / 2
    _ground(ax, -half - 24.0, half + 24.0)
    hdim(ax, -half, half, -7.0, f"{label(g.width)} over the walls", ref=0.0)
    hdim(ax, -inner, inner, floor + 0.62 * (spring - floor), f"{label(g.inside_width)} inside")
    over = floor + inches(g.bag_rows * g.tier) + 2.0
    hdim(ax, -shelf, shelf, over, f"{short(g.shelf_long)} shelf")
    hdim(ax, shelf, inner, over, short(g.side_space))
    vdim(ax, 0.0, box, -half - 5.0, f"{short(g.firebox_top)} firebox", ref=-half)
    vdim(ax, floor, spring, -half - 5.0, f"{label(g.springing - g.floor)} walls", ref=-half)
    vdim(ax, floor, crown, half + 8.0, f"{label(g.crown - g.floor)} floor to crown", ref=half)
    vdim(ax, 0.0, crown, half + 21.0, f"{label(g.crown)} to the crown", ref=half)
    # The exit flue and the chimney are behind the section
    flue = inches(g.exit_width) / 2
    _dashed(ax, -flue, floor, flue, floor + inches(g.exit_height), HIDDEN)
    out = inches(g.chimney_outside) / 2
    for x in (-out, out):
        ax.plot([x, x], [crown + inches(g.wide) + 1.0, SHOWN + 20.0], color=HIDDEN, lw=0.8, ls="--")
    _chimney_note(ax, g, out + 2.0)
    ax.text(
        0.0,
        floor - 2.6,
        f"exit flue {short(g.exit_width)} × {short(g.exit_height)} beyond,\nunder the first shelf",
        fontsize=5.5,
        color=HIDDEN,
        ha="center",
        va="top",
    )
    (x0, _, x1, _), _ = g.inlet_flues
    ax.annotate(
        f"inlet flue {short(g.wide)} × {short(g.channel)}\nthrough the floor;\nthe back "
        "firebox's is\nat the other side",
        ((inches(x0) + inches(x1)) / 2, floor - 0.5),
        (-half - 22.0, floor + 9.0),
        fontsize=6,
        color=PORT,
        ha="left",
        va="bottom",
        arrowprops={"arrowstyle": "-", "color": PORT, "lw": 0.5},
    )
    ax.text(
        half + 3.0,
        box / 2,
        "mouth of the front\nfirebox, open while\nfiring; the grate\nis not drawn",
        fontsize=6,
        color=INK,
        va="center",
    )
    # The air in at the mouth, the fire along the channel, up the flue and beside the bag wall
    up = (inches(x0) + inches(x1)) / 2
    arrow(ax, (half + 2.0, box * 0.3), (half - 8.0, box * 0.3))
    arrow(ax, (inner - 6.0, box * 0.55), (up + 5.0, box * 0.55))
    arrow(ax, (up, box * 0.6), (up, floor + 12.0))
    arrow(ax, (up + 1.0, floor + 15.0), (-shelf + 6.0, spring - 4.0))
    arrow(ax, (-2.0, spring - 2.0), (-2.0, floor + inches(g.bag_rows * g.tier) + 6.0))
    frame(
        ax, "SECTION A–A: across the kiln through the first shelf, looking back", (2.0, 36.0), VIEW
    )


def _side(ax: Axes, solid: FastFireSolid) -> None:
    """Front to back, the front to the left."""
    g = solid.geometry
    fill(ax, cut(solid, side_plane()))
    w, c, d = inches(g.wide), inches(g.channel), inches(g.depth)
    end = inches(g.depth + g.base_depth)
    box, floor, spring = inches(g.firebox_top), inches(g.floor), inches(g.springing)
    top, head = inches(g.top), inches(g.door_top)
    _ground(ax, -24.0, end + 24.0)
    for y in (w, 2 * w + c):
        hdim(ax, y, y + c, box * 0.35, f"{short(g.channel)} firebox")
    hdim(ax, 0.0, d, -7.0, f"{label(g.depth)} over the walls", ref=0.0)
    hdim(ax, d, end, -7.0, f"{short(g.base_depth)} platform", ref=0.0)
    hdim(ax, w, d - w, floor + 0.62 * (spring - floor), f"{label(g.inside_depth)} inside")
    vdim(ax, floor, head, -6.0, f"{label(g.door_top - g.floor)} door", ref=0.0)
    vdim(ax, 0.0, floor, -6.0, f"{short(g.floor)} to the floor", ref=0.0)
    vdim(ax, 0.0, top, -18.0, f"{label(g.top)} back wall and piers", ref=0.0)
    _chimney_note(ax, g, d + inches(g.chimney_outside) + 2.0)
    ax.text(
        d + inches(g.chimney_outside) + 2.0,
        floor + inches(g.exit_height) / 2,
        f"exit flue {short(g.exit_width)} × {short(g.exit_height)}\nthrough the back wall "
        f"and\nthe first liner, under a\n{short(g.lintel)} brick",
        fontsize=6,
        color=INK,
        va="center",
    )
    ax.text(
        -3.0,
        head + 2.0,
        f"hole {short(g.door_hole)} square\nat the door's top",
        fontsize=6,
        color=INK,
        ha="right",
        va="bottom",
    )
    front = inches(g.shelves_front)
    ax.text(
        (front + d - w) / 2,
        floor + inches(g.bag_rows * g.tier) + 2.0,
        f"{g.bag_rows * g.shelves_deep} shelves on the bag walls'\n{g.bag_rows} rows; "
        "the ware is not drawn",
        fontsize=6,
        color=SETTING,
        ha="center",
        va="bottom",
    )
    # Down before the shelves, along the floor's exit channel under them, out and up
    arrow(ax, ((w + front) / 2, spring - 6.0), ((w + front) / 2, floor + 5.0))
    arrow(ax, (front + 2.0, floor + 2.2), (d - w - 3.0, floor + 2.2))
    arrow(ax, (d - w, floor + 3.0), (d + inches(g.chimney_outside) / 2, floor + 5.0))
    middle = d + inches(g.chimney_outside) / 2
    arrow(ax, (middle, floor + 10.0), (middle, top + 6.0))
    frame(
        ax,
        f"SECTION B–B: front to back, {short(OFF_CENTRE)} right of the centre line",
        (end / 2 + 4.0, 36.0),
        VIEW,
    )


def _course(ax: Axes, solid: FastFireSolid, course: int) -> None:
    """A course of the firebox foundation and the chimney's platform, the front at the bottom.
    The first is Fig. 5-37's, and carries the dimensions."""
    g = solid.geometry
    fill(ax, cut(solid, bd.Plane.XY.offset((course - 0.5) * g.thick * MM)))
    half, w, c, d = inches(g.half), inches(g.wide), inches(g.channel), inches(g.depth)
    end, base = inches(g.depth + g.base_depth), inches(g.base_width) / 2
    bricks = sum(1 for p in solid.parts if p.name.startswith(f"{fast_fire.FIREBOX} {course}."))
    ax.text(0.0, -3.0, "FRONT", fontsize=6, color=INK, ha="center", va="center")
    for x, y, side in ((half + 2.0, w + c / 2, "left"), (-half - 2.0, 2 * w + 1.5 * c, "right")):
        ax.text(x, y, "mouth", fontsize=6, color=INK, ha=side, va="center")
    if course == 1:
        hdim(ax, -half, half, -8.0, f"{label(g.width)}: {g.width / g.brick:g} bricks", ref=0.0)
        vdim(ax, 0.0, d, -half - 12.0, f"{label(g.depth)}: {g.depth / g.brick:g} bricks", ref=-half)
        vdim(ax, w, w + c, half + 12.0, f"{short(g.channel)} firebox", ref=half)
        vdim(ax, 2 * w + c, 2 * (w + c), half + 12.0, f"{short(g.channel)} firebox", ref=half)
        hdim(ax, -base, base, end + 3.0, f"{short(g.base_width)} platform", ref=end)
        vdim(ax, d, end, base + 6.0, short(g.base_depth), ref=base)
        for x0, y0, x1, y1 in g.inlet_flues:
            _dashed(ax, inches(x0), inches(y0), inches(x1), inches(y1), PORT)
        note = f"course 1 and every odd course: {bricks} bricks, as Fig. 5-37 draws them"
    else:
        note = f"course 2 and every even course: {bricks} bricks, each corner turned the other way"
    ax.text(0.0, end + 9.0, note, fontsize=6, color=INK, ha="center", va="bottom")
    frame(
        ax,
        f"PLAN {'C–C' if course == 1 else 'D–D'}: the firebox foundation, course {course}",
        (0.0, end / 2 + 2.0),
        VIEW,
    )


def _plan(ax: Axes, solid: FastFireSolid) -> None:
    """Cut through the exit flue, just over the floor: the front at the bottom."""
    g = solid.geometry
    level = plan_level(g)
    fill(ax, cut(solid, bd.Plane.XY.offset(level * MM)))
    half, inner, w, d = inches(g.half), inches(g.inside_width) / 2, inches(g.wide), inches(g.depth)
    jamb, shelf, front = inches(g.door) / 2, inches(g.shelf_long) / 2, inches(g.shelves_front)
    liner = inches(g.chimney_inside) / 2
    for x0, y0, x1, y1 in g.inlet_flues:
        _dashed(ax, inches(x0), inches(y0), inches(x1), inches(y1), PORT)
    for i in range(g.shelves_deep):
        y = front + i * inches(g.shelf_wide + g.shelf_gap)
        _dashed(ax, -shelf, y, shelf, y + inches(g.shelf_wide), SETTING)
    hdim(ax, -inner, inner, d - w - 4.0, f"{label(g.inside_width)} inside")
    vdim(ax, w, d - w, -1.0, f"{label(g.inside_depth)} inside")
    hdim(ax, -jamb, jamb, -6.0, f"{label(g.door)} door", ref=0.0)
    hdim(ax, -half, half, -13.0, f"{label(g.width)} over the walls", ref=0.0)
    hdim(ax, shelf, inner, w + 2.0, short(g.side_space))
    vdim(ax, w, front, shelf - 3.0, short(g.shelves_front - g.wide))
    end = d + inches(g.chimney_outside)
    hdim(ax, -liner, liner, end + 3.0, f"{short(g.chimney_inside)} flue", ref=end)
    ax.text(
        half + 3.0,
        d / 2,
        f"shelves {short(g.shelf_wide)} × {short(g.shelf_long)},\n{short(g.shelf_gap)} apart "
        "and from\nthe back wall, on the\nbag walls each side;\nthe inlet flues are\nunder "
        "the floor's level\nat the side walls",
        fontsize=6,
        color=INK,
        va="center",
    )
    ax.text(0.0, -2.5, "FRONT: the door", fontsize=6, color=INK, ha="center", va="center")
    frame(
        ax,
        f"PLAN E–E: {short(level - g.floor)} above the floor, through the exit flue",
        (4.0, d / 2 + 8.0),
        VIEW,
    )


def _view(ax: Axes, solid: FastFireSolid) -> None:
    """The kiln from the front and its right, above, the arch and the door off: every brick
    of the walls, the bag walls and the shelves inside."""
    g = solid.geometry
    opened = Solid(g, tuple(fresh(p) for p in solid.parts if p.kind not in OPENED))
    look = (0.0, g.depth / 2, g.top / 2)
    eye = (look[0] + 2.6, look[1] - 4.2, look[2] + 2.4)
    outside_view(
        ax, opened, eye, look, "VIEW: from the front and the right, the arch and the door off"
    )
    low, high = ax.get_ylim()
    ax.set_ylim(low, min(high, low + 2.2 * (ax.get_xlim()[1] - ax.get_xlim()[0])))


def _legend(ax: Axes, kiln: FastFireKiln, solid: FastFireSolid) -> None:
    lines = [
        Line2D([], [], color=PORT, ls="--", lw=1.0, label="inlet flue, through the floor"),
        Line2D([], [], color=SETTING, ls="--", lw=0.9, label="the shelves, over the plan"),
        Line2D([], [], color=HIDDEN, ls="--", lw=0.9, label="beyond: exit flue, chimney"),
        Line2D([], [], color=FLOW, lw=1.4, marker=">", label="air and flame (schematic)"),
    ]
    legend(ax, kiln.name, solid, NAMES, lines)


def _notes(ax: Axes, kiln: FastFireKiln, solid: FastFireSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    apart = (fast_fire.CHIMNEY, fast_fire.SHELF, fast_fire.STEEL)
    bricks = solid.count(*(k for k in NAMES if k not in apart))
    facts = (
        f"A chamber {short(g.inside_width)} by {short(g.inside_depth)} inside and "
        f"{short(g.crown - g.floor)} to its crown, {g.chamber_volume / FT3:.1f} cu ft, over "
        f"two fireboxes {short(g.channel)} wide that cross under its floor, one mouth at each "
        f"side.  Two inlet flues {short(g.wide)} × {short(g.channel)} through the floor; one "
        f"exit flue {short(g.exit_width)} × {short(g.exit_height)}; chimney "
        f"{short(g.chimney_inside)} square.  {bricks} bricks, shelves and pieces as laid; the "
        "bill is in the report."
    )
    ax.text(0.01, 0.95, textwrap.fill(facts, 150), fontsize=7.5, color=INK, va="top")
    ax.text(
        0.01,
        0.74,
        textwrap.fill(
            "After Olsen's Figs. 5-35 to 5-47 (pp.139-142). Every brick in the sections is a "
            "brick of the model: the foundation as Fig. 5-37 draws its first course, the rest "
            "laid by rule (stretcher courses, the door and the bag walls on edge, "
            "HarbisonWalker's arch and skewback), each rule a choice the report lists. Laid "
            "dry and tight: the joint is in the brick's nominal size. The frame is Fig. 5-36's "
            f"sketch: {solid.count(fast_fire.STEEL)} lengths of angle, no rail across the "
            "door. Not in the solid: the grates, the ware and any shelf on posts, the "
            "frame's board, a damper. The fire's air is what the chimney "
            "draws and its wood is the stoker's: both are in the report, with the book's own "
            "firings beside them.",
            150,
        ),
        fontsize=7,
        color=INK,
        va="top",
    )
    chosen_note(ax, kiln, 0.4, width=300)


def draw(kiln: FastFireKiln, solid: FastFireSolid) -> Figure:
    """The kiln's sheet: a view, two sections and three plans over a legend and the notes."""
    fig = Figure(figsize=(24, 18.5), dpi=120, facecolor="white")
    grid = fig.add_gridspec(3, 3, height_ratios=[4, 4, 1.25], hspace=0.06, wspace=0.02)
    _view(fig.add_subplot(grid[0, 0]), solid)
    _across(fig.add_subplot(grid[0, 1]), solid)
    _side(fig.add_subplot(grid[0, 2]), solid)
    _course(fig.add_subplot(grid[1, 0]), solid, 1)
    _course(fig.add_subplot(grid[1, 1]), solid, 2)
    _plan(fig.add_subplot(grid[1, 2]), solid)
    _legend(fig.add_subplot(grid[2, 0]), kiln, solid)
    _notes(fig.add_subplot(grid[2, 1:]), kiln, solid)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.97, bottom=0.02)
    return fig
