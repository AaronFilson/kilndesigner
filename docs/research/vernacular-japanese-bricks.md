# Japanese Tatami-Mat Bricks & Vernacular Climbing-Kiln Masonry

_Researched 2026-12-16 for reference climbing and tube kilns (`bidai`, `kawaii`, `kyoto-climbing`, `suzuki-kyoto`, `hotchkiss-raw-clay`, `tamba`, `tobe`). Follows repo source-tagging rules: printed source facts are separated from derived engineering surrogates and unverified `NOT FOUND` items._

---

## 1. Forms recorded in the reference library (Olsen, *The Kiln Book*, 4th ed.)

| Kiln (`id`) | Form & fabrication | Dimensions recorded | Overcoat / context | Source |
|---|---|---|---|---|
| `tamba` | **Conical hollow-core rolled tatami brick:** rolled by hand in a woven tatami mat (`Fig. 4-6`), leaving an axial bore | Hollow taper/cone; wall thickness scaled `~2.5–4.5 in` (`~3.5 in` nominal in `tamba.yaml`) | Half-buried sloped tube (`p.85–88`) | Read (`olsen-kilns.md`, `tamba.yaml`) |
| `bidai` | **Flat / slab-wedged tatami-mat bricks** in staggered chamber arches (`Figs. 4-38..4-40`) & enclosed D-plan firebox dome (`Figs. 4-42..4-43`, `p.200`) | Local bricks `9.5 × 6 × 3.5..6 in`; `6 in` tatami arch ring | `3 in` clay-straw overcoat (`9 in` drawn total, `pp.94–95`); offset crowns set back | Read (`bidai.yaml`, `bidai-figures.md`) |
| `kawaii` | **Side-domed tatami vaults** & duplicated `Bidai`-style firebox dome (`p.97`, `p.200`, `Figs. 4-45..4-46`) | `6 in` tatami-mat arch thickness | Mud/clay-straw plaster applied after completion (`Fig. 4-45`: photographed bare before plaster) | Read (`kawaii.yaml`, `olsen-kilns.md`) |
| `kyoto-climbing`, `suzuki-kyoto` | Traditional Kyoto multi-chamber *noborigama* arch courses | `6 in` tatami vault ring (`p.95`) | `3 in` clay-straw overcoat (`9 in` total arch envelope) | Read (`olsen-kilns.md`, `resolved/*.yaml`) |
| `hotchkiss-raw-clay` | **Handmade tatami-mat bricks arching the firebox dome** above the steel hoop band (`Figs. 2-46, 2-48`, `p.200`), over a header-bonded commercial firebrick firebox wall (`9 × 4½ × 2½ in`); chambers built of raw `50/50` Lincoln fireclay + sand blocks | Unprinted dome thickness (`6 in` standard tatami arch surrogate) | Steel hoop band at firebox dome springing (`~41.5 in`) | Read (`kiln-reference.pdf` p. 200 & p. 57, `hotchkiss-raw-clay.yaml`) |
| `tobe` | Historic 1800s Japanese multi-chamber kiln (`porcelain / stoneware`) | Thick chamber masonry (possibly tatami-rolled local fireclay) | Sloped hillside climbing kiln | Read (`tobe.md`) |

---

## 2. Materials, manufacture & thermo-mechanical behavior

- **Clay-grog matrix:** Hand-rolled and hand-packed vernacular kiln bricks combine local refractory fireclay or stoneware clay with **high calcined clay / crushed grog (up to `40–50 wt%`)** and organic temper (straw/rice hulls) ([V1], [V2], Verified (secondary)). High grog sharply cuts drying/firing shrinkage, resists warping in thick sections, and imparts high thermal-shock resistance during wood firing up to `1250–1310 °C` (Cone 8–11).
- **Green vs bisqued laying & ash glazing:** Depending on workshop custom, units were either laid leather-hard/sun-dried and bisqued in situ on the first firing or lightly bisque-fired beforehand ([V1], [V3]). Inside a wood-fired *noborigama*, potassium/sodium-rich fly ash deposits on the warm intrados and forms a thin sealed aluminosilicate glaze skin while leaving the outer body porous and crack-tolerant ([V2], [V4]).
- **Structural trade-off (dense brick vs IFB):** Purely dense low-porosity bricks resist ash slagging well but have high conductivity and suffer thermal-shock spalling in wide wood-fired arches; modern IFB (`ASTM C155`) insulates well but erodes rapidly under flying wood ash ([V1], [V2]). Porous grogged tatami fireclay (`6 in` vault thickness + `3 in` clay-straw outer plaster) balances load-bearing arch compression, thermal-shock compliance, and reduced heat loss ([V1], [V4]).
- **Geometric keying:** Rolled conical/tapered bricks (`tamba`) and wedge-packed slabs (`bidai`, `kawaii`) tighten naturally into barrel/side-domed curves without power-sawed tapers ([V1], Olsen `pp.94–95`).

---

## 3. Gaps (`NOT FOUND` in open literature)

- **Measured `k(T)` curve & bulk density on historical *noborigama* tatami bricks:** **NOT FOUND**. No primary ASTM C20 / C417 laboratory datasheet exists for Tamba or Kyoto tatami-rolled firebricks.
- **Equivalent conductivity of the axial hollow core in Tamba's rolled cone:** **NOT FOUND**. Radiation + stagnant air conduction across a `1–2 in` hand-rolled bore is not separately measured.
- **Pyrometric Cone Equivalent (PCE) and hot MOR of vernacular Japanese tatami clays:** **NOT FOUND** (Olsen `tamba.yaml`: *"The tatami bricks' clay, firing and length aren't printed"*).

---

## 4. Surrogate adopted for the engine (`tatami-fireclay-brick`)

Until primary measurements on historical tatami bricks are published, `core/src/kilndesigner/v2/resolve.py` previously fell back to `building-brick-common` (`1600 kg/m³`, flat `0.7 W/(m·K)`), which treats Cone 10–11 wood-fired climbing arches as low-temperature red brick.

Per `masonry-materials.md` §4a.3 & §7, a much better physically grounded surrogate already exists in the verified dataset:

- **`tatami-fireclay-brick` (`kind: building_brick`, `status: derived`):** Adopts Norton's most porous measured fireclay brick (**26.7 % apparent porosity**, derived `1900 kg/m³` bulk density, `k` rising from `7.0` to `10.5 BTU·in/(h·ft²·°F)` = `1.01` to `1.51 W/(m·K)` over `400–2400 °F`, [M27]) together with VDI fireclay specific heat ([M2]), and **leaves `max_service: null`** so the engine's unrated-material report note stays completely transparent (ADR 0009). Keeping `kind: building_brick` ensures `v2/statics/sources.py` uses Heyman rigid-block analysis rather than falsely imposing ASTM C16 `25 psi` industrial hot-load crushing stand-ins on rolled hollow clay tatami arches.

---

## Sources

- [V1] Creek Road Pottery, handmade tapered/wedged wood-kiln arch bricks & high-grog fireclay practice, checked 2026-12-16 (secondary): https://creekroadpottery.com
- [V2] Anagama-west / Tamba-yaki wood-kiln traditional kiln construction notes (hand-molded local fireclay + grog, wood ash fluxing on dense porous arch bricks), checked 2026-12-16 (secondary): https://www.anagama-west.com ; https://www.tanbayaki.com
- [V3] Ceramics Atlas & Musubi Kiln, *Noborigama* arch thermal cycling (`1200–1300+ °C`) & wood-flame draft circulation, checked 2026-12-16 (secondary): https://www.ceramicsatlas.com ; https://www.musubikiln.com
- [V4] Olsen, *The Kiln Book*, 4th ed., pp. 85–88 (`tamba`, Fig. 4-6), pp. 94–97 & 200 (`bidai`, `kawaii`), as transcribed in `docs/research/olsen-kilns.md` and `docs/modeling/bidai-figures.md`.
- [M2], [M27] Cited in `docs/research/masonry-materials.md` (VDI Heat Atlas 2nd ed. fireclay `c_p`; F. H. Norton, *Refractories* (1942), Table 76, 26.7 % porosity fireclay brick).
