"""Architectural orthographic and isometric cut sheet for Kei Fujiwara's Bizen kiln."""

from __future__ import annotations

import textwrap

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle

from kilndesigner.resolved import bizen
from kilndesigner.resolved.bizen import BizenGeometry, BizenKiln
from kilndesigner.resolved.drawing import (
    FLOW,
    HIDDEN,
    INK,
    PORT,
    SETTING,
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
from kilndesigner.resolved.solid import MM, Solid, fresh

FT3 = 0.3048**3
SPY = "#0e7490"

NAMES = {
    bizen.HILL_KIND: "hillside & shaped earth fill",
    bizen.FLOOR_KIND: "chamber floors",
    bizen.FIREBOX_KIND: "boat-nosed dogi arch & front wall",
    bizen.WALL_KIND: "pier cross-walls, side walls & stack",
    bizen.DOOR_KIND: "coursed doors (dogi, 1st chamber & kedo)",
    bizen.ARCH_KIND: "chamber vaults & door arch rings",
    bizen.OVERCOAT_KIND: "clay-straw-earth overcoat",
    bizen.PLUG_KIND: "takiguchi side stoke plugs",
    bizen.SHELF_KIND: "ware & step shelves",
    bizen.POST_KIND: "shelf posts",
    bizen.CHIMNEY_KIND: "25 ft round chimney shaft",
    bizen.CHIMNEY_BASE_KIND: "chimney base pedestal",
    bizen.CAP_KIND: "himitsu & converging stack cover",
    bizen.DAMPER_KIND: "sliding flue damper slab",
}


def _side(ax: Axes, solid: Solid[BizenGeometry]) -> None:
    """Section A-A: centerline cut showing dogi incline, himitsu, chambers & 25 ft chimney."""
    g = solid.geometry
    plane = bd.Plane(origin=(0.0, 0.0, 0.0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    fill(ax, cut(solid, plane))

    tot_in = inches(g.brick_length_total)
    chm_top = inches(g.chimney_top_z)
    ax.plot([-16.0, tot_in + 18.0], [-6.0, -6.0], color=INK, lw=0.9)
    ax.plot([-16.0, tot_in + 18.0], [0.0, 0.0], color=INK, lw=0.6, ls=":")

    top_arch_in = inches(g.ch1_floor + g.ch1_crown + g.arch_thickness + g.overcoat)
    hdim(ax, 0.0, inches(g.y_dh0), -18.0, f"{label(g.dogi_outer_length)} dogi", ref=0.0)
    hdim(
        ax,
        inches(g.y_dh1),
        inches(g.y_him1),
        top_arch_in + 30.0,
        f"{short(g.himitsu_length)} himitsu",
        ref=inches(g.ch1_floor + g.himitsu_height + g.himitsu_roof),
    )
    hdim(
        ax,
        inches(g.y_h1_1),
        inches(g.y_ch1_1),
        top_arch_in + 10.0,
        f"{label(g.ch1_length)} ch1",
        ref=inches(g.ch1_floor + g.ch1_crown),
    )
    hdim(
        ax,
        inches(g.y_mid1),
        inches(g.y_kedo1),
        top_arch_in + 10.0,
        f"{label(g.kedo_length)} kedo",
        ref=inches(g.kedo_floor + g.kedo_crown),
    )
    hdim(
        ax, inches(g.y_kexit1), inches(g.y_stack1), -18.0, f"{label(g.stack_length)} stack", ref=0.0
    )
    hdim(ax, 0.0, tot_in, -30.0, f"{label(g.brick_length_total)} brick length", ref=-6.0)

    vdim(
        ax,
        0.0,
        inches(g.dogi_crown),
        inches(g.y_dh0 * 0.55),
        f"{label(g.dogi_crown)}",
        text_right=False,
    )
    vdim(
        ax,
        inches(g.ch1_floor),
        inches(g.ch1_floor + g.himitsu_height),
        inches((g.y_dh1 + g.y_him1) / 2),
        f"{label(g.himitsu_height)}",
        text_right=True,
    )
    vdim(
        ax,
        inches(g.ch1_floor),
        inches(g.ch1_floor + g.ch1_crown),
        inches((g.y_h1_1 + g.y_ch1_1) / 2),
        f"{label(g.ch1_crown)}",
        text_right=False,
    )
    vdim(
        ax,
        inches(g.kedo_floor),
        inches(g.kedo_floor + g.kedo_crown),
        inches((g.y_mid1 + g.y_kedo1) / 2),
        f"{label(g.kedo_crown)}",
        text_right=False,
    )
    vdim(
        ax,
        inches(g.ch1_floor),
        chm_top,
        tot_in + 16.0,
        f"{label(g.top_above_ch1)} chimney",
        ref=tot_in,
    )

    # Projected right-side ports in dashed style (mempo, spy, takiguchi)
    for y_m, z_m in (
        (g.y_front + 0.45 * (g.y_dh0 - g.y_front), 0.42 * g.dogi_crown),
        (g.y_front + 0.78 * (g.y_dh0 - g.y_front), 0.30 * g.dogi_crown),
    ):
        sz = inches(g.mempo_size)
        ax.add_patch(
            Rectangle(
                (inches(y_m) - sz / 2, inches(z_m) - sz / 2),
                sz,
                sz,
                fill=False,
                edgecolor=SPY,
                ls="--",
                lw=1.0,
            )
        )
    for y_s, z_s in (
        (g.y_front + 0.56 * (g.y_dh0 - g.y_front), 0.28),
        (g.y_front + 0.86 * (g.y_dh0 - g.y_front), 0.45),
    ):
        ax.add_patch(
            Circle(
                (inches(y_s), inches(z_s)),
                inches(g.spy_diameter) / 2,
                fill=False,
                edgecolor=SPY,
                ls="--",
                lw=1.0,
            )
        )

    arrow(
        ax,
        (4.0, inches(g.air_height) / 2),
        (inches(g.dogi_hearth_length), inches(g.air_height) / 2),
    )
    arrow(
        ax,
        (inches(g.y_dh0) - 6.0, inches(g.ch1_floor) + 3.0),
        (inches(g.y_h1_1) + 6.0, inches(g.ch1_floor) + 3.0),
    )
    arrow(
        ax,
        (inches(g.y_chimney_center), inches(g.kedo_floor) + 12.0),
        (inches(g.y_chimney_center), chm_top - 10.0),
    )

    ann_z = top_arch_in + 62.0
    ax.annotate(
        "DOGI\n(3 step tiers)",
        (inches(g.y_dh0 * 0.55), inches(g.dogi_crown + g.arch_thickness + g.overcoat)),
        (inches(g.y_dh0 * 0.45), ann_z),
        fontsize=6.0,
        color=INK,
        ha="center",
        arrowprops={"arrowstyle": "-", "color": INK, "lw": 0.6},
    )
    ax.annotate(
        "HIMITSU\n(secret chamber)",
        (inches((g.y_dh1 + g.y_him1) / 2), inches(g.ch1_floor + g.himitsu_height + g.himitsu_roof)),
        (inches(g.y_him1) - 10.0, ann_z),
        fontsize=6.0,
        color=PORT,
        ha="center",
        arrowprops={"arrowstyle": "-", "color": PORT, "lw": 0.6},
    )
    ax.annotate(
        "1ST CHAMBER &\nKEDO (right doors)",
        (inches(g.y_ch1_1), top_arch_in),
        (inches(g.y_ch1_1) + 12.0, ann_z),
        fontsize=6.0,
        color=SPY,
        ha="center",
        arrowprops={"arrowstyle": "-", "color": SPY, "lw": 0.6},
    )
    ax.annotate(
        "FLUE\nDAMPER",
        (inches(g.y_kexit1 + g.damper_offset), inches(g.kedo_floor + g.damper_height)),
        (inches(g.y_kexit1 + g.damper_offset), ann_z),
        fontsize=6.0,
        color=INK,
        ha="center",
        arrowprops={"arrowstyle": "-", "color": INK, "lw": 0.6},
    )

    frame(
        ax,
        "SECTION A–A: longitudinal elevation & ports",
        (tot_in / 2 + 4.0, chm_top * 0.42),
        (tot_in + 80.0, chm_top + 70.0),
    )


def _front(ax: Axes, solid: Solid[BizenGeometry]) -> None:
    """Section C-C: front cut across dogi nose, door & air/fire ports inside wider 1st chamber."""
    g = solid.geometry
    fill(ax, cut(solid, across(g.y_front * 0.5)))

    hw_1 = inches(g.ch1_width / 2 + g.wall_thickness)
    top_1 = inches(g.ch1_floor + g.ch1_crown + g.arch_thickness + g.overcoat)
    hdim(
        ax,
        -inches(g.dogi_door_width / 2),
        inches(g.dogi_door_width / 2),
        -12.0,
        f"{short(g.dogi_door_width)} dogi door",
        ref=0.0,
    )
    hdim(ax, -hw_1, hw_1, -22.0, f"{short(g.outer_width)} 1st ch outer", ref=inches(g.ch1_floor))
    vdim(ax, 0.0, inches(g.dogi_front_crown), 0.0, f"{short(g.dogi_front_crown)}", text_right=True)
    vdim(ax, 0.0, top_1, hw_1 + 12.0, f"{short(g.ch1_floor + g.ch1_crown)} ch1 peak", ref=hw_1)

    ax.annotate(
        "DOGI DOOR\n(AIR + FIRE HOLE)",
        (0.0, inches(g.air_height + g.lintel + g.fire_height / 2)),
        (-hw_1 * 0.65, top_1 + 12.0),
        fontsize=6.0,
        color=PORT,
        ha="center",
        arrowprops={"arrowstyle": "-", "color": PORT, "lw": 0.6},
    )
    frame(
        ax,
        "SECTION C–C: across dogi nose & air/fire holes",
        (0.0, top_1 / 2 - 4.0),
        (2 * hw_1 + 78.0, top_1 + 58.0),
    )


def _plan(ax: Axes, solid: Solid[BizenGeometry]) -> None:
    """Plan B-B horizontal cut at 1st chamber flue height across dogi, himitsu, ch1 & stack."""
    g = solid.geometry
    cut_z = g.ch1_floor + g.out_flue_height * 0.5
    fill(ax, cut(solid, bd.Plane.XY.offset(cut_z * MM)))

    tot_in = inches(g.brick_length_total)
    hw_1 = inches(g.ch1_width / 2)
    hw_d = inches(g.dogi_back_width / 2)
    hdim(ax, -hw_d, hw_d, inches(g.y_dh0) - 6.0, f"{label(g.dogi_back_width)} dogi inside")
    hdim(ax, -hw_1, hw_1, inches(g.y_h1_1 + g.ch1_length / 2), f"{short(g.ch1_width)} 1st ch")
    vdim(
        ax,
        0.0,
        tot_in,
        -inches(g.outer_width / 2) - 16.0,
        f"{label(g.brick_length_total)} length",
        ref=-hw_1,
    )

    ax.annotate(
        "right (+x): ch1 door +\ntakiguchi + mempo ana",
        (
            inches(g.ch1_width / 2 + g.wall_thickness),
            inches(g.y_h1_1 + g.ch1_door_offset + g.ch1_door_width / 2),
        ),
        (inches(g.ch1_width / 2 + g.wall_thickness) + 18.0, inches(g.y_h1_1 + g.ch1_length / 2)),
        fontsize=6.0,
        color=PORT,
        ha="left",
        va="center",
        arrowprops={"arrowstyle": "-", "color": PORT, "lw": 0.6},
    )
    ax.annotate(
        "5 himitsu exit flues &\n1st ch himichi trough",
        (0.0, inches(g.y_h1_1)),
        (inches(g.ch1_width / 2 + g.wall_thickness) + 18.0, inches(g.y_dh1)),
        fontsize=6.0,
        color=SETTING,
        ha="left",
        va="center",
        arrowprops={"arrowstyle": "-", "color": SETTING, "lw": 0.6},
    )
    frame(
        ax,
        f"PLAN B–B: horizontal cut at {short(cut_z)} (himitsu & ch1 flues)",
        (16.0, tot_in / 2),
        (max(2 * hw_1 + 140.0, (tot_in + 46.0) * 0.78), tot_in + 46.0),
    )


def _view(ax: Axes, solid: Solid[BizenGeometry]) -> None:
    """Isometric exterior brickwork view from front-right (+x) with doors, ports & chimney."""
    g = solid.geometry
    hidden_kinds = (bizen.OVERCOAT_KIND, bizen.SHELF_KIND, bizen.POST_KIND, bizen.FLOOR_KIND)
    opened = Solid(g, tuple(fresh(p) for p in solid.parts if p.kind not in hidden_kinds))
    scale = max(1.0, g.brick_length_total / 7.8)
    look = (0.0, g.brick_length_total * 0.45, g.chimney_top_z * 0.35)
    eye = (look[0] + 6.8 * scale, look[1] - 7.0 * scale, look[2] + 4.2 * scale)
    outside_view(ax, opened, eye, look, "VIEW: brickwork & right-side ports (before overcoat)")


def _legend(ax: Axes, kiln: BizenKiln, solid: Solid[BizenGeometry]) -> None:
    lines = [
        Line2D([], [], color=SPY, ls="--", lw=1.0, label="projected mempo ana / side spy holes"),
        Line2D([], [], color=PORT, ls="--", lw=1.0, label="ports & himichi callouts"),
        Line2D([], [], color=SETTING, ls="--", lw=0.9, label="himitsu / trough setting lines"),
        Line2D([], [], color=HIDDEN, ls="--", lw=0.9, label="hidden flue channel"),
        Line2D([], [], color=FLOW, lw=1.4, marker=">", label="cross-draft flame path"),
    ]
    legend(ax, kiln.name, solid, NAMES, lines)


def _notes(ax: Axes, kiln: BizenKiln, solid: Solid[BizenGeometry]) -> None:
    g = solid.geometry
    notes_box(ax)
    facts = (
        f"Brickwork {short(g.brick_length_total)} long × {short(g.ch1_width)} "
        f"1st-chamber inside width ({g.total_volume / FT3:.1f} cu ft interior); "
        f"{len(solid.parts)} B-rep solids covering tapered boat-nose dogi "
        f"({g.step_tiers} shelf tiers), 8-flue wall-d-h, himitsu + 5 exit flues, "
        f"flared 1st chamber + himichi + 6 mid flues, kedo + 5 exit flues, "
        f"{short(g.stack_length)} converging stack with damper, and "
        f"{short(g.top_above_ch1)} round chimney."
    )
    ax.text(0.01, 0.94, textwrap.fill(facts, 175), fontsize=7.5, color=INK, va="top")
    chosen_note(ax, kiln, 0.62, width=185, fontsize=5.0)


def draw(kiln: BizenKiln, solid: Solid[BizenGeometry]) -> Figure:
    """Architectural orthographic & isometric sheet cut directly from the B-rep solid."""
    fig = Figure(figsize=(24, 17.5), dpi=120, facecolor="white")
    grid = fig.add_gridspec(3, 2, height_ratios=[4.2, 4.2, 1.3], hspace=0.06, wspace=0.04)
    _view(fig.add_subplot(grid[0, 0]), solid)
    _side(fig.add_subplot(grid[0, 1]), solid)
    _front(fig.add_subplot(grid[1, 0]), solid)
    _plan(fig.add_subplot(grid[1, 1]), solid)
    _legend(fig.add_subplot(grid[2, 0]), kiln, solid)
    _notes(fig.add_subplot(grid[2, 1]), kiln, solid)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.97, bottom=0.02)
    return fig
