# Cast Burner Ports — v4.3 Mold Kits (Main `3+3` & Ransome `P8SSC` Pilot)

Reference note for the parametric OpenCASCADE mold generator in
[burner_molds.py](../../core/src/kilndesigner/resolved/burner_molds.py) (tests:
[test_burner_molds.py](../../core/tests/resolved/test_burner_molds.py)). Zero binary STL/STEP/ZIP
files are checked into git; `export_burner_mold_kit()` generates all print files on demand.

Related notes: [castables.md](castables.md), [studio-castables.md](studio-castables.md),
[burner-inputs.md](burner-inputs.md).

---

## 1. Refractory Casting Method (`HWI Mizzou Castable Plus`)

- **Material:** `HWI Mizzou Castable Plus` (dense high-alumina castable refractory, `140 lb/ft³`
  fired basis used in the v4.3 pour-batch table).
- **Water addition (1 g digital scale, HWI ±3% tolerance):**
  - Vibration placement: `8.6 wt%` water.
  - Hand-rodding placement: `9.0 wt%` water.
- **Pilot block net batch (derived from solid volume `67.56 in³`):**
  - `1.00×` net: `5.47 lb` (`2483 g`) dry | `214 g` water (`8.6%` vib) | `223 g` water (`9.0%` hand).
  - `1.10×` batch (`+10%`): `6.02 lb` (`2731 g`) dry | `235 g` water (`8.6%` vib) | `246 g` water (`9.0%` hand).
- **Draft & release:** Positive taper on outer mold cavities (`0.45 mm` upper plug draft,
  `0.35 mm` lower shoulder draft), paste wax / mold release on all castable-contact faces and
  steel rods, and dry-face O-ring seals to keep wet slurry away from hardware bores.

---

## 2. Main `3+3` Splitterless Ribbon Burner Port (`1-1/2"` Sch 40 Socket)

- **Block envelope:** `7.00"` (`177.80 mm`) long × `2.50"` (`63.50 mm`) upper face × `5.50"`
  (`139.70 mm`) total depth (`2.50"` upper plug + `3.00"` lower shoulder), with a `0.20"`
  (`5.08 mm`) raised top curb and dual chamfered nozzle troughs.
- **Inlet socket:** Tapered `1-1/2"` Sch 40 pipe receiver (`R = 27.60 mm` bottom to `27.10 mm` at
  `Z = -4.60"` / `-116.84 mm`), entering a curved plenum dome rising to `Z_CEIL = -2.25"`
  (`-57.15 mm`).
- **Splitterless `3+3` outlet layout:** `6 × Ø3/8"` (`9.525 mm`) smooth waxed steel rods arranged
  symmetrically as two banks of three (`0.85"` pitch within each bank, `1.80"` central gap,
  `Y = 0.780"` / `19.812 mm`) — no internal refractory splitter vane required.
- **Core options (both included):**
  - **`P2` reusable 3-piece V-keystone compression core** (`p2_center_keystone`, `p2_wing_left`,
    `p2_wing_right`, plus `socket_collar_sleeve`): `4.2°` keystone wedge angle, trapezoidal
    anti-shear keys, and full-throat `Ø50.2 mm` (`R = 25.10 mm`) cylindrical compression collar.
  - **`P1` optional sacrificial hollow dome** (`p1_sacrificial_hollow_dome`): `1.85 mm` thin-wall
    peel cup with `1.80 mm` roof and reinforced bosses around all six dowel cups.

---

## 3. Zero-Gap Ransome `P8SSC` Piggyback Pilot Port

- **Kiln ring geometry:** Fits a 10-brick (`36°` turn, `9.00"` outer face × `2.50"` IFB thickness,
  inner apothem `288.28 mm`) kiln ring directly between two `7.00" × 2.50"` rectangular main
  burner blocks.
- **Zero-gap floor polygon:** `7.67"` (`194.7 mm`, `X = ±97.35 mm`) corner-filling span with
  `0.10–0.15 mm` hairline contact clearance against both adjacent main blocks, all three wall
  facets, and the inner `2.5"` floor IFBs.
- **Burner interface:** External Ward Burner / Ransome `P8SSC` piggyback pilot (`4–6 psi`
  propane, `1/4"` copper supply line), mounted `1/2"–3/4"` below the `3.40" × 1.90"`
  (`±43.18 × ±24.13 mm`) flared secondary-air bell (`pilot_bell_core`, 1-piece zero-undercut,
  loaded strictly in axial Z-layer compression).
- **Dual opposing cross-ignition + center outlets:**
  - **Side cross-ignition ports (`2 × Ø5/8"` / `15.875 mm` steel rods, `69.3%` combined flow =
    `34.65%` each):** Yaw `10.96°` inward from `±X`, elevation `35.28°` above floor (`54.72°` from
    vertical), aimed to intersect `Z = +1.36"` (`+34.5 mm`) directly over Main Burner Port #1.
  - **Middle vertical ports (`2 × Ø3/8"` / `9.525 mm` reused steel rods, `30.7%` combined flow):**
    Straight vertical (`0.0°`) at `(±13.50, 33.50 mm)`.

---

## 4. Reusable Steel Clamping, Extraction & Rod BOM

| Item | Main `3+3` Kit | Pilot `P8SSC` Kit | Notes |
|---|---|---|---|
| Extraction bridge | `1 × 6.5"` (`165 mm`) shallow Unistrut (`1-5/8" × 13/16"`) | Reused from Main | Slotted steel channel spans mold pedestal |
| Vertical tie-rods | `2 × 1/4"-20 × 7.5"` threaded rods | Reused from Main | Seat in `42°` outer kinematic V-grooves |
| Horizontal clamp bolts | `4 × 1/4"-20 × 5"` bolts + washers | Reused from Main | Compress flat outer backs (`0` floating bores) |
| Core tension stud | `1 × 1/4"-20` hex bolt/stud + jack nuts | `1 × 1/4"-20` stud (longer) | Keeps all FDM core layers in axial compression |
| Port-forming steel rods | `6 ×` waxed smooth `Ø3/8"` rods | `2 × Ø5/8"` + `2 × Ø3/8"` (reused) | Smooth cold-rolled or stainless, paste-waxed |
| Dry-face O-ring seals | `6 × #113` (`9/16"` ID × `3/32"` CS) | `2 × #113` (`Ø3/8"`) + `2 × #114` (`Ø5/8"`) | Seat in `42.5°` dry-face conical baseplate glands |
| Compact `180 mm` seam bolts | `6 × 1/4"-20 × 2"` bolts + nuts | `6 × 1/4"-20 × 2"` bolts + nuts | Join `L`/`R` halves in `42°`-gabled dry pockets |

---

## 5. Flame-Jet Verticality & `L/D` Check

- **Main `3+3` nozzle target:** Flame-jet verticality tolerance **`≤ ±2°`** requires straight
  parallel bore guidance through the baseplate and plenum cup (`L/D ≥ 3.3`).
- **Actual nozzle bore `L/D`:**
  - Main `3+3` (`Ø3/8"` = `9.525 mm`, `Z_CEIL = -57.15 mm` to `Z_TOP = 0.0 mm`):
    `L/D = 57.15 / 9.525 = 6.00` (or `6.53` including the `5.08 mm` raised curb) — well above `3.3`.
  - Pilot middle vertical ports (`Ø3/8"`, `Z_CEIL = -26.00 mm`): `L/D = 2.73` (short cross-ignition
    plenum roof).
  - Pilot angled side ports (`Ø5/8"` = `15.875 mm`, slant path `26.0 / sin(35.28°) = 45.0 mm`):
    `L/D = 2.84` (aimed cross-ignition jets; exact rod angle held by dual-point baseplate + bell
    cup guidance).

---

## 6. Universal Desktop Printer Compatibility (`SUPPORTS = OFF`)

Every reusable STL is engineered for support-free printing on consumer FDM machines from
`180 × 180 mm` minis up to `256+ mm` enclosures:

- **Self-supporting internal geometry:** `41.5°–43.2°` internal dowel cups, teardrop cross-bores,
  and plenum dome throat (`slope = 0.94`, `43.2°` from vertical).
- **Zero floating overhangs on outer faces:** `42°` sharp-apex kinematic V-grooves replace round
  tie-rod flutes; washer counterbores removed from bed faces; dry-side `42°`-gabled wrench pockets
  enclose split-seam nuts on the `compact_180mm` halves.
- **Seals & first layer:** `42.5°` dry-face `#113` O-ring glands and `0.60 mm × 42°`
  elephant's-foot base chamfers on outer `Z = 0` perimeters.
- **Recommended slicer settings:** `SUPPORTS = OFF`, `0.20 mm` layer height (`0.4 mm` nozzle) or
  `0.24–0.28 mm` (`0.6 mm` nozzle), `5` wall loops, `5` bottom / `6` top shells (enable ironing on
  baseplates), `25–30%` Gyroid or Cubic infill, PETG recommended (PLA+ works for 2–4 pours).

| Edition | Bed Compatibility | Max Part Footprint (X × Y) | Main Parts | Pilot Parts |
|---|---|---|---|---|
| `standard` | `210×250` Prusa MK3/MK4, `220×220` Ender-3/Kobra/Neptune, `256×256` Bambu X1/P1/A1 | `199.0 × 157.7 mm` (Main) / `201.6 × 157.7 mm` (Pilot) | `8` STLs | `4` STLs |
| `compact_180mm` | `180×180` Bambu A1 mini, Prusa MINI+, `200×200` RepRap i3, clipped glass beds | `157.7 × 132.0 mm` (`≥ 22 mm` margin on `180×180`) | `11` STLs | `7` STLs |
