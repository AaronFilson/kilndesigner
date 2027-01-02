# pyright: reportPrivateUsage=false
"""Performance study waves 1 through 10."""

from __future__ import annotations

import itertools
import json
import math
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import yaml

from kilndesigner import library
from kilndesigner.resolved import (
    bizen_heat,
    box_electric_heat,
    build,
    climbing_heat,
    elements,
    fast_fire_heat,
    groundhog_heat,
    round_electric,
)
from kilndesigner.resolved import (
    synthesize as synth_mod,
)
from kilndesigner.units import si
from kilndesigner.v2.synthesize import KilnDesignBrief

from .common import (
    AMBIENT_F,
    ELEVATION_FT,
    FAMILY_COLORS,
    OUT_DIR,
    PLOTS_DIR,
    RESOLVED_DIR,
    WAVE2_MODELS,
    Line2D,
    _append_summary,
    _fuel_type,
    _run_firing_budget,
    _run_jobs,
    _write_table,
    evaluate_kiln,
    evaluate_loaded_kiln,
    plt,
)
from .design_rules import _write_design_rules


def _plot_wave1(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok_rows = [r for r in rows if r.get("status") == "ok"]
    ok_rows.sort(key=lambda r: (str(r["kind"]), float(r["chamber_vol_ft3"])))
    labels = [f"{r['model_id']}\n({r['kind']})" for r in ok_rows]
    x = list(range(len(ok_rows)))

    # Plot 1: Gross Firing Energy Budget Share (%) stacked bar chart
    fig, ax = plt.subplots(figsize=(15, 6.2), constrained_layout=True)
    ware = [float(r["ware_efficiency_pct"] or 0.0) for r in ok_rows]
    stor = [float(r["shell_storage_pct"] or 0.0) for r in ok_rows]
    loss = [float(r["shell_loss_pct"] or 0.0) for r in ok_rows]
    flue = [float(r["flue_loss_pct"] or 0.0) for r in ok_rows]
    ax.bar(x, ware, label="Ware & Shelves Heat (%)", color="#16a34a")
    ax.bar(x, stor, bottom=ware, label="Brick Shell Storage (%)", color="#f59e0b")
    b2 = [w + s for w, s in zip(ware, stor, strict=True)]
    ax.bar(x, loss, bottom=b2, label="Shell Exterior Loss (%)", color="#dc2626")
    b3 = [v + val for v, val in zip(b2, loss, strict=True)]
    ax.bar(x, flue, bottom=b3, label="Flue Gas Enthalpy Loss (%)", color="#64748b")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=42, ha="right", fontsize=7.5)
    ax.set_ylabel("Share of Gross Firing Input (%)")
    ax.set_ylim(0, 105)
    ax.set_title("Wave 1 — Real-Solver Transient Energy Budget Across All 27 Kiln Models")
    ax.legend(loc="upper right", ncols=4, fontsize=8.5)
    ax.grid(axis="y", linestyle=":", alpha=0.5)
    fig.savefig(PLOTS_DIR / "wave1_energy_budget_by_family.png", dpi=160)
    plt.close(fig)

    # Plot 2: Specific Steady Heat Loss (W/ft3) & Time to Target (h)
    offsets = [(5, 4), (5, -8), (-44, 5), (-44, -9)]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 6.0), constrained_layout=True)
    for idx, r in enumerate(ok_rows):
        color = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        short = str(r["model_id"]).replace("updraft-test-", "ut-").replace("example-", "ex-")
        off = offsets[idx % len(offsets)]
        ax1.scatter(
            float(r["chamber_vol_ft3"]),
            float(r["specific_loss_W_ft3"]),
            color=color,
            s=62,
            alpha=0.9,
        )
        ax1.annotate(
            short,
            (float(r["chamber_vol_ft3"]), float(r["specific_loss_W_ft3"])),
            fontsize=6.5,
            xytext=off,
            textcoords="offset points",
        )
        if r["time_to_target_h"] is not None:
            ax2.scatter(
                float(r["chamber_vol_ft3"]),
                float(r["time_to_target_h"]),
                color=color,
                s=62,
                alpha=0.9,
            )
            ax2.annotate(
                short,
                (float(r["chamber_vol_ft3"]), float(r["time_to_target_h"])),
                fontsize=6.5,
                xytext=off,
                textcoords="offset points",
            )
    ax1.set_xscale("log")
    ax1.set_xlabel("Chamber Volume (cu ft, log scale)")
    ax1.set_ylabel("Steady Loss Intensity at Rating (W / cu ft)")
    ax1.set_title("Specific Steady Heat Loss vs Scale")
    ax1.grid(True, which="both", linestyle=":", alpha=0.4)

    ax2.set_xscale("log")
    ax2.set_xlabel("Chamber Volume (cu ft, log scale)")
    ax2.set_ylabel("Full-Power Loaded Time to Target (h)")
    ax2.set_title("Firing Time to Target vs Scale")
    ax2.grid(True, which="both", linestyle=":", alpha=0.4)
    handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=c, markersize=7, label=k)
        for k, c in FAMILY_COLORS.items()
    ]
    fig.legend(
        handles=handles, loc="lower center", ncols=6, fontsize=7.5, bbox_to_anchor=(0.5, -0.06)
    )
    fig.savefig(PLOTS_DIR / "wave1_specific_loss_and_climb.png", dpi=160, bbox_inches="tight")
    plt.close(fig)

    # Plot 3: Exposed-Air Skin Temp vs Specific Energy per kg Load
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 6.0), constrained_layout=True)
    for idx, r in enumerate(ok_rows):
        color = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        short = str(r["model_id"]).replace("updraft-test-", "ut-").replace("example-", "ex-")
        off = offsets[idx % len(offsets)]
        ax1.scatter(
            float(r["max_air_skin_C"]),
            float(r["specific_loss_W_ft3"]),
            color=color,
            s=62,
        )
        ax1.annotate(
            short,
            (float(r["max_air_skin_C"]), float(r["specific_loss_W_ft3"])),
            fontsize=6.5,
            xytext=off,
            textcoords="offset points",
        )
        if r["specific_energy_MJ_kg_load"] is not None:
            ax2.scatter(
                float(r["ware_efficiency_pct"] or 0.0),
                float(r["specific_energy_MJ_kg_load"]),
                color=color,
                s=62,
            )
            ax2.annotate(
                short,
                (float(r["ware_efficiency_pct"] or 0.0), float(r["specific_energy_MJ_kg_load"])),
                fontsize=6.5,
                xytext=off,
                textcoords="offset points",
            )
    ax1.axvline(60.0, color="#16a34a", linestyle="--", linewidth=1.0, label="60 C touch safe")
    ax1.axvline(150.0, color="#dc2626", linestyle="--", linewidth=1.0, label="150 C studio heat")
    ax1.legend(fontsize=7.5, loc="upper right")
    ax1.set_xlabel("Max Exposed-Air Outside Skin Temp (C)")
    ax1.set_ylabel("Steady Loss Intensity (W / cu ft)")
    ax1.set_title("Exposed Cold-Face Skin Temp vs Shell Loss")
    ax1.grid(True, linestyle=":", alpha=0.4)

    ax2.set_xlabel("Ware + Shelf Thermal Efficiency (%)")
    ax2.set_ylabel("Gross Firing Energy per kg Load (MJ / kg)")
    ax2.set_title("Firing Fuel/Power Economy vs Ware Efficiency")
    ax2.grid(True, linestyle=":", alpha=0.4)
    fig.savefig(PLOTS_DIR / "wave1_skin_temp_and_efficiency.png", dpi=160)
    plt.close(fig)


def _plot_wave2(elev_rows: list[dict[str, Any]], amb_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    # Elevation plot: normalized % change in draft surplus/lift and time to target vs 0 ft
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.0, 5.6), constrained_layout=True)
    by_model_e: dict[str, list[dict[str, Any]]] = {}
    for r in elev_rows:
        if r.get("status") == "ok":
            by_model_e.setdefault(str(r["model_id"]), []).append(r)

    for model_id, mrows in sorted(by_model_e.items()):
        mrows.sort(key=lambda r: int(r["elevation_ft"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        elevs = [int(r["elevation_ft"]) for r in mrows]
        draft0 = mrows[0]["draft_surplus_Pa"]
        if draft0 is None or draft0 == 0:
            draft0 = mrows[0]["draft_lift_Pa"]
        if draft0 is not None and draft0 != 0:
            vals = [
                100.0
                * (
                    float(
                        r["draft_surplus_Pa"]
                        if r["draft_surplus_Pa"] is not None
                        else r["draft_lift_Pa"]
                    )
                    - float(draft0)
                )
                / abs(float(draft0))
                for r in mrows
            ]
            ax1.plot(elevs, vals, marker="o", label=f"{model_id} ({mrows[0]['kind']})", color=color)

        t0 = mrows[0]["time_to_target_h"]
        if t0 is not None and float(t0) > 0:
            tvals = [
                100.0 * (float(r["time_to_target_h"]) - float(t0)) / float(t0)
                if r["time_to_target_h"] is not None
                else 0.0
                for r in mrows
            ]
            ax2.plot(elevs, tvals, marker="s", label=model_id, color=color)

    ax1.axhline(0.0, color="#94a3b8", linewidth=1.0, linestyle="--")
    ax1.set_xlabel("Site Elevation (ft)")
    ax1.set_ylabel("Draft Surplus / Lift Change vs Sea Level (%)")
    ax1.set_title("Chimney Draft & Pressure Sensitivity to Elevation (0..8,000 ft)")
    ax1.legend(fontsize=7.2, loc="best")
    ax1.grid(True, linestyle=":", alpha=0.45)

    ax2.axhline(0.0, color="#94a3b8", linewidth=1.0, linestyle="--")
    ax2.set_xlabel("Site Elevation (ft)")
    ax2.set_ylabel("Firing Time Change vs Sea Level (%)")
    ax2.set_title("Cone 10/8 Firing Climb Time Change vs Elevation")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave2_elevation_draft_impact.png", dpi=160)
    plt.close(fig)

    # Ambient plot: % change in steady loss & gross firing energy vs 70 F baseline
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.0, 5.6), constrained_layout=True)
    by_model_a: dict[str, list[dict[str, Any]]] = {}
    for r in amb_rows:
        if r.get("status") == "ok":
            by_model_a.setdefault(str(r["model_id"]), []).append(r)

    for model_id, mrows in sorted(by_model_a.items()):
        mrows.sort(key=lambda r: int(r["ambient_F"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        temps = [int(r["ambient_F"]) for r in mrows]
        base = next((r for r in mrows if int(r["ambient_F"]) == 70), mrows[0])
        l0 = float(base["steady_loss_W"])
        e0 = base["gross_energy_MJ"]
        ax1.plot(
            temps,
            [100.0 * (float(r["steady_loss_W"]) - l0) / l0 for r in mrows],
            marker="o",
            label=f"{model_id} ({mrows[0]['kind']})",
            color=color,
        )
        if e0 is not None and float(e0) > 0:
            ax2.plot(
                temps,
                [
                    100.0 * (float(r["gross_energy_MJ"]) - float(e0)) / float(e0)
                    for r in mrows
                    if r["gross_energy_MJ"] is not None
                ],
                marker="s",
                label=model_id,
                color=color,
            )

    ax1.axhline(0.0, color="#94a3b8", linewidth=1.0, linestyle="--")
    ax1.set_xlabel("Ambient Temperature (degF)")
    ax1.set_ylabel("Steady Loss Change vs 70 degF (%)")
    ax1.set_title("Steady Shell Loss Shift Across 30..110 degF Ambient")
    ax1.legend(fontsize=7.2, loc="best")
    ax1.grid(True, linestyle=":", alpha=0.45)

    ax2.axhline(0.0, color="#94a3b8", linewidth=1.0, linestyle="--")
    ax2.set_xlabel("Ambient Temperature (degF)")
    ax2.set_ylabel("Gross Energy Change vs 70 degF (%)")
    ax2.set_title("Total Firing Energy Shift Across 30..110 degF Ambient")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave2_ambient_winter_summer.png", dpi=160)
    plt.close(fig)


def _plot_wave5(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]

    # Plot 1: Chimney height vs Draft & Stack exit T / climb time
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.7), constrained_layout=True)
    s5a = [r for r in ok if r.get("study") == "5A-chimney-height"]
    by_m: dict[str, list[dict[str, Any]]] = {}
    for r in s5a:
        by_m.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m.items()):
        mrows.sort(key=lambda r: float(r["stack_ft"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        hs = [float(r["stack_ft"]) for r in mrows]
        draft_vals = [
            float(
                r["draft_surplus_Pa"] if r["draft_surplus_Pa"] is not None else r["draft_lift_Pa"]
            )
            for r in mrows
        ]
        ax1.plot(hs, draft_vals, marker="o", label=f"{mid} ({mrows[0]['kind']})", color=color)
        exits = [float(r["stack_exit_C"]) for r in mrows if r["stack_exit_C"] is not None]
        hs_ex = [float(r["stack_ft"]) for r in mrows if r["stack_exit_C"] is not None]
        if exits:
            ax2.plot(hs_ex, exits, marker="s", label=mid, color=color)
    ax1.axhline(0.0, color="#64748b", linestyle="--", linewidth=1.0)
    ax1.set_xlabel("Chimney Stack Height (ft)")
    ax1.set_ylabel("Chimney Draft Surplus / Lift at Rating (Pa)")
    ax1.set_title("Chimney Height vs Draft Authority (6..35 ft)")
    ax1.legend(fontsize=7.3, loc="best")
    ax1.grid(True, linestyle=":", alpha=0.45)

    ax2.set_xlabel("Chimney Stack Height (ft)")
    ax2.set_ylabel("Chimney Top Exhaust Gas Temperature (C)")
    ax2.set_title("Stack Cooling Along Height (Exit Temperature)")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave5_chimney_height_curves.png", dpi=160)
    plt.close(fig)

    # Plot 2: Exit flue choking (5B) & Stack bore/material (5C)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.7), constrained_layout=True)
    s5b = [r for r in ok if r.get("study") == "5B-exit-flue-choking"]
    by_m2: dict[str, list[dict[str, Any]]] = {}
    for r in s5b:
        by_m2.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m2.items()):
        mrows.sort(key=lambda r: float(r["flue_area_in2"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        ax1.plot(
            [float(r["flue_area_in2"]) for r in mrows],
            [
                float(
                    r["draft_surplus_Pa"]
                    if r["draft_surplus_Pa"] is not None
                    else r["draft_lift_Pa"]
                )
                for r in mrows
            ],
            marker="o",
            label=f"{mid} ({mrows[0]['kind']})",
            color=color,
        )
    ax1.axhline(0.0, color="#dc2626", linestyle="--", linewidth=1.1, label="0 Pa Neutral Draft")
    ax1.set_xlabel("Total Exit-Flue Open Area (sq in)")
    ax1.set_ylabel("Draft Surplus / Lift at Rating (Pa)")
    ax1.set_title("Exit-Flue Sizing & Updraft Zero-Draft Crossing")
    ax1.legend(fontsize=7.3, loc="best")
    ax1.grid(True, linestyle=":", alpha=0.45)

    s5c = [r for r in ok if r.get("study") == "5C-stack-material-and-bore"]
    by_m3: dict[str, list[dict[str, Any]]] = {}
    for r in s5c:
        by_m3.setdefault(f"{r['model_id']}:{r['sub']}", []).append(r)
    for key, mrows in sorted(by_m3.items()):
        if ":bore" in key:
            mrows.sort(key=lambda r: float(r["bore_in2"]))
            color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
            ax2.plot(
                [float(r["bore_in2"]) for r in mrows],
                [
                    float(
                        r["draft_surplus_Pa"]
                        if r["draft_surplus_Pa"] is not None
                        else r["draft_lift_Pa"]
                    )
                    for r in mrows
                ],
                marker="s",
                label=key.replace(":bore", ""),
                color=color,
            )
    ax2.axhline(0.0, color="#dc2626", linestyle="--", linewidth=1.0)
    ax2.set_xlabel("Chimney Flue Internal Bore Area (sq in)")
    ax2.set_ylabel("Draft Surplus / Lift at Rating (Pa)")
    ax2.set_title("Chimney Bore Area vs Draft Surplus / Lift")
    ax2.legend(fontsize=7.5, loc="best")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave5_exit_flue_choking_and_stack_material.png", dpi=160)
    plt.close(fig)


def _plot_wave6(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]

    # Plot 1: Arch rise / crown (6A) & High-mass horizon peak chamber T (6B)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.7), constrained_layout=True)
    s6a = [r for r in ok if r.get("study") == "6A-arch-geometry"]
    by_m1: dict[str, list[dict[str, Any]]] = {}
    for r in s6a:
        by_m1.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m1.items()):
        mrows.sort(key=lambda r: float(r["chamber_vol_ft3"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        ax1.plot(
            [float(r["chamber_vol_ft3"]) for r in mrows],
            [float(r["specific_loss_W_ft3"]) for r in mrows],
            marker="o",
            label=f"{mid} ({mrows[0]['kind']})",
            color=color,
        )
    ax1.set_xlabel("Chamber Volume Across Arch Rise / Crown Sweep (cu ft)")
    ax1.set_ylabel("Steady Loss Intensity (W / cu ft)")
    ax1.set_title("Arch Rise / Crown Height vs Specific Heat Loss")
    ax1.legend(fontsize=7.3, loc="best")
    ax1.grid(True, linestyle=":", alpha=0.45)

    s6b = [r for r in ok if r.get("study") == "6B-high-mass-horizon"]
    labels6b = [f"{r['model_id']}\n{r['variant']}" for r in s6b]
    xs6b = list(range(len(s6b)))
    colors6b = ["#16a34a" if r["reached"] else "#f59e0b" for r in s6b]
    bars = ax2.bar(xs6b, [float(r["peak_chamber_C"] or 0.0) for r in s6b], color=colors6b)
    ax2.axhline(1285.0, color="#dc2626", linestyle="--", linewidth=1.1, label="Cone 10 (1285 C)")
    for b_rect, r in zip(bars, s6b, strict=True):
        lbl = f"{r['time_to_target_h']:.1f}h" if r["reached"] else f"{r['limit_h']:.0f}h cap"
        ax2.text(
            b_rect.get_x() + b_rect.get_width() / 2,
            b_rect.get_height() + 18,
            lbl,
            ha="center",
            fontsize=6.8,
        )
    ax2.set_xticks(xs6b)
    ax2.set_xticklabels(labels6b, rotation=32, ha="right", fontsize=7.0)
    ax2.set_ylim(0, 1480)
    ax2.set_ylabel("Peak Chamber Temperature Reached (C)")
    ax2.set_title("72-96h High-Mass Horizon: True Stall vs Long Climb")
    ax2.legend(fontsize=7.5, loc="lower right")
    ax2.grid(axis="y", linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave6_arch_and_high_mass_horizon.png", dpi=160)
    plt.close(fig)

    # Plot 2: Synthesized frontier vs 27 catalog baselines
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 5.8), constrained_layout=True)
    w1_path = OUT_DIR / "wave1_catalog_baseline.json"
    if w1_path.exists():
        w1 = [r for r in json.loads(w1_path.read_text(encoding="utf-8")) if r.get("status") == "ok"]
        for r in w1:
            color = FAMILY_COLORS.get(str(r["kind"]), "#94a3b8")
            ax1.scatter(
                float(r["chamber_vol_ft3"]),
                float(r["specific_loss_W_ft3"]),
                color=color,
                alpha=0.35,
                s=48,
            )
            ax2.scatter(
                float(r["chamber_vol_ft3"]),
                float(r["ware_efficiency_pct"] or 0.0),
                color=color,
                alpha=0.35,
                s=48,
            )
    s6c = [r for r in ok if r.get("study") == "6C-synthesizer-benchmark"]
    by_k: dict[str, list[dict[str, Any]]] = {}
    for r in s6c:
        by_k.setdefault(str(r["kind"]), []).append(r)
    for kind_name, krows in sorted(by_k.items()):
        krows.sort(key=lambda r: float(r["chamber_vol_ft3"]))
        color = FAMILY_COLORS.get(kind_name, "#111827")
        ax1.plot(
            [float(r["chamber_vol_ft3"]) for r in krows],
            [float(r["specific_loss_W_ft3"]) for r in krows],
            marker="D",
            linewidth=2.2,
            color=color,
            label=f"synth: {kind_name}",
        )
        ax2.plot(
            [float(r["chamber_vol_ft3"]) for r in krows],
            [float(r["ware_efficiency_pct"] or 0.0) for r in krows],
            marker="D",
            linewidth=2.2,
            color=color,
            label=f"synth: {kind_name}",
        )
    ax1.set_xscale("log")
    ax1.set_xlabel("Chamber Volume (cu ft, log scale)")
    ax1.set_ylabel("Steady Loss Intensity (W / cu ft)")
    ax1.set_title("Synthesized Frontier vs 27 Historical Kilns: Loss")
    ax1.legend(fontsize=7.8, loc="best")
    ax1.grid(True, which="both", linestyle=":", alpha=0.4)

    ax2.set_xscale("log")
    ax2.set_xlabel("Chamber Volume (cu ft, log scale)")
    ax2.set_ylabel("Ware + Shelf Thermal Efficiency (%)")
    ax2.set_title("Synthesized Frontier vs 27 Historical Kilns: Efficiency")
    ax2.legend(fontsize=7.8, loc="best")
    ax2.grid(True, which="both", linestyle=":", alpha=0.4)
    fig.savefig(PLOTS_DIR / "wave6_synthesizer_vs_catalog_frontier.png", dpi=160)
    plt.close(fig)


def run_wave5() -> int:
    jobs: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []

    # 5A: Chimney height curves
    for mid in (
        "kahler-salt",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "meaders-groundhog",
        "olsen-fast-fire",
    ):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for h_ft in (6, 8, 10, 12, 14, 18, 24, 30):
            jobs.append(
                (
                    p,
                    {"chimney.height": f"{h_ft} ft"},
                    False,
                    {"study": "5A-chimney-height", "variant": f"{h_ft}ft", "stack_ft": float(h_ft)},
                )
            )
    biz_p = str(RESOLVED_DIR / "fujiwara-bizen.yaml")
    for h_in in (150, 200, 250, 300, 360, 420):
        jobs.append(
            (
                biz_p,
                {"chimney.top_above_ch1": f"{h_in} in"},
                False,
                {
                    "study": "5A-chimney-height",
                    "variant": f"{h_in / 12.0:.1f}ft",
                    "stack_ft": h_in / 12.0,
                },
            )
        )

    # 5B: Exit-flue area choking & updraft negative-draft crossing
    for h_in in (1.5, 2.0, 3.0, 4.5, 6.0):
        jobs.append(
            (
                str(RESOLVED_DIR / "example-catenary-gas-kiln.yaml"),
                {"exits.height": f"{h_in:g} in"},
                False,
                {
                    "study": "5B-exit-flue-choking",
                    "variant": f"2x3x{h_in:g}in",
                    "flue_area_in2": 2.0 * 3.0 * h_in,
                },
            )
        )
    for h_in in (3.0, 4.5, 6.0, 7.5, 9.0):
        jobs.append(
            (
                str(RESOLVED_DIR / "pnw-hybrid-crossdraft.yaml"),
                {"exits.height": f"{h_in:g} in"},
                False,
                {
                    "study": "5B-exit-flue-choking",
                    "variant": f"3x4x{h_in:g}in",
                    "flue_area_in2": 3.0 * 4.0 * h_in,
                },
            )
        )
        jobs.append(
            (
                str(RESOLVED_DIR / "meaders-groundhog.yaml"),
                {"exits.height": f"{h_in:g} in"},
                False,
                {
                    "study": "5B-exit-flue-choking",
                    "variant": f"7x4.5x{h_in:g}in",
                    "flue_area_in2": 7.0 * 4.5 * h_in,
                },
            )
        )
    for h_in in (5.0, 7.5, 10.0, 12.5):
        jobs.append(
            (
                str(RESOLVED_DIR / "olsen-fast-fire.yaml"),
                {"exit.height": f"{h_in:g} in"},
                False,
                {
                    "study": "5B-exit-flue-choking",
                    "variant": f"1x9x{h_in:g}in",
                    "flue_area_in2": 9.0 * h_in,
                },
            )
        )
    pat_p = str(RESOLVED_DIR / "olsen-50-patent.yaml")
    for fl_len in (3.0, 5.0, 7.0, 9.0, 11.0):
        jobs.append(
            (
                pat_p,
                {"flues.length": f"{fl_len:g} in"},
                False,
                {
                    "study": "5B-exit-flue-choking",
                    "variant": f"4x4.5x{fl_len:g}in",
                    "flue_area_in2": 4.0 * 4.5 * fl_len,
                },
            )
        )
    for cnt in (2, 4, 6, 8):
        jobs.append(
            (
                pat_p,
                {"flues.count": str(cnt)},
                False,
                {
                    "study": "5B-exit-flue-choking",
                    "variant": f"{cnt}x4.5x5in",
                    "flue_area_in2": float(cnt) * 4.5 * 5.0,
                },
            )
        )

    # 5C: Chimney shaft material & bore area
    for mid in ("example-catenary-gas-kiln", "kahler-salt", "pnw-hybrid-crossdraft"):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for mat in ("building-brick-common", "firebrick-high-duty-jet-dp", "ifb-k23"):
            jobs.append(
                (
                    p,
                    {"chimney.material": mat},
                    False,
                    {
                        "study": "5C-stack-material-and-bore",
                        "sub": "mat",
                        "variant": mat,
                        "bore_in2": 0.0,
                    },
                )
            )
        for side in (6.75, 9.0, 11.25, 13.5):
            jobs.append(
                (
                    p,
                    {"chimney.width": f"{side:g} in", "chimney.depth": f"{side:g} in"},
                    False,
                    {
                        "study": "5C-stack-material-and-bore",
                        "sub": "bore",
                        "variant": f"{side:g}x{side:g}in",
                        "bore_in2": side * side,
                    },
                )
            )
    for diam in (8.0, 10.0, 12.0, 14.0):
        jobs.append(
            (
                biz_p,
                {"chimney.bore_diameter": f"{diam:g} in"},
                False,
                {
                    "study": "5C-stack-material-and-bore",
                    "sub": "bore",
                    "variant": f"{diam:g}in-round",
                    "bore_in2": math.pi * (diam / 2.0) ** 2,
                },
            )
        )

    rows = _run_jobs(jobs)
    _write_table(rows, "wave5_chimney_hydraulics")
    _plot_wave5(rows)

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    hdr5 = (
        "| Study | Model | Variant | Draft (Pa) | Stack Exit (C) | Air (g/s) "
        "| Climb (h) | Gross (MJ) |"
    )
    lines = [
        "## Wave 5 — Chimney Height, Exit-Flue Choking, & Stack Insulation Hydraulics",
        "",
        f"- **Evaluated:** {len(rows)} cases (`{ok_cnt}` ok) across 3 hydraulic sub-studies.",
        "- **Outputs:** `wave5_chimney_hydraulics.csv/.json` and 2 plots.",
        "",
        hdr5,
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        if r.get("status") != "ok":
            err = " ".join(str(r.get("error") or "err").split())[:80]
            lines.append(
                f"| {r['study']} | `{r['model_id']}` | {r['variant']} "
                f"| err: {err} | - | - | - | - |"
            )
            continue
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        d_val = r["draft_surplus_Pa"] if r["draft_surplus_Pa"] is not None else r["draft_lift_Pa"]
        ex_c = f"{r['stack_exit_C']:.0f}" if r["stack_exit_C"] is not None else "-"
        lines.append(
            f"| {r['study']} | `{r['model_id']}` | {r['variant']} "
            f"| {d_val if d_val is not None else 0:.2f} | {ex_c} | {r['air_flow_g_s'] or 0:.1f} "
            f"| {t_h} | {r['gross_energy_MJ'] or 0:.0f} |"
        )
    _append_summary("<!-- START:WAVE5 -->", "\n".join(lines))
    print(f"Wave 5 complete: {ok_cnt}/{len(rows)} ok -> {OUT_DIR / 'wave5_chimney_hydraulics.csv'}")
    return 0


def _wave6_eval_job(job: dict[str, Any]) -> dict[str, Any]:
    kind_job = str(job["job_kind"])
    if kind_job == "yaml":
        res = evaluate_kiln(
            Path(str(job["path"])),
            job.get("changes"),
            limit_hours=job.get("limit_hours"),
        )
    else:
        brief: KilnDesignBrief = job["brief"]
        try:
            k_name = str(job["synth_kind"])
            fn_name = {
                "box-electric": "_box_electric_doc",
                "catenary": "_catenary_doc",
                "groundhog": "_groundhog_doc",
                "crossdraft": "_crossdraft_doc",
            }[k_name]
            doc, _ = getattr(synth_mod, fn_name)(brief)
            yaml_text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
            kiln_obj = build.loads(yaml_text, label=brief.name)
            res = evaluate_loaded_kiln(str(job["model_id"]), kiln_obj, {})
        except Exception as exc:
            res = {
                "model_id": str(job["model_id"]),
                "changes": "{}",
                "status": "error",
                "error": f"{type(exc).__name__}: {' '.join(str(exc).split())[:180]}",
            }
    res.update(job["extra"])
    return res


def run_wave6() -> int:
    jobs: list[dict[str, Any]] = []

    # 6A: Arch rise & vault height sensitivity
    for mid, key, vals in (
        ("kahler-salt", "arch.rise", ("3 in", "4.02 in", "6 in", "9 in", "12 in")),
        ("olsen-50-patent", "arch.rise", ("4 in", "5.6875 in", "8 in", "12 in", "16 in")),
        ("pnw-hybrid-crossdraft", "arch.rise", ("4.5 in", "6 in", "9 in", "12 in", "15 in")),
        ("meaders-groundhog", "chamber.crown", ("22 in", "25 in", "28 in", "30 in")),
        ("example-catenary-gas-kiln", "chamber.height", ("44 in", "48 in", "54 in", "60 in")),
    ):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for v in vals:
            jobs.append(
                {
                    "job_kind": "yaml",
                    "path": p,
                    "changes": {key: v},
                    "limit_hours": None,
                    "extra": {"study": "6A-arch-geometry", "variant": f"{key}={v}"},
                }
            )

    # 6B: Extended 72-96h firing horizon on heavy traditional kilns
    horizon_cases: list[tuple[str, str, dict[str, str] | None, float]] = [
        ("fujiwara-bizen", "base-96h (12% mc)", None, 96.0),
        ("fujiwara-bizen", "dry-96h (5% mc)", {"fire.moisture": "0.05"}, 96.0),
        (
            "fujiwara-bizen",
            "12in-bore+dry-96h",
            {"chimney.bore_diameter": "12 in", "fire.moisture": "0.05"},
            96.0,
        ),
        ("bowen-mountain", "dense-base-72h", None, 72.0),
        (
            "bowen-mountain",
            "1in-kaowool-72h",
            {
                "chamber.backup": "1 in",
                "arch.backup": "1 in",
                "chamber.backup_material": "kaowool-blanket-8pcf",
                "arch.backup_material": "kaowool-blanket-8pcf",
            },
            72.0,
        ),
        ("chappell-domura", "dense-base-72h", None, 72.0),
        (
            "chappell-domura",
            "2in-kaowool-72h",
            {
                "chamber.backup": "2 in",
                "arch.backup": "2 in",
                "chamber.backup_material": "kaowool-blanket-8pcf",
                "arch.backup_material": "kaowool-blanket-8pcf",
            },
            72.0,
        ),
        ("olsen-crossdraft-36", "6000-btu-72h", None, 72.0),
        ("olsen-crossdraft-36", "7000-btu-72h", {"burners.firing_rate": "7000 Btu/hr/ft**3"}, 72.0),
        ("olsen-crossdraft-36", "8000-btu-72h", {"burners.firing_rate": "8000 Btu/hr/ft**3"}, 72.0),
    ]
    for mid, vname, ch, lim_h in horizon_cases:
        jobs.append(
            {
                "job_kind": "yaml",
                "path": str(RESOLVED_DIR / f"{mid}.yaml"),
                "changes": ch,
                "limit_hours": lim_h,
                "extra": {
                    "study": "6B-high-mass-horizon",
                    "variant": vname,
                    "limit_h": lim_h,
                },
            }
        )

    # 6C: Design 3 Synthesizer scaling benchmark (150..1800 L across all 4 families)
    synth_specs: list[tuple[str, str, str, str]] = [
        ("box-electric", "electric", "none", "oxidation"),
        ("catenary", "propane", "catenary", "reduction"),
        ("crossdraft", "propane", "crossdraft", "reduction"),
        ("groundhog", "wood", "crossdraft", "reduction"),
    ]
    for k_name, fuel, draft, atm in synth_specs:
        for ware_l in (150.0, 300.0, 600.0, 1000.0, 1800.0):
            brief = KilnDesignBrief(
                ware_volume_l=ware_l,
                target_cone="10",
                fuel_kind=fuel,  # type: ignore[arg-type]
                draft_kind=draft,  # type: ignore[arg-type]
                atmosphere=atm,  # type: ignore[arg-type]
                name=f"Synth {k_name} {ware_l:g}L",
            )
            jobs.append(
                {
                    "job_kind": "synth",
                    "synth_kind": k_name,
                    "brief": brief,
                    "model_id": f"synth-{k_name}-{round(ware_l)}L",
                    "extra": {
                        "study": "6C-synthesizer-benchmark",
                        "variant": f"{round(ware_l)}L",
                        "ware_l": ware_l,
                    },
                }
            )

    workers = max(1, min(len(jobs), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(_wave6_eval_job, jobs))

    _write_table(rows, "wave6_geometry_and_synthesis")
    _plot_wave6(rows)

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    hdr6 = (
        "| Study | Model | Variant | Vol (ft3) | Loss (W/ft3) | Peak (C) "
        "| Climb (h) | Gross (MJ) | Ware Eff (%) |"
    )
    lines = [
        "## Wave 6 — Arch Rise, Multi-Day High-Mass Horizon, & Design 3 Synthesizer Benchmark",
        "",
        f"- **Evaluated:** {len(rows)} cases (`{ok_cnt}` ok) across 3 architectural studies.",
        "- **Outputs:** `wave6_geometry_and_synthesis.csv/.json` and 2 plots.",
        "",
        hdr6,
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        if r.get("status") != "ok":
            err = " ".join(str(r.get("error") or "err").split())[:80]
            lines.append(
                f"| {r['study']} | `{r['model_id']}` | {r['variant']} "
                f"| err: {err} | - | - | - | - | - |"
            )
            continue
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        lines.append(
            f"| {r['study']} | `{r['model_id']}` | {r['variant']} "
            f"| {r['chamber_vol_ft3']:.1f} | {r['specific_loss_W_ft3']:.0f} "
            f"| {r['peak_chamber_C'] or 0:.0f} | {t_h} | {r['gross_energy_MJ'] or 0:.0f} "
            f"| {r['ware_efficiency_pct'] or 0:.1f}% |"
        )
    _append_summary("<!-- START:WAVE6 -->", "\n".join(lines))
    print(f"Wave 6 complete: {ok_cnt}/{len(rows)} ok -> {OUT_DIR}")
    return 0


def _plot_wave3(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]

    # Figure 1: Crossdraft backup retrofit & Hot-face IFB vs dense (2x2)
    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(14.5, 9.5), constrained_layout=True)
    s3a = [r for r in ok if r.get("study") == "3A-dense-retrofit"]
    configs_3a = ["base", "1in-kaowool", "2in-kaowool", "3in-kaowool", "2.5in-k23", "4.5in-k23"]
    for mid in (
        "bowen-mountain",
        "chappell-domura",
        "olsen-crossdraft-36",
        "pnw-hybrid-crossdraft",
    ):
        mrows = {str(r["variant"]): r for r in s3a if r["model_id"] == mid}
        xs = [i for i, c in enumerate(configs_3a) if c in mrows]
        ax1.plot(
            xs,
            [float(mrows[configs_3a[i]]["steady_loss_W"]) / 1000.0 for i in xs],
            marker="o",
            label=mid,
        )
        ax2.plot(
            xs, [float(mrows[configs_3a[i]]["max_air_skin_C"]) for i in xs], marker="s", label=mid
        )
        vals3 = [mrows[configs_3a[i]]["gross_energy_MJ"] or 0.0 for i in xs]
        ax3.plot(xs, vals3, marker="^", label=mid)

    for ax, ylabel, title in (
        (ax1, "Steady Shell Loss (kW)", "Crossdraft Backup Retrofit: Steady Heat Loss"),
        (ax2, "Max Exposed Skin Temp (C)", "Crossdraft Backup Retrofit: Outside Skin Temp"),
        (ax3, "Gross Firing Energy (MJ)", "Crossdraft Backup Retrofit: Total Energy / Reach"),
    ):
        ax.set_xticks(range(len(configs_3a)))
        ax.set_xticklabels(configs_3a, rotation=22, ha="right", fontsize=8)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
        ax.legend(fontsize=7.5)
        ax.grid(True, linestyle=":", alpha=0.45)

    s3b = [r for r in ok if r.get("study") == "3B-hotface-ifb-vs-dense"]
    for mid in ("example-catenary-gas-kiln", "olsen-50-patent"):
        mrows = [r for r in s3b if r["model_id"] == mid]
        xs_b = list(range(len(mrows)))
        ax4.plot(
            xs_b,
            [float(r["gross_energy_MJ"] or 0.0) for r in mrows],
            marker="o",
            label=mid,
        )
        if mid == "example-catenary-gas-kiln":
            ax4.set_xticks(xs_b)
            ax4.set_xticklabels(
                [str(r["variant"]) for r in mrows], rotation=28, ha="right", fontsize=7
            )
    ax4.set_ylabel("Gross Firing Energy (MJ)")
    ax4.set_title("Hot-Face Brick Grade + Backup Blanket Trade")
    ax4.legend(fontsize=8)
    ax4.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave3_insulation_retrofit_crossdraft_catenary.png", dpi=160)
    plt.close(fig)

    # Figure 2: Electric wall/blanket & Wood kiln clay-straw overcoat (1x2)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.2, 5.6), constrained_layout=True)
    s3c = [r for r in ok if r.get("study") == "3C-electric-lining"]
    for mid in ("skutt-km-1227-3", "example-electric-front-loader", "electric-car-45"):
        mrows = [r for r in s3c if r["model_id"] == mid]
        ax1.scatter(
            [float(r["max_air_skin_C"]) for r in mrows],
            [float(r["gross_energy_MJ"] or 0.0) / 3.6 for r in mrows],
            label=mid,
            s=58,
        )
        for r in mrows:
            ax1.annotate(
                str(r["variant"]),
                (float(r["max_air_skin_C"]), float(r["gross_energy_MJ"] or 0.0) / 3.6),
                fontsize=6.3,
                xytext=(4, 2),
                textcoords="offset points",
            )
    ax1.set_xlabel("Max Exposed Skin Temp (C)")
    ax1.set_ylabel("Total Firing Electricity (kWh)")
    ax1.set_title("Electric Kiln Lining: Energy (kWh) vs Cold-Face Skin Temp")
    ax1.legend(fontsize=7.8)
    ax1.grid(True, linestyle=":", alpha=0.45)

    s3d = [r for r in ok if r.get("study") == "3D-wood-overcoat"]
    for mid in ("bidai", "kawaii", "fujiwara-bizen"):
        mrows = sorted(
            [r for r in s3d if r["model_id"] == mid], key=lambda r: float(r["overcoat_in"])
        )
        ax2.plot(
            [float(r["overcoat_in"]) for r in mrows],
            [float(r["steady_loss_W"]) / 1000.0 for r in mrows],
            marker="o",
            label=mid,
        )
    ax2.set_xlabel("Clay-Straw Overcoat Thickness (in)")
    ax2.set_ylabel("Steady Shell Loss at Cone 10 (kW)")
    ax2.set_title("Wood Climbing & Bizen Kilns: Overcoat Insulation vs Heat Loss")
    ax2.legend(fontsize=8)
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave3_electric_and_overcoat_trades.png", dpi=160)
    plt.close(fig)


def _plot_wave4(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]

    # Plot 1: Air Ratio & Wood Moisture
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.7), constrained_layout=True)
    for r_list, lbl in (
        ([r for r in ok if r.get("study") == "4A-air-ratio"], "air_ratio"),
        ([], ""),
    ):
        if lbl:
            by_m: dict[str, list[dict[str, Any]]] = {}
            for r in r_list:
                by_m.setdefault(str(r["model_id"]), []).append(r)
            for mid, mrows in sorted(by_m.items()):
                mrows.sort(key=lambda r: float(r["param_val"]))
                color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
                ax1.plot(
                    [float(r["param_val"]) for r in mrows],
                    [float(r["gross_energy_MJ"] or 0.0) for r in mrows],
                    marker="o",
                    label=mid,
                    color=color,
                )
    ax1.axvline(1.0, color="#64748b", linestyle="--", linewidth=1.0, label="Stoichiometric (1.0)")
    ax1.set_yscale("log")
    ax1.set_xlabel("Burner / Reducing Air Ratio (lambda)")
    ax1.set_ylabel("Gross Firing Energy (MJ, log scale)")
    ax1.set_title("Stoichiometry / Excess Air vs Firing Fuel Energy")
    ax1.legend(fontsize=7.2, loc="best")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    s4b = [r for r in ok if r.get("study") == "4B-wood-moisture"]
    by_m2: dict[str, list[dict[str, Any]]] = {}
    for r in s4b:
        by_m2.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m2.items()):
        mrows.sort(key=lambda r: float(r["param_val"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        ax2.plot(
            [100.0 * float(r["param_val"]) for r in mrows],
            [float(r["wood_burned_kg"] or 0.0) for r in mrows],
            marker="s",
            label=mid,
            color=color,
        )
    ax2.set_xlabel("Wood Moisture Content (%, wet basis)")
    ax2.set_ylabel("Dry Wood Mass Burned (kg)")
    ax2.set_title("Wood Moisture vs Fuel Burned & Thermal Cutoff")
    ax2.legend(fontsize=7.5, loc="best")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave4_air_ratio_and_wood_moisture.png", dpi=160)
    plt.close(fig)

    # Plot 2: Burner Rate & Electric Power Sizing
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.7), constrained_layout=True)
    s4c = [r for r in ok if r.get("study") == "4C-power-burner-sizing"]
    by_m3: dict[str, list[dict[str, Any]]] = {}
    for r in s4c:
        by_m3.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m3.items()):
        mrows.sort(key=lambda r: float(r["peak_input_kW"] or 0.0))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        pts_ok = [r for r in mrows if r["time_to_target_h"] is not None]
        if pts_ok:
            ax1.plot(
                [float(r["peak_input_kW"]) for r in pts_ok],
                [float(r["time_to_target_h"]) for r in pts_ok],
                marker="o",
                label=mid,
                color=color,
            )
        ax2.plot(
            [float(r["peak_input_kW"] or 0.0) for r in mrows],
            [float(r["ware_efficiency_pct"] or 0.0) for r in mrows],
            marker="s",
            label=mid,
            color=color,
        )
    ax1.set_xscale("log")
    ax1.set_xlabel("Gross Firing Input Power (kW, log scale)")
    ax1.set_ylabel("Time to Target Cone (h)")
    ax1.set_title("Input Power Sizing vs Cone 10 Climb Time")
    ax1.legend(fontsize=7.5)
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    ax2.set_xscale("log")
    ax2.set_xlabel("Gross Firing Input Power (kW, log scale)")
    ax2.set_ylabel("Ware + Shelf Thermal Efficiency (%)")
    ax2.set_title("Input Power Sizing vs Thermal Efficiency")
    ax2.legend(fontsize=7.5)
    ax2.grid(True, which="both", linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave4_power_and_burner_sizing.png", dpi=160)
    plt.close(fig)

    # Plot 3: Ware Packing Density Economy (0.25x..2.0x)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.7), constrained_layout=True)
    s4d = [r for r in ok if r.get("study") == "4D-load-density"]
    by_m4: dict[str, list[dict[str, Any]]] = {}
    for r in s4d:
        by_m4.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m4.items()):
        mrows.sort(key=lambda r: float(r["load_mult"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        ax1.plot(
            [float(r["load_mult"]) for r in mrows],
            [float(r["specific_energy_MJ_kg_ware"] or 0.0) for r in mrows],
            marker="o",
            label=mid,
            color=color,
        )
        ax2.plot(
            [float(r["load_mult"]) for r in mrows],
            [float(r["ware_efficiency_pct"] or 0.0) for r in mrows],
            marker="s",
            label=mid,
            color=color,
        )
    ax1.set_yscale("log")
    ax1.set_xlabel("Ware Mass Multiplier (vs Reference Catalog Load)")
    ax1.set_ylabel("Specific Energy per kg Ware (MJ/kg, log scale)")
    ax1.set_title("Specific Fuel/Power Cost per kg Ware vs Load Density")
    ax1.legend(fontsize=7.2, loc="best")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    ax2.set_xlabel("Ware Mass Multiplier (vs Reference Catalog Load)")
    ax2.set_ylabel("Ware + Shelf Thermal Efficiency (%)")
    ax2.set_title("Ware Thermal Efficiency vs Kiln Packing Density")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave4_ware_load_density_economy.png", dpi=160)
    plt.close(fig)


def run_wave3() -> int:
    jobs: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []

    # 3A: Crossdraft dense backup insulation retrofit
    retrofit_specs: list[tuple[str, dict[str, str]]] = [
        ("base", {}),
        (
            "1in-kaowool",
            {
                "chamber.backup": "1 in",
                "arch.backup": "1 in",
                "chamber.backup_material": "kaowool-blanket-8pcf",
                "arch.backup_material": "kaowool-blanket-8pcf",
            },
        ),
        (
            "2in-kaowool",
            {
                "chamber.backup": "2 in",
                "arch.backup": "2 in",
                "chamber.backup_material": "kaowool-blanket-8pcf",
                "arch.backup_material": "kaowool-blanket-8pcf",
            },
        ),
        (
            "3in-kaowool",
            {
                "chamber.backup": "3 in",
                "arch.backup": "3 in",
                "chamber.backup_material": "kaowool-blanket-8pcf",
                "arch.backup_material": "kaowool-blanket-8pcf",
            },
        ),
        (
            "2.5in-k23",
            {
                "chamber.backup": "2.5 in",
                "arch.backup": "2.5 in",
                "chamber.backup_material": "ifb-k23",
                "arch.backup_material": "ifb-k23",
            },
        ),
        (
            "4.5in-k23",
            {
                "chamber.backup": "4.5 in",
                "arch.backup": "4.5 in",
                "chamber.backup_material": "ifb-k23",
                "arch.backup_material": "ifb-k23",
            },
        ),
    ]
    for mid in (
        "bowen-mountain",
        "chappell-domura",
        "olsen-crossdraft-36",
        "pnw-hybrid-crossdraft",
    ):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for vname, ch in retrofit_specs:
            jobs.append((p, ch, False, {"study": "3A-dense-retrofit", "variant": vname}))

    # 3B: Hot-face brick grade + backup blanket trade
    cat_p = str(RESOLVED_DIR / "example-catenary-gas-kiln.yaml")
    for mat in ("ifb-k26", "ifb-jm26", "ifb-jm28", "firebrick-medium-duty-smithfield"):
        for bak in ("0 in", "2 in"):
            ch_cat: dict[str, str] = {
                "arch.material": mat,
                "end_walls.material": mat,
                "arch.backup": bak,
            }
            if bak != "0 in":
                ch_cat["arch.backup_material"] = "kaowool-blanket-8pcf"
            short_mat = "dense-fb" if "smithfield" in mat else mat.replace("ifb-", "")
            jobs.append(
                (
                    cat_p,
                    ch_cat,
                    False,
                    {"study": "3B-hotface-ifb-vs-dense", "variant": f"{short_mat}+{bak}"},
                )
            )
    pat_p = str(RESOLVED_DIR / "olsen-50-patent.yaml")
    for mat in ("ifb-k26", "ifb-jm26", "firebrick-medium-duty-smithfield"):
        for bak in ("0.25 in", "2.5 in"):
            short_mat = "dense-fb" if "smithfield" in mat else mat.replace("ifb-", "")
            jobs.append(
                (
                    pat_p,
                    {
                        "chamber.material": mat,
                        "arch.material": mat,
                        "floor.material": mat,
                        "chamber.backup": bak,
                        "arch.backup": bak,
                    },
                    False,
                    {"study": "3B-hotface-ifb-vs-dense", "variant": f"{short_mat}+{bak}"},
                )
            )

    # 3C: Electric wall thickness & blanket insulation trades
    skutt_p = str(RESOLVED_DIR / "skutt-km-1227-3.yaml")
    for w_in in ("2.5 in", "3 in", "4.5 in"):
        for mat in ("ifb-k23", "ifb-k26", "ifb-jm26"):
            jobs.append(
                (
                    skutt_p,
                    {"chamber.wall": w_in, "chamber.material": mat},
                    False,
                    {
                        "study": "3C-electric-lining",
                        "variant": f"{w_in}-{mat.replace('ifb-', '')}",
                    },
                )
            )
    for mid in ("example-electric-front-loader", "electric-car-45"):
        ep = str(RESOLVED_DIR / f"{mid}.yaml")
        for bak in ("0 in", "1 in", "2 in", "3 in"):
            ch_el: dict[str, str] = {
                "chamber.backup": bak,
                "roof.backup": bak,
                "door.backup": bak,
            }
            if bak != "0 in":
                ch_el["chamber.backup_material"] = "kaowool-blanket-8pcf"
                ch_el["roof.backup_material"] = "kaowool-blanket-8pcf"
                ch_el["door.backup_material"] = "kaowool-blanket-8pcf"
            jobs.append((ep, ch_el, False, {"study": "3C-electric-lining", "variant": bak}))

    # 3D: Traditional climbing & Bizen clay-straw overcoat sweep
    for mid in ("bidai", "kawaii", "fujiwara-bizen"):
        wp = str(RESOLVED_DIR / f"{mid}.yaml")
        for th_in in (0.25, 1.0, 2.0, 4.0, 6.0, 8.0):
            jobs.append(
                (
                    wp,
                    {"overcoat.thickness": f"{th_in:g} in"},
                    False,
                    {
                        "study": "3D-wood-overcoat",
                        "variant": f"{th_in:g}in",
                        "overcoat_in": th_in,
                    },
                )
            )

    rows = _run_jobs(jobs)
    _write_table(rows, "wave3_insulation_trades")
    _plot_wave3(rows)

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    hdr3 = (
        "| Study | Model | Variant | Loss (W) | Skin (C) | Climb (h) | Gross (MJ) "
        "| Ware Eff (%) | Store (%) |"
    )
    lines = [
        "## Wave 3 — Wall Lining & Backup Insulation Trade Studies",
        "",
        f"- **Evaluated:** {len(rows)} configurations (`{ok_cnt}` ok) across 4 sub-studies.",
        "- **Outputs:** `wave3_insulation_trades.csv/.json` and 2 plots.",
        "",
        hdr3,
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        if r.get("status") != "ok":
            err = " ".join(str(r.get("error") or "err").split())[:80]
            lines.append(
                f"| {r['study']} | `{r['model_id']}` | {r['variant']} "
                f"| err: {err} | - | - | - | - | - |"
            )
            continue
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        lines.append(
            f"| {r['study']} | `{r['model_id']}` | {r['variant']} | {r['steady_loss_W']:.0f} "
            f"| {r['max_air_skin_C']:.1f} | {t_h} | {r['gross_energy_MJ'] or 0:.0f} "
            f"| {r['ware_efficiency_pct'] or 0:.1f}% | {r['shell_storage_pct'] or 0:.1f}% |"
        )
    _append_summary("<!-- START:WAVE3 -->", "\n".join(lines))
    print(f"Wave 3 complete: {ok_cnt}/{len(rows)} ok -> {OUT_DIR / 'wave3_insulation_trades.csv'}")
    return 0


def run_wave4() -> int:
    jobs: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []

    # 4A: Air ratio / reduction stoichiometry sweep
    for mid in (
        "kahler-salt",
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
    ):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for lam in (0.85, 0.90, 0.95, 1.00, 1.05, 1.10, 1.20, 1.30, 1.40):
            jobs.append(
                (
                    p,
                    {"burners.air_ratio": f"{lam:.2f}"},
                    False,
                    {"study": "4A-air-ratio", "variant": f"lam={lam:.2f}", "param_val": lam},
                )
            )
    for mid in ("meaders-groundhog", "olsen-fast-fire", "bidai"):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for lam in (0.85, 0.90, 0.95, 1.00, 1.10, 1.20):
            jobs.append(
                (
                    p,
                    {"fire.reducing_ratio": f"{lam:.2f}"},
                    False,
                    {"study": "4A-air-ratio", "variant": f"red={lam:.2f}", "param_val": lam},
                )
            )

    # 4B: Wood moisture sweep
    for mid in ("meaders-groundhog", "olsen-fast-fire", "bidai", "fujiwara-bizen"):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for mc in (0.05, 0.10, 0.12, 0.15, 0.20, 0.25, 0.30):
            jobs.append(
                (
                    p,
                    {"fire.moisture": f"{mc:.2f}"},
                    False,
                    {
                        "study": "4B-wood-moisture",
                        "variant": f"mc={round(mc * 100)}%",
                        "param_val": mc,
                    },
                )
            )

    # 4C: Burner firing rate & electric element power sizing
    for mid in ("pnw-hybrid-crossdraft", "olsen-crossdraft-36"):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for btu in (6000, 8000, 10000, 12000, 14000, 16000):
            jobs.append(
                (
                    p,
                    {"burners.firing_rate": f"{btu} Btu/hr/ft**3"},
                    False,
                    {
                        "study": "4C-power-burner-sizing",
                        "variant": f"{btu} BTU/ft3/h",
                        "param_val": float(btu),
                    },
                )
            )
    cat_p = str(RESOLVED_DIR / "example-catenary-gas-kiln.yaml")
    for btu_each in (80000, 100000, 120000, 150000, 180000):
        jobs.append(
            (
                cat_p,
                {"burners.rating_each": f"{btu_each} Btu/hr"},
                False,
                {
                    "study": "4C-power-burner-sizing",
                    "variant": f"2x{btu_each // 1000}k BTU/h",
                    "param_val": float(btu_each),
                },
            )
        )
    for mid in ("skutt-km-1227-3", "example-electric-front-loader"):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for watts in (8000, 9500, 11520, 13000, 14500):
            jobs.append(
                (
                    p,
                    {"elements.power": f"{watts} W"},
                    False,
                    {
                        "study": "4C-power-burner-sizing",
                        "variant": f"{watts / 1000:.2f} kW",
                        "param_val": float(watts),
                    },
                )
            )

    # 4D: Ware packing density economy
    load_models = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "kahler-salt",
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "meaders-groundhog",
        "olsen-fast-fire",
        "bidai",
    )
    for mid in load_models:
        p = RESOLVED_DIR / f"{mid}.yaml"
        kiln0: Any = build.varied(p, None, basis="wave4-base")
        base_ware_kg = float(si(kiln0.load.ware.quantity("[mass]"), "kg"))
        for mult in (0.25, 0.5, 1.0, 1.5, 2.0):
            jobs.append(
                (
                    str(p),
                    {"load.ware": f"{round(base_ware_kg * mult, 1)} kg"},
                    False,
                    {
                        "study": "4D-load-density",
                        "variant": f"{mult:g}x",
                        "load_mult": mult,
                    },
                )
            )

    rows = _run_jobs(jobs)
    _write_table(rows, "wave4_operating_sweeps")
    _plot_wave4(rows)

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    hdr4 = (
        "| Study | Model | Variant | Climb (h) | Peak (C) | Gross (MJ) | Ware Eff (%) "
        "| MJ/kg Ware | Draft / W_in2 |"
    )
    lines = [
        "## Wave 4 — Combustion Stoichiometry, Wood Moisture, Input Sizing, & Load Density",
        "",
        f"- **Evaluated:** {len(rows)} cases (`{ok_cnt}` ok) across 4 operational sub-studies.",
        "- **Outputs:** `wave4_operating_sweeps.csv/.json` and 3 plots.",
        "",
        hdr4,
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        if r.get("status") != "ok":
            err = " ".join(str(r.get("error") or "err").split())[:80]
            lines.append(
                f"| {r['study']} | `{r['model_id']}` | {r['variant']} "
                f"| err: {err} | - | - | - | - | - |"
            )
            continue
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        extra_v = (
            f"{r['surface_load_W_in2']:.1f} W/in2"
            if r["surface_load_W_in2"] is not None
            else (
                f"{r['draft_surplus_Pa']:.1f} Pa"
                if r["draft_surplus_Pa"] is not None
                else f"{r['draft_lift_Pa'] or 0:.1f} Pa"
            )
        )
        lines.append(
            f"| {r['study']} | `{r['model_id']}` | {r['variant']} | {t_h} "
            f"| {r['peak_chamber_C'] or 0:.0f} | {r['gross_energy_MJ'] or 0:.0f} "
            f"| {r['ware_efficiency_pct'] or 0:.1f}% "
            f"| {r['specific_energy_MJ_kg_ware'] or 0:.1f} | {extra_v} |"
        )
    _append_summary("<!-- START:WAVE4 -->", "\n".join(lines))
    print(f"Wave 4 complete: {ok_cnt}/{len(rows)} ok -> {OUT_DIR / 'wave4_operating_sweeps.csv'}")
    return 0


def run_wave1() -> int:
    paths = sorted(RESOLVED_DIR.glob("*.yaml"))
    jobs = [(str(p), None, True, {}) for p in paths]
    rows = _run_jobs(jobs)
    _write_table(rows, "wave1_catalog_baseline")
    _plot_wave1(rows)

    ok_rows = [r for r in rows if r.get("status") == "ok"]
    err_rows = [r for r in rows if r.get("status") != "ok"]
    hdr1 = (
        "| Model | Kind | Cone | Vol (ft3) | Steady Loss (W) | W/ft3 | Skin Max (C) "
        "| Climb (h) | Empty (h) | Gross (MJ) | Ware Eff (%) | Shell Store (%) "
        "| Flue Loss (%) |"
    )
    lines = [
        "## Wave 1 — Cross-Catalog Baseline Matrix (27 Models, 11 Kiln Families)",
        "",
        f"- **Evaluated:** {len(rows)} models (`{len(ok_rows)}` ok, `{len(err_rows)}` errors)",
        "- **Outputs:** `wave1_catalog_baseline.csv`, `wave1_catalog_baseline.json`, and 3 plots.",
        "",
        hdr1,
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in ok_rows:
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        e_h = f"{r['empty_time_h']:.2f}" if r["empty_time_h"] is not None else "never"
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} | {r['rating_cone']} "
            f"| {r['chamber_vol_ft3']:.1f} | {r['steady_loss_W']:.0f} "
            f"| {r['specific_loss_W_ft3']:.0f} | {r['max_steady_skin_C']:.1f} "
            f"| {t_h} | {e_h} | {r['gross_energy_MJ'] or 0:.0f} "
            f"| {r['ware_efficiency_pct'] or 0:.1f}% | {r['shell_storage_pct'] or 0:.1f}% "
            f"| {r['flue_loss_pct'] or 0:.1f}% |"
        )
    if err_rows:
        lines.append("")
        lines.append("### Wave 1 Errors")
        for r in err_rows:
            lines.append(f"- `{r['model_id']}`: {r['error']}")

    _append_summary("<!-- START:WAVE1 -->", "\n".join(lines))
    print(f"Wave 1 complete: {len(ok_rows)}/{len(rows)} ok -> {OUT_DIR}")
    return 0 if not err_rows else 1


def run_wave2() -> int:
    elev_jobs: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []
    amb_jobs: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []
    for stem in WAVE2_MODELS:
        p = str(RESOLVED_DIR / f"{stem}.yaml")
        for ft in ELEVATION_FT:
            elev_jobs.append((p, {"site.elevation": f"{ft} ft"}, False, {"elevation_ft": ft}))
        for deg_f in AMBIENT_F:
            amb_jobs.append((p, {"site.ambient": f"{deg_f} degF"}, False, {"ambient_F": deg_f}))

    elev_rows = _run_jobs(elev_jobs)
    amb_rows = _run_jobs(amb_jobs)
    _write_table(elev_rows, "wave2_elevation_sweep")
    _write_table(amb_rows, "wave2_ambient_sweep")
    _plot_wave2(elev_rows, amb_rows)

    hdr_elev = (
        "| Model | Kind | 0 ft P (Pa) | 8,000 ft P (Pa) | 0 ft Draft (Pa) "
        "| 8,000 ft Draft (Pa) | Delta Draft (%) | Delta Climb (%) | Solver Note |"
    )
    lines = [
        "## Wave 2 — Site Elevation (0..8,000 ft) & Ambient Temperature (30..110 degF) Sweeps",
        "",
        "### Elevation & Atmospheric Pressure Sensitivity (0 ft -> 8,000 ft)",
        "",
        hdr_elev,
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    by_e: dict[str, list[dict[str, Any]]] = {}
    for r in elev_rows:
        by_e.setdefault(str(r["model_id"]), []).append(r)

    for stem in WAVE2_MODELS:
        mrows = sorted(by_e[stem], key=lambda r: int(r["elevation_ft"]))
        r0, r8 = mrows[0], mrows[-1]
        if r0["status"] != "ok" or r8["status"] != "ok":
            note = " ".join(str(r8.get("error") or r0.get("error") or "error").split())[:140]
            lines.append(f"| `{stem}` | - | - | - | - | - | - | - | `{note}` |")
            continue
        d0 = r0["draft_surplus_Pa"] if r0["draft_surplus_Pa"] is not None else r0["draft_lift_Pa"]
        d8 = r8["draft_surplus_Pa"] if r8["draft_surplus_Pa"] is not None else r8["draft_lift_Pa"]
        if d0 is not None and d8 is not None and float(d0) != 0:
            dd = f"{100.0 * (float(d8) - float(d0)) / abs(float(d0)):+.1f}%"
            d_str0, d_str8 = f"{float(d0):.2f}", f"{float(d8):.2f}"
        else:
            dd, d_str0, d_str8 = "-", "-", "-"
        t0, t8 = r0["time_to_target_h"], r8["time_to_target_h"]
        dt = f"{100.0 * (float(t8) - float(t0)) / float(t0):+.1f}%" if t0 and t8 else "-"
        if d0 is None:
            wiring = "Electric kiln (draft N/A)"
        elif dd == "+0.0%" or dd == "-0.0%":
            wiring = "Holds sea-level ATM in draft.Path (site.pressure() unwired)"
        else:
            wiring = "Pressure-coupled via site.pressure()"
        lines.append(
            f"| `{stem}` | {r0['kind']} | {r0['site_pressure_Pa']:.0f} "
            f"| {r8['site_pressure_Pa']:.0f} | {d_str0} | {d_str8} | {dd} | {dt} | {wiring} |"
        )

    hdr_amb = (
        "| Model | Kind | 30 F Loss (W) | 110 F Loss (W) | 30 F Climb (h) "
        "| 110 F Climb (h) | 30 F Energy (MJ) | 110 F Energy (MJ) | Delta Energy (%) |"
    )
    lines.extend(
        [
            "",
            "### Winter-to-Summer Ambient Temperature Shift (30 degF -> 110 degF)",
            "",
            hdr_amb,
            "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    by_a: dict[str, list[dict[str, Any]]] = {}
    for r in amb_rows:
        by_a.setdefault(str(r["model_id"]), []).append(r)

    for stem in WAVE2_MODELS:
        mrows = sorted(by_a[stem], key=lambda r: int(r["ambient_F"]))
        r_lo, r_hi = mrows[0], mrows[-1]
        if r_lo["status"] != "ok" or r_hi["status"] != "ok":
            lines.append(f"| `{stem}` | - | error | - | - | - | - | - | - |")
            continue
        e_lo, e_hi = r_lo["gross_energy_MJ"], r_hi["gross_energy_MJ"]
        de = f"{100.0 * (float(e_hi) - float(e_lo)) / float(e_lo):+.1f}%" if e_lo and e_hi else "-"
        t_lo = f"{r_lo['time_to_target_h']:.2f}" if r_lo["time_to_target_h"] else "never"
        t_hi = f"{r_hi['time_to_target_h']:.2f}" if r_hi["time_to_target_h"] else "never"
        lines.append(
            f"| `{stem}` | {r_lo['kind']} | {r_lo['steady_loss_W']:.0f} "
            f"| {r_hi['steady_loss_W']:.0f} | {t_lo} | {t_hi} "
            f"| {e_lo or 0:.0f} | {e_hi or 0:.0f} | {de} |"
        )

    _append_summary("<!-- START:WAVE2 -->", "\n".join(lines))
    print(f"Wave 2 complete: {len(elev_rows)} elev, {len(amb_rows)} amb runs -> {OUT_DIR}")
    return 0


def _plot_wave7(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]

    # Plot 1: Wood stoking modes (7A)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.6, 5.8), constrained_layout=True)
    s7a = [r for r in ok if r.get("study") == "7A-wood-stoking-modes"]
    modes_order = [
        "flat-out",
        "paced-damper-60C/h",
        "paced-openup-60C/h",
        "paced-damper-100C/h",
        "paced-openup-100C/h",
        "paced-damper-150C/h",
        "paced-openup-150C/h",
        "logged-book",
    ]
    present_modes = [m for m in modes_order if any(r["variant"] == m for r in s7a)]
    by_m: dict[str, list[dict[str, Any]]] = {}
    for r in s7a:
        by_m.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m.items()):
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        rmap = {str(r["variant"]): r for r in mrows}
        xs = [i for i, m in enumerate(present_modes) if m in rmap]
        ys = [float(rmap[present_modes[i]]["wood_burned_kg"] or 0.0) for i in xs]
        ax1.plot(xs, ys, marker="o", label=mid, color=color)
        for r in mrows:
            if r["time_to_target_h"] is not None and r["wood_burned_kg"] is not None:
                marker = "^" if "openup" in str(r["variant"]) else "o"
                ax2.scatter(
                    float(r["time_to_target_h"]),
                    float(r["wood_burned_kg"]),
                    color=color,
                    marker=marker,
                    s=55,
                    alpha=0.85,
                )
    ax1.set_xticks(range(len(present_modes)))
    ax1.set_xticklabels(present_modes, rotation=28, ha="right", fontsize=7.5)
    ax1.set_yscale("log")
    ax1.set_ylabel("Dry Wood Burned (kg, log scale)")
    ax1.set_title("Wood Stoking Modes: Damper vs Open-Up Fuel Penalty")
    ax1.legend(fontsize=7.3, loc="best")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    handles = [
        Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="#334155",
            markersize=7,
            label="flat-out / damper-paced",
        ),
        Line2D(
            [0],
            [0],
            marker="^",
            color="w",
            markerfacecolor="#334155",
            markersize=7,
            label="open-up (fuel-held)",
        ),
        *[
            Line2D([0], [0], marker="s", color="w", markerfacecolor=c, markersize=7, label=m)
            for m, c in [
                ("meaders-groundhog", FAMILY_COLORS["groundhog"]),
                ("olsen-fast-fire", FAMILY_COLORS["fast-fire"]),
                ("bidai / kawaii", FAMILY_COLORS["climbing"]),
            ]
        ],
    ]
    ax2.set_yscale("log")
    ax2.set_xlabel("Time to Target Cone 10 (h)")
    ax2.set_ylabel("Dry Wood Burned (kg, log scale)")
    ax2.set_title("Time vs Wood Consumed Across Stoking Schedules")
    ax2.legend(handles=handles, fontsize=7.3, loc="best")
    ax2.grid(True, which="both", linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave7_wood_stoking_modes.png", dpi=160)
    plt.close(fig)

    # Plot 2: Climbing flues (7B) & Electric coils (7C)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.6, 5.8), constrained_layout=True)
    s7b = [r for r in ok if r.get("study") == "7B-climbing-flue-coupling"]
    for mid in ("bidai", "kawaii"):
        f_rows = sorted(
            [r for r in s7b if r["model_id"] == mid and r["sub"] == "flue_height"],
            key=lambda r: float(r["param_in"]),
        )
        if f_rows:
            ax1.plot(
                [float(r["param_in"]) for r in f_rows],
                [float(r["air_flow_g_s"] or 0.0) for r in f_rows],
                marker="o",
                label=f"{mid}: partition flue_height",
            )
        c_rows = sorted(
            [r for r in s7b if r["model_id"] == mid and r["sub"] == "chimney_height"],
            key=lambda r: float(r["param_in"]),
        )
        if c_rows:
            ax1.plot(
                [float(r["param_in"]) / 4.0 for r in c_rows],
                [float(r["air_flow_g_s"] or 0.0) for r in c_rows],
                marker="s",
                linestyle="--",
                label=f"{mid}: chimney_h / 4 (in)",
            )
    ax1.set_xlabel("Dimension Scale (partition flue in, or chimney back wall in / 4)")
    ax1.set_ylabel("Natural-Draft Air Flow at Cone 10 (g/s)")
    ax1.set_title("Multi-Chamber Climbing Flue & Chimney Air Coupling")
    ax1.legend(fontsize=7.5)
    ax1.grid(True, linestyle=":", alpha=0.45)

    s7c = [r for r in ok if r.get("study") == "7C-electric-coil-longevity"]
    ax2.axhspan(0, 14.0, color="#bbf7d0", alpha=0.35)
    ax2.axvspan(2.0, 4.5, color="#dbeafe", alpha=0.35)
    ax2.axhline(14.0, color="#16a34a", linestyle="--", linewidth=1.0, label="<= 14 W/in2 limit")
    for mid, marker in (
        ("skutt-km-1227-3", "o"),
        ("example-electric-front-loader", "s"),
        ("electric-car-45", "^"),
    ):
        mrows = [r for r in s7c if r["model_id"] == mid and str(r["alloy"]) == "kanthal-a1"]
        ax2.plot(
            [float(r["pitch_ratio"]) for r in mrows],
            [float(r["surface_load_W_in2"]) for r in mrows],
            marker=marker,
            label=f"{mid} (kanthal-a1, AWG 9..16)",
        )
        for r in mrows:
            ax2.annotate(
                f"#{r['wire_gauge']}",
                (float(r["pitch_ratio"]), float(r["surface_load_W_in2"])),
                fontsize=6.5,
                xytext=(4, 2),
                textcoords="offset points",
            )
    ax2.set_xlim(0.5, 10.0)
    ax2.set_ylim(
        0, min(50.0, max((float(r["surface_load_W_in2"]) for r in s7c), default=30.0) * 1.1)
    )
    ax2.set_xlabel("Coil Pitch Ratio (pitch / wire diameter, safe 2..4.5x)")
    ax2.set_ylabel("Wire Surface Load (W / sq in)")
    ax2.set_title("Electric Coil Longevity Envelope (Kanthal A-1 AWG 9..16)")
    ax2.legend(fontsize=7.3, loc="upper right")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave7_climbing_and_electric_coils.png", dpi=160)
    plt.close(fig)


def _plot_wave8(esc_rows: list[dict[str, Any]], econ_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok_e = [r for r in esc_rows if r.get("status") == "ok"]

    # Plot 1: Cone escalation curves
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.4, 5.8), constrained_layout=True)
    by_m: dict[str, list[dict[str, Any]]] = {}
    for r in ok_e:
        by_m.setdefault(str(r["model_id"]), []).append(r)
    for mid, mrows in sorted(by_m.items()):
        mrows.sort(key=lambda r: float(r["rating_C"]))
        color = FAMILY_COLORS.get(str(mrows[0]["kind"]), "#334155")
        c6 = next((r for r in mrows if str(r["rating_cone"]) == "6"), None)
        e6 = c6["gross_energy_MJ"] if c6 is not None else None
        if e6 and float(e6) > 0:
            ax1.plot(
                [float(r["rating_C"]) for r in mrows],
                [float(r["gross_energy_MJ"] or 0.0) / float(e6) for r in mrows],
                marker="o",
                label=f"{mid} ({mrows[0]['kind']})",
                color=color,
            )
        pts_t = [r for r in mrows if r["time_to_target_h"] is not None]
        if pts_t:
            ax2.plot(
                [float(r["rating_C"]) for r in pts_t],
                [float(r["time_to_target_h"]) for r in pts_t],
                marker="s",
                label=mid,
                color=color,
            )
    for tc, lbl in ((998, "06"), (1222, "6"), (1285, "10"), (1306, "12")):
        ax1.axvline(tc, color="#94a3b8", linestyle=":", linewidth=1.0)
        ax2.axvline(tc, color="#94a3b8", linestyle=":", linewidth=1.0)
        ax1.text(
            tc + 4,
            0.03,
            f"C{lbl}",
            transform=ax1.get_xaxis_transform(),
            fontsize=7,
            color="#475569",
        )
    ax1.set_xlabel("Target Rating Temperature (C)")
    ax1.set_ylabel("Gross Firing Energy Normalized to Cone 6 (= 1.0)")
    ax1.set_title("Cone 06 -> 6 -> 10 -> 12 Energy Escalation Multiplier")
    ax1.legend(fontsize=7.0, loc="upper left")
    ax1.grid(True, linestyle=":", alpha=0.45)

    ax2.set_xlabel("Target Rating Temperature (C)")
    ax2.set_ylabel("Full-Power Climb Time (h)")
    ax2.set_title("Firing Climb Duration vs Target Cone Temperature")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave8_cone_escalation_curves.png", dpi=160)
    plt.close(fig)

    # Plot 2: Operating Cost Scorecard across all 27 catalog kilns
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.0, 7.2), constrained_layout=True)
    fuel_colors = {
        "electric": "#0891b2",
        "natural-gas": "#ea580c",
        "propane": "#dc2626",
        "wood": "#7c3aed",
    }
    sorted_e = sorted(econ_rows, key=lambda r: float(r["cost_per_kg_ware_usd"] or 999.0))
    y_pos = list(range(len(sorted_e)))
    vals1 = [float(r["cost_per_kg_ware_usd"] or 0.0) for r in sorted_e]
    cols1 = [fuel_colors.get(str(r["fuel_type"]), "#64748b") for r in sorted_e]
    ax1.barh(y_pos, vals1, color=cols1)
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels([f"{r['model_id']} ({r['fuel_type']})" for r in sorted_e], fontsize=7.2)
    ax1.set_xlabel("Operating Energy Cost per kg Ware ($ USD / kg)")
    ax1.set_title("Studio Firing Operating Cost per kg Ware (27 Catalog Kilns)")
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    for r in econ_rows:
        c_fire = float(r["cost_per_firing_usd"] or 0.0)
        if c_fire > 0:
            c = fuel_colors.get(str(r["fuel_type"]), "#64748b")
            ax2.scatter(float(r["chamber_vol_ft3"]), c_fire, color=c, s=60, alpha=0.9)
            ax2.annotate(
                str(r["model_id"]).replace("updraft-test-", "ut-").replace("example-", "ex-"),
                (float(r["chamber_vol_ft3"]), c_fire),
                fontsize=6.5,
                xytext=(4, 2),
                textcoords="offset points",
            )
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_xlabel("Chamber Volume (cu ft, log scale)")
    ax2.set_ylabel("Fuel / Power Cost per Firing ($ USD, log scale)")
    ax2.set_title("Single-Firing Energy Bill vs Kiln Scale")
    handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=c, markersize=7, label=f)
        for f, c in fuel_colors.items()
    ]
    ax2.legend(handles=handles, fontsize=8, loc="upper left")
    ax2.grid(True, which="both", linestyle=":", alpha=0.4)
    fig.savefig(PLOTS_DIR / "wave8_operating_cost_scorecard.png", dpi=160)
    plt.close(fig)


def _wave7_stoke_job(job: dict[str, Any]) -> dict[str, Any]:
    p = Path(str(job["path"]))
    mid = p.stem
    variant = str(job["variant"])
    changes = job.get("changes")
    row: dict[str, Any] = {
        "study": "7A-wood-stoking-modes",
        "model_id": mid,
        "variant": variant,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.varied(p, changes, basis="wave7-stoking")
        row["kind"] = str(kiln.kind)
        k_kind = str(kiln.kind)
        paced = bool(job["paced"])
        open_up = bool(job["open_up"])
        logged = bool(job.get("logged", False))
        if k_kind == "groundhog":
            firing_obj = groundhog_heat.fire(kiln, paced=paced, open_up=open_up)
        elif k_kind == "fast-fire":
            firing_obj = fast_fire_heat.fire(kiln, paced=paced, logged=logged, open_up=open_up)
        else:
            firing_obj = climbing_heat.fire(kiln, paced=paced)
        budget = _run_firing_budget(firing_obj)
        row.update(budget)
        if firing_obj.stokes:
            row["mean_air_share_pct"] = round(
                100.0 * sum(float(s.share) for s in firing_obj.stokes) / len(firing_obj.stokes),
                1,
            )
            row["mean_air_ratio"] = round(
                sum(float(s.air_ratio) for s in firing_obj.stokes) / len(firing_obj.stokes),
                3,
            )
        else:
            row["mean_air_share_pct"] = None
            row["mean_air_ratio"] = None
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:160]}"
    return row


def run_wave7() -> int:
    # 7A: Wood stoking modes
    stoke_jobs: list[dict[str, Any]] = []
    for mid in (
        "meaders-groundhog",
        "groundhog-basic",
        "olsen-fast-fire",
        "fast-fire-anderson",
        "bidai",
        "kawaii",
    ):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        stoke_jobs.append({"path": p, "variant": "flat-out", "paced": False, "open_up": False})
        for rate in (60, 100, 150):
            ch = {"fire.climb": f"{rate} delta_degC/hour"}
            stoke_jobs.append(
                {
                    "path": p,
                    "variant": f"paced-damper-{rate}C/h",
                    "changes": ch,
                    "paced": True,
                    "open_up": False,
                }
            )
            if mid not in ("bidai", "kawaii"):
                stoke_jobs.append(
                    {
                        "path": p,
                        "variant": f"paced-openup-{rate}C/h",
                        "changes": ch,
                        "paced": True,
                        "open_up": True,
                    }
                )
        if mid in ("olsen-fast-fire", "fast-fire-anderson"):
            stoke_jobs.append(
                {
                    "path": p,
                    "variant": "logged-book",
                    "paced": False,
                    "open_up": False,
                    "logged": True,
                }
            )

    workers = max(1, min(len(stoke_jobs), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows_7a = list(pool.map(_wave7_stoke_job, stoke_jobs))

    # 7B: Climbing flue height & chimney back_wall_height coupling
    jobs_7b: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []
    for mid, ch_hs in (
        ("bidai", (30, 41, 60, 84, 120)),
        ("kawaii", (45, 60, 84, 108, 132)),
    ):
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for fh in (6, 9, 12, 15, 18):
            jobs_7b.append(
                (
                    p,
                    {"partitions.flue_height": f"{fh} in"},
                    False,
                    {
                        "study": "7B-climbing-flue-coupling",
                        "sub": "flue_height",
                        "variant": f"flue_h={fh}in",
                        "param_in": float(fh),
                    },
                )
            )
        for ch_in in ch_hs:
            jobs_7b.append(
                (
                    p,
                    {"chimney.back_wall_height": f"{ch_in} in"},
                    False,
                    {
                        "study": "7B-climbing-flue-coupling",
                        "sub": "chimney_height",
                        "variant": f"chimney={ch_in}in",
                        "param_in": float(ch_in),
                    },
                )
            )
    rows_7b = _run_jobs(jobs_7b)

    # 7C: Electric coil alloy x wire gauge design envelope (fast analytical check)
    rows_7c: list[dict[str, Any]] = []
    alloy_names = sorted(library.alloys())
    for mid in ("skutt-km-1227-3", "example-electric-front-loader", "electric-car-45"):
        p = RESOLVED_DIR / f"{mid}.yaml"
        for alloy_id in alloy_names:
            alloy_obj = library.alloy(alloy_id)
            max_air_c = round(float(si(alloy_obj.max_air_temperature, "degC")), 0)
            for gauge in range(9, 17):
                r7c: dict[str, Any] = {
                    "study": "7C-electric-coil-longevity",
                    "model_id": mid,
                    "alloy": alloy_id,
                    "wire_gauge": gauge,
                    "variant": f"{alloy_id}/AWG{gauge}",
                    "status": "ok",
                    "error": None,
                    "max_air_temp_C": max_air_c,
                }
                try:
                    kiln_el: Any = build.varied(
                        p,
                        {"elements.alloy": alloy_id, "elements.wire_gauge": str(gauge)},
                        basis="wave7-coils",
                    )
                    r7c["kind"] = str(kiln_el.kind)
                    if kiln_el.kind == "round-electric":
                        ed = elements.design(kiln_el, round_electric.Geometry.of(kiln_el))
                        surf = float(ed.surface_load_w_in2)
                        pr = float(ed.pitch_ratio)
                        wl = float(ed.wire_length)
                        turns = float(ed.turns)
                        r_hot = float(ed.resistance_hot)
                        line_i = float(ed.amps * ed.branches)
                    else:
                        bed = box_electric_heat.design_elements(kiln_el)
                        surf = float(bed.surface_load_w_in2)
                        pr = float(bed.pitch_ratio)
                        wl = float(bed.wire_length_m)
                        turns = float(bed.turns)
                        r_hot = float(bed.resistance_hot_ohm)
                        line_i = float(bed.line_current_a)
                    r7c.update(
                        {
                            "surface_load_W_in2": round(surf, 2),
                            "pitch_ratio": round(pr, 2),
                            "wire_length_m": round(wl, 2),
                            "turns": round(turns, 1),
                            "resistance_hot_ohm": round(r_hot, 2),
                            "line_current_A": round(line_i, 1),
                            "in_kanthal_envelope": (surf <= 14.0 and 2.0 <= pr <= 4.5),
                        }
                    )
                except Exception as exc:
                    r7c["status"] = "error"
                    r7c["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:140]}"
                rows_7c.append(r7c)

    all_rows = rows_7a + rows_7b + rows_7c
    _write_table(all_rows, "wave7_stoking_flues_coils")
    _plot_wave7(all_rows)

    ok_cnt = sum(1 for r in all_rows if r.get("status") == "ok")
    hdr7 = "| Study | Model | Variant | Metric A | Metric B | Metric C | Notes |"
    lines = [
        "## Wave 7 — Wood Stoking Modes, Climbing Flue Coupling, & Electric Coil Envelope",
        "",
        f"- **Evaluated:** {len(all_rows)} cases (`{ok_cnt}` ok) across 3 sub-studies.",
        "- **Outputs:** `wave7_stoking_flues_coils.csv/.json` and 2 plots.",
        "",
        hdr7,
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows_7a:
        if r["status"] != "ok":
            lines.append(
                f"| 7A | `{r['model_id']}` | {r['variant']} | err | - | - | {r['error']} |"
            )
            continue
        t_h = f"{r['time_to_target_h']:.2f}h" if r["time_to_target_h"] else "never"
        lines.append(
            f"| 7A | `{r['model_id']}` | {r['variant']} | {t_h} "
            f"| {r['wood_burned_kg'] or 0:.0f} kg wood | {r['mean_air_share_pct'] or 0:.0f}% share "
            f"| mean lam={r['mean_air_ratio'] or 0:.2f} |"
        )
    for r in rows_7b:
        if r["status"] != "ok":
            lines.append(
                f"| 7B | `{r['model_id']}` | {r['variant']} | err | - | - | {r['error']} |"
            )
            continue
        t_h = f"{r['time_to_target_h']:.2f}h" if r["time_to_target_h"] else "never"
        lines.append(
            f"| 7B | `{r['model_id']}` | {r['variant']} | {r['air_flow_g_s'] or 0:.1f} g/s air "
            f"| {r['draft_lift_Pa'] or 0:.1f} Pa | {r['wood_burned_kg'] or 0:.0f} kg wood "
            f"| {t_h} |"
        )
    for r in rows_7c:
        if r["status"] == "ok" and r["alloy"] in ("kanthal-a1", "kanthal-apm"):
            lines.append(
                f"| 7C | `{r['model_id']}` | {r['variant']} | {r['surface_load_W_in2']:.1f} W/in2 "
                f"| pitch {r['pitch_ratio']:.2f}x | {r['wire_length_m']:.1f} m "
                f"| safe={r['in_kanthal_envelope']} |"
            )

    _append_summary("<!-- START:WAVE7 -->", "\n".join(lines))
    print(f"Wave 7 complete: {ok_cnt}/{len(all_rows)} ok -> {OUT_DIR}")
    return 0


def run_wave8() -> int:
    # 8A: Cone 06 -> 04 -> 6 -> 8 -> 10 -> 12 escalation
    cones = (
        ("06", "1828 degF"),
        ("04", "1940 degF"),
        ("6", "2232 degF"),
        ("8", "2305 degF"),
        ("10", "2345 degF"),
        ("12", "2383 degF"),
    )
    esc_models = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "electric-car-45",
        "kahler-salt",
        "olsen-50-patent",
        "olsen-50-car",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "meaders-groundhog",
        "olsen-fast-fire",
        "bidai",
    )
    jobs_8a: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []
    for mid in esc_models:
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for cone, temp_f in cones:
            jobs_8a.append(
                (
                    p,
                    {"rating.cone": cone, "rating.temperature": temp_f},
                    False,
                    {"study": "8A-cone-escalation", "variant": f"Cone {cone}"},
                )
            )
    esc_rows = _run_jobs(jobs_8a)
    _write_table(esc_rows, "wave8_cone_escalation")

    # 8B: 27-model studio firing operating cost scorecard (built from real Wave 1 metrics)
    w1_path = OUT_DIR / "wave1_catalog_baseline.json"
    if not w1_path.exists():
        run_wave1()
    w1_rows: list[dict[str, Any]] = json.loads(w1_path.read_text(encoding="utf-8"))
    tariffs_gj = {
        "electric": 1e3 / 3600.0 * 0.16 * 1e3,  # $0.16 / kWh = $44.44 / GJ
        "natural-gas": 1000.0 / 105.5056 * 1.60,  # $1.60 / therm = $15.17 / GJ
        "propane": 1000.0 / 96.5376 * 3.20,  # $3.20 / gal (91.5k BTU) = $33.15 / GJ
    }
    econ_rows: list[dict[str, Any]] = []
    for r in w1_rows:
        if r.get("status") != "ok":
            continue
        mid = str(r["model_id"])
        kiln_obj: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        fuel_t = _fuel_type(kiln_obj)
        gross_mj = float(r["gross_energy_MJ"] or 0.0)
        ware_kg = float(r["ware_kg"] or 1.0)
        vol_ft3 = float(r["chamber_vol_ft3"] or 1.0)
        if fuel_t == "wood":
            wood_kg = float(r["wood_burned_kg"]) if r["wood_burned_kg"] else gross_mj / 18.5
            cost_usd = wood_kg * (250.0 / 1550.0)  # $250/cord (~1550 kg dry hardwood)
        else:
            cost_usd = (gross_mj / 1000.0) * tariffs_gj[fuel_t]
        econ_rows.append(
            {
                "study": "8B-economics-scorecard",
                "model_id": mid,
                "kind": r["kind"],
                "fuel_type": fuel_t,
                "rating_cone": r["rating_cone"],
                "chamber_vol_ft3": round(vol_ft3, 2),
                "ware_kg": round(ware_kg, 1),
                "reached": r["reached"],
                "time_to_target_h": r["time_to_target_h"],
                "gross_energy_MJ": round(gross_mj, 1),
                "cost_per_firing_usd": round(cost_usd, 2),
                "cost_per_kg_ware_usd": round(cost_usd / max(ware_kg, 1e-6), 3),
                "cost_per_ft3_usd": round(cost_usd / max(vol_ft3, 1e-6), 2),
                "ware_efficiency_pct": r["ware_efficiency_pct"],
            }
        )
    econ_rows.sort(key=lambda r: float(r["cost_per_kg_ware_usd"]))
    _write_table(econ_rows, "wave8_economics_scorecard")
    _plot_wave8(esc_rows, econ_rows)

    ok8a = sum(1 for r in esc_rows if r.get("status") == "ok")
    lines = [
        "## Wave 8 — Cone 06..12 Firing Escalation & Cross-Catalog Operating Cost Scorecard",
        "",
        "Tariff basis: electricity `$0.16/kWh`, natural gas `$1.60/therm`, propane `$3.20/gal`,"
        " dry split hardwood `$250/cord (1,550 kg)`.",
        "",
        f"### 8A — Cone Escalation (`{ok8a}/{len(esc_rows)}` ok)",
        "",
        "| Model | Cone | Rating (C) | Climb (h) | Loss (W) | Gross (MJ) | Ware Eff (%) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in esc_rows:
        if r["status"] != "ok":
            lines.append(f"| `{r['model_id']}` | {r['variant']} | err | - | - | - | - |")
            continue
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        lines.append(
            f"| `{r['model_id']}` | {r['variant']} | {r['rating_C']:.0f} | {t_h} "
            f"| {r['steady_loss_W']:.0f} | {r['gross_energy_MJ'] or 0:.0f} "
            f"| {r['ware_efficiency_pct'] or 0:.1f}% |"
        )
    lines.extend(
        [
            "",
            "### 8B — Studio Operating Cost Ranking Across All 27 Kilns ($ / kg Ware)",
            "",
            "| Rank | Model | Fuel | Vol (ft3) | Ware (kg) | Gross (MJ) | Cost/Fire ($) "
            "| $/kg Ware | $/ft3 | Reached |",
            "|---:|---|---|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for idx, r in enumerate(econ_rows, start=1):
        lines.append(
            f"| {idx} | `{r['model_id']}` | {r['fuel_type']} | {r['chamber_vol_ft3']:.1f} "
            f"| {r['ware_kg']:.0f} | {r['gross_energy_MJ']:.0f} | ${r['cost_per_firing_usd']:.2f} "
            f"| ${r['cost_per_kg_ware_usd']:.3f} | ${r['cost_per_ft3_usd']:.2f} | {r['reached']} |"
        )
    _append_summary("<!-- START:WAVE8 -->", "\n".join(lines))
    print(f"Wave 8 complete: {ok8a}/{len(esc_rows)} cone, {len(econ_rows)} econ -> {OUT_DIR}")
    return 0


def _crossing_rate_c_h(points: Sequence[Any], target_c: float) -> tuple[float | None, float | None]:
    """Return (time_h, inst_rate_C_h) when ``p.chamber - 273.15`` crosses ``target_c``."""
    target_k = target_c + 273.15
    for prev, cur in itertools.pairwise(points):
        if float(cur.chamber) >= target_k:
            dt_h = max(float(cur.time - prev.time) / 3600.0, 1e-6)
            rate = float(cur.chamber - prev.chamber) / dt_h
            return round(float(cur.time) / 3600.0, 3), round(rate, 1)
    return None, None


def _wave9_job(spec: tuple[str, dict[str, str] | None, float | None]) -> dict[str, Any]:
    mid, changes, lim_h = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {"model_id": mid, "status": "ok", "error": None}
    try:
        kiln: Any = build.varied(p, changes, basis="wave9-anatomy")
        k_kind = str(kiln.kind)
        kind = build.kind_of(kiln)
        rating_k = float(kiln.rating.temperature.kelvin())
        loss = kind.loss(kiln, rating_k)
        reg0_steady_c = float(next(iter(loss.parts.values())).surface) - 273.15

        if lim_h is not None and k_kind == "bizen":
            firing_obj = bizen_heat.fire(kiln, limit_hours=lim_h)
        else:
            firing_obj = kind.fire(kiln)

        pts = firing_obj.points
        budget = _run_firing_budget(firing_obj)
        t_200, _ = _crossing_rate_c_h(pts, 200.0)
        t_573, r_573 = _crossing_rate_c_h(pts, 573.0)
        _, r_950 = _crossing_rate_c_h(pts, 950.0)
        skin_end_c = float(pts[-1].surface) - 273.15

        step_ware_pcts: list[float] = []
        last_flue_pct = 0.0
        traj: list[dict[str, float]] = []
        for idx, (prev, cur) in enumerate(itertools.pairwise(pts)):
            tot_step = float(cur.load + cur.stored + cur.lost + cur.flue)
            dt_h = max(float(cur.time - prev.time) / 3600.0, 1e-6)
            dt_rate = float(cur.chamber - prev.chamber) / dt_h
            if tot_step > 1e-6:
                ware_p = 100.0 * float(cur.load) / tot_step
                stor_p = 100.0 * float(cur.stored) / tot_step
                loss_p = 100.0 * float(cur.lost) / tot_step
                flue_p = 100.0 * float(cur.flue) / tot_step
                step_ware_pcts.append(ware_p)
                last_flue_pct = flue_p
            else:
                ware_p = stor_p = loss_p = flue_p = 0.0
            if idx % 5 == 0 or idx == len(pts) - 2:
                traj.append(
                    {
                        "time_h": round(float(cur.time) / 3600.0, 3),
                        "chamber_C": round(float(cur.chamber) - 273.15, 1),
                        "surface_C": round(float(cur.surface) - 273.15, 1),
                        "dT_dt_C_h": round(dt_rate, 1),
                        "ware_pct": round(ware_p, 1),
                        "stored_pct": round(stor_p, 1),
                        "loss_pct": round(loss_p, 1),
                        "flue_pct": round(flue_p, 1),
                    }
                )

        row.update(budget)
        row.update(
            {
                "kind": k_kind,
                "time_to_200C_h": t_200,
                "time_to_573C_h": t_573,
                "rate_at_573C_C_h": r_573,
                "rate_at_950C_C_h": r_950,
                "transient_skin_at_cone_C": round(skin_end_c, 1),
                "steady_region0_C": round(reg0_steady_c, 1),
                "thermal_lag_skin_C": round(reg0_steady_c - skin_end_c, 1),
                "peak_ware_share_pct": round(max(step_ware_pcts), 1) if step_ware_pcts else 0.0,
                "final_flue_share_pct": round(last_flue_pct, 1),
                "trajectory": traj,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:160]}"
    return row


def _plot_wave9(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]

    # Plot 1: Temp trajectory & instantaneous dT/dt climb rate vs chamber T
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.8, 6.0), constrained_layout=True)
    for r in ok:
        traj = r["trajectory"]
        if not traj:
            continue
        color = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        ts = [max(0.02, float(pt["time_h"])) for pt in traj]
        cs = [float(pt["chamber_C"]) for pt in traj]
        rates = [float(pt["dT_dt_C_h"]) for pt in traj]
        ax1.plot(ts, cs, label=f"{r['model_id']} ({r['kind']})", color=color, linewidth=1.8)
        ax2.plot(cs, rates, label=str(r["model_id"]), color=color, linewidth=1.6, alpha=0.9)

    for temp_c, lbl in ((573, "573 C quartz"), (950, "950 C body red."), (1285, "1285 C C10")):
        ax1.axhline(temp_c, color="#94a3b8", linestyle="--", linewidth=0.9)
        ax1.text(0.025, temp_c + 18, lbl, fontsize=6.8, color="#475569")
        ax2.axvline(temp_c, color="#94a3b8", linestyle=":", linewidth=0.9)

    ax1.set_xscale("log")
    ax1.set_xlabel("Firing Elapsed Time (hours, log scale)")
    ax1.set_ylabel("Chamber Temperature (C)")
    ax1.set_title("Transient Firing Curves Across All 11 Kiln Families")
    ax1.legend(fontsize=7.0, loc="lower right")
    ax1.grid(True, which="both", linestyle=":", alpha=0.4)

    for r_lim, lbl, col in (
        (60, "60 C/h (Orton)", "#16a34a"),
        (150, "150 C/h (Orton fast)", "#0891b2"),
        (250, "250 C/h quartz caution", "#dc2626"),
    ):
        ax2.axhline(r_lim, color=col, linestyle="--", linewidth=1.0, label=lbl)
    ax2.set_yscale("log")
    ax2.set_xlabel("Chamber Temperature (C)")
    ax2.set_ylabel("Instantaneous Climb Rate dT/dt (C/h, log scale)")
    ax2.set_title("Instantaneous Heating Rate vs Chamber Temp")
    ax2.legend(fontsize=6.8, loc="upper right", ncols=2)
    ax2.grid(True, which="both", linestyle=":", alpha=0.4)
    fig.savefig(PLOTS_DIR / "wave9_transient_temp_and_climb_rates.png", dpi=160)
    plt.close(fig)

    # Plot 2: Instantaneous % energy splits vs Chamber Temp for 4 archetype families
    archetypes = (
        "skutt-km-1227-3",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "olsen-fast-fire",
    )
    by_mid = {str(r["model_id"]): r for r in ok}
    fig, axes = plt.subplots(2, 2, figsize=(14.4, 9.0), constrained_layout=True)
    for ax, mid in zip(axes.flat, archetypes, strict=True):
        r = by_mid.get(mid)
        if not r or not r["trajectory"]:
            continue
        traj = r["trajectory"]
        cs = [float(pt["chamber_C"]) for pt in traj]
        w_p = [float(pt["ware_pct"]) for pt in traj]
        s_p = [float(pt["stored_pct"]) for pt in traj]
        l_p = [float(pt["loss_pct"]) for pt in traj]
        f_p = [float(pt["flue_pct"]) for pt in traj]
        ax.stackplot(
            cs,
            w_p,
            s_p,
            l_p,
            f_p,
            labels=["Ware & Shelves", "Brick Storage", "Shell Exterior Loss", "Flue Loss"],
            colors=["#16a34a", "#f59e0b", "#dc2626", "#64748b"],
            alpha=0.88,
        )
        ax.set_xlim(min(cs), max(cs))
        ax.set_ylim(0, 100)
        ax.set_xlabel("Chamber Temperature (C)")
        ax.set_ylabel("Instantaneous Input Split (%)")
        ax.set_title(f"{mid} ({r['kind']})")
        ax.grid(True, linestyle=":", alpha=0.35)
    axes[0, 0].legend(loc="upper right", fontsize=7.5)
    fig.suptitle("Wave 9 — Instantaneous Heat Partition From Cold Start to Cone 10", fontsize=12)
    fig.savefig(PLOTS_DIR / "wave9_instantaneous_power_splits.png", dpi=160)
    plt.close(fig)


def run_wave9() -> int:
    specs: list[tuple[str, dict[str, str] | None, float | None]] = [
        ("skutt-km-1227-3", None, None),
        ("example-electric-front-loader", None, None),
        ("kahler-salt", None, None),
        ("olsen-50-car", None, None),
        ("olsen-50-patent", None, None),
        ("pnw-hybrid-crossdraft", None, None),
        ("example-catenary-gas-kiln", None, None),
        ("meaders-groundhog", None, None),
        ("olsen-fast-fire", None, None),
        ("bidai", None, None),
        ("fujiwara-bizen", {"fire.moisture": "0.05"}, 60.0),
    ]
    workers = max(1, min(len(specs), (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        full_rows = list(pool.map(_wave9_job, specs))

    traj_payload = {
        str(r["model_id"]): r.get("trajectory", []) for r in full_rows if r.get("status") == "ok"
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "wave9_trajectories.json").write_text(
        json.dumps(traj_payload, indent=1), encoding="utf-8"
    )
    summary_rows = [{k: v for k, v in r.items() if k != "trajectory"} for r in full_rows]
    _write_table(summary_rows, "wave9_transient_anatomy")
    _plot_wave9(full_rows)

    ok_cnt = sum(1 for r in summary_rows if r.get("status") == "ok")
    hdr9 = (
        "| Model | Kind | 200C (h) | 573C (h) | dT/dt@573C | dT/dt@950C | Final 100K "
        "| Skin@Cone (C) | Steady Reg0 (C) | Lag (C) | Peak Ware (%) | End Flue (%) |"
    )
    lines = [
        "## Wave 9 — Transient Firing Trajectory Anatomy Across All 11 Kiln Families",
        "",
        f"- **Evaluated:** {len(summary_rows)} canonical models (`{ok_cnt}` ok;"
        " `fujiwara-bizen` run with dry `5%` wood over 60h horizon).",
        "- **Outputs:** `wave9_transient_anatomy.csv/.json`, `wave9_trajectories.json`,"
        " and 2 plots.",
        "",
        hdr9,
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | err | - | - | - | - | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} "
            f"| {r['time_to_200C_h'] or 0:.2f} | {r['time_to_573C_h'] or 0:.2f} "
            f"| {r['rate_at_573C_C_h'] or 0:.0f} | {r['rate_at_950C_C_h'] or 0:.0f} "
            f"| {r['final_rate_K_per_h'] or 0:.0f} | {r['transient_skin_at_cone_C']:.1f} "
            f"| {r['steady_region0_C']:.1f} | {r['thermal_lag_skin_C']:.1f} "
            f"| {r['peak_ware_share_pct']:.1f}% | {r['final_flue_share_pct']:.1f}% |"
        )
    _append_summary("<!-- START:WAVE9 -->", "\n".join(lines))
    print(f"Wave 9 complete: {ok_cnt}/{len(summary_rows)} ok -> {OUT_DIR}")
    return 0


def _plot_wave10(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    ok = [r for r in rows if r.get("status") == "ok"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.6, 5.8), constrained_layout=True)

    styles = {0: "-", 5280: "--", 8000: ":"}
    for mid in ("olsen-fast-fire", "example-catenary-gas-kiln", "pnw-hybrid-crossdraft"):
        color = FAMILY_COLORS.get(
            "fast-fire"
            if "fast-fire" in mid
            else ("catenary" if "catenary" in mid else "crossdraft"),
            "#334155",
        )
        for elev_ft in (0, 5280, 8000):
            sub = sorted(
                [
                    r
                    for r in ok
                    if r["model_id"] == mid
                    and int(r["elevation_ft"]) == elev_ft
                    and r["variant"].startswith("ch+")
                ],
                key=lambda r: float(r["chimney_ft"]),
            )
            if sub:
                xs = [float(r["chimney_ft"]) for r in sub]
                ds = [
                    float(
                        r["draft_surplus_Pa"]
                        if r["draft_surplus_Pa"] is not None
                        else r["draft_lift_Pa"]
                    )
                    for r in sub
                ]
                ax1.plot(
                    xs,
                    ds,
                    linestyle=styles[elev_ft],
                    marker="o",
                    color=color,
                    label=f"{mid} @ {elev_ft} ft",
                )
    ax1.axhline(0.0, color="#dc2626", linestyle="-.", linewidth=1.0)
    ax1.set_xlabel("Chimney Height (ft)")
    ax1.set_ylabel("Draft Surplus / Lift at Cone 10 (Pa)")
    ax1.set_title("High-Altitude Chimney Height Compensation (0 / 5,280 / 8,000 ft)")
    ax1.legend(fontsize=6.9, loc="upper left", ncols=2)
    ax1.grid(True, linestyle=":", alpha=0.45)

    ff_rows = sorted(
        [r for r in ok if r["model_id"] == "olsen-fast-fire"],
        key=lambda r: (int(r["elevation_ft"]), float(r["chimney_ft"]), int(r["found_courses"])),
    )
    for label_key, fc_t, ch_t, col, marker in (
        ("5-course base, 14 ft", 5, 14.0, "#16a34a", "o"),
        ("6-course Fig 5-39, 14 ft", 6, 14.0, "#0891b2", "s"),
        ("5-course +4 ft stack (18 ft)", 5, 18.0, "#ea580c", "^"),
        ("6-course +4 ft stack (18 ft)", 6, 18.0, "#7c3aed", "D"),
    ):
        pts = [
            r for r in ff_rows if int(r["found_courses"]) == fc_t and float(r["chimney_ft"]) == ch_t
        ]
        if pts:
            ax2.plot(
                [int(r["elevation_ft"]) for r in pts],
                [float(r["time_to_target_h"] or 0.0) for r in pts],
                color=col,
                marker=marker,
                label=label_key,
            )
    ax2.set_xlabel("Site Elevation (ft)")
    ax2.set_ylabel("Olsen Fast-Fire Cone 10 Climb Time (h)")
    ax2.set_title("Olsen Fast-Fire High-Altitude Fixes: 6th Course vs Taller Chimney")
    ax2.legend(fontsize=7.6, loc="upper left")
    ax2.grid(True, linestyle=":", alpha=0.45)
    fig.savefig(PLOTS_DIR / "wave10_altitude_compensation.png", dpi=160)
    plt.close(fig)


def run_wave10() -> int:
    jobs: list[tuple[str, dict[str, str] | None, bool, dict[str, Any]]] = []
    specs = (
        ("olsen-fast-fire", 14, (14, 16, 18, 20, 22, 26)),
        ("example-catenary-gas-kiln", 10, (10, 12, 14, 16, 18, 22)),
        ("pnw-hybrid-crossdraft", 8, (8, 10, 12, 14, 16, 20)),
        ("olsen-crossdraft-36", 12, (12, 14, 16, 18, 20, 24)),
    )
    for mid, _base_ft, heights in specs:
        p = str(RESOLVED_DIR / f"{mid}.yaml")
        for elev_ft in (0, 5280, 8000):
            for h_ft in heights:
                jobs.append(
                    (
                        p,
                        {"site.elevation": f"{elev_ft} ft", "chimney.height": f"{h_ft} ft"},
                        False,
                        {
                            "study": "10A-altitude-compensation",
                            "variant": f"ch+{h_ft - _base_ft}ft@{elev_ft}",
                            "elevation_ft": elev_ft,
                            "chimney_ft": float(h_ft),
                            "found_courses": 5 if mid == "olsen-fast-fire" else 0,
                        },
                    )
                )

    ff_p = str(RESOLVED_DIR / "olsen-fast-fire.yaml")
    for elev_ft in (0, 5280, 8000):
        for h_ft in (14, 18):
            jobs.append(
                (
                    ff_p,
                    {
                        "site.elevation": f"{elev_ft} ft",
                        "chimney.height": f"{h_ft} ft",
                        "foundation.courses": "6",
                    },
                    False,
                    {
                        "study": "10A-altitude-compensation",
                        "variant": f"6course-ch{h_ft}ft@{elev_ft}",
                        "elevation_ft": elev_ft,
                        "chimney_ft": float(h_ft),
                        "found_courses": 6,
                    },
                )
            )

    rows = _run_jobs(jobs)
    _write_table(rows, "wave10_high_altitude_retrofits")
    _plot_wave10(rows)
    _write_design_rules()

    ok_cnt = sum(1 for r in rows if r.get("status") == "ok")
    hdr10 = (
        "| Model | Elev (ft) | Stack (ft) | Found Courses | Draft (Pa) | Air (g/s) "
        "| Climb (h) | Gross (MJ) |"
    )
    lines = [
        "## Wave 10 — High-Altitude Studio Compensation & Consolidated Design Rules",
        "",
        f"- **Evaluated:** {len(rows)} cases (`{ok_cnt}` ok); distilled `DESIGN_RULES.md`.",
        "- **Outputs:** `wave10_high_altitude_retrofits.csv/.json`, `DESIGN_RULES.md`, and 1 plot.",
        "",
        hdr10,
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        if r.get("status") != "ok":
            lines.append(
                f"| `{r['model_id']}` | {r['elevation_ft']} | {r['chimney_ft']} "
                f"| {r['found_courses']} | err | - | - | - |"
            )
            continue
        d_val = r["draft_surplus_Pa"] if r["draft_surplus_Pa"] is not None else r["draft_lift_Pa"]
        t_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] is not None else "never"
        lines.append(
            f"| `{r['model_id']}` | {r['elevation_ft']} | {r['chimney_ft']:.0f} "
            f"| {r['found_courses']} | {d_val if d_val is not None else 0:.2f} "
            f"| {r['air_flow_g_s'] or 0:.1f} | {t_h} | {r['gross_energy_MJ'] or 0:.0f} |"
        )
    _append_summary("<!-- START:WAVE10 -->", "\n".join(lines))
    print(f"Wave 10 complete: {ok_cnt}/{len(rows)} ok + DESIGN_RULES.md -> {OUT_DIR}")
    return 0
