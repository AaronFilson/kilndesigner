"""Arrhenius Orton self-supporting witness-cone time-temperature equivalence kinetics.

Follows Orton Pyrometric Standards (ASTM C24 / Orton Self-Supporting Witness Cone charts at
60 °C/h and 150 °C/h final-hour heating rates) by fitting an apparent activation temperature
``E_a / R`` and cone-specific pre-exponential factors ``log_e A_c`` across standard cones,
enabling continuous ``cone_of_history(times_s, temps_k)`` and spatial ``delta_cone`` evaluation
across arbitrary transient firings.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from numpy.typing import NDArray

R_GAS: float = 8.31446261815324  # J / (mol K)
MIN_ACTIVE_TEMP_K: float = 700.0  # neglect sub-700 K integration tail

# Orton Self-Supporting Cones (name, ordinal, T_end at 60 C/h [C], T_end at 150 C/h [C]).
# Note: '022' -> -21, '01' -> 0, '1' -> 1, ..., '14' -> 14 on a continuous signed scale.
ORTON_SELF_SUPPORTING_TABLE: tuple[tuple[str, float, float, float], ...] = (
    ("022", -21.0, 586.0, 600.0),
    ("021", -20.0, 614.0, 628.0),
    ("020", -19.0, 635.0, 650.0),
    ("019", -18.0, 683.0, 695.0),
    ("018", -17.0, 717.0, 734.0),
    ("017", -16.0, 747.0, 763.0),
    ("016", -15.0, 792.0, 809.0),
    ("015", -14.0, 804.0, 825.0),
    ("014", -13.0, 838.0, 855.0),
    ("013", -12.0, 852.0, 869.0),
    ("012", -11.0, 884.0, 900.0),
    ("011", -10.0, 894.0, 915.0),
    ("010", -9.0, 894.0, 919.0),
    ("09", -8.0, 923.0, 955.0),
    ("08", -7.0, 955.0, 983.0),
    ("07", -6.0, 984.0, 1008.0),
    ("06", -5.0, 999.0, 1023.0),
    ("05", -4.0, 1046.0, 1062.0),
    ("04", -3.0, 1060.0, 1098.0),
    ("03", -2.0, 1101.0, 1131.0),
    ("02", -1.0, 1120.0, 1148.0),
    ("01", 0.0, 1137.0, 1178.0),
    ("1", 1.0, 1154.0, 1179.0),
    ("2", 2.0, 1162.0, 1179.0),
    ("3", 3.0, 1168.0, 1196.0),
    ("4", 4.0, 1186.0, 1209.0),
    ("5", 5.0, 1196.0, 1221.0),
    ("6", 6.0, 1222.0, 1243.0),
    ("7", 7.0, 1240.0, 1263.0),
    ("8", 8.0, 1263.0, 1280.0),
    ("9", 9.0, 1280.0, 1300.0),
    ("10", 10.0, 1305.0, 1326.0),
    ("11", 11.0, 1315.0, 1338.0),
    ("12", 12.0, 1326.0, 1347.0),
    ("13", 13.0, 1346.0, 1368.0),
    ("14", 14.0, 1366.0, 1388.0),
)


@dataclass(frozen=True)
class ConeKinetics:
    """Calibrated Arrhenius heat-work equivalence scale across Orton Self-Supporting Cones."""

    names: tuple[str, ...]
    ordinals: NDArray[np.float64]
    log_a: NDArray[np.float64]
    ea_over_r: float
    t60_k: NDArray[np.float64]
    t150_k: NDArray[np.float64]

    def cone_of_history(
        self,
        times_s: Sequence[float] | NDArray[np.float64],
        temps_k: Sequence[float] | NDArray[np.float64],
    ) -> float:
        """Return continuous Orton cone ordinal (e.g. ``10.0`` = Cone 10, ``-5.0`` = Cone 06)."""
        t = np.asarray(times_s, dtype=np.float64)
        temp = np.asarray(temps_k, dtype=np.float64)
        if t.size < 2 or temp.size != t.size:
            return float(self.ordinals[0])
        tm = 0.5 * (temp[:-1] + temp[1:])
        dt = np.maximum(np.diff(t), 0.0)
        mask = tm > MIN_ACTIVE_TEMP_K
        if not np.any(mask):
            return float(self.ordinals[0])
        integral = float(np.sum(dt[mask] * np.exp(-self.ea_over_r / tm[mask])))
        if integral <= 0.0:
            return float(self.ordinals[0])
        log_i = math.log(integral)
        log_targets = -self.log_a
        if log_i <= float(log_targets[0]):
            return float(self.ordinals[0])
        if log_i >= float(log_targets[-1]):
            slope = float(
                (self.ordinals[-1] - self.ordinals[-2])
                / max(float(log_targets[-1] - log_targets[-2]), 1e-6)
            )
            return float(self.ordinals[-1]) + slope * (log_i - float(log_targets[-1]))
        return float(np.interp(log_i, log_targets, self.ordinals))


def _ramp_heat_work_log(ea_over_r: float, t_end_k: float, rate_k_per_s: float) -> float:
    ts = np.linspace(MIN_ACTIVE_TEMP_K, t_end_k, 512)
    val = float(np.trapezoid(np.exp(-ea_over_r / ts), ts)) / rate_k_per_s
    return math.log(max(val, 1e-300))


def _bisect_ea_over_r() -> float:
    rates = (60.0 / 3600.0, 150.0 / 3600.0)
    stoneware = [row for row in ORTON_SELF_SUPPORTING_TABLE if 6.0 <= row[1] <= 12.0]

    def err_sq(ea_r: float) -> float:
        total = 0.0
        for _, _, t60_c, t150_c in stoneware:
            lw1 = _ramp_heat_work_log(ea_r, t60_c + 273.15, rates[0])
            lw2 = _ramp_heat_work_log(ea_r, t150_c + 273.15, rates[1])
            total += (lw2 - lw1) ** 2
        return total

    lo, hi = 40_000.0, 95_000.0
    phi = 0.5 * (math.sqrt(5.0) - 1.0)
    x1 = hi - phi * (hi - lo)
    x2 = lo + phi * (hi - lo)
    f1, f2 = err_sq(x1), err_sq(x2)
    for _ in range(42):
        if f1 < f2:
            hi, x2, f2 = x2, x1, f1
            x1 = hi - phi * (hi - lo)
            f1 = err_sq(x1)
        else:
            lo, x1, f1 = x1, x2, f2
            x2 = lo + phi * (hi - lo)
            f2 = err_sq(x2)
    return 0.5 * (lo + hi)


@lru_cache(maxsize=1)
def fit_cone_kinetics() -> ConeKinetics:
    """Build and cache the fitted Arrhenius Orton Self-Supporting Witness-Cone kinetic scale."""
    ea_over_r = _bisect_ea_over_r()
    r60 = 60.0 / 3600.0
    r150 = 150.0 / 3600.0
    names = tuple(r[0] for r in ORTON_SELF_SUPPORTING_TABLE)
    ordinals = np.array([r[1] for r in ORTON_SELF_SUPPORTING_TABLE], dtype=np.float64)
    t60_k = np.array([r[2] + 273.15 for r in ORTON_SELF_SUPPORTING_TABLE], dtype=np.float64)
    t150_k = np.array([r[3] + 273.15 for r in ORTON_SELF_SUPPORTING_TABLE], dtype=np.float64)

    raw_log_a = np.array(
        [
            -0.5
            * (
                _ramp_heat_work_log(ea_over_r, float(t60), r60)
                + _ramp_heat_work_log(ea_over_r, float(t150), r150)
            )
            for t60, t150 in zip(t60_k, t150_k, strict=True)
        ],
        dtype=np.float64,
    )
    # Enforce strictly decreasing log_A (monotone increasing critical integral -log_A).
    mono_log_targets = np.maximum.accumulate(-raw_log_a)
    mono_log_a = -mono_log_targets
    return ConeKinetics(
        names=names,
        ordinals=ordinals,
        log_a=mono_log_a,
        ea_over_r=ea_over_r,
        t60_k=t60_k,
        t150_k=t150_k,
    )


def continuous_cone_number(
    times_s: Sequence[float] | NDArray[np.float64],
    temps_k: Sequence[float] | NDArray[np.float64],
) -> float:
    """Evaluate continuous Orton cone ordinal for a transient temperature trace ``T(t)``."""
    return fit_cone_kinetics().cone_of_history(times_s, temps_k)


def format_cone_label(ordinal: float) -> str:
    """Format a continuous cone ordinal (e.g. ``-5.0 -> '06'``, ``10.2 -> '10.2'``)."""
    if ordinal < 0.5:
        zero_num = max(1, round(1.0 - ordinal))
        return f"0{zero_num}" if abs(ordinal - round(ordinal)) < 0.08 else f"~{ordinal:.1f}"
    return f"{ordinal:.1f}"


def delta_cone(
    times_s: Sequence[float] | NDArray[np.float64],
    hot_temps_k: Sequence[float] | NDArray[np.float64],
    cold_temps_k: Sequence[float] | NDArray[np.float64],
) -> float:
    """Return signed difference in achieved cone number between ``hot`` and ``cold`` traces."""
    scale = fit_cone_kinetics()
    c_hot = scale.cone_of_history(times_s, hot_temps_k)
    c_cold = scale.cone_of_history(times_s, cold_temps_k)
    return c_hot - c_cold
