# Using FDS better: what its guides and its validation record say for a kiln

Written 2026-12-08. The owner asked for "a round of deep research on using this tool [NIST FDS
6.11.2] better", and a plan of small steps that can be checked against the reference material.
The owner also said of the last result, one side of the ware taking 1.5 times the other side's
heat: "The left to right difference makes no sense." This note collects what FDS's own guides,
its validation record and the published work say, set against how the project runs FDS now
(`scripts/modeling/fds.py`, `write_case`; the record of the runs is `fluid-dynamics.md`). The
plan itself is kept separately as a draft.

It is written from five research notes made the same day (kept under
`scratch/research_notes/FDS for kiln flow modelling/`), checked against each other, and from
what was run and read in the main session on 2026-12-08.

Marks: **Read** (read in the source named), **Snippet only** (a search summary, not read),
**Derived** (working shown or described), **Run** (run here), **NOT FOUND**. Each claim keeps the
mark its note gave it. In the reference-data table, **Docs only** (the note's own mark) means the
figure is in the repo's notes but its book page was not opened. "From memory, unverified" in a note is kept as that, and nothing is built
on it.

Abbreviations: **UG** FDS User Guide 6.11.2 (printed page = PDF page − 34); **TG** Technical
Reference Guide vol. 1; **VAL** Validation Guide (book page = PDF page − 56); **VER** Verification
Guide (book page = PDF page − 32). Pages are printed (book) pages unless a PDF page is named.

## Short answer

1. **The left-to-right lean has a cause in the model's own geometry.** The door and the inlets sit
   2.75 in left of the centre line (a labelled choice), the exits average 1 in left, and as cut
   the inlets' middle is 2 in left with no inlet in the right-hand outer lane past 25.5 in. More
   cold air enters on the left, and the left files took less heat in all three runs that measured
   it. The published work on confined jets says a small offset gives a preferred, repeatable side,
   not a random one. Two test runs confirm it: with the kiln mirrored the lean changed sides, and
   with the kiln made the same on both sides it went (the two halves within 3 %).
2. **At two to six cells across, FDS gets one opening's pressure loss wrong by a quarter
   under to twice over, by the opening's shape** (run here 2026-12-09 on FDS's own orifice
   test and two cases added to it: "FDS's tests at this project's cells" below). A hole in a
   thin plate loses 1.25 to 2 times what it should; a flue with an entrance and an exit, 1.5
   to 1.75 times; a hole through a thick wall, 0.72 to 0.82 (and 0.67 at forty cells,
   2026-12-11: this one is not the grid's but FDS's, which lacks the sharp edge's measured
   loss on any grid in reach; see the table below). That is the size of the
   project's "FDS draws 11 to 25 % less air than the handbook", so that finding is no
   evidence against the handbook, and is not shown to be the grid's either. The errors run
   both ways in one kiln (thin covers and flue ends too tight, holes through walls too
   easy), so the whole air can agree with the 1-D model's by cancelling: judge it by parts. A thin plate's
   hole still loses 18 % too much at ten cells and 7 % at twenty. As this item stood before
   those runs:
   **FDS's only validated stack flow runs low, and coarse cells make a buoyant duct draw less.**
   The Bouchair solar chimney: FDS's mass flow bias is 0.66 (VAL Table 16.1). FDS's own heated
   vertical duct draws 15 % less at 2 cm cells than the correlation, and 9 cells across is that
   case's 2 cm. Both point the same way as the project's "FDS draws 13 to 25 % less air than the
   handbook". The project's grid test at the openings (three to six cells, same air within 5 %)
   does not reach this: the flue and chamber were not refined in it.
3. **The pressure solver is hitting its iteration cap, and the worst errors sit on the mesh
   cuts.** The `.out` shows 10 iterations (the default cap) and 0.13 to 0.28 m/s velocity error
   early on, 0.015 to 0.024 m/s later, worst on the cuts that cross the chamber. The guide's remedy
   is a tighter tolerance or the `UGLMAT` solver, which is exact at mesh and solid boundaries.
   `fds.py read` now prints this from the `.out` for the stretch it averages (2026-12-08): on
   `seed1-850`, 19 of the 55 printed steps stopped at the cap, all of them before 7.5 s; over 7.5
   to 15 s none did, and the worst velocity error was 0.024 m/s. So the averaged half is inside
   the solver's own tolerance at its cap, and the start is not. Run once with `UGLMAT` on the same
   case and seed (`uglmat-850`), the kiln's figures moved by no more than three FFT runs differ
   among themselves, at 1.8 times the wall time: the FFT's error does not show at this grid, and
   FFT stays ("The pressure solver and the mesh boundaries" below).
4. **The open boundary is 18 in above the chimney's top.** The guide asks for "a few meters"
   beyond an opening whose flow matters, and says OPEN is ill-conditioned for flow parallel to it.
   The cold gusts in the flue's top 2 to 3 ft are on the inflow side of that boundary: a numerical
   suspect before a physical one. Tested 2026-12-09 (`tall-850`, 60 in over the top, against two
   runs at 18 in): the gusts did not shrink, they grew, and nothing below the chimney's top half
   moved by more than two seeds differ. The boundary is cleared; 18 in stays
   (`fluid-dynamics.md` §5.6).
5. **Average with FDS's own statistics and measure the noise.** FDS can keep a running average and
   an RMS on every device, and `RND_SEED` changes the initial noise. One case run twice with two
   seeds gives the spread every reported number should be read against. Done for the 850 °C case
   (2026-12-08, "The noise of one run" below): the whole kiln's figures repeat to 1 %, a file's or
   a row's heat to 0.2 to 0.9 kW, and the chimney's top half does not repeat at all. The devices'
   own running averages are still to write.
6. **At 1280 °C the net heat to a face is a small difference of two large numbers.** σT⁴ is about
   330 kW/m²; a 1 % error in incident radiation is the size of the net flux. That alone can explain
   the brick's heat swinging by a third to a half. The radiation solver's angle count and update
   interval, `PATH_LENGTH` and `RADTMP` all need a sensitivity run before that figure is used.
7. **Extinction is not the worry one note made it.** The project runs FDS's default mode, VLES,
   and its `.out` prints `Extinction Model: EXTINCTION 1` (**Run**, `same-850.out`, 2026-12-08):
   no extinction above 600 °C unless oxygen runs out. One note said the project runs
   `EXTINCTION 2`, which can quench burning at 850 °C; it does not.
8. **Validation numbers are wide for local heat flux.** Wall heat flux: bias 0.90, model scatter
   0.54. Wall temperature: bias 1.12, scatter 0.17. Integrated and time-averaged quantities are
   tighter. The project's whole-kiln heat-kept agreement is an energy balance and sits on the
   tight side; per-file and per-row heats sit on the wide side.
9. **There is no measured kiln flow to check FDS against.** No published FDS or CFD of a potter's
   kiln at stoneware temperature with measurements was found. The repo's checks are whole-firing
   figures (times, fuel, cones, a cool back), so most of them test the 1-D model fed by FDS, not
   FDS alone.

## The left-to-right lean

**What was seen** (**Run**, `fluid-dynamics.md` §5.4). At 850 °C the two right-hand files of ware
took 1.5 times the two left-hand ones, "steadily from the sixth second", with the gas down the two
side lanes equal (70 and 69 kg/h). At cone 10 on the coarse grid the files were within a quarter of
each other (15.1, 17.4, 18.6, 16.6 kW, left to right); on the finer grid (four cells a lane) the
right-hand files took 1.4 times the left (11.2, 15.4, 19.4, 17.3 kW). The record then said the kiln
was "the same on both sides to an inch". It is not.

**The cause in the geometry** (**Read** in the design file, **Run**, 2026-12-08):

- `examples/resolved/meaders-groundhog.yaml` puts the door's middle 2.75 in left of the centre line.
  It is a labelled choice: the record scales the offset 1.5 to 4 in off the figure.
- The air inlets go with the door. The seven exit flues' places average 1 in left.
- As cut on 1.5 in cells, the six inlets stand at −27 to −22.5, −19.5 to −15, −12 to −7.5, 1.5 to
  6, 10.5 to 15 and 21 to 25.5 in from the centre line. Their middle is 2 in left. The right-hand
  outer lane has no inlet beyond 25.5 in, where the left has one to 27 in.
- So more cold air enters on the left. The left files took less heat in all three runs that
  measured it. Noise would not put the lean on the same side every time.

**What the literature says about a small offset** (`published-practice.md` §4):

- A symmetric sudden expansion breaks symmetry above a critical Reynolds number into two mirror
  solutions (arXiv 2103.02793, p.2, **Read**; critical Re about 53 for a 1:3 channel, p.11,
  **Read**).
- With a small step-height offset, ε = 0.02 to 0.06: "there is no critical Reynolds number of
  symmetry breaking. The flow is asymmetric even for the low Reynolds number of 30"; "by giving a
  small asymmetry near the expansion, the direction of attachment of flow could be biased" (p.15,
  **Read**); "short recirculation always forms on the wall closer to the inlet" (p.19, **Read**).
- **Derived** (the note's): an offset of 70 mm in a 1.5 m chamber (0.09 of the half-width) is the
  kind of imperfection that removes the pitchfork, so the literature expects a preferred,
  repeatable side. These are laminar results at Re 30 to 200. How far they carry to a turbulent,
  buoyant kiln is not established.

**What FDS's guides and developers say about symmetry:**

- FDS starts every run with a little noise "to prevent the development of a perfectly symmetric
  flow"; `NOISE_VELOCITY` default 0.005 m/s; `NOISE=F` turns it off; `RND_SEED` on MISC changes
  the seed (UG §20.4.1 p.321, **Read**).
- "an LES model does not compute a time-averaged solution … there is no time-averaged, symmetric
  solution. Putting a MIRROR boundary along the centerline of a fire plume will change its dynamics
  entirely" (UG §7.4.2 p.58–59, **Read**). Do not halve the kiln with MIRROR.
- FDS's symmetry verification tests (VER §8.1.1–8.1.3 p.97–99, **Read**) are coding checks with
  gravity, stratification, convection and noise turned off (velocity asymmetry 1e-3 single mesh,
  1e-4 MPI). No test shows a buoyant turbulent flow with noise on staying symmetric. VER §8.2: three
  ways of building the same duct give flows "only the same in a time-averaged sense".
- Jason Floyd, FDS-SMV forum, "Mass balance in the FDS" (**Read**): a user's symmetric case went
  lopsided even with `NOISE=.FALSE.`; MIRROR is "not advisable since for an LES code that will
  impact the computed entrainment"; update all radiation angles every step to "avoid adding an
  asymmetry due to the radiation solver"; "Any slight roundoff error at the limits of machine
  precision will eventually result in a loss of symmetry."
- The radiation solver by default updates every 3 time steps and sweeps the angles in 5 groups,
  a full update every 15 steps (`TIME_STEP_INCREMENT`, `ANGLE_INCREMENT`; UG p.200, **Read**).
- **NOT FOUND:** whether a symmetric LES case's long time average is expected to come out symmetric.

**Two things in the tool itself** (**Run**, 2026-12-08):

- `fds.py` snaps each opening's edge to a cell with Python's `round()`, which sends ties to the even
  cell. A mirrored pair of openings can land a cell apart. Found while cutting the mirror case.
- The four meshes are slabs cut across the kiln's length (front to back), so no mesh boundary runs
  left to right. The mesh cuts cannot by themselves make a left-right lean.

**The two tests** (**Run**, 2026-12-08; the 850 °C case, 253,440 cells, 15 s, averaged over 7.5 to
15 s; each file's heat moves ± 0.4 to 0.7 kW over the window):

| Case | Heat to the files, left to right, kW | Right pair over left pair |
|---|---|---|
| `rows-850`: as designed, the door 2.75 in left | 6.0, 8.1, 10.3, 10.6 | 1.48 |
| `mirror-850`: the same kiln mirrored left for right | 10.4, 9.8, 8.3, 6.7 | 0.74 |
| `same-850`: door centred, inlets and exits in mirrored pairs | 8.1, 10.2, 10.3, 8.4 | 1.03 |

- The lean changed sides with the kiln, at about the same size (1.35 against 1.48), and it went when
  the kiln was made the same on both sides. So it is the geometry's: the side with more inlet takes
  less heat. It is not the rounding of openings, the radiation sweep or the pressure solver, which
  do not change with the mirror.
- In the symmetric kiln the two outer files take a fifth less than the two inner ones.
- Little else moved: air 429, 431 and 429 kg/h; heat kept 149, 152 and 154 kW; the first row 17.0,
  18.0 and 18.6 kW; gas down the two side lanes equal in all three (68 to 70 kg/h a side).
- One run each. Three runs of the symmetric kiln ("The noise of one run" below) put the pair ratio's
  noise at 0.04, so both leans are ten times the noise, and 1.35 against 1.48 is more than noise
  alone. The two cases were not cut as mirror images to the cell (the rounding above), which may be
  the rest; it was not tested.

So the lean was the model's answer to a door set 2.75 in off centre, a choice the figure does not
fix (the record scales it 1.5 to 4 in). Whether a real groundhog fires hotter on the side away from
its door is a question for a potter; no source in the repo says.

**The owner's decision (2026-12-08):** "the door should be modeled as centered and symmetric". The
design file now has the door on the centre line, the inlets with it, and the exits' row moved 1 in
right (its spacings kept; a labelled choice), so a case cut from it is the `same-850` kiln but for
the middle exit, which the grid's centre line puts half a cell right where that test had it half a
cell left. Every run named above and in `fluid-dynamics.md` up to that day has the door 2.75 in
left.

### The noise of one run

**Run**, 2026-12-08. Three runs of the symmetric kiln at 850 °C (253,440 cells, 15 s, averaged over
7.5 to 15 s): `same-850` (FDS's own seed, the middle exit half a cell left) and `seed1-850`,
`seed2-850` (cut from the centred design with `RND_SEED` 1 and 2, the middle exit half a cell
right). The spread is the largest less the smallest.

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

- The whole kiln's figures (air, fire, heat kept, the chamber's gas, the fall across the setting, the
  gas over and beside the setting) repeat to 1 %; the pressures under the room to about 1 Pa in 20.
- A file's or a row's heat repeats to 0.2 to 0.9 kW: 2 to 5 % for the first three rows, 4 to 9 %
  for the files, 12 to 15 % for the last two rows. Under 1 kW (a tenth) between two files or two
  rows is noise on one 15 s run.
- The symmetric kiln has no lean: 1.03, 0.99, 0.99. The sign of the last few per cent goes with the
  half cell the middle exit stands off centre; three runs do not make that a finding.
- The chimney's top half does not repeat: its upper two pieces differ by 45 and 99 °C, the heat to
  its faces by a quarter, the outside air coming down at its top by a factor of two. That is the
  region the open boundary 18 in above the top reaches (Short answer 4). The chamber does not feel
  it: the air repeats to 0.3 %. (With 60 in over the top it repeats no better: the gusts are the
  flow's own, in a wide flue with slow gas, and a 15 s window does not average them.)
- Three runs at one temperature and one grid. The spread at cone 10, on the finer grid, or with the
  inlets open and not held, is not measured; the heat to the brick there swung by a third to a half
  within one run, which is a different and larger thing.

**Run**, 2026-12-10: the fast-fire kiln at cone 10, mouths open and FDS finding the air, on two
seeds (`ff-back`, `ff-back-s2`; 212,562 cells, 15 s; `fluid-dynamics.md` §5.9). The air differs
by 3.4 kg/h (1.3 %), what burns in the kiln by 2 kW (1 %), the heat to the chamber's faces and
shelves by 0.6 kW (1.4 %), the heat to the chimney's faces by 0.3 kW, every gas temperature in
the chamber and up the chimney by 6 °C or less, the pressure at the chimney's foot by 2 Pa in
28. **This chimney's top half repeats** (903 against 906 °C in the top piece), where the
groundhog's did not: its gas rises at 5 to 6 m/s and nothing comes down. So "the chimney's top
half does not repeat" is a rule for a wide flue with slow gas, not for every kiln. Two runs give
a spread, not a distribution: treat under 1 kW of heat or 2 % of air between two fast-fire runs
as noise.

## How far FDS's outputs can be trusted

### The Validation Guide's bias and scatter

VAL Table 16.1 p.1227–1228 (**Read**). Bias is model over measurement (above 1: FDS high); σM is the
model's relative scatter, σE the experiments'.

| Quantity | Sets | Points | σE | σM | Bias |
|---|---|---|---|---|---|
| Hot gas layer temperature, natural ventilation | 18 | 349 | 0.07 | 0.11 | 1.05 |
| Hot gas layer temperature, forced ventilation | 6 | 158 | 0.07 | 0.18 | 1.16 |
| Plume temperature | 16 | 480 | 0.07 | 0.42 | 0.98 |
| O₂ concentration | 13 | 316 | 0.08 | 0.17 | 1.00 |
| CO concentration | 8 | 172 | 0.19 | 0.66 | 1.29 |
| Compartment over-pressure | 5 | 187 | 0.21 | 0.21 | 0.94 |
| Surface (wall) temperature | 10 | 1275 | 0.07 | 0.17 | 1.12 |
| Surface (wall) heat flux | 15 | 976 | 0.11 | 0.54 | 0.90 |
| Target heat flux | 21 | 1541 | 0.11 | 0.51 | 1.07 |
| Velocity | 13 | 554 | 0.08 | 0.25 | 1.06 |
| Mass flow rate (Bouchair solar chimney only) | 1 | 40 | 0.06 | 0.06 | **0.66** |
| Heat release rate | 8 | 74 | 0.08 | 0.28 | 1.02 |

How to use them (VAL ch.4 p.184–187, **Read**): the metric is the difference between peak values
of time-averaged histories, as a rise above ambient; the true value is distributed as
N(M/δ, (σM·M/δ)²); the scenario must have "comparable physical parameters" and comparable numerical
ones. Point, near-field and instantaneous quantities are less accurate; surface temperature is less
error-prone than heat flux because it is "a time-integral of the latter".

**Derived** (the note's): at 2σ, a local wall heat flux is good to about ×/÷ 2 to 3; a gas
temperature rise to about ±22 %; a point velocity to about ±50 %. Pressure validation spans 1 to
1000 Pa (VAL Fig. 10.26 p.709, **Read**); the kiln's 3 to 25 Pa is within the range.

**What this means for the project's findings:**

| Finding (`fluid-dynamics.md`) | Kind of quantity | Read against the table |
|---|---|---|
| Heat kept agrees with the 1-D model within 1 to 2 % (150 to 1000 °C) | domain energy balance | Tighter than any pointwise statistic; supported as a balance, not as a validation of either model |
| Chimney gas temperatures within 20 to 40 °C | volume-mean gas temperature | Of the order of the hot-layer bias at kiln temperatures; good agreement, not proof |
| Front half takes 2 to 2.7 times the back half | integrated face heat flux | Wall heat-flux scatter 0.54 is pointwise; integrals over many faces are tighter, by how much is NOT FOUND |
| Right files 1.5 times left | integrated heat flux, one run | The off-centre door's: it changed sides with the kiln mirrored and went with the kiln symmetric (see the lean). Ten times the noise of one run (three runs of the symmetric kiln: 1.03, 0.99, 0.99) |
| Heat to the brick at cone 10 moves 17 to 40 % | integrated net flux at 1280 °C | Expected to be fragile (radiation section) |
| FDS draws 13 to 25 % less air than the handbook | mass flow in a stack | The only stack validation, Bouchair, is biased 0.66 the same way; but that cavity is driven by panels 10 to 40 °C over the air and is filed under convective heat flux, so its bias may be the wall's heat to the gas and need not carry to a flue filled by a fire (2026-12-11) |

### The experiments nearest a kiln

- **Bouchair solar chimney** (VAL §3.9 p.25; §12.5.1 p.1006–1012, **Read**). A 1.6 × 1.8 × 2.0 m
  room; a 1.4 m wide inlet slot 0.1 or 0.4 m high into a 1.5 m wide cavity between panels 0.1 to
  1.0 m apart, 10 to 40 °C above ambient; 40 configurations; mass flow about 0.07 to 0.2 kg/s. FDS
  under-predicts: bias 0.66, σM 0.06 (Fig. 12.139; all points on the 0.66 line on the rendered
  figure). No commentary. Grid not stated (**NOT FOUND**). The only buoyancy-driven duct flow in the
  validation set, near ambient temperature.
- **Steckler compartment** (VAL §3.92 p.132; §8.12 p.521, **Read**). A 2.8 × 2.8 × 2.13 m room, a
  door or window, a 30 cm methane burner at 31.6 to 158 kW, ceramic fibre walls; 5 cm cells, D\*/δx
  5 to 9. Part of the pooled velocity statistic (bias 1.06, σM 0.25). "relatively minor changes in
  the velocity boundary conditions at the edges and bottom of the door soffit can have a noticeable
  impact on these results." A Steckler-only statistic: **NOT FOUND**.
- **Under-ventilated enclosures, NIST RSE 2007 and FSE 2008** (VAL §3.58 p.87; §9.5.4–9.5.5,
  **Read**). Small rooms with 190 to 425 kW fires, gas to 1250 to 2000 °C on the plots; two-step
  chemistry; CO bias 1.29, σM 0.66. Burning outside the opening validated separately: **NOT FOUND**.
- **SP AST** (VAL §11.2.5 p.802, **Read**): a compartment with a 450 kW propane fire, D\*/δx 14.
  A true high-temperature furnace test with hot walls: **NOT FOUND** in the guide.

### Verification tests on the things a kiln does

| Property | Test (VER) | What it shows (**Read**) | Bearing on the project |
|---|---|---|---|
| Buoyant duct (stack) | §5.7.4 heated vertical duct `hot_chimney` p.68–69 | 0.18 × 0.84 m, 4 m tall, walls 30 °C in 20 °C air. Correlation 0.0777 kg/s; FDS 0.0808 (5 mm), 0.0755 (1 cm), **0.0660 (2 cm, −15 %)**. h 10.46 / 5.22 / 2.87 against 2.94. Correlation itself ±20–25 % | Coarse cells cut buoyant duct flow. 2 cm is 9 cells across the 0.18 m side; the project's flue is 3 or 6 cells across 9 in |
| Duct friction | §5.1 p.55–58 | Turbulent smooth square duct: f 4.6 to 6.0 % above Colebrook at Nz = 32; rough walls s/H 1e-4 to 0.1 "behave well" | 32 cells across, far finer than the project's |
| Thick orifice | §3.11 p.43–44 | A 2 m duct with a 1 m orifice; Idelchik ζ = 27.4 gives 4.09 Pa; FDS plateau about 4.1 to 4.2 Pa | An orifice resolved by many cells is right; the project's 2 to 4 cell slots are not tested |
| 1-D heated tunnel | §3.10 p.40–42 | Jumps across a heat source match analytic values | |
| Hydrostatics | §8.4 p.102 | 40 m tall, 4 meshes, 10 cm cells, profile matches | Stratification over mesh cuts is right |
| Radiation in a box | §9.2 p.113–114 | One hot wall: about 10 % residual error at 5 cm (20³) even with many angles, under 1 % at 1 cm (100³) | The project's 3.8 cm cells are nearer the 10 % case |
| Energy budget | §7.2.1 p.89 | 1200 kW in a room: out the openings plus into the walls sums to the HRR | The `_hrr.csv` budget can be trusted as bookkeeping |
| Mass conservation | ch.7.1 p.81–88 | CO₂ mass in a duct loop matches | |
| Wall conduction | §11.1 p.179 on | Slab against analytic solutions, Bi 0.1 to 100 | Conducting walls are a verified path |
| Symmetry | §8.1 p.97–99 | Coding checks with noise off | See the lean |

A `stack_effect` case is mentioned on the FDS forum (**Snippet only**); it was not located in the
guide (**NOT FOUND**).

> **Retirement Note (2026-12-12):** NIST FDS 6.11.2 has been retired; see [fluid-dynamics-pilots-r2.md](fluid-dynamics-pilots-r2.md). Stage B verification cases were run (see "FDS's tests at this project's cells" below), establishing that FDS's absolute air uncertainty on kiln grids is **about a factor of 1.5 (low confidence)** rather than ±30 %.

Grid (VER §2.3.1 p.5–6, **Read**): "The grid size is the most important numerical parameter"; the
fall in discretisation error "does not necessarily translate into a comparable decrease in the error
of a given FDS output quantity"; refine "until the output quantities do not change appreciably".

**What these do to the "13 to 25 % less air" finding (historical note prior to Stage B).** The project refined the openings (three to
six cells across) and the lanes (two to four) and found the air the same within 5 % and 0.25 %. It
did not refine the chimney or the chamber as a whole. The heated duct says a buoyant duct at 9 cells
across draws 15 % less than at 36; Bouchair says FDS draws a third less in its one stack test. Both
undercut reading the shortfall as the handbook's fittings being wrong. They do not prove the
reverse: the heated duct is at 10 °C over ambient, and with the setting cut as pieces the gap fell
to 13 % (87 % of the 1-D model's air), which no grid change explains. The handbook-versus-FDS
question stays open until the verification cases are run at the project's cell sizes.

### FDS's tests at this project's cells (Run, 2026-12-09)

Four of the tests above recut with three to twelve cells across (plan stage B; the tables are
in `fluid-dynamics.md` §4.1; `scratch/verify/cases.py` and `read.py`). The inputs for the heated
duct and the friction test are under `Validation/` in NIST's repository, not `Verification/`,
and only the orifice and the radiation box ship in the bundle's `Examples`.

| Test | At this project's cells | Reading |
|---|---|---|
| Thick orifice, the baffle 0.17 to 0.5 of the opening's width (NIST's is 0.4) | Loss over the handbook's: 2.01 at 2 cells across, 1.64 at 3, 1.62 to 1.75 at 4, 1.48 at 5, 1.25 to 1.44 at 6, 1.18 at 10, 1.07 at NIST's 20 | A damper's slab, a mouth's cover, a brick in an inlet: FDS's flow through them is low |
| The same, the baffle twice the opening's width (this project's) | 0.76 at 3 cells, 0.82 at 6, 0.72 at 12, 0.67 at 40 (4.1 million cells, 11¾ h, 2026-12-11) | A hole through a 9 in wall: FDS has the widening at its far end and almost none of the handbook's loss at the sharp edge going in (1 head left for it at 40 cells where the handbook has 6). A fine grid takes FDS further from the handbook, not nearer. The handbook is the one measurement bears out: a sharp-edged opening this long has a measured discharge coefficient of 0.81, the handbook's parts give 0.80, FDS's would be about 0.95, a rounded inlet's (record §4.1, found 2026-12-11). FDS's developers say a sharp entry's narrowed stream wants some 200 cells across (repository issue 10065) and that a known loss belongs on an HVAC duct. So FDS passes about a fifth too much through such a hole at a given pressure |
| A plain stack, 9 in square and 14 ft, its heat fixed (this project's) | Whole loss over the handbook's: 1.76 at 3 cells, 1.49 at 6, 1.38 at 9, 1.29 at 12, 1.19 at 18. Friction right; the entrance 1.7 to 1.0 heads against 0.5; 0.7 to 0.25 of a head still wanted at the exit | A coarse flue is short of draft at its two ends: 75 to 92 % of the flow for the same lift |
| Duct friction | f over Colebrook's: 0.88 to 0.95 at Re 8,500, 0.97 to 1.05 at Re 60,000 and 770,000, with 3 to 12 cells | Small, and on the side of more air |
| Heated duct | 0.83 to 0.84 of the correlation's flow at 3, 6 and 9 cells and with 2:1 cells, h 2.87 to 2.95 against 2.94 | The same on every coarse grid. NIST's finer grids draw more with h 1.8 and 3.6 times too high, so this test alone cannot say a coarse duct is short of draft; the plain stack does |
| Radiation in a box | Flux to the far wall over exact: 1.03 mean, 0.91 to 1.11 at 100 angles; 1.06, 1.00 to 1.08 at 400 | A few per cent on a face, a tenth at a point |

**A rule for cells across an opening, from these:** for a hole in a thin plate, ten for a loss
within a fifth and twenty for a loss within a tenth; with two to five cells the flow through it
at a given pressure is low by a fifth to three tenths, and with six by a tenth to a sixth (one
over the square root of the loss's factor). For a flue with its two ends, eighteen across is
still a fifth over. For a hole through a thick wall no count finds the handbook's loss: forty
across is a third under it, further off than three, so more cells there buy nothing toward
agreement with the 1-D model. A kiln case at these grids should not be used to check the air a kiln draws,
either way. It can still be used for where the gas goes and where the heat lands, with the air
given to it or the fuel set to the air it draws.

The two added cases do not agree on what a coarse entrance does (too much loss from still air
into the stack; almost none from a duct into the thick opening), and why is not read. It is
not the open boundary standing near the stack: with 10½ in of still air modelled round it in
place of 3 in, and 36 in under and over, the stack at six cells reads 3.23 heads against 3.20
(`hsw-6`). **For a stack in still air, 3 in of room beside it and 18 in under it was enough; the
cells across the flue are what cost.** (The same at three cells, `hsw-3`: 3.75 heads against
3.80. The kiln cases' own margins
were tested for the space over the chimney's top only, record §5.6.)

**How to run them.** A case with more meshes than MPI processes stops at once (`ERROR(115)`)
unless each `&MESH` names its `MPI_PROCESS`; NIST's inputs multiply one mesh into 8 or 120. A
case of one mesh wants `run.sh 1`.

## The pressure solver and the mesh boundaries

**What the guide says** (UG §21.1 p.326, **Read**): the FFT solver is exact on each mesh; across
meshes the pressures are matched by repeated solves, leaving "a slight mismatch in the normal
component of velocity at the mesh boundaries", and the same errors "also appear within an individual
mesh at solid, internal boundaries".

| Parameter (on `&PRES`) | Default (**Read**) |
|---|---|
| `SOLVER` | `'FFT'` |
| `VELOCITY_TOLERANCE` | δx/2 (m/s) |
| `MAX_PRESSURE_ITERATIONS` | 10 |
| `PRESSURE_TOLERANCE` | 20/δx² (s⁻²) |
| `SUSPEND_PRESSURE_ITERATIONS` | T (from the table; the text reads as if it must be set) |
| `CHECK_POISSON` | prints the local Poisson error |

Solvers (UG Table 21.1 p.326–328, **Read**): `'ULMAT'` exact at solids, ≤150,000 cells a mesh;
`'GLMAT'` exact at mesh interfaces, "mainly for testing and diagnostics"; `'UGLMAT'` (HYPRE) exact at
both, "CPU-intensive", no global size limit; `'UGLMAT PARDISO'` exact at both, "limited to about 1
million grid cells". On the duct-flow case UGLMAT matched the volume flow "perfectly" in one
iteration with similar wall time (p.329); one case took 1.25 times longer (p.330); "the 'UGLMAT'
solvers are threaded, whereas currently the 'FFT' solver … is not"; "there are cases where UGLMAT is
faster than FFT" (§7.3.12 p.56).

Mesh layout (UG §6.3.4 p.37, **Read**): "closely monitor VELOCITY_ERROR at mesh interfaces … Check
that you are not consistently hitting the MAX_PRESSURE_ITERATIONS … consider increasing this value
to 20 or even 100"; abutting cells of equal area or integral ratios; refinement no more than 4:1;
`CHECK_MESH_ALIGNMENT=T` with `T_END=0` checks without running. The `TUNNEL_PRECONDITIONER` (§21.3)
needs meshes end to end along x and no OPEN sides: it does not fit this case.

**What the project does now** (**Read**, `rows-850.fds`, `.out`, `_cpu.csv`): no `&PRES` line (FFT,
defaults). Four meshes `IJK=48,15,88`, cut at y = 0.381, 1.524 and 2.667 m, so all the gas crosses
three interfaces. Early in the run `Pressure Iterations: 10` (the cap) with maximum velocity error
0.28 to 0.13 m/s; later 2 to 8 iterations at 0.015 to 0.024 m/s; the worst cells at J = 0 or 15, on
the interfaces.

**Derived** (the note's): the default tolerance here is about 0.02 m/s, 1.5 to 13 % of the chamber's
gas speeds of 0.15 to 1.4 m/s. An upper bound on the mass error over one interface plane at 850 °C is
26 kg/h against 530 kg/h leaving the top: a bound, not an estimate.

**Measured, 2026-12-08** (`uglmat-850` beside `seed1-850`, the same case and seed, 253,440 cells,
four processes; the table is in the plan, step A4): UGLMAT's velocity error is 0.000 m/s where the
FFT's worst is 0.024 m/s over the averaged stretch, and it took 4,533 s where the FFT runs took
2,366 to 2,475 s (1.8 to 1.9 times, not the guide's "similar wall time"). The air came to 430.3 kg/h
against 427.4 to 428.8, the heat kept to 152.1 kW against 153.9 to 155.4, and no file's or row's
heat moved by more than 0.6 kW: all at the size the three FFT runs differ among themselves ("The
noise of one run"). So the FFT's mismatch at the mesh cuts and solid faces does not move this
kiln's figures at this grid, and the bound **derived** above (26 kg/h) was far from reached: the
air differs by 2 to 3 kg/h. FFT stays the default. The chimney's top does not repeat under either
solver.

**What to change:**

- Done: `fds.py case … solver=uglmat` writes `&PRES SOLVER='UGLMAT' /`; compared once (above).
  Keep it for a case with a thin slab across the chimney.
- Add devices `'MAXIMUM VELOCITY ERROR'` and `'PRESSURE ITERATIONS'`; have `fds.py read` flag a run
  whose `.out` reaches the cap.
- Use `DB=` (Domain Boundary) for the OPEN faces in place of `MB=`: "A safer option for multi-mesh
  calculations" (UG §7.4.1 p.58, **Read**). `write_case` uses `MB=` now.
- A damper slab across a stack is the "thin obstruction with a large pressure gradient" the guide
  warns of (UG §7.2.2 p.44, **Read**).

## Open boundaries and the domain's size

**What the guide says** (UG §7.4.2 p.58, **Read**): "if the flow through the doorway or window is
important, you should extend the domain a few meters beyond"; OPEN "is most stable for flows that
are predominantly normal to the vent … ill-conditioned … if the flow is parallel to the vent";
inflow and outflow are treated differently. OPEN vents should not be switched; cover one with an
OBST (§18.4.2 p.290). Stratification is on by default, correct for a chimney; for stack effect "you
must include the entire building … both inside and out" (§16.5 p.243).

**What the project does now** (`fds.py` l.81, **Read**): margins of 1.5 in beside the shell, 21 in
in front, 7.5 in behind, 18 in over the chimney's top. OPEN on five faces.

**Derived** (the note's): the chimney's top is 0.46 m from an OPEN face; the cold gusts into the
flue's top 2 to 3 ft are on the inflow side of a boundary one flue width away, which makes them a
numerical suspect as well as a grid one. The 1.5 in side gaps carry the shell's plume parallel to
the side OPEN faces, the ill-conditioned case.

**What to change:** raise the top to 1 to 2 m over the chimney with a coarser mesh (2:1 to 4:1)
above the fine one; move the front out the same way; make the sides solid or move them out. Check the
flue's top inflow with and without. A distance for a stack outlet: **NOT FOUND** ("a few meters" is
for doors and windows). Published work on cold inflow at a stack's top (**Snippet only**, except
Chu, Chu and Rahman 2012, **Read** in `fluid-dynamics.md`) says it is a known effect, so a taller
domain is a test, not a cure.

**Run** (2026-12-09, `fds.py case ... over=60`; `fluid-dynamics.md` §5.6): the top raised from
18 in to 60 in (1.5 m) over the groundhog's chimney, the same cells throughout, one seed, against
two seeds at 18 in. The chamber's and the ware's figures and the chimney's lower two pieces stayed
inside the two seeds' spread. The air coming down at the flue's top went from 50 to 62 kg/h to
93 kg/h and swings more. So for a wide chimney with slow gas the inflow is the solver's answer
for the flow, not an effect of the boundary one flue width away; and for the chamber the 18 in
margin is enough. The front and the sides were not moved: nothing in the record points at them.

## Grid and small openings

**What the guide says** (**Read**):

- Resolution: D\*/δx with D\* = (Q̇/(ρ∞ cp T∞ √g))^(2/5); "Taking any of these values as an
  'acceptable' minimum is inappropriate"; do a mesh sensitivity study (UG §6.3.6 p.41). Validation
  used D\*/δx mostly 5 to 15 (VAL Table 3.57 p.171).
- Cells should "resemble cubes"; aspect ratios beyond 2 or 3 avoided; "eddy formation is limited by
  the largest dimension of a mesh cell" (UG §6.3.1, §6.3.5).
- Leaks: "Leakage is inherently a subgrid scale phenomenon … the flow speeds through the hole can be
  large and cause numerical instabilities. A better way … the HVAC model" (UG §10.3.2 p.142).
- `&HVAC TYPE_ID='LEAK'` between two VENTs (or `VENT2_ID='AMBIENT'`), flow Cd A sign(Δp) √(2|Δp|/ρ∞);
  `DISCHARGE_COEFFICIENT` default 1, `LEAK_PRESSURE_EXPONENT` 0.5, `LEAK_REFERENCE_PRESSURE` 4 Pa,
  `LOSS` default 1, `LEAK_ENTHALPY` default F (p.143–144).
- Ducts: `TYPE_ID='DUCT'` with `AREA`, `LOSS`, `LENGTH`, `ROUGHNESS` (unset: no friction),
  `RAMP_LOSS`; a damper with leakage or part position is a `RAMP_LOSS` (§10.2.1–10.2.2 p.127–130).
  `HVAC_PRES_RELAX` default 1.0 if unstable (p.126).
- Stretched grids (TRNX/Y/Z) in up to two directions with FFT; past about 1 M cells the guide prefers
  more meshes (§6.3.5 p.39).

**What the project does now:** cells 1.5 × 3 × 1.5 in (2:1, inside the guide's limit, but the 3 in
along the kiln sets the filter width). Inlets, exits, a bricked inlet and a damper slot cut as whole
cells: two to four cells across a slot. **Derived:** D\*/δx about 16 at 1.5 in, 8 at 3 in, for the
850 °C fire (305 kW), with ambient properties from memory and a free-plume formula for a confined
bed: an indicator only.

**What to change:**

- Prefer cubes in the chamber when refining.
- For the bricked inlets and the damper slot, an HVAC leak or duct is the guide's own recommendation
  over a 2 to 4 cell hole. It puts no jet in the domain, so it suits stopped inlets and a damper, not
  the main firebox inlets. The loss coefficient must come from a source: none is in the guide for
  bricks or slots (**NOT FOUND**).
- A rule for cells across an opening, a jet, a lane or a flue: **NOT FOUND** in the guides. The
  sensitivity study is the only route. The project's six-cells-across test is that method applied
  locally. *2026-12-09:* FDS's own orifice test run at 2 to 20 cells gives one for a hole in a
  thin plate: ten cells for a loss within a fifth, twenty for a tenth ("FDS's tests at this
  project's cells" above). The six-cells-across test refined holes through thick walls, the kind
  that reads the same at three cells and six, and saw nothing.

## Radiation in a hot enclosure

**What the guide says** (**Read**):

| Item | Source | Default or rule |
|---|---|---|
| `NUMBER_RADIATION_ANGLES` | UG §14.2 p.199 | 100. Check with SLCF `'INTEGRATED INTENSITY'`: a "star-like pattern that is not physical" means more angles. Kim and Trouvé: NRA ≈ N_Ω 4πH²/S, N_Ω 5 to 10 (UG Eq. 14.2) |
| `TIME_STEP_INCREMENT`, `ANGLE_INCREMENT` | UG p.200 | 3 and 5: full update every 15 steps. Both 1 "increases significantly" the cost; "Spatial resolution is far more important" |
| `RADIATION_ITERATIONS`, `INITIAL_RADIATION_ITERATIONS` | UG p.200 | 1 and 3 |
| `PATH_LENGTH` | UG §14.3.1 p.201 | 0.1 m. "A useful rule of thumb … is 4V/A … the volume occupied by the fire itself or a flashed-over compartment." "A sensitivity analysis should be done in any case" |
| `RADTMP` | UG §14.3.1 p.201 | 900 °C; "should correspond to the effective radiation temperature of flames" |
| `RADIATIVE_FRACTION` | UG §14.1 p.197, Table 14.1 | LES default by fuel: methane 0.20, propane 0.29, "All other species 0.35". Applies only to cells with combustion. Set to zero when "the temperature field is well-resolved … grid cells … a few millimeters", and then check −Q_RAD/HRR is grid independent (§14.1.4) |
| `C_MIN`, `C_MAX` | UG §14.1.3, TG Eq. 6.10 | 0.1, 100. `C_MIN=1.0` makes the fraction a floor "as the fire … engulfs a significant fraction of the compartment" |
| `FUEL_RADCAL_ID` | UG p.168 | `'METHANE'` if the fuel has no species default |
| `WIDE_BAND_MODEL=T` | UG §14.3.2 | Six bands; only for a "relatively non-sooting" fuel, "adds significantly to the cost"; predefined bands for named fuels only |
| `WSGG_MODEL=T` | UG §14.3.3 | "an experimental feature … very limited verification and validation" |
| `OPTICALLY_THIN` | UG §14.1.2 | "not something you want to do for a compartment fire" |

TG §6.1.1 (**Read**): for "optically thin flames … the gray gas assumption can lead to an
over-prediction of the emitted radiation". Radiation off saves "roughly 20 %" of CPU (UG §14.1.1). A
cost per angle: **NOT FOUND**. Guide text on furnaces or a gas hot everywhere: **NOT FOUND**.

**What the project does now** (`write_case` l.287, **Read**): `&RADI PATH_LENGTH=0.5` (or
`WSGG_MODEL=T` when asked); `RADIATIVE_FRACTION=0`; no `RADTMP` (so 900 °C); angles and increments at
default; 'WOOD GAS' absorbs as methane. The fire surface has emissivity 0.

**Derived** (the notes'):

- 4V/A for the chamber, empty: 0.75 to 1.0 m; with a full setting perhaps 0.3 to 0.5 m. 0.5 m is
  reasonable; the guide asks for the sensitivity run.
- Default 100 angles is nominally enough for wall-to-wall exchange (35 to 71 needed); a small hot
  patch such as the firebox mouth seen across 1.5 m wants 1,400 to 2,800.
- At 1280 °C σT⁴ ≈ 330 kW/m². The net flux to a face is the difference of two terms of about
  300 kW/m²; 1 % error in the incident flux is about 3 kW/m², the size of the net. This can explain
  the brick's heat swinging by a third to a half at cone 10 and moving 17 to 40 % with the grid, and
  why the 150 to 1000 °C points are steadier.
- 3.8 cm cells are not "a few millimeters", so `RADIATIVE_FRACTION=0` is outside the guide's stated
  use in the flame zone, though the chamber's hot gas is the guide's "upper layer" case.
- An emissivity of 0 on the fire's floor makes the ember bed a mirror. An ember temperature has no
  source here: it would be a labelled choice.

**What to change** (each as a paired run): `PATH_LENGTH` 0.3, 0.5, 1.0 m; `RADTMP` set to the case's
temperature; angles 100 to 400 with both increments 1 on one 1280 °C case; `RADIATIVE_FRACTION` 0
with the grid check on −Q_RADI/HRR, against the default 0.35 with `C_MIN=1.0`; the wide band model
once at 1280 °C with no soot; output `'INCIDENT HEAT FLUX'` and `'RADIATIVE HEAT FLUX'` integrals
beside `'TOTAL HEAT FLUX'` to see which part swings. `'TOTAL HEAT FLUX'` is net of the face's own
emission, the right quantity for a face held at temperature (UG §22.10.13, **Read**).

## Combustion

**What the guide says** (**Read**):

- Simple chemistry: one reaction with fixed post-flame yields (UG §13.2.1); each cell "a turbulent
  batch reactor", mixing-limited (TG §5.2). Unburnt fuel can remain "even if sufficient oxygen is
  present" (UG §13.2.4). `INITIAL_UNMIXED_FRACTION` default 1.
- Extinction (UG §13.2.5 p.208–209): `'EXTINCTION 1'` is the default for VLES and SVLES,
  `'EXTINCTION 2'` for DNS and LES (UG Table 19.1 agrees: 2, 2, 1, 1). Model 1: "above approximately
  600 C, no flame extinction is assumed unless the oxygen concentration drops to zero"
  (`FREE_BURN_TEMPERATURE` 600 °C). Model 2: the cell must reach the critical flame temperature,
  default 1427 °C (1700 K). `SUPPRESSION=F` on COMB removes gas-phase suppression.
- `AUTO_IGNITION_TEMPERATURE` default −273.15 °C (UG §13.2.6); this "leads to spurious burning of
  fuel gas at the boundary of an oxygen-starved compartment" (TG §5.3.4).
- Soot: produced at `SOOT_YIELD`, transported, not oxidised in single-step chemistry. Two-step
  chemistry (`N_SIMPLE_CHEMISTRY_REACTIONS=2`) makes CO and soot then oxidises them;
  `FUEL_C_TO_CO_FRACTION` (two thirds of carbon by default); `FUEL_H_TO_H2_FRACTION` "zero by default
  … a placeholder"; it "should only be invoked when you have an interest in near-flame phenomena"
  (UG §13.2.3). `SOOT_OXIDATION` is for deposited soot only and "cannot be used with simple
  chemistry" (UG §13.5.2).
- Wood yields: the UG example (s.13.3, PDF p216) gives "wood with a soot yield of y_s = 0.015 and a
  CO yield of y_CO = 0.004 [20]", citing Tewarson, well-ventilated.

**The notes disagree on three points:**

- **Which extinction model the project runs.** The radiation note says "ours is EXTINCTION 2". The
  setup note reads the project's `.out` as VLES (CFL norm 2), and both notes give VLES's default as
  `EXTINCTION 1`. On that reading the project runs model 1, which does not quench above 600 °C, and
  the note's worry that model 2 quenches burning at 850 °C does not apply. **Checked 2026-12-08
  (Run):** `same-850.out`'s combustion block prints `Extinction Model: EXTINCTION 1`. Settled.
- **The soot yield 0.015.** The radiation note reads it in the User Guide as a wood value citing
  Tewarson. `fluid-dynamics.md` §6 item 2 says the guide's sample uses 0.015 "for heptane", and the
  published-practice note calls 0.015 for wood "from memory, unverified" with the handbook values
  **NOT FOUND**. The User Guide page (PDF p216) should be read once more to settle which.
- Soot absorption formula (TG Appendix C): **NOT FOUND** (no text layer).

**What the project does now:** `&REAC FUEL='WOOD GAS', HEAT_OF_COMBUSTION=14730.8, SOOT_YIELD=0,
CO_YIELD=0., RADIATIVE_FRACTION=0.`; fuel as a mass flux off the firebox floor; simulation mode VLES
by default.

**What to change:** confirm the extinction model; then one paired run with `SUPPRESSION=F`, checking
HRR equals fuel flow × heat of combustion when air is in excess. Soot as a variant only once its
yield is settled. Keep fires clear for heat comparisons (the 1-D model's reducing fires make CO and
H₂ by equilibrium; FDS's single step carries spare fuel out to burn where it meets air, so the HRR
above the chamber is indicative only). Two-step chemistry only if CO matters, with the H₂ fraction a
labelled choice; CO is FDS's least accurate validated quantity (bias 1.29, σM 0.66).

## Walls that conduct

**What the guide says** (**Read**):

- `TMP_FRONT` alone: "no need to specify a MATL_ID or THICKNESS" (UG §8.2.1).
- MATL `CONDUCTIVITY`, `DENSITY`, `SPECIFIC_HEAT`, `EMISSIVITY` (default 0.9); "Both CONDUCTIVITY
  and SPECIFIC_HEAT can be functions of temperature using CONDUCTIVITY_RAMP and SPECIFIC_HEAT_RAMP
  … DENSITY and EMISSIVITY cannot". Layers by `MATL_ID(n,…)`, `THICKNESS(n)`. 1-D conduction normal
  to the face (TG §7.1).
- `BACKING`: `'EXPOSED'` (default), `'INSULATED'`, `'VOID'` (with `TMP_GAS_BACK`);
  `HEAT_TRANSFER_COEFFICIENT_BACK`.
- Initial profile: `TMP_INNER`, or `RAMP_T_I` with depth as T and temperature as F; not with 3-D
  conduction (UG §8.3.4).
- `HT3D=T`: 3-D conduction; needs a face exposed in each direction, not on an exterior boundary,
  `RAMP_T_I` not allowed. Verified (steel assembly energy check, Eq. 8.10); no "experimental" label
  found (UG §8.4).
- `TIME_SHRINK_FACTOR` divides MATL specific heats; "does not reduce the time for the flow and gas
  temperature fields to develop" (UG §6.2.3).

**What the project does now:** every face at a fixed `TMP_FRONT` with no MATL. The solids are already
at their steady state, so `TIME_SHRINK_FACTOR` does nothing here; only the gas has to settle.

**Derived** (the note's, properties from memory, unverified): a 1 cm ware wall heats through in about
200 s, so ware as `HT3D` pieces could warm within a run; a 0.23 m brick wall needs about 10⁵ s, so
walls must start from the 1-D model's profile by `RAMP_T_I`, not be heated in the run.

**What to change** (later, once the gas side is trusted): brick as MATL layers with sourced ramps,
started at the 1-D profile; ware as `HT3D` pieces. This turns a fixed-temperature snapshot into a
short transient; the gas still needs the same seconds to settle.

## Measuring a run

**What the guide says** (UG §22.2.4–22.2.5 p.347–350, **Read**):

- Default device statistic `'TIME AVERAGE'` over the `DT_DEVC` just before each output.
- `'RUNNING AVERAGE'` from `STATISTICS_START` to `STATISTICS_END`; `'RMS'` ("unbiased estimate");
  `'MIN'`, `'MAX'`, `'TIME INTEGRAL'`, `'COV'`, `'CORRCOEF'`. Spatial statistic first, then temporal.
- Line devices: `XBP=…, POINTS=n` to `CHID_line.csv`, averaged between `STATISTICS_START` (default
  half of `T_END`) and `STATISTICS_END`.
- `_hrr.csv` (UG §22.10.1): Q_ENTH = HRR + Q_RADI + Q_CONV + Q_COND + Q_DIFF + Q_PRES + Q_PART, with
  Q_TOTAL to compare; whole-domain totals.
- Time-averaged slice or boundary files inside FDS: **NOT FOUND**.
- `RND_SEED` on MISC (UG §20.4.1).
- `DT_RESTART` on DUMP and `RESTART=T` extend a run (UG §5.6); `CHID.stop` stops one cleanly.

From the validation and the forum (**Read** / **Snippet only**): in LES "there is never a true
'steady state'" (VER p.89); validation pressures were time-averaged over 30 s (VAL p.683). A rule for
averaging length: **NOT FOUND**. A fire-plume LES judged 240 s, 3 to 8 flow-through times,
"relatively short" (GMD 2026, **Snippet only**).

**What the project does now:** `DT_DEVC=0.25`, default statistic, averages taken afterwards in
Python over chosen windows; 7 to 30 s runs against gas-change times of 2 to 38 s; the seed varied
once, on the 850 °C case ("The noise of one run").

**What to change:** give each flow and heat device twins with `'RUNNING AVERAGE'` and `'RMS'` from
the settling time; a line device up the chimney's axis and across the flue's top; check Q_TOTAL
against Q_ENTH and settle at zero; run one case on two seeds. **Derived** (the note's): discard the
first two or three gas-change times and accept when successive windows of two or three agree.

**Run** (2026-12-09, the fast-fire kiln's `ff-closed` and `ff-mouth`, `fluid-dynamics.md` §5.7):
a space's balance made from readings of the gas's heat through its openings (`ENTHALPY FLUX`
over a plane), what burns in it and what its faces take does not close when the spaces on
either side of an opening differ in temperature. The chimney was 6.2 kW over in both runs and
the chamber 17 to 20 kW under, the size of the radiation through the exit flue and the inlet
flues, which a gas-heat reading does not carry. Balance the whole kiln (every face, the
chimney's top and what burns inside), or add a radiation reading on the opening's plane.

**What the guide says of these readings** (UG §22.10.12–22.10.13, PDF p.404–406, **Read**
2026-12-09): `'ENTHALPY FLUX X'` over a plane is ∫ρ(h_s(T) − h_s(T∞))u − k ∂T/∂x: the gas's
sensible heat over the room's, carried and conducted, and no radiation (eq. 22.34), so air
coming in at the room's temperature counts for nothing. `'RADIOMETER GAS'` is a point reading
anywhere in the gas, facing along `ORIENTATION`: ε(q″_inc − σT⁴_gauge), the gauge at the
room's temperature and black unless told (eq. 22.38); it takes no `SPATIAL_STATISTIC`, so a
plane is read by several of them. `ADIABATIC=T` on a `SURF` (UG "Adiabatic Surfaces", PDF
p.109): "FDS will compute a wall temperature so that the sum of the convective and radiative
heat flux is zero", "equivalent to NET_HEAT_FLUX=0 and EMISSIVITY=1", with
`TMP_FRONT_INITIAL` to start it from.

**Run** (2026-12-09): the fast-fire case reads each mouth with `'ENTHALPY FLUX X'` (the gas's
heat going out), `'MASS FLUX X'` limited to the outward sign, and six radiometers in the
mouth's open part facing in; and it holds each firebox face `ADIABATIC`, in place of the
ware's temperature, which near an open mouth is too hot (`fluid-dynamics.md` §5.7, §5.8).
FDS accepts a `'SURFACE INTEGRAL'` of `'WALL TEMPERATURE'` with a warning on its units; it
is used with `'SURFACE AREA'` for the faces' mean. The fast-fire case takes about 95
minutes for 15 s of flow at 212,562 cells (time steps of 1.4 ms), either way of holding the
fireboxes.

**Run** (2026-12-09, `ff-back`, `ff-half`, `ff-damp`, `ff-both`; `fluid-dynamics.md` §5.8):
the whole kiln's balance (what burns inside, less the heat to every face and the gas heat out
of the chimney's top) stood 7 to 8 kW over the mouths' direct readings in all four runs,
though those readings ran from 5 to 18 kW. A gap that does not move with the thing being read is not that
thing: it is the readings' own (here, most likely, radiation out of the chimney's top, which
is not read). So compare runs by the difference between them, which both ways of reading
gave the same (8 kW saved by a half cover), and put a radiometer on every opening a balance
goes through. The outward-only `'MASS FLUX X'` at each mouth is what found the two-way flow
there (air in along the floor, warm gas out under the lintel); a net reading alone would
have hidden it.

## Speed

**What the guide says** (**Read**): OpenMP speeds a run "by at most factor of 2 … It is usually better
to divide the computational domain into more meshes and set the number of OpenMP threads to 1"
(UG §3.2.5 p.12); MPI speed-up about 0.9 × 4 on four processes. Balance: "take a look at the time
spent in MAIN. It should be similar for all MPI processes" (§27.6 p.463). Several meshes can share a
process with `MPI_PROCESS`. The fastest cell sets every mesh's time step; "a better strategy is to
coarsen the grid resolution while keeping the CFL close to 1" (§19.3).

**What the project does now** (`_cpu.csv`, **Read**): rank 3 (the back mesh, with the exits and
chimney) has MAIN 2.3 s and COMM 47 s; ranks 0 to 2 have MAIN 20 to 25 s and COMM 395 to 544 s of
2446 s. **Derived:** ranks 0 to 2 wait on rank 3 for 16 to 22 % of the run; pressure is about 10 %.
The CFL maximum sits near the chimney's top.

**What to change:** move the back mesh's front edge rearward, or cut more meshes than processes and
assign them with `MPI_PROCESS` so each rank has equal gas cells. Keep one thread per process with
FFT. UGLMAT, threaded or not, took 1.8 times as long here on four processes of one thread
(measured 2026-12-08), so the balance is the place to find time, not the solver.

## What published work and measured data there is

**CFD of kilns and stoves** (`published-practice.md` §1):

- Kalali, Chalmers MSc 2011, a village pottery furnace in Java in Fluent with field temperatures
  (**Read**): it "does not reach the maximum temperature of 900°C"; wall-to-bulk temperature
  difference "huge"; "the densely packing of the clay bodies … a source of error". The only potter's
  kiln CFD with field temperatures found; too cool to check cone 10.
- Macqueron 2014, a wood-stove sauna in FDS, 4 cm cells, grid check at 2 cm, HRR "simply been
  adjusted" to match a wall thermometer. The published-practice note marks it **Read**;
  `fluid-dynamics.md` lists it **Snippet only**. Tuned, not validated.
- Université Laval wood log stove, Fluent, compared with lab velocity, temperature and CO/CO₂
  (abstract, **Read**): "quite reasonable agreement".
- A wood-fired brick kiln (Case Studies in Thermal Engineering 2024) and a pine-fired kiln (MDPI
  *Processes* 13, 2437), SINTEF WoodCFD, a Stuttgart thesis, ceramic kilns in Fluent: **Snippet
  only**.
- Published CFD of a potter's wood kiln at stoneware temperature with measurements: **NOT FOUND**.

**Chimneys:** a lumped draft model validated on a 4.75 m stove chimney (Springer 2019, **Snippet
only**); cold inflow at a stack's top in several papers (**Snippet only** in the published-practice
note; Chu, Chu and Rahman 2012 is **Read** in `fluid-dynamics.md`). CFD against measured draft in Pa:
**NOT FOUND**. Low-Re discharge coefficients for small flue ports and dampers: **NOT FOUND**.

**Measured wood-kiln data:** a 2010 anagama blog log, two theses, an Oxprobe leaflet, a tunnel-kiln
manometer article (all **Snippet only**). Multi-point temperatures, flue O₂ or CO, draft in Pa or
wood by the hour for a groundhog, train or fast-fire kiln: **NOT FOUND** in a citable form. Not yet
searched: NCECA journal, *Ceramics Technical*, *The Log Book*, Troy's books, Woodfire proceedings.

**Wood flames:** radiative fraction of vegetation fires 0.32 mean, Douglas fir 0.41 falling to 0.15
with moisture (NIST TN 2314, **Snippet only**).

## What the repo holds to check against

From `reference-data-in-repo.md`. Kind: **M** measured firing, **P** printed figure, **R** rule.
Most are whole-firing figures; FDS gives one minute of a firing.

| Check | Kiln | Where printed | Kind | Status | Tests |
|---|---|---|---|---|---|
| Anderson Ranch first firing log, 2.30 pm to 12.45 am, damper by quarters, second firebox at 7.30 pm, cone 8 bottom 10.00 pm, cone 10 everywhere 12.30 am | Fast-fire | Book p.142 (PDF p129) | M | Read | Heat-up curve and time (1-D model), top-bottom evenness |
| p.309 log ("Table A-1"), every 15 min, cone 10 down 4 h after the 5:00 reading, 4 h 45 min to shut-down, "This time is slow" | Fast-fire | Book p.309 (PDF p264) | M | Read (the page's text, 2026-12-11) | Heat-up curve, damper by temperature |
| "less than a quarter of a cord of wood for a 3½ to 4-hour firing" | Fast-fire | Book p.143 (PDF p130) | P | Read | Fuel and time (1-D model) |
| Cone 10 flat in 1 h 55 min at 6000 ft | Fast-fire | Book p.309 (PDF p264) | M | Read (the page's text, 2026-12-11) | Fastest time |
| All hard brick: 40 ft³ "average firing time of 12 to 14 hours" | Fast-fire | Book p.143 | P | Read | Wall heat storage (1-D model) |
| Stoking: four to six kindling pieces every three minutes; choking points 590 and 1090 °C | Fast-fire | Book p.142–143 | P | Read | Stoke cycle, air-limited points |
| Firebox floor 10 × chimney section (+20 % fast-fire); chimney height rule | Fast-fire | Book p.140 (PDF p127) | R | Read | Design rules |
| Chimney 9 × 9 in, 14 ft; exit flue 9 × 7½ in; inlet flues 4½ × 13½ in | Fast-fire | Figs 5-35 to 5-39, p.204 | P | Read | Geometry for a case |
| Groundhogs run "hot along the crown … cool areas along the bottom of the back side wall" | Groundhog | p.75, `kiln-reference.md` | R | Docs only | Front-back, top-bottom pattern (FDS directly) |
| Hart Square: "cool along the rear side walls" | Groundhog | p.113, OCR p099 | M | OCR fragment read | The same, and exit-flue spacing |
| La Borne tunnel: about 2372 °F by the firebox, 2192 middle, 2012 rear | Tunnel | `olsen-kilns.md` (p.111) | M/P | Docs only | Front-back gradient |
| Draft velocity ideal "4–5 ft/s"; 45 ft circuit "about 10 seconds" | General | p.79–80 | R | Docs only | Gas speed (FDS directly) |
| Inlet = exit = chimney section; chimney entry slightly smaller | General | p.78 | R | Docs only | Flue ratios |
| "about 10 ft³ of air per 1000 BTU" | General | p.197–198 | R | Docs only | Air flow |
| Robinson's downdraft, "about 140 CFM of flue flow at about 10 ft/s" | Gas downdraft | `combustion-and-masonry.md` [S30] | M | Docs only | Flue velocity (another kiln) |
| Kähler burners staggered for "a clockwise rolling flame" | Kähler salt | `olsen-kilns.md` (p.137) | P | Docs only | Flow pattern (FDS directly) |

**Conflicts and gaps:**

- **The fast-fire's firing time.** The Anderson Ranch log runs about 10 h from the first fire to cone
  10 everywhere (2.30 pm to 12.30 am, **Derived**; at 8600 ft, an insulating-brick kiln's first
  firing), against the printed "3½ to 4-hour firing" (p.143) and the p.309 log's 4 h 45 min, which
  Olsen calls slow. A check must say which it tests.
- **Book p.309 is PDF page 264** (the appendix is offset by 45, not the chapters' 13 to 16; an
  earlier note here said the page was missing, having looked for PDF page 296). Its 4 h 45 min is
  the whole log, 5:00 to "Firing complete" at 9:45: cone 10 is down at 9:00, four hours after the
  5:00 reading, and the last 45 minutes hold 1285 °C "to even out kiln". The log's "Cone 6 down" at
  1016 °C stands before "Cone 5 down" at 1180 °C, so it is most likely cone 06 (**Derived**; the
  print's digit was read from the page's recognised text, not from the page).
- The Meaders groundhog has sizes only: no cone, time, fuel or damper (**NOT FOUND** in the source).
  The Kähler kiln the same. Olsen 50: the burner rating and "fires evenly" only.
- Missing everywhere (**NOT FOUND** in the repo): measured draft at a potter's kiln, flue O₂ or CO,
  wood weight per stoke, the fast-fire's damper size, top-to-bottom temperatures beyond the cones,
  outside wall temperatures.

## Not found

- A rule for cells across an opening, jet, lane or flue; a domain distance past a stack outlet.
- Whether a symmetric LES case's long time average should come out symmetric; an FDS rule for
  averaging length; a firemodels GitHub issue on symmetry.
- Time-averaged slice or boundary files inside FDS; whether `DT_UVW` restart fields can be read into
  a different grid; a built-in mass flow through a named plane other than a device integral.
- Grid of the Bouchair runs; a Steckler-only velocity statistic; a high-temperature furnace test with
  hot walls in the validation set; FDS chimney or kiln validation with numbers.
- A brick sand-grain roughness; loss coefficients for bricked inlets, slots and dampers at low Re.
- A cost per radiation angle; guide text on furnaces; formal definitions of `'NET HEAT FLUX'` and
  `'ADIABATIC SURFACE TEMPERATURE'`; TG Appendix C (no text layer); an under-ventilated CO model
  beyond two-step.
- Wood soot and CO yields from a handbook table.
- Published CFD of a potter's wood kiln at stoneware temperature with measurements; measured draft,
  O₂ and multi-point temperatures through a wood firing.

## Sources

| Source | Address or file | Mark |
|---|---|---|
| FDS User Guide 6.11.2 | release FDS-6.11.2, https://github.com/firemodels/fds/releases/tag/FDS-6.11.2 ; cached `scratch/pdf-cache/FDS_User_Guide/` | Read (sections named) |
| FDS Technical Reference Guide vol. 1, 6.11.2 | same release; `scratch/sources/FDS_Technical_Reference_Guide`, `scratch/pdf-cache/FDS_Technical_Reference_Guide/` | Read (ch. 5–7); Appendix C NOT FOUND |
| FDS Validation Guide 6.11.2 | same release; `scratch/sources/FDS_Validation_Guide.pdf` | Read (pages named) |
| FDS Verification Guide 6.11.2 | same release; `scratch/sources/FDS_Verification_Guide.pdf` | Read (pages named) |
| The project's case and outputs | `scratch/fds/rows-850/rows-850.fds`, `.out`, `_cpu.csv`; `scripts/modeling/fds.py` | Read |
| The groundhog design file | `examples/resolved/meaders-groundhog.yaml` | Read in the design file, 2026-12-08 |
| Mirror and symmetric test runs | main session, 2026-12-08 | Run, computing |
| Kumar et al., bifurcating flow through sudden expansions, arXiv 2103.02793 | https://arxiv.org/pdf/2103.02793 ; `scratch/pdf-cache/expansion-asym/` | Read |
| JFM, laminar flow in a symmetric sudden expansion; Fearn, Mullin and Cliffe 1990 | https://www.cambridge.org/core/journals/journal-of-fluid-mechanics/article/nonlinear-flow-phenomena-in-a-symmetric-sudden-expansion/F2BFEAD9E05DD8AC8973CEB936C6C121 | Snippet only |
| Quaini, Glowinski, Čanić | https://www.math.uh.edu/~canic/hemodynamics/hemopapers/Hopf.pdf | Snippet only |
| FDS-SMV, "Mass balance in the FDS" (J. Floyd) | https://groups.google.com/g/fds-smv/c/it-SQ5TY-jQ | Read |
| FDS-SMV, "different machines -> different results" | https://groups.google.com/g/fds-smv/c/jSZFLBVNYdg | Snippet only |
| FDS-SMV, convergence threads | https://groups.google.com/g/fds-smv/c/VY2jqpigcBE ; https://groups.google.com/g/fds-smv/c/vMkczdQEAi4 | Snippet only |
| FDS-SMV, default radiative fraction | https://groups.google.com/g/fds-smv/c/5yEgiiCEYiQ | Snippet only |
| GMD 2026 fire-plume LES discussion | https://gmd.copernicus.org/articles/19/4749/2026/gmd-19-4749-2026-discussion.html | Snippet only |
| Kalali, CFD of flue gas in a traditional pottery furnace, Chalmers 2011 | https://publications.lib.chalmers.se/records/fulltext/137930.pdf ; `scratch/pdf-cache/chalmers-pottery/` | Read |
| Macqueron, FDS wood-stove sauna, arXiv:1404.6774 | https://arxiv.org/abs/1404.6774 ; `scratch/sources/macqueron-sauna` | Read (published-practice note); Snippet only (`fluid-dynamics.md`) |
| Université Laval wood log stove | https://www.iieta.org/node/4782 | Read (abstract and references) |
| Wood-fired brick kiln, Case Studies in Thermal Engineering 2024 | https://doaj.org/article/ffdb28d901424be385dd53c35f9bf2c7 | Snippet only |
| Pine-fired kiln, MDPI Processes 13, 2437 | https://mdpi-res.com/d_attachment/processes/processes-13-02437/article_deploy/processes-13-02437.pdf | Snippet only |
| SINTEF WoodCFD | https://www.sintef.no/contentassets/5b071768d4ea46b1b5adff34a3c272b5/woodcfd_hr.pdf | Snippet only |
| Uni Stuttgart log-wood thesis | https://elib.uni-stuttgart.de/items/bbaf472e-ab4e-4703-b87c-6b0c0f866879 | Snippet only |
| Natural-draft stove CFD, arXiv 2107.09722; Virginia Tech wood combustion thesis | https://arxiv.org/pdf/2107.09722v1 ; https://vtechworks.lib.vt.edu/items/4ba7cd5d-63a8-4c10-96f3-320e6439d597/full | Snippet only |
| Ceramic kiln CFD (COBEM 2009; E3S 2017; KMUTNB) | https://www.abcm.org.br/anais/cobem/2009/pdf/COB09-1952.pdf ; https://doaj.org/article/9d4efc74a83d4a50b6376e29f549e7b4 ; https://ojs.kmutnb.ac.th/index.php/kjournal/article/download/7982/5731 | Snippet only |
| Czech 2018, FDS and a gas-fired test furnace | https://engmechx.it.cas.cz/improc/2018/829.pdf | Snippet only |
| Virtual furnace FDS model, J. Structural Fire Eng. | doi 10.1108/JSFE-01-2019-0007 | Snippet only |
| Zhang et al., stack effect in a long vertical shaft | firedoc.nist.gov record | Snippet only |
| Stove-chimney draft model, Biomass Conv. Bioref. 2019 | https://link.springer.com/article/10.1007/s13399-019-00531-0 | Snippet only |
| Cold inflow at a stack's top | https://eprints.ums.edu.my/id/eprint/5424/1/Effect_of_cold_inflow_on_chimney_.pdf ; https://eprints.ums.edu.my/id/eprint/12913/1/Improved_thermal_energy_discharge_rate_from_a_temperature.pdf ; https://avestia.com/HTFF2014_Proceedings/papers/173.pdf | Snippet only |
| Chu, Chu and Rahman 2012, cold inflow experiment | https://www.witpress.com/Secure/elibrary/papers/HT12/HT12007FU1.pdf | Read (`fluid-dynamics.md`); Snippet only (published-practice note) |
| Wood-kiln logs and theses (Higham Hall; Montana State; East Carolina; Oxford; Japan embassy) | https://skyewoodfire.blogspot.com/2010/07 ; https://scholarworks.montana.edu/server/api/core/bitstreams/69f5cdc7-8860-47a2-8307-e054b6843908/content ; https://thescholarship.ecu.edu/bitstreams/f7558d91-045e-4b6a-9b65-3c12287c4ab4/download ; https://ox.ac.uk/node/59359 ; https://www.uk.emb-japan.go.jp/files/100342768.pdf | Snippet only |
| Oxprobe literature; tunnel-kiln pressure control | https://lagunaclay.com/ar/_files/ugd/e5330f_7a842be697b24933a42a6ca6fb99c2be.pdf ; https://www.ceramicindustry.com/articles/92387-pressure-control-in-tunnel-kilns--part-2 | Snippet only |
| NIST TN 2314, vegetation fire radiative fraction | https://nvlpubs.nist.gov/nistpubs/TechnicalNotes/NIST.TN.2314.pdf | Snippet only |
| Olsen, *The Kiln Book* (the repo's `docs/research/kiln-reference.pdf`) and the repo's notes on it | `docs/research/olsen-kilns.md`, `kiln-reference.md`, `combustion-and-masonry.md`, `structure-and-draft.md`, `firebox-efficiency.md`, `wood-fuel.md`, `grates-and-fuel-beds.md` | Read (pages marked Read above); Docs only (the rest) |
