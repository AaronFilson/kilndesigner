# A fluid dynamics solver for the kilns: NIST's Fire Dynamics Simulator (Retired 2026-12-12)

> **Retirement Note (2026-12-12):** **NIST FDS 6.11.2 is permanently retired** as both candidate solver and reference baseline; see [fluid-dynamics-pilots-r2.md](fluid-dynamics-pilots-r2.md). In addition to the early-run corrections below: (1) early block-ware runs drew `~75%` air and implied a `13.2 h` firing that was withdrawn; later piece-ware runs drew `84–91%` and FDS absolute air uncertainty is **about a factor of 1.5 (low confidence)**; (2) `fuel=0.84` runs in §5.9 are **calibration**, not validation.

Written 2026-12-06. The owner asked for a fluid dynamics module to work with, as the tools made
for this kind of problem. This records the solvers looked at, the one taken, how it is run here,
and what its first runs on David Meaders's groundhog say beside the project's own 1-D model
(`chimney-heat.md`).

Marks: **Run** (run here), **Read** (read in the source named), **Snippet only** (a search
summary, not read), **Derived**, **NOT FOUND**.

## Short answer

- **Taken: FDS 6.11.2** (NIST, released 2026-11-17; public domain). It solves low-speed
  buoyant flow, the burning of a fuel where it meets air, the gas's and the soot's radiation
  and the heat to every face. A fire in a room with openings is what it was written for, and
  a kiln on its own draft is one. It runs here in a container built from NIST's own Linux
  bundle, on the kiln's real openings, in about an hour for ten seconds of flow (**Run**).
- **It does not replace the 1-D model; it checks it and sees what it can't.** Ten seconds of
  flow cost an hour of computing, so a twelve-hour firing is out of reach. FDS is run on one
  state of the 1-D model at a time: the brick and ware held at that state's temperatures, the
  1-D model's fuel let in, and FDS left to find the air, the gas temperatures and the heat.
- **First result** (the groundhog at cone 10, clear gas, early block-ware model — later superseded): FDS's gas temperatures up the
  chimney are within 20 °C of the 1-D model's and its heat kept within 2 %. It drew about a
  quarter less air with block ware (`84–91%` with discrete ware pieces; absolute air certainty
  is within about a factor of 1.5, low confidence, and cannot validate 1-D fittings). And it
  shows what the 1-D model can't: the front half of the setting takes 2.2 times the heat of the
  back half.
- **Along the firing** (§5): given the 1-D model's fuel and air, FDS's brick and ware keep
  the heat the 1-D model says within 2 % at 150, 500, 850 and 1000 °C. At 1280 °C FDS keeps
  23 % less: the 1-D model's air has to be pushed in (the open question of §4 again) and
  7 % of the fuel's heat burns past the exits. With the inlets left open early the kiln
  takes eight to ten times the air a small fire needs and keeps almost nothing: holding the
  air back is not a refinement, it is how the kiln is fired.
- **The slow start, each way it is made** (§5.3, the 500 °C point): a damper, bricks in the
  inlets, or a small fire with everything open. The heat kept is the 1-D model's within 5 %
  with a damper or bricks. With a damper or an open fire the flue is full and hot as the 1-D
  model has it. With bricks under a wide-open top FDS has outside air well down the flue, on
  two grids; the owner doubts a kiln does it, one model-scale experiment says a chimney can,
  and it is left as a question, the 1-D chimney unchanged.
- **The quarter less air cannot be held against the handbook's fittings** (§4.1; until
  2026-12-09 this bullet said the shortfall "is not the grid's"). FDS's kiln loses about
  1.7 times the handbook fittings' pressure with three cells across each opening. On FDS's
  own tests recut at the kilns' cell counts, one opening's loss is wrong by as much, either
  way by its shape: a hole in a thin plate loses 1.6 times the handbook's at three cells
  across and 1.07 at NIST's twenty; a plain flue with its entrance and exit, 1.76 times at
  three cells and 1.19 at eighteen; a hole through a thick wall, 0.72 to 0.82 at three to
  twelve and 0.67 at forty (2026-12-11), the one shape a fine grid does not bring to the
  handbook: FDS has almost none of the handbook's loss at the sharp edge going in, and the
  measured coefficient of such an opening (0.81) is the handbook's, not FDS's (§4.1; FDS's
  developers say the edge wants some 200 cells across). The earlier grid test (six cells in place of three, the same
  air within 5 %) refined only the thick kind, which changes little. So the engine keeps
  the handbook's fittings, and the slower firing worked out from FDS's draw (14 to 15 hours
  in place of 12.7) is not a finding about the kiln. Not shown: that the shortfall is the
  grid's. A kiln run with twenty cubes across every opening (days of computing here) would
  take the grid out of the flue and the dampers, but not settle the holes through walls.
- **FDS's other tests at these cells** (§4.1): duct friction is 5 to 12 % under the
  handbook's at a flue's flow; radiation between two walls is 3 % high on a whole face and
  ±10 % at a point.
- **With the ware as pieces standing apart** (§5.4; every figure above is with it as one
  block): over half the gas goes over the pieces, under the vault, and little between them
  (14 to 18 % at cone 10 by the grid, 6 % at 850 °C). The ware takes 1.2 to 1.4 times the block's heat. The
  front half still takes 2.0 to 2.6 times the back half's, and most of that is the row
  facing the fire: half the setting's heat at 850 °C, a third at cone 10. FDS's kiln draws a tenth more air
  than with the block, 87 % of the 1-D model's in place of 75 %, so the slower firing FDS's
  draw would give is 13.2 hours, not 14 to 15.
- **The left-to-right lean of the early runs was the design's, and one run's noise is now
  sized** (§5.4, `fds-practice.md`): the door stood 2.75 in off centre. Centred, the two halves
  agree to 1 to 3 %. One 15 s run repeats the whole kiln's figures to 1 % and a file's or a
  row's heat to under 1 kW; the chimney's top half does not repeat. The exact pressure solver
  gives the same kiln at nearly twice the time, so the default solver stays.
- **With the setting stood to 4 in of the vault** (§5.5; the owner's answer of 2026-12-08, the
  middle pieces 24 in and the outer ones 13½ in): the ware takes the same 12 % of the fire,
  each square foot of it heated as before; the setting stands a quarter less in the gas's
  way; half as much gas goes round the sides.
- **More space over the chimney's top changes nothing in the chamber** (§5.6): 60 in in
  place of 18. The outside air coming down the groundhog's wide flue did not shrink with it,
  so it is not the open boundary's doing.
- **The fast-fire kiln, cut from its brick list** (§5.7 and §5.8, cone 10, mouths open): 11
  to 16 % less air than the 1-D model, gas temperatures within 45 °C, the chimney full with
  nothing coming down. The first cases held the fireboxes' faces as hot as the chamber's,
  which fed 80 kW out of the open mouths and made the heat kept unreadable. With each
  firebox face at its own temperature (§5.8) the mouths lose 13 to 21 kW, 5 to 8 % of the
  fuel's heat, and the chamber's faces and shelves take 43.5 kW where the 1-D model's share
  for them is about 50. Where the grate rests moves the heat (18 %
  of the chamber's in those runs) and not the air; it is against the closed end (p.204, and
  the owner).
- **The fast-fire kiln's two holds** (§5.8): covering half of each mouth costs 1 % of the
  air in both models, stops the warm gas spilling out under the lintels and gives the
  chamber 5 kW more. The damper half in cuts the air to 74 % in FDS (78 % in the 1-D
  model), lifts the chamber to 4 Pa over the room and sends a third of what comes in at the
  open mouths out again: the two holds belong together. With both, the spill stops and the
  chamber takes 30 kW where the damper alone left it 25. A second seed repeats the air to
  1.3 % and the chamber's heat to 0.6 kW, and with FDS's fuel sized to its own air the
  damper still leaves the chamber 58 % of its heat on 75 % of the air (§5.9).
- **The fast-fire kiln at three points of the book's logged firing, through the log's
  damper** (§5.9): at 900 °C, half open, FDS draws the air the 1-D fire takes (217 kg/h
  against 211) and the two agree on the chamber; at 720 °C, a third open, four fifths of
  it; at 1235 °C, two thirds open, nearly twice (255 against 132), and on the 1-D model's
  fuel the chamber does not hold. So the log's late damper being wider than the model's
  fire can use is not the handbook's fittings. The wood that would use that air is about
  twice the model's, which is also the size of the book's quarter cord against the model's.
- **Outside air down the groundhog's flue goes with a slow flue, not with the kiln** (§6
  item 7): at 850 °C on the chimney's whole draw (`open-850`) nothing comes down, as the
  owner said. It came down only where the gas rose at about 1.1 m/s or less.
- **Not settled:** FDS's heat to the brick at cone 10, which moved 17 % with the finer cells
  in the firebox (§4); the gas between the pieces at a small fire (at cone 10 four cells
  across each lane give 18 % where two gave 14 %: §5.4); and FDS itself, which has not been checked here against a measured kiln.

**The ware in every run of §3 to §5 is one solid block** (44 by 60 by 20 in), in FDS and in
the 1-D model beside it: the gas could only go round it. The owner (2026-12-07): the ware
"is not a uniform block, but has many holes and openings to allow gas and heat to circulate.
It will also be arranged to allow more flow in certain areas, like the sides and top." Both
models now take the setting as pieces standing apart (`kiln-settings.md` §8), and §5.4 has
the runs made that way. The figures of §3 to §5.3 are left as run, with the block; where they
differ from the pieces' is said in §5.4.

## 1. What was looked at

| Solver | What it is | Fit to a kiln on its own draft | Verdict |
|---|---|---|---|
| **FDS 6.11.2**, NIST (github.com/firemodels/fds) | Large-eddy simulation of low-Mach buoyant flow; mixing-limited combustion of a fuel given by its formula and heat; finite-volume radiation with RadCal's gas and soot absorption (a WSGG option, experimental); 1-D conduction in walls; open boundaries with the air's own stratification; Fortran, MPI | Made for it: fire, openings, stack effect (User Guide §16.5.1), soot, heat to faces. Rectilinear only: a vault is cut in steps | **Taken. Run** |
| OpenFOAM (v2512, OpenCFD; docker images `opencfd/openfoam-default`) | A general finite-volume toolbox: buoyant, reacting and conjugate solvers, radiation by fvDOM or P1, any mesh | Can do all of it, and curved brickwork exactly. Every case is a set of dictionaries, a mesh and a choice of models to be validated one by one | **Snippet only.** The next choice if a curved or sloping kiln defeats FDS's steps |
| CFAST, CONTAM (NIST) | Zone and network models: rooms as one or two layers, flows through openings by pressure | The kind of model the project already has in `v2.heat.draft` and `stoked.py` | Not taken: nothing new |
| Python CFD libraries (fluidsim, PhiFlow, FEniCSx, a search of PyPI) | Incompressible or Boussinesq flow; no combustion, gas radiation or wall heat together | A research code to write the physics into, not a tool | **Snippet only.** Not taken |
| Ansys Fluent and CFX (through PyFluent, PyCFX) | Commercial; what most published kiln CFD uses | Needs a licence | Not taken |
| EN 13384-1 calculators | The chimney standard's steady method | See `chimney-heat.md` §6 | Not taken |

No published CFD of a potter's wood kiln was found (**NOT FOUND**). The nearest found were a
brick kiln fired with pine in Fluent, a wood stove's flue, and a sauna stove with its chimney
in FDS (all **Snippet only**).

## 2. How it is set up here

| Step | Command |
|---|---|
| The bundle (203 MB, kept out of the repo) | `scripts/modeling/fetch.py <the release's _lnx.sh> fds-6.11.2-lnx.sh` |
| The container | `docker build -t kiln-fds:6.11.2 -f scripts/modeling/fds-image/Dockerfile scratch/sources`, through WSL |
| A case from a resolved kiln | `scripts/modeling/fds.py case <design.yaml> <name> [cells=… air=… \| at=<ware °C> inlets=open\|held soot=… seconds=…]`: settled at the rating at an air ratio with the inlets open, or at a point in the design's own firing with the 1-D model's air let in |
| A point of a printed firing log (the fast-fire kiln's Table A-1) | `… case <design.yaml> <name> at=<ware °C> firing=logged damper=<the log's setting>`: the 1-D model's state at the minute the log has the ware there, the flue dampered as the log says, FDS finding the air (§5.9) |
| FDS's fire at the air ratio meant, on the air FDS draws | `… fuel=<share>`: that share of the 1-D model's fuel (§5.9) |
| Run one or several, one after another | `wsl -d Debian --cd <repo> -- bash scripts/modeling/fds-image/run.sh 4 <name>...`, in the background |
| Read it beside the 1-D model | `scripts/modeling/fds.py read <name>`; `series <name>`; `picture <name>` (with `--with fdsreader`) |

FDS is a program run beside the engine, not a dependency of it: nothing under `core/` imports
it (ADR 0002). `fdsreader` (LGPL-3.0) is used by the picture alone, through `uv run --with`.

**What a case holds** (`fds.py`, a groundhog only so far):

- the kiln's inside as blocks on the grid: side walls, the vault in steps a column of cells at
  a time, the end walls with the inlets and the exits cut at whole cells, the riser and fill,
  the setting as the design's pieces, each its own square post (one block in the runs made
  before 2026-12-07: §5.4), the chimney in the 1-D model's four pieces;
- every hot face held at a temperature: brick and ware at the rated temperature, each chimney
  piece's face at the 1-D model's, the outside faces at the vault's outside temperature;
- the fuel as a gas let off the whole firebox floor at the 1-D model's rate: the project's
  wood surrogate CH₁.₄₃O₀.₆₆ with the wood's water in it as vapour, its heat the wood's net
  as fired. It comes in at the room's temperature from a floor that takes no heat, as the
  1-D model's fuel does;
- the air: either the inlets open to the room, so FDS finds it (`inlets=open`), or the
  inlets shut and the 1-D model's air blown in over their whole area at the room's
  temperature (`inlets=held`). The second stands for a stoker holding the air back. It
  gives the right air but not the jet a half-bricked inlet would make;
- measurements: the air in, the gas out of the chamber and the chimney's top, gas
  temperatures in the firebox, over the ware (front and back, low and at the crown), at the
  exits and in each chimney piece; the heat to the brick, to each half of the ware, to each
  row and each file of its pieces and to each chimney piece; the gas between the pieces of
  the middle row, beside them and over them; what burns in the kiln and in the chimney;
  pressures in the firebox, before and behind the setting, at the chimney's foot and under
  its top.

**Read in the FDS User Guide** (6.11.2; cached under `scratch/pdf-cache/FDS_User_Guide`):
simple chemistry and the heat of combustion (§13.2.1–13.2.2), radiation and the path length
of the gray gas model, "a useful rule of thumb … 4V/A" (§14.3.1), the WSGG model "an
experimental feature" (§14.3.3), stack effect (§16.5.1), mass and enthalpy flow through a
plane and the heat flux quantities (§22.10.10–22.10.13).

## 3. The first resolved run (Run)

David Meaders's groundhog at cone 10, the 1-D model's clear fire (air ratio 1.2: 129.6 kg of
dry wood an hour), no soot, FDS's gray gas over a 0.5 m path. 253,440 cells of 1½ in across and
up and 3 in along; the inlets and exits cut at their true 243 and 236¼ sq in. Ten seconds of
flow, settled by the fourth; averaged over the last five. About an hour on four cores.

| | 1-D model | FDS |
|---|---|---|
| Air drawn | 916 kg/h | 689 kg/h |
| Air ratio that leaves | 1.2 | 0.9 |
| Gas at the exits | 1357 °C | 1357 °C |
| Gas in the chimney's four pieces | 1347, 1320, 1287, 1254 °C | 1342, 1318, 1279, 1236 °C |
| Fire | 647 kW | 651 kW, of which 577 in the kiln, 28 in the chimney, the rest above its top |
| Heat kept: to brick and ware | 145.0 kW | 146.8 kW |

What only FDS shows:

- **The kiln is uneven front to back.** The gas over the front half of the ware floor is
  1450 to 1455 °C and over the back half 1366 to 1384 °C. The front half of the setting takes
  29.7 kW and the back half 13.6 kW, 2.2 times as much. The 1-D model holds the whole chamber
  at one temperature and cannot see this. It is what is said of groundhogs: Olsen on their
  cool back corners (p.113, **Read** in `kiln-reference.md`).
- **Where the fire is.** Cold air runs in along the firebox floor, the flame stands against
  the riser, and the hottest gas crosses the front of the setting under the crown
  (`scratch/fds/hogfine/hogfine-temperature.png`).
- **The air comes in pulses.** The flow through the inlets swings by two thirds of its mean
  from quarter second to quarter second; the flow out of the exits is steady to 7 %.
- **With the air short, flame leaves the chimney.** FDS drew less air than the fuel let in
  needs, so a tenth of it burned in the chimney and above its top.
- **The pressures.** 3 Pa under the room's at the firebox floor, 23 Pa under at the chimney's
  foot: nearly all the draft is spent between the chamber and the chimney, at the exits and
  the turn up, as the 1-D model's path also says (22 of its 27 Pa).

## 4. What the two models disagree on, and what it means

| | 1-D model | FDS, this grid | Reading |
|---|---|---|---|
| Loss across the exits and the turn into the chimney | 22.1 Pa at 1,074 kg/h of gas | about 23 Pa at 847 kg/h (the chimney foot's 23 Pa under the room, the chamber taken near the room's pressure at the exits' height) | per unit of flow squared FDS is about 1.7 times the handbook fittings (**Derived**) |
| Loss at the inlets | 1.4 Pa at 916 kg/h | about 3 Pa at 689 kg/h, pulsing | FDS several times higher (**Derived**) |
| Heat to the chimney's faces | 49 kW | 15 kW | not like for like: in FDS the faces also radiate out of the open top, and gas burns in the flue |

If FDS is right, the kiln's air at cone 10 is about three quarters of what the 1-D model's
handbook fittings give, and everything that follows from the air (the top-end fire, the last
hour's climb) shrinks with it. But three cells across an opening is a coarse cut of a jet, and
a grid's effect has to be shown, not assumed.

**The finer run** (`hogref`, 2026-12-07: the cells halved across and up in the front and back
36 in of the kiln, round the inlets, the firebox, the exits and the turn; 377,856 cells, six
across each opening; 8 s). Both runs over the same seconds, 4 to 8
(`scratch/fds/window.py 4 8 hogfine hogref all`):

| | First grid | Refined at the openings |
|---|---|---|
| Air through the inlets (it pulses) | 648 kg/h | 657 kg/h |
| Gas out of the chamber, less the fuel: the air | 692 kg/h | 658 kg/h |
| Firebox / chimney's foot, under the room | 2.8 / 23.5 Pa | 2.0 / 24.1 Pa |
| Gas at the exits; in the chimney's four pieces | 1361; 1348, 1323, 1286, 1243 °C | 1363; 1354, 1333, 1288, 1239 °C |
| Burned in the kiln / in the chimney | 582 / 34 kW | 533 / 38 kW |
| Heat to the setting's front / back half | 30.8 / 14.4 kW | 30.1 / 14.9 kW |
| Heat to the brick (it swings by a third) | 99.9 kW | 74.7 kW |

- **The air is the grid's to within 5 %, and not upward.** Six cells across each opening
  draw what three did. FDS's quarter less air than the 1-D model is not made by the cells
  at the openings. §4 stands as a disagreement between FDS and the handbook's fittings.
  *(2026-12-09: not as it stands. On FDS's own tests at these cell counts a single opening's
  loss is off by a quarter under to twice over, by its shape, which is the size of the whole
  disagreement; this run refined the kind that does not change: §4.1.)*
- **The heat to the brick is not settled at this point of the firing.** Refining the firebox
  took 49 kW off what burns in the kiln and 25 kW off the brick's heat, so §3's agreement on
  the heat kept at cone 10 (145.0 against 146.8 kW) was closer than this grid can show. With
  the air short the flame's place decides where the heat goes, and that moves with the cells.
  The points from 150 to 1000 °C (§5.2), where the fire has air to spare, are not touched by
  this; they were not refined either.

**Does it matter to the firing?** The 1-D model was fired with every loss in its path
multiplied by a factor (each fitting's coefficient, each duct's friction length;
`scratch/chimney/tighter.py`, **Run**), which is §6's item 4 tried without changing the
engine:

| Losses | Draws at 1285 °C, air ratio 1.2 | Firing at 100 °C an hour | Dry wood | All the air taken from |
|---|---|---|---|---|
| × 1, the handbook's | 916 kg/h | 12.7 h | 728 kg | 1268 °C |
| × 1.5 | 733 kg/h | 13.7 h | 838 kg | 1191 °C |
| × 1.65 | 695 kg/h | 14.3 h | 903 kg | 1173 °C |
| × 1.8 | 663 kg/h | 15.3 h | 1,002 kg | 1154 °C |
| × 2 | 625 kg/h | 18.1 h | 1,293 kg | 1133 °C |
| × 2.5 | 552 kg/h | not in 48 h (1256 °C) | | 1083 °C |

FDS's 658 to 692 kg/h is losses of 1.65 to 1.8 times the handbook's, the same 1.7 the first
row of the table above gives for the exits and the turn. With them the kiln still reaches
cone 10 at the design's reducing fire, in 14 to 15 hours in place of 12.7, on a quarter to
two fifths more wood, and the stoker runs out of spare air about 100 °C sooner. The margin
is not wide: at twice the handbook's losses the last 150 °C take seven hours, and at two and
a half the design's fire (air ratio 0.9 to the end, 100 °C an hour asked for) stalls short.
That is a statement about that fire, not the kiln: the firer's other choices at the top (a
clearer fire, more time) were not tried here.
The engine still uses the handbook's fittings. Whether its report should carry FDS's draw as
a second, slower firing is the owner's to say (§6, item 4).
*(2026-12-09: the question is withdrawn. The table above is still what the kiln would do with
tighter fittings, but FDS's draw on these grids is no reason to think it has them: §4.1.)*

### 4.1 FDS's own test cases at this project's cell sizes (plan stage B; Run, 2026-12-09)

NIST checks FDS against known answers on fine grids. Four of its cases were recut here with
the number of cells a kiln case has across a flue or an opening (three to six), NIST's set-up
kept and the cells changed (`scratch/verify/cases.py` writes them from the inputs at the
FDS-6.11.2 tag, `read.py` reads them; a fifth case, the plain stack, is this project's own).
The question of §4 is the one they were run for: is FDS's smaller draw the grid's?

**A sharp opening** (NIST's `thick_orifice`: air at 0.5 m/s in a duct 2 m square through a
baffle with an opening 1 m square, a quarter of the duct's area; the pressure lost across it
in the duct's velocity heads, against Idelchik's thick-edged orifice as the 1-D model has it,
`draft.py`'s diagram 8-4. NIST's own case is the last row and has Idelchik's 27.4 heads and
4.09 Pa; cubes in every case):

| Case | Cells across the opening | Cells through the baffle | Lost, Pa | In heads | Handbook's | FDS over handbook |
|---|---|---|---|---|---|---|
| `or-2-1` | 2 | 1 | 7.64 | 50.7 | 25.2 | **2.01** |
| `or-3-1` | 3 | 1 | 6.66 | 44.3 | 27.0 | **1.64** |
| `or-4-1` | 4 | 1 | 6.70 | 44.5 | 27.4 | 1.62 |
| `or-4-2` | 4 | 2 | 6.63 | 44.1 | 25.2 | 1.75 |
| `or-5-2` | 5 | 2 | 5.93 | 39.4 | 26.6 | 1.48 |
| `or-6-1` | 6 | 1 | 5.27 | 35.0 | 28.0 | **1.25** |
| `or-6-2` | 6 | 2 | 5.56 | 36.9 | 27.0 | 1.37 |
| `or-6-3` | 6 | 3 | 5.47 | 36.4 | 25.2 | 1.44 |
| `or-10-4` | 10 | 4 | 4.72 | 31.4 | 26.6 | 1.18 |
| `or-20-8`, NIST's | 20 | 8 | 4.26 | 28.3 | 26.6 | 1.07 |
| `or-3-6` | 3 | 6 | 1.81 | 12.0 | 15.8 | **0.76** |
| `or-6-12` | 6 | 12 | 1.94 | 12.9 | 15.8 | **0.82** |
| `or-12-24` | 12 | 24 | 1.71 | 11.4 | 15.8 | **0.72** |
| `or-40-80` (2026-12-11) | 40 | 80 | 1.61 | 10.7 | 15.8 | **0.67** |

(The pressure is read on the duct's axis, level stretches before and after: `orline.py`. An
odd count of cells puts the opening half a cell off the duct's centre. The last four are this
project's: the baffle twice as thick as the opening is wide, as a hole through a 9 in wall
is. `or-40-80` is 4.1 million cells and took 11¾ hours; a first run of it was lost at 16.7 s
of its 30, and its average over 10 to 16.7 s read 10.8 heads where the whole run's over 10 to
30 s reads 10.7, so the length of the average is not what the figure hangs on. The stretch
after the baffle is not quite level in any of the four: at forty cells the pressure in the
window read is still 0.2 to 1.0 of a head under the open end's.)

- **A thin plate with a hole two to six cells across loses far more pressure in FDS than
  the handbook gives it, and than FDS itself gives it on a fine grid**: twice at two cells,
  1.6 times at three and four, 1.25 to 1.44 at six, 1.18 at ten, 1.07 at twenty. A damper's
  slab, a mouth's cover and a brick stood in an inlet are openings of this kind.
- **An opening twice as long as it is wide loses less than the handbook's on every grid, and
  a fine grid does not bring it back: 0.76, 0.82 and 0.72 at three, six and twelve cells,
  0.67 at forty.** Refining the plate's hole brings FDS to the handbook; refining this one
  takes it further off. So this difference is not a coarse grid's error: FDS and the
  handbook's thick-edged opening differ by a third on this shape with the opening resolved.
- **The difference is the sharp edge going in.** The handbook's 15.8 heads are, in the
  duct's heads, 6.0 for the sharp edge (0.375 of the opening's own velocity head) with 0.2
  for its length, 9.0 for the widening at the far end and 0.6 for friction
  (`scratch/verify/parts.py`). FDS's whole less that widening and friction leaves 2.4, 3.3,
  1.8 and 1.0 heads for the edge at three, six, twelve and forty cells: least on the finest
  grid. On the axis at forty cells the pressure falls from 1.52 Pa before the baffle to
  -0.73 Pa a quarter of the way through the opening and -0.85 Pa near its far end, where a
  stream that only speeds up, losing nothing, would be at -0.74 Pa. A stream narrowed at
  the edge would run faster on the axis and read far lower there: FDS shows none.
- **The handbook is the one the measurements bear out (found 2026-12-11, the same day, after
  this bullet first said it was not shown).** NIST's own case tests FDS against the handbook
  on the thin plate only (the baffle 0.4 of the opening's width), where they agree to 7 % at
  twenty cells. For a sharp-edged opening two or more widths long, Pearce and Lichtarowicz's
  measured discharge coefficient is 0.827 - 0.0085 l/d at Reynolds numbers of the order of
  10,000, so 0.81 at l/d 2 (**Read** at second hand, in Simpson and Ranade 2018, eq. 1; the
  1965 paper of Lichtarowicz, Duggins and Markland behind it is paywalled and **NOT READ**).
  That is a loss of 1/0.81² = 1.52 of the opening's velocity head with the head it throws
  away at a free exit, 0.52 for the edge and the bore (**Derived**); the handbook's parts
  for the same free discharge (0.5 for the edge, 0.02 for its length, 1 thrown away, 0.04
  of friction) come to 1.56, a coefficient of 0.80 (**Derived**). FDS's 0.07 of a head for
  the edge would be a coefficient of about 0.95, which the same paper reports only for an
  inlet rounded to half a diameter (Ohrn and others, at second hand). FDS's own developers
  say as much: in issue 10065 of its repository (2021, **Read** through a fetched copy of
  the thread) a sharp entry into a duct, expected to lose 0.5 of a head, lost almost none
  at 4 to 48 cells across and still not 0.5 at 80 and 160; a developer answered that the
  narrowed stream wants about 20 cells in each eddy, perhaps 200 across the duct, that this
  is no fault in the program, and that a known loss belongs on a duct of FDS's HVAC model.
  In discussion 14594 (2025-26) the rule for the velocity at an obstruction's corners was
  changed to no slip after a hole in a slab gave a coefficient of 0.77 where 0.65 to 0.70
  was expected (0.66 with the new rule, which this project's FDS 6.11.2 has by that
  thread's summary). So the 1-D model keeps the handbook's with reason, and **FDS's flow through
  a hole in a thick wall is too easy by a third of the loss, about a fifth of the flow at a
  given pressure (1/√0.67 = 1.22, Derived), on any grid this machine can run.**
- **At the kilns' own Reynolds numbers, near 1000 in an opening, the measured loss is
  higher than the handbook's constant, not lower.** The same correlation's Reynolds term
  (at second hand, and its printed form was garbled in the copy read: check before use)
  gives a coefficient of about 0.745 at l/d 2 and Re 1000, a loss about 18 % over the
  high-Reynolds figure. Not measured on a square opening or in hot gas (**NOT FOUND**).
  The whole reading, with what was and was not reached, is
  `scratch/reports/Judging FDS kiln setups by theory.md` §2.

**A plain stack** (this project's own case, cut because the heated duct below could not
answer: a flue 9 in square and 14 ft tall with 3 in walls that take no heat, standing in
still air, 100 W put into the gas in its lowest foot. The heat is the same on every grid, so
only the resistance changes. The stack's whole loss is its lift, the weight of the air it
displaces less its own, over the velocity head of its flow; the handbook has an entrance of
0.5, smooth-wall friction and an exit of 1.0 to 1.06, 2.1 to 2.2 heads in all at this flow,
Re 7,300 to 8,400):

| Case | Cells across | Flow, kg/h | Whole loss, heads | Over the handbook's | Entrance (handbook 0.5) | Friction factor in the middle 9 ft (Colebrook 0.033) | Pressure left at the top, heads (a free exit: 0) |
|---|---|---|---|---|---|---|---|
| `hs-3` | 3 | 108.9 | 3.80 | 1.76 | 1.66 | 0.029 | 0.68 |
| `hs-6` | 6 | 115.9 | 3.20 | 1.49 | 1.34 | 0.030 | 0.47 |
| `hs-9` | 9 | 119.0 | 2.95 | 1.38 | | | |
| `hs-12` | 12 | 122.0 | 2.76 | 1.29 | 0.98 | 0.037 | 0.25 |
| `hs-18` | 18 | 125.8 | 2.54 | 1.19 | | | |

(The parts are from the pressure over the still air's at eleven heights up the stack, read in
a second run of three of the cases; the entrance is everything up to 24 in, the heated foot
included.)

- **A flue three to six cells across, with an entrance and an exit, loses 1.5 to 1.75 times
  the handbook's pressure, and is still coming down at eighteen cells** (1.19), heading for
  the handbook's figure. With the lift fixed that is 75 to 82 % of the flow.
- **The friction along it is right on every grid** (as the duct test below finds); the
  excess is at the two ends. The entrance costs 1.7 heads at three cells and 1.0 at twelve
  where the handbook has 0.5, and the gas needs 0.7 to 0.25 of a head of pressure still in
  hand at the top to get out, where a free exit needs none.
- This and the thick opening do not agree on what a coarse entrance does (too much loss
  from still air into the stack; almost none from a duct into the opening). Why is not read.
- **It is not the open boundary standing too near.** `hsw-6` is `hs-6` with 10½ in of still
  air modelled round the stack where `hs-6` has 3 in, and 36 in under and over it where
  `hs-6` has 18 and 30: 115.4 kg/h and 3.23 heads against 115.9 and 3.20, the entrance 1.33
  against 1.34, the pressure left at the top 0.45 against 0.47. The excess at the two ends
  is the cells across the flue, not the room given round it. The same at three cells
  (`hsw-3`, 12 in of room round it): 109.3 kg/h and 3.75 heads against 108.9 and 3.80, the
  entrance 1.58 against 1.66, the top 0.67 against 0.68. (`hsw-3` was first cut with 10½ in
  of room, half a cell off its grid; that run is not used.)

**What the three say about §4.** At three to six cells across, FDS's pressure loss in a
single opening is off by a quarter under to twice over, depending on the opening's shape, and
the kilns' whole disagreement is inside that:

| Kiln case | Cells across its openings | FDS's air over the 1-D model's | The path's losses that makes |
|---|---|---|---|
| The groundhog, first grid (§3, §4) | 3 | 0.75 | 1.65 to 1.8 (§4's firing table; 1.7 at the exits and the turn) |
| The groundhog, the ware as pieces (§5.4) | 3 | 0.87 | 1.3 |
| The fast-fire kiln (§5.7, §5.8) | 3 across each inlet flue, 6 across the exit flue and the chimney | 0.84 to 0.89 | 1.26 to 1.42 (one over the share squared) |

So **FDS's smaller draw on these grids is not evidence that the handbook's fittings are too
easy**, and the slower firing worked out from it (14 to 15 h, or 13.2 h with the ware as
pieces) is not a finding about the kiln. The 1-D model's draw stands on the handbook. But
the tests do not show that the shortfall *is* the grid's either: a kiln's path has thick
openings (FDS too easy), a flue with an entrance and an exit (too tight) and, when held, thin
plates (too tight), and what they sum to on a kiln was not worked out. A kiln run with cubes
and twenty cells across every opening and the flue (days of computing here, not run; the
fast-fire kiln at half its cell size, twelve across its flue, is about a day) would take the
grid's error out of the flue and the plates. **It would not settle the holes through the
walls** (`or-40-80`, 2026-12-11): there FDS stays a third under the handbook however fine
the grid, so even a resolved kiln case would draw more air through its inlets and exits than
the 1-D model gives them, and the two would still differ for a reason that is not the grid.

**Why the refined groundhog run did not show any of this** (`hogref`, above: six cells
across each opening in place of three, the same air within 5 %). Its openings go through 9 in
walls, where the thick opening above reads the same at three cells and six. Its chimney,
where the stack test says the cells matter, was not refined above its foot. And its cells were halved across
and up but not along the kiln, four times as long as wide. The sentence above it, "the air is
the grid's to within 5 %", holds for that refinement only.

**Friction in a duct** (NIST's Moody-chart case: a smooth square channel driven by a force,
its friction factor against Colebrook's; NIST's own figure is 4.6 to 6.0 % over at 32 cells
across):

| Cells across | Re 8,500 (a kiln flue's) | Re 60,000 | Re 770,000 |
|---|---|---|---|
| 3 | 0.88 | 0.97 | 0.97 |
| 6 | 0.95 | 1.02 | 1.04 |
| 8 | 0.94 | 1.02 | 1.05 |
| 12 | 0.91 | 1.01 | 1.03 |

FDS's friction over Colebrook's. The middle column's flow was still gaining 3.6 % between the
run's middle and last thirds, so its friction is a little under what is printed. **Friction is
not why FDS draws less**: at a flue's flow and three to twelve cells it is 5 to 12 % under the
handbook's, and FDS's walls are smooth where the 1-D model's are rough brick.

**A heated duct** (NIST's `hot_chimney`: 0.18 by 0.84 m, 4 m tall, its inner faces 30 °C in
20 °C air; a correlation gives 0.0777 kg/s, itself ±20 to 25 %, and a film coefficient of
2.94 W/m²K):

| Case | Cells across the 0.18 m | Flow, kg/s | Of the correlation's | Film coefficient |
|---|---|---|---|---|
| `hc-6cm` | 3 | 0.0642 | 0.83 | 2.95 |
| `hc-3cm` | 6 | 0.0652 | 0.84 | 2.91 |
| `hc-3x6` | 6, the cells twice as tall | 0.0642 | 0.83 | 2.91 |
| `hc-2cm` | 9 | 0.0648 | 0.83 | 2.87 |
| NIST's, 2 cm | 9 | 0.0660 | 0.85 | 2.87 |
| NIST's, 1 cm | 18 | 0.0755 | 0.97 | 5.22 |
| NIST's, 5 mm | 36 | 0.0808 | 1.04 | 10.46 |

From three to nine cells across, and with cells twice as tall as wide, the duct draws the
same 83 to 84 % of the correlation's flow at the correlation's film coefficient. NIST's finer
grids draw more, but their film coefficient is then 1.8 and 3.6 times the correlation's: more
heat is going in, so they do not show the coarse duct short of flow for the heat it has. The
test does not transfer to a kiln as the plan hoped. Its flow is made by heat picked up at the
walls; a kiln's flue is fed gas already hot, and the weight of a column of gas is something
FDS has exactly on any grid (its hydrostatic test, `fds-practice.md`). The plain stack above
was cut to take the heat out of the question, and its answer (a coarse duct's two ends lose
too much) would give this duct a shortfall of about this size too.

**Radiation in a box** (NIST's `radiation_box`: a unit cube, one wall black and hot, five at
0 K; the flux reaching the far wall against the exact view factor, along that wall's
diagonal):

| Cells along the side | Angles | Mean | Least | Most |
|---|---|---|---|---|
| 20 (5 cm) | 100 | 1.045 | 0.930 | 1.114 |
| 26 (3.8 cm, this project's) | 100, FDS's default | 1.027 | 0.905 | 1.114 |
| 26 | 400 | 1.058 | 0.997 | 1.081 |
| 26 | 1000 | 1.064 | 1.025 | 1.074 |
| 52 | 100 | 0.999 | 0.840 | 1.147 |

At this project's cells and FDS's default angles the flux between two walls is 3 % high on
the mean and ±10 % from point to point (the rays' pattern). More angles take the pattern out
and leave 6 % high; finer cells with the same angles sharpen the pattern. So a whole face's
radiation is good to a few per cent and one small patch's to a tenth. That is small beside
the 17 to 40 % the brick's heat has moved at cone 10, which is the flame's place, not the
radiation solver's sums.

## 5. Points along the design's firing (Run)

The design's firing climbs 100 °C an hour, clear to 900 °C and reducing after
(`meaders-groundhog.yaml`, each a labelled choice). Each case holds the kiln as the 1-D model
has it at one minute of that firing: the ware and brick at that temperature, the chimney's
faces as warm as the firing has left them, that minute's fuel. Same grid as §3.

### 5.1 Every inlet open: what the kiln takes if nobody holds it back

| | Ware at 150 °C, 1.3 h in | Ware at 500 °C, 4.8 h in |
|---|---|---|
| Fire | 81 kW (16 kg of dry wood an hour) | 163 kW (33 kg/h) |
| Air the 1-D model's stoker lets in | 115 kg/h | 231 kg/h |
| Air the open kiln draws, 1-D model / FDS | 1,146 / 956 kg/h | 1,124 / 966 kg/h |
| Gas in the chamber, 1-D model (air held) / FDS (open) | 403 / 274 °C | 654 / 538 °C |
| Heat kept, 1-D model (air held) / FDS (open) | 65 / 15 kW | 108 / 10 kW |
| Under the room's pressure at the chimney's foot, FDS | 12 Pa | 18 Pa |

20 and 15 s of flow, settled by the sixth second; 41 and 49 minutes of computing.

- **The open draw.** FDS has the open kiln drawing 17 % and 14 % less than the 1-D model
  says the chimney would with nothing held back. At cone 10 it was 25 % less (§3). The gap is
  in the same direction at every point and grows with the fire.
- **A small fire in an open kiln heats nothing.** The kiln takes eight to ten times the air
  the fire needs, the gas is 120 °C cooler than the 1-D model's, and the brick and ware keep
  a tenth to a quarter of what the firing needs at that minute. These two runs are not a
  test of the 1-D model's firing, which holds the air back. They are what its "share" column
  means: early in a firing the stoker's hold on the air is what makes the kiln climb.

### 5.2 The 1-D model's air let in: the same fire in both

**The two early points** (cases `held-150`, `held-500`; 60 and 30 s of flow against 38 and
14 s for the chamber's gas to change; the heat to the brick steady from the tenth second):

| | Ware at 150 °C, 1.3 h in | Ware at 500 °C, 4.8 h in |
|---|---|---|
| Air let in, 1-D model / FDS | 115 / 111 kg/h | 231 / 229 kg/h |
| Gas in the chamber (FDS: its mean) | 403 / 373 °C | 654 / 659 °C |
| Heat kept: to brick and ware | 65.2 / 65.7 kW | 107.7 / 109.5 kW |
| Gas in the chimney's four pieces, 1-D model | 372, 307, 247, 204 °C | 627, 561, 489, 425 °C |
| The same, FDS | 136, 110, 110, 98 °C | 486, 348, 267, 215 °C |
| Heat to the chimney's faces | 9.4 / 0.5 kW | 23.5 / 2.5 kW |
| Lift (1-D model); the chimney's foot under the room (FDS) | 15.5 Pa; 6 Pa | 20.6 Pa; 12 Pa |
| Gas under the crown / low over the ware floor, FDS, front | 457 / 314 °C | 733 / 639 °C |
| The same, back | 401 / 283 °C | 643 / 573 °C |
| Heat to the setting's front half / back half, FDS | 4.7 / 2.7 kW | 9.8 / 3.6 kW |

- **The heat kept agrees within 2 %.** With the same wood and air, the brick and ware take
  what the 1-D model says they take. This is the figure a firing's hours and wood rest on.
- **The chimney figures at these two points are not to be used.** FDS's chimney gas is 200
  to 300 °C cooler than the 1-D model's and gives its faces a tenth of the heat. In FDS's
  answer that is outside air inside the flue: on the centre plane there is gas at 37 to
  90 °C from 24 in above the flue's foot to its top, where the faces are 255 to 404 °C and
  the kiln's gas 580 °C (`scratch/fds/flue.py held-500`), and nothing but outside air is
  colder than the faces. It is there in every run with the air held at the inlets (at
  850 °C too, in the flue's top 3 ft) and in none with the inlets open.
  **The owner's objection (2026-12-06): cold air going into a kiln's chimney is very
  improbable.** Three things say FDS's answer here is not the kiln's:
  1. The grid has three cells across the flue's 9 in. A two-way flow through an opening
     three cells deep is not resolved; it may be made by the grid.
  2. The state is the 1-D model's choice, not a recorded practice: the air held to 1.2
     times the fuel's need from the first hour by shutting the inlets, the chimney's top
     wide open. That leaves the 540 sq in flue moving gas at 0.15 to 1.4 m/s. No source
     here says a groundhog is fired so; with its inlets open the flue runs full (§5.1).
  3. "Cold inflow" at a stack's top is a named thing in chimney engineering (Jörg and
     Scorer, 1967; a Froude criterion), but when this was written that was **Snippet
     only** and not shown to apply to a kiln. (One experiment on it has been read since:
     §5.3.)
  **The finer run** (`flue-850`: the 850 °C point in 1½ in cubes, the flue six cells deep,
  507,000 cells, 12 s) did not make it go away. Against 530 kg/h leaving the top, 109 kg/h
  (± 95, in gusts) goes down through the plane one cell under the top and 16 kg/h (± 36)
  through the flue's middle. On the centre plane the coldest gas in the top foot is 207 °C
  (84 °C on the coarse grid) and 430 to 450 °C between 5 and 7 ft up, where the faces are
  630 to 700 °C; the top piece's mean is 674 °C against the 1-D model's 767 °C. So in FDS
  it is not the three cells: a wide flue moving at 1.4 m/s takes outside air into its top
  2 to 3 ft in gusts. It is a lip effect there, not a stream down the chimney, and the
  chimney's foot pulls the same (20 Pa under the room on both grids). The 500 °C point was
  run finer as it is built, with bricks in the inlets (§5.3).
  What this does not show is that a kiln does it. FDS has not been checked here against
  any measured chimney, reason 2 stands, and the owner's judgment is that it doesn't
  happen. The 1-D model's chimney stays as it is.
- **The chamber is layered when the fire is small.** 120 to 140 °C between the crown and
  the ware floor at 150 °C, 70 to 90 °C at 500 °C, and the exits are at the floor, so the
  kiln sends out its coolest gas. The 1-D model's one temperature for the chamber hides
  this, though its heat kept comes out right.

**The three hot points** (cases `fed-850`, `fed-1000`, `fed-1280`; 15, 12 and 10 s of flow
against 6, 4 and 2 s for the chamber's gas to change; about 40 minutes of computing each):

| | 850 °C, 8.3 h, clear | 1000 °C, 9.8 h, reducing | 1280 °C, 12.6 h, reducing |
|---|---|---|---|
| Wood, dry | 62.2 kg/h | 87.4 kg/h | 163.6 kg/h |
| Air let in, 1-D model / FDS | 440 / 437 kg/h | 463 / 455 kg/h | 867 / 861 kg/h |
| Heat kept: to brick and ware | 147.8 / 146.3 kW | 165.8 / 165.1 kW | 194.5 / 149.6 kW |
| Gas in the chimney's four pieces, 1-D model | 942, 891, 828, 767 °C | 1078, 1028, 967, 906 °C | 1358, 1326, 1286, 1245 °C |
| The same, FDS | 901, 869, 816, 709 °C | 1059, 1027, 977, 914 °C | 1391, 1360, 1312, 1258 °C |
| Heat to the chimney's faces | 42 / 29 kW | 49 / 43 kW | 62 / 55 kW |
| Burned in the kiln; in the chimney, FDS | 303; 5 kW | 370; 17 kW | 671; 53 kW |
| Firebox against the room, FDS | 18 Pa under | 17 Pa under | 12 Pa over |
| Heat to the setting's front half / back half, FDS | 20.9 / 7.6 kW | 25.6 / 11.0 kW | 36.2 / 22.6 kW |

A first set of these three (`held-…`) had a flaw: the face the air was blown through was
left black and at the room's temperature, so the hot brick radiated to it, and the heat
kept came out 9, 18 and 46 kW lower than in the table. An inlet open to the room does lose
heat this way, down the tunnel the wall's thickness makes, and the 1-D model leaves it out
by its own account (`groundhog_heat.py`); but a flush black face overstates it and it is
not the 1-D model's fire. The face now takes no radiation. The first set's 11 % shortfall at
1000 °C was that face and nothing else.

- **The heat kept agrees within 1 % at 850 and 1000 °C,** as it did at 150 and 500 °C.
  From the first hour to 1000 °C, clear and reducing, the 1-D model's brick and ware take
  what FDS's do when both are given the same wood and air.
- **At 1280 °C FDS keeps 23 % less, and there the reason is where the fuel burns.** FDS
  burns 671 kW in the kiln and a further 53 kW in the chimney; the 1-D model burns all the
  air allows before the exits. The 45 kW the kiln doesn't keep is about that (**Derived**,
  roughly: in both models the heat burned in the kiln less the heat kept is what the gas
  carries out, and the gas leaves at much the same temperature). At 1000 °C the chamber's
  gas takes 4 s to change and 17 kW burns late; at 1280 °C it takes 2 s.
- **The gas's temperatures agree up the chimney** within about 40 °C at every piece but one
  (FDS's figures are plain means over a volume, not weighted by the flow). The top piece at
  850 °C runs 58 °C cool: the cold air of the early points still reaches it now and then.
- **At 1280 °C the 1-D model's air has to be pushed in.** The 1-D model has the chimney
  drawing 867 kg/h at that minute with nothing held back. FDS, made to take it, has the
  firebox 12 Pa over the room: the kiln would not draw that much itself. This is §4's
  disagreement again, from the other side, and it waits on the same finer run.
- **Front to back.** The front half of the setting takes 2.7, 2.3 and 1.6 times the back
  half's heat: the kiln evens out as the fire grows and the flame reaches further back.
- **The stoker's hold.** With the air held to half the open draw the firebox is 17 to 18 Pa
  under the room (3 to 4 Pa with the inlets open). That drop is what the bricked-up inlets,
  or a damper doing the same work, have to make.

### 5.3 The slow start as it is built: a damper, bricks in the inlets, a small open fire

The owner (2026-12-06): a groundhog's slow start is made with a small fire, a part-shut
damper and variable inlets, all three. §5.2's state (air blown in at shut inlets) is none of
them, so the 500 °C point was cut as built, the fire the 1-D model's held firing (32.7 kg/h
of dry wood, 231 kg/h of air wanted), FDS left to find the air. 30 s of flow each, averaged
over the last 15; the coarse grid (the flue three cells deep).

| | A damper: `damp-500` | Bricks: `brick-500` |
|---|---|---|
| Left open | 54 sq in of the flue's 540; inlets all open | 27 sq in of the inlets' 243; the flue's top open |
| The 1-D model's opening for 231 kg/h (the report's table, between hours 4 and 5) | about 38 sq in | about 21 sq in |
| Air drawn, FDS | 279 kg/h | 213 kg/h |
| Firebox / chimney's foot / under the top, against the room | −0.8 / +0.9 / +17.5 Pa | −14.8 / −12.2 / −0.9 Pa |
| Heat kept, 1-D model / FDS | 107.7 / 102.2 kW | 107.7 / 109.4 kW |
| Gas in the chimney's four pieces, 1-D model | 627, 561, 489, 425 °C | the same |
| The same, FDS | 567, 527, 473, 432 °C | 465, 339, 258, 208 °C |
| Heat to the chimney's faces, 1-D model / FDS | 23.5 / 16.6 kW | 23.5 / 1.3 kW |
| Coldest gas in the flue, 5 to 8 ft up (faces 255 to 321 °C) | 397 °C | 31 °C |
| Gas going down under the top / halfway up | 85 / 35 kg/h | 422 / 337 kg/h |
| Heat to the setting's front half / back half | 9.4 / 3.6 kW | 7.3 / 2.1 kW |

- **With a damper nothing comes down the chimney.** The gas under the slab is 17.5 Pa over
  the room, so the only way through the slot is out. Every cell of the flue is hotter than
  its faces, and FDS's chimney is within 60 °C of the 1-D model's at every piece. The 85 kg/h
  "going down" under the slab is the kiln's own gas turning under it.
- **The damper's opening, sized as an orifice, is about right.** 319 kg/h of gas (the air and
  the fuel) leaves through 54 sq in at 17.5 Pa and about 455 °C: a coefficient of 0.62
  (**Derived**: ṁ / (A·√(2ρΔp)), ρ 0.48 kg/m³). The 1-D model uses 0.65 to 0.70, a wall
  opening's, for want of a damper's own. The slot is four cells wide, so 0.62 against 0.65 is
  no finding; it says the borrowed figure is not far off.
- **The bricked inlets' the same:** 213 kg/h through 27 sq in at 14.8 Pa is 0.57. Each open
  part is two or three cells, so again no finding, but both run low, and the report's openings
  may be a tenth to a fifth small.
- **With bricks and an open top, FDS has outside air down the flue, and the finer grid does
  not take it away.** The same case in 1½ in cubes, the flue six cells deep (`brickfine-500`,
  507,000 cells, 20 s), against the coarse one:

  | | Coarse | Fine |
  |---|---|---|
  | Air drawn | 213 kg/h | 219 kg/h |
  | Firebox / chimney's foot, against the room | −14.8 / −12.2 Pa | −15.0 / −12.3 Pa |
  | Gas in the chimney's four pieces | 465, 339, 258, 208 °C | 449, 335, 266, 214 °C |
  | Gas going down under the top / halfway up | 422 / 337 kg/h | 365 / 284 kg/h |
  | Coldest gas in the flue, 5 to 8 ft up | 31 °C | 29 °C |
  | Heat kept | 109.4 kW | 113.0 kW |

  About 240 kg/h of gas has the whole 540 sq in to leave by, which is 0.45 m/s if the flue
  were full of it (**Derived**), and FDS has it rising in part of the flue while outside air
  falls in the rest, to within 2 ft of the foot. At 850 °C and 1.4 m/s the finer grid cut it
  to the top 2 to 3 ft (§5.2); at 2 m/s (the open fire) there is none.
- **A published experiment has the same pattern.** Chu, Chu and Rahman (2012, **Read**)
  watched smoke in a 1.1 m model chimney over a 1 kW heater: outside air came in at the top's
  middle; a wire mesh (a resistance) at the top stopped it; a mesh at the bottom, on the
  inlet, made it worst and cut the draft by up to half. A damper is a resistance at the top
  and bricks one at the inlet. Chu, Rahman and Kumaresan (2012, abstract **Read**) put it
  mainly to "the relative ease in either drawing cold air from inlet or from outlet". Their
  chimney is a tenth of this one, its air a few tens of degrees warm, so it shows the thing
  exists and which way a resistance moves it, not that this kiln does it.
- **What it would change if the kiln does it.** Not the firing: the air (219 against 231
  kg/h) and the heat kept (113 against 108 kW) stand. The chimney's foot pulls 12 Pa where the
  1-D model has 20.6 Pa of lift, so the inlets want opening about a third wider than the
  report's figure (27 sq in passed 219 kg/h; the report has 21 for 231), and the chimney's
  brick is heated a tenth as much. The owner's judgment (§5.2) is that a kiln's chimney does
  not take cold air in; that holds in FDS for the damper and for the open fire. For bricks
  under a wide-open top it is FDS and a model-scale experiment against that judgment, with no
  measurement of a kiln on either side. The 1-D chimney stays as it is and the question is
  the owner's (§6, item 7).
- **What does differ between the two, whatever the flue does:** a damper leaves the chamber
  at the room's pressure and the chimney over it; bricks leave the whole kiln 12 to 15 Pa
  under the room. The 1-D model takes them as one firing, which is right for the air and the
  heat kept (5 % and 2 % here), and says nothing about which way a crack or a spy hole blows.

**The small fire with everything open** (`open-500`: the same minute of the 1-D model's
firing held by the wood alone, `stoked.fire(open_up=True)`; 67.7 kg/h of dry wood, twice the
held firing's; 15 s of flow against 3 s for the chamber's gas to change):

| | 1-D model | FDS |
|---|---|---|
| Air | 1,044 kg/h to the fire, of 1,214 the chimney would draw | 890 kg/h drawn |
| Air ratio | 2.6 | 2.2 |
| Gas in the chamber; at the exits | 680 °C | 745 °C (its mean); 675 °C |
| Heat kept: to brick and ware | 107.7 kW | 134.6 kW |
| Gas in the chimney's four pieces | 673, 656, 635, 615 °C | 657, 639, 621, 604 °C |
| Heat to the chimney's faces | 28.2 kW | 15.8 kW |
| Coldest gas in the flue (faces 454 to 510 °C) | | 576 °C |
| Gas going down under the top / halfway up | | 0.0 / 0.1 kg/h |
| Firebox / chimney's foot, against the room | lift 22.2 Pa | −4.2 / −19.3 Pa |
| Heat to the setting's front half / back half | | 13.3 / 6.8 kW |

- **The flue runs full and hot,** within 20 °C of the 1-D model's at every piece, and nothing
  comes down it. This is the way of holding a kiln back that leaves the chimney as the 1-D
  model has it.
- **FDS draws 15 % less air than the 1-D model's fire takes** (27 % less than the 1-D chimney
  would draw), so its fire is thicker, its chamber 65 °C hotter, and the brick and ware keep
  25 % more. It is §4's disagreement at another point: with every opening free FDS's kiln
  draws about three quarters of the 1-D model's air (83 and 86 % in §5.1, 73 % here, 75 % in
  §3). If FDS is right, the open firing wants less wood than the report's 2,779 lb, since
  less of it goes to heating spare air.
- **The kiln is more even this way:** the front half of the setting takes 1.9 times the back
  half's heat, against 2.6 with a damper and 3.6 with bricks at the same minute.

**The inlets in FDS and in the 1-D model.** Taking the firebox's pressure as the inlets'
drop (it is one point in the firebox, with the fire round it, so roughly), FDS's inlets pass
air as an orifice of 0.50 here, 0.46 in §3's run and 0.57 bricked down (**Derived**). The 1-D
path gives the open inlets an entry, a 9 in duct and an expansion, 1.4 Pa at 916 kg/h, which
is 0.88 as an orifice (**Derived**), and its hold uses 0.65 to 0.70. The inlets are a small
part of the path's loss (1.4 of 26 Pa), so this alone moves the 1-D draw by a few per cent;
it is recorded because the two figures inside the 1-D model do not agree with each other.

### 5.4 The setting as pieces standing apart, not a block

The owner (2026-12-07): the ware "is not a uniform block, but has many holes and openings to
allow gas and heat to circulate. It will also be arranged to allow more flow in certain
areas, like the sides and top." The design's setting is now 20 round pieces 9 in across and
20 in high, four abreast in five rows (each a labelled choice: `kiln-settings.md` §8). FDS
takes each as its own square post on the grid: 9 by 9 by 19½ in, 3 in apart side by side (the
design's 2⅔ in), 7½ in clear of each side wall, the vault 10½ in over them at the crown; the
rows 3, 3, 6 and 3 in apart (the design's 3¾ in each, moved to whole cells), the last 3 in
from the back wall. The posts show the gas 109 sq ft, the round pieces 87, the block 47.

Two of the earlier points were run again with nothing else changed (the same grid; the fire
the 1-D model's with the pieces): cone 10 with every opening free (`ware-1280`, against §3's
run) and the 850 °C point with the 1-D model's air let in (`ware-850`, against `fed-850`).

**Where the gas goes**, through the plane across the middle row:

| Way past the row | Open there | Cone 10: 917 kg/h of gas | 850 °C: 503 kg/h |
|---|---|---|---|
| Between the pieces (three lanes of 3 in) | 176 sq in, 25 % | 127 kg/h, 14 % | 28 kg/h, 6 % |
| Beside them (two lanes of 7½ in) | 292 sq in, 41 % | 272 kg/h, 30 % | 140 kg/h, 28 % |
| Over them, under the vault | 244 sq in, 34 % | 518 kg/h, 56 % | 336 kg/h, 67 % |

- **The gas takes the top.** A third of the open section carries over half the gas at cone
  10 and two thirds at 850 °C. Per square inch the way over the pieces passes 1.6 to 2
  times the mean, the side lanes 0.7, the lanes between the pieces 0.6 at cone 10 and 0.2 at
  850 °C. As speeds that is about 4, 2 and 1½ m/s at cone 10 and 2, 0.7 and ¼ m/s at 850 °C
  (**Derived** from the flows, the areas and the gas's density at its temperature there).
- **A small fire leaves the lanes between the pieces nearly still.** The hot gas rides under
  the crown and comes down to the exits only at the back wall. This is the layering of §5.2,
  now with ware standing in the cool layer.
- **The lanes are two cells wide here; with four they carry a quarter more.** The grid check
  at the end of this section has 18 % of the gas between the pieces at cone 10 where two
  cells have 14 %, still under the lanes' 25 % of the open section, and the top still takes
  over half. The 850 °C point was not run finer.
- **The setting is a choice, and this is that choice's answer.** Nothing drawn says how
  Meaders set his kiln. Wider lanes, a lower setting or bag walls would move every figure in
  the table; the tool cuts whatever the design gives.

**Cone 10, every opening free, the clear fire** (5 to 10 s in both):

| | Block (§3) | Pieces |
|---|---|---|
| Wood, dry (the 1-D model's at air ratio 1.2) | 129.6 kg/h | 124.5 kg/h |
| Air drawn, 1-D model / FDS | 916 / 689 kg/h | 880 / 765 kg/h |
| FDS's air as a share of the 1-D model's | 75 % | 87 % |
| Firebox / chimney's foot, under the room | 3.1 / 23.4 Pa | 3.2 / 22.2 Pa |
| Gas at the exits; in the chimney's four pieces, FDS | 1357; 1342, 1318, 1279, 1236 °C | 1358; 1341, 1310, 1273, 1230 °C |
| Gas low / under the crown, front | 1455 / 1450 °C | 1436 / 1439 °C |
| The same, back | 1384 / 1366 °C | 1353 / 1369 °C |
| Heat to the setting's front half / back half | 29.7 / 13.6 kW | 40.4 / 20.6 kW |
| Heat to the brick (it swings by a third) | 103.5 kW | 66.1 kW: 49 over the window's first half, 81 over its second |
| Heat kept, 1-D model / FDS | 145.0 / 146.8 kW | 143.5 / 127.1 kW |
| Burned in the kiln / in the chimney | 577 / 28 kW | 586 / 24 kW |

**The 850 °C point, the 1-D model's air let in** (7.5 to 15 s in both):

| | Block (`fed-850`) | Pieces |
|---|---|---|
| Wood, dry | 62.2 kg/h | 61.1 kg/h |
| Air let in, 1-D model / FDS | 440 / 437 kg/h | 432 / 429 kg/h |
| Heat kept, 1-D model / FDS | 147.8 / 146.3 kW | 147.8 / 148.9 kW |
| Heat to the brick | 117.9 kW | 114.0 kW |
| Heat to the setting's front half / back half | 20.9 / 7.6 kW | 25.3 / 9.6 kW |
| Gas in the bottom 12 in, front / back | 1087 / 964 °C | 1012 / 903 °C |
| Gas under the crown, front / back | 1048 / 945 °C | 1058 / 962 °C |
| Gas at the exits | 924 °C | 906 °C |
| Firebox / chimney's foot, under the room | 17.6 / 20.6 Pa | 18.4 / 19.5 Pa |

- **FDS's kiln draws a tenth more air with the pieces than with the block; the 1-D model's
  draws 4 % less.** The two models moved toward each other: FDS's draw is 87 % of the 1-D
  model's where it was 75 %. In FDS the way from the firebox to the chimney's foot loses a
  fifth less per unit of flow squared than it did (19.0 Pa at 916 kg/h of gas against
  20.3 Pa at 847, **Derived**). The likely reason, not shown by these runs: the block stood
  45 in wide and 3 in from the back wall, across the exits at the floor, so the gas for the
  middle exits had to come down a 3 in slot behind it; pieces let it reach them along the
  lanes. If so, part of §4's "1.7 times the handbook's loss" was the block's, not the
  kiln's. In the 1-D model the block was a short narrowing and the pieces are five rows of a
  thick grid, which cost it more (the next table but one).
- **What that does to §4's slower firing.** FDS's 765 kg/h is the 1-D model with every loss
  in its path 1.3 times the handbook's (`tighter.py` with the pieces, **Run**: × 1.3 draws
  762 kg/h, fires in 13.2 h on 773 kg of dry wood; × 1.4, 732 kg/h, 13.5 h, 803 kg; the
  handbook's own, 880 kg/h, 12.7 h, 716 kg). So the firing FDS's draw would give is half an
  hour and a twelfth more wood over the report's, not the two hours and a third of §4.
- **The ware takes more heat, though far less than its face grew.** 2.3 times the face
  takes 1.41 times the heat at cone 10 and 1.22 times at 850 °C. A square foot of the posts
  takes half to three fifths of what a square foot of the block did: the faces turned to each other see
  ware at their own temperature and slow gas.
- **The kiln is still uneven front to back, a little less so:** the front half of the
  setting takes 2.0 times the back half's heat at cone 10 (2.2 with the block) and 2.6 times
  at 850 °C (2.7). Pieces standing apart do not cure a groundhog's cool back.
- **At 850 °C the heat kept still agrees within 1 %** (148.9 against 147.8 kW), as it did
  with the block. The brick gives up 4 kW and the ware gains 6.
- **At cone 10 the heat kept is not to be read off this run.** The heat to the brick
  averages 49 kW over one half of the window and 81 kW over the other; §4 found the same
  quantity moving 25 kW with the grid. The 11 % by which FDS falls short of the 1-D model
  here is inside that.
- **Low among the pieces the gas is cooler than the block's lanes were,** by 20 to 30 °C at
  cone 10 and 60 to 75 °C at 850 °C, and it leaves the exits 18 °C cooler at 850 °C: the
  pieces take more out of the gas that does pass them.
- **What the 1-D model does not have.** It moves all the gas past every face at one speed,
  and holds all the ware at one temperature. FDS's gas mostly goes over the top, so the 1-D
  model credits the inner faces with more convection than they get; at these temperatures
  radiation carries the heat (5 of the brick's 114 kW at 850 °C is convection), which is why
  the heat kept still agrees. The engine is not changed by these runs.

**Row by row, file by file, and the pressure across the setting.** The tool was given three
more measurements and two runs made with them: the 850 °C point again (`rows-850`, which
repeats `ware-850` figure for figure) and cone 10 with every opening free for 7 s
(`lanec-1280`, averaged from 3.5 s; the same posts as `ware-1280`, and the coarse half of
§6's item 10). Heat to each row of four pieces, the row next the firebox first:

| Row | 850 °C | Cone 10 |
|---|---|---|
| 1, facing the fire | 17.0 kW, 49 % | 23.5 kW, 35 % |
| 2 | 6.5 kW, 19 % | 13.3 kW, 20 % |
| 3 | 4.4 kW, 13 % | 11.1 kW, 16 % |
| 4 | 3.7 kW, 11 % | 10.6 kW, 16 % |
| 5, at the exits | 3.3 kW, 10 % | 9.1 kW, 13 % |

Heat to each file of five pieces, from the kiln's left: 6.0, 8.1, 10.3 and 10.6 kW at
850 °C; 15.1, 17.4, 18.6 and 16.6 kW at cone 10.

| | 850 °C, 503 kg/h of gas | Cone 10, 921 kg/h |
|---|---|---|
| The section's mean pressure a cell before the first row, less a cell behind the last, FDS | 0.64 Pa (± 0.19) | 3.4 Pa (± 0.5) |
| The 1-D model's rows at that flow and gas temperature: one row's loss to five rows' (**Derived** from ζ 0.62 a row) | 0.11 to 0.54 Pa | 0.48 to 2.4 Pa |

- **The first row takes the fire.** It gets half the setting's heat at 850 °C and a third
  at cone 10: five times and two and a half times the last row's. Behind it the fall is
  gentle: row 2 takes twice row 5's at 850 °C and one and a half times at cone 10. So the
  "front half 2.6 times the back" of the tables above is mostly one row, the one that sees
  the flame. The 1-D model, with all the ware at one temperature, cannot show the back rows
  lagging the first.
- **The back rows were still gaining at 850 °C** (row 5: 2.8, 3.2 and 3.7 kW over
  successive 3 s), so its shares there are a little hard on the back. The chamber's gas
  takes 7 s to change and the run is 15 s.
- **Side to side, the heat leans away from the door, and the door is why.** At 850 °C the
  two right-hand files take 1.5 times the two left-hand ones, steadily from the sixth second,
  though the gas down the two side lanes is the same (70 and 69 kg/h). The design puts the
  door 2.75 in left of centre (a labelled choice), the inlets go with it and the exits stand
  about 1 in left, so more cold air comes in on the left. Two runs on 2026-12-08 settle it:
  with the kiln mirrored the files read 10.4, 9.8, 8.3, 6.7 kW left to right (the lean on
  the other side), and with the kiln made the same on both sides 8.1, 10.2, 10.3, 8.4 kW (no
  lean; the outer files a fifth under the inner). An earlier version of this note called the
  kiln "the same on both sides to an inch" and the lean a flame picking a side; both were
  wrong. `fds-practice.md`, "The left-to-right lean", has the table. The owner then had the
  door modelled centred and the kiln symmetric (2026-12-08); every run in this note was cut
  before that, with the door 2.75 in left.
- **What one 15 s run is good for** (three runs of the symmetric kiln at 850 °C, two of them
  cut from the centred design on different noise seeds; the table is in `fds-practice.md`,
  "The noise of one run"). The air, the fire, the heat kept and the fall across the setting
  repeat to 1 %. A file's or a row's heat repeats to 0.2 to 0.9 kW, so under 1 kW between
  two of them is noise; the lean above (about 5 kW between the pairs) is not. The right
  pair over the left reads 1.03, 0.99, 0.99: no lean. The chimney's top half does not
  repeat (its top piece 582 to 681 °C, the heat to its faces 24 to 31 kW, the outside air
  coming down at its top 73 to 139 kg/h), so no figure for the chimney above its second
  piece should be taken from a run this short or a domain this close to the top.
- **The rows cost at least what the 1-D model's higher figure says.** FDS's pressure falls
  1.2 to 1.4 times the five rows' loss as the 1-D model has it. The plane behind the last
  row is the 3 in slot where the gas turns down to the exits, so some of FDS's fall is the
  exits' own, which the 1-D model counts there. Either way nothing here says the 1-D model's
  rows are charged too much, and its higher figure (every row as if it stood alone) is the
  one to draw, as it does.

**The lanes on a finer grid** (`lanes-1280`: the same case as `lanec-1280` with the cells
halved across and up everywhere, ¾ by 3 by ¾ in, 1,013,760 cells, so each lane between
pieces is four cells wide; 7 s of flow in 10½ hours of computing). Both over 3.5 to 7 s:

| | Two cells a lane | Four cells a lane |
|---|---|---|
| Gas out of the chamber | 917 kg/h | 915 kg/h |
| Between the pieces / beside them / over them | 132 / 277 / 512 kg/h | 163 / 261 / 493 kg/h |
| As shares | 14 / 30 / 56 % | 18 / 28 / 54 % |
| Pressure before the setting less behind it | 3.4 Pa | 4.3 Pa |
| Firebox / chimney's foot, under the room | 3.1 / 21.8 Pa | 3.2 / 22.8 Pa |
| Gas at the exits; in the chimney's four pieces | 1378; 1357, 1320, 1279, 1233 °C | 1359; 1344, 1315, 1278, 1234 °C |
| Heat to the rows, first to last | 23.5, 13.3, 11.1, 10.6, 9.1 kW | 24.3, 12.5, 10.6, 8.9, 7.1 kW |
| Heat to the files, left to right | 15.1, 17.3, 18.6, 16.6 kW | 11.2, 15.4, 19.4, 17.3 kW |
| Heat to the brick (it swings by half) | 55 kW | 78 kW |
| Burned in the kiln / in the chimney | 590 / 29 kW | 607 / 30 kW |

- **The air is the same to a quarter of one per cent,** as it was when the openings were
  refined (§4). FDS's draw with this setting, 87 % of the 1-D model's, is not the grid's.
- **The lanes between the pieces carry 18 %, not 14 %:** a quarter more gas, taken from the
  sides and the top in equal parts. The picture stands: the top carries over half and the
  lanes between pieces less than their share of the open section.
- **The setting costs more on the finer grid,** 4.3 Pa against 3.4: 1.8 times the 1-D
  model's five rows at that flow (2.4 Pa), with the same caution that the plane behind it
  is in the exits' slot.
- **The first row's share holds** (38 % against 35 %); the back rows take a fifth less.
- **The heat leans at cone 10 too.** On the finer grid the two right-hand files take 1.4
  times the two left-hand ones, as at 850 °C on the coarse one: the same off-centre door
  (above). The mirrored and symmetric tests were run at 850 °C only.
- **The heat to the brick is still not settled** at cone 10: 55 and 78 kW, each swinging by
  half its mean over the window.

### 5.5 The setting stood to 4 in of the vault (Run, 2026-12-08)

The owner's answers of 2026-12-08 changed the kiln: the vault 7 in thick on 9 in side walls,
and the setting's pieces each standing to 4 in of the vault, so the two middle files are 24 in
tall as cut and the two outer ones 13½ in, where all four were 19½ in. `stack-850` is the
850 °C point cut from that design (`seed=1`, 285,120 cells, 15 s, averaged 7.5 to 15 s). It is
set here beside the three runs of the centred kiln before the change ("What one 15 s run is
good for" above). **It is not a paired run:** the setting, the walls and the fire all differ.
The kiln loses less now, so the 1-D model's fire at this point of the same firing is smaller
(293 kW against 305), and FDS is fed that fire.

| Figure | Before (three runs) | `stack-850` |
|---|---|---|
| Air let in, FDS / 1-D, kg/h | 427 to 429 / 431.5 | 409.9 / 414.7 |
| Burned in the kiln, kW | 303 to 305 | 289 |
| Heat kept (brick and ware), FDS / 1-D, kW | 154 to 155 / 148 | 148 / 142.5 |
| Heat to the ware, all pieces, kW | 37.0 to 38.2 | 34.8 |
| As a share of the fire | 12.2 to 12.5 % | 12.0 % |
| Heat to the files, left to right, kW | 8.1–8.4, 10.2–11.0, 10.3–11.2, 7.8–8.4 | 5.5, 11.9, 12.2, 5.2 |
| The same per square foot of a file's faces, kW | 0.29–0.31, 0.38–0.40, 0.38–0.41, 0.29–0.31 | 0.28, 0.36, 0.37, 0.27 |
| Right pair over left pair | 0.99 to 1.03 | 1.00 |
| Heat to the rows, front to back, kW | 18.6–19.0, 7.2–7.5, 4.5–4.7, 3.5–3.9, 3.2–3.6 | 17.4, 6.2, 4.3, 3.8, 3.2 |
| Fall across the setting, Pa | 0.60 to 0.61 | 0.45 |
| Gas beside the setting, left / right, kg/h | 68–70 / 69 | 35 / 33 |
| Gas at the crown, front / back, °C | 1077–1087 / 966–978 | 1080 / 965 |
| Gas low down, front / back, °C | 1012 / 892 (one run) | 980 / 884 |
| Pressure at the firebox / the chimney's foot, Pa | −17.8 to −18.7 / −19.0 to −20.3 | −19.3 / −20.2 |

(A file's faces: five pieces 9 in square, their sides and tops. Before, 27.2 sq ft a file;
now 19.7 sq ft for an outer file and 32.8 sq ft for a middle one.)

- **The ware takes the same share of the fire,** 12 %, to within what one run can tell. The
  3.3 kW less is the smaller fire.
- **The middle files take 2.2 times the outer files' heat now** (1.35 times before), and nearly
  all of that is their size: per square foot of face the middle files take 1.3 times the
  outer ones, as they did before (1.3 to 1.35). Standing the ware to the vault's line moved
  where the ware is, not how hard each face is heated.
- **The setting stands less in the gas's way:** 0.45 Pa across it against 0.60, a quarter
  less. The 1-D model's rows fell from 2.9 to 2.5 Pa at cone 10 for the same change, a
  seventh less: the same direction.
- **Half as much gas goes round the sides at the floor** (34 kg/h a side against 69). The
  side lanes are as they were; what opened is the space over the low outer pieces, and the
  gas takes it.
- **The front row and the second row take less** (17.4 and 6.2 kW against 18.6 to 19.0 and
  7.2 to 7.5): over 1 kW each, so not noise, and more than the fire's 5 % would take. The
  back three rows are unchanged. Front to back the first row still takes five and a half
  times the last.
- **No lean:** the right pair over the left reads 1.00.
- **The air:** FDS draws 1.2 % less than the 1-D model here, as before (0.6 to 1 % less).

Two of the tool's figures cannot be read across the change, and are left out of the table.
`fds.py` measures "gas between the pieces" from the floor to the tallest piece's top over the
setting's whole width, and "gas over the setting" from there up. With pieces of two heights
the first now takes in the open space over the outer files (it reads 242 kg/h, where 24 to
29 kg/h went between the pieces before) and the second starts 4½ in higher (171 kg/h against
337 to 340). The tool now also writes a plane over each file from its own top ("gas over file N")
and one in each lane to the lower of its two files ("gas between files N and N+1"); this run
was cut before that, so the next case of this kiln is the first to have them.

**A second seed** (`stack-850-s2`, `seed=2`, the same case otherwise; run 2026-12-08). It is
that next case, so it does two things: it sizes the noise on the new design, and it is the
first run with the planes over and between the files.

| Figure | `stack-850` (seed 1) | `stack-850-s2` (seed 2) |
|---|---|---|
| Air let in, kg/h | 409.9 | 410.3 |
| Burned in the kiln, kW | 289.1 | 290.4 |
| Heat kept (brick and ware), kW | 147.7 | 148.0 |
| Heat to the files, left to right, kW | 5.5, 11.9, 12.2, 5.2 | 5.7, 12.1, 11.8, 5.4 |
| Heat to the rows, front to back, kW | 17.4, 6.2, 4.3, 3.8, 3.2 | 17.2, 6.2, 4.4, 3.9, 3.2 |
| Gas beside the setting, left / right, kg/h | 35.3 / 33.0 | 30.7 / 32.5 |
| Gas in the chimney's pieces, foot to top, °C | 873, 845, 800, 713 | 874, 845, 801, 702 |
| Gas down through the flue's top, kg/h | 50 ± 28 | 62 ± 36 |
| Pressure at the firebox / the chimney's foot, Pa | −19.3 / −20.2 | −19.2 / −20.1 |

- **The noise carries over to the new design.** The whole kiln's figures repeat to 0.5 %, no
  file or row moves by more than 0.4 kW, and the gas beside the setting by 5 kg/h. "Under
  1 kW between two files or rows is noise" holds here as it did before the change.
- **The chimney's top quarter still does not repeat** (713 against 702 °C, with 50 to 62 kg/h
  of outside air coming down through the top), while the three pieces under it repeat to
  1 °C. Plan step A6 (more space over the top) is the test of that.
- **Where the gas goes at the middle row,** which the old planes could not say for pieces of
  two heights. Of about 480 kg/h of gas, 387 kg/h goes over the pieces' tops: 123 and 121
  over the two low outer files and 71 and 72 over the two tall middle ones. 63 kg/h goes
  beside the setting at the floor (31 and 33). Between the files next to nothing goes at the
  outer lanes (−0.2 and −1.9 kg/h, each ± 4) and 14 kg/h in the middle lane. So four fifths
  of the gas passes over the ware and half of it over the low outer files: the space the
  setting leaves under the vault's haunches is the kiln's main way through.

### 5.6 More space over the chimney's top (plan step A6; Run, 2026-12-09)

`tall-850` is `stack-850` with one thing changed: 60 in of space modelled over the chimney's
top where the others have 18 (`over=60`, `seed=1`; 375,840 cells, a third more). It is a pair
with `stack-850` and it has the second seed to read the difference against. The air is held
in all three (the 1-D model's, blown in), so the air cannot answer; the pressures and the
chimney's own figures can.

| Figure | `stack-850` (18 in) | `stack-850-s2` (18 in, seed 2) | `tall-850` (60 in) |
|---|---|---|---|
| Burned in the kiln, kW | 289.1 | 290.4 | 290.4 |
| Heat kept (brick and ware), kW | 147.7 | 148.0 | 148.0 |
| Heat to the files, left to right, kW | 5.5, 11.9, 12.2, 5.2 | 5.7, 12.1, 11.8, 5.4 | 5.6, 12.2, 11.9, 5.2 |
| Heat to the rows, front to back, kW | 17.4, 6.2, 4.3, 3.8, 3.2 | 17.2, 6.2, 4.4, 3.9, 3.2 | 17.2, 6.3, 4.4, 3.9, 3.1 |
| Gas over the files, kg/h | not cut | 123, 71, 72, 121 | 123, 69, 70, 123 |
| Pressure at the firebox / the chimney's foot, Pa | −19.3 / −20.2 | −19.2 / −20.1 | −18.9 / −19.8 |
| Gas in the chimney's pieces, foot to top, °C | 873, 845, 800, 713 | 874, 845, 801, 702 | 874, 845, 787, 651 |
| Their swing over the window, °C | 2, 2, 2, 25 | 2, 1, 2, 28 | 3, 2, 24, 81 |
| Heat to the chimney's faces by piece, kW | 11.2, 13.5, 8.8, 1.6 | 11.3, 13.5, 8.8, 1.2 | 11.2, 13.4, 8.0, −0.5 |
| Gas down through the flue's top, kg/h | 50 ± 28 | 62 ± 36 | 93 ± 79 |
| Gas down halfway up, kg/h | 0.4 | 0.0 | 0.3 |

- **The chamber does not feel the space over the top.** Every figure up to the chimney's
  second piece is inside what two seeds differ by. The 18 in margin was enough for the
  chamber, the ware and the lower half of the chimney.
- **The outside air coming down the flue's top is not the boundary's doing.** The plan's test
  was: if the gusts shrink or go with more space, they were the open boundary's. They did
  not shrink. With room to form they are larger and less steady (93 ± 79 kg/h against 50 to
  62), they reach a piece lower (the third piece swings by 24 °C where it held to 2), and the
  top piece's faces give heat back to the gas (−0.5 kW). So FDS's answer for this chimney,
  with or without the boundary near, is that outside air falls into its top quarter.
- **Why this chimney and not every chimney.** The groundhog's flue is 60 by 9 in and its gas
  rises at about 1.1 m/s at this point of the firing (0.134 kg/s at 700 to 800 °C through
  540 sq in). The fast-fire kiln's flue is 9 by 9 in and its gas rises at about 5.3 m/s at
  cone 10; its run (§5.7) has no gas coming down at the top at all, 0.0 kg/h. A wide flue
  with slow gas is what the cold-inflow papers describe (Sources). No figure here is set
  against their criterion: its definition was not read.
- **What it costs the draft:** 0.3 to 0.4 Pa of 20 at the chimney's foot, where the two
  seeds differ by 0.1 Pa. That is 2 %, small and not clearly more than noise (three runs of
  the earlier design spread over 0.9 Pa).
- **What it leaves unread.** A 15 s window does not average the gusts (± 81 °C on the top
  piece), so the chimney's top half still cannot be read from one run, and now for a reason
  that is the flow's and not the domain's. §6 item 7's question to the owner stands as it
  was: whether a real groundhog's wide chimney takes air at its top when it runs open is
  not something these runs can settle.

The 18 in margin stays the tool's choice: the taller domain costs a third more cells and
changes nothing below the chimney's top half. `over=60` is for a question about the top.

### 5.7 The fast-fire kiln, cut from its bricks (plan step D1; Run, 2026-12-09)

The second kiln in FDS is Olsen's fast-fire wood kiln, and its case is cut from the brick list
(`write_laid_case`): each of the 575 laid blocks one obstruction, on cells of 1½ by 1½ by
1¼ in (212,562 cells). The state is the 1-D model's settled one at the rating: the ware at
1285 °C, 53.6 kg/h of dry wood let off under the two grates, air ratio 0.9 on the 284.1 kg/h
the 1-D chimney draws. Both mouths are open their whole width and height (337½ sq in
together) and FDS finds the air. No ware stands on the shelves (none is sized: the ledger).
Fifteen seconds were run, 6½ of the 1-D model's gas-change times, and the second half read.

Three runs. `ff-1285` was the first. Where the pull-out grate rests in its firebox is not
drawn (Fig. 5-39, p.140, draws it outside the mouth with an arrow in), and the first case had
put it against the closed end without saying so. The tool now takes it as a named choice,
`grate=closed|mouth`, and the pair `ff-closed` and `ff-mouth` differ in that alone. They also
read the fireboxes' faces apart from the chamber's, which `ff-1285` did not. `ff-closed`
repeats `ff-1285` figure for figure (same seed; the added readings change nothing in the
flow), so the table has the pair. The ± figures are each reading's swing over the window;
no second seed has been run on this kiln.

*Corrected later the same day:* the grate's place **is** printed, twice, and the two differ.
Fig. 5-36 (p.139), the section from the front, draws the grate and its fire midway between
the side walls; p.204 says "The grate is placed as far back in the firebox as possible, so
that part of it is directly under the inlet flue to the chamber above." `ff-closed` is
p.204's place. The owner, shown both (2026-12-09): "follow the book for the grate, p.204 as
far back as possible". So the tool's grate is against the closed end unless told
(`grate=closed`; `grate=centre` is the figure's), as `ff-closed` had it. And the fault this
section finds in its own cases (the fireboxes' faces held too hot) is mended in §5.8.

| Figure | 1-D | `ff-closed` | `ff-mouth` |
|---|---|---|---|
| Air drawn, kg/h | 284.1 | 238.9 | 236.8 |
| Gas in the chamber, °C | 1367 | 1385 | 1370 |
| Gas under the arch / under the first shelves, °C | | 1444 / 1378 | 1414 / 1346 |
| Gas at the exit, °C | 1367 | 1351 | 1322 |
| Gas in the chimney's pieces, foot to top, °C | 1291, 1144, 1006, 892 | 1247, 1108, 991, 896 | 1224, 1093, 980, 888 |
| Gas in the fireboxes, front / back, °C | | 554 / 563 | 876 / 890 |
| Burned in the fireboxes, kW | | 110.5 | 154.5 |
| Burned in the kiln, kW (the fuel's whole heat is 270.5) | | 203.5 | 206.0 |
| Burned outside the kiln, kW | | 34.8 | 33.3 |
| Gas heat up the inlet flues, left + right, kW | | 69.6 + 67.4 | 80.1 + 78.9 |
| Heat to the chamber's faces, kW | | 62.4 | 52.3 |
| Heat to the shelves, front / back, kW | | 5.2 / 2.4 | 4.0 / 1.4 |
| Heat to the fireboxes' faces, kW | | −94.0 | −77.2 |
| Kept: the three rows above, kW | 70.8 | −24.0 | −19.5 |
| Heat to the chimney's faces, kW | 69.7 | 62.7 | 59.7 |
| Gas heat out of the chimney's top, kW | | 83.7 | 82.5 |
| Out of the two mouths, by the whole kiln's balance, kW | left out | 81 | 83 |
| Pressure at the chamber's middle / the chimney's foot, Pa | lift 40.6 | +1.2 / −30.5 | +0.1 / −27.6 |
| Gas up the inlet flues, left / right, kg/h | | 152 ± 5 / 147 ± 6 | 152 ± 6 / 146 ± 5 |
| Gas down through the chimney's top, kg/h | | 0.0 | 0.0 |

The pressure solver stopped at its cap on 4 and 2 of 55 printed steps; the worst velocity
error is 0.02 m/s where the gas moves at 5 m/s.

- **Air: 16 % less than the 1-D model's**, in both runs (238.9 and 236.8 against 284.1 kg/h).
  The groundhog with its setting cut as pieces drew 13 % less (§5.4). Two kilns, two shapes
  of path, the same direction and nearly the same size. The grate's place does not move it.
- **The fire is richer than it was set.** The fuel is the 1-D model's for air ratio 0.9; on
  FDS's air the ratio is 0.76. Three quarters of the fuel's heat burns inside the kiln
  (203.5 kW of 270.5), no oxygen reaches the exit, about 34 kW burns outside where the
  spare fuel meets air, and 32 kW never burns in the model. The Anderson Ranch log has
  "large flames at the chimney" at the top of its firing (Table 5-2, p.142): the same thing
  in kind, on another size of the kiln.
- **Gas temperatures agree** within 45 °C in the chimney and 18 °C in the chamber with the
  grate at the closed end; with it by the mouth the kiln is 15 to 30 °C cooler throughout.
- **The chimney is full and running up.** Nothing comes down at its top or halfway
  (0.0 kg/h), against the groundhog's wide flue (§5.6). Its faces take 60 to 63 kW where the
  1-D model has 69.7.
- **The chamber's middle is at the room's pressure** to about 1 Pa, with no damper cut. So
  the upper half of the chamber is above the room's pressure and a hole high in the door
  blows out. The log's "reducing flames coming out of the door blowhole" (p.142) was with
  the damper a quarter open, which pushes harder; this agrees in kind and no more. The
  exit flue and the turn into the chimney take most of the draft: the chimney's foot is 28
  to 31 Pa under the room (in the 1-D model those two places take 21.9 of its 40.6 Pa
  lift).
- **The two fireboxes share the work** within 4 %: the front one's flue (the left) carries
  152 kg/h and the back one's 146 to 147 in both runs. The front shelves take two to three
  times the back ones' heat in both. With no second seed neither is sized against noise.
- **Each mouth works both ways.** Cold air comes in along the firebox's floor and hot gas
  leaves under the mouth's lintel (the pictures, `scratch/fds/ff-closed/` and `ff-mouth/`).
  With the grate at the closed end the fire sits there, under the inlet flue, and the rest
  of the firebox is full of the incoming air (554 to 563 °C on average). With the grate by
  the mouth 44 kW more burns in the firebox, it is 320 °C hotter, and the air at each
  mouth swings four times as much (± 50 to 60 kg/h against ± 13).
- **About 80 kW leaves by the two mouths**, as radiation and as that hot gas: 81 and 83 kW,
  found from the whole kiln's balance (what burns inside, less what every face and the
  chimney's top take). A black opening of the mouths' area at the ware's 1285 °C radiates
  72.8 kW, so the figure is of the size radiation alone allows; the two parts are not read
  apart (a reading on each mouth's own plane would do it). It is 30 % of the fuel's heat
  and the 1-D model leaves it out (`fast_fire_heat.py`; §6 item 8).
- **"Kept" cannot be set beside the 1-D model's 70.8 kW, and the reason is the case's, not
  the kiln's.** Every face that looks into a firebox is held at the ware's 1285 °C, right up
  to the open mouth. Held there they give 94 kW (grate at the closed end) or 77 kW (by the
  mouth) to the cold air and out of the mouths, which is what feeds the 80 kW. A real
  firebox's faces near an open mouth sit cooler, give less, and less leaves. So 80 kW is
  the upper side of the mouths' loss, and the chamber's own figure (its faces and shelves
  take 70.0 or 57.6 kW) stands on a firebox that is warmer than a real one.
- **The grate's place matters to the heat and not to the air.** By the mouth, the chamber's
  faces and shelves take 18 % less (57.6 against 70.0 kW) and the chamber is 15 to 30 °C
  cooler. Most of that is the held faces again: the hotter firebox draws 17 kW less from
  them. Both went to the owner with how much of each mouth stays open while firing; the
  answers of 2026-12-09 are in the ledger and §5.8.
- **Sums of the gas's heat between one space and the next do not close, by radiation's
  share.** The chimney's faces and top take 6.2 kW more than the gas carries in through the
  exit, in both runs; the chamber has 17 to 20 kW that neither its faces nor its leaving gas
  show (those 6, and 11 to 14 more). Radiation through the exit flue and down the inlet
  flues is of that size (a
  black opening's bound is 11 kW at the exit and 26 kW at the inlet flues), and the
  readings of gas heat do not carry it. Balance a space only with its openings' radiation
  counted, or balance the whole kiln.

What it points to, in order: the fireboxes' faces at their own temperature, which is plan
stage C's conducting walls (until then no fast-fire run can check the heat kept); a
reading on each mouth's plane; a second seed; then an inlet hold and a damper for this
kiln, so that a state of the logged firing can be cut (plan step D2).

### 5.8 The fast-fire kiln with its fireboxes at their own temperature (Run, 2026-12-09)

§5.7's cases held every firebox face at the ware's 1285 °C and found the fault in that
themselves. `ff-back` is the same state (cone 10, air ratio 0.9, mouths wide open, no damper,
the grate against the closed end as p.204 has it, 15 s, seed 1) with three things changed:

- **Each firebox face finds its own temperature.** It is cut as FDS's adiabatic surface: the
  temperature at which the face takes and gives nothing (`fds-practice.md`, "Measuring a
  run"). That is a firebox wall warmed through, its small loss outward left out (the 1-D
  model has the fireboxes' outer walls losing 9.3 kW). The chamber's faces, the shelves and
  the chimney's stay held at the 1-D model's temperatures: they are what is being checked.
- **What leaves by each mouth is read**, three ways: the gas going out over the incoming
  air, the heat that gas carries, and what radiates out (six radiometers in each mouth's
  plane, facing in).
- **The bag walls are as Fig. 5-35 draws them** (the owner, 2026-12-09): every row the
  shelves' length, the first tight, each of the two above open 3 in in one place.

So `ff-back` beside `ff-closed` is not a pair: two things in the kiln's own model differ.

| Figure | 1-D | `ff-closed` (faces held, §5.7) | `ff-back` |
|---|---|---|---|
| Air drawn, kg/h | 284.1 | 238.9 | 253.8 |
| Gas in the chamber, °C | 1367 | 1385 | 1366 |
| Gas under the arch / under the first shelves, °C | | 1444 / 1378 | 1425 / 1367 |
| Gas at the exit, °C | 1367 | 1351 | 1349 |
| Gas in the chimney's pieces, foot to top, °C | 1291, 1144, 1006, 892 | 1247, 1108, 991, 896 | 1248, 1114, 999, 906 |
| Gas in the fireboxes, front / back, °C | | 554 / 563 | 457 / 454 |
| The fireboxes' faces, °C | 1285 (the chamber's) | 1285 (held) | 807 on average, 1165 at the hottest |
| Burned in the fireboxes, kW | | 110.5 | 125.9 |
| Burned in the kiln, kW (the fuel's whole heat is 270.5) | | 203.5 | 217.8 |
| Burned outside the kiln, kW | | 34.8 | 30.8 |
| Heat to the chamber's faces, kW | | 62.4 | 37.7 |
| Heat to the shelves, front / back, kW | | 5.2 / 2.4 | 4.2 / 1.5 |
| Heat to the fireboxes' faces, kW | | −94.0 | 0.0 |
| Kept: the three rows above, kW | 70.8 | −24.0 | 43.5 |
| Heat to the chimney's faces, kW | 69.7 | 62.7 | 64.0 |
| Gas heat out of the chimney's top, kW | | 83.7 | 89.2 |
| Radiated out of the two mouths, kW | left out (72.7 at most) | not read | 8.9 |
| Heat in the gas leaving the mouths' tops, kW | | not read | 4.4 |
| Out of the mouths by the whole kiln's balance, kW | | 81 | 21 |
| Gas leaving at each mouth's top, kg/h | | not read | 32, 33 |
| Pressure at the chamber's middle / the chimney's foot, Pa | lift 40.6 | +1.2 / −30.5 | +1.4 / −27.2 |
| Gas up the inlet flues, left / right, kg/h | | 152 / 147 | 159 / 155 |
| Gas under the first shelves at their middle, kg/h | | 137 of 300 | 121 of 314 |

The pressure solver stopped at its cap on 6 of 57 printed steps; the worst velocity error
is 0.023 m/s. Nothing comes down the chimney.

- **The heat kept can now be read, and it is the 1-D model's order.** The chamber's faces
  and the shelves take 43.5 kW. The 1-D model's 70.8 kW is to every face inside, the
  fireboxes' included, which are 29 % of its area; shared by area, 50 kW of it is the
  chamber's and the shelves'. FDS's is 86 % of that, on 89 % of the air. Not a second
  figure for the same thing, since the 1-D model's gas and faces are each one temperature:
  a check that neither is far off.
- **The mouths lose little.** The radiometers read 41 kW/m² in the mouths' planes, what a
  black face at 650 °C gives: 8.9 kW out of the two mouths. The gas leaving under the
  lintels carries 4.4 kW more (a fifth of what comes in at a mouth goes out again, about
  235 °C over the room). That is 13 kW read directly; the whole kiln's balance leaves 21 kW
  for the mouths, the 8 kW between being what the readings and the balance do not close
  (4 % of what burns in the kiln). **5 to 8 % of the fuel's heat, where §5.7 had 30 %.**
  The 80 kW there was the held faces' own heat going out.
- **Why:** a mouth looks into its firebox, not into the chamber. The firebox's gas is the
  incoming air for most of its length (455 °C on average, the fire at the far end under
  the flue), and its faces settle at 807 °C on average with 1165 °C at the hottest.
- **What it says of the 1-D model's "glow at most".** 72.7 kW, black at the chamber's
  1285 °C over the open mouths, is eight times the flow model's radiation. So the 1-D
  model is right to report it as a bound and not take it off; and with the mouths wide
  open the kiln holds cone 10 in the flow model with room to spare, as it does in the book.
  A cover on the mouths saves at most the 13 to 21 kW; it is not what decides whether the
  kiln reaches its heat.
- **Air: 11 % under the 1-D model's**, where the held-face cases had 16 %. Which of the two
  changes moved it (cooler fireboxes, or the bag walls open and shorter) is not told apart.
- **Less of the gas passes under the first shelves' middle** (39 % where it was 46 %). With
  the first rows stopping at the shelves' ends, as the figure draws them, gas can reach the
  exit flue round a row's back end, through the 1 in between the shelves' back edge and the
  wall. Where it goes is not read; a reading at the exit's mouth by height would say.
- **Unchanged from §5.7:** no oxygen at the exit, the fire richer than set (air ratio 0.80
  on FDS's air), 31 kW burning outside, the chamber's middle 1 Pa over the room, the
  front firebox's flue carrying 2 to 3 % more than the back one's, the front shelves
  taking nearly three times the back ones'.
- **A reading not to trust:** the fireboxes' coolest face reads 0 °C exactly, which is the
  statistic's and not a face's; the tool no longer cuts it.

#### The mouths half covered, and the damper half in (Run, 2026-12-09)

Two more runs, each `ff-back` with one thing changed: `ff-half` covers each mouth from its
lintel down to half its height; `ff-damp` lays a slab across half the flue at the back
wall's top. The 1-D model beside each is the same kiln through the same openings
(`fast_fire_heat.route(mouths=, damper=)`), and its fuel, at air ratio 0.9 on its own air,
is what FDS is given: 270.5, 269.8 and 211.5 kW.

A fourth, `ff-both`, has the two together (run after the first three were read).

| Figure | `ff-back` | `ff-half` | `ff-damp` | `ff-both` |
|---|---|---|---|---|
| Air drawn, 1-D / FDS, kg/h | 284.1 / 253.8 | 283.3 / 251.6 | 222.1 / 187.4 | 221.7 / 185.3 |
| FDS's air, of the 1-D model's | 89 % | 89 % | 84 % | 84 % |
| Air against wide open, 1-D / FDS | | 99.7 % / 99.1 % | 78 % / 74 % | 78 % / 73 % |
| Gas in the chamber, 1-D / FDS, °C | 1367 / 1366 | 1367 / 1371 | 1352 / 1344 | 1352 / 1349 |
| Gas under the arch, °C | 1425 | 1429 | 1386 | 1389 |
| Gas in the fireboxes, °C | 455 | 548 | 480 | 645 |
| The fireboxes' faces, mean / hottest, °C | 807 / 1165 | 884 / 1176 | 817 / 1167 | 916 / 1190 |
| Pressure at the chamber's middle / the chimney's foot, Pa | +1.4 / −27.2 | +1.3 / −28.4 | +4.2 / −14.9 | +4.0 / −15.4 |
| Gas leaving at the two mouths' tops, kg/h | 65 | 6 | 93 | 8 |
| The same, of what comes in at the mouths | a fifth | a fortieth | a third | a twenty-fifth |
| Heat in that gas, kW | 4.4 | −1.3 | 9.1 | −1.0 |
| Radiated out of the two mouths, kW (the plane's mean, kW/m²) | 8.9 (41) | 6.4 (59) | 9.3 (43) | 7.2 (67) |
| Out of the mouths, read / by the whole kiln's balance, kW | 13 / 21 | 5 / 13 | 18 / 26 | 6 / 13 |
| Heat to the chamber's faces and the shelves, kW | 43.5 | 48.8 | 24.9 | 30.3 |
| Heat to the chimney's faces, 1-D / FDS, kW | 69.7 / 64.0 | 69.6 / 63.8 | 61.1 / 54.6 | 61.0 / 54.0 |
| Gas heat out of the chimney's top, kW | 89.2 | 88.3 | 60.1 | 59.2 |
| Burned in the kiln / outside it, kW | 217.8 / 30.8 | 214.0 / 31.4 | 165.5 / 26.3 | 156.9 / 28.8 |
| Gas up the inlet flues, left / right, kg/h | 159 / 155 | 158 / 154 | 118 / 117 | 118 / 115 |
| Gas speed at the chimney's top, m/s | 5.6 | 5.5 | 3.9 | 3.9 |

(The balance is what burns in the kiln less the heat to the chamber's faces, the shelves and
the chimney's faces and the gas heat out of the top. It stands 7 to 8 kW over the direct
readings in all four runs, so that much is not the mouths' gas: one thing the readings
leave out everywhere is what radiates out of the chimney's top.) The pressure solver
stopped at its cap on 4 of 57, 2 of 49 and 1 of 50 printed steps; nothing comes down from
the chimney's top in any.

- **Covering half of each mouth costs no air.** FDS draws 99 % of what it drew wide open,
  the 1-D model 99.7 %. Both say the mouths are far wider than the kiln needs: the exits
  and the flue meter the air, not the mouths. (A quarter open is the 1-D model's 98.7 %;
  not run in FDS.)
- **And it stops the spill.** Wide open, a mouth is a doorway on a room with a fire in it:
  air in along the floor, warm gas out under the lintel, 65 kg/h from the two. A cover from
  the lintel down to half leaves 6 kg/h. The fireboxes run hotter for it (gas 548 °C where
  it was 455, faces 884 where they were 807), so each square inch of open mouth radiates
  more and the radiation falls to 72 %, not to half.
- **The chamber gains 5 kW of the 8 kW saved** (48.8 kW kept where it was 43.5, the gas
  5 °C hotter). One run each, and a face's heat repeats to about 1 kW
  (`fds-practice.md`), so the gain is real and small: 2 % of the fuel's heat.
- **The damper meters the air, a little harder than the 1-D model has it.** Half in, FDS
  draws 74 % of its wide-open air, the 1-D model 78 % (Idelchik's diagram 8-4 for the
  slab). FDS against the 1-D model goes from 89 % to 84 %.
- **With the damper half in and the mouths wide open, a third of what comes in at the
  mouths goes out again.** The chamber's middle stands 4.2 Pa over the room where it stood
  1.4, the chimney's foot pulls 15 Pa where it pulled 27, and 93 kg/h of gas at about
  350 °C leaves under the lintels: 18 kW by the mouths, read directly. The picture has a
  warm plume up the outside wall over each mouth. The damper and the mouth cover belong
  together: the first raises the chamber's pressure, the second keeps what that pushes back
  from leaving.
- **The heat kept falls further than the air.** 24.9 kW where wide open has 43.5 (57 %); the
  1-D model's falls to 80 %. Three things are in it, not told apart: FDS's fire is richer
  than set (the fuel is sized on the 1-D model's air, and FDS draws 84 % of that: air ratio
  0.76), 26 kW burns outside, and the mouths take 5 kW more. And the figure is a small
  difference: the faces are held at 1285 °C and the gas is 59 °C over them where it was
  81 °C, so 10 °C of gas is an eighth of the heat kept. Read it as "the damper half in with
  the mouths open costs the chamber heat at this fuel", not as a rate.
- **In the slab's lee** 33 kg/h goes down at half height: gas turning behind the slab, as
  under the groundhog's damper (§5.3), not outside air.
- **The two together (`ff-both`): the cover does under the damper what it does without
  it.** The spill falls from 93 to 8 kg/h though the chamber still stands 4 Pa over the
  room; the mouths give 6 kW where they gave 18; the chamber's faces and shelves take
  30.3 kW where they took 24.9, the same 5 kW gained as with the damper out. The air is
  the damper's alone (73 % of wide open; 74 % without the cover). The fireboxes are the
  hottest of the four runs (gas 645 °C, faces 916 °C on average), since nothing of theirs
  now leaves by the front. Less burns inside the kiln than with the mouths open (157 kW
  against 165), on the same fuel and nearly the same air; why is not read, and 9 kW is
  about one run's swing in that figure (±5 to ±7 kW within a run).
- **Not run:** a second seed; and FDS given its own air's fuel in place of the 1-D model's,
  which would take the richer fire out of the comparison of heat kept under the damper.
  (Both run since: §5.9.)

### 5.9 Three points of the book's logged firing, at the log's damper (plan step D2; Run, 2026-12-10)

Table A-1 (p.309) logs one firing of this kiln: 17 readings to cone 10 down at 4 h 5 min,
with the damper "¾-closed" to 80 minutes, half open to 200, three quarters open to 260. The
1-D model follows it reading by reading (`fire(logged=True)`; the ledger's "The heat and the
draft") and says what fire each reading needs. A case here is the kiln at one minute of
that: the faces at the temperature the log has the ware at, the 1-D model's fuel at that
minute, the mouths wide open, the flue dampered as the log has it, and FDS left to find the
air (`at=<°C> firing=logged damper=<the log's>`, seed 1, 15 s, averaged over the second
half). The question is plan D2's: does the kiln, through the log's damper, draw the air the
log's climb needs?

The damper is cut in whole cells and the flue is six deep, so a quarter asked is a third cut
and three quarters is two thirds. The 1-D path beside each is drawn through what is cut.

| Figure | `log-720` | `log-900` | `log-1235` |
|---|---|---|---|
| Into the log / the ware | 1.1 h / 720 °C | 1.6 h / 900 °C | 3.6 h / 1235 °C |
| The log's damper / as cut, of the flue | a quarter open / a third | half / half | three quarters / two thirds |
| The 1-D fire: fuel's heat, kW / air ratio / air it takes, kg/h | 142.2 / 1.2 / 199 | 150.9 / 1.2 / 211 | 125.5 / 0.9 / 132 |
| Air the 1-D path draws through the cut damper (with everything open), kg/h | 186 (343) | 254 (330) | 268 (294) |
| **Air FDS draws, kg/h** | **160** | **217** | **255** |
| FDS's air, of what the 1-D fire takes | 80 % | 103 % | 193 % |
| FDS's air, of the 1-D path's through the same damper | 86 % | 86 % | 95 % |
| The air ratio FDS's fire is then at | 1.0 | 1.2 | 1.7 |
| Oxygen at the exit | 2.6 % | 4.5 % | 8.4 % |
| Burned in the kiln, kW | 140.4 | 149.5 | 124.2 |
| Gas in the chamber, 1-D / FDS, °C | 883 / 925 | 1018 / 1033 | 1282 / 1239 |
| Gas under the arch / under the first shelves, °C | 1030 / 806 | 1125 / 946 | 1280 / 1204 |
| Heat to the chamber's faces and the shelves, kW | 71.0 | 55.7 | −14.1 |
| The 1-D model's heat kept, whole / the chamber's and shelves' share by area, kW | 76.5 / 54 | 69.0 / 49 | 38.3 / 27 |
| Heat to the chimney's faces, 1-D / FDS, kW | 29.5 / 19.6 | 37.7 / 29.0 | 43.4 / 50.6 |
| Gas in the chimney's pieces, foot to top, 1-D, °C | 829, 725, 631, 553 | 953, 830, 719, 628 | 1150, 925, 749, 624 |
| The same, FDS, °C | 755, 633, 600, 554 | 888, 762, 724, 671 | 1133, 982, 909, 826 |
| Pressure at the chamber's middle / the chimney's foot, Pa | +5.1 / −5.5 | +3.9 / −13.5 | +3.5 / −20.8 |
| Gas leaving at the two mouths' tops, kg/h (of what comes in) | 114 (42 %) | 79 (27 %) | 61 (20 %) |
| Out of the mouths, in that gas / radiated, kW | 12.1 / 4.6 | 6.4 / 5.0 | 3.8 / 7.9 |
| The fireboxes' gas / their faces' mean, °C | 459 / 643 | 427 / 670 | 399 / 775 |
| Gas going down at half the chimney's height, kg/h | 43 | 37 | 16 |

The pressure solver stopped at its cap on 0, 1 and 2 of 42 to 48 printed steps; the worst
velocity error is 0.021 m/s. Nothing comes down at the chimney's top in any; what goes down
at half height is the gas turning in the slab's lee (§5.8).

- **At 900 °C with the damper half open, FDS draws the air the fire needs**: 217 kg/h where
  the 1-D model's fire, following the log, takes 211. The fire burns out in the kiln at the
  air ratio set, the chamber's gas is 15 °C from the 1-D model's, and the chamber's faces
  and shelves take 55.7 kW where the 1-D model's share for them is about 49. This is the
  one point of the three where the two models have the same fire, and they agree.
- **At 720 °C with the damper a third open, FDS draws four fifths of it**, and the fire is
  at air ratio 1.0 where 1.2 was set. All but 2 kW of the fuel still burns in the kiln. The
  log has the damper narrower there than this case could cut (a quarter), so at the log's
  own setting the air is less again: the 1-D path, which draws 186 kg/h through a third,
  draws 140 through a quarter (`scratch/fastfire/logdraw.py 720 0.25`), seven tenths of
  what its fire takes. Either the fire at that minute was smaller than the model's or it
  ran richer; the log does not say. (The 1-D half had the model's own opening there at
  0.20 to 0.44 of the flue, the ledger's damper row: the same reading.)
- **At 1235 °C with the damper two thirds open, FDS draws nearly twice the air the 1-D
  fire takes** (255 kg/h against 132), and the kiln does not hold: the fire is at air ratio
  1.7 where the model's is 0.9, the gas is 1239 °C, and the chamber's faces at 1235 °C give
  14 kW back to it. The 1-D model had said the same of itself (its path draws 268 through
  that opening; the ledger: "the log's damper is wider than the model needs"). **So it is
  not the handbook's fittings that make the late damper settings too wide for the model's
  fire: a solver that finds the flow for itself passes the same air through that opening.**
  FDS's air on this grid can be off either way (§4.1), but not by a factor of two.
- **What would make the log's late damper right** (Derived; none is tested). The kiln
  climbed from 1205 °C to cone 10 on that setting, so its fire used the air or the air was
  held some other way. At air ratio 0.9 the 255 kg/h burns 243 kW of wood, 1.9 times the
  model's fuel at that minute. The book's wood for a firing of this length is "a quarter
  of a cord" or less (p.139, p.143; no weight printed), 2 to 3 times the 236 lb the model
  burns following the log at 2,000 to 3,000 lb a cord. Both point the same way: late in
  the firing the kiln as fired may have burned about twice the wood the model needs. What
  the model leaves out is in the ledger (the ground, the mouths, the ware's own faces, one
  firebox resting). The other readings are that the mouths were not wide open (a firebox
  full of wood, or a cover), or that the damper was not a slab across the flue: its kind
  and place are not printed.
- **FDS against the 1-D path through the same damper: 86 %, 86 % and 95 %.** The first two
  are the settled cases' 84 to 89 % (§5.8). The third is not like for like: the 1-D path
  is drawn at the chimney temperatures of its own fire (132 kg/h of air cooling on the
  walls: 624 °C in the top piece), and FDS's chimney, with nearly twice the gas in it,
  stays 200 °C hotter at the top and lifts more. None of the three tests the handbook
  (§4.1).
- **With the damper a third open and the mouths wide, two fifths of what comes in at the
  mouths goes out again under the lintels**: 114 kg/h, carrying 12 kW, with the chamber's
  middle 5 Pa over the room and the chimney's foot pulling only 5.5 Pa. With what radiates
  out, the mouths take 17 kW there, 12 % of the fuel's heat; 11 to 12 kW (8 to 9 %) at the
  two later points. §5.8 found the same at cone 10 (a third going out with the damper half
  in) and that a cover from the lintel down stops it. So the log's "¾-closed" start, in the
  flow model, is a firing with warm gas coming out of both mouths unless they are covered.
- **The heat kept at 720 °C** (71 kW against a 54 kW share) is at a richer, hotter fire
  than the 1-D model's and is not a second figure for it. In all three the fireboxes' faces
  take nothing (they are cut adiabatic), where in a kiln still heating they take their
  share; the chamber's figure is on the high side for that.
- **The chimney's faces** take 19.6 and 29.0 kW where the 1-D model has 29.5 and 37.7 on
  nearly the same gas. FDS's gas reaches the exit 75 °C cooler than the 1-D model's one
  chamber temperature (807 °C at the exit where its own chamber's mean is 925, and 943
  where it is 1033: it has come down through the setting). The chimney's faces are the
  same in both, FDS's being held at the 1-D model's. At 1235 °C FDS's take 50.6 kW against
  43.4, on twice the gas.

**Plan D2's FDS half: passes in kind at the two points where it can be asked.** Through the
log's damper the kiln draws the air the model's fire needs at 900 °C and four fifths of it
at 720 °C; at 1235 °C it draws far more than the model's fire can use, which is a finding
about the model's fuel late in the firing, not about the draft.

#### FDS given the fuel for its own air, and a second seed (Run, 2026-12-10)

§5.8's cases gave FDS the 1-D model's fuel, sized at air ratio 0.9 on the 1-D model's air.
FDS draws less, so its fire was richer than set (0.80, and 0.76 under the damper), and §5.8
could not say how much of the fall in heat kept under the damper was that. Two more cases
give FDS the share of the fuel that puts its fire at 0.9 on the air it draws (`fuel=0.89`
on `ff-back`, `fuel=0.84` on `ff-damp`), and a third is `ff-back` again on another seed.

| Figure | `ff-back` | `ff-back-s2` (seed 2) | `ff-own` (0.89 of the fuel) | `ff-damp` | `ff-damp-own` (0.84 of the fuel) |
|---|---|---|---|---|---|
| The fuel's whole heat, kW | 270.5 | 270.5 | 240.8 | 211.5 | 177.6 |
| Air drawn, kg/h (of the 1-D model's) | 253.8 (89 %) | 250.4 (88 %) | 259.3 (91 %) | 187.4 (84 %) | 194.5 (88 %) |
| The air ratio FDS's fire is at | 0.80 | 0.79 | 0.92 | 0.76 | 0.94 |
| Oxygen at the exit | none | none | 0.2 % | none | 0.6 % |
| Burned in the kiln / outside it, kW | 217.8 / 30.8 | 215.8 / 31.2 | 220.5 / 11.2 | 165.5 / 26.3 | 167.0 / 2.2 |
| Burned in the chimney, kW | 0.3 | 0.2 | 2.4 | 0.2 | 3.4 |
| Gas in the chamber, °C | 1366 | 1365 | 1368 | 1344 | 1346 |
| Gas under the arch / under the first shelves, °C | 1425 / 1367 | 1420 / 1373 | 1440 / 1361 | 1386 / 1344 | 1399 / 1330 |
| Heat to the chamber's faces and the shelves, kW | 43.5 | 42.9 | 45.2 | 24.9 | 26.0 |
| Heat to the shelves, front / back, kW | 4.2 / 1.5 | 4.3 / 1.5 | 4.4 / 1.8 | 2.9 / 0.3 | 3.0 / 0.5 |
| Heat to the chimney's faces, kW | 64.0 | 63.7 | 66.7 | 54.6 | 57.2 |
| Gas in the chimney's pieces, foot to top, °C | 1248, 1114, 999, 906 | 1249, 1112, 997, 903 | 1272, 1131, 1013, 917 | 1204, 986, 919, 833 | 1234, 1009, 937, 852 |
| Gas leaving at the two mouths' tops, kg/h | 65 | 64 | 61 | 93 | 91 |
| Out of the mouths, in that gas / radiated, kW | 4.4 / 8.9 | 4.5 / 8.9 | 4.1 / 9.1 | 9.1 / 9.3 | 8.6 / 9.3 |
| The fireboxes' faces, mean / hottest, °C | 807 / 1165 | 806 / 1164 | 809 / 1164 | 817 / 1167 | 817 / 1167 |
| Pressure at the chamber's middle / the chimney's foot, Pa | +1.4 / −27.2 | +1.6 / −29.2 | +1.6 / −28.8 | +4.2 / −14.9 | +4.4 / −14.7 |
| Gas up the inlet flues, left / right, kg/h | 159 / 155 | 157 / 153 | 160 / 154 | 118 / 117 | 119 / 115 |
| Gas under the first shelves at their middle, kg/h | 121 | 121 | 121 | 90 | 90 |

- **One 15 s run of this kiln repeats closely** (`ff-back` against `ff-back-s2`): the air
  to 3.4 kg/h (1.3 %), what burns in the kiln to 2 kW, the heat to the chamber's faces and
  shelves to 0.6 kW, the chimney's faces to 0.3 kW, every gas temperature in the chamber
  and the chimney to 6 °C or less, the spill at the mouths to 1 kg/h, the chimney's foot
  to 2 Pa. Unlike the groundhog's wide slow flue (`fds-practice.md`, "The noise of one
  run"), this chimney's top half repeats: its gas goes up at 5 to 6 m/s and nothing comes
  down. One inlet flue carries 1 to 4 % more than the other, the same one in all five
  runs, so that is the kiln's and not a run's.
- **So §5.8's differences stand**: the 5 kW a half cover gives the chamber is eight or
  nine times the spread of these two runs, and the damper's 18.6 kW fall thirty times.
  (Two runs give a spread, not a distribution.)
- **Given its own air's fuel, FDS's kiln is nearly the same kiln.** With 11 % less fuel
  the same heat burns inside (220.5 kW against 217.8: near the meant ratio or richer, the
  air decides what burns in the kiln), 20 kW less burns outside, 2 kW now burns in the
  chimney, and the chamber takes 1.7 kW more (45.2 against 43.5; three times the two
  seeds' spread, 4 %). A little more air is drawn (259 against 254 kg/h; the chimney's
  gas is 11 to 24 °C hotter).
- **The damper's cost to the chamber was not the richer fire.** At the meant air ratio in
  both, the damper half in with the mouths open leaves the chamber 26.0 kW of 45.2: 58 %,
  where §5.8 had 57 %, on 75 % of the air (1-D: 80 % of the heat on 78 % of the air). The
  gas is 22 °C cooler (1346 against 1368 °C over faces at 1285 °C), and 91 kg/h still
  leaves under the lintels. §5.8's caution about the size holds (a small difference of gas
  over face), but the richer fire can be struck from its list of three causes.
- **FDS against the 1-D model through the same openings, each at air ratio 0.9: 91 % wide
  open, 88 % with the damper half in.** Two to four points nearer than on the 1-D model's
  fuel; the chimney's gas is hotter in both. Not a test of the handbook (§4.1).

#### The three points with each mouth half covered, and the last on 1.9 times the fuel (Run, 2026-12-11)

The two things the table's last point left to try. `log-720-half`, `log-900-half` and
`log-1235-half` are the three cases again with each mouth covered from its lintel down to
half its height (`inlets=0.5`); `log-1235-wood` is `log-1235` with the mouths wide and 1.9
times the 1-D model's fuel (`fuel=1.9`: the wood that would burn the 255 kg/h FDS drew
there at air ratio 0.9). Seed 1, 15 s, averaged over the second half, the same grid. The
figure in brackets is the case above with the mouths open and the model's fuel.

| Figure | `log-720-half` | `log-900-half` | `log-1235-half` | `log-1235-wood` |
|---|---|---|---|---|
| The fuel's whole heat, kW | 142.2 | 150.9 | 125.5 | 238.4 |
| Air the 1-D path draws through what is cut, kg/h | 186 | 253 | 267 | 268 |
| **Air FDS draws, kg/h** | **157.9** (160) | **215.5** (217) | **253.3** (255) | **220.5** (255) |
| FDS's air, of the 1-D path's / of what the 1-D fire takes | 85 % / 79 % | 85 % / 102 % | 95 % / 192 % | 82 % / 167 % |
| The air ratio FDS's fire is at | 1.0 | 1.2 | 1.7 | 0.8 |
| Oxygen at the exit | 1.4 % | 4.0 % | 8.1 % | none |
| Burned in the kiln / anywhere modelled, kW | 134.4 / 135.8 | 150.0 / 150.0 | 124.3 / 124.3 | 191.8 / 219.5 |
| Gas in the chamber, °C | 935 (925) | 1048 (1033) | 1248 (1239) | 1315 |
| Gas under the arch / under the first shelves, °C | 1040 / 825 | 1158 / 949 | 1306 / 1205 | 1370 / 1311 |
| **Heat to the chamber's faces and the shelves, kW** | **77.7** (71.0) | **64.5** (55.7) | **−7.0** (−14.1) | **41.5** (−14.1) |
| The 1-D model's heat kept, whole / the chamber's and shelves' share by area, kW | 76.5 / 54 | 69.0 / 49 | 38.3 / 27 | 38.3 / 27 |
| Heat to the chimney's faces, kW | 21.2 (19.6) | 29.2 (29.0) | 51.0 (50.6) | 62.1 |
| Gas in the chimney's pieces, foot to top, °C | 779, 643, 608, 562 | 889, 763, 723, 669 | 1135, 981, 908, 825 | 1182, 986, 899, 805 |
| Pressure at the chamber's middle / the chimney's foot, Pa | +5.1 / −5.8 | +3.7 / −14.2 | +3.3 / −21.1 | +2.9 / −22.0 |
| Gas leaving at the two mouths, kg/h | 9 (114) | 6 (79) | 3 (61) | 78 |
| Out of the mouths, in that gas / radiated, kW | none / 3.5 (12.1 / 4.6) | none / 3.7 (6.4 / 5.0) | none / 5.7 (3.8 / 7.9) | 6.6 / 8.4 |
| The fireboxes' gas / their faces' mean, °C | 600 / 729 | 537 / 746 | 502 / 857 | 466 / 791 |
| Gas going down at half the chimney's height, kg/h | 48 | 34 | 18 | 19 |

The pressure solver stopped at its cap on 0, 0, 2 and 7 of 42 to 49 printed steps; the
worst velocity error is 0.025 m/s. Nothing comes down at the chimney's top in any.

- **Half covering the mouths does not hold the air back.** FDS draws 157.9, 215.5 and
  253.3 kg/h where it drew 160, 217 and 255 with them wide: 1 % less, the size of two
  seeds' difference (1.3 %). The 1-D path says the same (186, 253, 267 through the cover
  against 186, 254, 268). At these openings the damper and the chimney set the air, not the
  mouths. So a part cover on the mouths is struck from §6 item 13's list of what could make
  the log's late damper right: at 1235 °C with the cover the fire is still at air ratio 1.7
  and the chamber's faces still give heat back (7 kW).
- **What the cover does is stop the gas going out under the lintels, and the chamber keeps
  7 to 9 kW more for it** (6.7, 8.8 and 7.1 kW: ten times two seeds' spread on that figure).
  114, 79 and 61 kg/h left at the mouths' tops with them wide; 9, 6 and 3 with the cover,
  carrying nothing, and the mouths radiate 1 to 2 kW less. §5.8 found the same at cone 10.
  With the cover the flow model's chamber takes 77.7 and 64.5 kW at the first two points
  where the 1-D model's whole kiln keeps 76.5 and 69.0: but the fireboxes' faces take
  nothing here and the first point's fire is richer than the model's, so these are of a
  size, not a check.
- **At 720 °C, a third open, the fire is short of air with or without the cover.** Air
  ratio 1.0, 1.4 % oxygen at the exit, 6.4 kW of the fuel (4.5 %) leaving unburned and
  about 1 kW burning in the chimney (1.2 ± 1.3). The log's own damper is narrower still
  (a quarter). Table A-1 reports no flame there, which says nothing either way: it reports
  none anywhere. Table 5-2's firing (Anderson Ranch, another size of this kiln) has a reducing flame at the door's
  blowhole at 677 °C with the damper a quarter open; the chamber's middle is 5 Pa over the
  room here, the same sign.
- **On 1.9 times the fuel the kiln at 1235 °C holds its climb.** The chamber's faces and
  shelves take 41.5 kW where they gave back 14.1 on the model's fuel; the 1-D model's
  firing wants 38.3 kW kept in the whole kiln at that minute to follow the log, about 27
  of it in the chamber and shelves by area. The gas is 1315 °C over faces at 1235 °C. So
  the second reading of §5.9's "what would make the log's late damper right" works in the
  flow model: through the log's damper, about twice the model's wood gives a kiln that
  climbs. It does not show that this is what was done.
- **That fire is richer than meant and burns partly outside the kiln.** With the larger
  fire FDS draws 220.5 kg/h, not 255 (more gas in the same flue, and 78 kg/h going out at
  the mouths' tops), so the fire is at air ratio 0.8, not 0.9: 191.8 kW burns in the kiln,
  27.7 kW outside it where the gas meets air (the chimney itself burns 0.3 kW; the reading
  does not part the chimney's top from the mouths), and 18.9 kW leaves the modelled space
  unburned. Table 5-2 has "large flames at chimney" at cone 10 with the damper three
  quarters open, on the Anderson Ranch kiln: the same in kind. Table A-1 does not say.
- **This is a fitted case, not a test** (the method notes of 2026-12-11,
  `scratch/reports/Judging FDS kiln setups by theory.md` §3 and §5). The 1.9 was worked out
  from FDS's own air to make the fire use it; that the chamber then takes the heat the log's
  climb needs was not fitted and is the finding. What the wood weighed is not printed, so
  nothing here can be set against a weighed figure.

## 6. Open

1. **Grid.** A run with the cells halved across and up round the inlets, the exits and the
   turn (`hogref`) is read: §4. It drew the same air, but FDS's own tests at these cell
   counts have a single opening's loss wrong by a quarter under to twice over (§4.1,
   2026-12-09), so that run settles nothing about the air. Wanted: one kiln run with cubes,
   twenty across every opening and the flue, to see where FDS's air goes; days of computing
   here (about a day for the fast-fire kiln at half its cell size, which is twelve across
   its flue and six across its inlet flues). (`hogref`'s first try stopped at 3.5 s:
   it had been held still with `docker pause` while §5's cases ran, and on waking FDS's MPI
   exchange timed out. **Don't pause an FDS run.**) What the grid does move is the heat to
   the brick at cone 10, by 17 %; a run refined through the whole firebox and chamber, not
   only its ends, would say where that settles. It is some days of computing at this
   machine's four cores and has not been started.
2. **Soot.** FDS takes a soot yield on the fuel. No sourced yield for wood is recorded in
   `docs/research/` (the guide's sample input uses 0.015, for heptane). With one, a run would
   show how much closer a luminous flame brings the gas to the ware (`chimney-heat.md` §3
   leaves soot out).
3. **Rich fires.** FDS's simple chemistry leaves spare fuel unburnt as fuel; it does not make
   the CO and H₂ that Cantera's equilibrium gives the 1-D model. Runs meant to compare heat
   should keep the fire clear.
4. **Withdrawn 2026-12-09** (§4.1: on FDS's own tests these grids get one opening's loss
   wrong by as much as the whole disagreement, so FDS's draw is not a figure to print beside
   the handbook's; the engine keeps the handbook's fittings and the report says nothing of
   FDS). As it stood: **§4 stands. For the owner:** should a kiln's report show a second firing at FDS's draw
   (the path's losses 1.65 to 1.8 times the handbook's on this kiln: 14 to 15 hours in place
   of 12.7), beside the handbook's? It would be a figure from a run of an unmeasured solver,
   marked as that, and each kind of kiln would need its own FDS case first. Until answered
   the engine keeps the handbook's fittings and the report says nothing of FDS. With the
   setting cut as pieces the gap is smaller: FDS's draw is the path's losses 1.3 times the
   handbook's and the firing 13.2 hours (§5.4).
5. **Other kilns.** `fds.py` writes a groundhog and, from its brick list, the fast-fire kiln
   (§5.7, §5.8). The fast-fire case takes a mouth cover and a damper and has each firebox
   face at its own temperature; its chamber's faces are still held, so its heat kept is a
   check at one state, not a firing, until the walls conduct (plan stage C). A state of the
   book's logged firing is cut with `firing=logged` (§5.9); it has no `inlets=held` or
   `firing=open` yet. The Kähler kiln's floor flues and its narrow chimney are the next case.
6. **The early points' inlet face.** `held-150` and `held-500` had the cold face too; it is
   worth under 3 kW there and they were not rerun.
7. **Outside air in the flue: FDS's, or the kiln's?** (§5.2.) The owner's answer on how a
   groundhog is held back (2026-12-06): "All methods of doing a slow start for a groundhog
   are in play: small amount of fuel, partially closed damper, variable inlets." So the
   state FDS was given, the air blown in at shut inlets under a wide-open chimney, is none
   of the three. The tool now cuts each as built (`inlets=<share>`, `damper=<share>`,
   `firing=open`); §5.3 has all three at the 500 °C point. With a damper or a small open fire
   nothing comes down the flue. With bricks under a wide-open top FDS has it on both grids,
   and a model-chimney experiment has the same pattern. **For the owner:** was a groundhog
   held back early by bricks alone with nothing on the chimney, and if so did its chimney
   stay hot? If the answer is that the chimney was always dampered or covered when the
   inlets were bricked, the 1-D model is right as it stands and the report should say the
   two go together. *2026-12-09:* with 60 in of space over the top in place of 18 the air
   coming down did not shrink (§5.6), so it is not the open boundary's doing, and the
   question stands.

   *The owner's answer, 2026-12-09:* "The taking of air in the top of the chimney only
   makes sense if the bricks on the sides are cool, because once the firing has flame out
   the chamber the speed of exhaust at the exit will be too fast." Every finished run was
   then set in one table by the gas's speed at the flue's top (`scratch/fds/downflow.py`;
   the speed is the gas leaving the chamber over the flue's whole section at the top
   piece's temperature; Fr is that speed over √(g·D·ΔT/T), D the flue's short side, 9 in):

   | Runs | State | Speed at the top, m/s | Fr | Top faces / gas, °C | Outside air coming down, kg/h |
   |---|---|---|---|---|---|
   | `brick-500`, `brickfine-500` | 500 °C, inlets a tenth open, top wide open | 0.27 | 0.3 | 255 / 208 to 214 | 365 to 422, more than the gas going up; 284 to 337 still at half height |
   | ten runs at 850 °C (`stack-850`, `tall-850`, the seeds and the rest) | 850 °C, the 1-D firing's air blown in (two fifths of what the chimney would draw) | 0.97 to 1.12 | 0.80 to 0.89 | 610 to 632 / 582 to 713 | 50 to 139, in the top quarter |
   | `open-500` | 500 °C, a small fire, everything open | 1.93 | 1.6 | 454 / 604 | 0 |
   | `open-850` | 850 °C, the wood alone, everything open | 2.52 | 2.0 | 741 / 843 | 0 |
   | `ware-1280`, `lanes-1280`, `lanec-1280` | cone 10, everything open | 3.1 | 2.3 | 1157 / 1232 | 0 to 3 |
   | the fast-fire kiln's seven (§5.7, §5.8) | cone 10; the damper half in on two | 3.9 to 5.6 | 3.1 to 4.3 | 482 to 549 / 833 to 906 | 0 |

   (`damp-500` has 85 kg/h going down under its damper's slab: gas turning under the slab,
   not outside air.)

   So the runs agree with the owner on what decides it: **the speed.** Outside air comes
   down in every run whose gas rises at about 1.1 m/s or less at the top (Fr 0.9 or less)
   and in none at 1.9 m/s or more (Fr 1.6 or more); nothing was run between. The faces'
   temperature does not sort the runs: at 850 °C the top faces are at 610 °C and air still
   comes down, and at 500 °C with everything open they are at 454 °C and none does.
   **Why the 850 °C runs are slow:** they were given the air the 1-D firing *holds* the fire
   to, 39 % of what the chimney would draw that minute, blown in at shut inlets under a
   wide-open top. The book says a groundhog cannot easily be held so: it "is more
   difficult to put into reduction because of the tremendous amount of air supply built
   into the firebox and the lack of dampers in a large chimney" (p.183). A groundhog with
   flame in its chamber runs on its chimney's whole draw, held by the wood: the 1-D
   model's firing "by the wood alone, everything open" (`firing=open`). At 850 °C that is
   about 2.5 times the air of these runs, which by the table has no air coming down.

   *`open-850`, the test (Run, 2026-12-09):* the groundhog 8.3 h into the 1-D firing held
   by the wood alone, the ware at 851 °C, 99.9 kg/h of dry wood (498.6 kW), every inlet
   and the chimney's top open, 285,120 cells, 15 s. **Nothing comes down the flue**: 0 kg/h
   at the top, 0.2 ± 0.5 at half height, the gas rising at 2.5 m/s (Fr 2.0) past faces at
   741 °C. FDS draws 878 kg/h of air where the 1-D model has 1044 (84 %, the same share as
   at the other points); the fire is all burned in the kiln (oxygen at the exits 7 %); the
   gas in the chimney's pieces is 909, 890, 868 and 843 °C against the 1-D model's 949,
   927, 899 and 871. With less spare air FDS's chamber gas is hotter (1005 °C against 957)
   and the brick and ware take 190 kW where the 1-D model has 142.5; the chimney's faces
   take 24 kW where it has 42. So the owner's reading holds in the flow model: with the
   kiln on its chimney's draw the exhaust is too fast for outside air to come down. The
   cold inflow of the ten 850 °C runs was the flow model's honest answer to a state a
   groundhog is not in (two fifths of the draw blown in under a wide-open top), **and the
   1-D chimney stays as it is.** What is left of the question is only the early fire held
   back by bricks alone under an open top (`brick-500`, 0.27 m/s), which the owner's
   answer covers too: there the faces are cool and the gas slow. A rule for the 1-D model
   (flag a flue whose Fr at the top is under 1) would come from these runs alone, with
   nothing run between 1.1 and 1.9 m/s: the published criterion (Sources: Chu, Chu and
   Rahman) has still not been read.
8. **Radiation out of the inlets.** The 1-D model leaves it out. FDS's open runs have it;
   a sourced rule for an opening in a thick wall would let the 1-D model take it too. On
   the fast-fire kiln, whose two mouths are 337½ sq in, FDS has about 80 kW leaving by them
   at cone 10 (radiation and hot gas together, 30 % of the fuel's heat), an upper figure
   because the case holds the firebox's faces too hot (§5.7). It is the largest thing the
   1-D model of that kiln leaves out. The owner (2026-12-09): the book does not say how
   much of a mouth is covered; some firers part cover it, and that with the damper is to
   be taken into account. The 1-D model now has both holds and reports the mouths' glow at
   its most beside the heat kept, not taken from it (`fast_fire_heat.mouths_glow`: black at
   the chamber's temperature, 72.7 kW wide open at cone 10). With the fireboxes' faces at
   their own temperature the flow model has 8.9 kW radiated and 4.4 kW in gas leaving the
   two mouths (§5.8): an eighth of that bound. So on this kiln it is a small term and the
   1-D model loses little by leaving it out; the 80 kW above was the first cases' held
   faces. With each mouth half covered the two give 5 kW; with the damper half in and the
   mouths wide open, 18 kW, half of it in gas pushed back out (§5.8). So what the 1-D model
   lacks at the mouths is less the glow than the spill: gas leaving under the lintel when
   the chamber stands over the room's pressure. A sourced rule for what an opening into a
   firebox radiates, and one for the two-way flow at a doorway, are still wanted before
   the 1-D model takes anything off.
9. **Fuel that burns past the exits.** At the top of a reducing firing FDS has 7 % of the
   fuel's heat burning in the chimney. The 1-D model needs a sourced figure for how much
   burns before the exits at a given gas-change time, or it should say that its heat kept
   there is an upper bound. FDS's own figure rests on its mixing-limited chemistry and this
   grid, and on air pushed in harder than the kiln draws.
10. **The lanes between the pieces.** In §5.4's first runs each lane is two cells wide. The
    pair run on one setting, two cells and four across each lane, is read (§5.4's last
    table): 14 % becomes 18 % at cone 10, the air and the first row's share unchanged. The
    gaps between rows are still one cell along the kiln, and the 850 °C point, where the
    lanes carried 6 %, was not run finer.
11. **How the setting stands.** Every figure of §5.4 is for one setting, chosen, not drawn:
    four abreast, 3 in apart, 3 in from the back wall. **For the owner:** how far from the
    exit wall does the last row stand, and are the lanes between pieces closed by anything
    (wads, stacked ware, bag walls)? The questions on what stood in the kiln are in
    `kiln-settings.md` §8.
12. **The rate of draft.** Olsen's 4 to 5 ft a second past 2000 °F (p.79), timed by smoke
    from the firebox to the chimney's top, is now a check in both stoked kilns' reports
    (`stoked_report.draft_rate_check`; plan step D6's 1-D half). With nothing held back the
    1-D groundhog's gas goes its 18 ft at 9.5 ft a second at cone 10 and the fast-fire's
    its 27 ft at 11.3: twice the book's and more. FDS draws 13 to 16 % less air than the
    1-D model on both, which would close a small part if it were the kiln's (§4.1: these
    grids cannot say). The gap is the firer's hold (the
    fast-fire's damper is never fully open in the book's logs before the cone is down) or
    resistance neither model has (the bed, wood in the mouth, the ware). Not done: the same
    rate read from a flow run, which would need the gas's time through the kiln (a tracer),
    not its mean speed.
13. **The fast-fire model's fire late in the logged firing** (§5.9). Through the log's
    three-quarters-open damper the kiln at 1235 °C draws nearly twice the air the 1-D
    model's fire uses there, in the 1-D path and in FDS alike, and on the model's fuel the
    flow model's chamber does not hold. Either the kiln as fired burned about twice the
    model's wood at that stage (the book's quarter cord is 2 to 3 times the model's 236 lb,
    with no weight printed), or the mouths were part closed, or the damper was not a slab
    across the flue. *Run 2026-12-11* (§5.9's last part): with each mouth half covered the
    air is the same within 1 % at all three points, so a part cover is not it; on 1.9 times
    the fuel the chamber at 1235 °C takes 41.5 kW where the log's climb wants about 38 in
    the whole kiln, with 28 kW burning outside the kiln. So about twice the model's wood
    late in the firing is a reading that works in the flow model, and the damper's kind is
    the one left untried. Neither is shown to be what was done: no source in the repo says
    how the mouths were kept during a firing or what a firing's wood weighed (the ledger
    and plan step D3 note both). A flue oxygen reading at one logged damper setting would
    decide it (`scratch/reports/Judging FDS kiln setups by theory.md` §7).

## Sources

- FDS and Smokeview, NIST: https://pages.nist.gov/fds-smv/ ; releases and guides,
  https://github.com/firemodels/fds/releases/tag/FDS-6.11.2 (the Linux bundle, the User Guide,
  the Technical Reference, Verification and Validation Guides). **Read:** the User Guide's
  sections named in §2. **Run:** the bundle.
- FDS 6.11's release note (FSRI): https://fsri.org/research-update/fire-dynamics-simulator-releases-version-611 (**Snippet only**).
- fdsreader: https://pypi.org/project/fdsreader/ (**Run**, for the picture).
- OpenFOAM v2512: https://www.openfoam.com/news/main-news/openfoam-v2512 ; images,
  https://hub.docker.com/r/opencfd/openfoam-default/tags (**Snippet only**).
- fluidsim: https://fluidsim.readthedocs.io/en/latest/ (**Snippet only**).
- Cold inflow at a chimney's top:
  - C. C.-M. Chu, R. K.-H. Chu and M. M. Rahman, "Experimental study of cold inflow and its
    effect on draft of a chimney", WIT Transactions on Engineering Sciences 75 (2012),
    pp. 73-82, https://www.witpress.com/Secure/elibrary/papers/HT12/HT12007FU1.pdf
    (**Read**, 2026-12-07: the abstract, the introduction and the conclusions; fetched to
    `scratch/sources/cold-inflow-wit`). It gives Modi and Torrance's criterion, a Froude
    number under 1.4 to 2.0 with a Reynolds number over 3000, at second hand; their
    definition of the Froude number was not read, so no figure here is set against it.
  - C. C.-M. Chu, M. M. Rahman and S. Kumaresan, "Effect of cold inflow on chimney height of
    natural draft cooling towers" (2012), https://eprints.ums.edu.my/id/eprint/5424
    (**Read**: the abstract only, which is all the page gives).
  - Jörg and Scorer (1967) and Modi and Torrance themselves: **NOT FOUND** in a readable copy.
- The loss of a sharp-edged opening as long as it is wide or longer (§4.1, 2026-12-11):
  - A. Simpson and V. V. Ranade, "Modelling of hydrodynamic cavitation with orifice: influence
    of different orifice designs", Chem. Eng. Res. Des. 136 (2018) 698, the accepted
    manuscript at https://pureadmin.qub.ac.uk/ws/files/154014472/Orifice_ChERD_final_revision.pdf
    (**Read**: p.3, its eq. 1 and the lines round it, in `scratch/pdf-cache/qub-orifice-cherd`).
    It gives Pearce and Lichtarowicz's correlation and Ohrn and others' rounded inlets at
    second hand.
  - A. Lichtarowicz, R. K. Duggins and E. Markland, "Discharge coefficients for incompressible
    non-cavitating flow through long orifices", J. Mech. Eng. Sci. 7(2) (1965): **NOT READ**
    (paywalled).
  - FDS's repository, issue 10065 "Inlet pressure loss" (2021),
    https://github.com/firemodels/fds/issues/10065 , and discussion 14594 "Coefficient of
    Discharge" (2025-26), https://github.com/firemodels/fds/discussions/14594 (**Read**
    through a fetched copy; the last fifth of the discussion as a summary only).
- A wood stove sauna and its chimney in FDS: https://arxiv.org/pdf/1404.6774 (**Snippet only**).
- A pine-fired brick kiln in CFD: https://mdpi-res.com/d_attachment/processes/processes-13-02437/article_deploy/processes-13-02437.pdf (**Snippet only**).
