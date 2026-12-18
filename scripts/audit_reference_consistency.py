"""Cross-system consistency audit for reference kilns, resolved CAD models, and round-trips.

Runs read-only checks across:
1. All 52 ``design2`` reference kilns via ``design_spec_with_firing(resolve=True)``.
2. All ``schema: 3`` resolved CAD kilns in ``examples/resolved/`` (geometry, steady loss,
   firing climb, draft surplus, and cached OCCT metadata) vs ``RESOLVED_TO_DESIGN2``.
3. Six ``BuilderDraft`` round-trips (``draft_from_spec`` -> ``yaml_from_draft`` -> ``load_spec``).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import yaml

# Force headless Matplotlib before any module imports pyplot
os.environ.setdefault("MPLBACKEND", "Agg")


def _extract_geom_volume(geom: Any) -> float | None:
    for attr in ("volume", "chamber_volume", "total_volume", "interior_volume"):
        val = getattr(geom, attr, None)
        if isinstance(val, int | float) and not isinstance(val, bool):
            return float(val)
    if callable(getattr(geom, "volume", None)):
        try:
            v = geom.volume()
            if isinstance(v, int | float):
                return float(v)
        except Exception:
            return None
    chamber = getattr(geom, "chamber", None)
    if chamber is not None:
        val = getattr(chamber, "volume", None)
        if isinstance(val, int | float) and not isinstance(val, bool):
            return float(val)
    return None


def _audit_one_reference_kiln(kiln_id: str, yaml_path: str) -> dict[str, Any]:
    os.environ.setdefault("MPLBACKEND", "Agg")
    from kilndesigner.v2.report import design_spec_with_firing
    from kilndesigner.v2.spec import load_spec

    spec = load_spec(Path(yaml_path))
    t0 = time.perf_counter()
    error: str | None = None
    try:
        report, firing = design_spec_with_firing(
            spec,
            run_firing=True,
            resolve=True,
            n_rays=800,
        )
    except Exception as exc:
        return {
            "kiln_id": kiln_id,
            "name": spec.name,
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "error": f"{type(exc).__name__}: {exc}",
            "standing": None,
            "firing_completed": None,
            "reached_target": None,
            "used_fallback": False,
            "fallback_value": None,
            "benchmarks": [],
        }

    elapsed = round(time.perf_counter() - t0, 2)
    fallback_steps = [s for s in report.steps if s.name == "Transient firing fallback"]
    heat_nums = report.heat.numbers if report.heat is not None else {}
    peak_c = (
        round(float(heat_nums["peak_setting_temperature"]) - 273.15, 1)
        if "peak_setting_temperature" in heat_nums
        else None
    )
    target_c = (
        round(float(heat_nums["target_temperature"]) - 273.15, 1)
        if "target_temperature" in heat_nums
        else None
    )
    firing_hours = (
        round(float(firing.times[-1]) / 3600.0, 2)
        if firing is not None and len(firing.times) > 0
        else None
    )
    fuel_kg = round(float(firing.fuel_kg), 1) if firing is not None else None

    reached_target = (
        bool(firing.completed)
        and target_c is not None
        and peak_c is not None
        and peak_c >= target_c - 5.0
        if firing is not None
        else None
    )

    return {
        "kiln_id": kiln_id,
        "name": spec.name,
        "kind": report.heat.kind if report.heat is not None else None,
        "chambers": len(spec.chambers),
        "elapsed_s": elapsed,
        "error": error,
        "standing": report.statics.all_stand if report.statics is not None else None,
        "firing_completed": firing.completed if firing is not None else None,
        "reached_target": reached_target,
        "used_fallback": bool(fallback_steps),
        "fallback_value": fallback_steps[0].value if fallback_steps else None,
        "volume_m3": (round(float(heat_nums["volume"]), 3) if "volume" in heat_nums else None),
        "rated_input_kw": (
            round(float(heat_nums["rated_input_kw"]), 2) if "rated_input_kw" in heat_nums else None
        ),
        "target_temp_c": target_c,
        "peak_setting_c": peak_c,
        "firing_hours": firing_hours,
        "fuel_kg": fuel_kg,
        "benchmarks": list(report.benchmarks),
        "sensitivity": list(report.sensitivity),
    }


def _audit_one_resolved(model_id: str) -> dict[str, Any]:
    os.environ.setdefault("MPLBACKEND", "Agg")
    from kilndesigner.resolved.build import kind_of
    from kilndesigner.resolved.build import load as load_resolved
    from kilndesigner.resolved.surface import (
        RESOLVED_TO_DESIGN2,
        _disk_target,  # pyright: ignore[reportPrivateUsage]
        default_resolved_cache_dir,
        default_resolved_dir,
    )

    resolved_dir = default_resolved_dir()
    cache_dir = default_resolved_cache_dir(resolved_dir)
    path = resolved_dir / f"{model_id}.yaml"
    t0 = time.perf_counter()

    try:
        kiln = load_resolved(path)
        kind = kind_of(kiln)
        geom = kind.geometry(kiln)
        fire_res = kind.fire(kiln)
        loss_res = kind.loss(kiln, fire_res.target)
        draft_pa = float(kind.draft(kiln, fire_res.target)) if kind.draft is not None else None
    except Exception as exc:
        return {
            "model_id": model_id,
            "design2_id": RESOLVED_TO_DESIGN2.get(model_id),
            "elapsed_s": round(time.perf_counter() - t0, 2),
            "error": f"{type(exc).__name__}: {exc}",
        }

    cached_detail: dict[str, Any] | None = None
    disk_file = _disk_target(path, "detail.json", resolved_dir, cache_dir)
    if disk_file is not None and disk_file.is_file():
        cached_detail = json.loads(disk_file.read_text(encoding="utf-8"))

    vol = _extract_geom_volume(geom)
    t_end_s = float(fire_res.points[-1].time) if fire_res.points else 0.0
    end_c = float(fire_res.points[-1].chamber) - 273.15 if fire_res.points else None
    return {
        "model_id": model_id,
        "name": str(getattr(kiln, "name", model_id)),
        "kind": str(getattr(kiln, "kind", "")),
        "design2_id": RESOLVED_TO_DESIGN2.get(model_id),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "error": None,
        "geom_volume_m3": round(vol, 3) if vol is not None else None,
        "power_kw": round(float(fire_res.power) / 1000.0, 2),
        "steady_loss_kw": round(float(loss_res.total) / 1000.0, 2),
        "target_temp_c": round(float(fire_res.target) - 273.15, 1),
        "end_temp_c": round(end_c, 1) if end_c is not None else None,
        "reached": bool(fire_res.reached),
        "firing_hours": round(t_end_s / 3600.0, 2),
        "draft_surplus_pa": round(draft_pa, 2) if draft_pa is not None else None,
        "cached_part_count": (cached_detail.get("part_count") if cached_detail else None),
        "cached_solid_volume_m3": (cached_detail.get("total_volume_m3") if cached_detail else None),
    }


def _audit_builder_roundtrips(kiln_ids: tuple[str, ...]) -> list[dict[str, Any]]:
    from kilndesigner.v2.bom import bom_from_spec
    from kilndesigner.v2.builder import draft_from_spec, yaml_from_draft
    from kilndesigner.v2.geometry import geometry_preview_from_spec
    from kilndesigner.v2.report import heat_report_from_spec
    from kilndesigner.v2.resolve import resolve_spec
    from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec
    from kilndesigner.v2.statics.from_spec import statics_from_spec

    rows: list[dict[str, Any]] = []
    for kid in kiln_ids:
        src_path = DEFAULT_DESIGN2_DIR / f"{kid}.yaml"
        spec0 = resolve_spec(load_spec(src_path)).spec
        try:
            draft = draft_from_spec(spec0)
            yaml_text = yaml_from_draft(draft)
            with tempfile.TemporaryDirectory() as tmp:
                tmp_yaml = Path(tmp) / f"{kid}.builder.yaml"
                tmp_yaml.write_text(yaml_text, encoding="utf-8")
                spec1 = resolve_spec(load_spec(tmp_yaml)).spec

            geom0 = geometry_preview_from_spec(spec0)
            geom1 = geometry_preview_from_spec(spec1)
            st0 = statics_from_spec(spec0, allow_flat_roof=True)
            st1 = statics_from_spec(spec1, allow_flat_roof=True)
            hr0 = heat_report_from_spec(spec0)
            hr1 = heat_report_from_spec(spec1)
            bom0 = bom_from_spec(spec0)
            bom1 = bom_from_spec(spec1)

            def _pct_diff(a: float | None, b: float | None) -> float | None:
                if a is None or b is None or abs(a) <= 1e-12:
                    return None
                return round((b - a) / abs(a) * 100.0, 1)

            vol0 = hr0.numbers.get("volume")
            vol1 = hr1.numbers.get("volume")
            tgt0 = hr0.numbers.get("target_temperature")
            tgt1 = hr1.numbers.get("target_temperature")
            kw0 = hr0.numbers.get("rated_input_kw")
            kw1 = hr1.numbers.get("rated_input_kw")
            dropped: list[str] = []
            if len(spec0.chambers) != len(spec1.chambers):
                dropped.append(f"chambers:{len(spec0.chambers)}->{len(spec1.chambers)}")
            if len(spec0.bag_walls) > len(spec1.bag_walls):
                dropped.append(f"bag_walls:{len(spec0.bag_walls)}->{len(spec1.bag_walls)}")
            if len(spec0.restraints) > len(spec1.restraints):
                dropped.append(f"restraints:{len(spec0.restraints)}->{len(spec1.restraints)}")
            if len(spec0.openings) > len(spec1.openings):
                dropped.append(f"openings:{len(spec0.openings)}->{len(spec1.openings)}")
            if spec0.climb is not None and spec1.climb is None:
                dropped.append("climb_slope")
            if spec0.roofs and spec1.roofs and spec0.roofs[0].form != spec1.roofs[0].form:
                dropped.append(f"roof:{spec0.roofs[0].form}->{spec1.roofs[0].form}")

            rows.append(
                {
                    "kiln_id": kid,
                    "error": None,
                    "stand_orig": st0.all_stand,
                    "stand_roundtrip": st1.all_stand,
                    "vol_orig_m3": round(float(vol0), 3) if vol0 is not None else None,
                    "vol_rt_m3": round(float(vol1), 3) if vol1 is not None else None,
                    "vol_delta_pct": _pct_diff(vol0, vol1),
                    "geom_chambers_orig": len(geom0.chambers),
                    "geom_chambers_rt": len(geom1.chambers),
                    "target_c_orig": round(float(tgt0) - 273.15, 1) if tgt0 else None,
                    "target_c_rt": round(float(tgt1) - 273.15, 1) if tgt1 else None,
                    "kw_orig": round(float(kw0), 2) if kw0 is not None else None,
                    "kw_rt": round(float(kw1), 2) if kw1 is not None else None,
                    "kw_delta_pct": _pct_diff(kw0, kw1),
                    "bom_vol_orig_m3": round(bom0.total_volume_m3, 3),
                    "bom_vol_rt_m3": round(bom1.total_volume_m3, 3),
                    "bom_vol_delta_pct": _pct_diff(bom0.total_volume_m3, bom1.total_volume_m3),
                    "dropped_features": dropped,
                }
            )
        except Exception as exc:
            rows.append(
                {
                    "kiln_id": kid,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return rows


def _cross_compare_resolved_v2(
    v2_by_id: dict[str, dict[str, Any]],
    resolved_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    for row in resolved_rows:
        d2 = row.get("design2_id")
        if not d2 or d2 not in v2_by_id or row.get("error"):
            continue
        v2 = v2_by_id[d2]
        if v2.get("error"):
            continue

        def _delta(r_val: float | None, v_val: float | None) -> float | None:
            if r_val is None or v_val is None or abs(v_val) <= 1e-12:
                return None
            return round((r_val - v_val) / abs(v_val) * 100.0, 1)

        pairs.append(
            {
                "resolved_id": row["model_id"],
                "design2_id": d2,
                "resolved_kind": row["kind"],
                "res_hours": row.get("firing_hours"),
                "v2_hours": v2.get("firing_hours"),
                "hours_delta_pct": _delta(row.get("firing_hours"), v2.get("firing_hours")),
                "res_kw": row.get("power_kw"),
                "v2_kw": v2.get("rated_input_kw"),
                "kw_delta_pct": _delta(row.get("power_kw"), v2.get("rated_input_kw")),
                "res_vol_m3": row.get("geom_volume_m3"),
                "v2_vol_m3": v2.get("volume_m3"),
                "vol_delta_pct": _delta(row.get("geom_volume_m3"), v2.get("volume_m3")),
            }
        )
    return pairs


def _render_markdown(payload: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# Reference Kiln Internal Consistency Audit")
    lines.append("")
    lines.append(
        "Generated by `scripts/audit_reference_consistency.py` across the frozen 52 `design2` "
        "reference kilns (`v2` resolved physics without reference-time peeking), the `schema: 3` "
        "resolved CAD catalog (`kilndesigner.resolved`), and 6 `BuilderDraft` round-trips."
    )
    lines.append("")

    # 1. Summary across 52 reference kilns
    ref_rows: list[dict[str, Any]] = payload["v2_reference_kilns"]
    n_ref = len(ref_rows)
    n_err = sum(1 for r in ref_rows if r.get("error"))
    n_stand = sum(1 for r in ref_rows if r.get("standing") is True)
    n_complete = sum(1 for r in ref_rows if r.get("firing_completed") is True)
    n_reached = sum(1 for r in ref_rows if r.get("reached_target") is True)
    n_fb = sum(1 for r in ref_rows if r.get("used_fallback"))

    lines.append("## 1. V2 Reference Kiln Benchmark Summary (52 Kilns)")
    lines.append("")
    lines.append(f"- Kilns evaluated: **{n_ref}** (errors: **{n_err}**)")
    lines.append(f"- Masonry standing (`all_stand`): **{n_stand}/{n_ref}**")
    lines.append(f"- DAE solver completed cleanly: **{n_complete}/{n_ref}**")
    lines.append(
        f"- Reached target temperature (within 5 °C before 48 h cap): **{n_reached}/{n_ref}**"
    )
    lines.append(
        f"- Needed stoker/schedule fallback (`Transient firing fallback`): **{n_fb}/{n_ref}**"
    )
    lines.append("")

    # Tally per metric
    metric_counts: dict[str, dict[str, int]] = {}
    worst: list[dict[str, Any]] = []
    for r in ref_rows:
        for bm in r.get("benchmarks", []):
            m = str(bm["metric"])
            st = str(bm["status"])
            bucket = metric_counts.setdefault(
                m, {"match": 0, "near": 0, "mismatch": 0, "lower_bound_ok": 0, "not_run": 0}
            )
            bucket[st] = bucket.get(st, 0) + 1
            dp = bm.get("delta_pct")
            if m != "standing" and dp is not None and abs(float(dp)) > 0.0:
                worst.append(
                    {
                        "kiln_id": r["kiln_id"],
                        "metric": m,
                        "printed": (
                            f"{bm['printed_lo']}"
                            if bm["printed_lo"] == bm["printed_hi"]
                            else f"{bm['printed_lo']}–{bm['printed_hi']}"
                        ),
                        "predicted": bm["predicted"],
                        "unit": bm["unit"],
                        "delta_pct": float(dp),
                        "status": st,
                        "used_fallback": r.get("used_fallback", False),
                    }
                )

    lines.append("| Metric | Match | Near | Mismatch | Not Run | Total |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for m, c in sorted(metric_counts.items()):
        tot = sum(c.values())
        lines.append(
            f"| `{m}` | {c['match']} | {c['near']} | {c['mismatch']} | {c['not_run']} | {tot} |"
        )
    lines.append("")

    worst.sort(key=lambda item: abs(item["delta_pct"]), reverse=True)
    lines.append("### Worst Quantitative Discrepancies (Top 30 by |delta_%|)")
    lines.append("")
    lines.append("| Kiln | Metric | Printed | Predicted | Unit | Delta (%) | Status | Fallback |")
    lines.append("| --- | --- | ---: | ---: | --- | ---: | --- | --- |")
    for item in worst[:30]:
        fb_flag = "yes" if item["used_fallback"] else "no"
        lines.append(
            f"| `{item['kiln_id']}` | `{item['metric']}` | {item['printed']} | "
            f"{item['predicted']} | {item['unit']} | {item['delta_pct']:+.1f}% | "
            f"{item['status']} | {fb_flag} |"
        )
    lines.append("")

    stalled = [
        r for r in ref_rows if r.get("firing_completed") is True and not r.get("reached_target")
    ]
    if stalled:
        lines.append("### Kilns Plateauing Below Target at 48 h Horizon")
        lines.append("")
        lines.append("| Kiln | Kind | Target (°C) | Peak Setting (°C) | Power (kW) | Firing (h) |")
        lines.append("| --- | --- | ---: | ---: | ---: | ---: |")
        for r in stalled:
            lines.append(
                f"| `{r['kiln_id']}` | {r.get('kind')} | {r.get('target_temp_c')} | "
                f"{r.get('peak_setting_c')} | {r.get('rated_input_kw')} | {r.get('firing_hours')} |"
            )
        lines.append("")

    if n_fb:
        lines.append("### Kilns Using Stoker/Schedule Firing Fallback")
        lines.append("")
        lines.append("| Kiln | Kind | Fallback | Peak (°C) | Firing (h) |")
        lines.append("| --- | --- | --- | ---: | ---: |")
        for r in ref_rows:
            if r.get("used_fallback"):
                lines.append(
                    f"| `{r['kiln_id']}` | {r.get('kind')} | {r.get('fallback_value')} | "
                    f"{r.get('peak_setting_c')} | {r.get('firing_hours')} |"
                )
        lines.append("")

    lines.append("### Slowest Kilns (Top 10 by elapsed_s)")
    lines.append("")
    lines.append("| Kiln | Kind | Elapsed (s) | Chambers | Fallback | Error |")
    lines.append("| --- | --- | ---: | ---: | --- | --- |")
    for r in sorted(ref_rows, key=lambda x: float(x.get("elapsed_s") or 0.0), reverse=True)[:10]:
        fb_flag = "yes" if r.get("used_fallback") else "no"
        err_s = r.get("error") or "—"
        lines.append(
            f"| `{r['kiln_id']}` | {r.get('kind')} | {r.get('elapsed_s')} | "
            f"{r.get('chambers', '—')} | {fb_flag} | {err_s} |"
        )
    lines.append("")

    # 2. Resolved CAD models & cross-engine parity
    res_rows: list[dict[str, Any]] = payload["resolved_models"]
    res_err = [r for r in res_rows if r.get("error")]
    lines.append(
        f"## 2. Resolved `schema: 3` CAD Models ({len(res_rows)} models, {len(res_err)} errors)"
    )
    lines.append("")
    if res_err:
        lines.append("### Resolved Load/Heat Errors")
        lines.append("")
        for r in res_err:
            lines.append(f"- `{r['model_id']}`: `{r['error']}`")
        lines.append("")

    pairs: list[dict[str, Any]] = payload["resolved_vs_v2"]
    lines.append(f"### Resolved vs V2 Reference Cross-Comparison ({len(pairs)} mapped pairs)")
    lines.append("")
    lines.append(
        "| Resolved Model | V2 Kiln | Kind | Res (h) | V2 (h) | Δh (%) | Res (kW) | "
        "V2 (kW) | ΔkW (%) |"
    )
    lines.append("| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for p in pairs:
        dh = f"{p['hours_delta_pct']:+.1f}%" if p["hours_delta_pct"] is not None else "—"
        dkw = f"{p['kw_delta_pct']:+.1f}%" if p["kw_delta_pct"] is not None else "—"
        lines.append(
            f"| `{p['resolved_id']}` | `{p['design2_id']}` | {p['resolved_kind']} | "
            f"{p['res_hours']} | {p['v2_hours']} | {dh} | "
            f"{p['res_kw']} | {p['v2_kw']} | {dkw} |"
        )
    lines.append("")

    # 3. BuilderDraft round-trips
    rt_rows: list[dict[str, Any]] = payload["builder_roundtrips"]
    lines.append("## 3. BuilderDraft Round-Trip Consistency (6 Representative Kilns)")
    lines.append("")
    lines.append(
        "| Kiln | Stand (Orig -> RT) | Vol Orig (m³) | Vol RT (m³) | ΔVol (%) | "
        "kW Orig -> RT | BOM ΔVol (%) | Dropped / Simplified Features |"
    )
    lines.append("| --- | --- | ---: | ---: | ---: | --- | ---: | --- |")
    for r in rt_rows:
        if r.get("error"):
            lines.append(f"| `{r['kiln_id']}` | ERROR | — | — | — | — | — | `{r['error']}` |")
            continue
        dv = f"{r['vol_delta_pct']:+.1f}%" if r["vol_delta_pct"] is not None else "—"
        db = f"{r['bom_vol_delta_pct']:+.1f}%" if r["bom_vol_delta_pct"] is not None else "—"
        drops = ", ".join(r["dropped_features"]) if r["dropped_features"] else "none"
        lines.append(
            f"| `{r['kiln_id']}` | {r['stand_orig']} -> {r['stand_roundtrip']} | "
            f"{r['vol_orig_m3']} | {r['vol_rt_m3']} | {dv} | "
            f"{r['kw_orig']} -> {r['kw_rt']} | {db} | {drops} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--md", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args(argv)

    from kilndesigner.resolved.surface import default_resolved_dir
    from kilndesigner.v2.reference_data import reference_kiln_ids
    from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR

    t_start = time.perf_counter()
    ref_ids = sorted(reference_kiln_ids())
    ref_id_set = set(ref_ids)
    ref_paths: dict[str, str] = {}
    for p in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml")):
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("mode") != "reference":
            continue
        ref_meta = raw.get("reference")
        if isinstance(ref_meta, dict):
            kid = ref_meta.get("kiln")
            if isinstance(kid, str) and kid in ref_id_set:
                ref_paths[kid] = str(p)

    resolved_ids = sorted(p.stem for p in default_resolved_dir().glob("*.yaml"))
    builder_kilns = (
        "example-round-electric",
        "kahler-salt",
        "olsen-kit-24",
        "olsen-crossdraft-36",
        "groundhog-basic",
        "bidai",
    )

    v2_rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        v2_futs = {
            pool.submit(_audit_one_reference_kiln, kid, ref_paths[kid]): kid for kid in ref_ids
        }
        for i, fut in enumerate(as_completed(v2_futs), start=1):
            row = fut.result()
            v2_rows.append(row)
            print(
                f"[v2 {i}/{len(ref_ids)}] {row['kiln_id']} ({row['elapsed_s']:.1f}s) "
                f"stand={row.get('standing')} fb={row.get('used_fallback')} err={row.get('error')}",
                flush=True,
            )

        res_rows_raw: list[dict[str, Any]] = []
        res_futs = {pool.submit(_audit_one_resolved, mid): mid for mid in resolved_ids}
        for i, fut in enumerate(as_completed(res_futs), start=1):
            row = fut.result()
            res_rows_raw.append(row)
            print(
                f"[resolved {i}/{len(resolved_ids)}] {row['model_id']} "
                f"({row['elapsed_s']:.1f}s) err={row.get('error')}",
                flush=True,
            )

    v2_rows.sort(key=lambda r: r["kiln_id"])
    resolved_rows = sorted(res_rows_raw, key=lambda r: r["model_id"])
    v2_by_id = {r["kiln_id"]: r for r in v2_rows}
    pairs = _cross_compare_resolved_v2(v2_by_id, resolved_rows)
    rt_rows = _audit_builder_roundtrips(builder_kilns)
    print(f"[builder] completed {len(rt_rows)} round-trips", flush=True)

    payload = {
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "v2_reference_kilns": v2_rows,
        "resolved_models": resolved_rows,
        "resolved_vs_v2": pairs,
        "builder_roundtrips": rt_rows,
    }
    md_text = _render_markdown(payload)
    args.md.parent.mkdir(parents=True, exist_ok=True)
    args.md.write_text(md_text, encoding="utf-8")
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(
        f"Audit completed in {payload['elapsed_s']}s: "
        f"{len(v2_rows)} v2 kilns, {len(resolved_rows)} resolved models, "
        f"{len(pairs)} cross-pairs, {len(rt_rows)} builder roundtrips"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
