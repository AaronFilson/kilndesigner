# pyright: reportPrivateUsage=false
"""Performance study waves 31 through 40."""

from __future__ import annotations

import itertools
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from importlib import resources
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from fluids.friction import Clamond  # pyright: ignore[reportMissingTypeStubs]
from scipy.optimize import brentq

from kilndesigner import library
from kilndesigner.resolved import build, firing
from kilndesigner.thermal.concrete import concrete_cp
from kilndesigner.thermal.conductivity import Conductivity
from kilndesigner.thermal.surface import (
    STEFAN_BOLTZMANN,
    FixedSurface,
    StillAirSurface,
    nusselt,
    radiation_coefficient,
)
from kilndesigner.thermal.transient import HeatCapacity, Layer, TransientWall
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat import gas as gas_mod
from kilndesigner.v2.heat import gasrad as gasrad_mod
from kilndesigner.v2.heat import sources as heat_sources
from kilndesigner.v2.statics import (
    arch as statics_arch,
)
from kilndesigner.v2.statics import (
    rigid as statics_rigid,
)
from kilndesigner.v2.statics import (
    sources as statics_sources,
)

from .common import (
    FAMILY_COLORS,
    FT3_M3,
    OUT_DIR,
    PLOTS_DIR,
    RESOLVED_DIR,
    Line2D,
    _append_summary,
    _chamber_volume_m3,
    _cool_walls,
    _cost_from_gross,
    _fire_from_walls,
    _fuel_type,
    _regions_and_inside,
    _reset_car_walls,
    _run_firing_budget,
    _safe_mat_density,
    _simulate_ramp_and_soak,
    _source_for_kiln,
    _water_dew_point_c,
    _write_table,
    plt,
)
from .design_rules import _write_design_rules


def _extract_arch_spec(kiln: Any) -> dict[str, Any] | None:
    k = str(kiln.kind)
    if k in ("round-electric", "box-electric"):
        return None
    kind_obj = build.kind_of(kiln)
    g = kind_obj.geometry(kiln)
    overburden: list[statics_arch.Overburden] = []
    if k == "box-gas":
        arch_mat = kiln.arch.material.text()
        wall_mat = kiln.chamber.material.text()
        if float(g.cover) > 0.0:
            overburden.append(
                statics_arch.Overburden(
                    float(g.cover), _safe_mat_density(kiln.arch.fill_material.text(), 1800.0)
                )
            )
        return {
            "span_m": float(g.width),
            "rise_m": float(g.rise),
            "thickness_m": float(g.arch),
            "depth_m": float(g.depth),
            "wall_t_m": float(g.wall),
            "wall_h_m": float(g.height),
            "arch_mat": arch_mat,
            "wall_mat": wall_mat,
            "overburden": tuple(overburden),
            "is_catenary": False,
            "earth_backed": False,
        }
    if k in ("updraft-car", "updraft-box"):
        arch_mat = kiln.arch.material.text()
        wall_mat = kiln.chamber.material.text()
        arch_bak = float(getattr(g, "arch_backup", 0.0))
        bak_mat = getattr(kiln.arch, "backup_material", None)
        if arch_bak > 0.0 and bak_mat is not None:
            overburden.append(statics_arch.Overburden(arch_bak, _safe_mat_density(bak_mat.text())))
        return {
            "span_m": float(g.width),
            "rise_m": float(g.rise),
            "thickness_m": float(g.arch),
            "depth_m": float(g.depth),
            "wall_t_m": float(g.wall),
            "wall_h_m": float(g.height),
            "arch_mat": arch_mat,
            "wall_mat": wall_mat,
            "overburden": tuple(overburden),
            "is_catenary": False,
            "earth_backed": False,
        }
    if k == "crossdraft":
        arch_mat = kiln.arch.material.text()
        wall_mat = kiln.chamber.material.text()
        rho_a = _safe_mat_density(arch_mat)
        across = str(g.spans) == "across"
        span_m = float(g.width if across else g.depth)
        depth_m = float(g.depth if across else g.width)
        if int(g.arch_rings) > 1:
            overburden.append(statics_arch.Overburden(float(g.arch_thickness), rho_a))
        arch_bak = float(getattr(g, "arch_backup", 0.0))
        bak_mat = getattr(kiln.arch, "backup_material", None)
        if arch_bak > 0.0 and bak_mat is not None:
            overburden.append(statics_arch.Overburden(arch_bak, _safe_mat_density(bak_mat.text())))
        return {
            "span_m": span_m,
            "rise_m": min(float(g.rise), 0.5 * span_m - 1e-4),
            "thickness_m": float(g.arch_thickness),
            "depth_m": depth_m,
            "wall_t_m": float(g.wall),
            "wall_h_m": float(g.height),
            "arch_mat": arch_mat,
            "wall_mat": wall_mat,
            "overburden": tuple(overburden),
            "is_catenary": False,
            "earth_backed": False,
        }
    if k == "catenary":
        arch_mat = kiln.arch.material.text()
        arch_bak = float(getattr(g, "arch_backup", 0.0))
        bak_mat = getattr(kiln.arch, "backup_material", None)
        if arch_bak > 0.0 and bak_mat is not None:
            overburden.append(statics_arch.Overburden(arch_bak, _safe_mat_density(bak_mat.text())))
        return {
            "span_m": float(g.width),
            "rise_m": float(g.height),
            "thickness_m": float(g.arch_thickness),
            "depth_m": float(g.depth),
            "wall_t_m": 0.0,
            "wall_h_m": 0.0,
            "arch_mat": arch_mat,
            "wall_mat": arch_mat,
            "overburden": tuple(overburden),
            "is_catenary": True,
            "earth_backed": False,
        }
    if k == "groundhog":
        mat = kiln.chamber.material.text()
        rho_a = _safe_mat_density(mat)
        over_t = max(0.0, float(g.vault) - float(g.ring))
        if over_t > 0.0:
            overburden.append(statics_arch.Overburden(over_t, rho_a))
        span_m = float(g.width)
        return {
            "span_m": span_m,
            "rise_m": min(float(g.crown), 0.5 * span_m - 1e-4),
            "thickness_m": float(g.ring),
            "depth_m": float(g.length),
            "wall_t_m": float(g.pit_wall),
            "wall_h_m": float(g.step),
            "arch_mat": mat,
            "wall_mat": mat,
            "overburden": tuple(overburden),
            "is_catenary": False,
            "earth_backed": True,
        }
    if k == "fast-fire":
        mat = kiln.chamber.material.text()
        span_m = float(g.inside_width)
        return {
            "span_m": span_m,
            "rise_m": min(float(g.rise), 0.5 * span_m - 1e-4),
            "thickness_m": float(g.wide),
            "depth_m": float(g.inside_depth),
            "wall_t_m": float(g.wide),
            "wall_h_m": float(g.springing - g.floor),
            "arch_mat": mat,
            "wall_mat": mat,
            "overburden": (),
            "is_catenary": False,
            "earth_backed": False,
        }
    if k == "climbing":
        mat = kiln.chambers.material.text()
        idx = int(np.argmax(g.lengths))
        span_m = float(g.lengths[idx])
        rise_m = max(0.05, min(float(g.crowns[idx] - g.springings[idx]), 0.5 * span_m - 1e-4))
        ov_t = float(g.overcoat)
        if ov_t > 0.0:
            overburden.append(
                statics_arch.Overburden(
                    ov_t, _safe_mat_density(kiln.overcoat.material.text(), 1600.0)
                )
            )
        return {
            "span_m": span_m,
            "rise_m": rise_m,
            "thickness_m": float(g.arch_thickness),
            "depth_m": float(g.width),
            "wall_t_m": float(g.front_partition),
            "wall_h_m": max(0.25, float(g.springings[idx] - g.floors[idx])),
            "arch_mat": mat,
            "wall_mat": mat,
            "overburden": tuple(overburden),
            "is_catenary": False,
            "earth_backed": False,
        }
    if k == "bizen":
        mat = kiln.chambers.material.text()
        span_m = float(g.ch1_width)
        rise_m = max(0.08, min(float(g.ch1_crown - g.ch1_springing), 0.5 * span_m - 1e-4))
        ov_t = float(g.overcoat)
        if ov_t > 0.0:
            overburden.append(
                statics_arch.Overburden(
                    ov_t, _safe_mat_density(kiln.overcoat.material.text(), 1600.0)
                )
            )
        return {
            "span_m": span_m,
            "rise_m": rise_m,
            "thickness_m": float(g.arch_thickness),
            "depth_m": float(g.ch1_length),
            "wall_t_m": float(g.wall_thickness),
            "wall_h_m": max(0.25, float(g.ch1_springing - g.ch1_floor)),
            "arch_mat": mat,
            "wall_mat": mat,
            "overburden": tuple(overburden),
            "is_catenary": False,
            "earth_backed": True,
        }
    return None


def _section_thrust(
    sec: statics_rigid.Section,
    mu: float,
    sense: int,
    crush: float | None = None,
) -> tuple[float, statics_rigid.Status]:
    n = len(sec.joints)
    p = statics_rigid.Problem(sec, (mu,) * n, (crush,) * n if crush is not None else ())
    cost = statics_rigid.force_on(
        statics_rigid.assemble(p), sec, statics_arch.SUPPORT, 0, outward=True
    )
    sol = statics_rigid.solve(p, cost, sense)
    val = (
        float(sol.value) / (2.0 * sec.depth)
        if sol.status is statics_rigid.Status.OPTIMAL
        else float("nan")
    )
    return val, sol.status


def _wave31_catalog_job(path_str: str) -> dict[str, Any]:
    p = Path(path_str)
    mid = p.stem
    row: dict[str, Any] = {
        "study": "31A-catalog-arch-statics",
        "model_id": mid,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        spec = _extract_arch_spec(kiln)
        if spec is None:
            row["status"] = "skip"
            return row

        span_m = float(spec["span_m"])
        rise_m = float(spec["rise_m"])
        thick_m = float(spec["thickness_m"])
        depth_m = float(spec["depth_m"])
        wall_t_m = float(spec["wall_t_m"])
        wall_h_m = float(spec["wall_h_m"])
        arch_mat = str(spec["arch_mat"])
        wall_mat = str(spec["wall_mat"])
        overburden: tuple[statics_arch.Overburden, ...] = spec["overburden"]
        is_cat = bool(spec["is_catenary"])

        rho_arch = _safe_mat_density(arch_mat)
        rho_wall = _safe_mat_density(wall_mat)
        mu_cold = statics_sources.MU_COLD.value
        mu_hot = statics_sources.MU_HOT.value
        crush_src = statics_sources.crushing(arch_mat)
        crush_pa = crush_src.value if crush_src is not None else None

        if is_cat:
            sec = statics_arch.catenary_ring(span_m, rise_m, thick_m, rho_arch, depth=1.0)
            h_min_cold, cold_st = _section_thrust(sec, mu_cold, 1, None)
            h_min_hot, hot_st = _section_thrust(sec, mu_hot, 1, crush_pa)
            h_max_hot, hmax_st = _section_thrust(sec, mu_hot, -1, crush_pa)
            if hot_st is not statics_rigid.Status.OPTIMAL and crush_pa is not None:
                h_min_hot, hot_st = _section_thrust(sec, mu_hot, 1, None)
                h_max_hot, hmax_st = _section_thrust(sec, mu_hot, -1, None)
            heyman_gf = float(
                statics_rigid.geometric_factor(
                    statics_rigid.Problem(sec, (mu_cold,) * len(sec.joints))
                )
            )
            ring_weight_n_m = sum(float(b.weight) for b in sec.bodies if not b.fixed)
            least_thick_mm: float | None = None
            stands_unbraced = True
            stands_framed = True
            stands_buttressed = True
        else:
            ring = statics_arch.ArchRing.from_span_rise(
                span_m,
                rise_m,
                thick_m,
                rho_arch,
                depth=1.0,
                voussoirs=40,
                overburden=overburden,
            )
            t_cold = statics_arch.thrust(ring, mu_cold, 1, None)
            t_hot_min = statics_arch.thrust(ring, mu_hot, 1, crush_pa)
            t_hot_max = statics_arch.thrust(ring, mu_hot, -1, crush_pa)
            cold_st = t_cold.status
            hot_st = t_hot_min.status
            hmax_st = t_hot_max.status
            h_min_cold = float(t_cold.value)
            h_min_hot = float(t_hot_min.value)
            h_max_hot = float(t_hot_max.value)
            if hot_st is not statics_rigid.Status.OPTIMAL and crush_pa is not None:
                t_fb = statics_arch.thrust(ring, mu_hot, 1, None)
                h_min_hot, hot_st = float(t_fb.value), t_fb.status
            sec_r = ring.section()
            heyman_gf = float(
                statics_rigid.geometric_factor(
                    statics_rigid.Problem(sec_r, (mu_cold,) * len(sec_r.joints))
                )
            )
            ring_weight_n_m = float(ring.weight)
            lt_m = statics_arch.least_thickness(
                ring.radius + 0.5 * thick_m, ring.half_angle, rho_arch, mu_cold, voussoirs=80
            )
            least_thick_mm = round(lt_m * 1000.0, 1) if math.isfinite(lt_m) else None

            courses = max(2, round(wall_h_m / 0.0635))
            stands_unbraced = (
                statics_rigid.solve(
                    statics_rigid.Problem(
                        sec_w := statics_arch.on_walls(
                            ring, wall_t_m, wall_h_m, rho_wall, courses, "none"
                        ),
                        (mu_cold,) * len(sec_w.joints),
                    )
                ).status
                is statics_rigid.Status.OPTIMAL
            )
            stands_framed = (
                statics_rigid.solve(
                    statics_rigid.Problem(
                        sec_f := statics_arch.on_walls(
                            ring, wall_t_m, wall_h_m, rho_wall, courses, "frame"
                        ),
                        (mu_cold,) * len(sec_f.joints),
                    )
                ).status
                is statics_rigid.Status.OPTIMAL
            )
            stands_buttressed = (
                statics_rigid.solve(
                    statics_rigid.Problem(
                        sec_b := statics_arch.on_walls(
                            ring, wall_t_m, wall_h_m, rho_wall, courses, "buttress"
                        ),
                        (mu_cold,) * len(sec_b.joints),
                    )
                ).status
                is statics_rigid.Status.OPTIMAL
            )

        # Through-thickness thermal arch expansion at rated Cone temperature
        arch_lib = library.material(arch_mat)
        slabs = [Slab(arch_mat, thick_m, arch_lib.k)]
        rating_k = float(kiln.rating.temperature.kelvin())
        ambient_k = float(kiln.site.ambient.kelvin())
        wres = solve_wall(
            slabs,
            rating_k,
            ambient_k,
            StillAirSurface(
                "facing_up", max(span_m, 0.5), float(kiln.shell.brick_emissivity.number())
            ),
        )
        t_out_ring = float(wres.surface)
        temps_ring = [float(x) for x in np.linspace(rating_k, t_out_ring, 9)]
        growth_mm: float | None = None
        try:
            strain, _ = statics_sources.profile_growth(arch_mat, temps_ring)
            growth_mm = round(float(strain) * span_m * 1000.0, 2)
        except NotModelledError:
            growth_mm = None

        # Structural steel sizing at 2x cold/hot Heyman thrust (12,000 psi HarbisonWalker limit)
        allow_pa = 12_000.0 * 6_894.757_293
        h_design = max(v for v in (h_min_cold * 2.0, h_min_hot * 2.0, 100.0) if math.isfinite(v))
        n_buck = max(2, math.ceil(depth_m / 0.9144) + 1)
        t_rod_n = (h_design * depth_m) / n_buck
        req_in2 = (t_rod_n / allow_pa) / 6.4516e-4
        unc_rods = (
            ("3/8 in UNC", 9.525, 0.0775),
            ("1/2 in UNC", 12.700, 0.1419),
            ("5/8 in UNC", 15.875, 0.226),
            ("3/4 in UNC", 19.050, 0.334),
            ("7/8 in UNC", 22.225, 0.462),
            ("1 in UNC", 25.400, 0.606),
            ("1-1/4 in UNC", 31.750, 0.969),
            ("1-1/2 in UNC", 38.100, 1.405),
        )
        tie_label, tie_dia_mm = next(
            ((lbl, dia) for lbl, dia, area in unc_rods if area >= req_in2),
            (unc_rods[-1][0], unc_rods[-1][1]),
        )
        span_buck = max(wall_h_m, 0.5)
        m_buck_nm = 0.25 * t_rod_n * span_buck
        sx_req_in3 = (m_buck_nm / allow_pa) / 1.6387064e-5
        aisc_secs = (
            ("L2x2x1/4", 0.244),
            ("L3x3x1/4", 0.569),
            ("L3x3x3/8", 0.825),
            ("C3x4.1", 1.10),
            ("C4x5.4", 1.92),
            ("C5x6.7", 2.99),
            ("C6x8.2", 4.35),
            ("C8x11.5", 8.14),
            ("2xC8x11.5", 16.28),
        )
        buck_sec = next((nm for nm, sx in aisc_secs if sx >= sx_req_in3), aisc_secs[-1][0])

        row.update(
            {
                "kind": str(kiln.kind),
                "is_catenary": is_cat,
                "earth_backed": bool(spec["earth_backed"]),
                "arch_material": arch_mat,
                "span_in": round(span_m / 0.0254, 1),
                "rise_in": round(rise_m / 0.0254, 1),
                "rise_to_span": round(rise_m / max(span_m, 1e-6), 3),
                "thickness_in": round(thick_m / 0.0254, 2),
                "depth_in": round(depth_m / 0.0254, 1),
                "ring_weight_N_m": round(ring_weight_n_m, 1),
                "cold_status": cold_st.value,
                "hot_status": hot_st.value,
                "h_min_cold_N_m": round(h_min_cold, 1) if math.isfinite(h_min_cold) else None,
                "h_min_hot_N_m": round(h_min_hot, 1) if math.isfinite(h_min_hot) else None,
                "h_max_hot_N_m": (
                    round(h_max_hot, 1)
                    if (hmax_st is statics_rigid.Status.OPTIMAL and math.isfinite(h_max_hot))
                    else None
                ),
                "total_cold_thrust_kN": (
                    round((h_min_cold * depth_m) / 1000.0, 2) if math.isfinite(h_min_cold) else None
                ),
                "heyman_gf": round(heyman_gf, 2),
                "least_thick_mm": least_thick_mm,
                "stands_unbraced": stands_unbraced,
                "stands_framed": stands_framed,
                "stands_buttressed": stands_buttressed,
                "thermal_growth_mm": growth_mm,
                "buckstays_per_side": n_buck,
                "tie_rod_tension_kN": round(t_rod_n / 1000.0, 2),
                "tie_rod": tie_label,
                "tie_rod_dia_mm": tie_dia_mm,
                "buckstay_section": buck_sec,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _wave31_sweep_job(
    spec: tuple[str, str, str, float, str, float],
) -> dict[str, Any]:
    ring_id, mat_id, ratio_label, ratio, arch_form, thick_in = spec
    span_m = 48.0 * 0.0254
    thick_m = thick_in * 0.0254
    rise_m = span_m * ratio
    rho = _safe_mat_density(mat_id)
    mu_cold = statics_sources.MU_COLD.value
    mu_hot = statics_sources.MU_HOT.value
    crush_src = statics_sources.crushing(mat_id)
    crush_pa = crush_src.value if crush_src is not None else None
    row: dict[str, Any] = {
        "study": "31B-rise-to-span-curve",
        "ring_id": ring_id,
        "arch_form": arch_form,
        "material_id": mat_id,
        "thickness_in": thick_in,
        "ratio_label": ratio_label,
        "rise_to_span": round(ratio, 4),
        "rise_in": round(48.0 * ratio, 1),
        "status": "ok",
        "error": None,
    }
    try:
        if arch_form == "catenary":
            sec = statics_arch.catenary_ring(span_m, rise_m, thick_m, rho, depth=1.0)
            h_cold, _ = _section_thrust(sec, mu_cold, 1, None)
            h_hot_max, hmax_st = _section_thrust(sec, mu_hot, -1, crush_pa)
            gf = float(
                statics_rigid.geometric_factor(
                    statics_rigid.Problem(sec, (mu_cold,) * len(sec.joints))
                )
            )
            lt_mm: float | None = None
            unbraced = True
        else:
            ring = statics_arch.ArchRing.from_span_rise(
                span_m, rise_m, thick_m, rho, depth=1.0, voussoirs=40
            )
            t_cold = statics_arch.thrust(ring, mu_cold, 1, None)
            t_max = statics_arch.thrust(ring, mu_hot, -1, crush_pa)
            h_cold = float(t_cold.value)
            h_hot_max = float(t_max.value)
            hmax_st = t_max.status
            sec_r = ring.section()
            gf = float(
                statics_rigid.geometric_factor(
                    statics_rigid.Problem(sec_r, (mu_cold,) * len(sec_r.joints))
                )
            )
            lt_m = statics_arch.least_thickness(
                ring.radius + 0.5 * thick_m, ring.half_angle, rho, mu_cold, voussoirs=80
            )
            lt_mm = round(lt_m * 1000.0, 1) if math.isfinite(lt_m) else None
            sec_w = statics_arch.on_walls(ring, 9.0 * 0.0254, 48.0 * 0.0254, rho, 19, held="none")
            unbraced = (
                statics_rigid.solve(
                    statics_rigid.Problem(sec_w, (mu_cold,) * len(sec_w.joints))
                ).status
                is statics_rigid.Status.OPTIMAL
            )
        row.update(
            {
                "h_min_cold_N_m": round(h_cold, 1) if math.isfinite(h_cold) else None,
                "h_max_hot_N_m": (
                    round(h_hot_max, 1)
                    if (hmax_st is statics_rigid.Status.OPTIMAL and math.isfinite(h_hot_max))
                    else None
                ),
                "heyman_gf": round(gf, 2),
                "least_thick_mm": lt_mm,
                "stands_unbraced_48in_wall": unbraced,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave31(cat_rows: list[dict[str, Any]], sweep_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.2, 6.7), constrained_layout=True)

    # Panel 31A: Heyman geometric factor vs minimum cold horizontal thrust (N/m) across 24 arches
    ok_a = [r for r in cat_rows if r.get("status") == "ok" and r.get("h_min_cold_N_m")]
    for r in ok_a:
        col = FAMILY_COLORS.get(str(r["kind"]), "#334155")
        unb = bool(r["stands_unbraced"])
        gf = float(r["heyman_gf"])
        h_nm = float(r["h_min_cold_N_m"])
        ax1.scatter(
            gf,
            h_nm,
            s=70,
            facecolors=col if unb else "none",
            edgecolors=col,
            linewidths=1.8,
            alpha=0.92,
        )
    ann_31a = {
        "kahler-salt": (7, 4),
        "olsen-50-patent": (-46, -15),
        "pnw-hybrid-crossdraft": (7, -11),
        "bowen-mountain": (7, 5),
        "example-catenary-gas-kiln": (-85, 8),
        "meaders-groundhog": (7, 4),
        "olsen-fast-fire": (7, -9),
        "bidai": (-38, -14),
        "kawaii": (7, 5),
        "fujiwara-bizen": (7, 5),
        "olsen-kit-100": (7, 4),
    }
    for r in ok_a:
        mid = str(r["model_id"])
        if mid in ann_31a:
            short = mid.replace("example-", "ex-")
            ax1.annotate(
                short,
                (float(r["heyman_gf"]), float(r["h_min_cold_N_m"])),
                fontsize=6.8,
                xytext=ann_31a[mid],
                textcoords="offset points",
                color=FAMILY_COLORS.get(str(r["kind"]), "#334155"),
            )
    ax1.axvline(
        2.0, color="#16a34a", linestyle="--", linewidth=1.1, label="Heyman Min Safe GF = 2.0"
    )
    ax1.set_yscale("log")
    ax1.set_xlim(-2.0, 82.0)
    ax1.set_xlabel("Heyman Geometric Safety Factor (Ring Thickness / Collapse Limit)")
    ax1.set_ylabel("Minimum Cold Arch Horizontal Thrust H_min (N/m, log scale)")
    ax1.set_title("31A: Rigid-Block Arch Safety Factor vs Lateral Thrust (24 Kilns)")
    handles_a = [
        Line2D([0], [0], color="#16a34a", linestyle="--", label="Heyman GF >= 2.0 Safe"),
        Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="#334155",
            markeredgecolor="#334155",
            markersize=7,
            label="Filled = Stands Unbraced",
        ),
        Line2D(
            [0],
            [0],
            marker="o",
            color="w",
            markerfacecolor="none",
            markeredgecolor="#334155",
            markeredgewidth=1.7,
            markersize=7,
            label="Hollow = Requires Buckstay / Earth",
        ),
    ]
    ax1.legend(handles=handles_a, fontsize=7.2, loc="lower right")
    ax1.grid(True, which="both", linestyle=":", alpha=0.45)

    # Panel 31B: 48 in Span Rise-to-Span Arch Thrust & Geometric Safety Factor
    ax2_r = ax2.twinx()
    ring_styles = (
        ("4.5in-ifb-k26", "4.5in IFB K-26", "#2563eb", "o"),
        ("4.5in-dense-fb", "4.5in Dense Firebrick", "#ea580c", "s"),
        ("9.0in-dense-fb", "9.0in Dense Firebrick", "#dc2626", "^"),
        ("catenary-ifb-k26", "Catenary 4.5in IFB", "#db2777", "D"),
    )
    for rid, lbl, col, mk in ring_styles:
        sub = sorted(
            [r for r in sweep_rows if r.get("status") == "ok" and r["ring_id"] == rid],
            key=lambda r: float(r["rise_to_span"]),
        )
        if not sub:
            continue
        xs = [float(r["rise_to_span"]) for r in sub]
        hs = [float(r["h_min_cold_N_m"]) for r in sub]
        gfs = [float(r["heyman_gf"]) for r in sub]
        ax2.plot(xs, hs, color=col, marker=mk, linewidth=2.0, label=f"{lbl} H_min")
        ax2_r.plot(
            xs,
            gfs,
            color=col,
            linestyle="--",
            marker=mk,
            markersize=4.5,
            alpha=0.72,
            label=f"{lbl} GF",
        )
    ax2.axvline(
        1.0 / 6.0, color="#16a34a", linestyle="-.", linewidth=1.2, label="Olsen 1/6 (2 in/ft) Rule"
    )
    ax2.set_yscale("log")
    ax2.set_xlabel("Arch Rise-to-Span Ratio (h / S)")
    ax2.set_ylabel("Horizontal Thrust H_min (N/m, solid curves, log)")
    ax2_r.set_ylabel("Heyman Geometric Safety Factor (dashed curves)", color="#475569")
    ax2.set_title("31B: 48 in Span Arch Geometry Trade (Rise-to-Span vs Ring Weight)")
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, fontsize=6.6, loc="upper right", ncols=2)
    ax2.grid(True, which="both", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave31_arch_statics_and_thrust.png", dpi=160)
    plt.close(fig)


def run_wave31() -> int:
    # 31A: Rigid-block HiGHS statics across all arched catalog kilns (parallelized)
    paths = [str(p) for p in sorted(RESOLVED_DIR.glob("*.yaml"))]
    workers = max(1, min(len(paths), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        raw_cat = list(pool.map(_wave31_catalog_job, paths))
    cat_rows = [r for r in raw_cat if r.get("status") != "skip"]
    _write_table(cat_rows, "wave31_catalog_arch_statics")

    # 31B: Canonical 48 in span rise-to-span ratio & arch masonry weight sweep (27 solves)
    sweep_specs: list[tuple[str, str, str, float, str, float]] = []
    ratios = (
        ("1/12", 1.0 / 12.0),
        ("1/10", 1.0 / 10.0),
        ("1/8", 1.0 / 8.0),
        ("1/6", 1.0 / 6.0),
        ("1/5", 1.0 / 5.0),
        ("1/4", 0.25),
        ("1/3", 1.0 / 3.0),
        ("1/2", 0.50),
    )
    for r_id, mat_id, thk in (
        ("4.5in-ifb-k26", "ifb-k26", 4.5),
        ("4.5in-dense-fb", "firebrick-high-duty-jet-dp", 4.5),
        ("9.0in-dense-fb", "firebrick-high-duty-jet-dp", 9.0),
    ):
        for r_lbl, r_val in ratios:
            sweep_specs.append((r_id, mat_id, r_lbl, r_val, "circular", thk))
    for r_lbl, r_val in (("3/4", 0.75), ("1/1", 1.00), ("5/4", 1.25)):
        sweep_specs.append(("catenary-ifb-k26", "ifb-k26", r_lbl, r_val, "catenary", 4.5))

    workers_b = max(1, min(len(sweep_specs), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_b) as pool:
        sweep_rows = list(pool.map(_wave31_sweep_job, sweep_specs))
    _write_table(sweep_rows, "wave31_arch_rise_sweep")

    _plot_wave31(cat_rows, sweep_rows)
    _write_design_rules()

    ok_a = sum(1 for r in cat_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in sweep_rows if r.get("status") == "ok")
    lines = [
        "## Wave 31 — Kiln Arch Structural Mechanics, Skewback Thrust & Tie-Rod Sizing",
        "",
        f"- **Evaluated:** {ok_a}/{len(cat_rows)} arched catalog kilns via exact `HiGHS`"
        f" rigid-block limit analysis (`Heyman GF`, cold/hot thrust, unbraced wall stability,"
        f" C680 thermal growth) + {ok_b}/{len(sweep_rows)} `48 in` span rise-to-span trades.",
        "- **Outputs:** `wave31_catalog_arch_statics.csv/.json`,"
        " `wave31_arch_rise_sweep.csv/.json`, `plots/wave31_arch_statics_and_thrust.png`,"
        " and updated `DESIGN_RULES.md`.",
        "",
        "### 31A — Catalog Arch Statics, Wall Stability & Binding Steel Schedule",
        "",
        "| Model | Kind | Span (in) | Rise/Span | H_min Cold (N/m) | Total Thrust (kN) "
        "| Heyman GF | Unbraced OK | Growth (mm) | Tie Rod | Buckstay |",
        "|---|---|---:|---:|---:|---:|---:|---|---:|---|---|",
    ]
    for r in cat_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | err | - | - | - | - | - | - | - | - | - |")
            continue
        gr_s = f"{r['thermal_growth_mm']:.1f}" if r.get("thermal_growth_mm") is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} | {r['span_in']:.0f} | {r['rise_to_span']:.3f} "
            f"| {r['h_min_cold_N_m']:.0f} | {r['total_cold_thrust_kN']:.2f} "
            f"| {r['heyman_gf']:.2f} | {r['stands_unbraced']} | {gr_s} "
            f"| {r['buckstays_per_side']}x {r['tie_rod']} | {r['buckstay_section']} |"
        )
    lines.extend(
        [
            "",
            "### 31B — Standard `48 in` Span Rise-to-Span & Ring Masonry Sweep",
            "",
            "| Ring Build | Rise/Span | H_min Cold (N/m) | H_max Hot (N/m) | Heyman GF "
            "| Least Thick (mm) | Unbraced 48in Wall OK |",
            "|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for r in sweep_rows:
        if r.get("status") != "ok":
            lines.append(f"| {r['ring_id']} | {r['ratio_label']} | err | - | - | - | - |")
            continue
        hmx = f"{r['h_max_hot_N_m']:.0f}" if r.get("h_max_hot_N_m") is not None else "crush-lim"
        lt = f"{r['least_thick_mm']:.1f}" if r.get("least_thick_mm") is not None else "-"
        lines.append(
            f"| `{r['ring_id']}` | {r['ratio_label']} ({r['rise_to_span']:.3f}) "
            f"| {r['h_min_cold_N_m']:.0f} | {hmx} | {r['heyman_gf']:.2f} "
            f"| {lt} | {r['stands_unbraced_48in_wall']} |"
        )
    _append_summary("<!-- START:WAVE31 -->", "\n".join(lines))
    print(
        f"Wave 31 complete: {ok_a}/{len(cat_rows)} arches + {ok_b}/{len(sweep_rows)} sweep"
        f" -> {OUT_DIR}"
    )
    return 0


def _cantera_fuel_eval(
    fuel_id: str,
    label: str,
    fuel_spec: dict[str, float] | gas_mod.Fuel,
    air_ratio: float,
    t_air: float = 294.261,
) -> dict[str, Any]:
    """Evaluate exact GRI-Mech 3.0 equilibrium, LHV/HHV, dew point & Cone-10 CO2 for any fuel."""
    import cantera as ct  # pyright: ignore[reportMissingTypeStubs]

    if isinstance(fuel_spec, gas_mod.Fuel):
        prod = gas_mod.products(fuel_spec, air_ratio, t_air)
        stoich = gas_mod.products(fuel_spec, 1.0, t_air)
        temps = prod.temps
        enthalpy = prod.enthalpy
        reactants = prod.reactants
        mass_prod = prod.mass
        air_kg = prod.air
        hhv_j_kg = float(fuel_spec.hhv) if fuel_spec.hhv > 0.0 else float(stoich.net_heat)
        lhv_j_kg = float(stoich.net_heat)
        wobbe_mj_nm3: float | None = None
        if fuel_spec.kind == "gas":
            g = ct.Solution("gri30.yaml")
            g.TPX = 273.15, gas_mod.ATM, {fuel_spec.species: 1.0}
            rho_stp = float(g.density)
            sg = float(g.mean_molecular_weight) / 28.965
            wobbe_mj_nm3 = (hhv_j_kg * rho_stp / 1e6) / math.sqrt(sg)

        def _rel_gas(t_k: float) -> float:
            return float(reactants - mass_prod * float(np.interp(t_k, temps, enthalpy)))

        adiab_k = float(brentq(_rel_gas, 600.0, 2850.0))  # type: ignore[arg-type]
        xw_1285 = float(np.interp(1558.15, temps, prod.x_h2o))
        xc_1285 = float(np.interp(1558.15, temps, prod.x_co2))
        xw_300 = float(np.interp(300.0, temps, prod.x_h2o))
        xc_300 = float(np.interp(300.0, temps, prod.x_co2))
        xo_300 = float(np.interp(300.0, temps, prod.x_o2))
        xn_300 = float(np.interp(300.0, temps, prod.x_n2))
        xco_300 = float(np.interp(300.0, temps, prod.x_co))
        xh2_300 = float(np.interp(300.0, temps, prod.x_h2))
    else:
        g = ct.Solution("gri30.yaml")
        g.transport_model = "mixture-averaged"
        g.TPX = 273.15, gas_mod.ATM, fuel_spec
        rho_stp = float(g.density)
        sg = float(g.mean_molecular_weight) / 28.965
        g.TP = t_air, gas_mod.ATM
        g.set_equivalence_ratio(1.0 / air_ratio, fuel_spec, f"O2:1.0, N2:{heat_sources.N2_PER_O2}")
        i_o2_f, i_n2_f = g.species_index("O2"), g.species_index("N2")
        y_fuel = 1.0 - float(g.Y[i_o2_f]) - float(g.Y[i_n2_f])
        mass_prod = 1.0 / y_fuel
        air_kg = mass_prod - 1.0
        reactants = float(g.enthalpy_mass) / y_fuel
        x0 = g.X.copy()
        temps = np.arange(250.0, 2901.0, 25.0)
        iw, ic, ico, ih2, io2, in2 = (
            g.species_index(n) for n in ("H2O", "CO2", "CO", "H2", "O2", "N2")
        )
        h_l: list[float] = []
        xw_l: list[float] = []
        xc_l: list[float] = []
        xco_l: list[float] = []
        xh2_l: list[float] = []
        xo2_l: list[float] = []
        xn2_l: list[float] = []
        for t in temps:
            g.TPX = float(t), gas_mod.ATM, x0
            g.equilibrate("TP")
            h_l.append(float(g.enthalpy_mass))
            xw_l.append(float(g.X[iw]))
            xc_l.append(float(g.X[ic]))
            xco_l.append(float(g.X[ico]))
            xh2_l.append(max(0.0, float(g.X[ih2])))
            xo2_l.append(max(0.0, float(g.X[io2])))
            xn2_l.append(max(0.0, float(g.X[in2])))
        enthalpy = np.array(h_l)

        def _rel_blend(t_k: float) -> float:
            return float(reactants - mass_prod * float(np.interp(t_k, temps, enthalpy)))

        lhv_j_kg = _rel_blend(gas_mod.T_REF)
        xw_ref = float(np.interp(gas_mod.T_REF, temps, xw_l))
        xc_ref = float(np.interp(gas_mod.T_REF, temps, xc_l))
        xo_ref = float(np.interp(gas_mod.T_REF, temps, xo2_l))
        xn_ref = float(np.interp(gas_mod.T_REF, temps, xn2_l))
        m_mix_ref = xw_ref * 18.015 + xc_ref * 44.0095 + xo_ref * 31.998 + xn_ref * 28.014
        # Count net H2O formed per kg fuel (for HHV) using H2O in products at 298 K
        m_h2o_kg = mass_prod * (xw_ref * 18.015 / m_mix_ref)
        hhv_j_kg = lhv_j_kg + m_h2o_kg * 2.442e6
        wobbe_mj_nm3 = (hhv_j_kg * rho_stp / 1e6) / math.sqrt(sg)
        adiab_k = float(brentq(_rel_blend, 600.0, 2850.0))  # type: ignore[arg-type]
        xw_1285 = float(np.interp(1558.15, temps, xw_l))
        xc_1285 = float(np.interp(1558.15, temps, xc_l))
        xw_300 = float(np.interp(300.0, temps, xw_l))
        xc_300 = float(np.interp(300.0, temps, xc_l))
        xo_300 = float(np.interp(300.0, temps, xo2_l))
        xn_300 = float(np.interp(300.0, temps, xn2_l))
        xco_300 = float(np.interp(300.0, temps, xco_l))
        xh2_300 = float(np.interp(300.0, temps, xh2_l))

    avail_1285 = float(reactants - mass_prod * float(np.interp(1558.15, temps, enthalpy)))
    m_mix_300 = (
        xc_300 * 44.0095
        + xw_300 * 18.015
        + xo_300 * 31.998
        + xn_300 * 28.014
        + xco_300 * 28.010
        + xh2_300 * 2.016
    )
    co2_kg_per_kg = mass_prod * (xc_300 * 44.0095 / max(m_mix_300, 1e-9))
    dew_pt_c = _water_dew_point_c(xw_1285, gas_mod.ATM)
    eps_1m: float | None = None
    if xc_1285 > 1e-6 and 0.01 <= (xw_1285 / xc_1285) <= 4.0:
        eps_1m = float(
            gasrad_mod.bordbar2014(xw_1285 / xc_1285).emissivity(1558.15, (xw_1285 + xc_1285) * 1.0)
        )
    return {
        "fuel_id": fuel_id,
        "label": label,
        "air_ratio": air_ratio,
        "hhv_MJ_kg": round(hhv_j_kg / 1e6, 2),
        "lhv_MJ_kg": round(lhv_j_kg / 1e6, 2),
        "wobbe_MJ_Nm3": round(wobbe_mj_nm3, 2) if wobbe_mj_nm3 is not None else None,
        "stoich_air_kg_kg": round(air_kg / air_ratio, 2),
        "adiabatic_flame_C": round(adiab_k - 273.15, 1),
        "avail_heat_1285C_MJ_kg": round(avail_1285 / 1e6, 3),
        "avail_pct_hhv_1285C": round(100.0 * avail_1285 / max(hhv_j_kg, 1e-9), 1),
        "flue_h2o_pct": round(100.0 * xw_1285, 2),
        "flue_co2_pct": round(100.0 * xc_1285, 2),
        "dew_point_C": round(dew_pt_c, 1),
        "bordbar_eps_1m_1285C": round(eps_1m, 3) if eps_1m is not None else None,
        "co2_kg_per_kg_fuel": round(co2_kg_per_kg, 3),
        "co2_g_per_MJ_avail": round(1000.0 * co2_kg_per_kg / max(avail_1285 / 1e6, 1e-9), 1),
        "_temps": temps,
        "_enthalpy": enthalpy,
        "_reactants": reactants,
        "_mass_prod": mass_prod,
        "_ref_hv_j_kg": hhv_j_kg,
        "_co2_kg_per_kg": co2_kg_per_kg,
        "_dew_c": dew_pt_c,
    }


class _BlendFlameSource:
    """Firing source preserving burner gross input while swapping Cantera fuel tables."""

    def __init__(self, gross_w: float, eval_rec: dict[str, Any]) -> None:
        self.gross = float(gross_w)
        self._temps: np.ndarray = eval_rec["_temps"]
        self._enthalpy: np.ndarray = eval_rec["_enthalpy"]
        self._reactants = float(eval_rec["_reactants"])
        self._mass_prod = float(eval_rec["_mass_prod"])
        self._fuel_rate = float(gross_w) / float(eval_rec["_ref_hv_j_kg"])

    def kept(self, chamber: float) -> float:
        rel = self._reactants - self._mass_prod * float(
            np.interp(chamber, self._temps, self._enthalpy)
        )
        return max(0.0, self._fuel_rate * rel)


def _plot_wave32(fuel_rows: list[dict[str, Any]], retro_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.2, 6.7), constrained_layout=True)

    # Panel 32A: Cantera GRI-Mech 3.0 10-fuel decarbonization & dew-point shift
    order_a = (
        "ng-ch4",
        "h2-20pct",
        "h2-50pct",
        "h2-80pct",
        "green-h2-100pct",
        "biogas-60-40",
        "propane-c3h8",
        "diesel-2",
        "coal-bituminous",
        "wood-12pct",
    )
    by_fa = {str(r["fuel_id"]): r for r in fuel_rows if r.get("status") == "ok"}
    valid_a = [by_fa[k] for k in order_a if k in by_fa]
    xs_a = list(range(len(valid_a)))
    co2_a = [float(r["co2_g_per_MJ_avail"]) for r in valid_a]
    dew_a = [float(r["dew_point_C"]) for r in valid_a]
    av_a = [float(r["avail_pct_hhv_1285C"]) for r in valid_a]

    ax1_r = ax1.twinx()
    ax1.bar(
        xs_a,
        co2_a,
        width=0.52,
        color="#2563eb",
        alpha=0.82,
        label="Cone-10 CO2 (g / MJ Available Heat)",
    )
    ax1_r.plot(
        xs_a,
        dew_a,
        color="#dc2626",
        marker="o",
        linewidth=2.0,
        label="Flue Water Dew Point (C)",
    )
    ax1_r.plot(
        xs_a,
        av_a,
        color="#16a34a",
        marker="^",
        linestyle="--",
        linewidth=1.7,
        label="Available Heat @ 1285 C (% HHV)",
    )
    for idx, (c_val, d_val) in enumerate(zip(co2_a, dew_a, strict=True)):
        if c_val >= 40.0:
            ax1.text(
                idx,
                10.0,
                f"{c_val:.0f}g",
                ha="center",
                va="bottom",
                fontsize=6.9,
                fontweight="bold",
                color="#ffffff",
            )
        else:
            ax1.text(
                idx,
                c_val + 4.0,
                f"{c_val:.0f}g",
                ha="center",
                va="bottom",
                fontsize=6.9,
                fontweight="bold",
                color="#1e3a8a",
            )
        ax1_r.annotate(
            f"{d_val:.0f}C",
            xy=(idx, d_val),
            xytext=(0, 7),
            textcoords="offset points",
            ha="center",
            fontsize=6.6,
            color="#991b1b",
        )
    ax1.set_xticks(xs_a)
    ax1.set_xticklabels([str(r["label"]) for r in valid_a], rotation=24, ha="right", fontsize=7.3)
    ax1.set_ylim(0.0, max(co2_a) * 1.18)
    ax1_r.set_ylim(15.0, 92.0)
    ax1.set_ylabel("Stack Carbon Intensity (g CO2 / MJ Available @ 1285 C)")
    ax1_r.set_ylabel("Dew Point (C) & Available Heat (% HHV)", color="#475569")
    ax1.set_title("32A: Cantera Fuel Comparison (H2 Blends, Biogas, Diesel, Coal, Wood)")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax1_r.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, fontsize=6.9, loc="upper left")
    ax1.grid(axis="y", linestyle=":", alpha=0.45)

    # Panel 32B: Transient kiln retrofit gross energy & CO2 vs Natural Gas across 4 gas kilns
    kilns_32 = (
        ("olsen-50-patent", "#2563eb", "o"),
        ("pnw-hybrid-crossdraft", "#16a34a", "s"),
        ("kahler-salt", "#ea580c", "^"),
        ("example-catenary-gas-kiln", "#7c3aed", "D"),
    )
    retro_fuels = (
        "ng-ch4",
        "h2-20pct",
        "h2-50pct",
        "h2-80pct",
        "green-h2-100pct",
        "biogas-60-40",
        "diesel-2",
    )
    rmap_32 = {
        (str(r["model_id"]), str(r["fuel_id"])): r
        for r in retro_rows
        if r.get("status") == "ok" and r.get("reached")
    }
    fx = list(range(len(retro_fuels)))
    ax2_r = ax2.twinx()
    for mid, col, mk in kilns_32:
        pts_e = [
            (i, float(rmap_32[(mid, fid)]["energy_vs_ng_pct"]))
            for i, fid in enumerate(retro_fuels)
            if (mid, fid) in rmap_32
        ]
        if pts_e:
            ax2.plot(
                [p[0] for p in pts_e],
                [p[1] for p in pts_e],
                color=col,
                marker=mk,
                linewidth=1.9,
                label=f"{mid.replace('example-', 'ex-')} Energy%",
            )
    o50_c = [
        float(rmap_32[("olsen-50-patent", fid)]["co2_vs_ng_pct"])
        if ("olsen-50-patent", fid) in rmap_32
        else 0.0
        for fid in retro_fuels
    ]
    ax2_r.plot(
        fx,
        o50_c,
        color="#334155",
        linestyle=":",
        marker="X",
        markersize=6.5,
        linewidth=2.0,
        label="Stack CO2 vs NG (%)",
    )
    ax2.axhline(0.0, color="#64748b", linestyle="--", linewidth=0.9)
    ax2.set_xticks(fx)
    ax2.set_xticklabels(
        ["NG (CH4)", "H2 20%", "H2 50%", "H2 80%", "H2 100%", "Biogas 60/40", "#2 Diesel"],
        rotation=18,
        ha="right",
        fontsize=7.6,
    )
    ax2.set_ylabel("Change in Cone-10 Gross Energy vs NG (%)")
    ax2_r.set_ylabel("Change in Cone-10 Stack CO2 vs NG (%)", color="#334155")
    ax2.set_title("32B: Real-Kiln Retrofit Firing Transitions (Constant Burner Input)")
    ha, la = ax2.get_legend_handles_labels()
    hb, lb = ax2_r.get_legend_handles_labels()
    ax2.legend(ha + hb, la + lb, fontsize=6.7, loc="upper left")
    ax2.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave32_hydrogen_and_alt_fuels.png", dpi=160)
    plt.close(fig)


def run_wave32() -> int:
    # 32A: Cantera GRI-Mech 3.0 alternative fuel & hydrogen blending matrix (lambda = 1.05)
    alt_specs: list[tuple[str, str, dict[str, float] | gas_mod.Fuel]] = [
        ("ng-ch4", "NG (100% CH4)", gas_mod.natural_gas()),
        ("h2-20pct", "H2 20% / CH4 80%", {"H2": 0.20, "CH4": 0.80}),
        ("h2-50pct", "H2 50% / CH4 50%", {"H2": 0.50, "CH4": 0.50}),
        ("h2-80pct", "H2 80% / CH4 20%", {"H2": 0.80, "CH4": 0.20}),
        ("green-h2-100pct", "Green H2 (100%)", {"H2": 1.00}),
        ("biogas-60-40", "Biogas (60% CH4/40% CO2)", {"CH4": 0.60, "CO2": 0.40}),
        ("propane-c3h8", "Propane (C3H8)", gas_mod.propane()),
        ("diesel-2", "#2 Diesel Oil", gas_mod.reference_fuel(gas_mod.OIL_REFERENCE_BAND, "mid")),
        (
            "coal-bituminous",
            "Bituminous Coal",
            gas_mod.reference_fuel(gas_mod.COAL_REFERENCE_BAND, "mid"),
        ),
        ("wood-12pct", "Dry Wood (12% MC)", gas_mod.wood(0.12, 18.5e6)),
    ]
    fuel_evals_105: list[dict[str, Any]] = []
    for fid, lbl, spec in alt_specs:
        rec = _cantera_fuel_eval(fid, lbl, spec, air_ratio=1.05)
        fuel_evals_105.append(
            {
                "study": "32A-cantera-alternative-fuels",
                "status": "ok",
                "error": None,
                **{k: v for k, v in rec.items() if not k.startswith("_")},
            }
        )
    _write_table(fuel_evals_105, "wave32_cantera_alt_fuels")

    # 32B: Real-kiln transient fuel-transition simulation across 4 catalog kilns (lambda = 1.10)
    retro_evals = {
        fid: _cantera_fuel_eval(fid, lbl, spec, air_ratio=1.10)
        for fid, lbl, spec in alt_specs
        if fid
        in (
            "ng-ch4",
            "h2-20pct",
            "h2-50pct",
            "h2-80pct",
            "green-h2-100pct",
            "biogas-60-40",
            "diesel-2",
        )
    }
    kilns_32 = (
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "kahler-salt",
        "example-catenary-gas-kiln",
    )
    retro_rows: list[dict[str, Any]] = []
    for mid in kilns_32:
        kiln: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        regs, inside_charges = _regions_and_inside(kiln)
        held = firing.charge(kiln.load)
        base_src = _source_for_kiln(kiln)
        ambient_k = float(kiln.site.ambient.kelvin())
        target_k = float(kiln.rating.temperature.kelvin())
        ware_kg = float(si(kiln.load.ware.quantity("[mass]"), "kg"))
        for fid, ev in retro_evals.items():
            row: dict[str, Any] = {
                "study": "32B-kiln-fuel-retrofit-transients",
                "model_id": mid,
                "fuel_id": fid,
                "label": ev["label"],
                "status": "ok",
                "error": None,
            }
            try:
                bsrc = _BlendFlameSource(float(base_src.gross), ev)
                f_obj = firing.fire(
                    regs,
                    bsrc,
                    ambient=ambient_k,
                    target=target_k,
                    held=held,
                    inside=inside_charges,
                    limit_hours=24.0,
                )
                bud = _run_firing_budget(f_obj)
                gmj = float(bud["gross_energy_MJ"] or 0.0)
                fuel_kg = (gmj * 1e6) / float(ev["_ref_hv_j_kg"])
                co2_kg = fuel_kg * float(ev["_co2_kg_per_kg"])
                row.update(
                    {
                        "kind": str(kiln.kind),
                        "ware_kg": round(ware_kg, 1),
                        "reached": bud["reached"],
                        "time_to_target_h": bud["time_to_target_h"],
                        "final_rate_K_per_h": bud["final_rate_K_per_h"],
                        "gross_energy_MJ": bud["gross_energy_MJ"],
                        "ware_efficiency_pct": bud["ware_efficiency_pct"],
                        "fuel_burned_kg": round(fuel_kg, 2),
                        "co2_kg_fire": round(co2_kg, 2),
                        "co2_kg_per_kg_ware": round(co2_kg / max(ware_kg, 1e-6), 3),
                        "flue_dew_point_C": round(float(ev["_dew_c"]), 1),
                    }
                )
            except Exception as exc:
                row["status"] = "error"
                row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
            retro_rows.append(row)

    ng_ref = {
        str(r["model_id"]): r
        for r in retro_rows
        if r.get("status") == "ok" and r["fuel_id"] == "ng-ch4"
    }
    for r in retro_rows:
        if r.get("status") != "ok":
            continue
        ref = ng_ref.get(str(r["model_id"]))
        if ref and float(ref["gross_energy_MJ"]) > 0.0:
            r["energy_vs_ng_pct"] = round(
                100.0 * (float(r["gross_energy_MJ"]) / float(ref["gross_energy_MJ"]) - 1.0), 2
            )
            r["co2_vs_ng_pct"] = round(
                100.0 * (float(r["co2_kg_fire"]) / max(float(ref["co2_kg_fire"]), 1e-9) - 1.0), 2
            )
        else:
            r["energy_vs_ng_pct"] = None
            r["co2_vs_ng_pct"] = None
    _write_table(retro_rows, "wave32_kiln_fuel_retrofits")

    _plot_wave32(fuel_evals_105, retro_rows)
    _write_design_rules()

    ok_a = sum(1 for r in fuel_evals_105 if r.get("status") == "ok")
    ok_b = sum(1 for r in retro_rows if r.get("status") == "ok")
    lines = [
        "## Wave 32 — Hydrogen Blending, Biogas, Diesel & Coal Firing Transitions (Cantera)",
        "",
        f"- **Evaluated:** {ok_a}/{len(fuel_evals_105)} Cantera GRI-Mech 3.0 fuel mixtures"
        f" (`lambda=1.05`, `1285 C`) + {ok_b}/{len(retro_rows)} real `TransientWall` Cone-10 kiln"
        " fuel retrofits.",
        "- **Outputs:** `wave32_cantera_alt_fuels.csv/.json`,"
        " `wave32_kiln_fuel_retrofits.csv/.json`,"
        " `plots/wave32_hydrogen_and_alt_fuels.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 32A — Complete 10-Fuel Cantera Equilibrium & Cone-10 Combustion Matrix",
        "",
        "| Fuel | HHV (MJ/kg) | Wobbe (MJ/Nm3) | Flame (C) | Avail@1285C | Dew Pt (C) "
        "| Flue H2O | eps@1m | g CO2 / MJ Avail |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in fuel_evals_105:
        wob = f"{r['wobbe_MJ_Nm3']:.1f}" if r.get("wobbe_MJ_Nm3") is not None else "-"
        eps_s = f"{r['bordbar_eps_1m_1285C']:.3f}" if r.get("bordbar_eps_1m_1285C") else "-"
        lines.append(
            f"| {r['label']} | {r['hhv_MJ_kg']:.2f} | {wob} | {r['adiabatic_flame_C']:.0f} "
            f"| {r['avail_pct_hhv_1285C']:.1f}% | {r['dew_point_C']:.1f} "
            f"| {r['flue_h2o_pct']:.1f}% | {eps_s} | {r['co2_g_per_MJ_avail']:.1f} |"
        )
    lines.extend(
        [
            "",
            "### 32B — Catalog Gas Kiln Fuel-Retrofit Firing Matrix (`lambda = 1.10`)",
            "",
            "| Model | Retrofit Fuel | Climb (h) | Gross (MJ) | Energy vs NG | CO2 (kg/fire) "
            "| CO2 vs NG | Ware Eff |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in retro_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | {r['label']} | err | - | - | - | - | - |")
            continue
        t_s = f"{r['time_to_target_h']:.2f}" if r["time_to_target_h"] else "STALL"
        es = f"{r['energy_vs_ng_pct']:+.1f}%" if r.get("energy_vs_ng_pct") is not None else "-"
        cs = f"{r['co2_vs_ng_pct']:+.1f}%" if r.get("co2_vs_ng_pct") is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | {r['label']} | {t_s} | {r['gross_energy_MJ']:.0f} "
            f"| {es} | {r['co2_kg_fire']:.1f} | {cs} | {r['ware_efficiency_pct']:.1f}% |"
        )
    _append_summary("<!-- START:WAVE32 -->", "\n".join(lines))
    print(
        f"Wave 32 complete: {ok_a}/{len(fuel_evals_105)} fuels + {ok_b}/{len(retro_rows)} retrofits"
        f" -> {OUT_DIR}"
    )
    return 0


def _wave33_concrete_layer() -> tuple[Layer, Slab]:
    cps_c = (20.0, 99.0, 100.1, 115.0, 200.0, 400.0, 800.0, 1200.0)
    hc_conc = HeatCapacity(
        tuple(tc + 273.15 for tc in cps_c),
        tuple(float(concrete_cp(tc, 3.0)) for tc in cps_c),
    )
    k_conc = Conductivity(
        (293.15, 473.15, 673.15, 873.15, 1073.15),
        (1.60, 1.38, 1.15, 0.96, 0.80),
    )
    in_m = 0.0254
    return Layer("concrete-slab-6in", 6.0 * in_m, k_conc, 2300.0, hc_conc), Slab(
        "concrete-slab-6in", 6.0 * in_m, k_conc
    )


def _wave33_soil_layer() -> tuple[Layer, Slab]:
    hc_soil = HeatCapacity((273.15, 1273.15), (840.0, 840.0))
    k_soil = Conductivity((273.15, 1273.15), (1.0, 1.0))
    return Layer("dry-soil-12in", 12.0 * 0.0254, k_soil, 1600.0, hc_soil), Slab(
        "dry-soil-12in", 12.0 * 0.0254, k_soil
    )


def _wave33_slab_job(
    spec: tuple[str, list[tuple[str, float]], bool, str, float, float, float],
) -> dict[str, Any]:
    floor_id, floor_spec, has_airgap, profile_id, ramp_h, soak_h, cool_h = spec
    in_m = 0.0254
    t_amb = 294.261  # 70 F
    t_peak = 1558.15  # 1285 C Cone 10
    row: dict[str, Any] = {
        "study": "33A-concrete-slab-spalling",
        "floor_id": floor_id,
        "has_airgap": has_airgap,
        "profile_id": profile_id,
        "status": "ok",
        "error": None,
    }
    try:
        conc_layer, conc_slab = _wave33_concrete_layer()
        soil_layer, soil_slab = _wave33_soil_layer()
        surf_down = StillAirSurface("facing_down", 1.5, 0.85)
        brick_layers: list[Layer] = []
        brick_slabs: list[Slab] = []
        for mid_m, thk_in in floor_spec:
            mat = library.material(mid_m)
            dens = si(parse_quantity(mat.density, "[mass] / [length] ** 3"), "kg/m**3")
            assert mat.specific_heat is not None
            hc = HeatCapacity(*mat.specific_heat.to_points())
            brick_layers.append(Layer(mid_m, thk_in * in_m, mat.k, dens, hc))
            brick_slabs.append(Slab(mid_m, thk_in * in_m, mat.k))

        dt = 300.0  # 5 min step
        fire_steps = round((ramp_h + soak_h) * 3600.0 / dt)
        cool_steps = round(cool_h * 3600.0 / dt)
        total_steps = fire_steps + cool_steps
        ramp_steps = round(ramp_h * 3600.0 / dt)

        def _t_chamber(st: int) -> float:
            if st <= ramp_steps:
                return t_amb + (t_peak - t_amb) * (st / max(ramp_steps, 1))
            if st <= fire_steps:
                return t_peak
            dt_cool_h = ((st - fire_steps) * dt) / 3600.0
            return t_amb + (t_peak - t_amb) * math.exp(-dt_cool_h / 14.0)

        slab_at_shutoff_c = t_amb - 273.15
        slab_peak_c = t_amb - 273.15
        peak_flux_w_m2 = 0.0

        if has_airgap:
            tw_floor = TransientWall(brick_layers, surf_down, t_amb, t_amb)
            tw_slab = TransientWall([conc_layer, soil_layer], surf_down, t_amb, t_amb)
            sigma_sb = 5.670374419e-8
            eps_eff = 0.78
            h_vent = 10.0
            for st in range(1, total_steps + 1):
                tc = _t_chamber(st)
                fn_f = tw_floor.prepare(dt)
                res_f = fn_f(tc)
                tw_floor.commit(tc, res_f.surface)
                t_bot = float(res_f.surface)

                def _gap_bal(t_c_top: float, tb: float = t_bot, sig: float = sigma_sb) -> float:
                    return eps_eff * sig * (tb**4 - t_c_top**4) - h_vent * (t_c_top - t_amb)

                t_c_sol = float(brentq(_gap_bal, t_amb - 0.1, max(t_bot, t_amb + 0.1)))  # type: ignore[arg-type]
                fn_s = tw_slab.prepare(dt)
                res_s = fn_s(t_c_sol)
                tw_slab.commit(t_c_sol, res_s.surface)
                c_top_c = t_c_sol - 273.15
                peak_flux_w_m2 = max(peak_flux_w_m2, float(res_s.heat_in) / dt)
                if st == fire_steps:
                    slab_at_shutoff_c = c_top_c
                slab_peak_c = max(slab_peak_c, c_top_c)
            w_ss = solve_wall(brick_slabs, t_peak, t_amb, surf_down)
            ss_bot = float(w_ss.surface)

            def _ss_bal(tc_v: float, sb: float = ss_bot, sig: float = sigma_sb) -> float:
                return eps_eff * sig * (sb**4 - tc_v**4) - h_vent * (tc_v - t_amb)

            steady_slab_c = (
                float(brentq(_ss_bal, t_amb - 0.1, max(ss_bot, t_amb + 0.1))) - 273.15  # type: ignore[arg-type]
            )
        else:
            full_layers = [*brick_layers, conc_layer, soil_layer]
            full_slabs = [*brick_slabs, conc_slab, soil_slab]
            conc_idx = len(brick_layers)
            tw = TransientWall(full_layers, surf_down, t_amb, t_amb)
            i0 = int(np.where(tw.owner == conc_idx - 1)[0][-1])
            i1 = i0 + 1
            for st in range(1, total_steps + 1):
                tc = _t_chamber(st)
                fn = tw.prepare(dt)
                res = fn(tc)
                tw.commit(tc, res.surface)
                t0 = float(tw.temperatures[i0])
                t1 = float(tw.temperatures[i1])
                g0 = float(full_slabs[conc_idx - 1].conductivity.k(t0)) / (0.5 * float(tw.dx[i0]))
                g1 = float(conc_slab.conductivity.k(t1)) / (0.5 * float(tw.dx[i1]))
                t_iface_c = ((t0 * g0 + t1 * g1) / (g0 + g1)) - 273.15
                flux_into_conc = max(0.0, ((t0 - t1) / (1.0 / g0 + 1.0 / g1)))
                peak_flux_w_m2 = max(peak_flux_w_m2, flux_into_conc)
                if st == fire_steps:
                    slab_at_shutoff_c = t_iface_c
                slab_peak_c = max(slab_peak_c, t_iface_c)
            w_ss = solve_wall(full_slabs, t_peak, t_amb, surf_down)
            steady_slab_c = float(w_ss.interfaces[conc_idx - 1]) - 273.15

        if slab_peak_c >= 200.0:
            risk = "HIGH SPALL (>200C)"
        elif slab_peak_c >= 100.0:
            risk = "Caution (100-200C)"
        else:
            risk = "Safe (<100C)"
        row.update(
            {
                "slab_temp_at_shutoff_C": round(slab_at_shutoff_c, 1),
                "slab_peak_post_shutoff_C": round(slab_peak_c, 1),
                "soak_rise_C": round(max(0.0, slab_peak_c - slab_at_shutoff_c), 1),
                "steady_slab_C": round(steady_slab_c, 1),
                "peak_slab_flux_W_m2": round(peak_flux_w_m2, 1),
                "spalling_risk": risk,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave33(slab_rows: list[dict[str, Any]], hvac_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.2, 6.7), constrained_layout=True)

    # Panel 33A: Concrete slab peak interface temperature (EN 1992-1-2 spalling tiers)
    floor_order = (
        "2.5in-dense-direct",
        "4.5in-dense-direct",
        "9.0in-dense-direct",
        "2.5in-ifb-k23-direct",
        "4.5in-ifb-k26-direct",
        "4.5in-dense+2in-promasil",
        "4.5in-dense+2.5in-k23",
        "4.5in-dense+4in-airgap",
    )
    rmap_s = {
        (str(r["floor_id"]), str(r["profile_id"])): r for r in slab_rows if r.get("status") == "ok"
    }
    ys = list(range(len(floor_order)))
    bh = 0.36
    for idx, fid in enumerate(floor_order):
        r10 = rmap_s.get((fid, "studio-10h"))
        r48 = rmap_s.get((fid, "wood-48h"))
        if r10:
            v10 = float(r10["slab_peak_post_shutoff_C"])
            c10 = "#dc2626" if v10 >= 200.0 else ("#f59e0b" if v10 >= 100.0 else "#16a34a")
            ax1.barh(
                idx + bh / 2,
                v10,
                height=bh,
                color=c10,
                alpha=0.88,
                label="10h Studio +12h Soak" if idx == 0 else None,
            )
            ax1.text(
                v10 + 10.0,
                idx + bh / 2,
                f"{v10:.0f}C",
                va="center",
                fontsize=6.8,
                color=c10,
            )
        if r48:
            v48 = float(r48["slab_peak_post_shutoff_C"])
            c48 = "#991b1b" if v48 >= 200.0 else ("#b45309" if v48 >= 100.0 else "#15803d")
            ax1.barh(
                idx - bh / 2,
                v48,
                height=bh,
                color=c48,
                hatch="///",
                edgecolor="#0f172a",
                linewidth=0.5,
                alpha=0.78,
                label="48h Wood +24h Soak" if idx == 0 else None,
            )
            ax1.text(
                v48 + 10.0,
                idx - bh / 2,
                f"{v48:.0f}C",
                va="center",
                fontsize=6.8,
                color="#334155",
            )
    ax1.axvline(100.0, color="#f59e0b", linestyle="--", linewidth=1.2, label="100 C Steam Caution")
    ax1.axvline(
        200.0, color="#dc2626", linestyle="--", linewidth=1.2, label="200 C Explosive Spall"
    )
    max_s = max(
        (float(r["slab_peak_post_shutoff_C"]) for r in slab_rows if r.get("status") == "ok"),
        default=600.0,
    )
    ax1.set_yticks(ys)
    ax1.set_yticklabels(floor_order, fontsize=7.6)
    ax1.invert_yaxis()
    ax1.set_xlim(0.0, max_s * 1.18)
    ax1.set_xlabel("Peak Concrete Slab Surface Temp Incl. Post-Shutoff Soak (C)")
    ax1.set_title("33A: Concrete Kiln-Pad Spalling Risk (EN 1992-1-2 Transient)")
    handles_33 = [
        Line2D([0], [0], color="#64748b", lw=6, label="10h Studio Firing + 12h Soak"),
        Line2D([0], [0], color="#475569", lw=6, alpha=0.6, label="48h Long Wood Soak (Hatched)"),
        Line2D([0], [0], color="#f59e0b", linestyle="--", label="100 C Steam Caution"),
        Line2D([0], [0], color="#dc2626", linestyle="--", label="200 C High Spalling Risk"),
    ]
    ax1.legend(handles=handles_33, fontsize=7.0, loc="lower right")
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    # Panel 33B: Studio kiln-room HVAC cooling load & required ventilation CFM
    s_hv = sorted(hvac_rows, key=lambda r: float(r["min_cfm_10C"]))
    hy = list(range(len(s_hv)))
    cfms = [float(r["min_cfm_10C"]) for r in s_hv]
    cols_h = [FAMILY_COLORS.get(str(r["kind"]), "#334155") for r in s_hv]
    ax2.barh(hy, cfms, color=cols_h, height=0.64, alpha=0.9)
    max_cfm = max(cfms or [1000.0])
    for idx, r in enumerate(s_hv):
        cf = float(r["min_cfm_10C"])
        ax2.text(
            cf * 1.12,
            idx,
            f"{cf:,.0f} CFM | {r['total_room_load_kW']:.1f}kW ({r['cooling_tons']:.1f}T)",
            va="center",
            fontsize=6.9,
            color="#0f172a",
        )
    ax2.set_xscale("log")
    ax2.set_xlim(max(min(cfms or [50.0]) * 0.6, 50.0), max_cfm * 6.2)
    ax2.set_yticks(hy)
    ax2.set_yticklabels([str(r["model_id"]).replace("example-", "ex-") for r in s_hv], fontsize=7.6)
    ax2.set_xlabel("Minimum Room Exhaust Flow for <= +10 C Studio Rise (CFM, log scale)")
    ax2.set_title("33B: Studio Kiln-Room Thermal Load & HVAC Sizing (4,000 cu ft Room)")
    ax2.grid(axis="x", which="both", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave33_slab_spalling_and_studio_hvac.png", dpi=160)
    plt.close(fig)


def run_wave33() -> int:
    # 33A: Concrete foundation transient spalling & post-shutoff soak-through (8 builds x 2 firings)
    floors: list[tuple[str, list[tuple[str, float]], bool]] = [
        ("2.5in-dense-direct", [("firebrick-high-duty-jet-dp", 2.5)], False),
        ("4.5in-dense-direct", [("firebrick-high-duty-jet-dp", 4.5)], False),
        ("9.0in-dense-direct", [("firebrick-high-duty-jet-dp", 9.0)], False),
        ("2.5in-ifb-k23-direct", [("ifb-k23", 2.5)], False),
        ("4.5in-ifb-k26-direct", [("ifb-k26", 4.5)], False),
        (
            "4.5in-dense+2in-promasil",
            [("firebrick-high-duty-jet-dp", 4.5), ("calcium-silicate-promasil-1100", 2.0)],
            False,
        ),
        (
            "4.5in-dense+2.5in-k23",
            [("firebrick-high-duty-jet-dp", 4.5), ("ifb-k23", 2.5)],
            False,
        ),
        ("4.5in-dense+4in-airgap", [("firebrick-high-duty-jet-dp", 4.5)], True),
    ]
    profiles = (
        ("studio-10h", 10.0, 1.0, 12.0),
        ("wood-48h", 48.0, 4.0, 24.0),
    )
    specs_a = [
        (fid, fspec, gap, pid, rh, sh, ch)
        for fid, fspec, gap in floors
        for pid, rh, sh, ch in profiles
    ]
    workers_a = max(1, min(len(specs_a), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_a) as pool:
        slab_rows = list(pool.map(_wave33_slab_job, specs_a))
    _write_table(slab_rows, "wave33_concrete_slab_spalling")

    # 33B: Kiln-room HVAC heat load & room temperature rise (20 x 20 x 10 ft = 4,000 cu ft room)
    w1 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave1_catalog_baseline.json").read_text("utf-8"))
        if r.get("status") == "ok"
    }
    w24 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave24_ventilation_and_makeup_air.json").read_text("utf-8"))
        if r.get("status") == "ok"
    }
    w27 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave27_chimney_thermal_audit.json").read_text("utf-8"))
        if r.get("status") == "ok"
    }
    air_prod = gas_mod.still_air(294.261)
    rho_air, _, _, cp_air = air_prod.props(294.261)
    room_ft3 = 4000.0
    studio_mids = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "electric-car-45",
        "kahler-salt",
        "olsen-kit-16",
        "olsen-kit-24",
        "olsen-50-patent",
        "olsen-50-car",
        "kaneko-car",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
    )
    hvac_rows: list[dict[str, Any]] = []
    for mid in studio_mids:
        r1 = w1[mid]
        r24 = w24.get(mid)
        r27 = w27.get(mid)
        shell_kw = float(r1["steady_loss_W"]) / 1000.0
        chim_kw = 0.5 * float(r27["stack_heat_loss_kW"]) if r27 else 0.0
        spill_kw = 0.05 * float(r24["exhaust_plume_kW"]) if r24 else 0.0
        tot_kw = shell_kw + chim_kw + spill_kw

        def _dt_ach(ach: float, kw_tot: float = tot_kw) -> float:
            m_dot = (room_ft3 * ach * FT3_M3 / 3600.0) * rho_air
            return (kw_tot * 1000.0) / max(m_dot * cp_air, 1e-6)

        m_req_10c = (tot_kw * 1000.0) / (cp_air * 10.0)
        cfm_10c = (m_req_10c / rho_air) / FT3_M3 * 60.0
        ach_10c = (cfm_10c * 60.0) / room_ft3
        hvac_rows.append(
            {
                "study": "33B-studio-hvac-heat-load",
                "model_id": mid,
                "kind": r1["kind"],
                "status": "ok",
                "shell_loss_kW": round(shell_kw, 2),
                "chimney_room_kW": round(chim_kw, 2),
                "plume_spill_kW": round(spill_kw, 2),
                "total_room_load_kW": round(tot_kw, 2),
                "btu_hr": round(tot_kw * 3412.14, 0),
                "cooling_tons": round(tot_kw / 3.51685, 2),
                "dt_4ach_C": round(_dt_ach(4.0), 1),
                "dt_8ach_C": round(_dt_ach(8.0), 1),
                "dt_15ach_C": round(_dt_ach(15.0), 1),
                "dt_30ach_C": round(_dt_ach(30.0), 1),
                "min_cfm_10C": round(cfm_10c, 0),
                "min_ach_10C": round(ach_10c, 1),
            }
        )
    _write_table(hvac_rows, "wave33_studio_hvac_loads")

    _plot_wave33(slab_rows, hvac_rows)
    _write_design_rules()

    ok_a = sum(1 for r in slab_rows if r.get("status") == "ok")
    lines = [
        "## Wave 33 — Concrete Foundation Spalling (EN 1992-1-2) & Studio Kiln-Room HVAC",
        "",
        f"- **Evaluated:** {ok_a}/{len(slab_rows)} transient 6-in moist concrete + 12-in soil"
        f" slab simulations (`studio-10h` & `wood-48h` incl. post-shutoff soak) + {len(hvac_rows)}"
        " studio kiln-room HVAC cooling/ACH sizing cases.",
        "- **Outputs:** `wave33_concrete_slab_spalling.csv/.json`,"
        " `wave33_studio_hvac_loads.csv/.json`,"
        " `plots/wave33_slab_spalling_and_studio_hvac.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 33A — Concrete Kiln-Pad Spalling Risk (`EN 1992-1-2:2004 §3.3.2`)",
        "",
        "| Floor Build | Profile | Shutoff (C) | Peak Post-Soak (C) | Soak Rise "
        "| Steady (C) | Peak Flux (W/m2) | Spall Risk |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in slab_rows:
        if r.get("status") != "ok":
            lines.append(f"| {r['floor_id']} | {r['profile_id']} | err | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{r['floor_id']}` | `{r['profile_id']}` | {r['slab_temp_at_shutoff_C']:.1f} "
            f"| {r['slab_peak_post_shutoff_C']:.1f} | +{r['soak_rise_C']:.1f} "
            f"| {r['steady_slab_C']:.1f} | {r['peak_slab_flux_W_m2']:.0f} "
            f"| {r['spalling_risk']} |"
        )
    lines.extend(
        [
            "",
            "### 33B — Studio Kiln-Room Thermal Load (`4,000 cu ft` Room, `21 C` Ambient)",
            "",
            "| Model | Kind | Shell (kW) | Stack (kW) | Total (kW) | Tons "
            "| dT @ 8 ACH | dT @ 15 ACH | CFM for <=10C | ACH |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in hvac_rows:
        lines.append(
            f"| `{r['model_id']}` | {r['kind']} | {r['shell_loss_kW']:.1f} "
            f"| {r['chimney_room_kW']:.1f} | {r['total_room_load_kW']:.1f} "
            f"| {r['cooling_tons']:.2f} | +{r['dt_8ach_C']:.1f} C | +{r['dt_15ach_C']:.1f} C "
            f"| {r['min_cfm_10C']:,.0f} | {r['min_ach_10C']:.1f} |"
        )
    _append_summary("<!-- START:WAVE33 -->", "\n".join(lines))
    print(f"Wave 33 complete: {ok_a}/{len(slab_rows)} slabs + {len(hvac_rows)} hvac -> {OUT_DIR}")
    return 0


class _RecuperatedFlameSource:
    """Dynamic counter-flow flue recuperator warming combustion air up to T_preheat at Cone 10."""

    def __init__(
        self,
        gross_w: float,
        prod: gas_mod.Products,
        ref_hv_j_kg: float,
        t_preheat_k: float,
        t_amb_k: float,
    ) -> None:
        self.gross = float(gross_w)
        self._prod = prod
        self._rate = float(gross_w) / ref_hv_j_kg
        self._t_amb = float(t_amb_k)
        self._eps = max(0.0, (float(t_preheat_k) - self._t_amb) / max(1558.15 - self._t_amb, 1.0))

    def kept(self, chamber: float) -> float:
        t_air_c = self._t_amb + self._eps * max(0.0, float(chamber) - self._t_amb)
        dh_air = self._prod.air * (self._prod.h_air(t_air_c) - self._prod.h_air(self._t_amb))
        return max(0.0, self._rate * (self._prod.released(chamber) + dh_air))


class _OxyFlameSource:
    """Oxygen-enriched combustion table source at fixed burner fuel gross power."""

    def __init__(self, gross_w: float, eval_rec: dict[str, Any]) -> None:
        self.gross = float(gross_w)
        self._temps: np.ndarray = eval_rec["_temps"]
        self._enthalpy: np.ndarray = eval_rec["_enthalpy"]
        self._reactants = float(eval_rec["_reactants"])
        self._mass_prod = float(eval_rec["_mass_prod"])
        self._rate = float(gross_w) / float(eval_rec["_ref_hv_j_kg"])

    def kept(self, chamber: float) -> float:
        rel = self._reactants - self._mass_prod * float(
            np.interp(chamber, self._temps, self._enthalpy)
        )
        return max(0.0, self._rate * rel)


def _eval_oxy_fuel(
    fuel_id: str, species: str, o2_pct: int, t_amb: float = 294.261
) -> dict[str, Any]:
    import cantera as ct  # pyright: ignore[reportMissingTypeStubs]

    g = ct.Solution("gri30.yaml")
    o2_frac = float(o2_pct) / 100.0
    oxidizer: dict[str, float] = (
        {"O2": 1.0} if o2_pct >= 100 else {"O2": o2_frac, "N2": 1.0 - o2_frac}
    )
    g.TP = t_amb, gas_mod.ATM
    g.set_equivalence_ratio(1.0 / 1.05, {species: 1.0}, oxidizer)
    y_fuel = float(g.Y[g.species_index(species)])
    mass_prod = 1.0 / y_fuel
    reactants = float(g.enthalpy_mass) / y_fuel
    x0 = g.X.copy()
    temps = np.arange(250.0, 3401.0, 25.0)
    iw, ic = (g.species_index(n) for n in ("H2O", "CO2"))
    h_l: list[float] = []
    xw_l: list[float] = []
    xc_l: list[float] = []
    for t in temps:
        g.TPX = float(t), gas_mod.ATM, x0
        g.equilibrate("TP")
        h_l.append(float(g.enthalpy_mass))
        xw_l.append(float(g.X[iw]))
        xc_l.append(float(g.X[ic]))
    enthalpy = np.array(h_l)

    def _rel(t_k: float) -> float:
        return float(reactants - mass_prod * float(np.interp(t_k, temps, enthalpy)))

    adiab_k = float(brentq(_rel, 600.0, 3380.0))  # type: ignore[arg-type]
    f_obj = gas_mod.natural_gas() if species == "CH4" else gas_mod.propane()
    ref_hv = float(f_obj.hhv)
    avail_1285 = float(reactants - mass_prod * float(np.interp(1558.15, temps, enthalpy)))
    xw_1285 = float(np.interp(1558.15, temps, xw_l))
    xc_1285 = float(np.interp(1558.15, temps, xc_l))
    dew_c = _water_dew_point_c(xw_1285, gas_mod.ATM)
    return {
        "study": "34B-oxy-cantera",
        "fuel_id": fuel_id,
        "o2_pct": o2_pct,
        "status": "ok",
        "adiabatic_flame_C": round(adiab_k - 273.15, 1),
        "mass_prod_kg_kg": round(mass_prod, 2),
        "avail_pct_hhv_1285C": round(100.0 * avail_1285 / ref_hv, 1),
        "flue_h2o_pct": round(100.0 * xw_1285, 1),
        "flue_co2_pct": round(100.0 * xc_1285, 1),
        "dew_point_C": round(dew_c, 1),
        "co2_kg_per_kg_fuel": round(
            44.0095 / 16.043 if species == "CH4" else 3 * 44.0095 / 44.096, 3
        ),
        "_temps": temps,
        "_enthalpy": enthalpy,
        "_reactants": reactants,
        "_mass_prod": mass_prod,
        "_ref_hv_j_kg": ref_hv,
    }


def _plot_wave34(
    recup_kiln: list[dict[str, Any]],
    oxy_can: list[dict[str, Any]],
    oxy_kiln: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.2, 6.7), constrained_layout=True)

    # Panel 34A: Dynamic air-preheating fuel & CO2 savings across 4 gas kilns
    kiln_styles = (
        ("olsen-50-patent", "#2563eb", "o"),
        ("pnw-hybrid-crossdraft", "#16a34a", "s"),
        ("kahler-salt", "#ea580c", "^"),
        ("example-catenary-gas-kiln", "#7c3aed", "D"),
    )
    end_pts_a: list[tuple[float, str, str]] = []
    for mid, col, mk in kiln_styles:
        sub = sorted(
            [r for r in recup_kiln if r["model_id"] == mid and r.get("status") == "ok"],
            key=lambda r: int(r["preheat_C"]),
        )
        if not sub:
            continue
        xs = [int(r["preheat_C"]) for r in sub]
        ys = [float(r["fuel_saved_pct"] or 0.0) for r in sub]
        ax1.plot(xs, ys, color=col, marker=mk, linewidth=2.0, label=mid.replace("example-", "ex-"))
        pb_s = f"{sub[-1]['payback_firings']:.0f}f" if sub[-1].get("payback_firings") else "-"
        end_pts_a.append(
            (ys[-1], f"{mid.replace('example-', 'ex-')} (-{ys[-1]:.1f}%, {pb_s})", col)
        )
    end_pts_a.sort(key=lambda item: item[0])
    placed_a: list[float] = []
    for y_raw, txt, col in end_pts_a:
        y_lbl = y_raw
        for py in placed_a:
            if abs(y_lbl - py) < 2.1:
                y_lbl = py + 2.1
        placed_a.append(y_lbl)
        ax1.annotate(
            txt,
            xy=(800.0, y_raw),
            xytext=(818.0, y_lbl),
            va="center",
            fontsize=6.8,
            color=col,
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_lbl - y_raw) > 0.6
            else None,
        )
    ax1.axvline(600.0, color="#0891b2", linestyle="--", linewidth=1.1, label="600 C Metallic Limit")
    ax1.set_xticks([21, 200, 400, 600, 800])
    ax1.set_xlim(0.0, 1140.0)
    max_y34a = max(
        (float(r["fuel_saved_pct"] or 20.0) for r in recup_kiln if r.get("status") == "ok"),
        default=40.0,
    )
    ax1.set_ylim(-2.0, max(max_y34a, placed_a[-1] if placed_a else max_y34a) * 1.15)
    ax1.set_xlabel("Cone-10 Combustion Air Preheat Temperature (C)")
    ax1.set_ylabel("Cone-10 Fuel & Stack CO2 Saved vs Unpreheated Firing (%)")
    ax1.set_title("34A: Waste-Heat Air Recuperation (Metallic <=600C, Ceramic 800C)")
    ax1.legend(fontsize=7.1, loc="upper left")
    ax1.grid(True, linestyle=":", alpha=0.45)

    # Panel 34B: Oxy-fuel enrichment (21% -> 100% O2) available heat, fuel saved & flame temp
    ax2_r = ax2.twinx()
    ng_sub = sorted(
        [r for r in oxy_can if r.get("study") == "34B-oxy-cantera" and r["fuel_id"] == "ng-ch4"],
        key=lambda r: int(r["o2_pct"]),
    )
    o2xs = [int(r["o2_pct"]) for r in ng_sub]
    avys = [float(r["avail_pct_hhv_1285C"]) for r in ng_sub]
    fl_t = [float(r["adiabatic_flame_C"]) for r in ng_sub]
    ax2.plot(
        o2xs,
        avys,
        color="#2563eb",
        marker="o",
        linewidth=2.1,
        label="NG Available Heat @ 1285C (% HHV)",
    )
    ax2_r.plot(
        o2xs,
        fl_t,
        color="#dc2626",
        marker="^",
        linestyle="--",
        linewidth=2.0,
        label="NG Adiabatic Flame Temp (C)",
    )
    for mid, col, mk in (("kahler-salt", "#ea580c", "s"), ("olsen-50-patent", "#16a34a", "D")):
        sub = sorted(
            [r for r in oxy_kiln if r["model_id"] == mid and r.get("status") == "ok"],
            key=lambda r: int(r["o2_pct"]),
        )
        if sub:
            ax2.plot(
                [int(r["o2_pct"]) for r in sub],
                [float(r["fuel_saved_pct"] or 0.0) for r in sub],
                color=col,
                marker=mk,
                linewidth=1.9,
                label=f"{mid} Cone-10 Fuel Saved (%)",
            )
    ax2_r.axhline(
        2400.0, color="#991b1b", linestyle=":", linewidth=1.2, label="2400 C Hot-Spot Limit"
    )
    ax2.set_xticks([21, 25, 30, 40, 60, 100])
    ax2.set_xlabel("Oxidizer Oxygen Enrichment (% O2 by Volume)")
    ax2.set_ylabel("Available Heat (% HHV) & Kiln Fuel Saved (%)")
    ax2_r.set_ylabel("Adiabatic Flame Temperature (C)", color="#dc2626")
    ax2.set_title("34B: Oxy-Fuel Enrichment (21% Air -> 100% O2 Firing Efficiency & Flame T)")
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, fontsize=6.9, loc="lower right")
    ax2.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave34_recuperation_and_oxyfuel.png", dpi=160)
    plt.close(fig)


def run_wave34() -> int:
    t_amb = 294.261
    # 34A: Thermodynamic + real TransientWall recuperation (21..800 C preheat)
    recup_rows: list[dict[str, Any]] = []
    preheats_c = (21, 200, 400, 600, 800)
    for fid, fobj in (
        ("ng-ch4", gas_mod.natural_gas()),
        ("propane-c3h8", gas_mod.propane()),
        ("wood-12pct", gas_mod.wood(0.12, 18.5e6)),
    ):
        prod = gas_mod.products(fobj, 1.10, t_amb)
        stoich = gas_mod.products(fobj, 1.0, t_amb)
        ref_hv = float(fobj.hhv) if fobj.hhv > 0.0 else float(stoich.net_heat)
        av_base = float(prod.released(1558.15))
        for pc in preheats_c:
            tk = max(t_amb, float(pc) + 273.15)
            dh = float(prod.air * (prod.h_air(tk) - prod.h_air(t_amb)))
            av = av_base + dh

            def _rel_rec(t_k: float, pr: gas_mod.Products = prod, d: float = dh) -> float:
                return float(pr.released(t_k) + d)

            adiab_k = float(brentq(_rel_rec, 600.0, 2900.0))  # type: ignore[arg-type]
            recup_rows.append(
                {
                    "study": "34A-fuel-preheat",
                    "model_id": fid,
                    "preheat_C": pc,
                    "status": "ok",
                    "error": None,
                    "recup_effectiveness_pct": round(100.0 * (tk - t_amb) / (1558.15 - t_amb), 1),
                    "adiabatic_flame_C": round(adiab_k - 273.15, 1),
                    "avail_pct_hhv_1285C": round(100.0 * av / ref_hv, 1),
                    "fuel_saved_pct": round(100.0 * (1.0 - av_base / av), 2),
                }
            )

    recup_kiln_rows: list[dict[str, Any]] = []
    kilns_34a = (
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "kahler-salt",
        "example-catenary-gas-kiln",
    )
    for mid in kilns_34a:
        kiln: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        regs, inside_charges = _regions_and_inside(kiln)
        held = firing.charge(kiln.load)
        base_src = _source_for_kiln(kiln)
        ambient_k = float(kiln.site.ambient.kelvin())
        target_k = float(kiln.rating.temperature.kelvin())
        fstr = str(kiln.burners.fuel.text()).lower()
        fobj = gas_mod.propane() if "prop" in fstr else gas_mod.natural_gas()
        prod = gas_mod.products(fobj, 1.10, ambient_k)
        ref_hv = float(fobj.hhv)
        co2_per_mj = (
            2.743 / (gas_mod.natural_gas().hhv / 1e6)
            if "prop" not in fstr
            else 2.994 / (gas_mod.propane().hhv / 1e6)
        )
        for pc in preheats_c:
            tk = max(ambient_k, float(pc) + 273.15)
            rsrc = _RecuperatedFlameSource(float(base_src.gross), prod, ref_hv, tk, ambient_k)
            f_obj = firing.fire(
                regs,
                rsrc,
                ambient=ambient_k,
                target=target_k,
                held=held,
                inside=inside_charges,
                limit_hours=24.0,
            )
            bud = _run_firing_budget(f_obj)
            gmj = float(bud["gross_energy_MJ"] or 0.0)
            recup_kiln_rows.append(
                {
                    "study": "34A-kiln-recuperation",
                    "model_id": mid,
                    "preheat_C": pc,
                    "status": "ok",
                    "error": None,
                    "kind": str(kiln.kind),
                    "fuel_type": _fuel_type(kiln),
                    "reached": bud["reached"],
                    "time_to_target_h": bud["time_to_target_h"],
                    "gross_energy_MJ": bud["gross_energy_MJ"],
                    "ware_efficiency_pct": bud["ware_efficiency_pct"],
                    "cost_usd": round(_cost_from_gross(kiln, gmj), 2),
                    "co2_kg_fire": round(gmj * co2_per_mj, 2),
                }
            )
    ref_r34 = {str(r["model_id"]): r for r in recup_kiln_rows if int(r["preheat_C"]) == 21}
    for r in recup_kiln_rows:
        ref = ref_r34[str(r["model_id"])]
        gmj = float(r["gross_energy_MJ"])
        rgmj = float(ref["gross_energy_MJ"])
        sav_usd = float(ref["cost_usd"]) - float(r["cost_usd"])
        capex = (
            3500.0 if int(r["preheat_C"]) > 600 else (1500.0 if int(r["preheat_C"]) > 21 else 0.0)
        )
        r["fuel_saved_pct"] = round(100.0 * (1.0 - gmj / max(rgmj, 1e-9)), 2)
        r["co2_saved_kg_fire"] = round(float(ref["co2_kg_fire"]) - float(r["co2_kg_fire"]), 2)
        r["cost_saved_usd_fire"] = round(sav_usd, 2)
        r["payback_firings"] = round(capex / sav_usd, 1) if sav_usd > 0.01 and capex > 0 else None
    all_34a = [*recup_rows, *recup_kiln_rows]
    _write_table(all_34a, "wave34_air_preheat_recuperation")

    # 34B: Oxy-fuel enrichment (21..100% O2) Cantera + real TransientWall kiln runs
    o2_levels = (21, 25, 30, 40, 60, 100)
    oxy_can_rows: list[dict[str, Any]] = []
    for fid, sp in (("ng-ch4", "CH4"), ("propane-c3h8", "C3H8")):
        ev21 = _eval_oxy_fuel(fid, sp, 21, t_amb)
        m21 = float(ev21["mass_prod_kg_kg"])
        for o2_p in o2_levels:
            ev = ev21 if o2_p == 21 else _eval_oxy_fuel(fid, sp, o2_p, t_amb)
            ev["flue_mass_vs_air_pct"] = round(100.0 * float(ev["mass_prod_kg_kg"]) / m21, 1)
            oxy_can_rows.append(ev)

    oxy_lookup = {(str(r["fuel_id"]), int(r["o2_pct"])): r for r in oxy_can_rows}
    oxy_kiln_rows: list[dict[str, Any]] = []
    for mid in ("olsen-50-patent", "kahler-salt"):
        kiln = build.load(RESOLVED_DIR / f"{mid}.yaml")
        regs, inside_charges = _regions_and_inside(kiln)
        held = firing.charge(kiln.load)
        base_src = _source_for_kiln(kiln)
        ambient_k = float(kiln.site.ambient.kelvin())
        target_k = float(kiln.rating.temperature.kelvin())
        fstr = str(kiln.burners.fuel.text()).lower()
        fid_k = "propane-c3h8" if "prop" in fstr else "ng-ch4"
        for o2_p in o2_levels:
            ev = oxy_lookup[(fid_k, o2_p)]
            osrc = _OxyFlameSource(float(base_src.gross), ev)
            f_obj = firing.fire(
                regs,
                osrc,
                ambient=ambient_k,
                target=target_k,
                held=held,
                inside=inside_charges,
                limit_hours=24.0,
            )
            bud = _run_firing_budget(f_obj)
            gmj = float(bud["gross_energy_MJ"] or 0.0)
            fuel_kg = (gmj * 1e6) / float(ev["_ref_hv_j_kg"])
            co2_kg = fuel_kg * float(ev["co2_kg_per_kg_fuel"])
            oxy_kiln_rows.append(
                {
                    "study": "34B-oxy-kiln",
                    "model_id": mid,
                    "fuel_id": fid_k,
                    "o2_pct": o2_p,
                    "status": "ok",
                    "reached": bud["reached"],
                    "time_to_target_h": bud["time_to_target_h"],
                    "gross_energy_MJ": bud["gross_energy_MJ"],
                    "ware_efficiency_pct": bud["ware_efficiency_pct"],
                    "adiabatic_flame_C": ev["adiabatic_flame_C"],
                    "co2_kg_fire": round(co2_kg, 2),
                    "cost_usd": round(_cost_from_gross(kiln, gmj), 2),
                }
            )
    ref_o34 = {str(r["model_id"]): r for r in oxy_kiln_rows if int(r["o2_pct"]) == 21}
    for r in oxy_kiln_rows:
        ref = ref_o34[str(r["model_id"])]
        r["fuel_saved_pct"] = round(
            100.0 * (1.0 - float(r["gross_energy_MJ"]) / max(float(ref["gross_energy_MJ"]), 1e-9)),
            2,
        )
        r["co2_saved_kg_fire"] = round(float(ref["co2_kg_fire"]) - float(r["co2_kg_fire"]), 2)

    oxy_clean = [
        {k: v for k, v in r.items() if not k.startswith("_")} for r in oxy_can_rows
    ] + oxy_kiln_rows
    _write_table(oxy_clean, "wave34_oxy_fuel_enrichment")

    _plot_wave34(recup_kiln_rows, oxy_clean, oxy_kiln_rows)
    _write_design_rules()

    lines = [
        "## Wave 34 — Flue-Gas Air Preheating Recuperation & Oxy-Fuel Enrichment",
        "",
        f"- **Evaluated:** {len(all_34a)} air-preheating thermodynamic & dynamic `TransientWall`"
        f" recuperation runs (`21..800 C`) + {len(oxy_clean)} oxygen-enrichment runs"
        " (`21..100% O2`).",
        "- **Outputs:** `wave34_air_preheat_recuperation.csv/.json`,"
        " `wave34_oxy_fuel_enrichment.csv/.json`, `plots/wave34_recuperation_and_oxyfuel.png`,"
        " and updated `DESIGN_RULES.md`.",
        "",
        "### 34A — Dynamic Counter-Flow Recuperation Across 4 Gas Kilns (`21 -> 800 C`)",
        "",
        "| Model | Preheat (C) | Climb (h) | Gross (MJ) | Fuel Saved (%) "
        "| CO2 Saved (kg) | Cost Saved ($) | Payback (fires) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in recup_kiln_rows:
        pb = f"{r['payback_firings']:.0f}" if r.get("payback_firings") else "-"
        lines.append(
            f"| `{r['model_id']}` | {r['preheat_C']} | {r['time_to_target_h']:.2f} "
            f"| {r['gross_energy_MJ']:.0f} | -{r['fuel_saved_pct']:.1f}% "
            f"| {r['co2_saved_kg_fire']:.1f} | ${r['cost_saved_usd_fire']:.2f} | {pb} |"
        )
    lines.extend(
        [
            "",
            "### 34B — Cantera Oxy-Fuel Enrichment (`21 -> 100% O2`) & Kiln Firing",
            "",
            "| Model | Fuel | O2 (%) | Flame (C) | Climb (h) | Gross (MJ) "
            "| Fuel Saved (%) | CO2 Saved (kg) |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in oxy_kiln_rows:
        lines.append(
            f"| `{r['model_id']}` | {r['fuel_id']} | {r['o2_pct']}% "
            f"| {r['adiabatic_flame_C']:.0f} | {r['time_to_target_h']:.2f} "
            f"| {r['gross_energy_MJ']:.0f} | -{r['fuel_saved_pct']:.1f}% "
            f"| {r['co2_saved_kg_fire']:.1f} |"
        )
    _append_summary("<!-- START:WAVE34 -->", "\n".join(lines))
    print(f"Wave 34 complete: {len(all_34a)} recup + {len(oxy_clean)} oxy -> {OUT_DIR}")
    return 0


def _wave35_shelf_job(spec: tuple[str, str, dict[str, str] | None, float]) -> dict[str, Any]:
    mid, variant, changes, base_shelf_lb = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "35A-shelf-conversion",
        "model_id": mid,
        "variant": variant,
        "base_shelf_lb": round(base_shelf_lb, 1),
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.varied(p, changes, basis="wave35-sic")
        kind = build.kind_of(kiln)
        firing_obj = kind.fire(kiln)
        bud = _run_firing_budget(firing_obj)
        ware_kg = float(si(kiln.load.ware.quantity("[mass]"), "kg"))
        shelves_kg = float(si(kiln.load.shelves.quantity("[mass]"), "kg"))
        gmj = float(bud["gross_energy_MJ"] or 0.0)
        ft = _fuel_type(kiln)
        if ft == "electric":
            co2_per_mj = 0.386 / 3.6
        elif ft == "natural-gas":
            co2_per_mj = 2.743 / (float(gas_mod.natural_gas().hhv) / 1e6)
        elif ft == "propane":
            co2_per_mj = 2.994 / (float(gas_mod.propane().hhv) / 1e6)
        else:
            co2_per_mj = 0.0
        cost_usd = _cost_from_gross(kiln, gmj)
        co2_kg = gmj * co2_per_mj
        row.update(
            {
                "kind": str(kiln.kind),
                "fuel_type": ft,
                "ware_kg": round(ware_kg, 1),
                "shelves_kg": round(shelves_kg, 1),
                "shelf_to_ware_ratio": round(shelves_kg / max(ware_kg, 1e-6), 3),
                "reached": bud["reached"],
                "time_to_target_h": bud["time_to_target_h"],
                "gross_energy_MJ": bud["gross_energy_MJ"],
                "ware_efficiency_pct": bud["ware_efficiency_pct"],
                "mj_per_kg_ware": round(gmj / max(ware_kg, 1e-6), 3),
                "cost_usd": round(cost_usd, 2),
                "cost_per_kg_ware_usd": round(cost_usd / max(ware_kg, 1e-6), 4),
                "co2_kg_fire": round(co2_kg, 2),
                "co2_kg_per_kg_ware": round(co2_kg / max(ware_kg, 1e-6), 4),
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _wave35_ware_lag_job(spec: tuple[int, int]) -> dict[str, Any]:
    wall_mm, rate_c_h = spec
    row: dict[str, Any] = {
        "study": "35B-ware-core-lag",
        "wall_mm": wall_mm,
        "half_thickness_mm": round(wall_mm / 2.0, 1),
        "rate_C_h": rate_c_h,
        "status": "ok",
        "error": None,
    }
    try:
        m_ware = library.material("firebrick-medium-duty-smithfield")
        rho_ware = float(si(parse_quantity(m_ware.density, "[mass] / [length] ** 3"), "kg/m**3"))
        assert m_ware.specific_heat is not None
        hc_ware = HeatCapacity(*m_ware.specific_heat.to_points())

        t_amb = 294.261
        t_target = 1558.15  # 1285 C Cone 10
        l_half = wall_mm / 2000.0
        layer = Layer("stoneware-body", l_half, m_ware.k, rho_ware, hc_ware)
        tw = TransientWall(
            [layer],
            FixedSurface(0.0),
            t_amb,
            t_amb,
            max_cell=min(0.001, l_half / 12.0),
            min_cells=12,
        )
        air_ht = gas_mod.still_air(t_amb)

        def _ware_coeff(ts_k: float, tg_k: float) -> float:
            h_r = radiation_coefficient(0.85, ts_k, tg_k)
            dt_abs = abs(tg_k - ts_k)
            if dt_abs < 1e-6:
                return h_r
            t_film = 0.5 * (ts_k + tg_k)
            rho_a, mu_a, k_a, cp_a = air_ht.props(t_film)
            nu_a = mu_a / rho_a
            alpha_a = k_a / (rho_a * cp_a)
            pr_a = (cp_a * mu_a) / k_a
            ra_a = (9.80665 * (1.0 / t_film) * dt_abs * (0.25**3)) / (nu_a * alpha_a)
            return nusselt("vertical", ra_a, pr_a) * k_a / 0.25 + h_r

        dt = 15.0
        rate_k_s = rate_c_h / 3600.0
        n_ramp = math.ceil((t_target - t_amb) / (rate_k_s * dt))

        t_s = t_amb
        snap_573: dict[str, float] | None = None
        max_dt_sc = 0.0
        max_sig_mpa = 0.0
        k2s_1285 = 0.0
        dt_1285 = 0.0
        biot_1285 = 0.0
        sig_1285 = 0.0
        e_alpha_nu = (45000.0 * 6.0e-6) / (1.0 - 0.22)

        for step in range(1, n_ramp + 1):
            t_kiln = min(t_target, t_amb + step * rate_k_s * dt)
            step_fn = tw.prepare(dt)
            a, b = tw.heat_in_line(dt)
            h_in = _ware_coeff(t_s, t_kiln)
            for _ in range(4):
                h_in = _ware_coeff(t_s, t_kiln)
                g_film = h_in * dt
                t_s = (g_film * t_kiln - a) / (b + g_film)
            sr = step_fn(t_s)
            tw.commit(t_s, sr.surface)
            t_core = float(sr.surface)
            t_mean = float(np.average(tw.temperatures, weights=tw.volume))
            dt_sc = t_s - t_core
            dt_kc = t_kiln - t_core
            sig_mpa = e_alpha_nu * max(0.0, t_mean - t_core)
            max_dt_sc = max(max_dt_sc, dt_sc)
            max_sig_mpa = max(max_sig_mpa, sig_mpa)
            k_ware = float(m_ware.k.k(0.5 * (t_s + t_core)))
            biot = h_in * l_half / max(k_ware, 1e-6)

            if snap_573 is None and t_kiln >= 846.15:
                snap_573 = {
                    "biot_573": round(biot, 3),
                    "kiln_to_surf_573_C": round(t_kiln - t_s, 1),
                    "surf_to_core_573_C": round(dt_sc, 1),
                    "kiln_to_core_573_C": round(dt_kc, 1),
                    "core_tensile_573_MPa": round(sig_mpa, 2),
                }
            if step == n_ramp:
                dt_1285 = dt_sc
                k2s_1285 = t_kiln - t_s
                biot_1285 = biot
                sig_1285 = sig_mpa

        assert snap_573 is not None
        soak_5c: float | None = 0.0 if (t_target - float(tw.t_surface)) <= 5.0 else None
        soak_2c: float | None = 0.0 if (t_target - float(tw.t_surface)) <= 2.0 else None
        max_soak_steps = 720  # 180 min
        for s_step in range(1, max_soak_steps + 1):
            if soak_2c is not None:
                break
            step_fn = tw.prepare(dt)
            a, b = tw.heat_in_line(dt)
            for _ in range(4):
                h_in = _ware_coeff(t_s, t_target)
                g_film = h_in * dt
                t_s = (g_film * t_target - a) / (b + g_film)
            sr = step_fn(t_s)
            tw.commit(t_s, sr.surface)
            lag_k = t_target - float(sr.surface)
            mins = (s_step * dt) / 60.0
            if soak_5c is None and lag_k <= 5.0:
                soak_5c = round(mins, 2)
            if soak_2c is None and lag_k <= 2.0:
                soak_2c = round(mins, 2)

        dt573 = float(snap_573["surf_to_core_573_C"])
        sig573 = float(snap_573["core_tensile_573_MPa"])
        risk = (
            "HIGH"
            if (dt573 >= 40.0 or sig573 >= 15.0)
            else ("MODERATE" if (dt573 >= 15.0 or sig573 >= 5.0) else "SAFE")
        )
        row.update(
            {
                **snap_573,
                "quartz_shock_risk": risk,
                "max_surf_to_core_C": round(max_dt_sc, 1),
                "max_core_tensile_MPa": round(max_sig_mpa, 2),
                "biot_1285": round(biot_1285, 3),
                "kiln_to_surf_1285_C": round(k2s_1285, 1),
                "surf_to_core_1285_C": round(dt_1285, 1),
                "kiln_to_core_1285_C": round(k2s_1285 + dt_1285, 1),
                "core_tensile_1285_MPa": round(sig_1285, 2),
                "soak_min_to_5C": soak_5c,
                "soak_min_to_2C": soak_2c,
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave35(shelf_rows: list[dict[str, Any]], lag_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.6, 6.7), constrained_layout=True)

    # Panel 35A: Thin-SiC shelf mass & ware density effect on MJ/kg ware
    kiln_order = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "electric-car-45",
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "kahler-salt",
    )
    vars_a = (
        ("heavy-1.25x", "+25% Heavy Shelves", "#dc2626"),
        ("thin-sic-same-ware", "Thin-SiC (-60% Shelf Mass)", "#2563eb"),
        ("thin-sic+20pct-ware", "Thin-SiC + 20% Extra Ware", "#16a34a"),
    )
    rmap_a = {
        (str(r["model_id"]), str(r["variant"])): r for r in shelf_rows if r.get("status") == "ok"
    }
    kx = list(range(len(kiln_order)))
    bw = 0.25
    all_pcts: list[float] = []
    for idx_v, (vid, vlbl, col) in enumerate(vars_a):
        offs = (idx_v - 1.0) * bw
        xs = [float(i) + offs for i in kx]
        ys = [
            float(rmap_a[(m, vid)]["mj_per_kg_vs_stock_pct"]) if (m, vid) in rmap_a else 0.0
            for m in kiln_order
        ]
        all_pcts.extend(ys)
        ax1.bar(xs, ys, width=bw, color=col, alpha=0.9, label=vlbl)
        for xv, yv in zip(xs, ys, strict=True):
            va = "bottom" if yv >= 0.0 else "top"
            pad = 0.8 if yv >= 0.0 else -0.8
            ax1.text(xv, yv + pad, f"{yv:+.0f}%", ha="center", va=va, fontsize=6.6, color=col)
    ax1.axhline(0.0, color="#334155", linewidth=1.0)
    ax1.set_xticks(kx)
    ax1.set_xticklabels(
        [m.replace("example-", "ex-") for m in kiln_order],
        rotation=18,
        ha="right",
        fontsize=7.7,
    )
    ymin_a = min(all_pcts or [-30.0]) * 1.25
    ymax_a = max(all_pcts or [15.0]) * 1.55
    ax1.set_ylim(min(-32.0, ymin_a), max(16.0, ymax_a))
    ax1.set_ylabel("Change in Specific Energy vs Stock Shelves (MJ/kg ware, %)")
    ax1.set_title("35A: Thin-SiC (`Advancer`) Shelf Conversion Specific Energy Impact")
    ax1.legend(fontsize=7.3, loc="upper right")
    ax1.grid(axis="y", linestyle=":", alpha=0.45)

    # Panel 35B: Ware thickness vs ramp rate Biot / 573 C quartz-inversion delta-T heatmap
    walls = [6, 12, 25, 50, 75]
    rates = [60, 100, 150, 250]
    rmap_b = {
        (int(r["wall_mm"]), int(r["rate_C_h"])): r for r in lag_rows if r.get("status") == "ok"
    }
    grid = np.zeros((len(walls), len(rates)), dtype=float)
    for iw, wm in enumerate(walls):
        for ir, rt in enumerate(rates):
            rec = rmap_b.get((wm, rt))
            grid[iw, ir] = float(rec["surf_to_core_573_C"]) if rec else np.nan
    vmax_b = max(float(np.nanmax(grid)), 45.0)
    im = ax2.imshow(grid, cmap="YlOrRd", vmin=0.0, vmax=vmax_b, aspect="auto")
    ax2.set_xticks(range(len(rates)))
    ax2.set_xticklabels([f"{rt} C/h" for rt in rates], fontsize=8.2)
    ax2.set_yticks(range(len(walls)))
    ax2.set_yticklabels([f"{wm} mm ({wm / 2:.1f}mm L)" for wm in walls], fontsize=8.0)
    for iw, wm in enumerate(walls):
        for ir, rt in enumerate(rates):
            rec = rmap_b.get((wm, rt))
            if not rec:
                ax2.text(ir, iw, "err", ha="center", va="center", fontsize=7.0)
                continue
            dt_sc = float(rec["surf_to_core_573_C"])
            lag_k = float(rec["kiln_to_core_1285_C"])
            soak_m = rec["soak_min_to_5C"]
            soak_s = f"{soak_m:.0f}m" if soak_m is not None else ">180m"
            txt_col = "#ffffff" if dt_sc > 0.58 * vmax_b else "#0f172a"
            ax2.text(
                ir,
                iw,
                f"573 dT={dt_sc:.1f}C\n1285 Lag={lag_k:.0f}C\nSoak5C={soak_s}",
                ha="center",
                va="center",
                fontsize=6.8,
                color=txt_col,
                fontweight="bold" if dt_sc >= 40.0 else "normal",
            )
    cbar = fig.colorbar(im, ax=ax2, shrink=0.9)
    cbar.set_label("Surface-to-Core Gradient at 573 C Quartz Inversion (C)", fontsize=8.0)
    ax2.set_xlabel("Kiln Chamber Heating Rate (C / hour)")
    ax2.set_ylabel("Ceramic Vessel / Sculpture Total Wall Thickness")
    ax2.set_title("35B: Symmetric Stoneware Biot Core Lag & Cone-10 Equalize Soak")

    fig.savefig(PLOTS_DIR / "wave35_sic_shelves_and_ware_lag.png", dpi=160)
    plt.close(fig)


def run_wave35() -> int:
    models_35 = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "electric-car-45",
        "olsen-50-patent",
        "pnw-hybrid-crossdraft",
        "kahler-salt",
    )
    specs_a: list[tuple[str, str, dict[str, str] | None, float]] = []
    for mid in models_35:
        kiln_b: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        ware_lb = float(si(kiln_b.load.ware.quantity("[mass]"), "lb"))
        shelf_lb = float(si(kiln_b.load.shelves.quantity("[mass]"), "lb"))
        specs_a.append((mid, "stock", None, shelf_lb))
        specs_a.append(
            (mid, "heavy-1.25x", {"load.shelves": f"{shelf_lb * 1.25:.1f} lb"}, shelf_lb)
        )
        specs_a.append(
            (mid, "thin-sic-same-ware", {"load.shelves": f"{shelf_lb * 0.40:.1f} lb"}, shelf_lb)
        )
        specs_a.append(
            (
                mid,
                "thin-sic+20pct-ware",
                {
                    "load.shelves": f"{shelf_lb * 0.40:.1f} lb",
                    "load.ware": f"{ware_lb * 1.20:.1f} lb",
                },
                shelf_lb,
            )
        )
    workers_a = max(1, min(len(specs_a), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_a) as pool:
        shelf_rows = list(pool.map(_wave35_shelf_job, specs_a))

    ref_35 = {
        str(r["model_id"]): r
        for r in shelf_rows
        if r.get("status") == "ok" and r["variant"] == "stock"
    }
    for r in shelf_rows:
        if r.get("status") != "ok":
            continue
        ref = ref_35.get(str(r["model_id"]))
        if not ref:
            continue
        rgmj = float(ref["gross_energy_MJ"])
        rmj_kg = float(ref["mj_per_kg_ware"])
        gmj = float(r["gross_energy_MJ"])
        mj_kg = float(r["mj_per_kg_ware"])
        ware_kg = float(r["ware_kg"])
        capex = round(8.0 * float(r["base_shelf_lb"]), 0)
        batch_sav = float(ref["cost_usd"]) - float(r["cost_usd"])
        out_sav = (float(ref["cost_per_kg_ware_usd"]) - float(r["cost_per_kg_ware_usd"])) * ware_kg
        r["energy_vs_stock_pct"] = round(100.0 * (gmj / max(rgmj, 1e-9) - 1.0), 2)
        r["mj_per_kg_vs_stock_pct"] = round(100.0 * (mj_kg / max(rmj_kg, 1e-9) - 1.0), 2)
        r["time_delta_min"] = round(
            (float(r["time_to_target_h"]) - float(ref["time_to_target_h"])) * 60.0, 1
        )
        r["sic_capex_usd"] = capex
        r["batch_cost_saved_usd"] = round(batch_sav, 2)
        r["equiv_output_saved_usd"] = round(out_sav, 2)
        is_sic = str(r["variant"]).startswith("thin-sic")
        r["payback_fuel_only_firings"] = (
            round(capex / batch_sav, 1) if (is_sic and batch_sav > 0.01) else None
        )
        r["payback_output_firings"] = (
            round(capex / out_sav, 1) if (is_sic and out_sav > 0.01) else None
        )
    _write_table(shelf_rows, "wave35_shelf_conversion")

    specs_b = [(wm, rt) for wm in (6, 12, 25, 50, 75) for rt in (60, 100, 150, 250)]
    workers_b = max(1, min(len(specs_b), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_b) as pool:
        lag_rows = list(pool.map(_wave35_ware_lag_job, specs_b))
    _write_table(lag_rows, "wave35_ware_core_lag")

    _plot_wave35(shelf_rows, lag_rows)
    _write_design_rules()

    ok_a = sum(1 for r in shelf_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in lag_rows if r.get("status") == "ok")
    lines = [
        "## Wave 35 — Thin-SiC (`Advancer`) Shelf Conversion & Ceramic Ware Core-to-Surface Lag",
        "",
        f"- **Evaluated:** {ok_a}/{len(shelf_rows)} kiln furniture conversion runs (`6` kilns ×"
        f" `4` load configs) + {ok_b}/{len(lag_rows)} transient symmetric stoneware conduction &"
        " quartz-inversion shock runs.",
        "- **Outputs:** `wave35_shelf_conversion.csv/.json`, `wave35_ware_core_lag.csv/.json`,"
        " `plots/wave35_sic_shelves_and_ware_lag.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 35A — Thin-SiC Shelf Conversion (`-60%` Shelf Mass, `@ $8/lb Stock Capex`)",
        "",
        "| Model | Variant | Ware (kg) | Shelf (kg) | Gross (MJ) | MJ/kg | vs Stock "
        "| $/kg | Capex ($) | Payback (Out Fires) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in shelf_rows:
        if r.get("status") != "ok":
            lines.append(
                f"| `{r['model_id']}` | {r['variant']} | err | - | - | - | - | - | - | - |"
            )
            continue
        pb_s = f"{r['payback_output_firings']:.0f}" if r.get("payback_output_firings") else "-"
        lines.append(
            f"| `{r['model_id']}` | `{r['variant']}` | {r['ware_kg']:.0f} | {r['shelves_kg']:.0f} "
            f"| {r['gross_energy_MJ']:.0f} | {r['mj_per_kg_ware']:.2f} "
            f"| {r['mj_per_kg_vs_stock_pct']:+.1f}% | ${r['cost_per_kg_ware_usd']:.3f} "
            f"| ${r['sic_capex_usd']:.0f} | {pb_s} |"
        )
    lines.extend(
        [
            "",
            "### 35B — Ceramic Wall Biot Number, 573 C Core Gradient & Cone-10 Soak Time",
            "",
            "| Wall (mm) | Rate (C/h) | Bi @ 573 | 573 dT Surf-Core | Max Stress (MPa) "
            "| Risk | 1285 Kiln-Core Lag | Soak <=5C (min) | Soak <=2C (min) |",
            "|---:|---:|---:|---:|---:|---|---:|---:|---:|",
        ]
    )
    for r in lag_rows:
        if r.get("status") != "ok":
            lines.append(f"| {r['wall_mm']} | {r['rate_C_h']} | err | - | - | - | - | - | - |")
            continue
        s5 = f"{r['soak_min_to_5C']:.1f}" if r["soak_min_to_5C"] is not None else ">180"
        s2 = f"{r['soak_min_to_2C']:.1f}" if r["soak_min_to_2C"] is not None else ">180"
        lines.append(
            f"| {r['wall_mm']} | {r['rate_C_h']} | {r['biot_573']:.3f} "
            f"| {r['surf_to_core_573_C']:.1f} C | {r['max_core_tensile_MPa']:.2f} "
            f"| {r['quartz_shock_risk']} | {r['kiln_to_core_1285_C']:.1f} C | {s5} | {s2} |"
        )
    _append_summary("<!-- START:WAVE35 -->", "\n".join(lines))
    print(
        f"Wave 35 complete: {ok_a}/{len(shelf_rows)} shelves"
        f" + {ok_b}/{len(lag_rows)} lag -> {OUT_DIR}"
    )
    return 0


def _wave36_power_job(spec: tuple[str, str, str, float | None]) -> dict[str, Any]:
    mid, sched_label, sched_kind, target_k = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    out: dict[str, Any] = {
        "model_id": mid,
        "schedule": sched_label,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        sim = _simulate_ramp_and_soak(
            kiln,
            schedule_kind=sched_kind,
            soak_checkpoints=(30,),
            limit_hours=48.0,
            target_k=target_k,
            record_power_kw=True,
        )
        p_kw: list[float] = sim["power_kw_min"]
        ware_kg = float(si(kiln.load.ware.quantity("[mass]"), "kg"))
        installed_kw = float(si(kiln.elements.power.quantity("[power]"), "W")) / 1000.0
        peak_15m = (
            max(sum(p_kw[i : i + 15]) / 15.0 for i in range(len(p_kw) - 14))
            if len(p_kw) >= 15
            else max(p_kw, default=0.0)
        )
        total_kwh = sum(p_kw) / 60.0
        dur_h = len(p_kw) / 60.0
        avg_kw = total_kwh / max(dur_h, 1e-6)
        out.update(
            {
                "kind": str(kiln.kind),
                "ware_kg": round(ware_kg, 1),
                "installed_kW": round(installed_kw, 2),
                "reached": sim["ramp"]["reached"],
                "duration_h": round(dur_h, 2),
                "total_kWh": round(total_kwh, 2),
                "peak_15min_kW": round(peak_15m, 2),
                "avg_kW": round(avg_kw, 2),
                "load_factor_pct": round(100.0 * avg_kw / max(peak_15m, 1e-6), 1),
                "power_kw_min": p_kw,
            }
        )
    except Exception as exc:
        out["status"] = "error"
        out["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return out


def _tou_cost_for_start(p_kw: list[float], start_h: int) -> tuple[float, float, float]:
    total_cost = 0.0
    peak_kwh = 0.0
    total_kwh = 0.0
    start_min = start_h * 60
    for idx, kw in enumerate(p_kw):
        e_step = kw / 60.0
        hr = ((start_min + idx) % 1440) // 60
        is_peak = 16 <= hr < 21
        rate = 0.36 if is_peak else 0.10
        total_cost += e_step * rate
        total_kwh += e_step
        if is_peak:
            peak_kwh += e_step
    peak_share = (100.0 * peak_kwh / total_kwh) if total_kwh > 0.0 else 0.0
    return total_cost, peak_kwh, peak_share


def _plot_wave36(
    zone_rows: list[dict[str, Any]],
    tou_curve_rows: list[dict[str, Any]],
    tariff_rows: list[dict[str, Any]],
) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(18.8, 6.2), constrained_layout=True)

    # Panel 36A: 3-Zone Top/Mid and Bot/Mid demand ratios vs Chamber Temperature
    el_styles = (
        ("skutt-km-1227-3", "skutt-km-1227-3", "#2563eb", "o"),
        ("example-electric-front-loader", "ex-front-loader", "#0891b2", "s"),
        ("electric-car-45", "electric-car-45", "#7c3aed", "^"),
    )
    end_pts_a: list[tuple[float, str, str]] = []
    for mid, short, col, mk in el_styles:
        sub = sorted(
            [r for r in zone_rows if r["model_id"] == mid and r.get("status") == "ok"],
            key=lambda r: float(r["temp_C"]),
        )
        if not sub:
            continue
        xs = [float(r["temp_C"]) for r in sub]
        tops = [float(r["top_to_mid_ratio"]) for r in sub]
        bots = [float(r["bot_to_mid_ratio"]) for r in sub]
        ax1.plot(xs, tops, color=col, marker=mk, linewidth=2.0, label=f"{short} Top/Mid")
        ax1.plot(
            xs,
            bots,
            color=col,
            marker=mk,
            linestyle="--",
            linewidth=1.5,
            alpha=0.82,
            label=f"{short} Bot/Mid",
        )
        end_pts_a.append((tops[-1], f"{short} Top ({tops[-1]:.2f}x)", col))
        end_pts_a.append((bots[-1], f"{short} Bot ({bots[-1]:.2f}x)", col))
    end_pts_a.sort(key=lambda item: item[0])
    placed_a: list[float] = []
    for y_raw, txt, col in end_pts_a:
        y_lbl = y_raw
        for py in placed_a:
            if abs(y_lbl - py) < 0.065:
                y_lbl = py + 0.065
        placed_a.append(y_lbl)
        max_x = 1260.0 if "skutt" in txt else 1285.0
        ax1.annotate(
            txt,
            xy=(max_x, y_raw),
            xytext=(1312.0, y_lbl),
            va="center",
            fontsize=6.7,
            color=col,
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_lbl - y_raw) > 0.02
            else None,
        )
    ax1.axhline(1.0, color="#64748b", linestyle=":", linewidth=1.1, label="1.0x Uniform")
    ax1.set_xlim(570.0, 1610.0)
    ax1.set_ylim(0.9, max(2.2, (placed_a[-1] if placed_a else 1.8) * 1.08))
    ax1.set_xlabel("Chamber Temperature (C)")
    ax1.set_ylabel("Zone Steady Heat-Loss Multiplier vs Middle Third (x)")
    ax1.set_title("36A: 3-Zone Electric Kiln Loss Asymmetry (Top & Bottom vs Mid)")
    ax1.legend(fontsize=6.8, loc="upper left", ncol=2)
    ax1.grid(True, linestyle=":", alpha=0.45)

    # Panel 36B: 24-hour TOU clock start time sweep (USD / kg ware) for 150->60 C/h
    ax2.axvspan(16, 21, color="#fee2e2", alpha=0.65, label="Peak Window 16-21h (0.36 USD/kWh)")
    for mid, short, col, mk in el_styles:
        sub = sorted(
            [r for r in tou_curve_rows if r["model_id"] == mid and r["schedule"] == "150->60C/h"],
            key=lambda r: int(r["start_hour"]),
        )
        if not sub:
            continue
        hrs = [int(r["start_hour"]) for r in sub]
        cpk = [float(r["cost_per_kg_ware_usd"]) for r in sub]
        ax2.plot(hrs, cpk, color=col, marker=mk, markersize=3.8, linewidth=1.9, label=short)
        b_pt = min(sub, key=lambda r: float(r["cost_per_kg_ware_usd"]))
        w_pt = max(sub, key=lambda r: float(r["cost_per_kg_ware_usd"]))
        if mid == "electric-car-45":
            ax2.annotate(
                f"Best {b_pt['start_hour']:02d}h: {b_pt['cost_per_kg_ware_usd']:.3f} USD/kg",
                xy=(int(b_pt["start_hour"]), float(b_pt["cost_per_kg_ware_usd"])),
                xytext=(3.0, 0.118),
                fontsize=6.8,
                color=col,
                arrowprops={"arrowstyle": "->", "color": col, "lw": 0.8},
            )
            ax2.annotate(
                f"Peak {w_pt['start_hour']:02d}h: {w_pt['cost_per_kg_ware_usd']:.3f} USD/kg",
                xy=(int(w_pt["start_hour"]), float(w_pt["cost_per_kg_ware_usd"])),
                xytext=(9.4, 0.255),
                fontsize=6.8,
                color=col,
                arrowprops={"arrowstyle": "->", "color": col, "lw": 0.8},
            )
    ax2.set_ylim(0.10, 0.64)
    ax2.set_xticks([0, 4, 8, 12, 16, 20, 23])
    ax2.set_xlabel("Kiln Start Hour (24-Hour Clock)")
    ax2.set_ylabel("Firing Cost per kg Ware (USD / kg)")
    ax2.set_title("36B: 24-Hr TOU Start Clock Cost (0.10 Off / 0.36 Peak USD/kWh)")
    ax2.legend(fontsize=6.9, loc="upper right")
    ax2.grid(True, linestyle=":", alpha=0.45)

    # Panel 36C: Commercial 15-min peak demand tariff breakdown on electric-car-45
    sched_order = ("flat-out", "150->60C/h", "100C/h", "60C/h", "bisque-04-100C/h")
    dem_rows = {
        str(r["schedule"]): r
        for r in tariff_rows
        if r["model_id"] == "electric-car-45" and r["tariff"] == "comm-demand-8pmo"
    }
    flat_rows = {
        str(r["schedule"]): r
        for r in tariff_rows
        if r["model_id"] == "electric-car-45" and r["tariff"] == "flat-res-0.16"
    }
    sx = list(range(len(sched_order)))
    e_vals = [float(dem_rows[s]["energy_component_usd"]) for s in sched_order if s in dem_rows]
    d_vals = [float(dem_rows[s]["demand_component_usd"]) for s in sched_order if s in dem_rows]
    f_vals = [float(flat_rows[s]["cost_usd"]) for s in sched_order if s in flat_rows]
    ax3.bar(sx, e_vals, width=0.52, color="#2563eb", alpha=0.9, label="Energy (0.11 USD/kWh)")
    ax3.bar(
        sx,
        d_vals,
        bottom=e_vals,
        width=0.52,
        color="#f59e0b",
        hatch="///",
        edgecolor="#0f172a",
        linewidth=0.6,
        alpha=0.88,
        label="15-min Demand (18 USD/kW / 8 mo)",
    )
    ax3.plot(
        sx,
        f_vals,
        color="#dc2626",
        marker="D",
        linewidth=1.8,
        linestyle="--",
        label="Flat 0.16 USD/kWh Ref",
    )
    max_c3 = max([e + d for e, d in zip(e_vals, d_vals, strict=True)] + f_vals + [100.0])
    for idx, s in enumerate(sched_order):
        if s not in dem_rows:
            continue
        r = dem_rows[s]
        tot = float(r["cost_usd"])
        ax3.text(
            idx,
            max(tot, f_vals[idx]) + max_c3 * 0.025,
            f"{tot:.0f} USD\n({r['peak_15min_kW']:.1f}kW)",
            ha="center",
            va="bottom",
            fontsize=6.8,
            color="#0f172a",
        )
    ax3.set_xticks(sx)
    ax3.set_xticklabels(
        [s.replace("-100C/h", "") for s in sched_order], rotation=18, ha="right", fontsize=7.6
    )
    ax3.set_ylim(0.0, max_c3 * 1.24)
    ax3.set_ylabel("Firing Utility Cost on electric-car-45 (USD / firing)")
    ax3.set_title("36C: Demand Charge vs Schedule (electric-car-45)")
    ax3.legend(fontsize=6.9, loc="upper right")
    ax3.grid(axis="y", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave36_zone_imbalance_and_tou_tariffs.png", dpi=160)
    plt.close(fig)


def run_wave36() -> int:
    models_36 = ("skutt-km-1227-3", "example-electric-front-loader", "electric-car-45")

    # 36A: 3-zone vertical heat-loss asymmetry across firing temperatures
    zone_rows: list[dict[str, Any]] = []
    for mid in models_36:
        kiln: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        kind = build.kind_of(kiln)
        rating_c = round(float(kiln.rating.temperature.kelvin()) - 273.15, 1)
        installed_w = float(si(kiln.elements.power.quantity("[power]"), "W"))
        zone_cap_w = installed_w / 3.0
        for t_c in (600.0, 900.0, 1060.0, 1222.0, rating_c):
            loss = kind.loss(kiln, t_c + 273.15)
            reg_w = {name: float(res.heat_flow) for name, res in loss.parts.items()}
            tot_w = float(loss.total)
            top_slab_w = reg_w.get("lid", 0.0) + reg_w.get("roof", 0.0)
            floor_slab_w = reg_w.get("floor", 0.0)
            vert_w = tot_w - top_slab_w - floor_slab_w
            mid_z = vert_w / 3.0
            top_z = vert_w / 3.0 + top_slab_w
            bot_z = vert_w / 3.0 + floor_slab_w
            zone_rows.append(
                {
                    "study": "36A-electric-zone-imbalance",
                    "model_id": mid,
                    "kind": str(kiln.kind),
                    "temp_C": t_c,
                    "status": "ok",
                    "installed_kW": round(installed_w / 1000.0, 2),
                    "total_loss_W": round(tot_w, 1),
                    "top_zone_W": round(top_z, 1),
                    "mid_zone_W": round(mid_z, 1),
                    "bot_zone_W": round(bot_z, 1),
                    "top_to_mid_ratio": round(top_z / max(mid_z, 1e-6), 3),
                    "bot_to_mid_ratio": round(bot_z / max(mid_z, 1e-6), 3),
                    "top_share_pct": round(100.0 * top_z / max(tot_w, 1e-6), 1),
                    "mid_share_pct": round(100.0 * mid_z / max(tot_w, 1e-6), 1),
                    "bot_share_pct": round(100.0 * bot_z / max(tot_w, 1e-6), 1),
                    "top_duty_pct": round(100.0 * top_z / max(zone_cap_w, 1e-6), 1),
                    "mid_duty_pct": round(100.0 * mid_z / max(zone_cap_w, 1e-6), 1),
                    "bot_duty_pct": round(100.0 * bot_z / max(zone_cap_w, 1e-6), 1),
                    "ungraded_deficit_top_W": round(top_z - (tot_w / 3.0), 1),
                }
            )
    _write_table(zone_rows, "wave36_electric_zone_imbalance")

    # 36B: Minute-by-minute electric firing power profiles & TOU / Commercial demand tariffs
    sched_specs: list[tuple[str, str, str, float | None]] = []
    for mid in models_36:
        for slbl, skind, tk in (
            ("flat-out", "flat-out", None),
            ("150->60C/h", "150->60C/h", None),
            ("100C/h", "100C/h", None),
            ("60C/h", "60C/h", None),
            ("bisque-04-100C/h", "100C/h", 1333.15),
        ):
            sched_specs.append((mid, slbl, skind, tk))
    workers_b = max(1, min(len(sched_specs), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_b) as pool:
        runs_36 = list(pool.map(_wave36_power_job, sched_specs))

    tariff_rows: list[dict[str, Any]] = []
    tou_curve_rows: list[dict[str, Any]] = []
    for rec in runs_36:
        if rec.get("status") != "ok":
            continue
        mid = str(rec["model_id"])
        sched = str(rec["schedule"])
        p_kw: list[float] = rec["power_kw_min"]
        ware_kg = float(rec["ware_kg"])
        tot_kwh = float(rec["total_kWh"])
        pk15 = float(rec["peak_15min_kW"])

        flat_usd = tot_kwh * 0.16
        tou21_usd, tou21_pk_kwh, tou21_pk_pct = _tou_cost_for_start(p_kw, 21)
        tou13_usd, tou13_pk_kwh, tou13_pk_pct = _tou_cost_for_start(p_kw, 13)
        e_comm = tot_kwh * 0.11
        d_8 = (18.0 * pk15) / 8.0
        d_4 = (18.0 * pk15) / 4.0
        d_20 = (18.0 * pk15) / 20.0
        comm_8 = e_comm + d_8

        for tname, cost, e_comp, d_comp, pk_kwh, pk_pct in (
            ("flat-res-0.16", flat_usd, flat_usd, 0.0, 0.0, 0.0),
            ("tou-night-21h", tou21_usd, tou21_usd, 0.0, tou21_pk_kwh, tou21_pk_pct),
            ("tou-afternoon-13h", tou13_usd, tou13_usd, 0.0, tou13_pk_kwh, tou13_pk_pct),
            ("comm-demand-8pmo", comm_8, e_comm, d_8, 0.0, 0.0),
        ):
            tariff_rows.append(
                {
                    "study": "36B-tou-and-demand",
                    "model_id": mid,
                    "schedule": sched,
                    "tariff": tname,
                    "status": "ok",
                    "ware_kg": ware_kg,
                    "installed_kW": rec["installed_kW"],
                    "duration_h": rec["duration_h"],
                    "total_kWh": tot_kwh,
                    "peak_15min_kW": pk15,
                    "avg_kW": rec["avg_kW"],
                    "load_factor_pct": rec["load_factor_pct"],
                    "cost_usd": round(cost, 2),
                    "cost_per_kg_ware_usd": round(cost / max(ware_kg, 1e-6), 4),
                    "energy_component_usd": round(e_comp, 2),
                    "demand_component_usd": round(d_comp, 2),
                    "demand_share_pct": round(100.0 * d_comp / max(cost, 1e-9), 1),
                    "peak_window_kWh": round(pk_kwh, 2),
                    "peak_window_share_pct": round(pk_pct, 1),
                    "comm_demand_4pmo_usd": round(e_comm + d_4, 2)
                    if tname == "comm-demand-8pmo"
                    else None,
                    "comm_demand_20pmo_usd": round(e_comm + d_20, 2)
                    if tname == "comm-demand-8pmo"
                    else None,
                    "vs_flat_pct": round(100.0 * (cost / max(flat_usd, 1e-9) - 1.0), 1),
                }
            )
        if sched == "150->60C/h":
            for sh in range(24):
                c_sh, pk_k, pk_s = _tou_cost_for_start(p_kw, sh)
                tou_curve_rows.append(
                    {
                        "study": "36B-tou-24h-clock",
                        "model_id": mid,
                        "schedule": sched,
                        "start_hour": sh,
                        "status": "ok",
                        "total_kWh": tot_kwh,
                        "cost_usd": round(c_sh, 2),
                        "cost_per_kg_ware_usd": round(c_sh / max(ware_kg, 1e-6), 4),
                        "peak_window_kWh": round(pk_k, 2),
                        "peak_window_share_pct": round(pk_s, 1),
                        "vs_flat_pct": round(100.0 * (c_sh / max(flat_usd, 1e-9) - 1.0), 1),
                    }
                )
    _write_table(tariff_rows, "wave36_tou_demand_tariffs")
    _write_table(tou_curve_rows, "wave36_tou_start_hour_curve")

    _plot_wave36(zone_rows, tou_curve_rows, tariff_rows)
    _write_design_rules()

    lines = [
        "## Wave 36 — Electric Kiln 3-Zone Asymmetry & Off-Peak TOU / Commercial Demand Tariffs",
        "",
        f"- **Evaluated:** {len(zone_rows)} 3-zone steady C680 audits (`600..rating C`) +"
        f" {len(tariff_rows)} minute-resolution utility tariff evaluations (`3` kilns × `5`"
        f" schedules × `4` rate plans) + {len(tou_curve_rows)} 24-hour TOU start-clock curves.",
        "- **Outputs:** `wave36_electric_zone_imbalance.csv/.json`,"
        " `wave36_tou_demand_tariffs.csv/.json`, `wave36_tou_start_hour_curve.csv/.json`,"
        " `plots/wave36_zone_imbalance_and_tou_tariffs.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 36A — Vertical 3-Zone Heat-Loss Asymmetry Across Chamber Temperatures",
        "",
        "| Model | Temp (C) | Total (W) | Top (W) | Mid (W) | Bot (W) "
        "| Top/Mid | Bot/Mid | Top Hold Duty |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in zone_rows:
        lines.append(
            f"| `{r['model_id']}` | {r['temp_C']:.0f} | {r['total_loss_W']:,.0f} "
            f"| {r['top_zone_W']:,.0f} | {r['mid_zone_W']:,.0f} | {r['bot_zone_W']:,.0f} "
            f"| {r['top_to_mid_ratio']:.2f}x | {r['bot_to_mid_ratio']:.2f}x "
            f"| {r['top_duty_pct']:.1f}% |"
        )
    lines.extend(
        [
            "",
            "### 36B — Schedule Power Factor, TOU Clock Shift (`21:00` vs `13:00`) & Demand",
            "",
            "| Model | Schedule | Tariff | kWh | Peak 15m (kW) | Load Fac "
            "| Energy ($) | Demand ($) | Total ($) | vs Flat |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in tariff_rows:
        lines.append(
            f"| `{r['model_id']}` | `{r['schedule']}` | `{r['tariff']}` "
            f"| {r['total_kWh']:.1f} | {r['peak_15min_kW']:.1f} | {r['load_factor_pct']:.1f}% "
            f"| ${r['energy_component_usd']:.2f} | ${r['demand_component_usd']:.2f} "
            f"| ${r['cost_usd']:.2f} | {r['vs_flat_pct']:+.1f}% |"
        )
    _append_summary("<!-- START:WAVE36 -->", "\n".join(lines))
    print(f"Wave 36 complete: {len(zone_rows)} zone + {len(tariff_rows)} tariff -> {OUT_DIR}")
    return 0


def _wave37_reload_job(spec: tuple[str, str, float | None]) -> dict[str, Any]:
    mid, scen, reload_c = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "37A-warm-reload",
        "model_id": mid,
        "scenario": scen,
        "target_reload_C": reload_c if reload_c is not None else 21.1,
        "is_car_kiln": mid in ("electric-car-45", "olsen-50-car", "kaneko-car"),
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        regs, inside_charges = _regions_and_inside(kiln)
        held = firing.charge(kiln.load)
        source = _source_for_kiln(kiln)
        ambient = float(kiln.site.ambient.kelvin())
        walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]

        f1 = _fire_from_walls(
            kiln, regs, walls, inside_charges, held, source, before_inside_k=ambient
        )
        cold_mj = float(f1["gross_MJ"])
        cold_h = float(f1["time_h"])
        if reload_c is None:
            cool_h: float | None = None
            warm_mj = cold_mj
            warm_h = cold_h
            rel_c = ambient - 273.15
            resid_mj = 0.0
            f2 = f1
        else:
            c_h, rel_k = _cool_walls(
                walls,
                inside_charges,
                held,
                ambient,
                float(f1["chamber_end_K"]),
                stop_chamber_c=reload_c,
            )
            cool_h = round(c_h, 2)
            is_car = bool(row["is_car_kiln"])
            _reset_car_walls(regs, walls, ambient, is_car)
            # In a shuttle swap the trolley enters ambient; kiln walls start at reload_c
            before_in = rel_k
            resid_mj = sum(w.stored_energy(ambient) for w in walls) / 1e6
            f2 = _fire_from_walls(
                kiln, regs, walls, inside_charges, held, source, before_inside_k=before_in
            )
            warm_mj = float(f2["gross_MJ"])
            warm_h = float(f2["time_h"])
            rel_c = rel_k - 273.15

        sav_mj = cold_mj - warm_mj
        turn_h = (warm_h + cool_h) if cool_h is not None else None
        row.update(
            {
                "kind": str(kiln.kind),
                "fuel_type": _fuel_type(kiln),
                "reached": f2["reached"],
                "actual_reload_C": round(rel_c, 1),
                "cool_wait_h": cool_h,
                "residual_wall_stored_MJ": round(resid_mj, 1),
                "cold_gross_MJ": round(cold_mj, 1),
                "warm_gross_MJ": round(warm_mj, 1),
                "energy_saved_MJ": round(sav_mj, 1),
                "energy_saved_pct": round(100.0 * sav_mj / max(cold_mj, 1e-9), 2),
                "cold_time_h": round(cold_h, 2),
                "warm_time_h": round(warm_h, 2),
                "time_saved_min": round((cold_h - warm_h) * 60.0, 1),
                "turnaround_h": round(turn_h, 2) if turn_h is not None else None,
                "cycles_per_week": round(168.0 / turn_h, 2) if turn_h is not None else None,
                "cost_saved_usd": round(_cost_from_gross(kiln, sav_mj), 2),
                "warm_ware_eff_pct": f2["ware_eff_pct"],
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _wave37_cadence_job(spec: tuple[str, int]) -> dict[str, Any]:
    mid, gap_h = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    is_car = mid in ("electric-car-45", "olsen-50-car", "kaneko-car")
    row: dict[str, Any] = {
        "study": "37B-multiday-cadence",
        "model_id": mid,
        "cool_gap_h": gap_h,
        "is_car_kiln": is_car,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        regs, inside_charges = _regions_and_inside(kiln)
        held = firing.charge(kiln.load)
        source = _source_for_kiln(kiln)
        ambient = float(kiln.site.ambient.kelvin())
        walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]

        f1 = _fire_from_walls(
            kiln, regs, walls, inside_charges, held, source, before_inside_k=ambient
        )
        _, k2 = _cool_walls(
            walls, inside_charges, held, ambient, float(f1["chamber_end_K"]), max_hours=float(gap_h)
        )
        _reset_car_walls(regs, walls, ambient, is_car)
        f2 = _fire_from_walls(kiln, regs, walls, inside_charges, held, source, before_inside_k=k2)
        _, k3 = _cool_walls(
            walls, inside_charges, held, ambient, float(f2["chamber_end_K"]), max_hours=float(gap_h)
        )
        _reset_car_walls(regs, walls, ambient, is_car)
        f3 = _fire_from_walls(kiln, regs, walls, inside_charges, held, source, before_inside_k=k3)

        c1_mj = float(f1["gross_MJ"])
        c2_mj = float(f2["gross_MJ"])
        c3_mj = float(f3["gross_MJ"])
        sav_mj = c1_mj - c3_mj
        sav_usd = _cost_from_gross(kiln, sav_mj)
        row.update(
            {
                "kind": str(kiln.kind),
                "fuel_type": _fuel_type(kiln),
                "cycle1_MJ": round(c1_mj, 1),
                "cycle2_MJ": round(c2_mj, 1),
                "cycle3_MJ": round(c3_mj, 1),
                "cycle3_time_h": round(float(f3["time_h"]), 2),
                "reload_chamber_C": round(k3 - 273.15, 1),
                "steady_saved_MJ": round(sav_mj, 1),
                "steady_saved_pct": round(100.0 * sav_mj / max(c1_mj, 1e-9), 2),
                "cost_saved_per_fire_usd": round(sav_usd, 2),
                "annual_saved_usd_100f": round(100.0 * sav_usd, 0),
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave37(reload_rows: list[dict[str, Any]], cad_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.6, 6.6), constrained_layout=True)

    # Panel 37A: Warm-reload & twin-car shuttle energy recovery vs reload chamber temperature
    styles_a = (
        ("skutt-km-1227-3", "skutt-km-1227-3", "#2563eb", "o", "-"),
        ("electric-car-45", "electric-car-45 (car)", "#7c3aed", "^", "--"),
        ("olsen-50-car", "olsen-50-car (car)", "#0891b2", "s", "--"),
        ("kaneko-car", "kaneko-car (car)", "#16a34a", "D", "--"),
        ("olsen-50-patent", "olsen-50-patent", "#ea580c", "v", "-"),
        ("kahler-salt", "kahler-salt (dense)", "#dc2626", "P", "-"),
    )
    end_pts_a: list[tuple[float, str, str]] = []
    for mid, lbl, col, mk, ls in styles_a:
        sub = sorted(
            [r for r in reload_rows if r["model_id"] == mid and r.get("status") == "ok"],
            key=lambda r: float(r["target_reload_C"]),
        )
        if not sub:
            continue
        xs = [float(r["target_reload_C"]) for r in sub]
        ys = [float(r["energy_saved_pct"]) for r in sub]
        ax1.plot(xs, ys, color=col, marker=mk, linestyle=ls, linewidth=2.0, label=lbl)
        short = lbl.split(" (")[0]
        end_pts_a.append(
            (ys[-1], f"{short} ({ys[-1]:.1f}%, {sub[-1]['cycles_per_week']:.1f}/wk)", col)
        )
    end_pts_a.sort(key=lambda item: item[0])
    placed_a: list[float] = []
    for y_raw, txt, col in end_pts_a:
        y_lbl = y_raw
        for py in placed_a:
            if abs(y_lbl - py) < 2.2:
                y_lbl = py + 2.2
        placed_a.append(y_lbl)
        ax1.annotate(
            txt,
            xy=(500.0, y_raw),
            xytext=(516.0, y_lbl),
            va="center",
            fontsize=6.8,
            color=col,
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_lbl - y_raw) > 0.6
            else None,
        )
    ax1.axvline(300.0, color="#0f766e", linestyle=":", linewidth=1.1, label="300 C Shuttle Target")
    ax1.set_xticks([21, 90, 150, 300, 500])
    ax1.set_xlim(0.0, 690.0)
    max_y1 = max(
        [float(r["energy_saved_pct"]) for r in reload_rows if r.get("status") == "ok"]
        + placed_a
        + [35.0]
    )
    ax1.set_ylim(-2.0, max_y1 * 1.14)
    ax1.set_xlabel("Reload Chamber Temperature (C)")
    ax1.set_ylabel("Firing #2 Energy Saved vs Cold 21 C Start (%)")
    ax1.set_title("37A: Warm-Reload & Twin-Car Shuttle Energy Recovery")
    ax1.legend(fontsize=7.1, loc="upper left")
    ax1.grid(True, linestyle=":", alpha=0.45)

    # Panel 37B: Multi-day Cycle-3 steady energy savings vs cooldown gap
    styles_b = (
        ("skutt-km-1227-3", "skutt-km-1227-3", "#2563eb", "o", "-"),
        ("olsen-50-car", "olsen-50-car (car)", "#0891b2", "s", "--"),
        ("olsen-50-patent", "olsen-50-patent", "#ea580c", "v", "-"),
        ("kahler-salt", "kahler-salt (dense)", "#dc2626", "P", "-"),
    )
    gaps = [6, 12, 24, 48, 96]
    for mid, lbl, col, mk, ls in styles_b:
        sub = sorted(
            [r for r in cad_rows if r["model_id"] == mid and r.get("status") == "ok"],
            key=lambda r: int(r["cool_gap_h"]),
        )
        if not sub:
            continue
        xs = [int(r["cool_gap_h"]) for r in sub]
        ys = [float(r["steady_saved_pct"]) for r in sub]
        g24 = next((r for r in sub if int(r["cool_gap_h"]) == 24), None)
        leg_lbl = f"{lbl} (6h={ys[0]:.1f}%, 24h={g24['steady_saved_pct']:.1f}%)" if g24 else lbl
        ax2.plot(xs, ys, color=col, marker=mk, linestyle=ls, linewidth=2.0, label=leg_lbl)
        ax2.annotate(
            f"{ys[0]:.1f}%",
            xy=(6.0, ys[0]),
            xytext=(5.55, ys[0]),
            ha="right",
            va="center",
            fontsize=6.9,
            color=col,
        )
    ax2.set_xscale("log")
    ax2.set_xticks(gaps)
    ax2.set_xticklabels([f"{g}h" for g in gaps])
    ax2.set_xlim(4.1, 110.0)
    max_y2 = max(
        [float(r["steady_saved_pct"]) for r in cad_rows if r.get("status") == "ok"] + [25.0]
    )
    ax2.set_ylim(-1.5, max_y2 * 1.15)
    ax2.set_xlabel("Inter-Firing Cooldown Interval Between Cycles (Hours, log scale)")
    ax2.set_ylabel("Cycle-3 Steady-State Energy Saved vs Cold Start (%)")
    ax2.set_title("37B: Multi-Day Periodic Cycling Residual-Heat Carryover")
    ax2.legend(fontsize=7.2, loc="upper right")
    ax2.grid(True, which="both", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave37_warm_reload_and_cycling.png", dpi=160)
    plt.close(fig)


def run_wave37() -> int:
    models_37a = (
        "skutt-km-1227-3",
        "electric-car-45",
        "olsen-50-car",
        "kaneko-car",
        "olsen-50-patent",
        "kahler-salt",
    )
    scens_37a: tuple[tuple[str, float | None], ...] = (
        ("cold-21C", None),
        ("warm-90C", 90.0),
        ("warm-150C", 150.0),
        ("shuttle-300C", 300.0),
        ("shuttle-500C", 500.0),
    )
    specs_a = [(mid, sc, rc) for mid in models_37a for sc, rc in scens_37a]
    workers_a = max(1, min(len(specs_a), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_a) as pool:
        reload_rows = list(pool.map(_wave37_reload_job, specs_a))
    _write_table(reload_rows, "wave37_warm_reload_recovery")

    models_37b = ("skutt-km-1227-3", "olsen-50-patent", "kahler-salt", "olsen-50-car")
    specs_b = [(mid, g) for mid in models_37b for g in (6, 12, 24, 48, 96)]
    workers_b = max(1, min(len(specs_b), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_b) as pool:
        cad_rows = list(pool.map(_wave37_cadence_job, specs_b))
    _write_table(cad_rows, "wave37_multiday_cadence")

    _plot_wave37(reload_rows, cad_rows)
    _write_design_rules()

    ok_a = sum(1 for r in reload_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in cad_rows if r.get("status") == "ok")
    lines = [
        "## Wave 37 — Warm-Reload Energy Recovery & Multi-Day Periodic Cycling",
        "",
        f"- **Evaluated:** {ok_a}/{len(reload_rows)} warm-reload / twin-car shuttle cycles +"
        f" {ok_b}/{len(cad_rows)} 3-cycle periodic production cadence runs (`6..96 h` gaps).",
        "- **Outputs:** `wave37_warm_reload_recovery.csv/.json`,"
        " `wave37_multiday_cadence.csv/.json`,"
        " `plots/wave37_warm_reload_and_cycling.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 37A — Warm-Reload & Twin-Car Shuttle Energy Recovery (`90 -> 500 C`)",
        "",
        "| Model | Scenario | Cool (h) | Cold (MJ) | Warm (MJ) | Saved (%) "
        "| Time Saved | Turnaround (h) | Cycles/Wk | Cost Saved |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in reload_rows:
        if r.get("status") != "ok":
            lines.append(
                f"| `{r['model_id']}` | {r['scenario']} | err | - | - | - | - | - | - | - |"
            )
            continue
        cw = f"{r['cool_wait_h']:.1f}" if r["cool_wait_h"] is not None else "-"
        th = f"{r['turnaround_h']:.1f}" if r["turnaround_h"] is not None else "-"
        cw_s = f"{r['cycles_per_week']:.1f}" if r["cycles_per_week"] is not None else "-"
        lines.append(
            f"| `{r['model_id']}` | `{r['scenario']}` | {cw} | {r['cold_gross_MJ']:.0f} "
            f"| {r['warm_gross_MJ']:.0f} | {r['energy_saved_pct']:.1f}% "
            f"| {r['time_saved_min']:.0f} min | {th} | {cw_s} | ${r['cost_saved_usd']:.2f} |"
        )
    lines.extend(
        [
            "",
            "### 37B — 3-Cycle Periodic Studio Production Cadence (`6 -> 96 h` Gap)",
            "",
            "| Model | Gap (h) | Reload (C) | Cycle 1 (MJ) | Cycle 3 (MJ) | Steady Saved "
            "| $/Fire Saved | $/100 Fires |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in cad_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | {r['cool_gap_h']} | err | - | - | - | - | - |")
            continue
        lines.append(
            f"| `{r['model_id']}` | {r['cool_gap_h']} | {r['reload_chamber_C']:.1f} "
            f"| {r['cycle1_MJ']:.0f} | {r['cycle3_MJ']:.0f} | {r['steady_saved_pct']:.1f}% "
            f"| ${r['cost_saved_per_fire_usd']:.2f} | ${r['annual_saved_usd_100f']:.0f} |"
        )
    _append_summary("<!-- START:WAVE37 -->", "\n".join(lines))
    print(
        f"Wave 37 complete: {ok_a}/{len(reload_rows)} reload"
        f" + {ok_b}/{len(cad_rows)} cad -> {OUT_DIR}"
    )
    return 0


def _plot_wave38(tco_rows: list[dict[str, Any]], carb_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.8, 6.8), constrained_layout=True)

    # Panel 38A: 10-Yr NPV TCO breakdown (USD / kg ware @ 75 fires/yr) across 16 kilns
    sub_75 = sorted(
        [r for r in tco_rows if int(r["firings_per_yr"]) == 75],
        key=lambda r: float(r["tco_usd_per_kg"]),
    )
    ys = list(range(len(sub_75)))
    cap_u = [float(r["capex_usd_per_kg"]) for r in sub_75]
    ene_u = [float(r["energy_usd_per_kg"]) for r in sub_75]
    mnt_u = [float(r["maint_usd_per_kg"]) for r in sub_75]
    left_m = [c + e for c, e in zip(cap_u, ene_u, strict=True)]
    ax1.barh(
        ys, cap_u, color="#475569", height=0.66, alpha=0.92, label="CAPEX (Masonry/Steel/Equip)"
    )
    ax1.barh(
        ys,
        ene_u,
        left=cap_u,
        color="#ea580c",
        height=0.66,
        alpha=0.9,
        label="10-Yr Energy (6% NPV)",
    )
    ax1.barh(
        ys,
        mnt_u,
        left=left_m,
        color="#0891b2",
        height=0.66,
        alpha=0.88,
        label="10-Yr Coils/Maint/Shelves",
    )
    max_t = max((float(r["tco_usd_per_kg"]) for r in sub_75), default=1.0)
    for idx, r in enumerate(sub_75):
        tv = float(r["tco_usd_per_kg"])
        npv_k = float(r["tco_10yr_npv_usd"]) / 1000.0
        ax1.text(
            tv + max_t * 0.015,
            idx,
            f"{tv:.3f} USD/kg ({npv_k:.1f}k)",
            va="center",
            fontsize=6.6,
            color="#0f172a",
        )
    ax1.set_yticks(ys)
    ax1.set_yticklabels(
        [str(r["model_id"]).replace("example-", "ex-") for r in sub_75], fontsize=7.5
    )
    ax1.set_xlim(0.0, max_t * 1.33)
    ax1.set_xlabel("10-Year NPV Total Cost of Ownership per kg Ware (USD / kg)")
    ax1.set_title("38A: 10-Yr Lifecycle TCO Breakdown (75 Fires/Yr, 6% Discount)")
    ax1.legend(fontsize=7.0, loc="lower right")
    ax1.grid(axis="x", linestyle=":", alpha=0.45)

    # Panel 38B: Carbon price crossover (0..400 USD / tonne CO2)
    prof_styles = (
        ("olsen-50-patent-ng", "olsen-50-patent (NG)", "#ea580c", "o", "-"),
        ("pnw-hybrid-crossdraft-lpg", "pnw-crossdraft (Propane)", "#d97706", "s", "-"),
        ("kahler-salt-lpg", "kahler-salt (Propane)", "#dc2626", "^", "-"),
        ("olsen-fast-fire-wood", "olsen-fast-fire (Bio Wood)", "#16a34a", "D", "--"),
        ("electric-car-45-clean", "electric-car-45 (Clean Grid)", "#2563eb", "v", "-."),
        ("electric-car-45-epa", "electric-car-45 (US EPA)", "#7c3aed", "v", ":"),
        ("skutt-km-1227-3-clean", "skutt-km-1227-3 (Clean Grid)", "#0891b2", "P", "-."),
        ("skutt-km-1227-3-epa", "skutt-km-1227-3 (US EPA)", "#64748b", "P", ":"),
    )
    end_pts_b: list[tuple[float, str, str]] = []
    for pid, lbl, col, mk, ls in prof_styles:
        sub = sorted(
            [r for r in carb_rows if r["profile_id"] == pid],
            key=lambda r: int(r["carbon_usd_per_t"]),
        )
        if not sub:
            continue
        xs = [int(r["carbon_usd_per_t"]) for r in sub]
        ys_c = [float(r["tco_with_carbon_usd_per_kg"]) for r in sub]
        ax2.plot(xs, ys_c, color=col, marker=mk, linestyle=ls, linewidth=1.9, label=lbl)
        short = lbl.replace(" (Bio Wood)", " Bio").replace(" (Clean Grid)", " Clean")
        end_pts_b.append((ys_c[-1], f"{short} ({ys_c[-1]:.3f})", col))
    end_pts_b.sort(key=lambda item: item[0])
    placed_b: list[float] = []
    min_g = max(0.032, (end_pts_b[-1][0] - end_pts_b[0][0]) / 16.0) if end_pts_b else 0.04
    for y_raw, txt, col in end_pts_b:
        y_lbl = y_raw
        for py in placed_b:
            if abs(y_lbl - py) < min_g:
                y_lbl = py + min_g
        placed_b.append(y_lbl)
        ax2.annotate(
            txt,
            xy=(400.0, y_raw),
            xytext=(410.0, y_lbl),
            va="center",
            fontsize=6.5,
            color=col,
            arrowprops={"arrowstyle": "-", "color": "#cbd5e1", "lw": 0.7}
            if abs(y_lbl - y_raw) > 0.01
            else None,
        )
    ax2.set_xticks([0, 50, 100, 150, 250, 400])
    ax2.set_xlim(-15.0, 565.0)
    max_c2 = max([float(r["tco_with_carbon_usd_per_kg"]) for r in carb_rows] + placed_b + [0.8])
    ax2.set_ylim(0.0, max_c2 * 1.08)
    ax2.set_xlabel("Carbon Price (USD / tonne Fossil CO2)")
    ax2.set_ylabel("10-Year TCO Including Carbon Price (USD / kg Ware)")
    ax2.set_title("38B: Carbon-Price Crossover (Clean-Grid Electric & Bio Wood vs Gas)")
    ax2.legend(fontsize=6.7, loc="upper left")
    ax2.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave38_lifecycle_tco_and_carbon_crossover.png", dpi=160)
    plt.close(fig)


def run_wave38() -> int:
    w1 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave1_catalog_baseline.json").read_text("utf-8"))
        if r.get("status") == "ok"
    }
    w22 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave22_structural_mass_footprint.json").read_text("utf-8"))
        if r.get("status") == "ok"
    }
    w26 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave26_master_scorecard.json").read_text("utf-8"))
    }
    models_38 = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "electric-car-45",
        "olsen-kit-16",
        "olsen-kit-24",
        "olsen-50-patent",
        "olsen-50-car",
        "olsen-kit-100",
        "kaneko-car",
        "kahler-salt",
        "pnw-hybrid-crossdraft",
        "example-catenary-gas-kiln",
        "fast-fire-anderson",
        "olsen-fast-fire",
        "meaders-groundhog",
        "bidai",
    )
    af_10 = (1.0 - 1.06 ** (-10)) / 0.06  # 7.360087 yr annuity factor @ 6% real discount rate
    tco_rows: list[dict[str, Any]] = []
    model_meta: dict[str, dict[str, float | str]] = {}

    for mid in models_38:
        r1 = w1[mid]
        r22 = w22[mid]
        r26 = w26[mid]
        kiln: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        regs, _ = _regions_and_inside(kiln)
        mat_kind = str(regs[0].material.kind)
        if mat_kind == "insulating_firebrick":
            brick_rate = 3.20
        elif mat_kind in ("dense_firebrick", "dense_castable", "insulating_castable"):
            brick_rate = 1.40
        else:
            brick_rate = 0.50

        ft = str(r26["fuel_type"])
        ware_kg = float(r26["ware_kg"])
        shelves_kg = float(r22["shelves_kg"])
        masonry_kg = float(r22["masonry_mass_kg"])
        backup_kg = float(r22["backup_mass_kg"])
        steel_kg = float(r22["steel_mass_kg"])
        pk_kw = float(r1["peak_input_kW"] or 0.0)
        hood_cfm = float(r26["hood_exhaust_cfm_150C"] or 0.0)
        hot_area = float(r26["shell_hot_area_m2"])
        cost_fire = float(r26["cost_per_firing_usd"])
        gmj = float(r26["gross_energy_MJ"])
        co2_kg_kg = float(r26["fossil_co2_kg_per_kg_ware"])

        capex_ref = masonry_kg * brick_rate + backup_kg * 12.0
        capex_steel = steel_kg * 5.50
        if ft == "electric":
            capex_eq = pk_kw * 160.0 + 1200.0 + 450.0
        elif ft in ("natural-gas", "propane"):
            capex_eq = pk_kw * 18.0 + 900.0 + hood_cfm * 0.85
        else:
            capex_eq = 800.0 + min(hood_cfm * 0.40, 4500.0)
        capex_tot = capex_ref + capex_steel + capex_eq
        model_meta[mid] = {
            "ft": ft,
            "ware_kg": ware_kg,
            "shelves_kg": shelves_kg,
            "pk_kw": pk_kw,
            "hot_area": hot_area,
            "cost_fire": cost_fire,
            "gmj": gmj,
            "co2_kg_kg": co2_kg_kg,
            "capex_tot": capex_tot,
        }

        for fpy in (25, 75, 150):
            npv_energy = fpy * cost_fire * af_10
            if ft == "electric":
                ann_maint = (fpy / 120.0) * (pk_kw * 22.0 + 250.0) + (fpy / 250.0) * 180.0
            else:
                ann_maint = (fpy / 100.0) * (350.0 if mid == "kahler-salt" else 180.0) + (
                    hot_area * 14.0
                )
            ann_maint += (fpy / 250.0) * (shelves_kg * 2.20462 * 4.0)
            npv_maint = ann_maint * af_10
            tot_npv = capex_tot + npv_energy + npv_maint
            ware_10yr = 10.0 * fpy * ware_kg
            tco_rows.append(
                {
                    "study": "38A-10yr-npv-tco",
                    "model_id": mid,
                    "kind": str(r26["kind"]),
                    "fuel_type": ft,
                    "brick_class": mat_kind,
                    "firings_per_yr": fpy,
                    "status": "ok",
                    "ware_kg_fire": ware_kg,
                    "capex_refractory_usd": round(capex_ref, 0),
                    "capex_steel_usd": round(capex_steel, 0),
                    "capex_equip_usd": round(capex_eq, 0),
                    "capex_total_usd": round(capex_tot, 0),
                    "npv_energy_usd": round(npv_energy, 0),
                    "npv_maint_usd": round(npv_maint, 0),
                    "tco_10yr_npv_usd": round(tot_npv, 0),
                    "total_10yr_ware_kg": round(ware_10yr, 0),
                    "capex_usd_per_kg": round(capex_tot / ware_10yr, 4),
                    "energy_usd_per_kg": round(npv_energy / ware_10yr, 4),
                    "maint_usd_per_kg": round(npv_maint / ware_10yr, 4),
                    "tco_usd_per_kg": round(tot_npv / ware_10yr, 4),
                    "capex_share_pct": round(100.0 * capex_tot / tot_npv, 1),
                    "energy_share_pct": round(100.0 * npv_energy / tot_npv, 1),
                    "maint_share_pct": round(100.0 * npv_maint / tot_npv, 1),
                }
            )
    _write_table(tco_rows, "wave38_ten_year_tco")

    # 38B: Carbon-price crossover ($0..$400 / tCO2) @ 75 firings/yr
    tco_75 = {str(r["model_id"]): r for r in tco_rows if int(r["firings_per_yr"]) == 75}
    profiles_38b: list[tuple[str, str, float]] = [
        (
            "skutt-km-1227-3-epa",
            "skutt-km-1227-3",
            float(tco_75["skutt-km-1227-3"]["ware_kg_fire"]),
        ),
        (
            "skutt-km-1227-3-clean",
            "skutt-km-1227-3",
            float(tco_75["skutt-km-1227-3"]["ware_kg_fire"]),
        ),
        (
            "electric-car-45-epa",
            "electric-car-45",
            float(tco_75["electric-car-45"]["ware_kg_fire"]),
        ),
        (
            "electric-car-45-clean",
            "electric-car-45",
            float(tco_75["electric-car-45"]["ware_kg_fire"]),
        ),
        ("olsen-50-patent-ng", "olsen-50-patent", float(tco_75["olsen-50-patent"]["ware_kg_fire"])),
        (
            "pnw-hybrid-crossdraft-lpg",
            "pnw-hybrid-crossdraft",
            float(tco_75["pnw-hybrid-crossdraft"]["ware_kg_fire"]),
        ),
        ("kahler-salt-lpg", "kahler-salt", float(tco_75["kahler-salt"]["ware_kg_fire"])),
        (
            "olsen-fast-fire-wood",
            "olsen-fast-fire",
            float(tco_75["olsen-fast-fire"]["ware_kg_fire"]),
        ),
    ]
    carb_rows: list[dict[str, Any]] = []
    for pid, mid, w_kg in profiles_38b:
        base = tco_75[mid]
        meta = model_meta[mid]
        gmj = float(meta["gmj"])
        co2_kg_kg = (
            ((gmj / 3.6) * 0.050) / w_kg if pid.endswith("-clean") else float(meta["co2_kg_kg"])
        )
        base_npv = float(base["tco_10yr_npv_usd"])
        ware_10yr = float(base["total_10yr_ware_kg"])
        for c_usd in (0, 50, 100, 150, 250, 400):
            npv_c = 75.0 * (w_kg * co2_kg_kg / 1000.0) * float(c_usd) * af_10
            tot_c = base_npv + npv_c
            carb_rows.append(
                {
                    "study": "38B-carbon-crossover",
                    "profile_id": pid,
                    "model_id": mid,
                    "carbon_usd_per_t": c_usd,
                    "status": "ok",
                    "co2_kg_per_kg_ware": round(co2_kg_kg, 4),
                    "base_tco_usd_per_kg": round(base_npv / ware_10yr, 4),
                    "carbon_npv_usd": round(npv_c, 0),
                    "tco_with_carbon_usd_per_kg": round(tot_c / ware_10yr, 4),
                }
            )
    _write_table(carb_rows, "wave38_carbon_crossover")

    _plot_wave38(tco_rows, carb_rows)
    _write_design_rules()

    f75_sorted = sorted(
        [r for r in tco_rows if int(r["firings_per_yr"]) == 75],
        key=lambda r: float(r["tco_usd_per_kg"]),
    )
    lines = [
        "## Wave 38 — 10-Year Studio Lifecycle TCO (NPV) & Carbon-Price Crossover",
        "",
        f"- **Evaluated:** {len(tco_rows)} 10-year NPV lifecycle models (`16` kilns × `25/75/150`"
        f" fires/yr @ `6%` discount rate) + {len(carb_rows)} carbon-price crossover points"
        " (`0..400 USD/tCO2`).",
        "- **Outputs:** `wave38_ten_year_tco.csv/.json`, `wave38_carbon_crossover.csv/.json`,"
        " `plots/wave38_lifecycle_tco_and_carbon_crossover.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 38A — 10-Year NPV Total Cost of Ownership (`75 Firings / Year`)",
        "",
        "| Model | Fuel | Capex ($) | NPV Energy ($) | NPV Maint ($) | 10-Yr NPV ($) "
        "| $/kg Ware | Cap / Ene / Mnt |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in f75_sorted:
        lines.append(
            f"| `{r['model_id']}` | {r['fuel_type']} | ${r['capex_total_usd']:,.0f} "
            f"| ${r['npv_energy_usd']:,.0f} | ${r['npv_maint_usd']:,.0f} "
            f"| ${r['tco_10yr_npv_usd']:,.0f} | ${r['tco_usd_per_kg']:.3f} "
            f"| {r['capex_share_pct']:.0f}/{r['energy_share_pct']:.0f}/"
            f"{r['maint_share_pct']:.0f}% |"
        )
    lines.extend(
        [
            "",
            "### 38B — Carbon-Price TCO Sensitivity (`75 Fires / Year`)",
            "",
            "| Profile | CO2 (kg/kg ware) | $0/t | $100/t | $250/t | $400/t |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for pid, _, _ in profiles_38b:
        sub = {int(r["carbon_usd_per_t"]): r for r in carb_rows if r["profile_id"] == pid}
        lines.append(
            f"| `{pid}` | {sub[0]['co2_kg_per_kg_ware']:.3f} "
            f"| ${sub[0]['tco_with_carbon_usd_per_kg']:.3f} "
            f"| ${sub[100]['tco_with_carbon_usd_per_kg']:.3f} "
            f"| ${sub[250]['tco_with_carbon_usd_per_kg']:.3f} "
            f"| ${sub[400]['tco_with_carbon_usd_per_kg']:.3f} |"
        )
    _append_summary("<!-- START:WAVE38 -->", "\n".join(lines))
    print(f"Wave 38 complete: {len(tco_rows)} tco + {len(carb_rows)} carbon -> {OUT_DIR}")
    return 0


def _wave39_flash_job(
    spec: tuple[str, str, float, float, float, float, bool],
) -> dict[str, Any]:
    mid, scen, t_req_c, frac_door, fixed_area_m2, dur_s, heat_on = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "39A-door-opening-flash",
        "model_id": mid,
        "scenario": scen,
        "duration_s": dur_s,
        "heat_on": heat_on,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        regs, inside_charges = _regions_and_inside(kiln)
        held = firing.charge(kiln.load)
        source = _source_for_kiln(kiln)
        ambient = float(kiln.site.ambient.kelvin())
        rating_c = float(kiln.rating.temperature.kelvin()) - 273.15
        t_start_c = min(rating_c, t_req_c)
        t_start_k = t_start_c + 273.15
        walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]
        _fire_from_walls(
            kiln,
            regs,
            walls,
            inside_charges,
            held,
            source,
            before_inside_k=ambient,
            target_k=t_start_k,
        )

        door_reg = next(
            (r for r in regs if "door" in r.name.lower() or "lid" in r.name.lower()), regs[0]
        )
        a_door = float(door_reg.area(0.0))
        if fixed_area_m2 > 0.0:
            a_open = fixed_area_m2
            if "salt-port" in scen:
                w_open = h_open = 0.0508
            else:
                w_open, h_open = 0.1016, 0.1524
        else:
            a_open = a_door * frac_door
            h_open = math.sqrt(a_door)
            w_open = a_open / max(h_open, 1e-6)

        air_gas = gas_mod.still_air(ambient)
        rho_amb = float(air_gas.props(ambient)[0])
        h_amb = float(air_gas.h(ambient))
        c_conv = (1.0 / 3.0) * 0.65 * w_open * (h_open**1.5)

        dt = 2.0
        n_steps = max(1, round(dur_s / dt))
        before = t_start_k
        rad_j = conv_j = src_j = 0.0
        peak_loss_w = 0.0

        for step in range(1, n_steps + 1):
            results = [w.prepare(dt) for w in walls]
            lines = [w.heat_in_line(dt) for w in walls]
            offset = float(sum(a for a, _ in lines))
            slope = float(sum(b for _, b in lines))

            def _door_loss(t_k: float) -> tuple[float, float]:
                q_r = STEFAN_BOLTZMANN * a_open * max(0.0, t_k**4 - ambient**4)
                rho_c = float(air_gas.props(t_k)[0])
                rho_avg = 0.5 * (rho_c + rho_amb)
                g_acc = 9.80665 * max(0.0, rho_amb - rho_c) / max(rho_avg, 1e-6)
                m_dot = c_conv * rho_avg * math.sqrt(g_acc)
                q_c = m_dot * max(0.0, float(air_gas.h(t_k)) - h_amb)
                return q_r, q_c

            def _open_bal(
                t_k: float,
                bk: float = before,
                off: float = offset,
                slp: float = slope,
            ) -> float:
                q_r, q_c = _door_loss(t_k)
                q_src = float(source.kept(t_k)) * dt if heat_on else 0.0
                taken = held.taken(bk, t_k) + sum(c.taken(bk, t_k) for c in inside_charges)
                return q_src - (off + slp * t_k) - taken - (q_r + q_c) * dt

            low = ambient - 2.0
            high = before + 50.0
            if _open_bal(low) <= 0.0:
                cham = ambient
            else:
                c_val = brentq(_open_bal, low, high, xtol=1e-8)
                assert isinstance(c_val, float)
                cham = c_val

            outcomes = [fn(cham) for fn in results]
            for w, res in zip(walls, outcomes, strict=True):
                w.commit(cham, res.surface)
            q_r_s, q_c_s = _door_loss(cham)
            if step == 1:
                qr0, qc0 = _door_loss(t_start_k)
                peak_loss_w = qr0 + qc0
            rad_j += q_r_s * dt
            conv_j += q_c_s * dt
            if heat_on:
                src_j += float(source.gross) * dt
            before = cham

        f_rec = _fire_from_walls(
            kiln,
            regs,
            walls,
            inside_charges,
            held,
            source,
            before_inside_k=before,
            before_ware_k=before,
            target_k=t_start_k,
        )
        flux_1m = (
            STEFAN_BOLTZMANN
            * (t_start_k**4 - ambient**4)
            * a_open
            / (math.pi * (1.0**2 + a_open / math.pi))
        ) / 1000.0
        flux_2m = (
            STEFAN_BOLTZMANN
            * (t_start_k**4 - ambient**4)
            * a_open
            / (math.pi * (2.0**2 + a_open / math.pi))
        ) / 1000.0
        haz = (
            "FLASH-BURN (>=12.5)"
            if flux_1m >= 12.5
            else (
                "BLISTER (>=4.7)"
                if flux_1m >= 4.7
                else ("PAIN (>=2.5)" if flux_1m >= 2.5 else "SAFE (<2.5)")
            )
        )
        tot_open_j = rad_j + conv_j
        row.update(
            {
                "kind": str(kiln.kind),
                "start_C": round(t_start_c, 1),
                "open_area_m2": round(a_open, 4),
                "end_chamber_C": round(before - 273.15, 1),
                "chamber_drop_C": round(t_start_k - before, 1),
                "peak_loss_kW": round(peak_loss_w / 1000.0, 1),
                "rad_share_pct": round(100.0 * rad_j / max(tot_open_j, 1e-9), 1),
                "open_energy_lost_MJ": round(tot_open_j / 1e6, 2),
                "flux_1m_kW_m2": round(flux_1m, 2),
                "flux_2m_kW_m2": round(flux_2m, 2),
                "ppe_hazard_1m": haz,
                "recovery_min": round(float(f_rec["time_h"]) * 60.0, 1),
                "recovery_gross_MJ": round(float(f_rec["gross_MJ"]) + src_j / 1e6, 2),
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _wave39_cool_job(spec: tuple[str, str]) -> dict[str, Any]:
    mid, sched = spec
    p = RESOLVED_DIR / f"{mid}.yaml"
    row: dict[str, Any] = {
        "study": "39B-glaze-and-crash-cooling",
        "model_id": mid,
        "schedule": sched,
        "status": "ok",
        "error": None,
    }
    try:
        kiln: Any = build.load(p)
        kind = build.kind_of(kiln)
        vol_m3 = _chamber_volume_m3(str(kiln.kind), kind.geometry(kiln))
        regs, inside_charges = _regions_and_inside(kiln)
        held = firing.charge(kiln.load)
        source = _source_for_kiln(kiln)
        ambient = float(kiln.site.ambient.kelvin())
        walls = [TransientWall(r.layers, r.surface, ambient, ambient, area=r.area) for r in regs]
        f1 = _fire_from_walls(
            kiln, regs, walls, inside_charges, held, source, before_inside_k=ambient
        )
        fire_mj = float(f1["gross_MJ"])

        air_gas = gas_mod.still_air(ambient)
        rho_amb = float(air_gas.props(ambient)[0])
        h_amb = float(air_gas.h(ambient))
        acpm = 1.5 if "1.5acpm" in sched else (4.0 if "4.0acpm" in sched else 0.0)
        vent_m_s = (vol_m3 * acpm / 60.0) * rho_amb
        vent_cfm = (vol_m3 * acpm) / FT3_M3

        dt = 120.0
        max_steps = round(96.0 * 3600.0 / dt)
        before = float(f1["chamber_end_K"])
        cool_gross_j = 0.0
        hold_done = False
        hold_steps_left = 0
        pts: list[tuple[float, float]] = [(0.0, before - 273.15)]
        cool_h = 0.0

        for step in range(1, max_steps + 1):
            before_c = before - 273.15
            results = [w.prepare(dt) for w in walls]
            lines = [w.heat_in_line(dt) for w in walls]
            offset = float(sum(a for a, _ in lines))
            slope = float(sum(b for _, b in lines))

            active_vent = acpm > 0.0 and (before_c > 700.0 or before_c < 450.0)

            def _cool_res(
                t_k: float,
                bk: float = before,
                off: float = offset,
                slp: float = slope,
                v_on: bool = active_vent,
            ) -> float:
                q_v = vent_m_s * max(0.0, float(air_gas.h(t_k)) - h_amb) * dt if v_on else 0.0
                taken = held.taken(bk, t_k) + sum(c.taken(bk, t_k) for c in inside_charges)
                return -(off + slp * t_k) - taken - q_v

            low = ambient - 2.0
            high = max(before, max(float(w.temperatures.max()) for w in walls)) + 15.0
            if _cool_res(low) <= 0.0:
                cham = ambient
            else:
                c_val = brentq(_cool_res, low, high, xtol=1e-8)
                assert isinstance(c_val, float)
                cham = c_val

            duty = 0.0
            if sched == "matte-slow-60C-h" and 800.0 <= before_c <= 1050.0:
                t_floor = (before_c - 60.0 * (dt / 3600.0)) + 273.15
                if cham < t_floor:
                    q_req = (
                        offset
                        + slope * t_floor
                        + held.taken(before, t_floor)
                        + sum(c.taken(before, t_floor) for c in inside_charges)
                    )
                    q_kept = max(float(source.kept(t_floor)) * dt, 1e-9)
                    duty = max(0.0, min(1.0, q_req / q_kept))
                    cham = t_floor if duty < 1.0 else cham
            elif sched == "crystal-3h-hold-1090C":
                hold_k = 1090.0 + 273.15
                if not hold_done and hold_steps_left == 0 and cham <= hold_k:
                    hold_steps_left = 90  # 180 min @ 120s step
                if hold_steps_left > 0:
                    q_req = (
                        offset
                        + slope * hold_k
                        + held.taken(before, hold_k)
                        + sum(c.taken(before, hold_k) for c in inside_charges)
                    )
                    q_kept = max(float(source.kept(hold_k)) * dt, 1e-9)
                    duty = max(0.0, min(1.0, q_req / q_kept))
                    cham = hold_k
                    hold_steps_left -= 1
                    if hold_steps_left == 0:
                        hold_done = True

            cool_gross_j += duty * float(source.gross) * dt
            outcomes = [fn(cham) for fn in results]
            for w, res in zip(walls, outcomes, strict=True):
                w.commit(cham, res.surface)
            before = cham
            cool_h = step * dt / 3600.0
            cham_c = cham - 273.15
            pts.append((cool_h, cham_c))
            if cham_c <= 90.0:
                break

        def _cross_rate(tc: float) -> float | None:
            for (t0, c0), (t1, c1) in itertools.pairwise(pts):
                if c1 <= tc < c0:
                    return round((c0 - c1) / max(t1 - t0, 1e-6), 1)
            return None

        t950 = next(
            (
                t0 + (c0 - 950.0) / max(c0 - c1, 1e-9) * (t1 - t0)
                for (t0, c0), (t1, c1) in itertools.pairwise(pts)
                if c1 <= 950.0 < c0
            ),
            None,
        )
        t750 = next(
            (
                t0 + (c0 - 750.0) / max(c0 - c1, 1e-9) * (t1 - t0)
                for (t0, c0), (t1, c1) in itertools.pairwise(pts)
                if c1 <= 750.0 < c0
            ),
            None,
        )
        rate_950_750 = (
            round(200.0 / (t750 - t950), 1)
            if (t950 is not None and t750 is not None and t750 > t950)
            else None
        )
        rate_573 = _cross_rate(573.0)
        cool_mj = cool_gross_j / 1e6
        row.update(
            {
                "kind": str(kiln.kind),
                "fuel_type": _fuel_type(kiln),
                "fire_gross_MJ": round(fire_mj, 1),
                "cool_energy_MJ": round(cool_mj, 2),
                "cool_energy_pct_of_fire": round(100.0 * cool_mj / max(fire_mj, 1e-9), 2),
                "cool_cost_usd": round(_cost_from_gross(kiln, cool_mj), 2),
                "cool_rate_950_750_C_h": rate_950_750,
                "cool_rate_at_573C_C_h": rate_573,
                "quartz_safe": rate_573 is not None and rate_573 <= 100.0,
                "cool_to_90C_h": round(cool_h, 2),
                "vent_cfm": round(vent_cfm, 1),
            }
        )
    except Exception as exc:
        row["status"] = "error"
        row["error"] = f"{type(exc).__name__}: {' '.join(str(exc).split())[:150]}"
    return row


def _plot_wave39(flash_rows: list[dict[str, Any]], cool_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.8, 6.7), constrained_layout=True)

    # Panel 39A: Operator radiant flux at 1 m (kW/m2) & chamber dT / recovery
    pick_scens = (
        ("kahler-salt", "salt-port-2in-30s"),
        ("olsen-50-patent", "draw-ring-4x6in-30s"),
        ("skutt-km-1227-3", "door-crack-10pct-60s"),
        ("example-electric-front-loader", "door-crack-10pct-60s"),
        ("kahler-salt", "door-crack-10pct-60s"),
        ("olsen-50-patent", "door-crack-10pct-60s"),
        ("example-electric-front-loader", "door-open-50pct-60s"),
        ("kahler-salt", "door-open-50pct-60s"),
        ("olsen-50-patent", "door-open-50pct-60s"),
        ("skutt-km-1227-3", "raku-pull-100pct-60s"),
        ("example-electric-front-loader", "raku-pull-100pct-60s"),
        ("olsen-50-patent", "raku-pull-100pct-60s"),
    )
    rmap_f = {
        (str(r["model_id"]), str(r["scenario"])): r for r in flash_rows if r.get("status") == "ok"
    }
    sel = sorted(
        [rmap_f[k] for k in pick_scens if k in rmap_f],
        key=lambda r: float(r["flux_1m_kW_m2"]),
    )
    ys = list(range(len(sel)))
    vals = [max(float(r["flux_1m_kW_m2"]), 0.05) for r in sel]
    cols = [
        "#991b1b"
        if v >= 12.5
        else ("#ea580c" if v >= 4.7 else ("#f59e0b" if v >= 2.5 else "#16a34a"))
        for v in vals
    ]
    ax1.barh(ys, vals, color=cols, height=0.64, alpha=0.9)
    ax1.axvline(2.5, color="#f59e0b", linestyle="--", linewidth=1.1, label="2.5 kW/m2 Pain Limit")
    ax1.axvline(4.7, color="#ea580c", linestyle="--", linewidth=1.1, label="4.7 kW/m2 20s Blister")
    ax1.axvline(12.5, color="#991b1b", linestyle="--", linewidth=1.2, label="12.5 kW/m2 Flash Burn")
    max_fl = max(vals or [20.0])
    for idx, r in enumerate(sel):
        fv = float(r["flux_1m_kW_m2"])
        dt_s = f"{-float(r['chamber_drop_C']):+.0f}C"
        ax1.text(
            fv * 1.13,
            idx,
            f"{fv:.1f} kW/m2 | dT={dt_s} ({r['recovery_min']:.0f}m)",
            va="center",
            fontsize=6.5,
            color="#0f172a",
        )
    ax1.set_xscale("log")
    ax1.set_xlim(0.04, max_fl * 6.8)
    ax1.set_yticks(ys)
    ax1.set_yticklabels(
        [f"{str(r['model_id']).replace('example-', 'ex-')} ({r['scenario']})" for r in sel],
        fontsize=6.8,
    )
    ax1.set_xlabel("Operator Radiant Heat Flux at 1.0 m Distance (kW/m2, log scale)")
    ax1.set_title("39A: Kiln Door-Opening Flash Hazard & Re-Heat Recovery")
    ax1.legend(fontsize=6.9, loc="lower right")
    ax1.grid(axis="x", which="both", linestyle=":", alpha=0.45)

    # Panel 39B: Controlled Glaze Cooling & Safe Crash-Cooling Turnaround
    kiln_ord = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "electric-car-45",
        "olsen-50-patent",
    )
    sch_meta = (
        ("passive-sealed", "Passive Sealed", "#64748b"),
        ("matte-slow-60C-h", "Matte Slow 60 C/h", "#ea580c"),
        ("crystal-3h-hold-1090C", "Crystalline 3h@1090C", "#dc2626"),
        ("safe-crash-1.5acpm", "Quartz-Safe 1.5 ACPM", "#0891b2"),
        ("safe-crash-4.0acpm", "Quartz-Safe 4.0 ACPM", "#2563eb"),
    )
    rmap_c = {
        (str(r["model_id"]), str(r["schedule"])): r for r in cool_rows if r.get("status") == "ok"
    }
    kx = list(range(len(kiln_ord)))
    bw = 0.165
    max_h = 40.0
    for idx_s, (sc, slbl, col) in enumerate(sch_meta):
        offs = (idx_s - 2.0) * bw
        xs_s = [float(i) + offs for i in kx]
        ys_s = [
            float(rmap_c[(m, sc)]["cool_to_90C_h"]) if (m, sc) in rmap_c else 0.0 for m in kiln_ord
        ]
        max_h = max([max_h, *ys_s])
        ax2.bar(xs_s, ys_s, width=bw, color=col, alpha=0.9, label=slbl)
        if sc in ("passive-sealed", "crystal-3h-hold-1090C", "safe-crash-4.0acpm"):
            for i_k, (xv, yv) in enumerate(zip(xs_s, ys_s, strict=True)):
                rec = rmap_c.get((kiln_ord[i_k], sc))
                if not rec:
                    continue
                if sc == "crystal-3h-hold-1090C":
                    tag = f"{yv:.0f}h\n(+{rec['cool_cost_usd']:.1f}U)"
                elif sc == "safe-crash-4.0acpm":
                    shv = float(rec.get("hours_shaved_vs_passive") or 0.0)
                    tag = f"{yv:.0f}h\n(-{shv:.0f}h)"
                else:
                    tag = f"{yv:.0f}h"
                ax2.text(xv, yv + 1.0, tag, ha="center", va="bottom", fontsize=6.0, color=col)
    ax2.set_xticks(kx)
    ax2.set_xticklabels(
        [m.replace("example-", "ex-") for m in kiln_ord], rotation=16, ha="right", fontsize=7.6
    )
    ax2.set_ylim(0.0, max_h * 1.22)
    ax2.set_ylabel("Total Cooldown Time from Firing Shutoff to 90 C Unload (h)")
    ax2.set_title("39B: Active Glaze-Cool Holds vs Quartz-Guarded Crash-Cooling")
    ax2.legend(fontsize=6.9, loc="upper left")
    ax2.grid(axis="y", linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave39_door_flash_and_glaze_cooling.png", dpi=160)
    plt.close(fig)


def run_wave39() -> int:
    models_39a = (
        "kahler-salt",
        "olsen-50-patent",
        "skutt-km-1227-3",
        "example-electric-front-loader",
    )
    scens_39a: tuple[tuple[str, float, float, float, float, bool], ...] = (
        ("salt-port-2in-30s", 1285.0, 0.0, math.pi * (0.0508**2) / 4.0, 30.0, True),
        ("draw-ring-4x6in-30s", 1285.0, 0.0, 0.1016 * 0.1524, 30.0, True),
        ("door-crack-10pct-60s", 1285.0, 0.10, 0.0, 60.0, False),
        ("door-open-50pct-60s", 1285.0, 0.50, 0.0, 60.0, False),
        ("raku-pull-100pct-60s", 980.0, 1.00, 0.0, 60.0, False),
        ("raku-pull-100pct-180s", 980.0, 1.00, 0.0, 180.0, False),
    )
    specs_a = [
        (mid, sc, tc, fr, fa, dur, hon)
        for mid in models_39a
        for sc, tc, fr, fa, dur, hon in scens_39a
    ]
    workers_a = max(1, min(len(specs_a), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_a) as pool:
        flash_rows = list(pool.map(_wave39_flash_job, specs_a))
    _write_table(flash_rows, "wave39_door_opening_flash")

    models_39b = (
        "skutt-km-1227-3",
        "example-electric-front-loader",
        "electric-car-45",
        "olsen-50-patent",
    )
    scens_39b = (
        "passive-sealed",
        "matte-slow-60C-h",
        "crystal-3h-hold-1090C",
        "safe-crash-1.5acpm",
        "safe-crash-4.0acpm",
    )
    specs_b = [(mid, sc) for mid in models_39b for sc in scens_39b]
    workers_b = max(1, min(len(specs_b), (os.cpu_count() or 4) - 1))
    with ProcessPoolExecutor(max_workers=workers_b) as pool:
        cool_rows = list(pool.map(_wave39_cool_job, specs_b))

    pas_map = {
        str(r["model_id"]): float(r["cool_to_90C_h"])
        for r in cool_rows
        if r.get("status") == "ok" and r["schedule"] == "passive-sealed"
    }
    for r in cool_rows:
        if r.get("status") != "ok":
            continue
        ref_h = pas_map.get(str(r["model_id"]))
        r["hours_shaved_vs_passive"] = (
            round(ref_h - float(r["cool_to_90C_h"]), 2) if ref_h is not None else None
        )
    _write_table(cool_rows, "wave39_controlled_and_forced_cooling")

    _plot_wave39(flash_rows, cool_rows)
    _write_design_rules()

    ok_a = sum(1 for r in flash_rows if r.get("status") == "ok")
    ok_b = sum(1 for r in cool_rows if r.get("status") == "ok")
    lines = [
        "## Wave 39 — Door-Opening Flash Hazard & Controlled / Crash Glaze Cooling",
        "",
        f"- **Evaluated:** {ok_a}/{len(flash_rows)} doorway cavity radiation + buoyant exchange"
        f" flash runs + {ok_b}/{len(cool_rows)} controlled matte/crystalline holds & quartz-safe"
        " forced cooling runs.",
        "- **Outputs:** `wave39_door_opening_flash.csv/.json`,"
        " `wave39_controlled_and_forced_cooling.csv/.json`,"
        " `plots/wave39_door_flash_and_glaze_cooling.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 39A — Doorway Flash Loss, Recovery & Operator `1.0 m` Heat Flux (`ISO 13571`)",
        "",
        "| Model | Event | Drop (C) | Peak Loss (kW) | Flux @1m (kW/m2) | Hazard | Re-Heat (min) |",
        "|---|---|---:|---:|---:|---|---:|",
    ]
    for r in flash_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | {r['scenario']} | err | - | - | - | - |")
            continue
        lines.append(
            f"| `{r['model_id']}` | `{r['scenario']}` | -{r['chamber_drop_C']:.1f} "
            f"| {r['peak_loss_kW']:.1f} | {r['flux_1m_kW_m2']:.2f} "
            f"| {r['ppe_hazard_1m']} | {r['recovery_min']:.1f} |"
        )
    lines.extend(
        [
            "",
            "### 39B — Active Glaze-Cool Holds vs Quartz-Guarded (`450-700 C` Sealed) Crash-Cool",
            "",
            "| Model | Schedule | Cool Energy (MJ) | Cost ($) | 950->750 Rate "
            "| @573C Rate | Cool to 90C (h) | vs Passive |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in cool_rows:
        if r.get("status") != "ok":
            lines.append(f"| `{r['model_id']}` | {r['schedule']} | err | - | - | - | - | - |")
            continue
        r95 = f"{r['cool_rate_950_750_C_h']:.1f}" if r["cool_rate_950_750_C_h"] else "-"
        r57 = f"{r['cool_rate_at_573C_C_h']:.1f}" if r["cool_rate_at_573C_C_h"] else "-"
        lines.append(
            f"| `{r['model_id']}` | `{r['schedule']}` | {r['cool_energy_MJ']:.1f} "
            f"| ${r['cool_cost_usd']:.2f} | {r95} C/h | {r57} C/h "
            f"| {r['cool_to_90C_h']:.1f} | {r['hours_shaved_vs_passive']:+.1f} h |"
        )
    _append_summary("<!-- START:WAVE39 -->", "\n".join(lines))
    print(
        f"Wave 39 complete: {ok_a}/{len(flash_rows)} flash"
        f" + {ok_b}/{len(cool_rows)} cool -> {OUT_DIR}"
    )
    return 0


_SCH40_PIPES_MM: tuple[tuple[str, float], ...] = (
    ("1/2 in", 15.80),
    ("3/4 in", 20.93),
    ("1 in", 26.64),
    ("1-1/4 in", 35.05),
    ("1-1/2 in", 40.89),
    ("2 in", 52.50),
    ("2-1/2 in", 62.71),
    ("3 in", 77.93),
    ("4 in", 102.26),
)


def _darcy_pipe_drop_pa(
    q_m3_s: float, d_m: float, length_m: float, rho: float, mu: float
) -> tuple[float, float, float]:
    area = 0.25 * math.pi * d_m * d_m
    vel = q_m3_s / max(area, 1e-12)
    re = (rho * vel * d_m) / max(mu, 1e-12)
    if re < 1.0:
        return 0.0, vel, re
    f_d = 64.0 / re if re < 2300.0 else float(Clamond(re, 0.045e-3 / d_m))
    dp = f_d * (length_m / d_m) * 0.5 * rho * vel * vel
    return dp, vel, re


def _gas_port_info(kiln: Any) -> tuple[int, float]:
    k = str(kiln.kind)
    in2_m2 = 0.0254 * 0.0254
    if k in ("updraft-car", "updraft-box"):
        n_b = 2 * round(kiln.burners.per_side.number())
        d_in = float(si(kiln.burners.port_diameter.quantity("[length]"), "inch"))
        return n_b, n_b * 0.25 * math.pi * d_in * d_in * in2_m2
    if k in ("crossdraft", "catenary"):
        n_b = round(kiln.ports.burner_count.number())
        w_in = float(si(kiln.ports.port_width.quantity("[length]"), "inch"))
        h_in = float(si(kiln.ports.port_height.quantity("[length]"), "inch"))
        return n_b, n_b * w_in * h_in * in2_m2
    if k == "box-gas":
        n_b = len(kiln.burners.left) + len(kiln.burners.right)
        d_in = float(si(kiln.burners.port_diameter.quantity("[length]"), "inch"))
        return n_b, n_b * 0.25 * math.pi * d_in * d_in * in2_m2
    return 1, 0.01


def _plot_wave40(pipe_rows: list[dict[str, Any]], wobbe_rows: list[dict[str, Any]]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16.8, 6.7), constrained_layout=True)

    # Panel 40A: Gas-train SCFH & selected 100 ft low-pressure Sch40 pipe diameter across gas kilns
    s_p = sorted(pipe_rows, key=lambda r: float(r["scfh"]))
    ys = list(range(len(s_p)))
    scfh = [float(r["scfh"]) for r in s_p]
    cols = ["#ea580c" if r["fuel_type"] == "natural-gas" else "#7c3aed" for r in s_p]
    ax1.barh(ys, scfh, color=cols, height=0.64, alpha=0.9)
    max_q = max(scfh or [1000.0])
    for idx, r in enumerate(s_p):
        ax1.text(
            scfh[idx] * 1.12,
            idx,
            f"{r['pipe_lp_100ft']} Sch40 ({scfh[idx]:,.0f} SCFH | v={r['v_port_full_m_s']:.1f}m/s)",
            va="center",
            fontsize=6.5,
            color="#0f172a",
        )
    ax1.set_xscale("log")
    ax1.set_xlim(15.0, max_q * 11.5)
    ax1.set_yticks(ys)
    ax1.set_yticklabels([str(r["model_id"]).replace("example-", "ex-") for r in s_p], fontsize=7.5)
    ax1.set_xlabel("Full-Fire Volumetric Fuel Flow (SCFH, log scale)")
    ax1.set_title("40A: NFPA 54 Low-Pressure Gas Pipe Sizing (100 ft, <= 0.5 in w.c.)")
    handles_40 = [
        Line2D([0], [0], color="#ea580c", lw=6, label="Natural Gas (1000 BTU/ft3, SG=0.64)"),
        Line2D([0], [0], color="#7c3aed", lw=6, label="Propane (2516 BTU/ft3, SG=1.52)"),
    ]
    ax1.legend(handles=handles_40, fontsize=7.1, loc="lower right")
    ax1.grid(axis="x", which="both", linestyle=":", alpha=0.45)

    # Panel 40B: Hydrogen blend Wobbe shift, 1-in pipe derating & flame speed flashback surge
    h2_rows = sorted(
        [r for r in wobbe_rows if r["h2_pct"] is not None],
        key=lambda r: int(r["h2_pct"]),
    )
    hx = [int(r["h2_pct"]) for r in h2_rows]
    wi_sh = [float(r["wobbe_shift_pct"]) for r in h2_rows]
    cap_sh = [float(r["pipe_cap_vs_ng_pct"]) - 100.0 for r in h2_rows]
    sl_vals = [float(r["laminar_flame_speed_m_s"]) for r in h2_rows]

    ax2_r = ax2.twinx()
    ax2.axhspan(-5.0, 5.0, color="#dcfce7", alpha=0.65, label="AGA +-5% Interchangeability Band")
    ax2.plot(
        hx, wi_sh, color="#2563eb", marker="o", linewidth=2.1, label="Wobbe Index Shift vs NG (%)"
    )
    ax2.plot(
        hx,
        cap_sh,
        color="#0891b2",
        marker="s",
        linestyle="--",
        linewidth=1.9,
        label="1-in Pipe kBTU/h Shift (%)",
    )
    ax2_r.plot(
        hx,
        sl_vals,
        color="#dc2626",
        marker="^",
        linewidth=2.1,
        label="Laminar Flame Speed S_L (m/s)",
    )
    ax2.axhline(0.0, color="#475569", linewidth=0.8)
    ax2_r.axhline(
        0.8, color="#b91c1c", linestyle=":", linewidth=1.1, label="Venturi Flashback Alert"
    )
    for xv, slv, wiv in zip(hx, sl_vals, wi_sh, strict=True):
        if xv in (20, 50, 100):
            if xv == 20:
                tx_sl, ty_sl, ha_sl = 23.0, slv - 0.14, "left"
            elif xv == 50:
                tx_sl, ty_sl, ha_sl = 53.0, slv - 0.10, "left"
            else:
                tx_sl, ty_sl, ha_sl = 94.0, slv + 0.08, "right"
            ax2_r.annotate(
                f"{slv:.2f} m/s",
                xy=(xv, slv),
                xytext=(tx_sl, ty_sl),
                ha=ha_sl,
                fontsize=6.8,
                color="#dc2626",
            )
        if xv in (20, 80, 100):
            if xv == 20:
                tx_w, ty_w, ha_w = 23.0, wiv + 1.8, "left"
            elif xv == 80:
                tx_w, ty_w, ha_w = 76.0, wiv - 3.0, "right"
            else:
                tx_w, ty_w, ha_w = 96.0, wiv - 2.6, "right"
            ax2.annotate(
                f"WI {wiv:+.1f}%",
                xy=(xv, wiv),
                xytext=(tx_w, ty_w),
                ha=ha_w,
                fontsize=6.7,
                color="#2563eb",
            )
    ax2.set_xticks([0, 10, 20, 50, 80, 100])
    ax2.set_xlim(-4.0, 108.0)
    ax2.set_ylim(-26.0, 17.5)
    ax2_r.set_ylim(0.0, 2.7)
    ax2.set_xlabel("Hydrogen Volume Fraction in Natural Gas Blend (% H2)")
    ax2.set_ylabel("Wobbe Index & 1-in Pipe Capacity Change vs NG (%)")
    ax2_r.set_ylabel("Laminar Flame Speed S_L (m/s)", color="#dc2626")
    ax2.set_title("40B: Hydrogen Wobbe Interchangeability, Pipe Derating & Flashback")
    h1, l1 = ax2.get_legend_handles_labels()
    h2, l2 = ax2_r.get_legend_handles_labels()
    ax2.legend(h1 + h2, l1 + l2, fontsize=6.5, loc="upper center", ncol=2)
    ax2.grid(True, linestyle=":", alpha=0.45)

    fig.savefig(PLOTS_DIR / "wave40_gas_pipes_and_h2_wobbe.png", dpi=160)
    plt.close(fig)


def run_wave40() -> int:
    import cantera as ct  # pyright: ignore[reportMissingTypeStubs]

    w26 = {
        str(r["model_id"]): r
        for r in json.loads((OUT_DIR / "wave26_master_scorecard.json").read_text("utf-8"))
    }
    w1 = [
        r
        for r in json.loads((OUT_DIR / "wave1_catalog_baseline.json").read_text("utf-8"))
        if r.get("status") == "ok"
        and w26.get(str(r["model_id"]), {}).get("fuel_type") in ("natural-gas", "propane")
    ]
    pipe_rows: list[dict[str, Any]] = []
    for r1 in w1:
        mid = str(r1["model_id"])
        kiln: Any = build.load(RESOLVED_DIR / f"{mid}.yaml")
        ft = str(w26[mid]["fuel_type"])
        peak_kw = float(r1["peak_input_kW"])
        btu_hr = peak_kw * 3412.1416
        is_ng = ft == "natural-gas"
        scfh = btu_hr / (1000.0 if is_ng else 2516.0)
        q_m3_s = scfh * FT3_M3 / 3600.0
        rho_g = 0.784 if is_ng else 1.862
        mu_g = 1.10e-5 if is_ng else 8.10e-6

        sel_25 = ">4 in"
        sel_100 = ">4 in"
        dp_100_wc = 99.0
        vel_pipe = 0.0
        for p_name, d_mm in _SCH40_PIPES_MM:
            dp25, _, _ = _darcy_pipe_drop_pa(q_m3_s, d_mm / 1000.0, 25.0 * 0.3048, rho_g, mu_g)
            if sel_25 == ">4 in" and dp25 <= 124.5:
                sel_25 = p_name
            dp100, v100, _ = _darcy_pipe_drop_pa(q_m3_s, d_mm / 1000.0, 100.0 * 0.3048, rho_g, mu_g)
            if sel_100 == ">4 in" and dp100 <= 124.5:
                sel_100 = p_name
                dp_100_wc = dp100 / 248.84
                vel_pipe = v100

        sel_hp_10psi = "-"
        if not is_ng:
            # High pressure 10 psig (rho scales ~ (14.7+10)/14.7 = 1.68x)
            q_hp = q_m3_s / 1.68
            for p_name, d_mm in _SCH40_PIPES_MM:
                dp_hp, _, _ = _darcy_pipe_drop_pa(
                    q_hp, d_mm / 1000.0, 100.0 * 0.3048, rho_g * 1.68, mu_g
                )
                if dp_hp <= 6894.76:
                    sel_hp_10psi = p_name
                    break

        n_ports, area_port_m2 = _gas_port_info(kiln)
        fobj = gas_mod.natural_gas() if is_ng else gas_mod.propane()
        lam_k = float(kiln.burners.air_ratio.number())
        prod_k = gas_mod.products(fobj, lam_k, 294.261)
        m_fuel_s = (peak_kw * 1000.0) / float(fobj.hhv)
        m_mix_s = m_fuel_s * (1.0 + float(prod_k.air))
        rho_air_mix = 1.20  # cold premix/entrained air+fuel at port entrance
        v_full = (m_mix_s / rho_air_mix) / max(area_port_m2, 1e-9)
        s_l = 0.38 if is_ng else 0.43
        pipe_rows.append(
            {
                "study": "40A-gas-train-pipes",
                "model_id": mid,
                "kind": str(kiln.kind),
                "fuel_type": ft,
                "status": "ok",
                "peak_kW": round(peak_kw, 1),
                "btu_hr": round(btu_hr, 0),
                "scfh": round(scfh, 1),
                "pipe_lp_25ft": sel_25,
                "pipe_lp_100ft": sel_100,
                "dp_lp_100ft_in_wc": round(dp_100_wc, 3),
                "vel_lp_100ft_m_s": round(vel_pipe, 2),
                "pipe_10psi_100ft": sel_hp_10psi,
                "burner_ports": n_ports,
                "total_port_in2": round(area_port_m2 / (0.0254**2), 1),
                "v_port_full_m_s": round(v_full, 2),
                "v_port_20pct_m_s": round(0.20 * v_full, 2),
                "flashback_margin_20pct_x": round((0.20 * v_full) / s_l, 2),
            }
        )
    _write_table(pipe_rows, "wave40_gas_pipe_and_burner_audit")

    # 13-Burner Gas Library & Power-Blower Stoichiometric Audit
    gas_yaml = yaml.safe_load(
        resources.files("kilndesigner.data").joinpath("gas.yaml").read_text("utf-8")
    )
    prop_prod = gas_mod.products(gas_mod.propane(), 1.10, 294.261)
    air_kg_per_mj = float(prop_prod.air) / (float(gas_mod.propane().hhv) / 1e6)
    rho_amb = float(gas_mod.still_air(294.261).props(294.261)[0])
    cat_rows: list[dict[str, Any]] = []
    for name, sp in gas_yaml["venturi_burners"]["models"].items():
        btu_max = float(sp["btu_hr"][-1])
        price = float(sp["price"])
        cat_rows.append(
            {
                "study": "40A-burner-catalog",
                "model": name,
                "kind": "venturi",
                "price_usd": price,
                "max_btu_hr": round(btu_max, 0),
                "blower_cfm": None,
                "req_scfm_110": round(
                    ((btu_max * 0.29307107 / 1e6) * 3600.0 * air_kg_per_mj / rho_amb)
                    / FT3_M3
                    / 60.0,
                    1,
                ),
                "max_lambda_full_fire": None,
                "blower_margin_pct": None,
                "usd_per_100k_btu": round(price / (btu_max / 1e5), 2),
            }
        )
    for name, sp in gas_yaml["power_burners"]["models"].items():
        btu_max = float(sp["btu_hr"])
        price = float(sp["price"])
        b_cfm = float(sp["blower_cfm"])
        req_cfm_10 = (
            ((btu_max * 0.29307107 / 1e6) * (air_kg_per_mj / 1.10) / rho_amb) / FT3_M3
        ) * 60.0
        req_cfm_110 = req_cfm_10 * 1.10
        cat_rows.append(
            {
                "study": "40A-burner-catalog",
                "model": name,
                "kind": "power_burner",
                "price_usd": price,
                "max_btu_hr": round(btu_max, 0),
                "blower_cfm": b_cfm,
                "req_scfm_110": round(req_cfm_110, 1),
                "max_lambda_full_fire": round(b_cfm / max(req_cfm_10, 1e-6), 2),
                "blower_margin_pct": round(100.0 * (b_cfm / max(req_cfm_110, 1e-6) - 1.0), 1),
                "usd_per_100k_btu": round(price / (btu_max / 1e5), 2),
            }
        )
    _write_table(cat_rows, "wave40_burner_blower_catalog")

    # 40B: Cantera Wobbe index, 1-in x 100 ft pipe derating & flashback laminar flame speed
    g = ct.Solution("gri30.yaml")
    rho_air_std = float(gas_mod.still_air(294.261).props(294.261)[0])
    molar_hhv_kj = {"CH4": 890.4, "H2": 285.8, "C3H8": 2219.2, "CO2": 0.0}
    specs_40b: tuple[tuple[str, int | None, dict[str, float], float], ...] = (
        ("ng-ch4", 0, {"CH4": 1.0}, 0.38),
        ("h2-10pct", 10, {"CH4": 0.90, "H2": 0.10}, 0.41),
        ("h2-20pct", 20, {"CH4": 0.80, "H2": 0.20}, 0.46),
        ("h2-50pct", 50, {"CH4": 0.50, "H2": 0.50}, 0.78),
        ("h2-80pct", 80, {"CH4": 0.20, "H2": 0.80}, 1.58),
        ("green-h2-100pct", 100, {"H2": 1.0}, 2.35),
        ("propane-c3h8", None, {"C3H8": 1.0}, 0.43),
        ("biogas-60-40", None, {"CH4": 0.60, "CO2": 0.40}, 0.25),
    )
    wobbe_rows: list[dict[str, Any]] = []
    d_1in = 0.02664
    len_100 = 100.0 * 0.3048
    for gid, h2_p, comp, s_l in specs_40b:
        g.TPX = 294.261, gas_mod.ATM, comp
        rho_f = float(g.density_mass)
        mu_f = float(g.viscosity)
        sg = rho_f / rho_air_std
        # Volumetric HHV at 70 F / 1 atm (molar volume ~0.02413 m3/mol; ratio invariant)
        mol_vol_std = (8.3144626 * 294.261) / gas_mod.ATM
        hhv_mj_m3 = sum(frac * molar_hhv_kj[sp] for sp, frac in comp.items()) / (mol_vol_std * 1e3)
        btu_ft3 = (hhv_mj_m3 * 1e6 / 1055.056) * FT3_M3
        wobbe_mj_m3 = hhv_mj_m3 / math.sqrt(sg)

        def _cap_res(q_v: float, rf: float = rho_f, mf: float = mu_f) -> float:
            dp, _, _ = _darcy_pipe_drop_pa(q_v, d_1in, len_100, rf, mf)
            return dp - 124.5

        q_max = float(brentq(_cap_res, 1e-6, 0.05))  # type: ignore[arg-type]
        scfh_max = (q_max * 3600.0) / FT3_M3
        kbtu_1in = (scfh_max * btu_ft3) / 1000.0
        wobbe_rows.append(
            {
                "study": "40B-wobbe-interchangeability",
                "gas_id": gid,
                "h2_pct": h2_p,
                "specific_gravity": round(sg, 3),
                "viscosity_uPa_s": round(mu_f * 1e6, 2),
                "hhv_MJ_m3": round(hhv_mj_m3, 2),
                "hhv_btu_ft3": round(btu_ft3, 0),
                "wobbe_MJ_m3": round(wobbe_mj_m3, 2),
                "pipe_1in_100ft_scfh": round(scfh_max, 1),
                "pipe_1in_100ft_kbtu_h": round(kbtu_1in, 1),
                "laminar_flame_speed_m_s": s_l,
                "flame_speed_ratio_vs_ng": round(s_l / 0.38, 2),
            }
        )
    ref_ng = next(r for r in wobbe_rows if r["gas_id"] == "ng-ch4")
    for r in wobbe_rows:
        dw = 100.0 * (float(r["wobbe_MJ_m3"]) / float(ref_ng["wobbe_MJ_m3"]) - 1.0)
        r["wobbe_shift_pct"] = round(dw, 2)
        r["aga_interchangeable_5pct"] = abs(dw) <= 5.0
        r["pipe_cap_vs_ng_pct"] = round(
            100.0 * float(r["pipe_1in_100ft_kbtu_h"]) / float(ref_ng["pipe_1in_100ft_kbtu_h"]),
            1,
        )
    _write_table(wobbe_rows, "wave40_wobbe_and_pipe_derating")

    _plot_wave40(pipe_rows, wobbe_rows)
    _write_design_rules()

    lines = [
        "## Wave 40 — NFPA 54 Gas-Train Sizing, Power Blowers & Hydrogen Wobbe Interchangeability",
        "",
        f"- **Evaluated:** {len(pipe_rows)} catalog gas kilns (`Clamond` Sch40 pipe sizing &"
        f" burner port velocity), {len(cat_rows)} library venturi/power burners, and"
        f" {len(wobbe_rows)} Cantera fuel gases (`0..100% H2`, Propane, Biogas).",
        "- **Outputs:** `wave40_gas_pipe_and_burner_audit.csv/.json`,"
        " `wave40_burner_blower_catalog.csv/.json`, `wave40_wobbe_and_pipe_derating.csv/.json`,"
        " `plots/wave40_gas_pipes_and_h2_wobbe.png`, and updated `DESIGN_RULES.md`.",
        "",
        "### 40A — Catalog Kiln Sch40 Gas-Train Sizing & Burner Port Velocities",
        "",
        "| Model | Fuel | kBTU/h | SCFH | LP 25ft | LP 100ft | 10psi 100ft "
        "| Port Area (in2) | Full v (m/s) | 20% Ratio vs S_L |",
        "|---|---|---:|---:|---|---|---|---:|---:|---:|",
    ]
    for r in pipe_rows:
        lines.append(
            f"| `{r['model_id']}` | {r['fuel_type']} | {r['btu_hr'] / 1000.0:,.0f} "
            f"| {r['scfh']:,.0f} | {r['pipe_lp_25ft']} | {r['pipe_lp_100ft']} "
            f"| {r['pipe_10psi_100ft']} | {r['total_port_in2']:.1f} "
            f"| {r['v_port_full_m_s']:.2f} | {r['flashback_margin_20pct_x']:.1f}x |"
        )
    lines.extend(
        [
            "",
            "### 40B — Hydrogen Blending, Wobbe Index, 1-in Pipe Delivery & Flame Speed",
            "",
            "| Gas | SG | HHV (BTU/ft3) | Wobbe (MJ/m3) | dWobbe | 1in Pipe (kBTU/h) "
            "| Cap vs NG | S_L (m/s) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for r in wobbe_rows:
        lines.append(
            f"| `{r['gas_id']}` | {r['specific_gravity']:.3f} | {r['hhv_btu_ft3']:.0f} "
            f"| {r['wobbe_MJ_m3']:.2f} | {r['wobbe_shift_pct']:+.1f}% "
            f"| {r['pipe_1in_100ft_kbtu_h']:.0f} | {r['pipe_cap_vs_ng_pct']:.1f}% "
            f"| {r['laminar_flame_speed_m_s']:.2f} |"
        )
    _append_summary("<!-- START:WAVE40 -->", "\n".join(lines))
    print(f"Wave 40 complete: {len(pipe_rows)} kilns + {len(wobbe_rows)} wobbe -> {OUT_DIR}")
    return 0
