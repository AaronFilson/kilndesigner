"""A groundhog's sheet: the view its one figure draws, then the sections a builder needs.

Olsen's Fig. 4-105 is a single sketch in perspective, from the front and a little to the
kiln's right, the vault drawn as if it were glass so the firebox, the riser and the ware
floor show. The first view here is that one: the solid seen from the same side with its
vault lifted off. The figure has no sections, so the rest are added: on the centre line front
to back, the front wall, across the ware floor, and a plan. As for every kiln here the
sections are cut from the solid by the CAD kernel, and only the dimension lines and their
labels are worked from the geometry; a test holds them to the solid.
"""

from __future__ import annotations

import textwrap

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle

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
from kilndesigner.resolved.groundhog import GroundhogKiln, HogGeometry, HogSolid
from kilndesigner.resolved.solid import MM, Solid, fresh

VIEW = (190.0, 160.0)  # in: each view's window, so all are drawn to one scale
FT3 = 0.3048**3
NAMES = {
    "floor": "floors",
    "fill": "fill behind the riser",
    "wall": "side walls and riser",
    "bank": "stone banked at the sides",
    "front": "end walls",
    "door": "door, bricked up",
    "arch": "vault",
    "chimney": "chimney",
}


def _middle(g: HogGeometry) -> float:
    """The height a view's window is centred on (in)."""
    return (inches(g.bottom) + inches(g.chimney_height)) / 2 + 4.0


def _ground(ax: Axes, g: HogGeometry, x0: float, x1: float) -> None:
    base = inches(g.bottom)
    ax.plot([x0, x1], [base, base], color=INK, lw=1.2)


def _side(ax: Axes, solid: HogSolid) -> None:
    """Front to back on the centre line, the firebox to the left."""
    g = solid.geometry
    fill(ax, cut(solid, bd.Plane.YZ.offset(0.003 * MM)))
    front, riser, back_in = inches(g.front), inches(g.firebox), inches(g.back_inside)
    back, flue, out = inches(g.back), inches(g.flue_back), inches(g.flue_back + g.chimney_wall)
    pit, low, crown = inches(g.pit), inches(g.bottom), inches(g.crown)
    top, high = inches(g.top), inches(g.chimney_height)
    _ground(ax, g, front - 30.0, out + 30.0)
    hdim(ax, 0.0, riser, pit + 6.0, f"{label(g.firebox)} firebox")
    hdim(ax, riser, back_in, crown * 0.45, f"{label(g.length)} ware floor")
    hdim(ax, front, out, low - 16.0, f"{label(g.overall_depth)} over all", ref=low)
    hdim(ax, back, flue, high + 3.0, f"{short(g.chimney_depth)} inside", ref=high)
    vdim(ax, pit, 0.0, front - 5.0, f"{short(g.step)} step", ref=front)
    vdim(ax, 0.0, crown, front - 16.0, f"{short(g.crown)} to the crown", ref=0.0)
    vdim(ax, 0.0, high, out + 8.0, f"{label(g.chimney_height)} chimney", ref=out)
    vdim(ax, low, high, out + 22.0, label(g.overall_height), ref=out)
    stack, tall = inches(g.setting_depth), inches(g.setting_height)
    start, piece = inches(g.setting_front), inches(g.setting_piece)
    # The setting's rows: pieces standing apart, the gas between them
    for y in sorted({inches(y) for _, y in g.setting_places}):
        ax.add_patch(
            Rectangle(
                (y - piece / 2, 0.0), piece, tall, fill=False, edgecolor=SETTING, ls="--", lw=0.8
            )
        )
    ax.text(start + stack / 2, tall + 1.5, "setting", fontsize=6, color=SETTING, ha="center")
    # The air in at the firebox floor, the flame over the riser, out at the back wall's foot
    arrow(ax, (front - 12.0, pit + 4.5), (4.0, pit + 4.5))
    arrow(ax, (riser - 10.0, pit + 10.0), (riser + 8.0, tall + 4.0))
    arrow(ax, (back_in - 14.0, tall + 3.0), (back_in - 2.0, 4.0))
    arrow(ax, ((back + flue) / 2, top + 6.0), ((back + flue) / 2, high + 12.0))
    ax.text(
        (front + riser) / 2,
        low - 2.0,
        "wood burns on the\nfirebox floor: no grate",
        fontsize=6,
        color=INK,
        ha="center",
        va="top",
    )
    ax.text(
        (riser + back_in) / 2,
        top + 5.0,
        f"one vault over the firebox and the ware floor, {short(g.vault)} thick: a "
        f"{short(g.ring)} ring and {short(g.vault - g.ring)} laid over it;\n"
        f"end walls {short(g.end)}, riser {short(g.riser)}, floors {short(g.floor)}",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    frame(
        ax,
        "SIDE SECTION B–B: on the centre line, firebox to the left",
        ((front + out) / 2 + 4.0, _middle(g)),
        VIEW,
    )


def _front(ax: Axes, solid: HogSolid) -> None:
    """Through the front wall, looking in: the door and the inlets along its foot."""
    g = solid.geometry
    fill(ax, cut(solid, across(g.front / 2)))
    out, reach = inches(g.outside_width) / 2, inches(g.overall_width) / 2
    pit, low, crown, top = inches(g.pit), inches(g.bottom), inches(g.crown), inches(g.top)
    left, right = (inches(x) for x in g.door_edges)
    head = inches(g.door_top)
    _ground(ax, g, -reach - 30.0, reach + 30.0)
    hdim(ax, -out, out, low - 9.0, f"{label(g.outside_width)} over the walls", ref=low)
    hdim(ax, left, right, head + 2.0, f"{short(g.door_width)} door")
    vdim(ax, pit, head, right + 5.0, f"{label(g.door_height)} door", ref=right)
    vdim(
        ax, pit, crown, -reach - 6.0, f"{label(g.crown + g.step)} firebox floor to crown", ref=-out
    )
    vdim(ax, low, top, -reach - 20.0, label(g.top - g.bottom), ref=-out)
    w, h = inches(g.inlet_width), inches(g.inlet_height)
    ax.text(
        reach + 4.0,
        pit + h / 2,
        f"{g.inlets} inlets {short(g.inlet_height)} × {short(g.inlet_width)}\non the firebox "
        f"floor,\n{g.inlets_in_door} of them in the door",
        fontsize=6,
        color=PORT,
        va="center",
    )
    for x in (*g.wall_inlets, *g.door_inlets):
        ax.add_patch(
            Rectangle((inches(x) - w / 2, pit), w, h, fill=False, edgecolor=PORT, ls="--", lw=0.8)
        )
    off = (
        f"{short(abs(g.door_left))} {'left' if g.door_left > 0 else 'right'} of"
        if g.door_left
        else "on"
    )
    ax.text(
        0.0,
        top + 5.0,
        f"front wall {short(g.end)} thick under the vault's end;\nthe door's middle "
        f"{off} the centre line",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    frame(ax, "FRONT WALL D–D: looking in, door bricked up", (4.0, _middle(g)), VIEW)


def _across(ax: Axes, solid: HogSolid) -> None:
    """Across the ware floor's middle, looking to the back wall and its exit flues."""
    g = solid.geometry
    y = g.firebox + (g.riser + g.length) / 2
    fill(ax, cut(solid, across(y + 0.003)))
    half, out = inches(g.half), inches(g.overall_width) / 2
    low, crown, top = inches(g.bottom), inches(g.crown), inches(g.top)
    high = inches(g.chimney_height)
    stack, tall = inches(g.setting_width) / 2, inches(g.setting_height)
    _ground(ax, g, -out - 30.0, out + 30.0)
    piece = inches(g.setting_piece)
    # Each piece of a row to its own height: the room the design keeps under the vault
    row = g.setting_places[: g.setting_across]
    for (x, _), height in zip(row, g.setting_heights, strict=True):
        ax.add_patch(
            Rectangle(
                (inches(x) - piece / 2, 0.0),
                piece,
                inches(height),
                fill=False,
                edgecolor=SETTING,
                ls="--",
                lw=0.8,
            )
        )
    hdim(ax, -stack, stack, tall * 0.3, f"{label(g.setting_width)} setting")
    ax.text(
        0.0,
        tall + 1.0,
        f"to {short(g.setting_under)} of the vault",
        fontsize=6,
        color=SETTING,
        ha="center",
    )
    hdim(ax, -half, half, low - 9.0, f"{label(g.width)} inside", ref=0.0)
    vdim(ax, 0.0, crown, -out - 6.0, f"{short(g.crown)} to the crown", ref=-half)
    vdim(ax, low, 0.0, -out - 18.0, f"{short(-g.bottom)} to the ground", ref=-out)
    w, h = inches(g.exit_width), inches(g.exit_height)
    for x in g.exit_places:
        ax.add_patch(
            Rectangle((inches(x) - w / 2, 0.0), w, h, fill=False, edgecolor=HIDDEN, ls="--", lw=0.9)
        )
    # The chimney beyond, as wide inside as the chamber
    reach = half + inches(g.chimney_wall)
    ax.plot(
        [-reach, -reach, reach, reach],
        [top * 0.2, high, high, top * 0.2],
        color=HIDDEN,
        lw=0.8,
        ls="--",
    )
    ax.text(
        0.0,
        high + 3.0,
        f"chimney beyond: {short(g.width)} by {short(g.chimney_depth)} inside,\n"
        f"its top {short(g.chimney_height)} over the ware floor",
        fontsize=6,
        color=HIDDEN,
        ha="center",
        va="bottom",
    )
    ax.text(
        out + 4.0,
        h / 2,
        f"{len(g.exit_places)} exit flues {short(g.exit_height)} × {short(g.exit_width)}\nin "
        "the back wall's foot,\nat the places the figure draws",
        fontsize=6,
        color=HIDDEN,
        va="center",
    )
    ax.text(
        out + 4.0,
        low / 2,
        "ware floor on fill;\nside walls down to\nthe firebox floor's level",
        fontsize=6,
        color=INK,
        va="center",
    )
    frame(ax, "SECTION A–A: across the ware floor, looking back", (6.0, _middle(g)), VIEW)


def _plan(ax: Axes, solid: HogSolid) -> None:
    """Cut through the exit flues, just over the ware floor: the front at the bottom."""
    g = solid.geometry
    level = g.exit_height / 2
    fill(ax, cut(solid, bd.Plane.XY.offset(level * MM)))
    half, out = inches(g.half), inches(g.overall_width) / 2
    front, riser, back_in = inches(g.front), inches(g.firebox), inches(g.back_inside)
    end = inches(g.flue_back + g.chimney_wall)
    for y in (riser, inches(g.firebox + g.riser)):
        ax.plot([-half, half], [y, y], color=HIDDEN, lw=0.7, ls="--")
    ax.text(0.0, riser / 2, "firebox,\na step down", fontsize=6, color=HIDDEN, ha="center")
    sd = inches(g.setting_depth)
    start = inches(g.setting_front)
    for x, y in g.setting_places:
        ax.add_patch(
            Circle(
                (inches(x), inches(y)),
                inches(g.setting_piece) / 2,
                fill=False,
                edgecolor=SETTING,
                ls="--",
                lw=0.8,
            )
        )
    ax.text(0.0, start + sd + 1.0, "setting", fontsize=6, color=SETTING, ha="center")
    hdim(ax, -half, half, riser * 0.8, f"{label(g.width)} inside")
    hdim(ax, -out, out, front - 9.0, f"{label(g.overall_width)} over all", ref=front)
    vdim(ax, 0.0, riser, -out - 6.0, f"{label(g.firebox)} firebox", ref=-half)
    vdim(ax, riser, back_in, -out - 6.0, f"{label(g.length)} ware floor", ref=-half)
    vdim(ax, front, end, out + 8.0, label(g.overall_depth), ref=out)
    ax.text(0.0, front - 3.0, "FRONT: the door", fontsize=6, color=INK, ha="center", va="center")
    ax.text(
        out + 4.0,
        (inches(g.back) + end) / 2,
        "chimney across\nthe back",
        fontsize=6,
        color=INK,
        ha="left",
        va="center",
    )
    frame(
        ax,
        f"PLAN C–C: {short(level)} above the ware floor",
        (2.0, (front + end) / 2 + 12.0),
        VIEW,
    )


def _view(ax: Axes, solid: HogSolid) -> None:
    """Fig. 4-105's view: from the front and the kiln's right, above, the vault lifted off
    so the firebox, the riser and the ware floor show as the figure shows them."""
    g = solid.geometry
    opened = Solid(g, tuple(fresh(p) for p in solid.parts if p.kind != "arch"))
    look = (0.0, (g.firebox + g.length) / 2, g.crown / 2)
    eye = (look[0] + 3.2, look[1] - 6.5, look[2] + 3.0)
    outside_view(ax, opened, eye, look, "VIEW: as Fig. 4-105, the vault lifted off")


def _legend(ax: Axes, kiln: GroundhogKiln, solid: HogSolid) -> None:
    lines = [
        Line2D([], [], color=PORT, ls="--", lw=1.0, label="inlet, off the section's plane"),
        Line2D([], [], color=SETTING, ls="--", lw=0.9, label="the setting (pieces on the floor)"),
        Line2D([], [], color=HIDDEN, ls="--", lw=0.9, label="beyond or below: exit flue, riser"),
        Line2D([], [], color=FLOW, lw=1.4, marker=">", label="air and flame (schematic)"),
    ]
    legend(ax, kiln.name, solid, NAMES, lines)


def _notes(ax: Axes, kiln: GroundhogKiln, g: HogGeometry) -> None:
    notes_box(ax)
    facts = (
        f"A vault {short(g.width)} across and {short(g.crown)} to its crown over a "
        f"{short(g.firebox)} firebox and a {short(g.length)} ware floor {short(g.step)} above "
        f"it: {g.chamber_volume / FT3:.1f} cu ft over the ware floor, "
        f"{g.firebox_volume / FT3:.1f} over the firebox.  {g.inlets} inlets, "
        f"{g.inlet_area / 0.0254**2:.0f} sq in; {len(g.exit_places)} exit flues, "
        f"{g.exit_area / 0.0254**2:.0f} sq in; chimney {g.chimney_area / 0.0254**2:.0f} sq in."
    )
    ax.text(0.01, 0.95, textwrap.fill(facts, 150), fontsize=7.5, color=INK, va="top")
    ax.text(
        0.01,
        0.77,
        textwrap.fill(
            "After Olsen's Fig. 4-105, which prints the width, the crown, the two lengths, the "
            "step, the chimney's height and depth and the two flue sizes, and nothing of the "
            "brick. The sections and the plan are cut from the solid model; the view is the "
            "same solid with its vault off. The fire's air is what the chimney draws and its "
            "wood is the stoker's: both are in the report. The stone banked against the sides "
            "(Fig. 4-107) is in the solid as far as the design sizes it and is not in the "
            "heat model. Not in the solid: the roof over the kiln, a damper. Walls, end walls, "
            "door, vault and chimney are laid course by course.",
            150,
        ),
        fontsize=7,
        color=INK,
        va="top",
    )
    chosen_note(ax, kiln, 0.36, width=175, fontsize=5.8)


def draw(kiln: GroundhogKiln, solid: HogSolid) -> Figure:
    """The kiln's sheet: the figure's view, three sections and a plan over a legend and the
    notes."""
    fig = Figure(figsize=(28, 9.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(
        2, 5, height_ratios=[4.2, 1], width_ratios=[0.8, 1, 1, 1, 1], hspace=0.05, wspace=0.02
    )
    _view(fig.add_subplot(grid[0, 0]), solid)
    _side(fig.add_subplot(grid[0, 1]), solid)
    _front(fig.add_subplot(grid[0, 2]), solid)
    _across(fig.add_subplot(grid[0, 3]), solid)
    _plan(fig.add_subplot(grid[0, 4]), solid)
    _legend(fig.add_subplot(grid[1, 0:2]), kiln, solid)
    _notes(fig.add_subplot(grid[1, 2:]), kiln, solid.geometry)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.03)
    return fig
