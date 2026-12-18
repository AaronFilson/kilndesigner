"""Reference cohort benchmarking and interpolation/extrapolation analysis for kiln designs."""

from __future__ import annotations

import json
import math
import statistics
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import TYPE_CHECKING, Any, Literal

from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat.from_spec import (
    ChamberGeometry,
    firing_time_from_spec,
    fuel_from_spec,
    geometry_summary_from_spec,
    rated_fuel_from_spec,
    target_from_spec,
)
from kilndesigner.v2.heat.gas import ELECTRIC
from kilndesigner.v2.reference_data import fact_span, facts_for, kiln_entry
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.spec import Band, KilnSpec

if TYPE_CHECKING:
    from kilndesigner.v2.heat import firing as fi
    from kilndesigner.v2.report import V2Report

Regime = Literal["interpolated", "near_envelope", "extrapolated_low", "extrapolated_high"]
EnvelopeStatus = Literal["interpolated", "near_envelope", "extrapolated"]

_OIL_DENSITY_KG_M3 = 840.0
_GAS_FUELS = frozenset({"propane", "natural-gas", "natural_gas", "methane", "lp", "butane"})
_DRAFT_NORMALIZE = {
    "updraft": "up",
    "downdraft": "down",
    "crossdraft": "cross",
    "catenary": "down",
    "tunnel": "climbing",
}


def _finite(band: Band | None) -> float | None:
    if band is None:
        return None
    val = band.nominal if band.nominal is not None else band.mid
    if not math.isfinite(val) or val <= 0.0:
        return None
    return float(val)


def _cone_ordinal(cone: str | None) -> float:
    if not cone:
        return 10.0
    s = cone.strip().upper().replace("CONE", "").strip()
    special = {"06": -5.0, "04": -3.0, "02": -1.0}
    if s in special:
        return special[s]
    if s.startswith("0") and len(s) >= 2 and s[1:].isdigit():
        return 1.0 - float(int(s[1:]))
    try:
        return float(s)
    except ValueError:
        return 10.0


def _infer_fuel_kind(spec: KilnSpec) -> str:
    if spec.elements:
        return "electric"
    if spec.burners or any((f.fuel_kind or "").lower() in _GAS_FUELS for f in spec.fuels):
        return "gas"
    if spec.oil_drips or any((f.fuel_kind or "").lower() == "oil" for f in spec.fuels):
        return "oil"
    if any((f.fuel_kind or "").lower() == "coal" for f in spec.fuels):
        return "coal"
    return "wood"


def _infer_draft_kind(spec: KilnSpec, fuel_kind: str) -> str:
    if fuel_kind == "electric":
        return "none"
    if spec.firing is not None and spec.firing.draft_kinds:
        raw = spec.firing.draft_kinds[0].strip().lower()
        return _DRAFT_NORMALIZE.get(raw, raw)
    if len([c for c in spec.chambers if c.holds != "fire"]) > 1 or spec.climb is not None:
        return "climbing"
    return "down"


def _wall_thickness_m(spec: KilnSpec) -> float | None:
    chambers = [c for c in spec.chambers if c.holds != "fire"] or list(spec.chambers)
    vals: list[float] = []
    for ch in chambers:
        for w in ch.walls:
            if (tot := _finite(w.total_thickness)) is not None:
                vals.append(tot)
                continue
            layer_ts = [t for ly in w.layers if (t := _finite(ly.thickness)) is not None]
            if layer_ts:
                vals.append(sum(layer_ts))
    return max(vals) if vals else None


def _arch_rise_span_ratio(spec: KilnSpec, geom: ChamberGeometry) -> float | None:
    if geom.roof_form not in ("vault", "dome", "crossing") or geom.roof_rise <= 0.0:
        return None
    if geom.diameter is not None and geom.diameter > 0.0:
        span = geom.diameter
    elif geom.roof_spans == "along":
        span = geom.length
    else:
        span = geom.width
    if span <= 0.05:
        return None
    ratio = geom.roof_rise / span
    return ratio if ratio <= 2.5 else None


def _chimney_metrics(spec: KilnSpec, geom: ChamberGeometry) -> tuple[float | None, float | None]:
    hs = [h for c in spec.chimneys if (h := _finite(c.height)) is not None]
    if not hs:
        return None, None
    h_max = max(hs)
    ch_total_h = max(geom.height + geom.roof_rise, 0.2)
    return h_max, h_max / ch_total_h


def _flue_area_m2(spec: KilnSpec) -> float | None:
    total = 0.0
    for fl in spec.flues:
        if (a := _finite(fl.area)) is not None:
            total += a
        elif (w := _finite(fl.width)) is not None and (h := _finite(fl.height)) is not None:
            total += w * h
        elif (d := _finite(fl.diameter)) is not None:
            total += math.pi * (0.5 * d) ** 2
    return total if total > 0.0 else None


def _rated_input_kw(spec: KilnSpec, *, wood: Any = None) -> float | None:
    try:
        fuel = fuel_from_spec(spec, wood=wood)
    except NotModelledError:
        fuel = None
    if fuel is not None:
        rated = rated_fuel_from_spec(spec, fuel)
        if rated is not None and fuel.hhv > 0.0:
            return rated * fuel.hhv / 1000.0
        if fuel is ELECTRIC and spec.elements:
            watts = 0.0
            for el in spec.elements:
                if (p := _finite(el.power)) is not None:
                    watts += p
                elif (v := _finite(el.voltage)) is not None and (
                    i := _finite(el.current)
                ) is not None:
                    watts += v * i
            if watts > 0.0:
                return watts / 1000.0
        if fuel.net_dry > 0.0 and spec.oil_drips:
            rate = 0.0
            for od in spec.oil_drips:
                if (r := _finite(od.rate)) is not None:
                    cnt = _finite(od.count) or 1.0
                    rate += max(cnt, 1.0) * r * _OIL_DENSITY_KG_M3
            if rate > 0.0:
                return rate * fuel.net_dry / 1000.0
    if spec.burners:
        kw = sum(
            (_finite(b.count) or 1.0) * (_finite(b.rating) or 0.0) / 1000.0 for b in spec.burners
        )
        if kw > 0.0:
            return kw
    if spec.elements:
        kw = sum((_finite(el.power) or 0.0) / 1000.0 for el in spec.elements)
        if kw > 0.0:
            return kw
    return None


def _target_info(spec: KilnSpec) -> tuple[str | None, float | None]:
    cone: str | None = None
    if spec.firing is not None and spec.firing.targets:
        end_t = [t for t in spec.firing.targets if t.is_end] or list(spec.firing.targets)
        for t in end_t:
            if t.cone:
                cone = str(t.cone).strip()
                break
    temp_c: float | None = None
    try:
        temp_c = target_from_spec(spec) - 273.15
    except NotModelledError:
        temp_c = None
    return cone, temp_c


def _printed_firing_hours(kiln_id: str) -> tuple[float, float] | None:
    for fact in facts_for(kiln_id, "heat", "firing_time", ("printed", "derived")):
        span = fact_span(fact, "hr")
        if span is not None and span[1] > 0.0:
            return span
    return None


def _printed_fuel_kg(kiln_id: str, is_gas: bool) -> tuple[float, float] | None:
    cands: list[tuple[bool, tuple[float, float]]] = []
    for fact in facts_for(kiln_id, "heat", "fuel_per_firing", ("printed", "derived")):
        span = fact_span(fact, "kg")
        if span is None:
            raw_unit = str(fact.get("unit") or "").strip().lower()
            raw_span = fact_span(fact, raw_unit) if raw_unit else None
            if raw_span is None:
                v_raw = fact.get("value")
                if isinstance(v_raw, list) and len(v_raw) == 2:
                    try:
                        raw_span = (float(v_raw[0]), float(v_raw[1]))
                    except TypeError, ValueError:
                        raw_span = None
                elif isinstance(v_raw, int | float) and not isinstance(v_raw, bool):
                    raw_span = (float(v_raw), float(v_raw))
            if raw_span is not None:
                if raw_unit == "cord":
                    span = (raw_span[0] * 1100.0, raw_span[1] * 1600.0)
                elif raw_unit == "bundle":
                    span = (raw_span[0] * 8.0, raw_span[1] * 14.0)
                elif raw_unit in ("gallon", "gal", "us_gallon"):
                    factor = 1.92 if is_gas else 3.2
                    span = (raw_span[0] * factor, raw_span[1] * factor)
        if span is not None and span[1] > 0.0:
            meta = " ".join(
                str(fact.get(k, "")) for k in ("condition", "note", "quote", "reason")
            ).lower()
            is_partial = any(tok in meta for tok in ("per side", "only", "each of chambers"))
            cands.append((is_partial, span))
    if not cands:
        return None
    whole = [s for p, s in cands if not p]
    return max(whole, key=lambda s: s[1]) if whole else cands[0][1]


@dataclass(frozen=True)
class ReferenceProfile:
    """Fast resolved physical profile of one of the 52 built reference kilns."""

    kiln_id: str
    name: str
    citation: str
    fuel_kind: str
    draft_kind: str
    roof_form: str
    chambers: int
    volume_m3: float
    wall_thickness_m: float | None
    arch_rise_span_ratio: float | None
    rated_input_kw: float | None
    power_density_kw_m3: float | None
    chimney_height_m: float | None
    chimney_height_ratio: float | None
    flue_area_m2: float | None
    target_cone: str | None
    target_temp_c: float | None
    printed_firing_hours: tuple[float, float] | None
    printed_fuel_kg: tuple[float, float] | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this reference profile to a JSON-compatible dictionary."""
        return {
            "kiln_id": self.kiln_id,
            "name": self.name,
            "citation": self.citation,
            "fuel_kind": self.fuel_kind,
            "draft_kind": self.draft_kind,
            "roof_form": self.roof_form,
            "chambers": self.chambers,
            "volume_m3": self.volume_m3,
            "wall_thickness_m": self.wall_thickness_m,
            "arch_rise_span_ratio": self.arch_rise_span_ratio,
            "rated_input_kw": self.rated_input_kw,
            "power_density_kw_m3": self.power_density_kw_m3,
            "chimney_height_m": self.chimney_height_m,
            "chimney_height_ratio": self.chimney_height_ratio,
            "flue_area_m2": self.flue_area_m2,
            "target_cone": self.target_cone,
            "target_temp_c": self.target_temp_c,
            "printed_firing_hours": (
                None
                if self.printed_firing_hours is None
                else [self.printed_firing_hours[0], self.printed_firing_hours[1]]
            ),
            "printed_fuel_kg": (
                None
                if self.printed_fuel_kg is None
                else [self.printed_fuel_kg[0], self.printed_fuel_kg[1]]
            ),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReferenceProfile:
        """Deserialize a :class:`ReferenceProfile` from packaged JSON data."""
        raw_h = data.get("printed_firing_hours")
        raw_f = data.get("printed_fuel_kg")
        return cls(
            kiln_id=str(data["kiln_id"]),
            name=str(data["name"]),
            citation=str(data["citation"]),
            fuel_kind=str(data["fuel_kind"]),
            draft_kind=str(data["draft_kind"]),
            roof_form=str(data["roof_form"]),
            chambers=int(data["chambers"]),
            volume_m3=float(data["volume_m3"]),
            wall_thickness_m=(
                None if data.get("wall_thickness_m") is None else float(data["wall_thickness_m"])
            ),
            arch_rise_span_ratio=(
                None
                if data.get("arch_rise_span_ratio") is None
                else float(data["arch_rise_span_ratio"])
            ),
            rated_input_kw=(
                None if data.get("rated_input_kw") is None else float(data["rated_input_kw"])
            ),
            power_density_kw_m3=(
                None
                if data.get("power_density_kw_m3") is None
                else float(data["power_density_kw_m3"])
            ),
            chimney_height_m=(
                None if data.get("chimney_height_m") is None else float(data["chimney_height_m"])
            ),
            chimney_height_ratio=(
                None
                if data.get("chimney_height_ratio") is None
                else float(data["chimney_height_ratio"])
            ),
            flue_area_m2=(
                None if data.get("flue_area_m2") is None else float(data["flue_area_m2"])
            ),
            target_cone=None if data.get("target_cone") is None else str(data["target_cone"]),
            target_temp_c=(
                None if data.get("target_temp_c") is None else float(data["target_temp_c"])
            ),
            printed_firing_hours=(
                (float(raw_h[0]), float(raw_h[1]))
                if isinstance(raw_h, list) and len(raw_h) == 2
                else None
            ),
            printed_fuel_kg=(
                (float(raw_f[0]), float(raw_f[1]))
                if isinstance(raw_f, list) and len(raw_f) == 2
                else None
            ),
        )


@dataclass(frozen=True)
class ReferenceNeighbor:
    """One similar built reference kiln surfaced for the design."""

    kiln_id: str
    name: str
    citation: str
    similarity_score: float
    shared_traits: tuple[str, ...]
    fuel_kind: str
    draft_kind: str
    roof_form: str
    volume_m3: float
    rated_input_kw: float | None
    power_density_kw_m3: float | None
    target_cone: str | None
    printed_firing_hours: tuple[float, float] | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "kiln_id": self.kiln_id,
            "name": self.name,
            "citation": self.citation,
            "similarity_score": round(self.similarity_score, 3),
            "shared_traits": list(self.shared_traits),
            "fuel_kind": self.fuel_kind,
            "draft_kind": self.draft_kind,
            "roof_form": self.roof_form,
            "volume_m3": round(self.volume_m3, 3),
            "rated_input_kw": (
                None if self.rated_input_kw is None else round(self.rated_input_kw, 2)
            ),
            "power_density_kw_m3": (
                None if self.power_density_kw_m3 is None else round(self.power_density_kw_m3, 2)
            ),
            "target_cone": self.target_cone,
            "printed_firing_hours": (
                None
                if self.printed_firing_hours is None
                else [
                    round(self.printed_firing_hours[0], 2),
                    round(self.printed_firing_hours[1], 2),
                ]
            ),
        }


@dataclass(frozen=True)
class CohortMetricComparison:
    """Percentile & extrapolation status of one normalized design parameter vs reference kilns."""

    metric: str
    label: str
    unit: str
    user_value: float
    cohort_min: float
    cohort_p10: float
    cohort_median: float
    cohort_p90: float
    cohort_max: float
    delta_vs_median_pct: float | None
    regime: Regime
    sample_size: int
    guidance: str
    reference_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "metric": self.metric,
            "label": self.label,
            "unit": self.unit,
            "user_value": round(self.user_value, 3),
            "cohort_min": round(self.cohort_min, 3),
            "cohort_p10": round(self.cohort_p10, 3),
            "cohort_median": round(self.cohort_median, 3),
            "cohort_p90": round(self.cohort_p90, 3),
            "cohort_max": round(self.cohort_max, 3),
            "delta_vs_median_pct": self.delta_vs_median_pct,
            "regime": self.regime,
            "sample_size": self.sample_size,
            "guidance": self.guidance,
            "reference_ids": list(self.reference_ids),
        }


@dataclass(frozen=True)
class ReferenceCohortSummary:
    """Cohort benchmarking & envelope assessment against built reference kilns."""

    cohort_label: str
    cohort_size: int
    envelope_status: EnvelopeStatus
    neighbors: tuple[ReferenceNeighbor, ...]
    metrics: tuple[CohortMetricComparison, ...]
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "cohort_label": self.cohort_label,
            "cohort_size": self.cohort_size,
            "envelope_status": self.envelope_status,
            "neighbors": [n.to_dict() for n in self.neighbors],
            "metrics": [m.to_dict() for m in self.metrics],
            "summary": self.summary,
        }


def build_reference_profile(raw_spec: KilnSpec) -> ReferenceProfile:
    """Resolve one reference ``KilnSpec`` and extract its :class:`ReferenceProfile`."""
    kid = raw_spec.id
    res = resolve_spec(raw_spec)
    spec = res.thermal_spec or res.spec
    entry = kiln_entry(kid) or {}
    book = str(entry.get("book") or entry.get("reference") or "Olsen, The Kiln Book, 4th ed.")
    pages = str(entry.get("pages") or "").strip()
    citation = f"{book}, {pages}" if pages else book

    geom = geometry_summary_from_spec(spec)
    fuel_kind = _infer_fuel_kind(spec)
    draft_kind = _infer_draft_kind(spec, fuel_kind)
    roof_form = "vault" if geom.roof_form == "crossing" else geom.roof_form
    chambers = max(len([c for c in spec.chambers if c.holds != "fire"]), 1)
    vol = max(float(geom.volume), 1e-4)
    wall_t = _wall_thickness_m(spec)
    arch_ratio = _arch_rise_span_ratio(spec, geom)
    kw = _rated_input_kw(spec)
    kw_m3 = (kw / vol) if kw is not None and kw > 0.0 else None
    chm_h, chm_ratio = _chimney_metrics(spec, geom)
    flue_a = _flue_area_m2(spec)
    cone, temp_c = _target_info(spec)
    if cone is None:
        for fact in facts_for(kid, "heat", "cone", ("printed", "derived")):
            if fact.get("value") is not None:
                raw_val = fact["value"]
                cone = str(raw_val[0] if isinstance(raw_val, list) else raw_val).strip()
                break
    p_hours = _printed_firing_hours(kid)
    p_fuel = _printed_fuel_kg(kid, fuel_kind == "gas")

    return ReferenceProfile(
        kiln_id=kid,
        name=spec.name,
        citation=citation,
        fuel_kind=fuel_kind,
        draft_kind=draft_kind,
        roof_form=roof_form,
        chambers=chambers,
        volume_m3=round(vol, 4),
        wall_thickness_m=None if wall_t is None else round(wall_t, 5),
        arch_rise_span_ratio=None if arch_ratio is None else round(arch_ratio, 4),
        rated_input_kw=None if kw is None else round(kw, 3),
        power_density_kw_m3=None if kw_m3 is None else round(kw_m3, 3),
        chimney_height_m=None if chm_h is None else round(chm_h, 3),
        chimney_height_ratio=None if chm_ratio is None else round(chm_ratio, 4),
        flue_area_m2=None if flue_a is None else round(flue_a, 5),
        target_cone=cone,
        target_temp_c=None if temp_c is None else round(temp_c, 2),
        printed_firing_hours=(
            None if p_hours is None else (round(p_hours[0], 3), round(p_hours[1], 3))
        ),
        printed_fuel_kg=(None if p_fuel is None else (round(p_fuel[0], 2), round(p_fuel[1], 2))),
    )


@lru_cache(maxsize=1)
def reference_catalog() -> tuple[ReferenceProfile, ...]:
    """Load packaged reference kiln cohort profiles in <5 ms (zero design2 YAML parsing)."""
    text = (
        resources.files("kilndesigner.data")
        .joinpath("reference_cohort_catalog.json")
        .read_text("utf-8")
    )
    payload = json.loads(text)
    raw_profiles = payload.get("profiles", [])
    return tuple(ReferenceProfile.from_dict(item) for item in raw_profiles)


def _quantile(sorted_vals: list[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = math.floor(pos)
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _score_neighbor(
    *,
    fuel_kind: str,
    draft_kind: str,
    roof_form: str,
    volume_m3: float,
    cone: str | None,
    cand: ReferenceProfile,
) -> tuple[float, tuple[str, ...]]:
    score = 0.0
    traits: list[str] = []
    if cand.fuel_kind == fuel_kind:
        score += 0.35
        traits.append(f"same fuel ({fuel_kind})")
    elif cand.fuel_kind != "electric" and fuel_kind != "electric":
        score += 0.10
        traits.append("fuel-fired masonry")

    if cand.draft_kind == draft_kind:
        score += 0.25
        traits.append(f"matching {draft_kind} draft")
    elif draft_kind in ("climbing", "cross") and cand.draft_kind in ("climbing", "cross"):
        score += 0.12
        traits.append("horizontal/climbing gas path")

    if volume_m3 > 0.0 and cand.volume_m3 > 0.0:
        log_gap = abs(math.log10(cand.volume_m3 / volume_m3))
        vol_pts = max(0.0, 0.20 * (1.0 - log_gap / 1.5))
        score += vol_pts
        if log_gap <= 0.30:
            traits.append(f"comparable volume ({cand.volume_m3:.2f} m³)")

    dc = abs(_cone_ordinal(cand.target_cone) - _cone_ordinal(cone))
    cone_pts = max(0.0, 0.10 * (1.0 - dc / 8.0))
    score += cone_pts
    if dc <= 1.5:
        traits.append(f"Cone {cand.target_cone or '10'} thermal duty")

    if cand.roof_form == roof_form:
        score += 0.10
        traits.append(f"{roof_form} crown")

    if not traits:
        traits.append("historical masonry precedent")
    return min(score, 1.0), tuple(traits)


def _select_cohort(
    catalog: tuple[ReferenceProfile, ...],
    *,
    exclude_id: str,
    fuel_kind: str,
    draft_kind: str,
    ranked: list[tuple[float, tuple[str, ...], ReferenceProfile]],
) -> tuple[str, list[ReferenceProfile]]:
    pool = [p for p in catalog if p.kiln_id != exclude_id]
    same_fuel_draft = [p for p in pool if p.fuel_kind == fuel_kind and p.draft_kind == draft_kind]
    if len(same_fuel_draft) >= 4:
        return f"{fuel_kind} {draft_kind}-draft reference kilns", same_fuel_draft
    same_fuel = [p for p in pool if p.fuel_kind == fuel_kind]
    if len(same_fuel) >= 3:
        return f"{fuel_kind} reference kilns", same_fuel
    top_n = [p for _, _, p in ranked[: min(12, len(ranked))]]
    return "nearest masonry reference kilns", top_n


def _build_metric(
    metric: str,
    label: str,
    unit: str,
    user_value: float,
    samples: list[tuple[str, float]],
    guidance_fn: tuple[str, str, str, str],
) -> CohortMetricComparison | None:
    if len(samples) < 3 or not math.isfinite(user_value):
        return None
    sorted_pairs = sorted(samples, key=lambda item: item[1])
    vals = [v for _, v in sorted_pairs]
    c_min = vals[0]
    c_p10 = _quantile(vals, 0.10)
    c_med = statistics.median(vals)
    c_p90 = _quantile(vals, 0.90)
    c_max = vals[-1]
    if user_value < c_min:
        regime: Regime = "extrapolated_low"
        guidance = guidance_fn[2]
    elif user_value > c_max:
        regime = "extrapolated_high"
        guidance = guidance_fn[3]
    elif user_value < c_p10 or user_value > c_p90:
        regime = "near_envelope"
        guidance = guidance_fn[1]
    else:
        regime = "interpolated"
        guidance = guidance_fn[0]
    delta = round((user_value - c_med) / abs(c_med) * 100.0, 1) if abs(c_med) > 1e-12 else None
    return CohortMetricComparison(
        metric=metric,
        label=label,
        unit=unit,
        user_value=user_value,
        cohort_min=c_min,
        cohort_p10=c_p10,
        cohort_median=c_med,
        cohort_p90=c_p90,
        cohort_max=c_max,
        delta_vs_median_pct=delta,
        regime=regime,
        sample_size=len(vals),
        guidance=guidance,
        reference_ids=tuple(kid for kid, _ in sorted_pairs[:6]),
    )


def evaluate_reference_cohort(
    spec: KilnSpec,
    report: V2Report,
    firing: fi.Firing | None = None,
    *,
    top_k: int = 5,
) -> ReferenceCohortSummary:
    """Compare ``spec`` + solved ``report`` against similar built kilns in the 52-kiln catalog."""
    catalog = reference_catalog()
    heat_nums = report.heat.numbers if report.heat is not None else {}

    geom: ChamberGeometry | None = None
    try:
        geom = geometry_summary_from_spec(spec)
    except NotModelledError:
        geom = None

    vol = heat_nums.get("volume") or (geom.volume if geom is not None else None)
    vol_val = float(vol) if vol is not None and vol > 0.0 else 1.0

    fuel_kind = (
        report.heat.kind
        if report.heat is not None
        and report.heat.kind in ("electric", "gas", "wood", "oil", "coal")
        else _infer_fuel_kind(spec)
    )
    draft_kind = _infer_draft_kind(spec, fuel_kind)
    roof_form = (
        ("vault" if geom.roof_form == "crossing" else geom.roof_form)
        if geom is not None
        else (spec.roofs[0].form or "vault" if spec.roofs else "vault")
    )
    cone, _ = _target_info(spec)

    ranked: list[tuple[float, tuple[str, ...], ReferenceProfile]] = []
    for cand in catalog:
        if cand.kiln_id == spec.id:
            continue
        score, traits = _score_neighbor(
            fuel_kind=fuel_kind,
            draft_kind=draft_kind,
            roof_form=roof_form,
            volume_m3=vol_val,
            cone=cone,
            cand=cand,
        )
        ranked.append((score, traits, cand))
    ranked.sort(key=lambda item: item[0], reverse=True)

    neighbors = tuple(
        ReferenceNeighbor(
            kiln_id=cand.kiln_id,
            name=cand.name,
            citation=cand.citation,
            similarity_score=score,
            shared_traits=traits,
            fuel_kind=cand.fuel_kind,
            draft_kind=cand.draft_kind,
            roof_form=cand.roof_form,
            volume_m3=cand.volume_m3,
            rated_input_kw=cand.rated_input_kw,
            power_density_kw_m3=cand.power_density_kw_m3,
            target_cone=cand.target_cone,
            printed_firing_hours=cand.printed_firing_hours,
        )
        for score, traits, cand in ranked[: max(1, top_k)]
    )

    cohort_label, cohort = _select_cohort(
        catalog,
        exclude_id=spec.id,
        fuel_kind=fuel_kind,
        draft_kind=draft_kind,
        ranked=ranked,
    )
    metrics: list[CohortMetricComparison] = []

    if vol is not None and vol > 0.0:
        m_vol = _build_metric(
            "chamber_volume_m3",
            "Chamber Volume",
            "m³",
            float(vol),
            [(p.kiln_id, p.volume_m3) for p in cohort],
            (
                "Inside the core P10–P90 size envelope of built reference kilns",
                "Near the edge of the built reference size envelope",
                "Smaller than any reference kiln in this cohort (higher surface-to-volume loss)",
                "Larger than any reference kiln in this cohort (extrapolating heat/draft scaling)",
            ),
        )
        if m_vol is not None:
            metrics.append(m_vol)

    pred_kw = heat_nums.get("rated_input_kw")
    if pred_kw is not None and vol is not None and vol > 0.0:
        pd = float(pred_kw) / float(vol)
        pd_samples = [(p.kiln_id, p.power_density_kw_m3) for p in cohort if p.power_density_kw_m3]
        if len(pd_samples) < 3:
            pd_samples = [
                (p.kiln_id, p.power_density_kw_m3)
                for p in catalog
                if p.kiln_id != spec.id and p.fuel_kind == fuel_kind and p.power_density_kw_m3
            ]
        m_pd = _build_metric(
            "power_density_kw_m3",
            "Specific Heat Input",
            "kW/m³",
            pd,
            pd_samples,
            (
                "Matches built reference kiln power density (Olsen Rule 1 envelope)",
                "Near upper/lower edge of built reference heat input density",
                "Underpowered relative to built references (risk of stalling before peak cone)",
                "Overpowered relative to built references (excess burner capacity, Olsen p.226)",
            ),
        )
        if m_pd is not None:
            metrics.append(m_pd)

    wall_t = _wall_thickness_m(spec)
    if wall_t is not None:
        m_wall = _build_metric(
            "wall_thickness_mm",
            "Total Wall Thickness",
            "mm",
            wall_t * 1000.0,
            [(p.kiln_id, p.wall_thickness_m * 1000.0) for p in cohort if p.wall_thickness_m],
            (
                "Typical refractory lining thickness for this kiln class",
                "Near outer edge of typical cohort wall thickness",
                "Thinner lining than built cohort (higher shell heat loss & cold-face temp)",
                "Thicker lining than built cohort (higher thermal mass and longer firing soak)",
            ),
        )
        if m_wall is not None:
            metrics.append(m_wall)

    if geom is not None:
        arch_r = _arch_rise_span_ratio(spec, geom)
        if arch_r is not None:
            arch_samples = [
                (p.kiln_id, p.arch_rise_span_ratio)
                for p in cohort
                if p.arch_rise_span_ratio is not None
            ]
            if len(arch_samples) < 3:
                arch_samples = [
                    (p.kiln_id, p.arch_rise_span_ratio)
                    for p in catalog
                    if p.kiln_id != spec.id and p.arch_rise_span_ratio is not None
                ]
            m_arch = _build_metric(
                "arch_rise_span_ratio",
                "Arch Rise / Span Ratio",
                "ratio",
                arch_r,
                arch_samples,
                (
                    "Inside standard masonry arch rise-to-span envelope (Olsen 1.5–6 in/ft)",
                    "Near edge of reference arch rise-to-span envelope",
                    "Shallower than reference arches (higher lateral thrust on buckstays)",
                    "Steeper than reference arches (approaching tall catenary/pointed crown)",
                ),
            )
            if m_arch is not None:
                metrics.append(m_arch)

        _, chm_ratio = _chimney_metrics(spec, geom)
        if chm_ratio is not None and fuel_kind != "electric":
            chm_samples = [
                (p.kiln_id, p.chimney_height_ratio)
                for p in cohort
                if p.chimney_height_ratio is not None
            ]
            if len(chm_samples) < 3:
                chm_samples = [
                    (p.kiln_id, p.chimney_height_ratio)
                    for p in catalog
                    if p.kiln_id != spec.id
                    and p.fuel_kind != "electric"
                    and p.chimney_height_ratio is not None
                ]
            m_chm = _build_metric(
                "chimney_height_ratio",
                "Chimney / Chamber Height",
                "ratio",
                chm_ratio,
                chm_samples,
                (
                    "Inside built natural-draft chimney-to-chamber height proportion",
                    "Near edge of built chimney height proportions",
                    "Shorter chimney relative to chamber height than references (weak draft)",
                    "Taller chimney relative to chamber height than references (stronger draw)",
                ),
            )
            if m_chm is not None:
                metrics.append(m_chm)

    fire_h: float | None = None
    if firing is not None and len(firing.times) > 0:
        fire_h = float(firing.times[-1]) / 3600.0
    elif (ft_s := firing_time_from_spec(spec)) is not None and ft_s > 0.0:
        fire_h = ft_s / 3600.0
    if fire_h is not None and fire_h > 0.0:
        hr_samples = [
            (p.kiln_id, 0.5 * (p.printed_firing_hours[0] + p.printed_firing_hours[1]))
            for p in cohort
            if p.printed_firing_hours is not None
        ]
        if len(hr_samples) < 3:
            hr_samples = [
                (p.kiln_id, 0.5 * (p.printed_firing_hours[0] + p.printed_firing_hours[1]))
                for p in catalog
                if p.kiln_id != spec.id
                and p.fuel_kind == fuel_kind
                and p.printed_firing_hours is not None
            ]
        if len(hr_samples) < 3 and fuel_kind != "electric":
            hr_samples = [
                (p.kiln_id, 0.5 * (p.printed_firing_hours[0] + p.printed_firing_hours[1]))
                for p in catalog
                if p.kiln_id != spec.id
                and p.fuel_kind != "electric"
                and p.printed_firing_hours is not None
            ]
        m_hr = _build_metric(
            "firing_hours",
            "Firing Duration Envelope",
            "h",
            fire_h,
            hr_samples,
            (
                "Firing duration lies inside documented reference firing times",
                "Firing duration near edge of documented reference firing times",
                "Faster than documented reference firings in this fuel cohort",
                "Longer than documented reference firings in this fuel cohort",
            ),
        )
        if m_hr is not None:
            metrics.append(m_hr)

    extrap = [m for m in metrics if m.regime in ("extrapolated_low", "extrapolated_high")]
    near = [m for m in metrics if m.regime == "near_envelope"]
    envelope_status: EnvelopeStatus = (
        "extrapolated" if extrap else ("near_envelope" if near else "interpolated")
    )
    top_names = ", ".join(n.name for n in neighbors[:2])
    if extrap:
        flags = ", ".join(m.label for m in extrap)
        summary = (
            f"Extrapolating beyond the {cohort_label} envelope on: {flags}. "
            f"Nearest precedents: {top_names}."
        )
    elif near:
        summary = (
            f"Near the boundary of the {cohort_label} envelope ({len(cohort)} built kilns). "
            f"Nearest precedents: {top_names}."
        )
    else:
        summary = (
            f"Interpolated well within the {cohort_label} envelope ({len(cohort)} built kilns). "
            f"Nearest precedents: {top_names}."
        )

    return ReferenceCohortSummary(
        cohort_label=cohort_label,
        cohort_size=len(cohort),
        envelope_status=envelope_status,
        neighbors=neighbors,
        metrics=tuple(metrics),
        summary=summary,
    )


__all__ = [
    "CohortMetricComparison",
    "ReferenceCohortSummary",
    "ReferenceNeighbor",
    "ReferenceProfile",
    "build_reference_profile",
    "evaluate_reference_cohort",
    "reference_catalog",
]
