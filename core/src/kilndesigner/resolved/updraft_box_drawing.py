"""An updraft box kiln's sheet: the views of Olsen's design patent for its frame, in the
patent's order, with a section across the chamber added, over a legend.

The patent (US Des. 251,248) draws a perspective with the door open (Fig. 1), a plan (Fig. 2),
a front elevation (Fig. 3), a side elevation (Fig. 4) and a section front to back looking to
the kiln's right, the front on the right of the page (Fig. 5). Here the elevation is the solid
seen from the front with its door shut, the side section is cut and handed as Fig. 5 is, the
plan has the front at the bottom as Fig. 2 has, and the view opens the door as Fig. 1 does.
Fig. 4 has no view of its own: the side section shows the same members. As for every kiln
here the sections are cut from the solid by the CAD kernel, and only the dimension lines and
their labels are worked from the geometry; a test holds them to the solid.
"""

from __future__ import annotations

import textwrap

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle

from kilndesigner.resolved.drawing import (
    DIM,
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
    project_edges,
    short,
    vdim,
)
from kilndesigner.resolved.solid import MM
from kilndesigner.resolved.updraft_box import BoxGeometry, BoxSolid, UpdraftBoxKiln, swung
from kilndesigner.resolved.updraft_drawing import FT3, VIEW, levels, middle

OPEN = 100.0  # degrees the view's door is swung: the patent's Fig. 1 draws it a little past square
NAMES = {
    "floor": "floor",
    "floor-backup": "floor's backup",
    "wall": "walls' hot face",
    "wall-backup": "walls' backup",
    "extension": "walls' backup carried forward beside the door",
    "skewback": "skewbacks",
    "arch": "arch",
    "arch-backup": "arch's backup",
    "door": "door",
    "damper": "damper",
    "steel": "frame, joists and the door's frame",
    "hardware": "hinges and latches",
    "burner": "burners",
    "manifold": "manifolds",
}


def _elevation(ax: Axes, solid: BoxSolid) -> None:
    """The patent's Fig. 3, with the door shut: the solid seen square on from the front."""
    g = solid.geometry
    for line in project_edges(solid, (0.0, 1.0, 0.0), 0.0, 10 * g.depth):
        ax.plot([p[0] for p in line], [p[1] for p in line], color=INK, lw=0.6)
    out = inches(g.frame_width) / 2
    base, top = inches(g.ground), inches(g.frame_top)
    wide = 2 * (g.door_edge + g.door_frame.thickness)
    door = inches(wide) / 2
    sill, head = inches(g.sill_gap), inches(g.front_top)
    ax.plot([-out - 26.0, out + 26.0], [base, base], color=INK, lw=1.2)
    hdim(ax, -out, out, base - 6.0, f"{label(g.frame_width)} over the posts", ref=base)
    vdim(ax, base, top, -out - 8.0, f"{label(g.frame_height)} ground to the frame's top", ref=-out)
    hdim(ax, -door, door, sill + (head - sill) * 0.2, f"{label(wide)} door")
    vdim(ax, sill, head, door * 0.6, f"{label(g.front_top - g.sill_gap)} door")
    ax.text(
        0.0,
        top + 9.0,
        f"door {short(g.door)} thick in its own frame of {g.door_frame.name}, braced corner\n"
        f"to corner; {g.hinges} hinges on the left post, {g.latches} latches on the right;\n"
        f"it stops {short(g.sill_gap)} under the top tie and over the floor",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    ax.text(
        out + 3.0,
        inches(g.latch_levels[-1]),
        f"latch: a {short(g.latch_sleeve)} sleeve on\nthe post, a rod through it\nbearing on "
        "the door's frame",
        fontsize=6,
        color=INK,
        ha="left",
        va="center",
    )
    ax.text(
        -out - 14.0,
        inches(g.hinge_levels[0]),
        f"hinge,\n{short(g.hinge_length)}",
        fontsize=6,
        color=INK,
        ha="right",
        va="center",
    )
    frame(ax, "FRONT ELEVATION: the patent's Fig. 3, door shut", (0.0, middle(g)), VIEW)


def _side(ax: Axes, solid: BoxSolid) -> None:
    """The patent's Fig. 5: front to back on the centre line, looking to the kiln's right, the
    door at the right of the page. Across the page the view's axis runs against the kiln's y."""
    g = solid.geometry
    plane = bd.Plane(origin=(0.003 * MM, 0, 0), x_dir=(0, -1, 0), z_dir=(-1, 0, 0))
    fill(ax, cut(solid, plane))
    front, far, back = -inches(g.front), -inches(g.depth), -inches(g.back)
    low, high, top = inches(g.bottom), inches(g.height), inches(g.top)
    base = inches(g.ground)
    t = inches(g.corner.thickness)
    ax.plot([back - 26.0, front + 10.0], [base, base], color=INK, lw=1.2)
    levels(ax, g, back)
    hdim(ax, far, 0.0, high * 0.82, f"{label(g.depth)} chamber")
    hdim(ax, back - t, front + t, base - 9.0, f"{label(g.frame_depth)} over the posts", ref=low)
    for x0, x1, text in (
        (0.0, front, f"door\n{short(g.door)}"),
        (back, far, f"wall\n{short(g.wall_thickness)}"),
    ):
        ax.text((x0 + x1) / 2, base - 1.5, text, fontsize=5.5, color=DIM, ha="center", va="top")
        ax.plot([x0, x0], [base - 1.2, low], color=DIM, lw=0.4)
        ax.plot([x1, x1], [base - 1.2, low], color=DIM, lw=0.4)
    stack, tall = inches(g.setting_depth) / 2, inches(g.setting_height)
    mid = far / 2
    ax.add_patch(
        Rectangle(
            (mid - stack, 0.0), 2 * stack, tall, fill=False, edgecolor=SETTING, ls="--", lw=0.8
        )
    )
    hdim(ax, mid - stack, mid + stack, tall * 0.5, f"{label(g.setting_depth)} setting")
    # The ports stand beside the setting, off this plane: each a dashed bore with its flame
    bore = inches(g.port_diameter)
    for y in g.port_rows:
        x = -inches(y)
        ax.add_patch(
            Rectangle((x - bore / 2, low), bore, -low, fill=False, edgecolor=PORT, ls="--", lw=0.8)
        )
        arrow(ax, (x, 1.0), (x, tall * 0.18))
    for y in g.flue_rows:
        arrow(ax, (-inches(y), top - 4.0), (-inches(y), top + 7.0))
    ax.text(
        mid,
        top + 8.0,
        f"{g.flues} exit flues through the crown, {short(g.flue_length)} long;\n"
        f"{len(g.joist_rows)} joists of {g.floor_joist.name} under the floor, one midway\n"
        "between each pair of burner ports",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    frame(
        ax,
        "SIDE SECTION B–B: the patent's Fig. 5, door to the right",
        ((front + back) / 2 - 6.0, middle(g)),
        VIEW,
    )


def _front(ax: Axes, solid: BoxSolid) -> None:
    """Across the chamber's middle, looking to the back: the patent has no such figure."""
    g = solid.geometry
    fill(ax, cut(solid, across(g.depth / 2 + 0.003)))
    half, out = inches(g.half), inches(g.outside_width) / 2
    low, high, top = inches(g.bottom), inches(g.height), inches(g.top)
    crown = inches(g.height + g.rise)
    levels(ax, g, -out)
    base = inches(g.ground)
    ax.plot([-out - 26.0, out + 26.0], [base, base], color=INK, lw=1.2)
    hdim(ax, -half, half, high * 0.82, f"{label(g.width)} inside")
    hdim(ax, -out, out, base - 6.0, f"{label(g.outside_width)} brick", ref=low)
    ax.text(
        out + 3.0,
        high * 0.6,
        f"walls: {short(g.wall)} hot face,\n{short(g.backup)} backup",
        color=DIM,
        fontsize=6,
        va="center",
    )
    stack, tall = inches(g.setting_width) / 2, inches(g.setting_height)
    ax.add_patch(
        Rectangle((-stack, 0.0), 2 * stack, tall, fill=False, edgecolor=SETTING, ls="--", lw=0.8)
    )
    hdim(ax, -stack, stack, tall * 0.5, f"{label(g.setting_width)} setting")
    port = inches(g.port_x)
    for side in (-1, 1):
        arrow(ax, (side * port, 1.0), (side * port, tall * 0.35))
    ax.text(
        out + 5.0,
        low + 1.0,
        f"burner ports ⌀{short(g.port_diameter)},\n{g.per_side} a side, "
        f"{short(g.port_pitch)} apart,\nin the {short(g.space)} beside the setting",
        color=PORT,
        fontsize=6,
        va="center",
    )
    ax.text(
        out + 5.0,
        high * 0.3,
        f"a burner under each port,\nits tip {short(g.tip_below)} below;\n"
        f"a {short(g.manifold)} manifold\nunder each row",
        color=INK,
        fontsize=6,
        va="center",
    )
    flue = inches(g.flue_width) / 2
    ax.add_patch(
        Rectangle(
            (-flue, crown), 2 * flue, top - crown, fill=False, edgecolor=HIDDEN, ls="--", lw=0.9
        )
    )
    arrow(ax, (0.0, crown - 6.0), (0.0, top + 7.0))
    ax.text(
        -out - 1.0,
        top + 4.0,
        f"arch {short(g.arch)} thick under {short(g.arch_backup)} of backup,\n"
        f"{short(g.rise)} rise, on skewbacks; its feet rest\n{short(g.lip)} on the walls",
        fontsize=6,
        color=INK,
        ha="right",
        va="bottom",
    )
    ax.text(
        out + 1.0,
        top + 4.0,
        f"{g.flues} exit flues {short(g.flue_width)} × {short(g.flue_length)}\nin the "
        "key-brick row;\ndamper drawn open",
        fontsize=6,
        color=INK,
        ha="right",
        va="bottom",
    )
    frame(ax, "FRONT SECTION A–A: across the chamber's middle", (2.0, middle(g)), VIEW)


def _plan(ax: Axes, solid: BoxSolid) -> None:
    """The patent's Fig. 2, cut through the chamber: the front at the bottom."""
    g = solid.geometry
    level = g.setting_height / 2
    fill(ax, cut(solid, bd.Plane.XY.offset(level * MM)))
    half, out = inches(g.half), inches(g.outside_width) / 2
    t = inches(g.corner.thickness)
    front, far, back = inches(g.front), inches(g.depth), inches(g.back)
    sw, sd = inches(g.setting_width), inches(g.setting_depth)
    mid = far / 2
    ax.add_patch(
        Rectangle((-sw / 2, mid - sd / 2), sw, sd, fill=False, edgecolor=SETTING, ls="--", lw=0.8)
    )
    ax.text(0, mid + sd / 4, "setting", fontsize=6, color=SETTING, ha="center", va="center")
    # Under the floor: the joists across the kiln, as the patent's plan shows them
    reach = out - inches(g.floor_perimeter.leg) + inches(g.floor_perimeter.thickness)
    leg = inches(g.floor_joist.leg) / 2
    for y in g.joist_rows:
        for edge in (inches(y) - leg, inches(y) + leg):
            ax.plot([-reach, reach], [edge, edge], color=HIDDEN, lw=0.6, ls="--")
    for side in (-1, 1):
        for y in g.port_rows:
            ax.add_patch(
                Circle(
                    (side * inches(g.port_x), inches(y)),
                    inches(g.port_diameter) / 2,
                    fill=False,
                    edgecolor=PORT,
                    ls="--",
                    lw=0.9,
                )
            )
    fw, fl = inches(g.flue_width), inches(g.flue_length)
    for y in g.flue_rows:
        ax.add_patch(
            Rectangle(
                (-fw / 2, inches(y) - fl / 2), fw, fl, fill=False, edgecolor=HIDDEN, ls="--", lw=0.9
            )
        )
    hdim(ax, -half, half, mid - sd / 4, f"{label(g.width)} inside")
    hdim(ax, -out - t, out + t, front - 8.0, f"{label(g.frame_width)} over the posts", ref=front)
    vdim(ax, front - t, back + t, -out - 5.0, label(g.frame_depth), ref=-out)
    vdim(ax, 0.0, far, out + 7.0, f"{label(g.depth)} chamber", ref=out)
    ax.text(
        0,
        front - 3.5,
        f"FRONT: the door, lapping {short(g.door_lap)} over each wall's end",
        fontsize=6,
        color=INK,
        ha="center",
        va="center",
    )
    frame(
        ax,
        f"PLAN C–C: the patent's Fig. 2, {short(level)} above the floor",
        (0.0, (front + back) / 2),
        VIEW,
    )


def _view(ax: Axes, solid: BoxSolid) -> None:
    """The patent's Fig. 1: from the front left and above, the door swung open. To look at,
    not to measure."""
    g = solid.geometry
    opened = swung(solid, OPEN)
    look = (0.0, g.depth / 2, g.height / 2)
    eye = (look[0] - 3.4, look[1] - 5.0, look[2] + 2.0)
    outside_view(ax, opened, eye, look, "VIEW: the patent's Fig. 1, door open")


def _legend(ax: Axes, kiln: UpdraftBoxKiln, solid: BoxSolid) -> None:
    lines = [
        Line2D([], [], color=PORT, ls="--", lw=1.0, label="burner port off the section's plane"),
        Line2D([], [], color=SETTING, ls="--", lw=0.9, label="the setting (stacking space)"),
        Line2D([], [], color=HIDDEN, ls="--", lw=0.9, label="hidden: joist or flue"),
        Line2D([], [], color=FLOW, lw=1.4, marker=">", label="flame and gas path (schematic)"),
    ]
    legend(ax, kiln.name, solid, NAMES, lines)


def _notes(ax: Axes, kiln: UpdraftBoxKiln, g: BoxGeometry) -> None:
    notes_box(ax)
    facts = (
        f"Chamber {short(g.width)} wide, {short(g.depth)} deep behind its door, "
        f"{short(g.height)} to the springing: {g.chamber_volume / FT3:.1f} cu ft, "
        f"{g.setting_volume / FT3:.1f} of it setting.  {2 * g.per_side} burner ports "
        f"⌀{short(g.port_diameter)} through a fixed floor on {len(g.joist_rows)} joists; "
        f"{g.flues} exit flues, {g.flue_area / 0.0254**2:.0f} sq in, under a damper on the crown."
    )
    ax.text(0.01, 0.95, textwrap.fill(facts, 150), fontsize=7.5, color=INK, va="top")
    ax.text(
        0.01,
        0.77,
        textwrap.fill(
            "The frame's layout is Olsen's design patent, US Des. 251,248: it draws every "
            "member and prints no size. The sizes are the maker's page's outside and Olsen's "
            "angles (p.174), not sized for this kiln's loads. The sections and the plan are "
            "cut from the solid model; the elevation and the view are the same solid seen from "
            "outside. The patent draws the floor about 6 in higher and the door's top about "
            "4 in lower than the maker's 6½ ft allows here. Hinges, latches and burners are "
            "drawn as plain round. Not in the solid: the sheet metal, the damper's guide, the "
            "gas train. Walls, door, arch and arch backup are laid course by course.",
            150,
        ),
        fontsize=7,
        color=INK,
        va="top",
    )
    chosen_note(ax, kiln, 0.4)


def draw(kiln: UpdraftBoxKiln, solid: BoxSolid) -> Figure:
    """The kiln's sheet: the view, the plan, the elevation and two sections over a legend and
    the notes."""
    fig = Figure(figsize=(28, 9.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(
        2, 5, height_ratios=[4.2, 1], width_ratios=[0.8, 1, 1, 1, 1], hspace=0.05, wspace=0.02
    )
    _view(fig.add_subplot(grid[0, 0]), solid)
    _plan(fig.add_subplot(grid[0, 1]), solid)
    _elevation(fig.add_subplot(grid[0, 2]), solid)
    _side(fig.add_subplot(grid[0, 3]), solid)
    _front(fig.add_subplot(grid[0, 4]), solid)
    _legend(fig.add_subplot(grid[1, 0:2]), kiln, solid)
    _notes(fig.add_subplot(grid[1, 2:]), kiln, solid.geometry)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.03)
    return fig
