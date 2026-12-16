"""Orthographic cut-sheet and isometric view for circular wood-fired bottle kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle

from kilndesigner.resolved.drawing import (
    DOOR,
    FLOW,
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
from kilndesigner.resolved.round_fuel import (
    RoundFuelGeometry,
    RoundFuelKiln,
    RoundFuelSolid,
)

NAMES = {
    "floor": "floor & foundation",
    "firebox": "firebox & pit plinth",
    "grate": "metal grate bars",
    "bag-wall": "perforated bagwall",
    "wall": "round brick wall",
    "door": "door bricking",
    "plug": "plug & cone door",
    "arch": "brick dome ceiling",
    "damper": "perimeter damper blocks",
    "chimney": "conical bottle chimney",
    "post": "setting posts",
    "shelf": "setting shelves",
    "steel": "steel hoop bands",
}


def _sect_view(g: RoundFuelGeometry) -> tuple[float, float]:
    span_z = inches(g.bottle_top_z - g.foundation_z) + 92.0
    span_x = inches(2.0 * g.r_out) + 75.0
    span = max(span_z, span_x)
    return (span * 0.85, span * 1.05)


def _mid_z(g: RoundFuelGeometry) -> float:
    return 0.5 * (inches(g.foundation_z) + inches(g.bottle_top_z))


def _section_aa(ax: Axes, solid: RoundFuelSolid) -> None:
    """Section A-A along firebox center (y = mouth -> chamber center) showing bottle cone."""
    g = solid.geometry
    view = _sect_view(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    r_out = inches(g.r_out)
    r_in = inches(g.r_in)
    z_bot = inches(g.foundation_z)
    z_top = inches(g.bottle_top_z)

    arrow(ax, (-r_out - 15.0, inches(g.grate_top_z) + 12.0), (-20.0, inches(g.grate_top_z) + 10.0))
    arrow(ax, (-inches(g.inlet_radius), inches(g.firebox_top_z)), (-inches(g.inlet_radius), 45.0))
    arrow(
        ax,
        (-inches(g.perim_radius), inches(g.height) + 14.0),
        (-inches(g.top_diameter) * 0.25, z_top + 12.0),
    )

    hdim(ax, -r_in, r_in, z_bot - 22.0, f"{label(g.diameter)} ID", ref=z_bot)
    vdim(ax, inches(g.height), z_top, r_out + 18.0, f"{label(g.chimney_height)} cone", ref=r_out)
    vdim(ax, 0.0, inches(g.height), -r_out - 18.0, f"{label(g.height)} wall", ref=-r_out)
    frame(ax, "SECTION A–A: mouth, dome & bottle cone", (0.0, _mid_z(g)), view)


def _section_bb(ax: Axes, solid: RoundFuelSolid) -> None:
    """Section B-B across firebox cheeks, grate bars, ash pit & dome."""
    g = solid.geometry
    view = _sect_view(g)
    fill(ax, cut(solid, across(-0.5 * g.r_in)))
    r_out = inches(g.r_out)
    z_bot = inches(g.foundation_z)
    aw2 = inches(g.ash_pit_width / 2.0)
    hdim(ax, -r_out, r_out, z_bot - 34.0, f"{label(2 * g.r_out)} outside", ref=z_bot)
    hdim(ax, -aw2, aw2, z_bot - 12.0, f"{short(g.ash_pit_width)} pit", ref=inches(g.pit_floor_z))
    frame(ax, "SECTION B–B: across firebox, grate & bagwall", (0.0, _mid_z(g)), view)


def _plan_cc(ax: Axes, solid: RoundFuelSolid) -> None:
    """Horizontal plan cut at bagwall height showing round wall, inlets, door & setting."""
    g = solid.geometry
    fill(ax, cut(solid, bd.Plane.XY.offset(inches(0.5 * g.bag_height) * 25.4)))
    r_out = inches(g.r_out)
    r_in = inches(g.r_in)
    ax.add_patch(
        Circle((0.0, 0.0), inches(g.inlet_radius), fill=False, edgecolor=PORT, ls="--", lw=1.0)
    )
    ax.add_patch(
        Circle((0.0, 0.0), inches(g.perim_radius), fill=False, edgecolor=FLOW, ls="--", lw=0.8)
    )
    hdim(ax, -r_out, r_out, -r_out - 20.0, f"{label(2 * g.r_out)} OD", ref=-r_out)
    vdim(ax, -r_in, r_in, r_out + 20.0, f"{label(g.diameter)} ID", ref=r_in)
    frame(
        ax,
        "PLAN C–C: round chamber, bagwall & inlets",
        (0.0, 0.0),
        (2 * r_out + 85.0, 2 * r_out + 85.0),
    )


def _notes(ax: Axes, kiln: RoundFuelKiln, solid: RoundFuelSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | {inches(g.diameter):.0f} in ID x "
        f"{inches(g.height):.0f} in wall ({g.chamber_volume / 0.3048**3:.0f} cu ft) | "
        f"{g.bar_count} grate bars / {g.inlet_count} inlets | "
        f"{g.perim_exits}+{g.center_exits} dome exits | "
        f"{inches(g.chimney_height):.0f} in bottle cone ({g.cone_holes} holes)"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.0)


def draw(kiln: RoundFuelKiln, solid: RoundFuelSolid) -> Figure:
    """Architectural orthographic sheet + 3D view + legend + provenance notes."""
    g = solid.geometry
    fig = Figure(figsize=(18.5, 9.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(
        2,
        4,
        height_ratios=[4.3, 1.15],
        width_ratios=[1.0, 1.0, 1.05, 1.05],
        hspace=0.06,
        wspace=0.04,
    )
    _section_aa(fig.add_subplot(grid[0, 0]), solid)
    _section_bb(fig.add_subplot(grid[0, 1]), solid)
    _plan_cc(fig.add_subplot(grid[0, 2]), solid)
    top_z = g.bottle_top_z
    eye = (-2.6 * g.r_out, -3.0 * g.r_out, 1.35 * top_z)
    look = (0.0, 0.0, 0.38 * top_z)
    outside_view(
        fig.add_subplot(grid[0, 3]), solid, eye, look, "ISOMETRIC (mouth, bands & bottle cone)"
    )
    _notes(fig.add_subplot(grid[1, :3]), kiln, solid)
    legend_lines = [
        Line2D([], [], color=PORT, lw=1.0, ls="--", label="inlet ring"),
        Line2D([], [], color=DOOR, lw=1.1, ls="--", label="door"),
        Line2D([], [], color=FLOW, lw=1.3, label="draft & dome exits"),
    ]
    legend(fig.add_subplot(grid[1, 3]), kiln.name, solid, NAMES, legend_lines)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
