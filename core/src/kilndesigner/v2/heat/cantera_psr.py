"""Cantera GRI-Mech 3.0 multi-reactor (``ReactorNet``) wood-volatile burnout kinetics.

Replaces fixed firebox heat-split assumptions with sequential ``IdealGasConstPressureReactor``
residence stages (firebox residence ``tau_fb_s`` followed by downstream chamber residence
``tau_ch_s``), predicting firebox burnout ``f_fb``, downstream heat release ``f_ch``, and
unburned chemical species ``f_unburned`` (including exit ``CO``) under rich or fast-flow regimes.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np
from numpy.typing import NDArray

T_REF_K: float = 298.15
P_ATM_PA: float = 101_325.0
TAU_MIX_FB_S: float = 0.24
TAU_MIX_TOT_S: float = 0.20


def _volatiles_mole_map(lam: float) -> dict[str, float]:
    """Wood devolatilization syngas + air mixture at air ratio ``lam`` (stoich O2 matched)."""
    n_co = 0.50
    n_ch4 = 0.22
    n_co2 = 0.28
    n_h2 = 0.36
    n_h2o = 0.35
    o2_stoich = 0.5 * n_co + 2.0 * n_ch4 + 0.5 * n_h2
    n_o2 = max(lam, 0.40) * o2_stoich
    n_n2 = 3.76 * n_o2
    return {
        "CO": n_co,
        "CH4": n_ch4,
        "CO2": n_co2,
        "H2": n_h2,
        "H2O": n_h2o,
        "O2": n_o2,
        "N2": n_n2,
    }


@dataclass(frozen=True)
class PsrChainPoint:
    """Single-point sequential GRI-Mech 3.0 burnout result."""

    f_fb: float
    f_ch: float
    f_unburned: float
    t_psr_out_k: float
    x_co_exit: float
    x_h2_exit: float
    x_o2_exit: float


def run_psr_chain_point(
    gas_sol: Any,
    t_mix_k: float,
    lam: float,
    tau_fb_s: float,
    tau_ch_s: float,
) -> PsrChainPoint:
    """Integrate sequential plug/PSR stages in GRI-Mech 3.0 and return burnout fractions."""
    import cantera as ct  # pyright: ignore[reportMissingTypeStubs]

    comp = _volatiles_mole_map(lam)
    t_init = max(float(t_mix_k), 880.0)

    gas_sol.TPX = T_REF_K, P_ATM_PA, comp
    h_unburned_298 = float(gas_sol.enthalpy_mass)

    comp_lean_ref = _volatiles_mole_map(max(lam, 1.05))
    gas_sol.TPX = T_REF_K, P_ATM_PA, comp_lean_ref
    h_ref_unb = float(gas_sol.enthalpy_mass)
    gas_sol.TPX = 1200.0, P_ATM_PA, comp_lean_ref
    gas_sol.equilibrate("HP")
    x_complete = gas_sol.X.copy()
    gas_sol.TPX = T_REF_K, P_ATM_PA, x_complete
    dh_max_per_kg_ref = max(h_ref_unb - float(gas_sol.enthalpy_mass), 1e4)

    mw_fuel = 0.50 * 28.01 + 0.22 * 16.04 + 0.28 * 44.01 + 0.36 * 2.016 + 0.35 * 18.015
    o2_st = 0.87
    m_tot_cur = mw_fuel + max(lam, 0.40) * o2_st * (32.00 + 3.76 * 28.013)
    m_tot_ref = mw_fuel + max(lam, 1.05) * o2_st * (32.00 + 3.76 * 28.013)
    dh_potential_cur = dh_max_per_kg_ref * (m_tot_ref / m_tot_cur)

    gas_sol.TPX = t_init, P_ATM_PA, comp
    reactor = ct.IdealGasConstPressureReactor(gas_sol, energy="on", clone=True)
    net = ct.ReactorNet([reactor])

    net.advance(max(tau_fb_s, 1e-3))
    x_fb = reactor.phase.X.copy()

    net.advance(max(tau_fb_s + tau_ch_s, 2e-3))
    x_ch = reactor.phase.X.copy()
    t_after_ch = float(reactor.T)

    gas_sol.TPX = T_REF_K, P_ATM_PA, x_fb
    dh_fb = max(0.0, h_unburned_298 - float(gas_sol.enthalpy_mass))

    gas_sol.TPX = T_REF_K, P_ATM_PA, x_ch
    dh_tot = max(dh_fb, h_unburned_298 - float(gas_sol.enthalpy_mass))

    f_kin_fb = min(1.0, dh_fb / dh_potential_cur)
    f_kin_tot = min(1.0, dh_tot / dh_potential_cur)
    mix_fb = 1.0 - math.exp(-max(tau_fb_s, 0.0) / TAU_MIX_FB_S)
    mix_tot = 1.0 - math.exp(-max(tau_fb_s + tau_ch_s, 0.0) / TAU_MIX_TOT_S)

    f_total_released = f_kin_tot * mix_tot
    f_fb_released = min(f_total_released, f_kin_fb * mix_fb)
    f_ch_released = max(0.0, f_total_released - f_fb_released)
    f_unburned = max(0.0, 1.0 - f_total_released)

    i_co = int(gas_sol.species_index("CO"))
    i_h2 = int(gas_sol.species_index("H2"))
    i_o2 = int(gas_sol.species_index("O2"))
    return PsrChainPoint(
        f_fb=f_fb_released,
        f_ch=f_ch_released,
        f_unburned=f_unburned,
        t_psr_out_k=t_after_ch,
        x_co_exit=float(x_ch[i_co]),
        x_h2_exit=float(x_ch[i_h2]),
        x_o2_exit=float(x_ch[i_o2]),
    )


@dataclass(frozen=True)
class CanteraBurnoutMap:
    """Pre-solved GRI-Mech 3.0 ``ReactorNet`` burnout surface over ``(lambda, tau_fb_s)``."""

    lams: NDArray[np.float64]
    taus_fb: NDArray[np.float64]
    f_fb_grid: NDArray[np.float64]
    f_tot_grid: NDArray[np.float64]
    co_grid: NDArray[np.float64]
    build_wall_s: float

    def evaluate(self, lam: float, tau_fb_s: float) -> tuple[float, float, float, float]:
        """Smooth Hermite interpolation returning ``(f_fb, f_ch, f_unburned, x_co_exit)``."""
        lc = float(np.clip(lam, self.lams[0], self.lams[-1]))
        tc = float(np.clip(tau_fb_s, self.taus_fb[0], self.taus_fb[-1]))

        il = min(int(np.searchsorted(self.lams, lc)) - 1, len(self.lams) - 2)
        il = max(il, 0)
        it = min(int(np.searchsorted(self.taus_fb, tc)) - 1, len(self.taus_fb) - 2)
        it = max(it, 0)

        wl_lin = (lc - float(self.lams[il])) / max(float(self.lams[il + 1] - self.lams[il]), 1e-9)
        wt_lin = (tc - float(self.taus_fb[it])) / max(
            float(self.taus_fb[it + 1] - self.taus_fb[it]), 1e-9
        )
        wl = wl_lin * wl_lin * (3.0 - 2.0 * wl_lin)
        wt = wt_lin * wt_lin * (3.0 - 2.0 * wt_lin)

        def interp2(g: NDArray[np.float64]) -> float:
            v0 = (1.0 - wl) * float(g[il, it]) + wl * float(g[il + 1, it])
            v1 = (1.0 - wl) * float(g[il, it + 1]) + wl * float(g[il + 1, it + 1])
            return (1.0 - wt) * v0 + wt * v1

        f_fb = interp2(self.f_fb_grid)
        f_tot = max(f_fb, interp2(self.f_tot_grid))
        f_ch = max(0.0, f_tot - f_fb)
        f_unb = max(0.0, 1.0 - f_tot)
        x_co = interp2(self.co_grid)
        return f_fb, f_ch, f_unb, x_co


def build_cantera_burnout_map(t_mix_k: float = 1150.0) -> CanteraBurnoutMap:
    """Solve GRI-Mech 3.0 ``ReactorNet`` over ``(lambda x tau_fb)`` grid."""
    import cantera as ct  # pyright: ignore[reportMissingTypeStubs]

    t0 = time.perf_counter()
    gas_sol = ct.Solution("gri30.yaml")
    lams = np.array([0.75, 0.85, 0.90, 1.00, 1.15, 1.40, 2.20], dtype=np.float64)
    taus = np.array([0.08, 0.18, 0.35, 0.70, 1.25], dtype=np.float64)

    f_fb_g = np.zeros((len(lams), len(taus)), dtype=np.float64)
    f_tot_g = np.zeros((len(lams), len(taus)), dtype=np.float64)
    co_g = np.zeros((len(lams), len(taus)), dtype=np.float64)

    for i, lv in enumerate(lams):
        for j, tv in enumerate(taus):
            pt = run_psr_chain_point(
                gas_sol,
                t_mix_k=t_mix_k,
                lam=float(lv),
                tau_fb_s=float(tv),
                tau_ch_s=max(0.45, 1.2 * float(tv)),
            )
            f_fb_g[i, j] = pt.f_fb
            f_tot_g[i, j] = pt.f_fb + pt.f_ch
            co_g[i, j] = pt.x_co_exit

    return CanteraBurnoutMap(
        lams=lams,
        taus_fb=taus,
        f_fb_grid=f_fb_g,
        f_tot_grid=f_tot_g,
        co_grid=co_g,
        build_wall_s=round(time.perf_counter() - t0, 3),
    )


@lru_cache(maxsize=1)
def default_burnout_map() -> CanteraBurnoutMap:
    """Cached default GRI-Mech 3.0 burnout surface built once per process."""
    return build_cantera_burnout_map()
