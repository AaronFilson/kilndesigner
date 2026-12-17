"""Orthographic cut-sheet and isometric view for circular coal downdraft kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle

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
from kilndesigner.resolved.round_downdraft import (
    RoundDowndraftGeometry,
    RoundDowndraftKiln,
    RoundDowndraftSolid,
)

NAMES = {
    "floor": "floor & collection pit",
    "firebox": "4 radial coal fireboxes",
    "grate": "iron grate bars",
    "bag-wall": "interior bagwalls",
    "wall": "circular chamber wall",
    "door": "bricked door",
    "plug": "stoking plugs",
    "arch": "brick dome & vents",
    "chimney-base": "flue tunnel & chimney foot",
    "chimney": "30 ft brick stack",
    "damper": "flue damper",
    "steel": "steel hoop bands",
    "post": "setting posts",
    "shelf": "setting shelves",
}


def _long_view_size(g: RoundDowndraftGeometry) -> tuple[float, float]:
    span = max(
        inches(g.chimney_back_y + g.r_out) + 46.0, inches(g.top_z - g.foundation_z) + 42.0, 220.0
    )
    return (span * 1.05, span * 0.85)


def _elevation_section(ax: Axes, solid: RoundDowndraftSolid) -> None:
    """Section A-A along centerline from door (-y) through chamber, flue tunnel & 30 ft stack."""
    g = solid.geometry
    view = _long_view_size(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y0 = -inches(g.r_out)
    y1 = inches(g.chimney_back_y)
    zb = inches(g.foundation_z)
    zt = inches(g.top_z)
    ch_mid = inches(0.5 * (g.chimney_y0 + g.chimney_y1))

    arrow(ax, (0.0, inches(g.height) * 0.85), (0.0, -inches(g.collection_height) * 0.5))
    arrow(ax, (inches(g.r_out), inches(g.sub_floor_z) + 6.0), (ch_mid, inches(g.sub_floor_z) + 6.0))
    arrow(ax, (ch_mid, 12.0), (ch_mid, zt + 8.0))
    hdim(
        ax,
        -inches(g.r_in),
        inches(g.r_in),
        inches(g.height + g.dome_rise + g.dome_thickness) + 12.0,
        f"{label(g.diameter)} ID",
    )
    vdim(
        ax,
        inches(g.pit_floor_z),
        inches(g.pit_floor_z + g.chimney_height),
        y1 + 10.0,
        f"{label(g.chimney_height)} chimney",
        ref=y1,
    )
    frame(
        ax,
        "SECTION A–A: downdraft chamber, tunnel & 30 ft stack",
        (0.5 * (y0 + y1), 0.5 * (zb + zt)),
        view,
    )


def _cross_section(ax: Axes, solid: RoundDowndraftSolid) -> None:
    """Section B-B across chamber axis showing dome, bagwalls & 12 floor exits."""
    g = solid.geometry
    r_ex = inches(g.r_out + g.fb_depth + g.fb_wall)
    span = max(
        2.2 * r_ex + 32.0,
        inches(g.height + g.dome_rise + g.dome_thickness - g.foundation_z) + 32.0,
        140.0,
    )
    fill(ax, cut(solid, across(0.0)))
    zb = inches(g.foundation_z)
    zt = inches(g.height + g.dome_rise + g.dome_thickness)
    hdim(ax, -inches(g.r_in), inches(g.r_in), zt + 12.0, f"{label(g.diameter)} inside")
    vdim(
        ax,
        0.0,
        inches(g.height + g.dome_rise),
        inches(g.r_out) + 14.0,
        f"{label(g.height + g.dome_rise)} crown",
        ref=inches(g.r_out),
    )
    frame(ax, "SECTION B–B: chamber, dome & vents", (0.0, 0.5 * (zb + zt)), (span, span * 0.90))


def _plan(ax: Axes, solid: RoundDowndraftSolid) -> None:
    """Plan C-C showing 4 diagonal fireboxes, 12 floor exits, tunnel & detached stack."""
    g = solid.geometry
    view = _long_view_size(g)
    fill(ax, cut(solid, bd.Plane.XY.offset(0.35 * 1000.0)))
    r_o = inches(g.r_out)
    for xc, yc in g.exit_centers:
        ax.add_patch(
            Rectangle(
                (inches(xc - g.exit_width / 2), inches(yc - g.exit_length / 2)),
                inches(g.exit_width),
                inches(g.exit_length),
                fill=False,
                edgecolor=PORT,
                ls="--",
                lw=0.9,
            )
        )
    ax.add_patch(Circle((0.0, 0.0), inches(g.r_in), fill=False, edgecolor=HIDDEN, ls="--", lw=0.9))
    ax.add_patch(
        Rectangle(
            (-inches(g.door_width / 2), -r_o),
            inches(g.door_width),
            inches(g.wall),
            fill=False,
            edgecolor=DOOR,
            ls="--",
            lw=1.0,
        )
    )
    hdim(ax, -r_o, r_o, -r_o - 34.0, f"{short(2 * g.r_out)} OD", ref=-r_o)
    frame(
        ax,
        "PLAN C–C: 4 diagonal fireboxes, exits & stack",
        (0.0, 0.5 * (-r_o + inches(g.chimney_back_y))),
        (view[1], view[0]),
    )


def _notes(ax: Axes, kiln: RoundDowndraftKiln, solid: RoundDowndraftSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | {inches(g.diameter):.0f} in ID × "
        f"{inches(g.height):.0f} in (+ {inches(g.dome_rise):.0f} in dome, "
        f"{g.chamber_volume / 0.3048**3:.1f} cu ft) | {g.fb_count} radial coal fireboxes | "
        f"Chimney {inches(g.chimney_width):.0f} × {inches(g.chimney_depth):.0f} × "
        f"{inches(g.chimney_height):.0f} in"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.2)


def draw(kiln: RoundDowndraftKiln, solid: RoundDowndraftSolid) -> Figure:
    """Orthographic cut-sheet + 3D view + legend + provenance notes."""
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
    _elevation_section(fig.add_subplot(grid[0, 0]), solid)
    _cross_section(fig.add_subplot(grid[0, 1]), solid)
    _plan(fig.add_subplot(grid[0, 2]), solid)
    y_mid = 0.45 * (-g.r_out + g.chimney_back_y)
    span = g.chimney_back_y + g.r_out
    eye = (-1.6 * span, y_mid - 1.5 * span, 1.35 * g.top_z)
    look = (0.0, y_mid, 0.35 * g.top_z)
    outside_view(
        fig.add_subplot(grid[0, 3]), solid, eye, look, "ISOMETRIC (dome, fireboxes & stack)"
    )
    _notes(fig.add_subplot(grid[1, :3]), kiln, solid)
    legend_lines = [
        Line2D([], [], color=PORT, lw=1.0, ls="--", label="12 floor exit flues"),
        Line2D([], [], color=DOOR, lw=1.0, ls="--", label="doorway opening"),
        Line2D([], [], color=FLOW, lw=1.3, label="downdraft flame & flue gas"),
    ]
    legend(fig.add_subplot(grid[1, 3]), kiln.name, solid, NAMES, legend_lines)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
