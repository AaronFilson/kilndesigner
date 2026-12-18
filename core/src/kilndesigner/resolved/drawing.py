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
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Circle, Patch, Polygon
from matplotlib.text import Annotation, Text

from kilndesigner.resolved.elements import GROOVE_OVER_COIL
from kilndesigner.resolved.model import Resolved, RoundElectricKiln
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
    "firebox": ("#e9b98a", "\\\\\\\\"),
    "chimney-base": ("#d9d2c4", "...."),
    "bag-wall": ("#d9a38c", "xx"),
    "shelf": ("#9aa5b1", ""),
    "post": ("#64748b", ""),
    "fill": ("#f1f5d8", "oo"),
    "bank": ("#d8d4cc", "OO"),
    "hillside": ("#cfc7b8", ".."),
    "overcoat": ("#d8c3a5", "//"),
    "grate": ("#6b7280", ""),
    "pier": ("#e0a97b", "xx"),
    "plug": ("#b45309", ""),
    "cap": ("#d6c7b2", "\\\\"),
    "surround": ("#f6ecd9", "||"),
    "chimney": ("#d9a38c", "//"),
    "damper": ("#374151", ""),
    "wall-backup": ("#cfdbe6", "////"),
    "floor-backup": ("#cfdbe6", "\\\\\\\\"),
    "arch-backup": ("#cfdbe6", "\\\\\\\\"),
    "front": ("#f6ecd9", "||"),
    "face-arch": ("#e9b98a", "xx"),
    "extension": ("#d9a38c", "//"),
    "steel": ("#111827", ""),
    "rail": ("#1f2937", ""),
    "hardware": ("#7c3aed", ""),
    "gasket": ("#d1d5db", ".."),
    "burner": ("#92400e", ""),
    "manifold": ("#4b5563", ""),
    "plumbing": ("#334155", ""),
    "blower": ("#2563eb", ""),
}
DEFAULT_NAMES: dict[str, str] = {
    "rail": "steel guide & car rails",
    "hardware": "door hinges & latches",
    "gasket": "ceramic fiber door gasket",
    "burner": "burners",
    "manifold": "gas manifolds",
    "plumbing": "burner plumbing & valves",
    "blower": "combustion air blower",
}
# The lines a brick kiln's sheet draws over its sections
PORT = "#b91c1c"
DOOR = "#a16207"
SETTING = "#15803d"
FLOW = "#ea580c"
HIDDEN = "#6b7280"
CHOSEN = "#9a3412"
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


# What every brick kiln's sheet shares


def short(metres: float) -> str:
    """A length as a builder says it, in inches."""
    return length_text(metres * MM, us=True)


def across(y: float) -> bd.Plane:
    """The plane across the kiln at y, seen from the front: the kiln's right to the right."""
    return bd.Plane(origin=(0, y * MM, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0))


def arrow(ax: Axes, start: Point, end: Point) -> None:
    """The flame's or the gas's way, schematic."""
    ax.annotate(
        "", end, start, arrowprops={"arrowstyle": "-|>", "color": FLOW, "lw": 1.3, "alpha": 0.9}
    )


def outside_view(
    ax: Axes,
    solid: Solid[Any],
    eye: tuple[float, float, float],
    look_at: tuple[float, float, float],
    title: str,
) -> None:
    """The solid's visible edges seen from ``eye`` (m), fitted to the axes: to look at, not to
    measure. A view of a changed kiln (its door off, or open) is given a solid made of
    ``solid.fresh`` parts, never the kiln's own."""
    lines = view_edges(solid, eye, look_at)
    xs = [x for line in lines for x, _ in line]
    ys = [y for line in lines for _, y in line]
    for line in lines:
        ax.plot([x for x, _ in line], [y for _, y in line], color=INK, lw=0.6)
    ax.set_aspect("equal")
    ax.set_xlim(min(xs) - 6, max(xs) + 6)
    ax.set_ylim(min(ys) - 6, max(ys) + 6)
    ax.axis("off")
    ax.set_title(title, fontsize=9, color=INK, loc="left", fontweight="bold")


def legend(
    ax: Axes, title: str, solid: Solid[Any], names: dict[str, str], lines: list[Line2D]
) -> None:
    """The sheet's legend: each kind of part with its fill and its material, in the solid's
    order, then the dimension line and the kiln's own lines."""
    ax.axis("off")
    materials: dict[str, str] = {}
    for part in solid.parts:
        materials.setdefault(part.kind, part.material)
    handles: list[Patch | Line2D] = [
        Patch(
            facecolor=FILLS[kind][0],
            hatch=FILLS[kind][1],
            edgecolor=INK,
            label=f"{names.get(kind, DEFAULT_NAMES.get(kind, kind))}: {material}",
        )
        for kind, material in materials.items()
    ]
    handles.append(Line2D([], [], color=DIM, lw=0.9, marker="|", label="dimension, inches (mm)"))
    handles += lines
    box = ax.legend(
        handles=handles,
        loc="upper left",
        ncol=2,
        fontsize=6.5,
        frameon=True,
        title=f"LEGEND: {title}",
        title_fontsize=8,
        borderaxespad=0.0,
        handlelength=2.6,
        handleheight=1.3,
    )
    box.get_frame().set_edgecolor(INK)


def notes_box(ax: Axes) -> None:
    """The ruled box the sheet's notes are written in, a unit each way."""
    ax.axis("off")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.plot([0, 1, 1, 0, 0], [0, 0, 1, 1, 0], color=INK, lw=1.0)


def label_clashes(fig: Figure, *, min_overlap_px: float = 3.0) -> list[tuple[str, str, float]]:
    """Pairs of visible text labels in one axes overlapping by >= ``min_overlap_px`` px²."""
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    clashes: list[tuple[str, str, float]] = []
    margin = 1.5
    for ax in fig.axes:
        boxes = [
            (t.get_text(), Text.get_window_extent(t, renderer).padded(-margin))
            for t in ax.texts
            if t.get_visible() and t.get_text().strip()
        ]
        for i, (label_a, box_a) in enumerate(boxes):
            for label_b, box_b in boxes[i + 1 :]:
                dx = min(box_a.x1, box_b.x1) - max(box_a.x0, box_b.x0)
                dy = min(box_a.y1, box_b.y1) - max(box_a.y0, box_b.y0)
                if dx > min_overlap_px and dy > min_overlap_px:
                    clashes.append((label_a, label_b, dx * dy))
    return clashes


def geometry_label_clashes(fig: Figure, *, min_overlap_px: float = 12.0) -> list[tuple[str, float]]:
    """Visible ``Annotation`` callouts overlapping hatched masonry polygons (>= min_overlap_px)."""
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    renderer = canvas.get_renderer()
    clashes: list[tuple[str, float]] = []
    for ax in fig.axes:
        polys = [p for p in ax.patches if isinstance(p, Polygon) and bool(p.get_hatch())]
        if not polys:
            continue
        pboxes = [(p, p.get_window_extent(renderer)) for p in polys]
        for t in ax.texts:
            if not (isinstance(t, Annotation) and t.get_visible() and t.get_text().strip()):
                continue
            box = Text.get_window_extent(t, renderer).padded(-1.5)
            mx, my = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
            samples = (
                (mx, my),
                (box.x0, box.y0),
                (box.x1, box.y0),
                (box.x1, box.y1),
                (box.x0, box.y1),
                (mx, box.y0),
                (mx, box.y1),
                (box.x0, my),
                (box.x1, my),
            )
            best = 0.0
            for poly, pbox in pboxes:
                dx = min(box.x1, pbox.x1) - max(box.x0, pbox.x0)
                dy = min(box.y1, pbox.y1) - max(box.y0, pbox.y0)
                area = dx * dy if dx > 0.0 and dy > 0.0 else 0.0
                if area < min_overlap_px:
                    continue
                verts = poly.get_transform().transform(poly.get_xy())
                if any(poly.contains_point(pt) for pt in samples) or any(
                    box.contains(float(vx), float(vy)) for vx, vy in verts
                ):
                    best = max(best, area)
            if best >= min_overlap_px:
                clashes.append((t.get_text(), best))
    return clashes


def chosen_note(
    ax: Axes, kiln: Resolved, y: float, *, width: int = 320, fontsize: float = 5.2
) -> None:
    """Every choice the model makes, in the notes' box from ``y`` down: a drawing never shows
    a chosen size without saying it was chosen."""
    text = "   ".join(f"{path} = {v.value}" for path, v in kiln.choices())
    ax.text(
        0.01,
        y,
        "Chosen, not from a source (the reasons are in the report):\n" + textwrap.fill(text, width),
        fontsize=fontsize,
        color=CHOSEN,
        va="top",
    )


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
    notes_box(ax)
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
        color=CHOSEN,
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
