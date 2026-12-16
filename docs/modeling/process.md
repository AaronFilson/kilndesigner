# Modelling a reference kiln: the process

How a published kiln becomes a resolved model (`kilndesigner.resolved`): a file in which every
value has a source or a labelled choice, a solid, a drawing with a legend, and a report of what
the physics says. Written after two kilns (the Skutt KM-1227-3 and the Kähler salt kiln) and one
restart. The second half records what worked and what didn't, so the next kiln starts from it.

The worked example is `kahler-salt-figures.md` beside this file.

## Design 3 Three-Command Workflow (ADR 0019)

For every new or updated kiln in `examples/resolved/*.yaml`, use the Design 3 canonical frame (`x` across width `-x` left / `+x` right, `+y` along draft, `+z` up) and run the three pipeline commands in order:

1. **Pre-modeling scan pack (`scan_pack.py`):**
   `uv.exe run --with pymupdf python scripts/modeling/scan_pack.py <kiln_id>`
   Generates `scratch/packs/<kiln_id>/dossier.md` (lossless `design2` extraction with axis-translation banner, `datums`, `answers`, untruncated `questions`, handedness audit, and `not_modelled` triage), stubbed `figures.yaml`, and isolated 520 dpi figure crops + pixel grids. Tag every `in-progress` vs `finished` figure and inspect all `HIGH` audit items before modeling.
2. **Envelope & fast solid pre-flight (`probe.py`):**
   `uv.exe run python scripts/modeling/probe.py examples/resolved/<kiln>.yaml [solid]`
   Verifies envelope closure, overlaps (`0`), full connectivity (`1`), and structural-core connectivity without overcoat/fill/bank/hillside (`1`).
3. **Full verification pack (`verify_pack.py`) + fresh-eyes review:**
   `uv.exe run --with pymupdf python scripts/modeling/verify_pack.py examples/resolved/<kiln>.yaml`
   Checks overlaps, connectivity, text & masonry sheet clashes, `figfit` overlays, `photo` brick-ruler checks, and camera-matched `beside-*.png` contact sheets before owner review.

## The steps

Each step ends with something written down. Don't start a step until the one before it is done.

### 1. Read the source before modelling anything

1. Find the pages: Grep the OCR cache (`scratch/pdf-cache/<book>/pNNN.txt`) for the kiln's name
   and for every figure number the text cites.
2. Read **every label** the OCR found on those pages. Labels are data: on the Kähler page they
   gave the burner type, the port-block material, the wall build and the chimney's height, none
   of which is in the running text.
3. Render each figure alone at 500 dpi or more (`pdf.py page <pdf> <n> 520 x0,y0,x1,y1`) and
   look at it. A whole page at 150–300 dpi is not enough to tell a hatched circle from a filled
   one, or which way an arrow points.
4. Read the photographs as carefully as the line figures (below). They show what the line
   figures leave out: the casing, the door and its hardware, the shape of the opening.
5. Read the construction chapter for each element the kiln has (arch and skewbacks, door, floor
   and flues, chimney, burner ports) before drawing that element.
6. **Look outside the book for the kiln's maker, before the ledger is written.** A kiln that was
   sold has a maker's page, a price list or a patent. For the Olsen 50 the maker's page prints
   the outside size, the shelf layout, the gas requirement and the shipping weights, and his
   design patent draws the frame, the door's hinges and its latches; none of it is in the
   book, and it was found only after the model was built. Search for the maker's site and for
   patents under the designer's name (a design patent is all drawings). Record what is found
   in `docs/research` with its address and the date read; what it prints goes in the ledger
   beside the book's. **Where a printed figure and a reading or a rule's result disagree, the
   printed figure is taken** (the owner, 2026-12-05: "the extrapolation was good but not as
   good as a printed value"). The reading stays in the ledger as what it was, the difference
   is reported, and the step that produced it is looked for (below, "set against the print").
7. **A kit is one of a family: put every size's printed figures in one table and look for the
   pattern.** The Olsen kits' outsides are their shelves' layout and 24 in more each way, all
   six; five of six stack 4 ft high; their gas figures are burner ratings added up. One kit's
   line alone showed none of that.
8. **Close the envelope by arithmetic before any solid.** Outside less setting is twice the
   wall and the space beside it; the height is the stand, the floor, the setting, the arch.
   Write each sum in the ledger with what is left over. For the Olsen 50 the plan closes on
   the maker's 5 × 6 ft with Table 1-12's wall and Olsen's least spaces, and the height closes
   on 6½ ft only without the photograph's arched door: a question for the owner that the
   arithmetic raised and no figure did.

#### Reading a photograph

A photograph prints no sizes, so everything taken from it is a choice; but it settles shapes and
places that a section can't. For each one, write down in the ledger file:

1. **Where the camera stands**: which faces show, which are hidden, and which edge of the
   picture is cut off. Take sizes from the side nearest the camera's axis.
2. **A scale from something already known**: the opening's printed width, a spy-hole spacing.
   Check it on the other axis with a second known size before trusting it.
3. **The outline first**: is the top flat or arched, where does each part stop against its
   neighbour (the door's top against the kiln's top), what is square and what is rounded.
4. **Bands and marks**: a change of colour is a change of material or a surface something sat
   against. The clean band round the Kähler opening is the door's seat; the dark band over it
   is steel.
5. **Count the hardware**: hinges, clamps, handles, plugs. A row of plugs gives the holes'
   count and spacing, and through them the door's height.
6. **Say what it can't give**: thicknesses, anything behind a face, materials.

Then ask of each part "what does it sit on, and what stops it?" The first Kähler door lapped
4½ in over the crown because that was the one number to hand; the photograph showed it stops
short of the top.

#### A kiln known only from a photograph: the brick is the ruler

The Olsen 50 car kiln (Fig. 6-61) has no drawing and one printed size. It took eight rounds
with the owner because the first readings came off a coarse scan and guessed at the brick.
What settled it, in the order to do it next time:

1. **Get the sharpest image before measuring anything.** Ask the owner for a phone photograph
   of the page if the scan shows brick joints as mush. Off the scan the jamb read 12 in wide,
   the courses 3 in and the arch's rise 3¾ in; off the photograph 9 in, 2½ in and 4½ in.
   Images must be inside the repo to be read (`scratch/<kiln>/`).
2. **Rule a crop and read pixels, don't eyeball.** `scripts/modeling/photo.py grid <image>
   <out.png> x0 y0 x1 y1 [step] [zoom]` writes a crop with a grid in the image's own pixels.
   Keep crops small (about 600 px a side at zoom 2 or more); one crop a feature: each jamb,
   the sill, the arch.
3. **Find a brick laid level and whole: its long side is 9 in.** Confirm it twice: a header
   course beside it (two 4½ in ends), and a row of several (the sill). Write the marks into
   `docs/modeling/<kiln>-readings.yaml`.
4. **Work the readings with `photo.py measure <readings.yaml>`**, never by hand. It gives each
   ruler's scale, tests a row for equal bricks (a cross-ratio of 4/3 holds in any perspective),
   and shows which way the row grows, which is the side the camera stands on.
5. **Level lengths are shortened by the viewing angle; upright ones are not.** So a level
   ruler gives an upper bound on a course's height, and each candidate brick (2½ in, 3 in,
   with a joint) either implies a viewing angle or is impossible. This is what ruled out 3 in
   courses. Check the angle a second way: the depth of a reveal seen through the opening.
6. **Count, then multiply.** Courses from sill to springing, bricks round an arch. A count
   times a standard size beats a scaled length, and a standard series must fit every count at
   once (here: 15 courses, 19 arch bricks, a 9 in ring, Olsen's No. 1 arch).
7. **A ruler only sizes what lies in its own plane.** The sill stands forward of the face, so
   the opening read 35 in by the sill's scale though the two are the same width.
8. **Read each shape from its clear side.** The arch's seat read 43° at the left, where the
   open door and its shadow cover the end, and 27° at the right, which is the arch's own joint.
9. **Build the first solid early and put its front view beside the photograph**
   (`scripts/modeling/beside.py`). The first comparison showed the arch was wrong at once.
10. **The owner's statements outrank readings, and a reading that disagrees is reported, not
    applied.** Say what was measured, what it would change, and wait.
11. **Set the model against the photograph with `photo.py check <readings.yaml> <design.yaml>`
    whenever a size changes.** The readings file's `model:` list says what the design makes of
    each reading. Always record one span no model size was built from, best the outside
    corner: a model built outward from one reading (the opening, then a clearance someone
    stated, then a table's wall) can pass every reading it was built from and still miss the
    photograph's own corner. The Olsen 50's first model put the corner 16¼ in from the opening
    where the photograph has 14¼ in; nothing compared the two until the maker's page showed
    the kiln 8½ in too wide.
12. **A level ruler rules out an upright size, and that holds against a printed figure too.**
    The maker's 50 cu ft setting needs a door 49⅞ in to the springing; the photograph allows
    42.9 in at most. `photo.py check` prints that as "TOO TALL". It is reported, the printed
    figure is taken, and the ledger says the photograph's kiln and the page's kit differ there.

What to ask the owner at the start, because a photograph can't give them: the wall's layers,
which parts are mortared, how the door and its frame close, and what a face hides behind it
(how much wider the chamber is than the opening: the photograph shows the jamb's bare face,
not where the side wall stands behind it).

### 2. Write the figure ledger

A table, one row a feature, before any code (`docs/modeling/<kiln>-figures.md`):

| Column | What goes in it |
|---|---|
| Feature | one thing: "left burner ports", "door", "exit slot" |
| Printed | the words and numbers on the figure, quoted |
| Drawn | what the lines show, scaled against a printed dimension on the same axis |
| Where | figure and label |
| Reading | what the model will take, and whether it is a source value or a choice |
| Doubt | anything two figures disagree on, with both readings |

Rules for the ledger:

- **Take labels literally.** If a figure labels a hole "SPY HOLES", it is a spy hole. If that
  seems to clash with another figure, find the reading under which both labels are true before
  deciding one of them is wrong.
- **Work out what each view looks at**: which wall is beyond the cut, which is in front of it,
  and how the figure marks the difference (solid against dashed).
- **Scale each axis on its own.** Photographed pages are stretched: the Kähler side figure is
  26 px/in across and 21 px/in up at 520 dpi. Use a printed dimension on the same axis, and say
  which.
- **Count things.** Ports, flues, holes, courses. Write the count and where each one is.
- A figure that is not to scale (its drawn sizes disagree with its printed ones) gives positions
  and counts, not sizes. Say so in the row.

#### The anchors: the ledger's dimensions, tied to pixels

Beside the ledger goes `docs/modeling/<kiln>-anchors.yaml`: for each section figure its page and
crop, and each printed dimension with the pixels of its two ends, what those ends touch as
drawn, and the model's name for the length. `figfit.py grid` writes the crop with a labelled
pixel grid to read the ends from. Write the anchors before the model: the commonest error, here
and in the published tests of vision models, is a right number given to the wrong feature, and
writing down both ends is what catches it.

`figfit.py check` then works from the printed dimensions alone:

- the scale each dimension implies, across and up apart; one that is 8 % off its axis is
  flagged (a misread end, or a part not drawn to scale);
- the ratio of the two scales, which is the page's stretch and must be the same for every
  figure on one page. On the Kähler page this settled where the 48 in arrow ends: read to the
  roof's hatching the ratio was 0.76, read to the dashed arch line 0.71, and Fig. 5-17 beside
  it is 0.71;
- each printed value against the model's.

### 3. Write the model file

- A printed number is a `source:`. A size scaled off a figure, or anything else, is a `choice:`
  whose text says what the figure shows and why this value was taken.
- Printed words outrank drawn sizes. Where a printed note and the drawing disagree (the Kähler
  "All walls 7½ thick" against walls and a base drawn about 6 in), the note is followed and the
  difference is recorded; the owner settled this for the Kähler floor on 2026-12-04.
- The `printed:` block holds only what the source prints of the finished kiln. It is checked,
  never used.
- Materials: the source's words first ("K28", "dense high Al2O3 block"), then the nearest product
  the library holds, as a choice that names both. If the library lacks the class, add products to
  the library from a maker's sheet (step 6) rather than borrowing an unlike material.
- A proportion read off a figure that prints no size (a latch a tenth of the door's height from
  its end) is a value in the file with its `choice:` text, not a constant in the module. So is a
  spacing nobody prints ("evenly"): say it in the reason of the value it places.
- `probe.py <file>` prints every length the geometry works out, in inches, before anything is
  built: set the envelope's sums beside the source's with it, and try a value with
  `path=value`.

### 4. Build the solid, part by part

- One part for each thing a builder would handle or a legend would name. A hole that is in the
  ledger is cut in the solid.
- The module refuses what can't be built, with the reason (an arch with no seat, a port block
  past the end of its wall). Where two parts lie on one face a small gap apart (a post's leg
  and a door's stile), ask what value would make them cross and refuse it.
- `probe.py <file> solid` from the first partial solid, and after every change to the layout:
  the parts by kind with volume and weight, every pair that shares space, the pieces the steel
  falls into, and the solid's extent. **Read the extent against the outside the source
  prints**: a leg, a latch or a slab standing outside the frame shows there and nowhere else.
- Each part's volume is checked by hand in a test, from the ledger's sizes. The tests use
  `solid.overlaps` and `solid.pieces`, and hold the solid's extent to what the geometry says
  stands outside the frame.

#### A new kind of kiln

What a kind is made of, and what is already there to make it from:

| Piece | Where | Shared help |
|---|---|---|
| The file's sections and the kiln's model | `<kind>.py` | `model.Resolved` (sources checked, `values()`, `choices()`), `model.Load`, `Site`, `Rating` |
| The geometry, with its refusals, and the solid | `<kind>.py` | `solid.box`, `prism`, `profile`, `plus`, `less`, `common`, `fresh`; `steel.Member`, `Diagonal` |
| The heat | `<kind>_heat.py` | `firing.Region`, `Backing`, `steady`, `fire`, `charge`; `thermal.surface.StillAirSurface` |
| The gas's path, for a fuel kiln | `<kind>_path.py` or `gas_path.py` | `v2.heat.draft`; `gas_path.Leg` |
| The report | `<kind>_report.py` | `report.Check`, `size_check`, `within_check`, `cone_check`, `chart` |
| The sheet | `<kind>_drawing.py` | `drawing.cut`, `fill`, `frame`, `hdim`, `vdim`, `short`, `across`, `arrow`, `outside_view`, `legend`, `notes_box`, `chosen_note` |
| **One entry in `build.KINDS`** | `build.py` | the command, `kiln.py`, `probe.py`, `sweep.py` and `figfit.py` all go through it |
| A fill for each new kind of part | `drawing.FILLS` | |
| An example and its tests | `examples/resolved/`, `core/tests/resolved/` | `build.varied` for a kiln with values changed; `test_build.py` already loads every example and asks its kind for its loss and its draft |

A second kiln of a family is a second geometry on the family's base (`updraft.py` holds what
the Olsen updrafts share; `updraft_kinds.py` is where their heat and report ask which one
they have).

### 5. Draw it the way the source draws it

- The same views as the source's figures, in the same order, cut from the solid, at one scale.
  A photograph of a face gets a view of that face (the Kähler front elevation answers
  Fig. 5-20); a part in front of the cut is drawn over it dashed.
- A legend: every fill with its material, every line style.
- Then **put the sheet beside the source figure and go down the ledger row by row.**
  `beside.py out.png <source crop> <sheet.png>@<crop>` puts both in one picture, so it is one
  call and one look for each view. Every row is either on the sheet or listed as a difference.
  This is the step the first Kähler model skipped.

#### Measure the model against the figure: `figfit.py check`

Run it from the first partial solid, not at the end. It lays the model's section on the scan
through the anchors and, for every straight line of the section, finds where the figure really
draws that line: here, moved by so many inches, or not drawn. It prints the lines that are off
and writes an overlay picture (`out/<kiln>/figfit/`). `path=value` tries a change without
editing the file.

What it showed on the Kähler kiln (2026-12-04):

| Test | Result |
|---|---|
| The current model, Fig. 5-17 / 5-18 | 9 of 23 and 12 of 29 lines drawn where the model has them; mean miss 1.45 and 1.43 in |
| The first, rejected model (commit f32fd3a) | 6 of 19 and 7 of 26; mean miss 1.91 and 2.11 in: the tool ranks it worse, and lists the door, the flues and the arch |
| Chamber 5 % and 20 % too wide | mean miss on Fig. 5-17 rises to 1.87 and 2.12 in: seen |
| Chamber 5 % and 20 % too deep | mean miss on Fig. 5-18 1.48 and 1.41 in: **not seen** in the one number; the back wall's lines are lost in that figure's curled right side. Since 2026-12-04 the one line also counts the printed dimensions the model disagrees with, and that does see it: "5 of 7 agree (DIFFER: 40½", 36")". (A fit of the lines' shifts against their places was tried for this and dropped: it called the right model 8 to 10 % off and didn't move with the depth, because a wrong depth shifts everything behind it as a block.) |
| Found, and not found by eye before | the base's underside drawn 2 in higher in both figures; the outside faces drawn 1 to 1½ in inside the printed 45 in; the door's top 1½ in lower and its bottom 2 in lower; the two scale-off dimensions (18 in and 9 in in Fig. 5-17) |

What it is and isn't: the noise floor is about 1½ in on these figures, because they are not
drawn to scale, so it finds differences of 2 in and over and says nothing about smaller ones.
A line inside hatching, a curled page edge and a model line that is only a joint between two
parts all give false reports; read the list with the overlay open. It needs printed dimensions
on both axes, so it does nothing for a photograph or for a kiln with no drawing (the Skutt).

#### Changing one part of a finished model

The loop that took the Kähler door from a rough slab to the photographed one, in order:

1. Crop the figures that show the part (500 dpi) and add what they show to the ledger.
2. Add the values to the model class and the file, each with its `choice:` text quoting the
   figure; add the refusals that go with them (a door taller than the kiln).
3. Change the solid; give a new piece its own part and its own fill so the legend names it.
4. `kiln.py` to build: it prints what moved in the physics. Then `beside.py` to look.
5. Hand-work the new part's volume in a test; `check.py fix quick`; fix label clashes; `full`
   in the background while the ledger and this file are brought up to date.

### 6. Add what the library lacks

- Fetch the maker's sheet into `scratch/sources/` (`fetch.py`), take its tables out as columns
  (`pdf.py tables`), and check one table cell by cell against the rendered page.
- Transcribe to `docs/research/` with page numbers and the status words that file uses, then add
  the products to `materials.yaml` with the section as their source.
- A property the maker doesn't print stays out, or is a class value marked `derived` with its
  basis written in the research file.

### 7. Run the physics, then say what it means

- `kiln.py <file>` builds everything and prints one line a check and what changed.
- `probe.py <file> solid` once more on the finished solid: no overlaps, the steel in the pieces
  expected, the extent as the report says.
- `sweep.py` answers "does this choice matter?" before a choice is argued over.
- `check.py fix quick` while working; `check.py full` in the background once before handing over.

### 8. Hand over

Lead with the differences that remain between the source and the model, then the choices that
most change the result, then the limits of the physics. Say which checks ran and on what.

## What worked

| Practice | Why it worked |
|---|---|
| Resolved files with `source:` or `choice:` on every value | Nothing is silently invented; the report and the sheet list every choice |
| The `printed:` block as checks only | The model can be wrong and the check shows it |
| OCR cache with positions, searched by Grep | Finds the page and the figure's labels for almost no cost |
| Tight crops at 500 dpi and over | Settled the spy holes, the port size and the door's holes |
| Scaling against a printed dimension on the same axis | Gave port heights and hole positions within an inch or two |
| Sections cut from the solid, not drawn separately | The drawing can't disagree with the model |
| Hand-worked volumes in the tests | Caught wrong extents part by part |
| `kiln.py`'s "changed since last build" | Shows at once what a change to one value moved |
| `check.py` quick and full | Five checks in one call; full runs in the background |
| `pdf.py tables` on a PDF with a text layer | Thirteen-column tables came out as columns, correct on the page checked |
| `fetch.py` into `scratch/sources/` | The fetch agent couldn't read the PDF and its copy landed outside the repo |
| `beside.py`: source crop and sheet view in one picture | The door's place against the surround was checked in one look, and two label clashes showed at once |
| Scaling a photograph from two known sizes, one on each axis | The opening's 30 in and 48 in agreed (30 px/in), so the 6 in over the crown and the 4 in door mark could be trusted to an inch |
| Counting hardware in a photograph | Three plugs on the door confirmed three spy holes and gave the door's height |
| A view for each photograph | The elevation shows door, surround and opening together, which no section did |
| A draft column in `sweep.py` | On the Olsen 50 it set two printed rules against each other (the firing rate and the exit flues' size) in one table, and showed which reading of the rule the flues can carry |
| A check built from the source's own examples | "About 20 % larger" became a band, 20 to 40 %, from the 100 cu ft kit's printed areas; it then told six burners a side from seven |
| A second reader who has not seen the work, given the code and the sources and asked for what is wrong | On the Olsen 50 it found a tie joined to nothing, a check that left the setting's ends out, and three notes that said more than the code does; it ran its own contact test rather than read the layout |
| `fetch.py` over plain http when the fetch agent fails | The maker's old site answers only on http, and the agent turns every address to https. The USPTO serves a patent's PDF at `image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/<number>` (`D251248` for a design patent) |
| Arithmetic on a maker's totals | The kit page's "gas requirements" turned out to be burner ratings added up: the 24's 540,000 is its ten burners at 54,000, so the 50's 1,050,000 points at fourteen at 75,000 |
| A choice made from one rule, checked later by a print it never saw | Seven burners a side came from the exit-flue rule before the maker's page was found; fourteen at their rating are then the page's gas requirement to the BTU. Keep the file's full fire as "every burner at its rating" (no `burners.firing_rate`) so the print stays a check |
| The maker's figures as `printed:` checks (outside, shelves, gas, weights) | The report shows in one table where the kit is met (plan, gas) and where it is not (height, brick weight, the steel not yet modelled) |
| `photo.py check`: the readings beside the model's own sizes | Two lines say where the maker's kit departs from the photograph (the corner, the door's height), and the corner line would have caught the first model |
| `check.py` with a time limit and the stuck test's stack | A hung worker had held a full run open for ten hours with nothing in the log |
| A drawing with no sizes, measured as ratios and set against the family's table | Olsen's design patent prints nothing, but its frame is 0.80 wide to its height and 0.63 deep: the Olsen 24's 5 × 4 × 6½ ft. So its front is the 50's front, and its levels could be read against the maker's 78 in |
| Working out which way a section looks from its arrows before reading it | The patent's Fig. 5 has the front at the right; read the other way, its latches and its second ring are on the wrong walls |
| The envelope's sums written before the solid, all three ways | On the patent's front the maker's 60 × 72 × 78 in closed to 1/16 in with Table 1-12's wall, and showed that 50 in of shelves stands under an arch sprung at 48 in |
| A second kiln of a family as a second geometry on a shared base (`UpdraftGeometry`) | The box kiln took the car kiln's arch, ports, flues, burners, heat, gas path and report; only its front, floor and steel are new |
| The no-overlap test as a design tool for hardware | It is what placed the joists between the ports and set the gap a 7 in door needs to swing; each became a refusal with its reason |
| `probe.py`: sizes, parts, overlaps, pieces and extent of any kiln in one call | Its extent line showed in one look that both Olsen models are 63½ in wide over their skewback braces while their reports said 60 in "outside"; a morning's scratch script, now a tool for every kind |
| The solid's extent held to the geometry's own "over everything" in a test | A frame size that is only the posts' is now said as that, with what stands outside it; a new part that sticks out fails the test until it is accounted for |
| One registry of kinds (`build.KINDS`) | `sweep.py` and `figfit.py` each kept their own list of kinds and each needed a branch for the new one; now a kind is one entry and the scripts know nothing of kinds |
| Turning the solid to check a clearance the geometry worked out | The door's swing (0.56 in) was a formula tested by the same formula; swinging the solid to the widest angle and reading its box is an independent answer, and showed the door passes through the latches' rods, as it should |
| A second reader on the patent model too | Seven findings in two and a half minutes: steel outside the outline, a post that could cross the door's steel with no refusal, a figure reading hard-coded, open joints the notes didn't mention, two wrong reasons in the file, tests that restated the code |
| A kiln already held in the design-format record (`examples/design2/`), read before the figure | David Meaders's groundhog: the record had every reading with its spread and the owner's answer on the inlets, so the ledger took a morning's argument as settled and the first build ran the same day. Look there first (`docs/kilns/olsen/` is older and may disagree: it still calls the riser a bag wall) |
| A fire with no printed rate taken from the kiln's own draft, the air the kiln's and the wood the stoker's | The groundhog's air is what its chimney draws each minute, the chimney's gas at the temperatures its own brick leaves it (`chimney.py`); the wood, and so the air ratio, is how the design says the kiln is fired (`stoked.py`). No burn rate invented; the report shows the fire across the air ratios a potter uses, and the share of the chimney's air a paced firing takes |
| A fluid dynamics solver as the check on the 1-D heat model, one state at a time | NIST's FDS on the groundhog at cone 10 (`scripts/modeling/fds.py`, `docs/research/fluid-dynamics.md`): the brick held at the 1-D model's temperatures, its fuel let in, and FDS left to find the air. Gas temperatures up the chimney came within 20 °C and the heat kept within 2 %; it drew a quarter less air (the grid not yet shown to be fine enough), and showed the front of the setting taking twice the back's heat, which no 1-D model can |
| A second route to the same number as the check | The one-face gas radiation against the zone method it reduces from; a chimney warmed step by step against the steady one; the chamber gas against its own heat balance (`test_chimney.py`). Each caught nothing, which is the point: the new physics went in with no hand-tuned number |
| The helpers and the registry on a new kind | The groundhog is four modules and one `KINDS` entry; `probe.py`, `kiln.py` and `sweep.py` worked on it unchanged, and 264 of 266 tests passed on the first run |
| `check.py` keeping what it printed (`scratch/check/summary.txt`) and naming tests that never ended | A background run's printed result can't always be read back; a stopped run used to say only "freed thread state" |
| Two flow runs that differ in one thing, on one seed | `ff-closed` and `ff-mouth` (the grate's place alone): the air did not move and 44 kW of the fire did, each read against the other's swing. A lone run gives a number with nothing to size it by |
| Every finished flow run in one table against one variable, after the owner gave the physics | "Too fast at the exit" was checked on 21 runs already made (`scratch/fds/downflow.py`): outside air comes down the flue at 1.1 m/s and under, never at 1.9 and over. A day's standing question, answered with no new run; then one run cut to test the reading |
| Balancing the whole kiln, and reading each space's faces apart | The first fast-fire runs' "heat kept" was negative. One sum over every face hid why; the firebox faces read apart showed 77 to 94 kW given away, and the whole kiln's balance put 80 kW out of the mouths |
| A second reader sent to the book with a list of questions, each answer to be a quote, its page and whether it was read from a crop or the machine text | Two readers, four minutes each: no groundhog's firing is printed anywhere; p.204 places the grate; the PDF's page offset changes by chapter; Fig. 5-35's gaps brick by brick with where in the crop each is. Check any quote that goes into a design file against the crop yourself |
| A printed rule of thumb made a check in the report | Olsen's rate of draft (4 to 5 ft a second, p.79) set against both stoked kilns: each model's gas goes twice as fast with nothing held back. The first printed figure either kiln's air was held to |
| A table over what the firer sets, in place of one setting nobody prints | The fast-fire's mouths and damper, each by quarters: it showed the mouths do not meter this kiln's air (they are five times the exit flue) and the damper does, which no single choice would have |
| A 0.2 s trial of a flow case before the 95-minute run | New surfaces and readings (an adiabatic face, radiometers in the gas) were accepted or warned of in two minutes |
| Each claim of the 1-D model's table put to one flow run with one thing changed | "Half a mouth costs no air" and "the damper cuts it to 78 %" both held (99 % and 74 %), and the runs showed what the table could not: warm gas spilling out under the lintels, which a half cover stops |
| The owner's physical reason made into a run | "The exhaust will be too fast" for air to come down the chimney: one run of the groundhog on its whole draw at 850 °C (`open-850`) had none, and closed a question three sittings had left open. The earlier cases had tested a state the kiln is never in |
| An outward-only reading on an opening beside the net one | It found the two-way flow at the fast-fire's mouths; the net reading alone read as air coming in |
| The solver's own test cases recut at the cell counts the kiln cases have (`scratch/verify/`), each a few minutes | FDS's orifice test at three cells across loses 1.6 times the handbook's pressure and at NIST's twenty, 1.07: the size of the kilns' whole "FDS draws less air", which had been set against the handbook for three days |
| A test case of the project's own beside the solver's, shaped like the kiln's part | NIST's orifice is a thin plate; a hole through a 9 in wall is twice as long as wide. Cut that way the same test reads 0.72 to 0.82 of the handbook's, the other side of it. A plain stack with its heat fixed put the excess at a coarse flue's two ends, which NIST's heated duct could not separate from its heat |
| A test's result split into its parts by readings up its length | The stack's whole loss was 1.76 times the handbook's at three cells. Pressure at eleven heights showed the friction right and the entrance and the exit carrying all of it |
| A printed firing log's own settings given to the flow solver, the air left for it to find | The fast-fire's log at three points through the log's damper: the solver drew the heat model's air at 900 °C and nearly twice it at 1235 °C, as the heat model's own path did. A disagreement with the log that two models of the flow share is the fire's, not the fittings' |
| A repeat on another seed and a repeat with one input put right, run after the finding | Two seeds of the fast-fire case agreed to 0.6 kW, so a 5 kW difference stood; with the fuel sized to the solver's own air the damper's cost stayed, which struck "the richer fire" from three causes left untold apart |
| Separating architectural geometry (`res.spec` / `Solid`) from 1-D thermal reduction (`thermal_equivalent_spec`) | Allowed nested door stoke holes (`fireworks-edmonton`), wall/roof/chimney ports, and chimneyless rear-exit climbing kilns (`tamba`, `suzuki-kyoto`, `tobe`) to draw truthfully without breaking 1-D draft routing or all 52 reference firing benchmarks |
| Provenance callouts on drawings (`*` chosen in `#9a3412` vs. printed in `#1d4ed8`, toggled by `"Complete unprinted parts (*)"`) | Lets the UI and sheets draw complete buildable geometry by default while showing strictly printed source geometry in one click and listing every inferred choice |
| Headless OpenCascade smoke gate (`scripts/cloud_run_smoke.py` + lazy `resolved.build` import + X11/GL libs in `Dockerfile` + standalone `FigureCanvasAgg`) | Caught Linux `ocp-novtk` shared-library and matplotlib issues before deploy while keeping API cold boot fast |
| 520 dpi tight crops + ruled pixel grids (`photo.py grid`) isolating individual ports and brickwork courses | Separated adjacent features (`Bidai` `56 in` upper side-wall spyholes vs. `3 in` radial roof vapour sticks; `Kawaii` slab-lintel doors, 4-course side-domed tatami vaults, dogi side stoke holes, and 6-flue capped chimney) |
| Omitting `OVERCOAT_KIND` in 3D `VIEW` (`"before overcoat"`) and defaulting `"Mud overcoat"` hidden with per-brick shade variation in 3D | Exposes the laid brick pattern clearly while keeping the `3 in` clay-straw overcoat intact in 2D cut sections and thermal conduction layers |
| Seating removable stoke/spy plugs on the structural brick face with flared clearance bezels through the overcoat | Keeps every assembly 1 connected component with zero overlaps and prevents plugs from floating when the overcoat is toggled off |

## What didn't, and what replaces it

| What went wrong | What it cost | The rule now |
|---|---|---|
| Modelling from the text and a quick look at the figures | A first model the owner rejected: no skewbacks, door inside the walls, no salt ports, no chimney | Steps 1 and 2 first, in full |
| Modelling the Olsen 50 from the book alone | Eight rounds on one photograph, then a model 8½ in wider and 18½ in deeper than the size the maker's own page prints for the kit | Step 1.6: look for the maker's page and patents before the ledger |
| Sizes stacked outward from one reading: the 36½ in opening, the owner's "9 in a side" taken as clear chamber, then Table 1-12's 7 in wall | A kiln 68½ in wide where the photograph's own corner gives about 65 in and the maker prints 60. The 9 in was the jamb's bare face, which hides most of the wall's end | "Reading a photograph" 11: a span the model wasn't built from, checked by `photo.py check` at every change |
| A stacking space made up in depth because the door was low (39 in high, so 60¾ in deep for 50 cu ft) | A kiln 18½ in deeper than the maker's | Step 1.7 and 1.8: the family's table and the envelope's sums first; a size no source gives is not the one to stretch |
| A way of firing taken as a property of the kiln: one fixed air ratio, the chimney's gas at the chamber's temperature, the top-end fire from the first minute | A report that said "at an air ratio of 2.0 the kiln can't reach cone 10" of a kind of kiln that is fired in reduction and always reaches its heat. True of a flame, misleading of a kiln, and the owner had to say so | Keep what the kiln fixes (its air, by its chimney) apart from what the firer chooses (fuel, air ratio, pace, damper). Give a verdict at the best the firer can do, show the range beside it, and before writing "can't", ask whether kilns of the kind are known to |
| The ware taken as one solid block the gas can only pass round | Every FDS run and the 1-D model's own heat exchange had half the ware's face and no way through the setting; the owner had to say that ware stands apart, with openings, and is set to leave room at the sides and the top | A setting is its pieces: their size, count and gaps in the design (labelled choices where nothing is drawn), cut as separate bodies in a flow case, with the gas's way between them in the path (`kiln-settings.md` §8). Ask how the kiln was set before choosing |
| Olsen's Rule 1 over the chamber taken as a kit's full fire | It agreed with the maker's figure only because the chamber was too big; on the right chamber the maker's figure is 12,550 BTU a cubic foot | A kit's full fire is its burners' ratings; the rule is a check beside it |
| Not reading the construction chapter | The arch sat on the walls' inside edges, Olsen's own "bad design" | Step 1.5: the chapter for each element before drawing it |
| Reading a label as a mistake ("SPY HOLES" taken for burner ports) | Two spy holes left out; a wrong note to the owner | Take labels literally; find the reading that makes every label true |
| Scaling from a whole-page render | Ports taken as 3 in that are drawn 2 in | 500 dpi crops, one figure at a time |
| One scale for both axes of a photographed page | Heights off by several inches | Scale each axis by a printed dimension on it |
| Misreading a dimension's ends (40½ in) | The chamber's depth wrong | In the ledger, write where each dimension line starts and stops |
| Borrowing an unlike material because the library lacked the class | A firebrick standing in for a cast high-alumina block | Step 6: add the class to the library |
| A drawing with no legend | The owner couldn't tell what was what | A legend is part of the sheet |
| No side-by-side review before handing over | The owner found what a comparison would have | Step 5's ledger walk, every time |
| The web-fetch agent on a PDF | Returned nothing readable | `fetch.py`, then `pdf.py` |
| Reading tables from the flat text layer | Columns run together | `pdf.py tables` |
| Label positions tuned by rebuilding and looking | Several rebuilds a session | Still open: no automatic check for overlapping labels |
| Photographs left unread | The steel casing, the door's clamps and the arched opening went unrecorded | Step 1.4 |
| Photographs noted but not modelled from | The door stood as high as the kiln, with no surround and a round-topped body; the owner had to point each out | "Reading a photograph": outline, bands, hardware, then a row in the ledger for each |
| One number reused where no figure gave one (the door's lap, all round) | A door 2 in too tall | Ask of each edge what stops it, and look for a figure that shows that edge |
| Tool output with ° or ⌀ on a Windows console | `check.py` crashed while printing a failure | The tools now write UTF-8 |
| A view built from the kiln's own parts (the door off, the door open) | A body belongs to one compound at a time, so the view took every part but the door out of the kiln's solid. The car kiln's `kiln.step` held the door alone, 25 kB, and nothing checked it; on the box kiln the elevation drew only the door's frame, which is how it was found | `solid.fresh`: a view's solid is made of new bodies. `Solid.compound` now refuses a part that is already in another solid, by name. The build tests hold the STEP file's size |
| A new body made by moving the old one (`Location * part`) | build123d copies a moved body's parent with it: every "fresh" part of a kiln already in a compound carried a copy of the whole kiln | `fresh` wraps the same shape in a new body that belongs to nothing, and moves that |
| "Outside" taken as the posts' steel without looking at the solid's extent | Both Olsen models reported 60 in wide where the skewback braces' legs stand at 63½ in; the patent model's latches pass the corner by 2½ in | `overall_width` and `overall_depth` on the geometry, said in the report beside each outside size, and tested against the solid's box. Whether the maker measures over the posts is the owner's question |
| A formula tested by writing the formula again | `door_swing` and `hinge_x` would have passed if the pivot were wrong | Test a worked clearance by moving the solid, or from the part's box |
| New source files written while a `full` check ran | Coverage came out at 97.95 %: the half-written, unimported modules counted as uncovered. And `check.py` printed PASS for pytest beside pytest's own "FAIL Required test coverage", because pytest exited 0 | `check.py` reads the coverage line itself and fails on it. Don't add files under `core/src` during a full run; park unfinished ones outside the tree until they are wired in |
| A `full` check stopped at its limit with no test named | An hour's wait, then "freed thread state"; the count of tests left was guessed wrong from the dots (66 to a line, not 72) | `check.py` runs pytest with `-v` and lists the tests that started and never ended; the limit is 40 minutes; the hang did not come back on the next run and is still unexplained |
| A design patent's perspective read for positions | The lower latch recorded "two thirds of the way down" and the hinges on the post's "outer corner"; the elevation, the section and the plan put them a tenth of the door's height from its bottom and on the post's inner edge | Take a position from the square-on views; use the perspective for what joins what |
| A flow case's faces held at one temperature next to an open mouth | The fast-fire's firebox faces, held at the ware's 1285 °C up to mouths full of cold air, gave 77 to 94 kW away; "heat kept" came out at −24 kW and three runs (five hours) could not check it | A face that looks at cold air or the room takes its own temperature (FDS's adiabatic surface, `fireboxes=own`). Before a run, ask of each held face what it looks at |
| A question put to the owner that the book answers | "Where does the grate rest? No figure draws it." Fig. 5-36 draws it and p.204's text places it, and they differ; the owner answered from the figure and the text turned up afterwards | Before asking, read the chapter that covers the part (the firing-systems chapter for a grate), not only the kiln's own pages, and say in the question what was read |
| A question that named a doubt and not the unknown ("the mouth is round-headed in the photograph") | The owner: "You need to be clearer about what about the shape is unknown" | A question gives what each source shows, then the unknowns one by one, each with what it changes in the model (`meaders-groundhog-figures.md`, "For the owner", 1) |
| A size written into a record from memory | The groundhog's flue went into two records as "30 by 18 in"; it is 60 by 9 (the same area) | A size in a record is copied from the design file or a tool's output in the same sitting |
| The PDF's page taken as the book's page less 13 everywhere | Fig. 4-105 looked for on the wrong page; the offset is 13 in chapter 5, 14 in chapter 4, 16 in chapter 8 | Read the page's own number off the crop; `CLAUDE.local.md` has the offsets found |
| A run's length taken from memory ("about two hours" for two cases) | Each fast-fire case is 95 minutes; plans made round the wrong hour | Read the time stamps in the last run's `.out` before saying how long the next will take |
| One refinement that changed nothing read as "not the grid's" | FDS's smaller draw stood for three days as a disagreement with the handbook's fittings; a slower second firing was worked out from it and a question put to the owner. The run had refined holes through thick walls, the one kind of opening that reads the same at three cells and six | A refinement that changes nothing shows only that those cells did not matter. Before setting a solver against a handbook, run the solver's own test of that thing at the cell counts in use (`fds-practice.md`, "FDS's tests at this project's cells") |
| A conclusion written from the first test case in | The thin-plate orifice read 1.6 times the handbook's, "the less air is the grid's" went into four documents, and an hour later the thick opening read 0.76 and they were rewritten | Cut the case shaped like the kiln's own part before writing what a test means for the kiln |
| A test case's room given in inches that the coarsest cells do not divide | `hsw-3`, 10½ in of room on 3 in cells: the stack was cut half a cell off and took 54 W of its 100. The reader's energy column showed it | A case writer refuses a size its cells do not divide (`fds.py` does); read the energy out against the energy in on every test case |
| Drawing 2D sections and 3D meshes separately from summary dimensions (`v2/geometry.py` + `KilnDrawing2D.tsx` + `mesh3d.ts`) instead of cutting from a brick-by-brick OpenCascade solid | Judged "still not good, but less horrible" next to `resolved` models; summary projections drift at haunches, corners, reveals, and partitions and hide unbuildable masonry | Keep summary 2D/3D as an instant unmodeled fallback only; model all 52 reference kilns and synthesized designs as `kilndesigner.resolved` (`laid.py` + `drawing.cut`) solids |
| Taking a chamber's gable/end-wall height as its vault springline (`bidai` 55 in gable under 58.5 in crown) | Pushed `spring_z` up to the gable top, flattening chamber arches into flat slabs (`rise = 0`) and detaching vaults from walls | Keep `springing_z` and gable `spandrel_top_z` separate, clipping or butting vaults against gable end walls and front piers |
| Modelling stepped multi-chamber kilns as closed 4-wall boxes without a hillside foundation | Double-counted shared partition walls between adjacent chambers and left climbing chambers floating above `z = 0` | Use shared partition `Wall` parts pierced by transfer flues (`laid.without`) seated on a stepped `hillside` earth bank |
| Borrowing roof shape, doorway counts, or port placements from an adjacent "similar" book kiln (`Kawaii` `Figs. 4-45/4-46` vs. `Bidai` `Fig. 4-36`) | Conflated side-domed vs. front-to-back vaults and missed dual-sided doors or slab lintels | Model every kiln strictly from its own 520 dpi figures and printed dimensions first; never copy unverified traits between siblings |
| Defaulting to low door peepholes when the figures place upper side-wall spyholes or stoke holes inside door bricking | Left `56 in` upper side-wall `SPYHOLE`s unbuilt while adding un-sourced low door peeps | Cut ports on their photographed/drawn hosts (`spy_sills` under vault intrados, `stoke_host: door` in door bricking, optional low peeps) |
| Chopping the last chamber's side walls at a lower chimney crown or running unguarded `a & b` intersections | Left gaps/notches over the rear chamber arch or crashed with empty compounds on clipped edge bricks | Carry rear gable side walls/overcoats to `max(top_z, chimney_top_z)` and pre-filter intersections by AABB (`_intersect_part` / `_cut_part`) |

## Tools and prior work looked at (2026-12-04)

Where the time goes on a kiln: reading figures and deciding what they mean (most of it), the
full test suite (about 15 minutes via `scripts/check.py full`, CPU), label clashes on the sheet. OCR, rendering and building
the solid are seconds.

| Looked at | Finding | Use |
|---|---|---|
| GPU for the CAD kernel (CUDA, OpenCL, Kompute) | OpenCascade, under build123d, has no GPU path for modelling; only its viewer uses the GPU | None. A kiln's solid builds in seconds on the CPU |
| GPU for OCR | One page takes about 9 s on the CPU (measured with the suite running); the whole Olsen book is already cached | None for this book. Worth it only for a new book of hundreds of scanned pages |
| A local vision model on the 8 GB card (Qwen3-VL 8B, PaddleOCR-VL, GLM-OCR class) | Fits the card. Untested here. Reads labels; nothing found shows one reading a hand-drawn kiln section to dimensions reliably | A possible first-pass label reader for a new book; not a replacement for the ledger |
| eDOCr / eDOCr2 (dimension OCR for mechanical drawings) | Built for clean CAD-made drawings with title blocks and tolerance frames | Not for hand-lettered book figures; its split into "dimensions" and "notes" is the idea worth keeping |
| Image-to-CAD models (CAD-Coder, CAD2Program, Ortho2CAD, GIFT) | Research models trained on synthetic mechanical parts; they give CadQuery code, with no sources, choices or masonry rules | Not usable for this. The nearest prior work, and it solves a different problem |
| Deep vectorization of technical drawings | Turns clean line scans into vectors; no meaning attached | Not needed: the model is built from sizes, not traced |
| `figures.py` (written here) | Cuts a scanned page into figure blocks at 520 dpi and lists each block's OCR labels with positions | A prototype: right on some pages, splits or over-collects on others. Needs work before it is trusted in a batch |

What would speed up the remaining kilns most, in order: (1) one kiln class for each family
(box-gas now covers the downdraft boxes; the rest need their own), since a kiln in a family
that exists is a file and a ledger, not code; (2) a first-draft ledger made by one reading agent
for each kiln, from figure crops, for the owner or the main session to check; (3) the tests in
parallel; (4) an automatic check for label clashes on the sheet.

## Steel and other hardware (started 2026-12-04, on the Olsen 50)

The same order as for brick: read, ledger, file, solid.

1. **Read the frame's figure and the text beside it, and every photograph again for its
   steel.** A photograph shows which members this kiln really has and where they stop (the
   Olsen 50: an angle across the top of the face, a post over one corner); a general figure
   (Olsen's Fig. 6-69) gives the layout and the names; the text gives the sizes.
2. **A row in the ledger for each member**, with what is printed, what is drawn, and what is
   only in a list. A size printed for another size of kiln is a choice here, and its text says
   which kiln it was printed for.
3. **Ask what each member touches.** Steel lies outside the brick: decide which face each leg
   lies on, and what else wants that face (a door that closes on it, a car that rolls past
   it). Where two things want the same face the sources usually don't say who wins: record
   the question, take a labelled choice, and say so on the sheet.
4. **Members, not shapes.** `resolved/steel.py`: a rolled section by its name (its weight from
   the AISC table in `kiln-hardware.md`) and a `Member`, one length along an axis with the way
   each leg points. A kiln's module returns its members (`frame_members`); the solid, the
   report's steel list and the checks are all made from that one list.
5. **The no-overlap test covers the steel.** It is the check on step 3: a leg laid where brick,
   a door or another member already is fails it. (On the Olsen 50 a side tie's level leg would
   have run into the front wall's top, and a back tie's into the arch's end; both were turned.)
   **It does not find a member that touches nothing.** The 50's front top tie stopped short of
   both posts and every test passed. A second test holds that the frame is one piece: each
   member within a hair of another, all joined (`solid.pieces`; `probe.py` prints the pieces).
   **Nor does it find steel standing outside the size the source prints.** A leg standing off
   a flat face is no overlap. Read `probe.py`'s extent line, give the geometry an "over
   everything" size, and hold the solid's box to it in a test.
6. **Laid out is not sized.** Until a member's load reaches it (the arch's thrust, the brick's
   growth, the door's weight), the report says the frame is only checked against the sizes its
   source prints.

## Brick by brick (started 2026-12-08, on Olsen's fast-fire kiln)

Where a source draws a kiln down to the brick, the masonry is its bricks, each a part of the
solid (`resolved/laid.py`; the first kiln is `resolved/fast_fire.py`, its ledger
`olsen-fast-fire-figures.md`). What made it quick, in the order to do it:

1. **Say in the ledger which parts are drawn to the brick and which are not**, and what count
   is printed for each. On the fast-fire kiln only the firebox foundation is drawn brick by
   brick (one course in plan, the stack in perspective); the walls and the arch are outlines
   and words. A part that is drawn is laid from the drawing and checked by its count. A part
   that is not is laid by rule, and each rule is a labelled choice.
2. **Close the plan on whole bricks before laying anything.** 45 in is five bricks; 40½ in is
   three walls and two channels. Where a printed size does not close on bricks (the 27 in
   read as the chamber's width), the reading is wrong, not the brick.
3. **Lay rows, not bricks.** `laid.row` lays a run end to end from a start to an end, the
   first brick as long as asked, the last cut to fit. A course is four or five rows; the next
   course turns each corner the other way and starts its rows with a half. `laid.without`
   takes an opening out of a course.
4. **Let the checks find what the drawing leaves out.** `laid.unsupported` found that nothing
   printed spans the 9 in exit flue: a 9 in brick laid over it bears on nothing. That became a
   question for the owner and a labelled choice (a 13½ in straight). `laid.stacked` finds a
   joint that does not break; `laid.overlaps` two bricks in one place. All three are plain
   arithmetic on the bricks' boxes and run in milliseconds, so they run on every change.
5. **Count against the print.** `laid.bill` counts by shape and material, two halves as one
   brick. The foundation came to the printed 90 and the chimney's platform to the printed 40
   (which settled its depth against the drawing); a sixth course comes to 108 where 109 is
   printed, and the ledger says so.
6. **Let the standard shapes set the geometry.** The arch's rise is not a value in the file:
   it is what a featheredge stood on edge gives (HarbisonWalker's skew for this arch), 4.46 in
   on 36 in. The mix round the ring is HarbisonWalker's method (`v2.bricks`).
7. **Draw the courses and look at them beside the figure** before writing tests
   (`scratch/fastfire/courses.py`, a prototype: each course in plan, cut pieces hatched, and
   two sections).
8. **The kernel's overlap test still runs once**, in a test, for the bricks that are not
   blocks (the arch against its skewbacks). About 500 parts build and check in under a minute.

9. **What is laid for each firing is laid too.** The door's bricking, the bag walls and the
   shelves on them are bricks and shelves like any others (parts `door`, `bag-wall`, `shelf`),
   and the same three checks hold them. Laying them showed what the words leave open: a shelf
   24 in long on rows at the inlet flues' edge would bear 1 in at each end, so the rows went
   under the shelves' ends as Fig. 5-44 draws them; and a second row of bag wall has nothing
   to stand on where there is no shelf under it.
10. **A piece that is not a brick is still one part.** The chimney's flue liners are tubes cut
    with the kernel (`solid.box`, `solid.less`), one part each, counted by the geometry
    (`liners`), not by `laid.bill`.
11. **Put the book's own firings in the file, under `printed`, and fire the model along them.**
    A logged firing's readings go in as values with their source; `stoked.curve` makes the
    curve and `stoked.fire(follow=...)` holds the model to it wherever the kiln can keep up.
    What comes back at each reading (the wood, the share of the chimney's air, the lift to be
    taken by a damper) is then set against what the log says the stoker did. On the fast-fire
    this gave the kiln's first checks against printed firings; the ledger's section "The
    heat and the draft" has them. A printed fastest time is checked
    against the model flat out, and a printed "capable of" against the model held to it.

12. **The report counts and the sheet cuts.** A brick-by-brick kiln's report
    (`fast_fire_report.py`) sets its counts against the figures' counts, runs the three laying
    checks as rules, prints the bill, and sets its firings beside the book's. Its sheet
    (`fast_fire_drawing.py`) needs no drawing of bricks: `drawing.cut` cuts every part a plane
    passes through, and each part is a brick, so a section shows every joint as laid. Two
    things to watch. A plane on a joint cuts nothing there (`cut` passes a part the plane only
    touches), and bricks often meet on the centre line: the side section is cut ½ in off it.
    And a tall chimney on a low kiln is drawn broken: the sections' window stops over the back
    wall and a note says how far the liners go on.
13. **Share what the last stoked kiln wrote.** The groundhog's settled path and most of its
    report's text were not the groundhog's: they are `stoked.settled_path` and
    `stoked_report.py` now, and the fast-fire's report and its `KINDS` entry were mostly
    wiring.

A kiln whose kind is not yet in `build.KINDS` (no report or sheet) keeps its file in
`examples/resolved/started/`, loaded by its own tests, so the build tests' "every example of
every kind" still holds. The fast-fire kiln left that folder on 2026-12-08, when its report
and sheet were written.

Not done yet: mortar joints (bricks are laid tight, the joint in the nominal size, as Olsen's
sums have it); walls two bricks thick with headers. (A flow case cut from the brick list was
completed 2026-12-08; NIST FDS was subsequently retired 2026-12-12 in favor of the in-repo
`R2-5` 2.5D `scikit-fem` + `Embree` + `Cantera` + `SUNDIALS IDA` engine, see
`docs/research/fluid-dynamics-pilots-r2.md`.)

## Still open

- Bricks are laid one by one in the fast-fire kiln's masonry only; in the other four monolithic
  `resolved/` models (`kahler-salt`, `olsen-50-car`, `olsen-50-patent`, `meaders-groundhog`), walls,
  floor and chimney remain whole pieces until Stage 1B upgrades them to `laid.py`. Only 4 of the
  52 built reference kilns (+ `skutt-km-1227-3` on `round-electric`) are in `examples/resolved/`
  so far; see [the modeling roadmap](../planning/12-11-26-faster-kilns.md#2026-12-13-update-session-lessons--complete-52-kiln-opencascade-roadmap)
  for the Stage 1B shared primitives and 5-wave / 7-family plan covering the remaining 48
  reference kilns and `pnw-hybrid-crossdraft`. `resolved/surface.py` now serves all `schema: 3`
  models across API, Web (`/reference`), and MCP.
- The groundhog's vault is bare: a second layer outside an arch (earth, rock work) is not in
  the heat for any kind, and for this kiln it is most of the loss. Its ground is taken at one
  age rather than heated through the firing, and its fire has no bed and no pulse between
  stokes.
- The chimney's own heat (`chimney.py`) is in the groundhog, the fast-fire (`stoked`), and the
  Kähler kiln. The gas over the ware (`stoked.py`: hotter than the ware by what its radiation
  can pass) is shared by `groundhog` and `fast-fire`; the three burner-fired kilns still take
  their gas at the ware's temperature, which keeps more of the fuel's heat than a real kiln
  does. Soot's radiation, air leaking into a chimney and a passive damper are in none.
- Steel is in the two Olsen 50 models only (frame, burners and manifolds; on the patent's
  frame also the joists, the door's frame, its hinges and latches), laid out but not sized; no
  car, casing or gas train is in any solid.
- A layer outside the arch (the Kähler fill) is in the solid but not in the heat loss: a
  shell region takes one material.
- Overlapping labels on a sheet are found by eye.
- A choice is listed but not ranked: nothing yet says which choices move the result most
  (`sweep.py` does it by hand).
