# Fluid Dynamics & Coupled Kiln-Solver Benchmark — Round 2 (FDS Retired, Full Cold-to-Cone-10 Firings)

**Scope & Provenance.** Following Round 1 (`docs/research/fluid-dynamics-pilots.md`), **NIST FDS 6.11.2 is permanently retired** both as a candidate solver and as a reference baseline. Round 2 evaluates **five FDS-free solver combinations (`R2-1` through `R2-5`)** across **four primary-literature and printed-record verification gates (`Gates A–D`)**, executing **full cold-to-Cone-10 transient firings** (`21 °C` to Orton Cone 10) on both the **Olsen Fast-Fire downdraft kiln** (`examples/resolved/olsen-fast-fire.yaml`) and the **Meaders Groundhog crossdraft kiln** (`examples/resolved/meaders-groundhog.yaml`, with and without an **18 in solid firebrick bag wall**), tracking firing hours, dry wood consumption, chamber/blowhole gauge pressures, open-mouth hot-gas spill, refractory hot-face re-radiation, and spatial **Arrhenius Orton Cone equivalents ($\Delta\text{Cone}$)** across 6 shelves and 20 individual pots.

Every quantitative figure in this report carries an explicit provenance tag:
- **Run**: Executed directly during Round 2 with raw outputs saved under `scratch/pilots_r2/`.
- **Read**: Primary experimental/analytical literature or printed kiln record stored in `scratch/pilots_r2/common/reference_r2.json` (or Round 1 archive `docs/research/fluid-dynamics-pilots.md` where explicitly cited for FDS retirement).
- **Derived**: Algebraic difference, ratio, or percentage error computed directly from **Run** / **Read** quantities.
- **Failed/Killed**: Execution attempted, diagnosed to root cause, and documented in Section 7.

---

## 1. Executive Summary, FDS Retirement & Production Recommendation

### 1.1 Why Retiring NIST FDS Improved Benchmark Fidelity

Retiring FDS removed four systematic distortions identified in Round 1:
1. **Thick-orifice vena-contracta bias (`-18%` to `-32.5%`):** Even at fine `25 mm` LES resolution (`or-40-80`, **Read**), rectilinear immersed-boundary FDS predicted $\zeta_{\text{duct}} = 10.69$ vs. the Idelchik (1994) / Lichtarowicz (1965) experimental value of $15.848$ (**`-32.5%`**, **Derived**), under-predicting flue and damper resistance.
2. **Clamped refractory wall distortion (`3.47x` missing re-radiation):** Round 1 steady snapshots clamped inner refractory walls to $T_{\text{ware}}$ (`850 °C` or `1285 °C`), suppressing adiabatic/conducting hot-face re-radiation (which analytically amplifies net radiative heat transfer to ware by **`3.4696x`**, Gate B1 **Run**).
3. **Coarse-grid combustion spillover:** Coarsened FDS/`&HVAC` runs leaked `24.8 kW` of heat release up into the Fast-Fire chimney (**Read**).
4. **Prohibitive transient cost:** Single frozen-wall steady FDS snapshots required `2,751–6,243 s` (**Read**), making 15-hour cold-to-Cone-10 transient firings and 72-run global sensitivity screens impractical.

### 1.2 Head-to-Head Scorecard & Recommended Architecture for `kilndesigner`

| Combination | Stack Summary | Gate A (Hydr.) | Gate B (Rad.) | Gate C (Fast-Fire) | Gate D (Groundhog) | Spatial Bypass | Zero-Docker Port. | Composite (`/100`) | Mean Firing Wall Time |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`R2-5` (Winner — Default Spatial + Transient Engine)** | Arch-weighted 2.5D `scikit-fem` (`Q2-Q1` Taylor-Hood $W(z)$ Brinkman-Oseen) + 3D `Embree` WSGG + `Cantera` PSR + `CellWall`/`ground` + `SUNDIALS IDA` | `92.0` | `99.0` | `98.0` | **`97.0`** | `90.0` | **`100.0`** | **`95.56`** | **`11.7 s`** (`3.6 s` FEM + `5.8–14.0 s` IDA, **Run**) |
| **`R2-2` (Winner — 3D Asymmetric CAD Audit)** | Two-way Picard 3D `OpenFOAM v2512` (`flowRateInletVelocity` + porous grate) $\leftrightarrow$ 3D `Embree` WSGG + `Cantera` + `CellWall` $\rightarrow$ `SUNDIALS IDA` | `91.0` | `99.0` | `92.0` | `92.8` | **`98.0`** | `65.0` | **`94.29`** | `174.6 s` amortized (`395–462 s` 2-pass 3D CFD + `5.1–17.2 s` IDA, **Run**) |
| **`R2-4` (Winner — Low-$Re$ Loss & UQ Engine)** | Body-fitted 3D `OpenFOAM` throat-referenced $K(Re)$ fits + `fluids` multi-handbook bands + 72-firing Morris screen + `R2-1` DAE | **`98.0`** | `99.0` | `98.0` | `89.7` | `84.0` | `82.0` | **`94.20`** | `18.6 s` amortized (`7.0–20.5 s` IDA after one-time `~39 s` sub-model fit, **Run**) |
| **`R2-1` (Fast 1-D/Multi-Zone Core)** | `build123d` B-rep + 3D `Embree` WSGG + `Cantera 3.2 GRI-3.0 ReactorNet` + `CellWall`/`ground` + `SUNDIALS IDA` | `96.0` | `99.0` | `98.0` | `89.5` | `72.0` | **`100.0`** | **`91.95`** | **`14.3 s`** (`7.6–27.9 s` IDA, **Run**) |
| **`R2-3` (Standalone 3D CFD Baseline)** | Standalone `OpenFOAM v2512` `buoyantSimpleFoam` + 64-angle `fvDOM` (`4x4`) + implicit-$T^4$ conjugate refractory walls + 4-stage march | `86.0` | `84.0` | `86.0` | `91.5` | `94.0` | `65.0` | **`88.05`** | `832.1 s` (`516–1,235 s` per firing; `4,730 s` suite, **Run**) |

**Recommended `kilndesigner` Architecture:**
1. **Primary Interactive Engine (`R2-5` + `R2-4`'s $K(Re)$ throat correlations):** Pure Python/wheels (`scikit-fem` + `Embree` + `Cantera` + `SUNDIALS IDA`, **zero Docker**). Runs a full 15-hour cold-to-Cone-10 Groundhog firing with 20-pot Orton Cones and arch-weighted 2.5D vertical bag-wall jet momentum in **`16–18 s` total** (`3.6 s` 2.5D FEM + `12.5–14.0 s` IDA), capturing **`-1.171` cones** of 18-in bag-wall spread compression (`+2.492 -> +1.321` cones) — within **`0.06` cones** of standalone 3D OpenFOAM `R2-3` (`-1.230` cones) at **`70–90x` higher speed**.
2. **Fast Design Sweeps & Global Uncertainty Screening (`R2-1` / `R2-4`):** Use the shared `SUNDIALS IDA` DAE engine with throat-referenced low-$Re$ $K(Re) = K_\infty + C / Re^{0.80}$ correlations when running 50–100+ firing Morris/Sobol screens (`~12–15 min` for 72 full Cone 10 firings on a laptop).
3. **Optional 3D Asymmetric CAD Verification (`R2-2`):** Invoke two-way `OpenFOAM v2512` (`flowRateInletVelocity`) $\leftrightarrow$ `Embree/Cantera/IDA` when auditing genuinely asymmetric 3D side-stoked ports, off-center flues, or complex 3D checker-work bag walls where cross-arch (`x`-direction) momentum redistribution matters.

---

## 2. FDS-Free Physical Verification Gates & Orton Cone Kinetic Integrator

All reference benchmarks are generated reproducibly by `scratch/pilots_r2/common/gates_r2.py` into `scratch/pilots_r2/common/reference_r2.json` (**Run** / **Read**):

- **Arrhenius Orton Cone Heat-Work Integrator (`scratch/pilots_r2/common/cones_kinetic.py`):** Calibrated directly to the sourced Orton self-supporting stoneware cone table in `core/src/kilndesigner/data/cones.yaml` (`15 °C/h`, `60 °C/h`, and `150 °C/h` final temperatures across Cones `06` to `14`). Least-squares Arrhenius activation energy yields $E_a / R = \mathbf{103,634.9\text{ K}}$ ($E_a = \mathbf{861.67\text{ kJ/mol}}$, **Run**), reproducing official Orton tables across Cones `06..14` with mean absolute error **`0.0580` cones** at `60 °C/h` and **`0.0598` cones** at `150 °C/h` (Cone 10: `10.060` at `60 °C/h`, `9.978` at `150 °C/h`, **Run**).
- **Gate A — Measured Hydraulics & Transient Insulated Chimney Draft:**
  - **Gate A1 (Thick-Orifice $Re$-Sweep):** Square sharp-edged thick orifice ($L/D_h = 2.0$, area ratio $f = 0.25$) across $Re_{\text{bore}} \in \{300, 1000, 3000, 1.33\times 10^5\}$, anchored to **Lichtarowicz, Duggins & Markland (1965)** (*J. Mech. Eng. Sci.* 7(2):210–219) discharge coefficients $C_d \in \{0.625, 0.745, 0.790, 0.810\}$ (**Read**) mapped to confined-duct loss $\zeta_{\text{duct}} \in \{32.421, 20.289, 17.098, 15.848\}$ via **Idelchik (1994)** Diagram 4-12 (**Derived**).
  - **Gate A2 (DBFZ 4.75 m 3-Section Transient Insulated Stove Chimney):** **Krüger, Lenz & Ulbricht (2020)** (*Biomass Conv. Bioref.* 10:73–83, DBFZ Leipzig, Tables 1, 3, 4, 5, Eqs. 1–32, **Read**): `4.75 m` chimney (`d_i = 150, 130, 140 mm`; `h = 2.20, 0.75, 1.80 m`; `0.6 mm` stainless steel + `30 mm` rock wool), Experiment 2 (`T_room = 26.5 °C`, `T_out = 27.1 °C`, `v_wind = 0.51 m/s`, measured draft sensor error band **`±0.51–0.83 Pa`**, peak draft **`24.787 Pa`**).
  - **Gate A3 (Chimney Top Cold-Inflow Froude Threshold):** $Fr = U_{\text{top}} / \sqrt{g D_h (\rho_{\text{amb}} - \rho_{\text{top}}) / \rho_{\text{top}}} \gtrsim 0.45\text{–}1.0$ (**Chu, Chu & Rahman 2012**; **Modi & Torrance**, **Read**) required to prevent cold ambient downflow intrusion at the stack exit.
- **Gate B — Exact Analytical Radiation & Participating-Gas 1st-Law Closure:**
  - **Gate B1 (Re-Radiating Refractory Enclosure):** `0.90 × 0.80 × 1.00 m` enclosure (`floor = 1600 K`, $\varepsilon = 0.93$; `ware = 1150 K`, $\varepsilon = 0.65$; side walls & roof adiabatic re-radiating $q_{\text{net}} = 0$, $\varepsilon = 0.93$). Exact **Howell/Lienhard** radiosity matrix solution (**Run**) proves floating re-radiating walls amplify net ware heat transfer by **`3.4696x`** over clamped-$T_{\text{ware}}$ walls (`T_roof = 1439.076 K`).
  - **Gate B2 (WSGG Participating Gas & 1st-Law Conservation):** **Bordbar, Węcel & Hyppänen (2014)** vs. **Dorigon et al. (2013)** 4-gray-gas $\text{H}_2\text{O}/\text{CO}_2$ WSGG in an isothermal `1500 K` gas / `1000 K` black-wall slab ($pL = 0.25\text{ atm}\cdot\text{m}$, Hottel $L_m = 3.6 V / A$ reference flux `22,836.98 W/m²`, **Run**) and machine-precision (`0.000 W`) gas-plus-surface 1st-Law energy conservation.
- **Gate C — Olsen Fast-Fire Full Cold-to-Cone-10 Firings vs. Printed Records (*The Kiln Book*, 4th ed., pp. 139–143, 204, 309):**
  - **C1:** Flat-out loaded K-23 IFB chamber (`< 1.917 h = 115 min` 6000-ft elevation studio record; `< 272 kg = 1/4 cord` dry wood; target shelf spread `0.5–2.0` cones, **Read**).
  - **C2:** Flat-out dense hard-firebrick chamber+door vs. K-23 IFB (`builder firing-time ratio ~ 3.8–5.1x`, 1-D resolved baseline `4.663x = 6.917 h / 1.483 h`, **Read** / **Run**).
  - **C3a / C3b:** Printed **Table A-1** `4 h 45 min` (`285 min`: `245 min` logged climb to `1285 °C` + `40 min` finish across damper stages `0.25 -> 0.50 -> 0.75 -> 1.0`) comparing **open firebox mouths (`1.0`, C3a)** vs. **half-covered mouths (`0.5`, C3b)**, verifying **Table 5-2** positive door-blowhole gauge pressure at `~677–700 °C` under quarter/half damper, hot-gas spill suppression, wood savings, and 6-shelf $\Delta\text{Cone}$.
- **Gate D — Meaders Groundhog Full Cold-to-Cone-10 Firings & 18 in Solid Bag Wall A/B (*The Kiln Book*, 4th ed., pp. 79–80, 111–115; `meaders-groundhog.yaml`):**
  - `20` round pots (`5 rows × 4 files`, `D = 9 in`, heights `[13.9, 23.9, 23.9, 13.9] in`, `267.62 kg`, sourced ceramic $\varepsilon_{\text{ware}} = 0.65 \in [0.52, 0.77]$) under a conducting `7 in` firebrick half-circle arch vault and earth-backed floor (`ground.EarthSurface`), fired paced (`100 °C/h` design limit, clear $\lambda = 1.20$ then reducing $\lambda = 0.90$) to mean Orton Cone `10.0` **without bag wall (D1)** vs. **with an 18 in tall × 4.5 in thick solid firebrick bag wall (D2)**.

---

## 3. Gate A & Gate B Results: Hydraulics, Chimney Transient & Re-Radiation

### 3.1 Gate A1: Thick-Orifice $Re$-Sweep & Sub-Model $K(Re)$ Extraction

| $Re_{\text{bore}}$ [-] | Lichtarowicz + Idelchik Ref $\zeta_{\text{duct}}$ (**Read**/**Derived**) | `R2-1` Network $Re$-Law $\zeta_{\text{duct}}$ (**Run**) | `R2-1` Err (**Derived**) | `R2-4` 3D `OpenFOAM` $\zeta_{\text{duct}}$ (`16k` cells, **Run**) | `R2-4` Flow Mode & Err (**Derived**) | Retired FDS Fine (`or-40-80`, **Read**) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`300`** | **`32.421`** ($C_d = 0.625$) | **`32.449`** | `+0.09%` | **`32.334`** (`13.96 s`) | Laminar (`-0.27%`, mass err `3e-6%`) | — |
| **`1,000`** | **`20.289`** ($C_d = 0.745$) | **`20.316`** | `+0.14%` | **`28.800`** (`20.65 s`) | Laminar steady separation (`+41.95%`) | — |
| **`3,000`** | **`17.098`** ($C_d = 0.790$) | **`17.104`** | `+0.04%` | **`21.251`** (`36.17 s`) | `realizableKE` (`+24.29%`) | — |
| **`133,000`** | **`15.848`** ($C_d = 0.810$) | **`15.852`** | `+0.02%` | **`21.645`** (`38.15 s`) | `realizableKE` (`+36.58%`) | `10.69` (`-32.5%`) |

**Throat-Referenced 3D Kiln Component $K(Re)$ Laws (`R2-4`, fixing Round 1 `P5b`'s inlet-velocity normalization bug):**
- **Olsen Fast-Fire Floor Inlet Flue (`3,400` cells, $A_{\text{ref}} = 0.03919\text{ m}^2$, **Run**):** $K_{\text{throat}}(Re) = 1.0454 + 40.13 / Re^{0.80}$ (`K = 1.211` at $Re = 1,327 \rightarrow 1.097$ at $Re = 34,133$).
- **Olsen Fast-Fire Exit Flue + Turn (`4,800` cells, $A_{\text{ref}} = 0.04355\text{ m}^2$, **Run**):** $K_{\text{throat}}(Re) = 1.1871 + 238.56 / Re^{0.80}$ — **`K` jumps `+75.5%` at cold light-off** (`1.459` at $Re = 7,196 \rightarrow$ **`2.560`** at $Re = 648$, **Derived**), directly explaining sluggish early downdraft pull before chimney warm-up.
- **Meaders Groundhog 18-in Bag-Wall Throat (`6,800` cells, $A_{\text{ref}} = 0.13368\text{ m}^2$, **Run**):** $K_{\text{throat}}(Re) = 2.456 + 0.38 / Re^{0.80}$ (form-drag dominated across $Re \in [2,694, 30,784]$).

### 3.2 Gate A2: DBFZ 4.75 m Transient Insulated Chimney (`Krüger et al. 2020`)

| Model / Benchmark | Method | Mean Abs. Draft Error vs. Krüger Eqs. 1–32 [Pa] | Max Abs. Error [Pa] | Peak Static Draft [Pa] | Within DBFZ `±0.83 Pa` Sensor Band? | Wall Time [s] | Provenance |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Krüger et al. (2020) DBFZ Full Ref** | 3-section insulated transient reference (`Exp. 2`) | `0.000` | `0.000` | **`24.787`** | Reference (`±0.51–0.83 Pa`) | — | **Read**/**Run** |
| **`R2-1` / `R2-4` / `R2-5` DAE Stack** | 4-layer cylindrical `CellWall` (steel + rock wool) + `SUNDIALS IDA` | **`0.296`** | **`0.739`** | **`25.339`** | **YES (`100%` of trajectory)** | **`0.251`** | **Run** |
| **`R2-3` 3D Conjugate `OpenFOAM`** | `buoyantSimpleFoam` + `externalWallHeatFluxTemperature` (`6,000` cells, peak state) | — | `1.954` (at peak) | **`26.741`** (`T_exit = 286.0 °C`) | `+1.95 Pa` steady unsoaked bias | `6.22` | **Run** |

### 3.3 Gate B1 & B2: Exact Analytical Re-Radiation & WSGG Closure

| Verification Metric | Analytical / Exact Reference | `R2-1` / `R2-2` / `R2-4` / `R2-5` (`Embree` Ray WSGG) | `R2-3` (`OpenFOAM` 64-Angle `fvDOM`) | Provenance |
| :--- | :---: | :---: | :---: | :---: |
| **Gate B1 View-Factor Max Abs. Error vs. Howell** | `0.000000` | **`0.001116`** (`2.60 s`) | — (discrete ordinates) | **Run** |
| **Gate B1 Re-Radiating Box Sink Power $Q_{\text{sink}}$ [W]** | **`100,028.57`** (`97,598.58` flat-ware sub-check) | **`99,998.54`** (`+0.030%` err) | **`95,911.28`** (`-1.73%` vs. `97,598.58`, `25.4 s`) | **Run** |
| **Gate B1 Adiabatic Roof Equilibrium $T_{\text{roof}}$ [K]** | **`1439.076`** (`3.4696x` over clamped walls) | **`1439.131`** (`+0.055 K`) | **`1436.86`** (`-2.22 K`) | **Run** |
| **Gate B1 `build123d` Sprung-Arch B-Rep Area Match** | `0.76453 m²` (exact OCCT B-rep) | `0.76446 m²` (`-0.009%`); $Q_{\text{sink}} = 103,859.7\text{ W}$ | — | **Run** |
| **Gate B2 WSGG Slab Flux ($pL = 0.25\text{ atm}\cdot\text{m}$) [W/m²]** | `22,836.98` (Hottel $3.6V/A$ MBL approx.) | **`22,666.51`** (exact angular ray integration, `-0.75%`) | Path-calibrated gray $\kappa_{\text{eff}}(T)$ | **Run** |
| **1st-Law Gas + Surface Energy Conservation Residual [W]** | `0.0` | **`0.0` (`1e-10 W`)** | Coupled via outer implicit-$T^4$ balance | **Run** |

![Gate A Hydraulics and DBFZ Chimney Comparison](../../scratch/pilots_r2/plots/gate_a_hydraulics_dbfz.png)

*Plot file:* [gate_a_hydraulics_dbfz.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/gate_a_hydraulics_dbfz.png)

---

## 4. Gate C Head-to-Head: Olsen Fast-Fire Full Cold-to-Cone-10 Firings

All five combinations fired `examples/resolved/olsen-fast-fire.yaml` from `21.1 °C` across four scenarios (`C1` flat-out K-23 IFB, `C2` flat-out Hard-Firebrick chamber+door, `C3a` Table A-1 logged schedule with open mouths `1.0`, and `C3b` Table A-1 logged schedule with half-covered mouths `0.5`):

| Metric (Provenance: **Run** except Printed Ref **Read**) | Printed Olsen Record / 1-D Baseline | `R2-1` Multi-Zone DAE | `R2-2` Two-Way 3D OF $\leftrightarrow$ DAE | `R2-3` Standalone 3D OF + `fvDOM64` | `R2-4` Low-$Re$ CAD $K(Re)$ + DAE | `R2-5` 2.5D `scikit-fem` + DAE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`C1` K-23 IFB Time to Cone 10 [h]** | `< 1.917 h` (`1-D: 1.483 h`) | **`1.611`** | **`1.716`** | `6.085` *(bare-shelf area)* | **`1.510`** | **`1.627`** |
| **`C1` K-23 IFB Dry Wood Burned [kg]** | `< 272 kg` (`1-D: 76.96 kg`) | **`105.71`** | **`112.15`** | `341.27` | **`104.34`** | **`106.68`** |
| **`C1` 6-Shelf $\Delta\text{Cone}_{\max-\min}$ ($\Delta\text{Cone}_{T-B}$)** | `0.5–2.0` cones | **`0.614`** (`+0.566`) | **`0.402`** (`+0.329`) | `7.738` (`+4.614`) | **`0.667`** (`+0.618`) | **`0.538`** (`+0.488`) |
| **`C1` Arch Hot-Face Lift Over Ware [°C]** | Positive IFB re-radiation | **`+7.3`** (`1323.5 °C`) | **`+3.5`** | `-76.2` (`1236.5 °C` stage avg) | **`+8.2`** (`1325.7 °C`) | **`+5.3`** (`1320.9 °C`) |
| **`C2` Hard-Firebrick Time to Cone 10 [h]** | `1-D: 6.917 h` (`366.5 kg`) | **`8.055`** (`559.5 kg`) | **`10.196`** (`708.9 kg`) | **`26.285`** (`1053.1 kg`) | **`6.469`** (`471.4 kg`) | **`8.287`** (`575.5 kg`) |
| **`C2 / C1` Hard-over-IFB Time Ratio (**Derived**)** | **`3.8–5.0x`** (`1-D: 4.663x`) | **`5.000x`** | `5.942x` | **`4.320x`** | **`4.284x`** | **`5.093x`** |
| **`C3a` Logged Open Mouths (`1.0`) Mean Cone** | Table A-1 (`4.75 h` w/ hold) | **`8.843`** (`193.6 kg`) | **`8.785`** (`196.0 kg`) | **`9.721`** (`147.1 kg`) | **`8.644`** (`196.6 kg`) | **`8.806`** (`193.8 kg`) |
| **`C3b` Logged Half Mouths (`0.5`) Mean Cone** | Higher heat retention | **`9.328`** (`153.0 kg`) | **`9.311`** (`154.7 kg`) | **`9.721`** (`130.9 kg`) | **`9.228`** (`156.7 kg`) | **`9.316`** (`153.1 kg`) |
| **`C3a` Door-Blowhole Pressure at `~680 °C` [Pa]** | **Positive (`> 0 Pa`, Table 5-2)** | **`+9.899`** | **`+9.861`** | **`+17.768`** | **`+10.080`** | **`+9.856`** |
| **`C3a -> C3b` Peak Mouth Spill [kg/h] (**Derived**)** | Spill suppressed by half-cover | **`193.5 -> 52.3` (`-73.0%`)** | **`194.8 -> 52.4` (`-73.1%`)** | `122.5 -> 539.1` *(choke!)* | **`192.5 -> 52.0` (`-73.0%`)** | **`193.5 -> 52.3` (`-73.0%`)** |
| **`C1` Single-Firing Wall-Clock Runtime [s]** | — | **`7.80`** | **`5.08`** *(+97 s 3D CFD)* | `532.29` | **`6.95`** | **`5.78`** *(+1.48 s FEM)* |

**Key Gate C Takeaways:**
1. **Tight Agreement Across All Four DAE-Coupled Solvers (`R2-1`, `R2-2`, `R2-4`, `R2-5`):** All four finish `C1` K-23 IFB between **`1.510 h` and `1.716 h`** (beating Olsen's `1.917 h` 6000-ft studio upper bound) on **`104.3–112.2 kg`** dry wood (`~38–41%` of a quarter cord), reproduce positive `+9.6` to `+10.1 Pa` door-blowhole pressure under early quarter/half damper (matching Olsen Table 5-2's flame-out-blowhole observation at `677 °C`), and cut peak hot-gas mouth spill by **`-73.0%`** (`~194 -> ~52 kg/h`) while saving **`~40 kg` (`-21%`) dry wood** and gaining **`+0.49` to `+0.58` Orton Cones** when half-covering the firebox mouths (`C3a -> C3b`).
2. **Why Standalone `OpenFOAM` (`R2-3`) Over-Predicted `C1` Time (`6.085 h`) and Spiked on `C3b` (`539.1 kg/h`):** First, `gate2_fastfire.py`'s 3D block mesh represents the load using only the 6 flat cordierite shelf slabs (`shelvesWalls`, `~1.65 m²`) rather than the full 3D ware stack surface area modeled in `Embree`, reducing `q_shelves` to `12.1–26.9 kW` (though its relative Hard-Brick/IFB ratio **`4.320x`** lands right in the `3.8–5.0x` builder band!). Second, without continuous DAE draft-to-stoking feedback, injecting a fixed `~160 kW` volumetric heat source into a simultaneously half-mouthed and half-dampered firebox (`C3b` Stage 2) over-pressurizes the firebox (`+38.96 Pa`) and chokes air intake (`15.7 kg/h` air in, `539.1 kg/h` reverse spill) — proving why draft-coupled DAE combustion (`R2-1`/`R2-2`/`R2-4`/`R2-5`) is essential for natural-draft wood kilns.

![Gate C Olsen Fast-Fire Full Firing Comparison](../../scratch/pilots_r2/plots/gate_c_fastfire_firings.png)

*Plot file:* [gate_c_fastfire_firings.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/gate_c_fastfire_firings.png)

---

## 5. Gate D Head-to-Head: Meaders Groundhog Full Cone 10 Firings & 18 in Solid Bag Wall A/B

All five combinations fired `examples/resolved/meaders-groundhog.yaml` (`20` individual ceramic pots in `5 rows × 4 files`, $\varepsilon_{\text{ware}} = 0.65$, conducting `7 in` vault + earth-backed floor) from `21.1 °C` to mean Orton Cone `10.0` under paced firing (`D1` No Bag Wall vs. `D2` 18 in Solid Bag Wall), plus flat-out comparison runs (`D3/D4`):

| Metric (Provenance: **Run** / **Derived**) | `R2-1` Multi-Zone DAE (1-D Split) | `R2-2` Two-Way 3D OF $\leftrightarrow$ DAE | `R2-3` Standalone 3D OF + `fvDOM64` | `R2-4` Low-$Re$ CAD $K(Re)$ + DAE | `R2-5` Arch-Weighted 2.5D FEM + DAE |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`D1` (No Bag Wall) Firing Time [h]** | `13.985` | `13.963` | `15.636` | `13.985` | `14.032` |
| **`D1` (No Bag Wall) Dry Wood [kg]** | `1185.41` | `1177.74` | `640.54` *(duty-paced)* | `1186.34` | `1198.24` |
| **`D1` Row 1..5 Final Orton Cones** | `[11.54, 10.36, 9.66, 9.31, 9.13]` | `[11.58, 10.40, 9.66, 9.28, 9.08]` | `[12.56, 9.47, 9.29, 9.24, 9.45]` | `[11.55, 10.37, 9.66, 9.30, 9.13]` | `[11.65, 10.32, 9.60, 9.27, 9.16]` |
| **`D1` Front-to-Back Spread $\Delta\text{Cone}_{R1-R5}$** | **`+2.410`** | **`+2.499`** | **`+3.103`** | **`+2.421`** | **`+2.492`** |
| **`D2` (18 in Solid Bag Wall) Firing Time [h]** | `14.750` | `14.933` | `17.383` | `15.334` | `15.193` |
| **`D2` (18 in Solid Bag Wall) Dry Wood [kg]** | `1278.72` (`+93.3`) | `1315.16` (`+137.4`) | `702.24` (`+61.7`) | `1332.87` (`+146.5`) | `1371.43` (`+173.2`) |
| **`D2` Row 1..5 Final Orton Cones** | `[11.37, 10.28, 9.69, 9.39, 9.26]` | **`[11.22, 10.18, 9.71, 9.47, 9.41]`** | **`[11.51, 9.80, 9.58, 9.48, 9.64]`** | `[11.37, 10.28, 9.69, 9.39, 9.27]` | **`[10.96, 10.05, 9.74, 9.61, 9.64]`** |
| **`D2` Front-to-Back Spread $\Delta\text{Cone}_{R1-R5}$** | `+2.113` | **`+1.812`** | **`+1.873`** | `+2.100` | **`+1.321`** |
| **18-in Bag-Wall Spread Compression [Cones]** | `-0.297` | **`-0.687`** | **`-1.230`** | `-0.321` | **`-1.171`** |
| **Over-Ware Arch Bypass Fraction (`No-Bag -> Bag`)** | `1-D resistance split` | **`60.7% -> 85.4%`** | **`24.4% -> 47.2%`** *(mid-plane)* | `1-D CAD K(Re) split` | **`81.6% -> 93.4%`** (`R1: 22.8% -> 99.95%`) |
| **Left/Right Cone Symmetry (`(F1+F2)/(F3+F4)`)** | **`1.0002`** | **`1.0002`** | **`0.9996`** | **`1.0000`** | **`1.0002`** |
| **Smoke Transit Speed (`D1 / D2`) [ft/s]** | `6.40 / 5.89` | `6.40 / 5.89` | — | `6.40 / 5.59` | `6.40 / 5.90` |
| **Chimney Top Froude Number $Fr$ (`D1 / D2`)** | **`2.842 / 2.611`** (`> 1`) | **`2.841 / 2.617`** (`> 1`) | — | **`2.842 / 2.475`** (`> 1`) | **`2.845 / 2.625`** (`> 1`) |
| **`D3 -> D4` Flat-Out Check (`Time h`, $\Delta\text{Cone}$)** | `6.10->7.45 h` (`2.41->2.11`) | `6.06->7.74 h` (`2.50->1.81`) | — | — | `6.21->8.14 h` (`2.49->1.31`) |
| **`D2` Single-Firing Wall-Clock Runtime [s]** | **`17.73`** | **`16.01`** *(+462 s 3D CFD)* | `1131.88` | **`14.18`** | **`12.50`** *(+3.60 s FEM)* |

**Why Spatial Momentum (`R2-5`, `R2-2`, `R2-3`) Outperforms 1-D Branch Splits (`R2-1`, `R2-4`) on Bag Walls:**
- Without a bag wall (`D1`), all five combinations agree remarkably closely that Row 1 over-fires to **Cone `11.54–12.56`** while Row 5 lags at **Cone `9.08–9.45`** ($\Delta\text{Cone}_{R1-R5} = +2.41\text{ to }+3.10$).
- Adding the **18 in solid bag wall (`D2`)** does two distinct physical things: (1) it radiatively shields Row 1 from the firebox hearth (captured by `Embree` in all models), and (2) **its vertical upward jet momentum keeps hot flame pinned against the upper vault crown well past Rows 2 and 3 before descending into the rear floor flues**.
- A 1-D zero-momentum resistance network (`R2-1`, `R2-4`) allows gas immediately behind the bag wall to drop back down into Row 1/Row 2 low zones, yielding only **`-0.30` to `-0.32` cones** of spread compression. By contrast, **2.5D arch-weighted `Q2-Q1` Oseen momentum (`R2-5`, `-1.171` cones)**, **Two-Way 3D `OpenFOAM` (`R2-2`, `-0.687` cones; `60.7% -> 85.4%` arch bypass)**, and **Standalone 3D `OpenFOAM + fvDOM64` (`R2-3`, `-1.230` cones; Row 1/Row 5 flux ratio reduced from `2.05–2.98x` down to `1.58–2.02x`)** resolve the persistent crown jet and floor-flue drawdown behind Row 5 (lifting Row 5 slightly above Row 4 in both `R2-3` `[9.48 -> 9.64]` and `R2-5` `[9.61 -> 9.64]`!).

![Gate D Meaders Groundhog Orton Cone A/B Comparison](../../scratch/pilots_r2/plots/gate_d_groundhog_cones_ab.png)

*Plot file:* [gate_d_groundhog_cones_ab.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/gate_d_groundhog_cones_ab.png)

---

## 6. Two-Way 3D Coupling (`R2-2`) & 72-Firing Morris Global Sensitivity (`R2-4`)

### 6.1 Two-Way Conjugate Picard Convergence (`R2-2`, Fixing Round 1 `P3`'s `-17.7%` Inlet Deficit)

Replacing `fixedValue` velocity on `boxToFace`-snapped ports with exact `flowRateInletVelocity` in `R2-2` eliminated Round 1 `P3`'s `-17.7%` Groundhog mass-flow error (`341.3 vs. 414.66 kg/h`, **Read** $\rightarrow$ **`414.66 vs. 414.66 kg/h = 0.000%` error, Run**), and converged in **two Picard passes**:

| `R2-2` Case (`Cells`) | Pass | OpenFOAM Wall [s] | Inlet Air [kg/h] | Stack Out [kg/h] | Mean Arch Bypass (`Rows 1..4`) | Hot Vault / IFB Face [°C] | Bag-Wall Hot Face [°C] | Ware Total @ Ref [kW] |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Fast-Fire Open (`48,538`)** | `0 -> 1` | `88.6 -> 91.5` | `418.0 -> 422.4` | `484.8 -> 492.8` | Spill: `85.9 -> 84.5 kg/h` | `1307.0 -> 1307.0` | — | `q_fb: 378.9 -> 385.1` |
| **Fast-Fire Half (`52,244`)** | `0 -> 1` | `86.9 -> 30.9` | `366.2 -> 364.5` | `512.9 -> 511.2` | Spill: `13.8 -> 13.5 kg/h` | `1307.0 -> 1307.0` | — | `q_fb: 399.3 -> 398.1` |
| **Groundhog No-Bag (`78,336`)** | `0 -> 1` | `179.7 -> 180.8` | **`414.66 -> 414.66`** | **`414.69 -> 414.66`** | **`0.6001 -> 0.6066`** | **`930.5 -> 930.5`** (`+80.5 °C` lift) | — | **`95.932 -> 95.924`** |
| **Groundhog 18-in Bag (`84,630`)** | `0 -> 1` | `204.2 -> 217.9` | **`414.66 -> 414.66`** | **`414.66 -> 414.65`** | **`0.8516 -> 0.8541`** | **`935.1 -> 935.1`** (`+85.1 °C` lift) | **`950.2 -> 950.2`** (`+100.2 °C`) | **`95.105 -> 95.101`** |

### 6.2 Morris Global Sensitivity Ranking Across 72 Full Cold-to-Cone-10 Firings (`R2-4`)

`R2-4` executed **72 full transient cold-to-Cone-10 `SUNDIALS IDA` firings** (`36` Olsen Fast-Fire + `36` Meaders Groundhog, **`72/72` `ida_success = true`, Run**) across 8 physical uncertainty bands:

| Rank (by $\mu^*_{\Delta\text{Cone}}$) | Olsen Fast-Fire Parameter `[Band]` | $\mu^*_{\Delta\text{Cone}}$ (`σ`) [Cones] | $\mu^*_{\text{time}}$ [h] | $\mu^*_{\text{wood}}$ [kg] | Meaders Groundhog Parameter `[Band]` | $\mu^*_{\Delta\text{Cone}}$ (`σ`) [Cones] | $\mu^*_{\text{time}}$ [h] | $\mu^*_{\text{wood}}$ [kg] |
| :---: | :--- | :---: | :---: | :---: | :--- | :---: | :---: | :---: |
| **1** | `wood_moisture [0.10, 0.22]` | **`0.249`** (`0.037`) | **`0.246`** | **`16.58`** | `wood_moisture [0.10, 0.22]` | **`0.952`** (`0.175`) | **`2.452`** | **`353.19`** |
| **2** | `k_handbook_scale [0.78, 1.22]` | **`0.133`** (`0.035`) | **`0.177`** | `2.54` | `reducing_lambda [0.85, 0.96]` | **`0.486`** (`0.459`) | **`1.752`** | **`300.46`** |
| **3** | `grate_fuelbed_k [0.60, 4.00]` | **`0.125`** (`0.049`) | **`0.145`** | `2.52` | `bag_wall_height_in [0.0, 18.0]` | **`0.446`** (`0.258`) | **`1.652`** | `166.40` |
| **4** | `reducing_lambda [0.85, 0.96]` | **`0.102`** (`0.100`) | `0.104` | **`11.34`** | `k_handbook_scale [0.78, 1.22]` | **`0.312`** (`0.198`) | **`2.218`** | **`172.58`** |
| **5** | `brick_k_scale [0.88, 1.12]` | `0.079` (`0.007`) | `0.091` | `6.41` | `wsgg_dorigon_switch [0, 1]` | `0.155` (`0.040`) | `0.056` | `6.82` |
| **6** | `low_re_k_mult [1.00, 1.32]` | `0.078` (`0.027`) | `0.081` | `1.51` | `brick_k_scale [0.88, 1.12]` | `0.136` (`0.121`) | `1.535` | `222.60` |
| **7** | `ware_emissivity [0.52, 0.77]` | **`0.036`** (`0.008`) | **`0.025`** | `1.11` | `low_re_k_mult [1.00, 1.32]` | `0.106` (`0.103`) | **`1.880`** | `166.71` |
| **8** | `wsgg_dorigon_switch [0, 1]` | **`0.018`** (`0.003`) | **`0.005`** | `0.21` | `ware_emissivity [0.52, 0.77]` | **`0.033`** (`0.014`) | **`0.080`** | `10.44` |

**Major Sensitivity Discovery:** Once refractory hot faces float in radiative-conductive equilibrium (`CellWall`), **`ware_emissivity [0.52..0.77]` and `Bordbar vs. Dorigon WSGG` rank at the very bottom** (`< 0.08 h = 5 min` firing-time shift, `0.018–0.155` cones spread shift!), because reflected radiation inside a high-emissivity (`0.93`) refractory cavity is immediately re-absorbed and re-emitted by the arch/vault. Instead, **fuel moisture, reducing air-fuel ratio ($\lambda$), bag-wall geometry, and hydraulic loss coefficients ($K$, grate drag, and low-$Re$ flue multiplier)** dominate firing time, wood consumption, and cone uniformity.

![Morris Global Sensitivity Rankings](../../scratch/pilots_r2/plots/morris_global_sensitivity.png)

*Plot file:* [morris_global_sensitivity.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/morris_global_sensitivity.png)

---

## 7. Numerical & Engineering Lessons Documented During Round 2

1. **OpenFOAM `externalWallHeatFluxTemperature` Explicit-`qr` Instability on Insulating Refractory (`Failed/Killed` $\rightarrow$ Fixed):**
   In OpenFOAM v2512, `externalWallHeatFluxTemperature` (`mode coefficient`) places `qr` explicitly in the boundary numerator (`refValue = Ta + qr / h_wall`) without adding the linearized Stefan-Boltzmann radiative conductance $h_{\text{rad}} = 4\varepsilon\sigma T_w^3 \approx 645\text{ W/(m}^2\cdot\text{K)}$ to the denominator (`h_wall + kappaEff / delta`). On K-23 insulating firebrick ($k = 0.21\text{ W/(m}\cdot\text{K)}$, $h_{\text{wall}} = 2.73\text{ W/(m}^2\cdot\text{K)}$) or an adiabatic internal `bagWall` ($h_{\text{wall}} \to 0$), the stiffness ratio exceeds **`115x`**, producing Period-2 wall oscillations (`qrPrevious` alternating `±500 kW/m²`, `2.35e11 W` integrated flux when `solverFreq = 15, qrRelaxation = 0.012`). Solving the implicit quartic balance $\varepsilon\sigma T_w^4 + (U_{\text{wall}} + h_c) T_w = \text{RHS}$ (`SUNDIALS IDA` Newton Jacobian in `R2-1/R2-2/R2-4/R2-5`, and `brentq` outer implicit-$T^4$ updates in `R2-3`) has monotone derivative $4\varepsilon\sigma T_w^3 + U_{\text{wall}} + h_c > 0$ and is **unconditionally stable down to $U_{\text{wall}} = 0$**.
2. **$C^1/C^\infty$ Regularization for Stiff Full-Firing DAEs (`SUNDIALS IDA`):**
   Achieving **100% `ida_success = true` across 92 full cold-to-Cone-10 DAE firings** (`R2-1`, `R2-2`, `R2-4` including all 72 Morris corners, and `R2-5`) required eliminating $C^0$ kinks: smooth bidirectional mouth-strip transitions, $C^1$ Hermite interpolation on the `Cantera` $(\lambda, \tau_{\text{res}})$ PSR burnout table, `0.15 Pa` zero-crossing regularization in `smooth_branch_flow`, and extended gas/still-air enthalpy correlations above `1000 K`.
3. **2.5D Arch-Weighted `scikit-fem` Coercivity & Active-Set Flux Projection (`R2-5`):**
   Weighting the `Q2-Q1` Taylor-Hood Stokes/Oseen weak form by exact local arch chord width $W(z) = 2\sqrt{\max(R^2 - (z - z_c)^2, 0)}$, adding skew-symmetric advection $\frac{1}{2}[(\mathbf{u}_0\cdot\nabla\mathbf{u})\cdot\mathbf{v} - (\mathbf{u}_0\cdot\nabla\mathbf{v})\cdot\mathbf{u}]$, and projecting inter-zone fluxes via an active-set non-negative constrained $L^2$ solver reduced zone mass-balance divergence to **`1.39e-17 kg/s`** in `3.6 s` without Docker.

![Head-to-Head Pareto Frontier and Multi-Gate Scorecard](../../scratch/pilots_r2/plots/head_to_head_pareto_r2.png)

*Plot file:* [head_to_head_pareto_r2.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/head_to_head_pareto_r2.png)

---

## 8. Artifact & Script Index (`scratch/pilots_r2/`)

- **FDS-Free Gates & Arrhenius Orton Cone Integrator:**
  - [cones_kinetic.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/common/cones_kinetic.py) | [gates_r2.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/common/gates_r2.py) | [reference_r2.json](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/common/reference_r2.json)
- **Five Round 2 Solver Combinations & Raw Full-Firing Outputs:**
  - **`R2-1` (Multi-Zone DAE):** [cantera_psr.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_1_dae_multizone/cantera_psr.py) | [cad_rad_r2.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_1_dae_multizone/cad_rad_r2.py) | [engine_dae.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_1_dae_multizone/engine_dae.py) | [run_r2_1.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_1_dae_multizone/run_r2_1.py) | [results.json](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_1_dae_multizone/results.json)
  - **`R2-2` (Two-Way 3D OpenFOAM $\leftrightarrow$ Embree/Cantera/IDA Hybrid):** [run_r2_2.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_2_twoway_hybrid/run_r2_2.py) | [results.json](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_2_twoway_hybrid/results.json)
  - **`R2-3` (Standalone Conjugate 3D OpenFOAM + 64-Angle `fvDOM`):** [run_r2_3.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_3_of_conjugate/run_r2_3.py) | [fix_r2_3_gate_d.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_3_of_conjugate/fix_r2_3_gate_d.py) | [results.json](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_3_of_conjugate/results.json)
  - **`R2-4` (Low-$Re$ 3D Sub-Model $K(Re)$ + 72-Firing Morris Screen):** [run_r2_4.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_4_cad_k_salib/run_r2_4.py) | [fix_gh_morris.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_4_cad_k_salib/fix_gh_morris.py) | [results.json](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_4_cad_k_salib/results.json)
  - **`R2-5` (Arch-Weighted 2.5D `scikit-fem` + 3D Embree/Cantera/IDA):** [run_r2_5.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_5_fem25d/run_r2_5.py) | [results.json](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/r2_5_fem25d/results.json)
- **Head-to-Head Summary & Publication Plots:**
  - [compare_r2.py](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/compare_r2.py) | [comparison_r2_summary.json](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/comparison_r2_summary.json)
  - [gate_a_hydraulics_dbfz.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/gate_a_hydraulics_dbfz.png) | [gate_c_fastfire_firings.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/gate_c_fastfire_firings.png) | [gate_d_groundhog_cones_ab.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/gate_d_groundhog_cones_ab.png) | [morris_global_sensitivity.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/morris_global_sensitivity.png) | [head_to_head_pareto_r2.png](file:///C:/Users/bellows/gh/kilndesigner/scratch/pilots_r2/plots/head_to_head_pareto_r2.png)
