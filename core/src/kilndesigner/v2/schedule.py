"""Pure-``KilnSpec`` firing schedules, Bartlett/Skutt controller programs, and kiln furniture.

Provides preset ceramic firing profiles (bisque, Cone 6, Cone 10 reduction, slow wood,
fast-fire), segment evaluation with Orton cone equivalence via ``kilndesigner.cones`` and
Bartlett/Skutt-style ramp-hold program text, and chamber furniture/thermal-load layout from
``KilnSpec`` and ``GeometryPreview``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from kilndesigner.cones import cone_names, cone_rates, cone_temperature
from kilndesigner.v2.geometry import GeometryPreview, PlanChamberPreview, geometry_preview_from_spec
from kilndesigner.v2.spec import Band, KilnSpec

_INCH_M = 0.0254
_DEFAULT_SHELF_WIDTH_M = 12.0 * _INCH_M  # 0.3048 m (12 in)
_DEFAULT_SHELF_DEPTH_M = 24.0 * _INCH_M  # 0.6096 m (24 in)
_SQUARE_SHELF_SIZE_M = 12.0 * _INCH_M  # 0.3048 m (12 x 12 in fallback for small kilns)
_COMBUSTION_CLEARANCE_M = 4.5 * _INCH_M  # 0.1143 m side/top clearance (Olsen p. 171)
_FLOOR_CLEARANCE_M = 2.5 * _INCH_M  # 0.0635 m under bottom setter shelf (Olsen p. 172)

# Midpoint of Olsen pp. 33-35 shelf areal density (8-22 lb per 12x24 in shelf = 19.5-53.7 kg/m^2)
_SHELF_AREAL_DENSITY_KG_M2 = 36.6
# Sourced setting defaults (docs/research/kiln-settings.md §2–§4, Potclays/IPS cordierite):
# - Ware density: nominal 160 kg/m³ inside EU BREF Ceramic Manufacturing 60–260 kg/m³ band
# - Posts per shelf: 3 per full shelf (Potclays / IPS user guide p. 12 stable 3-point support)
# - Post mass: 1.5 × 1.5 in section × clear height × IPS cordierite 1950 kg/m³ (1.85–2.20 g/cm³)
# - Default clear tier height: 8 in = 0.2032 m (9 in pitch less 1 in shelf; Olsen pp. 132, 141)
DEFAULT_WARE_DENSITY_KG_M3 = 160.0
SETTING_DENSITY_PRESETS: dict[str, float] = {
    "light": 60.0,
    "nominal": 160.0,
    "heavy": 260.0,
}
DEFAULT_POSTS_PER_SHELF = 3
DEFAULT_POST_SECTION_M = 1.5 * _INCH_M  # 0.0381 m (1.5 x 1.5 in dealer standard)
DEFAULT_CORDIERITE_DENSITY_KG_M3 = 1950.0
DEFAULT_SHELF_CLEARANCE_M = 8.0 * _INCH_M  # 0.2032 m clear tier height


@dataclass(frozen=True)
class ScheduleSegment:
    """One firing schedule step (ramp, hold, or controlled cool)."""

    label: str
    target_temp_c: float
    rate_c_per_hr: float | None = None
    duration_hr: float | None = None
    hold_hr: float = 0.0
    segment_type: Literal["ramp", "hold", "cool"] = "ramp"

    def to_dict(self) -> dict[str, Any]:
        """Serialize this schedule segment to a JSON-compatible dictionary."""
        return {
            "label": self.label,
            "target_temp_c": self.target_temp_c,
            "rate_c_per_hr": self.rate_c_per_hr,
            "duration_hr": self.duration_hr,
            "hold_hr": self.hold_hr,
            "segment_type": self.segment_type,
        }


@dataclass(frozen=True)
class FiringSchedule:
    """Evaluated firing curve, estimated Orton cone, and Bartlett/Skutt controller program."""

    name: str
    peak_temp_c: float
    total_duration_hr: float
    estimated_cone: str | None
    points: tuple[dict[str, float], ...]
    controller_program: str
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize this firing schedule to a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "peak_temp_c": self.peak_temp_c,
            "total_duration_hr": self.total_duration_hr,
            "estimated_cone": self.estimated_cone,
            "points": [dict(pt) for pt in self.points],
            "controller_program": self.controller_program,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class FurnitureLayout:
    """Kiln shelf/post furniture count, stacking volume, and ware thermal load."""

    shelves_per_layer: int
    shelf_layers: int
    total_shelves: int
    post_count: int
    shelf_width_m: float
    shelf_depth_m: float
    stacking_volume_m3: float
    furniture_mass_kg: float
    ware_mass_kg: float
    total_thermal_load_kg: float
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize this furniture layout to a JSON-compatible dictionary."""
        return {
            "shelves_per_layer": self.shelves_per_layer,
            "shelf_layers": self.shelf_layers,
            "total_shelves": self.total_shelves,
            "post_count": self.post_count,
            "shelf_width_m": self.shelf_width_m,
            "shelf_depth_m": self.shelf_depth_m,
            "stacking_volume_m3": self.stacking_volume_m3,
            "furniture_mass_kg": self.furniture_mass_kg,
            "ware_mass_kg": self.ware_mass_kg,
            "total_thermal_load_kg": self.total_thermal_load_kg,
            "notes": list(self.notes),
        }


def preset_schedules() -> dict[str, tuple[ScheduleSegment, ...]]:
    """Return standard ceramic firing schedule presets."""
    return {
        "bisque_cone_06": (
            ScheduleSegment("Water-smoke", target_temp_c=120.0, rate_c_per_hr=60.0, hold_hr=0.5),
            ScheduleSegment("Chemical water", target_temp_c=500.0, rate_c_per_hr=100.0),
            ScheduleSegment("Quartz inversion", target_temp_c=600.0, rate_c_per_hr=60.0),
            ScheduleSegment("Carbon burnout", target_temp_c=900.0, rate_c_per_hr=120.0),
            ScheduleSegment(
                "Cone 06 finish", target_temp_c=998.0, rate_c_per_hr=60.0, hold_hr=0.25
            ),
            ScheduleSegment(
                "Controlled cool",
                target_temp_c=500.0,
                rate_c_per_hr=120.0,
                segment_type="cool",
            ),
        ),
        "glaze_cone_6": (
            ScheduleSegment("Preheat", target_temp_c=150.0, rate_c_per_hr=100.0),
            ScheduleSegment("Mid climb", target_temp_c=1080.0, rate_c_per_hr=150.0),
            ScheduleSegment(
                "Cone 6 finish", target_temp_c=1222.0, rate_c_per_hr=60.0, hold_hr=0.25
            ),
            ScheduleSegment(
                "Matte/crystal cool",
                target_temp_c=1050.0,
                rate_c_per_hr=80.0,
                segment_type="cool",
            ),
            ScheduleSegment(
                "Controlled cool",
                target_temp_c=800.0,
                rate_c_per_hr=120.0,
                segment_type="cool",
            ),
        ),
        "glaze_cone_10_reduction": (
            ScheduleSegment("Preheat", target_temp_c=150.0, rate_c_per_hr=80.0),
            ScheduleSegment("Oxidizing climb", target_temp_c=950.0, rate_c_per_hr=130.0),
            ScheduleSegment(
                "Body reduction",
                target_temp_c=950.0,
                hold_hr=0.5,
                segment_type="hold",
            ),
            ScheduleSegment("Reduction climb", target_temp_c=1200.0, rate_c_per_hr=90.0),
            ScheduleSegment(
                "Cone 10 soak",
                target_temp_c=1285.0,
                rate_c_per_hr=60.0,
                hold_hr=0.5,
            ),
            ScheduleSegment(
                "Damper-closed cool",
                target_temp_c=900.0,
                rate_c_per_hr=80.0,
                segment_type="cool",
            ),
        ),
        "wood_slow_cone_10": (
            ScheduleSegment("Water-smoke", target_temp_c=150.0, rate_c_per_hr=25.0, hold_hr=1.0),
            ScheduleSegment("Quartz stoking", target_temp_c=600.0, rate_c_per_hr=45.0),
            ScheduleSegment("Mid-fire climb", target_temp_c=1000.0, rate_c_per_hr=55.0),
            ScheduleSegment(
                "Ash & Cone 10 soak",
                target_temp_c=1285.0,
                rate_c_per_hr=50.0,
                hold_hr=2.0,
            ),
            ScheduleSegment(
                "Slow anneal cool",
                target_temp_c=800.0,
                rate_c_per_hr=40.0,
                segment_type="cool",
            ),
        ),
        "fast_fire_cone_10": (
            ScheduleSegment("Rapid preheat", target_temp_c=200.0, rate_c_per_hr=150.0),
            ScheduleSegment("Fast climb", target_temp_c=1100.0, rate_c_per_hr=220.0),
            ScheduleSegment(
                "Cone 10 finish",
                target_temp_c=1305.0,
                rate_c_per_hr=150.0,
                hold_hr=0.25,
            ),
            ScheduleSegment(
                "Controlled cool",
                target_temp_c=800.0,
                rate_c_per_hr=150.0,
                segment_type="cool",
            ),
        ),
    }


def _format_hhmm(hours: float) -> str:
    total_minutes = max(0, round(hours * 60.0))
    hh, mm = divmod(total_minutes, 60)
    return f"{hh:02d}:{mm:02d}"


def _estimate_orton_cone(
    peak_temp_c: float, final_rate_c_per_hr: float | None, notes: list[str]
) -> str | None:
    if peak_temp_c < 550.0:
        notes.append(
            f"Peak {peak_temp_c:.0f} °C is below Cone 022 (586 °C); no Orton cone assigned."
        )
        return None
    if peak_temp_c > 2050.0:
        notes.append(f"Peak {peak_temp_c:.0f} °C exceeds Orton PCE Cone 42 (2015 °C).")
        return None

    rate = 60
    if peak_temp_c > 1850.0:
        rate = 600
    elif peak_temp_c > 1825.0:
        rate = 100
    elif peak_temp_c > 1384.0 or (final_rate_c_per_hr is not None and final_rate_c_per_hr > 105.0):
        rate = 150

    best_cone: str | None = None
    best_diff = float("inf")
    for cname in cone_names():
        if rate not in cone_rates(cname):
            continue
        ctemp = float(cone_temperature(cname, rate).magnitude)
        diff = abs(ctemp - peak_temp_c)
        if diff < best_diff:
            best_diff = diff
            best_cone = cname

    if best_cone is None or best_diff > 35.0:
        return None
    return best_cone


def _resolve_ramp_or_cool_segment(
    seg: ScheduleSegment, current_temp: float, idx: int
) -> tuple[float, float]:
    delta = seg.target_temp_c - current_temp
    if seg.duration_hr is not None:
        if not math.isfinite(seg.duration_hr) or seg.duration_hr <= 0.0:
            raise ValueError(f"segment[{idx}] ({seg.label}): duration_hr must be positive")
        if seg.segment_type == "cool" and delta > 0.0:
            raise ValueError(
                f"segment[{idx}] ({seg.label}): cool segment target {seg.target_temp_c} °C "
                f"exceeds current {current_temp} °C"
            )
        ramp_dur = float(seg.duration_hr)
        eff_rate = abs(delta) / ramp_dur
        return ramp_dur, eff_rate

    if seg.rate_c_per_hr is None:
        raise ValueError(
            f"segment[{idx}] ({seg.label}): {seg.segment_type} segment requires "
            "rate_c_per_hr or duration_hr"
        )
    if not math.isfinite(seg.rate_c_per_hr) or seg.rate_c_per_hr == 0.0:
        raise ValueError(f"segment[{idx}] ({seg.label}): rate_c_per_hr must be non-zero and finite")

    if seg.segment_type == "cool":
        if delta > 0.0:
            raise ValueError(
                f"segment[{idx}] ({seg.label}): cool segment cannot heat from "
                f"{current_temp} °C to {seg.target_temp_c} °C"
            )
        if delta == 0.0 and seg.hold_hr <= 0.0:
            raise ValueError(
                f"segment[{idx}] ({seg.label}): zero temperature change with zero hold"
            )
        eff_rate = abs(seg.rate_c_per_hr)
        ramp_dur = abs(delta) / eff_rate
        return ramp_dur, eff_rate

    # ramp segment
    if delta > 0.0 and seg.rate_c_per_hr < 0.0:
        raise ValueError(
            f"segment[{idx}] ({seg.label}): heating ramp requires positive rate_c_per_hr"
        )
    if delta < 0.0 and seg.rate_c_per_hr > 0.0:
        raise ValueError(
            f"segment[{idx}] ({seg.label}): downward ramp requires negative rate or "
            "segment_type='cool'"
        )
    if delta == 0.0 and seg.hold_hr <= 0.0:
        raise ValueError(f"segment[{idx}] ({seg.label}): zero temperature change with zero hold")
    ramp_dur = abs(delta) / abs(seg.rate_c_per_hr)
    return ramp_dur, abs(seg.rate_c_per_hr)


def evaluate_schedule(
    segments: Sequence[ScheduleSegment],
    *,
    name: str = "Custom Schedule",
    ambient_c: float = 20.0,
) -> FiringSchedule:
    """Validate and integrate a firing schedule into points, Orton cone, and controller text."""
    if not segments:
        raise ValueError("segments must not be empty")
    if not math.isfinite(ambient_c):
        raise ValueError("ambient_c must be finite")

    current_time = 0.0
    current_temp = float(ambient_c)
    peak_temp = float(ambient_c)
    final_heating_rate: float | None = None
    peak_has_hold = False

    points: list[dict[str, float]] = [
        {"time_hr": 0.0, "temp_c": current_temp, "segment_index": 0.0}
    ]
    step_lines: list[str] = [
        f"KILN CONTROLLER PROGRAM: {name}",
        "MODE: RAMP-HOLD (degC)",
    ]
    notes: list[str] = []

    for idx, seg in enumerate(segments):
        if not math.isfinite(seg.target_temp_c):
            raise ValueError(f"segment[{idx}] ({seg.label}): target_temp_c must be finite")
        if not math.isfinite(seg.hold_hr) or seg.hold_hr < 0.0:
            raise ValueError(f"segment[{idx}] ({seg.label}): hold_hr must be non-negative")
        if seg.segment_type not in ("ramp", "hold", "cool"):
            raise ValueError(
                f"segment[{idx}] ({seg.label}): invalid segment_type {seg.segment_type!r}"
            )

        if seg.segment_type == "hold":
            hold_dur = seg.hold_hr if seg.hold_hr > 0.0 else (seg.duration_hr or 0.0)
            if not math.isfinite(hold_dur) or hold_dur <= 0.0:
                raise ValueError(
                    f"segment[{idx}] ({seg.label}): hold segment requires positive hold_hr "
                    "or duration_hr"
                )
            current_temp = float(seg.target_temp_c)
            current_time += hold_dur
            points.append(
                {"time_hr": current_time, "temp_c": current_temp, "segment_index": float(idx)}
            )
            step_lines.append(
                f"STEP {idx + 1} | {seg.label} | RA: HOLD | TGT: {current_temp:.0f} C | "
                f"HL: {_format_hhmm(hold_dur)} | {hold_dur:.2f} hr"
            )
            if current_temp >= peak_temp - 1e-6:
                peak_temp = max(peak_temp, current_temp)
                peak_has_hold = True
            continue

        ramp_dur, eff_rate = _resolve_ramp_or_cool_segment(seg, current_temp, idx)
        prev_temp = current_temp
        current_time += ramp_dur
        current_temp = float(seg.target_temp_c)
        points.append(
            {"time_hr": current_time, "temp_c": current_temp, "segment_index": float(idx)}
        )

        if current_temp > prev_temp and current_temp >= peak_temp - 1e-6:
            peak_temp = current_temp
            final_heating_rate = eff_rate
            peak_has_hold = seg.hold_hr > 0.0

        if seg.hold_hr > 0.0:
            current_time += seg.hold_hr
            points.append(
                {"time_hr": current_time, "temp_c": current_temp, "segment_index": float(idx)}
            )

        prefix = "-" if seg.segment_type == "cool" else ""
        step_lines.append(
            f"STEP {idx + 1} | {seg.label} | RA: {prefix}{eff_rate:.0f} C/hr | "
            f"TGT: {current_temp:.0f} C | HL: {_format_hhmm(seg.hold_hr)} | "
            f"{ramp_dur + seg.hold_hr:.2f} hr"
        )

    estimated_cone = _estimate_orton_cone(peak_temp, final_heating_rate, notes)
    if peak_has_hold and estimated_cone is not None:
        notes.append(
            f"Soak/hold at {peak_temp:.0f} °C increases heat work (~1/2 cone hotter than rate-only "
            f"Orton Cone {estimated_cone})."
        )

    cone_tag = f" (Est. Cone {estimated_cone})" if estimated_cone is not None else ""
    hhmm_total = _format_hhmm(current_time)
    step_lines.append(
        f"PEAK: {peak_temp:.0f} C{cone_tag} | TOTAL: {current_time:.2f} hr ({hhmm_total})"
    )

    return FiringSchedule(
        name=name,
        peak_temp_c=peak_temp,
        total_duration_hr=current_time,
        estimated_cone=estimated_cone,
        points=tuple(points),
        controller_program="\n".join(step_lines),
        notes=tuple(notes),
    )


def _band_positive(band: Band | None) -> float | None:
    if band is None:
        return None
    val = (
        band.nominal
        if band.nominal is not None
        else (band.point if math.isfinite(band.lo) and math.isfinite(band.hi) else None)
    )
    if val is None or not math.isfinite(val) or val <= 0.0:
        return None
    return float(val)


def _count_shelves_in_circle(diameter_m: float, sw: float, sd: float) -> int:
    radius = 0.5 * diameter_m
    if radius <= 0.0 or math.hypot(sw, sd) > diameter_m + 1e-9:
        return 0
    best = 0
    for w, d in ((sw, sd), (sd, sw)):
        nx_max = int(diameter_m // w)
        ny_max = int(diameter_m // d)
        for nx in range(1, nx_max + 1):
            for ny in range(1, ny_max + 1):
                half_x = 0.5 * nx * w
                half_y = 0.5 * ny * d
                if math.hypot(half_x, half_y) <= radius + 1e-9:
                    best = max(best, nx * ny)
    return best


def _fit_shelves_for_chamber(
    ch_prev: PlanChamberPreview,
    shelf_w: float,
    shelf_d: float,
) -> tuple[int, float, float]:
    """Return ``(shelves_per_layer, used_shelf_w, used_shelf_d)`` for one chamber."""
    if ch_prev.plan == "circle" and ch_prev.diameter_m is not None:
        d_use = max(0.0, ch_prev.diameter_m - 2.0 * _COMBUSTION_CLEARANCE_M)
        count = _count_shelves_in_circle(d_use, shelf_w, shelf_d)
        return count, shelf_w, shelf_d

    raw_w = ch_prev.width_m if ch_prev.width_m is not None else (ch_prev.y_max - ch_prev.y_min)
    raw_l = ch_prev.length_m if ch_prev.length_m is not None else (ch_prev.x_max - ch_prev.x_min)
    usable_w = max(0.0, raw_w - 2.0 * _COMBUSTION_CLEARANCE_M)
    usable_l = max(0.0, raw_l - 2.0 * _COMBUSTION_CLEARANCE_M)
    n1 = int(usable_w // shelf_w) * int(usable_l // shelf_d)
    n2 = int(usable_w // shelf_d) * int(usable_l // shelf_w)
    return max(n1, n2), shelf_w, shelf_d


def _chamber_stacking_height(spec: KilnSpec, ch_prev: PlanChamberPreview) -> float:
    if ch_prev.z_top is not None and ch_prev.z_top > ch_prev.z_floor:
        h = ch_prev.z_top - ch_prev.z_floor
    else:
        hb = _band_positive(spec.chamber_height(ch_prev.name))
        h = hb if hb is not None else 0.0
    if h <= 0.0:
        return 0.0
    clear = _FLOOR_CLEARANCE_M + _COMBUSTION_CLEARANCE_M
    return h - clear if h > clear else 0.7 * h


def furniture_from_spec(
    spec: KilnSpec,
    *,
    shelf_size_m: tuple[float, float] | None = None,
    shelf_clearance_m: float = DEFAULT_SHELF_CLEARANCE_M,
    ware_density_kg_m3: float = DEFAULT_WARE_DENSITY_KG_M3,
    posts_per_shelf: int = DEFAULT_POSTS_PER_SHELF,
    preview: GeometryPreview | None = None,
) -> FurnitureLayout:
    """Compute kiln shelf/post layout, stacking volume, and thermal load from ``KilnSpec``."""
    if shelf_clearance_m <= 0.0 or not math.isfinite(shelf_clearance_m):
        raise ValueError("shelf_clearance_m must be positive and finite")
    if ware_density_kg_m3 < 0.0 or not math.isfinite(ware_density_kg_m3):
        raise ValueError("ware_density_kg_m3 must be non-negative and finite")
    if posts_per_shelf < 1:
        raise ValueError("posts_per_shelf must be at least 1")
    if shelf_size_m is not None:
        sw, sd = shelf_size_m
        if sw <= 0.0 or sd <= 0.0 or not (math.isfinite(sw) and math.isfinite(sd)):
            raise ValueError("shelf_size_m dimensions must be positive and finite")
    else:
        sw, sd = _DEFAULT_SHELF_WIDTH_M, _DEFAULT_SHELF_DEPTH_M

    geom = preview if preview is not None else geometry_preview_from_spec(spec)
    ch_spec_map = {ch.name: ch for ch in spec.chambers}
    post_mass_kg = (
        DEFAULT_POST_SECTION_M
        * DEFAULT_POST_SECTION_M
        * shelf_clearance_m
        * DEFAULT_CORDIERITE_DENSITY_KG_M3
    )

    total_shelves = 0
    total_posts = 0
    total_stack_vol = 0.0
    total_furniture_mass = 0.0
    rep_shelves_per_layer = 0
    rep_layers = 0
    rep_sw = sw
    rep_sd = sd
    notes: list[str] = [
        f"choice: ware density {ware_density_kg_m3:.0f} kg/m³ "
        "(EU BREF 60–260 kg/m³ band, kiln-settings.md §2)",
        f"choice: {posts_per_shelf} cordierite posts/shelf "
        f"(1.5×1.5 in × {shelf_clearance_m / _INCH_M:.1f} in, "
        f"{post_mass_kg:.2f} kg/post at 1950 kg/m³ IPS cordierite; Potclays/IPS)",
    ]

    for ch_prev in geom.chambers:
        ch_spec = ch_spec_map.get(ch_prev.name)
        if ch_spec is not None and ch_spec.holds in ("fire", "combustion"):
            continue
        usable_h = _chamber_stacking_height(spec, ch_prev)
        if usable_h <= 0.0:
            notes.append(f"{ch_prev.name}: missing chamber height; omitted from furniture layout")
            continue

        shelves_layer, used_w, used_d = _fit_shelves_for_chamber(ch_prev, sw, sd)
        if shelves_layer == 0 and shelf_size_m is None:
            shelves_layer, used_w, used_d = _fit_shelves_for_chamber(
                ch_prev, _SQUARE_SHELF_SIZE_M, _SQUARE_SHELF_SIZE_M
            )
            if shelves_layer > 0:
                notes.append(f"{ch_prev.name}: stepped down to 12x12 in (0.305x0.305 m) shelves")

        if shelves_layer == 0:
            notes.append(
                f"{ch_prev.name}: footprint too small for {used_w:.3f}x{used_d:.3f} m shelves"
            )
            continue

        layers = max(1, int(usable_h // shelf_clearance_m))
        ch_shelves = shelves_layer * layers
        ch_posts = posts_per_shelf * ch_shelves
        ch_stack_vol = shelves_layer * used_w * used_d * usable_h
        ch_furn_mass = (
            ch_shelves * used_w * used_d * _SHELF_AREAL_DENSITY_KG_M2 + ch_posts * post_mass_kg
        )

        total_shelves += ch_shelves
        total_posts += ch_posts
        total_stack_vol += ch_stack_vol
        total_furniture_mass += ch_furn_mass
        if ch_shelves >= rep_shelves_per_layer * max(1, rep_layers):
            rep_shelves_per_layer = shelves_layer
            rep_layers = layers
            rep_sw = used_w
            rep_sd = used_d

    ware_mass_kg = total_stack_vol * ware_density_kg_m3
    total_thermal_load = total_furniture_mass + ware_mass_kg

    return FurnitureLayout(
        shelves_per_layer=rep_shelves_per_layer,
        shelf_layers=rep_layers,
        total_shelves=total_shelves,
        post_count=total_posts,
        shelf_width_m=rep_sw,
        shelf_depth_m=rep_sd,
        stacking_volume_m3=total_stack_vol,
        furniture_mass_kg=total_furniture_mass,
        ware_mass_kg=ware_mass_kg,
        total_thermal_load_kg=total_thermal_load,
        notes=tuple(notes),
    )


__all__ = [
    "FiringSchedule",
    "FurnitureLayout",
    "ScheduleSegment",
    "evaluate_schedule",
    "furniture_from_spec",
    "preset_schedules",
]
