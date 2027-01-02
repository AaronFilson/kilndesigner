# pyright: reportUnusedFunction=false
"""Markdown design-rule generators distilled from waves 1-83."""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from .common import OUT_DIR


def _write_design_rules() -> None:
    """Distill Waves 1-12 real-solver JSON datasets into out/performance_studies/DESIGN_RULES.md."""
    w1 = [
        r
        for r in json.loads((OUT_DIR / "wave1_catalog_baseline.json").read_text("utf-8"))
        if r.get("status") == "ok"
    ]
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
    w5 = [
        r
        for r in json.loads((OUT_DIR / "wave5_chimney_hydraulics.json").read_text("utf-8"))
        if r.get("status") == "ok"
    ]
    w7 = [
        r
        for r in json.loads((OUT_DIR / "wave7_stoking_flues_coils.json").read_text("utf-8"))
        if r.get("status") == "ok"
    ]
    w8_econ = json.loads((OUT_DIR / "wave8_economics_scorecard.json").read_text("utf-8"))
    w9 = [
        r
        for r in json.loads((OUT_DIR / "wave9_transient_anatomy.json").read_text("utf-8"))
        if r.get("status") == "ok"
    ]

    best_eff = max(w1, key=lambda r: float(r["ware_efficiency_pct"] or 0.0))
    cheapest = w8_econ[0]
    cheapest_wood = next(r for r in w8_econ if r["fuel_type"] == "wood")

    bowen_b = next(r for r in w3 if r["model_id"] == "bowen-mountain" and r["variant"] == "base")
    bowen_2 = next(
        r for r in w3 if r["model_id"] == "bowen-mountain" and r["variant"] == "2in-kaowool"
    )
    pat_90 = next(
        r for r in w5 if r["model_id"] == "olsen-50-patent" and r["variant"] == "4x4.5x5in"
    )
    pat_126 = next(
        r for r in w5 if r["model_id"] == "olsen-50-patent" and r["variant"] == "4x4.5x7in"
    )
    ff_d60 = next(
        r for r in w7 if r["model_id"] == "olsen-fast-fire" and r["variant"] == "paced-damper-60C/h"
    )
    ff_o60 = next(
        r for r in w7 if r["model_id"] == "olsen-fast-fire" and r["variant"] == "paced-openup-60C/h"
    )
    k_10 = next(r for r in w4 if r["model_id"] == "kahler-salt" and r["variant"] == "lam=1.00")
    k_14 = next(r for r in w4 if r["model_id"] == "kahler-salt" and r["variant"] == "lam=1.40")
    fastest_573 = max(w9, key=lambda r: float(r["rate_at_573C_C_h"] or 0.0))

    wood_pen = 100.0 * (ff_o60["wood_burned_kg"] / ff_d60["wood_burned_kg"] - 1.0)
    air_pen = 100.0 * (k_14["gross_energy_MJ"] / k_10["gross_energy_MJ"] - 1.0)
    doc = [
        "# KilnDesigner Quantitative Engineering Design Rules (Waves 1-12)",
        "",
        "Synthesized directly from real-solver datasets (`STRICT_REAL_SOLVE = True`).",
        "",
        "1. **Backup Fiber Blanket Transforms Dense Brick Kilns (`Wave 3`):** Adding `2 in`"
        f" Kaowool backing on `bowen-mountain` cuts loss from `{bowen_b['steady_loss_W']:.0f}"
        f" W` to `{bowen_2['steady_loss_W']:.0f} W`, dropping Cone 10 firing energy from"
        f" `{bowen_b['gross_energy_MJ']:.0f} MJ` (stalled) to `{bowen_2['gross_energy_MJ']:.0f}"
        f" MJ` (`{bowen_2['time_to_target_h']:.2f} h`).",
        "2. **Flue Geometry & Draft Authority (`Wave 5`):** `olsen-50-patent` runs negative"
        f" full-fire draft (`{pat_90['draft_surplus_Pa']:.2f} Pa`) at its printed `90 sq in` flues;"
        f" widening exit length `5 -> 7 in` (`126 sq in`) turns draft cleanly positive"
        f" (`{pat_126['draft_surplus_Pa']:+.2f} Pa`).",
        "3. **Combustion Stoichiometry Discipline (`Wave 4`):** Running 40% excess air"
        f" (`lambda=1.40`) on `kahler-salt` raises Cone 10 fuel burn from"
        f" `{k_10['gross_energy_MJ']:.0f} MJ` (`lam=1.00`) to `{k_14['gross_energy_MJ']:.0f} MJ`"
        f" (`+{air_pen:.0f}%`).",
        "4. **Damper Control vs Open-Up Wood Stoking (`Wave 7`):** Holding a slow `60 C/h`"
        f" climb by fuel-starving with mouths wide open burns `{ff_o60['wood_burned_kg']:.0f} kg`"
        f" on `olsen-fast-fire` vs `{ff_d60['wood_burned_kg']:.0f} kg` with damper control"
        f" (`+{wood_pen:.0f}%` wood penalty).",
        "5. **Thermal Shock & Quartz-Inversion Ramp (`Wave 9`):** Unthrottled full-fire"
        f" wood/updraft kilns cross `573 C` rapidly (`{fastest_573['model_id']}` hits"
        f" `{fastest_573['rate_at_573C_C_h']:.0f} C/h` at `573 C`), requiring early pacing.",
        "6. **Operating Economics Benchmarks (`Waves 1 & 8`):** Highest ware efficiency in"
        f" catalog is `{best_eff['model_id']}` (`{best_eff['ware_efficiency_pct']:.1f}%`);"
        f" low cost/kg ware is `{cheapest['model_id']}` (`${cheapest['cost_per_kg_ware_usd']:.3f}"
        f"/kg` @ NG `$1.60/therm`), and lowest-cost wood kiln is `{cheapest_wood['model_id']}`"
        f" (`${cheapest_wood['cost_per_kg_ware_usd']:.3f}/kg`,"
        f" `${cheapest_wood['cost_per_firing_usd']:.2f}/firing`).",
    ]
    w11_path = OUT_DIR / "wave11_fuel_switching.json"
    if w11_path.exists():
        w11 = [r for r in json.loads(w11_path.read_text("utf-8")) if r.get("status") == "ok"]
        s11a = [r for r in w11 if r.get("study") == "11A-ng-vs-propane"]
        by_m11: dict[str, dict[str, dict[str, Any]]] = {}
        for r in s11a:
            by_m11.setdefault(str(r["model_id"]), {})[str(r["fuel"])] = r
        e_deltas: list[float] = []
        cost_ratios: list[float] = []
        for pair in by_m11.values():
            if "natural-gas" in pair and "propane" in pair:
                ng, pr = pair["natural-gas"], pair["propane"]
                if ng.get("gross_energy_MJ") and pr.get("gross_energy_MJ"):
                    e_deltas.append(100.0 * (pr["gross_energy_MJ"] / ng["gross_energy_MJ"] - 1.0))
                if ng.get("cost_per_firing_usd") and pr.get("cost_per_firing_usd"):
                    cost_ratios.append(pr["cost_per_firing_usd"] / ng["cost_per_firing_usd"])
        s11b = [r for r in w11 if r.get("study") == "11B-wood-species-hhv"]
        m17 = next(
            (r for r in s11b if r["model_id"] == "meaders-groundhog" and r["hhv_MJ_kg"] == 17.0),
            None,
        )
        m20 = next(
            (r for r in s11b if r["model_id"] == "meaders-groundhog" and r["hhv_MJ_kg"] == 20.5),
            None,
        )
        if e_deltas and cost_ratios:
            wood_note = ""
            if m17 and m20 and m17.get("wood_burned_kg") and m20.get("wood_burned_kg"):
                w_drop = 100.0 * (1.0 - m20["wood_burned_kg"] / m17["wood_burned_kg"])
                wood_note = (
                    f" On wood kilns (`meaders-groundhog`), raising dry HHV from `17.0` to"
                    f" `20.5 MJ/kg` reduces wood mass `{m17['wood_burned_kg']:.0f} ->"
                    f" {m20['wood_burned_kg']:.0f} kg` (`-{w_drop:.1f}%`)."
                )
            doc.append(
                "7. **Fuel Switching Economics (`Wave 11`):** At identical HHV firing rates across"
                " 10 gas kilns, propane shifts gross energy by"
                f" `{sum(e_deltas) / len(e_deltas):+.1f}%` mean via lower H2O flue enthalpy loss,"
                " but at US studio tariffs (`$3.20/gal` propane vs `$1.60/therm` NG) costs"
                f" `{sum(cost_ratios) / len(cost_ratios):.2f}x` more per firing.{wood_note}"
            )
    w12_path = OUT_DIR / "wave12_sensitivity_tornado.json"
    if w12_path.exists():
        w12 = json.loads(w12_path.read_text("utf-8"))
        top_by_m: list[str] = []
        seen_m: set[str] = set()
        for r in w12:
            mid = str(r["model_id"])
            if mid in seen_m:
                continue
            seen_m.add(mid)
            top_by_m.append(
                f"`{mid}`: {r['lever']} (`swing={r['energy_swing_pct']:.1f}%`,"
                f" `e={r['energy_elasticity']:+.2f}`)"
            )
        if top_by_m:
            doc.append(
                "8. **Top Normalized Energy Sensitivity Drivers (`Wave 12` OAT Tornado):** "
                + "; ".join(top_by_m)
                + "."
            )
    w13_path = OUT_DIR / "wave13_cooldown_turnaround.json"
    if w13_path.exists():
        w13 = [r for r in json.loads(w13_path.read_text("utf-8")) if r.get("status") == "ok"]
        fastest_turn = min(
            (r for r in w13 if r.get("total_turnaround_h") is not None),
            key=lambda r: float(r["total_turnaround_h"]),
            default=None,
        )
        slowest_cool = max(
            (r for r in w13 if r.get("cool_to_90C_h") is not None),
            key=lambda r: float(r["cool_to_90C_h"]),
            default=None,
        )
        max_soak = max(
            (r for r in w13 if r.get("skin_soak_rise_C") is not None),
            key=lambda r: float(r["skin_soak_rise_C"]),
            default=None,
        )
        if fastest_turn and slowest_cool and max_soak:
            doc.append(
                "9. **Passive Cooldown, Post-Shutoff Skin Soak-Through & Weekly Throughput"
                f" (`Wave 13`):** Fastest full studio turnaround (`fire + cool to 90 C`) is"
                f" `{fastest_turn['model_id']}` at `{fastest_turn['total_turnaround_h']:.1f} h`"
                f" (`{fastest_turn['max_firings_per_week']:.1f} firings/week`), whereas heavy"
                f" `{slowest_cool['model_id']}` takes `{slowest_cool['cool_to_90C_h']:.1f} h` to"
                f" cool (`{slowest_cool['total_turnaround_h']:.1f} h` turnaround). Sealed IFB kilns"
                " experience post-shutoff exterior heat-wave soak-through"
                f" (`{max_soak['model_id']}` skin rises `{max_soak['skin_at_shutoff_C']:.1f} ->"
                f" {max_soak['post_shutoff_peak_skin_C']:.1f} C`,"
                f" `+{max_soak['skin_soak_rise_C']:.1f} C` after power/fuel off)."
            )
    w14_path = OUT_DIR / "wave14_pareto_grids.json"
    if w14_path.exists():
        w14 = [
            r
            for r in json.loads(w14_path.read_text("utf-8"))
            if r.get("status") == "ok" and r.get("is_pareto_optimal")
        ]
        if w14:
            by_s: dict[str, list[dict[str, Any]]] = {}
            for r in w14:
                by_s.setdefault(str(r["study"]), []).append(r)
            parts14: list[str] = []
            for st, srows in sorted(by_s.items()):
                cheapest_p = min(srows, key=lambda r: float(r["cost_per_kg_ware_usd"]))
                fastest_p = min(srows, key=lambda r: float(r["time_to_target_h"]))
                parts14.append(
                    f"`{st}` (`{len(srows)}` Pareto pts: min cost"
                    f" `${cheapest_p['cost_per_kg_ware_usd']:.3f}/kg` @ {cheapest_p['variant']};"
                    f" min climb `{fastest_p['time_to_target_h']:.2f}h` @ {fastest_p['variant']})"
                )
            doc.append(
                "10. **Coupled 2D Multi-Objective Pareto Frontiers (`Wave 14`):** "
                + "; ".join(parts14)
                + "."
            )
    w15_path = OUT_DIR / "wave15_heat_transfer_physics.json"
    if w15_path.exists():
        w15 = [r for r in json.loads(w15_path.read_text("utf-8")) if r.get("status") == "ok"]
        s15b = [r for r in w15 if r.get("study") == "15B-temp-regime-crossover"]
        if s15b:
            t1285 = [r for r in s15b if int(r["temp_C"]) == 1285]
            if t1285:
                min_rad = min(t1285, key=lambda r: float(r["rad_share_pct"]))
                max_h = max(t1285, key=lambda r: float(r["h_total_W_m2K"]))
                doc.append(
                    "11. **Gas Radiation Dominance & Setting Clearance (`Wave 15`):** At Cone 10"
                    f" (`1285 C`), Bordbar gas radiation contributes at least"
                    f" `{min_rad['rad_share_pct']:.1f}%` (`{min_rad['model_id']}`) up to"
                    f" `> 96%` of gas-to-ware `h_total` (peaking at `{max_h['h_total_W_m2K']:.1f}"
                    f" W/m2K` in `{max_h['model_id']}`), making beam length and gas temperature"
                    " dominate over forced velocity convection."
                )
    w16a_path = OUT_DIR / "wave16_studio_carbon_annual.json"
    w16b_path = OUT_DIR / "wave16_retrofit_payback.json"
    if w16a_path.exists() and w16b_path.exists():
        w16a = json.loads(w16a_path.read_text("utf-8"))
        w16b = json.loads(w16b_path.read_text("utf-8"))
        low_clean_elec = min(
            (
                r
                for r in w16a
                if r.get("fuel_type") == "electric"
                and r.get("clean_grid_co2_per_kg_ware") is not None
            ),
            key=lambda r: float(r["clean_grid_co2_per_kg_ware"]),
            default=None,
        )
        low_gas = min(
            (
                r
                for r in w16a
                if r.get("fuel_type") in ("natural-gas", "propane")
                and r.get("fossil_co2_kg_per_kg_ware") is not None
            ),
            key=lambda r: float(r["fossil_co2_kg_per_kg_ware"]),
            default=None,
        )
        fast_roi = min(
            (r for r in w16b if r.get("payback_firings") is not None),
            key=lambda r: float(r["payback_firings"]),
            default=None,
        )
        if low_clean_elec and low_gas and fast_roi:
            doc.append(
                "12. **Cantera Carbon Footprint & Fastest Payback Retrofits (`Wave 16`):**"
                f" Lowest fossil gas CO2 is `{low_gas['model_id']}` (`{low_gas['fuel_type']}`,"
                f" `{low_gas['fossil_co2_kg_per_kg_ware']:.3f} kg/kg ware`), vs EPA-grid electric"
                f" (`{low_clean_elec['model_id']}` clean-grid"
                f" `{low_clean_elec['clean_grid_co2_per_kg_ware']:.3f} kg/kg ware`, EPA"
                f" `{low_clean_elec['fossil_co2_kg_per_kg_ware']:.3f}`). Fastest payback"
                f" is `{fast_roi['model_id']}` ({fast_roi['upgrade']}: breaks even in"
                f" `{fast_roi['payback_firings']:.1f}` firings,"
                f" `${fast_roi['savings_per_firing_usd']:.2f}/firing` saved)."
            )
    w17_path = OUT_DIR / "wave17_hydraulic_and_startup.json"
    if w17_path.exists():
        w17 = [r for r in json.loads(w17_path.read_text("utf-8")) if r.get("status") == "ok"]
        s17a = [r for r in w17 if r.get("study") == "17A-leg-loss-anatomy"]
        s17b = [r for r in w17 if r.get("study") == "17B-cold-chimney-warmup"]
        if s17a:
            max_loss = max(s17a, key=lambda r: float(r["total_loss_Pa"]))
            m1_dns = next(
                (
                    r
                    for r in s17b
                    if r["model_id"] == "kahler-salt"
                    and r["chimney_material"] == "firebrick-high-duty-jet-dp"
                    and r.get("minute") == 1
                ),
                None,
            )
            m1_ifb = next(
                (
                    r
                    for r in s17b
                    if r["model_id"] == "kahler-salt"
                    and r["chimney_material"] == "ifb-k23"
                    and r.get("minute") == 1
                ),
                None,
            )
            cold_note = ""
            if m1_dns and m1_ifb:
                cold_note = (
                    f" At 1 min (`400 C` preheat), switching `kahler-salt`'s chimney from dense"
                    f" brick to `ifb-k23` lifts startup draft from `{m1_dns['surplus_Pa']:+.2f}`"
                    f" to `{m1_ifb['surplus_Pa']:+.2f} Pa` (`{m1_dns['pct_settled_lift']:.1f}%`"
                    f" vs `{m1_ifb['pct_settled_lift']:.1f}%` of settled lift)."
                )
            doc.append(
                "13. **Hydraulic Bottlenecks & Cold-Chimney Startup (`Wave 17`):** Highest peak"
                f" flow resistance in catalog is `{max_loss['model_id']}`"
                f" (`{max_loss['total_loss_Pa']:.1f} Pa`, dominated by"
                f" `{max_loss['top_loss_leg']}` at"
                f" `{max_loss['top_loss_pct']:.0f}%`).{cold_note}"
            )
    w18a_path = OUT_DIR / "wave18_propane_vaporization.json"
    w18b_path = OUT_DIR / "wave18_electric_utility_matrix.json"
    if w18a_path.exists() and w18b_path.exists():
        w18a = json.loads(w18a_path.read_text("utf-8"))
        w18b = json.loads(w18b_path.read_text("utf-8"))
        o50_0f = next(
            (r for r in w18a if r["model_id"] == "olsen-50-patent" and r["ambient_F"] == 0),
            None,
        )
        ecar_rows = [r for r in w18b if r["model_id"] == "electric-car-45" and r["status"] == "ok"]
        if o50_0f and ecar_rows:
            r240_1 = next((r for r in ecar_rows if r["voltage_V"] == 240 and r["phase"] == 1), None)
            r480_3 = next((r for r in ecar_rows if r["voltage_V"] == 480 and r["phase"] == 3), None)
            el_note = ""
            if r240_1 and r480_3:
                el_note = (
                    f" On `electric-car-45` (`48 kW`), moving from `240 V 1ph`"
                    f" (`{r240_1['breaker_A']} A` breaker) to `480 V 3ph` drops the NEC breaker"
                    f" to `{r480_3['breaker_A']} A`."
                )
            doc.append(
                "14. **Cold-Weather Propane Vaporization & Utility Breakers (`Wave 18`):** At `0 F`"
                f" (`{o50_0f['vapour_psig']} psig`), firing `olsen-50-patent` demands"
                f" `{o50_0f['min_100lb_cyls_25pct']}` parallel 100-lb cylinders (25% full) or a"
                f" `1,000+ gal` tank (`<= 396k BTU/hr` at 500 gal).{el_note}"
            )
    w19_path = OUT_DIR / "wave19_composite_wall_matrix.json"
    if w19_path.exists():
        w19 = [r for r in json.loads(w19_path.read_text("utf-8")) if r.get("status") == "ok"]
        backed = [r for r in w19 if r.get("backup_id") != "none"]
        unsafe = [r for r in backed if not r.get("backup_safe")]
        if backed:
            worst = (
                min(unsafe, key=lambda r: float(r["backup_margin_C"] or 0.0))
                if unsafe
                else min(backed, key=lambda r: float(r["backup_margin_C"] or 0.0))
            )
            safe_prom = next(
                (
                    r
                    for r in backed
                    if r["hot_id"] == "ifb-k26"
                    and r["backup_id"] == "calcium-silicate-promasil-1100"
                ),
                None,
            )
            prom_note = ""
            if safe_prom:
                prom_note = (
                    f" By contrast, pairing `2 in Promasil-1100` behind `4.5 in IFB K-26` drops"
                    f" the interface to `{safe_prom['interface_C']:.0f} C`"
                    f" (`{safe_prom['backup_margin_C']:+.0f} C` margin)."
                )
            doc.append(
                "15. **Composite Wall Backup Over-Temperature Guardrail (`Wave 19`):** Out of"
                f" `{len(backed)}` backed walls at Cone 10 (`1285 C`), `{len(unsafe)}` exceed the"
                " backup layer's rated `max_service` at steady state (worst:"
                f" `{worst['hot_label']}` + `{worst['backup_label']}` runs"
                f" `{worst['interface_C']:.0f} C` at the interface vs"
                f" `{worst['backup_max_C']:.0f} C`"
                f" limit, `{worst['backup_margin_C']:+.0f} C` margin).{prom_note}"
            )
    w20a_path = OUT_DIR / "wave20_soak_penalties.json"
    w20b_path = OUT_DIR / "wave20_ramp_schedules.json"
    if w20a_path.exists() and w20b_path.exists():
        w20a = [r for r in json.loads(w20a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w20b = [r for r in json.loads(w20b_path.read_text("utf-8")) if r.get("status") == "ok"]
        s60 = [r for r in w20a if int(r["soak_min"]) == 60]
        s240 = [r for r in w20a if int(r["soak_min"]) == 240]
        ks60 = next(
            (r for r in w20b if r["model_id"] == "kahler-salt" and r["schedule"] == "60C/h"), None
        )
        sk60 = next(
            (r for r in w20b if r["model_id"] == "skutt-km-1227-3" and r["schedule"] == "60C/h"),
            None,
        )
        if s60 and s240:
            max_60 = max(s60, key=lambda r: float(r["soak_penalty_pct"] or 0.0))
            min_60 = min(s60, key=lambda r: float(r["soak_penalty_pct"] or 0.0))
            max_240 = max(s240, key=lambda r: float(r["soak_penalty_pct"] or 0.0))
            sched_note = ""
            if ks60 and sk60:
                sched_note = (
                    f" Controlling a slow `60 C/h` schedule from cold costs"
                    f" `{ks60['energy_vs_flatout_pct']:+.1f}%` extra fuel on dense-brick"
                    f" `kahler-salt` vs `{sk60['energy_vs_flatout_pct']:+.1f}%` on IFB"
                    f" `skutt-km-1227-3`."
                )
            doc.append(
                "16. **Peak Cone-10 Soak & Controlled Ramp Energy Tax (`Wave 20`):** A 60-minute"
                f" Cone 10 soak adds `{min_60['soak_penalty_pct']:.1f}%` (`{min_60['model_id']}`)"
                f" to `{max_60['soak_penalty_pct']:.1f}%` (`{max_60['model_id']}`)"
                " over ramp energy;"
                f" holding 4 hours reaches `+{max_240['soak_penalty_pct']:.1f}%`"
                f" (`{max_240['model_id']}`).{sched_note}"
            )
    w21a_path = OUT_DIR / "wave21_bisque_glaze_cycle.json"
    w21b_path = OUT_DIR / "wave21_hybrid_studio_matrix.json"
    if w21a_path.exists() and w21b_path.exists():
        w21a = [r for r in json.loads(w21a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w21b = json.loads(w21b_path.read_text("utf-8"))
        if w21a and w21b:
            low_cyc = min(w21a, key=lambda r: float(r["cycle_cost_per_kg_usd"]))
            high_cyc = max(w21a, key=lambda r: float(r["cycle_cost_per_kg_usd"]))
            best_hyb = max(
                (r for r in w21b if r.get("architecture") == "hybrid"),
                key=lambda r: float(r.get("savings_vs_single_usd") or -1e9),
                default=None,
            )
            hyb_note = ""
            if best_hyb is not None:
                hyb_note = (
                    f" Moving Cone 04 bisque to an electric `skutt-km-1227-3` while keeping"
                    f" `{best_hyb['glaze_kiln']}` for Cone 10 glaze saves"
                    f" `${best_hyb['savings_vs_single_usd']:.0f}` and"
                    f" `{-float(best_hyb['co2_delta_vs_single_kg']):.0f} kg` CO2 per 1,000 kg"
                    " finished ware/yr."
                )
            doc.append(
                "17. **Bisque+Glaze Full-Cycle & Hybrid Studio Economics (`Wave 21`):** Combined"
                " Cone 04 bisque + Cone 10 glaze firing spans"
                f" `${low_cyc['cycle_cost_per_kg_usd']:.3f}/kg` (`{low_cyc['model_id']}`) to"
                f" `${high_cyc['cycle_cost_per_kg_usd']:.3f}/kg` (`{high_cyc['model_id']}`),"
                " with bisque consuming"
                f" `{min(float(r['bisque_energy_share_pct']) for r in w21a):.1f}%` to"
                f" `{max(float(r['bisque_energy_share_pct']) for r in w21a):.1f}%` of total"
                f" lifecycle kiln energy.{hyb_note}"
            )
    w22_path = OUT_DIR / "wave22_structural_mass_footprint.json"
    if w22_path.exists():
        w22 = [r for r in json.loads(w22_path.read_text("utf-8")) if r.get("status") == "ok"]
        if w22:
            light = min(w22, key=lambda r: float(r["loaded_total_mass_kg"]))
            heavy = max(w22, key=lambda r: float(r["loaded_total_mass_kg"]))
            over_150 = sum(1 for r in w22 if float(r["floor_load_psf"]) > 150.0)
            over_350 = sum(1 for r in w22 if float(r["floor_load_psf"]) > 350.0)
            top_prod = max(w22, key=lambda r: float(r["ware_per_footprint_kg_m2"]))
            doc.append(
                "18. **OpenCascade B-Rep Structural Mass & Slab Loading (`Wave 22`):** Loaded"
                f" kiln weights span `{light['loaded_total_mass_kg']:,.0f} kg`"
                f" (`{light['model_id']}`, `{light['floor_load_psf']:.0f} psf`) to"
                f" `{heavy['loaded_total_mass_kg']:,.0f} kg` (`{heavy['model_id']}`,"
                f" `{heavy['floor_load_psf']:.0f} psf`); `{over_150}/{len(w22)}` models exceed"
                f" standard `150 psf` residential concrete slabs and `{over_350}/{len(w22)}`"
                f" exceed `350 psf`. Highest ware floor density is `{top_prod['model_id']}`"
                f" (`{top_prod['ware_per_footprint_kg_m2']:.1f} kg ware/m2`)."
            )
    w23_path = OUT_DIR / "wave23_synthesizer_benchmark.json"
    if w23_path.exists():
        w23 = json.loads(w23_path.read_text("utf-8"))
        ok_23 = [r for r in w23 if r.get("status") == "ok"]
        synth_ok = sum(1 for r in w23 if r.get("synth_ok"))
        best_23 = min(ok_23, key=lambda r: float(r["cost_per_kg_ware_usd"] or 9e9), default=None)
        best_el_23 = min(
            (r for r in ok_23 if r.get("synth_kind") == "box-electric"),
            key=lambda r: float(r["specific_energy_MJ_kg_ware"] or 9e9),
            default=None,
        )
        if w23 and best_23 is not None:
            el_note = ""
            if best_el_23 is not None:
                el_note = (
                    f" Electric synthesis peaks in efficiency at `{best_el_23['ware_volume_l']} L`"
                    f" (`{best_el_23['specific_energy_MJ_kg_ware']:.2f} MJ/kg`,"
                    f" `{best_el_23['surface_load_W_in2']:.1f} W/in2`), while larger"
                    " `240 V 12-coil` chambers hit the `wire < groove_run` geometric guardrail."
                )
            doc.append(
                "19. **Design 3 Synthesizer Calibration & Scaling (`Wave 23`):** Across"
                f" `{len(w23)}` briefs, `{synth_ok}/{len(w23)}` synthesized zero-overlap"
                f" OpenCascade solids and `{len(ok_23)}/{len(w23)}` passed every thermal/draft"
                f" solver (lowest cost: `{best_23['brief_id']}` at"
                f" `${best_23['cost_per_kg_ware_usd']:.3f}/kg` ware,"
                f" `{best_23['ware_efficiency_pct']:.1f}%` efficiency).{el_note}"
            )
    w24a_path = OUT_DIR / "wave24_ventilation_and_makeup_air.json"
    w24b_path = OUT_DIR / "wave24_burner_hardware_turndown.json"
    if w24a_path.exists() and w24b_path.exists():
        w24a = [r for r in json.loads(w24a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w24b = json.loads(w24b_path.read_text("utf-8"))
        o50_v = next((r for r in w24a if r["model_id"] == "olsen-50-patent"), None)
        max_v = max(w24a, key=lambda r: float(r["hood_exhaust_cfm_150C"] or 0.0), default=None)
        ran_b5 = next((r for r in w24b if r["model"] == "Ransome B5"), None)
        gaco_100 = next((r for r in w24b if r["model"] == "GACO MR100"), None)
        if o50_v and max_v:
            turn_note = ""
            if ran_b5 and gaco_100:
                turn_note = (
                    f" On single orifices, `Ransome` venturis deliver"
                    f" `{ran_b5['turndown_ratio']:.1f}x` propane turndown (`0.4-20 psi`) vs"
                    f" `{gaco_100['turndown_ratio']:.1f}x` on `GACO` (`2-20 psi`)."
                )
            doc.append(
                "20. **Studio Makeup-Air, Canopy Hoods & Burner Turndown (`Wave 24`):** At Cone 10,"
                f" `olsen-50-patent` draws `{o50_v['makeup_air_scfm']:.0f} SCFM` combustion air"
                f" (needing `{o50_v['hood_exhaust_cfm_150C']:,.0f} ACFM` canopy hood flow to"
                f" temper plume to `150 C`, `{o50_v['exhaust_plume_kW']:.0f} kW` sensible plume),"
                f" rising to `{max_v['hood_exhaust_cfm_150C']:,.0f} ACFM` on"
                f" `{max_v['model_id']}`.{turn_note}"
            )
    w25a_path = OUT_DIR / "wave25_five_fuel_reduction.json"
    w25b_path = OUT_DIR / "wave25_body_reduction_firing.json"
    if w25a_path.exists() and w25b_path.exists():
        w25a = json.loads(w25a_path.read_text("utf-8"))
        w25b = [r for r in json.loads(w25b_path.read_text("utf-8")) if r.get("status") == "ok"]
        ng90 = next(
            (
                r
                for r in w25a
                if r["fuel_id"] == "natural-gas" and abs(float(r["lambda"]) - 0.9) < 1e-4
            ),
            None,
        )
        wd90 = next(
            (
                r
                for r in w25a
                if r["fuel_id"] == "wood-12pct" and abs(float(r["lambda"]) - 0.9) < 1e-4
            ),
            None,
        )
        r90 = [r for r in w25b if abs(float(r["lam_red"]) - 0.90) < 1e-4 and r.get("reached")]
        if ng90 and wd90 and r90:
            worst_r90 = max(r90, key=lambda r: float(r["energy_vs_ox_pct"] or 0.0))
            best_r90 = min(r90, key=lambda r: float(r["energy_vs_ox_pct"] or 0.0))
            doc.append(
                "21. **Five-Fuel Reduction Chemistry & Body-Reduction Firing Tax (`Wave 25`):** At"
                f" `lambda=0.90` (`1285 C`), natural gas yields `{ng90['reducing_gas_pct']:.1f}%`"
                f" `CO+H2` (`{ng90['avail_vs_stoich_pct']:.1f}%` available heat vs stoich), whereas"
                f" wood yields `{wd90['reducing_gas_pct']:.1f}%` `CO+H2`. Holding medium reduction"
                f" (`lambda=0.90`) above `900 C` adds `+{best_r90['energy_vs_ox_pct']:.1f}%`"
                f" (`{best_r90['model_id']}`) to `+{worst_r90['energy_vs_ox_pct']:.1f}%`"
                f" (`{worst_r90['model_id']}`) extra fuel vs pure oxidation."
            )
    w26_path = OUT_DIR / "wave26_scaling_laws.json"
    if w26_path.exists():
        w26 = json.loads(w26_path.read_text("utf-8"))
        law_e = next((r for r in w26 if r["law_id"] == "energy_vs_mass_ratio"), None)
        law_l = next((r for r in w26 if r["law_id"] == "loss_vs_a_over_v_ifb"), None)
        if law_e and law_l:
            doc.append(
                "22. **Catalog-Wide Non-Dimensional Scaling Laws (`Wave 26`):** Across all 27"
                " models, specific Cone-10 energy scales as"
                f" `(M_kiln/M_ware)^{law_e['exponent']:.2f}`"
                f" (`R2={law_e['r2']:.2f}`), while IFB/electric shell loss scales as"
                f" `(A/V)^{law_l['exponent']:.2f}` (`R2={law_l['r2']:.2f}`); full persona"
                " recommendations live in `MASTER_SCORECARD.md`."
            )
    w27a_path = OUT_DIR / "wave27_chimney_thermal_audit.json"
    w27b_path = OUT_DIR / "wave27_chimney_condensation.json"
    if w27a_path.exists() and w27b_path.exists():
        w27a = [r for r in json.loads(w27a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w27b = [r for r in json.loads(w27b_path.read_text("utf-8")) if r.get("status") == "ok"]
        if w27a and w27b:
            hottest = max(w27a, key=lambda r: float(r["bottom_exterior_skin_C"]))
            coolest_gas = min(
                (r for r in w27a if r["fuel_type"] != "wood"),
                key=lambda r: float(r["bottom_exterior_skin_C"]),
                default=hottest,
            )
            ws150 = [r for r in w27b if abs(float(r["chamber_C"]) - 150.0) < 1.0]
            cond_150 = sum(1 for r in ws150 if r.get("condensing_risk"))
            doc.append(
                "23. **Chimney Exterior Burn Hazard & Water-Smoking Dew Point (`Wave 27`):**"
                f" Peak Cone-10 chimney exterior brick reaches"
                f" `{hottest['bottom_exterior_skin_C']:.1f} C`"
                f" (`{hottest['model_id']}`, `{hottest['stack_material']}`,"
                f" `{hottest['stack_heat_loss_kW']:.1f} kW` stack loss) vs"
                f" `{coolest_gas['bottom_exterior_skin_C']:.1f} C` on"
                f" `{coolest_gas['model_id']}` (`{coolest_gas['stack_material']}`). At 10 min"
                f" into `150 C` water-smoking, `{cond_150}/{len(ws150)}` chimneyed kilns sit"
                " below flue water dew point (`45-61 C`) at the top liner face."
            )
    w28a_path = OUT_DIR / "wave28_alloy_metallurgy.json"
    w28b_path = OUT_DIR / "wave28_element_aging_drift.json"
    if w28a_path.exists() and w28b_path.exists():
        w28a = [r for r in json.loads(w28a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w28b = [r for r in json.loads(w28b_path.read_text("utf-8")) if r.get("status") == "ok"]
        sk10 = next(
            (r for r in w28b if r["model_id"] == "skutt-km-1227-3" and int(r["drift_pct"]) == 10),
            None,
        )
        ecar10 = next(
            (r for r in w28b if r["model_id"] == "electric-car-45" and int(r["drift_pct"]) == 10),
            None,
        )
        sk_a1 = next(
            (
                r
                for r in w28a
                if r["model_id"] == "skutt-km-1227-3" and r["alloy_id"] == "kanthal-a1"
            ),
            None,
        )
        if sk10 and sk_a1:
            ec_note = ""
            if ecar10:
                ec_note = (
                    f" (`{ecar10['extra_kwh_pct']:+.1f}%` kWh on `electric-car-45`,"
                    f" `final={ecar10['final_rate_K_per_h']:.0f} K/h`)."
                )
            doc.append(
                "24. **Element Alloy Headroom & +10% Resistance Aging (`Wave 28`):** Only"
                " `kanthal-a1` (`1400 C`) and `kanthal-apm` (`1425 C`) maintain real air"
                " margin at Cone 10 (`1285 C`), drawing a"
                f" `+{sk_a1['inrush_surge_pct']:.1f}%` cold inrush current surge. A `+10%`"
                f" resistance-drift coil replacement point adds `+{sk10['extra_kwh_pct']:.1f}%`"
                f" kWh on `skutt-km-1227-3` (`final={sk10['final_rate_K_per_h']:.0f} K/h`)"
                f"{ec_note}"
            )
    w29a_path = OUT_DIR / "wave29_aperture_vent_losses.json"
    w29b_path = OUT_DIR / "wave29_greenware_moisture_bisque.json"
    if w29a_path.exists() and w29b_path.exists():
        w29a = [r for r in json.loads(w29a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w29b = [r for r in json.loads(w29b_path.read_text("utf-8")) if r.get("status") == "ok"]
        sk_v2 = next(
            (
                r
                for r in w29a
                if r["model_id"] == "skutt-km-1227-3" and r["scenario"] == "vent-2cfm"
            ),
            None,
        )
        sk_stalls = [
            r for r in w29a if r["model_id"] == "skutt-km-1227-3" and not r.get("reached", True)
        ]
        sk_m10 = next(
            (
                r
                for r in w29b
                if r["model_id"] == "skutt-km-1227-3" and r["scenario"] == "damp-10pct"
            ),
            None,
        )
        sk_c2 = next(
            (
                r
                for r in w29b
                if r["model_id"] == "skutt-km-1227-3" and r["scenario"] == "damp-10pct+candle-2h"
            ),
            None,
        )
        if sk_v2 and sk_m10:
            stall_note = (
                f", while `5 CFM` stalls it below Cone 10 at"
                f" `{sk_stalls[0]['peak_chamber_C']:.0f} C`"
                if sk_stalls
                else ""
            )
            c2_note = (
                f" (`+{sk_c2['extra_energy_pct']:.1f}%` with a `2 h` 90 C candle)" if sk_c2 else ""
            )
            doc.append(
                "25. **Kiln Aperture Radiation, Downdraft Vent Infiltration & Damp Greenware"
                f" (`Wave 29`):** Continuous `2 CFM` room-air vent draw into `skutt-km-1227-3`"
                f" adds `{sk_v2['extra_energy_pct']:+.1f}%` energy"
                f" (`{sk_v2['vent_loss_MJ']:.1f} MJ`, dropping final ramp to"
                f" `{sk_v2['final_rate_K_per_h']:.1f} K/h` below the `60 K/h` Orton floor)"
                f"{stall_note}. In Cone-04 bisque (`100 C/h`), `10%` wet clay moisture raises"
                f" `skutt-km-1227-3` energy by `{sk_m10['extra_energy_pct']:+.1f}%`{c2_note}."
            )
    w30a_path = OUT_DIR / "wave30_wood_stoking_anatomy.json"
    w30b_path = OUT_DIR / "wave30_wood_reduction_timing.json"
    if w30a_path.exists() and w30b_path.exists():
        w30a = [r for r in json.loads(w30a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w30b = [r for r in json.loads(w30b_path.read_text("utf-8")) if r.get("status") == "ok"]
        bid_p = next((r for r in w30a if r["run_id"] == "bidai-paced"), None)
        kaw_p = next((r for r in w30a if r["run_id"] == "kawaii-paced"), None)
        biz_d = next((r for r in w30a if r["run_id"] == "fujiwara-bizen-dry5-flat"), None)
        r800 = [
            r
            for r in w30b
            if r.get("substudy") == "30B-reduce-onset"
            and r.get("variant") == "reduce@800C"
            and r.get("reached")
        ]
        p40 = [
            r
            for r in w30b
            if r.get("substudy") == "30B-climb-pace"
            and r.get("variant") == "40C/h"
            and r.get("reached")
        ]
        if bid_p and kaw_p and biz_d:
            extra_r = (
                f" Early `800 C` reduction onset adds up to"
                f" `+{max(float(r['wood_vs_900C_pct']) for r in r800):.1f}%` wood vs `900 C`"
                if r800
                else ""
            )
            extra_p = (
                f", while throttling climbing/wood kilns to `40 C/h` adds"
                f" `+{min(float(r['wood_vs_flatout_pct']) for r in p40):.1f}%` to"
                f" `+{max(float(r['wood_vs_flatout_pct']) for r in p40):.1f}%` extra wood."
                if p40
                else "."
            )
            doc.append(
                "26. **Climbing Kiln (`bidai`/`kawaii`) & Bizen Anagama Stoking Anatomy"
                " (`Wave 30`):** Under real `80 C/h` damper control"
                f" (`{bid_p['damper_400C_open_pct']:.1f}%`"
                f" open at `400 C`), `bidai` reaches Cone 10 in `{bid_p['time_to_target_h']:.2f} h`"
                f" on `{bid_p['wood_burned_kg']:.0f} kg` dry wood (`kawaii`:"
                f" `{kaw_p['wood_burned_kg']:.0f} kg`), whereas `fujiwara-bizen` (`5%` MC) needs"
                f" `{biz_d['time_to_target_h']:.2f} h` and `{biz_d['wood_burned_kg']:.0f} kg`."
                f"{extra_r}{extra_p}"
            )
    w31a_path = OUT_DIR / "wave31_catalog_arch_statics.json"
    w31b_path = OUT_DIR / "wave31_arch_rise_sweep.json"
    if w31a_path.exists() and w31b_path.exists():
        w31a = [r for r in json.loads(w31a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w31b = [r for r in json.loads(w31b_path.read_text("utf-8")) if r.get("status") == "ok"]
        if w31a:
            max_h = max(w31a, key=lambda r: float(r["h_min_cold_N_m"]))
            unbraced_fail = sum(
                1 for r in w31a if not r.get("is_catenary") and not r.get("stands_unbraced")
            )
            framed_cnt = sum(1 for r in w31a if not r.get("is_catenary"))
            r12 = next(
                (r for r in w31b if r["ring_id"] == "4.5in-ifb-k26" and r["ratio_label"] == "1/12"),
                None,
            )
            r16 = next(
                (r for r in w31b if r["ring_id"] == "4.5in-ifb-k26" and r["ratio_label"] == "1/6"),
                None,
            )
            r_dn = next(
                (r for r in w31b if r["ring_id"] == "4.5in-dense-fb" and r["ratio_label"] == "1/6"),
                None,
            )
            sweep_note = ""
            if r12 and r16 and r_dn:
                mult = float(r12["h_min_cold_N_m"]) / max(float(r16["h_min_cold_N_m"]), 1e-6)
                dn_mult = float(r_dn["h_min_cold_N_m"]) / max(float(r16["h_min_cold_N_m"]), 1e-6)
                sweep_note = (
                    f" On a standard `48 in` arch, flattening from Olsen's `1/6` rise"
                    f" (`{r16['h_min_cold_N_m']:.0f} N/m` in IFB K-26) to `1/12` multiplies thrust"
                    f" `{mult:.2f}x` (`{r12['h_min_cold_N_m']:.0f} N/m`), while dense firebrick"
                    f" carries `{dn_mult:.2f}x` the thrust of IFB K-26."
                )
            doc.append(
                "27. **Rigid-Block Arch Thrust, Buckstay Ties & Unbraced Collapse (`Wave 31`):**"
                f" Across `{len(w31a)}` arched catalog kilns, `{unbraced_fail}/{framed_cnt}`"
                f" sprung-arch walls collapse if built unbraced (`Heyman` limit analysis), peaking"
                f" at `{max_h['h_min_cold_N_m']:,.0f} N/m` cold thrust on `{max_h['model_id']}`"
                f" (design tie `{max_h['tie_rod']}` + `{max_h['buckstay_section']}`).{sweep_note}"
            )
    w32a_path = OUT_DIR / "wave32_cantera_alt_fuels.json"
    w32b_path = OUT_DIR / "wave32_kiln_fuel_retrofits.json"
    if w32a_path.exists() and w32b_path.exists():
        w32a = [r for r in json.loads(w32a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w32b = [r for r in json.loads(w32b_path.read_text("utf-8")) if r.get("status") == "ok"]
        ng_f = next((r for r in w32a if r["fuel_id"] == "ng-ch4"), None)
        h20_f = next((r for r in w32a if r["fuel_id"] == "h2-20pct"), None)
        h100_f = next((r for r in w32a if r["fuel_id"] == "green-h2-100pct"), None)
        o50_bio = next(
            (
                r
                for r in w32b
                if r["model_id"] == "olsen-50-patent" and r["fuel_id"] == "biogas-60-40"
            ),
            None,
        )
        o50_dsl = next(
            (r for r in w32b if r["model_id"] == "olsen-50-patent" and r["fuel_id"] == "diesel-2"),
            None,
        )
        if ng_f and h20_f and h100_f:
            co2_cut_20 = 100.0 * (
                1.0 - float(h20_f["co2_g_per_MJ_avail"]) / float(ng_f["co2_g_per_MJ_avail"])
            )
            ret_note = ""
            if o50_bio and o50_dsl:
                ret_note = (
                    f" On `olsen-50-patent`, `60/40 biogas` adds"
                    f" `{o50_bio['energy_vs_ng_pct']:+.1f}%` gross fuel via CO2 ballast, while"
                    f" `#2 diesel` saves `{o50_dsl['energy_vs_ng_pct']:+.1f}%` gross MJ."
                )
            doc.append(
                "28. **Hydrogen Blending, Biogas & Diesel Firing Transitions (`Wave 32`):** Due"
                " to H2's low volumetric energy density, blending `20% vol H2` into natural gas"
                f" cuts Cone-10 CO2 by only `{co2_cut_20:.1f}%` (while raising flue dew point from"
                f" `{ng_f['dew_point_C']:.1f}` to `{h20_f['dew_point_C']:.1f} C`); `100% H2`"
                f" eliminates CO2 (`0.0 g/MJ`) at `{h100_f['dew_point_C']:.1f} C` dew"
                f" point.{ret_note}"
            )
    w33a_path = OUT_DIR / "wave33_concrete_slab_spalling.json"
    w33b_path = OUT_DIR / "wave33_studio_hvac_loads.json"
    if w33a_path.exists() and w33b_path.exists():
        w33a = [r for r in json.loads(w33a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w33b = [r for r in json.loads(w33b_path.read_text("utf-8")) if r.get("status") == "ok"]
        s10_d45 = next(
            (
                r
                for r in w33a
                if r["floor_id"] == "4.5in-dense-direct" and r["profile_id"] == "studio-10h"
            ),
            None,
        )
        s10_prom = next(
            (
                r
                for r in w33a
                if r["floor_id"] == "4.5in-dense+2in-promasil" and r["profile_id"] == "studio-10h"
            ),
            None,
        )
        s48_gap = next(
            (
                r
                for r in w33a
                if r["floor_id"] == "4.5in-dense+4in-airgap" and r["profile_id"] == "wood-48h"
            ),
            None,
        )
        sk_hv = next((r for r in w33b if r["model_id"] == "skutt-km-1227-3"), None)
        o50_hv = next((r for r in w33b if r["model_id"] == "olsen-50-patent"), None)
        if s10_d45 and s10_prom and s48_gap and sk_hv and o50_hv:
            doc.append(
                "29. **Concrete Slab Spalling (EN 1992-1-2) & Studio Kiln-Room HVAC (`Wave 33`):**"
                f" Direct `4.5 in` dense brick on concrete hits"
                f" `{s10_d45['slab_peak_post_shutoff_C']:.1f} C`"
                f" (`+{s10_d45['soak_rise_C']:.1f} C` post-shutoff soak-through, EN 1992-1-2 >200 C"
                f" explosive spall risk), while `2 in Promasil-1100` lowers peak to"
                f" `{s10_prom['slab_peak_post_shutoff_C']:.1f} C` (rising"
                f" `+{s10_prom['soak_rise_C']:.1f} C` post-shutoff—proving direct-pad kilns need"
                " raised air-stand legs or metal shields; even unshielded `4 in` air-gap hits"
                f" `{s48_gap['slab_peak_post_shutoff_C']:.1f} C`)."
                f" In a `4,000 cu ft` studio (`<= 10 C` rise), `skutt-km-1227-3` needs"
                f" `{sk_hv['min_cfm_10C']:.0f} CFM` (`{sk_hv['min_ach_10C']:.1f} ACH`) vs"
                f" `{o50_hv['min_cfm_10C']:,.0f} CFM` (`{o50_hv['total_room_load_kW']:.1f} kW`)"
                " for `olsen-50-patent`."
            )
    w34a_path = OUT_DIR / "wave34_air_preheat_recuperation.json"
    w34b_path = OUT_DIR / "wave34_oxy_fuel_enrichment.json"
    if w34a_path.exists() and w34b_path.exists():
        w34a = [r for r in json.loads(w34a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w34b = [r for r in json.loads(w34b_path.read_text("utf-8")) if r.get("status") == "ok"]
        o50_600 = next(
            (
                r
                for r in w34a
                if r.get("study") == "34A-kiln-recuperation"
                and r["model_id"] == "olsen-50-patent"
                and int(r["preheat_C"]) == 600
            ),
            None,
        )
        ks_600 = next(
            (
                r
                for r in w34a
                if r.get("study") == "34A-kiln-recuperation"
                and r["model_id"] == "kahler-salt"
                and int(r["preheat_C"]) == 600
            ),
            None,
        )
        ng_oxy = next(
            (
                r
                for r in w34b
                if r.get("study") == "34B-oxy-cantera"
                and r["fuel_id"] == "ng-ch4"
                and int(r["o2_pct"]) == 100
            ),
            None,
        )
        ks_o40 = next(
            (
                r
                for r in w34b
                if r.get("study") == "34B-oxy-kiln"
                and r["model_id"] == "kahler-salt"
                and int(r["o2_pct"]) == 40
            ),
            None,
        )
        if o50_600 and ks_600 and ng_oxy and ks_o40:
            doc.append(
                "30. **Flue Air Recuperation & Oxy-Fuel Enrichment (`Wave 34`):** Preheating"
                f" combustion air dynamically to `600 C` saves `{o50_600['fuel_saved_pct']:.1f}%`"
                f" fuel on `olsen-50-patent` and `{ks_600['fuel_saved_pct']:.1f}%` on"
                f" `kahler-salt` (`{ks_600['payback_firings']:.0f}` firings metallic payback)."
                f" Enriching air from `21%` to `40% O2` cuts `kahler-salt` fuel burn by"
                f" `{ks_o40['fuel_saved_pct']:.1f}%` while raising `CH4` flame temp toward"
                f" `{ng_oxy['adiabatic_flame_C']:.0f} C` at `100% O2`"
                f" (`{ng_oxy['avail_pct_hhv_1285C']:.1f}%`"
                " available heat)."
            )
    w35a_path = OUT_DIR / "wave35_shelf_conversion.json"
    w35b_path = OUT_DIR / "wave35_ware_core_lag.json"
    if w35a_path.exists() and w35b_path.exists():
        w35a = [r for r in json.loads(w35a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w35b = [r for r in json.loads(w35b_path.read_text("utf-8")) if r.get("status") == "ok"]
        sk_same = next(
            (
                r
                for r in w35a
                if r["model_id"] == "skutt-km-1227-3" and r["variant"] == "thin-sic-same-ware"
            ),
            None,
        )
        sk_plus = next(
            (
                r
                for r in w35a
                if r["model_id"] == "skutt-km-1227-3" and r["variant"] == "thin-sic+20pct-ware"
            ),
            None,
        )
        o50_plus = next(
            (
                r
                for r in w35a
                if r["model_id"] == "olsen-50-patent" and r["variant"] == "thin-sic+20pct-ware"
            ),
            None,
        )
        lag_25_150 = next(
            (r for r in w35b if int(r["wall_mm"]) == 25 and int(r["rate_C_h"]) == 150),
            None,
        )
        lag_50_150 = next(
            (r for r in w35b if int(r["wall_mm"]) == 50 and int(r["rate_C_h"]) == 150),
            None,
        )
        if sk_same and sk_plus and o50_plus and lag_25_150 and lag_50_150:
            doc.append(
                "31. **Thin-SiC (`Advancer`) Shelf Conversion & Ceramic Ware Core Lag"
                " (`Wave 35`):**"
                " Replacing thick cordierite/SiC shelves (`-60%` shelf mass) cuts"
                f" `skutt-km-1227-3` energy by `{-float(sk_same['energy_vs_stock_pct']):.1f}%`"
                " at equal ware, and adding `+20%` ware in the reclaimed height drops specific"
                f" energy `{-float(sk_plus['mj_per_kg_vs_stock_pct']):.1f}%`"
                f" (`{sk_plus['payback_output_firings']:.0f}` firings output payback;"
                f" `olsen-50-patent`: `{-float(o50_plus['mj_per_kg_vs_stock_pct']):.1f}%`,"
                f" `{o50_plus['payback_output_firings']:.0f}` firings). During `150 C/h` firing,"
                f" surface-to-core lag at `573 C` quartz inversion jumps from"
                f" `{lag_25_150['surf_to_core_573_C']:.1f} C` (`25 mm` wall) to"
                f" `{lag_50_150['surf_to_core_573_C']:.1f} C` (`50 mm` sculpture,"
                f" `{lag_50_150['soak_min_to_5C']:.1f} min` Cone-10 soak for core catch-up)."
            )
    w36a_path = OUT_DIR / "wave36_electric_zone_imbalance.json"
    w36b_path = OUT_DIR / "wave36_tou_demand_tariffs.json"
    w36c_path = OUT_DIR / "wave36_tou_start_hour_curve.json"
    if w36a_path.exists() and w36b_path.exists() and w36c_path.exists():
        w36a = [r for r in json.loads(w36a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w36b = [r for r in json.loads(w36b_path.read_text("utf-8")) if r.get("status") == "ok"]
        w36c = [r for r in json.loads(w36c_path.read_text("utf-8")) if r.get("status") == "ok"]
        sk_pk = max(
            (r for r in w36a if r["model_id"] == "skutt-km-1227-3"),
            key=lambda r: float(r["temp_C"]),
            default=None,
        )
        fl_pk = max(
            (r for r in w36a if r["model_id"] == "example-electric-front-loader"),
            key=lambda r: float(r["temp_C"]),
            default=None,
        )
        ecar_150 = [
            r for r in w36c if r["model_id"] == "electric-car-45" and r["schedule"] == "150->60C/h"
        ]
        ecar_dem = next(
            (
                r
                for r in w36b
                if r["model_id"] == "electric-car-45"
                and r["schedule"] == "150->60C/h"
                and r["tariff"] == "comm-demand-8pmo"
            ),
            None,
        )
        if sk_pk and fl_pk and ecar_150 and ecar_dem:
            best_tou = min(ecar_150, key=lambda r: float(r["cost_usd"]))
            worst_tou = max(ecar_150, key=lambda r: float(r["cost_usd"]))
            tou_pct = 100.0 * (1.0 - float(best_tou["cost_usd"]) / float(worst_tou["cost_usd"]))
            doc.append(
                "32. **Electric 3-Zone Power Asymmetry & TOU / Demand Tariffs (`Wave 36`):** At"
                f" rated temp, end losses make the top zone draw `{sk_pk['top_to_mid_ratio']:.2f}x`"
                f" mid-zone power on `skutt-km-1227-3` (`bot={sk_pk['bot_to_mid_ratio']:.2f}x`)"
                f" and `{fl_pk['top_to_mid_ratio']:.2f}x` on `example-electric-front-loader`."
                f" Shifting a `150->60C/h` start on `electric-car-45` from"
                f" `{worst_tou['start_hour']:02d}:00` to `{best_tou['start_hour']:02d}:00`"
                f" cuts TOU cost by `{tou_pct:.1f}%`"
                f" (`${worst_tou['cost_usd']:.2f} -> ${best_tou['cost_usd']:.2f}`), while at `8`"
                " fires/mo a `$18/kW` commercial demand charge adds"
                f" `+${ecar_dem['demand_component_usd']:.2f}/fire`"
                f" (`{ecar_dem['demand_share_pct']:.1f}%` of utility bill)."
            )
    w37a_path = OUT_DIR / "wave37_warm_reload_recovery.json"
    w37b_path = OUT_DIR / "wave37_multiday_cadence.json"
    if w37a_path.exists() and w37b_path.exists():
        w37a = [r for r in json.loads(w37a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w37b = [r for r in json.loads(w37b_path.read_text("utf-8")) if r.get("status") == "ok"]
        ks_150 = next(
            (r for r in w37a if r["model_id"] == "kahler-salt" and r["scenario"] == "warm-150C"),
            None,
        )
        o50c_300 = next(
            (
                r
                for r in w37a
                if r["model_id"] == "olsen-50-car" and r["scenario"] == "shuttle-300C"
            ),
            None,
        )
        sk_12h = next(
            (r for r in w37b if r["model_id"] == "skutt-km-1227-3" and int(r["cool_gap_h"]) == 12),
            None,
        )
        ks_24h = next(
            (r for r in w37b if r["model_id"] == "kahler-salt" and int(r["cool_gap_h"]) == 24),
            None,
        )
        if ks_150 and o50c_300 and sk_12h and ks_24h:
            doc.append(
                "33. **Warm-Reload Energy Recovery & Twin-Car Shuttle Cycling (`Wave 37`):**"
                f" Reloading `kahler-salt` at `150 C` saves `{ks_150['energy_saved_pct']:.1f}%`"
                f" Cone-10 fuel (`{ks_150['time_saved_min']:.0f} min` faster climb), while a"
                f" twin-car `olsen-50-car` shuttle swap at `300 C` cuts fuel"
                f" `{o50c_300['energy_saved_pct']:.1f}%`"
                f" (`{o50c_300['cycles_per_week']:.1f}` fires/wk). On a `24 h` cadence,"
                f" Cycle-3 steady savings reach `{ks_24h['steady_saved_pct']:.1f}%` on dense-brick"
                f" `kahler-salt` (`${ks_24h['annual_saved_usd_100f']:.0f}/100 fires`) vs only"
                f" `{sk_12h['steady_saved_pct']:.1f}%` at `12 h` on thin IFB `skutt-km-1227-3`."
            )
    w38a_path = OUT_DIR / "wave38_ten_year_tco.json"
    w38b_path = OUT_DIR / "wave38_carbon_crossover.json"
    if w38a_path.exists() and w38b_path.exists():
        w38a = [r for r in json.loads(w38a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w38b = [r for r in json.loads(w38b_path.read_text("utf-8")) if r.get("status") == "ok"]
        f75 = [r for r in w38a if int(r["firings_per_yr"]) == 75]
        low_75 = min(f75, key=lambda r: float(r["tco_usd_per_kg"]), default=None)
        sk_75 = next((r for r in f75 if r["model_id"] == "skutt-km-1227-3"), None)
        ecar_75 = next((r for r in f75 if r["model_id"] == "electric-car-45"), None)
        o50p_0 = next(
            (
                r
                for r in w38b
                if r["profile_id"] == "olsen-50-patent-ng" and int(r["carbon_usd_per_t"]) == 0
            ),
            None,
        )
        ecar_c400 = next(
            (
                r
                for r in w38b
                if r["profile_id"] == "electric-car-45-clean" and int(r["carbon_usd_per_t"]) == 400
            ),
            None,
        )
        o50p_400 = next(
            (
                r
                for r in w38b
                if r["profile_id"] == "olsen-50-patent-ng" and int(r["carbon_usd_per_t"]) == 400
            ),
            None,
        )
        if low_75 and sk_75 and ecar_75 and o50p_0 and ecar_c400 and o50p_400:
            ec4 = float(ecar_c400["tco_with_carbon_usd_per_kg"])
            o4 = float(o50p_400["tco_with_carbon_usd_per_kg"])
            cmp_word = "undercuts" if ec4 < o4 else "trails"
            doc.append(
                "34. **10-Year NPV Studio TCO & Carbon-Price Crossover (`Wave 38`):** At `75`"
                f" fires/yr (`6%` NPV), lowest lifecycle cost is `{low_75['model_id']}` at"
                f" `${low_75['tco_usd_per_kg']:.3f}/kg` ware"
                f" (`energy={low_75['energy_share_pct']:.0f}%`), vs"
                f" `${ecar_75['tco_usd_per_kg']:.3f}/kg` (`electric-car-45`) and"
                f" `${sk_75['tco_usd_per_kg']:.3f}/kg` (`skutt-km-1227-3`,"
                f" `maint={sk_75['maint_share_pct']:.0f}%`). By `$400/t CO2`, clean-grid"
                f" `electric-car-45` (`${ec4:.3f}/kg`) {cmp_word}"
                f" `olsen-50-patent` NG (`${o4:.3f}/kg` vs"
                f" `${o50p_0['tco_with_carbon_usd_per_kg']:.3f}/kg` at `$0/t`)."
            )
    w39a_path = OUT_DIR / "wave39_door_opening_flash.json"
    w39b_path = OUT_DIR / "wave39_controlled_and_forced_cooling.json"
    if w39a_path.exists() and w39b_path.exists():
        w39a = [r for r in json.loads(w39a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w39b = [r for r in json.loads(w39b_path.read_text("utf-8")) if r.get("status") == "ok"]
        ks_d50 = next(
            (
                r
                for r in w39a
                if r["model_id"] == "kahler-salt" and r["scenario"] == "door-open-50pct-60s"
            ),
            None,
        )
        o50_raku = next(
            (
                r
                for r in w39a
                if r["model_id"] == "olsen-50-patent" and r["scenario"] == "raku-pull-100pct-60s"
            ),
            None,
        )
        ecar_pas = next(
            (
                r
                for r in w39b
                if r["model_id"] == "electric-car-45" and r["schedule"] == "passive-sealed"
            ),
            None,
        )
        ecar_cr = next(
            (
                r
                for r in w39b
                if r["model_id"] == "electric-car-45" and r["schedule"] == "safe-crash-4.0acpm"
            ),
            None,
        )
        ecar_mat = next(
            (
                r
                for r in w39b
                if r["model_id"] == "electric-car-45" and r["schedule"] == "matte-slow-60C-h"
            ),
            None,
        )
        if ks_d50 and o50_raku and ecar_pas and ecar_cr and ecar_mat:
            doc.append(
                "35. **Door-Opening Thermal Flash & Quartz-Guarded Crash-Cooling (`Wave 39`):**"
                f" Cracking `kahler-salt` `50%` open for `60 s` at `1285 C` radiates"
                f" `{ks_d50['flux_1m_kW_m2']:.1f} kW/m2` at `1 m` and drops chamber"
                f" `-{ks_d50['chamber_drop_C']:.0f} C` (`{ks_d50['recovery_min']:.1f} min`"
                " re-heat),"
                f" while a `100%` `980 C` raku pull on `olsen-50-patent` delivers"
                f" `{o50_raku['flux_1m_kW_m2']:.1f} kW/m2` at `1 m` (ISO flash-burn >12.5)."
                f" On `electric-car-45`, holding a `60 C/h` matte glaze cool adds"
                f" `+${ecar_mat['cool_cost_usd']:.2f}`, whereas quartz-guarded (`450-700 C` sealed)"
                f" `4.0 ACPM` crash-cooling cuts cool-to-90 C from"
                f" `{ecar_pas['cool_to_90C_h']:.1f}`"
                f" to `{ecar_cr['cool_to_90C_h']:.1f} h` at `573 C` rate"
                f" `{ecar_cr['cool_rate_at_573C_C_h']:.1f} C/h`."
            )
    w40a_path = OUT_DIR / "wave40_gas_pipe_and_burner_audit.json"
    w40b_path = OUT_DIR / "wave40_burner_blower_catalog.json"
    w40c_path = OUT_DIR / "wave40_wobbe_and_pipe_derating.json"
    if w40a_path.exists() and w40b_path.exists() and w40c_path.exists():
        w40a = [r for r in json.loads(w40a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w40b = json.loads(w40b_path.read_text("utf-8"))
        w40c = json.loads(w40c_path.read_text("utf-8"))
        kan_p = next((r for r in w40a if r["model_id"] == "kaneko-car"), None)
        o50_p = next((r for r in w40a if r["model_id"] == "olsen-50-patent"), None)
        h20 = next((r for r in w40c if r["gas_id"] == "h2-20pct"), None)
        h100 = next((r for r in w40c if r["gas_id"] == "green-h2-100pct"), None)
        mb_min = min(
            (r for r in w40b if r.get("kind") == "power_burner"),
            key=lambda r: float(r["max_lambda_full_fire"] or 9.9),
            default=None,
        )
        if kan_p and o50_p and h20 and h100 and mb_min:
            doc.append(
                "36. **NFPA 54 Gas-Train Sizing, Power Blowers & Hydrogen Wobbe Limits"
                " (`Wave 40`):**"
                f" At `<=0.5 in w.c.` over `100 ft`, low-pressure NG `olsen-50-patent` needs"
                f" `{o50_p['pipe_lp_100ft']}` Sch40 steel and `kaneko-car` (`{kan_p['scfh']:,.0f}`"
                f" SCFH) requires `{kan_p['pipe_lp_100ft']}`; Ward power burners top out at"
                f" `lambda={mb_min['max_lambda_full_fire']:.2f}` (`{mb_min['model']}`)."
                f" Blending `20% H2` shifts Wobbe index by `{h20['wobbe_shift_pct']:+.1f}%`"
                f" (`1 in` pipe `{h20['pipe_cap_vs_ng_pct']:.0f}%` kBTU/h), but `100% H2` lifts"
                f" laminar flame speed `{h100['flame_speed_ratio_vs_ng']:.1f}x` (`2.35 m/s`),"
                " triggering flashback in standard venturi nozzles."
            )
    w41a_path = OUT_DIR / "wave41_catalog_cone_heatwork.json"
    w41b_path = OUT_DIR / "wave41_cone_rate_and_soak_matrix.json"
    if w41a_path.exists() and w41b_path.exists():
        w41a = [r for r in json.loads(w41a_path.read_text("utf-8")) if r.get("status") == "ok"]
        w41b = json.loads(w41b_path.read_text("utf-8"))
        reached_41 = [
            r for r in w41a if r.get("reached") and r.get("cone_shift_vs_60ch") is not None
        ]
        if reached_41:
            most_under = min(reached_41, key=lambda r: float(r["cone_shift_vs_60ch"]))
            most_over = max(reached_41, key=lambda r: float(r["cone_shift_vs_60ch"]))
            soak_1260 = next(
                (
                    r
                    for r in w41b
                    if r.get("study") == "41B-soak-equivalence"
                    and int(r["hold_C"]) == 1260
                    and float(r["achieved_ssb_cone"]) >= 10.0
                ),
                None,
            )
            eq_note = (
                f" Soaking `{soak_1260['soak_min']:.0f} min` at `1260 C` reaches Cone"
                f" `{soak_1260['achieved_ssb_cone']:.2f}`, matching `1305 C` zero-soak."
                if soak_1260
                else ""
            )
            doc.append(
                "37. **Orton Witness-Cone Heat-Work & Drop-Soak Equivalence (`Wave 41`):** At"
                f" thermocouple cutoff, fast `600 C/h`-class `{most_under['model_id']}` under-fires"
                f" `60 C/h` heat-work by `{most_under['cone_shift_vs_60ch']:+.2f}` cones (needing a"
                f" `{most_under['soak_min_to_match_60ch']:.0f} min` equalize soak), whereas long"
                f" `{most_over['model_id']}` over-fires by `{most_over['cone_shift_vs_60ch']:+.2f}`"
                f" cones before peak cutoff.{eq_note}"
            )
    w42a_path = OUT_DIR / "wave42_cantera_psr_burnout.json"
    w42b_path = OUT_DIR / "wave42_wood_kiln_flame_stretch.json"
    if w42a_path.exists() and w42b_path.exists():
        w42a = json.loads(w42a_path.read_text("utf-8"))
        w42b = [r for r in json.loads(w42b_path.read_text("utf-8")) if r.get("status") == "ok"]
        red_42 = [r for r in w42b if r["atmosphere"] == "body-reduction-0.85"]
        short_k = min(red_42, key=lambda r: float(r["tau_fb_s"]), default=None)
        long_k = max(red_42, key=lambda r: float(r["tau_fb_s"]), default=None)
        lean_fast = next(
            (
                r
                for r in w42a
                if r.get("study") == "42A-lam-tau-grid"
                and abs(float(r["lambda"]) - 1.15) < 0.02
                and abs(float(r["tau_fb_s"]) - 0.05) < 0.01
            ),
            None,
        )
        if short_k and long_k and lean_fast:
            doc.append(
                "38. **GRI-Mech 3.0 Wood-Volatile PSR Burnout & Flame Stretch (`Wave 42`):** Under"
                f" `lambda=0.85` body reduction, fast-draft `{short_k['model_id']}`"
                f" (`tau_fb={short_k['tau_fb_s']:.2f} s`) finishes only"
                f" `{short_k['f_fb_pct']:.1f}%` burnout in the firebox and stretches"
                f" `{short_k['f_ch_pct']:.1f}%` combustion into the ware chamber"
                f" (`CO={short_k['x_co_exit_pct']:.2f}%`), vs `{long_k['f_fb_pct']:.1f}%` firebox"
                f" burnout on `{long_k['model_id']}` (`tau_fb={long_k['tau_fb_s']:.2f} s`)."
                f" Even at lean `lambda=1.15`, `50 ms` residence leaves"
                f" `{lean_fast['co_ppm_exit']:,.0f} ppm` CO."
            )
    w43_path = OUT_DIR / "wave43_fem25d_catalog_uniformity.json"
    w43_bag_path = OUT_DIR / "wave43_bagwall_and_regime_fem.json"
    if w43_path.exists():
        w43: list[dict[str, Any]] = json.loads(w43_path.read_text("utf-8"))
        w43_bag: list[dict[str, Any]] = (
            json.loads(w43_bag_path.read_text("utf-8")) if w43_bag_path.exists() else []
        )
        ok43 = sorted(
            [r for r in w43 if r.get("status") == "ok"],
            key=lambda r: float(r["delta_cone"]),
        )
        tightest = ok43[0]
        widest = ok43[-1]
        best_bag = (
            min(
                [r for r in w43_bag if abs(float(r["mass_flow_kg_s"]) - 0.08) < 1e-6],
                key=lambda r: float(r["delta_cone"]),
            )
            if w43_bag
            else None
        )
        no_bag = (
            next(
                (
                    r
                    for r in w43_bag
                    if float(r["bag_frac"]) == 0.0 and abs(float(r["mass_flow_kg_s"]) - 0.08) < 1e-6
                ),
                None,
            )
            if w43_bag
            else None
        )
        bag_note = (
            f" On crossdraft `pnw-hybrid-crossdraft` (`0.08 kg/s`), stripping the bag wall gives"
            f" `{no_bag['delta_cone']:.2f}` cones vs `{best_bag['delta_cone']:.2f}` cones at"
            f" `{100.0 * float(best_bag['bag_frac']):.0f}%` chamber-height bag wall."
            if best_bag and no_bag
            else ""
        )
        doc.append(
            "39. **2.5D Oseen-FEM Spatial Cone Uniformity (`Wave 43`):** Across 18 curated"
            f" `examples/design2` kilns on an identical 12.5 h Cone 10 schedule,"
            f" `{tightest['model_id']}` (`{tightest['draft_regime']}`) achieves the tightest"
            f" 9-probe cone spread at `{tightest['delta_cone']:.2f}` cones (`"
            f"{tightest['dT_chamber_C']:.1f} C` max-to-min), whereas"
            f" `{widest['model_id']}` (`{widest['draft_regime']}`) spans"
            f" `{widest['delta_cone']:.2f}` cones (`{widest['dT_chamber_C']:.1f} C`)." + bag_note
        )
    w44_dome_path = OUT_DIR / "wave44_dome_statics.json"
    w44_na_path = OUT_DIR / "wave44_nonassoc_sliding_collapse.json"
    if w44_dome_path.exists() and w44_na_path.exists():
        w44_dome = json.loads(w44_dome_path.read_text("utf-8"))
        w44_na = json.loads(w44_na_path.read_text("utf-8"))
        wall_rows = [r for r in w44_dome if r.get("study") == "44A-dome-on-wall"]
        thin_band = next(
            (
                r
                for r in wall_rows
                if r.get("wall_label") == "4.5in-dense-wall"
                and r.get("band_mode") == "band-springline-60in"
                and r.get("regime") == "cold-unlimited"
            ),
            None,
        )
        dry_b = next(
            (
                r
                for r in w44_na
                if r.get("case") == "dry-buttress-9in" and abs(float(r["mu"]) - 0.60) < 1e-6
            ),
            None,
        )
        band_note = (
            f" An `84 in` dome on a `4.5 in` wall (`60 in` tall) fails unbanded and"
            f" midwall-banded, but stabilizes with a springline band at"
            f" `{thin_band['band_tension_kN_per_rad']:.2f} kN/rad` (`"
            f"{thin_band['hoop_tension_kN']:.2f} kN` steel hoop pull)."
            if thin_band and thin_band.get("feasible")
            else ""
        )
        na_note = (
            f" On a dry-laid `9 in` wall + `9 in` buttress at `mu=0.60`, non-associative"
            f" sliding drops lateral collapse capacity to `{dry_b['milp_least_kN_m']:.2f} kN/m`"
            f" vs `{dry_b['lp_upper_kN_m']:.2f} kN/m` associative LP"
            f" (`{dry_b['nonassoc_drop_pct']:.1f}%` unconservative error if LP is used alone)."
            if dry_b
            else ""
        )
        doc.append(
            "40. **Spherical Dome Thrust, Hoops & Non-Associative Buttress Collapse (`Wave 44`):**"
            + band_note
            + na_note
        )
    w45a_path = OUT_DIR / "wave45_embree_cavity_radiation.json"
    w45b_path = OUT_DIR / "wave45_setting_shadow_and_wsgg.json"
    if w45a_path.exists() and w45b_path.exists():
        w45a: list[dict[str, Any]] = [
            r for r in json.loads(w45a_path.read_text("utf-8")) if r.get("status") == "ok"
        ]
        w45b: list[dict[str, Any]] = json.loads(w45b_path.read_text("utf-8"))
        if w45a and w45b:
            max_l0 = max(w45a, key=lambda r: float(r["L0_m"]))
            min_l0 = min(w45a, key=lambda r: float(r["L0_m"]))
            empty_k0 = next(
                (r for r in w45b if float(r["fill_frac"]) == 0.0 and float(r["k_m_inv"]) == 0.0),
                None,
            )
            dense_k0 = next(
                (r for r in w45b if float(r["fill_frac"]) == 0.60 and float(r["k_m_inv"]) == 0.0),
                None,
            )
            dense_k075 = next(
                (
                    r
                    for r in w45b
                    if float(r["fill_frac"]) == 0.60 and abs(float(r["k_m_inv"]) - 0.75) < 1e-6
                ),
                None,
            )
            shad_note = (
                f" Raising ware packing to `60%` chamber volume shadows roof-to-floor view by"
                f" `{dense_k0['floor_shadow_pct']:.1f}%` (`F={empty_k0['F_roof_to_floor']:.3f}"
                f" -> {dense_k0['F_roof_to_floor']:.3f}`), directing"
                f" `{dense_k0['F_roof_to_setting']:.3f}` of roof emission directly onto ware"
                + (
                    f" (`{dense_k075['gas_abs_total_pct']:.1f}%` gas absorptance at `k=0.75/m`)."
                    if dense_k075
                    else "."
                )
                if empty_k0 and dense_k0
                else ""
            )
            doc.append(
                "41. **Embree 3D Cavity Radiation & Ware Shadowing (`Wave 45`):** Across"
                f" `{len(w45a)}` closed `examples/design2` cavities, Cauchy mean-beam length spans"
                f" `{min_l0['L0_m']:.3f} m` (`{min_l0['model_id']}`) to"
                f" `{max_l0['L0_m']:.3f} m` (`{max_l0['model_id']}`, closed reciprocity error"
                f" `<= {max(float(r['raw_recip_err_pct']) for r in w45a):.2f}%`)." + shad_note
            )
    w46g_path = OUT_DIR / "wave46_ground_fem_transients.json"
    w46s_path = OUT_DIR / "wave46_foundation_spalling_audit.json"
    w46sw_path = OUT_DIR / "wave46_slab_floor_design_sweep.json"
    w46w_path = OUT_DIR / "wave46_buried_wall_and_shard_lid.json"
    if w46g_path.exists() and w46s_path.exists() and w46w_path.exists():
        w46g: list[dict[str, Any]] = json.loads(w46g_path.read_text("utf-8"))
        w46s: list[dict[str, Any]] = json.loads(w46s_path.read_text("utf-8"))
        w46sw: list[dict[str, Any]] = (
            json.loads(w46sw_path.read_text("utf-8")) if w46sw_path.exists() else []
        )
        w46w: list[dict[str, Any]] = json.loads(w46w_path.read_text("utf-8"))
        g12 = next(
            (
                r
                for r in w46g
                if r["soil"] == "dry-mineral"
                and abs(float(r["area_m2"]) - 5.0) < 1e-6
                and int(r["hours"]) == 12
            ),
            None,
        )
        g720 = next(
            (
                r
                for r in w46g
                if r["soil"] == "dry-mineral"
                and abs(float(r["area_m2"]) - 5.0) < 1e-6
                and int(r["hours"]) == 720
            ),
            None,
        )
        slabs = [
            r for r in w46s if r.get("is_concrete_slab") and r.get("underside_temp_c") is not None
        ]
        high_spall = [r for r in slabs if r.get("spalling_risk") == "high"]
        sw_dense = [
            r
            for r in w46sw
            if r.get("floor_cfg") == "4.5in-dense" and r.get("underside_temp_c") is not None
        ]
        sw_ifb = [
            r
            for r in w46sw
            if r.get("floor_cfg") == "4.5in-dense+4.5in-ifb23"
            and r.get("underside_temp_c") is not None
        ]
        lid80 = next(
            (
                r
                for r in w46w
                if r.get("study") == "46B-partial-shard-lid"
                and abs(float(r["cover_share"]) - 0.80) < 1e-6
                and abs(float(r["void_fraction"]) - 0.25) < 1e-6
            ),
            None,
        )
        berm100 = next(
            (
                r
                for r in w46w
                if r.get("study") == "46B-buried-wall"
                and abs(float(r["buried_share"]) - 1.0) < 1e-6
                and int(r["duration_h"]) == 48
            ),
            None,
        )
        h_steady = float(g12["steady_W_K"]) / 5.0 if g12 else 0.0
        g_note = (
            f" On a `5.0 m2` dry-mineral floor, 2D axisymmetric FEM ground conductance starts"
            f" `{g12['transient_to_steady_ratio']:.2f}x` above steady at `12 h`"
            f" (`{g12['h_eff_W_m2K']:.2f}` vs `{h_steady:.2f} W/m2K` steady;"
            f" `{g720['h_eff_W_m2K']:.2f} W/m2K` at `720 h`)."
            if g12 and g720
            else ""
        )
        sw_note = (
            f" Across {len(sw_dense)} Cone-targeted kilns set on a concrete slab, `4.5 in` dense"
            f" floor hits `{min(float(r['underside_temp_c']) for r in sw_dense):.0f}-"
            f"{max(float(r['underside_temp_c']) for r in sw_dense):.0f} C` (`100%` high spalling),"
            f" whereas adding `4.5 in` IFB-23 drops slab interface to"
            f" `{min(float(r['underside_temp_c']) for r in sw_ifb):.0f}-"
            f"{max(float(r['underside_temp_c']) for r in sw_ifb):.0f} C`."
            if sw_dense and sw_ifb
            else ""
        )
        s_note = (
            f" Native `examples/design2` contains `{len(slabs)}` concrete-slab specs"
            f" (`{len(high_spall)}` high spalling)."
            if not w46sw
            else sw_note
        )
        l_note = (
            f" An `80%` porous (`phi=0.25`) `3 in` shard lid cuts 5-ft open-top heat loss by"
            f" `{lid80['loss_reduction_vs_open_pct']:.1f}%`"
            + (
                f", while a 100% earth berm cuts `48 h` wall heat loss by"
                f" `{berm100['q_out_reduction_pct']:.1f}%`."
                if berm100
                else "."
            )
            if lid80
            else ""
        )
        doc.append(
            "42. **2D Soil Heat Sink, Concrete Slab Spalling & Partial Shard Lids (`Wave 46`):**"
            + g_note
            + s_note
            + l_note
        )
    w47s_path = OUT_DIR / "wave47_catalog_statics_audit.json"
    w47h_path = OUT_DIR / "wave47_hardware_and_utilities.json"
    w47p_path = OUT_DIR / "wave47_propane_winter_cliff.json"
    if w47s_path.exists() and w47h_path.exists():
        w47s: list[dict[str, Any]] = json.loads(w47s_path.read_text("utf-8"))
        w47h: list[dict[str, Any]] = json.loads(w47h_path.read_text("utf-8"))
        w47p: list[dict[str, Any]] = (
            json.loads(w47p_path.read_text("utf-8")) if w47p_path.exists() else []
        )
        solved_st = [r for r in w47s if r.get("status") == "ok" and r.get("all_stand") is not None]
        standing_st = [r for r in solved_st if r.get("all_stand")]
        k24_0 = next(
            (r for r in w47p if r["model_id"] == "olsen-kit-24" and int(r["ambient_temp_f"]) == 0),
            None,
        )
        k24_60 = next(
            (r for r in w47p if r["model_id"] == "olsen-kit-24" and int(r["ambient_temp_f"]) == 60),
            None,
        )
        lp_note = (
            f" On propane, `olsen-kit-24` needs `{k24_60['cylinders_100lb']}` x 100-lb cylinders at"
            f" `60 F` vs `{k24_0['cylinders_100lb']}` cylinders at `0 F` winter air."
            if k24_0 and k24_60
            else ""
        )
        doc.append(
            "43. **Archive Masonry Statics & Cold-Weather Hardware Sizing (`Wave 47`):** Across"
            f" `{len(solved_st)}` resolved `examples/design2` structural audits (`{len(w47h)}`"
            f" utility sizings), `{len(standing_st)}` pass full limit-analysis checks cleanly."
            + lp_note
        )
    w48a_path = OUT_DIR / "wave48_catalog_bom_and_bricks.json"
    w48b_path = OUT_DIR / "wave48_arch_taper_and_furniture_trade.json"
    if w48a_path.exists() and w48b_path.exists():
        w48a: list[dict[str, Any]] = [
            r for r in json.loads(w48a_path.read_text("utf-8")) if r.get("status") == "ok"
        ]
        w48b: list[dict[str, Any]] = json.loads(w48b_path.read_text("utf-8"))
        arches_9 = [
            r
            for r in w48b
            if r.get("study") == "48B-arch-taper" and abs(float(r["thick_in"]) - 9.0) < 1e-6
        ]
        a24 = next(
            (
                r
                for r in arches_9
                if int(r["span_in"]) == 24 and abs(float(r["ratio"]) - 0.50) < 1e-3
            ),
            None,
        )
        a96 = next(
            (
                r
                for r in arches_9
                if int(r["span_in"]) == 96 and abs(float(r["ratio"]) - 0.125) < 1e-3
            ),
            None,
        )
        heavy_f = [
            r for r in w48b if r.get("study") == "48B-furniture" and r.get("preset") == "heavy"
        ]
        light_f = [
            r for r in w48b if r.get("study") == "48B-furniture" and r.get("preset") == "light"
        ]
        arch_note = (
            f" On `9 in` arches, a tight `24 in` semicircular arch uses"
            f" `{a24['straight_pct']:.1f}%` straight bricks vs `{a96['straight_pct']:.1f}%`"
            " on a shallow `96 in` (`1/8` rise) span."
            if a24 and a96
            else ""
        )
        min_wf_l = min(float(r["ware_to_furn_ratio"]) for r in light_f) if light_f else 0.0
        max_wf_h = max(float(r["ware_to_furn_ratio"]) for r in heavy_f) if heavy_f else 0.0
        furn_note = (
            f" Ware-to-furniture mass ratio spans `{min_wf_l:.2f}x` light (`60 kg/m3`)"
            f" up to `{max_wf_h:.2f}x` heavy (`260 kg/m3`)."
            if light_f and heavy_f
            else ""
        )
        min_bk = min(int(r["total_bricks_with_waste"]) for r in w48a)
        max_bk = max(int(r["total_bricks_with_waste"]) for r in w48a)
        doc.append(
            "44. **BOM Scaling, Arch Wedge/Straight Mix & Shelf Packing (`Wave 48`):** Across"
            f" `{len(w48a)}` full-archive BOM/brick audits (`{min_bk:,}-{max_bk:,}`"
            " bricks incl. 10% waste)." + arch_note + furn_note
        )
    w49o_path = OUT_DIR / "wave49_orifice_hydraulics_and_handbooks.json"
    w49m_path = OUT_DIR / "wave49_castable_ingredients_and_morris.json"
    if w49o_path.exists() and w49m_path.exists():
        w49o: list[dict[str, Any]] = json.loads(w49o_path.read_text("utf-8"))
        w49m: list[dict[str, Any]] = json.loads(w49m_path.read_text("utf-8"))
        o_tight_lam = next(
            (
                r
                for r in w49o
                if abs(float(r["area_ratio"]) - 0.10) < 1e-6
                and abs(float(r["l_over_dh"]) - 1.5) < 1e-6
                and int(r["re_bore"]) == 60
            ),
            None,
        )
        o_open_turb = next(
            (
                r
                for r in w49o
                if abs(float(r["area_ratio"]) - 0.40) < 1e-6
                and abs(float(r["l_over_dh"]) - 1.5) < 1e-6
                and int(r["re_bore"]) == 8000
            ),
            None,
        )
        morris = sorted(
            [r for r in w49m if r.get("study") == "49B-morris-sensitivity"],
            key=lambda r: float(r["mu_star_pct"]),
            reverse=True,
        )
        top_m = morris[0] if morris else None
        bot_m = morris[-1] if morris else None
        orif_s = (
            f"At water-smoking `Re=60` (`f=0.10, L/D=1.5`), low-Re masonry port loss climbs to"
            f" `zeta={o_tight_lam['zeta']:,.1f}` vs `zeta={o_open_turb['zeta']:.2f}` at high-fire"
            f" `Re=8000` (`f=0.40`)."
            if o_tight_lam and o_open_turb
            else ""
        )
        mor_s = (
            f" Across 7 normalized real-solver levers, `{top_m['label']}` ranks #1"
            f" (`mu*={top_m['mu_star_pct']:.1f}%` swing), exceeding `{bot_m['label']}`"
            f" (`mu*={bot_m['mu_star_pct']:.1f}%`)."
            if top_m and bot_m
            else ""
        )
        doc.append(
            "45. **Low-Re Port Hydraulics, Castables & Morris Choice Ranking (`Wave 49`):** "
            + orif_s
            + mor_s
        )
    w50_path = OUT_DIR / "wave50_inverse_synthesis_matrix.json"
    w50g_path = OUT_DIR / "wave50_grand_atlas_summary.json"
    if w50_path.exists():
        w50: list[dict[str, Any]] = [
            r for r in json.loads(w50_path.read_text("utf-8")) if r.get("status") == "ok"
        ]
        w50g: dict[str, Any] = (
            json.loads(w50g_path.read_text("utf-8")) if w50g_path.exists() else {}
        )
        done50 = [r for r in w50 if r.get("completed")]
        zero_err = [r for r in w50 if int(r.get("check_errors", 0)) == 0]
        el_150 = next(
            (r for r in w50 if r["archetype"] == "electric-c10" and int(r["ware_volume_l"]) == 150),
            None,
        )
        el_1200 = next(
            (
                r
                for r in w50
                if r["archetype"] == "electric-c10" and int(r["ware_volume_l"]) == 1200
            ),
            None,
        )
        scale_s = (
            f" On `electric-c10`, masonry specific mass drops from"
            f" `{el_150['kg_masonry_per_L_ware']:.2f}` to"
            f" `{el_1200['kg_masonry_per_L_ware']:.2f} kg/L ware` from `150` to `1200 L`."
            if el_150 and el_1200
            else ""
        )
        atlas_s = (
            f" Full 50-wave corpus spans `{w50g['total_csv_files']}` datasets,"
            f" `{w50g['total_plots']}` verified plots, and"
            f" `{w50g['total_csv_data_rows']:,}` solver rows."
            if w50g
            else ""
        )
        doc.append(
            "46. **Closed-Loop Inverse Synthesis & 50-Wave Atlas (`Wave 50`):** Across `18`"
            f" synthesized studio kilns (`150-1200 L`, 6 fuel/draft archetypes),"
            f" `{len(done50)}/{len(w50)}` complete Cone targets with `{len(zero_err)}/{len(w50)}`"
            " zero `v2.checks` structural/material errors." + scale_s + atlas_s
        )
    doc.extend(_design_rules_51_plus())
    doc.extend(_design_rules_71_plus())
    doc.extend(_design_rules_81_plus())
    doc[0] = "# KilnDesigner Quantitative Engineering Design Rules (Waves 1-83)"
    (OUT_DIR / "DESIGN_RULES.md").write_text("\n".join(doc) + "\n", encoding="utf-8")


def _design_rules_51_plus() -> list[str]:
    doc: list[str] = []
    w51a_path = OUT_DIR / "wave51_heat_to_statics_bridge.json"
    w51b_path = OUT_DIR / "wave51_deep_reduction_and_two_way_draft.json"
    if w51a_path.exists() and w51b_path.exists():
        w51a: list[dict[str, Any]] = json.loads(w51a_path.read_text("utf-8"))
        w51b: list[dict[str, Any]] = json.loads(w51b_path.read_text("utf-8"))
        c_row = next(
            (r for r in w51a if r["config"] == "4.5in-dense+4.5in-ifb23"),
            w51a[-1] if w51a else None,
        )
        w_rich = next(
            (
                r
                for r in w51b
                if r.get("study") == "51B-deep-reduction"
                and r["fuel"] == "wood"
                and abs(float(r["lambda"]) - 0.60) < 1e-6
            ),
            None,
        )
        tw_mid = next(
            (
                r
                for r in w51b
                if r.get("study") == "51B-two-way-flow"
                and int(r["t_gas_C"]) == 1300
                and r["regime"] == "two-way"
            ),
            None,
        )
        h2s_s = (
            f"On composite `{c_row['config']}`, coupled through-thickness thermal profile cuts"
            f" arch ring growth `{c_row['growth_overprediction_pct']:.1f}%`"
            f" (`{c_row['growth_uniform_mm']:.2f}` uniform vs"
            f" `{c_row['growth_gradient_mm']:.2f} mm` gradient;"
            f" `T_mean={c_row['roof_t_mean_C']:.0f} C` vs `T_hot={c_row['roof_t_hot_C']:.0f} C`)."
            if c_row and c_row.get("growth_gradient_mm") is not None
            else ""
        )
        red_s = (
            f" At `1300 C` deep wood reduction (`lambda=0.60`), WGS gas reaches"
            f" `{w_rich['x_co_pct']:.1f}% CO + {w_rich['x_h2_pct']:.1f}% H2`"
            f" (releasing `{w_rich['released_share_vs_stoich_pct']:.1f}%` of fuel heat)."
            if w_rich
            else ""
        )
        tw_s = (
            f" At `z_neutral={tw_mid['z_neutral_m']:.2f} m` (`1300 C`), a `0.5x1.0 m` door"
            f" simultaneously draws `{tw_mid['inflow_kg_s']:.3f} kg/s` cold air below and"
            f" exhausts `{tw_mid['outflow_kg_s']:.3f} kg/s` hot gas above."
            if tw_mid
            else ""
        )
        doc.append(
            "47. **Coupled Heat-to-Statics Bridge, Deep Reduction"
            " & Two-Way Door Draft (`Wave 51`):** " + h2s_s + red_s + tw_s
        )
    w52a_path = OUT_DIR / "wave52_climbing_staged_recovery.json"
    w52b_path = OUT_DIR / "wave52_stacked_vertical_stratification.json"
    if w52a_path.exists() and w52b_path.exists():
        w52a: list[dict[str, Any]] = json.loads(w52a_path.read_text("utf-8"))
        w52b: list[dict[str, Any]] = json.loads(w52b_path.read_text("utf-8"))
        m0 = next(
            (
                r
                for r in w52a
                if abs(float(r["climb_tan"]) - 0.25) < 1e-6 and float(r["mouth_open"]) == 0.0
            ),
            None,
        )
        m1 = next(
            (
                r
                for r in w52a
                if abs(float(r["climb_tan"]) - 0.25) < 1e-6 and float(r["mouth_open"]) == 1.0
            ),
            None,
        )
        dn_ifb = next(
            (
                r
                for r in w52b
                if r["flow_dir"] == "down" and r["material"] == "ifb-k23" and int(r["levels"]) == 3
            ),
            None,
        )
        up_ifb = next(
            (
                r
                for r in w52b
                if r["flow_dir"] == "up" and r["material"] == "ifb-k23" and int(r["levels"]) == 3
            ),
            None,
        )
        cl_s = (
            f"On a 2-chamber `ifb-k23` climbing kiln, opening the front mouth (`0% -> 100%`) during"
            f" Chamber 2 stoking recovers Chamber-1 heat (`ch1` drops to `{m1['ch1_end_C']:.0f} C`"
            f" vs `{m0['ch1_end_C']:.0f} C`), shifting Stage-2 wood to"
            f" `{m1['stage2_fuel_kg']:.1f}` vs `{m0['stage2_fuel_kg']:.1f} kg`"
            f" (`preheat={m1['ch2_preheat_at_s1_end_C']:.0f} C`)."
            if m0 and m1
            else ""
        )
        st_s = (
            f" Across 3 stacked levels (`1.2 m` box), peak `|T_top-T_bot|` reaches"
            f" `{dn_ifb['max_spread_C']:.1f} C` downdraft vs `{up_ifb['max_spread_C']:.1f} C`"
            " updraft."
            if dn_ifb and up_ifb
            else ""
        )
        doc.append(
            "48. **Climbing-Kiln Regenerative Stoking & Vertical Stacking (`Wave 52`):** "
            + cl_s
            + st_s
        )
    w53a_path = OUT_DIR / "wave53_door_lintel_sweep.json"
    w53b_path = OUT_DIR / "wave53_hybrid_handover.json"
    if w53a_path.exists() and w53b_path.exists():
        w53a: list[dict[str, Any]] = json.loads(w53a_path.read_text("utf-8"))
        w53b: list[dict[str, Any]] = json.loads(w53b_path.read_text("utf-8"))
        d_arch = next(
            (
                r
                for r in w53a
                if r["material"] == "firebrick-medium-duty-smithfield"
                and abs(float(r["clear_span_m"]) - 0.90) < 1e-4
                and abs(float(r["wall_above_m"]) - 0.95) < 1e-4
            ),
            None,
        )
        d_full = next(
            (
                r
                for r in w53a
                if r["material"] == "firebrick-medium-duty-smithfield"
                and abs(float(r["clear_span_m"]) - 0.90) < 1e-4
                and abs(float(r["wall_above_m"]) - 0.25) < 1e-4
            ),
            None,
        )
        h_ng = next(
            (
                r
                for r in w53b
                if r["matrix"] == "handover_mix"
                and r["fuel"] == "natural-gas"
                and abs(float(r["electric_kw"]) - 30.0) < 1e-4
                and abs(float(r["target_c"]) - 1285.0) < 1e-4
            ),
            None,
        )
        h_pr = next(
            (
                r
                for r in w53b
                if r["matrix"] == "handover_mix"
                and r["fuel"] == "propane"
                and abs(float(r["electric_kw"]) - 30.0) < 1e-4
                and abs(float(r["target_c"]) - 1285.0) < 1e-4
            ),
            None,
        )
        dl_s = (
            f"Over a `0.90 m` dense-brick door, clearing the BIA 45-deg arching threshold"
            f" (`wall_above={d_arch['wall_above_m']:.2f} m` vs `{d_full['wall_above_m']:.2f} m`)"
            f" shifts lintel sizing from unarched `{d_full['recommended_section']}`"
            f" (`Sx={d_full['required_sx_in3']:.2f} in3`) to `{d_arch['recommended_section']}`"
            f" (`Sx={d_arch['required_sx_in3']:.2f} in3`)."
            if d_arch and d_full
            else ""
        )
        hy_s = (
            " For a 50/50 (`30+30 kW`) Cone 10 hybrid, Cantera flue loss pushes electric"
            f" share from `50.0%` nameplate to `{100.0 * float(h_pr['late_electric_share']):.1f}%`"
            f" (propane) and `{100.0 * float(h_ng['late_electric_share']):.1f}%` (natural gas),"
            " while switching off elements before `1000-1100 C` endothermic reduction."
            if h_ng and h_pr and h_ng.get("late_electric_share") and h_pr.get("late_electric_share")
            else ""
        )
        doc.append(
            "49. **BIA Door-Lintel Arching & Hybrid Late-Fire Share (`Wave 53`):** " + dl_s + hy_s
        )
    w54a_path = OUT_DIR / "wave54_uq_corner_bands.json"
    w54b_path = OUT_DIR / "wave54_benchmark_scorecard_summary.json"
    if w54a_path.exists() and w54b_path.exists():
        w54a: list[dict[str, Any]] = json.loads(w54a_path.read_text("utf-8"))
        w54b: dict[str, Any] = json.loads(w54b_path.read_text("utf-8"))
        e_rows = [r for r in w54a if r["metric"] == "gross_energy_MJ" and r.get("finite_band")]
        by_k = {r["kiln_id"]: r for r in e_rows}
        sk_r = by_k.get("skutt-km-1227-3")
        ol_r = by_k.get("olsen-50-patent")
        ff_r = by_k.get("olsen-fast-fire")
        uq_s = (
            f"Across 4-input corner-run UQ boxes, gross energy spans"
            f" `+-{sk_r['half_width_pct']:.1f}%` (`skutt-km-1227-3`),"
            f" `+-{ol_r['half_width_pct']:.1f}%` (`olsen-50-patent`), and"
            f" `+-{ff_r['half_width_pct']:.1f}%` (`olsen-fast-fire`)."
            if sk_r and ol_r and ff_r
            else ""
        )
        tot_b = int(w54b.get("total_benchmarks", 0))
        match_n = int(w54b.get("status_totals", {}).get("match", 0))
        near_n = int(w54b.get("status_totals", {}).get("near", 0)) + int(
            w54b.get("status_totals", {}).get("lower_bound_ok", 0)
        )
        bm_s = (
            f" Full `{w54b.get('kilns_evaluated', 0)}`-kiln reference audit checks"
            f" `{tot_b}` printed facts (`{match_n}` match, `{near_n}` near/bound-ok)."
            if tot_b > 0
            else ""
        )
        doc.append(
            "50. **Corner-Run UQ Bands & Reference Benchmark Scorecard (`Wave 54`):** "
            + uq_s
            + bm_s
        )
    w55a_path = OUT_DIR / "wave55_inverse_fuel_target.json"
    w55b_path = OUT_DIR / "wave55_setting_envelopes.json"
    if w55a_path.exists() and w55b_path.exists():
        w55a: list[dict[str, Any]] = json.loads(w55a_path.read_text("utf-8"))
        w55b: list[dict[str, Any]] = json.loads(w55b_path.read_text("utf-8"))
        k_fast = next(
            (
                r
                for r in w55a
                if r["lining"] == "9.0in-ifb-k26"
                and abs(float(r["target_h"]) - 4.0) < 1e-4
                and r["status"] == "ok"
            ),
            None,
        )
        k_slow = next(
            (
                r
                for r in w55a
                if r["lining"] == "9.0in-ifb-k26"
                and abs(float(r["target_h"]) - 16.0) < 1e-4
                and r["status"] == "ok"
            ),
            None,
        )
        d_fast = next(
            (
                r
                for r in w55a
                if r["lining"] == "4.5in-dense-smithfield"
                and abs(float(r["target_h"]) - 16.0) < 1e-4
                and r["status"] == "ok"
            ),
            None,
        )
        nom_s = [r for r in w55b if r["end"] == "nominal"]
        med_u = float(np.median([float(r["util_pct"]) for r in nom_s])) if nom_s else 0.0
        tgt_s = (
            f"On a `0.64 m3` downdraft propane kiln (`9.0 in` IFB K26), stretching Cone 10 from"
            f" `4 h` to `16 h` drops required burner rate from `{k_fast['net_power_kW']:.1f} kW`"
            f" to `{k_slow['net_power_kW']:.1f} kW` while total propane rises"
            f" `{k_fast['total_fuel_kg']:.1f} -> {k_slow['total_fuel_kg']:.1f} kg`"
            + (
                f" (vs `{d_fast['total_fuel_kg']:.1f} kg` on `4.5 in` dense brick)."
                if d_fast
                else "."
            )
            if k_fast and k_slow
            else ""
        )
        env_s = (
            f" Across `{len(nom_s)}` single-chamber archive kilns, nominal clearance rules fill"
            f" median `{med_u:.1f}%` of chamber volume."
            if nom_s
            else ""
        )
        doc.append(
            "51. **Exact Inverse Fuel Targeting & Setting Envelopes (`Wave 55`):** " + tgt_s + env_s
        )
    w56_path = OUT_DIR / "wave56_resolved_cad_synthesis_scaling.json"
    if w56_path.exists():
        w56: list[dict[str, Any]] = json.loads(w56_path.read_text("utf-8"))
        ok56 = [r for r in w56 if r.get("status") == "ok"]
        sm_cat = next(
            (
                r
                for r in ok56
                if r["kernel"] == "catenary" and abs(float(r["ware_volume_l"]) - 180.0) < 1.0
            ),
            None,
        )
        lg_cat = next(
            (
                r
                for r in ok56
                if r["kernel"] == "catenary" and abs(float(r["ware_volume_l"]) - 900.0) < 1.0
            ),
            None,
        )
        sc_s = (
            f"All `{len(ok56)}/12` Design 3 OpenCascade synthesized kilns pass zero-overlap CAD + "
            "real transient thermal firing;"
            + (
                f" `catenary` brick/part count scales `{sm_cat['part_count']}` (`180 L`) to"
                f" `{lg_cat['part_count']}` (`900 L`) while solid/ware volume drops"
                f" `{sm_cat['solid_per_ware_ratio']:.2f}x -> {lg_cat['solid_per_ware_ratio']:.2f}x`"
                f" and ware efficiency rises `{sm_cat['ware_efficiency_pct']:.1f}% ->"
                f" {lg_cat['ware_efficiency_pct']:.1f}%`."
                if sm_cat and lg_cat
                else ""
            )
        )
        doc.append("52. **Brick-by-Brick OpenCascade CAD & Thermal Scaling (`Wave 56`):** " + sc_s)
    w57a_path = OUT_DIR / "wave57_wsgg_emissivity_comparison.json"
    w57b_path = OUT_DIR / "wave57_zone_radiation_and_coatings.json"
    if w57a_path.exists() and w57b_path.exists():
        w57a: list[dict[str, Any]] = json.loads(w57a_path.read_text("utf-8"))
        w57b: list[dict[str, Any]] = json.loads(w57b_path.read_text("utf-8"))
        ng_1 = next(
            (
                r
                for r in w57a
                if r["fuel"] == "natural_gas"
                and abs(float(r["temp_C"]) - 1285.0) < 1.0
                and abs(float(r["beam_m"]) - 1.0) < 1e-4
            ),
            None,
        )
        cl_1 = next(
            (
                r
                for r in w57a
                if r["fuel"] == "coal"
                and abs(float(r["temp_C"]) - 1285.0) < 1.0
                and abs(float(r["beam_m"]) - 1.0) < 1e-4
            ),
            None,
        )
        pr_lo = next(
            (
                r
                for r in w57b
                if r["fuel_mode"] == "propane" and abs(float(r["eps_wall"]) - 0.50) < 1e-4
            ),
            None,
        )
        pr_hi = next(
            (
                r
                for r in w57b
                if r["fuel_mode"] == "propane" and abs(float(r["eps_wall"]) - 0.92) < 1e-4
            ),
            None,
        )
        tr_hi = next(
            (
                r
                for r in w57b
                if r["fuel_mode"] == "transparent" and abs(float(r["eps_wall"]) - 0.92) < 1e-4
            ),
            None,
        )
        ws_s = (
            f"At `1285 C, L=1.0 m`, Bordbar 2014 WSGG yields `eps_g={ng_1['eps_bordbar']:.3f}`"
            f" on high-H2O `natural_gas` (`MR={ng_1['mr']:.2f}`) vs `{cl_1['eps_bordbar']:.3f}`"
            f" on `coal` (`MR={cl_1['mr']:.2f}`, outside Dorigon's `0.5-4.0` range)."
            if ng_1 and cl_1
            else ""
        )
        ct_s = (
            f" In a 3D `0.64 m3` Embree cavity (`T_gas=1350 C, T_wall=1280 C, T_ware=1180 C`),"
            f" high-emissivity wall coating (`0.50 -> 0.92`) raises propane ware radiative flux"
            f" from `{pr_lo['q_ware_kW']:.1f}` to `{pr_hi['q_ware_kW']:.1f} kW`"
            + (f" (vs `{tr_hi['q_ware_kW']:.1f} kW` clear gas)." if tr_hi else ".")
            if pr_lo and pr_hi
            else ""
        )
        doc.append(
            "53. **WSGG Non-Grey Gas Radiation & Coating Emissivity Boost (`Wave 57`):** "
            + ws_s
            + ct_s
        )
    w58a_path = OUT_DIR / "wave58_catenary_pareto.json"
    w58b_path = OUT_DIR / "wave58_check_sheets_summary.json"
    if w58a_path.exists() and w58b_path.exists():
        w58a: list[dict[str, Any]] = json.loads(w58a_path.read_text("utf-8"))
        w58b: dict[str, Any] = json.loads(w58b_path.read_text("utf-8"))
        c_lo = next(
            (
                r
                for r in w58a
                if abs(float(r["span_m"]) - 1.5) < 1e-4
                and abs(float(r["thick_m"]) - 0.2286) < 1e-4
                and abs(float(r["hs_ratio"]) - 0.60) < 1e-4
                and r.get("h_min_kN_m") is not None
            ),
            None,
        )
        c_mid = next(
            (
                r
                for r in w58a
                if abs(float(r["span_m"]) - 1.5) < 1e-4
                and abs(float(r["thick_m"]) - 0.2286) < 1e-4
                and abs(float(r["hs_ratio"]) - 0.95) < 1e-4
                and r.get("h_min_kN_m") is not None
            ),
            None,
        )
        c_hi = next(
            (
                r
                for r in w58a
                if abs(float(r["span_m"]) - 1.5) < 1e-4
                and abs(float(r["thick_m"]) - 0.2286) < 1e-4
                and abs(float(r["hs_ratio"]) - 1.35) < 1e-4
                and r.get("h_min_kN_m") is not None
            ),
            None,
        )
        pct_cut = (
            100.0 * (1.0 - float(c_mid["h_min_kN_m"]) / float(c_lo["h_min_kN_m"]))
            if c_lo and c_mid
            else 0.0
        )
        arc_inc = (
            100.0 * (float(c_hi["inner_arc_m"]) / float(c_mid["inner_arc_m"]) - 1.0)
            if c_mid and c_hi
            else 0.0
        )
        cp_s = (
            f"On a `1.5 m` span `9 in` dense catenary, raising `H/S` from `0.60` to `0.95` cuts"
            f" springline thrust `{pct_cut:.1f}%` (`{c_lo['h_min_kN_m']:.2f} ->"
            f" {c_mid['h_min_kN_m']:.2f} kN/m`), while `1.35` cuts another"
            f" `{float(c_mid['h_min_kN_m']) - float(c_hi['h_min_kN_m']):.2f} kN/m`"
            f" at `+{arc_inc:.0f}%` brick arc."
            if c_lo and c_mid and c_hi
            else ""
        )
        st58 = w58b.get("status_totals", {})
        cs_s = (
            f" Across `{w58b.get('kilns_evaluated', 0)}` archive specs, ADR 0013 sheets verify"
            f" `{w58b.get('total_sheets', 0)}` checks (`{st58.get('pass', 0)}` pass,"
            f" `{st58.get('warning', 0)}` warning, `{st58.get('error', 0)}` error)."
        )
        doc.append(
            "54. **Catenary Aspect-Ratio Pareto & ADR 0013 Check Sheets (`Wave 58`):** "
            + cp_s
            + cs_s
        )
    w59a_path = OUT_DIR / "wave59_chimney_warming.json"
    w59b_path = OUT_DIR / "wave59_cantera_psr_burnout.json"
    if w59a_path.exists() and w59b_path.exists():
        w59a: list[dict[str, Any]] = json.loads(w59a_path.read_text("utf-8"))
        w59b: list[dict[str, Any]] = json.loads(w59b_path.read_text("utf-8"))
        c_ifb = next(
            (
                r
                for r in w59a
                if r["chimney_id"] == "4.5in-ifb-k23" and abs(float(r["time_h"]) - 1.0) < 0.05
            ),
            None,
        )
        c_9dn = next(
            (
                r
                for r in w59a
                if r["chimney_id"] == "9.0in-dense" and abs(float(r["time_h"]) - 1.0) < 0.05
            ),
            None,
        )
        p_fast = next(
            (
                r
                for r in w59b
                if r["regime"] == "fast-draft"
                and abs(float(r["t_mix_C"]) - 950.0) < 1.0
                and abs(float(r["lam"]) - 0.90) < 1e-4
            ),
            None,
        )
        p_slow = next(
            (
                r
                for r in w59b
                if r["regime"] == "slow-draft"
                and abs(float(r["t_mix_C"]) - 1100.0) < 1.0
                and abs(float(r["lam"]) - 1.15) < 1e-4
            ),
            None,
        )
        ifb_keep = 100.0 - float(c_ifb["draft_deficit_pct"]) if c_ifb else 0.0
        ch_s = (
            f"At `1.0 h` cold start (`4.0 m` stack), `4.5 in` IFB K23 keeps `{ifb_keep:.1f}%`"
            f" warmed draft (`deficit={c_ifb['draft_deficit_pct']:.1f}%`) vs `9.0 in` dense"
            f" lagging `{c_9dn['draft_deficit_pct']:.1f}%` (`{c_9dn['lift_warm_Pa']:.1f}` vs"
            f" `{c_9dn['lift_settled_Pa']:.1f} Pa`)."
            if c_ifb and c_9dn
            else ""
        )
        slow_burn = 100.0 * (float(p_slow["f_fb"]) + float(p_slow["f_ch"])) if p_slow else 0.0
        ps_s = (
            " In Cantera GRI-3.0 PSR chains, fast rich wood volatiles (`950 C, lam=0.90`)"
            f" leave `{100.0 * float(p_fast['f_unburned']):.1f}%` unburned"
            f" (`{p_fast['x_co_pct']:.1f}% CO`), vs lean slow draft (`1100 C, lam=1.15`)"
            f" burning `{slow_burn:.1f}%`."
            if p_fast and p_slow
            else ""
        )
        doc.append(
            "55. **Cold-Start Chimney Warming & GRI-3.0 PSR Burnout (`Wave 59`):** " + ch_s + ps_s
        )
    w60a_path = OUT_DIR / "wave60_cone10_soak_setpoints.json"
    w60b_path = OUT_DIR / "wave60_grand_atlas_summary.json"
    if w60a_path.exists() and w60b_path.exists():
        w60a: list[dict[str, Any]] = json.loads(w60a_path.read_text("utf-8"))
        w60b: dict[str, Any] = json.loads(w60b_path.read_text("utf-8"))
        r60_0 = next(
            (
                r
                for r in w60a
                if abs(float(r["rate_C_h"]) - 60.0) < 1.0 and abs(float(r["hold_min"]) - 0.0) < 1.0
            ),
            None,
        )
        r60_60 = next(
            (
                r
                for r in w60a
                if abs(float(r["rate_C_h"]) - 60.0) < 1.0 and abs(float(r["hold_min"]) - 60.0) < 1.0
            ),
            None,
        )
        r15_0 = next(
            (
                r
                for r in w60a
                if abs(float(r["rate_C_h"]) - 15.0) < 1.0 and abs(float(r["hold_min"]) - 0.0) < 1.0
            ),
            None,
        )
        r240_0 = next(
            (
                r
                for r in w60a
                if abs(float(r["rate_C_h"]) - 240.0) < 1.0 and abs(float(r["hold_min"]) - 0.0) < 1.0
            ),
            None,
        )
        ck_s = (
            f"Orton Arrhenius kinetics drops the Cone 10 no-hold peak from"
            f" `{r240_0['t_peak_cone10_C']:.1f} C` (`240 C/h`) to"
            f" `{r15_0['t_peak_cone10_C']:.1f} C` (`15 C/h`), while a `60 min` soak at"
            f" `60 C/h` lowers Cone 10 peak setpoint by `{r60_60['temp_drop_vs_0min_C']:.1f} C`"
            f" (`{r60_0['t_peak_cone10_C']:.1f} -> {r60_60['t_peak_cone10_C']:.1f} C`)."
            if r60_0 and r60_60 and r15_0 and r240_0
            else ""
        )
        at_s = (
            f" 60-Wave corpus spans `{w60b.get('total_csv_files', 0)}` CSVs,"
            f" `{w60b.get('total_plots', 0)}` verified PNGs, and"
            f" `{w60b.get('total_csv_data_rows', 0):,}` real-solver rows."
        )
        doc.append(
            "56. **Orton Arrhenius Cone-Soak Equivalence & 60-Wave Atlas (`Wave 60`):** "
            + ck_s
            + at_s
        )
    w61a_path = OUT_DIR / "wave61_venturi_turndown.json"
    w61b1_path = OUT_DIR / "wave61_arch_least_thickness.json"
    w61b2_path = OUT_DIR / "wave61_arch_overburden.json"
    if w61a_path.exists() and w61b1_path.exists() and w61b2_path.exists():
        w61a: list[dict[str, Any]] = json.loads(w61a_path.read_text("utf-8"))
        w61b1: list[dict[str, Any]] = json.loads(w61b1_path.read_text("utf-8"))
        w61b2: list[dict[str, Any]] = json.loads(w61b2_path.read_text("utf-8"))
        ran_b4 = next((r for r in w61a if r["model"] == "Ransome B4"), None)
        gaco7 = next((r for r in w61a if r["model"] == "GACO MR750"), None)
        mil_60 = next(
            (
                r
                for r in w61b1
                if int(r["half_angle_deg"]) == 90 and abs(float(r["mu"]) - 0.60) < 1e-4
            ),
            None,
        )
        ov_bare = next(
            (
                r
                for r in w61b2
                if abs(float(r["rise_span"]) - 0.25) < 1e-3 and r["overburden"] == "bare-9in"
            ),
            None,
        )
        ov_fib = next(
            (
                r
                for r in w61b2
                if abs(float(r["rise_span"]) - 0.25) < 1e-3 and r["overburden"] == "plus-2in-fiber"
            ),
            None,
        )
        ov_den = next(
            (
                r
                for r in w61b2
                if abs(float(r["rise_span"]) - 0.25) < 1e-3
                and r["overburden"] == "plus-4.5in-dense"
            ),
            None,
        )
        vt_s = (
            f"Single-orifice venturi turn-down spans `{ran_b4['turndown_ratio']:.1f}:1`"
            f" on `Ransome B4` (`0.4->20 psi`) vs `{gaco7['turndown_ratio']:.1f}:1`"
            f" on `GACO MR750` (`2->20 psi`)."
            if ran_b4 and gaco7
            else ""
        )
        fib_pct = (
            100.0 * (float(ov_fib["h_min_kN_m"]) / float(ov_bare["h_min_kN_m"]) - 1.0)
            if ov_fib and ov_bare
            else 0.0
        )
        den_pct = (
            100.0 * (float(ov_den["h_min_kN_m"]) / float(ov_bare["h_min_kN_m"]) - 1.0)
            if ov_den and ov_bare
            else 0.0
        )
        ov_s = (
            f" Couplet-Heyman semicircle min thickness hits `t/R={mil_60['t_over_r']:.4f}`"
            f" (`mu=0.60`); on a `1.5 m, 1/4` rise dense arch, adding `2 in` ceramic fiber"
            f" lifts minimum springline thrust `+{fib_pct:.1f}%`"
            f" (`{ov_bare['h_min_kN_m']:.2f} -> {ov_fib['h_min_kN_m']:.2f} kN/m`), vs"
            f" `+{den_pct:.1f}%` (`{ov_den['h_min_kN_m']:.2f} kN/m`) with `4.5 in` dense overcoat."
            if mil_60 and ov_bare and ov_fib and ov_den
            else ""
        )
        doc.append("57. **Venturi Turn-Down & Arch Overburden Thrust (`Wave 61`):** " + vt_s + ov_s)
    w62a_path = OUT_DIR / "wave62_stoked_control_strategies.json"
    w62b_path = OUT_DIR / "wave62_arch_wall_bracing.json"
    if w62a_path.exists() and w62b_path.exists():
        w62a: list[dict[str, Any]] = json.loads(w62a_path.read_text("utf-8"))
        w62b: list[dict[str, Any]] = json.loads(w62b_path.read_text("utf-8"))
        ff_dmp = next(
            (
                r
                for r in w62a
                if r["kiln_id"] == "olsen-fast-fire"
                and r["strategy"] == "dampered"
                and abs(float(r["climb_C_h"]) - 200.0) < 1.0
            ),
            None,
        )
        ff_opn = next(
            (
                r
                for r in w62a
                if r["kiln_id"] == "olsen-fast-fire"
                and r["strategy"] == "open-up"
                and abs(float(r["climb_C_h"]) - 200.0) < 1.0
            ),
            None,
        )
        unb_min = min(
            (
                float(r["wall_thick_in"])
                for r in w62b
                if r["held"] == "none"
                and r["stands"]
                and abs(float(r["wall_height_m"]) - 1.2) < 1e-3
                and abs(float(r["rise_span"]) - 1.0 / 6.0) < 1e-3
            ),
            default=0.0,
        )
        wood_pct = (
            100.0 * (float(ff_opn["wood_burned_kg"]) / float(ff_dmp["wood_burned_kg"]) - 1.0)
            if ff_dmp and ff_opn
            else 0.0
        )
        st_s = (
            f"Pacing `olsen-fast-fire` at `200 C/h` with an open damper/mouths (`open-up`) burns"
            f" `{ff_opn['wood_burned_kg']:.1f} kg` wood vs `{ff_dmp['wood_burned_kg']:.1f} kg`"
            f" dampered (`+{wood_pct:.1f}%` excess-air penalty)."
            if ff_dmp and ff_opn
            else ""
        )
        wb_s = (
            f" An unbraced `1.2 m` tall `9 in` sprung arch (`1.5 m` span, `1/6` rise) needs"
            f" at least `{unb_min:.1f} in` solid wall thickness to stand without steel tie rods."
            if unb_min > 0.0
            else ""
        )
        doc.append(
            "58. **Wood-Kiln Damper Control & Arch Wall Thickness (`Wave 62`):** " + st_s + wb_s
        )
    w63a_path = OUT_DIR / "wave63_dxf_plans_builder_audit.json"
    if w63a_path.exists():
        w63a: list[dict[str, Any]] = json.loads(w63a_path.read_text("utf-8"))
        n63 = len(w63a)
        dxf_ok = sum(1 for r in w63a if r.get("dxf_ok"))
        svg_ok = sum(1 for r in w63a if r.get("svg_ok"))
        html_ok = sum(1 for r in w63a if r.get("html_ok"))
        rt_ok = sum(1 for r in w63a if r.get("rt_parse_ok"))
        ent_vals = [float(r["dxf_total_entities"]) for r in w63a if r.get("dxf_ok")]
        html_kbs = [float(r["html_kb"]) for r in w63a if r.get("html_ok")]
        single_errs = sorted(
            float(r["vol_err_pct"])
            for r in w63a
            if r.get("rt_parse_ok")
            and int(r.get("n_chambers_orig") or 0) == 1
            and r.get("vol_err_pct") is not None
        )
        all_errs = sorted(
            float(r["vol_err_pct"])
            for r in w63a
            if r.get("rt_parse_ok") and r.get("vol_err_pct") is not None
        )
        med_ent = float(np.median(ent_vals)) if ent_vals else 0.0
        med_html = float(np.median(html_kbs)) if html_kbs else 0.0
        med_s_err = float(np.median(single_errs)) if single_errs else 0.0
        med_a_err = float(np.median(all_errs)) if all_errs else 0.0
        doc.append(
            f"59. **Archive AutoCAD R12 DXF, Plans & Builder Round-Trip (`Wave 63`):** Across all"
            f" `{n63}` `examples/design2/*.yaml` specs, R12 DXF/SVG/HTML export succeeds at"
            f" `{dxf_ok}/{n63}`, `{svg_ok}/{n63}`, `{html_ok}/{n63}` (median `{med_ent:.0f}`"
            f" DXF entities, `{med_html:.1f} KB` print-ready HTML packet); standalone Builder"
            f" round-trips re-parse cleanly (`{rt_ok}/{n63}`) with `{med_s_err:.1f}%` median"
            f" volume error on single-chamber kilns (`{med_a_err:.1f}%` overall including"
            f" multi-chamber reductions)."
        )
    w64a_path = OUT_DIR / "wave64_multichamber_overcoat_moisture.json"
    w64b_path = OUT_DIR / "wave64_resolved_steel_catalog.json"
    w64c_path = OUT_DIR / "wave64_steel_angle_sweep.json"
    if w64a_path.exists() and w64b_path.exists() and w64c_path.exists():
        w64a: list[dict[str, Any]] = json.loads(w64a_path.read_text("utf-8"))
        w64b: list[dict[str, Any]] = json.loads(w64b_path.read_text("utf-8"))
        w64c: list[dict[str, Any]] = json.loads(w64c_path.read_text("utf-8"))

        def _find64(kid: str, axis: str, val_k: str, target: float) -> dict[str, Any] | None:
            return next(
                (
                    r
                    for r in w64a
                    if r["kiln_id"] == kid
                    and r["sweep_axis"] == axis
                    and abs(float(r[val_k]) - target) < 1e-3
                ),
                None,
            )

        bi_lo = _find64("bidai", "overcoat", "overcoat_in", 0.5)
        bi_hi = _find64("bidai", "overcoat", "overcoat_in", 6.0)
        bi_dry = _find64("bidai", "moisture", "moisture", 0.08)
        bi_wet = _find64("bidai", "moisture", "moisture", 0.25)
        moist_pct = (
            100.0 * (float(bi_wet["as_fired_wood_kg"]) / float(bi_dry["as_fired_wood_kg"]) - 1.0)
            if bi_dry and bi_wet
            else 0.0
        )
        ov_s64 = (
            f"Thickening clay-straw overcoat from `0.5 in` to `6.0 in` on `bidai` cuts Cone 10"
            f" steady shell loss `{bi_lo['steady_shell_kW']:.1f} ->"
            f" {bi_hi['steady_shell_kW']:.1f} kW` and dry wood `{bi_lo['wood_burned_kg']:.0f} ->"
            f" {bi_hi['wood_burned_kg']:.0f} kg`; raising wood moisture `8% -> 25%` adds"
            f" `+{moist_pct:.1f}%` as-fired wood weight."
            if bi_lo and bi_hi and bi_dry and bi_wet
            else ""
        )
        cat_med = float(np.median([float(r["steel_kg_per_m3"]) for r in w64b])) if w64b else 0.0
        cat_max = max(w64b, key=lambda r: float(r["total_weight_kg"])) if w64b else None
        sw_max = max(
            (float(r["weight_mult_vs_min"]) for r in w64c if r["kiln_id"] == "olsen-50-car"),
            default=0.0,
        )
        st_s64 = (
            f" Across `{len(w64b)}` framed resolved kilns, median steel intensity is"
            f" `{cat_med:.0f} kg/m3` (up to `{cat_max['total_weight_kg']:.0f} kg` on"
            f" `{cat_max['kiln_id']}`), while upgrading all angles from `L2x2x3/16` to"
            f" `L4x4x3/8` scales frame mass `{sw_max:.2f}x`."
            if cat_max is not None
            else ""
        )
        doc.append(
            "60. **Climbing/Bizen Overcoat, Wood Moisture & Steel Budgets (`Wave 64`):** "
            + ov_s64
            + st_s64
        )
    w65a_path = OUT_DIR / "wave65_resolve_and_provenance_audit.json"
    w65b_path = OUT_DIR / "wave65_choice_categories.json"
    if w65a_path.exists() and w65b_path.exists():
        w65a: list[dict[str, Any]] = json.loads(w65a_path.read_text("utf-8"))
        w65b: list[dict[str, Any]] = json.loads(w65b_path.read_text("utf-8"))
        n65 = len(w65a)
        rs_0 = sum(1 for r in w65a if r.get("raw_statics_ok"))
        rs_1 = sum(1 for r in w65a if r.get("res_statics_ok"))
        rh_0 = sum(1 for r in w65a if r.get("raw_heat_ok"))
        rh_1 = sum(1 for r in w65a if r.get("res_heat_ok"))
        tot_ch = sum(int(r.get("choice_count") or 0) for r in w65a)
        cons_tot = sum(int(r.get("cons_count") or 0) for r in w65a)
        prov_tot = sum(int(r.get("prov_count") or 0) for r in w65a)
        top_cat = max(w65b, key=lambda r: int(r["total_choices"])) if w65b else None
        top_s = (
            f" led by `{top_cat['category']}`"
            f" (`{top_cat['total_choices']}`, `{top_cat['share_pct']:.1f}%`)"
            if top_cat
            else ""
        )
        doc.append(
            f"61. **Archive Explicit Resolution Lift & Record Integrity (`Wave 65`):** Across"
            f" `{n65}` `examples/design2/*.yaml` specs, explicit `resolve_spec()` lifts"
            f" solvable statics from `{rs_0}/{n65}` to `{rs_1}/{n65}` and heat modelling from"
            f" `{rh_0}/{n65}` to `{rh_1}/{n65}` via `{tot_ch}` provenance-tracked choices{top_s},"
            f" while raw records carry `{cons_tot}` consistency defects and `{prov_tot}`"
            f" reference provenance defects."
        )
    w66a_path = OUT_DIR / "wave66_electric_alloy_envelope.json"
    w66d_path = OUT_DIR / "wave66_updraft_flue_ratio_sweep.json"
    if w66a_path.exists() and w66d_path.exists():
        w66a: list[dict[str, Any]] = json.loads(w66a_path.read_text("utf-8"))
        w66d: list[dict[str, Any]] = json.loads(w66d_path.read_text("utf-8"))
        ka_awgs = sorted(
            int(r["awg"])
            for r in w66a
            if r["alloy_id"] == "kanthal-a1"
            and abs(float(r["temp_C"]) - 1285.0) < 1.0
            and r.get("within_krueger")
        )
        awg_lo, awg_hi = (min(ka_awgs), max(ka_awgs)) if ka_awgs else (0, 0)
        p50_0 = min(
            (
                float(r["target_ratio"])
                for r in w66d
                if r["kiln_id"] == "olsen-50-patent"
                and r.get("feasible")
                and float(r["surplus_Pa"]) >= 0.0
            ),
            default=0.0,
        )
        k100_0 = min(
            (
                float(r["target_ratio"])
                for r in w66d
                if r["kiln_id"] == "olsen-kit-100"
                and r.get("feasible")
                and float(r["surplus_Pa"]) >= 0.0
            ),
            default=0.0,
        )
        doc.append(
            f"62. **Heating-Element AWG Window & Updraft Flue Sizing (`Wave 66`):** At"
            f" `240 V, 3.0 kW/element` and `1285 C`, `Kanthal A-1` satisfies Krueger's"
            f" `<= 17.5 W/in2` surface limit down through `AWG {awg_hi}` (`AWG {awg_lo}-{awg_hi}`"
            f" in `8..16`). Under passive `1285 C` full-fire draft, `olsen-50-patent` first turns"
            f" non-blowing (`surplus >= 0 Pa`) at `exit/inlet >= {p50_0:.2f}x` while larger"
            f" `olsen-kit-100` needs `>= {k100_0:.2f}x` to overcome chamber+flue drag without"
            f" chimney suction."
        )
    w67a_path = OUT_DIR / "wave67_altitude_draft_derating.json"
    w67b_path = OUT_DIR / "wave67_gas_chimney_air_codesign.json"
    if w67a_path.exists() and w67b_path.exists():
        w67a: list[dict[str, Any]] = json.loads(w67a_path.read_text("utf-8"))
        w67b: list[dict[str, Any]] = json.loads(w67b_path.read_text("utf-8"))
        den_rows = [r for r in w67a if int(r["elev_ft"]) == 5280]
        lea_rows = [r for r in w67a if int(r["elev_ft"]) == 10000]
        den_flow = float(np.mean([float(r["flow_pct_sea"]) for r in den_rows])) if den_rows else 0.0
        den_h = (
            float(
                np.mean([float(r["req_chimney_mult"]) for r in den_rows if r["req_chimney_mult"]])
            )
            if den_rows
            else 0.0
        )
        lea_flow = float(np.mean([float(r["flow_pct_sea"]) for r in lea_rows])) if lea_rows else 0.0
        lea_h = (
            float(
                np.mean([float(r["req_chimney_mult"]) for r in lea_rows if r["req_chimney_mult"]])
            )
            if lea_rows
            else 0.0
        )
        ks_r = next(
            (
                r
                for r in w67b
                if r["kiln_id"] == "kahler-salt"
                and r["sweep_axis"] == "air_ratio"
                and abs(float(r["air_ratio"]) - 0.90) < 1e-3
            ),
            None,
        )
        ks_l = next(
            (
                r
                for r in w67b
                if r["kiln_id"] == "kahler-salt"
                and r["sweep_axis"] == "air_ratio"
                and abs(float(r["air_ratio"]) - 1.40) < 1e-3
            ),
            None,
        )
        fl_s = (
            f" Shifting `kahler-salt` excess air from heavy reduction (`lam=0.90`)"
            f" to `40%` lean (`lam=1.40`) drops adiabatic propane flame temp"
            f" `{ks_r['flame_C']:.0f} -> {ks_l['flame_C']:.0f} C`."
            if ks_r and ks_l
            else ""
        )
        doc.append(
            f"63. **High-Altitude Draft Derating & Gas Chimney Co-Design (`Wave 67`):** Mean"
            f" natural-draft mass flow drops to `{den_flow:.1f}%` of sea level at Denver"
            f" (`5,280 ft`, requiring `{den_h:.2f}x` chimney height) and `{lea_flow:.1f}%` at"
            f" Leadville (`10,000 ft`, requiring `{lea_h:.2f}x` stack height to restore"
            f" sea-level oxygen supply)." + fl_s
        )
    w68a_path = OUT_DIR / "wave68_soil_earth_walls.json"
    w68c_path = OUT_DIR / "wave68_archive_foundation_audit.json"
    if w68a_path.exists() and w68c_path.exists():
        w68a: list[dict[str, Any]] = json.loads(w68a_path.read_text("utf-8"))
        w68c: list[dict[str, Any]] = json.loads(w68c_path.read_text("utf-8"))
        air_12 = next(
            (
                r
                for r in w68a
                if r["study"] == "buried_wall"
                and abs(float(r["wall_thick_in"]) - 9.0) < 0.1
                and abs(float(r["buried_share"]) - 0.0) < 0.01
                and abs(float(r["duration_h"]) - 12.0) < 0.1
            ),
            None,
        )
        dry_12 = next(
            (
                r
                for r in w68a
                if r["study"] == "buried_wall"
                and r["soil"] == "dry"
                and abs(float(r["wall_thick_in"]) - 9.0) < 0.1
                and abs(float(r["buried_share"]) - 1.0) < 0.01
                and abs(float(r["duration_h"]) - 12.0) < 0.1
            ),
            None,
        )
        dry_168 = next(
            (
                r
                for r in w68a
                if r["study"] == "buried_wall"
                and r["soil"] == "dry"
                and abs(float(r["wall_thick_in"]) - 9.0) < 0.1
                and abs(float(r["buried_share"]) - 1.0) < 0.01
                and abs(float(r["duration_h"]) - 168.0) < 0.1
            ),
            None,
        )
        n68 = len(w68c)
        hi_slab = sum(1 for r in w68c if r.get("slab_spalling_risk") == "high")
        caut_slab = sum(1 for r in w68c if r.get("slab_spalling_risk") == "caution")
        hill_s = (
            f" Burying a `9 in` dense firebrick wall `100%` in dry hillside earth cuts"
            f" steady loss `{air_12['heat_flux_W_m2']:.0f} -> {dry_168['heat_flux_W_m2']:.0f} W/m2`"
            f" over a `168 h` wood firing (`{dry_12['heat_flux_W_m2']:.0f} W/m2` at `12 h`)."
            if air_12 and dry_12 and dry_168
            else ""
        )
        doc.append(
            "64. **Hillside Earth Conduction & Concrete Slab Spalling (`Wave 68`):**"
            + hill_s
            + f" Evaluating all `{n68}` archive kilns directly on unventilated concrete slabs flags"
            f" `{hi_slab}` `high` (`> 200 C`) and `{caut_slab}` `caution` (`100-200 C` EN"
            f" 1992-1-2 steam-peak) spalling configurations."
        )
    w69a_path = OUT_DIR / "wave69_refractory_material_atlas.json"
    w69b_path = OUT_DIR / "wave69_resolved_27kiln_scorecard.json"
    if w69a_path.exists() and w69b_path.exists():
        w69a: list[dict[str, Any]] = json.loads(w69a_path.read_text("utf-8"))
        w69b: list[dict[str, Any]] = json.loads(w69b_path.read_text("utf-8"))
        with_e = [r for r in w69a if r.get("effusivity_800") is not None]
        lo_e = min(with_e, key=lambda r: float(r["effusivity_800"])) if with_e else None
        hi_e = max(with_e, key=lambda r: float(r["effusivity_800"])) if with_e else None
        lo_loss = min(w69b, key=lambda r: float(r["loss_kW_per_m3"])) if w69b else None
        hi_loss = max(w69b, key=lambda r: float(r["loss_kW_per_m3"])) if w69b else None
        mat_s = (
            f"Across `{len(w69a)}` library refractories at `800 C`, thermal effusivity spans"
            f" `{lo_e['effusivity_800']:.0f}` (`{lo_e['material_id']}`) to"
            f" `{hi_e['effusivity_800']:.0f} J/(m2*K*s^0.5)` (`{hi_e['material_id']}`),"
            f" a `{float(hi_e['effusivity_800']) / float(lo_e['effusivity_800']):.1f}x` thermal-"
            "flywheel contrast."
            if lo_e and hi_e
            else ""
        )
        sc_s = (
            f" Across all `{len(w69b)}` resolved kilns at Cone 10, steady loss density spans"
            f" `{lo_loss['loss_kW_per_m3']:.1f}` (`{lo_loss['kiln_id']}`) to"
            f" `{hi_loss['loss_kW_per_m3']:.1f} kW/m3` (`{hi_loss['kiln_id']}`)."
            if lo_loss and hi_loss
            else ""
        )
        doc.append(
            "65. **Refractory Effusivity Atlas & 27-Kiln Scorecard (`Wave 69`):** " + mat_s + sc_s
        )
    w70a_path = OUT_DIR / "wave70_cooldown_quartz_inversion.json"
    w70b_path = OUT_DIR / "wave70_70wave_atlas_summary.json"
    if w70a_path.exists() and w70b_path.exists():
        w70a: list[dict[str, Any]] = json.loads(w70a_path.read_text("utf-8"))
        w70b: dict[str, Any] = json.loads(w70b_path.read_text("utf-8"))
        ifb_s = next(
            (r for r in w70a if r["wall"] == "2.5in-ifb-k23" and abs(float(r["vent_ach"])) < 0.1),
            None,
        )
        den_s = next(
            (r for r in w70a if r["wall"] == "9.0in-dense" and abs(float(r["vent_ach"])) < 0.1),
            None,
        )
        den_v = next(
            (
                r
                for r in w70a
                if r["wall"] == "9.0in-dense" and abs(float(r["vent_ach"]) - 12.0) < 0.1
            ),
            None,
        )
        cool_s = (
            f"A `1.0 m3` `2.5 in` IFB K23 kiln sealed from `1285 C` cools at"
            f" `{ifb_s['rate_at_573C_C_h']:.0f} C/h` through `573 C` quartz inversion and"
            f" reaches `100 C` in `{ifb_s['time_to_100C_h']:.1f} h`, vs"
            f" `{den_s['rate_at_573C_C_h']:.0f} C/h` and `{den_s['time_to_100C_h']:.1f} h` on"
            f" `9.0 in` dense hardbrick (`{den_v['rate_at_573C_C_h']:.0f} C/h` if vented"
            f" `12 ACH`)."
            if ifb_s and den_s and den_v and ifb_s["time_to_100C_h"] and den_s["time_to_100C_h"]
            else ""
        )
        at_s = (
            f" 70-Wave corpus spans `{w70b['total_csv_files']}` CSVs,"
            f" `{w70b['total_plots']}` verified PNGs, `{w70b['total_csv_data_rows']:,}`"
            " solver rows, and `66` quantitative design rules."
        )
        doc.append(
            "66. **Kiln Cooldown, Quartz Inversion & 70-Wave Atlas (`Wave 70`):** " + cool_s + at_s
        )
    return doc


def _design_rules_71_plus() -> list[str]:
    doc: list[str] = []
    w71a_path = OUT_DIR / "wave71_groundhog_triad_sweeps.json"
    w71b_path = OUT_DIR / "wave71_round_electric_scaling.json"
    if w71a_path.exists() and w71b_path.exists():
        w71a: list[dict[str, Any]] = json.loads(w71a_path.read_text("utf-8"))
        w71b: list[dict[str, Any]] = json.loads(w71b_path.read_text("utf-8"))
        mh6 = next(
            (
                r
                for r in w71a
                if r["kiln_id"] == "meaders-groundhog"
                and r["sweep"] == "chimney_height"
                and abs(float(r["param_val"]) - 6.0) < 0.1
            ),
            None,
        )
        mh15 = next(
            (
                r
                for r in w71a
                if r["kiln_id"] == "meaders-groundhog"
                and r["sweep"] == "chimney_height"
                and abs(float(r["param_val"]) - 15.0) < 0.1
            ),
            None,
        )
        mh_b = next(
            (
                r
                for r in w71a
                if r["kiln_id"] == "meaders-groundhog" and r["label"] == "vault_7.0in_base"
            ),
            None,
        )
        mh_ifb = next(
            (
                r
                for r in w71a
                if r["kiln_id"] == "meaders-groundhog" and r["label"] == "vault_9.0in_ifb26"
            ),
            None,
        )
        s8 = next(
            (
                r
                for r in w71b
                if r["sweep"] == "sides_x_wall"
                and int(r["sides"]) == 8
                and abs(float(r["wall_in"]) - 3.0) < 0.1
            ),
            None,
        )
        s16 = next(
            (
                r
                for r in w71b
                if r["sweep"] == "sides_x_wall"
                and int(r["sides"]) == 16
                and abs(float(r["wall_in"]) - 3.0) < 0.1
            ),
            None,
        )
        lid45 = next(
            (r for r in w71b if r["sweep"] == "lid_vs_floor" and r["label"] == "lid4.5_flr3"),
            None,
        )
        flr45 = next(
            (r for r in w71b if r["sweep"] == "lid_vs_floor" and r["label"] == "lid3_flr4.5"),
            None,
        )
        gh_s = (
            f"Raising `meaders-groundhog`'s chimney `6 -> 15 ft` accelerates unthrottled"
            f" Cone 10 climb `{mh6['fire_time_h']:.1f} -> {mh15['fire_time_h']:.1f} h`"
            f" and cuts dry wood burn `{mh6['dry_wood_kg']:.0f} -> {mh15['dry_wood_kg']:.0f} kg`,"
            f" while converting the `7.0 in` dense vault to `9.0 in` IFB K-26 slashes steady"
            f" loss `{mh_b['steady_loss_kW']:.1f} -> {mh_ifb['steady_loss_kW']:.1f} kW` and dry"
            f" wood `{mh_b['dry_wood_kg']:.0f} -> {mh_ifb['dry_wood_kg']:.0f} kg`."
            if mh6 and mh15 and mh_b and mh_ifb
            else ""
        )
        re_s = (
            f" Expanding a `3.0 in` K-23 polygonal electric kiln from `8` to `16` sides"
            f" (`{s8['chamber_vol_ft3']:.1f} -> {s16['chamber_vol_ft3']:.1f} ft3`) drops"
            f" specific shell loss `{s8['loss_kW_per_m3']:.1f} ->"
            f" {s16['loss_kW_per_m3']:.1f} kW/m3`,"
            f" and thickening the top-facing lid (`4.5 in` lid: `{lid45['steady_loss_kW']:.2f} kW`)"
            " outperforms thickening the floor"
            f" (`4.5 in` floor: `{flr45['steady_loss_kW']:.2f} kW`)."
            if s8 and s16 and lid45 and flr45
            else ""
        )
        doc.append(
            "67. **Groundhog Triad & Polygonal Electric Scaling (`Wave 71`):** " + gh_s + re_s
        )
    w72a_path = OUT_DIR / "wave72_exterior_surface_and_rayleigh.json"
    w72r_path = OUT_DIR / "wave72_27kiln_rayleigh_audit.json"
    w72s_path = OUT_DIR / "wave72_schedule_vs_arrhenius.json"
    w72f_path = OUT_DIR / "wave72_archive_furniture_atlas.json"
    if w72a_path.exists() and w72r_path.exists() and w72s_path.exists() and w72f_path.exists():
        w72a: list[dict[str, Any]] = json.loads(w72a_path.read_text("utf-8"))
        w72r: list[dict[str, Any]] = json.loads(w72r_path.read_text("utf-8"))
        w72s: list[dict[str, Any]] = json.loads(w72s_path.read_text("utf-8"))
        w72f: list[dict[str, Any]] = json.loads(w72f_path.read_text("utf-8"))
        ss = next(
            (
                r
                for r in w72a
                if r["wall"] == "2.5in-ifb-k23"
                and r["orientation"] == "vertical"
                and abs(float(r["emissivity"]) - 0.20) < 0.02
            ),
            None,
        )
        br = next(
            (
                r
                for r in w72a
                if r["wall"] == "2.5in-ifb-k23"
                and r["orientation"] == "vertical"
                and abs(float(r["emissivity"]) - 0.93) < 0.02
            ),
            None,
        )
        tot_faces = sum(int(r["air_faces"]) for r in w72r)
        ok_faces = sum(int(r["in_range_faces"]) for r in w72r)
        wood_0 = next(
            (
                r
                for r in w72s
                if r["preset"] == "wood_slow_cone_10" and int(r["extra_hold_min"]) == 0
            ),
            None,
        )
        fast_0 = next(
            (
                r
                for r in w72s
                if r["preset"] == "fast_fire_cone_10" and int(r["extra_hold_min"]) == 0
            ),
            None,
        )
        nom_f = [
            r
            for r in w72f
            if r["mode"] == "archive_nominal" and float(r["total_thermal_load_kg"]) > 0.0
        ]
        surf_s = (
            f"Cladding `2.5 in` IFB K-23 in bright stainless (`eps=0.20` vs `0.93` brick) trims"
            f" heat loss `{br['heat_flux_W_m2']:.0f} -> {ss['heat_flux_W_m2']:.0f} W/m2`"
            f" while raising skin touch temp `{br['skin_C']:.0f} -> {ss['skin_C']:.0f} C`"
            f" (`{ok_faces}/{tot_faces}` air faces pass `rayleigh_in_range()` across `27` kilns)."
            if ss and br
            else ""
        )
        sch_s = (
            f" Under Orton Arrhenius integration, `wood_slow_cone_10` delivers"
            f" `{wood_0['arr_full_cone']:.2f}` cones (`+{wood_0['cool_heatwork_cones']:.2f}`"
            f" during slow cool, `{wood_0['drift_vs_controller']:+.2f}` vs rate-only)"
            f" vs `{fast_0['arr_full_cone']:.2f}` (`{fast_0['drift_vs_controller']:+.2f}`)"
            f" on `fast_fire_cone_10`; `{len(nom_f)}/"
            f"{len([r for r in w72f if r['mode'] == 'archive_nominal'])}`"
            " archive kilns support shelf layouts."
            if wood_0 and fast_0
            else ""
        )
        doc.append(
            "68. **Jacket Emissivity, Rayleigh Validity & Preset Heat-Work (`Wave 72`):** "
            + surf_s
            + sch_s
        )
    w73a_path = OUT_DIR / "wave73_fastfire_mouth_damper_map.json"
    w73b_path = OUT_DIR / "wave73_fastfire_log_replay.json"
    if w73a_path.exists() and w73b_path.exists():
        w73a: list[dict[str, Any]] = json.loads(w73a_path.read_text("utf-8"))
        w73b: list[dict[str, Any]] = json.loads(w73b_path.read_text("utf-8"))
        full_o = next(
            (
                r
                for r in w73a
                if r["kiln_id"] == "olsen-fast-fire"
                and abs(float(r["mouths_open"]) - 1.0) < 0.02
                and abs(float(r["damper_open"]) - 1.0) < 0.02
            ),
            None,
        )
        m30_o = next(
            (
                r
                for r in w73a
                if r["kiln_id"] == "olsen-fast-fire"
                and abs(float(r["mouths_open"]) - 0.30) < 0.02
                and abs(float(r["damper_open"]) - 1.0) < 0.02
            ),
            None,
        )
        d30_o = next(
            (
                r
                for r in w73a
                if r["kiln_id"] == "olsen-fast-fire"
                and abs(float(r["mouths_open"]) - 1.0) < 0.02
                and abs(float(r["damper_open"]) - 0.30) < 0.02
            ),
            None,
        )
        log_o = next(
            (r for r in w73b if r["kiln_id"] == "olsen-fast-fire" and r["mode"] == "logged_book"),
            None,
        )
        log_a = next(
            (
                r
                for r in w73b
                if r["kiln_id"] == "fast-fire-anderson" and r["mode"] == "logged_book"
            ),
            None,
        )
        ctl_s = (
            f"At Cone 10 (`1285 C`) on `olsen-fast-fire`, pinching mouths to `30%`"
            f" (`damper=100%`) cuts air `{full_o['air_kg_s']:.3f} -> {m30_o['air_kg_s']:.3f} kg/s`"
            f" (`kept={m30_o['kept_kW']:.1f} kW`) and blackbody mouth glow"
            f" `{full_o['mouths_glow_kW']:.1f} -> {m30_o['mouths_glow_kW']:.1f} kW` (`-70%`),"
            f" vs `{d30_o['air_kg_s']:.3f} kg/s` (`kept={d30_o['kept_kW']:.1f} kW`, full"
            f" `{d30_o['mouths_glow_kW']:.1f} kW` glow) when pinching only the damper to `30%`."
            if full_o and m30_o and d30_o
            else ""
        )
        log_s = (
            f" Replaying Olsen's printed firing logs consumes `{log_o['dry_wood_kg']:.1f} kg`"
            f" dry wood on sea-level `olsen-fast-fire` (`{log_o['fire_time_h']:.2f} h`,"
            f" mean air `{log_o['mean_air_share_pct']:.1f}%`) and `{log_a['dry_wood_kg']:.1f} kg`"
            f" on Aspen `fast-fire-anderson` (`8,600 ft`, `{log_a['fire_time_h']:.2f} h`,"
            f" mean air `{log_a['mean_air_share_pct']:.1f}%`)."
            if log_o and log_a
            else ""
        )
        doc.append(
            "69. **Fast-Fire Mouth vs Damper Control & Historical Logs (`Wave 73`):** "
            + ctl_s
            + log_s
        )
    w74a_path = OUT_DIR / "wave74_updraft_fleet_wall_and_burners.json"
    w74b_path = OUT_DIR / "wave74_updraft_backup_wall_samples.json"
    w74i_path = OUT_DIR / "wave74_castable_ingredients_atlas.json"
    if w74a_path.exists() and w74b_path.exists() and w74i_path.exists():
        w74a: list[dict[str, Any]] = json.loads(w74a_path.read_text("utf-8"))
        w74b: list[dict[str, Any]] = json.loads(w74b_path.read_text("utf-8"))
        w74i: list[dict[str, Any]] = json.loads(w74i_path.read_text("utf-8"))
        base10 = [r for r in w74a if r["sweep"] == "fleet_baseline"]
        lo_e = min(base10, key=lambda r: float(r["spec_MJ_kg_ware"])) if base10 else None
        hi_e = max(base10, key=lambda r: float(r["spec_MJ_kg_ware"])) if base10 else None
        kw_10 = next(
            (
                r
                for r in w74b
                if r["backup_material"] == "kaowool-blanket-8pcf" and r["cone_label"] == "Cone 10"
            ),
            None,
        )
        dn_10 = next(
            (
                r
                for r in w74b
                if r["backup_material"] == "firebrick-medium-duty-smithfield"
                and r["cone_label"] == "Cone 10"
            ),
            None,
        )
        pr_10 = next(
            (
                r
                for r in w74b
                if r["backup_material"] == "calcium-silicate-promasil-1100"
                and r["cone_label"] == "Cone 10"
            ),
            None,
        )
        ky = next((r for r in w74i if r["id"] == "kyanite"), None)
        fl_s = (
            f"Across all `{len(base10)}` resolved updraft kilns at Cone 10, specific energy spans"
            f" `{lo_e['spec_MJ_kg_ware']:.1f}` (`{lo_e['kiln_id']}`) to"
            f" `{hi_e['spec_MJ_kg_ware']:.1f} MJ/kg` ware (`{hi_e['kiln_id']}`)."
            if lo_e and hi_e
            else ""
        )
        ws_s = (
            f" On `olsen-50-patent`'s `4.5+2.5 in` composite wall, swapping dense backup"
            f" (`{dn_10['loss_W_m2']:.0f} W/m2`, `{dn_10['stored_MJ_m2']:.1f} MJ/m2`) to"
            f" `kaowool-blanket-8pcf` drops steady loss to `{kw_10['loss_W_m2']:.0f} W/m2`"
            f" and storage `{kw_10['stored_MJ_m2']:.1f} MJ/m2`"
            f" (`interface={kw_10['interface_C']:.0f} C`),"
            f" whereas `promasil-1100` retains `+{pr_10['interface_margin_C']:.0f} C` margin"
            f" (`interface={pr_10['interface_C']:.0f} C` vs `1050 C` limit)."
            if kw_10 and dn_10 and pr_10
            else ""
        )
        ing_s = (
            f" Among `{len(w74i)}` castable ingredients, raw `kyanite` expands"
            f" `+{ky['vol_expansion_pct']:.1f}%` on mullite conversion."
            if ky
            else ""
        )
        doc.append(
            "70. **Updraft Fleet Wall Storage, Backups & Castable Mixes (`Wave 74`):** "
            + fl_s
            + ws_s
            + ing_s
        )
    w75a_path = OUT_DIR / "wave75_crossdraft_fleet_sweeps.json"
    w75b_path = OUT_DIR / "wave75_catenary_codesign.json"
    if w75a_path.exists() and w75b_path.exists():
        w75a: list[dict[str, Any]] = json.loads(w75a_path.read_text("utf-8"))
        w75b: list[dict[str, Any]] = json.loads(w75b_path.read_text("utf-8"))
        bm_bare = next(
            (r for r in w75a if r["kiln_id"] == "bowen-mountain" and r["label"] == "air_1.10_bare"),
            None,
        )
        bm_fib = next(
            (
                r
                for r in w75a
                if r["kiln_id"] == "bowen-mountain" and r["label"] == "air_1.10_kaowool2"
            ),
            None,
        )
        cd_bare = next(
            (
                r
                for r in w75a
                if r["kiln_id"] == "chappell-domura" and r["label"] == "air_1.10_bare"
            ),
            None,
        )
        cd_fib = next(
            (
                r
                for r in w75a
                if r["kiln_id"] == "chappell-domura" and r["label"] == "air_1.10_kaowool2"
            ),
            None,
        )
        c_b0 = next(
            (r for r in w75b if r["sweep"] == "arch_backup" and abs(float(r["param_val"])) < 0.05),
            None,
        )
        c_b4 = next(
            (
                r
                for r in w75b
                if r["sweep"] == "arch_backup" and abs(float(r["param_val"]) - 4.0) < 0.05
            ),
            None,
        )
        c_h44 = next(
            (
                r
                for r in w75b
                if r["sweep"] == "arch_height" and abs(float(r["param_val"]) - 44.0) < 0.1
            ),
            None,
        )
        c_h64 = next(
            (
                r
                for r in w75b
                if r["sweep"] == "arch_height" and abs(float(r["param_val"]) - 64.0) < 0.1
            ),
            None,
        )
        cd_s = (
            f"Adding `2 in` Kaowool backup to dense salt-glaze crossdrafts cuts Cone 10 steady"
            f" loss `{bm_bare['steady_loss_kW']:.1f} -> {bm_fib['steady_loss_kW']:.1f} kW`"
            f" on `bowen-mountain` (`cold={bm_bare['wall_cold_C']:.0f} ->"
            f" {bm_fib['wall_cold_C']:.0f} C`) and `{cd_bare['steady_loss_kW']:.1f} ->"
            f" {cd_fib['steady_loss_kW']:.1f} kW` on `chappell-domura`"
            f" (`cold={cd_bare['wall_cold_C']:.0f} -> {cd_fib['wall_cold_C']:.0f} C`)."
            if bm_bare and bm_fib and cd_bare and cd_fib
            else ""
        )
        cat_s = (
            f" On `example-catenary-gas-kiln`, thickening arch Kaowool `0 -> 4 in` trims steady"
            f" loss `{c_b0['steady_loss_kW']:.1f} -> {c_b4['steady_loss_kW']:.1f} kW` and"
            f" exterior skin `{c_b0['max_skin_C']:.0f} -> {c_b4['max_skin_C']:.0f} C`,"
            f" while stretching arch height `44 -> 64 in` grows volume while keeping climb"
            f" `{c_h44['time_h']:.2f} -> {c_h64['time_h']:.2f} h`."
            if c_b0 and c_b4 and c_h44 and c_h64
            else ""
        )
        doc.append(
            "71. **Crossdraft Salt-Kiln Backup & Catenary Co-Design (`Wave 75`):** " + cd_s + cat_s
        )
    w76a_path = OUT_DIR / "wave76_fem25d_uniformity_sweeps.json"
    w76b_path = OUT_DIR / "wave76_studio_wall_buildups.json"
    if w76a_path.exists() and w76b_path.exists():
        w76a: list[dict[str, Any]] = json.loads(w76a_path.read_text("utf-8"))
        w76b: list[dict[str, Any]] = json.loads(w76b_path.read_text("utf-8"))
        cd01 = next(
            (
                r
                for r in w76a
                if r["kiln_id"] == "olsen-crossdraft-36"
                and r["sweep"] == "mass_flow"
                and abs(float(r["param_val"]) - 0.01) < 0.005
            ),
            None,
        )
        cd25 = next(
            (
                r
                for r in w76a
                if r["kiln_id"] == "olsen-crossdraft-36"
                and r["sweep"] == "mass_flow"
                and abs(float(r["param_val"]) - 0.25) < 0.01
            ),
            None,
        )
        bw0 = next(
            (
                r
                for r in w76a
                if r["sweep"] == "bag_wall_ratio" and abs(float(r["param_val"])) < 0.02
            ),
            None,
        )
        k23_s = next((r for r in w76b if r["wall"] == "2.5in K23"), None)
        k26_f = next((r for r in w76b if r["wall"] == "4.5in K26 + 2in Kaowool"), None)
        den_p = next((r for r in w76b if r["wall"] == "4.5in Dense + 2in Promasil"), None)
        el0 = next(
            (
                r
                for r in w76a
                if r["kiln_id"] == "example-electric-front-loader"
                and r["label"] == "glaze_cone_10_reduction"
            ),
            None,
        )
        fem_s = (
            f"2.5D Oseen-FEM shows higher gas circulation (`0.01 -> 0.25 kg/s`) tightens"
            f" `olsen-crossdraft-36` spatial spread `{cd01['delta_cone']:.2f} ->"
            f" {cd25['delta_cone']:.2f}` cones (vs `{el0['delta_cone']:.2f}` cones on electric,"
            f" `{bw0['delta_cone']:.2f}` on crossdraft across `0..85%` FEM bag-wall bounds)."
            if cd01 and cd25 and bw0 and el0
            else ""
        )
        wb_s = (
            f" Over a `10.5 h` Cone 10 firing + `24 h` sealed cool across `{len(w76b)}`"
            f" studio wall stacks, `4.5in K26 + 2in Kaowool` absorbs"
            f" `{k26_f['ramp_input_MJ_m2']:.1f} MJ/m2`"
            f" (`peak={k26_f['post_shutoff_peak_skin_C']:.0f} C`,"
            f" `soak={k26_f['skin_soak_rise_C']:+.0f} C`) vs"
            f" `{k23_s['ramp_input_MJ_m2']:.1f} MJ/m2`"
            f" on unbacked `2.5in K23` (`{k23_s['post_shutoff_peak_skin_C']:.0f} C`),"
            f" whereas `4.5in Dense + 2in Promasil` fails its `1050 C` backup rating"
            f" (`interface={den_p['interface_C']:.0f} C`,"
            f" margin `{den_p['interface_margin_C']:+.0f} C`)."
            if k23_s and k26_f and den_p
            else ""
        )
        doc.append(
            "72. **2.5D FEM Uniformity Levers & Studio Wall Stack Budgets (`Wave 76`):** "
            + fem_s
            + wb_s
        )
    w77a_path = OUT_DIR / "wave77_dome_geometry_and_lunes.json"
    w77b_path = OUT_DIR / "wave77_beehive_wall_banding.json"
    if w77a_path.exists() and w77b_path.exists():
        w77a: list[dict[str, Any]] = json.loads(w77a_path.read_text("utf-8"))
        w77b: list[dict[str, Any]] = json.loads(w77b_path.read_text("utf-8"))
        hem_h = next(
            (
                r
                for r in w77a
                if r["sweep"] == "rise_x_hoops"
                and r["hoops"] is True
                and abs(float(r["rise_over_span"]) - 0.50) < 0.02
            ),
            None,
        )
        flat_h = next(
            (
                r
                for r in w77a
                if r["sweep"] == "rise_x_hoops"
                and r["hoops"] is True
                and abs(float(r["rise_over_span"]) - 1.0 / 6.0) < 0.02
            ),
            None,
        )
        ob_f = next(
            (
                r
                for r in w77a
                if r["sweep"] == "overburden"
                and abs(float(r["rise_over_span"]) - 0.25) < 0.02
                and r["label"] == "2in_fiber"
            ),
            None,
        )
        ob_d = next(
            (
                r
                for r in w77a
                if r["sweep"] == "overburden"
                and abs(float(r["rise_over_span"]) - 0.25) < 0.02
                and r["label"] == "4.5in_dense"
            ),
            None,
        )
        b_sp = next(
            (
                r
                for r in w77b
                if abs(float(r["rise_m"]) - 0.60) < 0.02
                and abs(float(r["wall_thick_in"]) - 9.0) < 0.1
                and r["band_label"] == "band_springline"
                and r["crushing"] == "cold"
            ),
            None,
        )
        b_50 = next(
            (
                r
                for r in w77b
                if abs(float(r["rise_m"]) - 0.60) < 0.02
                and abs(float(r["wall_thick_in"]) - 9.0) < 0.1
                and r["band_label"] == "band_50pct"
                and r["crushing"] == "cold"
            ),
            None,
        )
        dm_s = (
            f"Spherical dome limit analysis gives exact minimum `t/R={hem_h['t_over_r_min']:.4f}`"
            f" on a hemisphere vs `{flat_h['t_over_r_min']:.4f}` on a shallow `1/6` saucer dome"
            f" (`h_min={hem_h['h_min_kN_m']:.2f}` vs `{flat_h['h_min_kN_m']:.2f} kN/m`); on a"
            f" `1/4`-rise `2.4 m` dome, `2 in` fiber adds `+{ob_f['thrust_increase_pct']:.1f}%`"
            f" thrust vs `+{ob_d['thrust_increase_pct']:.1f}%` for `4.5 in` dense brick."
            if hem_h and flat_h and ob_f and ob_d
            else ""
        )
        bh_s = (
            f" On a `2.4 m` beehive kiln (`1.5 m, 9 in` wall), springline banding holds the"
            f" dome with `{b_sp['min_band_kN_rad']:.2f} kN/rad` vs `{b_50['min_band_kN_rad']:.2f}`"
            f" at `50%` wall height (`4.5 in` walls collapse unbanded)."
            if b_sp and b_50 and b_sp["min_band_kN_rad"] and b_50["min_band_kN_rad"]
            else ""
        )
        doc.append(
            "73. **Spherical Kiln Domes & Beehive Wall Banding (`Wave 77`):** " + dm_s + bh_s
        )
    w78a_path = OUT_DIR / "wave78_kahler_forced_air_sweeps.json"
    w78b_path = OUT_DIR / "wave78_partial_shard_lid_sweeps.json"
    if w78a_path.exists() and w78b_path.exists():
        w78a: list[dict[str, Any]] = json.loads(w78a_path.read_text("utf-8"))
        w78b: list[dict[str, Any]] = json.loads(w78b_path.read_text("utf-8"))
        k_pr10 = next(
            (r for r in w78a if r["sweep"] == "fuel_x_rate" and r["label"] == "propane_10000"),
            None,
        )
        k_ng10 = next(
            (r for r in w78a if r["sweep"] == "fuel_x_rate" and r["label"] == "natural-gas_10000"),
            None,
        )
        k_base = next((r for r in w78a if r["label"] == "base_jm28_kaocrete"), None)
        k_ins = next((r for r in w78a if r["label"] == "jm28_insulated_blocks"), None)
        sh_80 = next(
            (
                r
                for r in w78b
                if r["sweep"] == "cover_x_void"
                and abs(float(r["temp_C"]) - 950.0) < 1.0
                and abs(float(r["cover_share"]) - 0.80) < 0.02
                and abs(float(r["void_fraction"]) - 0.25) < 0.02
            ),
            None,
        )
        sh_t1 = next(
            (
                r
                for r in w78b
                if r["sweep"] == "thickness"
                and abs(float(r["temp_C"]) - 950.0) < 1.0
                and abs(float(r["thick_in"]) - 1.0) < 0.05
            ),
            None,
        )
        sh_t8 = next(
            (
                r
                for r in w78b
                if r["sweep"] == "thickness"
                and abs(float(r["temp_C"]) - 950.0) < 1.0
                and abs(float(r["thick_in"]) - 8.0) < 0.05
            ),
            None,
        )
        ks_s = (
            f"At `10,000 BTU/hr/ft3` on forced-air `kahler-salt`, propane cuts Cone 10 burn"
            f" `{k_ng10['gross_MJ']:.0f} -> {k_pr10['gross_MJ']:.0f} MJ` vs natural gas,"
            f" while swapping dense `kaocrete-32-cm` port blocks to `ifb-jm28` trims port"
            f" loss `{k_base['port_block_kW']:.2f} -> {k_ins['port_block_kW']:.2f} kW`"
            f" (`{k_base['steady_loss_kW']:.2f} -> {k_ins['steady_loss_kW']:.2f} kW` total)."
            if k_pr10 and k_ng10 and k_base and k_ins
            else ""
        )
        sl_s = (
            f" Covering `80%` of a `2.0 m2, 950 C` open top with `3 in` ceramic shards"
            f" (`phi=0.25`) cuts roof heat loss `{sh_80['loss_reduction_pct']:.1f}%`"
            f" (`{sh_80['q_total_loss_kW']:.1f} kW`,"
            f" of which `{sh_80['exhaust_rad_share_pct']:.1f}%`"
            f" escapes through the `20%` exhaust slot), while thickening shards `1 -> 8 in`"
            f" saves only `{sh_t1['q_total_loss_kW'] - sh_t8['q_total_loss_kW']:.1f} kW`."
            if sh_80 and sh_t1 and sh_t8
            else ""
        )
        doc.append(
            "74. **Forced-Air Box Burners & Open-Top Shard Lids (`Wave 78`):** " + ks_s + sl_s
        )
    w79a_path = OUT_DIR / "wave79_box_electric_codesign.json"
    w79b_path = OUT_DIR / "wave79_bizen_climbing_hydraulics.json"
    w79c_path = OUT_DIR / "wave79_bizen_sensitivity.json"
    if w79a_path.exists() and w79b_path.exists() and w79c_path.exists():
        w79a: list[dict[str, Any]] = json.loads(w79a_path.read_text("utf-8"))
        w79b: list[dict[str, Any]] = json.loads(w79b_path.read_text("utf-8"))
        w79c: list[dict[str, Any]] = json.loads(w79c_path.read_text("utf-8"))
        fl_awgs = [
            r
            for r in w79a
            if r["sweep"] == "awg_window"
            and r["kiln_id"] == "example-electric-front-loader"
            and r["alloy"] == "kanthal-a1"
            and r["in_kanthal_window"]
        ]
        c45_240 = next(
            (
                r
                for r in w79a
                if r["sweep"] == "circuit_supply" and r["label"] == "240V_1ph_2s" and r["feasible"]
            ),
            None,
        )
        c45_480 = next(
            (
                r
                for r in w79a
                if r["sweep"] == "circuit_supply" and r["label"] == "480V_3ph_4s" and r["feasible"]
            ),
            None,
        )
        c45_b0 = next(
            (
                r
                for r in w79a
                if r["sweep"] == "backup_insulation"
                and r["kiln_id"] == "electric-car-45"
                and abs(float(r["param_val"])) < 0.05
            ),
            None,
        )
        c45_b2 = next(
            (
                r
                for r in w79a
                if r["sweep"] == "backup_insulation"
                and r["kiln_id"] == "electric-car-45"
                and abs(float(r["param_val"]) - 2.0) < 0.05
            ),
            None,
        )
        bz_rows = [r for r in w79b if r["kiln_id"] == "fujiwara-bizen"]
        bz_ch = sum(
            float(r["loss_share_pct"]) for r in bz_rows if r["bucket"] == "Chimney Flue & Outlet"
        )
        bz_fl = sum(
            float(r["loss_share_pct"])
            for r in bz_rows
            if r["bucket"] == "Partition & Himitsu Flues"
        )
        bz_h35 = next(
            (
                r
                for r in w79c
                if r["sweep"] == "chimney_height" and abs(float(r["param_val"]) - 35.0) < 0.1
            ),
            None,
        )
        bz_b12 = next(
            (
                r
                for r in w79c
                if r["sweep"] == "chimney_bore" and abs(float(r["param_val"]) - 12.0) < 0.1
            ),
            None,
        )
        bz_m5 = next(
            (
                r
                for r in w79c
                if r["sweep"] == "wood_moisture" and abs(float(r["param_val"]) - 5.0) < 0.2
            ),
            None,
        )
        bz_ov0 = next(
            (
                r
                for r in w79c
                if r["sweep"] == "overcoat_thick" and abs(float(r["param_val"])) < 0.05
            ),
            None,
        )
        bz_ov6 = next(
            (
                r
                for r in w79c
                if r["sweep"] == "overcoat_thick" and abs(float(r["param_val"]) - 6.0) < 0.05
            ),
            None,
        )
        fl_txt = (
            f"Kanthal A-1 on `example-electric-front-loader` satisfies both Krueger `<=17.5 W/in2`"
            f" and `2-4x` pitch across `AWG {min(int(r['param_val']) for r in fl_awgs)}-"
            f"{max(int(r['param_val']) for r in fl_awgs)}`"
            if fl_awgs
            else ""
        )
        c45_txt = (
            f", while moving `electric-car-45` from `240 V 1ph` (`{c45_240['breaker_a']} A`)"
            f" to `480 V 3ph (4s)` drops the NEC breaker to `{c45_480['breaker_a']} A` and `2 in`"
            f" Kaowool trims Cone 10 shell loss `{c45_b0['steady_loss_kW']:.1f} ->"
            f" {c45_b2['steady_loss_kW']:.1f} kW` (`{c45_b0['wall_cold_C']:.0f} ->"
            f" {c45_b2['wall_cold_C']:.0f} C` skin)."
            if c45_240 and c45_480 and c45_b0 and c45_b2
            else "."
        )
        bz_base = next(
            (
                r
                for r in w79c
                if r["sweep"] == "chimney_height" and abs(float(r["param_val"]) - 25.0) < 0.1
            ),
            None,
        )
        bz_txt = (
            f" On `fujiwara-bizen`, chimney+outlet drag consumes `{bz_ch:.1f}%`"
            f" of `{bz_rows[0]['total_lift_Pa']:.1f} Pa` draft (`{bz_fl:.1f}%` in"
            f" himitsu/partition flues); at default `16% MC` Cone 10 settled kept heat"
            f" `{bz_base['kept_kW']:.1f} kW` trails shell loss `{bz_base['steady_loss_kW']:.1f} kW`"
            f" (`{bz_base['thermal_surplus_kW']:+.1f} kW`), whereas drying pine to `5% MC`"
            f" (`{bz_m5['thermal_surplus_kW']:+.1f} kW`), raising stack height to `35 ft`"
            f" (`{bz_h35['thermal_surplus_kW']:+.1f} kW`), widening chimney bore to `12 in`"
            f" (`{bz_b12['thermal_surplus_kW']:+.1f} kW`), or thickening clay-straw overcoat"
            f" `0 -> 6 in` (`{bz_ov0['steady_loss_kW']:.1f} ->"
            f" {bz_ov6['steady_loss_kW']:.1f} kW` loss) swings Cone 10 positive."
            if bz_rows and bz_base and bz_h35 and bz_b12 and bz_m5 and bz_ov0 and bz_ov6
            else ""
        )
        doc.append(
            "75. **Box-Electric Coil/NEC Sizing & Multi-Chamber Wood Draft (`Wave 79`):** "
            + fl_txt
            + c45_txt
            + bz_txt
        )
    w80a_path = OUT_DIR / "wave80_stacked_stratification.json"
    w80b_path = OUT_DIR / "wave80_grate_and_cantera_mixing.json"
    w80g_path = OUT_DIR / "wave80_80wave_atlas_summary.json"
    if w80a_path.exists() and w80b_path.exists() and w80g_path.exists():
        w80a: list[dict[str, Any]] = json.loads(w80a_path.read_text("utf-8"))
        w80b: list[dict[str, Any]] = json.loads(w80b_path.read_text("utf-8"))
        w80g: dict[str, Any] = json.loads(w80g_path.read_text("utf-8"))
        ff_up = next(
            (
                r
                for r in w80a
                if r["kiln_id"] in ("fast-fire", "olsen-fast-fire")
                and r["flow_dir"] == "up"
                and int(r["levels"]) == 2
                and abs(float(r["ramp_C_h"]) - 60.0) < 1.0
            ),
            None,
        )
        k50_dn = next(
            (
                r
                for r in w80a
                if r["kiln_id"] == "olsen-kit-50"
                and r["flow_dir"] == "down"
                and int(r["levels"]) == 2
                and abs(float(r["ramp_C_h"]) - 60.0) < 1.0
            ),
            None,
        )
        mix_1500 = [
            abs(float(r["err_pct_net_heat"]))
            for r in w80b
            if r["study"] == "cantera_mixing"
            and abs(float(r["temp_C"]) - 1500.0) < 1.0
            and abs(float(r["lam"]) - 2.0) < 0.05
        ]
        gr_lo = next(
            (
                r
                for r in w80b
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
                for r in w80b
                if r["study"] == "coal_grate"
                and abs(float(r["rate_kg_m2h"]) - 200.0) < 0.5
                and abs(float(r["area_m2"]) - 0.50) < 0.02
                and abs(float(r["moisture"]) - 0.06) < 0.005
            ),
            None,
        )
        st_s = (
            f"Vertically stratified `stacked` IDA+Embree runs show 2-tier updraft"
            f" `{ff_up['kiln_id']}` finishes cool-at-top"
            f" (`deltaT={ff_up['end_spread_K']:+.1f} K`, `deltaCone={ff_up['delta_cone']:+.2f}`)"
            f" vs hot-top downdraft `olsen-kit-50`"
            f" (`deltaT={k50_dn['end_spread_K']:+.1f} K`, `deltaCone={k50_dn['delta_cone']:+.2f}`)."
            if ff_up and k50_dn
            else ""
        )
        mx_s = (
            f" Excess-air Cantera product mixing agrees with exact `lam=2.0, 1500 C` equilibrium"
            f" within `{max(mix_1500):.2f}%` net heat across NG/propane/wood/coal, while"
            f" Norsker/Gebhardt coal grates (`0.50 m2`, `6%` MC) span"
            f" `{gr_lo['gross_input_kW']:.0f}-{gr_hi['gross_input_kW']:.0f} kW` gross."
            if mix_1500 and gr_lo and gr_hi
            else ""
        )
        at_s = (
            f" 80-Wave grand corpus spans `{w80g['total_csv_files']}` CSVs,"
            f" `{w80g['total_plots']}` verified PNGs, `{w80g['total_csv_data_rows']:,}`"
            f" real-solver rows, and `{w80g['design_rules_count']}` quantitative design rules."
        )
        doc.append(
            "76. **Vertical Thermal Stratification, Grate/Mixing & 80-Wave Atlas (`Wave 80`):** "
            + st_s
            + mx_s
            + at_s
        )
    return doc


def _design_rules_81_plus() -> list[str]:
    doc: list[str] = []
    w81a_path = OUT_DIR / "wave81_updraft_car_codesign.json"
    w81b_path = OUT_DIR / "wave81_draft_roughness_band.json"
    if w81a_path.exists() and w81b_path.exists():
        w81a: list[dict[str, Any]] = json.loads(w81a_path.read_text("utf-8"))
        w81b: list[dict[str, Any]] = json.loads(w81b_path.read_text("utf-8"))
        o50_f5 = next(
            (
                r
                for r in w81a
                if r["kiln_id"] == "olsen-50-car"
                and r["sweep"] == "flue_length"
                and abs(float(r["param_val"]) - 5.0) < 0.1
            ),
            None,
        )
        o50_f7 = next(
            (
                r
                for r in w81a
                if r["kiln_id"] == "olsen-50-car"
                and r["sweep"] == "flue_length"
                and abs(float(r["param_val"]) - 7.25) < 0.1
            ),
            None,
        )
        kan_d = next(
            (
                r
                for r in w81a
                if r["kiln_id"] == "kaneko-car"
                and r["sweep"] == "backup_package"
                and r["label"] == "dense_2.5in"
            ),
            None,
        )
        kan_k = next(
            (
                r
                for r in w81a
                if r["kiln_id"] == "kaneko-car"
                and r["sweep"] == "backup_package"
                and r["label"] == "kaowool_2.5in"
            ),
            None,
        )
        kan_l14 = next(
            (
                r
                for r in w81a
                if r["kiln_id"] == "kaneko-car"
                and r["sweep"] == "air_ratio"
                and abs(float(r["param_val"]) - 1.40) < 0.02
            ),
            None,
        )
        kan_l10 = next(
            (
                r
                for r in w81a
                if r["kiln_id"] == "kaneko-car"
                and r["sweep"] == "air_ratio"
                and abs(float(r["param_val"]) - 1.00) < 0.02
            ),
            None,
        )
        car_s = (
            f"Widening `olsen-50-car`'s 4 exit flues `5 -> 7.25 in` shifts damper-open Cone 10"
            f" draft `{o50_f5['surplus_Pa']:+.2f} -> {o50_f7['surplus_Pa']:+.2f} Pa`"
            f" (`{o50_f5['carried_pct']:.1f}% -> {o50_f7['carried_pct']:.1f}%` carried fire);"
            f" on 500-ft3 `kaneko-car`, upgrading `2.5 in` backup from dense brick to `kaowool`"
            f" trims shell loss `{kan_d['steady_loss_kW']:.1f} -> {kan_k['steady_loss_kW']:.1f} kW`"
            f" (`{kan_d['specific_MJ_kg_ware']:.2f} -> {kan_k['specific_MJ_kg_ware']:.2f} MJ/kg`)"
            f" while running `40%` excess air (`lam=1.40` vs `1.00`) burns"
            f" `+{100.0 * (kan_l14['gross_MJ'] / kan_l10['gross_MJ'] - 1.0):.1f}%` more NG."
            if o50_f5 and o50_f7 and kan_d and kan_k and kan_l14 and kan_l10
            else ""
        )
        med_r = float(np.median([float(r["rough_only_pct"]) for r in w81b])) if w81b else 0.0
        med_t = float(np.median([float(r["total_band_pct"]) for r in w81b])) if w81b else 0.0
        top_b = max(w81b, key=lambda x: float(x["total_band_pct"])) if w81b else None
        dr_s = (
            f" Across `{len(w81b)}` archive natural-draft paths, brick roughness (`3.05 -> 0 mm`)"
            f" widens open-damper airflow by median `+{med_r:.1f}%` out of `+{med_t:.1f}%` total"
            f" fitting+roughness band (peaking at `+{top_b['total_band_pct']:.1f}%` on"
            f" `{top_b['kiln_id']}`)."
            if top_b
            else ""
        )
        doc.append(
            "77. **Updraft Car-Kiln Co-Design & Masonry Roughness Draft Band (`Wave 81`):** "
            + car_s
            + dr_s
        )
    w82a_path = OUT_DIR / "wave82_packing_economy_and_setting_bands.json"
    w82b_path = OUT_DIR / "wave82_chimney_shared_wall_and_aspect.json"
    if w82a_path.exists() and w82b_path.exists():
        w82a: list[dict[str, Any]] = json.loads(w82a_path.read_text("utf-8"))
        w82b: list[dict[str, Any]] = json.loads(w82b_path.read_text("utf-8"))
        ab = [r for r in w82a if r["study"] == "archive_band"]
        ps = [r for r in w82a if r["study"] == "packing_sweep"]
        med_mol = float(np.median([float(r["most_over_least"]) for r in ab])) if ab else 0.0
        med_fill = float(np.median([float(r["vol_fill_pct"]) for r in ab])) if ab else 0.0
        sk_025 = next(
            (
                r
                for r in ps
                if r["kiln_id"] == "skutt-km-1227-3" and abs(float(r["ware_mult"]) - 0.25) < 0.05
            ),
            None,
        )
        sk_150 = next(
            (
                r
                for r in ps
                if r["kiln_id"] == "skutt-km-1227-3" and abs(float(r["ware_mult"]) - 1.50) < 0.05
            ),
            None,
        )
        cd_025 = next(
            (
                r
                for r in ps
                if r["kiln_id"] == "olsen-crossdraft-36"
                and abs(float(r["ware_mult"]) - 0.25) < 0.05
            ),
            None,
        )
        cd_150 = next(
            (
                r
                for r in ps
                if r["kiln_id"] == "olsen-crossdraft-36"
                and abs(float(r["ware_mult"]) - 1.50) < 0.05
            ),
            None,
        )
        sh_d0 = next(
            (
                r
                for r in w82b
                if r["study"] == "shared_wall"
                and r["material"] == "firebrick-medium-duty-smithfield"
                and abs(float(r["wall_in"]) - 9.0) < 0.1
                and abs(float(r["shared_frac"])) < 0.05
            ),
            None,
        )
        sh_d1 = next(
            (
                r
                for r in w82b
                if r["study"] == "shared_wall"
                and r["material"] == "firebrick-medium-duty-smithfield"
                and abs(float(r["wall_in"]) - 9.0) < 0.1
                and abs(float(r["shared_frac"]) - 1.0) < 0.05
            ),
            None,
        )
        ar1 = next(
            (
                r
                for r in w82b
                if r["study"] == "aspect_ratio"
                and r["material"] == "ifb-k23"
                and abs(float(r["aspect_ratio"]) - 1.0) < 0.05
            ),
            None,
        )
        ar6 = next(
            (
                r
                for r in w82b
                if r["study"] == "aspect_ratio"
                and r["material"] == "ifb-k23"
                and abs(float(r["aspect_ratio"]) - 6.0) < 0.05
            ),
            None,
        )
        pk_s = (
            f"Across `{len(ab)}` archive kilns, setting load spans median `{med_mol:.2f}x`"
            f" (`most/least`, `{med_fill:.1f}%` chamber fill); firing at `0.25x` vs `1.50x` load"
            f" shifts specific Cone 10 energy `{sk_025['specific_MJ_kg_ware']:.1f} ->"
            f" {sk_150['specific_MJ_kg_ware']:.1f} MJ/kg` on `skutt-km-1227-3` and"
            f" `{cd_025['specific_MJ_kg_ware']:.1f} -> {cd_150['specific_MJ_kg_ware']:.1f} MJ/kg`"
            f" on `olsen-crossdraft-36`."
            if ab and sk_025 and sk_150 and cd_025 and cd_150
            else ""
        )
        ch_s = (
            f" Integrating one `9 in` dense stack wall with the kiln (`shared=100%` vs `0%`)"
            f" lifts settled top flue gas `{sh_d0['settled_top_C']:.0f} ->"
            f" {sh_d1['settled_top_C']:.0f} C` (`{sh_d0['warm15_lift_Pa']:.2f} ->"
            f" {sh_d1['warm15_lift_Pa']:.2f} Pa` 15-min lift), while flattening an `81 in2` K-23"
            f" flue from `1:1` square (`D_h={ar1['hydraulic_d_mm']:.0f} mm`) to `6:1` slot"
            f" (`{ar6['hydraulic_d_mm']:.0f} mm`) drops net draft `{ar1['net_draft_Pa']:.2f} ->"
            f" {ar6['net_draft_Pa']:.2f} Pa`."
            if sh_d0 and sh_d1 and ar1 and ar6
            else ""
        )
        doc.append(
            "78. **Packing Economy & Chimney Wall/Aspect Physics (`Wave 82`):** " + pk_s + ch_s
        )
    w83a_path = OUT_DIR / "wave83_archive_hardware_census.json"
    w83b_path = OUT_DIR / "wave83_coupled_hot_statics_profiles.json"
    if w83a_path.exists() and w83b_path.exists():
        w83a: list[dict[str, Any]] = json.loads(w83a_path.read_text("utf-8"))
        w83b: list[dict[str, Any]] = json.loads(w83b_path.read_text("utf-8"))
        thr_vals = [float(r["thrust_kN_m"]) for r in w83a if r["thrust_kN_m"] is not None]
        gas_lp = [r for r in w83a if r["cylinders_100lb"] is not None]
        elec_rows = [r for r in w83a if r["breaker_a"] is not None]
        med_thr = float(np.median(thr_vals)) if thr_vals else 0.0
        max_thr = max(thr_vals) if thr_vals else 0.0
        med_cyl = int(np.median([int(r["cylinders_100lb"]) for r in gas_lp])) if gas_lp else 0
        max_cyl = max([int(r["cylinders_100lb"]) for r in gas_lp], default=0)
        med_brk = int(np.median([int(r["breaker_a"]) for r in elec_rows])) if elec_rows else 0
        hw_s = (
            f"Across `{len(w83a)}` archive specs, restrained masonry thrusts span median"
            f" `{med_thr:.2f}` to max `{max_thr:.2f} kN/m` (`N={len(thr_vals)}`), while at"
            f" `40 F` cold propane kilns (`N={len(gas_lp)}`) need median `{med_cyl}` to max"
            f" `{max_cyl}` parallel `100-lb` cylinders and electric kilns (`N={len(elec_rows)}`)"
            f" require median `{med_brk} A` NEC breakers."
        )
        coupled = [r for r in w83b if r["roof_t_mean_C"] is not None]
        if coupled:
            med_tm = float(np.median([float(r["roof_t_mean_C"]) for r in coupled]))
            med_th = float(np.median([float(r["roof_t_hot_C"]) for r in coupled]))
            rescued = sum(
                1 for r in coupled if r["hot_stands_unif"] is False and r["hot_stands_prof"] is True
            )
            stand_ok = sum(1 for r in coupled if r["hot_stands_prof"] is True)
            prof_s = (
                f" Coupling 100 C/h IDA+Embree `hot_profiles` across `{len(coupled)}` vaulted/domed"
                f" kilns lowers median arch effective temp from hot-face `{med_th:.0f} C` to"
                f" thickness-weighted `{med_tm:.0f} C` (`{stand_ok}/{len(coupled)}` stand hot,"
                f" `{rescued}` rescued from uniform-hot crushing/growth failure)."
            )
        else:
            prof_s = ""
        doc.append(
            "79. **Archive Hardware Census & Coupled Hot-Statics Bridge (`Wave 83`):** "
            + hw_s
            + prof_s
        )
    return doc
