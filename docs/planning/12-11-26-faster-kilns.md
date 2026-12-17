# More kilns, sooner: a plan from ten days of modelling

> **2026-12-13 Update:** Round 2 ([fluid-dynamics-pilots-r2.md](../research/fluid-dynamics-pilots-r2.md)) retired NIST FDS 6.11.2 in favor of the zero-Docker **`R2-5` + `R2-4`** physics stack in `core/`, passing all **52 / 52** reference firing benchmarks (`v2/benchmarks.py`). Milestones `U1–U4` ([02-plan.md](02-plan.md)) shipped in PRs #36–#39 (`v2/resolve.py` provenance choices, `v2/synthesize.py`, API/Web/MCP exposure of `kilndesigner.resolved` via `resolved/surface.py`, Cloud Run headless OpenCascade hardening, and the 85-spec `v2/geometry.py` 2D/3D fallback cleanup). Visual inspection on 2026-12-13 settled Decision 2 for geometry & plans: OpenCascade brick-by-brick models (`kilndesigner.resolved` + `laid.py` + `drawing.cut`) meet the buildability bar, whereas parametric 2.5D summary extrusions (`v2/geometry.py` + `mesh3d.ts`) top out at fallback-preview quality. See [Session Lessons & Complete 52-Kiln OpenCascade Roadmap](#2026-12-13-update-session-lessons--complete-52-kiln-opencascade-roadmap) below for the completed Stage 3.1 52-kiln taxonomy, Stage 1B shared kernel primitives, and 5-wave rollout.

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

---

## 2026-12-13 Update: Session Lessons & Complete 52-Kiln OpenCascade Roadmap

### A. What Closed in PRs #36–#39 (2026-12-12 to 2026-12-13)

- **FDS time sink eliminated (superseding Stages 0.2, 0.3, 2.5 & Decision 4):** In-repo `R2-5`/`R2-4` (`v2/heat/{fem25d,cantera_psr,cones_kinetic,loss_bands}.py`) replaced FDS across all 52 reference firing benchmarks (`v2/benchmarks.py`), winning back the ~1/3 modeling time and ~60 machine-hours previously spent on FDS runs.
- **`resolved` CAD live on every surface (closing Stage 4.2):** `core/src/kilndesigner/resolved/surface.py` exposes all `schema: 3` solids, tessellated 3D B-rep meshes, `drawing.cut` SVG sheets, and choice ledgers to FastAPI (`/api/v2/resolved/*`), React (`ReferenceBrowser.tsx` `Brick-by-Brick CAD (schema: 3)` tab + inline `Brick CAD 3D` / `CAD Sheet` buttons), and MCP.
- **Cloud Run & Docker OpenCascade production hardening (PR #38):** `ocp-novtk` / `build123d` runs reliably in headless Linux containers once X11/GL shared libraries (`libgl1`, `libxrender1`, `libxmu6`, `libxi6`, `libfontconfig1`) are present in `Dockerfile`, `resolved.build` is imported lazily (`surface.py:_build_module`) to keep cold boot fast, matplotlib uses standalone `Figure()` (`FigureCanvasAgg`) rather than `pyplot`, and `scripts/cloud_run_smoke.py` gates CI/deploys on `/api/v2/resolved`, `/mesh`, and `/sheet.svg`.
- **Provenance UX pattern proven (`*` chosen vs. printed):** Distinguishing printed dimensions (`#1d4ed8`) from explicit choices (`#9a3412` with `*` + provenance ledger, toggled via `"Complete unprinted parts (*)"`) lets the UI render a complete kiln by default while keeping primary-source honesty one click away.

### B. Why OpenCascade Brick-by-Brick Carries Geometry & Plans (Settling Decision 2)

- Owner review after the 85-spec `v2/geometry.py` + `KilnDrawing2D.tsx` + `mesh3d.ts` upgrade (PR #39): *"The open cascade brick by brick kilns look ok. The other ones are still not good, but less horrible."*
- Three structural reasons parametric summary-extrusion (`v2/geometry.py`) hits a hard ceiling:
  1. **Separate 2D/3D code paths vs. cutting one 3D solid:** Independent SVG, Three.js, and DXF projections from summary numbers inevitably drift at wall corners, arch haunches, door reveals, and stepped partitions; `resolved/drawing.py:cut` slices every 2D view directly from one watertight OpenCascade `Solid`, so views cannot disagree.
  2. **Monolithic wall slabs vs. laid masonry (`resolved/laid.py`):** Extruded slabs conceal unbuildable masonry. Laying courses of standard 9 in / HarbisonWalker shapes (`v2/bricks.py`) enforces `laid.overlaps` (no colliding bricks), `laid.unsupported` (catches missing flue/door lintels and insufficient shelf bearing), `laid.stacked` (broken joints course-to-course), skewbacks with a proper wall lip (avoiding Olsen Fig. 2-38 inner-edge springing), and `laid.bill` checked against printed brick counts.
  3. **Real hardware and site parts (`resolved/steel.py`):** Angle-iron buckstays, rails, hinges, latches (`solid.pieces` connectivity + `probe.py` overall envelope check), clay flue liners, rowlock doors, grates, and earth/stone buttresses turn a diagram into buildable plans.
- **Role split:** `v2/geometry.py` + `mesh3d.ts` stays as an instant zero-OpenCascade fallback preview for unmodeled specs and sub-second synthesizer scrubbing. **`kilndesigner.resolved` (`schema: 3`) is the target CAD & plan engine for all 52 reference kilns and for synthesized user designs.** Whenever `RESOLVED_TO_DESIGN2` maps a catalog kiln to a `resolved` model, `ReferenceBrowser.tsx` should default to `Brick CAD 3D` / `CAD Sheet`.

### C. Seven Geometric & Domain Lessons from the 85-Spec Audit

Every new `resolved/` family must handle these seven patterns uncovered across the 52 reference kilns:

1. **Gable / spandrel wall top vs. vault springline (`spandrel_top_z != spring_z`):** End walls, partition walls, and front piers routinely rise past the arch springing to `z_crown` or higher (`bidai`, `kawaii`, `fast-fire`). Equating wall height with `spring_z` collapses vaults into flat slabs (`rise = 0`).
2. **Shared inter-chamber partitions (`WallSpec`) vs. 4-sided chamber boxes — and architectural `Solid` vs. 1D `thermal_equivalent_spec`:** Stepped/tandem chambers share one partition wall pierced by floor-level transfer flues (`laid.without` + lintel/arch), while floor steps must leave vertical room below the lower vault's springing for those flues (`kitade-tojilo`, `bidai`). Never distort architectural part hosts (e.g. `stoke-anagama` hosted inside `door-anagama` on `fireworks-edmonton`) or attach synthetic chimneys to open/rear-exit kilns just to satisfy 1D draft paths—keep 1D reductions strictly in `thermal_equivalent_spec`.
3. **Substructures, hillside earth banks & moving hearths (`posts` & `movings`):** Climbing and buried tube kilns sit on stepped or sloped `hillside` earth banks (acting as both structural buttress and buried-wall thermal boundary), car/envelope kilns split fixed tracks/hearths from rolling `car-deck`/envelope assemblies (`olsen-kit-50`, `kaneko-car`, `electric-car-45`, `blakebrough-tasmania`), and downdrafts sit on raised hearth slabs or channelled foundations.
4. **Firebox diversity beyond axial boxes:** Must cover D-plan `semicircular-front` fireboxes (`bidai`), stepped internal firebox pits under one continuous vault (`meaders-*`, `groundhog-basic`, `ellington-new-hog`, `anagama-hole`), under-floor S-channels (`fast-fire*`, `phoenix-*`), transverse side-stoked troughs/dogi (`kyoto-climbing`, `suzuki-kyoto`, `tobe`, `kitade-tojilo`, `blakebrough-sturt`), arched coal fireboxes with ash pits (`kato-coal`, `singh-coal`), and vaulted sub-chambers (`miravet`, `falcone-pompeii`).
5. **Chimney & exhaust taxonomy:** Full-width multi-flue rear channel walls (`bidai`'s five `9"×9"` flues across `73"`, `meaders-*` slot chimneys), multi-frustum bottle cones (`breda-bottle`), dual rear stacks (`la-borne`, `olsen-three-chamber`), crown key-brick exit slots under damper slabs with no stack (`olsen-kit-*`, `kaneko-car`, `updraft-test-*`), shard-covered/open-top updrafts (`singh-lowfire`, `moveros-umbrella`, `ninodaguia`), and chimneyless rear-exit climbing kilns (`tamba`, `suzuki-kyoto`, `tobe`).
6. **True 3D opening hosts & cut-plane vs. off-plane projection:** Openings live on vault flanks with radial `bearing` (salt ports, side stoke holes), `ring` patterns on domes/cones (`breda-bottle`), partition walls, chimney bases, bag walls, and nested inside bricked doors. Section planes cut voids where intersected (offset ½ in off centre lines where brick joints meet, per `process.md`) and project off-plane openings dashed.
7. **Asymmetric, lofted & revolved vaults:** Teardrop plans with offset `x_crown` cast domes (`conrad-teardrop`, `bae-gilgama`), multi-station tapering tubes (`tamba`, `anagama-hole`, `ellington-new-hog`, `la-borne`, `kannofen`), `spans: along` arches (`bowen-mountain`), revolved domes/bottles/muffles (`breda-bottle`, `singh-*`, `miravet`, `ninodaguia`, `moveros-umbrella`, `kenzan-muffle`), and intersecting groin vaults (`fireworks-edmonton`, `church-skaelskor`).

### D. Stage 1B — Shared `resolved/` Kernel Primitives Before Family Fan-Out

Upgrade shared modules once so new families (and the 4 existing monolithic models `kahler-salt`, `olsen-50-car`, `olsen-50-patent`, `meaders-groundhog`) lay real bricks rather than extruded wall blocks:

- **`resolved/laid.py`:** Multi-wythe header/stretcher bonded walls (`9 in`, `13½ in`, hot-face + backup IFB), `laid.wall_courses` running-bond helper with opening cuts, gable spandrel courses clipped below an arch's extrados, arched openings & vault rings (`laid.arch_ring` + lipped skewbacks from `v2.bricks` HarbisonWalker mixes), circular & conical dome rings (`laid.circle_ring`, `laid.dome_ring` from A.P. Green & Norton Table 155), and stepped foundation courses.
- **`resolved/solid.py`:** XCAF STEP part metadata (`KilnPart` attaches `bd.Part.label = part.name` and `bd.Color` from `PART_COLORS[part.kind]` so `.step` exports carry full names and material colors into OpenCascade/GemCAD), `along_profile` / `cylinder_at` / `AsymmetricArch` (`x_crown` two-quarter-ellipse vaults), `loft_vault` (multi-station & asymmetric `x_crown` sections), `revolve_profile` (round chambers, domes, bottle cones, muffles), `groin_vault` (boolean crossing tubes), and `hillside_bank` (stepped/sloped earth solid cut cleanly around buried masonry).
- **`resolved/setting.py` (Stage 1 unified setting):** Parameterized shelves, posts, layers, ware pieces (emissivity `0.52–0.77`), and rowlock/bag-wall supports shared across all `build.KINDS` and `v2`.
- **`resolved/drawing.py` & `scripts/modeling/ingest.py`:** Automated sheet label bounding-box clash detection (`drawing.label_clashes(fig) == []`), broken-axis foreshortening for tall stacks and 120–150 ft tubes (`tamba`), `*` choice callout styling, and `ingest.py` (`<1 s` `design2` -> `schema: 3` dossier compiler listing printed facts, disagreements, and `not_given` fields).
- **Physical Completeness — All Ports, Spy Holes & Hardware:** No finished `schema: 3` kiln is an unpierced shell; every model must physically cut and build all air/stoke mouths, side stoke ports (`aizashiguchi`) with plugs, witness-cone door spy holes with plugs, radial vault spy/vapour/flame holes, grates, flame-diffusing piers, transfer/exit flues, arched doorways, chimney channels/caps, setting furniture, and connected steel bracing.

### E. Stage 3.1 — Complete 52-Kiln Coverage Table Across 7 OpenCascade Families (+ `round-electric`)

Four of the 52 built reference kilns already have `schema: 3` models across five files in `examples/resolved/` (alongside `skutt-km-1227-3` on `round-electric`); **48 reference kilns** remain (`9 + 4 + 7 + 11 + 11 + 8 + 2 = 52`), plus the author's `pnw-hybrid-crossdraft`:

| # | Family (`resolved/` module) | Refs (Done / Rem) | Done | Remaining Reference Kilns (+ Extra) | Key Capabilities Needed |
|---|---|---|---|---|---|
| 1 | **`updraft`** (`updraft_box.py`, `updraft_car.py`) | **9** (1 / 8) | `olsen-kit-50` (`olsen-50-car`, `olsen-50-patent`) | `olsen-kit-16`, `olsen-kit-24`, `olsen-kit-100`, `updraft-test-1`, `updraft-test-2`, `updraft-test-3`, `updraft-test-4`, `kaneko-car` | Convert `updraft.py` walls/arch to `laid.py` courses; perimeter + floor burner option (`olsen-kit-24`); overhead I-beam trolley door & 4-wall floor burners (`kaneko-car`); sliding end doors (`olsen-kit-100`). |
| 2 | **`fast-fire`** (`fast_fire.py`) | **4** (1 / 3) | `fast-fire` (`olsen-fast-fire`, brick-by-brick) | `fast-fire-anderson`, `phoenix-wright`, `phoenix-nh` | Parameterize under-floor channel count (single vs. S-pair), cross-draft vs. downdraft exit (`phoenix-wright`), rectangular wide flue (`phoenix-nh`), and flat rowlock vs. sprung arch roof. |
| 3 | **`box-downdraft-crossdraft`** (generalizing `box_gas.py`) | **7** (1 / 6) | `kahler-salt` | `bowen-mountain`, `olsen-crossdraft-36`, `olsen-oil-drip`, `kato-coal`, `blakebrough-tasmania`, `electric-car-45` *(+ User #1 `pnw-hybrid-crossdraft`)* | `laid.py` courses + steel frame on `box_gas.py`; `spans: along` end-sprung arch (`bowen-mountain`); bowed walls + twin arched coal fireboxes/ash pits (`kato-coal`); rolling fiber-mesh box on track over fixed 15 in IFB hearth (`blakebrough-tasmania`); `elements.py` wall grooves on a car box (`electric-car-45`) and castable dome + elements + door burners (`pnw-hybrid-crossdraft`). |
| 4 | **`tube-and-groundhog`** (generalizing `groundhog.py`) | **11** (1 / 10) | `meaders-david` (`meaders-groundhog`) | Groundhogs: `groundhog-basic`, `meaders-cheever`, `ellington-new-hog`. Tubes & teardrops: `anagama-hole`, `tamba`, `bae-gilgama`, `la-borne`, `hollyweird`, `conrad-teardrop`, `kannofen` | `laid.py` vault/wall courses; T-post door & rubble banks (`meaders-cheever`); `solid.loft_vault` multi-station tapering/sloped tubes + buried `hillside_bank` + flank stoke/side-door rings (`tamba`, `anagama-hole`, `ellington-new-hog`, `bae-gilgama`, `la-borne`, `kannofen`); internal step + secondary side firebox (`hollyweird`); necked teardrop plan + asymmetric `x_crown` cast dome (`conrad-teardrop`). |
| 5 | **`climbing-chambers`** (`climbing.py`) | **11** (2 / 9) | `bidai`, `kawaii` | `fujiwara-bizen`, `chappell-domura`, `olsen-three-chamber`, `kitade-tojilo`, `blakebrough-sturt`, `kyoto-climbing`, `suzuki-kyoto`, `tobe`, `hotchkiss-raw-clay` *(+ `olsen-two-chamber` design)* | Stepped `hillside_bank`, shared `Wall` partitions with `laid.without` transfer flues, `across` vs. `along`, side-domed (`side_drops`), pointed/catenary/sprung vaults, gable spandrels separate from springlines, D-plan / dogi-himitsu / transverse side-trough fireboxes, and `full-width-back` / single / dual / rear-exit exhausts. |
| 6 | **`round-and-bottle-updraft`** (new `round_fuel.py`) | **8** (0 / 8) | — | **Prototypes:** `breda-bottle`, `singh-coal`. **Siblings:** `miravet`, `falcone-pompeii`, `kenzan-muffle`, `singh-lowfire`, `ninodaguia`, `moveros-umbrella` | `laid.circle_ring` & `laid.dome_ring`, `revolve_profile` bottle hovel/cone, vaulted sub-chamber + perforated/domed upper hearth (`miravet`, `falcone-pompeii`, `ninodaguia`), concentric inner muffle (`kenzan-muffle`), and partial shard lid (`singh-lowfire`, `moveros-umbrella`). |
| 7 | **`crossing-vault`** (new `crossing.py`) | **2** (0 / 2) | — | `fireworks-edmonton`, `church-skaelskor` | `solid.groin_vault` intersecting anagama + groundhog barrels/cast dome, nested stoke port inside bricked anagama door, rear chimney. |

### F. Execution Order (5 Waves) & Per-Kiln Quality Bar

1. **Stage 1B first:** Land shared `laid.py`, `solid.py`, `setting.py`, and `drawing.py` primitives (and upgrade the 4 monolithic `resolved/` models so `kahler-salt`, `olsen-50-*`, and `meaders-groundhog` lay real brick courses).
2. **Wave A (`fast-fire` +3, `updraft` +8 -> 15 / 52):** Quickest siblings on already-working `build.KINDS` entries.
3. **Wave B (`climbing-chambers` led by `bidai`, +11 -> 26 / 52):** Highest structural payoff; settles shared partitions, stepped `hillside_bank`, D-plan firebox, spandrel separation, and `full-width-back` flues.
4. **Wave C (`tube-and-groundhog` +10 -> 36 / 52):** Groundhog siblings first, then `loft_vault` sloped/tapered tubes and teardrops.
5. **Wave D (`box-downdraft-crossdraft` +6 plus `pnw-hybrid-crossdraft` -> 42 / 52):** Box siblings including the author's castable-dome hybrid kiln.
6. **Wave E (`round-and-bottle-updraft` +8, `crossing-vault` +2 -> 52 / 52):** Revolved brick/dome/bottle kilns and intersecting groin vaults, followed by **`v2/synthesize.py` -> `schema: 3` resolved output** so newly synthesized kilns also build full OpenCascade brick-by-brick solids and cut sheets.

Every kiln follows [process.md](../modeling/process.md): starts from its verified `examples/design2/<id>.yaml` record + `owner-answers-*.yaml`, passes `figfit.py` / `photo.py` / `beside.py`, passes `laid.{overlaps,unsupported,stacked,bill}` + `solid.overlaps` + `solid.pieces` + `probe.py` extent checks, registers in `RESOLVED_TO_DESIGN2` (auto-promoting `/reference` to `Brick CAD 3D` / `CAD Sheet`), and passes `scripts/check.py` + `scripts/cloud_run_smoke.py`.

> **2026-12-16 Completion Note:** All **52 / 52** built reference kilns (plus **5** worked user/manufacturer variants = **57** `schema: 3` models across 19 kinds in `examples/resolved/*.yaml`) are now modeled brick-by-brick in OpenCascade, verified (`verify_pack.py` PASS across all 57), and mapped in `RESOLVED_TO_DESIGN2` / `ReferenceBrowser.tsx`. See [ADR 0020](../adr/0020-retire-design2-procedural-models.md) and [2026-12-16-design3-cutover-status.md](../reviews/2026-12-16-design3-cutover-status.md) for the phased cleanup of legacy procedural `design2` / `v2` geometry codepaths.
