"""Orthographic cut-sheet and isometric CAD view for tube, anagama & tunnel kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from kilndesigner.resolved.drawing import (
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
    vdim,
)
from kilndesigner.resolved.tube_kiln import TubeKiln, TubeKilnGeometry, TubeKilnSolid

NAMES = {
    "floor": "floor slabs & hearth",
    "wall": "lower side walls",
    "wall-brick": "internal baffle walls",
    "arch": "vault rings & voussoirs",
    "bank": "earth / stone side buttresses",
    "front": "front & end closures",
    "firebox": "firebox & pit cheeks",
    "bag-wall": "checkerboard bagwall",
    "grate": "grate bars",
    "door": "bricked doors & stokes",
    "peep-brick": "side stoke & spy plugs",
    "chimney-base": "throat & stack footing",
    "chimney": "chimney stack(s)",
    "damper": "top damper(s)",
    "post": "setting posts",
    "shelf": "setting shelves",
}


def _long_size(g: TubeKilnGeometry) -> tuple[float, float]:
    span_y = inches(g.top_y - g.front_y) + 54.0
    span_z = inches(g.top_z - g.min_z) + 52.0
    return (max(span_y, 120.0), max(span_z, 84.0))


def _cross_size(g: TubeKilnGeometry) -> tuple[float, float]:
    max_w = (
        max(g.width_front, g.width_mid, g.width_back) + 2.0 * g.wall + (0.6 if g.has_bank else 0.0)
    )
    span_x = inches(max_w) + 50.0
    span_z = (
        inches(
            g.total_slope_rise + max(g.crown_front, g.crown_mid, g.crown_back) + g.wall - g.min_z
        )
        + 46.0
    )
    return (max(span_x, 90.0), max(span_z, 80.0))


def _long_section(ax: Axes, solid: TubeKilnSolid) -> None:
    """Section A-A along kiln centerline showing climb slope, baffles, fireboxes & stack."""
    g = solid.geometry
    view = _long_size(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y0, y1 = inches(g.front_y), inches(g.top_y)
    zb, zt = inches(g.min_z), inches(g.top_z)

    arrow(
        ax,
        (0.0, inches(0.45 * g.crown_front)),
        (inches(g.length), inches(g.total_slope_rise + 0.55 * g.crown_back)),
    )
    if g.chimney_mode in ("rear-stack", "hill-flue", "twin"):
        cy = inches(g.length + g.wall + g.throat_length + 0.5 * g.chimney_depth)
        arrow(ax, (cy, inches(g.total_slope_rise + 0.5 * g.crown_back)), (cy, zt + 5.0))
    hdim(ax, 0.0, inches(g.length), zb - 10.0, f"{label(g.length)} tunnel", ref=zb)
    vdim(
        ax,
        inches(g.total_slope_rise),
        inches(g.total_slope_rise + g.chimney_height),
        y1 + 8.0,
        f"{label(g.chimney_height)} chimney",
        ref=y1,
    )
    frame(ax, "SECTION A–A: longitudinal draft & slope", (0.5 * (y0 + y1), 0.5 * (zb + zt)), view)


def _cross_section(ax: Axes, solid: TubeKilnSolid) -> None:
    """Section B-B across widest tunnel station."""
    g = solid.geometry
    view = _cross_size(g)
    bay_idx = min(g.bays - 1, max(0, int(g.mid_frac * g.bays)))
    ym = g.length * (bay_idx + 0.5) / g.bays
    fill(ax, cut(solid, across(ym)))
    wm = g.width_at(ym)
    hw = inches(wm / 2.0)
    ho = inches(wm / 2.0 + g.wall)
    zf = inches(g.floor_z(ym))
    zc = inches(g.floor_z(ym) + g.crown_at(ym))
    zb = inches(g.floor_z(ym) - g.floor_thickness)
    hdim(ax, -hw, hw, zc + inches(g.wall) + 8.0, f"{label(wm)} inside")
    hdim(ax, -ho, ho, zb - 10.0, f"{label(wm + 2 * g.wall)} outside", ref=zb)
    vdim(ax, zf, zc, ho + 8.0, f"{label(g.crown_at(ym))} crown", ref=ho)
    frame(ax, "SECTION B–B: mid-tunnel arch & floor", (0.0, 0.5 * (zb + zc + inches(g.wall))), view)


def _plan(ax: Axes, solid: TubeKilnSolid) -> None:
    """Plan C-C horizontal slice through chamber, doors, baffles & rear chimney."""
    g = solid.geometry
    y0, y1 = inches(g.front_y), inches(g.top_y)
    max_w = (
        max(g.width_front, g.width_mid, g.width_back) + 2.0 * g.wall + (0.6 if g.has_bank else 0.0)
    )
    span_x = inches(max_w) + 46.0
    span_y = y1 - y0 + 48.0
    view = (max(span_x, 90.0), max(span_y, 120.0))
    z_slice = 0.5 * g.total_slope_rise + 0.25 * g.crown_front
    fill(ax, cut(solid, bd.Plane.XY.offset(z_slice * 1000.0)))
    ho0 = inches(g.width_front / 2.0 + g.wall)
    hdim(ax, -ho0, ho0, y0 - 10.0, f"{label(g.width_front + 2 * g.wall)} wide", ref=y0)
    frame(ax, "PLAN C–C: tunnel footprint, doors & stack", (0.0, 0.5 * (y0 + y1)), view)


def _notes(ax: Axes, kiln: TubeKiln, solid: TubeKilnSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | {inches(g.length):.0f} in long × "
        f"{inches(g.width_front):.0f}→{inches(g.width_back):.0f} in wide ({g.vault_shape}) | "
        f"{g.slope_deg:.1f}° slope | Chimney: {g.chimney_mode} | Cone {kiln.rating.cone.text()}"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.2)


def draw(kiln: TubeKiln, solid: TubeKilnSolid) -> Figure:
    """Render four-panel orthographic CAD sheet for a tube kiln."""
    g = solid.geometry
    fig = Figure(figsize=(22, 10), dpi=130, facecolor="white")
    gs = fig.add_gridspec(
        2,
        4,
        height_ratios=[4.3, 1.0],
        width_ratios=[1.25, 0.9, 0.95, 1.3],
        hspace=0.08,
        wspace=0.06,
    )

    _long_section(fig.add_subplot(gs[0, 0]), solid)
    _cross_section(fig.add_subplot(gs[0, 1]), solid)
    _plan(fig.add_subplot(gs[0, 2]), solid)
    span = max(
        g.top_y - g.front_y, max(g.width_front, g.width_back) + 2.0 * g.wall, g.top_z - g.min_z
    )
    eye = (1.6 * span, -1.6 * span, 1.15 * g.top_z)
    look = (0.0, 0.4 * g.length, 0.35 * g.top_z)
    outside_view(fig.add_subplot(gs[0, 3]), solid, eye, look, "ISOMETRIC (tube, openings & stack)")

    _notes(fig.add_subplot(gs[1, :3]), kiln, solid)

    ax_leg = fig.add_subplot(gs[1, 3])
    handles = [
        Line2D([0], [0], color=PORT, lw=1.2, ls="--", label="stoke / port opening"),
        Line2D([0], [0], color=FLOW, lw=1.5, label="flame & flue path"),
    ]
    legend(ax_leg, kiln.name, solid, NAMES, handles)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
