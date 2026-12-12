"""V2 front door: unified report dataclasses and ``design_spec`` entry point (ADR 0017/0018)."""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat import firing as fi
from kilndesigner.v2.heat.from_spec import (
    draft_inputs_from_spec,
    draft_path_from_spec,
    firing_time_from_spec,
    fuel_from_spec,
    geometry_summary_from_spec,
    heat_model_from_spec,
    rated_fuel_from_spec,
    target_from_spec,
)
from kilndesigner.v2.heat.gas import ELECTRIC
from kilndesigner.v2.heat.setting import load_from_spec
from kilndesigner.v2.heat.zone import ZoneModel
from kilndesigner.v2.hot import FaceThermalProfile, hot_profiles
from kilndesigner.v2.spec import Band, KilnSpec, MissingField
from kilndesigner.v2.statics.from_spec import statics_from_spec
from kilndesigner.v2.statics.types import KilnStatics
from kilndesigner.working import Step

V2_ENGINE_VERSION = "2.0.0"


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
        units = dict.fromkeys(result.numbers, "N/m")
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
        }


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
        steps.append(Step(name="Heat fuel", value=fuel.name, reference=fuel.reference))

    try:
        geom = geometry_summary_from_spec(spec)
    except NotModelledError as exc:
        missing.append(MissingField(path="heat.geometry", reason=str(exc)))
        steps.append(Step(name="Heat geometry: not modelled", value=str(exc)))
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
    raise NotModelledError(
        f"{spec.id}: transient firing requires electric elements, rated burners, "
        "or an explicit firing_mode"
    )


def _resolve_firing_limit(spec: KilnSpec, firing_limit_s: float | None) -> float:
    limit = firing_limit_s if firing_limit_s is not None else firing_time_from_spec(spec)
    if limit is None or not math.isfinite(limit) or limit <= 0.0:
        raise NotModelledError(
            f"{spec.id}: firing duration is missing or non-positive "
            "(set firing.time or pass firing_limit_s)"
        )
    return float(limit)


def _run_transient_firing(
    spec: KilnSpec,
    base_heat: V2HeatReport,
    *,
    firing_mode: fi.Mode | None,
    firing_limit_s: float | None,
    wood: Any,
    n_rays: int,
) -> tuple[V2HeatReport, dict[str, FaceThermalProfile], fi.Firing]:
    load = load_from_spec(spec, end="nominal")
    model = heat_model_from_spec(spec, load, wood=wood, n_rays=n_rays)
    mode = _resolve_firing_mode(spec, model, firing_mode)
    limit = _resolve_firing_limit(spec, firing_limit_s)
    firing = fi.fire(model, mode, limit, sample=max(60.0, limit / 20.0))
    profiles = hot_profiles(model, firing, at="peak")

    numbers = dict(base_heat.numbers)
    numbers["peak_setting_temperature"] = float(firing.t_setting.max())
    numbers["peak_gas_temperature"] = float(firing.t_gas.max())
    numbers["firing_duration"] = float(firing.times[-1])
    numbers["energy_input"] = float(firing.energy["fuel heat"])

    units = dict(base_heat.units)
    units["peak_setting_temperature"] = "K"
    units["peak_gas_temperature"] = "K"
    units["firing_duration"] = "s"
    units["energy_input"] = "J"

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
        steps=(*base_heat.steps, *firing.steps, *wall_steps),
    )
    return updated, profiles, firing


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
) -> tuple[V2Report, fi.Firing | None]:
    """Run v2 statics and heat for a ``KilnSpec``, also returning the transient ``Firing`` record.

    When ``run_firing=True`` and ``heat_fn`` is ``None``, executes the transient DAE firing once,
    passes the resulting peak through-thickness ``hot_profiles`` into ``statics_from_spec``
    (unless ``statics_fn`` is injected), and returns ``(V2Report, Firing)`` so callers can
    persist time-series Parquet data without solving the firing twice. Any ``NotModelledError`` or
    ``FiringError`` is caught cleanly into ``missing`` with ``firing=None``.
    """
    missing: list[MissingField] = list(spec.missing)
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

    if run_firing and heat_fn is None:
        try:
            base_heat = heat_report_from_spec(spec, wood=wood)
        except NotModelledError as exc:
            heat_exc = exc
        else:
            try:
                heat_report, profiles, firing_record = _run_transient_firing(
                    spec,
                    base_heat,
                    firing_mode=firing_mode,
                    firing_limit_s=firing_limit_s,
                    wood=wood,
                    n_rays=n_rays,
                )
            except (NotModelledError, fi.FiringError) as exc:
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
            statics_from_spec(spec, profiles=profiles, material_map=material_map)
            if statics_fn is None
            else statics_fn(spec)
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
                heat_report_from_spec(spec, wood=wood) if heat_fn is None else heat_fn(spec)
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

    report = V2Report(
        id=spec.id,
        name=spec.name,
        mode=spec.mode,
        statics=statics_report,
        heat=heat_report,
        missing=_dedupe_missing(missing),
        units=units,
        steps=tuple(steps),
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
) -> V2Report:
    """Run v2 statics and heat for a ``KilnSpec`` via injected or default ``from_spec`` adapters.

    When ``run_firing=True`` and ``heat_fn`` is ``None``, also executes the transient DAE firing
    and passes the resulting peak through-thickness ``hot_profiles`` into ``statics_from_spec``
    (unless ``statics_fn`` is injected). Any ``NotModelledError`` raised by ``statics_fn``,
    ``heat_fn``, or transient firing is caught and recorded cleanly in ``missing``.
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
