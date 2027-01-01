"""V2 front door: unified report dataclasses and ``design_spec`` entry point (ADR 0017/0018)."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.v2.benchmarks import evaluate_benchmarks
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat import draft as draft_mod
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat import rays
from kilndesigner.v2.heat.fem25d import spatial_cones_from_firing
from kilndesigner.v2.heat.from_spec import (
    draft_inputs_from_spec,
    draft_path_from_spec,
    firing_time_from_spec,
    fuel_from_spec,
    geometry_summary_from_spec,
    heat_model_from_spec,
    rated_fuel_from_spec,
    series_model_from_spec,
    target_from_spec,
)
from kilndesigner.v2.heat.gas import AIR_DRY_MOISTURE, ELECTRIC, EVAPORATION_MJ_KG
from kilndesigner.v2.heat.loss_bands import handbook_entrance_band, morris_choice_ranking
from kilndesigner.v2.heat.setting import load_from_spec, loads_from_spec
from kilndesigner.v2.heat.zone import ZoneModel
from kilndesigner.v2.hot import FaceThermalProfile, hot_profiles
from kilndesigner.v2.reference_cohort import evaluate_reference_cohort
from kilndesigner.v2.resolve import ResolvedChoice, resolve_spec
from kilndesigner.v2.spec import Band, KilnSpec, MissingField, RoofSpec
from kilndesigner.v2.statics.from_spec import statics_from_spec
from kilndesigner.v2.statics.types import KilnStatics
from kilndesigner.working import Step

V2_ENGINE_VERSION = "2.1.0"
OIL_DENSITY_KG_M3 = 840.0
RESOLVED_DEFAULT_LIMIT_S = 48.0 * 3600.0


def v2_build_key(source_or_design: str | Any) -> str:
    """Deterministic 64-char SHA-256 build key for an ADR 0018 (schema: 2) design."""
    if isinstance(source_or_design, str):
        canonical = source_or_design.replace("\r\n", "\n")
    else:
        payload = (
            source_or_design.model_dump(mode="json")
            if hasattr(source_or_design, "model_dump")
            else source_or_design
        )
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(f"v2:{V2_ENGINE_VERSION}\n{canonical}".encode()).hexdigest()


def _band_to_dict(band: Band) -> dict[str, float | None]:
    return {"lo": band.lo, "hi": band.hi, "nominal": band.nominal}


def _missing_to_dict(item: MissingField) -> dict[str, str]:
    return {"path": item.path, "reason": item.reason}


@dataclass(frozen=True)
class V2StaticsReport:
    """Statics summary for one ``KilnSpec`` with explicit units, bands/numbers, and working."""

    kind: str
    stands: dict[str, bool | None]
    numbers: dict[str, float] = field(default_factory=dict)
    bands: dict[str, Band] = field(default_factory=dict)
    units: dict[str, str] = field(default_factory=dict)
    missing: tuple[MissingField, ...] = ()
    steps: tuple[Step, ...] = ()

    @property
    def all_stand(self) -> bool | None:
        """True when every state stands, False when any fails, None when unmodelled or empty."""
        if not self.stands or any(v is None for v in self.stands.values()):
            return None
        return all(bool(v) for v in self.stands.values())

    @classmethod
    def from_kiln_statics(cls, result: KilnStatics) -> V2StaticsReport:
        """Build a ``V2StaticsReport`` from a ``KilnStatics`` solver output."""
        units = {k: ("m" if "thermal growth" in k.lower() else "N/m") for k in result.numbers}
        missing = (
            (MissingField(path=f"statics.{result.kind}", reason=result.missing),)
            if result.missing is not None
            else ()
        )
        return cls(
            kind=result.kind,
            stands=dict(result.stands),
            numbers=dict(result.numbers),
            units=units,
            missing=missing,
            steps=result.steps,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize this statics report to a JSON-compatible dictionary."""
        return {
            "kind": self.kind,
            "stands": dict(self.stands),
            "all_stand": self.all_stand,
            "numbers": dict(self.numbers),
            "bands": {k: _band_to_dict(v) for k, v in self.bands.items()},
            "units": dict(self.units),
            "missing": [_missing_to_dict(m) for m in self.missing],
            "steps": [s.model_dump() for s in self.steps],
        }


@dataclass(frozen=True)
class V2HeatReport:
    """Heat summary for one ``KilnSpec`` with explicit SI units, bands/numbers, and working."""

    kind: str = "heat"
    completed: bool | None = None
    message: str = ""
    numbers: dict[str, float] = field(default_factory=dict)
    bands: dict[str, Band] = field(default_factory=dict)
    units: dict[str, str] = field(default_factory=dict)
    missing: tuple[MissingField, ...] = ()
    steps: tuple[Step, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize this heat report to a JSON-compatible dictionary."""
        return {
            "kind": self.kind,
            "completed": self.completed,
            "message": self.message,
            "numbers": dict(self.numbers),
            "bands": {k: _band_to_dict(v) for k, v in self.bands.items()},
            "units": dict(self.units),
            "missing": [_missing_to_dict(m) for m in self.missing],
            "steps": [s.model_dump() for s in self.steps],
        }


@dataclass(frozen=True)
class V2Report:
    """Unified v2 front-door report for one ``KilnSpec`` (ADR 0017 / ADR 0018)."""

    id: str
    name: str
    mode: str
    statics: V2StaticsReport | None = None
    heat: V2HeatReport | None = None
    missing: tuple[MissingField, ...] = ()
    units: dict[str, str] = field(default_factory=dict)
    steps: tuple[Step, ...] = ()
    resolved: bool = False
    choices: tuple[dict[str, Any], ...] = ()
    benchmarks: tuple[dict[str, Any], ...] = ()
    spatial_cones: dict[str, Any] | None = None
    sensitivity: tuple[dict[str, Any], ...] = ()
    reference_cohort: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full v2 report (including nested subreports and Steps) to a dict."""
        return {
            "id": self.id,
            "name": self.name,
            "mode": self.mode,
            "statics": None if self.statics is None else self.statics.to_dict(),
            "heat": None if self.heat is None else self.heat.to_dict(),
            "missing": [_missing_to_dict(m) for m in self.missing],
            "units": dict(self.units),
            "steps": [s.model_dump() for s in self.steps],
            "resolved": self.resolved,
            "choices": [dict(c) for c in self.choices],
            "benchmarks": [dict(b) for b in self.benchmarks],
            "spatial_cones": None if self.spatial_cones is None else dict(self.spatial_cones),
            "sensitivity": [dict(s) for s in self.sensitivity],
            "reference_cohort": (
                None if self.reference_cohort is None else dict(self.reference_cohort)
            ),
        }


def _oil_drip_rate_kg_s(spec: KilnSpec) -> float | None:
    if not spec.oil_drips:
        return None
    total = 0.0
    for od in spec.oil_drips:
        if od.rate is None or not math.isfinite(od.rate.point) or od.rate.point <= 0.0:
            return None
        cnt = od.count.point if (od.count is not None and math.isfinite(od.count.point)) else 1.0
        total += max(cnt, 1.0) * float(od.rate.point) * OIL_DENSITY_KG_M3
    return total if total > 0.0 else None


def _electric_rated_watts(spec: KilnSpec) -> float | None:
    if not spec.elements:
        return None
    total_w = 0.0
    for el in spec.elements:
        if el.power is not None and math.isfinite(el.power.point):
            total_w += float(el.power.point)
        elif (
            el.voltage is not None
            and el.current is not None
            and math.isfinite(el.voltage.point)
            and math.isfinite(el.current.point)
        ):
            total_w += float(el.voltage.point) * float(el.current.point)
    return total_w if total_w > 0.0 else None


def heat_report_from_spec(spec: KilnSpec, *, wood: Any = None) -> V2HeatReport:
    """Summarize resolved ``v2/heat`` properties and missing requirements for one ``KilnSpec``."""
    numbers: dict[str, float] = {}
    bands: dict[str, Band] = {}
    units: dict[str, str] = {}
    missing: list[MissingField] = []
    steps: list[Step] = []
    kind = "heat"

    try:
        fuel = fuel_from_spec(spec, wood=wood)
    except NotModelledError as exc:
        missing.append(MissingField(path="heat.fuel", reason=str(exc)))
        steps.append(Step(name="Heat fuel: not modelled", value=str(exc)))
    else:
        # The elements' "fuel" is kind gas inside the heat model, because the chamber's gas is
        # air; a reader of the report is told what heats the kiln
        kind = "electric" if fuel is ELECTRIC else fuel.kind
        rated = rated_fuel_from_spec(spec, fuel)
        if rated is not None:
            numbers["rated_fuel_flow"] = rated
            units["rated_fuel_flow"] = "kg/s"
            if fuel.hhv > 0.0:
                numbers["rated_input_kw"] = rated * fuel.hhv / 1000.0
                units["rated_input_kw"] = "kW"
        elif fuel is ELECTRIC:
            ew = _electric_rated_watts(spec)
            if ew is not None:
                numbers["rated_input_kw"] = ew / 1000.0
                units["rated_input_kw"] = "kW"
        else:
            oil_rate = _oil_drip_rate_kg_s(spec)
            if oil_rate is not None and fuel.net_dry > 0.0:
                numbers["rated_fuel_flow"] = oil_rate
                units["rated_fuel_flow"] = "kg/s"
                numbers["rated_input_kw"] = oil_rate * fuel.net_dry / 1000.0
                units["rated_input_kw"] = "kW"
        steps.append(Step(name="Heat fuel", value=fuel.name, reference=fuel.reference))

    try:
        geom = geometry_summary_from_spec(spec)
    except NotModelledError as exc:
        missing.append(MissingField(path="heat.geometry", reason=str(exc)))
        steps.append(Step(name="Heat cavity: not modelled", value=str(exc)))
    else:
        numbers["volume"] = geom.volume
        numbers["floor_area"] = geom.floor_area
        numbers["ambient_temperature"] = geom.ambient_k
        units["volume"] = "m**3"
        units["floor_area"] = "m**2"
        units["ambient_temperature"] = "K"
        steps.append(
            Step(
                name="Heat cavity",
                value=f"{geom.chamber_name} ({geom.plan}, {geom.roof_form}), {geom.volume:.3f} m^3",
            )
        )

    try:
        lo_load = load_from_spec(spec, end="least")
        nom_load = load_from_spec(spec, end="nominal")
        hi_load = load_from_spec(spec, end="most")
    except NotModelledError:
        pass
    else:
        bands["setting_mass"] = Band(lo=lo_load.mass, hi=hi_load.mass, nominal=nom_load.mass)
        units["setting_mass"] = "kg"
        steps.append(
            Step(
                name="Heat setting band",
                value=f"{lo_load.mass:.1f}–{hi_load.mass:.1f} kg (nominal {nom_load.mass:.1f} kg)",
                reference=nom_load.reference,
            )
        )

    try:
        target_k = target_from_spec(spec)
    except NotModelledError as exc:
        missing.append(MissingField(path="heat.target", reason=str(exc)))
    else:
        numbers["target_temperature"] = target_k
        units["target_temperature"] = "K"

    try:
        duration = firing_time_from_spec(spec)
    except NotModelledError as exc:
        missing.append(MissingField(path="heat.firing_time", reason=str(exc)))
    else:
        if duration is not None:
            numbers["firing_time"] = duration
            units["firing_time"] = "s"

    try:
        draft_in = draft_inputs_from_spec(spec)
    except NotModelledError as exc:
        missing.append(MissingField(path="heat.draft", reason=str(exc)))
    else:
        numbers["ambient_pressure"] = draft_in.pressure_pa
        units["ambient_pressure"] = "Pa"
        for item in draft_in.missing:
            missing.append(MissingField(path=f"heat.draft.{item}", reason="missing from KilnSpec"))

    try:
        path = draft_path_from_spec(spec)
    except NotModelledError:
        pass
    else:
        numbers["draft_elements"] = float(len(path.elements))
        units["draft_elements"] = "1"
        steps.extend(path.steps)

    if not numbers and missing:
        raise NotModelledError("; ".join(m.reason for m in missing))

    deduped = _dedupe_missing(missing)
    msg = (
        f"ready ({len(numbers)} SI metrics)"
        if not deduped
        else f"partial ({len(numbers)} SI metrics, {len(deduped)} missing)"
    )
    return V2HeatReport(
        kind=kind,
        completed=None if deduped else True,
        message=msg,
        numbers=numbers,
        bands=bands,
        units=units,
        missing=deduped,
        steps=tuple(steps),
    )


def _dedupe_missing(items: list[MissingField]) -> tuple[MissingField, ...]:
    seen: set[tuple[str, str]] = set()
    out: list[MissingField] = []
    for item in items:
        key = (item.path, item.reason)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return tuple(out)


def _ensure_model_path(spec: KilnSpec, model: ZoneModel) -> ZoneModel:
    if model.path is not None or model.elements is not None:
        return model
    try:
        path = draft_path_from_spec(spec)
    except NotModelledError:
        return model
    return replace(model, path=path)


def _resolve_firing_mode(
    spec: KilnSpec,
    model: ZoneModel,
    firing_mode: fi.Mode | None,
) -> fi.Mode:
    if firing_mode is not None:
        return firing_mode
    if model.elements is not None:
        return fi.MaxFire()
    rated = rated_fuel_from_spec(spec, model.products.fuel)
    if rated is not None and rated > 0.0:
        return fi.FixedInput(rated)
    oil_rate = _oil_drip_rate_kg_s(spec)
    if oil_rate is not None and oil_rate > 0.0:
        return fi.FixedInput(oil_rate)
    if model.path is not None:
        return fi.MaxFire()
    raise NotModelledError(
        f"{spec.id}: transient firing requires electric elements, rated burners, "
        "oil drips, or a natural-draft firebox path"
    )


MAX_FIRING_DURATION_S = 21.0 * 86_400.0  # 21 days (covers 7-14 d wood kilns + 1.35x headroom)


def _resolve_firing_limit(
    spec: KilnSpec,
    firing_limit_s: float | None,
    *,
    resolve: bool = False,
) -> float:
    if firing_limit_s is not None:
        if not math.isfinite(firing_limit_s) or firing_limit_s <= 0.0:
            raise NotModelledError(
                f"{spec.id}: firing duration must be positive (got {firing_limit_s})"
            )
        if firing_limit_s > MAX_FIRING_DURATION_S:
            raise NotModelledError(
                f"{spec.id}: firing duration {firing_limit_s:.0f} s exceeds maximum modelled "
                f"limit ({MAX_FIRING_DURATION_S:.0f} s)"
            )
        return float(firing_limit_s)
    limit = firing_time_from_spec(spec)
    if limit is not None and math.isfinite(limit) and limit > 0.0:
        resolved = max(float(limit) * 1.35, float(limit) + 1800.0) if resolve else float(limit)
        if resolved > MAX_FIRING_DURATION_S:
            raise NotModelledError(
                f"{spec.id}: firing duration {resolved:.0f} s exceeds maximum modelled "
                f"limit ({MAX_FIRING_DURATION_S:.0f} s)"
            )
        return resolved
    if resolve:
        return RESOLVED_DEFAULT_LIMIT_S
    raise NotModelledError(
        f"{spec.id}: firing duration is missing or non-positive "
        "(set firing.time or pass firing_limit_s)"
    )


def _aggregate_single_chamber_spec(spec: KilnSpec) -> KilnSpec:
    """Collapse a multi-chamber row into one volume-conserving enclosure for DAE fallback."""
    geom = geometry_summary_from_spec(spec)
    ch0 = spec.chambers[0]
    rfs = spec.roofs_over(ch0.name)
    rf0 = next((r for r in rfs if r.form != "floor-above"), None) or (
        spec.roofs[0] if spec.roofs else None
    )
    eff_len = max(geom.length, 0.5)
    eff_wid = max(geom.width, 0.4)
    eff_h = max(geom.height, 0.4)
    eff_rise = geom.roof_rise if geom.roof_form in ("vault", "dome") else 0.25 * eff_wid

    def _pt(v: float) -> Band:
        return Band(lo=v, hi=v, nominal=v)

    single_ch = replace(
        ch0,
        name="chamber",
        plan="rectangle",
        length=_pt(eff_len),
        width=_pt(eff_wid),
        diameter=None,
        x_from=_pt(0.0),
        z_floor=_pt(0.0),
        z_top=_pt(eff_h),
        within=(),
        outline=(),
        floor_stretches=(),
    )
    single_rf = (
        replace(
            rf0,
            name="roof",
            over=("chamber",),
            form="vault" if rf0.form == "floor-above" else (rf0.form or "vault"),
            spans="across",
            profile=None if eff_rise <= 0.5 * eff_wid else rf0.profile,
            rise=_pt(eff_rise),
            z_crown=_pt(eff_h + eff_rise),
            crosses=None,
            stations=(),
        )
        if rf0 is not None
        else RoofSpec(
            name="roof",
            over=("chamber",),
            form="vault",
            floor_of=None,
            profile=None,
            spans="across",
            springings=(),
            rise=_pt(eff_rise),
            z_crown=_pt(eff_h + eff_rise),
            x_crown=None,
            cover_thickness=None,
            cover_share=None,
            linings=(),
            crosses=None,
        )
    )
    fb_names = {fb.name for fb in spec.fireboxes}
    ch_names_set = {c.name for c in spec.chambers}
    rf_names_set = {r.name for r in spec.roofs}
    wl_names_set = {w.name for w in spec.walls}
    op_names_set = {o.name for o in spec.openings}
    cm_names_set = {c.name for c in spec.chimneys}
    rebound_ops = tuple(
        replace(
            op,
            host=op.host if op.host in fb_names else "chamber",
            joins=("outside", "chamber") if "outside" in op.joins else (),
        )
        for op in spec.openings
        if op.host is None
        or op.host in fb_names
        or op.host in ch_names_set
        or op.host in rf_names_set
        or op.host in wl_names_set
        or op.host in op_names_set
        or op.host in cm_names_set
    )
    rebound_fbs = tuple(replace(fb, fires=("chamber",), within=None) for fb in spec.fireboxes)
    rebound_bws = tuple(replace(bw, in_part="chamber") for bw in spec.bag_walls)
    rebound_fuels = tuple(replace(f, burns_in=("chamber",)) for f in spec.fuels)
    rebound_chms = tuple(replace(cm, rises_from="chamber") for cm in spec.chimneys)
    rebound_tgts = (
        tuple(replace(t, zone="chamber") for t in spec.firing.targets)
        if spec.firing is not None
        else ()
    )
    return replace(
        spec,
        climb=None,
        chambers=(single_ch,),
        roofs=(single_rf,),
        walls=(),
        flues=(),
        bag_walls=rebound_bws,
        fuels=rebound_fuels,
        openings=rebound_ops,
        fireboxes=rebound_fbs,
        chimneys=rebound_chms,
        firing=None if spec.firing is None else replace(spec.firing, targets=rebound_tgts),
    )


def _run_transient_firing(
    spec: KilnSpec,
    base_heat: V2HeatReport,
    *,
    firing_mode: fi.Mode | None,
    firing_limit_s: float | None,
    wood: Any,
    n_rays: int,
    resolve: bool = False,
) -> tuple[V2HeatReport, dict[str, FaceThermalProfile], fi.Firing, KilnSpec, ZoneModel]:
    fallback_steps: list[Step] = []

    def _fire_once(cur_spec: KilnSpec, cur_model: ZoneModel) -> fi.Firing:
        mode = _resolve_firing_mode(cur_spec, cur_model, firing_mode)
        limit = _resolve_firing_limit(cur_spec, firing_limit_s, resolve=resolve)
        try:
            target_k: float | None = target_from_spec(cur_spec)
        except NotModelledError:
            target_k = None
        sample = max(60.0, min(limit / 40.0, 600.0))
        targets = (target_k,) if target_k is not None else ()
        can_fallback = resolve and isinstance(mode, fi.MaxFire) and cur_model.elements is None
        reason = ""
        try:
            primary = fi.fire(
                cur_model,
                mode,
                limit,
                targets=targets,
                stop_at=target_k,
                sample=sample,
            )
            if (
                can_fallback
                and target_k is not None
                and float(primary.t_setting.max()) < target_k - 5.0
            ):
                reason = (
                    f"natural-draft MaxFire stalled at "
                    f"{float(primary.t_setting.max()) - 273.15:.0f} °C < "
                    f"{target_k - 273.15:.0f} °C"
                )
            else:
                return primary
        except fi.FiringError as exc:
            if not can_fallback:
                raise
            reason = f"natural-draft MaxFire error: {exc}"

        # Pure physics stoker sweep, then linear gas schedule if natural-draft MaxFire fails/stalls
        vol = max(float(base_heat.numbers.get("volume", 1.0)), 0.25)
        net_h = max(float(cur_model.products.net_heat), 5.0e6)
        best_cand: fi.Firing | None = None
        best_density = 0.0
        best_peak = -math.inf
        for density_w_m3 in (350.0e3, 180.0e3, 90.0e3):
            rate = (density_w_m3 * vol) / net_h
            try:
                cand = fi.fire(
                    cur_model,
                    fi.FixedInput(rate, air="stoker"),
                    limit,
                    targets=targets,
                    stop_at=target_k,
                    sample=sample,
                )
            except fi.FiringError:
                continue
            peak = float(cand.t_setting.max())
            if target_k is None or peak >= target_k - 5.0:
                best_cand, best_density = cand, density_w_m3
                break
            if peak > best_peak:
                best_peak, best_cand, best_density = peak, cand, density_w_m3
        if best_cand is not None:
            fallback_steps.append(
                Step(
                    name="Transient firing fallback",
                    value=f"Fixed stoker {best_density / 1e3:.0f} kW/m³",
                    formula="m_dot = (q_vol · V) / LHV_net",
                    inputs={
                        "reason": reason,
                        "volume": f"{vol:.3f} m³",
                        "density": f"{best_density / 1e3:.0f} kW/m³",
                    },
                    reference="kilndesigner.v2.report._run_transient_firing",
                )
            )
            return best_cand
        sched_top = max((target_k or 1558.15) + 40.0, 1273.15)
        sched_mode = fi.Schedule(
            "gas",
            ((0.0, cur_model.t_room + 150.0), (limit, sched_top)),
        )
        sched_cand = fi.fire(
            cur_model,
            sched_mode,
            limit,
            targets=targets,
            stop_at=target_k,
            sample=sample,
        )
        fallback_steps.append(
            Step(
                name="Transient firing fallback",
                value="Linear gas schedule",
                formula="T_gas(t) linear ramp from room+150 K to target+40 K",
                inputs={"reason": reason, "volume": f"{vol:.3f} m³"},
                reference="kilndesigner.v2.report._run_transient_firing",
            )
        )
        return sched_cand

    active_spec = spec
    if len(spec.chambers) == 1:
        load = load_from_spec(spec, end="nominal")
        model = _ensure_model_path(spec, heat_model_from_spec(spec, load, wood=wood, n_rays=n_rays))
        firing = _fire_once(active_spec, model)
    elif len(spec.chambers) > 6 and resolve:
        active_spec = _aggregate_single_chamber_spec(spec)
        load = load_from_spec(active_spec, end="nominal")
        model = _ensure_model_path(
            active_spec,
            heat_model_from_spec(active_spec, load, wood=wood, n_rays=n_rays),
        )
        firing = _fire_once(active_spec, model)
    else:
        try:
            loads = loads_from_spec(spec, end="nominal")
            model = series_model_from_spec(spec, loads, wood=wood, n_rays=max(1_000, n_rays // 2))
            firing = _fire_once(spec, model)
        except NotModelledError, fi.FiringError, rays.GeometryError, ValueError:
            if not resolve:
                raise
            active_spec = _aggregate_single_chamber_spec(spec)
            load = load_from_spec(active_spec, end="nominal")
            model = _ensure_model_path(
                active_spec,
                heat_model_from_spec(active_spec, load, wood=wood, n_rays=n_rays),
            )
            firing = _fire_once(active_spec, model)

    profiles = hot_profiles(model, firing, at="peak")

    numbers = dict(base_heat.numbers)
    numbers["peak_setting_temperature"] = float(firing.t_setting.max())
    numbers["peak_gas_temperature"] = float(firing.t_gas.max())
    numbers["firing_duration"] = float(firing.times[-1])
    numbers["energy_input"] = float(firing.energy["fuel heat"])
    numbers["fuel_kg"] = float(firing.fuel_kg)
    if "rated_input_kw" not in numbers and float(firing.times[-1]) > 0.0:
        numbers["rated_input_kw"] = (
            float(firing.energy["fuel heat"]) / float(firing.times[-1]) / 1000.0
        )

    units = dict(base_heat.units)
    units["peak_setting_temperature"] = "K"
    units["peak_gas_temperature"] = "K"
    units["firing_duration"] = "s"
    units["energy_input"] = "J"
    units["fuel_kg"] = "kg"
    if "rated_input_kw" in numbers:
        units["rated_input_kw"] = "kW"

    wall_steps = tuple(
        Step(
            name=f"Wall mean temperature ({face_name})",
            value=f"{prof.t_mean_k:.1f} K ({prof.t_mean_k - 273.15:.1f} °C)",
            formula="T_mean = Σ(T_cell · Δx) / ΣΔx over CellWall finite-volume cells",
            inputs={
                "t_hot": f"{prof.t_hot_k:.1f} K",
                "t_cold": f"{prof.t_cold_k:.1f} K",
                "peak_time": f"{prof.peak_time_s:.1f} s",
            },
            reference="kilndesigner.v2.hot.hot_profiles (ADR 0017 H8)",
        )
        for face_name, prof in profiles.items()
    )
    firing_note = firing.message or f"fired {float(firing.times[-1]):.0f} s"
    updated = replace(
        base_heat,
        completed=firing.completed,
        message=f"{base_heat.message}; {firing_note}",
        numbers=numbers,
        units=units,
        steps=(*base_heat.steps, *fallback_steps, *firing.steps, *wall_steps),
    )
    return updated, profiles, firing, active_spec, model


def _scale_inlet_k(el: draft_mod.Element, ratio: float) -> draft_mod.Element:
    if el.kind == "parallel":
        return replace(
            el,
            parts=tuple(tuple(_scale_inlet_k(x, ratio) for x in branch) for branch in el.parts),
        )
    if el.kind != "inlet":
        return el
    return replace(
        el,
        k=el.k * ratio,
        k_lo=None if el.k_lo is None else el.k_lo * ratio,
    )


def _compute_choice_sensitivity(
    choices: tuple[ResolvedChoice, ...],
    firing_record: fi.Firing | None,
    *,
    model: ZoneModel | None = None,
) -> tuple[dict[str, Any], ...]:
    if firing_record is None or len(firing_record.times) == 0 or model is None:
        return ()
    t_s = max(float(firing_record.times[-1]), 1.0)
    hours = t_s / 3600.0
    e_fuel = float(firing_record.energy.get("fuel heat", 0.0))
    e_flue = float(firing_record.energy.get("flue", 0.0))
    e_open = float(firing_record.energy.get("openings", 0.0))
    t_peak = max(float(firing_record.t_gas.max()), model.t_room + 100.0)
    t_mid = model.t_room + 0.65 * (t_peak - model.t_room)
    variations: list[tuple[str, str, float, float, str]] = []

    if model.path is not None:
        k_lo, k_hi = handbook_entrance_band()
        temps = dict.fromkeys((*model.path.zones, *(dst for _, dst in model.path.alias)), t_mid)
        r_lo = k_lo / draft_mod.SHARP_ENTRANCE
        r_hi = k_hi / draft_mod.SHARP_ENTRANCE
        path_lo = replace(
            model.path,
            elements=tuple(_scale_inlet_k(el, r_lo) for el in model.path.elements),
            alt=None,
        )
        path_hi = replace(
            model.path,
            elements=tuple(_scale_inlet_k(el, r_hi) for el in model.path.elements),
            alt=None,
        )
        d_base = draft_mod.draw(model.path, temps, model.products)
        d_lo = draft_mod.draw(path_lo, temps, model.products)
        d_hi = draft_mod.draw(path_hi, temps, model.products)
        if min(d_base.air, d_lo.air, d_hi.air) > 1e-9:  # pragma: no branch
            h1 = hours * (d_base.air / d_lo.air)
            h2 = hours * (d_base.air / d_hi.air)
            variations.append(
                (
                    "draft.handbook_k",
                    f"Multi-handbook inlet K ({k_lo:.2f}–{k_hi:.2f}, draft balance)",
                    min(h1, h2),
                    max(h1, h2),
                    "h",
                )
            )

    fuel = model.products.fuel
    if fuel.kind == "wood" and fuel.net_dry > 0.0:
        w_lo, w_hi = AIR_DRY_MOISTURE
        w_base = fuel.moisture
        nd = fuel.net_dry
        lhv_base = (1.0 - w_base) * nd - w_base * EVAPORATION_MJ_KG * 1.0e6
        lhv_lo = (1.0 - w_lo) * nd - w_lo * EVAPORATION_MJ_KG * 1.0e6
        lhv_hi = (1.0 - w_hi) * nd - w_hi * EVAPORATION_MJ_KG * 1.0e6
        path_key = next((c.path for c in choices if "moisture" in c.path), "fuel.moisture")
        h1 = hours * (lhv_base / lhv_lo)
        h2 = hours * (lhv_base / lhv_hi)
        variations.append(
            (
                path_key,
                f"Wood moisture ({w_lo:.0%}–{w_hi:.0%}, FAO UBET eq. 3)",
                min(h1, h2),
                max(h1, h2),
                "h",
            )
        )

    def _steady_wall_loss(scale: float) -> float:
        total = 0.0
        for f in model.faces:
            out = f.wall.outside
            if out.kind != "air" or out.surface is None or t_mid <= out.t_ambient:
                continue
            slabs = [Slab(ly.name, ly.thickness * scale, ly.conductivity) for ly in f.wall.layers]
            total += solve_wall(
                slabs,
                t_mid,
                out.t_ambient,
                out.surface,
                area=f.wall.area,
            ).heat_flow
        return total

    q_base = _steady_wall_loss(1.0)
    p_in = e_fuel / t_s
    eta = max(1.0 - e_flue / e_fuel, 0.15) if e_fuel > 0.0 else 0.0
    p_loss_fixed = q_base + e_open / t_s
    p_net_base = max(eta * p_in - p_loss_fixed, 0.15 * p_in) if e_fuel > 0.0 else 0.0
    if q_base > 0.0 and e_fuel > 0.0:
        q_thin = _steady_wall_loss(0.85)
        q_thick = _steady_wall_loss(1.15)
        p_net_thin = max(p_net_base - (q_thin - q_base), 0.15 * p_net_base)
        p_net_thick = max(p_net_base - (q_thick - q_base), 0.15 * p_net_base)
        h_thin = hours * (p_net_base / p_net_thin)
        h_thick = hours * (p_net_base / p_net_thick)
        wall_key = next(
            (c.path for c in choices if "thickness" in c.path or "walls" in c.path),
            "walls.thickness",
        )
        variations.append(
            (
                wall_key,
                "Masonry wall thickness (±15%, ASTM C680 steady loss)",
                min(h_thin, h_thick),
                max(h_thin, h_thick),
                "h",
            )
        )

    if e_fuel > 0.0 and (
        model.elements is not None
        or model.path is None
        or any("rating" in c.path or "power" in c.path for c in choices)
    ):
        p_net_lo = max(eta * (0.85 * p_in) - p_loss_fixed, 0.15 * p_net_base)
        p_net_hi = max(eta * (1.15 * p_in) - p_loss_fixed, 0.15 * p_net_base)
        h_lo_in = hours * (p_net_base / p_net_lo)
        h_hi_in = hours * (p_net_base / p_net_hi)
        input_key = next(
            (c.path for c in choices if "rating" in c.path or "power" in c.path),
            "heat.input",
        )
        variations.append(
            (
                input_key,
                "Heat input (±15%, energy balance)",
                min(h_lo_in, h_hi_in),
                max(h_lo_in, h_hi_in),
                "h",
            )
        )

    ranked = morris_choice_ranking(variations)
    return tuple(item.to_dict() for item in ranked)


def design_spec_with_firing(
    spec: KilnSpec,
    *,
    statics_fn: Callable[[KilnSpec], KilnStatics] | None = None,
    heat_fn: Callable[[KilnSpec], V2HeatReport] | None = None,
    run_firing: bool = True,
    firing_mode: fi.Mode | None = None,
    firing_limit_s: float | None = None,
    wood: Any = None,
    material_map: Mapping[str, str] | None = None,
    n_rays: int = 2_000,
    resolve: bool = False,
) -> tuple[V2Report, fi.Firing | None]:
    """Run v2 statics and heat for a ``KilnSpec``, also returning the transient ``Firing`` record.

    When ``resolve=True``, fills unprinted gaps explicitly via ``resolve_spec`` and records the
    full ``choices`` ledger, reference ``benchmarks``, spatial ``spatial_cones`` map, and
    choice ``sensitivity``. Keeps ``resolve=False`` strict by default.
    """
    res = resolve_spec(spec) if resolve else None
    statics_spec = res.spec if res is not None else spec
    heat_spec = (res.thermal_spec or res.spec) if res is not None else spec

    missing: list[MissingField] = list(statics_spec.missing)
    steps: list[Step] = []
    units: dict[str, str] = {
        "length": "m",
        "temperature": "K",
        "time": "s",
        "energy": "J",
        "power": "W",
        "force_per_length": "N/m",
    }

    profiles: dict[str, FaceThermalProfile] | None = None
    heat_report: V2HeatReport | None = None
    heat_exc: NotModelledError | None = None
    firing_record: fi.Firing | None = None
    heat_model: ZoneModel | None = None
    active_heat_spec = heat_spec

    if run_firing and heat_fn is None:
        try:
            base_heat = heat_report_from_spec(heat_spec, wood=wood)
        except NotModelledError as exc:
            heat_exc = exc
        else:
            try:
                (
                    heat_report,
                    profiles,
                    firing_record,
                    active_heat_spec,
                    heat_model,
                ) = _run_transient_firing(
                    heat_spec,
                    base_heat,
                    firing_mode=firing_mode,
                    firing_limit_s=firing_limit_s,
                    wood=wood,
                    n_rays=n_rays,
                    resolve=resolve,
                )
            except (NotModelledError, fi.FiringError, rays.GeometryError) as exc:
                reason = str(exc)
                heat_report = replace(
                    base_heat,
                    completed=None,
                    missing=_dedupe_missing(
                        [*base_heat.missing, MissingField(path="heat.firing", reason=reason)]
                    ),
                    steps=(*base_heat.steps, Step(name="Heat firing: not modelled", value=reason)),
                )

    statics_report: V2StaticsReport | None = None
    try:
        raw_statics = (
            statics_from_spec(
                statics_spec,
                profiles=profiles,
                material_map=material_map,
                allow_flat_roof=resolve,
            )
            if statics_fn is None
            else statics_fn(statics_spec)
        )
    except NotModelledError as exc:
        reason = str(exc)
        missing.append(MissingField(path="statics", reason=reason))
        steps.append(Step(name="Statics: not modelled", value=reason))
    else:
        statics_report = V2StaticsReport.from_kiln_statics(raw_statics)
        missing.extend(statics_report.missing)
        steps.extend(statics_report.steps)
        units.update({f"statics.{k}": u for k, u in statics_report.units.items()})

    if not (run_firing and heat_fn is None):
        try:
            heat_report = (
                heat_report_from_spec(heat_spec, wood=wood)
                if heat_fn is None
                else heat_fn(heat_spec)
            )
        except NotModelledError as exc:
            heat_exc = exc

    if heat_exc is not None:
        reason = str(heat_exc)
        missing.append(MissingField(path="heat", reason=reason))
        steps.append(Step(name="Heat: not modelled", value=reason))
    else:
        assert heat_report is not None
        missing.extend(heat_report.missing)
        steps.extend(heat_report.steps)
        units.update({f"heat.{k}": u for k, u in heat_report.units.items()})

    spatial_cones_dict: dict[str, Any] | None = None
    if firing_record is not None and len(firing_record.times) >= 2:
        t_amb = heat_report.numbers.get("ambient_temperature", 293.15) if heat_report else 293.15
        m_dot = max(float(np.mean(firing_record.fuel_rate)) * 12.0, 0.015)
        try:
            spatial = spatial_cones_from_firing(
                active_heat_spec,
                firing_record.times,
                firing_record.t_gas,
                mass_flow_kg_s=m_dot,
                ambient_k=t_amb,
            )
            spatial_cones_dict = spatial.to_dict()
        except ValueError, NotModelledError:  # pragma: no cover - defensive guard
            spatial_cones_dict = None

    prelim = V2Report(
        id=spec.id,
        name=spec.name,
        mode=spec.mode,
        statics=statics_report,
        heat=heat_report,
        missing=_dedupe_missing(missing),
        units=units,
        steps=tuple(steps),
        resolved=resolve,
    )
    choices_tuple = tuple(c.to_dict() for c in res.choices) if res is not None else ()
    bench_tuple = tuple(
        b.to_dict() for b in evaluate_benchmarks(statics_spec, prelim, firing_record)
    )
    sens_tuple = (
        _compute_choice_sensitivity(
            res.choices if res is not None else (),
            firing_record,
            model=heat_model,
        )
        if firing_record is not None
        else ()
    )
    cohort_dict: dict[str, Any] | None = None
    if heat_report is not None:
        try:
            cohort_dict = evaluate_reference_cohort(
                active_heat_spec,
                prelim,
                firing_record,
            ).to_dict()
        except NotModelledError, ValueError:  # pragma: no cover - defensive guard
            cohort_dict = None

    report = replace(
        prelim,
        choices=choices_tuple,
        benchmarks=bench_tuple,
        spatial_cones=spatial_cones_dict,
        sensitivity=sens_tuple,
        reference_cohort=cohort_dict,
    )
    return report, firing_record


def design_spec(
    spec: KilnSpec,
    *,
    statics_fn: Callable[[KilnSpec], KilnStatics] | None = None,
    heat_fn: Callable[[KilnSpec], V2HeatReport] | None = None,
    run_firing: bool = False,
    firing_mode: fi.Mode | None = None,
    firing_limit_s: float | None = None,
    wood: Any = None,
    material_map: Mapping[str, str] | None = None,
    n_rays: int = 2_000,
    resolve: bool = False,
) -> V2Report:
    """Run v2 statics and heat for a ``KilnSpec`` via injected or default ``from_spec`` adapters.

    When ``resolve=True``, fills unprinted engineering gaps explicitly via ``resolve_spec`` and
    includes the choice ledger, reference benchmarks, and spatial cone map. Keeps ``resolve=False``
    strict by default.
    """
    return design_spec_with_firing(
        spec,
        statics_fn=statics_fn,
        heat_fn=heat_fn,
        run_firing=run_firing,
        firing_mode=firing_mode,
        firing_limit_s=firing_limit_s,
        wood=wood,
        material_map=material_map,
        n_rays=n_rays,
        resolve=resolve,
    )[0]


__all__ = [
    "V2_ENGINE_VERSION",
    "V2HeatReport",
    "V2Report",
    "V2StaticsReport",
    "design_spec",
    "design_spec_with_firing",
    "heat_report_from_spec",
    "v2_build_key",
]
