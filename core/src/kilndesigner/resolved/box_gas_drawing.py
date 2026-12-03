"""A box gas kiln's sheet: a front section, a side section and a plan, cut from its solid.

As for every kiln here, the views are cut from the solid by the CAD kernel, and only the
dimension lines and their labels are worked from the geometry; a test holds them to the solid.
What a section's plane misses but a builder needs (the burner ports in the side walls, the
setting's outline) is drawn dashed, and said to be so.
"""

from __future__ import annotations

import textwrap

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry, BoxSolid
from kilndesigner.resolved.drawing import DIM, INK, cut, fill, frame, hdim, inches, label, vdim
from kilndesigner.resolved.solid import MM
from kilndesigner.working import length_text

VIEW = (84.0, 96.0)  # in: every view's window
PORT = "#b91c1c"
SETTING = "#15803d"
FLOW = "#ea580c"
FT3 = 0.3048**3


def _short(metres: float) -> str:
    return length_text(metres * MM, us=True)


def _levels(ax: Axes, g: BoxGeometry, left: float) -> None:
    """The heights both sections share, down the left of the view."""
    out = left - 3.0
    vdim(ax, inches(g.bottom), -inches(g.slab + g.flue_height), out, label(g.base), ref=left)
    vdim(ax, -inches(g.slab), 0.0, out, f"{label(g.slab)} slab", ref=left)
    vdim(ax, 0.0, inches(g.height), out, f"{label(g.height)} to the arch line", ref=left)
    vdim(ax, inches(g.height), inches(g.crown), out, label(g.rise + g.arch), ref=left)
    vdim(ax, inches(g.bottom), inches(g.crown), out - 9.0, label(g.crown - g.bottom), ref=out)


def _ports(ax: Axes, g: BoxGeometry, wall: str, x0: float, width: float) -> None:
    """A wall's burner ports, dashed: they lie off the section's plane."""
    for port in (p for p in g.ports if p.wall == wall):
        ax.add_patch(
            Rectangle(
                (x0, inches(port.z - g.port_height / 2)),
                width,
                inches(g.port_height),
                fill=False,
                edgecolor=PORT,
                ls="--",
                lw=0.9,
            )
        )


def _front(ax: Axes, solid: BoxSolid) -> None:
    g = solid.geometry
    fill(ax, cut(solid, bd.Plane.XZ))
    half, out = inches(g.width) / 2, inches(g.outside_width) / 2
    wall = inches(g.wall)
    _levels(ax, g, -out)
    hdim(ax, -half, half, inches(g.height) * 0.62, f"{label(g.width)} inside")
    hdim(ax, half, out, inches(g.height) * 0.62, "")
    ax.text(out + 1.0, inches(g.height) * 0.62, f"{label(g.wall)} wall", color=DIM, fontsize=7)
    hdim(ax, -out, out, inches(g.bottom) - 7.0, f"{label(g.outside_width)} outside", ref=0.0)
    _ports(ax, g, "left", -out, wall)
    _ports(ax, g, "right", half, wall)
    for port in g.ports:
        side = -1 if port.wall == "left" else 1
        where = "near the front" if port.wall == "left" else "near the back"
        ax.text(
            side * (half - 0.8),
            inches(port.z),
            f"burner port\n{_short(port.z)} up,\n{where}",
            color=PORT,
            fontsize=6,
            ha="left" if side < 0 else "right",
            va="center",
        )
    stack = inches(g.setting_width) / 2
    for x in (-stack, stack):
        ax.plot([x, x], [0.0, inches(g.height)], color=SETTING, lw=0.7, ls="--")
    hdim(ax, -stack, stack, inches(g.height) * 0.3, f"{label(g.setting_width)} setting")
    ax.text(
        0,
        inches(g.bottom) - 2.0,
        f"{g.flues} exit flues {_short(g.flue_height)} × {_short(g.flue_width)} under the slab",
        fontsize=6,
        color=INK,
        ha="center",
        va="center",
    )
    frame(ax, "FRONT SECTION A–A: across the middle", (-2.0, inches(g.crown + g.bottom) / 2), VIEW)


def _side(ax: Axes, solid: BoxSolid) -> None:
    g = solid.geometry
    fill(ax, cut(solid, bd.Plane.YZ))
    front, back = inches(g.front), inches(g.back)
    near, far = -inches(g.depth) / 2, inches(g.depth) / 2
    _levels(ax, g, front)
    high = inches(g.height) * 0.62
    hdim(ax, near, far, high, f"{label(g.depth)} inside")
    hdim(ax, front, far, inches(g.crown) + 3.0, f"{label(g.door + g.depth)}", ref=inches(g.crown))
    hdim(ax, front, back, inches(g.bottom) - 5.0, f"{label(g.outside_depth)} outside", ref=0.0)
    ax.text(front, inches(g.crown) + 8.0, f"DOOR, {label(g.door)}", fontsize=6, color=INK)
    hdim(ax, near, near + inches(g.gap), 2.0, _short(g.gap))
    hdim(ax, far - inches(g.gap), far, 2.0, _short(g.gap))
    for i, z in enumerate(g.spy_heights):
        text = f"{_short(z)} up"
        if i == 0:
            text = f"spy hole ⌀{_short(g.spy_diameter)}, " + text
        ax.text(near + 1.5, inches(z), text, fontsize=6, color=DIM, va="center")
    # The right wall's ports, beyond the section's plane
    for port in (p for p in g.ports if p.wall == "right"):
        ax.add_patch(
            Rectangle(
                (inches(port.y - g.port_width / 2), inches(port.z - g.port_height / 2)),
                inches(g.port_width),
                inches(g.port_height),
                fill=False,
                edgecolor=PORT,
                ls="--",
                lw=0.9,
            )
        )
    stack = inches(g.setting_depth) / 2
    for y in (-stack, stack):
        ax.plot([y, y], [0.0, inches(g.height)], color=SETTING, lw=0.7, ls="--")
    hdim(ax, -stack, stack, inches(g.height) * 0.3, f"{label(g.setting_depth)} setting")
    frame(
        ax,
        "SIDE SECTION B–B: front to back, through the middle flue",
        ((front + back) / 2 - 4.0, inches(g.crown + g.bottom) / 2),
        VIEW,
    )


def _arrow(ax: Axes, start: tuple[float, float], end: tuple[float, float]) -> None:
    ax.annotate(
        "", end, start, arrowprops={"arrowstyle": "-|>", "color": FLOW, "lw": 1.3, "alpha": 0.9}
    )


def _flow_front(ax: Axes, g: BoxGeometry) -> None:
    """The burners' jets across the end spaces, as the front section sees them."""
    half = inches(g.width) / 2
    for port in g.ports:
        side = -1 if port.wall == "left" else 1
        z = inches(port.z)
        _arrow(ax, (side * (half + 1.0), z), (side * (half - 9.0), z))


def _flow_side(ax: Axes, kiln: BoxGasKiln, g: BoxGeometry) -> None:
    """The gas's way out, drawn over the side section: down both ends of the setting, past the
    slab's edges, along the channels to the back, and up the riser. The riser and chimney are
    not in the solid: they are drawn dashed, by the design's sizes."""
    near, far = -inches(g.depth) / 2, inches(g.depth) / 2
    back = inches(g.back)
    gap = inches(g.gap)
    channel = -inches(g.slab + g.flue_height / 2)
    deep = inches(kiln.flue.chimney_depth.metres())
    top = inches(g.crown) + 12.0
    foot = -inches(g.slab + g.flue_height)
    ax.add_patch(
        Rectangle((back, foot), deep, top - foot, fill=False, edgecolor=FLOW, ls="--", lw=0.9)
    )
    ax.text(
        back + deep + 1.0,
        top - 3.0,
        f"riser and chimney\n{_short(kiln.flue.chimney_width.metres())} × "
        f"{_short(kiln.flue.chimney_depth.metres())},\nto "
        f"{_short(kiln.flue.chimney_height.metres())} above\nthe floor (not in\nthe solid)",
        fontsize=6,
        color=FLOW,
        va="top",
    )
    high = inches(g.height)
    for x in (near + gap / 2, far - gap / 2):
        _arrow(ax, (x, high * 0.2), (x, channel + 1.0))
    _arrow(ax, (near + gap / 2, high * 0.92), (far - gap / 2, high * 0.92))
    _arrow(ax, (near + gap, channel), (far, channel))
    _arrow(ax, (back + deep / 2, channel), (back + deep / 2, top - 1.0))
    ax.text(
        (near + far) / 2,
        high * 0.92 + 1.0,
        "gas path (schematic)",
        fontsize=6,
        color=FLOW,
        ha="center",
    )


def _plan(ax: Axes, solid: BoxSolid) -> None:
    g = solid.geometry
    level = min(p.z for p in g.ports) if g.ports else g.height / 2
    fill(ax, cut(solid, bd.Plane.XY.offset(level * MM)))
    out = inches(g.outside_width) / 2
    front, back = inches(g.front), inches(g.back)
    sw, sd = inches(g.setting_width), inches(g.setting_depth)
    ax.add_patch(
        Rectangle((-sw / 2, -sd / 2), sw, sd, fill=False, edgecolor=SETTING, ls="--", lw=0.8)
    )
    ax.text(0, 0, "setting", fontsize=6, color=SETTING, ha="center", va="center")
    hdim(ax, -out, out, front - 5.0, f"{label(g.outside_width)} outside", ref=front)
    vdim(ax, front, back, -out - 4.0, f"{label(g.outside_depth)} outside", ref=-out)
    ax.text(0, front - 1.8, "FRONT (door)", fontsize=6, color=INK, ha="center", va="center")
    frame(ax, f"PLAN: section C–C, {_short(level)} above the floor", (-2.0, -2.0), VIEW)


def _notes(ax: Axes, kiln: BoxGasKiln, g: BoxGeometry) -> None:
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.plot([0, 1, 1, 0, 0], [0, 0, 1, 1, 0], color=INK, lw=1.0)
    ax.text(0.01, 0.9, kiln.name, fontsize=13, fontweight="bold", color=INK, va="top")
    facts = (
        f"Chamber {_short(g.width)} wide, {_short(g.depth)} deep, {_short(g.height)} to the arch "
        f"line: {g.chamber_volume / FT3:.1f} cu ft, {g.setting_volume / FT3:.1f} of it setting.  "
        f"Sprung arch, {_short(g.rise)} rise, {_short(g.radius)} radius.  "
        f"{len(g.ports)} burner ports {_short(g.port_width)} × {_short(g.port_height)}.  "
        "Dimensions: inches (mm)."
    )
    ax.text(0.01, 0.68, facts, fontsize=7.5, color=INK, va="top")
    ax.text(
        0.01,
        0.56,
        textwrap.fill(
            "Every view is cut from the solid model; dashed red is a burner port off the "
            "section's plane, dashed green the setting, orange the gas's path (schematic; its "
            "flows and pressures are in the report). Not yet in the solid: the collecting "
            "channel, riser and chimney, salt ports, skewbacks and the steel frame; the walls "
            "are drawn whole, not brick by brick.",
            230,
        ),
        fontsize=7,
        color=INK,
        va="top",
    )
    chosen = "   ".join(f"{path} = {v.value}" for path, v in kiln.choices())
    ax.text(
        0.01,
        0.36,
        "Chosen, not from a source:\n" + textwrap.fill(chosen, 250),
        fontsize=6.5,
        color="#9a3412",
        va="top",
    )


def draw(kiln: BoxGasKiln, solid: BoxSolid) -> Figure:
    """The kiln's sheet: two sections, a plan and the notes, on one landscape page."""
    fig = Figure(figsize=(17, 8.6), dpi=120, facecolor="white")
    grid = fig.add_gridspec(2, 3, height_ratios=[4.4, 1], hspace=0.04, wspace=0.02)
    front = fig.add_subplot(grid[0, 0])
    _front(front, solid)
    _flow_front(front, solid.geometry)
    side = fig.add_subplot(grid[0, 1])
    _side(side, solid)
    _flow_side(side, kiln, solid.geometry)
    _plan(fig.add_subplot(grid[0, 2]), solid)
    _notes(fig.add_subplot(grid[1, :]), kiln, solid.geometry)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.03)
    return fig
