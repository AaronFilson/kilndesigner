"""Concrete foundation, bearing pressure, and slab spalling analysis (ADR 0017 / EN 1992-1-2).

Evaluates kiln footprint, masonry dead load (via ``bom_from_spec``), foundation bearing pressure
(kPa), steady slab-interface temperature, concrete specific heat via
``kilndesigner.thermal.concrete.concrete_cp`` (BS EN 1992-1-2:2004 §3.3.2), air-gap ventilation
guidance, and spalling risk without inventing rules for kilns on ground, fireboxes, or cars.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from kilndesigner.library import Material, materials
from kilndesigner.thermal.concrete import CONCRETE_CP_SOURCE, concrete_cp
from kilndesigner.v2.bom import V2Bom, bom_from_spec
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.geometry import GeometryPreview, geometry_preview_from_spec
from kilndesigner.v2.heat.from_spec import target_from_spec
from kilndesigner.v2.report import V2Report
from kilndesigner.v2.spec import Band, ChamberSpec, KilnSpec, MissingField

type SpallingRisk = Literal["none", "caution", "high", "not_applicable"]

_GRAVITY_M_S2 = 9.80665
_DEFAULT_AMBIENT_K = 294.15
_DRY_SOIL_K_W_MK = 1.0  # Lienhard Table A.2 dry mineral soil (ground.py DRY)
_FALLBACK_MASONRY_K_W_MK = 1.0
_FALLBACK_EXT_H_W_M2K = 8.0
_EN_TEMP_MIN_C = 20.0
_EN_TEMP_MAX_C = 1200.0
_SPALLING_CAUTION_C = 100.0
_SPALLING_HIGH_C = 200.0

_CONCRETE_SLAB_TOKENS = frozenset(
    {
        "concrete",
        "slab",
        "pad",
        "concrete-pad",
        "concrete-slab",
    }
)


@dataclass(frozen=True)
class FoundationAnalysis:
    """Foundation bearing and concrete-slab thermal spalling summary for one ``KilnSpec``."""

    id: str
    name: str
    floor_below: str | None
    is_concrete_slab: bool
    footprint_m2: float | None
    estimated_dead_load_kg: float | None
    bearing_pressure_kpa: float | None
    underside_temp_c: float | None
    concrete_cp_j_kg_k: float | None
    moisture_pct: float
    air_gap_recommended: bool
    spalling_risk: SpallingRisk
    missing: tuple[MissingField, ...]
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize this foundation analysis to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "floor_below": self.floor_below,
            "is_concrete_slab": self.is_concrete_slab,
            "footprint_m2": self.footprint_m2,
            "estimated_dead_load_kg": self.estimated_dead_load_kg,
            "bearing_pressure_kpa": self.bearing_pressure_kpa,
            "underside_temp_c": self.underside_temp_c,
            "concrete_cp_j_kg_k": self.concrete_cp_j_kg_k,
            "moisture_pct": self.moisture_pct,
            "air_gap_recommended": self.air_gap_recommended,
            "spalling_risk": self.spalling_risk,
            "missing": [{"path": m.path, "reason": m.reason} for m in self.missing],
            "notes": list(self.notes),
        }


def _band_positive(band: Band | None) -> float | None:
    if band is None:
        return None
    val = band.nominal if band.nominal is not None else band.point
    if not math.isfinite(val) or val <= 0.0:
        return None
    return float(val)


def _norm_token(token: str) -> str:
    return token.strip().lower().replace("_", "-")


def _is_concrete_tokens(tokens: tuple[str, ...]) -> bool:
    return any(_norm_token(tok) in _CONCRETE_SLAB_TOKENS for tok in tokens)


def _select_foundation_chamber(spec: KilnSpec) -> ChamberSpec | None:
    if not spec.chambers:
        return None
    for ch in spec.chambers:
        if _is_concrete_tokens(ch.floor_below):
            return ch
    for ch in spec.chambers:
        if ch.holds != "fire" and not ch.within:
            return ch
    return spec.chambers[0]


def _footprint_from_preview(geom: GeometryPreview) -> float | None:
    if geom.plan_bounds is None:
        return None
    dx = geom.plan_bounds["max_x"] - geom.plan_bounds["min_x"]
    dy = geom.plan_bounds["max_y"] - geom.plan_bounds["min_y"]
    if not (math.isfinite(dx) and math.isfinite(dy) and dx > 0.0 and dy > 0.0):
        return None
    return float(dx * dy)


def _parse_kelvin_str(raw: str | None) -> float | None:
    if not raw:
        return None
    head = raw.strip().split()[0]
    try:
        val = float(head)
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _floor_temp_from_report(report: V2Report | None) -> float | None:
    if report is None or report.heat is None:
        return None
    for step in report.heat.steps:
        if "floor" in step.name.lower() and "t_cold" in step.inputs:
            t_k = _parse_kelvin_str(step.inputs.get("t_cold"))
            if t_k is not None:
                return t_k - 273.15
    return None


def _resolve_target_k(spec: KilnSpec, report: V2Report | None) -> float | None:
    if report is not None and report.heat is not None:
        t_val = report.heat.numbers.get("target_temperature")
        if t_val is not None and math.isfinite(t_val) and t_val > 0.0:
            return float(t_val)
    try:
        return float(target_from_spec(spec))
    except NotModelledError:
        return None


def _resolve_ambient_k(spec: KilnSpec, report: V2Report | None) -> float:
    if report is not None and report.heat is not None:
        t_amb = report.heat.numbers.get("ambient_temperature")
        if t_amb is not None and math.isfinite(t_amb) and t_amb > 0.0:
            return float(t_amb)
    if spec.site is not None and spec.site.ambient is not None:
        amb = spec.site.ambient.point
        if math.isfinite(amb) and amb > 0.0:
            return float(amb)
    return _DEFAULT_AMBIENT_K


def _floor_thermal_resistance(
    ch: ChamberSpec,
    t_mid_k: float,
    mats: dict[str, Material],
    notes: list[str],
) -> float | None:
    if ch.floor_lining is not None and ch.floor_lining.layers:
        r_total = 0.0
        used_fallback_k = False
        for layer in ch.floor_lining.layers:
            thick = _band_positive(layer.thickness)
            if thick is None:
                continue
            mat_obj: Material | None = None
            if layer.library is not None and layer.library in mats:
                mat_obj = mats[layer.library]
            elif layer.material in mats:
                mat_obj = mats[layer.material]
            if mat_obj is not None:
                k_val = mat_obj.k.k(t_mid_k)
            else:
                k_val = _FALLBACK_MASONRY_K_W_MK
                used_fallback_k = True
            r_total += thick / k_val
        if r_total > 0.0:
            if used_fallback_k:
                notes.append(
                    "One or more floor lining materials are not in the library; "
                    f"used fallback k = {_FALLBACK_MASONRY_K_W_MK:.1f} W/(m·K)."
                )
            return r_total

    t_floor = _band_positive(ch.floor_thickness)
    if t_floor is None and ch.floor_lining is not None:
        t_floor = _band_positive(ch.floor_lining.known_thickness)
    if t_floor is not None:
        notes.append(
            "Floor lining layers lack library thermal data; "
            f"estimated R-value using k = {_FALLBACK_MASONRY_K_W_MK:.1f} W/(m·K)."
        )
        return t_floor / _FALLBACK_MASONRY_K_W_MK
    return None


def foundation_from_spec(
    spec: KilnSpec,
    *,
    preview: GeometryPreview | None = None,
    bom: V2Bom | None = None,
    report: V2Report | None = None,
    moisture_pct: float = 3.0,
) -> FoundationAnalysis:
    """Analyze foundation bearing load and concrete-slab thermal spalling for a ``KilnSpec``."""
    if not math.isfinite(moisture_pct) or not (0.0 <= moisture_pct <= 10.0):
        raise ValueError(
            f"moisture content {moisture_pct!r} % is outside EN 1992-1-2 range [0, 10] %"
        )

    geom = preview if preview is not None else geometry_preview_from_spec(spec)
    bom_obj = bom if bom is not None else bom_from_spec(spec, preview=geom)

    missing: list[MissingField] = []
    notes: list[str] = []

    footprint_m2 = _footprint_from_preview(geom)
    if footprint_m2 is None:
        missing.append(
            MissingField(
                path="foundation.footprint",
                reason="plan geometry bounds are incomplete for foundation footprint",
            )
        )

    dead_load_kg: float | None = bom_obj.total_mass_kg if bom_obj.total_mass_kg > 0.0 else None
    if dead_load_kg is None:
        missing.append(
            MissingField(
                path="foundation.dead_load",
                reason="masonry dead load could not be quantified from BOM",
            )
        )

    bearing_kpa: float | None = None
    if footprint_m2 is not None and dead_load_kg is not None:
        bearing_kpa = (dead_load_kg * _GRAVITY_M_S2 / footprint_m2) / 1000.0

    ch = _select_foundation_chamber(spec)
    if ch is None:
        missing.append(MissingField(path="chambers", reason="no chamber defined in KilnSpec"))
        notes.append("No chamber defined; foundation analysis skipped.")
        return FoundationAnalysis(
            id=spec.id,
            name=spec.name,
            floor_below=None,
            is_concrete_slab=False,
            footprint_m2=footprint_m2,
            estimated_dead_load_kg=dead_load_kg,
            bearing_pressure_kpa=bearing_kpa,
            underside_temp_c=None,
            concrete_cp_j_kg_k=None,
            moisture_pct=float(moisture_pct),
            air_gap_recommended=False,
            spalling_risk="not_applicable",
            missing=tuple(missing),
            notes=tuple(notes),
        )

    floor_below_str = ", ".join(ch.floor_below) if ch.floor_below else None
    is_slab = _is_concrete_tokens(ch.floor_below)
    if not is_slab:
        if floor_below_str is None:
            missing.append(
                MissingField(
                    path=f"{ch.name}.floor.below",
                    reason="floor.below is not specified; concrete slab cannot be assumed",
                )
            )
            notes.append("Floor support is unspecified; concrete slab spalling check skipped.")
        else:
            notes.append(
                f"Floor support is {floor_below_str!r} (not a concrete slab); "
                "concrete spalling analysis is not applicable."
            )
        return FoundationAnalysis(
            id=spec.id,
            name=spec.name,
            floor_below=floor_below_str,
            is_concrete_slab=False,
            footprint_m2=footprint_m2,
            estimated_dead_load_kg=dead_load_kg,
            bearing_pressure_kpa=bearing_kpa,
            underside_temp_c=None,
            concrete_cp_j_kg_k=None,
            moisture_pct=float(moisture_pct),
            air_gap_recommended=False,
            spalling_risk="not_applicable",
            missing=tuple(missing),
            notes=tuple(notes),
        )

    # Concrete slab thermal analysis.
    underside_temp_c = _floor_temp_from_report(report)
    if underside_temp_c is not None:
        notes.append("Slab interface temperature extracted from transient floor thermal profile.")
    else:
        target_k = _resolve_target_k(spec, report)
        ambient_k = _resolve_ambient_k(spec, report)
        if target_k is None:
            missing.append(
                MissingField(
                    path="foundation.target_temperature",
                    reason="firing target temperature is not given for slab thermal estimate",
                )
            )
        else:
            t_mid_k = 0.5 * (target_k + ambient_k)
            r_floor = _floor_thermal_resistance(ch, t_mid_k, materials(), notes)
            if r_floor is None:
                missing.append(
                    MissingField(
                        path=f"{ch.name}.floor.thickness",
                        reason="floor lining thickness is not given for slab thermal estimate",
                    )
                )
            else:
                if footprint_m2 is not None and footprint_m2 > 0.0:
                    d_eq = math.sqrt(4.0 * footprint_m2 / math.pi)
                    h_soil = 8.0 * _DRY_SOIL_K_W_MK / (math.pi * d_eq)
                    r_ext = 1.0 / h_soil
                else:
                    r_ext = 1.0 / _FALLBACK_EXT_H_W_M2K
                t_raw_c = (ambient_k - 273.15) + (target_k - ambient_k) * (
                    r_ext / (r_floor + r_ext)
                )
                underside_temp_c = min(max(t_raw_c, _EN_TEMP_MIN_C), _EN_TEMP_MAX_C)
                notes.append(
                    "Slab interface temperature estimated from 1D steady floor R-value against "
                    "semi-infinite dry soil disc conductance (Incropera Table 4.1 case 10)."
                )

    if underside_temp_c is None:
        return FoundationAnalysis(
            id=spec.id,
            name=spec.name,
            floor_below=floor_below_str,
            is_concrete_slab=True,
            footprint_m2=footprint_m2,
            estimated_dead_load_kg=dead_load_kg,
            bearing_pressure_kpa=bearing_kpa,
            underside_temp_c=None,
            concrete_cp_j_kg_k=None,
            moisture_pct=float(moisture_pct),
            air_gap_recommended=False,
            spalling_risk="not_applicable",
            missing=tuple(missing),
            notes=tuple(notes),
        )

    clamped_temp_c = min(max(underside_temp_c, _EN_TEMP_MIN_C), _EN_TEMP_MAX_C)
    if not math.isclose(clamped_temp_c, underside_temp_c, abs_tol=1e-9):
        notes.append(
            f"Slab temperature {underside_temp_c:.1f} °C clamped to EN 1992-1-2 "
            f"[{_EN_TEMP_MIN_C:g}, {_EN_TEMP_MAX_C:g}] °C range ({clamped_temp_c:.1f} °C)."
        )
        underside_temp_c = clamped_temp_c

    cp_j_kg_k = concrete_cp(underside_temp_c, moisture_pct)

    if underside_temp_c <= _SPALLING_CAUTION_C:
        spalling_risk: SpallingRisk = "none"
        air_gap = False
        notes.append(
            f"Slab interface {underside_temp_c:.1f} °C ≤ 100 °C (below EN 1992-1-2 §3.3.2 "
            f"100–200 °C moisture evaporation peak; {CONCRETE_CP_SOURCE})."
        )
    elif underside_temp_c <= _SPALLING_HIGH_C:
        spalling_risk = "caution"
        air_gap = True
        notes.append(
            f"Slab interface {underside_temp_c:.1f} °C lies in the 100–200 °C EN 1992-1-2 §3.3.2 "
            "moisture evaporation peak: provide a ventilated air gap (e.g. open-core block course) "
            "to limit steam pressure and spalling."
        )
    else:
        spalling_risk = "high"
        air_gap = True
        notes.append(
            f"Slab interface {underside_temp_c:.1f} °C > 200 °C (past EN 1992-1-2 §3.3.2 moisture "
            "peak and ACI 349 150 °F / 65 °C long-term warning): ventilated air gap and extra "
            "under-floor insulation are strongly recommended."
        )

    return FoundationAnalysis(
        id=spec.id,
        name=spec.name,
        floor_below=floor_below_str,
        is_concrete_slab=True,
        footprint_m2=footprint_m2,
        estimated_dead_load_kg=dead_load_kg,
        bearing_pressure_kpa=bearing_kpa,
        underside_temp_c=underside_temp_c,
        concrete_cp_j_kg_k=cp_j_kg_k,
        moisture_pct=float(moisture_pct),
        air_gap_recommended=air_gap,
        spalling_risk=spalling_risk,
        missing=tuple(missing),
        notes=tuple(notes),
    )


__all__ = ["FoundationAnalysis", "SpallingRisk", "foundation_from_spec"]
