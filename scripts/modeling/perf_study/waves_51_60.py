# pyright: reportPrivateUsage=false
"""Performance study waves 51 through 60."""

from __future__ import annotations

import json
import math
import os
import re
from collections.abc import Hashable, Mapping
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Literal

import numpy as np
from scipy.optimize import brentq

from kilndesigner import library
from kilndesigner.catenary import CatenaryCurve
from kilndesigner.resolved import build, chimney
from kilndesigner.resolved.synthesize import synthesize_resolved
from kilndesigner.v2 import openings_hybrid as v2_openings_hybrid
from kilndesigner.v2.check_sheets import check_sheets_from_report
from kilndesigner.v2.heat import (
    bands as v2_bands,
)
from kilndesigner.v2.heat import (
    cantera_psr,
    cones_kinetic,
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
    gasrad as gasrad_mod,
)
from kilndesigner.v2.heat import (
    rays as v2_rays,
)
from kilndesigner.v2.heat import (
    series as v2_series,
)
from kilndesigner.v2.heat import (
    setting as v2_setting,
)
from kilndesigner.v2.heat import (
    stacked as v2_stacked,
)
from kilndesigner.v2.heat import (
    target as v2_target,
)
from kilndesigner.v2.heat.from_spec import (
    Load as V2HeatLoad,
)
from kilndesigner.v2.heat.from_spec import (
    draft_path_from_spec,
    geometry_summary_from_spec,
    heat_model_from_spec,
    series_model_from_spec,
)
from kilndesigner.v2.hot import hot_profiles
from kilndesigner.v2.reference_data import reference_kiln_ids
from kilndesigner.v2.report import design_spec, design_spec_with_firing
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    BurnersSpec,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    ElementsSpec,
    FireboxSpec,
    FiringSpec,
    FloorStretchSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    RoofSpec,
    SpringingSpec,
    TargetSpec,
    WallSpec,
    load_spec,
)
from kilndesigner.v2.statics import (
    arch as statics_arch,
)
from kilndesigner.v2.statics import (
    rigid as statics_rigid,
)
from kilndesigner.v2.statics import (
    sources as statics_sources,
)
from kilndesigner.v2.statics.from_spec import statics_from_spec
from kilndesigner.v2.synthesize import KilnDesignBrief

from .common import (
    BTU_HR,
    FT3_M3,
    IN_TO_M,
    OUT_DIR,
    PLOTS_DIR,
    ROOT,
    _append_summary,
    _chamber_ray_zones,
    _exact_band,
    _open_spec,
    _round_opt,
    _solid_lining,
    _write_table,
    evaluate_kiln,
    evaluate_loaded_kiln,
    plt,
)
from .design_rules import _write_design_rules


def _make_hot_bridge_spec(
    cfg_name: str,
    mat_id: str,
    thick_in: float,
    backup_id: str | None = None,
    backup_in: float = 0.0,
    cone: str = "6",
) -> KilnSpec:
    layers: list[LayerSpec] = [
        LayerSpec(
            material=mat_id,
            library=mat_id,
            mix=None,
            thickness=_exact_band(thick_in * IN_TO_M),
            role="hot-face",
            bonded=None,
        )
    ]
    if backup_id is not None and backup_in > 0.0:
        layers.append(
            LayerSpec(
                material=backup_id,
                library=backup_id,
                mix=None,
                thickness=_exact_band(backup_in * IN_TO_M),
                role="backup",
                bonded=None,
            )
        )
    tot_m = (thick_in + backup_in) * IN_TO_M
    wall_lin = LiningSpec(
        "walls",
        ("all",),
        _exact_band(0.0),
        _exact_band(0.6),
        _exact_band(tot_m),
        tuple(layers),
        None,
        None,
    )
    floor_lin = LiningSpec(
        "floor", ("floor",), _exact_band(0.0), None, _exact_band(tot_m), tuple(layers), None, None
    )
    roof_lin = LiningSpec(
        "roof", ("roof",), _exact_band(0.0), None, _exact_band(tot_m), tuple(layers), None, None
    )
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_exact_band(0.65),
        width=_exact_band(0.65),
        diameter=None,
        sides=None,
        x_from=_exact_band(0.0),
        x_centre=_exact_band(0.325),
        y_centre=_exact_band(0.0),
        z_floor=_exact_band(0.0),
        z_top=_exact_band(0.60),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact_band(tot_m),
        floor_below=("legs",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("left", "left", _exact_band(0.60)),),
        rise=_exact_band(0.13),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    el = ElementsSpec(
        "el",
        (("chamber", "left"), ("chamber", "right")),
        None,
        _exact_band(15_000.0),
        _exact_band(240.0),
        None,
        None,
        "kanthal-a1",
    )
    firing_spec = FiringSpec(
        ("none",), None, None, None, (TargetSpec("top", "chamber", cone, None, True),), (), (), ()
    )
    return KilnSpec(
        id=f"hb-{cfg_name}",
        name=f"Hot Bridge {cfg_name}",
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
        walls=(),
        fireboxes=(),
        openings=(),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=(),
        fuels=(),
        burners=(),
        elements=(el,),
        oil_drips=(),
        firing=firing_spec,
        missing=(),
    )


def _plot_wave51(bridge_rows: list[dict[str, Any]], red_tw_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 51A: Uniform hot-face vs coupled gradient ring thermal growth
    sr = sorted(bridge_rows, key=lambda r: float(r["growth_uniform_mm"]))
    ys = np.arange(len(sr))
    hb = 0.36
    g_unif = [float(r["growth_uniform_mm"]) for r in sr]
    g_grad = [float(r["growth_gradient_mm"]) for r in sr]
    ax1.barh(
        ys + hb / 2, g_unif, height=hb, color="#ef4444", alpha=0.85, label="Uniform T_hot growth"
    )
    ax1.barh(
        ys - hb / 2, g_grad, height=hb, color="#2563eb", alpha=0.88, label="Coupled FEM gradient"
    )
    max_g = max(max(g_unif, default=1.0), max(g_grad, default=1.0))
    for y, r in zip(ys, sr, strict=True):
        ax1.text(
            float(r["growth_uniform_mm"]) + 0.02 * max_g,
            y,
            f"-{r['growth_overprediction_pct']:.0f}% (Tm={r['roof_t_mean_C']:.0f}C)",
            va="center",
            fontsize=6.9,
            color="#111827",
        )
    ax1.set_yticks(ys)
    ax1.set_yticklabels([str(r["config"]) for r in sr], fontsize=7.6)
    ax1.set_xlim(0.0, max_g * 1.44)
    ax1.set_xlabel("Vault Arch Ring Thermal Growth (mm)")
    ax1.set_title(
        "51A: Heat-to-Statics Coupled Thermal Bridge\n(Through-Thickness vs Uniform Hot-Face)"
    )
    ax1.grid(axis="x", alpha=0.28)
    ax1.legend(fontsize=7.6, loc="lower right", framealpha=0.92)

    # 51B-left: Deep reduction CO & H2 at 1300 C
    red_rows = [r for r in red_tw_rows if r.get("study") == "51B-deep-reduction"]
    f_cols = {
        "propane": "#0284c7",
        "natural_gas": "#2563eb",
        "wood": "#059669",
        "coal": "#64748b",
        "diesel": "#d97706",
    }
    for fname, col in f_cols.items():
        sub = sorted(
            [r for r in red_rows if r["fuel"] == fname],
            key=lambda r: float(r["lambda"]),
        )
        ls = [float(r["lambda"]) for r in sub]
        ax2.plot(
            ls,
            [float(r["x_co_pct"]) for r in sub],
            marker="o",
            lw=2.0,
            color=col,
            label=f"{fname} CO%",
        )
        ax2.plot(ls, [float(r["x_h2_pct"]) for r in sub], ls="--", lw=1.6, color=col, alpha=0.75)
    max_pct = max((float(r["x_co_pct"]) for r in red_rows), default=15.0)
    ax2.set_ylim(0.0, max_pct * 1.18)
    ax2.set_xlabel("Air-Fuel Equivalence Ratio lambda (0.60..1.00)")
    ax2.set_ylabel("Flue Gas Mole Fraction (%) | Solid=CO, Dashed=H2")
    ax2.set_title(
        "51B-Left: Deep Reduction WGS Equilibrium\n(1300 C Gasifier / Anagama Rich Firing)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="upper right", framealpha=0.92)

    # 51B-right: Two-way buoyancy flow at 1300 C
    tw_rows = sorted(
        [
            r
            for r in red_tw_rows
            if r.get("study") == "51B-two-way-flow" and int(r["t_gas_C"]) == 1300
        ],
        key=lambda r: float(r["z_neutral_m"]),
    )
    ax3.axvspan(0.10, 0.30, color="#fee2e2", alpha=0.55, label="Pure outflow (z_n <= sill)")
    ax3.axvspan(0.30, 1.30, color="#fef3c7", alpha=0.55, label="Two-way door (sill..lintel)")
    ax3.axvspan(1.30, 1.50, color="#dbeafe", alpha=0.55, label="Pure inflow (z_n >= lintel)")
    zn = [float(r["z_neutral_m"]) for r in tw_rows]
    ax3.plot(
        zn,
        [float(r["inflow_kg_s"]) for r in tw_rows],
        marker="o",
        lw=2.0,
        color="#2563eb",
        label="Cold inflow (kg/s)",
    )
    ax3.plot(
        zn,
        [float(r["outflow_kg_s"]) for r in tw_rows],
        marker="s",
        lw=2.0,
        color="#dc2626",
        label="Hot outflow (kg/s)",
    )
    ax3.plot(
        zn,
        [float(r["net_inflow_kg_s"]) for r in tw_rows],
        ls="--",
        lw=1.7,
        color="#111827",
        label="Net mass in (kg/s)",
    )
    ax3.axhline(0.0, color="#475569", lw=0.9)
    ax3.set_xlim(0.10, 1.50)
    ax3.set_xlabel("Door Neutral-Plane Elevation z_neutral (m)")
    ax3.set_ylabel("Opening Buoyancy Mass Flow (kg/s)")
    ax3.set_title(
        "51B-Right: Two-Way Spy/Door Buoyancy Draft\n(0.5 x 1.0 m Opening, Sill 0.3..1.3 m, 1300 C)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=6.9, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave51_hot_bridge_reduction_twoway.png", dpi=160)
    plt.close(fig)


def run_wave51() -> int:
    bridge_rows: list[dict[str, Any]] = []
    cfgs: tuple[tuple[str, str, float, str | None, float], ...] = (
        ("4.5in-ifb-k23", "ifb-k23", 4.5, None, 0.0),
        ("4.5in-ifb-k26", "ifb-k26", 4.5, None, 0.0),
        ("9.0in-ifb-k26", "ifb-k26", 9.0, None, 0.0),
        ("4.5in-dense-smithfield", "firebrick-medium-duty-smithfield", 4.5, None, 0.0),
        ("9.0in-dense-jet-dp", "firebrick-high-duty-jet-dp", 9.0, None, 0.0),
        ("4.5in-dense+4.5in-ifb23", "firebrick-medium-duty-smithfield", 4.5, "ifb-k23", 4.5),
    )
    h_load = V2HeatLoad(8.0, (-0.15, -0.15, 0.05), (0.15, 0.15, 0.35), 0.9, "wave51 study load")
    for cfg_name, mat_id, thk_in, bk_id, bk_in in cfgs:
        spec = _make_hot_bridge_spec(cfg_name, mat_id, thk_in, bk_id, bk_in, cone="6")
        model = heat_model_from_spec(spec, h_load, n_rays=1_500, seed=42)
        firing = v2_firing.fire(model, v2_firing.MaxFire(), 43_200.0, (), sample=600.0)
        profs = hot_profiles(model, firing, at="peak")
        res_u = statics_from_spec(spec)
        res_g = statics_from_spec(spec, profiles=profs)
        rf_p = profs["roof"]
        g_u = 1000.0 * float(res_u.numbers.get("ring thermal growth, hot", 0.0))
        g_g = 1000.0 * float(res_g.numbers.get("ring thermal growth, hot", 0.0))
        over_pct = 100.0 * (1.0 - g_g / g_u) if g_u > 1e-9 else 0.0
        lim_pa, _lim_step = statics_sources.profile_crushing_limit(mat_id, list(rf_p.node_temps_k))
        bridge_rows.append(
            {
                "config": cfg_name,
                "hot_face_mat": mat_id,
                "roof_t_hot_C": round(rf_p.t_hot_k - 273.15, 1),
                "roof_t_mean_C": round(rf_p.t_mean_k - 273.15, 1),
                "roof_t_cold_C": round(rf_p.t_cold_k - 273.15, 1),
                "growth_uniform_mm": round(g_u, 3),
                "growth_gradient_mm": round(g_g, 3),
                "growth_overprediction_pct": round(over_pct, 1),
                "all_stand_uniform": res_u.all_stand,
                "all_stand_gradient": res_g.all_stand,
                "c16_limit_kPa": round(lim_pa / 1000.0, 1) if lim_pa is not None else None,
            }
        )

    red_tw_rows: list[dict[str, Any]] = []
    wood_f = gas_mod.wood(0.12, 19e6)
    coal_f = gas_mod.solid(
        "coal", "coal", (0.715, 0.045, 0.11, 0.013, 0.0047, 0.14), 0.10, 27.9e6, "study"
    )
    diesel_f = gas_mod.solid(
        "diesel", "oil", (0.8645, 0.1335, 0.0, 0.0, 0.002, 0.0), 0.0, 42.7e6, "study"
    )
    fuels_5 = (
        ("propane", gas_mod.propane()),
        ("natural_gas", gas_mod.natural_gas()),
        ("wood", wood_f),
        ("coal", coal_f),
        ("diesel", diesel_f),
    )
    t_hot_r = 1573.15
    for fname, fobj in fuels_5:
        p_stoich = gas_mod.products(fobj, 1.0, 298.15)
        rel_stoich = max(float(p_stoich.released(t_hot_r)), 1e-6)
        for lam in (0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 1.00):
            pr = gas_mod.products(fobj, lam, 298.15)
            idx_t = int(np.argmin(np.abs(pr.temps - t_hot_r)))
            x_co = 100.0 * float(pr.x_co[idx_t])
            x_h2 = 100.0 * float(pr.x_h2[idx_t])
            x_co2 = 100.0 * float(pr.x_co2[idx_t])
            x_h2o = 100.0 * float(pr.x_h2o[idx_t])
            rel_v = float(pr.released(t_hot_r))
            red_tw_rows.append(
                {
                    "study": "51B-deep-reduction",
                    "fuel": fname,
                    "lambda": lam,
                    "t_gas_C": 1300,
                    "x_co_pct": round(x_co, 3),
                    "x_h2_pct": round(x_h2, 3),
                    "x_co2_pct": round(x_co2, 3),
                    "x_h2o_pct": round(x_h2o, 3),
                    "co_h2_ratio": round(x_co / max(x_h2, 1e-6), 2) if x_h2 > 0.01 else None,
                    "released_MJ_kg": round(rel_v / 1e6, 3),
                    "released_share_vs_stoich_pct": round(100.0 * rel_v / rel_stoich, 2),
                }
            )

    pr_w = gas_mod.products(wood_f, 0.85, 298.15)
    for tc in (900, 1100, 1300):
        rho_g = float(pr_w.props(tc + 273.15)[0])
        for zn_v in np.linspace(0.10, 1.50, 15):
            tw = draft_mod.two_way_flow(0.5, 1.0, 0.30, float(zn_v), 1.18, rho_g)
            red_tw_rows.append(
                {
                    "study": "51B-two-way-flow",
                    "t_gas_C": tc,
                    "rho_gas_kg_m3": round(rho_g, 4),
                    "z_neutral_m": round(float(zn_v), 3),
                    "regime": tw.regime,
                    "inflow_kg_s": round(tw.inflow_kg_s, 4),
                    "outflow_kg_s": round(tw.outflow_kg_s, 4),
                    "net_inflow_kg_s": round(tw.net_inflow_kg_s, 4),
                }
            )

    _write_table(bridge_rows, "wave51_heat_to_statics_bridge")
    _write_table(red_tw_rows, "wave51_deep_reduction_and_two_way_draft")
    _plot_wave51(bridge_rows, red_tw_rows)
    _write_design_rules()

    lines = [
        "## Wave 51 — Coupled Heat-to-Statics Bridge, Deep Reduction & Two-Way Buoyancy Flow",
        "",
        f"- **Evaluated:** {len(bridge_rows)} coupled transient->statics vault models +"
        f" {len(red_tw_rows)} deep-reduction & two-way opening flow evaluations.",
        "",
        "### 51A — Coupled Through-Thickness Profile vs Uniform Hot-Face Ring Growth",
        "",
        "| Assembly | T_hot (C) | T_mean (C) | T_cold (C) | Unif Growth (mm)"
        " | Grad Growth (mm) | Reduction (%) | C16 Limit (kPa) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in bridge_rows:
        c16 = f"{r['c16_limit_kPa']:.1f}" if r["c16_limit_kPa"] is not None else "above C16"
        lines.append(
            f"| `{r['config']}` | {r['roof_t_hot_C']:.1f} | {r['roof_t_mean_C']:.1f}"
            f" | {r['roof_t_cold_C']:.1f} | {r['growth_uniform_mm']:.2f}"
            f" | {r['growth_gradient_mm']:.2f} | {r['growth_overprediction_pct']:.1f}% | {c16} |"
        )
    _append_summary("<!-- START:WAVE51 -->", "\n".join(lines))
    print(f"Wave 51 complete: {len(bridge_rows)} bridge + {len(red_tw_rows)} red/tw -> {OUT_DIR}")
    return 0


def _build_two_chamber_climbing_spec(climb: float = 0.25) -> KilnSpec:
    wall_lin = _solid_lining("walls", ("all",), "ifb-k23", 0.1143)
    floor_lin = _solid_lining("floor", ("floor",), "ifb-k23", 0.1143)
    roof_lin = _solid_lining("roof", ("roof",), "ifb-k23", 0.1143)
    bw_lin = _solid_lining("between", ("all",), "ifb-k23", 0.2286)
    len1, len2, w, t_bw = 1.0, 1.0, 0.9, 0.2286
    x2_from = len1 + t_bw
    z1 = 0.0
    z2 = x2_from * climb
    z1_end = z1 + len1 * climb
    ch1 = ChamberSpec(
        name="chamber-1",
        plan="rectangle",
        length=_exact_band(len1),
        width=_exact_band(w),
        diameter=None,
        sides=None,
        x_from=_exact_band(0.0),
        x_centre=_exact_band(0.5 * len1),
        y_centre=_exact_band(0.0),
        z_floor=_exact_band(z1),
        z_top=_exact_band(z1 + 0.9),
        stations=(),
        floor_surface="sloped",
        floor_thickness=_exact_band(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_stretches=(
            FloorStretchSpec(
                "s1",
                _exact_band(0.0),
                _exact_band(len1),
                _exact_band(z1),
                _exact_band(z1_end),
                "sloped",
            ),
        ),
        floor_lining=floor_lin,
    )
    ch2 = ChamberSpec(
        name="chamber-2",
        plan="rectangle",
        length=_exact_band(len2),
        width=_exact_band(w),
        diameter=None,
        sides=None,
        x_from=_exact_band(x2_from),
        x_centre=_exact_band(x2_from + 0.5 * len2),
        y_centre=_exact_band(0.0),
        z_floor=_exact_band(z2),
        z_top=_exact_band(z2 + 0.9),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact_band(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf1 = RoofSpec(
        name="roof-1",
        over=("chamber-1",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("s", "left", _exact_band(z1 + 0.9)),),
        rise=_exact_band(0.18),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    rf2 = RoofSpec(
        name="roof-2",
        over=("chamber-2",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("s", "left", _exact_band(z2 + 0.9)),),
        rise=_exact_band(0.18),
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    ops = (
        _open_spec(
            "front-air",
            "air-inlet",
            "firebox",
            "front",
            ("outside", "firebox"),
            width=0.25,
            height=0.25,
            count=2.0,
            z_foot=-0.2,
        ),
        _open_spec(
            "exit-2",
            "exit-flue",
            "chamber-2",
            "back",
            ("chamber-2", "chimney"),
            width=0.22,
            height=0.25,
            count=1.0,
            z_foot=z2,
        ),
        _open_spec(
            "flues-1-2",
            "flue",
            "wall-1-2",
            "back",
            ("chamber-1", "chamber-2"),
            width=0.15,
            height=0.25,
            count=3.0,
            z_foot=max(z1_end, z2) + 0.02,
        ),
        _open_spec(
            "side-2",
            "air-inlet",
            "chamber-2",
            "left",
            ("outside", "chamber-2"),
            width=0.20,
            height=0.20,
            count=2.0,
            z_foot=z2 + 0.1,
        ),
    )
    fb = FireboxSpec(
        "firebox",
        ("chamber-1",),
        "main",
        "outside",
        None,
        (),
        "along",
        ("front",),
        _exact_band(0.6),
        _exact_band(0.5),
        None,
        _exact_band(0.4),
        None,
        None,
        None,
        _exact_band(-0.2),
        _exact_band(0.3),
        _exact_band(-0.15),
        None,
        None,
        (),
    )
    chim = ChimneySpec(
        "chimney",
        "chamber-2",
        None,
        "beside",
        "uniform",
        _exact_band(z2),
        _exact_band(z2 + 4.0),
        _exact_band(4.0),
        (
            ChimneySectionSpec(
                "foot",
                None,
                "rectangle",
                _exact_band(0.30),
                _exact_band(0.30),
                None,
                None,
                _exact_band(1.0),
            ),
        ),
        (),
    )
    return KilnSpec(
        id=f"climb-study-{climb:.2f}",
        name="Two-Chamber Climbing Study",
        mode="user",
        climb=_exact_band(climb),
        chambers=(ch1, ch2),
        roofs=(rf1, rf2),
        walls=(
            WallSpec("wall-1-2", ("chamber-1", "chamber-2"), "across", _exact_band(t_bw), bw_lin),
        ),
        fireboxes=(fb,),
        openings=ops,
        bag_walls=(),
        flues=(),
        chimneys=(chim,),
        dampers=(),
        restraints=(),
        fuels=(
            FuelSpec(
                "wood",
                "wood",
                ("chamber-1", "chamber-2"),
                _exact_band(0.12),
                _exact_band(19e6),
                None,
                None,
            ),
        ),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(("climbing", "cross"), None, None, None, (), (), (), ()),
        missing=(),
    )


def _build_stacked_gas_spec(mat_id: str, draft_kind: str, height_m: float = 1.2) -> KilnSpec:
    wall_lin = _solid_lining("walls", ("all",), mat_id, 0.1143)
    floor_lin = _solid_lining("floor", ("floor",), mat_id, 0.1143)
    roof_lin = _solid_lining("roof", ("roof",), mat_id, 0.1143)
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_exact_band(0.8),
        width=_exact_band(0.8),
        diameter=None,
        sides=None,
        x_from=_exact_band(0.0),
        x_centre=_exact_band(0.4),
        y_centre=_exact_band(0.0),
        z_floor=_exact_band(0.0),
        z_top=_exact_band(height_m),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact_band(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=_exact_band(height_m),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    firing_sp = FiringSpec(
        (draft_kind,),
        None,
        _exact_band(10_800.0),
        None,
        (TargetSpec("cone6", "chamber", None, _exact_band(1493.15), True),),
        (),
        (),
        (),
    )
    openings_st = (
        _open_spec(
            "burner-ports",
            "burner-port",
            "chamber",
            "front",
            ("outside", "chamber"),
            width=0.075,
            height=0.075,
            count=2.0,
            z_foot=0.10,
        ),
        _open_spec(
            "exit-flue",
            "exit-flue",
            "chamber",
            "back",
            ("chamber", "chimney"),
            width=0.18,
            height=0.18,
            count=1.0,
            z_foot=0.05 if draft_kind == "downdraft" else height_m - 0.18,
        ),
    )
    chim_st = ChimneySpec(
        "chimney",
        "chamber",
        None,
        "beside",
        "uniform",
        _exact_band(0.0),
        _exact_band(3.5),
        _exact_band(3.5),
        (
            ChimneySectionSpec(
                "foot",
                None,
                "rectangle",
                _exact_band(0.22),
                _exact_band(0.22),
                None,
                None,
                _exact_band(1.0),
            ),
        ),
        (),
    )
    return KilnSpec(
        id=f"stacked-{mat_id}-{draft_kind}",
        name="Stacked Gas Study",
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
        walls=(),
        fireboxes=(),
        openings=openings_st,
        bag_walls=(),
        flues=(),
        chimneys=(chim_st,),
        dampers=(),
        restraints=(),
        fuels=(FuelSpec("propane", "propane", (), None, None, None, "gas"),),
        burners=(
            BurnersSpec(
                "main",
                "chamber",
                None,
                _exact_band(2.0),
                _exact_band(25_000.0),
                None,
                (),
                "propane",
                None,
            ),
        ),
        elements=(),
        oil_drips=(),
        firing=firing_sp,
        missing=(),
    )


def _plot_wave52(
    cl_rows: list[dict[str, Any]],
    traj_map: dict[float, tuple[Any, Any, Any]],
    st_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 52A-left: Mouth open fraction vs Stage-2 wood & Ch-1 end cooling
    sub_m = sorted(
        [r for r in cl_rows if abs(float(r["climb_tan"]) - 0.25) < 1e-6],
        key=lambda r: float(r["mouth_open"]),
    )
    mos = [100.0 * float(r["mouth_open"]) for r in sub_m]
    f2s = [float(r["stage2_fuel_kg"]) for r in sub_m]
    c1e = [float(r["ch1_end_C"]) for r in sub_m]
    ax1_r = ax1.twinx()
    l1 = ax1.plot(mos, f2s, marker="o", lw=2.1, color="#059669", label="Stage-2 wood (kg)")
    l2 = ax1_r.plot(
        mos, c1e, marker="s", lw=2.0, ls="--", color="#dc2626", label="Ch-1 end temp (C)"
    )
    ax1.set_ylim(0.0, max(f2s, default=50.0) * 1.24)
    ax1_r.set_ylim(min(c1e, default=400.0) * 0.85, max(c1e, default=900.0) * 1.12)
    ax1.set_xlabel("Front Fire-Mouth Opening During Stage 2 (%)")
    ax1.set_ylabel("Stage-2 Wood Burned (kg)", color="#059669")
    ax1_r.set_ylabel("Chamber-1 End Temp (C)", color="#dc2626")
    ax1.set_title("52A-Left: Noborigama Fire-Mouth Recovery\n(climb=0.25, MaxFire Staged DAE)")
    ax1.grid(alpha=0.28)
    lns = l1 + l2
    ax1.legend(
        lns, [str(x.get_label()) for x in lns], fontsize=7.6, loc="lower left", framealpha=0.92
    )

    # 52A-right: Staged temperature trajectories (mouth=1.0 solid vs mouth=0.0 dashed)
    for mo_v, ls, tag in ((1.0, "-", "open=100%"), (0.0, "--", "shut=0%")):
        if mo_v not in traj_map:
            continue
        t_h, c1_c, c2_c = traj_map[mo_v]
        ax2.plot(t_h, c1_c, lw=2.0, ls=ls, color="#dc2626", label=f"Ch-1 ({tag})")
        ax2.plot(t_h, c2_c, lw=2.0, ls=ls, color="#2563eb", label=f"Ch-2 ({tag})")
    ax2.set_ylim(0.0, 1320.0)
    ax2.set_xlabel("Elapsed Firing Time (hours)")
    ax2.set_ylabel("Setting Temperature (C)")
    ax2.set_title(
        "52A-Right: Coupled 2-Chamber Temperature History\n(Stage 1 Exhaust Preheats Stage 2)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.3, loc="lower right", framealpha=0.92, ncol=2)

    # 52B: Stacked vertical spread grouped bars
    labels = ["downdraft\n2-lvl", "downdraft\n3-lvl", "updraft\n2-lvl", "updraft\n3-lvl"]
    combos = [("down", 2), ("down", 3), ("up", 2), ("up", 3)]
    x_s = np.arange(len(combos))
    w_s = 0.34
    for off, mat, col, lbl in (
        (-w_s / 2, "ifb-k23", "#0284c7", "IFB K23"),
        (w_s / 2, "firebrick-medium-duty-smithfield", "#dc2626", "Dense Firebrick"),
    ):
        vals = [
            float(
                next(
                    r["max_spread_C"]
                    for r in st_rows
                    if r["flow_dir"] == fd and int(r["levels"]) == lv and r["material"] == mat
                )
            )
            for fd, lv in combos
        ]
        bars = ax3.bar(x_s + off, vals, width=w_s, color=col, alpha=0.88, label=lbl)
        for b, v in zip(bars, vals, strict=True):
            ax3.text(
                b.get_x() + b.get_width() / 2,
                v + 2.0,
                f"{v:.1f}C",
                ha="center",
                va="bottom",
                fontsize=7.0,
            )
    max_sp = max((float(r["max_spread_C"]) for r in st_rows), default=50.0)
    ax3.set_xticks(x_s)
    ax3.set_xticklabels(labels, fontsize=7.6)
    ax3.set_ylim(0.0, max_sp * 1.24)
    ax3.set_ylabel("Peak Top-to-Bottom Ware Spread |dT| (C)")
    ax3.set_title(
        "52B: Vertically Stacked Chamber Stratification\n(1.2 m Propane Box, 2- vs 3-Level Zoned)"
    )
    ax3.grid(axis="y", alpha=0.28)
    ax3.legend(fontsize=7.8, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave52_climbing_recovery_and_stacked_spread.png", dpi=160)
    plt.close(fig)


def run_wave52() -> int:
    hour = 3600.0
    red_t = 900.0 + 273.15
    cone10_t = 1285.0 + 273.15
    tgt2_t = 1150.0 + 273.15
    loads_2 = (
        V2HeatLoad(25.0, (-0.3, -0.25, 0.30), (0.3, 0.25, 0.75), 0.8, "ch1 study load"),
        V2HeatLoad(25.0, (-0.3, -0.25, 0.05), (0.3, 0.25, 0.70), 0.8, "ch2 study load"),
    )

    cl_rows: list[dict[str, Any]] = []
    traj_map: dict[float, tuple[Any, Any, Any]] = {}
    configs: list[tuple[float, float]] = [(0.25, mo) for mo in (0.0, 0.25, 0.50, 0.75, 1.0)]
    for cl in (0.10, 0.45):
        configs.extend([(cl, 0.0), (cl, 1.0)])

    for cl_v, mo_v in configs:
        z1_lo = round(cl_v + 0.05, 3)
        loads_cur = (
            V2HeatLoad(25.0, (-0.3, -0.25, z1_lo), (0.3, 0.25, 0.85), 0.8, "ch1 study load"),
            loads_2[1],
        )
        sp = _build_two_chamber_climbing_spec(cl_v)
        m = series_model_from_spec(sp, loads_cur, air_ratio=1.0, n_rays=1_200)
        p2 = draft_path_from_spec(sp, stage=1, mouth_open=mo_v)
        st1 = v2_series.Stage(0, v2_firing.MaxFire(), red_t, 15.0 * hour, m.path, 0, True, "front")
        st2 = v2_series.Stage(1, v2_firing.MaxFire(), tgt2_t, 15.0 * hour, p2, mouth_open=mo_v)
        st_res = v2_series.fire_stages(m, [st1, st2], sample=1800.0, rtol=1e-4)
        e = st_res.firing.energy
        clos = abs(e["fuel heat"] - e["flue"] - e["walls"] - e["setting"] - e["openings"]) / max(
            e["fuel heat"], 1.0
        )
        part0 = st_res.parts[0]
        c2_pre = float(part0.t_settings[-1, 1] - 273.15) if part0 is not None else 20.0
        cl_rows.append(
            {
                "climb_tan": cl_v,
                "mouth_open": mo_v,
                "stage1_h": round((st_res.times[0] or 0.0) / hour, 2),
                "stage2_h": round((st_res.times[1] or 0.0) / hour, 2),
                "total_h": round((st_res.total or 0.0) / hour, 2),
                "stage1_fuel_kg": round(st_res.fuel[0], 2),
                "stage2_fuel_kg": round(st_res.fuel[1], 2),
                "total_fuel_kg": round(sum(st_res.fuel), 2),
                "ch1_end_C": round(float(st_res.firing.t_settings[-1, 0]) - 273.15, 1),
                "ch2_preheat_at_s1_end_C": round(c2_pre, 1),
                "ch2_end_C": round(float(st_res.firing.t_settings[-1, 1]) - 273.15, 1),
                "cone10_ref_C": round(cone10_t - 273.15, 1),
                "energy_closure_rel": clos,
            }
        )
        if abs(cl_v - 0.25) < 1e-6 and mo_v in (0.0, 1.0):
            traj_map[mo_v] = (
                st_res.firing.times / hour,
                st_res.firing.t_settings[:, 0] - 273.15,
                st_res.firing.t_settings[:, 1] - 273.15,
            )

    st_rows: list[dict[str, Any]] = []
    st_load = V2HeatLoad(35.0, (-0.25, -0.25, 0.10), (0.25, 0.25, 1.00), 0.85, "stacked load")
    fd_pairs: tuple[tuple[Literal["down", "up"], str], ...] = (
        ("down", "downdraft"),
        ("up", "updraft"),
    )
    for fd, dk in fd_pairs:
        for mat_id in ("ifb-k23", "firebrick-medium-duty-smithfield"):
            for lvls in (2, 3):
                sp = _build_stacked_gas_spec(mat_id, dk, height_m=1.2)
                sm = v2_stacked.stacked_model_from_spec(
                    sp, st_load, levels=lvls, flow_direction=fd, n_rays=800
                )
                fr = v2_firing.fire(sm, v2_firing.MaxFire(), t_end=10_800.0, sample=600.0)
                vs = v2_stacked.top_bottom_spread(fr)
                st_rows.append(
                    {
                        "flow_dir": fd,
                        "material": mat_id,
                        "levels": lvls,
                        "completed": fr.completed,
                        "duration_h": round(float(fr.times[-1]) / hour, 2),
                        "peak_top_C": round(vs.t_top_k - 273.15, 1),
                        "peak_bot_C": round(vs.t_bottom_k - 273.15, 1),
                        "end_spread_C": round(vs.delta_k, 1),
                        "max_spread_C": round(vs.peak_delta_k, 1),
                    }
                )

    _write_table(cl_rows, "wave52_climbing_staged_recovery")
    _write_table(st_rows, "wave52_stacked_vertical_stratification")
    _plot_wave52(cl_rows, traj_map, st_rows)
    _write_design_rules()

    lines = [
        "## Wave 52 — Climbing-Kiln Staged Heat Recovery (`v2.heat.series`)"
        " & Vertical Stratification (`v2.heat.stacked`)",
        "",
        f"- **Evaluated:** {len(cl_rows)} multi-chamber staged DAE runs +"
        f" {len(st_rows)} multi-level stacked Embree+IDA runs.",
        "",
        "### 52A — Noborigama Fire-Mouth Recovery & Climbing Slope",
        "",
        "| Climb (tan) | Mouth Open | St1 (h) | St2 (h) | St1 Fuel (kg)"
        " | St2 Fuel (kg) | Ch-2 Preheat (C) | Ch-1 End (C) |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in cl_rows:
        lines.append(
            f"| {r['climb_tan']:.2f} | {100.0 * float(r['mouth_open']):.0f}% | {r['stage1_h']:.2f}"
            f" | {r['stage2_h']:.2f} | {r['stage1_fuel_kg']:.1f} | {r['stage2_fuel_kg']:.1f}"
            f" | {r['ch2_preheat_at_s1_end_C']:.0f} | {r['ch1_end_C']:.0f} |"
        )
    _append_summary("<!-- START:WAVE52 -->", "\n".join(lines))
    print(f"Wave 52 complete: {len(cl_rows)} climbing + {len(st_rows)} stacked -> {OUT_DIR}")
    return 0


def _build_door_lintel_spec(
    span_m: float,
    wall_above_m: float,
    mat_id: str,
    wall_t_m: float = 0.2286,
) -> KilnSpec:
    width_m = max(1.8, round(span_m + 0.65, 3))
    z_top_m = round(1.0 + wall_above_m, 3)
    wall_lin = _solid_lining("walls", ("all",), mat_id, wall_t_m)
    floor_lin = _solid_lining("floor", ("floor",), mat_id, 0.1143)
    roof_lin = _solid_lining("roof", ("roof",), mat_id, 0.1143)
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_exact_band(1.4),
        width=_exact_band(width_m),
        diameter=None,
        sides=None,
        x_from=_exact_band(0.0),
        x_centre=_exact_band(0.7),
        y_centre=_exact_band(0.0),
        z_floor=_exact_band(0.0),
        z_top=_exact_band(z_top_m),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact_band(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=_exact_band(z_top_m),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    door_op = _open_spec(
        "door",
        "door",
        "chamber",
        "front",
        ("outside", "chamber"),
        width=span_m,
        height=1.0,
        count=1.0,
        z_foot=0.0,
    )
    return KilnSpec(
        id=f"lintel-{mat_id}-{span_m:.2f}-{wall_above_m:.2f}",
        name="Door Lintel Study",
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
        walls=(),
        fireboxes=(),
        openings=(door_op,),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=(),
        fuels=(),
        burners=(),
        elements=(),
        oil_drips=(),
        firing=None,
        missing=(),
    )


def _build_hybrid_spec(
    alloy_id: str,
    fuel_kind: str,
    elec_kw: float,
    burner_total_kw: float,
    target_c: float,
) -> KilnSpec:
    wall_lin = _solid_lining("walls", ("all",), "ifb-k26", 0.1524)
    floor_lin = _solid_lining("floor", ("floor",), "ifb-k23", 0.1143)
    roof_lin = _solid_lining("roof", ("roof",), "ifb-k26", 0.1524)
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_exact_band(1.0),
        width=_exact_band(0.9),
        diameter=None,
        sides=None,
        x_from=_exact_band(0.0),
        x_centre=_exact_band(0.5),
        y_centre=_exact_band(0.0),
        z_floor=_exact_band(0.0),
        z_top=_exact_band(1.0),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact_band(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=_exact_band(1.0),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    el = ElementsSpec(
        name="elements",
        surfaces=(("chamber", "left"), ("chamber", "right")),
        count=_exact_band(12.0),
        power=_exact_band(elec_kw * 1000.0),
        voltage=_exact_band(240.0),
        current=None,
        breaker=None,
        alloy=alloy_id,
    )
    burners_sp = (
        BurnersSpec(
            name="burners",
            fires="chamber",
            burner_type="venturi",
            count=_exact_band(2.0),
            rating=_exact_band(0.5 * burner_total_kw * 1000.0),
            pressure=None,
            ports=(),
            fuel=fuel_kind,
            model=None,
        ),
    )
    firing_sp = FiringSpec(
        draft_kinds=("down",),
        atmosphere="reduction",
        time=_exact_band(36_000.0),
        time_is=None,
        targets=(TargetSpec("peak", "chamber", None, _exact_band(target_c + 273.15), True),),
        stages=(),
        settings=(),
        fuel_uses=(),
    )
    return KilnSpec(
        id=f"hybrid-{alloy_id}-{fuel_kind}-{int(elec_kw)}",
        name="Hybrid Firing Study",
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
        walls=(),
        fireboxes=(),
        openings=(),
        bag_walls=(),
        flues=(),
        chimneys=(),
        dampers=(),
        restraints=(),
        fuels=(FuelSpec(fuel_kind, fuel_kind, (), None, None, None, "gas"),),
        burners=burners_sp,
        elements=(el,),
        oil_drips=(),
        firing=firing_sp,
        missing=(),
    )


def _plot_wave53(
    sweep_rows: list[dict[str, Any]],
    archive_rows: list[dict[str, Any]],
    hybrid_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 53A-Left: Required Sx vs door span across wall_above depths (Dense brick)
    dense = [r for r in sweep_rows if r["material"] == "firebrick-medium-duty-smithfield"]
    styles = (
        (0.25, "#dc2626", "o", "wall_above = 0.25 m"),
        (0.45, "#ea580c", "s", "wall_above = 0.45 m"),
        (0.65, "#0284c7", "^", "wall_above = 0.65 m"),
        (0.95, "#059669", "D", "wall_above = 0.95 m"),
    )
    for wa, col, mk, lbl in styles:
        sub = sorted(
            [r for r in dense if abs(float(r["wall_above_m"]) - wa) < 1e-4],
            key=lambda r: float(r["clear_span_m"]),
        )
        xs = [float(r["clear_span_m"]) for r in sub]
        ys = [float(r["required_sx_in3"]) for r in sub]
        ax1.plot(xs, ys, color=col, marker=mk, lw=2.0, markersize=6.0, label=lbl)
        for row in sub:
            m_fill = col if row["arching_applies"] else "white"
            ax1.scatter(
                [float(row["clear_span_m"])],
                [float(row["required_sx_in3"])],
                facecolor=m_fill,
                edgecolor=col,
                s=52,
                zorder=4,
            )
    ax1.axhline(0.39, ls=":", lw=1.2, color="#475569", alpha=0.85)
    ax1.text(1.22, 0.396, "L2.5x2.5x1/4 cap (0.39 in3)", fontsize=7.6, color="#334155", ha="right")
    ax1.set_xlim(0.42, 1.24)
    ax1.set_ylim(0.0, 0.435)
    ax1.set_xlabel("Door Clear Span (m)")
    ax1.set_ylabel("Required Section Modulus Sx (in3)")
    ax1.set_title(
        "53A-Left: Dense-Brick Door Lintel & BIA Arching\n(Filled=45 deg Arching, Hollow=Full Wall)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.6, loc="upper left", framealpha=0.92)

    # 53A-Right: Top non-zero archive doors (or IFB vs Dense comparison if sparse)
    top_arch = sorted(
        [r for r in archive_rows if float(r.get("required_sx_in3") or 0.0) > 0.0],
        key=lambda r: float(r["required_sx_in3"]),
        reverse=True,
    )[:10]
    if len(top_arch) >= 4:
        top_arch = list(reversed(top_arch))
        y_pos = np.arange(len(top_arch))
        vals = [float(r["required_sx_in3"]) for r in top_arch]
        cols = ["#059669" if r["load_model"] == "arching_triangle" else "#dc2626" for r in top_arch]
        lbls = [
            f"{str(r.get('file_stem') or r['kiln_id'])[:20]} ({r['door_name']})" for r in top_arch
        ]
        ax2.barh(y_pos, vals, color=cols, alpha=0.9, height=0.62)
        ax2.set_yticks(y_pos)
        ax2.set_yticklabels(lbls, fontsize=7.5)
        max_v = max(vals, default=0.22)
        ax2.set_xlim(0.0, max_v * 1.48)
        for idx, row in enumerate(top_arch):
            v = float(row["required_sx_in3"])
            ax2.text(
                v + 0.025 * max_v,
                idx,
                f"{row['recommended_section']} ({v:.3f})",
                va="center",
                fontsize=7.3,
                color="#1e293b",
            )
        ax2.set_xlabel("Required Sx (in3)")
        ax2.set_title(
            "53A-Right: Archive Non-Zero Door Headers\n(Green=Arching, Red=Unarched Full Wall)"
        )
        ax2.grid(axis="x", alpha=0.28)
    else:
        sub_ifb = sorted(
            [
                r
                for r in sweep_rows
                if r["material"] == "ifb-k23" and abs(float(r["wall_above_m"]) - 0.65) < 1e-4
            ],
            key=lambda r: float(r["clear_span_m"]),
        )
        sub_dns = sorted(
            [r for r in dense if abs(float(r["wall_above_m"]) - 0.65) < 1e-4],
            key=lambda r: float(r["clear_span_m"]),
        )
        ax2.plot(
            [float(r["clear_span_m"]) for r in sub_dns],
            [float(r["required_sx_in3"]) for r in sub_dns],
            marker="o",
            color="#dc2626",
            lw=2.1,
            label="Dense Firebrick (2100 kg/m3)",
        )
        ax2.plot(
            [float(r["clear_span_m"]) for r in sub_ifb],
            [float(r["required_sx_in3"]) for r in sub_ifb],
            marker="s",
            color="#0284c7",
            lw=2.1,
            label="IFB K23 (550 kg/m3)",
        )
        ax2.set_xlabel("Door Clear Span (m)")
        ax2.set_ylabel("Required Sx (in3)")
        ax2.set_title("53A-Right: Masonry Density Effect (wall_above=0.65 m)")
        ax2.grid(alpha=0.28)
        ax2.legend(fontsize=7.8, loc="upper left", framealpha=0.92)

    # 53B: Hybrid peak electric share vs Cantera late-stage delivered share
    mix = [
        r for r in hybrid_rows if r["matrix"] == "handover_mix" and r["alloy_id"] == "kanthal-a1"
    ]
    curves = (
        ("propane", 1222.0, "#ea580c", "--", "o", "Propane Cone 6 (1222 C)"),
        ("propane", 1285.0, "#dc2626", "-", "o", "Propane Cone 10 (1285 C)"),
        ("natural-gas", 1222.0, "#0284c7", "--", "s", "Natural Gas Cone 6 (1222 C)"),
        ("natural-gas", 1285.0, "#1d4ed8", "-", "s", "Natural Gas Cone 10 (1285 C)"),
    )
    ax3.plot(
        [20.0, 80.0],
        [20.0, 80.0],
        ls=":",
        color="#64748b",
        lw=1.2,
        label="1:1 Parity (no flue loss)",
    )
    for f_k, t_c, col, ls, mk, lbl in curves:
        sub = sorted(
            [r for r in mix if r["fuel"] == f_k and abs(float(r["target_c"]) - t_c) < 1.0],
            key=lambda r: float(r["electric_peak_share"]),
        )
        xs = [100.0 * float(r["electric_peak_share"]) for r in sub]
        ys = [100.0 * float(r["late_electric_share"]) for r in sub]
        ax3.plot(xs, ys, color=col, ls=ls, marker=mk, lw=2.0, label=lbl)
    ax3.set_xlim(25.0, 75.0)
    ax3.set_ylim(25.0, 96.0)
    ax3.set_xlabel("Nameplate Electric Input Share (%)")
    ax3.set_ylabel("Late-Fire Delivered Heat Share from Electric (%)")
    ax3.set_title(
        "53B: Hybrid Electric vs Gas Delivered Share\n"
        "(Cantera GRI-3.0 Flue Loss Amplifies Electric %)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.3, loc="lower right", framealpha=0.92)
    ax3.text(
        26.5,
        88.0,
        "Endothermic Reduction Limits:\nKanthal D: 1000 C | A-1/APM: 1050 C | Nikrothal 80: 1100 C",
        fontsize=7.0,
        bbox={"boxstyle": "round,pad=0.3", "facecolor": "#f8fafc", "edgecolor": "#cbd5e1"},
    )

    fig.savefig(PLOTS_DIR / "wave53_door_lintels_and_hybrid_handover.png", dpi=160)
    plt.close(fig)


def _wave53_archive_worker(path_str: str) -> list[dict[str, Any]]:
    p = Path(path_str)
    sp = load_spec(p)
    try:
        res = v2_openings_hybrid.door_headers_from_spec(sp)
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for d in res.doors:
        if d.required_sx_in3 is None:
            continue
        out.append(
            {
                "file_stem": p.stem,
                "kiln_id": sp.id,
                "door_name": d.name,
                "shape": d.shape,
                "clear_span_m": round(float(d.clear_span_m or 0.0), 3),
                "wall_above_m": round(float(d.wall_above_m or 0.0), 3),
                "arching_applies": bool(d.arching_applies),
                "load_model": d.load_model,
                "total_load_n": round(float(d.total_load_n or 0.0), 1),
                "required_sx_in3": round(float(d.required_sx_in3), 3),
                "recommended_section": d.recommended_section,
            }
        )
    return out


def run_wave53() -> int:
    """Analyze BIA door lintels & hybrid Cantera late-stage heat share."""
    sweep_rows: list[dict[str, Any]] = []
    for mat_id in ("ifb-k23", "firebrick-medium-duty-smithfield"):
        for span_m in (0.45, 0.60, 0.75, 0.90, 1.05, 1.20):
            for wall_above_m in (0.25, 0.45, 0.65, 0.95):
                sp = _build_door_lintel_spec(span_m, wall_above_m, mat_id)
                res = v2_openings_hybrid.door_headers_from_spec(sp)
                for d in res.doors:
                    sweep_rows.append(
                        {
                            "material": mat_id,
                            "clear_span_m": d.clear_span_m,
                            "effective_span_m": d.effective_span_m,
                            "wall_thickness_m": d.wall_thickness_m,
                            "wall_above_m": d.wall_above_m,
                            "arching_applies": bool(d.arching_applies),
                            "load_model": d.load_model,
                            "total_load_n": round(float(d.total_load_n or 0.0), 1),
                            "max_moment_nm": round(float(d.max_moment_nm or 0.0), 1),
                            "required_sx_in3": round(float(d.required_sx_in3 or 0.0), 3),
                            "recommended_section": d.recommended_section,
                        }
                    )

    yaml_paths = [str(p) for p in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))]
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    archive_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for chunk in pool.map(_wave53_archive_worker, yaml_paths):
            archive_rows.extend(chunk)

    hybrid_rows: list[dict[str, Any]] = []
    for fuel_k in ("propane", "natural-gas"):
        for alloy_id in ("kanthal-a1", "kanthal-d", "nikrothal-80"):
            for elec_kw in (18.0, 30.0, 42.0):
                burner_kw = 60.0 - elec_kw
                for tgt_c in (1222.0, 1285.0):
                    sp = _build_hybrid_spec(alloy_id, fuel_k, elec_kw, burner_kw, tgt_c)
                    h = v2_openings_hybrid.hybrid_from_spec(sp, handover_temp_c=900.0)
                    if h is None:
                        continue
                    hybrid_rows.append(
                        {
                            "matrix": "handover_mix",
                            "alloy_id": h.alloy_id,
                            "fuel": fuel_k,
                            "target_c": tgt_c,
                            "handover_c": h.handover_temp_c,
                            "endothermic_limit_c": h.endothermic_limit_c,
                            "exceeds_endo_limit": h.handover_temp_c >= h.endothermic_limit_c,
                            "electric_kw": round(float(h.electric_kw or 0.0), 2),
                            "burner_kw": round(float(h.burner_kw or 0.0), 2),
                            "electric_peak_share": _round_opt(h.electric_peak_share, 4),
                            "late_available_heat_fraction": _round_opt(
                                h.late_available_heat_fraction, 4
                            ),
                            "late_burner_delivered_kw": _round_opt(h.late_burner_delivered_kw, 2),
                            "late_electric_share": _round_opt(h.late_electric_share, 4),
                        }
                    )
    for alloy_id in ("kanthal-a1", "kanthal-d", "nikrothal-80"):
        for ho_c in (750.0, 900.0, 1000.0, 1050.0, 1100.0):
            sp = _build_hybrid_spec(alloy_id, "propane", 30.0, 30.0, 1285.0)
            h = v2_openings_hybrid.hybrid_from_spec(sp, handover_temp_c=ho_c)
            if h is None:
                continue
            hybrid_rows.append(
                {
                    "matrix": "alloy_handover_sweep",
                    "alloy_id": h.alloy_id,
                    "fuel": "propane",
                    "target_c": 1285.0,
                    "handover_c": h.handover_temp_c,
                    "endothermic_limit_c": h.endothermic_limit_c,
                    "exceeds_endo_limit": h.handover_temp_c >= h.endothermic_limit_c,
                    "electric_kw": round(float(h.electric_kw or 0.0), 2),
                    "burner_kw": round(float(h.burner_kw or 0.0), 2),
                    "electric_peak_share": _round_opt(h.electric_peak_share, 4),
                    "late_available_heat_fraction": _round_opt(h.late_available_heat_fraction, 4),
                    "late_burner_delivered_kw": _round_opt(h.late_burner_delivered_kw, 2),
                    "late_electric_share": _round_opt(h.late_electric_share, 4),
                }
            )

    _write_table(sweep_rows, "wave53_door_lintel_sweep")
    _write_table(archive_rows, "wave53_archive_door_headers")
    _write_table(hybrid_rows, "wave53_hybrid_handover")
    _plot_wave53(sweep_rows, archive_rows, hybrid_rows)
    _write_design_rules()

    lines = [
        "## Wave 53 — Door Header Lintel Sizing (`v2.openings_hybrid`)"
        " & Hybrid Cantera Late-Fire Heat Share",
        "",
        f"- **Evaluated:** {len(sweep_rows)} parametric door lintel solves +"
        f" {len(archive_rows)} archive door audits + {len(hybrid_rows)} Cantera hybrid runs.",
        "",
        "### 53A — Door Lintel Sweep Summary (Dense Firebrick, 229 mm Wall)",
        "",
        "| Span (m) | Wall Above (m) | Arching? | Load (N)"
        " | Max Moment (N-m) | Req Sx (in3) | Section |",
        "|---:|---:|---|---:|---:|---:|---|",
    ]
    for r in sweep_rows:
        if r["material"] == "firebrick-medium-duty-smithfield" and float(r["clear_span_m"]) in (
            0.60,
            0.90,
            1.20,
        ):
            lines.append(
                f"| {r['clear_span_m']:.2f} | {r['wall_above_m']:.2f} | {r['load_model']} |"
                f" {r['total_load_n']:.0f} | {r['max_moment_nm']:.0f} |"
                f" {r['required_sx_in3']:.2f} | `{r['recommended_section']}` |"
            )
    _append_summary("<!-- START:WAVE53 -->", "\n".join(lines))
    print(
        f"Wave 53 complete: {len(sweep_rows)} sweep + {len(archive_rows)} archive + "
        f"{len(hybrid_rows)} hybrid -> {OUT_DIR}"
    )
    return 0


def _plot_wave54(
    tornado_rows: list[dict[str, Any]],
    band_rows: list[dict[str, Any]],
    bm_summary: dict[str, Any],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17.5, 6.2), constrained_layout=True)

    # 54A-Left: Tornado of % gross energy swing for all 12 (kiln, input) pairs
    e_torn = [r for r in tornado_rows if r["metric"] == "gross_energy_MJ"]
    e_torn.sort(key=lambda r: float(r["swing_pct"]))
    y_t = np.arange(len(e_torn))
    k_cols = {
        "skutt-km-1227-3": "#2563eb",
        "olsen-50-patent": "#ea580c",
        "olsen-fast-fire": "#16a34a",
    }
    cols_t = [k_cols.get(str(r["kiln_id"]), "#475569") for r in e_torn]
    vals_t = [float(r["swing_pct"]) for r in e_torn]
    lbls_t = [f"{r['kiln_id']}: {r['input_name']}" for r in e_torn]
    ax1.barh(y_t, vals_t, color=cols_t, alpha=0.88, height=0.68)
    ax1.set_yticks(y_t)
    ax1.set_yticklabels(lbls_t, fontsize=7.6)
    max_t = max(vals_t, default=10.0)
    ax1.set_xlim(0.0, max_t * 1.24)
    for idx, val in enumerate(vals_t):
        ax1.text(
            val + 0.015 * max_t, idx, f"{val:.1f}%", va="center", fontsize=7.4, color="#1e293b"
        )
    ax1.set_xlabel("Gross Energy UQ Swing (% of Nominal)")
    ax1.set_title(
        "54A-Left: Corner-Run Single-Input Tornado\n(Blue=Skutt, Orange=Olsen-50, Green=Fast-Fire)"
    )
    ax1.grid(axis="x", alpha=0.28)

    # 54A-Right: Normalized corner-run box bands [low/nom, high/nom] around 100%
    sub_b = [r for r in band_rows if r["metric"] in ("time_to_target_h", "gross_energy_MJ")]
    sub_b.sort(key=lambda r: (str(r["kiln_id"]), str(r["metric"])))
    y_b = np.arange(len(sub_b))
    ax2.axvline(100.0, ls="--", lw=1.2, color="#334155")
    for idx, r in enumerate(sub_b):
        nom = float(r["nominal"])
        if not r["finite_band"] or nom <= 0.0:
            continue
        lo_p = 100.0 * float(r["low"]) / nom
        hi_p = 100.0 * float(r["high"]) / nom
        col = k_cols.get(str(r["kiln_id"]), "#475569")
        ax2.hlines(idx, lo_p, hi_p, color=col, lw=6.0, alpha=0.75)
        ax2.scatter([lo_p, 100.0, hi_p], [idx, idx, idx], color=col, s=36, zorder=4)
        unit_s = "h" if r["metric"] == "time_to_target_h" else "MJ"
        ax2.text(
            hi_p + 2.0,
            idx,
            f"[{float(r['low']):.1f}..{float(r['high']):.1f} {unit_s}]",
            va="center",
            fontsize=7.3,
            color="#1e293b",
        )
    ax2.set_yticks(y_b)
    ax2.set_yticklabels([f"{r['kiln_id']}\n({r['metric']})" for r in sub_b], fontsize=7.4)
    ax2.set_xlim(45.0, 210.0)
    ax2.set_xlabel("Corner-Run Band Relative to Nominal (%)")
    ax2.set_title(
        "54A-Right: Worst-Case Corner-Run UQ Intervals\n"
        "(Exact Low/High Envelope Around 100% Nominal)"
    )
    ax2.grid(axis="x", alpha=0.28)

    # 54B: 52-Kiln Reference Benchmark Scorecard stacked bars
    metrics_order = [
        "standing",
        "chamber_volume_m3",
        "rated_input_kw",
        "target_temp_c",
        "firing_hours",
        "fuel_kg",
    ]
    by_m: dict[str, dict[str, int]] = bm_summary.get("by_metric", {})
    y_m = np.arange(len(metrics_order))
    match_v = np.array([int(by_m.get(m, {}).get("match", 0)) for m in metrics_order])
    near_v = np.array(
        [
            int(by_m.get(m, {}).get("near", 0)) + int(by_m.get(m, {}).get("lower_bound_ok", 0))
            for m in metrics_order
        ]
    )
    mis_v = np.array([int(by_m.get(m, {}).get("mismatch", 0)) for m in metrics_order])
    nr_v = np.array([int(by_m.get(m, {}).get("not_run", 0)) for m in metrics_order])

    ax3.barh(y_m, match_v, color="#16a34a", label="match", height=0.6)
    ax3.barh(y_m, near_v, left=match_v, color="#0284c7", label="near / bound_ok", height=0.6)
    ax3.barh(y_m, mis_v, left=match_v + near_v, color="#dc2626", label="mismatch", height=0.6)
    ax3.barh(y_m, nr_v, left=match_v + near_v + mis_v, color="#94a3b8", label="not_run", height=0.6)
    tots = match_v + near_v + mis_v + nr_v
    ax3.set_yticks(y_m)
    ax3.set_yticklabels(metrics_order, fontsize=8.0)
    ax3.set_xlim(0.0, max(float(np.max(tots, initial=10)), 10.0) * 1.18)
    for idx, tot in enumerate(tots):
        ax3.text(
            int(tot) + 0.6,
            idx,
            f"{int(match_v[idx])}/{int(tot)}",
            va="center",
            fontsize=7.6,
            color="#1e293b",
        )
    ax3.set_xlabel("Count Across Reference Kilns")
    ax3.set_title(
        f"54B: {bm_summary.get('kilns_evaluated', 0)}-Kiln Printed Benchmark Scorecard\n"
        "(match / total per metric)"
    )
    ax3.legend(fontsize=7.3, loc="upper right", framealpha=0.92)
    ax3.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave54_uq_corner_bands_and_benchmarks.png", dpi=160)
    plt.close(fig)


def _wave54a_kiln_worker(
    args: tuple[str, str, tuple[tuple[str, str, str, str, str], ...]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    kiln_id, rel_yaml, raw_inputs = args
    yaml_path = ROOT / rel_yaml
    inputs = tuple(
        v2_bands.Input(name, (lo, hi), nom, ref) for name, lo, hi, nom, ref in raw_inputs
    )
    metrics_uq = ("time_to_target_h", "gross_energy_MJ", "peak_skin_C", "steady_loss_W")

    def _run(settings: Mapping[str, Hashable]) -> Mapping[str, float | None]:
        changes = {str(k): str(v) for k, v in settings.items()}
        res = evaluate_kiln(yaml_path, changes)
        if res.get("status") != "ok":
            return dict.fromkeys(metrics_uq)
        return {m: (float(res[m]) if res.get(m) is not None else None) for m in metrics_uq}

    bands_out = v2_bands.corner_runs(_run, inputs)
    band_rows: list[dict[str, Any]] = []
    tornado_rows: list[dict[str, Any]] = []
    for m in metrics_uq:
        b = bands_out[m]
        finite = math.isfinite(b.low) and math.isfinite(b.high) and math.isfinite(b.nominal)
        hw_pct = (
            round(100.0 * 0.5 * (b.high - b.low) / max(abs(b.nominal), 1e-9), 2) if finite else None
        )
        band_rows.append(
            {
                "kiln_id": kiln_id,
                "metric": m,
                "nominal": _round_opt(b.nominal if math.isfinite(b.nominal) else None, 3),
                "low": _round_opt(b.low if math.isfinite(b.low) else None, 3),
                "high": _round_opt(b.high if math.isfinite(b.high) else None, 3),
                "finite_band": finite,
                "half_width_pct": hw_pct,
            }
        )
        for inp_name, val_a, val_b in b.swings:
            fin_s = math.isfinite(val_a) and math.isfinite(val_b) and math.isfinite(b.nominal)
            sw_pct = (
                round(100.0 * abs(val_b - val_a) / max(abs(b.nominal), 1e-9), 2) if fin_s else None
            )
            tornado_rows.append(
                {
                    "kiln_id": kiln_id,
                    "metric": m,
                    "input_name": inp_name,
                    "end_lo_val": _round_opt(val_a if math.isfinite(val_a) else None, 3),
                    "end_hi_val": _round_opt(val_b if math.isfinite(val_b) else None, 3),
                    "nominal": _round_opt(b.nominal if math.isfinite(b.nominal) else None, 3),
                    "swing_pct": sw_pct if sw_pct is not None else 0.0,
                }
            )
    return band_rows, tornado_rows


def _wave54b_benchmark_worker(
    args: tuple[str, frozenset[str]],
) -> tuple[str, list[dict[str, Any]], str | None] | None:
    path_str, ref_ids = args
    sp = load_spec(Path(path_str))
    if sp.id not in ref_ids:
        return None
    try:
        rep, _ = design_spec_with_firing(
            sp,
            run_firing=True,
            resolve=True,
            n_rays=400,
            firing_limit_s=48.0 * 3600.0,
        )
    except Exception as exc:
        return (sp.id, [], str(exc)[:180])
    return (sp.id, [dict(bm) for bm in rep.benchmarks], None)


def run_wave54() -> int:
    """Run corner-run UQ bands on canonical resolved kilns + full 52-kiln benchmark scorecard."""
    uq_jobs: list[tuple[str, str, tuple[tuple[str, str, str, str, str], ...]]] = [
        (
            "skutt-km-1227-3",
            "examples/resolved/skutt-km-1227-3.yaml",
            (
                ("site.ambient", "50 degF", "95 degF", "70 degF", "studio winter/summer"),
                ("elements.voltage", "228 V", "252 V", "240 V", "utility +/-5%"),
                ("load.ware", "60 lb", "140 lb", "100 lb", "light/dense glaze pack"),
                ("shell.wall_emissivity", "0.45", "0.75", "0.6", "CIBSE stainless band"),
            ),
        ),
        (
            "olsen-50-patent",
            "examples/resolved/olsen-50-patent.yaml",
            (
                ("site.ambient", "40 degF", "100 degF", "70 degF", "shed winter/summer"),
                ("burners.air_ratio", "1.00", "1.35", "1.1", "neutral to lean trim"),
                ("load.ware", "470 lb", "1100 lb", "785 lb", "loose to tight pack"),
                ("shell.brick_emissivity", "0.75", "0.95", "0.93", "brick emissivity"),
            ),
        ),
        (
            "olsen-fast-fire",
            "examples/resolved/olsen-fast-fire.yaml",
            (
                ("site.ambient", "40 degF", "100 degF", "70 degF", "outdoor seasonal"),
                ("fire.moisture", "0.08", "0.22", "0.12", "kiln-dry to yard-seasoned"),
                ("fire.air_ratio", "1.05", "1.45", "1.2", "clear wood stoking trim"),
                ("load.ware", "85 lb", "195 lb", "139 lb", "setting density band"),
            ),
        ),
    ]

    band_rows: list[dict[str, Any]] = []
    tornado_rows: list[dict[str, Any]] = []
    print("Wave 54A: running parallel corner-run UQ across 3 resolved kilns...", flush=True)
    with ProcessPoolExecutor(max_workers=3) as pool:
        for b_part, t_part in pool.map(_wave54a_kiln_worker, uq_jobs):
            band_rows.extend(b_part)
            tornado_rows.extend(t_part)

    ref_ids = frozenset(reference_kiln_ids())
    yaml_jobs = [(str(p), ref_ids) for p in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))]
    bm_rows: list[dict[str, Any]] = []
    by_metric: dict[str, dict[str, int]] = {}
    status_totals: dict[str, int] = {}
    kilns_ok = 0
    kiln_errors: list[dict[str, str]] = []
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    print(
        f"Wave 54B: running {len(yaml_jobs)} archive specs across {workers} workers...",
        flush=True,
    )
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(_wave54b_benchmark_worker, yaml_jobs):
            if res is None:
                continue
            kiln_id, bms, err = res
            if err is not None:
                kiln_errors.append({"kiln_id": kiln_id, "error": err})
                continue
            kilns_ok += 1
            for bm in bms:
                metric = str(bm["metric"])
                st = str(bm["status"])
                status_totals[st] = status_totals.get(st, 0) + 1
                by_metric.setdefault(metric, {})[st] = (
                    by_metric.setdefault(metric, {}).get(st, 0) + 1
                )
                bm_rows.append({"kiln_id": kiln_id, **bm})

    bm_summary: dict[str, Any] = {
        "kilns_evaluated": kilns_ok,
        "kiln_errors": kiln_errors,
        "total_benchmarks": len(bm_rows),
        "status_totals": status_totals,
        "by_metric": by_metric,
    }
    _write_table(band_rows, "wave54_uq_corner_bands")
    _write_table(tornado_rows, "wave54_uq_tornado_swings")
    _write_table(bm_rows, "wave54_reference_benchmarks")
    (OUT_DIR / "wave54_benchmark_scorecard_summary.json").write_text(
        json.dumps(bm_summary, indent=2),
        encoding="utf-8",
    )
    _plot_wave54(tornado_rows, band_rows, bm_summary)
    _write_design_rules()

    lines = [
        "## Wave 54 — Corner-Run UQ Envelopes (`v2.heat.bands`)"
        " & Reference Benchmark Scorecard (`v2.benchmarks`)",
        "",
        f"- **Evaluated:** 3 resolved corner-run UQ boxes (`{len(band_rows)}` metric bands,"
        f" `{len(tornado_rows)}` input swings) + `{kilns_ok}` reference kilns"
        f" (`{len(bm_rows)}` benchmark checks, `{len(kiln_errors)}` solver errors).",
        "",
        "### 54A — Corner-Run UQ Summary (`time_to_target_h` & `gross_energy_MJ`)",
        "",
        "| Kiln | Metric | Low | Nominal | High | Half-Width (%) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in band_rows:
        if r["metric"] in ("time_to_target_h", "gross_energy_MJ"):
            lines.append(
                f"| `{r['kiln_id']}` | `{r['metric']}` | {r['low']} | {r['nominal']}"
                f" | {r['high']} | {r['half_width_pct']}% |"
            )
    _append_summary("<!-- START:WAVE54 -->", "\n".join(lines))
    print(
        f"Wave 54 complete: {len(band_rows)} bands + {kilns_ok} ref kilns"
        f" ({len(bm_rows)} checks) -> {OUT_DIR}"
    )
    return 0


def _wave55_build_lining(lining_key: str) -> LiningSpec:
    if lining_key == "4.5in-dense+4.5in-ifb23":
        return LiningSpec(
            name="walls",
            faces=("all",),
            z_from=_exact_band(0.0),
            z_to=_exact_band(1.0),
            total_thickness=_exact_band(0.2286),
            layers=(
                LayerSpec(
                    material="firebrick-medium-duty-smithfield",
                    library="firebrick-medium-duty-smithfield",
                    mix=None,
                    thickness=_exact_band(0.1143),
                    role=None,
                    bonded=None,
                ),
                LayerSpec(
                    material="ifb-k23",
                    library="ifb-k23",
                    mix=None,
                    thickness=_exact_band(0.1143),
                    role=None,
                    bonded=None,
                ),
            ),
            backing_by=None,
            backing_part=None,
        )
    spec_map = {
        "4.5in-ifb-k23": ("ifb-k23", 0.1143),
        "9.0in-ifb-k26": ("ifb-k26", 0.2286),
        "4.5in-dense-smithfield": ("firebrick-medium-duty-smithfield", 0.1143),
    }
    mat_id, th_m = spec_map[lining_key]
    return _solid_lining("walls", ("all",), mat_id, th_m)


def _wave55a_target_worker(lining_key: str) -> list[dict[str, Any]]:
    wall_lin = _wave55_build_lining(lining_key)
    hot_mat = "firebrick-medium-duty-smithfield" if "dense" in lining_key else "ifb-k23"
    floor_lin = _solid_lining("floor", ("floor",), hot_mat, 0.1143)
    roof_lin = _solid_lining("roof", ("roof",), wall_lin.layers[0].material, 0.1524)
    ch = ChamberSpec(
        name="chamber",
        plan="rectangle",
        length=_exact_band(0.8),
        width=_exact_band(0.8),
        diameter=None,
        sides=None,
        x_from=_exact_band(0.0),
        x_centre=_exact_band(0.4),
        y_centre=_exact_band(0.0),
        z_floor=_exact_band(0.0),
        z_top=_exact_band(1.0),
        stations=(),
        floor_surface="flat",
        floor_thickness=_exact_band(0.1143),
        floor_below=("ground",),
        walls=(wall_lin,),
        within=(),
        holds="ware",
        volume=None,
        floor_lining=floor_lin,
    )
    rf = RoofSpec(
        name="roof",
        over=("chamber",),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=_exact_band(1.0),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lin,),
        crosses=None,
    )
    openings_sp = (
        _open_spec(
            "burner-ports",
            "burner-port",
            "chamber",
            "front",
            ("outside", "chamber"),
            width=0.075,
            height=0.075,
            count=2.0,
            z_foot=0.10,
        ),
        _open_spec(
            "exit-flue",
            "exit-flue",
            "chamber",
            "back",
            ("chamber", "chimney"),
            width=0.18,
            height=0.18,
            count=1.0,
            z_foot=0.05,
        ),
    )
    chim_sp = ChimneySpec(
        "chimney",
        "chamber",
        None,
        "beside",
        "uniform",
        _exact_band(0.0),
        _exact_band(3.5),
        _exact_band(3.5),
        (
            ChimneySectionSpec(
                "foot",
                None,
                "rectangle",
                _exact_band(0.22),
                _exact_band(0.22),
                None,
                None,
                _exact_band(1.0),
            ),
        ),
        (),
    )
    sp = KilnSpec(
        id=f"target-{lining_key}",
        name="Inverse Target Kiln",
        mode="user",
        climb=None,
        chambers=(ch,),
        roofs=(rf,),
        walls=(),
        fireboxes=(),
        openings=openings_sp,
        bag_walls=(),
        flues=(),
        chimneys=(chim_sp,),
        dampers=(),
        restraints=(),
        fuels=(FuelSpec("propane", "propane", (), None, None, None, "gas"),),
        burners=(
            BurnersSpec(
                "main",
                "chamber",
                "venturi",
                _exact_band(2.0),
                _exact_band(25_000.0),
                None,
                (),
                "propane",
                None,
            ),
        ),
        elements=(),
        oil_drips=(),
        firing=FiringSpec(
            ("down",),
            None,
            _exact_band(36_000.0),
            None,
            (TargetSpec("cone10", "chamber", "10", _exact_band(1558.15), True),),
            (),
            (),
            (),
        ),
        missing=(),
    )
    st_load = V2HeatLoad(35.0, (-0.25, -0.25, 0.10), (0.25, 0.25, 0.80), 0.80, "ware")
    model = heat_model_from_spec(sp, st_load, n_rays=800)
    vol_ft3 = (0.8 * 0.8 * 1.0) / FT3_M3
    out: list[dict[str, Any]] = []
    for t_h in (4.0, 6.0, 8.0, 12.0, 16.0):
        try:
            tgt = v2_target.input_for(
                model, 1558.15, t_h * 3600.0, guess=0.0012, most=16.0, tol=0.005
            )
        except v2_target.TargetError as exc:
            out.append(
                {
                    "lining": lining_key,
                    "target_h": t_h,
                    "status": "unreachable",
                    "error": str(exc)[:140],
                    "fuel_kg_s": None,
                    "net_power_kW": None,
                    "specific_btu_hr_ft3": None,
                    "total_fuel_kg": None,
                    "brent_firings": None,
                }
            )
            continue
        net_kw = float(tgt.fuel) * float(model.products.net_heat) / 1000.0
        out.append(
            {
                "lining": lining_key,
                "target_h": t_h,
                "status": "ok",
                "error": None,
                "fuel_kg_s": round(float(tgt.fuel), 6),
                "net_power_kW": round(net_kw, 2),
                "specific_btu_hr_ft3": round((net_kw * 1000.0 / BTU_HR) / vol_ft3, 0),
                "total_fuel_kg": round(float(tgt.fuel) * t_h * 3600.0, 2),
                "brent_firings": int(tgt.firings),
            }
        )
    return out


def _wave55b_setting_worker(path_str: str) -> list[dict[str, Any]]:
    p = Path(path_str)
    sp = load_spec(p)
    if len(sp.chambers) != 1:
        return []
    try:
        gs = geometry_summary_from_spec(sp)
        ch_vol = float(gs.volume)
    except Exception:
        return []
    if not math.isfinite(ch_vol) or ch_vol <= 0.0:
        return []
    out: list[dict[str, Any]] = []
    ends: tuple[Literal["least", "nominal", "most"], ...] = ("least", "nominal", "most")
    for end_v in ends:
        try:
            ld = v2_setting.load_from_spec(sp, end=end_v)
        except Exception:
            continue
        box_vol = float((ld.hi[0] - ld.lo[0]) * (ld.hi[1] - ld.lo[1]) * (ld.hi[2] - ld.lo[2]))
        out.append(
            {
                "file_stem": p.stem,
                "kiln_id": sp.id,
                "end": end_v,
                "chamber_vol_m3": round(ch_vol, 4),
                "setting_box_vol_m3": round(box_vol, 4),
                "util_pct": round(100.0 * box_vol / max(ch_vol, 1e-9), 2),
                "mass_kg": round(float(ld.mass), 2),
                "emissivity": round(float(ld.emissivity), 3),
            }
        )
    return out


def _plot_wave55(
    tgt_rows: list[dict[str, Any]],
    env_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    linings = (
        ("9.0in-ifb-k26", "#059669", "o", "9.0 in IFB K26"),
        ("4.5in-ifb-k23", "#0284c7", "s", "4.5 in IFB K23"),
        ("4.5in-dense+4.5in-ifb23", "#d97706", "^", "4.5 in Dense + 4.5 in IFB"),
        ("4.5in-dense-smithfield", "#dc2626", "D", "4.5 in Dense Brick"),
    )
    for key, col, mk, lbl in linings:
        sub = sorted(
            [r for r in tgt_rows if r["lining"] == key and r["status"] == "ok"],
            key=lambda r: float(r["target_h"]),
        )
        xs = [float(r["target_h"]) for r in sub]
        pws = [float(r["net_power_kW"]) for r in sub]
        kgs = [float(r["total_fuel_kg"]) for r in sub]
        ax1.plot(xs, pws, color=col, marker=mk, lw=2.1, label=lbl)
        ax2.plot(xs, kgs, color=col, marker=mk, lw=2.1, label=lbl)

    ax1.set_xlabel("Target Cone 10 Firing Time (h)")
    ax1.set_ylabel("Required Steady Net Burner Power (kW)")
    ax1.set_title(
        "55A-Left: Brent-around-IDA Inverse Power Target\n(0.64 m3 Downdraft Propane, Cone 10)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.6, loc="upper right", framealpha=0.92)

    ax2.set_xlabel("Target Cone 10 Firing Time (h)")
    ax2.set_ylabel("Total Propane Burned to Cone 10 (kg)")
    ax2.set_title(
        "55A-Right: Storage + Losses Time-Fuel Tradeoff\n(Faster Firing Beats Steady Heat Soak)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.6, loc="upper left", framealpha=0.92)

    nom = [r for r in env_rows if r["end"] == "nominal" and float(r["chamber_vol_m3"]) <= 20.0]
    lst = {r["file_stem"]: float(r["mass_kg"]) for r in env_rows if r["end"] == "least"}
    mst = {r["file_stem"]: float(r["mass_kg"]) for r in env_rows if r["end"] == "most"}
    xs3 = [float(r["chamber_vol_m3"]) for r in nom]
    ys3 = [float(r["util_pct"]) for r in nom]
    ms3 = [float(r["mass_kg"]) for r in nom]
    sc = ax3.scatter(xs3, ys3, c=np.log10(np.maximum(ms3, 1.0)), cmap="viridis", s=54, alpha=0.88)
    cbar = fig.colorbar(sc, ax=ax3, shrink=0.86)
    cbar.set_label("log10(Nominal Setting Mass kg)", fontsize=8.0)
    med_u = float(np.median(ys3)) if ys3 else 0.0
    ax3.axhline(med_u, ls="--", lw=1.2, color="#dc2626", label=f"Median util = {med_u:.1f}%")
    ax3.set_xscale("log")
    ax3.set_ylim(0.0, 102.0)
    ax3.set_xlabel("Single-Chamber Volume (m3, log scale)")
    ax3.set_ylabel("Sourced Clearance Stacking Utilization (%)")
    ax3.set_title(
        f"55B: Archive Setting Clearance Envelopes ({len(nom)} Kilns)\n"
        f"(Least/Most Mass Span Across {len(lst)}->{len(mst)} Fits)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.6, loc="lower right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave55_inverse_fuel_target_and_setting_envelopes.png", dpi=160)
    plt.close(fig)


def run_wave55() -> int:
    """Solve exact inverse Cone-10 fuel targets and audit sourced setting envelopes."""
    linings = (
        "9.0in-ifb-k26",
        "4.5in-ifb-k23",
        "4.5in-dense+4.5in-ifb23",
        "4.5in-dense-smithfield",
    )
    tgt_rows: list[dict[str, Any]] = []
    print("Wave 55A: running 20 Brent-around-IDA fuel targets across 4 workers...", flush=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        for chunk in pool.map(_wave55a_target_worker, linings):
            tgt_rows.extend(chunk)

    yaml_paths = [str(p) for p in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))]
    env_rows: list[dict[str, Any]] = []
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    print(f"Wave 55B: auditing setting envelopes on {len(yaml_paths)} archive specs...", flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for chunk in pool.map(_wave55b_setting_worker, yaml_paths):
            env_rows.extend(chunk)

    _write_table(tgt_rows, "wave55_inverse_fuel_target")
    _write_table(env_rows, "wave55_setting_envelopes")
    _plot_wave55(tgt_rows, env_rows)
    _write_design_rules()

    lines = [
        "## Wave 55 — Exact Inverse Fuel Targeting (`v2.heat.target`)"
        " & Sourced Setting Envelopes (`v2.heat.setting`)",
        "",
        f"- **Evaluated:** {len(tgt_rows)} Brent-around-IDA Cone 10 inverse targets +"
        f" {len(env_rows)} single-chamber archive setting envelopes.",
        "",
        "### 55A — Cone 10 Steady Burner Rate & Total Fuel vs Firing Time",
        "",
        "| Lining | Target (h) | Status | Fuel (kg/s) | Net Power (kW)"
        " | Rate (BTU/hr/ft3) | Total Fuel (kg) |",
        "|---|---:|---|---:|---:|---:|---:|",
    ]
    for r in tgt_rows:
        lines.append(
            f"| `{r['lining']}` | {r['target_h']:.1f} | {r['status']} | {r['fuel_kg_s']}"
            f" | {r['net_power_kW']} | {r['specific_btu_hr_ft3']} | {r['total_fuel_kg']} |"
        )
    _append_summary("<!-- START:WAVE55 -->", "\n".join(lines))
    print(f"Wave 55 complete: {len(tgt_rows)} targets + {len(env_rows)} envelopes -> {OUT_DIR}")
    return 0


def _wave56_synth_worker(args: tuple[str, str, str, float, str]) -> dict[str, Any]:
    kernel_lbl, fuel_k, draft_k, vol_l, cone_s = args
    brief = KilnDesignBrief(
        ware_volume_l=vol_l,
        target_cone=cone_s,
        fuel_kind=fuel_k,  # type: ignore[arg-type]
        draft_kind=draft_k,  # type: ignore[arg-type]
        atmosphere="oxidation" if fuel_k == "electric" else "reduction",
        name=f"Synth {kernel_lbl} {int(vol_l)}L",
    )
    res = synthesize_resolved(brief, tolerance_mm=6.0)
    kiln = build.loads(res.yaml_text, label=brief.name)
    th = evaluate_loaded_kiln(f"synth-{kernel_lbl}-{int(vol_l)}l", kiln)
    vols_kind = res.detail.get("volumes_by_kind_m3", {})
    brick_vol_l = (
        sum(
            float(v)
            for k, v in vols_kind.items()
            if k not in ("frame", "steel", "hardware", "burner", "shelf", "ware")
        )
        * 1000.0
    )
    tot_vol_l = float(res.detail["total_volume_m3"]) * 1000.0
    return {
        "kernel": kernel_lbl,
        "resolved_kind": res.kind,
        "ware_volume_l": vol_l,
        "target_cone": cone_s,
        "part_count": int(res.detail["part_count"]),
        "total_volume_L": round(tot_vol_l, 2),
        "brick_volume_L": round(brick_vol_l, 2),
        "solid_per_ware_ratio": round(tot_vol_l / max(vol_l, 1e-6), 3),
        "svg_kb": round(len(res.sheet_svg) / 1024.0, 1),
        "status": th.get("status"),
        "error": th.get("error"),
        "time_to_target_h": th.get("time_to_target_h"),
        "gross_energy_MJ": th.get("gross_energy_MJ"),
        "specific_energy_MJ_ft3": th.get("specific_energy_MJ_ft3"),
        "ware_efficiency_pct": th.get("ware_efficiency_pct"),
        "peak_skin_C": th.get("peak_skin_C"),
        "steady_loss_W": th.get("steady_loss_W"),
    }


def _plot_wave56(rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    styles = (
        ("box-electric", "#2563eb", "o", "Box Electric"),
        ("catenary", "#db2777", "s", "Catenary Propane"),
        ("groundhog", "#7c3aed", "^", "Groundhog Wood"),
        ("crossdraft", "#dc2626", "D", "Crossdraft Propane"),
    )
    ax1_r = ax1.twinx()
    for kern, col, mk, lbl in styles:
        sub = sorted(
            [r for r in rows if r["kernel"] == kern],
            key=lambda r: float(r["ware_volume_l"]),
        )
        xs = [float(r["ware_volume_l"]) for r in sub]
        parts = [float(r["part_count"]) for r in sub]
        ratios = [float(r["solid_per_ware_ratio"]) for r in sub]
        effs = [float(r["ware_efficiency_pct"] or 0.0) for r in sub]
        ths = [float(r["time_to_target_h"] or 0.0) for r in sub]
        sks = [float(r["peak_skin_C"] or 0.0) for r in sub]

        ax1.plot(xs, parts, color=col, marker=mk, lw=2.1, label=f"{lbl} (parts)")
        ax1_r.plot(xs, ratios, color=col, marker=mk, ls="--", lw=1.4, alpha=0.75)
        ax2.plot(xs, effs, color=col, marker=mk, lw=2.1, label=lbl)
        ax3.plot(ths, sks, color=col, marker=mk, lw=2.1, label=lbl)
        for row in sub:
            vol_v = int(row["ware_volume_l"])
            if kern == "groundhog" and vol_v == 180:
                xyoff = (6, -10)
            elif kern == "groundhog" and vol_v == 900:
                xyoff = (-24, 6)
            else:
                xyoff = (5, 4)
            ax3.annotate(
                f"{vol_v}L",
                (float(row["time_to_target_h"] or 0.0), float(row["peak_skin_C"] or 0.0)),
                xytext=xyoff,
                textcoords="offset points",
                fontsize=7.3,
                color=col,
            )

    ax1.set_xlabel("Design Brief Ware Volume (L)")
    ax1.set_ylabel("OpenCascade Solid Part Count (solid line)")
    ax1_r.set_ylabel("Total Solid Volume / Ware Volume (dashed, L/L)")
    ax1_r.set_ylim(0.0, 26.5)
    ax1.set_title(
        "56A: Design 3 Brick-by-Brick CAD Complexity\n(Zero-Overlap B-Rep Assembly Scaling)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.4, loc="center right", framealpha=0.92)

    ax2.set_xlabel("Design Brief Ware Volume (L)")
    ax2.set_ylabel("Transient Ware + Shelf Efficiency (%)")
    ax2.set_title("56B: Thermal Efficiency vs Studio Size\n(Square-Cube Surface Drop Across Scale)")
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.5, loc="upper left", framealpha=0.92)

    ax3.set_xlabel("Transient Firing Duration to Target (h)")
    ax3.set_ylabel("Peak Exterior Skin Temperature (C)")
    ax3.set_title(
        "56C: Firing Speed vs Exterior Skin Heat\n(180 L / 450 L / 900 L Synthesized Kilns)"
    )
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.5, loc="upper left", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave56_resolved_cad_synthesis_scaling.png", dpi=160)
    plt.close(fig)


def run_wave56() -> int:
    """Synthesize zero-overlap Design 3 OpenCascade kilns across 4 archetypes x 3 scales."""
    jobs: list[tuple[str, str, str, float, str]] = [
        ("box-electric", "electric", "none", 180.0, "6"),
        ("box-electric", "electric", "none", 450.0, "6"),
        ("box-electric", "electric", "none", 900.0, "6"),
        ("catenary", "propane", "catenary", 180.0, "10"),
        ("catenary", "propane", "catenary", 450.0, "10"),
        ("catenary", "propane", "catenary", 900.0, "10"),
        ("groundhog", "wood", "crossdraft", 180.0, "10"),
        ("groundhog", "wood", "crossdraft", 450.0, "10"),
        ("groundhog", "wood", "crossdraft", 900.0, "10"),
        ("crossdraft", "propane", "crossdraft", 180.0, "10"),
        ("crossdraft", "propane", "crossdraft", 450.0, "10"),
        ("crossdraft", "propane", "crossdraft", 900.0, "10"),
    ]
    print(f"Wave 56: synthesizing + thermal-solving {len(jobs)} Design 3 CAD kilns...", flush=True)
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(_wave56_synth_worker, jobs):
            rows.append(row)

    _write_table(rows, "wave56_resolved_cad_synthesis_scaling")
    _plot_wave56(rows)
    _write_design_rules()

    lines = [
        "## Wave 56 — Brick-by-Brick OpenCascade Synthesis & Thermal Scaling (`schema: 3`)",
        "",
        f"- **Evaluated:** {len(rows)} synthesized zero-overlap B-Rep CAD kilns across"
        " 4 archetypes.",
        "",
        "| Kernel | Ware (L) | Cone | Parts | Solid/Ware"
        " | Time (h) | Gross (MJ) | Ware Eff (%) | Peak Skin (C) |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        lines.append(
            f"| `{r['kernel']}` | {r['ware_volume_l']:.0f} | {r['target_cone']}"
            f" | {r['part_count']} | {r['solid_per_ware_ratio']:.2f}x"
            f" | {r['time_to_target_h']} | {r['gross_energy_MJ']}"
            f" | {r['ware_efficiency_pct']}% | {r['peak_skin_C']} |"
        )
    _append_summary("<!-- START:WAVE56 -->", "\n".join(lines))
    print(f"Wave 56 complete: {len(rows)} synthesized CAD+thermal kilns -> {OUT_DIR}")
    return 0


def _wave57_fuels() -> tuple[tuple[str, str, gas_mod.Fuel], ...]:
    return (
        ("natural_gas", "Natural Gas (CH4)", gas_mod.natural_gas()),
        ("propane", "Propane (C3H8)", gas_mod.propane()),
        (
            "wood",
            "Air-Dried Wood (16%)",
            gas_mod.reference_fuel(gas_mod.WOOD_REFERENCE_BAND, "mid"),
        ),
        ("oil", "#2 Diesel Oil", gas_mod.reference_fuel(gas_mod.OIL_REFERENCE_BAND, "mid")),
        ("coal", "Bituminous Coal", gas_mod.reference_fuel(gas_mod.COAL_REFERENCE_BAND, "mid")),
    )


def _plot_wave57(ws_rows: list[dict[str, Any]], rad_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    f_styles = (
        ("natural_gas", "#2563eb", "o", "Natural Gas"),
        ("propane", "#ea580c", "s", "Propane"),
        ("wood", "#16a34a", "^", "Wood (16%)"),
        ("oil", "#7c3aed", "D", "Diesel Oil"),
        ("coal", "#475569", "v", "Bituminous Coal"),
    )
    for fk, col, mk, lbl in f_styles:
        sub_l = sorted(
            [r for r in ws_rows if r["fuel"] == fk and abs(float(r["temp_C"]) - 1285.0) < 1.0],
            key=lambda r: float(r["beam_m"]),
        )
        ax1.plot(
            [float(r["beam_m"]) for r in sub_l],
            [float(r["eps_bordbar"]) for r in sub_l],
            color=col,
            marker=mk,
            lw=2.1,
            label=f"{lbl} (MR={sub_l[0]['mr']:.2f})" if sub_l else lbl,
        )
        sub_t = sorted(
            [
                r
                for r in ws_rows
                if r["fuel"] == fk
                and abs(float(r["beam_m"]) - 1.0) < 1e-4
                and r["rel_diff_pct"] is not None
            ],
            key=lambda r: float(r["temp_C"]),
        )
        if sub_t:
            ax2.plot(
                [float(r["temp_C"]) for r in sub_t],
                [float(r["rel_diff_pct"]) for r in sub_t],
                color=col,
                marker=mk,
                lw=2.1,
                label=lbl,
            )

    ax1.set_xlabel("Chamber Mean Beam Length L (m)")
    ax1.set_ylabel("Total Gas Emissivity eps_g (Bordbar 2014)")
    ax1.set_title("57A-Left: WSGG Gas Emissivity at 1285 C\n(Stoichiometric Cantera H2O+CO2 Mix)")
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.5, loc="upper left", framealpha=0.92)

    ax2.axhline(0.0, ls=":", color="#334155", lw=1.1)
    ax2.set_xlabel("Flue Gas Temperature (C)")
    ax2.set_ylabel("(Dorigon 2013 - Bordbar 2014) / Bordbar (%)")
    ax2.set_title(
        "57A-Right: WSGG Model Discrepancy (L = 1.0 m)\n(Coal MR~0.4 Outside Dorigon Fit)"
    )
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.6, loc="lower right", framealpha=0.92)

    r_styles = (
        ("natural_gas", "#2563eb", "o", "Natural Gas"),
        ("propane", "#ea580c", "s", "Propane"),
        ("wood", "#16a34a", "^", "Wood"),
        ("coal", "#475569", "v", "Coal"),
        ("transparent", "#94a3b8", "x", "Transparent (clear gas)"),
    )
    for fm, col, mk, lbl in r_styles:
        sub = sorted(
            [r for r in rad_rows if r["fuel_mode"] == fm],
            key=lambda r: float(r["eps_wall"]),
        )
        ax3.plot(
            [float(r["eps_wall"]) for r in sub],
            [float(r["q_ware_kW"]) for r in sub],
            color=col,
            marker=mk,
            lw=2.1,
            ls="--" if fm == "transparent" else "-",
            label=lbl,
        )
    ax3.set_xlabel("Refractory Hot-Face Wall Emissivity")
    ax3.set_ylabel("Net Radiative Heat Transfer into Ware (kW)")
    ax3.set_title("57B: 3D Embree Zone Radiative Boost\n(T_gas=1350C, T_wall=1280C, T_ware=1180C)")
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.5, loc="lower right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave57_wsgg_radiation_and_emissivity_boost.png", dpi=160)
    plt.close(fig)


def run_wave57() -> int:
    """Audit WSGG non-grey radiation & 3D Embree zone-method wall emissivity effects."""
    ws_rows: list[dict[str, Any]] = []
    prods: dict[str, tuple[gas_mod.Fuel, gas_mod.Products]] = {}
    for fk, fname, fobj in _wave57_fuels():
        prod = gas_mod.products(fobj, 1.0, 293.15)
        prods[fk] = (fobj, prod)
        for t_c in (600.0, 900.0, 1100.0, 1285.0, 1450.0):
            t_k = t_c + 273.15
            pwc, mr = prod.radiating(t_k)
            wsgg = gasrad_mod.bordbar2014(mr)
            dor = gasrad_mod.dorigon2013(mr) if 0.5 <= mr <= 4.0 else None
            for l_m in (0.25, 0.50, 1.0, 2.0, 4.0):
                eps_b = wsgg.emissivity(t_k, pwc * l_m)
                eps_d = dor.emissivity(t_k, pwc * l_m) if dor is not None else None
                diff_pct = (
                    100.0 * (eps_d - eps_b) / max(eps_b, 1e-12) if eps_d is not None else None
                )
                ws_rows.append(
                    {
                        "fuel": fk,
                        "fuel_name": fname,
                        "temp_C": t_c,
                        "beam_m": l_m,
                        "pwc_atm": round(pwc, 4),
                        "mr": round(mr, 3),
                        "pL_atm_m": round(pwc * l_m, 4),
                        "eps_bordbar": round(eps_b, 5),
                        "eps_dorigon": _round_opt(eps_d, 5),
                        "rel_diff_pct": _round_opt(diff_pct, 2),
                    }
                )

    zones = [
        *_chamber_ray_zones(0.8, 0.8, 1.0),
        v2_rays.box_zone("setting", (-0.25, -0.25, 0.10), (0.25, 0.25, 0.80)),
    ]
    v_free = 0.8 * 0.8 * 1.0 - 0.5 * 0.5 * 0.70
    t_gas_k = 1350.0 + 273.15
    t_wall_k = 1280.0 + 273.15
    t_ware_k = 1180.0 + 273.15
    rad_rows: list[dict[str, Any]] = []
    for fm in ("natural_gas", "propane", "wood", "coal", "transparent"):
        if fm == "transparent":
            wsgg_m: gasrad_mod.WSGG | None = None
            pwc_m = 0.0
            mr_m = 0.0
        else:
            _, prod_m = prods[fm]
            pwc_m, mr_m = prod_m.radiating(t_gas_k)
            wsgg_m = gasrad_mod.bordbar2014(mr_m)
        traced = v2_rays.trace(
            zones,
            (),
            rays=8_000,
            seed=42,
            volume=v_free,
            ks=gasrad_mod.grey_ks(wsgg_m, pwc_m),
        )
        exch = gasrad_mod.exchange_for(traced, wsgg_m, pwc_m)
        i_set = traced.index("setting")
        ware_area = float(traced.areas[i_set])
        temps = np.full(len(traced.areas), t_wall_k, dtype=np.float64)
        temps[i_set] = t_ware_k
        for eps_w in (0.50, 0.65, 0.75, 0.85, 0.92):
            eps_vec = np.full(len(traced.areas), eps_w, dtype=np.float64)
            eps_vec[i_set] = 0.75
            q_vec = exch.net(t_gas_k, temps, eps_vec)
            q_ware_w = float(q_vec[i_set])
            q_walls_w = float(np.sum(q_vec)) - q_ware_w
            q_gas_loss_w = float(np.sum(q_vec))
            rad_rows.append(
                {
                    "fuel_mode": fm,
                    "eps_wall": eps_w,
                    "pwc_atm": round(pwc_m, 4),
                    "mr": round(mr_m, 3),
                    "q_ware_kW": round(q_ware_w / 1000.0, 3),
                    "q_walls_kW": round(q_walls_w / 1000.0, 3),
                    "q_gas_loss_kW": round(q_gas_loss_w / 1000.0, 3),
                    "ware_flux_kW_m2": round((q_ware_w / 1000.0) / max(ware_area, 1e-6), 2),
                }
            )

    _write_table(ws_rows, "wave57_wsgg_emissivity_comparison")
    _write_table(rad_rows, "wave57_zone_radiation_and_coatings")
    _plot_wave57(ws_rows, rad_rows)
    _write_design_rules()

    lines = [
        "## Wave 57 — WSGG Non-Grey Gas Radiation (`v2.heat.gasrad`)"
        " & Wall Coating Boost (`v2.heat.rays`)",
        "",
        f"- **Evaluated:** {len(ws_rows)} Bordbar/Dorigon WSGG states +"
        f" {len(rad_rows)} 3D Embree Hottel zone-method coating solves.",
        "",
        "### 57B — Ware Radiative Flux Across Wall Emissivity & Atmosphere",
        "",
        "| Atmosphere | Wall eps | Gas pwc (atm) | Ware q (kW)"
        " | Ware Flux (kW/m2) | Gas Net (kW) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in rad_rows:
        if float(r["eps_wall"]) in (0.50, 0.75, 0.92):
            lines.append(
                f"| `{r['fuel_mode']}` | {r['eps_wall']:.2f} | {r['pwc_atm']:.3f}"
                f" | {r['q_ware_kW']:.2f} | {r['ware_flux_kW_m2']:.2f}"
                f" | {r['q_gas_loss_kW']:.2f} |"
            )
    _append_summary("<!-- START:WAVE57 -->", "\n".join(lines))
    print(f"Wave 57 complete: {len(ws_rows)} wsgg + {len(rad_rows)} zone rad -> {OUT_DIR}")
    return 0


def _wave58b_sheet_worker(path_str: str) -> dict[str, Any]:
    p = Path(path_str)
    sp = load_spec(p)
    try:
        rep = design_spec(sp, run_firing=False, resolve=True)
        sheets = check_sheets_from_report(sp, rep)
    except Exception as exc:
        return {"file_stem": p.stem, "kiln_id": sp.id, "error": str(exc)[:180], "sheets": []}
    rows: list[dict[str, Any]] = []
    for sh in sheets:
        sid = str(sh.get("id") or "")
        if "hot-face" in sid or "service" in sid:
            cat = "hot-face"
        elif "arch" in sid:
            cat = "arch-proportion"
        elif "foundation" in sid or "slab" in sid:
            cat = "foundation-slab"
        elif "hybrid" in sid:
            cat = "hybrid-elements"
        else:
            cat = "other"
        rows.append(
            {
                "file_stem": p.stem,
                "kiln_id": sp.id,
                "sheet_id": sid,
                "category": cat,
                "title": str(sh.get("title") or ""),
                "status": str(sh.get("status") or "pass"),
                "solve": sh.get("solve"),
            }
        )
    return {"file_stem": p.stem, "kiln_id": sp.id, "error": None, "sheets": rows}


def _plot_wave58(cat_rows: list[dict[str, Any]], cs_summary: dict[str, Any]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 58A-Left: Catenary minimum thrust vs H/S across spans (9.0 in dense ring)
    for sp_m, col, mk in ((1.0, "#0284c7", "o"), (1.5, "#16a34a", "s"), (2.0, "#dc2626", "^")):
        sub = sorted(
            [
                r
                for r in cat_rows
                if abs(float(r["span_m"]) - sp_m) < 1e-4
                and abs(float(r["thick_m"]) - 0.2286) < 1e-4
                and r.get("h_min_kN_m") is not None
            ],
            key=lambda r: float(r["hs_ratio"]),
        )
        ax1.plot(
            [float(r["hs_ratio"]) for r in sub],
            [float(r["h_min_kN_m"]) for r in sub],
            color=col,
            marker=mk,
            lw=2.1,
            label=f"Span = {sp_m:.1f} m (9 in dense)",
        )
    ax1.axvspan(0.85, 1.05, color="#fef3c7", alpha=0.55, label="Olsen H/S 0.85..1.05 window")
    ax1.set_xlabel("Catenary Height-to-Span Ratio (H / S)")
    ax1.set_ylabel("Heyman Minimum Springline Thrust (kN/m)")
    ax1.set_title(
        "58A-Left: Catenary Springline Thrust vs H/S\n(40-Voussoir Rigid-Block LP, mu=0.6)"
    )
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.5, loc="upper right", framealpha=0.92)

    # 58A-Right: P/A thermal loss proxy vs springline thrust Pareto (span = 1.5 m)
    for th_m, col, mk, lbl in (
        (0.1143, "#0284c7", "o", "4.5 in dense (114 mm)"),
        (0.2286, "#dc2626", "s", "9.0 in dense (229 mm)"),
    ):
        sub = sorted(
            [
                r
                for r in cat_rows
                if abs(float(r["span_m"]) - 1.5) < 1e-4
                and abs(float(r["thick_m"]) - th_m) < 1e-4
                and r.get("h_min_kN_m") is not None
            ],
            key=lambda r: float(r["hs_ratio"]),
        )
        xs = [float(r["h_min_kN_m"]) for r in sub]
        ys = [float(r["perimeter_to_area_m_inv"]) for r in sub]
        ax2.plot(xs, ys, color=col, marker=mk, lw=2.1, label=lbl)
        if abs(th_m - 0.2286) < 1e-4:
            for r in sub:
                hs = float(r["hs_ratio"])
                if hs in (0.60, 0.85, 1.05, 1.35):
                    ax2.annotate(
                        f"H/S={hs:.2f}",
                        (float(r["h_min_kN_m"]), float(r["perimeter_to_area_m_inv"])),
                        xytext=(-44, -2) if hs == 0.60 else (6, 4),
                        textcoords="offset points",
                        fontsize=7.2,
                        color=col,
                    )
    ax2.set_xlabel("Minimum Springline Thrust (kN/m, span=1.5 m)")
    ax2.set_ylabel("Cavity Perimeter / Area Ratio P/A (1/m)")
    ax2.set_title("58A-Right: Catenary Structural-Thermal Pareto\n(Olsen H/S=0.85-1.05 Knee)")
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.6, loc="lower right", framealpha=0.92)

    # 58B: Archive ADR 0013 check-sheet outcomes
    cats = ["hot-face", "arch-proportion", "foundation-slab", "hybrid-elements"]
    by_c: dict[str, dict[str, int]] = cs_summary.get("by_category", {})
    y_c = np.arange(len(cats))
    p_v = np.array([int(by_c.get(c, {}).get("pass", 0)) for c in cats])
    w_v = np.array([int(by_c.get(c, {}).get("warning", 0)) for c in cats])
    e_v = np.array([int(by_c.get(c, {}).get("error", 0)) for c in cats])
    ax3.barh(y_c, p_v, color="#16a34a", label="pass", height=0.58)
    ax3.barh(y_c, w_v, left=p_v, color="#f59e0b", label="warning", height=0.58)
    ax3.barh(y_c, e_v, left=p_v + w_v, color="#dc2626", label="error", height=0.58)
    tots = p_v + w_v + e_v
    ax3.set_yticks(y_c)
    ax3.set_yticklabels(cats, fontsize=8.2)
    max_t = max(float(np.max(tots, initial=10)), 10.0)
    ax3.set_xlim(0.0, max_t * 1.24)
    for idx, tot in enumerate(tots):
        ax3.text(
            int(tot) + 0.02 * max_t,
            idx,
            f"{int(p_v[idx])}/{int(tot)} pass",
            va="center",
            fontsize=7.6,
            color="#1e293b",
        )
    ax3.set_xlabel("ADR 0013 Check Count Across Archive")
    ax3.set_title(
        f"58B: {cs_summary.get('kilns_evaluated', 0)}-Kiln Evaluable Check-Sheet Audit\n"
        f"({cs_summary.get('total_sheets', 0)} Verified Symbolic Checks)"
    )
    ax3.grid(axis="x", alpha=0.28)
    ax3.legend(fontsize=7.6, loc="lower right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave58_catenary_pareto_and_check_sheets.png", dpi=160)
    plt.close(fig)


def run_wave58() -> int:
    """Audit catenary arch Pareto & full 85-kiln ADR 0013 evaluable check sheets."""
    cat_rows: list[dict[str, Any]] = []
    for sp_m in (1.0, 1.5, 2.0):
        for th_m in (0.1143, 0.2286):
            for hs in (0.60, 0.75, 0.85, 0.95, 1.05, 1.20, 1.35):
                h_m = sp_m * hs
                curve = CatenaryCurve(sp_m, h_m)
                inner_arc = float(curve.arc_length)
                outer_arc = float(curve.length(th_m))
                area_m2 = float(curve.area)
                p_over_a = (inner_arc + sp_m) / max(area_m2, 1e-9)
                sec = statics_arch.catenary_ring(sp_m, h_m, th_m, 2100.0, 1.0, 40)
                prob = statics_rigid.Problem(sec, (0.6,) * len(sec.joints))
                cost = statics_rigid.force_on(
                    statics_rigid.assemble(prob), sec, statics_arch.SUPPORT, 0, outward=True
                )
                sol_min = statics_rigid.solve(prob, cost, 1)
                sol_max = statics_rigid.solve(prob, cost, -1)
                opt = statics_rigid.Status.OPTIMAL
                h_min = (
                    round(float(sol_min.value) / 2000.0, 4)
                    if sol_min.status is opt and math.isfinite(sol_min.value)
                    else None
                )
                h_max = (
                    round(float(sol_max.value) / 2000.0, 4)
                    if sol_max.status is opt and math.isfinite(sol_max.value)
                    else None
                )
                cat_rows.append(
                    {
                        "span_m": sp_m,
                        "thick_m": th_m,
                        "hs_ratio": hs,
                        "height_m": round(h_m, 3),
                        "a_param_m": round(float(curve.a), 4),
                        "inner_arc_m": round(inner_arc, 3),
                        "outer_arc_m": round(outer_arc, 3),
                        "area_m2": round(area_m2, 4),
                        "ring_brick_area_m2": round(0.5 * (inner_arc + outer_arc) * th_m, 4),
                        "perimeter_to_area_m_inv": round(p_over_a, 3),
                        "stands": sol_min.status is opt,
                        "h_min_kN_m": h_min,
                        "h_max_kN_m": h_max,
                    }
                )

    yaml_paths = [str(p) for p in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))]
    workers = max(1, min(4, (os.cpu_count() or 2) // 2))
    print(
        f"Wave 58B: auditing ADR 0013 check sheets on {len(yaml_paths)} archive specs...",
        flush=True,
    )
    sheet_rows: list[dict[str, Any]] = []
    by_category: dict[str, dict[str, int]] = {}
    status_totals: dict[str, int] = {}
    kilns_ok = 0
    errors: list[dict[str, str]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(_wave58b_sheet_worker, yaml_paths):
            if res["error"] is not None:
                errors.append({"file_stem": res["file_stem"], "error": res["error"]})
                continue
            kilns_ok += 1
            for row in res["sheets"]:
                cat = str(row["category"])
                st = str(row["status"])
                status_totals[st] = status_totals.get(st, 0) + 1
                by_category.setdefault(cat, {})[st] = by_category.setdefault(cat, {}).get(st, 0) + 1
                sheet_rows.append(row)

    cs_summary: dict[str, Any] = {
        "kilns_evaluated": kilns_ok,
        "errors": errors,
        "total_sheets": len(sheet_rows),
        "status_totals": status_totals,
        "by_category": by_category,
    }
    _write_table(cat_rows, "wave58_catenary_pareto")
    _write_table(sheet_rows, "wave58_archive_check_sheets")
    (OUT_DIR / "wave58_check_sheets_summary.json").write_text(
        json.dumps(cs_summary, indent=2),
        encoding="utf-8",
    )
    _plot_wave58(cat_rows, cs_summary)
    _write_design_rules()

    lines = [
        "## Wave 58 — Catenary Arch Pareto (`statics_arch.catenary_ring`)"
        " & 85-Kiln ADR 0013 Check Sheets",
        "",
        f"- **Evaluated:** {len(cat_rows)} exact 40-voussoir catenary LP solves +"
        f" {kilns_ok} archive specs ({len(sheet_rows)} sheets, {len(errors)} errors).",
        "",
        "### 58A — Catenary Arch Aspect Ratio (Span = 1.5 m, 9 in Dense Ring)",
        "",
        "| H/S | Height (m) | Inner Arc (m) | Area (m2) | P/A (1/m) | H_min (kN/m) | Stands |",
        "|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in cat_rows:
        if abs(float(r["span_m"]) - 1.5) < 1e-4 and abs(float(r["thick_m"]) - 0.2286) < 1e-4:
            lines.append(
                f"| {r['hs_ratio']:.2f} | {r['height_m']:.3f} | {r['inner_arc_m']:.3f}"
                f" | {r['area_m2']:.3f} | {r['perimeter_to_area_m_inv']:.2f}"
                f" | {r['h_min_kN_m']} | {r['stands']} |"
            )
    _append_summary("<!-- START:WAVE58 -->", "\n".join(lines))
    print(
        f"Wave 58 complete: {len(cat_rows)} catenary + {kilns_ok} check-sheet kilns"
        f" ({len(sheet_rows)} sheets) -> {OUT_DIR}"
    )
    return 0


def _plot_wave59(ch_rows: list[dict[str, Any]], psr_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    c_styles = (
        ("4.5in-ifb-k23", "#0284c7", "4.5 in IFB K23"),
        ("4.5in-dense", "#ea580c", "4.5 in Dense Firebrick"),
        ("9.0in-dense", "#dc2626", "9.0 in Dense Firebrick"),
        ("4.5in-dense-shared", "#16a34a", "4.5 in Dense (0.25x1.5m shared)"),
    )
    for cid, col, lbl in c_styles:
        sub = sorted(
            [r for r in ch_rows if r["chimney_id"] == cid],
            key=lambda r: float(r["time_h"]),
        )
        ts = [float(r["time_h"]) for r in sub]
        lw = [float(r["lift_warm_Pa"]) for r in sub]
        ls_pa = [float(r["lift_settled_Pa"]) for r in sub]
        defs = [float(r["draft_deficit_pct"]) for r in sub]
        ax1.plot(ts, lw, color=col, lw=2.1, label=lbl)
        if cid == "9.0in-dense":
            ax1.plot(ts, ls_pa, color=col, ls="--", lw=1.4, label="Settled steady limit")
        ax2.plot(ts, defs, color=col, lw=2.1, label=lbl)

    ax1.set_xlabel("Firing Elapsed Time (h, Ramp 200->1150 C)")
    ax1.set_ylabel("Chimney Stack Buoyancy Pull (Pa, 4.0 m Flue)")
    ax1.set_title("59A-Left: Cold-Start Chimney Warming Pull\n(Solid=Transient, Dashed=Steady)")
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.4, loc="upper left", framealpha=0.92)

    ax2.set_xlabel("Firing Elapsed Time (h, Ramp 200->1150 C)")
    ax2.set_ylabel("Buoyancy Deficit Below Settled Chimney (%)")
    ax2.set_title("59A-Right: Cold-Brick Flue Cooling Penalty\n(IFB vs Dense Wall Thermal Inertia)")
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.4, loc="upper right", framealpha=0.92)

    # 59B: GRI-Mech 3.0 PSR wood volatile burnout vs lambda
    for tm_c, rg, col, ls, mk, lbl in (
        (950.0, "fast-draft", "#dc2626", "--", "o", "950C fast (0.15+0.60s) burned"),
        (950.0, "slow-draft", "#ea580c", "-", "s", "950C slow (0.35+1.20s) burned"),
        (1100.0, "fast-draft", "#0284c7", "--", "^", "1100C fast burned"),
        (1100.0, "slow-draft", "#16a34a", "-", "D", "1100C slow burned"),
    ):
        sub = sorted(
            [r for r in psr_rows if abs(float(r["t_mix_C"]) - tm_c) < 1.0 and r["regime"] == rg],
            key=lambda r: float(r["lam"]),
        )
        xs = [float(r["lam"]) for r in sub]
        ys = [100.0 * (float(r["f_fb"]) + float(r["f_ch"])) for r in sub]
        ax3.plot(xs, ys, color=col, ls=ls, marker=mk, lw=2.1, label=lbl)
    ax3.axvline(1.0, ls=":", color="#475569", lw=1.1)
    ax3.set_ylim(55.0, 102.0)
    ax3.set_xlabel("Air-Fuel Equivalence Ratio lambda")
    ax3.set_ylabel("Total Wood-Volatile Burnout f_fb + f_ch (%)")
    ax3.set_title("59B: Cantera GRI-3.0 PSR Chain Burnout\n(Firebox + Secondary Flame Completion)")
    ax3.grid(alpha=0.28)
    ax3.legend(fontsize=7.4, loc="lower right", framealpha=0.92)

    fig.savefig(PLOTS_DIR / "wave59_chimney_warming_and_psr_burnout.png", dpi=160)
    plt.close(fig)


def run_wave59() -> int:
    """Evaluate transient cold-start chimney warming & Cantera GRI-3.0 PSR volatile burnout."""
    import cantera as ct  # pyright: ignore[reportMissingTypeStubs]

    wood_fuel = gas_mod.reference_fuel(gas_mod.WOOD_REFERENCE_BAND, "mid")
    prod = gas_mod.products(wood_fuel, 1.2, 293.15)
    t_amb_k = 293.15
    rho_amb = float(prod.props(t_amb_k)[0])
    dt = 300.0
    flow = 0.08

    configs = (
        ("4.5in-ifb-k23", "ifb-k23", 0.1143, 0.0, 0.0),
        ("4.5in-dense", "firebrick-medium-duty-smithfield", 0.1143, 0.0, 0.0),
        ("9.0in-dense", "firebrick-medium-duty-smithfield", 0.2286, 0.0, 0.0),
        ("4.5in-dense-shared", "firebrick-medium-duty-smithfield", 0.1143, 0.25, 1.5),
    )
    ch_rows: list[dict[str, Any]] = []
    for cid, mat_id, th_m, sh_m, sh_to in configs:
        st = chimney.Stack(
            height=4.0,
            width=0.25,
            depth=0.25,
            material=library.material(mat_id),
            thickness=th_m,
            emissivity=0.90,
            shared=sh_m,
            shared_to=sh_to,
            pieces=8,
        )
        warm = chimney.Warming(st, t_amb_k)
        settled = chimney.Settled(st, t_amb_k)
        for step in range(1, 73):
            t_in_c = 200.0 + (1150.0 - 200.0) * (step / 72.0)
            t_in_k = t_in_c + 273.15
            warm.prepare(dt)
            rw = warm.rise(prod, flow, t_in_k)
            warm.commit(rw)
            rs = settled.rise(prod, flow, t_in_k)
            lift_w = 9.80665 * sum((rho_amb - float(prod.props(tg)[0])) * st.piece for tg in rw.gas)
            lift_s = 9.80665 * sum((rho_amb - float(prod.props(tg)[0])) * st.piece for tg in rs.gas)
            def_pct = 100.0 * (1.0 - lift_w / max(lift_s, 1e-6)) if lift_s > 0.0 else 0.0
            ch_rows.append(
                {
                    "chimney_id": cid,
                    "step": step,
                    "time_h": round(step * dt / 3600.0, 3),
                    "t_in_C": round(t_in_c, 1),
                    "t_mean_warm_C": round(rw.mean - 273.15, 1),
                    "t_exit_warm_C": round(rw.leaving - 273.15, 1),
                    "t_face_mid_C": round(rw.faces[len(rw.faces) // 2] - 273.15, 1),
                    "lift_warm_Pa": round(lift_w, 2),
                    "lift_settled_Pa": round(lift_s, 2),
                    "draft_deficit_pct": round(def_pct, 2),
                    "heat_to_stack_kW": round(rw.given / 1000.0, 2),
                }
            )

    gas_sol = ct.Solution("gri30.yaml")
    psr_rows: list[dict[str, Any]] = []
    for reg, tau_fb, tau_ch in (("fast-draft", 0.15, 0.60), ("slow-draft", 0.35, 1.20)):
        for t_mix_c in (750.0, 850.0, 950.0, 1100.0, 1250.0):
            for lam in (0.75, 0.90, 1.00, 1.15, 1.30):
                pt = cantera_psr.run_psr_chain_point(gas_sol, t_mix_c + 273.15, lam, tau_fb, tau_ch)
                psr_rows.append(
                    {
                        "regime": reg,
                        "t_mix_C": t_mix_c,
                        "lam": lam,
                        "tau_fb_s": tau_fb,
                        "tau_ch_s": tau_ch,
                        "f_fb": round(pt.f_fb, 4),
                        "f_ch": round(pt.f_ch, 4),
                        "f_unburned": round(pt.f_unburned, 4),
                        "t_psr_out_C": round(pt.t_psr_out_k - 273.15, 1),
                        "x_co_pct": round(100.0 * pt.x_co_exit, 3),
                        "x_h2_pct": round(100.0 * pt.x_h2_exit, 3),
                        "x_o2_pct": round(100.0 * pt.x_o2_exit, 3),
                    }
                )

    _write_table(ch_rows, "wave59_chimney_warming")
    _write_table(psr_rows, "wave59_cantera_psr_burnout")
    _plot_wave59(ch_rows, psr_rows)
    _write_design_rules()

    lines = [
        "## Wave 59 — Transient Chimney Warming (`resolved.chimney`)"
        " & GRI-Mech 3.0 PSR Burnout (`v2.heat.cantera_psr`)",
        "",
        f"- **Evaluated:** {len(ch_rows)} transient chimney warming steps +"
        f" {len(psr_rows)} Cantera GRI-Mech 3.0 ReactorNet burnout solves.",
        "",
        "### 59A — Cold-Start Chimney Performance Milestones (1 h & 6 h)",
        "",
        "| Chimney | Time (h) | T_in (C) | T_mean (C) | Warm Pull (Pa)"
        " | Settled Pull (Pa) | Deficit (%) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in ch_rows:
        if r["step"] in (12, 36, 72):
            lines.append(
                f"| `{r['chimney_id']}` | {r['time_h']:.1f} | {r['t_in_C']:.0f}"
                f" | {r['t_mean_warm_C']:.0f} | {r['lift_warm_Pa']:.1f}"
                f" | {r['lift_settled_Pa']:.1f} | {r['draft_deficit_pct']:.1f}% |"
            )
    _append_summary("<!-- START:WAVE59 -->", "\n".join(lines))
    print(f"Wave 59 complete: {len(ch_rows)} chimney + {len(psr_rows)} psr -> {OUT_DIR}")
    return 0


def _cone_trace(rate_c_h: float, t_peak_c: float, hold_min: float) -> tuple[Any, Any]:
    knee_c = max(20.0, t_peak_c - 100.0)
    dt1_h = max(0.0, (knee_c - 20.0) / 120.0)
    dt2_h = max(0.0, (t_peak_c - knee_c) / max(rate_c_h, 1.0))
    t1_s = dt1_h * 3600.0
    t2_s = t1_s + dt2_h * 3600.0
    t3_s = t2_s + max(hold_min, 0.0) * 60.0

    n1 = max(20, int(dt1_h * 60.0))
    n2 = max(30, int(dt2_h * 60.0))
    times_1 = np.linspace(0.0, t1_s, n1, endpoint=False)
    temps_1 = np.linspace(20.0, knee_c, n1, endpoint=False)
    times_2 = np.linspace(t1_s, t2_s, n2 + 1)
    temps_2 = np.linspace(knee_c, t_peak_c, n2 + 1)
    if hold_min > 0.0:
        n3 = max(10, int(hold_min))
        times_3 = np.linspace(t2_s, t3_s, n3 + 1)[1:]
        temps_3 = np.full_like(times_3, t_peak_c)
        ts = np.concatenate([times_1, times_2, times_3])
        tc = np.concatenate([temps_1, temps_2, temps_3])
    else:
        ts = np.concatenate([times_1, times_2])
        tc = np.concatenate([temps_1, temps_2])
    return ts, tc + 273.15


def _plot_wave60(
    soak_rows: list[dict[str, Any]],
    setp_rows: list[dict[str, Any]],
    atlas: dict[str, Any],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.4, 6.2), constrained_layout=True)

    # 60A-Left: Required peak temperature for Cone 10 vs soak time
    for rt, col, mk in (
        (15.0, "#2563eb", "o"),
        (30.0, "#0284c7", "s"),
        (60.0, "#16a34a", "^"),
        (150.0, "#ea580c", "D"),
        (240.0, "#dc2626", "v"),
    ):
        sub = sorted(
            [r for r in setp_rows if abs(float(r["rate_C_h"]) - rt) < 1.0],
            key=lambda r: float(r["hold_min"]),
        )
        ax1.plot(
            [float(r["hold_min"]) for r in sub],
            [float(r["t_peak_cone10_C"]) for r in sub],
            color=col,
            marker=mk,
            lw=2.1,
            label=f"{int(rt)} C/h final ramp",
        )
    ax1.axhline(1285.0, ls=":", color="#475569", lw=1.1)
    ax1.set_xlabel("Final Isothermal Hold Duration (min)")
    ax1.set_ylabel("Peak Controller Temp for Cone 10 Flat (C)")
    ax1.set_title("60A-Left: Orton Cone 10 Soak Equivalence\n(Brent-Solved Arrhenius Kinetics)")
    ax1.grid(alpha=0.28)
    ax1.legend(fontsize=7.4, loc="upper right", framealpha=0.92)

    # 60A-Right: Cone gain vs hold duration at 60 C/h
    for tp, col, mk, lbl in (
        (1222.0, "#0284c7", "o", "1222 C (Cone 6 nom)"),
        (1260.0, "#16a34a", "s", "1260 C (Cone 8 nom)"),
        (1285.0, "#ea580c", "^", "1285 C (Cone 10 nom)"),
        (1305.0, "#dc2626", "D", "1305 C"),
    ):
        sub = sorted(
            [
                r
                for r in soak_rows
                if abs(float(r["rate_C_h"]) - 60.0) < 1.0 and abs(float(r["t_peak_C"]) - tp) < 1.0
            ],
            key=lambda r: float(r["hold_min"]),
        )
        ax2.plot(
            [float(r["hold_min"]) for r in sub],
            [float(r["delta_cone_vs_0min"]) for r in sub],
            color=col,
            marker=mk,
            lw=2.1,
            label=lbl,
        )
    ax2.set_xlabel("Final Isothermal Hold Duration at Peak (min)")
    ax2.set_ylabel("Extra Heat-Work Gained (+Cones, 60 C/h)")
    ax2.set_title("60A-Right: Heat-Work Cone Shift During Soak\n(Orton ASTM C24 Activation Energy)")
    ax2.grid(alpha=0.28)
    ax2.legend(fontsize=7.6, loc="upper left", framealpha=0.92)

    # 60B: 60-Wave Corpus Domain Totals
    doms: dict[str, int] = atlas.get("rows_by_domain", {})
    items = sorted(doms.items(), key=lambda kv: kv[1])
    y_d = np.arange(len(items))
    vals_d = [int(v) for _, v in items]
    cols_d = ["#64748b", "#7c3aed", "#0284c7", "#ea580c", "#dc2626", "#16a34a"][: len(items)]
    ax3.barh(y_d, vals_d, color=cols_d, alpha=0.9, height=0.6)
    ax3.set_yticks(y_d)
    ax3.set_yticklabels([k for k, _ in items], fontsize=8.0)
    max_v = max(vals_d, default=100)
    ax3.set_xlim(0.0, max_v * 1.28)
    for idx, val in enumerate(vals_d):
        ax3.text(
            val + 0.02 * max_v, idx, f"{val:,} rows", va="center", fontsize=7.6, color="#1e293b"
        )
    ax3.set_xlabel("Verified Real-Solver CSV Rows")
    ax3.set_title(
        f"60B: 60-Wave Corpus ({atlas.get('total_csv_data_rows', 0):,} Solver Rows)\n"
        f"{atlas.get('total_csv_files', 0)} CSVs | {atlas.get('total_plots', 0)} Plots |"
        f" {atlas.get('design_rules_count', 56)} Rules"
    )
    ax3.grid(axis="x", alpha=0.28)

    fig.savefig(PLOTS_DIR / "wave60_cone_kinetics_and_60wave_atlas.png", dpi=160)
    plt.close(fig)


def run_wave60() -> int:
    """Solve Orton Arrhenius cone kinetics & audit the 60-Wave real-solver corpus."""
    ck = cones_kinetic.fit_cone_kinetics()
    soak_rows: list[dict[str, Any]] = []
    for rate_c_h in (15.0, 30.0, 60.0, 100.0, 150.0, 240.0):
        for tp in (1222.0, 1260.0, 1285.0, 1305.0):
            base_cone: float | None = None
            for hm in (0.0, 15.0, 30.0, 60.0, 120.0):
                ts, tk = _cone_trace(rate_c_h, tp, hm)
                val = float(ck.cone_of_history(ts, tk))
                if base_cone is None:
                    base_cone = val
                soak_rows.append(
                    {
                        "rate_C_h": rate_c_h,
                        "t_peak_C": tp,
                        "hold_min": hm,
                        "achieved_cone": round(val, 3),
                        "cone_label": cones_kinetic.format_cone_label(val),
                        "delta_cone_vs_0min": round(val - base_cone, 3),
                    }
                )

    setp_rows: list[dict[str, Any]] = []
    for rate_c_h in (15.0, 30.0, 60.0, 100.0, 150.0, 240.0):
        base_tp: float | None = None
        for hm in (0.0, 15.0, 30.0, 60.0, 120.0):

            def _miss(tp_val: float, rt: float = rate_c_h, hold: float = hm) -> float:
                ts_v, tk_v = _cone_trace(rt, float(tp_val), hold)
                return float(ck.cone_of_history(ts_v, tk_v)) - 10.0

            root_res = brentq(_miss, 1180.0, 1370.0, xtol=0.05)
            tp_c10 = float(root_res)  # pyright: ignore[reportArgumentType]
            if base_tp is None:
                base_tp = tp_c10
            setp_rows.append(
                {
                    "rate_C_h": rate_c_h,
                    "hold_min": hm,
                    "t_peak_cone10_C": round(tp_c10, 2),
                    "temp_drop_vs_0min_C": round(base_tp - tp_c10, 2),
                }
            )

    _write_table(soak_rows, "wave60_cone_kinetics_soak")
    _write_table(setp_rows, "wave60_cone10_soak_setpoints")

    def _domain_of(w_num: int) -> str:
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
        return "Waves 51-60: Coupled, UQ, WSGG, PSR & Kinetics"

    csv_files = sorted(OUT_DIR.glob("wave*.csv"))
    json_files = sorted(OUT_DIR.glob("wave*.json"))
    plot_files = sorted(PLOTS_DIR.glob("wave*.png"))
    total_rows = 0
    rows_by_domain: dict[str, int] = {}
    for cf in csv_files:
        with cf.open("r", encoding="utf-8") as fh:
            n_rows = max(0, sum(1 for _ in fh) - 1)
        total_rows += n_rows
        m = re.match(r"wave(\d+)_", cf.name)
        w_num = int(m.group(1)) if m else 60
        dom = _domain_of(w_num)
        rows_by_domain[dom] = rows_by_domain.get(dom, 0) + n_rows

    expected_plot = PLOTS_DIR / "wave60_cone_kinetics_and_60wave_atlas.png"
    all_plots = set(plot_files) | {expected_plot}
    atlas: dict[str, Any] = {
        "total_waves_completed": 60,
        "total_csv_files": len(csv_files),
        "total_json_files": len(json_files),
        "total_plots": len(all_plots),
        "total_csv_data_rows": total_rows,
        "design_rules_count": 56,
        "rows_by_domain": rows_by_domain,
    }
    (OUT_DIR / "wave60_grand_atlas_summary.json").write_text(
        json.dumps(atlas, indent=2) + "\n", encoding="utf-8"
    )
    _plot_wave60(soak_rows, setp_rows, atlas)
    _write_design_rules()

    lines = [
        "## Wave 60 — Orton Arrhenius Cone Kinetics (`v2.heat.cones_kinetic`)"
        " & 60-Wave Grand Atlas",
        "",
        f"- **Evaluated:** {len(soak_rows)} ramp-soak cone solves + {len(setp_rows)} Cone 10"
        f" Brent setpoints + 60-Wave Atlas (`{atlas['total_csv_files']}` CSVs,"
        f" `{atlas['total_plots']}` PNGs, `{atlas['total_csv_data_rows']:,}` solver rows).",
        "",
        "| Rate (C/h) | Hold 0m (C) | Hold 30m (C) | Hold 60m (C)"
        " | Hold 120m (C) | 120m Drop (C) |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for rt in (15.0, 30.0, 60.0, 100.0, 150.0, 240.0):
        vals_h = {int(r["hold_min"]): r for r in setp_rows if abs(float(r["rate_C_h"]) - rt) < 1.0}
        lines.append(
            f"| {rt:.0f} | {vals_h[0]['t_peak_cone10_C']:.1f}"
            f" | {vals_h[30]['t_peak_cone10_C']:.1f} | {vals_h[60]['t_peak_cone10_C']:.1f}"
            f" | {vals_h[120]['t_peak_cone10_C']:.1f}"
            f" | {vals_h[120]['temp_drop_vs_0min_C']:.1f} |"
        )
    _append_summary("<!-- START:WAVE60 -->", "\n".join(lines))
    print(
        f"Wave 60 complete: {len(soak_rows)} cone + {len(setp_rows)} setp + "
        f"atlas({atlas['total_csv_data_rows']:,} rows) -> {OUT_DIR}"
    )
    return 0
