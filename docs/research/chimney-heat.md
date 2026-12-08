# A chimney's own heat, and a stoked fire on its draft

Written 2026-12-06, when the owner asked that the heat model account for how chimneys are
built and used, and stop treating a way of firing as a limit of the kiln. It records what the
model in `core/src/kilndesigner/resolved/chimney.py` and `stoked.py` takes from where, the
software looked at, and what the model does on the two kilns that use it.

Marks: **Read** (in a source held in `docs/research/`), **Derived** (worked here from read
sources), **Run** (computed by the engine), **Snippet only** (a search summary, not read),
**NOT FOUND**.

## Short answer

- No package does this job. The standard method for chimneys is EN 13384-1, a priced text with
  no open implementation found; the open general tools are CFD (NIST's FDS, OpenFOAM), a
  different scale of work, already set aside in `thermal-software.md` §13. So the model is
  written here, from parts the project had already adopted and sourced.
- Nothing new is assumed. Each part is a correlation or a data set already in
  `docs/research/`, and each new piece of code is checked against a second route to the same
  number.
- What changed in the answers: a chimney's gas is no longer at the kiln's temperature all the
  way up; a stoked kiln's air ratio is the stoker's, not the kiln's; the gas over the ware is
  hotter than the ware.

## 1. What was wrong before

| Before | Why it misleads | Now |
|---|---|---|
| The chimney's gas at the chamber's temperature to the top | A chimney draws by the weight of its own gas. Cold brick takes heat from it; a tall narrow flue takes a great deal even when warm | Each piece of the chimney at its own gas temperature, its wall a transient wall (§2) |
| One fixed air ratio, burning whatever air the chimney drew | The air ratio is how a kiln is fired. Potters fire these kilns in reduction (`combustion-and-masonry.md` §8; Olsen p.119, p.178, **Read** in `kiln-reference.md`). A report that says "at 2.0 it can't reach cone 10" is true of a flame and says nothing of the kiln | The air is the chimney's; the wood is the stoker's (§3) |
| The fire drawn at the rated temperature, from the first minute | No kiln is fired that way; and the draw at any minute depends on the fire burning then | The draft is solved each minute, at that minute's gas temperatures (§3) |
| The gas leaving at the ware's temperature | It keeps more of the fuel's heat than a real kiln does, and feeds the chimney cooler gas than it gets, most of all early | The gas is hotter than the ware by what it can pass it (§3) |

## 2. The chimney (`chimney.py`)

| Part | Taken from | Mark |
|---|---|---|
| The gas cools continuously from the chimney's entrance to its exit; design uses a mean | ASHRAE, as `structure-and-draft.md` §4 [A16] | Read |
| The fall along a piece with its face at one temperature, T_out = T_face + (T_in − T_face)·e^(−hA/(ṁ·c_p)) | an energy balance on the gas (the constant-wall-temperature result of the heat-transfer texts: Incropera eq. 8.41b) | Derived |
| Convection inside: the larger of Baehr–Stephan's developing laminar flow and Gnielinski's turbulent correlation, on the flue's hydraulic diameter | `heat-libraries.md` §6 ("the standard choice" for a chimney-gas cooling model); `fittings-and-kiln-convection.md` §2; as `v2.heat.zone.duct_h` | Read |
| The gas's own radiation to the wall: Bordbar 2014's grey gases for H₂O and CO₂ | `thermal-software.md` §6; `v2.heat.gasrad` | Read |
| One grey face round a gas, by the mean beam length 3.6 V/A | the zone method of `gasrad.py` for a single surface (`radiation-exchange.md`); `thermal-software.md` §6.5 on the mean beam length against the zone method | Derived; checked against `GasExchange.net` |
| The wall: one-dimensional transient conduction, k(T) and c_p(T), still air outside | `thermal.transient` (ADR 0015), `thermal.surface` | Read |
| Warmed through: steady conduction | `thermal.wall` (ASTM C680's method) | Read |
| The gas's density and viscosity at each piece's temperature in the draft | `v2.heat.draft` (Idelchik's fittings, Darcy friction), Cantera's products | Read |

Left out, each said in the module and the report: air leaking in through the brickwork or a
passive damper (Olsen p.141: a passive-damper air hole in the chimney's back; Norsker: "an
opening at the chimney base that bleeds in cold air also slows the pull", `kiln-hardware.md`
§3.3); soot; wind; the unburnt gas of a reducing fire burning where it meets air; a side shared
with the kiln, taken to give and take nothing; a taper (the flue is straight).

**Mean stack temperature against kiln temperature, for brick kiln chimneys** was NOT FOUND in
any source (`structure-and-draft.md` §4). It is now a result of the model, not an input.

## 3. The stoked fire (`stoked.py`)

| Part | Taken from | Mark |
|---|---|---|
| The stoker sets the fuel; the draft sets the most air | the problem set §2.2; `thermal-software.md` §11; `v2.heat.firing`'s modes | Read |
| Below an air ratio of 1 the products carry CO and H₂ whose heat is not released; down to 0.6 | Cantera's equilibrium, `v2.heat.gas`; `cantera-tespy-review.md` §2 | Read |
| The chamber's gas as one well-stirred zone that holds no heat, leaving at its own temperature | Hottel's well-stirred furnace as `v2.heat.zone` takes it (Latham 2008, after Rhine & Tucker) | Read |
| What the gas gives the faces: its own radiation over the chamber's mean beam length, and convection | as §2 | Read, Derived |
| The ware as pieces standing apart, not a block: the gas reaches every piece's side and top, and goes between the rows as well as beside and over them; each row's loss of draft a thick grid's (Idelchik 8-4), from one row's to all of them | the owner, 2026-12-07; Olsen p.112; `kiln-settings.md` §8 | the sizes labelled choices; the loss Derived, outside the diagram's range |
| A clear fire to about 900 °C, body reduction from near cone 010 | `combustion-and-masonry.md` §8 | Read; in a design it is a labelled choice |
| An air ratio of 0.9 for a reducing fire | `combustion-and-masonry.md` §8: derived, one source for the atmosphere | a labelled choice |

**How a kiln is held back** (the owner, 2026-12-06, of groundhogs): "All methods of doing a
slow start for a groundhog are in play: small amount of fuel, partially closed damper,
variable inlets."

| Way | In the 1-D model | Mark |
|---|---|---|
| Bricks in the inlets | the paced firing: the air the fire needs and no more. `Stoke.hold` is the lift the path has no use for at that air; `opening` sizes the inlets' open area that takes it, as an orifice of C 0.65 to 0.70 (`draft.ORIFICE_C`, `combustion-and-masonry.md` §4.2, for an opening or a bricked door in a kiln's wall) | Read, Derived |
| A damper part shut | the same firing: the 1-D model has the same air and heat wherever the hold is made. The gap is sized by the same orifice on the gas at the chimney's top. A damper's own coefficient is **NOT FOUND**; David Meaders's figure draws none | Derived; the coefficient borrowed and said so in the report |
| A small fire with everything open | `fire(..., open_up=True)`: while the fire is clear the stoker holds the climb by the wood alone. The air is all the chimney draws at that fire's own temperatures, several times the fire's need, and leaves hot. Found on a ladder of air ratios up from the clear fire's, each 1.05 times the last: the thinnest fire whose air the chimney still draws. From where the fire is to reduce, the air has to be held and the firing goes on as the first two | Derived |

On David Meaders's kiln at 100 °C an hour (**Run**, with the setting as twenty pieces): with
the air held, 716 kg of dry wood (1,924 lb as stoked); with everything open until 900 °C,
999 kg (2,685 lb), and over those first 8.8 hours twice the wood (1,536 lb against 775). With
everything open the air ratio runs from 5.4 in the first hour down to 1.8 at the eighth, the
chimney draws 1,000 to 1,270 kg of air an hour throughout, and the gas leaves its top at
645 °F in the first hour against 320 °F with the air held. (With the setting taken as one
block, before 2026-12-07, these were 728 and 1,019 kg: the pieces show the gas more face, so
the same climb takes a little less wood, and the rows stand in the draft's way, 4 % less air
at cone 10.)

The first two differ in what the 1-D model doesn't carry: bricks leave the chamber well
under the room's pressure, so every crack leaks air in; a damper leaves it near the room's.
FDS has it so at the 500 °C point (`fluid-dynamics.md` §5.3, **Run**): with bricks the firebox
is 15 Pa under the room; with a damper it is 1 Pa under and the gas under the damper 17 Pa
over. The same two runs put the orifice's coefficient at 0.57 (the bricked inlets) and 0.62
(the damper's slot) against the 0.65 to 0.70 used here, on openings two to four cells across:
not fine enough to change the figure, near enough to keep it.

The faces and the ware are still one temperature (`firing.py`). The flame's soot is left out:
a luminous wood flame radiates more than the clear gas, so the gas here runs hotter over the
ware than it would. `thermal-software.md` §0 found the same gap in engine v2: no source gives
a kiln flame's soot.

## 4. Checks (Run)

Each is a test in `core/tests/resolved/test_chimney.py`.

| Check | Result |
|---|---|
| `gasrad.enclosed` against `GasExchange.net` with the exchange areas by the mean beam length, three pairs of temperatures | equal to the solver's precision |
| The same to a cold black face against the set's own emissivity × σT⁴ | within 0.5 % |
| A warmed chimney: the heat the gas gives against the walls' steady loss at their faces' temperatures | within 1 % |
| The same against the gas's own enthalpy fall | within 2 % |
| A chimney stepped for 150 hours against the steady one | the gas at the top within 3 K |
| The chamber's gas: the fire's heat left in the kiln against what the gas gives the faces | within 0.01 % |
| The lift against each hot column's height × (room's density − gas's), by hand | within 10⁻⁶ |
| Four pieces up the chimney against eight (David Meaders's kiln, a whole firing) | air within 1 %, time the same |

## 5. What it gives on the two kilns

**David Meaders's groundhog** (8 ft, 60 × 9 in inside, 4½ in common brick; Run).

- Held to 100 °C an hour from cold, the lift rises from 8 Pa in the first minute to 27 Pa at
  cone 10, and the fire takes 3 % of the air the chimney would draw at first and all of it in
  the last quarter hour. Olsen's fast-fire log has the damper three quarters closed at the
  start and "fully open" at 1285 °C (p.309, `olsen-kilns.md`, **Read**): the same shape.
- By weight the chimney would draw the most air with its gas near 650 °F, about a third more
  than at cone 10. The textbook result for a chimney whose losses are on its hot side (the
  flow goes as √(ρ_hot·(ρ_room − ρ_hot)), greatest where the gas is twice the room's absolute
  temperature; **Derived**). Olsen's remark that the draft "is very slow" early and reaches
  4 to 5 ft/s after 2000 °F (p.79–80, **Read**) is about speed, which rises all the way.
- At cone 10 the gas crosses the chamber's open section at 1.5 m/s, 5 ft/s (**Run**); from
  the inlets to the chimney's top it averages about 2.2 m/s, 7 ft/s (**Derived** from the
  path's velocities). Olsen's ideal is 4 to 5 ft/s. The model's air is an upper bound (the
  bed's resistance is left out), so over his figure is the side to be on.
- At cone 10 it keeps 149, 193, 228 and 145 kW at air ratios of 0.8, 0.9, 1.0 and 1.2,
  against 135 kW lost: it holds its heat fired any of these ways.
- Its height matters most: 5, 8 and 12 ft draw 698, 866 and 1,051 kg of air an hour at cone
  10. Its wall's thickness makes no difference in the first hour and little warmed through.

**Kähler's salt kiln** (11 ft, 9 × 7 in inside, 4½ in firebrick; forced-air burners; Run).

- A narrow tall flue: warmed through, the gas enters at 1285 °C, averages 1052 °C and leaves
  at 832 °C. Cold, a minute after the gases reach it, it leaves at 534 °C.
- The chimney's lift over the path's losses is 17.3 Pa at the rating, warmed through; with
  the gas uncooled the report gave 17.9. With the gases 100 °C above the room and the brick
  cold it is 5.6 Pa, where it gave 6.7. The change is small at a high heat because gas at
  830 °C is already nearly as light as gas at 1285 °C: cooling costs a chimney most when its
  gas is cool to begin with, a small fire in a cold kiln.

## 6. Software looked at (2026-12-06)

| Tool | What it is | Verdict |
|---|---|---|
| EN 13384-1 (2015+A1:2019; a prEN 13384-1:2025 is out) | the European method for a chimney's thermal and fluid dynamic calculation: theoretical draught, pressure resistance, flue-gas temperature, for one appliance | **Snippet only**: a priced standard; its contents list was seen, not its text. No open implementation was found. Its commercial calculators are for appliances with a rated output and flue temperature, which a kiln is not |
| A physics-based real-time simulation of a room heater's natural draft (Springer, Biomass Conversion and Biorefinery, 2019) | heat transfer and fluid mechanics with no calibration, in LabVIEW | **Snippet only**; not open code. The same kind of model as this one |
| Richter et al., a three-zone model of a wood-fired hydronic heater | gas and char combustion and heat transfer | **Snippet only**; not open code |
| NIST Fire Dynamics Simulator; OpenFOAM | open CFD; FDS has been run on a wood stove and its chimney | not proposed here at first, as in `thermal-software.md` §13 (a firing of hours is far from a CFD run's reach). **Taken up the same day at the owner's word**, as the check on this model and for what it can't see: `fluid-dynamics.md` |
| Cantera, fluids, ht, Bordbar's set, the project's transient wall | already adopted (`thermal-software.md`, `cantera-tespy-review.md`, `heat-libraries.md`) | **used**: every part of §2 and §3 |
| Engine v2's zone model (`v2.heat.zone`, `firing`) | zones on SUNDIALS IDA, radiation by ray tracing, the stoker's fuel apart from the draft's air | the fuller model, built from the design format. It too takes the chimney's gas at the last chamber's temperature (`from_spec.py`: the stack an alias of the last zone). A chimney zone with its own walls belongs there next |

## Not found / not read

- EN 13384-1's own text and its coefficients.
- A measured gas temperature up any brick kiln chimney through a firing, to check §5 against.
- A measured air ratio through a wood kiln's firing (`firebox-efficiency.md` §6 has the same
  gap).
- A kiln flame's soot, for its radiation.
- The 2019 chimney paper and Richter et al. at the page.
