# Olsen's fast-fire wood kiln: the figure ledger

Started 2026-12-08, for the brick-by-brick model (`core/src/kilndesigner/resolved/fast_fire.py`,
`examples/resolved/olsen-fast-fire.yaml`; build it with
`scripts/modeling/kiln.py examples/resolved/olsen-fast-fire.yaml`, which writes the report,
the sheet and the solid to `out/olsen-fast-fire/`). The source is Olsen, *The Kiln Book*, 4th ed.,
pp.139-143 (PDF pages 126-130), with pp.199 and 204-205 on the grate and p.309's firing log.
Figures read from crops at 400 dpi (`scratch/pdf-cache/kiln-reference/p126-…`, `p127-…`).

Read first, as the process asks: the design record `examples/design2/fast-fire.yaml` (every
printed value with its page, the owner's answers, the open questions) and
`docs/kilns/olsen/fast-fire.md`. Where this ledger takes a reading the record already settled,
it says so.

**Outside the book** (process step 1.6; searched 2026-12-08, notes in
`scratch/fastfire/outside-sources.md`, not yet checked page by page): nothing by the designer
was found that prints sizes, a brick list or course drawings beyond the book. No patent. Three
builders' accounts give numbers for kilns of their own sizes (a 36 by 40½ in plan with 3 in
K-23 walls reaching 1280 °C in 4 to 4½ hours and 18 hours in hard brick; a kiln with walls
33 in to the arch firing 12 hours to 2350 °F; one that took 35 firings to get under 16 hours).
They are not this kiln's sizes and are not used.

## What the figures draw brick by brick, and what they don't

| Part | Drawn to the brick? | Count printed |
|---|---|---|
| The firebox foundation | Yes: Fig. 5-37 draws one course in plan with every joint; Fig. 5-39 draws the five courses in perspective with their joints broken | "LOW DUTY FIREBRICK 90 required"; "Add 6th row for high altitude 109 bricks required" |
| The chimney's platform | Its outline only | "40 BRICKS FOR CHIMNEY FOUNDATION" |
| The floor | Fig. 5-39 draws four shelves and the two flues; the photograph Fig. 5-38 shows shelves and pieces | "18" X 18" MULLITE SHELVES" |
| The chamber's walls, the arch | Outlines only (Fig. 5-35), with the words for how they are laid | none |
| The door, the bag walls | Words and a section (Figs. 5-41, 5-44) | none |

So the foundation is laid from the drawing and checked by its count. Everything above it is
laid by rule (stretcher courses, HarbisonWalker's arch and skewback), each rule a labelled
choice, and checked as a mason would: nothing overlapping, nothing hanging, every joint broken.

## The ledger

| Feature | Printed | Drawn | Where | Reading | Doubt |
|---|---|---|---|---|---|
| Foundation, plan | `45"`, `(5 BRICKS)`; `40½"`, `4½ BRICKS`; `13½"` across a `FIREBOX` | Three walls across, five, four and five bricks end to end; a wall of two bricks closing the front channel at the left and the back channel at the right; the four-brick wall between those two | Fig. 5-37 (chimney at the top: the back) | 45 by 40½ in; walls one brick (4½ in) wide; two channels of 13½ in. Source values | None: 4½ + 13½ + 4½ + 13½ + 4½ = 40½, and 4½ + 36 + 4½ = 45 |
| Foundation, courses | `LOW DUTY FIREBRICK 90 required`; `Add 6th row for high altitude 109 bricks required` | Five courses, joints broken, the long face marked `FRONT` | Fig. 5-39 | Five courses of 18. The second course is this model's (each corner turned the other way) | p.140's text: "6 bricks tall". The owner's answer (2026-10-29, the record): five, a sixth at altitude. Six courses of 18 are 108, one fewer than the printed 109 |
| Firebox mouths | | The back channel open on the left side, the grate drawn going into it; the front channel open on the right (Fig. 5-37) | Figs. 5-37, 5-39 | Each channel open its whole width and height at one end | |
| Inlet flues into the chamber | `CHAMBER INLET FLUES 4½" x 13½"` | Hatched in plan at each channel's closed end, next the short wall; dark slots in the floor | Figs. 5-37, 5-39 | 4½ by 13½ in through the floor: the front channel's at the left, the back channel's at the right | |
| Chimney platform | `40 BRICKS FOR CHIMNEY FOUNDATION` | A block two bricks wide behind the back wall, drawn about 13½ in deep; a dashed outline round it (the larger chimney for altitude) | Fig. 5-37 | 18 by 18 in: eight bricks a course, 40 in five courses. A choice; the owner (2026-12-08): what 40 bricks works out to | As drawn (18 by 13½ in) five courses are 30 bricks. The printed count is followed |
| Floor | `18" X 18" MULLITE SHELVES`; p.140: "To span the firebox channels kiln shelves can be used… The area around the inlet flue must be shimmed up with shelf pieces (or wedges) to the level of the shelves" | Four shelves, the front pair and the back pair offset sideways, a flue slot at the left front and the right back | Fig. 5-39, Fig. 5-38 (photograph) | Two rows of two. Each row stops one brick short of its channel's closed end (the flue). The rows stand midway front to back, so each shelf bears 2¼ in on the wall each side of its 13½ in channel: no other place bears on both. Pieces of shelf make up the rest | The shelves' thickness is not printed: 1 in, a choice |
| Chamber, plan | `27"` between the two front piers; p.140: "single brick wall thickness"; "2300°F… insulation firebricks 4½in. thick" | The walls flush with the foundation's outside | Fig. 5-35 | Outside 45 by 40½ in; inside 36 by 31½ in; the 27 in is the door, between two piers of 4½ in. (The record's reading, P5-c2a-01) | Read as the chamber's width the 27 in does not close: 45 less two 4½ in walls is 36 |
| Chamber, height | `36"-40"` floor to the side walls' top | | Fig. 5-35 | Sixteen courses, 40 in. A choice; the owner (2026-12-08): stay with it | Fifteen courses are 37½ in. Olsen's rule (p.140: "three times the height of the kiln's chamber plus the height of the firebox, plus an additional 1ft… for every 3ft… the flue gases travel horizontally"), floor to crown: read as three times chamber and firebox together it gives 14.2 ft with sixteen courses and 13.6 ft with fifteen; read as three times the chamber, then the firebox, 12.2 and 11.5 ft before the level run. The printed chimney is 14 ft: sixteen is nearer either way |
| Volume | p.140: "a 12 to 16cu.ft kiln" | | | Not the chamber's 28 cu ft: two 12 by 24 in shelves under 36 to 40 in are 12 to 13⅓ cu ft. It is the setting's space | For the owner if it matters |
| Exit flue | `EXIT FLUE 9" X 7½"`; `For high altitude increase exit flue to 13½" x 7½"` | At the back wall's foot on the centre line | Figs. 5-35, 5-36, 5-40 | 9 in wide, three courses high | Nothing drawn spans it. A 9 in brick over a 9 in opening bears on nothing (the support check finds it): a 13½ in straight, a choice the owner found reasonable (2026-12-08) |
| Skewbacks | `FEATHEREDGE SKEWBACK`; p.140: "Standard featheredge bricks are used for the skewback" | A dark wedge on each side wall's top | Fig. 5-35 | HarbisonWalker's skew for a 4½ in arch at 1½ in a foot: a featheredge and a 2 in brick (`brick-shapes.md`), both on edge | |
| Arch | `4½" ARCH`; p.140: "a standard arch is laid using No.1 arch bricks in combination with straights. A bonded arch…" | Sprung between the side walls, its barrel front to back | Fig. 5-35 | One brick thick; the rise is what the featheredge's slope gives (4.46 in on 36 in: 1.49 in a foot); 12 No. 1 arch and 5 straights a ring by HarbisonWalker's method; rows breaking joint | The bricks' inside faces add to 1.4 % more than the arch's inside |
| Arch's ends | p.140: "The back wall is laid up past the arch… The arch butts against the back wall and the door rowlock bricks will go up past the arch also" | The back wall above the arch, hatched | Fig. 5-35 | The arch runs from the piers' backs to the back wall's face (31½ in); the back wall and the piers rise four courses past the springing | Whether the piers rise with the door is not said. The owner (2026-12-08): they do, like the back wall |
| Door | `DOOR LAID IN ROWLOCK`; p.141: "bricked up using either stretchers (4½in.) or rowlocks (2½in.)"; "an empty hole, about 2½ x 2½in., is left open at the top center of the door"; p.140: "the door rowlock bricks will go up past the arch also" | The photograph (Fig. 5-41) shows the door bricked and numbered brick by brick | Figs. 5-35, 5-41 | Laid 2026-12-08: bricks on edge, 2½ in thick and 4½ in a course, three to a course in the 27 in opening, alternate courses begun with a half, eleven courses (49½ in from the floor, past the arch's top at 49 in; a choice), the hole notched out of the top course's middle brick. 33 bricks | Where the 2½ in stands in the 4½ in of the piers is not printed: flush inside, so it closes the arch's open end (this model's). Eleven courses stop ½ in short of the piers' top (50 in) |
| Bag walls and first shelves | `Acts as bagwall`; `First row is rowlock to make floor exit channel`; Fig. 5-44: `ROWLOCK BRICK 4½" SOLID ACROSS FROM FRONT TO BACK Acting as a bagwall`, `KILN FLOOR`, `SHELVES`, `NORMAL POST`, `PULL OUT BRICK FOR GAS BURNER`; p.141: "a row of rowlock bricks from back to front along the edge of the inlet flues on each side of the channel become the bagwall and supports for the first shelf, and makes the flue channel underneath. The second shelf, also using the rowlock row, acts as a bagwall and support for the next shelves… Two rows high is sufficient for the bagwall. The bagwall should be tight along the inlet flue area with more open spacing between bricks away from the flue" (the sentence ends on p.142) | A section at one side wall: the firebox's gas rising between the wall and two rowlock bricks, one on the floor and one on the first shelf, a shelf on each, then posts | Figs. 5-35, 5-44 | Laid 2026-12-08: at each side a row of bricks on edge (2½ in wide, 4½ in high) the chamber's whole depth, under the shelves' ends, as Fig. 5-44 draws it (the shelf covers the brick's whole top); the shelves across the two rows; a second row on the shelves over the first, as long as the shelves are, and the next shelves on it; then a third, as Fig. 5-35 draws. The shelves' tops are 5½, 11 and 16½ in over the floor. Hard firebrick (a choice: it stands in the fire). 19 bricks | The text has the rows "along the edge of the inlet flues" (4½ in off the walls); under a 24 in shelf's ends they stand 6 in off, 1½ in further in. The figure is followed, since a row at the flue's edge would carry only 1 in of the shelf; Fig. 5-35 also draws the rows flush with the stack's sides. Fig. 5-35 draws three rows with a layer of shelves on each and gaps in the rows toward the back; the text has "two rows high is sufficient for the bagwall" and Fig. 5-44 a "NORMAL POST" on the second shelf. The model first took the text's two; since 2026-12-08 (later) it lays the figure's three, so the kiln has the six shelves its load counts and no post, which no source sizes (`kiln-settings.md` §3). How open the rows are laid away from the flues is not printed: laid tight. A row above the first has nothing to stand on in the 5½ in before the shelves, so the fire is not baffled there above 4½ in |
| Floor exit channel | Fig. 5-47: `KILN SHELF 12" x 24" x 1"`, `4½"` under it, `FLOOR EXIT CHANNEL`, `EXIT FLUE` with a size that reads 13½ x 7½ (the high-altitude flue), `EXIT FLUE ABOVE SHELF`, `Use soap to block gap during first part of firing`, `SOAP TRICK BRICK`; caption "Trick brick to open upper flue area on first shelf if needed" | The first shelf seen from the front with the exit flue behind it, part under the shelf and part over; the rows under the shelf dashed | Fig. 5-47 (p.142) | The space under the first shelves, between the two rows, is the way to the exit flue: 4½ in high. Of the 7½ in flue, 4½ in is under the shelf, 1 in behind its edge and 2 in over it; a soap closes the part over the shelf | The model's flue is the 9 in one; the figure draws the larger |
| Setting, plan | `12" X 24" X 1 SHELVES`; Fig. 5-43: `BACK`, `FRONT`, `4½"` at the side, `4½"-5"` at the front, `1" GAP` between shelves, `KILN SHELVES`, `OR`; p.142: "Lay out the shelves to be used on the ground, leaving a 4½in. space on both sides of the shelves (this area is for the inlet flues) and in front. Leave a 1in. gap between them and at the back (see Fig. 5-43). If the dimensions seem big because of the brick module… stay with them anyway" | Two plans: four shelves two by two, or three shelves laid across one behind another, each with the space at the sides and front | Fig. 5-43 (p.141), Fig. 5-47 | Two 12 by 24 in shelves a layer, laid across the kiln one behind the other: 24 in across in 36 in (6 in each side), 12 + 1 + 12 = 25 in front to back in 31½ in with 1 in at the back (5½ in at the front). Laid 2026-12-08, three layers (one on each row of the bag walls): the six shelves the load counts. The ware is not laid: no piece is sized | The printed spaces are 4½ in at the sides and 4½ to 5 in in front: with these shelves the kiln leaves 6 and 5½ in ("stay with them anyway" covers it) |
| Grate | `FIREBOX GRATE 24-27" LONG 12-13" WIDE 7-8" TALL` | | Fig. 5-39; p.204 | Not laid as a part. The heat model has it (24 by 12 in) and the flow case lets the wood gas off under its plan | Where it rests in the firebox is not drawn: For the owner, 8 |
| Chimney | `CHIMNEY 9" X 9" X 14'`; `(Made from chimney flues)` | Broken in the drawing | Figs. 5-36, 5-37 | Built 2026-12-08: seven two-foot clay flue liners stood on the platform against the back wall, on the centre line; 9 in square inside (the printed size), the 14 ft taken as the liners' height from the platform (top 15 ft ½ in over the ground); the exit flue cut through the first liner's front | The wall is not printed: 0.63 in, a choice (`clay-flue-liners.md`: the 8½ in liner's, worked from a maker's weights); no listed liner is 9 in inside. Where the 14 ft is measured from is not printed. The platform is 18 in square and the liner 10¼ in: it stands at the platform's front, 3⅞ in spare at each side and 7¾ in behind. A damper is in the firing log (p.142: "damper set at a quarter open") and in no figure: not modelled |
| Frame | `ANGLE IRON FRAME BOLTED TOGETHER`, 2 x 2 x 3/16 in; `FLEX BOARD` | | Fig. 5-36 | Not modelled yet | |

## The envelope's sums

- Across: 4½ (wall) + 4½ (pier) + 27 (door) + 4½ + 4½ = 45 in. Inside 36 in.
- Front to back: 4½ + 13½ + 4½ + 13½ + 4½ = 40½ in. Inside 31½ in.
- Up: 5 × 2½ = 12½ (foundation) + 1 (shelf) = 13½ in to the floor; + 16 × 2½ = 53½ in to the
  springing; + 4.46 = 57.96 in to the crown's inside; the back wall's top at 63½ in.
- The shelves: 2 × 18 = 36 in across, leaving 4½ in (the flue) and 4½ in (the short wall);
  2 × 18 = 36 in front to back on 40½ in, 2¼ in spare at each end.

## What the model's checks say (2026-12-08)

| Check | Printed | Model |
|---|---|---|
| Firebricks in the foundation | 90 | 90 |
| With a sixth course | 109 | 108 |
| Bricks in the chimney's platform | 40 | 40 |
| Bricks in one place | | none |
| Bricks hanging | | none (one, with a 9 in brick over the exit flue) |
| Joints not broken | | none |

The whole bill as laid: 149 firebricks (90 in the foundation, 40 in the chimney's platform, 19
in the bag walls' three rows); 298 IFB straights (249 in the walls, 33 in the door, the rest in
the arch), 42 No. 1 arch, 7 featheredges, 7 two-inch bricks and one 13½ in straight; 4 floor
shelves and pieces from 2 more; 6 setting shelves of 12 by 24 in. 582 parts with the chimney's
seven liners. The three checks hold with the door, the bag walls and their shelves laid.

## The heat and the draft, against the book's firings (2026-12-08)

`resolved/fast_fire_heat.py` fires the kiln as the groundhog is fired: a stoked fire on the
kiln's own draft (`stoked`), the chimney's gas cooling on its own thin walls (`chimney`). What
the file adds for it, each with its source or its reason: the grate (Fig. 8-13, p.204: 24 by
12 in, ¾ in rod 1½ in on centre; its height 7 in, a choice), the wood (air-dried, 12 % water,
18.5 MJ/kg dry: no wood or place is printed), how it is fired (clear at 1.2, reducing at 0.9
from 900 °C: choices of use), the load (139 lb of ware at a kiln maker's 160 kg/m³ of the
setting's 13.9 cu ft; six shelves at Olsen's 20.5 lb: both choices), and the book's own firings
under `printed`, checked and never used.

What the model makes of it, at cone 10 (1285 °C):

| Figure | Model |
|---|---|
| Loss through the shell | 19.8 kW: firebox walls 9.3, side walls 3.5, door 2.5, back wall 2.0, arch 1.8, front piers 0.7 |
| Air the chimney draws, reducing at 0.9 | 284 kg/h, burning 53.6 kg/h of dry wood: 290 kW, of which 71 kW stays in the kiln |
| Lift | 40.6 Pa. The turn up from the exit flue into the chimney takes 16.2 Pa of it, the entry to the exit flue 5.7 Pa and the chimney's top 5.9 Pa; everything before the exit flue 6.7 Pa |
| Gas in the chamber / leaving the chimney | 1367 °C / 842 °C |

Against what the book prints of the kiln's firings (the figures are with the bag walls' three
rows, laid later on 2026-12-08; with two rows flat out was 1.45 h and the paced firing 186 lb):

| The book | Page | The model | Reading |
|---|---|---|---|
| "in 1 hour and 55 minutes to Cone 10 flat", the same design at 6000 ft | p.309, under Table A-1 | Flat out with its load: 1.53 h (92 minutes) on 79 kg of dry wood; empty, 1.08 h | The model's fastest is four fifths of the fastest firing printed. It should be the sooner of the two: it is at sea level, and it leaves out the ground under the fireboxes, the glow from the two open mouths, the ware's own faces, and the stoking by turns ("never full-stoke both sides at once", p.142) |
| "capable of firing to Cone 10 in 3½ hours using a quarter of a cord of wood of any kind" | p.139 | Held to 360 °C an hour: 3.52 h on 77 kg dry, 193 lb as stoked. The fire takes 28 % of the chimney's air at 500 °C, 55 % at 900 °C and all of it at the end | The time is held, not found. The wood is under four tenths of a quarter cord at 2,000 lb a cord and a quarter at 3,000 (`combustion-and-masonry.md`, [S49]). "Less than a quarter of a cord" (p.143) holds; it does not say how much less, so this checks only that the model burns no more than the book |
| Table A-1's logged firing: 17 readings from 190 °C at 5 minutes to "Cone 10 down" at 4 h 5 min; "This time is slow" | p.309 | Followed reading by reading (`fire(logged=True)`): the model keeps to every reading but the first, on 27 to 65 % of the chimney's air, burning 96 kg dry (240 lb as stoked) | The log is well within the kiln, as the book's own remark says. The first reading (190 °C five minutes after lighting) the model is 20 °C under: its temperature is the brick's and the ware's, and where the log's was read is not printed |
| "Start with ¾-closed damper" (to 80 min); "Damper ½ open" (to 200 min); "Damper ¾ open" (to 260 min); "Damper fully open" | p.309 | The opening that passes the model's gas and takes the lift the fire has no use for: 0.19 to 0.31 of the flue at 20 to 50 min; 0.15 to 0.56 from 80 to 200 min; 0.25 to 0.32 from 200 to 245 min | The first stage agrees with a quarter open. From there the log's damper is wider than the model needs: the kiln as fired wanted more draft at the top than the model's fire does. That is the direction of everything the model leaves out. The damper's kind and place are not printed, and a slab's open share is not its flow's share, so this is a comparison of kind |

So the 1-D model is on the fast and frugal side of every printed figure, by a fifth on time
and by an unknown amount on wood, and never contradicts one. What would close it, in order of
likely size: the two mouths' glow and the ground (both lower the heat kept at the top), one
firebox resting while the other burns (spare air through the resting one), and the altitude of
the two firings the book times (6000 and 8600 ft: a fifth to a quarter less air by weight).

**In hard brick** (p.142: "It can be built with Insulation bricks or hard bricks"; tried with
`scratch/fastfire/hardbrick.py`, the chamber and the door in the foundation's firebrick, when
the bag walls had two rows): the
loss at cone 10 is 67.9 kW where the fire leaves 70.8 kW in the kiln, so it only just gets
there: 6.85 h flat out on 363 kg of dry wood (910 lb as stoked), 4.7 times the insulating
build's time. The book times no hard-brick kiln of this size (p.143's "12 to 14 hours" is a
40 cu ft kiln's average, not a fastest). One builder's account outside the book has 4 to 4½ h
in K-23 and 18 h in hard brick for a kiln near this size, a ratio of 4 to 4½: the same kind of
ratio, from a source this model does not use.

**The report** (`resolved/fast_fire_report.py`, 2026-12-08) carries all of the above as checks,
with the logged firing reading by reading (`out/olsen-fast-fire/report.md`, "The book's logged
firing, followed"). It also holds the kiln to the book's own rules, and three things show:

- **The flues are not equal.** p.78's rule for natural draft is inlet flues = exit flue =
  chimney. This kiln's two inlet flues are 121½ sq in together, its exit flue 67½ and its
  chimney 81: the inlets are 80 % over the exit. The book's altitude flue (13½ by 7½ in,
  101 sq in) is nearer. The report says "differs" and leaves it: both sizes are printed.
- **The brick is fired over its rating.** Fig. 5-35 prints "2300 IFB" for a kiln the book
  fires to cone 10 (2345 °F). The report says so at the walls, the arch and the door.
- **The grates are 7.1 times the chimney's section**, inside the 7 to 10 of pp.76-77.

The chimney's height by p.140's rule is a note, not a verdict: the rule reads two ways (12.2
or 14.2 ft before the level run) and the print is 14 ft.

Not yet set against the model: Table 5-2's first firing at the Anderson Ranch (p.142: an
18 cu ft kiln, ten hours to cone 10 everywhere) and p.143's 40 cu ft kiln, which are other
sizes of the type.

## The owner's answers (2026-12-08)

Each stays a labelled choice in the file, with the owner's words added to its reason: the owner
found the choice reasonable, no source prints it.

1. **What spans the exit flue:** "a 13.5" is reasonable, stay with that."
2. **Courses to the springing:** "16 is reasonable, stay with that."
3. **The chimney's platform:** "go with what 40 bricks works out to." So 18 by 18 in, eight
   standard bricks a course, as laid. The owner adds that the text allows common brick there, and
   common bricks tend to be smaller, "but I do not need that complication in the model now": the
   platform is standard 9 in bricks. (The passage was not found in the page's OCR text; the page
   has not been read again for it.)
4. **The front piers** (p.139 Fig. 5-35; p.140: "The back wall is laid up past the arch… The arch
   butts against the back wall and the door rowlock bricks will go up past the arch also"): they
   rise past the arch, like the back wall. As laid: four courses past the springing, so the arch
   closes against a fixed wall at both ends and the door's bricking fills only the 27 in opening.
5. **The foundation's second course** (p.140 Figs. 5-37 and 5-39 give the first course brick for
   brick and five courses with broken joints, not how the second turns its corners): each corner
   turned the other way, odd courses as the first and even as the second. As laid.

## For the owner

Noted, not asked: with a sixth course the model counts 108 bricks where p.140 prints 109; the
floor shelves' thickness (1 in) is a choice; the "12 to 16 cu ft" of p.140 is read as the
setting's space, not the chamber's 28 cu ft.

Open since the door and the bag walls were laid (2026-12-08), none of them stopping the work:

1. **Where the bag walls stand.** Under the shelves' ends, 6 in off the side walls (Fig. 5-44),
   not at the inlet flues' edge, 4½ in off (p.141's words). It moves each row 1½ in.
2. **Where the door stands in the piers' 4½ in:** flush inside.
3. **The bag walls' brick:** hard firebrick. Fig. 5-44 prints "SOLID" and no material.
4. **How open the bag walls are laid** away from the flues: tight. With open joints the fire
   would reach the floor's exit channel under the first shelves without passing the ware.
5. **Three rows or two, and posts.** Fig. 5-35 (p.139) draws three rows of bricks on edge with
   a layer of shelves on each; p.141 says "two rows high is sufficient for the bagwall" and
   Fig. 5-44 draws a "NORMAL POST" on the second shelf. The model lays the figure's three
   rows. With two rows and posts above, the posts need a size: none is printed.
6. **The angle-iron frame** (Fig. 5-36, p.139: "ANGLE IRON FRAME BOLTED TOGETHER", 2 x 2 x
   3/16 in, "FLEX BOARD"). The sketch shows a box of angles round the kiln: an upright at
   each corner and a rail round the top are clear; a rail part way up one side, what runs at
   the ground, and which face the board covers and how much of it are not. No length is
   printed. It is not laid. To lay it the model needs: which rails there are beside the top
   ones, and the board's face and height. (The section beside the sketch also draws the side
   walls rising to the frame's top bar, above the arch's springing, where the model stops
   them at the springing under the skewbacks.)
7. **The ware.** No piece is sized or weighed, so none is laid; the load's weight is a kiln
   maker's test figure for the setting's space.

Open since the kiln's first flow runs (2026-12-09; `fluid-dynamics.md` §5.7):

8. **Where the pull-out grate rests in its firebox.** Fig. 5-39 (p.140) draws it outside the
   mouth with an arrow in, and prints its size (24 to 27 in long in a firebox 36 in long); no
   figure draws it in place. Against the closed end it sits under the inlet flue; just inside
   the mouth it stops 9 to 12 in short of the closed end. The flow case takes either (`grate=closed`, the
   default, or `grate=mouth`). It matters: by the mouth 44 kW more of the fire burns in the
   firebox and the chamber's faces and shelves take 18 % less. The air does not change.
9. **How much of each mouth is open while the kiln is fired.** Fig. 5-37 draws each channel
   open its whole width and height at one end, and the model has it so (337½ sq in the two).
   At cone 10 the flow run has about 80 kW leaving by them, radiation and hot gas over the
   mouth's top, where the 1-D model has nothing; a mouth partly bricked or covered between
   stokings would lose much less. No word of covering a mouth during a firing was found in
   the cached text of pp.139 to 143 (the log's last line, "kiln shut down and closed up", is
   after it); the text there is machine-read with words run together, so this is not a
   reading of the pages.
