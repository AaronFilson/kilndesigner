# The Olsen 50, patent: figure ledger (2026-12-05)

One of two models of Olsen's 50 cu ft updraft, which the owner named on 2026-12-05:

- **patent** (this one): `examples/resolved/olsen-50-patent.yaml`, kind `updraft-box`
  (`core/src/kilndesigner/resolved/updraft_box.py`). A patent model: the kit on the frame
  Olsen's design patent draws, a fixed floor on joists and one hinged door that is the kiln's
  whole front.
- **car**: `olsen-50-car.yaml`, kind `updraft-car`; its ledger is `olsen-50-car-figures.md`.
  An as-built example that was customized: the kiln of the book's photograph, with a front
  wall, an arched opening and a car.

They are different kilns, not two readings of one (the owner). What they share (the box, the
arch, the ports, the flues) is in `updraft.py`.

## The sources

| Key | What | What it gives |
|---|---|---|
| patent | US Design Patent Des. 251,248, "Kiln frame", F. L. Olsen, filed 15 July 1976, granted 6 March 1979. Two pages, five figures (`scratch/sources/usd251248.pdf`; fetch it again from `https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/D251248`). Read 2026-12-05 from 150 dpi crops of page 2 | The frame's members and where each stands. **No dimension, no label, no description** beyond the list of figures |
| kits-page | Olsen Kiln Kits, the maker's page (`olsen-kilns.md` [W1]) | The 50's outside (5 ft wide, 6 ft front to back, 6½ ft tall), six 12 × 24 in shelves, "about 50 cu ft", 1,050,000 BTU, shipping weights |
| The Kiln Book, p.174, Fig. 6-69 | The frame's list of angles, for a kiln 5 × 5 × 6 ft | Sizes for every member the patent draws but the brace |
| The Kiln Book, pp.175-176, Figs 6-70, 6-73, 6-74 (PDF pages 164, 165; 520 dpi crops) | The door's seat in plan, the hinge, the lock; the order of bricklaying | How the door meets the walls, hinge and lock sizes |
| The Kiln Book, pp.170-174 | The updraft rules, as for the car kiln | Arch, ports, flues, spaces |

## What the patent's figures show

Pixels are those of the 150 dpi crops in `scratch/pdf-cache/usd251248/`. A design patent
"shows shape, not size", so every length below is a proportion. Each figure is scaled by taking
the frame's height as the maker's 78 in.

**What each view looks at.** Fig. 1: a perspective from the front left and above, the door
open. Fig. 2: a plan, the front at the bottom, the door open and pointing down the page. Fig. 3:
the front elevation, the door open, so it is seen edge on at the left. Fig. 4: the left side's
elevation, the front to the right, the open door seen face on. Fig. 5: a section on lines 5–5
of Fig. 1. The two arrows stand outside the middles of the back and the front and point to the
kiln's right, so the cut runs front to back and the view looks right: **the front is at the
right of Fig. 5**, where its two latches are.

**The frame is drawn to the Olsen 24's proportions, not to no proportion at all.**

| Figure | Across | Up | Across ÷ up | The maker's 24 (4 ft deep, 5 ft wide, 6½ ft) |
|---|---|---|---|---|
| Fig. 3, front | 995 px | 1,240 px | 0.80 | 60 ÷ 78 = 0.77 |
| Fig. 5, front to back | 1,175 px | 1,860 px | 0.63 | 48 ÷ 78 = 0.62 |
| Fig. 2, plan (deep ÷ wide) | 790 px deep, 980 px wide | | 0.81 | 48 ÷ 60 = 0.80 |

The 24 and the 50 have the same shelves abreast and the same outside width and height (the
maker's page): the 50 is the 24 two shelves deep. So the patent's front is the 50's front, and
its side is the 50's less 2 ft.

| Feature | Printed | Drawn | Where | Reading | Doubt |
|---|---|---|---|---|---|
| Corner posts | nothing | four, ground to the frame's top, angle with its heel outward | Figs 1-5 | four posts of Olsen's 3 × 3 × ¼ in (p.174), as a choice | |
| Top ring | nothing | a member between the posts' tops on all four sides; hatched in section at the back and at the front | Figs 1, 3, 4, 5 | four top ties, 2 × 2 × ¼ in | Drawn about 2½ in deep at the scale of the height |
| Second ring | nothing | a band about 9 to 14 in below the frame's top: along both sides (Fig. 4, Fig. 1) and across the back (hatched at the back in Fig. 5). **None is hatched at the front in Fig. 5** | Figs 1, 3, 4, 5 | Olsen's skewback brace along each side and one across the back; none across the front, where the door closes | Fig. 3 shows a band at this level between the posts: the back's, seen through the open frame. The earlier record (`olsen-kilns.md`) had it "on all four sides"; corrected |
| Floor ring | nothing | an angle on all four sides, hatched in Fig. 5 at back and front: an upright leg outside, a level leg inward at its foot. Its top is about 20 in above the ground, its level leg about 16½ in | Figs 1, 3, 4, 5 | Olsen's floor perimeter, 4 × 4 × ¼ in, on all four sides, its level leg under the brick | **The model's floor is 6 in lower** (the level leg 10 in up): the maker's 6½ ft does not hold a 4 ft setting over a floor 16½ in up. Printed over drawn |
| Joists | nothing | small angles in section, a level leg up and flush with the floor ring's level leg, an upright leg down: **five** in Fig. 5, about 6, 9, 9 and 9 in apart. Fig. 2 draws strips across the kiln: three between two at the front and back edges | Figs 1, 2, 5 | Olsen's floor joists, 2 × 2 × ¼ in, across the kiln (side to side), level leg up | Figs 2 and 5 don't agree on the count. Neither is this kiln's: it is 2 ft deeper. The model stands one midway between each pair of burner ports, six at 9 in |
| Bottom ring | nothing | a tie on all four sides at the ground, hatched at back and front in Fig. 5 | Figs 1, 3, 4, 5 | four bottom ties, 2 × 2 × ¼ in | A car could not roll out over the front one: the patent's kiln has a fixed floor |
| Door's frame | nothing | a rectangle of angle with one brace, corner to corner, from the **hinge side's top to the free side's bottom**. About 56 in wide and 50 in tall at the scale of the height: 0.92 of the frame's width | Figs 1, 2, 4 | a stile each side and a rail top and bottom of Olsen's 3 × 3 × ¼ in door frame, and a brace | The brace is drawn narrower than the frame and Olsen prints no size for it: 2 × 2 × ¼ in is a choice |
| Door's height | nothing | from just over the floor ring's top to about 6 in below the frame's top | Figs 3, 4 | from ¼ in over the floor to ¼ in under the front top tie | **The model's door is 4 in taller at the top.** A door that stops 6 in under a frame 78 in tall doesn't cover an arch sprung 48 in over the floor; this one must, being the front (below) |
| Hinge line | nothing | on the front left post, down the **inner edge** of its front leg, in the gap between the post and the door's frame; the pin is drawn there in plan. Fig. 4 draws knuckle on knuckle the door's whole height | Figs 1, 2, 3, 4 | the hinges' line in the ¼ in between the post's leg and the door's steel | The earlier record said the post's "outer corner"; corrected from Fig. 2. Count and length are Olsen's (below) |
| Latches | nothing | **two**, on the front right post: each a short sleeve lying along the kiln's face, standing in front of the post's face and past its outer side, a rod through it with a hooked handle outside. One about a tenth of the door's height below its top, one as far above its bottom | Figs 1, 3, 5 | two latches at those heights; `hardware.latches` is sourced to the patent | The earlier record put the lower one "two thirds of the way down": that is its place on the post in the perspective. Corrected from Figs 3 and 5 |
| Brick, burners, manifold, sheet metal, damper guide | nothing | not drawn | | from the maker's page and the book | |

## What the book prints of a door like this (pp.174-176)

| Feature | Printed | Where | Reading |
|---|---|---|---|
| Frame sizes | corner 3 × 3 × ¼ in; top and bottom ties 2 × 2 × ¼; floor perimeter 4 × 4 × ¼; floor joists 2 × 2 × ¼; door frame 3 × 3 × ¼; skewback brace 2 × 2 × ¼; "for a kiln with outside dimensions of 5 x 5 x 6ft"; "larger (stronger), but not smaller"; larger kilns "may need a thicker-gauge angle iron, especially for the floor and possibly the door components" | p.174 | every section a choice: his least, for a kiln a foot shorter |
| Wall | "When using insulation bricks, a 7in. (18cm) kiln wall is sufficient": a hot-face stretcher course and a rowlock course or 2½ in board behind it | p.176 | agrees with Table 1-12's 4½ + 2½ in |
| Butt door | "the floor is laid first. Then, if you're using a butt door, the interior of the kiln is laid next. The door can be closed and bolted and the seal bricks can be butted exactly to the door"; "The arch is laid last" | p.176 | the door closes against the walls' ends and the arch's end, over the floor: no front wall |
| Door's seat | Fig. 6-70, two plans, lettered "SEALER" (the wall), "DOOR", "HOT FACE", "ANGLE IRON", "ANGLE IRON FRAME". The door laps the wall's end "4½-6 in" in one and "8-9 in" in the other; "1-2 in KNOTCHED IN"; the wall's outer part runs forward beside the door's edge to an angle on its corner, and the door has its own angle on its outside corner, a gap between the two | p.175 | the walls' backup brick carried forward beside the door; the door between, flush with the posts. The notch is not modelled |
| Seal distance | "a 30.5cm (12in.) seal distance between the hot face and the metal of the door frame"; frames 2½ in away were "burning away and warping" | p.175 | a check: the model has 7¾ in (below) |
| Hinges | "For a door 4ft in height by 4ft in length, I recommend 3 hinges at least 9in. in length"; a "post-and-sleeve arrangement" | p.175, Fig. 6-73 | three of 9 in, a choice (this door is larger). **Fig. 6-73's pipe and round sizes can't be read** at the scan's resolution; "4½ in min" each half can |
| Locks | "STEEL PIPE ¾-1 in welded to corner of door jamb frame"; "¾-1 in STEEL ROUND"; the pipe 4½ in long; the rod's "ELLIPTICAL END for bearing pressure onto door", 1 in from the frame | p.176, Fig. 6-74 | a 4½ in sleeve of 1 in on the post, a ¾ in rod through it reaching 1 in over the door's steel |

## The envelope, closed by arithmetic before any solid

| Sum | Pieces | Total | Printed |
|---|---|---|---|
| Across | 36 in of shelves + 2 × 4¾ in beside them + 2 × 7 in walls + 2 × ¼ in of post | 60 in | 60 in |
| Front to back | 7 in door + 4¾ in + 48 in of shelves + 4¾ in + 7 in back wall + 2 × ¼ in of post | 72 in | 72 in |
| Up | 10 5/16 in under the floor + 7 in floor + 48 in to the springing + 5 11/16 in rise + 7 in arch | 78 in | 78 in |
| Stacking | 36 × 48 × 50 in | 50.0 cu ft | "about 50 cu ft" |

- The 4¾ in each way is what the print leaves, not a rule: Olsen's least beside a setting is
  4½ in (p.171) and his most at a side-channel updraft's end wall is 4½ in. The ends are ¼ in over.
- Under the floor an 8 in burner, its tip 1 in below the port, and a 1¼ in manifold need
  10¼ in. The sum leaves 1/16 in more.
- **50 in of stacking stands under an arch sprung at 48 in.** A No. 1 arch over 45½ in is
  50.2 in above the floor over the shelves' edges, 18 in from the centre line. So the maker's
  50 cu ft, his 6½ ft and a burner under the floor all hold at once. At the 4 ft the other
  kits stack this one is 48.0 cu ft.
- The door is taken 7 in thick, as the walls. Every kit on the maker's page is its shelves and
  24 in more each way; in depth that is the door, the back wall and 5 in at each end.

## What the model is

| Part | As built | From |
|---|---|---|
| Front | no front wall. The door is the fourth wall: brick 53 in wide, 57 11/16 in tall, 7 in thick, in a frame of 3 × 3 × ¼ in with one brace | the patent; p.176's butt door |
| Beside the door | the walls' 2½ in backup brick carried forward 7 in each side, to the springing; the front posts wrap it | Fig. 6-70 |
| Door's gaps | ½ in each side, ¼ in over the floor and under the top tie | choices. The side gap is the least that lets the door swing: about a pin on its front corner its back corner sweeps 0.56 in wide of its own edge |
| Floor | one fixed floor, 4½ in on 2½ in, from the door's outside to the back wall, on the floor ring's level leg and six joists | the patent's joists; the layers as the car kiln's |
| Ports | seven a side, 9 in apart, 1¾ in from the ends, in the middle of the 4¾ in beside the setting | Olsen's 9 to 12 in now holds: the chamber is 57½ in deep, not 53 |
| Joists | one midway between each pair of ports, so no port opens over steel | a rule of the module, not a file value |
| Frame | 25 members, 517 lb; the door's steel 5 members, 105 lb | the patent's layout, Olsen's sizes |
| Hinges, latches | three 9 in hinges set evenly up the door, two latches a tenth of the door's height from its ends, drawn as plain round | pp.175-176, the patent. The even spacing and the tenth (a proportion read off Figs 3 and 5, which print no size) are choices |
| Everything else | chamber, arch, flues, burners, damper | as the car kiln's model |

Checked by `kiln.py` (2026-12-05):

| | Printed | Model | |
|---|---|---|---|
| Outside | 60 × 72 × 78 in | 60 × 72 × 78 in over the posts | agrees. Over everything it is 64¼ × 75½ × 79 in: see finding 4 |
| Shelves | 36 × 48 in | 36 × 48 in | agrees |
| Stacking | about 50 cu ft | 50.0 cu ft | agrees |
| Gas | 1,050,000 BTU | 1,050,000 BTU/hr, fourteen burners at their rating | agrees |
| Exit flues | 90 sq in | 90 sq in | agrees |
| Insulating brick | about 4,000 lb | 3,162 lb | −21 %: no mortar, waste or spares; the maker's is the car kiln's |
| Frame, burners and the rest | 1,250 lb | 622 lb of angle | the maker's is the car kiln's, with its cart and tracks; burners, manifolds, sheet metal not weighed |
| Ports apart | 9 to 12 in | 9 in | agrees |
| Space at the setting's ends | 2 to 4½ in | 4¾ in | ¼ in over |
| Rule 1 | 7,000 to 10,000 BTU/cu ft/hr | 13,380 over 78.5 cu ft of chamber | over, as the car kiln's model: the maker's figure is burner ratings added up |
| Draft at full fire, cone 10 | lift at least the losses | 2.6 Pa short; carries 92 % | as the car kiln's |
| Door's lap on a wall's end | 4½ to 9 in (Fig. 6-70) | 3¾ in | **under** |
| Hot face to the door frame's steel | 12 in (p.175) | 7¾ in | **under** |
| Steel under the floor | below 400 °F | 262 °F at the brick's underside | agrees; what the burners add isn't worked |

Shell loss at cone 10: 18.9 kW. Full on from cold with 1,577 lb in it: 2.4 h.

## Put beside the patent (the ledger walk)

`scratch/olsen50box/beside-1-3.png` and `beside-5-2.png`: each figure beside the sheet's view.

| Row | On the sheet | Difference |
|---|---|---|
| Posts, the four rings | elevation, side section, view | none in layout. The second ring's side members stand out 2 in beyond the posts (an angle against a flat wall has one leg standing off); the patent draws them inside the posts' width |
| Floor ring's height | side section, elevation | 6 in lower than drawn |
| Joists | side section (cut, as Fig. 5 cuts them), plan (dashed) | six, not five or three |
| Door's frame and brace | elevation, view | the brace runs as drawn, hinge side's top to latch side's bottom |
| Door's height | elevation | 4 in taller at the top than drawn |
| Hinge side, latches | elevation, plan, view | three hinges, not knuckles the whole height |
| Fig. 4 | no view of its own | the side section shows the same members |
| Fig. 3's and Fig. 1's door | open in Figs 1, 2, 3, 4 | the elevation draws it shut, to show the door's frame; the view opens it |

## What the model found that no figure shows

1. **A joist under a port.** Seven ports 9 in apart and joists across the kiln can only miss
   each other if the joists stand between the ports. The module refuses a port spacing that
   leaves no room for a joist's leg.
2. **The door's swing sets the gap beside it.** A 7 in door hinged at its front corner needs
   ½ in beside it, and that gap comes off the lap on the wall's end.
3. **A 7 in wall can't give Fig. 6-70's lap or p.175's 12 in.** With 2½ in of backup beside
   the door, the gap and the frame's steel, 3¾ in of the 4½ in hot face is lapped, and the
   door frame's 3 in leg comes within 7¾ in of the hot face along the joint. Fig. 6-70's own
   wall and door are drawn about 9 in thick. Either the kits' doors were built differently
   from this reading, or the 12 in is measured another way.
4. **The posts are the 5 ft by 6 ft; other steel stands outside them.** An angle laid against
   a flat face of brick has its other leg standing off it. Each side's skewback brace stands
   1¾ in outside the posts, and so do the back top tie and the back skewback brace. On the
   right the latches go further: a 4½ in sleeve (Fig. 6-74) is longer than the post's 3 in leg
   it is welded to, and can't start nearer the door without stopping it opening, so sleeve
   and rod pass the corner by 2½ in. In front, the door brace's leg stands 1¾ in off the
   posts' face. Over everything the model is 64¼ in wide and 75½ in front to back, and the
   damper slab lies 1 in over the frame's top. The report says so beside each outside size,
   and a test holds the solid's own extent to those figures.
5. **A post can cross the door's steel.** The front post's leg and the door's stile lie on
   one face, ¼ in apart here. A wider post (4 in) would lie across the stile; the module now
   refuses it, and refuses a latch whose rod doesn't reach the door's frame.
6. **The door's joints are open.** The ½ in beside the door and the ¼ in under and over it
   run from the chamber to the room. The 7¾ in is how far the door frame's metal is from the
   heat, not a seal. Nothing packs the joints in this model; the heat worked takes the front
   as 7 in of brick all over.
7. **A latch holds the door.** Swung from shut, the door's stile passes through the latches'
   rods and nothing else; square open it is clear of everything (a test turns the solid).

Findings 4 to 7 came from a second reading of the finished work on 2026-12-05 (an independent
review, and `scripts/modeling/probe.py`, whose extent line shows what stands outside the
frame). The same reading moved the latches' place out of the code into the file as a choice,
and corrected two reasons in the file: the door is 4 ft 5½ in wide over its steel, not 4 ft
6 in, and the 64 to 75 sq in of inlet is Olsen's 20 to 40 % (his 100 cu ft kit), not 20 % alone.

## What this model leaves out

The sheet metal ("sheet metal cut to fit"), the damper's guide, the gas train and pilot, the
latch rods' hooked handles and cam ends, the hinges' two halves, the notch in the door's seat,
mortar joints. The steel is laid out, not sized: no load is carried to it. The door's weight
on three hinges and one post is the first load to work.

## For the owner

1. **One door or two.** The patent draws one door. The maker's page offers the car kilns
   (36, 50, 72) "with doors on each end of the kiln with a stationary kiln floor instead of a
   cart system". A stationary 50 as sold may so have a door at the back as well, in place of
   the back wall. The model follows the patent.
2. **The door's seat.** The model reads Fig. 6-70 as the walls' backup carried forward beside
   a door that is flush with the posts. The patent's Fig. 2 could also be read as a door hung
   wholly in front of the posts, lapping the walls' whole 7 in ends; the 12 in seal distance
   would then nearly hold (11 in), and the kiln would be 7 in longer over the closed door than
   the maker's 6 ft.
3. **The setting's height**, 50 in under the arch or the family's 48 in (question 13 of the
   car kiln's ledger). The door's layers (one 7 in layer of K-26 here, as the car kiln's).
4. ~~Which of the two models is the Olsen 50.~~ **Answered (the owner, 2026-12-05):** they are
   different. One is a patent model, the other an as-built example that was customized. They
   are called *patent* and *car*.
5. **Is the maker's 5 ft by 6 ft over the posts, or over everything?** The model takes it over
   the posts (finding 4). If it is over the skewback braces' legs, the brick is 3½ in narrower
   than modelled, and the 36 in of shelves would have 3 in a side, under Olsen's least
   combustion space of 4½ in.
6. **What packs the door's joints** (finding 6): fibre, a gasket, or nothing. No source read
   so far says.
