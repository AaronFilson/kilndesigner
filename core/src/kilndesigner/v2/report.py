"""V2 front door: unified report dataclasses and ``design_spec`` entry point (ADR 0017/0018)."""

from __future__ import annotations

import importlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.spec import Band, KilnSpec, MissingField
from kilndesigner.v2.statics.kiln import KilnStatics
from kilndesigner.working import Step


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


def _default_adapter(module_name: str, label: str) -> Callable[[KilnSpec], Any]:
    module = importlib.import_module(module_name)
    fn = getattr(module, "from_spec", None)
    if callable(fn):
        return cast("Callable[[KilnSpec], Any]", fn)
    raise NotModelledError(f"{label} from_spec adapter is not available yet")


def _dedupe_missing(items: list[MissingField]) -> tuple[MissingField, ...]:
    seen: set[tuple[str, str]] = set()
    out: list[MissingField] = []
    for item in items:
        key = (item.path, item.reason)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return tuple(out)


def design_spec(
    spec: KilnSpec,
    *,
    statics_fn: Callable[[KilnSpec], KilnStatics] | None = None,
    heat_fn: Callable[[KilnSpec], V2HeatReport] | None = None,
) -> V2Report:
    """Run v2 statics and heat for a ``KilnSpec`` via injected or default ``from_spec`` adapters.

    Any ``NotModelledError`` raised by ``statics_fn`` or ``heat_fn`` (or missing default
    adapters) is caught and recorded cleanly in ``V2Report.missing``.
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

    statics_report: V2StaticsReport | None = None
    try:
        run_statics = (
            statics_fn
            if statics_fn is not None
            else _default_adapter("kilndesigner.v2.statics.kiln", "statics")
        )
        raw_statics = run_statics(spec)
    except NotModelledError as exc:
        reason = str(exc)
        missing.append(MissingField(path="statics", reason=reason))
        steps.append(Step(name="Statics: not modelled", value=reason))
    else:
        statics_report = V2StaticsReport.from_kiln_statics(raw_statics)
        missing.extend(statics_report.missing)
        steps.extend(statics_report.steps)
        units.update({f"statics.{k}": u for k, u in statics_report.units.items()})

    heat_report: V2HeatReport | None = None
    try:
        run_heat = (
            heat_fn
            if heat_fn is not None
            else _default_adapter("kilndesigner.v2.heat.kiln", "heat")
        )
        raw_heat = run_heat(spec)
    except NotModelledError as exc:
        reason = str(exc)
        missing.append(MissingField(path="heat", reason=reason))
        steps.append(Step(name="Heat: not modelled", value=reason))
    else:
        heat_report = raw_heat
        missing.extend(raw_heat.missing)
        steps.extend(raw_heat.steps)
        units.update({f"heat.{k}": u for k, u in raw_heat.units.items()})

    return V2Report(
        id=spec.id,
        name=spec.name,
        mode=spec.mode,
        statics=statics_report,
        heat=heat_report,
        missing=_dedupe_missing(missing),
        units=units,
        steps=tuple(steps),
    )


__all__ = [
    "V2HeatReport",
    "V2Report",
    "V2StaticsReport",
    "design_spec",
]
