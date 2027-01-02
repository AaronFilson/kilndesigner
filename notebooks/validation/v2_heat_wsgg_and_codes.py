"""Validation: v2 Bordbar 2014 WSGG gas radiation and shared engineering codes (ADR 0009)."""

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
    # v2 gas radiation and codes (`kilndesigner.v2.heat.gasrad`, `v2.codes`)

    Validates two pure-Python v2 modules against published benchmarks and standards:

    - **Bordbar 2014 WSGG gas radiation** (`docs/research/thermal-software.md` §6.1–§6.2):
      against **Lienhard & Lienhard Example 10.11** (CO₂ 0.2 atm in N₂, `L₀ = 0.40 m`, 1200 °C,
      Alberti chart `ε_g = 0.085`; Bordbar gives `0.0816`, −4.0 %, within ±10 %), and cross-checked
      against **Dorigon 2013** (independent HITEMP-2010 LBL fit, `MR = 1` and `2`, 1000–1600 K,
      `L = 0.5 m`).
    - **EN 1993-1-2:2005 Table 3.1** (`docs/research/bands-and-bottle-kilns.md` §1): structural
      carbon-steel effective yield reduction factor `k_y,θ` at 400–1000 °C (plus linear
      interpolation at 550 °C).
    - **Sharp-edged orifice SCFH flow** (`docs/research/forced-air-burners.md` §1.2): NFPA 54 /
      Olsen spud orifice equation `Q = 1658.5 · K · A · sqrt(ΔP / SG)`.
    - **Dayton `1TDT8` OEM blower P–Q curve** (`docs/research/forced-air-burners.md` §4.1):
      published high/low CFM points and interpolated `0.25 in wc` OEM rating (`728 CFM`).
    - **NFPA 54 Schedule 40 length scaling** (`docs/research/forced-air-burners.md` §3.2):
      natural gas capacities at `11 in wc` for `1/2 in` and `3/4 in` steel pipe (`10–50 ft`).
    - **NEC 210.20(A) / 240.6(A) / Table 310.16** (`docs/research/electrical-supply.md` §2.1–§2.2):
      single-phase `11.52 kW @ 240 V` and three-phase `24 kW @ 208 V` branch-circuit sizing.
    - **BS EN 1992-1-2:2004 §3.3.2 concrete slab spalling**: specific-heat moisture evaporation
      peak at `3 %` moisture (`c_p = 900` ≤ 100 °C, `2020` at 115 °C, `1000` at 200 °C, `1100`
      at 400 °C) and risk classification transitions.
    """)
    return


@app.cell
def _(compare):
    import math

    from kilndesigner.v2 import codes
    from kilndesigner.v2.heat import gasrad

    # 1. Bordbar 2014 WSGG vs Alberti benchmark (Lienhard Ex. 10.11) and Dorigon 2013
    b_co2 = gasrad.bordbar2014(0.01)
    eps_co2 = b_co2.emissivity(1473.15, 0.2 * 1.01 * 0.40)
    results = [
        compare(
            "WSGG CO₂ 0.2 atm, 0.4 m, 1200 °C (Bordbar vs Alberti)",
            "Lienhard Ex. 10.11 / Alberti chart",
            eps_co2,
            0.085,
            0.10,
        ),
    ]
    for mr in (1.0, 2.0):
        b_set, d_set = gasrad.bordbar2014(mr), gasrad.dorigon2013(mr)
        for temp_k in (1000.0, 1300.0, 1600.0):
            pl = 0.28 * 0.5
            results.append(
                compare(
                    f"WSGG MR={mr:g}, {temp_k:.0f} K, L=0.5 m (Bordbar vs Dorigon)",
                    "HITEMP-2010 LBL cross-check (§6.2)",
                    b_set.emissivity(temp_k, pl),
                    d_set.emissivity(temp_k, pl),
                    0.10,
                )
            )

    # 2. EN 1993-1-2:2005 Table 3.1 steel effective yield reduction factor k_y,theta
    en1993_ref = "BS EN 1993-1-2:2005 Table 3.1"
    for temp_c, expected_ky in (
        (400.0, 1.000),
        (500.0, 0.780),
        (550.0, 0.625),
        (600.0, 0.470),
        (700.0, 0.230),
        (800.0, 0.110),
        (900.0, 0.060),
        (1000.0, 0.040),
    ):
        results.append(
            compare(
                f"steel k_y at {temp_c:.0f} °C",
                en1993_ref,
                codes.steel_yield_factor(temp_c),
                expected_ky,
                1e-6,
                absolute=True,
            )
        )

    # 3. Sharp-edged orifice SCFH flow (NFPA 54 / Olsen)
    d_30 = 0.1285
    area_30 = math.pi * (d_30 / 2.0) ** 2
    expected_cfh = 1658.5 * 0.80 * area_30 * math.sqrt(11.0 / 1.53)
    results.append(
        compare(
            "orifice #30 propane @ 11 in wc, SCFH",
            "NFPA 54 / Olsen (forced-air-burners.md §1.2)",
            codes.orifice_flow_cfh(area_30, 11.0, sg=1.53, k=0.80),
            expected_cfh,
            1e-6,
        )
    )
    sized = codes.size_orifice_drill(expected_cfh * 2500.0, 11.0, fuel="propane")
    results.append(
        compare(
            "sized orifice #30 rating, BTU/hr",
            "NFPA 54 / Olsen spud sizing",
            sized.actual_btu_hr,
            expected_cfh * 2500.0,
            1e-6,
        )
    )

    # 4. Dayton 1TDT8 OEM blower P-Q curve
    dayton_ref = "Dayton 1TDT8 OEM datasheet (§4.1)"
    for sp, high_cfm, low_cfm in (
        (0.000, 797.0, 549.0),
        (0.100, 780.0, 546.0),
        (0.500, 640.0, 504.0),
        (0.800, 500.0, 392.0),
    ):
        results.append(
            compare(
                f"1TDT8 High @ {sp:.2f} in wc, CFM",
                dayton_ref,
                codes.dayton_1tdt8_cfm(sp, "high"),
                high_cfm,
                1e-6,
                absolute=True,
            )
        )
        results.append(
            compare(
                f"1TDT8 Low @ {sp:.2f} in wc, CFM",
                dayton_ref,
                codes.dayton_1tdt8_cfm(sp, "low"),
                low_cfm,
                1e-6,
                absolute=True,
            )
        )
    results.append(
        compare(
            "1TDT8 High @ 0.25 in wc (interp), CFM",
            dayton_ref,
            codes.dayton_1tdt8_cfm(0.25, "high"),
            728.0,
            0.01,
        )
    )
    results.append(
        compare(
            "1TDT8 shutoff @ 1.375 in wc, CFM",
            dayton_ref,
            codes.dayton_1tdt8_cfm(1.375, "high"),
            0.0,
            1e-6,
            absolute=True,
        )
    )

    # 5. NFPA 54 Schedule 40 length scaling (11 in wc, natural gas, 0.5 in wc drop)
    nfpa_ref = "NFPA 54 Sch 40 table (§3.2)"
    for nom, length_ft, expected_btu in (
        ("1/2", 10.0, 291_000.0),
        ("1/2", 20.0, 200_000.0),
        ("1/2", 30.0, 160_000.0),
        ("1/2", 50.0, 122_000.0),
        ("3/4", 10.0, 608_000.0),
        ("3/4", 50.0, 255_000.0),
    ):
        results.append(
            compare(
                f"NFPA 54 {nom} in × {length_ft:.0f} ft NG, BTU/hr",
                nfpa_ref,
                codes.nfpa54_pipe_capacity_btu_hr(nom, length_ft, fuel="natural-gas"),
                expected_btu,
                0.08,
            )
        )

    # 6. NEC 210.20(A) / 240.6(A) / Table 310.16 breaker sizing
    nec_ref = "NEC 210.20(A) / 240.6(A) / Table 310.16"
    c1 = codes.size_nec_branch_circuit(11_520.0, 240.0, phase=1)
    c3 = codes.size_nec_branch_circuit(24_000.0, 208.0, phase=3)
    results.extend(
        [
            compare(
                "NEC 1Φ 11.52 kW @ 240 V: continuous A",
                nec_ref,
                c1.continuous_current_a,
                60.0,
                1e-6,
                absolute=True,
            ),
            compare(
                "NEC 1Φ 11.52 kW @ 240 V: breaker A",
                nec_ref,
                float(c1.breaker_amps),
                60.0,
                1e-6,
                absolute=True,
            ),
            compare(
                "NEC 1Φ 11.52 kW @ 240 V: 4 AWG Cu A",
                nec_ref,
                c1.conductor_ampacity_a or 0.0,
                70.0,
                1e-6,
                absolute=True,
            ),
            compare(
                "NEC 3Φ 24 kW @ 208 V: breaker A",
                nec_ref,
                float(c3.breaker_amps),
                90.0,
                1e-6,
                absolute=True,
            ),
            compare(
                "NEC 3Φ 24 kW @ 208 V: 2 AWG Cu A",
                nec_ref,
                c3.conductor_ampacity_a or 0.0,
                95.0,
                1e-6,
                absolute=True,
            ),
        ]
    )

    # 7. EN 1992-1-2:2004 §3.3.2 concrete slab spalling & moisture peak
    en1992_ref = "BS EN 1992-1-2:2004 §3.3.2"
    for temp_c, moisture_pct, expected_cp in (
        (20.0, 3.0, 900.0),
        (100.0, 3.0, 900.0),
        (115.0, 1.5, 1470.0),
        (115.0, 3.0, 2020.0),
        (200.0, 3.0, 1000.0),
        (400.0, 3.0, 1100.0),
    ):
        chk = codes.evaluate_slab_spalling(temp_c, moisture_pct=moisture_pct)
        results.append(
            compare(
                f"concrete c_p at {temp_c:.0f} °C ({moisture_pct:g}% w), J/(kg·K)",
                en1992_ref,
                chk.concrete_cp_j_kg_k or 0.0,
                expected_cp,
                1e-6,
                absolute=True,
            )
        )
    return (results,)


@app.cell
def _(markdown, mo, results):
    mo.md(markdown(results))
    return


if __name__ == "__main__":
    app.run()
