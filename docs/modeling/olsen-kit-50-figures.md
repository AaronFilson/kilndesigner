# The Olsen 50 car kiln: figure ledger (started 2026-12-04)

Olsen, *The Kiln Book*, 4th ed.: Fig. 6-61 (photograph, p.171, PDF page 160), the updraft text
and Figs 6-63, 6-65 to 6-69 (pp.170–174, PDF pages 159–163). There is **no dimensioned drawing
of this kiln**: one photograph, a caption, and the general rules for Olsen's updraft kits. So
`figfit.py` has nothing to measure here, and almost every size will be a choice or a rule's
result. Read from 170 to 520 dpi renders; the page images hold no more detail than that.

## What is printed about this kiln

| Item | Printed | Where |
|---|---|---|
| Name | "Olsen 50 car kiln" | caption 6-61, p.170 |
| Exit flue | "50cu. ft (1.42cu. m) (stacking space): 90sq. in." to start; "I use these flue sizes in my kiln kits of the same cubic foot size" | p.174 |
| Exit against inlet | from 50 cu ft of stacking up, the exit flue is about 20 % larger than the inlet area | p.174 |

Nothing else names the 50. The text refers to Fig. 6-61 once, for burner spacing: "The perimeter
burners should be placed a minimum of 6in. and a maximum of 12in. from the corners and the others
equally spaced at 9 to 12in. intervals (Fig. 6-61)" (p.171), which does not match the photograph
and probably means Fig. 6-63.

## What the photograph shows (Fig. 6-61)

Camera: in front, a little right of centre and above the sill; the front face is one plane, the
left inside wall shows through the opening. No door and no car in the picture.

Two rulers on the front face agree on about 20.6 px/in in the 520 dpi crop as displayed:

- the arch ring is one brick long, radially (9 in), and its bricks are 2½ in thick along the arc;
- the jamb courses are 4½ in high: the jamb bricks show their 9 × 4½ in faces.

| Feature | Counted or scaled | Size |
|---|---|---|
| Arch ring | about 19 bricks across the whole front, 2½ in each | about 48 in round the ring, the outside brick width |
| Opening's width | 630 px | about 30½ in |
| Sill to springing | 760 px, about 8½ courses of 4½ in | about 37 in |
| Arch rise | 65 px | about 3 in |
| Arch thickness | one brick on end | 9 in |
| Jambs | left 130 px (its outer edge may be hidden), right 220 px | about 6 in and 10½ in |
| Frame | steel angle up the right corner and across the top; two latch or hinge lugs on the right post | not sized |
| Stack | a round steel pipe rising from the top at the back left | not sized |
| Base | steel below the brick sill; the opening's floor is level with the sill's top | not sized |
| Left inside wall | brick courses show right at the opening's edge | the chamber is about as wide as the opening |

If the bricks are a 3 in series, every size above grows by a fifth (opening about 37 × 44 in).

## The clash that needs the owner

The old design file (`examples/olsen/olsen-kit-50.yaml`) sized this kiln from its name: a
44.2 in stacking cube inside a 53.2 in square chamber. The photograph shows an opening about
30 in wide and 37 in to the springing, plainly taller than wide, with the inside wall at the
opening's edge. A 30 in chamber gives a setting about 21 in wide (4½ in of combustion space each
side, p.171), and 50 cu ft of stacking would then need a chamber nearly 10 ft deep. Three
readings, none proven:

1. the kiln is deep (a car kiln can be), and "50" is its stacking space;
2. the bricks are larger than standard and the opening is nearer 37 × 44 in (then about 6 ft
   deep);
3. the "50" is not this kiln's stacking space as Olsen's exit-flue table uses the term.

The depth can't be read from the photograph. Until this is settled the model can't be sized.

## Rules the model will draw on (all Olsen, pp.170–174; general, not said of the 50)

| Rule | Printed |
|---|---|
| Shape | a cube of stacking space with a No. 1 arch (1½ in rise per foot) over it; raising the height more than 25 % over a fixed width and length makes firing less even (p.170–171) |
| Combustion space | at least 4½ in round the stacking space for 2½ to 3 in burner tips; 6 in for a 4 in tip; up to 9 in for tempered-air blocks (p.171) |
| Perimeter burners | 6 to 12 in from the corners, the rest 9 to 12 in apart (p.171); Fig. 6-63's caption says 9 to 12 in from the corners and 12 to 24 in apart |
| Side-channel burners | 1 to 6 in from the corners, then 9 to 12 in apart (p.171, Fig. 6-63) |
| Burner ports | 2 to 3 in round, a trifle larger than the tip; or 4½ × 5 in for one burner, 4½ × 9 in for two (p.173); "BURNER PORT 2½–2¾ in" (Fig. 6-67) |
| Burner tip below the floor | ¼ in at least, up to 1 in for an oxidising fire (p.173, Fig. 6-67) |
| Floor | "Most floors 4½–5 in thick" (Fig. 6-67) |
| Setter shelf | 2½ in clear over the floor (p.172, Fig. 6-66) |
| Exit flues | in the arch's key-brick row, no free-floating bricks (Fig. 6-68); a flat platform round them for the damper (p.174) |
| Frame | for a 5 × 5 × 6 ft kiln: corner braces 3 × 3 × ¼ in, top and bottom ties 2 × 2 × ¼, floor perimeter 4 × 4 × ¼, floor joists 2 × 2 × ¼, door frame 3 × 3 × ¼, skewback brace 2 × 2 × ¼ (p.174, Fig. 6-69) |

## What the model needs that doesn't exist yet

A new kind of kiln: an updraft box with burners through the floor round the setting, exit flues
through the arch's crown under a damper, and a hood and pipe stack; here on a car. `box-gas`
(the Kähler kiln's kind) is a downdraft with side ports, floor channels and a chimney, so its
arch, skewbacks, walls, surround and door carry over and its gas path does not.
