# pyright: reportPrivateUsage=false
"""Performance study waves 61 through 70."""

from __future__ import annotations

import json
import math
import os
import re
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from fluids.atmosphere import ATMOSPHERE_1976  # pyright: ignore[reportMissingTypeStubs]
from scipy.optimize import brentq

from kilndesigner import library
from kilndesigner.design2 import (
    facts as design2_facts,
)
from kilndesigner.design2 import (
    load as design2_load,
)
from kilndesigner.design2 import (
    parse as design2_parse,
)
from kilndesigner.design2 import (
    reference_problems as design2_reference_problems,
)
from kilndesigner.design2.consistency import consistency_problems
from kilndesigner.design2.provenance import provenance_problems
from kilndesigner.resolved import (
    bizen_heat,
    box_electric,
    box_electric_heat,
    build,
    catenary_heat,
    climbing,
    climbing_heat,
    crossdraft,
    crossdraft_heat,
    elements,
    fast_fire,
    fast_fire_heat,
    firing,
    gas_path,
    groundhog_heat,
    round_electric,
    steel,
    updraft_box,
    updraft_car,
    updraft_heat,
    updraft_kinds,
    updraft_path,
)
from kilndesigner.thermal.concrete import concrete_cp
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer, TransientWall
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2 import (
    bom as v2_bom,
)
from kilndesigner.v2 import (
    builder as v2_builder,
)
from kilndesigner.v2 import (
    dxf as v2_dxf,
)
from kilndesigner.v2 import (
    foundation as v2_foundation,
)
from kilndesigner.v2 import (
    plans as v2_plans,
)
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.geometry import geometry_preview_from_spec
from kilndesigner.v2.heat import (
    burners as venturi_mod,
)
from kilndesigner.v2.heat import (
    draft as draft_mod,
)
from kilndesigner.v2.heat import (
    gas as gas_mod,
)
from kilndesigner.v2.heat import (
    ground as v2_ground,
)
from kilndesigner.v2.heat.from_spec import draft_path_from_spec, geometry_summary_from_spec
from kilndesigner.v2.report import design_spec
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    KilnSpec,
    SiteSpec,
    from_design,
    load_spec,
)
from kilndesigner.v2.statics import arch as statics_arch
from kilndesigner.v2.statics import rigid as statics_rigid

from .common import (
    BTU_HR,
    FT3_M3,
    IN_TO_M,
    OUT_DIR,
    PLOTS_DIR,
    RESOLVED_DIR,
    ROOT,
    Line2D,
    _append_summary,
    _round_opt,
    _run_firing_budget,
    _write_table,
    plt,
)
from .design_rules import _write_design_rules


def _plot_wave61(
    vt_rows: list[dict[str, Any]],
    lt_rows: list[dict[str, Any]],
    ov_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 61A: Venturi burner pressure curves
    m_styles = (
        ("Ransome B5", "#dc2626", "-", "o"),
        ("Ransome B4", "#ea580c", "-", "s"),
        ("GACO MR100", "#7c3aed", "--", "^"),
        ("GACO MR750", "#2563eb", "--", "D"),
        ("Ransome B3", "#059669", "-", "v"),
        ("Ransome B2", "#0284c7", "-", "P"),
        ("Ransome B1", "#475569", "-", "X"),
    )
    for mdl, col, ls, mk in m_styles:
        sub = sorted(
            [r for r in vt_rows if r["model"] == mdl],
            key=lambda r: float(r["psi"]),
        )
        xs = [float(r["psi"]) for r in sub]
        ys = [float(r["btu_hr"]) / 1000.0 for r in sub]
        td = sub[0]["turndown_ratio"] if sub else 1.0
        ax1.plot(xs, ys, color=col, ls=ls, marker=mk, lw=2.0, label=f"{mdl} ({td:.1f}:1)")
        ng_v = sub[0].get("ng_btu_hr") if sub else None
        if ng_v is not None:
            ax1.scatter([8.0 / 27.68], [float(ng_v) / 1000.0], color=col, s=55, edgecolor="black")
    ax1.set_yscale("log")
    ax1.set_xlabel("Propane Supply Pressure (psi)")
    ax1.set_ylabel("Output Rating (kBTU/hr, log scale)")
    ax1.set_title(
        "61A: Published Venturi Burner Turn-Down\n(Squares/Dots at 0.29 psi = NG 8 in wc)"
    )
    ax1.grid(True, which="both", alpha=0.26)
    ax1.legend(fontsize=7.2, loc="lower right", framealpha=0.92, ncol=2)

    # 61B-Left: Couplet-Heyman least thickness vs half-angle across friction
    for mu_v, col, mk in (
        (0.35, "#dc2626", "o"),
        (0.50, "#ea580c", "s"),
        (0.60, "#0284c7", "^"),
        (0.75, "#16a34a", "D"),
    ):
        sub = sorted(
            [r for r in lt_rows if abs(float(r["mu"]) - mu_v) < 1e-4],
            key=lambda r: float(r["half_angle_deg"]),
        )
        ok_s = [r for r in sub if r["t_over_r"] is not None]
        fail_s = [r for r in sub if r["t_over_r"] is None]
        ax2.plot(
            [float(r["half_angle_deg"]) for r in ok_s],
            [float(r["t_over_r"]) for r in ok_s],
            color=col,
            marker=mk,
            lw=2.1,
            label=f"mu = {mu_v:.2f}",
        )
        if fail_s:
            ax2.scatter(
                [float(r["half_angle_deg"]) for r in fail_s],
                [0.0] * len(fail_s),
                color=col,
                marker="x",
                s=52,
                zorder=5,
            )
    ax2.axhline(0.1075, ls=":", color="#334155", lw=1.2)
    ax2.text(22.0, 0.111, "Milankovitch semicircle t/R = 0.1075", fontsize=7.4, color="#334155")
    ax2.set_xlabel("Circular Arch Half-Angle phi (deg, 90 = Semicircle)")
    ax2.set_ylabel("Minimum Feasible Ring Thickness / Radius (t / R_c)")
    ax2.set_title("61B-Left: Couplet-Heyman Least Thickness\n(x = Sliding Collapse Below mu Limit)")
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.6, loc="upper left", framealpha=0.92)

    # 61B-Right: Arch overburden thrust vs rise/span
    for ov_k, col, mk, lbl in (
        ("plus-4.5in-dense", "#dc2626", "D", "+4.5 in dense brick (2100 kg/m3)"),
        ("plus-4.5in-ifb23", "#ea580c", "^", "+4.5 in IFB K23 (550 kg/m3)"),
        ("plus-2in-fiber", "#0284c7", "s", "+2.0 in ceramic fiber (128 kg/m3)"),
        ("bare-9in", "#16a34a", "o", "Bare 9 in dense arch"),
    ):
        sub = sorted(
            [r for r in ov_rows if r["overburden"] == ov_k and r.get("h_min_kN_m") is not None],
            key=lambda r: float(r["rise_span"]),
        )
        ax3.plot(
            [float(r["rise_span"]) for r in sub],
            [float(r["h_min_kN_m"]) for r in sub],
            color=col,
            marker=mk,
            lw=2.1,
            label=lbl,
        )
    ax3.set_xlabel("Arch Rise-to-Span Ratio (Span = 1.5 m, 9 in Ring)")
    ax3.set_ylabel("Heyman Minimum Springline Thrust (kN/m)")
    ax3.set_title(
        "61B-Right: Overburden Surcharge on Arch Ties\n(Dense Overcoat vs Lightweight Fiber)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.4, loc="upper right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave61_venturi_turndown_and_arch_overburden.png", dpi=160)
    plt.close(fig)


def run_wave61() -> int:
    """Audit venturi burner turn-down curves & Couplet-Heyman arch thickness/overburden."""
    models = (
        "Ransome B1",
        "Ransome B2",
        "Ransome B3",
        "Ransome B4",
        "Ransome B5",
        "GACO MR750",
        "GACO MR100",
    )
    vt_rows: list[dict[str, Any]] = []
    for mdl in models:
        cv = venturi_mod.curve(mdl)
        psis = sorted(
            {round(float(p), 3) for p in list(cv.psi) + list(np.linspace(cv.psi[0], cv.psi[-1], 6))}
        )
        td = float(cv.btu_hr[-1]) / max(float(cv.btu_hr[0]), 1.0)
        half_btu = 0.5 * float(cv.btu_hr[-1])
        p50 = float(cv.pressure_for(half_btu)) if half_btu >= float(cv.btu_hr[0]) else None
        for p_v in psis:
            btu = float(cv.at(p_v))
            vt_rows.append(
                {
                    "model": mdl,
                    "psi": p_v,
                    "btu_hr": round(btu, 1),
                    "power_kW": round(btu * BTU_HR / 1000.0, 2),
                    "ng_btu_hr": float(cv.natural_gas[1]) if cv.natural_gas is not None else None,
                    "turndown_ratio": round(td, 2),
                    "psi_for_50pct": _round_opt(p50, 2),
                }
            )

    lt_rows: list[dict[str, Any]] = []
    for deg in (20.0, 30.0, 45.0, 60.0, 75.0, 90.0):
        for mu_v in (0.35, 0.50, 0.60, 0.75):
            th_r = statics_arch.least_thickness(
                1.0, math.radians(deg), 2100.0, mu_v, voussoirs=80, tol=1e-4
            )
            lt_rows.append(
                {
                    "half_angle_deg": deg,
                    "mu": mu_v,
                    "t_over_r": None if math.isnan(th_r) else round(float(th_r), 5),
                    "stands": not math.isnan(th_r),
                }
            )

    overburdens: tuple[tuple[str, tuple[statics_arch.Overburden, ...]], ...] = (
        ("bare-9in", ()),
        ("plus-2in-fiber", (statics_arch.Overburden(0.0508, 128.0),)),
        ("plus-4.5in-ifb23", (statics_arch.Overburden(0.1143, 550.0),)),
        ("plus-4.5in-dense", (statics_arch.Overburden(0.1143, 2100.0),)),
    )
    ov_rows: list[dict[str, Any]] = []
    for rs_v in (1.0 / 8.0, 1.0 / 6.0, 0.20, 0.25, 1.0 / 3.0, 0.50):
        for ov_k, ov_t in overburdens:
            ring = statics_arch.ArchRing.from_span_rise(
                1.5, 1.5 * rs_v, 0.2286, 2100.0, 1.0, 40, ov_t
            )
            t_min = statics_arch.thrust(ring, 0.60, 1)
            t_max = statics_arch.thrust(ring, 0.60, -1)
            opt = statics_rigid.Status.OPTIMAL
            h_min = (
                round(float(t_min.value) / 1000.0, 4)
                if t_min.status is opt and math.isfinite(t_min.value)
                else None
            )
            h_max = (
                round(float(t_max.value) / 1000.0, 4)
                if t_max.status is opt and math.isfinite(t_max.value)
                else None
            )
            ov_rows.append(
                {
                    "rise_span": round(rs_v, 4),
                    "overburden": ov_k,
                    "ring_weight_kN_m": round(ring.weight / 1000.0, 3),
                    "h_min_kN_m": h_min,
                    "h_max_kN_m": h_max,
                    "straight_line_fits": ring.straight_line_fits,
                    "stands": t_min.status is opt,
                }
            )

    _write_table(vt_rows, "wave61_venturi_turndown")
    _write_table(lt_rows, "wave61_arch_least_thickness")
    _write_table(ov_rows, "wave61_arch_overburden")
    _plot_wave61(vt_rows, lt_rows, ov_rows)
    _write_design_rules()

    lines = [
        "## Wave 61 — Venturi Turn-Down (`v2.heat.burners`)"
        " & Couplet-Heyman Arch Least Thickness (`v2.statics.arch`)",
        "",
        f"- **Evaluated:** {len(vt_rows)} venturi pressure points +"
        f" {len(lt_rows)} Couplet-Heyman thickness solves + {len(ov_rows)} overburden thrust runs.",
        "",
        "| Overburden (1.5 m, 1/4 Rise) | Ring Wt (kN/m) | H_min (kN/m) | H_max (kN/m) |",
        "|---|---:|---:|---:|",
    ]
    for r in ov_rows:
        if abs(float(r["rise_span"]) - 0.25) < 1e-3:
            lines.append(
                f"| `{r['overburden']}` | {r['ring_weight_kN_m']:.2f}"
                f" | {r['h_min_kN_m']} | {r['h_max_kN_m']} |"
            )
    _append_summary("<!-- START:WAVE61 -->", "\n".join(lines))
    print(
        f"Wave 61 complete: {len(vt_rows)} venturi + {len(lt_rows)} thick + "
        f"{len(ov_rows)} overb -> {OUT_DIR}"
    )
    return 0


def _wave62a_worker(args: tuple[str, str, str, float | None]) -> dict[str, Any]:
    kiln_id, rel_yaml, strat, climb_ch = args
    changes = {"fire.climb": f"{climb_ch:.0f} delta_degC/hour"} if climb_ch is not None else None
    kiln: Any = build.varied(ROOT / rel_yaml, changes, basis="wave62")
    if kiln_id == "olsen-fast-fire":
        if strat == "flat-out":
            fr = fast_fire_heat.fire(kiln, paced=False, limit_hours=48.0)
        elif strat == "logged":
            fr = fast_fire_heat.fire(kiln, logged=True, limit_hours=48.0)
        elif strat == "dampered":
            fr = fast_fire_heat.fire(kiln, paced=True, open_up=False, limit_hours=48.0)
        else:
            fr = fast_fire_heat.fire(kiln, paced=True, open_up=True, limit_hours=48.0)
    else:
        if strat == "flat-out":
            fr = groundhog_heat.fire(kiln, paced=False, limit_hours=48.0)
        elif strat == "dampered":
            fr = groundhog_heat.fire(kiln, paced=True, open_up=False, limit_hours=48.0)
        else:
            fr = groundhog_heat.fire(kiln, paced=True, open_up=True, limit_hours=48.0)
    bgt = _run_firing_budget(fr)
    max_hold = max((float(s.hold) for s in fr.stokes), default=0.0)
    return {
        "kiln_id": kiln_id,
        "strategy": strat,
        "climb_C_h": climb_ch,
        "reached": bool(bgt["reached"]),
        "time_to_target_h": bgt["time_to_target_h"],
        "wood_burned_kg": bgt["wood_burned_kg"],
        "gross_energy_MJ": bgt["gross_energy_MJ"],
        "flue_loss_pct": bgt["flue_loss_pct"],
        "max_stoke_lift_Pa": bgt["max_stoke_lift_Pa"],
        "max_hold_Pa": round(max_hold, 2),
    }


def _plot_wave62(
    strat_rows: list[dict[str, Any]],
    md_rows: list[dict[str, Any]],
    wb_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 62A-Left: Wood burned across Dampered vs Open-up vs Flat-out
    ff_rows = [
        r
        for r in strat_rows
        if r["kiln_id"] == "olsen-fast-fire"
        and r["strategy"] in ("dampered", "open-up", "flat-out", "logged")
    ]
    cases = (
        ("Fast-Fire\nFlat-Out", "olsen-fast-fire", "flat-out", None),
        ("Fast-Fire\n300C/h", "olsen-fast-fire", "dampered", 300.0),
        ("Fast-Fire\n200C/h", "olsen-fast-fire", "dampered", 200.0),
        ("Fast-Fire\n120C/h", "olsen-fast-fire", "dampered", 120.0),
        ("Groundhog\nFlat-Out", "meaders-groundhog", "flat-out", None),
        ("Groundhog\n140C/h", "meaders-groundhog", "dampered", 140.0),
        ("Groundhog\n80C/h", "meaders-groundhog", "dampered", 80.0),
    )
    x_c = np.arange(len(cases))
    w_c = 0.36
    vals_d = []
    vals_o = []
    for _, kid, st, cl in cases:
        rd = next(
            (
                r
                for r in strat_rows
                if r["kiln_id"] == kid and r["strategy"] == st and r["climb_C_h"] == cl
            ),
            None,
        )
        ro = (
            next(
                (
                    r
                    for r in strat_rows
                    if r["kiln_id"] == kid and r["strategy"] == "open-up" and r["climb_C_h"] == cl
                ),
                None,
            )
            if st == "dampered"
            else None
        )
        vals_d.append(float(rd["wood_burned_kg"] or 0.0) if rd else 0.0)
        vals_o.append(float(ro["wood_burned_kg"] or 0.0) if ro else 0.0)
    _ = ff_rows
    ax1.bar(
        x_c - w_c / 2,
        vals_d,
        width=w_c,
        color="#16a34a",
        label="Dampered / Flat-Out",
        alpha=0.9,
    )
    ax1.bar(
        x_c + w_c / 2,
        vals_o,
        width=w_c,
        color="#dc2626",
        label="Open-Up Thin Fire (no damper)",
        alpha=0.88,
    )
    max_w = max(max(vals_d, default=10.0), max(vals_o, default=10.0), 100.0)
    ax1.set_ylim(0.0, max_w * 1.18)
    for idx, (vd, vo) in enumerate(zip(vals_d, vals_o, strict=True)):
        if vo > 0.0 and vd > 0.0:
            pct = 100.0 * (vo / vd - 1.0)
            ax1.text(
                idx + w_c / 2,
                vo + 0.02 * max_w,
                f"+{pct:.0f}%",
                ha="center",
                fontsize=7.3,
                color="#991b1b",
            )
        elif vd > 0.0:
            ax1.text(
                idx - w_c / 2,
                vd + 0.02 * max_w,
                f"{vd:.0f}kg",
                ha="center",
                fontsize=7.1,
                color="#14532d",
            )
    ax1.set_xticks(x_c)
    ax1.set_xticklabels([c[0] for c in cases], fontsize=7.5)
    ax1.set_ylabel("Dry Wood Burned to Cone 10 (kg)")
    ax1.set_title(
        "62A-Left: Wood Firing Control Strategies\n(Dampering Beats Excess-Air Thin Fires)"
    )
    ax1.grid(axis="y", alpha=0.28)
    ax1.legend(fontsize=7.5, loc="upper left", framealpha=0.92)

    # 62A-Right: Mouths x Damper air flow map (fast-fire @ Cone 10)
    for m_f, col, mk in (
        (0.25, "#7c3aed", "o"),
        (0.50, "#0284c7", "s"),
        (0.75, "#ea580c", "^"),
        (1.00, "#dc2626", "D"),
    ):
        sub = sorted(
            [r for r in md_rows if abs(float(r["mouths"]) - m_f) < 1e-4],
            key=lambda r: float(r["damper"]),
        )
        glow_kw = float(sub[0]["mouths_glow_kW"]) if sub else 0.0
        ax2.plot(
            [100.0 * float(r["damper"]) for r in sub],
            [float(r["air_g_s"]) for r in sub],
            color=col,
            marker=mk,
            lw=2.1,
            label=f"Mouths {int(100 * m_f)}% open (glow={glow_kw:.1f} kW)",
        )
    ax2.set_xlabel("Chimney Damper Open Fraction (%)")
    ax2.set_ylabel("Peak Chimney Air Draw at 1285 C (g/s)")
    ax2.set_title(
        "62A-Right: Olsen Fast-Fire Mouth x Damper Draft\n(Settled 1285 C Draft & Glow Loss)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="upper left", framealpha=0.92)

    # 62B: Sprung-arch wall tie-rod thrust vs wall thickness (wall_height = 1.2 m)
    for rs_v, col, mk, lbl in (
        (1.0 / 8.0, "#dc2626", "o", "1/8 Rise (shallow)"),
        (1.0 / 6.0, "#ea580c", "s", "1/6 Rise (Olsen std)"),
        (1.0 / 4.0, "#059669", "^", "1/4 Rise (steep)"),
    ):
        sub = sorted(
            [
                r
                for r in wb_rows
                if r["held"] == "frame"
                and abs(float(r["wall_height_m"]) - 1.2) < 1e-3
                and abs(float(r["rise_span"]) - rs_v) < 1e-3
                and r.get("frame_tie_kN_m") is not None
            ],
            key=lambda r: float(r["wall_thick_in"]),
        )
        unb = {
            round(float(r["wall_thick_in"]), 1): bool(r["stands"])
            for r in wb_rows
            if r["held"] == "none"
            and abs(float(r["wall_height_m"]) - 1.2) < 1e-3
            and abs(float(r["rise_span"]) - rs_v) < 1e-3
        }
        xs = [float(r["wall_thick_in"]) for r in sub]
        ys = [float(r["frame_tie_kN_m"]) for r in sub]
        ax3.plot(xs, ys, color=col, marker=mk, lw=2.1, label=lbl)
        for x_w, y_t in zip(xs, ys, strict=True):
            is_unb = unb.get(round(x_w, 1), False)
            ax3.scatter(
                [x_w],
                [y_t],
                facecolor=col if is_unb else "white",
                edgecolor=col,
                s=56,
                zorder=5,
            )
    ax3.set_xlabel("Masonry Side-Wall Thickness (in, 1.2 m High Wall)")
    ax3.set_ylabel("Minimum Frame Tie Force Per Side (kN/m)")
    ax3.set_title(
        "62B: Sprung-Arch Wall Self-Stability vs Tie Force\n"
        "(Filled=Stands Unbraced, Hollow=Needs Steel Frame)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.5, loc="upper right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave62_stoked_control_and_wall_bracing.png", dpi=160)
    plt.close(fig)


def run_wave62() -> int:
    """Audit stoked wood firing control regimes & sprung-arch wall bracing thresholds."""
    strat_jobs: list[tuple[str, str, str, float | None]] = [
        ("olsen-fast-fire", "examples/resolved/olsen-fast-fire.yaml", "flat-out", None),
        ("olsen-fast-fire", "examples/resolved/olsen-fast-fire.yaml", "logged", None),
        ("olsen-fast-fire", "examples/resolved/olsen-fast-fire.yaml", "dampered", 120.0),
        ("olsen-fast-fire", "examples/resolved/olsen-fast-fire.yaml", "dampered", 200.0),
        ("olsen-fast-fire", "examples/resolved/olsen-fast-fire.yaml", "dampered", 300.0),
        ("olsen-fast-fire", "examples/resolved/olsen-fast-fire.yaml", "open-up", 120.0),
        ("olsen-fast-fire", "examples/resolved/olsen-fast-fire.yaml", "open-up", 200.0),
        ("olsen-fast-fire", "examples/resolved/olsen-fast-fire.yaml", "open-up", 300.0),
        ("meaders-groundhog", "examples/resolved/meaders-groundhog.yaml", "flat-out", None),
        ("meaders-groundhog", "examples/resolved/meaders-groundhog.yaml", "dampered", 80.0),
        ("meaders-groundhog", "examples/resolved/meaders-groundhog.yaml", "dampered", 140.0),
        ("meaders-groundhog", "examples/resolved/meaders-groundhog.yaml", "open-up", 80.0),
        ("meaders-groundhog", "examples/resolved/meaders-groundhog.yaml", "open-up", 140.0),
    ]
    print(f"Wave 62A: running {len(strat_jobs)} stoked control schedules...", flush=True)
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    strat_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(_wave62a_worker, strat_jobs):
            strat_rows.append(row)

    ff_kiln: Any = build.loads(
        (ROOT / "examples/resolved/olsen-fast-fire.yaml").read_text("utf-8"),
        label="olsen-fast-fire",
    )
    md_rows: list[dict[str, Any]] = []
    for m_f in (0.25, 0.50, 0.75, 1.00):
        glow_kw = fast_fire_heat.mouths_glow(ff_kiln, 1558.15, mouths=m_f) / 1000.0
        for d_f in (0.25, 0.50, 0.75, 1.00):
            gp = fast_fire_heat.gas_path(ff_kiln, 1558.15, mouths=m_f, damper=d_f)
            md_rows.append(
                {
                    "mouths": m_f,
                    "damper": d_f,
                    "air_g_s": round(float(gp.air) * 1000.0, 2),
                    "fuel_g_s": round(float(gp.fuel) * 1000.0, 2),
                    "lift_Pa": round(float(gp.lift), 2),
                    "mouths_glow_kW": round(glow_kw, 2),
                    "net_power_kW": round(float(gp.heat) / 1000.0, 2),
                }
            )

    wb_rows: list[dict[str, Any]] = []
    for rs_v in (1.0 / 8.0, 1.0 / 6.0, 0.25):
        ring = statics_arch.ArchRing.from_span_rise(1.5, 1.5 * rs_v, 0.2286, 2100.0, 1.0, 40)
        for wh_m in (0.8, 1.2, 1.6):
            for w_in in (4.5, 9.0, 13.5, 18.0, 22.5):
                w_m = w_in * IN_TO_M
                for held in ("none", "frame"):
                    sec = statics_arch.on_walls(ring, w_m, wh_m, 2100.0, 16, held=held)
                    prob = statics_rigid.Problem(sec, (0.60,) * len(sec.joints))
                    opt = statics_rigid.Status.OPTIMAL
                    if held == "none":
                        sol = statics_rigid.solve(prob)
                        tie_kn: float | None = 0.0 if sol.status is opt else None
                        stands = sol.status is opt
                    else:
                        cost = statics_rigid.force_on(
                            statics_rigid.assemble(prob), sec, "frame", 0, outward=True
                        )
                        sol = statics_rigid.solve(prob, cost, 1)
                        stands = sol.status is opt
                        tie_kn = (
                            round(float(sol.value) / 2000.0, 4)
                            if stands and math.isfinite(sol.value)
                            else None
                        )
                    wb_rows.append(
                        {
                            "rise_span": round(rs_v, 4),
                            "wall_height_m": wh_m,
                            "wall_thick_in": w_in,
                            "held": held,
                            "stands": stands,
                            "frame_tie_kN_m": tie_kn,
                        }
                    )

    _write_table(strat_rows, "wave62_stoked_control_strategies")
    _write_table(md_rows, "wave62_mouth_damper_map")
    _write_table(wb_rows, "wave62_arch_wall_bracing")
    _plot_wave62(strat_rows, md_rows, wb_rows)
    _write_design_rules()

    lines = [
        "## Wave 62 — Hand-Stoked Wood Control Regimes (`resolved.stoked`)"
        " & Sprung-Arch Wall Bracing (`statics_arch.on_walls`)",
        "",
        f"- **Evaluated:** {len(strat_rows)} stoked firing schedules +"
        f" {len(md_rows)} mouth/damper map points + {len(wb_rows)} arch-on-walls LP solves.",
        "",
        "### 62A — Control Regimes Summary",
        "",
        "| Kiln | Strategy | Climb (C/h) | Time (h) | Wood (kg) | Gross (MJ) | Flue (%) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in strat_rows:
        lines.append(
            f"| `{r['kiln_id']}` | `{r['strategy']}` | {r['climb_C_h']}"
            f" | {r['time_to_target_h']} | {r['wood_burned_kg']}"
            f" | {r['gross_energy_MJ']} | {r['flue_loss_pct']} |"
        )
    _append_summary("<!-- START:WAVE62 -->", "\n".join(lines))
    print(
        f"Wave 62 complete: {len(strat_rows)} strat + {len(md_rows)} md + "
        f"{len(wb_rows)} wall-brace -> {OUT_DIR}"
    )
    return 0


def _wave63_archive_worker(yaml_path_str: str) -> dict[str, Any]:
    path = Path(yaml_path_str)
    file_stem = path.stem
    row: dict[str, Any] = {
        "file_stem": file_stem,
        "kiln_id": file_stem,
        "name": file_stem,
        "mode": "",
        "preset": "",
        "shape": "",
        "roof_form": "",
        "heating_kind": "",
        "n_chambers_orig": 0,
        "wall_layers_orig": 0,
        "dxf_ok": False,
        "dxf_metric_kb": 0.0,
        "dxf_imperial_kb": 0.0,
        "dxf_line": 0,
        "dxf_arc": 0,
        "dxf_circle": 0,
        "dxf_polyline": 0,
        "dxf_text": 0,
        "dxf_total_entities": 0,
        "dxf_layers_used": 0,
        "svg_ok": False,
        "svg_kb": 0.0,
        "svg_primitives": 0,
        "html_ok": False,
        "html_kb": 0.0,
        "html_tables": 0,
        "rt_parse_ok": False,
        "heating_match": False,
        "roof_match": False,
        "preset_match": False,
        "vol_orig_m3": None,
        "vol_rt_m3": None,
        "vol_ratio": None,
        "vol_err_pct": None,
        "error": None,
    }
    errors: list[str] = []
    try:
        sp = load_spec(path)
        row["kiln_id"] = sp.id
        row["name"] = sp.name
        row["mode"] = sp.mode
        row["n_chambers_orig"] = len(sp.chambers)
        geom = geometry_preview_from_spec(sp)
        bom = v2_bom.bom_from_spec(sp, preview=geom)
        rep = design_spec(sp)
        draft0 = v2_builder.draft_from_spec(sp, preview=geom)
        row["preset"] = draft0.preset
        row["shape"] = draft0.shape
        row["roof_form"] = draft0.roof_form
        row["heating_kind"] = draft0.heating_kind
        row["wall_layers_orig"] = len(draft0.wall_layers)
    except Exception as exc:
        row["error"] = f"load: {exc}"
        return row

    # 63A-1: AutoCAD R12 DXF (metric + imperial)
    try:
        dxf_m = v2_dxf.build_plan_dxf(sp, units="metric", preview=geom)
        dxf_i = v2_dxf.build_plan_dxf(sp, units="imperial", preview=geom)
        dxf_lines = dxf_m.splitlines()
        in_entities = False
        counts = {"LINE": 0, "ARC": 0, "CIRCLE": 0, "POLYLINE": 0, "TEXT": 0}
        layers: set[str] = set()
        curr_ent: str | None = None
        for idx in range(0, len(dxf_lines) - 1, 2):
            code = dxf_lines[idx].strip()
            val = dxf_lines[idx + 1].strip()
            if not in_entities:
                if code == "2" and val == "ENTITIES":
                    in_entities = True
                continue
            if code == "0":
                if val == "ENDSEC":
                    break
                curr_ent = val
                if val in counts:
                    counts[val] += 1
            elif code == "8" and curr_ent in counts and val:
                layers.add(val)
        tot_ent = sum(counts.values())
        row["dxf_ok"] = ("EOF" in dxf_m) and ("EOF" in dxf_i) and tot_ent > 0
        row["dxf_metric_kb"] = round(len(dxf_m.encode("utf-8")) / 1024.0, 2)
        row["dxf_imperial_kb"] = round(len(dxf_i.encode("utf-8")) / 1024.0, 2)
        row["dxf_line"] = counts["LINE"]
        row["dxf_arc"] = counts["ARC"]
        row["dxf_circle"] = counts["CIRCLE"]
        row["dxf_polyline"] = counts["POLYLINE"]
        row["dxf_text"] = counts["TEXT"]
        row["dxf_total_entities"] = tot_ent
        row["dxf_layers_used"] = len(layers)
    except Exception as exc:
        errors.append(f"dxf: {exc}")

    # 63A-2: SVG Blueprint
    try:
        svg_txt = v2_plans.build_plan_svg(sp, preview=geom, bom=bom)
        prims = re.findall(r"<(?:rect|path|line|text|polygon|circle|ellipse|polyline)\b", svg_txt)
        row["svg_ok"] = (
            svg_txt.lstrip().startswith("<svg") and ("</svg>" in svg_txt) and len(prims) > 0
        )
        row["svg_kb"] = round(len(svg_txt.encode("utf-8")) / 1024.0, 2)
        row["svg_primitives"] = len(prims)
    except Exception as exc:
        errors.append(f"svg: {exc}")

    # 63A-3: Standalone HTML Packet
    try:
        html_txt = v2_plans.build_plan_html(sp, report=rep, preview=geom, bom=bom)
        row["html_ok"] = ("<!DOCTYPE html>" in html_txt) and ("</html>" in html_txt)
        row["html_kb"] = round(len(html_txt.encode("utf-8")) / 1024.0, 2)
        row["html_tables"] = html_txt.count("<table")
    except Exception as exc:
        errors.append(f"html: {exc}")

    # 63B: Standalone Builder Round-Trip Audit (follows=None)
    vol_orig: float | None = None
    try:
        vol_orig = float(geometry_summary_from_spec(sp).volume)
    except NotModelledError, ValueError, KeyError, ZeroDivisionError:
        vol_orig = None
    row["vol_orig_m3"] = round(vol_orig, 4) if vol_orig is not None else None

    try:
        standalone = replace(draft0, follows=None)
        yaml_txt = v2_builder.yaml_from_draft(standalone)
        sp_rt = from_design(design2_parse(yaml_txt, folder=None))
        draft_rt = v2_builder.draft_from_spec(sp_rt)
        row["rt_parse_ok"] = True
        row["heating_match"] = draft_rt.heating_kind == draft0.heating_kind
        row["roof_match"] = draft_rt.roof_form == draft0.roof_form
        row["preset_match"] = draft_rt.preset == draft0.preset
        try:
            vol_rt = float(geometry_summary_from_spec(sp_rt).volume)
        except NotModelledError, ValueError, KeyError, ZeroDivisionError:
            vol_rt = None
        row["vol_rt_m3"] = round(vol_rt, 4) if vol_rt is not None else None
        if vol_orig is not None and vol_rt is not None and vol_orig > 0.0:
            row["vol_ratio"] = round(vol_rt / vol_orig, 4)
            row["vol_err_pct"] = round(100.0 * abs(vol_rt - vol_orig) / vol_orig, 2)
    except Exception as exc:
        errors.append(f"rt: {exc}")

    row["error"] = "; ".join(errors) if errors else None
    return row


def _plot_wave63(
    rows: list[dict[str, Any]],
    preset_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.8), constrained_layout=True)

    preset_colors = {
        "sprung_arch": "#ea580c",
        "catenary": "#dc2626",
        "box_electric": "#0284c7",
        "round_electric": "#7c3aed",
        "dome": "#059669",
        "car_kiln": "#ca8a04",
    }

    # 63A-Left: Stacked mean DXF entity counts by builder preset
    order = sorted(preset_rows, key=lambda r: float(r["mean_dxf_entities"]))
    x_p = np.arange(len(order))
    line_m, arccir_m, poly_m, text_m, counts_p, labels_p = [], [], [], [], [], []
    for pr in order:
        p = str(pr["preset"])
        sub = [r for r in rows if r["preset"] == p and r["dxf_ok"]]
        line_m.append(float(np.mean([r["dxf_line"] for r in sub])) if sub else 0.0)
        arccir_m.append(
            float(np.mean([r["dxf_arc"] + r["dxf_circle"] for r in sub])) if sub else 0.0
        )
        poly_m.append(float(np.mean([r["dxf_polyline"] for r in sub])) if sub else 0.0)
        text_m.append(float(np.mean([r["dxf_text"] for r in sub])) if sub else 0.0)
        counts_p.append(int(pr["kiln_count"]))
        labels_p.append(p.replace("_", "\n"))

    b0 = np.array(line_m)
    b1 = np.array(arccir_m)
    b2 = np.array(poly_m)
    b3 = np.array(text_m)
    ax1.bar(x_p, b0, width=0.58, color="#2563eb", label="LINE")
    ax1.bar(x_p, b1, width=0.58, bottom=b0, color="#16a34a", label="ARC + CIRCLE")
    ax1.bar(x_p, b2, width=0.58, bottom=b0 + b1, color="#f59e0b", label="POLYLINE")
    ax1.bar(x_p, b3, width=0.58, bottom=b0 + b1 + b2, color="#dc2626", label="TEXT")
    tots = b0 + b1 + b2 + b3
    ymax1 = max(float(np.max(tots)) if len(tots) else 100.0, 100.0)
    ax1.set_ylim(0.0, ymax1 * 1.22)
    for xi, tot, n_k in zip(x_p, tots, counts_p, strict=True):
        ax1.text(
            xi,
            tot + 0.02 * ymax1,
            f"{tot:.0f}\n(n={n_k})",
            ha="center",
            va="bottom",
            fontsize=7.6,
            color="#0f172a",
        )
    ax1.set_xticks(x_p)
    ax1.set_xticklabels(labels_p, fontsize=8.0)
    ax1.set_ylabel("Mean AutoCAD R12 DXF Entities per Sheet")
    ax1.set_title("63A-Left: R12 DXF Entity Complexity by Preset\n(85 Archive Kilns, Zero Errors)")
    ax1.grid(axis="y", alpha=0.28)
    ax1.legend(fontsize=7.6, loc="upper left", framealpha=0.92)

    # 63A-Mid: DXF KB vs HTML Build Packet KB
    for preset_name, col in preset_colors.items():
        sub = [r for r in rows if r["preset"] == preset_name and r["dxf_ok"] and r["html_ok"]]
        if not sub:
            continue
        ax2.scatter(
            [float(r["dxf_metric_kb"]) for r in sub],
            [float(r["html_kb"]) for r in sub],
            color=col,
            s=42,
            alpha=0.84,
            edgecolor="white",
            linewidth=0.5,
            label=f"{preset_name} ({len(sub)})",
        )
    ok_mid = [r for r in rows if r["dxf_ok"] and r["html_ok"]]
    if ok_mid:
        top_dxf = max(ok_mid, key=lambda r: float(r["dxf_metric_kb"]))
        top_html = max(ok_mid, key=lambda r: float(r["html_kb"]))
        bot_dxf = min(ok_mid, key=lambda r: float(r["dxf_metric_kb"]))
        picks = []
        seen_stems: set[str] = set()
        for r_pick, dx, dy in (
            (top_dxf, -14, -18),
            (top_html, -12, -18),
            (bot_dxf, 10, 10),
        ):
            if str(r_pick["file_stem"]) not in seen_stems:
                seen_stems.add(str(r_pick["file_stem"]))
                picks.append((r_pick, dx, dy))
        for r_pick, dx, dy in picks:
            ax2.annotate(
                str(r_pick["file_stem"]),
                (float(r_pick["dxf_metric_kb"]), float(r_pick["html_kb"])),
                xytext=(dx, dy),
                textcoords="offset points",
                ha="right" if dx < 0 else "left",
                fontsize=7.4,
                color="#0f172a",
                arrowprops={"arrowstyle": "-", "color": "#475569", "lw": 0.7},
            )
    ax2.set_xlabel("AutoCAD R12 DXF File Size (KB, metric)")
    ax2.set_ylabel("Standalone HTML + SVG Build Packet Size (KB)")
    ax2.set_title(
        "63A-Right: Export Footprint Across 85 Archive Kilns\n"
        "(DXF Entities vs Printable HTML Packet)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="lower right", framealpha=0.92)

    # 63B-Right: Builder round-trip volume fidelity (single-chamber vs multi-chamber)
    s_pts = [
        r
        for r in rows
        if r["rt_parse_ok"]
        and int(r["n_chambers_orig"]) == 1
        and r["vol_orig_m3"] is not None
        and r["vol_rt_m3"] is not None
        and float(r["vol_orig_m3"]) > 0.0
        and float(r["vol_rt_m3"]) > 0.0
    ]
    m_pts = [
        r
        for r in rows
        if r["rt_parse_ok"]
        and int(r["n_chambers_orig"]) > 1
        and r["vol_orig_m3"] is not None
        and r["vol_rt_m3"] is not None
        and float(r["vol_orig_m3"]) > 0.0
        and float(r["vol_rt_m3"]) > 0.0
    ]
    all_v = [float(r["vol_orig_m3"]) for r in s_pts + m_pts] + [
        float(r["vol_rt_m3"]) for r in s_pts + m_pts
    ]
    vmin = min(all_v, default=0.05) * 0.75
    vmax = max(all_v, default=20.0) * 1.4
    xs_line = np.logspace(math.log10(vmin), math.log10(vmax), 60)
    ax3.fill_between(
        xs_line, xs_line * 0.9, xs_line * 1.1, color="#cbd5e1", alpha=0.35, label="+-10% Band"
    )
    ax3.plot(xs_line, xs_line, "--", color="#334155", lw=1.3, label="1:1 Exact Match")
    if s_pts:
        ax3.scatter(
            [float(r["vol_orig_m3"]) for r in s_pts],
            [float(r["vol_rt_m3"]) for r in s_pts],
            color="#0284c7",
            marker="o",
            s=44,
            alpha=0.86,
            edgecolor="white",
            linewidth=0.5,
            label=f"Single-Chamber (n={len(s_pts)})",
        )
    if m_pts:
        ax3.scatter(
            [float(r["vol_orig_m3"]) for r in m_pts],
            [float(r["vol_rt_m3"]) for r in m_pts],
            color="#ea580c",
            marker="s",
            s=50,
            alpha=0.88,
            edgecolor="white",
            linewidth=0.5,
            label=f"Multi-Chamber -> 1Ch Draft (n={len(m_pts)})",
        )
    ax3.set_xscale("log")
    ax3.set_yscale("log")
    ax3.set_xlim(vmin, vmax)
    ax3.set_ylim(vmin, vmax)
    s_med = float(np.median([float(r["vol_err_pct"]) for r in s_pts])) if s_pts else 0.0
    m_med = float(np.median([float(r["vol_err_pct"]) for r in m_pts])) if m_pts else 0.0
    ax3.text(
        0.96,
        0.06,
        f"1-Ch Median Err: {s_med:.1f}%\nMulti-Ch Reduction: {m_med:.1f}%",
        transform=ax3.transAxes,
        ha="right",
        va="bottom",
        fontsize=8.0,
        bbox={"boxstyle": "round,pad=0.35", "fc": "white", "ec": "#94a3b8", "alpha": 0.92},
    )
    ax3.set_xlabel("Original Archive Chamber Volume (m3, log)")
    ax3.set_ylabel("Builder Round-Trip Chamber Volume (m3, log)")
    ax3.set_title(
        "63B: Form Builder YAML Round-Trip Fidelity\n(Standalone Re-Parse With follows=None)"
    )
    ax3.grid(which="both", alpha=0.25)
    ax3.legend(fontsize=7.3, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave63_dxf_plans_and_builder_roundtrip.png", dpi=180)
    plt.close(fig)


def run_wave63() -> int:
    """Audit full 85-kiln R12 DXF, SVG/HTML build packets, and Builder round-trip fidelity."""
    paths = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
    print(
        f"Wave 63: auditing DXF/SVG/HTML/Builder round-trip across {len(paths)} specs...",
        flush=True,
    )
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for r in pool.map(_wave63_archive_worker, [str(p) for p in paths]):
            rows.append(r)

    presets = sorted({str(r["preset"]) for r in rows if r["preset"]})
    preset_rows: list[dict[str, Any]] = []
    for p in presets:
        sub = [r for r in rows if r["preset"] == p]
        ents = [float(r["dxf_total_entities"]) for r in sub if r["dxf_ok"]]
        hkbs = [float(r["html_kb"]) for r in sub if r["html_ok"]]
        all_errs = [
            float(r["vol_err_pct"])
            for r in sub
            if r["rt_parse_ok"] and r["vol_err_pct"] is not None
        ]
        s_errs = [
            float(r["vol_err_pct"])
            for r in sub
            if r["rt_parse_ok"] and int(r["n_chambers_orig"]) == 1 and r["vol_err_pct"] is not None
        ]
        preset_rows.append(
            {
                "preset": p,
                "kiln_count": len(sub),
                "dxf_pass": sum(1 for r in sub if r["dxf_ok"]),
                "svg_pass": sum(1 for r in sub if r["svg_ok"]),
                "html_pass": sum(1 for r in sub if r["html_ok"]),
                "rt_parse_pass": sum(1 for r in sub if r["rt_parse_ok"]),
                "mean_dxf_entities": round(float(np.mean(ents)), 1) if ents else 0.0,
                "mean_html_kb": round(float(np.mean(hkbs)), 1) if hkbs else 0.0,
                "median_rt_vol_err_pct": round(float(np.median(all_errs)), 2) if all_errs else None,
                "single_ch_median_rt_vol_err_pct": round(float(np.median(s_errs)), 2)
                if s_errs
                else None,
            }
        )

    _write_table(rows, "wave63_dxf_plans_builder_audit")
    _write_table(preset_rows, "wave63_builder_preset_summary")
    _plot_wave63(rows, preset_rows)
    _write_design_rules()

    n_tot = len(rows)
    dxf_pass = sum(1 for r in rows if r["dxf_ok"])
    svg_pass = sum(1 for r in rows if r["svg_ok"])
    html_pass = sum(1 for r in rows if r["html_ok"])
    rt_pass = sum(1 for r in rows if r["rt_parse_ok"])
    lines = [
        "## Wave 63 — Archive AutoCAD R12 DXF, SVG/HTML Plans & Form Builder Round-Trip Audit",
        "",
        f"- **Coverage:** `{n_tot}` archive/example specs in `examples/design2/*.yaml`.",
        f"- **Export Pass Rates:** DXF `{dxf_pass}/{n_tot}`, SVG `{svg_pass}/{n_tot}`,"
        f" HTML `{html_pass}/{n_tot}`, Builder standalone re-parse `{rt_pass}/{n_tot}`.",
        "- **Outputs:** `wave63_dxf_plans_builder_audit.csv/.json`,"
        " `wave63_builder_preset_summary.csv/.json`,"
        " `plots/wave63_dxf_plans_and_builder_roundtrip.png`.",
        "",
        "| Preset | Kilns | DXF Pass | SVG Pass | HTML Pass | RT Parse"
        " | Mean DXF Entities | Mean HTML (KB) | 1-Ch Median Vol Err (%) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for pr in preset_rows:
        err_s = (
            f"{pr['single_ch_median_rt_vol_err_pct']}"
            if pr["single_ch_median_rt_vol_err_pct"] is not None
            else "-"
        )
        lines.append(
            f"| `{pr['preset']}` | {pr['kiln_count']} | {pr['dxf_pass']} | {pr['svg_pass']}"
            f" | {pr['html_pass']} | {pr['rt_parse_pass']} | {pr['mean_dxf_entities']}"
            f" | {pr['mean_html_kb']} | {err_s} |"
        )
    _append_summary("<!-- START:WAVE63 -->", "\n".join(lines))
    print(
        f"Wave 63 complete: {n_tot} specs (DXF {dxf_pass}, SVG {svg_pass},"
        f" HTML {html_pass}, RT {rt_pass}) -> {OUT_DIR}"
    )
    return 0


def _wave64_multichamber_worker(args: tuple[str, float, float]) -> dict[str, Any]:
    kiln_id, overcoat_in, moisture = args
    changes = {
        "overcoat.thickness": f"{overcoat_in:.2f} in",
        "fire.moisture": f"{moisture:.4f}",
    }
    if kiln_id == "fujiwara-bizen" and overcoat_in > 4.0:
        # Keep the sliding flue damper slab clearing throat (12 in) + roof (9 in) + overcoat.
        changes["stack.damper_height"] = f"{23.0 + overcoat_in:.1f} in"
    kiln: Any = build.varied(
        RESOLVED_DIR / f"{kiln_id}.yaml",
        changes,
        basis="wave64",
    )
    heat_mod: Any = bizen_heat if kiln_id == "fujiwara-bizen" else climbing_heat
    fr = heat_mod.fire(kiln, loaded=True, paced=False, limit_hours=36.0)
    bgt = _run_firing_budget(fr)
    t_target_k = float(kiln.rating.temperature.kelvin())
    st = heat_mod.steady_loss(kiln, t_target_k)
    gp = heat_mod.gas_path(kiln, t_target_k)
    dry_kg = float(bgt["wood_burned_kg"] or 0.0)
    as_fired_kg = dry_kg / (1.0 - moisture)
    return {
        "kiln_id": kiln_id,
        "overcoat_in": round(overcoat_in, 2),
        "moisture": round(moisture, 4),
        "reached": bool(bgt["reached"]),
        "time_to_target_h": bgt["time_to_target_h"],
        "peak_chamber_C": bgt["peak_chamber_C"],
        "wood_burned_kg": round(dry_kg, 1),
        "as_fired_wood_kg": round(as_fired_kg, 1),
        "gross_energy_MJ": bgt["gross_energy_MJ"],
        "ware_efficiency_pct": bgt["ware_efficiency_pct"],
        "shell_loss_pct": bgt["shell_loss_pct"],
        "flue_loss_pct": bgt["flue_loss_pct"],
        "steady_shell_kW": round(float(st.total) / 1000.0, 2),
        "draft_drive_Pa": round(float(gp.lift), 2),
        "draft_loss_Pa": round(float(sum(leg.loss for leg in gp.legs)), 2),
        "flue_gas_kg_s": round(float(gp.gas), 4),
        "stack_exit_C": round(float(gp.top) - 273.15, 1),
    }


def _climbing_steel_members(g: climbing.ClimbingGeometry) -> tuple[steel.Member, ...]:
    """Mirror climbing buckstay + cross-tie angle layout cleanly from resolved geometry."""
    sec = steel.angle(g.angle_name)
    out_x = g.overall_width / 2
    stations: list[tuple[float, float, str]] = [
        (g.partition_y0[0], g.floors[0] + g.crowns[0] + g.arch_thickness + g.overcoat, "fb-1"),
        *[
            (
                g.partition_y0[p_idx],
                g.floors[p_idx] + g.crowns[p_idx] + g.arch_thickness + g.overcoat,
                f"{p_idx}-{p_idx + 1}",
            )
            for p_idx in range(1, g.n_chambers - 1)
        ],
        (g.brick_length_total - sec.leg, g.chimney_top_z + g.chimney_cap, "chimney"),
    ]
    members: list[steel.Member] = []
    for y_pos, z_top, label_s in stations[: g.buckstays_per_side]:
        members.append(
            steel.Member(
                f"buckstay L {label_s}", "buckstay", sec, (-out_x, y_pos, 0.0), "z", z_top, (-1, 1)
            )
        )
        members.append(
            steel.Member(
                f"buckstay R {label_s}", "buckstay", sec, (out_x, y_pos, 0.0), "z", z_top, (1, 1)
            )
        )
        members.append(
            steel.Member(
                f"cross-tie {label_s}",
                "tie",
                sec,
                (-out_x - sec.leg, y_pos, z_top),
                "x",
                2 * (out_x + sec.leg),
                (1, 1),
            )
        )
    return tuple(members)


def _resolved_steel_members_and_vol(
    kiln: Any,
) -> tuple[str, str, tuple[steel.Steel, ...], float] | None:
    if isinstance(kiln, (updraft_box.UpdraftBoxKiln, updraft_car.UpdraftCarKiln)):
        g = updraft_kinds.geometry(kiln)
        kind_s = "updraft-box" if isinstance(kiln, updraft_box.UpdraftBoxKiln) else "updraft-car"
        return kind_s, kiln.frame.corner.text(), updraft_kinds.all_steel(g), float(g.chamber_volume)
    if isinstance(kiln, fast_fire.FastFireKiln):
        g = fast_fire.FastFireGeometry.of(kiln)
        ang = kiln.frame.angle.text()
        return "fast-fire", ang, fast_fire.frame(g, steel.angle(ang)), float(g.chamber_volume)
    if isinstance(kiln, box_electric.BoxElectricKiln):
        g = box_electric.BoxElectricGeometry.of(kiln)
        return "box-electric", kiln.frame.angle.text(), g.frame_steel, float(g.chamber_volume)
    if isinstance(kiln, crossdraft.CrossdraftKiln):
        if kiln.frame is None:
            return None
        g = crossdraft.CrossdraftGeometry.of(kiln)
        return "crossdraft", kiln.frame.corner.text(), g.frame_steel, float(g.chamber_volume)
    if isinstance(kiln, climbing.ClimbingKiln):
        g = climbing.ClimbingGeometry.of(kiln)
        members = _climbing_steel_members(g)
        assert abs(steel.weight(members) - climbing.steel_weight(kiln)) < 1e-6
        return "climbing", kiln.frame.angle.text(), members, float(g.total_chamber_volume)
    return None


def _plot_wave64(
    mc_rows: list[dict[str, Any]],
    cat_rows: list[dict[str, Any]],
    sw_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.8), constrained_layout=True)

    kiln_styles = (
        ("bidai", "Kyoto Bidai (3-ch)", "#0284c7", "o"),
        ("kawaii", "Kyoto Kawaii (4-ch)", "#7c3aed", "s"),
        ("fujiwara-bizen", "Fujiwara Bizen (cross)", "#dc2626", "^"),
    )

    # 64A-Left: Overcoat thickness vs dry wood burned (left) & steady shell loss (right)
    ax1_r = ax1.twinx()
    for kid, lbl, col, mk in kiln_styles:
        sub = sorted(
            [r for r in mc_rows if r["kiln_id"] == kid and r["sweep_axis"] == "overcoat"],
            key=lambda r: float(r["overcoat_in"]),
        )
        xs = [float(r["overcoat_in"]) for r in sub]
        ys = [float(r["wood_burned_kg"]) for r in sub]
        ax1.plot(xs, ys, color=col, lw=2.1, label=lbl)
        for xi, yi, r_i in zip(xs, ys, sub, strict=True):
            ax1.scatter(
                [xi],
                [yi],
                facecolor=col if r_i["reached"] else "white",
                edgecolor=col,
                marker=mk,
                s=44,
                zorder=5,
            )
        ax1_r.plot(
            xs,
            [float(r["steady_shell_kW"]) for r in sub],
            color=col,
            linestyle="--",
            marker=mk,
            ms=4,
            lw=1.4,
            alpha=0.8,
        )
    ax1.set_ylim(1720.0, 4180.0)
    ax1_r.set_ylim(95.0, 325.0)
    ax1.set_xlabel("Clay-Straw Overcoat Thickness (in)")
    ax1.set_ylabel("Oven-Dry Wood Burned (kg, 36h cap, solid)")
    ax1_r.set_ylabel("Steady Cone 10 Shell Loss (kW, dashed)")
    ax1.set_title(
        "64A-Left: Multi-Chamber Overcoat Thermal Savings\n(Filled=Reached Cone 10, Hollow=36h Cap)"
    )
    ax1.grid(alpha=0.28)
    h1, l1 = ax1.get_legend_handles_labels()
    h_style = [
        Line2D([0], [0], color="#334155", lw=2.0, linestyle="-", label="Dry Wood (kg)"),
        Line2D([0], [0], color="#334155", lw=1.5, linestyle="--", label="Steady Loss (kW)"),
    ]
    ax1.legend(
        h1 + h_style,
        [*l1, "Dry Wood (kg)", "Steady Loss (kW)"],
        fontsize=7.2,
        loc="upper right",
        framealpha=0.92,
    )

    # 64A-Mid: Wood moisture vs as-fired vs dry wood mass
    for kid, lbl, col, mk in kiln_styles:
        sub = sorted(
            [r for r in mc_rows if r["kiln_id"] == kid and r["sweep_axis"] == "moisture"],
            key=lambda r: float(r["moisture"]),
        )
        xs = [100.0 * float(r["moisture"]) for r in sub]
        yw = [float(r["as_fired_wood_kg"]) for r in sub]
        yd = [float(r["wood_burned_kg"]) for r in sub]
        ax2.plot(xs, yw, color=col, lw=2.1, label=f"{lbl} (wet)")
        for xi, yi, r_i in zip(xs, yw, sub, strict=True):
            ax2.scatter(
                [xi],
                [yi],
                facecolor=col if r_i["reached"] else "white",
                edgecolor=col,
                marker=mk,
                s=44,
                zorder=5,
            )
        ax2.plot(
            xs,
            yd,
            color=col,
            linestyle="--",
            marker=mk,
            ms=4,
            lw=1.4,
            alpha=0.78,
        )
    ax2.set_xlabel("Wood Moisture Content (%, wet basis)")
    ax2.set_ylabel("Wood Consumed (kg, 36h cap)")
    ax2.set_title(
        "64A-Right: Wood Moisture Penalty (3 in Overcoat)\n(Solid=As-Fired Weight, Dashed=Oven-Dry)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="upper left", framealpha=0.92)

    # 64B-Right: Resolved Steel Catalog mass vs Chamber Volume
    fam_colors = {
        "updraft-box": "#ea580c",
        "updraft-car": "#ca8a04",
        "climbing": "#7c3aed",
        "fast-fire": "#16a34a",
        "crossdraft": "#dc2626",
        "box-electric": "#0284c7",
    }
    for fam, col in fam_colors.items():
        sub = [r for r in cat_rows if r["kind"] == fam]
        if not sub:
            continue
        ax3.scatter(
            [float(r["chamber_vol_m3"]) for r in sub],
            [float(r["total_weight_kg"]) for r in sub],
            color=col,
            s=54,
            alpha=0.88,
            edgecolor="white",
            linewidth=0.6,
            label=f"{fam} ({len(sub)})",
        )
    ann_offsets = {
        "olsen-kit-16": (10, -8),
        "olsen-50-patent": (10, -8),
        "olsen-kit-100": (10, 6),
        "kaneko-car": (-10, -14),
        "bidai": (10, 8),
        "kawaii": (-10, 10),
        "olsen-fast-fire": (10, 8),
        "electric-car-45": (10, -10),
    }
    for r in cat_rows:
        kid = str(r["kiln_id"])
        if kid in ann_offsets:
            dx, dy = ann_offsets[kid]
            ax3.annotate(
                kid,
                (float(r["chamber_vol_m3"]), float(r["total_weight_kg"])),
                xytext=(dx, dy),
                textcoords="offset points",
                ha="right" if dx < 0 else "left",
                fontsize=7.2,
                color="#0f172a",
                arrowprops={"arrowstyle": "-", "color": "#475569", "lw": 0.65},
            )
    ax3.set_xlabel("Interior Chamber Volume (m3)")
    ax3.set_ylabel("Resolved AISC Frame Steel Mass (kg)")
    ax3.set_title(
        f"64B: Resolved AISC Steel Mass Across {len(cat_rows)} Framed Kilns\n"
        f"(A36 Equal-Leg Angles: Up to {max(float(r['total_weight_kg']) for r in cat_rows):.0f} kg)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.2, loc="upper left", framealpha=0.92)
    _ = sw_rows  # tracked in CSV/JSON and Design Rule 60

    fig.savefig(PLOTS_DIR / "wave64_multichamber_physics_and_steel_budget.png", dpi=180)
    plt.close(fig)


def run_wave64() -> int:
    """Audit climbing/Bizen overcoat & moisture physics plus resolved steel frame budgets."""
    requested: list[tuple[str, str, float, float]] = []
    for kid, base_moist in (("bidai", 0.12), ("kawaii", 0.12), ("fujiwara-bizen", 0.16)):
        for ov_in in (0.5, 1.5, 3.0, 6.0, 9.0):
            requested.append((kid, "overcoat", ov_in, base_moist))
        for moist in (0.08, 0.12, 0.18, 0.25):
            requested.append((kid, "moisture", 3.0, moist))

    unique_jobs = sorted({(kid, round(ov, 2), round(m, 4)) for kid, _, ov, m in requested})
    print(
        f"Wave 64A: running {len(unique_jobs)} unique climbing & Bizen transient simulations...",
        flush=True,
    )
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    cache_mc: dict[tuple[str, float, float], dict[str, Any]] = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for job_key, res in zip(
            unique_jobs, pool.map(_wave64_multichamber_worker, unique_jobs), strict=True
        ):
            cache_mc[job_key] = res

    mc_rows: list[dict[str, Any]] = []
    for kid, axis, ov_in, moist in requested:
        base_row = cache_mc[(kid, round(ov_in, 2), round(moist, 4))]
        mc_rows.append({"sweep_axis": axis, **base_row})
    _write_table(mc_rows, "wave64_multichamber_overcoat_moisture")

    # 64B-1: Full resolved steel catalog (no B-rep solid building)
    cat_rows: list[dict[str, Any]] = []
    for p in sorted(RESOLVED_DIR.glob("*.yaml")):
        kiln_obj: Any = build.load(p)
        got = _resolved_steel_members_and_vol(kiln_obj)
        if got is None:
            continue
        kind_s, pri_ang, members, ch_vol = got
        tot_w = float(steel.weight(members))
        tot_len = sum(float(m.length) for m in members)
        posts_kg = sum(
            float(m.weight) for m in members if m.role in {"corner", "upright", "buckstay"}
        )
        ties_kg = sum(
            float(m.weight)
            for m in members
            if m.role in {"top tie", "bottom tie", "skewback brace", "tie", "top rail", "rail"}
        )
        floor_kg = sum(
            float(m.weight) for m in members if m.role in {"floor perimeter", "floor joist"}
        )
        door_kg = sum(float(m.weight) for m in members if m.role in {"door frame", "door brace"})
        cat_rows.append(
            {
                "kiln_id": p.stem,
                "kind": kind_s,
                "primary_angle": pri_ang,
                "member_count": len(members),
                "total_length_m": round(tot_len, 2),
                "total_weight_kg": round(tot_w, 1),
                "chamber_vol_m3": round(ch_vol, 3),
                "steel_kg_per_m3": round(tot_w / ch_vol, 1) if ch_vol > 0.0 else 0.0,
                "posts_buckstays_kg": round(posts_kg, 1),
                "ties_rails_kg": round(ties_kg, 1),
                "floor_kg": round(floor_kg, 1),
                "door_kg": round(door_kg, 1),
                "est_steel_usd": round(tot_w * 3.10, 0),
            }
        )

    # 64B-2: AISC equal-leg section upgrade sweep across 5 representative kilns
    aisc_sections = (
        ("L2x2x3/16", 2.0, 0.1875, 2.44),
        ("L2x2x1/4", 2.0, 0.25, 3.19),
        ("L2x2x3/8", 2.0, 0.375, 4.70),
        ("L2-1/2x2-1/2x1/4", 2.5, 0.25, 4.10),
        ("L3x3x3/16", 3.0, 0.1875, 3.71),
        ("L3x3x1/4", 3.0, 0.25, 4.90),
        ("L3x3x5/16", 3.0, 0.3125, 6.10),
        ("L3x3x3/8", 3.0, 0.375, 7.20),
        ("L4x4x1/4", 4.0, 0.25, 6.60),
        ("L4x4x5/16", 4.0, 0.3125, 8.20),
        ("L4x4x3/8", 4.0, 0.375, 9.80),
    )
    sw_rows: list[dict[str, Any]] = []
    car_keys: tuple[str, ...] = (
        "frame.corner",
        "frame.top_tie",
        "frame.bottom_tie",
        "frame.floor_perimeter",
        "frame.skewback_brace",
    )
    cross_keys: tuple[str, ...] = ("frame.corner", "frame.tie")
    for sw_id in (
        "olsen-50-car",
        "olsen-fast-fire",
        "example-electric-front-loader",
        "bidai",
        "pnw-hybrid-crossdraft",
    ):
        base_w: float | None = None
        for sec_name, leg_in, thk_in, lb_ft in aisc_sections:
            if sw_id == "olsen-50-car":
                chg: dict[str, str] = dict.fromkeys(car_keys, sec_name)
            elif sw_id == "pnw-hybrid-crossdraft":
                chg = dict.fromkeys(cross_keys, sec_name)
            else:
                chg = {"frame.angle": sec_name}
            k_var: Any = build.varied(RESOLVED_DIR / f"{sw_id}.yaml", chg, basis="wave64-steel")
            got = _resolved_steel_members_and_vol(k_var)
            assert got is not None
            kind_s, _, members, _ = got
            w_kg = float(steel.weight(members))
            if base_w is None:
                base_w = w_kg
            sw_rows.append(
                {
                    "kiln_id": sw_id,
                    "kind": kind_s,
                    "angle_name": sec_name,
                    "leg_in": leg_in,
                    "thickness_in": thk_in,
                    "lb_per_ft": lb_ft,
                    "member_count": len(members),
                    "total_weight_kg": round(w_kg, 1),
                    "weight_mult_vs_min": round(w_kg / base_w, 3) if base_w > 0.0 else 1.0,
                    "est_steel_usd": round(w_kg * 3.10, 0),
                }
            )

    _write_table(cat_rows, "wave64_resolved_steel_catalog")
    _write_table(sw_rows, "wave64_steel_angle_sweep")
    _plot_wave64(mc_rows, cat_rows, sw_rows)
    _write_design_rules()

    lines = [
        "## Wave 64 — Climbing & Bizen Overcoat/Moisture Physics + Resolved Steel Budgets",
        "",
        f"- **Evaluated:** `{len(mc_rows)}` multi-chamber transient runs (`bidai`, `kawaii`,"
        f" `fujiwara-bizen`) + `{len(cat_rows)}` framed resolved kilns"
        f" + `{len(sw_rows)}` AISC angle section variants.",
        "- **Outputs:** `wave64_multichamber_overcoat_moisture.csv/.json`,"
        " `wave64_resolved_steel_catalog.csv/.json`, `wave64_steel_angle_sweep.csv/.json`,"
        " `plots/wave64_multichamber_physics_and_steel_budget.png`.",
        "",
        "| Kiln | Axis | Overcoat (in) | Moisture | Time (h) | Dry Wood (kg)"
        " | As-Fired (kg) | Steady Loss (kW) | Lift (Pa) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in mc_rows:
        lines.append(
            f"| `{r['kiln_id']}` | `{r['sweep_axis']}` | {r['overcoat_in']} | {r['moisture']}"
            f" | {r['time_to_target_h']} | {r['wood_burned_kg']} | {r['as_fired_wood_kg']}"
            f" | {r['steady_shell_kW']} | {r['draft_drive_Pa']} |"
        )
    _append_summary("<!-- START:WAVE64 -->", "\n".join(lines))
    print(
        f"Wave 64 complete: {len(mc_rows)} mc + {len(cat_rows)} catalog"
        f" + {len(sw_rows)} angle -> {OUT_DIR}"
    )
    return 0


def _classify_choice_path(path_str: str) -> str:
    low = path_str.lower()
    if low.startswith("thermal."):
        return "thermal_equiv"
    if "material" in low:
        return "material"
    if any(tok in low for tok in ("thickness", ".walls.", ".floors.", "lining")):
        return "lining_thick"
    if "restraint" in low:
        return "restraint"
    if any(tok in low for tok in ("chimney", "stack")):
        return "chimney"
    if any(tok in low for tok in ("burner", "fuel", "supply", "element", "firing")):
        return "fuel_burner"
    if any(tok in low for tok in ("opening", "draft", "flue")):
        return "opening_draft"
    if any(tok in low for tok in ("roof", "chamber", "outline")):
        return "geometry_roof"
    return "other"


def _wave65_archive_worker(yaml_path_str: str) -> dict[str, Any]:
    path = Path(yaml_path_str)
    file_stem = path.stem
    row: dict[str, Any] = {
        "file_stem": file_stem,
        "kiln_id": file_stem,
        "name": file_stem,
        "mode": "",
        "fact_count": 0,
        "question_count": 0,
        "not_modelled_count": 0,
        "cons_count": 0,
        "prov_count": 0,
        "ref_count": 0,
        "user_prob_count": 0,
        "raw_statics_ok": False,
        "res_statics_ok": False,
        "raw_heat_ok": False,
        "res_heat_ok": False,
        "raw_both_ok": False,
        "res_both_ok": False,
        "raw_missing_n": 0,
        "res_missing_n": 0,
        "choice_count": 0,
        "cat_material": 0,
        "cat_lining_thick": 0,
        "cat_geometry_roof": 0,
        "cat_restraint": 0,
        "cat_fuel_burner": 0,
        "cat_opening_draft": 0,
        "cat_chimney": 0,
        "cat_thermal_equiv": 0,
        "cat_other": 0,
        "error": None,
    }
    try:
        d = design2_load(path)
        sp = from_design(d)
        row["kiln_id"] = sp.id
        row["name"] = sp.name
        row["mode"] = d.mode
        row["fact_count"] = len(design2_facts(d))
        row["question_count"] = len(d.questions)
        row["not_modelled_count"] = len(d.not_modelled)
        row["cons_count"] = len(consistency_problems(d))
        if d.mode == "reference":
            row["prov_count"] = len(provenance_problems(d))
            row["ref_count"] = len(design2_reference_problems(d))
        else:
            row["user_prob_count"] = len(d.problems)

        rep_raw = design_spec(sp, run_firing=False, resolve=False)
        rep_res = design_spec(sp, run_firing=False, resolve=True)
        raw_st = rep_raw.statics is not None and rep_raw.statics.all_stand is not None
        res_st = rep_res.statics is not None and rep_res.statics.all_stand is not None
        raw_ht = rep_raw.heat is not None and len(rep_raw.heat.numbers) > 0
        res_ht = rep_res.heat is not None and len(rep_res.heat.numbers) > 0

        row["raw_statics_ok"] = raw_st
        row["res_statics_ok"] = res_st
        row["raw_heat_ok"] = raw_ht
        row["res_heat_ok"] = res_ht
        row["raw_both_ok"] = raw_st and raw_ht
        row["res_both_ok"] = res_st and res_ht
        row["raw_missing_n"] = len(rep_raw.missing)
        row["res_missing_n"] = len(rep_res.missing)
        row["choice_count"] = len(rep_res.choices)

        for ch in rep_res.choices:
            bucket = _classify_choice_path(str(ch.get("path", "")))
            key = f"cat_{bucket}"
            row[key] = int(row[key]) + 1
    except Exception as exc:
        row["error"] = str(exc)
    return row


def _plot_wave65(
    rows: list[dict[str, Any]],
    cat_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.8), constrained_layout=True)

    # 65A-Left: Coverage lift Raw vs Explicit Resolved
    n_tot = len(rows)
    metrics = (
        ("Statics\nSolved", "raw_statics_ok", "res_statics_ok"),
        ("Heat\nModelled", "raw_heat_ok", "res_heat_ok"),
        ("Both\nSolved", "raw_both_ok", "res_both_ok"),
        ("Zero\nMissing", "raw_zero", "res_zero"),
    )
    raw_vals: list[int] = []
    res_vals: list[int] = []
    for _, rk, sk in metrics:
        if rk == "raw_zero":
            raw_vals.append(sum(1 for r in rows if int(r["raw_missing_n"]) == 0))
            res_vals.append(sum(1 for r in rows if int(r["res_missing_n"]) == 0))
        else:
            raw_vals.append(sum(1 for r in rows if r[rk]))
            res_vals.append(sum(1 for r in rows if r[sk]))

    x_m = np.arange(len(metrics))
    w_m = 0.36
    ax1.bar(
        x_m - w_m / 2,
        raw_vals,
        width=w_m,
        color="#64748b",
        label="Strict Raw (resolve=False)",
    )
    ax1.bar(
        x_m + w_m / 2,
        res_vals,
        width=w_m,
        color="#0284c7",
        label="Explicit Resolved (resolve=True)",
    )
    ax1.set_ylim(0.0, max(n_tot, 10) * 1.18)
    for xi, rv, sv in zip(x_m, raw_vals, res_vals, strict=True):
        ax1.text(
            xi - w_m / 2, rv + 1.5, f"{rv}", ha="center", va="bottom", fontsize=8.0, color="#334155"
        )
        ax1.text(
            xi + w_m / 2,
            sv + 1.5,
            f"{sv}",
            ha="center",
            va="bottom",
            fontsize=8.0,
            color="#0369a1",
            fontweight="bold",
        )
    ax1.set_xticks(x_m)
    ax1.set_xticklabels([m[0] for m in metrics], fontsize=8.2)
    ax1.set_ylabel(f"Archive Specs Passing (out of {n_tot})")
    ax1.set_title(
        "65A-Left: v2.resolve Coverage Lift Across Archive\n"
        "(Strict Honest Raw vs Explicit Gap-Fill)"
    )
    ax1.grid(axis="y", alpha=0.28)
    ax1.legend(fontsize=7.6, loc="upper right", framealpha=0.92)

    # 65A-Mid: Total ResolvedChoice categories horizontal bars
    ordered = sorted(cat_rows, key=lambda r: int(r["total_choices"]))
    y_c = np.arange(len(ordered))
    vals_c = [int(r["total_choices"]) for r in ordered]
    shares_c = [float(r["share_pct"]) for r in ordered]
    lbls_c = [str(r["category"]).replace("_", " ") for r in ordered]
    ax2.barh(y_c, vals_c, height=0.64, color="#ea580c", alpha=0.88)
    xmax2 = max(vals_c, default=100) * 1.24
    ax2.set_xlim(0.0, xmax2)
    for yi, vc, sc in zip(y_c, vals_c, shares_c, strict=True):
        ax2.text(
            vc + 0.015 * xmax2,
            yi,
            f"{vc} ({sc:.1f}%)",
            va="center",
            ha="left",
            fontsize=7.6,
            color="#0f172a",
        )
    ax2.set_yticks(y_c)
    ax2.set_yticklabels(lbls_c, fontsize=8.0)
    ax2.set_xlabel("Total Explicit ResolvedChoice Decisions Across 85 Kilns")
    ax2.set_title(
        f"65A-Right: What Unprinted Archive Gaps Get Resolved\n"
        f"(Total={sum(vals_c)} Provenance-Tracked Decisions)"
    )
    ax2.grid(axis="x", alpha=0.28)

    # 65B-Right: Sourced Fact Count vs Choice Count by design2 mode
    for mode_s, col, mk, lbl in (
        ("reference", "#059669", "o", "reference"),
        ("user", "#7c3aed", "s", "user"),
    ):
        sub = [r for r in rows if r["mode"] == mode_s]
        if not sub:
            continue
        ax3.scatter(
            [int(r["fact_count"]) for r in sub],
            [int(r["choice_count"]) for r in sub],
            color=col,
            marker=mk,
            s=46,
            alpha=0.84,
            edgecolor="white",
            linewidth=0.5,
            label=f"{lbl} ({len(sub)})",
        )
    top_ch = max(rows, key=lambda r: int(r["choice_count"]))
    top_fc = max(rows, key=lambda r: int(r["fact_count"]))
    ann_ids: dict[str, tuple[int, int]] = {
        "bidai": (8, 8),
        "kawaii": (8, -12),
        "fujiwara-bizen": (-10, 10),
        str(top_ch["file_stem"]): (-12, -10),
        str(top_fc["file_stem"]): (-12, 8),
    }
    seen_p: set[str] = set()
    for r in rows:
        st_name = str(r["file_stem"])
        if st_name in ann_ids and st_name not in seen_p:
            seen_p.add(st_name)
            dx, dy = ann_ids[st_name]
            ax3.annotate(
                st_name,
                (int(r["fact_count"]), int(r["choice_count"])),
                xytext=(dx, dy),
                textcoords="offset points",
                ha="right" if dx < 0 else "left",
                fontsize=7.3,
                color="#0f172a",
                arrowprops={"arrowstyle": "-", "color": "#475569", "lw": 0.65},
            )
    c_tot = sum(int(r["cons_count"]) for r in rows)
    p_tot = sum(int(r["prov_count"]) for r in rows)
    r_tot = sum(int(r["ref_count"]) for r in rows)
    ax3.text(
        0.96,
        0.05,
        f"Consistency defects: {c_tot}\nProvenance defects: {p_tot}\nRef-mode defects: {r_tot}",
        transform=ax3.transAxes,
        ha="right",
        va="bottom",
        fontsize=7.8,
        bbox={"boxstyle": "round,pad=0.35", "fc": "white", "ec": "#94a3b8", "alpha": 0.92},
    )
    ax3.set_xlabel("Sourced Facts Extracted from Book / Record")
    ax3.set_ylabel("Explicit Gap-Fill Choices Needed by Engine")
    ax3.set_title(
        "65B: Book-Fact Completeness vs Engine Resolution Load\n(ADR-0018 Integrity Audit)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.6, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave65_resolve_lift_and_provenance_audit.png", dpi=180)
    plt.close(fig)


def run_wave65() -> int:
    """Audit full-archive v2.resolve coverage lift and ADR-0018 consistency/provenance."""
    paths = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
    print(
        f"Wave 65: auditing resolve_spec lift & design2 integrity on {len(paths)} specs...",
        flush=True,
    )
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for r in pool.map(_wave65_archive_worker, [str(p) for p in paths]):
            rows.append(r)

    cats = (
        "material",
        "lining_thick",
        "geometry_roof",
        "restraint",
        "fuel_burner",
        "opening_draft",
        "chimney",
        "thermal_equiv",
        "other",
    )
    grand_ch = sum(int(r["choice_count"]) for r in rows)
    cat_rows: list[dict[str, Any]] = []
    for c_name in cats:
        tot_c = sum(int(r[f"cat_{c_name}"]) for r in rows)
        cat_rows.append(
            {
                "category": c_name,
                "total_choices": tot_c,
                "share_pct": round(100.0 * tot_c / grand_ch, 2) if grand_ch > 0 else 0.0,
                "kilns_affected": sum(1 for r in rows if int(r[f"cat_{c_name}"]) > 0),
            }
        )

    _write_table(rows, "wave65_resolve_and_provenance_audit")
    _write_table(cat_rows, "wave65_choice_categories")
    _plot_wave65(rows, cat_rows)
    _write_design_rules()

    n_tot = len(rows)
    n_ref = sum(1 for r in rows if r["mode"] == "reference")
    n_usr = sum(1 for r in rows if r["mode"] == "user")
    rs0 = sum(1 for r in rows if r["raw_statics_ok"])
    rs1 = sum(1 for r in rows if r["res_statics_ok"])
    rh0 = sum(1 for r in rows if r["raw_heat_ok"])
    rh1 = sum(1 for r in rows if r["res_heat_ok"])
    c_def = sum(int(r["cons_count"]) for r in rows)
    p_def = sum(int(r["prov_count"]) for r in rows)
    r_def = sum(int(r["ref_count"]) for r in rows)
    lines = [
        "## Wave 65 — Archive Explicit Resolution Lift & Record Integrity (`design2`)",
        "",
        f"- **Evaluated:** `{n_tot}` archive specs (`reference`={n_ref}, `user`={n_usr}).",
        f"- **Statics Solved:** `{rs0}/{n_tot}` raw -> `{rs1}/{n_tot}` resolved.",
        f"- **Heat Modelled:** `{rh0}/{n_tot}` raw -> `{rh1}/{n_tot}` resolved.",
        f"- **Choices:** `{grand_ch}` | **Consistency/Prov/Ref Defects:**"
        f" `{c_def}/{p_def}/{r_def}`.",
        "- **Outputs:** `wave65_resolve_and_provenance_audit.csv/.json`,"
        " `wave65_choice_categories.csv/.json`,"
        " `plots/wave65_resolve_lift_and_provenance_audit.png`.",
        "",
        "| Choice Category | Total Choices | Share (%) | Kilns Affected |",
        "|---|---:|---:|---:|",
    ]
    for cr in sorted(cat_rows, key=lambda r: -int(r["total_choices"])):
        lines.append(
            f"| `{cr['category']}` | {cr['total_choices']}"
            f" | {cr['share_pct']} | {cr['kilns_affected']} |"
        )
    _append_summary("<!-- START:WAVE65 -->", "\n".join(lines))
    print(f"Wave 65 complete: {n_tot} specs, {grand_ch} choices -> {OUT_DIR}")
    return 0


def _plot_wave66(
    alloy_rows: list[dict[str, Any]],
    gauge_rows: list[dict[str, Any]],
    updraft_cat: list[dict[str, Any]],
    flue_sweep: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.8), constrained_layout=True)

    # 66A-Left: Library alloy surface load vs AWG gauge (240V, 3.0 kW; 1285C FeCrAl, 1150C NiCr)
    alloy_specs = (
        ("kanthal-a1", 1285.0, "Kanthal A-1 (1285C)", "#dc2626", "o"),
        ("kanthal-apm", 1285.0, "Kanthal APM (1285C)", "#ea580c", "s"),
        ("kanthal-af", 1285.0, "Kanthal AF (1285C)", "#ca8a04", "^"),
        ("kanthal-d", 1285.0, "Kanthal D (1285C)", "#0284c7", "D"),
        ("nikrothal-80", 1150.0, "Nikrothal 80 (1150C)", "#7c3aed", "v"),
    )
    ax1.axhspan(5.0, 9.0, color="#16a34a", alpha=0.14, label="Olsen Normal (5-9 W/in2)")
    ax1.axhline(17.5, color="#991b1b", linestyle="--", lw=1.3, label="Krueger Max (17.5 W/in2)")
    for a_id, t_c, lbl, col, mk in alloy_specs:
        sub = sorted(
            [
                r
                for r in alloy_rows
                if r["alloy_id"] == a_id and abs(float(r["temp_C"]) - t_c) < 1.0
            ],
            key=lambda r: int(r["awg"]),
        )
        ax1.plot(
            [int(r["awg"]) for r in sub],
            [float(r["surface_load_w_in2"]) for r in sub],
            color=col,
            marker=mk,
            ms=4.8,
            lw=1.9,
            label=lbl,
        )
    ax1.set_yscale("log")
    ax1.set_xlabel("Wire Size (AWG)")
    ax1.set_ylabel("Surface Loading (W/in2, 240V 3.0 kW/elem, log)")
    ax1.set_title("66A-Left: Element Alloy Surface Loading vs AWG\n(240 V, 3.0 kW Single Element)")
    ax1.grid(which="both", alpha=0.25)
    ax1.legend(fontsize=7.1, loc="upper left", framealpha=0.92)

    # 66A-Mid: Live electric kilns AWG gauge sensitivity (pitch ratio + feasibility)
    kiln_styles = (
        ("skutt-km-1227-3", "Skutt KM-1227-3 (11.5kW)", "#0284c7", "o"),
        ("example-electric-front-loader", "Box Electric 7ft3 (12kW)", "#ea580c", "s"),
        ("electric-car-45", "Car Electric 45ft3 (64.8kW)", "#7c3aed", "^"),
    )
    ax2.axhspan(2.0, 4.0, color="#16a34a", alpha=0.14, label="Kanthal Pitch Band (2-4x wire)")
    for kid, lbl, col, mk in kiln_styles:
        sub = sorted(
            [
                r
                for r in gauge_rows
                if r["kiln_id"] == kid and r["feasible"] and r["pitch_ratio"] is not None
            ],
            key=lambda r: int(r["awg"]),
        )
        if not sub:
            continue
        xs = [int(r["awg"]) for r in sub]
        ys = [float(r["pitch_ratio"]) for r in sub]
        ax2.plot(xs, ys, color=col, marker=mk, lw=2.1, label=lbl)
        for xi, yi, r_i in zip(xs, ys, sub, strict=True):
            if int(xi) in (10, 12, 14) and yi <= 8.4:
                dy_off = -12 if (kid == "skutt-km-1227-3" and int(xi) == 10) else 7
                dx_off = -8 if int(xi) == 14 else 0
                ax2.annotate(
                    f"{float(r_i['surface_load_w_in2']):.1f}W",
                    (xi, yi),
                    xytext=(dx_off, dy_off),
                    textcoords="offset points",
                    ha="right" if dx_off < 0 else "center",
                    fontsize=7.0,
                    color=col,
                )
    ax2.set_ylim(0.5, 9.2)
    ax2.set_xlim(8.6, 14.35)
    ax2.set_xlabel("Element Wire Gauge (AWG)")
    ax2.set_ylabel("Installed Coil Stretch Pitch Ratio (pitch / d_wire)")
    ax2.set_title(
        "66A-Right: Live Kiln Coil Stretch Ratio vs AWG\n(Annotated with Surface Load W/in2)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="upper left", framealpha=0.92)

    # 66B-Right: Updraft flue exit/inlet area ratio vs passive draft surplus (1285 C)
    ax3.axvspan(
        1.20, 1.40, color="#0284c7", alpha=0.12, label="Olsen p.174 Large-Kiln Rule (1.2-1.4x)"
    )
    ax3.axhline(
        0.0, color="#334155", linestyle="--", lw=1.2, label="Zero Blowback Threshold (0 Pa)"
    )
    for kid, lbl, col, mk in (
        ("olsen-kit-16", "Olsen Kit 16 ft3", "#059669", "o"),
        ("olsen-50-patent", "Olsen 50 ft3 Patent", "#ea580c", "s"),
        ("olsen-kit-100", "Olsen Kit 100 ft3", "#dc2626", "^"),
    ):
        sub = sorted(
            [r for r in flue_sweep if r["kiln_id"] == kid and r["feasible"]],
            key=lambda r: float(r["target_ratio"]),
        )
        ax3.plot(
            [float(r["actual_ratio"]) for r in sub],
            [float(r["surplus_Pa"]) for r in sub],
            color=col,
            marker=mk,
            ms=4.5,
            lw=2.0,
            label=lbl,
        )
    ax3.scatter(
        [float(r["exit_to_inlet_ratio"]) for r in updraft_cat],
        [float(r["surplus_Pa"]) for r in updraft_cat],
        color="#0f172a",
        marker="D",
        s=34,
        zorder=6,
        label=f"As-Designed Catalog ({len(updraft_cat)} kilns)",
    )
    ax3.set_ylim(-65.0, 14.0)
    ax3.set_xlabel("Exit Flue / Burner Inlet Area Ratio")
    ax3.set_ylabel("Passive Cone 10 Draft Surplus (Pa)")
    ax3.set_title(
        "66B: Olsen Updraft Flue Sizing vs Passive Draft\n(Negative Surplus = Floor Blowback Risk)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.0, loc="lower right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave66_elements_and_updraft_hydraulics.png", dpi=180)
    plt.close(fig)


def run_wave66() -> int:
    """Audit electric alloy/AWG design envelopes and Olsen updraft flue-to-inlet hydraulics."""
    # 66A-1: 5 library alloys x AWG 8..16 at 240V, 3.0 kW
    alloy_rows: list[dict[str, Any]] = []
    for a_id in ("kanthal-a1", "kanthal-apm", "kanthal-af", "kanthal-d", "nikrothal-80"):
        a = library.alloy(a_id)
        rho_kg_m3 = si(parse_quantity(a.density, "[mass] / [length] ** 3"), "kg/m**3")
        temps = (1000.0, 1150.0) if a_id == "nikrothal-80" else (1000.0, 1150.0, 1285.0)
        for t_c in temps:
            for awg in range(8, 17):
                d_m = si(library.awg_diameter(awg), "m")
                w = elements.wire(a, 3000.0, 240.0, d_m, t_c + 273.15)
                surf_w_in2 = w.surface_load * (IN_TO_M**2)
                mass_kg = (math.pi / 4.0) * (d_m**2) * w.length * rho_kg_m3
                alloy_rows.append(
                    {
                        "alloy_id": a_id,
                        "temp_C": t_c,
                        "awg": awg,
                        "wire_mm": round(d_m * 1000.0, 3),
                        "wire_length_m": round(w.length, 3),
                        "wire_mass_kg": round(mass_kg, 4),
                        "hot_ohm": round(w.resistance_hot, 3),
                        "cold_ohm": round(w.resistance_cold, 3),
                        "ct_factor": round(w.factor, 4),
                        "surface_load_w_in2": round(surf_w_in2, 2),
                        "groove_mm": round(elements.GROOVE_OVER_COIL * 5.5 * d_m * 1000.0, 2),
                        "within_krueger": surf_w_in2 <= elements.MAX_SURFACE_LOAD,
                        "within_olsen_norm": 5.0 <= surf_w_in2 <= 9.0,
                        "within_kanthal_mm": 2.0 <= d_m * 1000.0 <= 5.0,
                    }
                )

    # 66A-2: Live resolved electric kilns AWG sweep
    gauge_rows: list[dict[str, Any]] = []
    for kid in ("skutt-km-1227-3", "example-electric-front-loader", "electric-car-45"):
        for awg in range(9, 15):
            k_var: Any = build.varied(
                RESOLVED_DIR / f"{kid}.yaml",
                {"elements.wire_gauge": str(awg)},
                basis="wave66-awg",
            )
            try:
                if kid == "skutt-km-1227-3":
                    ed = elements.design(k_var, round_electric.Geometry.of(k_var))
                    groove_m = float(ed.groove_length)
                    wire_m = float(ed.wire_length)
                    hot_r = float(ed.resistance_hot)
                    cold_r = float(ed.resistance_cold)
                    s_load = float(ed.surface_load_w_in2)
                    p_ratio = float(ed.pitch_ratio)
                else:
                    bd_el = box_electric_heat.design_elements(k_var)
                    groove_m = float(bd_el.groove_run_m)
                    wire_m = float(bd_el.wire_length_m)
                    hot_r = float(bd_el.resistance_hot_ohm)
                    cold_r = float(bd_el.resistance_cold_ohm)
                    s_load = float(bd_el.surface_load_w_in2)
                    p_ratio = float(bd_el.pitch_ratio)
                gauge_rows.append(
                    {
                        "kiln_id": kid,
                        "awg": awg,
                        "feasible": True,
                        "wire_length_m": round(wire_m, 2),
                        "groove_run_m": round(groove_m, 2),
                        "surface_load_w_in2": round(s_load, 2),
                        "pitch_ratio": round(p_ratio, 2),
                        "hot_ohm": round(hot_r, 3),
                        "cold_ohm": round(cold_r, 3),
                        "inrush_mult": round(hot_r / cold_r, 4) if cold_r > 0.0 else None,
                        "error": None,
                    }
                )
            except ValueError as exc:
                gauge_rows.append(
                    {
                        "kiln_id": kid,
                        "awg": awg,
                        "feasible": False,
                        "wire_length_m": None,
                        "groove_run_m": None,
                        "surface_load_w_in2": None,
                        "pitch_ratio": None,
                        "hot_ohm": None,
                        "cold_ohm": None,
                        "inrush_mult": None,
                        "error": str(exc),
                    }
                )

    # 66B-1: All 10 resolved Olsen updraft kilns catalog audit
    updraft_cat: list[dict[str, Any]] = []
    for p in sorted(RESOLVED_DIR.glob("*.yaml")):
        k_obj: Any = build.load(p)
        if not isinstance(k_obj, (updraft_box.UpdraftBoxKiln, updraft_car.UpdraftCarKiln)):
            continue
        g = updraft_kinds.geometry(k_obj)
        gp = updraft_path.gas_path(k_obj, 1558.15)
        st = updraft_heat.steady_loss(k_obj, 1558.15)
        in_m2 = 2 * g.per_side * math.pi * (g.port_diameter / 2.0) ** 2
        ex_m2 = g.flues * g.flue_width * g.flue_length
        stack_ft3 = (g.setting_width * g.setting_depth * g.setting_height) / FT3_M3
        updraft_cat.append(
            {
                "kiln_id": p.stem,
                "kind": "updraft-box"
                if isinstance(k_obj, updraft_box.UpdraftBoxKiln)
                else "updraft-car",
                "chamber_ft3": round(float(g.chamber_volume) / FT3_M3, 1),
                "stacking_ft3": round(stack_ft3, 1),
                "inlet_area_in2": round(in_m2 / (IN_TO_M**2), 1),
                "exit_area_in2": round(ex_m2 / (IN_TO_M**2), 1),
                "exit_to_inlet_ratio": round(ex_m2 / in_m2, 3),
                "surplus_Pa": round(float(gp.surplus), 2),
                "open_air_ratio": round(float(gp.open_air_ratio), 3),
                "carried_frac": round(float(gp.carried), 3),
                "clearance_vel_m_s": round(float(gp.clearance_velocity), 3),
                "residence_s": round(float(gp.residence), 3),
                "steady_loss_kW": round(float(st.total) / 1000.0, 2),
            }
        )

    # 66B-2: Exit/Inlet area ratio sweep (0.60x..1.90x) on 3 hero updrafts
    flue_sweep: list[dict[str, Any]] = []
    for kid in ("olsen-kit-16", "olsen-50-patent", "olsen-kit-100"):
        k0: Any = build.load(RESOLVED_DIR / f"{kid}.yaml")
        g0 = updraft_kinds.geometry(k0)
        in_m2 = 2 * g0.per_side * math.pi * (g0.port_diameter / 2.0) ** 2
        for ratio in (0.60, 0.75, 0.90, 1.00, 1.15, 1.30, 1.45, 1.60, 1.75, 1.90):
            flue_len_in = (ratio * in_m2 / (g0.flues * g0.flue_width)) / IN_TO_M
            try:
                kv: Any = build.varied(
                    RESOLVED_DIR / f"{kid}.yaml",
                    {"flues.length": f"{flue_len_in:.3f} in"},
                    basis="wave66-flue",
                )
                gv = updraft_kinds.geometry(kv)
                gp = updraft_path.gas_path(kv, 1558.15)
                ex_m2 = gv.flues * gv.flue_width * gv.flue_length
                flue_vel = gp.leg(updraft_path.FLUES).velocity
                flue_sweep.append(
                    {
                        "kiln_id": kid,
                        "target_ratio": ratio,
                        "actual_ratio": round(ex_m2 / in_m2, 3),
                        "flue_length_in": round(flue_len_in, 2),
                        "feasible": True,
                        "surplus_Pa": round(float(gp.surplus), 2),
                        "open_air_ratio": round(float(gp.open_air_ratio), 3),
                        "carried_frac": round(float(gp.carried), 3),
                        "flue_vel_m_s": round(float(flue_vel), 3),
                        "clearance_vel_m_s": round(float(gp.clearance_velocity), 3),
                        "error": None,
                    }
                )
            except ValueError as exc:
                flue_sweep.append(
                    {
                        "kiln_id": kid,
                        "target_ratio": ratio,
                        "actual_ratio": None,
                        "flue_length_in": round(flue_len_in, 2),
                        "feasible": False,
                        "surplus_Pa": None,
                        "open_air_ratio": None,
                        "carried_frac": None,
                        "flue_vel_m_s": None,
                        "clearance_vel_m_s": None,
                        "error": str(exc),
                    }
                )

    _write_table(alloy_rows, "wave66_electric_alloy_envelope")
    _write_table(gauge_rows, "wave66_electric_kiln_gauge_sweep")
    _write_table(updraft_cat, "wave66_updraft_catalog_hydraulics")
    _write_table(flue_sweep, "wave66_updraft_flue_ratio_sweep")
    _plot_wave66(alloy_rows, gauge_rows, updraft_cat, flue_sweep)
    _write_design_rules()

    lines = [
        "## Wave 66 — Electric Heating Alloy Envelopes & Olsen Updraft Hydraulic Scaling",
        "",
        f"- **Evaluated:** `{len(alloy_rows)}` alloy×AWG wire points"
        f" + `{len(gauge_rows)}` live kiln gauge sweeps + `{len(updraft_cat)}`"
        f" updraft audits + `{len(flue_sweep)}` flue-ratio variants.",
        "- **Outputs:** `wave66_electric_alloy_envelope.csv/.json`,"
        " `wave66_electric_kiln_gauge_sweep.csv/.json`,"
        " `wave66_updraft_catalog_hydraulics.csv/.json`,"
        " `wave66_updraft_flue_ratio_sweep.csv/.json`,"
        " `plots/wave66_elements_and_updraft_hydraulics.png`.",
        "",
        "| Updraft Kiln | Stack (ft3) | Inlet (in2) | Exit (in2) | Ratio"
        " | Surplus (Pa) | Open Air | Carried | Steady (kW) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for u in updraft_cat:
        lines.append(
            f"| `{u['kiln_id']}` | {u['stacking_ft3']} | {u['inlet_area_in2']}"
            f" | {u['exit_area_in2']} | {u['exit_to_inlet_ratio']} | {u['surplus_Pa']}"
            f" | {u['open_air_ratio']} | {u['carried_frac']} | {u['steady_loss_kW']} |"
        )
    _append_summary("<!-- START:WAVE66 -->", "\n".join(lines))
    print(
        f"Wave 66 complete: {len(alloy_rows)} alloy + {len(gauge_rows)} gauge"
        f" + {len(updraft_cat)} cat + {len(flue_sweep)} flue -> {OUT_DIR}"
    )
    return 0


def _with_site_elevation(sp: KilnSpec, elev_m: float, chim_mult: float = 1.0) -> KilnSpec:
    site0 = sp.site
    amb_band = (
        site0.ambient
        if site0 is not None and site0.ambient is not None
        else Band(lo=294.15, hi=294.15, nominal=294.15)
    )
    new_site = SiteSpec(
        ambient=amb_band,
        coldest=site0.coldest if site0 is not None else None,
        elevation=Band(lo=elev_m, hi=elev_m, nominal=elev_m),
        wood_species=site0.wood_species if site0 is not None else None,
        wood_moisture=site0.wood_moisture if site0 is not None else None,
        wood_moisture_basis=site0.wood_moisture_basis if site0 is not None else None,
        wood_heating_value=site0.wood_heating_value if site0 is not None else None,
        wood_heating_value_basis=site0.wood_heating_value_basis if site0 is not None else None,
        wood_library=site0.wood_library if site0 is not None else None,
    )
    if abs(chim_mult - 1.0) < 1e-9 or not sp.chimneys:
        return replace(sp, site=new_site)
    ch0 = sp.chimneys[0]
    h0 = (
        float(ch0.height.nominal if ch0.height.nominal is not None else ch0.height.point)
        if ch0.height is not None
        else 3.0
    )
    nh = h0 * chim_mult
    new_ch = replace(ch0, height=Band(lo=nh, hi=nh, nominal=nh))
    return replace(sp, site=new_site, chimneys=(new_ch, *sp.chimneys[1:]))


def _plot_wave67(
    alt_rows: list[dict[str, Any]],
    gas_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.8), constrained_layout=True)

    # 67A: Altitude derating (% sea-level flow, left) + Required Chimney Mult (right)
    alt_styles = (
        ("fast-fire", "Olsen Fast-Fire (Wood)", "#ea580c", "o"),
        ("groundhog-basic", "Groundhog Basic (Wood)", "#059669", "s"),
        ("kahler-salt", "Kahler Salt (Gas)", "#0284c7", "^"),
    )
    ax1_r = ax1.twinx()
    for e_ft, c_lbl in ((5280, "Denver"), (7200, "Santa Fe"), (10000, "Leadville")):
        ax1.axvline(e_ft, color="#94a3b8", linestyle=":", lw=1.0)
        ax1.text(
            e_ft - 120,
            66.5,
            c_lbl,
            rotation=90,
            va="bottom",
            ha="right",
            fontsize=7.0,
            color="#475569",
        )

    for kid, lbl, col, mk in alt_styles:
        sub = sorted(
            [r for r in alt_rows if r["kiln_id"] == kid],
            key=lambda r: float(r["elev_ft"]),
        )
        xs = [float(r["elev_ft"]) for r in sub]
        ax1.plot(
            xs, [float(r["flow_pct_sea"]) for r in sub], color=col, marker=mk, lw=2.0, label=lbl
        )
        m_xs = [float(r["elev_ft"]) for r in sub if r["req_chimney_mult"] is not None]
        m_ys = [float(r["req_chimney_mult"]) for r in sub if r["req_chimney_mult"] is not None]
        ax1_r.plot(m_xs, m_ys, color=col, linestyle="--", marker=mk, ms=4, lw=1.4, alpha=0.82)

    ax1.set_ylim(64.0, 104.0)
    ax1_r.set_ylim(0.95, 1.95)
    ax1.set_xlabel("Site Elevation Above Sea Level (ft)")
    ax1.set_ylabel("Passive Draft Mass Flow (% Sea Level, solid)")
    ax1_r.set_ylabel("Chimney Height Mult for 100% Flow (dashed)")
    ax1.set_title(
        "67A: High-Altitude Barometric Draft Derating\n(1285 C Chamber, Solid=Flow %, Dashed=H_req)"
    )
    ax1.grid(alpha=0.28)
    h1, l1 = ax1.get_legend_handles_labels()
    h_st = [
        Line2D([0], [0], color="#334155", lw=2.0, linestyle="-", label="Flow % (solid)"),
        Line2D([0], [0], color="#334155", lw=1.4, linestyle="--", label="H_req / H_0 (dashed)"),
    ]
    ax1.legend(
        h1 + h_st,
        [*l1, "Flow % (solid)", "H_req / H_0 (dashed)"],
        fontsize=7.0,
        loc="lower left",
        framealpha=0.92,
    )

    # 67B-Mid: Resolved Gas Kiln Chimney Height vs Cone 10 Draft Surplus
    gas_styles = (
        ("kahler-salt", "Kahler Salt (Box-Gas, 270k BTU)", "#0284c7", "o"),
        ("olsen-crossdraft-36", "Olsen Crossdraft-36 (216k BTU)", "#dc2626", "s"),
        ("example-catenary-gas-kiln", "Catenary Propane (240k BTU)", "#7c3aed", "^"),
    )
    ax2.axhline(0.0, color="#334155", linestyle="--", lw=1.2, label="Zero Draft Floor (0 Pa)")
    for kid, lbl, col, mk in gas_styles:
        sub = sorted(
            [r for r in gas_rows if r["kiln_id"] == kid and r["sweep_axis"] == "chimney_h"],
            key=lambda r: float(r["chimney_ft"]),
        )
        ax2.plot(
            [float(r["chimney_ft"]) for r in sub],
            [float(r["surplus_Pa"]) for r in sub],
            color=col,
            marker=mk,
            lw=2.1,
            label=lbl,
        )
    ax2.set_xlabel("Chimney Stack Height (ft)")
    ax2.set_ylabel("Cone 10 Net Draft Surplus (Pa)")
    ax2.set_title(
        "67B-Left: Gas-Kiln Chimney Stack Sizing\n(1285 C Steady Buoyancy vs Flue Friction)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="upper left", framealpha=0.92)

    # 67B-Right: Excess air ratio vs Adiabatic Flame Temp & Surplus
    ax3.axvspan(0.88, 1.00, color="#f59e0b", alpha=0.14, label="Reduction Band (lam 0.90-1.00)")
    ax3.axvspan(1.05, 1.25, color="#16a34a", alpha=0.12, label="Clean Oxidation (1.05-1.25)")
    ax3_r = ax3.twinx()
    for kid, lbl, col, mk in gas_styles:
        sub = sorted(
            [r for r in gas_rows if r["kiln_id"] == kid and r["sweep_axis"] == "air_ratio"],
            key=lambda r: float(r["air_ratio"]),
        )
        xs = [float(r["air_ratio"]) for r in sub]
        ax3.plot(xs, [float(r["flame_C"]) for r in sub], color=col, marker=mk, lw=2.0, label=lbl)
        ax3_r.plot(
            xs,
            [float(r["surplus_Pa"]) for r in sub],
            color=col,
            linestyle="--",
            marker=mk,
            ms=4,
            lw=1.35,
            alpha=0.8,
        )
    ax3.set_ylim(1550.0, 2120.0)
    ax3.set_xlabel("Burner Air Ratio (lambda)")
    ax3.set_ylabel("Adiabatic Flame Temperature (C, solid)")
    ax3_r.set_ylabel("Cone 10 Draft Surplus (Pa, dashed)")
    ax3.set_title(
        "67B-Right: Excess Air vs Flame Temp & Draft Margin\n(Solid=Flame C, Dashed=Surplus Pa)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.0, loc="lower left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave67_altitude_derating_and_gas_codesign.png", dpi=180)
    plt.close(fig)


def run_wave67() -> int:
    """Audit high-altitude atmospheric draft derating and resolved gas-kiln co-design."""
    # 67A: Altitude derating across 0..10,000 ft via ATMOSPHERE_1976 + v2.heat.draft
    alt_rows: list[dict[str, Any]] = []
    prod_wood = gas_mod.products(gas_mod.wood(0.12, 18.5e6), 1.2, 294.15)
    prod_prop = gas_mod.products(gas_mod.propane(), 1.1, 294.15)
    for kid in ("fast-fire", "groundhog-basic", "kahler-salt"):
        sp_base = resolve_spec(load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml")).spec
        prod = prod_prop if kid == "kahler-salt" else prod_wood
        temps = {"chamber": 1558.15, "stack": 1150.0}
        sp0 = _with_site_elevation(sp_base, 0.0)
        dp0 = draft_path_from_spec(sp0)
        m_sea = float(draft_mod.draw(dp0, temps, prod).air)
        for elev_ft in (0, 1000, 2500, 5280, 7200, 10000):
            elev_m = float(elev_ft) * 0.3048
            sp_el = _with_site_elevation(sp_base, elev_m)
            dp_el = draft_path_from_spec(sp_el)
            dr_el = draft_mod.draw(dp_el, temps, prod)
            m_el = float(dr_el.air)
            lift_el = sum(float(b) for _, b, _ in dr_el.terms)

            req_mult: float | None = 1.0 if elev_ft == 0 else None
            if elev_ft > 0:

                def _flow_gap(
                    hm: float,
                    sp_cur: KilnSpec = sp_el,
                    target: float = m_sea,
                    el_m: float = elev_m,
                    t_map: dict[str, float] = temps,
                    p_obj: Any = prod,
                ) -> float:
                    dp_t = draft_path_from_spec(_with_site_elevation(sp_cur, el_m, chim_mult=hm))
                    return float(draft_mod.draw(dp_t, t_map, p_obj).air) - target

                if _flow_gap(0.95) <= 0.0 <= _flow_gap(4.5):
                    sol_h = brentq(_flow_gap, 0.95, 4.5, xtol=1e-4)
                    assert isinstance(sol_h, float)
                    req_mult = round(sol_h, 3)

            alt_rows.append(
                {
                    "kiln_id": kid,
                    "elev_ft": elev_ft,
                    "elev_m": round(elev_m, 1),
                    "p_atm_kPa": round(float(ATMOSPHERE_1976(elev_m).P) / 1000.0, 2),
                    "room_rho_kg_m3": round(float(dp_el.room_density), 4),
                    "air_flow_kg_s": round(m_el, 4),
                    "buoyancy_Pa": round(lift_el, 2),
                    "flow_pct_sea": round(100.0 * m_el / m_sea, 2) if m_sea > 0.0 else 0.0,
                    "req_chimney_mult": req_mult,
                }
            )

    # 67B: Resolved gas-kiln chimney height x excess air sweep
    gas_rows: list[dict[str, Any]] = []
    gas_configs: tuple[tuple[str, Any, float, float], ...] = (
        ("kahler-salt", gas_path.gas_path, 11.0, 1.1),
        ("olsen-crossdraft-36", crossdraft_heat.gas_path, 10.0, 1.1),
        ("example-catenary-gas-kiln", catenary_heat.gas_path, 10.0, 1.1),
    )
    for kid, gp_fn, base_h, base_lam in gas_configs:
        for h_ft in (8.0, 12.0, 16.0, 20.0, 24.0):
            k_h: Any = build.varied(
                RESOLVED_DIR / f"{kid}.yaml",
                {"chimney.height": f"{h_ft:.1f} ft"},
                basis="wave67-h",
            )
            gp = gp_fn(k_h, 1558.15)
            gas_rows.append(
                {
                    "kiln_id": kid,
                    "sweep_axis": "chimney_h",
                    "chimney_ft": h_ft,
                    "air_ratio": base_lam,
                    "surplus_Pa": round(float(gp.surplus), 2),
                    "flue_gas_kg_s": round(float(gp.gas), 4),
                    "flame_C": round(float(gp.flame_temperature) - 273.15, 1),
                    "clearance_vel_m_s": round(float(gp.clearance_velocity), 3),
                    "gas_emissivity": round(float(gp.gas_emissivity), 4),
                    "convection_W_m2K": round(float(gp.convection), 2),
                    "radiation_W_m2K": round(float(gp.radiation), 2),
                }
            )
        for lam in (0.90, 1.00, 1.10, 1.25, 1.40):
            k_l: Any = build.varied(
                RESOLVED_DIR / f"{kid}.yaml",
                {"burners.air_ratio": f"{lam:.2f}"},
                basis="wave67-lam",
            )
            gp = gp_fn(k_l, 1558.15)
            gas_rows.append(
                {
                    "kiln_id": kid,
                    "sweep_axis": "air_ratio",
                    "chimney_ft": base_h,
                    "air_ratio": lam,
                    "surplus_Pa": round(float(gp.surplus), 2),
                    "flue_gas_kg_s": round(float(gp.gas), 4),
                    "flame_C": round(float(gp.flame_temperature) - 273.15, 1),
                    "clearance_vel_m_s": round(float(gp.clearance_velocity), 3),
                    "gas_emissivity": round(float(gp.gas_emissivity), 4),
                    "convection_W_m2K": round(float(gp.convection), 2),
                    "radiation_W_m2K": round(float(gp.radiation), 2),
                }
            )

    _write_table(alt_rows, "wave67_altitude_draft_derating")
    _write_table(gas_rows, "wave67_gas_chimney_air_codesign")
    _plot_wave67(alt_rows, gas_rows)
    _write_design_rules()

    lines = [
        "## Wave 67 — High-Altitude Atmospheric Derating & Gas Chimney/Air Co-Design",
        "",
        f"- **Evaluated:** `{len(alt_rows)}` elevation points (`0..10,000 ft` across"
        " `fast-fire`, `groundhog-basic`, `kahler-salt`)"
        f" + `{len(gas_rows)}` chimney×air states across 3 resolved gas kilns.",
        "- **Outputs:** `wave67_altitude_draft_derating.csv/.json`,"
        " `wave67_gas_chimney_air_codesign.csv/.json`,"
        " `plots/wave67_altitude_derating_and_gas_codesign.png`.",
        "",
        "| Kiln | Elev (ft) | Pressure (kPa) | Air (kg/s) | Flow % Sea | Req Chimney Mult |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in alt_rows:
        if int(r["elev_ft"]) in (0, 5280, 10000):
            hm_s = f"{r['req_chimney_mult']}" if r["req_chimney_mult"] is not None else "-"
            lines.append(
                f"| `{r['kiln_id']}` | {r['elev_ft']} | {r['p_atm_kPa']}"
                f" | {r['air_flow_kg_s']} | {r['flow_pct_sea']} | {hm_s} |"
            )
    _append_summary("<!-- START:WAVE67 -->", "\n".join(lines))
    print(f"Wave 67 complete: {len(alt_rows)} alt + {len(gas_rows)} gas -> {OUT_DIR}")
    return 0


def _wave68_foundation_worker(yaml_path_str: str) -> dict[str, Any]:
    path = Path(yaml_path_str)
    file_stem = path.stem
    row: dict[str, Any] = {
        "file_stem": file_stem,
        "kiln_id": file_stem,
        "actual_floor_below": None,
        "actual_is_slab": False,
        "actual_spalling_risk": "not_applicable",
        "bearing_pressure_kpa": None,
        "dead_load_kg": None,
        "footprint_m2": None,
        "slab_underside_temp_c": None,
        "slab_concrete_cp": None,
        "slab_air_gap_rec": False,
        "slab_spalling_risk": "not_applicable",
        "error": None,
    }
    try:
        sp = load_spec(path)
        res = resolve_spec(sp)
        sp_res = res.spec
        row["kiln_id"] = sp_res.id
        geom = geometry_preview_from_spec(sp_res)
        bom = v2_bom.bom_from_spec(sp_res, preview=geom)
        rep = design_spec(sp, run_firing=False, resolve=True)
        found = v2_foundation.foundation_from_spec(sp_res, preview=geom, bom=bom, report=rep)
        row["actual_floor_below"] = found.floor_below
        row["actual_is_slab"] = found.is_concrete_slab
        row["actual_spalling_risk"] = found.spalling_risk
        row["bearing_pressure_kpa"] = (
            round(float(found.bearing_pressure_kpa), 2)
            if found.bearing_pressure_kpa is not None
            else None
        )
        row["dead_load_kg"] = (
            round(float(found.estimated_dead_load_kg), 1)
            if found.estimated_dead_load_kg is not None
            else None
        )
        row["footprint_m2"] = (
            round(float(found.footprint_m2), 3) if found.footprint_m2 is not None else None
        )
        if found.is_concrete_slab:
            row["slab_underside_temp_c"] = (
                round(float(found.underside_temp_c), 1)
                if found.underside_temp_c is not None
                else None
            )
            row["slab_concrete_cp"] = (
                round(float(found.concrete_cp_j_kg_k), 1)
                if found.concrete_cp_j_kg_k is not None
                else None
            )
            row["slab_air_gap_rec"] = found.air_gap_recommended
            row["slab_spalling_risk"] = found.spalling_risk
        elif sp_res.chambers:
            ch0 = sp_res.chambers[0]
            sp_slab = replace(
                sp_res,
                chambers=(replace(ch0, floor_below=("concrete-slab",)), *sp_res.chambers[1:]),
            )
            f_slab = v2_foundation.foundation_from_spec(sp_slab, preview=geom, bom=bom, report=rep)
            row["slab_underside_temp_c"] = (
                round(float(f_slab.underside_temp_c), 1)
                if f_slab.underside_temp_c is not None
                else None
            )
            row["slab_concrete_cp"] = (
                round(float(f_slab.concrete_cp_j_kg_k), 1)
                if f_slab.concrete_cp_j_kg_k is not None
                else None
            )
            row["slab_air_gap_rec"] = f_slab.air_gap_recommended
            row["slab_spalling_risk"] = f_slab.spalling_risk
    except Exception as exc:
        row["error"] = str(exc)
    return row


def _plot_wave68(
    soil_rows: list[dict[str, Any]],
    cp_rows: list[dict[str, Any]],
    found_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.8), constrained_layout=True)

    # 68A-Left: Firing duration vs Earth Conductance h_earth & Penetration Depth (area=4 m2)
    ax1_r = ax1.twinx()
    for soil_name, lbl, col, mk in (
        ("dry", "Dry Mineral Soil (k=1.0)", "#ea580c", "o"),
        ("damp", "Damp Clay/Silt (k=1.5)", "#0284c7", "s"),
    ):
        sub = sorted(
            [
                r
                for r in soil_rows
                if r["study"] == "earth_surface"
                and r["soil"] == soil_name
                and abs(float(r["area_m2"]) - 4.0) < 0.1
            ],
            key=lambda r: float(r["duration_h"]),
        )
        xs = [float(r["duration_h"]) for r in sub]
        ax1.plot(
            xs, [float(r["h_earth_W_m2K"]) for r in sub], color=col, marker=mk, lw=2.1, label=lbl
        )
        ax1_r.plot(
            xs,
            [float(r["penetration_m"]) for r in sub],
            color=col,
            linestyle="--",
            marker=mk,
            ms=4,
            lw=1.4,
            alpha=0.82,
        )
    ax1.set_xscale("log")
    ax1.set_xlabel("Firing Duration (h, log scale; Area = 4 m2)")
    ax1.set_ylabel("Effective Earth Conductance h_earth (W/m2K, solid)")
    ax1_r.set_ylabel("Thermal Penetration Depth delta (m, dashed)")
    ax1.set_title(
        "68A-Left: Semi-Infinite Soil Conductance & Penetration\n"
        "(Short vs Multi-Day Firing Earth Sink)"
    )
    ax1.grid(which="both", alpha=0.25)
    h1, l1 = ax1.get_legend_handles_labels()
    h_st = [
        Line2D([0], [0], color="#334155", lw=2.0, linestyle="-", label="h_earth (solid)"),
        Line2D([0], [0], color="#334155", lw=1.4, linestyle="--", label="Depth delta (dashed)"),
    ]
    ax1.legend(
        h1 + h_st,
        [*l1, "h_earth (solid)", "Depth delta (dashed)"],
        fontsize=7.1,
        loc="upper center",
        framealpha=0.92,
    )

    # 68A-Mid: Hillside Buried Share (0..100%) vs Heat Flux across 4.5in / 9in brick
    for thk_in, dur_h, soil_s, col, ls, lbl in (
        (4.5, 12.0, "dry", "#dc2626", "-", "4.5in Dense, 12h Dry Soil"),
        (4.5, 168.0, "dry", "#ea580c", "--", "4.5in Dense, 168h Dry Soil"),
        (9.0, 12.0, "damp", "#0284c7", "-", "9.0in Dense, 12h Damp Soil"),
        (9.0, 168.0, "dry", "#059669", "--", "9.0in Dense, 168h Dry Soil"),
    ):
        sub = sorted(
            [
                r
                for r in soil_rows
                if r["study"] == "buried_wall"
                and r["soil"] == soil_s
                and abs(float(r["wall_thick_in"]) - thk_in) < 0.1
                and abs(float(r["duration_h"]) - dur_h) < 0.1
            ],
            key=lambda r: float(r["buried_share"]),
        )
        ax2.plot(
            [100.0 * float(r["buried_share"]) for r in sub],
            [float(r["heat_flux_W_m2"]) / 1000.0 for r in sub],
            color=col,
            linestyle=ls,
            marker="o",
            ms=4.5,
            lw=2.0,
            label=lbl,
        )
    ax2.set_xlabel("Hillside Earth-Buried Wall Share (%)")
    ax2.set_ylabel("Wall Exterior Heat Loss (kW/m2 at 1285 C)")
    ax2.set_title(
        "68A-Right: Hillside Earth Burial Thermal Effect\n"
        "(4.5in vs 9in Brick, 12h vs 168h Wood Fire)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="center right", framealpha=0.92)

    # 68B: Concrete Slab Underside Temp vs Bearing Pressure (85 Archive Kilns) + EN cp note
    risk_styles = (
        ("none", "#059669", "o", "Safe (<=100 C)"),
        ("caution", "#f59e0b", "s", "Caution (100-200 C Steam Peak)"),
        ("high", "#dc2626", "^", "High Spalling Risk (>200 C)"),
    )
    ax3.axvline(100.0, color="#f59e0b", linestyle="--", lw=1.2, label="100 C Steam Boil Peak")
    ax3.axvline(200.0, color="#dc2626", linestyle="--", lw=1.2, label="200 C Spalling Threshold")
    pts_ok = [
        r
        for r in found_rows
        if r["slab_underside_temp_c"] is not None and r["bearing_pressure_kpa"] is not None
    ]
    for rk, col, mk, lbl in risk_styles:
        sub = [r for r in pts_ok if r["slab_spalling_risk"] == rk]
        if not sub:
            continue
        ax3.scatter(
            [float(r["slab_underside_temp_c"]) for r in sub],
            [float(r["bearing_pressure_kpa"]) for r in sub],
            color=col,
            marker=mk,
            s=44,
            alpha=0.84,
            edgecolor="white",
            linewidth=0.5,
            label=f"{lbl} ({len(sub)})",
        )
    cp3 = next((r for r in cp_rows if abs(float(r["moisture_pct"]) - 3.0) < 0.05), None)
    cp_s = f"EN 1992-1-2 3% u: cp_peak={cp3['cp_peak_J_kgK']:.0f} J/kgK" if cp3 else ""
    ax3.set_title(f"68B: Archive Concrete-Slab Spalling & Bearing Risk\n({cp_s})")
    ax3.set_xlabel("Steady Floor-Slab Interface Temperature (C)")
    ax3.set_ylabel("Masonry Dead-Load Bearing Pressure (kPa)")
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.0, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave68_ground_conduction_and_foundation_spalling.png", dpi=180)
    plt.close(fig)


def run_wave68() -> int:
    """Audit earth-backed hillside conduction, concrete cp moisture peaks & archive slabs."""
    soil_rows: list[dict[str, Any]] = []
    # 68A-1: EarthSurface over firing duration x area x soil
    for soil_name, soil_obj in (("dry", v2_ground.DRY), ("damp", v2_ground.DAMP)):
        for area_m2 in (1.0, 4.0, 12.0):
            for dur_h in (4.0, 8.0, 12.0, 24.0, 48.0, 96.0, 168.0):
                dur_s = dur_h * 3600.0
                es = v2_ground.EarthSurface(soil_obj, dur_s, area=area_m2)
                h_tr = v2_ground.earth_conductance(soil_obj, dur_s, area=None)
                soil_rows.append(
                    {
                        "study": "earth_surface",
                        "soil": soil_name,
                        "area_m2": area_m2,
                        "duration_h": dur_h,
                        "wall_thick_in": None,
                        "buried_share": None,
                        "penetration_m": round(float(es.penetration), 3),
                        "h_earth_W_m2K": round(float(es.h), 3),
                        "h_transient_W_m2K": round(float(h_tr), 3),
                        "steady_bound_hit": float(es.h) > float(h_tr) + 1e-6,
                        "heat_flux_W_m2": None,
                        "outer_face_C": None,
                        "pct_vs_air_wall": None,
                    }
                )

    # 68A-2: Buried hillside brick wall (1285 C hot face, 21 C ambient)
    mat_dense = library.material("firebrick-medium-duty-smithfield")
    air_surf = StillAirSurface("vertical", 1.5, 0.90)
    t_hot_k, t_amb_k = 1558.15, 294.15
    for soil_name, soil_obj in (("dry", v2_ground.DRY), ("damp", v2_ground.DAMP)):
        for thk_in in (4.5, 9.0):
            thk_m = thk_in * IN_TO_M
            slabs = [Slab(mat_dense.id, thk_m, mat_dense.k)]
            q_air = float(solve_wall(slabs, t_hot_k, t_amb_k, air_surf).heat_flow)
            for dur_h in (12.0, 48.0, 168.0):
                for share in (0.0, 0.25, 0.50, 0.75, 1.0):
                    out = v2_ground.buried_wall_outside(
                        dur_h * 3600.0,
                        buried_share=share,
                        soil=soil_obj,
                        air_surface=air_surf,
                        t_ambient=t_amb_k,
                        area=6.0,
                    )
                    assert out.surface is not None
                    res_w = solve_wall(slabs, t_hot_k, t_amb_k, out.surface)
                    soil_rows.append(
                        {
                            "study": "buried_wall",
                            "soil": soil_name,
                            "area_m2": 6.0,
                            "duration_h": dur_h,
                            "wall_thick_in": thk_in,
                            "buried_share": share,
                            "penetration_m": round(
                                v2_ground.penetration_depth(soil_obj, dur_h * 3600.0), 3
                            ),
                            "h_earth_W_m2K": round(
                                float(out.surface.coefficient(350.0, t_amb_k)), 3
                            ),
                            "h_transient_W_m2K": None,
                            "steady_bound_hit": None,
                            "heat_flux_W_m2": round(float(res_w.heat_flow), 1),
                            "outer_face_C": round(float(res_w.surface) - 273.15, 1),
                            "pct_vs_air_wall": round(
                                100.0 * (float(res_w.heat_flow) / q_air - 1.0), 2
                            ),
                        }
                    )

    # 68B-1: EN 1992-1-2 Concrete moisture evaporation enthalpy peak (20..500 C)
    cp_rows: list[dict[str, Any]] = []
    ts_c = np.arange(20.0, 505.0, 5.0)
    for m_pct in (0.0, 1.5, 3.0, 5.0, 8.0):
        cps = np.array([concrete_cp(float(tc), m_pct) for tc in ts_c], dtype=float)
        h_kj = np.concatenate([[0.0], np.cumsum(0.5 * (cps[:-1] + cps[1:]) * 5.0) / 1000.0])
        cp_rows.append(
            {
                "moisture_pct": m_pct,
                "cp_peak_J_kgK": round(float(np.max(cps)), 1),
                "enthalpy_to_150C_kJ_kg": round(float(np.interp(150.0, ts_c, h_kj)), 2),
                "enthalpy_to_300C_kJ_kg": round(float(np.interp(300.0, ts_c, h_kj)), 2),
                "enthalpy_to_500C_kJ_kg": round(float(np.interp(500.0, ts_c, h_kj)), 2),
            }
        )

    # 68B-2: Full 85-spec Archive Foundation & Concrete Slab Audit
    paths = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
    print(
        f"Wave 68B: auditing foundations & slab spalling across {len(paths)} specs...", flush=True
    )
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    found_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for r in pool.map(_wave68_foundation_worker, [str(p) for p in paths]):
            found_rows.append(r)

    _write_table(soil_rows, "wave68_soil_earth_walls")
    _write_table(cp_rows, "wave68_concrete_cp_moisture")
    _write_table(found_rows, "wave68_archive_foundation_audit")
    _plot_wave68(soil_rows, cp_rows, found_rows)
    _write_design_rules()

    hi_n = sum(1 for r in found_rows if r["slab_spalling_risk"] == "high")
    ca_n = sum(1 for r in found_rows if r["slab_spalling_risk"] == "caution")
    safe_n = sum(1 for r in found_rows if r["slab_spalling_risk"] == "none")
    lines = [
        "## Wave 68 — Hillside Earth Conduction & Concrete Slab Spalling Audit",
        "",
        f"- **Evaluated:** `{len(soil_rows)}` soil/buried-wall states + `{len(cp_rows)}`"
        f" EN 1992-1-2 moisture curves + `{len(found_rows)}` archive kiln foundations"
        f" (`high`={hi_n}, `caution`={ca_n}, `safe`={safe_n}).",
        "- **Outputs:** `wave68_soil_earth_walls.csv/.json`,"
        " `wave68_concrete_cp_moisture.csv/.json`,"
        " `wave68_archive_foundation_audit.csv/.json`,"
        " `plots/wave68_ground_conduction_and_foundation_spalling.png`.",
        "",
        "| Moisture (%) | cp_peak (J/kgK) | dH 150C (kJ/kg) | dH 300C (kJ/kg) | dH 500C (kJ/kg) |",
        "|---:|---:|---:|---:|---:|",
    ]
    for cr in cp_rows:
        lines.append(
            f"| {cr['moisture_pct']} | {cr['cp_peak_J_kgK']}"
            f" | {cr['enthalpy_to_150C_kJ_kg']} | {cr['enthalpy_to_300C_kJ_kg']}"
            f" | {cr['enthalpy_to_500C_kJ_kg']} |"
        )
    _append_summary("<!-- START:WAVE68 -->", "\n".join(lines))
    print(
        f"Wave 68 complete: {len(soil_rows)} soil + {len(cp_rows)} cp"
        f" + {len(found_rows)} found -> {OUT_DIR}"
    )
    return 0


def _plot_wave69(
    mat_rows: list[dict[str, Any]],
    sc_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.8), constrained_layout=True)

    kind_colors = {
        "insulating_firebrick": "#0284c7",
        "dense_firebrick": "#dc2626",
        "fibre_blanket": "#16a34a",
        "insulating_castable": "#0ea5e9",
        "dense_castable": "#f97316",
        "backup_insulation": "#8b5cf6",
        "building_brick": "#b45309",
        "earth": "#84cc16",
        "stone": "#64748b",
    }

    # 69A-Left: Ashby Density vs k(800C) log-log map across all 36 library refractories
    for m_kind, col in kind_colors.items():
        sub = [r for r in mat_rows if r["kind"] == m_kind]
        if not sub:
            continue
        ax1.scatter(
            [float(r["density_kg_m3"]) for r in sub],
            [float(r["k_800_W_mK"]) for r in sub],
            color=col,
            s=46,
            alpha=0.86,
            edgecolor="white",
            linewidth=0.5,
            label=f"{m_kind.replace('_', ' ')} ({len(sub)})",
        )
    mat_ann = {
        "kaowool-blanket-8pcf": (8, 8),
        "ifb-k23": (-10, 10),
        "ifb-jm28": (8, -10),
        "kaolite-2200": (8, 6),
        "firebrick-high-duty-jet-dp": (-12, 10),
        "hard-firebrick-kx99": (-12, -12),
        "clay-straw-earth-overcoat": (8, -10),
    }
    for r in mat_rows:
        mid = str(r["material_id"])
        if mid in mat_ann:
            dx, dy = mat_ann[mid]
            ax1.annotate(
                mid,
                (float(r["density_kg_m3"]), float(r["k_800_W_mK"])),
                xytext=(dx, dy),
                textcoords="offset points",
                ha="right" if dx < 0 else "left",
                fontsize=6.9,
                color="#0f172a",
                arrowprops={"arrowstyle": "-", "color": "#475569", "lw": 0.6},
            )
    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlabel("Bulk Density (kg/m3, log)")
    ax1.set_ylabel("Conductivity at 800 C (W/(m*K), log)")
    ax1.set_title(
        f"69A-Left: Ashby Map of {len(mat_rows)} Library Refractories\n"
        "(9 Material Classes at 800 C)"
    )
    ax1.grid(which="both", alpha=0.25)
    ax1.legend(fontsize=6.6, loc="upper left", ncol=1, framealpha=0.92)

    # 69A-Mid: Thermal Diffusivity vs Thermal Effusivity at 800C
    with_e = [
        r for r in mat_rows if r["alpha_800_mm2_s"] is not None and r["effusivity_800"] is not None
    ]
    for m_kind, col in kind_colors.items():
        sub = [r for r in with_e if r["kind"] == m_kind]
        if not sub:
            continue
        ax2.scatter(
            [float(r["alpha_800_mm2_s"]) for r in sub],
            [float(r["effusivity_800"]) for r in sub],
            color=col,
            s=46,
            alpha=0.86,
            edgecolor="white",
            linewidth=0.5,
            label=m_kind.replace("_", " "),
        )
    e_ann = {
        "kaowool-blanket-8pcf": (-10, 8),
        "ifb-k23": (10, -8),
        "ifb-k26": (10, 6),
        "kaolite-2200": (-10, -12),
        "firebrick-medium-duty-smithfield": (-12, -10),
        "hard-firebrick-kx99": (-12, 8),
    }
    for r in with_e:
        mid = str(r["material_id"])
        if mid in e_ann:
            dx, dy = e_ann[mid]
            ax2.annotate(
                mid,
                (float(r["alpha_800_mm2_s"]), float(r["effusivity_800"])),
                xytext=(dx, dy),
                textcoords="offset points",
                ha="right" if dx < 0 else "left",
                fontsize=6.9,
                color="#0f172a",
                arrowprops={"arrowstyle": "-", "color": "#475569", "lw": 0.6},
            )
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_xlabel("Thermal Diffusivity alpha = k/(rho*cp) (mm2/s, log)")
    ax2.set_ylabel("Thermal Effusivity sqrt(k*rho*cp) (J/(m2*K*s^0.5), log)")
    ax2.set_title(
        "69A-Right: Transient Storage vs Speed Contrast\n(Low Effusivity=Fast Ramp, High=Flywheel)"
    )
    ax2.grid(which="both", alpha=0.25)

    # 69B-Right: All 27 Resolved Kilns Steady Loss Density (kW/m3) vs Chamber Volume (m3)
    arch_colors = {
        "updraft-box": "#ea580c",
        "updraft-car": "#ca8a04",
        "groundhog": "#84cc16",
        "fast-fire": "#16a34a",
        "crossdraft": "#dc2626",
        "climbing": "#7c3aed",
        "bizen": "#be123c",
        "box-gas": "#0ea5e9",
        "catenary": "#f59e0b",
        "box-electric": "#0284c7",
        "round-electric": "#4f46e5",
    }
    for fam, col in arch_colors.items():
        sub = [r for r in sc_rows if r["kind"] == fam]
        if not sub:
            continue
        ax3.scatter(
            [float(r["chamber_vol_m3"]) for r in sub],
            [float(r["loss_kW_per_m3"]) for r in sub],
            color=col,
            s=54,
            alpha=0.88,
            edgecolor="white",
            linewidth=0.6,
            label=f"{fam} ({len(sub)})",
        )
    sc_ann = {
        "skutt-km-1227-3": (8, 8),
        "example-electric-front-loader": (8, -10),
        "kahler-salt": (8, 8),
        "olsen-fast-fire": (-10, 10),
        "olsen-50-patent": (8, 6),
        "bidai": (-10, 8),
        "kawaii": (-10, 8),
        "fujiwara-bizen": (-10, -12),
        "kaneko-car": (-10, -12),
    }
    for r in sc_rows:
        kid = str(r["kiln_id"])
        if kid in sc_ann:
            dx, dy = sc_ann[kid]
            ax3.annotate(
                kid,
                (float(r["chamber_vol_m3"]), float(r["loss_kW_per_m3"])),
                xytext=(dx, dy),
                textcoords="offset points",
                ha="right" if dx < 0 else "left",
                fontsize=6.9,
                color="#0f172a",
                arrowprops={"arrowstyle": "-", "color": "#475569", "lw": 0.6},
            )
    ax3.set_xscale("log")
    ax3.set_yscale("log")
    ax3.set_xlabel("Interior Chamber Volume (m3, log)")
    ax3.set_ylabel("Steady Cone 10 Shell Loss Density (kW/m3, log)")
    ax3.set_title(
        f"69B: Complete {len(sc_rows)}-Kiln Resolved Thermal Scorecard\n"
        "(Cube-Root Volume Scaling vs Brick Type)"
    )
    ax3.grid(which="both", alpha=0.25)
    ax3.legend(fontsize=6.5, loc="lower left", ncol=2, framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave69_material_atlas_and_27kiln_scorecard.png", dpi=180)
    plt.close(fig)


def run_wave69() -> int:
    """Audit full 36-material library thermal physics and 27-kiln resolved scorecard."""
    temps_probe = np.array([473.15, 1073.15, 1473.15], dtype=float)
    t800_arr = np.array([1073.15], dtype=float)
    mat_rows: list[dict[str, Any]] = []
    for m in sorted(library.materials().values(), key=lambda x: x.id):
        rho = si(parse_quantity(m.density, "[mass] / [length] ** 3"), "kg/m**3")
        ks = m.k.k_many(temps_probe)
        k200, k800, k1200 = float(ks[0]), float(ks[1]), float(ks[2])
        max_c = (
            round(si(parse_quantity(m.max_service, "[temperature]"), "K") - 273.15, 0)
            if m.max_service is not None
            else None
        )
        cp800: float | None = None
        vhc: float | None = None
        alpha_mm2_s: float | None = None
        eff_800: float | None = None
        if m.specific_heat is not None:
            hc = HeatCapacity(*m.specific_heat.to_points())
            cp800 = float(hc.cp(t800_arr)[0])
            vhc = rho * cp800 / 1000.0
            alpha_mm2_s = (k800 / (rho * cp800)) * 1e6
            eff_800 = math.sqrt(k800 * rho * cp800)
        mat_rows.append(
            {
                "material_id": m.id,
                "name": m.name,
                "kind": m.kind,
                "density_kg_m3": round(rho, 1),
                "max_service_C": max_c,
                "k_200_W_mK": round(k200, 4),
                "k_800_W_mK": round(k800, 4),
                "k_1200_W_mK": round(k1200, 4),
                "k_ratio_1200_200": round(k1200 / k200, 2) if k200 > 0.0 else None,
                "cp_800_J_kgK": round(cp800, 1) if cp800 is not None else None,
                "vol_heat_cap_kJ_m3K": round(vhc, 1) if vhc is not None else None,
                "alpha_800_mm2_s": round(alpha_mm2_s, 4) if alpha_mm2_s is not None else None,
                "effusivity_800": round(eff_800, 1) if eff_800 is not None else None,
            }
        )

    sc_rows: list[dict[str, Any]] = []
    for p in sorted(RESOLVED_DIR.glob("*.yaml")):
        k_raw: dict[str, Any] = dict(yaml.safe_load(p.read_text(encoding="utf-8")))
        kind_s = str(k_raw.get("kind", ""))
        k_obj: Any = build.load(p)
        kind_obj = build.kind_of(k_obj)
        g_obj: Any = build.geometry(k_obj)
        t_k = float(k_obj.rating.temperature.kelvin())
        vol_m3 = float(
            getattr(
                g_obj,
                "chamber_volume",
                getattr(g_obj, "total_chamber_volume", getattr(g_obj, "total_volume", 1.0)),
            )
        )
        st = kind_obj.loss(k_obj, t_k)
        steady_kw = float(st.total) / 1000.0
        max_skin_c = max(float(r.surface) for r in st.parts.values()) - 273.15
        load_kg = 0.0
        if hasattr(k_obj, "load"):
            load_kg = float(firing.charge(k_obj.load).mass)
        draft_pa = float(kind_obj.draft(k_obj, t_k)) if kind_obj.draft is not None else None
        surf_w_in2 = (
            float(kind_obj.surface_load(k_obj)) if kind_obj.surface_load is not None else None
        )
        sc_rows.append(
            {
                "kiln_id": p.stem,
                "kind": kind_s,
                "rating_C": round(t_k - 273.15, 0),
                "chamber_vol_m3": round(vol_m3, 3),
                "chamber_vol_ft3": round(vol_m3 / FT3_M3, 1),
                "load_mass_kg": round(load_kg, 1),
                "load_kg_per_m3": round(load_kg / vol_m3, 1) if vol_m3 > 0.0 else 0.0,
                "steady_loss_kW": round(steady_kw, 2),
                "loss_kW_per_m3": round(steady_kw / vol_m3, 2) if vol_m3 > 0.0 else 0.0,
                "max_skin_C": round(max_skin_c, 1),
                "draft_margin_Pa": round(draft_pa, 2) if draft_pa is not None else None,
                "surface_load_w_in2": round(surf_w_in2, 2) if surf_w_in2 is not None else None,
            }
        )

    _write_table(mat_rows, "wave69_refractory_material_atlas")
    _write_table(sc_rows, "wave69_resolved_27kiln_scorecard")
    _plot_wave69(mat_rows, sc_rows)
    _write_design_rules()

    lines = [
        "## Wave 69 — Full 36-Material Refractory Atlas & 27-Kiln Resolved Scorecard",
        "",
        f"- **Evaluated:** `{len(mat_rows)}` library materials across `9` classes"
        f" + all `{len(sc_rows)}` resolved schema-3 kilns.",
        "- **Outputs:** `wave69_refractory_material_atlas.csv/.json`, "
        "`wave69_resolved_27kiln_scorecard.csv/.json`, "
        "`plots/wave69_material_atlas_and_27kiln_scorecard.png`.",
        "",
        "| Kiln ID | Kind | Vol (ft3) | Steady (kW) | Loss (kW/m3) | Load (kg/m3) | Max Skin (C) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for sr in sorted(sc_rows, key=lambda r: float(r["chamber_vol_m3"])):
        lines.append(
            f"| `{sr['kiln_id']}` | `{sr['kind']}` | {sr['chamber_vol_ft3']}"
            f" | {sr['steady_loss_kW']} | {sr['loss_kW_per_m3']}"
            f" | {sr['load_kg_per_m3']} | {sr['max_skin_C']} |"
        )
    _append_summary("<!-- START:WAVE69 -->", "\n".join(lines))
    print(
        f"Wave 69 complete: {len(mat_rows)} materials + {len(sc_rows)} resolved kilns -> {OUT_DIR}"
    )
    return 0


def _cube_wall_area(depth_m: float) -> float:
    return 6.0 * ((1.0 + 2.0 * depth_m) ** 2)


def _plot_wave70(
    cool_rows: list[dict[str, Any]],
    traces: dict[str, tuple[list[float], list[float]]],
    atlas: dict[str, Any],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.5, 5.8), constrained_layout=True)

    wall_styles = (
        ("2.5in-ifb-k23", "2.5in IFB K23", "#0284c7", "-"),
        ("4.5in-ifb-k23", "4.5in IFB K23", "#0ea5e9", "--"),
        ("4.5in-ifb26+2in-fiber", "4.5in IFB26 + 2in Fiber", "#16a34a", "-"),
        ("9.0in-ifb-k26", "9.0in IFB K26", "#7c3aed", "-."),
        ("4.5in-dense+4.5in-ifb23", "4.5in Dense + 4.5in IFB23", "#ea580c", "-"),
        ("9.0in-dense", "9.0in Dense Jet-DP", "#dc2626", "-"),
    )

    # 70A-Left: Sealed (0 ACH) cooldown temperature trajectories
    ax1.axhline(573.0, color="#b45309", linestyle=":", lw=1.4, label="573 C Quartz Inversion")
    ax1.axhline(100.0, color="#334155", linestyle="--", lw=1.1, label="100 C Unload Threshold")
    for w_id, lbl, col, ls in wall_styles:
        if w_id in traces:
            ts_h, tc_c = traces[w_id]
            ax1.plot(ts_h, tc_c, color=col, linestyle=ls, lw=2.0, label=lbl)
    ax1.set_xlim(0.0, 96.0)
    ax1.set_ylim(80.0, 1330.0)
    ax1.set_xlabel("Time Since Burner / Power Shutoff (h, Sealed 0 ACH)")
    ax1.set_ylabel("Chamber Temperature (C)")
    ax1.set_title(
        "70A-Left: Sealed 1.0 m3 Kiln Cooldown Curves\n(TransientWall Fire + Passive Cool)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.0, loc="upper right", framealpha=0.92)

    # 70A-Mid: Cooling rate at 573 C quartz inversion vs wall x vent ACH
    x_w = np.arange(len(wall_styles))
    bar_w = 0.26
    vent_specs = (
        (0.0, "#0284c7", "Sealed (0 ACH)"),
        (4.0, "#f59e0b", "Cracked Peep (4 ACH)"),
        (12.0, "#dc2626", "Vented Flue (12 ACH)"),
    )
    ax2.axhline(150.0, color="#991b1b", linestyle="--", lw=1.2, label="150 C/h Quartz Caution")
    ymax2 = 160.0
    for idx_v, (v_ach, col, v_lbl) in enumerate(vent_specs):
        vals: list[float] = []
        for w_id, _, _, _ in wall_styles:
            row_m = next(
                (
                    r
                    for r in cool_rows
                    if r["wall"] == w_id and abs(float(r["vent_ach"]) - v_ach) < 0.05
                ),
                None,
            )
            vals.append(float(row_m["rate_at_573C_C_h"] or 0.0) if row_m else 0.0)
        ymax2 = max(ymax2, max(vals, default=160.0))
        offset = (idx_v - 1) * bar_w
        ax2.bar(x_w + offset, vals, width=bar_w, color=col, alpha=0.88, label=v_lbl)
    ax2.set_ylim(0.0, ymax2 * 1.18)
    ax2.set_xticks(x_w)
    ax2.set_xticklabels([w[0].replace("-", "\n") for w in wall_styles], fontsize=7.0)
    ax2.set_ylabel("Cooling Rate Crossing 573 C (C/h)")
    ax2.set_title(
        "70A-Right: Quartz Inversion Cooling Speed\n(Natural Sealed vs Peep/Damper Venting)"
    )
    ax2.grid(axis="y", alpha=0.28)
    ax2.legend(fontsize=7.1, loc="upper right", framealpha=0.92)

    # 70B-Right: 70-Wave Grand Corpus Atlas by Wave Decade
    by_dom: dict[str, int] = atlas["rows_by_domain"]
    dom_order = sorted(by_dom.keys(), reverse=True)
    y_d = np.arange(len(dom_order))
    r_vals = [int(by_dom[d]) for d in dom_order]
    ax3.barh(y_d, r_vals, height=0.62, color="#059669", alpha=0.88)
    xmax3 = max(r_vals, default=100) * 1.24
    ax3.set_xlim(0.0, xmax3)
    for yi, rv in zip(y_d, r_vals, strict=True):
        ax3.text(
            rv + 0.015 * xmax3, yi, f"{rv:,}", va="center", ha="left", fontsize=8.0, color="#0f172a"
        )
    ax3.set_yticks(y_d)
    ax3.set_yticklabels(dom_order, fontsize=7.5)
    ax3.set_xlabel("Verified Real-Solver Rows per 10-Wave Block")
    ax3.set_title(
        f"70B: 70-Wave Grand Real-Solver Corpus\n"
        f"({atlas['total_csv_files']} CSVs, {atlas['total_plots']} PNGs,"
        f" {atlas['total_csv_data_rows']:,} Rows)"
    )
    ax3.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave70_cooldown_quartz_and_70wave_atlas.png", dpi=180)
    plt.close(fig)


def run_wave70() -> int:
    """Audit passive/vented kiln cooldown quartz-inversion dynamics & 70-wave grand atlas."""
    mat_k23 = library.material("ifb-k23")
    mat_k26 = library.material("ifb-k26")
    mat_fib = library.material("kaowool-blanket-8pcf")
    mat_med = library.material("firebrick-medium-duty-smithfield")
    mat_jet = library.material("firebrick-high-duty-jet-dp")

    def _mk_layer(mat: library.Material, thk_in: float) -> Layer:
        assert mat.specific_heat is not None
        rho = si(parse_quantity(mat.density, "[mass] / [length] ** 3"), "kg/m**3")
        return Layer(
            mat.id, thk_in * IN_TO_M, mat.k, rho, HeatCapacity(*mat.specific_heat.to_points())
        )

    wall_configs: tuple[tuple[str, tuple[Layer, ...]], ...] = (
        ("2.5in-ifb-k23", (_mk_layer(mat_k23, 2.5),)),
        ("4.5in-ifb-k23", (_mk_layer(mat_k23, 4.5),)),
        ("4.5in-ifb26+2in-fiber", (_mk_layer(mat_k26, 4.5), _mk_layer(mat_fib, 2.0))),
        ("9.0in-ifb-k26", (_mk_layer(mat_k26, 9.0),)),
        ("4.5in-dense+4.5in-ifb23", (_mk_layer(mat_med, 4.5), _mk_layer(mat_k23, 4.5))),
        ("9.0in-dense", (_mk_layer(mat_jet, 9.0),)),
    )

    assert mat_med.specific_heat is not None
    chg = firing.Charge(220.0, HeatCapacity(*mat_med.specific_heat.to_points()))
    surf = StillAirSurface("vertical", 1.0, 0.90)
    t_amb = 294.15
    t_hot = 1558.15
    dt = 300.0

    cool_rows: list[dict[str, Any]] = []
    sealed_traces: dict[str, tuple[list[float], list[float]]] = {}

    for w_id, layers in wall_configs:
        # Phase 1: heat up once at 120 C/h to 1285 C (snapshot state templates via numpy copy)
        w_heat = TransientWall(layers, surf, t_amb, t_amb, area=_cube_wall_area)
        n_ramp = math.ceil((t_hot - t_amb) / ((120.0 / 3600.0) * dt))
        for st_idx in range(1, n_ramp + 1):
            t_target = min(t_hot, t_amb + st_idx * (120.0 / 3600.0) * dt)
            step_fn = w_heat.prepare(dt)
            res = step_fn(t_target)
            w_heat.commit(t_target, res.surface)
        temps0 = w_heat.temperatures.copy()
        surf0 = w_heat.t_surface
        stored_mj = w_heat.stored_energy(t_amb) / 1e6

        for vent_ach in (0.0, 4.0, 12.0):
            w_cool = TransientWall(layers, surf, t_amb, t_amb, area=_cube_wall_area)
            w_cool.temperatures = temps0.copy()
            w_cool.t_surface = surf0
            vent_w_k = (vent_ach * 1.0 * 1.195 / 3600.0) * 1080.0

            t_prev = t_hot
            t_573_h: float | None = None
            rate_573_ch: float | None = None
            t_100_h: float | None = None
            peak_rate_ch = 0.0
            trace_h = [0.0]
            trace_c = [t_hot - 273.15]

            max_steps = int(120.0 * 3600.0 / dt)
            for c_step in range(1, max_steps + 1):
                step_fn = w_cool.prepare(dt)
                a_lin, b_lin = w_cool.heat_in_line(dt)

                def _bal(
                    tc_v: float,
                    a_v: float = a_lin,
                    b_v: float = b_lin,
                    tp_v: float = t_prev,
                    vwk: float = vent_w_k,
                ) -> float:
                    return a_v + b_v * tc_v + chg.taken(tp_v, tc_v) + vwk * (tc_v - t_amb) * dt

                tc_new = float(brentq(_bal, t_amb - 10.0, t_prev + 50.0, xtol=1e-4))  # pyright: ignore[reportArgumentType]
                res_c = step_fn(tc_new)
                w_cool.commit(tc_new, res_c.surface)

                t_h = c_step * dt / 3600.0
                c_prev = t_prev - 273.15
                c_new = tc_new - 273.15
                rate_ch = (c_prev - c_new) / (dt / 3600.0)
                peak_rate_ch = max(peak_rate_ch, rate_ch)

                if t_573_h is None and c_prev >= 573.0 >= c_new:
                    frac = (c_prev - 573.0) / max(c_prev - c_new, 1e-6)
                    t_573_h = (c_step - 1 + frac) * dt / 3600.0
                    rate_573_ch = rate_ch
                if c_step % 4 == 0:
                    trace_h.append(t_h)
                    trace_c.append(c_new)
                t_prev = tc_new
                if c_new <= 100.0:
                    frac100 = (c_prev - 100.0) / max(c_prev - c_new, 1e-6)
                    t_100_h = (c_step - 1 + frac100) * dt / 3600.0
                    if c_step % 4 != 0:
                        trace_h.append(t_h)
                        trace_c.append(c_new)
                    break

            if abs(vent_ach) < 1e-6:
                sealed_traces[w_id] = (trace_h, trace_c)
            cool_rows.append(
                {
                    "wall": w_id,
                    "vent_ach": vent_ach,
                    "stored_shutoff_MJ": round(stored_mj, 1),
                    "time_to_573C_h": round(t_573_h, 2) if t_573_h is not None else None,
                    "rate_at_573C_C_h": round(rate_573_ch, 1) if rate_573_ch is not None else None,
                    "quartz_caution_gt150": (rate_573_ch is not None and rate_573_ch > 150.0),
                    "time_to_100C_h": round(t_100_h, 2) if t_100_h is not None else None,
                    "peak_cool_rate_C_h": round(peak_rate_ch, 1),
                }
            )

    _write_table(cool_rows, "wave70_cooldown_quartz_inversion")

    def _domain70(w_num: int) -> str:
        if w_num <= 10:
            return "Waves 1-10: Kiln Fleet & Site"
        if w_num <= 20:
            return "Waves 11-20: Fuels, Walls & Burners"
        if w_num <= 30:
            return "Waves 21-30: Statics, Vaults & Coils"
        if w_num <= 40:
            return "Waves 31-40: Draft, Shells & Scaling"
        if w_num <= 50:
            return "Waves 41-50: 2.5D FEM, Embree, BOM & Synth"
        if w_num <= 60:
            return "Waves 51-60: UQ, WSGG, PSR & Kinetics"
        return "Waves 61-70: DXF, Climbing, Altitude & Cooldown"

    csv_files = sorted(OUT_DIR.glob("wave*.csv"))
    json_files = sorted(OUT_DIR.glob("wave*.json"))
    plot_files = sorted(PLOTS_DIR.glob("wave*.png"))
    expected_plot = PLOTS_DIR / "wave70_cooldown_quartz_and_70wave_atlas.png"
    all_plots = set(plot_files) | {expected_plot}

    total_rows = 0
    rows_by_domain: dict[str, int] = {}
    for cf in csv_files:
        with cf.open("r", encoding="utf-8") as fh:
            n_rows = max(0, sum(1 for _ in fh) - 1)
        total_rows += n_rows
        m = re.match(r"wave(\d+)_", cf.name)
        w_num = int(m.group(1)) if m else 70
        dom = _domain70(w_num)
        rows_by_domain[dom] = rows_by_domain.get(dom, 0) + n_rows

    atlas: dict[str, Any] = {
        "total_waves_completed": 70,
        "total_csv_files": len(csv_files),
        "total_json_files": len(json_files),
        "total_plots": len(all_plots),
        "total_csv_data_rows": total_rows,
        "design_rules_count": 66,
        "rows_by_domain": rows_by_domain,
    }
    (OUT_DIR / "wave70_70wave_atlas_summary.json").write_text(
        json.dumps(atlas, indent=2) + "\n", encoding="utf-8"
    )
    _plot_wave70(cool_rows, sealed_traces, atlas)
    _write_design_rules()

    lines = [
        "## Wave 70 — Cooldown / Quartz Inversion Dynamics & 70-Wave Grand Atlas",
        "",
        f"- **Evaluated:** `{len(cool_rows)}` TransientWall cooldown runs "
        f"(`6` walls x `3` vent regimes) + 70-Wave Grand Corpus "
        f"(`{atlas['total_csv_files']}` CSVs, `{atlas['total_plots']}` PNGs, "
        f"`{atlas['total_csv_data_rows']:,}` real-solver rows, `66` quantitative rules).",
        "- **Outputs:** `wave70_cooldown_quartz_inversion.csv/.json`, "
        "`wave70_70wave_atlas_summary.json`, "
        "`plots/wave70_cooldown_quartz_and_70wave_atlas.png`.",
        "",
        "| Wall | Vent (ACH) | Shutoff Stored (MJ) | Time 573C (h) "
        "| Rate@573C (C/h) | Time 100C (h) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for cr in cool_rows:
        t100 = f"{cr['time_to_100C_h']}" if cr["time_to_100C_h"] is not None else ">120"
        lines.append(
            f"| `{cr['wall']}` | {cr['vent_ach']} | {cr['stored_shutoff_MJ']}"
            f" | {cr['time_to_573C_h']} | {cr['rate_at_573C_C_h']} | {t100} |"
        )
    _append_summary("<!-- START:WAVE70 -->", "\n".join(lines))
    print(
        f"Wave 70 complete: {len(cool_rows)} cool + 70-wave atlas"
        f" ({atlas['total_csv_data_rows']:,} rows) -> {OUT_DIR}"
    )
    return 0
