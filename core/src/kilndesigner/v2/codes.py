"""Shared pure-Python engineering codes, combustion hydraulics, and material limits.

Centralizes EN 1993-1-2 structural steel high-temperature yield derating, HarbisonWalker
furnace-binding stress limits, sharp-edged orifice sizing, Dayton 1TDT8 blower P-Q
interpolation, and NFPA 54 Schedule 40 gas pipe capacity scaling so both ``kilndesigner.v2``
and ``kilndesigner.resolved`` use one verified source of truth without OpenCascade imports.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass
from typing import Any, Literal

from kilndesigner.thermal.concrete import CONCRETE_CP_SOURCE, concrete_cp

PSI_TO_PA = 6_894.757_293_168_361
STEEL_E_PA = 29_000_000.0 * PSI_TO_PA  # 29e6 psi (arch-springs.md §5)
HWI_ALLOWABLE_PA = 12_000.0 * PSI_TO_PA  # HarbisonWalker furnace-binding limit (§4.7.4)
A36_FU_PA = 58_000.0 * PSI_TO_PA  # ASTM A36 minimum tensile strength
A36_FY_PA = 36_000.0 * PSI_TO_PA  # ASTM A36 minimum yield strength

# EN 1993-1-2:2005 Table 3.1 effective-yield reduction factor (bands-and-bottle-kilns.md §1)
_EN1993_KY: tuple[tuple[float, float], ...] = (
    (20.0, 1.000),
    (100.0, 1.000),
    (200.0, 1.000),
    (300.0, 1.000),
    (400.0, 1.000),
    (500.0, 0.780),
    (600.0, 0.470),
    (700.0, 0.230),
    (800.0, 0.110),
    (900.0, 0.060),
    (1000.0, 0.040),
    (1100.0, 0.020),
    (1200.0, 0.000),
)

PROPANE_HHV_BTU_FT3 = 2500.0
PROPANE_SG = 1.53
NATURAL_GAS_HHV_BTU_FT3 = 1020.0
NATURAL_GAS_SG = 0.60
ORIFICE_K = 0.80  # sharp-edged spud orifice coefficient (Olsen / NFPA 54)
AIR_SCFM_PER_100K_BTU = 18.25  # propane combustion air @ 15% excess air
ZINC_MELT_C = 419.5  # 787 °F galvanized zinc oxidation/fume hazard
PIPE_ROUGH_FT = 0.0246  # Schedule 40 Darcy friction factor at blower conditions

# Wire gauge & fractional orifice drill diameters (in) per kiln-hardware & forced-air-burners.md
DRILL_SIZES_IN: tuple[tuple[str, float], ...] = (
    ("#56", 0.0465),
    ("#54", 0.0550),
    ("#52", 0.0635),
    ("#50", 0.0700),
    ("#48", 0.0760),
    ("#45", 0.0820),
    ("#42", 0.0935),
    ("#38", 0.1015),
    ("#36", 0.1065),
    ("#32", 0.1160),
    ("#30", 0.1285),
    ("#28", 0.1405),
    ("#25", 0.1495),
    ("#22", 0.1570),
    ("#18", 0.1695),
    ("3/16", 0.1875),
    ("7/32", 0.2188),
)

# Dayton 1TDT8 OEM Blower published P-Q table: (static_in_wc, high_cfm, low_cfm)
_DAYTON_1TDT8_PQ: tuple[tuple[float, float, float], ...] = (
    (0.000, 797.0, 549.0),
    (0.100, 780.0, 546.0),
    (0.200, 730.0, 536.0),
    (0.300, 720.0, 532.0),
    (0.400, 680.0, 518.0),
    (0.500, 640.0, 504.0),
    (0.600, 620.0, 490.0),
    (0.700, 560.0, 474.0),
    (0.800, 500.0, 392.0),
    (1.375, 0.0, 0.0),
)

# NFPA 54 Schedule 40 steel nominal inside diameters (in) and 11" wc base reference capacity @ 10 ft
_NFPA54_PIPES: tuple[tuple[str, float, float], ...] = (
    ("1/2", 0.622, 291_000.0),
    ("3/4", 0.824, 608_000.0),
    ("1", 1.049, 1_150_000.0),
    ("1-1/4", 1.380, 2_350_000.0),
    ("1-1/2", 1.610, 3_520_000.0),
    ("2", 2.067, 6_790_000.0),
)

# NEC 240.6(A) standard overcurrent device ratings (A) — docs/research/electrical-supply.md §2.1.
STANDARD_BREAKERS: tuple[int, ...] = (
    15, 20, 25, 30, 35, 40, 45, 50, 60, 70, 80, 90, 100,
    110, 125, 150, 175, 200, 225, 250, 300, 350, 400,
)  # fmt: skip

# NEC Table 310.16 Cu ampacity (60 °C ≤ 100 A, 75 °C > 100 A; 30 °C ambient, ≤ 3 CCC).
# Source: docs/research/electrical-supply.md §2.2 (2020 NEC reproduction).
NEC_CONDUCTORS: tuple[tuple[str, float], ...] = (
    ("14 AWG", 15.0),
    ("12 AWG", 20.0),
    ("10 AWG", 30.0),
    ("8 AWG", 40.0),
    ("6 AWG", 55.0),
    ("4 AWG", 70.0),
    ("2 AWG", 95.0),
    ("1 AWG", 110.0),
    ("1/0 AWG", 150.0),
    ("2/0 AWG", 175.0),
    ("3/0 AWG", 200.0),
    ("4/0 AWG", 230.0),
    ("250 kcmil", 255.0),
    ("350 kcmil", 310.0),
    ("500 kcmil", 380.0),
)

NEC_CONTINUOUS_FACTOR = 1.25  # NEC 210.20(A) / 210.19(A)(1)
NEC_SOURCE = "NEC 210.20(A) / 240.6(A) / Table 310.16 Cu (docs/research/electrical-supply.md §2.2)"

# BS EN 1992-1-2:2004 §3.3.2 concrete slab spalling thresholds.
EN_CONCRETE_TEMP_MIN_C = 20.0
EN_CONCRETE_TEMP_MAX_C = 1200.0
SLAB_SPALLING_CAUTION_C = 100.0
SLAB_SPALLING_HIGH_C = 200.0

# Pure-Python door mechanics constants matching core/src/kilndesigner/resolved/doors.py.
GRAVITY_M_S2 = 9.80665
IN_TO_M = 0.0254
DENSE_BRICK_THRESHOLD_KG_M3 = 1500.0
OLSEN_SEAL_MIN_M = 12.0 * IN_TO_M
OLSEN_WARP_ZONE_M = 2.5 * IN_TO_M
SLURRY_CLAY_PARTS = 4
SLURRY_GROG_PARTS = 6
SLURRY_DRY_KG_PER_M2 = 0.85


def interp_curve(
    xs: list[float] | tuple[float, ...], ys: list[float] | tuple[float, ...], x: float
) -> float:
    if x <= xs[0]:
        return float(ys[0])
    if x >= xs[-1]:
        return float(ys[-1])
    for (x0, y0), (x1, y1) in itertools.pairwise(zip(xs, ys, strict=True)):
        if x0 <= x <= x1:
            frac = (x - x0) / (x1 - x0)
            return float(y0 + frac * (y1 - y0))
    return float(ys[-1])  # pragma: no cover


def steel_yield_factor(temp_c: float) -> float:
    """EN 1993-1-2 Table 3.1 effective-yield reduction factor ``k_y,theta`` at ``temp_c``."""
    if temp_c <= 400.0:
        return 1.0
    if temp_c >= 1200.0:
        return 0.0
    for (t0, k0), (t1, k1) in itertools.pairwise(_EN1993_KY):
        if t0 <= temp_c <= t1:
            frac = (temp_c - t0) / (t1 - t0)
            return k0 + frac * (k1 - k0)
    return 0.0  # pragma: no cover


def allowable_binding_stress_pa(temp_c: float = 150.0, fos_ultimate: float = 5.0) -> float:
    """Allowable tensile/bending stress (Pa) for hot kiln steel bindings.

    Uses the lesser of HarbisonWalker's 12,000 psi furnace-binding limit and Norton's FoS=5,
    derated by EN 1993-1-2 ``k_y`` when steel exceeds 400 °C.
    """
    ky = steel_yield_factor(temp_c)
    if ky <= 0.0:
        return 0.0
    base = min(HWI_ALLOWABLE_PA, A36_FU_PA / fos_ultimate)
    return base * ky


def orifice_flow_cfh(
    area_in2: float, pressure_in_wc: float, sg: float = PROPANE_SG, k: float = ORIFICE_K
) -> float:
    """Gas volumetric flow (SCFH) through an orifice: ``Q = 1658.5 * K * A * sqrt(dP / SG)``."""
    if min(area_in2, pressure_in_wc, sg, k) <= 0.0:
        raise ValueError("orifice area, pressure, specific gravity, and K must be positive")
    return 1658.5 * k * area_in2 * math.sqrt(pressure_in_wc / sg)


@dataclass(frozen=True)
class OrificeSizing:
    """Selected standard drill size and actual thermal rating for one burner spud."""

    drill_name: str
    diameter_in: float
    area_in2: float
    actual_cfh: float
    actual_btu_hr: float
    pressure_in_wc: float


def size_orifice_drill(
    target_btu_hr: float, pressure_in_wc: float, fuel: str = "propane"
) -> OrificeSizing:
    """Pick closest standard wire/fractional drill diameter matching target BTU/hr at dP."""
    if target_btu_hr <= 0.0 or pressure_in_wc <= 0.0:
        raise ValueError("target_btu_hr and pressure_in_wc must be positive")
    is_ng = "natural" in fuel.lower()
    hhv = NATURAL_GAS_HHV_BTU_FT3 if is_ng else PROPANE_HHV_BTU_FT3
    sg = NATURAL_GAS_SG if is_ng else PROPANE_SG
    target_cfh = target_btu_hr / hhv
    req_area = target_cfh / (1658.5 * ORIFICE_K * math.sqrt(pressure_in_wc / sg))
    req_dia = math.sqrt(4.0 * req_area / math.pi)
    best_name, best_dia = min(DRILL_SIZES_IN, key=lambda item: abs(item[1] - req_dia))
    area = math.pi * (best_dia / 2.0) ** 2
    cfh = orifice_flow_cfh(area, pressure_in_wc, sg)
    return OrificeSizing(
        drill_name=best_name,
        diameter_in=best_dia,
        area_in2=area,
        actual_cfh=cfh,
        actual_btu_hr=cfh * hhv,
        pressure_in_wc=pressure_in_wc,
    )


def dayton_1tdt8_cfm(static_in_wc: float, speed: Literal["high", "low"] = "high") -> float:
    """Interpolate Dayton 1TDT8 CFM at plenum static pressure ``static_in_wc``."""
    if static_in_wc < 0.0:
        raise ValueError("static_in_wc must be non-negative")
    xs = [row[0] for row in _DAYTON_1TDT8_PQ]
    col = 1 if speed == "high" else 2
    ys = [row[col] for row in _DAYTON_1TDT8_PQ]
    return interp_curve(xs, ys, static_in_wc)


@dataclass(frozen=True)
class BlowerOperatingPoint:
    """Hydraulics, tee loss comparison, surge/cooling status, and ISO 5167 metering orifice."""

    required_air_cfm: float
    total_cfm: float
    blower_capacity_cfm: float
    system_static_in_wc: float
    tee_mode: Literal["air-in-run", "air-in-branch"]
    tee_loss_k: float
    tee_dp_in_wc: float
    surge_warning: bool
    motor_cooling_warning: bool
    iso5167_orifice_in: float
    iso5167_beta: float
    iso5167_dp_in_wc: float


def check_forced_air_blower(
    total_btu_hr: float,
    burner_count: int,
    *,
    air_ratio: float = 1.15,
    tee_mode: Literal["air-in-run", "air-in-branch"] = "air-in-run",
    nozzle_id_in: float = 1.610,
    blower_speed: Literal["high", "low"] = "high",
    bleed_cfm: float = 0.0,
) -> BlowerOperatingPoint:
    """Compute forced-air pipe burner tee loss, Dayton 1TDT8 operating point, and ISO 5167 plate."""
    if total_btu_hr <= 0.0 or burner_count < 1 or nozzle_id_in <= 0.0:
        raise ValueError("burner inputs must be positive")
    req_cfm = (total_btu_hr / 100_000.0) * AIR_SCFM_PER_100K_BTU * (air_ratio / 1.15)
    cfm_per_burner = req_cfm / burner_count
    total_cfm = req_cfm + max(0.0, bleed_cfm)

    # 2-1/2" tee (ID 2.469") + 1-1/2" nozzle (exit v^2 / 2g velocity head ~ ((cfm/area)/4005)^2)
    tee_id_in = 2.469
    tee_area_ft2 = math.pi * (tee_id_in / 24.0) ** 2
    noz_area_ft2 = math.pi * (nozzle_id_in / 24.0) ** 2
    v_tee_fpm = cfm_per_burner / tee_area_ft2
    v_noz_fpm = cfm_per_burner / noz_area_ft2
    q_tee_wc = (v_tee_fpm / 4005.0) ** 2
    q_noz_wc = (v_noz_fpm / 4005.0) ** 2

    k_tee = (20.0 if tee_mode == "air-in-run" else 60.0) * PIPE_ROUGH_FT
    tee_dp = k_tee * q_tee_wc
    elbow_dp = 30.0 * PIPE_ROUGH_FT * q_tee_wc
    kiln_bp = 0.05
    system_dp = 1.06 * q_noz_wc + elbow_dp + tee_dp + kiln_bp

    free_cfm = dayton_1tdt8_cfm(0.0, blower_speed)
    avail_cfm = dayton_1tdt8_cfm(system_dp, blower_speed)
    surge_warn = total_cfm < 0.35 * free_cfm
    cooling_warn = total_cfm < 0.10 * free_cfm

    # ISO 5167 differential orifice plate inside 2.469" branch run targeting ~0.25" wc readability
    target_plate_dp = 0.25
    target_v_fpm = 4005.0 * math.sqrt(target_plate_dp) / 0.60
    orif_area_ft2 = max(1e-5, cfm_per_burner / target_v_fpm)
    orif_d_in = min(tee_id_in * 0.75, max(0.50, 12.0 * math.sqrt(4.0 * orif_area_ft2 / math.pi)))
    beta = orif_d_in / tee_id_in
    actual_area_ft2 = math.pi * (orif_d_in / 24.0) ** 2
    actual_dp = ((cfm_per_burner / actual_area_ft2) / (4005.0 * 0.60)) ** 2 * (1.0 - beta**4)

    return BlowerOperatingPoint(
        required_air_cfm=req_cfm,
        total_cfm=total_cfm,
        blower_capacity_cfm=avail_cfm,
        system_static_in_wc=system_dp,
        tee_mode=tee_mode,
        tee_loss_k=k_tee,
        tee_dp_in_wc=tee_dp,
        surge_warning=surge_warn,
        motor_cooling_warning=cooling_warn,
        iso5167_orifice_in=orif_d_in,
        iso5167_beta=beta,
        iso5167_dp_in_wc=actual_dp,
    )


def nfpa54_pipe_capacity_btu_hr(
    nominal_size: str,
    length_ft: float,
    fuel: str = "propane",
    pressure_mode: Literal["11_wc", "10_psig"] = "11_wc",
) -> float:
    """Schedule 40 black-steel pipe gas capacity (BTU/hr) per NFPA 54 length scaling."""
    if length_ft <= 0.0:
        raise ValueError("length_ft must be positive")
    row = next((item for item in _NFPA54_PIPES if item[0] == nominal_size), None)
    if row is None:
        raise ValueError(f"unknown nominal pipe size {nominal_size!r}")
    base_10ft_ng = row[2]
    sg_scale = math.sqrt(
        NATURAL_GAS_SG / (NATURAL_GAS_SG if "natural" in fuel.lower() else PROPANE_SG)
    )
    hhv_scale = 1.0 if "natural" in fuel.lower() else (PROPANE_HHV_BTU_FT3 / 1000.0)
    pressure_scale = 1.0 if pressure_mode == "11_wc" else 3.8  # 10 psig 1 psi drop allowance
    return (
        base_10ft_ng
        * sg_scale
        * hhv_scale
        * pressure_scale
        * math.sqrt(10.0 / max(10.0, length_ft))
    )


def select_nfpa54_pipe(
    total_btu_hr: float,
    length_ft: float,
    fuel: str = "propane",
    pressure_mode: Literal["11_wc", "10_psig"] = "11_wc",
) -> str:
    """Select the smallest Schedule 40 nominal size carrying ``total_btu_hr`` over ``length_ft``."""
    for name, _, _ in _NFPA54_PIPES:
        if nfpa54_pipe_capacity_btu_hr(name, length_ft, fuel, pressure_mode) >= total_btu_hr:
            return name
    return _NFPA54_PIPES[-1][0]


@dataclass(frozen=True)
class NecBranchCircuit:
    """NEC 210.20(A) / 240.6(A) / Table 310.16 Cu branch-circuit sizing result."""

    power_w: float
    voltage_v: float
    phase: int
    line_current_a: float
    continuous_current_a: float
    breaker_amps: int
    conductor_awg: str
    conductor_ampacity_a: float | None
    source: str = NEC_SOURCE

    def to_dict(self) -> dict[str, Any]:
        """Serialize branch-circuit sizing to a JSON-compatible dictionary."""
        return {
            "power_w": self.power_w,
            "voltage_v": self.voltage_v,
            "phase": self.phase,
            "line_current_a": self.line_current_a,
            "continuous_current_a": self.continuous_current_a,
            "breaker_amps": self.breaker_amps,
            "conductor_awg": self.conductor_awg,
            "conductor_ampacity_a": self.conductor_ampacity_a,
            "source": self.source,
        }


def size_nec_branch_circuit(
    power_w: float,
    voltage_v: float,
    phase: int = 1,
) -> NecBranchCircuit:
    """Size breaker and Cu conductor per NEC 210.20(A), 240.6(A), and Table 310.16.

    Source: ``docs/research/electrical-supply.md`` §2.1–§2.2 (2020 NEC reproduction;
    60 °C column ≤ 100 A, 75 °C column > 100 A, ≤ 3 current-carrying conductors at 30 °C).
    """
    if not (math.isfinite(power_w) and power_w > 0.0):
        raise ValueError("power_w must be finite and positive")
    if not (math.isfinite(voltage_v) and voltage_v > 0.0):
        raise ValueError("voltage_v must be finite and positive")
    if phase not in (1, 3):
        raise ValueError(f"phase must be 1 or 3, got {phase!r}")

    phase_factor = math.sqrt(3.0) if phase == 3 else 1.0
    line_current_a = power_w / (phase_factor * voltage_v)
    continuous_current_a = line_current_a * NEC_CONTINUOUS_FACTOR

    breaker_amps = next((b for b in STANDARD_BREAKERS if b >= continuous_current_a), 0)
    if breaker_amps == 0:
        breaker_amps = int(math.ceil(continuous_current_a / 50.0) * 50)

    conductor_awg = "500 kcmil+"
    conductor_ampacity_a: float | None = None
    for label, amp in NEC_CONDUCTORS:
        if amp >= continuous_current_a:
            conductor_awg = label
            conductor_ampacity_a = amp
            break

    return NecBranchCircuit(
        power_w=float(power_w),
        voltage_v=float(voltage_v),
        phase=phase,
        line_current_a=line_current_a,
        continuous_current_a=continuous_current_a,
        breaker_amps=breaker_amps,
        conductor_awg=conductor_awg,
        conductor_ampacity_a=conductor_ampacity_a,
    )


type SlabSpallingRisk = Literal["none", "caution", "high", "not_applicable"]


@dataclass(frozen=True)
class SlabSpallingCheck:
    """BS EN 1992-1-2:2004 §3.3.2 concrete slab moisture-peak and spalling check."""

    underside_temp_c: float | None
    raw_temp_c: float | None
    is_concrete_slab: bool
    moisture_pct: float
    concrete_cp_j_kg_k: float | None
    spalling_risk: SlabSpallingRisk
    air_gap_recommended: bool
    clamped: bool
    notes: tuple[str, ...] = ()
    source: str = CONCRETE_CP_SOURCE

    def to_dict(self) -> dict[str, Any]:
        """Serialize slab spalling check to a JSON-compatible dictionary."""
        return {
            "underside_temp_c": self.underside_temp_c,
            "raw_temp_c": self.raw_temp_c,
            "is_concrete_slab": self.is_concrete_slab,
            "moisture_pct": self.moisture_pct,
            "concrete_cp_j_kg_k": self.concrete_cp_j_kg_k,
            "spalling_risk": self.spalling_risk,
            "air_gap_recommended": self.air_gap_recommended,
            "clamped": self.clamped,
            "notes": list(self.notes),
            "source": self.source,
        }


def evaluate_slab_spalling(
    underside_temp_c: float,
    *,
    is_concrete_slab: bool = True,
    moisture_pct: float = 3.0,
) -> SlabSpallingCheck:
    """Classify concrete-slab thermal spalling risk using EN 1992-1-2:2004 §3.3.2."""
    if not math.isfinite(moisture_pct) or not (0.0 <= moisture_pct <= 10.0):
        raise ValueError(
            f"moisture content {moisture_pct!r} % is outside EN 1992-1-2 range [0, 10] %"
        )
    if not math.isfinite(underside_temp_c):
        raise ValueError(f"underside_temp_c must be finite, got {underside_temp_c!r}")

    if not is_concrete_slab:
        return SlabSpallingCheck(
            underside_temp_c=None,
            raw_temp_c=None,
            is_concrete_slab=False,
            moisture_pct=float(moisture_pct),
            concrete_cp_j_kg_k=None,
            spalling_risk="not_applicable",
            air_gap_recommended=False,
            clamped=False,
            notes=("Floor support is not a concrete slab; spalling check is not applicable.",),
        )

    notes: list[str] = []
    raw_temp_c = float(underside_temp_c)
    clamped_temp_c = min(max(raw_temp_c, EN_CONCRETE_TEMP_MIN_C), EN_CONCRETE_TEMP_MAX_C)
    clamped = not math.isclose(clamped_temp_c, raw_temp_c, abs_tol=1e-9)
    if clamped:
        notes.append(
            f"Slab temperature {raw_temp_c:.1f} °C clamped to EN 1992-1-2 "
            f"[{EN_CONCRETE_TEMP_MIN_C:g}, {EN_CONCRETE_TEMP_MAX_C:g}] °C range "
            f"({clamped_temp_c:.1f} °C)."
        )

    cp_j_kg_k = concrete_cp(clamped_temp_c, moisture_pct)

    if clamped_temp_c <= SLAB_SPALLING_CAUTION_C:
        spalling_risk: SlabSpallingRisk = "none"
        air_gap = False
        notes.append(
            f"Slab interface {clamped_temp_c:.1f} °C ≤ 100 °C (below EN 1992-1-2 §3.3.2 "
            f"100–200 °C moisture evaporation peak; {CONCRETE_CP_SOURCE})."
        )
    elif clamped_temp_c <= SLAB_SPALLING_HIGH_C:
        spalling_risk = "caution"
        air_gap = True
        notes.append(
            f"Slab interface {clamped_temp_c:.1f} °C lies in the 100–200 °C EN 1992-1-2 §3.3.2 "
            "moisture evaporation peak: provide a ventilated air gap (e.g. open-core block course) "
            "to limit steam pressure and spalling."
        )
    else:
        spalling_risk = "high"
        air_gap = True
        notes.append(
            f"Slab interface {clamped_temp_c:.1f} °C > 200 °C (past EN 1992-1-2 §3.3.2 moisture "
            "peak and ACI 349 150 °F / 65 °C long-term warning): ventilated air gap and extra "
            "under-floor insulation are strongly recommended."
        )

    return SlabSpallingCheck(
        underside_temp_c=clamped_temp_c,
        raw_temp_c=raw_temp_c,
        is_concrete_slab=True,
        moisture_pct=float(moisture_pct),
        concrete_cp_j_kg_k=cp_j_kg_k,
        spalling_risk=spalling_risk,
        air_gap_recommended=air_gap,
        clamped=clamped,
        notes=tuple(notes),
    )


@dataclass(frozen=True)
class HingedDoorMechanics:
    """Pure-Python hinged refractory door pin shear, weld shear, and bending check."""

    door_width_m: float
    door_height_m: float
    door_thickness_m: float
    density_kg_m3: float
    masonry_weight_kg: float
    steel_weight_kg: float
    total_weight_kg: float
    hinge_count: int
    hinge_pin_diameter_m: float
    per_hinge_shear_n: float
    per_hinge_moment_force_n: float
    hinge_combined_n: float
    pin_allowable_shear_pa: float
    pin_shear_stress_pa: float
    pin_utilization: float
    weld_shear_stress_pa: float
    frame_bending_moment_nm: float
    steel_temp_c: float
    yield_factor_ky: float
    hard_brick_warning: bool
    seal_distance_m: float | None
    seal_distance_ok: bool | None
    gasket_thickness_m: float
    status: Literal["pass", "warning", "overloaded"]
    warnings: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize hinged door mechanics check to a JSON-compatible dictionary."""
        return {
            "door_type": "hinged",
            "door_width_m": self.door_width_m,
            "door_height_m": self.door_height_m,
            "door_thickness_m": self.door_thickness_m,
            "density_kg_m3": self.density_kg_m3,
            "masonry_weight_kg": self.masonry_weight_kg,
            "steel_weight_kg": self.steel_weight_kg,
            "total_weight_kg": self.total_weight_kg,
            "hinge_count": self.hinge_count,
            "hinge_pin_diameter_m": self.hinge_pin_diameter_m,
            "per_hinge_shear_n": self.per_hinge_shear_n,
            "per_hinge_moment_force_n": self.per_hinge_moment_force_n,
            "hinge_combined_n": self.hinge_combined_n,
            "pin_allowable_shear_pa": self.pin_allowable_shear_pa,
            "pin_shear_stress_pa": self.pin_shear_stress_pa,
            "pin_utilization": self.pin_utilization,
            "weld_shear_stress_pa": self.weld_shear_stress_pa,
            "frame_bending_moment_nm": self.frame_bending_moment_nm,
            "steel_temp_c": self.steel_temp_c,
            "yield_factor_ky": self.yield_factor_ky,
            "hard_brick_warning": self.hard_brick_warning,
            "seal_distance_m": self.seal_distance_m,
            "seal_distance_ok": self.seal_distance_ok,
            "gasket_thickness_m": self.gasket_thickness_m,
            "status": self.status,
            "warnings": list(self.warnings),
            "notes": list(self.notes),
        }


def check_hinged_door_mechanics(
    door_width_m: float,
    door_height_m: float,
    door_thickness_m: float,
    density_kg_m3: float,
    *,
    hinge_count: int = 3,
    hinge_length_m: float = 9.0 * IN_TO_M,
    hinge_pin_diameter_m: float = 0.75 * IN_TO_M,
    weld_leg_m: float = 0.1875 * IN_TO_M,
    weld_length_m: float | None = None,
    frame_kg_per_m: float = 0.0,
    steel_temp_c: float = 150.0,
    double_leaf: bool = False,
    seal_distance_m: float | None = None,
    gasket_thickness_m: float = 0.0,
    gasket_compression_ratio: float = 0.30,
) -> HingedDoorMechanics:
    """Evaluate A36 hinge pin shear (0.40·Fy·ky), weld shear, and frame bending moment.

    Mirrors ``kilndesigner.resolved.doors.check_hinged_door`` in pure Python (zero OpenCascade).
    """
    if min(door_width_m, door_height_m, door_thickness_m, density_kg_m3) <= 0.0:
        raise ValueError("door dimensions and density must be positive")
    if hinge_count < 2:
        raise ValueError("a hinged door requires at least 2 hinges")
    if min(hinge_length_m, hinge_pin_diameter_m, weld_leg_m) <= 0.0:
        raise ValueError("hinge and weld dimensions must be positive")
    if frame_kg_per_m < 0.0 or gasket_thickness_m < 0.0:
        raise ValueError("frame mass per length and gasket thickness must be non-negative")

    masonry_weight_kg = door_width_m * door_height_m * door_thickness_m * density_kg_m3
    leaf_count = 2 if double_leaf else 1
    leaf_w = door_width_m / leaf_count
    hinges_per_leaf = max(2, hinge_count // leaf_count)
    perimeter_len = leaf_count * 2.0 * (leaf_w + door_height_m)
    brace_len = leaf_count * math.hypot(leaf_w, door_height_m) * 0.7
    steel_weight_kg = (perimeter_len + brace_len) * frame_kg_per_m
    total_weight_kg = masonry_weight_kg + steel_weight_kg

    leaf_weight_n = (total_weight_kg / leaf_count) * GRAVITY_M_S2
    per_hinge_shear_n = leaf_weight_n / hinges_per_leaf
    span_z = max(0.35 * door_height_m, door_height_m - hinge_length_m)
    per_hinge_moment_force_n = leaf_weight_n * (leaf_w / 2.0) / span_z
    hinge_combined_n = math.hypot(per_hinge_shear_n, per_hinge_moment_force_n)

    ky = steel_yield_factor(steel_temp_c)
    pin_allowable_shear_pa = 0.40 * A36_FY_PA * ky
    pin_area_m2 = math.pi * (hinge_pin_diameter_m / 2.0) ** 2
    pin_shear_stress_pa = hinge_combined_n / pin_area_m2
    pin_utilization = (
        pin_shear_stress_pa / pin_allowable_shear_pa if pin_allowable_shear_pa > 0.0 else math.inf
    )

    eff_weld_length_m = weld_length_m if weld_length_m is not None else 2.0 * (hinge_length_m / 3.0)
    if eff_weld_length_m <= 0.0:
        raise ValueError("weld_length_m must be positive")
    weld_throat_area_m2 = 0.707 * weld_leg_m * eff_weld_length_m
    weld_shear_stress_pa = hinge_combined_n / weld_throat_area_m2
    frame_bending_moment_nm = leaf_weight_n * (leaf_w / 2.0)

    hard_brick_warning = density_kg_m3 > DENSE_BRICK_THRESHOLD_KG_M3
    seal_ok: bool | None = (
        None if seal_distance_m is None else (seal_distance_m >= OLSEN_SEAL_MIN_M - 1e-6)
    )

    warnings: list[str] = []
    notes: list[str] = []
    if hard_brick_warning:
        warnings.append(
            f"Hard brick ({density_kg_m3:.0f} kg/m³ > {DENSE_BRICK_THRESHOLD_KG_M3:.0f}) on a "
            "hinged door overloads hinges and frame ('never hardbrick'); use bricked or trolley "
            "door."
        )
    if seal_distance_m is not None:
        if seal_distance_m < OLSEN_WARP_ZONE_M - 1e-6:
            warnings.append(
                f"Seal distance {seal_distance_m / IN_TO_M:.2f} in < 2.5 in Olsen warp guide "
                "(p.175)."
            )
        elif not seal_ok:
            notes.append(
                f"Seal distance {seal_distance_m / IN_TO_M:.2f} in < Olsen 12 in guide (p.175)."
            )
    if gasket_thickness_m > 0.0:
        comp_t_mm = gasket_thickness_m * max(0.0, 1.0 - gasket_compression_ratio) * 1000.0
        notes.append(
            f"Ceramic-fibre perimeter gasket {gasket_thickness_m / IN_TO_M:.2g} in; target "
            f"{gasket_compression_ratio:.0%} compression (~{comp_t_mm:.1f} mm compressed)."
        )
    if pin_utilization > 1.0:
        warnings.append(
            f"A36 hinge pin shear exceeds 0.40·Fy·ky allowable ({pin_utilization:.0%}); "
            "add or upsize hinges."
        )
    if ky < 1.0:
        notes.append(f"Hinge pin shear derated at {steel_temp_c:g} °C (EN 1993-1-2 ky = {ky:.2f}).")

    status: Literal["pass", "warning", "overloaded"] = (
        "overloaded" if pin_utilization > 1.0 else ("warning" if warnings else "pass")
    )
    return HingedDoorMechanics(
        door_width_m=float(door_width_m),
        door_height_m=float(door_height_m),
        door_thickness_m=float(door_thickness_m),
        density_kg_m3=float(density_kg_m3),
        masonry_weight_kg=masonry_weight_kg,
        steel_weight_kg=steel_weight_kg,
        total_weight_kg=total_weight_kg,
        hinge_count=hinge_count,
        hinge_pin_diameter_m=hinge_pin_diameter_m,
        per_hinge_shear_n=per_hinge_shear_n,
        per_hinge_moment_force_n=per_hinge_moment_force_n,
        hinge_combined_n=hinge_combined_n,
        pin_allowable_shear_pa=pin_allowable_shear_pa,
        pin_shear_stress_pa=pin_shear_stress_pa,
        pin_utilization=pin_utilization,
        weld_shear_stress_pa=weld_shear_stress_pa,
        frame_bending_moment_nm=frame_bending_moment_nm,
        steel_temp_c=float(steel_temp_c),
        yield_factor_ky=ky,
        hard_brick_warning=hard_brick_warning,
        seal_distance_m=seal_distance_m,
        seal_distance_ok=seal_ok,
        gasket_thickness_m=gasket_thickness_m,
        status=status,
        warnings=tuple(warnings),
        notes=tuple(notes),
    )


@dataclass(frozen=True)
class BrickedDoorSetback:
    """Pure-Python setback and Pitelka 4:6 slurry wash estimate for a bricked-up doorway."""

    opening_width_m: float
    opening_height_m: float
    door_thickness_m: float
    jamb_thickness_m: float
    setback_m: float
    setback_adequate: bool
    area_m2: float
    density_kg_m3: float
    masonry_weight_kg: float
    slurry_clay_parts: int
    slurry_grog_parts: int
    slurry_dry_kg: float
    slurry_clay_kg: float
    slurry_grog_kg: float
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize bricked door setback check to a JSON-compatible dictionary."""
        return {
            "door_type": "bricked",
            "opening_width_m": self.opening_width_m,
            "opening_height_m": self.opening_height_m,
            "door_thickness_m": self.door_thickness_m,
            "jamb_thickness_m": self.jamb_thickness_m,
            "setback_m": self.setback_m,
            "setback_adequate": self.setback_adequate,
            "area_m2": self.area_m2,
            "density_kg_m3": self.density_kg_m3,
            "masonry_weight_kg": self.masonry_weight_kg,
            "slurry_clay_parts": self.slurry_clay_parts,
            "slurry_grog_parts": self.slurry_grog_parts,
            "slurry_dry_kg": self.slurry_dry_kg,
            "slurry_clay_kg": self.slurry_clay_kg,
            "slurry_grog_kg": self.slurry_grog_kg,
            "notes": list(self.notes),
        }


def check_bricked_door_setback(
    opening_width_m: float,
    opening_height_m: float,
    door_thickness_m: float,
    *,
    jamb_thickness_m: float = 4.5 * IN_TO_M,
    setback_m: float | None = None,
    density_kg_m3: float = 550.0,
    opening_area_reduction_m2: float = 0.0,
) -> BrickedDoorSetback:
    """Evaluate bricked-up doorway setback against jamb thickness and Pitelka 4:6 slurry mass."""
    if min(opening_width_m, opening_height_m, door_thickness_m, jamb_thickness_m) <= 0.0:
        raise ValueError("opening, door, and jamb dimensions must be positive")
    if density_kg_m3 < 0.0 or opening_area_reduction_m2 < 0.0:
        raise ValueError("density and area reduction must be non-negative")

    eff_setback_m = door_thickness_m if setback_m is None else float(setback_m)
    if eff_setback_m < 0.0:
        raise ValueError("setback_m must be non-negative")
    setback_adequate = eff_setback_m >= jamb_thickness_m - 1e-6

    area_m2 = max(0.0, opening_width_m * opening_height_m - opening_area_reduction_m2)
    masonry_weight_kg = area_m2 * door_thickness_m * density_kg_m3
    slurry_dry_kg = area_m2 * SLURRY_DRY_KG_PER_M2
    total_parts = SLURRY_CLAY_PARTS + SLURRY_GROG_PARTS
    slurry_clay_kg = slurry_dry_kg * (SLURRY_CLAY_PARTS / total_parts)
    slurry_grog_kg = slurry_dry_kg * (SLURRY_GROG_PARTS / total_parts)

    notes: list[str] = [
        f"Pitelka {SLURRY_CLAY_PARTS}:{SLURRY_GROG_PARTS} fireclay:grog slurry wash: "
        f"{slurry_dry_kg:.2f} kg dry ({slurry_clay_kg:.2f} kg fireclay, "
        f"{slurry_grog_kg:.2f} kg grog)."
    ]
    if not setback_adequate:
        notes.append(
            f"Door setback {eff_setback_m * 1000.0:.1f} mm is shallower than jamb thickness "
            f"{jamb_thickness_m * 1000.0:.1f} mm; verify edge seal and stability."
        )

    return BrickedDoorSetback(
        opening_width_m=float(opening_width_m),
        opening_height_m=float(opening_height_m),
        door_thickness_m=float(door_thickness_m),
        jamb_thickness_m=float(jamb_thickness_m),
        setback_m=eff_setback_m,
        setback_adequate=setback_adequate,
        area_m2=area_m2,
        density_kg_m3=float(density_kg_m3),
        masonry_weight_kg=masonry_weight_kg,
        slurry_clay_parts=SLURRY_CLAY_PARTS,
        slurry_grog_parts=SLURRY_GROG_PARTS,
        slurry_dry_kg=slurry_dry_kg,
        slurry_clay_kg=slurry_clay_kg,
        slurry_grog_kg=slurry_grog_kg,
        notes=tuple(notes),
    )
