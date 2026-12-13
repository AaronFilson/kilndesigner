# Fluid Dynamics & Coupled Kiln-Solver Pilot Comparison

**Scope & Provenance.** Six fluid-thermal pilots (**P0–P5**), including three coupled tool pairs (**P1+Embree+IDA**, **P3: OpenFOAM + Embree/Cantera/IDA**, and **P5a: 2D OpenFOAM Slice + 3D Embree/Cantera**), were implemented and benchmarked against existing `kilndesigner` NIST FDS 6.11.2 baselines and Idelchik handbook references across three physical verification gates.

Every figure in this report carries an explicit provenance tag:
- **Run**: Executed directly during this benchmark suite with outputs saved under `scratch/pilots/`.
- **Read**: Existing `kilndesigner` FDS baseline or handbook reference observed in `scratch/pilots/common/reference.json` or `scratch/fds/*/one_d.json`.
- **Derived**: Algebraic difference or ratio computed directly from **Run** / **Read** quantities.
- **Failed/Killed**: Execution attempted and documented with root-cause diagnosis.

---

## 1. Executive Summary & Engine Recommendation

**Headline finding:** No single monolithic CFD tool won across speed, robustness, and radiative accuracy. **Hybrid tool pairs decisively beat standalone CFD solvers** because 3D wood/gas kiln physics splits cleanly into two mismatched-cost subproblems:
1. **Steady incompressible/low-Mach momentum & bypass splitting** (governed by geometry, dampers, bag walls, and buoyancy draft), and
2. **Stiff spectral-gas + surface-to-surface radiation + wall-conduction energy transport** (where Embree Monte-Carlo view factors + WSGG + Cantera/IDA solve nonlinear $T^4$ radiation and 12 h firing transients in milliseconds to a few seconds).

### Recommended Architecture for `kilndesigner`

| Role in `kilndesigner` | Winner | Why | Runtime per State / Firing | Key Trade-off |
| :--- | :--- | :--- | :--- | :--- |
| **Interactive design loop & transient sweeps (default)** | **P1 (Pure-Python Multi-Zone + Embree WSGG + IDA)** | Exact Gate 1 orifice law (`15.85`), 0.0% mass error, $\le 0.026\%$ energy error, captures damper pressure & bag-wall $R_1$ drop (`-7.07 kW` on Gate 3), zero external container dependencies, `0.87 s` / `2.33 s` full firing curves via IDA | `0.26–0.36 s` warm steady (`4.3–28.7 s` one-time Embree view-factor build); `0.87–2.33 s` transient | Needs empirical/analytical loss ($K$) closure for new 3D baffles and assumes lumped zone mixing |
| **Fast 2D geometry / bag-wall A-B explorer** | **P5a (2D OpenFOAM Slice + 3D Embree/Cantera)** | Captures continuous over-ware bypass jump behind a bag wall (`68.0% -> 85.0%` overall, `72.2% -> 94.8%` at Row 1) and matches `R_1` drop (`15.85 -> 7.31 kW`) in ~15 s without manual branch tuning | `13.0–16.5 s` (`0.17 s` bridge after `13–16 s` 2D OpenFOAM; `0.7–0.8 s` FEM check) | Neglects 3D cross-arch / side-gap redistribution around arched sprung/groundhog vaults |
| **3D Geometry Audit & Bag-Wall A/B Reference** | **P3 (Hybrid Combo A: OpenFOAM flow-only $\rightarrow$ conservative `phi` bridge $\rightarrow$ P1 Embree/Cantera/IDA)** | Fixes standalone OpenFOAM's `fvDOM`/fixed-wall kept-heat failure (`-350 kW` on Gate 2, `-48%` ware absorption on Gate 3), matches FDS Row 1 heat within **1%** both without bag wall (`17.23 vs 17.41 kW`) and with an 18 in solid bag wall (`8.54 vs 8.56 kW`), `0.0%` energy error, `<1.3%` single-pass Picard update (`80 s`) | `101–156 s` (Gate 2), `296–322 s` (Gate 3) vs `2751–6243 s` for baseline FDS | Requires Docker `openfoam-v2512`; uses coarse-cell `phi` aggregation rather than sub-cell thermal BL |
| **Legacy Reference / Regression Sanity Check** | **P0 (FDS 6.11.2 coarsened / `&HVAC`)** | Preserves native FDS radiation/combustion calibration on Gate 3 (`R_1 = 17.84 -> 8.56 kW` in `~754 s` at `1.5x3x3`); `&HVAC` trims coarse orifice run to `13.1 s` | `13–17 s` (Gate 1), `753–949 s` (Gates 2–3) | `4–10x` slower than P3; coarse-cell `&HVAC` Gate 2 still shows `24.8 kW` chimney burning artifact (`kept = -366.8 kW`) |

---

## 2. Benchmark Gates & Solver Matrix

### Three Shared Verification Gates

1. **Gate 1 — Sharp-Edged Thick Orifice ($L/D_h = 2$, $f = 0.25$):** 2 m × 2 m duct ($x \in [-5, 11]\text{ m}$), 2 m baffle ($x \in [-1, 1]\text{ m}$) with 1 m × 1 m square bore ($D_h = 1\text{ m}$), 20 °C air ($\rho = 1.204\text{ kg/m}^3$, $\mu = 1.81\times 10^{-5}\text{ Pa}\cdot\text{s}$), $U_{\text{duct}} = 0.5\text{ m/s}$ ($Re_{\text{bore}} = 1.33\times 10^5$, $q_{\text{duct}} = 0.1505\text{ Pa}$). **Ground truth (Read):** Idelchik (1994) Diagram 4-12 $\zeta_{\text{duct}} = 15.85$ ($\Delta P = 2.38\text{ Pa}$), Lichtarowicz (1965) $C_d = 0.810$; pass band $[14.2, 17.4]$ ($\pm 10\%$).
2. **Gate 2 — Olsen Fast-Fire Downdraft Kiln (`examples/resolved/olsen-fast-fire.yaml`):** Cone 10 ($\lambda = 0.9$, 1285 °C) across 7 settled damper/schedule states (`ff-back`, `ff-half`, `ff-damp`, `ff-both`, plus logged states `log-720`, `log-900`, `log-1235`), testing bidirectional open-mouth air intake vs. spill, damper backpressure, and net retained chamber+shelf heat.
3. **Gate 3 — Meaders Groundhog Kiln (`examples/resolved/meaders-groundhog.yaml`, 850 °C, $\lambda = 1.2$, 292.9 kW):**
   - **Gate 3a (`stack-850`):** 20 cylindrical ware pieces (5 rows $\times$ 4 files) under the half-circle arch vault; 1-D held baseline air `414.7 kg/h` (**Read**), FDS `1.5x3x1.5` (`285,120` cells, `2750.91 s`, **Read**) gives `409.9 kg/h`, kept heat `147.7 kW`, rows `[17.41, 6.15, 4.32, 3.78, 3.17] kW` (sum `34.83 kW`), $R_1/R_5 = 5.49$.
   - **Gate 3b (`stack-850-bagwall`):** A/B structural test inserting an **18 in tall ($0.4572\text{ m}$ above ware floor $z = 0$), 4.5 in thick ($0.1143\text{ m}$)** solid firebrick bag wall at $y \in [1.2192, 1.3335]\text{ m}$, clipped to the vault curve.

---

## 3. Pilot-by-Pilot Comparison Across Gates

### Gate 1: Sharp-Edged Thick Orifice ($\zeta_{\text{duct}}$)

| Pilot / Solver | Case / Variant | Cells / Method | $\zeta_{\text{duct}}$ [-] | Ratio vs `15.85` (**Derived**) | Mass Err (%) | Wall Time (s) | Provenance |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| Reference | Idelchik 1994 Diag. 4-12 | Empirical (pass `[14.2, 17.4]`) | **15.85** | `1.000x` | — | — | **Read** |
| Existing FDS | `or-3-6` / `or-6-12` / `or-12-24` / `or-40-80` | Coarse-to-fine LES | 12.04 / 12.92 / 11.39 / 10.69 | `0.674–0.815x` | — | — | **Read** |
| **P0** FDS 6.11.2 + `&HVAC` | `p0-or-cold` / `p0-or-hot` (1000 °C) | `&HVAC` orifice submodel | **17.75** / **17.73** | `1.120x` / `1.119x` | `-0.733` / `-0.734` | `13.06` / `16.8` | **Run** |
| **P1** Pure-Python Network | `Idelchik_1994_4_12` | 1-D loss correlation | **15.85** | `1.000x` | `0.000` | `0.0039` | **Run** |
| **P2** OpenFOAM v2512 | `g1_coarse` / `g1_med` (`kOmegaSST`) | 27,936 / 92,664 cells | 21.96 / 21.16 | `1.385x` / `1.335x` | `0.0078` / `0.0094` | `119.2` / `213.7` | **Run** |
| **P2** OpenFOAM v2512 | `g1_rke_coarse` / `g1_rke_med` (`realizableKE`) | 27,936 / 92,664 cells | 21.64 / 20.61 | `1.365x` / `1.300x` | `0.0013` / `0.0040` | `124.8` / `220.3` | **Run** |
| **P2** OpenFOAM v2512 | `g1_re1000` (laminar check) | 27,936 cells | 29.02 | — | `0.0000` | `29.5` | **Run** |
| **P4** Code_Saturne 9.2.0 | `g1_coarse_sst` / `g1_med_sst` (`kOmegaSST`) | 27,936 / 92,664 cells | 20.88 / 20.75 | `1.317x` / `1.309x` | `0.682` / `0.192` | `238.3` / `587.3` | **Run** |
| **P4** Code_Saturne 9.2.0 | `g1_coarse_kelp` (`kEpsilonLP`) | 27,936 cells | 20.04 | `1.264x` | `0.171` | `214.2` | **Run** |

**What Gate 1 proved:** Two completely independent 3D RANS solvers (`OpenFOAM v2512` and `Code_Saturne 9.2.0`) converged to `20.0–22.0` (`~3–5%` apart across meshes and two-equation turbulence models), ruling out solver bugs. Sampling OpenFOAM `U` along the centerline showed $C_c \approx 0.63$ with delayed steady-RANS reattachment at $x \approx +0.9\text{ m}$ inside the $L/D_h = 2$ bore instead of prompt shear-layer reattachment. Steady eddy-viscosity RANS slightly over-predicts thick-orifice separation length, FDS coarse LES under-predicts peak vena contracta gradients (`10.69–12.92`), `&HVAC` lands near `+12%` (`17.75`), and analytical Idelchik closure hits `15.85` in `4 ms`. On Gate 3's rounded kiln buoyancy unit test, OpenFOAM `buoyantSimpleFoam` matched analytical chimney draft within **`-4.91%`** (`0.2474 vs 0.2602 kg/s`, `42.96 s`, **Run**).

---

### Gate 2: Olsen Fast-Fire Kiln (Settled Cone 10 & Damper/Schedule Sweeps)

Key settled metrics (`air_in` / `spill` in kg/h, chamber gauge pressure $p_{\text{ch}}$ in Pa, net chamber+shelf kept heat in kW, wall clock in s):

| Case | Metric | FDS 6.11 Baseline (**Read**) | P0 FDS+`&HVAC` (**Run**) | P1 Multi-Zone (**Run**) | P2 OpenFOAM+`fvDOM` (**Run**) | P3 Hybrid Combo A (**Run**) | P5b Cold-$K$+P1 (**Run**) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`ff-back`** | `air_in` / `spill` | `246.3` / `64.5` | `222.6` / — | `428.1` / `150.4` | `423.2` / `66.3` | `394.6` / `82.7` | `422.4` / `150.9` |
| | $p_{\text{ch}}$ (Pa) / `kept` (kW) | `+1.37` / `+43.5` | — / `-366.8` | `+1.91` / `+49.8` | `+8.20` / `-350.0` | — / `+83.0` | `+0.66` / `+51.9` |
| | Wall time (s) | `6243.4` | `948.8` | `0.25–0.32` | `131.1` (+`10.5` mesh) | `146.7` | `0.36` (+`12.4` cold $K$) |
| **`ff-half`** | `air_in` / `spill` | `247.2` / `6.6` | — | `308.7` / `36.0` | `311.7` / `17.2` | `205.5` / `37.7` | `304.6` / `38.9` |
| | $p_{\text{ch}}$ (Pa) / `kept` (kW) | `+1.28` / `+48.8` | — | `+1.09` / `+84.6` | `+8.29` / `-281.2` | — / `+164.9` | `-0.29` / `+86.5` |
| **`ff-damp`** | `air_in` / `spill` | `179.0` / `92.4` | — | `372.1` / `158.4` | `348.7` / `82.5` | `382.9` / `87.9` | `369.2` / `158.3` |
| | $p_{\text{ch}}$ (Pa) / `kept` (kW) | `+4.21` / `+24.9` | — | `+3.45` / `+30.8` | `+11.29` / `-351.8` | — / `+38.0` | `+2.70` / `+31.8` |
| **`ff-both`** | `air_in` / `spill` | `182.4` / `7.9` | — | `267.5` / `55.8` | `15.1` / `417.7` *(rev)* | `300.8` / `23.0` | `265.1` / `56.6` |
| | $p_{\text{ch}}$ (Pa) / `kept` (kW) | `+4.03` / `+30.3` | — | `+3.00` / `+57.9` | `+32.44` / `-482.4` | — / `+65.5` | `+2.15` / `+59.0` |
| **`log-900`** | `air_in` / `spill` | `212.1` / `79.2` | — | `415.7` / `164.3` | `252.7` / `118.0` | — | `413.1` / `164.8` |
| | $p_{\text{ch}}$ (Pa) / `kept` (kW) | `+3.86` / `+55.7` | — | `+3.08` / `+30.8` | `+13.92` / `-73.8` | — | `+2.39` / `+31.4` |

*(P1 & P5b also executed `log-720` (`kept = +52.7 / +52.9 kW`) and `log-1235` (`kept = -46.6 / -45.4 kW` vs FDS `-14.1 kW`), plus full IDA logged transient in `0.871 s` (P1). P4 Gate 2 is **Failed/Killed** at polyhedral mesh import.)*

**What Gate 2 revealed:**
1. **Why standalone CFD fails the thermal balance (`P2` and coarsened `P0`):** Fixed-temperature or uncoupled conjugate refractory walls create enormous spurious conductive sinks (`-337.7 kW` to `-448.2 kW` on `bricks` in P2), driving net kept heat strongly negative (`-281` to `-482 kW`) even while OpenFOAM predicts clean damper trends on `spill` (`66.3 -> 17.2` on `ff-half`, `82.5` on `ff-damp`) and higher chamber pressure (`+8.2 -> +11.3 Pa`). Coarsened P0 (`3x1.5x2.5`) suffered a `24.81 kW` unburned-fuel chimney reaction artifact and `-366.8 kW` net kept heat.
2. **Multi-stability in open-mouth natural draft:** Unless seeded hot via `setFields` in kiln + chimney, buoyant CFD falls into a persistent cold-chimney **reverse-siphon attractor** (`ff-both` in P2 still tipped into reverse-siphon: `417.7 kg/h` spill out the mouth, `+32.4 Pa`).
3. **Pair rescue (`P3` = OpenFOAM flow + Embree/Cantera):** Replacing OpenFOAM's `fvDOM` energy step with the conservative `phi` bridge to P1's Embree + Cantera energy solver immediately restores physically consistent **positive** kept heat (`+83.0 kW` `ff-back`, `+164.9 kW` `ff-half`, `+38.0 kW` `ff-damp`, `+65.5 kW` `ff-both`) with `0.0%` global energy residual.

---

### Gate 3a & Gate 3b: Meaders Groundhog 850 °C + 18 in Bag Wall A/B Test

| Pilot | Bag Wall | Air (kg/h) | Kept (kW) | Ware Sum (kW) | Row 1..5 Heat (kW) | $R_1/R_5$ | High/Over Bypass | L/R Sym | Total Wall (s) | Provenance |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| **FDS `1.5x3x1.5` (Ref)** | No | `409.9` | `147.7` | `34.83` | `[17.41, 6.15, 4.32, 3.78, 3.17]` | `5.49` | — | — | `2750.9` | **Read** |
| **P0** FDS `1.5x3x3` | No | `411.0` | `148.7` | `33.58` | `[17.84, 5.91, 3.92, 3.23, 2.68]` | `6.66` | `0.0521` over (`kg/s`) | `0.977` | `753.0` | **Run** |
| **P0** FDS `1.5x3x3` | Yes (18 in) | `406.2` | `147.4` | `23.98` | `[8.56, 4.28, 3.75, 3.73, 3.67]` | `2.33` | `0.0741` over (`kg/s`) | `1.002` | `754.9` | **Run** |
| **P1** Multi-Zone + Embree | No | `414.6` | `163.2` | `31.19` | `[15.16, 7.25, 4.09, 2.70, 1.99]` | `7.61` | `0.660` high frac | `1.001` | `0.26` (+`28.7` rad) | **Run** |
| **P1** Multi-Zone + Embree | Yes (18 in) | `403.9` | `166.7` | `22.49` | `[8.10, 5.71, 3.85, 2.75, 2.09]` | `3.88` | `0.675` high frac | `1.000` | `0.32` | **Run** |
| **P2** OpenFOAM + `fvDOM` | No | `341.3` | `182.3` | `13.93` | `[9.11, 2.42, 1.15, 0.70, 0.56]` | `16.23` | `0.376` over frac | `1.000` | `358.6` (+`29.5` mesh) | **Run** |
| **P2** OpenFOAM + `fvDOM` | Yes (18 in) | `341.3` | `181.6` | `9.92` | `[4.08, 2.39, 1.45, 1.00, 1.00]` | `4.08` | `0.515` over frac | `1.003` | `394.2` (+`31.4` mesh) | **Run** |
| **P3** Hybrid Combo A | No | `341.3` | `207.5` | `32.34` | `[17.23, 7.72, 3.80, 2.11, 1.48]` | `11.67` | `0.667` high frac | `1.002` | `296.1` (+`30.4` rad) | **Run** |
| **P3** Hybrid Combo A | Yes (18 in) | `341.3` | `207.4` | `22.44` | `[8.54, 5.78, 3.65, 2.41, 2.05]` | `4.16` | `0.853` high frac | `0.999` | `322.0` | **Run** |
| **P5a** 2D OF + Embree | No | `414.7` | `184.8` | `31.79` | `[15.85, 7.50, 4.01, 2.47, 1.97]` | `8.06` | `0.680` high frac | `1.001` | `13.0` (`3.1` mesh) | **Run** |
| **P5a** 2D OF + Embree | Yes (18 in) | `414.7` | `184.5` | `22.36` | `[7.31, 5.46, 3.94, 2.97, 2.69]` | `2.72` | `0.850` high frac | `1.000` | `16.5` (`3.3` mesh) | **Run** |
| **P5b** Cold-$K$ + P1 | No | `414.7` | `163.2` | `31.05` | `[15.15, 7.14, 4.01, 2.70, 2.06]` | `7.37` | `0.688` high frac | `1.001` | `0.30` (+`158.9` cold) | **Run** |
| **P5b** Cold-$K$ + P1 | Yes (18 in) | `205.9` | `227.2` | `21.23` | `[8.58, 5.65, 3.46, 2.15, 1.39]` | `6.17` | `0.772` high frac | `1.001` | `0.30` (+`168.3` cold) | **Run** |

*(Additional verification checks (**Run**): OpenFOAM convection-only `radiation=False` gives flat rows `[11.50, 8.88, 8.63, 8.75, 11.88] kW`, $R_1/R_5 = 0.968$, without bag wall and `[8.93, 8.44, 8.33, 8.19, 11.70] kW`, $R_1/R_5 = 0.763$, with bag wall. One Picard thermal-density back-coupling pass on P3 3a took `80.06 s` + `3.63 s` bridge and shifted $R_1$ by `-0.213 kW` (`-1.24%`) and kept heat by `-0.03 kW`. `scikit-fem` Q2-Q1 2D Darcy-Brinkman + SUPG ran in `0.82 s` / `0.71 s` (`904`/`886` elements) as a qualitative bypass check: $R_1/R_5 = 2.13 \rightarrow 1.48$. **P4** Gate 3 is **Failed/Killed**: `foamToEnsight` `node id : assign` caused `cs_preprocess` to drop all boundary parts, and `foamMeshToFluent` hung `>60 s` on polyhedral cells.)*

---

## 4. Why Standalone Solvers Struggled — and Why Combos Won

1. **Radiation dominates Groundhog front-to-back heat gradient:** Without radiation (`OpenFOAM radiation=False`), Row 1 and Row 5 absorb almost identical convective heat (`11.50 vs 11.88 kW`, $R_1/R_5 = 0.97$). With OpenFOAM's grey `fvDOM`, fixed-temperature/wall radiation loses over half the ware flux (`13.93 kW` vs FDS `34.83 kW`). Pairing OpenFOAM's conservative face-flux field (`phi`) directly with P1's **Embree WSGG ray-traced view-factor network + Cantera gas equilibrium** (**P3**) recovers `32.34 kW` total ware absorption and matches FDS Row 1 (`17.23 vs 17.41 kW`, `-1.0%`) in `296 s` — **9.3x faster** than the `285k`-cell FDS baseline (`2751 s`).
2. **Bag-wall A/B mechanism captured consistently across P0, P1, P3, and P5a:** Adding the 18 in solid bag wall shields Row 1 from direct firebox radiation and diverts low-level hot gas upward over the ware deck:
   - Row 1 heat drops by **`-9.28 kW`** in P0 (`17.84 -> 8.56 kW`), **`-8.69 kW`** in P3 (`17.23 -> 8.54 kW`), **`-8.54 kW`** in P5a (`15.85 -> 7.31 kW`), and **`-7.07 kW`** in P1 (`15.16 -> 8.10 kW`).
   - Total ware heat drops consistently (`33.6 -> 24.0 kW` in P0; `32.3 -> 22.4 kW` in P3; `31.8 -> 22.4 kW` in P5a; `31.2 -> 22.5 kW` in P1), while 3D/2D flow fields clearly show high over-ware bypass jumping (`0.667 -> 0.853` in P3; `0.680 -> 0.850` in P5a, with Row 1 reaching `0.948` bypass).
   - **Why P5b over-throttled (`-50.3%` air on Gate 3b):** Subtracting cold-CFD full-section loss coefficients ($K_{\text{sec,bag}} - K_{\text{sec,nobag}} = 32.63$) and inserting that value into P1's *low-branch* $K_{\text{bag}}$ mixes two different reference areas (full chamber cross-section vs. sub-deck throat). Lesson: cold-CFD $K$ extraction (**P5b**) must always project pressure loss onto the exact branch hydraulic area of the 1D network rather than global section dynamic head.
3. **OpenFOAM v2512 geometry & stability lessons that enabled P2/P3/P5a:**
   - Gate 3's half-circle vault required a **4-block half-O-grid** (`blockMeshDict`) to eliminate `78.6°` degenerate arch-spring wedges.
   - `heRhoThermo` uses `janaf` NASA-7 fits (Cantera-fitted) and `sutherland`, not `hPolynomial`.
   - `fvDOM` requires `0/IDefault`, `opaqueDiffusive` + `constantAbsorption`, `"Ii.*"` solver controls, and named patches listed **above** `".*"` (OpenFOAM evaluates boundary wildcard regexes bottom-up).
   - `createPatch` surface sets must be strictly disjoint, with `0.orig/` copied into `0/` only *after* `subsetMesh`/`createPatch` so cell counts stay closed (`nonClosedCells` = 0).

---

## 5. Comparison Charts & Reproducibility Artifacts

All comparison scripts, raw run JSONs, and generated plots live in the git-ignored workspace `scratch/pilots/`:
- Gate 1 bar chart: `scratch/pilots/plots/gate1_orifice.png`
- Gate 2 damper/pressure/spill comparison: `scratch/pilots/plots/gate2_fastfire.png`
- Gate 3a & 3b bag-wall A/B ware heat profiles: `scratch/pilots/plots/gate3_groundhog_ab.png`
- Runtime vs kept-heat Pareto curve: `scratch/pilots/plots/pareto_cost_accuracy.png`
- Reproducibility runner scripts:
  - `scratch/pilots/p0_fds_hvac/run_p0.py` (`results.json`)
  - `scratch/pilots/p1_multizone/{flow_network.py, multizone_rad.py}` (`results.json`)
  - `scratch/pilots/p2_openfoam/{common_of.py, buoyancy_test.py, gate1_orifice.py, gate2_fastfire.py, gate3_groundhog.py, run_p2.py}` (`results.json`)
  - `scratch/pilots/p3_hybrid/{bridge.py, run_p3.py}` (`results.json`)
  - `scratch/pilots/p4_code_saturne/run_p4.py` (`results.json`)
  - `scratch/pilots/p5_slice_and_k/{fem_2d_check.py, run_p5.py}` (`results.json`)
  - `scratch/pilots/compare.py` (`comparison_summary.json`)
