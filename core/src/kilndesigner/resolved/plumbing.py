"""Burner plumbing hydraulics, safety interlocks, propane tank sizing, BOM, and 3D CAD trains.

Supports four burner topologies:
- ``venturi``: atmospheric Venturi mixers (Ransome B1–B5, GACO MR750/MR100, Eclipse TR-80)
- ``power-burner``: packaged blower burners (Ward MB200–MB700)
- ``forced-air-pipe``: shop-built 2-1/2" pipe tee mixers with Dayton 1TDT8 blower & plenum
- ``oil-drip``: gravity-feed drip oil lines with metering needle valves & tank shutoff

Grounded in ``docs/research/forced-air-burners.md``, ``docs/research/kiln-hardware.md``,
and ``core/src/kilndesigner/data/gas.yaml``.
"""

from __future__ import annotations

import functools
import itertools
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import build123d as bd
import yaml

from kilndesigner.resolved.model import Strict, Value
from kilndesigner.resolved.solid import KilnPart, box, cylinder_at, plus
from kilndesigner.resolved.steel import IN
from kilndesigner.units import parse_quantity, si

FT = 0.3048
IN_WC = 249.0889
_IN_WC_UNIT = re.compile(r"\bin\.?\s*w\.?\s*c\.?\b", re.IGNORECASE)

PlumbingTopology = Literal["venturi", "power-burner", "forced-air-pipe", "oil-drip"]

PROPANE_HHV_BTU_FT3 = 2500.0
PROPANE_SG = 1.53
NATURAL_GAS_HHV_BTU_FT3 = 1020.0
NATURAL_GAS_SG = 0.60
ORIFICE_K = 0.80  # sharp-edged spud orifice coefficient (Olsen / NFPA 54)
AIR_SCFM_PER_100K_BTU = 18.25  # propane combustion air @ 15% excess air
ZINC_MELT_C = 419.5  # 787 °F galvanized zinc oxidation/fume hazard
PIPE_ROUGH_FT = 0.0246  # Schedule 40 Darcy friction factor at blower conditions
DATA_GAS_YAML = Path(__file__).resolve().parents[1] / "data" / "gas.yaml"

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


@functools.lru_cache(maxsize=1)
def _load_gas_yaml() -> dict[str, Any]:
    raw: dict[str, Any] = yaml.safe_load(DATA_GAS_YAML.read_text(encoding="utf-8"))
    return raw


def _interp_curve(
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


def _fuse(first: bd.Part, *rest: bd.Part) -> bd.Part:
    out = first
    for item in rest:
        out = plus(out, item)
    return out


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
    return _interp_curve(xs, ys, static_in_wc)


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


def tank_vaporization_btu_hr(tank_type: str, ambient_f: float = 40.0) -> float:
    """Propane vaporization limit (BTU/hr) from ``data/gas.yaml`` at ambient °F."""
    data = _load_gas_yaml()
    key = tank_type.lower().replace(" ", "")
    if "100lb" in key:
        sec = data["cylinder_100lb_conservative"]
        return _interp_curve(sec["temps_f"], sec["btu_hr"], ambient_f)
    tanks = data["tanks_one_third_full"]
    temps = tanks["temps_f"]
    gallons_map: dict[int, list[float]] = tanks["gallons"]
    digits = "".join(ch for ch in key if ch.isdigit())
    gal = int(digits) if digits else 250
    if gal not in gallons_map:
        gal = min(gallons_map, key=lambda g: abs(g - gal))
    return _interp_curve(temps, gallons_map[gal], ambient_f)


@dataclass(frozen=True)
class PlumbingBomRow:
    """One line in the burner plumbing hardware bill of materials."""

    item: str
    specification: str
    quantity: int


@dataclass(frozen=True)
class PlumbingSpec:
    """Unified inputs covering Venturi, power-burner, forced-air-pipe, and oil-drip trains."""

    topology: PlumbingTopology
    fuel: str
    burner_count: int
    total_btu_hr: float
    manifold_pressure_in_wc: float = 11.0
    supply_run_ft: float = 20.0
    pressure_mode: Literal["11_wc", "10_psig"] = "11_wc"
    regulator_stage: Literal["single", "two-stage"] = "two-stage"
    galvanized: bool = False
    pipe_temp_c: float = 120.0
    airflow_switch: bool = False
    solenoid_valve: bool = False
    pilot_safety: bool = False
    tank_type: str = "250gal"
    ambient_f: float = 40.0
    tee_mode: Literal["air-in-run", "air-in-branch"] = "air-in-run"
    blower_speed: Literal["high", "low"] = "high"
    bleed_cfm: float = 0.0
    air_ratio: float = 1.15


@dataclass(frozen=True)
class PlumbingCheckResult:
    """Full hydraulic, safety-train, vaporization, and BOM verification result."""

    topology: PlumbingTopology
    total_btu_hr: float
    per_burner_btu_hr: float
    nfpa54_pipe_size: str
    orifice: OrificeSizing | None = None
    blower: BlowerOperatingPoint | None = None
    tank_capacity_btu_hr: float | None = None
    galvanized_hazard: bool = False
    tier2_interlock_ok: bool = True
    bom: tuple[PlumbingBomRow, ...] = ()
    status: str = "pass"  # "pass" | "warning" | "insufficient"
    warnings: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "topology": self.topology,
            "total_btu_hr": self.total_btu_hr,
            "per_burner_btu_hr": self.per_burner_btu_hr,
            "nfpa54_pipe_size": self.nfpa54_pipe_size,
            "orifice": (
                None
                if self.orifice is None
                else {
                    "drill": self.orifice.drill_name,
                    "diameter_in": self.orifice.diameter_in,
                    "actual_cfh": self.orifice.actual_cfh,
                    "actual_btu_hr": self.orifice.actual_btu_hr,
                    "pressure_in_wc": self.orifice.pressure_in_wc,
                }
            ),
            "blower": (
                None
                if self.blower is None
                else {
                    "required_air_cfm": self.blower.required_air_cfm,
                    "total_cfm": self.blower.total_cfm,
                    "blower_capacity_cfm": self.blower.blower_capacity_cfm,
                    "system_static_in_wc": self.blower.system_static_in_wc,
                    "tee_mode": self.blower.tee_mode,
                    "tee_dp_in_wc": self.blower.tee_dp_in_wc,
                    "surge_warning": self.blower.surge_warning,
                    "motor_cooling_warning": self.blower.motor_cooling_warning,
                    "iso5167_orifice_in": self.blower.iso5167_orifice_in,
                    "iso5167_dp_in_wc": self.blower.iso5167_dp_in_wc,
                }
            ),
            "tank_capacity_btu_hr": self.tank_capacity_btu_hr,
            "galvanized_hazard": self.galvanized_hazard,
            "tier2_interlock_ok": self.tier2_interlock_ok,
            "bom": [{"item": r.item, "spec": r.specification, "qty": r.quantity} for r in self.bom],
            "status": self.status,
            "warnings": list(self.warnings),
            "notes": list(self.notes),
        }

    def bom_markdown(self) -> str:
        lines = [
            "| Component | Specification | Qty |",
            "|---|---|---:|",
            *(f"| {r.item} | {r.specification} | {r.quantity} |" for r in self.bom),
        ]
        return "\n".join(lines)

    def markdown(self) -> str:
        lines = [
            f'- **Plumbing topology:** `{self.topology}`, header `{self.nfpa54_pipe_size}" Sch 40` '
            f"({self.total_btu_hr:,.0f} BTU/hr total) — **{self.status}**",
        ]
        if self.orifice is not None:
            lines.append(
                f"- **Orifice spud:** `{self.orifice.drill_name}` "
                f'({self.orifice.diameter_in:.4f}" @ {self.orifice.pressure_in_wc:.1f}" wc -> '
                f"{self.orifice.actual_btu_hr:,.0f} BTU/hr/burner)"
            )
        if self.blower is not None:
            lines.append(
                f"- **Dayton 1TDT8 ({self.blower.tee_mode}):** {self.blower.total_cfm:.0f} cfm "
                f'@ {self.blower.system_static_in_wc:.2f}" wc '
                f'(ISO 5167 plate {self.blower.iso5167_orifice_in:.2f}", '
                f'{self.blower.iso5167_dp_in_wc:.2f}" wc dP)'
            )
        if self.tank_capacity_btu_hr is not None:
            lines.append(
                f"- **Propane vaporization capacity:** {self.tank_capacity_btu_hr:,.0f} BTU/hr"
            )
        for msg in (*self.warnings, *self.notes):
            lines.append(f"  - {msg}")
        lines.extend(["", self.bom_markdown()])
        return "\n".join(lines)


class PlumbingConfig(Strict):
    """Optional ``plumbing:`` YAML section for any resolved fuel-fired kiln."""

    topology: Value
    manifold_pressure: Value | None = None
    supply_run: Value | None = None
    pressure_mode: Value | None = None
    regulator_stage: Value | None = None
    galvanized: Value | None = None
    pipe_temp: Value | None = None
    airflow_switch: Value | None = None
    solenoid_valve: Value | None = None
    pilot_safety: Value | None = None
    tank_type: Value | None = None
    tee_mode: Value | None = None
    blower_speed: Value | None = None
    bleed_cfm: Value | None = None


def pressure_in_wc(value: Value) -> float:
    """Parse a pressure ``Value`` (including ``'in WC'`` / ``'in w.c.'``) to inches w.c."""
    text = _IN_WC_UNIT.sub("inch_H2O", str(value.value))
    return si(parse_quantity(text, "[pressure]"), "Pa") / IN_WC


def spec_from_config(
    cfg: PlumbingConfig | None,
    *,
    default_topology: PlumbingTopology,
    fuel: str,
    burner_count: int,
    total_btu_hr: float,
    default_pressure_in_wc: float = 11.0,
    ambient_f: float = 60.0,
    air_ratio: float = 1.15,
) -> PlumbingSpec:
    """Build a ``PlumbingSpec`` from an optional ``PlumbingConfig`` and kiln firing data."""
    if cfg is None:
        return PlumbingSpec(
            topology=default_topology,
            fuel=fuel,
            burner_count=burner_count,
            total_btu_hr=total_btu_hr,
            manifold_pressure_in_wc=default_pressure_in_wc,
            ambient_f=ambient_f,
            air_ratio=air_ratio,
        )
    topo_text = cfg.topology.text()
    valid_topos = ("venturi", "power-burner", "forced-air-pipe", "oil-drip")
    if topo_text not in valid_topos:
        raise ValueError(f"unknown plumbing topology {topo_text!r}")
    topo: PlumbingTopology = topo_text  # type: ignore[assignment]
    p_wc = (
        pressure_in_wc(cfg.manifold_pressure)
        if cfg.manifold_pressure is not None
        else default_pressure_in_wc
    )
    run_ft = cfg.supply_run.metres() / FT if cfg.supply_run is not None else 20.0
    pmode_raw = "11_wc" if cfg.pressure_mode is None else cfg.pressure_mode.text()
    pmode: Literal["11_wc", "10_psig"] = "10_psig" if "10" in pmode_raw else "11_wc"
    stage_raw = "two-stage" if cfg.regulator_stage is None else cfg.regulator_stage.text()
    rstage: Literal["single", "two-stage"] = "single" if "single" in stage_raw else "two-stage"
    pipe_temp_c = cfg.pipe_temp.kelvin() - 273.15 if cfg.pipe_temp is not None else 120.0
    tmode_raw = "air-in-run" if cfg.tee_mode is None else cfg.tee_mode.text()
    tmode: Literal["air-in-run", "air-in-branch"] = (
        "air-in-branch" if "branch" in tmode_raw else "air-in-run"
    )
    spd_raw = "high" if cfg.blower_speed is None else cfg.blower_speed.text()
    spd: Literal["high", "low"] = "low" if "low" in spd_raw else "high"
    return PlumbingSpec(
        topology=topo,
        fuel=fuel,
        burner_count=burner_count,
        total_btu_hr=total_btu_hr,
        manifold_pressure_in_wc=p_wc,
        supply_run_ft=run_ft,
        pressure_mode=pmode,
        regulator_stage=rstage,
        galvanized=False if cfg.galvanized is None else bool(cfg.galvanized.count()),
        pipe_temp_c=pipe_temp_c,
        airflow_switch=False if cfg.airflow_switch is None else bool(cfg.airflow_switch.count()),
        solenoid_valve=False if cfg.solenoid_valve is None else bool(cfg.solenoid_valve.count()),
        pilot_safety=False if cfg.pilot_safety is None else bool(cfg.pilot_safety.count()),
        tank_type="250gal" if cfg.tank_type is None else cfg.tank_type.text(),
        ambient_f=ambient_f,
        tee_mode=tmode,
        blower_speed=spd,
        bleed_cfm=0.0 if cfg.bleed_cfm is None else cfg.bleed_cfm.number(),
        air_ratio=air_ratio,
    )


def check_plumbing(spec: PlumbingSpec) -> PlumbingCheckResult:
    """Validate burner train hydraulics, safety interlocks, tank supply, and BOM."""
    if spec.burner_count < 1 or spec.total_btu_hr <= 0.0:
        raise ValueError("burner_count and total_btu_hr must be positive")
    each_btu = spec.total_btu_hr / spec.burner_count
    warnings: list[str] = []
    notes: list[str] = []
    insufficient = False

    is_oil = spec.topology == "oil-drip"
    pipe_size = (
        "1/2"
        if is_oil
        else select_nfpa54_pipe(
            spec.total_btu_hr, spec.supply_run_ft, spec.fuel, spec.pressure_mode
        )
    )
    orifice = (
        None if is_oil else size_orifice_drill(each_btu, spec.manifold_pressure_in_wc, spec.fuel)
    )

    blower: BlowerOperatingPoint | None = None
    if spec.topology == "forced-air-pipe":
        blower = check_forced_air_blower(
            spec.total_btu_hr,
            spec.burner_count,
            air_ratio=spec.air_ratio,
            tee_mode=spec.tee_mode,
            blower_speed=spec.blower_speed,
            bleed_cfm=spec.bleed_cfm,
        )
        if blower.blower_capacity_cfm < blower.total_cfm:
            insufficient = True
            warnings.append(
                f"Dayton 1TDT8 delivers {blower.blower_capacity_cfm:.0f} CFM vs "
                f'{blower.total_cfm:.0f} CFM required at {blower.system_static_in_wc:.2f}" wc.'
            )
        if blower.surge_warning:
            warnings.append(
                "Blower <35% free-air peak: risk of rotating stall/surge; crack bleed gate."
            )
        if blower.motor_cooling_warning:
            warnings.append("Open Air-Over PSC motor airflow <10% free air: thermal trip risk.")
        if spec.tee_mode == "air-in-branch":
            notes.append(
                "Air enters 90° tee branch (~3x K vs Air-in-RUN); rotate tee for lower blower drop."
            )

    galv_hazard = spec.galvanized and spec.pipe_temp_c > ZINC_MELT_C
    if galv_hazard:
        warnings.append(
            f"Galvanized fittings exceed {ZINC_MELT_C:.1f} °C (787 °F) zinc melt: "
            "toxic zinc-oxide fume risk; replace hot-end fittings with Sch 40 black iron or SS."
        )

    needs_interlock = spec.topology in ("forced-air-pipe", "power-burner")
    interlock_ok = True
    if needs_interlock and not (spec.airflow_switch and spec.solenoid_valve):
        interlock_ok = False
        warnings.append(
            "Forced-air/power burner missing Tier-2 airflow proving switch (AFS-222-112) "
            "+ NC gas solenoid (ASCO 8214G030)."
        )
    if spec.pressure_mode == "10_psig" and spec.regulator_stage == "single":
        notes.append(
            "High-pressure 10 psig header requires UL 569 hose & dedicated 1st-stage regulator."
        )

    tank_cap: float | None = None
    if not is_oil and "natural" not in spec.fuel.lower():
        tank_cap = tank_vaporization_btu_hr(spec.tank_type, spec.ambient_f)
        if tank_cap < spec.total_btu_hr:
            insufficient = True
            warnings.append(
                f"Propane tank ({spec.tank_type} @ {spec.ambient_f:.0f} °F) vaporizes "
                f"{tank_cap:,.0f} BTU/hr < {spec.total_btu_hr:,.0f} BTU/hr firing draw."
            )

    bom: list[PlumbingBomRow] = [
        PlumbingBomRow(
            "Supply header pipe",
            f'{pipe_size}" Sch 40 black iron (~{spec.supply_run_ft:.0f} ft)',
            1,
        ),
        PlumbingBomRow("Main manual shutoff valve", f'{pipe_size}" quarter-turn ball valve', 1),
        PlumbingBomRow(
            "Individual burner shutoff & metering valves",
            '1/2" ball + needle valve' if is_oil else '1/2" quarter-turn + fine control valve',
            spec.burner_count,
        ),
    ]
    if not is_oil:
        bom.append(
            PlumbingBomRow(
                "LP/Gas pressure regulator",
                'Fisher R622 10 psig -> 11" wc'
                if spec.pressure_mode == "11_wc"
                else "Fisher R622H 10 psig first-stage",
                1,
            )
        )
        bom.append(PlumbingBomRow("Manifold pressure gauge", '0–15" wc or 0–30 psi dial', 1))
        bom.append(PlumbingBomRow("Tee fittings", "black-iron tee for gauge takeoff", 1))
        if orifice is not None:
            bom.append(
                PlumbingBomRow(
                    "Orifice spuds",
                    f'{orifice.drill_name} ({orifice.diameter_in:.4f}" drilled brass)',
                    spec.burner_count,
                )
            )
    if spec.topology == "forced-air-pipe":
        bom.extend(
            [
                PlumbingBomRow("Centrifugal blower", "Dayton 1TDT8 (1/5 HP, 115 V)", 1),
                PlumbingBomRow("Air plenum + blast gates", '22 ga sheet plenum + 4" dampers', 1),
                PlumbingBomRow(
                    "Pipe burner mixers & elbows",
                    '2-1/2" Sch 40 black-iron tee + elbow + tip',
                    spec.burner_count,
                ),
            ]
        )
    if spec.airflow_switch:
        bom.append(PlumbingBomRow("Air-proving switch", "Cleveland Controls AFS-222-112", 1))
    if spec.solenoid_valve:
        bom.append(PlumbingBomRow("Fuel safety shutoff solenoid", "ASCO 8214G030 NC (120V)", 1))
    if spec.pilot_safety:
        bom.append(PlumbingBomRow("Pilot safety valve", "Baso H15/H91", 1))

    status = "insufficient" if insufficient else ("warning" if warnings else "pass")
    return PlumbingCheckResult(
        topology=spec.topology,
        total_btu_hr=spec.total_btu_hr,
        per_burner_btu_hr=each_btu,
        nfpa54_pipe_size=pipe_size,
        orifice=orifice,
        blower=blower,
        tank_capacity_btu_hr=tank_cap,
        galvanized_hazard=galv_hazard,
        tier2_interlock_ok=interlock_ok,
        bom=tuple(bom),
        status=status,
        warnings=tuple(warnings),
        notes=tuple(notes),
    )


def plumbing_parts(
    *,
    header_start: tuple[float, float, float],
    header_axis: Literal["x", "y"],
    header_length: float,
    burner_anchors: tuple[tuple[float, float, float], ...],
    topology: PlumbingTopology,
    pipe_od_m: float = 1.05 * IN,
    drop_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
    name_prefix: str = "gas",
) -> list[KilnPart]:
    """Build a continuous tubular fuel/air train cleanly anchored to burner locations."""
    if header_length <= 0.0:
        raise ValueError("header_length must be positive")
    parts: list[KilnPart] = []
    r_pipe = pipe_od_m / 2.0
    v_h = (1.0, 0.0, 0.0) if header_axis == "x" else (0.0, 1.0, 0.0)

    # Header manifold pipe + shutoff valve + regulator body + gauge riser + burner feed drops
    train = cylinder_at(header_start, v_h, r_pipe, header_length)
    valve_pos = (
        header_start[0] + v_h[0] * 0.08,
        header_start[1] + v_h[1] * 0.08,
        header_start[2] + v_h[2] * 0.08,
    )
    valve = box(
        (valve_pos[0] - 0.025, valve_pos[1] - 0.025, valve_pos[2] - 0.025),
        (valve_pos[0] + 0.025, valve_pos[1] + 0.025, valve_pos[2] + 0.025),
    )
    reg_pos = (
        header_start[0] - v_h[0] * 0.08,
        header_start[1] - v_h[1] * 0.08,
        header_start[2] - v_h[2] * 0.08,
    )
    inlet_stub = cylinder_at(reg_pos, v_h, r_pipe, 0.085)
    reg = box(
        (reg_pos[0] - 0.045, reg_pos[1] - 0.045, reg_pos[2] - 0.03),
        (reg_pos[0] + 0.045, reg_pos[1] + 0.045, reg_pos[2] + 0.03),
    )
    gauge_stem = cylinder_at(
        (valve_pos[0] + v_h[0] * 0.12, valve_pos[1] + v_h[1] * 0.12, valve_pos[2]),
        (0.0, 0.0, 1.0),
        0.008,
        0.055,
    )
    gauge_dial = cylinder_at(
        (valve_pos[0] + v_h[0] * 0.12, valve_pos[1] + v_h[1] * 0.12, valve_pos[2] + 0.055),
        (0.0, 1.0, 0.0) if header_axis == "x" else (1.0, 0.0, 0.0),
        0.028,
        0.018,
    )
    train = _fuse(train, valve, inlet_stub, reg, gauge_stem, gauge_dial)

    spud_r = min(r_pipe * 0.72, 0.011)
    for bx, by, bz in burner_anchors:
        hx = bx if header_axis == "x" else header_start[0]
        hy = by if header_axis == "y" else header_start[1]
        hz = header_start[2]
        dx, dy, dz = bx - hx, by - hy, bz - hz
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
        if dist > 1e-4:
            dir_v = (dx / dist, dy / dist, dz / dist)
            train = _fuse(train, cylinder_at((hx, hy, hz), dir_v, spud_r, dist))
        else:
            train = _fuse(train, cylinder_at((hx, hy, hz), drop_dir, spud_r, 0.06))

    parts.append(KilnPart(f"{name_prefix} manifold train", "plumbing", "Sch 40 black iron", train))

    if topology in ("forced-air-pipe", "power-burner"):
        # Blower housing + flush discharge collar stopping cleanly at reg outer face (-0.045 * v_h)
        bx = reg_pos[0] - v_h[0] * 0.18
        by = reg_pos[1] - v_h[1] * 0.18
        bz = reg_pos[2] - v_h[2] * 0.18
        housing = box((bx - 0.11, by - 0.11, bz - 0.11), (bx + 0.11, by + 0.11, bz + 0.11))
        c_start = (
            bx + v_h[0] * 0.10,
            by + v_h[1] * 0.10,
            bz + v_h[2] * 0.10,
        )
        collar = cylinder_at(c_start, v_h, 0.032, 0.035)
        blower = _fuse(housing, collar)
        parts.append(KilnPart(f"{name_prefix} blower unit", "blower", "18 ga steel", blower))

    return parts
