# pyright: reportPrivateUsage=false
"""Performance study waves 41 through 50."""

from __future__ import annotations

import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from typing import Any, Literal

import numpy as np
from scipy.optimize import brentq
from sksundae.ida import IDA  # pyright: ignore[reportMissingTypeStubs]

from kilndesigner import library
from kilndesigner.ingredients import ingredients as castable_ingredients
from kilndesigner.resolved import bizen_heat, build, crossdraft_heat
from kilndesigner.thermal.surface import STEFAN_BOLTZMANN, StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2 import (
    bom as v2_bom,
)
from kilndesigner.v2 import (
    bricks as v2_bricks,
)
from kilndesigner.v2 import (
    checks as v2_checks,
)
from kilndesigner.v2 import (
    foundation as v2_foundation,
)
from kilndesigner.v2 import (
    hardware as v2_hardware,
)
from kilndesigner.v2 import (
    schedule as v2_schedule,
)
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.geometry import geometry_preview_from_spec
from kilndesigner.v2.heat import (
    cantera_psr,
    cones_kinetic,
    fem25d,
)
from kilndesigner.v2.heat import (
    ground as v2_ground,
)
from kilndesigner.v2.heat import (
    loss_bands as v2_loss_bands,
)
from kilndesigner.v2.heat import (
    partial_lid as v2_partial_lid,
)
from kilndesigner.v2.heat import (
    rays as v2_rays,
)
from kilndesigner.v2.heat import (
    sources as heat_sources,
)
from kilndesigner.v2.heat import (
    walls as v2_walls,
)
from kilndesigner.v2.heat.from_spec import cavity_from_spec
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    BagWallSpec,
    Band,
    LayerSpec,
    LiningSpec,
    load_spec,
)
from kilndesigner.v2.statics import (
    dome as statics_dome,
)
from kilndesigner.v2.statics import (
    nonassoc as statics_nonassoc,
)
from kilndesigner.v2.statics import (
    rigid as statics_rigid,
)
from kilndesigner.v2.statics import (
    sources as statics_sources,
)
from kilndesigner.v2.statics.from_spec import statics_from_spec
from kilndesigner.v2.statics.types import G as STATICS_G
from kilndesigner.v2.synthesize import KilnDesignBrief, synthesize_kiln

from .common import (
    FT3_M3,
    GAS_PATH_FN,
    IN_TO_M,
    OUT_DIR,
    PLOTS_DIR,
    RESOLVED_DIR,
    Line2D,
    _append_summary,
    _chamber_ray_zones,
    _chamber_volume_m3,
    _fuel_type,
    _products_for_kiln,
    _round_opt,
    _write_table,
    plt,
)
from .design_rules import _write_design_rules


def _wave41_catalog_job(
    spec: tuple[str, str, dict[str, str] | None, float | None],
) -> dict[str, Any]:
    label_id, file_id, changes, lim_h = spec
    p = RESOLVED_DIR / f"{file_id}.yaml"
    row: dict[str, Any] = {
        "study": "41A-catalog-cone-heatwork",
        "model_id": label_id,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.varied(p, changes, basis="wave41-cone") if changes else build.load(p)
        k_kind = str(kiln.kind)
        kind = build.kind_of(kiln)
        if lim_h is not None and k_kind == "bizen":
            firing_obj = bizen_heat.fire(kiln, limit_hours=lim_h)
        elif lim_h is not None and k_kind == "crossdraft":
            firing_obj = crossdraft_heat.fire(kiln, limit_hours=lim_h)
        else:
            firing_obj = kind.fire(kiln)

        pts = firing_obj.points
        ts = np.array([float(pt.time) for pt in pts], dtype=np.float64)
        tks = np.array([float(pt.chamber) for pt in pts], dtype=np.float64)
        achieved = cones_kinetic.continuous_cone_number(ts, tks)

        amb_k = float(kiln.site.ambient.kelvin())
        rat_k = float(kiln.rating.temperature.kelvin())
        dur_60 = (rat_k - amb_k) / (60.0 / 3600.0)
        ref_t = np.linspace(0.0, dur_60, 600, dtype=np.float64)
        ref_tk = np.linspace(amb_k, rat_k, 600, dtype=np.float64)
        ref_cone = cones_kinetic.continuous_cone_number(ref_t, ref_tk)

        peak_k = float(np.max(tks))
        t_end = float(ts[-1])
        t_ext30 = np.concatenate([ts, np.array([t_end + 1800.0])])
        tk_ext30 = np.concatenate([tks, np.array([peak_k])])
        cone_30m = cones_kinetic.continuous_cone_number(t_ext30, tk_ext30)

        soak_match = 0.0
        if achieved < ref_cone - 0.02 and bool(firing_obj.reached):

            def _soak_res(
                sm: float,
                t0: np.ndarray = ts,
                tk0: np.ndarray = tks,
                te: float = t_end,
                pk: float = peak_k,
                rc: float = ref_cone,
            ) -> float:
                tx = np.concatenate([t0, np.array([te + sm * 60.0])])
                tkx = np.concatenate([tk0, np.array([pk])])
                return cones_kinetic.continuous_cone_number(tx, tkx) - rc

            if _soak_res(360.0) >= 0.0:
                soak_match = float(brentq(_soak_res, 0.0, 360.0, xtol=1e-4))  # type: ignore[arg-type]
            else:
                soak_match = 360.0

        row.update(
            {
                "kind": k_kind,
                "fuel_type": _fuel_type(kiln),
                "rating_cone": str(kiln.rating.cone.text()),
                "rating_C": round(rat_k - 273.15, 1),
                "reached": bool(firing_obj.reached),
                "time_to_target_h": _round_opt(
                    firing_obj.time_to_target / 3600.0 if firing_obj.time_to_target else None, 2
                ),
                "final_rate_K_per_h": round(float(firing_obj.final_rate), 1),
                "peak_chamber_C": round(peak_k - 273.15, 1),
                "ssb_cone_achieved": round(achieved, 2),
                "cone_label": cones_kinetic.format_cone_label(achieved),
                "ref_60ch_ssb_cone": round(ref_cone, 2),
                "cone_shift_vs_60ch": round(achieved - ref_cone, 2),
                "soak_min_to_match_60ch": round(soak_match, 1),
                "cone_after_30m_soak": round(cone_30m, 2),
                "cone_gain_30m_soak": round(cone_30m - achieved, 2),
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave41(cat_rows: list[dict[str, Any]], mat_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.8, 6.7), constrained_layout=True)

    # Panel 41A: Catalog heat-work shift vs standard 60 C/h reference cone
    ok_a = sorted(
        [r for r in cat_rows if r.get("status") == "ok" and r.get("reached")],
        key=lambda r: float(r["cone_shift_vs_60ch"]),
    )
    ys = list(range(len(ok_a)))
    shifts = [float(r["cone_shift_vs_60ch"]) for r in ok_a]
    cols = ["#2563eb" if v < 0.0 else "#ea580c" for v in shifts]
    ax1.barh(ys, shifts, color=cols, height=0.66, alpha=0.9)
    ax1.axvline(0.0, color="#0f172a", linewidth=1.1, label="Standard 60 C/h Heat-Work")
    min_s = min(shifts or [-1.0])
    max_s = max(shifts or [0.8])
    for idx, r in enumerate(ok_a):
        v = float(r["cone_shift_vs_60ch"])
        sm = float(r["soak_min_to_match_60ch"])
        tag = (
            f"{v:+.2f} ({r['final_rate_K_per_h']:.0f} C/h, {sm:.0f}m eq)"
            if v < -0.05
            else f"{v:+.2f} ({r['final_rate_K_per_h']:.0f} C/h)"
        )
        if v >= 0.0:
            ax1.text(v + 0.03, idx, tag, va="center", ha="left", fontsize=6.1, color="#0f172a")
        else:
            ax1.text(v - 0.03, idx, tag, va="center", ha="right", fontsize=6.1, color="#1e3a8a")
    ax1.set_xlim(min_s - 2.35, max(1.2, max_s + 1.45))
    ax1.set_yticks(ys)
    ax1.set_yticklabels([str(r["model_id"]).replace("example-", "ex-") for r in ok_a], fontsize=7.0)
    ax1.set_xlabel("Achieved Orton Witness Cone Shift vs 60 C/h Cutoff (Cones)")
    ax1.set_title("41A: Kinetic Heat-Work Shift at Cutoff & Equalizing Soak (cones_kinetic)")
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    # Panel 41B: Peak Temp x Isothermal Soak equivalence matrix (starting from 60 C/h ramp)
    soak_sub = [r for r in mat_rows if r.get("study") == "41B-soak-equivalence"]
    temps_h = sorted({int(r["hold_C"]) for r in soak_sub})
    soaks_m = sorted({int(r["soak_min"]) for r in soak_sub})
    smap = {(int(r["hold_C"]), int(r["soak_min"])): r for r in soak_sub}
    grid = np.zeros((len(temps_h), len(soaks_m)), dtype=float)
    for it, tc in enumerate(temps_h):
        for j_s, sm in enumerate(soaks_m):
            rec = smap.get((tc, sm))
            grid[it, j_s] = float(rec["achieved_ssb_cone"]) if rec else np.nan
    vmin_g, vmax_g = float(np.nanmin(grid)), float(np.nanmax(grid))
    im = ax2.imshow(grid, cmap="YlOrRd", vmin=vmin_g, vmax=vmax_g, aspect="auto")
    ax2.set_xticks(range(len(soaks_m)))
    ax2.set_xticklabels([f"{sm} min" for sm in soaks_m], fontsize=8.0)
    ax2.set_yticks(range(len(temps_h)))
    ax2.set_yticklabels([f"{tc} C" for tc in temps_h], fontsize=8.2)
    for it, tc in enumerate(temps_h):
        for j_s, sm in enumerate(soaks_m):
            rec = smap[(tc, sm)]
            cv = float(rec["achieved_ssb_cone"])
            cg = float(rec["cone_gain_from_soak"])
            txt_c = "#ffffff" if cv > vmin_g + 0.58 * (vmax_g - vmin_g) else "#0f172a"
            ax2.text(
                j_s,
                it,
                f"Cone {cv:.2f}\n({cg:+.2f})",
                ha="center",
                va="center",
                fontsize=6.9,
                color=txt_c,
                fontweight="bold" if abs(cv - 10.0) <= 0.35 else "normal",
            )
    cbar = fig.colorbar(im, ax=ax2, shrink=0.9)
    cbar.set_label("Achieved Orton Self-Supporting Cone (60 C/h + Soak)", fontsize=8.0)
    ax2.set_xlabel("Isothermal Soak Duration at Hold Temperature (minutes)")
    ax2.set_ylabel("Peak Kiln Hold Temperature (C)")
    ax2.set_title("41B: Peak-Temperature vs Hold-Time Drop-and-Soak Equivalence Map")

    fig.savefig(PLOTS_DIR / "wave41_orton_cone_kinetics_and_soak.png", dpi=160)
    plt.close(fig)


def run_wave41() -> int:
    specs_a: list[tuple[str, str, dict[str, str] | None, float | None]] = [
        (p.stem, p.stem, None, 24.0 if "crossdraft" in p.stem else None)
        for p in sorted(RESOLVED_DIR.glob("*.yaml"))
    ]
    specs_a.append(("fujiwara-bizen-dry5", "fujiwara-bizen", {"fire.moisture": "0.05"}, 60.0))
    workers_a = max(1, min(len(specs_a), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_a) as pool:
        cat_rows = list(pool.map(_wave41_catalog_job, specs_a))
    _write_table(cat_rows, "wave41_catalog_cone_heatwork")

    # 41B: Rate-shift across heating rates (15..250 C/h) & drop-and-soak equivalence matrix
    mat_rows: list[dict[str, Any]] = []
    amb_k = 294.261
    ref60: dict[str, float] = {}
    for cname, target_ord in (("04", -3.0), ("6", 6.0), ("8", 8.0), ("10", 10.0), ("12", 12.0)):
        for rt in (15, 30, 60, 100, 150, 250):

            def _bend_res(tc_k: float, rate_ch: int = rt, ord_t: float = target_ord) -> float:
                dur = (tc_k - amb_k) / (rate_ch / 3600.0)
                t_a = np.linspace(0.0, dur, 320, dtype=np.float64)
                tk_a = np.linspace(amb_k, tc_k, 320, dtype=np.float64)
                return cones_kinetic.continuous_cone_number(t_a, tk_a) - ord_t

            tk_bend = float(brentq(_bend_res, 1173.15, 1773.15, xtol=1e-3))  # type: ignore[arg-type]
            c_bend = tk_bend - 273.15
            if rt == 60:
                ref60[cname] = c_bend
            mat_rows.append(
                {
                    "study": "41B-rate-shift",
                    "target_cone": cname,
                    "rate_C_h": rt,
                    "hold_C": None,
                    "soak_min": 0,
                    "bend_temp_C": round(c_bend, 1),
                    "shift_vs_60ch_C": None,
                    "achieved_ssb_cone": target_ord,
                    "cone_gain_from_soak": 0.0,
                }
            )
    for r in mat_rows:
        if r["study"] == "41B-rate-shift":
            r["shift_vs_60ch_C"] = round(float(r["bend_temp_C"]) - ref60[str(r["target_cone"])], 1)

    for hc in (1240, 1260, 1275, 1285, 1295, 1305):
        hk = hc + 273.15
        dur = (hk - amb_k) / (60.0 / 3600.0)
        t_ramp = np.linspace(0.0, dur, 400, dtype=np.float64)
        tk_ramp = np.linspace(amb_k, hk, 400, dtype=np.float64)
        c0 = cones_kinetic.continuous_cone_number(t_ramp, tk_ramp)
        for sm in (0, 15, 30, 60, 120, 240):
            if sm == 0:
                cv = c0
            else:
                tx = np.concatenate([t_ramp, np.array([dur + sm * 60.0])])
                tkx = np.concatenate([tk_ramp, np.array([hk])])
                cv = cones_kinetic.continuous_cone_number(tx, tkx)
            mat_rows.append(
                {
                    "study": "41B-soak-equivalence",
                    "target_cone": cones_kinetic.format_cone_label(cv),
                    "rate_C_h": 60,
                    "hold_C": hc,
                    "soak_min": sm,
                    "bend_temp_C": float(hc),
                    "shift_vs_60ch_C": 0.0,
                    "achieved_ssb_cone": round(cv, 2),
                    "cone_gain_from_soak": round(cv - c0, 2),
                }
            )
    _write_table(mat_rows, "wave41_cone_rate_and_soak_matrix")

    _plot_wave41(cat_rows, mat_rows)
    _write_design_rules()

    ok_a = sum(1 for r in cat_rows if r.get("status") == "ok")
    lines = [
        "## Wave 41 — Arrhenius Orton Witness-Cone Kinetics & Drop-Soak Heat-Work Map",
        "",
        f"- **Evaluated:** {ok_a}/{len(cat_rows)} catalog firing traces scored via `cones_kinetic`"
        f" + {len(mat_rows)} Orton rate-shift & drop-and-soak equivalence points.",
        "- **Outputs:** `wave41_catalog_cone_heatwork.csv/.json`,"
        " `wave41_cone_rate_and_soak_matrix.csv/.json`,"
        " `plots/wave41_orton_cone_kinetics_and_soak.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 41A — Catalog Witness-Cone Heat-Work Audit (vs `60 C/h` Reference)",
        "",
        "| Model | Reached | Climb (h) | Final (C/h) | Peak (C) | SSB Cone | vs 60C/h "
        "| Eq Soak (m) | +30m Soak |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in cat_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | err | - | - | - | - | - | - | - |")
            continue
        ts_h = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "never"
        lines.append(
            f"| `{r['model_id']}` | {r['reached']} | {ts_h} | {r['final_rate_K_per_h']:.0f} "
            f"| {r['peak_chamber_C']:.0f} | {r['ssb_cone_achieved']:.2f} "
            f"| {r['cone_shift_vs_60ch']:+.2f} | {r['soak_min_to_match_60ch']:.0f} "
            f"| {r['cone_after_30m_soak']:.2f} |"
        )
    lines.extend(
        [
            "",
            "### 41B — Peak Hold Temperature vs Isothermal Soak Equivalence (`60 C/h` Ramp)",
            "",
            "| Hold (C) | 0 min | 15 min | 30 min | 60 min | 120 min | 240 min |",
            "|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    soak_map = {
        (int(r["hold_C"]), int(r["soak_min"])): r
        for r in mat_rows
        if r["study"] == "41B-soak-equivalence"
    }
    for hc in (1240, 1260, 1275, 1285, 1295, 1305):
        cells = " | ".join(
            f"{soak_map[(hc, sm)]['achieved_ssb_cone']:.2f}" for sm in (0, 15, 30, 60, 120, 240)
        )
        lines.append(f"| {hc} | {cells} |")
    _append_summary("<!-- START:WAVE41 -->", "\n".join(lines))
    print(f"Wave 41 complete: {ok_a}/{len(cat_rows)} cat + {len(mat_rows)} mat -> {OUT_DIR}")
    return 0


def _wood_firebox_vol_m3(k_kind: str, geom: Any, chamber_vol_m3: float) -> float:
    if k_kind == "climbing":
        return float(geom.fb_inside_length * geom.width * geom.fb_crown * 0.78)
    if k_kind == "bizen":
        return float(
            0.5
            * (geom.dogi_front_width + geom.dogi_back_width)
            * (geom.y_dh0 - geom.y_front)
            * geom.dogi_front_crown
            * 0.78
        )
    fb_v = getattr(geom, "firebox_volume", None)
    if isinstance(fb_v, (int, float)) and float(fb_v) > 0.0:
        return float(fb_v)
    return 0.22 * chamber_vol_m3


def _plot_wave42(psr_rows: list[dict[str, Any]], wood_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.8, 6.7), constrained_layout=True)

    # Panel 42A: GRI-Mech 3.0 ReactorNet Unburned Volatile % & CO % heatmap
    sub_a = [r for r in psr_rows if r.get("study") == "42A-lam-tau-grid"]
    lams = sorted({float(r["lambda"]) for r in sub_a})
    taus = sorted({float(r["tau_fb_s"]) for r in sub_a})
    amap = {(round(float(r["lambda"]), 2), round(float(r["tau_fb_s"]), 2)): r for r in sub_a}
    grid = np.zeros((len(lams), len(taus)), dtype=float)
    for il, lv in enumerate(lams):
        for jt, tv in enumerate(taus):
            rec = amap.get((round(lv, 2), round(tv, 2)))
            grid[il, jt] = float(rec["f_unburned_pct"]) if rec else np.nan
    vmax_g = max(float(np.nanmax(grid)), 25.0)
    im = ax1.imshow(grid, cmap="YlOrRd", vmin=0.0, vmax=vmax_g, aspect="auto")
    ax1.set_xticks(range(len(taus)))
    ax1.set_xticklabels([f"{tv:.2f}s" for tv in taus], fontsize=8.0)
    ax1.set_yticks(range(len(lams)))
    ax1.set_yticklabels([f"lam={lv:.2f}" for lv in lams], fontsize=8.0)
    for il, lv in enumerate(lams):
        for jt, tv in enumerate(taus):
            rec = amap[(round(lv, 2), round(tv, 2))]
            unb = float(rec["f_unburned_pct"])
            txt_c = "#ffffff" if unb > 0.58 * vmax_g else "#0f172a"
            ax1.text(
                jt,
                il,
                f"FB={rec['f_fb_pct']:.0f}%\nCh={rec['f_ch_pct']:.0f}%\nCO={rec['x_co_exit_pct']:.1f}%",
                ha="center",
                va="center",
                fontsize=6.3,
                color=txt_c,
            )
    cbar = fig.colorbar(im, ax=ax1, shrink=0.9)
    cbar.set_label("Unburned Wood-Volatile Chemical Energy (%)", fontsize=8.0)
    ax1.set_xlabel("Firebox Residence Time tau_fb (s)")
    ax1.set_ylabel("Air-to-Fuel Stoichiometric Ratio lambda")
    ax1.set_title("42A: Cantera GRI-Mech 3.0 ReactorNet Burnout & Exit CO Map (1150 K)")

    # Panel 42B: Wood catalog kilns combustion split under body-reduction (lambda=0.85)
    red_b = sorted(
        [
            r
            for r in wood_rows
            if r.get("status") == "ok" and r["atmosphere"] == "body-reduction-0.85"
        ],
        key=lambda r: float(r["f_fb_pct"]),
    )
    ys = list(range(len(red_b)))
    fbs = [float(r["f_fb_pct"]) for r in red_b]
    chs = [float(r["f_ch_pct"]) for r in red_b]
    unbs = [float(r["f_unburned_pct"]) for r in red_b]
    left_u = [f + c for f, c in zip(fbs, chs, strict=True)]
    ax2.barh(ys, fbs, color="#ea580c", height=0.62, alpha=0.92, label="Firebox Burnout (%)")
    ax2.barh(
        ys,
        chs,
        left=fbs,
        color="#f59e0b",
        height=0.62,
        alpha=0.9,
        label="Chamber Flame-Stretch (%)",
    )
    ax2.barh(
        ys,
        unbs,
        left=left_u,
        color="#334155",
        height=0.62,
        alpha=0.9,
        label="Unburned Exit CO/H2 (%)",
    )
    for idx, r in enumerate(red_b):
        ax2.text(
            101.5,
            idx,
            f"tau_fb={r['tau_fb_s']:.2f}s | Ch={r['f_ch_pct']:.0f}% | CO={r['x_co_exit_pct']:.1f}%",
            va="center",
            fontsize=6.6,
            color="#0f172a",
        )
    ax2.set_yticks(ys)
    ax2.set_yticklabels([str(r["model_id"]) for r in red_b], fontsize=7.8)
    ax2.set_xlim(0.0, 148.0)
    ax2.set_ylim(-1.15, len(red_b) - 0.3)
    ax2.set_xlabel("Volatile Fuel Chemical Energy Partition (%)")
    ax2.set_title("42B: Wood Kiln Flame-Stretch & CO at Reduction (lambda=0.85, 1200 K)")
    ax2.legend(fontsize=6.9, loc="lower center", ncol=3)
    ax2.grid(axis="x", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave42_psr_burnout_and_flame_stretch.png", dpi=160)
    plt.close(fig)


def run_wave42() -> int:
    import cantera as ct  # pyright: ignore[reportMissingTypeStubs]

    gas_sol = ct.Solution("gri30.yaml")
    psr_rows: list[dict[str, Any]] = []
    for lv in (0.75, 0.85, 0.90, 1.00, 1.15, 1.40, 2.00):
        for tv in (0.05, 0.12, 0.25, 0.50, 1.00, 1.50):
            pt = cantera_psr.run_psr_chain_point(
                gas_sol, t_mix_k=1150.0, lam=lv, tau_fb_s=tv, tau_ch_s=0.60
            )
            psr_rows.append(
                {
                    "study": "42A-lam-tau-grid",
                    "t_mix_C": round(1150.0 - 273.15, 0),
                    "lambda": lv,
                    "tau_fb_s": tv,
                    "tau_ch_s": 0.60,
                    "f_fb_pct": round(100.0 * pt.f_fb, 2),
                    "f_ch_pct": round(100.0 * pt.f_ch, 2),
                    "f_tot_pct": round(100.0 * (pt.f_fb + pt.f_ch), 2),
                    "f_unburned_pct": round(100.0 * pt.f_unburned, 2),
                    "t_psr_out_C": round(pt.t_psr_out_k - 273.15, 1),
                    "x_co_exit_pct": round(100.0 * pt.x_co_exit, 3),
                    "co_ppm_exit": round(1e6 * pt.x_co_exit, 0),
                    "x_h2_exit_pct": round(100.0 * pt.x_h2_exit, 3),
                    "x_o2_exit_pct": round(100.0 * pt.x_o2_exit, 3),
                }
            )
    for tm in (880.0, 950.0, 1050.0, 1150.0, 1250.0, 1350.0):
        for lv in (0.90, 1.15):
            pt = cantera_psr.run_psr_chain_point(
                gas_sol, t_mix_k=tm, lam=lv, tau_fb_s=0.25, tau_ch_s=0.60
            )
            psr_rows.append(
                {
                    "study": "42A-ignition-temp",
                    "t_mix_C": round(tm - 273.15, 0),
                    "lambda": lv,
                    "tau_fb_s": 0.25,
                    "tau_ch_s": 0.60,
                    "f_fb_pct": round(100.0 * pt.f_fb, 2),
                    "f_ch_pct": round(100.0 * pt.f_ch, 2),
                    "f_tot_pct": round(100.0 * (pt.f_fb + pt.f_ch), 2),
                    "f_unburned_pct": round(100.0 * pt.f_unburned, 2),
                    "t_psr_out_C": round(pt.t_psr_out_k - 273.15, 1),
                    "x_co_exit_pct": round(100.0 * pt.x_co_exit, 3),
                    "co_ppm_exit": round(1e6 * pt.x_co_exit, 0),
                    "x_h2_exit_pct": round(100.0 * pt.x_h2_exit, 3),
                    "x_o2_exit_pct": round(100.0 * pt.x_o2_exit, 3),
                }
            )
    _write_table(psr_rows, "wave42_cantera_psr_burnout")

    wood_mids = (
        "fast-fire-anderson",
        "olsen-fast-fire",
        "groundhog-basic",
        "meaders-cheever",
        "meaders-groundhog",
        "bidai",
        "kawaii",
        "fujiwara-bizen",
    )
    wood_rows: list[dict[str, Any]] = []
    for mid in wood_mids:
        kiln: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        k_kind = str(kiln.kind)
        kind = build.kind_of(kiln)
        geom = kind.geometry(kiln)
        vol_m3 = _chamber_volume_m3(k_kind, geom)
        v_fb_m3 = _wood_firebox_vol_m3(k_kind, geom, vol_m3)
        rat_k = float(kiln.rating.temperature.kelvin())
        amb_k = float(kiln.site.ambient.kelvin())
        gp = GAS_PATH_FN[k_kind](kiln, rat_k)
        m_gas = float(gp.air + gp.fuel)
        rho_hot = float(_products_for_kiln(kiln, float(gp.air_ratio), amb_k).props(rat_k)[0])
        q_hot = m_gas / max(rho_hot, 1e-4)
        tau_fb = max(0.02, v_fb_m3 / max(q_hot, 1e-6))
        tau_ch = max(0.05, vol_m3 / max(q_hot, 1e-6))
        for atm_lbl, lam_v in (("oxidizing-1.20", 1.20), ("body-reduction-0.85", 0.85)):
            pt = cantera_psr.run_psr_chain_point(
                gas_sol, t_mix_k=1200.0, lam=lam_v, tau_fb_s=tau_fb, tau_ch_s=tau_ch
            )
            wood_rows.append(
                {
                    "study": "42B-wood-flame-stretch",
                    "model_id": mid,
                    "kind": k_kind,
                    "atmosphere": atm_lbl,
                    "lambda": lam_v,
                    "status": "ok",
                    "chamber_vol_m3": round(vol_m3, 3),
                    "firebox_vol_m3": round(v_fb_m3, 3),
                    "hot_flow_m3_s": round(q_hot, 3),
                    "tau_fb_s": round(tau_fb, 3),
                    "tau_ch_s": round(tau_ch, 3),
                    "f_fb_pct": round(100.0 * pt.f_fb, 2),
                    "f_ch_pct": round(100.0 * pt.f_ch, 2),
                    "f_unburned_pct": round(100.0 * pt.f_unburned, 2),
                    "x_co_exit_pct": round(100.0 * pt.x_co_exit, 3),
                    "co_ppm_exit": round(1e6 * pt.x_co_exit, 0),
                    "t_psr_out_C": round(pt.t_psr_out_k - 273.15, 1),
                }
            )
    _write_table(wood_rows, "wave42_wood_kiln_flame_stretch")

    _plot_wave42(psr_rows, wood_rows)
    _write_design_rules()

    lines = [
        "## Wave 42 — Cantera GRI-Mech 3.0 Wood-Volatile PSR Burnout & Flame-Stretch",
        "",
        f"- **Evaluated:** {len(psr_rows)} `ReactorNet` finite-rate GRI-Mech 3.0 burnout"
        f" integrations + {len(wood_rows)} wood catalog kiln firebox/chamber flame-stretch"
        " evaluations.",
        "- **Outputs:** `wave42_cantera_psr_burnout.csv/.json`,"
        " `wave42_wood_kiln_flame_stretch.csv/.json`,"
        " `plots/wave42_psr_burnout_and_flame_stretch.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 42B — Catalog Wood Kiln Firebox Residence Time (`tau_fb`), Flame Stretch & CO",
        "",
        "| Model | Kind | Atmosphere | tau_fb (s) | tau_ch (s) | Firebox (%) | Chamber (%) "
        "| Unburned (%) | Exit CO |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in wood_rows:
        co_s = (
            f"{r['x_co_exit_pct']:.2f}%"
            if float(r["x_co_exit_pct"]) >= 0.1
            else f"{r['co_ppm_exit']:,.0f} ppm"
        )
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} | `{r['atmosphere']}` | {r['tau_fb_s']:.3f} "
            f"| {r['tau_ch_s']:.3f} | {r['f_fb_pct']:.1f}% | {r['f_ch_pct']:.1f}% "
            f"| {r['f_unburned_pct']:.1f}% | {co_s} |"
        )
    _append_summary("<!-- START:WAVE42 -->", "\n".join(lines))
    print(f"Wave 42 complete: {len(psr_rows)} psr + {len(wood_rows)} wood -> {OUT_DIR}")
    return 0


_WAVE43_SPECS: tuple[str, ...] = (
    "fast-fire",
    "fast-fire-anderson",
    "groundhog-basic",
    "pnw-hybrid-crossdraft",
    "olsen-kit-24",
    "olsen-kit-50",
    "olsen-kit-100",
    "olsen-crossdraft-36",
    "olsen-oil-drip",
    "example-catenary-gas-kiln",
    "example-gas-crossdraft",
    "example-electric-front-loader",
    "example-round-electric",
    "example-dome-castable-kiln",
    "singh-coal",
    "kaneko-car",
    "kahler-salt",
    "bidai",
)


_WAVE43_SCHEDULE_S: tuple[float, ...] = (0.0, 3600.0, 18000.0, 30600.0, 37800.0, 45000.0)


_WAVE43_SCHEDULE_K: tuple[float, ...] = (293.15, 473.15, 873.15, 1323.15, 1533.15, 1533.15)


def _wave43_spec_job(
    spec_id: str,
    spec_override: Any | None = None,
    mass_flow_kg_s: float = 0.08,
    include_field: bool = False,
) -> tuple[dict[str, Any], fem25d.SpatialConeField]:
    spec = (
        spec_override
        if spec_override is not None
        else load_spec(DEFAULT_DESIGN2_DIR / f"{spec_id}.yaml")
    )
    fld = fem25d.spatial_cones_from_firing(
        spec,
        _WAVE43_SCHEDULE_S,
        _WAVE43_SCHEDULE_K,
        mass_flow_kg_s=mass_flow_kg_s,
    )
    arr_k = np.asarray(fld.temp_field_k, dtype=np.float64)
    row: dict[str, Any] = {
        "status": "ok",
        "model_id": spec_id,
        "draft_regime": fld.draft_regime,
        "mass_flow_kg_s": mass_flow_kg_s,
        "elements": fld.elements,
        "dofs": fld.dofs,
        "cone_min": fld.cone_min,
        "cone_max": fld.cone_max,
        "delta_cone": fld.delta_cone,
        "hot_spot": fld.hot_spot,
        "cold_spot": fld.cold_spot,
        "t_min_C": round(float(np.min(arr_k) - 273.15), 2),
        "t_max_C": round(float(np.max(arr_k) - 273.15), 2),
        "dT_chamber_C": round(float(np.max(arr_k) - np.min(arr_k)), 2),
        "probes_json": json.dumps(fld.probes),
    }
    if include_field:
        row["grid_x"] = list(fld.grid_x)
        row["grid_z"] = list(fld.grid_z)
        row["temp_field_C"] = (arr_k - 273.15).tolist()
    return row, fld


def _plot_wave43(
    cat_rows: list[dict[str, Any]],
    bag_rows: list[dict[str, Any]],
    hero_fld: fem25d.SpatialConeField,
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17.2, 6.2), constrained_layout=True)

    # 43A: 18-kiln spatial cone spread
    sr = sorted(cat_rows, key=lambda r: float(r["delta_cone"]))
    palette = {
        "electric": "#3b82f6",
        "downdraft": "#0d9488",
        "updraft": "#d97706",
        "crossdraft": "#e11d48",
    }
    ys = np.arange(len(sr))
    dcs = [float(r["delta_cone"]) for r in sr]
    cols = [palette.get(str(r["draft_regime"]), "#64748b") for r in sr]
    ax1.barh(ys, dcs, color=cols, alpha=0.88, edgecolor="#1e293b", linewidth=0.5)
    max_dc = max(dcs) if dcs else 1.0
    for y, r in zip(ys, sr, strict=True):
        dc = float(r["delta_cone"])
        ax1.text(
            dc + 0.015 * max_dc,
            y,
            f"{dc:.2f} ({r['cone_min']:.1f}..{r['cone_max']:.1f})",
            va="center",
            fontsize=7.2,
            color="#111827",
        )
    ax1.set_yticks(ys)
    ax1.set_yticklabels([str(r["model_id"]) for r in sr], fontsize=7.6)
    ax1.set_xlim(0.0, max_dc * 1.42)
    ax1.set_xlabel("Spatial Cone Spread Delta (Orton cones)")
    ax1.set_title("43A: 2.5D Oseen-FEM Cone Uniformity\n(18 Design2 Specs, 12.5 h Cone 10)")
    ax1.grid(axis="x", alpha=0.28)
    ax1.legend(
        handles=[Line2D([0], [0], color=c, lw=6, label=lbl) for lbl, c in palette.items()],
        fontsize=7.5,
        loc="lower right",
        framealpha=0.92,
    )

    # 43B: Bag-wall height & mass-flow sensitivity on fast-fire
    flow_colors = {0.03: "#dc2626", 0.08: "#2563eb", 0.20: "#059669"}
    for mf, col in flow_colors.items():
        sub = sorted(
            [r for r in bag_rows if abs(float(r["mass_flow_kg_s"]) - mf) < 1e-6],
            key=lambda r: float(r["bag_frac"]),
        )
        xs = [100.0 * float(r["bag_frac"]) for r in sub]
        yv = [float(r["delta_cone"]) for r in sub]
        ax2.plot(xs, yv, marker="o", linewidth=2.0, color=col, label=f"m_dot = {mf:.2f} kg/s")
    max_yb = max(float(r["delta_cone"]) for r in bag_rows)
    min_yb = min(float(r["delta_cone"]) for r in bag_rows)
    ax2.set_ylim(max(0.0, min_yb * 0.85), max_yb * 1.12)
    ax2.set_xlabel("Bag Wall Height (% of Total Chamber Height)")
    ax2.set_ylabel("Spatial Cone Spread Delta (Orton cones)")
    ax2.set_title("43B: Bag-Wall Height & Gas Draft Rate\n(pnw-hybrid-crossdraft Oseen FEM)")
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=8.0, loc="upper right", framealpha=0.92)

    # 43C: Real Q2-Q1 contour field + 9 witness-cone probe locations
    gx = np.asarray(hero_fld.grid_x, dtype=np.float64)
    gz = np.asarray(hero_fld.grid_z, dtype=np.float64)
    tc = np.asarray(hero_fld.temp_field_k, dtype=np.float64) - 273.15
    cf = ax3.contourf(gx, gz, tc, levels=18, cmap="inferno")
    cb = fig.colorbar(cf, ax=ax3, shrink=0.92, pad=0.02)
    cb.set_label("Peak Gas Temperature (C)", fontsize=8.5)
    length_m = float(gx[-1])
    height_m = float(gz[-1])
    x_pos = {
        "front": 0.18 * length_m,
        "mid": 0.50 * length_m,
        "center": 0.50 * length_m,
        "back": 0.82 * length_m,
    }
    z_pos = {"bot": 0.18 * height_m, "mid": 0.50 * height_m, "top": 0.78 * height_m}
    for pname, cval in hero_fld.probes.items():
        zk, xk = pname.split("_", 1)
        px, pz = x_pos[xk], z_pos[zk]
        ax3.scatter([px], [pz], s=26, color="white", edgecolor="black", zorder=5)
        ax3.text(
            px,
            pz + 0.045 * height_m,
            f"c{cval:.2f}",
            ha="center",
            va="bottom",
            fontsize=7.3,
            fontweight="bold",
            color="white",
            bbox={"boxstyle": "round,pad=0.14", "fc": "#111827", "ec": "none", "alpha": 0.72},
            zorder=6,
        )
    ax3.set_xlim(0.0, length_m)
    ax3.set_ylim(0.0, height_m * 1.06)
    ax3.set_xlabel("Chamber Axial Position x (m)")
    ax3.set_ylabel("Chamber Elevation z (m)")
    ax3.set_title(
        f"43C: fast-fire Q2-Q1 Field & Witness Cones\n"
        f"({hero_fld.elements} elem, delta={hero_fld.delta_cone:.2f}, hot={hero_fld.hot_spot})"
    )

    fig.savefig(PLOTS_DIR / "wave43_fem25d_spatial_cones_and_contours.png", dpi=160)
    plt.close(fig)


def run_wave43() -> int:
    cat_rows: list[dict[str, Any]] = []
    hero_fld: fem25d.SpatialConeField | None = None
    for mid in _WAVE43_SPECS:
        row, fld = _wave43_spec_job(mid, mass_flow_kg_s=0.08)
        cat_rows.append(row)
        if mid == "fast-fire":
            hero_fld = fld

    base_cd = load_spec(DEFAULT_DESIGN2_DIR / "pnw-hybrid-crossdraft.yaml")
    prev = geometry_preview_from_spec(base_cd)
    ch0 = prev.chambers[0]
    wall_h = (
        (ch0.z_top - ch0.z_floor) if (ch0.z_top is not None and ch0.z_top > ch0.z_floor) else 0.75
    )
    rise = max(
        (rf.rise_m for rf in prev.roofs if rf.rise_m is not None and rf.rise_m > 0.0), default=0.0
    )
    total_h = max(wall_h + rise, 0.45)

    bag_rows: list[dict[str, Any]] = []
    for bag_frac in (0.0, 0.20, 0.40, 0.60, 0.75, 0.85):
        if bag_frac == 0.0:
            spec_mod = replace(base_cd, bag_walls=())
        else:
            bh = bag_frac * total_h
            spec_mod = replace(
                base_cd,
                bag_walls=(
                    BagWallSpec(
                        name="study_bag_wall",
                        in_part=ch0.name,
                        thickness=Band(0.114, 0.114, 0.114),
                        height=Band(bh, bh, bh),
                        z_foot=Band(ch0.z_floor, ch0.z_floor, ch0.z_floor),
                        z_top=Band(ch0.z_floor + bh, ch0.z_floor + bh, ch0.z_floor + bh),
                    ),
                ),
            )
        for mf in (0.03, 0.08, 0.20):
            r_bag, _ = _wave43_spec_job(
                "pnw-hybrid-crossdraft", spec_override=spec_mod, mass_flow_kg_s=mf
            )
            r_bag["bag_frac"] = bag_frac
            r_bag["bag_height_m"] = round(bag_frac * total_h, 3)
            bag_rows.append(r_bag)

    _write_table(cat_rows, "wave43_fem25d_catalog_uniformity")
    _write_table(bag_rows, "wave43_bagwall_and_regime_fem")
    assert hero_fld is not None
    _plot_wave43(cat_rows, bag_rows, hero_fld)
    _write_design_rules()

    lines = [
        "## Wave 43 — 2.5D Oseen-FEM Velocity & Spatial Witness-Cone Map (`scikit-fem` Q2-Q1)",
        "",
        "### 43A — Catalog Chamber Uniformity on Identical 12.5 h Cone 10 Schedule"
        " (`m_dot=0.08 kg/s`)",
        "",
        "| Model | Regime | Elements | DOFs | Cone Min | Cone Max | Delta Cone | Delta T (C)"
        " | Hot Spot | Cold Spot |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in sorted(cat_rows, key=lambda x: float(x["delta_cone"])):
        lines.append(
            f"| `{r['model_id']}` | `{r['draft_regime']}` | {r['elements']} | {r['dofs']} "
            f"| {r['cone_min']:.2f} | {r['cone_max']:.2f} | {r['delta_cone']:.2f} "
            f"| {r['dT_chamber_C']:.1f} | `{r['hot_spot']}` | `{r['cold_spot']}` |"
        )
    lines += [
        "",
        "### 43B — Bag-Wall Height & Mass-Flow Uniformity Sweep"
        " (`pnw-hybrid-crossdraft`, `0.03..0.20 kg/s`)",
        "",
        "| Bag Fraction | Bag Height (m) | Mass Flow (kg/s) | Cone Min | Cone Max"
        " | Delta Cone | Delta T (C) |",
        "|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in bag_rows:
        lines.append(
            f"| {100.0 * float(r['bag_frac']):.0f}% | {r['bag_height_m']:.3f}"
            f" | {r['mass_flow_kg_s']:.2f}"
            f" | {r['cone_min']:.2f} | {r['cone_max']:.2f}"
            f" | {r['delta_cone']:.2f} | {r['dT_chamber_C']:.1f} |"
        )
    _append_summary("<!-- START:WAVE43 -->", "\n".join(lines))
    print(f"Wave 43 complete: {len(cat_rows)} specs + {len(bag_rows)} bag/flow -> {OUT_DIR}")
    return 0


def _nonassoc_wall_case(
    case_name: str,
    mu: float,
    *,
    gamma: float,
    height_m: float = 1.2,
    at_m: float = 0.9,
    surcharge_n_m: float = 6000.0,
) -> statics_rigid.Problem:
    bw = 9.0 * IN_TO_M
    bodies: list[statics_rigid.Body] = [
        statics_rigid.Body("ground", 0.0, (0.0, -0.1), True, "ground"),
        statics_rigid.Body(
            "wall",
            gamma * bw * height_m,
            (bw / 2.0, height_m / 2.0),
            loads=((bw / 2.0, at_m, 0.0, -surcharge_n_m),),
        ),
    ]
    joints: list[statics_rigid.Joint] = [
        statics_rigid.Joint(0, 1, ((0.0, 0.0), (bw, 0.0)), ((0.0, 1.0), (0.0, 1.0)), 1.0),
    ]
    if case_name == "lone-wall-9in":
        sec = statics_rigid.Section(tuple(bodies), tuple(joints), 1.0)
        return statics_rigid.Problem(sec, (mu,), live=((1, 0.0, at_m, 1.0, 0.0),))

    bb = 13.5 * IN_TO_M if case_name == "dry-buttress-13.5in" else bw
    bodies.append(
        statics_rigid.Body(
            "buttress",
            gamma * bb * height_m,
            (bw + bb / 2.0, height_m / 2.0),
        )
    )
    joints.extend(
        [
            statics_rigid.Joint(0, 2, ((bw, 0.0), (bw + bb, 0.0)), ((0.0, 1.0), (0.0, 1.0)), 1.0),
            statics_rigid.Joint(1, 2, ((bw, 0.0), (bw, height_m)), ((1.0, 0.0), (1.0, 0.0)), 1.0),
        ]
    )
    sec = statics_rigid.Section(tuple(bodies), tuple(joints), 1.0)
    mus = (math.inf, math.inf, mu) if case_name == "keyed-bed-buttress-9in" else (mu, mu, mu)
    return statics_rigid.Problem(sec, mus, live=((1, 0.0, at_m, 1.0, 0.0),))


def _plot_wave44(dome_rows: list[dict[str, Any]], na_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 44A-left: 84-in dome rise/span vs springing thrust
    rise_rows = [r for r in dome_rows if r.get("study") == "44A-dome-rise"]
    cfg_colors = {
        "4.5in-ifb-jm26": "#0284c7",
        "4.5in-dense-jet-dp": "#d97706",
        "9.0in-dense-jet-dp": "#059669",
    }
    for cfg, col in cfg_colors.items():
        sub = sorted(
            [r for r in rise_rows if r["config"] == cfg],
            key=lambda r: float(r["rise_span_ratio"]),
        )
        xs = [float(r["rise_span_ratio"]) for r in sub if r["feasible"]]
        ys = [float(r["thrust_kN_per_m"]) for r in sub if r["feasible"]]
        ax1.plot(xs, ys, marker="o", linewidth=2.0, color=col, label=cfg)
        for r in sub:
            if not r["feasible"]:
                ax1.scatter(
                    [float(r["rise_span_ratio"])],
                    [0.0],
                    marker="x",
                    s=55,
                    color=col,
                    zorder=5,
                )
    max_t = max((float(r["thrust_kN_per_m"]) for r in rise_rows if r["feasible"]), default=1.0)
    ax1.set_ylim(-0.04 * max_t, max_t * 1.24)
    ax1.set_xlabel("Dome Rise-to-Span Ratio (84 in Span)")
    ax1.set_ylabel("Minimum Springing Push (kN/m Circumference)")
    ax1.set_title("44A: 84-in Dome Thrust vs Rise\n(mu=0.60; x = Infeasible Without Bands)")
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=8.0, loc="upper right", framealpha=0.92)

    # 44A-right: Dome-on-wall band tension across wall & regime
    wall_rows = [r for r in dome_rows if r.get("study") == "44A-dome-on-wall"]
    labels = [
        "4.5in\nunband",
        "4.5in\nspring60",
        "4.5in\nmid30",
        "9.0in\nunband",
        "9.0in\nspring60",
        "9.0in\nmid30",
    ]
    keys = [
        ("4.5in-dense-wall", "unbanded"),
        ("4.5in-dense-wall", "band-springline-60in"),
        ("4.5in-dense-wall", "band-midwall-30in"),
        ("9.0in-dense-wall", "unbanded"),
        ("9.0in-dense-wall", "band-springline-60in"),
        ("9.0in-dense-wall", "band-midwall-30in"),
    ]
    x_idx = np.arange(len(keys))
    w_bar = 0.36
    vals_cold = []
    vals_hot = []
    for wl, bm in keys:
        rc = next(
            r
            for r in wall_rows
            if r["wall_label"] == wl and r["band_mode"] == bm and r["regime"] == "cold-unlimited"
        )
        rh = next(
            r
            for r in wall_rows
            if r["wall_label"] == wl and r["band_mode"] == bm and r["regime"] == "hot-c16-standin"
        )
        vals_cold.append(float(rc["band_tension_kN_per_rad"]) if rc["feasible"] else 0.0)
        vals_hot.append(float(rh["band_tension_kN_per_rad"]) if rh["feasible"] else 0.0)
    max_b = max(max(vals_cold), max(vals_hot), 0.1)
    ax2.bar(
        x_idx - w_bar / 2,
        vals_cold,
        width=w_bar,
        color="#2563eb",
        alpha=0.88,
        label="Cold (mu=0.60, unlimited)",
    )
    ax2.bar(
        x_idx + w_bar / 2,
        vals_hot,
        width=w_bar,
        color="#dc2626",
        alpha=0.85,
        label="Hot (mu=0.50, C16 25 psi)",
    )
    for i, (vc, vh) in enumerate(zip(vals_cold, vals_hot, strict=True)):
        for off, v, wl_bm in ((-w_bar / 2, vc, keys[i]), (w_bar / 2, vh, keys[i])):
            reg = "cold-unlimited" if off < 0 else "hot-c16-standin"
            r_cur = next(
                r
                for r in wall_rows
                if r["wall_label"] == wl_bm[0] and r["band_mode"] == wl_bm[1] and r["regime"] == reg
            )
            txt = f"{v:.2f}" if r_cur["feasible"] else "INF"
            ax2.text(
                i + off,
                v + 0.03 * max_b,
                txt,
                ha="center",
                va="bottom",
                fontsize=7.2,
                color="#991b1b" if not r_cur["feasible"] else "#111827",
                fontweight="bold" if not r_cur["feasible"] else "normal",
            )
    ax2.set_xticks(x_idx)
    ax2.set_xticklabels(labels, fontsize=7.8)
    ax2.set_ylim(0.0, max_b * 1.28)
    ax2.set_ylabel("Minimum Band Pull (kN/rad) | INF = Infeasible")
    ax2.set_title("44A: Dome-on-60in-Wall Steel Banding\n(9in Dome, 84in Span, 24in Rise)")
    ax2.grid(axis="y", alpha=0.28)
    ax2.legend(fontsize=7.8, loc="upper left", framealpha=0.92)

    # 44B: Non-associative MILP vs Associative LP
    case_cols = {
        "lone-wall-9in": "#64748b",
        "dry-buttress-9in": "#dc2626",
        "keyed-bed-buttress-9in": "#2563eb",
        "dry-buttress-13.5in": "#059669",
    }
    for cname, col in case_cols.items():
        sub = sorted([r for r in na_rows if r["case"] == cname], key=lambda r: float(r["mu"]))
        mus = [float(r["mu"]) for r in sub]
        lp_v = [float(r["lp_upper_kN_m"]) for r in sub]
        na_v = [float(r["milp_least_kN_m"]) for r in sub]
        ax3.plot(mus, na_v, marker="o", linewidth=2.1, color=col, label=f"{cname} (MILP)")
        ax3.plot(mus, lp_v, linestyle="--", linewidth=1.4, color=col, alpha=0.72)
    max_h = max(float(r["lp_upper_kN_m"]) for r in na_rows)
    ax3.set_ylim(0.0, max_h * 1.22)
    ax3.set_xlabel("Masonry Friction Coefficient mu")
    ax3.set_ylabel("Lateral Collapse Thrust H (kN/m)")
    ax3.set_title(
        "44B: Non-Associative Sliding Collapse\n(Solid = HiGHS MILP, Dashed = Associative LP)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.6, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave44_dome_statics_and_nonassoc_milp.png", dpi=160)
    plt.close(fig)


def run_wave44() -> int:
    span_m = 84.0 * IN_TO_M
    dome_rows: list[dict[str, Any]] = []
    dome_cfgs = (
        ("4.5in-ifb-jm26", 4.5 * IN_TO_M, "ifb-jm26"),
        ("4.5in-dense-jet-dp", 4.5 * IN_TO_M, "firebrick-high-duty-jet-dp"),
        ("9.0in-dense-jet-dp", 9.0 * IN_TO_M, "firebrick-high-duty-jet-dp"),
    )
    for ratio in (0.12, 0.18, 0.24, 0.286, 0.35, 0.45):
        rise_m = ratio * span_m
        for cfg_name, thick_m, mat_id in dome_cfgs:
            rho = statics_sources.density(mat_id)
            shell = statics_dome.DomeShell.from_span_rise(span_m, rise_m, thick_m, rho, rings=30)
            mu = 0.60
            thrust_n_rad = statics_dome.springing_thrust(shell, mu, sense=1, hoops=True)
            feasible = math.isfinite(thrust_n_rad)
            r_spring = shell.radius * math.sin(shell.springing)
            t_min = statics_dome.least_thickness(
                shell.radius + thick_m / 2.0, shell.springing, rho, mu, hoops=True, rings=30
            )
            dome_rows.append(
                {
                    "study": "44A-dome-rise",
                    "config": cfg_name,
                    "material": mat_id,
                    "rise_span_ratio": round(ratio, 3),
                    "rise_in": round(rise_m / IN_TO_M, 2),
                    "thickness_in": round(thick_m / IN_TO_M, 2),
                    "density_kg_m3": round(rho, 1),
                    "shell_weight_kN_per_rad": round(shell.weight / 1000.0, 3),
                    "feasible": feasible,
                    "thrust_kN_per_rad": round(thrust_n_rad / 1000.0, 4) if feasible else None,
                    "thrust_kN_per_m": round(thrust_n_rad / max(r_spring, 1e-6) / 1000.0, 4)
                    if feasible
                    else None,
                    "hoop_tension_kN": round(thrust_n_rad / 1000.0, 3) if feasible else None,
                    "least_thickness_mm": round(t_min * 1000.0, 2)
                    if math.isfinite(t_min)
                    else None,
                }
            )

    rho_dense = statics_sources.density("firebrick-high-duty-jet-dp")
    shell_wall = statics_dome.DomeShell.from_span_rise(
        span_m, 24.0 * IN_TO_M, 9.0 * IN_TO_M, rho_dense, rings=30
    )
    crush_hot = statics_dome.stand_ins("firebrick-high-duty-jet-dp", "firebrick-high-duty-jet-dp")
    for wall_label, wall_in in (("4.5in-dense-wall", 4.5), ("9.0in-dense-wall", 9.0)):
        wall_tuple = (wall_in * IN_TO_M, 60.0 * IN_TO_M, rho_dense, 24)
        for band_mode, band_z in (
            ("unbanded", None),
            ("band-springline-60in", 60.0 * IN_TO_M),
            ("band-midwall-30in", 30.0 * IN_TO_M),
        ):
            for reg_label, mu, crush in (
                ("cold-unlimited", 0.60, None),
                ("hot-c16-standin", statics_sources.MU_HOT.value, crush_hot),
            ):
                sec = statics_dome.section(shell_wall, hoops=True, wall=wall_tuple, band=band_z)
                prob = statics_dome.problem(sec, mu, crush=crush)
                if band_z is not None:
                    sol = statics_rigid.solve(
                        prob,
                        statics_rigid.force_on(
                            statics_rigid.assemble(prob), sec, statics_dome.BAND, 0
                        ),
                        1,
                    )
                    feas = sol.status is statics_rigid.Status.OPTIMAL
                    pull_kn_rad = sol.value / 1000.0 if feas else None
                else:
                    sol = statics_rigid.solve(prob)
                    feas = sol.status is statics_rigid.Status.OPTIMAL
                    pull_kn_rad = 0.0 if feas else None
                dome_rows.append(
                    {
                        "study": "44A-dome-on-wall",
                        "wall_label": wall_label,
                        "band_mode": band_mode,
                        "regime": reg_label,
                        "mu": mu,
                        "feasible": feas,
                        "band_tension_kN_per_rad": round(pull_kn_rad, 4)
                        if pull_kn_rad is not None
                        else None,
                        "hoop_tension_kN": round(pull_kn_rad, 3)
                        if pull_kn_rad is not None
                        else None,
                    }
                )

    gamma_dense = rho_dense * STATICS_G
    na_rows: list[dict[str, Any]] = []
    for cname in (
        "lone-wall-9in",
        "dry-buttress-9in",
        "keyed-bed-buttress-9in",
        "dry-buttress-13.5in",
    ):
        for mu in (0.30, 0.40, 0.50, 0.60, 0.70, 0.80):
            prob = _nonassoc_wall_case(cname, mu, gamma=gamma_dense)
            col = statics_nonassoc.collapse(prob)
            lp_kn = col.lp / 1000.0
            na_kn = col.least / 1000.0
            drop_pct = 100.0 * (1.0 - na_kn / lp_kn) if lp_kn > 1e-9 else 0.0
            na_rows.append(
                {
                    "case": cname,
                    "mu": mu,
                    "proven": col.proven,
                    "lp_upper_kN_m": round(lp_kn, 4),
                    "milp_least_kN_m": round(na_kn, 4),
                    "nonassoc_drop_pct": round(drop_pct, 2),
                    "binaries": col.binaries,
                    "modes": ",".join(m.value for m in col.modes),
                }
            )

    _write_table(dome_rows, "wave44_dome_statics")
    _write_table(na_rows, "wave44_nonassoc_sliding_collapse")
    _plot_wave44(dome_rows, na_rows)
    _write_design_rules()

    lines = [
        "## Wave 44 — Spherical Dome Thrust, Steel Banding &"
        " Non-Associative Sliding Collapse (HiGHS MILP)",
        "",
        "### 44A — Dome-on-Wall Steel Banding"
        " (`84 in` Span, `24 in` Rise, `9 in` Dense Crown on `60 in` Wall)",
        "",
        "| Wall | Banding | Regime | mu | Feasible"
        " | Band Tension (kN/rad) | Steel Hoop Force (kN) |",
        "|---|---|---|---:|:---:|---:|---:|",
    ]
    for r in [x for x in dome_rows if x.get("study") == "44A-dome-on-wall"]:
        bt = (
            f"{r['band_tension_kN_per_rad']:.3f}"
            if r["band_tension_kN_per_rad"] is not None
            else "INFEASIBLE"
        )
        hf = f"{r['hoop_tension_kN']:.2f}" if r["hoop_tension_kN"] is not None else "-"
        lines.append(
            f"| `{r['wall_label']}` | `{r['band_mode']}` | `{r['regime']}` | {r['mu']:.2f} "
            f"| {'Yes' if r['feasible'] else 'No'} | {bt} | {hf} |"
        )
    lines += [
        "",
        "### 44B — Non-Associative Buttress Collapse vs Associative LP"
        " (`9 in` Dense Brick Wall, `h=1.2 m`)",
        "",
        "| Wall Case | mu | Proven | Associative LP (kN/m)"
        " | Non-Assoc MILP (kN/m) | Drop (%) | Failure Modes |",
        "|---|---:|:---:|---:|---:|---:|---|",
    ]
    for r in na_rows:
        lines.append(
            f"| `{r['case']}` | {r['mu']:.2f} | {'Yes' if r['proven'] else 'No'} "
            f"| {r['lp_upper_kN_m']:.3f} | {r['milp_least_kN_m']:.3f}"
            f" | {r['nonassoc_drop_pct']:.1f}% | `{r['modes']}` |"
        )
    _append_summary("<!-- START:WAVE44 -->", "\n".join(lines))
    print(f"Wave 44 complete: {len(dome_rows)} dome + {len(na_rows)} nonassoc -> {OUT_DIR}")
    return 0


_WAVE45_SPECS: tuple[str, ...] = (
    "breda-bottle",
    "singh-coal",
    "kenzan-muffle",
    "olsen-kit-24",
    "olsen-kit-50",
    "olsen-kit-100",
    "example-catenary-gas-kiln",
    "example-electric-front-loader",
    "example-round-electric",
    "pnw-hybrid-crossdraft",
    "fast-fire",
    "olsen-crossdraft-36",
    "singh-lowfire",
    "kahler-salt",
    "kaneko-car",
)


def _plot_wave45(cat_rows: list[dict[str, Any]], shad_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 45A: Valid Design2 Cavity Mean-Beam Length L0
    ok_a = sorted([r for r in cat_rows if r.get("status") == "ok"], key=lambda r: float(r["L0_m"]))
    ys = np.arange(len(ok_a))
    l0s = [float(r["L0_m"]) for r in ok_a]
    plans = [str(r["plan"]) for r in ok_a]
    p_cols = {"circle": "#0284c7", "rectangle": "#059669", "catenary": "#d97706"}
    cols = [p_cols.get(pl, "#6366f1") for pl in plans]
    ax1.barh(ys, l0s, color=cols, alpha=0.88, edgecolor="#1e293b", linewidth=0.5)
    max_l = max(l0s) if l0s else 1.0
    for y, r in zip(ys, ok_a, strict=True):
        l0 = float(r["L0_m"])
        ffr = r["F_floor_roof"]
        ffr_s = f"F={ffr:.2f}, " if ffr is not None else ""
        ax1.text(
            l0 + 0.02 * max_l,
            y,
            f"{l0:.3f}m ({ffr_s}ag={r['alpha_g_05']:.2f})",
            va="center",
            fontsize=7.1,
            color="#111827",
        )
    ax1.set_yticks(ys)
    ax1.set_yticklabels([str(r["model_id"]) for r in ok_a], fontsize=7.6)
    ax1.set_xlim(0.0, max_l * 1.48)
    ax1.set_xlabel("Cauchy Mean-Beam Length L0 = 4V / A (m)")
    ax1.set_title(
        "45A: Embree 3D Cavity Radiation Geometry\n(35k Rays/Face + Larsen-Howell Closure)"
    )
    ax1.grid(axis="x", alpha=0.28)
    ax1.legend(
        handles=[Line2D([0], [0], color=c, lw=6, label=k) for k, c in p_cols.items()],
        fontsize=7.5,
        loc="lower right",
        framealpha=0.92,
    )

    # 45B-left: View Factors vs Setting Packing Fraction (k=0)
    k0_rows = sorted(
        [r for r in shad_rows if float(r["k_m_inv"]) == 0.0],
        key=lambda r: float(r["fill_frac"]),
    )
    fills = [100.0 * float(r["fill_frac"]) for r in k0_rows]
    f_rf = [float(r["F_roof_to_floor"]) for r in k0_rows]
    f_rs = [float(r["F_roof_to_setting"]) for r in k0_rows]
    f_ws = [float(r["F_walls_to_setting"]) for r in k0_rows]
    ax2.plot(fills, f_rf, marker="o", lw=2.1, color="#dc2626", label="F(roof -> floor)")
    ax2.plot(fills, f_rs, marker="s", lw=2.1, color="#2563eb", label="F(roof -> setting)")
    ax2.plot(fills, f_ws, marker="^", lw=2.1, color="#059669", label="F(walls -> setting)")
    max_f = max(max(f_rf), max(f_rs), max(f_ws), 0.1)
    ax2.set_ylim(0.0, max_f * 1.24)
    ax2.set_xlabel("Ware Setting Fill (% of 1.44 m3 Chamber)")
    ax2.set_ylabel("Closed Embree Surface View Factor F_ij")
    ax2.set_title(
        "45B-Left: Setting Shadowing of Chamber Enclosure\n(1.2 x 1.0 x 1.2 m Box, k = 0)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=8.0, loc="upper left", framealpha=0.92)

    # 45B-right: Grey-gas absorption coefficient k vs gas absorptance & setting share
    fill_cols = {0.0: "#64748b", 0.15: "#0284c7", 0.30: "#d97706", 0.45: "#059669", 0.60: "#dc2626"}
    for ff, col in fill_cols.items():
        sub = sorted(
            [r for r in shad_rows if abs(float(r["fill_frac"]) - ff) < 1e-6],
            key=lambda r: float(r["k_m_inv"]),
        )
        ks = [float(r["k_m_inv"]) for r in sub]
        ga = [float(r["gas_abs_total_pct"]) for r in sub]
        ax3.plot(ks, ga, marker="o", lw=2.0, color=col, label=f"Fill {100.0 * ff:.0f}% (gas abs)")
    sub60 = sorted(
        [
            r
            for r in shad_rows
            if abs(float(r["fill_frac"]) - 0.60) < 1e-6 and float(r["k_m_inv"]) > 0
        ],
        key=lambda r: float(r["k_m_inv"]),
    )
    if sub60:
        ax3.plot(
            [float(r["k_m_inv"]) for r in sub60],
            [float(r["gas_to_setting_share_pct"]) for r in sub60],
            marker="D",
            lw=1.8,
            ls="--",
            color="#7c3aed",
            label="Fill 60%: gas share -> setting (%)",
        )
    ax3.set_ylim(0.0, 100.0)
    ax3.set_xlabel("Grey-Gas Absorption Coefficient k (1/m)")
    ax3.set_ylabel("Absorptance / Gas Radiation Share (%)")
    ax3.set_title("45B-Right: Hottel Grey-Gas Attenuation\n(Surface-to-Gas & Gas-to-Setting Share)")
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.6, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave45_embree_radiation_and_shadowing.png", dpi=160)
    plt.close(fig)


def run_wave45() -> int:
    cat_rows: list[dict[str, Any]] = []
    for mid in _WAVE45_SPECS:
        try:
            spec = load_spec(DEFAULT_DESIGN2_DIR / f"{mid}.yaml")
            cav = cavity_from_spec(spec)
            traced = v2_rays.trace(list(cav.zones), rays=35_000, volume=cav.volume)
            enc = traced.view()
            tot_a = float(traced.areas.sum())
            l0_m = 4.0 * traced.volume / tot_a
            s_raw = traced.areas[:, None] * traced.raw
            recip_err_pct = 100.0 * float(np.abs(s_raw - s_raw.T).max() / traced.areas.max())
            roof_name = (
                "roof"
                if "roof" in traced.names
                else ("open top" if "open top" in traced.names else None)
            )
            f_fr = (
                float(enc.view[traced.index("floor"), traced.index(roof_name)])
                if roof_name is not None and "floor" in traced.names
                else None
            )
            ag_vals = {}
            for kk in (0.10, 0.50, 1.50):
                _, gs_v = traced.exchange(kk)
                ag_vals[kk] = float(gs_v.sum() / tot_a)
            cat_rows.append(
                {
                    "status": "ok",
                    "model_id": mid,
                    "plan": cav.chamber.plan or "unknown",
                    "zones": len(traced.names),
                    "volume_m3": round(traced.volume, 4),
                    "area_m2": round(tot_a, 4),
                    "L0_m": round(l0_m, 4),
                    "F_floor_roof": round(f_fr, 4) if f_fr is not None else None,
                    "raw_recip_err_pct": round(recip_err_pct, 4),
                    "alpha_g_01": round(ag_vals[0.10], 4),
                    "alpha_g_05": round(ag_vals[0.50], 4),
                    "alpha_g_15": round(ag_vals[1.50], 4),
                }
            )
        except (NotModelledError, v2_rays.GeometryError, ValueError, KeyError) as exc:
            cat_rows.append(
                {
                    "status": "skipped",
                    "model_id": mid,
                    "reason": str(exc),
                }
            )

    lx, ly, lz = 1.2, 1.0, 1.2
    v_cham = lx * ly * lz
    base_zones = _chamber_ray_zones(lx, ly, lz)
    shad_rows: list[dict[str, Any]] = []
    f_rf_empty: float | None = None
    for fill_frac in (0.0, 0.15, 0.30, 0.45, 0.60):
        zones = list(base_zones)
        if fill_frac > 0.0:
            scale = fill_frac ** (1.0 / 3.0)
            hx = 0.5 * lx * scale
            hy = 0.5 * ly * scale
            hz = lz * scale
            zones.append(v2_rays.box_zone("setting", (-hx, -hy, 0.03), (hx, hy, 0.03 + hz)))
        v_gas = v_cham * (1.0 - fill_frac)
        traced = v2_rays.trace(zones, rays=40_000, volume=v_gas)
        enc = traced.view()
        i_roof = traced.index("roof")
        i_floor = traced.index("floor")
        f_rf = float(enc.view[i_roof, i_floor])
        if f_rf_empty is None:
            f_rf_empty = f_rf
        shad_pct = 100.0 * (1.0 - f_rf / f_rf_empty) if f_rf_empty > 0 else 0.0
        if fill_frac > 0.0:
            i_set = traced.index("setting")
            f_rs = float(enc.view[i_roof, i_set])
            w_names = ("left", "right", "front", "back")
            w_areas = [float(traced.areas[traced.index(wn)]) for wn in w_names]
            w_views = [float(enc.view[traced.index(wn), i_set]) for wn in w_names]
            f_ws = sum(a * v for a, v in zip(w_areas, w_views, strict=True)) / sum(w_areas)
        else:
            f_rs = 0.0
            f_ws = 0.0
        tot_a = float(traced.areas.sum())
        for kk in (0.0, 0.25, 0.75, 2.0):
            _, gs = traced.exchange(kk)
            gs_sum = float(gs.sum())
            g_abs_pct = 100.0 * gs_sum / tot_a
            g_set_pct = (
                100.0 * float(gs[traced.index("setting")]) / gs_sum
                if fill_frac > 0.0 and gs_sum > 1e-12
                else 0.0
            )
            shad_rows.append(
                {
                    "fill_frac": fill_frac,
                    "k_m_inv": kk,
                    "free_gas_vol_m3": round(v_gas, 4),
                    "L0_free_m": round(4.0 * v_gas / tot_a, 4),
                    "F_roof_to_floor": round(f_rf, 4),
                    "F_roof_to_setting": round(f_rs, 4),
                    "F_walls_to_setting": round(f_ws, 4),
                    "floor_shadow_pct": round(shad_pct, 2),
                    "gas_abs_total_pct": round(g_abs_pct, 2),
                    "gas_to_setting_share_pct": round(g_set_pct, 2),
                }
            )

    _write_table(cat_rows, "wave45_embree_cavity_radiation")
    _write_table(shad_rows, "wave45_setting_shadow_and_wsgg")
    _plot_wave45(cat_rows, shad_rows)
    _write_design_rules()

    ok_cat = [r for r in cat_rows if r.get("status") == "ok"]
    skip_cat = [r for r in cat_rows if r.get("status") != "ok"]
    lines = [
        "## Wave 45 — Embree 3D Monte Carlo Enclosure Radiation, Setting Shadowing"
        " & Grey-Gas Exchange",
        "",
        f"- **Evaluated:** {len(ok_cat)} closed `examples/design2` cavities"
        f" ({len(skip_cat)} skipped honestly where cavity not single-closed) +"
        f" {len(shad_rows)} setting-shadow/Hottel grey-gas evaluations.",
        "",
        "### 45A — Valid `examples/design2` Cavity Embree Radiation Summary",
        "",
        "| Model | Plan | Zones | Vol (m3) | Area (m2) | L0 (m) | F(floor->roof)"
        " | alpha_g(0.5/m) | Raw Recip Err (%) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in sorted(ok_cat, key=lambda x: float(x["L0_m"])):
        ffr = f"{r['F_floor_roof']:.4f}" if r["F_floor_roof"] is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | `{r['plan']}` | {r['zones']} | {r['volume_m3']:.3f} "
            f"| {r['area_m2']:.2f} | {r['L0_m']:.3f} | {ffr} "
            f"| {r['alpha_g_05']:.3f} | {r['raw_recip_err_pct']:.3f}% |"
        )
    if skip_cat:
        lines += ["", "**Skipped cleanly:** " + ", ".join(f"`{r['model_id']}`" for r in skip_cat)]
    _append_summary("<!-- START:WAVE45 -->", "\n".join(lines))
    print(
        f"Wave 45 complete: {len(ok_cat)}/{len(cat_rows)} cavities + "
        f"{len(shad_rows)} shadow -> {OUT_DIR}"
    )
    return 0


def _ida_run_cellwall(
    wall: v2_walls.CellWall,
    t_end: float,
    t0: float,
    hot_temp: float,
) -> tuple[Any, float, float, float]:
    n = wall.cells
    idx_cells = slice(1, n + 1)
    idx_out = n + 1
    idx_qin = n + 2
    idx_qout = n + 3

    def res(_t: float, y: Any, yp: Any, r: Any) -> None:
        th = float(y[0])
        cells = y[idx_cells]
        to = float(y[idx_out])
        q = wall.flows(th, cells, to)
        r[0] = th - hot_temp
        r[idx_cells] = wall.capacity(cells) * yp[idx_cells] - (q[:-1] - q[1:])
        r[idx_out] = q[-1] - wall.outer_loss(to)
        r[idx_qin] = yp[idx_qin] - q[0]
        r[idx_qout] = yp[idx_qout] - q[-1]

    y0 = np.full(n + 4, t0, dtype=np.float64)
    y0[0] = hot_temp
    y0[idx_qin] = 0.0
    y0[idx_qout] = 0.0
    solver: Any = IDA(
        res,
        algebraic_idx=[0, idx_out],
        calc_initcond="yp0",
        rtol=1e-7,
        atol=1e-6,
        max_num_steps=100_000,
    )
    sol = solver.solve(np.array([0.0, t_end]), y0, np.zeros(n + 4))
    if not sol.success:
        raise RuntimeError(f"IDA failed on {wall.name}: {sol.message}")
    y_end = sol.y[-1]
    return y_end[idx_cells], float(y_end[idx_out]), float(y_end[idx_qin]), float(y_end[idx_qout])


def _porous_fireclay_layer(thickness_m: float) -> Layer:
    m = library.material("fireclay-brick-porous-norton")
    assert m.specific_heat is not None
    ts, cs = m.specific_heat.to_points()
    ts = (heat_sources.FIRED_CLAY_AT, *ts)
    cs = (heat_sources.FIRED_CLAY_CP.value, *cs)
    return Layer(
        m.id,
        thickness_m,
        m.k,
        si(parse_quantity(m.density), "kg/m**3"),
        HeatCapacity(ts, cs),
    )


def _plot_wave46(
    ground_rows: list[dict[str, Any]],
    slab_sweep_rows: list[dict[str, Any]],
    wall_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 46A-left: Log-x ground h_eff vs steady Incropera tail
    combos = (
        ("dry-mineral", 1.0, "#2563eb", "-"),
        ("damp-clay", 1.0, "#059669", "-"),
        ("dry-mineral", 10.0, "#2563eb", "--"),
        ("damp-clay", 10.0, "#059669", "--"),
    )
    for s_name, a_val, col, ls in combos:
        sub = sorted(
            [
                r
                for r in ground_rows
                if r["soil"] == s_name and abs(float(r["area_m2"]) - a_val) < 1e-6
            ],
            key=lambda r: int(r["hours"]),
        )
        hrs = [int(r["hours"]) for r in sub]
        heff = [float(r["h_eff_W_m2K"]) for r in sub]
        h_steady = float(sub[0]["steady_W_K"]) / a_val
        ax1.semilogx(
            hrs, heff, marker="o", lw=2.0, ls=ls, color=col, label=f"{s_name}, {a_val:g} m2"
        )
        ax1.axhline(h_steady, color=col, ls=":", lw=1.2, alpha=0.6)
    max_h = max(float(r["h_eff_W_m2K"]) for r in ground_rows)
    ax1.set_ylim(0.0, max_h * 1.15)
    ax1.set_xlabel("Firing / Soak Duration (hours, log scale)")
    ax1.set_ylabel("Effective Soil Conductance h_eff (W/(m2*K))")
    ax1.set_title(
        "46A-Left: 2D Axisymmetric Soil Heat Sink\n(scikit-fem P1 vs Incropera Steady Dots)"
    )
    ax1.grid(True, which="both", alpha=0.25)
    ax1.legend(fontsize=7.8, loc="upper right", framealpha=0.92)

    # 46A-right: Foundation bearing pressure vs concrete slab underside temperature (floor sweep)
    slabs = [
        r
        for r in slab_sweep_rows
        if r.get("underside_temp_c") is not None and r.get("bearing_pressure_kpa") is not None
    ]
    max_tu = max((float(r["underside_temp_c"]) for r in slabs), default=300.0)
    top_y = max(max_tu * 1.16, 260.0)
    ax2.axhspan(100.0, 200.0, color="#fef3c7", alpha=0.72, label="EN 1992 Caution (100-200 C)")
    ax2.axhspan(200.0, top_y, color="#fee2e2", alpha=0.60, label="High Spalling Risk (>200 C)")
    cfg_cols = {
        "4.5in-dense": "#dc2626",
        "9.0in-dense": "#ea580c",
        "4.5in-dense+2.5in-ifb23": "#2563eb",
        "4.5in-dense+4.5in-ifb23": "#16a34a",
    }
    for cfg, col in cfg_cols.items():
        sub = [r for r in slabs if r.get("floor_cfg") == cfg]
        xs = [float(r["bearing_pressure_kpa"]) for r in sub]
        ys = [float(r["underside_temp_c"]) for r in sub]
        ax2.scatter(xs, ys, s=50, color=col, edgecolor="#111827", label=cfg, zorder=5)
    for r in [r for r in slabs if r.get("floor_cfg") == "4.5in-dense"]:
        ax2.annotate(
            str(r["model_id"]).replace("example-", ""),
            (float(r["bearing_pressure_kpa"]), float(r["underside_temp_c"])),
            textcoords="offset points",
            xytext=(4, 4),
            fontsize=6.9,
            color="#7f1d1d",
        )
    max_bp = max((float(r["bearing_pressure_kpa"]) for r in slabs), default=50.0)
    ax2.set_xlim(0.0, max_bp * 1.46)
    ax2.set_ylim(0.0, top_y * 1.06)
    ax2.set_xlabel("Dead-Load Bearing Pressure (kPa)")
    ax2.set_ylabel("Slab Interface Temperature (C)")
    ax2.set_title(
        "46A-Right: EN 1992-1-2 Slab Floor Sweep\n(Studio Kilns x 4 Brick Floor Assemblies)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=6.8, loc="lower center", framealpha=0.94, ncol=2)

    # 46B: Open-Top Partial Shard Lid total loss vs cover fraction (+ buried-wall annotation)
    lid_rows = [r for r in wall_rows if r.get("study") == "46B-partial-shard-lid"]
    vf_cols = {0.0: "#2563eb", 0.25: "#059669", 0.40: "#d97706"}
    for vf, col in vf_cols.items():
        sub = sorted(
            [r for r in lid_rows if abs(float(r["void_fraction"]) - vf) < 1e-6],
            key=lambda r: float(r["cover_share"]),
        )
        xs = [100.0 * float(r["cover_share"]) for r in sub]
        yv = [float(r["total_loss_kW"]) for r in sub]
        ax3.plot(xs, yv, marker="o", lw=2.1, color=col, label=f"Shard void phi={vf:.2f}")
    max_kw = max(float(r["total_loss_kW"]) for r in lid_rows)
    ax3.set_ylim(0.0, max_kw * 1.18)
    ax3.set_xlabel("Loose Shard Cover Share (% of 5 ft Open Top)")
    ax3.set_ylabel("End-of-7h Total Roof Heat Loss (kW)")
    ax3.set_title(
        "46B: Partial Shard Lid Roof Loss (IDA 7 h)\n(Exhaust Radiation + Porous Clay Conduction)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=8.0, loc="upper right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave46_ground_spalling_and_shard_lid.png", dpi=160)
    plt.close(fig)


def run_wave46() -> int:
    ground_rows: list[dict[str, Any]] = []
    hrs_list = (1, 6, 12, 24, 48, 72, 168, 720)
    times_s = [float(h) * 3600.0 for h in hrs_list]
    for area_m2 in (1.0, 2.5, 5.0, 10.0):
        for s_name, soil_obj in (("dry-mineral", v2_ground.DRY), ("damp-clay", v2_ground.DAMP)):
            g = v2_ground.ground(area_m2, soil=soil_obj, extent=10.0)
            q_steady = v2_ground.steady(g)
            q_resp = v2_ground.step_response(g, times_s)
            for h_v, t_s, q_v in zip(hrs_list, times_s, q_resp, strict=True):
                pen_m = v2_ground.penetration_depth(soil_obj, t_s)
                ground_rows.append(
                    {
                        "area_m2": area_m2,
                        "soil": s_name,
                        "hours": h_v,
                        "nodes": g.nodes,
                        "Q_per_dT_W_K": round(q_v, 4),
                        "h_eff_W_m2K": round(q_v / area_m2, 4),
                        "steady_W_K": round(q_steady, 4),
                        "transient_to_steady_ratio": round(q_v / q_steady, 3),
                        "penetration_depth_m": round(pen_m, 4),
                    }
                )

    slab_rows: list[dict[str, Any]] = []
    for yp in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml")):
        if yp.name.startswith("template-"):
            continue
        try:
            spec = load_spec(yp)
            fa = v2_foundation.foundation_from_spec(spec)
            if fa.footprint_m2 is None and fa.underside_temp_c is None:
                continue
            slab_rows.append(
                {
                    "id": fa.id,
                    "floor_below": fa.floor_below or "",
                    "is_concrete_slab": fa.is_concrete_slab,
                    "footprint_m2": round(fa.footprint_m2, 3)
                    if fa.footprint_m2 is not None
                    else None,
                    "estimated_dead_load_kg": (
                        round(fa.estimated_dead_load_kg, 1)
                        if fa.estimated_dead_load_kg is not None
                        else None
                    ),
                    "bearing_pressure_kpa": (
                        round(fa.bearing_pressure_kpa, 2)
                        if fa.bearing_pressure_kpa is not None
                        else None
                    ),
                    "underside_temp_c": (
                        round(fa.underside_temp_c, 1) if fa.underside_temp_c is not None else None
                    ),
                    "concrete_cp_j_kg_k": (
                        round(fa.concrete_cp_j_kg_k, 1)
                        if fa.concrete_cp_j_kg_k is not None
                        else None
                    ),
                    "air_gap_recommended": fa.air_gap_recommended,
                    "spalling_risk": fa.spalling_risk,
                }
            )
        except Exception:
            continue

    wall_rows: list[dict[str, Any]] = []
    thick_w = 4.5 * IN_TO_M
    layers_w = (_porous_fireclay_layer(thick_w),)
    area_fn_w = v2_walls.linear_area(10.0, 11.0, thick_w)
    air_surf_w = StillAirSurface("vertical", 1.0, 0.9)
    for dur_h in (12, 48, 120):
        dur_s = float(dur_h) * 3600.0
        q_out_air_ref: float | None = None
        for share in (0.0, 0.25, 0.50, 0.75, 1.0):
            pair = v2_walls.split_buried_wall(
                "earth-study",
                layers_w,
                area_fn_w,
                duration=dur_s,
                buried_share=share,
                air_surface=air_surf_w,
                t_ambient=294.15,
            )
            q_in_tot = 0.0
            q_out_tot = 0.0
            t_out_weighted = 0.0
            area_out_sum = 0.0
            for cw in pair:
                _cells, to_k, q_in_j, q_out_j = _ida_run_cellwall(cw, dur_s, 294.15, 1273.15)
                q_in_tot += q_in_j
                q_out_tot += q_out_j
                t_out_weighted += cw.area_out * to_k
                area_out_sum += cw.area_out
            if q_out_air_ref is None:
                q_out_air_ref = q_out_tot
            red_pct = 100.0 * (1.0 - q_out_tot / q_out_air_ref) if q_out_air_ref > 0 else 0.0
            wall_rows.append(
                {
                    "study": "46B-buried-wall",
                    "duration_h": dur_h,
                    "buried_share": share,
                    "q_in_MJ": round(q_in_tot / 1e6, 3),
                    "q_out_MJ": round(q_out_tot / 1e6, 3),
                    "q_out_reduction_pct": round(red_pct, 2),
                    "t_out_mean_C": round(t_out_weighted / max(area_out_sum, 1e-9) - 273.15, 1),
                }
            )

    open_area = math.pi * (5.0 * 12.0 * IN_TO_M / 2.0) ** 2
    t_gas_lid = 1350.0
    t_amb_lid = 294.15
    q_uncovered_kw = open_area * STEFAN_BOLTZMANN * (t_gas_lid**4 - t_amb_lid**4) / 1000.0
    for vf in (0.0, 0.25, 0.40):
        for cs in (0.0, 0.20, 0.40, 0.60, 0.80, 0.90, 1.00):
            if cs == 0.0:
                q_cov_out_kw = 0.0
                q_ex_kw = q_uncovered_kw
                t_out_c = t_gas_lid - 273.15
            else:
                lid = v2_partial_lid.partial_lid(
                    open_area,
                    cover_share=cs,
                    thickness=3.0 * IN_TO_M,
                    t_ambient=t_amb_lid,
                    void_fraction=vf,
                )
                _cells, t_out_k, _qi, _qo = _ida_run_cellwall(
                    lid.wall, 7.0 * 3600.0, t_amb_lid, t_gas_lid
                )
                q_cov_out_kw = lid.cover_outer_loss(t_out_k) / 1000.0
                q_ex_kw = lid.exhaust_radiation(t_gas_lid) / 1000.0
                t_out_c = t_out_k - 273.15
            tot_kw = q_cov_out_kw + q_ex_kw
            red_pct = 100.0 * (1.0 - tot_kw / q_uncovered_kw)
            wall_rows.append(
                {
                    "study": "46B-partial-shard-lid",
                    "cover_share": cs,
                    "void_fraction": vf,
                    "q_cover_out_kW": round(q_cov_out_kw, 3),
                    "q_exhaust_rad_kW": round(q_ex_kw, 3),
                    "total_loss_kW": round(tot_kw, 3),
                    "loss_reduction_vs_open_pct": round(red_pct, 2),
                    "shard_t_out_C": round(t_out_c, 1),
                }
            )

    slab_sweep_rows: list[dict[str, Any]] = []
    floor_cfgs: tuple[tuple[str, tuple[LayerSpec, ...]], ...] = (
        (
            "4.5in-dense",
            (
                LayerSpec(
                    "firebrick-high-duty-jet-dp",
                    "firebrick-high-duty-jet-dp",
                    None,
                    Band(4.5 * IN_TO_M, 4.5 * IN_TO_M, 4.5 * IN_TO_M),
                    "hot-face",
                    None,
                ),
            ),
        ),
        (
            "9.0in-dense",
            (
                LayerSpec(
                    "firebrick-high-duty-jet-dp",
                    "firebrick-high-duty-jet-dp",
                    None,
                    Band(9.0 * IN_TO_M, 9.0 * IN_TO_M, 9.0 * IN_TO_M),
                    "hot-face",
                    None,
                ),
            ),
        ),
        (
            "4.5in-dense+2.5in-ifb23",
            (
                LayerSpec(
                    "firebrick-high-duty-jet-dp",
                    "firebrick-high-duty-jet-dp",
                    None,
                    Band(4.5 * IN_TO_M, 4.5 * IN_TO_M, 4.5 * IN_TO_M),
                    "hot-face",
                    None,
                ),
                LayerSpec(
                    "ifb-jm23",
                    "ifb-jm23",
                    None,
                    Band(2.5 * IN_TO_M, 2.5 * IN_TO_M, 2.5 * IN_TO_M),
                    "backup",
                    None,
                ),
            ),
        ),
        (
            "4.5in-dense+4.5in-ifb23",
            (
                LayerSpec(
                    "firebrick-high-duty-jet-dp",
                    "firebrick-high-duty-jet-dp",
                    None,
                    Band(4.5 * IN_TO_M, 4.5 * IN_TO_M, 4.5 * IN_TO_M),
                    "hot-face",
                    None,
                ),
                LayerSpec(
                    "ifb-jm23",
                    "ifb-jm23",
                    None,
                    Band(4.5 * IN_TO_M, 4.5 * IN_TO_M, 4.5 * IN_TO_M),
                    "backup",
                    None,
                ),
            ),
        ),
    )
    slab_kilns = (
        "olsen-kit-24",
        "olsen-kit-50",
        "olsen-kit-100",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "example-electric-front-loader",
        "kaneko-car",
        "kahler-salt",
    )
    for mid in slab_kilns:
        base_spec = load_spec(DEFAULT_DESIGN2_DIR / f"{mid}.yaml")
        target_ch = next(
            (ch for ch in base_spec.chambers if ch.holds != "fire" and not ch.within),
            base_spec.chambers[0],
        )
        for cfg_name, lyr_tuple in floor_cfgs:
            tot_t = sum(ly.thickness.point for ly in lyr_tuple if ly.thickness is not None)
            new_fl = LiningSpec(
                name="floor_study",
                faces=("floor",),
                z_from=None,
                z_to=None,
                total_thickness=Band(tot_t, tot_t, tot_t),
                layers=lyr_tuple,
                backing_by=None,
                backing_part=None,
            )
            new_chs = tuple(
                replace(ch, floor_below=("concrete-slab",), floor_lining=new_fl)
                if ch.name == target_ch.name
                else ch
                for ch in base_spec.chambers
            )
            fa_s = v2_foundation.foundation_from_spec(
                replace(base_spec, chambers=new_chs), moisture_pct=3.0
            )
            slab_sweep_rows.append(
                {
                    "model_id": mid,
                    "floor_cfg": cfg_name,
                    "floor_thickness_in": round(tot_t / IN_TO_M, 2),
                    "bearing_pressure_kpa": (
                        round(fa_s.bearing_pressure_kpa, 2)
                        if fa_s.bearing_pressure_kpa is not None
                        else None
                    ),
                    "underside_temp_c": (
                        round(fa_s.underside_temp_c, 1)
                        if fa_s.underside_temp_c is not None
                        else None
                    ),
                    "concrete_cp_j_kg_k": (
                        round(fa_s.concrete_cp_j_kg_k, 1)
                        if fa_s.concrete_cp_j_kg_k is not None
                        else None
                    ),
                    "air_gap_recommended": fa_s.air_gap_recommended,
                    "spalling_risk": fa_s.spalling_risk,
                }
            )

    _write_table(ground_rows, "wave46_ground_fem_transients")
    _write_table(slab_rows, "wave46_foundation_spalling_audit")
    _write_table(slab_sweep_rows, "wave46_slab_floor_design_sweep")
    _write_table(wall_rows, "wave46_buried_wall_and_shard_lid")
    _plot_wave46(ground_rows, slab_sweep_rows, wall_rows)
    _write_design_rules()

    slabs_only = [r for r in slab_rows if r.get("is_concrete_slab")]
    lines = [
        "## Wave 46 — 2D Axisymmetric Soil Heat Sink, EN 1992-1-2 Foundation Audit,"
        " Buried Walls & Partial Shard Lids",
        "",
        f"- **Evaluated:** {len(ground_rows)} 2D axisymmetric P1 soil FEM transients +"
        f" {len(slab_rows)} native foundation audits ({len(slabs_only)} native slabs) +"
        f" {len(slab_sweep_rows)} controlled concrete-slab floor-insulation runs +"
        f" {len(wall_rows)} SUNDIALS IDA buried-wall & partial shard-lid simulations.",
        "",
        "### 46A — Controlled Concrete-Slab Floor Sweep (8 Studio Kilns x 4 Floor Assemblies)",
        "",
        "| Model | Floor Assembly | Thick (in) | Bearing (kPa) | Underside T (C)"
        " | Concrete cp (J/kgK) | Air Gap? | Spalling Risk |",
        "|---|---|---:|---:|---:|---:|:---:|---|",
    ]
    for r in slab_sweep_rows:
        bp = f"{r['bearing_pressure_kpa']:.2f}" if r["bearing_pressure_kpa"] is not None else "-"
        tu = f"{r['underside_temp_c']:.1f}" if r["underside_temp_c"] is not None else "-"
        cp = f"{r['concrete_cp_j_kg_k']:.1f}" if r["concrete_cp_j_kg_k"] is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | `{r['floor_cfg']}` | {r['floor_thickness_in']:.1f} "
            f"| {bp} | {tu} | {cp} "
            f"| {'Yes' if r['air_gap_recommended'] else 'No'} | `{r['spalling_risk']}` |"
        )
    _append_summary("<!-- START:WAVE46 -->", "\n".join(lines))
    print(
        f"Wave 46 complete: {len(ground_rows)} ground + {len(slab_sweep_rows)} slab sweep + "
        f"{len(wall_rows)} wall/lid -> {OUT_DIR}"
    )
    return 0


def _extract_thrust_kn(numbers: dict[str, float], token: str) -> float | None:
    vals = [
        float(v)
        for k, v in numbers.items()
        if token in k.lower() and ("push" in k.lower() or "thrust" in k.lower())
    ]
    return round(max(vals) / 1000.0, 4) if vals else None


def _plot_wave47(
    st_rows: list[dict[str, Any]],
    hw_rows: list[dict[str, Any]],
    lp_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 47A: Cold vs Hot Horizontal Arch/Dome Thrust
    th_rows = sorted(
        [r for r in st_rows if r.get("status") == "ok" and r.get("thrust_cold_kN") is not None],
        key=lambda r: float(r["thrust_hot_kN"] or r["thrust_cold_kN"]),
    )[:16]
    ys = np.arange(len(th_rows))
    h_bar = 0.36
    colds = [float(r["thrust_cold_kN"] or 0.0) for r in th_rows]
    hots = [float(r["thrust_hot_kN"] or 0.0) for r in th_rows]
    ax1.barh(ys - h_bar / 2, colds, height=h_bar, color="#2563eb", alpha=0.88, label="Cold thrust")
    ax1.barh(ys + h_bar / 2, hots, height=h_bar, color="#dc2626", alpha=0.85, label="Hot thrust")
    max_t = max(max(colds, default=0.5), max(hots, default=0.5), 0.5)
    for y, tc, th in zip(ys, colds, hots, strict=True):
        ax1.text(
            max(tc, th) + 0.02 * max_t,
            y,
            f"{tc:.2f} / {th:.2f}",
            va="center",
            fontsize=7.0,
            color="#111827",
        )
    ax1.set_yticks(ys)
    ax1.set_yticklabels([str(r["model_id"]) for r in th_rows], fontsize=7.4)
    ax1.set_xlim(0.0, max_t * 1.38)
    ax1.set_xlabel("Horizontal Springing Thrust (kN/m or kN/rad)")
    ax1.set_title(
        "47A: Limit-Analysis Cold vs Hot Thrust\n(examples/design2 Standing Vaults & Domes)"
    )
    ax1.grid(axis="x", alpha=0.28)
    ax1.legend(fontsize=8.0, loc="lower right", framealpha=0.92)

    # 47B-left: Structural steel buckstay & tie-rod sizing
    steel_rows = [
        r
        for r in hw_rows
        if r.get("status") == "ok"
        and r.get("thrust_n_per_m") is not None
        and float(r["thrust_n_per_m"]) > 0
        and float(r["tie_rod_tension_n"] or 0.0) > 0
    ]
    sec_palette: dict[str, str] = {}
    pal = ("#2563eb", "#059669", "#d97706", "#dc2626", "#7c3aed", "#0284c7", "#475569")
    for r in steel_rows:
        sec = str(r["buckstay_section"] or r["band_section"] or "other")
        if sec not in sec_palette:
            sec_palette[sec] = pal[len(sec_palette) % len(pal)]
        col = sec_palette[sec]
        tx = float(r["thrust_n_per_m"]) / 1000.0
        ty = float(r["tie_rod_tension_n"]) / 1000.0
        ax2.scatter([tx], [ty], s=58, color=col, edgecolor="#111827", zorder=5)
        mid_lbl = str(r["model_id"]).replace("example-", "")
        off_pt = (4, -10) if r["model_id"] == "fast-fire" else (4, 4)
        ax2.annotate(
            mid_lbl,
            (tx, ty),
            textcoords="offset points",
            xytext=off_pt,
            fontsize=6.8,
            color="#111827",
        )
    max_tx = max((float(r["thrust_n_per_m"]) / 1000.0 for r in steel_rows), default=5.0)
    max_ty = max((float(r["tie_rod_tension_n"]) / 1000.0 for r in steel_rows), default=5.0)
    ax2.set_xlim(0.0, max_tx * 1.28)
    ax2.set_ylim(0.0, max_ty * 1.24)
    ax2.set_xlabel("Vault Lateral Thrust (kN/m)")
    ax2.set_ylabel("Tie-Rod Tensile Force (kN)")
    ax2.set_title(
        "47B-Left: AISC Buckstay & UNC Tie-Rod Sizing\n(12,000 psi HarbisonWalker Allowable)"
    )
    ax2.grid(alpha=0.28)
    if sec_palette:
        ax2.legend(
            handles=[
                Line2D([0], [0], marker="o", color="w", markerfacecolor=c, label=s, markersize=7)
                for s, c in sec_palette.items()
            ],
            fontsize=7.0,
            loc="upper left",
            framealpha=0.92,
        )

    # 47B-right: Winter Propane Vaporization Cliff (0F .. 60F)
    lp_cols = {
        "olsen-kit-24": "#0284c7",
        "olsen-kit-50": "#2563eb",
        "olsen-kit-100": "#059669",
        "pnw-hybrid-crossdraft": "#d97706",
        "example-catenary-gas-kiln": "#dc2626",
        "kaneko-car": "#7c3aed",
    }
    for mid, col in lp_cols.items():
        sub = sorted(
            [r for r in lp_rows if r["model_id"] == mid],
            key=lambda r: float(r["ambient_temp_f"]),
        )
        if not sub:
            continue
        xs = [float(r["ambient_temp_f"]) for r in sub]
        ys_c = [int(r["cylinders_100lb"]) for r in sub]
        ax3.plot(xs, ys_c, marker="o", lw=2.0, color=col, label=mid.replace("example-", ""))
        ax3.text(
            xs[0] + 1.5,
            ys_c[0] + 0.15,
            f"{sub[0]['recommended_tank_gallons']}g",
            fontsize=6.9,
            color=col,
        )
    max_cyl = max((int(r["cylinders_100lb"]) for r in lp_rows), default=10)
    ax3.set_xlim(-4.0, 64.0)
    ax3.set_ylim(0.0, max_cyl * 1.24)
    ax3.set_xlabel("Winter Ambient Air Temperature (degF)")
    ax3.set_ylabel("Required 100-lb Propane Cylinders")
    ax3.set_title(
        "47B-Right: Winter Propane Vaporization Cliff\n(0-60 degF, Annotated with ASME Tank Size)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.3, loc="upper right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave47_statics_steel_and_hardware.png", dpi=160)
    plt.close(fig)


def run_wave47() -> int:
    st_rows: list[dict[str, Any]] = []
    hw_rows: list[dict[str, Any]] = []
    for yp in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml")):
        if yp.name.startswith("template-"):
            continue
        mid = yp.stem
        try:
            spec = load_spec(yp)
            st = statics_from_spec(spec)
            t_cold = _extract_thrust_kn(st.numbers, "cold")
            t_hot = _extract_thrust_kn(st.numbers, "hot")
            st_rows.append(
                {
                    "status": "ok",
                    "model_id": mid,
                    "kind": st.kind,
                    "all_stand": st.all_stand,
                    "stands_cold": st.stands.get("cold"),
                    "stands_hot": st.stands.get("hot"),
                    "thrust_cold_kN": t_cold,
                    "thrust_hot_kN": t_hot,
                    "missing_reason": st.missing or "",
                }
            )
        except Exception as exc:
            st_rows.append({"status": "error", "model_id": mid, "error": str(exc)})

        try:
            spec = load_spec(yp)
            hw = v2_hardware.hardware_from_spec(spec, ambient_temp_f=40.0)
            hw_rows.append(
                {
                    "status": "ok",
                    "model_id": mid,
                    "firing_kind": hw.firing_kind,
                    "restraint_kind": hw.steel.restraint_kind if hw.steel else "",
                    "thrust_n_per_m": round(hw.steel.thrust_n_per_m, 1) if hw.steel else None,
                    "buckstay_section": hw.steel.buckstay_section if hw.steel else "",
                    "buckstay_count": hw.steel.buckstay_count if hw.steel else None,
                    "tie_rod_nominal": hw.steel.tie_rod_nominal if hw.steel else "",
                    "tie_rod_tension_n": (
                        round(hw.steel.tie_rod_tension_n, 1) if hw.steel else None
                    ),
                    "band_section": hw.steel.bands.section if hw.steel and hw.steel.bands else "",
                    "elec_power_w": round(hw.electric.power_w, 1) if hw.electric else None,
                    "line_current_a": round(hw.electric.line_current_a, 1) if hw.electric else None,
                    "breaker_amps": hw.electric.breaker_amps if hw.electric else None,
                    "supply_awg": hw.electric.supply_awg if hw.electric else "",
                    "surface_load_w_cm2": (
                        round(hw.electric.surface_load_w_cm2, 3) if hw.electric else None
                    ),
                    "fuel_kind": hw.gas.fuel_kind if hw.gas else "",
                    "total_btu_hr": round(hw.gas.total_btu_hr, 0) if hw.gas else None,
                    "cylinders_100lb": hw.gas.cylinders_100lb if hw.gas else None,
                    "recommended_tank_gallons": hw.gas.recommended_tank_gallons if hw.gas else None,
                }
            )
        except Exception as exc:
            hw_rows.append({"status": "error", "model_id": mid, "error": str(exc)})

    lp_rows: list[dict[str, Any]] = []
    lp_kilns = (
        "olsen-kit-24",
        "olsen-kit-50",
        "olsen-kit-100",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "kaneko-car",
    )
    for mid in lp_kilns:
        base_spec = load_spec(DEFAULT_DESIGN2_DIR / f"{mid}.yaml")
        lp_fuels = tuple(replace(f, fuel_kind="propane") for f in base_spec.fuels)
        spec_lp = replace(base_spec, fuels=lp_fuels)
        for tf in (0.0, 20.0, 40.0, 60.0):
            hw = v2_hardware.hardware_from_spec(spec_lp, ambient_temp_f=tf)
            if hw.gas is not None and hw.gas.cylinders_100lb is not None:
                lp_rows.append(
                    {
                        "model_id": mid,
                        "ambient_temp_f": tf,
                        "total_btu_hr": round(hw.gas.total_btu_hr, 0),
                        "cylinder_capacity_btu_hr": round(
                            hw.gas.cylinder_capacity_btu_hr or 0.0, 0
                        ),
                        "cylinders_100lb": hw.gas.cylinders_100lb,
                        "recommended_tank_gallons": hw.gas.recommended_tank_gallons,
                        "tank_capacity_btu_hr": round(hw.gas.tank_capacity_btu_hr or 0.0, 0),
                    }
                )

    _write_table(st_rows, "wave47_catalog_statics_audit")
    _write_table(hw_rows, "wave47_hardware_and_utilities")
    _write_table(lp_rows, "wave47_propane_winter_cliff")
    _plot_wave47(st_rows, hw_rows, lp_rows)
    _write_design_rules()

    solved = [r for r in st_rows if r.get("status") == "ok" and r.get("all_stand") is not None]
    lines = [
        "## Wave 47 — Archive Masonry Limit Analysis, Structural Steel Restraints"
        " & Winter Propane Sizing",
        "",
        f"- **Evaluated:** {len(st_rows)} archive statics audits ({len(solved)} fully resolved) +"
        f" {len(hw_rows)} hardware sizings + {len(lp_rows)} winter propane vaporization runs.",
        "",
        "### 47B — Winter Propane Vaporization Cliff (100-lb Cylinders & ASME Tank Size)",
        "",
        "| Model | Total Demand (BTU/hr) | 0 F Cyls | 20 F Cyls | 40 F Cyls"
        " | 60 F Cyls | Tank at 0 F (gal) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for mid in lp_kilns:
        by_t = {int(r["ambient_temp_f"]): r for r in lp_rows if r["model_id"] == mid}
        if len(by_t) == 4:
            lines.append(
                f"| `{mid}` | {by_t[40]['total_btu_hr']:,.0f} | {by_t[0]['cylinders_100lb']} "
                f"| {by_t[20]['cylinders_100lb']} | {by_t[40]['cylinders_100lb']} "
                f"| {by_t[60]['cylinders_100lb']} | {by_t[0]['recommended_tank_gallons']} |"
            )
    _append_summary("<!-- START:WAVE47 -->", "\n".join(lines))
    print(
        f"Wave 47 complete: {len(solved)} statics + {len(hw_rows)} hw + "
        f"{len(lp_rows)} lp -> {OUT_DIR}"
    )
    return 0


def _chamber_vol_m3(spec: Any, prev: Any) -> float:
    fb_names = {c.name for c in spec.chambers if c.holds == "fire" or c.within}
    vol = 0.0
    for ch in prev.chambers:
        if ch.name in fb_names:
            continue
        h = (ch.z_top - ch.z_floor) if (ch.z_top is not None and ch.z_top > ch.z_floor) else 0.75
        if ch.plan == "circle" and ch.diameter_m is not None:
            area = math.pi * (0.5 * ch.diameter_m) ** 2
        elif ch.length_m is not None and ch.width_m is not None:
            area = ch.length_m * ch.width_m
        else:
            continue
        vol += area * h
    return vol


def _plot_wave48(cat_rows: list[dict[str, Any]], b_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 48A: Log-log chamber volume (ft3) vs masonry mass (kg)
    ok_a = [
        r
        for r in cat_rows
        if r.get("status") == "ok" and float(r["vol_ft3"]) > 0.1 and float(r["total_mass_kg"]) > 1.0
    ]
    kind_cols = {
        "insulating_firebrick": "#0284c7",
        "dense_firebrick": "#dc2626",
        "insulating_castable": "#d97706",
        "dense_castable": "#b45309",
        "fibre_blanket": "#059669",
    }
    for r in ok_a:
        col = kind_cols.get(str(r["primary_kind"]), "#64748b")
        ax1.loglog(
            float(r["vol_ft3"]),
            float(r["total_mass_kg"]),
            marker="o",
            markersize=6.2,
            color=col,
            markeredgecolor="#111827",
            linestyle="None",
        )
    anchors = {
        "olsen-kit-16",
        "olsen-kit-50",
        "olsen-kit-100",
        "singh-coal",
        "bidai",
        "breda-bottle",
        "example-electric-front-loader",
    }
    for r in ok_a:
        if r["model_id"] in anchors:
            off_a = (
                (-4, 7)
                if r["model_id"] == "example-electric-front-loader"
                else ((4, -10) if r["model_id"] == "olsen-kit-16" else (4, 4))
            )
            ax1.annotate(
                str(r["model_id"]).replace("example-", ""),
                (float(r["vol_ft3"]), float(r["total_mass_kg"])),
                textcoords="offset points",
                xytext=off_a,
                fontsize=7.0,
                color="#111827",
            )
    xs_v = np.logspace(0.3, 3.0, 50)
    ax1.loglog(
        xs_v,
        180.0 * (xs_v / 20.0) ** (2.0 / 3.0),
        ls=":",
        color="#475569",
        lw=1.4,
        label="M ~ V^(2/3) ref",
    )
    ax1.set_xlabel("Chamber Ware Volume (ft3, log scale)")
    ax1.set_ylabel("Total Refractory Dead Load (kg, log scale)")
    ax1.set_title("48A: Archive BOM Dead-Load Scaling\n(All examples/design2 Non-Template Specs)")
    ax1.grid(True, which="both", alpha=0.25)
    ax1.legend(
        handles=[
            Line2D([0], [0], marker="o", color="w", markerfacecolor=c, label=k, markersize=6)
            for k, c in kind_cols.items()
        ]
        + [Line2D([0], [0], ls=":", color="#475569", label="M ~ V^(2/3) ref")],
        fontsize=6.9,
        loc="upper left",
        framealpha=0.92,
    )

    # 48B-left: Arch Brick Count per Ring & Taper Mix vs Span
    arch_rows = [r for r in b_rows if r.get("study") == "48B-arch-taper"]
    styles = (
        (9.0, 0.50, "#dc2626", "-", "9in, rise=1/2 (semicirc)"),
        (9.0, 0.25, "#d97706", "-", "9in, rise=1/4"),
        (9.0, 0.125, "#2563eb", "-", "9in, rise=1/8"),
        (4.5, 0.25, "#059669", "--", "4.5in, rise=1/4"),
        (4.5, 0.125, "#7c3aed", "--", "4.5in, rise=1/8"),
    )
    for thk, rat, col, ls, lbl in styles:
        sub = sorted(
            [
                r
                for r in arch_rows
                if abs(float(r["thick_in"]) - thk) < 1e-3 and abs(float(r["ratio"]) - rat) < 1e-3
            ],
            key=lambda r: int(r["span_in"]),
        )
        xs_s = [int(r["span_in"]) for r in sub]
        ys_n = [int(r["total_per_ring"]) for r in sub]
        ax2.plot(xs_s, ys_n, marker="o", lw=2.0, ls=ls, color=col, label=lbl)
        if sub:
            ax2.text(
                xs_s[-1] + 1.2,
                ys_n[-1],
                f"{sub[-1]['straight_pct']:.0f}% str",
                va="center",
                fontsize=6.7,
                color=col,
            )
    max_ring = max((int(r["total_per_ring"]) for r in arch_rows), default=60)
    ax2.set_xlim(20.0, 108.0)
    ax2.set_ylim(0.0, max_ring * 1.15)
    ax2.set_xlabel("Sprung / Barrel Arch Span (inches)")
    ax2.set_ylabel("Total Bricks per Arch Ring")
    ax2.set_title("48B-Left: HWI / UR-28 Arch Ring Count\n(End Labels = Straight Brick Share %)")
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.1, loc="upper left", framealpha=0.92)

    # 48B-right: Ware-to-Furniture Ratio grouped bar chart
    f_rows = [r for r in b_rows if r.get("study") == "48B-furniture"]
    kiln_ids = list(dict.fromkeys(str(r["model_id"]) for r in f_rows))
    x_i = np.arange(len(kiln_ids))
    wb = 0.26
    for off, preset, col in (
        (-wb, "light", "#93c5fd"),
        (0.0, "nominal", "#2563eb"),
        (wb, "heavy", "#1e3a8a"),
    ):
        vals = [
            float(
                next(
                    r["ware_to_furn_ratio"]
                    for r in f_rows
                    if r["model_id"] == m and r["preset"] == preset
                )
            )
            for m in kiln_ids
        ]
        ax3.bar(x_i + off, vals, width=wb, color=col, label=f"{preset}")
    max_wf = max((float(r["ware_to_furn_ratio"]) for r in f_rows), default=2.0)
    ax3.set_xticks(x_i)
    ax3.set_xticklabels(
        [m.replace("example-", "").replace("olsen-", "olsen\n") for m in kiln_ids],
        fontsize=7.0,
        rotation=20,
    )
    ax3.set_ylim(0.0, max_wf * 1.24)
    ax3.set_ylabel("Ware Mass / Furniture Mass Ratio")
    ax3.set_title(
        "48B-Right: Packing Thermal Mass Ratio\n(60 Light / 160 Nominal / 260 Heavy kg/m3)"
    )
    ax3.grid(axis="y", alpha=0.28)
    ax3.legend(fontsize=8.0, loc="upper right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave48_bom_bricks_and_furniture.png", dpi=160)
    plt.close(fig)


def run_wave48() -> int:
    cat_rows: list[dict[str, Any]] = []
    for yp in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml")):
        if yp.name.startswith("template-"):
            continue
        mid = yp.stem
        try:
            spec = load_spec(yp)
            prev = geometry_preview_from_spec(spec)
            bom = v2_bom.bom_from_spec(spec, preview=prev)
            brk = v2_bricks.bricks_from_spec(spec, preview=prev, bom=bom)
            furn = v2_schedule.furniture_from_spec(spec, preview=prev)
            vol_m3 = _chamber_vol_m3(spec, prev)
            vol_ft3 = vol_m3 / FT3_M3 if vol_m3 > 0 else 0.0
            dom_mat = max(
                bom.totals_by_material, key=lambda t: float(t.mass_kg or 0.0), default=None
            )
            mortar_mid = 0.5 * (brk.mortar.mortar_kg_lo + brk.mortar.mortar_kg_hi)
            cat_rows.append(
                {
                    "status": "ok",
                    "model_id": mid,
                    "primary_kind": (
                        dom_mat.material_kind if dom_mat and dom_mat.material_kind else "unknown"
                    ),
                    "vol_m3": round(vol_m3, 3),
                    "vol_ft3": round(vol_ft3, 2),
                    "total_bricks_with_waste": bom.total_bricks_with_waste,
                    "total_mass_kg": round(bom.total_mass_kg, 1),
                    "bricks_per_ft3": (
                        round(bom.total_bricks_with_waste / vol_ft3, 1) if vol_ft3 > 0.05 else None
                    ),
                    "kg_masonry_per_ft3": (
                        round(bom.total_mass_kg / vol_ft3, 1) if vol_ft3 > 0.05 else None
                    ),
                    "mortar_kg_mid": round(mortar_mid, 1),
                    "arch_count": len(brk.arches),
                    "total_shelves": furn.total_shelves,
                    "ware_mass_kg": round(furn.ware_mass_kg, 1),
                    "furniture_mass_kg": round(furn.furniture_mass_kg, 1),
                    "ware_to_furn_ratio": (
                        round(furn.ware_mass_kg / furn.furniture_mass_kg, 3)
                        if furn.furniture_mass_kg > 0
                        else 0.0
                    ),
                }
            )
        except Exception as exc:
            cat_rows.append({"status": "error", "model_id": mid, "error": str(exc)})

    b_rows: list[dict[str, Any]] = []
    for span_in in (24, 36, 48, 60, 72, 84, 96):
        for ratio in (0.125, 0.167, 0.25, 0.50):
            for thick_in in (4.5, 9.0):
                asch = v2_bricks.arch_brick_schedule(
                    name="study",
                    span_m=span_in * IN_TO_M,
                    rise_m=ratio * span_in * IN_TO_M,
                    thickness_m=thick_in * IN_TO_M,
                    run_length_m=36.0 * IN_TO_M,
                )
                straight_n = sum(
                    cnt
                    for name_k, cnt in asch.bricks_per_ring.items()
                    if "straight" in name_k.lower()
                )
                s_pct = 100.0 * straight_n / max(asch.total_per_ring, 1)
                b_rows.append(
                    {
                        "study": "48B-arch-taper",
                        "span_in": span_in,
                        "ratio": ratio,
                        "thick_in": thick_in,
                        "source_table": asch.source_table,
                        "total_per_ring": asch.total_per_ring,
                        "skewback_angle_deg": round(asch.skewback_angle_deg, 1),
                        "straight_pct": round(s_pct, 2),
                        "arch_or_wedge_pct": round(100.0 - s_pct, 2),
                        "counts_json": json.dumps(asch.bricks_per_ring),
                    }
                )

    furn_kilns = (
        "olsen-kit-16",
        "olsen-crossdraft-36",
        "olsen-kit-50",
        "olsen-kit-100",
        "example-electric-front-loader",
        "example-round-electric",
        "pnw-hybrid-crossdraft",
        "kaneko-car",
    )
    for mid in furn_kilns:
        spec = load_spec(DEFAULT_DESIGN2_DIR / f"{mid}.yaml")
        for preset, rho_w in (("light", 60.0), ("nominal", 160.0), ("heavy", 260.0)):
            fl = v2_schedule.furniture_from_spec(spec, ware_density_kg_m3=rho_w)
            b_rows.append(
                {
                    "study": "48B-furniture",
                    "model_id": mid,
                    "preset": preset,
                    "ware_density_kg_m3": rho_w,
                    "total_shelves": fl.total_shelves,
                    "post_count": fl.post_count,
                    "furniture_mass_kg": round(fl.furniture_mass_kg, 1),
                    "ware_mass_kg": round(fl.ware_mass_kg, 1),
                    "ware_to_furn_ratio": (
                        round(fl.ware_mass_kg / fl.furniture_mass_kg, 3)
                        if fl.furniture_mass_kg > 0
                        else 0.0
                    ),
                    "stacking_volume_m3": round(fl.stacking_volume_m3, 3),
                }
            )

    _write_table(cat_rows, "wave48_catalog_bom_and_bricks")
    _write_table(b_rows, "wave48_arch_taper_and_furniture_trade")
    _plot_wave48(cat_rows, b_rows)
    _write_design_rules()

    ok_a = [r for r in cat_rows if r.get("status") == "ok"]
    lines = [
        "## Wave 48 — Archive BOM Dead-Load Scaling, HWI Arch Taper Mix & Shelf Packing",
        "",
        f"- **Evaluated:** {len(ok_a)} archive BOM/brick audits + 56 arch-taper combinations +"
        " 24 furniture loading-density runs.",
        "",
        "### 48B — Sample Arch Taper Mix (`9 in` Crown, `36 in` Barrel Length)",
        "",
        "| Span (in) | Rise/Span | Table / Method | Ring Bricks"
        " | Skewback (deg) | Straight % | Taper % |",
        "|---:|---:|---|---:|---:|---:|---:|",
    ]
    for r in [
        x
        for x in b_rows
        if x.get("study") == "48B-arch-taper"
        and abs(float(x["thick_in"]) - 9.0) < 1e-3
        and x["span_in"] in (24, 48, 72, 96)
    ]:
        lines.append(
            f"| {r['span_in']} | {r['ratio']:.3f} | `{r['source_table']}` | {r['total_per_ring']} "
            f"| {r['skewback_angle_deg']:.1f} | {r['straight_pct']:.1f}%"
            f" | {r['arch_or_wedge_pct']:.1f}% |"
        )
    _append_summary("<!-- START:WAVE48 -->", "\n".join(lines))
    print(f"Wave 48 complete: {len(ok_a)} bom/bricks + {len(b_rows)} arch/furn -> {OUT_DIR}")
    return 0


def _plot_wave49(
    orif_rows: list[dict[str, Any]],
    cast_morris_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 49A: Low-Re orifice zeta vs Re_bore at L/D = 1.5
    f_cols = {0.10: "#dc2626", 0.25: "#ea580c", 0.40: "#2563eb", 0.60: "#059669", 0.80: "#7c3aed"}
    ax1.axvspan(60.0, 500.0, color="#fef3c7", alpha=0.55, label="Water-smoking Re<500")
    ax1.axvspan(2000.0, 9000.0, color="#dbeafe", alpha=0.55, label="High-fire Re>2000")
    for ff, col in f_cols.items():
        sub = sorted(
            [
                r
                for r in orif_rows
                if abs(float(r["area_ratio"]) - ff) < 1e-6
                and abs(float(r["l_over_dh"]) - 1.5) < 1e-6
            ],
            key=lambda r: float(r["re_bore"]),
        )
        ax1.loglog(
            [float(r["re_bore"]) for r in sub],
            [float(r["zeta"]) for r in sub],
            marker="o",
            lw=2.0,
            color=col,
            label=f"f = {ff:.2f}",
        )
    ax1.set_xlim(55.0, 9000.0)
    ax1.set_xlabel("Orifice Bore Reynolds Number Re_bore (log)")
    ax1.set_ylabel("Thick Masonry Orifice Loss Coefficient zeta (log)")
    ax1.set_title("49A: Low-Re Masonry Port Hydraulics\n(L/Dh = 1.5; Handbook Entry 0.50-0.57)")
    ax1.grid(True, which="both", alpha=0.25)
    ax1.legend(fontsize=7.1, loc="upper right", framealpha=0.92, ncol=2)

    # 49B-left: Castable ingredients green vs fired grain density bar chart
    ing_rows = sorted(
        [r for r in cast_morris_rows if r.get("study") == "49B-castable-ingredient"],
        key=lambda r: float(r["fired_density_kg_m3"] or r["density_kg_m3"] or 0.0),
    )
    role_cols = {
        "aggregate": "#2563eb",
        "kyanite": "#059669",
        "clay": "#d97706",
        "cement": "#7c3aed",
        "lightweight": "#0284c7",
        "quartz": "#dc2626",
        "organic": "#64748b",
    }
    yi = np.arange(len(ing_rows))
    hi_b = 0.36
    greens = [float(r["density_kg_m3"] or 0.0) for r in ing_rows]
    fireds = [float(r["fired_density_kg_m3"] or 0.0) for r in ing_rows]
    r_cols = [role_cols.get(str(r["role"]), "#475569") for r in ing_rows]
    ax2.barh(
        yi + hi_b / 2,
        greens,
        height=hi_b,
        color="#cbd5e1",
        edgecolor="#475569",
        lw=0.5,
        label="Green grain density",
    )
    ax2.barh(
        yi - hi_b / 2,
        fireds,
        height=hi_b,
        color=r_cols,
        edgecolor="#111827",
        lw=0.5,
        label="Fired density (by role)",
    )
    for y, r in zip(yi, ing_rows, strict=True):
        top_x = max(float(r["density_kg_m3"] or 0.0), float(r["fired_density_kg_m3"] or 0.0))
        q_tag = " [Q]" if r.get("has_free_quartz") or r["role"] == "quartz" else ""
        loi_s = f"LOI={r['loi_pct']:.0f}%{q_tag}"
        ax2.text(top_x + 65.0, y, loi_s, va="center", fontsize=6.8, color="#111827")
    ax2.set_yticks(yi)
    ax2.set_yticklabels([str(r["id"]) for r in ing_rows], fontsize=7.4)
    ax2.set_xlim(0.0, 4700.0)
    ax2.set_xlabel("Solid Particle Density (kg/m3)")
    ax2.set_title(
        "49B-Left: DIY Castable Ingredients Density & LOI\n(Grey=Green, Colored=Fired; [Q]=Quartz)"
    )
    ax2.grid(axis="x", alpha=0.28)
    ax2.legend(fontsize=7.0, loc="lower right", framealpha=0.92)

    # 49B-right: Morris choice sensitivity tornado (% swing)
    mor_rows = sorted(
        [r for r in cast_morris_rows if r.get("study") == "49B-morris-sensitivity"],
        key=lambda r: float(r["mu_star_pct"]),
    )
    ym = np.arange(len(mor_rows))
    mus = [float(r["mu_star_pct"]) for r in mor_rows]
    ax3.barh(ym, mus, color="#0284c7", alpha=0.88, edgecolor="#1e293b", linewidth=0.5)
    max_m = max(mus, default=10.0)
    for y, r in zip(ym, mor_rows, strict=True):
        mv = float(r["mu_star_pct"])
        ax3.text(
            mv + 0.02 * max_m,
            y,
            f"{mv:.1f}%",
            va="center",
            fontsize=7.5,
            color="#111827",
        )
    ax3.set_yticks(ym)
    ax3.set_yticklabels([str(r["label"]) for r in mor_rows], fontsize=7.6)
    ax3.set_xlim(0.0, max_m * 1.24)
    ax3.set_xlabel("Normalized Elementary Effect mu* (% Energy/Load Swing)")
    ax3.set_title("49B-Right: Morris Choice Sensitivity\n(Ranked Across Waves 2, 3, 4, 11 & 48)")
    ax3.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave49_orifice_hydraulics_castables_morris.png", dpi=160)
    plt.close(fig)


def run_wave49() -> int:
    ent_lo, ent_hi = v2_loss_bands.handbook_entrance_band()
    orif_rows: list[dict[str, Any]] = []
    for f_area in (0.10, 0.25, 0.40, 0.60, 0.80):
        for l_d in (0.5, 1.5, 3.0):
            for re_b in (60, 150, 400, 1000, 2500, 8000):
                zeta = v2_loss_bands.thick_orifice_zeta(f_area, l_d, float(re_b))
                kt = v2_loss_bands.throat_k_re(float(re_b))
                orif_rows.append(
                    {
                        "area_ratio": f_area,
                        "l_over_dh": l_d,
                        "re_bore": re_b,
                        "zeta": round(zeta, 3),
                        "k_throat_re": round(kt, 3),
                        "handbook_entrance_lo": round(ent_lo, 3),
                        "handbook_entrance_hi": round(ent_hi, 3),
                    }
                )

    cm_rows: list[dict[str, Any]] = []
    for iid, ing in castable_ingredients().items():
        rho = si(parse_quantity(ing.density), "kg/m**3") if ing.density else None
        f_rho = (
            si(parse_quantity(ing.fired_density), "kg/m**3")
            if ing.fired_density
            else (rho * (1.0 - ing.loi) if rho is not None else 0.0)
        )
        cm_rows.append(
            {
                "study": "49B-castable-ingredient",
                "id": iid,
                "role": ing.role,
                "loi_pct": round(100.0 * ing.loi, 1),
                "has_free_quartz": bool(ing.quartz),
                "density_kg_m3": round(rho, 1) if rho is not None else None,
                "fired_density_kg_m3": round(f_rho, 1),
                "limit": ing.limit or "",
            }
        )

    def _swing_pct(rows: list[dict[str, Any]], key: str) -> tuple[float, float, float, float]:
        vals = [float(r[key]) for r in rows if r.get(key) is not None]
        lo, hi = min(vals), max(vals)
        mid = 0.5 * (lo + hi)
        pct = 100.0 * (hi - lo) / max(mid, 1e-9)
        return lo, hi, 0.0, pct

    w2e = json.loads((OUT_DIR / "wave2_elevation_sweep.json").read_text("utf-8"))
    w2a = json.loads((OUT_DIR / "wave2_ambient_sweep.json").read_text("utf-8"))
    w3 = json.loads((OUT_DIR / "wave3_insulation_trades.json").read_text("utf-8"))
    w4 = json.loads((OUT_DIR / "wave4_operating_sweeps.json").read_text("utf-8"))
    w11 = json.loads((OUT_DIR / "wave11_fuel_switching.json").read_text("utf-8"))
    w48b = json.loads((OUT_DIR / "wave48_arch_taper_and_furniture_trade.json").read_text("utf-8"))

    def _best_model_rows(
        rows: list[dict[str, Any]], candidates: tuple[str, ...], fld: str
    ) -> tuple[str, list[dict[str, Any]]]:
        best_m = candidates[0]
        best_rows: list[dict[str, Any]] = []
        best_span = -1.0
        for mid in candidates:
            sub = [
                r
                for r in rows
                if r.get("model_id") == mid and r.get("status") == "ok" and r.get(fld) is not None
            ]
            if not sub:
                continue
            vals = [float(r[fld]) for r in sub]
            span = max(vals) - min(vals)
            if span > best_span:
                best_span = span
                best_m = mid
                best_rows = sub
        return best_m, best_rows

    o50_w3 = [
        r
        for r in w3
        if r["model_id"] == "olsen-50-patent" and r.get("status") == "ok" and r.get("reached", True)
    ]
    o50_lam = [
        r
        for r in w4
        if r["model_id"] == "olsen-50-patent"
        and "air_ratio" in str(r.get("changes", ""))
        and r.get("status") == "ok"
    ]
    ff_moist = [
        r
        for r in w4
        if r["model_id"] == "olsen-fast-fire"
        and "moisture" in str(r.get("changes", ""))
        and r.get("status") == "ok"
    ]
    fuel_m, best_fuel = _best_model_rows(
        w11, ("kahler-salt", "olsen-kit-24", "olsen-50-car", "olsen-50-patent"), "gross_energy_MJ"
    )
    elev_m, best_elev = _best_model_rows(
        w2e,
        ("olsen-fast-fire", "kahler-salt", "olsen-50-car", "olsen-kit-24", "olsen-50-patent"),
        "gross_energy_MJ",
    )
    o50_amb = [r for r in w2a if r["model_id"] == "olsen-50-patent" and r.get("status") == "ok"]
    k50_furn = [
        {
            "tot_load": float(r["ware_mass_kg"]) + float(r["furniture_mass_kg"]),
        }
        for r in w48b
        if r.get("study") == "48B-furniture" and r.get("model_id") == "olsen-kit-50"
    ]

    raw_levers = (
        ("wall.insulation", "Wall Insulation (Dense vs IFB)", o50_w3, "gross_energy_MJ", "%"),
        ("burners.air_ratio", "Excess Air Lambda (0.85..1.4)", o50_lam, "gross_energy_MJ", "%"),
        ("wood.moisture", "Wood Moisture (dry..seasoned)", ff_moist, "gross_energy_MJ", "%"),
        ("burners.fuel", f"Gas Fuel ({fuel_m} NG..LP)", best_fuel, "gross_energy_MJ", "%"),
        ("site.elevation", f"Elevation 0..8kft ({elev_m})", best_elev, "gross_energy_MJ", "%"),
        ("site.ambient", "Ambient Air (30..110 F)", o50_amb, "gross_energy_MJ", "%"),
        ("setting.ware_density", "Ware Packing (60..260 kg/m3)", k50_furn, "tot_load", "%"),
    )
    perts: list[tuple[str, str, float, float, str]] = []
    meta_map: dict[str, tuple[float, float]] = {}
    for path, lbl, subset, fld, unit in raw_levers:
        lo_v, hi_v, p0, p1 = _swing_pct(subset, fld)
        perts.append((path, lbl, p0, p1, unit))
        meta_map[path] = (lo_v, hi_v)

    ranked = v2_loss_bands.morris_choice_ranking(perts)
    for item in ranked:
        lo_v, hi_v = meta_map[item.path]
        cm_rows.append(
            {
                "study": "49B-morris-sensitivity",
                "path": item.path,
                "label": item.label,
                "raw_lo": round(lo_v, 2),
                "raw_hi": round(hi_v, 2),
                "mu_star_pct": round(item.mu_star, 2),
                "unit": item.unit,
            }
        )

    _write_table(orif_rows, "wave49_orifice_hydraulics_and_handbooks")
    _write_table(cm_rows, "wave49_castable_ingredients_and_morris")
    _plot_wave49(orif_rows, cm_rows)
    _write_design_rules()

    lines = [
        "## Wave 49 — Low-Re Port Hydraulics, Castable Ingredients & Morris Choice Ranking",
        "",
        f"- **Evaluated:** {len(orif_rows)} orifice Re/aspect/area sweeps +"
        f" {len(castable_ingredients())} castable ingredients +"
        f" {len(ranked)} Morris choice rankings.",
        "",
        "### 49B — Morris Elementary-Effect Choice Sensitivity Ranking",
        "",
        "| Rank | Design / Operating Lever | Raw Lo | Raw Hi | Normalized Swing mu* (%) |",
        "|---:|---|---:|---:|---:|",
    ]
    for idx, item in enumerate(ranked, start=1):
        lo_v, hi_v = meta_map[item.path]
        lines.append(f"| {idx} | {item.label} | {lo_v:.1f} | {hi_v:.1f} | {item.mu_star:.1f}% |")
    _append_summary("<!-- START:WAVE49 -->", "\n".join(lines))
    print(
        f"Wave 49 complete: {len(orif_rows)} orifice + {len(cm_rows)} castable/morris -> {OUT_DIR}"
    )
    return 0


def _plot_wave50(synth_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    ok_s = [r for r in synth_rows if r.get("status") == "ok"]
    arch_cols = {
        "electric-c6": "#38bdf8",
        "electric-c10": "#2563eb",
        "propane-vault-c10": "#059669",
        "propane-catenary-c10": "#10b981",
        "ng-crossdraft-c10": "#d97706",
        "wood-vault-c10": "#dc2626",
    }
    for arch, col in arch_cols.items():
        sub = sorted(
            [r for r in ok_s if r["archetype"] == arch],
            key=lambda r: float(r["ware_volume_l"]),
        )
        if not sub:
            continue
        vs = [float(r["ware_volume_l"]) for r in sub]
        durs = [float(r["duration_h"]) for r in sub]
        sp_m = [float(r["kg_masonry_per_L_ware"]) for r in sub]
        ax1.plot(vs, durs, marker="o", lw=2.0, color=col, label=arch)
        ax2.plot(vs, sp_m, marker="s", lw=2.0, color=col, label=arch)

    max_d = max((float(r["duration_h"]) for r in ok_s), default=15.0)
    ax1.set_ylim(0.0, max_d * 1.24)
    ax1.set_xlabel("Target Ware Stacking Volume (L)")
    ax1.set_ylabel("Closed-Loop Solved Firing Duration (h)")
    ax1.set_title(
        "50A-Left: Inverse Synthesis Firing Duration\n(18 Closed-Loop Briefs, 150-1200 L)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.1, loc="upper left", framealpha=0.92)

    max_sp = max((float(r["kg_masonry_per_L_ware"]) for r in ok_s), default=5.0)
    ax2.set_ylim(0.0, max_sp * 1.24)
    ax2.set_xlabel("Target Ware Stacking Volume (L)")
    ax2.set_ylabel("Specific Masonry Dead Load (kg / L ware)")
    ax2.set_title(
        "50A-Middle: Synthesized Masonry Mass Economy\n(IFB Electric/Gas vs Dense Brick Wood)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.1, loc="upper right", framealpha=0.92)

    # 50A-Right: Top Reference Precedent Similarity & Check Warnings
    sr = sorted(ok_s, key=lambda r: float(r["top_similarity"]))
    ys = np.arange(len(sr))
    sims = [100.0 * float(r["top_similarity"]) for r in sr]
    b_cols = ["#16a34a" if r["completed"] else "#f59e0b" for r in sr]
    ax3.barh(ys, sims, color=b_cols, alpha=0.88, edgecolor="#1e293b", linewidth=0.45)
    for y, r in zip(ys, sr, strict=True):
        sv = 100.0 * float(r["top_similarity"])
        ax3.text(
            sv + 1.2,
            y,
            f"{sv:.0f}% ({r['top_precedent']}; e={r['check_errors']},w={r['check_warnings']})",
            va="center",
            fontsize=6.4,
            color="#111827",
        )
    ax3.set_yticks(ys)
    ax3.set_yticklabels([f"{r['archetype']}-{int(r['ware_volume_l'])}L" for r in sr], fontsize=6.6)
    ax3.set_xlim(0.0, 152.0)
    ax3.set_xlabel("Precedent Match Similarity (%)")
    ax3.set_title("50A-Right: Synthesized Spec Audit & Precedent\n(Green=Completed Cone, 0 Errors)")
    ax3.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave50_inverse_synthesis_and_atlas.png", dpi=160)
    plt.close(fig)


def run_wave50() -> int:
    archetypes: tuple[
        tuple[
            str,
            Literal["electric", "propane", "natural_gas", "wood"],
            Literal["none", "updraft", "downdraft", "crossdraft", "catenary"],
            Literal["oxidation", "reduction", "salt_soda"],
            str,
            Literal["auto", "vault", "catenary", "dome", "flat"],
        ],
        ...,
    ] = (
        ("electric-c6", "electric", "none", "oxidation", "6", "flat"),
        ("electric-c10", "electric", "none", "oxidation", "10", "flat"),
        ("propane-vault-c10", "propane", "downdraft", "reduction", "10", "vault"),
        ("propane-catenary-c10", "propane", "catenary", "reduction", "10", "catenary"),
        ("ng-crossdraft-c10", "natural_gas", "crossdraft", "reduction", "10", "vault"),
        ("wood-vault-c10", "wood", "downdraft", "reduction", "10", "vault"),
    )
    synth_rows: list[dict[str, Any]] = []
    for vol_l in (150.0, 500.0, 1200.0):
        for arch, fuel, draft, atmo, cone, roof in archetypes:
            try:
                res = synthesize_kiln(
                    KilnDesignBrief(
                        ware_volume_l=vol_l,
                        target_cone=cone,
                        fuel_kind=fuel,
                        draft_kind=draft,
                        atmosphere=atmo,
                        roof_preference=roof,
                        name=f"Synth {arch} {int(vol_l)}L",
                    ),
                    run_firing=True,
                )
                findings = v2_checks.checks_from_report(res.spec, res.report)
                bom = v2_bom.bom_from_spec(res.spec)
                hw = v2_hardware.hardware_from_spec(res.spec, report=res.report)
                fs = res.firing_summary or {}
                top_p = res.precedents[0] if res.precedents else None
                n_err = sum(1 for f in findings if f.severity == "error")
                n_wrn = sum(1 for f in findings if f.severity == "warning")
                n_inf = sum(1 for f in findings if f.severity == "info")
                if hw.electric:
                    hw_s = f"{hw.electric.breaker_amps}A {hw.electric.supply_awg}"
                elif hw.gas and hw.gas.cylinders_100lb:
                    hw_s = f"{hw.gas.cylinders_100lb}x100lb LP"
                elif hw.steel and hw.steel.buckstay_section:
                    hw_s = f"{hw.steel.buckstay_section}"
                else:
                    hw_s = hw.firing_kind
                synth_rows.append(
                    {
                        "status": "ok",
                        "archetype": arch,
                        "ware_volume_l": vol_l,
                        "completed": bool(fs.get("completed", False)),
                        "duration_h": float(fs.get("duration_h", 0.0)),
                        "peak_setting_C": round(
                            float(fs.get("peak_setting_k", 293.15)) - 273.15, 1
                        ),
                        "fuel_kg": float(fs.get("fuel_kg", 0.0)),
                        "total_bricks_with_waste": bom.total_bricks_with_waste,
                        "total_mass_kg": round(bom.total_mass_kg, 1),
                        "kg_masonry_per_L_ware": round(bom.total_mass_kg / vol_l, 3),
                        "check_errors": n_err,
                        "check_warnings": n_wrn,
                        "check_infos": n_inf,
                        "top_precedent": top_p.kiln_id if top_p else "",
                        "top_similarity": float(top_p.similarity_score) if top_p else 0.0,
                        "hardware_summary": hw_s,
                    }
                )
            except Exception as exc:
                synth_rows.append(
                    {
                        "status": "error",
                        "archetype": arch,
                        "ware_volume_l": vol_l,
                        "error": str(exc),
                    }
                )

    _write_table(synth_rows, "wave50_inverse_synthesis_matrix")
    _plot_wave50(synth_rows)

    csv_files = sorted(OUT_DIR.glob("wave*.csv"))
    json_files = sorted(OUT_DIR.glob("wave*.json"))
    plot_files = sorted(PLOTS_DIR.glob("wave*.png"))
    total_rows = 0
    for cf in csv_files:
        with cf.open("r", encoding="utf-8") as fh:
            total_rows += max(0, sum(1 for _ in fh) - 1)
    atlas = {
        "total_waves_completed": 50,
        "total_csv_files": len(csv_files),
        "total_json_files": len(json_files),
        "total_plots": len(plot_files),
        "total_csv_data_rows": total_rows,
        "synth_archetypes_ok": sum(1 for r in synth_rows if r.get("status") == "ok"),
        "synth_completed": sum(1 for r in synth_rows if r.get("completed")),
    }
    (OUT_DIR / "wave50_grand_atlas_summary.json").write_text(
        json.dumps(atlas, indent=2) + "\n", encoding="utf-8"
    )
    _write_design_rules()

    ok_s = [r for r in synth_rows if r.get("status") == "ok"]
    lines = [
        "## Wave 50 — Closed-Loop Inverse Kiln Synthesis (`v2.synthesize`) & 50-Wave Atlas",
        "",
        f"- **Evaluated:** {len(ok_s)}/18 closed-loop synthesized studio kilns across 6 archetypes"
        f" (150-1200 L) + Grand 50-Wave Corpus Audit (`{atlas['total_csv_files']}` CSVs,"
        f" `{atlas['total_plots']}` plots, `{atlas['total_csv_data_rows']:,}` real-solver rows).",
        "",
        "| Archetype | Vol (L) | Completed | Dur (h) | Peak Ware (C) | Masonry (kg)"
        " | Errors | Precedent | Hardware |",
        "|---|---:|:---:|---:|---:|---:|---:|---|---|",
    ]
    for r in ok_s:
        lines.append(
            f"| `{r['archetype']}` | {int(r['ware_volume_l'])} "
            f"| {'Yes' if r['completed'] else 'No'} | {r['duration_h']:.2f} "
            f"| {r['peak_setting_C']:.0f} | {r['total_mass_kg']:,.0f} "
            f"| {r['check_errors']} | `{r['top_precedent']}`"
            f" ({100.0 * float(r['top_similarity']):.0f}%)"
            f" | `{r['hardware_summary']}` |"
        )
    _append_summary("<!-- START:WAVE50 -->", "\n".join(lines))
    print(
        f"Wave 50 complete: {len(ok_s)} synth + "
        f"atlas({atlas['total_csv_data_rows']:,} rows) -> {OUT_DIR}"
    )
    return 0
