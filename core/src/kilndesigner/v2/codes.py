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
from typing import Literal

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
