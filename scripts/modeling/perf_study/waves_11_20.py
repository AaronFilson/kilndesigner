# pyright: reportPrivateUsage=false
"""Performance study waves 11 through 20."""

from __future__ import annotations

import itertools
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from importlib import resources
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
    crossdraft_heat,
    elements,
    firing,
    gas_path,
    round_electric,
    updraft_heat,
)
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer, TransientWall
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import draft as draft_mod
from kilndesigner.v2.heat import gas as gas_mod

from .common import (
    BTU_HR,
    FAMILY_COLORS,
    FT3_M3,
    GAS_PATH_FN,
    OUT_DIR,
    PLOTS_DIR,
    RESOLVED_DIR,
    Line2D,
    TwoSlopeNorm,
    _append_summary,
    _cantera_co2_per_kg,
    _chamber_volume_m3,
    _fuel_type,
    _regions_and_inside,
    _round_opt,
    _run_jobs,
    _simulate_ramp_and_soak,
    _write_table,
    plt,
)
from .design_rules import _write_design_rules
from .waves_01_10 import run_wave1


def _plot_wave11(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 6.2), constrained_layout=True)

    # Left panel: 11A Propane vs Natural Gas % deltas & cost multiplier
    s11a = [r for r in ok if r.get("study") == "11A-ng-vs-propane"]
    by_m: dict[str, dict[str, dict[str, Any]]] = {}
    for r in s11a:
        by_m.setdefault(str(r["model_id"]), {})[str(r["fuel"])] = r
    mids = [
        m
        for m in (
            "kahler-salt",
            "olsen-kit-24",
            "olsen-50-patent",
            "olsen-50-car",
            "olsen-kit-100",
            "kaneko-car",
            "pnw-hybrid-crossdraft",
            "olsen-crossdraft-36",
            "bowen-mountain",
            "example-catenary-gas-kiln",
        )
        if m in by_m and "natural-gas" in by_m[m] and "propane" in by_m[m]
    ]
    d_energy: list[float] = []
    d_hrad: list[float] = []
    d_cost: list[float] = []
    for m in mids:
        ng, pr = by_m[m]["natural-gas"], by_m[m]["propane"]
        e_pct = 100.0 * (float(pr["gross_energy_MJ"]) / float(ng["gross_energy_MJ"]) - 1.0)
        h_pct = 100.0 * (float(pr["h_rad_W_m2K"]) / float(ng["h_rad_W_m2K"]) - 1.0)
        c_mult = float(pr["cost_per_firing_usd"]) / float(ng["cost_per_firing_usd"])
        d_energy.append(e_pct)
        d_hrad.append(h_pct)
        d_cost.append(c_mult)

    xs = list(range(len(mids)))
    w = 0.36
    ax1.bar(
        [i - w / 2 for i in xs],
        d_energy,
        width=w,
        color="#2563eb",
        label="% Delta Gross Fuel Energy (Propane vs NG)",
    )
    ax1.bar(
        [i + w / 2 for i in xs],
        d_hrad,
        width=w,
        color="#ea580c",
        label="% Delta Gas Radiation h_rad (Propane vs NG)",
    )
    ax1.axhline(0.0, color="#334155", linewidth=0.9)
    ax1.set_xticks(xs)
    ax1.set_xticklabels(
        [m.replace("example-", "ex-") for m in mids], rotation=35, ha="right", fontsize=7.6
    )
    ax1.set_ylabel("Propane Shift vs Natural Gas (%)")
    ax1.set_title("11A: Propane vs Natural Gas at Identical Gross BTU Input")
    ax1.set_ylim(min(min(d_energy + d_hrad) * 1.4, -14.5), 1.5)
    ax1.grid(axis="y", linestyle=":", alpha=0.45)

    ax1_r = ax1.twinx()
    ax1_r.plot(
        xs,
        d_cost,
        color="#16a34a",
        marker="D",
        linewidth=1.8,
        label="Firing Cost Ratio (Propane 3.20 USD/gal / NG 1.60 USD/th)",
    )
    ax1_r.set_ylabel("Propane / NG Firing Cost Ratio (x)", color="#16a34a")
    ax1_r.tick_params(axis="y", labelcolor="#16a34a")
    ax1_r.set_ylim(0.0, max(d_cost or [2.5]) * 1.22)
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1_r.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="lower left", fontsize=7.0)

    # Right panel: 11B Wood Species Net HHV Sweep
    s11b = [r for r in ok if r.get("study") == "11B-wood-species-hhv"]
    ax2.axvspan(17.5, 18.8, color="#fef3c7", alpha=0.55, label="Hardwood band (17.5-18.8)")
    ax2.axvspan(19.2, 20.5, color="#dcfce7", alpha=0.55, label="Resinous pine (19.2-20.5)")
    wood_models = ("meaders-groundhog", "olsen-fast-fire", "bidai", "fujiwara-bizen")
    for mid in wood_models:
        sub = sorted(
            [
                r
                for r in s11b
                if r["model_id"] == mid and r.get("wood_burned_kg") and r.get("time_to_target_h")
            ],
            key=lambda r: float(r["hhv_MJ_kg"]),
        )
        if not sub:
            continue
        color = FAMILY_COLORS.get(str(sub[0]["kind"]), "#334155")
        hvs = [float(r["hhv_MJ_kg"]) for r in sub]
        kgs = [float(r["wood_burned_kg"]) for r in sub]
        ax2.plot(hvs, kgs, marker="o", color=color, linewidth=1.9, label=mid)
        t_lo = sub[0]["time_to_target_h"]
        t_hi = sub[-1]["time_to_target_h"]
        lo_off = (6, -15) if mid == "fujiwara-bizen" else (4, 4)
        ax2.annotate(
            f"{kgs[0]:.0f}kg\n({t_lo:.1f}h)",
            (hvs[0], kgs[0]),
            fontsize=6.6,
            xytext=lo_off,
            textcoords="offset points",
        )
        ax2.annotate(
            f"{kgs[-1]:.0f}kg ({t_hi:.1f}h)",
            (hvs[-1], kgs[-1]),
            fontsize=6.6,
            xytext=(-56, -11),
            textcoords="offset points",
        )
    ax2.set_yscale("log")
    ax2.set_xlabel("Oven-Dry Wood Net Heating Value (MJ/kg)")
    ax2.set_ylabel("Dry Wood Consumed to Cone 10 (kg, log scale)")
    ax2.set_title("11B: Wood Species Calorific Value vs Fuel Mass & Climb Time")
    ax2.legend(fontsize=7.0, loc="center left", bbox_to_anchor=(0.01, 0.34), ncols=2)
    ax2.grid(True, which="both", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave11_ng_vs_propane_and_wood_hhv.png", dpi=160)
    plt.close(fig)


def run_wave11() -> int:
    jobs_11a: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []

    direct_gas = (
        "kahler-salt",
        "pnw-hybrid-crossdraft",
        "olsen-crossdraft-36",
        "example-catenary-gas-kiln",
    )
    for mid in direct_gas:
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for fuel in ("natural-gas", "propane"):
            jobs_11a.append(
                (
                    p,
                    {"burners.fuel": fuel},
                    False,
                    {"study": "11A-ng-vs-propane", "fuel": fuel, "variant": fuel},
                )
            )

    updraft_gas = (
        "olsen-50-car",
        "olsen-50-patent",
        "olsen-kit-24",
        "olsen-kit-100",
        "kaneko-car",
    )
    for mid in updraft_gas:
        p_path = RESOLVED_DIR / f"{mid}.yaml"
        base_kiln: Any = build.load(p_path)
        geom = build.kind_of(base_kiln).geometry(base_kiln)
        vol_ft3 = _chamber_volume_m3(str(base_kiln.kind), geom) / FT3_M3
        rate_btu_ft3 = updraft_heat.design_input(base_kiln) / vol_ft3 / BTU_HR
        for fuel in ("natural-gas", "propane"):
            jobs_11a.append(
                (
                    str(p_path),
                    {
                        "burners.fuel": fuel,
                        "burners.firing_rate": f"{rate_btu_ft3:.3f} Btu/hr/ft**3",
                    },
                    False,
                    {"study": "11A-ng-vs-propane", "fuel": fuel, "variant": fuel},
                )
            )

    bowen_path = RESOLVED_DIR / "bowen-mountain.yaml"
    bowen_base: Any = build.load(bowen_path)
    bowen_geom = build.kind_of(bowen_base).geometry(bowen_base)
    bowen_ft3 = _chamber_volume_m3(str(bowen_base.kind), bowen_geom) / FT3_M3
    bowen_rate = crossdraft_heat.design_input(bowen_base) / bowen_ft3 / BTU_HR
    for fuel in ("natural-gas", "propane"):
        jobs_11a.append(
            (
                str(bowen_path),
                {
                    "chamber.backup": "2 in",
                    "chamber.backup_material": "kaowool-blanket-8pcf",
                    "arch.backup": "2 in",
                    "arch.backup_material": "kaowool-blanket-8pcf",
                    "burners.fuel": fuel,
                    "burners.firing_rate": f"{bowen_rate:.3f} Btu/hr/ft**3",
                },
                False,
                {"study": "11A-ng-vs-propane", "fuel": fuel, "variant": f"{fuel}+2in-kaowool"},
            )
        )

    rows_11a = _run_jobs(jobs_11a)
    tariffs_gj = {
        "natural-gas": 1000.0 / 105.5056 * 1.60,
        "propane": 1000.0 / 96.5376 * 3.20,
    }
    for r in rows_11a:
        if r.get("status") != "ok":
            continue
        gross_mj = float(r["gross_energy_MJ"] or 0.0)
        ware_kg = max(float(r["ware_kg"] or 1.0), 1e-6)
        cost = (gross_mj / 1000.0) * tariffs_gj[str(r["fuel"])]
        r["cost_per_firing_usd"] = round(cost, 2)
        r["cost_per_kg_ware_usd"] = round(cost / ware_kg, 4)

    # 11B: Wood species oven-dry HHV sensitivity
    jobs_11b: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []
    hhvs = (17.0, 17.5, 18.0, 18.5, 19.0, 19.5, 20.5)
    for mid in ("meaders-groundhog", "olsen-fast-fire", "bidai", "fujiwara-bizen"):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for hhv in hhvs:
            chg: dict[str, str] = {"fire.heating_value": f"{hhv:.1f} MJ/kg"}
            extra: dict[str, Any] = {
                "study": "11B-wood-species-hhv",
                "hhv_MJ_kg": hhv,
                "variant": f"hhv={hhv:.1f}",
            }
            if mid == "fujiwara-bizen":
                chg["fire.moisture"] = "0.10"
                extra["limit_hours"] = 72.0
            jobs_11b.append((p, chg, False, extra))

    rows_11b = _run_jobs(jobs_11b)
    for r in rows_11b:
        if r.get("status") != "ok" or not r.get("wood_burned_kg"):
            continue
        cost = float(r["wood_burned_kg"]) * (250.0 / 1550.0)
        ware_kg = max(float(r["ware_kg"] or 1.0), 1e-6)
        r["cost_per_firing_usd"] = round(cost, 2)
        r["cost_per_kg_ware_usd"] = round(cost / ware_kg, 4)

    all_rows = rows_11a + rows_11b
    _write_table(all_rows, "wave11_fuel_switching")
    _plot_wave11(all_rows)

    ok_cnt = sum(1 for r in all_rows if r.get("status") == "ok")
    lines = [
        "## Wave 11 — Fuel Switching (Natural Gas vs Propane) & Wood Species HHV Sensitivity",
        "",
        f"- **Evaluated:** {len(all_rows)} cases (`{ok_cnt}` ok)"
        " across 10 gas kilns & 4 wood kilns.",
        "- **Outputs:** `wave11_fuel_switching.csv/.json` and"
        " `plots/wave11_ng_vs_propane_and_wood_hhv.png`.",
        "",
        "### 11A — Natural Gas vs Propane at Equal Gross BTU Input",
        "",
        "| Model | Fuel | T_flame (C) | h_rad (W/m2K) | Draft (Pa) | Climb (h) | Gross (MJ) "
        "| Ware Eff (%) | Cost/Fire ($) | $/kg Ware |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows_11a:
        if r["status"] != "ok":
            lines.append(f"| `{r['model_id']}` | {r['fuel']} | err | - | - | - | - | - | - | - |")
            continue
        d_val = r["draft_surplus_Pa"] if r["draft_surplus_Pa"] is not None else r["draft_lift_Pa"]
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        lines.append(
            f"| `{r['model_id']}` | {r['fuel']} | {r['adiabatic_flame_C']:.0f} "
            f"| {r['h_rad_W_m2K']:.1f} | {d_val if d_val is not None else 0:.2f} | {t_h} "
            f"| {r['gross_energy_MJ'] or 0:.0f} | {r['ware_efficiency_pct'] or 0:.1f}% "
            f"| ${r.get('cost_per_firing_usd', 0):.2f} | ${r.get('cost_per_kg_ware_usd', 0):.3f} |"
        )

    lines.extend(
        [
            "",
            "### 11B — Wood Species Net Heating Value (`17.0..20.5 MJ/kg`)",
            "",
            "| Model | Dry HHV (MJ/kg) | T_flame (C) | Climb (h) | Wood (kg) | Gross (MJ) "
            "| Cost/Fire ($) |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in rows_11b:
        if r["status"] != "ok":
            lines.append(f"| `{r['model_id']}` | {r['hhv_MJ_kg']:.1f} | err | - | - | - | - |")
            continue
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        lines.append(
            f"| `{r['model_id']}` | {r['hhv_MJ_kg']:.1f} | {r['adiabatic_flame_C']:.0f} | {t_h} "
            f"| {r['wood_burned_kg'] or 0:.0f} | {r['gross_energy_MJ'] or 0:.0f} "
            f"| ${r.get('cost_per_firing_usd', 0):.2f} |"
        )
    _append_summary("<!-- START:WAVE11 -->", "\n".join(lines))
    print(f"Wave 11 complete: {ok_cnt}/{len(all_rows)} ok -> {OUT_DIR}")
    return 0


def _wave12_specs() -> dict[str, list[tuple[str, dict[str, str], dict[str, str], float]]]:
    return {
        "skutt-km-1227-3": [
            (
                "Element Power (±20%)",
                {"elements.power": "9216 W"},
                {"elements.power": "13824 W"},
                0.20,
            ),
            (
                "Wall/Lid/Floor (±20%)",
                {"chamber.wall": "2.4 in", "floor.thickness": "2.4 in", "lid.thickness": "2.4 in"},
                {"chamber.wall": "3.6 in", "floor.thickness": "3.6 in", "lid.thickness": "3.6 in"},
                0.20,
            ),
            ("Ware Mass (±20%)", {"load.ware": "80 lb"}, {"load.ware": "120 lb"}, 0.20),
            ("Shelf Mass (±20%)", {"load.shelves": "124 lb"}, {"load.shelves": "186 lb"}, 0.20),
            (
                "Ambient (50-90 F)",
                {"site.ambient": "50 degF"},
                {"site.ambient": "90 degF"},
                20.0 / 70.0,
            ),
        ],
        "example-electric-front-loader": [
            (
                "Element Power (±20%)",
                {"elements.power": "9216 W"},
                {"elements.power": "13824 W"},
                0.20,
            ),
            (
                "IFB Wall/Roof/Door (±20%)",
                {"chamber.wall": "3.6 in", "roof.thickness": "3.6 in", "door.thickness": "3.6 in"},
                {"chamber.wall": "5.4 in", "roof.thickness": "5.4 in", "door.thickness": "5.4 in"},
                0.20,
            ),
            (
                "Kaowool Backup (±20%)",
                {"chamber.backup": "0.8 in", "roof.backup": "0.8 in", "door.backup": "0.8 in"},
                {"chamber.backup": "1.2 in", "roof.backup": "1.2 in", "door.backup": "1.2 in"},
                0.20,
            ),
            ("Ware Mass (±20%)", {"load.ware": "68 lb"}, {"load.ware": "102 lb"}, 0.20),
            (
                "Ambient (50-90 F)",
                {"site.ambient": "50 degF"},
                {"site.ambient": "90 degF"},
                20.0 / 70.0,
            ),
        ],
        "pnw-hybrid-crossdraft": [
            (
                "Firing Rate (±20%)",
                {"burners.firing_rate": "8000 Btu/hr/ft**3"},
                {"burners.firing_rate": "12000 Btu/hr/ft**3"},
                0.20,
            ),
            (
                "Air Ratio (±10%)",
                {"burners.air_ratio": "0.99"},
                {"burners.air_ratio": "1.21"},
                0.10,
            ),
            ("Hot Wall (±20%)", {"chamber.wall": "3.6 in"}, {"chamber.wall": "5.4 in"}, 0.20),
            ("K23 Backup (±20%)", {"chamber.backup": "2.8 in"}, {"chamber.backup": "4.2 in"}, 0.20),
            ("Chimney H (±20%)", {"chimney.height": "6.4 ft"}, {"chimney.height": "9.6 ft"}, 0.20),
            ("Ware Mass (±20%)", {"load.ware": "459.2 lb"}, {"load.ware": "688.8 lb"}, 0.20),
            (
                "Ambient (50-90 F)",
                {"site.ambient": "50 degF"},
                {"site.ambient": "90 degF"},
                20.0 / 70.0,
            ),
        ],
        "example-catenary-gas-kiln": [
            (
                "Burner Input (±20%)",
                {"burners.rating_each": "96000 Btu/hr"},
                {"burners.rating_each": "144000 Btu/hr"},
                0.20,
            ),
            (
                "Air Ratio (±10%)",
                {"burners.air_ratio": "0.99"},
                {"burners.air_ratio": "1.21"},
                0.10,
            ),
            ("Arch Thick (±20%)", {"arch.thickness": "3.6 in"}, {"arch.thickness": "5.4 in"}, 0.20),
            ("Arch Kaowool (±20%)", {"arch.backup": "1.6 in"}, {"arch.backup": "2.4 in"}, 0.20),
            ("Chimney H (±20%)", {"chimney.height": "8 ft"}, {"chimney.height": "12 ft"}, 0.20),
            ("Ware Mass (±20%)", {"load.ware": "144 lb"}, {"load.ware": "216 lb"}, 0.20),
            (
                "Ambient (50-90 F)",
                {"site.ambient": "50 degF"},
                {"site.ambient": "90 degF"},
                20.0 / 70.0,
            ),
        ],
        "meaders-groundhog": [
            ("Wood Moist (±20%)", {"fire.moisture": "0.144"}, {"fire.moisture": "0.216"}, 0.20),
            (
                "Wood HHV (±10%)",
                {"fire.heating_value": "16.65 MJ/kg"},
                {"fire.heating_value": "20.35 MJ/kg"},
                0.10,
            ),
            ("Clear Air (±10%)", {"fire.air_ratio": "1.08"}, {"fire.air_ratio": "1.32"}, 0.10),
            (
                "Reducing Air (±10%)",
                {"fire.reducing_ratio": "0.81"},
                {"fire.reducing_ratio": "0.99"},
                0.10,
            ),
            ("Vault Thick (±20%)", {"chamber.vault": "3.6 in"}, {"chamber.vault": "5.4 in"}, 0.20),
            ("Chimney H (±20%)", {"chimney.height": "6.4 ft"}, {"chimney.height": "9.6 ft"}, 0.20),
            ("Ware Mass (±20%)", {"load.ware": "472 lb"}, {"load.ware": "708 lb"}, 0.20),
            (
                "Ambient (50-90 F)",
                {"site.ambient": "50 degF"},
                {"site.ambient": "90 degF"},
                20.0 / 70.0,
            ),
        ],
        "olsen-fast-fire": [
            ("Wood Moist (±20%)", {"fire.moisture": "0.096"}, {"fire.moisture": "0.144"}, 0.20),
            (
                "Wood HHV (±10%)",
                {"fire.heating_value": "16.65 MJ/kg"},
                {"fire.heating_value": "20.35 MJ/kg"},
                0.10,
            ),
            ("Clear Air (±10%)", {"fire.air_ratio": "1.08"}, {"fire.air_ratio": "1.32"}, 0.10),
            (
                "Reducing Air (±10%)",
                {"fire.reducing_ratio": "0.81"},
                {"fire.reducing_ratio": "0.99"},
                0.10,
            ),
            (
                "Chimney H (±14.3%)",
                {"chimney.height": "12 ft"},
                {"chimney.height": "16 ft"},
                2.0 / 14.0,
            ),
            ("Ware Mass (±20%)", {"load.ware": "111.2 lb"}, {"load.ware": "166.8 lb"}, 0.20),
            (
                "Ambient (50-90 F)",
                {"site.ambient": "50 degF"},
                {"site.ambient": "90 degF"},
                20.0 / 70.0,
            ),
        ],
    }


def _plot_wave12(tornado_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    specs_order = list(_wave12_specs().keys())
    fig, axes = plt.subplots(2, 3, figsize=(16.0, 9.2), constrained_layout=True)

    for ax, mid in zip(axes.flat, specs_order, strict=True):
        sub = [
            r for r in tornado_rows if r["model_id"] == mid and r.get("energy_low_pct") is not None
        ]
        sub.sort(key=lambda r: float(r["energy_swing_pct"]), reverse=False)
        if not sub:
            ax.set_title(f"{mid} (no data)")
            continue
        ys = list(range(len(sub)))
        lows = [float(r["energy_low_pct"]) for r in sub]
        highs = [float(r["energy_high_pct"]) for r in sub]
        labels = [str(r["lever"]) for r in sub]

        ax.barh(ys, lows, height=0.62, color="#2563eb", alpha=0.88, label="Low param (-step)")
        ax.barh(ys, highs, height=0.62, color="#ea580c", alpha=0.88, label="High param (+step)")
        ax.axvline(0.0, color="#1e293b", linewidth=1.0)
        ax.set_yticks(ys)
        ax.set_yticklabels(labels, fontsize=7.6)
        ax.set_xlabel("% Change in Gross Firing Energy")
        ax.set_title(f"{mid} ({sub[0]['kind']})", fontsize=9.8)
        ax.grid(axis="x", linestyle=":", alpha=0.45)

        x_span = max(max(abs(v) for v in lows + highs), 5.0)
        ax.set_xlim(-x_span * 1.28, x_span * 1.48)
        for idx, r in enumerate(sub):
            x_edge = max(float(r["energy_low_pct"]), float(r["energy_high_pct"]), 0.0)
            ax.text(
                x_edge + x_span * 0.04,
                idx,
                f"e={r['energy_elasticity']:+.2f}",
                va="center",
                fontsize=7.0,
                color="#334155",
            )

    axes[0, 0].legend(loc="lower right", fontsize=7.5)
    fig.suptitle(
        "Wave 12 — Normalized Parametric Tornado Sensitivity of Firing Energy (Real Solvers)",
        fontsize=12.5,
    )
    fig.savefig(PLOTS_DIR / "wave12_sensitivity_tornado.png", dpi=160)
    plt.close(fig)


def run_wave12() -> int:
    specs = _wave12_specs()
    jobs: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []
    for mid, levers in specs.items():
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        jobs.append(
            (p, None, False, {"study": "12-tornado", "lever": "BASE", "side": "base", "frac": 1.0})
        )
        for lever_name, chg_lo, chg_hi, frac in levers:
            jobs.append(
                (
                    p,
                    chg_lo,
                    False,
                    {"study": "12-tornado", "lever": lever_name, "side": "low", "frac": frac},
                )
            )
            jobs.append(
                (
                    p,
                    chg_hi,
                    False,
                    {"study": "12-tornado", "lever": lever_name, "side": "high", "frac": frac},
                )
            )

    raw_rows = _run_jobs(jobs)
    _write_table(raw_rows, "wave12_sensitivity_raw")

    by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    bases: dict[str, dict[str, Any]] = {}
    for r in raw_rows:
        mid = str(r["model_id"])
        if r["side"] == "base":
            bases[mid] = r
        else:
            by_key[(mid, str(r["lever"]), str(r["side"]))] = r

    tornado_rows: list[dict[str, Any]] = []
    for mid, levers in specs.items():
        base_r = bases[mid]
        e_base = float(base_r["gross_energy_MJ"] or 0.0)
        t_base = float(base_r["time_to_target_h"] or 0.0)
        for lever_name, _, _, frac in levers:
            lo_r = by_key.get((mid, lever_name, "low"))
            hi_r = by_key.get((mid, lever_name, "high"))
            trow: dict[str, Any] = {
                "model_id": mid,
                "kind": base_r.get("kind"),
                "lever": lever_name,
                "step_frac": round(frac, 4),
                "base_energy_MJ": round(e_base, 2),
                "base_time_h": round(t_base, 3),
                "status": "ok",
            }
            if (
                not lo_r
                or not hi_r
                or lo_r.get("status") != "ok"
                or hi_r.get("status") != "ok"
                or not lo_r.get("gross_energy_MJ")
                or not hi_r.get("gross_energy_MJ")
                or e_base <= 0
            ):
                trow["status"] = "error"
                trow["error"] = (lo_r or {}).get("error") or (hi_r or {}).get("error") or "missing"
                tornado_rows.append(trow)
                continue

            e_lo = float(lo_r["gross_energy_MJ"])
            e_hi = float(hi_r["gross_energy_MJ"])
            e_lo_pct = 100.0 * (e_lo - e_base) / e_base
            e_hi_pct = 100.0 * (e_hi - e_base) / e_base
            e_swing = 100.0 * abs(e_hi - e_lo) / e_base
            e_elast = ((e_hi - e_lo) / (2.0 * e_base)) / frac

            t_lo = lo_r.get("time_to_target_h")
            t_hi = hi_r.get("time_to_target_h")
            if t_base > 0 and t_lo is not None and t_hi is not None:
                t_lo_pct = round(100.0 * (float(t_lo) - t_base) / t_base, 2)
                t_hi_pct = round(100.0 * (float(t_hi) - t_base) / t_base, 2)
                t_swing = round(100.0 * abs(float(t_hi) - float(t_lo)) / t_base, 2)
                t_elast = round(((float(t_hi) - float(t_lo)) / (2.0 * t_base)) / frac, 3)
            else:
                t_lo_pct = t_hi_pct = t_swing = t_elast = None

            trow.update(
                {
                    "low_energy_MJ": round(e_lo, 2),
                    "high_energy_MJ": round(e_hi, 2),
                    "energy_low_pct": round(e_lo_pct, 2),
                    "energy_high_pct": round(e_hi_pct, 2),
                    "energy_swing_pct": round(e_swing, 2),
                    "energy_elasticity": round(e_elast, 3),
                    "time_low_pct": t_lo_pct,
                    "time_high_pct": t_hi_pct,
                    "time_swing_pct": t_swing,
                    "time_elasticity": t_elast,
                }
            )
            tornado_rows.append(trow)

    tornado_rows.sort(key=lambda r: (str(r["model_id"]), -float(r.get("energy_swing_pct") or -1.0)))
    _write_table(tornado_rows, "wave12_sensitivity_tornado")
    _plot_wave12(tornado_rows)
    _write_design_rules()

    ok_raw = sum(1 for r in raw_rows if r.get("status") == "ok")
    lines = [
        "## Wave 12 — Normalized OAT Parametric Tornado Sensitivity (6 Kiln Families)",
        "",
        f"- **Evaluated:** {len(raw_rows)} real-solver runs (`{ok_raw}` ok) across"
        f" {len(tornado_rows)} OAT lever pairs.",
        "- **Outputs:** `wave12_sensitivity_raw.csv/.json`, `wave12_sensitivity_tornado.csv/.json`,"
        " `plots/wave12_sensitivity_tornado.png`, and updated `DESIGN_RULES.md`.",
        "",
        "| Model | Lever | Step | Energy Low/High (%) | Swing (%) | e_Energy | Climb Low/High (%) "
        "| e_Climb |",
        "|---|---|---:|---|---:|---:|---|---:|",
    ]
    for r in tornado_rows:
        if r.get("status") != "ok":
            lines.append(
                f"| `{r['model_id']}` | {r['lever']} | ±{r['step_frac'] * 100:.0f}%"
                " | err | - | - | - | - |"
            )
            continue
        t_pair = (
            f"{r['time_low_pct']:+.1f}% / {r['time_high_pct']:+.1f}%"
            if r["time_low_pct"] is not None
            else "-"
        )
        t_el = f"{r['time_elasticity']:+.2f}" if r["time_elasticity"] is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | {r['lever']} | ±{r['step_frac'] * 100:.1f}% "
            f"| {r['energy_low_pct']:+.1f}% / {r['energy_high_pct']:+.1f}% "
            f"| {r['energy_swing_pct']:.1f}% | {r['energy_elasticity']:+.2f} "
            f"| {t_pair} | {t_el} |"
        )
    _append_summary("<!-- START:WAVE12 -->", "\n".join(lines))
    print(f"Wave 12 complete: {ok_raw}/{len(raw_rows)} raw ok -> {OUT_DIR}")
    return 0


def _wave13_job(spec: tuple[str, dict[str, str] | None, float | None]) -> dict[str, Any]:
    mid, changes, lim_h = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "model_id": mid,
        "changes": json.dumps(changes or {}, sort_keys=True),
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.varied(p, changes, basis="wave13-cooldown")
        k_kind = str(kiln.kind)
        kind = build.kind_of(kiln)
        firing_obj = (
            bizen_heat.fire(kiln, limit_hours=lim_h)
            if (lim_h is not None and k_kind == "bizen")
            else kind.fire(kiln)
        )
        pts = firing_obj.points
        regs, inside_charges = _regions_and_inside(kiln)
        held = firing.charge(kiln.load)
        ambient = float(kiln.site.ambient.kelvin())
        walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]

        if k_kind in ("groundhog", "climbing", "bizen"):
            air_idx = [i for i, r in enumerate(regs) if "floor" not in r.name.lower()]
        else:
            air_idx = list(range(len(regs)))
        if not air_idx:
            air_idx = list(range(len(regs)))

        for prev, cur in itertools.pairwise(pts):
            dt = float(cur.time - prev.time)
            t_c = float(cur.chamber)
            for w in walls:
                step_fn = w.prepare(dt)
                res = step_fn(t_c)
                w.commit(t_c, res.surface)

        peak_k = float(pts[-1].chamber)
        fire_time_h = float(pts[-1].time) / 3600.0
        skin_shutoff_c = max(walls[i].t_surface for i in air_idx) - 273.15
        stored_shutoff_mj = (
            sum(w.stored_energy(ambient) for w in walls)
            + held.taken(ambient, peak_k)
            + sum(c.taken(ambient, peak_k) for c in inside_charges)
        ) / 1e6

        dt_cool = 300.0  # 5-min implicit cooldown steps
        max_cool_h = 240.0
        steps = round(max_cool_h * 3600.0 / dt_cool)
        before = peak_k
        cool_pts: list[tuple[float, float, float]] = [(0.0, peak_k - 273.15, skin_shutoff_c)]
        traj: list[dict[str, float]] = [
            {
                "cool_h": 0.0,
                "chamber_C": round(peak_k - 273.15, 1),
                "max_air_skin_C": round(skin_shutoff_c, 1),
                "dT_dt_C_h": 0.0,
            }
        ]
        peak_skin_c = skin_shutoff_c
        t_peak_skin_h = 0.0

        for step in range(1, steps + 1):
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
            high = max(before, max(float(w.temperatures.max()) for w in walls)) + 10.0
            while balance(high) > 0.0 and high < 3000.0:
                high += 50.0
            if balance(low) <= 0.0:
                chamber = ambient
            else:
                chamber_val = brentq(balance, low, high, xtol=1e-8)
                assert isinstance(chamber_val, float)
                chamber = chamber_val

            outcomes = [fn(chamber) for fn in results]
            for w, out_res in zip(walls, outcomes, strict=True):
                w.commit(chamber, out_res.surface)

            cool_h = step * dt_cool / 3600.0
            cham_c = chamber - 273.15
            air_skin_c = max(outcomes[i].surface for i in air_idx) - 273.15
            rate_c_h = (chamber - before) / (dt_cool / 3600.0)
            if air_skin_c > peak_skin_c:
                peak_skin_c = air_skin_c
                t_peak_skin_h = cool_h
            cool_pts.append((cool_h, cham_c, air_skin_c))
            before = chamber

            if (step <= 72 and step % 3 == 0) or step % 12 == 0 or cham_c <= 60.0:
                traj.append(
                    {
                        "cool_h": round(cool_h, 3),
                        "chamber_C": round(cham_c, 1),
                        "max_air_skin_C": round(air_skin_c, 1),
                        "dT_dt_C_h": round(rate_c_h, 2),
                    }
                )
            if cham_c <= 60.0:
                break

        def _down_cross(target_c: float) -> tuple[float | None, float | None]:
            for (t0, c0, _), (t1, c1, _) in itertools.pairwise(cool_pts):
                if c1 <= target_c < c0:
                    frac = (c0 - target_c) / max(c0 - c1, 1e-9)
                    t_cross = t0 + frac * (t1 - t0)
                    mag_rate = (c0 - c1) / max(t1 - t0, 1e-6)
                    return round(t_cross, 2), round(mag_rate, 1)
            return None, None

        t950, _ = _down_cross(950.0)
        t750, _ = _down_cross(750.0)
        rate_950_750 = (
            round(200.0 / (t750 - t950), 1)
            if (t950 is not None and t750 is not None and t750 > t950)
            else None
        )
        t573, rate_573 = _down_cross(573.0)
        _, rate_226 = _down_cross(226.0)
        t150, _ = _down_cross(150.0)
        t90, _ = _down_cross(90.0)
        turn_h = round(fire_time_h + t90, 2) if t90 is not None else None
        per_wk = round(168.0 / turn_h, 2) if turn_h is not None else None

        row.update(
            {
                "kind": k_kind,
                "reached": bool(firing_obj.reached),
                "fire_time_h": round(fire_time_h, 2),
                "peak_chamber_C": round(peak_k - 273.15, 1),
                "stored_shutoff_MJ": round(stored_shutoff_mj, 1),
                "skin_at_shutoff_C": round(skin_shutoff_c, 1),
                "post_shutoff_peak_skin_C": round(peak_skin_c, 1),
                "skin_soak_rise_C": round(peak_skin_c - skin_shutoff_c, 1),
                "time_to_peak_skin_h": round(t_peak_skin_h, 2),
                "cool_rate_950_750_C_h": rate_950_750,
                "cool_to_573C_h": t573,
                "cool_rate_at_573C_C_h": rate_573,
                "cool_rate_at_226C_C_h": rate_226,
                "cool_to_150C_h": t150,
                "cool_to_90C_h": t90,
                "total_turnaround_h": turn_h,
                "max_firings_per_week": per_wk,
                "trajectory": traj,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:160]}"
    return row


def _plot_wave13(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]

    # Plot 1: Sealed cooldown curves & post-shutoff exterior skin soak-through
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 6.2), constrained_layout=True)
    for r in ok:
        traj = r.get("trajectory") or []
        if not traj:
            continue
        color = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        ts = [max(0.08, float(pt["cool_h"])) for pt in traj]
        cs = [float(pt["chamber_C"]) for pt in traj]
        ax1.plot(ts, cs, color=color, linewidth=1.6, alpha=0.88, label=str(r["model_id"]))
    for tc, lbl, col in (
        (950, "950 C glaze top", "#94a3b8"),
        (750, "750 C crystal zone", "#94a3b8"),
        (573, "573 C quartz inv.", "#dc2626"),
        (226, "226 C cristobalite", "#f59e0b"),
        (90, "90 C unload target", "#16a34a"),
    ):
        ax1.axhline(tc, color=col, linestyle="--", linewidth=0.95)
        ax1.text(0.09, tc + 16, lbl, fontsize=6.6, color=col)
    ax1.set_xscale("log")
    ax1.set_xlabel("Sealed Cooldown Time Since Shutoff (h, log scale)")
    ax1.set_ylabel("Chamber Temperature (C)")
    ax1.set_title("Wave 13A: Exact TransientWall Passive Cooldown Curves")
    ax1.legend(fontsize=6.5, loc="upper right", ncols=2)
    ax1.grid(True, which="both", linestyle=":", alpha=0.4)

    soak_mids = {
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "olsen-fast-fire",
        "meaders-groundhog",
        "bidai",
    }
    for r in ok:
        if str(r["model_id"]) not in soak_mids:
            continue
        traj = r.get("trajectory") or []
        color = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        ts = [max(0.08, float(pt["cool_h"])) for pt in traj]
        sk = [float(pt["max_air_skin_C"]) for pt in traj]
        rise = float(r.get("skin_soak_rise_C") or 0.0)
        lbl = f"{r['model_id']} (+{rise:.0f}C)" if rise > 0.5 else str(r["model_id"])
        ax2.plot(ts, sk, color=color, linewidth=1.8, label=lbl)
    ax2.set_xscale("log")
    ax2.set_xlabel("Sealed Cooldown Time Since Shutoff (h, log scale)")
    ax2.set_ylabel("Peak Exposed-Air Exterior Skin Temp (C)")
    ax2.set_title("Wave 13B: Post-Shutoff Exterior Heat-Wave Soak-Through")
    ax2.legend(fontsize=7.0, loc="upper right")
    ax2.grid(True, which="both", linestyle=":", alpha=0.4)
    fig.savefig(PLOTS_DIR / "wave13_cooldown_curves_and_skin_soak.png", dpi=160)
    plt.close(fig)

    # Plot 2: Studio turnaround stacked bars & glaze/quartz cooling rate map
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 6.4), constrained_layout=True)
    turn_rows = sorted(
        [r for r in ok if r.get("total_turnaround_h") is not None],
        key=lambda r: float(r["total_turnaround_h"]),
    )
    ys = list(range(len(turn_rows)))
    f_hs = [float(r["fire_time_h"]) for r in turn_rows]
    c_hs = [float(r["cool_to_90C_h"]) for r in turn_rows]
    ax1.barh(ys, f_hs, color="#ea580c", alpha=0.9, label="Heat-Up Firing Time (h)")
    ax1.barh(ys, c_hs, left=f_hs, color="#2563eb", alpha=0.88, label="Sealed Cool to 90 C (h)")
    ax1.set_yticks(ys)
    ax1.set_yticklabels([str(r["model_id"]) for r in turn_rows], fontsize=7.6)
    ax1.set_xlabel("Full Fire + Cool-to-90C Studio Turnaround (h)")
    ax1.set_title("Studio Turnaround Cycle & Maximum Weekly Firings")
    max_t = max((float(r["total_turnaround_h"]) for r in turn_rows), default=100.0)
    ax1.set_xlim(0.0, max_t * 1.24)
    for idx, r in enumerate(turn_rows):
        tot = float(r["total_turnaround_h"])
        wk = float(r["max_firings_per_week"] or 0.0)
        ax1.text(tot + max_t * 0.015, idx, f"{tot:.1f}h ({wk:.1f}/wk)", va="center", fontsize=6.8)
    ax1.legend(fontsize=7.4, loc="lower right")
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    rate_rows = [
        r
        for r in ok
        if r.get("cool_rate_950_750_C_h") is not None and r.get("cool_rate_at_573C_C_h") is not None
    ]
    custom_off = {
        "ex-catenary-gas-kiln": (2, -11),
        "bidai": (-24, 8),
        "olsen-50-car": (7, -2),
        "olsen-50-patent": (7, 6),
        "meaders-groundhog": (-44, -12),
        "olsen-fast-fire": (-42, 7),
        "skutt-km-1227-3": (-44, 6),
        "kaneko-car": (6, 4),
        "fujiwara-bizen": (-18, 8),
    }
    for r in rate_rows:
        color = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        xv = float(r["cool_rate_950_750_C_h"])
        yv = float(r["cool_rate_at_573C_C_h"])
        ax2.scatter(xv, yv, color=color, s=65, alpha=0.9)
        short = str(r["model_id"]).replace("example-", "ex-")
        ax2.annotate(
            short,
            (xv, yv),
            fontsize=6.7,
            xytext=custom_off.get(short, (6, 4)),
            textcoords="offset points",
        )
    ax2.axhline(100.0, color="#dc2626", linestyle="--", linewidth=1.1, label="100 C/h quartz limit")
    ax2.set_xlabel("Glaze Zone Cooling Rate 950 -> 750 C (C/h)")
    ax2.set_ylabel("Cooling Rate Through 573 C Quartz Inversion (C/h)")
    ax2.set_title("Passive Cooling Speed: Matte Glaze Window vs 573 C Dunting Risk")
    ax2.legend(fontsize=7.4, loc="upper left")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave13_turnaround_and_dunting_rates.png", dpi=160)
    plt.close(fig)


def run_wave13() -> int:
    specs: list[tuple[str, dict[str, str] | None, float | None]] = [
        ("skutt-km-1227-3", None, None),
        ("example-electric-front-loader", None, None),
        ("electric-car-45", None, None),
        ("kahler-salt", None, None),
        ("olsen-kit-24", None, None),
        ("olsen-50-patent", None, None),
        ("olsen-50-car", None, None),
        ("kaneko-car", None, None),
        ("pnw-hybrid-crossdraft", None, None),
        (
            "bowen-mountain",
            {
                "chamber.backup": "2 in",
                "chamber.backup_material": "kaowool-blanket-8pcf",
                "arch.backup": "2 in",
                "arch.backup_material": "kaowool-blanket-8pcf",
            },
            None,
        ),
        ("example-catenary-gas-kiln", None, None),
        ("meaders-groundhog", None, None),
        ("olsen-fast-fire", None, None),
        ("bidai", None, None),
        ("fujiwara-bizen", {"fire.moisture": "0.05"}, 60.0),
    ]
    workers = max(1, min(len(specs), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        full_rows = list(pool.map(_wave13_job, specs))

    traj_payload = {
        str(r["model_id"]): r.get("trajectory", []) for r in full_rows if r.get("status") == "ok"
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "wave13_cooldown_trajectories.json").write_text(
        json.dumps(traj_payload, indent=1), encoding="utf-8"
    )
    summary_rows = [{k: v for k, v in r.items() if k != "trajectory"} for r in full_rows]
    _write_table(summary_rows, "wave13_cooldown_turnaround")
    _plot_wave13(full_rows)

    ok_cnt = sum(1 for r in summary_rows if r.get("status") == "ok")
    lines = [
        "## Wave 13 — Exact TransientWall Passive Cooldown, Skin Soak-Through & Turnaround",
        "",
        f"- **Evaluated:** {len(summary_rows)} kilns (`{ok_cnt}` ok) via exact finite-volume"
        " `TransientWall` cooldown to `<= 60 C` (240h horizon).",
        "- **Outputs:** `wave13_cooldown_turnaround.csv/.json`,"
        " `wave13_cooldown_trajectories.json`, and 2 plots.",
        "",
        "| Model | Kind | Fire (h) | Stored (MJ) | Skin Off->Peak (C) | 950-750 (C/h) "
        "| @573C (C/h) | @226C (C/h) | Cool 90C (h) | Turn (h) | /wk |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | err | - | - | - | - | - | - | - | - | - |")
            continue
        skin_str = (
            f"{r['skin_at_shutoff_C']:.1f}->{r['post_shutoff_peak_skin_C']:.1f}"
            f" (+{r['skin_soak_rise_C']:.1f})"
        )
        c90 = f"{r['cool_to_90C_h']:.1f}" if r["cool_to_90C_h"] is not None else ">240"
        trn = f"{r['total_turnaround_h']:.1f}" if r["total_turnaround_h"] is not None else ">240"
        wk = f"{r['max_firings_per_week']:.1f}" if r["max_firings_per_week"] is not None else "-"
        r_gl = f"{r['cool_rate_950_750_C_h']:.1f}" if r["cool_rate_950_750_C_h"] else "-"
        r_q = f"{r['cool_rate_at_573C_C_h']:.1f}" if r["cool_rate_at_573C_C_h"] else "-"
        r_c = f"{r['cool_rate_at_226C_C_h']:.1f}" if r["cool_rate_at_226C_C_h"] else "-"
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} | {r['fire_time_h']:.2f} "
            f"| {r['stored_shutoff_MJ']:.0f} | {skin_str} | {r_gl} | {r_q} | {r_c} "
            f"| {c90} | {trn} | {wk} |"
        )
    _append_summary("<!-- START:WAVE13 -->", "\n".join(lines))
    print(f"Wave 13 complete: {ok_cnt}/{len(summary_rows)} ok -> {OUT_DIR}")
    return 0


def _mark_pareto(rows: list[dict[str, Any]]) -> None:
    """Flag Pareto-optimal points minimizing (cost_per_kg_ware_usd, time_to_target_h)."""
    feas = [
        r
        for r in rows
        if r.get("feasible")
        and r.get("cost_per_kg_ware_usd") is not None
        and r.get("time_to_target_h") is not None
    ]
    for r in rows:
        r["is_pareto_optimal"] = False
    for r in feas:
        c_i = float(r["cost_per_kg_ware_usd"])
        t_i = float(r["time_to_target_h"])
        dominated = any(
            (
                float(o["cost_per_kg_ware_usd"]) <= c_i + 1e-9
                and float(o["time_to_target_h"]) <= t_i + 1e-9
                and (
                    float(o["cost_per_kg_ware_usd"]) < c_i - 1e-9
                    or float(o["time_to_target_h"]) < t_i - 1e-9
                )
            )
            for o in feas
        )
        r["is_pareto_optimal"] = not dominated


def _plot_wave14(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    panels = (
        ("14A-skutt-grid", "14A: Skutt KM-1227-3 (Wall in x Power kW)", "Wall Thickness (in)"),
        ("14B-pnw-grid", "14B: PNW Cross-Draft (K23 Backup in x Rate)", "K23 Backup (in)"),
        ("14C-catenary-grid", "14C: Catenary Gas (Kaowool in x Burner BTU)", "Arch Kaowool (in)"),
        (
            "14D-fastfire-grid",
            "14D: Olsen Fast-Fire (Moisture x Chimney ft)",
            "Wood Moisture (frac)",
        ),
    )
    fig, axes = plt.subplots(2, 2, figsize=(15.2, 9.6), constrained_layout=True)

    for ax, (study_id, title, cbar_lbl) in zip(axes.flat, panels, strict=True):
        sub = [r for r in rows if r.get("study") == study_id and r.get("status") == "ok"]
        infeas = [
            r
            for r in sub
            if not r.get("feasible")
            and r.get("time_to_target_h") is not None
            and r.get("cost_per_kg_ware_usd") is not None
        ]
        feas = [
            r
            for r in sub
            if r.get("feasible")
            and r.get("time_to_target_h") is not None
            and r.get("cost_per_kg_ware_usd") is not None
        ]
        if infeas:
            ax.scatter(
                [float(r["time_to_target_h"]) for r in infeas],
                [float(r["cost_per_kg_ware_usd"]) for r in infeas],
                marker="x",
                color="#94a3b8",
                s=45,
                label="Infeasible / Constraint Violated",
            )
        if feas:
            p1s = [float(r["param1_val"]) for r in feas]
            p2s = [float(r["param2_val"]) for r in feas]
            p2_min, p2_span = min(p2s), max(max(p2s) - min(p2s), 1e-9)
            sizes = [42.0 + 110.0 * ((v - p2_min) / p2_span) for v in p2s]
            sc = ax.scatter(
                [float(r["time_to_target_h"]) for r in feas],
                [float(r["cost_per_kg_ware_usd"]) for r in feas],
                c=p1s,
                s=sizes,
                cmap="viridis",
                edgecolors="#1e293b",
                linewidths=0.6,
                alpha=0.9,
                label="Feasible Design (size=param2)",
            )
            cbar = fig.colorbar(sc, ax=ax, pad=0.02)
            cbar.set_label(cbar_lbl, fontsize=7.6)

        pareto = sorted(
            [r for r in feas if r.get("is_pareto_optimal")],
            key=lambda r: float(r["time_to_target_h"]),
        )
        if pareto:
            px = [float(r["time_to_target_h"]) for r in pareto]
            py = [float(r["cost_per_kg_ware_usd"]) for r in pareto]
            ax.plot(px, py, color="#dc2626", linewidth=2.2, label="Pareto Frontier")
            to_label = (
                [pareto[0]]
                if (max(px) - min(px) < 0.05 and max(py) - min(py) < 0.005)
                else [pareto[0], pareto[-1]]
            )
            for idx, r in enumerate(to_label):
                ax.annotate(
                    str(r["variant"]),
                    (float(r["time_to_target_h"]), float(r["cost_per_kg_ware_usd"])),
                    fontsize=7.0,
                    color="#991b1b",
                    xytext=(14, -4 if idx == 0 else 8),
                    textcoords="offset points",
                    arrowprops={"arrowstyle": "-", "color": "#991b1b", "lw": 0.7},
                )

        stock = next((r for r in sub if r.get("is_stock")), None)
        if stock and stock.get("time_to_target_h") is not None:
            ax.scatter(
                [float(stock["time_to_target_h"])],
                [float(stock["cost_per_kg_ware_usd"])],
                marker="*",
                s=190,
                color="#facc15",
                edgecolors="#0f172a",
                linewidths=0.9,
                zorder=6,
                label="Stock Baseline",
            )

        ax.set_xlabel("Time to Target Temperature (h)")
        ax.set_ylabel("Fuel / Electricity Cost per kg Ware (USD/kg)")
        ax.set_title(title, fontsize=10.2)
        ax.legend(fontsize=7.0, loc="upper right")
        ax.grid(True, linestyle=":", alpha=0.45)

    fig.suptitle(
        "Wave 14 — Coupled 2D Real-Solver Multi-Objective Pareto Frontiers (Cost vs Speed)",
        fontsize=12.5,
    )
    fig.savefig(PLOTS_DIR / "wave14_pareto_frontiers.png", dpi=160)
    plt.close(fig)


def run_wave14() -> int:
    jobs: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []

    # 14A: skutt-km-1227-3 (5 x 5 = 25)
    sk_p = str(RESOLVED_DIR / "skutt-km-1227-3.yaml")
    for w_in in (2.0, 2.5, 3.0, 3.5, 4.5):
        for p_w in (8000, 9500, 11520, 13000, 14500):
            jobs.append(
                (
                    sk_p,
                    {
                        "chamber.wall": f"{w_in:g} in",
                        "floor.thickness": f"{w_in:g} in",
                        "lid.thickness": f"{w_in:g} in",
                        "elements.power": f"{p_w} W",
                    },
                    False,
                    {
                        "study": "14A-skutt-grid",
                        "variant": f"w={w_in:g}in/{p_w / 1000:.2g}kW",
                        "param1_val": float(w_in),
                        "param2_val": float(p_w),
                        "is_stock": (w_in == 3.0 and p_w == 11520),
                        "tariff_type": "electric",
                    },
                )
            )

    # 14B: pnw-hybrid-crossdraft (5 x 5 = 25)
    pnw_p = str(RESOLVED_DIR / "pnw-hybrid-crossdraft.yaml")
    for b_in in (0.0, 1.5, 2.5, 3.5, 4.5):
        for r_btu in (7000, 8500, 10000, 12000, 14000):
            jobs.append(
                (
                    pnw_p,
                    {
                        "chamber.backup": f"{b_in:g} in",
                        "chamber.backup_material": "ifb-k23",
                        "burners.firing_rate": f"{r_btu} Btu/hr/ft**3",
                    },
                    False,
                    {
                        "study": "14B-pnw-grid",
                        "variant": f"k23={b_in:g}in/{r_btu // 1000}k",
                        "param1_val": float(b_in),
                        "param2_val": float(r_btu),
                        "is_stock": (b_in == 3.5 and r_btu == 10000),
                        "tariff_type": "propane",
                    },
                )
            )

    # 14C: example-catenary-gas-kiln (5 x 5 = 25)
    cat_p = str(RESOLVED_DIR / "example-catenary-gas-kiln.yaml")
    for k_in in (0.0, 1.0, 2.0, 3.0, 4.0):
        for b_each in (80000, 100000, 120000, 145000, 170000):
            jobs.append(
                (
                    cat_p,
                    {
                        "arch.backup": f"{k_in:g} in",
                        "burners.rating_each": f"{b_each} Btu/hr",
                    },
                    False,
                    {
                        "study": "14C-catenary-grid",
                        "variant": f"kw={k_in:g}in/2x{b_each // 1000}k",
                        "param1_val": float(k_in),
                        "param2_val": float(b_each),
                        "is_stock": (k_in == 2.0 and b_each == 120000),
                        "tariff_type": "propane",
                    },
                )
            )

    # 14D: olsen-fast-fire (5 x 5 = 25)
    ff_p = str(RESOLVED_DIR / "olsen-fast-fire.yaml")
    for mc in (0.06, 0.12, 0.18, 0.24, 0.30):
        for ch_ft in (10, 14, 18, 22, 26):
            jobs.append(
                (
                    ff_p,
                    {"fire.moisture": f"{mc:.2f}", "chimney.height": f"{ch_ft} ft"},
                    False,
                    {
                        "study": "14D-fastfire-grid",
                        "variant": f"mc={round(mc * 100)}%/ch={ch_ft}ft",
                        "param1_val": float(mc),
                        "param2_val": float(ch_ft),
                        "is_stock": (mc == 0.12 and ch_ft == 14),
                        "tariff_type": "wood",
                    },
                )
            )

    rows = _run_jobs(jobs)
    tariffs_gj = {
        "electric": 1e3 / 3600.0 * 0.16 * 1e3,
        "propane": 1000.0 / 96.5376 * 3.20,
    }
    by_study: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by_study.setdefault(str(r["study"]), []).append(r)
        if r.get("status") != "ok":
            r["feasible"] = False
            continue
        t_type = str(r["tariff_type"])
        ware_kg = max(float(r["ware_kg"] or 1.0), 1e-6)
        if t_type == "wood" and r.get("wood_burned_kg"):
            cost = float(r["wood_burned_kg"]) * (250.0 / 1550.0)
        else:
            cost = (float(r["gross_energy_MJ"] or 0.0) / 1000.0) * tariffs_gj[t_type]
        r["cost_per_firing_usd"] = round(cost, 2)
        r["cost_per_kg_ware_usd"] = round(cost / ware_kg, 4)

        reached = bool(r.get("reached"))
        st = str(r["study"])
        if st == "14A-skutt-grid":
            r["feasible"] = reached and float(r["surface_load_W_in2"] or 99.0) <= 14.0
        elif st in ("14B-pnw-grid", "14C-catenary-grid"):
            r["feasible"] = reached and float(r["draft_surplus_Pa"] or -99.0) >= 2.0
        else:
            r["feasible"] = reached

    for srows in by_study.values():
        _mark_pareto(srows)

    _write_table(rows, "wave14_pareto_grids")
    _plot_wave14(rows)
    _write_design_rules()

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    feas_cnt = sum(1 for r in rows if r.get("feasible"))
    pareto_rows = [r for r in rows if r.get("is_pareto_optimal")]
    lines = [
        "## Wave 14 — Coupled 2D Multi-Objective Pareto Frontiers (Cost vs Climb Time)",
        "",
        f"- **Evaluated:** {len(rows)} grid designs (`{ok_cnt}` ok, `{feas_cnt}` feasible,"
        f" `{len(pareto_rows)}` Pareto-optimal).",
        "- **Outputs:** `wave14_pareto_grids.csv/.json`, `plots/wave14_pareto_frontiers.png`,"
        " and updated `DESIGN_RULES.md`.",
        "",
        "| Study | Variant | Climb (h) | Gross (MJ) | Cost/Fire ($) | $/kg Ware "
        "| Skin (C) | Constraint Metric | Stock |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in pareto_rows:
        c_met = (
            f"{r['surface_load_W_in2']:.1f} W/in2"
            if r.get("surface_load_W_in2") is not None
            else (
                f"{r['draft_surplus_Pa']:+.2f} Pa"
                if r.get("draft_surplus_Pa") is not None
                else f"{r.get('draft_lift_Pa') or 0:.1f} Pa"
            )
        )
        lines.append(
            f"| {r['study']} | `{r['variant']}` | {r['time_to_target_h']:.2f} "
            f"| {r['gross_energy_MJ']:.0f} | ${r['cost_per_firing_usd']:.2f} "
            f"| ${r['cost_per_kg_ware_usd']:.3f} | {r['max_air_skin_C']:.1f} "
            f"| {c_met} | {'*' if r.get('is_stock') else ''} |"
        )
    _append_summary("<!-- START:WAVE14 -->", "\n".join(lines))
    print(f"Wave 14 complete: {ok_cnt}/{len(rows)} ok, {len(pareto_rows)} Pareto -> {OUT_DIR}")
    return 0


def _plot_wave15(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 6.2), constrained_layout=True)

    # Left panel: 15A Clearance velocity vs setting width fill ratio
    s15a = [r for r in ok if r.get("study") == "15A-setting-clearance"]
    by_a: dict[str, list[dict[str, Any]]] = {}
    for r in s15a:
        by_a.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_a.items()):
        mrows.sort(key=lambda r: float(r["width_fill_pct"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        xs = [float(r["width_fill_pct"]) for r in mrows]
        vs = [float(r["clearance_vel_m_s"]) for r in mrows]
        ax1.plot(xs, vs, marker="o", color=color, linewidth=1.8, label=mid)
        h0 = float(mrows[0]["h_conv_W_m2K"])
        h1 = float(mrows[-1]["h_conv_W_m2K"])
        ax1.annotate(
            f"hc={h0:.1f}",
            (xs[0], vs[0]),
            fontsize=6.3,
            xytext=(4, 4),
            textcoords="offset points",
        )
        end_off = (-6, -11) if mid == "example-catenary-gas-kiln" else (-32, 5)
        ax1.annotate(
            f"hc={h1:.1f}",
            (xs[-1], vs[-1]),
            fontsize=6.3,
            xytext=end_off,
            textcoords="offset points",
        )
    ax1.set_xlabel("Setting Width / Chamber Width Fill Ratio (%)")
    ax1.set_ylabel("Gas Clearance Velocity Around Setting (m/s)")
    ax1.set_title("15A: Clearance Acceleration & Convection Coefficient vs Fill Ratio")
    ax1.legend(fontsize=7.3, loc="upper left", ncols=2)
    ax1.grid(True, linestyle=":", alpha=0.45)

    # Right panel: 15B Radiation share vs chamber temperature across 9 families
    s15b = [r for r in ok if r.get("study") == "15B-temp-regime-crossover"]
    by_b: dict[str, list[dict[str, Any]]] = {}
    for r in s15b:
        by_b.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_b.items()):
        mrows.sort(key=lambda r: float(r["temp_C"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        ts = [float(r["temp_C"]) for r in mrows]
        sh = [float(r["rad_share_pct"]) for r in mrows]
        ax2.plot(
            ts,
            sh,
            marker="o",
            markersize=4.5,
            color=color,
            linewidth=1.7,
            label=f"{mid} ({mrows[0]['kind']})",
        )
    ax2.axhline(50.0, color="#0f172a", linestyle="--", linewidth=1.0, label="50% rad = conv")
    ax2.axvline(573.0, color="#dc2626", linestyle=":", linewidth=1.0)
    ax2.text(585.0, 64.5, "573 C quartz", fontsize=6.8, color="#dc2626")
    ax2.axvline(900.0, color="#64748b", linestyle=":", linewidth=1.0)
    ax2.text(912.0, 64.5, "900 C body red.", fontsize=6.8, color="#475569")
    ax2.set_xlabel("Chamber Temperature (C)")
    ax2.set_ylabel("Gas Radiation Share h_rad / (h_rad + h_conv) (%)")
    ax2.set_ylim(45.0, 101.0)
    ax2.set_title("15B: Gas Radiation Dominance From 200 C Preheat to Cone 10")
    ax2.legend(fontsize=6.8, loc="lower right", ncols=2)
    ax2.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave15_heat_transfer_regimes.png", dpi=160)
    plt.close(fig)


def run_wave15() -> int:
    rows: list[dict[str, Any]] = []

    # 15A: Setting clearance sweep across 6 combustion kilns
    specs_15a: list[tuple[str, float, list[dict[str, str]]]] = [
        (
            "kahler-salt",
            30.0,
            [
                {"setting.width": f"{w} in", "setting.depth": f"{w} in"}
                for w in (18, 20, 22, 24, 26, 28)
            ],
        ),
        (
            "olsen-50-patent",
            45.5,
            [{"setting.width": f"{w} in"} for w in (28, 32, 36, 39, 41, 43)],
        ),
        (
            "olsen-50-car",
            45.5,
            [{"setting.width": f"{w:g} in"} for w in (28, 32, 36.5, 39, 41, 43)],
        ),
        (
            "pnw-hybrid-crossdraft",
            28.0,
            [{"setting.width": f"{w} in"} for w in (16, 18, 20, 22, 24, 26)],
        ),
        (
            "example-catenary-gas-kiln",
            40.0,
            [{"setting.width": f"{w} in"} for w in (14, 18, 22, 26, 30, 34)],
        ),
        (
            "meaders-groundhog",
            60.0,
            [{"setting.width": f"{w} in"} for w in (38, 41, 44, 48, 52, 56)],
        ),
    ]
    for mid, ch_w_in, chg_list in specs_15a:
        p = RESOLVED_DIR / f"{mid}.yaml"
        for chg in chg_list:
            sw_in = float(chg["setting.width"].split()[0])
            r15: dict[str, Any] = {
                "study": "15A-setting-clearance",
                "model_id": mid,
                "setting_width_in": sw_in,
                "width_fill_pct": round(100.0 * sw_in / ch_w_in, 1),
                "temp_C": 1285.0,
                "status": "ok",
                "error": None,
            }
            try:
                kiln: Any = build.varied(p, chg, basis="wave15-clearance")
                k_kind = str(kiln.kind)
                rating_k = float(kiln.rating.temperature.kelvin())
                gp = GAS_PATH_FN[k_kind](kiln, rating_k)
                hc, hr = float(gp.convection), float(gp.radiation)
                r15.update(
                    {
                        "kind": k_kind,
                        "clearance_vel_m_s": round(float(gp.clearance_velocity), 3),
                        "residence_s": round(float(gp.residence), 3),
                        "h_conv_W_m2K": round(hc, 2),
                        "h_rad_W_m2K": round(hr, 2),
                        "h_total_W_m2K": round(hc + hr, 2),
                        "rad_share_pct": round(100.0 * hr / max(hc + hr, 1e-9), 1),
                        "gas_emissivity": round(float(gp.gas_emissivity), 3),
                        "draft_surplus_Pa": _round_opt(getattr(gp, "surplus", None), 2),
                        "draft_lift_Pa": _round_opt(getattr(gp, "lift", None), 2),
                        "air_flow_g_s": round(float(gp.air) * 1000.0, 2),
                    }
                )
            except Exception as exc:
                r15["status"] = "error"
                r15["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
            rows.append(r15)

    # 15B: Temperature regime sweep (200..1285 C) across 9 combustion families
    temps_c = (200, 300, 450, 600, 750, 900, 1000, 1100, 1200, 1285)
    models_15b = (
        "kahler-salt",
        "olsen-50-car",
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "bowen-mountain",
        "example-catenary-gas-kiln",
        "meaders-groundhog",
        "olsen-fast-fire",
        "bidai",
    )
    for mid in models_15b:
        p = RESOLVED_DIR / f"{mid}.yaml"
        kiln_b: Any = build.load(p)
        k_kind = str(kiln_b.kind)
        for tc in temps_c:
            r15b: dict[str, Any] = {
                "study": "15B-temp-regime-crossover",
                "model_id": mid,
                "kind": k_kind,
                "temp_C": float(tc),
                "status": "ok",
                "error": None,
            }
            try:
                gp = GAS_PATH_FN[k_kind](kiln_b, float(tc) + 273.15)
                hc, hr = float(gp.convection), float(gp.radiation)
                top_k = getattr(gp, "top", None)
                r15b.update(
                    {
                        "clearance_vel_m_s": round(float(gp.clearance_velocity), 3),
                        "residence_s": round(float(gp.residence), 3),
                        "h_conv_W_m2K": round(hc, 2),
                        "h_rad_W_m2K": round(hr, 2),
                        "h_total_W_m2K": round(hc + hr, 2),
                        "rad_share_pct": round(100.0 * hr / max(hc + hr, 1e-9), 1),
                        "gas_emissivity": round(float(gp.gas_emissivity), 3),
                        "draft_surplus_Pa": _round_opt(getattr(gp, "surplus", None), 2),
                        "draft_lift_Pa": _round_opt(getattr(gp, "lift", None), 2),
                        "stack_exit_C": _round_opt(
                            top_k - 273.15 if top_k is not None else None, 1
                        ),
                        "air_flow_g_s": round(float(gp.air) * 1000.0, 2),
                    }
                )
            except Exception as exc:
                r15b["status"] = "error"
                r15b["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
            rows.append(r15b)

    _write_table(rows, "wave15_heat_transfer_physics")
    _plot_wave15(rows)
    _write_design_rules()

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    lines = [
        "## Wave 15 — Gas Radiation Dominance, Setting Clearance Hydraulics & Flow Regimes",
        "",
        f"- **Evaluated:** {len(rows)} cases (`{ok_cnt}` ok) via real Cantera/Bordbar/Idelchik"
        " `gas_path` solvers.",
        "- **Outputs:** `wave15_heat_transfer_physics.csv/.json` and"
        " `plots/wave15_heat_transfer_regimes.png`.",
        "",
        "### 15A — Setting Width Fill vs Clearance Velocity & Convection",
        "",
        "| Model | Width (in) | Fill (%) | Vel (m/s) | Res (s) | h_conv | h_rad | Rad (%) "
        "| Draft (Pa) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        if r.get("study") != "15A-setting-clearance":
            continue
        if r.get("status") != "ok":
            lines.append(
                f"| `{r['model_id']}` | {r['setting_width_in']} | err | - | - | - | - | - | - |"
            )
            continue
        d_val = r["draft_surplus_Pa"] if r["draft_surplus_Pa"] is not None else r["draft_lift_Pa"]
        lines.append(
            f"| `{r['model_id']}` | {r['setting_width_in']:.1f} | {r['width_fill_pct']:.1f} "
            f"| {r['clearance_vel_m_s']:.2f} | {r['residence_s']:.2f} | {r['h_conv_W_m2K']:.1f} "
            f"| {r['h_rad_W_m2K']:.1f} | {r['rad_share_pct']:.1f}% | {d_val or 0:.2f} |"
        )
    lines.extend(
        [
            "",
            "### 15B — Gas-to-Ware Heat Transfer Across Chamber Temperature (`200 -> 1285 C`)",
            "",
            "| Model | Kind | h_conv@200C | h_rad@200C | Rad%@200C | h_conv@1285C | h_rad@1285C "
            "| Rad%@1285C | Stack Exit@1285C (C) |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    by_15b: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r.get("study") == "15B-temp-regime-crossover" and r.get("status") == "ok":
            by_15b.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in by_15b.items():
        mrows.sort(key=lambda r: float(r["temp_C"]))
        r_lo, r_hi = mrows[0], mrows[-1]
        st_c = f"{r_hi['stack_exit_C']:.0f}" if r_hi.get("stack_exit_C") is not None else "-"
        lines.append(
            f"| `{mid}` | {r_lo['kind']} | {r_lo['h_conv_W_m2K']:.1f} | {r_lo['h_rad_W_m2K']:.1f} "
            f"| {r_lo['rad_share_pct']:.1f}% | {r_hi['h_conv_W_m2K']:.1f} "
            f"| {r_hi['h_rad_W_m2K']:.1f} | {r_hi['rad_share_pct']:.1f}% | {st_c} |"
        )
    _append_summary("<!-- START:WAVE15 -->", "\n".join(lines))
    print(f"Wave 15 complete: {ok_cnt}/{len(rows)} ok -> {OUT_DIR}")
    return 0


def _plot_wave16(annual_rows: list[dict[str, Any]], roi_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.4, 7.6), constrained_layout=True)

    # Left panel: Fossil vs Biogenic CO2 per kg ware across all 27 kilns
    s_rows = sorted(annual_rows, key=lambda r: float(r["fossil_co2_kg_per_kg_ware"]))
    ys = list(range(len(s_rows)))
    for idx, r in enumerate(s_rows):
        ft = str(r["fuel_type"])
        if ft == "wood":
            ax1.barh(
                idx,
                float(r["biogenic_co2_kg_per_kg_ware"]),
                color="#86efac",
                edgecolor="#15803d",
                hatch="///",
                height=0.72,
            )
        else:
            col = FAMILY_COLORS.get(str(r["kind"]), "#334155")
            ax1.barh(idx, float(r["fossil_co2_kg_per_kg_ware"]), color=col, height=0.72, alpha=0.88)
            if ft == "electric":
                ax1.scatter(
                    [float(r["clean_grid_co2_per_kg_ware"])],
                    [idx],
                    marker="D",
                    color="#0ea5e9",
                    edgecolors="#0f172a",
                    s=36,
                    zorder=5,
                )
    ax1.set_yticks(ys)
    ax1.set_yticklabels([f"{r['model_id']} ({r['fuel_type']})" for r in s_rows], fontsize=7.0)
    ax1.set_xlabel("Lifecycle Stack CO2 Intensity (kg CO2 / kg Ware)")
    ax1.set_title("16A: Cantera Equilibrium CO2 Footprint Across All 27 Kilns")
    handles = [
        Line2D([0], [0], color="#ea580c", lw=6, label="Fossil Gas (Cantera CO2)"),
        Line2D([0], [0], color="#2563eb", lw=6, label="Electric EPA Grid (0.386 kg/kWh)"),
        Line2D(
            [0],
            [0],
            marker="D",
            color="w",
            markerfacecolor="#0ea5e9",
            markeredgecolor="#0f172a",
            markersize=6,
            label="Electric Clean Grid (0.050 kg/kWh)",
        ),
        Line2D([0], [0], color="#86efac", lw=6, label="Wood Biogenic Stack CO2 (hatched)"),
    ]
    ax1.legend(handles=handles, fontsize=6.9, loc="center right", bbox_to_anchor=(0.98, 0.50))
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    # Right panel: Retrofit payback firings to break even
    valid_roi = sorted(
        [r for r in roi_rows if r.get("payback_firings") is not None],
        key=lambda r: float(r["payback_firings"]),
    )
    ry = list(range(len(valid_roi)))
    pbs = [float(r["payback_firings"]) for r in valid_roi]
    rcols = ["#16a34a" if v <= 50 else ("#f59e0b" if v <= 150 else "#64748b") for v in pbs]
    ax2.barh(ry, pbs, color=rcols, height=0.62, alpha=0.9)
    ax2.set_yticks(ry)
    ax2.set_yticklabels([f"{r['model_id']}\n({r['upgrade']})" for r in valid_roi], fontsize=7.2)
    ax2.set_xlabel("Firings Required to Break Even on Retrofit CapEx")
    ax2.set_title("16B: Studio Upgrade Payback Speed (50-100 Firings/Yr)")
    max_pb = max(pbs or [100.0])
    ax2.set_xlim(0.0, max_pb * 1.38)
    for idx, r in enumerate(valid_roi):
        pb = float(r["payback_firings"])
        sav = float(r["savings_per_firing_usd"])
        yr50 = float(r["payback_years_50"])
        ax2.text(
            pb + max_pb * 0.015,
            idx,
            f"USD {sav:.2f}/fire ({yr50:.1f} yr @ 50/yr)",
            va="center",
            fontsize=6.8,
        )
    ax2.grid(axis="x", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave16_carbon_and_retrofit_roi.png", dpi=160)
    plt.close(fig)


def run_wave16() -> int:
    w1_path = OUT_DIR / "wave1_catalog_baseline.json"
    if not w1_path.exists():
        run_wave1()
    w1_rows: list[dict[str, Any]] = json.loads(w1_path.read_text(encoding="utf-8"))

    ng_fuel = gas_mod.natural_gas()
    pr_fuel = gas_mod.propane()
    wd_fuel = gas_mod.wood(0.12, 18.5e6)
    ng_co2_kg = _cantera_co2_per_kg(ng_fuel, 1.1)
    pr_co2_kg = _cantera_co2_per_kg(pr_fuel, 1.1)
    wd_co2_dry_kg = _cantera_co2_per_kg(wd_fuel, 1.2)
    ng_co2_per_mj = ng_co2_kg / (ng_fuel.hhv / 1e6)
    pr_co2_per_mj = pr_co2_kg / (pr_fuel.hhv / 1e6)

    tariffs_gj = {
        "electric": 1e3 / 3600.0 * 0.16 * 1e3,
        "natural-gas": 1000.0 / 105.5056 * 1.60,
        "propane": 1000.0 / 96.5376 * 3.20,
    }
    epa_grid_kg_kwh = 0.386
    clean_grid_kg_kwh = 0.050

    annual_rows: list[dict[str, Any]] = []
    for r in w1_rows:
        if r.get("status") != "ok":
            continue
        mid = str(r["model_id"])
        kiln_obj: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        ft = _fuel_type(kiln_obj)
        gross_mj = float(r["gross_energy_MJ"] or 0.0)
        ware_kg = max(float(r["ware_kg"] or 1.0), 1e-6)
        if ft == "electric":
            kwh = gross_mj / 3.6
            cost = kwh * 0.16
            fossil_co2 = kwh * epa_grid_kg_kwh
            bio_co2 = 0.0
            clean_co2 = kwh * clean_grid_kg_kwh
            fuel_qty, fuel_unit = kwh, "kWh"
        elif ft == "natural-gas":
            cost = (gross_mj / 1000.0) * tariffs_gj[ft]
            fossil_co2 = gross_mj * ng_co2_per_mj
            bio_co2 = 0.0
            clean_co2 = fossil_co2
            fuel_qty, fuel_unit = gross_mj / 105.5056, "therms"
        elif ft == "propane":
            cost = (gross_mj / 1000.0) * tariffs_gj[ft]
            fossil_co2 = gross_mj * pr_co2_per_mj
            bio_co2 = 0.0
            clean_co2 = fossil_co2
            fuel_qty, fuel_unit = gross_mj / 96.5376, "gal"
        else:
            wood_kg = float(r["wood_burned_kg"]) if r["wood_burned_kg"] else gross_mj / 18.5
            cost = wood_kg * (250.0 / 1550.0)
            fossil_co2 = 0.0
            bio_co2 = wood_kg * wd_co2_dry_kg
            clean_co2 = 0.0
            fuel_qty, fuel_unit = wood_kg / 1550.0, "cords"

        annual_rows.append(
            {
                "study": "16A-carbon-and-annual-studio",
                "model_id": mid,
                "kind": r["kind"],
                "fuel_type": ft,
                "ware_kg": round(ware_kg, 1),
                "gross_energy_MJ": round(gross_mj, 1),
                "fuel_unit_per_fire": round(fuel_qty, 2),
                "fuel_unit": fuel_unit,
                "cost_per_firing_usd": round(cost, 2),
                "fossil_co2_kg_fire": round(fossil_co2, 2),
                "biogenic_co2_kg_fire": round(bio_co2, 2),
                "clean_grid_co2_kg_fire": round(clean_co2, 2),
                "fossil_co2_kg_per_kg_ware": round(fossil_co2 / ware_kg, 3),
                "biogenic_co2_kg_per_kg_ware": round(bio_co2 / ware_kg, 3),
                "clean_grid_co2_per_kg_ware": round(clean_co2 / ware_kg, 3),
                "annual_cost_50_usd": round(cost * 50.0, 0),
                "annual_fossil_co2_50_kg": round(fossil_co2 * 50.0, 0),
                "annual_ware_50_kg": round(ware_kg * 50.0, 0),
                "annual_cost_100_usd": round(cost * 100.0, 0),
                "annual_fossil_co2_100_kg": round(fossil_co2 * 100.0, 0),
                "annual_fuel_100": round(fuel_qty * 100.0, 1),
            }
        )
    annual_rows.sort(key=lambda r: float(r["fossil_co2_kg_per_kg_ware"]))
    _write_table(annual_rows, "wave16_studio_carbon_annual")

    # 16B: Retrofit payback ROI from saved Wave 3, 4, 11 JSON datasets
    w3 = [
        r
        for r in json.loads((OUT_DIR / "wave3_insulation_trades.json").read_text("utf-8"))
        if r.get("status") == "ok"
    ]
    w4 = [
        r
        for r in json.loads((OUT_DIR / "wave4_operating_sweeps.json").read_text("utf-8"))
        if r.get("status") == "ok"
    ]
    w11 = [
        r
        for r in json.loads((OUT_DIR / "wave11_fuel_switching.json").read_text("utf-8"))
        if r.get("status") == "ok"
    ]

    def _find(rows_src: list[dict[str, Any]], mid_t: str, var_t: str) -> dict[str, Any]:
        return next(r for r in rows_src if r["model_id"] == mid_t and r["variant"] == var_t)

    def _row_cost_co2(row_r: dict[str, Any], ft_kind: str) -> tuple[float, float]:
        gmj = float(row_r["gross_energy_MJ"])
        if ft_kind == "electric":
            return gmj / 3.6 * 0.16, (gmj / 3.6) * epa_grid_kg_kwh
        if ft_kind == "natural-gas":
            return (gmj / 1000.0) * tariffs_gj[ft_kind], gmj * ng_co2_per_mj
        if ft_kind == "propane":
            return (gmj / 1000.0) * tariffs_gj[ft_kind], gmj * pr_co2_per_mj
        wkg = float(row_r["wood_burned_kg"])
        return wkg * (250.0 / 1550.0), 0.0

    roi_specs: list[tuple[str, str, float, dict[str, Any], str, dict[str, Any], str]] = [
        (
            "bowen-mountain",
            "Add 2 in Kaowool Jacket",
            650.0,
            _find(w3, "bowen-mountain", "base"),
            "natural-gas",
            _find(w3, "bowen-mountain", "2in-kaowool"),
            "natural-gas",
        ),
        (
            "chappell-domura",
            "Add 2 in Kaowool Jacket",
            800.0,
            _find(w3, "chappell-domura", "base"),
            "natural-gas",
            _find(w3, "chappell-domura", "2in-kaowool"),
            "natural-gas",
        ),
        (
            "olsen-50-patent",
            "IFB K26+2.5in vs Dense Brick",
            1800.0,
            _find(w3, "olsen-50-patent", "dense-fb+2.5 in"),
            "natural-gas",
            _find(w3, "olsen-50-patent", "k26+2.5 in"),
            "natural-gas",
        ),
        (
            "kahler-salt",
            "Propane -> Natural Gas Line",
            2200.0,
            _find(w11, "kahler-salt", "propane"),
            "propane",
            _find(w11, "kahler-salt", "natural-gas"),
            "natural-gas",
        ),
        (
            "pnw-hybrid-crossdraft",
            "Propane -> Natural Gas Line",
            2200.0,
            _find(w11, "pnw-hybrid-crossdraft", "propane"),
            "propane",
            _find(w11, "pnw-hybrid-crossdraft", "natural-gas"),
            "natural-gas",
        ),
        (
            "example-catenary-gas-kiln",
            "Propane -> Natural Gas Line",
            2200.0,
            _find(w11, "example-catenary-gas-kiln", "propane"),
            "propane",
            _find(w11, "example-catenary-gas-kiln", "natural-gas"),
            "natural-gas",
        ),
        (
            "meaders-groundhog",
            "Wood Shed (25% -> 10% MC)",
            1200.0,
            _find(w4, "meaders-groundhog", "mc=25%"),
            "wood",
            _find(w4, "meaders-groundhog", "mc=10%"),
            "wood",
        ),
        (
            "example-electric-front-loader",
            "Add +1 in Kaowool (1 -> 2 in)",
            220.0,
            _find(w3, "example-electric-front-loader", "1 in"),
            "electric",
            _find(w3, "example-electric-front-loader", "2 in"),
            "electric",
        ),
        (
            "skutt-km-1227-3",
            "Upgrade 3 -> 4.5 in K23 Wall",
            950.0,
            _find(w3, "skutt-km-1227-3", "3 in-k23"),
            "electric",
            _find(w3, "skutt-km-1227-3", "4.5 in-k23"),
            "electric",
        ),
    ]
    roi_rows: list[dict[str, Any]] = []
    for mid, upg, capex, r_old, ft_old, r_new, ft_new in roi_specs:
        c_old, co2_old = _row_cost_co2(r_old, ft_old)
        c_new, co2_new = _row_cost_co2(r_new, ft_new)
        sav = c_old - c_new
        d_co2 = co2_old - co2_new
        pb_fires = capex / sav if sav > 0 else None
        roi_rows.append(
            {
                "study": "16B-retrofit-payback-roi",
                "model_id": mid,
                "upgrade": upg,
                "capex_usd": round(capex, 0),
                "old_energy_MJ": round(float(r_old["gross_energy_MJ"]), 1),
                "new_energy_MJ": round(float(r_new["gross_energy_MJ"]), 1),
                "delta_energy_MJ": round(
                    float(r_old["gross_energy_MJ"]) - float(r_new["gross_energy_MJ"]), 1
                ),
                "savings_per_firing_usd": round(sav, 2),
                "fossil_co2_saved_kg_fire": round(d_co2, 2),
                "payback_firings": round(pb_fires, 1) if pb_fires is not None else None,
                "payback_years_50": round(pb_fires / 50.0, 2) if pb_fires is not None else None,
                "payback_years_100": round(pb_fires / 100.0, 2) if pb_fires is not None else None,
            }
        )
    roi_rows.sort(key=lambda r: float(r["payback_firings"] or 1e9))
    _write_table(roi_rows, "wave16_retrofit_payback")
    _plot_wave16(annual_rows, roi_rows)
    _write_design_rules()

    lines = [
        "## Wave 16 — Cantera CO2 Footprint, Annual Studio Budgets & Retrofit ROI",
        "",
        f"- **Evaluated:** {len(annual_rows)} catalog studio budgets (Cantera NG `{ng_co2_kg:.3f}`,"
        f" Propane `{pr_co2_kg:.3f}`, Wood `{wd_co2_dry_kg:.3f}` kg CO2/kg fuel;"
        f" EPA electric `{epa_grid_kg_kwh}` / Clean grid `{clean_grid_kg_kwh}` kg CO2/kWh)"
        f" + {len(roi_rows)} engineering retrofits.",
        "- **Outputs:** `wave16_studio_carbon_annual.csv/.json`,"
        " `wave16_retrofit_payback.csv/.json`, `plots/wave16_carbon_and_retrofit_roi.png`,"
        " and updated `DESIGN_RULES.md`.",
        "",
        "### 16A — Annual Studio Projection (100 Firings/Yr) & Carbon Intensity",
        "",
        "| Model | Fuel | Fuel/Fire | Cost/Fire ($) | Fossil CO2 (kg/kg ware) "
        "| Bio CO2 (kg/kg) | 100-Fire Cost ($) | 100-Fire Fossil CO2 (kg) |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in annual_rows:
        lines.append(
            f"| `{r['model_id']}` | {r['fuel_type']} "
            f"| {r['fuel_unit_per_fire']:.1f} {r['fuel_unit']} "
            f"| ${r['cost_per_firing_usd']:.2f} | {r['fossil_co2_kg_per_kg_ware']:.3f} "
            f"| {r['biogenic_co2_kg_per_kg_ware']:.3f} | ${r['annual_cost_100_usd']:,.0f} "
            f"| {r['annual_fossil_co2_100_kg']:,.0f} |"
        )
    lines.extend(
        [
            "",
            "### 16B — Engineering Retrofit Payback Ranking",
            "",
            "| Model | Upgrade | CapEx ($) | Saved ($/fire) | CO2 Saved (kg/fire) "
            "| Payback (fires) | Yrs @ 50/yr | Yrs @ 100/yr |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in roi_rows:
        pb = f"{r['payback_firings']:.1f}" if r["payback_firings"] is not None else "-"
        y50 = f"{r['payback_years_50']:.2f}" if r["payback_years_50"] is not None else "-"
        y100 = f"{r['payback_years_100']:.2f}" if r["payback_years_100"] is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | {r['upgrade']} | ${r['capex_usd']:,.0f} "
            f"| ${r['savings_per_firing_usd']:.2f} | {r['fossil_co2_saved_kg_fire']:.1f} "
            f"| {pb} | {y50} | {y100} |"
        )
    _append_summary("<!-- START:WAVE16 -->", "\n".join(lines))
    print(f"Wave 16 complete: {len(annual_rows)} models + {len(roi_rows)} retrofits -> {OUT_DIR}")
    return 0


def _bucket_leg_loss(name: str) -> str:
    low = name.lower()
    if "outlet" in low or "top" in low or "out of the flues" in low:
        return "exit_vel_head"
    if "chimney" in low or "stack" in low:
        return "chimney_friction"
    if "turn" in low or "box" in low or "collect" in low or "converg" in low:
        return "turns_collector"
    if "inlet" in low or "port" in low or "grate" in low or "under the floor" in low:
        return "inlets_ports"
    if "exit" in low or "slot" in low or "slab" in low or "channel" in low or "flue" in low:
        return "exit_flues"
    return "chamber_partitions"


def _plot_wave17(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.4, 6.4), constrained_layout=True)

    # Left panel: 17A 100% stacked horizontal hydraulic loss share
    s17a = sorted(
        [r for r in ok if r.get("study") == "17A-leg-loss-anatomy"],
        key=lambda r: float(r["total_loss_Pa"]),
    )
    ys = list(range(len(s17a)))
    cats = (
        ("inlets_ports_pct", "Inlets & Burner Ports", "#2563eb"),
        ("chamber_partitions_pct", "Chamber / Partitions / Setting", "#7c3aed"),
        ("exit_flues_pct", "Exit Flues & Floor Channels", "#ea580c"),
        ("turns_collector_pct", "90-deg Turns & Collector Box", "#f59e0b"),
        ("chimney_friction_pct", "Chimney Shaft Friction", "#64748b"),
        ("exit_vel_head_pct", "Top Outlet Velocity Head", "#16a34a"),
    )
    lefts = [0.0] * len(s17a)
    for key, lbl, col in cats:
        vals = [float(r[key]) for r in s17a]
        ax1.barh(ys, vals, left=lefts, height=0.66, color=col, alpha=0.9, label=lbl)
        lefts = [a + b for a, b in zip(lefts, vals, strict=True)]
    ax1.set_yticks(ys)
    ax1.set_yticklabels([f"{r['model_id']} ({r['kind']})" for r in s17a], fontsize=7.6)
    ax1.set_xlim(0.0, 114.0)
    ax1.set_xlabel("Share of Total Path Pressure Drop (%)")
    ax1.set_title("17A: Hydraulic Pressure-Loss Anatomy Across 10 Combustion Kilns")
    for idx, r in enumerate(s17a):
        ax1.text(101.5, idx, f"{r['total_loss_Pa']:.1f} Pa", va="center", fontsize=7.0)
    ax1.legend(fontsize=6.9, loc="lower center", bbox_to_anchor=(0.45, -0.22), ncols=3)
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    # Right panel: 17B Cold-chimney startup warm-up curves at 400 C preheat
    s17b = [r for r in ok if r.get("study") == "17B-cold-chimney-warmup"]
    pairs = (
        ("kahler-salt", "box-gas", "firebrick-high-duty-jet-dp", "dense brick", "-"),
        ("kahler-salt", "box-gas", "ifb-k23", "IFB K23", "--"),
        ("pnw-hybrid-crossdraft", "crossdraft", "building-brick-common", "dense brick", "-"),
        ("pnw-hybrid-crossdraft", "crossdraft", "ifb-k23", "IFB K23", "--"),
        ("bowen-mountain", "crossdraft", "building-brick-common", "dense brick", "-"),
        ("bowen-mountain", "crossdraft", "ifb-k23", "IFB K23", "--"),
        ("example-catenary-gas-kiln", "catenary", "building-brick-common", "dense brick", "-"),
        ("example-catenary-gas-kiln", "catenary", "ifb-k23", "IFB K23", "--"),
    )
    for mid, k_kind, mat_id, mat_lbl, ls in pairs:
        sub = sorted(
            [
                r
                for r in s17b
                if r["model_id"] == mid
                and r["chimney_material"] == mat_id
                and r["checkpoint"] != "settled"
            ],
            key=lambda r: int(r["minute"]),
        )
        if not sub:
            continue
        col = FAMILY_COLORS.get(k_kind, "#334155")
        ms = [int(r["minute"]) for r in sub]
        sp = [float(r["surplus_Pa"]) for r in sub]
        ax2.plot(
            ms, sp, linestyle=ls, marker="o", markersize=4, color=col, label=f"{mid} ({mat_lbl})"
        )
        settled_r = next(
            (
                r
                for r in s17b
                if r["model_id"] == mid
                and r["chimney_material"] == mat_id
                and r["checkpoint"] == "settled"
            ),
            None,
        )
        if settled_r and ls == "-":
            ax2.scatter([175], [float(settled_r["surplus_Pa"])], marker="*", s=70, color=col)
    ax2.axhline(0.0, color="#dc2626", linestyle="-.", linewidth=1.0, label="0 Pa smoke-back")
    ax2.set_xscale("log")
    ax2.set_xlim(0.85, 220.0)
    ax2.set_xlabel("Time From Cold Chimney Ignition at 400 C Preheat (min, log; * = settled)")
    ax2.set_ylabel("Net Draft Surplus at 400 C (Pa)")
    ax2.set_title("17B: Cold-Chimney Startup Draft Recovery (Dense Brick vs IFB K23)")
    ax2.legend(fontsize=6.8, loc="lower right", ncols=2)
    ax2.grid(True, which="both", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave17_leg_losses_and_cold_startup.png", dpi=160)
    plt.close(fig)


def run_wave17() -> int:
    rows: list[dict[str, Any]] = []

    # 17A: Leg-by-leg hydraulic loss anatomy at Cone 10
    models_17a = (
        "kahler-salt",
        "olsen-50-car",
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "bowen-mountain",
        "example-catenary-gas-kiln",
        "meaders-groundhog",
        "olsen-fast-fire",
        "bidai",
        "fujiwara-bizen",
    )
    bucket_keys = (
        "inlets_ports",
        "chamber_partitions",
        "exit_flues",
        "turns_collector",
        "chimney_friction",
        "exit_vel_head",
    )
    for mid in models_17a:
        p = RESOLVED_DIR / f"{mid}.yaml"
        kiln: Any = build.load(p)
        k_kind = str(kiln.kind)
        rating_k = float(kiln.rating.temperature.kelvin())
        gp = GAS_PATH_FN[k_kind](kiln, rating_k)
        legs = list(gp.legs)
        tot_lift = sum(float(lg.buoyancy) for lg in legs if float(lg.buoyancy) > 0)
        tot_drag = sum(-float(lg.buoyancy) for lg in legs if float(lg.buoyancy) < 0)
        tot_loss = sum(float(lg.loss) for lg in legs)
        net_surp = tot_lift - tot_drag - tot_loss
        buckets: dict[str, float] = dict.fromkeys(bucket_keys, 0.0)
        top_leg = max(legs, key=lambda lg: float(lg.loss))
        for lg in legs:
            buckets[_bucket_leg_loss(str(lg.name))] += float(lg.loss)
        row_a: dict[str, Any] = {
            "study": "17A-leg-loss-anatomy",
            "model_id": mid,
            "kind": k_kind,
            "status": "ok",
            "total_lift_Pa": round(tot_lift, 2),
            "total_drag_Pa": round(tot_drag, 2),
            "total_loss_Pa": round(tot_loss, 2),
            "net_surplus_Pa": round(net_surp, 2),
            "top_loss_leg": str(top_leg.name),
            "top_loss_Pa": round(float(top_leg.loss), 2),
            "top_loss_pct": round(100.0 * float(top_leg.loss) / max(tot_loss, 1e-9), 1),
        }
        for bk in bucket_keys:
            row_a[f"{bk}_Pa"] = round(buckets[bk], 2)
            row_a[f"{bk}_pct"] = round(100.0 * buckets[bk] / max(tot_loss, 1e-9), 1)
        rows.append(row_a)

    # 17B: Exact Warming vs Settled chimney startup at 400 C preheat
    specs_17b = (
        ("kahler-salt", ("firebrick-high-duty-jet-dp", "ifb-k23")),
        ("pnw-hybrid-crossdraft", ("ifb-k23", "building-brick-common")),
        ("bowen-mountain", ("building-brick-common", "ifb-k23")),
        ("example-catenary-gas-kiln", ("building-brick-common", "ifb-k23")),
    )
    chamber_k = 400.0 + 273.15
    ckpts = {1, 2, 5, 10, 20, 30, 60, 120}
    for mid, mats in specs_17b:
        p = RESOLVED_DIR / f"{mid}.yaml"
        for mat_id in mats:
            kiln_s: Any = build.varied(p, {"chimney.material": mat_id}, basis="wave17-startup")
            k_kind = str(kiln_s.kind)
            if k_kind == "box-gas":
                burning = box_gas_heat.flame(kiln_s)
                up = gas_path.stack(kiln_s)
                route = gas_path.flues(kiln_s)
            elif k_kind == "crossdraft":
                burning = crossdraft_heat.flame(kiln_s)
                up = crossdraft_heat.stack(kiln_s)
                route = crossdraft_heat.route(kiln_s)
            else:
                burning = catenary_heat.flame(kiln_s)
                up = catenary_heat.stack(kiln_s)
                route = catenary_heat.route(kiln_s)

            ambient = float(kiln_s.site.ambient.kelvin())
            prod = burning.products
            fuel = burning.fuel_rate
            air = fuel * prod.air

            def flow_fn(a: float, f: float = fuel) -> float:
                return a + f

            settled_rise = chimney.Settled(up, ambient).rise(prod, air + fuel, chamber_k)
            settled_temps = {"chamber": chamber_k, "flue": chamber_k, **settled_rise.temps(up)}
            settled_held = draft_mod.balance(route, air, settled_temps, prod, flow_fn)
            settled_lift = sum(b for _, b, _ in settled_held.terms)
            settled_loss = sum(ls for _, _, ls in settled_held.terms)
            rows.append(
                {
                    "study": "17B-cold-chimney-warmup",
                    "model_id": mid,
                    "kind": k_kind,
                    "chimney_material": mat_id,
                    "checkpoint": "settled",
                    "minute": 999,
                    "status": "ok",
                    "stack_mean_C": round(settled_rise.mean - 273.15, 1),
                    "stack_exit_C": round(settled_rise.leaving - 273.15, 1),
                    "lift_Pa": round(settled_lift, 2),
                    "loss_Pa": round(settled_loss, 2),
                    "surplus_Pa": round(settled_lift - settled_loss, 2),
                    "pct_settled_lift": 100.0,
                }
            )

            warming = chimney.Warming(up, ambient)
            for minute in range(1, 121):
                warming.prepare(60.0)
                rise = warming.rise(prod, air + fuel, chamber_k)
                warming.commit(rise)
                if minute in ckpts:
                    temps = {"chamber": chamber_k, "flue": chamber_k, **rise.temps(up)}
                    held = draft_mod.balance(route, air, temps, prod, flow_fn)
                    lift = sum(b for _, b, _ in held.terms)
                    loss = sum(ls for _, _, ls in held.terms)
                    rows.append(
                        {
                            "study": "17B-cold-chimney-warmup",
                            "model_id": mid,
                            "kind": k_kind,
                            "chimney_material": mat_id,
                            "checkpoint": f"{minute}min",
                            "minute": minute,
                            "status": "ok",
                            "stack_mean_C": round(rise.mean - 273.15, 1),
                            "stack_exit_C": round(rise.leaving - 273.15, 1),
                            "lift_Pa": round(lift, 2),
                            "loss_Pa": round(loss, 2),
                            "surplus_Pa": round(lift - loss, 2),
                            "pct_settled_lift": round(100.0 * lift / max(settled_lift, 1e-6), 1),
                        }
                    )

    _write_table(rows, "wave17_hydraulic_and_startup")
    _plot_wave17(rows)
    _write_design_rules()

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    s17a = [r for r in rows if r.get("study") == "17A-leg-loss-anatomy"]
    s17b = [r for r in rows if r.get("study") == "17B-cold-chimney-warmup"]
    lines = [
        "## Wave 17 — Hydraulic Pressure-Loss Anatomy & Cold-Chimney Startup Dynamics",
        "",
        f"- **Evaluated:** {len(s17a)} leg-loss breakdowns + {len(s17b)} `Warming`/`Settled`"
        f" startup checkpoints (`{ok_cnt}/{len(rows)}` ok).",
        "- **Outputs:** `wave17_hydraulic_and_startup.csv/.json` and"
        " `plots/wave17_leg_losses_and_cold_startup.png`.",
        "",
        "### 17A — Path Pressure-Loss Anatomy at Cone 10",
        "",
        "| Model | Kind | Lift (Pa) | Loss (Pa) | Net (Pa) | Top Bottleneck Leg "
        "| Top (%) | Inlets (%) | Exits (%) | Turns (%) | Stack (%) |",
        "|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|",
    ]
    for r in s17a:
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} | {r['total_lift_Pa']:.1f} "
            f"| {r['total_loss_Pa']:.1f} | {r['net_surplus_Pa']:+.1f} | {r['top_loss_leg']} "
            f"| {r['top_loss_pct']:.0f}% | {r['inlets_ports_pct']:.0f}% "
            f"| {r['exit_flues_pct']:.0f}% | {r['turns_collector_pct']:.0f}% "
            f"| {r['chimney_friction_pct']:.0f}% |"
        )
    lines.extend(
        [
            "",
            "### 17B — Cold-Chimney Draft Recovery at `400 C` Preheat (`1m / 10m / 60m / Settled`)",
            "",
            "| Model | Chimney Brick | 1m Draft (Pa) | 10m Draft (Pa) | 60m Draft (Pa) "
            "| Settled (Pa) | 1m % Settled Lift |",
            "|---|---|---:|---:|---:|---:|---:|",
        ]
    )
    for mid, mats in specs_17b:
        for mat_id in mats:
            sub = {
                str(r["checkpoint"]): r
                for r in s17b
                if r["model_id"] == mid and r["chimney_material"] == mat_id
            }
            c1, c10, c60, cset = sub["1min"], sub["10min"], sub["60min"], sub["settled"]
            lines.append(
                f"| `{mid}` | `{mat_id}` | {c1['surplus_Pa']:+.2f} | {c10['surplus_Pa']:+.2f} "
                f"| {c60['surplus_Pa']:+.2f} | {cset['surplus_Pa']:+.2f} "
                f"| {c1['pct_settled_lift']:.1f}% |"
            )
    _append_summary("<!-- START:WAVE17 -->", "\n".join(lines))
    print(f"Wave 17 complete: {ok_cnt}/{len(rows)} ok -> {OUT_DIR}")
    return 0


def _plot_wave18(prop_rows: list[dict[str, Any]], elec_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.4, 6.4), constrained_layout=True)

    # Left panel: 18A Parallel 100-lb propane cylinders (25% full) vs ambient F
    by_m: dict[str, list[dict[str, Any]]] = {}
    for r in prop_rows:
        by_m.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m.items()):
        mrows.sort(key=lambda r: int(r["ambient_F"]))
        col = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        temps = [int(r["ambient_F"]) for r in mrows]
        cyls = [int(r["min_100lb_cyls_25pct"]) for r in mrows]
        ax1.plot(temps, cyls, marker="o", linewidth=1.7, color=col, label=mid)
    ax1.axhline(1.0, color="#64748b", linestyle=":", linewidth=0.9)
    ax1.set_yscale("log")
    ax1.set_xticks([0, 20, 40, 60])
    ax1.set_xlabel("Outdoor Cylinder Ambient Temperature (F)")
    ax1.set_ylabel("Minimum Parallel 100-lb Cylinders at 25% Full (log scale)")
    ax1.set_title("18A: Winter Propane Freeze-Out Sizing (Flame Eng. Table)")
    ax1.legend(fontsize=7.0, loc="upper right", ncols=2)
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    # Right panel: 18B Utility voltage/phase NEC breaker sizing
    sup_order = ["208V 1ph", "240V 1ph", "480V 1ph", "208V 3ph", "240V 3ph", "480V 3ph"]
    el_models = ("skutt-km-1227-3", "example-electric-front-loader", "electric-car-45")
    x = list(range(len(sup_order)))
    bw = 0.26
    for idx_m, mid in enumerate(el_models):
        rmap = {
            f"{r['voltage_V']}V {r['phase']}ph": r
            for r in elec_rows
            if r["model_id"] == mid and r["status"] == "ok"
        }
        col = FAMILY_COLORS.get("round-electric" if "skutt" in mid else "box-electric", "#334155")
        if mid == "electric-car-45":
            col = "#7c3aed"
        xs_m: list[float] = []
        ys_m: list[float] = []
        lbls_m: list[str] = []
        for i_s, sk in enumerate(sup_order):
            if sk in rmap:
                xs_m.append(float(i_s) + (idx_m - 1) * bw)
                ys_m.append(float(rmap[sk]["breaker_A"]))
                lbls_m.append(f"#{rmap[sk]['best_wire_gauge']}\n{rmap[sk]['breaker_A']}A")
        ax2.bar(xs_m, ys_m, width=bw, color=col, alpha=0.88, label=mid)
        for xv, yv, txt in zip(xs_m, ys_m, lbls_m, strict=True):
            ax2.text(xv, yv * 1.05, txt, ha="center", va="bottom", fontsize=6.2)
    ax2.set_yscale("log")
    ax2.set_xticks(x)
    ax2.set_xticklabels(sup_order, fontsize=8.0)
    ax2.set_ylabel("Required NEC 125% Continuous Breaker Size (A, log scale)")
    max_brk = max((float(r["breaker_A"]) for r in elec_rows if r.get("breaker_A")), default=300.0)
    ax2.set_ylim(10.0, max_brk * 1.65)
    ax2.set_title("18B: Electric Utility Supply Matrix (208/240/480V, 1ph/3ph)")
    ax2.legend(fontsize=7.4, loc="upper right")
    ax2.grid(axis="y", which="both", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave18_propane_freezeout_and_elec_supply.png", dpi=160)
    plt.close(fig)


def run_wave18() -> int:
    gas_yaml = resources.files("kilndesigner.data").joinpath("gas.yaml").read_text(encoding="utf-8")
    gas_data: Any = yaml.safe_load(gas_yaml)
    w1_path = OUT_DIR / "wave1_catalog_baseline.json"
    if not w1_path.exists():
        run_wave1()
    w1_map = {
        str(r["model_id"]): r
        for r in json.loads(w1_path.read_text("utf-8"))
        if r.get("status") == "ok"
    }

    # 18A: Cold-weather propane cylinder & ASME tank vaporization sizing
    gas_models_18a = (
        "example-catenary-gas-kiln",
        "olsen-crossdraft-36",
        "kahler-salt",
        "pnw-hybrid-crossdraft",
        "olsen-kit-24",
        "bowen-mountain",
        "olsen-50-patent",
        "olsen-50-car",
        "olsen-kit-100",
    )
    cons = gas_data["cylinder_100lb_conservative"]
    opt50 = gas_data["cylinder_100lb_optimistic"]["rows"][50]
    vap = gas_data["vapour_pressure"]
    asme = gas_data["tanks_one_third_full"]
    prop_rows: list[dict[str, Any]] = []
    for mid in gas_models_18a:
        r1 = w1_map[mid]
        peak_btu_hr = float(r1["peak_input_kW"]) * 1000.0 / BTU_HR
        gal_fire = float(r1["gross_energy_MJ"]) / 96.5376
        for temp_f in (0, 20, 40, 60):
            t_idx_c = cons["temps_f"].index(temp_f)
            t_idx_o = gas_data["cylinder_100lb_optimistic"]["temps_f"].index(temp_f)
            t_idx_v = vap["temps_f"].index(temp_f)
            t_idx_a = asme["temps_f"].index(temp_f)
            btu_25 = float(cons["btu_hr"][t_idx_c])
            btu_50 = float(opt50[t_idx_o])
            psig = float(vap["psig"][t_idx_v])
            min_tank: int | None = None
            for gal_sz in sorted(asme["gallons"]):
                if float(asme["gallons"][gal_sz][t_idx_a]) >= peak_btu_hr:
                    min_tank = int(gal_sz)
                    break
            prop_rows.append(
                {
                    "study": "18A-propane-vaporization",
                    "model_id": mid,
                    "kind": r1["kind"],
                    "ambient_F": temp_f,
                    "peak_BTU_hr": round(peak_btu_hr, 0),
                    "propane_gal_fire": round(gal_fire, 1),
                    "vapour_psig": psig,
                    "cyl_25pct_BTU_hr": round(btu_25, 0),
                    "cyl_50pct_BTU_hr": round(btu_50, 0),
                    "min_100lb_cyls_25pct": math.ceil(peak_btu_hr / btu_25),
                    "min_100lb_cyls_50pct": math.ceil(peak_btu_hr / btu_50),
                    "min_asme_tank_gal": min_tank,
                }
            )
    _write_table(prop_rows, "wave18_propane_vaporization")

    # 18B: Electric utility voltage & phase supply matrix
    elec_specs = (
        ("skutt-km-1227-3", (208, 240, 480), (1,)),
        ("example-electric-front-loader", (208, 240, 480), (1, 3)),
        ("electric-car-45", (208, 240, 480), (1, 3)),
    )
    elec_rows: list[dict[str, Any]] = []
    for mid, volts_list, phase_list in elec_specs:
        p = RESOLVED_DIR / f"{mid}.yaml"
        for volts in volts_list:
            for phase in phase_list:
                candidates: list[dict[str, Any]] = []
                for gauge in range(9, 16):
                    try:
                        kiln_e: Any = build.varied(
                            p,
                            {
                                "elements.voltage": f"{volts} V",
                                "elements.phase": str(phase),
                                "elements.wire_gauge": str(gauge),
                            },
                            basis="wave18-elec",
                        )
                        if str(kiln_e.kind) == "round-electric":
                            ed = elements.design(kiln_e, round_electric.Geometry.of(kiln_e))
                            surf = float(ed.surface_load_w_in2)
                            pr = float(ed.pitch_ratio)
                            wl = float(ed.wire_length)
                            line_i = float(ed.amps * ed.branches)
                        else:
                            bed = box_electric_heat.design_elements(kiln_e)
                            surf = float(bed.surface_load_w_in2)
                            pr = float(bed.pitch_ratio)
                            wl = float(bed.wire_length_m)
                            line_i = float(bed.line_current_a)
                        nec_a = 1.25 * line_i
                        brk = next(
                            (b for b in box_electric_heat.NEC_BREAKERS if b >= nec_a - 1e-6),
                            box_electric_heat.NEC_BREAKERS[-1],
                        )
                        safe = surf <= 14.0 and 2.0 <= pr <= 4.5
                        candidates.append(
                            {
                                "wire_gauge": gauge,
                                "surface_load_W_in2": round(surf, 2),
                                "pitch_ratio": round(pr, 2),
                                "wire_length_m": round(wl, 2),
                                "line_current_A": round(line_i, 1),
                                "nec_continuous_A": round(nec_a, 1),
                                "breaker_A": brk,
                                "kanthal_safe": safe,
                            }
                        )
                    except Exception:
                        continue
                safe_cands = [c for c in candidates if c["kanthal_safe"]]
                if safe_cands:
                    chosen = min(safe_cands, key=lambda c: float(c["surface_load_W_in2"]))
                elif candidates:
                    chosen = min(candidates, key=lambda c: float(c["surface_load_W_in2"]))
                else:
                    chosen = None
                if chosen is None:
                    elec_rows.append(
                        {
                            "study": "18B-electric-utility-matrix",
                            "model_id": mid,
                            "voltage_V": volts,
                            "phase": phase,
                            "status": "error",
                            "error": "No valid coil gauge in AWG 9..15",
                        }
                    )
                else:
                    elec_rows.append(
                        {
                            "study": "18B-electric-utility-matrix",
                            "model_id": mid,
                            "voltage_V": volts,
                            "phase": phase,
                            "status": "ok",
                            "best_wire_gauge": chosen["wire_gauge"],
                            "surface_load_W_in2": chosen["surface_load_W_in2"],
                            "pitch_ratio": chosen["pitch_ratio"],
                            "wire_length_m": chosen["wire_length_m"],
                            "line_current_A": chosen["line_current_A"],
                            "nec_continuous_A": chosen["nec_continuous_A"],
                            "breaker_A": chosen["breaker_A"],
                            "kanthal_safe": chosen["kanthal_safe"],
                            "valid_awg_count": len(safe_cands),
                        }
                    )
    _write_table(elec_rows, "wave18_electric_utility_matrix")
    _plot_wave18(prop_rows, elec_rows)
    _write_design_rules()

    ok_18b = sum(1 for r in elec_rows if r.get("status") == "ok")
    lines = [
        "## Wave 18 — Winter Propane Vaporization Limits & Electric Utility Supply Matrix",
        "",
        f"- **Evaluated:** {len(prop_rows)} propane tank/cylinder cases (0..60 F)"
        f" + {ok_18b}/{len(elec_rows)} electric supply configs.",
        "- **Outputs:** `wave18_propane_vaporization.csv/.json`,"
        " `wave18_electric_utility_matrix.csv/.json`,"
        " `plots/wave18_propane_freezeout_and_elec_supply.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 18A — Propane Cylinder & ASME Tank Sizing (`0 F` Freezing vs `60 F` Mild)",
        "",
        "| Model | Peak (BTU/h) | Gal/Fire | 0F Cyls (25%) | 60F Cyls (25%) "
        "| Min Tank @ 0F | Min Tank @ 60F |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for mid in gas_models_18a:
        r0 = next(r for r in prop_rows if r["model_id"] == mid and r["ambient_F"] == 0)
        r60 = next(r for r in prop_rows if r["model_id"] == mid and r["ambient_F"] == 60)
        t0 = f"{r0['min_asme_tank_gal']} gal" if r0["min_asme_tank_gal"] else ">1000 gal"
        t60 = f"{r60['min_asme_tank_gal']} gal" if r60["min_asme_tank_gal"] else ">1000 gal"
        lines.append(
            f"| `{mid}` | {r0['peak_BTU_hr']:,.0f} | {r0['propane_gal_fire']:.1f} "
            f"| {r0['min_100lb_cyls_25pct']} | {r60['min_100lb_cyls_25pct']} | {t0} | {t60} |"
        )
    lines.extend(
        [
            "",
            "### 18B — Electric Supply Matrix (`208/240/480 V`, `1ph/3ph`)",
            "",
            "| Model | Supply | Best AWG | Surf Load (W/in2) | Pitch | Line (A) "
            "| NEC 125% (A) | Breaker (A) | Kanthal Safe |",
            "|---|---|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for r in elec_rows:
        if r["status"] != "ok":
            lines.append(
                f"| `{r['model_id']}` | {r['voltage_V']}V {r['phase']}ph"
                " | err | - | - | - | - | - | False |"
            )
            continue
        lines.append(
            f"| `{r['model_id']}` | {r['voltage_V']}V {r['phase']}ph "
            f"| AWG {r['best_wire_gauge']} | {r['surface_load_W_in2']:.2f} "
            f"| {r['pitch_ratio']:.2f}x | {r['line_current_A']:.1f} "
            f"| {r['nec_continuous_A']:.1f} | {r['breaker_A']}A | {r['kanthal_safe']} |"
        )
    _append_summary("<!-- START:WAVE18 -->", "\n".join(lines))
    print(
        f"Wave 18 complete: {len(prop_rows)} propane + {ok_18b}/{len(elec_rows)} elec -> {OUT_DIR}"
    )
    return 0


def _plot_wave19(audit_rows: list[dict[str, Any]], comp_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.2, 6.8), constrained_layout=True)

    # Left panel: 19A Refractory k(800 C) vs Volumetric Heat Capacity rho*cp
    kind_colors = {
        "insulating_firebrick": "#16a34a",
        "dense_firebrick": "#dc2626",
        "fibre_blanket": "#2563eb",
        "backup_insulation": "#0891b2",
        "insulating_castable": "#d97706",
        "dense_castable": "#9333ea",
        "building_brick": "#b45309",
        "earth": "#65a30d",
        "stone": "#475569",
    }
    for r in audit_rows:
        if r.get("rho_cp_MJ_m3K") is None:
            continue
        k_val = float(r["k_800_W_mK"])
        rcp = float(r["rho_cp_MJ_m3K"])
        mkind = str(r["kind"])
        ax1.scatter(
            k_val,
            rcp,
            color=kind_colors.get(mkind, "#334155"),
            s=62,
            alpha=0.9,
            edgecolors="#0f172a",
            linewidths=0.5,
        )
    ann_offsets: dict[str, tuple[int, int]] = {
        "kaowool-blanket-8pcf": (8, 5),
        "cerachem-blanket-8pcf": (8, -10),
        "calcium-silicate-promasil-1100": (8, 5),
        "ifb-k23": (6, 7),
        "ifb-k26": (6, 6),
        "ifb-jm28": (6, -9),
        "kast-o-lite-30-li-plus": (-108, 6),
        "firebrick-high-duty-jet-dp": (-92, -22),
        "hard-firebrick-kx99": (-64, 10),
        "granite": (-32, -16),
    }
    for r in audit_rows:
        mid = str(r["material_id"])
        if mid in ann_offsets and r.get("rho_cp_MJ_m3K") is not None:
            ax1.annotate(
                mid,
                (float(r["k_800_W_mK"]), float(r["rho_cp_MJ_m3K"])),
                fontsize=6.8,
                xytext=ann_offsets[mid],
                textcoords="offset points",
            )
    handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=col, markersize=7, label=k)
        for k, col in kind_colors.items()
        if any(r["kind"] == k and r.get("rho_cp_MJ_m3K") is not None for r in audit_rows)
    ]
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlabel("Thermal Conductivity at 800 C (W/(m K), log scale)")
    ax1.set_ylabel("Volumetric Heat Capacity rho x cp (MJ/(m3 K), log scale)")
    ax1.set_title("19A: Library Refractory Thermal Mass vs Conductivity (800 C)")
    ax1.legend(handles=handles, fontsize=7.0, loc="lower right")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    # Right panel: 19B Composite wall interface temperature & backup max_service margin heatmap
    hot_labels = [
        "4.5in IFB K-26",
        "4.5in IFB JM-26",
        "4.5in IFB JM-28",
        "4.5in Kast-O-Lite 30",
        "4.5in Dense Firebrick",
        "9.0in Dense Firebrick",
    ]
    bak_labels = [
        "1in Kaowool 8pcf",
        "2in Kaowool 8pcf",
        "2in Cerachem 8pcf",
        "2in Promasil-1100",
        "2.5in BNZ-20 IFB",
        "4.5in K-23 IFB",
    ]
    rmap = {
        (str(r["hot_label"]), str(r["backup_label"])): r
        for r in comp_rows
        if r.get("status") == "ok"
    }
    grid = np.zeros((len(hot_labels), len(bak_labels)), dtype=float)
    iface_grid = np.zeros((len(hot_labels), len(bak_labels)), dtype=float)
    for i_h, hl in enumerate(hot_labels):
        for j_b, bl in enumerate(bak_labels):
            rec = rmap.get((hl, bl))
            grid[i_h, j_b] = float(rec["backup_margin_C"] or 0.0) if rec else np.nan
            iface_grid[i_h, j_b] = float(rec["interface_C"] or 0.0) if rec else np.nan

    norm = TwoSlopeNorm(vmin=-45.0, vcenter=0.0, vmax=520.0)
    im = ax2.imshow(grid, cmap="RdYlGn", norm=norm, aspect="auto")
    ax2.set_xticks(range(len(bak_labels)))
    ax2.set_xticklabels(bak_labels, rotation=24, ha="right", fontsize=7.6)
    ax2.set_yticks(range(len(hot_labels)))
    ax2.set_yticklabels(hot_labels, fontsize=7.8)
    for i_h in range(len(hot_labels)):
        for j_b in range(len(bak_labels)):
            m_c = grid[i_h, j_b]
            if_c = iface_grid[i_h, j_b]
            if math.isnan(m_c):
                ax2.text(j_b, i_h, "err", ha="center", va="center", fontsize=7.2)
                continue
            tag = "FAIL\n" if m_c < 0.0 else ""
            txt_col = "#ffffff" if (m_c < -25.0 or m_c > 390.0) else "#0f172a"
            ax2.text(
                j_b,
                i_h,
                f"{tag}{if_c:.0f}C\n({m_c:+.0f}C)",
                ha="center",
                va="center",
                fontsize=6.9,
                fontweight="bold" if m_c < 0.0 else "normal",
                color=txt_col,
            )
    cbar = fig.colorbar(im, ax=ax2, shrink=0.9)
    cbar.set_label("Backup Margin: max_service - interface (C)", fontsize=8.0)
    ax2.set_title("19B: Cone 10 (1285 C) Hot-Face / Backup Interface Safety")

    fig.savefig(PLOTS_DIR / "wave19_materials_and_interface_safety.png", dpi=160)
    plt.close(fig)


def run_wave19() -> int:
    # 19A: Full refractory material library audit
    mats = sorted(library.materials().values(), key=lambda m: (str(m.kind), str(m.id)))
    audit_rows: list[dict[str, Any]] = []
    for m in mats:
        dens = si(parse_quantity(m.density, "[mass] / [length] ** 3"), "kg/m**3")
        max_svc_c = (
            None
            if m.max_service_temperature is None
            else round(si(m.max_service_temperature, "degC"), 1)
        )
        k200 = float(m.k.k(473.15))
        k600 = float(m.k.k(873.15))
        k800 = float(m.k.k(1073.15))
        k1000 = float(m.k.k(1273.15))
        k1285 = float(m.k.k(1558.15))
        cp_800: float | None = None
        rcp_mj: float | None = None
        alpha_mm2: float | None = None
        eff: float | None = None
        if m.specific_heat is not None:
            hc = HeatCapacity(*m.specific_heat.to_points())
            cp_val = float(hc.cp(np.array([1073.15]))[0])
            cp_800 = round(cp_val, 1)
            rcp_mj = round(dens * cp_val / 1e6, 3)
            alpha_mm2 = round((k800 / (dens * cp_val)) * 1e6, 3)
            eff = round(math.sqrt(k800 * dens * cp_val), 1)
        audit_rows.append(
            {
                "study": "19A-material-audit",
                "material_id": m.id,
                "name": m.name,
                "kind": m.kind,
                "status": m.status,
                "density_kg_m3": round(dens, 1),
                "max_service_C": max_svc_c,
                "cone10_hot_face_ok": max_svc_c is not None and max_svc_c >= 1285.0,
                "has_specific_heat": m.specific_heat is not None,
                "k_200_W_mK": round(k200, 3),
                "k_600_W_mK": round(k600, 3),
                "k_800_W_mK": round(k800, 3),
                "k_1000_W_mK": round(k1000, 3),
                "k_1285_W_mK": round(k1285, 3),
                "cp_800_J_kgK": cp_800,
                "rho_cp_MJ_m3K": rcp_mj,
                "diffusivity_mm2_s": alpha_mm2,
                "effusivity_J_m2Ks05": eff,
            }
        )
    _write_table(audit_rows, "wave19_material_audit")

    # 19B: Composite wall interface over-temperature safety & 8h transient heat-soak matrix
    in_m = 0.0254
    t_inside = 1558.15  # 1285 C Cone 10
    t_ambient = 294.261  # 70 F
    surface = StillAirSurface("vertical", 1.2, 0.85)
    hot_specs = (
        ("ifb-k26", 4.5, "4.5in IFB K-26"),
        ("ifb-jm26", 4.5, "4.5in IFB JM-26"),
        ("ifb-jm28", 4.5, "4.5in IFB JM-28"),
        ("kast-o-lite-30-li-plus", 4.5, "4.5in Kast-O-Lite 30"),
        ("firebrick-high-duty-jet-dp", 4.5, "4.5in Dense Firebrick"),
        ("firebrick-high-duty-jet-dp", 9.0, "9.0in Dense Firebrick"),
    )
    bak_specs = (
        ("none", 0.0, "No Backup"),
        ("kaowool-blanket-8pcf", 1.0, "1in Kaowool 8pcf"),
        ("kaowool-blanket-8pcf", 2.0, "2in Kaowool 8pcf"),
        ("cerachem-blanket-8pcf", 2.0, "2in Cerachem 8pcf"),
        ("calcium-silicate-promasil-1100", 2.0, "2in Promasil-1100"),
        ("ifb-bnz20", 2.5, "2.5in BNZ-20 IFB"),
        ("ifb-k23", 4.5, "4.5in K-23 IFB"),
    )
    comp_rows: list[dict[str, Any]] = []
    for hot_id, hot_in, hot_label in hot_specs:
        hot_m = library.material(hot_id)
        hot_dens = si(parse_quantity(hot_m.density, "[mass] / [length] ** 3"), "kg/m**3")
        assert hot_m.specific_heat is not None
        hot_hc = HeatCapacity(*hot_m.specific_heat.to_points())
        for bak_id, bak_in, bak_label in bak_specs:
            bak_m = None if bak_id == "none" else library.material(bak_id)
            row: dict[str, Any] = {
                "study": "19B-composite-wall-safety",
                "hot_id": hot_id,
                "hot_in": hot_in,
                "hot_label": hot_label,
                "backup_id": bak_id,
                "backup_in": bak_in,
                "backup_label": bak_label,
                "status": "ok",
                "error": None,
            }
            try:
                slabs = [Slab(hot_m.id, hot_in * in_m, hot_m.k)]
                layers = [Layer(hot_m.id, hot_in * in_m, hot_m.k, hot_dens, hot_hc)]
                bak_max_c: float | None = None
                if bak_m is not None:
                    bak_dens = si(
                        parse_quantity(bak_m.density, "[mass] / [length] ** 3"), "kg/m**3"
                    )
                    assert bak_m.specific_heat is not None
                    bak_hc = HeatCapacity(*bak_m.specific_heat.to_points())
                    slabs.append(Slab(bak_m.id, bak_in * in_m, bak_m.k))
                    layers.append(Layer(bak_m.id, bak_in * in_m, bak_m.k, bak_dens, bak_hc))
                    if bak_m.max_service_temperature is not None:
                        bak_max_c = si(bak_m.max_service_temperature, "degC")

                w_res = solve_wall(slabs, t_inside, t_ambient, surface)
                iface_c = (w_res.interfaces[0] - 273.15) if w_res.interfaces else None
                margin_c = (
                    (bak_max_c - iface_c)
                    if (bak_max_c is not None and iface_c is not None)
                    else None
                )
                bak_safe = (margin_c >= 0.0) if margin_c is not None else True

                tw = TransientWall(layers, surface, t_ambient, t_ambient)
                in_j = stor_j = out_j = 0.0
                steps_8h = 96
                for st in range(1, steps_8h + 1):
                    fn = tw.prepare(300.0)
                    tc = t_ambient + (t_inside - t_ambient) * (st / steps_8h)
                    sr = fn(tc)
                    tw.commit(tc, sr.surface)
                    in_j += sr.heat_in
                    stor_j += sr.stored
                    out_j += sr.heat_out

                iface_8h_c: float | None = None
                margin_8h_c: float | None = None
                if bak_m is not None:
                    i0 = int(np.where(tw.owner == 0)[0][-1])
                    i1 = i0 + 1
                    t0_k = float(tw.temperatures[i0])
                    t1_k = float(tw.temperatures[i1])
                    g0 = float(hot_m.k.k(t0_k)) / (0.5 * float(tw.dx[i0]))
                    g1 = float(bak_m.k.k(t1_k)) / (0.5 * float(tw.dx[i1]))
                    iface_8h_c = ((t0_k * g0 + t1_k * g1) / (g0 + g1)) - 273.15
                    if bak_max_c is not None:
                        margin_8h_c = bak_max_c - iface_8h_c

                row.update(
                    {
                        "steady_flux_W_m2": round(float(w_res.heat_flow), 1),
                        "cold_face_C": round(float(w_res.surface) - 273.15, 1),
                        "interface_C": _round_opt(iface_c, 1),
                        "backup_max_C": _round_opt(bak_max_c, 1),
                        "backup_margin_C": _round_opt(margin_c, 1),
                        "backup_safe": bak_safe,
                        "transient_heat_in_8h_MJ_m2": round(in_j / 1e6, 2),
                        "transient_stored_8h_MJ_m2": round(stor_j / 1e6, 2),
                        "transient_lost_8h_MJ_m2": round(out_j / 1e6, 2),
                        "transient_cold_8h_C": round(float(tw.t_surface) - 273.15, 1),
                        "transient_interface_8h_C": _round_opt(iface_8h_c, 1),
                        "transient_margin_8h_C": _round_opt(margin_8h_c, 1),
                    }
                )
            except Exception as exc:
                row["status"] = "error"
                row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
            comp_rows.append(row)

    _write_table(comp_rows, "wave19_composite_wall_matrix")
    _plot_wave19(audit_rows, comp_rows)
    _write_design_rules()

    ok_comp = [r for r in comp_rows if r.get("status") == "ok"]
    backed = [r for r in ok_comp if r.get("backup_id") != "none"]
    unsafe = [r for r in backed if not r.get("backup_safe")]
    lines = [
        "## Wave 19 — Refractory Material Library Audit & Composite Wall Interface Safety",
        "",
        f"- **Evaluated:** {len(audit_rows)} library materials (`19A`) +"
        f" {len(ok_comp)}/{len(comp_rows)} Cone 10 (`1285 C`) composite wall assemblies"
        f" (`19B`, `{len(unsafe)}/{len(backed)}` backed walls exceed backup `max_service`"
        " at steady state).",
        "- **Outputs:** `wave19_material_audit.csv/.json`,"
        " `wave19_composite_wall_matrix.csv/.json`,"
        " `plots/wave19_materials_and_interface_safety.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 19B — Cone 10 Composite Wall Steady Interface & 8-Hour Transient Matrix",
        "",
        "| Hot Face | Backup | Flux (W/m2) | Cold (C) | Interface (C) "
        "| Bak Max (C) | Margin (C) | Safe | 8h In (MJ/m2) | 8h Iface (C) |",
        "|---|---|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for r in comp_rows:
        if r.get("status") != "ok":
            lines.append(
                f"| {r['hot_label']} | {r['backup_label']} | err | - | - | - | - | False | - | - |"
            )
            continue
        ifc = f"{r['interface_C']:.0f}" if r["interface_C"] is not None else "-"
        bmx = f"{r['backup_max_C']:.0f}" if r["backup_max_C"] is not None else "-"
        mrg = f"{r['backup_margin_C']:+.0f}" if r["backup_margin_C"] is not None else "-"
        i8h = (
            f"{r['transient_interface_8h_C']:.0f}"
            if r["transient_interface_8h_C"] is not None
            else "-"
        )
        lines.append(
            f"| {r['hot_label']} | {r['backup_label']} | {r['steady_flux_W_m2']:.0f} "
            f"| {r['cold_face_C']:.1f} | {ifc} | {bmx} | {mrg} | {r['backup_safe']} "
            f"| {r['transient_heat_in_8h_MJ_m2']:.1f} | {i8h} |"
        )
    _append_summary("<!-- START:WAVE19 -->", "\n".join(lines))
    print(
        f"Wave 19 complete: {len(audit_rows)} mats + {len(ok_comp)}/{len(comp_rows)} walls"
        f" -> {OUT_DIR}"
    )
    return 0


def _wave20_soak_job(spec: tuple[str, str, dict[str, str] | None]) -> list[dict[str, Any]]:
    label_id, file_id, changes = spec
    p = RESOLVED_DIR / f"{file_id}.yaml"
    ckpts = (0, 30, 60, 120, 240)
    try:
        kiln: Any = build.varied(p, changes, basis="wave20-soak")
        sim = _simulate_ramp_and_soak(kiln, schedule_kind="flat-out", soak_checkpoints=ckpts)
        ramp = sim["ramp"]
        ft = _fuel_type(kiln)
        out: list[dict[str, Any]] = []
        for rec in sim["soak"]:
            out.append(
                {
                    "study": "20A-cone10-soak-penalty",
                    "model_id": label_id,
                    "kind": str(kiln.kind),
                    "fuel_type": ft,
                    "status": "ok",
                    "error": None,
                    "ramp_time_h": ramp["ramp_time_h"],
                    "ramp_gross_MJ": ramp["ramp_gross_MJ"],
                    **rec,
                }
            )
        return out
    except Exception as exc:
        return [
            {
                "study": "20A-cone10-soak-penalty",
                "model_id": label_id,
                "soak_min": m,
                "status": "error",
                "error": f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}",
            }
            for m in ckpts
        ]


def _wave20_sched_job(spec: tuple[str, str]) -> dict[str, Any]:
    mid, sched = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "20B-controlled-ramp-schedules",
        "model_id": mid,
        "schedule": sched,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        sim = _simulate_ramp_and_soak(kiln, schedule_kind=sched, soak_checkpoints=())
        ramp = sim["ramp"]
        row.update(
            {
                "kind": str(kiln.kind),
                "fuel_type": _fuel_type(kiln),
                "gross_energy_MJ": ramp["ramp_gross_MJ"],
                **ramp,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave20(soak_rows: list[dict[str, Any]], sched_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.6, 6.5), constrained_layout=True)

    # Left panel: 20A Peak Cone-10 soak penalty vs hold duration
    ok_s = [r for r in soak_rows if r.get("status") == "ok"]
    by_m: dict[str, list[dict[str, Any]]] = {}
    for r in ok_s:
        by_m.setdefault(str(r["model_id"]), []).append(r)

    end_pts: list[tuple[float, str, str]] = []
    for mid, mrows in sorted(by_m.items()):
        mrows.sort(key=lambda r: int(r["soak_min"]))
        col = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        ls = "--" if mid == "electric-car-45" else ("-." if "bowen" in mid else "-")
        if mid == "electric-car-45":
            col = "#7c3aed"
        xs = [int(r["soak_min"]) for r in mrows]
        ys = [float(r["soak_penalty_pct"]) for r in mrows]
        ax1.plot(xs, ys, marker="o", linestyle=ls, linewidth=1.8, color=col, label=mid)
        end_pts.append((ys[-1], mid, col))

    # Separate closely spaced 240-min endpoint labels vertically so none collide
    end_pts.sort(key=lambda item: item[0])
    placed_y: list[float] = []
    min_gap = 2.6
    for y_raw, mid, col in end_pts:
        y_lbl = y_raw
        for py in placed_y:
            if abs(y_lbl - py) < min_gap:
                y_lbl = py + min_gap
        placed_y.append(y_lbl)
        short = mid.replace("example-", "ex-").replace("+2in-kaowool", "+KW")
        ax1.annotate(
            f"{short} (+{y_raw:.1f}%)",
            xy=(240, y_raw),
            xytext=(247, y_lbl),
            fontsize=6.9,
            color=col,
            va="center",
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_lbl - y_raw) > 0.6
            else None,
        )

    max_pen = max((float(r["soak_penalty_pct"]) for r in ok_s), default=40.0)
    ax1.set_xlim(-8, 345)
    ax1.set_ylim(-1.0, max(max_pen, placed_y[-1] if placed_y else max_pen) * 1.12)
    ax1.set_xticks([0, 30, 60, 120, 240])
    ax1.set_xlabel("Cone 10 Soak / Hold Duration (minutes)")
    ax1.set_ylabel("Soak Energy Added Above Ramp Energy (%)")
    ax1.set_title("20A: Peak Cone-10 Soak Energy Tax (0 to 240 Minutes)")
    ax1.legend(fontsize=7.0, loc="upper left")
    ax1.grid(True, linestyle=":", alpha=0.45)

    # Right panel: 20B Controlled ceramic ramp schedules (% extra fuel vs flat-out)
    sched_order = ("150C/h", "150->60C/h", "100C/h", "60C/h")
    sched_cols = {
        "150C/h": "#38bdf8",
        "150->60C/h": "#2563eb",
        "100C/h": "#f59e0b",
        "60C/h": "#dc2626",
    }
    kiln_order = [
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "olsen-50-patent",
        "kahler-salt",
    ]
    rmap20b = {
        (str(r["model_id"]), str(r["schedule"])): r for r in sched_rows if r.get("status") == "ok"
    }
    kx = list(range(len(kiln_order)))
    bw = 0.19
    for idx_s, sc in enumerate(sched_order):
        offs = (idx_s - 1.5) * bw
        xs_s = [float(i) + offs for i in kx]
        ys_s = [
            float(rmap20b[(m, sc)]["energy_vs_flatout_pct"]) if (m, sc) in rmap20b else 0.0
            for m in kiln_order
        ]
        ax2.bar(xs_s, ys_s, width=bw, color=sched_cols[sc], alpha=0.9, label=sc)
        if sc in ("150->60C/h", "60C/h"):
            for xv, yv in zip(xs_s, ys_s, strict=True):
                ax2.text(
                    xv,
                    max(yv, 0.0) + 1.2,
                    f"{yv:+.0f}%",
                    ha="center",
                    va="bottom",
                    fontsize=6.5,
                )

    max_sc = max(
        (float(r["energy_vs_flatout_pct"]) for r in sched_rows if r.get("status") == "ok"),
        default=60.0,
    )
    ax2.axhline(0.0, color="#334155", linewidth=0.9)
    ax2.set_xticks(kx)
    ax2.set_xticklabels(
        [m.replace("example-", "ex-") for m in kiln_order],
        rotation=20,
        ha="right",
        fontsize=7.6,
    )
    ax2.set_ylim(-6.0, max_sc * 1.18)
    ax2.set_ylabel("Extra Energy Required vs Flat-Out Firing (%)")
    ax2.set_title("20B: Controlled Ramp Schedule Energy Penalty vs Full-Fire")
    ax2.legend(fontsize=7.5, loc="upper left")
    ax2.grid(axis="y", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave20_soak_and_ramp_schedules.png", dpi=160)
    plt.close(fig)


def run_wave20() -> int:
    soak_specs: list[tuple[str, str, dict[str, str] | None]] = [
        ("skutt-km-1227-3", "skutt-km-1227-3", None),
        ("example-electric-front-loader", "example-electric-front-loader", None),
        ("electric-car-45", "electric-car-45", None),
        ("kahler-salt", "kahler-salt", None),
        ("olsen-50-patent", "olsen-50-patent", None),
        ("pnw-hybrid-crossdraft", "pnw-hybrid-crossdraft", None),
        ("example-catenary-gas-kiln", "example-catenary-gas-kiln", None),
        (
            "bowen-mountain+2in-kaowool",
            "bowen-mountain",
            {
                "chamber.backup": "2 in",
                "chamber.backup_material": "kaowool-blanket-8pcf",
                "arch.backup": "2 in",
                "arch.backup_material": "kaowool-blanket-8pcf",
            },
        ),
    ]
    workers_a = max(1, min(len(soak_specs), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers_a) as pool:
        soak_lists = list(pool.map(_wave20_soak_job, soak_specs))
    soak_rows = [r for sub in soak_lists for r in sub]
    _write_table(soak_rows, "wave20_soak_penalties")

    sched_models = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "kahler-salt",
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
    )
    sched_kinds = ("flat-out", "150C/h", "150->60C/h", "100C/h", "60C/h")
    sched_specs = [(m, sc) for m in sched_models for sc in sched_kinds]
    workers_b = max(1, min(len(sched_specs), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers_b) as pool:
        sched_rows = list(pool.map(_wave20_sched_job, sched_specs))

    flat_map = {
        str(r["model_id"]): r
        for r in sched_rows
        if r.get("status") == "ok" and r.get("schedule") == "flat-out"
    }
    for r in sched_rows:
        if r.get("status") != "ok":
            continue
        ref = flat_map.get(str(r["model_id"]))
        if ref and float(ref["gross_energy_MJ"]) > 0.0:
            pct = 100.0 * (float(r["gross_energy_MJ"]) / float(ref["gross_energy_MJ"]) - 1.0)
            r["energy_vs_flatout_pct"] = round(pct, 2)
        else:
            r["energy_vs_flatout_pct"] = None
    _write_table(sched_rows, "wave20_ramp_schedules")

    _plot_wave20(soak_rows, sched_rows)
    _write_design_rules()

    ok_a = sum(1 for r in soak_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in sched_rows if r.get("status") == "ok")
    lines = [
        "## Wave 20 — Peak Cone-10 Soak Energy Penalty & Controlled Ceramic Ramp Schedules",
        "",
        f"- **Evaluated:** {ok_a}/{len(soak_rows)} Cone 10 soak checkpoints (`0..240 min`) +"
        f" {ok_b}/{len(sched_rows)} controlled ramp schedules (`150 / 150->60 / 100 / 60 C/h`).",
        "- **Outputs:** `wave20_soak_penalties.csv/.json`, `wave20_ramp_schedules.csv/.json`,"
        " `plots/wave20_soak_and_ramp_schedules.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 20A — Peak Cone-10 Hold Penalty (`60 min` vs `240 min`)",
        "",
        "| Model | Fuel | Ramp (h) | Ramp (MJ) | Hold Rate (MJ/h) | 60m Duty "
        "| 60m Pen | 240m Pen | 240m Skin (C) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label_id, _, _ in soak_specs:
        s60 = next(
            (
                r
                for r in soak_rows
                if r["model_id"] == label_id and r.get("soak_min") == 60 and r.get("status") == "ok"
            ),
            None,
        )
        s240 = next(
            (
                r
                for r in soak_rows
                if r["model_id"] == label_id
                and r.get("soak_min") == 240
                and r.get("status") == "ok"
            ),
            None,
        )
        if not s60 or not s240:
            lines.append(f"| `{label_id}` | err | - | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{label_id}` | {s60['fuel_type']} | {s60['ramp_time_h']:.2f} "
            f"| {s60['ramp_gross_MJ']:.0f} | {s60['soak_power_rate_MJ_h']:.1f} "
            f"| {s60['soak_duty_pct']:.1f}% | +{s60['soak_penalty_pct']:.1f}% "
            f"| +{s240['soak_penalty_pct']:.1f}% | {s240['skin_at_end_C']:.1f} |"
        )
    lines.extend(
        [
            "",
            "### 20B — Controlled Ramp Schedule Tax vs Flat-Out",
            "",
            "| Model | Flat-Out (h / MJ) | 150C/h vs Flat | 150->60C/h vs Flat "
            "| 100C/h vs Flat | 60C/h vs Flat | 60C/h Time (h) |",
            "|---|---|---|---|---|---|---:|",
        ]
    )
    for m in sched_models:
        sub = {
            str(r["schedule"]): r
            for r in sched_rows
            if r["model_id"] == m and r.get("status") == "ok"
        }
        if "flat-out" not in sub:
            lines.append(f"| `{m}` | err | - | - | - | - | - |")
            continue
        sf = sub["flat-out"]
        v150 = f"{sub['150C/h']['energy_vs_flatout_pct']:+.1f}%" if "150C/h" in sub else "-"
        v2s = f"{sub['150->60C/h']['energy_vs_flatout_pct']:+.1f}%" if "150->60C/h" in sub else "-"
        v100 = f"{sub['100C/h']['energy_vs_flatout_pct']:+.1f}%" if "100C/h" in sub else "-"
        v60 = f"{sub['60C/h']['energy_vs_flatout_pct']:+.1f}%" if "60C/h" in sub else "-"
        t60 = f"{sub['60C/h']['ramp_time_h']:.1f}" if "60C/h" in sub else "-"
        lines.append(
            f"| `{m}` | {sf['ramp_time_h']:.2f}h / {sf['gross_energy_MJ']:.0f}MJ "
            f"| {v150} | {v2s} | {v100} | {v60} | {t60} |"
        )
    _append_summary("<!-- START:WAVE20 -->", "\n".join(lines))
    print(
        f"Wave 20 complete: {ok_a}/{len(soak_rows)} soak + {ok_b}/{len(sched_rows)} sched"
        f" -> {OUT_DIR}"
    )
    return 0
