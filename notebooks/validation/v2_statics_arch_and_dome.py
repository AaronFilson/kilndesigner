"""Validation: v2 Heyman arch thrust-line and dome membrane solvers (ADR 0009, ADR 0017)."""

import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium")


@app.cell
def _():
    import marimo as mo
    from published import compare, markdown

    return compare, markdown, mo


@app.cell
def _(mo):
    mo.md(r"""
    # v2 statics: arch thrust-line and dome membrane solvers (`kilndesigner.v2.statics`)

    Validates the rigid-block LP solvers (`arch.py`, `dome.py`) and sourced friction constants
    (`sources.py`) against published tables and analytical limits:

    - **HarbisonWalker 12 ft arch worked example** (`docs/research/kiln-hardware.md` §4.3,
      Handbook UR-25–UR-27): 12 ft span, 13½ in thick, 192 lb/ft³ basic brick, 2¼ in/ft rise
      (`T/S = 9.375 %`, between the 9 % and 10 % table rows). Published per foot of arch length:
      `W = 3,032.64 lb/ft`, `W/2 = 1,516.32 lb/ft`, cold `H = 1,940.89 lb/ft` (`0.64 W`), and
      heated `H_max = 3,571.24 lb/ft` (`1.84 H` at `T/S = 9 %`).
    - **HarbisonWalker heated-thrust factor table** (`docs/research/arch-thrust-theory.md` §3):
      `d = 1.608 in/ft` (60° central angle) at `T/S = 4 %, 7 %, 10 %` (`1.43, 1.98, 3.30`), and
      **Pitelka's 4½ in on 36 in arch** (`d = 2.302 in/ft`, `T/S = 12.5 %`, derived factor `2.44`).
    - **Couplet–Heyman minimum thickness ratio**: semicircular arch with radial joints requires
      `t/R_c = 0.1075` (Milankovitch, as Maia Avelino et al. 2020 quote it); hemispherical dome
      requires `t/R = 0.04284` with or without hoop compression (Heyman `0.042`; Nodargi & Bisegna
      `0.04284`), and springing thrust `0.198 W` at `t/R = 0.10` (TNA / Lau 2006).
    - **Oliveira et al. (2021) dry refractory joint friction**
      (`docs/research/mortar-and-brick-strength.md` §S1, *Eng. Struct.* 2021): average friction
      angle `30.9°` (`μ = 0.60`) at 20 °C and `26.5°` (`μ = 0.50`, lowest of 300–900 °C) at
      300 °C. Confirmed here that `μ = 0.50` does not change the minimum stable thickness of a
      semicircular arch or hemispherical dome (whereas `μ = 0.30` fails by sliding).
    """)
    return


@app.cell
def _(compare):
    import math

    from kilndesigner.v2.statics import arch, dome, sources
    from kilndesigner.v2.statics.rigid import Problem, assemble, force_on, solve

    in_to_m = 0.0254
    lb_ft3_to_kg_m3 = 16.018463373960138
    lb_per_ft_to_n_per_m = 4.4482216152605 / 0.3048

    def _closed_form_h(ring: arch.ArchRing, r_p: float, y_c: float) -> float:
        r, t, phi = ring.radius, ring.thickness, ring.half_angle
        w = ring.density * 9.80665
        m_p = w * (
            r_p * math.sin(phi) * phi * t * (r + t / 2.0)
            - ((r + t) ** 3 - r**3) * (1.0 - math.cos(phi)) / 3.0
        )
        return m_p / (y_c - r_p * math.cos(phi))

    hw_ref = "HarbisonWalker UR-25–27, kiln-hardware.md §4.3"
    hw_tbl = "HarbisonWalker table, arch-thrust-theory.md §3"
    heyman_arch_ref = "Couplet–Heyman / Milankovitch"
    heyman_dome_ref = "Heyman 0.042 / Nodargi & Bisegna"
    oliveira_ref = "Oliveira et al. 2021, §S1"

    # 1. HarbisonWalker 12 ft industrial arch worked example (12 ft, 13.5 in, 192 pcf, 2.25 in/ft)
    span_12 = 12.0 * 12.0 * in_to_m
    rise_12 = 2.25 * 12.0 * in_to_m
    thick_12 = 13.5 * in_to_m
    rho_12 = 192.0 * lb_ft3_to_kg_m3
    ring_12 = arch.ArchRing.from_span_rise(span_12, rise_12, thick_12, rho_12, voussoirs=80)
    sec_12 = ring_12.section()
    prob_12 = Problem(sec_12, (sources.MU_COLD.value,) * len(sec_12.joints))
    v_total = -solve(prob_12, force_on(assemble(prob_12), sec_12, "support", 1)).value
    v_each = v_total / 2.0
    mid_12 = ring_12.radius + thick_12 / 2.0
    h_cold_12 = _closed_form_h(ring_12, mid_12, mid_12)
    h_max_12 = arch.thrust(ring_12, sources.MU_COLD.value, -1).value

    # 2. HarbisonWalker heated-thrust factor table (d = 1.608 in/ft, 60° arch)
    k23 = 32.0 * lb_ft3_to_kg_m3
    results = [
        compare(
            "HW 12 ft arch: W, lb/ft",
            hw_ref,
            ring_12.weight / lb_per_ft_to_n_per_m,
            3032.64,
            0.02,
        ),
        compare(
            "HW 12 ft arch: W/2 per support, lb/ft",
            hw_ref,
            v_each / lb_per_ft_to_n_per_m,
            1516.32,
            0.02,
        ),
        compare(
            "HW 12 ft arch: cold H, lb/ft",
            hw_ref,
            h_cold_12 / lb_per_ft_to_n_per_m,
            1940.89,
            0.03,
        ),
        compare(
            "HW 12 ft arch: hot H_max (vs 9 % cell), lb/ft",
            hw_ref,
            h_max_12 / lb_per_ft_to_n_per_m,
            3571.24,
            0.08,
        ),
    ]
    for ts_pct, hw_fac in ((4.0, 1.43), (7.0, 1.98), (10.0, 3.30)):
        span = 4.5 / (ts_pct / 100.0) * in_to_m
        rise = 1.608 * (span / (12.0 * in_to_m)) * in_to_m
        r_hw = arch.ArchRing.from_span_rise(span, rise, 4.5 * in_to_m, k23, voussoirs=80)
        mid = r_hw.radius + r_hw.thickness / 2.0
        h_cold = _closed_form_h(r_hw, mid, mid)
        h_hot = arch.thrust(r_hw, sources.MU_COLD.value, -1).value
        results.append(
            compare(
                f"HW d=1.608, T/S={ts_pct:g}%: H_hot/H_cold",
                hw_tbl,
                h_hot / h_cold,
                hw_fac,
                0.04,
            )
        )

    # 3. Pitelka studio arch (4.5 in on 36 in span, d = 2.302 in/ft, T/S = 12.5 %)
    pit_span = 36.0 * in_to_m
    pit_rise = 2.302 * 3.0 * in_to_m
    pit_ring = arch.ArchRing.from_span_rise(pit_span, pit_rise, 4.5 * in_to_m, k23, voussoirs=80)
    pit_mid = pit_ring.radius + pit_ring.thickness / 2.0
    pit_cold = _closed_form_h(pit_ring, pit_mid, pit_mid)
    pit_hot = arch.thrust(pit_ring, sources.MU_COLD.value, -1).value
    results.append(
        compare(
            "Pitelka 36 in (d=2.302, T/S=12.5%): H_hot/H_cold",
            "arch-thrust-theory.md §3 (derived)",
            pit_hot / pit_cold,
            2.44,
            0.02,
        )
    )

    # 4. Heyman / Couplet minimum thickness ratios (arch & dome)
    mu_cold = sources.MU_COLD.value
    mu_hot = sources.MU_HOT.value
    t_arch_cold = arch.least_thickness(1.0, math.pi / 2.0, 2000.0, mu_cold, voussoirs=160)
    t_dome_hoop = dome.least_thickness(1.0, math.pi / 2.0, 2000.0, mu_cold, True)
    t_dome_lune = dome.least_thickness(1.0, math.pi / 2.0, 2000.0, mu_cold, False)
    shell_10 = dome.DomeShell.hemisphere(1.0, 0.10, 2000.0)
    h_dome_ratio = dome.springing_thrust(shell_10, mu_cold) / shell_10.weight

    results.extend(
        [
            compare(
                "semicircle arch: t_min / R_c (μ=0.60)",
                heyman_arch_ref,
                t_arch_cold,
                0.1075,
                2e-4,
                absolute=True,
            ),
            compare(
                "hemisphere dome (hoop): t_min / R (μ=0.60)",
                heyman_dome_ref,
                t_dome_hoop,
                0.04284,
                2e-4,
                absolute=True,
            ),
            compare(
                "hemisphere dome (lunes): t_min / R (μ=0.60)",
                heyman_dome_ref,
                t_dome_lune,
                0.04284,
                2e-4,
                absolute=True,
            ),
            compare(
                "hemisphere dome (t/R=0.10): H_spring / W",
                "TNA / Lau 2006 (masonry-statics.md)",
                h_dome_ratio,
                0.198,
                0.03,
            ),
        ]
    )

    # 5. Oliveira et al. (2021) hot dry-joint sliding friction (μ = 0.50 at 300 °C)
    t_arch_hot = arch.least_thickness(1.0, math.pi / 2.0, 2000.0, mu_hot, voussoirs=40)
    t_dome_hot = dome.least_thickness(1.0, math.pi / 2.0, 2000.0, mu_hot, True)
    results.extend(
        [
            compare(
                "MU_COLD (20 °C, 30.9°)",
                oliveira_ref,
                mu_cold,
                math.tan(math.radians(30.9)),
                0.005,
                absolute=True,
            ),
            compare(
                "MU_HOT (300 °C, 26.5°)",
                oliveira_ref,
                mu_hot,
                math.tan(math.radians(26.5)),
                0.005,
                absolute=True,
            ),
            compare(
                "semicircle arch: t_min / R_c (μ=0.50 hot)",
                oliveira_ref,
                t_arch_hot,
                0.1075,
                2e-3,
                absolute=True,
            ),
            compare(
                "hemisphere dome: t_min / R (μ=0.50 hot)",
                oliveira_ref,
                t_dome_hot,
                0.04284,
                2e-3,
                absolute=True,
            ),
        ]
    )
    return (results,)


@app.cell
def _(markdown, mo, results):
    mo.md(markdown(results))
    return


if __name__ == "__main__":
    app.run()
