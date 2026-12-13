# 20-class insulating firebrick: a stand-in for K-20 (read 2026-12-05)

Olsen's kiln kits list "K20 backup IFB" behind the hot-face brick (`olsen-kilns.md`, [W1]), and
the book draws a K-20 rowlock back-up course (Fig. 2-32, p.52). Morgan's current K-series sheet
has no K-20 (`morgan-k-ifb-sheets.md`; `flat-roofs.md`; `castables.md` §6.3). The owner,
2026-12-05: "JM20, KM-20, etc are all about the same", so another maker's 20-class brick may
stand for it. This file records what was found.

## 1. BNZ Materials, BNZ-20 [N1]

**[N1]** BNZ Materials, "Typical Data, Standard ASTM C 155 Grades" (BNZ-20 to BNZ-32), one page,
no date or number printed. `https://www.bnzmaterials.com/wp-content/uploads/2013/07/IFB_2000.pdf`
(`scripts/modeling/fetch.py` saves it; the copy read is `scratch/sources/bnz-ifb-2000.pdf`).
Read from the page rendered at 110 dpi, by two readers; the page's text layer was not used.

| As printed | BNZ-20 | BNZ-23, beside it |
|---|---|---|
| ASTM classification | 20/23 | 23 |
| Temperature use limit, normal oxidizing atmosphere | 2300 °F (1260 °C) | 2300 °F (1260 °C) |
| Density, avg., ASTM C 134 | 36 lb/ft³ (577 kg/m³) | 37 lb/ft³ (593 kg/m³) |
| Modulus of rupture, ASTM C 133 | 95 lb/in² (0.7 MPa) | 105 lb/in² (0.7 MPa) |
| Cold crushing strength, ASTM C 133 | 105 lb/in² (0.7 MPa) | 125 lb/in² (0.9 MPa) |
| Permanent linear change, ASTM C 210, 24 h at 2250 °F (1232 °C) | 0.0 % | 0.0 % |
| Reversible linear thermal expansion at 2000 °F (1093 °C) | 0.6 % | 0.6 % |
| Hot load, ASTM C 16, 10 psi for 1½ h at 2000 °F (1093 °C) | 0 % deformation | 0 % |
| Thermal conductivity, ASTM C 182, at a mean of 500 °F (260 °C) | 0.9 Btu·in/ft²·hr·°F (0.13 W/m·K) | 1.0 (0.14) |
| at 1000 °F (538 °C) | 1.2 (0.17) | 1.3 (0.19) |
| at 1500 °F (816 °C) | 1.5 (0.22) | 1.6 (0.23) |
| at 2000 °F (1093 °C) | 1.7 (0.24) | 1.8 (0.26) |
| Specific heat | not printed | not printed |

In the library as `ifb-bnz20`, with one change: **the use limit is entered as 2000 °F**, the
class's figure, not the sheet's 2300 °F. The brick stands for a 20-class backup, and the same
maker's PA-20, classed 20, is limited to 2000 °F [N2]. The lower figure is the safe one for a
brick-limit check.

## 2. BNZ Materials, PA-20 [N2]

**[N2]** BNZ Materials, "PA Series IFB – Typical Data" (PA-20, PA-23, PA-26), one page, no date
(its footer names ISO 9002, withdrawn in 2000).
`https://www.bnzmaterials.com/wp-content/uploads/2013/03/PA-IFB.pdf` (copy:
`scratch/sources/bnz-pa-ifb.pdf`). Read from the text layer and checked against the page's image
by the first reader; not read a second time.

| As printed | PA-20 |
|---|---|
| ASTM classification | 20 |
| Temperature use limit, normal oxidizing atmosphere | 2000 °F (1093 °C) |
| Maximum mean temperature | 1800 °F |
| Density, avg., ASTM C 134 | 39 lb/ft³ (625 kg/m³) |
| Modulus of rupture / cold crushing strength, ASTM C 133 | 85 psi / 95 psi |
| Thermal conductivity, ASTM C 182, at means of 500, 1000, 1500, 2000 °F | 1.4, 1.8, 2.2, 2.4 Btu·in/ft²·hr·°F (0.20, 0.26, 0.32, 0.35 W/m·K) |

The sheet calls the PA series a lower-cost line "designed for applications where the lower
density and finer texture of the standard BNZ grades is not required". Not in the library.

## 3. How alike 20-class bricks are

- BNZ-20 against PA-20, one maker: 8 % apart in density, and PA-20 conducts 1.4 to 1.5 times as
  much. So "20-class" does not fix the conductivity.
- BNZ-20 against Morgan K-23 (`ifb-k23`: 513 kg/m³; 0.90, 1.18, 1.39, 1.67 Btu·in/ft²·hr·°F at
  500, 1004, 1499, 2012 °F): the conductivities agree within 8 %, and BNZ-20 is 12 % denser. As
  a backup brick behind K-26, BNZ-20 and K-23 behave alike (my comparison).
- BNZ-20 was taken for the library because it is the maker's standard grade, as K-20 was
  Morgan's.

## 4. Not found

- Morgan / Thermal Ceramics K-20: no data sheet; Morgan lists K-20 only in a safety data sheet,
  with no properties. An eBay listing calls it "Rated 2000F" (`castables.md` §6.3, an excerpt).
- Morgan JM series (BR.05, 1 January 2025) and TJM series (BR.04, 1 January 2025): the lowest
  grades are JM 23 and TJM 23. A Johns-Manville catalogue lists a JM-20 with a cold crushing
  strength of 155 psi and nothing on conductivity (`refractory-bearing.md` [B13]).
- Not searched: HarbisonWalker, Rath, Christy.
