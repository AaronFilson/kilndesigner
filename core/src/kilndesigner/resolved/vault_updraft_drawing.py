"""Orthographic cut-sheet and isometric CAD view for vaulted updraft & sub-chamber kilns."""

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
from kilndesigner.resolved.vault_updraft import (
    VaultUpdraftGeometry,
    VaultUpdraftKiln,
    VaultUpdraftSolid,
)

NAMES = {
    "floor-backup": "sub-floor base slab",
    "floor": "perforated ware floor",
    "wall": "upper chamber walls",
    "wall-backup": "sub-chamber outer walls",
    "front": "end gable closures",
    "door": "bricked loading door",
    "arch": "vault / sail-dome roof",
    "firebox": "under-floor / twin fireboxes",
    "pier": "ring arches & under-floor piers",
    "chimney-base": "channel piers",
    "bag-wall": "sub-chamber bagwall",
    "grate": "grate bars",
    "post": "setting posts",
    "shelf": "setting shelves",
}


def _long_size(g: VaultUpdraftGeometry) -> tuple[float, float]:
    span_y = inches(g.top_y - g.front_y) + 54.0
    span_z = inches(g.top_z - g.foundation_z) + 52.0
    return (max(span_y, 120.0), max(span_z, 92.0))


def _cross_size(g: VaultUpdraftGeometry) -> tuple[float, float]:
    span_x = inches(g.width + 2.0 * g.wall) + 52.0
    span_z = inches(g.top_z - g.foundation_z) + 52.0
    return (max(span_x, 96.0), max(span_z, 90.0))


def _long_section(ax: Axes, solid: VaultUpdraftSolid) -> None:
    """Section A-A along centerline showing firebox, perforated floor, vault & roof exits."""
    g = solid.geometry
    view = _long_size(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y0, y1 = inches(g.front_y), inches(g.top_y)
    zb, zt = inches(g.foundation_z), inches(g.top_z)

    arrow(
        ax,
        (y0 - 4.0, inches(g.sub_floor_z + 0.5 * g.below_height)),
        (inches(0.25 * g.length), inches(g.sub_floor_z + 0.5 * g.below_height)),
    )
    arrow(
        ax,
        (inches(0.5 * g.length), inches(g.sub_floor_z + 0.4 * g.below_height)),
        (inches(0.5 * g.length), zt + 5.0),
    )
    hdim(ax, 0.0, inches(g.length), zb - 10.0, f"{label(g.length)} chamber", ref=zb)
    vdim(ax, 0.0, inches(g.crown_front), y1 + 8.0, f"{label(g.crown_front)} crown", ref=y1)
    frame(
        ax, "SECTION A–A: firebox, floor & updraft vault", (0.5 * (y0 + y1), 0.5 * (zb + zt)), view
    )


def _cross_section(ax: Axes, solid: VaultUpdraftSolid) -> None:
    """Section B-B across mid-chamber showing floor arches/channels & upper vault."""
    g = solid.geometry
    view = _cross_size(g)
    yc_cut = g.length * (g.bays // 2 + 0.5) / g.bays
    fill(ax, cut(solid, across(yc_cut)))
    hw = inches(g.width / 2.0)
    ho = inches(g.width / 2.0 + g.wall)
    zb, zt = inches(g.foundation_z), inches(g.top_z)
    hdim(ax, -hw, hw, zt + 8.0, f"{label(g.width)} inside")
    hdim(ax, -ho, ho, zb - 10.0, f"{label(g.width + 2 * g.wall)} outside", ref=zb)
    vdim(ax, inches(g.sub_floor_z), 0.0, ho + 8.0, f"{label(g.below_height)} below", ref=ho)
    frame(ax, "SECTION B–B: across chamber & firebox", (0.0, 0.5 * (zb + zt)), view)


def _plan(ax: Axes, solid: VaultUpdraftSolid) -> None:
    """Plan C-C through upper chamber walls, doors & floor flues."""
    g = solid.geometry
    y0, y1 = inches(g.front_y), inches(g.top_y)
    span_x = inches(g.width + 2.0 * g.wall) + 52.0
    span_y = y1 - y0 + 52.0
    view = (max(span_x, 96.0), max(span_y, 120.0))
    fill(ax, cut(solid, bd.Plane.XY.offset((0.5 * g.floor_rise + 0.25) * 1000.0)))
    ho = inches(g.width / 2.0 + g.wall)
    hdim(ax, -ho, ho, y0 - 10.0, f"{label(g.width + 2 * g.wall)} outside", ref=y0)
    frame(ax, "PLAN C–C: upper chamber & firebox footprint", (0.0, 0.5 * (y0 + y1)), view)


def _notes(ax: Axes, kiln: VaultUpdraftKiln, solid: VaultUpdraftSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | {inches(g.width):.0f} × {inches(g.length):.0f} × "
        f"{inches(g.crown_front):.0f} in ({g.mode}) | Below: {inches(g.below_height):.0f} in | "
        f"Exits: {g.exit_count} | Cone {kiln.rating.cone.text()}"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.2)


def draw(kiln: VaultUpdraftKiln, solid: VaultUpdraftSolid) -> Figure:
    """Render four-panel orthographic CAD sheet for a vaulted updraft kiln."""
    g = solid.geometry
    fig = Figure(figsize=(22, 10), dpi=130, facecolor="white")
    gs = fig.add_gridspec(
        2, 4, height_ratios=[4.3, 1.0], width_ratios=[1.2, 1.0, 1.0, 1.3], hspace=0.08, wspace=0.06
    )

    _long_section(fig.add_subplot(gs[0, 0]), solid)
    _cross_section(fig.add_subplot(gs[0, 1]), solid)
    _plan(fig.add_subplot(gs[0, 2]), solid)
    span = max(g.top_y - g.front_y, g.width + 2.0 * g.wall, g.top_z - g.sub_floor_z)
    eye = (1.6 * span, -1.6 * span, 1.2 * g.top_z)
    look = (0.0, 0.4 * g.length, 0.4 * g.top_z)
    outside_view(fig.add_subplot(gs[0, 3]), solid, eye, look, "ISOMETRIC (vault, exits & firebox)")

    _notes(fig.add_subplot(gs[1, :3]), kiln, solid)

    ax_leg = fig.add_subplot(gs[1, 3])
    handles = [
        Line2D([0], [0], color=PORT, lw=1.2, ls="--", label="floor & roof flues"),
        Line2D([0], [0], color=FLOW, lw=1.5, label="updraft combustion path"),
    ]
    legend(ax_leg, kiln.name, solid, NAMES, handles)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
