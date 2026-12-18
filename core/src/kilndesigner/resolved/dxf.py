"""Direct OpenCascade B-Rep AutoCAD R12 (``AC1009``) ASCII DXF exporter for ``schema: 3`` kilns.

Slices the exact brick-by-brick OpenCascade ``Solid`` across plan, front cross-section, and
side longitudinal planes via :func:`kilndesigner.resolved.drawing.cut` and emits layered DXF
``POLYLINE`` entities with overall dimensions and title block in inches or millimetres.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

import build123d as bd

from kilndesigner.resolved.drawing import CutPart, cut
from kilndesigner.resolved.solid import Solid

_IN_PER_MM = 1.0 / 25.4
_MM_PER_IN = 25.4

_KIND_COLOR: dict[str, int] = {
    "wall": 1,
    "wall-backup": 8,
    "floor": 2,
    "floor-backup": 8,
    "arch": 3,
    "arch-backup": 8,
    "lid": 3,
    "door": 4,
    "firebox": 30,
    "bag-wall": 6,
    "chimney": 5,
    "chimney-base": 5,
    "damper": 7,
    "steel": 7,
    "rail": 7,
    "hardware": 6,
    "gasket": 8,
    "plumbing": 4,
    "burner": 30,
    "manifold": 4,
    "blower": 5,
}


class _BrepDxfWriter:
    """Minimal AutoCAD R12 (AC1009) ASCII DXF writer for B-Rep section loops."""

    def __init__(self) -> None:
        self.entities: list[str] = []
        self.layers: dict[str, int] = {"0": 7, "DIMENSIONS": 2, "TEXT": 7, "TITLE_BLOCK": 4}
        self._xs: list[float] = []
        self._ys: list[float] = []

    def _track(self, x: float, y: float) -> None:
        self._xs.append(x)
        self._ys.append(y)

    def ensure_layer(self, name: str, color: int = 7) -> str:
        clean = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in name.upper())
        layer = f"KILN_{clean}" if not clean.startswith("KILN_") else clean
        self.layers.setdefault(layer, color)
        return layer

    def polyline(self, layer: str, pts: Sequence[tuple[float, float]]) -> None:
        if len(pts) < 3:
            return
        chunks = [f"  0\nPOLYLINE\n  8\n{layer}\n 66\n1\n 10\n0.0\n 20\n0.0\n 30\n0.0\n 70\n1"]
        for px, py in pts:
            self._track(px, py)
            chunks.append(f"  0\nVERTEX\n  8\n{layer}\n 10\n{px:.4f}\n 20\n{py:.4f}\n 30\n0.0")
        chunks.append(f"  0\nSEQEND\n  8\n{layer}")
        self.entities.append("\n".join(chunks))

    def text(self, layer: str, x: float, y: float, content: str, height: float) -> None:
        clean = " ".join(content.replace("\r", " ").replace("\n", " ").split())
        if not clean:
            return
        self._track(x, y)
        self.entities.append(
            f"  0\nTEXT\n  8\n{layer}\n 10\n{x:.4f}\n 20\n{y:.4f}\n 30\n0.0"
            f"\n 40\n{height:.4f}\n  1\n{clean}"
        )

    def extents(self) -> tuple[float, float, float, float]:
        if not self._xs:
            return 0.0, 0.0, 100.0, 100.0
        return min(self._xs), min(self._ys), max(self._xs), max(self._ys)


def _cut_bounds(cuts: list[CutPart], scale: float) -> tuple[float, float, float, float]:
    pts = [(x * scale, y * scale) for c in cuts for loop in c.loops for x, y in loop]
    if not pts:
        return 0.0, 0.0, 10.0 * scale, 10.0 * scale
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _emit_cut_view(
    writer: _BrepDxfWriter,
    cuts: list[CutPart],
    ox: float,
    oy: float,
    scale: float,
    label_text: str,
    text_h: float,
) -> tuple[float, float, float, float]:
    vx0, vy0, vx1, vy1 = _cut_bounds(cuts, scale)
    shift_x = ox - vx0
    shift_y = oy - vy0
    for c in cuts:
        layer = writer.ensure_layer(c.kind, _KIND_COLOR.get(c.kind, 7))
        for loop in c.loops:
            writer.polyline(layer, [(x * scale + shift_x, y * scale + shift_y) for x, y in loop])
    writer.text("TEXT", ox, oy - text_h * 2.0, label_text, text_h)
    return ox, oy, ox + max(vx1 - vx0, 1.0), oy + max(vy1 - vy0, 1.0)


def solid_to_dxf(
    solid: Solid[Any],
    *,
    title: str,
    kind: str = "",
    units: Literal["imperial", "metric"] = "imperial",
) -> str:
    """Export three orthographic B-Rep section views of ``solid`` as an R12 ASCII DXF."""
    if units not in ("imperial", "metric"):
        raise ValueError(f"unsupported DXF units {units!r}; expected 'imperial' or 'metric'")

    bbox = solid.compound.bounding_box()
    x_mid = 0.5 * (bbox.min.X + bbox.max.X)
    y_mid = 0.5 * (bbox.min.Y + bbox.max.Y)
    z_mid = 0.5 * (bbox.min.Z + bbox.max.Z)

    plan_cuts = cut(solid, bd.Plane.XY.offset(z_mid))
    front_cuts = cut(solid, bd.Plane(origin=(0.0, y_mid, 0.0), x_dir=(1, 0, 0), z_dir=(0, -1, 0)))
    side_cuts = cut(solid, bd.Plane(origin=(x_mid, 0.0, 0.0), x_dir=(0, 1, 0), z_dir=(1, 0, 0)))

    scale = 1.0 if units == "imperial" else _MM_PER_IN
    unit_lbl = "in" if units == "imperial" else "mm"
    w_dim = (bbox.max.X - bbox.min.X) * (1.0 if units == "metric" else _IN_PER_MM)
    d_dim = (bbox.max.Y - bbox.min.Y) * (1.0 if units == "metric" else _IN_PER_MM)
    h_dim = (bbox.max.Z - bbox.min.Z) * (1.0 if units == "metric" else _IN_PER_MM)
    ref_span = max(w_dim, d_dim, h_dim, 12.0 if units == "imperial" else 300.0)
    text_h = max(0.025 * ref_span, 0.5 if units == "imperial" else 12.0)
    gap = max(0.35 * ref_span, text_h * 10.0)

    writer = _BrepDxfWriter()
    _, _, p_x1, p_y1 = _emit_cut_view(
        writer, plan_cuts, 0.0, 0.0, scale, f"PLAN CUT ({unit_lbl})", text_h
    )
    _, _, f_x1, f_y1 = _emit_cut_view(
        writer, front_cuts, p_x1 + gap, 0.0, scale, f"FRONT SECTION ({unit_lbl})", text_h
    )
    _, _, _s_x1, s_y1 = _emit_cut_view(
        writer, side_cuts, f_x1 + gap, 0.0, scale, f"SIDE SECTION ({unit_lbl})", text_h
    )

    tb_y = max(p_y1, f_y1, s_y1) + text_h * 4.0
    writer.text(
        "TITLE_BLOCK",
        0.0,
        tb_y + text_h * 2.5,
        f"KILNDESIGNER B-REP DXF (R12) | {title} ({kind or 'resolved'})",
        text_h * 1.15,
    )
    writer.text(
        "DIMENSIONS",
        0.0,
        tb_y,
        (
            f"OVERALL W x D x H: {w_dim:.1f} x {d_dim:.1f} x {h_dim:.1f} {unit_lbl}"
            f" | PARTS: {len(solid.parts)}"
        ),
        text_h * 0.9,
    )

    ex0, ey0, ex1, ey1 = writer.extents()
    lunits = 4 if units == "imperial" else 2
    measurement = 0 if units == "imperial" else 1
    header = "\n".join(
        [
            "  0\nSECTION\n  2\nHEADER",
            "  9\n$ACADVER\n  1\nAC1009",
            f"  9\n$LUNITS\n 70\n{lunits}",
            f"  9\n$MEASUREMENT\n 70\n{measurement}",
            f"  9\n$EXTMIN\n 10\n{ex0:.4f}\n 20\n{ey0:.4f}\n 30\n0.0",
            f"  9\n$EXTMAX\n 10\n{ex1:.4f}\n 20\n{ey1:.4f}\n 30\n0.0",
            "  0\nENDSEC",
        ]
    )
    layer_rows = [
        f"  0\nLAYER\n  2\n{name}\n 70\n0\n 62\n{color}\n  6\nCONTINUOUS"
        for name, color in sorted(writer.layers.items())
    ]
    tables = "\n".join(
        [
            "  0\nSECTION\n  2\nTABLES",
            "  0\nTABLE\n  2\nLTYPE\n 70\n1",
            "  0\nLTYPE\n  2\nCONTINUOUS\n 70\n64\n  3\nSolid line\n 72\n65\n 73\n0\n 40\n0.0",
            "  0\nENDTAB",
            f"  0\nTABLE\n  2\nLAYER\n 70\n{len(writer.layers)}",
            *layer_rows,
            "  0\nENDTAB\n  0\nENDSEC",
        ]
    )
    blocks = "  0\nSECTION\n  2\nBLOCKS\n  0\nENDSEC"
    entities = "\n".join(["  0\nSECTION\n  2\nENTITIES", *writer.entities, "  0\nENDSEC"])
    return "\n".join([header, tables, blocks, entities, "  0\nEOF"]) + "\n"


__all__ = ["solid_to_dxf"]
