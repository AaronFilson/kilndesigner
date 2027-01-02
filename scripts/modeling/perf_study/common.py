# pyright: reportUnusedFunction=false
"""Shared constants, paths, plotting setup, and core solver helpers for perf_study."""

from __future__ import annotations

import csv
import itertools
import json
import math
import os
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import matplotlib
import numpy as np
from scipy.optimize import brentq

from kilndesigner.resolved import (
    bizen_heat,
    box_electric_heat,
    box_gas_heat,
    build,
    catenary_heat,
    climbing_heat,
    crossdraft_heat,
    elements,
    fast_fire_heat,
    firing,
    gas_path,
    groundhog_heat,
    round_electric,
    stoked,
    updraft_heat,
    updraft_path,
)
from kilndesigner.resolved import (
    heat as round_heat,
)
from kilndesigner.thermal.transient import TransientWall
from kilndesigner.units import si
from kilndesigner.v2.heat import gas as gas_mod
from kilndesigner.v2.heat import rays as v2_rays
from kilndesigner.v2.spec import Band, LayerSpec, LiningSpec, OpeningSpec
from kilndesigner.v2.statics import sources as statics_sources

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import TwoSlopeNorm
from matplotlib.lines import Line2D

ROOT = Path(__file__).resolve().parents[3]


RESOLVED_DIR = ROOT / "examples" / "resolved"


OUT_DIR = ROOT / "out" / "performance_studies"


PLOTS_DIR = OUT_DIR / "plots"


FT3_M3 = 0.028316846592


BTU_HR = 0.29307107


IN_TO_M = 0.0254


WAVE2_MODELS: tuple[str, ...] = (
    "skutt-km-1227-3",
    "example-electric-front-loader",
    "kahler-salt",
    "olsen-50-car",
    "olsen-50-patent",
    "meaders-groundhog",
    "olsen-fast-fire",
    "bidai",
    "fujiwara-bizen",
    "bowen-mountain",
    "olsen-crossdraft-36",
    "example-catenary-gas-kiln",
)


ELEVATION_FT: tuple[int, ...] = (0, 2000, 4000, 5280, 7000, 8000)


AMBIENT_F: tuple[int, ...] = (30, 50, 70, 90, 110)


FAMILY_COLORS: dict[str, str] = {
    "round-electric": "#2563eb",
    "box-electric": "#0891b2",
    "box-gas": "#ea580c",
    "updraft-car": "#d97706",
    "updraft-box": "#ca8a04",
    "crossdraft": "#dc2626",
    "catenary": "#db2777",
    "groundhog": "#7c3aed",
    "fast-fire": "#16a34a",
    "climbing": "#65a30d",
    "bizen": "#78350f",
}


GAS_PATH_FN: dict[str, Callable[[Any, float], Any]] = {
    "box-gas": gas_path.gas_path,
    "updraft-car": updraft_path.gas_path,
    "updraft-box": updraft_path.gas_path,
    "groundhog": groundhog_heat.gas_path,
    "fast-fire": fast_fire_heat.gas_path,
    "climbing": climbing_heat.gas_path,
    "bizen": bizen_heat.gas_path,
    "crossdraft": crossdraft_heat.gas_path,
    "catenary": catenary_heat.gas_path,
}


def _round_opt(val: float | None, digits: int = 3) -> float | None:
    if val is None or math.isnan(val) or math.isinf(val):
        return None
    return round(float(val), digits)


def _chamber_volume_m3(kiln_kind: str, geom: Any) -> float:
    if kiln_kind in ("updraft-car", "updraft-box"):
        return float(geom.section_area * geom.depth)
    if kiln_kind == "climbing":
        return float(geom.total_chamber_volume)
    if kiln_kind == "bizen":
        return float(geom.total_volume)
    return float(geom.chamber_volume)


def _bucket_region_losses(region_loss: dict[str, float]) -> dict[str, float]:
    buckets = {"wall": 0.0, "arch_roof": 0.0, "floor": 0.0, "door": 0.0, "other": 0.0}
    for name, watts in region_loss.items():
        low = name.lower()
        if "door" in low:
            buckets["door"] += watts
        elif "arch" in low or "roof" in low or "lid" in low or "vault" in low:
            buckets["arch_roof"] += watts
        elif "floor" in low or "hearth" in low or "under" in low:
            buckets["floor"] += watts
        elif "wall" in low or "end" in low or "firebox" in low:
            buckets["wall"] += watts
        else:
            buckets["other"] += watts
    return buckets


def _run_firing_budget(firing_obj: Any) -> dict[str, Any]:
    points = firing_obj.points
    ware_j = shell_stored_j = shell_lost_j = flue_lost_j = 0.0
    for prev, cur in itertools.pairwise(points):
        dt = float(cur.time - prev.time)
        ware_j += float(cur.load) * dt
        shell_stored_j += float(cur.stored) * dt
        shell_lost_j += float(cur.lost) * dt
        flue_lost_j += float(cur.flue) * dt
    gross_j = ware_j + shell_stored_j + shell_lost_j + flue_lost_j

    def pct(num: float) -> float | None:
        return (100.0 * num / gross_j) if gross_j > 0.0 else None

    out: dict[str, Any] = {
        "reached": bool(firing_obj.reached),
        "time_to_target_h": _round_opt(
            firing_obj.time_to_target / 3600.0 if firing_obj.time_to_target is not None else None,
            3,
        ),
        "peak_chamber_C": _round_opt(max(float(p.chamber) for p in points) - 273.15, 1),
        "peak_skin_C": _round_opt(max(float(p.surface) for p in points) - 273.15, 1),
        "final_rate_K_per_h": _round_opt(float(firing_obj.final_rate), 1),
        "peak_input_kW": _round_opt(float(firing_obj.power) / 1000.0, 2),
        "ware_load_MJ": _round_opt(ware_j / 1e6, 2),
        "shell_stored_MJ": _round_opt(shell_stored_j / 1e6, 2),
        "shell_lost_MJ": _round_opt(shell_lost_j / 1e6, 2),
        "flue_lost_MJ": _round_opt(flue_lost_j / 1e6, 2),
        "gross_energy_MJ": _round_opt(gross_j / 1e6, 2),
        "ware_efficiency_pct": _round_opt(pct(ware_j), 2),
        "shell_storage_pct": _round_opt(pct(shell_stored_j), 2),
        "shell_loss_pct": _round_opt(pct(shell_lost_j), 2),
        "flue_loss_pct": _round_opt(pct(flue_lost_j), 2),
        "wood_burned_kg": None,
        "max_stoke_lift_Pa": None,
    }
    if isinstance(firing_obj, stoked.StokedFiring):
        out["wood_burned_kg"] = _round_opt(float(firing_obj.fuel_burned), 1)
        if firing_obj.stokes:
            out["max_stoke_lift_Pa"] = _round_opt(
                max(float(s.lift) for s in firing_obj.stokes),
                2,
            )
    return out


def evaluate_loaded_kiln(
    model_id: str,
    kiln: Any,
    changes: dict[str, str] | None = None,
    *,
    empty_kiln: Any = None,
    limit_hours: float | None = None,
) -> dict[str, Any]:
    """Run steady thermal, transient firing, and draft/element solvers on an already-loaded kiln."""
    row: dict[str, Any] = {
        "model_id": model_id,
        "changes": json.dumps(changes or {}, sort_keys=True),
        "status": "ok",
        "error": None,
    }
    try:
        kiln_kind = str(kiln.kind)
        kind = build.kind_of(kiln)
        geom = kind.geometry(kiln)
        vol_m3 = _chamber_volume_m3(kiln_kind, geom)
        vol_ft3 = vol_m3 / FT3_M3

        rating_k = float(kiln.rating.temperature.kelvin())
        ambient_c = float(kiln.site.ambient.kelvin()) - 273.15
        pressure_pa = float(kiln.site.pressure()) if hasattr(kiln.site, "pressure") else 101325.0
        ware_kg = float(si(kiln.load.ware.quantity("[mass]"), "kg"))
        shelves_kg = float(si(kiln.load.shelves.quantity("[mass]"), "kg"))
        total_load_kg = ware_kg + shelves_kg

        loss = kind.loss(kiln, rating_k)
        steady_w = float(loss.total)
        region_w = {name: float(res.heat_flow) for name, res in loss.parts.items()}
        region_c = {name: float(res.surface) - 273.15 for name, res in loss.parts.items()}
        buckets = _bucket_region_losses(region_w)

        if kiln_kind in ("groundhog", "climbing", "bizen"):
            air_c = {k: v for k, v in region_c.items() if "floor" not in k.lower()}
            ground_c = {k: v for k, v in region_c.items() if "floor" in k.lower()}
        else:
            air_c = region_c
            ground_c = {k: v for k, v in region_c.items() if "floor" in k.lower()}
        air_vals = list(air_c.values()) or list(region_c.values())
        max_air_skin = round(max(air_vals), 1)
        mean_air_skin = round(sum(air_vals) / len(air_vals), 1)
        floor_iface = round(max(ground_c.values()), 1) if ground_c else None

        row.update(
            {
                "kind": kiln_kind,
                "name": str(kiln.name),
                "rating_cone": str(kiln.rating.cone.text()),
                "rating_C": round(rating_k - 273.15, 1),
                "ambient_C": round(ambient_c, 1),
                "site_pressure_Pa": round(pressure_pa, 1),
                "chamber_vol_m3": round(vol_m3, 3),
                "chamber_vol_ft3": round(vol_ft3, 2),
                "ware_kg": round(ware_kg, 1),
                "shelves_kg": round(shelves_kg, 1),
                "total_load_kg": round(total_load_kg, 1),
                "load_density_kg_m3": round(ware_kg / max(vol_m3, 1e-6), 1),
                "steady_loss_W": round(steady_w, 1),
                "specific_loss_W_ft3": round(steady_w / max(vol_ft3, 1e-6), 1),
                "max_air_skin_C": max_air_skin,
                "mean_air_skin_C": mean_air_skin,
                "floor_interface_C": floor_iface,
                "raw_max_surface_C": round(max(region_c.values()), 1),
                "max_steady_skin_C": max_air_skin,
                "mean_steady_skin_C": mean_air_skin,
                "wall_loss_pct": round(100.0 * buckets["wall"] / max(steady_w, 1e-9), 1),
                "arch_roof_loss_pct": round(100.0 * buckets["arch_roof"] / max(steady_w, 1e-9), 1),
                "floor_loss_pct": round(100.0 * buckets["floor"] / max(steady_w, 1e-9), 1),
                "door_loss_pct": round(100.0 * buckets["door"] / max(steady_w, 1e-9), 1),
            }
        )

        if limit_hours is not None and kiln_kind == "bizen":
            firing_obj = bizen_heat.fire(kiln, limit_hours=limit_hours)
        elif limit_hours is not None and kiln_kind == "crossdraft":
            firing_obj = crossdraft_heat.fire(kiln, limit_hours=limit_hours)
        else:
            firing_obj = kind.fire(kiln)
        budget = _run_firing_budget(firing_obj)
        row.update(budget)
        gross_mj = budget["gross_energy_MJ"]
        row["specific_energy_MJ_ft3"] = _round_opt(
            gross_mj / vol_ft3 if gross_mj is not None else None,
            2,
        )
        row["specific_energy_MJ_kg_ware"] = _round_opt(
            gross_mj / ware_kg if gross_mj is not None and ware_kg > 0 else None,
            2,
        )
        row["specific_energy_MJ_kg_load"] = _round_opt(
            gross_mj / total_load_kg if gross_mj is not None and total_load_kg > 0 else None,
            2,
        )

        if empty_kiln is not None:
            empty_firing = kind.fire(empty_kiln)
            empty_budget = _run_firing_budget(empty_firing)
            row["empty_time_h"] = empty_budget["time_to_target_h"]
            row["empty_gross_MJ"] = empty_budget["gross_energy_MJ"]
            if (
                budget["time_to_target_h"] is not None
                and empty_budget["time_to_target_h"] is not None
            ):
                row["ware_time_penalty_h"] = round(
                    budget["time_to_target_h"] - empty_budget["time_to_target_h"],
                    3,
                )
            else:
                row["ware_time_penalty_h"] = None
            if (
                gross_mj is not None
                and empty_budget["gross_energy_MJ"] is not None
                and empty_budget["gross_energy_MJ"] > 0
            ):
                row["load_energy_penalty_pct"] = round(
                    100.0
                    * (gross_mj - empty_budget["gross_energy_MJ"])
                    / empty_budget["gross_energy_MJ"],
                    1,
                )
            else:
                row["load_energy_penalty_pct"] = None

        if kiln_kind in GAS_PATH_FN:
            gp = GAS_PATH_FN[kiln_kind](kiln, rating_k)
            top_k = getattr(gp, "top", None)
            row.update(
                {
                    "fuel_or_elec": "fuel",
                    "draft_surplus_Pa": _round_opt(getattr(gp, "surplus", None), 2),
                    "draft_lift_Pa": _round_opt(getattr(gp, "lift", None), 2),
                    "stack_exit_C": _round_opt(top_k - 273.15 if top_k is not None else None, 1),
                    "residence_s": _round_opt(float(gp.residence), 3),
                    "clearance_vel_m_s": _round_opt(float(gp.clearance_velocity), 2),
                    "h_conv_W_m2K": _round_opt(float(gp.convection), 2),
                    "h_rad_W_m2K": _round_opt(float(gp.radiation), 2),
                    "gas_emissivity": _round_opt(float(gp.gas_emissivity), 3),
                    "adiabatic_flame_C": _round_opt(float(gp.flame_temperature) - 273.15, 1),
                    "air_flow_g_s": _round_opt(float(gp.air) * 1000.0, 2),
                    "fuel_flow_g_s": _round_opt(float(gp.fuel) * 1000.0, 2),
                    "air_ratio": _round_opt(float(gp.air_ratio), 3),
                    "surface_load_W_in2": None,
                    "line_current_A": None,
                }
            )
        else:
            surf_load = kind.surface_load(kiln) if kind.surface_load is not None else None
            if kiln_kind == "round-electric":
                ed = elements.design(kiln, round_electric.Geometry.of(kiln))
                line_a = float(ed.amps * ed.branches)
            else:
                bed = box_electric_heat.design_elements(kiln)
                line_a = float(bed.line_current_a)
            row.update(
                {
                    "fuel_or_elec": "electric",
                    "draft_surplus_Pa": None,
                    "draft_lift_Pa": None,
                    "stack_exit_C": None,
                    "residence_s": None,
                    "clearance_vel_m_s": None,
                    "h_conv_W_m2K": None,
                    "h_rad_W_m2K": None,
                    "gas_emissivity": None,
                    "adiabatic_flame_C": None,
                    "air_flow_g_s": None,
                    "fuel_flow_g_s": None,
                    "air_ratio": None,
                    "surface_load_W_in2": _round_opt(surf_load, 2),
                    "line_current_A": _round_opt(line_a, 1),
                }
            )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:180]}"
    return row


def evaluate_kiln(
    path: Path,
    changes: dict[str, str] | None = None,
    *,
    include_empty: bool = False,
    limit_hours: float | None = None,
) -> dict[str, Any]:
    """Load one YAML kiln with ``changes`` and evaluate via ``evaluate_loaded_kiln``."""
    model_id = path.stem
    try:
        kiln: Any = build.varied(path, changes, basis="perf-study")
        empty_kiln: Any = (
            build.varied(
                path,
                {**(changes or {}), "load.ware": "0 lb", "load.shelves": "0 lb"},
                basis="empty-baseline",
            )
            if include_empty
            else None
        )
    except Exception as exc:
        return {
            "model_id": model_id,
            "changes": json.dumps(changes or {}, sort_keys=True),
            "status": "error",
            "error": f"{type(exc).__name__}: {' '.join(str(exc).split())[:180]}",
        }
    return evaluate_loaded_kiln(
        model_id,
        kiln,
        changes,
        empty_kiln=empty_kiln,
        limit_hours=limit_hours,
    )


def _eval_job(job: tuple[str, dict[str, str] | None, bool, dict[str, Any]]) -> dict[str, Any]:
    path_str, changes, include_empty, extra = job
    lim = float(extra["limit_hours"]) if "limit_hours" in extra else None
    res = evaluate_kiln(Path(path_str), changes, include_empty=include_empty, limit_hours=lim)
    res.update(extra)
    return res


def _run_jobs(
    jobs: Sequence[tuple[str, dict[str, str] | None, bool, dict[str, Any]]],
) -> list[dict[str, Any]]:
    workers = max(1, min(len(jobs), (os.cpu_count() or 2) // 2))
    if workers == 1 or len(jobs) <= 1:
        return [_eval_job(j) for j in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_eval_job, jobs))


def _write_table(rows: list[dict[str, Any]], stem: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / f"{stem}.json"
    csv_path = OUT_DIR / f"{stem}.csv"
    json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    all_keys: list[str] = []
    seen: set[str] = set()
    for row in rows:
        for k in row:
            if k not in seen:
                seen.add(k)
                all_keys.append(k)
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=all_keys)
        writer.writeheader()
        writer.writerows(rows)


def _append_summary(section_marker: str, block: str) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary_path = OUT_DIR / "SUMMARY.md"
    if not summary_path.exists():
        summary_path.write_text(
            "# Kiln Performance-Characteristic Modeling Dossier\n\n"
            "All numbers below are computed directly by `kilndesigner.resolved` steady, transient,"
            " hydraulic draft, and element solvers (`STRICT_REAL_SOLVE = True`).\n",
            encoding="utf-8",
        )
    text = summary_path.read_text(encoding="utf-8")
    end_marker = section_marker.replace("<!-- START:", "<!-- END:")
    wrapped = f"{section_marker}\n{block.strip()}\n{end_marker}"
    if section_marker in text and end_marker in text:
        before, rest = text.split(section_marker, 1)
        _, after = rest.split(end_marker, 1)
        new_text = before.rstrip() + "\n\n" + wrapped + after
    else:
        new_text = text.rstrip() + "\n\n" + wrapped + "\n"
    summary_path.write_text(new_text, encoding="utf-8")


def _fuel_type(kiln: Any) -> str:
    k = str(kiln.kind)
    if k in ("round-electric", "box-electric"):
        return "electric"
    if k in ("groundhog", "fast-fire", "climbing", "bizen"):
        return "wood"
    return str(kiln.burners.fuel.text())


def _regions_and_inside(kiln: Any) -> tuple[tuple[firing.Region, ...], tuple[firing.Charge, ...]]:
    k = str(kiln.kind)
    if k == "round-electric":
        return round_heat.regions(kiln), ()
    if k == "box-electric":
        return box_electric_heat.regions(kiln), ()
    if k == "box-gas":
        return box_gas_heat.regions(kiln), (box_gas_heat.floor_slab(kiln),)
    if k in ("updraft-car", "updraft-box"):
        return updraft_heat.regions(kiln), ()
    if k == "crossdraft":
        return crossdraft_heat.regions(kiln), ()
    if k == "catenary":
        return catenary_heat.regions(kiln), ()
    if k == "groundhog":
        return groundhog_heat.regions(kiln), (groundhog_heat.back_wall(kiln),)
    if k == "fast-fire":
        return fast_fire_heat.regions(kiln), fast_fire_heat.inside(kiln)
    if k == "climbing":
        return climbing_heat.regions(kiln), climbing_heat.inside(kiln)
    if k == "bizen":
        return bizen_heat.regions(kiln), bizen_heat.inside(kiln)
    raise ValueError(f"Unsupported kiln kind for Wave 13 cooldown: {k!r}")


def _cantera_co2_per_kg(fuel_obj: gas_mod.Fuel, lam: float = 1.1) -> float:
    """Compute exact stoichiometric equilibrium CO2 mass (kg CO2 / kg fuel) via Cantera."""
    prod = gas_mod.products(fuel_obj, lam, 294.26)
    t_eval = 300.0
    x_co2 = float(np.interp(t_eval, prod.temps, prod.x_co2))
    x_h2o = float(np.interp(t_eval, prod.temps, prod.x_h2o))
    x_o2 = float(np.interp(t_eval, prod.temps, prod.x_o2))
    x_n2 = float(np.interp(t_eval, prod.temps, prod.x_n2))
    x_co = float(np.interp(t_eval, prod.temps, prod.x_co))
    x_h2 = float(np.interp(t_eval, prod.temps, prod.x_h2))
    m_mix = (
        x_co2 * 44.0095
        + x_h2o * 18.015
        + x_o2 * 31.998
        + x_n2 * 28.014
        + x_co * 28.010
        + x_h2 * 2.016
    )
    return float(prod.mass * (x_co2 * 44.0095 / m_mix))


def _source_for_kiln(kiln: Any) -> firing.Source:
    k = str(kiln.kind)
    if k == "round-electric":
        return firing.Elements(si(kiln.elements.power.quantity("[power]"), "W"))
    if k == "box-electric":
        return firing.Elements(float(box_electric_heat.design_elements(kiln).power_w))
    if k == "box-gas":
        return box_gas_heat.flame(kiln)
    if k in ("updraft-car", "updraft-box"):
        return updraft_heat.flame(kiln)
    if k == "crossdraft":
        return crossdraft_heat.flame(kiln)
    if k == "catenary":
        return catenary_heat.flame(kiln)
    raise ValueError(f"Unsupported kiln kind for controlled ramp/soak: {k!r}")


def _cost_from_gross(kiln: Any, gross_mj: float) -> float:
    ft = _fuel_type(kiln)
    if ft == "electric":
        return (gross_mj / 3.6) * 0.16
    if ft == "natural-gas":
        return (gross_mj / 105.5056) * 1.60
    if ft == "propane":
        return (gross_mj / 96.5376) * 3.20
    return (gross_mj / 18.5) * (250.0 / 1550.0)


def _simulate_ramp_and_soak(
    kiln: Any,
    *,
    schedule_kind: str,
    soak_checkpoints: tuple[int, ...] = (),
    limit_hours: float = 48.0,
    target_k: float | None = None,
    record_power_kw: bool = False,
) -> dict[str, Any]:
    regs, inside_charges = _regions_and_inside(kiln)
    held = firing.charge(kiln.load)
    source = _source_for_kiln(kiln)
    ambient = float(kiln.site.ambient.kelvin())
    target = float(target_k) if target_k is not None else float(kiln.rating.temperature.kelvin())
    walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]

    air_idx = [i for i, r in enumerate(regs) if "floor" not in r.name.lower()]
    if not air_idx:
        air_idx = list(range(len(regs)))

    dt = 60.0
    max_steps = round(limit_hours * 3600.0 / dt)
    before = ambient
    ramp_gross_j = ramp_ware_j = ramp_stored_j = ramp_lost_j = ramp_flue_j = 0.0
    duty_sum = 0.0
    power_limited_min = 0
    peak_air_skin_c = ambient - 273.15
    ramp_min = 0
    reached = False
    power_kw_min: list[float] = []

    def _rate_k_h(cur_k: float) -> float | None:
        if schedule_kind == "flat-out":
            return None
        if schedule_kind == "150C/h":
            return 150.0
        if schedule_kind == "100C/h":
            return 100.0
        if schedule_kind == "60C/h":
            return 60.0
        if schedule_kind == "150->60C/h":
            return 150.0 if (cur_k - 273.15) < 1000.0 else 60.0
        raise ValueError(f"Unknown schedule_kind: {schedule_kind!r}")

    for step in range(1, max_steps + 1):
        results = [w.prepare(dt) for w in walls]
        lines = [w.heat_in_line(dt) for w in walls]
        offset = float(sum(a for a, _ in lines))
        slope = float(sum(b for _, b in lines))

        def spare(
            t: float,
            before_k: float = before,
            off: float = offset,
            slp: float = slope,
        ) -> float:
            taken = held.taken(before_k, t) + sum(c.taken(before_k, t) for c in inside_charges)
            return float(source.kept(t)) * dt - off - slp * t - taken

        low, high = ambient - 1.0, before + 10.0
        while spare(high) > 0.0 and high < 3000.0:
            high = min(3000.0, high + 2.0 * max(high - before, 5.0))
        t_full_val = brentq(spare, low, high, xtol=1e-10)
        assert isinstance(t_full_val, float)
        t_full = t_full_val

        rate = _rate_k_h(before)
        if rate is None:
            chamber = min(target, t_full) if t_full >= target else t_full
            if t_full >= target and t_full > before + 1e-6:
                q_req = (
                    offset
                    + slope * chamber
                    + held.taken(before, chamber)
                    + sum(c.taken(before, chamber) for c in inside_charges)
                )
                duty = max(0.0, min(1.0, q_req / max(float(source.kept(chamber)) * dt, 1e-9)))
            else:
                duty = 1.0
        else:
            t_sched = min(target, before + rate * (dt / 3600.0))
            if t_full >= t_sched:
                chamber = t_sched
                q_req = (
                    offset
                    + slope * chamber
                    + held.taken(before, chamber)
                    + sum(c.taken(before, chamber) for c in inside_charges)
                )
                duty = max(0.0, min(1.0, q_req / max(float(source.kept(chamber)) * dt, 1e-9)))
            else:
                chamber = t_full
                duty = 1.0
                power_limited_min += 1

        outcomes = [fn(chamber) for fn in results]
        for w, res in zip(walls, outcomes, strict=True):
            w.commit(chamber, res.surface)
        ware_step = held.taken(before, chamber)
        within_step = sum(c.taken(before, chamber) for c in inside_charges)
        stored_step = sum(o.stored for o in outcomes) + within_step
        lost_step = sum(o.heat_out for o in outcomes)
        gross_step = duty * float(source.gross) * dt
        flue_step = max(0.0, gross_step - (ware_step + stored_step + lost_step))

        ramp_ware_j += ware_step
        ramp_stored_j += stored_step
        ramp_lost_j += lost_step
        ramp_flue_j += flue_step
        ramp_gross_j += gross_step
        duty_sum += duty
        if record_power_kw:
            power_kw_min.append(round(max(0.0, min(1.0, duty)) * float(source.gross) / 1000.0, 3))
        skin_c = max(outcomes[i].surface for i in air_idx) - 273.15
        peak_air_skin_c = max(peak_air_skin_c, skin_c)
        before = chamber
        ramp_min = step
        if chamber >= target - 1e-4:
            reached = True
            break

    ramp_gross_mj = ramp_gross_j / 1e6
    ramp_summary = {
        "reached": reached,
        "ramp_time_h": round(ramp_min / 60.0, 2),
        "ramp_gross_MJ": round(ramp_gross_mj, 2),
        "ramp_ware_MJ": round(ramp_ware_j / 1e6, 2),
        "ramp_stored_MJ": round(ramp_stored_j / 1e6, 2),
        "ramp_lost_MJ": round(ramp_lost_j / 1e6, 2),
        "ramp_flue_MJ": round(ramp_flue_j / 1e6, 2),
        "ware_efficiency_pct": round(100.0 * ramp_ware_j / max(ramp_gross_j, 1e-9), 2),
        "mean_duty_pct": round(100.0 * duty_sum / max(ramp_min, 1), 1),
        "power_limited_min": power_limited_min,
        "peak_air_skin_C": round(peak_air_skin_c, 1),
        "skin_at_cone_C": round(max(walls[i].t_surface for i in air_idx) - 273.15, 1),
        "cost_usd": round(_cost_from_gross(kiln, ramp_gross_mj), 2),
    }

    soak_records: list[dict[str, Any]] = []
    if soak_checkpoints and reached:
        ckpts = sorted(set(soak_checkpoints))
        if 0 in ckpts:
            soak_records.append(
                {
                    "soak_min": 0,
                    "soak_added_MJ": 0.0,
                    "soak_power_rate_MJ_h": 0.0,
                    "soak_duty_pct": 0.0,
                    "total_gross_MJ": round(ramp_gross_mj, 2),
                    "soak_penalty_pct": 0.0,
                    "soak_cost_usd": 0.0,
                    "total_cost_usd": round(_cost_from_gross(kiln, ramp_gross_mj), 2),
                    "skin_at_end_C": round(max(walls[i].t_surface for i in air_idx) - 273.15, 1),
                    "soak_power_limited": False,
                }
            )
        soak_gross_j = 0.0
        soak_duty_sum = 0.0
        soak_limited = False
        max_soak_min = max(ckpts)
        for s_min in range(1, max_soak_min + 1):
            results = [w.prepare(dt) for w in walls]
            outcomes = [fn(target) for fn in results]
            q_wall_in_j = max(0.0, sum(o.heat_in for o in outcomes))
            q_kept_max = max(float(source.kept(target)) * dt, 1e-9)
            duty = q_wall_in_j / q_kept_max
            if duty > 1.0:
                soak_limited = True
            gross_step = duty * float(source.gross) * dt
            for w, res in zip(walls, outcomes, strict=True):
                w.commit(target, res.surface)
            soak_gross_j += gross_step
            soak_duty_sum += duty
            if record_power_kw:
                power_kw_min.append(
                    round(max(0.0, min(1.0, duty)) * float(source.gross) / 1000.0, 3)
                )
            if s_min in ckpts:
                s_mj = soak_gross_j / 1e6
                tot_mj = (ramp_gross_j + soak_gross_j) / 1e6
                soak_records.append(
                    {
                        "soak_min": s_min,
                        "soak_added_MJ": round(s_mj, 2),
                        "soak_power_rate_MJ_h": round(s_mj / (s_min / 60.0), 2),
                        "soak_duty_pct": round(100.0 * soak_duty_sum / s_min, 1),
                        "total_gross_MJ": round(tot_mj, 2),
                        "soak_penalty_pct": round(100.0 * s_mj / max(ramp_gross_mj, 1e-9), 2),
                        "soak_cost_usd": round(_cost_from_gross(kiln, s_mj), 2),
                        "total_cost_usd": round(_cost_from_gross(kiln, tot_mj), 2),
                        "skin_at_end_C": round(
                            max(outcomes[i].surface for i in air_idx) - 273.15, 1
                        ),
                        "soak_power_limited": soak_limited,
                    }
                )
    out_sim: dict[str, Any] = {"ramp": ramp_summary, "soak": soak_records}
    if record_power_kw:
        out_sim["power_kw_min"] = power_kw_min
    return out_sim


def _products_for_kiln(kiln: Any, air_ratio: float, ambient_k: float) -> gas_mod.Products:
    k_kind = str(kiln.kind)
    if k_kind in ("groundhog", "fast-fire", "climbing", "bizen"):
        net_j = float(si(kiln.fire.heating_value.quantity("[energy] / [mass]"), "J/kg"))
        moist = float(kiln.fire.moisture.number())
        return gas_mod.products(gas_mod.wood(moist, net_j), air_ratio, ambient_k)
    src = _source_for_kiln(kiln)
    return src.products  # type: ignore[attr-defined]


def _water_dew_point_c(x_h2o: float, pressure_pa: float) -> float:
    p_mmhg = max(x_h2o * pressure_pa * 0.0075006168, 1e-3)
    return 1730.63 / (8.07131 - math.log10(p_mmhg)) - 233.426


def _safe_mat_density(mat_id: str, fallback: float = 1600.0) -> float:
    try:
        return float(statics_sources.density(mat_id))
    except Exception:
        return fallback


def _fire_from_walls(
    kiln: Any,
    regs: Sequence[Any],
    walls: list[TransientWall],
    inside_charges: Sequence[Any],
    held: Any,
    source: Any,
    *,
    before_inside_k: float,
    before_ware_k: float | None = None,
    target_k: float | None = None,
    limit_hours: float = 24.0,
) -> dict[str, Any]:
    ambient = float(kiln.site.ambient.kelvin())
    target = float(target_k) if target_k is not None else float(kiln.rating.temperature.kelvin())
    dt = 60.0
    max_steps = round(limit_hours * 3600.0 / dt)
    before_ware = float(before_ware_k) if before_ware_k is not None else ambient
    before_in = before_inside_k
    gross_j = ware_j = stored_j = lost_j = flue_j = 0.0
    steps = 0
    reached = False
    chamber = before_in

    for step in range(1, max_steps + 1):
        results = [w.prepare(dt) for w in walls]
        lines = [w.heat_in_line(dt) for w in walls]
        offset = float(sum(a for a, _ in lines))
        slope = float(sum(b for _, b in lines))

        def spare(
            t: float,
            bw: float = before_ware,
            bi: float = before_in,
            off: float = offset,
            slp: float = slope,
        ) -> float:
            taken = held.taken(bw, t) + sum(c.taken(bi, t) for c in inside_charges)
            return float(source.kept(t)) * dt - off - slp * t - taken

        low = ambient - 5.0
        high = max(before_ware, before_in, ambient + 20.0)
        while spare(high) > 0.0 and high < 3000.0:
            high = min(3000.0, high + max(25.0, high - before_ware))
        if spare(low) <= 0.0:
            t_full = low
        elif spare(high) >= 0.0:
            t_full = high
        else:
            t_val = brentq(spare, low, high, xtol=1e-9)
            assert isinstance(t_val, float)
            t_full = t_val

        chamber = min(target, t_full) if t_full >= target else t_full
        if t_full >= target and t_full > before_in + 1e-6:
            q_req = (
                offset
                + slope * chamber
                + held.taken(before_ware, chamber)
                + sum(c.taken(before_in, chamber) for c in inside_charges)
            )
            duty = max(0.0, min(1.0, q_req / max(float(source.kept(chamber)) * dt, 1e-9)))
        else:
            duty = 1.0

        outcomes = [fn(chamber) for fn in results]
        for w, res in zip(walls, outcomes, strict=True):
            w.commit(chamber, res.surface)
        ware_step = held.taken(before_ware, chamber)
        within_step = sum(c.taken(before_in, chamber) for c in inside_charges)
        stored_step = sum(o.stored for o in outcomes) + within_step
        lost_step = sum(o.heat_out for o in outcomes)
        gross_step = duty * float(source.gross) * dt
        flue_step = max(0.0, gross_step - (ware_step + stored_step + lost_step))

        ware_j += ware_step
        stored_j += stored_step
        lost_j += lost_step
        flue_j += flue_step
        gross_j += gross_step
        before_ware = chamber
        before_in = chamber
        steps = step
        if chamber >= target - 1e-4:
            reached = True
            break

    return {
        "reached": reached,
        "time_h": round(steps / 60.0, 3),
        "gross_MJ": gross_j / 1e6,
        "ware_MJ": ware_j / 1e6,
        "stored_MJ": stored_j / 1e6,
        "lost_MJ": lost_j / 1e6,
        "flue_MJ": flue_j / 1e6,
        "chamber_end_K": chamber,
        "ware_eff_pct": round(100.0 * ware_j / max(gross_j, 1e-9), 2),
    }


def _cool_walls(
    walls: list[TransientWall],
    inside_charges: Sequence[Any],
    held: Any,
    ambient: float,
    start_k: float,
    *,
    stop_chamber_c: float | None = None,
    max_hours: float = 120.0,
    dt_cool: float = 300.0,
) -> tuple[float, float]:
    max_steps = max(1, round(max_hours * 3600.0 / dt_cool))
    before = start_k
    chamber = start_k
    elapsed_h = 0.0
    for step in range(1, max_steps + 1):
        results = [w.prepare(dt_cool) for w in walls]
        lines = [w.heat_in_line(dt_cool) for w in walls]
        offset = float(sum(a for a, _ in lines))
        slope = float(sum(b for _, b in lines))

        def balance(
            t: float,
            before_k: float = before,
            off: float = offset,
            slp: float = slope,
        ) -> float:
            taken = held.taken(before_k, t) + sum(c.taken(before_k, t) for c in inside_charges)
            return -(off + slp * t) - taken

        low = ambient - 5.0
        high = max(before, max(float(w.temperatures.max()) for w in walls)) + 15.0
        while balance(high) > 0.0 and high < 3000.0:
            high += 50.0
        if balance(low) <= 0.0:
            chamber = ambient
        else:
            c_val = brentq(balance, low, high, xtol=1e-8)
            assert isinstance(c_val, float)
            chamber = c_val

        outcomes = [fn(chamber) for fn in results]
        for w, res in zip(walls, outcomes, strict=True):
            w.commit(chamber, res.surface)
        before = chamber
        elapsed_h = step * dt_cool / 3600.0
        if stop_chamber_c is not None and (chamber - 273.15) <= stop_chamber_c:
            break
    return elapsed_h, chamber


def _reset_car_walls(
    regs: Sequence[Any], walls: list[TransientWall], ambient: float, is_car: bool
) -> None:
    if not is_car:
        return
    for r, w in zip(regs, walls, strict=True):
        low = r.name.lower()
        if "floor" in low or "car" in low:
            w.temperatures.fill(ambient)
            w.t_surface = ambient


def _rays_quad(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    p3: tuple[float, float, float],
) -> Any:
    return np.array([[p0, p1, p2], [p0, p2, p3]], dtype=np.float64)


def _chamber_ray_zones(lx: float, ly: float, lz: float) -> list[v2_rays.Zone]:
    hx, hy = 0.5 * lx, 0.5 * ly
    faces = {
        "left": _rays_quad((-hx, -hy, 0.0), (-hx, hy, 0.0), (-hx, hy, lz), (-hx, -hy, lz)),
        "right": _rays_quad((hx, -hy, 0.0), (hx, -hy, lz), (hx, hy, lz), (hx, hy, 0.0)),
        "front": _rays_quad((-hx, -hy, 0.0), (-hx, -hy, lz), (hx, -hy, lz), (hx, -hy, 0.0)),
        "back": _rays_quad((-hx, hy, 0.0), (hx, hy, 0.0), (hx, hy, lz), (-hx, hy, lz)),
        "floor": _rays_quad((-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0)),
        "roof": _rays_quad((-hx, -hy, lz), (-hx, hy, lz), (hx, hy, lz), (hx, -hy, lz)),
    }
    return [
        v2_rays.Zone(name, faces[name])
        for name in ("left", "right", "front", "back", "floor", "roof")
    ]


def _exact_band(val: float) -> Band:
    return Band(lo=val, hi=val, nominal=val)


def _solid_lining(name: str, faces: tuple[str, ...], mat_id: str, thick_m: float) -> LiningSpec:
    return LiningSpec(
        name=name,
        faces=faces,
        z_from=_exact_band(0.0),
        z_to=_exact_band(0.9),
        total_thickness=_exact_band(thick_m),
        layers=(
            LayerSpec(
                material=mat_id,
                library=mat_id,
                mix=None,
                thickness=_exact_band(thick_m),
                role=None,
                bonded=None,
            ),
        ),
        backing_by=None,
        backing_part=None,
    )


def _open_spec(
    name: str,
    role: str,
    host: str | None,
    face: str | None,
    joins: tuple[str, ...],
    *,
    width: float,
    height: float,
    count: float = 1.0,
    z_foot: float = 0.0,
) -> OpeningSpec:
    return OpeningSpec(
        name=name,
        role=role,
        also=(),
        host=host,
        face=face,
        joins=joins,
        shape="rectangle",
        width=_exact_band(width),
        height=_exact_band(height),
        length=None,
        diameter=None,
        area=None,
        total_area=None,
        count=_exact_band(count),
        x=None,
        y=None,
        z=None,
        z_point="foot",
        z_foot=_exact_band(z_foot),
        behaviour=None,
        closure=None,
        states=(),
        members=(),
    )


__all__ = ["Line2D", "TwoSlopeNorm", "plt"]
