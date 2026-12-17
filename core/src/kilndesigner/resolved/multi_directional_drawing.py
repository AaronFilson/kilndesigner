"""Orthographic cut-sheet and isometric CAD view for multi-directional twin-vault kilns."""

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
from kilndesigner.resolved.multi_directional import (
    MultiDirectionalGeometry,
    MultiDirectionalKiln,
    MultiDirectionalSolid,
)

NAMES = {
    "floor": "fire-zone & pit floors",
    "wall": "perimeter fire-zone walls",
    "front": "groin arch tympanums",
    "arch": "crossing groin vaults",
    "firebox": "anagama & groundhog fireboxes",
    "door": "bricked firebox doorways",
    "grate": "grate bars",
    "chimney-base": "stack footings",
    "chimney": "single & 3-flue chimneys",
    "damper": "top dampers",
    "post": "setting posts",
    "shelf": "setting shelves",
}


def _long_size(g: MultiDirectionalGeometry) -> tuple[float, float]:
    span_y = inches(g.max_y - g.min_y) + 52.0
    span_z = inches(g.top_z - g.min_z) + 52.0
    return (max(span_y, 120.0), max(span_z, 92.0))


def _cross_size(g: MultiDirectionalGeometry) -> tuple[float, float]:
    span_x = inches(g.max_x - g.min_x) + 52.0
    span_z = inches(g.top_z - g.min_z) + 52.0
    return (max(span_x, 120.0), max(span_z, 92.0))


def _anagama_section(ax: Axes, solid: MultiDirectionalSolid) -> None:
    """Section A-A along anagama axis (-Y firebox through fire zone to +Y single stack)."""
    g = solid.geometry
    view = _long_size(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y0, y1 = inches(g.min_y), inches(g.max_y)
    zb, zt = inches(g.min_z), inches(g.top_z)

    arrow(ax, (y0 - 4.0, inches(0.4 * g.wall_height)), (inches(g.ho), inches(0.4 * g.wall_height)))
    arrow(
        ax,
        (inches(g.ho + 0.5 * g.ana_ch_depth), inches(0.3 * g.wall_height)),
        (inches(g.ho + 0.5 * g.ana_ch_depth), zt + 5.0),
    )
    hdim(ax, -inches(g.hw), inches(g.hw), zb - 10.0, f"{label(g.size)} fire zone", ref=zb)
    vdim(ax, 0.0, inches(g.chimney_height), y1 + 8.0, f"{label(g.chimney_height)} stacks", ref=y1)
    frame(ax, "SECTION A–A: anagama draft (-Y to +Y)", (0.5 * (y0 + y1), 0.5 * (zb + zt)), view)


def _groundhog_section(ax: Axes, solid: MultiDirectionalSolid) -> None:
    """Section B-B along groundhog axis (orthogonal across X)."""
    g = solid.geometry
    view = _cross_size(g)
    fill(ax, cut(solid, across(0.0)))
    x0, x1 = inches(g.min_x), inches(g.max_x)
    zb, zt = inches(g.min_z), inches(g.top_z)
    hdim(ax, -inches(g.hw), inches(g.hw), zb - 10.0, f"{label(g.size)} zone", ref=zb)
    vdim(ax, 0.0, inches(g.crown_height), x1 + 8.0, f"{label(g.crown_height)} crown", ref=x1)
    frame(ax, "SECTION B–B: groundhog axis (across X)", (0.5 * (x0 + x1), 0.5 * (zb + zt)), view)


def _plan(ax: Axes, solid: MultiDirectionalSolid) -> None:
    """Plan C-C showing perpendicular crossing axes, grates & 3-flue / single stacks."""
    g = solid.geometry
    x0, x1 = inches(g.min_x), inches(g.max_x)
    y0, y1 = inches(g.min_y), inches(g.max_y)
    span_x = x1 - x0 + 52.0
    span_y = y1 - y0 + 52.0
    span = max(span_x, span_y, 120.0)
    fill(ax, cut(solid, bd.Plane.XY.offset(180.0)))
    hdim(ax, -inches(g.hw), inches(g.hw), y0 - 10.0, f"{label(g.size)} square zone", ref=y0)
    frame(
        ax,
        "PLAN C–C: perpendicular twin-draft layout",
        (0.5 * (x0 + x1), 0.5 * (y0 + y1)),
        (span, span),
    )


def _notes(ax: Axes, kiln: MultiDirectionalKiln, solid: MultiDirectionalSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | {inches(g.size):.0f} × {inches(g.size):.0f} in zone × "
        f"{inches(g.crown_height):.0f} in groin crown | "
        f"Stacks: {inches(g.chimney_height):.0f} in | Cone {kiln.rating.cone.text()}"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.2)


def draw(kiln: MultiDirectionalKiln, solid: MultiDirectionalSolid) -> Figure:
    """Render four-panel orthographic CAD sheet for a multi-directional kiln."""
    g = solid.geometry
    fig = Figure(figsize=(22, 10), dpi=130, facecolor="white")
    gs = fig.add_gridspec(
        2, 4, height_ratios=[4.3, 1.0], width_ratios=[1.1, 1.1, 1.0, 1.3], hspace=0.08, wspace=0.06
    )

    _anagama_section(fig.add_subplot(gs[0, 0]), solid)
    _groundhog_section(fig.add_subplot(gs[0, 1]), solid)
    _plan(fig.add_subplot(gs[0, 2]), solid)
    span = max(g.max_y - g.min_y, g.max_x - g.min_x, g.top_z - g.min_z)
    eye = (1.6 * span, -1.6 * span, 1.2 * g.top_z)
    look = (0.5 * (g.min_x + g.max_x), 0.5 * (g.min_y + g.max_y), 0.4 * g.crown_height)
    outside_view(
        fig.add_subplot(gs[0, 3]), solid, eye, look, "ISOMETRIC (groin vaults & dual stacks)"
    )

    _notes(fig.add_subplot(gs[1, :3]), kiln, solid)

    ax_leg = fig.add_subplot(gs[1, 3])
    handles = [
        Line2D([0], [0], color=PORT, lw=1.2, ls="--", label="orthogonal throats & exits"),
        Line2D([0], [0], color=FLOW, lw=1.5, label="crossing dual-axis draft"),
    ]
    legend(ax_leg, kiln.name, solid, NAMES, handles)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
