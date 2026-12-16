"""An updraft car kiln's sheet: a front elevation, a front section, a side section, a plan and
a view, with a legend.

The one picture of the Olsen 50 is a photograph of its open front (Fig. 6-61), so the first view
is that face: cut through the front wall, the door's outline dashed over it. As for every kiln
here the sections are cut from the solid by the CAD kernel, and only the dimension lines and
their labels are worked from the geometry; a test holds them to the solid. What a section's
plane misses but a builder needs (the burner ports, the exit flues, the setting's outline, the
chamber behind the front wall) is drawn dashed, and the legend says which is which.
"""

from __future__ import annotations

import textwrap

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Rectangle

from kilndesigner.resolved.drawing import (
    DIM,
    DOOR,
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
from kilndesigner.resolved.solid import MM, Curve, Solid, fresh
from kilndesigner.resolved.updraft_car import CarGeometry, CarSolid, UpdraftCarKiln
from kilndesigner.resolved.updraft_drawing import FT3, VIEW, levels, middle

ARC_STEPS = 24
NAMES = {
    "floor": "floor: the car's deck and the hearths",
    "floor-backup": "floor's backup",
    "wall": "walls' hot face",
    "wall-backup": "walls' backup",
    "front": "front wall",
    "face-arch": "door arch",
    "skewback": "skewbacks",
    "arch": "arch",
    "arch-backup": "arch's backup",
    "extension": "door's extension",
    "door": "door",
    "damper": "damper",
    "steel": "frame",
    "burner": "burners",
    "manifold": "manifolds",
}


def _under(ax: Axes, curve: Curve, half: float, colour: str) -> None:
    """An arch's inside and the walls under it, dashed: a space beyond the view's plane."""
    xs = [-half + 2 * half * i / ARC_STEPS for i in range(ARC_STEPS + 1)]
    ax.plot(
        [inches(-half), *(inches(x) for x in xs), inches(half)],
        [0.0, *(inches(curve.inside(x)) for x in xs), 0.0],
        color=colour,
        lw=0.8,
        ls="--",
    )


def _elevation(ax: Axes, solid: CarSolid) -> None:
    """Olsen's Fig. 6-61: the open front, cut through the front wall, looking in. The door and
    its extension are dashed over it, and the wider chamber behind."""
    g = solid.geometry
    fill(ax, cut(solid, across(g.face / 2)))
    out, opening = inches(g.outside_width) / 2, inches(g.half_opening)
    low, spring = inches(g.bottom), inches(g.opening_height)
    crown, top = inches(g.opening_height + g.opening_rise), inches(g.front_top)
    _under(ax, g.curve, g.half, HIDDEN)
    hinge = out - inches(g.extension)
    ax.add_patch(
        Rectangle(
            (-out, -inches(g.below)),
            hinge + out,
            top + inches(g.below),
            fill=False,
            edgecolor=DOOR,
            ls="--",
            lw=1.2,
        )
    )
    ax.add_patch(
        Rectangle((hinge, low), out - hinge, top - low, fill=False, edgecolor=DOOR, ls=":", lw=1.2)
    )
    base = inches(g.ground)
    ax.plot([-out - 26.0, out + 26.0], [base, base], color=INK, lw=1.2)
    hdim(ax, -opening, opening, spring * 0.35, f"{label(g.opening)} opening and car")
    hdim(ax, -out, out, base - 6.0, f"{label(g.outside_width)} outside", ref=low)
    vdim(ax, 0.0, spring, -out - 4.0, f"{label(g.opening_height)} to the door arch", ref=-opening)
    vdim(ax, spring, crown, -out - 4.0, f"{short(g.opening_rise)} rise", ref=0.0)
    vdim(ax, crown, top, -out - 4.0, f"{short(g.ring)} ring", ref=0.0)
    vdim(ax, low, top, -out - 22.0, label(g.front_top - g.bottom), ref=-out)
    ax.text(
        0.0,
        top + 9.0,
        f"front wall {short(g.reveal)} thick, its jambs' courses turned one by one;\n"
        f"it and the door stop at the door arch's top, {short(g.front_top)} up;\n"
        f"the chamber behind is dashed, {short(g.half - g.half_opening)} wider each side "
        "and higher",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    ax.text(
        hinge + 0.5,
        top + 1.0,
        f"extension\n{short(g.extension)}",
        fontsize=6,
        color=DOOR,
        ha="left",
        va="bottom",
    )
    ax.text(
        -out + 1.0,
        top + 1.0,
        f"door {short(g.door)} thick, flush at the left,\nclosing inside the extension",
        fontsize=6,
        color=DOOR,
        ha="left",
        va="bottom",
    )
    ax.text(0.0, low / 2, "car's deck", fontsize=6, color=INK, ha="center", va="center")
    frame(
        ax,
        "FRONT ELEVATION D–D: through the front wall, door dashed",
        (-4.0, middle(g)),
        VIEW,
    )


def _front(ax: Axes, solid: CarSolid) -> None:
    """Across the chamber's middle, looking to the back."""
    g = solid.geometry
    fill(ax, cut(solid, across(g.depth / 2 + 0.003)))
    half, out = inches(g.half), inches(g.outside_width) / 2
    low, high, top = inches(g.bottom), inches(g.height), inches(g.top)
    crown = inches(g.height + g.rise)
    levels(ax, g, -out)
    base = inches(g.ground)
    ax.plot([-out - 26.0, out + 26.0], [base, base], color=INK, lw=1.2)
    hdim(ax, -half, half, high * 0.82, f"{label(g.width)} inside")
    hdim(ax, -out, out, base - 6.0, f"{label(g.outside_width)} outside", ref=low)
    ax.text(
        out + 1.0,
        high * 0.6,
        f"walls: {short(g.wall)} hot face,\n{short(g.backup)} backup",
        color=DIM,
        fontsize=6,
        va="center",
    )
    # The setting on the car, and the car's deck between the hearths
    stack, tall = inches(g.setting_width) / 2, inches(g.setting_height)
    ax.add_patch(
        Rectangle((-stack, 0.0), 2 * stack, tall, fill=False, edgecolor=SETTING, ls="--", lw=0.8)
    )
    hdim(ax, -stack, stack, tall * 0.5, f"{label(g.setting_width)} setting, on the car")
    ax.text(0.0, low / 2, "car's deck", fontsize=6, color=INK, ha="center", va="center")
    # The burners fire up the channels beside the setting; the flues are off this plane
    port = inches(g.port_x)
    for side in (-1, 1):
        arrow(ax, (side * port, 1.0), (side * port, tall * 0.35))
    ax.text(
        out + 5.0,
        low + 1.0,
        f"burner ports ⌀{short(g.port_diameter)},\n{g.per_side} a side, "
        f"{short(g.port_pitch)} apart,\nin {short(g.ledge)} hearths",
        color=PORT,
        fontsize=6,
        va="center",
    )
    ax.text(
        out + 5.0,
        low - 9.0,
        f"a burner under each port,\nits tip {short(g.tip_below)} below;\n"
        f"a {short(g.manifold)} manifold\nunder each row",
        color=INK,
        fontsize=6,
        va="center",
    )
    flue = inches(g.flue_width) / 2
    ax.add_patch(
        Rectangle(
            (-flue, crown), 2 * flue, top - crown, fill=False, edgecolor=HIDDEN, ls="--", lw=0.9
        )
    )
    arrow(ax, (0.0, crown - 6.0), (0.0, top + 7.0))
    ax.text(
        -out - 1.0,
        top + 4.0,
        f"arch {short(g.arch)} thick under {short(g.arch_backup)} of backup,\n"
        f"{short(g.rise)} rise, on skewbacks; its feet rest\n{short(g.lip)} on the walls",
        fontsize=6,
        color=INK,
        ha="right",
        va="bottom",
    )
    ax.text(
        out + 1.0,
        top + 4.0,
        f"{g.flues} exit flues {short(g.flue_width)} × {short(g.flue_length)}\nin the "
        "key-brick row;\ndamper drawn open",
        fontsize=6,
        color=INK,
        ha="right",
        va="bottom",
    )
    frame(ax, "FRONT SECTION A–A: across the chamber's middle", (2.0, middle(g)), VIEW)


def _side(ax: Axes, solid: CarSolid) -> None:
    """Front to back on the centre line, the door to the left."""
    g = solid.geometry
    fill(ax, cut(solid, bd.Plane.YZ.offset(0.003 * MM)))
    front, face, far, back = inches(g.front), inches(g.face), inches(g.depth), inches(g.back)
    low, high, top = inches(g.bottom), inches(g.height), inches(g.top)
    base = inches(g.ground)
    ax.plot([front - 26.0, back + 8.0], [base, base], color=INK, lw=1.2)
    levels(ax, g, front)
    hdim(ax, 0.0, far, high * 0.82, f"{label(g.depth)} chamber")
    hdim(ax, front, back, base - 9.0, label(g.back - g.front), ref=low)
    for x0, x1, text in (
        (front, face, f"door\n{short(g.door)}"),
        (face, 0.0, f"front wall\n{short(g.reveal)}"),
        (far, back, f"wall\n{short(g.wall_thickness)}"),
    ):
        ax.text((x0 + x1) / 2, base - 1.5, text, fontsize=5.5, color=DIM, ha="center", va="top")
        ax.plot([x0, x0], [base - 1.2, low], color=DIM, lw=0.4)
        ax.plot([x1, x1], [base - 1.2, low], color=DIM, lw=0.4)
    # The setting, and the door opening's height through the front wall
    stack, tall = inches(g.setting_depth) / 2, inches(g.setting_height)
    mid = far / 2
    ax.add_patch(
        Rectangle(
            (mid - stack, 0.0), 2 * stack, tall, fill=False, edgecolor=SETTING, ls="--", lw=0.8
        )
    )
    hdim(ax, mid - stack, mid + stack, tall * 0.5, f"{label(g.setting_depth)} setting")
    # The ports stand in the hearths, off this plane: each a dashed bore with its flame
    bore = inches(g.port_diameter)
    for y in g.port_rows:
        ax.add_patch(
            Rectangle(
                (inches(y) - bore / 2, low), bore, -low, fill=False, edgecolor=PORT, ls="--", lw=0.8
            )
        )
        arrow(ax, (inches(y), 1.0), (inches(y), tall * 0.18))
    for y in g.flue_rows:
        arrow(ax, (inches(y), top - 4.0), (inches(y), top + 7.0))
    ax.text(
        mid,
        top + 8.0,
        f"{g.flues} exit flues through the crown, {short(g.flue_length)} long;\n"
        f"the damper lies beside them, drawn open",
        fontsize=6,
        color=INK,
        ha="center",
        va="bottom",
    )
    frame(
        ax,
        "SIDE SECTION B–B: on the centre line, door to the left",
        ((front + back) / 2 - 2.0, middle(g)),
        VIEW,
    )


def _plan(ax: Axes, solid: CarSolid) -> None:
    g = solid.geometry
    level = g.setting_height / 2
    fill(ax, cut(solid, bd.Plane.XY.offset(level * MM)))
    half, out = inches(g.half), inches(g.outside_width) / 2
    front, face, far, back = inches(g.front), inches(g.face), inches(g.depth), inches(g.back)
    opening = inches(g.half_opening)
    sw, sd = inches(g.setting_width), inches(g.setting_depth)
    mid = far / 2
    ax.add_patch(
        Rectangle((-sw / 2, mid - sd / 2), sw, sd, fill=False, edgecolor=SETTING, ls="--", lw=0.8)
    )
    ax.text(0, mid + sd / 4, "setting", fontsize=6, color=SETTING, ha="center", va="center")
    # The car's deck runs from the face to the back wall, between the hearths
    for x in (-opening, opening):
        ax.plot([x, x], [face, far], color=HIDDEN, lw=0.7, ls="--")
    ax.text(0, 4.0, "car's deck", fontsize=6, color=HIDDEN, ha="center", va="center")
    for side in (-1, 1):
        for y in g.port_rows:
            ax.add_patch(
                Circle(
                    (side * inches(g.port_x), inches(y)),
                    inches(g.port_diameter) / 2,
                    fill=False,
                    edgecolor=PORT,
                    ls="--",
                    lw=0.9,
                )
            )
    fw, fl = inches(g.flue_width), inches(g.flue_length)
    for y in g.flue_rows:
        ax.add_patch(
            Rectangle(
                (-fw / 2, inches(y) - fl / 2), fw, fl, fill=False, edgecolor=HIDDEN, ls="--", lw=0.9
            )
        )
    hdim(ax, -half, half, mid - sd / 4, f"{label(g.width)} inside")
    hdim(ax, -out, out, front - 6.0, f"{label(g.outside_width)} outside", ref=front)
    vdim(ax, front, back, -out - 4.0, label(g.back - g.front), ref=-out)
    vdim(ax, 0.0, far, out + 6.0, f"{label(g.depth)} chamber", ref=out)
    ax.text(0, front - 2.0, "FRONT (door)", fontsize=6, color=INK, ha="center", va="center")
    frame(
        ax,
        f"PLAN: section C–C, {short(level)} above the floor",
        (0.0, (front + back) / 2),
        VIEW,
    )


def _view(ax: Axes, solid: CarSolid) -> None:
    """The kiln from the front right with its door off, as the photograph shows it: to look
    at, not to measure."""
    g = solid.geometry
    opened = Solid(g, tuple(fresh(p) for p in solid.parts if p.kind != "door"))
    look = (0.0, g.depth / 2, g.height / 2)
    eye = (look[0] + 2.6, look[1] - 5.5, look[2] + 1.6)
    outside_view(ax, opened, eye, look, "VIEW from the front right, door off")


def _legend(ax: Axes, kiln: UpdraftCarKiln, solid: CarSolid) -> None:
    lines = [
        Line2D([], [], color=PORT, ls="--", lw=1.0, label="burner port off the section's plane"),
        Line2D([], [], color=DOOR, ls="--", lw=1.2, label="the door, in front of the elevation"),
        Line2D([], [], color=DOOR, ls=":", lw=1.2, label="the door's extension"),
        Line2D([], [], color=SETTING, ls="--", lw=0.9, label="the setting (stacking space)"),
        Line2D([], [], color=HIDDEN, ls="--", lw=0.9, label="hidden: chamber, car or flue"),
        Line2D([], [], color=FLOW, lw=1.4, marker=">", label="flame and gas path (schematic)"),
    ]
    legend(ax, kiln.name, solid, NAMES, lines)


def _notes(ax: Axes, kiln: UpdraftCarKiln, g: CarGeometry) -> None:
    notes_box(ax)
    facts = (
        f"Chamber {short(g.width)} wide, {short(g.depth)} deep behind a {short(g.reveal)} "
        f"front wall, {short(g.height)} to the springing: {g.chamber_volume / FT3:.1f} cu ft, "
        f"{g.setting_volume / FT3:.1f} of it setting on a {short(g.opening)} car.  "
        f"{2 * g.per_side} burner ports ⌀{short(g.port_diameter)} through the hearths; "
        f"{g.flues} exit flues, {g.flue_area / 0.0254**2:.0f} sq in, under a damper on the crown."
    )
    ax.text(0.01, 0.95, textwrap.fill(facts, 150), fontsize=7.5, color=INK, va="top")
    ax.text(
        0.01,
        0.77,
        textwrap.fill(
            "The sections and the plan are cut from the solid model; the view is the same "
            "solid seen from outside. The gas path's flows and pressures are in the report. "
            "The frame is Olsen's layout and least sizes (Fig. 6-69, p.174), not sized for "
            "this kiln's loads; each burner is drawn as a plain cylinder. Not in the solid: "
            "the door's own frame, hinges and locks, the car's frame, wheels and track and the "
            "gap round its deck, the floor joists, the hood over the kiln and the platform the "
            "damper slides on. Walls, front, door, arch and arch backup are laid course by course.",
            150,
        ),
        fontsize=7,
        color=INK,
        va="top",
    )
    chosen_note(ax, kiln, 0.4)


def draw(kiln: UpdraftCarKiln, solid: CarSolid) -> Figure:
    """The kiln's sheet: an elevation, two sections, a plan and a view over a legend and the
    notes."""
    fig = Figure(figsize=(28, 9.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(
        2, 5, height_ratios=[4.2, 1], width_ratios=[1, 1, 1, 1, 0.62], hspace=0.05, wspace=0.02
    )
    _elevation(fig.add_subplot(grid[0, 0]), solid)
    _front(fig.add_subplot(grid[0, 1]), solid)
    _side(fig.add_subplot(grid[0, 2]), solid)
    _plan(fig.add_subplot(grid[0, 3]), solid)
    _view(fig.add_subplot(grid[0, 4]), solid)
    _legend(fig.add_subplot(grid[1, 0:2]), kiln, solid)
    _notes(fig.add_subplot(grid[1, 2:]), kiln, solid.geometry)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.03)
    return fig
