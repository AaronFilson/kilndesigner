# Fluid dynamics: a plan of small steps, each checked

> **2026-12-12 Update:** **NIST FDS 6.11.2 is permanently retired** following Round 1 and Round 2 ([fluid-dynamics-pilots-r2.md](../research/fluid-dynamics-pilots-r2.md)). Stages A, B, C1, D1–D4, and D6 informed the diagnosis of FDS's thick-orifice, clamped-wall, and snapshot-cost limits; remaining FDS stages (B "Then", C3–C6, A5, C8, and E) are retired and superseded by the `R2-5` 2.5D `scikit-fem` + `R2-4` low-$Re$ $K(Re)$ + `SUNDIALS IDA` stack in `core/`.

Written 2026-12-08, at the owner's asking: "write a plan to do iterative improvements in the
fluid dynamics use that can be checked against the data in the reference material." Built on
`docs/research/fds-practice.md` (the sources and their marks are there) and
`docs/research/fluid-dynamics.md` (the runs so far). The tool is `scripts/modeling/fds.py`.

How to read it: the stages are in the order to do them. A and B cost little and decide whether
the figures already recorded can be trusted, so nothing in C to E starts before them. Each
step names what it is checked against and what happens if the check fails. When a step is
done its result goes into `fluid-dynamics.md` and its line here is marked done with the date.

Costs are rough, on this machine (4 cores): today 250,000 cells and 10 s of flow take about an
hour; 1,000,000 cells and 7 s about ten. Runs queue one after another; never `docker pause` one.

One change per paired run where possible. A pair is the same case, same grid, same seconds, same
averaging window, with one thing different.

**The groundhog changed on 2026-12-08, after A1 to A4.** The owner's answers made the vault 7 in on
9 in side walls, stood the setting to 4 in of the vault (13.9 and 23.9 in pieces where all were
20 in) and banked stone at the sides. A case cut from then on has 285,120 cells where the earlier
ones have 253,440, and a different setting: it is not like for like with any run above this line
in the record. `stack-850` is the first such case (the 850 °C point, `seed=1`), and it is the new
base that A5, A6 and stage C pair against. The noise sized in A3 is taken to carry over (same
grid size, same seconds); a second seed of the new case would confirm that. Run and read the
same day (`fluid-dynamics.md` §5.5): the ware takes the same share of the fire, the setting
stands a quarter less in the gas's way, no lean. It showed a fault in the tool, fixed the same day: `fds.py`'s planes for the gas "between the
pieces" and "over the setting" are set by the tallest piece, so on a setting of two heights they
cannot be read. A case now also has "gas over file N" (from that file's own top) and "gas between
files N and N+1" (to the lower of the two). `stack-850` was cut before the fix and has only the old
two; the next case of this kiln has both.

*The second seed, run 2026-12-08 (`stack-850-s2`):* the noise does carry over. Air 410.3 against
409.9 kg/h, heat kept 148.0 against 147.7 kW, no file or row moved more than 0.4 kW; the chimney's
top piece moved 11 °C (713 to 702) with the three under it within 1 °C, so A6 stands as written.
The new planes say four fifths of the gas passes over the pieces' tops, half of it over the low
outer files (`fluid-dynamics.md` §5.5).

## Stage A: make the present runs trustworthy

**A1. Read the two symmetry tests.** *Done 2026-12-08: passed.* Heat to the four files of ware, left
to right, over 7.5 to 15 s (each ± 0.4 to 0.7 kW over the window):

| Case | Files, kW | Right pair over left pair |
|---|---|---|
| `rows-850`, as designed (door 2.75 in left) | 6.0, 8.1, 10.3, 10.6 | 1.48 |
| `mirror-850`, mirrored | 10.4, 9.8, 8.3, 6.7 | 0.74 (the left pair 1.35 times the right) |
| `same-850`, the same on both sides | 8.1, 10.2, 10.3, 8.4 | 1.03 |

The lean changed sides with the kiln and went when the kiln was made symmetric: it is the door, inlets
and exits standing off centre, not the tool or the solver. The air is the same in all three (429 to
431 kg/h), the heat kept within 3 % (149, 152, 154 kW) and the first row's heat within 9 %. Three
runs of the symmetric kiln (A3) put the noise on the pair ratio at 0.04, so the lean is real and
1.35 against 1.48 is more than noise alone; the two cases were not cut as mirror images to the cell
(A2), which may be the rest. The owner answered the question below the same day: "the door should be modeled as
centered and symmetric". `examples/resolved/meaders-groundhog.yaml` now has the door on the centre
line and the exits' row moved 1 in right to match, so cases cut from it are the symmetric kiln; the
runs before that day have the door 2.75 in left. On 1.5 in cells the middle exit, three cells wide,
still stands half a cell right of centre: the grid has a line down the centre.
- Change: none: the 850 °C case mirrored left for right; the kiln made the same on both sides.
- Cost: already paid.
- Checked against: the original `rows-850` files (6.0, 8.1, 10.3, 10.6 kW left to right).
- Pass: the mirrored case's lean changes sides at about the same size; the symmetric case's lean
  goes or is small. Then the lean is the door's 2.75 in offset, and the report says so.
- Fail: the lean stays on the right in the mirrored case. Then it is in the tool or the solver
  (rounding, radiation sweep, pressure errors): go to A2 to A4 before any physics.
- Owner: whether the door's offset (scaled 1.5 to 4 in off the figure) should stay, or the design be
  centred until a source fixes it. Answered 2026-12-08: centred and symmetric.

**A2. Fix the rounding of openings.** *Done 2026-12-08:* `fds.centred` places inlets, exits and the
setting's pieces across the kiln by their middles, ties going outward; a mirrored pair is cut
mirrored (tested). On the groundhog two exits moved one cell outward (those at −16½ and +6 in), so
cases cut from now on differ by that from the runs before. The printout of cut edges is not done.
- Change: in `fds.py`, snap openings so that a mirrored pair lands mirrored (no ties to even; snap
  from the centre line outward). Print each opening's cut edges beside the design's.
- Cost: no run; a probe of the cut edges. Then rerun the symmetric case only if A1 needs it (1 h).
- Checked against: the symmetric design, every pair of openings equal distances from the centre line.
- Pass: the printout shows the cut kiln symmetric to the cell. Fail: fix before any further run.

**A3. FDS's own averages and a seed pair.** *The seed pair done 2026-12-08; the devices not yet.*
`fds.py case … seed=<n>` writes `RND_SEED`, and `solver=uglmat` (A4) the exact pressure solver. The
running-average and RMS devices are not written yet; the Python window averages stand in.

Three runs of the symmetric kiln at 850 °C, 15 s each, averaged over 7.5 to 15 s: `same-850` (FDS's
own seed; the middle exit half a cell left) and `seed1-850`, `seed2-850` (cut from the centred
design, `seed=1` and `seed=2`; the middle exit half a cell right). The last column is the largest
less the smallest of the three: **the noise a single 15 s run carries.**

| Figure | `same` | `seed1` | `seed2` | Spread |
|---|---|---|---|---|
| Air let in, kg/h | 428.7 | 427.4 | 428.8 | 1.4 (0.3 %) |
| Burned in the kiln, kW | 302.8 | 304.5 | 303.7 | 1.7 (0.6 %) |
| Heat kept (brick and ware), kW | 153.9 | 155.2 | 155.4 | 1.5 (1 %) |
| Gas in the chamber / at the exits, °C | 989 / 898 | 991 / 903 | 991 / 898 | 2 / 5 |
| Gas in the chimney's four pieces, °C | 875, 846, 800, 681 | 879, 848, 779, 648 | 875, 841, 755, 582 | 3, 7, 45, 99 |
| Heat to the chimney's faces, kW | 30.8 | 29.0 | 24.4 | 6.4 (23 %) |
| Gas down at the chimney's top, kg/h | 73 | 115 | 139 | 66 |
| Heat to the files, left to right, kW | 8.1, 10.2, 10.3, 8.4 | 8.2, 11.0, 11.2, 7.8 | 8.4, 10.7, 10.7, 8.2 | 0.3, 0.9, 0.8, 0.6 |
| Right pair over left pair | 1.03 | 0.99 | 0.99 | 0.04 |
| Heat to the rows, front to back, kW | 18.6, 7.2, 4.5, 3.5, 3.2 | 18.6, 7.3, 4.7, 3.9, 3.6 | 19.0, 7.5, 4.7, 3.6, 3.2 | 0.4, 0.3, 0.2, 0.4, 0.5 |
| Gas beside the setting, left / right, kg/h | 67.6 / 69.0 | 68.7 / 68.8 | 69.9 / 69.2 | 2.3 / 0.4 |
| Gas over the setting / between the pieces, kg/h | 337 / 29 | 340 / 24 | 337 / 26 | 3.5 (1 %) / 4.7 (18 %) |
| Pressure at the firebox / the chimney's foot, Pa | −18.7 / −20.3 | −18.4 / −19.5 | −17.8 / −19.0 | 0.9 / 1.4 |
| Fall across the setting, Pa | 0.61 | 0.60 | 0.60 | 0.01 |
| Gas at the crown, front / back, °C | 1077 / 966 | 1087 / 978 | 1084 / 967 | 10 / 12 |

How to read a single 15 s run of this case from now on:

- **The whole kiln's figures repeat to 1 %:** air, fire, heat kept, the chamber's gas, the fall across
  the setting, the gas over and beside the setting. Pressures under the room repeat to about 1 Pa in
  20.
- **A file's or a row's heat repeats to 0.2 to 0.9 kW:** 2 to 5 % for the first three rows, 4 to 9 %
  for the files, 12 to 15 % for the last two rows. A difference between two files or two rows under
  1 kW (a tenth) is noise.
- **Side to side there is no lean in the symmetric kiln:** the right pair over the left reads 1.03,
  0.99, 0.99. The 1.48 and 0.74 of the off-centre kiln (A1) are ten times that spread. The sign of
  the last 1 to 3 % goes with the half cell the middle exit stands off centre in each cut; three
  runs do not make that a finding.
- **The chimney's top half does not repeat:** its upper two pieces differ by 45 and 99 °C between
  runs, the heat to its faces by a quarter, and the outside air coming down at its top by a factor
  of two. Nothing about the chimney above its second piece should be read from a 15 s run until A6
  (the domain's reach) is done. The chamber does not feel it: the air repeats to 0.3 %.
- The gas between the pieces (24 to 29 kg/h, 6 % of the flow) repeats to a fifth.

Passed for the chamber; for the chimney's top the fail branch below applies (and A6 before longer
runs: the open boundary 18 in above the top is the first suspect).
- Change: add `TEMPORAL_STATISTIC='RUNNING AVERAGE'` and `'RMS'` twins to the flow and heat devices,
  with `STATISTICS_START` at the settling time; line devices up the chimney's axis and across the
  flue's top. Then run the symmetric case twice with different `RND_SEED`.
- Cost: 2 runs, about 2 h at 250,000 cells and 15 s.
- Checked against: each other. The spread between the two seeds, per reported number, is the noise.
- Pass: the running averages match the Python window averages, and the seed spread is written next to
  every figure from now on. Any left-right or front-back difference smaller than that spread is
  reported as noise.
- Fail (spreads too large to read anything): lengthen runs. **Derived** practice: drop the first two
  or three gas-change times, accept when successive windows of two or three agree.

**A4. The pressure solver.** *Done 2026-12-08, the two devices apart: FFT stays.* `fds.py read`
prints, from the run's `.out` and for the stretch it averages, how many printed steps stopped at the
iteration cap and the worst velocity error (on `seed1-850`: none of 20 over 7.5 to 15 s, 0.024 m/s;
19 of the 35 before that). The case `uglmat-850` is `seed1-850` with `solver=uglmat` and nothing
else changed (same seed, same 253,440 cells, four processes).

| Figure, 7.5 to 15 s | The three FFT runs (A3) | `uglmat-850` | Against the FFT runs |
|---|---|---|---|
| Wall time, s | 2366 to 2475 | 4533 | 1.8 to 1.9 times |
| Worst velocity error, m/s | 0.024 | 0.000 | exact, as the guide says |
| Air let in, kg/h | 427.4 to 428.8 | 430.3 | 1.5 over the top (0.4 %) |
| Burned in the kiln, kW | 302.8 to 304.5 | 302.1 | 0.7 under (0.2 %) |
| Heat kept, kW | 153.9 to 155.4 | 152.1 | 1.8 under (1.2 %) |
| Gas in the chamber / at the exits, °C | 989 to 991 / 898 to 903 | 989 / 901 | inside |
| Gas in the chimney's four pieces, °C | 875–879, 841–848, 755–800, 582–681 | 877, 848, 803, 697 | inside; the top two a little over |
| Heat to the chimney's faces, kW | 24.4 to 30.8 | 31.9 | 1.1 over |
| Gas down at the chimney's top, kg/h | 73 to 139 | 74 | inside |
| Heat to the files, left to right, kW | 8.1–8.4, 10.2–11.0, 10.3–11.2, 7.8–8.4 | 7.5, 10.3, 10.8, 8.2 | file 1 0.6 under; the rest inside |
| Right pair over left pair | 0.99 to 1.03 | 1.07 | 0.04 over |
| Heat to the rows, front to back, kW | 18.6–19.0, 7.2–7.5, 4.5–4.7, 3.5–3.9, 3.2–3.6 | 18.0, 7.2, 4.5, 3.6, 3.5 | row 1 0.6 under; the rest inside |
| Gas beside the setting, left / right, kg/h | 67.6–69.9 / 68.8–69.2 | 66.8 / 70.6 | 0.8 under / 1.4 over |
| Gas over the setting / between the pieces, kg/h | 337–340 / 24–29 | 339 / 28 | inside |
| Pressure at the firebox / the chimney's foot, Pa | −17.8 to −18.7 / −19.0 to −20.3 | −18.8 / −20.1 | 0.1 beyond / inside |
| Fall across the setting, Pa | 0.60 to 0.61 | 0.60 | inside |

Read by the plan's own test (within the seed spread), the exact solver sits at or just past the
edge of three FFT runs on a handful of figures and inside on the rest; nothing moves by more than
1.2 % of the whole kiln's figures or 0.6 kW of a file's or a row's heat, which is the size A3 calls
noise. Three runs are a small sample of that spread, so "just past the edge" is not a finding. **No
conclusion in the record changes, and the FFT runs' flows carry no error from the mesh cuts that
can be seen at this grid.** The exact solver costs nearly twice the time (the guide's "similar wall
time" does not hold here), so FFT stays the default; `solver=uglmat` stays as an option for a case
with a thin slab across the chimney (a damper), where the guide warns of the FFT's error.

One thing the pair cannot show: the chimney's top half does not repeat in either solver (the top two
pieces read 803 and 697 °C here, inside a spread of 45 and 99 °C), so that is not the pressure
solver's doing. A6 is still its first suspect.
- Change: `&PRES SOLVER='UGLMAT' /` on the 850 °C case; also devices `'MAXIMUM VELOCITY ERROR'` and
  `'PRESSURE ITERATIONS'`; have `fds.py read` flag a run whose `.out` hits the iteration cap.
- Cost: 1 to 2 h (UGLMAT may be slower or faster; the guide gives both).
- Checked against: the FFT run on the same grid: air, exit flows, heat to rows and files, wall time.
- Pass: flows within the seed spread of A3. Keep whichever is faster. Fail (flows move beyond the
  spread): the FFT runs' flows carry an error from the mesh cuts; keep UGLMAT, and rerun the figures
  the record leans on. Fallback if UGLMAT is too slow: `VELOCITY_TOLERANCE` tightened,
  `MAX_PRESSURE_ITERATIONS=50`.

**A5. Mesh balance and boundary type.**
- Change: move the back mesh's front edge rearward, or cut more meshes than processes and assign them
  with `MPI_PROCESS`, so each rank has about equal gas cells; `DB=` in place of `MB=` for OPEN faces.
- Cost: one short run (about 1 h) and `CHECK_MESH_ALIGNMENT=T` with `T_END=0` (minutes).
- Checked against: `_cpu.csv` (MAIN similar on every rank) and the previous run's results.
- Pass: wall time falls (today ranks 0 to 2 wait 16 to 22 % of the run) and results are unchanged
  within the seed spread. Fail: revert.

**A6. The domain's reach.** *Top done 2026-12-09: passed for the chamber; the gusts are not the
boundary's.* `tall-850` is `stack-850` with 60 in over the chimney's top in place of 18 (the same
cells, a third more of them; `fds.py case ... over=60`), read against `stack-850` and its second
seed (`fluid-dynamics.md` §5.6). Everything up to the chimney's second piece stayed inside the two
seeds' spread: the 18 in margin was enough for the chamber and it stays the default (the taller
domain is not cheap). The air coming down at the flue's top did not shrink with more space, it grew
(93 ± 79 kg/h against 50 and 62) and reaches a piece lower, so it is FDS's answer for a 60 by 9 in
flue with gas at about 1.1 m/s, and record §6 item 7 keeps its answer and its question to the
owner. The fast-fire kiln's 9 in flue at 5.3 m/s has none. Not done: the front and the sides
(nothing in the record points at them), and the coarser mesh above (the same cells were used).
- Change: raise the domain's top to 1 to 2 m over the chimney with a coarser mesh (2:1 to 4:1)
  above; move the front out; make the sides solid or move them out. One change per run: top first.
- Cost: about 1.5 h each, 2 to 3 runs (`flue-850` and `brick-500`, where the flue took outside air).
- Checked against: the same cases with today's 18 in margin.
- Pass: the flue's top inflow and the chimney gas temperatures agree within the seed spread; the old
  margin was enough. If the cold gusts shrink or go, they were the boundary's, and the cold-inflow
  question (record §6 item 7) changes its answer. Keep the taller domain in either case if it is
  cheap.
- Owner: none, unless the answer to item 7 changes.

## Stage B: FDS's own verification cases at the project's cell sizes

Learn the error the grid brings on known answers before blaming the kiln or the handbook. Each input
file ships with FDS's verification set; the runs are small.

**B1. Heated vertical duct (`hot_chimney`, VER §5.7.4).**
- Change: run it at cell sizes giving 3, 6 and 9 cells across the 0.18 m side (the project's flue
  has 3 or 6 across 9 in), and with the project's 2:1 cells.
- Cost: small cases; a few hours in all.
- Checked against: the correlation, 0.0777 kg/s (±20 to 25 %), and FDS's own 0.0808 / 0.0755 /
  0.0660 at 5 mm / 1 cm / 2 cm.
- Pass: the shortfall at the project's cells-across is known. Read it against the kiln's 13 to 25 %
  shortfall in air. If 3 to 6 cells across draws 15 to 30 % less, the kiln's shortfall is probably
  the grid's in the flue, not the handbook's fittings, and record §4 is answered that way.
- Then: a kiln run with the chimney alone refined (6 to 12 cells across), about 3 to 5 h, to confirm
  on the kiln.
- *Done 2026-12-09* (record §4.1; the input is under `Validation/Convection`): 3, 6 and 9 cells
  across, and 6 with cells twice as tall. All draw 83 to 84 % of the correlation's flow at the
  correlation's film coefficient. **The shortfall is known (16 to 17 %, inside the correlation's
  own ±20 to 25 %), but the reading the pass hoped for does not hold.** NIST's finer grids draw
  more with a film coefficient 1.8 and 3.6 times the correlation's, so they put more heat in; and
  the duct's flow is made by heat from its walls, where a kiln's flue is fed hot gas. A plain
  stack with its heat fixed (`hs-*`, this project's own case: a flue 9 in square and 14 ft tall)
  was cut to ask the question without the heat changing, at 3, 6, 9, 12 and 18 cells across.
  **It does show a coarse flue short of draft:** its whole loss is 1.76 times the handbook's at
  three cells, 1.49 at six and 1.19 at eighteen (75, 82 and 92 % of the flow for the same lift),
  the friction right and the excess at the entrance and the exit.
- The "Then" run, sharpened by that: a kiln case with the chimney alone in cubes twelve to
  eighteen across (its entrance at the foot and its top), the rest as now. If FDS's air comes up
  by a tenth, the kilns' shortfall is mostly the chimney's ends on a coarse grid. Not run.

**B2. Thick orifice (VER §3.11).**
- Change: rerun with 2, 3, 4 and 6 cells across the opening (the project's slots and inlets).
- Cost: small; 1 to 2 h.
- Checked against: Idelchik ζ = 27.4, 4.09 Pa.
- Pass: the error at 2 to 4 cells is known. It says how far the inlets' 0.46 to 0.57 and the damper's
  0.62 "orifice coefficients" (record §5.3) can be read. Fail (large error): use HVAC leaks or ducts
  for small openings (C6).
- *Done 2026-12-09* (record §4.1), with 2, 3, 4, 5, 6 and 10 cells across and NIST's own 20, and
  three cases of this project's with the baffle twice as thick as the opening is wide.
  **The error is known, it is large, and it goes both ways.** A thin plate: FDS's loss over the
  handbook's is 2.0 at two cells, 1.6 at three and four, 1.25 to 1.44 at six, 1.18 at ten, 1.07
  at twenty. A thick opening: 0.72 to 0.82 at three, six and twelve cells (FDS has no narrowed
  stream inside it). A plain flue with its entrance and exit (`hs-*`, cut for B1): 1.76 at three
  cells, 1.49 at six, 1.19 at eighteen, the excess at its two ends. The kilns' whole shortfall
  in air (losses 1.7 times the handbook's on the groundhog, 1.26 to 1.42 on the fast-fire) is
  inside that. So record §4 is answered this far: FDS's draw on these grids is no evidence
  against the handbook's fittings, and the 1-D model keeps them. It is not shown that the
  shortfall is the grid's. The orifice coefficients of record §5.3 (holes in a slab or between
  bricks, two to four cells across) are to be read as low: such a hole's flow at a given
  pressure is under by a fifth to three tenths.
- *Run 2026-12-11* (record §4.1): the thick opening at forty cells across, eighty through
  (`or-40-80`, 4.1 million cells, 11¾ h). **0.67 of the handbook's, further off than the coarse
  grids' 0.72 to 0.82.** So the thick opening's difference is not a coarse grid's: FDS has
  about 1 head for the sharp edge going in where the handbook has 6, with the opening
  resolved. NIST's case checks the thin plate only. *Found the same day* (record §4.1): the
  measured discharge coefficient of a sharp-edged opening two widths long is 0.81 (Pearce
  and Lichtarowicz, at second hand), the handbook's parts give 0.80 and FDS's would be about
  0.95; FDS's developers record the same missing entry loss (repository issue 10065: some
  200 cells across to resolve it; put a known loss on an HVAC duct). So the handbook stands
  and FDS is too easy through a thick wall's hole. A new basis for judging FDS setups, by
  whole-kiln checks and ruling setups out against the log, is proposed in
  `scratch/reports/Judging FDS kiln setups by theory.md` (not yet a step of this plan: the
  owner's to take up).
- Then (not run): one kiln case with cubes and twenty cells across every opening and the flue.
  After `or-40-80` this would take the grid out of the flue's two ends and the dampers, but
  not bring the holes through the walls to the handbook's loss.
  The fast-fire kiln at half its cell size (twelve across the flue, six across each inlet flue)
  is 1.7 million cells, about a day for 15 s, and would still not be there. Until then FDS's own
  draw is not a check of the 1-D model's, and a comparison of heat should give FDS the air
  (`inlets=held`, the groundhog's cases) or the fuel for the air it draws (`fuel=`, the
  fast-fire's).

**B3. Duct friction (VER §5.1, Moody).**
- Change: the turbulent smooth square duct at 3, 6 and 12 cells across (the test uses 32).
- Cost: small; 1 to 2 h.
- Checked against: Colebrook (FDS 4.6 to 6.0 % above at Nz = 32).
- Pass: the friction error of the flue and lanes at the project's cells is known.
- *Done 2026-12-09* (record §4.1; the input is under `Validation/Moody_Chart`, not Verification):
  3, 6, 8 and 12 cells across at three flows. At a kiln flue's flow (Re 8,500) FDS's friction is
  5 to 12 % under Colebrook's; at Re 60,000 and 770,000 it is 3 % under to 5 % over. **Passed:
  known, and small.** Friction is not why FDS draws less air.

**B4. Radiation in a box (VER §9.2).**
- Change: rerun at 3.8 cm cells (the project's) and with 100 and 400 angles.
- Cost: small; 1 h.
- Checked against: the exact answer (FDS's own: about 10 % residual at 5 cm, under 1 % at 1 cm).
- Pass: the radiative error at the project's cells is known. Read it against the 17 to 40 % movement
  of the brick's heat at cone 10.
- *Done 2026-12-09* (record §4.1): at 3.8 cm cells and the default 100 angles the flux between two
  walls is 3 % high on the mean and ±10 % from point to point; 400 and 1000 angles take the
  scatter out and leave 6 % high. **Passed: known.** It is a few per cent on a whole face, far
  under the brick's 17 to 40 %; that movement is not the radiation solver's.

## Stage C: physics settings for a hot enclosure

Each a paired run on one kiln state. Use 1280 °C for radiation (where the net flux is fragile) and
850 °C for combustion (where the extinction question bites). About 1 h each at the coarse grid.

**C1. Which extinction model is running.** *Done 2026-12-08:* `same-850.out` prints `Extinction
Model: EXTINCTION 1` (no extinction above 600 °C unless oxygen runs out), and that run burned 302.8
of the fuel's 302.8 kW in the kiln. No paired run is needed.

**C2. Radiation update and angles.** 1280 °C: `TIME_STEP_INCREMENT=1, ANGLE_INCREMENT=1`; then 400
angles. Check: heat to brick and to files; its swing. Pass: the brick's heat steadies or moves within
the seed spread. Also the left-right lean (the forum's "asymmetry due to the radiation solver").
Cost: "increases significantly"; perhaps 2 to 3 h each.

**C3. `PATH_LENGTH`.** 0.3 and 1.0 m against 0.5 m, at 1280 °C. The guide asks for this sensitivity.
Pass: heat kept within a few per cent; else carry the range as an uncertainty.

**C4. `RADTMP`.** Set to the case's temperature against the default 900 °C, at 1280 °C.

**C5. `RADIATIVE_FRACTION`.** 0 (today) against 0.35 with `C_MIN=1.0`. Also the guide's check on
−Q_RADI/HRR from `_hrr.csv` across two grids.

**C6. Wide band.** `WIDE_BAND_MODEL=T` once at 1280 °C with no soot (gray over-emits for clean
flames). Cost unknown, "significantly" more.

**C7. Soot.** Only after the yield is settled: the notes disagree on whether the User Guide's 0.015
is for wood (citing Tewarson) or heptane. Read UG PDF p216 once. Owner: none if the page says wood.

**C8. HVAC leaks for bricked inlets and a damper slot.** Replace the 2 to 4 cell holes in `brick-500`
and `damp-500` with HVAC leaks or ducts. Needs a sourced loss coefficient (**NOT FOUND** for bricks
or slots); until then, a labelled choice, run as a pair against the holes.

Not yet: conducting walls (MATL with ramps, `RAMP_T_I` from the 1-D profile) and ware as `HT3D`
pieces. Worth it once A and B are done; it turns the fixed-face snapshot into a short transient.
*2026-12-09:* a face that takes its own temperature needs no conducting wall when what it loses
outward is small beside what crosses it: FDS's `ADIABATIC` surface does it in one line, and the
fast-fire case's fireboxes are cut so (D1). That is the settled end of what a conducting wall
would reach, less the wall's own loss; it is not a transient, and the chamber's faces and the
ware stay held at the 1-D model's temperature, which is the state being checked.

## Stage D: check against the reference material

These are whole-firing figures, and FDS gives about one minute of a firing. Most of them test the
1-D model fed by FDS (for example the 1-D model with FDS's draw, as `tighter.py` does), not FDS alone.
Where a check tests FDS directly it is said.

**D1. Build the fast-fire kiln as a case.** Olsen's figures give the chimney (9 × 9 in, 14 ft), exit
flue (9 × 7½ in), inlet flues (4½ × 13½ in), grate and fireboxes (Figs 5-35 to 5-39, p.204). The
kiln is being modelled brick by brick (`resolved/fast_fire.py`, started 2026-12-08), and a laid
brick is already a block on the kiln's axes, which is what FDS takes: the case's solids can be the
brick list itself, on cells that divide the brick (1½ in across and along; 1¼ in up, or the
courses snapped). It needs its heat model first (the two fireboxes, `stoked.py`), since a case is
cut at a state of the 1-D firing. Cost: tool work, then 1 to 2 h a state. The open question of which version Anderson Ranch built
(sea-level or altitude) has to be answered or carried as a choice.
*2026-12-08:* the kiln is laid through its door, bag walls, first shelves and chimney (574 parts),
and its heat model is written (`resolved/fast_fire_heat.py`). What is left for D1 is the tool
work: `fds.py case` cuts a groundhog only.
*Later the same day:* the tool work is done. `fds.py case examples/resolved/olsen-fast-fire.yaml
<name>` cuts the case from the brick list (`write_laid_case`): each of the 575 blocks one
obstruction on cells of 1½ by 1½ by 1¼ in, the arch in steps from its bricks' outlines, the
liners a cell thick, three meshes to a foot over the kiln and a fourth round the chimney above
(212,562 cells). As cut, every opening has the kiln's own area (mouths 337½ sq in, inlet flues
121½, exit flue 67½, flue 81) but one: the space under the first shelves is 67½ sq in where
the kiln's is 85½, the bag walls and the shelf each rounding to the grid. The mouths are open
and FDS finds the air; no inlet hold or damper is cut yet. The Anderson Ranch question does
not arise for this case: it is the book's sea-level kiln as printed.
*Run 2026-12-09* (`ff-1285`, then the pair `ff-closed` and `ff-mouth`; record §5.7): cone 10,
air ratio 0.9, mouths open. FDS draws 16 % less air than the 1-D model (239 against 284 kg/h),
its gas is within 45 °C from the chamber to the chimney's top, and nothing comes down the
flue. **Passed as a case that runs and reads; not yet a check of the heat kept.** The case
holds the fireboxes' faces at the ware's temperature up to the open mouths, where they give
77 to 94 kW away, and about 80 kW leaves by the mouths (the 1-D model leaves that out). Until
the fireboxes' faces find their own temperature (stage C, conducting walls) "kept" is not
comparable. Found on the way: where the grate rests in its firebox is not drawn; the tool
takes it as `grate=closed|mouth`, and it moves the chamber's heat by 18 % and the air by 1 %.
Next for this kiln, in order: a reading on each mouth's plane (radiation apart from hot gas),
a second seed, an inlet hold and a damper (for D2's states).
*Later on 2026-12-09, after the owner's answers:* the tool work of that list is done, and the
fault found above is mended without waiting for stage C: each firebox face is cut as FDS's
adiabatic surface (it finds the temperature at which it takes and gives nothing:
`fireboxes=own`, the choice unless told), so the fireboxes no longer feed the mouths. Each
mouth is read for the gas going out, the heat it carries and what radiates out; each mouth can
be part covered (`inlets=0.5`) and the flue dampered (`damper=0.5`), and a settled state is then
the 1-D model's through the same openings; the grate is against its firebox's closed end
unless told (p.204's text, which the owner had followed; Fig. 5-36 draws it midway,
`grate=centre`). The bag walls are laid as Fig. 5-35 draws them, open in one place in each
upper row. Runs, record §5.8: `ff-back`, then `ff-half`, `ff-damp` and the groundhog's
`open-850` (record §6 item 7). Still wanted: a second seed.
*`ff-back` read:* **the heat kept is now a check, and passes in kind.** The chamber's faces and
shelves take 43.5 kW where the 1-D model's share for them is about 50 (86 %), on 89 % of its
air; the mouths lose 13 to 21 kW (5 to 8 % of the fuel's heat) where the held-face cases had
80.
*`ff-half`, `ff-damp` and `open-850` read (2026-12-09, record §5.8 and §6 item 7):* **both of
the 1-D model's claims about the holds pass.** Half of each mouth covered: FDS's air 99 % of
wide open (1-D 99.7 %). Damper half in: 74 % (1-D 78 %). What the 1-D model does not have:
with the mouths wide open warm gas leaves under the lintels (a fifth of what comes in; a third
with the damper half in, the chamber then 4 Pa over the room), and a half cover stops it and
gives the chamber 5 kW. The groundhog at 850 °C on its chimney's whole draw has nothing
coming down the flue: step A6's question is answered for a kiln with flame in its chamber.
The two holds together (`ff-both`): the air is the damper's (73 %), the spill stops (8 kg/h
where the damper alone had 93) and the chamber takes 30.3 kW where it took 24.9.
Still wanted: a second seed, and FDS given the fuel for its own air (the comparison of heat
kept under the damper carries a richer fire than set).
*Both run 2026-12-10 (record §5.9, `ff-back-s2`, `ff-own`, `ff-damp-own`).* Two seeds of
`ff-back` agree to 1.3 % on the air, 0.6 kW on the heat to the chamber and 6 °C on every gas
temperature, the chimney's top included, so the half cover's 5 kW and the damper's fall are
far outside one run's noise. With the fuel sized to FDS's own air (air ratio 0.92 and 0.94
where the first cases ran at 0.80 and 0.76) the same heat burns inside, 20 kW less burns
outside and the chamber takes 1.7 kW more; the damper half in still leaves the chamber 58 %
of its heat on 75 % of the air, so that fall was not the richer fire. D1 is done as far as
these grids go; what is left of it is the grid itself (stage B's "Then").

**D2. The two firing logs.** Anderson Ranch (book p.142, about 10 h to cone 10 everywhere, 8600 ft,
damper by quarters, second firebox at 760 °C) and the p.309 log (4 h 45 min, damper by temperature,
docs only: its page is not in the repo's PDF). Test: the 1-D model's firing, with and without FDS's
draw, against the heat-up curve. FDS's part: one or two states (say 760 °C with the damper half open)
checking that the kiln draws the air the log's climb needs.
*The 1-D half done 2026-12-08 for the p.309 log* (the page is in the repo's PDF after all: PDF
page 264). `stoked.fire` takes a logged curve to follow (`follow=`, `stoked.curve`), and the
fast-fire's file holds Table A-1's 17 readings under `printed`. The model keeps to every reading
but the first on 26 to 63 % of the chimney's air, and the damper opening it wants agrees with the
log's "¾-closed" start (0.18 to 0.30 of the flue) and is narrower than the log's from there
(`olsen-fast-fire-figures.md`, "The heat and the draft"). Pass in kind: the log is within the kiln,
as the book says ("This time is slow"). The Anderson log is another size of kiln and is not done.
*The FDS half done 2026-12-10* (record §5.9; `log-720`, `log-900`, `log-1235`: the kiln at the
minute the log has the ware there, the 1-D model's fuel, the mouths wide open, the flue dampered
as the log says in whole cells, FDS finding the air). **Passes in kind where it can be asked.** At
900 °C with the damper half open FDS draws 217 kg/h where the fire following the log takes 211,
and the two models have the same fire and agree on the chamber. At 720 °C with a third open (the
log's quarter cannot be cut: the flue is six cells deep) it draws 160 against 199, the fire at
air ratio 1.0 and still burning out in the kiln. At 1235 °C with two thirds open it draws 255
against 132: the 1-D half's "the log's damper is wider than the model needs", now with a solver's
own air, so it is not the handbook's fittings; on the model's fuel the chamber gives heat back
there. The wood that would use that air is 1.9 times the model's at that minute, the size of the
book's quarter cord against the model's 236 lb (Derived, not tested). With the damper a third
open and the mouths wide, two fifths of what comes in at the mouths goes out again under the
lintels. Still wanted: the same three points with each mouth half covered, and `log-1235` on
1.9 times the fuel, which would say whether the kiln then holds its climb.
*Both run 2026-12-11* (record §5.9's last part; `log-720-half`, `log-900-half`, `log-1235-half`,
`log-1235-wood`). Half covering the mouths leaves the air the same within 1 % at all three points
(157.9, 215.5, 253.3 kg/h): the damper and chimney set it. The cover stops the gas going out under
the lintels (114, 79, 61 kg/h down to 9, 6, 3) and the chamber keeps 7 to 9 kW more. On 1.9 times
the fuel the chamber at 1235 °C takes 41.5 kW where it gave back 14.1, against the 38.3 kW the
log's climb wants in the whole kiln; the fire is then at air ratio 0.8 on 220.5 kg/h, with 27.7 kW
burning outside the kiln. So the kiln holds its climb on about twice the model's wood, through the
log's damper. A fitted case, not a test (the 1.9 came from FDS's own air), and the p.309 log's
4 h 45 min above is the whole log: cone 10 is down four hours in (corrected 2026-12-11).

**D3. "less than a quarter of a cord … for a 3½ to 4-hour firing" (p.143).** Tests the 1-D model's
fuel and time. Note it conflicts with the Anderson log's 10 h; say which firing a check is against.
The quarter cord has no species or weight: a range, not a number.
*Done 2026-12-08:* held to 3½ h the model burns 186 lb of wood as stoked, a quarter to four tenths
of a quarter cord (2,000 to 3,000 lb a cord). It does not contradict "less than"; the print gives
no lower figure, so the check is one-sided. Flat out the model reaches cone 10 in 1.45 h, against
the book's fastest, 1 h 55 min at 6000 ft (p.309): three quarters of it, on the side that what the
model leaves out would put it. (Later the same day the bag walls' third row was laid, as Fig. 5-35
draws: with it the figures are 193 lb, 1.53 h and four fifths, and the logged firing takes 27 to
65 % of the chimney's air. The ledger has the current ones.)

**D4. "All hard bricks … 12 to 14 hours" for 40 ft³ (p.143).** Tests the 1-D model's wall heat
storage, not FDS.
*Done in kind 2026-12-08, and tried again 2026-12-09.* No kiln in the repo is the 40 ft³ one the
sentence is about, and the fast-fire is a third of it, so the print's hours are not a figure to
meet. What the model can show is the direction and its size: the fast-fire's chamber and door in
the foundation's firebrick reach cone 10 flat out in 6.85 h where the insulating build takes about
1½ (4.7 times; `olsen-fast-fire-figures.md`, "In hard brick"), and the chamber alone in firebrick,
the door left insulating, takes 4.42 h against 1.48
(`sweep.py examples/resolved/olsen-fast-fire.yaml "chamber.material=ifb-k23,firebrick-medium-duty-smithfield"`).
Hard brick costs three to five times the hours in the model. A check against the print's own
12 to 14 h needs a 40 ft³ kiln modelled: not done.

**D5. The groundhog's cool back** (p.75, p.113). Tests FDS directly, in kind: front against back and
the bottom of the back side walls. Today's front-to-back 2 to 2.7 agrees in kind. After A and B,
report it with the seed spread. A pass is "cool at the back, bottom, sides", not a number.

**D6. Olsen's draft speed, 4 to 5 ft/s after about 2000 °F** (p.79–80). Tests FDS directly: the
chamber's mean gas speed at 1100 °C and up. Rule of thumb, docs only.
*The 1-D half done 2026-12-09* (the page read: the rate is timed by smoke over the gas's whole
path, Fig. 3-13's 45 ft in about 10 s, so it is path length over transit time, not a speed in the
chamber). It is a check in both stoked kilns' reports. With nothing held back the groundhog's gas
goes its 18 ft at 9.5 ft/s at cone 10 and the fast-fire's its 27 ft at 11.3 ft/s: **differs, about
twice the book's on both.** A kiln at the book's rate takes 40 to 47 % of the air the model's path
can draw. FDS's 13 to 16 % less air closes a small part; the rest is the firer's hold or resistance
no model here has (record §6 item 12). The FDS half needs the gas's transit time (a tracer let in
at the firebox and timed at the chimney's top), not a mean speed: not done.

**D7. The design rules** (firebox floor 10 × chimney section, +20 % fast-fire; chimney height; inlet
= exit = chimney section). FDS can say whether a kiln built to the rule draws its air at the top
without being pushed (record §5.2 at 1280 °C: it did not).

## Stage E: what would make it useful to a potter, and what is out of reach

Once A to C are done:

- **Maps of where the heat goes** for a given setting: heat to each piece, row and file, with the seed
  spread, as a picture over the kiln's plan. Today's tool has rows and files.
- **A bag wall, or moving the exits** (Hart Square's fix: exit flues equally spaced along the back
  wall): paired runs, setting against setting.
- **Inlet and damper settings**: which opening gives a given air at a given minute, and how even the
  kiln is each way (the record has 1.9, 2.6, 3.6 front-to-back for open fire, damper and bricks).
- **The setting itself**: wider lanes, a lower setting, wads closing lanes.

Out of reach: a whole firing in FDS (ten seconds cost an hour); a reducing atmosphere's CO and H₂ in
FDS with any validation; stoking pulses and ember beds as anything but a prescribed fuel flow; curved
brickwork except in steps (GEOM is beta).

## Data worth asking for, cheapest first

1. **For the owner:** was a groundhog held back early by bricks alone with nothing on the chimney?
   (Record §6 item 7.) And the setting's layout: last row to the exit wall, wads, bag walls.
2. **The door's place** in Meaders's kiln: centred or off to one side, and by how much.
3. **Wood per stoke and its moisture** on a fast-fire (kitchen scale and a moisture meter).
4. **The damper's size and kind** on a fast-fire, and the Anderson kiln's flue sizes.
5. **Cone packs front, back, top and bottom**, with the time each fell, on a groundhog or fast-fire.
6. **Outside wall temperatures** with an infrared thermometer, through one firing.
7. **Draft at the chimney's foot** with a manometer (0.001 in WC resolution) and the stack gas
   temperature with a thermocouple, at a few points in a firing.
8. **Flue O₂ or CO** with an oxygen probe through a firing.
