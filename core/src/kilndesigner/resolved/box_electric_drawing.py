"""Orthographic cut-sheet and isometric view for brick-by-brick box and car electric kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from kilndesigner.resolved.box_electric import (
    BoxElectricGeometry,
    BoxElectricKiln,
    BoxElectricSolid,
)
from kilndesigner.resolved.drawing import (
    DOOR,
    INK,
    PORT,
    SETTING,
    across,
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

ABOVE = 14.0
NAMES = {
    "floor": "floor",
    "floor-backup": "floor backup",
    "wall": "walls",
    "wall-backup": "walls backup",
    "door": "front door",
    "lid": "flat roof",
    "arch-backup": "roof insulation",
    "steel": "angle-iron frame",
}


def _top_in(g: BoxElectricGeometry) -> float:
    return inches(g.top) + ABOVE


def _mid_z(g: BoxElectricGeometry) -> float:
    return 0.5 * (inches(g.bottom) + _top_in(g))


def _view_size(g: BoxElectricGeometry) -> tuple[float, float]:
    span = max(
        inches(g.outside_width) + 32.0,
        inches(g.body_depth) + 32.0,
        (_top_in(g) - inches(g.bottom)) + 24.0,
        66.0,
    )
    return (span, span * 1.04)


def _front_elevation(ax: Axes, solid: BoxElectricSolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    fill(ax, cut(solid, across(-g.door_thickness * 0.5)))
    out_w = inches(g.outside_width) / 2
    hw = inches(g.width) / 2
    bot = inches(g.bottom)
    top = inches(g.top)
    dw, dh = inches(g.door_width), inches(g.door_height)
    ax.add_patch(Rectangle((-dw / 2, 0.0), dw, dh, fill=False, edgecolor=DOOR, ls="--", lw=1.2))
    hdim(ax, -hw, hw, top + 4.5, f"{label(g.width)} inside", ref=inches(g.height))
    hdim(ax, -out_w, out_w, bot - 8.5, f"{label(g.outside_width)} outside", ref=0.0)
    vdim(ax, 0.0, inches(g.height), -out_w - 6.0, f"{label(g.height)} inside", ref=-out_w)
    vdim(ax, 0.0, top, out_w + 6.0, f"{label(g.top)} outside", ref=out_w)
    frame(ax, "FRONT D–D: through the front door", (0.0, _mid_z(g)), view)


def _front_section(ax: Axes, solid: BoxElectricSolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    fill(ax, cut(solid, across(g.depth * 0.5 + 0.003)))
    out_w = inches(g.outside_width) / 2
    hw = inches(g.width) / 2
    bot = inches(g.bottom)
    top = inches(g.top)
    sh = inches(g.height)
    # Mark heated wall faces with dashed orange accent
    for w in g.heated_walls:
        if w == "left":
            ax.plot([-hw + 0.4, -hw + 0.4], [0.5, sh - 0.5], color=PORT, ls="--", lw=1.5)
        elif w == "right":
            ax.plot([hw - 0.4, hw - 0.4], [0.5, sh - 0.5], color=PORT, ls="--", lw=1.5)
    sw = hw * 0.8
    ax.add_patch(
        Rectangle((-sw, 0.0), 2 * sw, sh * 0.85, fill=False, edgecolor=SETTING, ls="--", lw=1.0)
    )
    hdim(ax, -hw, hw, sh * 0.45, f"{label(g.width)} inside")
    hdim(ax, -out_w, out_w, bot - 8.5, f"{label(g.outside_width)} outside", ref=0.0)
    vdim(ax, 0.0, sh, -out_w - 6.0, f"{label(g.height)} clear", ref=-out_w)
    ax.text(
        0.0,
        top + 4.0,
        f"{g.power / 1000:.1f} kW, {g.voltage:.0f} V {g.phase}φ ({', '.join(g.heated_walls)})",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    frame(ax, "FRONT SECTION A–A: across mid-chamber", (0.0, _mid_z(g)), view)


def _side_section(ax: Axes, solid: BoxElectricSolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    plane = bd.Plane(origin=(0.003 * MM, 0.0, 0.0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y_front = -inches(g.front_extent)
    y_back = inches(g.depth)
    y_end = inches(g.depth + g.total_wall)
    bot = inches(g.bottom)
    top = inches(g.top)
    sh = inches(g.height)
    if "back" in g.heated_walls:
        ax.plot([y_back - 0.4, y_back - 0.4], [0.5, sh - 0.5], color=PORT, ls="--", lw=1.5)
    ax.add_patch(
        Rectangle(
            (y_back * 0.1, 0.0),
            y_back * 0.8,
            sh * 0.85,
            fill=False,
            edgecolor=SETTING,
            ls="--",
            lw=1.0,
        )
    )
    hdim(ax, 0.0, y_back, top + 4.5, f"{label(g.depth)} inside")
    hdim(ax, y_front, y_end, bot - 8.5, f"{label(g.body_depth)} overall", ref=0.0)
    vdim(ax, 0.0, sh, y_front - 6.0, f"{label(g.height)} inside", ref=y_front)
    frame(ax, "SIDE SECTION B–B: on centre line", (0.5 * (y_front + y_end), _mid_z(g)), view)


def _plan(ax: Axes, solid: BoxElectricSolid) -> None:
    g = solid.geometry
    view = _view_size(g)
    z_cut = min(g.height * 0.5, max(0.08, g.door_height * 0.45))
    fill(ax, cut(solid, bd.Plane.XY.offset(z_cut * MM)))
    hw = inches(g.width) / 2
    out_w = inches(g.outside_width) / 2
    y_front = -inches(g.front_extent)
    y_back = inches(g.depth)
    y_end = inches(g.depth + g.total_wall)
    ax.add_patch(
        Rectangle(
            (-hw * 0.8, y_back * 0.1),
            2 * hw * 0.8,
            y_back * 0.8,
            fill=False,
            edgecolor=SETTING,
            ls="--",
            lw=1.0,
        )
    )
    hdim(ax, -hw, hw, y_back * 0.5, f"{label(g.width)} inside")
    hdim(ax, -out_w, out_w, y_front - 8.5, f"{label(g.outside_width)} outside", ref=y_front)
    vdim(ax, 0.0, y_back, -out_w - 6.0, f"{label(g.depth)} inside", ref=-out_w)
    vdim(ax, y_front, y_end, out_w + 6.0, f"{label(g.body_depth)} overall", ref=out_w)
    frame(ax, f"PLAN C–C: {short(z_cut)} above floor", (0.0, 0.5 * (y_front + y_end)), view)


def _view(ax: Axes, solid: BoxElectricSolid) -> None:
    g = solid.geometry
    reach = max(g.outside_width, g.body_depth, g.top)
    eye = (2.5 * reach, -2.5 * reach, 1.7 * reach)
    look = (0.0, 0.5 * g.depth, 0.5 * g.top)
    clean = Solid(g, tuple(fresh(p) for p in solid.parts if p.kind != "door"))
    outside_view(ax, clean, eye, look, "VIEW from front right, door open")


def _notes(ax: Axes, kiln: BoxElectricKiln, solid: BoxElectricSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=11, fontweight="bold", color=INK, va="top")
    facts = (
        f"Chamber {short(g.width)} × {short(g.depth)} × {short(g.height)} "
        f"({g.chamber_volume / (0.3048**3):.1f} cu ft). Parts: {len(solid.parts)}; "
        f"{g.power / 1000:.1f} kW @ {g.voltage:.0f} V {g.phase}φ, "
        f"{g.coil_count} coils ({g.alloy}), frame {g.frame_angle.name}."
    )
    ax.text(0.01, 0.72, facts, fontsize=7.0, color=INK, va="top")
    chosen_note(ax, kiln, 0.52, width=185, fontsize=5.2)


def draw(kiln: BoxElectricKiln, solid: BoxElectricSolid) -> Figure:
    """5-view orthographic cut-sheet plus legend and notes for box electric kilns."""
    fig = Figure(figsize=(21, 9.8), dpi=120, facecolor="white")
    grid = fig.add_gridspec(2, 5, height_ratios=[4.3, 1.1], hspace=0.06, wspace=0.04)
    _front_elevation(fig.add_subplot(grid[0, 0]), solid)
    _front_section(fig.add_subplot(grid[0, 1]), solid)
    _side_section(fig.add_subplot(grid[0, 2]), solid)
    _plan(fig.add_subplot(grid[0, 3]), solid)
    _view(fig.add_subplot(grid[0, 4]), solid)
    lines = [
        Line2D([], [], color=PORT, ls="--", lw=1.5, label="heated walls"),
        Line2D([], [], color=DOOR, ls="--", lw=1.2, label="door opening"),
        Line2D([], [], color=SETTING, ls="--", lw=1.0, label="setting clearance"),
    ]
    legend(fig.add_subplot(grid[1, :2]), kiln.name, solid, NAMES, lines)
    _notes(fig.add_subplot(grid[1, 2:]), kiln, solid)
    fig.subplots_adjust(left=0.015, right=0.985, top=0.95, bottom=0.02)
    return fig
