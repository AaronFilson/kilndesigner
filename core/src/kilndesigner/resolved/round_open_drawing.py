"""Orthographic cut-sheet and 3D view for circular open-top updraft & muffle kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle

from kilndesigner.resolved.drawing import (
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
from kilndesigner.resolved.round_open import RoundOpenGeometry, RoundOpenKiln, RoundOpenSolid

NAMES = {
    "floor": "floor, spokes & dome",
    "firebox": "firebox shell",
    "chimney-base": "trench walls",
    "grate": "grate bars",
    "wall": "chamber cylinder",
    "wall-brick": "muffle cylinder",
    "pier": "trunk, pedestal & wedges",
    "cap": "shard cover cap",
    "lid": "muffle lid",
    "post": "setting posts",
    "shelf": "setting shelves",
}


def _sec_size(g: RoundOpenGeometry) -> tuple[float, float]:
    span_w = max(inches(-g.front_y + g.r_out), 2.0 * inches(g.r_out)) + 34.0
    span_h = inches(g.top_z - g.foundation_z) + 46.0
    span = max(span_w, span_h, 88.0)
    return (span, span * 0.90)


def _elevation_section(ax: Axes, solid: RoundOpenSolid) -> None:
    """Section A-A along centerline showing firebox mouth, floor/muffle & updraft flame."""
    g = solid.geometry
    view = _sec_size(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y0 = inches(g.front_y)
    y1 = inches(g.r_out)
    zb = inches(g.foundation_z)
    zt = inches(g.top_z)

    arrow(ax, (y0 - 4.0, inches(g.pit_floor_z) + 6.0), (-inches(g.r_in) * 0.35, 3.0))
    arrow(ax, (0.0, inches(g.floor_top_z) + 4.0), (0.0, zt + 5.0))
    hdim(ax, -inches(g.r_in), inches(g.r_in), zt + 10.0, f"{label(g.diameter)} ID")
    hdim(ax, -inches(g.r_out), inches(g.r_out), zb - 10.0, f"{label(2 * g.r_out)} OD", ref=zb)
    vdim(ax, 0.0, inches(g.height), y1 + 8.0, f"{label(g.height)} chamber", ref=y1)
    frame(ax, "SECTION A–A: front-to-back updraft", (0.5 * (y0 + y1), 0.5 * (zb + zt)), view)


def _cross_section(ax: Axes, solid: RoundOpenSolid) -> None:
    """Section B-B across kiln axis."""
    g = solid.geometry
    view = _sec_size(g)
    fill(ax, cut(solid, across(0.0)))
    r_o = inches(g.r_out)
    zb = inches(g.foundation_z)
    zt = inches(g.top_z)
    hdim(ax, -inches(g.r_in), inches(g.r_in), zt + 10.0, f"{label(g.diameter)} inside")
    vdim(
        ax,
        inches(g.pit_floor_z),
        inches(g.top_z),
        r_o + 8.0,
        f"{label(g.top_z - g.pit_floor_z)} total",
        ref=r_o,
    )
    frame(ax, "SECTION B–B: across kiln", (0.0, 0.5 * (zb + zt)), view)


def _plan(ax: Axes, solid: RoundOpenSolid) -> None:
    """Plan view showing floor spokes/inlets/muffle annulus & chamber rim."""
    g = solid.geometry
    view = _sec_size(g)
    if g.floor_mode == "muffle":
        z_cut = g.muffle_pedestal_height + 0.3 * g.muffle_height
    elif g.floor_mode == "umbrella":
        z_cut = -0.5 * g.floor_thickness
    else:
        z_cut = max(-0.5 * g.floor_thickness, g.floor_top_z * 0.5)
    fill(ax, cut(solid, bd.Plane.XY.offset(z_cut * 1000.0)))
    r_o = inches(g.r_out)
    ax.add_patch(
        Circle(
            (0.0, 0.0), inches(g.exhaust_diameter / 2), fill=False, edgecolor=PORT, ls="--", lw=1.0
        )
    )
    ax.add_patch(Circle((0.0, 0.0), inches(g.r_in), fill=False, edgecolor=HIDDEN, ls="--", lw=0.9))
    hdim(ax, -r_o, r_o, inches(g.front_y) - 9.0, f"{short(2 * g.r_out)} OD", ref=inches(g.front_y))
    frame(ax, "PLAN C–C: floor / inlets & rim", (0.0, 0.5 * (inches(g.front_y) + r_o)), view)


def _notes(ax: Axes, kiln: RoundOpenKiln, solid: RoundOpenSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | {inches(g.diameter):.0f} in ID × "
        f"{inches(g.height):.0f} in tall ({g.floor_mode}, "
        f"{g.chamber_volume / 0.3048**3:.1f} cu ft) | "
        f"{g.inlet_count} inlets | Cone {kiln.rating.cone.text()}"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.2)


def draw(kiln: RoundOpenKiln, solid: RoundOpenSolid) -> Figure:
    """Orthographic cut-sheet + 3D view + legend + provenance notes."""
    g = solid.geometry
    fig = Figure(figsize=(18.5, 9.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(
        2,
        4,
        height_ratios=[4.3, 1.15],
        width_ratios=[1.1, 1.1, 1.0, 1.1],
        hspace=0.06,
        wspace=0.04,
    )
    _elevation_section(fig.add_subplot(grid[0, 0]), solid)
    _cross_section(fig.add_subplot(grid[0, 1]), solid)
    _plan(fig.add_subplot(grid[0, 2]), solid)
    span = max(2.2 * g.r_out, g.top_z - g.foundation_z)
    eye = (-2.3 * span, -2.5 * span, 1.55 * g.top_z)
    look = (0.0, 0.2 * g.front_y, 0.4 * g.top_z)
    outside_view(fig.add_subplot(grid[0, 3]), solid, eye, look, "ISOMETRIC (exterior & mouth)")
    _notes(fig.add_subplot(grid[1, :3]), kiln, solid)
    legend_lines = [
        Line2D([], [], color=PORT, lw=1.0, ls="--", label="exhaust opening"),
        Line2D([], [], color=HIDDEN, lw=0.9, ls="--", label="chamber inside wall"),
        Line2D([], [], color=FLOW, lw=1.3, label="updraft flame & gas"),
    ]
    legend(fig.add_subplot(grid[1, 3]), kiln.name, solid, NAMES, legend_lines)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
