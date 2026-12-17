"""Orthographic cut-sheet and isometric CAD view for rectangular downdraft kilns."""

from __future__ import annotations

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D

from kilndesigner.resolved.downdraft_fuel import (
    DowndraftFuelGeometry,
    DowndraftFuelKiln,
    DowndraftFuelSolid,
)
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

NAMES = {
    "floor-backup": "sub-floor base slab",
    "floor": "perforated hearth & firebox floor",
    "chimney-base": "flue piers, connection & stack base",
    "wall": "chamber inner lining",
    "wall-backup": "plinth & battered outer walls",
    "front": "front & back end walls",
    "door": "bricked doorway",
    "arch": "roof / vault arch",
    "firebox": "side coal fireboxes",
    "bag-wall": "interior bagwalls",
    "grate": "grate bars",
    "burner": "venturi burners / oil drip plates",
    "steel": "steel frame posts",
    "chimney": "chimney shaft",
    "damper": "top damper",
    "post": "setting posts",
    "shelf": "setting shelves",
}


def _long_size(g: DowndraftFuelGeometry) -> tuple[float, float]:
    span_y = inches(g.top_y - g.front_y) + 52.0
    span_z = inches(g.top_z - g.foundation_z) + 48.0
    return (max(span_y, 110.0), max(span_z, 90.0))


def _cross_size(g: DowndraftFuelGeometry) -> tuple[float, float]:
    extra = 2.0 * (g.fb_depth + g.fb_wall) if g.mode == "coal-sides" else 0.0
    span_x = inches(g.width + 2.0 * g.battered_base_wall + extra) + 50.0
    span_z = inches(g.roof_top_z - g.foundation_z) + 48.0
    return (max(span_x, 96.0), max(span_z, 86.0))


def _long_section(ax: Axes, solid: DowndraftFuelSolid) -> None:
    """Section A-A along centerline showing hearth exits, sub-floor flue & chimney."""
    g = solid.geometry
    view = _long_size(g)
    plane = bd.Plane(origin=(0, 0, 0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))
    y0, y1 = inches(g.front_y), inches(g.top_y)
    zb, zt = inches(g.foundation_z), inches(g.top_z)

    arrow(
        ax,
        (inches(0.25 * g.length), inches(0.75 * g.height)),
        (inches(0.55 * g.length), inches(0.15 * g.height)),
    )
    arrow(
        ax,
        (inches(0.55 * g.length), inches(g.pit_floor_z * 0.5)),
        (inches(g.stack_front_y + 0.5 * g.chimney_depth), inches(g.pit_floor_z * 0.5)),
    )
    arrow(
        ax,
        (inches(g.stack_front_y + 0.5 * g.chimney_depth), 0.0),
        (inches(g.stack_front_y + 0.5 * g.chimney_depth), zt + 5.0),
    )
    hdim(ax, 0.0, inches(g.length), zb - 10.0, f"{label(g.length)} chamber", ref=zb)
    vdim(
        ax,
        inches(g.pit_floor_z),
        inches(g.pit_floor_z + g.chimney_height),
        y1 + 8.0,
        f"{label(g.chimney_height)} chimney",
        ref=y1,
    )
    frame(
        ax,
        "SECTION A–A: downdraft hearth, flue & chimney",
        (0.5 * (y0 + y1), 0.5 * (zb + zt)),
        view,
    )


def _cross_section(ax: Axes, solid: DowndraftFuelSolid) -> None:
    """Section B-B across chamber mid-length."""
    g = solid.geometry
    view = _cross_size(g)
    fill(ax, cut(solid, across(0.5 * g.length)))
    hw = inches(g.width / 2.0)
    ho = inches(g.width / 2.0 + g.battered_base_wall)
    zb, zt = inches(g.foundation_z), inches(g.roof_top_z)
    crown = g.height + (0.0 if g.roof_shape == "flat" else g.roof_rise)
    hdim(ax, -hw, hw, zt + 8.0, f"{label(g.width)} inside")
    hdim(ax, -ho, ho, zb - 10.0, f"{label(g.width + 2 * g.battered_base_wall)} outside", ref=zb)
    vdim(ax, 0.0, inches(crown), ho + 8.0, f"{label(crown)} crown", ref=ho)
    frame(ax, "SECTION B–B: chamber, bagwalls & flues", (0.0, 0.5 * (zb + zt)), view)


def _plan(ax: Axes, solid: DowndraftFuelSolid) -> None:
    """Plan C-C showing chamber, bagwalls, fireboxes/ports & rear stack."""
    g = solid.geometry
    y0, y1 = inches(g.front_y), inches(g.top_y)
    extra = 2.0 * (g.fb_depth + g.fb_wall) if g.mode == "coal-sides" else 0.0
    span_x = inches(g.width + 2.0 * g.battered_base_wall + extra) + 50.0
    span_y = y1 - y0 + 50.0
    view = (max(span_x, 96.0), max(span_y, 110.0))
    fill(ax, cut(solid, bd.Plane.XY.offset(180.0)))
    hw = inches(g.width / 2.0)
    hdim(ax, -hw, hw, y0 - 10.0, f"{label(g.width)} inside", ref=y0)
    frame(ax, "PLAN C–C: chamber, firing ports & stack", (0.0, 0.5 * (y0 + y1)), view)


def _notes(ax: Axes, kiln: DowndraftFuelKiln, solid: DowndraftFuelSolid) -> None:
    g = solid.geometry
    notes_box(ax)
    ax.text(0.01, 0.90, kiln.name, fontsize=12, fontweight="bold", color="#1f2933", va="top")
    facts = (
        f"{len(solid.parts)} solid parts | {inches(g.width):.0f} × {inches(g.length):.0f} × "
        f"{inches(g.height):.0f} in ({g.mode}) | Chimney: {inches(g.chimney_height):.0f} in | "
        f"Cone {kiln.rating.cone.text()}"
    )
    ax.text(0.01, 0.67, facts, fontsize=7.2, color="#1f2933", va="top")
    chosen_note(ax, kiln, 0.43, width=210, fontsize=6.2)


def draw(kiln: DowndraftFuelKiln, solid: DowndraftFuelSolid) -> Figure:
    """Render four-panel orthographic CAD sheet for rectangular downdraft kiln."""
    g = solid.geometry
    fig = Figure(figsize=(22, 10), dpi=130, facecolor="white")
    gs = fig.add_gridspec(
        2, 4, height_ratios=[4.3, 1.0], width_ratios=[1.2, 1.0, 1.0, 1.3], hspace=0.08, wspace=0.06
    )

    _long_section(fig.add_subplot(gs[0, 0]), solid)
    _cross_section(fig.add_subplot(gs[0, 1]), solid)
    _plan(fig.add_subplot(gs[0, 2]), solid)
    span = max(g.top_y - g.front_y, g.width + 2.0 * g.battered_base_wall, g.top_z - g.foundation_z)
    eye = (1.6 * span, -1.6 * span, 1.15 * g.roof_top_z)
    look = (0.0, 0.45 * g.length, 0.4 * g.roof_top_z)
    outside_view(
        fig.add_subplot(gs[0, 3]), solid, eye, look, "ISOMETRIC (chamber, fireboxes & stack)"
    )

    _notes(fig.add_subplot(gs[1, :3]), kiln, solid)

    ax_leg = fig.add_subplot(gs[1, 3])
    handles = [
        Line2D([0], [0], color=PORT, lw=1.2, ls="--", label="ports / floor exits"),
        Line2D([0], [0], color=FLOW, lw=1.5, label="downdraft & flue gas"),
    ]
    legend(ax_leg, kiln.name, solid, NAMES, handles)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.96, bottom=0.03)
    return fig
