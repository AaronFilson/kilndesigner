"""Architectural cut sheet for climbing kilns, cut and projected directly from the B-rep solid."""

from __future__ import annotations

import textwrap

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle

from kilndesigner.resolved import climbing
from kilndesigner.resolved.climbing import ClimbingGeometry, ClimbingKiln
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
    climbing.HILL_KIND: "hillside & shaped earth",
    climbing.FLOOR_KIND: "chamber floors",
    climbing.FIREBOX_KIND: "D-plan firebox & retaining wall",
    climbing.PORT_KIND: "firebox & doorway lintels",
    climbing.GRATE_KIND: "fireclay grate bars",
    climbing.WALL_KIND: "walls & stepped cross-walls",
    climbing.PIER_KIND: "flame-diffusing piers",
    climbing.DOOR_KIND: "chamber doors (coursed closure)",
    climbing.ARCH_KIND: "tatami brick vaults & door rings",
    climbing.OVERCOAT_KIND: "clay-straw-earth overcoat",
    climbing.PLUG_KIND: "fireclay stoke plugs",
    climbing.SHELF_KIND: "ware shelves",
    climbing.POST_KIND: "shelf posts",
    climbing.CHIMNEY_KIND: "6-flue rear chimney webs & wall",
    climbing.CAP_KIND: "chimney cover cap slab",
    climbing.STEEL_KIND: "angle-iron buckstays & cross-ties",
}


def _longitudinal_plane(g: ClimbingGeometry) -> tuple[bd.Plane, float]:
    """Longitudinal plane off centerline slicing AIR/STOKING, flues, and vault ports."""
    if g.vapour_x_centers:
        x_port = next((x for x in g.vapour_x_centers if x > 0.0), g.vapour_x_centers[-1])
        x_target = x_port - g.vapour_diameter * 0.35
    else:
        mid_flues = g.flue_centers[1]
        x_flue = next((x for x in mid_flues if x > 0.0), mid_flues[-1])
        x_target = x_flue - g.flue_widths[1] * 0.25
    x_sec = min(g.air_width / 2 - 0.008, max(0.0, x_target))
    plane = bd.Plane(origin=(x_sec * MM, 0.0, 0.0), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    return plane, x_sec


def _side(ax: Axes, solid: Solid[ClimbingGeometry]) -> None:
    """Section A-A: firebox mouths, stepped floors, partition flues, ports & chimney."""
    g = solid.geometry
    plane, _ = _longitudinal_plane(g)
    fill(ax, cut(solid, plane))

    tot_in = inches(g.brick_length_total)
    chm_top = inches(g.chimney_top_z)
    ax.plot([-18.0, tot_in + 18.0], [-6.0, -6.0], color=INK, lw=1.0)
    ax.plot([-18.0, tot_in + 18.0], [0.0, 0.0], color=INK, lw=0.6, ls=":")

    hdim(ax, 0.0, tot_in, -18.0, f"{label(g.brick_length_total)} brick length", ref=-6.0)
    hdim(ax, 0.0, inches(g.fb_length), -10.0, f"{short(g.fb_length)} firebox", ref=0.0)
    for i in range(g.n_chambers):
        y0, y1 = inches(g.chamber_y0[i]), inches(g.chamber_y1[i])
        fl_z = inches(g.floors[i])
        hdim(ax, y0, y1, fl_z + 6.0, f"{short(g.lengths[i])} ch{i + 1}")
        y_cr = y0 + inches(g.lengths[i] * g.peak_shares[i])
        vdim(
            ax,
            fl_z,
            fl_z + inches(g.crowns[i]),
            y_cr - 1.5,
            f"{short(g.crowns[i])}",
            text_right=False,
        )

    # Vertical datums on chimney rear and front firebox
    vdim(ax, 0.0, inches(g.pit_depth), -12.0, f"{short(g.pit_depth)} pit", ref=0.0)
    vdim(ax, 0.0, inches(g.floors[0]), -24.0, f"{short(g.floors[0])} fl 1", ref=0.0)
    vdim(
        ax,
        0.0,
        inches(g.chimney_base_z),
        tot_in + 10.0,
        f"{short(g.chimney_base_z)} base",
        ref=tot_in,
    )
    vdim(ax, 0.0, chm_top, tot_in + 23.0, f"{label(g.chimney_top_z)} top", ref=tot_in)

    # Annotate vault spy/vapour holes & front firebox AIR/STOKING clearly spaced vertically
    top_pad = max(18.0, 0.13 * chm_top)
    fb_top = inches(g.fb_crown + g.fb_arch + g.overcoat)
    ax.annotate(
        "AIR / lintel /\nSTOKING",
        (0.0, inches(g.air_height + g.lintel / 2)),
        (-4.0, fb_top + top_pad * 0.95),
        fontsize=6.5,
        color=PORT,
        ha="right",
        arrowprops={"arrowstyle": "-", "color": PORT, "lw": 0.6},
    )
    ax.annotate(
        "ENCLOSED\nDOGI DOME",
        (inches(g.fb_length * 0.38), fb_top),
        (inches(g.fb_length * 0.38), fb_top + top_pad * 1.05),
        fontsize=6,
        color=INK,
        ha="center",
        arrowprops={"arrowstyle": "-", "color": INK, "lw": 0.6},
    )
    r_spy = inches(g.spy_diameter) / 2
    idx_mid = 1 if g.n_chambers >= 2 else 0
    if g.fb_side_stoke is not None:
        fsw, fsh, fsz, fsy = g.fb_side_stoke
        ax.add_patch(
            Rectangle(
                (inches(fsy - fsw / 2), inches(fsz)),
                inches(fsw),
                inches(fsh),
                fill=False,
                edgecolor=PORT,
                ls="--",
                lw=1.0,
                zorder=4,
            )
        )
        ax.annotate(
            "DOGI SIDE\nSTOKE",
            (inches(fsy), inches(fsz + fsh)),
            (inches(fsy) + 1.0, fb_top + top_pad * 0.3),
            fontsize=5.5,
            color=PORT,
            ha="center",
            arrowprops={"arrowstyle": "-", "color": PORT, "lw": 0.6},
        )
    for i, arch in enumerate(g.chamber_arches):
        y0 = g.chamber_y0[i]
        fl_z = inches(g.floors[i])
        y_spy = inches(y0 + g.lengths[i] * g.spy_shares[i])
        z_spy = fl_z + inches(g.spy_sills[i]) + r_spy
        ax.add_patch(
            Circle(
                (y_spy, z_spy),
                r_spy,
                fill=True,
                facecolor="#cbd5e1",
                edgecolor=SPY,
                ls="--",
                lw=1.1,
                zorder=4,
            )
        )
        if i == idx_mid:
            vdim(
                ax,
                fl_z,
                fl_z + inches(g.spy_sills[i]),
                y_spy + 1.5,
                f"{short(g.spy_sills[i])} spy",
                text_right=True,
            )
        roof_top = inches(g.floors[i] + g.crowns[i] + g.arch_thickness + g.overcoat)
        if i == 0:
            ax.annotate(
                "SPYHOLE\n(side wall)",
                (y_spy, z_spy + r_spy),
                (y_spy, roof_top + top_pad * 0.7),
                fontsize=6,
                color=SPY,
                ha="center",
                arrowprops={"arrowstyle": "-", "color": SPY, "lw": 0.7},
            )
        elif g.vapour_per_chamber > 0:
            u_port = g.lengths[i] * g.vapour_shares[i]
            z_port = arch.inside(u_port) + g.arch_thickness + g.overcoat
            ax.annotate(
                "VAPOR\nHOLES" if i == 1 else f"VAPOR\nCH{i + 1}",
                (inches(y0 + u_port), inches(z_port)),
                (inches(y0 + u_port), roof_top + top_pad * 0.7),
                fontsize=6,
                color=PORT,
                ha="center",
                arrowprops={"arrowstyle": "-", "color": PORT, "lw": 0.6},
            )

    arrow(ax, (inches(g.fb_front_wall) - 6.0, 9.0), (inches(g.fb_front_wall) + 12.0, 12.0))
    arrow(
        ax,
        (inches(g.partition_y0[0]) - 6.0, inches(g.floors[0]) + 5.0),
        (inches(g.chamber_y0[0]) + 8.0, inches(g.floors[0]) + 5.0),
    )
    arrow(
        ax,
        (inches(g.chimney_y0 + g.chimney_flue_depth / 2), inches(g.chimney_base_z) + 12.0),
        (inches(g.chimney_y0 + g.chimney_flue_depth / 2), chm_top - 4.0),
    )

    frame(
        ax,
        "SECTION A–A: longitudinal elevation & ports",
        (tot_in / 2 + 2.0, chm_top / 2 + 4.0),
        (tot_in + 92.0, chm_top + 78.0),
    )


def section_across(ax: Axes, solid: Solid[ClimbingGeometry]) -> None:
    """Section C-C across chamber 2 through stoke port, doorway cone spy plugs & ware shelves."""
    g = solid.geometry
    idx = 1 if g.n_chambers >= 2 else 0
    y_cut = g.chamber_y0[idx] + g.door_offset + g.door_width / 2
    fill(ax, cut(solid, across(y_cut)))
    half = inches(g.width) / 2
    outer = inches(g.outer_width) / 2
    tot_w = inches(g.overall_width) / 2
    fl_z = inches(g.floors[idx])
    cr_z = fl_z + inches(g.crowns[idx])
    top_z = cr_z + inches(g.arch_thickness + g.overcoat)

    hdim(ax, -half, half, fl_z + inches(g.springings[idx]) - 6.0, f"{label(g.width)} inside")
    hdim(ax, -outer, outer, -14.0, f"{label(g.outer_width)} brick outer", ref=-6.0)
    hdim(ax, -tot_w, tot_w, -26.0, f"{label(g.overall_width)} over overcoat", ref=-6.0)
    vdim(ax, fl_z, cr_z, tot_w + 10.0, f"{short(g.crowns[idx])} crown", ref=tot_w)

    # Dashed circles for the radial roof vapour holes behind this plane on back flank
    if g.vapour_per_chamber > 0:
        for cx in g.vapour_x_centers:
            ax.add_patch(
                Circle(
                    (inches(cx), fl_z + inches(g.crowns[idx] * 0.88)),
                    inches(g.vapour_diameter) / 2,
                    fill=False,
                    edgecolor=PORT,
                    ls="--",
                    lw=0.9,
                )
            )
        ax.text(
            0.0,
            top_z + 4.0,
            f"{g.vapour_per_chamber} radial ø{short(g.vapour_diameter)} vapour holes (beyond)",
            fontsize=6.5,
            color=PORT,
            ha="center",
        )
    # Dashed side-wall upper spyhole(s) beyond this doorway plane
    d_spy = inches(g.spy_diameter)
    z_spy_sill = fl_z + inches(g.spy_sills[idx])
    for sp_sign in g.spy_signs:
        x_s = sp_sign * half if sp_sign > 0 else -tot_w
        ax.add_patch(
            Rectangle(
                (x_s, z_spy_sill),
                tot_w - half,
                d_spy,
                fill=False,
                edgecolor=SPY,
                ls="--",
                lw=1.0,
            )
        )
    spy_up = short(g.spy_sills[idx])
    door_desc = "door" if g.door_head == "lintel" else "arched door"
    door_callout = (
        f"{door_desc} + stoke plug &\nupper spy ({spy_up} up)"
        if g.stoke_host == "door"
        else f"{door_desc} &\nupper spy ({spy_up} up)"
    )
    if -1.0 in g.door_signs:
        ax.text(
            -tot_w - 8.0,
            fl_z + inches(g.door_height) / 2,
            f"left {door_callout}" if g.door_side == "both" else door_callout,
            fontsize=6.5,
            color=PORT,
            ha="right",
            va="center",
        )
    elif g.stoke_host == "wall":
        ax.text(
            -tot_w - 8.0,
            fl_z + inches(g.side_stoke_height),
            f"aizashiguchi\n({short(g.side_stoke_height)} up) & plug",
            fontsize=6.5,
            color=PORT,
            ha="right",
            va="center",
        )
    if 1.0 in g.door_signs:
        ax.text(
            tot_w + 15.0,
            fl_z + inches(g.door_height) / 2,
            f"right {door_callout}" if g.door_side == "both" else door_callout,
            fontsize=6.5,
            color=PORT,
            ha="left",
            va="center",
        )
    elif g.stoke_host == "wall":
        ax.text(
            tot_w + 15.0,
            fl_z + inches(g.side_stoke_height),
            f"aizashiguchi\n({short(g.side_stoke_height)} up) & plug",
            fontsize=6.5,
            color=PORT,
            ha="left",
            va="center",
        )
    frame(
        ax,
        f"SECTION C–C: across chamber {idx + 1} through doorway",
        (0.0, top_z / 2 - 4.0),
        (2 * tot_w + 100.0, top_z + 52.0),
    )


def plan_cut(ax: Axes, solid: Solid[ClimbingGeometry]) -> None:
    """Plan B-B cut horizontally across chamber 2 (shelves, doors, stoke, flues)."""
    g = solid.geometry
    idx = 1 if g.n_chambers >= 2 else 0
    cut_z = g.floors[idx] + g.flue_height / 2
    fill(ax, cut(solid, bd.Plane.XY.offset(cut_z * MM)))
    half = inches(g.width) / 2
    tot_w = inches(g.overall_width) / 2
    tot_in = inches(g.brick_length_total)
    hdim(ax, -half, half, tot_in + 10.0, f"{label(g.width)} inside")
    vdim(ax, 0.0, tot_in, -tot_w - 14.0, f"{label(g.brick_length_total)} brick length", ref=-tot_w)

    # Dashed vault vapour circles & upper side-wall spyholes across each chamber
    r_vap = inches(g.vapour_diameter) / 2
    d_spy = inches(g.spy_diameter)
    for c_i in range(g.n_chambers):
        if g.vapour_per_chamber > 0:
            y_p = inches(g.chamber_y0[c_i] + g.lengths[c_i] * g.vapour_shares[c_i])
            for cx in g.vapour_x_centers:
                ax.add_patch(
                    Circle((inches(cx), y_p), r_vap, fill=False, edgecolor=PORT, ls="--", lw=0.8)
                )
        y_spy = inches(g.chamber_y0[c_i] + g.lengths[c_i] * g.spy_shares[c_i])
        for sp_sign in g.spy_signs:
            x_s = sp_sign * half if sp_sign > 0 else -tot_w
            ax.add_patch(
                Rectangle(
                    (x_s, y_spy - d_spy / 2),
                    tot_w - half,
                    d_spy,
                    fill=False,
                    edgecolor=SPY,
                    ls="--",
                    lw=0.9,
                )
            )
    ax.text(
        0.0,
        -10.0,
        f"FRONT: D-plan firebox, grate, {g.flue_counts[0]} flues & pointed diffuser piers",
        fontsize=6.5,
        color=INK,
        ha="center",
    )
    spy_mid = short(g.spy_sills[idx])
    door_noun = "doors" if g.door_head == "lintel" else "arched doors"
    door_label = (
        f"{g.n_chambers} {door_noun}, stoke\nplugs & {spy_mid} spys"
        if g.stoke_host == "door"
        else f"{g.n_chambers} {door_noun} &\nupper spys ({spy_mid} in)"
    )
    stoke_label = "side stoke\nholes & plugs"
    y_ch1_door = inches(g.chamber_y0[0] + g.door_offset + g.door_width / 2)
    y_ch2_door = inches(g.chamber_y0[idx] + g.door_offset + g.door_width / 2)
    y_ch2_stoke = inches(g.chamber_y0[idx] + g.side_stoke_offset)
    if g.door_side == "both":
        ax.text(
            -tot_w - 22.0,
            y_ch1_door - 6.0,
            f"left: {g.n_chambers} doors, stoke\nplugs & {spy_mid} spys",
            fontsize=6.5,
            color=PORT,
            ha="right",
            va="center",
        )
        ax.text(
            tot_w + 9.0,
            y_ch2_door,
            f"right: {g.n_chambers} doors, stoke\nplugs & {spy_mid} spys",
            fontsize=6.5,
            color=PORT,
            ha="left",
            va="center",
        )
    elif g.door_side == "left":
        ax.text(
            -tot_w - 22.0,
            y_ch1_door - 6.0,
            f"left: {door_label}",
            fontsize=6.5,
            color=PORT,
            ha="right",
            va="center",
        )
        if g.stoke_host == "wall":
            ax.text(
                tot_w + 9.0,
                y_ch2_stoke,
                f"right: {stoke_label}",
                fontsize=6.5,
                color=PORT,
                ha="left",
                va="center",
            )
    else:
        ax.text(
            tot_w + 9.0,
            y_ch2_door,
            f"right: {door_label}",
            fontsize=6.5,
            color=PORT,
            ha="left",
            va="center",
        )
        if g.stoke_host == "wall":
            ax.text(
                -tot_w - 22.0,
                inches(g.chamber_y0[0] + g.side_stoke_offset) - 6.0,
                f"left: {stoke_label}",
                fontsize=6.5,
                color=PORT,
                ha="right",
                va="center",
            )
    frame(
        ax,
        f"PLAN B–B: horizontal cut at {short(cut_z)} above ash pit",
        (0.0, tot_in / 2),
        (max(2 * tot_w + 122.0, (tot_in + 46.0) * 0.78), tot_in + 46.0),
    )


def _view(ax: Axes, solid: Solid[ClimbingGeometry]) -> None:
    """Isometric exterior brickwork view from firebox front showing doors, bricks & roof ports."""
    g = solid.geometry
    hidden_kinds = (
        climbing.OVERCOAT_KIND,
        climbing.SHELF_KIND,
        climbing.POST_KIND,
        climbing.FLOOR_KIND,
        climbing.PIER_KIND,
    )
    opened = Solid(g, tuple(fresh(p) for p in solid.parts if p.kind not in hidden_kinds))
    scale = max(1.0, g.brick_length_total / 5.9182)
    look = (0.0, g.brick_length_total * 0.48, g.chimney_top_z * 0.45)
    dx = (6.5 if g.door_side == "right" else -6.5) * scale
    eye = (look[0] + dx, look[1] - 6.8 * scale, look[2] + 4.4 * scale)
    side_note = "doors both sides" if g.door_side == "both" else f"front-{g.door_side}"
    outside_view(
        ax,
        opened,
        eye,
        look,
        f"VIEW: brickwork & ports ({side_note}, before overcoat)",
    )


def _legend(ax: Axes, kiln: ClimbingKiln, solid: Solid[ClimbingGeometry]) -> None:
    lines = [
        Line2D(
            [],
            [],
            color=SPY,
            ls="--",
            lw=1.1,
            label="upper side-wall spy holes (beyond cut)",
        ),
        Line2D(
            [],
            [],
            color=PORT,
            ls="--",
            lw=1.0,
            label="off-plane stoke / vapour ports (beyond cut)",
        ),
        Line2D([], [], color=SETTING, ls="--", lw=0.9, label="setting outline"),
        Line2D([], [], color=HIDDEN, ls="--", lw=0.9, label="hidden flue / channel"),
        Line2D([], [], color=FLOW, lw=1.4, marker=">", label="flame & draft path"),
    ]
    legend(ax, kiln.name, solid, NAMES, lines)


def _notes(ax: Axes, kiln: ClimbingKiln, solid: Solid[ClimbingGeometry]) -> None:
    g = solid.geometry
    notes_box(ax)
    door_desc = "lintel doors" if g.door_head == "lintel" else "arched doors"
    vap_phrase = f", {g.vapour_port_count} vault vapour holes" if g.vapour_port_count > 0 else ""
    fb_ss_phrase = ", 2 dogi side stoke holes" if g.fb_side_stoke is not None else ""
    facts = (
        f"Brickwork {short(g.brick_length_total)} long × {short(g.width)} inside width across "
        f"{g.n_chambers} stepped chambers ({g.total_chamber_volume / FT3:.1f} cu ft total); "
        f"{len(solid.parts)} B-rep solids including AIR + STOKING mouths{fb_ss_phrase}, "
        f"{2 * g.grate_bars_each_side} grate bars, "
        f"{g.diffuser_piers} pointed flame piers, {sum(g.flue_counts)} flues, "
        f"{g.door_count} {door_desc}, {g.spy_port_count} upper side-wall spy holes, "
        f"{g.stoke_port_count} stoke plugs{vap_phrase}, and "
        f"{g.chimney_flues}-flue channel chimney."
    )
    ax.text(0.01, 0.94, textwrap.fill(facts, 175), fontsize=7.5, color=INK, va="top")
    chosen_note(ax, kiln, 0.62, width=185, fontsize=5.0)


def draw(kiln: ClimbingKiln, solid: Solid[ClimbingGeometry]) -> Figure:
    """Architectural orthographic & isometric sheet cut directly from the B-rep solid."""
    fig = Figure(figsize=(24, 17.5), dpi=120, facecolor="white")
    grid = fig.add_gridspec(3, 2, height_ratios=[4.2, 4.2, 1.3], hspace=0.06, wspace=0.04)
    _view(fig.add_subplot(grid[0, 0]), solid)
    _side(fig.add_subplot(grid[0, 1]), solid)
    section_across(fig.add_subplot(grid[1, 0]), solid)
    plan_cut(fig.add_subplot(grid[1, 1]), solid)
    _legend(fig.add_subplot(grid[2, 0]), kiln, solid)
    _notes(fig.add_subplot(grid[2, 1]), kiln, solid)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.97, bottom=0.02)
    return fig
