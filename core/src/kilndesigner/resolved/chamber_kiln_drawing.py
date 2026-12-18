"""Orthographic cut-sheet and isometric view for brick-by-brick multi-chamber kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle

from kilndesigner.resolved.chamber_kiln import (
    ChamberKiln,
    ChamberKilnGeometry,
    ChamberKilnSolid,
)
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

NAMES = {
    "floor": "floor & stepped plinth",
    "firebox": "firebox housing",
    "grate": "grate bars",
    "wall": "chamber & partition walls",
    "bag-wall": "bagwalls",
    "door": "door bricking",
    "plug": "spy & stoke plugs",
    "arch": "vaults",
    "overcoat": "clay-straw overcoat",
    "chimney-base": "chimney base",
    "chimney": "chimney",
    "damper": "top damper",
    "burner": "gas injectors",
    "steel": "steel hoop band",
    "post": "setting posts",
    "shelf": "setting shelves",
}


def _long_view_size(g: ChamberKilnGeometry) -> tuple[float, float]:
    span_y = inches(g.overall_length) + 42.0
    span_z = inches(g.top_z - g.foundation_z) + 34.0
    span = max(span_y, span_z, 110.0)
    return (span * 1.15, span * 0.85)


def _cross_view_size(g: ChamberKilnGeometry) -> tuple[float, float]:
    span_x = inches(g.outside_width) + 46.0
    span_z = (
        inches(
            g.height + g.arch_rise + g.arch_thickness + g.arch_overcoat_thickness - g.foundation_z
        )
        + 46.0
    )
    span = max(span_x, span_z, 96.0)
    return (span * 1.10, span * 0.92)


def _longitudinal_section(ax: Axes, solid: ChamberKilnSolid) -> None:
    """Section A-A along centerline from firebox/chamber 1 through stepped chambers to chimney."""
    g = solid.geometry
    view = _long_view_size(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y_front = inches(g.firebox_front_y)
    y_back = inches(g.chimney_back_y)
    z_bot = inches(g.foundation_z)
    last_z = inches(g.chamber_z(g.count - 1))
    ch_top = last_z + inches(g.chimney_height)
    top_crown = inches(g.chamber_crown(g.count - 1))

    # Firebox / gas flame -> chambers -> exit -> chimney flow
    if g.fb_mode in ("transverse-sloped", "dogi-dome"):
        arrow(
            ax,
            (y_front - 3.0, inches(g.pit_floor_z) + 4.0),
            (inches(-g.wall) - 3.0, inches(g.grate_z) + 6.0),
        )
        arrow(ax, (inches(-g.wall) - 1.0, inches(g.grate_z) + 5.0), (3.0, 4.0))
    elif g.fb_mode == "sunken-channel":
        arrow(
            ax,
            (inches(-g.wall) - 3.0, inches(g.pit_floor_z) + 4.0),
            (inches(g.fb_depth) * 0.5, 4.0),
        )
    else:
        arrow(ax, (4.0, 6.0), (inches(g.depth) * 0.8, inches(g.height) * 0.7))

    for idx in range(g.count):
        yc0 = inches(g.chamber_y0(idx))
        yc1 = inches(g.chamber_y1(idx))
        cz = inches(g.chamber_z(idx))
        if idx < g.count - 1:
            next_z = inches(g.chamber_z(idx + 1))
            ax.add_patch(
                Rectangle(
                    (yc1, next_z),
                    inches(g.wall),
                    inches(g.part_flue_height),
                    fill=False,
                    edgecolor=PORT,
                    ls="--",
                    lw=1.0,
                )
            )
            arrow(
                ax,
                (yc0 + inches(g.depth) * 0.35, cz + inches(g.height) * 0.7),
                (yc1 + inches(g.wall) + 5.0, next_z + inches(g.part_flue_height) * 0.5),
            )

    last_y1 = inches(g.chamber_y1(g.count - 1))
    ax.add_patch(
        Rectangle(
            (last_y1, last_z),
            inches(g.wall),
            inches(g.exit_height),
            fill=False,
            edgecolor=PORT,
            ls="--",
            lw=1.0,
        )
    )
    ch_mid = inches(0.5 * (g.chimney_y0 + g.chimney_y1))
    arrow(
        ax,
        (last_y1 - 4.0, last_z + inches(g.height) * 0.5),
        (ch_mid, last_z + inches(g.exit_height) * 0.6),
    )
    arrow(ax, (ch_mid, last_z + 6.0), (ch_mid, ch_top + 4.0))

    hdim(ax, y_front, y_back, z_bot - 10.0, f"{label(g.overall_length)} overall", ref=z_bot)
    hdim(ax, 0.0, inches(g.depth), inches(g.chamber_crown(0)) + 9.0, f"{label(g.depth)} chamber")
    vdim(ax, last_z, ch_top, y_back + 7.0, f"{label(g.chimney_height)} chimney", ref=y_back)
    frame(
        ax,
        "SECTION A–A: longitudinal draft through chambers",
        (0.5 * (y_front + y_back), 0.5 * (z_bot + max(ch_top, top_crown))),
        view,
    )


def _cross_section(ax: Axes, solid: ChamberKilnSolid) -> None:
    """Section B-B across chamber 1 width."""
    g = solid.geometry
    view = _cross_view_size(g)
    y_cut = min(g.depth - 0.15, max(0.25, 0.55 * g.depth))
    fill(ax, cut(solid, across(y_cut)))
    hw = inches(g.width) / 2
    out_w = inches(g.outside_width) / 2
    bot = inches(g.foundation_z)
    crown = inches(g.chamber_crown(0))
    hdim(ax, -hw, hw, crown + 14.0, f"{label(g.width)} inside")
    hdim(ax, -out_w, out_w, bot - 12.0, f"{label(g.outside_width)} outside", ref=bot)
    vdim(ax, 0.0, crown, out_w + 10.0, f"{label(g.height + g.arch_rise)} crown", ref=out_w)
    frame(ax, "SECTION B–B: across chamber 1", (0.0, 0.5 * (bot + crown)), view)


def _plan(ax: Axes, solid: ChamberKilnSolid) -> None:
    """Horizontal plan cut near chamber 1 floor + flues/doors/chimney dashed outlines."""
    g = solid.geometry
    view = _long_view_size(g)
    fill(ax, cut(solid, bd.Plane.XY.offset((0.5 * g.height + 0.015) * 1000.0)))
    out_w = inches(g.outside_width) / 2
    y_front = inches(g.firebox_front_y)
    y_back = inches(g.chimney_back_y)
    cw2 = inches(g.chimney_width) / 2
    ax.add_patch(
        Rectangle(
            (-cw2, inches(g.chimney_y0)),
            2 * cw2,
            inches(g.chimney_depth),
            fill=False,
            edgecolor=HIDDEN,
            ls="--",
            lw=0.9,
        )
    )
    dim_y_off = max(10.0, 0.04 * inches(g.overall_length))
    hdim(ax, -out_w, out_w, y_front - dim_y_off, f"{short(g.outside_width)} wide", ref=y_front)
    vdim(ax, 0.0, inches(g.depth), out_w + 10.0, f"{short(g.depth)}", ref=out_w)
    frame(
        ax, "PLAN C–C: chambers, doors & flues", (0.0, 0.5 * (y_front + y_back)), (view[1], view[0])
    )


def _notes(ax: Axes, kiln: ChamberKiln, solid: ChamberKilnSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | {g.count} chamber(s) "
        f"{inches(g.width):.1f} x {inches(g.depth):.1f} x "
        f"{inches(g.height + g.arch_rise):.1f} in ({g.arch_shape}, "
        f"{g.single_chamber_volume / 0.3048**3:.1f} cu ft ea) | "
        f"Mode: {g.fb_mode} | Chimney {inches(g.chimney_width):.1f} x "
        f"{inches(g.chimney_depth):.1f} x {inches(g.chimney_height):.0f} in"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.2)


def draw(kiln: ChamberKiln, solid: ChamberKilnSolid) -> Figure:
    """Architectural orthographic sheet + 3D view + legend + provenance notes."""
    g = solid.geometry
    fig = Figure(figsize=(18.5, 9.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(
        2,
        4,
        height_ratios=[4.3, 1.15],
        width_ratios=[1.35, 0.95, 0.95, 1.05],
        hspace=0.06,
        wspace=0.04,
    )
    _longitudinal_section(fig.add_subplot(grid[0, 0]), solid)
    _cross_section(fig.add_subplot(grid[0, 1]), solid)
    _plan(fig.add_subplot(grid[0, 2]), solid)
    y_mid = 0.5 * (g.firebox_front_y + g.chimney_back_y)
    eye = (-2.2 * g.overall_length, y_mid - 1.8 * g.outside_width, 1.55 * g.top_z)
    look = (0.0, y_mid, 0.38 * g.top_z)
    outside_view(fig.add_subplot(grid[0, 3]), solid, eye, look, "ISOMETRIC (gable & stepped roof)")
    _notes(fig.add_subplot(grid[1, :3]), kiln, solid)
    legend_lines = [
        Line2D([], [], color=PORT, lw=1.0, ls="--", label="inlet / transfer / exit flues"),
        Line2D([], [], color=DOOR, lw=1.1, ls="--", label="door opening"),
        Line2D([], [], color=FLOW, lw=1.3, label="flame & flue gas"),
    ]
    legend(fig.add_subplot(grid[1, 3]), kiln.name, solid, NAMES, legend_lines)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
