"""Reference-backed parametric synthesis directly into ``schema: 3`` brick-by-brick CAD."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

import yaml

from kilndesigner import library
from kilndesigner.catenary import CatenaryCurve
from kilndesigner.resolved import build
from kilndesigner.resolved import elements as resolved_elements
from kilndesigner.resolved.catenary import inside_half_width
from kilndesigner.resolved.laid import IN
from kilndesigner.resolved.solid import overlaps
from kilndesigner.resolved.surface import resolved_preview_from_yaml
from kilndesigner.units import Q_, si
from kilndesigner.v2.synthesize import (
    KilnDesignBrief,
    ReferencePrecedent,
    find_nearest_references,
)

ResolvedKind = Literal["box-electric", "catenary", "groundhog", "crossdraft"]

CONE_TEMP_F: dict[str, int] = {
    "06": 1828,
    "04": 1940,
    "02": 2048,
    "1": 2109,
    "4": 2167,
    "6": 2232,
    "8": 2305,
    "9": 2336,
    "10": 2345,
    "11": 2361,
    "12": 2383,
}


def _cone_spec(cone_label: str) -> tuple[str, int]:
    key = cone_label.strip().upper().replace("CONE", "").strip()
    if key in CONE_TEMP_F:
        return key, CONE_TEMP_F[key]
    return "10", 2345


def _snap_steps(
    target_in: float, step_in: float, min_steps: int, max_steps: int | None = None
) -> float:
    n = max(min_steps, round(target_in / step_in))
    if max_steps is not None:
        n = min(max(min_steps, max_steps), n)
    return round(n * step_in, 4)


def _select_kernel(brief: KilnDesignBrief) -> ResolvedKind:
    if brief.fuel_kind == "electric":
        return "box-electric"
    if brief.draft_kind == "catenary" or brief.roof_preference == "catenary":
        return "catenary"
    if brief.fuel_kind == "wood":
        return "groundhog"
    return "crossdraft"


def _hours_scale(brief: KilnDesignBrief, ref_hours: float) -> float:
    if brief.target_firing_hours is None or brief.target_firing_hours <= 0:
        return 1.0
    return min(max(ref_hours / float(brief.target_firing_hours), 0.7), 1.8)


def _common_sources() -> dict[str, str]:
    return {
        "synth-brief": "User engineering brief synthesized with Design 3 brick-by-brick sizing",
        "hwi-shapes": "HarbisonWalker Modern Refractory Practice: 9 in standard brick series",
        "olsen-rules": "Olsen, The Kiln Book, 4th ed.: firing rate & flue-to-port scaling rules",
        "cibse": "CIBSE Guide Table C3.7 normal emissivities",
    }


def _select_box_electric_coils(
    w_in: float,
    d_in: float,
    h_in: float,
    power_w: float,
    phase: int,
    cone_f: int,
) -> tuple[int, int, int, int]:
    """Select balanced voltage, coil topology, and AWG meeting Kanthal & groove constraints."""
    voltage_v = 480 if power_w > 42000 else 240
    t_k = float(si(Q_(cone_f, "degF"), "K"))
    alloy = library.alloy("kanthal-a1")
    w_m = w_in * IN
    d_m = d_in * IN
    h_m = h_in * IN
    coil_ratio = 5.5

    raw_candidates = (
        ((6, 2), (9, 3), (8, 2), (12, 2), (12, 1), (16, 1))
        if phase == 1
        else ((12, 2), (12, 1), (18, 2), (18, 1), (24, 2), (24, 1), (30, 1), (36, 1))
    )
    candidates = [
        (cnt, ins)
        for cnt, ins in raw_candidates
        if (cnt % (phase * ins) == 0 if phase == 3 else cnt % ins == 0)
    ]
    gauges = (11, 12, 10, 9, 13, 8, 14)

    best: tuple[float, int, int, int] | None = None
    for cnt, ins in candidates:
        coil_p = power_w / cnt
        coil_v = voltage_v / ins
        for gauge in gauges:
            d_wire = si(library.awg_diameter(gauge), "m")
            worked = resolved_elements.wire(alloy, coil_p, coil_v, d_wire, t_k)
            coil_od = d_wire * (coil_ratio + 2.0)
            groove_h = coil_od * resolved_elements.GROOVE_OVER_COIL
            grooves_on_wall = max(1, math.floor((h_m - 0.05) / (2.5 * groove_h)))
            total_groove_len = grooves_on_wall * ((d_m - 0.08) * 2.0 + (w_m - 0.08))
            groove_run = total_groove_len / cnt
            if worked.length <= 1.35 * groove_run:
                continue
            mean_d = coil_od - d_wire
            turns = math.sqrt(worked.length**2 - groove_run**2) / (math.pi * mean_d)
            pitch_ratio = (groove_run / turns) / d_wire
            surf_load_w_in2 = coil_p / (math.pi * d_wire * worked.length) * (IN**2)
            score = (
                abs(pitch_ratio - 2.8)
                + max(0.0, surf_load_w_in2 - 10.0) * 2.0
                + (0.2 if ins == 1 else 0.0)
            )
            if best is None or score < best[0]:
                best = (score, cnt, ins, gauge)

    if best is not None:
        return voltage_v, best[1], best[2], best[3]
    fallback_cnt, fallback_ins = candidates[-1]
    return voltage_v, fallback_cnt, fallback_ins, 14


def _box_electric_doc(brief: KilnDesignBrief) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ware_m3 = max(float(brief.ware_volume_l) / 1000.0, 0.04)
    target_in3 = (ware_m3 / 0.55) / (IN**3)
    side_in = target_in3 ** (1.0 / 3.0)
    wall_in, bak_in = 4.5, 1.0
    max_steps = (
        int(max(13.5, brief.max_outer_width_m / IN - 2 * (wall_in + bak_in)) // 4.5)
        if brief.max_outer_width_m is not None
        else None
    )
    w_in = _snap_steps(side_in, 4.5, 3, max_steps)
    d_in = _snap_steps(max(side_in * 1.05, target_in3 / (w_in * max(15.0, side_in))), 4.5, 3)
    h_in = _snap_steps(max(15.0, target_in3 / (w_in * d_in)), 2.5, 6)
    ch_ft3 = (w_in * d_in * h_in) / 1728.0
    power_w = round(max(6000.0, 1650.0 * ch_ft3 * _hours_scale(brief, 9.0)))
    phase = 3 if power_w > 18000 else 1
    cone_key, cone_f = _cone_spec(brief.target_cone)
    voltage_v, count, in_series, gauge = _select_box_electric_coils(
        w_in, d_in, h_in, power_w, phase, cone_f
    )
    frame_angle = "L2-1/2x2-1/2x1/4" if w_in >= 36.0 else "L2x2x3/16"
    doc: dict[str, Any] = {
        "schema": 3,
        "kind": "box-electric",
        "name": brief.name,
        "sources": _common_sources(),
        "figures": {
            "synth-profile": {
                "title": f"{brief.name} brick-snapped electric front-loader",
                "page": "Synthesized from engineering brief",
                "kind": "schematic",
                "camera_side": "oblique-front-right",
            }
        },
        "questions": {
            "brick-snapping": {
                "ask": "What brick-snapped IFB chamber and NEC circuit reach target cone?",
                "taken": (
                    f"{w_in:g} x {d_in:g} x {h_in:g} in chamber"
                    f" at {power_w} W ({phase}-phase {voltage_v} V)"
                ),
                "impact": "brick course alignment, coil surface load, and heating rate",
            }
        },
        "unmodeled": [
            {
                "fact": "Door latches, SSR relay box, and Type-K thermocouple",
                "source": "synth-brief",
                "disposition": "out-of-scope",
                "why": (
                    "Masonry lining, backup blanket, coils, and angle frame capture"
                    " structural/thermal model."
                ),
            }
        ],
        "brick": {
            "length": {"value": "9 in", "source": "hwi-shapes"},
            "width": {"value": "4.5 in", "source": "hwi-shapes"},
            "thickness": {"value": "2.5 in", "source": "hwi-shapes"},
        },
        "chamber": {
            "width": {"value": f"{w_in:g} in", "source": "synth-brief"},
            "depth": {"value": f"{d_in:g} in", "source": "synth-brief"},
            "height": {"value": f"{h_in:g} in", "source": "synth-brief"},
            "wall": {"value": "4.5 in", "choice": "standard 4.5 in JM26 IFB hot face"},
            "backup": {"value": "1 in", "choice": "1 in Kaowool ceramic fiber backing"},
            "material": {"value": "ifb-jm26", "choice": "Cone 10 rated insulating firebrick"},
            "backup_material": {
                "value": "kaowool-blanket-8pcf",
                "choice": "low-conductivity blanket",
            },
        },
        "roof": {
            "thickness": {"value": "4.5 in", "choice": "matches chamber wall thickness"},
            "backup": {"value": "1 in", "choice": "matches wall backup"},
            "material": {"value": "ifb-jm26", "choice": "as walls"},
            "backup_material": {"value": "kaowool-blanket-8pcf", "choice": "as walls"},
        },
        "floor": {
            "thickness": {"value": "4.5 in", "choice": "IFB hearth slab"},
            "backup": {"value": "2.5 in", "choice": "rigid IFB base course"},
            "material": {"value": "ifb-jm26", "choice": "as walls"},
            "backup_material": {"value": "ifb-k23", "choice": "load-bearing backup IFB"},
        },
        "door": {
            "thickness": {"value": "4.5 in", "choice": "full-brick plug door"},
            "backup": {"value": "1 in", "choice": "matches wall backup"},
            "material": {"value": "ifb-jm26", "choice": "as walls"},
            "backup_material": {"value": "kaowool-blanket-8pcf", "choice": "as walls"},
            "hinged": {"value": 1, "choice": "hinged steel-framed front door"},
            "gasket": {"value": "0.25 in", "choice": "ceramic fiber door gasket"},
        },
        "elements": {
            "power": {"value": f"{power_w} W", "source": "synth-brief"},
            "voltage": {"value": f"{voltage_v} V", "choice": f"standard {voltage_v} V kiln supply"},
            "phase": {"value": phase, "choice": "single or 3-phase delta by power level"},
            "count": {"value": count, "choice": "coils distributed across heated walls"},
            "in_series": {"value": in_series, "choice": "parallel branch balance for surface load"},
            "alloy": {"value": "kanthal-a1", "choice": "high-temp Kanthal A-1"},
            "wire_gauge": {"value": gauge, "choice": "selected for conservative W/in2"},
            "coil_ratio": {"value": 5.5, "choice": "standard winding arbor ratio"},
            "heated_walls": [
                {"value": "left", "choice": "side element grooves"},
                {"value": "right", "choice": "side element grooves"},
                {"value": "back", "choice": "back wall element grooves"},
            ],
        },
        "frame": {"angle": {"value": frame_angle, "source": "olsen-rules"}},
        "shell": {"steel_emissivity": {"value": 0.79, "source": "cibse"}},
        "load": {
            "ware": {"value": f"{round(max(25.0, ch_ft3 * 12.0))} lb", "source": "synth-brief"},
            "shelves": {
                "value": f"{round(max(15.0, ch_ft3 * 6.0))} lb",
                "choice": "cordierite shelves",
            },
            "material": {
                "value": "firebrick-medium-duty-smithfield",
                "choice": "VDI fireclay stand-in",
            },
        },
        "site": {
            "ambient": {"value": "70 degF", "choice": "indoor studio ambient"},
            "elevation": {"value": "0 ft", "choice": "sea-level baseline"},
        },
        "rating": {
            "cone": {"value": cone_key, "source": "synth-brief"},
            "temperature": {"value": f"{cone_f} degF", "source": "synth-brief"},
        },
    }
    rationale = [
        {
            "parameter": "kernel",
            "value": "box-electric (schema: 3)",
            "reason": "Electric heat routes to coursed IFB electric box kiln in steel frame.",
        },
        {
            "parameter": "chamber_dimensions",
            "value": f"{w_in:g} x {d_in:g} x {h_in:g} in ({ch_ft3:.1f} cu ft)",
            "reason": "Snapped to 4.5 in plan modules and 2.5 in brick courses for 55% ware fill.",
        },
        {
            "parameter": "elements",
            "value": (
                f"{power_w / 1000:.2f} kW, {phase}-phase {voltage_v} V ({count} coils, AWG {gauge})"
            ),
            "reason": "Chamber-volume power scaling within Kanthal A-1 surface load limits.",
        },
    ]
    return doc, rationale


def _catenary_doc(brief: KilnDesignBrief) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ware_m3 = max(float(brief.ware_volume_l) / 1000.0, 0.06)
    target_in3 = (ware_m3 / 0.55) / (IN**3)
    side_in = target_in3 ** (1.0 / 3.0)
    max_steps = (
        int(max(27.0, brief.max_outer_width_m / IN - 13.0) // 4.5)
        if brief.max_outer_width_m is not None
        else None
    )
    w_in = _snap_steps(max(27.0, side_in), 4.5, 6, max_steps)
    h_in = max(w_in + 4.5, _snap_steps(max(w_in * 1.15, side_in * 1.25), 2.5, 12))
    curve = CatenaryCurve(w_in * IN, h_in * IN)
    d_in = _snap_steps(max(w_in * 0.9, target_in3 / (0.64 * w_in * h_in)), 4.5, 6)

    door_h_in = _snap_steps(0.60 * h_in, 2.5, 8, int((h_in - 5.0) // 2.5))
    half_at_door_in = inside_half_width(curve, door_h_in * IN) / IN
    door_w_in = min(
        _snap_steps(1.3 * half_at_door_in, 4.5, 3),
        round(max(9.0, math.floor((2.0 * half_at_door_in - 1.5) / 2.25) * 2.25), 4),
    )

    sh_in = min(door_h_in, round(0.55 * h_in, 1))
    sw_max = 2.0 * (inside_half_width(curve, sh_in * IN) / IN) - 2.5
    sw_in = round(max(9.0, min(door_w_in - 2.0, sw_max)), 1)
    sd_in = round(max(13.5, d_in - 9.0), 1)
    ex_w_in = round(min(4.5, max(2.5, inside_half_width(curve, 3.0 * IN) / IN - 2.5)), 2)

    ch_ft3 = (curve.area * d_in * IN) / (0.3048**3)
    rate_btu_ft3 = round(10_000.0 * _hours_scale(brief, 8.0))
    fuel_name = "natural-gas" if brief.fuel_kind == "natural_gas" else "propane"
    ch_side = 11.25 if ch_ft3 >= 30.0 else 9.0
    ch_h_ft = max(10, round(2.2 * h_in / 12.0))

    cone_key, cone_f = _cone_spec(brief.target_cone)
    doc: dict[str, Any] = {
        "schema": 3,
        "kind": "catenary",
        "name": brief.name,
        "sources": _common_sources(),
        "figures": {
            "synth-catenary": {
                "title": f"{brief.name} self-supporting brick catenary vault",
                "page": "Synthesized from engineering brief",
                "kind": "schematic",
                "camera_side": "oblique-front-right",
            }
        },
        "questions": {
            "catenary-profile": {
                "ask": "What catenary span, height, and exit flue area match the ware envelope?",
                "taken": f"{w_in:g} x {h_in:g} x {d_in:g} in catenary ({ch_ft3:.1f} cu ft)",
                "impact": "self-supporting thrust equilibrium and passive stack draw",
            }
        },
        "unmodeled": [
            {
                "fact": "External burner valves, gas regulator train, and steel door frame",
                "source": "synth-brief",
                "disposition": "out-of-scope",
                "why": (
                    "Catenary brick arch, end walls, flues, and chimney carry full masonry"
                    " & thermal physics."
                ),
            }
        ],
        "brick": {
            "length": {"value": "9 in", "source": "hwi-shapes"},
            "width": {"value": "4.5 in", "source": "hwi-shapes"},
            "thickness": {"value": "2.5 in", "source": "hwi-shapes"},
        },
        "chamber": {
            "width": {"value": f"{w_in:g} in", "source": "synth-brief"},
            "depth": {"value": f"{d_in:g} in", "source": "synth-brief"},
            "height": {"value": f"{h_in:g} in", "source": "synth-brief"},
        },
        "arch": {
            "thickness": {"value": "4.5 in", "choice": "single 4.5 in IFB catenary ring"},
            "rings": {"value": 1, "choice": "single arch ring"},
            "backup": {"value": "2 in", "choice": "Kaowool outer blanket"},
            "material": {"value": "ifb-jm26", "choice": "Cone 10 IFB arch brick"},
            "backup_material": {"value": "kaowool-blanket-8pcf", "choice": "insulating backup"},
        },
        "end_walls": {
            "thickness": {"value": "4.5 in", "choice": "hot face IFB"},
            "backup": {"value": "4.5 in", "choice": "K23 outer IFB"},
            "material": {"value": "ifb-jm26", "choice": "as arch"},
            "backup_material": {"value": "ifb-k23", "choice": "outer insulation"},
        },
        "floor": {
            "thickness": {"value": "2.5 in", "choice": "dense hard firebrick floor course"},
            "backup": {"value": "4.5 in", "choice": "IFB sub-floor insulation"},
            "material": {"value": "hard-firebrick-kx99", "choice": "durable hearth brick"},
            "backup_material": {"value": "ifb-k23", "choice": "sub-floor insulation"},
        },
        "door": {
            "width": {"value": f"{door_w_in:g} in", "choice": "clears catenary haunches"},
            "height": {"value": f"{door_h_in:g} in", "choice": "clears catenary curve"},
            "thickness": {"value": "9 in", "choice": "flush with 9 in composite end wall"},
            "material": {"value": "ifb-jm26", "choice": "2600 F IFB door"},
        },
        "ports": {
            "burner_count": {"value": 2, "source": "olsen-rules"},
            "port_width": {"value": "3 in", "choice": "two lower front burner ports"},
            "port_height": {"value": "3 in", "choice": "square burner ports"},
            "port_z": {"value": "4.5 in", "choice": "above hearth top"},
            "in_door": {"value": 1, "choice": "ports placed in bricked front door"},
            "port_spacing": {
                "value": f"{round(0.6 * door_w_in, 1):g} in",
                "choice": "symmetric pair",
            },
        },
        "exits": {
            "count": {"value": 2, "source": "olsen-rules"},
            "width": {"value": f"{ex_w_in:g} in", "source": "olsen-rules"},
            "height": {"value": "3 in", "source": "olsen-rules"},
        },
        "chimney": {
            "box_depth": {"value": "4.5 in", "choice": "rear collection channel"},
            "box_height": {"value": "6 in", "choice": "clears exit flues"},
            "width": {"value": f"{ch_side:g} in", "source": "olsen-rules"},
            "depth": {"value": f"{ch_side:g} in", "source": "olsen-rules"},
            "height": {"value": f"{ch_h_ft} ft", "choice": "passive stack height"},
            "wall": {"value": "4.5 in", "choice": "half-brick stack wall"},
            "material": {"value": "building-brick-common", "choice": "common masonry chimney"},
            "damper_thickness": {"value": "1 in", "choice": "refractory slide damper"},
            "damper_material": {
                "value": "firebrick-high-duty-jet-dp",
                "choice": "dense damper slab",
            },
        },
        "burners": {
            "fuel": {"value": fuel_name, "source": "synth-brief"},
            "firing_rate": {"value": f"{rate_btu_ft3} Btu/hr/ft**3", "source": "olsen-rules"},
            "air_ratio": {
                "value": 1.15 if brief.atmosphere != "oxidation" else 1.1,
                "source": "synth-brief",
            },
        },
        "plumbing": {
            "topology": {"value": "venturi", "choice": "atmospheric venturi gas manifold"},
            "supply_run": {"value": "20 ft", "choice": "standard studio regulator-to-kiln run"},
            "tank_type": {
                "value": "250gal" if fuel_name == "propane" else "line",
                "choice": "vaporization tank or utility gas line",
            },
        },
        "setting": {
            "width": {"value": f"{sw_in:g} in", "source": "synth-brief"},
            "depth": {"value": f"{sd_in:g} in", "source": "synth-brief"},
            "height": {"value": f"{sh_in:g} in", "source": "synth-brief"},
        },
        "shell": {"brick_emissivity": {"value": 0.93, "source": "cibse"}},
        "load": {
            "ware": {"value": f"{round(max(40.0, ch_ft3 * 12.0))} lb", "source": "synth-brief"},
            "shelves": {
                "value": f"{round(max(20.0, ch_ft3 * 6.0))} lb",
                "choice": "mullite shelves",
            },
            "material": {
                "value": "firebrick-medium-duty-smithfield",
                "choice": "VDI fireclay stand-in",
            },
        },
        "site": {
            "ambient": {"value": "70 degF", "choice": "studio ambient"},
            "elevation": {"value": "0 ft", "choice": "sea-level baseline"},
        },
        "rating": {
            "cone": {"value": cone_key, "source": "synth-brief"},
            "temperature": {"value": f"{cone_f} degF", "source": "synth-brief"},
        },
    }
    rationale = [
        {
            "parameter": "kernel",
            "value": "catenary (schema: 3)",
            "reason": (
                "Catenary brief routes to thrust-free brick catenary arch with passive chimney."
            ),
        },
        {
            "parameter": "chamber_dimensions",
            "value": f"{w_in:g} x {d_in:g} x {h_in:g} in ({ch_ft3:.1f} cu ft)",
            "reason": (
                "Self-supporting catenary profile sized for ware volume and door curve clearance."
            ),
        },
        {
            "parameter": "firing_rate",
            "value": f"{rate_btu_ft3:,} BTU/ft3/hr ({fuel_name})",
            "reason": "Olsen Rule 1 volumetric firing rate scaled for requested firing duration.",
        },
    ]
    return doc, rationale


def _groundhog_doc(brief: KilnDesignBrief) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ware_m3 = max(float(brief.ware_volume_l) / 1000.0, 0.08)
    target_in3 = (ware_m3 / 0.55) / (IN**3)
    side_in = target_in3 ** (1.0 / 3.0)
    max_steps = (
        int(max(36.0, brief.max_outer_width_m / IN - 18.0) // 4.5)
        if brief.max_outer_width_m is not None
        else None
    )
    w_in = _snap_steps(max(45.0, side_in * 1.15), 4.5, 8, max_steps)
    crown_in = round(0.5 * w_in, 4)
    step_in = 15.0
    sect_in2 = 0.5 * math.pi * crown_in**2
    ware_len_in = _snap_steps(max(45.0, target_in3 / sect_in2), 4.5, 10)
    firebox_in = _snap_steps(max(27.0, 0.55 * ware_len_in), 4.5, 6)
    door_w_in = 18.0 if w_in >= 45.0 else 13.5
    max_dh = step_in + math.sqrt(max(1.0, crown_in**2 - (door_w_in / 2.0) ** 2)) - 1.5
    door_h_in = _snap_steps(min(30.0, max_dh), 2.5, 7, int(max_dh // 2.5))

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
    ch_h_ft = max(8, round(w_in / 6.0))
    ch_ft3 = (sect_in2 * ware_len_in) / 1728.0

    cone_key, cone_f = _cone_spec(brief.target_cone)
    doc: dict[str, Any] = {
        "schema": 3,
        "kind": "groundhog",
        "name": brief.name,
        "sources": _common_sources(),
        "figures": {
            "synth-groundhog": {
                "title": f"{brief.name} wood-fired tunnel groundhog kiln",
                "page": "Synthesized from engineering brief",
                "kind": "schematic",
                "camera_side": "oblique-front-right",
            }
        },
        "questions": {
            "groundhog-vault": {
                "ask": (
                    "What barrel vault span, step firebox, and passive stack draw suit wood firing?"
                ),
                "taken": (
                    f"{w_in:g} in semicircular vault x {ware_len_in:g} in ware floor"
                    f" + {firebox_in:g} in firebox"
                ),
                "impact": "setting clearance below half-circle vault and passive chimney air draw",
            }
        },
        "unmodeled": [
            {
                "fact": "Timber shed roof over kiln and loose earth vault cover",
                "source": "synth-brief",
                "disposition": "defer",
                "why": (
                    "Bare firebrick vault, end walls, riser, inlets, exits, and chimney"
                    " are modeled explicitly."
                ),
            }
        ],
        "chamber": {
            "width": {"value": f"{w_in:g} in", "source": "synth-brief"},
            "length": {"value": f"{ware_len_in:g} in", "source": "synth-brief"},
            "crown": {"value": f"{crown_in:g} in", "choice": "semicircular barrel vault"},
            "vault": {"value": "4.5 in", "choice": "half-brick arch ring"},
            "over": {"value": "2.5 in", "choice": "flat course laid over ring"},
            "material": {
                "value": "firebrick-medium-duty-smithfield",
                "choice": "wood-duty firebrick",
            },
        },
        "firebox": {
            "length": {"value": f"{firebox_in:g} in", "source": "synth-brief"},
            "step": {"value": f"{step_in:g} in", "choice": "six brick courses below ware floor"},
            "riser": {"value": "4.5 in", "choice": "half-brick retaining wall"},
            "wall": {"value": "9 in", "choice": "one-brick footing bearing 7 in vault"},
        },
        "ends": {
            "thickness": {"value": "9 in", "choice": "full-brick front & back end walls"},
            "material": {"value": "firebrick-medium-duty-smithfield", "choice": "as vault"},
        },
        "door": {
            "width": {"value": f"{door_w_in:g} in", "choice": "two-brick wide bricked door"},
            "height": {"value": f"{door_h_in:g} in", "choice": "clears semicircular vault inside"},
            "left": {"value": "0 in", "choice": "centered front door"},
        },
        "inlets": {
            "count": {"value": 6, "choice": "symmetric front draft openings"},
            "in_door": {"value": 2, "choice": "two inlets in door bricking"},
            "width": {"value": "4.5 in", "source": "hwi-shapes"},
            "height": {"value": "7.5 in", "choice": "three courses high on firebox floor"},
            "spacing": {"value": "even", "choice": "evenly spaced each side of door"},
        },
        "exits": {
            "width": {"value": "4.5 in", "source": "hwi-shapes"},
            "height": {"value": "6 in", "choice": "fits safely under vault curve"},
            "places": [
                {"value": f"{x:g} in", "choice": "symmetric rear flue row"} for x in exit_places
            ],
        },
        "chimney": {
            "depth": {"value": "9 in", "choice": "chamber-wide chimney throat"},
            "height": {"value": f"{ch_h_ft} ft", "choice": "natural wood-fire draft"},
            "wall": {"value": "4.5 in", "choice": "half-brick stack wall"},
            "material": {"value": "building-brick-common", "choice": "common brick stack"},
        },
        "floor": {
            "thickness": {"value": "2.5 in", "choice": "flat brick floor on fill/soil"},
            "material": {"value": "firebrick-medium-duty-smithfield", "choice": "as walls"},
            "ground_hours": {"value": "12 h", "choice": "12-hour transient soil soak"},
        },
        "bank": {
            "height": {"value": "12 in", "choice": "stone buttress along vault feet"},
            "width": {"value": "12 in", "choice": "stone embankment width"},
            "material": {"value": "granite", "choice": "field stone buttress"},
        },
        "setting": {
            "width": {"value": f"{s_w_in:g} in", "source": "synth-brief"},
            "depth": {"value": f"{s_d_in:g} in", "source": "synth-brief"},
            "under": {"value": "4 in", "choice": "flame clearance under vault"},
            "piece": {"value": "9 in", "choice": "9 in diameter ware column"},
            "across": {"value": across, "choice": "columns across setting"},
            "along": {"value": along, "choice": "rows along ware floor"},
        },
        "fire": {
            "moisture": {"value": 0.15, "choice": "seasoned air-dried wood (15% wet basis)"},
            "heating_value": {"value": "19.0 MJ/kg", "choice": "oven-dry hardwood HHV"},
            "air_ratio": {"value": 1.25, "choice": "clear stoking excess air"},
            "reducing_ratio": {
                "value": 0.9 if brief.atmosphere != "oxidation" else 1.05,
                "source": "synth-brief",
            },
            "reduce_from": {"value": "1000 degC", "choice": "body reduction onset"},
            "climb": {"value": "120 delta_degC/hour", "choice": "paced wood stoking climb"},
        },
        "shell": {"brick_emissivity": {"value": 0.93, "source": "cibse"}},
        "load": {
            "ware": {"value": f"{round(max(60.0, ch_ft3 * 12.0))} lb", "source": "synth-brief"},
            "shelves": {
                "value": f"{round(max(30.0, ch_ft3 * 6.0))} lb",
                "choice": "silicon carbide furniture",
            },
            "material": {
                "value": "firebrick-medium-duty-smithfield",
                "choice": "VDI fireclay stand-in",
            },
        },
        "site": {
            "ambient": {"value": "70 degF", "choice": "outdoor shed ambient"},
            "elevation": {"value": "0 ft", "choice": "sea-level baseline"},
        },
        "rating": {
            "cone": {"value": cone_key, "source": "synth-brief"},
            "temperature": {"value": f"{cone_f} degF", "source": "synth-brief"},
        },
    }
    rationale = [
        {
            "parameter": "kernel",
            "value": "groundhog (schema: 3)",
            "reason": "Wood-fired brief routes to brick-by-brick groundhog vault kiln.",
        },
        {
            "parameter": "chamber_dimensions",
            "value": (
                f"{w_in:g} in span x {ware_len_in:g} in ware floor + {firebox_in:g} in firebox"
            ),
            "reason": (
                "Half-circle firebrick vault sized to clear ware stack and passive flue draw."
            ),
        },
    ]
    return doc, rationale


def _crossdraft_doc(brief: KilnDesignBrief) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ware_m3 = max(float(brief.ware_volume_l) / 1000.0, 0.05)
    target_in3 = (ware_m3 / 0.55) / (IN**3)
    side_in = target_in3 ** (1.0 / 3.0)
    dense = brief.atmosphere == "salt_soda" or brief.fuel_kind == "oil"
    wall_in = 9.0 if dense else 4.5
    bak_in = 0.0 if dense else 2.5
    mat = "firebrick-medium-duty-smithfield" if dense else "ifb-jm26"

    max_steps = (
        int(max(27.0, brief.max_outer_width_m / IN - 2 * (wall_in + bak_in)) // 4.5)
        if brief.max_outer_width_m is not None
        else None
    )
    w_in = _snap_steps(max(27.0, side_in), 4.5, 6, max_steps)
    d_in = _snap_steps(max(36.0, side_in * 1.2), 4.5, 8)
    h_in = _snap_steps(max(22.5, target_in3 / (w_in * d_in)), 2.5, 9)
    rise_in = round(min(w_in * 0.45, max(4.5, 0.22 * w_in)), 2)

    door_w_in = min(27.0, _snap_steps(d_in - 18.0, 4.5, 4))
    door_h_in = _snap_steps(min(h_in - 2.5, 0.85 * h_in), 2.5, 7)
    from_front_in = round(0.5 * d_in + 4.5, 2)
    ch_ft3 = ((w_in * h_in + 0.67 * w_in * rise_in) * d_in) / 1728.0
    base_rate = 11_000.0 if dense else 9_500.0
    rate_btu_ft3 = round(base_rate * _hours_scale(brief, 8.0))
    fuel_name = "natural-gas" if brief.fuel_kind == "natural_gas" else "propane"
    fuel_note = (
        f" (propane curve standing in for {brief.fuel_kind})"
        if brief.fuel_kind in ("oil", "hybrid_electric_gas")
        else ""
    )
    ch_side = 11.25 if ch_ft3 >= 25.0 else 9.0
    ch_h_ft = max(10, round((h_in + rise_in) / 4.0))

    cone_key, cone_f = _cone_spec(brief.target_cone)
    doc: dict[str, Any] = {
        "schema": 3,
        "kind": "crossdraft",
        "name": brief.name,
        "sources": _common_sources(),
        "figures": {
            "synth-crossdraft": {
                "title": f"{brief.name} cross-draft sprung-arch kiln",
                "page": "Synthesized from engineering brief",
                "kind": "schematic",
                "camera_side": "oblique-front-right",
            }
        },
        "questions": {
            "lining-duty": {
                "ask": "Does atmosphere/fuel ask for dense 9 in fireclay or IFB + K23 backup?",
                "taken": f"{mat} ({wall_in:g} in) + {bak_in:g} in backup with bagwall firebox",
                "impact": "thermal storage, salt/oil durability, and Cone 10 climb rate",
            }
        },
        "unmodeled": [
            {
                "fact": "Burner nozzles, manifolds, and door latch bars",
                "source": "synth-brief",
                "disposition": "out-of-scope",
                "why": (
                    "Coursed walls, bagwall, sprung arch, steel buckstays, flues, and chimney"
                    " carry full geometry & draft."
                ),
            }
        ],
        "brick": {
            "length": {"value": "9 in", "source": "hwi-shapes"},
            "width": {"value": "4.5 in", "source": "hwi-shapes"},
            "thickness": {"value": "2.5 in", "source": "hwi-shapes"},
        },
        "chamber": {
            "width": {"value": f"{w_in:g} in", "source": "synth-brief"},
            "depth": {"value": f"{d_in:g} in", "source": "synth-brief"},
            "height": {"value": f"{h_in:g} in", "source": "synth-brief"},
            "wall": {"value": f"{wall_in:g} in", "choice": "lining thickness for fuel & duty"},
            "backup": {"value": f"{bak_in:g} in", "choice": "outer insulation course"},
            "material": {"value": mat, "choice": "high-alumina or insulating brick by duty"},
            **(
                {"backup_material": {"value": "ifb-k23", "choice": "2300 F backup IFB"}}
                if bak_in > 0
                else {}
            ),
        },
        "arch": {
            "spans": {"value": "across", "choice": "transverse sprung arch on skewbacks"},
            "rise": {"value": f"{rise_in:g} in", "source": "olsen-rules"},
            "thickness": {"value": "4.5 in", "choice": "standard single-ring sprung arch"},
            "rings": {"value": 1, "choice": "single 4.5 in arch ring"},
            "backup": {"value": "2.5 in", "choice": "arch backup layer"},
            "material": {"value": mat, "choice": "as walls"},
            "backup_material": {"value": "ifb-k23", "choice": "insulating arch backup"},
        },
        "firebox": {
            "depth": {"value": "9 in", "choice": "front firing zone ahead of bagwall"},
            "pit_depth": {"value": "7.5 in", "choice": "recessed firebox pit"},
            "bagwall_height": {"value": "12.5 in", "choice": "five courses protecting ware"},
            "bagwall_thickness": {"value": "4.5 in", "choice": "half-brick bagwall"},
            "material": {
                "value": "firebrick-medium-duty-smithfield",
                "choice": "dense flame-impingement brick",
            },
        },
        "floor": {
            "thickness": {"value": "4.5 in", "choice": "brick chamber floor"},
            "backup": {"value": "2.5 in", "choice": "sub-floor insulation"},
            "material": {"value": mat, "choice": "as walls"},
            "backup_material": {"value": "ifb-k23", "choice": "as backup"},
        },
        "door": {
            "side": {
                "value": "right",
                "choice": "side access clear of front burners & back chimney",
            },
            "width": {"value": f"{door_w_in:g} in", "choice": "brick-snapped door width"},
            "height": {"value": f"{door_h_in:g} in", "choice": "clears springing line"},
            "thickness": {"value": f"{wall_in + bak_in:g} in", "choice": "flush with side wall"},
            "from_front": {"value": f"{from_front_in:g} in", "choice": "centered in ware chamber"},
            "material": {"value": mat, "choice": "as walls"},
        },
        "ports": {
            "burner_count": {"value": 4, "source": "olsen-rules"},
            "port_width": {"value": "4.5 in", "source": "hwi-shapes"},
            "port_height": {"value": "5 in", "choice": "two-course front burner port"},
            "port_z": {"value": "-5 in", "choice": "within firebox pit"},
            "in_door": {"value": 0, "choice": "ports on front firebox wall"},
            "salt_count": {
                "value": 4 if brief.atmosphere == "salt_soda" else 0,
                "source": "synth-brief",
            },
            "salt_diameter": {
                "value": "2 in" if brief.atmosphere == "salt_soda" else "0 in",
                "choice": "salt ports when salting",
            },
            "spy_count": {"value": 2, "choice": "peep holes through side"},
            "spy_diameter": {"value": "1.5 in", "choice": "standard spy plug"},
        },
        "exits": {
            "count": {"value": 4, "source": "olsen-rules"},
            "width": {"value": "4.5 in", "source": "hwi-shapes"},
            "height": {"value": "6 in", "choice": "four bottom exit flues"},
        },
        "chimney": {
            "box_depth": {"value": "9 in", "choice": "rear collection channel"},
            "box_height": {"value": "10 in", "choice": "clears 6 in exit flues"},
            "width": {"value": f"{ch_side:g} in", "source": "olsen-rules"},
            "depth": {"value": f"{ch_side:g} in", "source": "olsen-rules"},
            "height": {"value": f"{ch_h_ft} ft", "choice": "passive stack height"},
            "wall": {"value": "4.5 in", "choice": "half-brick stack wall"},
            "material": {"value": "building-brick-common", "choice": "masonry stack"},
            "damper_thickness": {"value": "1 in", "choice": "slide damper"},
            "damper_material": {
                "value": "firebrick-high-duty-jet-dp",
                "choice": "dense damper blade",
            },
        },
        "frame": {
            "corner": {"value": "L3x3x1/4", "source": "olsen-rules"},
            "tie": {"value": "L2x2x1/4", "source": "olsen-rules"},
        },
        "burners": {
            "fuel": {"value": fuel_name, "source": "synth-brief"},
            "firing_rate": {"value": f"{rate_btu_ft3} Btu/hr/ft**3", "source": "olsen-rules"},
            "air_ratio": {
                "value": 1.1
                if brief.atmosphere == "oxidation"
                else 0.98
                if brief.atmosphere == "reduction"
                else 1.05,
                "source": "synth-brief",
            },
        },
        "plumbing": {
            "topology": {"value": "venturi", "choice": "atmospheric venturi gas manifold"},
            "supply_run": {"value": "20 ft", "choice": "standard studio regulator-to-kiln run"},
            "tank_type": {
                "value": "250gal" if fuel_name == "propane" else "line",
                "choice": "vaporization tank or utility gas line",
            },
        },
        "setting": {
            "width": {"value": f"{round(w_in - 9.0, 1):g} in", "source": "synth-brief"},
            "depth": {"value": f"{round(d_in - 13.5, 1):g} in", "source": "synth-brief"},
            "height": {"value": f"{round(h_in - 2.5, 1):g} in", "source": "synth-brief"},
        },
        "shell": {"brick_emissivity": {"value": 0.93, "source": "cibse"}},
        "load": {
            "ware": {"value": f"{round(max(40.0, ch_ft3 * 12.0))} lb", "source": "synth-brief"},
            "shelves": {
                "value": f"{round(max(20.0, ch_ft3 * 6.0))} lb",
                "choice": "mullite shelves",
            },
            "material": {
                "value": "firebrick-medium-duty-smithfield",
                "choice": "VDI fireclay stand-in",
            },
        },
        "site": {
            "ambient": {"value": "70 degF", "choice": "studio ambient"},
            "elevation": {"value": "0 ft", "choice": "sea-level baseline"},
        },
        "rating": {
            "cone": {"value": cone_key, "source": "synth-brief"},
            "temperature": {"value": f"{cone_f} degF", "source": "synth-brief"},
        },
    }
    rationale = [
        {
            "parameter": "kernel",
            "value": "crossdraft (schema: 3)",
            "reason": "Combustion brief routes to sprung-arch cross-draft brick kiln with bagwall.",
        },
        {
            "parameter": "chamber_dimensions",
            "value": (
                f"{w_in:g} x {d_in:g} x {h_in:g} in (arch rise {rise_in:g} in, {ch_ft3:.1f} cu ft)"
            ),
            "reason": "Brick-snapped for 55% ware fill and flame circulation beside bagwall.",
        },
        {
            "parameter": "lining_and_firing",
            "value": (
                f"{mat} ({wall_in:g}+{bak_in:g} in), {rate_btu_ft3:,} BTU/ft3/hr ({fuel_name})"
            ),
            "reason": (
                f"Lining duty and volumetric rate matched to atmosphere"
                f" and firing cycle{fuel_note}."
            ),
        },
    ]
    return doc, rationale


@dataclass(frozen=True)
class SynthesizedResolved:
    """Complete ``schema: 3`` OpenCascade CAD kiln synthesized from an engineering brief."""

    brief: KilnDesignBrief
    kind: ResolvedKind
    yaml_text: str
    detail: dict[str, Any]
    mesh: dict[str, Any]
    sheet_svg: str
    precedents: tuple[ReferencePrecedent, ...]
    design_rationale: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.detail["name"],
            "kind": self.kind,
            "yaml_text": self.yaml_text,
            "part_count": self.detail["part_count"],
            "total_volume_m3": self.detail["total_volume_m3"],
            "counts_by_kind": self.detail["counts_by_kind"],
            "volumes_by_kind_m3": self.detail["volumes_by_kind_m3"],
            "values": self.detail["values"],
            "report": self.detail["report"],
            "report_markdown": self.detail["report_markdown"],
            "mesh": self.mesh,
            "sheet_svg": self.sheet_svg,
            "precedents": [p.to_dict() for p in self.precedents],
            "design_rationale": [dict(r) for r in self.design_rationale],
        }


def synthesize_resolved(
    brief: KilnDesignBrief,
    *,
    tolerance_mm: float = 4.0,
) -> SynthesizedResolved:
    """Synthesize a buildable, overlap-free ``schema: 3`` brick-by-brick CAD kiln."""
    kind = _select_kernel(brief)
    if kind == "box-electric":
        doc, rationale = _box_electric_doc(brief)
    elif kind == "catenary":
        doc, rationale = _catenary_doc(brief)
    elif kind == "groundhog":
        doc, rationale = _groundhog_doc(brief)
    else:
        doc, rationale = _crossdraft_doc(brief)

    yaml_text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
    # Validate early against schema: 3 model & build OpenCascade solid/report/mesh/SVG
    _ = build.loads(yaml_text, label=brief.name)
    preview = resolved_preview_from_yaml(
        yaml_text,
        model_id="synthesized",
        tolerance_mm=tolerance_mm,
    )
    hits = overlaps(preview["solid"])
    if hits:  # pragma: no cover - invariant guard for brick alignment
        raise ValueError(f"synthesized resolved solid has overlaps: {hits[:3]}")

    precedents = find_nearest_references(brief, top_k=3)
    return SynthesizedResolved(
        brief=brief,
        kind=kind,
        yaml_text=yaml_text,
        detail=preview["detail"],
        mesh=preview["mesh"],
        sheet_svg=preview["sheet_svg"],
        precedents=precedents,
        design_rationale=tuple(rationale),
    )
