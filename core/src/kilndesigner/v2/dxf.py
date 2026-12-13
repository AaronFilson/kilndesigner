"""Pure-Python AutoCAD R12 (``AC1009``) ASCII DXF blueprint exporter (ADR 0017 / ADR 0018).

Generates valid R12 DXF drawings containing ``HEADER``, ``TABLES`` (``LTYPE`` and ``LAYER``),
``BLOCKS``, ``ENTITIES`` (``LINE``, ``CIRCLE``, ``ARC``, ``POLYLINE``/``VERTEX``/``SEQEND``,
and ``TEXT``), and ``EOF`` for both Plan View (X-Y) and Cross-Section View (X-Z), wall layers,
overall dimensions, and title block in metric (mm) or imperial (in) units.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any, Literal

from kilndesigner.v2.geometry import (
    GeometryPreview,
    PlanChamberPreview,
    SectionRoofPreview,
    geometry_preview_from_spec,
    offset_polygon_miter,
)
from kilndesigner.v2.spec import KilnSpec

_MM_PER_M = 1000.0
_IN_PER_M = 1000.0 / 25.4
_CIRCULAR_PROFILES = frozenset(
    {
        "circular-segment",
        "semicircle",
        "sail-dome",
        "dome-on-level-walls",
        "dome-on-round-plan",
    }
)


class _DxfWriter:
    """Low-level AutoCAD R12 (AC1009) ASCII DXF entity builder."""

    def __init__(self) -> None:
        self.entities: list[str] = []
        self._xs: list[float] = []
        self._ys: list[float] = []

    def _track(self, x: float, y: float) -> None:
        if math.isfinite(x) and math.isfinite(y):
            self._xs.append(x)
            self._ys.append(y)

    @staticmethod
    def _clean_text(text: str) -> str:
        return " ".join(text.replace("\r", " ").replace("\n", " ").split())

    def line(
        self,
        layer: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        *,
        ltype: str | None = None,
    ) -> None:
        self._track(x0, y0)
        self._track(x1, y1)
        parts = [f"  0\nLINE\n  8\n{layer}"]
        if ltype is not None:
            parts.append(f"\n  6\n{ltype}")
        parts.append(
            f"\n 10\n{x0:.4f}\n 20\n{y0:.4f}\n 30\n0.0\n 11\n{x1:.4f}\n 21\n{y1:.4f}\n 31\n0.0"
        )
        self.entities.append("".join(parts))

    def circle(self, layer: str, cx: float, cy: float, radius: float) -> None:
        if radius <= 0.0:
            return
        self._track(cx - radius, cy - radius)
        self._track(cx + radius, cy + radius)
        self.entities.append(
            f"  0\nCIRCLE\n  8\n{layer}\n 10\n{cx:.4f}\n 20\n{cy:.4f}\n 30\n0.0\n 40\n{radius:.4f}"
        )

    def arc(
        self,
        layer: str,
        cx: float,
        cy: float,
        radius: float,
        start_deg: float,
        end_deg: float,
    ) -> None:
        if radius <= 0.0:
            return
        self._track(cx - radius, cy)
        self._track(cx + radius, cy + radius)
        self.entities.append(
            f"  0\nARC\n  8\n{layer}\n 10\n{cx:.4f}\n 20\n{cy:.4f}\n 30\n0.0"
            f"\n 40\n{radius:.4f}\n 50\n{start_deg:.4f}\n 51\n{end_deg:.4f}"
        )

    def polyline(
        self,
        layer: str,
        pts: Sequence[tuple[float, float]],
        *,
        closed: bool = True,
        ltype: str | None = None,
    ) -> None:
        if len(pts) < 2:
            return
        flags = 1 if closed else 0
        head = [f"  0\nPOLYLINE\n  8\n{layer}"]
        if ltype is not None:
            head.append(f"\n  6\n{ltype}")
        head.append(f"\n 66\n1\n 10\n0.0\n 20\n0.0\n 30\n0.0\n 70\n{flags}")
        chunks = ["".join(head)]
        for px, py in pts:
            self._track(px, py)
            chunks.append(f"  0\nVERTEX\n  8\n{layer}\n 10\n{px:.4f}\n 20\n{py:.4f}\n 30\n0.0")
        chunks.append(f"  0\nSEQEND\n  8\n{layer}")
        self.entities.append("\n".join(chunks))

    def rect(
        self,
        layer: str,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        *,
        ltype: str | None = None,
    ) -> None:
        self.polyline(layer, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), closed=True, ltype=ltype)

    def text(
        self,
        layer: str,
        x: float,
        y: float,
        content: str,
        height: float,
        *,
        halign: int = 0,
    ) -> None:
        clean = self._clean_text(content)
        if not clean:
            return
        self._track(x, y)
        if halign == 0:
            self.entities.append(
                f"  0\nTEXT\n  8\n{layer}\n 10\n{x:.4f}\n 20\n{y:.4f}\n 30\n0.0"
                f"\n 40\n{height:.4f}\n  1\n{clean}"
            )
        else:
            self.entities.append(
                f"  0\nTEXT\n  8\n{layer}\n 10\n{x:.4f}\n 20\n{y:.4f}\n 30\n0.0"
                f"\n 40\n{height:.4f}\n  1\n{clean}\n 72\n{halign}"
                f"\n 11\n{x:.4f}\n 21\n{y:.4f}\n 31\n0.0"
            )

    def extents(self) -> tuple[float, float, float, float]:
        if not self._xs or not self._ys:
            return 0.0, 0.0, 100.0, 100.0
        return min(self._xs), min(self._ys), max(self._xs), max(self._ys)


def _fmt_dim(value_m: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        return f"{value_m * _IN_PER_M:.2f} in"
    return f"{value_m * _MM_PER_M:.0f} mm ({value_m:.3f} m)"


def _offset_polygon(
    poly: Sequence[tuple[float, float]], offset: float
) -> tuple[tuple[float, float], ...]:
    if not poly or offset <= 0.0:
        return tuple(poly)
    return offset_polygon_miter(tuple(poly), offset)


def _draw_plan_chamber(
    w: _DxfWriter,
    ch: PlanChamberPreview,
    ox: float,
    oy: float,
    scale: float,
    text_h: float,
) -> None:
    def map_pt(px: float, py: float) -> tuple[float, float]:
        return ox + px * scale, oy + py * scale

    cx = 0.5 * (ch.x_min + ch.x_max)
    cy = 0.5 * (ch.y_min + ch.y_max)
    cum_t = ch.wall_thickness_m

    for layer in reversed(ch.wall_layers):
        if ch.plan == "circle" and ch.diameter_m is not None:
            mx, my = map_pt(cx, cy)
            w.circle("WALLS", mx, my, (0.5 * ch.diameter_m + cum_t) * scale)
        else:
            outer = _offset_polygon(ch.polygon, cum_t)
            w.polyline("WALLS", [map_pt(px, py) for px, py in outer], closed=True)
        cum_t -= layer.thickness_m

    if ch.plan == "circle" and ch.diameter_m is not None:
        mx, my = map_pt(cx, cy)
        w.circle("CHAMBER", mx, my, 0.5 * ch.diameter_m * scale)
    else:
        w.polyline("CHAMBER", [map_pt(px, py) for px, py in ch.polygon], closed=True)

    tx, ty = map_pt(cx, cy)
    w.text("TEXT", tx, ty, ch.name, text_h, halign=1)


def _draw_plan_view(
    w: _DxfWriter,
    preview: GeometryPreview,
    ox: float,
    oy: float,
    scale: float,
    text_h: float,
    units: Literal["metric", "imperial"],
) -> None:
    bounds = preview.plan_bounds
    if bounds is None:
        w.text("TEXT", ox, oy + text_h * 2.0, "PLAN VIEW (NO RESOLVED GEOMETRY)", text_h)
        return

    w.text(
        "TEXT",
        ox + bounds["min_x"] * scale,
        oy + bounds["max_y"] * scale + text_h * 2.5,
        "PLAN VIEW (X-Y)",
        text_h * 1.25,
    )

    for ch in preview.chambers:
        _draw_plan_chamber(w, ch, ox, oy, scale, text_h)

    for wall in preview.walls:
        w.rect(
            "WALLS",
            ox + wall.x_min * scale,
            oy + wall.y_min * scale,
            ox + wall.x_max * scale,
            oy + wall.y_max * scale,
        )

    for st in preview.settings:
        w.rect(
            "SETTINGS",
            ox + st.x_min * scale,
            oy + st.y_min * scale,
            ox + st.x_max * scale,
            oy + st.y_max * scale,
            ltype="DASHED",
        )

    for sub in preview.substructures:
        if sub.kind in ("car-deck", "car-frame", "rail", "pedestal", "pier"):
            w.rect(
                "SUBSTRUCTURE",
                ox + sub.x_min * scale,
                oy + sub.y_min * scale,
                ox + sub.x_max * scale,
                oy + sub.y_max * scale,
            )

    for fb in preview.fireboxes:
        if fb.polygon:
            w.polyline(
                "FIREBOX",
                [(ox + px * scale, oy + py * scale) for px, py in fb.polygon],
                closed=True,
                ltype="DASHED" if fb.lies == "inside" else None,
            )
            if fb.wall_thickness_m > 0.0 and fb.lies != "inside":
                outer_fb = _offset_polygon(fb.polygon, fb.wall_thickness_m)
                w.polyline(
                    "WALLS",
                    [(ox + px * scale, oy + py * scale) for px, py in outer_fb],
                    closed=True,
                )
        else:
            w.rect(
                "FIREBOX",
                ox + fb.x_min * scale,
                oy + fb.y_min * scale,
                ox + fb.x_max * scale,
                oy + fb.y_max * scale,
                ltype="DASHED",
            )
        w.text(
            "TEXT",
            ox + 0.5 * (fb.x_min + fb.x_max) * scale,
            oy + 0.5 * (fb.y_min + fb.y_max) * scale,
            fb.name,
            text_h * 0.85,
            halign=1,
        )

    for bw in preview.bag_walls:
        w.rect(
            "BAG_WALLS",
            ox + bw.x_min * scale,
            oy + bw.y_min * scale,
            ox + bw.x_max * scale,
            oy + bw.y_max * scale,
        )

    for chm in preview.chimneys:
        if chm.x_centre is None or chm.y_centre is None:
            continue
        mx = ox + chm.x_centre * scale
        my = oy + chm.y_centre * scale
        wt_s = chm.wall_thickness_m * scale
        if chm.shape == "circle" and chm.diameter_m is not None:
            r_in = 0.5 * chm.diameter_m * scale
            w.circle("CHIMNEY", mx, my, r_in)
            w.circle("WALLS", mx, my, r_in + wt_s)
        else:
            dx = (chm.depth_m or chm.diameter_m or 0.3) * scale
            dy = (chm.width_m or chm.diameter_m or 0.3) * scale
            w.rect("CHIMNEY", mx - 0.5 * dx, my - 0.5 * dy, mx + 0.5 * dx, my + 0.5 * dy)
            w.rect(
                "WALLS",
                mx - 0.5 * dx - wt_s,
                my - 0.5 * dy - wt_s,
                mx + 0.5 * dx + wt_s,
                my + 0.5 * dy + wt_s,
            )
        w.text("TEXT", mx, my + text_h, chm.name, text_h * 0.85, halign=1)

    for fl in preview.flues:
        if None not in (fl.x_min, fl.x_max, fl.y_min, fl.y_max):
            w.rect(
                "CHAMBER",
                ox + fl.x_min * scale,  # type: ignore[operator]
                oy + fl.y_min * scale,  # type: ignore[operator]
                ox + fl.x_max * scale,  # type: ignore[operator]
                oy + fl.y_max * scale,  # type: ignore[operator]
                ltype="DASHED",
            )

    for op in preview.openings:
        if op.x_centre is None or op.y_centre is None:
            continue
        ow = op.width_m or op.diameter_m or 0.2
        wt = max(op.wall_thickness_m, 0.08)
        dx, dy = (ow, wt) if op.face in ("left", "right", "roof") else (wt, ow)
        w.rect(
            "OPENINGS",
            ox + (op.x_centre - 0.5 * dx) * scale,
            oy + (op.y_centre - 0.5 * dy) * scale,
            ox + (op.x_centre + 0.5 * dx) * scale,
            oy + (op.y_centre + 0.5 * dy) * scale,
        )

    # Overall Plan Dimensions
    x0 = ox + bounds["min_x"] * scale
    x1 = ox + bounds["max_x"] * scale
    y0 = oy + bounds["min_y"] * scale
    y1 = oy + bounds["max_y"] * scale
    dim_off = text_h * 2.2
    dx_m = bounds["max_x"] - bounds["min_x"]
    dy_m = bounds["max_y"] - bounds["min_y"]

    # Horizontal length dimension below plan
    w.line("DIMENSIONS", x0, y0, x0, y0 - dim_off * 1.2)
    w.line("DIMENSIONS", x1, y0, x1, y0 - dim_off * 1.2)
    w.line("DIMENSIONS", x0, y0 - dim_off, x1, y0 - dim_off)
    w.text(
        "DIMENSIONS",
        0.5 * (x0 + x1),
        y0 - dim_off - text_h * 1.1,
        f"OVERALL X: {_fmt_dim(dx_m, units)}",
        text_h * 0.9,
        halign=1,
    )

    # Vertical width dimension left of plan
    w.line("DIMENSIONS", x0, y0, x0 - dim_off * 1.2, y0)
    w.line("DIMENSIONS", x0, y1, x0 - dim_off * 1.2, y1)
    w.line("DIMENSIONS", x0 - dim_off, y0, x0 - dim_off, y1)
    w.text(
        "DIMENSIONS",
        x0 - dim_off - text_h * 0.4,
        0.5 * (y0 + y1),
        f"Y: {_fmt_dim(dy_m, units)}",
        text_h * 0.9,
        halign=2,
    )


def _draw_section_roof(
    w: _DxfWriter,
    rf: SectionRoofPreview,
    ox: float,
    oy: float,
    scale: float,
    text_h: float,
) -> None:
    if len(rf.intrados) < 2 or len(rf.extrados) < 2:
        return

    x_left, z_left = rf.intrados[0]
    x_right, z_right = rf.intrados[-1]
    span = abs(x_right - x_left)
    rise = rf.rise_m or 0.0
    is_circular_arc = (
        rf.form in ("vault", "dome")
        and (rf.profile is None or rf.profile in _CIRCULAR_PROFILES)
        and span > 1e-6
        and 0.0 < rise <= 0.5 * span + 1e-6
        and abs(z_left - z_right) < 1e-4
    )
    if is_circular_arc:
        half = 0.5 * span
        x_mid = 0.5 * (x_left + x_right)
        r_in = (half * half + rise * rise) / (2.0 * rise)
        z_c = z_left + rise - r_in
        half_deg = math.degrees(math.asin(min(1.0, half / r_in)))
        cx_s = ox + x_mid * scale
        cy_s = oy + z_c * scale
        w.arc("ROOF", cx_s, cy_s, r_in * scale, 90.0 - half_deg, 90.0 + half_deg)
        if rf.thickness_m > 0.0:
            r_out = r_in + rf.thickness_m
            w.arc("ROOF", cx_s, cy_s, r_out * scale, 90.0 - half_deg, 90.0 + half_deg)
            rad_l = math.radians(90.0 + half_deg)
            rad_r = math.radians(90.0 - half_deg)
            w.line(
                "ROOF",
                cx_s + r_in * scale * math.cos(rad_l),
                cy_s + r_in * scale * math.sin(rad_l),
                cx_s + r_out * scale * math.cos(rad_l),
                cy_s + r_out * scale * math.sin(rad_l),
            )
            w.line(
                "ROOF",
                cx_s + r_in * scale * math.cos(rad_r),
                cy_s + r_in * scale * math.sin(rad_r),
                cx_s + r_out * scale * math.cos(rad_r),
                cy_s + r_out * scale * math.sin(rad_r),
            )
    else:
        ring_pts = [
            (ox + px * scale, oy + pz * scale) for px, pz in (*rf.intrados, *reversed(rf.extrados))
        ]
        w.polyline("ROOF", ring_pts, closed=True)

    mid_x, mid_z = rf.extrados[len(rf.extrados) // 2]
    w.text(
        "TEXT",
        ox + mid_x * scale,
        oy + mid_z * scale + text_h * 0.6,
        rf.name,
        text_h * 0.9,
        halign=1,
    )


def _draw_section_view(
    w: _DxfWriter,
    preview: GeometryPreview,
    ox: float,
    oy: float,
    scale: float,
    text_h: float,
    units: Literal["metric", "imperial"],
) -> None:
    bounds = preview.section_bounds
    if bounds is None:
        w.text("TEXT", ox, oy + text_h * 2.0, "CROSS-SECTION VIEW (NO RESOLVED GEOMETRY)", text_h)
        return

    w.text(
        "TEXT",
        ox + bounds["min_x"] * scale,
        oy + bounds["max_z"] * scale + text_h * 2.5,
        "CROSS-SECTION VIEW (X-Z)",
        text_h * 1.25,
    )

    # Ground profile & hillside substructures
    for sub in preview.substructures:
        if sub.kind == "hillside" and len(sub.polygon_xz) >= 3:
            w.polyline(
                "EARTH",
                [(ox + px * scale, oy + pz * scale) for px, pz in sub.polygon_xz],
                closed=True,
                ltype="DASHED",
            )
        elif len(sub.polygon_xz) >= 3:
            w.polyline(
                "SUBSTRUCTURE",
                [(ox + px * scale, oy + pz * scale) for px, pz in sub.polygon_xz],
                closed=True,
            )
        else:
            w.rect(
                "SUBSTRUCTURE",
                ox + sub.x_min * scale,
                oy + sub.z_min * scale,
                ox + sub.x_max * scale,
                oy + sub.z_max * scale,
            )

    if len(preview.ground_profile) >= 2:
        w.polyline(
            "EARTH",
            [(ox + px * scale, oy + pz * scale) for px, pz in preview.ground_profile],
            closed=False,
            ltype="DASHED",
        )
    else:
        w.line(
            "DIMENSIONS",
            ox + (bounds["min_x"] - 0.1) * scale,
            oy,
            ox + (bounds["max_x"] + 0.1) * scale,
            oy,
            ltype="DASHED",
        )

    for ch in preview.chambers:
        z_top = ch.z_top if ch.z_top is not None else ch.z_floor
        z_wall_top = ch.spandrel_top_z or z_top
        if z_wall_top > ch.z_floor:
            if ch.wall_front_m > 0.0:
                w.rect(
                    "WALLS",
                    ox + (ch.x_min - ch.wall_front_m) * scale,
                    oy + ch.z_floor * scale,
                    ox + ch.x_min * scale,
                    oy + z_wall_top * scale,
                )
            if ch.wall_back_m > 0.0:
                w.rect(
                    "WALLS",
                    ox + ch.x_max * scale,
                    oy + ch.z_floor * scale,
                    ox + (ch.x_max + ch.wall_back_m) * scale,
                    oy + z_wall_top * scale,
                )
        if z_top > ch.z_floor:
            w.rect(
                "CHAMBER",
                ox + ch.x_min * scale,
                oy + ch.z_floor * scale,
                ox + ch.x_max * scale,
                oy + z_top * scale,
            )

    for wall in preview.walls:
        w.rect(
            "WALLS",
            ox + wall.x_min * scale,
            oy + wall.z_foot * scale,
            ox + wall.x_max * scale,
            oy + wall.z_top * scale,
        )

    for st in preview.settings:
        w.rect(
            "SETTINGS",
            ox + st.x_min * scale,
            oy + st.z_foot * scale,
            ox + st.x_max * scale,
            oy + st.z_top * scale,
            ltype="DASHED",
        )

    for bw in preview.bag_walls:
        if bw.z_foot is not None and bw.z_top is not None and bw.z_top > bw.z_foot:
            w.rect(
                "BAG_WALLS",
                ox + bw.x_min * scale,
                oy + bw.z_foot * scale,
                ox + bw.x_max * scale,
                oy + bw.z_top * scale,
            )

    for fb in preview.fireboxes:
        if fb.z_floor is not None and fb.z_top is not None and fb.z_top > fb.z_floor:
            if fb.wall_thickness_m > 0.0 and fb.lies != "inside":
                wt = fb.wall_thickness_m
                w.rect(
                    "WALLS",
                    ox + (fb.x_min - wt) * scale,
                    oy + fb.z_floor * scale,
                    ox + (fb.x_max + wt) * scale,
                    oy + (fb.wall_z_top or fb.z_top) * scale,
                )
            w.rect(
                "FIREBOX",
                ox + fb.x_min * scale,
                oy + fb.z_floor * scale,
                ox + fb.x_max * scale,
                oy + fb.z_top * scale,
                ltype="DASHED",
            )
            if len(fb.roof_intrados) >= 2 and len(fb.roof_extrados) >= 2:
                fb_ring = [
                    (ox + px * scale, oy + pz * scale)
                    for px, pz in (*fb.roof_intrados, *reversed(fb.roof_extrados))
                ]
                w.polyline("ROOF", fb_ring, closed=True)
            if fb.grate_z is not None:
                w.line(
                    "FIREBOX",
                    ox + fb.x_min * scale,
                    oy + fb.grate_z * scale,
                    ox + fb.x_max * scale,
                    oy + fb.grate_z * scale,
                    ltype="DASHED",
                )

    for rf in preview.roofs:
        _draw_section_roof(w, rf, ox, oy, scale, text_h)

    for chm in preview.chimneys:
        if (
            chm.x_centre is not None
            and chm.z_foot is not None
            and chm.z_top is not None
            and chm.z_top > chm.z_foot
        ):
            bot_hw = 0.5 * (chm.depth_m or chm.diameter_m or 0.3)
            top_hw = 0.5 * (
                chm.top_depth_m or chm.top_diameter_m or chm.depth_m or chm.diameter_m or 0.3
            )
            wt = chm.wall_thickness_m
            trap_pts = [
                (ox + (chm.x_centre - bot_hw) * scale, oy + chm.z_foot * scale),
                (ox + (chm.x_centre + bot_hw) * scale, oy + chm.z_foot * scale),
                (ox + (chm.x_centre + top_hw) * scale, oy + chm.z_top * scale),
                (ox + (chm.x_centre - top_hw) * scale, oy + chm.z_top * scale),
            ]
            w.polyline("CHIMNEY", trap_pts, closed=True)
            outer_pts = [
                (ox + (chm.x_centre - bot_hw - wt) * scale, oy + chm.z_foot * scale),
                (ox + (chm.x_centre + bot_hw + wt) * scale, oy + chm.z_foot * scale),
                (ox + (chm.x_centre + top_hw + wt) * scale, oy + chm.z_top * scale),
                (ox + (chm.x_centre - top_hw - wt) * scale, oy + chm.z_top * scale),
            ]
            w.polyline("WALLS", outer_pts, closed=True)

    for fl in preview.flues:
        if (
            fl.x_min is not None
            and fl.x_max is not None
            and fl.z_floor is not None
            and fl.z_top is not None
            and fl.z_top > fl.z_floor
        ):
            w.rect(
                "CHAMBER",
                ox + fl.x_min * scale,
                oy + fl.z_floor * scale,
                ox + fl.x_max * scale,
                oy + fl.z_top * scale,
                ltype="DASHED",
            )

    for op in preview.openings:
        if (
            op.x_centre is not None
            and op.z_foot is not None
            and op.z_top is not None
            and op.z_top > op.z_foot
        ):
            ox_span = (
                op.width_m or op.diameter_m or 0.2
                if op.face in ("left", "right", "roof") or not op.in_section
                else max(op.wall_thickness_m, 0.08)
            )
            w.rect(
                "OPENINGS",
                ox + (op.x_centre - 0.5 * ox_span) * scale,
                oy + op.z_foot * scale,
                ox + (op.x_centre + 0.5 * ox_span) * scale,
                oy + op.z_top * scale,
                ltype=None if op.in_section else "DASHED",
            )

    # Overall Height Dimension
    x1 = ox + bounds["max_x"] * scale
    z0 = oy + bounds["min_z"] * scale
    z1 = oy + bounds["max_z"] * scale
    dim_off = text_h * 2.4
    dz_m = bounds["max_z"] - bounds["min_z"]
    w.line("DIMENSIONS", x1, z0, x1 + dim_off * 1.2, z0)
    w.line("DIMENSIONS", x1, z1, x1 + dim_off * 1.2, z1)
    w.line("DIMENSIONS", x1 + dim_off, z0, x1 + dim_off, z1)
    w.text(
        "DIMENSIONS",
        x1 + dim_off + text_h * 0.5,
        0.5 * (z0 + z1),
        f"HEIGHT: {_fmt_dim(dz_m, units)}",
        text_h * 0.9,
        halign=0,
    )


def _draw_front_section_view(
    w: _DxfWriter,
    preview: GeometryPreview,
    ox: float,
    oy: float,
    scale: float,
    text_h: float,
    units: Literal["metric", "imperial"],
) -> None:
    bounds = preview.front_section_bounds
    if bounds is None:
        return
    title_x = ox + bounds["min_y"] * scale
    title_y = oy + bounds["max_z"] * scale + text_h * 3.2
    w.text("TEXT", title_x, title_y, "FRONT / TRANSVERSE SECTION (Y-Z)", text_h * 1.15)

    y_lo = ox + bounds["min_y"] * scale
    y_hi = ox + bounds["max_y"] * scale
    z_zero = oy
    w.line("DIMENSIONS", y_lo, z_zero, y_hi, z_zero, ltype="DASHED")

    for ch in preview.chambers:
        z_top = ch.z_top if ch.z_top is not None else ch.z_floor
        if z_top > ch.z_floor:
            wt = ch.wall_thickness_m
            if wt > 0.0:
                w.rect(
                    "WALLS",
                    ox + (ch.y_min - wt) * scale,
                    oy + ch.z_floor * scale,
                    ox + (ch.y_max + wt) * scale,
                    oy + z_top * scale,
                )
            w.rect(
                "CHAMBER",
                ox + ch.y_min * scale,
                oy + ch.z_floor * scale,
                ox + ch.y_max * scale,
                oy + z_top * scale,
            )

    for rf in preview.roofs:
        if len(rf.transverse_intrados) >= 2:
            w.polyline(
                "ROOF",
                [(ox + py * scale, oy + pz * scale) for py, pz in rf.transverse_intrados],
                closed=False,
            )
        if len(rf.transverse_extrados) >= 2:
            w.polyline(
                "ROOF",
                [(ox + py * scale, oy + pz * scale) for py, pz in rf.transverse_extrados],
                closed=False,
            )

    for chm in preview.chimneys:
        if (
            chm.y_centre is not None
            and chm.z_foot is not None
            and chm.z_top is not None
            and chm.z_top > chm.z_foot
        ):
            bot_hw = 0.5 * (chm.width_m or chm.diameter_m or 0.3)
            top_hw = 0.5 * (
                chm.top_width_m or chm.top_diameter_m or chm.width_m or chm.diameter_m or 0.3
            )
            trap_pts = [
                (ox + (chm.y_centre - bot_hw) * scale, oy + chm.z_foot * scale),
                (ox + (chm.y_centre + bot_hw) * scale, oy + chm.z_foot * scale),
                (ox + (chm.y_centre + top_hw) * scale, oy + chm.z_top * scale),
                (ox + (chm.y_centre - top_hw) * scale, oy + chm.z_top * scale),
            ]
            w.polyline("CHIMNEY", trap_pts, closed=True)

    for op in preview.openings:
        if (
            op.y_centre is not None
            and op.z_foot is not None
            and op.z_top is not None
            and op.z_top > op.z_foot
        ):
            oy_span = op.width_m or op.diameter_m or 0.2
            w.rect(
                "WALLS",
                ox + (op.y_centre - 0.5 * oy_span) * scale,
                oy + op.z_foot * scale,
                ox + (op.y_centre + 0.5 * oy_span) * scale,
                oy + op.z_top * scale,
            )

    dy_m = bounds["max_y"] - bounds["min_y"]
    w.text(
        "DIMENSIONS",
        0.5 * (y_lo + y_hi),
        oy + bounds["min_z"] * scale - text_h * 2.0,
        f"WIDTH Y: {_fmt_dim(dy_m, units)}",
        text_h * 0.9,
        halign=1,
    )


def _draw_title_block(
    w: _DxfWriter,
    spec: KilnSpec,
    preview: GeometryPreview,
    units: Literal["metric", "imperial"],
    text_h: float,
) -> None:
    min_x, min_y, max_x, max_y = w.extents()
    pad = text_h * 3.0
    bx0 = min_x - pad
    bx1 = max(max_x + pad, bx0 + text_h * 45.0)
    tb_h = text_h * 8.5
    by0 = min_y - pad - tb_h
    by1 = max_y + pad

    w.rect("TITLE_BLOCK", bx0, by0, bx1, by1)
    w.line("TITLE_BLOCK", bx0, by0 + tb_h, bx1, by0 + tb_h)
    mid_x = 0.55 * bx0 + 0.45 * bx1
    w.line("TITLE_BLOCK", mid_x, by0, mid_x, by0 + tb_h)

    unit_label = "Metric (mm / m)" if units == "metric" else "Imperial (in)"
    w.text("TEXT", bx0 + text_h, by0 + tb_h - text_h * 2.2, f"KILN: {spec.name}", text_h * 1.15)
    w.text(
        "TEXT",
        bx0 + text_h,
        by0 + tb_h - text_h * 4.4,
        f"ID: {spec.id}  |  MODE: {spec.mode}  |  UNITS: {unit_label}",
        text_h * 0.85,
    )
    dim_summary = "  |  ".join(
        f"{d.label}: {_fmt_dim(d.value_m, units)}" for d in preview.dimensions[:4]
    )
    w.text(
        "TEXT",
        bx0 + text_h,
        by0 + tb_h - text_h * 6.8,
        dim_summary or "Dimensions: see plan/section",
        text_h * 0.8,
    )
    w.text("TEXT", mid_x + text_h, by0 + tb_h - text_h * 2.2, "KILNDESIGNER V2 DXF (R12)", text_h)
    w.text(
        "TEXT",
        mid_x + text_h,
        by0 + tb_h - text_h * 4.6,
        f"CHAMBERS: {len(preview.chambers)}  |  ROOFS: {len(preview.roofs)}",
        text_h * 0.85,
    )


def _dxf_header(
    ext_min: tuple[float, float],
    ext_max: tuple[float, float],
    units: Literal["metric", "imperial"],
) -> str:
    lunits = 2 if units == "metric" else 4
    measurement = 1 if units == "metric" else 0
    return "\n".join(
        [
            "  0\nSECTION\n  2\nHEADER",
            "  9\n$ACADVER\n  1\nAC1009",
            f"  9\n$LUNITS\n 70\n{lunits}",
            f"  9\n$MEASUREMENT\n 70\n{measurement}",
            f"  9\n$EXTMIN\n 10\n{ext_min[0]:.4f}\n 20\n{ext_min[1]:.4f}\n 30\n0.0",
            f"  9\n$EXTMAX\n 10\n{ext_max[0]:.4f}\n 20\n{ext_max[1]:.4f}\n 30\n0.0",
            "  0\nENDSEC",
        ]
    )


def _dxf_tables() -> str:
    layers = (
        ("0", 7, "CONTINUOUS"),
        ("CHAMBER", 7, "CONTINUOUS"),
        ("WALLS", 1, "CONTINUOUS"),
        ("ROOF", 3, "CONTINUOUS"),
        ("FIREBOX", 30, "DASHED"),
        ("BAG_WALLS", 6, "CONTINUOUS"),
        ("CHIMNEY", 5, "CONTINUOUS"),
        ("OPENINGS", 3, "CONTINUOUS"),
        ("SETTINGS", 82, "DASHED"),
        ("SUBSTRUCTURE", 8, "CONTINUOUS"),
        ("EARTH", 24, "DASHED"),
        ("DIMENSIONS", 2, "CONTINUOUS"),
        ("TEXT", 7, "CONTINUOUS"),
        ("TITLE_BLOCK", 4, "CONTINUOUS"),
    )
    lines = [
        "  0\nSECTION\n  2\nTABLES",
        "  0\nTABLE\n  2\nLTYPE\n 70\n2",
        "  0\nLTYPE\n  2\nCONTINUOUS\n 70\n64\n  3\nSolid line\n 72\n65\n 73\n0\n 40\n0.0",
        "  0\nLTYPE\n  2\nDASHED\n 70\n64\n  3\nDashed __ __ __\n 72\n65\n 73\n2"
        "\n 40\n15.0\n 49\n10.0\n 49\n-5.0",
        "  0\nENDTAB",
        f"  0\nTABLE\n  2\nLAYER\n 70\n{len(layers)}",
    ]
    for name, color, ltype in layers:
        lines.append(f"  0\nLAYER\n  2\n{name}\n 70\n0\n 62\n{color}\n  6\n{ltype}")
    lines.append("  0\nENDTAB\n  0\nENDSEC")
    return "\n".join(lines)


def build_plan_dxf(
    spec: KilnSpec,
    *,
    units: Literal["metric", "imperial"] = "metric",
    preview: GeometryPreview | None = None,
    choices: Sequence[Any] = (),
) -> str:
    """Export a valid AutoCAD R12 (``AC1009``) ASCII DXF blueprint for a ``KilnSpec``."""
    if units not in ("metric", "imperial"):
        raise ValueError(f"unsupported DXF units {units!r}; expected 'metric' or 'imperial'")
    geom = preview if preview is not None else geometry_preview_from_spec(spec, choices=choices)
    scale = _MM_PER_M if units == "metric" else _IN_PER_M

    pb = geom.plan_bounds
    sb = geom.section_bounds
    fb = geom.front_section_bounds
    ref_span = 1.0
    if pb is not None:
        ref_span = max(ref_span, pb["max_x"] - pb["min_x"], pb["max_y"] - pb["min_y"])
    if sb is not None:
        ref_span = max(ref_span, sb["max_x"] - sb["min_x"], sb["max_z"] - sb["min_z"])
    if fb is not None:
        ref_span = max(ref_span, fb["max_y"] - fb["min_y"], fb["max_z"] - fb["min_z"])
    text_h = max(0.025 * ref_span * scale, 12.0 if units == "metric" else 0.5)

    plan_ox = -(pb["min_x"] * scale) if pb is not None else 0.0
    plan_oy = -(pb["min_y"] * scale) if pb is not None else 0.0
    plan_right = (pb["max_x"] - pb["min_x"]) * scale if pb is not None else text_h * 20.0
    gap = max(0.45 * ref_span * scale, text_h * 12.0)

    sec_ox = plan_right + gap - (sb["min_x"] * scale if sb is not None else 0.0)
    sec_oy = -(sb["min_z"] * scale) if sb is not None else 0.0
    sec_width = (sb["max_x"] - sb["min_x"]) * scale if sb is not None else text_h * 20.0
    front_ox = plan_right + gap + sec_width + gap - (fb["min_y"] * scale if fb is not None else 0.0)
    front_oy = -(fb["min_z"] * scale) if fb is not None else 0.0

    writer = _DxfWriter()
    _draw_plan_view(writer, geom, plan_ox, plan_oy, scale, text_h, units)
    _draw_section_view(writer, geom, sec_ox, sec_oy, scale, text_h, units)
    _draw_front_section_view(writer, geom, front_ox, front_oy, scale, text_h, units)
    _draw_title_block(writer, spec, geom, units, text_h)

    x0, y0, x1, y1 = writer.extents()
    header = _dxf_header((x0, y0), (x1, y1), units)
    tables = _dxf_tables()
    blocks = "  0\nSECTION\n  2\nBLOCKS\n  0\nENDSEC"
    entities = "\n".join(["  0\nSECTION\n  2\nENTITIES", *writer.entities, "  0\nENDSEC"])
    return "\n".join([header, tables, blocks, entities, "  0\nEOF"]) + "\n"


__all__ = ["build_plan_dxf"]
