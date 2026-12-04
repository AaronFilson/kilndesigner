"""The kiln's drawings: sections and a projection of its solid, laid out and dimensioned.

Nothing here is drawn from the design's numbers. Each view is cut or projected from the solid
(``round_electric.build``) by the CAD kernel, so a view can't disagree with the model or with
another view. Only the dimension lines and their labels are worked from the geometry, and a test
checks each of them against the solid's own extents.
"""

from __future__ import annotations

import math
import textwrap
from dataclasses import dataclass
from typing import Any

import build123d as bd
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import Circle, Polygon

from kilndesigner.resolved.elements import GROOVE_OVER_COIL
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.resolved.round_electric import KilnSolid
from kilndesigner.resolved.solid import MM, Solid
from kilndesigner.working import IN, length_text

type Point = tuple[float, float]
type Loop = list[Point]

INK = "#1f2933"
DIM = "#1d4ed8"
ELEMENT = "#b91c1c"
FILLS = {
    "wall-brick": ("#f3e3c3", "////"),
    "peep-brick": ("#f3e3c3", "////"),
    "floor": ("#e2d3b5", "\\\\\\\\"),
    "lid": ("#e2d3b5", "\\\\\\\\"),
    "wall": ("#f3e3c3", "////"),
    "door": ("#ead9b0", "xxxx"),
    "arch": ("#e2d3b5", "\\\\\\\\"),
    "base": ("#d9d2c4", "...."),
    "skewback": ("#e9b98a", "xx"),
    "port-block": ("#9aa5b1", "++"),
    "fill": ("#f1f5d8", "oo"),
    "surround": ("#f6ecd9", "||"),
    "chimney": ("#d9a38c", "//"),
    "damper": ("#374151", ""),
}
CURVE_STEPS = 24
SHORT_DIMENSION = 12.0  # in: a shorter vertical dimension's label is written level
VIEW = (62.0, 66.0)  # in: every view's window, so the three are drawn to one scale


def inches(metres: float) -> float:
    return metres * MM / IN


def label(metres: float) -> str:
    """A length as a builder reads it, with millimetres beside it."""
    return f"{length_text(metres * MM, us=True)} ({metres * MM:.0f})"


@dataclass(frozen=True)
class CutPart:
    """Where a section plane cuts one part: closed loops in the plane's own axes (inches)."""

    kind: str
    loops: tuple[Loop, ...]


def _local(plane: bd.Plane, point: bd.Vector) -> bd.Vector:
    """A point in the plane's own axes: x and y in the plane, z off it."""
    out = plane.to_local_coords(point)
    assert isinstance(out, bd.Vector)
    return out


def _edge_points(edge: bd.Edge, plane: bd.Plane | None) -> Loop:
    steps = 2 if edge.geom_type == bd.GeomType.LINE else CURVE_STEPS
    out: Loop = []
    for i in range(steps):
        p = edge @ (i / (steps - 1))
        if plane is not None:
            p = _local(plane, p)
        out.append((p.X / IN, p.Y / IN))
    return out


def cut(solid: Solid[Any], plane: bd.Plane) -> list[CutPart]:
    """Every part the plane passes through, with the faces it cuts from each."""
    out: list[CutPart] = []
    for part in solid.parts:
        box = part.solid.bounding_box()
        low, high = sorted(_local(plane, c).Z for c in (box.min, box.max))
        if not low < -1e-6 < 1e-6 < high:
            continue
        loops: list[Loop] = []
        for face in bd.section(part.solid, section_by=plane).faces():
            loop: Loop = []
            for edge in face.outer_wire().order_edges():
                loop += _edge_points(edge, plane)[:-1]
            loops.append(loop)
        out.append(CutPart(part.kind, tuple(loops)))
    return out


def extents(cuts: list[CutPart]) -> tuple[float, float, float, float]:
    """The cut faces' reach in the plane (inches): least and most along each axis."""
    xs = [x for c in cuts for loop in c.loops for x, _ in loop]
    ys = [y for c in cuts for loop in c.loops for _, y in loop]
    return min(xs), max(xs), min(ys), max(ys)


def project_edges(
    solid: Solid[Any], direction: tuple[float, float, float], middle: float, reach: float
) -> list[Loop]:
    """The visible edges seen looking level along ``direction`` at a height ``middle`` (m) from
    ``reach`` (m) away, as polylines in inches."""
    mid = middle * MM
    origin = (-direction[0] * reach * MM, -direction[1] * reach * MM, mid)
    visible, _ = solid.compound.project_to_viewport(
        origin, viewport_up=(0, 0, 1), look_at=(0, 0, mid)
    )
    return [[(x, y + mid / IN) for x, y in _edge_points(edge, None)] for edge in visible]


def view_edges(
    solid: Solid[Any], eye: tuple[float, float, float], look_at: tuple[float, float, float]
) -> list[Loop]:
    """The visible edges seen from ``eye`` looking at ``look_at`` (m), z up, as polylines in
    inches in the picture's own axes: a view to look at, not to measure from."""
    visible, _ = solid.compound.project_to_viewport(
        (eye[0] * MM, eye[1] * MM, eye[2] * MM),
        viewport_up=(0, 0, 1),
        look_at=(look_at[0] * MM, look_at[1] * MM, look_at[2] * MM),
    )
    return [_edge_points(edge, None) for edge in visible]


def project(solid: KilnSolid, direction: tuple[float, float, float]) -> list[Loop]:
    """The visible edges seen looking along ``direction`` (level), as polylines in inches."""
    g = solid.geometry
    return project_edges(solid, direction, g.depth / 2, 10 * g.height)


def hdim(ax: Axes, x0: float, x1: float, y: float, text: str, *, ref: float | None = None) -> None:
    """A horizontal dimension from x0 to x1 at height y, its witness lines from ``ref``."""
    if ref is not None:
        for x in (x0, x1):
            ax.plot([x, x], [ref, y], color=DIM, lw=0.5)
    ax.annotate("", (x0, y), (x1, y), arrowprops={"arrowstyle": "<->", "color": DIM, "lw": 0.8})
    ax.text((x0 + x1) / 2, y, text, color=DIM, fontsize=7, ha="center", va="bottom")


def vdim(
    ax: Axes,
    y0: float,
    y1: float,
    x: float,
    text: str,
    *,
    ref: float | None = None,
    text_right: bool = False,
) -> None:
    """A vertical dimension from y0 to y1 at x, its witness lines from ``ref``. A short one's
    label is written level beside it, a long one's along it."""
    if ref is not None:
        for y in (y0, y1):
            ax.plot([ref, x], [y, y], color=DIM, lw=0.5)
    ax.annotate("", (x, y0), (x, y1), arrowprops={"arrowstyle": "<->", "color": DIM, "lw": 0.8})
    middle = (y0 + y1) / 2
    if abs(y1 - y0) >= SHORT_DIMENSION:
        ax.text(x, middle, text, color=DIM, fontsize=7, ha="right", va="center", rotation=90)
    elif text_right:
        ax.text(x + 0.6, middle, text, color=DIM, fontsize=7, ha="left", va="center")
    else:
        ax.text(x - 0.6, middle, text, color=DIM, fontsize=7, ha="right", va="center")


def fill(ax: Axes, cuts: list[CutPart]) -> None:
    for part in cuts:
        colour, hatch = FILLS[part.kind]
        for loop in part.loops:
            ax.add_patch(
                Polygon(loop, closed=True, facecolor=colour, edgecolor=INK, hatch=hatch, lw=0.8)
            )


def frame(ax: Axes, title: str, centre: Point, view: tuple[float, float] = VIEW) -> None:
    """The view's window: the same size for every view, about the view's own centre."""
    ax.set_aspect("equal")
    ax.set_xlim(centre[0] - view[0] / 2, centre[0] + view[0] / 2)
    ax.set_ylim(centre[1] - view[1] / 2, centre[1] + view[1] / 2)
    ax.axis("off")
    ax.set_title(title, fontsize=9, color=INK, loc="left", fontweight="bold")


def _plan(ax: Axes, solid: KilnSolid) -> None:
    g = solid.geometry
    level = g.peep_levels[len(g.peep_levels) // 2] if g.peep_levels else g.depth / 2
    fill(ax, cut(solid, bd.Plane.XY.offset(level * MM)))
    a_in, a_out = inches(g.inner_apothem), inches(g.outer_apothem)
    hdim(ax, -a_in, a_in, 5.0, f"{label(2 * g.inner_apothem)} inside, across flats")
    hdim(ax, a_in, a_out, 5.0, "")
    ax.text(
        a_out + 1.0, 5.0, f"{label(g.wall)} wall", color=DIM, fontsize=7, ha="left", va="center"
    )
    # Across the corners, on the diagonal through two of them
    corner = inches(g.across_corners(g.inner_apothem)) / 2
    bearing = -math.pi / 2 + 3 * g.half_angle  # the second corner round from the front flat
    dx, dy = corner * math.cos(bearing), corner * math.sin(bearing)
    ax.annotate("", (-dx, -dy), (dx, dy), arrowprops={"arrowstyle": "<->", "color": DIM, "lw": 0.8})
    ax.text(
        dx * 0.45,
        dy * 0.45 + 0.6,
        f"{label(g.across_corners(g.inner_apothem))} across corners",
        color=DIM,
        fontsize=7,
        ha="center",
        rotation=math.degrees(bearing),
        rotation_mode="anchor",
    )
    half = inches(g.face) / 2
    hdim(ax, -half, half, -a_out - 4.5, "", ref=-a_out)
    ax.text(
        half + 1.0,
        -a_out - 4.5,
        f"{label(g.face)} brick face",
        color=DIM,
        fontsize=7,
        ha="left",
        va="center",
    )
    hdim(
        ax,
        -a_out,
        a_out,
        -a_out - 8.5,
        f"{label(2 * g.outer_apothem)} outside, across flats",
        ref=-a_out * 0.2,
    )
    ax.text(0, -a_out - 1.8, "FRONT", fontsize=6, color=INK, ha="center", va="center")
    frame(
        ax,
        f"PLAN: section B–B, {length_text(level * MM, us=True)} above the floor",
        (0.0, -4.0),
    )


def _section(ax: Axes, solid: KilnSolid) -> None:
    g = solid.geometry
    fill(ax, cut(solid, bd.Plane.YZ))
    a_in, a_out = inches(g.inner_apothem), inches(g.outer_apothem)
    floor, depth, lid = inches(g.floor), inches(g.depth), inches(g.lid)
    stand = inches(g.stand)
    ground = -floor - stand
    ax.plot([-a_out - 6, a_out + 6], [ground, ground], color=INK, lw=1.2)
    for x in (-a_out * 0.7, a_out * 0.7):
        ax.plot([x, x], [ground, -floor], color=INK, lw=0.8, ls="--")
    ax.text(0, ground + stand / 2, "stand (not detailed)", fontsize=6, color=INK, ha="center")
    left = -a_out - 3.0
    vdim(ax, ground, -floor, left, label(g.stand), ref=-a_out)
    vdim(ax, -floor, 0.0, left, label(g.floor), ref=-a_out)
    vdim(ax, 0.0, depth, left, f"{label(g.depth)} inside", ref=-a_out)
    vdim(ax, depth, depth + lid, left, label(g.lid), ref=-a_out)
    vdim(ax, -floor, depth + lid, left - 8.0, f"{label(g.height)} body", ref=left)
    right = a_out + 3.5
    vdim(ax, 0.0, inches(g.course), right, f"{label(g.course)} course", ref=a_out, text_right=True)
    # The inside width, set between two peepholes' centre lines
    across = inches((g.courses // 2) * g.course + g.peep_height + g.course / 2)
    hdim(ax, -a_in, a_in, across, f"{label(2 * g.inner_apothem)} inside")
    for i, level in enumerate(g.peep_levels):
        z = inches(level)
        ax.plot([-a_out - 1.5, -a_in + 1.5], [z, z], color=DIM, lw=0.5, ls="-.")
        up = f"{length_text(level * MM, us=True)} up"
        hole = f"peephole ⌀{length_text(g.peep_diameter * MM, us=True)}, "
        ax.text(-a_in + 1.8, z, (hole if i == 0 else "") + up, fontsize=6, color=DIM, va="center")
    # The coils, drawn in the grooves the section cuts: the front flat's, and the back's (a flat
    # where the sides are even in number, a corner where they are odd)
    coil = inches(g.groove / GROOVE_OVER_COIL)
    middle = inches(g.inner_apothem + g.groove / 2)
    back = middle if g.sides % 2 == 0 else middle / math.cos(g.half_angle)
    for level in g.groove_levels:
        for y in (-middle, back):
            ax.add_patch(
                Circle((y, inches(level)), coil / 2, facecolor="none", edgecolor=ELEMENT, lw=0.9)
            )
    top = inches(g.groove_levels[-1])
    ax.annotate(
        f"element coil ⌀{coil:.2f} in in a {label(g.groove)} groove,\n"
        f"every {length_text(g.groove_spacing * MM, us=True)} up the wall",
        (back, top),
        (a_out + 2.5, top),
        fontsize=6,
        color=ELEMENT,
        ha="left",
        va="center",
        arrowprops={"arrowstyle": "-", "color": ELEMENT, "lw": 0.5},
    )
    ax.text(-a_out, depth + lid + 1.0, "FRONT", fontsize=6, color=INK, ha="center")
    ax.text(0, depth + lid / 2, "lid", fontsize=6, color=INK, ha="center", va="center")
    ax.text(0, -floor / 2, "floor slab", fontsize=6, color=INK, ha="center", va="center")
    frame(ax, "SECTION A–A: through the axis, front to back", (0.0, depth / 2 - 4.0))


def _elevation(ax: Axes, solid: KilnSolid) -> None:
    g = solid.geometry
    for line in project(solid, (0.0, 1.0, 0.0)):
        ax.plot([p[0] for p in line], [p[1] for p in line], color=INK, lw=0.7)
    # Seen square on to the front flat, the outline's sides are the two flats facing left and right
    reach = inches(g.outer_apothem)
    floor, top = inches(g.floor), inches(g.depth + g.lid)
    for course in range(g.courses):
        ax.text(
            -reach - 1.5,
            inches((course + 0.5) * g.course),
            str(course + 1),
            fontsize=6,
            color=DIM,
            ha="right",
            va="center",
        )
    ax.text(-reach - 1.5, top + 0.8, "course", fontsize=6, color=DIM, ha="right")
    hdim(
        ax,
        -reach,
        reach,
        -floor - 4.0,
        f"{label(2 * g.outer_apothem)} outside, across flats",
        ref=-floor,
    )
    frame(ax, "FRONT ELEVATION: the brickwork, jacket off", (0.0, inches(g.depth) / 2 - 4.0))


def _notes(ax: Axes, kiln: RoundElectricKiln, solid: KilnSolid) -> None:
    g = solid.geometry
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.plot([0, 1, 1, 0, 0], [0, 0, 1, 1, 0], color=INK, lw=1.0)
    ax.text(0.01, 0.9, kiln.name, fontsize=13, fontweight="bold", color=INK, va="top")
    facts = (
        f"{g.sides} sides of {length_text(g.wall * MM, us=True)} brick, {g.courses} courses of "
        f"{length_text(g.course * MM, us=True)}: {solid.count('wall-brick', 'peep-brick')} wall "
        f"bricks, {solid.count('peep-brick')} of them bored for peepholes.  "
        f"Chamber {g.chamber_volume / 0.3048**3:.2f} cu ft, "
        f"{(g.chamber_volume + g.groove_volume) / 0.3048**3:.2f} with its element grooves.  "
        f"Brick in the body {solid.volume():.3f} m³.  Dimensions: inches (mm)."
    )
    ax.text(0.01, 0.68, facts, fontsize=7.5, color=INK, va="top")
    ax.text(
        0.01,
        0.52,
        "Every view is cut or projected from the solid model; the coils are drawn in its grooves. "
        "Not yet drawn: the terminal bricks, jacket, hinge, stand and controller; the slabs are "
        "drawn whole, not brick by brick.",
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


def draw(kiln: RoundElectricKiln, solid: KilnSolid) -> Figure:
    """The kiln's sheet: plan, section, elevation and the notes, on one landscape page."""
    fig = Figure(figsize=(17, 8.2), dpi=120, facecolor="white")
    grid = fig.add_gridspec(2, 3, height_ratios=[4.6, 1], hspace=0.04, wspace=0.02)
    _plan(fig.add_subplot(grid[0, 0]), solid)
    _section(fig.add_subplot(grid[0, 1]), solid)
    _elevation(fig.add_subplot(grid[0, 2]), solid)
    _notes(fig.add_subplot(grid[1, :]), kiln, solid)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.95, bottom=0.03)
    return fig
