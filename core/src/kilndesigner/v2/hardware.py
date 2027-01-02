"""Pure-``KilnSpec`` hardware and utility supply sizing (ADR 0017 / ADR 0018).

Sizes structural steel restraints (buckstay channels/angles, threaded tie-rods, and
circular steel bands) from ``v2`` statics thrust, electric heating elements and NEC
210.20(A) continuous-duty supply circuits from ``library.alloys()`` and ``design_spec``,
and gas burner / propane cylinder / ASME tank supply from ``data/gas.yaml`` and
``v2.heat.burners`` without importing v1 or surface packages.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

import numpy as np
import yaml

from kilndesigner.library import Alloy, alloys, awg_diameter
from kilndesigner.units import Q_, si
from kilndesigner.v2.codes import (
    NEC_CONDUCTORS,
    STANDARD_BREAKERS,
    ZINC_MELT_C,
    allowable_binding_stress_pa,
    check_forced_air_blower,
    select_nfpa54_pipe,
    size_nec_branch_circuit,
    size_orifice_drill,
    steel_yield_factor,
)
from kilndesigner.v2.geometry import GeometryPreview, geometry_preview_from_spec
from kilndesigner.v2.heat import burners
from kilndesigner.v2.heat.constants import CONTINUOUS_FRACTION
from kilndesigner.v2.report import V2Report, design_spec
from kilndesigner.v2.spec import BurnersSpec, ChamberSpec, ElementsSpec, KilnSpec

_ALLOWABLE_BINDING_STRESS_PA = 12_000.0 * 6_894.757_293_168_361  # HarbisonWalker 12,000 psi
_ALLOWABLE_BINDING_STRESS_MPA = _ALLOWABLE_BINDING_STRESS_PA / 1e6
_IN3_TO_M3 = 1.6387064e-5
_IN2_TO_M2 = 6.4516e-4
_M3_TO_FT3 = 35.314_666_721_488_59
_DEFAULT_PROPANE_PRESSURE_PSI = 10.0
_DEFAULT_POWER_DENSITY_W_M3 = 55_000.0  # ~1.56 kW/ft3 (Olsen p. 256: 1.5–2.07 kW/ft3)
_DEFAULT_TARGET_K = 1558.15  # Cone 10 at 60 C/h

# Standard AISC equal-leg angles & channels ordered by geometric-axis section modulus Sx (in^3)
# from docs/research/kiln-hardware.md §4.7.1 (AISC Shapes Database v16.0).
_STRUCTURAL_SECTIONS: tuple[tuple[str, float], ...] = (
    ("L2×2×1/4", 0.244),
    ("L3×3×1/4", 0.569),
    ("L3×3×3/8", 0.825),
    ("C3×4.1", 1.10),
    ("C4×5.4", 1.92),
    ("C5×6.7", 2.99),
    ("C6×8.2", 4.35),
    ("C8×11.5", 8.14),
    ("2×C8×11.5", 16.28),
)

# UNC threaded rod sizes from docs/research/kiln-hardware.md §4.7.3 (Fastenal / ASME B1.1).
# Tuple: (label, nominal_diameter_mm, tensile_stress_area_in2)
_UNC_TIE_RODS: tuple[tuple[str, float, float], ...] = (
    ("3/8 in UNC", 9.525, 0.0775),
    ("1/2 in UNC", 12.700, 0.1419),
    ("5/8 in UNC", 15.875, 0.226),
    ("3/4 in UNC", 19.050, 0.334),
    ("7/8 in UNC", 22.225, 0.462),
    ("1 in UNC", 25.400, 0.606),
    ("1-1/4 in UNC", 31.750, 0.969),
    ("1-1/2 in UNC", 38.100, 1.405),
)

# Flat bar bands for round/dome kilns from docs/research/kiln-hardware.md §4.7.2.
# Tuple: (label, width_mm, thickness_mm, area_mm2)
_STEEL_BAND_BARS: tuple[tuple[str, float, float, float], ...] = (
    ("3/16×2 in flat bar", 50.8, 4.7625, 241.94),
    ("1/4×2 in flat bar", 50.8, 6.35, 322.58),
    ("1/4×3 in flat bar", 76.2, 6.35, 483.87),
    ("1/4×4 in flat bar", 101.6, 6.35, 645.16),
    ("3/8×4 in flat bar", 101.6, 9.525, 967.74),
    ("1/2×6 in flat bar", 152.4, 12.70, 1935.48),
)

# Re-exported from v2.codes for backward compatibility.
_STANDARD_BREAKERS: tuple[int, ...] = STANDARD_BREAKERS
_NEC_CONDUCTORS: tuple[tuple[str, float], ...] = NEC_CONDUCTORS

_EARTH_OR_MASONRY_RESTRAINTS = frozenset(
    {"earth", "hillside", "buttresses", "battered-walls", "mortared-masonry"}
)
_STEEL_RESTRAINTS = frozenset(
    {"steel-frame", "iron-bands", "tie-rods", "bracing", "building-frame"}
)
_GAS_FUEL_KINDS = frozenset({"propane", "natural-gas", "natural_gas", "methane", "lp", "butane"})
_NATURAL_GAS_KINDS = frozenset({"natural-gas", "natural_gas", "methane"})


@dataclass(frozen=True)
class SteelBandSizing:
    """Circular tension band recommendation for round or domed kilns."""

    count: int
    width_mm: float
    thickness_mm: float
    tension_n: float
    section: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize circular band sizing to a JSON-compatible dictionary."""
        return {
            "count": self.count,
            "width_mm": self.width_mm,
            "thickness_mm": self.thickness_mm,
            "tension_n": self.tension_n,
            "section": self.section,
        }


@dataclass(frozen=True)
class SteelSizing:
    """Structural steel restraint sizing (buckstays, tie-rods, or circular steel bands)."""

    restraint_kind: str
    thrust_n_per_m: float
    buckstay_section: str | None
    buckstay_count: int
    buckstay_spacing_m: float | None
    tie_rod_diameter_mm: float | None
    tie_rod_nominal: str | None
    tie_rod_tension_n: float
    tie_rod_count: int
    bands: SteelBandSizing | None
    allowable_stress_mpa: float
    steel_temp_c: float = 150.0
    yield_factor: float = 1.0
    yield_factor_ky: float = 1.0
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize structural steel sizing to a JSON-compatible dictionary."""
        return {
            "restraint_kind": self.restraint_kind,
            "thrust_n_per_m": self.thrust_n_per_m,
            "buckstay_section": self.buckstay_section,
            "buckstay_count": self.buckstay_count,
            "buckstay_spacing_m": self.buckstay_spacing_m,
            "tie_rod_diameter_mm": self.tie_rod_diameter_mm,
            "tie_rod_nominal": self.tie_rod_nominal,
            "tie_rod_tension_n": self.tie_rod_tension_n,
            "tie_rod_count": self.tie_rod_count,
            "bands": None if self.bands is None else self.bands.to_dict(),
            "allowable_stress_mpa": self.allowable_stress_mpa,
            "steel_temp_c": self.steel_temp_c,
            "yield_factor": self.yield_factor,
            "yield_factor_ky": self.yield_factor_ky,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class ElectricSizing:
    """Resistance element wire and NEC 125% branch-circuit sizing for electric kilns."""

    power_w: float
    voltage_v: float
    phases: int
    alloy_id: str
    wire_diameter_mm: float
    awg: int
    surface_load_w_cm2: float
    element_count: int
    element_resistance_ohm: float
    wire_length_m: float
    line_current_a: float
    required_ampacity_a: float
    breaker_amps: int
    supply_awg: str
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize electric element and supply sizing to a JSON-compatible dictionary."""
        return {
            "power_w": self.power_w,
            "voltage_v": self.voltage_v,
            "phases": self.phases,
            "alloy_id": self.alloy_id,
            "wire_diameter_mm": self.wire_diameter_mm,
            "awg": self.awg,
            "surface_load_w_cm2": self.surface_load_w_cm2,
            "element_count": self.element_count,
            "element_resistance_ohm": self.element_resistance_ohm,
            "wire_length_m": self.wire_length_m,
            "line_current_a": self.line_current_a,
            "required_ampacity_a": self.required_ampacity_a,
            "breaker_amps": self.breaker_amps,
            "supply_awg": self.supply_awg,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class GasSupplySizing:
    """Gas burner input and propane cylinder / ASME tank supply sizing."""

    fuel_kind: str
    burner_model: str | None
    burner_type: str
    burner_count: int
    rated_btu_hr_each: float
    total_btu_hr: float
    manifold_pressure_psi: float | None
    manifold_pressure_in_wc: float | None
    ambient_temp_f: float
    cylinder_capacity_btu_hr: float | None
    cylinders_100lb: int | None
    recommended_tank_gallons: int | None
    tank_capacity_btu_hr: float | None
    nfpa54_pipe_size: str | None = None
    recommended_orifice: str | None = None
    blower_cfm: float | None = None
    blower_static_in_wc: float | None = None
    zinc_fume_warning: bool = False
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize gas burner and supply sizing to a JSON-compatible dictionary."""
        return {
            "fuel_kind": self.fuel_kind,
            "burner_model": self.burner_model,
            "burner_type": self.burner_type,
            "burner_count": self.burner_count,
            "rated_btu_hr_each": self.rated_btu_hr_each,
            "total_btu_hr": self.total_btu_hr,
            "manifold_pressure_psi": self.manifold_pressure_psi,
            "manifold_pressure_in_wc": self.manifold_pressure_in_wc,
            "ambient_temp_f": self.ambient_temp_f,
            "cylinder_capacity_btu_hr": self.cylinder_capacity_btu_hr,
            "cylinders_100lb": self.cylinders_100lb,
            "recommended_tank_gallons": self.recommended_tank_gallons,
            "tank_capacity_btu_hr": self.tank_capacity_btu_hr,
            "nfpa54_pipe_size": self.nfpa54_pipe_size,
            "recommended_orifice": self.recommended_orifice,
            "blower_cfm": self.blower_cfm,
            "blower_static_in_wc": self.blower_static_in_wc,
            "zinc_fume_warning": self.zinc_fume_warning,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class V2HardwareSizing:
    """Aggregated hardware, structural steel, electrical, and gas supply sizing for a kiln."""

    id: str
    name: str
    firing_kind: str
    steel: SteelSizing | None = None
    electric: ElectricSizing | None = None
    gas: GasSupplySizing | None = None
    zinc_fume_warning: bool = False
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize complete hardware sizing to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "firing_kind": self.firing_kind,
            "steel": None if self.steel is None else self.steel.to_dict(),
            "electric": None if self.electric is None else self.electric.to_dict(),
            "gas": None if self.gas is None else self.gas.to_dict(),
            "zinc_fume_warning": self.zinc_fume_warning,
            "notes": list(self.notes),
        }


@cache
def _gas_data() -> dict[str, Any]:
    text = resources.files("kilndesigner.data").joinpath("gas.yaml").read_text(encoding="utf-8")
    loaded: dict[str, Any] = yaml.safe_load(text)
    return loaded


def _finite_pos(val: float | None) -> float | None:
    if val is None or not math.isfinite(val) or val <= 0.0:
        return None
    return float(val)


def _firing_kind(spec: KilnSpec) -> str:
    has_el = bool(spec.elements)
    has_gas = bool(spec.burners) or any(f.fuel_kind in _GAS_FUEL_KINDS for f in spec.fuels)
    has_fire = bool(spec.fireboxes) or bool(spec.oil_drips)
    has_wood = any(f.fuel_kind == "wood" for f in spec.fuels)
    has_oil = bool(spec.oil_drips) or any(f.fuel_kind == "oil" for f in spec.fuels)
    if has_el and (has_gas or has_fire or has_wood):
        return "hybrid"
    if has_el:
        return "electric"
    if has_gas:
        return "gas"
    if has_wood:
        return "wood"
    if has_oil:
        return "oil"
    if spec.fuels:
        return spec.fuels[0].fuel_kind or "solid"
    if has_fire:
        return "wood"
    return "unknown"


def _extract_thrust_n_per_m(report: V2Report) -> float:
    if report.statics is None:
        return 0.0
    vals = [
        float(v)
        for k, v in report.statics.numbers.items()
        if "thermal growth" not in k and math.isfinite(v) and v >= 0.0
    ]
    return max(vals, default=0.0)


def _primary_chamber(spec: KilnSpec) -> ChamberSpec | None:
    if not spec.chambers:
        return None
    for ch in spec.chambers:
        if ch.holds != "fire" and not ch.within:
            return ch
    return spec.chambers[0]


def _select_structural_section(req_s_in3: float, min_idx: int = 1) -> str:
    for name, sx in _STRUCTURAL_SECTIONS[min_idx:]:
        if sx >= req_s_in3:
            return name
    return _STRUCTURAL_SECTIONS[-1][0]


def _select_tie_rod(
    tension_n: float, allow_pa: float = _ALLOWABLE_BINDING_STRESS_PA
) -> tuple[str, float]:
    req_area_in2 = (tension_n / max(allow_pa, 1.0)) / _IN2_TO_M2
    for label, d_mm, stress_area_in2 in _UNC_TIE_RODS:
        if stress_area_in2 >= req_area_in2:
            return label, d_mm
    return _UNC_TIE_RODS[-1][0], _UNC_TIE_RODS[-1][1]


def _select_band_bar(
    tension_n: float, allow_pa: float = _ALLOWABLE_BINDING_STRESS_PA
) -> tuple[str, float, float]:
    req_area_mm2 = (tension_n / max(allow_pa, 1.0)) * 1e6
    for label, w_mm, t_mm, area_mm2 in _STEEL_BAND_BARS:
        if area_mm2 >= req_area_mm2:
            return label, w_mm, t_mm
    return _STEEL_BAND_BARS[-1][0], _STEEL_BAND_BARS[-1][1], _STEEL_BAND_BARS[-1][2]


def _size_steel(
    spec: KilnSpec,
    report: V2Report,
    preview: GeometryPreview,
    *,
    steel_temp_c: float | None = None,
) -> SteelSizing | None:
    ch_spec = _primary_chamber(spec)
    if ch_spec is None and not preview.chambers:
        return None

    restraint_kinds = {r.by for r in spec.restraints if r.by is not None}
    has_steel_restraint = bool(restraint_kinds & _STEEL_RESTRAINTS)
    has_earth_only = (
        bool(restraint_kinds & _EARTH_OR_MASONRY_RESTRAINTS) and not has_steel_restraint
    )
    earth_backed = ch_spec is not None and any(
        w.backing_by in ("earth", "ground", "hillside") for w in ch_spec.walls
    )

    roof_forms = {rf.form for rf in spec.roofs if rf.form is not None}
    has_arch_or_dome = bool(roof_forms & {"vault", "dome"})
    thrust = _extract_thrust_n_per_m(report)

    ch_prev = preview.chambers[0] if preview.chambers else None
    is_round = (ch_spec is not None and ch_spec.plan in ("circle", "polygon")) or (
        ch_prev is not None and ch_prev.plan in ("circle", "polygon")
    )

    # Pure earth/buttressed masonry kilns without steel bindings require no steel hardware.
    if (has_earth_only or earth_backed) and not has_steel_restraint and not is_round:
        return None

    # Flat/open-top unrestrained kilns with zero lateral thrust (e.g. light fiber electric box).
    if not has_arch_or_dome and not has_steel_restraint and thrust <= 0.0:
        return None

    notes: list[str] = []
    if thrust <= 0.0:
        notes.append(
            "Zero or unmodelled arch thrust; minimum practical studio restraint section selected."
        )
    eff_steel_temp_c = 150.0 if steel_temp_c is None else float(steel_temp_c)
    ky = steel_yield_factor(eff_steel_temp_c)
    allow_pa = allowable_binding_stress_pa(eff_steel_temp_c)
    allow_mpa = allow_pa / 1e6
    if steel_temp_c is not None and ky < 1.0:
        notes.append(
            f"EN 1993-1-2 elevated steel temperature {eff_steel_temp_c:g} °C "
            f"(ky = {ky:.2f}, allowable = {allow_mpa:.1f} MPa)."
        )
    if eff_steel_temp_c > ZINC_MELT_C:
        notes.append(
            f"Steel temperature {eff_steel_temp_c:g} °C exceeds zinc melting point "
            f"({ZINC_MELT_C:.1f} °C / 787 °F): galvanized hardware creates zinc-fume hazard; "
            "use bare/painted steel or stainless fasteners."
        )

    # Dimensions in metres with safe non-zero fallbacks.
    length_m = max(0.3, (ch_prev.length_m or 0.9) if ch_prev else 0.9)
    width_m = max(0.3, (ch_prev.width_m or 0.9) if ch_prev else 0.9)
    height_m = 0.9
    if ch_prev is not None and ch_prev.z_top is not None and ch_prev.z_top > ch_prev.z_floor:
        height_m = max(0.3, ch_prev.z_top - ch_prev.z_floor)

    if is_round or ("dome" in roof_forms and (ch_prev is None or ch_prev.diameter_m is not None)):
        dia_m = max(0.3, (ch_prev.diameter_m if ch_prev and ch_prev.diameter_m else width_m))
        radius_m = 0.5 * dia_m
        hoop_tension_n = thrust * radius_m
        band_count = max(2, math.ceil(height_m / 0.45))
        band_label, bw_mm, bt_mm = _select_band_bar(hoop_tension_n, allow_pa=allow_pa)
        bands = SteelBandSizing(
            count=band_count,
            width_mm=bw_mm,
            thickness_mm=bt_mm,
            tension_n=hoop_tension_n,
            section=band_label,
        )
        notes.append(
            f"Circular hoop band sized at {allow_mpa:.1f} MPa allowable furnace-binding limit."
        )
        return SteelSizing(
            restraint_kind="circular_bands",
            thrust_n_per_m=thrust,
            buckstay_section=None,
            buckstay_count=0,
            buckstay_spacing_m=None,
            tie_rod_diameter_mm=None,
            tie_rod_nominal=None,
            tie_rod_tension_n=0.0,
            tie_rod_count=0,
            bands=bands,
            allowable_stress_mpa=allow_mpa,
            steel_temp_c=eff_steel_temp_c,
            yield_factor=ky,
            yield_factor_ky=ky,
            notes=tuple(notes),
        )

    # Rectangular / vault / sail-dome buckstay + tie-rod frame.
    spans_along = any(rf.spans == "along" for rf in spec.roofs)
    bearing_run_m = width_m if spans_along else length_m
    n_bays = max(1, math.ceil(bearing_run_m / 1.2))
    bay_len_m = bearing_run_m / n_bays
    n_pairs = n_bays + 1
    buckstay_count = 2 * n_pairs
    tie_rod_count = n_pairs

    # Bending moment: horizontal springline beam w*L^2/8 and vertical buckstay post w*trib*H/4.
    trib_len_m = bay_len_m if n_bays > 1 else 0.5 * bearing_run_m
    tie_tension_n = thrust * trib_len_m
    m_beam = thrust * (bay_len_m**2) / 8.0
    m_post = tie_tension_n * height_m / 4.0
    m_design_nm = max(m_beam, m_post)
    req_s_in3 = (m_design_nm / max(allow_pa, 1.0)) / _IN3_TO_M3

    min_sec_idx = 0 if bearing_run_m < 0.6 and thrust < 500.0 else 1
    section = _select_structural_section(req_s_in3, min_idx=min_sec_idx)
    rod_label, rod_d_mm = _select_tie_rod(tie_tension_n, allow_pa=allow_pa)

    if any(rf.profile == "catenary" for rf in spec.roofs) and thrust <= 1e-6:
        notes.append(
            "Self-supporting catenary profile has minimal horizontal thrust; light end-frame "
            "buckstays retained for wall stability."
        )
    else:
        notes.append(
            f"Buckstays and UNC tie-rods sized at {allow_mpa:.1f} MPa "
            "allowable furnace-binding limit."
        )

    return SteelSizing(
        restraint_kind="buckstay_frame",
        thrust_n_per_m=thrust,
        buckstay_section=section,
        buckstay_count=buckstay_count,
        buckstay_spacing_m=bay_len_m,
        tie_rod_diameter_mm=rod_d_mm,
        tie_rod_nominal=rod_label,
        tie_rod_tension_n=tie_tension_n,
        tie_rod_count=tie_rod_count,
        bands=None,
        allowable_stress_mpa=allow_mpa,
        steel_temp_c=eff_steel_temp_c,
        yield_factor=ky,
        yield_factor_ky=ky,
        notes=tuple(notes),
    )


def _resolve_alloy(alloy_name: str | None, notes: list[str]) -> tuple[str, Alloy]:
    table = alloys()
    if alloy_name is None:
        notes.append("No alloy specified; defaulted to Kanthal A-1.")
        return "kanthal-a1", table["kanthal-a1"]
    if alloy_name in table:
        return alloy_name, table[alloy_name]
    norm = alloy_name.strip().lower().replace("_", "-").replace(" ", "-")
    for aid, obj in table.items():
        if aid == norm or obj.name.lower().replace(" ", "-") == norm:
            return aid, obj
    notes.append(f"Unknown alloy {alloy_name!r}; defaulted to Kanthal A-1.")
    return "kanthal-a1", table["kanthal-a1"]


def _resolve_electric_power(
    el: ElementsSpec,
    volts: float,
    phases: int,
    volume_m3: float | None,
    notes: list[str],
) -> float:
    phase_factor = math.sqrt(3.0) if phases == 3 else 1.0
    if el.power is not None and (p := _finite_pos(el.power.point)) is not None:
        return p
    if el.current is not None and (curr := _finite_pos(el.current.point)) is not None:
        return phase_factor * volts * curr
    if el.breaker is not None and (brk := _finite_pos(el.breaker.point)) is not None:
        return phase_factor * volts * CONTINUOUS_FRACTION * brk
    if volume_m3 is not None and volume_m3 > 0.0:
        est = max(1_200.0, volume_m3 * _DEFAULT_POWER_DENSITY_W_M3)
        notes.append(
            f"Power estimated from chamber volume ({volume_m3:.3f} m³ × 55 kW/m³, Olsen p. 256)."
        )
        return est
    notes.append("Power and chamber volume missing; defaulted to 4800 W reference load.")
    return 4_800.0


def _pick_awg_for_ideal_mm(d_ideal_mm: float) -> tuple[int, float]:
    best_awg = 12
    best_d = float(si(awg_diameter(12), "mm"))
    best_diff = abs(best_d - d_ideal_mm)
    for g in range(6, 23):
        d_mm = float(si(awg_diameter(g), "mm"))
        diff = abs(d_mm - d_ideal_mm)
        if diff < best_diff:
            best_diff = diff
            best_awg = g
            best_d = d_mm
    return best_awg, best_d


def _size_electric(
    spec: KilnSpec,
    report: V2Report,
    preview: GeometryPreview,
    *,
    voltage_v: float,
    phases: int,
) -> ElectricSizing | None:
    if not spec.elements:
        return None
    el = spec.elements[0]
    notes: list[str] = []

    eff_voltage = (
        float(el.voltage.point)
        if el.voltage is not None and _finite_pos(el.voltage.point) is not None
        else float(voltage_v)
    )
    if eff_voltage <= 0.0 or not math.isfinite(eff_voltage):
        eff_voltage = 240.0
        notes.append("Invalid voltage override; defaulted to 240 V.")

    eff_phases = 3 if phases == 3 else 1
    if (
        el.power is not None
        and el.current is not None
        and _finite_pos(el.power.point) is not None
        and _finite_pos(el.current.point) is not None
    ):
        ratio = el.power.point / (eff_voltage * el.current.point)
        if ratio > 1.45:
            eff_phases = 3

    volume_m3: float | None = None
    if report.heat is not None and "volume" in report.heat.numbers:
        volume_m3 = _finite_pos(report.heat.numbers["volume"])
    if volume_m3 is None and preview.chambers:
        ch = preview.chambers[0]
        if ch.length_m and ch.width_m and ch.z_top is not None and ch.z_top > ch.z_floor:
            area = (
                math.pi * (0.5 * ch.diameter_m) ** 2
                if ch.diameter_m is not None
                else ch.length_m * ch.width_m
            )
            volume_m3 = area * (ch.z_top - ch.z_floor)

    power_w = _resolve_electric_power(el, eff_voltage, eff_phases, volume_m3, notes)
    alloy_id, alloy_obj = _resolve_alloy(el.alloy, notes)

    target_k = _DEFAULT_TARGET_K
    if report.heat is not None and "target_temperature" in report.heat.numbers:
        t_cand = _finite_pos(report.heat.numbers["target_temperature"])
        if t_cand is not None:
            target_k = t_cand
    max_wire_k = float(si(alloy_obj.max_air_temperature, "K"))
    wire_k = min(target_k + 80.0, max_wire_k)
    ct = alloy_obj.temperature_factor(Q_(wire_k, "K"))
    rho_20 = float(si(alloy_obj.resistivity, "ohm*mm**2/m"))

    if el.count is not None and _finite_pos(el.count.point) is not None:
        element_count = max(1, round(el.count.point))
    else:
        n_surf = len(el.surfaces)
        if n_surf >= 2:
            element_count = n_surf
        elif power_w <= 6_000.0:
            element_count = 1
        elif power_w <= 15_000.0:
            element_count = 2
        else:
            element_count = max(3, math.ceil(power_w / 7_500.0))
    if eff_phases == 3 and element_count % 3 != 0:
        element_count = ((element_count + 2) // 3) * 3

    p_el = power_w / element_count
    v_el = eff_voltage  # parallel elements across single-phase or 3-phase delta lines
    r_hot = (v_el * v_el) / max(p_el, 1e-6)
    r_cold = r_hot / max(ct, 1e-6)

    p_target = 2.0 if target_k >= 1_420.0 else 2.5  # W/cm^2 (Krueger <= 2.71 W/cm^2)
    d3 = (4.0 * rho_20 * ct * (p_el * p_el)) / (
        10.0 * (math.pi * math.pi) * (v_el * v_el) * p_target
    )
    d_ideal_mm = d3 ** (1.0 / 3.0)
    awg, wire_diameter_mm = _pick_awg_for_ideal_mm(d_ideal_mm)

    q_mm2 = math.pi * (wire_diameter_mm * wire_diameter_mm) / 4.0
    wire_length_m = (r_hot * q_mm2) / max(rho_20 * ct, 1e-9)
    surface_area_cm2 = 10.0 * math.pi * wire_diameter_mm * wire_length_m
    surface_load_w_cm2 = p_el / max(surface_area_cm2, 1e-9)

    nec = size_nec_branch_circuit(power_w, eff_voltage, eff_phases)
    line_current_a = nec.line_current_a
    required_ampacity_a = nec.continuous_current_a
    breaker_amps = nec.breaker_amps
    supply_awg = nec.conductor_awg

    notes.append(
        f"NEC 210.20(A) continuous load factor {CONTINUOUS_FRACTION:.0%} (125% sizing); "
        f"cold resistance {r_cold:.2f} Ω/element (hot {r_hot:.2f} Ω at Ct={ct:.2f})."
    )

    return ElectricSizing(
        power_w=power_w,
        voltage_v=eff_voltage,
        phases=eff_phases,
        alloy_id=alloy_id,
        wire_diameter_mm=wire_diameter_mm,
        awg=awg,
        surface_load_w_cm2=surface_load_w_cm2,
        element_count=element_count,
        element_resistance_ohm=r_cold,
        wire_length_m=wire_length_m,
        line_current_a=line_current_a,
        required_ampacity_a=required_ampacity_a,
        breaker_amps=breaker_amps,
        supply_awg=supply_awg,
        notes=tuple(notes),
    )


def _match_burner_model(
    model_name: str | None,
    venturi_models: dict[str, Any],
    power_models: dict[str, Any],
) -> tuple[str | None, str | None]:
    if not model_name:
        return None, None
    if model_name in venturi_models:
        return "venturi", model_name
    if model_name in power_models:
        return "power", model_name
    norm = model_name.upper().replace("-", "").replace(" ", "")
    for m in venturi_models:
        m_norm = m.upper().replace("-", "").replace(" ", "")
        if m_norm == norm or m_norm.endswith(norm):
            return "venturi", m
    for m in power_models:
        if m.upper().replace("-", "").replace(" ", "") == norm:
            return "power", m
    return None, model_name


def _estimate_gas_btu_hr(spec: KilnSpec, report: V2Report, preview: GeometryPreview) -> float:
    volume_m3: float | None = None
    if report.heat is not None and "volume" in report.heat.numbers:
        volume_m3 = _finite_pos(report.heat.numbers["volume"])
    if volume_m3 is None and preview.chambers:
        ch = preview.chambers[0]
        if ch.length_m and ch.width_m and ch.z_top is not None and ch.z_top > ch.z_floor:
            area = (
                math.pi * (0.5 * ch.diameter_m) ** 2
                if ch.diameter_m is not None
                else ch.length_m * ch.width_m
            )
            volume_m3 = area * (ch.z_top - ch.z_floor)
    if volume_m3 is None:
        return 100_000.0
    vol_ft3 = volume_m3 * _M3_TO_FT3
    # Ward Burner Systems Data Guide (gas.yaml): ~10,000 BTU/ft3/hr IFB baseline.
    return max(30_000.0, vol_ft3 * 10_000.0)


def _size_gas_from_burner_spec(
    spec: KilnSpec,
    b: BurnersSpec | None,
    fuel_kind: str,
    report: V2Report,
    preview: GeometryPreview,
    data: dict[str, Any],
    notes: list[str],
) -> tuple[str | None, str, int, float, float, float | None, float | None]:
    venturi_models: dict[str, Any] = data["venturi_burners"]["models"]
    power_models: dict[str, Any] = data["power_burners"]["models"]

    # First attempt exact v2.heat.burners resolution.
    if spec.burners:
        try:
            inp = burners.burners_input_from_spec(spec, fuel_kind=fuel_kind)
        except burners.BurnerError:
            pass
        else:
            b0 = spec.burners[0]
            p_psi: float | None = None
            p_wc: float | None = None
            if b0.pressure is not None and _finite_pos(b0.pressure.point) is not None:
                p_psi = float(si(Q_(b0.pressure.point, "Pa"), "psi"))
                p_wc = p_psi * burners.IN_WC_PER_PSI
            return (
                b0.model,
                b0.burner_type or "venturi",
                inp.count,
                inp.each,
                inp.total,
                p_psi,
                p_wc,
            )

    b_type = b.burner_type if b and b.burner_type else "venturi"
    count = (
        max(1, round(b.count.point))
        if b is not None and b.count is not None and _finite_pos(b.count.point) is not None
        else 2
    )
    matched_kind, matched_model = _match_burner_model(
        b.model if b else None, venturi_models, power_models
    )

    p_psi_val: float | None = None
    if b is not None and b.pressure is not None and _finite_pos(b.pressure.point) is not None:
        p_psi_val = float(si(Q_(b.pressure.point, "Pa"), "psi"))
    elif matched_kind == "power" or b_type in ("power", "forced") or fuel_kind == "natural_gas":
        p_psi_val = burners.LOW_PRESSURE_PSI
    else:
        p_psi_val = _DEFAULT_PROPANE_PRESSURE_PSI
    p_wc_val = p_psi_val * burners.IN_WC_PER_PSI

    if b is not None and b.rating is not None and _finite_pos(b.rating.point) is not None:
        each_btu = float(si(Q_(b.rating.point, "W"), "BTU/hr"))
        return matched_model, b_type, count, each_btu, count * each_btu, p_psi_val, p_wc_val

    if matched_kind == "power" and matched_model is not None:
        each_btu = float(power_models[matched_model]["btu_hr"])
        return matched_model, "power", count, each_btu, count * each_btu, p_psi_val, p_wc_val

    if matched_kind == "venturi" and matched_model is not None:
        curve = burners.curve(matched_model)
        if fuel_kind == "natural_gas" and curve.natural_gas is not None:
            in_wc, rated = curve.natural_gas
            try:
                each_btu = burners.carried(
                    rated, in_wc / burners.IN_WC_PER_PSI, p_psi_val, "natural_gas"
                )
            except burners.BurnerError:
                each_btu = rated
                p_wc_val = in_wc
                p_psi_val = in_wc / burners.IN_WC_PER_PSI
            return matched_model, "venturi", count, each_btu, count * each_btu, p_psi_val, p_wc_val
        p_clamped = min(max(p_psi_val, curve.psi[0]), curve.psi[-1])
        if not math.isclose(p_clamped, p_psi_val, rel_tol=1e-6):
            notes.append(
                f"Clamped manifold pressure {p_psi_val:.2f} psi to {matched_model} range "
                f"({curve.psi[0]:g}–{curve.psi[-1]:g} psi)."
            )
            p_psi_val = p_clamped
            p_wc_val = p_psi_val * burners.IN_WC_PER_PSI
        each_btu = curve.at(p_psi_val)
        return matched_model, "venturi", count, each_btu, count * each_btu, p_psi_val, p_wc_val

    # Missing or unknown burner model: estimate from Ward BTU/ft3/hr rule.
    total_btu = _estimate_gas_btu_hr(spec, report, preview)
    each_btu = total_btu / count
    if matched_model is not None:
        notes.append(
            f"Burner model {matched_model!r} is not in data/gas.yaml; "
            "heat input estimated from Ward BTU/ft³/hr rule."
        )
    else:
        notes.append(
            "No rated burner model specified; heat input estimated from Ward BTU/ft³/hr rule."
        )
    return matched_model, b_type, count, each_btu, total_btu, p_psi_val, p_wc_val


def _size_gas(
    spec: KilnSpec,
    report: V2Report,
    preview: GeometryPreview,
    *,
    ambient_temp_f: float,
    steel_temp_c: float | None = None,
) -> GasSupplySizing | None:
    gas_fuels = [f for f in spec.fuels if f.fuel_kind in _GAS_FUEL_KINDS]
    if not spec.burners and not gas_fuels:
        return None

    data = _gas_data()
    notes: list[str] = []
    fuel_kind = "propane"
    if any(f.fuel_kind in _NATURAL_GAS_KINDS for f in gas_fuels):
        fuel_kind = "natural_gas"

    b0 = spec.burners[0] if spec.burners else None
    model, b_type, count, each_btu, total_btu, p_psi, p_wc = _size_gas_from_burner_spec(
        spec, b0, fuel_kind, report, preview, data, notes
    )
    nfpa_pipe: str | None = None
    orifice_drill: str | None = None
    blower_cfm: float | None = None
    blower_static_in_wc: float | None = None
    if total_btu > 0.0 and each_btu > 0.0:
        pmode: str = "10_psig" if (p_psi is not None and p_psi >= 2.0) else "11_wc"
        nfpa_pipe = select_nfpa54_pipe(
            total_btu,
            20.0,
            fuel_kind,
            "10_psig" if pmode == "10_psig" else "11_wc",
        )
        eff_wc = p_wc if (p_wc is not None and p_wc > 0.0) else 11.0
        orifice_drill = size_orifice_drill(each_btu, eff_wc, fuel_kind).drill_name
    if b_type in ("power", "forced"):
        if total_btu > 0.0 and count >= 1:
            op = check_forced_air_blower(total_btu, count)
            blower_cfm = op.required_air_cfm
            blower_static_in_wc = op.system_static_in_wc
            if op.surge_warning:
                notes.append(
                    f"Dayton 1TDT8 blower surge advisory: {op.total_cfm:.0f} CFM below 35% free "
                    "delivery; consider bleed damper or smaller blower."
                )
            if op.motor_cooling_warning:
                notes.append(
                    "Dayton 1TDT8 motor-cooling advisory: airflow below 10% free delivery."
                )
        notes.append(
            "Forced/power burner requires Tier-2 airflow proving switch (AFS-222-112) "
            "+ normally-closed gas solenoid valve (ASCO 8214G030)."
        )

    eff_steel_temp_c = 150.0 if steel_temp_c is None else float(steel_temp_c)
    has_galv = any(
        ("galv" in (sh.finish or "").lower()) or ("zinc" in (sh.casing or "").lower())
        for sh in spec.shells
    )
    zinc_warn = eff_steel_temp_c > ZINC_MELT_C
    if zinc_warn:
        notes.append(
            f"Galvanized zinc-fume hazard: temperature {eff_steel_temp_c:g} °C > "
            f"{ZINC_MELT_C:.1f} °C (787 °F) zinc melt/oxidation limit."
        )
    elif has_galv:
        notes.append(
            f"Galvanized casing detected: keep steel below {ZINC_MELT_C:.1f} °C (787 °F) "
            "to avoid zinc-fume hazard."
        )

    if fuel_kind == "natural_gas":
        notes.append("Natural gas line supply; propane cylinder and ASME tank sizing omitted.")
        return GasSupplySizing(
            fuel_kind=fuel_kind,
            burner_model=model,
            burner_type=b_type,
            burner_count=count,
            rated_btu_hr_each=each_btu,
            total_btu_hr=total_btu,
            manifold_pressure_psi=p_psi,
            manifold_pressure_in_wc=p_wc,
            ambient_temp_f=float(ambient_temp_f),
            cylinder_capacity_btu_hr=None,
            cylinders_100lb=None,
            recommended_tank_gallons=None,
            tank_capacity_btu_hr=None,
            nfpa54_pipe_size=nfpa_pipe,
            recommended_orifice=orifice_drill,
            blower_cfm=blower_cfm,
            blower_static_in_wc=blower_static_in_wc,
            zinc_fume_warning=zinc_warn,
            notes=tuple(notes),
        )

    cyl_tbl = data["cylinder_100lb_conservative"]
    cyl_cap = float(np.interp(ambient_temp_f, cyl_tbl["temps_f"], cyl_tbl["btu_hr"]))
    cyl_count = max(1, math.ceil(total_btu / max(cyl_cap, 1.0)))

    tank_tbl = data["tanks_one_third_full"]
    tank_temps = tank_tbl["temps_f"]
    chosen_gal = 1000
    chosen_cap = 0.0
    for gal in sorted(int(g) for g in tank_tbl["gallons"]):
        cap = float(np.interp(ambient_temp_f, tank_temps, tank_tbl["gallons"][gal]))
        chosen_gal = gal
        chosen_cap = cap
        if cap >= total_btu:
            break
    else:
        notes.append(
            f"Peak demand {total_btu:,.0f} BTU/hr exceeds a single 1000-gal ASME tank at 1/3 full "
            f"({chosen_cap:,.0f} BTU/hr at {ambient_temp_f:g} °F)."
        )

    return GasSupplySizing(
        fuel_kind=fuel_kind,
        burner_model=model,
        burner_type=b_type,
        burner_count=count,
        rated_btu_hr_each=each_btu,
        total_btu_hr=total_btu,
        manifold_pressure_psi=p_psi,
        manifold_pressure_in_wc=p_wc,
        ambient_temp_f=float(ambient_temp_f),
        cylinder_capacity_btu_hr=cyl_cap,
        cylinders_100lb=cyl_count,
        recommended_tank_gallons=chosen_gal,
        tank_capacity_btu_hr=chosen_cap,
        nfpa54_pipe_size=nfpa_pipe,
        recommended_orifice=orifice_drill,
        blower_cfm=blower_cfm,
        blower_static_in_wc=blower_static_in_wc,
        zinc_fume_warning=zinc_warn,
        notes=tuple(notes),
    )


def hardware_from_spec(
    spec: KilnSpec,
    *,
    ambient_temp_f: float = 40.0,
    voltage_v: float = 240.0,
    phases: int = 1,
    steel_temp_c: float | None = None,
    report: V2Report | None = None,
    preview: GeometryPreview | None = None,
) -> V2HardwareSizing:
    """Compute structural steel, electrical, and gas supply hardware sizing from a ``KilnSpec``."""
    rep = report if report is not None else design_spec(spec)
    geom = preview if preview is not None else geometry_preview_from_spec(spec)
    kind = _firing_kind(spec)

    steel = _size_steel(spec, rep, geom, steel_temp_c=steel_temp_c)
    electric = _size_electric(spec, rep, geom, voltage_v=voltage_v, phases=phases)
    gas = _size_gas(
        spec,
        rep,
        geom,
        ambient_temp_f=ambient_temp_f,
        steel_temp_c=steel_temp_c,
    )

    notes: list[str] = []
    zinc_warn = (steel_temp_c is not None and steel_temp_c > ZINC_MELT_C) or (
        gas is not None and gas.zinc_fume_warning
    )
    if steel is None:
        notes.append("No lateral structural steel or band restraint required.")
    if electric is None and gas is None:
        notes.append(f"Firing kind {kind!r} uses solid/oil fuel without electric or gas supply.")

    return V2HardwareSizing(
        id=spec.id,
        name=spec.name,
        firing_kind=kind,
        steel=steel,
        electric=electric,
        gas=gas,
        zinc_fume_warning=zinc_warn,
        notes=tuple(notes),
    )


__all__ = [
    "ElectricSizing",
    "GasSupplySizing",
    "SteelBandSizing",
    "SteelSizing",
    "V2HardwareSizing",
    "hardware_from_spec",
]
