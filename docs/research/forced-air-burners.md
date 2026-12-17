# Forced-air propane kiln burners: hardware options and hydraulic/combustion analysis

Checked: 2026-12-17. Research for blower-powered forced-air propane kiln burners and worked quantitative engineering analysis of the user's photographed `2-1/2"` blower-burner hardware (`Dayton 1TDT8` / Zoro `G2089263` blower, `22 ga` 5-port snap-lock plenum, `2-1/2"` NPT pipe burners with `2" × 1-1/2"` hex bushing nozzles, and palm-green Emerson/Fisher `R600`/`R622` second-stage LP-gas regulators).

Marks follow repo research conventions: **Verified** (read on manufacturer datasheet, code table, repo data, or inspection photo), **Excerpt** (summarized search result from manufacturer/vendor documentation), **Derived** (computed from sourced inputs using `fluids 1.3.1`, Crane TP-410, Idelchik 1966, and Olsen's orifice/combustion relations; working shown).

Cross-references: [burner-inputs.md](file:///d:/gh/kilndesigner/docs/research/burner-inputs.md), [kiln-hardware.md](file:///d:/gh/kilndesigner/docs/research/kiln-hardware.md) (§1.1–§1.4 burner ports and power burners), [combustion-and-masonry.md](file:///d:/gh/kilndesigner/docs/research/combustion-and-masonry.md) (§3 burners), [fittings-and-kiln-convection.md](file:///d:/gh/kilndesigner/docs/research/fittings-and-kiln-convection.md) (§1 fittings), [gas.yaml](file:///d:/gh/kilndesigner/core/src/kilndesigner/data/gas.yaml), and [burners.py](file:///d:/gh/kilndesigner/core/src/kilndesigner/v2/heat/burners.py).

---

## 1. Forced-air combustion fundamentals & propane stoichiometry

### 1.1 Propane basis and stoichiometric air demand (Verified / Derived)

To stay consistent with `kilndesigner.v2.heat.burners` ([burners.py](file:///d:/gh/kilndesigner/core/src/kilndesigner/v2/heat/burners.py) lines 260–271, Table 8-7 of Olsen, *The Kiln Book*, 4th ed., pp. 218–219):

- **Propane higher heating value (`HHV`):** `2,500 BTU/ft³` (**Verified**).
- **Specific gravity (`SG`, relative to air = `1.00`):** `1.53` (**Verified**).
- **Stoichiometric combustion (`C₃H₈ + 5 O₂ + 18.81 N₂ → 3 CO₂ + 4 H₂O + 18.81 N₂`):** dry air contains `21.0%` O₂ (`23.81 ft³` air per `1.00 ft³` propane) (**Derived**).
- **Propane volumetric rate per `100,000 BTU/hr`:** `100,000 ÷ 2,500 = 40.0 scfh = 0.667 scfm` (**Derived**).

| Firing atmosphere | Excess-air ratio (`λ`) | Air per `100,000 BTU/hr` (`scfm`) | Gas-to-air volume ratio | Cross-check / notes | Mark |
|---|---|---|---|---|---|
| 10% reduction (fuel-rich) | `0.90` | **`14.29`** | `4.67%` (`1 : 21.4`) | Target upper bound for Cone 10 heavy reduction | **Derived** |
| Neutral / stoichiometric | `1.00` | **`15.87`** | `4.20%` (`1 : 23.8`) | Theoretical complete combustion (`40.0 × 23.81 ÷ 60`) | **Derived** |
| 15% excess air (oxidizing) | `1.15` | **`18.25`** | `3.65%` (`1 : 27.4`) | Matches `gas.yaml` Ward `MB200` (`50 ÷ 2.70 = 18.5`) & `MB300` (`75 ÷ 3.95 = 19.0 scfm/100k`) | **Derived / Verified** |

*Rule of thumb for forced-air burner sizing:* budget **`18.25 scfm` per `100,000 BTU/hr`** (`15%` excess air) when checking blower max firing capacity so the burner still clears neutral/light oxidation cleanly without starving at Cone 10.

### 1.2 Low-pressure orifice flow equation (Verified)

From [burner-inputs.md](file:///d:/gh/kilndesigner/docs/research/burner-inputs.md) §1 and [burners.py](file:///d:/gh/kilndesigner/core/src/kilndesigner/v2/heat/burners.py) lines 260–294 (Olsen p. 216, Ward Tables 8-11 to 8-14):

- **Volumetric gas flow (`ft³/hr`):**
  `Q = 1658.5 · K · A · √(ΔP / SG)`
  where `K = 0.80` for sharp-edged/standard spud orifices, `A` is orifice area (`in²`), `ΔP` is differential pressure across the orifice (`in. w.c.`, valid only at low pressure `≤ 28 in. w.c.`), and `SG = 1.53` for propane.
- **Thermal input (`BTU/hr`):** `BTU/hr = Q × 2,500`.

---

## 2. Modern forced-air burner hardware & blower options

### 2.1 Commercial studio vs. industrial vs. shop-built systems (Verified / Excerpt)

Data below combines [gas.yaml](file:///d:/gh/kilndesigner/core/src/kilndesigner/data/gas.yaml), [kiln-hardware.md](file:///d:/gh/kilndesigner/docs/research/kiln-hardware.md) §1.4, and manufacturer technical literature (**Excerpt**):

| System / Class | Example models | Capacity (`BTU/hr`) | Blower & static pressure tolerance | Control & gas supply | Notes & trade-offs |
|---|---|---|---|---|---|
| **Studio power burners (packaged)** | Ward `MB200`–`MB700` | `270,000` (`50 CFM`) up to `795,000` (`130 CFM`) | Continuous-duty blower with speed controller / air shutter; low SP (`< 1–2" wc` class) | Low-pressure `11" wc` propane (`gas.yaml`, price `\$1,229–\$1,389` per unit checked `2026-10-21`) | Proven studio kiln reliability; set back `1/2"–1"` from port; flame-retention head + pilot safety; high unit cost for multi-burner kilns |
| **Dual-manifold studio forced-air** | Bailey Forced Air | Studio car / cabinet kilns (2 burners typical) | Single squirrel-cage blower (or dual blowers) feeding dual manifold with airflow/balance gauges | Low-pressure gas (`11" wc`) with manual gate/ball air valves and target brick in firebox | Built-in sliding port covers prevent re-oxidation after firing; low-to-moderate SP |
| **Industrial packaged nozzle-mix** | Eclipse/Honeywell `RatioMatic` / `ThermJet`, Maxon `Ovenpak` | `~200k` to `> 3M BTU/hr` | Integrated `0.5 HP+` higher-static centrifugal blower; rated for `-5.0" to +2.0" wc` chamber pressure | Cross-loaded air-gas ratio regulator (`15–50" wc` inlet), up to `100:1` turndown, integrated UV/flame rod + air switch | Handles sealed kilns and strong positive chamber backpressure cleanly; expensive (`\$3k–\$8k+` with safety train) |
| **Shop-built pipe forced-air burner** | `2"`–`2-1/2"` NPT pipe tee + mixing tube + `90°` elbow + nozzle | `~100k–300k+ BTU/hr` per burner (blower-limited) | Uses external centrifugal/radial blower (here `Dayton 1TDT8`) via `4"` ducts & quadrant dampers | User-built `11" wc` gas train + manual valves/orifices + optional interlocked solenoid & air-proving switch | Low hardware cost (`~10×` less than packaged burners); requires engineered orifice metering, black-iron/SS hot end, and blower-curve matching |

### 2.2 Blower topology & stall/surge stability (Verified / Derived)

1. **Forward-curved ("squirrel-cage") HVAC blowers** (such as `Dayton 1TDT8`, `6-1/4"`–`6-5/16"` wheel, `1/5 HP` PSC):
   - Cheap and quiet with flat, high-volume delivery at `0.1–0.6" wc` static pressure, but their `P–Q` curve has a **peak pressure shoulder followed by a positive-slope / flat stall zone** on the left side (`< ~35–45%` of free-air CFM).
   - Operating far to the left of the peak (for instance, throttling two small burners down to `~100 CFM` total against a `1.375"` shutoff curve) can induce **rotating stall / low-frequency surge ("hunting")** — rhythmic `~1 Hz` air pulsing that makes flames flutter.
   - **Remedy without buying a new blower:** keep a **bleed/dump gate** slightly open on one of the unused `4"` plenum collars so total blower flow stays at **`≥ 350–500 CFM`** (right of peak, `0.6–0.8" wc` plenum SP) while each active burner draws steady air. Alternatively, run 4–5 plenum ports if a larger kiln uses 4+ burners.
2. **Higher-static alternatives if more kiln backpressure authority is needed:**
   - **Backward-inclined / radial-blade pressure blowers** (e.g., Dayton/Cincinnati radial pressure blowers or Spencer-style cast blowers delivering `2–8" wc` SP): continuously sloping `P–Q` curve with **no surge dip** across `0–100%` turndown, easily pushing `0.5–1.5" wc` kiln pressure shifts when closing the damper for Cone 10 reduction.
   - **Regenerative / side-channel blowers** (`20–60" wc` SP): overkill on noise/heat unless firing tiny nozzles or long dense manifolds, though completely immune to kiln backpressure.

### 2.3 Flame retention, nozzle geometry & burner ports (Verified / Derived)

- **The blow-off problem:** Laminar flame speed of propane-air is only `~1.3–1.5 ft/s` (turbulent flame front speeds are higher inside a hot mixing wake, typically `5–15 ft/s`), whereas a `1-1/2"` blower nozzle discharges mixture at **`30–56 ft/s`**. Into a **cold kiln** (`< ~900 °F / 480 °C`), a smooth-bore open pipe will lift the flame off the nozzle or blow it out completely at moderate blower speeds unless anchored by recirculation eddies.
- **Practical flame-retention hardware options:**
  1. **Stepped / recessed hex-bushing cavity (already partially present):** The photographed `2" × 1-1/2"` black hex bushing inside a `2"` reducing coupling creates a step, **but** a bare female thread mouth lacks a downstream low-velocity eddy shelf once clear of the face. Extending a short `1-1/2"` nipple or fitting a commercial **cast/stainless flame-retention nozzle** (stepped bore with peripheral bleed slots or an internal V-notch spider ring) creates a continuous pilot recirculation zone around the main jet.
  2. **Refractory burner block (quarl) + setback:** Following Ward/Pitelka practice ([kiln-hardware.md](file:///d:/gh/kilndesigner/docs/research/kiln-hardware.md) §1.1), make the wall port **`1"` wider than the burner nozzle OD** (so `~3"`–`3-1/2"` ID bore for a `~2"–2-1/2"` OD nozzle/sleeve) with an optional `15°` internal flare/quarl, and set the burner tip **`1/2"` to `1"` back from the outside wall face** so radiant kiln preheating stabilizes the flame without baking the iron tip.

### 2.4 Modern control & safety-train ladder (Verified / Excerpt)

| Tier | Hardware stack | What it solves | Recommended minimum? |
|---|---|---|---|
| **Tier 1: Manual + Gauges** | Upstream `1/2"`–`3/4"` quarter-turn ball shutoffs + sediment drip leg + needle/globe gas metering valve + **sized orifice tip** + `0–15" wc` gas gauge/manometer (after metering valve) + `0–2" wc` air plenum/duct manometer + lockable quadrant air dampers (`Young Regulator`) | Repeatable firing curves, accurate atmosphere (`red.` / `ox.`) tracking, fast manual shutdown | **Baseline minimum for instrumentation** (still lacks unattended blower-loss shutoff) |
| **Tier 2: Blower-Interlocked Safety** | Tier 1 **plus** differential **air-proving switch** (e.g., Dwyer/Cleveland Controls `0.1–2.0" wc`) wired in series with a **normally-closed UL/FM solenoid gas valve** (e.g., ASCO / Honeywell) + manual reset / flame safeguard (thermocouple-Baso pilot or UV/flame rod) | **Prevents explosion hazard** if blower loses power, trips breaker, or air duct disconnects while kiln is below/above auto-ignition (`unburned propane dumping into a hot chamber`) | **Strongly recommended** for every blower-powered kiln |
| **Tier 3: Proportional Ratio Control** | Tier 2 **plus** a **zero governor / cross-loaded air-gas ratio regulator** (e.g., Kromschröder `GIK` / Maxitrol `RV` modified) with impulse line tapped downstream of one master air damper | Adjust one air valve per burner (or master damper) and gas tracks air proportionally across turndown | Optional automation upgrade |

### 2.5 Industry-standard combustion airflow measurement tools (Verified / Derived)

1. **Permanent on-kiln standard — Sharp-edged orifice plate + differential pressure gauge (`ΔP = P_high − P_low`):**
   - Used across industrial furnaces (Eclipse `Series OM/FOM`, North American Mfg `Series 8697`) and production forced-air kilns: a thin concentric orifice disc mounted in a straight rigid air section (`≥ 6–10D` straight upstream, `≥ 3–4D` downstream, downstream of the air damper) wired via `High` (`~1D` upstream) and `Low` (`~0.5D` downstream) `1/8"` hose barbs to a low-range differential pressure gauge.
   - **Why differential (`P_high − P_low`) beats single-point static (`P_pipe`):** pushing a kiln's chimney damper closed raises chamber backpressure (`+0.05" to +0.15" wc`), causing single-point pipe static pressure to *rise* while true airflow *drops*. Differential pressure across an orifice plate reads pure volumetric flow (`CFM = K · √ΔP`) independent of kiln backpressure.
   - **Standard differential gauges:** **Dwyer `Magnehelic Series 2000`** (`Model 2000-0` `0–0.50" wc` or `Model 2001` `0–1.0" wc`, dry magnetic-helix `4"` dial, industrial standard) or **Dwyer `Mark II Model 25`** (`0–3" wc` inclined red-fluid manometer, `0.02" wc` low-end divisions, studio/Bailey standard).
   - **Exact orifice-plate bores for `4"` (`0.0873 ft²`) burner air lines (`ISO 5167`, `C_d = 0.61`, `68 °F` air, Derived):**
     - **Stage 1 (`Skutt 1027`, `5.5–11.9 CFM/B`):** **`1-1/8"` (`1.125"`) bore** → `CFM = 16.91 · √(ΔP_inwc)` (`0.11" wc` @ `5.5 CFM`, `0.22" wc` @ `8.0 CFM`, `0.50" wc` @ `11.9 CFM`; also acts as a blast-gate range trimmer).
     - **Stage 2 (`Larger rebuild`, `18–34 CFM/B`):** **`2"` (`2.000"`) bore** → `CFM = 55.04 · √(ΔP_inwc)` (`0.11" wc` @ `18.3 CFM`, `0.25" wc` @ `27.4 CFM`, `0.37" wc` @ `33.6 CFM`).
2. **Handheld commissioning / direct-CFM tool — Hot-wire thermal anemometer (`Testo 405i` / `Dwyer 471B` / `TSI VelociCalc`):**
   - **Why Pitot tubes fail here:** `5.5–11.9 CFM` in a `4"` duct is only **`63–136 FPM`** (`Pv = 0.00025"–0.0012" wc`), and even `33.6 CFM` is `385 FPM` (`Pv = 0.009" wc`) — far below the `~600–800 FPM` (`~0.03" wc`) accuracy floor of Pitot tubes (`Testo 510` / `Dwyer 475` + Pitot).
   - A **hot-wire thermal anemometer** (`Testo 405i`, `0–5,906 FPM`, `2 FPM` resolution) inserts through a single plugged `3/8"–1/2"` test hole in a straight rigid section of `4"` or `2-1/2"` pipe and reads low-flow `FPM` and `CFM` directly.

---

## 3. Gas train, regulators, flexible connectors & pipe materials

### 3.1 Emerson / Fisher R600 / HSRL (`Type R622`) second-stage regulators (Verified)

Inspection of [media_1797491902350_3c2c4483.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797491902350_3c2c4483.jpg) and [media_1797491902375_379be2b6.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797491902375_379be2b6.jpg) shows the manual (`MCK-2141`, Oct 2015, Fisher `R600 and HSRL Series LP-Gas Regulators`) and two **palm-green Fisher second-stage regulators** (`INLET` / `OUTLET`, screened `VENT`, built-in `1/8"` NPT brass tap plugs, date stamp `25 APR 25`), described by the user as `3/4"` NPT delivering `~11" wc`:

- **Model identification & capacity:** `Type R622-DFF` (or `HSRL` equivalent) `3/4" × 3/4"` FNPT green second-stage regulator is rated up to **`1,400,000 BTU/hr` propane** at `10 psig` inlet (`2" wc` droop), factory outlet **`11" wc`** (`9–13" wc` spring range), with built-in internal relief limiting downstream pressure to `< 2 psig` on failure (**Excerpt** from Emerson Fisher R622 literature).
- **CRITICAL INLET LIMIT — NEVER FEED RAW TANK PRESSURE:** Normal rated inlet is **`10 psig`** (`50 psig` emergency only). Raw propane vapor pressure is `64 psig` at `40 °F`, `93 psig` at `60 °F`, and **`174 psig` at `100 °F`** ([gas.yaml](file:///d:/gh/kilndesigner/core/src/kilndesigner/data/gas.yaml) lines 94–97, NIST). A **red first-stage (`10 psig`) regulator** *must* be installed upstream at the tank/manifold feeding the `1/2"` supply line.
- **Built-in gauge taps & vent orientation:** The two `1/8"` NPT brass plugs (orificed `#54` drill) allow direct hookup of a `0–15 psig` inlet gauge and `0–15" wc` outlet manometer/gauge for tuning. Per `MCK-2141`, mount the screened `3/4"` drip-lip vent **pointing vertically downward** (and outdoors / clear of flames and ignition sources).

### 3.2 NFPA 54 low-pressure (`11" wc`) & upstream `10 psig` line sizing (Verified / Derived)

**Post-regulator (`11" wc` inlet, `0.5" wc` max drop) Schedule 40 steel capacity (NFPA 54, Excerpt):**

| Run length (incl. fittings) | `1/2"` Sch 40 (`0.622"` ID) | `3/4"` Sch 40 (`0.824"` ID) |
|---|---|---|
| `10 ft` | `291,000 BTU/hr` | `608,000 BTU/hr` |
| `20 ft` | `200,000 BTU/hr` | `418,000 BTU/hr` |
| `30 ft` | `160,000 BTU/hr` | `336,000 BTU/hr` |
| `50 ft` | `122,000 BTU/hr` | `255,000 BTU/hr` |

Keep each `3/4"` low-pressure run from a Fisher `R622` regulator to its burner **short (`≤ 10–15 ft`)** so `11" wc` stays intact up to the burner valve/orifice.

**Upstream `10 psig` (`24.7 psia`) `1/2"` supply & flexible hose pressure drop (Derived, Darcy–Weisbach at `68 °F`, propane `ρ = 3.09 kg/m³`, `μ = 8.1×10⁻⁶ Pa·s`):**

| Supply section / hose | Inner dia (`in`) | `300k BTU/hr` total (`120 scfh`) | `500k BTU/hr` total (`200 scfh`) | `800k BTU/hr` total (`320 scfh`) | `1,000k BTU/hr` total (`400 scfh`) |
|---|---|---|---|---|---|
| `1/2"` Sch 40 steel (`50 ft` + fittings) | `0.622"` | `0.064 psi` (`0.6%`) | `0.168 psi` (`1.7%`) | `0.414 psi` (`4.1%`) | `0.638 psi` (`6.4%`) |
| `1/2"` OD Type L copper (`50 ft`) | `0.430"` | `0.304 psi` (`3.0%`) | `0.762 psi` (`7.6%`) | `1.787 psi` (`17.9%`) | `2.687 psi` (`26.9%`) |
| `1/2"` ID UL 569 braided stainless flex (`6 ft`) | `0.500"` | **`0.027 psi`** (`0.3%`) | **`0.071 psi`** (`0.7%`) | **`0.176 psi`** (`1.8%`) | **`0.272 psi`** (`2.7%`) |
| `3/8"` ID UL 569 braided stainless flex (`6 ft`) | `0.375"` | `0.104 psi` (`1.0%`) | `0.277 psi` (`2.8%`) | `0.690 psi` (`6.9%`) | `1.067 psi` (`10.7%`) |
| `3/8"` ID corrugated CSST (`6 ft`, rough) | `0.375"` | `0.385 psi` (`3.9%`) | `1.069 psi` (`10.7%`) | `2.735 psi` (`27.3%`) | `4.272 psi` (`42.7%`) |

- **Verdict on flex line ahead of the two regulators:** Yes — putting a flexible hose between the rigid `1/2"` `10 psig` header and each regulator makes burner alignment much easier, **with minimal pressure drop (`0.03–0.18 psi` on a `1/2"` ID braided hose up to `800k BTU/hr`)**.
- **Required hose rating & NFPA 54 rules (Verified / Excerpt):**
  1. Do **NOT** use ordinary `1/2 psig` brass/yellow-coated indoor appliance connectors on a `10 psig` line; specify **UL 569 / CSA 8.3** braided stainless steel LP-gas hose (`350 psi` working pressure) with `1/2"` ID (avoid `3/8"` CSST for multi-burner loads above `500k BTU/hr`).
  2. Put an **accessible manual quarter-turn shutoff valve** on the rigid `1/2"` supply immediately upstream of each flex hose, keep hoses short (`≤ 3–6 ft`), unconcealed, shielded from radiant kiln heat, and soap-bubble leak test after any burner move.

### 3.3 Galvanized pipe temperature hazard (Verified safety warning)

The mocked-up mixing tube, `90°` elbow, `2-1/2" × 2"` reducing coupling, and tee in photos [media_1797491902369_68f5cae2.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797491902369_68f5cae2.jpg) and [media_1797492522728_b9fde400.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797492522728_b9fde400.jpg) are **hot-dipped galvanized iron** (only the `2" × 1-1/2"` exit bushing is black iron):

- Zinc coating melts at **`419.5 °C` (`787 °F`)** and oxidizes rapidly above those temperatures, releasing toxic **zinc oxide fumes** (metal fume fever) if kiln radiation or flame flashback heats the pipe.
- Swap at least the **front elbow, short nipple, and `2-1/2" × 2"` reducer** to **black malleable iron / Sch 40 black steel** (or a `304`/`310` stainless nozzle tip), keep the burner tip set back `1/2"–1"` from the outer kiln brick face (`kiln-hardware.md` §1.1), and never let radiant kiln glow reach galvanized fittings.

---

## 4. Worked quantitative analysis of the user's photographed setup

### 4.1 Hardware inventory verified from photos & specs

1. **Blower (`Dayton 1TDT8` / Zoro `G2089263`):** `1/5 HP`, `115 V`, `3.30/2.20 A`, `1360/970 RPM`, `6-1/4"`–`6-5/16"` forward-curved wheel, **`1.375" wc` max static pressure** (**Verified** from Grainger/Zoro/PartsSource spec sheet):
   - Published CFM (High / Low): `0.00"`: `797 / 549` · `0.10"`: **`780 / 546`** · `0.20"`: `730 / 536` · `0.25"`: `728 / –` · `0.30"`: `720 / 532` · `0.40"`: `680 / 518` · `0.50"`: `640 / 504` · `0.60"`: `620 / 490` · `0.70"`: `560 / 474` · `0.80"`: `500 / 392` · `1.375"`: `0` (shutoff).
2. **Sheet-metal plenum** ([media_1797492438593_dd542e31.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797492438593_dd542e31.jpg)–[media_1797492438637_78786485.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797492438637_78786485.jpg)): custom `22 ga` galvanized snap-lock plenum (`~20" × 16"` cross-section, `~27.5"` tall overall) with **5 tapered conical `4"` round duct takeoffs** (confirmed by user & [media_1797492438498_c6a4cd53.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797492438498_c6a4cd53.jpg)) and **Young Regulator `Dual Lead`** damper hardware for `4"` duct blast gates (**Verified**).
3. **Burner body** ([media_1797492522728_b9fde400.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797492522728_b9fde400.jpg)–[media_1797492522793_422594ab.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797492522793_422594ab.jpg)): **`2-1/2"` NPT pipe** (`2.469"` Sch 40 ID, `4.788 in²`, confirmed directly by the `REDUCING COUPLING 2-1/2X2` sticker, `2 1/2` cast tee marking, and tape scale — *note: larger than `2"` nominal*):
   - `2-1/2"` galvanized tee → `~12"` × `2-1/2"` mixing nipple → `2-1/2"` `90°` elbow → `~4.5"` nipple → `2-1/2" × 2"` reducing coupling → **`2" × 1-1/2"` black malleable iron hex bushing** (`1.730"` bare FNPT minor bore / `1.610"` if a `1-1/2"` Sch 40 exit nipple is threaded into it).
   - Mocked-up gas entry uses `2-1/2" × 1"` + `1" × 1/2"` (`1/2X1`) bushings + `1/2"` pipe (`8"`–`10"` stickout), compared in **Air-in-Branch / Gas-in-Run** vs. **Air-in-Run / Gas-in-Branch** layouts.
4. **Kiln layout sketch** ([media_1797492475141_e6bfc623.jpg](file:///C:/Users/bellows/.gemini/antigravity/brain/6ac911c9-1767-4632-b61e-ef204aa7b20a/.user_uploaded/media_1797492475141_e6bfc623.jpg)): two burners firing parallel into opposing angled brick wall segments / tangential bag-wall fire channels (**Verified**).

### 4.2 Question 1 — Does tee orientation matter (`gas in run` vs. `gas in branch`)?

**Short answer: Yes — put AIR straight through the tee RUN and GAS into the 90° BRANCH (flush or short orifice spud).**

Air makes up **`~96%` of total mixture volume (`~24–27×` fuel volume)** and nearly all momentum/friction loss. On a low-static blower like the `Dayton 1TDT8` (`1.375"` shutoff), forcing the high-volume air stream to make a sharp `90°` turn inside the tee costs **3× more tee pressure drop** (`Crane TP-410`, `2-1/2"` galvanized `f_T = 0.0246`):

- **Air in straight RUN (`K_run = 20 · f_T = 0.49`):** `0.084" wc` loss at `52.9 cfm` (`6.7%` of total SP).
- **Air in 90° BRANCH (`K_branch = 60 · f_T = 1.48`):** `0.222" wc` loss at `49.7 cfm` (`17.6%` of total SP).
- Meanwhile, downstream losses (`2-1/2"` elbow `30 · f_T = 0.74`, `2-1/2"→2"` reducer, `2"→1-1/2"` bushing contraction, and `1-1/2"` exit velocity head `1.06 · q_noz`) account for **`~70%–75%`** of total system resistance! Look at the exit nozzle alone (`0.750" wc` = **`60%`** of total system drop at `52.9 cfm`).

#### Operating points at `0.80" wc` stable plenum SP (right-of-peak via slight bleed if 2 burners only) and dead-headed `1TDT8` (Derived, `fluids 1.3.1`, `8 ft` stretched `4"` flex, conical `4"→2-1/2"` transition, `0.05" wc` kiln backpressure)

| Regime & nozzle bore (`ID`) | Air-in-RUN (`cfm/B`) | Air-in-BRANCH (`cfm/B`) | Air gain (`RUN` vs `BRANCH`) | Exit velocity (`ft/s`) | Max `BTU/hr/B` @ 15% ex (`RUN` / `BRANCH`) |
|---|---|---|---|---|---|
| **`0.80" wc` plenum (`500 CFM` H), `1-1/2"` FNPT (`1.73"`)** | `41.7` | `39.1` | **`+6.8%`** | `44.3` / `41.5` | **`229k` / `214k`** |
| **`0.80" wc` plenum, `1-1/2"` Sch 40 pipe (`1.61"`)** | `37.0` | `35.1` | **`+5.3%`** | `45.3` / `43.0` | **`203k` / `192k`** |
| **`0.80" wc` plenum, `2"` open (`2.067"`, no hex bushing)** | `54.1` | `48.7` | **`+11.1%`** | `40.3` / `36.2` | **`297k` / `267k`** |
| **Dead-headed 2 burners, High (`~1.25" wc`), `1.73"`** | `52.9` (`51.3` w/ lance) | `49.7` | **`+6.4%`** | `56.1` / `52.8` | **`290k` / `272k`** (`333k` stoich) |
| **Dead-headed 2 burners, Low (`~0.95" wc`), `1.73"`** | `45.8` | `43.0` | **`+6.5%`** | `48.6` / `45.6` | **`251k` / `235k`** |
| **Dead-headed 4 burners, High (`~1.15" wc`), `1.73"`** | `50.4` | `47.5` | **`+6.1%`** | `53.5` / `50.4` | **`276k` / `260k`** |
| **Worst-case (2B High, `12 ft` sag flex, sharp red., `1.61"`, `0.15"` BP)** | `44.0` | `42.0` | **`+4.8%`** | `54.0` / `51.5` | **`241k` / `230k`** |

**Fixed-rate pressure requirement across firing range (`1-1/2"` FNPT `1.73"` bore, `15%` excess air):**

| Firing rate / burner | Air req'd (`cfm`) | Nozzle vel (`ft/s`) | `ΔP` Air-in-RUN (`" wc`) | `ΔP` Air-in-BRANCH (`" wc`) | Tee static `P_tee` (`" wc`) |
|---|---|---|---|---|---|
| `100,000 BTU/hr` | `18.2` | `19.4` | `0.194` | `0.214` | `0.176` |
| `150,000 BTU/hr` | `27.4` | `29.1` | `0.373` | `0.418` | `0.333` |
| `200,000 BTU/hr` | `36.5` | `38.8` | `0.624` | `0.704` | `0.552` |
| `250,000 BTU/hr` | `45.6` | `48.4` | `0.947` | `1.071` | `0.833` |
| `300,000 BTU/hr` | `54.8` | `58.1` | `1.340` | `1.520` | `1.177` |

**Why Air-in-Run + Gas-in-Branch also wins on mixing & geometry:**
1. **Cross-flow jet penetration:** Entering from the `90°` branch with a small drilled orifice cap (`1/8"–1/4"`, see §4.3) creates a high-momentum cross-jet (`J = ρ_g v_g² / ρ_a v_a² ≈ 19–85`) that punches right across the `2.47"` core before both streams hit the `90°` elbow turbulence, preventing raw unmixed fuel streaks.
2. **Don't stick an un-nozzled `3/4"` pipe halfway across the tee:** If a `3/4"` (`1.05"` OD) gas pipe projects halfway across the `2.47"` bore from the branch, it blocks `~27%` of cross-sectional area and wastes half the Air-in-Run advantage (`52.9 → 51.3 cfm`). Keep the gas spud **flush to `1/4"` inside the tee wall**, or cap/drill a compact orifice spud aiming `45°`–`90°` across/downstream.
3. **Note on `4" → 2-1/2"` inlet adapter:** Connect the `4"` flex duct to the `2-1/2"` tee with a **tapered `4" × 2-1/2"` galvanized sheet-metal reducer cone** (sealed with foil/mastic tape or clamp) rather than a flat plate step-down to avoid an extra sharp-contraction loss.

### 4.3 Question 2 — Why an open `3/4"` pipe without an orifice at `11" wc` is unsafe/uncontrollable, and orifice drill sizing

Running `11" wc` propane directly into an open `3/4"` Sch 40 pipe (`0.824"` ID) without an orifice spud/cap creates two acute control problems (**Derived**, Olsen orifice eq. `K = 0.80`):

1. **Massive overshoot & hair-trigger valve sensitivity:** Wide open at `10" wc` effective drop, a bare `3/4"` pipe passes **`3,960,000 BTU/hr`** (`1/2"` Sch 40 passes `2,250,000 BTU/hr`). Throttling down to `200,000 BTU/hr` leaves only **`0.0255" wc`** tip pressure drop and `6.0 ft/s` gas velocity (`J = 0.16`, crossing only `0.47"` of the `2.47"` air bore!).
2. **Blower back-pressure feedback:** Inside the `2-1/2"` tee upstream of the elbow and `1-1/2"` bushing, blower static pressure is **`+0.55" to +1.10" wc`** — **`20× to 40×` larger** than the `0.026" wc` tip pressure of an open `3/4"` pipe! Every slight change in air damper position will violently swing gas flow, and closing the gas valve halfway risks air pushing back into the gas line if `P_tee` approaches low-fire valve outlet pressure.

**Fix:** Screw a **`3/4"` (or `1/2"`) pipe cap drilled with a precision center orifice** onto the gas tip (so `9"–10" wc` drops across the orifice itself, giving `v_jet ≈ 136 ft/s`, `J ≈ 85` at `200k BTU/hr`, completely decoupled from air-damper backpressure fluctuations), and use a downstream **needle/globe valve + `0–15" wc` gauge** for smooth throttling.

| Drill size | Dia (`in`) | `@ 10" wc ΔP` (`BTU/hr`) | `@ 9" wc ΔP` (`BTU/hr`) | `@ 5" wc ΔP` (throttled `50%`) | Notes |
|---|---|---|---|---|---|
| `#32` | `0.1160"` | `89,600` | `85,000` | `63,400` | Small twin-burner soft heat (`~180k` pair) |
| `1/8"` | `0.1250"` | `104,100` | `98,700` | `73,600` | Good low-medium kiln burner |
| `9/64"` | `0.1406"` | `131,700` | `124,900` | `93,100` | Medium twin-burner setup (`~260k` pair) |
| `5/32"` | `0.1563"` | `162,700` | `154,400` | `115,100` | Sweet spot for `~15–20 ft³` studio twin-burner kiln |
| `#18` | `0.1695"` | `191,400` | `181,500` | `135,300` | Matches Olsen three-chamber Eclipse TR-80 orifice |
| **`11/64"`** | `0.1719"` | **`196,800`** | `186,700` | `139,200` | **`200k BTU/hr` target** (`~400k` total on 2 burners, well inside `0.80" wc` stable blower zone) |
| `3/16"` | `0.1875"` | `234,100` | `222,100` | `165,600` | Near `0.80" wc` blower max for `1-1/2"` FNPT nozzle |
| `13/64"` | `0.2031"` | `274,700` | `260,600` | `194,300` | Dead-headed 2-burner blower limit (`~275–290k`) |
| `7/32"` | `0.2188"` | `318,800` | `302,500` | `225,500` | Only if throttled by gas valve (requires higher-SP blower at full fire) |

*(A `3/16"` or `13/64"` drilled brass/black-iron cap gives full blower-matched peak firing headroom while allowing smooth `40k–250k BTU/hr` throttling via the upstream needle/globe valve and `0–15" wc` gauge.)*

### 4.4 Question 3 — Press-fitting `3/4"` pipe into `1"` vs. a double-tapped `3/4"` fitting

**Do NOT attempt an unthreaded press-fit `3/4"` pipe into a `1"` pipe or `1"` NPT fitting (`Verified` ASME B36.10M / B1.20.1 clearances):**

- `3/4"` Sch 40 OD = **`1.050"`** (`±0.015"` ASTM A53 mill tolerance → `1.035"–1.065"`).
- `1"` Sch 40 pipe ID = **`1.049"`** (`±12.5%` wall + internal ERW weld seam → can be loose up to `1.082"` or require destructive hammering) — **not a reliable gas seal**.
- `1"` FNPT bushing minor thread diameter at hand-tight engagement = **`~1.144"`** (`0.094"` radial/diametric gap around a `3/4"` pipe!). An unthreaded press-fit inside an NPT fitting cannot seal fuel gas safely.

**Two clean, gas-tight ways to connect `3/4"` from your Fisher `R622` regulators:**
1. **Flush `90°` branch entry (simplest — uses the fittings already on the table):** Thread a standard **`1" × 3/4"` black iron hex bushing** into the existing `2-1/2" × 1"` bushing in the `90°` branch of the tee, screw in a **`3/4"` pipe plug/cap drilled to your orifice diameter** (or a `3/4" × 1/2"` bushing + `1/2"` drilled cap) on the inside end of a close `3/4"` nipple, and pipe `3/4"` NPT directly out to the valve/gauge/regulator.
2. **Double-tapped `2-1/2" × 3/4"` (or `1" × 3/4"`) bushing (if you need a lance reaching past the bushing):** A **double-tapped bushing** is threaded `3/4"` FNPT on **both** the outer inlet face and the inner face of the hex, letting you seal a `3/4"` feed nipple externally and screw a short `3/4"` lance + drilled cap orifice internally inside the mixing body with true tapered NPT seals on both sides.

### 4.5 Question 4 — `1/2"` supply line, replacing the `0–30 psi` regulator & flex hose

Per §3.2 above:
- **Replace the `0–30 psi` adjustable forge/torch regulator with a UL 144 listed `10 psig` first-stage regulator:**
  - Small `0–30 psi` adjustable pounds-to-pounds torch regulators lack internal overpressure relief, exhibit `~20%` full-flow droop ([combustion-and-masonry.md](file:///d:/gh/kilndesigner/docs/research/combustion-and-masonry.md) §2.8, RegO `597F`), can creep above `15–30+ psi` on lockup, and void the double-failure (`< 2 psig` downstream) UL safety certification of the palm-green Fisher `R622` second-stage regulators (`MCK-2141`).
  - Direct factory-matched first-stage partner: **Emerson / Fisher `Type R622H-BGJ` (`1/2" × 1/2"` FNPT, `8–12 psig`, factory `10 psig`, `2,100,000 BTU/hr`)** or **`R622H-DGJ` (`3/4" × 3/4"` FNPT, `2,400,000 BTU/hr`)**, or **RegO `LV4403TR9` (`F.POL × 1/2"` FNPT, `10 psig`, `2,500,000 BTU/hr`)** / **`LV4403TR96` (`F.POL × 3/4"` FNPT)**. All include integral relief, `3/4"` screened vents, and `#54` (`1/8"` NPT) gauge taps (**Verified / Excerpt**).
- **Capacity & flex hose:** `1/2"` Sch 40 steel at `10 psig` loses only **`0.17 psi` over `50 ft`** at `500,000 BTU/hr` total (`0.41 psi` at `800k BTU/hr`). Use **`1/2"` ID × `3–6 ft` UL 569 / CSA 8.3 braided stainless steel LP-gas hose (`350 psi` WP, `1/2"` MNPT ends)** with a **`1/2"` manual quarter-turn ball shutoff** ahead of each flex drop (`0.07 psi` drop at `500k BTU/hr`).

### 4.6 Two-stage build review: Stage 1 (`Skutt 1027`, `K-23` IFB, Cone 10 reduction) → Stage 2 (larger `K-23` rebuild)

With the user's confirmed targets — **Stage 1:** `Skutt 1027` decagonal shell (`K-23` IFB, Cone 10 reduction), **2 burners** off a **5-port `4"` plenum** with blast gates + blower intake metering, later rebuilt **Stage 2:** larger `K-23` IFB Cone 10 reduction kiln — five critical design interactions emerge (**Verified / Derived**):

#### 1. Stage 1 (`Skutt 1027`) vs. Stage 2 firing load & why orifices must be staged

From [electric-kiln-survey.md](file:///d:/gh/kilndesigner/docs/research/electric-kiln-survey.md) (`KM-1027`: 10-sided, `23.28"` mean ID × `27"` deep, `2.5"` brick = **`6.65 ft³`** true cylinder / `7.0 ft³` nominal; `KM-1027-3`: `22.26"` × `27"`, `3.0"` brick = **`6.08 ft³`** / `6.4 ft³` nominal) and [morgan-k-ifb-sheets.md](file:///d:/gh/kilndesigner/docs/research/morgan-k-ifb-sheets.md) (`K-23` `k ≈ 1.33 BTU·in/(hr·ft²·°F)` at `1350 °F` mean wall `T`):

- **First-principles thermal balance at `2350 °F` (`1288 °C`, Cone 10):** steady conduction through `22.4 ft²` mean area is `23,900 BTU/hr` (`2.5"` `K-23`) or `19,400 BTU/hr` (`3.0"` `K-23`). Accounting for `~61%` sensible exhaust enthalpy loss at `2350 °F` (`39%` available heat fraction) plus `~13,000 BTU/hr` ware/furniture/brick ramp (`~150 °F/hr` near peak), required peak fuel input is **`83,000–95,000 BTU/hr` total** (**`42,000–48,000 BTU/hr` per burner**).
- **Cross-check against published studio benchmarks:**
  - Ward Data Guide (`10,000–16,000 BTU/ft³/hr` for `9"` IFB, Cone 10, [gas.yaml](file:///d:/gh/kilndesigner/core/src/kilndesigner/data/gas.yaml)): `6.7 ft³` → **`67,000–107,000 BTU/hr` total** (`34k–54k/burner`).
  - Robinson's measured `28" × 32"` (`11.4 ft³`) electric-to-gas Cone 10 conversion ([combustion-and-masonry.md](file:///d:/gh/kilndesigner/docs/research/combustion-and-masonry.md) lines 417–420): `150,000 BTU/hr` total (`13,150 BTU/ft³/hr`), scaling to **`~90,000–100,000 BTU/hr` total** on a `1027`.
- **Orifice staging (swap two `\$3` drilled pipe caps when rebuilding larger):**
  - **Stage 1 (`Skutt 1027`, `~6.5–7 ft³`):** drill **`#42` / `3/32"` (`0.0938"`, `58.6k/burner` = `117k` total @ `10" wc`, `18.5k/burner` @ `1" wc`)** or **`#38` (`0.1015"`, `68.6k/burner` = `137k` total @ `10" wc`, `21.7k/burner` @ `1" wc`)**. Installing Stage-2 `3/16"` orifices (`468k` total) on a `7 ft³` kiln would overpower it **`4–5×`** and ruin low-fire control.
  - **Stage 2 (`20–35 ft³` `K-23` rebuild, `~240k–420k BTU/hr` total):** swap caps to **`5/32"` (`163k/burner` = `325k` total)** or **`11/64"` (`197k/burner` = `394k` total)** or **`3/16"` (`234k/burner` = `468k` total)**.
- **Exit flue check for Stage 1 (`Skutt 1027`):** Olsen's rules ([combustion-and-masonry.md](file:///d:/gh/kilndesigner/docs/research/combustion-and-masonry.md) line 409: `2.5 in²/ft³` or `1 in² per 7,000 BTU/hr`) give **`17–20 in²`** (`~4.5" × 4.5"` square or `5"` round exit flue, with a kiln-shelf slider damper).

#### 2. High-output pre-heat pilot + refractory burner block (quarl) eliminates commercial retention-nozzle cost

With the user's **high-output pre-heat pilot + refractory burner block (quarl)** handling both cold pre-heating/candling and continuous boundary-layer flame retention:

- **No commercial `Sticktite` retention nozzle is required** — and the **same `1-1/2"` burner mouth** serves **both Stage 1 (`Skutt 1027`) and Stage 2 (`20–35 ft³` rebuild)** without choking the `Dayton 1TDT8` blower at higher Stage-2 firing rates!
- **Why it works aerodynamically:** Pre-heating on the high-output pilot (`main premix burners OFF`) skips the `< 25,000 BTU/hr/burner` (`< 5 ft/s`) premix flashback zone entirely. Meanwhile, the hot refractory burner block + continuous pilot flame at the sudden expansion from the `1-1/2"` tip into the `~3"–3-1/2"` quarl throat provides a permanent `> 1400–1800 °F` thermal/recirculation anchor (`above propane's ~880–920 °F auto-ignition temperature`), preventing cold blow-off up to `40–55+ ft/s`.
- **Recommended tip & minimum main-burner turn-on floor (`Derived`, Air-in-RUN, `0.05" wc` kiln BP):** Thread a **`3"–4"` long `1-1/2"` Sch 40 black-iron or `304/316` stainless nipple (`1.610"` ID, `2.036 in²`)** into the `2" × 1-1/2"` black hex bushing (gives a clean, directed jet, `12%` higher exit speed than the bare `1.730"` female thread, and moves the hot tip `3"–4"` further ahead of upstream fittings):

| Main burner input (each) | Air (`cfm/B`, `λ`) | `1-1/2"` Sch 40 tip `v_exit` (`1.610"` ID) | Bare `1-1/2"` bushing `v_exit` (`1.730"` ID) | Blower `ΔP_air` (`1.610"` tip) | Orifice gauge `ΔP_gas` | Operating regime |
|---|---|---|---|---|---|---|
| `25,000 BTU/hr` | `4.6` (`1.15`) | `5.6 ft/s` *(borderline)* | `4.8 ft/s` *(too slow)* | `0.062" wc` | `1.33" wc` (`#38`) | **Below recommended main turn-on** (stay on pilot) |
| **`30,000 BTU/hr`** | **`5.5` (`1.15`)** | **`6.7 ft/s` (safe floor)** | `5.8 ft/s` *(borderline)* | **`0.067" wc`** | **`1.91" wc` (`#38`)** | **Minimum main-burner light-off (`1.610"` tip)** |
| **`35,000 BTU/hr`** | **`6.4` (`1.15`)** | **`7.8 ft/s` (safe)** | **`6.8 ft/s` (safe floor)** | **`0.072" wc`** | **`2.60" wc` (`#38`)** | **Minimum main-burner light-off (bare bushing)** |
| `45,000 BTU/hr` | `8.2` (`1.15`) | `10.0 ft/s` | `8.7 ft/s` | `0.087" wc` | `4.30" wc` (`#38`) | Stage 1 (`1027`) mid/high climb (`90k` pair) |
| `55,000 BTU/hr` | `8.0` (`0.92`) | `9.9 ft/s` | `8.6 ft/s` | `0.086" wc` | `6.43" wc` (`#38`) | **Stage 1 (`1027`) Cone 10 reduction (`110k` pair)** |
| `65,000 BTU/hr` | `11.9` (`1.15`) | `14.5 ft/s` | `12.6 ft/s` | `0.127" wc` | `8.97" wc` (`#38`) | Stage 1 (`1027`) peak reserve (`130k` pair) |
| `150,000 BTU/hr` | `27.4` (`1.15`) | `33.5 ft/s` | `29.0 ft/s` | `0.460" wc` | `5.81" wc` (`11/64"`) | Stage 2 rebuild high oxidation (`300k` pair) |
| `200,000 BTU/hr` | `29.2` (`0.92`) | `36.0 ft/s` | `31.2 ft/s` | `0.524" wc` | `7.30" wc` (`3/16"`) | **Stage 2 rebuild Cone 10 reduction (`400k` pair)** |
| `230,000 BTU/hr` | `33.6` (`0.92`) | `41.4 ft/s` | `35.9 ft/s` | `0.676" wc` | `9.65" wc` (`3/16"`) | **Stage 2 rebuild heavy reduction (`460k` pair, right inside `0.80"` stable curve!)** |

- **Three practical pilot + burner-block rules:**
  1. **Smooth pilot-to-main handoff on the small `1027`:** Keep each main premix burner at or above **`2.0–2.6" wc` gas pressure on a `#38` orifice (`30k–35k BTU/hr`)** whenever lit. If jumping from pilots-only directly to *both* main burners (`60k–70k BTU/hr` total) feels too fast around `500–900 °F`, light **one** main burner at `30k–35k BTU/hr` first (alternating sides every `30–45 min` if desired) before lighting the second burner above `900–1100 °F`.
  2. **Pilot secondary-air pocket in the burner block:** Per Ward's `MB` power-burner port rules ([kiln-hardware.md](file:///d:/gh/kilndesigner/docs/research/kiln-hardware.md) §1.1, §1.4), set both the `1-1/2"` main tip (`1.90"` OD) and the pilot tip **`1/2"–1"` back from the outer face** of a `~3"–3-1/2"` ID `K-26`/hard-brick burner block port (or provide a small stepped pilot pocket open to outside air). Without an external secondary-air gap at the block entry, heavy Cone 10 chamber reduction (`λ ≈ 0.90` + positive chamber pressure) or the `30–40 ft/s` main jet can starve or blow out the pilot ("dancing pilots").
  3. **Gas-train takeoff & safety interlock:** Tee the pilot supply **upstream** of the main burner metering valves and **upstream** of any blower-interlocked main solenoid (`ASCO 8214G030`), ideally through a **Baso (`H15`/`H19`/`H91`) thermocouple pilot safety valve** (e.g., Ward's pilot safety assembly), so pilots run cleanly during blower-off pre-heat while the main burners remain locked out unless the blower air switch proves air pressure. *(Note: Eclipse `Sticktite` `#3619`/`#3620-2` remains an optional fallback only if firing without a continuous pilot/quarl.)*

#### 3. Open Air-Over motor cooling warning on the `Dayton 1TDT8` (5 plenum ports, blast gates & intake damper)

- **Critical datasheet constraint:** The `Dayton 1TDT8` uses an **Open Air-Over `1/5 HP` PSC motor** (`104 °F / 40 °C` max ambient, thermal-overload protected) that **depends on airflow moving through the housing to cool its windings** (**Verified / Excerpt**).
- On Stage 1 (`Skutt 1027`), both burners combined draw only **`6 CFM` (candle) to `24 CFM` (peak)** — **`1% to 4%`** of the blower's `549 CFM` (Low) / `797 CFM` (High) free-air flow!
- **Do NOT close the 3 unused blast gates AND choke the blower intake down to `15–20 CFM`:** starving an open air-over motor by `> 95%` for a 10-hour firing risks **tripping the motor's automatic thermal cutout mid-reduction** (and puts the forward-curved wheel deep in its `1 Hz` left-of-peak surge zone).
- **Recommended 5-port blast-gate operating procedure:**
  1. Switch the `1TDT8` to **LOW speed (`970 RPM`, `2.2 A`)** for Stage 1 (`High` for Stage 2).
  2. Leave the **blower intake open** (or at most lightly trimmed `≤ 30–40%` so motor amps stay well below `2.2 A` while plenty of cooling air crosses the motor).
  3. **Crack open 1 or 2 of the 3 unused `4"` plenum blast gates as clean-air cooling/bleed dumps** (aimed away from the kiln/floor dust) so the blower moves **`~250–350 CFM` continuously**. This keeps the motor cool, holds the plenum at a rock-steady `0.25"–0.50" wc` right-of-peak pressure, and makes your 2 active burner gates adjust smoothly instead of jumping wildly on the first `1/8"` of travel. *(Tip: slipping a `1"`–`1-1/4"` restrictor washer inside each active `4" → 2-1/2"` reducer during Stage 1 gives `4×` finer blast-gate resolution at `3–12 CFM`!)*

#### 4. `K-23` IFB survival in Cone 10 reduction (`2350 °F` / `1288 °C`)

From Morgan Thermal Ceramics datasheets `[K1]`–`[K3]` ([morgan-k-ifb-sheets.md](file:///d:/gh/kilndesigner/docs/research/morgan-k-ifb-sheets.md) §2, §6, §8):
- `K-23` is low-iron (`0.3% Fe₂O₃`, anorthite body), so carbon-monoxide iron-spot disintegration in reduction is low, **but** `[K1]`/`[K2]` state a **`2300 °F` (`1260 °C`) continuous hot-face use limit** (`[K3]` prints a `2400 °F` / `1315 °C` classification, tested for 24-h shrinkage at `2250 °F`).
- Cone 10 reduction (`2345–2381 °F` chamber; **`2450–2600 °F` inside the burner ports and flame-impingement target wall**) sits **at or above `K-23`'s softening/shrinkage threshold**.
- **Practical protection:** Line the **two burner port blocks and the tangential target/bag-wall impact bricks** (where your sketched jets strike the inner bend) with **`K-26` IFB (`2600 °F` / `1427 °C` rated)** or **hard super-duty firebrick** (also keeps pooled flux/ash off `K-23`), and brush a thin zirconia/alumina kiln-wash or ITC-100HT protective coat on the `2.5"` Skutt `K-23` crown/ring joints. When you rebuild larger (Stage 2), consider `4.5"` `K-26` hot-face (or `K-25`/`K-26` firebox + `K-23` upper walls/backup fiber) for multi-decade Cone 10 reduction life.

#### 5. Propane tank vaporization check (`Stage 1` vs. `Stage 2`)

From [gas.yaml](file:///d:/gh/kilndesigner/core/src/kilndesigner/data/gas.yaml) lines 59–91 and [combustion-and-masonry.md](file:///d:/gh/kilndesigner/docs/research/combustion-and-masonry.md) §2.1–§2.6:
- **Stage 1 (`Skutt 1027`, `~90k–120k BTU/hr` peak):** One `100 lb` cylinder at `25%` fill (`40–60 °F`) only vaporizes `61.5k–79.7k BTU/hr` and will frost/droop near Cone 10. **Manifold two `100 lb` cylinders in parallel** (`~123k–160k BTU/hr` at `25%` fill; `250k+` at `50%` fill) or use a **`120 gal` ASME tank** (`248k BTU/hr` at `1/3` fill @ `40 °F`).
- **Stage 2 (`20–35 ft³` rebuild, `~250k–400k BTU/hr` peak):** Needs a **`250 gal` ASME tank** (`485k BTU/hr` at `1/3` fill @ `40 °F`, matching Ward's `20–40 ft³` soft-brick rule) or `3–4` manifolded `100 lb` cylinders kept `≥ 50%` full above `50 °F`.

---

## 5. Technical References & Parts Sourcing Directory

### 5.1 Primary engineering, code & ceramic-kiln literature

1. **Emerson / Fisher `R600` & `HSRL` LP-Gas Regulators:**
   - *Instruction Manual `MCK-2141` (`D450193T012`)* — covers `Type R622` (palm-green 2nd stage, `10 psig` normal max inlet, `9–13" wc` outlet) and `Type R622H` (red 1st stage, `250 psig` max inlet, `8–12 psig` / `10 psig` nominal outlet, `< 2 psig` double-failure protection when paired). Product page & bulletins (`Bulletin LP-12` / `D450038T012` for `R622H`, `D450039T012` for `R622`): <https://www.emerson.com/en-us/catalog/fisher-r622h> and <https://www.emerson.com/en-us/catalog/fisher-r622> (**Verified / Excerpt**).
2. **RegO First-Stage & Pounds-to-Pounds Regulators:**
   - RegO *LP-Gas & Anhydrous Ammonia Equipment Catalog L-500 / L-102*, `LV4403TR` Series First-Stage (`10 psig`, `2,500,000 BTU/hr`): <https://www.regoproducts.com/>; `597F` droop data sheet (`252-RE597F.pdf` in [combustion-and-masonry.md](file:///d:/gh/kilndesigner/docs/research/combustion-and-masonry.md) `[S89]`).
3. **Honeywell / Eclipse Open Burner Nozzles & Forced-Air Burners:**
   - *Eclipse Bulletin 440 — "Sticktite" (ST) Open Burner Nozzles* (`ST 204-18` `1"` Cat. `#3612`, `0.309 in²`; `ST 206-36` `1-1/2"` Cat. `#3619`, `1.069 in²`; `ST 208-42` `2"` Cat. `#3620-1`, `1.443 in²`; `ST 208-46` `2"` Cat. `#3620-2`, `1.713 in²`): <https://thermal.honeywell.com/> (mirror PDFs via Kromschröder / Kempston Controls / Marshall W. Nelson) (**Excerpt**).
   - *Eclipse RatioMatic Packaged Burners* (`Datasheet 110`): <https://thermal.honeywell.com/>.
4. **Dayton `1TDT8` / Zoro `G2089263` OEM Blower:**
   - Grainger / Zoro listing (`1TDT8`, `1/5 HP`, `1360/970 RPM`, Open Air-Over PSC, `1.375"` max SP, `797/549` to `500/392 CFM` @ `0.0–0.8" SP`): <https://www.zoro.com/dayton-rectangular-oem-blower-1360970-rpm-1-phase-direct-drive-steel-2-speed-1tdt8/i/G2089263/> and <https://www.grainger.com/product/DAYTON-OEM-Blower-1TDT8> (**Verified / Excerpt**).
5. **Morgan Thermal Ceramics `K-Series` Insulating Firebrick (`K-23`, `K-25`, `K-26`):**
   - Datasheet `BR.02` (`1 Jan 2025`, full transcription in [morgan-k-ifb-sheets.md](file:///d:/gh/kilndesigner/docs/research/morgan-k-ifb-sheets.md)): <https://www.morganthermalceramics.com/media/0wobjak3/k-ifb-series_eng.pdf> (**Verified**).
6. **Ceramic Kiln Burner Sizing, Ports, Draft & Electric-to-Gas Conversions:**
   - **Ward Burner Systems** (*Data Guide*, *Venturi vs. Power Burners*, *MB Power Burners*, *Electric-to-Gas Conversion*): <https://www.wardburner.com/> (transcribed in [combustion-and-masonry.md](file:///d:/gh/kilndesigner/docs/research/combustion-and-masonry.md) §2–§4 and [kiln-hardware.md](file:///d:/gh/kilndesigner/docs/research/kiln-hardware.md) §1).
   - **Fred Olsen**, *The Kiln Book*, 4th ed. (pp. 78–81, 171–174, 215–236: orifice equation `Q = 1658.5 · K · A · √(ΔP/SG)`, BTU/ft³ rules, forced-draft flue sizing — verified in [burner-inputs.md](file:///d:/gh/kilndesigner/docs/research/burner-inputs.md)).
   - **Vince Pitelka** (*Kiln Construction & Operation Handouts*, Tennessee Tech / Appalachian Center for Craft — ports, bag walls, spy holes in [kiln-hardware.md](file:///d:/gh/kilndesigner/docs/research/kiln-hardware.md)): <https://www.vincepitelka.com/handoutsinformation/>.
   - **Pine Ridge Burner Co.** (`LP/NG` forced-air ribbon/kiln package burners & flame-retention manifolds): <https://pineridgeburner.com/>.
7. **Fluid Resistance & Fuel-Gas Codes:**
   - **NFPA 54** (*National Fuel Gas Code*, `11" wc` & `10 psig` propane pipe sizing, appliance connector & manual shutoff rules) and **UL 569 / CSA 8.3** (*Pigtails and Flexible Hose Connectors for LP-Gas*).
   - **Crane Co.**, *Technical Paper No. 410 (Flow of Fluids Through Valves, Fittings, and Pipe)* & **I. E. Idelchik** (*Handbook of Hydraulic Resistance*, 1966, AEC-tr-6630: <https://ntrl.ntis.gov/NTRL/dashboard/searchResults/titleDetail/AECTR6630.xhtml>), evaluated via `fluids 1.3.1` ([fittings-and-kiln-convection.md](file:///d:/gh/kilndesigner/docs/research/fittings-and-kiln-convection.md)).

### 5.2 Exact part numbers & reputable US suppliers for this build

| Subsystem | Exact part / specification | Recommended model / part numbers | Where to buy (US distributors) |
|---|---|---|---|
| **1st-Stage `10 psig` Regulator** *(replaces `0–30 psi` adjustable)* | UL 144 listed `10 psig` 1st-stage LP regulator (`2.1M–2.5M BTU/hr`, integral relief, `#54` gauge taps) | **Fisher `R622H-BGJ`** (`1/2" × 1/2"` FNPT) or **`R622H-DGJ`** (`3/4" × 3/4"` FNPT); or **RegO `LV4403TR9`** (`F.POL × 1/2"` FNPT) | **JME Sales** (`jmesales.com`), **Ray Murray Inc.** (`raymurray.com`), **Gas Equipment Co.** (`gasequipment.com`), **Propane Warehouse** (`propanewarehouse.com`) |
| **High-Pressure Flex Drops** *(header → `R622` inlets)* | **`1/2"` ID × `36"`–`60"` UL 569 / CSA 8.3** stainless-braided LP-gas hose (`350 psi` WP, `1/2"` MNPT ends) + `1/2"` UL-listed gas ball shutoff | Custom/stock **Fairview**, **Marshall Excelsior (MEC)**, or **Parker `7132`** `1/2"` ID SS-braided UL 569 LP assembly | **JME Sales**, **Propane Warehouse**, **Teeco Products** (`teecoproducts.com`), local LP bulk plant / **Ray Murray** dealer |
| **Nozzle Tip** *(with pilot + burner block; `Sticktite` optional only without pilot)* | **`1-1/2"` × `3"–4"` Sch 40 black steel or `304/316` SS nipple** (`1.610"` ID) threaded into your `2" × 1-1/2"` black hex bushing *(serves both Stage 1 & Stage 2!)* | **304/316 SS** or **black Sch 40** `1-1/2"` nipple *(optional fallback if firing without pilot/quarl: **Eclipse `Sticktite` `#3619` / `#3620-2`**)* | **McMaster-Carr** (`mcmaster.com`), **SupplyHouse** (`supplyhouse.com`), **Zoro** *(Sticktite: **Marshall W. Nelson**, **Ward Burner Systems**)* |
| **Black-Iron Hot-End & Gas Bushings** *(replaces hot galv.)* | Class 150 **black malleable iron** `2-1/2"` elbow, `2-1/2" × 2"` reducer, nipples, `1" × 3/4"` hex bushing (or double-tapped tank bushing) | Standard Anvil/Ward Class 150 black malleable; double-tapped (`2" × 3/4"` if needed): **R.W. Beckett `#14578`**, **Anvil/Ward `2XE.BTB`**, **Morrison Bros `184---0300 1B`** | **SupplyHouse** (`supplyhouse.com`), **McMaster-Carr** (`mcmaster.com`), **Zoro** / **Grainger** |
| **Interchangeable Gas Orifices & Metering** | `3/4"` (or `1/2"`) black-iron or brass pipe cap drilled on center (`#42` / `#38` for `1027`; `5/32"` / `11/64"` / `3/16"` for Stage 2) + `3/4"` globe/needle valve | Blank/drilled brass spuds & caps; fine-metering brass globe/needle valves | **Ward Burner Systems** (custom-drilled LP orifices & needle valves), **McMaster-Carr** |
| **Low-Pressure Gas & Air Gauges** | `0–15" wc` capsule dial gauge (after each gas metering valve) + `0–3" wc` liquid inclined manometer (plenum / burner air balance) | Gas: **Winters `PLP` Series `0–15" wc`** (`1/4"` NPT); Air: **Dwyer `Mark II Model 25`** (`0–3" wc` inclined manometer) | **SupplyHouse**, **DwyerOmega** (`dwyeromega.com`), **Zoro** / **Grainger** |
| **Tier-2 Blower-Loss Safety Interlock** | Differential air-proving switch (`0.05–12" wc`) wired in series with UL 429 normally-closed fuel-gas solenoid shutoff valve | Air switch: **Cleveland Controls `AFS-222-112`** (or **Dwyer `ADPS-08-2-N`**); Solenoid (`11" wc` `3/4"` side, `0–5 psi` MOPD): **ASCO `8214G030` (`120V`)** *(or `0–25 psi` **ASCO `8215`** if placed on `10 psig` `1/2"` header)* | **SupplyHouse** (`AFS-222-112`), **Lesman** / **Valin** / **Combustion Depot** / **Grainger** (`ASCO 8214G030`), or **Ward Burner Systems** safety solenoid kit |
| **Port / Target Brick Upgrade** | `2600 °F` IFB or Super-Duty dense brick for the two burner ports & flame-impingement target bricks inside the `K-23` shell | **Morgan `K-26` IFB** (`9 × 4.5 × 2.5"` or `3"`) or **HarbisonWalker Super-Duty** hard brick | **Clay-King** (`clay-king.com`), **Axner** (`axner.com`), **The Ceramic Shop**, local refractory distributor (**HarbisonWalker** / **Distribution International**) |
