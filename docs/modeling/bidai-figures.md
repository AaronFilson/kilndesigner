# Kyoto Bidai climbing kiln (1962) — Geometry & Provenance Ledger

## Primary Sources
- **Olsen, *The Kiln Book*, 4th ed.:**
  - **pp. 94–96, Figs. 4-36 to 4-43:** Plan, longitudinal side elevation, chamber 1 inlet piers (`Fig. 4-37`), staggered front-to-back wedged tatami barrel vaults (`Figs. 4-38..4-40`), matching `20 in` doorways drawn on both left and right walls in `Fig. 4-36` (`bidai#182`) with finished tall round-headed doorways photographed on the left wall looking uphill (`Fig. 4-41`), and in-progress radial header firebox construction photos (`Figs. 4-42, 4-43`). (Note: `Figs. 4-45, 4-46` on p.97 show the separate Kawaii kiln with side-domed roofs; Bidai's chambers are front-to-back arches, not side-domed.)
  - **pp. 200–201, Figs. 8-5 to 8-7:** Semicircular-front firebox elevation, plan, and radial header wall (`FIREBOX WALL 9½–10" thick`, `AIR` 18 in, `5 in` lintel, `STOKING` 14 in, `ASH PIT 14"`, `20"` retaining wall, `40"` wall before arching over with handmade tatami-mat bricks, sloped shaped ground to `42"` chamber 1 floor, fanned fireclay grate bars, `6 FLUES`, and `Middle 3 deflect the flames`).
- **Blind-confirmed design2 ledger:** `examples/design2/bidai.yaml` (`ingest.py bidai`).

## Reconciled Brick Closure (19 ft 5 in = 233.0 in Exact)
| Station along draft (`y`) | Length (in) | Cumulative `y` (in) | Basis |
|---|---|---|---|
| D-plan firebox (`r_in = 36.5"`, `9.5"` header wall -> `r_out = 46.0"`) | `46.0` | `46.0` | `Fig. 4-36` printed `46"` + `Fig. 8-7` printed `9½–10"` flush with `9.5"` chamber side walls |
| Partition `wall-fb-1` (6 flues + 3 pointed diffuser piers) | `12.0` | `58.0` | Common partition closure in `19' 5"` |
| Chamber 1 | `42.0` | `100.0` | `Fig. 4-36` printed `42"` |
| Partition `wall-1-2` (6 transfer flues `7 × 12"`) | `12.0` | `112.0` | Common partition closure in `19' 5"` |
| Chamber 2 | `46.0` | `158.0` | `Fig. 4-36` printed `46"` |
| Partition `wall-2-3` (6 transfer flues `6.5 × 12"`) | `12.0` | `170.0` | Common partition closure in `19' 5"` |
| Chamber 3 | `36.0` | `206.0` | `Fig. 4-36` printed `36"` |
| Exit partition `wall-3-c` (`12"` back-block + 6 exit flues) | `9.0` | `215.0` | Scaled `8.5–9"` exit partition in `18"` zone |
| 6-flue rear chimney channel (`6 × 9.0"` flues + `5 × 3.8"` webs = `73.0"`) | `9.0` | `224.0` | `Fig. 4-36` printed `9"` flue & `73"` width |
| Chimney back wall (`41"` high to `9"` horizontal outlet slot) | `9.0` | **`233.0`** | **Exact match to `Fig. 4-36` `19' 5"` (`233"`) + printed `9"` wall** |

## Vertical Datum Closure (0.0% Error Against Printed Verticals)
- `z = 0 in`: Ash-pit floor / `FOUNDATION`.
- `z = 18..23 in`: `5 in` firebox lintel separating `AIR` (`0..18"`) and `STOKING` (`23..37"`).
- `z = 20 in`: Retaining wall top carrying fanned fireclay grate bars.
- `z = 42 in`: Chamber 1 floor (`printed`).
- `z = 46 in`: Chamber 2 floor (`73" - 12" - 15"`; documents `Fig. 4-36` vertical closure `step-1-2`).
- `z = 60 in`: Completed enclosed firebox (`dogi`) inside tatami-brick dome crown (`3 × 4"` piers to `54"` + `6"` radial collar per `Figs. 8-5, 4-43` & p.200).
- `z = 61 in`: Chamber 3 floor (`73" chimney base - 12" back-block`, inside vault crown `61 + 59 = 120"`, closed gable side walls & overcoat rising to `126"` extrados).
- `z = 73 in`: Chimney base (`printed`).
- `z = 114 in`: Chimney back wall top / horizontal rear outlet sill (`73 + 41`).
- `z = 123 in`: Top of `9 in` horizontal rear outlet slot under cover cap slab (`73 + 41 + 9 = 123"` `printed`).

## Complete Schedule of Built Ports, Spy Holes & Brick Patterns
1. **Coursed radial-header D-plan firebox wall (`10` courses, `9.5"` thick, `Figs. 4-42, 4-43, 8-6`)**: separated `AIR` (`13 × 18"`) + `5"` lintel + arched `STOKING` (`13 × 14"`), enclosed staggered tatami-brick dome + overcoat, and **8 fanned fireclay grate bars** either side of `8.5"` central strip.
2. **18 internal & 6 exit flues (`24` total)** + **3 pointed flame-diffusing pier noses** on `wall-fb-1`.
3. **6 round-headed doorways (3 left + 3 right per `Fig. 4-36` & `Fig. 4-41`, `20 × 44"` at `3.5"` jamb setback)** with `11`-voussoir radial `4.5"` brick arch rings and coursed removable door bricking (`0` low door peeps — firing observation is through the high side-wall spyholes).
4. **6 upper side-wall `SPYHOLE`s (`ø6"`, `50 / 56 / 50"` sills above chamber floors)** cut high under the vault back flank through both left and right walls (`Fig. 4-36` top image printed `56"` in Chamber 2 + `Fig. 4-41` upper side-wall round holes).
5. **6 `aizashiguchi` side stoke holes (`ø5"`, `15"` up, behind the doorways at `30"`)** + **6 brick-seated fireclay plugs**.
6. **12 radial vault `VAPOR HOLES` (`ø3"`, 4 across each chamber vault back flank at `0.80 / 0.85 / 0.83`)** cut radially through both staggered `6"` tatami chamber vault bricks (`Fig. 4-40`) and `3"` overcoat (`p. 95` sticks fired out).
7. **5 coursed rear chimney brick webs** dividing `73"` width into **6 square `9 × 9"` flues**, top cover cap slab, ware shelves & posts, and 3 angle-iron buckstay portal frames.
