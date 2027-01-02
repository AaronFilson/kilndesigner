# pyright: reportPrivateUsage=false
"""Performance study waves 21 through 30."""

from __future__ import annotations

import json
import math
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from scipy.optimize import brentq

from kilndesigner import library
from kilndesigner.resolved import (
    bizen_heat,
    box_electric_heat,
    box_gas_heat,
    build,
    catenary_heat,
    chimney,
    climbing_heat,
    crossdraft_heat,
    elements,
    fast_fire_heat,
    firing,
    gas_path,
    groundhog_heat,
    round_electric,
    stoked,
)
from kilndesigner.resolved import (
    synthesize as synth_mod,
)
from kilndesigner.thermal.transient import TransientWall
from kilndesigner.thermal.wall import solve_wall
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import burners as venturi_mod
from kilndesigner.v2.heat import gas as gas_mod
from kilndesigner.v2.synthesize import KilnDesignBrief

from .common import (
    BTU_HR,
    FAMILY_COLORS,
    FT3_M3,
    GAS_PATH_FN,
    OUT_DIR,
    PLOTS_DIR,
    RESOLVED_DIR,
    Line2D,
    _append_summary,
    _cantera_co2_per_kg,
    _cost_from_gross,
    _fuel_type,
    _products_for_kiln,
    _regions_and_inside,
    _run_firing_budget,
    _simulate_ramp_and_soak,
    _source_for_kiln,
    _water_dew_point_c,
    _write_table,
    evaluate_loaded_kiln,
    plt,
)
from .design_rules import _write_design_rules
from .waves_01_10 import run_wave1


def _wave21_job(spec: tuple[str, dict[str, float]]) -> dict[str, Any]:
    mid, rates = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "21A-bisque-glaze-cycle",
        "model_id": mid,
        "status": "ok",
        "error": None,
    }
    try:
        kiln_g: Any = build.load(p)
        k_kind = str(kiln_g.kind)
        ft = _fuel_type(kiln_g)
        ware_kg = float(si(kiln_g.load.ware.quantity("[mass]"), "kg"))

        def _emis(
            fuel_kind: str, gross_mj: float, wood_kg: float = 0.0
        ) -> tuple[float, float, float]:
            if fuel_kind == "electric":
                kwh = gross_mj / 3.6
                return kwh * rates["epa_kwh"], kwh * rates["clean_kwh"], 0.0
            if fuel_kind == "natural-gas":
                co2 = gross_mj * rates["ng_mj"]
                return co2, co2, 0.0
            if fuel_kind == "propane":
                co2 = gross_mj * rates["pr_mj"]
                return co2, co2, 0.0
            return 0.0, 0.0, wood_kg * rates["wd_dry_kg"]

        if ft == "wood":
            kiln_b: Any = build.varied(
                p,
                {"rating.cone": "04", "rating.temperature": "1940 degF"},
                basis="wave21-bisque",
            )
            kb = build.kind_of(kiln_b)
            kg = build.kind_of(kiln_g)
            f_b = kb.fire(kiln_b)
            f_g = kg.fire(kiln_g)
            bb = _run_firing_budget(f_b)
            bg = _run_firing_budget(f_g)
            b_mj = float(bb["gross_energy_MJ"] or 0.0)
            g_mj = float(bg["gross_energy_MJ"] or 0.0)
            b_wood = float(bb["wood_burned_kg"] or 0.0)
            g_wood = float(bg["wood_burned_kg"] or 0.0)
            b_cost = b_wood * (250.0 / 1550.0)
            g_cost = g_wood * (250.0 / 1550.0)
            b_time = float(bb["time_to_target_h"] or 0.0)
            g_time = float(bg["time_to_target_h"] or 0.0)
            b_fco2, b_cco2, b_bio = _emis(ft, b_mj, b_wood)
            g_fco2, g_cco2, g_bio = _emis(ft, g_mj, g_wood)
            flat_b_mj, flat_g_mj = b_mj, g_mj
        else:
            sim_b = _simulate_ramp_and_soak(kiln_g, schedule_kind="100C/h", target_k=1333.15)
            sim_g = _simulate_ramp_and_soak(kiln_g, schedule_kind="150->60C/h", target_k=1558.15)
            sim_bf = _simulate_ramp_and_soak(kiln_g, schedule_kind="flat-out", target_k=1333.15)
            sim_gf = _simulate_ramp_and_soak(kiln_g, schedule_kind="flat-out", target_k=1558.15)
            rb, rg = sim_b["ramp"], sim_g["ramp"]
            if not (rb["reached"] and rg["reached"]):
                raise RuntimeError(
                    f"schedule did not reach target: bisque={rb['reached']} glaze={rg['reached']}"
                )
            b_mj, g_mj = float(rb["ramp_gross_MJ"]), float(rg["ramp_gross_MJ"])
            b_cost, g_cost = float(rb["cost_usd"]), float(rg["cost_usd"])
            b_time, g_time = float(rb["ramp_time_h"]), float(rg["ramp_time_h"])
            b_fco2, b_cco2, b_bio = _emis(ft, b_mj)
            g_fco2, g_cco2, g_bio = _emis(ft, g_mj)
            flat_b_mj = float(sim_bf["ramp"]["ramp_gross_MJ"])
            flat_g_mj = float(sim_gf["ramp"]["ramp_gross_MJ"])

        cyc_mj = b_mj + g_mj
        cyc_cost = b_cost + g_cost
        cyc_fco2 = b_fco2 + g_fco2
        cyc_cco2 = b_cco2 + g_cco2
        row.update(
            {
                "kind": k_kind,
                "fuel_type": ft,
                "ware_kg": round(ware_kg, 1),
                "bisque_time_h": round(b_time, 2),
                "bisque_gross_MJ": round(b_mj, 1),
                "flat_bisque_MJ": round(flat_b_mj, 1),
                "bisque_cost_usd": round(b_cost, 2),
                "bisque_cost_per_kg_usd": round(b_cost / max(ware_kg, 1e-6), 4),
                "bisque_fossil_co2_per_kg": round(b_fco2 / max(ware_kg, 1e-6), 4),
                "bisque_clean_co2_per_kg": round(b_cco2 / max(ware_kg, 1e-6), 4),
                "bisque_bio_co2_per_kg": round(b_bio / max(ware_kg, 1e-6), 4),
                "glaze_time_h": round(g_time, 2),
                "glaze_gross_MJ": round(g_mj, 1),
                "flat_glaze_MJ": round(flat_g_mj, 1),
                "glaze_cost_usd": round(g_cost, 2),
                "glaze_cost_per_kg_usd": round(g_cost / max(ware_kg, 1e-6), 4),
                "glaze_fossil_co2_per_kg": round(g_fco2 / max(ware_kg, 1e-6), 4),
                "glaze_clean_co2_per_kg": round(g_cco2 / max(ware_kg, 1e-6), 4),
                "glaze_bio_co2_per_kg": round(g_bio / max(ware_kg, 1e-6), 4),
                "cycle_gross_MJ": round(cyc_mj, 1),
                "cycle_MJ_per_kg": round(cyc_mj / max(ware_kg, 1e-6), 2),
                "cycle_cost_usd": round(cyc_cost, 2),
                "cycle_cost_per_kg_usd": round(cyc_cost / max(ware_kg, 1e-6), 4),
                "bisque_energy_share_pct": round(100.0 * b_mj / max(cyc_mj, 1e-9), 1),
                "cycle_fossil_co2_per_kg": round(cyc_fco2 / max(ware_kg, 1e-6), 3),
                "cycle_clean_co2_per_kg": round(cyc_cco2 / max(ware_kg, 1e-6), 3),
                "cycle_bio_co2_per_kg": round((b_bio + g_bio) / max(ware_kg, 1e-6), 3),
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave21(cyc_rows: list[dict[str, Any]], hyb_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.0, 6.8), constrained_layout=True)

    # Left panel: 21A Full Cone-04 Bisque + Cone-10 Glaze stacked cost per kg ware
    ok_c = sorted(
        [r for r in cyc_rows if r.get("status") == "ok"],
        key=lambda r: float(r["cycle_cost_per_kg_usd"]),
    )
    ys = list(range(len(ok_c)))
    b_costs = [float(r["bisque_cost_per_kg_usd"]) for r in ok_c]
    g_costs = [float(r["glaze_cost_per_kg_usd"]) for r in ok_c]
    ax1.barh(ys, b_costs, color="#38bdf8", height=0.68, label="Cone 04 Bisque (100 C/h)")
    ax1.barh(
        ys,
        g_costs,
        left=b_costs,
        color="#ea580c",
        height=0.68,
        alpha=0.92,
        label="Cone 10 Glaze (150->60 C/h or Wood)",
    )
    ax1.set_yticks(ys)
    ax1.set_yticklabels([f"{r['model_id']} ({r['fuel_type']})" for r in ok_c], fontsize=7.6)
    max_tot = max((float(r["cycle_cost_per_kg_usd"]) for r in ok_c), default=1.0)
    ax1.set_xlim(0.0, max_tot * 1.42)
    for idx, r in enumerate(ok_c):
        tot = float(r["cycle_cost_per_kg_usd"])
        b_sh = float(r["bisque_energy_share_pct"])
        ax1.text(
            tot + max_tot * 0.015,
            idx,
            f"USD {tot:.2f}/kg ({b_sh:.0f}% bisq)",
            va="center",
            fontsize=7.0,
        )
    ax1.set_xlabel("Full-Cycle Energy Cost per kg Glazed Stoneware (USD / kg)")
    ax1.set_title("21A: Combined Cone-04 Bisque + Cone-10 Glaze Energy Cost")
    ax1.legend(fontsize=7.6, loc="lower right")
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    # Right panel: 21B Single-kiln vs Hybrid Electric-Bisque annual studio bill (1,000 kg ware/yr)
    glaze_pair_order = (
        "pnw-hybrid-crossdraft",
        "kahler-salt",
        "example-catenary-gas-kiln",
        "olsen-50-patent",
        "meaders-groundhog",
    )
    s_map = {str(r["glaze_kiln"]): r for r in hyb_rows if str(r.get("architecture")) == "single"}
    h_map = {str(r["glaze_kiln"]): r for r in hyb_rows if str(r.get("architecture")) == "hybrid"}
    el_ref = next(
        (r for r in hyb_rows if str(r.get("glaze_kiln")) == "skutt-km-1227-3"),
        None,
    )
    gx = list(range(len(glaze_pair_order)))
    bw = 0.34
    s_vals = [float(s_map[g]["annual_total_usd_1000kg"]) for g in glaze_pair_order]
    h_vals = [float(h_map[g]["annual_total_usd_1000kg"]) for g in glaze_pair_order]
    ax2.bar(
        [i - bw / 2 for i in gx],
        s_vals,
        width=bw,
        color="#64748b",
        alpha=0.88,
        label="Single-Kiln Studio (Bisque + Glaze in Same Kiln)",
    )
    ax2.bar(
        [i + bw / 2 for i in gx],
        h_vals,
        width=bw,
        color="#16a34a",
        alpha=0.92,
        label="Hybrid Studio (Skutt Electric Bisque + Glaze Kiln)",
    )
    for i in range(len(glaze_pair_order)):
        sv, hv = s_vals[i], h_vals[i]
        diff = sv - hv
        tag = f"-USD {diff:.0f}" if diff >= 0.0 else f"+USD {-diff:.0f}"
        ax2.text(i - bw / 2, sv + 14, f"{sv:.0f}", ha="center", va="bottom", fontsize=7.0)
        ax2.text(
            i + bw / 2,
            hv + 14,
            f"{hv:.0f}\n({tag})",
            ha="center",
            va="bottom",
            fontsize=6.8,
            color="#15803d" if diff > 0 else "#b45309",
        )
    if el_ref is not None:
        el_v = float(el_ref["annual_total_usd_1000kg"])
        ax2.axhline(
            el_v,
            color="#2563eb",
            linestyle="--",
            linewidth=1.2,
            label=f"All-Electric Skutt Baseline (USD {el_v:.0f}/yr)",
        )
    ax2.set_xticks(gx)
    ax2.set_xticklabels(
        [m.replace("example-", "ex-") for m in glaze_pair_order],
        rotation=18,
        ha="right",
        fontsize=7.6,
    )
    ax2.set_ylim(0.0, max(s_vals + h_vals, default=800.0) * 1.24)
    ax2.set_ylabel("Annual Kiln Energy Bill for 1,000 kg Stoneware (USD / yr)")
    ax2.set_title("21B: Single-Kiln vs Hybrid Electric-Bisque Studio Economics")
    ax2.legend(fontsize=7.3, loc="upper left")
    ax2.grid(axis="y", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave21_bisque_glaze_and_hybrid_studios.png", dpi=160)
    plt.close(fig)


def run_wave21() -> int:
    ng_fuel = gas_mod.natural_gas()
    pr_fuel = gas_mod.propane()
    wd_fuel = gas_mod.wood(0.12, 18.5e6)
    rates = {
        "ng_mj": _cantera_co2_per_kg(ng_fuel, 1.1) / (ng_fuel.hhv / 1e6),
        "pr_mj": _cantera_co2_per_kg(pr_fuel, 1.1) / (pr_fuel.hhv / 1e6),
        "wd_dry_kg": _cantera_co2_per_kg(wd_fuel, 1.2),
        "epa_kwh": 0.386,
        "clean_kwh": 0.050,
    }
    models_21 = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "electric-car-45",
        "olsen-kit-24",
        "olsen-50-patent",
        "olsen-50-car",
        "kaneko-car",
        "kahler-salt",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "olsen-fast-fire",
        "meaders-groundhog",
    )
    workers = max(1, min(len(models_21), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        cyc_rows = list(pool.map(_wave21_job, [(m, rates) for m in models_21]))
    _write_table(cyc_rows, "wave21_bisque_glaze_cycle")

    by_m = {str(r["model_id"]): r for r in cyc_rows if r.get("status") == "ok"}
    studio_specs: list[tuple[str, str, str, str]] = [
        ("Single Electric (Skutt)", "single", "skutt-km-1227-3", "skutt-km-1227-3"),
        (
            "Single Electric (Front-Load)",
            "single",
            "example-electric-front-loader",
            "example-electric-front-loader",
        ),
        ("Single Electric (Car 45)", "single", "electric-car-45", "electric-car-45"),
        ("Single Propane (PNW)", "single", "pnw-hybrid-crossdraft", "pnw-hybrid-crossdraft"),
        (
            "Hybrid (Skutt Bisq + PNW Glaze)",
            "hybrid",
            "skutt-km-1227-3",
            "pnw-hybrid-crossdraft",
        ),
        ("Single Propane (Kahler Salt)", "single", "kahler-salt", "kahler-salt"),
        ("Hybrid (Skutt Bisq + Kahler Glaze)", "hybrid", "skutt-km-1227-3", "kahler-salt"),
        (
            "Single Propane (Catenary)",
            "single",
            "example-catenary-gas-kiln",
            "example-catenary-gas-kiln",
        ),
        (
            "Hybrid (Skutt Bisq + Catenary)",
            "hybrid",
            "skutt-km-1227-3",
            "example-catenary-gas-kiln",
        ),
        ("Single NG (Olsen 50 Patent)", "single", "olsen-50-patent", "olsen-50-patent"),
        ("Hybrid (Skutt Bisq + Olsen 50)", "hybrid", "skutt-km-1227-3", "olsen-50-patent"),
        ("Single Wood (Meaders)", "single", "meaders-groundhog", "meaders-groundhog"),
        ("Hybrid (Skutt Bisq + Meaders)", "hybrid", "skutt-km-1227-3", "meaders-groundhog"),
    ]
    hyb_rows: list[dict[str, Any]] = []
    for label, arch, b_mid, g_mid in studio_specs:
        rb = by_m[b_mid]
        rg = by_m[g_mid]
        b_usd = 1000.0 * float(rb["bisque_cost_per_kg_usd"])
        g_usd = 1000.0 * float(rg["glaze_cost_per_kg_usd"])
        tot_usd = b_usd + g_usd
        epa_co2 = 1000.0 * (
            float(rb["bisque_fossil_co2_per_kg"]) + float(rg["glaze_fossil_co2_per_kg"])
        )
        cln_co2 = 1000.0 * (
            float(rb["bisque_clean_co2_per_kg"]) + float(rg["glaze_clean_co2_per_kg"])
        )
        hrs = (1000.0 / float(rb["ware_kg"])) * float(rb["bisque_time_h"]) + (
            1000.0 / float(rg["ware_kg"])
        ) * float(rg["glaze_time_h"])
        hyb_rows.append(
            {
                "study": "21B-hybrid-studio-1000kg",
                "studio_label": label,
                "architecture": arch,
                "bisque_kiln": b_mid,
                "glaze_kiln": g_mid,
                "annual_bisque_usd_1000kg": round(b_usd, 1),
                "annual_glaze_usd_1000kg": round(g_usd, 1),
                "annual_total_usd_1000kg": round(tot_usd, 1),
                "annual_fossil_co2_epa_kg": round(epa_co2, 1),
                "annual_fossil_co2_clean_kg": round(cln_co2, 1),
                "annual_kiln_hours": round(hrs, 1),
                "savings_vs_single_usd": None,
                "co2_delta_vs_single_kg": None,
            }
        )
    s_lookup = {r["glaze_kiln"]: r for r in hyb_rows if r["architecture"] == "single"}
    for r in hyb_rows:
        if r["architecture"] == "hybrid" and r["glaze_kiln"] in s_lookup:
            ref_s = s_lookup[r["glaze_kiln"]]
            r["savings_vs_single_usd"] = round(
                float(ref_s["annual_total_usd_1000kg"]) - float(r["annual_total_usd_1000kg"]), 1
            )
            r["co2_delta_vs_single_kg"] = round(
                float(r["annual_fossil_co2_epa_kg"]) - float(ref_s["annual_fossil_co2_epa_kg"]), 1
            )
    _write_table(hyb_rows, "wave21_hybrid_studio_matrix")
    _plot_wave21(cyc_rows, hyb_rows)
    _write_design_rules()

    ok_c = [r for r in cyc_rows if r.get("status") == "ok"]
    lines = [
        "## Wave 21 — Cone-04 Bisque + Cone-10 Glaze Cycle & Hybrid Studio Economics",
        "",
        f"- **Evaluated:** {len(ok_c)}/{len(cyc_rows)} full two-firing cycles (`Cone 04` @"
        f" `100 C/h` + `Cone 10` @ `150->60 C/h` / wood) + {len(hyb_rows)} annual"
        " 1,000 kg/yr studio configs.",
        "- **Outputs:** `wave21_bisque_glaze_cycle.csv/.json`,"
        " `wave21_hybrid_studio_matrix.csv/.json`,"
        " `plots/wave21_bisque_glaze_and_hybrid_studios.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 21A — Full Production Cycle (`Cone 04 Bisque + Cone 10 Glaze`)",
        "",
        "| Model | Fuel | Bisque (MJ) | Glaze (MJ) | Bisque Share | Cycle MJ/kg "
        "| Bisque $/kg | Glaze $/kg | Cycle $/kg | Fossil CO2 (kg/kg) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in cyc_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | err | - | - | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{r['model_id']}` | {r['fuel_type']} | {r['bisque_gross_MJ']:.0f} "
            f"| {r['glaze_gross_MJ']:.0f} | {r['bisque_energy_share_pct']:.1f}% "
            f"| {r['cycle_MJ_per_kg']:.1f} | ${r['bisque_cost_per_kg_usd']:.3f} "
            f"| ${r['glaze_cost_per_kg_usd']:.3f} | ${r['cycle_cost_per_kg_usd']:.3f} "
            f"| {r['cycle_fossil_co2_per_kg']:.3f} |"
        )
    lines.extend(
        [
            "",
            "### 21B — Studio Architecture Benchmark (`1,000 kg Finished Cone-10 Ware / Year`)",
            "",
            "| Studio Setup | Bisque ($/yr) | Glaze ($/yr) | Total ($/yr) "
            "| EPA CO2 (kg/yr) | Clean CO2 (kg/yr) | Hrs/yr | vs Single ($) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in hyb_rows:
        sav = (
            f"{r['savings_vs_single_usd']:+.1f}" if r["savings_vs_single_usd"] is not None else "-"
        )
        lines.append(
            f"| {r['studio_label']} | ${r['annual_bisque_usd_1000kg']:.0f} "
            f"| ${r['annual_glaze_usd_1000kg']:.0f} | ${r['annual_total_usd_1000kg']:.0f} "
            f"| {r['annual_fossil_co2_epa_kg']:.0f} | {r['annual_fossil_co2_clean_kg']:.0f} "
            f"| {r['annual_kiln_hours']:.0f} | {sav} |"
        )
    _append_summary("<!-- START:WAVE21 -->", "\n".join(lines))
    print(
        f"Wave 21 complete: {len(ok_c)}/{len(cyc_rows)} cycles + {len(hyb_rows)} studios"
        f" -> {OUT_DIR}"
    )
    return 0


def _material_density_fallback(
    mat_name: str, part_kind: str, lib_dens: dict[str, float]
) -> tuple[float, bool]:
    if mat_name in lib_dens:
        return lib_dens[mat_name], True
    if part_kind in ("steel", "hardware", "burner", "manifold", "damper", "grate"):
        return 7850.0, True
    if part_kind in ("shelf", "post"):
        return 2100.0, True
    low = mat_name.lower()
    fallbacks = (
        ("stainless", 7900.0),
        ("steel", 7850.0),
        ("iron", 7200.0),
        ("brass", 8500.0),
        ("bronze", 8500.0),
        ("aluminum", 2700.0),
        ("cordierite", 2100.0),
        ("silicon-carbide", 2700.0),
        ("sic", 2700.0),
        ("mullite", 2500.0),
        ("earth", 1600.0),
        ("soil", 1600.0),
        ("sand", 1600.0),
        ("mortar", 1800.0),
        ("clay", 1600.0),
    )
    for key, val in fallbacks:
        if key in low:
            return val, True
    return 1800.0, False


def _wave22_job(spec: tuple[str, dict[str, float]]) -> dict[str, Any]:
    path_str, lib_dens = spec
    p = Path(path_str)
    mid = p.stem
    row: dict[str, Any] = {
        "study": "22A-opencascade-mass-footprint",
        "model_id": mid,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        k_kind = str(kiln.kind)
        kind_obj = build.kind_of(kiln)
        solid = kind_obj.solid(kiln)
        ware_kg = float(si(kiln.load.ware.quantity("[mass]"), "kg"))
        shelves_kg = float(si(kiln.load.shelves.quantity("[mass]"), "kg"))

        masonry_v = backup_v = steel_v = furn_v = 0.0
        masonry_m = backup_m = steel_m = furn_m = 0.0
        masonry_n = backup_n = steel_n = furn_n = 0
        unmatched: set[str] = set()
        min_x = min_y = min_z = float("inf")
        max_x = max_y = max_z = float("-inf")

        for part in solid.parts:
            vol_m3 = float(part.solid.volume) / 1e9
            pk = str(part.kind)
            dens, matched = _material_density_fallback(str(part.material), pk, lib_dens)
            if not matched:
                unmatched.add(str(part.material))
            mass_kg = vol_m3 * dens
            if pk in ("steel", "hardware", "burner", "manifold", "damper", "grate"):
                steel_n += 1
                steel_v += vol_m3
                steel_m += mass_kg
            elif "backup" in pk:
                backup_n += 1
                backup_v += vol_m3
                backup_m += mass_kg
            elif pk in ("shelf", "post"):
                furn_n += 1
                furn_v += vol_m3
                furn_m += mass_kg
            else:
                masonry_n += 1
                masonry_v += vol_m3
                masonry_m += mass_kg

            bb = part.solid.bounding_box()
            min_x = min(min_x, float(bb.min.X) / 1000.0)
            min_y = min(min_y, float(bb.min.Y) / 1000.0)
            min_z = min(min_z, float(bb.min.Z) / 1000.0)
            max_x = max(max_x, float(bb.max.X) / 1000.0)
            max_y = max(max_y, float(bb.max.Y) / 1000.0)
            max_z = max(max_z, float(bb.max.Z) / 1000.0)

        bx = max(max_x - min_x, 0.01)
        by = max(max_y - min_y, 0.01)
        bz = max(max_z - min_z, 0.01)
        footprint_m2 = bx * by
        footprint_ft2 = footprint_m2 / (0.3048**2)
        dry_mass_kg = masonry_m + backup_m + steel_m
        loaded_mass_kg = dry_mass_kg + ware_kg + shelves_kg
        floor_kg_m2 = loaded_mass_kg / max(footprint_m2, 1e-6)
        floor_psf = (loaded_mass_kg * 2.20462262) / max(footprint_ft2, 1e-6)

        if floor_psf < 60.0:
            slab = "Wood/Light (<60 psf)"
        elif floor_psf < 150.0:
            slab = "Residential 4in Slab (60-150 psf)"
        elif floor_psf < 350.0:
            slab = "Commercial Slab (150-350 psf)"
        else:
            slab = "Dedicated Footing (>350 psf)"

        row.update(
            {
                "kind": k_kind,
                "fuel_type": _fuel_type(kiln),
                "total_parts": len(solid.parts),
                "masonry_parts": masonry_n,
                "backup_parts": backup_n,
                "steel_parts": steel_n,
                "furniture_parts": furn_n,
                "total_solid_vol_m3": round(masonry_v + backup_v + steel_v + furn_v, 4),
                "masonry_mass_kg": round(masonry_m, 1),
                "backup_mass_kg": round(backup_m, 1),
                "steel_mass_kg": round(steel_m, 1),
                "furniture_cad_mass_kg": round(furn_m, 1),
                "dry_kiln_mass_kg": round(dry_mass_kg, 1),
                "ware_kg": round(ware_kg, 1),
                "shelves_kg": round(shelves_kg, 1),
                "loaded_total_mass_kg": round(loaded_mass_kg, 1),
                "bbox_x_m": round(bx, 3),
                "bbox_y_m": round(by, 3),
                "bbox_z_m": round(bz, 3),
                "footprint_m2": round(footprint_m2, 3),
                "footprint_ft2": round(footprint_ft2, 2),
                "floor_load_kg_m2": round(floor_kg_m2, 1),
                "floor_load_psf": round(floor_psf, 1),
                "slab_class": slab,
                "ware_per_footprint_kg_m2": round(ware_kg / max(footprint_m2, 1e-6), 1),
                "kiln_to_ware_mass_ratio": round(dry_mass_kg / max(ware_kg, 1e-6), 2),
                "unmatched_materials": ", ".join(sorted(unmatched)) if unmatched else "",
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave22(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.0, 6.8), constrained_layout=True)

    lbl_offsets_a: dict[str, tuple[int, int]] = {
        "skutt-km-1227-3": (7, 5),
        "example-electric-front-loader": (7, -11),
        "electric-car-45": (7, 5),
        "olsen-fast-fire": (-28, -14),
        "olsen-50-patent": (-62, 22),
        "kahler-salt": (7, 4),
        "kaneko-car": (-48, 8),
        "meaders-groundhog": (9, -15),
        "bidai": (-18, -13),
        "kawaii": (-34, 8),
        "fujiwara-bizen": (-62, -13),
        "bowen-mountain": (7, -9),
    }
    for r in ok:
        mid = str(r["model_id"])
        col = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        mass_t = float(r["loaded_total_mass_kg"]) / 1000.0
        psf = float(r["floor_load_psf"])
        ax1.scatter(mass_t, psf, color=col, s=64, alpha=0.9, edgecolors="#0f172a", linewidths=0.5)
        if mid in lbl_offsets_a:
            short = mid.replace("example-", "ex-")
            off = lbl_offsets_a[mid]
            ax1.annotate(
                short,
                (mass_t, psf),
                fontsize=6.9,
                xytext=off,
                textcoords="offset points",
                arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.7}
                if abs(off[0]) > 20 or abs(off[1]) > 16
                else None,
            )
    ax1.axhline(
        50.0, color="#16a34a", linestyle="--", linewidth=1.0, label="50 psf Wood Floor Limit"
    )
    ax1.axhline(
        150.0, color="#f59e0b", linestyle="--", linewidth=1.0, label="150 psf 4in Residential Slab"
    )
    ax1.axhline(
        350.0, color="#dc2626", linestyle="--", linewidth=1.0, label="350 psf Commercial Slab"
    )
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlabel("Total Loaded Kiln Weight (metric tonnes, log scale)")
    ax1.set_ylabel("Floor Slab Bearing Pressure (lb/ft2 psf, log scale)")
    ax1.set_title("22A: OpenCascade B-Rep Loaded Weight vs Floor Bearing Pressure")
    ax1.legend(fontsize=7.3, loc="upper left")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    lbl_offsets_b: dict[str, tuple[int, int]] = {
        "skutt-km-1227-3": (7, -10),
        "example-electric-front-loader": (7, 5),
        "electric-car-45": (7, -4),
        "olsen-fast-fire": (7, -10),
        "olsen-50-patent": (-18, 22),
        "kahler-salt": (7, 5),
        "kaneko-car": (7, -4),
        "meaders-groundhog": (-70, 6),
        "bidai": (-16, -14),
        "kawaii": (-34, 8),
        "fujiwara-bizen": (-62, -13),
        "bowen-mountain": (-68, 7),
    }
    for r in ok:
        if r.get("specific_energy_MJ_kg_ware") is None:
            continue
        mid = str(r["model_id"])
        col = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        ratio = float(r["kiln_to_ware_mass_ratio"])
        spec_e = float(r["specific_energy_MJ_kg_ware"])
        ax2.scatter(ratio, spec_e, color=col, s=64, alpha=0.9, edgecolors="#0f172a", linewidths=0.5)
        if mid in lbl_offsets_b:
            off_b = lbl_offsets_b[mid]
            ax2.annotate(
                mid.replace("example-", "ex-"),
                (ratio, spec_e),
                fontsize=6.9,
                xytext=off_b,
                textcoords="offset points",
                arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.7}
                if abs(off_b[1]) > 16
                else None,
            )
    handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=c, markersize=6.5, label=k)
        for k, c in FAMILY_COLORS.items()
    ]
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_xlabel("Dry Kiln Masonry Mass / Ware Mass Ratio (kg/kg, log scale)")
    ax2.set_ylabel("Specific Cone-10 Energy Intensity (MJ / kg ware, log scale)")
    ax2.set_title("22B: Brick-to-Ware Mass Ratio Drives Cone-10 Energy Intensity")
    ax2.legend(handles=handles, fontsize=6.6, loc="upper left", ncols=2)
    ax2.grid(True, which="both", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave22_structural_mass_and_floor_loading.png", dpi=160)
    plt.close(fig)


def run_wave22() -> int:
    w1_path = OUT_DIR / "wave1_catalog_baseline.json"
    if not w1_path.exists():
        run_wave1()
    w1_map = {
        str(r["model_id"]): r
        for r in json.loads(w1_path.read_text("utf-8"))
        if r.get("status") == "ok"
    }
    lib_dens = {
        mid: float(si(parse_quantity(m.density, "[mass] / [length] ** 3"), "kg/m**3"))
        for mid, m in library.materials().items()
    }
    paths = sorted(RESOLVED_DIR.glob("*.yaml"))
    workers = max(1, min(len(paths), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(_wave22_job, [(str(p), lib_dens) for p in paths]))

    for r in rows:
        w1 = w1_map.get(str(r["model_id"]))
        if w1:
            r["chamber_vol_ft3"] = w1.get("chamber_vol_ft3")
            r["gross_energy_MJ"] = w1.get("gross_energy_MJ")
            r["ware_efficiency_pct"] = w1.get("ware_efficiency_pct")
            r["specific_energy_MJ_kg_ware"] = w1.get("specific_energy_MJ_kg_ware")

    _write_table(rows, "wave22_structural_mass_footprint")
    _plot_wave22(rows)
    _write_design_rules()

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    lines = [
        "## Wave 22 — OpenCascade B-Rep Structural Mass, Floor Loading & Studio Footprint",
        "",
        f"- **Evaluated:** {ok_cnt}/{len(rows)} resolved OpenCascade 3D solids across all 11 kiln"
        " families.",
        "- **Outputs:** `wave22_structural_mass_footprint.csv/.json`,"
        " `plots/wave22_structural_mass_and_floor_loading.png`, and updated `DESIGN_RULES.md`.",
        "",
        "| Model | Kind | Parts | Masonry (kg) | Steel (kg) | Loaded (kg) | Footprint (m2) "
        "| Floor (psf) | Slab Class | Ware/m2 | Mass Ratio |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for r in sorted(rows, key=lambda x: float(x.get("loaded_total_mass_kg") or 0.0)):
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | err | - | - | - | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} | {r['total_parts']} "
            f"| {r['masonry_mass_kg']:,.0f} | {r['steel_mass_kg']:,.0f} "
            f"| {r['loaded_total_mass_kg']:,.0f} | {r['footprint_m2']:.2f} "
            f"| {r['floor_load_psf']:.0f} | {r['slab_class']} "
            f"| {r['ware_per_footprint_kg_m2']:.1f} | {r['kiln_to_ware_mass_ratio']:.1f}x |"
        )
    _append_summary("<!-- START:WAVE22 -->", "\n".join(lines))
    print(f"Wave 22 complete: {ok_cnt}/{len(rows)} B-Rep solids -> {OUT_DIR}")
    return 0


def _wave23_job(spec: tuple[str, str, str, KilnDesignBrief]) -> dict[str, Any]:
    study_name, brief_id, group, brief = spec
    row: dict[str, Any] = {
        "study": study_name,
        "brief_id": brief_id,
        "group": group,
        "ware_volume_l": brief.ware_volume_l,
        "target_cone": brief.target_cone,
        "fuel_kind": brief.fuel_kind,
        "atmosphere": brief.atmosphere,
        "target_firing_hours": brief.target_firing_hours,
        "max_outer_width_m": brief.max_outer_width_m,
        "synth_kind": None,
        "synth_ok": False,
        "solver_ok": False,
        "status": "ok",
        "error": None,
        "part_count": None,
        "total_solid_vol_m3": None,
        "top_precedent": None,
    }
    try:
        synth = synth_mod.synthesize_resolved(brief, tolerance_mm=10.0)
        row["synth_ok"] = True
        row["synth_kind"] = synth.kind
        row["part_count"] = synth.detail["part_count"]
        row["total_solid_vol_m3"] = synth.detail["total_volume_m3"]
        if synth.precedents:
            row["top_precedent"] = synth.precedents[0].kiln_id
        kiln: Any = build.loads(synth.yaml_text, label=brief_id)
        ev = evaluate_loaded_kiln(brief_id, kiln)
        ev.pop("study", None)
        if ev.get("status") == "ok":
            row["solver_ok"] = True
            gross_mj = float(ev.get("gross_energy_MJ") or 0.0)
            ware_kg = max(float(ev.get("ware_kg") or 1.0), 1e-6)
            cost_usd = _cost_from_gross(kiln, gross_mj)
            row["cost_per_firing_usd"] = round(cost_usd, 2)
            row["cost_per_kg_ware_usd"] = round(cost_usd / ware_kg, 4)
        else:
            row["status"] = "error"
            row["error"] = ev.get("error")
        row.update({k: v for k, v in ev.items() if k not in ("model_id", "status", "error")})
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave23(rows: list[dict[str, Any]], w1_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.0, 6.7), constrained_layout=True)

    # Left panel: 23A Synthesized scaling curves vs 27-model published catalog
    cat_ok = [r for r in w1_rows if r.get("status") == "ok" and r.get("specific_energy_MJ_kg_ware")]
    ax1.scatter(
        [float(r["chamber_vol_ft3"]) for r in cat_ok],
        [float(r["specific_energy_MJ_kg_ware"]) for r in cat_ok],
        color="#cbd5e1",
        edgecolors="#64748b",
        s=46,
        alpha=0.85,
        label="Published Catalog (27 models)",
        zorder=2,
    )
    anchor_offsets = {
        "skutt-km-1227-3": (-28, -14),
        "olsen-50-patent": (6, -11),
        "pnw-hybrid-crossdraft": (-52, 8),
        "example-catenary-gas-kiln": (-78, -12),
        "meaders-groundhog": (-56, 8),
        "kaneko-car": (-38, -13),
    }
    for r in cat_ok:
        mid = str(r["model_id"])
        if mid in anchor_offsets:
            ax1.annotate(
                mid.replace("example-", "ex-"),
                (float(r["chamber_vol_ft3"]), float(r["specific_energy_MJ_kg_ware"])),
                fontsize=6.5,
                color="#475569",
                xytext=anchor_offsets[mid],
                textcoords="offset points",
            )

    s23a = [
        r
        for r in rows
        if r.get("study") == "23A-synth-scaling"
        and r.get("status") == "ok"
        and r.get("specific_energy_MJ_kg_ware")
    ]
    by_g: dict[str, list[dict[str, Any]]] = {}
    for r in s23a:
        by_g.setdefault(str(r["group"]), []).append(r)
    for grp, grows in sorted(by_g.items()):
        grows.sort(key=lambda r: float(r["chamber_vol_ft3"]))
        col = FAMILY_COLORS.get(grp, "#334155")
        xs = [float(r["chamber_vol_ft3"]) for r in grows]
        ys = [float(r["specific_energy_MJ_kg_ware"]) for r in grows]
        ax1.plot(
            xs,
            ys,
            marker="D",
            markersize=6.5,
            linewidth=2.1,
            color=col,
            label=f"Synthesized {grp}",
            zorder=4,
        )
        for r in grows:
            ax1.annotate(
                f"{int(r['ware_volume_l'])}L",
                (float(r["chamber_vol_ft3"]), float(r["specific_energy_MJ_kg_ware"])),
                fontsize=6.8,
                fontweight="bold",
                color=col,
                xytext=(5, 4),
                textcoords="offset points",
            )
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlabel("Chamber Volume (cu ft, log scale)")
    ax1.set_ylabel("Specific Cone-10 Energy Intensity (MJ / kg ware, log scale)")
    ax1.set_title("23A: Design 3 Synthesizer Calibration vs Published Catalog")
    ax1.legend(fontsize=7.2, loc="lower left")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    # Right panel: 23B 500L constraint stress-tests
    s23b = [r for r in rows if r.get("study") == "23B-synth-constraints"]
    ys2 = list(range(len(s23b)))
    vals2 = [float(r["gross_energy_MJ"] or 0.0) if r.get("status") == "ok" else 0.0 for r in s23b]
    cols2 = [
        FAMILY_COLORS.get(str(r.get("synth_kind") or r["group"]), "#64748b")
        if r.get("status") == "ok"
        else "#fca5a5"
        for r in s23b
    ]
    ax2.barh(ys2, vals2, color=cols2, height=0.66, alpha=0.9)
    ax2.set_yticks(ys2)
    ax2.set_yticklabels([str(r["brief_id"]) for r in s23b], fontsize=7.4)
    max_e2 = max(vals2 or [5000.0])
    ax2.set_xlim(0.0, max_e2 * 1.48)
    for idx, r in enumerate(s23b):
        if r.get("status") != "ok":
            ax2.text(
                max_e2 * 0.02,
                idx,
                f"LIMIT: {str(r.get('error') or 'err')[:48]}",
                va="center",
                fontsize=6.7,
                color="#b91c1c",
                fontweight="bold",
            )
            continue
        t_h = f"{r['time_to_target_h']:.1f}h" if r.get("time_to_target_h") else "never"
        extra = (
            f"{r['draft_surplus_Pa']:+.1f}Pa"
            if r.get("draft_surplus_Pa") is not None
            else (
                f"{r['surface_load_W_in2']:.1f}W/in2"
                if r.get("surface_load_W_in2") is not None
                else ""
            )
        )
        ax2.text(
            vals2[idx] + max_e2 * 0.015,
            idx,
            f"{vals2[idx]:,.0f}MJ | {t_h} | {extra} | {r['part_count']}p",
            va="center",
            fontsize=6.8,
        )
    ax2.set_xlabel("Cone-10 (or Cone-6) Gross Firing Energy (MJ)")
    ax2.set_title("23B: 500 L Brief Constraints (Atmosphere, Speed, Width, Cone)")
    ax2.grid(axis="x", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave23_synthesizer_calibration.png", dpi=160)
    plt.close(fig)


def run_wave23() -> int:
    w1_path = OUT_DIR / "wave1_catalog_baseline.json"
    if not w1_path.exists():
        run_wave1()
    w1_rows: list[dict[str, Any]] = json.loads(w1_path.read_text("utf-8"))

    specs: list[tuple[str, str, str, KilnDesignBrief]] = []
    for vol_l in (150, 400, 800, 1500):
        specs.extend(
            [
                (
                    "23A-synth-scaling",
                    f"synth-elec-{vol_l}L",
                    "box-electric",
                    KilnDesignBrief(
                        ware_volume_l=vol_l,
                        target_cone="10",
                        fuel_kind="electric",
                        draft_kind="none",
                        atmosphere="oxidation",
                        name=f"Synth Electric {vol_l}L",
                    ),
                ),
                (
                    "23A-synth-scaling",
                    f"synth-cross-{vol_l}L",
                    "crossdraft",
                    KilnDesignBrief(
                        ware_volume_l=vol_l,
                        target_cone="10",
                        fuel_kind="natural_gas",
                        draft_kind="crossdraft",
                        atmosphere="reduction",
                        name=f"Synth Crossdraft {vol_l}L",
                    ),
                ),
                (
                    "23A-synth-scaling",
                    f"synth-cat-{vol_l}L",
                    "catenary",
                    KilnDesignBrief(
                        ware_volume_l=vol_l,
                        target_cone="10",
                        fuel_kind="propane",
                        draft_kind="catenary",
                        roof_preference="catenary",
                        atmosphere="reduction",
                        name=f"Synth Catenary {vol_l}L",
                    ),
                ),
                (
                    "23A-synth-scaling",
                    f"synth-hog-{vol_l}L",
                    "groundhog",
                    KilnDesignBrief(
                        ware_volume_l=vol_l,
                        target_cone="10",
                        fuel_kind="wood",
                        draft_kind="crossdraft",
                        atmosphere="reduction",
                        name=f"Synth Groundhog {vol_l}L",
                    ),
                ),
            ]
        )

    specs.extend(
        [
            (
                "23B-synth-constraints",
                "500L-cross-ox",
                "crossdraft",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="natural_gas",
                    draft_kind="crossdraft",
                    atmosphere="oxidation",
                    name="500L Crossdraft Ox",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-cross-red",
                "crossdraft",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="natural_gas",
                    draft_kind="crossdraft",
                    atmosphere="reduction",
                    name="500L Crossdraft Red",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-cross-salt",
                "crossdraft",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="propane",
                    draft_kind="crossdraft",
                    atmosphere="salt_soda",
                    name="500L Crossdraft Salt",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-cross-fast6h",
                "crossdraft",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="natural_gas",
                    draft_kind="crossdraft",
                    atmosphere="reduction",
                    target_firing_hours=6.0,
                    name="500L Crossdraft 6h",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-cross-slow14h",
                "crossdraft",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="natural_gas",
                    draft_kind="crossdraft",
                    atmosphere="reduction",
                    target_firing_hours=14.0,
                    name="500L Crossdraft 14h",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-cat-fast6h",
                "catenary",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="propane",
                    draft_kind="catenary",
                    roof_preference="catenary",
                    atmosphere="reduction",
                    target_firing_hours=6.0,
                    name="500L Catenary 6h",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-cat-slow14h",
                "catenary",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="propane",
                    draft_kind="catenary",
                    roof_preference="catenary",
                    atmosphere="reduction",
                    target_firing_hours=14.0,
                    name="500L Catenary 14h",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-elec-fast6h",
                "box-electric",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="electric",
                    draft_kind="none",
                    atmosphere="oxidation",
                    target_firing_hours=6.0,
                    name="500L Electric 6h",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-elec-slow14h",
                "box-electric",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="electric",
                    draft_kind="none",
                    atmosphere="oxidation",
                    target_firing_hours=14.0,
                    name="500L Electric 14h",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-elec-narrow135",
                "box-electric",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="electric",
                    draft_kind="none",
                    atmosphere="oxidation",
                    max_outer_width_m=1.35,
                    name="500L Electric 1.35m",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-cross-narrow135",
                "crossdraft",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="10",
                    fuel_kind="natural_gas",
                    draft_kind="crossdraft",
                    atmosphere="reduction",
                    max_outer_width_m=1.35,
                    name="500L Crossdraft 1.35m",
                ),
            ),
            (
                "23B-synth-constraints",
                "500L-elec-cone6",
                "box-electric",
                KilnDesignBrief(
                    ware_volume_l=500,
                    target_cone="6",
                    fuel_kind="electric",
                    draft_kind="none",
                    atmosphere="oxidation",
                    name="500L Electric Cone 6",
                ),
            ),
        ]
    )

    workers = max(1, min(len(specs), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(_wave23_job, specs))
    _write_table(rows, "wave23_synthesizer_benchmark")
    _plot_wave23(rows, w1_rows)
    _write_design_rules()

    synth_ok = sum(1 for r in rows if r.get("synth_ok"))
    solv_ok = sum(1 for r in rows if r.get("status") == "ok")
    lines = [
        "## Wave 23 — Design 3 Synthesizer Calibration, OpenCascade B-Rep & Catalog Benchmark",
        "",
        f"- **Evaluated:** {len(rows)} `KilnDesignBrief` specs (`{synth_ok}/{len(rows)}` B-Rep"
        f" zero-overlap builds, `{solv_ok}/{len(rows)}` full thermal+draft passes).",
        "- **Outputs:** `wave23_synthesizer_benchmark.csv/.json`,"
        " `plots/wave23_synthesizer_calibration.png`, and updated `DESIGN_RULES.md`.",
        "",
        "| Brief ID | Study | Kernel | Parts | Vol (ft3) | Climb (h) | Gross (MJ) "
        "| Ware Eff (%) | $/kg | Draft / W_in2 | Precedent |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in rows:
        if r.get("status") != "ok":
            err = str(r.get("error") or "err")[:52]
            lines.append(
                f"| `{r['brief_id']}` | {r['study']} | {r.get('synth_kind') or r['group']} "
                f"| {r.get('part_count') or '-'} | - | - | - | - | - | err: {err} | - |"
            )
            continue
        t_h = f"{r['time_to_target_h']:.2f}" if r.get("time_to_target_h") is not None else "never"
        ext = (
            f"{r['draft_surplus_Pa']:+.2f} Pa"
            if r.get("draft_surplus_Pa") is not None
            else (
                f"{r['draft_lift_Pa']:.1f} Pa"
                if r.get("draft_lift_Pa") is not None
                else f"{r.get('surface_load_W_in2') or 0:.1f} W/in2"
            )
        )
        lines.append(
            f"| `{r['brief_id']}` | {r['study']} | {r['synth_kind']} | {r['part_count']} "
            f"| {r['chamber_vol_ft3']:.1f} | {t_h} | {r['gross_energy_MJ']:.0f} "
            f"| {r['ware_efficiency_pct']:.1f}% | ${r['cost_per_kg_ware_usd']:.3f} "
            f"| {ext} | `{r.get('top_precedent') or '-'}` |"
        )
    _append_summary("<!-- START:WAVE23 -->", "\n".join(lines))
    print(f"Wave 23 complete: {synth_ok} synth / {solv_ok} solver ok -> {OUT_DIR}")
    return 0


def _plot_wave24(vent_rows: list[dict[str, Any]], burner_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.0, 6.8), constrained_layout=True)

    # Left panel: 24A Canopy hood exhaust dilution CFM to 150 C
    keep_24a = {
        "olsen-fast-fire",
        "fast-fire-anderson",
        "example-catenary-gas-kiln",
        "kahler-salt",
        "olsen-kit-24",
        "pnw-hybrid-crossdraft",
        "olsen-50-patent",
        "olsen-50-car",
        "olsen-kit-100",
        "bowen-mountain",
        "meaders-groundhog",
        "kaneko-car",
        "bidai",
        "fujiwara-bizen",
    }
    sub_a = sorted(
        [r for r in vent_rows if r.get("status") == "ok" and str(r["model_id"]) in keep_24a],
        key=lambda r: float(r["hood_exhaust_cfm_150C"]),
    )
    ys = list(range(len(sub_a)))
    vals = [float(r["hood_exhaust_cfm_150C"]) for r in sub_a]
    cols = [FAMILY_COLORS.get(str(r["kind"]), "#334155") for r in sub_a]
    ax1.barh(ys, vals, color=cols, height=0.68, alpha=0.9)
    ax1.set_xscale("log")
    ax1.set_yticks(ys)
    ax1.set_yticklabels([f"{r['model_id']} ({r['kind']})" for r in sub_a], fontsize=7.5)
    max_cfm = max(vals or [1000.0])
    ax1.set_xlim(100.0, max_cfm * 6.8)
    for idx, r in enumerate(sub_a):
        v = float(r["hood_exhaust_cfm_150C"])
        mk = float(r["makeup_air_scfm"])
        kw = float(r["exhaust_plume_kW"])
        ax1.text(
            v * 1.12,
            idx,
            f"{v:,.0f} CFM (Makeup {mk:.0f}, {kw:.0f} kW)",
            va="center",
            fontsize=6.8,
        )
    ax1.set_xlabel("Canopy Hood Exhaust Flow to Temper Plume to 150 C (ACFM, log scale)")
    ax1.set_title("24A: Peak Cone-10 Canopy Hood Dilution & Makeup Air Sizing")
    ax1.grid(axis="x", which="both", linestyle=":", alpha=0.45)

    # Right panel: 24B Venturi burner sqrt(pressure) curves + turndown range
    vent_b = [r for r in burner_rows if r.get("burner_type") == "venturi"]
    curve_cols = {
        "Ransome B1": "#64748b",
        "Ransome B2": "#0891b2",
        "Ransome B3": "#2563eb",
        "Ransome B4": "#16a34a",
        "Ransome B5": "#7c3aed",
        "GACO MR750": "#ea580c",
        "GACO MR100": "#dc2626",
    }
    lbl_pos_b: dict[str, tuple[float, float]] = {}
    for r in vent_b:
        name = str(r["model"])
        c = venturi_mod.curve(name)
        ps = np.linspace(c.psi[0], c.psi[-1], 60)
        kbtus = [c.at(float(p)) / 1000.0 for p in ps]
        ls = "--" if "GACO" in name else "-"
        col = curve_cols.get(name, "#334155")
        ax2.plot(
            ps,
            kbtus,
            linestyle=ls,
            linewidth=2.0,
            color=col,
            label=f"{name} ({r['turndown_ratio']:.1f}x, USD {r['price_usd']:.0f})",
        )
        lbl_pos_b[name] = (float(c.psi[-1]), float(kbtus[-1]))

    # Add two non-overlapping real venturi operating markers
    ax2.scatter([0.289], [75.0], s=72, marker="D", color="#0f172a", zorder=6)
    ax2.annotate(
        "Olsen NG kits (MR750, 75k @ 8in wc)",
        (0.289, 75.0),
        fontsize=6.9,
        xytext=(16, 26),
        textcoords="offset points",
        arrowprops={"arrowstyle": "-", "color": "#64748b", "lw": 0.8},
    )
    pnw_k: Any = build.load(RESOLVED_DIR / "pnw-hybrid-crossdraft.yaml")
    pnw_flame = crossdraft_heat.flame(pnw_k)
    pnw_kbtu = float(pnw_flame.gross) / crossdraft_heat.burner_count(pnw_k) / BTU_HR / 1000.0
    pnw_psi = float(venturi_mod.curve("Ransome B3").pressure_for(pnw_kbtu * 1000.0))
    ax2.scatter([pnw_psi], [pnw_kbtu], s=72, marker="D", color="#0f172a", zorder=6)
    ax2.annotate(
        f"pnw-hybrid-crossdraft ({pnw_kbtu:.0f}k @ {pnw_psi:.1f}psi)",
        (pnw_psi, pnw_kbtu),
        fontsize=6.9,
        xytext=(16, -22),
        textcoords="offset points",
        arrowprops={"arrowstyle": "-", "color": "#64748b", "lw": 0.8},
    )

    ax2.axvline(0.397, color="#94a3b8", linestyle=":", linewidth=1.0)
    ax2.text(0.45, 580.0, "11 in wc NG limit", fontsize=6.8, color="#475569")
    ax2.set_xlabel("Propane Supply Pressure (psig, single orifice sqrt(P) law)")
    ax2.set_ylabel("Per-Burner Output (kBTU / hr)")
    ax2.set_title("24B: Venturi Propane Rating Curves & Turndown Envelopes")
    ax2.legend(fontsize=7.1, loc="upper left")
    ax2.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave24_ventilation_and_burner_turndown.png", dpi=160)
    plt.close(fig)


def run_wave24() -> int:
    # 24A: Studio ventilation & canopy hood dilution across all 24 fuel-fired kilns
    vent_rows: list[dict[str, Any]] = []
    t_hood_k = 423.15  # 150 C canopy duct target
    for p in sorted(RESOLVED_DIR.glob("*.yaml")):
        mid = p.stem
        kiln: Any = build.load(p)
        k_kind = str(kiln.kind)
        if k_kind not in GAS_PATH_FN:
            continue
        row: dict[str, Any] = {
            "study": "24A-ventilation-and-hood",
            "model_id": mid,
            "kind": k_kind,
            "fuel_type": _fuel_type(kiln),
            "status": "ok",
            "error": None,
        }
        try:
            rating_k = float(kiln.rating.temperature.kelvin())
            ambient_k = float(kiln.site.ambient.kelvin())
            pressure_pa = (
                float(kiln.site.pressure()) if hasattr(kiln.site, "pressure") else 101325.0
            )
            gp = GAS_PATH_FN[k_kind](kiln, rating_k)
            air_kg_s = float(gp.air)
            fuel_kg_s = float(gp.fuel)
            gas_kg_s = air_kg_s + fuel_kg_s
            rho_room = pressure_pa / (287.05 * ambient_k)
            makeup_scfm = (air_kg_s / rho_room) * 2118.880003
            louver_in2 = (makeup_scfm / 300.0) * 144.0

            t_exit_k = float(getattr(gp, "top", None) or rating_k)
            prod = _products_for_kiln(kiln, float(gp.air_ratio), ambient_k)
            rho_exit, _, _, cp_exit = prod.props(t_exit_k)
            exhaust_acfm = (gas_kg_s / rho_exit) * 2118.880003
            dil_air_kg_s = max(
                0.0,
                gas_kg_s
                * cp_exit
                * (t_exit_k - t_hood_k)
                / max(1006.0 * (t_hood_k - ambient_k), 1.0),
            )
            rho_hood = pressure_pa / (287.05 * t_hood_k)
            hood_cfm = ((gas_kg_s + dil_air_kg_s) / rho_hood) * 2118.880003
            plume_kw = gas_kg_s * cp_exit * (t_exit_k - ambient_k) / 1000.0

            row.update(
                {
                    "air_ratio": round(float(gp.air_ratio), 3),
                    "air_flow_g_s": round(air_kg_s * 1000.0, 2),
                    "gas_flow_g_s": round(gas_kg_s * 1000.0, 2),
                    "makeup_air_scfm": round(makeup_scfm, 1),
                    "min_louver_in2": round(louver_in2, 1),
                    "stack_exit_C": round(t_exit_k - 273.15, 1),
                    "raw_exhaust_acfm": round(exhaust_acfm, 1),
                    "hood_dilution_ratio": round(dil_air_kg_s / max(gas_kg_s, 1e-9), 2),
                    "hood_exhaust_cfm_150C": round(hood_cfm, 1),
                    "exhaust_plume_kW": round(plume_kw, 1),
                    "residence_s": round(float(gp.residence), 3),
                }
            )
        except Exception as exc:
            row["status"] = "error"
            row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
        vent_rows.append(row)
    _write_table(vent_rows, "wave24_ventilation_and_makeup_air")

    # 24B: Venturi & Forced-Air Power Burner Hardware Envelope
    gas_yaml = resources.files("kilndesigner.data").joinpath("gas.yaml").read_text(encoding="utf-8")
    gas_data: Any = yaml.safe_load(gas_yaml)
    prop_stoich = gas_mod.products(gas_mod.propane(), 1.0, 294.261)
    burner_rows: list[dict[str, Any]] = []

    for model, meta in gas_data["venturi_burners"]["models"].items():
        c = venturi_mod.curve(str(model))
        min_btu = float(c.btu_hr[0])
        max_btu = float(c.btu_hr[-1])
        price = float(meta["price"])
        ng_8: float | None = None
        ng_11: float | None = None
        if c.natural_gas is not None:
            in_wc, btu_ng = c.natural_gas
            ng_8 = round(float(btu_ng), 0)
            ng_11 = round(
                float(
                    venturi_mod.carried(
                        btu_ng,
                        in_wc / venturi_mod.IN_WC_PER_PSI,
                        venturi_mod.LOW_PRESSURE_PSI,
                        "natural_gas",
                    )
                ),
                0,
            )
        burner_rows.append(
            {
                "study": "24B-burner-hardware",
                "burner_type": "venturi",
                "model": str(model),
                "price_usd": price,
                "min_psi": float(c.psi[0]),
                "max_psi": float(c.psi[-1]),
                "min_btu_hr": round(min_btu, 0),
                "max_btu_hr": round(max_btu, 0),
                "turndown_ratio": round(max_btu / max(min_btu, 1.0), 2),
                "usd_per_100k_btu": round(price / (max_btu / 100_000.0), 2),
                "ng_8inwc_btu_hr": ng_8,
                "ng_11inwc_btu_hr": ng_11,
                "blower_cfm": None,
                "blower_max_lambda": None,
            }
        )

    for model, meta in gas_data["power_burners"]["models"].items():
        max_btu = float(meta["btu_hr"])
        blower_cfm = float(meta["blower_cfm"])
        price = float(meta["price"])
        fuel_kg_s = (max_btu * BTU_HR) / prop_stoich.fuel.hhv
        stoich_cfm = (fuel_kg_s * prop_stoich.air / 1.198) * 2118.880003
        burner_rows.append(
            {
                "study": "24B-burner-hardware",
                "burner_type": "power",
                "model": str(model),
                "price_usd": price,
                "min_psi": None,
                "max_psi": None,
                "min_btu_hr": None,
                "max_btu_hr": round(max_btu, 0),
                "turndown_ratio": None,
                "usd_per_100k_btu": round(price / (max_btu / 100_000.0), 2),
                "ng_8inwc_btu_hr": None,
                "ng_11inwc_btu_hr": None,
                "blower_cfm": blower_cfm,
                "blower_max_lambda": round(blower_cfm / max(stoich_cfm, 1e-6), 2),
            }
        )
    _write_table(burner_rows, "wave24_burner_hardware_turndown")
    _plot_wave24(vent_rows, burner_rows)
    _write_design_rules()

    ok_v = sum(1 for r in vent_rows if r.get("status") == "ok")
    lines = [
        "## Wave 24 — Studio Ventilation, Canopy Hood Dilution & Burner Hardware Turndown",
        "",
        f"- **Evaluated:** {ok_v}/{len(vent_rows)} fuel-fired kiln exhaust/makeup-air budgets"
        f" (`24A`) + {len(burner_rows)} library venturi & power burners (`24B`).",
        "- **Outputs:** `wave24_ventilation_and_makeup_air.csv/.json`,"
        " `wave24_burner_hardware_turndown.csv/.json`,"
        " `plots/wave24_ventilation_and_burner_turndown.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 24A — Peak Cone-10 Studio Makeup-Air & Canopy Hood Sizing (`150 C` Duct Target)",
        "",
        "| Model | Kind | Fuel | Makeup (SCFM) | Louver (in2) | Exit (C) "
        "| Raw Ex (ACFM) | Dil Ratio | Hood 150C (ACFM) | Plume (kW) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in sorted(vent_rows, key=lambda x: float(x.get("hood_exhaust_cfm_150C") or 0.0)):
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | err | - | - | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} | {r['fuel_type']} "
            f"| {r['makeup_air_scfm']:.1f} | {r['min_louver_in2']:.0f} "
            f"| {r['stack_exit_C']:.0f} | {r['raw_exhaust_acfm']:.0f} "
            f"| {r['hood_dilution_ratio']:.1f}x | {r['hood_exhaust_cfm_150C']:,.0f} "
            f"| {r['exhaust_plume_kW']:.1f} |"
        )
    lines.extend(
        [
            "",
            "### 24B — Venturi & Forced-Air Burner Library Envelope",
            "",
            "| Model | Type | Price ($) | Propane Range (kBTU/h) | Turndown "
            "| $/100k BTU | NG @ 11in wc | Blower (CFM / max lam) |",
            "|---|---|---:|---|---:|---:|---:|---|",
        ]
    )
    for r in burner_rows:
        if r["burner_type"] == "venturi":
            pr_s = (
                f"{r['min_btu_hr'] / 1000:.1f} - {r['max_btu_hr'] / 1000:.1f} "
                f"({r['min_psi']:g}-{r['max_psi']:g} psi)"
            )
            td_s = f"{r['turndown_ratio']:.2f}x"
            ng_s = f"{r['ng_11inwc_btu_hr'] / 1000:.0f}k" if r["ng_11inwc_btu_hr"] else "-"
            bl_s = "-"
        else:
            pr_s = f"up to {r['max_btu_hr'] / 1000:.0f}"
            td_s = "-"
            ng_s = "-"
            bl_s = f"{r['blower_cfm']:.0f} CFM ({r['blower_max_lambda']:.2f}x)"
        lines.append(
            f"| `{r['model']}` | {r['burner_type']} | ${r['price_usd']:.0f} | {pr_s} "
            f"| {td_s} | ${r['usd_per_100k_btu']:.0f} | {ng_s} | {bl_s} |"
        )
    _append_summary("<!-- START:WAVE24 -->", "\n".join(lines))
    print(
        f"Wave 24 complete: {ok_v}/{len(vent_rows)} vent + {len(burner_rows)} burners -> {OUT_DIR}"
    )
    return 0


def _simulate_body_reduction(
    kiln: Any,
    *,
    lam_ox: float = 1.10,
    lam_red: float = 0.90,
    switch_c: float = 900.0,
    limit_hours: float = 36.0,
) -> dict[str, Any]:
    regs, inside_charges = _regions_and_inside(kiln)
    held = firing.charge(kiln.load)
    base_src: Any = _source_for_kiln(kiln)
    ambient = float(kiln.site.ambient.kelvin())
    target = 1558.15  # 1285 C Cone 10
    fuel_obj = base_src.products.fuel
    prod_ox = gas_mod.products(fuel_obj, lam_ox, ambient)
    prod_red = gas_mod.products(fuel_obj, lam_red, ambient)
    flame_ox = box_gas_heat.Flame(float(base_src.gross), float(base_src.fuel_rate), prod_ox)
    flame_red = box_gas_heat.Flame(float(base_src.gross), float(base_src.fuel_rate), prod_red)

    walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]
    dt = 60.0
    max_steps = round(limit_hours * 3600.0 / dt)
    before = ambient
    ware_j = stored_j = lost_j = gross_j = 0.0
    red_steps = 0
    reached = False
    end_temps: list[float] = [ambient]

    for _step in range(1, max_steps + 1):
        in_red = (before - 273.15) >= switch_c and abs(lam_red - lam_ox) > 1e-6
        src = flame_red if in_red else flame_ox
        if in_red:
            red_steps += 1
        results = [w.prepare(dt) for w in walls]
        lines = [w.heat_in_line(dt) for w in walls]
        offset = float(sum(a for a, _ in lines))
        slope = float(sum(b for _, b in lines))

        def spare(
            t: float,
            before_k: float = before,
            off: float = offset,
            slp: float = slope,
            fl: box_gas_heat.Flame = src,
        ) -> float:
            taken = held.taken(before_k, t) + sum(c.taken(before_k, t) for c in inside_charges)
            return float(fl.kept(t)) * dt - off - slp * t - taken

        low, high = ambient - 1.0, before + 10.0
        while spare(high) > 0.0 and high < 3000.0:
            high = min(3000.0, high + 2.0 * max(high - before, 5.0))
        t_val = brentq(spare, low, high, xtol=1e-10)
        assert isinstance(t_val, float)
        chamber = t_val

        outcomes = [fn(chamber) for fn in results]
        for w, res in zip(walls, outcomes, strict=True):
            w.commit(chamber, res.surface)
        ware_j += held.taken(before, chamber)
        stored_j += sum(o.stored for o in outcomes) + sum(
            c.taken(before, chamber) for c in inside_charges
        )
        lost_j += sum(o.heat_out for o in outcomes)
        gross_j += float(src.gross) * dt
        before = chamber
        end_temps.append(chamber)
        if chamber >= target - 1e-4:
            reached = True
            break

    flue_j = max(0.0, gross_j - (ware_j + stored_j + lost_j))
    gross_mj = gross_j / 1e6
    last_idx = max(0, len(end_temps) - 101)
    rate_end = (end_temps[-1] - end_temps[last_idx]) / max(
        (len(end_temps) - 1 - last_idx) / 60.0, 1e-6
    )
    co_1285 = 100.0 * float(np.interp(before, prod_red.temps, prod_red.x_co))
    h2_1285 = 100.0 * float(np.interp(before, prod_red.temps, prod_red.x_h2))
    return {
        "reached": reached,
        "time_to_target_h": round((len(end_temps) - 1) / 60.0, 2) if reached else None,
        "time_in_reduction_h": round(red_steps / 60.0, 2),
        "gross_energy_MJ": round(gross_mj, 1),
        "cost_usd": round(_cost_from_gross(kiln, gross_mj), 2),
        "ware_efficiency_pct": round(100.0 * ware_j / max(gross_j, 1e-9), 2),
        "flue_loss_pct": round(100.0 * flue_j / max(gross_j, 1e-9), 1),
        "peak_co_pct": round(co_1285, 2),
        "peak_h2_pct": round(h2_1285, 2),
        "final_rate_K_per_h": round(rate_end, 1),
    }


def _wave25_job(spec: tuple[str, float, str]) -> dict[str, Any]:
    mid, lam_red, mode_label = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "25B-body-reduction-firing",
        "model_id": mid,
        "lam_red": lam_red,
        "mode_label": mode_label,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        res = _simulate_body_reduction(kiln, lam_ox=1.10, lam_red=lam_red, switch_c=900.0)
        row.update({"kind": str(kiln.kind), "fuel_type": _fuel_type(kiln), **res})
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave25(chem_rows: list[dict[str, Any]], fire_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.0, 6.6), constrained_layout=True)

    # Left panel: 25A Five-fuel Cantera Cone-10 available heat V-curve & reducing gas
    fuel_cols = {
        "natural-gas": "#ea580c",
        "propane": "#dc2626",
        "wood-12pct": "#16a34a",
        "diesel-oil": "#2563eb",
        "bituminous-coal": "#475569",
    }
    ax1.axvspan(0.85, 0.95, color="#fef3c7", alpha=0.65, label="Body Reduction Band (0.85-0.95)")
    ax1.axvline(1.00, color="#334155", linestyle=":", linewidth=1.0)
    by_f: dict[str, list[dict[str, Any]]] = {}
    for r in chem_rows:
        by_f.setdefault(str(r["fuel_id"]), []).append(r)
    for fid, frows in by_f.items():
        frows.sort(key=lambda r: float(r["lambda"]))
        col = fuel_cols.get(fid, "#334155")
        lams = [float(r["lambda"]) for r in frows]
        avails = [float(r["avail_heat_1285C_pct"]) for r in frows]
        r90 = next((r for r in frows if abs(float(r["lambda"]) - 0.90) < 1e-4), None)
        r_tag = f" ({r90['reducing_gas_pct']:.1f}% CO+H2 @0.9)" if r90 else ""
        ax1.plot(
            lams,
            avails,
            marker="o",
            markersize=4.5,
            linewidth=2.0,
            color=col,
            label=f"{fid}{r_tag}",
        )
    ax1.set_xlabel("Combustion Air Ratio lambda (Rich Reduction < 1.0 < Lean Oxidation)")
    ax1.set_ylabel("HHV Retained in Chamber at 1285 C Cone 10 (%)")
    ax1.set_title("25A: Five-Fuel Cantera Equilibrium Available Heat & CO+H2 Yield (1285 C)")
    ax1.legend(fontsize=7.2, loc="lower center")
    ax1.grid(True, linestyle=":", alpha=0.45)

    # Right panel: 25B Body-reduction firing fuel tax (% extra above 900 C)
    models_b = [
        "example-catenary-gas-kiln",
        "pnw-hybrid-crossdraft",
        "kahler-salt",
        "olsen-50-patent",
    ]
    modes = [
        (0.95, "Light (lam=0.95)", "#38bdf8"),
        (0.90, "Medium (lam=0.90)", "#f59e0b"),
        (0.85, "Heavy (lam=0.85)", "#dc2626"),
    ]
    rmap = {
        (str(r["model_id"]), round(float(r["lam_red"]), 2)): r
        for r in fire_rows
        if r.get("status") == "ok"
    }
    xs = list(range(len(models_b)))
    bw = 0.24
    for idx_m, (lv, mlbl, col) in enumerate(modes):
        offs = (idx_m - 1) * bw
        bx = [float(i) + offs for i in xs]
        by: list[float] = []
        tags: list[str] = []
        for m in models_b:
            rec = rmap.get((m, lv))
            if rec is None:
                by.append(0.0)
                tags.append("err")
            elif not rec.get("reached"):
                val = float(rec.get("energy_vs_ox_pct") or 0.0)
                by.append(val)
                tags.append(f"+{val:.0f}%\nSTALL")
            else:
                val = float(rec.get("energy_vs_ox_pct") or 0.0)
                by.append(val)
                tags.append(f"{val:+.1f}%\n({rec['peak_co_pct']:.1f}%CO)")
        ax2.bar(bx, by, width=bw, color=col, alpha=0.9, label=mlbl)
        for xv, yv, tg in zip(bx, by, tags, strict=True):
            ax2.text(xv, max(yv, 0.0) + 1.5, tg, ha="center", va="bottom", fontsize=6.4)
    max_y2 = max(
        (float(r.get("energy_vs_ox_pct") or 0.0) for r in fire_rows if r.get("status") == "ok"),
        default=50.0,
    )
    ax2.axhline(0.0, color="#334155", linewidth=0.8)
    ax2.set_xticks(xs)
    ax2.set_xticklabels(
        [m.replace("example-", "ex-") for m in models_b], rotation=16, ha="right", fontsize=7.8
    )
    ax2.set_ylim(-2.5, max_y2 * 1.24)
    ax2.set_ylabel("Extra Fuel Consumed vs Pure Oxidation lam=1.10 (%)")
    ax2.set_title("25B: Two-Stage Body-Reduction Penalty (Ox < 900 C -> Red 900-1285 C)")
    ax2.legend(fontsize=7.6, loc="upper left")
    ax2.grid(axis="y", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave25_reduction_chemistry_and_firing_tax.png", dpi=160)
    plt.close(fig)


def run_wave25() -> int:
    t_eval = 1558.15  # 1285 C
    t_amb = 294.261  # 70 F
    fuels: tuple[tuple[str, gas_mod.Fuel], ...] = (
        ("natural-gas", gas_mod.natural_gas()),
        ("propane", gas_mod.propane()),
        ("wood-12pct", gas_mod.wood(0.12, 18.5e6)),
        ("diesel-oil", gas_mod.reference_fuel(gas_mod.OIL_REFERENCE_BAND, "mid")),
        ("bituminous-coal", gas_mod.reference_fuel(gas_mod.COAL_REFERENCE_BAND, "mid")),
    )
    lambdas = (0.75, 0.80, 0.85, 0.90, 0.95, 0.98, 1.00, 1.05, 1.10, 1.20)
    chem_rows: list[dict[str, Any]] = []
    for fid, fobj in fuels:
        stoich_prod = gas_mod.products(fobj, 1.0, t_amb)
        ref_hv = float(fobj.hhv) if fobj.hhv > 0.0 else float(stoich_prod.net_heat)
        stoich_avail = 1.0
        tmp: list[dict[str, Any]] = []
        for lam in lambdas:
            prod = gas_mod.products(fobj, lam, t_amb)
            x_co = float(np.interp(t_eval, prod.temps, prod.x_co))
            x_h2 = float(np.interp(t_eval, prod.temps, prod.x_h2))
            x_o2 = float(np.interp(t_eval, prod.temps, prod.x_o2))
            x_co2 = float(np.interp(t_eval, prod.temps, prod.x_co2))
            x_h2o = float(np.interp(t_eval, prod.temps, prod.x_h2o))
            avail_pct = 100.0 * float(prod.released(t_eval)) / ref_hv

            def _rel(t: float, p: gas_mod.Products = prod) -> float:
                return float(p.released(t))

            t_ad_val = brentq(_rel, t_amb, 2999.0, xtol=0.05)
            assert isinstance(t_ad_val, float)
            rec = {
                "study": "25A-five-fuel-reduction",
                "fuel_id": fid,
                "lambda": lam,
                "t_adiabatic_C": round(t_ad_val - 273.15, 1),
                "avail_heat_1285C_pct": round(avail_pct, 2),
                "co_pct": round(100.0 * x_co, 2),
                "h2_pct": round(100.0 * x_h2, 2),
                "reducing_gas_pct": round(100.0 * (x_co + x_h2), 2),
                "o2_pct": round(100.0 * x_o2, 2),
                "co2_pct": round(100.0 * x_co2, 2),
                "h2o_pct": round(100.0 * x_h2o, 2),
                "co_to_co2_ratio": round(x_co / max(x_co2, 1e-9), 3),
            }
            if abs(lam - 1.00) < 1e-4:
                stoich_avail = avail_pct
            tmp.append(rec)
        for rec in tmp:
            rec["avail_vs_stoich_pct"] = round(
                100.0 * (float(rec["avail_heat_1285C_pct"]) / max(stoich_avail, 1e-6) - 1.0), 2
            )
            chem_rows.append(rec)
    _write_table(chem_rows, "wave25_five_fuel_reduction")

    # 25B: Two-stage oxidation (<900 C) -> body-reduction (900..1285 C) transient runs
    specs_25b = [
        (mid, lam_r, lbl)
        for mid in (
            "kahler-salt",
            "pnw-hybrid-crossdraft",
            "example-catenary-gas-kiln",
            "olsen-50-patent",
        )
        for lam_r, lbl in (
            (1.10, "Pure Ox (lam=1.10)"),
            (0.95, "Light Red (lam=0.95)"),
            (0.90, "Medium Red (lam=0.90)"),
            (0.85, "Heavy Red (lam=0.85)"),
        )
    ]
    workers = max(1, min(len(specs_25b), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        fire_rows = list(pool.map(_wave25_job, specs_25b))

    ox_map = {
        str(r["model_id"]): r
        for r in fire_rows
        if r.get("status") == "ok" and abs(float(r["lam_red"]) - 1.10) < 1e-4
    }
    for r in fire_rows:
        if r.get("status") != "ok":
            continue
        ox_r = ox_map.get(str(r["model_id"]))
        if ox_r:
            pct = 100.0 * (float(r["gross_energy_MJ"]) / float(ox_r["gross_energy_MJ"]) - 1.0)
            r["energy_vs_ox_pct"] = round(pct, 2)
            r["extra_cost_usd"] = round(float(r["cost_usd"]) - float(ox_r["cost_usd"]), 2)
        else:
            r["energy_vs_ox_pct"] = None
            r["extra_cost_usd"] = None
    _write_table(fire_rows, "wave25_body_reduction_firing")
    _plot_wave25(chem_rows, fire_rows)
    _write_design_rules()

    ok_f = sum(1 for r in fire_rows if r.get("status") == "ok")
    lines = [
        "## Wave 25 — Five-Fuel Cantera Reduction Chemistry & Body-Reduction Firing Penalty",
        "",
        f"- **Evaluated:** {len(chem_rows)} Cantera GRI-Mech 3.0 equilibrium states (5 fuels x"
        f" 10 air ratios) + {ok_f}/{len(fire_rows)} two-stage body-reduction firings"
        " (`900 C` switch).",
        "- **Outputs:** `wave25_five_fuel_reduction.csv/.json`,"
        " `wave25_body_reduction_firing.csv/.json`,"
        " `plots/wave25_reduction_chemistry_and_firing_tax.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 25A — Equilibrium Reducing Species & Available Heat (`1285 C`, `lam=0.85..1.10`)",
        "",
        "| Fuel | lambda | T_adiab (C) | Avail Heat (%) | vs Stoich | CO (%) | H2 (%) "
        "| CO+H2 (%) | CO/CO2 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in chem_rows:
        if round(float(r["lambda"]), 2) in (0.85, 0.90, 0.95, 1.00, 1.10):
            lines.append(
                f"| `{r['fuel_id']}` | {r['lambda']:.2f} | {r['t_adiabatic_C']:.0f} "
                f"| {r['avail_heat_1285C_pct']:.1f}% | {r['avail_vs_stoich_pct']:+.1f}% "
                f"| {r['co_pct']:.2f}% | {r['h2_pct']:.2f}% | {r['reducing_gas_pct']:.2f}% "
                f"| {r['co_to_co2_ratio']:.3f} |"
            )
    lines.extend(
        [
            "",
            "### 25B — Two-Stage Oxidation (`< 900 C`) -> Body Reduction (`900..1285 C`) Tax",
            "",
            "| Model | Mode | Reached | Climb (h) | In Red (h) | Gross (MJ) "
            "| vs Ox (%) | Extra ($) | CO (%) | H2 (%) |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in fire_rows:
        if r.get("status") != "ok":
            lines.append(
                f"| `{r['model_id']}` | {r['mode_label']} | err | - | - | - | - | - | - | - |"
            )
            continue
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "never"
        lines.append(
            f"| `{r['model_id']}` | {r['mode_label']} | {r['reached']} | {t_h} "
            f"| {r['time_in_reduction_h']:.2f} | {r['gross_energy_MJ']:.0f} "
            f"| {r['energy_vs_ox_pct']:+.1f}% | ${r['extra_cost_usd']:+.2f} "
            f"| {r['peak_co_pct']:.2f}% | {r['peak_h2_pct']:.2f}% |"
        )
    _append_summary("<!-- START:WAVE25 -->", "\n".join(lines))
    print(f"Wave 25 complete: {len(chem_rows)} chem + {ok_f}/{len(fire_rows)} firings -> {OUT_DIR}")
    return 0


def _fit_power_law(
    law_id: str, label: str, x_vals: Sequence[float], y_vals: Sequence[float]
) -> dict[str, Any]:
    xs = np.array(x_vals, dtype=float)
    ys = np.array(y_vals, dtype=float)
    mask = (xs > 0.0) & (ys > 0.0)
    lx, ly = np.log10(xs[mask]), np.log10(ys[mask])
    slope, intercept = np.polyfit(lx, ly, 1)
    pred = slope * lx + intercept
    ss_res = float(np.sum((ly - pred) ** 2))
    ss_tot = float(np.sum((ly - np.mean(ly)) ** 2))
    r2 = 1.0 - ss_res / max(ss_tot, 1e-12)
    return {
        "study": "26A-nondim-scaling-laws",
        "law_id": law_id,
        "label": label,
        "n_models": int(np.sum(mask)),
        "coeff_A": round(float(10.0**intercept), 4),
        "exponent": round(float(slope), 4),
        "r2": round(r2, 4),
    }


def _plot_wave26(master_rows: list[dict[str, Any]], law_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.0, 6.7), constrained_layout=True)

    # Left panel: 26A Surface-to-Volume Ratio (A/V) vs Steady Loss Intensity (W/ft3)
    ifb_kinds = {"round-electric", "box-electric", "updraft-car", "updraft-box", "catenary"}
    for is_ifb, lbl, col, mk in (
        (True, "IFB / Insulated Fiber Models", "#2563eb", "o"),
        (False, "Dense Brick / Wood / Earth Models", "#dc2626", "s"),
    ):
        sub = [
            r
            for r in master_rows
            if (
                (str(r["kind"]) in ifb_kinds or str(r["model_id"]) == "pnw-hybrid-crossdraft")
                == is_ifb
            )
        ]
        xs = [float(r["a_over_v_m_inv"]) for r in sub]
        ys = [float(r["specific_loss_W_ft3"]) for r in sub]
        ax1.scatter(xs, ys, color=col, marker=mk, s=64, alpha=0.88, edgecolors="#0f172a", label=lbl)
        if len(xs) >= 3:
            lx = np.linspace(min(xs) * 0.9, max(xs) * 1.1, 40)
            law_key = "loss_vs_a_over_v_ifb" if is_ifb else "loss_vs_a_over_v_dense"
            law = next((lw for lw in law_rows if lw["law_id"] == law_key), None)
            if law:
                ly = float(law["coeff_A"]) * (lx ** float(law["exponent"]))
                ax1.plot(
                    lx,
                    ly,
                    linestyle="--",
                    color=col,
                    linewidth=1.5,
                    label=f"Fit: W/ft3 ~ (A/V)^{law['exponent']:.2f} (R2={law['r2']:.2f})",
                )
    ann_26a = {
        "skutt-km-1227-3": (7, 5),
        "example-electric-front-loader": (7, -11),
        "electric-car-45": (7, -10),
        "kaneko-car": (7, -10),
        "olsen-50-patent": (7, 4),
        "pnw-hybrid-crossdraft": (-58, -14),
        "bowen-mountain": (-44, 8),
        "olsen-fast-fire": (-74, 8),
        "bidai": (7, -10),
        "fujiwara-bizen": (7, -4),
    }
    for r in master_rows:
        mid = str(r["model_id"])
        if mid in ann_26a:
            ax1.annotate(
                mid.replace("example-", "ex-"),
                (float(r["a_over_v_m_inv"]), float(r["specific_loss_W_ft3"])),
                fontsize=6.7,
                xytext=ann_26a[mid],
                textcoords="offset points",
            )
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlabel("Chamber Surface-to-Volume Ratio A/V (1/m, log scale)")
    ax1.set_ylabel("Steady Cone-10 Shell Loss Intensity (W / cu ft, log scale)")
    ax1.set_title("26A: Geometric Surface-to-Volume Scaling Law Across All 27 Kilns")
    ax1.legend(fontsize=7.2, loc="upper left")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    # Right panel: 26B Master Studio Cost vs Ware Efficiency Frontier
    fuel_cols = {
        "electric": "#2563eb",
        "natural-gas": "#ea580c",
        "propane": "#dc2626",
        "wood": "#16a34a",
    }
    for r in master_rows:
        if r.get("cost_per_kg_ware_usd") is None:
            continue
        ft = str(r["fuel_type"])
        col = fuel_cols.get(ft, "#334155")
        sz = max(35.0, min(420.0, float(r["chamber_vol_ft3"]) * 0.9))
        eff = float(r["ware_efficiency_pct"] or 0.0)
        c_kg = float(r["cost_per_kg_ware_usd"])
        ax2.scatter(eff, c_kg, s=sz, color=col, alpha=0.82, edgecolors="#0f172a", linewidths=0.7)

    ann_26b = {
        "skutt-km-1227-3": (-66, 12),
        "electric-car-45": (-68, -14),
        "kaneko-car": (-52, 10),
        "olsen-50-patent": (7, 8),
        "olsen-kit-100": (-56, -15),
        "pnw-hybrid-crossdraft": (8, -4),
        "kahler-salt": (8, 5),
        "fast-fire-anderson": (8, -6),
        "olsen-fast-fire": (8, 5),
        "meaders-groundhog": (8, 4),
        "bidai": (8, 5),
        "bowen-mountain": (8, 4),
    }
    for r in master_rows:
        mid = str(r["model_id"])
        if mid in ann_26b and r.get("cost_per_kg_ware_usd") is not None:
            off = ann_26b[mid]
            ax2.annotate(
                mid.replace("example-", "ex-"),
                (float(r["ware_efficiency_pct"]), float(r["cost_per_kg_ware_usd"])),
                fontsize=6.8,
                xytext=off,
                textcoords="offset points",
            )
    handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=c, markersize=7.5, label=f)
        for f, c in fuel_cols.items()
    ]
    ax2.set_yscale("log")
    ax2.set_xlabel("Ware + Shelf Thermal Efficiency (% Gross Energy)")
    ax2.set_ylabel("Firing Energy Cost per kg Ware (USD / kg, log scale)")
    ax2.set_title("26B: All-27 Master Studio Frontier (Bubble Size = Chamber cu ft)")
    ax2.legend(handles=handles, fontsize=7.6, loc="upper right")
    ax2.grid(True, which="both", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave26_scaling_laws_and_scorecard.png", dpi=160)
    plt.close(fig)


def run_wave26() -> int:
    w1 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave1_catalog_baseline.json").read_text("utf-8"))
        if r.get("status") == "ok"
    }
    w8 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave8_economics_scorecard.json").read_text("utf-8"))
    }
    w16 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave16_studio_carbon_annual.json").read_text("utf-8"))
    }
    w22 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave22_structural_mass_footprint.json").read_text("utf-8"))
        if r.get("status") == "ok"
    }
    w24 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave24_ventilation_and_makeup_air.json").read_text("utf-8"))
        if r.get("status") == "ok"
    }

    master_rows: list[dict[str, Any]] = []
    for p in sorted(RESOLVED_DIR.glob("*.yaml")):
        mid = p.stem
        kiln: Any = build.load(p)
        regs, _ = _regions_and_inside(kiln)
        hot_area_m2 = sum(float(r.area(0.0)) for r in regs)
        r1, r8, r16, r22, r24 = w1[mid], w8[mid], w16[mid], w22[mid], w24.get(mid)
        vol_m3 = float(r1["chamber_vol_m3"])
        a_over_v = hot_area_m2 / max(vol_m3, 1e-6)
        ware_mj = float(r1["ware_load_MJ"] or 0.0)
        stor_mj = float(r1["shell_stored_MJ"] or 0.0)
        lost_mj = float(r1["shell_lost_MJ"] or 0.0)
        therm_util = 100.0 * ware_mj / max(ware_mj + stor_mj + lost_mj, 1e-6)
        master_rows.append(
            {
                "model_id": mid,
                "kind": r1["kind"],
                "fuel_type": r8["fuel_type"],
                "rating_cone": r1["rating_cone"],
                "chamber_vol_ft3": r1["chamber_vol_ft3"],
                "ware_kg": r1["ware_kg"],
                "shell_hot_area_m2": round(hot_area_m2, 2),
                "a_over_v_m_inv": round(a_over_v, 3),
                "steady_loss_W": r1["steady_loss_W"],
                "specific_loss_W_ft3": r1["specific_loss_W_ft3"],
                "time_to_target_h": r1["time_to_target_h"],
                "gross_energy_MJ": r1["gross_energy_MJ"],
                "ware_efficiency_pct": r1["ware_efficiency_pct"],
                "thermal_utilization_pct": round(therm_util, 1),
                "storage_to_ware_ratio": round(stor_mj / max(ware_mj, 1e-6), 2),
                "specific_energy_MJ_kg_ware": r1["specific_energy_MJ_kg_ware"],
                "cost_per_firing_usd": r8["cost_per_firing_usd"],
                "cost_per_kg_ware_usd": r8["cost_per_kg_ware_usd"],
                "fossil_co2_kg_per_kg_ware": r16["fossil_co2_kg_per_kg_ware"],
                "biogenic_co2_kg_per_kg_ware": r16["biogenic_co2_kg_per_kg_ware"],
                "loaded_total_mass_kg": r22["loaded_total_mass_kg"],
                "footprint_m2": r22["footprint_m2"],
                "floor_load_psf": r22["floor_load_psf"],
                "slab_class": r22["slab_class"],
                "ware_per_footprint_kg_m2": r22["ware_per_footprint_kg_m2"],
                "kiln_to_ware_mass_ratio": r22["kiln_to_ware_mass_ratio"],
                "hood_exhaust_cfm_150C": r24["hood_exhaust_cfm_150C"] if r24 else 0.0,
            }
        )
    master_rows.sort(key=lambda r: float(r["cost_per_kg_ware_usd"] or 999.0))
    _write_table(master_rows, "wave26_master_scorecard")

    ifb_kinds = {"round-electric", "box-electric", "updraft-car", "updraft-box", "catenary"}
    ifb_sub = [
        r
        for r in master_rows
        if str(r["kind"]) in ifb_kinds or str(r["model_id"]) == "pnw-hybrid-crossdraft"
    ]
    dense_sub = [r for r in master_rows if r not in ifb_sub]
    law_rows = [
        _fit_power_law(
            "loss_vs_a_over_v_ifb",
            "IFB/Electric W/ft3 vs Surface-to-Volume A/V (1/m)",
            [float(r["a_over_v_m_inv"]) for r in ifb_sub],
            [float(r["specific_loss_W_ft3"]) for r in ifb_sub],
        ),
        _fit_power_law(
            "loss_vs_a_over_v_dense",
            "Dense Brick/Wood W/ft3 vs Surface-to-Volume A/V (1/m)",
            [float(r["a_over_v_m_inv"]) for r in dense_sub],
            [float(r["specific_loss_W_ft3"]) for r in dense_sub],
        ),
        _fit_power_law(
            "energy_vs_mass_ratio",
            "All 27 MJ/kg ware vs Kiln-to-Ware Mass Ratio",
            [float(r["kiln_to_ware_mass_ratio"]) for r in master_rows],
            [float(r["specific_energy_MJ_kg_ware"]) for r in master_rows],
        ),
        _fit_power_law(
            "ware_eff_vs_vol_ifb",
            "IFB/Electric Ware Efficiency (%) vs Volume (ft3)",
            [float(r["chamber_vol_ft3"]) for r in ifb_sub],
            [float(r["ware_efficiency_pct"]) for r in ifb_sub],
        ),
        _fit_power_law(
            "loaded_mass_vs_vol_all",
            "All 27 Loaded Mass (kg) vs Volume (ft3)",
            [float(r["chamber_vol_ft3"]) for r in master_rows],
            [float(r["loaded_total_mass_kg"]) for r in master_rows],
        ),
    ]
    _write_table(law_rows, "wave26_scaling_laws")
    _plot_wave26(master_rows, law_rows)
    _write_design_rules()

    # Build standalone out/performance_studies/MASTER_SCORECARD.md
    personas: list[tuple[str, list[dict[str, Any]]]] = [
        (
            "1. Home Garage Electric Studio (`fuel=electric`, `<= 150 psf` slab)",
            sorted(
                [
                    r
                    for r in master_rows
                    if r["fuel_type"] == "electric" and float(r["floor_load_psf"]) <= 150.0
                ],
                key=lambda r: float(r["cost_per_kg_ware_usd"]),
            )[:3],
        ),
        (
            "2. Lowest-Cost Production Gas Studio (`NG/Propane`, reaches Cone 10)",
            sorted(
                [
                    r
                    for r in master_rows
                    if r["fuel_type"] in ("natural-gas", "propane")
                    and r["time_to_target_h"] is not None
                ],
                key=lambda r: float(r["cost_per_kg_ware_usd"]),
            )[:3],
        ),
        (
            "3. Fast-Turnaround Craft Wood Studio (`fuel=wood`, climb <= 5 h)",
            sorted(
                [
                    r
                    for r in master_rows
                    if r["fuel_type"] == "wood"
                    and r["time_to_target_h"] is not None
                    and float(r["time_to_target_h"]) <= 5.0
                ],
                key=lambda r: float(r["cost_per_kg_ware_usd"]),
            )[:3],
        ),
        (
            "4. Residential-Slab Fuel Kiln (`<= 150 psf`, reaches Cone 10)",
            sorted(
                [
                    r
                    for r in master_rows
                    if r["fuel_type"] != "electric"
                    and float(r["floor_load_psf"]) <= 150.0
                    and r["time_to_target_h"] is not None
                ],
                key=lambda r: float(r["cost_per_kg_ware_usd"]),
            )[:3],
        ),
        (
            "5. Traditional Heavy Wood / Climbing Studio (`groundhog`, `climbing`, `bizen`)",
            sorted(
                [
                    r
                    for r in master_rows
                    if r["kind"] in ("groundhog", "climbing", "bizen")
                    and r["time_to_target_h"] is not None
                ],
                key=lambda r: float(r["cost_per_kg_ware_usd"]),
            )[:3],
        ),
    ]
    sc_lines = [
        "# KilnDesigner Master 27-Kiln Engineering Scorecard & Persona Guide",
        "",
        "Synthesized strictly from real solvers across Waves 1, 8, 16, 22, 24, and 26.",
        "",
        "## Top-3 Studio Recommendations by Buyer Persona",
        "",
    ]
    for p_title, winners in personas:
        sc_lines.append(f"### {p_title}")
        sc_lines.append("")
        sc_lines.append(
            "| Rank | Model | Kind | Fuel | Vol (ft3) | Climb (h) | $/kg | Ware Eff"
            " | Slab (psf) | Hood (CFM) |"
        )
        sc_lines.append("|---:|---|---|---|---:|---:|---:|---:|---:|---:|")
        for idx, r in enumerate(winners, 1):
            t_s = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "never"
            sc_lines.append(
                f"| {idx} | `{r['model_id']}` | {r['kind']} | {r['fuel_type']} "
                f"| {r['chamber_vol_ft3']:.1f} | {t_s} | ${r['cost_per_kg_ware_usd']:.3f} "
                f"| {r['ware_efficiency_pct']:.1f}% | {r['floor_load_psf']:.0f} "
                f"| {r['hood_exhaust_cfm_150C']:,.0f} |"
            )
        sc_lines.append("")

    sc_lines.extend(
        [
            "## Complete 27-Kiln Master Comparison Matrix",
            "",
            "| Model | Kind | Fuel | Vol (ft3) | Climb (h) | $/kg | Ware Eff | CO2 (kg/kg) "
            "| Mass (kg) | Slab (psf) | Hood (CFM) | A/V (1/m) |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in master_rows:
        t_s = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "never"
        sc_lines.append(
            f"| `{r['model_id']}` | {r['kind']} | {r['fuel_type']} "
            f"| {r['chamber_vol_ft3']:.1f} | {t_s} | ${r['cost_per_kg_ware_usd']:.3f} "
            f"| {r['ware_efficiency_pct']:.1f}% | {r['fossil_co2_kg_per_kg_ware']:.3f} "
            f"| {r['loaded_total_mass_kg']:,.0f} | {r['floor_load_psf']:.0f} "
            f"| {r['hood_exhaust_cfm_150C']:,.0f} | {r['a_over_v_m_inv']:.2f} |"
        )
    (OUT_DIR / "MASTER_SCORECARD.md").write_text("\n".join(sc_lines) + "\n", encoding="utf-8")

    sum_lines = [
        "## Wave 26 — Catalog-Wide Scaling Laws & Master Studio Selection Scorecard",
        "",
        f"- **Evaluated:** {len(master_rows)} models joined across thermal, economic, carbon,"
        f" B-Rep mass, and ventilation solvers; fitted {len(law_rows)} OLS log-log power laws.",
        "- **Outputs:** `wave26_scaling_laws.csv/.json`, `wave26_master_scorecard.csv/.json`,"
        " `MASTER_SCORECARD.md`, `plots/wave26_scaling_laws_and_scorecard.png`,"
        " and `DESIGN_RULES.md`.",
        "",
        "### 26A — Fitted Non-Dimensional Power Laws (`y = A * x^b`)",
        "",
        "| Law | Relationship | Models | Coefficient A | Exponent b | R2 |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for lw in law_rows:
        sum_lines.append(
            f"| `{lw['law_id']}` | {lw['label']} | {lw['n_models']} "
            f"| {lw['coeff_A']:.3f} | {lw['exponent']:.3f} | {lw['r2']:.3f} |"
        )
    _append_summary("<!-- START:WAVE26 -->", "\n".join(sum_lines))
    print(f"Wave 26 complete: {len(master_rows)} scorecard + {len(law_rows)} laws -> {OUT_DIR}")
    return 0


def _stack_for_kiln(kiln: Any) -> chimney.Stack | None:
    k = str(kiln.kind)
    if k == "box-gas":
        return gas_path.stack(kiln)
    if k == "crossdraft":
        return crossdraft_heat.stack(kiln)
    if k == "catenary":
        return catenary_heat.stack(kiln)
    if k == "groundhog":
        return groundhog_heat.stack(kiln)
    if k == "fast-fire":
        return fast_fire_heat.stack(kiln)
    if k == "climbing":
        return climbing_heat.stack(kiln)
    if k == "bizen":
        return bizen_heat.stack(kiln)
    return None


def _plot_wave27(audit_rows: list[dict[str, Any]], cond_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.0, 6.8), constrained_layout=True)

    # Left panel: 27A Cone-10 chimney exterior surface temperature & heat loss
    ok_a = sorted(
        [r for r in audit_rows if r.get("status") == "ok"],
        key=lambda r: float(r["bottom_exterior_skin_C"]),
    )
    ys = list(range(len(ok_a)))
    bots = [float(r["bottom_exterior_skin_C"]) for r in ok_a]
    tops = [float(r["top_exterior_skin_C"]) for r in ok_a]
    bh = 0.38
    ax1.barh(
        [y + bh / 2 for y in ys],
        bots,
        height=bh,
        color="#ea580c",
        alpha=0.92,
        label="Bottom Piece Exterior Skin (C)",
    )
    ax1.barh(
        [y - bh / 2 for y in ys],
        tops,
        height=bh,
        color="#38bdf8",
        alpha=0.9,
        label="Top Piece Exterior Skin (C)",
    )
    ax1.axvline(60.0, color="#16a34a", linestyle="--", linewidth=1.0, label="60 C Touch Safe")
    ax1.axvline(
        150.0, color="#dc2626", linestyle="--", linewidth=1.1, label="150 C Pyrolysis Clearance"
    )
    ax1.set_yticks(ys)
    ax1.set_yticklabels([f"{r['model_id']} ({r['stack_material']})" for r in ok_a], fontsize=7.2)
    max_t = max(bots + tops, default=300.0)
    ax1.set_xlim(0.0, max_t * 1.24)
    for idx, r in enumerate(ok_a):
        ax1.text(
            bots[idx] + max_t * 0.015,
            idx + bh / 2,
            f"{bots[idx]:.0f}C ({r['stack_heat_loss_kW']:.1f}kW)",
            va="center",
            fontsize=6.5,
        )
    ax1.set_xlabel("Steady Cone-10 Chimney Outside Masonry Temp (C)")
    ax1.set_title("27A: Chimney Exterior Burn Hazard & Heat Loss Across 14 Stacks")
    ax1.legend(fontsize=7.2, loc="lower right")
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    # Right panel: 27B 10-min water-smoking flue dew-point margin at 150 C vs 250 C
    order_mids = [str(r["model_id"]) for r in ok_a]
    ym = list(range(len(order_mids)))
    rmap_b = {
        (str(r["model_id"]), round(float(r["chamber_C"]))): r
        for r in cond_rows
        if r.get("status") == "ok"
    }
    v150 = [
        float(rmap_b[(m, 150)]["top_face_dew_margin_C"]) if (m, 150) in rmap_b else 0.0
        for m in order_mids
    ]
    v250 = [
        float(rmap_b[(m, 250)]["top_face_dew_margin_C"]) if (m, 250) in rmap_b else 0.0
        for m in order_mids
    ]
    c150 = ["#dc2626" if v < 0.0 else "#2563eb" for v in v150]
    ax2.barh(
        [y + bh / 2 for y in ym],
        v150,
        height=bh,
        color=c150,
        alpha=0.88,
        label="150 C Water-Smoke (Red = Condensing)",
    )
    ax2.barh(
        [y - bh / 2 for y in ym],
        v250,
        height=bh,
        color="#16a34a",
        alpha=0.88,
        label="250 C Early Firing Margin",
    )
    ax2.axvline(0.0, color="#991b1b", linestyle="-", linewidth=1.3, label="0 C Dew Point Limit")
    ax2.set_yticks(ym)
    ax2.set_yticklabels(order_mids, fontsize=7.4)
    min_m = min(v150 + v250, default=-30.0)
    max_m = max(v150 + v250, default=120.0)
    ax2.set_xlim(min(-40.0, min_m * 1.2), max(100.0, max_m * 1.18))
    ax2.set_xlabel("Top Chimney Inside Face Temp Minus Water Dew Point (C)")
    ax2.set_title("27B: 10-Min Cold Chimney Water-Smoking Condensation Audit")
    ax2.legend(fontsize=7.3, loc="lower right")
    ax2.grid(axis="x", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave27_chimney_skin_and_condensation.png", dpi=160)
    plt.close(fig)


def run_wave27() -> int:
    audit_rows: list[dict[str, Any]] = []
    cond_rows: list[dict[str, Any]] = []
    for p in sorted(RESOLVED_DIR.glob("*.yaml")):
        mid = p.stem
        kiln: Any = build.load(p)
        up = _stack_for_kiln(kiln)
        if up is None:
            continue
        k_kind = str(kiln.kind)
        ft = _fuel_type(kiln)
        rating_k = float(kiln.rating.temperature.kelvin())
        ambient_k = float(kiln.site.ambient.kelvin())
        pressure_pa = float(kiln.site.pressure()) if hasattr(kiln.site, "pressure") else 101325.0

        # 27A: Peak Cone-10 steady chimney profile & exterior brick skin
        row_a: dict[str, Any] = {
            "study": "27A-cone10-chimney-profile",
            "model_id": mid,
            "kind": k_kind,
            "fuel_type": ft,
            "stack_material": up.material.id,
            "stack_height_m": round(float(up.height), 2),
            "stack_wall_in": round(float(up.thickness) / 0.0254, 2),
            "status": "ok",
            "error": None,
        }
        gp_peak: Any = None
        prod_peak: gas_mod.Products | None = None
        try:
            gp_peak = GAS_PATH_FN[k_kind](kiln, rating_k)
            prod_peak = _products_for_kiln(kiln, float(gp_peak.air_ratio), ambient_k)
            m_gas_pk = float(gp_peak.air + gp_peak.fuel)
            rise = chimney.Settled(up, ambient_k).rise(prod_peak, m_gas_pk, rating_k)

            w_bot = up.wall(0, ambient_k)
            w_top = up.wall(up.pieces - 1, ambient_k)
            s_bot = solve_wall(
                w_bot.slabs, float(rise.faces[0]), ambient_k, w_bot.surface, area=w_bot.area
            )
            s_top = solve_wall(
                w_top.slabs, float(rise.faces[-1]), ambient_k, w_top.surface, area=w_top.area
            )

            x_h2o_pk = float(np.interp(float(rise.leaving), prod_peak.temps, prod_peak.x_h2o))
            dp_pk = _water_dew_point_c(x_h2o_pk, pressure_pa)
            bot_ext_c = float(s_bot.surface) - 273.15
            row_a.update(
                {
                    "entering_C": round(float(rise.entering) - 273.15, 1),
                    "top_gas_C": round(float(rise.leaving) - 273.15, 1),
                    "axial_drop_C": round(float(rise.entering - rise.leaving), 1),
                    "bottom_inside_face_C": round(float(rise.faces[0]) - 273.15, 1),
                    "top_inside_face_C": round(float(rise.faces[-1]) - 273.15, 1),
                    "bottom_exterior_skin_C": round(bot_ext_c, 1),
                    "top_exterior_skin_C": round(float(s_top.surface) - 273.15, 1),
                    "stack_heat_loss_kW": round(float(rise.given) / 1000.0, 2),
                    "flue_h2o_pct": round(100.0 * x_h2o_pk, 2),
                    "dew_point_C": round(dp_pk, 1),
                    "combustible_clearance_hazard": bot_ext_c >= 150.0,
                }
            )
        except Exception as exc:
            row_a["status"] = "error"
            row_a["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
        audit_rows.append(row_a)

        # 27B: 10-min water-smoking cold-chimney dew-point check @ 150 C and 250 C
        for t_cham_c in (150.0, 250.0):
            row_b: dict[str, Any] = {
                "study": "27B-watersmoking-condensation",
                "model_id": mid,
                "kind": k_kind,
                "stack_material": up.material.id,
                "chamber_C": t_cham_c,
                "status": "ok",
                "error": None,
            }
            try:
                t_cham_k = t_cham_c + 273.15
                if ft == "wood":
                    gp_low = GAS_PATH_FN[k_kind](kiln, t_cham_k)
                    m_gas = float(gp_low.air + gp_low.fuel)
                    prod_low = _products_for_kiln(kiln, float(gp_low.air_ratio), ambient_k)
                else:
                    assert gp_peak is not None
                    assert prod_peak is not None
                    m_gas = 0.25 * float(gp_peak.air + gp_peak.fuel)
                    prod_low = prod_peak

                x_h2o = float(np.interp(423.15, prod_low.temps, prod_low.x_h2o))
                dp_c = _water_dew_point_c(x_h2o, pressure_pa)
                warm = chimney.Warming(up, ambient_k)
                r10: Any = None
                for _m in range(10):
                    warm.prepare(60.0)
                    r10 = warm.rise(prod_low, m_gas, t_cham_k)
                    warm.commit(r10)
                assert r10 is not None
                top_f_c = float(r10.faces[-1]) - 273.15
                bot_f_c = float(r10.faces[0]) - 273.15
                top_g_c = float(r10.leaving) - 273.15
                row_b.update(
                    {
                        "gas_flow_g_s": round(m_gas * 1000.0, 1),
                        "flue_h2o_pct": round(100.0 * x_h2o, 2),
                        "dew_point_C": round(dp_c, 1),
                        "top_gas_10m_C": round(top_g_c, 1),
                        "top_face_10m_C": round(top_f_c, 1),
                        "bot_face_10m_C": round(bot_f_c, 1),
                        "top_face_dew_margin_C": round(top_f_c - dp_c, 1),
                        "condensing_risk": top_f_c < dp_c,
                    }
                )
            except Exception as exc:
                row_b["status"] = "error"
                row_b["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
            cond_rows.append(row_b)

    _write_table(audit_rows, "wave27_chimney_thermal_audit")
    _write_table(cond_rows, "wave27_chimney_condensation")
    _plot_wave27(audit_rows, cond_rows)
    _write_design_rules()

    ok_a = sum(1 for r in audit_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in cond_rows if r.get("status") == "ok")
    lines = [
        "## Wave 27 — Chimney Axial Cooling, Exterior Burn Hazard & Water-Smoking Condensation",
        "",
        f"- **Evaluated:** {ok_a}/{len(audit_rows)} Cone-10 chimney thermal profiles (`27A`) +"
        f" {ok_b}/{len(cond_rows)} 10-min water-smoking flue dew-point audits (`27B`).",
        "- **Outputs:** `wave27_chimney_thermal_audit.csv/.json`,"
        " `wave27_chimney_condensation.csv/.json`,"
        " `plots/wave27_chimney_skin_and_condensation.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 27A — Peak Cone-10 Chimney Wall Profile & Exterior Masonry Skin",
        "",
        "| Model | Stack Brick | H (m) | Axial Drop (C) | Top Gas (C) | Bot Skin (C) "
        "| Top Skin (C) | Stack Loss (kW) | Hazard (>=150C) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in sorted(audit_rows, key=lambda x: float(x.get("bottom_exterior_skin_C") or 0.0)):
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | err | - | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{r['model_id']}` | `{r['stack_material']}` | {r['stack_height_m']:.2f} "
            f"| {r['axial_drop_C']:.1f} | {r['top_gas_C']:.0f} "
            f"| {r['bottom_exterior_skin_C']:.1f} | {r['top_exterior_skin_C']:.1f} "
            f"| {r['stack_heat_loss_kW']:.2f} | {r['combustible_clearance_hazard']} |"
        )
    lines.extend(
        [
            "",
            "### 27B — 10-Min Cold Chimney Water-Smoking (`150 C` & `250 C` Chamber)",
            "",
            "| Model | Stack Brick | Dew Pt (C) | 150C Top Face (C) | 150C Margin (C) "
            "| 150C Condense? | 250C Top Face (C) | 250C Margin (C) |",
            "|---|---|---:|---:|---:|---|---:|---:|",
        ]
    )
    by_b = {
        (str(r["model_id"]), round(float(r["chamber_C"]))): r
        for r in cond_rows
        if r.get("status") == "ok"
    }
    for r in audit_rows:
        mid_b = str(r["model_id"])
        r150, r250 = by_b.get((mid_b, 150)), by_b.get((mid_b, 250))
        if not r150 or not r250:
            lines.append(f"| `{mid_b}` | err | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{mid_b}` | `{r150['stack_material']}` | {r150['dew_point_C']:.1f} "
            f"| {r150['top_face_10m_C']:.1f} | {r150['top_face_dew_margin_C']:+.1f} "
            f"| {r150['condensing_risk']} | {r250['top_face_10m_C']:.1f} "
            f"| {r250['top_face_dew_margin_C']:+.1f} |"
        )
    _append_summary("<!-- START:WAVE27 -->", "\n".join(lines))
    print(
        f"Wave 27 complete: {ok_a}/{len(audit_rows)} profiles + {ok_b}/{len(cond_rows)} cond"
        f" -> {OUT_DIR}"
    )
    return 0


def _wave28_age_job(spec: tuple[str, int]) -> dict[str, Any]:
    mid, drift_pct = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "28B-element-aging-drift",
        "model_id": mid,
        "drift_pct": drift_pct,
        "status": "ok",
        "error": None,
    }
    try:
        kiln_0: Any = build.load(p)
        p0_w = float(si(kiln_0.elements.power.quantity("[power]"), "W"))
        p_aged_w = p0_w / (1.0 + float(drift_pct) / 100.0)
        kiln_a: Any = build.varied(p, {"elements.power": f"{p_aged_w:.1f} W"}, basis="wave28-age")
        kind = build.kind_of(kiln_a)
        firing_obj = kind.fire(kiln_a)
        bud = _run_firing_budget(firing_obj)
        gmj = float(bud["gross_energy_MJ"] or 0.0)
        fr = float(bud["final_rate_K_per_h"] or 0.0)
        row.update(
            {
                "kind": str(kiln_a.kind),
                "power_0_kW": round(p0_w / 1000.0, 2),
                "power_aged_kW": round(p_aged_w / 1000.0, 2),
                "reached": bud["reached"],
                "time_to_target_h": bud["time_to_target_h"],
                "peak_chamber_C": bud["peak_chamber_C"],
                "final_rate_K_per_h": bud["final_rate_K_per_h"],
                "gross_energy_MJ": bud["gross_energy_MJ"],
                "kwh_per_fire": round(gmj / 3.6, 2),
                "cost_usd": round((gmj / 3.6) * 0.16, 2),
                "ware_efficiency_pct": bud["ware_efficiency_pct"],
                "orton_rate_ok": bool(bud["reached"]) and fr >= 60.0,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave28(alloy_rows: list[dict[str, Any]], age_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.0, 6.7), constrained_layout=True)

    # Left panel: 28A Library alloy air vs reducing temperature rating + inrush surge
    alloys_order = ("kanthal-a1", "kanthal-apm", "kanthal-af", "kanthal-d", "nikrothal-80")
    sk_map = {
        str(r["alloy_id"]): r
        for r in alloy_rows
        if r["model_id"] == "skutt-km-1227-3" and r.get("status") == "ok"
    }
    ax_x = list(range(len(alloys_order)))
    bw = 0.34
    air_t = [float(sk_map[a]["max_air_C"]) for a in alloys_order]
    red_t = [float(sk_map[a]["max_reducing_C"]) for a in alloys_order]
    ax1.bar(
        [i - bw / 2 for i in ax_x],
        air_t,
        width=bw,
        color="#2563eb",
        alpha=0.9,
        label="Max Air Temp (C)",
    )
    ax1.bar(
        [i + bw / 2 for i in ax_x],
        red_t,
        width=bw,
        color="#ea580c",
        alpha=0.9,
        label="Max Endothermic Gas Temp (C)",
    )
    for tc, lbl, col in (
        (1285.0, "1285 C Cone 10", "#dc2626"),
        (1222.0, "1222 C Cone 6", "#f59e0b"),
        (1060.0, "1060 C Cone 04", "#16a34a"),
    ):
        ax1.axhline(tc, color=col, linestyle="--", linewidth=1.0, label=lbl)
    for idx, aid in enumerate(alloys_order):
        r = sk_map[aid]
        ax1.text(
            idx - bw / 2,
            air_t[idx] + 18.0,
            f"{air_t[idx]:.0f}C\n(+{r['inrush_surge_pct']:.1f}%A\n{r['total_wire_mass_kg']:.2f}kg)",
            ha="center",
            va="bottom",
            fontsize=6.5,
        )
        ax1.text(
            idx + bw / 2,
            red_t[idx] + 18.0,
            f"{red_t[idx]:.0f}C",
            ha="center",
            va="bottom",
            fontsize=6.8,
        )
    ax1.set_xticks(ax_x)
    ax1.set_xticklabels(alloys_order, fontsize=8.0)
    ax1.set_ylim(0.0, 1680.0)
    ax1.set_ylabel("Published Maximum Wire Operating Temperature (C)")
    ax1.set_title("28A: Element Alloy Thermal Headroom, Inrush Surge & Mass")
    ax1.legend(fontsize=7.2, loc="lower right", ncols=2)
    ax1.grid(axis="y", linestyle=":", alpha=0.45)

    # Right panel: 28B Element resistance drift (+0..+30%) climb time & final ramp rate
    el_models = (
        ("skutt-km-1227-3", "#2563eb", "o"),
        ("example-electric-front-loader", "#0891b2", "s"),
        ("electric-car-45", "#7c3aed", "^"),
    )
    ax2_r = ax2.twinx()
    for mid, col, mk in el_models:
        sub = sorted(
            [
                r
                for r in age_rows
                if r["model_id"] == mid and r.get("status") == "ok" and r.get("reached")
            ],
            key=lambda r: int(r["drift_pct"]),
        )
        if not sub:
            continue
        xs = [int(r["drift_pct"]) for r in sub]
        ts = [float(r["time_to_target_h"]) for r in sub]
        rs = [float(r["final_rate_K_per_h"]) for r in sub]
        ax2.plot(xs, ts, color=col, marker=mk, linewidth=2.0, label=f"{mid} Climb Time (h)")
        ax2_r.plot(
            xs,
            rs,
            color=col,
            linestyle="--",
            marker=mk,
            markersize=4.5,
            alpha=0.8,
            label=f"{mid} End K/h",
        )
    ax2.axvline(
        10.0,
        color="#f59e0b",
        linestyle="-.",
        linewidth=1.2,
        label="+10% R Kanthal Replacement Rule",
    )
    ax2_r.axhline(
        60.0, color="#dc2626", linestyle=":", linewidth=1.3, label="60 K/h Orton Cone Floor"
    )
    ax2.set_xticks([0, 5, 10, 15, 20, 25, 30])
    ax2.set_xlabel("Element Aging Resistance Drift Above Fresh Baseline (% Delta R)")
    ax2.set_ylabel("Cone 10 Climb Time (h, solid curves)")
    ax2_r.set_ylabel("Final 100 K Ramp Rate (K/h, dashed curves)", color="#475569")
    ax2.set_title("28B: Element Oxidation Resistance-Drift Lifecycle (+0% to +30% R)")
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, fontsize=6.7, loc="upper left", ncols=2)
    ax2.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave28_alloy_metallurgy_and_element_aging.png", dpi=160)
    plt.close(fig)


def run_wave28() -> int:
    # 28A: 5 library alloys x 3 electric kilns metallurgy & cold-inrush matrix
    elec_mids = ("skutt-km-1227-3", "example-electric-front-loader", "electric-car-45")
    alloys_dict = library.alloys()
    alloy_rows: list[dict[str, Any]] = []
    for mid in elec_mids:
        p = RESOLVED_DIR / f"{mid}.yaml"
        for aid, aobj in alloys_dict.items():
            cands: list[dict[str, Any]] = []
            for gauge in range(9, 16):
                try:
                    kiln_e: Any = build.varied(
                        p,
                        {"elements.alloy": aid, "elements.wire_gauge": str(gauge)},
                        basis="wave28-alloy",
                    )
                    d_w = float(si(library.awg_diameter(gauge), "m"))
                    dens = float(
                        si(parse_quantity(aobj.density, "[mass] / [length] ** 3"), "kg/m**3")
                    )
                    ct = float(
                        aobj.temperature_factor(kiln_e.rating.temperature.quantity("[temperature]"))
                    )
                    if str(kiln_e.kind) == "round-electric":
                        ed = elements.design(kiln_e, round_electric.Geometry.of(kiln_e))
                        surf = float(ed.surface_load_w_in2)
                        pr = float(ed.pitch_ratio)
                        wl = float(ed.wire_length)
                        cnt = int(ed.count)
                        r_hot = float(ed.resistance_hot)
                        r_cold = float(ed.resistance_cold)
                        line_i = float(ed.amps * ed.branches)
                    else:
                        bed = box_electric_heat.design_elements(kiln_e)
                        surf = float(bed.surface_load_w_in2)
                        pr = float(bed.pitch_ratio)
                        wl = float(bed.wire_length_m)
                        cnt = int(bed.coil_count)
                        r_hot = float(bed.resistance_hot_ohm)
                        r_cold = float(bed.resistance_cold_ohm)
                        line_i = float(bed.line_current_a)
                    mass_kg = cnt * wl * (math.pi * d_w**2 / 4.0) * dens
                    inrush_ratio = r_hot / max(r_cold, 1e-9)
                    cands.append(
                        {
                            "best_awg": gauge,
                            "surface_load_W_in2": round(surf, 2),
                            "pitch_ratio": round(pr, 2),
                            "wire_length_m": round(wl, 2),
                            "total_wire_mass_kg": round(mass_kg, 2),
                            "line_current_A": round(line_i, 1),
                            "cold_inrush_ratio": round(inrush_ratio, 4),
                            "inrush_surge_pct": round(100.0 * (inrush_ratio - 1.0), 1),
                            "cold_inrush_line_A": round(line_i * inrush_ratio, 1),
                            "ct_at_rating": round(ct, 4),
                            "kanthal_safe": surf <= 14.0 and 2.0 <= pr <= 4.5,
                        }
                    )
                except Exception:
                    continue
            safe_c = [c for c in cands if c["kanthal_safe"]]
            chosen = (
                min(safe_c, key=lambda c: float(c["surface_load_W_in2"]))
                if safe_c
                else (min(cands, key=lambda c: float(c["surface_load_W_in2"])) if cands else None)
            )
            max_air_c = float(si(aobj.max_air_temperature, "degC"))
            max_red_c = float(si(aobj.max_reducing_temperature, "degC"))
            base_meta = {
                "study": "28A-alloy-metallurgy",
                "model_id": mid,
                "alloy_id": aid,
                "max_air_C": round(max_air_c, 0),
                "max_reducing_C": round(max_red_c, 0),
                "cone10_alloy_ok": max_air_c >= 1285.0,
                "cone6_alloy_ok": max_air_c >= 1222.0,
            }
            if chosen is None:
                alloy_rows.append({**base_meta, "status": "error", "error": "No valid AWG 9..15"})
            else:
                alloy_rows.append({**base_meta, "status": "ok", "error": None, **chosen})
    _write_table(alloy_rows, "wave28_alloy_metallurgy")

    # 28B: Element resistance drift lifecycle (+0% to +30%) across 3 electric kilns
    drift_specs = [(m, d) for m in elec_mids for d in (0, 5, 10, 15, 20, 25, 30)]
    workers = max(1, min(len(drift_specs), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        age_rows = list(pool.map(_wave28_age_job, drift_specs))

    base0 = {
        str(r["model_id"]): r
        for r in age_rows
        if r.get("status") == "ok" and int(r["drift_pct"]) == 0
    }
    for r in age_rows:
        if r.get("status") != "ok":
            continue
        ref = base0.get(str(r["model_id"]))
        if ref and ref.get("kwh_per_fire"):
            r["extra_kwh_pct"] = round(
                100.0 * (float(r["kwh_per_fire"]) / float(ref["kwh_per_fire"]) - 1.0), 2
            )
            if r.get("time_to_target_h") and ref.get("time_to_target_h"):
                r["extra_time_h"] = round(
                    float(r["time_to_target_h"]) - float(ref["time_to_target_h"]), 2
                )
            else:
                r["extra_time_h"] = None
        else:
            r["extra_kwh_pct"] = None
            r["extra_time_h"] = None
    _write_table(age_rows, "wave28_element_aging_drift")
    _plot_wave28(alloy_rows, age_rows)
    _write_design_rules()

    ok_a = sum(1 for r in alloy_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in age_rows if r.get("status") == "ok")
    lines = [
        "## Wave 28 — Heating Element Alloy Metallurgy, Inrush & Resistance-Drift Lifecycle",
        "",
        f"- **Evaluated:** {ok_a}/{len(alloy_rows)} alloy-kiln electrical builds (5 alloys x 3"
        f" electric kilns) + {ok_b}/{len(age_rows)} element-aging drift simulations"
        " (`+0..+30% R`).",
        "- **Outputs:** `wave28_alloy_metallurgy.csv/.json`,"
        " `wave28_element_aging_drift.csv/.json`,"
        " `plots/wave28_alloy_metallurgy_and_element_aging.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 28A — Complete Library Alloy Metallurgy (`skutt` / `front-loader` / `car-45`)",
        "",
        "| Model | Alloy | Max Air (C) | Max Red (C) | Cone 10 OK | AWG | Surf Load "
        "| Pitch | Wire Mass (kg) | Inrush Surge |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---:|",
    ]
    for r in alloy_rows:
        if r.get("status") != "ok":
            lines.append(
                f"| `{r['model_id']}` | `{r['alloy_id']}` | err | - | - | - | - | - | - | - |"
            )
            continue
        lines.append(
            f"| `{r['model_id']}` | `{r['alloy_id']}` | {r['max_air_C']:.0f} "
            f"| {r['max_reducing_C']:.0f} | {r['cone10_alloy_ok']} | AWG {r['best_awg']} "
            f"| {r['surface_load_W_in2']:.2f} | {r['pitch_ratio']:.2f}x "
            f"| {r['total_wire_mass_kg']:.2f} | +{r['inrush_surge_pct']:.1f}% |"
        )
    lines.extend(
        [
            "",
            "### 28B — Resistance-Drift Element Aging Lifecycle (`+0%` Fresh -> `+30%` Degraded)",
            "",
            "| Model | Drift (%R) | Power (kW) | Reached | Climb (h) | Final (K/h) "
            "| kWh/Fire | Extra kWh | Orton >=60K/h |",
            "|---|---:|---:|---|---:|---:|---:|---:|---|",
        ]
    )
    for r in age_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | {r['drift_pct']} | err | - | - | - | - | - | - |")
            continue
        t_s = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "never"
        ext = f"{r['extra_kwh_pct']:+.1f}%" if r.get("extra_kwh_pct") is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | +{r['drift_pct']}% | {r['power_aged_kW']:.2f} "
            f"| {r['reached']} | {t_s} | {r['final_rate_K_per_h']:.1f} "
            f"| {r['kwh_per_fire']:.1f} | {ext} | {r['orton_rate_ok']} |"
        )
    _append_summary("<!-- START:WAVE28 -->", "\n".join(lines))
    print(
        f"Wave 28 complete: {ok_a}/{len(alloy_rows)} alloys + {ok_b}/{len(age_rows)} aging"
        f" -> {OUT_DIR}"
    )
    return 0


def _simulate_firing_with_leaks(
    kiln: Any,
    *,
    peep_area_in2: float = 0.0,
    vent_cfm: float = 0.0,
    limit_hours: float = 24.0,
) -> dict[str, Any]:
    """Run transient Cone-10 firing with blackbody peep radiation and cold-air vent leakage."""
    sigma_sb = 5.670374419e-8
    in2_m2 = 0.00064516
    regs, inside_charges = _regions_and_inside(kiln)
    held = firing.charge(kiln.load)
    source = _source_for_kiln(kiln)
    ambient = float(kiln.site.ambient.kelvin())
    target = float(kiln.rating.temperature.kelvin())
    walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]
    air_prod = gas_mod.still_air(ambient)

    a_peep_m2 = peep_area_in2 * in2_m2
    rho_amb = float(air_prod.props(max(250.0, ambient))[0])
    h_amb = float(np.interp(ambient, air_prod.temps, air_prod.enthalpy))
    m_dot_vent = (vent_cfm * FT3_M3 / 60.0) * rho_amb

    def _leak_w(t_k: float) -> tuple[float, float]:
        t_c = max(250.0, min(2995.0, t_k))
        q_rad = sigma_sb * a_peep_m2 * (t_c**4 - ambient**4) if a_peep_m2 > 0.0 else 0.0
        h_t = float(np.interp(t_c, air_prod.temps, air_prod.enthalpy))
        q_vent = m_dot_vent * max(0.0, h_t - h_amb) if m_dot_vent > 0.0 else 0.0
        return q_rad, q_vent

    dt = 60.0
    max_steps = round(limit_hours * 3600.0 / dt)
    before = ambient
    points: list[tuple[float, float]] = [(0.0, ambient)]
    rad_j = vent_j = gross_j = ware_j = 0.0
    peak_rad_w = peak_vent_w = 0.0
    peak_c = ambient - 273.15
    reached = False
    step_end = 0

    for step_idx in range(1, max_steps + 1):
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
            q_rad, q_vent = _leak_w(t)
            taken = held.taken(before_k, t) + sum(c.taken(before_k, t) for c in inside_charges)
            return (float(source.kept(t)) - q_rad - q_vent) * dt - off - slp * t - taken

        low = ambient - 1.0
        high = max(before + 10.0, ambient + 10.0)
        while spare(high) > 0.0 and high < 2995.0:
            high = min(2995.0, high + 2.0 * max(high - before, 5.0))
        t_sol_val = brentq(spare, low, high, xtol=1e-8)
        assert isinstance(t_sol_val, float)
        t_sol = t_sol_val

        duty = 1.0
        chamber = t_sol
        if t_sol >= target:
            chamber = target
            q_r_t, q_v_t = _leak_w(chamber)
            q_wall_req = offset + slope * chamber
            q_load_req = held.taken(before, chamber) + sum(
                c.taken(before, chamber) for c in inside_charges
            )
            q_kept_t = max(float(source.kept(chamber)) * dt, 1e-9)
            duty = max(
                0.0,
                min(1.0, (q_wall_req + q_load_req + (q_r_t + q_v_t) * dt) / q_kept_t),
            )

        outcomes = [fn(chamber) for fn in results]
        for w, res in zip(walls, outcomes, strict=True):
            w.commit(chamber, res.surface)
        q_r, q_v = _leak_w(chamber)
        rad_j += q_r * dt
        vent_j += q_v * dt
        gross_j += duty * float(source.gross) * dt
        ware_j += held.taken(before, chamber)
        peak_rad_w = max(peak_rad_w, q_r)
        peak_vent_w = max(peak_vent_w, q_v)
        before = chamber
        peak_c = max(peak_c, chamber - 273.15)
        points.append((step_idx * dt, chamber))
        step_end = step_idx
        if chamber >= target - 1e-4:
            reached = True
            break

    end_t, end_k = points[-1]
    start_100 = next((pt for pt in points if pt[1] >= end_k - 100.0), points[0])
    dt_100 = end_t - start_100[0]
    final_rate = ((end_k - start_100[1]) / dt_100 * 3600.0) if dt_100 > 0.0 else 0.0
    gross_mj = gross_j / 1e6
    return {
        "reached": reached,
        "time_to_target_h": round(step_end / 60.0, 2) if reached else None,
        "sim_hours": round(step_end / 60.0, 2),
        "peak_chamber_C": round(peak_c, 1),
        "final_rate_K_per_h": round(final_rate, 1),
        "orton_rate_ok": bool(reached) and final_rate >= 60.0,
        "rad_loss_MJ": round(rad_j / 1e6, 2),
        "vent_loss_MJ": round(vent_j / 1e6, 2),
        "total_leak_MJ": round((rad_j + vent_j) / 1e6, 2),
        "peak_rad_W": round(peak_rad_w, 0),
        "peak_vent_W": round(peak_vent_w, 0),
        "gross_energy_MJ": round(gross_mj, 2),
        "ware_efficiency_pct": round(100.0 * ware_j / max(gross_j, 1e-9), 2),
        "cost_usd": round(_cost_from_gross(kiln, gross_mj), 2),
    }


def _wave29_leak_job(spec: tuple[str, str, float, float]) -> dict[str, Any]:
    mid, scenario, peep_in2, vent_cfm = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "29A-aperture-vent-leakage",
        "model_id": mid,
        "scenario": scenario,
        "peep_area_in2": round(peep_in2, 3),
        "vent_cfm": vent_cfm,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        sim = _simulate_firing_with_leaks(
            kiln,
            peep_area_in2=peep_in2,
            vent_cfm=vent_cfm,
            limit_hours=24.0,
        )
        row.update({"kind": str(kiln.kind), "fuel_type": _fuel_type(kiln), **sim})
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _simulate_damp_bisque(
    kiln: Any,
    *,
    water_frac_dry: float = 0.0,
    candle_hours: float = 0.0,
    target_c: float = 1060.0,
    rate_c_h: float = 100.0,
    limit_hours: float = 32.0,
) -> dict[str, Any]:
    """Simulate a controlled Cone-04 bisque firing with greenware water boil-off / candling."""
    cp_liq = 4184.0
    h_fg = 2_257_000.0
    cp_vap = 2010.0
    t_boil_lo = 368.15  # 95 C
    t_boil_hi = 398.15  # 125 C
    t_candle = 363.15  # 90 C

    regs, inside_charges = _regions_and_inside(kiln)
    held = firing.charge(kiln.load)
    source = _source_for_kiln(kiln)
    ambient = float(kiln.site.ambient.kelvin())
    target = target_c + 273.15
    m_ware_kg = float(si(kiln.load.ware.quantity("[mass]"), "kg"))
    m_water_kg = m_ware_kg * water_frac_dry
    walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]

    def _water_h(t_k: float) -> float:
        h_lo = cp_liq * max(0.0, t_boil_lo - ambient)
        h_span = h_fg + cp_vap * (t_boil_hi - t_boil_lo)
        if t_k <= t_boil_lo:
            return cp_liq * max(0.0, t_k - ambient)
        if t_k < t_boil_hi:
            frac = (t_k - t_boil_lo) / (t_boil_hi - t_boil_lo)
            return h_lo + frac * h_span
        return h_lo + h_span

    dt = 60.0
    max_steps = round(limit_hours * 3600.0 / dt)
    before = ambient
    candle_total_min = round(candle_hours * 60.0)
    candle_elapsed = 0
    candling_done = candle_total_min == 0
    boil_water_left = candle_total_min == 0

    direct_water_j = gross_j = ware_j = 0.0
    peak_boil_duty = 0.0
    power_limited_min = 0
    reached = False
    step_end = 0

    def _step_water_j(t_k: float, bef_k: float, evap_boil: bool, c_done: bool) -> float:
        if m_water_kg <= 0.0:
            return 0.0
        if evap_boil:
            return m_water_kg * max(0.0, _water_h(t_k) - _water_h(bef_k))
        if not c_done:
            return m_water_kg * cp_liq * max(0.0, min(t_k, t_candle) - min(bef_k, t_candle))
        return 0.0

    for step_idx in range(1, max_steps + 1):
        results = [w.prepare(dt) for w in walls]
        lines = [w.heat_in_line(dt) for w in walls]
        offset = float(sum(a for a, _ in lines))
        slope = float(sum(b for _, b in lines))

        if not candling_done and before >= t_candle - 0.15:
            q_evap_step = m_water_kg * h_fg / max(candle_total_min, 1)
            chamber = t_candle
            q_req = (
                offset
                + slope * chamber
                + held.taken(before, chamber)
                + sum(c.taken(before, chamber) for c in inside_charges)
                + q_evap_step
            )
            duty = max(0.0, min(1.0, q_req / max(float(source.kept(chamber)) * dt, 1e-9)))
            outcomes = [fn(chamber) for fn in results]
            for w, res in zip(walls, outcomes, strict=True):
                w.commit(chamber, res.surface)
            direct_water_j += q_evap_step
            gross_j += duty * float(source.gross) * dt
            ware_j += held.taken(before, chamber)
            before = chamber
            candle_elapsed += 1
            if candle_elapsed >= candle_total_min:
                candling_done = True
            step_end = step_idx
            continue

        def spare(
            t: float,
            before_k: float = before,
            off: float = offset,
            slp: float = slope,
            evap_boil: bool = boil_water_left,
            c_done: bool = candling_done,
        ) -> float:
            taken = held.taken(before_k, t) + sum(c.taken(before_k, t) for c in inside_charges)
            w_take = _step_water_j(t, before_k, evap_boil, c_done)
            return float(source.kept(t)) * dt - off - slp * t - taken - w_take

        low = ambient - 1.0
        high = max(before + 10.0, ambient + 10.0)
        while spare(high) > 0.0 and high < 2995.0:
            high = min(2995.0, high + 2.0 * max(high - before, 5.0))
        t_full_val = brentq(spare, low, high, xtol=1e-8)
        assert isinstance(t_full_val, float)
        t_full = t_full_val

        t_sched = before + rate_c_h * (dt / 3600.0)
        t_sched = (
            min(t_candle, t_sched)
            if (not candling_done and before < t_candle)
            else min(target, t_sched)
        )

        if t_full >= t_sched:
            chamber = t_sched
            w_take = _step_water_j(chamber, before, boil_water_left, candling_done)
            q_req = (
                offset
                + slope * chamber
                + held.taken(before, chamber)
                + sum(c.taken(before, chamber) for c in inside_charges)
                + w_take
            )
            duty = max(0.0, min(1.0, q_req / max(float(source.kept(chamber)) * dt, 1e-9)))
        else:
            chamber = t_full
            w_take = _step_water_j(chamber, before, boil_water_left, candling_done)
            duty = 1.0
            power_limited_min += 1

        outcomes = [fn(chamber) for fn in results]
        for w, res in zip(walls, outcomes, strict=True):
            w.commit(chamber, res.surface)
        if 358.15 <= chamber <= 413.15:
            peak_boil_duty = max(peak_boil_duty, duty * 100.0)
        direct_water_j += w_take
        gross_j += duty * float(source.gross) * dt
        ware_j += held.taken(before, chamber)
        before = chamber
        step_end = step_idx
        if candling_done and chamber >= target - 1e-4:
            reached = True
            break

    gross_mj = gross_j / 1e6
    return {
        "ware_kg": round(m_ware_kg, 1),
        "water_kg": round(m_water_kg, 2),
        "direct_water_MJ": round(direct_water_j / 1e6, 2),
        "reached": reached,
        "bisque_time_h": round(step_end / 60.0, 2) if reached else None,
        "power_limited_min": power_limited_min,
        "peak_boil_duty_pct": round(peak_boil_duty, 1),
        "gross_energy_MJ": round(gross_mj, 2),
        "ware_efficiency_pct": round(100.0 * ware_j / max(gross_j, 1e-9), 2),
        "cost_usd": round(_cost_from_gross(kiln, gross_mj), 2),
    }


def _wave29_moisture_job(spec: tuple[str, str, float, float]) -> dict[str, Any]:
    mid, scenario, water_frac, candle_h = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "29B-greenware-moisture-bisque",
        "model_id": mid,
        "scenario": scenario,
        "water_pct": round(water_frac * 100.0, 1),
        "candle_hours": candle_h,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        sim = _simulate_damp_bisque(
            kiln,
            water_frac_dry=water_frac,
            candle_hours=candle_h,
            target_c=1060.0,
            rate_c_h=100.0,
            limit_hours=32.0,
        )
        row.update({"kind": str(kiln.kind), "fuel_type": _fuel_type(kiln), **sim})
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave29(leak_rows: list[dict[str, Any]], moist_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.2, 6.7), constrained_layout=True)

    # Left panel: 29A Peephole radiation & downdraft vent leakage % extra Cone-10 energy
    kilns_29 = (
        ("skutt-km-1227-3", "skutt-km-1227-3 (11.5 kW)", "#2563eb", "o"),
        ("example-electric-front-loader", "ex-elec-front-loader (11.5 kW)", "#0891b2", "s"),
        ("pnw-hybrid-crossdraft", "pnw-hybrid-crossdraft (Propane)", "#dc2626", "^"),
        ("olsen-50-patent", "olsen-50-patent (NG)", "#ea580c", "D"),
    )
    scen_order = (
        ("peeps-2x1in", '2x1" Peeps\nOpen'),
        ("peeps-4x2in", '4x2" Peeps\nOpen'),
        ("vent-2cfm", "2 CFM\nVent"),
        ("vent-5cfm", "5 CFM\nVent"),
        ("vent-10cfm", "10 CFM\nLeak"),
        ("vent-20cfm", "20 CFM\nLeak"),
        ("peeps-2x1in+vent-2cfm", '2x1" Peeps\n+2 CFM Vent'),
    )
    rmap_a = {
        (str(r["model_id"]), str(r["scenario"])): r for r in leak_rows if r.get("status") == "ok"
    }
    xs = list(range(len(scen_order)))
    bw = 0.19
    for k_idx, (mid, klbl, col, _) in enumerate(kilns_29):
        offs = (k_idx - 1.5) * bw
        for s_idx, (sc_id, _) in enumerate(scen_order):
            rec = rmap_a.get((mid, sc_id))
            if not rec:
                continue
            val = max(0.25, float(rec.get("extra_energy_pct") or 0.25))
            stalled = not bool(rec.get("reached", True))
            ax1.bar(
                float(s_idx) + offs,
                val,
                width=bw,
                color=col,
                alpha=0.55 if stalled else 0.90,
                hatch="///" if stalled else None,
                edgecolor="#991b1b" if stalled else "#0f172a",
                linewidth=0.6,
                label=klbl if s_idx == 0 else None,
            )
            if stalled:
                ax1.text(
                    float(s_idx) + offs,
                    val * 1.12,
                    f"STALL {rec['peak_chamber_C']:.0f}C",
                    rotation=90,
                    ha="center",
                    va="bottom",
                    fontsize=6.5,
                    fontweight="bold",
                    color="#991b1b",
                )
            elif sc_id in ("peeps-4x2in", "vent-5cfm", "vent-20cfm"):
                ax1.text(
                    float(s_idx) + offs,
                    val * 1.12,
                    f"+{float(rec['extra_energy_pct']):.1f}%",
                    rotation=90,
                    ha="center",
                    va="bottom",
                    fontsize=6.4,
                    color=col,
                )
    max_y29a = max(
        (float(r.get("extra_energy_pct") or 10.0) for r in leak_rows if r.get("status") == "ok"),
        default=100.0,
    )
    ax1.set_yscale("log")
    ax1.set_ylim(0.20, max(350.0, max_y29a * 3.8))
    ax1.set_xticks(xs)
    ax1.set_xticklabels([lbl for _, lbl in scen_order], fontsize=7.6)
    ax1.set_ylabel("Extra Cone-10 Energy vs Sealed Kiln (%, log scale)")
    ax1.set_title("29A: Open Peephole Radiation & Downdraft Vent Infiltration Tax")
    ax1.legend(fontsize=7.3, loc="upper left")
    ax1.grid(axis="y", which="both", linestyle=":", alpha=0.45)

    # Right panel: 29B Damp greenware water boil-off & candling in Cone-04 bisque (100 C/h)
    ok_b = [r for r in moist_rows if r.get("status") == "ok"]
    end_pts_b: list[tuple[float, str, str]] = []
    for mid, klbl, col, mk in kilns_29:
        sub = sorted(
            [r for r in ok_b if r["model_id"] == mid and float(r["candle_hours"]) == 0.0],
            key=lambda r: float(r["water_pct"]),
        )
        if not sub:
            continue
        wxs = [float(r["water_pct"]) for r in sub]
        wys = [float(r["extra_energy_pct"] or 0.0) for r in sub]
        ax2.plot(wxs, wys, marker=mk, color=col, linewidth=2.0, label=klbl)
        end_pts_b.append((wys[-1], f"{mid.replace('example-', 'ex-')} (+{wys[-1]:.1f}%)", col))

        c2 = next(
            (r for r in ok_b if r["model_id"] == mid and r["scenario"] == "damp-10pct+candle-2h"),
            None,
        )
        c4 = next(
            (r for r in ok_b if r["model_id"] == mid and r["scenario"] == "damp-10pct+candle-4h"),
            None,
        )
        if c2:
            ax2.scatter(
                [10.0],
                [float(c2["extra_energy_pct"])],
                marker="D",
                s=52,
                facecolors="none",
                edgecolors=col,
                linewidths=1.4,
                zorder=5,
            )
        if c4:
            ax2.scatter(
                [10.0],
                [float(c4["extra_energy_pct"])],
                marker="^",
                s=56,
                facecolors="none",
                edgecolors=col,
                linewidths=1.4,
                zorder=5,
            )

    end_pts_b.sort(key=lambda item: item[0])
    placed_b: list[float] = []
    for y_raw, txt, col in end_pts_b:
        y_lbl = y_raw
        for py in placed_b:
            if abs(y_lbl - py) < 0.75:
                y_lbl = py + 0.75
        placed_b.append(y_lbl)
        ax2.annotate(
            txt,
            xy=(20.0, y_raw),
            xytext=(20.4, y_lbl),
            fontsize=7.0,
            color=col,
            va="center",
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_lbl - y_raw) > 0.25
            else None,
        )
    max_b = max((float(r.get("extra_energy_pct") or 5.0) for r in ok_b), default=12.0)
    ax2.set_xlim(-0.5, 26.8)
    ax2.set_ylim(-0.4, max(max_b, placed_b[-1] if placed_b else max_b) * 1.18)
    ax2.set_xticks([0, 5, 10, 15, 20])
    ax2.set_xlabel("Free Clay Moisture Mass Before Firing (% of Dry Ware Mass)")
    ax2.set_ylabel("Extra Cone-04 Bisque Energy vs Bone-Dry 0% Ware (%)")
    ax2.set_title("29B: Greenware Boil-Off & 90 C Candling Cost in Cone-04 Bisque (100 C/h)")
    extra_handles = [
        Line2D([0], [0], color=col, marker=mk, lw=1.8, label=lbl) for _, lbl, col, mk in kilns_29
    ] + [
        Line2D(
            [0],
            [0],
            marker="D",
            color="w",
            markeredgecolor="#334155",
            markerfacecolor="none",
            markersize=6.5,
            label="+2h Candle @ 90C (10% H2O)",
        ),
        Line2D(
            [0],
            [0],
            marker="^",
            color="w",
            markeredgecolor="#334155",
            markerfacecolor="none",
            markersize=6.5,
            label="+4h Candle @ 90C (10% H2O)",
        ),
    ]
    ax2.legend(handles=extra_handles, fontsize=7.0, loc="upper left")
    ax2.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave29_vent_leakage_and_damp_ware.png", dpi=160)
    plt.close(fig)


def run_wave29() -> int:
    # 29A: Aperture peephole radiation & studio downdraft vent infiltration (4 kilns x 8 cases)
    kilns_29 = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "pnw-hybrid-crossdraft",
        "olsen-50-patent",
    )
    scens_29a: tuple[tuple[str, float, float], ...] = (
        ("sealed-base", 0.0, 0.0),
        ("peeps-2x1in", 2.0 * math.pi * 0.5**2, 0.0),
        ("peeps-4x2in", 4.0 * math.pi * 1.0**2, 0.0),
        ("vent-2cfm", 0.0, 2.0),
        ("vent-5cfm", 0.0, 5.0),
        ("vent-10cfm", 0.0, 10.0),
        ("vent-20cfm", 0.0, 20.0),
        ("peeps-2x1in+vent-2cfm", 2.0 * math.pi * 0.5**2, 2.0),
    )
    specs_a = [(m, s_id, a_in2, v_cfm) for m in kilns_29 for s_id, a_in2, v_cfm in scens_29a]
    workers_a = max(1, min(len(specs_a), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers_a) as pool:
        leak_rows = list(pool.map(_wave29_leak_job, specs_a))

    base_a = {
        str(r["model_id"]): r
        for r in leak_rows
        if r.get("status") == "ok" and r["scenario"] == "sealed-base"
    }
    for r in leak_rows:
        if r.get("status") != "ok":
            continue
        ref = base_a.get(str(r["model_id"]))
        if ref and float(ref["gross_energy_MJ"]) > 0.0:
            r["extra_energy_pct"] = round(
                100.0 * (float(r["gross_energy_MJ"]) / float(ref["gross_energy_MJ"]) - 1.0), 2
            )
            r["extra_cost_usd"] = round(float(r["cost_usd"]) - float(ref["cost_usd"]), 2)
        else:
            r["extra_energy_pct"] = None
            r["extra_cost_usd"] = None
    _write_table(leak_rows, "wave29_aperture_vent_losses")

    # 29B: Damp greenware water boil-off & 90 C candling during Cone-04 bisque (4 x 7 cases)
    scens_29b: tuple[tuple[str, float, float], ...] = (
        ("dry-0pct", 0.00, 0.0),
        ("damp-5pct", 0.05, 0.0),
        ("damp-10pct", 0.10, 0.0),
        ("damp-15pct", 0.15, 0.0),
        ("damp-20pct", 0.20, 0.0),
        ("damp-10pct+candle-2h", 0.10, 2.0),
        ("damp-10pct+candle-4h", 0.10, 4.0),
    )
    specs_b = [(m, s_id, w_f, c_h) for m in kilns_29 for s_id, w_f, c_h in scens_29b]
    workers_b = max(1, min(len(specs_b), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers_b) as pool:
        moist_rows = list(pool.map(_wave29_moisture_job, specs_b))

    base_b = {
        str(r["model_id"]): r
        for r in moist_rows
        if r.get("status") == "ok" and r["scenario"] == "dry-0pct"
    }
    for r in moist_rows:
        if r.get("status") != "ok":
            continue
        ref = base_b.get(str(r["model_id"]))
        if ref and float(ref["gross_energy_MJ"]) > 0.0:
            r["extra_gross_MJ"] = round(
                float(r["gross_energy_MJ"]) - float(ref["gross_energy_MJ"]), 2
            )
            r["extra_energy_pct"] = round(
                100.0 * (float(r["gross_energy_MJ"]) / float(ref["gross_energy_MJ"]) - 1.0), 2
            )
            r["extra_cost_usd"] = round(float(r["cost_usd"]) - float(ref["cost_usd"]), 2)
        else:
            r["extra_gross_MJ"] = None
            r["extra_energy_pct"] = None
            r["extra_cost_usd"] = None
    _write_table(moist_rows, "wave29_greenware_moisture_bisque")

    _plot_wave29(leak_rows, moist_rows)
    _write_design_rules()

    ok_a = sum(1 for r in leak_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in moist_rows if r.get("status") == "ok")
    lines = [
        "## Wave 29 — Aperture Radiation, Downdraft Vent Leakage & Greenware Moisture Bisque",
        "",
        f"- **Evaluated:** {ok_a}/{len(leak_rows)} Cone 10 aperture/vent infiltration runs +"
        f" {ok_b}/{len(moist_rows)} Cone 04 (`1060 C` @ `100 C/h`) greenware moisture/candling"
        " runs.",
        "- **Outputs:** `wave29_aperture_vent_losses.csv/.json`,"
        " `wave29_greenware_moisture_bisque.csv/.json`,"
        " `plots/wave29_vent_leakage_and_damp_ware.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 29A — Peephole Radiation & Downdraft Vent Room-Air Infiltration (Cone 10)",
        "",
        "| Model | Scenario | Reached | Climb (h) | Peak (C) | Leak (MJ) | Gross (MJ) "
        "| Extra (%) | Cost (USD) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in leak_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | {r['scenario']} | err | - | - | - | - | - | - |")
            continue
        t_s = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "STALL"
        ext = f"{r['extra_energy_pct']:+.1f}%" if r.get("extra_energy_pct") is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | `{r['scenario']}` | {r['reached']} | {t_s} "
            f"| {r['peak_chamber_C']:.1f} | {r['total_leak_MJ']:.1f} "
            f"| {r['gross_energy_MJ']:.1f} | {ext} | ${r['cost_usd']:.2f} |"
        )
    lines.extend(
        [
            "",
            "### 29B — Damp Greenware Boil-Off & 90 C Candling in Cone-04 Bisque (`100 C/h`)",
            "",
            "| Model | Scenario | Water (kg) | Water Heat (MJ) | Time (h) | Boil Duty "
            "| Gross (MJ) | Extra (%) |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in moist_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | {r['scenario']} | err | - | - | - | - | - |")
            continue
        ext = f"{r['extra_energy_pct']:+.2f}%" if r.get("extra_energy_pct") is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | `{r['scenario']}` | {r['water_kg']:.2f} "
            f"| {r['direct_water_MJ']:.2f} | {r['bisque_time_h'] or 0:.2f} "
            f"| {r['peak_boil_duty_pct']:.1f}% | {r['gross_energy_MJ']:.1f} | {ext} |"
        )
    _append_summary("<!-- START:WAVE29 -->", "\n".join(lines))
    print(
        f"Wave 29 complete: {ok_a}/{len(leak_rows)} leaks"
        f" + {ok_b}/{len(moist_rows)} bisque -> {OUT_DIR}"
    )
    return 0


def _stoker_for_kiln(kiln: Any) -> stoked.Stoked:
    k = str(kiln.kind)
    if k == "fast-fire":
        return fast_fire_heat.stoker(kiln)
    if k == "groundhog":
        return groundhog_heat.stoker(kiln)
    if k == "climbing":
        return climbing_heat.stoker(kiln)
    if k == "bizen":
        return bizen_heat.stoker(kiln)
    raise ValueError(f"Unsupported stoked kiln kind: {k!r}")


def _damper_opening_metrics(
    stkr: stoked.Stoked,
    f_obj: stoked.StokedFiring,
    temp_k: float,
) -> tuple[float, float, float]:
    """Return (damper_open_pct, damper_mid_in2, hold_pa) at ``temp_k`` via ``stoked.opening``."""
    in2_m2 = 0.00064516
    s = f_obj.at(temp_k)
    stack_area = float(stkr.stack.area)
    if s.hold <= 0.05 or s.fuel <= 0.0:
        return 100.0, stack_area / in2_m2, float(s.hold)
    prod = stkr.products(s.air_ratio)
    flow = float(s.fuel * prod.mass)
    rho = float(prod.props(s.stack)[0])
    a_min, a_max = stoked.opening(flow, rho, float(s.hold))
    a_mid = 0.5 * (float(a_min) + float(a_max))
    open_pct = min(100.0, 100.0 * a_mid / max(stack_area, 1e-9))
    return open_pct, min(stack_area, a_mid) / in2_m2, float(s.hold)


def _wave30_anatomy_job(
    spec: tuple[str, str, dict[str, str] | None, bool, float],
) -> dict[str, Any]:
    run_id, mid, changes, paced, limit_hours = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "30A-wood-stoking-anatomy",
        "run_id": run_id,
        "model_id": mid,
        "paced": paced,
        "limit_hours": limit_hours,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.varied(p, changes, basis="wave30-anat")
        stkr = _stoker_for_kiln(kiln)
        pace_ks = float(si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s"))
        f_obj = stoked.fire(
            stkr,
            target=float(kiln.rating.temperature.kelvin()),
            held=firing.charge(kiln.load),
            pace=pace_ks if paced else None,
            limit_hours=limit_hours,
        )
        bud = _run_firing_budget(f_obj)
        stokes = f_obj.stokes
        wood_kg = float(f_obj.fuel_burned)
        rates_kh = [float(s.fuel) * 3600.0 for s in stokes]
        lifts = [float(s.lift) for s in stokes]
        shares_pct = [float(s.share) * 100.0 for s in stokes]
        deltas_c = [float(s.gas - s.chamber) for s in stokes]
        d400_pct, d400_in2, h400 = _damper_opening_metrics(stkr, f_obj, 673.15)
        d1000_pct, d1000_in2, h1000 = _damper_opening_metrics(stkr, f_obj, 1273.15)
        n_st = len(stokes)
        stride = max(1, n_st // 50)
        traj = [
            {
                "time_h": round(float(s.time) / 3600.0, 3),
                "chamber_C": round(float(s.chamber) - 273.15, 1),
                "gas_C": round(float(s.gas) - 273.15, 1),
                "wood_rate_kg_h": round(float(s.fuel) * 3600.0, 2),
                "lift_Pa": round(float(s.lift), 2),
                "air_share_pct": round(float(s.share) * 100.0, 1),
                "hold_Pa": round(float(s.hold), 2),
            }
            for idx, s in enumerate(stokes)
            if idx % stride == 0 or idx == n_st - 1
        ]
        row.update(
            {
                "kind": str(kiln.kind),
                "moisture_pct": round(float(kiln.fire.moisture.number()) * 100.0, 1),
                "climb_set_C_h": round(pace_ks * 3600.0, 1) if paced else None,
                "reached": bud["reached"],
                "time_to_target_h": bud["time_to_target_h"],
                "peak_chamber_C": bud["peak_chamber_C"],
                "wood_burned_kg": round(wood_kg, 1),
                "wood_cords": round(wood_kg / 1550.0, 3),
                "wood_cost_usd": round(wood_kg * (250.0 / 1550.0), 2),
                "peak_wood_rate_kg_h": round(max(rates_kh), 1),
                "mean_wood_rate_kg_h": round(sum(rates_kh) / len(rates_kh), 1),
                "peak_lift_Pa": round(max(lifts), 2),
                "peak_gas_C": round(max(float(s.gas) for s in stokes) - 273.15, 1),
                "max_flame_minus_ware_C": round(max(deltas_c), 1),
                "end_flame_minus_ware_C": round(deltas_c[-1], 1),
                "min_air_share_pct": round(min(shares_pct), 1),
                "mean_air_share_pct": round(sum(shares_pct) / len(shares_pct), 1),
                "damper_400C_open_pct": round(d400_pct, 1),
                "damper_400C_in2": round(d400_in2, 2),
                "hold_400C_Pa": round(h400, 2),
                "damper_1000C_open_pct": round(d1000_pct, 1),
                "damper_1000C_in2": round(d1000_in2, 2),
                "hold_1000C_Pa": round(h1000, 2),
                "ware_efficiency_pct": bud["ware_efficiency_pct"],
                "trajectory": traj,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _wave30_trade_job(
    spec: tuple[str, str, str, dict[str, str] | None, bool, float],
) -> dict[str, Any]:
    substudy, mid, variant, changes, paced, limit_hours = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "30B-wood-reduction-and-pace",
        "substudy": substudy,
        "model_id": mid,
        "variant": variant,
        "paced": paced,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.varied(p, changes, basis="wave30-trade")
        stkr = _stoker_for_kiln(kiln)
        pace_ks = float(si(kiln.fire.climb.quantity("[temperature] / [time]"), "K/s"))
        f_obj = stoked.fire(
            stkr,
            target=float(kiln.rating.temperature.kelvin()),
            held=firing.charge(kiln.load),
            pace=pace_ks if paced else None,
            limit_hours=limit_hours,
        )
        bud = _run_firing_budget(f_obj)
        wood_kg = float(f_obj.fuel_burned)
        row.update(
            {
                "kind": str(kiln.kind),
                "reduce_from_C": round(float(kiln.fire.reduce_from.kelvin()) - 273.15, 0),
                "climb_C_h": round(pace_ks * 3600.0, 0) if paced else None,
                "reached": bud["reached"],
                "time_to_target_h": bud["time_to_target_h"],
                "peak_chamber_C": bud["peak_chamber_C"],
                "wood_burned_kg": round(wood_kg, 1),
                "wood_cost_usd": round(wood_kg * (250.0 / 1550.0), 2),
                "peak_lift_Pa": bud["max_stoke_lift_Pa"],
                "ware_efficiency_pct": bud["ware_efficiency_pct"],
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave30(
    anat_rows: list[dict[str, Any]],
    curves_map: dict[str, list[dict[str, float]]],
    trade_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.6, 6.2), constrained_layout=True)

    # Panel 30A: Instantaneous wood stoking rate vs chamber temperature
    show_runs = (
        ("olsen-fast-fire-paced", "olsen-fast-fire (paced)", "#16a34a", "-"),
        ("meaders-groundhog-paced", "meaders-groundhog (paced)", "#7c3aed", "-"),
        ("bidai-paced", "bidai climbing (paced)", "#65a30d", "-"),
        ("kawaii-paced", "kawaii climbing (paced)", "#0891b2", "--"),
        ("fujiwara-bizen-dry5-flat", "fujiwara-bizen (5% MC flat)", "#78350f", "-"),
    )
    by_rid = {str(r["run_id"]): r for r in anat_rows if r.get("status") == "ok"}
    end_pts_a: list[tuple[float, str, str]] = []
    for rid, lbl, col, ls in show_runs:
        pts = curves_map.get(rid, [])
        r_meta = by_rid.get(rid)
        if not pts or not r_meta:
            continue
        xs = [float(pt["chamber_C"]) for pt in pts if float(pt["wood_rate_kg_h"]) > 0.0]
        ys = [float(pt["wood_rate_kg_h"]) for pt in pts if float(pt["wood_rate_kg_h"]) > 0.0]
        if not xs:
            continue
        ax1.plot(xs, ys, linestyle=ls, color=col, linewidth=2.0, label=lbl)
        short = (
            rid.split("-paced")[0]
            .split("-dry5")[0]
            .replace("fujiwara-", "")
            .replace("meaders-", "")
        )
        tag = (
            f"{short}: {r_meta['wood_burned_kg']:.0f}kg"
            f" ({r_meta['damper_400C_open_pct']:.0f}%@400C)"
        )
        end_pts_a.append((math.log10(max(ys[-1], 1.0)), tag, col))

    end_pts_a.sort(key=lambda item: item[0])
    placed_log: list[float] = []
    for y_log, tag, col in end_pts_a:
        y_adj = y_log
        for py in placed_log:
            if abs(y_adj - py) < 0.085:
                y_adj = py + 0.085
        placed_log.append(y_adj)
        ax1.annotate(
            tag,
            xy=(1285.0, 10.0**y_log),
            xytext=(1315.0, 10.0**y_adj),
            fontsize=6.8,
            color=col,
            va="center",
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_adj - y_log) > 0.02
            else None,
        )
    ax1.set_yscale("log")
    ax1.set_xlim(50.0, 2120.0)
    ax1.set_ylim(2.0, 700.0)
    ax1.set_xlabel("Chamber Temperature (C)")
    ax1.set_ylabel("Wood Firing Rate (kg/h oven-dry, log scale)")
    ax1.set_title("30A: Stoking Rate & 400C Damper Aperture Trajectory")
    ax1.legend(fontsize=6.9, loc="upper left")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    # Panel 30B: Reduction onset temperature sweep (800..1100 C vs 900 C)
    red_rows = [
        r
        for r in trade_rows
        if r.get("substudy") == "30B-reduce-onset" and r.get("status") == "ok" and r.get("reached")
    ]
    model_styles = (
        ("olsen-fast-fire", "#16a34a", "o", "-"),
        ("meaders-groundhog", "#7c3aed", "s", "-"),
        ("bidai", "#65a30d", "^", "-"),
        ("kawaii", "#0891b2", "D", "--"),
        ("fujiwara-bizen", "#78350f", "v", "-"),
    )
    end_pts_b: list[tuple[float, float, str, str]] = []
    for mid, col, mk, ls in model_styles:
        sub = sorted(
            [r for r in red_rows if r["model_id"] == mid],
            key=lambda r: float(r["reduce_from_C"]),
        )
        if not sub:
            continue
        rxs = [float(r["reduce_from_C"]) for r in sub]
        rys = [float(r["wood_vs_900C_pct"] or 0.0) for r in sub]
        ax2.plot(rxs, rys, color=col, marker=mk, linestyle=ls, linewidth=1.9, label=mid)
        end_pts_b.append((rxs[0], rys[0], f"{mid.replace('fujiwara-', '')} ({rys[0]:+.1f}%)", col))

    end_pts_b.sort(key=lambda item: item[1])
    placed_b: list[float] = []
    for x_raw, y_raw, txt, col in end_pts_b:
        y_lbl = y_raw
        for py in placed_b:
            if abs(y_lbl - py) < 0.24:
                y_lbl = py + 0.24
        placed_b.append(y_lbl)
        ax2.annotate(
            txt,
            xy=(x_raw, y_raw),
            xytext=(x_raw - 12.0, y_lbl),
            ha="right",
            va="center",
            fontsize=6.8,
            color=col,
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_lbl - y_raw) > 0.08
            else None,
        )
    ax2.axhline(0.0, color="#334155", linestyle="--", linewidth=1.0)
    ax2.set_xticks([800, 900, 1000, 1100])
    ax2.set_xlim(620.0, 1130.0)
    ax2.set_ylim(-0.85, 2.35)
    ax2.set_xlabel("Body Reduction Turn-On Temperature (C)")
    ax2.set_ylabel("Change in Total Wood Burned vs 900 C Onset (%)")
    ax2.set_title("30B: Early vs Late Reduction Onset Wood Cost")
    ax2.legend(fontsize=6.8, loc="upper center")
    ax2.grid(True, linestyle=":", alpha=0.45)

    # Panel 30C: Paced climbing rate vs flat-out wood burn tax
    pace_rows = [
        r
        for r in trade_rows
        if r.get("substudy") == "30B-climb-pace"
        and r.get("status") == "ok"
        and r.get("reached")
        and r.get("paced")
    ]
    end_pts_c: list[tuple[float, str, str]] = []
    for mid, col, mk, ls in model_styles[:4]:
        sub = sorted(
            [r for r in pace_rows if r["model_id"] == mid],
            key=lambda r: float(r["climb_C_h"]),
        )
        if not sub:
            continue
        pxs = [float(r["climb_C_h"]) for r in sub]
        pys = [float(r["wood_vs_flatout_pct"] or 0.0) for r in sub]
        ax3.plot(pxs, pys, color=col, marker=mk, linestyle=ls, linewidth=1.9, label=mid)
        end_pts_c.append((pys[0], f"{mid} ({pys[0]:+.1f}%)", col))

    end_pts_c.sort(key=lambda item: item[0])
    placed_c: list[float] = []
    for y_raw, txt, col in end_pts_c:
        y_lbl = y_raw
        for py in placed_c:
            if abs(y_lbl - py) < 2.2:
                y_lbl = py + 2.2
        placed_c.append(y_lbl)
        ax3.annotate(
            txt,
            xy=(40.0, y_raw),
            xytext=(38.0, y_lbl),
            ha="right",
            va="center",
            fontsize=6.8,
            color=col,
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_lbl - y_raw) > 0.6
            else None,
        )
    ax3.axhline(0.0, color="#334155", linestyle="--", linewidth=1.0)
    ax3.set_xticks([40, 60, 80, 120])
    ax3.set_xlim(-10.0, 128.0)
    ax3.set_xlabel("Controlled Climb Rate with Damper (C / hour)")
    ax3.set_ylabel("Extra Wood Burned vs Unthrottled Flat-Out (%)")
    ax3.set_title("30C: Paced Wood Climb Penalty (Damper-Controlled)")
    ax3.legend(fontsize=6.9, loc="upper right")
    ax3.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave30_climbing_and_bizen_stoking.png", dpi=160)
    plt.close(fig)


def run_wave30() -> int:
    # 30A: Full stoked.fire trajectory & damper aperture anatomy across 4 wood families
    anat_specs: list[tuple[str, str, dict[str, str] | None, bool, float]] = [
        ("olsen-fast-fire-flat", "olsen-fast-fire", None, False, 48.0),
        ("olsen-fast-fire-paced", "olsen-fast-fire", None, True, 48.0),
        ("meaders-groundhog-flat", "meaders-groundhog", None, False, 48.0),
        ("meaders-groundhog-paced", "meaders-groundhog", None, True, 48.0),
        ("bidai-flat", "bidai", None, False, 48.0),
        ("bidai-paced", "bidai", None, True, 48.0),
        ("kawaii-flat", "kawaii", None, False, 48.0),
        ("kawaii-paced", "kawaii", None, True, 48.0),
        ("fujiwara-bizen-dry5-flat", "fujiwara-bizen", {"fire.moisture": "0.05"}, False, 60.0),
        (
            "fujiwara-bizen-dry5-paced",
            "fujiwara-bizen",
            {"fire.moisture": "0.05", "fire.climb": "30 delta_degC/hour"},
            True,
            65.0,
        ),
        ("fujiwara-bizen-base16-flat", "fujiwara-bizen", None, False, 48.0),
    ]
    workers_a = max(1, min(len(anat_specs), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_a) as pool:
        full_anat = list(pool.map(_wave30_anatomy_job, anat_specs))

    curves_map = {
        str(r["run_id"]): r.get("trajectory", []) for r in full_anat if r.get("status") == "ok"
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "wave30_wood_stoking_curves.json").write_text(
        json.dumps(curves_map, indent=1), encoding="utf-8"
    )
    anat_rows = [{k: v for k, v in r.items() if k != "trajectory"} for r in full_anat]
    _write_table(anat_rows, "wave30_wood_stoking_anatomy")

    # 30B: Reduction turn-on temperature & climbing pace trades
    trade_specs: list[tuple[str, str, str, dict[str, str] | None, bool, float]] = []
    for mid, base_chg, lim_h in (
        ("bidai", {}, 48.0),
        ("kawaii", {}, 48.0),
        ("meaders-groundhog", {}, 48.0),
        ("olsen-fast-fire", {}, 48.0),
        ("fujiwara-bizen", {"fire.moisture": "0.05"}, 60.0),
    ):
        for r_c in (800, 900, 1000, 1100):
            trade_specs.append(
                (
                    "30B-reduce-onset",
                    mid,
                    f"reduce@{r_c}C",
                    {**base_chg, "fire.reduce_from": f"{r_c} degC"},
                    False,
                    lim_h,
                )
            )
    for mid in ("bidai", "kawaii", "meaders-groundhog", "olsen-fast-fire"):
        trade_specs.append(("30B-climb-pace", mid, "flat-out", None, False, 36.0))
        for pace_c in (40, 60, 80, 120):
            trade_specs.append(
                (
                    "30B-climb-pace",
                    mid,
                    f"{pace_c}C/h",
                    {"fire.climb": f"{pace_c} delta_degC/hour"},
                    True,
                    36.0,
                )
            )

    workers_b = max(1, min(len(trade_specs), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_b) as pool:
        trade_rows = list(pool.map(_wave30_trade_job, trade_specs))

    ref_900 = {
        str(r["model_id"]): r
        for r in trade_rows
        if r.get("status") == "ok"
        and r.get("substudy") == "30B-reduce-onset"
        and r.get("variant") == "reduce@900C"
    }
    ref_flat = {
        str(r["model_id"]): r
        for r in trade_rows
        if r.get("status") == "ok"
        and r.get("substudy") == "30B-climb-pace"
        and r.get("variant") == "flat-out"
    }
    for r in trade_rows:
        if r.get("status") != "ok":
            continue
        mid_t = str(r["model_id"])
        if r["substudy"] == "30B-reduce-onset":
            ref = ref_900.get(mid_t)
            r["wood_vs_900C_pct"] = (
                round(100.0 * (float(r["wood_burned_kg"]) / float(ref["wood_burned_kg"]) - 1.0), 2)
                if ref and float(ref["wood_burned_kg"]) > 0.0
                else None
            )
            r["wood_vs_flatout_pct"] = None
        else:
            ref = ref_flat.get(mid_t)
            r["wood_vs_flatout_pct"] = (
                round(100.0 * (float(r["wood_burned_kg"]) / float(ref["wood_burned_kg"]) - 1.0), 2)
                if ref and float(ref["wood_burned_kg"]) > 0.0
                else None
            )
            r["wood_vs_900C_pct"] = None
    _write_table(trade_rows, "wave30_wood_reduction_timing")

    _plot_wave30(anat_rows, curves_map, trade_rows)
    _write_design_rules()

    ok_a = sum(1 for r in anat_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in trade_rows if r.get("status") == "ok")
    lines = [
        "## Wave 30 — Multi-Chamber Climbing & Bizen Anagama Stoking, Damper Aperture & Trades",
        "",
        f"- **Evaluated:** {ok_a}/{len(anat_rows)} full `stoked.fire` runs (`4` wood families +"
        f" `stoked.opening` damper curves) + {ok_b}/{len(trade_rows)} reduction-onset & pace"
        " sweeps.",
        "- **Outputs:** `wave30_wood_stoking_anatomy.csv/.json`,"
        " `wave30_wood_stoking_curves.json`, `wave30_wood_reduction_timing.csv/.json`,"
        " `plots/wave30_climbing_and_bizen_stoking.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 30A — Wood Stoking & `stoked.opening` Damper Aperture Anatomy",
        "",
        "| Run ID | MC (%) | Reached | Climb (h) | Wood (kg) | Cords | Peak Rate (kg/h) "
        "| Peak Lift (Pa) | Max dT Gas-Ware | Damper@400C | Ware Eff |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in anat_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['run_id']}` | err | - | - | - | - | - | - | - | - | - |")
            continue
        t_s = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "never"
        lines.append(
            f"| `{r['run_id']}` | {r['moisture_pct']:.0f}% | {r['reached']} | {t_s} "
            f"| {r['wood_burned_kg']:.0f} | {r['wood_cords']:.2f} | {r['peak_wood_rate_kg_h']:.1f} "
            f"| {r['peak_lift_Pa']:.1f} | +{r['max_flame_minus_ware_C']:.0f} C "
            f"| {r['damper_400C_open_pct']:.1f}% ({r['damper_400C_in2']:.1f} in2) "
            f"| {r['ware_efficiency_pct']:.1f}% |"
        )
    lines.extend(
        [
            "",
            "### 30B — Reduction Onset Temperature & Paced Climbing Sensitivity",
            "",
            "| Substudy | Model | Variant | Reached | Climb (h) | Wood (kg) | Delta (%) "
            "| Peak Lift (Pa) |",
            "|---|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for r in trade_rows:
        if r.get("status") != "ok":
            lines.append(
                f"| {r['substudy']} | `{r['model_id']}` | {r['variant']} | err | - | - | - | - |"
            )
            continue
        t_s = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "never"
        dv = (
            r["wood_vs_900C_pct"]
            if r["substudy"] == "30B-reduce-onset"
            else r["wood_vs_flatout_pct"]
        )
        ds = f"{dv:+.1f}%" if dv is not None else "-"
        lines.append(
            f"| `{r['substudy']}` | `{r['model_id']}` | `{r['variant']}` | {r['reached']} "
            f"| {t_s} | {r['wood_burned_kg']:.0f} | {ds} | {r['peak_lift_Pa']:.1f} |"
        )
    _append_summary("<!-- START:WAVE30 -->", "\n".join(lines))
    print(
        f"Wave 30 complete: {ok_a}/{len(anat_rows)} anat + {ok_b}/{len(trade_rows)} trades"
        f" -> {OUT_DIR}"
    )
    return 0
