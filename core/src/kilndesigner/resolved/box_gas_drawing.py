"""A box gas kiln's sheet: a front elevation, a front section, a side section, a plan and a
view, with a legend.

The views are laid out as Olsen shows the Kähler kiln (p.136): the front elevation as his
photograph of the open front (Fig. 5-20), cut through the door surround with the door's outline
dashed over it; the front section as his Fig. 5-17; the side section, door to the left, as his
Fig. 5-18. As for every kiln here the
sections are cut from the solid by the CAD kernel, and only the dimension lines and their labels
are worked from the geometry; a test holds them to the solid. What a section's plane misses but a
builder needs (the ports in the walls, the chimney's flue behind the back wall, the channels
under the floor, the setting's outline) is drawn dashed, and the legend says which is which.
"""

from __future__ import annotations

import math
import textwrap

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle

from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry, BoxSolid
from kilndesigner.resolved.drawing import (
    DIM,
    DOOR,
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
from kilndesigner.resolved.solid import MM

VIEW = (98.0, 104.0)  # in: each section's window, so the three are drawn to one scale
ABOVE = 20.0  # in: how much of the chimney a section shows over the arch before it is broken
SALT = "#7c3aed"
SPY = "#0e7490"
FT3 = 0.3048**3
NAMES = {
    "wall": "walls",
    "skewback": "skewbacks",
    "arch": "arch",
    "fill": "fill over the arch",
    "surround": "door surround",
    "port-block": "burner port blocks",
    "floor": "floor slab",
    "base": "base, sill and channel webs",
    "door": "door",
    "chimney": "chimney",
    "damper": "damper",
    "steel": "steel frame & tie rods",
}


def _top(g: BoxGeometry) -> float:
    """Where a section breaks the chimney off (in)."""
    return inches(g.crown) + ABOVE


def _middle(g: BoxGeometry) -> float:
    return (inches(g.bottom) + _top(g)) / 2 - 2.0


def _levels(ax: Axes, g: BoxGeometry, left: float) -> None:
    """The heights both sections share, down the left of the view."""
    out = left - 3.0
    vdim(ax, inches(g.bottom), -inches(g.slab + g.flue_height), out, label(g.base), ref=left)
    vdim(ax, -inches(g.slab), 0.0, out, f"{label(g.slab)} slab", ref=left)
    vdim(ax, 0.0, inches(g.height), out, f"{label(g.height)} to the arch line", ref=left)
    vdim(ax, inches(g.height), inches(g.top), out, label(g.top - g.height), ref=left)
    vdim(ax, inches(g.bottom), inches(g.top), out - 9.0, label(g.top - g.bottom), ref=out)


def _break(ax: Axes, g: BoxGeometry, x0: float, x1: float) -> None:
    """The chimney broken off, with its full height said."""
    y = _top(g) - 3.0
    ax.add_patch(
        Rectangle((x0 - 2, y), x1 - x0 + 4, 8, facecolor="white", edgecolor="none", zorder=3)
    )
    step = (x1 - x0 + 4) / 6
    xs = [x0 - 2 + i * step for i in range(7)]
    ax.plot(xs, [y + (0.8 if i % 2 else -0.8) for i in range(7)], color=INK, lw=0.8, zorder=4)
    ax.text(
        x1 + 3.0,
        y - 4.0,
        f"chimney carries on to\n{label(g.chimney_height)}\nabove the floor",
        fontsize=6,
        color=INK,
        va="top",
    )


def _front(ax: Axes, solid: BoxSolid) -> None:
    """Olsen's Fig. 5-17: across the chamber, looking to the back."""
    g = solid.geometry
    fill(ax, cut(solid, across(g.depth / 2 + 0.003)))
    half, out = inches(g.half), inches(g.outside_width) / 2
    high = inches(g.height)
    _levels(ax, g, -out)
    hdim(ax, -half, half, high * 0.62, f"{label(g.width)} inside")
    hdim(ax, -out, out, inches(g.bottom) - 7.0, f"{label(g.outside_width)} outside", ref=0.0)
    ax.text(out + 1.0, high * 0.82, f"{label(g.wall)}\nwall", color=DIM, fontsize=6, va="center")
    # The ports: off the section's plane, so dashed, with the block each sits in
    block, bore = inches(g.block), inches(g.port_diameter)
    for port in g.ports:
        side = -1 if port.wall == "left" else 1
        x0, z = min(side * half, side * out), inches(port.z)
        ax.add_patch(
            Rectangle(
                (x0, z - block / 2), out - half, block, fill=False, edgecolor=PORT, ls=":", lw=0.8
            )
        )
        ax.add_patch(
            Rectangle(
                (x0, z - bore / 2), out - half, bore, fill=False, edgecolor=PORT, ls="--", lw=0.9
            )
        )
        arrow(ax, (side * (out + 6.0), z), (side * (half - 7.0), z))
        where = "front" if port.wall == "left" else "back"
        ax.text(
            -half + 0.8 if side < 0 else out + 6.5,
            z + 0.8 if side < 0 else z,
            f"burner, {short(port.z)} up,\nnear the {where}",
            color=PORT,
            fontsize=6,
            ha="left",
            va="bottom" if side < 0 else "center",
        )
    # The right wall's spy holes, near the front, facing the left wall's burners
    spy = inches(g.wall_spy_diameter)
    for z in g.wall_spy_heights:
        ax.add_patch(
            Rectangle(
                (half, inches(z) - spy / 2),
                out - half,
                spy,
                fill=False,
                edgecolor=SPY,
                ls="--",
                lw=0.9,
            )
        )
    if g.wall_spy_heights:
        ax.text(
            out + 1.0,
            inches(max(g.wall_spy_heights)) - 5.0,
            f"spy holes ⌀{short(g.wall_spy_diameter)},\nnear the front",
            color=SPY,
            fontsize=6,
            va="center",
        )
    # The salt ports, through the right haunch
    x, _, z = g.salt_ports[0]
    reach = inches(g.arch) * 1.6
    cx, cz = math.cos(g.salt_slope), math.sin(g.salt_slope)
    ax.plot(
        [inches(x) - 1.5 * cx, inches(x) + reach * cx],
        [inches(z) - 1.5 * cz, inches(z) + reach * cz],
        color=SALT,
        ls="--",
        lw=1.4,
    )
    ax.text(
        inches(x) + reach * cx + 0.8,
        inches(z) + reach * cz + 0.8,
        f"salt ports ⌀{short(g.salt_diameter)},\nfront and back",
        color=SALT,
        fontsize=6,
        va="bottom",
    )
    # The setting, and the chimney's flue behind the back wall
    stack = inches(g.setting_width) / 2
    for sx in (-stack, stack):
        ax.plot([sx, sx], [0.0, high], color=SETTING, lw=0.7, ls="--")
    hdim(ax, -stack, stack, high * 0.3, f"{label(g.setting_width)} setting")
    flue, side = inches(g.chimney_width) / 2, inches(g.chimney_width / 2 + g.chimney_wall)
    for fx in (-flue, flue):
        ax.plot([fx, fx], [-inches(g.slab), _top(g)], color=HIDDEN, lw=0.7, ls="--")
    for fx in (-side, side):
        ax.plot([fx, fx], [inches(g.top), _top(g)], color=INK, lw=0.8)
    _break(ax, g, -side, side)
    ax.text(
        0,
        3.0,
        f"chimney flue {short(g.chimney_width)} × {short(g.chimney_depth)},\nbehind the back wall",
        fontsize=6,
        color=HIDDEN,
        ha="center",
        va="center",
    )
    ax.text(
        0,
        inches(g.bottom) - 2.0,
        f"{g.flues} exit flues {short(g.flue_height)} × {short(g.flue_width)} under the slab, "
        f"{short(g.web)} webs",
        fontsize=6,
        color=INK,
        ha="center",
        va="center",
    )
    ax.text(
        -out - 1.0,
        inches(g.top) + 4.0,
        f"arch {short(g.arch)} thick, {short(g.rise)} rise,\n{short(g.radius)} radius, on "
        f"skewbacks;\nits feet rest {short(g.lip)} on the walls;\nfilled level, "
        f"{short(g.cover)} over the crown",
        fontsize=6,
        color=INK,
        ha="right",
        va="bottom",
    )
    frame(ax, "FRONT SECTION A–A: across the chamber's middle", (0.0, _middle(g)), VIEW)


def _elevation(ax: Axes, solid: BoxSolid) -> None:
    """Olsen's Fig. 5-20: the open front, cut through the door surround, looking in. The door's
    outline and its spy holes are dashed over it."""
    g = solid.geometry
    fill(ax, cut(solid, across(-g.reveal / 2)))
    half, out = inches(g.half), inches(g.outside_width) / 2
    top, door_top = inches(g.top), inches(g.door_top)
    wide, low = half + inches(g.lap), -inches(g.lap)
    ax.add_patch(
        Rectangle(
            (-wide, low), 2 * wide, door_top - low, fill=False, edgecolor=DOOR, ls="--", lw=1.2
        )
    )
    for z in g.spy_heights:
        ax.add_patch(
            Circle(
                (0.0, inches(z)),
                inches(g.spy_diameter) / 2,
                fill=False,
                edgecolor=DOOR,
                ls="--",
                lw=0.9,
            )
        )
    hdim(ax, -half, half, inches(g.height) * 0.35, f"{label(g.width)} opening")
    hdim(ax, -wide, wide, top + 4.0, f"{label(2 * (g.half + g.lap))} door", ref=door_top)
    hdim(ax, -out, out, inches(g.bottom) - 7.0, f"{label(g.outside_width)} surround", ref=0.0)
    vdim(ax, low, door_top, out + 4.0, f"{label(g.door_top + g.lap)} door", ref=wide)
    vdim(ax, -inches(g.slab), top, -out - 4.0, f"{label(g.top + g.slab)} surround", ref=-out)
    ax.text(
        0.0,
        top + 8.0,
        f"door {short(g.top_lap)} over the crown,\n{short(g.top - g.door_top)} below the top",
        fontsize=6,
        color=DOOR,
        ha="center",
        va="bottom",
    )
    ax.text(
        0.0,
        inches(g.height) * 0.65,
        f"door laps {short(g.lap)} each side and below;\nsurround shows "
        f"{short(g.wall - g.lap)} beside it",
        fontsize=6,
        color=DOOR,
        ha="center",
        va="center",
    )
    ax.text(0.0, -inches(g.slab) / 2, "sill", fontsize=6, color=INK, ha="center", va="center")
    frame(
        ax,
        "FRONT ELEVATION D–D: through the door surround, door dashed",
        (0.0, _middle(g)),
        VIEW,
    )


def _side(ax: Axes, solid: BoxSolid) -> None:
    """Olsen's Fig. 5-18: front to back on the centre line, the door to the left."""
    g = solid.geometry
    fill(ax, cut(solid, bd.Plane.YZ.offset(0.003 * MM)))
    front, face, far, back = inches(g.front), inches(g.face), inches(g.depth), inches(g.back)
    stack_back = inches(g.chimney_back)
    high = inches(g.height)
    _levels(ax, g, front)
    hdim(ax, 0.0, far, high * 0.62, f"{label(g.depth)} chamber")
    over = inches(g.top)
    hdim(ax, face, far, over + 4.0, f"{label(g.door_to_back)} door to back wall", ref=over)
    hdim(ax, front, stack_back, inches(g.bottom) - 9.0, label(g.chimney_back - g.front), ref=0.0)
    low = inches(g.bottom) - 1.5
    for x0, x1, text in (
        (front, face, f"door\n{short(g.door)}"),
        (face, 0.0, f"\n\nsurround\n{short(g.reveal)}"),
        (0.0, inches(g.gap), f"slot\n{short(g.gap)}"),
        (far, back, f"wall\n{short(g.wall)}"),
        (back, back + inches(g.chimney_depth), f"flue\n{short(g.chimney_depth)}"),
    ):
        ax.text((x0 + x1) / 2, low, text, fontsize=5.5, color=DIM, ha="center", va="top")
        ax.plot([x0, x0], [low + 0.3, inches(g.bottom)], color=DIM, lw=0.4)
        ax.plot([x1, x1], [low + 0.3, inches(g.bottom)], color=DIM, lw=0.4)
    ups = ", ".join(short(z).removesuffix(" in") for z in g.spy_heights)
    ax.text(
        face,
        over + 9.0,
        f"door, flat-topped, {short(g.top - g.door_top)} below the top,\n"
        f"with spy holes ⌀{short(g.spy_diameter)}\n{ups} in up",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    # The ports: the left wall's are seen beyond the section, the right wall's are in front of it
    block, bore = inches(g.block), inches(g.port_diameter)
    for port in g.ports:
        seen = port.wall == "left"
        y, z = inches(port.y), inches(port.z)
        ax.add_patch(
            Rectangle(
                (y - block / 2, z - block / 2),
                block,
                block,
                fill=False,
                edgecolor=PORT,
                ls=":",
                lw=0.8,
            )
        )
        ax.add_patch(
            Circle(
                (y, z),
                bore / 2,
                fill=seen,
                facecolor="#fecaca",
                edgecolor=PORT,
                ls="-" if seen else "--",
                lw=0.9,
            )
        )
    for _, y, z in g.salt_ports:
        ax.add_patch(
            Circle(
                (inches(y), inches(z)),
                inches(g.salt_diameter) / 2,
                fill=False,
                edgecolor=SALT,
                ls="--",
                lw=1.1,
            )
        )
    for z in g.wall_spy_heights:
        ax.add_patch(
            Circle(
                (inches(g.wall_spy_y), inches(z)),
                inches(g.wall_spy_diameter) / 2,
                fill=False,
                edgecolor=SPY,
                ls="--",
                lw=1.1,
            )
        )
    stack = inches(g.setting_depth) / 2
    mid = far / 2
    for y in (mid - stack, mid + stack):
        ax.plot([y, y], [0.0, high], color=SETTING, lw=0.7, ls="--")
    hdim(ax, mid - stack, mid + stack, high * 0.3, f"{label(g.setting_depth)} setting")
    # The gas's way out
    channel = -inches(g.slab + g.flue_height / 2)
    slot = inches(g.gap) / 2
    riser = back + inches(g.chimney_depth) / 2
    arrow(ax, (slot, high * 0.2), (slot, channel + 0.5))
    arrow(ax, (slot + 2.0, channel), (riser - 2.0, channel))
    arrow(ax, (riser, channel + 1.0), (riser, inches(g.crown) + ABOVE - 6.0))
    ax.text(
        stack_back + 1.5,
        inches(g.damper_height) + 3.0,
        "damper,\ndrawn open",
        fontsize=6,
        color=INK,
        va="bottom",
    )
    _break(ax, g, back - inches(g.chimney_wall), stack_back)
    frame(
        ax,
        "SIDE SECTION B–B: on the centre line, door to the left",
        ((front + stack_back) / 2 + 2.0, _middle(g)),
        VIEW,
    )


def _plan(ax: Axes, solid: BoxSolid) -> None:
    g = solid.geometry
    left = [p.z for p in g.ports if p.wall == "left"]
    level = min(left) if left else g.height / 2
    fill(ax, cut(solid, bd.Plane.XY.offset(level * MM)))
    out = inches(g.outside_width) / 2
    front, back = inches(g.front), inches(g.back)
    stack_back = inches(g.chimney_back)
    sw, sd = inches(g.setting_width), inches(g.setting_depth)
    mid = inches(g.depth) / 2
    ax.add_patch(
        Rectangle((-sw / 2, mid - sd / 2), sw, sd, fill=False, edgecolor=SETTING, ls="--", lw=0.8)
    )
    ax.text(0, mid + sd / 4, "setting", fontsize=6, color=SETTING, ha="center", va="center")
    # Under the floor: the slot, the channels and the collecting channel
    fw = inches(g.flue_width)
    for x in g.flue_centres:
        ax.add_patch(
            Rectangle(
                (inches(x) - fw / 2, 0.0), fw, back, fill=False, edgecolor=HIDDEN, ls="--", lw=0.7
            )
        )
        arrow(ax, (inches(x), inches(g.gap) + 2.0), (inches(x), back - 2.0))
    span = inches(g.channel_span)
    ax.add_patch(
        Rectangle(
            (-span / 2, back),
            span,
            inches(g.chimney_depth),
            fill=False,
            edgecolor=HIDDEN,
            ls="--",
            lw=0.7,
        )
    )
    ax.text(
        0,
        inches(g.gap) / 2,
        "slot down to the channels",
        fontsize=5.5,
        color=FLOW,
        ha="center",
        va="center",
    )
    # The burners: the cut passes through the lowest left port; the others are dashed
    bore = inches(g.port_diameter)
    half = inches(g.half)
    for port in g.ports:
        side = -1 if port.wall == "left" else 1
        y = inches(port.y)
        if abs(port.z - level) > 1e-9:
            ax.add_patch(
                Rectangle(
                    (min(side * half, side * out), y - bore / 2),
                    out - half,
                    bore,
                    fill=False,
                    edgecolor=PORT,
                    ls="--",
                    lw=0.9,
                )
            )
        arrow(ax, (side * (out + 5.0), y), (side * (half - 9.0), y))
    for x, y, _ in g.salt_ports:
        ax.add_patch(
            Circle(
                (inches(x), inches(y)),
                inches(g.salt_diameter) / 2,
                fill=False,
                edgecolor=SALT,
                ls="--",
                lw=1.1,
            )
        )
    hdim(ax, -out, out, front - 5.0, f"{label(g.outside_width)} outside", ref=front)
    vdim(ax, front, stack_back, -out - 4.0, label(g.chimney_back - g.front), ref=-out)
    ax.text(0, front - 1.8, "FRONT (door)", fontsize=6, color=INK, ha="center", va="center")
    ax.text(0, stack_back + 1.5, "chimney", fontsize=6, color=INK, ha="center", va="bottom")
    frame(
        ax,
        f"PLAN: section C–C, {short(level)} above the floor",
        (0.0, (front + stack_back) / 2 + 2.0),
        VIEW,
    )


def _view(ax: Axes, solid: BoxSolid) -> None:
    """The whole kiln from the front right, chimney and all: to look at, not to measure."""
    g = solid.geometry
    look = (0.0, g.depth / 2, g.chimney_height / 2)
    eye = (look[0] + 4.2, look[1] - 5.5, look[2] + 2.2)
    outside_view(ax, solid, eye, look, "VIEW from the front right")


def _legend(ax: Axes, kiln: BoxGasKiln, solid: BoxSolid) -> None:
    lines = [
        Line2D([], [], color=PORT, ls="--", lw=1.0, label="burner port off the section's plane"),
        Line2D([], [], color=PORT, ls=":", lw=1.0, label="its port block"),
        Line2D([], [], color=SALT, ls="--", lw=1.2, label="salt port off the section's plane"),
        Line2D([], [], color=SPY, ls="--", lw=1.2, label="wall spy hole off the section's plane"),
        Line2D([], [], color=DOOR, ls="--", lw=1.2, label="the door, in front of the elevation"),
        Line2D([], [], color=SETTING, ls="--", lw=0.9, label="the setting (stacking space)"),
        Line2D([], [], color=HIDDEN, ls="--", lw=0.9, label="flue hidden behind or below"),
        Line2D([], [], color=FLOW, lw=1.4, marker=">", label="flame and gas path (schematic)"),
    ]
    legend(ax, kiln.name, solid, NAMES, lines)


def _notes(ax: Axes, kiln: BoxGasKiln, g: BoxGeometry) -> None:
    notes_box(ax)
    facts = (
        f"Chamber {short(g.width)} wide, {short(g.depth)} deep behind a {short(g.reveal)} "
        f"door surround, {short(g.height)} to the arch line: {g.chamber_volume / FT3:.1f} cu ft "
        f"from door to back wall, {g.setting_volume / FT3:.1f} of it setting.  {len(g.ports)} "
        f"burner ports ⌀{short(g.port_diameter)} in {short(g.block)} blocks; two salt ports; "
        f"{len(g.wall_spy_heights)} spy holes in the right wall and "
        f"{len(g.spy_heights)} in the door; chimney "
        f"to {short(g.chimney_height)} above the floor."
    )
    ax.text(0.01, 0.93, textwrap.fill(facts, 150), fontsize=7.5, color=INK, va="top")
    ax.text(
        0.01,
        0.72,
        textwrap.fill(
            "The sections and the plan are cut from the solid model; the view is the same "
            "solid seen from outside. The gas path's flows and pressures are in the report. "
            "Not in the solid: the steel frame that holds the arch's thrust and carries the "
            "door, the door's hinges and clamps, and the burners. Walls, door, surround, "
            "arch and chimney are laid course by course.",
            150,
        ),
        fontsize=7,
        color=INK,
        va="top",
    )
    chosen_note(ax, kiln, 0.47, width=200, fontsize=5.6)


def draw(kiln: BoxGasKiln, solid: BoxSolid) -> Figure:
    """The kiln's sheet: an elevation, two sections, a plan and a view over a legend and the
    notes."""
    fig = Figure(figsize=(28, 9.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(
        2, 5, height_ratios=[4.2, 1], width_ratios=[1, 1, 1, 1, 0.62], hspace=0.05, wspace=0.02
    )
    _front(fig.add_subplot(grid[0, 1]), solid)
    _side(fig.add_subplot(grid[0, 2]), solid)
    _plan(fig.add_subplot(grid[0, 3]), solid)
    _view(fig.add_subplot(grid[0, 4]), solid)
    _legend(fig.add_subplot(grid[1, 0:2]), kiln, solid)
    _notes(fig.add_subplot(grid[1, 2:]), kiln, solid.geometry)
    _elevation(fig.add_subplot(grid[0, 0]), solid)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.03)
    return fig
