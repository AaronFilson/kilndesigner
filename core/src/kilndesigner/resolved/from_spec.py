"""Translate arbitrary ``schema: 2`` ``KilnSpec`` designs into brick-by-brick ``schema: 3`` CAD."""

from __future__ import annotations

import hashlib
import html
import math
from dataclasses import dataclass
from typing import Any

import yaml

from kilndesigner import library
from kilndesigner.catenary import CatenaryCurve
from kilndesigner.resolved import build
from kilndesigner.resolved import elements as resolved_elements
from kilndesigner.resolved.catenary import inside_half_width
from kilndesigner.resolved.laid import IN
from kilndesigner.resolved.solid import overlaps
from kilndesigner.resolved.surface import (
    _OCCT_LOCK,  # pyright: ignore[reportPrivateUsage]
    bom_from_solid,
    resolved_preview_from_yaml,
)
from kilndesigner.resolved.synthesize import (
    _DOC_BUILDERS,  # pyright: ignore[reportPrivateUsage]
    ResolvedKind,
    _cone_spec,  # pyright: ignore[reportPrivateUsage]
    _select_box_electric_coils,  # pyright: ignore[reportPrivateUsage]
    _snap_steps,  # pyright: ignore[reportPrivateUsage]
)
from kilndesigner.units import Q_, si
from kilndesigner.v2.builder import BuilderDraft, draft_from_spec
from kilndesigner.v2.heat.from_spec import (
    ChamberGeometry,
    geometry_summary_from_spec,
    target_from_spec,
)
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.spec import KilnSpec
from kilndesigner.v2.synthesize import KilnDesignBrief

_MAX_SPEC_CAD_CACHE = 16
_SPEC_CAD_CACHE: dict[tuple[str, float], ResolvedFromSpec] = {}


@dataclass(frozen=True)
class ResolvedFromSpec:
    """Complete ``schema: 3`` OpenCascade CAD assembly built from a ``schema: 2`` ``KilnSpec``."""

    kind: ResolvedKind
    yaml_text: str
    detail: dict[str, Any]
    mesh: dict[str, Any]
    sheet_svg: str
    bom: dict[str, Any]
    snapping_notes: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize payload to a JSON-compatible dictionary matching ``V2ResolvedCadResponse``."""
        return {
            "name": self.detail["name"],
            "kind": self.kind,
            "yaml_text": self.yaml_text,
            "part_count": self.detail["part_count"],
            "total_volume_m3": self.detail["total_volume_m3"],
            "counts_by_kind": self.detail["counts_by_kind"],
            "volumes_by_kind_m3": self.detail["volumes_by_kind_m3"],
            "mesh": self.mesh,
            "sheet_svg": self.sheet_svg,
            "bom": self.bom,
            "report_markdown": self.detail["report_markdown"],
            "snapping_notes": [dict(n) for n in self.snapping_notes],
        }


def clear_spec_cad_cache() -> None:
    """Clear the bounded in-memory ``schema: 2`` -> ``schema: 3`` CAD cache."""
    with _OCCT_LOCK:
        _SPEC_CAD_CACHE.clear()


def select_resolved_kind(spec: KilnSpec, draft: BuilderDraft) -> ResolvedKind:
    """Choose the best-fitting ``schema: 3`` CAD kernel for a resolved ``schema: 2`` kiln."""
    if draft.heating_kind == "electric":
        return "round-electric" if draft.shape in ("circle", "polygon") else "box-electric"
    if draft.roof_profile == "catenary" or draft.draft_kind == "catenary":
        return "catenary"
    if draft.heating_kind in ("wood", "solid"):
        id_name = f"{spec.id} {spec.name}".lower()
        is_hog_name = any(
            tok in id_name for tok in ("groundhog", "hog", "anagama", "bizen", "cave")
        )
        is_earth_banked = draft.restraint_by in ("earth", "hillside") or any(
            r.by in ("earth", "hillside") for r in spec.restraints
        )
        is_low_wall = draft.height_m is not None and draft.height_m <= 0.45
        if (
            draft.draft_kind in ("cross", "climbing")
            and (is_low_wall or is_earth_banked or is_hog_name)
        ) or (draft.height_m is not None and draft.height_m <= 0.30):
            return "groundhog"
    if draft.draft_kind == "up":
        return "updraft-box"
    if (
        draft.draft_kind == "down"
        and draft.heating_kind in ("gas", "hybrid")
        and draft.roof_form == "vault"
    ):
        return "box-gas"
    if draft.draft_kind in ("cross", "climbing"):
        return "crossdraft"
    return "downdraft-fuel"


def _brief_from_spec(spec: KilnSpec, draft: BuilderDraft, geom: ChamberGeometry) -> KilnDesignBrief:
    cone = draft.target_cone
    if not cone:
        try:
            t_c = target_from_spec(spec) - 273.15
            cone = "6" if t_c < 1240.0 else "10"
        except Exception:
            cone = "10"

    fuel_map: dict[str, Any] = {
        "electric": "electric",
        "wood": "wood",
        "oil": "oil",
        "hybrid": "hybrid_electric_gas",
        "solid": "wood",
    }
    fuel_kind = fuel_map.get(draft.heating_kind, "propane")
    if fuel_kind == "propane" and draft.fuel_kind in ("natural-gas", "natural_gas"):
        fuel_kind = "natural_gas"

    draft_map: dict[str, Any] = {
        "up": "updraft",
        "down": "downdraft",
        "cross": "crossdraft",
        "climbing": "crossdraft",
        "catenary": "catenary",
        "none": "none",
    }
    draft_kind = draft_map.get(draft.draft_kind, "downdraft")
    atmo = draft.atmosphere if draft.atmosphere in ("oxidation", "reduction") else "reduction"
    roof_pref = (
        "catenary"
        if draft.roof_profile == "catenary"
        else (draft.roof_form if draft.roof_form in ("vault", "dome", "flat") else "auto")
    )
    ware_l = max(float(geom.volume) * 1000.0 * 0.55, 40.0)
    return KilnDesignBrief(
        ware_volume_l=ware_l,
        target_cone=str(cone),
        fuel_kind=fuel_kind,
        draft_kind=draft_kind,
        atmosphere=atmo,  # type: ignore[arg-type]
        target_firing_hours=draft.firing_time_hr,
        roof_preference=roof_pref,  # type: ignore[arg-type]
        name=spec.name or draft.name or "User Kiln",
    )


def _snap_supply_voltage(requested_v: float | None, power_w: float) -> int:
    """Snap a requested supply voltage to standard kiln mains (120/208/240/480 V)."""
    if requested_v is not None and requested_v > 0.0:
        if requested_v <= 150.0:
            return 120
        if 195.0 <= requested_v <= 220.0:
            return 208
        if requested_v <= 300.0:
            return 240
        return 480
    return 480 if power_w > 42000.0 else 240


def _clamp_electric_power_w(draft: BuilderDraft, ch_ft3: float, default_w_per_ft3: float) -> int:
    """Honor explicit test-kiln power down to 1200 W; otherwise use 6 kW default floor."""
    if draft.element_power_w is not None and draft.element_power_w > 0.0:
        return round(max(1200.0, float(draft.element_power_w)))
    floor_w = 1200.0 if ch_ft3 < 2.5 else 6000.0
    return round(max(floor_w, default_w_per_ft3 * ch_ft3))


def _apply_box_electric_overrides(
    doc: dict[str, Any],
    brief: KilnDesignBrief,
    draft: BuilderDraft,
    raw_w_in: float,
    raw_d_in: float,
    raw_h_in: float,
    notes: list[dict[str, Any]],
) -> None:
    w_in = _snap_steps(raw_w_in, 4.5, 3)
    d_in = _snap_steps(raw_d_in, 4.5, 3)
    h_in = _snap_steps(raw_h_in, 2.5, 6)
    ch_ft3 = (w_in * d_in * h_in) / 1728.0
    power_w = _clamp_electric_power_w(draft, ch_ft3, 1650.0)
    phase = 3 if power_w > 18000 else 1
    req_voltage = (
        _snap_supply_voltage(draft.element_voltage_v, power_w)
        if draft.element_voltage_v is not None
        else None
    )
    _, cone_f = _cone_spec(brief.target_cone)
    voltage_v, count, in_series, gauge = _select_box_electric_coils(
        w_in, d_in, h_in, power_w, phase, cone_f, requested_voltage_v=req_voltage
    )
    doc["chamber"]["width"]["value"] = f"{w_in:g} in"
    doc["chamber"]["depth"]["value"] = f"{d_in:g} in"
    doc["chamber"]["height"]["value"] = f"{h_in:g} in"
    doc["elements"]["power"]["value"] = f"{power_w} W"
    doc["elements"]["voltage"]["value"] = f"{voltage_v} V"
    doc["elements"]["phase"]["value"] = phase
    doc["elements"]["count"]["value"] = count
    doc["elements"]["in_series"]["value"] = in_series
    doc["elements"]["wire_gauge"]["value"] = gauge
    doc["frame"]["angle"]["value"] = "L2-1/2x2-1/2x1/4" if w_in >= 36.0 else "L2x2x3/16"
    doc["load"]["ware"]["value"] = f"{round(max(25.0, ch_ft3 * 12.0))} lb"
    doc["load"]["shelves"]["value"] = f"{round(max(15.0, ch_ft3 * 6.0))} lb"
    notes.append(
        {
            "parameter": "chamber_brick_grid",
            "value": f"{w_in:g} x {d_in:g} x {h_in:g} in ({power_w} W)",
            "reason": (
                f"Snapped user {raw_w_in:.1f}x{raw_d_in:.1f}x{raw_h_in:.1f} in cavity to "
                f"4.5 in IFB modules & 2.5 in courses."
            ),
        }
    )


def _apply_round_electric_overrides(
    doc: dict[str, Any],
    brief: KilnDesignBrief,
    draft: BuilderDraft,
    geom: ChamberGeometry,
    raw_h_in: float,
    notes: list[dict[str, Any]],
) -> None:
    face_in, wall_in, course_in = 9.0, 3.0, 4.5
    target_dia_in = (draft.diameter_m or geom.diameter or geom.width) / IN
    req_sides = draft.sides
    candidates = (8, 10, 12)
    if req_sides in candidates:
        sides = int(req_sides)
    else:
        sides = min(
            candidates,
            key=lambda s: abs(
                2.0 * (face_in / (2.0 * math.tan(math.pi / s)) - wall_in) - target_dia_in
            ),
        )
    half_ang = math.pi / sides
    inner_apothem_in = face_in / (2.0 * math.tan(half_ang)) - wall_in
    area_in2 = sides * (inner_apothem_in**2) * math.tan(half_ang)
    courses = min((4, 6, 8, 10), key=lambda c: abs(c * course_in - raw_h_in))
    depth_in = courses * course_in
    vol_m3 = (area_in2 * depth_in) * (IN**3)
    ch_ft3 = vol_m3 / (0.3048**3)
    power_w = _clamp_electric_power_w(draft, ch_ft3, 1450.0)
    el_count = courses * 2
    in_series = 2
    voltage_v = _snap_supply_voltage(draft.element_voltage_v, power_w)
    alloy = library.alloy("kanthal-a1")
    _, cone_f = _cone_spec(brief.target_cone)
    t_k = float(si(Q_(cone_f, "degF"), "K"))
    gauge = 12
    for cand_g in (12, 13, 11, 14, 10):
        d_w = si(library.awg_diameter(cand_g), "m")
        w = resolved_elements.wire(alloy, power_w / el_count, voltage_v / in_series, d_w, t_k)
        if w.surface_load / (IN**-2) <= 17.0:
            gauge = cand_g
            break

    doc["chamber"]["sides"]["value"] = sides
    doc["chamber"]["depth"]["value"] = f"{depth_in:g} in"
    doc["elements"]["power"]["value"] = f"{power_w} W"
    doc["elements"]["voltage"]["value"] = f"{voltage_v} V"
    doc["elements"]["count"]["value"] = el_count
    doc["elements"]["wire_gauge"]["value"] = gauge
    doc["load"]["ware"]["value"] = f"{round(max(25.0, ch_ft3 * 11.0))} lb"
    doc["load"]["shelves"]["value"] = f"{round(max(20.0, ch_ft3 * 10.0))} lb"
    notes.append(
        {
            "parameter": "polygon_courses",
            "value": f"{sides} sides x {courses} courses ({depth_in:g} in deep)",
            "reason": f"Matched 9 in mitred wall bricks to {target_dia_in:.1f} in diameter.",
        }
    )


def _apply_catenary_overrides(
    doc: dict[str, Any],
    draft: BuilderDraft,
    geom: ChamberGeometry,
    raw_w_in: float,
    raw_d_in: float,
    notes: list[dict[str, Any]],
) -> None:
    crown_in = (draft.crown_height_m or (geom.height + geom.roof_rise)) / IN
    w_in = _snap_steps(max(27.0, raw_w_in), 4.5, 6)
    h_in = max(w_in + 4.5, _snap_steps(max(w_in * 1.15, crown_in), 2.5, 12))
    d_in = _snap_steps(max(27.0, raw_d_in), 4.5, 6)
    curve = CatenaryCurve(w_in * IN, h_in * IN)

    max_dh_steps = int((h_in - 5.0) // 2.5)
    req_dh = (draft.door_height_m / IN) if draft.door_height_m else (0.60 * h_in)
    door_h_in = _snap_steps(min(max_dh_steps * 2.5, req_dh), 2.5, 8, max_dh_steps)
    half_at_door_in = inside_half_width(curve, door_h_in * IN) / IN
    max_door_w = max(9.0, math.floor((2.0 * half_at_door_in - 1.5) / 2.25) * 2.25)
    req_dw = (draft.door_width_m / IN) if draft.door_width_m else (1.3 * half_at_door_in)
    door_w_in = round(max(9.0, min(max_door_w, _snap_steps(req_dw, 2.25, 4))), 4)

    sh_in = min(door_h_in, round(0.55 * h_in, 1))
    sw_max = 2.0 * (inside_half_width(curve, sh_in * IN) / IN) - 2.5
    sw_in = round(max(9.0, min(door_w_in - 2.0, sw_max)), 1)
    sd_in = round(max(13.5, d_in - 9.0), 1)
    ex_w_in = round(min(4.5, max(2.5, inside_half_width(curve, 3.0 * IN) / IN - 2.5)), 2)

    doc["chamber"]["width"]["value"] = f"{w_in:g} in"
    doc["chamber"]["depth"]["value"] = f"{d_in:g} in"
    doc["chamber"]["height"]["value"] = f"{h_in:g} in"
    doc["door"]["width"]["value"] = f"{door_w_in:g} in"
    doc["door"]["height"]["value"] = f"{door_h_in:g} in"
    doc["ports"]["port_spacing"]["value"] = f"{round(0.6 * door_w_in, 1):g} in"
    doc["exits"]["width"]["value"] = f"{ex_w_in:g} in"
    doc["setting"]["width"]["value"] = f"{sw_in:g} in"
    doc["setting"]["depth"]["value"] = f"{sd_in:g} in"
    doc["setting"]["height"]["value"] = f"{sh_in:g} in"
    if draft.chimney_height_m:
        ch_ft = max(8, round(draft.chimney_height_m / 0.3048))
        doc["chimney"]["height"]["value"] = f"{ch_ft} ft"
    notes.append(
        {
            "parameter": "catenary_arch",
            "value": f"{w_in:g} x {h_in:g} x {d_in:g} in (door {door_w_in:g}x{door_h_in:g} in)",
            "reason": "Fitted brick catenary curve and arched door clearance to chamber bounds.",
        }
    )


def _apply_groundhog_overrides(
    doc: dict[str, Any],
    draft: BuilderDraft,
    raw_w_in: float,
    raw_d_in: float,
    notes: list[dict[str, Any]],
) -> None:
    w_in = _snap_steps(min(72.0, max(45.0, raw_w_in)), 4.5, 10)
    crown_in = round(0.5 * w_in, 4)
    fb_req = (draft.firebox_length_m / IN) if draft.firebox_length_m else (0.35 * raw_d_in)
    firebox_in = _snap_steps(min(54.0, max(27.0, fb_req)), 4.5, 6)
    ware_len_in = _snap_steps(max(45.0, raw_d_in - firebox_in), 4.5, 10)

    req_dw = (draft.door_width_m / IN) if draft.door_width_m else (18.0 if w_in >= 45.0 else 13.5)
    door_w_in = min(22.5, _snap_steps(max(13.5, req_dw), 4.5, 3))
    max_dh = 15.0 + math.sqrt(max(1.0, crown_in**2 - (door_w_in / 2.0) ** 2)) - 1.5
    req_dh = (draft.door_height_m / IN) if draft.door_height_m else 30.0
    door_h_in = _snap_steps(min(30.0, max_dh, req_dh), 2.5, 7, int(max_dh // 2.5))

    half_in = w_in / 2.0
    if w_in >= 54.0:
        fracs = (-0.75, -0.45, -0.18, 0.18, 0.45, 0.75)
        exit_places = [round(f * half_in, 2) for f in fracs]
    else:
        exit_places = [round(-0.55 * half_in, 2), 0.0, round(0.55 * half_in, 2)]

    across = 3 if w_in >= 45.0 else 2
    s_w_in = round(across * 9.0 + (across - 1) * 3.0, 2)
    along = max(3, int((ware_len_in - 9.0) // 12.0))
    s_d_in = round(along * 11.0, 2)
    doc["chamber"]["width"]["value"] = f"{w_in:g} in"
    doc["chamber"]["length"]["value"] = f"{ware_len_in:g} in"
    doc["chamber"]["crown"]["value"] = f"{crown_in:g} in"
    doc["firebox"]["length"]["value"] = f"{firebox_in:g} in"
    doc["door"]["width"]["value"] = f"{door_w_in:g} in"
    doc["door"]["height"]["value"] = f"{door_h_in:g} in"
    doc["exits"]["places"] = [
        {"value": f"{x:g} in", "choice": "symmetric rear flue row"} for x in exit_places
    ]
    doc["setting"]["width"]["value"] = f"{s_w_in:g} in"
    doc["setting"]["depth"]["value"] = f"{s_d_in:g} in"
    doc["setting"]["across"]["value"] = across
    doc["setting"]["along"]["value"] = along
    if draft.chimney_height_m:
        ch_ft = max(8, round(draft.chimney_height_m / 0.3048))
        doc["chimney"]["height"]["value"] = f"{ch_ft} ft"
    notes.append(
        {
            "parameter": "groundhog_vault",
            "value": f"{w_in:g} in vault x {ware_len_in:g} in ware + {firebox_in:g} in firebox",
            "reason": "Constructed semicircular arch vault, step firebox, and flue exits.",
        }
    )


def _apply_crossdraft_overrides(
    doc: dict[str, Any],
    draft: BuilderDraft,
    raw_w_in: float,
    raw_d_in: float,
    raw_h_in: float,
    notes: list[dict[str, Any]],
) -> None:
    w_in = _snap_steps(max(27.0, raw_w_in), 4.5, 6)
    d_in = _snap_steps(max(36.0, raw_d_in), 4.5, 8)
    h_in = _snap_steps(max(22.5, raw_h_in), 2.5, 9)
    rise_req = (draft.arch_rise_m / IN) if draft.arch_rise_m else (0.22 * w_in)
    rise_in = round(min(w_in * 0.45, max(4.5, rise_req)), 2)

    req_dw = (draft.door_width_m / IN) if draft.door_width_m else min(27.0, d_in - 18.0)
    door_w_in = min(_snap_steps(d_in - 18.0, 4.5, 4), max(18.0, _snap_steps(req_dw, 4.5, 4)))
    req_dh = (draft.door_height_m / IN) if draft.door_height_m else (0.85 * h_in)
    door_h_in = _snap_steps(min(h_in - 2.5, req_dh), 2.5, 7)

    bw_h_req = (draft.bag_wall_height_m / IN) if draft.bag_wall_height_m else 12.5
    bw_h_in = round(min(h_in - 5.0, max(10.0, bw_h_req)), 1)
    bw_t_req = (draft.bag_wall_thickness_m / IN) if draft.bag_wall_thickness_m else 4.5
    bw_t_in = 9.0 if bw_t_req >= 6.75 else 4.5

    doc["chamber"]["width"]["value"] = f"{w_in:g} in"
    doc["chamber"]["depth"]["value"] = f"{d_in:g} in"
    doc["chamber"]["height"]["value"] = f"{h_in:g} in"
    doc["arch"]["rise"]["value"] = f"{rise_in:g} in"
    doc["firebox"]["bagwall_height"]["value"] = f"{bw_h_in:g} in"
    doc["firebox"]["bagwall_thickness"]["value"] = f"{bw_t_in:g} in"
    doc["door"]["width"]["value"] = f"{door_w_in:g} in"
    doc["door"]["height"]["value"] = f"{door_h_in:g} in"
    doc["door"]["from_front"]["value"] = f"{round(0.5 * d_in + 4.5, 2):g} in"
    doc["setting"]["width"]["value"] = f"{round(max(9.0, w_in - 9.0), 1):g} in"
    doc["setting"]["depth"]["value"] = f"{round(max(13.5, d_in - 13.5), 1):g} in"
    doc["setting"]["height"]["value"] = f"{round(max(10.0, h_in - 2.5), 1):g} in"
    if draft.burner_count:
        req_burners = draft.burner_count
        b_cnt = min((2, 4, 6), key=lambda n: abs(n - req_burners))
        doc["ports"]["burner_count"]["value"] = b_cnt
    if draft.chimney_height_m:
        ch_ft = max(8, round(draft.chimney_height_m / 0.3048))
        doc["chimney"]["height"]["value"] = f"{ch_ft} ft"
    notes.append(
        {
            "parameter": "crossdraft_sprung_arch",
            "value": f"{w_in:g}x{d_in:g}x{h_in:g} in (rise {rise_in:g} in, bagwall {bw_h_in:g} in)",
            "reason": "Snapped cross-draft walls, skewbacks, bagwall, door, and buckstays.",
        }
    )


def _apply_updraft_box_overrides(
    doc: dict[str, Any],
    draft: BuilderDraft,
    raw_w_in: float,
    raw_d_in: float,
    raw_h_in: float,
    notes: list[dict[str, Any]],
) -> None:
    w_in = _snap_steps(max(36.0, raw_w_in), 4.5, 8)
    d_in = _snap_steps(max(27.0, raw_d_in), 4.5, 6)
    h_in = _snap_steps(max(31.5, raw_h_in), 4.5, 7)
    rise_req = (draft.arch_rise_m / IN) if draft.arch_rise_m else (w_in / 8.0)
    rise_in = round(min(w_in / 4.0, max(w_in / 12.0, rise_req)), 3)
    per_side = max(2, min(4, round((draft.burner_count or 4) / 2)))
    if d_in < 32.0:
        per_side = min(per_side, 2)
    doc["chamber"]["width"]["value"] = f"{w_in:g} in"
    doc["chamber"]["depth"]["value"] = f"{d_in:g} in"
    doc["chamber"]["height"]["value"] = f"{h_in:g} in"
    doc["arch"]["rise"]["value"] = f"{rise_in:g} in"
    doc["burners"]["per_side"]["value"] = per_side
    doc["flues"]["length"]["value"] = f"{max(4.5, round(w_in * 0.11, 2)):g} in"
    doc["setting"]["width"]["value"] = f"{round(w_in - 9.5, 2):g} in"
    doc["setting"]["depth"]["value"] = f"{round(d_in - 9.5, 2):g} in"
    doc["setting"]["height"]["value"] = f"{h_in:g} in"
    notes.append(
        {
            "parameter": "updraft_frame_and_manifold",
            "value": f"{w_in:g}x{d_in:g}x{h_in:g} in ({per_side * 2} Venturi burners)",
            "reason": "Fitted perimeter burner manifold, hinged butt door, and angle-iron frame.",
        }
    )


def _apply_box_gas_overrides(
    doc: dict[str, Any],
    draft: BuilderDraft,
    raw_w_in: float,
    raw_d_in: float,
    raw_h_in: float,
    notes: list[dict[str, Any]],
) -> None:
    w_in = _snap_steps(max(27.0, raw_w_in), 4.5, 6)
    d_in = _snap_steps(max(31.5, raw_d_in), 4.5, 7)
    h_in = _snap_steps(max(30.0, raw_h_in), 2.5, 12)
    rise_req = (draft.arch_rise_m / IN) if draft.arch_rise_m else (w_in / 6.0)
    rise_in = round(min(w_in / 3.0, max(w_in / 10.0, rise_req)), 2)
    doc["chamber"]["width"]["value"] = f"{w_in:g} in"
    doc["chamber"]["depth"]["value"] = f"{d_in:g} in"
    doc["chamber"]["height"]["value"] = f"{h_in:g} in"
    doc["arch"]["rise"]["value"] = f"{rise_in:g} in"
    doc["hearth"]["flues"]["value"] = 2 if w_in < 31.5 else 3
    doc["setting"]["width"]["value"] = f"{round(max(9.0, w_in - 9.0), 1):g} in"
    doc["setting"]["depth"]["value"] = f"{round(max(13.5, d_in - 13.5), 1):g} in"
    doc["burners"]["left"][1]["value"] = f"{round(h_in * 0.72, 1):g} in"
    doc["burners"]["right"][1]["value"] = f"{round(h_in * 0.65, 1):g} in"
    if draft.chimney_height_m:
        ch_ft = max(9, round(draft.chimney_height_m / 0.3048))
        doc["chimney"]["height"]["value"] = f"{ch_ft} ft"
    notes.append(
        {
            "parameter": "box_gas_hearth",
            "value": f"{w_in:g}x{d_in:g}x{h_in:g} in ({doc['hearth']['flues']['value']} web flues)",
            "reason": "Fitted sprung-arch downdraft web flues, MB200 burners, and buckstays.",
        }
    )


def _apply_downdraft_fuel_overrides(
    doc: dict[str, Any],
    brief: KilnDesignBrief,
    draft: BuilderDraft,
    raw_w_in: float,
    raw_d_in: float,
    raw_h_in: float,
    notes: list[dict[str, Any]],
) -> None:
    is_oil = brief.fuel_kind == "oil"
    w_in = _snap_steps(max(36.0 if is_oil else 27.0, raw_w_in), 4.5, 8 if is_oil else 6)
    d_in = _snap_steps(max(40.5 if is_oil else 36.0, raw_d_in), 4.5, 9 if is_oil else 8)
    h_in = _snap_steps(max(36.0 if is_oil else 30.0, raw_h_in), 3.0, 12 if is_oil else 10)
    doc["chamber"]["width"]["value"] = f"{w_in:g} in"
    doc["chamber"]["length"]["value"] = f"{d_in:g} in"
    doc["chamber"]["height"]["value"] = f"{h_in:g} in"
    if is_oil:
        rise_req = (draft.arch_rise_m / IN) if draft.arch_rise_m else (w_in / 4.5)
        doc["chamber"]["roof_rise"]["value"] = (
            f"{round(min(w_in / 3.0, max(4.5, rise_req)), 2):g} in"
        )
        bw_req = (draft.bag_wall_height_m / IN) if draft.bag_wall_height_m else (h_in * 0.72)
        bw_in = round(min(max(4.5, h_in - 6.0), max(4.5, bw_req)), 1)
        doc["firing_system"]["bagwall_height"]["value"] = f"{bw_in:g} in"
    doc["setting"]["shelf_width"]["value"] = f"{round(max(12.0, w_in - 20.0), 1):g} in"
    if is_oil:
        doc["setting"]["shelf_depth"]["value"] = (
            f"{round(max(12.0, min(2.0 * (0.60 * d_in - 15.0), 0.70 * d_in)), 1):g} in"
        )
    else:
        doc["setting"]["shelf_depth"]["value"] = f"{round(max(18.0, d_in * 0.55), 1):g} in"
    if draft.chimney_height_m:
        ch_in = max(84, round(draft.chimney_height_m / IN))
        doc["chimney"]["height"]["value"] = f"{ch_in} in"
    mode_label = (
        "oil-drip"
        if is_oil
        else (
            "wood downdraft — masonry envelope on downdraft-fuel kernel"
            if brief.fuel_kind == "wood"
            else "gas-venturi"
        )
    )
    notes.append(
        {
            "parameter": "downdraft_fuel_chamber",
            "value": f"{w_in:g}x{d_in:g}x{h_in:g} in ({mode_label})",
            "reason": "Fitted rectangular downdraft chamber, sub-floor exit grid, and steel frame.",
        }
    )


def spec_to_resolved_doc(
    raw_spec: KilnSpec,
) -> tuple[ResolvedKind, dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """Translate any resolved ``KilnSpec`` into a ``schema: 3`` document plus fallback baseline."""
    res = resolve_spec(raw_spec)
    spec = res.thermal_spec or res.spec
    geom = geometry_summary_from_spec(spec)
    draft = draft_from_spec(res.spec)
    kind = select_resolved_kind(spec, draft)
    brief = _brief_from_spec(spec, draft, geom)
    baseline_doc, _ = _DOC_BUILDERS[kind](brief)
    doc, _ = _DOC_BUILDERS[kind](brief)

    raw_w_in = max((draft.width_m or geom.width) / IN, 12.0)
    raw_d_in = max((draft.length_m or geom.length) / IN, 12.0)
    raw_h_in = max((draft.height_m if draft.height_m is not None else geom.height) / IN, 12.0)

    notes: list[dict[str, Any]] = [
        {
            "parameter": "cad_kernel",
            "value": kind,
            "reason": (
                f"Matched schema: 2 {draft.heating_kind} / {draft.draft_kind}-draft / "
                f"{draft.roof_form} geometry to {kind} OpenCascade brick builder."
            ),
        }
    ]

    if kind == "box-electric":
        _apply_box_electric_overrides(doc, brief, draft, raw_w_in, raw_d_in, raw_h_in, notes)
    elif kind == "round-electric":
        _apply_round_electric_overrides(doc, brief, draft, geom, raw_h_in, notes)
    elif kind == "catenary":
        _apply_catenary_overrides(doc, draft, geom, raw_w_in, raw_d_in, notes)
    elif kind == "groundhog":
        _apply_groundhog_overrides(doc, draft, raw_w_in, raw_d_in, notes)
    elif kind == "crossdraft":
        _apply_crossdraft_overrides(doc, draft, raw_w_in, raw_d_in, raw_h_in, notes)
    elif kind == "updraft-box":
        _apply_updraft_box_overrides(doc, draft, raw_w_in, raw_d_in, raw_h_in, notes)
    elif kind == "box-gas":
        _apply_box_gas_overrides(doc, draft, raw_w_in, raw_d_in, raw_h_in, notes)
    else:
        _apply_downdraft_fuel_overrides(doc, brief, draft, raw_w_in, raw_d_in, raw_h_in, notes)

    if len(raw_spec.chambers) > 1:
        notes.append(
            {
                "parameter": "multi_chamber_approximation",
                "value": f"{len(raw_spec.chambers)} chambers -> 1",
                "reason": (
                    "Only the primary chamber is modelled as a single-chamber schema: 3 "
                    "masonry assembly."
                ),
            }
        )
    if draft.is_car_kiln or bool(raw_spec.movings):
        notes.append(
            {
                "parameter": "car_kiln_undercarriage",
                "value": "stationary hearth approximation",
                "reason": (
                    "Car kiln rails and wheeled undercarriage are approximated as a stationary "
                    "hearth floor in schema: 3 CAD."
                ),
            }
        )
    has_castable = (
        any(
            layer.construction == "cast" or layer.mix is not None
            for ch in raw_spec.chambers
            for lining in ch.walls
            for layer in lining.layers
        )
        or any(
            layer.construction == "cast" or layer.mix is not None
            for rf in raw_spec.roofs
            for lining in rf.linings
            for layer in lining.layers
        )
        or any(
            layer.construction == "cast" or layer.mix is not None
            for ch in raw_spec.chambers
            if ch.floor_lining is not None
            for layer in ch.floor_lining.layers
        )
    )
    if has_castable:
        notes.append(
            {
                "parameter": "monolithic_castable_approximation",
                "value": "discrete brick courses",
                "reason": (
                    "Monolithic castable linings are tessellated as equivalent-thickness "
                    "discrete refractory courses in schema: 3 CAD."
                ),
            }
        )
    if draft.roof_form == "dome":
        notes.append(
            {
                "parameter": "dome_arch_approximation",
                "value": f"mapped to {kind}",
                "reason": (
                    f"Dome roof geometry is approximated using the {kind} schema: 3 brick template."
                ),
            }
        )
    is_hybrid = draft.heating_kind == "hybrid" or (
        bool(raw_spec.elements)
        and bool(raw_spec.burners or raw_spec.fireboxes or raw_spec.oil_drips or raw_spec.fuels)
    )
    if is_hybrid:
        notes.append(
            {
                "parameter": "hybrid_heating_approximation",
                "value": f"primary burner hardware ({kind})",
                "reason": (
                    "Only the primary heating hardware is placed in schema: 3 CAD; electric "
                    "assist elements are omitted from the brick solid."
                ),
            }
        )

    return kind, doc, baseline_doc, notes


def _build_and_check_yaml(yaml_text: str, model_id: str, tolerance_mm: float) -> dict[str, Any]:
    preview = resolved_preview_from_yaml(
        yaml_text,
        model_id=model_id,
        tolerance_mm=tolerance_mm,
    )
    hits = overlaps(preview["solid"])
    if hits:
        raise ValueError(f"brick-snapped solid has {len(hits)} overlap(s): {hits[0]}")
    return preview


def _restamp_resolved_from_spec(
    cached: ResolvedFromSpec,
    *,
    model_id: str,
    name: str,
) -> ResolvedFromSpec:
    old_name = str(cached.detail["name"])
    if old_name == name and str(cached.detail["id"]) == model_id:
        return cached
    parsed_doc = dict(yaml.safe_load(cached.yaml_text))
    parsed_doc["name"] = name
    new_yaml = yaml.safe_dump(parsed_doc, sort_keys=False, allow_unicode=True)
    new_svg = cached.sheet_svg.replace(html.escape(old_name), html.escape(name))
    new_md = cached.detail["report_markdown"].replace(old_name, name, 1)
    return ResolvedFromSpec(
        kind=cached.kind,
        yaml_text=new_yaml,
        detail={
            **cached.detail,
            "id": model_id,
            "name": name,
            "report_markdown": new_md,
            "source": new_yaml,
        },
        mesh={**cached.mesh, "id": model_id, "name": name},
        sheet_svg=new_svg,
        bom={**cached.bom, "id": model_id, "name": name},
        snapping_notes=cached.snapping_notes,
    )


def resolved_cad_from_spec(
    raw_spec: KilnSpec,
    *,
    tolerance_mm: float = 4.0,
) -> ResolvedFromSpec:
    """Build (with bounded caching) an overlap-free ``schema: 3`` CAD solid from ``raw_spec``."""
    kind, doc, baseline_doc, notes = spec_to_resolved_doc(raw_spec)
    yaml_text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
    slug = "".join(c if c.isalnum() else "-" for c in (raw_spec.id or raw_spec.name).lower()).strip(
        "-"
    )
    model_id = slug or "user-kiln"
    requested_name = str(doc.get("name") or raw_spec.name or model_id)
    geom_yaml = yaml.safe_dump(
        {k: v for k, v in doc.items() if k != "name"},
        sort_keys=False,
        allow_unicode=True,
    )
    cache_key = (hashlib.sha256(geom_yaml.encode("utf-8")).hexdigest(), round(tolerance_mm, 2))

    with _OCCT_LOCK:
        cached = _SPEC_CAD_CACHE.get(cache_key)
        if cached is not None:
            return _restamp_resolved_from_spec(cached, model_id=model_id, name=requested_name)

        final_yaml = yaml_text
        try:
            preview = _build_and_check_yaml(final_yaml, model_id, tolerance_mm)
        except Exception as exc:
            final_yaml = yaml.safe_dump(baseline_doc, sort_keys=False, allow_unicode=True)
            _ = build.loads(final_yaml, label=model_id)
            preview = resolved_preview_from_yaml(
                final_yaml,
                model_id=model_id,
                tolerance_mm=tolerance_mm,
            )
            notes = [
                *notes,
                {
                    "parameter": "overlap_guard_fallback",
                    "value": kind,
                    "reason": (
                        f"User dimensions required conservative baseline brick grid ({exc})."
                    ),
                },
            ]

        bom = bom_from_solid(preview["kiln"], preview["solid"], model_id=model_id)
        result = ResolvedFromSpec(
            kind=kind,
            yaml_text=final_yaml,
            detail=preview["detail"],
            mesh=preview["mesh"],
            sheet_svg=preview["sheet_svg"],
            bom=bom,
            snapping_notes=tuple(notes),
        )
        if cache_key not in _SPEC_CAD_CACHE and len(_SPEC_CAD_CACHE) >= _MAX_SPEC_CAD_CACHE:
            _SPEC_CAD_CACHE.pop(next(iter(_SPEC_CAD_CACHE)))
        _SPEC_CAD_CACHE[cache_key] = result
        return result


def resolved_cad_from_source(
    source: str,
    *,
    tolerance_mm: float = 12.0,
    resolve: bool = True,
) -> dict[str, Any]:
    """Build a ``V2ResolvedCadResponse`` dict from either ``schema: 3`` or ``schema: 2`` YAML."""
    header = yaml.safe_load(source)
    if not isinstance(header, dict):
        raise ValueError("source YAML must decode to a mapping")
    schema = header.get("schema")
    if schema == 3:
        raw_name = str(header.get("name") or header.get("kind") or "inline-kiln")
        slug = "".join(c if c.isalnum() else "-" for c in raw_name.lower()).strip("-") or "inline"
        preview = resolved_preview_from_yaml(
            source,
            model_id=slug,
            tolerance_mm=tolerance_mm,
        )
        bom = bom_from_solid(preview["kiln"], preview["solid"], model_id=slug)
        detail = preview["detail"]
        return {
            "name": detail["name"],
            "kind": detail["kind"],
            "yaml_text": source,
            "part_count": detail["part_count"],
            "total_volume_m3": detail["total_volume_m3"],
            "counts_by_kind": detail["counts_by_kind"],
            "volumes_by_kind_m3": detail["volumes_by_kind_m3"],
            "mesh": preview["mesh"],
            "sheet_svg": preview["sheet_svg"],
            "bom": bom,
            "report_markdown": detail["report_markdown"],
            "snapping_notes": [],
        }

    from kilndesigner.design2 import parse as parse_design2
    from kilndesigner.v2.spec import from_design

    design = parse_design2(source)
    spec = from_design(design)
    _ = resolve
    return resolved_cad_from_spec(spec, tolerance_mm=tolerance_mm).to_dict()


__all__ = [
    "ResolvedFromSpec",
    "clear_spec_cad_cache",
    "resolved_cad_from_source",
    "resolved_cad_from_spec",
    "select_resolved_kind",
    "spec_to_resolved_doc",
]
