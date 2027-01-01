"""Pure-Python printable SVG blueprints and standalone HTML build packets (ADR 0017 / ADR 0018).

Generates self-contained 1200 x 820 SI architectural SVG sheets (title block, plan view,
cross-section, key dimensions, wall/roof schedule) and ``@media print``-styled HTML build
packets embedding the blueprint, statics/heat summary, BOM & brick schedule, castable batch
sheet, engineering checks, and provenance steps without external processes.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from kilndesigner.v2.bom import V2Bom, bom_from_spec
from kilndesigner.v2.bricks import V2BrickSchedule, bricks_from_spec
from kilndesigner.v2.checks import V2CheckFinding, checks_from_report
from kilndesigner.v2.foundation import FoundationAnalysis, foundation_from_spec
from kilndesigner.v2.geometry import (
    GeometryPreview,
    geometry_preview_from_spec,
    offset_polygon_miter,
)
from kilndesigner.v2.hardware import V2HardwareSizing, hardware_from_spec
from kilndesigner.v2.report import V2Report, design_spec
from kilndesigner.v2.spec import KilnSpec

_SVG_W = 1200
_SVG_H = 820

_LAYER_PALETTE = ("#fde68a", "#fdba74", "#cbd5e1", "#e2e8f0")

_M_TO_IN = 1.0 / 0.0254
_M_TO_FT = 1.0 / 0.3048
_M2_TO_FT2 = _M_TO_FT * _M_TO_FT
_M3_TO_FT3 = _M_TO_FT * _M_TO_FT * _M_TO_FT
_KG_TO_LB = 2.20462262185
_L_TO_GAL = 0.26417205236
_KPA_TO_PSF = 20.885434233


def _fmt_dim_callout(value_m: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        inches = value_m * _M_TO_IN
        if abs(inches) >= 36.0:
            return f"{inches / 12.0:.1f}ft"
        return f"{inches:.1f}in"
    return f"{value_m:.2f}m"


def _fmt_len_table(value_m: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        inches = value_m * _M_TO_IN
        return f"{inches / 12.0:.2f} ft" if abs(inches) >= 36.0 else f"{inches:.1f} in"
    return f"{value_m:.3f} m"


def _fmt_thick_table(value_m: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        return f"{value_m * _M_TO_IN:.2f} in"
    return f"{value_m * 1000.0:.0f} mm"


def _fmt_area_table(value_m2: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        return f"{value_m2 * _M2_TO_FT2:.2f} ft²"
    return f"{value_m2:.2f} m²"


def _fmt_vol_table(value_m3: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        return f"{value_m3 * _M3_TO_FT3:.2f} ft³"
    return f"{value_m3:.3f} m³"


def _fmt_mass_table(value_kg: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        return f"{value_kg * _KG_TO_LB:.1f} lb"
    return f"{value_kg:.1f} kg"


def _fmt_temp_c(value_c: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        return f"{value_c * 9.0 / 5.0 + 32.0:.0f} °F"
    return f"{value_c:.1f} °C"


def _fmt_rate_c_hr(value_c_hr: float, units: Literal["metric", "imperial"]) -> str:
    if units == "imperial":
        return f"{value_c_hr * 1.8:.0f} °F/hr"
    return f"{value_c_hr:.1f} °C/hr"


@dataclass(frozen=True)
class _ViewportTransform:
    scale: float
    cx_world: float
    cy_world: float
    cx_svg: float
    cy_svg: float

    def map_pt(self, x: float, y: float) -> tuple[float, float]:
        sx = self.cx_svg + (x - self.cx_world) * self.scale
        sy = self.cy_svg - (y - self.cy_world) * self.scale
        return sx, sy


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _make_transform(
    bounds: dict[str, float],
    x_key_min: str,
    x_key_max: str,
    y_key_min: str,
    y_key_max: str,
    vx: float,
    vy: float,
    vw: float,
    vh: float,
) -> _ViewportTransform:
    wx0, wx1 = bounds[x_key_min], bounds[x_key_max]
    wy0, wy1 = bounds[y_key_min], bounds[y_key_max]
    dx = max(wx1 - wx0, 0.2)
    dy = max(wy1 - wy0, 0.2)
    scale = min(vw / dx, vh / dy) * 0.88
    return _ViewportTransform(
        scale=scale,
        cx_world=0.5 * (wx0 + wx1),
        cy_world=0.5 * (wy0 + wy1),
        cx_svg=vx + 0.5 * vw,
        cy_svg=vy + 0.5 * vh,
    )


def _pts_attr(pts: Sequence[tuple[float, float]], tf: _ViewportTransform) -> str:
    mapped = [tf.map_pt(x, y) for x, y in pts]
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in mapped)


def _render_dim_line_svg(
    el: list[str],
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    label_txt: str,
    axis: str,
    chosen: bool,
    tf: _ViewportTransform,
) -> None:
    color = "#9a3412" if chosen else "#1d4ed8"
    sx0, sy0 = tf.map_pt(x0, y0)
    sx1, sy1 = tf.map_pt(x1, y1)
    el.append(
        f'<line x1="{sx0:.1f}" y1="{sy0:.1f}" x2="{sx1:.1f}" y2="{sy1:.1f}" '
        f'stroke="{color}" stroke-width="0.9"/>'
    )
    if axis == "h":
        el.append(
            f'<line x1="{sx0:.1f}" y1="{sy0 - 4:.1f}" x2="{sx0:.1f}" y2="{sy0 + 4:.1f}" '
            f'stroke="{color}" stroke-width="0.9"/>'
        )
        el.append(
            f'<line x1="{sx1:.1f}" y1="{sy1 - 4:.1f}" x2="{sx1:.1f}" y2="{sy1 + 4:.1f}" '
            f'stroke="{color}" stroke-width="0.9"/>'
        )
        el.append(
            f'<text x="{0.5 * (sx0 + sx1):.1f}" y="{0.5 * (sy0 + sy1) - 3:.1f}" '
            f'text-anchor="middle" font-size="8" font-weight="600" fill="{color}">'
            f"{_esc(label_txt)}</text>"
        )
    else:
        el.append(
            f'<line x1="{sx0 - 4:.1f}" y1="{sy0:.1f}" x2="{sx0 + 4:.1f}" y2="{sy0:.1f}" '
            f'stroke="{color}" stroke-width="0.9"/>'
        )
        el.append(
            f'<line x1="{sx1 - 4:.1f}" y1="{sy1:.1f}" x2="{sx1 + 4:.1f}" y2="{sy1:.1f}" '
            f'stroke="{color}" stroke-width="0.9"/>'
        )
        el.append(
            f'<text x="{0.5 * (sx0 + sx1) + 4:.1f}" y="{0.5 * (sy0 + sy1) + 3:.1f}" '
            f'font-size="8" font-weight="600" fill="{color}">{_esc(label_txt)}</text>'
        )


def _render_plan_view(
    preview: GeometryPreview, units: Literal["metric", "imperial"] = "metric"
) -> tuple[list[str], str]:
    el: list[str] = [
        '<rect x="20" y="96" width="568" height="404" '
        'fill="#ffffff" stroke="#94a3b8" stroke-width="1"/>',
        '<text x="32" y="116" font-size="13" font-weight="700" '
        'fill="#0f172a">PLAN VIEW (X-Y)</text>',
    ]
    bounds = preview.plan_bounds
    if bounds is None:
        el.append(
            '<text x="304" y="300" text-anchor="middle" font-size="13" fill="#64748b">'
            "No plan geometry available</text>"
        )
        return el, "n/a"

    tf = _make_transform(bounds, "min_x", "max_x", "min_y", "max_y", 36, 132, 536, 344)
    scale_ratio = max(1, round(1000.0 / max(tf.scale, 1e-3)))
    scale_label = (
        f"~1:{scale_ratio} (US in/ft)" if units == "imperial" else f"~1:{scale_ratio} (SI m)"
    )

    for sub in preview.substructures:
        if sub.kind in ("car-deck", "car-frame", "rail", "pedestal", "pier"):
            x0, y0 = tf.map_pt(sub.x_min, sub.y_max)
            x1, y1 = tf.map_pt(sub.x_max, sub.y_min)
            fill_s = "#64748b" if sub.kind in ("car-frame", "rail") else "#cbd5e1"
            el.append(
                f'<rect x="{min(x0, x1):.1f}" y="{min(y0, y1):.1f}" '
                f'width="{max(2.0, abs(x1 - x0)):.1f}" height="{max(2.0, abs(y1 - y0)):.1f}" '
                f'fill="{fill_s}" fill-opacity="0.45" stroke="#475569" stroke-width="0.8"/>'
            )

    for ch in preview.chambers:
        has_asym = (
            abs(ch.wall_front_m - ch.wall_back_m) > 1e-4
            or abs(ch.wall_left_m - ch.wall_right_m) > 1e-4
            or abs(ch.wall_front_m - ch.wall_left_m) > 1e-4
        )
        if has_asym and ch.plan not in ("circle", "polygon", "outline"):
            ox0, oy0 = tf.map_pt(ch.x_min - ch.wall_front_m, ch.y_max + ch.wall_left_m)
            ox1, oy1 = tf.map_pt(ch.x_max + ch.wall_back_m, ch.y_min - ch.wall_right_m)
            el.append(
                f'<rect x="{min(ox0, ox1):.1f}" y="{min(oy0, oy1):.1f}" '
                f'width="{max(2.0, abs(ox1 - ox0)):.1f}" height="{max(2.0, abs(oy1 - oy0)):.1f}" '
                'fill="url(#hatch-brick)" stroke="#475569" stroke-width="1"/>'
            )
        else:
            cum_t = ch.wall_thickness_m
            for idx, layer in enumerate(reversed(ch.wall_layers)):
                fill = (
                    "url(#hatch-brick)" if idx == 0 else _LAYER_PALETTE[idx % len(_LAYER_PALETTE)]
                )
                if ch.plan == "circle" and ch.diameter_m is not None:
                    cx_s, cy_s = tf.map_pt(0.5 * (ch.x_min + ch.x_max), 0.5 * (ch.y_min + ch.y_max))
                    rad_px = (0.5 * ch.diameter_m + cum_t) * tf.scale
                    el.append(
                        f'<circle cx="{cx_s:.1f}" cy="{cy_s:.1f}" r="{rad_px:.1f}" '
                        f'fill="{fill}" stroke="#475569" stroke-width="1"/>'
                    )
                else:
                    outer = offset_polygon_miter(ch.polygon, cum_t)
                    el.append(
                        f'<polygon points="{_pts_attr(outer, tf)}" fill="{fill}" '
                        'stroke="#475569" stroke-width="1"/>'
                    )
                cum_t -= layer.thickness_m

        el.append(
            f'<polygon points="{_pts_attr(ch.polygon, tf)}" fill="#fff7ed" '
            'stroke="#0f172a" stroke-width="1.8"/>'
        )
        cx_s, cy_s = tf.map_pt(0.5 * (ch.x_min + ch.x_max), 0.5 * (ch.y_min + ch.y_max))
        el.append(
            f'<text x="{cx_s:.1f}" y="{cy_s:.1f}" text-anchor="middle" '
            f'font-size="11" font-weight="600" fill="#0f172a">{_esc(ch.name)}</text>'
        )

    for w in preview.walls:
        wx0, wy0 = tf.map_pt(w.x_min, w.y_max)
        wx1, wy1 = tf.map_pt(w.x_max, w.y_min)
        stroke_c = "#9a3412" if w.chosen else "#334155"
        el.append(
            f'<rect x="{min(wx0, wx1):.1f}" y="{min(wy0, wy1):.1f}" '
            f'width="{max(2.0, abs(wx1 - wx0)):.1f}" height="{max(2.0, abs(wy1 - wy0)):.1f}" '
            f'fill="url(#hatch-brick)" stroke="{stroke_c}" stroke-width="1.2"/>'
        )

    for st in preview.settings:
        sx0, sy0 = tf.map_pt(st.x_min, st.y_max)
        sx1, sy1 = tf.map_pt(st.x_max, st.y_min)
        el.append(
            f'<rect x="{min(sx0, sx1):.1f}" y="{min(sy0, sy1):.1f}" '
            f'width="{max(2.0, abs(sx1 - sx0)):.1f}" height="{max(2.0, abs(sy1 - sy0)):.1f}" '
            'fill="#dcfce7" fill-opacity="0.35" stroke="#15803d" stroke-width="1.1" '
            'stroke-dasharray="4,2"/>'
        )

    for fb in preview.fireboxes:
        if fb.polygon and fb.wall_thickness_m > 0.0 and fb.lies != "inside":
            outer_fb = offset_polygon_miter(fb.polygon, fb.wall_thickness_m)
            el.append(
                f'<polygon points="{_pts_attr(outer_fb, tf)}" fill="url(#hatch-brick)" '
                'stroke="#9a3412" stroke-width="1.2"/>'
            )
            el.append(
                f'<polygon points="{_pts_attr(fb.polygon, tf)}" fill="#ffedd5" '
                'stroke="#ea580c" stroke-width="1.3"/>'
            )
        elif fb.polygon:
            el.append(
                f'<polygon points="{_pts_attr(fb.polygon, tf)}" fill="#ffedd5" '
                'fill-opacity="0.85" stroke="#ea580c" stroke-width="1.3" stroke-dasharray="4,2"/>'
            )
        else:
            x0, y0 = tf.map_pt(fb.x_min, fb.y_max)
            x1, y1 = tf.map_pt(fb.x_max, fb.y_min)
            el.append(
                f'<rect x="{min(x0, x1):.1f}" y="{min(y0, y1):.1f}" '
                f'width="{max(2.0, abs(x1 - x0)):.1f}" height="{max(2.0, abs(y1 - y0)):.1f}" '
                'fill="#ffedd5" fill-opacity="0.8" stroke="#ea580c" '
                'stroke-width="1.4" stroke-dasharray="4,2"/>'
            )
        fcx, fcy = tf.map_pt(0.5 * (fb.x_min + fb.x_max), 0.5 * (fb.y_min + fb.y_max))
        el.append(
            f'<text x="{fcx:.1f}" y="{fcy + 4:.1f}" text-anchor="middle" '
            f'font-size="9" fill="#9a3412">{_esc(fb.name)}</text>'
        )

    for bw in preview.bag_walls:
        x0, y0 = tf.map_pt(bw.x_min, bw.y_max)
        x1, y1 = tf.map_pt(bw.x_max, bw.y_min)
        el.append(
            f'<rect x="{min(x0, x1):.1f}" y="{min(y0, y1):.1f}" '
            f'width="{max(2.0, abs(x1 - x0)):.1f}" height="{max(2.0, abs(y1 - y0)):.1f}" '
            'fill="#475569" fill-opacity="0.7" stroke="#1e293b" stroke-width="1"/>'
        )

    for chm in preview.chimneys:
        if chm.x_centre is None or chm.y_centre is None:
            continue
        cx_s, cy_s = tf.map_pt(chm.x_centre, chm.y_centre)
        wt_px = max(2.0, chm.wall_thickness_m * tf.scale)
        if chm.shape == "circle" and chm.diameter_m is not None:
            r_px = max(3.0, 0.5 * chm.diameter_m * tf.scale)
            el.append(
                f'<circle cx="{cx_s:.1f}" cy="{cy_s:.1f}" r="{r_px + wt_px:.1f}" '
                'fill="url(#hatch-brick)" stroke="#334155" stroke-width="1.2"/>'
            )
            el.append(
                f'<circle cx="{cx_s:.1f}" cy="{cy_s:.1f}" r="{r_px:.1f}" '
                'fill="#ffffff" stroke="#0f172a" stroke-width="1.2"/>'
            )
        else:
            dx = (chm.depth_m or chm.diameter_m or 0.3) * tf.scale
            dy = (chm.width_m or chm.diameter_m or 0.3) * tf.scale
            el.append(
                f'<rect x="{cx_s - 0.5 * dx - wt_px:.1f}" y="{cy_s - 0.5 * dy - wt_px:.1f}" '
                f'width="{dx + 2.0 * wt_px:.1f}" height="{dy + 2.0 * wt_px:.1f}" '
                'fill="url(#hatch-brick)" stroke="#334155" stroke-width="1.2"/>'
            )
            el.append(
                f'<rect x="{cx_s - 0.5 * dx:.1f}" y="{cy_s - 0.5 * dy:.1f}" '
                f'width="{max(2.0, dx):.1f}" height="{max(2.0, dy):.1f}" '
                'fill="#ffffff" stroke="#0f172a" stroke-width="1.2"/>'
            )
            if chm.flue_count is not None and chm.flue_count > 1:
                for k_f in range(1, chm.flue_count):
                    fy = cy_s - 0.5 * dy + (k_f * dy) / chm.flue_count
                    el.append(
                        f'<line x1="{cx_s - 0.5 * dx:.1f}" y1="{fy:.1f}" '
                        f'x2="{cx_s + 0.5 * dx:.1f}" y2="{fy:.1f}" '
                        'stroke="#334155" stroke-width="1"/>'
                    )
        el.append(
            f'<text x="{cx_s:.1f}" y="{cy_s - 10:.1f}" text-anchor="middle" '
            f'font-size="9" fill="#1e293b">{_esc(chm.name)}</text>'
        )

    for fl in preview.flues:
        if None not in (fl.x_min, fl.x_max, fl.y_min, fl.y_max):
            fx0, fy0 = tf.map_pt(fl.x_min, fl.y_max)  # type: ignore[arg-type]
            fx1, fy1 = tf.map_pt(fl.x_max, fl.y_min)  # type: ignore[arg-type]
            el.append(
                f'<rect x="{min(fx0, fx1):.1f}" y="{min(fy0, fy1):.1f}" '
                f'width="{max(2.0, abs(fx1 - fx0)):.1f}" height="{max(2.0, abs(fy1 - fy0)):.1f}" '
                'fill="#ffffff" stroke="#0284c7" stroke-width="1" stroke-dasharray="3,2"/>'
            )

    for op in preview.openings:
        if op.x_centre is None or op.y_centre is None:
            continue
        ow = op.width_m or op.diameter_m or 0.2
        wt = max(op.wall_thickness_m, 0.08)
        if op.face in ("left", "right", "roof"):
            dx, dy = ow, wt
        else:
            dx, dy = wt, ow
        ox0, oy0 = tf.map_pt(op.x_centre - 0.5 * dx, op.y_centre + 0.5 * dy)
        ox1, oy1 = tf.map_pt(op.x_centre + 0.5 * dx, op.y_centre - 0.5 * dy)
        el.append(
            f'<rect x="{min(ox0, ox1):.1f}" y="{min(oy0, oy1):.1f}" '
            f'width="{max(2.0, abs(ox1 - ox0)):.1f}" height="{max(2.0, abs(oy1 - oy0)):.1f}" '
            'fill="#ffffff" stroke="#b45309" stroke-width="1.2"/>'
        )

    for d in preview.dimensions:
        if (
            d.view == "plan"
            and d.x0 is not None
            and d.x1 is not None
            and d.y0 is not None
            and d.y1 is not None
            and d.axis is not None
        ):
            lbl = f"{_fmt_dim_callout(d.value_m, units)}{'*' if d.chosen else ''}"
            _render_dim_line_svg(el, d.x0, d.y0, d.x1, d.y1, lbl, d.axis, d.chosen, tf)

    return el, scale_label


def _render_section_view(
    preview: GeometryPreview, units: Literal["metric", "imperial"] = "metric"
) -> tuple[list[str], str]:
    el: list[str] = [
        '<rect x="602" y="96" width="578" height="404" '
        'fill="#ffffff" stroke="#94a3b8" stroke-width="1"/>',
        '<text x="614" y="116" font-size="13" font-weight="700" '
        'fill="#0f172a">CROSS-SECTION (X-Z)</text>',
    ]
    bounds = preview.section_bounds
    if bounds is None:
        el.append(
            '<text x="891" y="300" text-anchor="middle" font-size="13" fill="#64748b">'
            "No section geometry available</text>"
        )
        return el, "n/a"

    tf = _make_transform(bounds, "min_x", "max_x", "min_z", "max_z", 618, 132, 546, 344)
    scale_ratio = max(1, round(1000.0 / max(tf.scale, 1e-3)))
    scale_label = (
        f"~1:{scale_ratio} (US in/ft)" if units == "imperial" else f"~1:{scale_ratio} (SI m)"
    )

    # Earth / Hillside substructures and floor datum
    for sub in preview.substructures:
        if sub.kind == "hillside" and len(sub.polygon_xz) >= 3:
            el.append(
                f'<polygon points="{_pts_attr(sub.polygon_xz, tf)}" '
                'fill="url(#hatch-earth)" stroke="#78716c" stroke-width="1"/>'
            )

    if len(preview.ground_profile) >= 2:
        el.append(
            f'<polyline points="{_pts_attr(preview.ground_profile, tf)}" '
            'fill="none" stroke="#57534e" stroke-width="1.4" stroke-dasharray="5,3"/>'
        )
    else:
        _, z0_svg = tf.map_pt(bounds["min_x"], 0.0)
        if 128.0 <= z0_svg <= 488.0:
            el.append(
                f'<line x1="618" y1="{z0_svg:.1f}" x2="1164" y2="{z0_svg:.1f}" '
                'stroke="#94a3b8" stroke-width="1" stroke-dasharray="6,3"/>'
            )

    for sub in preview.substructures:
        if sub.kind == "hillside":
            continue
        if len(sub.polygon_xz) >= 3:
            el.append(
                f'<polygon points="{_pts_attr(sub.polygon_xz, tf)}" '
                'fill="url(#hatch-brick)" stroke="#475569" stroke-width="1"/>'
            )
        else:
            sx0, sz0 = tf.map_pt(sub.x_min, sub.z_max)
            sx1, sz1 = tf.map_pt(sub.x_max, sub.z_min)
            fill_s = (
                "#475569"
                if sub.kind in ("car-frame", "rail")
                else ("url(#hatch-brick)" if sub.kind in ("floor", "car-deck") else "#cbd5e1")
            )
            el.append(
                f'<rect x="{min(sx0, sx1):.1f}" y="{min(sz0, sz1):.1f}" '
                f'width="{max(2.0, abs(sx1 - sx0)):.1f}" height="{max(2.0, abs(sz1 - sz0)):.1f}" '
                f'fill="{fill_s}" stroke="#334155" stroke-width="0.9"/>'
            )

    for ch in preview.chambers:
        z_top = ch.spandrel_top_z or ch.z_top or ch.z_floor
        if z_top > ch.z_floor:
            if ch.wall_front_m > 0.0:
                fx0, fz0 = tf.map_pt(ch.x_min - ch.wall_front_m, z_top)
                fx1, fz1 = tf.map_pt(ch.x_min, ch.z_floor)
                el.append(
                    f'<rect x="{min(fx0, fx1):.1f}" y="{min(fz0, fz1):.1f}" '
                    f'width="{max(1.5, abs(fx1 - fx0)):.1f}" '
                    f'height="{max(2.0, abs(fz1 - fz0)):.1f}" '
                    'fill="url(#hatch-brick)" stroke="#475569" stroke-width="1"/>'
                )
            if ch.wall_back_m > 0.0:
                bx0, bz0 = tf.map_pt(ch.x_max, z_top)
                bx1, bz1 = tf.map_pt(ch.x_max + ch.wall_back_m, ch.z_floor)
                el.append(
                    f'<rect x="{min(bx0, bx1):.1f}" y="{min(bz0, bz1):.1f}" '
                    f'width="{max(1.5, abs(bx1 - bx0)):.1f}" '
                    f'height="{max(2.0, abs(bz1 - bz0)):.1f}" '
                    'fill="url(#hatch-brick)" stroke="#475569" stroke-width="1"/>'
                )
            cx0, cz0 = tf.map_pt(ch.x_min, ch.z_top or ch.z_floor)
            cx1, cz1 = tf.map_pt(ch.x_max, ch.z_floor)
            el.append(
                f'<rect x="{min(cx0, cx1):.1f}" y="{min(cz0, cz1):.1f}" '
                f'width="{max(2.0, abs(cx1 - cx0)):.1f}" height="{max(2.0, abs(cz1 - cz0)):.1f}" '
                'fill="#fff7ed" stroke="#0f172a" stroke-width="1.3"/>'
            )

    for w in preview.walls:
        wx0, wz0 = tf.map_pt(w.x_min, w.z_top)
        wx1, wz1 = tf.map_pt(w.x_max, w.z_foot)
        stroke_c = "#9a3412" if w.chosen else "#334155"
        el.append(
            f'<rect x="{min(wx0, wx1):.1f}" y="{min(wz0, wz1):.1f}" '
            f'width="{max(2.0, abs(wx1 - wx0)):.1f}" height="{max(2.0, abs(wz1 - wz0)):.1f}" '
            f'fill="url(#hatch-brick)" stroke="{stroke_c}" stroke-width="1.2"/>'
        )

    for bw in preview.bag_walls:
        if bw.z_foot is not None and bw.z_top is not None and bw.z_top > bw.z_foot:
            bx0, bz0 = tf.map_pt(bw.x_min, bw.z_top)
            bx1, bz1 = tf.map_pt(bw.x_max, bw.z_foot)
            el.append(
                f'<rect x="{min(bx0, bx1):.1f}" y="{min(bz0, bz1):.1f}" '
                f'width="{max(2.0, abs(bx1 - bx0)):.1f}" height="{max(2.0, abs(bz1 - bz0)):.1f}" '
                'fill="#64748b" stroke="#1e293b" stroke-width="1"/>'
            )

    for fb in preview.fireboxes:
        if fb.z_floor is not None and fb.z_top is not None and fb.z_top > fb.z_floor:
            if fb.wall_thickness_m > 0.0 and fb.lies != "inside":
                wt = fb.wall_thickness_m
                oz0 = fb.wall_z_top or fb.z_top
                fx0, fz0 = tf.map_pt(fb.x_min - wt, oz0)
                fx1, fz1 = tf.map_pt(fb.x_max + wt, fb.z_floor)
                el.append(
                    f'<rect x="{min(fx0, fx1):.1f}" y="{min(fz0, fz1):.1f}" '
                    f'width="{max(2.0, abs(fx1 - fx0)):.1f}" '
                    f'height="{max(2.0, abs(fz1 - fz0)):.1f}" '
                    'fill="url(#hatch-brick)" stroke="#9a3412" stroke-width="1"/>'
                )
            ix0, iz0 = tf.map_pt(fb.x_min, fb.z_top)
            ix1, iz1 = tf.map_pt(fb.x_max, fb.z_floor)
            el.append(
                f'<rect x="{min(ix0, ix1):.1f}" y="{min(iz0, iz1):.1f}" '
                f'width="{max(2.0, abs(ix1 - ix0)):.1f}" height="{max(2.0, abs(iz1 - iz0)):.1f}" '
                'fill="#ffedd5" stroke="#ea580c" stroke-width="1.2"/>'
            )
            if len(fb.roof_intrados) >= 2 and len(fb.roof_extrados) >= 2:
                rf_ring = (*fb.roof_intrados, *reversed(fb.roof_extrados))
                el.append(
                    f'<polygon points="{_pts_attr(rf_ring, tf)}" fill="#cbd5e1" '
                    'stroke="#9a3412" stroke-width="1.2"/>'
                )
            if fb.grate_z is not None:
                gx0, gz = tf.map_pt(fb.x_min, fb.grate_z)
                gx1, _ = tf.map_pt(fb.x_max, fb.grate_z)
                el.append(
                    f'<line x1="{gx0:.1f}" y1="{gz:.1f}" x2="{gx1:.1f}" y2="{gz:.1f}" '
                    'stroke="#7c2d12" stroke-width="1.5" stroke-dasharray="4,2"/>'
                )

    for st in preview.settings:
        sx0, sz0 = tf.map_pt(st.x_min, st.z_top)
        sx1, sz1 = tf.map_pt(st.x_max, st.z_foot)
        el.append(
            f'<rect x="{min(sx0, sx1):.1f}" y="{min(sz0, sz1):.1f}" '
            f'width="{max(2.0, abs(sx1 - sx0)):.1f}" height="{max(2.0, abs(sz1 - sz0)):.1f}" '
            'fill="#dcfce7" fill-opacity="0.35" stroke="#15803d" stroke-width="1.1" '
            'stroke-dasharray="4,2"/>'
        )

    for rf in preview.roofs:
        if len(rf.intrados) >= 2 and len(rf.extrados) >= 2:
            ring_pts = (*rf.intrados, *reversed(rf.extrados))
            el.append(
                f'<polygon points="{_pts_attr(ring_pts, tf)}" fill="url(#hatch-brick)" '
                'stroke="#0f172a" stroke-width="1.6"/>'
            )
            mid_x, mid_z = rf.extrados[len(rf.extrados) // 2]
            lx, lz = tf.map_pt(mid_x, mid_z)
            el.append(
                f'<text x="{lx:.1f}" y="{max(134.0, lz - 6):.1f}" text-anchor="middle" '
                f'font-size="10" font-weight="600" fill="#0f172a">{_esc(rf.name)}</text>'
            )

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
            outer_pts = (
                (chm.x_centre - bot_hw - wt, chm.z_foot),
                (chm.x_centre + bot_hw + wt, chm.z_foot),
                (chm.x_centre + top_hw + wt, chm.z_top),
                (chm.x_centre - top_hw - wt, chm.z_top),
            )
            inner_pts = (
                (chm.x_centre - bot_hw, chm.z_foot),
                (chm.x_centre + bot_hw, chm.z_foot),
                (chm.x_centre + top_hw, chm.z_top),
                (chm.x_centre - top_hw, chm.z_top),
            )
            el.append(
                f'<polygon points="{_pts_attr(outer_pts, tf)}" '
                'fill="url(#hatch-brick)" stroke="#334155" stroke-width="1.3"/>'
            )
            el.append(
                f'<polygon points="{_pts_attr(inner_pts, tf)}" '
                'fill="#ffffff" stroke="#334155" stroke-width="0.9"/>'
            )
            if chm.has_cap:
                cx0, cz0 = tf.map_pt(chm.x_centre - top_hw - wt * 1.4, chm.z_top + 0.08)
                cx1, cz1 = tf.map_pt(chm.x_centre + top_hw + wt * 1.4, chm.z_top + 0.04)
                el.append(
                    f'<rect x="{min(cx0, cx1):.1f}" y="{min(cz0, cz1):.1f}" '
                    f'width="{max(4.0, abs(cx1 - cx0)):.1f}" '
                    f'height="{max(2.0, abs(cz1 - cz0)):.1f}" '
                    'fill="#334155"/>'
                )

    for fl in preview.flues:
        if (
            fl.x_min is not None
            and fl.x_max is not None
            and fl.z_floor is not None
            and fl.z_top is not None
            and fl.z_top > fl.z_floor
        ):
            fx0, fz0 = tf.map_pt(fl.x_min, fl.z_top)
            fx1, fz1 = tf.map_pt(fl.x_max, fl.z_floor)
            el.append(
                f'<rect x="{min(fx0, fx1):.1f}" y="{min(fz0, fz1):.1f}" '
                f'width="{max(2.0, abs(fx1 - fx0)):.1f}" height="{max(2.0, abs(fz1 - fz0)):.1f}" '
                'fill="#ffffff" stroke="#0284c7" stroke-width="1" stroke-dasharray="3,2"/>'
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
            ox0, oz0 = tf.map_pt(op.x_centre - 0.5 * ox_span, op.z_top)
            ox1, oz1 = tf.map_pt(op.x_centre + 0.5 * ox_span, op.z_foot)
            if op.in_section:
                el.append(
                    f'<rect x="{min(ox0, ox1):.1f}" y="{min(oz0, oz1):.1f}" '
                    f'width="{max(2.0, abs(ox1 - ox0)):.1f}" '
                    f'height="{max(2.0, abs(oz1 - oz0)):.1f}" '
                    'fill="#fff7ed" stroke="#b45309" stroke-width="1.2"/>'
                )
            else:
                el.append(
                    f'<rect x="{min(ox0, ox1):.1f}" y="{min(oz0, oz1):.1f}" '
                    f'width="{max(2.0, abs(ox1 - ox0)):.1f}" '
                    f'height="{max(2.0, abs(oz1 - oz0)):.1f}" '
                    'fill="none" stroke="#92400e" stroke-width="1" stroke-dasharray="3,2"/>'
                )

    # Flame / draft flow arrow along chambers
    flow_pts: list[tuple[float, float]] = []
    for fb in preview.fireboxes:
        if fb.z_floor is not None and fb.z_top is not None:
            fb_zm = fb.z_floor + 0.55 * (fb.z_top - fb.z_floor)
            flow_pts.append((0.5 * (fb.x_min + fb.x_max), fb_zm))
    for ch in sorted(preview.chambers, key=lambda c: c.x_min):
        ch_zt = ch.z_top or (ch.z_floor + 0.8)
        flow_pts.append((0.5 * (ch.x_min + ch.x_max), ch.z_floor + 0.65 * (ch_zt - ch.z_floor)))
    for chm in preview.chimneys:
        if chm.x_centre is not None and chm.z_foot is not None and chm.z_top is not None:
            flow_pts.append((chm.x_centre, chm.z_foot + 0.2 * (chm.z_top - chm.z_foot)))
            flow_pts.append((chm.x_centre, chm.z_top - 0.1 * (chm.z_top - chm.z_foot)))
    if len(flow_pts) >= 2:
        el.append(
            f'<polyline points="{_pts_attr(flow_pts, tf)}" fill="none" stroke="#ea580c" '
            'stroke-opacity="0.7" stroke-width="1.4" stroke-dasharray="5,3" '
            'marker-end="url(#flow-arrow)"/>'
        )

    for d in preview.dimensions:
        if (
            d.view == "section"
            and d.x0 is not None
            and d.x1 is not None
            and d.y0 is not None
            and d.y1 is not None
            and d.axis is not None
        ):
            lbl = f"{_fmt_dim_callout(d.value_m, units)}{'*' if d.chosen else ''}"
            _render_dim_line_svg(el, d.x0, d.y0, d.x1, d.y1, lbl, d.axis, d.chosen, tf)

    return el, scale_label


def _render_dimensions_panel(
    preview: GeometryPreview, units: Literal["metric", "imperial"] = "metric"
) -> list[str]:
    is_imp = units == "imperial"
    el: list[str] = [
        '<rect x="20" y="512" width="568" height="288" '
        'fill="#ffffff" stroke="#94a3b8" stroke-width="1"/>',
        f'<text x="32" y="534" font-size="13" font-weight="700" '
        f'fill="#0f172a">KEY DIMENSIONS ({"US" if is_imp else "SI"})</text>',
        '<line x1="32" y1="542" x2="576" y2="542" stroke="#cbd5e1" stroke-width="1"/>',
        '<text x="34" y="558" font-size="11" font-weight="700" fill="#475569">Feature</text>',
        f'<text x="340" y="558" font-size="11" font-weight="700" fill="#475569">'
        f"{'Inches (in)' if is_imp else 'SI (m)'}</text>",
        f'<text x="440" y="558" font-size="11" font-weight="700" fill="#475569">'
        f"{'Feet (ft)' if is_imp else 'Millimetres'}</text>",
        '<text x="530" y="558" font-size="11" font-weight="700" fill="#475569">View</text>',
    ]
    if not preview.dimensions:
        el.append(
            '<text x="304" y="650" text-anchor="middle" font-size="12" fill="#64748b">'
            "No resolved dimensions</text>"
        )
        return el

    max_rows = 10
    for idx, dim in enumerate(preview.dimensions[:max_rows]):
        y = 580 + idx * 21
        el.append(
            f'<text x="34" y="{y}" font-size="11" fill="#0f172a">{_esc(dim.label[:40])}</text>'
        )
        if is_imp:
            el.append(
                f'<text x="340" y="{y}" font-size="11" fill="#0f172a">'
                f"{dim.value_m * _M_TO_IN:.2f} in</text>"
            )
            el.append(
                f'<text x="440" y="{y}" font-size="11" fill="#334155">'
                f"{dim.value_m * _M_TO_FT:.2f} ft</text>"
            )
        else:
            el.append(
                f'<text x="340" y="{y}" font-size="11" fill="#0f172a">{dim.value_m:.3f} m</text>'
            )
            el.append(
                f'<text x="440" y="{y}" font-size="11" fill="#334155">'
                f"{dim.value_m * 1000.0:.0f} mm</text>"
            )
        el.append(f'<text x="530" y="{y}" font-size="11" fill="#475569">{_esc(dim.view)}</text>')

    if len(preview.dimensions) > max_rows:
        el.append(
            f'<text x="34" y="792" font-size="10" fill="#64748b">'
            f"+ {len(preview.dimensions) - max_rows} additional dimensions</text>"
        )
    return el


def _render_schedule_panel(
    bom: V2Bom, units: Literal["metric", "imperial"] = "metric"
) -> list[str]:
    is_imp = units == "imperial"
    el: list[str] = [
        '<rect x="602" y="512" width="578" height="288" '
        'fill="#ffffff" stroke="#94a3b8" stroke-width="1"/>',
        '<text x="614" y="534" font-size="13" font-weight="700" '
        'fill="#0f172a">WALL &amp; ROOF SCHEDULE</text>',
        '<line x1="614" y1="542" x2="1168" y2="542" stroke="#cbd5e1" stroke-width="1"/>',
        '<text x="616" y="558" font-size="11" font-weight="700" fill="#475569">Part</text>',
        '<text x="795" y="558" font-size="11" font-weight="700" fill="#475569">Material</text>',
        '<text x="995" y="558" font-size="11" font-weight="700" fill="#475569">Thick</text>',
        '<text x="1060" y="558" font-size="11" font-weight="700" fill="#475569">Area</text>',
        '<text x="1120" y="558" font-size="11" font-weight="700" fill="#475569">Qty</text>',
    ]
    if not bom.items:
        el.append(
            '<text x="891" y="650" text-anchor="middle" font-size="12" fill="#64748b">'
            "No quantified lining layers</text>"
        )
        return el

    max_rows = 10
    for idx, item in enumerate(bom.items[:max_rows]):
        y = 580 + idx * 21
        if item.bricks_with_waste > 0:
            qty_txt = f"{item.bricks_with_waste} brk"
        elif item.fibre_rolls is not None:
            qty_txt = f"{item.fibre_rolls} roll"
        else:
            qty_txt = (
                f"{item.volume_m3 * _M3_TO_FT3:.2f} ft3" if is_imp else f"{item.volume_m3:.2f} m3"
            )
        el.append(
            f'<text x="616" y="{y}" font-size="10.5" fill="#0f172a">{_esc(item.part[:26])}</text>'
        )
        el.append(
            f'<text x="795" y="{y}" font-size="10.5" fill="#1e293b">'
            f"{_esc(item.material[:26])}</text>"
        )
        el.append(
            f'<text x="995" y="{y}" font-size="10.5" fill="#334155">'
            f"{_esc(_fmt_thick_table(item.thickness_m, units))}</text>"
        )
        el.append(
            f'<text x="1060" y="{y}" font-size="10.5" fill="#334155">'
            f"{_esc(_fmt_area_table(item.area_m2, units))}</text>"
        )
        el.append(f'<text x="1120" y="{y}" font-size="10.5" fill="#0f172a">{_esc(qty_txt)}</text>')

    if len(bom.items) > max_rows:
        el.append(
            f'<text x="616" y="792" font-size="10" fill="#64748b">'
            f"+ {len(bom.items) - max_rows} more BOM items in full schedule</text>"
        )
    return el


def build_plan_svg(
    spec: KilnSpec,
    preview: GeometryPreview | None = None,
    bom: V2Bom | None = None,
    *,
    choices: Sequence[Any] = (),
    units: Literal["metric", "imperial"] = "metric",
) -> str:
    """Build a self-contained 1200 x 820 blueprint SVG for a ``KilnSpec``."""
    geom = preview if preview is not None else geometry_preview_from_spec(spec, choices=choices)
    bom_data = bom if bom is not None else bom_from_spec(spec, preview=geom)

    plan_el, plan_scale = _render_plan_view(geom, units=units)
    sec_el, sec_scale = _render_section_view(geom, units=units)
    dim_el = _render_dimensions_panel(geom, units=units)
    sched_el = _render_schedule_panel(bom_data, units=units)

    prov_txt = (
        f"  |  * {len(geom.chosen_summary)} unprinted part(s) completed in amber"
        if geom.chosen_summary
        else ""
    )
    units_label = "US (in, ft, lb)" if units == "imperial" else "SI (m, mm, kg)"
    mass_txt = _fmt_mass_table(bom_data.total_mass_kg, units)
    vol_txt = _fmt_vol_table(bom_data.total_volume_m3, units)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_SVG_W} {_SVG_H}" '
        f'width="{_SVG_W}" height="{_SVG_H}" '
        'font-family="ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif">',
        "<defs>"
        '<pattern id="hatch-brick" width="8" height="8" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)">'
        '<rect width="8" height="8" fill="#e2e8f0"/>'
        '<line x1="0" y1="0" x2="0" y2="8" stroke="#64748b" stroke-width="1.2"/>'
        "</pattern>"
        '<pattern id="hatch-earth" width="10" height="10" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(-30)">'
        '<rect width="10" height="10" fill="#d6d3d1"/>'
        '<line x1="0" y1="0" x2="0" y2="10" stroke="#78716c" stroke-width="1.1"/>'
        "</pattern>"
        '<marker id="flow-arrow" viewBox="0 0 10 10" refX="7" refY="5" '
        'markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
        '<path d="M 0 1 L 8 5 L 0 9 z" fill="#ea580c"/>'
        "</marker>"
        "</defs>",
        '<rect x="0" y="0" width="1200" height="820" fill="#f8fafc"/>',
        '<rect x="10" y="10" width="1180" height="800" '
        'fill="none" stroke="#1e293b" stroke-width="2"/>',
        # Title Block
        '<rect x="20" y="20" width="1160" height="64" '
        'fill="#ffffff" stroke="#1e293b" stroke-width="1.5"/>',
        f'<text x="34" y="45" font-size="18" font-weight="700" '
        f'fill="#0f172a">{_esc(spec.name)}</text>',
        f'<text x="34" y="68" font-size="12" fill="#475569">'
        f"ID: {_esc(spec.id)}  |  Mode: {_esc(spec.mode)}  |  Units: {units_label}"
        f"{_esc(prov_txt)}</text>",
        f'<text x="1166" y="44" text-anchor="end" font-size="11.5" '
        f'font-weight="600" fill="#0f172a">'
        f"Plan {_esc(plan_scale)}  |  Section {_esc(sec_scale)}</text>",
        f'<text x="1166" y="68" text-anchor="end" font-size="11.5" fill="#334155">'
        f"Bricks (+10%): {bom_data.total_bricks_with_waste}  |  "
        f"Mass: {_esc(mass_txt)}  |  "
        f"Volume: {_esc(vol_txt)}</text>",
        *plan_el,
        *sec_el,
        *dim_el,
        *sched_el,
        "</svg>",
    ]
    return "\n".join(lines)


def _format_statics_section(report: V2Report) -> str:
    if report.statics is None:
        return '<p class="muted">Statics unmodelled for this specification.</p>'
    status = (
        "PASS (all states stand)"
        if report.statics.all_stand is True
        else ("FAIL" if report.statics.all_stand is False else "INCOMPLETE / UNMODELLED")
    )
    states = ", ".join(
        f"{_esc(k)}: {'stand' if v is True else ('FAIL' if v is False else 'unknown')}"
        for k, v in report.statics.stands.items()
    )
    metrics = "".join(
        f"<tr><td>{_esc(k)}</td><td>{v:.2f}</td>"
        f"<td>{_esc(report.statics.units.get(k, ''))}</td></tr>"
        for k, v in report.statics.numbers.items()
    )
    return (
        f"<p><strong>Kind:</strong> {_esc(report.statics.kind)} &nbsp;|&nbsp; "
        f"<strong>Outcome:</strong> {_esc(status)} &nbsp;|&nbsp; "
        f"<strong>States:</strong> {states or 'none'}</p>"
        + (
            f"<table><thead><tr><th>Metric</th><th>Value</th><th>Unit</th></tr></thead><tbody>{metrics}</tbody></table>"
            if metrics
            else ""
        )
    )


def _format_heat_section(report: V2Report) -> str:
    if report.heat is None:
        return '<p class="muted">Thermal model unmodelled for this specification.</p>'
    rows = [
        f"<tr><td>{_esc(k)}</td><td>{v:.4g}</td><td>{_esc(report.heat.units.get(k, ''))}</td></tr>"
        for k, v in report.heat.numbers.items()
    ]
    for k, b in report.heat.bands.items():
        rows.append(
            f"<tr><td>{_esc(k)}</td><td>{b.lo:.3g} – {b.hi:.3g}"
            f"{f' (nom {b.nominal:.3g})' if b.nominal is not None else ''}"
            f"</td><td>{_esc(report.heat.units.get(k, ''))}</td></tr>"
        )
    comp_txt = (
        "Completed"
        if report.heat.completed is True
        else ("Incomplete" if report.heat.completed is False else "Partial / Unfired")
    )
    return (
        f"<p><strong>Fuel / Kind:</strong> {_esc(report.heat.kind)} &nbsp;|&nbsp; "
        f"<strong>Status:</strong> {_esc(comp_txt)} &nbsp;|&nbsp; "
        f"<strong>Note:</strong> {_esc(report.heat.message)}</p>"
        + (
            f"<table><thead><tr><th>Metric</th><th>Value</th><th>Unit</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
            if rows
            else ""
        )
    )


def _format_hardware_section(hardware: V2HardwareSizing) -> str:
    cards: list[str] = []

    if hardware.steel is not None:
        st = hardware.steel
        rows = [
            f"<tr><td>Restraint Kind</td><td>{_esc(st.restraint_kind)}</td></tr>",
            f"<tr><td>Design Thrust</td><td>{st.thrust_n_per_m:.1f} N/m</td></tr>",
        ]
        if st.buckstay_section is not None:
            rows.append(
                f"<tr><td>Buckstays</td><td>{st.buckstay_count} × {_esc(st.buckstay_section)}"
                f"{f' @ {st.buckstay_spacing_m:.2f} m' if st.buckstay_spacing_m else ''}</td></tr>"
            )
        if st.tie_rod_nominal is not None and st.tie_rod_diameter_mm is not None:
            rows.append(
                f"<tr><td>Tie Rods</td><td>{st.tie_rod_count} × {_esc(st.tie_rod_nominal)} "
                f"({st.tie_rod_diameter_mm:.1f} mm), {st.tie_rod_tension_n:.0f} N</td></tr>"
            )
        if st.bands is not None:
            bd = st.bands
            rows.append(
                f"<tr><td>Circular Bands</td><td>{bd.count} × {_esc(bd.section)} "
                f"({bd.width_mm:.1f} × {bd.thickness_mm:.2f} mm), "
                f"{bd.tension_n:.0f} N hoop</td></tr>"
            )
        cards.append(
            "<div class='card'><h3>Steel Restraint</h3>"
            f"<table><tbody>{''.join(rows)}</tbody></table></div>"
        )
    else:
        cards.append(
            "<div class='card'><h3>Steel Restraint</h3>"
            "<p class='muted'>No structural steel or circular band restraint required.</p></div>"
        )

    if hardware.electric is not None:
        el = hardware.electric
        el_rows = (
            f"<tr><td>Power &amp; Supply</td><td>{el.power_w:.0f} W @ "
            f"{el.voltage_v:.0f} V ({el.phases}-phase)</td></tr>"
            f"<tr><td>Alloy &amp; Gauge</td><td>{_esc(el.alloy_id)}, "
            f"{el.awg} AWG ({el.wire_diameter_mm:.2f} mm)</td></tr>"
            f"<tr><td>Elements</td><td>{el.element_count} × {el.element_resistance_ohm:.2f} Ω "
            f"({el.surface_load_w_cm2:.2f} W/cm²)</td></tr>"
            f"<tr><td>NEC 125% Breaker / Wire</td><td>{el.breaker_amps} A breaker, "
            f"{_esc(el.supply_awg)} Cu</td></tr>"
        )
        cards.append(
            "<div class='card'><h3>Electric Elements &amp; Wiring</h3>"
            f"<table><tbody>{el_rows}</tbody></table></div>"
        )

    if hardware.gas is not None:
        gs = hardware.gas
        p_txt = (
            f"{gs.manifold_pressure_psi:.2f} psi ({gs.manifold_pressure_in_wc:.1f} in. w.c.)"
            if gs.manifold_pressure_psi is not None and gs.manifold_pressure_in_wc is not None
            else "—"
        )
        gas_rows = [
            f"<tr><td>Burners</td><td>{gs.burner_count} × "
            f"{_esc(gs.burner_model or gs.burner_type)} "
            f"({gs.rated_btu_hr_each:,.0f} BTU/hr each)</td></tr>",
            f"<tr><td>Total Input / Pressure</td><td>{gs.total_btu_hr:,.0f} BTU/hr @ "
            f"{_esc(p_txt)}</td></tr>",
        ]
        if gs.cylinders_100lb is not None:
            gas_rows.append(
                f"<tr><td>100 lb Cylinders (@ {gs.ambient_temp_f:g} °F)</td>"
                f"<td>{gs.cylinders_100lb} cylinder(s)</td></tr>"
            )
        if gs.recommended_tank_gallons is not None:
            gas_rows.append(
                f"<tr><td>ASME Tank (1/3 full)</td><td>{gs.recommended_tank_gallons} gal</td></tr>"
            )
        cards.append(
            "<div class='card'><h3>Gas Burners &amp; Supply</h3>"
            f"<table><tbody>{''.join(gas_rows)}</tbody></table></div>"
        )

    if hardware.electric is None and hardware.gas is None:
        cards.append(
            "<div class='card'><h3>Fuel &amp; Utility Supply</h3>"
            f"<p class='muted'>Firing kind: {_esc(hardware.firing_kind)} "
            "(no electric or gas utility sizing required).</p></div>"
        )

    return f'<div class="grid">{"".join(cards)}</div>'


def _format_bricks_section(
    bricks: V2BrickSchedule, units: Literal["metric", "imperial"] = "metric"
) -> str:
    is_imp = units == "imperial"
    parts: list[str] = []
    if bricks.arches:
        arch_rows = "".join(
            "<tr>"
            f"<td>{_esc(a.name)}</td>"
            f"<td>{_esc(a.profile or '—')}</td>"
            f"<td>{_esc(_fmt_len_table(a.span_m, units))} × "
            f"{_esc(_fmt_len_table(a.rise_m, units))}</td>"
            f"<td>{a.skewback_angle_deg:.1f}°</td>"
            f"<td>{a.ring_count} × {a.total_per_ring} = {a.total_bricks}</td>"
            f"<td>{_esc(', '.join(f'{k}: {v}' for k, v in a.bricks_per_ring.items()))}</td>"
            f"<td>{_esc(a.source_table)}</td>"
            "</tr>"
            for a in bricks.arches
        )
        parts.append(
            "<h3>Arch Taper &amp; Ring Schedule</h3>"
            "<table><thead><tr><th>Roof</th><th>Profile</th><th>Span × Rise</th>"
            "<th>Skewback</th><th>Rings × /Ring = Total</th><th>Per-Ring Taper Shapes</th>"
            f"<th>Table</th></tr></thead><tbody>{arch_rows}</tbody></table>"
        )
    if bricks.rings:
        ring_rows = "".join(
            "<tr>"
            f"<td>{_esc(r.name)}</td>"
            f"<td>{_esc(_fmt_len_table(r.inside_diameter_m, units))}</td>"
            f"<td>{_esc(_fmt_thick_table(r.thickness_m, units))}</td>"
            f"<td>{r.courses} × {r.total_per_course} = {r.total_bricks}</td>"
            f"<td>{_esc(', '.join(f'{k}: {v}' for k, v in r.counts_per_course.items()))}</td>"
            f"<td>{_esc(r.source_table)}</td>"
            "</tr>"
            for r in bricks.rings
        )
        parts.append(
            "<h3>Cylindrical Ring Brick Schedule</h3>"
            "<table><thead><tr><th>Wall</th><th>ID</th><th>Thickness</th>"
            "<th>Courses × /Course = Total</th><th>Per-Course Shapes</th>"
            f"<th>Table</th></tr></thead><tbody>{ring_rows}</tbody></table>"
        )
    m = bricks.mortar
    if is_imp:
        mortar_txt = f"{m.mortar_kg_lo * _KG_TO_LB:.1f}–{m.mortar_kg_hi * _KG_TO_LB:.1f} lb"
    else:
        mortar_txt = f"{m.mortar_kg_lo:.1f}–{m.mortar_kg_hi:.1f} kg"
    parts.append(
        "<p><strong>Refractory Mortar Allowance:</strong> "
        f"{mortar_txt} "
        f"({m.bags_25kg_lo}–{m.bags_25kg_hi} × 25 kg bags) "
        f"for {m.brick_count} bricks <em>({_esc(m.reference)})</em>.</p>"
    )
    return "".join(parts)


def _format_foundation_section(
    foundation: FoundationAnalysis, units: Literal["metric", "imperial"] = "metric"
) -> str:
    is_imp = units == "imperial"
    bearing_txt = (
        (
            f"{foundation.bearing_pressure_kpa * _KPA_TO_PSF:.1f} psf"
            if is_imp
            else f"{foundation.bearing_pressure_kpa:.2f} kPa"
        )
        if foundation.bearing_pressure_kpa is not None
        else None
    )
    rows = [
        f"<tr><td>Floor Support</td><td>{_esc(foundation.floor_below or 'unspecified')}</td></tr>",
        f"<tr><td>Concrete Slab</td><td>{'Yes' if foundation.is_concrete_slab else 'No'}</td></tr>",
        (f"<tr><td>Bearing Pressure</td><td>{bearing_txt}</td></tr>" if bearing_txt else ""),
        (
            f"<tr><td>Slab Interface Temp</td>"
            f"<td>{_esc(_fmt_temp_c(foundation.underside_temp_c, units))}</td></tr>"
            if foundation.underside_temp_c is not None
            else ""
        ),
        f"<tr><td>Spalling Risk</td><td>{_esc(foundation.spalling_risk)}</td></tr>",
    ]
    body = "".join(r for r in rows if r)
    notes_html = (
        "<ul>" + "".join(f"<li>{_esc(n)}</li>" for n in foundation.notes) + "</ul>"
        if foundation.notes
        else ""
    )
    return f"<table><tbody>{body}</tbody></table>{notes_html}"


def build_plan_html(
    spec: KilnSpec,
    report: V2Report | None = None,
    preview: GeometryPreview | None = None,
    bom: V2Bom | None = None,
    checks: Sequence[V2CheckFinding] | None = None,
    hardware: V2HardwareSizing | None = None,
    bricks: V2BrickSchedule | None = None,
    foundation: FoundationAnalysis | None = None,
    *,
    choices: Sequence[Any] = (),
    units: Literal["metric", "imperial"] = "metric",
) -> str:
    """Build a standalone, ``@media print``-ready HTML build packet for a ``KilnSpec``."""
    is_imp = units == "imperial"
    geom = preview if preview is not None else geometry_preview_from_spec(spec, choices=choices)
    bom_data = bom if bom is not None else bom_from_spec(spec, preview=geom)
    rep = report if report is not None else design_spec(spec)
    findings = tuple(checks) if checks is not None else checks_from_report(spec, rep, preview=geom)
    hw_data = (
        hardware if hardware is not None else hardware_from_spec(spec, report=rep, preview=geom)
    )
    brick_data = (
        bricks if bricks is not None else bricks_from_spec(spec, preview=geom, bom=bom_data)
    )
    found_data = (
        foundation
        if foundation is not None
        else foundation_from_spec(spec, preview=geom, bom=bom_data, report=rep)
    )

    svg_markup = build_plan_svg(spec, preview=geom, bom=bom_data, units=units)

    thick_hdr = "Thick (in)" if is_imp else "Thick (mm)"
    area_hdr = "Area (ft²)" if is_imp else "Area (m²)"
    vol_hdr = "Volume (ft³)" if is_imp else "Volume (m³)"
    mass_hdr = "Mass (lb)" if is_imp else "Mass (kg)"
    dry_hdr = "Dry Mass (lb)" if is_imp else "Dry Mass (kg)"
    water_hdr = "Water Band (gal)" if is_imp else "Water Band (L)"

    bom_row_parts: list[str] = []
    for it in bom_data.items:
        t_txt = f"{it.thickness_m * _M_TO_IN:.2f}" if is_imp else f"{it.thickness_m * 1000.0:.1f}"
        a_txt = f"{it.area_m2 * _M2_TO_FT2:.2f}" if is_imp else f"{it.area_m2:.3f}"
        v_txt = f"{it.volume_m3 * _M3_TO_FT3:.3f}" if is_imp else f"{it.volume_m3:.4f}"
        m_txt = (
            f"{it.mass_kg * (_KG_TO_LB if is_imp else 1.0):.1f}" if it.mass_kg is not None else "—"
        )
        bom_row_parts.append(
            "<tr>"
            f"<td>{_esc(it.part)}</td>"
            f"<td>{_esc(it.role or '—')}</td>"
            f"<td>{_esc(it.material)}</td>"
            f"<td>{t_txt}</td>"
            f"<td>{a_txt}</td>"
            f"<td>{v_txt}</td>"
            f"<td>{it.net_bricks if it.net_bricks else '—'}</td>"
            f"<td>{it.bricks_with_waste if it.bricks_with_waste else '—'}</td>"
            f"<td>{it.courses if it.courses is not None else '—'}</td>"
            f"<td>{it.fibre_rolls if it.fibre_rolls is not None else '—'}</td>"
            f"<td>{m_txt}</td>"
            "</tr>"
        )
    bom_rows = "".join(bom_row_parts)

    total_row_parts: list[str] = []
    for tot in bom_data.totals_by_material:
        a_txt = f"{tot.area_m2 * _M2_TO_FT2:.2f}" if is_imp else f"{tot.area_m2:.3f}"
        v_txt = f"{tot.volume_m3 * _M3_TO_FT3:.3f}" if is_imp else f"{tot.volume_m3:.4f}"
        m_txt = (
            f"{tot.mass_kg * (_KG_TO_LB if is_imp else 1.0):.1f}"
            if tot.mass_kg is not None
            else "—"
        )
        total_row_parts.append(
            "<tr>"
            f"<td>{_esc(tot.material)}</td>"
            f"<td>{_esc(tot.material_name or '—')}</td>"
            f"<td>{_esc(tot.material_kind or '—')}</td>"
            f"<td>{a_txt}</td>"
            f"<td>{v_txt}</td>"
            f"<td>{tot.net_bricks if tot.net_bricks else '—'}</td>"
            f"<td>{tot.bricks_with_waste if tot.bricks_with_waste else '—'}</td>"
            f"<td>{m_txt}</td>"
            "</tr>"
        )
    totals_rows = "".join(total_row_parts)

    castable_row_parts: list[str] = []
    for c in bom_data.castables:
        cv_txt = f"{c.volume_m3 * _M3_TO_FT3:.3f}" if is_imp else f"{c.volume_m3:.4f}"
        dm_txt = f"{c.dry_mass_kg * _KG_TO_LB:.1f}" if is_imp else f"{c.dry_mass_kg:.1f}"
        w_factor = _L_TO_GAL if is_imp else 1.0
        w_txt = f"{c.water_liters_lo * w_factor:.1f} – {c.water_liters_hi * w_factor:.1f}"
        castable_row_parts.append(
            "<tr>"
            f"<td>{_esc(c.part)}</td>"
            f"<td>{_esc(c.material)}</td>"
            f"<td>{_esc(c.mix_name or '—')}</td>"
            f"<td>{cv_txt}</td>"
            f"<td>{dm_txt}</td>"
            f"<td>{c.bags_25kg}</td>"
            f"<td>{w_txt}</td>"
            f"<td>{_esc(', '.join(c.ingredients) if c.ingredients else '—')}</td>"
            "</tr>"
        )
    castable_rows = "".join(castable_row_parts)

    dryout_parts: list[str] = []
    for c in bom_data.castables:
        ds = c.dryout_schedule
        if ds is None:
            continue
        burn_temp = ds.get("burnout_hold_c")
        burn_cell = (
            f"{ds['burnout_hold_hours']:.1f} h @ {_esc(_fmt_temp_c(float(burn_temp), units))}"
            if burn_temp is not None
            else "—"
        )
        dryout_parts.append(
            "<tr>"
            f"<td>{_esc(c.part)}</td>"
            f"<td>{_esc(c.mix_name or c.material)}</td>"
            f"<td>{_esc(_fmt_thick_table(float(ds['thickness_m']), units))}</td>"
            f"<td>{_esc(_fmt_rate_c_hr(float(ds['ramp_c_per_hr']), units))}</td>"
            f"<td>{ds['steam_hold_hours']:.1f} h @ "
            f"{_esc(_fmt_temp_c(float(ds['steam_hold_c']), units))}</td>"
            f"<td>{ds['dehydration_hold_hours']:.1f} h @ "
            f"{_esc(_fmt_temp_c(float(ds['dehydration_hold_c']), units))}</td>"
            f"<td>{burn_cell}</td>"
            f"<td>{ds['high_temp_hold_hours']:.1f} h @ "
            f"{_esc(_fmt_temp_c(float(ds['high_temp_hold_c']), units))}</td>"
            f"<td><strong>{ds['total_hours_to_600c']:.1f} h</strong></td>"
            "</tr>"
        )
    dryout_rows = "".join(dryout_parts)
    dryout_html = (
        "<h3>Castable First-Fire Dry-Out Schedule (HWI UR-14)</h3>"
        "<table><thead><tr><th>Part</th><th>Mix</th><th>Thickness</th><th>Max Ramp</th>"
        "<th>Steam Hold</th><th>Dehydration Hold</th><th>Burnout Hold</th><th>High Hold</th>"
        f"<th>Total to {_esc(_fmt_temp_c(600.0, units))}</th></tr></thead>"
        f"<tbody>{dryout_rows}</tbody></table>"
        if dryout_rows
        else ""
    )

    check_rows = "".join(
        "<tr>"
        f'<td><span class="badge badge-{_esc(f.severity)}">{_esc(f.severity.upper())}</span></td>'
        f"<td><code>{_esc(f.code)}</code></td>"
        f"<td>{_esc(f.category)}</td>"
        f"<td><strong>{_esc(f.title)}</strong><br/>{_esc(f.detail)}</td>"
        f"<td>{_esc(f.metric or '—')}</td>"
        f"<td>{_esc(f.reference or '—')}</td>"
        "</tr>"
        for f in findings
    )

    all_steps = (*bom_data.steps, *rep.steps)
    step_rows = "".join(
        "<tr>"
        f"<td>{_esc(s.name)}</td>"
        f"<td>{_esc(s.value)}</td>"
        f"<td><code>{_esc(s.formula or '—')}</code></td>"
        f"<td>{_esc(s.reference or '—')}</td>"
        "</tr>"
        for s in all_steps
    )

    missing_items = list(bom_data.missing)
    seen_m = {(m.path, m.reason) for m in missing_items}
    for m in rep.missing:
        if (m.path, m.reason) not in seen_m:
            seen_m.add((m.path, m.reason))
            missing_items.append(m)

    missing_rows = "".join(
        f"<li><code>{_esc(m.path)}</code>: {_esc(m.reason)}</li>" for m in missing_items
    )

    total_vol_num = (
        f"{bom_data.total_volume_m3 * _M3_TO_FT3:.3f}"
        if is_imp
        else f"{bom_data.total_volume_m3:.4f}"
    )
    total_mass_num = (
        f"{bom_data.total_mass_kg * _KG_TO_LB:.1f}" if is_imp else f"{bom_data.total_mass_kg:.1f}"
    )
    bom_table_html = (
        f"<table><thead><tr><th>Part</th><th>Role</th><th>Material</th><th>{thick_hdr}</th>"
        f"<th>{area_hdr}</th><th>{vol_hdr}</th><th>Net Bricks</th><th>With 10% Waste</th>"
        f"<th>Courses</th><th>Fibre Rolls</th><th>{mass_hdr}</th></tr></thead>"
        f"<tbody>{bom_rows}</tbody>"
        f"<tfoot><tr><td colspan='5'>Total</td><td>{total_vol_num}</td>"
        f"<td>{bom_data.total_bricks}</td><td>{bom_data.total_bricks_with_waste}</td>"
        f"<td>—</td><td>—</td><td>{total_mass_num}</td></tr></tfoot></table>"
        if bom_rows
        else '<p class="muted">No lining layers quantified for BOM.</p>'
    )
    totals_table_html = (
        "<h3>Totals by Material</h3><table><thead><tr><th>Material</th><th>Name</th>"
        f"<th>Kind</th><th>{area_hdr}</th><th>{vol_hdr}</th><th>Net Bricks</th>"
        f"<th>With 10% Waste</th><th>{mass_hdr}</th></tr></thead>"
        f"<tbody>{totals_rows}</tbody></table>"
        if totals_rows
        else ""
    )
    castables_html = (
        f"<table><thead><tr><th>Part</th><th>Material</th><th>Mix</th><th>{vol_hdr}</th>"
        f"<th>{dry_hdr}</th><th>25 kg Bags</th><th>{water_hdr}</th>"
        f"<th>Ingredients</th></tr></thead><tbody>{castable_rows}</tbody></table>{dryout_html}"
        if castable_rows
        else '<p class="muted">No castable layers in this design.</p>'
    )
    checks_html = (
        "<table><thead><tr><th>Severity</th><th>Code</th><th>Category</th><th>Finding</th>"
        f"<th>Metric</th><th>Reference</th></tr></thead><tbody>{check_rows}</tbody></table>"
        if check_rows
        else '<p class="muted">No engineering warnings or errors flagged.</p>'
    )
    missing_html = (
        f"<ul>{missing_rows}</ul>"
        if missing_rows
        else '<p class="muted">No missing or open design inputs recorded.</p>'
    )
    steps_html = (
        "<table><thead><tr><th>Step</th><th>Value</th><th>Formula</th>"
        f"<th>Reference</th></tr></thead><tbody>{step_rows}</tbody></table>"
        if step_rows
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{_esc(spec.name)} — Kilndesigner Build Plan</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
         margin: 24px; color: #0f172a; background: #ffffff; line-height: 1.45; }}
  h1 {{ margin: 0 0 4px 0; font-size: 1.65rem; }}
  h2 {{ margin: 24px 0 8px 0; font-size: 1.15rem; border-bottom: 2px solid #cbd5e1;
        padding-bottom: 4px; }}
  .meta {{ color: #475569; font-size: 0.92rem; margin-bottom: 16px; }}
  .svg-wrap {{ border: 1px solid #cbd5e1; padding: 8px; background: #f8fafc; overflow-x: auto; }}
  .svg-wrap svg {{ width: 100%; height: auto; display: block; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }}
  .card {{ border: 1px solid #cbd5e1; padding: 12px; border-radius: 4px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 0.88rem; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; font-weight: 700; }}
  tfoot td {{ background: #f8fafc; font-weight: 700; }}
  .muted {{ color: #64748b; }}
  .badge {{ display: inline-block; padding: 2px 6px; border-radius: 3px;
            font-size: 0.75rem; font-weight: 700; }}
  .badge-error {{ background: #fee2e2; color: #991b1b; }}
  .badge-warning {{ background: #fef3c7; color: #92400e; }}
  .badge-info {{ background: #e0f2fe; color: #075985; }}
  @media print {{
    body {{ margin: 8mm; font-size: 9.5pt; }}
    h2 {{ page-break-after: avoid; }}
    .card, tr {{ page-break-inside: avoid; }}
  }}
</style>
</head>
<body>
  <header>
    <h1>{_esc(spec.name)}</h1>
    <div class="meta">
      ID: <code>{_esc(spec.id)}</code> &nbsp;|&nbsp;
      Mode: <strong>{_esc(spec.mode)}</strong> &nbsp;|&nbsp;
      Total Bricks (+10%): <strong>{bom_data.total_bricks_with_waste}</strong> &nbsp;|&nbsp;
      Total Volume:
      <strong>{_esc(_fmt_vol_table(bom_data.total_volume_m3, units))}</strong> &nbsp;|&nbsp;
      Total Mass: <strong>{_esc(_fmt_mass_table(bom_data.total_mass_kg, units))}</strong>
    </div>
  </header>

  <section>
    <h2>Blueprint ({"US" if is_imp else "SI"} Plan &amp; Cross-Section)</h2>
    <div class="svg-wrap">{svg_markup}</div>
  </section>

  <section class="grid">
    <div class="card">
      <h2>Statics Summary</h2>
      {_format_statics_section(rep)}
    </div>
    <div class="card">
      <h2>Thermal &amp; Firing Summary</h2>
      {_format_heat_section(rep)}
    </div>
  </section>

  <section>
    <h2>Bill of Materials &amp; Brick Schedule</h2>
    {bom_table_html}
    {totals_table_html}
  </section>

  <section>
    <h2>Castable Batch Sheet</h2>
    {castables_html}
  </section>

  <section>
    <h2>Hardware &amp; Supply Sizing</h2>
    {_format_hardware_section(hw_data)}
  </section>

  <section>
    <h2>Arch Taper, Ring Courses &amp; Mortar</h2>
    {_format_bricks_section(brick_data, units=units)}
  </section>

  <section>
    <h2>Foundation &amp; Slab Assessment</h2>
    {_format_foundation_section(found_data, units=units)}
  </section>

  <section>
    <h2>Engineering Checks</h2>
    {checks_html}
  </section>

  <section>
    <h2>Provenance &amp; Missing Inputs</h2>
    {missing_html}
    {steps_html}
  </section>

  <section class="card" style="margin-top: 16px;">
    <h2>Safety, Codes &amp; Refractory Handling Notice</h2>
    <p class="muted" style="margin: 0;">
      Kilndesigner outputs are engineering estimates, not stamped drawings or code certifications.
      Before building or firing, have qualified professionals verify structural stability,
      electrical supply, disconnects, and grounding (NEC / local electrical code), fuel piping,
      shutoffs, and combustion venting (NFPA 54 / 58 / 86), combustible clearances, and local fire
      and building permits. Insulating firebrick, castables, and ceramic fiber can release
      respirable crystalline silica or refractory ceramic fiber dust when cut, drilled, or
      demolished: use wet cutting or local exhaust ventilation and wear NIOSH-approved P100/N95
      respiratory protection.
    </p>
  </section>
</body>
</html>"""


__all__ = ["build_plan_html", "build_plan_svg"]
