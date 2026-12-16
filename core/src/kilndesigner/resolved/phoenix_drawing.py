"""Orthographic cut-sheet and isometric view for brick-by-brick Phoenix kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from kilndesigner.resolved.drawing import (
    DOOR,
    FLOW,
    HIDDEN,
    PORT,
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
from kilndesigner.resolved.phoenix import PhoenixGeometry, PhoenixKiln, PhoenixSolid

NAMES = {
    "firebox": "firebox & ash pit",
    "grate": "grate bars",
    "floor": "floor",
    "wall": "chamber walls",
    "door": "door bricking",
    "plug": "spy plug",
    "skewback": "skewbacks",
    "arch": "longitudinal arch",
    "chimney-base": "chimney base",
    "chimney": "chimney",
    "damper": "top damper",
    "post": "setting posts",
    "shelf": "setting shelves",
    "steel": "angle frame",
}


def _view_size(g: PhoenixGeometry) -> tuple[float, float]:
    span = max(
        inches(g.outside_width) + 34.0,
        inches(g.overall_depth) + 34.0,
        inches(g.chimney_height - g.pit_floor) + 26.0,
        92.0,
    )
    return (span, span * 0.96)


def _mid_z(g: PhoenixGeometry) -> float:
    return 0.5 * (inches(g.pit_floor) + inches(g.chimney_height))


def _longitudinal_section(ax: Axes, solid: PhoenixSolid) -> None:
    """Section A-A along centerline (front -wall to rear chimney/firebox mouth)."""
    g = solid.geometry
    view = _view_size(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    d_in = inches(g.depth)
    d_all = inches(g.chimney_back)
    bot = inches(g.pit_floor)
    ch_top = inches(g.chimney_height)
    crown = inches(g.crown)
    ax.add_patch(
        Rectangle(
            (0.0, inches(g.firebox_top)),
            inches(g.inlet_length),
            inches(g.floor_thickness),
            fill=False,
            edgecolor=PORT,
            ls="--",
            lw=1.0,
        )
    )
    ax.add_patch(
        Rectangle(
            (d_in, 0.0),
            inches(g.wall),
            inches(g.exit_height),
            fill=False,
            edgecolor=PORT,
            ls="--",
            lw=1.0,
        )
    )
    # Flow arrows matching Fig. 5-67: mouth -> under floor -> inlet -> arch -> exit -> chimney
    arrow(ax, (d_all + 2.0, bot * 0.45), (inches(g.inlet_length) * 0.5, bot * 0.45))
    arrow(
        ax,
        (inches(g.inlet_length) * 0.5, bot * 0.35),
        (inches(g.inlet_length) * 0.5, inches(g.height) * 0.55),
    )
    arrow(
        ax, (inches(g.inlet_length) * 0.8, crown * 0.82), (d_in * 0.85, inches(g.exit_height) * 0.8)
    )
    arrow(
        ax,
        (inches(0.5 * (g.chimney_y0 + g.chimney_y1)), 4.0),
        (inches(0.5 * (g.chimney_y0 + g.chimney_y1)), ch_top + 4.0),
    )
    hdim(ax, 0.0, d_in, crown + 6.0, f"{label(g.depth)} inside")
    hdim(ax, -inches(g.wall), d_all, bot - 9.0, f"{label(g.overall_depth)} overall", ref=bot)
    vdim(ax, 0.0, ch_top, d_all + 6.0, f"{label(g.chimney_height)} chimney", ref=d_all)
    vdim(ax, bot, 0.0, -inches(g.wall) - 6.0, f"{short(-g.pit_floor)} pit", ref=-inches(g.wall))
    frame(ax, "SECTION A–A: longitudinal draft & Roman firebox", (0.5 * d_in, _mid_z(g)), view)


def _cross_section(ax: Axes, solid: PhoenixSolid) -> None:
    """Section B-B across chamber width through the setting and Roman firebox."""
    g = solid.geometry
    view = _view_size(g)
    y_cut = g.inlet_length + (g.depth - g.inlet_length) * 0.5
    fill(ax, cut(solid, across(y_cut)))
    hw = inches(g.width) / 2
    out_w = inches(g.outside_width) / 2
    bot = inches(g.pit_floor)
    crown = inches(g.crown)
    fb_hw = inches(g.fb_width) / 2
    hdim(ax, -hw, hw, crown + 6.0, f"{label(g.width)} wide")
    hdim(ax, -fb_hw, fb_hw, bot - 12.0, f"{short(g.fb_width)} firebox", ref=bot)
    vdim(ax, 0.0, crown, -out_w - 6.0, f"{label(g.crown)} crown", ref=-out_w)
    frame(ax, "SECTION B–B: across chamber & Roman firebox", (0.0, _mid_z(g)), view)


def _plan(ax: Axes, solid: PhoenixSolid) -> None:
    """Horizontal plan cut above the chamber floor showing door, inlet, setting & chimney."""
    g = solid.geometry
    view = _view_size(g)
    fill(ax, cut(solid, bd.Plane.XY.offset(inches(0.5 * g.exit_height) * 25.4)))
    out_w = inches(g.outside_width) / 2
    d_in = inches(g.depth)
    d_all = inches(g.chimney_back)
    iw = inches(g.inlet_width) / 2
    ax.add_patch(
        Rectangle(
            (-iw, 0.0), 2 * iw, inches(g.inlet_length), fill=False, edgecolor=PORT, ls="--", lw=1.0
        )
    )
    if g.door_side in ("left", "right"):
        x_d = -out_w if g.door_side == "left" else inches(g.width) / 2
        yc = 0.5 * d_in
        ax.add_patch(
            Rectangle(
                (x_d, yc - inches(g.door_width) / 2),
                inches(g.wall),
                inches(g.door_width),
                fill=False,
                edgecolor=DOOR,
                ls="--",
                lw=1.1,
            )
        )
    cw2 = inches(g.chimney_width) / 2
    ax.add_patch(
        Rectangle(
            (-cw2, inches(g.chimney_y0)),
            2 * cw2,
            inches(g.chimney_depth),
            fill=False,
            edgecolor=HIDDEN,
            ls="--",
            lw=0.8,
        )
    )
    hdim(ax, -out_w, out_w, -inches(g.wall) - 7.0, f"{label(g.outside_width)} outside")
    vdim(ax, 0.0, d_in, out_w + 6.0, f"{label(g.depth)} inside", ref=out_w)
    frame(ax, "PLAN C–C: floor level, inlet & chimney", (0.0, 0.5 * d_all - 4.0), view)


def _notes(ax: Axes, kiln: PhoenixKiln, solid: PhoenixSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | Inside {inches(g.width):.1f} x {inches(g.depth):.1f} x "
        f"{inches(g.crown):.1f} in ({g.chamber_volume / 0.3048**3:.1f} cu ft) | "
        f"Roman firebox {inches(g.fb_width):.1f} in wide | Inlet {inches(g.inlet_width):.1f} x "
        f"{inches(g.inlet_length):.1f} in | Exit {inches(g.exit_width):.1f} x "
        f"{inches(g.exit_height):.1f} in | Chimney {inches(g.chimney_width):.1f} x "
        f"{inches(g.chimney_depth):.1f} x {inches(g.chimney_height):.0f} in | {g.frame_angle}"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.4)


def draw(kiln: PhoenixKiln, solid: PhoenixSolid) -> Figure:
    """Architectural orthographic sheet + 3D view + legend + provenance notes."""
    g = solid.geometry
    fig = Figure(figsize=(18.5, 9.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(
        2,
        4,
        height_ratios=[4.3, 1.15],
        width_ratios=[1.25, 1.0, 1.0, 1.05],
        hspace=0.06,
        wspace=0.04,
    )
    _longitudinal_section(fig.add_subplot(grid[0, 0]), solid)
    _cross_section(fig.add_subplot(grid[0, 1]), solid)
    _plan(fig.add_subplot(grid[0, 2]), solid)
    eye = (-2.6 * g.overall_depth, -2.5 * g.outside_width, 1.8 * g.chimney_height)
    look = (0.0, 0.45 * g.overall_depth, 0.35 * g.chimney_height)
    outside_view(fig.add_subplot(grid[0, 3]), solid, eye, look, "ISOMETRIC (rear mouth & chimney)")
    _notes(fig.add_subplot(grid[1, :3]), kiln, solid)
    legend_lines = [
        Line2D([], [], color=PORT, lw=1.0, ls="--", label="inlet / exit flues"),
        Line2D([], [], color=DOOR, lw=1.1, ls="--", label="door opening"),
        Line2D([], [], color=FLOW, lw=1.3, label="flame & flue gas"),
    ]
    legend(fig.add_subplot(grid[1, 3]), kiln.name, solid, NAMES, legend_lines)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
