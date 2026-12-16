"""Orthographic cut-sheet and isometric view for brick-by-brick cross-draft kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from kilndesigner.resolved.crossdraft import CrossdraftGeometry, CrossdraftKiln, CrossdraftSolid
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

ABOVE = 22.0  # in of chimney shown above crown
NAMES = {
    "floor": "floor",
    "floor-backup": "floor backup",
    "wall": "walls",
    "wall-backup": "walls backup",
    "door": "door bricking",
    "bag-wall": "bagwall",
    "skewback": "skewbacks",
    "arch": "arch",
    "arch-backup": "arch backup",
    "base": "collection box floor",
    "chimney-base": "collection box",
    "cap": "collection box cap",
    "chimney": "chimney",
    "damper": "damper",
    "steel": "angle frame",
}


def _top_in(g: CrossdraftGeometry) -> float:
    return inches(g.top) + ABOVE


def _mid_z(g: CrossdraftGeometry) -> float:
    return 0.5 * (inches(g.bottom) + _top_in(g))


def _view_size(g: CrossdraftGeometry) -> tuple[float, float]:
    span = max(
        inches(g.outside_width) + 34.0,
        inches(g.chimney_y1 + g.chimney_wall + g.total_wall) + 34.0,
        (_top_in(g) - inches(g.bottom)) + 26.0,
        88.0,
    )
    return (span, span * 1.04)


def _front_elevation(ax: Axes, solid: CrossdraftSolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    # Section through front wall mid-thickness
    y_cut = -g.wall / 2
    fill(ax, cut(solid, across(y_cut)))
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
    if g.door_side == "front":
        dw, dh = inches(g.door_width), inches(g.door_height)
        ax.add_patch(Rectangle((-dw / 2, 0.0), dw, dh, fill=False, edgecolor=DOOR, ls="--", lw=1.2))
    hdim(ax, -hw, hw, top + 4.5, f"{label(g.width)} inside", ref=inches(g.height))
    hdim(ax, -out_w, out_w, bot - 9.0, f"{label(g.outside_width)} outside", ref=0.0)
    vdim(ax, 0.0, inches(g.height), -out_w - 6.0, f"{label(g.height)} springline", ref=-out_w)
    vdim(ax, 0.0, top, out_w + 6.0, f"{label(g.top)} crown out", ref=out_w)
    frame(ax, "FRONT D–D: through the front wall", (0.0, _mid_z(g)), view)


def _front_section(ax: Axes, solid: CrossdraftSolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    fill(ax, cut(solid, across(g.depth * 0.5 + 0.003)))
    out_w = inches(g.outside_width) / 2
    bot = inches(g.bottom)
    top = inches(g.top)
    sw = inches(g.setting_width) / 2
    sh = inches(g.setting_height)
    ax.add_patch(Rectangle((-sw, 0.0), 2 * sw, sh, fill=False, edgecolor=SETTING, ls="--", lw=1.0))
    # Rear chimney outline (dashed above arch)
    cw = inches(g.chimney_width) / 2
    for fx in (-cw, cw):
        ax.plot([fx, fx], [0.0, _top_in(g)], color=HIDDEN, ls="--", lw=0.8)
    hdim(ax, -sw, sw, sh * 0.35, f"{label(g.setting_width)} setting")
    hdim(ax, -out_w, out_w, bot - 9.0, f"{label(g.outside_width)} outside", ref=0.0)
    vdim(ax, 0.0, inches(g.crown), -out_w - 6.0, f"{label(g.crown)} crown inside", ref=-out_w)
    ax.text(
        0.0,
        top + 4.0,
        f"arch {short(g.arch_thickness)} thick, {short(g.rise)} rise ({g.spans})",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    frame(ax, "FRONT SECTION A–A: across mid-chamber", (0.0, _mid_z(g)), view)


def _side_section(ax: Axes, solid: CrossdraftSolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    # Plane looking from right (+x), offset off center head-joint seam
    plane = bd.Plane(origin=(0.003 * MM, 0.0, 0.0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y_front = -inches(g.total_wall)
    y_ch_back = inches(g.depth)
    y_back = inches(g.depth + g.total_wall)
    y_end = inches(g.chimney_y1 + g.chimney_wall)
    bot = inches(g.bottom)
    # Setting dashed box behind firebox pit
    sx0 = inches(g.depth - g.setting_depth) * 0.5 + inches(g.pit_along + g.bagwall_thickness) * 0.5
    sx0 = max(
        inches(g.pit_along + g.bagwall_thickness),
        0.5
        * (inches(g.depth) - inches(g.setting_depth) + inches(g.pit_along + g.bagwall_thickness)),
    )
    sw_d = inches(g.setting_depth)
    sh = inches(g.setting_height)
    ax.add_patch(Rectangle((sx0, 0.0), sw_d, sh, fill=False, edgecolor=SETTING, ls="--", lw=1.0))
    # Flame path arrows across chamber
    arrow(
        ax,
        (inches(-g.total_wall * 0.5), inches(max(g.port_z, 0.0) + g.port_height * 0.5)),
        (inches(g.pit_along + g.bagwall_thickness) + 4.0, inches(g.bagwall_height + 0.1)),
    )
    arrow(
        ax,
        (y_ch_back - 6.0, inches(g.exit_height * 0.5)),
        (inches(g.chimney_y0 + g.chimney_depth * 0.5), _top_in(g) - 4.0),
    )
    # Dimensions
    hdim(ax, 0.0, y_ch_back, inches(g.top) + 4.5, f"{label(g.depth)} chamber")
    hdim(ax, y_front, y_back, bot - 9.0, f"{label(g.body_depth)} body", ref=0.0)
    hdim(
        ax,
        y_front,
        y_end,
        bot - 16.0,
        f"{label(g.chimney_y1 + g.chimney_wall + g.total_wall)} overall",
        ref=bot - 9.0,
    )
    vdim(ax, 0.0, inches(g.crown), y_front - 6.0, f"{label(g.crown)} crown", ref=y_front)
    mid_y = 0.5 * (y_front + y_end)
    frame(ax, "SIDE SECTION B–B: on centre line", (mid_y, _mid_z(g)), view)


def _plan(ax: Axes, solid: CrossdraftSolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    z_cut = min(g.height * 0.45, max(0.05, g.exit_height * 0.5))
    fill(ax, cut(solid, bd.Plane.XY.offset(z_cut * MM)))
    hw = inches(g.width) / 2
    out_w = inches(g.outside_width) / 2
    y_front = -inches(g.total_wall)
    y_ch_back = inches(g.depth)
    y_end = inches(g.chimney_y1 + g.chimney_wall)
    sx = inches(g.setting_width) / 2
    sx0 = max(
        inches(g.pit_along + g.bagwall_thickness),
        0.5
        * (inches(g.depth) - inches(g.setting_depth) + inches(g.pit_along + g.bagwall_thickness)),
    )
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
    hdim(ax, -hw, hw, sx0 + inches(g.setting_depth) * 0.5, f"{label(g.width)} inside")
    hdim(ax, -out_w, out_w, y_front - 8.0, f"{label(g.outside_width)} outside", ref=y_front)
    vdim(ax, 0.0, y_ch_back, -out_w - 6.0, f"{label(g.depth)} inside", ref=-out_w)
    vdim(
        ax,
        y_front,
        y_end,
        out_w + 6.0,
        f"{label(g.chimney_y1 + g.chimney_wall + g.total_wall)} overall",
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
    frame(ax, f"PLAN C–C: {short(z_cut)} above ware floor", (0.0, 0.5 * (y_front + y_end)), view)


def _view(ax: Axes, solid: CrossdraftSolid) -> None:
    g = solid.geometry
    y_mid = 0.5 * g.depth
    reach = max(g.outside_width, g.body_depth, g.top)
    eye = (2.6 * reach, -2.5 * reach, 1.8 * reach)
    look = (0.0, y_mid, 0.5 * g.top)
    clean = Solid(g, tuple(fresh(p) for p in solid.parts if p.kind != "door"))
    outside_view(ax, clean, eye, look, "VIEW from front right, door open")


def _notes(ax: Axes, kiln: CrossdraftKiln, solid: CrossdraftSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=11, fontweight="bold", color=INK, va="top")
    facts = (
        f"Chamber {short(g.width)} × {short(g.depth)} × {short(g.height)} springline "
        f"({g.crown / 0.0254:.1f} in crown, arch {g.spans}). "
        f"Brick parts: {len(solid.parts)}; {kiln.ports.burner_count.count()} burners, "
        f"{g.exits_count} exits ({g.exit_area / (0.0254**2):.0f} sq in), "
        f"chimney {short(g.chimney_height)} tall."
    )
    ax.text(0.01, 0.72, facts, fontsize=7.0, color=INK, va="top")
    chosen_note(ax, kiln, 0.52, width=185, fontsize=5.2)


def draw(kiln: CrossdraftKiln, solid: CrossdraftSolid) -> Figure:
    """5-view orthographic architectural sheet plus legend and notes."""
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
