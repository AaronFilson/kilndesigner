# More kilns, sooner: a plan from ten days of modelling

> **2026-12-12 Update:** Round 2 ([fluid-dynamics-pilots-r2.md](../research/fluid-dynamics-pilots-r2.md)) **permanently retired NIST FDS 6.11.2** in favor of the zero-Docker **`R2-5` + `R2-4`** stack (2.5D arch-weighted `scikit-fem` + `Embree` WSGG + `Cantera` PSR + `CellWall` + `SUNDIALS IDA` + Arrhenius Orton Cones + low-$Re$ $K(Re)$ + Morris screen). Stage 0.2/0.3/2.5 FDS tasks and Decision 4 are superseded; Stages 0.1, 0.4, 1 (unified setting), 2.1–2.4, 3 (families), and 4 (surface integration) are folded into milestones **`U1–U5`** in [02-plan.md](02-plan.md).

Written 2026-12-11, at the owner's asking: sort through what was learned, research how others
use these tools, how sure the output can be, what other tools would help and how the ware,
shelves and posts can become variables, then "make a plan for digesting this feedback and
getting more work done faster to model more kilns and speed up delivery of a useful kiln
designer."

Built on `scratch/reports/Kiln modelling practice tools and ware.md` (the research, with its
sources and their marks; its notes are beside it under `scratch/research_notes/`) and on
`scratch/reports/Judging FDS kiln setups by theory.md`. Section numbers below (§) are that first
report's. Sizes are estimates unless a step says where its figure comes from.

How to read it: the stages are in the order to do them. Each step names its check. Four
decisions are the owner's and are listed at the end; nothing in stages 0 to 2 waits on them.

## What the ten days say

- **Six kilns in ten days** (2026-12-02 to 12-11): about a day each for the Skutt, the Kähler
  and the two Olsen 50s, two and a half for the groundhog, four for the fast-fire (§1; the
  days are worked from commit dates, there is no time log).
- **About a third of the time and some 60 machine hours went into FDS, and no FDS run changed
  a number the 1-D engine prints** (§1). What FDS did change came through the owner's answers
  (the ware as pieces, the door centred), one tool fix (`fireboxes=own`), one question closed
  (`open-850`) and one wrong conclusion withdrawn (the slower firing).
- **Nobody publishes FDS on a kiln or stove checked against measured flow** (§2). Stove and
  furnace modellers set the air from a measurement or tune to one. The one 1-D chimney model
  set against measurement matched the draft to under 1 Pa with nothing tuned, provided it kept
  the chimney's stored heat and wall loss, which this project's `chimney.py` is built to do.
- **What FDS can be trusted for here** (§3): the absolute air to about a factor of 1.5; a
  difference between two designs above about 5 %, if both cut their openings alike and the
  flame stays put; heat to the ware to a factor of 2; where the flame burns, in kind only.
- **The setting is held three unrelated ways** (design2's fields that nothing reads, the web
  layout's unsourced constants, each resolved kiln's own classes), its weight does not follow
  its parts, and no post exists anywhere (§5).
- **A resolved kiln reaches a user only through the CLI**, and `02-plan.md` does not mention
  resolved kilns at all (§1). Each is a reproduction of one reference, not a kiln from a spec,
  and neither first user's kiln is among them.

So the time to win back is in three places: FDS runs that could not change anything, work done
again by hand for each kiln, and a setting that has to be re-made for each kind.

## Rules for FDS from here

FDS stays, for what only it shows: where the heat lands on the ware, what a change of shape
does to that, and tests of a physical reason the owner gives. It stops being a check of the
1-D model's air.

1. **No run without a line written first**: the decision or number it could change, and the
   result that would change it. If no result could, the run is not made.
2. **Pairs only, cut alike**: one change, the same grid at the openings, the same seed. A
   difference under 5 % of the whole kiln's figure, or under 1 kW on a file or a row, is noise.
3. **A budget**: one night's queue for a new kiln, more only by rule 1.
4. **Every run goes in a registry** (stage 0), with its hours and what it settled.
5. **Dropped from `12-08-26-fluid-dynamics.md`**, with the reason: the fine-grid kiln runs
   (B1 and B2 "Then") and the 36-cell plain stack, since a sharp entry wants some 200 cells
   across; C3 to C6, since no record here can tell a few per cent apart; A5, which is speed
   only; D6's tracer half. Kept: C8, as ducts (stage 2); stage E's maps for a potter.
6. **The thick-opening run at Reynolds number 1000 is withdrawn too.** I proposed it this
   morning in place of the stack run. Whether the handbook's constant is low at the kilns'
   Reynolds numbers is a question for the measurements and the handbooks (stage 2, step 2.1),
   not for another model.

## Stage 0: put the record straight (half a day)

**0.1 Correct the stale statements** listed in the report's §8 (the hosting line and the
missing resolved kilns in `02-plan.md`; `process.md`'s "not done yet" and "still open" lines
that are done; the plan lines that were answered; the two paths in `CLAUDE.local.md`).
- Check: each row of §8 either changed or marked "stands, because".

**0.2 Mark the FDS plan** with rule 5's dropped steps and their reason.

**0.3 An FDS run registry**: one row a run (case, kiln, date, cells, seed, hours, the line of
rule 1, what it settled, superseded by), filled back from the record for the runs so far.
`fds.py read` adds the row. The stage-B test cases get the same shape FDS's own project uses:
one row a check with its expected value, source, reading and tolerance, and a test that reads it.
- Check: the registry's hours add to within a fifth of the 60 worked out in §1, or the
  difference is explained.

**0.4 Two templates**, from what is redone by hand each kiln: the brief for a reading agent
that drafts a figure ledger from the crops, and the form of a question to the owner (what each
source shows, each unknown, what it changes).
- Check: the next kiln's ledger starts from the template and the owner's first round has
  fewer questions than the fast-fire's.

## Stage 1: one setting, as parts (three to four days)

The setting becomes one model used by every resolved kind, later by the web layout, with
design2's fields as its record.

**1.1 The parts.** A `Setting` of shelves (size, thickness, material, weight), posts (section,
height, a shelf's count), layers (plan, first height and what carries it, pitch), ware as
pieces (shape, size, count, spacing, weight), and clearances (sides, front, back, top). The
table of §5 gives each variable's unit, what uses it and the values the sources support.
- Check: the groundhog and the fast-fire re-expressed in it build the same solids and print
  the same heat and draft as today, within the tests' tolerances.

**1.2 Weight follows the parts.** The shelves' weight is the laid shelves times one shelf's
weight; the ware's is its pieces'; a design that states both a weight and pieces that disagree
is refused with the two figures.
- Check: `bag_wall.rows: 4` on the fast-fire changes the heat model's shelves with no second edit.

**1.3 The ware's own surface.** Its emissivity is its own labelled choice inside the sourced
0.52 to 0.77, not the brick's 0.93.
- Check: the report lists it; the change in each kiln's firing is printed once and recorded.

**1.4 The web layout's constants** (`v2/schedule.py`: 0.45 kg a post, 320 kg/m³ of ware, 0.22 m
between layers, four posts a shelf) are replaced by the sourced bands or labelled as choices.
- Check: none of the four is left as a bare number; the web's figures for one catalog kiln
  are compared before and after.

**1.5 Ware in the fast-fire**: pieces on its shelves in the solid, the heat model's faces, the
drawing and the FDS case. This needs sizes (decision 3).
- Check: the bill counts the pieces; `fds.py case` cuts them; the report no longer says "no
  ware is cut".

**1.6 Standard settings**, each a named set of labelled choices, not a measured load: the
fast-fire's (Olsen pp.141-142), a gas downdraft's (a maker's manual and Olsen p.151), pieces
in rows (the groundhog's), an electric kit's; each at a light, middle and heavy load. With a
table of what each does to firing time and fuel, by `sweep.py`.
- Check: one line in a design file changes the setting; the sweep's table is in the report.

**What only the owner can supply** (cheapest first; each is recorded as the owner's
measurement, with its date): the weight of one post and one shelf of each kind in the studio;
the weight and size of a board of typical ware (mugs, bowls, a jar) bisqued and raw; how many
pieces go on a 12 × 24 in shelf. No source found gives any of these (§6).

## Stage 2: know which choices matter (two to three days)

**2.1 A band on every opening's loss.** `fluids` is already a dependency and gives each entry,
contraction and exit by several handbooks. The working prints the spread beside Idelchik's
value, and the Reynolds number each opening runs at.
- Check: the fast-fire's and the groundhog's air printed at the band's two ends.

**2.2 Rank the choices.** A Morris screen of the 1-D firing through `sweep.py` (SALib, pyDOE3;
about 90 runs of seconds each), with the ranked choices in the report. This closes
`process.md`'s "a choice is listed but not ranked".
- Check: run twice with different seeds, the top five are the same.
- Use: questions to the owner are asked in that order, and choices at the bottom are not asked.

**2.3 Say how sure.** Each reported figure carries one of two marks (§3): confidence, for an
absolute; likelihood, for a comparison. An input set to match a record (`fuel=0.84`) is printed
as "set to match the log", apart from what the model predicts.
- Check: no figure in a resolved kiln's report is without its mark.

**2.4 The chimney against a measured one.** The stove chimney of the report's §2 (three
firings, draft to under 1 Pa by a model of the same kind) through `chimney.py`, if its inputs
can be rebuilt from the paper and its data set.
- Check: stated before running: mean error under 2 Pa passes; over 4 Pa sends the chimney
  model back for a look. Between the two, record and go on.

**2.5 Openings as ducts in FDS** (C8). The thick-wall test recut with the opening as a duct
carrying the handbook's loss, cold and with gas at 1000 °C; if it holds, one fast-fire pair.
- Check: ruled out if the flow misses the handbook's by more than the seed noise, or if gas
  comes in at the wall's temperature. If it holds, FDS's kiln shares the 1-D model's openings
  and what is left to compare is the chamber and the chimney.
- A day and one run; after 2.1 to 2.4, since it serves FDS only.

## Stage 3: kilns as families (the speed-up itself)

`process.md` already says what would speed up the remaining kilns most: one class for each
family, so that a kiln in a family that exists is a file and a ledger, not code.

**3.1 Count what the six kinds already cover.** For each of the 52 reference kilns in
`examples/design2/`, which of `build.KINDS` could build it, and what it lacks.
- Check: a table, kiln by kind, in the repo. It sets the order of 3.2.

**3.2 The next kiln is a family from a spec** (decision 1), built with stage 1's setting and
stage 0's templates, and timed.
- Check: a second kiln of that family, from a different source, is a file and a ledger and
  takes a day or less. If it takes code, the family was drawn too narrowly; fix that before
  the third.

**3.3 A day's budget for a kiln in a family that exists; three for a new family.** Time over
budget is written down with its cause, as `process.md`'s "what didn't" rows are now.

## Stage 4: reach a user

**4.1 Write the resolved kilns into `02-plan.md`**: what they are beside design2 and v2, and
which of the two carries the product (decision 2).

**4.2 One surface first**: the MCP server's tool to build a resolved kiln (report, sheet,
solid), since it is the thinnest; then the API and the web page.
- Check: an assistant can build each of the six from its file and change its setting.

## What this should buy

Estimates, to be checked against the registry and the budget of 3.3: FDS from a third of the
time to under a tenth; a kiln in an existing family in a day, against two and a half to four
for the last two; a change of setting in one line, where taller ware or a fourth layer on posts
cannot be said at all today.

## Decisions for the owner

1. **Which kiln next.** Recommended: a wood or gas downdraft with a chimney, as a family, for
   the off-grid client of `02-plan.md`: the groundhog's and the fast-fire's chimney and fire
   carry straight over, and "the chimney does all the work" is the part now best checked. The
   other choice is the owner's own cross-draft hybrid, which needs the elements and the dome
   that no resolved kind has.
2. **Which engine carries the product**: the resolved kinds (the `v3` line), with design2 as
   their record, or v2 fed from design2 as `02-plan.md` still says. This plan assumes the
   first and loses stage 4 if it is the second.
3. **A standard load**: the pieces and weights of stage 1's list, or leave the ware as a
   weight until they are measured.
4. **Rule 5's dropped FDS steps**: strike them, or keep any the owner still wants run.

## Not in this plan

- More FDS accuracy for its own sake: finer grids, the radiation settings, another solver
  (OpenFOAM was looked at and put aside: a week to set up, and published checks of it on a
  sudden contraction are no better than the handbook).
- Cloud computing: about $7 to $10 a three-million-cell case by list prices, and only worth it
  if such cases come back.
- A flue oxygen reading and a draft gauge reading at a logged damper setting, on any kiln the
  owner fires, remain the measurements that would tighten the most (the earlier report's §7).
  They are the owner's to make when a firing allows.
