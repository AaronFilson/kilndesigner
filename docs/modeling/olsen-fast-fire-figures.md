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
| Bag walls and first shelves | `Acts as bagwall`; `First row is rowlock to make floor exit channel`; Fig. 5-44: `ROWLOCK BRICK 4½" SOLID ACROSS FROM FRONT TO BACK Acting as a bagwall`, `KILN FLOOR`, `SHELVES`, `NORMAL POST`, `PULL OUT BRICK FOR GAS BURNER`; p.141: "a row of rowlock bricks from back to front along the edge of the inlet flues on each side of the channel become the bagwall and supports for the first shelf, and makes the flue channel underneath. The second shelf, also using the rowlock row, acts as a bagwall and support for the next shelves… Two rows high is sufficient for the bagwall. The bagwall should be tight along the inlet flue area with more open spacing between bricks away from the flue" (the sentence ends on p.142) | A section at one side wall: the firebox's gas rising between the wall and two rowlock bricks, one on the floor and one on the first shelf, a shelf on each, then posts | Figs. 5-35, 5-44 | Laid 2026-12-08, and again from Fig. 5-35 on 2026-12-09 (the owner: "Use it"; "The bag walls as Fig. 5-35 draws them" below): at each side a row of bricks on edge (2½ in wide, 4½ in high) under the shelves' ends, as long as the shelves' plan (25 in), as Fig. 5-44 draws it across (the shelf covers the brick's whole top); the shelves across the two rows; a second row on the shelves over the first and the next shelves on it; then a third. The first row is tight; each row above it has one 3 in opening away from its inlet flue. The shelves' tops are 5½, 11 and 16½ in over the floor. Hard firebrick (a choice: it stands in the fire). 16 bricks | The text has the rows "along the edge of the inlet flues" (4½ in off the walls); under a 24 in shelf's ends they stand 6 in off, 1½ in further in. The figure is followed, since a row at the flue's edge would carry only 1 in of the shelf; Fig. 5-35 also draws the rows flush with the stack's sides. Fig. 5-35 draws three rows with a layer of shelves on each and gaps in the rows toward the back; the text has "two rows high is sufficient for the bagwall" and Fig. 5-44 a "NORMAL POST" on the second shelf. The model first took the text's two; since 2026-12-08 (later) it lays the figure's three, so the kiln has the six shelves its load counts and no post, which no source sizes (`kiln-settings.md` §3). How open the rows are laid away from the flues is not printed: laid tight. A row above the first has nothing to stand on in the 5½ in before the shelves, so the fire is not baffled there above 4½ in |
| Floor exit channel | Fig. 5-47: `KILN SHELF 12" x 24" x 1"`, `4½"` under it, `FLOOR EXIT CHANNEL`, `EXIT FLUE` with a size that reads 13½ x 7½ (the high-altitude flue), `EXIT FLUE ABOVE SHELF`, `Use soap to block gap during first part of firing`, `SOAP TRICK BRICK`; caption "Trick brick to open upper flue area on first shelf if needed" | The first shelf seen from the front with the exit flue behind it, part under the shelf and part over; the rows under the shelf dashed | Fig. 5-47 (p.142) | The space under the first shelves, between the two rows, is the way to the exit flue: 4½ in high. Of the 7½ in flue, 4½ in is under the shelf, 1 in behind its edge and 2 in over it; a soap closes the part over the shelf | The model's flue is the 9 in one; the figure draws the larger |
| Setting, plan | `12" X 24" X 1 SHELVES`; Fig. 5-43: `BACK`, `FRONT`, `4½"` at the side, `4½"-5"` at the front, `1" GAP` between shelves, `KILN SHELVES`, `OR`; p.142: "Lay out the shelves to be used on the ground, leaving a 4½in. space on both sides of the shelves (this area is for the inlet flues) and in front. Leave a 1in. gap between them and at the back (see Fig. 5-43). If the dimensions seem big because of the brick module… stay with them anyway" | Two plans: four shelves two by two, or three shelves laid across one behind another, each with the space at the sides and front | Fig. 5-43 (p.141), Fig. 5-47 | Two 12 by 24 in shelves a layer, laid across the kiln one behind the other: 24 in across in 36 in (6 in each side), 12 + 1 + 12 = 25 in front to back in 31½ in with 1 in at the back (5½ in at the front). Laid 2026-12-08, three layers (one on each row of the bag walls): the six shelves the load counts. The ware is not laid: no piece is sized | The printed spaces are 4½ in at the sides and 4½ to 5 in in front: with these shelves the kiln leaves 6 and 5½ in ("stay with them anyway" covers it) |
| Grate | `FIREBOX GRATE 24-27" LONG 12-13" WIDE 7-8" TALL` | | Fig. 5-39; Fig. 8-13 and its text, p.204; Fig. 5-36 | Not laid as a part. The heat model has it (24 by 12 in) and the flow case lets the wood gas off under its plan, against the firebox's closed end | Fig. 5-36 draws it midway between the side walls; p.204 has it "as far back in the firebox as possible, so that part of it is directly under the inlet flue". The owner (2026-12-09): follow the book, p.204 |
| Chimney | `CHIMNEY 9" X 9" X 14'`; `(Made from chimney flues)` | Broken in the drawing | Figs. 5-36, 5-37 | Built 2026-12-08: seven two-foot clay flue liners stood on the platform against the back wall, on the centre line; 9 in square inside (the printed size), the 14 ft taken as the liners' height from the platform (top 15 ft ½ in over the ground); the exit flue cut through the first liner's front | The wall is not printed: 0.63 in, a choice (`clay-flue-liners.md`: the 8½ in liner's, worked from a maker's weights); no listed liner is 9 in inside. Where the 14 ft is measured from is not printed. The platform is 18 in square and the liner 10¼ in: it stands at the platform's front, 3⅞ in spare at each side and 7¾ in behind. A damper is in both firing logs (p.142: "damper set at a quarter open"; p.309) and in no figure: not laid. Since 2026-12-09 the heat model and the flow case take one when asked, a slab across the flue at the back wall's top (this model's kind and place) |
| Frame | `ANGLE IRON FRAME BOLTED TOGETHER`; caption "2 x 2 x 3/16 in. … material bolted together"; `FLEX BOARD`; p.140: walls "backed by flexboard or a similar rigid board. Sheet metal can also be used" | A box of angles in perspective: four uprights, a rail round the top, one rail about half way up each of the two faces shown; no rail at the ground, no bolts | Fig. 5-36 | Laid 2026-12-09 (`fast_fire.frame`; the owner: "use the diagrams and pictures"): 13 lengths of L2x2x3/16, 44 ft, 108 lb. An upright wrapping each corner from the ground to the piers' top (63½ in); a rail round the top, lapped outside the uprights; a rail half way up (its top at 36 in, 0.57 of the height, a choice) at the two sides and the back | The sketch is a bare box: this model's are the back rails in two lengths, either side of the chimney's liner, and no half-way rail across the door. The board is not laid: For the owner, 2 |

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

The whole bill as laid (2026-12-09, the bag walls as Fig. 5-35 draws them): 146 firebricks
(90 in the foundation, 40 in the chimney's platform, 16 in the bag walls' three rows); 298 IFB
straights (249 in the walls, 33 in the door, the rest in the arch), 42 No. 1 arch, 7
featheredges, 7 two-inch bricks and one 13½ in straight; 4 floor shelves and pieces from 2
more; 6 setting shelves of 12 by 24 in; 13 lengths of angle (44 ft, 108 lb). 593 parts with
the chimney's seven liners and the frame. The three checks hold with the door, the bag walls
and their shelves laid, and no length of the frame shares space with a brick or a liner.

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

Against what the book prints of the kiln's firings (the figures are with the bag walls as
Fig. 5-35 draws them, 2026-12-09; with three tight rows, the first the chamber's whole depth,
flat out was 1.53 h and the paced firing 193 lb; with two rows, 1.45 h and 186 lb):

| The book | Page | The model | Reading |
|---|---|---|---|
| "in 1 hour and 55 minutes to Cone 10 flat", the same design at 6000 ft | p.309, under Table A-1 | Flat out with its load: 1.48 h (89 minutes) on 77 kg of dry wood; empty, 1.03 h | The model's fastest is just over three quarters of the fastest firing printed. It should be the sooner of the two: it is at sea level, and it leaves out the ground under the fireboxes, the glow from the two open mouths, the ware's own faces, and the stoking by turns ("never full-stoke both sides at once", p.142) |
| "capable of firing to Cone 10 in 3½ hours using a quarter of a cord of wood of any kind" | p.139 | Held to 360 °C an hour: 3.52 h on 76 kg dry, 190 lb as stoked. The fire takes 28 % of the chimney's air at 500 °C, 55 % at 900 °C and all of it at the end | The time is held, not found. The wood is under four tenths of a quarter cord at 2,000 lb a cord and a quarter at 3,000 (`combustion-and-masonry.md`, [S49]). "Less than a quarter of a cord" (p.143) holds; it does not say how much less, so this checks only that the model burns no more than the book |
| Table A-1's logged firing: 17 readings from 190 °C at 5 minutes to "Cone 10 down" at 4 h 5 min; "This time is slow" | p.309 | Followed reading by reading (`fire(logged=True)`): the model keeps to every reading but the first, on 27 to 64 % of the chimney's air, burning 94 kg dry (236 lb as stoked) | The log is well within the kiln, as the book's own remark says. The first reading (190 °C five minutes after lighting) the model is 15 °C under: its temperature is the brick's and the ware's, and where the log's was read is not printed |
| "Start with ¾-closed damper" (to 80 min); "Damper ½ open" (to 200 min); "Damper ¾ open" (to 260 min); "Damper fully open" | p.309 | The opening that passes the model's gas and takes the lift the fire has no use for: 0.20 to 0.44 of the flue from 20 to 80 min (0.19 to 0.31 at the readings from 20 to 50 min); 0.16 to 0.51 from 80 to 200 min; 0.26 to 0.31 from 200 to 245 min | The first stage agrees with a quarter open. From there the log's damper is wider than the model needs: the kiln as fired wanted more draft at the top than the model's fire does. That is the direction of everything the model leaves out. The damper's kind and place are not printed, and a slab's open share is not its flow's share, so this is a comparison of kind. **The flow model at three of the log's points, through the log's damper** (2026-12-10, `fluid-dynamics.md` §5.9): at 900 °C, half open, it draws 217 kg/h where the model's fire takes 211; at 720 °C, a third open (the log has a quarter), 160 against 199; at 1235 °C, two thirds open (the log has three quarters), 255 against 132, and the chamber does not hold on the model's fuel there. So the late damper being wider than the model's fire can use is not the heat model's fittings: a solver that finds its own flow passes the same air. The wood that would use that air at 1235 °C is 1.9 times the model's, the same direction and size as the book's quarter cord against the model's 236 lb. **Run 2026-12-11** (§5.9's last part): given 1.9 times the fuel there, the flow model's chamber takes 41.5 kW where it gave back 14 on the model's fuel (the log's climb wants about 38 kW kept in the whole kiln), with 28 kW burning outside the kiln; and half covering each mouth changes the air by 1 % at all three points, so a part cover on the mouths does not explain the late damper. A fitted case, not a test: the wood's weight is not printed |

So the 1-D model is on the fast and frugal side of every printed figure, by a quarter on time
and by an unknown amount on wood, and never contradicts one. Its rate of draft is on the same
side: 11.3 ft a second wide open at cone 10 against the book's 4 to 5 (p.79; "The mouths and
the damper" below). What would close it, in order of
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

## The owner's answers (2026-12-09)

Given after the first flow runs. For each, the figures and the text were read again that day
from crops (`scratch/fastfire/figure-notes.md` has every label and what is drawn, with where
in each crop).

| Question | Answer | What was done |
|---|---|---|
| Where the grate rests in its firebox | First: "It goes in the firebox centered, front to back and side to side." Then, shown p.204's sentence the same day: "follow the book for the grate, p.204 as far back as possible" | **Against the closed end**, part of it under the inlet flue, centred across the firebox: the flow case's place unless told (`grate=closed`), and what the heat model's grate was already described as. Two printed things bear on it and they differ: Fig. 5-36 (p.139), the section from the front, draws the grate with its fire standing midway between the two side walls; p.204's text has "making sure that the grate bisects the firebox (Fig. 8-13). The grate is placed as far back in the firebox as possible, so that part of it is directly under the inlet flue to the chamber above." The text is followed; the figure's place stays in the tool as `grate=centre` |
| How much of each mouth is open while firing | "The text does not say how much of the firebox mouth is covered, but it does say to learn the kiln and make adjustments. I take that to mean some people will close the mouth up partially to control the intake of air. That in combination with different damper settings needs to be taken into account." | The pages confirm the first part: nothing on pp.139-143, p.204 or p.309 says a mouth is covered while firing; the fireboxes are closed after it ("Firing complete, close damper and fireboxes", p.309; "The fireboxes should be sealed up when the firing is finished", p.204). The passage on learning the kiln is p.143: "It takes time to work out the kiln's personality and organize an efficient firing schedule and stacking arrangement." **Both holds are now in both models**: the heat model takes each mouth and the flue a share open (`fast_fire_heat.route`), the report has a table of the kiln at cone 10 by the two ("The mouths and the damper"), and the flow case cuts both (`inlets=0.5`, `damper=0.5`). What they show is under "The mouths and the damper" below |
| The bag walls (where they stand, their brick, how open, three rows or two) | "The figure 5-35 diagrams how the placement of bricks in the stacking of the shelves is the bag wall, and it shows where the gaps and cut off is. Use it." | Laid from it: "The bag walls as Fig. 5-35 draws them" below. Three rows, under the shelves' ends, as long as the shelves, the first tight, each of the two above open in one place away from its inlet flue |
| The door's place, the frame, the ware | "Use the diagrams and pictures." | The door's place in the wall's thickness is in no figure or photograph (Fig. 5-35 draws the opening empty; Fig. 5-41, the photograph of the bricked door, does not show the wall's edge): it stays flush inside, a choice. The frame is laid from Fig. 5-36's sketch (the ledger's row; "For the owner", 2, for what the sketch leaves to the model). The ware: no line figure draws any, and the photographs show a few bowls (Fig. 5-40) and another, larger kiln's shelves (Fig. 5-42); p.142: "The kiln can fire with a loose stacking as well as a tight one." It stays unlaid: nothing gives a piece a size |

### The bag walls as Fig. 5-35 draws them

Fig. 5-35 is a cut-away seen from off the front left corner (its caption says "cut-away
view"; the face lettered `FRONT` carries the two piers). The left side wall is cut away, so
the left bag wall is seen whole and the right one is not drawn. Read at 600 dpi
(`p126-0.21_0.8_0.42_0.87-600dpi.png`):

```
shelf 3  ==========================|=========================
row 3    [====]##[==]              |[====][====]H
shelf 2  ==========================|=========================
row 2    [====]##[==]              |[====][====]H
shelf 1  ==========================|=========================
row 1    [====][====]              |[====][====]H
         BACK                                            FRONT
```

(`#` a dark gap, `H` a hatched end face, `|` a line under the joint between the two shelves.)

| Drawn | Laid |
|---|---|
| Three rows of bricks on edge, a layer of two shelves on each, nothing on the top layer | Three rows, six shelves (as before) |
| Every row's front end at the shelves' front edge and its back end at their back edge | Every row as long as the shelves' plan, 25 in. **Changed:** the first row ran the chamber's whole depth, 31½ in, on p.141's "from back to front" |
| The first row without a gap | The first row tight |
| The two upper rows with one dark gap each, toward the back, between the first brick from the back and a shorter one | Each upper row at the left: a half brick at the back, 3 in open, and the row tight from there to the front. **Changed:** every row was tight |
| Two bricks to each 12 in shelf: the sketch's bricks are about two thirds of a brick against its own shelves | The count's order is kept and the lengths are the real brick's. 3 in is what a 12 in shelf leaves between two half bricks, and the gap is drawn about a quarter of a shelf long. A labelled choice (`bag_wall.gap`) |
| The right rows: not drawn | The left rows turned end for end, open toward the front. p.141: "The bagwall should be tight along the inlet flue area with more open spacing between bricks away from the flue". The left rows' flue is at the front and their gap at the back; the right rows' flue is at the back |
| The rows flush with the shelves' side edges | Under the shelves' ends (as before): 6 in off the side walls |

What it changed: the bag walls are 16 bricks to buy where they were 19 (the bill's hard brick
146 where it was 149), 18 pieces; the solid has 580 parts; with 9.6 kg less brick standing
in the fire the kiln's fastest firing is 1.48 h where it was 1.53 and the paced one burns
190 lb where it burned 193. The three laying checks hold. (580 parts before the frame.)

Still read two ways by the sources and laid as Fig. 5-35 has it: three rows, where p.141 has
"two rows high is sufficient for the bagwall" and Fig. 5-44 and Fig. 5-36 put the upper
shelves on posts. The brick's kind is printed nowhere (hard firebrick, a choice).

### The mouths and the damper

From the heat model at cone 10, air ratio 0.9 (the report's table; the shell loses 19.8 kW):

| Mouths open | Damper open | Air drawn, kg/h | Kept over the shell's loss, kW | The mouths' glow at most, kW |
|---|---|---|---|---|
| all | all | 284 | 51 | 73 |
| ½ | all | 283 | 51 | 36 |
| ¼ | all | 280 | 50 | 18 |
| all | ½ | 222 | 37 | 73 |
| all | ¼ | 124 | 14 | 73 |
| ½ | ½ | 222 | 37 | 36 |

- **The damper holds the air; the mouths hardly do.** The two mouths are 337½ sq in before
  an exit flue of 67½: covered to a quarter they still pass 99 % of the air. So a firer who
  part covers a mouth is not throttling this kiln's air by it, in the model.
- **What a cover on the mouths does is keep heat in.** "The mouths' glow at most" is what
  the open part radiates to the room if it is black and as hot as the chamber's faces. It
  is an upper figure (a firebox's faces near an open mouth are cooler, and wood stands in
  the mouth) and it is not taken from the heat kept. Wide open it is more than the fire
  leaves over the shell's loss; half covered it is under it. **The flow model's own figure
  is far under the bound:** with each firebox face at its own temperature the two mouths,
  wide open, radiate 8.9 kW and lose 4.4 kW more in gas leaving under their lintels, 13 to
  21 kW in all by two ways of reading it (`fluid-dynamics.md` §5.8). A mouth looks into
  its firebox, whose faces settle near 800 °C, not into the chamber. So a cover on the
  mouths is worth 5 to 8 % of the fire at the most, and wide open the kiln still holds
  cone 10.
- **Both holds, run in the flow model** (`ff-half`, `ff-damp`, `ff-both`; `fluid-dynamics.md` §5.8,
  one 15 s run each):

  | | Wide open | Each mouth half covered | Damper half in | Both |
  |---|---|---|---|---|
  | Air, flow model, kg/h (of its wide-open air) | 254 | 252 (99 %) | 187 (74 %) | 185 (73 %) |
  | Air, heat model, kg/h (of its wide-open air) | 284 | 283 (99.7 %) | 222 (78 %) | 222 (78 %) |
  | Chamber's middle over the room, Pa | +1.4 | +1.3 | +4.2 | +4.0 |
  | Gas leaving under the two lintels, kg/h | 65 | 6 | 93 | 8 |
  | Out of the two mouths, radiation and gas, kW | 13 | 5 | 18 | 6 |
  | Heat to the chamber's faces and shelves, kW | 43.5 | 48.8 | 24.9 | 30.3 |

  The heat model's two claims hold: half a mouth costs no air, the damper does (a little
  more in the flow model). What the heat model does not have is the spill. A wide-open
  mouth lets warm gas out under its lintel over the incoming air: a fifth of what comes
  in, and a third with the damper half in, when the chamber stands 4 Pa over the room. A
  cover from the lintel down to half stops it and the chamber takes 5 kW more. So in the
  flow model the cover and the damper go together, which is one reading of the book's
  "learn the kiln". The fall in heat kept under the damper (to 57 %) is at the heat
  model's fuel, a richer fire than set on the flow model's air; it is not a rate.
  With both holds the cover gives the same 5 kW it gives with the damper out, and the air
  is the damper's alone.
- **The damper as modelled:** a slab a shelf thick across the flue at the back wall's top,
  open the flue's whole width for a share of its depth. Its kind and place are printed
  nowhere (p.141 has only "A passive damper air hole can be built into the back of the
  chimney"); its settings are in both logs: a quarter open at 677 °C, half at 760 °C, three
  quarters at 993 °C (Table 5-2, p.142); "¾-closed" at the start, half open at 790 °C, three
  quarters at 1205 °C, fully open after the cone is down (Table A-1, p.309).
- **The book's rate of draft** (p.79: 4 to 5 ft a second past 2000 °F) against the model's
  11.3 ft a second wide open: a kiln at the book's rate takes about two fifths of the air
  this path can draw, which in the table is the damper a quarter to a half open. The
  book's logs have the damper three quarters open there. Both say the kiln as fired draws
  well under what the model's path can; they do not agree on how far under.

## For the owner

Noted, not asked: with a sixth course the model counts 108 bricks where p.140 prints 109; the
floor shelves' thickness (1 in) is a choice; the "12 to 16 cu ft" of p.140 is read as the
setting's space, not the chamber's 28 cu ft; the door stands flush inside the piers.

1. *(Closed 2026-12-09: the grate follows p.204, as far back as possible. A 24 in grate
   pushed back has 4½ in of itself under the flue; midway along the 40½ in firebox, as
   Fig. 5-36 draws it, it would stop 3¾ in short of the flue's edge.)*
2. **The angle-iron frame** (Fig. 5-36, p.139: `ANGLE IRON FRAME BOLTED TOGETHER`; caption:
   "2 x 2 x 3/16 in. … material bolted together"; `FLEX BOARD`). What the sketch draws: an
   upright at each of four corners, a rail round the top, and one rail about half way up
   each of the two faces it shows (0.55 to 0.6 of the height). It draws no rail at the
   ground and no bolts, and prints no length. `FLEX BOARD` is lettered on one face's upper
   panel; p.140 has the walls "backed by flexboard or a similar rigid board. Sheet metal
   can also be used". Laid as drawn, with three things the sketch does not settle taken by
   the model: no half-way rail across the front, where it would cross the door; the back's
   rails in two lengths, stopping at the chimney's liner (the sketch has no chimney); the
   frame as high as the piers and the back wall, 63½ in (the section beside it draws its
   top bar on the walls' top, over the arch). Not laid: the board. Nothing sizes it, and
   the library has no such board, so it is in neither the solid nor the heat.
3. **The ware.** No piece is sized or weighed in any figure or photograph, so none is laid;
   the load's weight is a kiln maker's test figure for the setting's space.
