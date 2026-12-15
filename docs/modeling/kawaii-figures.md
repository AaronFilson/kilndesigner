# Kyoto Kawaii climbing kiln (1984) — Geometry & Provenance Ledger

## Primary Sources
- **Olsen, *The Kiln Book*, 4th ed.:**
  - **pp. 96–97, Figs. 4-45 to 4-48:** Built by Takichi Kawaii in 1984 outside Kyoto. **4 chambers**, each **7 ft (84 in) wide × 4 ft (48 in) deep × 5 ft 8 in (68 in) tall** inside; **12 to 15 in** step between chambers (taken at midpoint `13.5 in`); **5 ft (60 in) tall** `dogi` firebox with **18 to 24 in** grate bars and **2 extra stoke holes on the sides of the dogi** (`Fig. 4-45`); **7 × 10 in** inlet and inter-chamber transfer flues (`Fig. 4-48`); **9 × 10 in** exit flues from Chamber 4 into a **6-flue** horizontal-slot rear chimney with **6 in** (`1` brick width) piers under cap tiles (`Fig. 4-47`).
  - **Figs. 4-45 & 4-46 (`p. 97`) 520 dpi observations:**
    - Vaults are **side-domed** across the `7 ft` width (`side_drops = 10 in`, curving down symmetrically ~4 tatami courses to `44 in` lintel/wall height at both side walls — unlike Bidai's front-to-back flat barrel vaults in `Fig. 4-36`).
    - All eight chamber doorways (**`4` left + `4` right**, `doors.side: both` per `Fig. 4-45` left view and `Fig. 4-46` looking straight through Chamber 2's open left doorway out through the matching opposite right-side doorway to the outdoor fence, matching Bidai) are **square-headed under flat slab lintels**, ~10 brick courses (`40 in`) tall below a `4 in` slab (`Fig. 4-46`), with **8 door-bricking stoke holes + plugs** (`4` per side, `p. 97` caption).
    - Eight round `ø5 in` **spyholes** (`4` per side) sit high in the first tatami arch-end course (`45 in` sill) behind each doorway (`Fig. 4-46`), with **no radial roof vapour holes** visible across the mud-chinked vault bricking (`Fig. 4-45`).
  - **pp. 200–201, Fig. 8-7:** Bidai's firebox *"was also duplicated in constructing the Kawaii kiln"* (`9.5–10 in` header wall, `18 in` `AIR`, `5 in` lintel, `14 in` `STOKING`, `20 in` retaining wall, `40 in` upright wall before arching, `42 in` chamber 1 floor), adapted to the `7 ft` chamber width (`owner P5-c1a-03`).
- **Blind-confirmed design2 ledger:** `examples/design2/kawaii.yaml` (`ingest.py kawaii`).

## Reconciled Brick & Width Closure (`84.0 in = 7 ft` Exact)
- **Side walls & chambers:** `84.0 in` inside width (`7 ft`) + `2 × 9.5 in` walls (`p. 99` `9–10"` rule) = `103.0 in` brick outer width (`109.0 in` with `3 in` earth-mix plaster overcoat).
- **Rear 6-flue chimney channel (`Fig. 4-47`):** `6 × 9.0 in` exit flues (`p. 97`) + `5 × 6.0 in` square dividing piers (`6 in` brick width) = **`84.0 in`** exact!
- **Longitudinal stations (`y`):** `51.5"` dogi (`42"` inner radius + `9.5"` front wall) + `4 × 48.0"` chambers + `4 × 12.0"` partitions (`fb-1..3-4`) + `9.0"` exit wall (`4-c`) + `12.0"` chimney channel + `9.0"` chimney back wall = **`321.5 in` (`26 ft 9½ in`)** total brick length.

## Vertical Datum Closure
- `z = 0 in`: Dogi ash-pit foundation; `z = 18..23 in`: `5 in` lintel between `AIR` (`0..18"`) and `STOKING` (`23..37"`); `z = 24..28 in`: `6 × 4 in` dogi side stoke ports (`Fig. 4-45`).
- `z = 40..60 in`: Upright dogi wall (`40 in`) arching over with tatami-mat bricks to `5 ft (60 in)` printed crown (`p. 97`).
- `z = 42 / 55.5 / 69 / 82.5 in`: Stepped chamber floors (`13.5 in` midpoint step of printed `12 to 15 in`); chamber crowns at `+68 in` (`5 ft 8 in` printed: `110 / 123.5 / 137 / 150.5 in` inside, `159.5 in` Ch 4 overcoat extrados).
- `z = 94.5..163.5 in`: Rear chimney base (`82.5 + 12 = 94.5 in`) + `60 in` flue stack + `9 in` rear exit slot = `163.5 in` cap soffit (`> 159.5 in` Ch 4 extrados, cleanly closing the upper rear gable).

## Dual-Sided Doorways & Ports (Fig. 4-46, p. 97)
- `Fig. 4-45` shows the 4 square-headed doorways along the left chamber side walls, and `Fig. 4-46` (`p. 97`) looks straight through Chamber 2's open left doorway out through the opposite right-side doorway to the outdoor fence and trees — confirming opposite doorways on both sides just like Bidai (`8` doors, `8` flat lintel slabs, `8` door-hosted stoke plugs, and `8` upper `45 in` side-wall spyholes; differing from `examples/design2/kawaii.yaml`, which only recorded the 4 photographed left doors).
