# Modelling a reference kiln: the process

How a published kiln becomes a resolved model (`kilndesigner.resolved`): a file in which every
value has a source or a labelled choice, a solid, a drawing with a legend, and a report of what
the physics says. Written after two kilns (the Skutt KM-1227-3 and the Kähler salt kiln) and one
restart. The second half records what worked and what didn't, so the next kiln starts from it.

The worked example is `kahler-salt-figures.md` beside this file.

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

What to ask the owner at the start, because a photograph can't give them: the wall's layers,
which parts are mortared, how the door and its frame close, and what a face hides behind it
(here the chamber is 9 in wider each side than the opening).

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

### 4. Build the solid, part by part

- One part for each thing a builder would handle or a legend would name. A hole that is in the
  ledger is cut in the solid.
- The module refuses what can't be built, with the reason (an arch with no seat, a port block
  past the end of its wall).
- Each part's volume is checked by hand in a test, from the ledger's sizes.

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

## What didn't, and what replaces it

| What went wrong | What it cost | The rule now |
|---|---|---|
| Modelling from the text and a quick look at the figures | A first model the owner rejected: no skewbacks, door inside the walls, no salt ports, no chimney | Steps 1 and 2 first, in full |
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

## Tools and prior work looked at (2026-12-04)

Where the time goes on a kiln: reading figures and deciding what they mean (most of it), the
full test suite (about 12 minutes, CPU), label clashes on the sheet. OCR, rendering and building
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

## Still open

- Bricks are not laid one by one: walls, floor and chimney are whole pieces.
- No steel: frames, casings, door hardware and burners are not in any solid.
- A layer outside the arch (the Kähler fill) is in the solid but not in the heat loss: a
  shell region takes one material.
- Overlapping labels on a sheet are found by eye.
- A choice is listed but not ranked: nothing yet says which choices move the result most
  (`sweep.py` does it by hand).
