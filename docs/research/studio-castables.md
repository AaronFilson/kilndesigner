# Home & Studio Mix Castables — Materials, Vernacular Progression, Full-Range Physics & Tool Survey

Checked **2026-12-18**. Companion to [castables.md](castables.md), [castables-minerals.md](castables-minerals.md), [masonry-materials.md](masonry-materials.md), [hwi-handbook.md](hwi-handbook.md), and [olsen-kilns.md](olsen-kilns.md).

Verification tags follow repository rules: **Verified** (read directly from primary data sheet, handbook, or paper), **Verified (secondary)** (technical compilation such as Digitalfire, VDI Heat Atlas via `ht`, or distributor data sheet passing on manufacturer numbers), **Excerpt** (search snippet only), **Derived** (computed by mass/volume conservation or homogenization from cited inputs), and **NOT FOUND** (explicitly absent in primary sources — never guessed).

---

## 1. Reconciliation of Early Project Research (`castables/*.txt`)

Six early project research transcripts exist in the repository root under `castables/` (committed in the initial repository import):

| File | Date | Core Subject & Key Engineering Findings |
|---|---|---|
| `castables/dense-castable.txt` | 2026-09-20..23 | Cost audit of commercial `Mizzou Castable Plus` (`$92.50 / 55 lb` at Clay Art Center Tacoma) vs DIY mixes; stretching commercial castables with `Mulcoa 70` (`CE70`), `Molochite`, or crushed `K-26` IFB; why silica sand fails in high-temperature CAC mixes (`573 °C` $\alpha\to\beta$ quartz inversion + $\text{CaO–Al}_2\text{O}_3\text{–SiO}_2$ eutectic fluxing); why perlite melts around `1260–1315 °C` (`2300–2400 °F`); formulation of the surfactant-foamed `50 lb` Cone 10 test-kiln hot-face batch (`26 lb CE70`, `15 lb Greenstripe`, `4 lb 35-mesh Virginia Kyanite`, `5 lb heat-converted cornstarch dextrin`, `12 lb water`, `~55 vol%` Dawn dish-soap foam) for a `28" W × 48" H × 60" L` kiln (`2 in` hot face + `9 in` backup). |
| `castables/light-castable.txt` | 2026-05-05 | Perlite failure modes at Cone 10; organic burnout alternatives (`40–100 mesh` hardwood flour / sawdust with fireclay or CAC for `2100–2400 °F` backup linings); hammer-mill particle sizing. |
| `castables/light-castable2.txt` | 2026-03-19 | Surfactant air-entrainment (`Dawn` dish soap + `Xanthan Gum` drainage stabilizer, adapted from NightHawkInLight aircrete experiments) and compatibility with clay/bentonite slurries vs high-$\text{Ca}^{2+}$ Portland cement. |
| `castables/light-castable3.txt` | 2026-09-29 | Patent survey of commercial IFB and cellular castable manufacture: `US 3,591,393A` (Johns-Manville kaolin/pyrophyllite/grog/sawdust + pre-fired gypsum/kaolin), `US 3,309,210A` (`10–25 wt%` wood-flour limit), `CN104909768A` (bauxite/clay/`5–8%` CAC), `EP0015135A1` (EPS beads + `1–3%` CAC), `US 2,242,434` (B&W cellular ceramic). |
| `castables/light-castable4.txt` | 2026-09-29 | Addition of `0.25 lb` (`0.5 wt%`) cross-cut shredded newspaper cellulose fiber to the `50 lb` foamed backup batch (`15 lb CE70`, `25 lb Greenstripe`, `5 lb kyanite`, `5 lb dextrin`, `0.25 lb newsprint`, `14.5 lb water`, `~60 vol%` foam) to bridge wet-foam drainage and green drying shrinkage cracks. |
| `castables/light-castable5.txt` | 2026-09-29 | Critical refractory engineering review of the zero-cement dextrin mixes: (1) **binder "dead zone"**: dextrin burns out by `315–500 °C` (`600–900 °F`) while fireclay does not form a ceramic bond until `~980–1050 °C` (`1800–1920 °F`), leaving the middle and cool outer half of a `9 in` backup wall as unbonded dry powder; (2) **kyanite non-activation**: Virginia `35-mesh` kyanite requires `1200–1425 °C` (`2192–2600 °F`) to mullitize (`castables-minerals.md` §1.1), so kyanite in a cool backup layer never expands; (3) **dextrin migration & CAC retardation**: `10 wt%` water-soluble dextrin (`5×` normal `1–2%`) wicks to the drying face to form a brittle skin and retards CAC hydration unless cut to `1–2 wt%` (with optional `0.03 wt%` $\text{Li}_2\text{CO}_3$ accelerator). Proposes hydraulic-set upgrades under `+10%` batch cost: hot face `28 lb CE70 + 18.25 lb Greenstripe + 2.75 lb Secar 71 + 1 lb dextrin`, backup `16 lb CE70 + 28 lb Greenstripe + 5 lb Lumnite MG + 1 lb dextrin + 0.25 lb newsprint`. |

---

## 2. Bagged Studio Fireclays & Kaolins — And "Fireclay + Water from a Bag"

### 2.1 North American Bagged Fireclays & Kaolins

Not all studio pottery "fireclays" are refractory in ASTM C27 terms. Several widely sold North American "fireclays" (`Hawthorn Bond`, `Lincoln 60`, `Goldart`) contain enough alkali/iron flux and fine free silica to vitrify like stoneware by Cone 10 (`1285–1305 °C`), shrinking `11–16%` linearly and bloating above Cone 10:

| ID | Bagged Material | $\text{Al}_2\text{O}_3$ (raw wt%) | $\text{SiO}_2$ (raw wt%) | LOI (frac) | True Density (g/cm³) | Drying Shrinkage (linear %) | Cone 10 Firing Shrinkage (linear %) | Cone 10 Porosity / Absorption & Ceiling | Status & Source |
|---|---|---|---|---|---|---|---|---|---|
| `greenstripe` | Greenstripe Fireclay (Ione, CA) | 27.7 | 57.2 (10–20% free quartz [S60]) | 0.103 | 2.65 (fired ~2.60) | *NOT FOUND* (`choice:` 6.0 [S29] when unmeasured) | *NOT FOUND* (`choice:` 5.5 when unmeasured) | Refractory kaolinitic fireclay, PCE Cone 31–32 per retailer (PCE in °C *NOT FOUND*, `castables.md` §13.1) | Verified (secondary) [S28], [S60], [S61], [S62] |
| `hawthorn-bond` | Hawthorn Bond Fireclay (35/40 mesh, MO) | 31.2 | 50.2 | 0.130 | 2.63 (kaolinite-quartz typical; *exact SDS SG NOT FOUND*) | 4.5 | ~8.0 (multiplicative ~12.1%) | Densifies like stoneware at Cone 10 (~3% apparent porosity); PCE Cone 31–32 neat; SDS free quartz *NOT FOUND* | Verified (secondary) [S96], `castables-minerals.md` §3, §7 [M9] |
| `lincoln-60` | Lincoln 60 Fireclay (Lincoln, CA) | 32.5 (calcined 36.6) | 52.0 | 0.112 | 2.63 | 5.5–6.0 (`5.75` mid) | 8.0 (Cone 10; mult. ~13.3%) | **Vitrifies at Cone 10** (`0.2%` water absorption) and **bloats at Cone 11** (`~1315 °C`); practical ceiling `~1280–1305 °C` ungrogged; SDS free quartz *NOT FOUND* | Verified (secondary) `masonry-materials.md` §4a.1 [M29] |
| `epk-kaolin` | EPK (Edgar Plastic Kaolin, FL) | 37.4 | 45.7 | 0.132 | 2.62 (kaolinite [S7]; fired ~2.60 [S8]) | *NOT FOUND* (`choice:` 6.0 when unmeasured) | *NOT FOUND* (`choice:` 5.5 when unmeasured) | Clean primary/secondary kaolin (`PCE ~34–35`); exact SHAB varies by batch/water and is not fixed on Digitalfire [S97] | Verified (secondary) [S7], [S97] |
| `calcined-kaolin` | Glomax LL Calcined Kaolin (Imerys) | 44.4 (calcined basis) | 52.3 (calcined basis) | 0.004 | 2.63 (metakaolin/mullite precursor [S8]) | 0.0 (non-plastic) | *NOT FOUND* | Furnace-calcined kaolin (`LOI ~0.38%`); zero drying shrinkage, replaces part of raw clay to cut cracking | Verified (secondary) [S8], [S98] |
| `goldart` | Cedar Heights Goldart Clay (200 mesh, OH) | 28.8 | 55.2 | 0.100 | 2.63 | 8.5 (mean; Cone 10 bar 8.8) | 7.9 (multiplicative ~15.7%) | Stoneware/plastic bond clay, NOT a Cone 10 refractory hot-face body (`~1250 °C` practical structural limit ungrogged) | Verified (secondary) [S99] |

### 2.2 Physics of a "50 lb Bag of Fireclay Mixed with Water"

Consider one `50 lb` (`22.68 kg`) bag of `Greenstripe` fireclay ($\rho_s = 2650\text{ kg/m}^3$, $\rho_{s,\text{fired}} = 2600\text{ kg/m}^3$, $\text{LOI} = 0.103$) mixed with `25 wt%` water (`12.5 lb = 5.67 kg`, middle of the `20–30 wt%` stiff-ramming to plastic-daub working range; slip-casting without deflocculant requires `>35–40%` water and cracks severely):

1. **Wet Cast / Rammed State (Zero Entrained Foam):**
   - Solid clay particle volume: $V_{\text{clay}} = 22.68 / 2650 = 8.558\text{ L}$.
   - Mixing water volume: $V_w = 5.67 / 1000 = 5.670\text{ L}$ (`39.8 vol%` of wet paste).
   - Wet batch volume: $V_{\text{cast}} = 14.228\text{ L}$ (`0.502 ft³`), wet density $\rho_{\text{wet}} = 28.35 / 0.014228 = 1992\text{ kg/m}^3$ (`124 lb/ft³`, `4.16 lb/US qt`).
2. **Air-Dried Unfired State (`110 °C` basis):**
   - *Zero-shrinkage lower-bound density* (if held rigid): $\rho_{\text{dry,0}} = 22.68 / 0.014228 = 1594\text{ kg/m}^3$ ($\phi = 39.8\%$).
   - *Plastic clay drying* (`choice: 6.0%` linear drying shrinkage from Lincoln Fireclay `[S29]`, volumetric factor $0.94^3 = 0.831$): $\rho_{\text{dry}} \approx 1919\text{ kg/m}^3$, $\phi_{\text{dry}} \approx 27.6\%$.
   - *Thermal conductivity (`25 °C`):* $k_{\text{dry}} \approx 0.842\text{ W/(m\cdot K)}$, matching Petcu et al. (2023) measured compacted dry clays at `1800–2000 kg/m³` (`0.78–0.96 W/(m·K)`, `masonry-materials.md` §4.6) (**Derived / Verified cross-check**).
3. **Dehydrated Unsintered Mid-Wall State (`550–950 °C` — Kaolinite Dehydroxylation Without Vitrification):**
   - Above `450–600 °C`, kaolinite loses its `10.3 wt%` structural $\text{OH}$ water ($\Delta H \approx 573\text{–}616\text{ kJ/kg}$ kaolinite, `castables-minerals.md` §6 `[M17]`) to form metakaolin ($m_{\text{fired}} = 20.34\text{ kg}$), **before** sintering shrinkage begins (`~980–1050 °C`).
   - Bulk volume stays near $V_{\text{dry}}$, so bulk density drops to $\rho_{\text{dehyd}} \approx 1721\text{ kg/m}^3$ and porosity opens to $\phi \approx 35.0\%$.
   - *Thermal conductivity (`600 °C`):* $k_{\text{dehyd}} \approx 0.675\text{ W/(m\cdot K)}$, matching Allegretta et al. (2017) `700 °C` fired clay matrix measurements (`0.65–0.90 W/(m·K)`, `masonry-materials.md` §4a.4).
4. **Sintered Cone 10 Hot-Face Skin (`1280–1305 °C`):**
   - Additional `choice: 5.5%` linear firing shrinkage (multiplicative total $1 - 0.94 \times 0.945 = 11.2\%$ unattenuated, `10.9%` in engine `model_castable_mix`) raises density to $\rho_{\text{fired}} \approx 2019\text{ kg/m}^3$ ($\phi \approx 23.8\%$).
   - *Thermal conductivity (`1100 °C`):* $k_{\text{sint}} \approx 1.257\text{ W/(m\cdot K)}$, matching Norton Table 76 porous fireclay brick (`1900 kg/m³`, `26.7%` porosity, `1.11 -> 1.47 W/(m·K)`) and VDI Heat Atlas `Fireclay` (`2150 kg/m³`, `1.05 -> 1.22 W/(m·K)`).
5. **Why Pure Bagged Fireclay + Water Fails as a Monolithic Cast Wall (and Where It Works):**
   - **Differential 3-zone shrinkage & mud-cracking:** `11–16%` linear shrinkage equals `1.3–1.9 in` per foot of wall. When fired from the inside (Campus Galli 4-thermocouple raw-wall experiment, `masonry-materials.md` §4a.6 & §4b.1), only the inner `2.5–5 cm` reaches `>1000 °C` (`10 h` transient Cone 10 model: `29.8 mm` vs multi-day steady-state upper bound `92.9 mm`) to sinter and shrink, tearing away from the unsintered dehydrated middle and dried outer backing.
   - **Impermeable green pore network & omitted first-firing latent heat:** Fine plastic clay pores (`<1 µm`) trap steam during fast heating (`castables.md` §8.1), and boiling free water (`2591.5 kJ/kg` `[M16]/[S15]`) plus kaolinite dehydroxylation (`573–616 kJ/kg` `[M17]`) absorb substantial endotherm on the first firing.
   - **Valid studio uses:** Thin daub/mud plaster over brick arches, wadding (`50/50` with alumina hydrate or sand), thin patching, or **heavily tempered (`>=40–60 wt%` non-shrinking grog/sand/straw)** rammed blocks (`Olsen 60/40`, `Hotchkiss 50/50`).

---

## 3. Expanded Reference Ingredients for Studio & Vernacular Mixes

Every ingredient added to `core/src/kilndesigner/data/ingredients.yaml` traces to primary or verified secondary sources below:

| Ingredient ID | Role | Particle / Envelope Density | Fired Solid Density | LOI | Max Service Limit & Engineering Notes | Source & Status |
|---|---|---|---|---|---|---|
| `firebrick-grog` | `aggregate` | `2.68 g/cm³` | `2.68 g/cm³` | `0.0` | Crushed medium/high-duty fireclay brick (`35–42% Al₂O₃`, skeletal grain density `2.65–2.72 g/cm³` from VDI `Fireclay` / ASTM C27 high-duty firebrick; limit `~1500 °C` / PCE 31–33). Non-shrinking skeleton arrestor. | Verified (secondary) [S100], `masonry-materials.md` §2 |
| `crushed-ifb-k23` | `lightweight` | `0.85 g/cm³` | `0.85 g/cm³` | `0.0` | Crushed `K-23` IFB aggregate (`4–20 mesh` granules): intact brick bulk density is `0.51 g/cm³` (`castables.md` §7 [S49]), while crushing breaks macro-voids leaving microporous ceramic granules of envelope density `~0.75–0.95 g/cm³` (`0.85 g/cm³` nominal; override in mix if sieved fine). Service limit `1260 °C` (`2300 °F`) [S49]. | Derived from Verified [S49] |
| `crushed-ifb-k26` | `lightweight` | `1.05 g/cm³` | `1.05 g/cm³` | `0.0` | Crushed `K-26` IFB aggregate (`4–20 mesh` granules): intact brick bulk density `0.66 g/cm³` (`castables.md` §7 [S49]); crushed microporous granule envelope density `~0.95–1.15 g/cm³` (`1.05 g/cm³` nominal). Service limit `1425 °C` (`2600 °F`) [S49]. | Derived from Verified [S49] |
| `tabular-alumina` | `aggregate` | `3.65 g/cm³` | `3.65 g/cm³` | `0.0` | Sintered tabular / calcined $\alpha\text{-Al}_2\text{O}_3$ grain (`>=99% Al₂O₃`; pure crystal density `3.987 g/cm³` per Munro 1997 [S116] with `~5–8%` closed internal grain porosity giving `3.55–3.75 g/cm³` envelope SG; service `>1800 °C`). High thermal conductivity ($k_s \propto 1/T$). | Verified (secondary) [S101], [S116] |
| `rice-hulls` | `organic` | `1.45 g/cm³` | `2.20 g/cm³` | `0.82` | Raw rice husks: unlike pure wood/starch (`LOI = 1.0`), raw husks hold `~15–20 wt%` biogenic amorphous $\text{SiO}_2$ (`LOI = 0.82`), leaving a porous silica skeleton (`2.20 g/cm³` [S9]). Softens `~1400 °C` [S27], **but residual `1–3% K₂O` catalyzes cristobalite/tridymite crystallization starting at `800–900 °C`** (substantial by `1000 °C`, Shinohara & Kohyama 2004 [S118]), posing an **IARC Group 1** respirable silica hazard on cutting/wrecking and `220–267 °C` inversion spalling (HWI PR-18). | Verified (secondary) [S27], [S102], [S118] |
| `rice-hull-ash` | `lightweight` | `0.65 g/cm³` | `0.65 g/cm³` | `0.03` | Calcined rice husk ash (`85–92%` porous cellular amorphous $\text{SiO}_2$, `~1–5%` residual carbon `LOI ~0.03`; skeletal `2.20 g/cm³`, flake envelope `~0.50–0.80 g/cm³`; loose bulk `120–250 kg/m³`). Softens `~1400 °C` [S27]; **cristobalite crystallizes at `800–1000 °C`** with residual $\text{K}_2\text{O}$ (IARC Group 1 hazard [S118]). | Verified (secondary) [S27], [S102], [S118] |
| `straw` | `organic` | `1.45 g/cm³` | `2.20 g/cm³` | `0.92` | Chopped dry cereal straw (`vernacular-japanese-bricks.md`, `masonry-materials.md` §4): cellulose/lignin cell wall (`~1.45–1.50 g/cm³`) with `~6–10 wt%` siliceous phytolith ash (`LOI ~0.92`). Tensile fiber reinforcement in green clay cob/tatami/overcoats. | Verified (secondary) [S12], `vernacular-japanese-bricks.md` |
| `portland-cement` | `cement` | `3.15 g/cm³` | `3.15 g/cm³` | `0.0` | Ordinary Portland cement (ASTM C188 SG `3.15` [S103]). **Strict limit `371 °C` (`700 °F`)** per Harbison-Walker *Handbook of Refractory Practice* Table UR-19 (`hwi-handbook.md` §4.10): safe structural ceiling `700 °F`; above `480–540 °C` (`900–1000 °F`) $\text{Ca(OH)}_2$ dehydrates to free $\text{CaO}$, which re-hydrates with atmospheric moisture on cooling and disintegrates the concrete! Outer cold-backup overcoats only. | Verified [S103], `hwi-handbook.md` Table UR-19 |
| `sodium-silicate` | `cement` | `2.40 g/cm³` | `2.40 g/cm³` | `0.0` | Anhydrous sodium silicate solids ($\text{Na}_2\text{O}\cdot n\text{SiO}_2$, SG `~2.4` dry glass; liquid waterglass water enters `mix.water`). **Alkali flux warning:** $\text{Na}_2\text{O}$ forms a `790 °C` binary eutectic with $\text{SiO}_2$ (`hwi-figures-properties.md` Fig 3) and causes severe pyroplastic slumping above `~1100 °C` if used above `2–3 wt%` dry solids. | Verified (secondary) [S104], `hwi-figures-properties.md` Fig 3 |

---

## 4. Published Studio & Vernacular Recipe Families

| Family & Recipe | Dry / Volume Proportions | Target Role & Temperature Limit | Key Physical Behavior | Source |
|---|---|---|---|---|
| **1a. Pure Bagged Fireclay + Water** | `100%` Greenstripe / Hawthorn / Lincoln 60 / EPK + `22–28 wt%` water | Daub, thin patch, wadding (NOT monolithic cast walls) | `10–16%` linear shrinkage; mud-cracks without grog; 2-zone wall (`>1000 °C` sintered inner skin, unsintered dry-clay outer core). | §2.2 above |
| **1b. Hotchkiss 50/50 Raw Clay + Sand Block** | `50 wt%` Lincoln 60 fireclay + `50 wt%` coarse quartz sand + `~16–18 wt%` water | Wood/soda kiln raw-clay blocks fired in place (`Cone 10`) | Sand arrests drying shrinkage to `~2–3%`; quartz $\alpha\leftrightarrow\beta$ inversion (`573 °C`) creates micro-fissures that absorb thermal shock and lower $k$ (Allegretta 2017). | `masonry-materials.md` §4a.1–4a.4 |
| **1c. Olsen 60/40 Fireclay + Grog Ramming/Mortar** | `60 wt%` plastic fireclay + `40 wt%` calcined grog (`firebrick-grog` or `mulcoa-70`) + `~15–18 wt%` water | Ramming mix, monolithic arch patches, thick mortar (`Cone 10–12`) | Grog cuts linear shrinkage by ~half; still requires `>1000 °C` for ceramic bond unless `5–10%` CAC is added. | `olsen-kilns.md` §3 (`The Kiln Book` pp. 24–38) |
| **2a. Sawdust / Wood-Flour Burnout Clay-Grog** | `50 wt%` fireclay + `30 wt%` grog + `20 wt%` `40–100 mesh` wood flour (`<=25 wt%` per `US 3,309,210A`) + `~35 wt%` water | Studio DIY IFB blocks (pre-fired in a kiln before laying!) | High organic burnout heat (`17 MJ/kg` wood flour -> massive exotherm & smoke if fired in place in a thick backup wall, Pitelka [S105]); pre-firing bricks eliminates in-wall dead zone. | `light-castable.txt`, `light-castable3.txt` (`US 3,309,210A`), [S105] |
| **2b. Refractory Paperclay (Gregory / Gault)** | `65 wt%` fireclay/kaolin + `25 wt%` grog/perlite + `10 wt%` cellulose paper pulp (`newsprint`) + `~35 wt%` water | Ultralight sculpture kilns, fiber-free clam-shell doors (`Cone 6–10`) | Cellulose hollow fibers wick moisture rapidly during drying (preventing green cracks) and burn out at `250–450 °C` leaving fine elongated pores. | Verified (secondary) [S106] |
| **3a. Owner's Foamed Dextrin Hot Face & Backup** | Hot face: `52%` Mulcoa 70, `30%` Greenstripe, `8%` Kyanite, `10%` Dextrin + `24%` water + `55 vol%` foam. Backup: `30%` Mulcoa 70, `50%` Greenstripe, `10%` Kyanite, `10%` Dextrin, `0.5%` Newsprint + `29%` water + `60 vol%` foam. | Experimental Cone 10 test kiln (`example-diy-castable-test-kiln.yaml`) | Achieves IFB-like fired densities (`~680–830 kg/m³`), **but triggers 2 major checks**: `550–1000 °C` unbonded dead zone in the `9 in` backup & `5 lb/batch` dextrin burnout exotherm + surface-crust migration. | `dense-castable.txt:779`, `light-castable4.txt:82`, `light-castable5.txt` |
| **3b. Hydraulic-Set Foamed Clay-Grog (`light-castable5`)** | Hot face: `56%` Mulcoa 70, `36.5%` Greenstripe, `5.5%` `Secar 71`, `2%` Dextrin + foam. Backup: `31.8%` Mulcoa 70, `55.7%` Greenstripe, `9.9%` `Lumnite MG`, `2%` Dextrin, `0.5%` Newsprint + foam. | Cone 10 hot face (`Secar 71`) + `<1100 °C` backup (`Lumnite MG`) | Hydraulic `CA`/`CA₂` bond holds `300–1000 °C` mid-wall together after dextrin burnout; cuts organic load by `80%`; drops inactive kyanite from cool backup. | `light-castable5.txt` |
| **4a. Studio Dense CAC-Mullite Hot Face** | `65 wt%` Mulcoa 70 / Molochite + `15 wt%` calcined/fine grog or fireclay + `15 wt%` `Secar 71` + `5 wt%` Virginia Kyanite + `~11–13 wt%` water | Burner ports, firebox floors, wood/soda/salt arches (`>1550 °C`) | DIY analogue of `Kast-O-Lite 30` / `Mizzou` without free quartz; kyanite compensates high-temp sintering shrinkage above `1250 °C`. | `castables.md` §2–§5, `hwi-handbook.md` |
| **4b. Crushed-IFB or Bubble-Alumina Insulating CAC** | `75 wt%` `crushed-ifb-k26` (or `bubble-alumina`) + `20 wt%` `Secar 71` + `5 wt%` plastic fireclay + `~22–28 wt%` water | Monolithic Cone 10 insulating hot face (`1425 °C` K-26 / `1750 °C` bubble $\text{Al}_2\text{O}_3$) | Zero organic burnout smoke; instant hydraulic strength; `~950–1250 kg/m³` fired density (`Kaolite 2300/2600` class). | `dense-castable.txt`, `castables.md` §17.1 [S94] |
| **4c. Vince Pitelka Over-Arch Perlite Backup (`6:2:1:1` vol)** | `6 vol` expanded perlite (`8.0 lb/ft³`, ASTM C332 [S117]) : `2 vol` fireclay (`75 lb/ft³`) : `1 vol` silica sand (`95 lb/ft³`) : `1 vol` Portland cement (`94 lb/ft³`) $\approx$ **`12.4%` perlite, `38.8%` fireclay, `24.6%` sand, `24.2%` Portland** by dry mass (`6.2 / 19.4 / 12.3 / 12.1 lb` per `50 lb` batch) | Cold outer arch overcoat ONLY (**interface `<371 °C / 700 °F`**!) | Very cheap (`~975 kg/m³`), good thermal blanket over `9 in` brick arches, **fatal if used as hot face or behind thin `2.5–4.5 in` walls** (Portland dehydrates/crumbles `>371–480 °C`; perlite softens `>871 °C`). Substituting `Lumnite MG` / `Ciment Fondu` raises binder limit to `871 °C` (perlite limit; oxidizing atmosphere only [S11]). | Verified (secondary) [S105], [S117], `hwi-handbook.md` Table UR-19 |
| **4d. Backyard Foundry `3:3:4:4` Volume Mix** | `3 vol` CAC (`72 lb/ft³` [S65]) : `3 vol` grog (`80 lb/ft³`, NOT silica sand!) : `4 vol` perlite (`8.0 lb/ft³` [S117]) : `4 vol` fireclay (`75 lb/ft³`) $\approx$ **`27.4%` CAC, `30.4%` grog, `4.0%` perlite, `38.2%` fireclay** by dry mass (`13.7 / 15.2 / 2.0 / 19.1 lb` per `50 lb` batch) | Low/mid-fire hobby furnace or backup (`<=871 °C` continuous due to perlite; avoid reducing atmospheres with high-Fe CAC) | Classic amateur foundry recipe; fails in Cone 10 pottery kilns if made with silica sand + perlite on the hot face (perlite flux-melts + quartz inversion spalls). | Verified (secondary) [S107], [S117] |
| **4e. CAC + Vermiculite Backup** | `4–5 vol` exfoliated vermiculite : `1 vol` `Lumnite MG` / `Ciment Fondu` + optional `0.5 vol` plastic clay | Outer insulating backup (`<=1000 °C` interface) | Slightly higher softening margin (`1000 °C`) than perlite (`871 °C`), **but compresses in paddle mixers** (hand-fold after wetting!). | `castables.md` §17.1 [S93], [S105] |

---

## 5. Full-Range Effective Thermal Conductivity & Specific Heat Model (`250–2600 kg/m³`)

### 5.1 Why Historical `v1/castable.py` Failed on Studio Mixes

Historical `v1/castable.py` (deleted in commit `25bf9b7`) fitted a 3-parameter empirical regression $k = 0.326(\rho/1000)^{1.14}(1 + 0.44(T - 673.15)/1000)$ solely across nine commercial IFBs (`480–1250 kg/m³`) and refused any mix outside `[480, 1250] kg/m³`. Consequently:
1. It could not evaluate **bagged fireclay + water** (`1690–2050 kg/m³`), **dense clay-grog or CAC mixes** (`1400–2400 kg/m³`), or **ultralight perlite/vermiculite/foam backups** (`280–480 kg/m³`).
2. Even inside `960–1250 kg/m³`, fitting sintered IFBs overpredicted monolithic commercial castables (`Kaolite 2600-LI`, `Firelite 2600-LI`) by up to `+49%` (`docs/reviews/2026-10-28-science-review.md` M2) and forced $dk/dT > 0$ even on high-mullite/corundum mixes (`Mizzou`, `Kaocrete 32CM`) where phonon Umklapp scattering causes $dk/dT < 0$.

### 5.2 Physical Resolution: Multi-Mineral Solid Skeleton + Kiradjiev Pore Radiation + 3D Isotropic Bruggeman DEM

Literature on porous ceramics establishes why naive single-constant Maxwell–Eucken (`ME-1`) or symmetric Landauer (`EMT`) fails when used alone:
- **Carson, Lovatt, Tanner & Cleland (2005)** [S108] showed that porous materials divide into **internal porosity** (continuous solid cell walls enclosing dispersed pores, bounded by `[EMT, ME-1]`) and **external/granular porosity** (particulate grains separated by contact necks and micro-gaps, bounded by `[ME-2, EMT]`).
- **Smith, Alzina, Bourret, Nait-Ali et al. (2013)** [S109] noted that symmetric 3D Landauer `EMT` suffers an artificial percolation drop at $\phi = 2/3 \approx 0.667$ when $k_p \ll k_s$ (e.g., room-temperature foams/perlite concretes with $\phi = 0.75\text{–}0.86$).
- **Litovsky & Shapiro (1992)** [S110] and **Norris, Sheng & Callegari (1985) / Zimmerman (1989)** [S111] proved that grain-boundary microcracks and dehydrated binder necks act as **randomly oriented oblate ellipsoidal pores** with principal depolarization factors $(L, (1-L)/2, (1-L)/2)$.

Integrating **Bruggeman's (1935) Differential Effective Medium (`DEM`)** over **3D randomly-oriented isotropic spheroids** [S111] yields the exact closed-form implicit state equation:

$$\left(\frac{k_{\text{eff}} - k_p}{k_s - k_p}\right) \left(\frac{k_s}{k_{\text{eff}}}\right)^{a_1} \left(\frac{(5 - 3L)k_s + (1 + 3L)k_p}{(5 - 3L)k_{\text{eff}} + (1 + 3L)k_p}\right)^{a_2} = 1 - \phi$$

where $a_1 = \frac{3L(1-L)}{1+3L}$ and $a_2 = \frac{2(3L-1)^2}{(5-3L)(1+3L)}$. At $L = 1/3$ ($a_1 = 1/3, a_2 = 0$) this reduces to classical spherical Bruggeman; as $L \to 1$ ($a_1 \to 0, a_2 \to 1$) it approaches the 3D Hashin–Shtrikman lower bound (`ME-2`). For 2D circular cylindrical pores (used only for `scikit-fem` RVE verification, `dim=2`), the 2D ODE solution $\left(\frac{k_{\text{eff}}-k_p}{k_s-k_p}\right)\left(\frac{k_s}{k_{\text{eff}}}\right)^L = 1 - \phi$ applies with $L = 0.50$.

Three pore-morphology regimes (`choice:` 3-regime depolarization calibration across the 34-material benchmark in §5.3):
- **`closed_foam`** (`L = 0.50`, band `[0.33, 0.68]`): sintered closed-cell surfactant foam or air-dry un-dehydrated cement concrete.
- **`sintered_ceramic`** (`L = 0.78`, band `[0.62, 0.86]`): sintered IFBs, firebricks, clay-grog bodies, or dry compacted clay platelets.
- **`granular_castable`** (`L = 0.87`, band `[0.76, 0.93]`): dehydrated `CA`/`CA₂` or metakaolin intergranular necks and microcracks (Litovsky & Shapiro 1992 [S110]).

#### Component Sub-Models

1. **Multi-Mineral Solid Skeleton $k_s(T)$:**
   Multi-phase grains (`mulcoa-70`: 87/13 mullite/glass `[S31]`; `molochite`: 55/45 `[S32]`; `kyanite`: 87.6/12.4 `[S2]`) split by `Ingredient.mineral_shares`; `secar-71` (`CA + CA₂` `[S63]`) maps to `cement_bond` (never `corundum`). Phase conductivities (clamped to `[293.15, 1773.15] K`):
   - `fireclay`: $k_s(T) = 1.65 + 4.0\times 10^{-4} T_{^\circ\text{C}}\text{ W/(m\cdot K)}$ (calibrated from VDI `Fireclay` `2150 kg/m³` & `High-duty fireclay` `2320 kg/m³` `[S100]`).
   - `mullite`: $k_s(T) = 2.35 + 1095 / T_{\text{K}}\text{ W/(m\cdot K)}$ (exact `5.28 W/(m·K)` at `100 °C`, Hildmann & Schneider 2005 `[S43]`; monotonic $dk_s/dT < 0$ per Kingery et al. 1954 `[S114]`).
   - `corundum`: $k_s(T) = 1.35 + 6880 / (T_{\text{K}} - 76)\text{ W/(m\cdot K)}$ (Munro 1997 NIST SRD 30 `[S116]`: `33.0` at `20 °C`, `11.4` at `500 °C`, `7.22` at `1000 °C`).
   - `quartz`: $k_s(T) = \max(3.0,\; 2293 / T_{\text{K}})\text{ W/(m\cdot K)}$ (Horai 1971 `7.69 W/(m·K)` at `25 °C`; Birch & Clark 1940 $1/T$ decline to `3.0` plateau `[S115]`).
   - `amorphous_silica`: $k_s(T) = 1.37 + 5.0\times 10^{-4} T_{^\circ\text{C}}\text{ W/(m\cdot K)}$ (Goodfellow `[S4]`, Crystran `[S5]`, VDI `Fused silica` `[S100]`).
   - `cement_bond`: $k_s(T) = 1.50 + 1.5\times 10^{-4} T_{^\circ\text{C}}\text{ W/(m\cdot K)}$ (dense anorthite / calcium aluminate, Horai 1971; flat plagioclase trend, Birch & Clark 1940 `[S115]`).
   Phases combine via geometric/logarithmic mixing $k_s(T) = \exp\left(\sum_i v_i \ln k_{s,i}(T)\right)$ over true crystal volume shares (`v_i`), preventing intra-grain pores from being double-counted.

2. **Pore Gas + Kiradjiev et al. (2019) Radiation $k_p(T)$:**
   $$k_p(T) = k_{\text{air}}(T) + 2\,\varepsilon(T)\,\sigma\,d_p\,T^3$$
   from **Kiradjiev, Halvorsen, Van Gorder & Howison (2019)** (`arXiv:1812.11696`, `[S46]`), using Holman's air table (`kilndesigner.thermal.air`, extended above `1000 K` by $(T/1000)^{0.75}$) and temperature-dependent hemispherical pore-wall emissivity $\varepsilon(T) = 0.95\,(0.84 - 2.0\times 10^{-4}\,\text{clamp}(T_{\text{K}}, 673, 1673))$ from `v2/heat/sources.py` (Osborn 1985 `[R5]`, Jones et al. 2019 `[R6]`). Characteristic pore diameter $d_p$ is `0.08 mm` (dense matrix), `0.16 mm` (fine burnout / crushed IFB / RHA), or `0.28 mm` (foam / coarse expanded grains).

3. **Specific Heat Capacity $c_p(T)$ (VDI $\bar{c}_{pm}$ Note):**
   Mass-weighted Neumann–Kopp additivity over fired mineral mass fractions using the VDI Heat Atlas 2nd ed. table (`400–1200 °C`, anchored at `20 °C` datum): `fireclay`/`cement_bond` `(956, 997, 1021, 1037, 1054)`, `mullite` `(987, 1035, 1065, 1087, 1109)`, `corundum` `(1011, 1066, 1099, 1124, 1150)`, `quartz` VDI `Silica` `(915, 944, 961, 969, 979)`, and `amorphous_silica` VDI `Fused silica` `(917, 946, 963, 972, 982) J/(kg·K)`. *Note:* VDI tabulates mean specific heat $\bar{c}_{pm}(20\,^\circ\text{C} \to T)$, which `thermal.transient.HeatCapacity` currently integrates as instantaneous $c_p(T)$ (inherited from `v2/heat/sources.py` `FIRED_CLAY_CP`).

4. **Multiplicative SHAB Shrinkage Estimate & Explicit `choice:` Labeling:**
   When `Mix.measured` is not yet provided, drying and firing shrinkages combine multiplicatively per the Digitalfire SHAB protocol: $\varepsilon_{\text{tot}} = 1 - (1 - d)(1 - f)$. Clays with unmeasured SHAB (`greenstripe`, `epk-kaolin`) use `choice:` `6.0%` drying (`Lincoln Fireclay` `[S29]`) and `5.5%` firing. Unmeasured inert-skeleton attenuation (`max(0, 1 - v_inert/0.65)`) is labelled `choice:` (no longer attributed to Furnas 1931), and unmeasured kyanite expansion is held at **`0.0%`** until mesh size and hold time are tested (`castables.md` §2.3 `[S19]`). Per Science Review M3, unmeasured shrinkage always raises an explicit check warning instructing the builder to cast, fire, and measure test bars (ASTM C113 / C865 `[S68]`, `[S69]`).

### 5.3 Validation Against 34 Published Materials + 2D `scikit-fem` RVE Homogenization

Reproduced directly by `scratch/castables/verify_dem_3d.py` calling `kilndesigner.v2.castables` (`bruggeman_dem_k`, `mineral_solid_conductivity_w_mk`, `pore_wall_emissivity`, `air_conductivity_w_mk`) with `[S49]` K-series anorthite and `[S31]` calcined-mullite glass fractions:

| Benchmark Dataset | Density Span (kg/m³) | Temp Span (°C) | Points | Mean Abs Error (MAE) | Max Abs Error | Points Inside Model `[k_lo, k_hi]` Band |
|---|---|---|---|---|---|---|
| 8 Morgan/JM Insulating Firebricks + 3 Norton/ASTM Firebricks (`materials.yaml`, `sintered_ceramic` `L=0.78 [0.62, 0.86]`) | `480 – 2275` | `400 – 1100` | 33 | **9.0 %** | `19.1 %` | **31 / 33 (93.9 %)** |
| 16 Commercial Insulating & Dense Castables (`materials.yaml`, `granular_castable` `L=0.87 [0.76, 0.93]`) | `961 – 2411` | `400 – 1100` | 48 | **12.4 %** | `40.8 %` | **45 / 48 (93.8 %)** |
| 7 Real `ht.insulation.ASHRAE` Concretes (`Perlite/verm/EPS 320–800` + `Foam/cellular 320, 640, 960`, `closed_foam` `L=0.50 [0.33, 0.68]`) | `320 – 960` | `25` | 7 | **12.7 %** | `29.6 %` | **4 / 7 (57.1 %)** |
| `studio-dense-secar71-mullite` vs `Mizzou Castable Plus` (direct from `ingredients.yaml`) | `2115` vs `2323` | `400 – 1100` | 3 | **`−0.6%` / `+2.8%` / `+7.8%`** | `7.8 %` | **3 / 3 (100 %)** |
| Petcu (2023) Dried Clay (`0.842`), Allegretta (2017) `600 °C` Clay (`0.675`), Norton Sintered Clay (`1.257`) (`Greenstripe + 25% water`) | `1721 – 2019` | `25 – 1100` | 3 | Within published experimental range on all 3 states | — | **3 / 3 (100 %)** |
| 2D `scikit-fem` 3-Phase RVE (`85×85` P1 mesh, $\phi \in [0.102, 0.407]$, `dim=2, L=0.50`) | — | `800` | 3 | **`−0.11%` / `−2.33%` / `−7.44%`** | `7.44 %` | Analytical 2D check |

---

## 6. Survey of Existing Modeling Tools Evaluated

Per `docs/planning/12-17-26-v2-tools-review.md` ("what a tool takes off v2's hands"), both in-environment libraries and external packages were audited:

### 6.1 Already Installed in `.venv` (`core/pyproject.toml`) — Used Directly
1. **`ht` (`1.2.0`, MIT, Caleb Bell):** `ht.insulation.refractories` (40 VDI Heat Atlas 2nd ed. refractories with $\rho$, $k(T)$, $c_p(T)$ at `400–1200 °C`) and `ht.insulation.ASHRAE` (`perlite`, `vermiculite`, and `cellular/foam` concretes `320–1920 kg/m³`) serve as our zero-porosity mineral calibration and independent test oracle (never called via fuzzy string matching at runtime, per `heat-libraries.md` §5).
2. **`scipy` (`1.16+`, BSD-3):** `scipy.optimize.brentq` / bisection for root-finding and LOO calibration checks.
3. **`scikit-fem` (`12.0.2`, BSD-3):** Already in `core` for `v2/heat/ground.py` and `fem25d.py`; used directly in our validation suite and comparative study (`scripts/modeling/castable_study.py`) to solve 2D Representative Volume Element (`RVE`) heat conduction $-\nabla\cdot(k(x,y)\nabla T) = 0$ across multi-phase aggregate + matrix + pore microstructures.
4. **`cantera` (`3.2.0`, BSD-3):** Gas/steam thermochemistry (`gri30.yaml`, `nasa_condensed.yaml`).
5. **In-repo Engine v2 stack:** `kilndesigner.thermal` (`Conductivity`, `HeatCapacity`, `Layer`, `Slab`, `solve_wall`), `kilndesigner.v2.heat` (`ZoneModel` transient SUNDIALS `IDA` firing), `kilndesigner.v2.statics`, `kilndesigner.sheet.Sheet` (`ADR 0013` evaluable check sheets), and `kilndesigner.working.Step`.

### 6.2 External Python Packages Surveyed — Not Added to `core` Dependencies
- **`PoreSpy` / `OpenPNM` (MIT):** Voxel-image & pore-network transport solvers for 3D micro-CT tomograms. Overkill and under-constrained for recipe design where no micro-CT scan of the unfired mix exists; `scikit-fem` already handles 2D RVE verification with zero new dependencies.
- **`PyCalphad` (MIT):** Thermodynamic CALPHAD phase-equilibrium solver. Requires external/commercial multi-component oxide TDB databases ($\text{CaO–Al}_2\text{O}_3\text{–SiO}_2\text{–Fe}_2\text{O}_3\text{–Na}_2\text{O}$ are not bundled free); HWI Figs 1–3 (`hwi-figures-properties.md`) already provide the exact binary/ternary solidus and eutectic thresholds needed for engineering checks.
- **`BurnMan` (GPL-2+):** Planetary mantle mineral physics at `GPa` pressures (wrong $P\text{–}T$ regime and GPL license incompatible with MIT `core`).
- **`HomoPy`:** Linear-elastic Mori–Tanaka micromechanics for fiber composites, lacking radiative high-$T$ pore transport.
- **`chemicals` / `thermo`:** Already evaluated and declined in `tool-triples.md` §6 (28 MB overlap with `ht` + `cantera`).

---

## Sources

- `[S1]`–`[S95]`: See [castables.md](castables.md#sources).
- `[S96]` Digitalfire Reference Library, *Hawthorn Bond (Hawthorne Fireclay)* (`Al₂O₃ 31.2%`, `SiO₂ 50.2%`, `LOI 13.0%`, Cone 10 stoneware-like densification to ~3% porosity and >8% fired shrinkage). https://digitalfire.com/material/hawthorn+bond
- `[S97]` Digitalfire Reference Library, *EPK (Edgar Plastic Kaolin)* (`Al₂O₃ 37.36%`, `SiO₂ 45.73%`, `LOI 13.20%`, high wet-to-fired shrinkage). https://digitalfire.com/material/epk
- `[S98]` Digitalfire Reference Library, *Glomax LL (Imerys Calcined Kaolin)* (`Al₂O₃ 44.4%` calcined basis, `LOI 0.38%`, non-plastic shrinkage reducer). https://digitalfire.com/material/glomax+ll
- `[S99]` Digitalfire Reference Library, *Goldart (Cedar Heights Goldart Stoneware Clay)* (`Al₂O₃ 28.8%`, `SiO₂ 55.2%`, `LOI 10.0%`, SHAB dry shrinkage `8.5%`, Cone 10 fired shrinkage `7.9%`). https://digitalfire.com/material/goldart
- `[S100]` VDI Heat Atlas (2nd ed., 2010), *Thermal Conductivity and Specific Heat of Refractory Materials* (via `ht.insulation.refractories`: `Fireclay`, `High-duty fireclay`, `Sillimanite`, `Mullite`, `Corundum 99%`, `Fused silica`, `Silica`).
- `[S101]` Almatis / tabular & calcined alumina refractory aggregate datasheets (`>=99% α-Al₂O₃`, crystal density `3.96 g/cm³`, sintered tabular grain envelope SG `3.55–3.75 g/cm³`).
- `[S102]` Biogenic silica in raw rice husks (`15–20 wt% SiO₂`, `LOI ~0.82`) and rice husk ash (`85–92% amorphous SiO₂`, skeletal density `2.1–2.3 g/cm³`, porous ash refractory behavior), *J. Adv. Ceram.* 2013 (`[S27]`) and PMC/Appropedia reviews.
- `[S103]` ASTM C188, *Standard Test Method for Density of Hydraulic Cement* (ordinary Portland cement SG `3.15 g/cm³`); paired with Harbison-Walker *Handbook of Refractory Practice* (2005) Table UR-19 (`700 °F / 371 °C` safe structural limit for Portland concrete; dehydration/free-CaO slaking above `900 °F`).
- `[S104]` PQ Corporation / industrial sodium silicate specifications (anhydrous $\text{Na}_2\text{O}\cdot n\text{SiO}_2$ glass density `~2.40 g/cm³`) paired with HWI Fig 3 (`Na₂O–SiO₂` `790 °C` minimum liquid formation temperature, `hwi-figures-properties.md`).
- `[S105]` Vince Pitelka, *Kiln Construction and Refractory Castables / Over-Arch Insulation* (`vincepitelka.com` studio handouts: `6 perlite : 2 fireclay : 1 silica sand : 1 Portland cement` by volume over-arch mix; warnings against mixer crushing of vermiculite and multi-year smoke from thick sawdust-burnout backups).
- `[S106]` Ian Gregory, *Kiln Building* / Rosette Gault, *Paper Clay* (refractory paperclay bodies using cellulose pulp fibers for crack-free green drying and lightweight fired porosity).
- `[S107]` Backyard metalcasting / hobby foundry `3:3:4:4` volume castable recipe (`3 cement : 3 sand/grog : 4 perlite : 4 fireclay`), widely circulated DIY baseline.
- `[S108]` J. K. Carson, S. J. Lovatt, D. J. Tanner & A. C. Cleland, *"Thermal conductivity bounds for isotropic, porous materials"*, **Int. J. Heat Mass Transfer** 48 (2005) 2150–2158 (internal `[EMT, ME-1]` vs external `[ME-2, EMT]` porosity classification).
- `[S109]` D. S. Smith, A. Alzina, J. Bourret, B. Nait-Ali et al., *"Thermal conductivity of porous materials"*, **J. Mater. Res.** 28(17) (2013) 2260–2272 (analytical EMA toolbox, Landauer `EMT` percolation threshold at $\phi = 2/3$, high-porosity cellular ceramic bounds).
- `[S110]` E. Ya. Litovsky & M. Shapiro, *"Gas Pressure and Temperature Dependences of Thermal Conductivity of Porous Ceramic Materials: Part 1, Refractories and Ceramics with Porosity below 30%"*, **J. Am. Ceram. Soc.** 75(12) (1992) 3425–3439 (grain-boundary microcracks and intergranular thermal resistance in refractories).
- `[S111]` D. A. G. Bruggeman, **Ann. Phys.** 416 (1935) 636–664; A. N. Norris, P. Sheng & A. J. Callegari, *"Effective-medium theories for two-phase dielectric media"*, **J. Appl. Phys.** 57(6) (1985) 1990–1996; R. W. Zimmerman, *"Thermal conductivity of fluid-saturated rocks"*, **J. Pet. Sci. Eng.** 3(3) (1989) 219–227 (3D randomly-oriented isotropic spheroid DEM).
- `[S112]` *(Removed as shrinkage citation: Furnas 1931 models graded aggregate packing `~0.78–0.87`, not clay-shrinkage arrest; inert-skeleton attenuation is marked `choice:` in code.)*
- `[S113]` *(Reserved — Kiradjiev, Halvorsen, Van Gorder & Howison 2019, `Int. J. Therm. Sci.` 145:106009 / `arXiv:1812.11696`, is cited at `[S46]`.)*
- `[S114]` W. D. Kingery, J. Francl, R. L. Coble & T. Vasilos, *"Thermal Conductivity: X, Data for Several Pure Oxide Materials Corrected to Zero Porosity"*, **J. Am. Ceram. Soc.** 37(2) (1954) 107–110 (zero-porosity mullite $dk_s/dT < 0$).
- `[S115]` K. Horai, *"Thermal conductivity of rock-forming minerals"*, **J. Geophys. Res.** 76(5) (1971) 1278–1308 (quartz `7.69`, anorthite `1.68 W/(m·K)`); F. Birch & H. Clark, **Am. J. Sci.** 238 (1940) 529–558, 613–635 ($1/T$ quartz decline and flat plagioclase trend).
- `[S116]` R. G. Munro, *"Evaluated Material Properties for a Sintered α-Alumina"*, **J. Am. Ceram. Soc.** 80(8) (1997) 1919–1928 (NIST SRD 30: theoretical crystal density `3.987 g/cm³`; `33.0`, `11.4`, `7.22 W/(m·K)` at `20`, `500`, `1000 °C`).
- `[S117]` **ASTM C332**, *Standard Specification for Lightweight Aggregates for Insulating Concrete* (Group I expanded perlite loose bulk density `7.5–12 lb/ft³`, `120–192 kg/m³`).
- `[S118]` Y. Shinohara & N. Kohyama, *"Quantitative analysis of tridymite and cristobalite crystallized in rice husk ash by heating"*, **Ind. Health** 42(2) (2004) 277–285 (residual `2–3% K₂O` catalyzing cristobalite/tridymite above `800–900 °C`; IARC Group 1 respirable crystalline silica).
