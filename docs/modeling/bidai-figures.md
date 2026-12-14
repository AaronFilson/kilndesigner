# Kyoto Bidai climbing kiln (1962) — Geometry & Provenance Ledger

## Primary Sources
- **Olsen, *The Kiln Book*, 4th ed.:**
  - **pp. 94–97, Figs. 4-36 to 4-45:** Plan, longitudinal side elevation, chamber 1 inlet piers (`Fig. 4-37`), round-headed door photo (`Fig. 4-41`), in-progress unclosed firebox photos revealing the inlet piers (`Figs. 4-42, 4-43`), completed enclosed `5 ft` firebox (`dogi`) dome photo with small arched `STOKING` mouth (`Fig. 4-45`), 6 in tatami arches + 3 in clay-straw-earth overcoat, offset arch peaks, `AIZASHIGUCHI` 15 in up, `SPYHOLE` / `VAPOR HOLES` across the back vault flanks, and rear 6-flue channel chimney (`123 in` = `73 + 41 + 9 in`).
  - **pp. 200–201, Fig. 8-7:** Semicircular-front firebox plan & section (`AIR` 18 in, `5 in` lintel, `STOKING` 14 in, `ASH PIT 14"`, `20"` retaining wall, `40"` wall to arch springing, sloped shaped ground to `42"` chamber 1 floor, fanned fireclay grate bars, `6 FLUES`).
- **Blind-confirmed design2 ledger:** `examples/design2/bidai.yaml` (`ingest.py bidai`).

## Reconciled Brick Closure (19 ft 5 in = 233.0 in Exact)
| Station along draft (`y`) | Length (in) | Cumulative `y` (in) | Basis |
|---|---|---|---|
| D-plan firebox outer nose to `wall-fb-1` | `46.0` | `46.0` | Fig. 4-36 printed `46"` (`6"` nose wall + `40"` inside matching Fig. 8-7 `14" + 26"`) |
| Partition `wall-fb-1` (6 flues + 3 pointed diffuser piers) | `12.0` | `58.0` | Scaled common partition |
| Chamber 1 | `42.0` | `100.0` | Fig. 4-36 printed `42"` |
| Partition `wall-1-2` (6 transfer flues `7 × 12"`) | `12.0` | `112.0` | Scaled common partition |
| Chamber 2 | `46.0` | `158.0` | Fig. 4-36 printed `46"` |
| Partition `wall-2-3` (6 transfer flues `6.5 × 12"`) | `12.0` | `170.0` | Scaled common partition |
| Chamber 3 | `36.0` | `206.0` | Fig. 4-36 printed `36"` |
| Exit partition `wall-3-c` (`12"` back-block + 6 exit flues) | `9.0` | `215.0` | Scaled exit partition |
| 6-flue rear chimney channel (`6 × 9.0"` flues + `5 × 3.8"` webs = `73.0"`) | `9.0` | `224.0` | Fig. 4-36 printed `9"` flue & `73"` width |
| Chimney back wall (`41"` high to `9"` horizontal outlet slot) | `9.0` | **`233.0`** | **Exact match to Fig. 4-36 `19' 5"` (`233"`)** |

## Vertical Datum Closure (0.0% Error Against Printed Verticals)
- `z = 0 in`: Ash-pit floor / `FOUNDATION`.
- `z = 18..23 in`: `5 in` firebox lintel separating `AIR` (`0..18"`) and `STOKING` (`23..37"`).
- `z = 20 in`: Retaining wall top carrying fanned fireclay grate bars.
- `z = 42 in`: Chamber 1 floor (`printed`).
- `z = 46 in`: Chamber 2 floor (`73" - 12" - 15"`; documents the Fig. 4-36 printed vertical sum vs. drawn step disagreement `step-1-2`).
- `z = 60 in`: Completed enclosed firebox (`dogi`) inside dome crown (`5 ft`, p.97 / `Fig. 4-45`), rising `20 in` over the `40 in` upright semicircular wall.
- `z = 61 in`: Chamber 3 floor (`73" chimney base - 12" back-block`).
- `z = 73 in`: Chimney base (`printed`).
- `z = 114 in`: Chimney back wall top / horizontal rear outlet sill (`73 + 41`).
- `z = 123 in`: Top of `9 in` horizontal rear outlet slot under continuous cover cap slab (`73 + 41 + 9 = 123"` `printed`).

## Complete Schedule of Built Ports, Spy Holes & Hardware
1. **Firebox `AIR` (`13 × 18"`) + `5"` lintel + arched `STOKING` mouth (`13 × 14"`, `Fig. 4-45`)** + **enclosed `60"` tatami dome & overcoat** + **8 fanned fireclay grate bars** (4 each side of `8.5"` central open strip).
2. **18 internal & 6 exit flues (`24` total, inlets fitted inside the dome throat)** + **3 triangular pointed flame-diffusing pier noses** on `wall-fb-1`.
3. **3 round-headed right-side doorways (`20 × 38"`)** with `4.5"` semicircular brick arch headers, removable door bricking, and **6 witness-cone spy holes (`ø2"`) + 6 fireclay plugs**.
4. **3 left-side `aizashiguchi` stoke holes (`ø5"`, `15"` up)** + **3 fireclay plugs**.
5. **12 radial vault spy/vapour ports (`ø6"`, 4 across each chamber back flank)** cut cleanly through both the `6"` tatami brick arches and `3"` clay-straw overcoat.
6. **5 rear chimney brick webs** dividing `73"` width into **6 square `9 × 9"` flues**, top cover cap slab, ware shelves & posts, and 3 angle-iron buckstay portal frames.
