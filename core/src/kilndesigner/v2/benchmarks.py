"""Reference-kiln printed-fact benchmark comparison (``PrintedBenchmark`` scorecard)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from kilndesigner.v2.reference_data import (
    fact_span,
    facts_for,
    kiln_entry,
    printed_burner_inputs,
)
from kilndesigner.v2.spec import KilnSpec

if TYPE_CHECKING:
    from kilndesigner.v2.heat import firing as fi
    from kilndesigner.v2.report import V2Report

BenchmarkStatus = Literal["match", "near", "mismatch", "lower_bound_ok", "not_run"]


@dataclass(frozen=True)
class PrintedBenchmark:
    """Comparison of one predicted quantity against a printed book/manual benchmark."""

    metric: str
    label: str
    printed_lo: float
    printed_hi: float
    unit: str
    predicted: float | None
    status: BenchmarkStatus
    citation: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "label": self.label,
            "printed_lo": self.printed_lo,
            "printed_hi": self.printed_hi,
            "unit": self.unit,
            "predicted": self.predicted,
            "status": self.status,
            "citation": self.citation,
            "note": self.note,
        }


def _classify_band(
    pred: float | None,
    lo: float,
    hi: float,
    *,
    near_rel: float = 0.25,
    lower_bound_only: bool = False,
) -> BenchmarkStatus:
    if pred is None:
        return "not_run"
    if lo <= pred <= hi:
        return "match"
    if lower_bound_only:
        return "lower_bound_ok" if pred <= hi * 1.15 else "near" if pred <= hi * 1.4 else "mismatch"
    span_lo = lo * (1.0 - near_rel)
    span_hi = hi * (1.0 + near_rel)
    if span_lo <= pred <= span_hi:
        return "near"
    return "mismatch"


def _fact_citation(fact: dict[str, Any], default_src: str) -> str:
    page = fact.get("page")
    src = fact.get("source") or default_src
    if page:
        return f"{src} ({page})"
    return str(src)


def evaluate_benchmarks(
    spec: KilnSpec,
    report: V2Report,
    firing: fi.Firing | None = None,
) -> tuple[PrintedBenchmark, ...]:
    """Compare solved ``report`` and ``firing`` against printed reference facts for ``spec.id``."""
    entry = kiln_entry(spec.id)
    if entry is None:
        return ()
    book = str(entry.get("book") or entry.get("reference") or spec.id)
    benchmarks: list[PrintedBenchmark] = []

    # 1. Structural standing benchmark (built & fired kilns stand in practice)
    all_stand = report.statics.all_stand if report.statics is not None else None
    missing_reason = report.statics.missing if report.statics is not None else ()
    note_txt = (
        "Built and fired reference kiln stands cold and hot"
        if all_stand
        else (
            missing_reason[0].reason
            if missing_reason
            else "Unresolved or failing equilibrium check"
        )
    )
    benchmarks.append(
        PrintedBenchmark(
            metric="standing",
            label="Masonry Equilibrium",
            printed_lo=1.0,
            printed_hi=1.0,
            unit="stand",
            predicted=1.0 if all_stand else (0.0 if all_stand is False else None),
            status="match" if all_stand else ("not_run" if all_stand is None else "mismatch"),
            citation=book,
            note=note_txt,
        )
    )

    heat_nums = report.heat.numbers if report.heat is not None else {}

    # 2. Chamber volume comparison (if printed in reference facts)
    pred_vol = heat_nums.get("volume")
    for fact in (*facts_for(spec.id, "chamber"), *facts_for(spec.id, "chambers")):
        what = str(fact.get("what", "")).lower()
        if "volume" in what or "capacity" in what:
            span = fact_span(fact, "m**3")
            if span is not None:
                lo, hi = span
                benchmarks.append(
                    PrintedBenchmark(
                        metric="chamber_volume_m3",
                        label="Chamber Volume",
                        printed_lo=round(lo, 3),
                        printed_hi=round(hi, 3),
                        unit="m³",
                        predicted=round(pred_vol, 3) if pred_vol is not None else None,
                        status=_classify_band(pred_vol, lo, hi, near_rel=0.20),
                        citation=_fact_citation(fact, book),
                    )
                )
                break

    # 3. Burner / electric input comparison (when printed)
    pred_kw = heat_nums.get("rated_input_kw")
    burner_inputs = printed_burner_inputs(spec.id)
    if burner_inputs:
        watts, note = burner_inputs[0]
        kw_val = watts / 1000.0
        benchmarks.append(
            PrintedBenchmark(
                metric="rated_input_kw",
                label="Heat Input Rating",
                printed_lo=round(kw_val, 2),
                printed_hi=round(kw_val, 2),
                unit="kW",
                predicted=round(pred_kw, 2) if pred_kw is not None else None,
                status=_classify_band(pred_kw, kw_val, kw_val, near_rel=0.25),
                citation=f"{book} ({note})",
            )
        )
    else:
        for fact in (*facts_for(spec.id, "heat"), *facts_for(spec.id, "burners")):
            span = fact_span(fact, "kW")
            if span is not None:
                lo, hi = span
                benchmarks.append(
                    PrintedBenchmark(
                        metric="rated_input_kw",
                        label="Heat Input Rating",
                        printed_lo=round(lo, 2),
                        printed_hi=round(hi, 2),
                        unit="kW",
                        predicted=round(pred_kw, 2) if pred_kw is not None else None,
                        status=_classify_band(pred_kw, lo, hi, near_rel=0.25),
                        citation=_fact_citation(fact, book),
                    )
                )
                break

    # 4. Target temperature comparison
    t_k = heat_nums.get("target_temperature")
    pred_tgt_c = (t_k - 273.15) if t_k is not None else None
    for fact in (*facts_for(spec.id, "heat"), *facts_for(spec.id, "firings")):
        what = str(fact.get("what", "")).lower()
        if any(k in what for k in ("temperature", "peak", "soak")):
            span = fact_span(fact, "degC")
            if span is not None:
                lo, hi = span
                benchmarks.append(
                    PrintedBenchmark(
                        metric="target_temp_c",
                        label="Peak Firing Temperature",
                        printed_lo=round(lo, 1),
                        printed_hi=round(hi, 1),
                        unit="°C",
                        predicted=round(pred_tgt_c, 1) if pred_tgt_c is not None else None,
                        status=_classify_band(pred_tgt_c, lo, hi, near_rel=0.05),
                        citation=_fact_citation(fact, book),
                    )
                )
                break

    # 5. Firing duration comparison (lower bound ok on MaxFire wood/fast firings)
    pred_hours = (
        float(firing.times[-1]) / 3600.0 if (firing is not None and len(firing.times) > 0) else None
    )
    for fact in (*facts_for(spec.id, "heat"), *facts_for(spec.id, "firings")):
        what = str(fact.get("what", "")).lower()
        if any(k in what for k in ("firing_time", "time", "duration", "hours")):
            span = fact_span(fact, "hr")
            if span is not None:
                lo, hi = span
                is_max_fire = not (spec.burners or spec.elements or spec.oil_drips)
                benchmarks.append(
                    PrintedBenchmark(
                        metric="firing_hours",
                        label="Firing Duration",
                        printed_lo=round(lo, 2),
                        printed_hi=round(hi, 2),
                        unit="h",
                        predicted=round(pred_hours, 2) if pred_hours is not None else None,
                        status=_classify_band(
                            pred_hours, lo, hi, near_rel=0.30, lower_bound_only=is_max_fire
                        ),
                        citation=_fact_citation(fact, book),
                        note=(
                            "Flat-out MaxFire provides physical minimum climb time lower bound"
                            if is_max_fire
                            else ""
                        ),
                    )
                )
                break

    # 6. Total fuel mass comparison (when printed in heat or firings)
    pred_fuel_kg = float(firing.fuel_kg) if firing is not None else None
    for fact in (*facts_for(spec.id, "heat"), *facts_for(spec.id, "firings")):
        what = str(fact.get("what", "")).lower()
        if any(
            k in what for k in ("fuel_per_firing", "wood", "fuel", "coal", "gas", "propane", "oil")
        ):
            span = fact_span(fact, "kg")
            if span is not None:
                lo, hi = span
                benchmarks.append(
                    PrintedBenchmark(
                        metric="fuel_kg",
                        label="Fuel Per Firing",
                        printed_lo=round(lo, 1),
                        printed_hi=round(hi, 1),
                        unit="kg",
                        predicted=round(pred_fuel_kg, 1) if pred_fuel_kg is not None else None,
                        status=_classify_band(pred_fuel_kg, lo, hi, near_rel=0.35),
                        citation=_fact_citation(fact, book),
                    )
                )
                break

    return tuple(benchmarks)
