"""Orthographic cut-sheet and isometric view for brick-by-brick catenary gas kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from kilndesigner.resolved.catenary import (
    CatenaryGeometry,
    CatenaryKiln,
    CatenarySolid,
    inside_half_width,
)
from kilndesigner.resolved.drawing import (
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
from kilndesigner.resolved.solid import MM, Solid, fresh

ABOVE = 22.0
NAMES = {
    "floor": "floor",
    "floor-backup": "floor backup",
    "wall": "end walls",
    "wall-backup": "end walls backup",
    "door": "door bricking",
    "arch": "catenary arch",
    "arch-backup": "arch insulation",
    "base": "collection box floor",
    "chimney-base": "collection box",
    "cap": "collection box cap",
    "chimney": "chimney",
    "damper": "damper",
}


def _top_in(g: CatenaryGeometry) -> float:
    return inches(g.top) + ABOVE


def _mid_z(g: CatenaryGeometry) -> float:
    return 0.5 * (inches(g.bottom) + _top_in(g))


def _view_size(g: CatenaryGeometry) -> tuple[float, float]:
    span = max(
        inches(g.outside_width) + 34.0,
        inches(g.chimney_y1 + g.chimney_wall + g.total_end_wall) + 34.0,
        (_top_in(g) - inches(g.bottom)) + 26.0,
        88.0,
    )
    return (span, span * 1.04)


def _front_elevation(ax: Axes, solid: CatenarySolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    fill(ax, cut(solid, across(-g.end_wall / 2)))
    out_w = inches(g.outside_width) / 2
    hw = inches(g.width) / 2
    bot = inches(g.bottom)
    top = inches(g.top)
    for x, zc in g.port_centres:
        pw, ph = inches(g.port_width), inches(g.port_height)
        ax.add_patch(
            Rectangle(
                (inches(x) - pw / 2, inches(zc) - ph / 2),
                pw,
                ph,
                fill=False,
                edgecolor=PORT,
                ls="--",
                lw=1.0,
            )
        )
    dw, dh = inches(g.door_width), inches(g.door_height)
    ax.add_patch(Rectangle((-dw / 2, 0.0), dw, dh, fill=False, edgecolor=DOOR, ls="--", lw=1.2))
    hdim(ax, -hw, hw, top + 4.5, f"{label(g.width)} span", ref=0.0)
    hdim(ax, -out_w, out_w, bot - 9.0, f"{label(g.outside_width)} outside", ref=0.0)
    vdim(ax, 0.0, inches(g.height), -out_w - 6.0, f"{label(g.height)} crown", ref=-out_w)
    vdim(ax, 0.0, top, out_w + 6.0, f"{label(g.top)} outside", ref=out_w)
    frame(ax, "FRONT D–D: through the front end wall", (0.0, _mid_z(g)), view)


def _front_section(ax: Axes, solid: CatenarySolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    fill(ax, cut(solid, across(g.depth * 0.5 + 0.003)))
    out_w = inches(g.outside_width) / 2
    bot = inches(g.bottom)
    top = inches(g.top)
    sw = inches(g.setting_width) / 2
    sh = inches(g.setting_height)
    ax.add_patch(Rectangle((-sw, 0.0), 2 * sw, sh, fill=False, edgecolor=SETTING, ls="--", lw=1.0))
    cw = inches(g.chimney_width) / 2
    for fx in (-cw, cw):
        ax.plot([fx, fx], [0.0, _top_in(g)], color=HIDDEN, ls="--", lw=0.8)
    hdim(ax, -sw, sw, sh * 0.35, f"{label(g.setting_width)} setting")
    hdim(ax, -out_w, out_w, bot - 9.0, f"{label(g.outside_width)} outside", ref=0.0)
    vdim(ax, 0.0, inches(g.height), -out_w - 6.0, f"{label(g.height)} inside", ref=-out_w)
    ax.text(
        0.0,
        top + 4.0,
        f"catenary {short(g.arch_thickness)} + {short(g.arch_backup)}",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    frame(ax, "FRONT SECTION A–A: across mid-chamber", (0.0, _mid_z(g)), view)


def _side_section(ax: Axes, solid: CatenarySolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    plane = bd.Plane(origin=(0.003 * MM, 0.0, 0.0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y_front = -inches(g.total_end_wall)
    y_ch_back = inches(g.depth)
    y_back = inches(g.depth + g.total_end_wall)
    y_end = inches(g.chimney_y1 + g.chimney_wall)
    bot = inches(g.bottom)
    sx0 = 0.5 * (inches(g.depth) - inches(g.setting_depth))
    ax.add_patch(
        Rectangle(
            (sx0, 0.0),
            inches(g.setting_depth),
            inches(g.setting_height),
            fill=False,
            edgecolor=SETTING,
            ls="--",
            lw=1.0,
        )
    )
    arrow(
        ax,
        (y_front * 0.5, inches(g.port_z + g.port_height * 0.5)),
        (sx0 * 0.6 + 6.0, inches(g.height) * 0.55),
    )
    arrow(
        ax,
        (y_ch_back - 5.0, inches(g.exit_height * 0.5)),
        (inches(g.chimney_y0 + g.chimney_depth * 0.5), _top_in(g) - 4.0),
    )
    hdim(ax, 0.0, y_ch_back, inches(g.top) + 4.5, f"{label(g.depth)} chamber")
    hdim(ax, y_front, y_back, bot - 9.0, f"{label(g.body_depth)} body", ref=0.0)
    hdim(
        ax,
        y_front,
        y_end,
        bot - 16.0,
        f"{label(g.chimney_y1 + g.chimney_wall + g.total_end_wall)} overall",
        ref=bot - 9.0,
    )
    vdim(ax, 0.0, inches(g.height), y_front - 6.0, f"{label(g.height)} crown", ref=y_front)
    frame(ax, "SIDE SECTION B–B: on centre line", (0.5 * (y_front + y_end), _mid_z(g)), view)


def _plan(ax: Axes, solid: CatenarySolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    z_cut = max(0.05, min(g.door_height * 0.5, g.exit_height * 0.5))
    fill(ax, cut(solid, bd.Plane.XY.offset(z_cut * MM)))
    hw = inside_half_width(g.curve, z_cut)
    in_w = inches(2 * hw) / 2
    out_w = inches(g.outside_width) / 2
    y_front = -inches(g.total_end_wall)
    y_ch_back = inches(g.depth)
    y_end = inches(g.chimney_y1 + g.chimney_wall)
    sx = inches(g.setting_width) / 2
    sx0 = 0.5 * (inches(g.depth) - inches(g.setting_depth))
    ax.add_patch(
        Rectangle(
            (-sx, sx0),
            2 * sx,
            inches(g.setting_depth),
            fill=False,
            edgecolor=SETTING,
            ls="--",
            lw=1.0,
        )
    )
    hdim(ax, -in_w, in_w, sx0 + inches(g.setting_depth) * 0.5, f"{label(2 * hw)} at cut")
    hdim(ax, -out_w, out_w, y_front - 8.0, f"{label(g.outside_width)} base", ref=y_front)
    vdim(ax, 0.0, y_ch_back, -out_w - 6.0, f"{label(g.depth)} inside", ref=-out_w)
    vdim(
        ax,
        y_front,
        y_end,
        out_w + 6.0,
        f"{label(g.chimney_y1 + g.chimney_wall + g.total_end_wall)} overall",
        ref=out_w,
    )
    ax.text(
        0.0,
        y_end + 3.0,
        f"chimney {short(g.chimney_width)} × {short(g.chimney_depth)}",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    frame(ax, f"PLAN C–C: {short(z_cut)} above floor", (0.0, 0.5 * (y_front + y_end)), view)


def _view(ax: Axes, solid: CatenarySolid) -> None:
    g = solid.geometry
    reach = max(g.outside_width, g.body_depth, g.top)
    eye = (2.6 * reach, -2.5 * reach, 1.8 * reach)
    look = (0.0, 0.5 * g.depth, 0.5 * g.top)
    clean = Solid(g, tuple(fresh(p) for p in solid.parts if p.kind != "door"))
    outside_view(ax, clean, eye, look, "VIEW from front right, door open")


def _notes(ax: Axes, kiln: CatenaryKiln, solid: CatenarySolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=11, fontweight="bold", color=INK, va="top")
    facts = (
        f"Catenary {short(g.width)} span × {short(g.depth)} deep × {short(g.height)} crown. "
        f"Parts: {len(solid.parts)}; {g.burner_count} burners, {g.exits_count} exits "
        f"({g.exit_area / (0.0254**2):.0f} sq in), chimney {short(g.chimney_height)} tall."
    )
    ax.text(0.01, 0.72, facts, fontsize=7.0, color=INK, va="top")
    chosen_note(ax, kiln, 0.52, width=185, fontsize=5.2)


def draw(kiln: CatenaryKiln, solid: CatenarySolid) -> Figure:
    """5-view orthographic cut-sheet plus legend and notes for catenary gas kilns."""
    fig = Figure(figsize=(21, 9.8), dpi=120, facecolor="white")
    grid = fig.add_gridspec(2, 5, height_ratios=[4.3, 1.1], hspace=0.06, wspace=0.04)
    _front_elevation(fig.add_subplot(grid[0, 0]), solid)
    _front_section(fig.add_subplot(grid[0, 1]), solid)
    _side_section(fig.add_subplot(grid[0, 2]), solid)
    _plan(fig.add_subplot(grid[0, 3]), solid)
    _view(fig.add_subplot(grid[0, 4]), solid)
    lines = [
        Line2D([], [], color=PORT, ls="--", lw=1.0, label="burner ports"),
        Line2D([], [], color=DOOR, ls="--", lw=1.2, label="door outline"),
        Line2D([], [], color=SETTING, ls="--", lw=1.0, label="setting space"),
        Line2D([], [], color=HIDDEN, ls="--", lw=0.8, label="chimney behind"),
        Line2D([], [], color=FLOW, lw=1.3, label="flame path"),
    ]
    legend(fig.add_subplot(grid[1, :2]), kiln.name, solid, NAMES, lines)
    _notes(fig.add_subplot(grid[1, 2:]), kiln, solid)
    fig.subplots_adjust(left=0.015, right=0.985, top=0.95, bottom=0.02)
    return fig
