# pyright: reportPrivateUsage=false
"""Performance study waves 71 through 83."""

from __future__ import annotations

import itertools
import json
import math
import os
import re
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

import numpy as np
import yaml

from kilndesigner import library
from kilndesigner.ingredients import ingredients as castable_ingredients
from kilndesigner.resolved import (
    bizen,
    bizen_heat,
    box_electric,
    box_electric_heat,
    box_gas_heat,
    build,
    catenary_heat,
    chimney,
    climbing_heat,
    crossdraft_heat,
    fast_fire_heat,
    firing,
    gas_path,
    groundhog,
    groundhog_heat,
    round_electric,
    updraft_heat,
    updraft_kinds,
    updraft_path,
)
from kilndesigner.resolved import (
    heat as round_heat,
)
from kilndesigner.thermal.surface import (
    STEFAN_BOLTZMANN,
    StillAirSurface,
    convection_coefficient,
    radiation_coefficient,
)
from kilndesigner.thermal.transient import HeatCapacity, Layer, TransientWall
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2 import hardware as v2_hardware
from kilndesigner.v2 import schedule as v2_schedule
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.geometry import geometry_preview_from_spec
from kilndesigner.v2.heat import (
    air as v2_air,
)
from kilndesigner.v2.heat import (
    cones_kinetic,
    fem25d,
)
from kilndesigner.v2.heat import (
    draft as draft_mod,
)
from kilndesigner.v2.heat import (
    firing as v2_firing,
)
from kilndesigner.v2.heat import (
    gas as gas_mod,
)
from kilndesigner.v2.heat import (
    partial_lid as v2_partial_lid,
)
from kilndesigner.v2.heat import (
    setting as v2_setting,
)
from kilndesigner.v2.heat import (
    stacked as v2_stacked,
)
from kilndesigner.v2.heat.from_spec import (
    Load as V2HeatLoad,
)
from kilndesigner.v2.heat.from_spec import (
    draft_path_from_spec,
    geometry_summary_from_spec,
    heat_model_from_spec,
)
from kilndesigner.v2.hot import hot_profiles
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, BagWallSpec, Band, KilnSpec, load_spec
from kilndesigner.v2.statics import dome as statics_dome
from kilndesigner.v2.statics import rigid as statics_rigid
from kilndesigner.v2.statics.from_spec import statics_from_spec

from .common import (
    BTU_HR,
    FT3_M3,
    IN_TO_M,
    OUT_DIR,
    PLOTS_DIR,
    RESOLVED_DIR,
    Line2D,
    _append_summary,
    _write_table,
    plt,
)
from .design_rules import _write_design_rules


def _eval_groundhog(
    base_path: Path,
    overrides: Mapping[str, str],
    *,
    kiln_id: str,
    sweep: str,
    label: str,
    param_val: float,
) -> dict[str, Any]:
    k: Any = build.varied(base_path, dict(overrides)) if overrides else build.load(base_path)
    g = groundhog.HogGeometry.of(k)
    t_k = float(k.rating.temperature.kelvin())
    st = groundhog_heat.steady_loss(k, t_k)
    gp = groundhog_heat.gas_path(k, t_k)
    row_el = groundhog_heat.rows(g)
    row_k_hi = float(row_el.k)
    row_k_lo = float(row_el.k_lo) if row_el.k_lo is not None else row_k_hi
    mc = float(k.fire.moisture.number())
    fr = groundhog_heat.fire(k, loaded=True, paced=False, limit_hours=36.0)
    fire_time_h = float(fr.points[-1].time) / 3600.0
    peak_c = float(fr.points[-1].chamber) - 273.15
    dry_wood_kg = float(fr.fuel_burned)
    as_fired_kg = dry_wood_kg / max(1.0 - mc, 1e-6)
    net_heat_mj = sum(float(s.heat) for s in fr.stokes) * float(firing.STEP_SECONDS) / 1e6
    ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))
    vault_kw = float(st.parts["vault"].heat_flow) / 1000.0
    floor_kw = (
        float(st.parts["firebox floor"].heat_flow) + float(st.parts["ware floor"].heat_flow)
    ) / 1000.0
    return {
        "kiln_id": kiln_id,
        "sweep": sweep,
        "label": label,
        "param_val": round(param_val, 3),
        "chimney_height_ft": round(g.chimney_height / 0.3048, 2),
        "vault_total_in": round(g.vault / IN_TO_M, 2),
        "setting_rows": int(g.setting_along),
        "steady_loss_kW": round(float(st.total) / 1000.0, 2),
        "vault_share_pct": round(vault_kw / max(float(st.total) / 1000.0, 1e-6) * 100.0, 1),
        "floor_share_pct": round(floor_kw / max(float(st.total) / 1000.0, 1e-6) * 100.0, 1),
        "settled_lift_Pa": round(float(gp.lift), 2),
        "settled_air_kg_s": round(float(gp.air), 4),
        "settled_gas_C": round(float(gp.gas_temperature) - 273.15, 1),
        "settled_stack_top_C": round(float(gp.top) - 273.15, 1),
        "clearance_vel_m_s": round(float(gp.clearance_velocity), 2),
        "residence_s": round(float(gp.residence), 3),
        "row_drag_k_hi": round(row_k_hi, 2),
        "row_drag_k_lo": round(row_k_lo, 2),
        "reached": bool(fr.reached),
        "fire_time_h": round(fire_time_h, 2),
        "peak_C": round(peak_c, 1),
        "dry_wood_kg": round(dry_wood_kg, 1),
        "as_fired_wood_kg": round(as_fired_kg, 1),
        "net_heat_MJ": round(net_heat_mj, 1),
        "spec_energy_MJ_kg_ware": round(net_heat_mj / max(ware_kg, 1e-6), 2),
    }


def _plot_wave71(gh_rows: list[dict[str, Any]], re_rows: list[dict[str, Any]]) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.2, 5.8), dpi=160, constrained_layout=True)

    # 71A-Left: Chimney height sweep across the 3 Groundhogs
    gh_styles = (
        ("meaders-groundhog", "#2563eb", "o", "David Meaders (5x10 ft)"),
        ("meaders-cheever", "#dc2626", "s", "Cheever Meaders (5x12 ft)"),
        ("groundhog-basic", "#059669", "^", "Olsen Basic (8x16 ft)"),
    )
    ax1.axvline(8.0, color="#64748b", linestyle=":", lw=1.2, label="Baseline Stack (8 ft)")
    for kid, col, mk, lbl in gh_styles:
        sub = sorted(
            [r for r in gh_rows if r["kiln_id"] == kid and r["sweep"] == "chimney_height"],
            key=lambda r: float(r["param_val"]),
        )
        xs = [float(r["param_val"]) for r in sub]
        ys = [float(r["dry_wood_kg"]) for r in sub]
        ax1.plot(xs, ys, color=col, marker=mk, ms=6.0, lw=2.0, label=lbl)
        if sub:
            ax1.annotate(
                f"{sub[0]['fire_time_h']:.1f}h",
                (xs[0], ys[0]),
                textcoords="offset points",
                xytext=(-14, 7),
                fontsize=7.3,
                color=col,
            )
            ax1.annotate(
                f"{sub[-1]['fire_time_h']:.1f}h",
                (xs[-1], ys[-1]),
                textcoords="offset points",
                xytext=(4, -9),
                fontsize=7.3,
                color=col,
            )
    ax1.set_title(
        "71A-Left: Groundhog Triad Chimney Scaling (6-15 ft)\n"
        "(Dry Wood Burn & Unthrottled Cone 10 Climb Times)"
    )
    ax1.set_xlabel("Chimney Height Above Ware Floor (ft)")
    ax1.set_ylabel("Dry Wood Burned to Cone 10 (kg)")
    ax1.set_xlim(5.2, 16.4)
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.4, loc="upper right", framealpha=0.92)

    # 71A-Right: Meaders Groundhog Lever Scorecard
    lever_order = [
        ("vault_4.5in", "4.5in Dense Vault"),
        ("vault_7.0in_base", "7.0in Dense (Base)"),
        ("vault_9.0in", "9.0in Dense Vault"),
        ("vault_9.0in_ifb26", "9.0in IFB K-26 Vault"),
        ("dry_wood_10pct", "Dry Wood (10% MC)"),
        ("ground_hours_6", "Early Soak (6h Ground)"),
        ("ground_hours_96", "Long Soak (96h Ground)"),
        ("setting_rows_6", "Dense Pack (6 Rows)"),
    ]
    sel = []
    for k_lbl, disp in lever_order:
        hit = next((r for r in gh_rows if r["label"] == k_lbl), None)
        if hit is not None:
            sel.append((disp, float(hit["dry_wood_kg"]), float(hit["steady_loss_kW"])))
    y_pos = np.arange(len(sel))
    bars = ax2.barh(
        y_pos,
        [s[1] for s in sel],
        color=["#ea580c" if "IFB" not in s[0] and "Dry" not in s[0] else "#0284c7" for s in sel],
        alpha=0.88,
        height=0.62,
    )
    for idx, (bar, (_, wkg, kw)) in enumerate(zip(bars, sel, strict=True)):
        ax2.text(
            wkg + 12.0,
            bar.get_y() + bar.get_height() / 2.0,
            f"{wkg:.0f} kg ({kw:.1f} kW)",
            va="center",
            ha="left",
            fontsize=7.4,
            color="#0f172a",
        )
        _ = idx
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels([s[0] for s in sel], fontsize=8.0)
    ax2.invert_yaxis()
    ax2.set_xlim(0.0, max(s[1] for s in sel) * 1.32)
    ax2.set_xlabel("Dry Wood Burned to Cone 10 (kg)")
    ax2.set_title(
        "71A-Right: Meaders Groundhog Design Levers\n(Dry Wood Mass & Cone 10 Steady Shell Loss)"
    )
    ax2.grid(axis="x", alpha=0.28)

    # 71B: Polygonal Electric Top-Loader Scaling
    wall_styles = (
        (2.5, "#dc2626", "o", "2.5 in IFB K-23"),
        (3.0, "#2563eb", "s", "3.0 in IFB K-23 (Skutt Std)"),
        (4.5, "#059669", "^", "4.5 in IFB K-23"),
    )
    for w_in, col, mk, lbl in wall_styles:
        sub = sorted(
            [
                r
                for r in re_rows
                if r["sweep"] == "sides_x_wall" and abs(float(r["wall_in"]) - w_in) < 0.08
            ],
            key=lambda r: float(r["chamber_vol_m3"]),
        )
        xs = [float(r["chamber_vol_ft3"]) for r in sub]
        ys = [float(r["loss_kW_per_m3"]) for r in sub]
        ax3.plot(xs, ys, color=col, marker=mk, ms=6.0, lw=2.0, label=lbl)
        if w_in == 3.0:
            for r in (sub[0], sub[2], sub[-1]):
                ax3.annotate(
                    f"{int(r['sides'])}-side",
                    (float(r["chamber_vol_ft3"]), float(r["loss_kW_per_m3"])),
                    textcoords="offset points",
                    xytext=(4, 6),
                    fontsize=7.3,
                    color=col,
                )
    lid45 = next((r for r in re_rows if r["label"] == "lid4.5_flr3"), None)
    flr45 = next((r for r in re_rows if r["label"] == "lid3_flr4.5"), None)
    base_lv = next((r for r in re_rows if r["label"] == "lid3_flr3"), None)
    if lid45 and flr45 and base_lv:
        note = (
            f"12-side Slab Asymmetry (3in Wall):\n"
            f"Base 3/3 in: {base_lv['steady_loss_kW']:.2f} kW\n"
            f"4.5in Lid / 3in Flr: {lid45['steady_loss_kW']:.2f} kW\n"
            f"3in Lid / 4.5in Flr: {flr45['steady_loss_kW']:.2f} kW"
        )
        ax3.text(
            0.97,
            0.62,
            note,
            transform=ax3.transAxes,
            ha="right",
            va="top",
            fontsize=7.3,
            bbox={"boxstyle": "round,pad=0.35", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )
    ax3.set_title(
        "71B: Polygonal Electric Scaling (8-16 Sides x Wall)\n"
        "(Constant Power/Volume Density & Lid-vs-Floor Thickening)"
    )
    ax3.set_xlabel("Interior Chamber Volume (ft3)")
    ax3.set_ylabel("Steady Cone 10 Loss Density (kW/m3)")
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.4, loc="upper right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave71_groundhog_triad_and_round_electric.png", dpi=160)
    plt.close(fig)


def run_wave71() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    # 71A: Southern Groundhog Triad Hydraulics & Firing
    gh_ids = ("meaders-groundhog", "meaders-cheever", "groundhog-basic")
    gh_paths = {kid: RESOLVED_DIR / f"{kid}.yaml" for kid in gh_ids}
    gh_rows: list[dict[str, Any]] = []
    for kid in gh_ids:
        b = gh_paths[kid]
        for h_ft in (6.0, 8.0, 10.0, 12.0, 15.0):
            ov = {} if abs(h_ft - 8.0) < 0.05 else {"chimney.height": f"{h_ft:.0f} ft"}
            gh_rows.append(
                _eval_groundhog(
                    b,
                    ov,
                    kiln_id=kid,
                    sweep="chimney_height",
                    label=f"{kid}_ch{int(h_ft)}ft",
                    param_val=h_ft,
                )
            )
    mh = gh_paths["meaders-groundhog"]
    for lbl, ov, pval in (
        ("vault_4.5in", {"chamber.over": "0 in"}, 4.5),
        ("vault_7.0in_base", {}, 7.0),
        ("vault_9.0in", {"chamber.over": "4.5 in"}, 9.0),
        (
            "vault_9.0in_ifb26",
            {
                "chamber.over": "4.5 in",
                "chamber.material": "ifb-k26",
                "ends.material": "ifb-k26",
            },
            9.0,
        ),
        ("dry_wood_10pct", {"fire.moisture": "0.10"}, 10.0),
    ):
        gh_rows.append(
            _eval_groundhog(
                mh,
                ov,
                kiln_id="meaders-groundhog",
                sweep="vault_and_wood",
                label=lbl,
                param_val=pval,
            )
        )
    for hrs in (6, 24, 48, 96):
        gh_rows.append(
            _eval_groundhog(
                mh,
                {"floor.ground_hours": f"{hrs} h"},
                kiln_id="meaders-groundhog",
                sweep="ground_hours",
                label=f"ground_hours_{hrs}",
                param_val=float(hrs),
            )
        )
    for rows_n in (2, 4, 5, 6):
        gh_rows.append(
            _eval_groundhog(
                mh,
                {"setting.along": str(rows_n)},
                kiln_id="meaders-groundhog",
                sweep="setting_rows",
                label=f"setting_rows_{rows_n}",
                param_val=float(rows_n),
            )
        )

    # 71B: Polygonal Electric Top-Loader Scaling
    re_path = RESOLVED_DIR / "skutt-km-1227-3.yaml"
    re_base: Any = build.load(re_path)
    g_base = round_electric.Geometry.of(re_base)
    vol_base = float(g_base.chamber_volume)
    p_base = float(si(re_base.elements.power.quantity("[power]"), "W"))
    ware_base_lb = float(si(re_base.load.ware.quantity("[mass]"), "lb"))
    shelf_base_lb = float(si(re_base.load.shelves.quantity("[mass]"), "lb"))

    re_rows: list[dict[str, Any]] = []
    for sides in (8, 10, 12, 14, 16):
        for w_in in (2.5, 3.0, 4.5):
            k_geom: Any = build.varied(
                re_path, {"chamber.sides": str(sides), "chamber.wall": f"{w_in} in"}
            )
            g = round_electric.Geometry.of(k_geom)
            ratio = float(g.chamber_volume) / vol_base
            k: Any = build.varied(
                re_path,
                {
                    "chamber.sides": str(sides),
                    "chamber.wall": f"{w_in} in",
                    "elements.power": f"{p_base * ratio:.1f} W",
                    "load.ware": f"{ware_base_lb * ratio:.2f} lb",
                    "load.shelves": f"{shelf_base_lb * ratio:.2f} lb",
                },
            )
            t_k = float(k.rating.temperature.kelvin())
            st = round_heat.steady_loss(k, t_k)
            fr = round_heat.fire_at_full_power(k, loaded=True, limit_hours=24.0)
            p_kw = float(si(k.elements.power.quantity("[power]"), "W")) / 1000.0
            time_h = float(fr.points[-1].time) / 3600.0
            energy_kwh = p_kw * time_h
            ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))
            s_kw = float(st.total) / 1000.0
            re_rows.append(
                {
                    "sweep": "sides_x_wall",
                    "label": f"{sides}side_w{w_in}",
                    "sides": sides,
                    "wall_in": w_in,
                    "lid_in": round(g.lid / IN_TO_M, 2),
                    "floor_in": round(g.floor / IN_TO_M, 2),
                    "opening_in": round(g.opening / IN_TO_M, 2),
                    "chamber_vol_m3": round(g.chamber_volume, 4),
                    "chamber_vol_ft3": round(g.chamber_volume / FT3_M3, 2),
                    "wall_bricks": int(g.wall_bricks),
                    "power_kW": round(p_kw, 2),
                    "steady_loss_kW": round(s_kw, 2),
                    "loss_kW_per_m3": round(s_kw / g.chamber_volume, 2),
                    "wall_share_pct": round(st.parts["wall"].heat_flow / st.total * 100.0, 1),
                    "lid_share_pct": round(st.parts["lid"].heat_flow / st.total * 100.0, 1),
                    "floor_share_pct": round(st.parts["floor"].heat_flow / st.total * 100.0, 1),
                    "max_skin_C": round(max(r.surface for r in st.parts.values()) - 273.15, 1),
                    "reached": bool(fr.reached),
                    "time_h": round(time_h, 2),
                    "final_rate_K_h": round(float(fr.final_rate), 1),
                    "energy_kWh": round(energy_kwh, 2),
                    "spec_energy_kWh_kg_ware": round(energy_kwh / max(ware_kg, 1e-6), 3),
                }
            )
    for lbl, lid_s, flr_s in (
        ("lid2.5_flr2.5", "2.5 in", "2.5 in"),
        ("lid3_flr3", "3 in", "3 in"),
        ("lid4.5_flr4.5", "4.5 in", "4.5 in"),
        ("lid4.5_flr3", "4.5 in", "3 in"),
        ("lid3_flr4.5", "3 in", "4.5 in"),
    ):
        k: Any = build.varied(re_path, {"lid.thickness": lid_s, "floor.thickness": flr_s})
        g = round_electric.Geometry.of(k)
        t_k = float(k.rating.temperature.kelvin())
        st = round_heat.steady_loss(k, t_k)
        fr = round_heat.fire_at_full_power(k, loaded=True, limit_hours=24.0)
        p_kw = float(si(k.elements.power.quantity("[power]"), "W")) / 1000.0
        time_h = float(fr.points[-1].time) / 3600.0
        energy_kwh = p_kw * time_h
        ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))
        s_kw = float(st.total) / 1000.0
        re_rows.append(
            {
                "sweep": "lid_vs_floor",
                "label": lbl,
                "sides": int(g.sides),
                "wall_in": round(g.wall / IN_TO_M, 2),
                "lid_in": round(g.lid / IN_TO_M, 2),
                "floor_in": round(g.floor / IN_TO_M, 2),
                "opening_in": round(g.opening / IN_TO_M, 2),
                "chamber_vol_m3": round(g.chamber_volume, 4),
                "chamber_vol_ft3": round(g.chamber_volume / FT3_M3, 2),
                "wall_bricks": int(g.wall_bricks),
                "power_kW": round(p_kw, 2),
                "steady_loss_kW": round(s_kw, 2),
                "loss_kW_per_m3": round(s_kw / g.chamber_volume, 2),
                "wall_share_pct": round(st.parts["wall"].heat_flow / st.total * 100.0, 1),
                "lid_share_pct": round(st.parts["lid"].heat_flow / st.total * 100.0, 1),
                "floor_share_pct": round(st.parts["floor"].heat_flow / st.total * 100.0, 1),
                "max_skin_C": round(max(r.surface for r in st.parts.values()) - 273.15, 1),
                "reached": bool(fr.reached),
                "time_h": round(time_h, 2),
                "final_rate_K_h": round(float(fr.final_rate), 1),
                "energy_kWh": round(energy_kwh, 2),
                "spec_energy_kWh_kg_ware": round(energy_kwh / max(ware_kg, 1e-6), 3),
            }
        )

    _write_table(gh_rows, "wave71_groundhog_triad_sweeps")
    _write_table(re_rows, "wave71_round_electric_scaling")
    _plot_wave71(gh_rows, re_rows)
    _write_design_rules()

    lines = [
        "## Wave 71 — Southern Groundhog Triad & Polygonal Electric Top-Loader Scaling",
        "",
        f"- **Evaluated:** `{len(gh_rows)}` groundhog hydraulic/firing sweeps"
        f" (`meaders-groundhog`, `meaders-cheever`, `groundhog-basic`) + `{len(re_rows)}`"
        " polygonal round-electric scaling runs (`8..16` sides x `2.5..4.5 in` walls).",
        "- **Outputs:** `wave71_groundhog_triad_sweeps.csv/.json`,"
        " `wave71_round_electric_scaling.csv/.json`,"
        " `plots/wave71_groundhog_triad_and_round_electric.png`.",
        "",
        "| Kiln ID | Stack (ft) | Lift (Pa) | Steady (kW) | Climb (h) | Dry Wood (kg) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in [
        x for x in gh_rows if x["sweep"] == "chimney_height" and abs(x["param_val"] - 8.0) < 0.1
    ]:
        lines.append(
            f"| `{r['kiln_id']}` | {r['chimney_height_ft']} | {r['settled_lift_Pa']}"
            f" | {r['steady_loss_kW']} | {r['fire_time_h']} | {r['dry_wood_kg']} |"
        )
    _append_summary("<!-- START:WAVE71 -->", "\n".join(lines))
    print(f"Wave 71 complete: {len(gh_rows)} groundhog + {len(re_rows)} electric -> {OUT_DIR}")
    return 0


def _plot_wave72(
    surf_rows: list[dict[str, Any]],
    ray_rows: list[dict[str, Any]],
    sch_rows: list[dict[str, Any]],
    furn_rows: list[dict[str, Any]],
) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.2, 5.8), dpi=160, constrained_layout=True)

    # 72A: Emissivity vs Heat Loss & Skin Temp + 27-Kiln Rayleigh summary
    wall_styles = (
        ("2.5in-ifb-k23", "vertical", "#2563eb", "o", "-", "2.5in IFB K-23 (Vertical)"),
        ("2.5in-ifb-k23", "facing_up", "#0891b2", "^", "--", "2.5in IFB K-23 (Lid Up)"),
        ("4.5in-ifb-k26", "vertical", "#059669", "s", "-", "4.5in IFB K-26 (Vertical)"),
        ("9.0in-dense", "vertical", "#dc2626", "D", "-", "9.0in Dense Brick (Vertical)"),
    )
    for wall_s, orient_s, col, mk, ls, lbl in wall_styles:
        sub = sorted(
            [r for r in surf_rows if r["wall"] == wall_s and r["orientation"] == orient_s],
            key=lambda r: float(r["emissivity"]),
        )
        xs = [float(r["heat_flux_W_m2"]) / 1000.0 for r in sub]
        ys = [float(r["skin_C"]) for r in sub]
        ax1.plot(xs, ys, color=col, marker=mk, ls=ls, ms=5.5, lw=1.9, label=lbl)
        if sub:
            dx_top, dy_top = (8, -2) if orient_s == "facing_up" else (-4, 6)
            dx_bot, dy_bot = (8, -4) if orient_s == "facing_up" else (-14, -12)
            ax1.annotate(
                f"eps={sub[0]['emissivity']:.2f}",
                (xs[0], ys[0]),
                textcoords="offset points",
                xytext=(dx_top, dy_top),
                fontsize=7.0,
                color=col,
            )
            ax1.annotate(
                f"eps={sub[-1]['emissivity']:.2f}",
                (xs[-1], ys[-1]),
                textcoords="offset points",
                xytext=(dx_bot, dy_bot),
                fontsize=7.0,
                color=col,
            )
    tot_f = sum(int(r["air_faces"]) for r in ray_rows)
    ok_f = sum(int(r["in_range_faces"]) for r in ray_rows)
    out_k = sum(1 for r in ray_rows if int(r["out_of_range_faces"]) > 0)
    ax1.text(
        0.97,
        0.04,
        f"27-Kiln Still-Air Rayleigh Audit:\n"
        f"{ok_f}/{tot_f} exterior faces inside Jaffer/C-C bounds\n"
        f"({out_k}/27 kilns with >=1 bounded outlier face)",
        transform=ax1.transAxes,
        ha="right",
        va="bottom",
        fontsize=7.3,
        bbox={"boxstyle": "round,pad=0.32", "fc": "#f8fafc", "ec": "#cbd5e1"},
    )
    ax1.set_title(
        "72A: Shell Jacket Emissivity Paradox (eps=0.20..0.93)\n"
        "(Bright Stainless Cuts Flux Slightly but Raises Skin Temp)"
    )
    ax1.set_xlabel("Exterior Wall Heat Flux at 1285 C (kW/m2)")
    ax1.set_ylabel("Exterior Jacket / Brick Surface Temp (C)")
    ax1.set_xlim(2.15, 6.20)
    ax1.set_ylim(140.0, 445.0)
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.2, loc="upper left", framealpha=0.92)

    # 72B-Left: Preset Controller Rate-Only vs Exact Orton Arrhenius Cones
    presets = [
        ("bisque_cone_06", "Bisque 06"),
        ("glaze_cone_6", "Glaze C6"),
        ("glaze_cone_10_reduction", "Glaze C10 Red"),
        ("wood_slow_cone_10", "Wood Slow C10"),
        ("fast_fire_cone_10", "Fast-Fire C10"),
    ]
    x_idx = np.arange(len(presets))
    w_bar = 0.25
    holds = [(0, "#2563eb", "+0m Hold"), (30, "#f59e0b", "+30m Hold"), (60, "#dc2626", "+60m Hold")]
    ax2.axhline(0.0, color="#334155", lw=1.0, ls="--")
    for idx_h, (hold_m, col, h_lbl) in enumerate(holds):
        vals = []
        for pkey, _ in presets:
            hit = next(
                (r for r in sch_rows if r["preset"] == pkey and int(r["extra_hold_min"]) == hold_m),
                None,
            )
            vals.append(float(hit["drift_vs_controller"]) if hit else 0.0)
        offset = (idx_h - 1) * w_bar
        bs = ax2.bar(x_idx + offset, vals, width=w_bar, color=col, alpha=0.88, label=h_lbl)
        for b, v in zip(bs, vals, strict=True):
            ax2.text(
                b.get_x() + b.get_width() / 2.0,
                v + (0.04 if v >= 0.0 else -0.09),
                f"{v:+.2f}",
                ha="center",
                va="bottom" if v >= 0.0 else "top",
                fontsize=6.7,
            )
    ax2.set_xticks(x_idx)
    ax2.set_xticklabels([p[1] for p in presets], rotation=14, ha="right", fontsize=8.0)
    ax2.set_ylabel("Arrhenius True Cone minus Rate-Only Cone")
    ax2.set_title(
        "72B-Left: Controller Preset Rate-Only vs Arrhenius\n"
        "(Includes Hold & Controlled-Cool Heat Work)"
    )
    ax2.grid(axis="y", alpha=0.28)
    ax2.legend(fontsize=7.3, loc="upper left", framealpha=0.92)

    # 72B-Right: 85-Kiln Archive Furniture Scaling
    nom = [
        r
        for r in furn_rows
        if r["mode"] == "archive_nominal"
        and float(r["stacking_volume_m3"]) > 0.0
        and float(r["total_thermal_load_kg"]) > 0.0
    ]
    ratios = [float(r["ware_to_furniture_ratio"] or 1.0) for r in nom]
    sc = ax3.scatter(
        [float(r["stacking_volume_m3"]) for r in nom],
        [float(r["total_thermal_load_kg"]) for r in nom],
        c=ratios,
        cmap="viridis",
        s=48,
        alpha=0.88,
        edgecolor="white",
        linewidth=0.5,
    )
    cbar = fig.colorbar(sc, ax=ax3, pad=0.02)
    cbar.set_label("Ware / Furniture Mass Ratio", fontsize=7.8)
    for kname, dy in (
        ("example-round-electric", 8),
        ("olsen-kit-50", -12),
        ("bidai", -12),
    ):
        hit = next((r for r in nom if r["kiln_id"] == kname), None)
        if hit is not None:
            ax3.annotate(
                f"{kname} ({hit['total_shelves']} sh)",
                (float(hit["stacking_volume_m3"]), float(hit["total_thermal_load_kg"])),
                textcoords="offset points",
                xytext=(5, dy),
                fontsize=7.2,
            )
    ax3.set_xscale("log")
    ax3.set_yscale("log")
    ax3.set_xlabel("Shelf Stacking Volume (m3, log)")
    ax3.set_ylabel("Ware + Shelf + Post Thermal Load (kg, log)")
    ax3.set_title(
        f"72B-Right: Archive Furniture & Thermal Load Atlas\n"
        f"({len(nom)}/85 Supported Archive Specs at 160 kg/m3, 8in Tier)"
    )
    ax3.grid(which="both", alpha=0.25)

    fig.savefig(PLOTS_DIR / "wave72_surface_physics_schedules_and_furniture.png", dpi=160)
    plt.close(fig)


def run_wave72() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    # 72A-1: Exterior Emissivity & Orientation Sweep
    t_hot_k = 1285.0 + 273.15
    t_amb_k = 21.0 + 273.15
    surf_rows: list[dict[str, Any]] = []
    for w_lbl, mat_id, thk_m in (
        ("2.5in-ifb-k23", "ifb-k23", 2.5 * IN_TO_M),
        ("4.5in-ifb-k26", "ifb-k26", 4.5 * IN_TO_M),
        ("9.0in-dense", "firebrick-medium-duty-smithfield", 9.0 * IN_TO_M),
    ):
        mat = library.material(mat_id)
        orients: tuple[tuple[Literal["vertical", "facing_up", "facing_down"], float], ...] = (
            ("vertical", 0.80),
            ("facing_up", 0.25),
            ("facing_down", 0.30),
        )
        for orient, char_len in orients:
            for j_lbl, eps in (
                ("Bright SS (0.20)", 0.20),
                ("Brushed SS (0.45)", 0.45),
                ("Oxidized Steel (0.75)", 0.75),
                ("Refractory Brick (0.93)", 0.93),
            ):
                surf = StillAirSurface(orient, char_len, eps)
                wr = solve_wall([Slab(mat.id, thk_m, mat.k)], t_hot_k, t_amb_k, surf)
                h_c = float(convection_coefficient(orient, char_len, wr.surface, t_amb_k))
                h_r = float(radiation_coefficient(eps, wr.surface, t_amb_k))
                ra, ra_ok = surf.rayleigh_in_range(wr.surface, t_amb_k)
                surf_rows.append(
                    {
                        "wall": w_lbl,
                        "orientation": orient,
                        "char_len_m": char_len,
                        "jacket": j_lbl,
                        "emissivity": eps,
                        "skin_C": round(float(wr.surface) - 273.15, 1),
                        "heat_flux_W_m2": round(float(wr.heat_flow), 1),
                        "h_conv_W_m2K": round(h_c, 2),
                        "h_rad_W_m2K": round(h_r, 2),
                        "rad_share_pct": round(h_r / max(h_c + h_r, 1e-9) * 100.0, 1),
                        "rayleigh": round(float(ra), 1),
                        "rayleigh_in_range": bool(ra_ok),
                    }
                )

    # 72A-2: Full 27-Kiln Still-Air Rayleigh Audit
    reg_dispatch: dict[str, Callable[[Any], Sequence[firing.Region]]] = {
        "round-electric": round_heat.regions,
        "box-gas": box_gas_heat.regions,
        "updraft-box": updraft_heat.regions,
        "updraft-car": updraft_heat.regions,
        "groundhog": groundhog_heat.regions,
        "fast-fire": fast_fire_heat.regions,
        "climbing": climbing_heat.regions,
        "bizen": bizen_heat.regions,
        "crossdraft": crossdraft_heat.regions,
        "catenary": catenary_heat.regions,
        "box-electric": box_electric_heat.regions,
    }
    ray_rows: list[dict[str, Any]] = []
    for p in sorted(RESOLVED_DIR.glob("*.yaml")):
        k_raw: dict[str, Any] = dict(yaml.safe_load(p.read_text(encoding="utf-8")))
        kind_s = str(k_raw.get("kind", ""))
        k_obj: Any = build.load(p)
        kind_obj = build.kind_of(k_obj)
        t_k = float(k_obj.rating.temperature.kelvin())
        amb_k = float(k_obj.site.ambient.kelvin())
        st = kind_obj.loss(k_obj, t_k)
        regs = reg_dispatch[kind_s](k_obj)
        ra_vals: list[float] = []
        rad_shares: list[float] = []
        bad_faces: list[str] = []
        ok_cnt = 0
        air_cnt = 0
        for reg in regs:
            if not isinstance(reg.surface, StillAirSurface) or reg.name not in st.parts:
                continue
            air_cnt += 1
            t_surf = float(st.parts[reg.name].surface)
            ra, ok = reg.surface.rayleigh_in_range(t_surf, amb_k)
            h_c = float(
                convection_coefficient(reg.surface.orientation, reg.surface.length, t_surf, amb_k)
            )
            h_r = float(radiation_coefficient(reg.surface.emissivity, t_surf, amb_k))
            ra_vals.append(float(ra))
            rad_shares.append(h_r / max(h_c + h_r, 1e-9) * 100.0)
            if ok:
                ok_cnt += 1
            else:
                bad_faces.append(f"{reg.name}({reg.surface.orientation}:Ra={ra:.2e})")
        ray_rows.append(
            {
                "kiln_id": p.stem,
                "kind": kind_s,
                "air_faces": air_cnt,
                "in_range_faces": ok_cnt,
                "out_of_range_faces": air_cnt - ok_cnt,
                "min_ra": f"{min(ra_vals):.2e}" if ra_vals else "",
                "max_ra": f"{max(ra_vals):.2e}" if ra_vals else "",
                "mean_rad_share_pct": round(sum(rad_shares) / len(rad_shares), 1)
                if rad_shares
                else 0.0,
                "max_skin_C": round(max(r.surface for r in st.parts.values()) - 273.15, 1),
                "out_of_range_note": "; ".join(bad_faces),
            }
        )

    # 72B-1: Controller Schedule Presets vs Orton Arrhenius Kinetics
    cone_scale = cones_kinetic.fit_cone_kinetics()
    cone_ord_map = {name: ord_v for name, ord_v, _, _ in cones_kinetic.ORTON_SELF_SUPPORTING_TABLE}
    presets = v2_schedule.preset_schedules()
    sch_rows: list[dict[str, Any]] = []
    for pname, base_segs in presets.items():
        peak_idx = max(range(len(base_segs)), key=lambda i: base_segs[i].target_temp_c)
        for extra_min in (0, 30, 60):
            segs = list(base_segs)
            if extra_min > 0:
                pk = segs[peak_idx]
                segs[peak_idx] = replace(pk, hold_hr=pk.hold_hr + extra_min / 60.0)
            sched = v2_schedule.evaluate_schedule(segs, name=f"{pname}+{extra_min}m")
            pts = sched.points
            # Densify to 60 s steps for exact Arrhenius integration over ramp+hold and full cycle
            t_dense: list[float] = []
            temp_dense: list[float] = []
            for p0, p1 in itertools.pairwise(pts):
                t0_s, t1_s = float(p0["time_hr"]) * 3600.0, float(p1["time_hr"]) * 3600.0
                c0_k, c1_k = float(p0["temp_c"]) + 273.15, float(p1["temp_c"]) + 273.15
                n_steps = max(2, math.ceil((t1_s - t0_s) / 60.0) + 1)
                ts_seg = np.linspace(t0_s, t1_s, n_steps)
                ks_seg = np.linspace(c0_k, c1_k, n_steps)
                if t_dense:
                    t_dense.extend(float(x) for x in ts_seg[1:])
                    temp_dense.extend(float(x) for x in ks_seg[1:])
                else:
                    t_dense.extend(float(x) for x in ts_seg)
                    temp_dense.extend(float(x) for x in ks_seg)
            # Peak-end index (last sample at peak_temp_c before controlled cool)
            peak_c = float(sched.peak_temp_c)
            last_pk_idx = max(i for i, pt in enumerate(pts) if pt["temp_c"] >= peak_c - 0.1)
            t_pk_end_s = float(pts[last_pk_idx]["time_hr"]) * 3600.0
            up_pairs = [
                (ts, tk)
                for ts, tk in zip(t_dense, temp_dense, strict=True)
                if ts <= t_pk_end_s + 1e-6
            ]
            arr_ramp = float(
                cone_scale.cone_of_history([u[0] for u in up_pairs], [u[1] for u in up_pairs])
            )
            arr_full = float(cone_scale.cone_of_history(t_dense, temp_dense))
            est_ord = cone_ord_map.get(sched.estimated_cone or "", math.nan)
            sch_rows.append(
                {
                    "preset": pname,
                    "extra_hold_min": extra_min,
                    "peak_C": round(peak_c, 1),
                    "total_duration_h": round(float(sched.total_duration_hr), 2),
                    "controller_est_cone": sched.estimated_cone or "",
                    "controller_est_ord": round(est_ord, 2) if math.isfinite(est_ord) else None,
                    "arr_ramp_hold_cone": round(arr_ramp, 2),
                    "arr_full_cone": round(arr_full, 2),
                    "cool_heatwork_cones": round(arr_full - arr_ramp, 3),
                    "drift_vs_controller": round(arr_full - est_ord, 2)
                    if math.isfinite(est_ord)
                    else None,
                }
            )

    # 72B-2: 85-Kiln Archive Furniture & Thermal-Load Atlas + Clearance Sensitivity
    furn_rows: list[dict[str, Any]] = []
    spec_paths = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
    for p in spec_paths:
        sp = load_spec(p)
        res = resolve_spec(sp)
        fl = v2_schedule.furniture_from_spec(res.spec)
        furn_rows.append(
            {
                "kiln_id": p.stem,
                "mode": "archive_nominal",
                "clearance_in": 8.0,
                "ware_density_kg_m3": 160.0,
                "shelves_per_layer": int(fl.shelves_per_layer),
                "shelf_layers": int(fl.shelf_layers),
                "total_shelves": int(fl.total_shelves),
                "post_count": int(fl.post_count),
                "stacking_volume_m3": round(float(fl.stacking_volume_m3), 4),
                "furniture_mass_kg": round(float(fl.furniture_mass_kg), 1),
                "ware_mass_kg": round(float(fl.ware_mass_kg), 1),
                "total_thermal_load_kg": round(float(fl.total_thermal_load_kg), 1),
                "ware_to_furniture_ratio": round(
                    float(fl.ware_mass_kg) / float(fl.furniture_mass_kg), 2
                )
                if fl.furniture_mass_kg > 0.0
                else None,
            }
        )
    for rep_id in ("example-round-electric", "olsen-kit-50", "bidai"):
        sp = load_spec(DEFAULT_DESIGN2_DIR / f"{rep_id}.yaml")
        res = resolve_spec(sp)
        for clr_in in (6.0, 8.0, 12.0):
            for dens in (60.0, 160.0, 260.0):
                fl = v2_schedule.furniture_from_spec(
                    res.spec,
                    shelf_clearance_m=clr_in * IN_TO_M,
                    ware_density_kg_m3=dens,
                )
                furn_rows.append(
                    {
                        "kiln_id": rep_id,
                        "mode": "sensitivity_grid",
                        "clearance_in": clr_in,
                        "ware_density_kg_m3": dens,
                        "shelves_per_layer": int(fl.shelves_per_layer),
                        "shelf_layers": int(fl.shelf_layers),
                        "total_shelves": int(fl.total_shelves),
                        "post_count": int(fl.post_count),
                        "stacking_volume_m3": round(float(fl.stacking_volume_m3), 4),
                        "furniture_mass_kg": round(float(fl.furniture_mass_kg), 1),
                        "ware_mass_kg": round(float(fl.ware_mass_kg), 1),
                        "total_thermal_load_kg": round(float(fl.total_thermal_load_kg), 1),
                        "ware_to_furniture_ratio": round(
                            float(fl.ware_mass_kg) / float(fl.furniture_mass_kg), 2
                        )
                        if fl.furniture_mass_kg > 0.0
                        else None,
                    }
                )

    _write_table(surf_rows, "wave72_exterior_surface_and_rayleigh")
    _write_table(ray_rows, "wave72_27kiln_rayleigh_audit")
    _write_table(sch_rows, "wave72_schedule_vs_arrhenius")
    _write_table(furn_rows, "wave72_archive_furniture_atlas")
    _plot_wave72(surf_rows, ray_rows, sch_rows, furn_rows)
    _write_design_rules()

    ok_f = sum(int(r["in_range_faces"]) for r in ray_rows)
    tot_f = sum(int(r["air_faces"]) for r in ray_rows)
    lines = [
        "## Wave 72 — Shell Emissivity, Rayleigh Audit, Schedule Kinetics & Archive Furniture",
        "",
        f"- **Evaluated:** `{len(surf_rows)}` emissivity/orientation states +"
        f" `{len(ray_rows)}` resolved kilns (`{ok_f}/{tot_f}` faces inside Rayleigh bounds)"
        f" + `{len(sch_rows)}` preset controller schedules + `{len(furn_rows)}` furniture layouts.",
        "- **Outputs:** `wave72_exterior_surface_and_rayleigh.csv/.json`,"
        " `wave72_27kiln_rayleigh_audit.csv/.json`, `wave72_schedule_vs_arrhenius.csv/.json`,"
        " `wave72_archive_furniture_atlas.csv/.json`,"
        " `plots/wave72_surface_physics_schedules_and_furniture.png`.",
        "",
        "| Preset | Hold (min) | Peak (C) | Dur (h) | Rate Cone | Arrh Full | Cool Gain | Drift |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for sr in sch_rows:
        lines.append(
            f"| `{sr['preset']}` | {sr['extra_hold_min']} | {sr['peak_C']}"
            f" | {sr['total_duration_h']} | {sr['controller_est_cone']}"
            f" | {sr['arr_full_cone']} | {sr['cool_heatwork_cones']}"
            f" | {sr['drift_vs_controller']} |"
        )
    _append_summary("<!-- START:WAVE72 -->", "\n".join(lines))
    print(
        f"Wave 72 complete: {len(surf_rows)} surf + {len(ray_rows)} ray + "
        f"{len(sch_rows)} sched + {len(furn_rows)} furn -> {OUT_DIR}"
    )
    return 0


def _plot_wave73(
    md_rows: list[dict[str, Any]],
    log_rows: list[dict[str, Any]],
    log_traces: dict[str, tuple[list[float], list[float], list[float], list[float]]],
) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.2, 5.8), dpi=160, constrained_layout=True)

    # 73A-Left: 5x5 Kept Heat Heatmap on olsen-fast-fire (mouths x damper)
    levels = [0.15, 0.30, 0.50, 0.75, 1.00]
    mat = np.zeros((len(levels), len(levels)), dtype=float)
    steady_o = 0.0
    for i_m, m_val in enumerate(levels):
        for j_d, d_val in enumerate(levels):
            hit = next(
                (
                    r
                    for r in md_rows
                    if r["kiln_id"] == "olsen-fast-fire"
                    and abs(float(r["mouths_open"]) - m_val) < 0.02
                    and abs(float(r["damper_open"]) - d_val) < 0.02
                ),
                None,
            )
            if hit is not None:
                mat[i_m, j_d] = float(hit["kept_kW"])
                steady_o = float(hit["steady_loss_kW"])
    im = ax1.imshow(mat, origin="lower", cmap="YlOrRd", aspect="auto")
    cbar = fig.colorbar(im, ax=ax1, pad=0.02)
    cbar.set_label("Kept Heat in Chamber at 1285 C (kW)", fontsize=7.8)
    v_mid = 0.5 * (float(np.min(mat)) + float(np.max(mat)))
    for i_m in range(len(levels)):
        for j_d in range(len(levels)):
            val = float(mat[i_m, j_d])
            tag = "" if val >= steady_o else "\n(stall)"
            ax1.text(
                j_d,
                i_m,
                f"{val:.1f}{tag}",
                ha="center",
                va="center",
                fontsize=7.3,
                fontweight="bold",
                color="white" if val > v_mid else "#0f172a",
            )
    ax1.set_xticks(range(len(levels)))
    ax1.set_xticklabels([f"{round(v * 100)}%" for v in levels])
    ax1.set_yticks(range(len(levels)))
    ax1.set_yticklabels([f"{round(v * 100)}%" for v in levels])
    ax1.set_xlabel("Flue Damper Opening")
    ax1.set_ylabel("Firebox Mouths Open Share")
    ax1.set_title(
        f"73A-Left: Olsen Fast-Fire Mouth x Damper Heat\n(Steady Cone 10 Loss = {steady_o:.1f} kW)"
    )

    # 73A-Right: Mouth-Pinch vs Damper-Pinch Air vs Open-Mouth Glow
    traj_defs = (
        ("olsen-fast-fire", "mouth", "#2563eb", "o", "-", "Olsen: Pinch Mouths (Damper 100%)"),
        ("olsen-fast-fire", "damper", "#0891b2", "s", "--", "Olsen: Pinch Damper (Mouths 100%)"),
        (
            "fast-fire-anderson",
            "mouth",
            "#dc2626",
            "^",
            "-",
            "Anderson 8600ft: Pinch Mouths",
        ),
        (
            "fast-fire-anderson",
            "damper",
            "#ea580c",
            "D",
            "--",
            "Anderson 8600ft: Pinch Damper",
        ),
    )
    for kid, axis_m, col, mk, ls, lbl in traj_defs:
        if axis_m == "mouth":
            sub = sorted(
                [
                    r
                    for r in md_rows
                    if r["kiln_id"] == kid and abs(float(r["damper_open"]) - 1.0) < 0.02
                ],
                key=lambda r: float(r["mouths_open"]),
            )
        else:
            sub = sorted(
                [
                    r
                    for r in md_rows
                    if r["kiln_id"] == kid and abs(float(r["mouths_open"]) - 1.0) < 0.02
                ],
                key=lambda r: float(r["damper_open"]),
            )
        xs = [float(r["air_kg_s"]) for r in sub]
        ys = [float(r["mouths_glow_kW"]) for r in sub]
        ax2.plot(xs, ys, color=col, marker=mk, ls=ls, ms=5.5, lw=1.9, label=lbl)
        if sub and axis_m == "mouth":
            ax2.annotate(
                "15% open",
                (xs[0], ys[0]),
                textcoords="offset points",
                xytext=(6, 4 if kid == "fast-fire-anderson" else -10),
                fontsize=7.0,
                color=col,
            )
    ax2.set_xlabel("Natural-Draft Combustion Air Flow (kg/s)")
    ax2.set_ylabel("Max Blackbody Mouth Radiation Glow (kW)")
    ax2.set_title(
        "73A-Right: Mouth Covering vs Damper Throttling\n"
        "(Mouth Covering Cuts Both Air & Open-Mouth Radiation)"
    )
    ax2.set_ylim(5.0, 94.0)
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.1, loc="center left", framealpha=0.92)

    # 73B: Historical Log Replay & Dry Wood Totals
    for kid, col, title_s in (
        ("olsen-fast-fire", "#2563eb", "Olsen Table A-1 (Sea Level)"),
        ("fast-fire-anderson", "#dc2626", "Anderson Table 5-2 (8,600 ft)"),
    ):
        sim_h, sim_c, ref_h, ref_c = log_traces[kid]
        hit = next(r for r in log_rows if r["kiln_id"] == kid and r["mode"] == "logged_book")
        ax3.plot(
            sim_h,
            sim_c,
            color=col,
            lw=2.0,
            label=f"{title_s}: {hit['dry_wood_kg']:.0f} kg wood",
        )
        ax3.scatter(
            ref_h,
            ref_c,
            facecolors="none",
            edgecolors=col,
            s=42,
            linewidths=1.4,
            label=f"{kid} Printed Readings",
        )
    o_flt = next(
        r for r in log_rows if r["kiln_id"] == "olsen-fast-fire" and r["mode"] == "flat_out"
    )
    o_pcd = next(
        r for r in log_rows if r["kiln_id"] == "olsen-fast-fire" and r["mode"] == "paced_damper"
    )
    o_opn = next(
        r for r in log_rows if r["kiln_id"] == "olsen-fast-fire" and r["mode"] == "paced_open_up"
    )
    o_log = next(
        r for r in log_rows if r["kiln_id"] == "olsen-fast-fire" and r["mode"] == "logged_book"
    )
    box_s = (
        "Olsen Mode Dry Wood (kg):\n"
        f"Flat Out ({o_flt['fire_time_h']:.1f}h): {o_flt['dry_wood_kg']:.0f} kg\n"
        f"Logged ({o_log['fire_time_h']:.1f}h): {o_log['dry_wood_kg']:.0f} kg\n"
        f"Paced Damper: {o_pcd['dry_wood_kg']:.0f} kg\n"
        f"Paced Open-Up: {o_opn['dry_wood_kg']:.0f} kg"
    )
    ax3.text(
        0.97,
        0.04,
        box_s,
        transform=ax3.transAxes,
        ha="right",
        va="bottom",
        fontsize=7.2,
        bbox={"boxstyle": "round,pad=0.32", "fc": "#f8fafc", "ec": "#cbd5e1"},
    )
    ax3.set_xlabel("Firing Elapsed Time (h)")
    ax3.set_ylabel("Chamber Temperature (C)")
    ax3.set_title(
        "73B: Fast-Fire Book-Log Replay & Air Strategies\n"
        "(Open Circles = Olsen Printed Log Temperatures)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.0, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave73_fastfire_control_and_log_replay.png", dpi=160)
    plt.close(fig)


def run_wave73() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    ff_ids = ("olsen-fast-fire", "fast-fire-anderson")
    levels = (0.15, 0.30, 0.50, 0.75, 1.00)
    md_rows: list[dict[str, Any]] = []
    for kid in ff_ids:
        k: Any = build.load(RESOLVED_DIR / f"{kid}.yaml")
        t_k = float(k.rating.temperature.kelvin())
        st = fast_fire_heat.steady_loss(k, t_k)
        steady_kw = float(st.total) / 1000.0
        elev_q = getattr(k.site, "elevation", None)
        elev_ft = float(si(elev_q.quantity("[length]"), "ft")) if elev_q is not None else 0.0
        for m in levels:
            glow_kw = float(fast_fire_heat.mouths_glow(k, t_k, mouths=m)) / 1000.0
            for d in levels:
                gp = fast_fire_heat.gas_path(k, t_k, mouths=m, damper=d)
                damp_pa = float(gp.leg(fast_fire_heat.DAMPER).loss) if d < 1.0 else 0.0
                kept_kw = float(gp.kept) / 1000.0
                md_rows.append(
                    {
                        "kiln_id": kid,
                        "elevation_ft": round(elev_ft, 0),
                        "mouths_open": m,
                        "damper_open": d,
                        "steady_loss_kW": round(steady_kw, 2),
                        "air_kg_s": round(float(gp.air), 4),
                        "fuel_kg_h": round(float(gp.fuel) * 3600.0, 2),
                        "heat_kW": round(float(gp.heat) / 1000.0, 2),
                        "kept_kW": round(kept_kw, 2),
                        "surplus_kW": round(kept_kw - steady_kw, 2),
                        "lift_Pa": round(float(gp.lift), 2),
                        "damper_loss_Pa": round(damp_pa, 2),
                        "residence_s": round(float(gp.residence), 3),
                        "clearance_vel_m_s": round(float(gp.clearance_velocity), 2),
                        "gas_C": round(float(gp.gas_temperature) - 273.15, 1),
                        "stack_top_C": round(float(gp.top) - 273.15, 1),
                        "mouths_glow_kW": round(glow_kw, 2),
                        "glow_pct_of_kept": round(glow_kw / max(kept_kw, 1e-6) * 100.0, 1),
                    }
                )

    log_rows: list[dict[str, Any]] = []
    log_traces: dict[str, tuple[list[float], list[float], list[float], list[float]]] = {}
    modes = (
        ("flat_out", False, False, False),
        ("paced_damper", True, False, False),
        ("paced_open_up", True, False, True),
        ("logged_book", False, True, False),
    )
    for kid in ff_ids:
        k_obj: Any = build.load(RESOLVED_DIR / f"{kid}.yaml")
        mc = float(k_obj.fire.moisture.number())
        ware_kg = float(si(k_obj.load.ware.quantity("[mass]"), "kg"))
        ref_pts = fast_fire_heat.log(k_obj)
        ref_t_s = [float(t_s) for t_s, _ in ref_pts]
        ref_c = [float(tk) - 273.15 for _, tk in ref_pts]
        for m_name, paced_b, logged_b, open_up_b in modes:
            fr = fast_fire_heat.fire(
                k_obj,
                loaded=True,
                paced=paced_b,
                logged=logged_b,
                open_up=open_up_b,
                limit_hours=24.0,
            )
            dry_kg = float(fr.fuel_burned)
            net_mj = sum(float(s.heat) for s in fr.stokes) * float(firing.STEP_SECONDS) / 1e6
            shares = [float(s.share) * 100.0 for s in fr.stokes]
            max_hold_pa = max((float(s.hold) for s in fr.stokes), default=0.0)
            pk_fuel_kgh = max((float(s.fuel) * 3600.0 for s in fr.stokes), default=0.0)
            rmse_c: float | None = None
            if logged_b and ref_pts:
                sim_t_s = [float(pt.time) for pt in fr.points]
                sim_c = [float(pt.chamber) - 273.15 for pt in fr.points]
                interp_c = np.interp(ref_t_s, sim_t_s, sim_c)
                rmse_c = float(np.sqrt(np.mean((interp_c - np.array(ref_c, dtype=float)) ** 2)))
                log_traces[kid] = (
                    [ts / 3600.0 for ts in sim_t_s],
                    sim_c,
                    [ts / 3600.0 for ts in ref_t_s],
                    ref_c,
                )
            log_rows.append(
                {
                    "kiln_id": kid,
                    "mode": m_name,
                    "reached": bool(fr.reached),
                    "fire_time_h": round(float(fr.points[-1].time) / 3600.0, 2),
                    "peak_C": round(float(fr.points[-1].chamber) - 273.15, 1),
                    "dry_wood_kg": round(dry_kg, 1),
                    "as_fired_wood_kg": round(dry_kg / max(1.0 - mc, 1e-6), 1),
                    "net_heat_MJ": round(net_mj, 1),
                    "spec_MJ_kg_ware": round(net_mj / max(ware_kg, 1e-6), 2),
                    "mean_air_share_pct": round(sum(shares) / max(len(shares), 1), 1),
                    "min_air_share_pct": round(min(shares, default=100.0), 1),
                    "max_hold_Pa": round(max_hold_pa, 2),
                    "peak_fuel_kg_h": round(pk_fuel_kgh, 1),
                    "log_rmse_C": round(rmse_c, 2) if rmse_c is not None else None,
                }
            )

    _write_table(md_rows, "wave73_fastfire_mouth_damper_map")
    _write_table(log_rows, "wave73_fastfire_log_replay")
    _plot_wave73(md_rows, log_rows, log_traces)
    _write_design_rules()

    lines = [
        "## Wave 73 — Fast-Fire Mouth x Damper Control Surface & Historical Book-Log Replay",
        "",
        f"- **Evaluated:** `{len(md_rows)}` steady `Mouths x Damper` operating states +"
        f" `{len(log_rows)}` transient `fast_fire_heat.fire` mode comparisons (`flat_out`,"
        " `paced_damper`, `paced_open_up`, `logged_book`).",
        "- **Outputs:** `wave73_fastfire_mouth_damper_map.csv/.json`,"
        " `wave73_fastfire_log_replay.csv/.json`,"
        " `plots/wave73_fastfire_control_and_log_replay.png`.",
        "",
        "| Kiln ID | Mode | Time (h) | Dry Wood (kg) | Mean Air (%) "
        "| Peak Fuel (kg/h) | RMSE (C) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for lr in log_rows:
        rmse_s = f"{lr['log_rmse_C']}" if lr["log_rmse_C"] is not None else "-"
        lines.append(
            f"| `{lr['kiln_id']}` | `{lr['mode']}` | {lr['fire_time_h']}"
            f" | {lr['dry_wood_kg']} | {lr['mean_air_share_pct']}"
            f" | {lr['peak_fuel_kg_h']} | {rmse_s} |"
        )
    _append_summary("<!-- START:WAVE73 -->", "\n".join(lines))
    print(f"Wave 73 complete: {len(md_rows)} map + {len(log_rows)} log runs -> {OUT_DIR}")
    return 0


def _plot_wave74(
    fleet_rows: list[dict[str, Any]],
    ws_rows: list[dict[str, Any]],
    ing_rows: list[dict[str, Any]],
) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.2, 5.8), dpi=160, constrained_layout=True)

    # 74A-Left: 10-Kiln Updraft Fleet Scaling
    base_f = [r for r in fleet_rows if r["sweep"] == "fleet_baseline"]
    for k_lbl, col, mk in (
        ("updraft-box", "#ea580c", "o"),
        ("updraft-car", "#2563eb", "s"),
    ):
        sub = [r for r in base_f if r["kind"] == k_lbl]
        ax1.scatter(
            [float(r["chamber_vol_ft3"]) for r in sub],
            [float(r["spec_MJ_kg_ware"]) for r in sub],
            color=col,
            marker=mk,
            s=60,
            alpha=0.88,
            edgecolor="white",
            linewidth=0.6,
            label=f"{k_lbl} ({len(sub)})",
        )
    ann_74a = {
        "updraft-test-1": (8, 5),
        "olsen-kit-16": (-24, -14),
        "olsen-kit-24": (8, 3),
        "olsen-50-patent": (8, 5),
        "olsen-50-car": (-16, -15),
        "olsen-kit-100": (8, 5),
        "kaneko-car": (-78, 12),
    }
    for r in base_f:
        kid = str(r["kiln_id"])
        if kid in ann_74a:
            dx, dy = ann_74a[kid]
            ax1.annotate(
                f'{kid} ({r["pressure_in_wc"]:.1f}" wc)',
                (float(r["chamber_vol_ft3"]), float(r["spec_MJ_kg_ware"])),
                textcoords="offset points",
                xytext=(dx, dy),
                fontsize=6.9,
            )
    ax1.set_xscale("log")
    ax1.set_xlim(25.0, 950.0)
    ax1.set_ylim(4.65, 8.35)
    ax1.set_xlabel("Interior Chamber Volume (ft3, log)")
    ax1.set_ylabel("Specific Cone 10 Gas Energy (MJ/kg ware)")
    ax1.set_title(
        "74A-Left: 10-Kiln Updraft Fleet Energy & NG Pressure\n"
        "(Box vs Car Archetypes at Cone 10 Full Fire)"
    )
    ax1.grid(which="both", alpha=0.25)
    ax1.legend(fontsize=7.4, loc="upper right", framealpha=0.92)

    # 74A-Mid: Backup Wall Sample Pareto at Cone 10 (1285 C)
    c10_ws = [r for r in ws_rows if r["cone_label"] == "Cone 10"]
    ws_ann_offsets = {
        "ifb-bnz20": (14, 16),
        "ifb-k23": (-66, 18),
        "ifb-k26": (14, 4),
        "calcium-silicate-promasil-1100": (14, -14),
        "kaowool-blanket-8pcf": (-30, 24),
        "cerachem-blanket-8pcf": (-4, -22),
        "firebrick-medium-duty-smithfield": (-32, 16),
    }
    for r in c10_ws:
        margin = r["interface_margin_C"]
        safe = margin is None or float(margin) >= 0.0
        col = "#059669" if safe else "#dc2626"
        mk = "o" if safe else "X"
        x_val = float(r["loss_W_m2"]) / 1000.0
        y_val = float(r["stored_MJ_m2"])
        ax2.scatter(x_val, y_val, color=col, marker=mk, s=75, edgecolor="white", linewidth=0.6)
        bm_name = str(r["backup_material"])
        short = (
            bm_name.replace("calcium-silicate-", "")
            .replace("firebrick-medium-duty-", "dense-")
            .replace("-blanket-8pcf", "-8pcf")
        )
        dx_off, dy_off = ws_ann_offsets.get(bm_name, (6, 6))
        ax2.annotate(
            f"{short}\n(if={r['interface_C']:.0f} C)",
            (x_val, y_val),
            textcoords="offset points",
            xytext=(dx_off, dy_off),
            fontsize=6.8,
            color=col,
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.7},
        )
    ax2.scatter([], [], color="#059669", marker="o", s=60, label="Backup Margin >= 0 C")
    ax2.scatter([], [], color="#dc2626", marker="X", s=65, label="Exceeds Backup Rating")
    ax2.set_xlim(1.02, 2.48)
    ax2.set_ylim(88.0, 121.0)
    ax2.set_xlabel("Steady Wall Heat Loss at 1285 C (kW/m2)")
    ax2.set_ylabel("Kirchhoff Nonlinear Stored Wall Heat (MJ/m2)")
    ax2.set_title(
        "74A-Mid: Olsen 50 4.5in K26 + 2.5in Backup Swap\n"
        "(updraft_heat.wall_sample at 1285 C Hot Face)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="upper left", framealpha=0.92)

    # 74B: Castable Ingredient Library Density vs LOI
    role_colors = {
        "aggregate": "#0284c7",
        "clay": "#059669",
        "cement": "#dc2626",
        "organic": "#d97706",
        "kyanite": "#7c3aed",
        "quartz": "#db2777",
        "lightweight": "#64748b",
    }
    for role, col in role_colors.items():
        sub = [r for r in ing_rows if r["role"] == role and r["density_kg_m3"] is not None]
        if not sub:
            continue
        ax3.scatter(
            [float(r["density_kg_m3"]) for r in sub],
            [float(r["loi_pct"]) for r in sub],
            color=col,
            s=58,
            alpha=0.88,
            edgecolor="white",
            linewidth=0.6,
            label=f"{role} ({len(sub)})",
        )
    ing_ann = {
        "kyanite": ("kyanite (+19.1% vol)", -78, 38),
        "ciment-fondu": ("ciment-fondu (1271 C)", -118, 28),
        "lumnite-mg": ("lumnite-mg (1200 C)", -92, 13),
        "secar-71": ("secar-71 (70% Al)", -36, 48),
        "greenstripe": ("greenstripe (quartz)", -118, 22),
        "dextrin": ("organics (100% LOI)", 10, -4),
    }
    for r in ing_rows:
        iid = str(r["id"])
        if iid in ing_ann and r["density_kg_m3"] is not None:
            txt, dx, dy = ing_ann[iid]
            ax3.annotate(
                txt,
                (float(r["density_kg_m3"]), float(r["loi_pct"])),
                textcoords="offset points",
                xytext=(dx, dy),
                fontsize=6.9,
                arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.7},
            )
    ax3.set_xlim(1100.0, 3850.0)
    ax3.set_ylim(-8.0, 112.0)
    ax3.set_xlabel("Particle Solid Density (kg/m3)")
    ax3.set_ylabel("Firing Loss on Ignition LOI (%)")
    ax3.set_title(
        f"74B: Builder Castable Ingredient Library ({len(ing_rows)} Entries)\n"
        "(Particle Density, Burnout LOI & Kyanite Expansion)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.0, loc="center left", bbox_to_anchor=(0.01, 0.45), framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave74_updraft_fleet_storage_and_ingredients.png", dpi=160)
    plt.close(fig)


def run_wave74() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    # 74A-1: 10-Kiln Updraft Fleet Wall Storage, Venturi Headroom & Firing-Rate Sweeps
    updraft_ids = (
        "olsen-kit-16",
        "olsen-kit-24",
        "olsen-50-patent",
        "olsen-50-car",
        "olsen-kit-100",
        "kaneko-car",
        "updraft-test-1",
        "updraft-test-2",
        "updraft-test-3",
        "updraft-test-4",
    )
    fleet_rows: list[dict[str, Any]] = []
    for kid in updraft_ids:
        p = RESOLVED_DIR / f"{kid}.yaml"
        k_raw: dict[str, Any] = dict(yaml.safe_load(p.read_text(encoding="utf-8")))
        kind_s = str(k_raw.get("kind", ""))
        k_obj: Any = build.load(p)
        g = updraft_kinds.geometry(k_obj)
        t_k = float(k_obj.rating.temperature.kelvin())
        ws = updraft_heat.wall_sample(k_obj, t_k)
        bn = updraft_heat.burners(k_obj)
        st = updraft_heat.steady_loss(k_obj, t_k)
        fr = updraft_heat.fire(k_obj, loaded=True, limit_hours=24.0)
        vol_ft3 = float(g.chamber_volume) / FT3_M3
        inp_kbtu = float(bn.count) * float(bn.each) / BTU_HR / 1000.0
        rate_kbtu_ft3 = inp_kbtu / max(vol_ft3, 1e-6)
        gross_mj = float(fr.power) * float(fr.points[-1].time) / 1e6
        ware_kg = float(si(k_obj.load.ware.quantity("[mass]"), "kg"))
        fleet_rows.append(
            {
                "kiln_id": kid,
                "sweep": "fleet_baseline",
                "kind": kind_s,
                "chamber_vol_m3": round(float(g.chamber_volume), 3),
                "chamber_vol_ft3": round(vol_ft3, 1),
                "burner_count": int(bn.count),
                "burner_model": str(bn.model),
                "input_kBTU_hr": round(inp_kbtu, 1),
                "firing_rate_kBTU_ft3": round(rate_kbtu_ft3, 2),
                "pressure_in_wc": round(float(bn.pressure) / updraft_heat.IN_WC, 2),
                "pressure_util_pct": round(float(bn.each) / float(bn.most) * 100.0, 1),
                "wall_loss_W_m2": round(float(ws.loss), 1),
                "wall_stored_MJ_m2": round(float(ws.stored) / 1e6, 2),
                "wall_interface_C": round(float(ws.interface) - 273.15, 1),
                "wall_cold_C": round(float(ws.cold_face) - 273.15, 1),
                "steady_loss_kW": round(float(st.total) / 1000.0, 2),
                "reached": bool(fr.reached),
                "time_h": round(float(fr.points[-1].time) / 3600.0, 2),
                "final_rate_K_h": round(float(fr.final_rate), 1),
                "gross_MJ": round(gross_mj, 1),
                "spec_MJ_kg_ware": round(gross_mj / max(ware_kg, 1e-6), 2),
            }
        )

    for kid in ("olsen-50-patent", "olsen-50-car", "kaneko-car"):
        p = RESOLVED_DIR / f"{kid}.yaml"
        k_base: Any = build.load(p)
        g_b = updraft_kinds.geometry(k_base)
        bn_b = updraft_heat.burners(k_base)
        max_rate_btu_ft3 = (
            float(bn_b.count) * float(bn_b.most) / BTU_HR / (float(g_b.chamber_volume) / FT3_M3)
        )
        cand_rates = [
            r for r in (5000.0, 7000.0, 9000.0, 11000.0, 13000.0) if r < 0.99 * max_rate_btu_ft3
        ]
        if cand_rates[-1] < 0.94 * max_rate_btu_ft3:
            cand_rates.append(round(0.98 * max_rate_btu_ft3, -1))
        for r_btu in cand_rates:
            k_v: Any = build.varied(p, {"burners.firing_rate": f"{r_btu:.0f} Btu/hr/ft**3"})
            g_v = updraft_kinds.geometry(k_v)
            t_k = float(k_v.rating.temperature.kelvin())
            ws = updraft_heat.wall_sample(k_v, t_k)
            bn = updraft_heat.burners(k_v)
            st = updraft_heat.steady_loss(k_v, t_k)
            fr = updraft_heat.fire(k_v, loaded=True, limit_hours=24.0)
            vol_ft3 = float(g_v.chamber_volume) / FT3_M3
            inp_kbtu = float(bn.count) * float(bn.each) / BTU_HR / 1000.0
            gross_mj = float(fr.power) * float(fr.points[-1].time) / 1e6
            ware_kg = float(si(k_v.load.ware.quantity("[mass]"), "kg"))
            fleet_rows.append(
                {
                    "kiln_id": kid,
                    "sweep": "firing_rate_sweep",
                    "kind": "updraft-car" if "car" in kid else "updraft-box",
                    "chamber_vol_m3": round(float(g_v.chamber_volume), 3),
                    "chamber_vol_ft3": round(vol_ft3, 1),
                    "burner_count": int(bn.count),
                    "burner_model": str(bn.model),
                    "input_kBTU_hr": round(inp_kbtu, 1),
                    "firing_rate_kBTU_ft3": round(r_btu / 1000.0, 2),
                    "pressure_in_wc": round(float(bn.pressure) / updraft_heat.IN_WC, 2),
                    "pressure_util_pct": round(float(bn.each) / float(bn.most) * 100.0, 1),
                    "wall_loss_W_m2": round(float(ws.loss), 1),
                    "wall_stored_MJ_m2": round(float(ws.stored) / 1e6, 2),
                    "wall_interface_C": round(float(ws.interface) - 273.15, 1),
                    "wall_cold_C": round(float(ws.cold_face) - 273.15, 1),
                    "steady_loss_kW": round(float(st.total) / 1000.0, 2),
                    "reached": bool(fr.reached),
                    "time_h": round(float(fr.points[-1].time) / 3600.0, 2),
                    "final_rate_K_h": round(float(fr.final_rate), 1),
                    "gross_MJ": round(gross_mj, 1),
                    "spec_MJ_kg_ware": round(gross_mj / max(ware_kg, 1e-6), 2),
                }
            )

    # 74A-2: Backup Material Swap on olsen-50-patent (4.5in IFB K26 + 2.5in backup)
    p50 = RESOLVED_DIR / "olsen-50-patent.yaml"
    backup_mats = (
        "ifb-bnz20",
        "ifb-k23",
        "ifb-k26",
        "calcium-silicate-promasil-1100",
        "kaowool-blanket-8pcf",
        "cerachem-blanket-8pcf",
        "firebrick-medium-duty-smithfield",
    )
    ws_rows: list[dict[str, Any]] = []
    for bm in backup_mats:
        k_bm: Any = build.varied(p50, {"chamber.backup_material": bm})
        mat_b = library.material(bm)
        max_c = (
            float(si(mat_b.max_service_temperature, "degC"))
            if mat_b.max_service_temperature is not None
            else None
        )
        for c_lbl, hot_c in (("Cone 06", 999.0), ("Cone 6", 1222.0), ("Cone 10", 1285.0)):
            ws = updraft_heat.wall_sample(k_bm, hot_c + 273.15)
            if_c = float(ws.interface) - 273.15
            margin_c = (max_c - if_c) if max_c is not None else None
            ws_rows.append(
                {
                    "kiln_id": "olsen-50-patent",
                    "backup_material": bm,
                    "cone_label": c_lbl,
                    "hot_C": hot_c,
                    "loss_W_m2": round(float(ws.loss), 1),
                    "stored_MJ_m2": round(float(ws.stored) / 1e6, 2),
                    "interface_C": round(if_c, 1),
                    "cold_face_C": round(float(ws.cold_face) - 273.15, 1),
                    "backup_max_service_C": round(max_c, 0) if max_c is not None else None,
                    "interface_margin_C": round(margin_c, 1) if margin_c is not None else None,
                }
            )

    # 74B: Complete Castable Ingredient Library Audit
    ings = castable_ingredients()
    ing_rows: list[dict[str, Any]] = []
    for iid in sorted(ings, key=lambda x: (ings[x].role, x)):
        ing = ings[iid]
        d_raw = (
            float(si(parse_quantity(ing.density, "[mass] / [length] ** 3"), "kg/m**3"))
            if ing.density is not None
            else None
        )
        d_fired = (
            float(si(parse_quantity(ing.fired_density, "[mass] / [length] ** 3"), "kg/m**3"))
            if ing.fired_density is not None
            else None
        )
        vol_exp_pct = (
            round((d_raw / d_fired - 1.0) * 100.0, 1)
            if (d_raw is not None and d_fired is not None and d_fired > 0.0)
            else 0.0
        )
        lim_c = (
            round(float(si(parse_quantity(ing.limit, "[temperature]"), "K")) - 273.15, 0)
            if ing.limit is not None
            else None
        )
        ing_rows.append(
            {
                "id": iid,
                "name": ing.name,
                "role": ing.role,
                "status": ing.status,
                "density_kg_m3": round(d_raw, 1) if d_raw is not None else None,
                "fired_density_kg_m3": round(d_fired, 1) if d_fired is not None else None,
                "vol_expansion_pct": vol_exp_pct,
                "loi_pct": round(100.0 * float(ing.loi), 1),
                "has_free_quartz": bool(ing.quartz) or ing.role == "quartz",
                "quartz_note": ing.quartz or "",
                "limit_C": lim_c,
            }
        )

    _write_table(fleet_rows, "wave74_updraft_fleet_wall_and_burners")
    _write_table(ws_rows, "wave74_updraft_backup_wall_samples")
    _write_table(ing_rows, "wave74_castable_ingredients_atlas")
    _plot_wave74(fleet_rows, ws_rows, ing_rows)
    _write_design_rules()

    base10 = [r for r in fleet_rows if r["sweep"] == "fleet_baseline"]
    lines = [
        "## Wave 74 — 10-Kiln Updraft Fleet, Kirchhoff Wall Storage & Castable Ingredients",
        "",
        f"- **Evaluated:** `{len(base10)}` resolved updraft baselines +"
        f" `{len(fleet_rows) - len(base10)}` burner firing-rate headroom sweeps +"
        f" `{len(ws_rows)}` `updraft_heat.wall_sample` backup configs +"
        f" `{len(ing_rows)}` builder castable ingredients.",
        "- **Outputs:** `wave74_updraft_fleet_wall_and_burners.csv/.json`,"
        " `wave74_updraft_backup_wall_samples.csv/.json`,"
        " `wave74_castable_ingredients_atlas.csv/.json`,"
        " `plots/wave74_updraft_fleet_storage_and_ingredients.png`.",
        "",
        '| Kiln ID | Vol (ft3) | Rate (kBTU/ft3) | Press ("wc) | Stored (MJ/m2) '
        "| Climb (h) | MJ/kg Ware |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in sorted(base10, key=lambda x: float(x["chamber_vol_ft3"])):
        lines.append(
            f"| `{r['kiln_id']}` | {r['chamber_vol_ft3']} | {r['firing_rate_kBTU_ft3']}"
            f" | {r['pressure_in_wc']} | {r['wall_stored_MJ_m2']} | {r['time_h']}"
            f" | {r['spec_MJ_kg_ware']} |"
        )
    _append_summary("<!-- START:WAVE74 -->", "\n".join(lines))
    print(
        f"Wave 74 complete: {len(fleet_rows)} fleet + {len(ws_rows)} wall_sample + "
        f"{len(ing_rows)} ingredients -> {OUT_DIR}"
    )
    return 0


def _eval_crossdraft(
    p: Path,
    overrides: Mapping[str, str],
    *,
    kiln_id: str,
    sweep: str,
    label: str,
    param_val: float,
) -> dict[str, Any]:
    k: Any = build.varied(p, dict(overrides)) if overrides else build.load(p)
    g: Any = build.geometry(k)
    t_k = float(k.rating.temperature.kelvin())
    st = crossdraft_heat.steady_loss(k, t_k)
    gp = crossdraft_heat.gas_path(k, t_k)
    cold_c = float(crossdraft_heat.wall_cold_face(k, t_k)) - 273.15
    fr = crossdraft_heat.fire(k, loaded=True, limit_hours=24.0)
    gross_mj = float(fr.power) * float(fr.points[-1].time) / 1e6
    ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))
    return {
        "kiln_id": kiln_id,
        "sweep": sweep,
        "label": label,
        "param_val": round(param_val, 2),
        "chamber_vol_ft3": round(float(g.chamber_volume) / FT3_M3, 1),
        "chimney_height_ft": round(float(g.chimney_height) / 0.3048, 2),
        "air_ratio": round(float(k.burners.air_ratio.number()), 2),
        "steady_loss_kW": round(float(st.total) / 1000.0, 2),
        "wall_cold_C": round(cold_c, 1),
        "draft_surplus_Pa": round(float(gp.surplus), 2),
        "residence_s": round(float(gp.residence), 3),
        "clearance_vel_m_s": round(float(gp.clearance_velocity), 2),
        "stack_top_C": round(float(gp.top) - 273.15, 1),
        "flame_C": round(float(gp.flame_temperature) - 273.15, 1),
        "h_rad_W_m2K": round(float(gp.radiation), 1),
        "reached": bool(fr.reached),
        "time_h": round(float(fr.points[-1].time) / 3600.0, 2),
        "peak_C": round(float(fr.points[-1].chamber) - 273.15, 1),
        "gross_MJ": round(gross_mj, 1),
        "spec_MJ_kg_ware": round(gross_mj / max(ware_kg, 1e-6), 2),
    }


def _eval_catenary(
    p: Path,
    overrides: Mapping[str, str],
    *,
    sweep: str,
    label: str,
    param_val: float,
) -> dict[str, Any]:
    k: Any = build.varied(p, dict(overrides)) if overrides else build.load(p)
    g: Any = build.geometry(k)
    t_k = float(k.rating.temperature.kelvin())
    st = catenary_heat.steady_loss(k, t_k)
    gp = catenary_heat.gas_path(k, t_k)
    fr = catenary_heat.fire(k, loaded=True, limit_hours=24.0)
    gross_mj = float(fr.power) * float(fr.points[-1].time) / 1e6
    ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))
    max_skin_c = max(float(r.surface) for r in st.parts.values()) - 273.15
    arch_skin_c = float(st.parts["arch"].surface) - 273.15 if "arch" in st.parts else max_skin_c
    return {
        "sweep": sweep,
        "label": label,
        "param_val": round(param_val, 2),
        "chamber_vol_ft3": round(float(g.chamber_volume) / FT3_M3, 1),
        "arch_height_in": round(float(g.height) / IN_TO_M, 1),
        "height_to_span": round(float(g.height) / max(float(g.width), 1e-6), 2),
        "arch_backup_in": round(float(g.arch_backup) / IN_TO_M, 2),
        "chimney_height_ft": round(float(g.chimney_height) / 0.3048, 2),
        "steady_loss_kW": round(float(st.total) / 1000.0, 2),
        "arch_skin_C": round(arch_skin_c, 1),
        "max_skin_C": round(max_skin_c, 1),
        "draft_surplus_Pa": round(float(gp.surplus), 2),
        "residence_s": round(float(gp.residence), 3),
        "reached": bool(fr.reached),
        "time_h": round(float(fr.points[-1].time) / 3600.0, 2),
        "gross_MJ": round(gross_mj, 1),
        "spec_MJ_kg_ware": round(gross_mj / max(ware_kg, 1e-6), 2),
    }


def _plot_wave75(cd_rows: list[dict[str, Any]], cat_rows: list[dict[str, Any]]) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.2, 5.8), dpi=160, constrained_layout=True)

    # 75A-Left: Crossdraft 4-Kiln Chimney Height vs Draft Surplus
    ax1.axhline(0.0, color="#334155", ls="--", lw=1.1, label="0 Pa Neutral Draft Line")
    cd_styles = (
        ("bowen-mountain", "#dc2626", "o", "Bowen Mountain (9in Dense)"),
        ("chappell-domura", "#ea580c", "s", "Chappell Domura (9in Dense)"),
        ("olsen-crossdraft-36", "#2563eb", "^", "Olsen Crossdraft 36 (IFB)"),
        ("pnw-hybrid-crossdraft", "#059669", "D", "PNW Hybrid Crossdraft"),
    )
    for kid, col, mk, lbl in cd_styles:
        sub = sorted(
            [r for r in cd_rows if r["kiln_id"] == kid and r["sweep"] == "chimney_height"],
            key=lambda r: float(r["chimney_height_ft"]),
        )
        xs = [float(r["chimney_height_ft"]) for r in sub]
        ys = [float(r["draft_surplus_Pa"]) for r in sub]
        ax1.plot(xs, ys, color=col, marker=mk, ms=5.5, lw=1.9, label=lbl)
        if sub:
            dy_e = (
                5 if kid == "pnw-hybrid-crossdraft" else (-9 if kid == "olsen-crossdraft-36" else 2)
            )
            ax1.annotate(
                f"{sub[-1]['time_h']:.1f}h" if sub[-1]["reached"] else "stall",
                (xs[-1], ys[-1]),
                textcoords="offset points",
                xytext=(6, dy_e),
                fontsize=7.2,
                color=col,
            )
    ax1.set_xlim(5.0, 22.5)
    ax1.set_xlabel("Chimney Height (ft)")
    ax1.set_ylabel("Full-Fire Cone 10 Draft Surplus (Pa)")
    ax1.set_title(
        "75A-Left: 4-Kiln Crossdraft Chimney Scaling\n"
        "(Stack Height vs Passive Cone 10 Draft Authority)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.2, loc="upper left", framealpha=0.92)

    # 75A-Right: Salt-Kiln Excess Air & 2in Kaowool Backup Impact
    cfg_defs = [
        ("air_0.90_bare", "0.90 Bare", "#7c3aed"),
        ("air_1.10_bare", "1.10 Bare", "#dc2626"),
        ("air_1.30_bare", "1.30 Bare", "#ea580c"),
        ("air_1.10_kaowool2", "1.10+2in Kw", "#059669"),
    ]
    x_k = np.arange(len(cfg_defs))
    w_b = 0.34
    for idx_k, (kid, offset_x, hatch_s, name_s) in enumerate(
        (
            ("bowen-mountain", -0.5 * w_b, "", "Bowen Mtn"),
            ("chappell-domura", 0.5 * w_b, "//", "Chappell"),
        )
    ):
        vals = []
        reached_flags = []
        for c_lbl, _, _ in cfg_defs:
            hit = next((r for r in cd_rows if r["kiln_id"] == kid and r["label"] == c_lbl), None)
            vals.append(float(hit["steady_loss_kW"]) if hit else 0.0)
            reached_flags.append(bool(hit["reached"]) if hit else False)
        bs = ax2.bar(
            x_k + offset_x,
            vals,
            width=w_b,
            color=[c[2] for c in cfg_defs],
            hatch=hatch_s,
            edgecolor="white",
            alpha=0.88,
            label=name_s,
        )
        for b, v, ok_r in zip(bs, vals, reached_flags, strict=True):
            tag = "" if ok_r else "*"
            ax2.text(
                b.get_x() + b.get_width() / 2.0,
                v + 1.4,
                f"{v:.1f}{tag}",
                ha="center",
                va="bottom",
                fontsize=7.1,
            )
        _ = idx_k
    ax2.set_xticks(x_k)
    ax2.set_xticklabels([c[1] for c in cfg_defs], fontsize=8.0)
    ax2.set_ylim(0.0, 92.0)
    ax2.set_ylabel("Steady Cone 10 Shell Loss (kW)")
    ax2.set_title(
        "75A-Right: Dense Salt Crossdraft Air vs 2in Kaowool\n"
        "(* = Stalls Bare Without Backup Insulation)"
    )
    ax2.grid(axis="y", alpha=0.28)
    ax2.legend(fontsize=7.4, loc="upper right", framealpha=0.92)

    # 75B: Catenary Gas Kiln Backup Thickness + Height/Stack Callout
    sub_b = sorted(
        [r for r in cat_rows if r["sweep"] == "arch_backup"],
        key=lambda r: float(r["arch_backup_in"]),
    )
    xb = [float(r["arch_backup_in"]) for r in sub_b]
    yl = [float(r["steady_loss_kW"]) for r in sub_b]
    ys = [float(r["arch_skin_C"]) for r in sub_b]
    l1 = ax3.plot(xb, yl, color="#2563eb", marker="o", ms=6.0, lw=2.0, label="Steady Loss (kW)")
    ax3_r = ax3.twinx()
    l2 = ax3_r.plot(
        xb,
        ys,
        color="#dc2626",
        marker="s",
        ls="--",
        ms=5.5,
        lw=1.9,
        label="Arch Outer Skin (C)",
    )
    h44 = next((r for r in cat_rows if r["label"] == "cat_h44in"), None)
    h64 = next((r for r in cat_rows if r["label"] == "cat_h64in"), None)
    ch6 = next((r for r in cat_rows if r["label"] == "cat_ch6ft"), None)
    ch18 = next((r for r in cat_rows if r["label"] == "cat_ch18ft"), None)
    if h44 and h64 and ch6 and ch18:
        ax3.text(
            0.97,
            0.46,
            f"Catenary Geometry & Draft:\n"
            f"Height 44->64in: {h44['chamber_vol_ft3']:.1f}->{h64['chamber_vol_ft3']:.1f} ft3\n"
            f"Climb: {h44['time_h']:.2f}->{h64['time_h']:.2f} h\n"
            f"Stack 6->18ft: {ch6['draft_surplus_Pa']:+.1f}->{ch18['draft_surplus_Pa']:+.1f} Pa",
            transform=ax3.transAxes,
            ha="right",
            va="center",
            fontsize=7.2,
            bbox={"boxstyle": "round,pad=0.32", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )
    ax3.set_xlabel("Kaowool Arch Backup Blanket Thickness (in)")
    ax3.set_ylabel("Total Cone 10 Steady Shell Loss (kW)", color="#2563eb")
    ax3_r.set_ylabel("Arch Exterior Skin Temp (C)", color="#dc2626")
    ax3.set_title(
        "75B: Catenary Gas Kiln Arch Fiber & Stack Scaling\n"
        "(4.5in JM26 Arch + 0..4in Kaowool Blanket)"
    )
    ax3.grid(alpha=0.28)
    lines_comb = l1 + l2
    ax3.legend(
        lines_comb,
        [ln.get_label() for ln in lines_comb],
        fontsize=7.3,
        loc="upper right",
        framealpha=0.92,
    )

    fig.savefig(PLOTS_DIR / "wave75_crossdraft_fleet_and_catenary_codesign.png", dpi=160)
    plt.close(fig)


def run_wave75() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    cd_ids = (
        "bowen-mountain",
        "chappell-domura",
        "olsen-crossdraft-36",
        "pnw-hybrid-crossdraft",
    )
    cd_rows: list[dict[str, Any]] = []
    for kid in cd_ids:
        p = RESOLVED_DIR / f"{kid}.yaml"
        for h_ft in (6.0, 9.0, 12.0, 16.0, 20.0):
            cd_rows.append(
                _eval_crossdraft(
                    p,
                    {"chimney.height": f"{h_ft:.0f} ft"},
                    kiln_id=kid,
                    sweep="chimney_height",
                    label=f"{kid}_ch{round(h_ft)}ft",
                    param_val=h_ft,
                )
            )
    for kid in ("bowen-mountain", "chappell-domura"):
        p = RESOLVED_DIR / f"{kid}.yaml"
        for lam in ("0.90", "1.10", "1.30"):
            cd_rows.append(
                _eval_crossdraft(
                    p,
                    {"burners.air_ratio": lam},
                    kiln_id=kid,
                    sweep="air_x_backup",
                    label=f"air_{lam}_bare",
                    param_val=float(lam),
                )
            )
        cd_rows.append(
            _eval_crossdraft(
                p,
                {
                    "burners.air_ratio": "1.10",
                    "chamber.backup": "2 in",
                    "chamber.backup_material": "kaowool-blanket-8pcf",
                    "arch.backup": "2 in",
                    "arch.backup_material": "kaowool-blanket-8pcf",
                },
                kiln_id=kid,
                sweep="air_x_backup",
                label="air_1.10_kaowool2",
                param_val=2.0,
            )
        )

    p_cat = RESOLVED_DIR / "example-catenary-gas-kiln.yaml"
    cat_rows: list[dict[str, Any]] = []
    for h_in in (44, 48, 52, 58, 64):
        cat_rows.append(
            _eval_catenary(
                p_cat,
                {"chamber.height": f"{h_in} in"},
                sweep="arch_height",
                label=f"cat_h{h_in}in",
                param_val=float(h_in),
            )
        )
    for bak_in in (0, 1, 2, 3, 4):
        cat_rows.append(
            _eval_catenary(
                p_cat,
                {"arch.backup": f"{bak_in} in"},
                sweep="arch_backup",
                label=f"cat_bak{bak_in}in",
                param_val=float(bak_in),
            )
        )
    for ch_ft in (6, 8, 10, 14, 18):
        cat_rows.append(
            _eval_catenary(
                p_cat,
                {"chimney.height": f"{ch_ft} ft"},
                sweep="chimney_height",
                label=f"cat_ch{ch_ft}ft",
                param_val=float(ch_ft),
            )
        )

    _write_table(cd_rows, "wave75_crossdraft_fleet_sweeps")
    _write_table(cat_rows, "wave75_catenary_codesign")
    _plot_wave75(cd_rows, cat_rows)
    _write_design_rules()

    lines = [
        "## Wave 75 — Crossdraft 4-Kiln Fleet & Catenary Gas Kiln Co-Design",
        "",
        f"- **Evaluated:** `{len(cd_rows)}` crossdraft chimney/excess-air/backup runs +"
        f" `{len(cat_rows)}` catenary arch-height/fiber-backup/chimney co-design runs.",
        "- **Outputs:** `wave75_crossdraft_fleet_sweeps.csv/.json`,"
        " `wave75_catenary_codesign.csv/.json`,"
        " `plots/wave75_crossdraft_fleet_and_catenary_codesign.png`.",
        "",
        "| Kiln / Case | Stack (ft) | Surplus (Pa) | Steady (kW) | Cold (C) | Climb (h) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in [x for x in cd_rows if x["sweep"] == "air_x_backup"]:
        lines.append(
            f"| `{r['kiln_id']} {r['label']}` | {r['chimney_height_ft']}"
            f" | {r['draft_surplus_Pa']} | {r['steady_loss_kW']} | {r['wall_cold_C']}"
            f" | {r['time_h']} |"
        )
    _append_summary("<!-- START:WAVE75 -->", "\n".join(lines))
    print(f"Wave 75 complete: {len(cd_rows)} crossdraft + {len(cat_rows)} catenary -> {OUT_DIR}")
    return 0


def _schedule_trace(preset_name: str) -> tuple[list[float], list[float]]:
    sched = v2_schedule.evaluate_schedule(
        v2_schedule.preset_schedules()[preset_name], name=preset_name
    )
    t_dense: list[float] = []
    temp_dense: list[float] = []
    for p0, p1 in itertools.pairwise(sched.points):
        t0_s, t1_s = float(p0["time_hr"]) * 3600.0, float(p1["time_hr"]) * 3600.0
        c0_k, c1_k = float(p0["temp_c"]) + 273.15, float(p1["temp_c"]) + 273.15
        n_st = max(2, math.ceil((t1_s - t0_s) / 120.0) + 1)
        ts_seg = np.linspace(t0_s, t1_s, n_st)
        ks_seg = np.linspace(c0_k, c1_k, n_st)
        if t_dense:
            t_dense.extend(float(x) for x in ts_seg[1:])
            temp_dense.extend(float(x) for x in ks_seg[1:])
        else:
            t_dense.extend(float(x) for x in ts_seg)
            temp_dense.extend(float(x) for x in ks_seg)
    return t_dense, temp_dense


def _eval_fem(
    spec: KilnSpec,
    *,
    kiln_id: str,
    sweep: str,
    label: str,
    param_val: float,
    times_s: Sequence[float],
    temps_k: Sequence[float],
    mass_flow_kg_s: float,
) -> dict[str, Any]:
    scf = fem25d.spatial_cones_from_firing(spec, times_s, temps_k, mass_flow_kg_s=mass_flow_kg_s)
    t_mat = np.array(scf.temp_field_k, dtype=float)
    spread_c = float(np.max(t_mat) - np.min(t_mat))
    return {
        "kiln_id": kiln_id,
        "draft_regime": scf.draft_regime,
        "sweep": sweep,
        "label": label,
        "param_val": round(param_val, 3),
        "mass_flow_kg_s": mass_flow_kg_s,
        "cone_min": round(float(scf.cone_min), 2),
        "cone_max": round(float(scf.cone_max), 2),
        "delta_cone": round(float(scf.delta_cone), 2),
        "temp_spread_C": round(spread_c, 1),
        "hot_spot": scf.hot_spot,
        "cold_spot": scf.cold_spot,
        "elements": int(scf.elements),
        "dofs": int(scf.dofs),
    }


def _plot_wave76(fem_rows: list[dict[str, Any]], wall_rows: list[dict[str, Any]]) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.2, 5.8), dpi=160, constrained_layout=True)

    # 76A-Left: 2.5D Oseen-FEM Spatial delta_cone vs Mass Flow + Bag-Wall inset
    fem_styles = (
        ("example-electric-front-loader", "#2563eb", "o", "Electric Front-Loader"),
        ("olsen-kit-50", "#ea580c", "s", "Updraft Gas (Olsen 50)"),
        ("example-catenary-gas-kiln", "#059669", "^", "Downdraft Catenary"),
        ("olsen-crossdraft-36", "#dc2626", "D", "Crossdraft 36"),
    )
    for kid, col, mk, lbl in fem_styles:
        sub = sorted(
            [r for r in fem_rows if r["kiln_id"] == kid and r["sweep"] == "mass_flow"],
            key=lambda r: float(r["mass_flow_kg_s"]),
        )
        ax1.plot(
            [float(r["mass_flow_kg_s"]) for r in sub],
            [float(r["delta_cone"]) for r in sub],
            color=col,
            marker=mk,
            ms=5.8,
            lw=2.0,
            label=lbl,
        )
    bw0 = next((r for r in fem_rows if r["label"] == "bag_0pct"), None)
    bw85 = next((r for r in fem_rows if r["label"] == "bag_85pct"), None)
    if bw0 and bw85:
        ax1.text(
            0.03,
            0.52,
            f"Crossdraft 36 Bag-Wall Sweep (0.08 kg/s):\n"
            f"No Bag (0%): {bw0['delta_cone']:.2f} cones ({bw0['temp_spread_C']:.1f} C)\n"
            f"Tall Bag (85%): {bw85['delta_cone']:.2f} cones ({bw85['temp_spread_C']:.1f} C)",
            transform=ax1.transAxes,
            ha="left",
            va="center",
            fontsize=7.2,
            bbox={"boxstyle": "round,pad=0.32", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )
    ax1.set_xscale("log")
    ax1.set_xlabel("Circulation Gas Mass Flow Rate (kg/s, log)")
    ax1.set_ylabel("2.5D FEM Spatial Cone Spread (delta_cone)")
    ax1.set_title(
        "76A-Left: 2.5D Oseen-FEM Cone Uniformity vs Flow\n"
        "(4 Archetypes + Crossdraft Bag-Wall Height Effect)"
    )
    ax1.set_ylim(0.50, 3.55)
    ax1.grid(which="both", alpha=0.25)
    ax1.legend(fontsize=7.2, loc="upper left", framealpha=0.92)

    # 76A-Right: Preset Schedules x 4 Archetypes delta_cone
    sch_defs = [
        ("bisque_cone_06", "Bisque 06"),
        ("glaze_cone_6", "Glaze C6"),
        ("glaze_cone_10_reduction", "C10 Red"),
        ("wood_slow_cone_10", "Wood Slow"),
        ("fast_fire_cone_10", "Fast-Fire"),
    ]
    x_s = np.arange(len(sch_defs))
    w_s = 0.19
    for idx_f, (kid, col, _, lbl) in enumerate(fem_styles):
        vals = []
        for s_key, _ in sch_defs:
            hit = next(
                (
                    r
                    for r in fem_rows
                    if r["kiln_id"] == kid
                    and r["sweep"] == "schedule_preset"
                    and r["label"] == s_key
                ),
                None,
            )
            vals.append(float(hit["delta_cone"]) if hit else 0.0)
        offset = (idx_f - 1.5) * w_s
        ax2.bar(x_s + offset, vals, width=w_s, color=col, alpha=0.88, label=lbl)
    ax2.set_xticks(x_s)
    ax2.set_xticklabels([s[1] for s in sch_defs], rotation=12, ha="right", fontsize=8.0)
    ax2.set_ylabel("Spatial Cone Spread delta_cone (Cones)")
    ax2.set_title(
        "76A-Right: Spatial delta_cone Across 5 Schedules\n"
        "(Constant 0.06 kg/s Flow: Fast-Fire Amplifies Lag)"
    )
    ax2.set_ylim(0.0, 3.45)
    ax2.grid(axis="y", alpha=0.28)
    ax2.legend(fontsize=7.0, loc="upper left", framealpha=0.92)

    # 76B: 13 Studio Wall Stacks Pareto (Absorption vs Post-Shutoff Peak Skin)
    w_ann = {
        "2.5in K23": (12, 6),
        "3.0in K23": (12, 4),
        "4.5in K26": (12, 4),
        "4.5in K26 + 1in Kaowool": (12, 8),
        "4.5in K26 + 2in Kaowool": (20, -2),
        "4.5in K26 + 2.5in BNZ20": (22, -14),
        "4.5in K26 + 2in Promasil": (-108, 4),
        "4.5in JM28 + 2in Cerachem": (12, 16),
        "9.0in K26": (14, -14),
        "4.5in Dense + 2in Kaowool": (-120, 24),
        "4.5in Dense + 4.5in K23": (-118, -16),
        "4.5in Dense + 2in Promasil": (-124, -22),
        "9.0in Dense": (-74, 14),
    }
    for r in wall_rows:
        margin = r["interface_margin_C"]
        safe = margin is None or float(margin) >= 0.0
        col = "#059669" if safe else "#dc2626"
        mk = "o" if safe else "X"
        xv = float(r["ramp_input_MJ_m2"])
        yv = float(r["post_shutoff_peak_skin_C"])
        ax3.scatter(xv, yv, color=col, marker=mk, s=64, edgecolor="white", linewidth=0.6)
        wname = str(r["wall"])
        dx, dy = w_ann.get(wname, (8, 6))
        ax3.annotate(
            wname,
            (xv, yv),
            textcoords="offset points",
            xytext=(dx, dy),
            fontsize=6.5,
            color=col,
            arrowprops={"arrowstyle": "-", "color": "#94a3b8", "lw": 0.6},
        )
    ax3.scatter([], [], color="#059669", marker="o", s=56, label="Backup Margin >= 0 C")
    ax3.scatter([], [], color="#dc2626", marker="X", s=62, label="Exceeds Backup Max Service")
    ax3.set_xlim(10.0, 345.0)
    ax3.set_ylim(45.0, 285.0)
    ax3.set_xlabel("10.5 h Cone 10 Firing Wall Input Heat (MJ/m2)")
    ax3.set_ylabel("Peak Exterior Skin Temp Incl. Post-Shutoff Soak (C)")
    ax3.set_title(
        f"76B: {len(wall_rows)} Ceramic Studio Wall Build-Ups\n"
        "(TransientWall 10h Firing + 24h Sealed Passive Cool)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.2, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave76_fem25d_uniformity_and_studio_walls.png", dpi=160)
    plt.close(fig)


def run_wave76() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    # 76A: 2.5D Oseen-FEM Spatial Cone Uniformity Sensitivity
    fem_ids = (
        "example-electric-front-loader",
        "olsen-kit-50",
        "example-catenary-gas-kiln",
        "olsen-crossdraft-36",
    )
    fem_specs = {
        kid: resolve_spec(load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml")).spec for kid in fem_ids
    }
    sched_traces = {pname: _schedule_trace(pname) for pname in v2_schedule.preset_schedules()}
    t_c10, k_c10 = sched_traces["glaze_cone_10_reduction"]

    fem_rows: list[dict[str, Any]] = []
    for kid in fem_ids:
        sp = fem_specs[kid]
        for mf in (0.01, 0.03, 0.06, 0.12, 0.25):
            fem_rows.append(
                _eval_fem(
                    sp,
                    kiln_id=kid,
                    sweep="mass_flow",
                    label=f"mf_{mf:.2f}",
                    param_val=mf,
                    times_s=t_c10,
                    temps_k=k_c10,
                    mass_flow_kg_s=mf,
                )
            )
        for pname, (t_s, temp_k) in sched_traces.items():
            fem_rows.append(
                _eval_fem(
                    sp,
                    kiln_id=kid,
                    sweep="schedule_preset",
                    label=pname,
                    param_val=0.06,
                    times_s=t_s,
                    temps_k=temp_k,
                    mass_flow_kg_s=0.06,
                )
            )

    sp_cd = fem_specs["olsen-crossdraft-36"]
    prev_cd = geometry_preview_from_spec(sp_cd)
    h_tot = max(
        (c.z_top - c.z_floor)
        for c in prev_cd.chambers
        if c.z_top is not None and c.z_top > c.z_floor
    )
    ch_name = prev_cd.chambers[0].name
    for ratio in (0.0, 0.20, 0.40, 0.60, 0.75, 0.85):
        if ratio <= 0.0:
            sp_bw = replace(sp_cd, bag_walls=())
        else:
            bw_h = ratio * h_tot
            sp_bw = replace(
                sp_cd,
                bag_walls=(
                    BagWallSpec(
                        name="bag_wall",
                        in_part=ch_name,
                        thickness=Band(0.1143, 0.1143, 0.1143),
                        height=Band(bw_h, bw_h, bw_h),
                        z_foot=Band(0.0, 0.0, 0.0),
                        z_top=Band(bw_h, bw_h, bw_h),
                    ),
                ),
            )
        fem_rows.append(
            _eval_fem(
                sp_bw,
                kiln_id="olsen-crossdraft-36",
                sweep="bag_wall_ratio",
                label=f"bag_{round(ratio * 100)}pct",
                param_val=ratio,
                times_s=t_c10,
                temps_k=k_c10,
                mass_flow_kg_s=0.08,
            )
        )

    # 76B: 13 Practical Ceramic Studio Wall Build-Ups (10h Fire + 0.5h Hold + 24h Sealed Cool)
    recipes: tuple[tuple[str, list[tuple[str, float]]], ...] = (
        ("2.5in K23", [("ifb-k23", 2.5)]),
        ("3.0in K23", [("ifb-k23", 3.0)]),
        ("4.5in K26", [("ifb-k26", 4.5)]),
        ("4.5in K26 + 1in Kaowool", [("ifb-k26", 4.5), ("kaowool-blanket-8pcf", 1.0)]),
        ("4.5in K26 + 2in Kaowool", [("ifb-k26", 4.5), ("kaowool-blanket-8pcf", 2.0)]),
        ("4.5in K26 + 2.5in BNZ20", [("ifb-k26", 4.5), ("ifb-bnz20", 2.5)]),
        (
            "4.5in K26 + 2in Promasil",
            [("ifb-k26", 4.5), ("calcium-silicate-promasil-1100", 2.0)],
        ),
        ("4.5in JM28 + 2in Cerachem", [("ifb-jm28", 4.5), ("cerachem-blanket-8pcf", 2.0)]),
        ("9.0in K26", [("ifb-k26", 9.0)]),
        (
            "4.5in Dense + 2in Kaowool",
            [("firebrick-medium-duty-smithfield", 4.5), ("kaowool-blanket-8pcf", 2.0)],
        ),
        (
            "4.5in Dense + 4.5in K23",
            [("firebrick-medium-duty-smithfield", 4.5), ("ifb-k23", 4.5)],
        ),
        (
            "4.5in Dense + 2in Promasil",
            [("firebrick-medium-duty-smithfield", 4.5), ("calcium-silicate-promasil-1100", 2.0)],
        ),
        ("9.0in Dense", [("firebrick-medium-duty-smithfield", 9.0)]),
    )
    surf = StillAirSurface("vertical", 1.2, 0.90)
    t_amb = 21.0 + 273.15
    t_pk = 1285.0 + 273.15
    dt_h = 120.0
    dt_c = 180.0
    wall_rows: list[dict[str, Any]] = []
    for w_name, spec_layers in recipes:
        mats = [library.material(mid) for mid, _ in spec_layers]
        slabs = [
            Slab(m.id, thk * IN_TO_M, m.k) for m, (_, thk) in zip(mats, spec_layers, strict=True)
        ]
        wr = solve_wall(slabs, t_pk, t_amb, surf)
        if_c = float(wr.interfaces[0]) - 273.15 if wr.interfaces else None
        bak_lim_c = (
            float(si(mats[-1].max_service_temperature, "degC"))
            if len(mats) > 1 and mats[-1].max_service_temperature is not None
            else None
        )
        margin_c = (bak_lim_c - if_c) if (if_c is not None and bak_lim_c is not None) else None

        t_layers: list[Layer] = []
        for m, (_, thk) in zip(mats, spec_layers, strict=True):
            assert m.specific_heat is not None
            rho = si(parse_quantity(m.density, "[mass] / [length] ** 3"), "kg/m**3")
            t_layers.append(
                Layer(m.id, thk * IN_TO_M, m.k, rho, HeatCapacity(*m.specific_heat.to_points()))
            )
        tw = TransientWall(t_layers, surf, t_amb, t_amb)
        ramp_in_mj = 0.0
        ramp_out_mj = 0.0
        n_ramp = round(10.0 * 3600.0 / dt_h)
        for idx_r in range(1, n_ramp + 1):
            tc = t_amb + (t_pk - t_amb) * (idx_r / n_ramp)
            sfn = tw.prepare(dt_h)
            res = sfn(tc)
            tw.commit(tc, res.surface)
            ramp_in_mj += float(res.heat_in) / 1e6
            ramp_out_mj += float(res.heat_out) / 1e6
        n_hold = round(0.5 * 3600.0 / dt_h)
        for _ in range(n_hold):
            sfn = tw.prepare(dt_h)
            res = sfn(t_pk)
            tw.commit(t_pk, res.surface)
            ramp_in_mj += float(res.heat_in) / 1e6
            ramp_out_mj += float(res.heat_out) / 1e6
        shutoff_skin_c = float(tw.t_surface) - 273.15
        peak_skin_c = shutoff_skin_c

        n_cool = round(24.0 * 3600.0 / dt_c)
        for _ in range(n_cool):
            sfn_c = tw.prepare(dt_c)
            a_l, b_l = tw.heat_in_line(dt_c)
            tc_zero = max(t_amb, -a_l / b_l)
            res_c = sfn_c(tc_zero)
            tw.commit(tc_zero, res_c.surface)
            peak_skin_c = max(peak_skin_c, float(res_c.surface) - 273.15)

        wall_rows.append(
            {
                "wall": w_name,
                "total_thick_in": round(sum(thk for _, thk in spec_layers), 1),
                "steady_flux_W_m2": round(float(wr.heat_flow), 1),
                "steady_skin_C": round(float(wr.surface) - 273.15, 1),
                "interface_C": round(if_c, 1) if if_c is not None else None,
                "backup_limit_C": round(bak_lim_c, 0) if bak_lim_c is not None else None,
                "interface_margin_C": round(margin_c, 1) if margin_c is not None else None,
                "ramp_input_MJ_m2": round(ramp_in_mj, 2),
                "ramp_lost_MJ_m2": round(ramp_out_mj, 2),
                "shutoff_stored_MJ_m2": round(ramp_in_mj - ramp_out_mj, 2),
                "shutoff_skin_C": round(shutoff_skin_c, 1),
                "post_shutoff_peak_skin_C": round(peak_skin_c, 1),
                "skin_soak_rise_C": round(peak_skin_c - shutoff_skin_c, 1),
            }
        )

    _write_table(fem_rows, "wave76_fem25d_uniformity_sweeps")
    _write_table(wall_rows, "wave76_studio_wall_buildups")
    _plot_wave76(fem_rows, wall_rows)
    _write_design_rules()

    lines = [
        "## Wave 76 — 2.5D Oseen-FEM Cone Uniformity & 13 Studio Wall Build-Ups",
        "",
        f"- **Evaluated:** `{len(fem_rows)}` 2.5D `fem25d` spatial cone solves"
        f" + `{len(wall_rows)}` ceramic studio composite wall stacks (`10.5 h` Cone 10 fire"
        " + `24 h` sealed cool).",
        "- **Outputs:** `wave76_fem25d_uniformity_sweeps.csv/.json`,"
        " `wave76_studio_wall_buildups.csv/.json`,"
        " `plots/wave76_fem25d_uniformity_and_studio_walls.png`.",
        "",
        "| Wall Stack | Thick (in) | Steady (W/m2) | Stored (MJ/m2) "
        "| Peak Skin (C) | Soak (C) | Margin (C) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for wr_r in wall_rows:
        m_s = (
            f"{wr_r['interface_margin_C']:+.0f}" if wr_r["interface_margin_C"] is not None else "-"
        )
        lines.append(
            f"| `{wr_r['wall']}` | {wr_r['total_thick_in']} | {wr_r['steady_flux_W_m2']}"
            f" | {wr_r['shutoff_stored_MJ_m2']} | {wr_r['post_shutoff_peak_skin_C']}"
            f" | {wr_r['skin_soak_rise_C']:+.1f} | {m_s} |"
        )
    _append_summary("<!-- START:WAVE76 -->", "\n".join(lines))
    print(f"Wave 76 complete: {len(fem_rows)} fem25d + {len(wall_rows)} studio walls -> {OUT_DIR}")
    return 0


def _plot_wave77(dome_rows: list[dict[str, Any]], band_rows: list[dict[str, Any]]) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.2, 5.8), dpi=160, constrained_layout=True)

    # 77A-Left: Spherical Dome least_thickness t/R & Springing Thrust vs Rise/Span
    h_true = sorted(
        [r for r in dome_rows if r["sweep"] == "rise_x_hoops" and r["hoops"] is True],
        key=lambda r: float(r["rise_over_span"]),
    )
    h_false = sorted(
        [r for r in dome_rows if r["sweep"] == "rise_x_hoops" and r["hoops"] is False],
        key=lambda r: float(r["rise_over_span"]),
    )
    xs_t = [float(r["rise_over_span"]) for r in h_true]
    l1 = ax1.plot(
        xs_t,
        [float(r["t_over_r_min"]) for r in h_true],
        color="#2563eb",
        marker="o",
        ms=5.8,
        lw=2.0,
        label="Min t/R (Hoop Comp)",
    )
    l2 = ax1.plot(
        [float(r["rise_over_span"]) for r in h_false],
        [float(r["t_over_r_min"]) for r in h_false],
        color="#7c3aed",
        marker="^",
        ls="--",
        ms=5.5,
        lw=1.8,
        label="Min t/R (Cracked Lunes)",
    )
    ax1_r = ax1.twinx()
    l3 = ax1_r.plot(
        xs_t,
        [float(r["h_min_kN_m"]) for r in h_true],
        color="#dc2626",
        marker="s",
        ls=":",
        ms=5.5,
        lw=2.0,
        label="Spring Thrust (kN/m, Hoop)",
    )
    ax1.set_xlabel("Dome Rise-to-Span Ratio (H / D)")
    ax1.set_ylabel("Minimum Feasible Thickness Ratio (t / R)", color="#2563eb")
    ax1_r.set_ylabel("Minimum Springing Thrust (kN/m circumf.)", color="#dc2626")
    ax1.set_title(
        "77A-Left: Spherical Dome t/R & Thrust vs Profile\n"
        "(Hoops vs Cracked Lunes, mu=0.60, D=2.4 m, 9in Brick)"
    )
    ax1.set_ylim(-0.002, 0.053)
    ax1_r.set_ylim(0.90, 2.08)
    ax1.grid(alpha=0.28)
    comb = l1 + l2 + l3
    ax1.legend(
        comb,
        [ln.get_label() for ln in comb],
        fontsize=6.9,
        loc="upper center",
        bbox_to_anchor=(0.60, 0.99),
        framealpha=0.92,
    )

    # 77A-Mid: Overburden Thrust Penalty (1/4 rise vs 1/2 hemisphere)
    ob_defs = [
        ("bare", "Bare Dome"),
        ("2in_fiber", "+2in Fiber"),
        ("4.5in_ifb26", "+4.5in IFB"),
        ("4.5in_dense", "+4.5in Dense"),
    ]
    x_o = np.arange(len(ob_defs))
    w_o = 0.34
    for ros_v, off_x, col, lbl in (
        (0.25, -0.5 * w_o, "#ea580c", "1/4 Rise Dome"),
        (0.50, 0.5 * w_o, "#0284c7", "1/2 Hemisphere"),
    ):
        vals = []
        for o_lbl, _ in ob_defs:
            hit = next(
                (
                    r
                    for r in dome_rows
                    if r["sweep"] == "overburden"
                    and abs(float(r["rise_over_span"]) - ros_v) < 0.02
                    and r["label"] == o_lbl
                ),
                None,
            )
            vals.append(float(hit["h_min_kN_m"]) if hit else 0.0)
        bs = ax2.bar(x_o + off_x, vals, width=w_o, color=col, alpha=0.88, label=lbl)
        for b, v in zip(bs, vals, strict=True):
            ax2.text(
                b.get_x() + b.get_width() / 2.0,
                v + 0.06,
                f"{v:.2f}",
                ha="center",
                va="bottom",
                fontsize=7.2,
            )
    ax2.set_xticks(x_o)
    ax2.set_xticklabels([o[1] for o in ob_defs], fontsize=8.0)
    ax2.set_ylabel("Minimum Springing Thrust (kN/m)")
    ax2.set_title(
        "77A-Mid: Overburden Weight vs Dome Springing Thrust\n"
        "(D=2.4 m Dense Dome: Fiber vs Heavy Brick Overcoat)"
    )
    ax2.grid(axis="y", alpha=0.28)
    ax2.legend(fontsize=7.4, loc="upper left", framealpha=0.92)

    # 77B: Beehive Wall Banding Height vs Steel Band Force
    band_order = [
        ("band_25pct", 0.375, "25%"),
        ("band_50pct", 0.75, "50%"),
        ("band_75pct", 1.125, "75%"),
        ("band_springline", 1.50, "Spring\n1.50m"),
        ("band_skewback", 1.62, "Skew\n1.62m"),
    ]
    w_styles = (
        (4.5, "cold", "#dc2626", "o", "-", "4.5in Wall (Fails Unbanded)"),
        (9.0, "cold", "#2563eb", "s", "-", "9.0in Wall (Cold)"),
        (9.0, "hot_c16", "#f59e0b", "D", "--", "9.0in Wall (Hot C16 Crush)"),
        (13.5, "cold", "#059669", "^", "-", "13.5in Wall (Cold)"),
    )
    for thk_in, cr_mode, col, mk, ls, lbl in w_styles:
        xs_b = []
        ys_b = []
        for b_key, b_h, _ in band_order:
            hit = next(
                (
                    r
                    for r in band_rows
                    if abs(float(r["rise_m"]) - 0.60) < 0.02
                    and abs(float(r["wall_thick_in"]) - thk_in) < 0.1
                    and r["band_label"] == b_key
                    and r["crushing"] == cr_mode
                    and r["stands"]
                    and r["min_band_kN_rad"] is not None
                ),
                None,
            )
            if hit is not None:
                xs_b.append(b_h)
                ys_b.append(float(hit["min_band_kN_rad"]))
        if xs_b:
            ax3.plot(xs_b, ys_b, color=col, marker=mk, ls=ls, ms=5.8, lw=2.0, label=lbl)
    ax3.set_xticks([b[1] for b in band_order])
    ax3.set_xticklabels([b[2] for b in band_order], fontsize=7.8)
    ax3.set_xlim(0.30, 1.72)
    ax3.set_xlabel("Steel Band Elevation on 1.50 m Wall (m / Position)")
    ax3.set_ylabel("Minimum Required Steel Hoop Force (kN/rad)")
    ax3.set_title(
        "77B: Beehive Kiln Banding Elevation & Wall Thickness\n"
        "(D=2.4 m, 1/4 Rise Dome on 1.5 m Round Masonry Wall)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.2, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave77_dome_statics_and_beehive_banding.png", dpi=160)
    plt.close(fig)


def run_wave77() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    # 77A: Spherical Dome Least Thickness & Springing Thrust + Overburden
    span_m = 2.4
    brick_t = 9.0 * IN_TO_M
    rho_dense = 2085.0
    mu = 0.60
    dome_rows: list[dict[str, Any]] = []
    for ros in (1.0 / 6.0, 0.20, 0.25, 1.0 / 3.0, 0.40, 0.45, 0.50):
        rise_m = ros * span_m
        shell = statics_dome.DomeShell.from_span_rise(span_m, rise_m, brick_t, rho_dense, rings=48)
        for hoops_b in (True, False):
            t_min_r = statics_dome.least_thickness(
                1.0, shell.springing, rho_dense, mu, hoops=hoops_b, rings=48
            )
            h_min = statics_dome.springing_thrust(shell, mu, sense=1, hoops=hoops_b)
            h_max = statics_dome.springing_thrust(shell, mu, sense=-1, hoops=hoops_b)
            dome_rows.append(
                {
                    "sweep": "rise_x_hoops",
                    "label": f"ros_{ros:.2f}_{'hoops' if hoops_b else 'lunes'}",
                    "rise_over_span": round(ros, 4),
                    "hoops": hoops_b,
                    "t_over_r_min": round(float(t_min_r), 4) if math.isfinite(t_min_r) else None,
                    "h_min_kN_rad": round(float(h_min) / 1000.0, 3)
                    if math.isfinite(h_min)
                    else None,
                    "h_min_kN_m": round(float(h_min) / (1000.0 * span_m / 2.0), 3)
                    if math.isfinite(h_min)
                    else None,
                    "h_max_kN_rad": round(float(h_max) / 1000.0, 3)
                    if math.isfinite(h_max)
                    else None,
                    "thrust_increase_pct": 0.0,
                }
            )
    ob_cases: tuple[tuple[str, list[tuple[float, float]]], ...] = (
        ("bare", []),
        ("2in_fiber", [(2.0 * IN_TO_M, 128.0)]),
        ("4.5in_ifb26", [(4.5 * IN_TO_M, 657.0)]),
        ("4.5in_dense", [(4.5 * IN_TO_M, 2085.0)]),
    )
    for ros in (0.25, 0.50):
        shell = statics_dome.DomeShell.from_span_rise(
            span_m, ros * span_m, brick_t, rho_dense, rings=48
        )
        bare_thr: float | None = None
        for o_lbl, ob_list in ob_cases:
            sec = statics_dome.section(shell, hoops=True, overburden=ob_list)
            prob = statics_dome.problem(sec, mu)
            sol = statics_rigid.solve(
                prob,
                statics_rigid.force_on(statics_rigid.assemble(prob), sec, statics_dome.GROUND, 0),
                1,
            )
            h_min = float(sol.value) if sol.status is statics_rigid.Status.OPTIMAL else math.nan
            if o_lbl == "bare" and math.isfinite(h_min):
                bare_thr = h_min
            inc_pct = (
                (h_min / bare_thr - 1.0) * 100.0
                if (bare_thr is not None and bare_thr > 0.0 and math.isfinite(h_min))
                else 0.0
            )
            dome_rows.append(
                {
                    "sweep": "overburden",
                    "label": o_lbl,
                    "rise_over_span": round(ros, 4),
                    "hoops": True,
                    "t_over_r_min": None,
                    "h_min_kN_rad": round(h_min / 1000.0, 3) if math.isfinite(h_min) else None,
                    "h_min_kN_m": round(h_min / (1000.0 * span_m / 2.0), 3)
                    if math.isfinite(h_min)
                    else None,
                    "h_max_kN_rad": None,
                    "thrust_increase_pct": round(inc_pct, 1),
                }
            )

    # 77B: Beehive Kiln Round-Wall Banding Height & Hot C16 Crushing
    crush_hot = statics_dome.stand_ins(
        "firebrick-medium-duty-smithfield", "firebrick-medium-duty-smithfield"
    )
    band_rows: list[dict[str, Any]] = []
    band_specs_60 = (
        ("unbanded", None),
        ("band_25pct", 0.375),
        ("band_50pct", 0.75),
        ("band_75pct", 1.125),
        ("band_springline", 1.50),
        ("band_skewback", 1.62),
    )
    shell_60 = statics_dome.DomeShell.from_span_rise(span_m, 0.60, brick_t, rho_dense, rings=36)
    for w_in in (4.5, 9.0, 13.5):
        w_m = w_in * IN_TO_M
        for b_lbl, b_h in band_specs_60:
            for cr_name, cr_map in (("cold", None), ("hot_c16", crush_hot)):
                sec = statics_dome.section(
                    shell_60, hoops=True, wall=(w_m, 1.50, rho_dense, 12), band=b_h
                )
                prob = statics_dome.problem(sec, mu, crush=cr_map)
                if b_h is None:
                    sol = statics_rigid.solve(prob)
                    ok_st = sol.status is statics_rigid.Status.OPTIMAL
                    b_force_kn: float | None = 0.0 if ok_st else None
                else:
                    c_vec = statics_rigid.force_on(
                        statics_rigid.assemble(prob), sec, statics_dome.BAND, 0
                    )
                    sol = statics_rigid.solve(prob, c_vec, 1)
                    ok_st = sol.status is statics_rigid.Status.OPTIMAL
                    b_force_kn = round(abs(float(sol.value)) / 1000.0, 3) if ok_st else None
                band_rows.append(
                    {
                        "rise_m": 0.60,
                        "wall_thick_in": w_in,
                        "band_label": b_lbl,
                        "band_height_m": b_h if b_h is not None else -1.0,
                        "crushing": cr_name,
                        "stands": ok_st,
                        "min_band_kN_rad": b_force_kn,
                    }
                )
    shell_80 = statics_dome.DomeShell.from_span_rise(span_m, 0.80, brick_t, rho_dense, rings=36)
    for w_in in (4.5, 9.0, 13.5):
        w_m = w_in * IN_TO_M
        for b_lbl, b_h in (("unbanded", None), ("band_springline", 1.50)):
            sec = statics_dome.section(
                shell_80, hoops=True, wall=(w_m, 1.50, rho_dense, 12), band=b_h
            )
            prob = statics_dome.problem(sec, mu, crush=None)
            if b_h is None:
                sol = statics_rigid.solve(prob)
                ok_st = sol.status is statics_rigid.Status.OPTIMAL
                b_force_kn = 0.0 if ok_st else None
            else:
                c_vec = statics_rigid.force_on(
                    statics_rigid.assemble(prob), sec, statics_dome.BAND, 0
                )
                sol = statics_rigid.solve(prob, c_vec, 1)
                ok_st = sol.status is statics_rigid.Status.OPTIMAL
                b_force_kn = round(abs(float(sol.value)) / 1000.0, 3) if ok_st else None
            band_rows.append(
                {
                    "rise_m": 0.80,
                    "wall_thick_in": w_in,
                    "band_label": b_lbl,
                    "band_height_m": b_h if b_h is not None else -1.0,
                    "crushing": "cold",
                    "stands": ok_st,
                    "min_band_kN_rad": b_force_kn,
                }
            )

    _write_table(dome_rows, "wave77_dome_geometry_and_lunes")
    _write_table(band_rows, "wave77_beehive_wall_banding")
    _plot_wave77(dome_rows, band_rows)
    _write_design_rules()

    lines = [
        "## Wave 77 — Spherical Kiln Domes & Beehive Wall Banding Limit Analysis",
        "",
        f"- **Evaluated:** `{len(dome_rows)}` spherical dome rise/lune/overburden LP solves +"
        f" `{len(band_rows)}` beehive kiln round-wall banding height & hot C16 crushing solves.",
        "- **Outputs:** `wave77_dome_geometry_and_lunes.csv/.json`,"
        " `wave77_beehive_wall_banding.csv/.json`,"
        " `plots/wave77_dome_statics_and_beehive_banding.png`.",
        "",
        "| Rise (m) | Wall (in) | Band Pos | Crushing | Stands | Min Band (kN/rad) |",
        "|---:|---:|---|---|---|---:|",
    ]
    for br in [
        r for r in band_rows if r["crushing"] == "cold" and abs(float(r["rise_m"]) - 0.60) < 0.02
    ]:
        bf_s = f"{br['min_band_kN_rad']}" if br["min_band_kN_rad"] is not None else "FAIL"
        lines.append(
            f"| {br['rise_m']} | {br['wall_thick_in']} | `{br['band_label']}`"
            f" | {br['crushing']} | {br['stands']} | {bf_s} |"
        )
    _append_summary("<!-- START:WAVE77 -->", "\n".join(lines))
    print(f"Wave 77 complete: {len(dome_rows)} dome + {len(band_rows)} beehive -> {OUT_DIR}")
    return 0


def _eval_kahler(
    p: Path,
    overrides: Mapping[str, str],
    *,
    sweep: str,
    label: str,
    param_val: float,
) -> dict[str, Any]:
    k: Any = build.varied(p, dict(overrides)) if overrides else build.load(p)
    t_k = float(k.rating.temperature.kelvin())
    st = box_gas_heat.steady_loss(k, t_k)
    gp = gas_path.gas_path(k, t_k)
    fl = box_gas_heat.flame(k)
    pb = box_gas_heat.power_burner(k.burners.model.text())
    n_b = box_gas_heat.burner_count(k)
    slab_chg = box_gas_heat.floor_slab(k)
    fr = box_gas_heat.fire(k, loaded=True, limit_hours=24.0)
    gross_mj = float(fr.power) * float(fr.points[-1].time) / 1e6
    ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))
    port_kw = float(st.parts["port blocks"].heat_flow) / 1000.0
    steady_kw = float(st.total) / 1000.0
    return {
        "sweep": sweep,
        "label": label,
        "param_val": round(param_val, 2),
        "fuel": str(k.burners.fuel.text()),
        "firing_rate_kBTU_ft3": round(
            float(
                k.burners.firing_rate.quantity("[power]/[length]**3").to("Btu/hr/ft**3").magnitude
            )
            / 1000.0,
            1,
        ),
        "gross_input_kW": round(float(fl.gross) / 1000.0, 2),
        "burner_util_pct": round((float(fl.gross) / n_b) / float(pb.most) * 100.0, 1),
        "blower_cfm": round(float(gp.blower_air) / box_gas_heat.CFM, 1),
        "blower_util_pct": round(float(gp.blower_air) / float(gp.blower_rating) * 100.0, 1),
        "steady_loss_kW": round(steady_kw, 2),
        "port_block_kW": round(port_kw, 2),
        "port_block_share_pct": round(port_kw / max(steady_kw, 1e-6) * 100.0, 1),
        "slab_mass_kg": round(float(slab_chg.mass), 1),
        "draft_surplus_Pa": round(float(gp.surplus), 2),
        "residence_s": round(float(gp.residence), 3),
        "stack_top_C": round(float(gp.top) - 273.15, 1),
        "reached": bool(fr.reached),
        "time_h": round(float(fr.points[-1].time) / 3600.0, 2),
        "final_rate_K_h": round(float(fr.final_rate), 1),
        "gross_MJ": round(gross_mj, 1),
        "spec_MJ_kg_ware": round(gross_mj / max(ware_kg, 1e-6), 2),
    }


def _eval_partial_lid(
    cover_share: float,
    thick_in: float,
    void_frac: float,
    temp_c: float,
    *,
    sweep: str,
    label: str,
) -> dict[str, Any]:
    t_amb = 294.15
    t_ch_k = temp_c + 273.15
    open_area = 2.0
    lid = v2_partial_lid.partial_lid(
        open_area,
        cover_share,
        thick_in * IN_TO_M,
        t_ambient=t_amb,
        void_fraction=void_frac,
    )
    surf = lid.wall.outside.surface
    assert surf is not None
    wr = solve_wall(
        [Slab(lid.material_id, lid.thickness, lid.wall.layers[0].conductivity)],
        t_ch_k,
        t_amb,
        surf,
    )
    ex = lid.exchange(t_ch_k, t_ch_k, float(wr.surface), height=1.5)
    q_bare_kw = open_area * STEFAN_BOLTZMANN * (t_ch_k**4 - t_amb**4) / 1000.0
    q_tot_kw = float(ex.q_total_loss) / 1000.0
    q_exh_kw = float(ex.q_exhaust_rad) / 1000.0
    return {
        "sweep": sweep,
        "label": label,
        "temp_C": temp_c,
        "cover_share": round(cover_share, 3),
        "thick_in": thick_in,
        "void_fraction": round(void_frac, 2),
        "shard_outer_C": round(float(wr.surface) - 273.15, 1),
        "q_cover_out_kW": round(float(ex.q_cover_out) / 1000.0, 2),
        "q_exhaust_rad_kW": round(q_exh_kw, 2),
        "q_total_loss_kW": round(q_tot_kw, 2),
        "exhaust_rad_share_pct": round(q_exh_kw / max(q_tot_kw, 1e-9) * 100.0, 1),
        "loss_reduction_pct": round((1.0 - q_tot_kw / max(q_bare_kw, 1e-9)) * 100.0, 1),
    }


def _plot_wave78(ks_rows: list[dict[str, Any]], lid_rows: list[dict[str, Any]]) -> None:
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.2, 5.8), dpi=160, constrained_layout=True)

    # 78A-Left: Kahler Firing Rate x Fuel (Gross Energy + Climb Time twin axis)
    ax1_r = ax1.twinx()
    comb_l = []
    for f_s, col, mk, lbl in (
        ("propane", "#ea580c", "o", "Propane Gross (MJ)"),
        ("natural-gas", "#2563eb", "s", "Natural Gas Gross (MJ)"),
    ):
        sub = sorted(
            [r for r in ks_rows if r["sweep"] == "fuel_x_rate" and r["fuel"] == f_s],
            key=lambda r: float(r["param_val"]),
        )
        xs = [float(r["firing_rate_kBTU_ft3"]) for r in sub]
        ys_mj = [float(r["gross_MJ"]) for r in sub]
        ys_h = [float(r["time_h"]) for r in sub]
        comb_l += ax1.plot(xs, ys_mj, color=col, marker=mk, ms=5.8, lw=2.0, label=lbl)
        comb_l += ax1_r.plot(
            xs,
            ys_h,
            color=col,
            marker=mk,
            ls="--",
            ms=4.8,
            lw=1.6,
            alpha=0.82,
            label=f"{f_s} Climb (h)",
        )
    ax1.set_xlabel("Forced-Air Firing Rate (kBTU/hr/ft3)")
    ax1.set_ylabel("Cone 10 Gross Fuel Input (MJ)")
    ax1_r.set_ylabel("Firing Time to Cone 10 (h)")
    ax1.set_title(
        "78A-Left: Kahler Salt Forced-Air MB200 Envelope\n"
        "(6..18 kBTU/hr/ft3: Propane vs Natural Gas)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(
        comb_l, [ln.get_label() for ln in comb_l], fontsize=6.9, loc="upper right", framealpha=0.92
    )

    # 78A-Mid: Shell Brick & Port-Block Thermal Bridge Levers
    wb_defs = [
        ("jm28_insulated_blocks", "JM28 + JM28 Blocks", "#059669"),
        ("base_jm28_kaocrete", "JM28 + Kaocrete Blk", "#0284c7"),
        ("wall_ifb_k26", "IFB K26 + Kaocrete Blk", "#f59e0b"),
        ("wall_ifb_k23", "IFB K23 + Kaocrete Blk", "#7c3aed"),
        ("wall_dense_brick", "Dense Brick + Kaocrete", "#dc2626"),
    ]
    y_w = np.arange(len(wb_defs))
    tot_vals = []
    blk_vals = []
    for k_lbl, _, _ in wb_defs:
        hit = next((r for r in ks_rows if r["label"] == k_lbl), None)
        tot_vals.append(float(hit["steady_loss_kW"]) if hit else 0.0)
        blk_vals.append(float(hit["port_block_kW"]) if hit else 0.0)
    bs = ax2.barh(
        y_w,
        [t - b for t, b in zip(tot_vals, blk_vals, strict=True)],
        color=[d[2] for d in wb_defs],
        alpha=0.86,
        height=0.58,
        label="Main Shell Loss",
    )
    ax2.barh(
        y_w,
        blk_vals,
        left=[t - b for t, b in zip(tot_vals, blk_vals, strict=True)],
        color="#334155",
        alpha=0.88,
        height=0.58,
        label="Port Blocks",
    )
    xmax2 = max(tot_vals, default=15.0) * 1.44
    for bar, tv, bv in zip(bs, tot_vals, blk_vals, strict=True):
        ax2.text(
            tv + 0.015 * xmax2,
            bar.get_y() + bar.get_height() / 2.0,
            f"{tv:.1f} kW (blk={bv:.2f})",
            va="center",
            ha="left",
            fontsize=7.2,
        )
    sl_25 = next((r for r in ks_rows if r["label"] == "slab_2.5in"), None)
    sl_60 = next((r for r in ks_rows if r["label"] == "slab_6.0in"), None)
    if sl_25 and sl_60:
        ax2.text(
            0.97,
            0.62,
            f"Interior Floor Slab Mass:\n"
            f"2.5->6.0 in: {sl_25['slab_mass_kg']:.0f}->{sl_60['slab_mass_kg']:.0f} kg\n"
            f"Burn: {sl_25['gross_MJ']:.0f}->{sl_60['gross_MJ']:.0f} MJ",
            transform=ax2.transAxes,
            ha="right",
            va="top",
            fontsize=7.0,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )
    ax2.set_yticks(y_w)
    ax2.set_yticklabels([d[1] for d in wb_defs], fontsize=7.6)
    ax2.invert_yaxis()
    ax2.set_xlim(0.0, xmax2)
    ax2.set_xlabel("Cone 10 Steady Shell Loss (kW)")
    ax2.set_title(
        "78A-Mid: Kahler Shell & Castable Port-Block Bridge\n"
        "(Kaocrete-32 Dense Blocks vs IFB-JM28 & Shell Grades)"
    )
    ax2.grid(axis="x", alpha=0.28)
    ax2.legend(fontsize=7.2, loc="upper right", framealpha=0.92)

    # 78B: Open-Top Partial Shard-Lid Loss Split (2.0 m2)
    ax3.axvline(80.0, color="#64748b", ls=":", lw=1.2, label="Singh Cover (80%)")
    for temp_v, col_t, lbl_p in (
        (1285.0, "#dc2626", "1285 C (Cone 10)"),
        (950.0, "#2563eb", "950 C (Low-Fire)"),
    ):
        sub = sorted(
            [
                r
                for r in lid_rows
                if r["sweep"] == "cover_x_void"
                and abs(float(r["temp_C"]) - temp_v) < 1.0
                and abs(float(r["void_fraction"]) - 0.25) < 0.02
            ],
            key=lambda r: float(r["cover_share"]),
        )
        xs = [100.0 * float(r["cover_share"]) for r in sub]
        ax3.plot(
            xs,
            [float(r["q_total_loss_kW"]) for r in sub],
            color=col_t,
            marker="o",
            ms=5.2,
            lw=2.0,
            label=f"{lbl_p} Total Loss",
        )
        ax3.plot(
            xs,
            [float(r["q_exhaust_rad_kW"]) for r in sub],
            color=col_t,
            ls="--",
            lw=1.5,
            alpha=0.80,
            label=f"{lbl_p} Open Exhaust Rad",
        )
    th1 = next(
        (
            r
            for r in lid_rows
            if r["sweep"] == "thickness"
            and abs(float(r["temp_C"]) - 950.0) < 1.0
            and abs(float(r["thick_in"]) - 1.0) < 0.1
        ),
        None,
    )
    th8 = next(
        (
            r
            for r in lid_rows
            if r["sweep"] == "thickness"
            and abs(float(r["temp_C"]) - 950.0) < 1.0
            and abs(float(r["thick_in"]) - 8.0) < 0.1
        ),
        None,
    )
    if th1 and th8:
        ax3.text(
            0.04,
            0.05,
            f"At 80% Cover (950 C, phi=0.25):\n"
            f"Thick 1->8 in: {th1['q_total_loss_kW']:.1f}->{th8['q_total_loss_kW']:.1f} kW\n"
            f"({th1['exhaust_rad_share_pct']:.0f}%->"
            f"{th8['exhaust_rad_share_pct']:.0f}% exhaust rad)",
            transform=ax3.transAxes,
            ha="left",
            va="bottom",
            fontsize=7.0,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )
    ax3.set_yscale("log")
    ax3.set_xlabel("Open-Top Shard Coverage Share (%)")
    ax3.set_ylabel("Roof Heat Loss Rate (kW over 2.0 m2, log)")
    ax3.set_title(
        "78B: Open-Top Partial Shard-Lid Loss Split\n"
        "(20% Open Exhaust Aperture Dominates >80% of Loss)"
    )
    ax3.grid(which="both", alpha=0.25)
    ax3.legend(fontsize=6.9, loc="upper right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave78_kahler_forced_air_and_shard_lid.png", dpi=160)
    plt.close(fig)


def run_wave78() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    p_ks = RESOLVED_DIR / "kahler-salt.yaml"
    ks_rows: list[dict[str, Any]] = []
    for f_name in ("propane", "natural-gas"):
        for r_btu in (6000.0, 8000.0, 10000.0, 12000.0, 15000.0, 18000.0):
            ks_rows.append(
                _eval_kahler(
                    p_ks,
                    {"burners.fuel": f_name, "burners.firing_rate": f"{r_btu:.0f} Btu/hr/ft**3"},
                    sweep="fuel_x_rate",
                    label=f"{f_name}_{round(r_btu)}",
                    param_val=r_btu / 1000.0,
                )
            )
    wb_overrides: tuple[tuple[str, dict[str, str], float], ...] = (
        ("base_jm28_kaocrete", {}, 1.0),
        ("jm28_insulated_blocks", {"burners.block_material": "ifb-jm28"}, 2.0),
        (
            "wall_ifb_k26",
            {
                "chamber.material": "ifb-k26",
                "arch.material": "ifb-k26",
                "door.material": "ifb-k26",
                "hearth.material": "ifb-k26",
            },
            3.0,
        ),
        (
            "wall_ifb_k23",
            {
                "chamber.material": "ifb-k23",
                "arch.material": "ifb-k23",
                "door.material": "ifb-k23",
                "hearth.material": "ifb-k23",
            },
            4.0,
        ),
        (
            "wall_dense_brick",
            {
                "chamber.material": "firebrick-medium-duty-smithfield",
                "arch.material": "firebrick-medium-duty-smithfield",
                "door.material": "firebrick-medium-duty-smithfield",
                "hearth.material": "firebrick-medium-duty-smithfield",
            },
            5.0,
        ),
    )
    for lbl, ov, pv in wb_overrides:
        ks_rows.append(_eval_kahler(p_ks, ov, sweep="wall_and_blocks", label=lbl, param_val=pv))
    for sl_in in (2.5, 4.5, 6.0):
        ks_rows.append(
            _eval_kahler(
                p_ks,
                {"hearth.slab": f"{sl_in:.1f} in"},
                sweep="floor_slab",
                label=f"slab_{sl_in:.1f}in",
                param_val=sl_in,
            )
        )

    lid_rows: list[dict[str, Any]] = []
    for t_c in (950.0, 1285.0):
        for phi in (0.0, 0.25, 0.45):
            for cov in (0.10, 0.30, 0.50, 0.70, 0.80, 0.90, 0.95, 1.00):
                lid_rows.append(
                    _eval_partial_lid(
                        cov,
                        3.0,
                        phi,
                        t_c,
                        sweep="cover_x_void",
                        label=f"cov{round(cov * 100)}_phi{round(phi * 100)}_T{round(t_c)}",
                    )
                )
        for thk_in in (1.0, 2.0, 3.0, 5.0, 8.0):
            lid_rows.append(
                _eval_partial_lid(
                    0.80,
                    thk_in,
                    0.25,
                    t_c,
                    sweep="thickness",
                    label=f"thk{round(thk_in)}in_T{round(t_c)}",
                )
            )

    _write_table(ks_rows, "wave78_kahler_forced_air_sweeps")
    _write_table(lid_rows, "wave78_partial_shard_lid_sweeps")
    _plot_wave78(ks_rows, lid_rows)
    _write_design_rules()

    lines = [
        "## Wave 78 — Forced-Air Box Gas Kiln (`kahler-salt`) & Open-Top Shard Lids",
        "",
        f"- **Evaluated:** `{len(ks_rows)}` `kahler-salt` Ward MB200 fuel/rate/shell/slab runs +"
        f" `{len(lid_rows)}` `partial_lid` radiation/conduction solves.",
        "- **Outputs:** `wave78_kahler_forced_air_sweeps.csv/.json`,"
        " `wave78_partial_shard_lid_sweeps.csv/.json`,"
        " `plots/wave78_kahler_forced_air_and_shard_lid.png`.",
        "",
        "| Case | Steady (kW) | Block (kW) | Blower (CFM) | Climb (h) | Gross (MJ) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for kr in [r for r in ks_rows if r["sweep"] != "fuel_x_rate"] + [
        r
        for r in ks_rows
        if r["sweep"] == "fuel_x_rate" and abs(float(r["param_val"]) - 10.0) < 0.1
    ]:
        lines.append(
            f"| `{kr['label']}` | {kr['steady_loss_kW']} | {kr['port_block_kW']}"
            f" | {kr['blower_cfm']} | {kr['time_h']} | {kr['gross_MJ']} |"
        )
    _append_summary("<!-- START:WAVE78 -->", "\n".join(lines))
    print(f"Wave 78 complete: {len(ks_rows)} kahler + {len(lid_rows)} shard-lid -> {OUT_DIR}")
    return 0


def _eval_box_electric(
    base_path: Path,
    overrides: Mapping[str, str],
    *,
    kiln_id: str,
    sweep: str,
    label: str,
    param_val: float,
    run_transient: bool = True,
) -> dict[str, Any]:
    k: Any = build.varied(base_path, dict(overrides)) if overrides else build.load(base_path)
    g = box_electric.BoxElectricGeometry.of(k)
    t_k = float(k.rating.temperature.kelvin())
    st = box_electric_heat.steady_loss(k, t_k)
    cold_c = float(box_electric_heat.wall_cold_face(k, t_k)) - 273.15
    ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))

    feasible = True
    err_msg = ""
    el_des: box_electric_heat.BoxElementDesign | None = None
    try:
        el_des = box_electric_heat.design_elements(k)
    except ValueError as exc:
        feasible = False
        err_msg = str(exc)

    in_kanthal = bool(
        feasible
        and el_des is not None
        and el_des.surface_load_w_in2 <= 17.5 + 1e-6
        and 2.0 <= el_des.pitch_ratio <= 4.0
    )

    reached: bool | None = None
    time_h: float | None = None
    energy_mj: float | None = None
    spec_mj_kg: float | None = None
    final_ramp_c_h: float | None = None
    if run_transient:
        f = box_electric_heat.fire(k, loaded=True, limit_hours=24.0)
        reached = bool(f.reached)
        elapsed_s = float(f.points[-1].time)
        time_h = round(elapsed_s / 3600.0, 2)
        e_mj = float(f.power) * elapsed_s / 1e6
        energy_mj = round(e_mj, 1)
        spec_mj_kg = round(e_mj / max(ware_kg, 1e-6), 2)
        final_ramp_c_h = round(float(f.final_rate), 1)

    return {
        "kiln_id": kiln_id,
        "sweep": sweep,
        "label": label,
        "param_val": round(param_val, 3),
        "alloy": g.alloy,
        "wire_gauge": g.wire_gauge,
        "voltage_V": round(g.voltage, 0),
        "phase": g.phase,
        "in_series": g.in_series,
        "power_kW": round(g.power / 1000.0, 2),
        "backup_in": round(g.backup / IN_TO_M, 2),
        "chamber_vol_ft3": round(g.chamber_volume / FT3_M3, 2),
        "ware_kg": round(ware_kg, 1),
        "feasible": feasible,
        "in_kanthal_window": in_kanthal,
        "error": err_msg,
        "line_current_a": round(el_des.line_current_a, 1) if el_des else None,
        "nec_continuous_a": round(el_des.nec_continuous_a, 1) if el_des else None,
        "breaker_a": el_des.breaker_a if el_des else None,
        "surface_load_w_in2": round(el_des.surface_load_w_in2, 2) if el_des else None,
        "pitch_ratio": round(el_des.pitch_ratio, 2) if el_des else None,
        "turns": round(el_des.turns, 0) if el_des else None,
        "wire_length_m": round(el_des.wire_length_m, 2) if el_des else None,
        "groove_run_m": round(el_des.groove_run_m, 2) if el_des else None,
        "resistance_hot_ohm": round(el_des.resistance_hot_ohm, 3) if el_des else None,
        "resistance_cold_ohm": round(el_des.resistance_cold_ohm, 3) if el_des else None,
        "steady_loss_kW": round(st.total / 1000.0, 2),
        "side_loss_kW": round(st.parts["side walls"].heat_flow / 1000.0, 2),
        "roof_loss_kW": round(st.parts["roof"].heat_flow / 1000.0, 2),
        "floor_loss_kW": round(st.parts["floor"].heat_flow / 1000.0, 2),
        "wall_cold_C": round(cold_c, 1),
        "reached": reached,
        "time_h": time_h,
        "energy_MJ": energy_mj,
        "specific_MJ_kg_ware": spec_mj_kg,
        "final_ramp_C_h": final_ramp_c_h,
    }


def _bucket_wood_leg(name: str) -> str:
    low = name.lower()
    if "chimney, its" in low or "chimney top" in low or "rear chimney slot" in low:
        return "Chimney Flue & Outlet"
    if "turn into" in low:
        return "Stack Turn"
    if (
        "dogi" in low
        or "firebox" in low
        or "intake" in low
        or "air & fire" in low
        or "grate" in low
    ):
        return "Intake & Firebox/Dogi"
    if "converging" in low:
        return "Chambers & Collector"
    if "flue" in low:
        return "Partition & Himitsu Flues"
    return "Chambers & Collector"


def _eval_bizen(
    base_path: Path,
    overrides: Mapping[str, str],
    *,
    sweep: str,
    label: str,
    param_val: float,
) -> dict[str, Any]:
    k: Any = build.varied(base_path, dict(overrides)) if overrides else build.load(base_path)
    g = bizen.BizenGeometry.of(k)
    t_k = float(k.rating.temperature.kelvin())
    st = bizen_heat.steady_loss(k, t_k)
    gp = bizen_heat.gas_path(k, t_k)
    mc = float(k.fire.moisture.number())
    dry_kg_h = float(gp.fuel) * 3600.0
    return {
        "kiln_id": "fujiwara-bizen",
        "sweep": sweep,
        "label": label,
        "param_val": round(param_val, 3),
        "chimney_height_ft": round((g.chimney_top_z - g.kedo_floor) / (12.0 * IN_TO_M), 1),
        "bore_in": round(g.bore_diameter / IN_TO_M, 1),
        "overcoat_in": round(g.overcoat / IN_TO_M, 2),
        "moisture_pct": round(100.0 * mc, 1),
        "steady_loss_kW": round(st.total / 1000.0, 2),
        "kept_kW": round(float(gp.kept) / 1000.0, 2),
        "thermal_surplus_kW": round((float(gp.kept) - st.total) / 1000.0, 2),
        "can_reach_c10": bool(float(gp.kept) > st.total),
        "air_kg_s": round(float(gp.air), 4),
        "lift_Pa": round(float(gp.lift), 2),
        "top_temp_C": round(float(gp.top) - 273.15, 1),
        "residence_s": round(float(gp.residence), 2),
        "dry_burn_kg_h": round(dry_kg_h, 1),
        "wet_burn_kg_h": round(dry_kg_h / max(1.0 - mc, 1e-6), 1),
        "h_rad_W_m2K": round(float(gp.radiation), 1),
        "h_conv_W_m2K": round(float(gp.convection), 1),
    }


def _plot_wave79(
    be_rows: list[dict[str, Any]],
    hyd_rows: list[dict[str, Any]],
    bz_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(
        2, 2, figsize=(16.5, 10.2), constrained_layout=True
    )

    # 79A: Box-Electric Kanthal A-1 AWG Coil Window
    ax1.axhspan(5.0, 9.0, color="#bbf7d0", alpha=0.45, label="Olsen Target (5-9 W/in2)")
    ax1.axhline(17.5, color="#dc2626", ls="--", lw=1.4, label="Krueger A-1 Ceiling (17.5 W/in2)")
    ymax1 = 22.0
    for kid, lbl, col, mk in (
        ("example-electric-front-loader", "Front-Loader 11.5 kW (A-1)", "#0284c7", "o"),
        ("electric-car-45", "Electric-Car-45 96 kW (A-1)", "#7c3aed", "s"),
    ):
        sub = sorted(
            [
                r
                for r in be_rows
                if r["sweep"] == "awg_window"
                and r["kiln_id"] == kid
                and r["alloy"] == "kanthal-a1"
                and r["feasible"]
            ],
            key=lambda x: float(x["param_val"]),
        )
        xs = [float(r["param_val"]) for r in sub]
        ys = [float(r["surface_load_w_in2"]) for r in sub]
        ymax1 = max(ymax1, max(ys, default=22.0))
        ax1.plot(xs, ys, color=col, lw=1.8, alpha=0.85, label=lbl)
        for r in sub:
            ok = bool(r["in_kanthal_window"])
            ax1.scatter(
                float(r["param_val"]),
                float(r["surface_load_w_in2"]),
                color=col if ok else "white",
                edgecolor=col,
                s=52,
                marker=mk,
                linewidth=1.5,
                zorder=4,
            )
    infeas = [
        r
        for r in be_rows
        if r["sweep"] == "awg_window" and r["alloy"] == "kanthal-a1" and not r["feasible"]
    ]
    infeas_txt = ", ".join(
        f"{'FL' if r['kiln_id'].startswith('example') else 'Car45'} AWG {r['wire_gauge']}"
        for r in infeas
    )
    ax1.text(
        0.03,
        0.72,
        f"Filled: in 2-4x pitch & <=17.5 W/in2\nHollow: outside pitch/load window\n"
        f"Wire < groove fail: {infeas_txt or 'none'}",
        transform=ax1.transAxes,
        ha="left",
        va="top",
        fontsize=7.3,
        bbox={"boxstyle": "round,pad=0.32", "fc": "#f8fafc", "ec": "#cbd5e1"},
    )
    ax1.set_ylim(0.0, ymax1 * 1.18)
    ax1.set_xlim(7.5, 16.5)
    ax1.set_xticks(list(range(8, 17)))
    ax1.set_xlabel("Wire Gauge (AWG)")
    ax1.set_ylabel("Coil Surface Load (W/in2)")
    ax1.set_title(
        "79A: Box-Electric Kanthal A-1 AWG Feasibility Window\n"
        "(Krueger 17.5 W/in2 Limit & Groove-Run Constraint)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.3, loc="upper left", framealpha=0.92)

    # 79B: Box-Electric Backup Insulation (0..4 in Kaowool) + 480V Breaker Summary
    ax2_r = ax2.twinx()
    b_styles = (
        ("example-electric-front-loader", "Front-Loader", "#0284c7", "#ea580c", "o"),
        ("electric-car-45", "Electric-Car-45", "#4f46e5", "#dc2626", "s"),
    )
    ymax2_l = 10.0
    ymax2_r = 120.0
    for kid, lbl, col_l, col_r, mk in b_styles:
        sub = sorted(
            [r for r in be_rows if r["sweep"] == "backup_insulation" and r["kiln_id"] == kid],
            key=lambda x: float(x["param_val"]),
        )
        xs = [float(r["param_val"]) for r in sub]
        ql = [float(r["steady_loss_kW"]) for r in sub]
        tc = [float(r["wall_cold_C"]) for r in sub]
        ymax2_l = max(ymax2_l, max(ql, default=10.0))
        ymax2_r = max(ymax2_r, max(tc, default=120.0))
        ax2.plot(xs, ql, color=col_l, marker=mk, lw=2.0, label=f"{lbl} Loss (kW)")
        ax2_r.plot(xs, tc, color=col_r, marker=mk, ls="--", lw=1.7, label=f"{lbl} Skin (C)")
    ax2.set_ylim(0.0, ymax2_l * 1.25)
    ax2_r.set_ylim(30.0, ymax2_r * 1.18)
    ax2.set_xlabel("Kaowool 8-pcf Backup Thickness (in)")
    ax2.set_ylabel("Cone 10 Steady Shell Loss (kW)", color="#1d4ed8")
    ax2_r.set_ylabel("Exterior Steel Skin Temp (C)", color="#dc2626")
    ax2.set_title(
        "79B: Kaowool Backup Co-Design & NEC Supply Sizing\n"
        "(Steady Shell Loss vs Skin Temp Across 0..4 in Blanket)"
    )
    ax2.grid(alpha=0.28)
    h2a, l2a = ax2.get_legend_handles_labels()
    h2b, l2b = ax2_r.get_legend_handles_labels()
    ax2.legend(h2a + h2b, l2a + l2b, fontsize=7.2, loc="upper right", framealpha=0.92)
    c_240 = next(
        (r for r in be_rows if r["sweep"] == "circuit_supply" and r["label"] == "240V_1ph_2s"), None
    )
    c_480 = next(
        (r for r in be_rows if r["sweep"] == "circuit_supply" and r["label"] == "480V_3ph_4s"), None
    )
    if c_240 and c_480:
        ax2.text(
            0.97,
            0.14,
            f"Car-45 (96 kW) Supply:\n"
            f"240V 1ph: {c_240['line_current_a']:.0f}A -> {c_240['breaker_a']}A NEC\n"
            f"480V 3ph: {c_480['line_current_a']:.0f}A -> {c_480['breaker_a']}A NEC",
            transform=ax2.transAxes,
            ha="right",
            va="bottom",
            fontsize=7.3,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )

    # 79C: Multi-Chamber Wood Kiln Hydraulic Loss Breakdown
    kilns_hyd = ("fujiwara-bizen", "bidai", "kawaii")
    buckets = (
        ("Intake & Firebox/Dogi", "#dc2626"),
        ("Partition & Himitsu Flues", "#ea580c"),
        ("Chambers & Collector", "#eab308"),
        ("Stack Turn", "#0ea5e9"),
        ("Chimney Flue & Outlet", "#4f46e5"),
    )
    y_h = np.arange(len(kilns_hyd))
    lefts = np.zeros(len(kilns_hyd), dtype=float)
    for b_name, col in buckets:
        vals = [
            sum(
                float(r["loss_share_pct"])
                for r in hyd_rows
                if r["kiln_id"] == kid and r["bucket"] == b_name
            )
            for kid in kilns_hyd
        ]
        ax3.barh(y_h, vals, left=lefts, height=0.52, color=col, alpha=0.90, label=b_name)
        lefts += np.array(vals, dtype=float)
    for idx_k, kid in enumerate(kilns_hyd):
        first = next(r for r in hyd_rows if r["kiln_id"] == kid)
        ax3.text(
            101.5,
            idx_k,
            f"{first['total_lift_Pa']:.1f} Pa | {first['air_kg_s']:.3f} kg/s\n"
            f"kept={first['kept_kW']:.0f} kW",
            va="center",
            ha="left",
            fontsize=7.4,
            color="#0f172a",
        )
    ax3.set_xlim(0.0, 134.0)
    ax3.set_ylim(-0.55, len(kilns_hyd) + 0.35)
    ax3.set_yticks(y_h)
    ax3.set_yticklabels(["Fujiwara\nBizen", "Bidai\nClimbing", "Kawaii\nClimbing"], fontsize=8.5)
    ax3.set_xlabel("Share of Settled Draft Pressure Loss at 1285 C (%)")
    ax3.set_title(
        "79C: Multi-Chamber Wood Kiln Hydraulic Anatomy\n"
        "(Bizen vs Climbing Kilns Leg-by-Leg Loss Share)"
    )
    ax3.grid(axis="x", alpha=0.28)
    ax3.legend(fontsize=7.0, loc="upper center", ncol=3, framealpha=0.92)

    # 79D: Fujiwara Bizen Cone 10 Settled Thermal Surplus (Kept Heat - Steady Shell Loss)
    pick_specs = (
        ("wood_moisture", "mc_28pct", "Wood 28% MC"),
        ("wood_moisture", "mc_5pct", "Wood 5% MC"),
        ("overcoat_thick", "ov_6in", "Overcoat 6 in"),
        ("overcoat_thick", "ov_0in", "Overcoat 0 in"),
        ("chimney_height", "ch_35ft", "Height 35 ft"),
        ("chimney_height", "ch_15ft", "Height 15 ft"),
        ("chimney_bore", "bore_14in", "Bore 14 in"),
        ("chimney_bore", "bore_12in", "Bore 12 in"),
        ("chimney_bore", "bore_8in", "Bore 8 in"),
        ("chimney_height", "ch_25ft", "Base (25ft,10in,16%MC)"),
    )
    picked: list[tuple[str, dict[str, Any]]] = []
    for sw_name, lbl_key, disp in pick_specs:
        match = next((r for r in bz_rows if r["sweep"] == sw_name and r["label"] == lbl_key), None)
        if match is not None:
            picked.append((disp, match))
    if picked:
        y4 = np.arange(len(picked))
        surplus_vals = [float(r["thermal_surplus_kW"]) for _, r in picked]
        cols4 = ["#16a34a" if v > 0.0 else "#dc2626" for v in surplus_vals]
        ax4.axvline(0.0, color="#0f172a", ls="--", lw=1.3, label="Cone 10 Stall Boundary (0 kW)")
        ax4.barh(y4, surplus_vals, height=0.60, color=cols4, alpha=0.88)
        lo4 = min([*surplus_vals, -15.0])
        hi4 = max([*surplus_vals, 25.0])
        pad4_l = max(abs(lo4) * 0.72, 40.0)
        pad4_r = max(abs(hi4) * 0.50, 38.0)
        ax4.set_xlim(lo4 - pad4_l, hi4 + pad4_r)
        span4 = (hi4 + pad4_r) - (lo4 - pad4_l)
        for yi, (_, r), sv in zip(y4, picked, surplus_vals, strict=True):
            ha = "left" if sv >= 0.0 else "right"
            off = 0.015 * span4 if sv >= 0.0 else -0.015 * span4
            ax4.text(
                sv + off,
                yi,
                f"{sv:+.1f} kW ({r['air_kg_s']:.3f} kg/s)",
                va="center",
                ha=ha,
                fontsize=6.9,
                color="#0f172a",
            )
        ax4.set_yticks(y4)
        ax4.set_yticklabels([disp for disp, _ in picked], fontsize=7.6)
        ax4.legend(fontsize=7.3, loc="lower right", framealpha=0.92)
    ax4.set_xlabel("Cone 10 Settled Thermal Surplus = Kept Heat - Shell Loss (kW)")
    ax4.set_title(
        "79D: Fujiwara Bizen Cone 10 Thermal Surplus Levers\n"
        "(Bore, Stack Height, Clay-Straw Overcoat & Wood Moisture)"
    )
    ax4.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave79_box_electric_and_bizen_hydraulics.png", dpi=180)
    plt.close(fig)


def run_wave79() -> int:
    """Audit Box-Electric coil/NEC/backup co-design & Bizen/Climbing multi-chamber hydraulics."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    p_fl = RESOLVED_DIR / "example-electric-front-loader.yaml"
    p_c45 = RESOLVED_DIR / "electric-car-45.yaml"
    be_rows: list[dict[str, Any]] = []

    print("Wave 79A: evaluating Box-Electric AWG, NEC supply, backup & power sweeps...", flush=True)
    for kid, path in (("example-electric-front-loader", p_fl), ("electric-car-45", p_c45)):
        for awg in range(8, 17):
            be_rows.append(
                _eval_box_electric(
                    path,
                    {"elements.wire_gauge": str(awg)},
                    kiln_id=kid,
                    sweep="awg_window",
                    label=f"a1_awg{awg}",
                    param_val=float(awg),
                    run_transient=False,
                )
            )
    for al_id in ("kanthal-apm", "nikrothal-80"):
        for awg in (10, 12, 14):
            be_rows.append(
                _eval_box_electric(
                    p_fl,
                    {"elements.alloy": al_id, "elements.wire_gauge": str(awg)},
                    kiln_id="example-electric-front-loader",
                    sweep="awg_window",
                    label=f"{al_id}_awg{awg}",
                    param_val=float(awg),
                    run_transient=False,
                )
            )
    for idx_c, (v_s, ph_s, ser_s) in enumerate(
        (
            ("208 V", "1", "2"),
            ("240 V", "1", "2"),
            ("208 V", "3", "2"),
            ("240 V", "3", "2"),
            ("480 V", "3", "2"),
            ("480 V", "3", "3"),
            ("480 V", "3", "4"),
        ),
        start=1,
    ):
        v_num = v_s.split()[0]
        be_rows.append(
            _eval_box_electric(
                p_c45,
                {"elements.voltage": v_s, "elements.phase": ph_s, "elements.in_series": ser_s},
                kiln_id="electric-car-45",
                sweep="circuit_supply",
                label=f"{v_num}V_{ph_s}ph_{ser_s}s",
                param_val=float(idx_c),
                run_transient=False,
            )
        )
    for kid, path in (("example-electric-front-loader", p_fl), ("electric-car-45", p_c45)):
        for b_in in (0.0, 1.0, 2.0, 3.0, 4.0):
            be_rows.append(
                _eval_box_electric(
                    path,
                    {
                        "chamber.backup": f"{b_in:g} in",
                        "roof.backup": f"{b_in:g} in",
                        "door.backup": f"{b_in:g} in",
                    },
                    kiln_id=kid,
                    sweep="backup_insulation",
                    label=f"backup_{b_in:g}in",
                    param_val=b_in,
                    run_transient=True,
                )
            )
    for pw_w in (8640, 11520, 14400, 17280):
        be_rows.append(
            _eval_box_electric(
                p_fl,
                {"elements.power": f"{pw_w} W"},
                kiln_id="example-electric-front-loader",
                sweep="power_scale",
                label=f"pw_{pw_w}W",
                param_val=pw_w / 1000.0,
                run_transient=True,
            )
        )
    for pw_w in (72000, 96000, 120000, 144000):
        be_rows.append(
            _eval_box_electric(
                p_c45,
                {"elements.power": f"{pw_w} W"},
                kiln_id="electric-car-45",
                sweep="power_scale",
                label=f"pw_{pw_w}W",
                param_val=pw_w / 1000.0,
                run_transient=True,
            )
        )

    print("Wave 79B: evaluating Bizen & Climbing hydraulic anatomy + Bizen sweeps...", flush=True)
    t_c10 = 1558.15
    hyd_rows: list[dict[str, Any]] = []
    for kid, mod in (
        ("fujiwara-bizen", bizen_heat),
        ("bidai", climbing_heat),
        ("kawaii", climbing_heat),
    ):
        k_obj: Any = build.load(RESOLVED_DIR / f"{kid}.yaml")
        gp = mod.gas_path(k_obj, t_c10)
        tot_loss = max(sum(float(lg.loss) for lg in gp.legs), 1e-9)
        for l_idx, lg in enumerate(gp.legs, start=1):
            hyd_rows.append(
                {
                    "kiln_id": kid,
                    "leg_idx": l_idx,
                    "leg_name": lg.name,
                    "bucket": _bucket_wood_leg(lg.name),
                    "zone": lg.zone,
                    "area_m2": round(float(lg.area), 4),
                    "velocity_m_s": round(float(lg.velocity), 2),
                    "buoyancy_Pa": round(float(lg.buoyancy), 2),
                    "loss_Pa": round(float(lg.loss), 2),
                    "loss_share_pct": round(100.0 * float(lg.loss) / tot_loss, 2),
                    "total_lift_Pa": round(float(gp.lift), 2),
                    "air_kg_s": round(float(gp.air), 4),
                    "kept_kW": round(float(gp.kept) / 1000.0, 1),
                    "top_temp_C": round(float(gp.top) - 273.15, 1),
                }
            )

    p_bz = RESOLVED_DIR / "fujiwara-bizen.yaml"
    bz_rows: list[dict[str, Any]] = []
    for h_in in (180, 240, 300, 360, 420):
        bz_rows.append(
            _eval_bizen(
                p_bz,
                {"chimney.top_above_ch1": f"{h_in} in"},
                sweep="chimney_height",
                label=f"ch_{h_in // 12}ft",
                param_val=h_in / 12.0,
            )
        )
    for b_in in (8, 10, 12, 14):
        bz_rows.append(
            _eval_bizen(
                p_bz,
                {"chimney.bore_diameter": f"{b_in} in"},
                sweep="chimney_bore",
                label=f"bore_{b_in}in",
                param_val=float(b_in),
            )
        )
    for ov_in in (0.0, 1.5, 3.0, 4.5, 6.0):
        bz_rows.append(
            _eval_bizen(
                p_bz,
                {"overcoat.thickness": f"{ov_in:g} in", "stack.damper_height": "30 in"},
                sweep="overcoat_thick",
                label=f"ov_{ov_in:g}in",
                param_val=ov_in,
            )
        )
    for mc in (0.05, 0.10, 0.16, 0.22, 0.28):
        bz_rows.append(
            _eval_bizen(
                p_bz,
                {"fire.moisture": f"{mc:.2f}"},
                sweep="wood_moisture",
                label=f"mc_{round(mc * 100)}pct",
                param_val=100.0 * mc,
            )
        )

    _write_table(be_rows, "wave79_box_electric_codesign")
    _write_table(hyd_rows, "wave79_bizen_climbing_hydraulics")
    _write_table(bz_rows, "wave79_bizen_sensitivity")
    _plot_wave79(be_rows, hyd_rows, bz_rows)
    _write_design_rules()

    lines = [
        "## Wave 79 — Box-Electric Co-Design & Multi-Chamber Wood Kiln Hydraulics",
        "",
        f"- **Evaluated:** `{len(be_rows)}` box-electric AWG/supply/backup/power runs +"
        f" `{len(hyd_rows)}` hydraulic legs across `fujiwara-bizen`/`bidai`/`kawaii` +"
        f" `{len(bz_rows)}` `fujiwara-bizen` settled thermal/draft sensitivity sweeps.",
        "- **Outputs:** `wave79_box_electric_codesign.csv/.json`,"
        " `wave79_bizen_climbing_hydraulics.csv/.json`,"
        " `wave79_bizen_sensitivity.csv/.json`,"
        " `plots/wave79_box_electric_and_bizen_hydraulics.png`.",
        "",
        "### 79A — Box-Electric Kaowool Backup Sweeps",
        "",
        "| Kiln | Case | Steady (kW) | Skin (C) | Climb (h) | Energy (MJ) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for br in [r for r in be_rows if r["sweep"] == "backup_insulation"]:
        lines.append(
            f"| `{br['kiln_id']}` | `{br['label']}` | {br['steady_loss_kW']}"
            f" | {br['wall_cold_C']} | {br['time_h']} | {br['energy_MJ']} |"
        )
    lines.extend(
        [
            "",
            "### 79B — Fujiwara Bizen Cone 10 Settled Thermal-Draft Balance",
            "",
            "| Sweep | Case | Steady (kW) | Kept (kW) | Surplus (kW) | Air (kg/s) |",
            "|---|---|---:|---:|---:|---:|",
        ]
    )
    for zr in bz_rows:
        lines.append(
            f"| {zr['sweep']} | `{zr['label']}` | {zr['steady_loss_kW']}"
            f" | {zr['kept_kW']} | {zr['thermal_surplus_kW']:+.2f} | {zr['air_kg_s']:.4f} |"
        )
    _append_summary("<!-- START:WAVE79 -->", "\n".join(lines))
    print(
        f"Wave 79 complete: {len(be_rows)} box_elec + {len(hyd_rows)} hyd_legs"
        f" + {len(bz_rows)} bizen -> {OUT_DIR}"
    )
    return 0


def _plot_wave80(
    st_rows: list[dict[str, Any]],
    gb_rows: list[dict[str, Any]],
    atlas: dict[str, Any],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(19.2, 6.0), constrained_layout=True)

    # 80A-Left: Vertical Thermal Stratification (2-level vs 3-level across real studio kilns)
    sub_2 = [r for r in st_rows if int(r["levels"]) == 2]
    sub_2_sorted = sorted(
        sub_2,
        key=lambda x: (str(x["kiln_id"]), str(x["flow_dir"]), float(x["ramp_C_h"])),
        reverse=True,
    )
    if sub_2_sorted:
        y1 = np.arange(len(sub_2_sorted))
        vals1 = [float(r["end_spread_K"]) for r in sub_2_sorted]
        cols1 = [
            "#0284c7"
            if r["archetype"] == "electric"
            else ("#ea580c" if r["flow_dir"] == "up" else "#7c3aed")
            for r in sub_2_sorted
        ]
        ax1.axvline(0.0, color="#334155", lw=1.0)
        ax1.barh(y1, vals1, height=0.62, color=cols1, alpha=0.88)
        lo_x = min([*vals1, -25.0])
        hi_x = max([*vals1, 25.0])
        pad_l = max(abs(lo_x) * 0.42, 22.0)
        pad_r = max(abs(hi_x) * 0.42, 22.0)
        ax1.set_xlim(lo_x - pad_l, hi_x + pad_r)
        span_x = (hi_x + pad_r) - (lo_x - pad_l)
        for yi, r, v in zip(y1, sub_2_sorted, vals1, strict=True):
            ha = "left" if v >= 0.0 else "right"
            off = 0.015 * span_x if v >= 0.0 else -0.015 * span_x
            ax1.text(
                v + off,
                yi,
                f"{v:+.1f}K ({float(r['delta_cone']):+.2f}c)",
                va="center",
                ha=ha,
                fontsize=6.9,
                color="#0f172a",
            )
        ax1.set_yticks(y1)
        ax1.set_yticklabels(
            [
                f"{str(r['kiln_id']).replace('example-', '')[:16]}\n"
                f"({r['flow_dir']}, {int(r['ramp_C_h'])}C/h)"
                for r in sub_2_sorted
            ],
            fontsize=6.7,
        )
    ax1.set_xlabel("End Vertical Spread dT = T_top - T_bot (K)")
    ax1.set_title(
        "80A: Real-Kiln Vertical Thermal Stratification\n"
        "(2-Tier Stacked Embree+IDA: Updraft vs Downdraft)"
    )
    ax1.grid(axis="x", alpha=0.28)
    leg1 = [
        Line2D([0], [0], color="#0284c7", lw=6, label="Electric (Up)"),
        Line2D([0], [0], color="#ea580c", lw=6, label="Combustion Updraft"),
        Line2D([0], [0], color="#7c3aed", lw=6, label="Combustion Downdraft"),
    ]
    ax1.legend(handles=leg1, fontsize=7.0, loc="upper left", framealpha=0.92)

    # 80B-Mid: Cantera Mixing Accuracy vs Exact Equilibrium + Coal Grate Inset
    mix_rows = [r for r in gb_rows if r["study"] == "cantera_mixing"]
    ax2.axhline(0.15, color="#16a34a", ls="--", lw=1.2, label="Docs Bound @1500C, lam<=2 (0.15%)")
    ax2.axhline(0.90, color="#dc2626", ls=":", lw=1.2, label="Docs Bound @1900C, lam<=3 (0.90%)")
    curve_specs = (
        ("natural_gas", 1285.0, "NG 1285 C", "#0284c7", "-"),
        ("natural_gas", 1500.0, "NG 1500 C", "#0284c7", "--"),
        ("wood_15mc", 1285.0, "Wood 15% 1285 C", "#ea580c", "-"),
        ("wood_15mc", 1500.0, "Wood 15% 1500 C", "#ea580c", "--"),
        ("coal_5mc", 1500.0, "Coal 5% 1500 C", "#7c3aed", "-"),
        ("propane", 1500.0, "Propane 1500 C", "#059669", ":"),
    )
    ymax2 = 1.0
    for f_id, t_c, lbl, col, ls in curve_specs:
        sub = sorted(
            [r for r in mix_rows if r["fuel"] == f_id and abs(float(r["temp_C"]) - t_c) < 1.0],
            key=lambda x: float(x["lam"]),
        )
        xs = [float(r["lam"]) for r in sub]
        ys = [abs(float(r["err_pct_net_heat"])) for r in sub]
        ymax2 = max(ymax2, max(ys, default=1.0))
        ax2.plot(xs, ys, color=col, ls=ls, lw=1.7, marker="o", ms=3.5, label=lbl)
    ax2.set_ylim(-0.04, ymax2 * 1.22)
    ax2.set_xlabel("Air Ratio (lambda)")
    ax2.set_ylabel("|Enthalpy Mixing Error| (% of Net Heat)")
    ax2.set_title(
        "80B: Cantera Unreacted Air-Mixing Verification\n"
        "(0% Table Exact for lam<=1.0; Excess-Air Drift)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=6.8, loc="upper left", framealpha=0.92)
    gr_lo = next(
        (
            r
            for r in gb_rows
            if r["study"] == "coal_grate"
            and abs(float(r["rate_kg_m2h"]) - 85.0) < 0.5
            and abs(float(r["area_m2"]) - 0.50) < 0.02
            and abs(float(r["moisture"]) - 0.06) < 0.005
        ),
        None,
    )
    gr_hi = next(
        (
            r
            for r in gb_rows
            if r["study"] == "coal_grate"
            and abs(float(r["rate_kg_m2h"]) - 200.0) < 0.5
            and abs(float(r["area_m2"]) - 0.50) < 0.02
            and abs(float(r["moisture"]) - 0.06) < 0.005
        ),
        None,
    )
    if gr_lo and gr_hi:
        ax2.text(
            0.03,
            0.55,
            f"Coal Grate Limit (0.50 m2, 6% MC):\n"
            f"Norsker 85 kg/m2h: {gr_lo['gross_input_kW']:.0f} kW"
            f" ({gr_lo['kept_1285C_kW']:.0f} kW kept)\n"
            f"Gebhardt 200 kg/m2h: {gr_hi['gross_input_kW']:.0f} kW"
            f" ({gr_hi['kept_1285C_kW']:.0f} kW kept)",
            transform=ax2.transAxes,
            ha="left",
            va="top",
            fontsize=6.9,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )

    # 80C-Right: 80-Wave Grand Real-Solver Corpus Atlas
    by_dom: dict[str, int] = atlas["rows_by_domain"]
    dom_order = sorted(by_dom.keys(), reverse=True)
    y_d = np.arange(len(dom_order))
    r_vals = [int(by_dom[d]) for d in dom_order]
    ax3.barh(y_d, r_vals, height=0.62, color="#059669", alpha=0.88)
    xmax3 = max(r_vals, default=100) * 1.25
    ax3.set_xlim(0.0, xmax3)
    for yi, rv in zip(y_d, r_vals, strict=True):
        ax3.text(
            rv + 0.015 * xmax3, yi, f"{rv:,}", va="center", ha="left", fontsize=8.0, color="#0f172a"
        )
    ax3.set_yticks(y_d)
    ax3.set_yticklabels(dom_order, fontsize=7.2)
    ax3.set_xlabel("Verified Real-Solver Rows per 10-Wave Block")
    ax3.set_title(
        f"80C: 80-Wave Grand Real-Solver Corpus\n"
        f"({atlas['total_csv_files']} CSVs, {atlas['total_plots']} PNGs,"
        f" {atlas['total_csv_data_rows']:,} Rows)"
    )
    ax3.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave80_vertical_stratification_grate_and_80wave_atlas.png", dpi=180)
    plt.close(fig)


def run_wave80() -> int:
    """Audit vertical stratification, Cantera air-mixing & grate limits, and 80-wave grand atlas."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    cand_ids = (
        "example-electric-front-loader",
        "example-round-electric",
        "olsen-kit-16",
        "olsen-kit-24",
        "olsen-kit-50",
        "fast-fire",
    )
    st_rows: list[dict[str, Any]] = []
    print(f"Wave 80A: running v2.heat.stacked across {len(cand_ids)} studio kilns...", flush=True)
    for kid in cand_ids:
        sp = resolve_spec(load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml")).spec
        ld = v2_setting.load_from_spec(sp, end="nominal")
        hload = V2HeatLoad(ld.mass, ld.lo, ld.hi, ld.emissivity, ld.reference, ld.gap)
        is_elec = bool(sp.elements) and not sp.burners and not sp.fireboxes
        fds: tuple[Literal["up", "down"], ...] = ("up",) if is_elec else ("up", "down")
        for fd in fds:
            for lvls in (2, 3):
                try:
                    sm = v2_stacked.stacked_model_from_spec(
                        sp,
                        hload,
                        levels=lvls,
                        flow_direction=fd,
                        n_rays=1000,
                        seed=20261110,
                    )
                except NotModelledError, ValueError:
                    continue
                for ramp_ch in (60.0, 150.0):
                    t_room = sm.t_room
                    dur_s = (1558.15 - t_room) / (ramp_ch / 3600.0)
                    sched = v2_firing.Schedule(
                        "setting", ((0.0, t_room), (dur_s, 1558.15)), setting=0
                    )
                    try:
                        fr = v2_firing.fire(sm, sched, t_end=dur_s, sample=600.0)
                    except v2_firing.FiringError, NotModelledError, RuntimeError:
                        continue
                    vs = v2_stacked.top_bottom_spread(fr)
                    ts = np.asarray(fr.t_settings, dtype=float)
                    is_top_first = (
                        len(fr.gas) == vs.levels
                        and 0 <= fr.main < vs.levels
                        and "top" in fr.gas[fr.main].lower()
                        and "bottom" in fr.gas[-1].lower()
                    )
                    t_top_s = ts[:, 0] if is_top_first else ts[:, -1]
                    t_bot_s = ts[:, -1] if is_top_first else ts[:, 0]
                    c_top = cones_kinetic.continuous_cone_number(fr.times, t_top_s)
                    c_bot = cones_kinetic.continuous_cone_number(fr.times, t_bot_s)
                    e_mj = float(fr.energy.get("fuel heat", 0.0)) / 1e6
                    st_rows.append(
                        {
                            "kiln_id": kid,
                            "archetype": "electric" if is_elec else "combustion",
                            "flow_dir": fd,
                            "levels": lvls,
                            "ramp_C_h": ramp_ch,
                            "completed": bool(fr.completed),
                            "duration_h": round(float(fr.times[-1]) / 3600.0, 2),
                            "t_bottom_C": round(vs.t_bottom_k - 273.15, 1),
                            "t_top_C": round(vs.t_top_k - 273.15, 1),
                            "end_spread_K": round(vs.delta_k, 1),
                            "peak_spread_K": round(vs.peak_delta_k, 1),
                            "cone_bottom": round(c_bot, 2),
                            "cone_top": round(c_top, 2),
                            "delta_cone": round(c_top - c_bot, 2),
                            "energy_MJ": round(e_mj, 1),
                        }
                    )

    print("Wave 80B: auditing Cantera air-mixing & coal grate limits...", flush=True)
    gb_rows: list[dict[str, Any]] = []
    fuels: tuple[tuple[str, gas_mod.Fuel], ...] = (
        ("natural_gas", gas_mod.natural_gas()),
        ("propane", gas_mod.propane()),
        ("wood_15mc", gas_mod.wood(0.15, 18.8e6)),
        (
            "coal_5mc",
            gas_mod.solid(
                "bituminous-coal",
                "coal",
                gas_mod.COAL_REFERENCE_BAND.composition,
                0.05,
                25.0e6,
                gas_mod.COAL_REFERENCE_BAND.reference,
            ),
        ),
    )
    for f_id, f_obj in fuels:
        p_base = gas_mod.products(f_obj, 1.0, 294.15)
        for lam in (0.80, 0.85, 0.90, 0.95, 1.00, 1.20, 1.50, 2.00, 2.50, 3.00):
            p_ex = gas_mod.products(f_obj, lam, 294.15)
            for t_c in (1000.0, 1285.0, 1500.0):
                t_k = t_c + 273.15
                b_res = v2_air.burnt(p_base, 1.0, lam * p_base.air, t_k)
                exact_flow = float(p_ex.mass * p_ex.h(t_k))
                err_pct = 100.0 * (exact_flow - float(b_res.flow)) / max(float(p_ex.net_heat), 1.0)
                rel_mj = float(p_ex.released(t_k)) / 1e6
                gb_rows.append(
                    {
                        "study": "cantera_mixing",
                        "fuel": f_id,
                        "lam": lam,
                        "temp_C": t_c,
                        "exact_released_MJ_kg": round(rel_mj, 3),
                        "avail_heat_pct": round(
                            100.0 * float(p_ex.released(t_k)) / max(float(p_ex.net_heat), 1.0), 2
                        ),
                        "err_pct_net_heat": round(err_pct, 4),
                        "held_clamp": bool(b_res.held),
                        "rate_kg_m2h": None,
                        "area_m2": None,
                        "moisture": None,
                        "dry_coal_kg_h": None,
                        "gross_input_kW": None,
                        "kept_1285C_kW": None,
                    }
                )

    for mc in (0.02, 0.06, 0.10):
        c_fuel = gas_mod.solid(
            "bituminous-coal",
            "coal",
            gas_mod.COAL_REFERENCE_BAND.composition,
            mc,
            25.0e6,
            gas_mod.COAL_REFERENCE_BAND.reference,
        )
        p_c12 = gas_mod.products(c_fuel, 1.20, 294.15)
        kept_per_kg = float(p_c12.released(1558.15))
        net_per_kg = float(p_c12.net_heat)
        for rate_h in (85.0, 115.0, 145.0, 175.0, 200.0):
            for area_m2 in (0.15, 0.30, 0.50, 0.80):
                dry_kg_s = float(v2_air.bed_most(c_fuel, area_m2, rate_h / 3600.0))
                gb_rows.append(
                    {
                        "study": "coal_grate",
                        "fuel": "coal_grate",
                        "lam": 1.20,
                        "temp_C": 1285.0,
                        "exact_released_MJ_kg": None,
                        "avail_heat_pct": None,
                        "err_pct_net_heat": None,
                        "held_clamp": False,
                        "rate_kg_m2h": rate_h,
                        "area_m2": area_m2,
                        "moisture": mc,
                        "dry_coal_kg_h": round(dry_kg_s * 3600.0, 2),
                        "gross_input_kW": round(dry_kg_s * net_per_kg / 1000.0, 2),
                        "kept_1285C_kW": round(dry_kg_s * kept_per_kg / 1000.0, 2),
                    }
                )

    _write_table(st_rows, "wave80_stacked_stratification")
    _write_table(gb_rows, "wave80_grate_and_cantera_mixing")

    def _domain80(w_num: int) -> str:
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
        if w_num <= 70:
            return "Waves 61-70: DXF, Climbing, Altitude & Cooldown"
        return "Waves 71-80: Groundhog, Electric, Bizen & Atlas"

    csv_files = sorted(OUT_DIR.glob("wave*.csv"))
    json_files = sorted(OUT_DIR.glob("wave*.json"))
    all_jsons = set(json_files) | {OUT_DIR / "wave80_80wave_atlas_summary.json"}
    plot_files = sorted(PLOTS_DIR.glob("wave*.png"))
    expected_plot = PLOTS_DIR / "wave80_vertical_stratification_grate_and_80wave_atlas.png"
    all_plots = set(plot_files) | {expected_plot}

    total_rows = 0
    rows_by_domain: dict[str, int] = {}
    for cf in csv_files:
        with cf.open("r", encoding="utf-8") as fh:
            n_rows = max(0, sum(1 for _ in fh) - 1)
        total_rows += n_rows
        m = re.match(r"wave(\d+)_", cf.name)
        w_num = int(m.group(1)) if m else 80
        dom = _domain80(w_num)
        rows_by_domain[dom] = rows_by_domain.get(dom, 0) + n_rows

    atlas: dict[str, Any] = {
        "total_waves_completed": 80,
        "total_csv_files": len(csv_files),
        "total_json_files": len(all_jsons),
        "total_plots": len(all_plots),
        "total_csv_data_rows": total_rows,
        "design_rules_count": 76,
        "rows_by_domain": rows_by_domain,
    }
    (OUT_DIR / "wave80_80wave_atlas_summary.json").write_text(
        json.dumps(atlas, indent=2) + "\n", encoding="utf-8"
    )
    _plot_wave80(st_rows, gb_rows, atlas)
    _write_design_rules()

    lines = [
        "## Wave 80 — Vertical Stratification (`v2.heat.stacked`),"
        " Grate/Mixing & 80-Wave Grand Atlas",
        "",
        f"- **Evaluated:** `{len(st_rows)}` vertically stratified `v2.heat.stacked` IDA+Embree"
        f" runs + `{len(gb_rows)}` `v2.heat.air` Cantera mixing & coal grate checks + 80-Wave"
        f" Grand Corpus (`{atlas['total_csv_files']}` CSVs, `{atlas['total_plots']}` PNGs,"
        f" `{atlas['total_csv_data_rows']:,}` real-solver rows, `76` quantitative rules).",
        "- **Outputs:** `wave80_stacked_stratification.csv/.json`,"
        " `wave80_grate_and_cantera_mixing.csv/.json`,"
        " `wave80_80wave_atlas_summary.json`,"
        " `plots/wave80_vertical_stratification_grate_and_80wave_atlas.png`.",
        "",
        "| Kiln | Dir | Levels | Ramp (C/h) | dT End (K) | Peak |dT| (K) | dCone | Energy (MJ) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for sr in [r for r in st_rows if int(r["levels"]) == 2]:
        lines.append(
            f"| `{sr['kiln_id']}` | {sr['flow_dir']} | {sr['levels']} | {sr['ramp_C_h']:.0f}"
            f" | {sr['end_spread_K']:+.1f} | {sr['peak_spread_K']:.1f}"
            f" | {sr['delta_cone']:+.2f} | {sr['energy_MJ']} |"
        )
    _append_summary("<!-- START:WAVE80 -->", "\n".join(lines))
    print(
        f"Wave 80 complete: {len(st_rows)} stacked + {len(gb_rows)} mix/grate + 80-wave atlas"
        f" ({atlas['total_csv_data_rows']:,} rows) -> {OUT_DIR}"
    )
    return 0


def _eval_updraft_car(
    base_path: Path,
    overrides: Mapping[str, str],
    *,
    kiln_id: str,
    sweep: str,
    label: str,
    param_val: float,
    run_transient: bool = True,
) -> dict[str, Any]:
    k: Any = build.varied(base_path, dict(overrides)) if overrides else build.load(base_path)
    g = updraft_kinds.geometry(k)
    t_k = float(k.rating.temperature.kelvin())
    st = updraft_heat.steady_loss(k, t_k)
    gp = updraft_path.gas_path(k, t_k)
    ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))
    exit_area = g.flues * g.flue_width * g.flue_length
    inlet_area = 2 * g.per_side * math.pi * (g.port_diameter**2) / 4.0

    reached: bool | None = None
    time_h: float | None = None
    gross_mj: float | None = None
    spec_mj_kg: float | None = None
    final_ramp_c_h: float | None = None
    if run_transient:
        f = updraft_heat.fire(k, loaded=True, limit_hours=24.0)
        reached = bool(f.reached)
        elapsed_s = float(f.points[-1].time)
        time_h = round(elapsed_s / 3600.0, 2)
        g_mj = float(f.power) * elapsed_s / 1e6
        gross_mj = round(g_mj, 1)
        spec_mj_kg = round(g_mj / max(ware_kg, 1e-6), 2)
        final_ramp_c_h = round(float(f.final_rate), 1)

    return {
        "kiln_id": kiln_id,
        "sweep": sweep,
        "label": label,
        "param_val": round(param_val, 3),
        "flue_length_in": round(g.flue_length / IN_TO_M, 2),
        "port_diam_in": round(g.port_diameter / IN_TO_M, 2),
        "wall_backup_in": round(g.backup / IN_TO_M, 2),
        "air_ratio": round(float(gp.air_ratio), 2),
        "exit_inlet_ratio": round(exit_area / max(inlet_area, 1e-9), 3),
        "surplus_Pa": round(float(gp.surplus), 2),
        "open_air_ratio": round(float(gp.open_air_ratio), 2),
        "carried_pct": round(100.0 * float(gp.carried), 1),
        "flame_temp_C": round(float(gp.flame_temperature) - 273.15, 1),
        "clearance_v_m_s": round(float(gp.clearance_velocity), 2),
        "residence_s": round(float(gp.residence), 2),
        "h_rad_W_m2K": round(float(gp.radiation), 1),
        "h_conv_W_m2K": round(float(gp.convection), 1),
        "steady_loss_kW": round(st.total / 1000.0, 2),
        "floor_loss_kW": round(
            next((v.heat_flow / 1000.0 for n, v in st.parts.items() if "floor" in n.lower()), 0.0),
            2,
        ),
        "arch_loss_kW": round(
            next((v.heat_flow / 1000.0 for n, v in st.parts.items() if "arch" in n.lower()), 0.0),
            2,
        ),
        "door_loss_kW": round(
            next((v.heat_flow / 1000.0 for n, v in st.parts.items() if "door" in n.lower()), 0.0),
            2,
        ),
        "ware_kg": round(ware_kg, 1),
        "reached": reached,
        "time_h": time_h,
        "gross_MJ": gross_mj,
        "specific_MJ_kg_ware": spec_mj_kg,
        "final_ramp_C_h": final_ramp_c_h,
    }


def _wave81_draft_band_worker(path_str: str) -> dict[str, Any] | None:
    p = Path(path_str)
    sp = resolve_spec(load_spec(p)).spec
    if bool(sp.elements) and not sp.burners and not sp.fireboxes:
        return None
    try:
        path = draft_path_from_spec(sp)
    except NotModelledError, ValueError:
        return None
    f_kinds = {f.fuel_kind for f in sp.fuels if f.fuel_kind}
    if sp.fireboxes or "wood" in f_kinds:
        fuel = gas_mod.wood(0.15, 18.8e6)
    elif "coal" in f_kinds:
        fuel = gas_mod.solid(
            "coal",
            "coal",
            gas_mod.COAL_REFERENCE_BAND.composition,
            0.05,
            25.0e6,
            gas_mod.COAL_REFERENCE_BAND.reference,
        )
    elif "propane" in f_kinds or "lp" in f_kinds:
        fuel = gas_mod.propane()
    else:
        fuel = gas_mod.natural_gas()
    prod = gas_mod.products(fuel, 1.10, path.t_room)
    temps: dict[str, float] = dict.fromkeys((*path.zones, "firebox", "chamber", "chimney"), 1558.15)
    try:
        d_rough = draft_mod.draw(path, temps, prod)
        d_smooth = draft_mod.draw(replace(path, rough=0.0, alt=None), temps, prod)
        d_most = draft_mod.draw(path.most(), temps, prod)
    except ValueError, RuntimeError, ZeroDivisionError:
        return None
    if d_rough.air <= 1e-6 or d_most.air <= 1e-6:
        return None
    lift_pa = sum(float(b) for _, b, _ in d_rough.terms)
    rough_pct = 100.0 * (d_smooth.air / d_rough.air - 1.0)
    tot_pct = 100.0 * (d_most.air / d_rough.air - 1.0)
    fit_pct = max(0.0, tot_pct - rough_pct)
    return {
        "kiln_id": sp.id,
        "draft_mode": str(sp.mode or "other"),
        "air_rough_kg_s": round(float(d_rough.air), 4),
        "air_smooth_wall_kg_s": round(float(d_smooth.air), 4),
        "air_most_kg_s": round(float(d_most.air), 4),
        "lift_Pa": round(lift_pa, 2),
        "rough_only_pct": round(rough_pct, 2),
        "fitting_band_pct": round(fit_pct, 2),
        "total_band_pct": round(tot_pct, 2),
        "n_elements": len(path.elements),
    }


def _plot_wave81(
    car_rows: list[dict[str, Any]],
    band_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(19.2, 6.0), constrained_layout=True)

    # 81A-Left: Exit-Flue Length vs Surplus Draft (Pa) & Carried Full-Fire Share (%)
    ax1_r = ax1.twinx()
    ax1.axhline(0.0, color="#0f172a", ls=":", lw=1.2, label="0 Pa Blow-Out Threshold")
    s_vals_all: list[float] = []
    for kid, lbl, col_s, col_c, mk in (
        ("olsen-50-car", "Olsen 50 Car", "#0284c7", "#ea580c", "o"),
        ("kaneko-car", "Kaneko 500 Car", "#7c3aed", "#dc2626", "s"),
    ):
        sub = sorted(
            [r for r in car_rows if r["kiln_id"] == kid and r["sweep"] == "flue_length"],
            key=lambda x: float(x["param_val"]),
        )
        xs = [float(r["param_val"]) for r in sub]
        sur = [float(r["surplus_Pa"]) for r in sub]
        car = [float(r["carried_pct"]) for r in sub]
        s_vals_all.extend(sur)
        ax1.plot(xs, sur, color=col_s, marker=mk, lw=2.0, label=f"{lbl} Surplus (Pa)")
        ax1_r.plot(xs, car, color=col_c, marker=mk, ls="--", lw=1.7, label=f"{lbl} Carried (%)")
    lo1 = min([*s_vals_all, -4.0])
    hi1 = max([*s_vals_all, 8.0])
    span1 = max(hi1 - lo1, 8.0)
    ax1.set_ylim(lo1 - 0.42 * span1, hi1 + 0.16 * span1)
    ax1_r.set_ylim(55.0, 108.0)
    ax1.set_xlabel("Crown Exit-Flue Length (in)")
    ax1.set_ylabel("Damper-Open Draft Surplus (Pa)", color="#1d4ed8")
    ax1_r.set_ylabel("Full-Fire Carried by Draft (%)", color="#dc2626")
    ax1.set_title(
        "81A-Left: Car-Kiln Exit-Flue Sizing & Draft\n"
        "(50 ft3 vs 500 ft3 Damper-Open Cone 10 Surplus)"
    )
    ax1.grid(alpha=0.28)
    h1a, l1a = ax1.get_legend_handles_labels()
    h1b, l1b = ax1_r.get_legend_handles_labels()
    ax1.legend(h1a + h1b, l1a + l1b, fontsize=6.9, loc="lower right", framealpha=0.92)

    # 81A-Mid: Backup Package Specific Energy & Steady Shell Loss + Air Ratio Box
    pkgs = (
        ("dense_2.5in", "Dense\n2.5in"),
        ("base_ifb", "Base\nIFB"),
        ("ifb23_4.5in", "IFB23\n4.5in"),
        ("kaowool_2.5in", "Kaowool\n2.5in"),
        ("kaowool_4.5in", "Kaowool\n4.5in"),
    )
    x2 = np.arange(len(pkgs))
    bw = 0.36
    ymax2 = 10.0
    for idx_k, (kid, lbl, col) in enumerate(
        (("olsen-50-car", "Olsen 50 Car", "#0284c7"), ("kaneko-car", "Kaneko 500 Car", "#7c3aed"))
    ):
        vals2: list[float] = []
        losses2: list[float] = []
        for pk_id, _ in pkgs:
            m_row = next(
                (
                    r
                    for r in car_rows
                    if r["kiln_id"] == kid
                    and r["sweep"] == "backup_package"
                    and r["label"] == pk_id
                ),
                None,
            )
            vals2.append(float(m_row["specific_MJ_kg_ware"] or 0.0) if m_row else 0.0)
            losses2.append(float(m_row["steady_loss_kW"] or 0.0) if m_row else 0.0)
        ymax2 = max(ymax2, max(vals2, default=10.0))
        off = (idx_k - 0.5) * bw
        bars = ax2.bar(x2 + off, vals2, width=bw, color=col, alpha=0.88, label=lbl)
        for br, kw_v in zip(bars, losses2, strict=True):
            ax2.text(
                br.get_x() + br.get_width() / 2.0,
                br.get_height() + 0.14,
                f"{kw_v:.0f}kW",
                ha="center",
                va="bottom",
                fontsize=6.5,
                color="#0f172a",
            )
    ax2.set_ylim(0.0, ymax2 * 1.34)
    ax2.set_xticks(x2)
    ax2.set_xticklabels([d for _, d in pkgs], fontsize=7.6)
    ax2.set_ylabel("Cone 10 Specific Fuel Energy (MJ / kg ware)")
    ax2.set_title(
        "81A-Right: Updraft Car Backup Envelope\n(Specific Energy & Cone 10 Shell Loss kW)"
    )
    ax2.grid(axis="y", alpha=0.28)
    ax2.legend(fontsize=7.2, loc="upper left", framealpha=0.92)
    k_l10 = next(
        (
            r
            for r in car_rows
            if r["kiln_id"] == "kaneko-car"
            and r["sweep"] == "air_ratio"
            and abs(float(r["param_val"]) - 1.0) < 0.02
        ),
        None,
    )
    k_l14 = next(
        (
            r
            for r in car_rows
            if r["kiln_id"] == "kaneko-car"
            and r["sweep"] == "air_ratio"
            and abs(float(r["param_val"]) - 1.4) < 0.02
        ),
        None,
    )
    o_l10 = next(
        (
            r
            for r in car_rows
            if r["kiln_id"] == "olsen-50-car"
            and r["sweep"] == "air_ratio"
            and abs(float(r["param_val"]) - 1.0) < 0.02
        ),
        None,
    )
    o_l14 = next(
        (
            r
            for r in car_rows
            if r["kiln_id"] == "olsen-50-car"
            and r["sweep"] == "air_ratio"
            and abs(float(r["param_val"]) - 1.4) < 0.02
        ),
        None,
    )
    if k_l10 and k_l14 and o_l10 and o_l14:
        dp_k = 100.0 * (float(k_l14["gross_MJ"]) / float(k_l10["gross_MJ"]) - 1.0)
        dp_o = 100.0 * (float(o_l14["gross_MJ"]) / float(o_l10["gross_MJ"]) - 1.0)
        ax2.text(
            0.97,
            0.96,
            f"Excess Air (lam 1.0->1.4):\nOlsen-50: +{dp_o:.1f}% NG\nKaneko-500: +{dp_k:.1f}% NG",
            transform=ax2.transAxes,
            ha="right",
            va="top",
            fontsize=7.0,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )

    # 81B-Right: Top 16 Archive Kilns Roughness vs Fitting Draft Uncertainty Band
    top_band = sorted(band_rows, key=lambda x: float(x["total_band_pct"]))[-16:]
    if top_band:
        y3 = np.arange(len(top_band))
        r_pct = np.array([float(r["rough_only_pct"]) for r in top_band], dtype=float)
        f_pct = np.array([float(r["fitting_band_pct"]) for r in top_band], dtype=float)
        t_pct = r_pct + f_pct
        ax3.barh(
            y3,
            r_pct,
            height=0.62,
            color="#ea580c",
            alpha=0.88,
            label="Wall Roughness (3.05->0 mm)",
        )
        ax3.barh(
            y3,
            f_pct,
            left=r_pct,
            height=0.62,
            color="#0284c7",
            alpha=0.88,
            label="Fittings & Geom Band",
        )
        xmax3 = max(float(np.max(t_pct)), 20.0) * 1.26
        ax3.set_xlim(0.0, xmax3)
        for yi, tv in zip(y3, t_pct, strict=True):
            ax3.text(
                tv + 0.015 * xmax3,
                yi,
                f"+{tv:.1f}%",
                va="center",
                ha="left",
                fontsize=6.9,
                color="#0f172a",
            )
        ax3.set_yticks(y3)
        ax3.set_yticklabels(
            [str(r["kiln_id"]).replace("example-", "")[:22] for r in top_band],
            fontsize=7.1,
        )
        med_r = float(np.median([float(r["rough_only_pct"]) for r in band_rows]))
        med_t = float(np.median([float(r["total_band_pct"]) for r in band_rows]))
        p90_t = float(np.percentile([float(r["total_band_pct"]) for r in band_rows], 90.0))
        ax3.text(
            0.97,
            0.21,
            f"Archive Fleet (N={len(band_rows)}):\n"
            f"Median Rough: +{med_r:.1f}%\n"
            f"Median Total: +{med_t:.1f}% (P90 +{p90_t:.1f}%)",
            transform=ax3.transAxes,
            ha="right",
            va="bottom",
            fontsize=7.0,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )
        ax3.legend(fontsize=7.0, loc="lower right", framealpha=0.92)
    ax3.set_xlabel("Open-Damper Airflow Increase Above Conservative End (%)")
    ax3.set_title(
        "81B: Archive Masonry Roughness & Fitting Draft Band\n"
        "(Top 16 Natural-Draft Kilns via draft.Path.most())"
    )
    ax3.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave81_car_kiln_and_draft_roughness_band.png", dpi=180)
    plt.close(fig)


def run_wave81() -> int:
    """Audit updraft car-kiln co-design & full-archive masonry roughness/fitting draft band."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    p_o50 = RESOLVED_DIR / "olsen-50-car.yaml"
    p_kan = RESOLVED_DIR / "kaneko-car.yaml"
    car_rows: list[dict[str, Any]] = []

    print(
        "Wave 81A: evaluating Updraft Car-Kiln flue, port, backup & air-ratio sweeps...", flush=True
    )
    for kid, path in (("olsen-50-car", p_o50), ("kaneko-car", p_kan)):
        for fl_in in (5.0, 6.0, 7.25, 8.5, 10.0, 12.0):
            car_rows.append(
                _eval_updraft_car(
                    path,
                    {"flues.length": f"{fl_in:g} in"},
                    kiln_id=kid,
                    sweep="flue_length",
                    label=f"flue_{fl_in:g}in",
                    param_val=fl_in,
                    run_transient=False,
                )
            )
        for pd_in in (2.0, 2.5, 3.0, 3.5):
            car_rows.append(
                _eval_updraft_car(
                    path,
                    {"burners.port_diameter": f"{pd_in:g} in"},
                    kiln_id=kid,
                    sweep="port_diameter",
                    label=f"port_{pd_in:g}in",
                    param_val=pd_in,
                    run_transient=False,
                )
            )
        pkg_specs: tuple[tuple[str, dict[str, str], float], ...] = (
            (
                "dense_2.5in",
                {
                    "chamber.backup": "2.5 in",
                    "arch.backup": "2.5 in",
                    "floor.backup": "2.5 in",
                    "chamber.backup_material": "firebrick-medium-duty-smithfield",
                    "arch.backup_material": "firebrick-medium-duty-smithfield",
                    "floor.backup_material": "firebrick-medium-duty-smithfield",
                },
                1.0,
            ),
            ("base_ifb", {}, 2.0),
            (
                "ifb23_4.5in",
                {
                    "chamber.backup": "4.5 in",
                    "arch.backup": "4.5 in",
                    "floor.backup": "4.5 in",
                    "chamber.backup_material": "ifb-k23",
                    "arch.backup_material": "ifb-k23",
                    "floor.backup_material": "ifb-k23",
                },
                3.0,
            ),
            (
                "kaowool_2.5in",
                {
                    "chamber.backup": "2.5 in",
                    "arch.backup": "2.5 in",
                    "floor.backup": "2.5 in",
                    "chamber.backup_material": "kaowool-blanket-8pcf",
                    "arch.backup_material": "kaowool-blanket-8pcf",
                    "floor.backup_material": "ifb-k23",
                },
                4.0,
            ),
            (
                "kaowool_4.5in",
                {
                    "chamber.backup": "4.5 in",
                    "arch.backup": "4.5 in",
                    "floor.backup": "4.5 in",
                    "chamber.backup_material": "kaowool-blanket-8pcf",
                    "arch.backup_material": "kaowool-blanket-8pcf",
                    "floor.backup_material": "ifb-k23",
                },
                5.0,
            ),
        )
        for pk_lbl, pk_ov, pv in pkg_specs:
            car_rows.append(
                _eval_updraft_car(
                    path,
                    pk_ov,
                    kiln_id=kid,
                    sweep="backup_package",
                    label=pk_lbl,
                    param_val=pv,
                    run_transient=True,
                )
            )
        for lam_s in ("0.90", "1.00", "1.10", "1.25", "1.40"):
            car_rows.append(
                _eval_updraft_car(
                    path,
                    {"burners.air_ratio": lam_s},
                    kiln_id=kid,
                    sweep="air_ratio",
                    label=f"lam_{lam_s}",
                    param_val=float(lam_s),
                    run_transient=True,
                )
            )

    paths = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
    print(
        f"Wave 81B: auditing masonry roughness/fitting draft band across {len(paths)} specs...",
        flush=True,
    )
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    band_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(_wave81_draft_band_worker, [str(p) for p in paths]):
            if res is not None:
                band_rows.append(res)

    _write_table(car_rows, "wave81_updraft_car_codesign")
    _write_table(band_rows, "wave81_draft_roughness_band")
    _plot_wave81(car_rows, band_rows)
    _write_design_rules()

    lines = [
        "## Wave 81 — Updraft Car-Kiln Co-Design & Archive Masonry Roughness Draft Band",
        "",
        f"- **Evaluated:** `{len(car_rows)}` updraft car-kiln flue/port/backup/air-ratio runs"
        f" (`olsen-50-car` + `kaneko-car`) + `{len(band_rows)}` archive natural-draft paths"
        f" audited across wall roughness (`3.05 -> 0 mm`) & fittings band (`draft.Path.most()`).",
        "- **Outputs:** `wave81_updraft_car_codesign.csv/.json`,"
        " `wave81_draft_roughness_band.csv/.json`,"
        " `plots/wave81_car_kiln_and_draft_roughness_band.png`.",
        "",
        "| Kiln | Sweep | Case | Surplus (Pa) | Steady (kW) | Spec Energy (MJ/kg) |",
        "|---|---|---|---:|---:|---:|",
    ]
    for cr in [r for r in car_rows if r["sweep"] in ("backup_package", "air_ratio")]:
        lines.append(
            f"| `{cr['kiln_id']}` | {cr['sweep']} | `{cr['label']}`"
            f" | {cr['surplus_Pa']:+.2f} | {cr['steady_loss_kW']} | {cr['specific_MJ_kg_ware']} |"
        )
    _append_summary("<!-- START:WAVE81 -->", "\n".join(lines))
    print(f"Wave 81 complete: {len(car_rows)} car + {len(band_rows)} draft_band -> {OUT_DIR}")
    return 0


def _eval_packing_kiln(
    kid: str,
    family: str,
    fire_fn: Callable[..., Any],
    ware_mult: float,
) -> dict[str, Any]:
    path = RESOLVED_DIR / f"{kid}.yaml"
    k0: Any = build.load(path)
    base_ware_lb = float(si(k0.load.ware.quantity("[mass]"), "lb"))
    shelves_kg = float(si(k0.load.shelves.quantity("[mass]"), "kg"))
    k: Any = build.varied(path, {"load.ware": f"{base_ware_lb * ware_mult:.1f} lb"})
    ware_kg = float(si(k.load.ware.quantity("[mass]"), "kg"))
    f = fire_fn(k, loaded=True, limit_hours=36.0)
    elapsed_s = float(f.points[-1].time)
    gross_mj = float(f.power) * elapsed_s / 1e6
    return {
        "study": "packing_sweep",
        "kiln_id": kid,
        "family": family,
        "ware_mult": ware_mult,
        "ware_kg": round(ware_kg, 2),
        "shelves_kg": round(shelves_kg, 2),
        "most_over_least": None,
        "env_vol_m3": None,
        "chamber_vol_m3": None,
        "vol_fill_pct": None,
        "least_kg": None,
        "nominal_kg": None,
        "most_kg": None,
        "reached": bool(f.reached),
        "time_h": round(elapsed_s / 3600.0, 2),
        "gross_MJ": round(gross_mj, 1),
        "specific_MJ_kg_ware": round(gross_mj / max(ware_kg, 1e-6), 2),
        "final_ramp_C_h": round(float(f.final_rate), 1),
    }


def _stack_draft_balance(
    stk: chimney.Stack,
    rise: chimney.Rise,
    prod: gas_mod.Products,
    flow: float,
    t_amb: float,
) -> tuple[float, float, float]:
    dpath = draft_mod.Path(stk.elements(0.0), t_room=t_amb)
    m_air = flow * prod.air / prod.mass
    bal = draft_mod.balance(dpath, m_air, rise.temps(stk), prod, lambda _a: flow)
    lift = sum(float(b) for _, b, _ in bal.terms)
    fric = sum(float(loss) for _, _, loss in bal.terms)
    return lift, fric, lift - fric


def _plot_wave82(
    pk_rows: list[dict[str, Any]],
    ch_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(19.2, 6.0), constrained_layout=True)

    # 82A-Left: Economy of Kiln Packing Across 6 Families
    ps_rows = [r for r in pk_rows if r["study"] == "packing_sweep"]
    ab_rows = [r for r in pk_rows if r["study"] == "archive_band"]
    ax1.axvline(1.0, color="#475569", ls="--", lw=1.2, label="1.0x Printed/Nominal Load")
    fam_styles = (
        ("skutt-km-1227-3", "Skutt KM-1227 (Round Elec)", "#0284c7", "o"),
        ("example-electric-front-loader", "Front-Loader (Box Elec)", "#0891b2", "s"),
        ("kahler-salt", "Kahler Salt (Box Gas)", "#ea580c", "^"),
        ("olsen-50-car", "Olsen 50 Car (Updraft Car)", "#7c3aed", "D"),
        ("example-catenary-gas-kiln", "Catenary Gas", "#db2777", "v"),
        ("olsen-crossdraft-36", "Olsen 36 Crossdraft", "#dc2626", "P"),
    )
    ymax1 = 15.0
    for kid, lbl, col, mk in fam_styles:
        sub = sorted(
            [r for r in ps_rows if r["kiln_id"] == kid],
            key=lambda x: float(x["ware_mult"]),
        )
        xs = [float(r["ware_mult"]) for r in sub]
        ys = [float(r["specific_MJ_kg_ware"]) for r in sub]
        ymax1 = max(ymax1, max(ys, default=15.0))
        ax1.plot(xs, ys, color=col, marker=mk, lw=1.9, label=lbl)
    ax1.set_ylim(0.0, ymax1 * 1.16)
    ax1.set_xlim(0.18, 2.08)
    ax1.set_xlabel("Ware Load Multiplier vs Printed Baseline (x)")
    ax1.set_ylabel("Specific Cone 10 Energy (MJ / kg ware)")
    ax1.set_title(
        "82A: Economy of Kiln Packing Across 6 Kiln Families\n"
        "(Fixed Shelves/Shell Cap Overhead -> Half-Empty Firing Tax)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=6.8, loc="upper right", framealpha=0.92)
    if ab_rows:
        med_mol = float(np.median([float(r["most_over_least"]) for r in ab_rows]))
        med_fill = float(np.median([float(r["vol_fill_pct"]) for r in ab_rows]))
        ax1.text(
            0.97,
            0.44,
            f"Archive Setting Bands (N={len(ab_rows)}):\n"
            f"Median Most/Least: {med_mol:.2f}x\n"
            f"Median Vol Fill: {med_fill:.1f}%",
            transform=ax1.transAxes,
            ha="right",
            va="center",
            fontsize=7.0,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )

    # 82B-Mid: Shared-Wall Chimney Integration (Settled vs 15-min Cold-Start Lift)
    sh_rows = [r for r in ch_rows if r["study"] == "shared_wall"]
    wall_combos = (
        ("firebrick-medium-duty-smithfield", 4.5, "4.5in\nDense"),
        ("firebrick-medium-duty-smithfield", 9.0, "9.0in\nDense"),
        ("ifb-k23", 4.5, "4.5in\nIFB-K23"),
        ("ifb-k23", 9.0, "9.0in\nIFB-K23"),
    )
    x2 = np.arange(len(wall_combos))
    bw = 0.20
    bar_defs = (
        (0.0, "settled_lift_Pa", "0% Unshared (Settled)", "#0284c7"),
        (1.0, "settled_lift_Pa", "100% Shared (Settled)", "#16a34a"),
        (0.0, "warm15_lift_Pa", "0% Unshared (15m Cold)", "#ea580c"),
        (1.0, "warm15_lift_Pa", "100% Shared (15m Cold)", "#7c3aed"),
    )
    ymax2 = 30.0
    for idx_b, (sh_f, key_f, b_lbl, col) in enumerate(bar_defs):
        vals2: list[float] = []
        for mat_id, w_in, _ in wall_combos:
            m = next(
                (
                    r
                    for r in sh_rows
                    if r["material"] == mat_id
                    and abs(float(r["wall_in"]) - w_in) < 0.1
                    and abs(float(r["shared_frac"]) - sh_f) < 0.05
                ),
                None,
            )
            vals2.append(float(m[key_f]) if m else 0.0)
        ymax2 = max(ymax2, max(vals2, default=30.0))
        off = (idx_b - 1.5) * bw
        bars = ax2.bar(x2 + off, vals2, width=bw, color=col, alpha=0.88, label=b_lbl)
        for br in bars:
            ax2.text(
                br.get_x() + br.get_width() / 2.0,
                br.get_height() + 0.35,
                f"{br.get_height():.1f}",
                ha="center",
                va="bottom",
                fontsize=6.2,
                color="#0f172a",
            )
    ax2.set_ylim(0.0, ymax2 * 1.28)
    ax2.set_xticks(x2)
    ax2.set_xticklabels([d for _, _, d in wall_combos], fontsize=7.8)
    ax2.set_ylabel("4.0 m Chimney Buoyancy Lift (Pa)")
    ax2.set_title(
        "82B-Left: Shared-Wall Chimney Heat Retention\n"
        "(9x9 in Stack, Settled vs 15-min Cold Startup)"
    )
    ax2.grid(axis="y", alpha=0.28)
    ax2.legend(fontsize=6.6, loc="upper left", ncol=2, framealpha=0.92)

    # 82B-Right: Constant-Area Flue Aspect Ratio (1:1 -> 6:1) vs Net Draft & Exit Gas Temp
    ar_rows = [r for r in ch_rows if r["study"] == "aspect_ratio"]
    ax3_r = ax3.twinx()
    nd_all: list[float] = []
    tc_all: list[float] = []
    for mat_id, lbl, col_n, col_t, mk in (
        ("firebrick-medium-duty-smithfield", "Dense Brick", "#dc2626", "#f97316", "o"),
        ("ifb-k23", "IFB K-23", "#0284c7", "#0d9488", "s"),
    ):
        sub = sorted(
            [r for r in ar_rows if r["material"] == mat_id],
            key=lambda x: float(x["aspect_ratio"]),
        )
        xs = [float(r["aspect_ratio"]) for r in sub]
        nds = [float(r["net_draft_Pa"]) for r in sub]
        tcs = [float(r["settled_top_C"]) for r in sub]
        nd_all.extend(nds)
        tc_all.extend(tcs)
        ax3.plot(xs, nds, color=col_n, marker=mk, lw=2.0, label=f"{lbl} Net Draft (Pa)")
        ax3_r.plot(xs, tcs, color=col_t, marker=mk, ls="--", lw=1.7, label=f"{lbl} Top Gas (C)")
    ax3.set_ylim(min(nd_all, default=20.0) * 0.88, max(nd_all, default=30.0) * 1.18)
    ax3_r.set_ylim(min(tc_all, default=800.0) - 55.0, max(tc_all, default=1200.0) + 75.0)
    ax3.set_xlabel("Flue Cross-Section Aspect Ratio W/D at Fixed 81 in2 Area")
    ax3.set_ylabel("Net Chimney Draft = Lift - Friction (Pa)", color="#1d4ed8")
    ax3_r.set_ylabel("Settled Exit Gas Temp at Top (C)", color="#0d9488")
    ax3.set_title(
        "82B-Right: Constant-Area Flue Aspect Ratio Penalty\n"
        "(Hydraulic D_h Drops 229 -> 160 mm from 1:1 to 6:1)"
    )
    ax3.grid(alpha=0.28)
    h3a, l3a = ax3.get_legend_handles_labels()
    h3b, l3b = ax3_r.get_legend_handles_labels()
    ax3.legend(h3a + h3b, l3a + l3b, fontsize=6.9, loc="upper right", framealpha=0.92)
    ar1_k = next(
        (
            r
            for r in ar_rows
            if r["material"] == "ifb-k23" and abs(float(r["aspect_ratio"]) - 1.0) < 0.05
        ),
        None,
    )
    ar6_k = next(
        (
            r
            for r in ar_rows
            if r["material"] == "ifb-k23" and abs(float(r["aspect_ratio"]) - 6.0) < 0.05
        ),
        None,
    )
    if ar1_k and ar6_k:
        ax3.text(
            0.03,
            0.05,
            f"IFB K-23 (1:1 -> 6:1):\n"
            f"D_h: {ar1_k['hydraulic_d_mm']:.0f} -> {ar6_k['hydraulic_d_mm']:.0f} mm\n"
            f"Fric: {ar1_k['fric_loss_Pa']:.2f} -> {ar6_k['fric_loss_Pa']:.2f} Pa",
            transform=ax3.transAxes,
            ha="left",
            va="bottom",
            fontsize=7.0,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )

    fig.savefig(PLOTS_DIR / "wave82_packing_economy_and_chimney_physics.png", dpi=180)
    plt.close(fig)


def run_wave82() -> int:
    """Audit kiln-packing economy across 6 families & chimney shared-wall/aspect physics."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    pk_rows: list[dict[str, Any]] = []
    paths = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
    print(f"Wave 82A: auditing archive setting bands across {len(paths)} specs...", flush=True)
    for p in paths:
        sp = resolve_spec(load_spec(p)).spec
        try:
            ld_lo = v2_setting.load_from_spec(sp, end="least")
            ld_nom = v2_setting.load_from_spec(sp, end="nominal")
            ld_hi = v2_setting.load_from_spec(sp, end="most")
            geom = geometry_summary_from_spec(sp)
        except NotModelledError, ValueError:
            continue
        env_v = (
            (ld_nom.hi[0] - ld_nom.lo[0])
            * (ld_nom.hi[1] - ld_nom.lo[1])
            * (ld_nom.hi[2] - ld_nom.lo[2])
        )
        pk_rows.append(
            {
                "study": "archive_band",
                "kiln_id": p.stem,
                "family": str(sp.mode or "archive"),
                "ware_mult": 1.0,
                "ware_kg": None,
                "shelves_kg": None,
                "most_over_least": round(ld_hi.mass / max(ld_lo.mass, 1e-6), 3),
                "env_vol_m3": round(env_v, 3),
                "chamber_vol_m3": round(geom.volume, 3),
                "vol_fill_pct": round(100.0 * env_v / max(geom.volume, 1e-6), 1),
                "least_kg": round(ld_lo.mass, 1),
                "nominal_kg": round(ld_nom.mass, 1),
                "most_kg": round(ld_hi.mass, 1),
                "reached": None,
                "time_h": None,
                "gross_MJ": None,
                "specific_MJ_kg_ware": None,
                "final_ramp_C_h": None,
            }
        )

    print(
        "Wave 82A: running packing-density multiplier sweeps across 6 kiln families...", flush=True
    )
    families: tuple[tuple[str, str, Callable[..., Any]], ...] = (
        ("skutt-km-1227-3", "round-electric", round_heat.fire_at_full_power),
        ("example-electric-front-loader", "box-electric", box_electric_heat.fire),
        ("kahler-salt", "box-gas", box_gas_heat.fire),
        ("olsen-50-car", "updraft-car", updraft_heat.fire),
        ("example-catenary-gas-kiln", "catenary", catenary_heat.fire),
        ("olsen-crossdraft-36", "crossdraft", crossdraft_heat.fire),
    )
    for kid, fam, ffn in families:
        for mult in (0.25, 0.50, 1.00, 1.50, 2.00):
            pk_rows.append(_eval_packing_kiln(kid, fam, ffn, mult))

    print("Wave 82B: solving shared-wall & aspect-ratio chimney physics...", flush=True)
    t_amb = 294.15
    t_in = 1558.15
    flow = 0.08
    prod = gas_mod.products(gas_mod.natural_gas(), 1.10, t_amb)
    ch_rows: list[dict[str, Any]] = []
    side_9 = 9.0 * IN_TO_M
    for mat_id in ("firebrick-medium-duty-smithfield", "ifb-k23"):
        mat_obj = library.material(mat_id)
        for wall_in in (4.5, 9.0):
            thk_m = wall_in * IN_TO_M
            for sh_f in (0.0, 0.5, 1.0):
                stk = chimney.Stack(
                    4.0,
                    side_9,
                    side_9,
                    mat_obj,
                    thk_m,
                    0.93,
                    shared=side_9 if sh_f > 0.0 else 0.0,
                    shared_to=4.0 * sh_f,
                    pieces=4,
                )
                r_set = chimney.Settled(stk, t_amb).rise(prod, flow, t_in)
                s_lift, s_fric, s_net = _stack_draft_balance(stk, r_set, prod, flow, t_amb)
                warm = chimney.Warming(stk, t_amb)
                w15_mean = 0.0
                w15_lift = 0.0
                w60_lift = 0.0
                for step_m in range(1, 61):
                    warm.prepare(60.0)
                    rw = warm.rise(prod, flow, t_in)
                    warm.commit(rw)
                    if step_m == 15:
                        w15_mean = rw.mean - 273.15
                        w15_lift, _, _ = _stack_draft_balance(stk, rw, prod, flow, t_amb)
                    elif step_m == 60:
                        w60_lift, _, _ = _stack_draft_balance(stk, rw, prod, flow, t_amb)
                ch_rows.append(
                    {
                        "study": "shared_wall",
                        "material": mat_id,
                        "wall_in": wall_in,
                        "shared_frac": sh_f,
                        "aspect_ratio": 1.0,
                        "hydraulic_d_mm": round(stk.hydraulic * 1000.0, 1),
                        "settled_mean_C": round(r_set.mean - 273.15, 1),
                        "settled_top_C": round(r_set.leaving - 273.15, 1),
                        "settled_given_kW": round(r_set.given / 1000.0, 2),
                        "settled_lift_Pa": round(s_lift, 2),
                        "fric_loss_Pa": round(s_fric, 2),
                        "net_draft_Pa": round(s_net, 2),
                        "warm15_mean_C": round(w15_mean, 1),
                        "warm15_lift_Pa": round(w15_lift, 2),
                        "warm60_lift_Pa": round(w60_lift, 2),
                        "warm15_pct_settled": round(100.0 * w15_lift / max(s_lift, 1e-6), 1),
                    }
                )
        area_sq = side_9 * side_9
        for ar in (1.0, 1.5, 2.0, 3.0, 4.0, 6.0):
            w_m = math.sqrt(area_sq * ar)
            d_m = math.sqrt(area_sq / ar)
            stk = chimney.Stack(4.0, w_m, d_m, mat_obj, 4.5 * IN_TO_M, 0.93, pieces=4)
            r_set = chimney.Settled(stk, t_amb).rise(prod, flow, t_in)
            s_lift, s_fric, s_net = _stack_draft_balance(stk, r_set, prod, flow, t_amb)
            warm = chimney.Warming(stk, t_amb)
            w15_mean = 0.0
            w15_lift = 0.0
            for step_m in range(1, 16):
                warm.prepare(60.0)
                rw = warm.rise(prod, flow, t_in)
                warm.commit(rw)
                if step_m == 15:
                    w15_mean = rw.mean - 273.15
                    w15_lift, _, _ = _stack_draft_balance(stk, rw, prod, flow, t_amb)
            ch_rows.append(
                {
                    "study": "aspect_ratio",
                    "material": mat_id,
                    "wall_in": 4.5,
                    "shared_frac": 0.0,
                    "aspect_ratio": ar,
                    "hydraulic_d_mm": round(stk.hydraulic * 1000.0, 1),
                    "settled_mean_C": round(r_set.mean - 273.15, 1),
                    "settled_top_C": round(r_set.leaving - 273.15, 1),
                    "settled_given_kW": round(r_set.given / 1000.0, 2),
                    "settled_lift_Pa": round(s_lift, 2),
                    "fric_loss_Pa": round(s_fric, 2),
                    "net_draft_Pa": round(s_net, 2),
                    "warm15_mean_C": round(w15_mean, 1),
                    "warm15_lift_Pa": round(w15_lift, 2),
                    "warm60_lift_Pa": None,
                    "warm15_pct_settled": round(100.0 * w15_lift / max(s_lift, 1e-6), 1),
                }
            )

    _write_table(pk_rows, "wave82_packing_economy_and_setting_bands")
    _write_table(ch_rows, "wave82_chimney_shared_wall_and_aspect")
    _plot_wave82(pk_rows, ch_rows)
    _write_design_rules()

    ps_only = [r for r in pk_rows if r["study"] == "packing_sweep"]
    ab_only = [r for r in pk_rows if r["study"] == "archive_band"]
    lines = [
        "## Wave 82 — Packing Economy Across 6 Kiln Families & Chimney Shared-Wall/Aspect Physics",
        "",
        f"- **Evaluated:** `{len(ab_only)}` archive `v2.setting` bands + `{len(ps_only)}` transient"
        f" ware-packing firings (`0.25x..2.00x`) + `{len(ch_rows)}` `chimney` shared-wall &"
        f" aspect-ratio solves.",
        "- **Outputs:** `wave82_packing_economy_and_setting_bands.csv/.json`,"
        " `wave82_chimney_shared_wall_and_aspect.csv/.json`,"
        " `plots/wave82_packing_economy_and_chimney_physics.png`.",
        "",
        "| Kiln | Mult | Ware (kg) | Climb (h) | Gross (MJ) | Spec (MJ/kg) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for pr in [r for r in ps_only if float(r["ware_mult"]) in (0.25, 1.0, 2.0)]:
        lines.append(
            f"| `{pr['kiln_id']}` | {pr['ware_mult']}x | {pr['ware_kg']} | {pr['time_h']}"
            f" | {pr['gross_MJ']} | {pr['specific_MJ_kg_ware']} |"
        )
    _append_summary("<!-- START:WAVE82 -->", "\n".join(lines))
    print(f"Wave 82 complete: {len(pk_rows)} packing + {len(ch_rows)} chimney -> {OUT_DIR}")
    return 0


def _wave83_hardware_worker(path_str: str) -> dict[str, Any]:
    p = Path(path_str)
    sp = resolve_spec(load_spec(p)).spec
    hw = v2_hardware.hardware_from_spec(sp, ambient_temp_f=40.0)
    st = hw.steel
    el = hw.electric
    gs = hw.gas
    return {
        "kiln_id": p.stem,
        "firing_kind": hw.firing_kind,
        "restraint_kind": st.restraint_kind if st else "none",
        "thrust_kN_m": round(st.thrust_n_per_m / 1000.0, 2) if st else None,
        "buckstay_section": st.buckstay_section if st else None,
        "buckstay_count": st.buckstay_count if st else 0,
        "tie_rod_nominal": st.tie_rod_nominal if st else None,
        "tie_rod_tension_kN": round(st.tie_rod_tension_n / 1000.0, 2) if st else None,
        "band_section": st.bands.section if (st and st.bands) else None,
        "electric_kW": round(el.power_w / 1000.0, 2) if el else None,
        "breaker_a": el.breaker_amps if el else None,
        "conductor_awg": el.supply_awg if el else None,
        "gas_fuel": gs.fuel_kind if gs else None,
        "gas_kbtu_hr": round(gs.total_btu_hr / 1000.0, 1) if gs else None,
        "cylinders_100lb": gs.cylinders_100lb if gs else None,
        "tank_gal": gs.recommended_tank_gallons if gs else None,
    }


def _thrust_from_statics(st: Any, state: str) -> float | None:
    for key, val in st.numbers.items():
        low = str(key).lower()
        if (
            f", {state}" in low
            and ("least" in low or "springing push" in low)
            and math.isfinite(val)
        ):
            return float(val) / 1000.0
    for key, val in st.numbers.items():
        low = str(key).lower()
        if f", {state}" in low and "most" not in low and math.isfinite(val):
            return float(val) / 1000.0
    return None


def _plot_wave83(
    hw_rows: list[dict[str, Any]],
    cp_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(19.2, 6.0), constrained_layout=True)

    # 83A-Left: Structural Restraint Section Census Across All 85 Archive Kilns
    sec_counts: dict[str, tuple[int, str]] = {}
    for r in hw_rows:
        if r["band_section"]:
            key = f"Band: {r['band_section']}"
            cat = "band"
        elif r["buckstay_section"]:
            key = f"Buckstay: {r['buckstay_section']}"
            cat = "buckstay"
        elif r["restraint_kind"] and r["restraint_kind"] != "none":
            key = str(r["restraint_kind"]).replace("-", " ").title()
            cat = "passive"
        else:
            key = "None / Unmodelled"
            cat = "none"
        prev_n, _ = sec_counts.get(key, (0, cat))
        sec_counts[key] = (prev_n + 1, cat)
    ordered_sec = sorted(sec_counts.items(), key=lambda kv: kv[1][0])
    y1 = np.arange(len(ordered_sec))
    cnts1 = [kv[1][0] for kv in ordered_sec]
    cat_cols = {
        "buckstay": "#0284c7",
        "band": "#7c3aed",
        "passive": "#16a34a",
        "none": "#94a3b8",
    }
    cols1 = [cat_cols[kv[1][1]] for kv in ordered_sec]
    ax1.barh(y1, cnts1, height=0.64, color=cols1, alpha=0.88)
    xmax1 = max(cnts1, default=10) * 1.25
    ax1.set_xlim(0.0, xmax1)
    for yi, cv in zip(y1, cnts1, strict=True):
        ax1.text(cv + 0.015 * xmax1, yi, str(cv), va="center", ha="left", fontsize=7.5)
    ax1.set_yticks(y1)
    ax1.set_yticklabels([kv[0] for kv in ordered_sec], fontsize=7.2)
    ax1.set_xlabel("Archive Kiln Count")
    ax1.set_title(
        f"83A-Left: Structural Restraint Census (N={len(hw_rows)})\n"
        "(AISC Buckstays, Steel Bands & Earth/Masonry Buttresses)"
    )
    ax1.grid(axis="x", alpha=0.28)
    thrs = [float(r["thrust_kN_m"]) for r in hw_rows if r["thrust_kN_m"] is not None]
    if thrs:
        ax1.text(
            0.97,
            0.05,
            f"Restrained Thrusts (N={len(thrs)}):\n"
            f"Median: {float(np.median(thrs)):.2f} kN/m\n"
            f"Max: {max(thrs):.2f} kN/m",
            transform=ax1.transAxes,
            ha="right",
            va="bottom",
            fontsize=7.0,
            bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
        )

    # 83A-Mid: Archive Cold-Weather Propane (40 F) Cylinders vs Burner Input + NEC Breakers
    lp_rows = sorted(
        [r for r in hw_rows if r["cylinders_100lb"] is not None and r["gas_kbtu_hr"] is not None],
        key=lambda x: float(x["gas_kbtu_hr"]),
    )
    if lp_rows:
        tank_cols = {120: "#16a34a", 250: "#0284c7", 500: "#ea580c", 1000: "#dc2626"}
        for tk in (120, 250, 500, 1000):
            sub = [r for r in lp_rows if int(r["tank_gal"]) == tk]
            if not sub:
                continue
            ax2.scatter(
                [float(r["gas_kbtu_hr"]) for r in sub],
                [int(r["cylinders_100lb"]) for r in sub],
                color=tank_cols.get(tk, "#475569"),
                s=52,
                alpha=0.86,
                edgecolor="white",
                lw=0.6,
                label=f"{tk} gal ASME Tank ({len(sub)})",
            )
        gt1000 = [r for r in lp_rows if int(r["tank_gal"]) not in tank_cols]
        if gt1000:
            ax2.scatter(
                [float(r["gas_kbtu_hr"]) for r in gt1000],
                [int(r["cylinders_100lb"]) for r in gt1000],
                color="#7c3aed",
                s=52,
                marker="D",
                label=f"Other ASME ({len(gt1000)})",
            )
    ax2.set_xlabel("Rated Peak Burner Heat Input (kBTU / hr)")
    ax2.set_ylabel("Parallel 100-lb Propane Cylinders Needed @ 40 F")
    ax2.set_title(
        "83A-Right: Archive Cold-Weather LP & NEC Census\n"
        "(40 F Vaporization Limits Across Archive Gas Kilns)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.0, loc="lower right", framealpha=0.92)
    el_rows = [r for r in hw_rows if r["breaker_a"] is not None]
    ng_rows = [r for r in hw_rows if r["gas_fuel"] == "natural_gas"]
    med_c = int(np.median([int(r["cylinders_100lb"]) for r in lp_rows])) if lp_rows else 0
    med_b = int(np.median([int(r["breaker_a"]) for r in el_rows])) if el_rows else 0
    ax2.text(
        0.03,
        0.96,
        f"Archive Utility Fleet:\n"
        f"Propane kilns: {len(lp_rows)} (med {med_c} cyl)\n"
        f"NG line kilns: {len(ng_rows)}\n"
        f"Electric kilns: {len(el_rows)} (med {med_b}A NEC)",
        transform=ax2.transAxes,
        ha="left",
        va="top",
        fontsize=7.0,
        bbox={"boxstyle": "round,pad=0.30", "fc": "#f8fafc", "ec": "#cbd5e1"},
    )

    # 83B-Right: Coupled Heat-to-Statics Through-Thickness Roof Profiles
    ok_cp = sorted(
        [r for r in cp_rows if r["roof_t_mean_C"] is not None],
        key=lambda x: float(x["roof_t_mean_C"]),
    )
    if ok_cp:
        y3 = np.arange(len(ok_cp))
        th_v = [float(r["roof_t_hot_C"]) for r in ok_cp]
        tm_v = [float(r["roof_t_mean_C"]) for r in ok_cp]
        tc_v = [float(r["roof_t_cold_C"]) for r in ok_cp]
        for yi, tc, th in zip(y3, tc_v, th_v, strict=True):
            ax3.plot([tc, th], [yi, yi], color="#64748b", lw=2.4, zorder=2)
        ax3.scatter(tc_v, y3, color="#0284c7", s=46, marker="s", zorder=3, label="Outer Cold Face")
        ax3.scatter(tm_v, y3, color="#f59e0b", s=56, marker="D", zorder=4, label="Thickness Mean")
        ax3.scatter(th_v, y3, color="#dc2626", s=46, marker="o", zorder=3, label="Inner Hot Face")
        xmax3 = max(th_v, default=1300.0) * 1.25
        ax3.set_xlim(0.0, xmax3)
        ax3.set_ylim(-0.7, len(ok_cp) + 1.5)
        for yi, r in zip(y3, ok_cp, strict=True):
            u_ok = "OK" if r["hot_stands_unif"] else "FAIL"
            p_ok = "OK" if r["hot_stands_prof"] else "FAIL"
            ax3.text(
                float(r["roof_t_hot_C"]) + 0.015 * xmax3,
                yi,
                f"U:{u_ok} / P:{p_ok}",
                va="center",
                ha="left",
                fontsize=6.9,
                color="#0f172a",
            )
        ax3.set_yticks(y3)
        ax3.set_yticklabels([str(r["kiln_id"])[:22] for r in ok_cp], fontsize=7.2)
        ax3.legend(fontsize=7.0, loc="upper left", ncol=3, framealpha=0.92)
    ax3.set_xlabel("Through-Thickness Roof Temperature at Cone 10 (C)")
    ax3.set_title(
        "83B: Coupled Heat-to-Statics Thermal Gradients\n"
        "(100 C/h IDA+Embree hot_profiles vs Uniform-Hot Statics)"
    )
    ax3.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave83_hardware_census_and_coupled_hot_statics.png", dpi=180)
    plt.close(fig)


def run_wave83() -> int:
    """Audit full-archive hardware/utility census & coupled heat-to-statics roof gradients."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    paths = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
    print(f"Wave 83A: sizing hardware & utility supplies across {len(paths)} specs...", flush=True)
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    hw_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(_wave83_hardware_worker, [str(p) for p in paths]):
            hw_rows.append(res)

    curated = (
        "olsen-kit-16",
        "olsen-kit-24",
        "olsen-kit-50",
        "olsen-crossdraft-36",
        "kahler-salt",
        "example-catenary-gas-kiln",
        "bowen-mountain",
        "chappell-domura",
        "pnw-hybrid-crossdraft",
        "meaders-cheever",
        "groundhog-basic",
        "example-dome-castable-kiln",
    )
    print(
        f"Wave 83B: running coupled heat-to-statics hot_profiles across {len(curated)} kilns...",
        flush=True,
    )
    cp_rows: list[dict[str, Any]] = []
    for kid in curated:
        sp = resolve_spec(load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml")).spec
        st_unif = statics_from_spec(sp)
        cold_ok = st_unif.stands.get("cold")
        hot_unif_ok = st_unif.stands.get("hot")
        c_thr = _thrust_from_statics(st_unif, "cold")
        hu_thr = _thrust_from_statics(st_unif, "hot")

        t_hot_c: float | None = None
        t_mean_c: float | None = None
        t_cold_c: float | None = None
        hot_prof_ok: bool | None = None
        hp_thr: float | None = None
        growth_mm: float | None = None
        status = "ok"
        try:
            ld = v2_setting.load_from_spec(sp, end="nominal")
            hload = V2HeatLoad(ld.mass, ld.lo, ld.hi, ld.emissivity, ld.reference, ld.gap)
            sm = heat_model_from_spec(sp, hload, n_rays=1000, seed=20261110)
            dur_s = (1558.15 - sm.t_room) / (100.0 / 3600.0)
            sched = v2_firing.Schedule("setting", ((0.0, sm.t_room), (dur_s, 1558.15)), setting=0)
            fr = v2_firing.fire(sm, sched, t_end=dur_s, sample=600.0)
            profs = hot_profiles(sm, fr, at="end")
            st_prof = statics_from_spec(sp, profiles=profs)
            hot_prof_ok = st_prof.stands.get("hot")
            hp_thr = _thrust_from_statics(st_prof, "hot")
            g_val = st_prof.numbers.get("ring thermal growth, hot")
            growth_mm = round(float(g_val) * 1000.0, 2) if g_val is not None else None
            r_prof = profs.get("roof") or next(
                (
                    v
                    for k, v in profs.items()
                    if any(t in k.lower() for t in ("roof", "arch", "vault"))
                ),
                None,
            )
            if r_prof is not None:
                t_hot_c = round(r_prof.t_hot_k - 273.15, 1)
                t_mean_c = round(r_prof.t_mean_k - 273.15, 1)
                t_cold_c = round(r_prof.t_cold_k - 273.15, 1)
        except (NotModelledError, v2_firing.FiringError, ValueError) as exc:
            status = str(exc)[:80]

        cp_rows.append(
            {
                "kiln_id": kid,
                "statics_kind": st_unif.kind,
                "status": status,
                "roof_t_hot_C": t_hot_c,
                "roof_t_mean_C": t_mean_c,
                "roof_t_cold_C": t_cold_c,
                "cold_stands": cold_ok,
                "hot_stands_unif": hot_unif_ok,
                "hot_stands_prof": hot_prof_ok,
                "cold_thrust_kN_m": round(c_thr, 3) if c_thr is not None else None,
                "hot_thrust_unif_kN_m": round(hu_thr, 3) if hu_thr is not None else None,
                "hot_thrust_prof_kN_m": round(hp_thr, 3) if hp_thr is not None else None,
                "ring_growth_mm": growth_mm,
            }
        )

    _write_table(hw_rows, "wave83_archive_hardware_census")
    _write_table(cp_rows, "wave83_coupled_hot_statics_profiles")
    _plot_wave83(hw_rows, cp_rows)
    _write_design_rules()

    lines = [
        "## Wave 83 — Full-Archive Hardware Census & Coupled Heat-to-Statics Profiles",
        "",
        f"- **Evaluated:** `{len(hw_rows)}` archive hardware/utility sizings +"
        f" `{len(cp_rows)}` curated vaulted/domed coupled IDA+Embree -> `hot_profiles` ->"
        " `statics_from_spec` comparisons.",
        "- **Outputs:** `wave83_archive_hardware_census.csv/.json`,"
        " `wave83_coupled_hot_statics_profiles.csv/.json`,"
        " `plots/wave83_hardware_census_and_coupled_hot_statics.png`.",
        "",
        "| Kiln | Kind | Hot (C) | Mean (C) | Cold (C) | Hot Unif | Hot Prof | Growth (mm) |",
        "|---|---|---:|---:|---:|:---:|:---:|---:|",
    ]
    for r in cp_rows:
        lines.append(
            f"| `{r['kiln_id']}` | {r['statics_kind']} | {r['roof_t_hot_C']} | {r['roof_t_mean_C']}"
            f" | {r['roof_t_cold_C']} | {r['hot_stands_unif']} | {r['hot_stands_prof']}"
            f" | {r['ring_growth_mm']} |"
        )
    _append_summary("<!-- START:WAVE83 -->", "\n".join(lines))
    print(
        f"Wave 83 complete: {len(hw_rows)} hardware + {len(cp_rows)} coupled_statics -> {OUT_DIR}"
    )
    return 0
