# Odd & Vernacular Refractory / Structural Forms Across the Reference Kilns

_Researched 2026-12-16 to catalog non-brick-box construction forms appearing across the 52 reference kilns, record published thermo-fluid/structural mechanics, flag `NOT FOUND` data gaps, and map follow-up engine hooks._

---

## 1. Loose pottery & saggar shard covers (`singh-lowfire`, `moveros-umbrella`, `ninodaguia`)

- **Construction:** Open-top cylindrical or updraft folk kilns stacked high with ware/saggars and blanketed with `~3–6 in` overlapping broken pottery and saggar shards rather than a built masonry dome (`olsen-kilns.md`, `singh-lowfire.md`, Figs. 6-12 & 6-13).
- **Packed-bed physics (from ceramic packed-bed literature, [O1], Verified (secondary)):**
  - Angular, irregular shards pack with high random **void fraction `ε ≈ 0.40–0.60`** (vs `~0.36–0.40` for uniform spheres), creating high gas permeability while forcing rising combustion gases through tortuous paths.
  - **Effective thermal conductivity `k_eff`** combines restricted point-contact solid conduction, near-stagnant gas conduction inside voids, and internal surface-to-surface radiation (`> 800 °C`), yielding a much lower `k_eff` than dense brick—acting as a disposable high-porosity blanket.
- **Engine status & gaps:** `core/src/kilndesigner/v2/heat/partial_lid.py` models open-area coverage share and heat retention; exact packed-shard permeability / Ergun pressure-drop coefficient and shard `k_eff(T)` vs bed thickness remain **NOT FOUND** experimentally on stacked potsherds.

---

## 2. Dry-stacked rubble stone & fieldstone walls (`moveros-umbrella`, `meaders-cheever`, `hohr-2003`)

- **Construction:** `18–24 in` granite or fieldstone rubble laid in clay/mud mortar (`moveros-umbrella`), salvaged brick rubble (`meaders-cheever`), or cast concrete-rock-rubble buttresses (`hohr-2003`).
- **Thermal & fracture behavior (`masonry-materials.md` §3, Seipold [M14]):** Solid granite runs `k ≈ 1.6–3.3 W/(m·K)` at room temperature and `~2.1 W/(m·K)` near `500–700 °C`, high enough to drive large transient heat storage in massive stone walls. Above `300–400 °C` and sharply past the **quartz α–β inversion at `573 °C`**, crystalline granite develops intergranular and intragranular cracks ([M14] p. 85), explaining why folk rubble kilns coat or shield the inner face with clay plaster or heavy earthen mortar.
- **Engine status & gaps:** Solid `granite` is in `materials.yaml`; effective mortar-and-void `k_eff(T)` for loose rubble-in-clay walls is **NOT FOUND** (`masonry-materials.md` §3.3).

---

## 3. Concentric clay muffle liners & annular flame gaps (`kenzan-muffle`)

- **Construction (`olsen-kilns.md`):** Wood-fired small round updraft outer drum enclosing an inner `~0.5 in` clay muffle cylinder (`2.5 ft` tall × `16–18 in` diameter, raised on a `~12 in` pedestal) with two bands of 7 draft holes/dampers in the annular rim so combustion flames bathe the outside without touching overglaze enamelware inside.
- **Annular heat-transfer loop ([O2], Verified (secondary)):** Flames sweep vertically up the **annular gap** (`~2–3 in` radial clearance between inner kiln wall and muffle outer shell), transferring heat to the muffle outer wall by **gas/wall radiation + forced/buoyant convection**, then **conduction** across the thin `0.5 in` clay/mullite wall, and **enclosure radiation** onto the stacked ware. Too narrow an annular gap chokes flue draft; too wide a gap drops convective velocity and increases outer wall loss.
- **Engine status & gaps:** `round_open.py` models the outer wall and muffle lid (`lid` / `cap`); annular gap convective coefficient `h` and concentric radiant view-factor solver for muffle ware temperatures remain unmodeled in `v2/heat`.

---

## 4. Conical brick bottle hovels & iron bonts (`breda-bottle`, `bottle-two-storey`, `sevres`)

- **Construction & hoop restraint (`bands-and-bottle-kilns.md`, [O3]):** Updraft chamber under a `2 ft` brick wall bound by circumferential **wrought-iron `bonts` / hoops spaced roughly every `12 in`** (`~300 mm`), topped by a tall tapered/conical brick **bottle hovel** (`25 ft` tall, `12 ft` base diameter on `breda-bottle`) housing inspection/vent openings (`7 × 15 in`) and arched wickets.
- **Corbelling & draft:** Corbelled brick crowns and tapering conical chimneys generate strong buoyancy draft while compressing upper rings horizontally; external iron bonts carry circumferential hoop tension caused by reversible brick expansion during firing to `1250–1450 °C` ([O3]).
- **Engine status & gaps:** Exact bont bar cross-section sizing vs hoop preload and empirical corbelled-cone friction limits remain **NOT FOUND** (`bands-and-bottle-kilns.md` §6).

---

## 5. Wire-mesh & ceramic-fiber rolling envelopes (`blakebrough-tasmania`, `phoenix-nh`, `phoenix-wright`)

- **Construction:** Low-mass catenary or arched ceramic-fiber blankets supported on welded stainless wire-mesh / metal rolling frames (`blakebrough-tasmania` top-hat / envelope kiln).
- **Engineering rules ([O4], Verified (secondary)):**
  - **2300 °F (`1260 °C`) aluminosilicate blanket (`6–8 lb/ft³`, `96–128 kg/m³`):** Suffers `2–3 %` linear shrinkage near `1260 °C`, so linings require **staggered two-layer joints (≥ `150 mm` offset)** and **10–20 % initial compression packing** over welded **AISI 310 SS / Inconel 601** studs (`225–300 mm` walls, `200–250 mm` roofs/ceilings) + locking washers / wire-mesh tie-back.
  - **Colloidal silica rigidizer:** Spray/brush surface impregnation (`~1/8–1/4 in` crust) binds surface fibers against burner velocities `> 20 m/s` and cuts respirable fiber dusting without making the whole blanket brittle ([O4]).
- **Engine status & gaps:** `kaowool-blanket-6pcf` and `kaowool-blanket-8pcf` are in `materials.yaml`; shrinkage gap-infiltration leakage and radiant heat gain from thin rolling wire-mesh seams are not yet parameterized in `v2/heat`.

---

## 6. Intersecting groin vaults & refractory/metal grate bars (`church-skaelskor`, `fireworks-edmonton`, `bidai`, `blakebrough-sturt`)

- **Groin vaults (`church-skaelskor`, `fireworks-edmonton`):** Two intersecting cylindrical/catenary vaults transfer vertical crown load diagonally along the **groin ribs** into corner piers (`statics-combinations.md` §5.2; `tool-triples.md`). Current `v2/statics` slices along orthogonal axes coupled at intersections.
- **Refractory & cast-iron grate bars (`bidai`, `kawaii`, `blakebrough-sturt`, `kenzan-muffle`):** Grate bars spanning ash pits carry dead load of glowing embers + charcoal while bathed in oxidizing/reducing flame (`800–1100+ °C`), making **high-temperature flexural creep** the governing failure mode for long unsupported spans ([O2]). Dense extruded fireclay or SiC grate bars resist creep better than cast iron above `~850–900 °C`.

---

## Summary matrix across the 52 reference kilns

| Form | Reference kiln IDs | Current `resolved/` CAD | Current `v2/` physics status | Next recommended hook |
|---|---|---|---|---|
| **Commercial & DIY castables** | `pnw-hybrid-crossdraft`, `conrad-teardrop`, `bae-gilgama`, `hohr-2003` | Monolithic shells & cast domes | `castable.py` + `materials.yaml` + `ingredients.yaml` (`vermiculite`, `bubble-alumina`) | Add anchor spacing & cure-temp (`≥70 °F`) check to `v2/plans.py` |
| **Japanese tatami bricks** | `bidai`, `kawaii`, `kyoto-climbing`, `suzuki-kyoto`, `tamba`, `tobe` | Wedged staggered arches (`climbing.py`, `bizen.py`, `tube_kiln.py`) | Resolved via **`tatami-fireclay-brick`** (`materials.yaml`, `resolve.py`) | Add hollow-core effective `k` option once Tamba core measurements are sourced |
| **Raw clay fired in place** | `hotchkiss-raw-clay`, `anagama-hole`, `tamba` | Coursed raw blocks & hillside (`climbing.py`, `tube_kiln.py`) | Single-layer `fireclay-brick-porous-norton` (`heat_loss` overstated) | Add 2-zone (`fired-skin` + `raw-clay`) wall model in `v2/heat/walls.py` |
| **Clay-straw overcoat & earth banks** | `bidai`, `kawaii`, `fujiwara-bizen`, `meaders-*`, `groundhog-basic`, `ellington-new-hog` | Separate toggleable `overcoat` & `hillside` parts | `clay-straw-earth-overcoat` in `materials.yaml`; earth bank thermal sink partly omitted | Include transient earth-bank boundary node in `v2/heat/ground.py` |
| **Loose shard covers** | `singh-lowfire`, `moveros-umbrella`, `ninodaguia` | `cap` / shard cover parts (`round_open.py`) | `v2/heat/partial_lid.py` open-fraction cover | Expose shard bed void/thickness draft drag parameter in `draft.py` |
| **Rubble stone / fieldstone** | `moveros-umbrella`, `meaders-cheever`, `hohr-2003` | Masonry/stone wall & buttress volumes | `granite` solid `k(T)` (`masonry-materials.md` §3) | Add rubble void-fraction knock-down note & quartz `573 °C` warning |
| **Concentric muffle liner** | `kenzan-muffle` | Outer wall + muffle `lid` (`round_open.py`) | Outer drum modeled; muffle interior radiative gap unmodeled | Add annular radiation/convection zone coupling in `v2/heat/zone.py` |
| **Bottle hovel & iron bonts** | `breda-bottle`, `bottle-two-storey` | Tapered `chimney` / `band` rings (`round_fuel.py`) | Conical updraft height & `bands-and-bottle-kilns.md` hoop check | Add tapered-frustum friction/draft term & 12-in bont check |
| **Ceramic fiber + wire mesh** | `blakebrough-tasmania`, `phoenix-nh`, `phoenix-wright` | Multi-layer arch/frame (`phoenix.py`, `multi_directional.py`) | `kaowool-blanket-*` in `materials.yaml` | Add 2300 °F `2–3 %` joint-shrinkage & stud-spacing check |
| **Groin vaults & grates** | `church-skaelskor`, `fireworks-edmonton`, `blakebrough-sturt` | Intersecting vaults & grate solids (`climbing.py`, `bizen.py`, `chamber_kiln.py`) | Orthogonal-slice coupled groin statics in `v2/statics` | Add grate bar span/creep temperature warning (`> 850 °C` iron limit) |

---

## Sources

- [O1] Ceramic shard packed-bed void fraction (`ε ≈ 0.4–0.6`), permeability & combined solid/gas/radiative `k_eff` heat-transfer literature, checked 2026-12-16 (secondary): https://www.researchgate.net
- [O2] Industrial muffle & enamel kiln annular-gap radiation/convection heat transfer and grate-bar high-temperature creep references, checked 2026-12-16 (secondary): https://www.ceramicsatlas.com ; https://www.snol.com
- [O3] Stoke-on-Trent bottle oven conical hovel draft, corbelled brick crowns & `~12 in` wrought-iron `bont` hoop binding references, checked 2026-12-16 (secondary): https://www.thepotteries.org ; https://www.thepotterywheel.com
- [O4] Ceramic fiber blanket (`1260 °C / 2300 °F`, `6–8 lb/ft³`) wire-mesh stud anchor spacing (`225–300 mm` wall / `200–250 mm` ceiling), `2–3 %` linear shrinkage, `10–20 %` compression allowance & colloidal silica rigidizer guides, checked 2026-12-16 (secondary): https://www.highlandrefractory.com ; https://www.lukewool.com ; https://www.ceramaterials.com
- Cross-references inside this repository: `docs/research/castables.md`, `docs/research/masonry-materials.md`, `docs/research/vernacular-japanese-bricks.md`, `docs/research/bands-and-bottle-kilns.md`, `docs/research/statics-combinations.md`.
