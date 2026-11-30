# 18. A new design format: every value with its source, every part placed in one frame

- **Status:** accepted
- **Date:** 2026-11-19

## Context

The owner, 2026-11-18: "it is critical that all of the designs are right, since the engine is
going to be built around them ... If you need to start over on designs and how they are entered,
what they can represent, that is allowed." (`docs/planning/11-18-26-designs.md`.)

The review of 2026-11-18 read every value of the 85 designs (52 reference kilns, 13 other
examples, 20 templates), 3,850 values, against the book. It found **304 problems: 45 critical,
122 major, 137 minor**. Phase 1's blind readers upheld 44 of the 45 critical ones. They fall into
five kinds:

1. **Readings of the book that are wrong**: an axis (Kitade's 4 ft and 8 ft swapped), a datum
   (Breda's bottle measured from the dome's rim, not the floor), a dimension scaled on the wrong
   reference.
2. **The schema can't say what the book shows**, so values were bent to fit: thirteen side-stoked
   fireboxes entered sideways; holes through a vault's flank; doors drawn but not sized; bag walls,
   channels under the floor, domed and stepped floors, two flue sizes in one wall, linings that
   change with height.
3. **Engine reasons in the designs**: values set to what the layout or the statics would pass.
4. **Owner answers misapplied.**
5. **Drift**: a value, its comment, its dataset fact and its doc row are four records of one thing.
   About 130 findings are this.

Most of the critical findings come from the present schema itself (`model.py`, `Kiln`): its frame
is implicit and each field implies its datum ("from the chamber floor", "to your right standing
outside and facing the wall", "across its mouth"), so a reading measured from somewhere else was
entered as if from there. Its validators also call layout code, so engine limits became design
refusals.

The Phase 3 requirements (`scratch/review-1118/phase3/requirements.yaml`, 78 of them, each with its
evidence and kilns) say what a design must say, how today's schema distorts or can't say it, and
what the engine must read from it one way only.

## Decision

**Option B, staged as C1** (the coordinator, on the requirements analyst's recommendation):

- **B: a new design format**, `kilndesigner.design2`, in which every value carries its source and
  every part has an explicit place in one stated frame.
- **C1: a translator** from a design2 kiln to today's `Kiln`, so v1 and v2 keep running while the
  designs are re-entered. It records every approximation it makes as data and refuses with a reason
  where it can't translate. `model.py` and the engine are not changed.

The package is pure: no engine, surface or database import. An import-linter contract forbids every
engine module but `kilndesigner.units`; the translator alone may import `model.py`, and the contract
names that one import. Reading a design checks its own record only (names, relations, faces, units,
the arithmetic of its derivations and positions), and the designs beside it that it follows or
borrows from *(revision 3, A4)*. It never calls the engine.

## The format

### The frame and datums

One frame per kiln, its axes fixed by the format:

- **x** along the draft, from the firing end (the **front**) towards the flue end (the **back**).
  In an updraft the front is the stoking side, the firebox's mouth.
- **y** across, positive to the **left** looking along +x.
- **z** up, plumb.

This is right-handed (x forward, y left, z up, as ISO 8855's vehicle frame). Front, back, left and
right mean these sides of the kiln everywhere, whatever the book calls them. The book's names are
mapped once, in `frame.book_names`, for example Kitade's printed "4' WIDE" running along x. Only
the origin is the design's: a sentence names the physical point that is x = y = z = 0, such as
"chamber 1's front inside face, on the centre line, at the grate bars' underside".

Every position is an **Offset**: a signed distance along one axis from a named **datum**, a part's
face (`chamber-1.back`) or the origin; or not given, an unknown that cancels where two positions
rest on it *(revision 3, B0.10)*. Its axis is its field's (`x_from`, `y_centre`, `z_top`).
A datum names the feature it is (`is: the grate bars' underside`) and where it is. So every height
names what it is measured from, and the point it reaches is the field's (`z_point: foot` for a
hole's foot, `z_crown`, a springing's `z`). Breda's 25 ft is `z_top: {from: bottle-foot, by: 25 ft}`
with `bottle-foot` at the springline; the 32 ft over the floor is worked out, never entered.

A part's faces come from its place and size by one rule: front = `x_from`, back = `x_from` plus its
size along x, right and left = `y_centre` ∓ half its size along y, read at a place along the run
where stations, a varying width or an outline give the plan *(revision 3, c1-3, B0.4)*. A firebox's
`axis` (along or across) says which of its `length` and `width` runs along x, so a side-stoked
firebox is entered as drawn. Sizes are inside unless a value says which faces it runs between
(`faces`, one its field's type takes: `outside`, `centres`, `not-stated` and the rest on a part's
size) *(revision 3, A2: `clear` is a section's, an opening's or a pitch's, and `over-wall` is
refused on a size, which names the wall at that end instead, `ends`, B0.11; see "Left open")*. A
length on a sloped floor says whether it is level or along the floor (`measured`). The kiln's
overall climb (`climb`, "SLOPE 33%") is apart from any floor's slope.

### Values and sources

Every value is a `Sourced` value. Exactly one of:

- a point (`value`);
- a band (`least`, `most`, either alone), with the point a single-number check takes (`nominal`,
  `nominal_why`) and what the band is (`basis`);
- a derivation (`derive: {expr, inputs, rule}`): an expression over paths to other values, never
  a stored number, so it can't drift from its inputs;
- two or more **readings** side by side, each with its own value and source, one marked `taken`,
  or none where the record leaves the conflict open *(revision 3)*;
- `solve`: the tool finds it on each run by a named rule, and no number is stored *(revision 3,
  A5)*;
- `not_given`, with what is known (`drawn-unsized`, `not-drawn`, `none-drawn`, `illegible`...).

Its source travels with it: `status` from a closed list (printed, scaled, drawing, derived,
assumed, inferred, owner, user, and proposed, a tool's proposal the user kept *(named here in
revision 3)*), `page`, `figure`, `region`, `printed` (the label or words as printed, before any
conversion), `against` (the sourced value a scaled value was scaled on, by its path or key, per axis
*(revision 3, c2-7)*), `spread`, `reading` (uncertain, flagged), `reason`, `owner` (the answer's
record, date, words and kind: answer, estimate or instruction), `borrowed` (a link to another kiln's
fact and why), `read_by`, `read_on`, `findings`. Statuses rank as rule 1 of the designs plan ranks
them; a derived value ranks as its weakest input.

`derive.Resolver` works every value out as a band (a point is a band of no width), carrying bands
through derivations by interval arithmetic. So the photos' rise of Hollyweird's front dome stays
20½–38 in through its arithmetic, and Kitade's roof at the chamber end is worked from the printed
42 in, the scaled 7 in run and the printed 30°: 21.8–22.3 in.

The dataset's facts are a view of the design (`reference.facts`), one fact per value and reading,
so the design, the dataset and the kiln doc can become one record (Phase 4).

### Parts and relations

The kiln is a mapping of **named parts**: chambers, roofs, walls (between two spaces or more
*(revision 3, B0.15)*), fireboxes (with their grate, ash pit and roof), openings, bag walls, posts
*(revision 3)*, flues (channels, ducts, throats), chimneys, dampers, restraints (what holds a roof,
`not-shown` included) and heat sources (fuel, burners, elements, oil drips, moving parts). Every
relation given refers to a part by name: a roof is `over` chambers (and a firebox, as Hollyweird's
front dome), a firebox `fires` a chamber and lies `within` one or outside it, a wall stands
`between` two spaces or more, an opening `joins` two, a floor says what is `below` it, a chimney
`rises_from` a part. Nothing depends on list order; the design validator refuses a name that isn't
there or a part of the wrong kind. *(Revision 3: a relation the book doesn't give is `not_given`,
with its candidates, B0.9; a floor's `below`, a flue's `within` and a setting's `rests_on` may name
several parts, B0.5.)*

Each chamber is complete in itself: its plan, its floor as named stretches (a step inside one
chamber is two stretches), its walls' linings per face and by height. A chamber taken as another
is a copy of it (`like`), resting on the copy's own source and its basis, never a reason alone
*(revision 3, A4)*. A roof states its form, profile, span direction and each springing's level.
Linings are layers, hot face first, each with the book's material and, apart, the library material
the engine computes with.

### Surfaces and openings

An opening is a part `in` a named surface of a named part (or not given, with its candidates, where
the book doesn't place it *(revision 3, B0.9)*): any wall face of a chamber, a roof's flank or
crown, a floor, a firebox's faces, a wall between chambers, a chimney's wall, or a door's
**bricking** (the stoke hole and air holes built into a door). Its **role** (door, stoke hole, air
inlet, spy hole, exit or inlet flue, cone hole, unknown) and **behaviour** (covered after stoking,
open while firing) are fields, apart from its shape and sizes. Every size is optional, so a drawn
but unsized opening is known, not dropped or given the engine's size. A set of openings is a
pattern (a row at a pitch, spread evenly, a ring of a radius with its phase or pitch), whose
parameters can carry readings.

An opening's **states** over the firing are keyed as the book keys them: by a named stage, by clock
hours, by a temperature band or by a named event, each an open share or a band (closed, partly
open, open).

### Uncertainty

Bands, readings side by side and `not_given` are on every value. An open **question** for the
owner's copy says what was read and at what zoom, what it chooses between, and what the design runs
on meanwhile; the owner's answer closes it and becomes the values' source. A **variant** answers a
question that changes several values at once (p.202's text against Fig 8-11 for Kitade's firebox):
the values it sets, by path, each variant runnable. What the book gives that the format doesn't yet
carry goes in `not_modelled`, with its source and why; parts the book doesn't give go in `gaps`.

### The firing

The firing is part of the design: the draft as the book names it (cross, down, up, climbing,
tunnel, multi-directional, muffle), the stages in order (by `after`, what each brings up, fires and
is stoked through, its duration), the targets per zone (a chamber, a place or region along the kiln,
or the whole kiln *(revision 3, c1-16)*; a cone, a temperature, a hold, as bands), the settings per
chamber, the fuel per firing or stage, logged firings, and what the book reports of the kiln in use
(`observations`), each tied to the parts and stages it concerns.

## How users author designs

A plain value written with its unit (`width: 8 ft`) is allowed and means the user's own choice
(status `user`); a plain name is a position at that datum or face (`x_from: wall-1-2.back`). So a
user's design stays short. A **reference design** (`mode: reference`) must source every value:
`reference.require_reference` lists each plain value and each source that lacks what its status
needs (*revision 3, A1:* a printed value's page and words; a scaled one's page, figure, `against`
and spread; an assumption's basis, never a reason alone). The web form will write the full form; it
isn't changed yet. YAML is read with YAML 1.2's booleans, so `on`, `yes` and `no` stay words.

## The translator (C1)

`design2.translate.translate(design)` builds today's `Kiln` document and lets `model.py` accept or
refuse it. Each bend is an `Approximation` (what, what v1 gets, why), and every part v1 gets
nothing of is listed. Relations (the chambers' order, whether an air hole is below the grate,
which wall a firebox stands against, whether chambers are alike) are decided on the design's
bands, worked out jointly, before a point is taken; a band with no point gives v1 its middle, said
so. A value the design doesn't give never becomes a number: v1 takes its own default (said so) or
the translation refuses. It reads burners and their supply (cylinders, a tank, a line), elements
and their supply and hand-over, oil drips, several fuels (one fire, said so), several chimneys,
crossing vaults (v1's crossing), open tops, a chamber's stations, roof stations and inner steps
(v1's widths), cars, hung doors and lids, placed spy holes, the site, the setting and the shell. It
refuses only where `model.py` can't hold the kiln: a space under another's floor or inside
another, roofs of different forms over one row, gas or elements without the supply `model.py`
requires, a firebox or a lining without the sizes `model.py` requires, and whatever `model.py`'s
own validators refuse *(revision 3: and a value the tool finds that v1 has no sizing of its own
for, A5; it collects every cause before it refuses, A10)*. One fallback is tried and recorded: a
door `model.py` refuses is moved to the whole front wall. The translation is v1's bent copy, never
the design.

*(Revision 4: the results as they now stand, 2026-11-24, from the tests' `REFUSED` list and each
refusal's full text, r3-13.)* Of the sixteen prototypes, as Part C re-entered them from their
ledgers and revisions 3 and 4 changed them only as the format and the record needed, one
translates to a Kiln `model.py` accepts: Hollyweird, with 68 recorded bends. Fifteen are refused,
each with all its causes (A10), none of them filled for the translator:

- Bidai: its second roof's springings aren't given (`model.py`'s height is the springline's); no
  target cone or temperature;
- Breda: the chamber's wall has no layer with what `model.py`'s lining needs; the firebox's length
  or width isn't given;
- the Church kiln: the fire zone's walls have no layer `model.py`'s lining can take; no target cone
  or temperature (the record's cone 10 is other kilns', A6);
- the 45 in electric car: its roof's springings and its roof's form aren't given; its side walls'
  layers aren't what `model.py`'s lining needs; its elements' voltage or breaker isn't given; no
  target cone or temperature;
- Ellington: `model.py` refuses a catenary over a changing width (it takes a sprung arch across
  the width, a flat roof or an open top there);
- Fujiwara: the himitsu sits within the draft flue, and `model.py` has no space inside another;
  the first chamber's place along the run isn't given;
- Hotchkiss: the first chamber's side walls have no layer `model.py`'s lining can take; no target
  cone or temperature;
- Kähler: its burners' gas isn't given, and `model.py`'s burners burn propane or natural gas;
- Kaneko: its length's faces aren't stated and its front wall's lining isn't given, so the inside
  v1 takes isn't known; its burners' gas isn't given; no target cone or temperature;
- the Kannofen: `model.py` holds no sourced density for its greenware setter tiles (p.164);
- Kitade: the second chamber's floor stretches aren't placed along the run; the second roof's form
  isn't given; the first chamber's walls have no layer `model.py`'s lining can take; no target cone
  or temperature;
- Miravet: a fired space under the chamber's floor; that space's roof's springings aren't given;
  a dome and the floor above, two roof forms in one row; the chamber's walls have no layer
  `model.py`'s lining can take; no target cone or temperature;
- the owner's PNW kiln: its cylinder count is the tool's to find (A5), and v1 has no sizing of its
  own for it;
- Singh: the chamber's wall has no layer `model.py`'s lining can take; neither of its fireboxes,
  the trench and the pit, has what `model.py`'s firebox needs;
- Tamba: its first segment's length ends at a wall whose thickness isn't given, and its walls'
  layers aren't given; the dogi's length's faces aren't stated and its walls' thickness isn't
  given; no target cone or temperature.

In revision 1 Ellington translated only because a vault from its floor reached v1 as a sprung arch
twice its height (r1-37); the Church kiln failed v1's ring check because the translation dropped
its roof's lining (r1-43).

## Revision 1 (2026-11-19)

The first adversarial round (223 issues; `scratch/review-1118/phase3/`) changed the format once:

- **Kinds of number.** An *angle* (degree, radian), a *ratio* (a rise over a run: `33 percent`,
  `5:12`, `2.75 in/ft`; an angle written for a ratio is converted by tan) and a *share* (0 to 100 %)
  never slip into each other. A climb, a grate's or a firebox roof's slope is a ratio. Every derived
  value is checked against its field's kind, with its path in the refusal.
- **Qualifiers are applied or refused.** A size's `faces` (outside less both walls, over a wall
  less one *(refused on a size since revision 3, which names the wall at its end instead, B0.11)*,
  between centres, not stated: the band between), a length's `measured` (along the slope
  levelled by the climb; along a floor refused where it isn't one stretch), an opening's `z_point`
  (required wherever `z` is given; not stated: the band between) and a grate's `z_face`. Not given
  is never a number: it raises where a number is needed.
- **Bands are worked out jointly.** A value is a function of the design's banded inputs, so an
  input used twice doesn't widen the result twice; its band is the least and most over its inputs'
  joint corners (exact for monotone arithmetic), interval arithmetic beyond 14 inputs. A position
  less a position is a distance; a position isn't scaled, added or used as a size.
- **Sources.** A `sources` table cited by key (`src`), an `answers` table (`owner: key`), sourced
  constants in derivations (only whole numbers are written bare), a source for each end of a band,
  `same_as` for a value taken as another's, a derivation's rule carrying its own status, and
  `facts()` giving the weakest status each value rests on. A reference design states each count,
  centre line, datum and what each chamber holds, and gives each nominal its reason.
- **Readings** may each have their own datum (`from`), point and `not_given`; questions and
  variants name readings (`path#id`) and list items (`[i]`) in one path syntax. An answered
  question takes its reading, whose source is the answer. Variants set values, take readings, add
  and drop parts, and are each worked out as a design when the design is read.
- **Geometry.** A firebox's `axis` is the direction its length runs; `mouths` names the faces it
  is fed from; a firebox inside a chamber names the faces it `shares`; a turned firebox has a
  `bearing` and a centre; an opening on a round wall a bearing. Walls run across (`x_face`) or
  along (`y_face`) with an extent, between spaces or a space and the outside. Roofs are vaults,
  domes, flat, open or the floor above; profiles have parameters (a round head's splay); stations
  carry their own profile, springings, rise and crown (straight between). Floors and fireboxes have
  stretches at levels, each with its end's level; an Offset may start from any position, or a
  floor at a place (`at_x`). Linings name their faces and heights, or a total. Patterns are rows
  (following a floor), evenly, rings (with the point their radius reaches) and grids, with members
  of their own; a part may copy another (`like`, `mirror: y`).
- **One consistency pass** checks every fact stated twice (see `consistency.py`).
- **Users' designs** say electric supplies and elements with their hand-over, burners with their
  type and a gas supply (cylinders, tank, line), oil drips, several fuels, the shell's finish, the
  setting's furniture and ware ratio, the site with its prices, hung doors on trolleys, cars and
  lids. The firing has stages lasting until an event, alternating stoking, atmospheres, additions
  (salt), the firer's options, and the draft as the book names it beside the kinds.
- **The reader is strict and the writer one way.** Duplicate keys, anchors, aliases, merge keys
  and a comma splitting a flow mapping's value are refused with the line; `writer.write` writes a
  design in its canonical form, read back unchanged.

## Revision 2 (2026-11-19)

The second adversarial round (44 issues, `phase3/format-adversary-r1.yaml`) found the format's
shape sound and its record not yet honest enough for Phase 4. Revision 2:

- **Provenance is honest** (`provenance.py`). Reference mode refuses a reason, a printed text or a
  nominal's reason that is a stock phrase standing for none; a source that isn't the kiln's (a v1
  design file, "the present design", the old dataset, round 1); printed words on a word or a
  qualifier that another value of another meaning carries; and a datum, a book name, a gap, a
  variant (its values checked as the fields they set), a floor stretch, a firebox's stoking faces,
  an opening's surface or a position written as a datum or a face alone, without a source. It asks
  each size its `faces`, each position's distance its `from`, each length along a slope its
  `measured`, each height of an opening its `z_point` (its own, a pattern's along z, a member's),
  and each part the fields its kind must address (a value, or `not_given`), so left out and not
  given no longer mean the same.
- **The prototypes are re-entered from the confirmed record** (decisions, the round-2
  adjudications, phase 1's book_supports, the conflicts as readings), not from round 1's files;
  `audit.py` checks a design against that record: each finding it cites exists, is this kiln's
  and is applied as decided, each conflict is entered as readings with its question, each book
  name maps a figure's sides by its view, each page is the book's. Values the book doesn't give
  are not given, never filled for the translator.
- **Stoking and air are apart.** `stoking.faces` names the faces fuel goes in through; the air's
  way in is the air openings; a stoke hole is covered after stoking and is never the air's way in
  (the owner, 11-17-26-inputs.md §3).
- **The reader reads YAML 1.2's core schema**: no base-60 or 0-led octal numbers, no yes/no/on/off
  booleans, no timestamps; an unquoted `a:b` and any null are refused with the line.
- **Qualifiers bear on every size**: a chimney's or a flue's section less its walls at its height,
  an opening's size its clear opening (a faces with no rule refused).
- **Bands are sound** (`bands.py`): corners where they are exact (linear arithmetic, or each banded
  input used once), interval arithmetic otherwise (sound, possibly wide, never narrower); interval
  ends worked out lazily and clamped to a function's domain; a point outside its own band refused.
- **The rest**: a wall's lining chosen by the height it covers at the floor, an over-wall size less
  the Wall part standing there *(refused on a size since revision 3, B0.11)*; mirroring by each
  field's meaning (ends traded, pitches across negated, sides swapped, a ring with members
  refused); a copy written with its kind and read back; variants applied to the parts as written,
  so they reach the copies; the canonical form one unit per kind, the parts by kind then name, bands
  of no width as values; `rests_on` through positions, faces and each band end's source; an owner's
  answer closing a question on a position's reading; the consistency checks the round found missing
  (overlapping banded linings and hours, a wall meeting each space on its facing face, an opening's
  place on its face and its joins against its host).
- **The translator** fires to the firing's end (a target during a stage is the stage's); passes a
  vault from the floor as v1's catenary arch, said, never as a sprung arch; refuses where a size's
  qualifier can't be applied; places holes from v1's own front and centre (rows, rings with their
  radius's point and their absent members, single holes), burner ports at their places, salt ports
  and vents as v1's openings, a connection flue as v1's connection and run; says when the design
  has no chimney, when a field v1 holds isn't read by v1's engine, when no air inlet is given;
  keeps a lining's other layers where one lacks a library material; leaves out an unsized firebox
  beside others rather than refuse.

### Words

Each term means one thing, in this ADR and the fields' descriptions: a **vault** is a roof whose
arched section runs along a line, a **dome** one curved both ways, an **arch** an opening's or a
firebox's arched head (never a roof's form), the **profile** the curve; a roof's **crown** is its
inside's highest line or point and the region about it, its **flanks** its sides, a part's **top**
its upper end (a wall's, a chimney's, never a roof's); a firebox's **stoking faces** are the faces
fuel goes in through, its **air inlets** the openings the air comes in by (an air hole, an ash
pit's open mouth, a mouth left open while firing), a **stoke hole** a hole fuel goes through,
covered after each stoking and never the air's way in, its **mouth** the opening of its stoking
face as a whole, a firebox's **width** its inside across its axis and its mouth's width the mouth
opening's, and its **top** its roof's inside top (`z` for a flat roof, `z_crown` for an arched one,
the floor's underside over a box under the floor) *(revision 3, c2-41)*; a **wall** part stands
between two spaces or more *(revision 3, B0.15)*, a part's **walls** are its own linings, and a
lining's **backing** what it ends in beyond its layers *(revision 3, B0.12)*. Reserved words, never
a part's or a datum's name: `origin`, `outside`, `ground`, `air`, `all`, `kiln` and `constants`
*(the last two revision 3's)*, and the design's own fields.

### The front rule

x runs from the front: where the fire enters the ware chamber, the back where the gas leaves it for
the flue *(revision 3, by the gas path, c2-46)*. Where that leaves a choice: in an updraft, the
stoking side; where several fireboxes are alike and stand at an end, the one the book draws at the
foot of its plan or names first; where nothing is fired from an end, the loading end.
`frame.front_is` names the rule applied and `frame.zero` names the position that is 0 on each axis,
checked when the design is read; where the front is the firing end and the draft a cross, down or
climbing one, each chamber's gas must leave in its back half, after it enters *(revision 3)*.

## Revision 3 (2026-11-23)

The sign-off round found the format not ready, but no reason to start over: the frame, Offsets,
bands, readings and named parts held on every fresh case (the third adversary's 45 issues,
`phase3/format-adversary-r2.yaml`), and the coverage of the other 70 designs carried 72 % of their
4,381 facts cleanly (`phase3/coverage-c1` to `c4`). What failed is that every check was a hand-kept
list, and each round found what a list missed. Revision 3
(`docs/reviews/2026-11-18-designs/phase3/revision-3-decisions.md`) replaces the lists with rules
and builds a few general mechanisms in place of a field per kiln. The prototypes wait for Part C,
which re-enters them from their fact ledgers; until then they change only as the format needs.

### The rule

**Checks follow from the types, not from hand-kept lists.** A length field's type says which
qualifiers it takes and the rule that applies each (`values.Takes`, `QUALIFIER_RULES`) and which way
it runs (`values.Runs`); a field with a default says what reference mode asks of it (`addressed`,
`absent`, `presentation`); a field of prose is marked `Prose`; the source checks find every source
by walking the design. Reference mode asks each qualifier a value's type takes (its faces, a size's
ends) and, where the kiln climbs, `measured` of each length along x, by the type
(`sources.qualifier_problems`, `measured_problems`). The lists that stood beside the types are
gone: provenance's `ADDRESSED` and `SIZE_FIELDS` and the consistency pass's own lists of faces (the
types refuse those qualifiers when a design is read), and `STOCK` is test data, a stock phrase
being no basis under A1's rule. Each rule is proved by a test that enumerates every field of its
kind: `test_a2_every_length_field_of_every_part_kind_takes_qualifiers_by_its_type`,
`test_a3_every_field_with_a_default_says_what_reference_mode_asks_of_it` (over 300 fields),
`test_r3_a2_every_kind_of_length_has_its_rule_and_its_way`,
`test_r3_every_field_the_old_lists_named_is_asked_by_its_type` and
`test_r3_b0_3_every_repeated_thing_takes_its_members_alike`.

### Values and sources

- **Sources (A1).** Every source node is checked, found by walking the design: values and their
  readings, band ends, constants, positions, datums, stretches, surfaces, stoking, book names, gaps,
  variants, `not_modelled` entries and questions. Each status requires its fields: printed its page
  and its words as printed; scaled its page, figure, spread and `against`, now the path or key of
  the sourced value it was scaled on, whose status it then rests on (c2-7); drawing its page, figure
  and what is drawn (`drawn`); derived its derivation; inferred what it rests on (`evidence`) or
  why; assumed a **basis**, a rule with its page, words and the condition this kiln meets (`rule`),
  a borrowed value whose link resolves, or the owner's answer, never a reason alone (with none, the
  value is `not_given`); owner an answer that resolves; proposed its rule or its run. A
  derivation's constant is checked by every field of its source, its `against` among them, so a
  scaled constant names what it is scaled on itself (final-fixes item 3). One printed sentence
  sources several values through one key of the sources table: values citing it for its words
  aren't copies of one another (item 9; the Church kiln's p.180 air ports, Fig 7-4's door ports
  and closures and its built-in wall ports are printed again), while the same words written on
  values of different meanings, citing no block, still are. An empty source is refused when
  read. Every field of prose is refused where it names a file path, a YAML
  file, v1, the dataset, `reference_kilns`, or an earlier entry, prototype, round or revision as a
  source, and a source's words are refused where they cite an engine's result ("as v2 traces it",
  c2-5): an engine result is never a design's input. A scratch script
  (`scratch/design2/shared_reasons.py`) lists the reasons more than one value shares word for word.
- **Sources of their own** (final-fixes items 4, 5 and 15). A size's `faces` and each of its
  named `ends` take a source of their own (`faces_source`, `ends_source`), where it isn't the
  value's: the electric car's printed 106 in, its faces inferred inside from the sentence that
  gives the 45 in inside width, says so; the value rests on them (`facts()`' `rests_on`), and a
  mirror swaps an end's source with its end. Every model whose fields hold a relation, a list or
  a word written as it is (a firebox's `fires`, an opening's `joins`, the frame's `front_is`, a
  pattern's `type`, a stage's `brings_up`) takes `field_sources`, each such field's own source by
  its name: a rule of the types, a test enumerating every model of the schema (the record's own
  machinery apart, each with why). A field with a source of its own (a value, a surface) cites its
  rows there, and one not given on its `not_given`: a face, a relation or a lining not given, and
  a member or a draft not given, cite their rows there (`NotGiven.ledger`; a value not given cites
  its rows on itself). A value the tool solves cites its rows and findings with no status of its
  own, its source being its rule.
- **A1 in user mode.** Reading or writing a user's design runs the same checks on every value and
  source that claims a status (`sources.user_problems`): an owner's value its answer, a proposal
  its rule or run, an assumption its basis, a borrowed value its link resolving, any other status
  what it needs, and a claiming source's words nothing that isn't a source of the kiln. What is
  found is the design's `problems`; the design is never refused for them, and a plain value, the
  user's own, is free. The PNW kiln's old file had 59: 55 proposals that named no rule or run (five
  of them the sources table's `tool-*` blocks, which 38 of the other 50 cited) and four
  assumptions with no basis. Re-entered from its ledger by Part C, each `tool-*` block giving the
  tool's run, it has none.
- **Qualifiers by type (A2).** A qualifier its field's type has no rule for is refused when the
  design is read, on the value and on each reading: a part's size takes `faces` or its `ends`; a
  section, an opening's clear size, a size laid within its host (a grate's, an ash pit's, a roof
  station's span), a pitch (centres, or clear plus the members' size along the pattern, c3-1) and
  a gap (a grate's bars': clear, or centres less a bar) each take their own; a thickness or a
  radius takes none. **A path to a length means its resolved meaning**, in a derivation or
  `same_as`, by the rule its field's type declares (`Resolver._resolve_<kind>`), the way it runs
  its type's too (`values.Runs`): a part's size (a station's width, a firebox's width at an end)
  its inside by the part's walls; a section its inside at its level; a size within a host the
  host's inside (a grate's by its firebox's walls, a roof station's span by what the roof is over);
  a pitch its centres (round a ring, a chord its arc); a gap its clear gap; a distance levelled; an
  opening's clear size, a height and a plain length as written. A qualifier is applied, a band
  where one isn't stated, not given where one can't be applied (its host or its way not given);
  `.written` reads the number as written. A path naming a reading (`path#id`) reads that
  reading, never the taken one, a datum's place (`tube-end#fig-4-7`) and a lining's total among
  them (final-fixes item 18).
  Where the kiln climbs or a floor slopes, reference mode asks `measured` of every x distance and
  pitch along x. Two values of the old prototype files moved with it (Kaneko's door width,
  Hotchkiss's Fig 2-45 station); Part C entered both with their qualifiers (clear, level). In the
  re-entered prototypes, where the number as written is meant, the path says `.written`: Tamba's
  segment length over its flue wall and its copied rows' spacing. Where
  the book doesn't say how a length runs, the path reads it resolved, never `.written`: Tamba's
  Fig 4-7 120–150 ft, level or along the slope not said, gives its segments 174.7–300 in (the
  coordinator's ruling, 2026-11-23); Ellington's side holes "spaced every 27"" are centres or a
  clear gap, not said (`not-stated`): 27–31½ in, from centres to the gap plus a hole, the drawn
  30–34 in beside it.
- **No silent defaults (A3).** In reference mode every field a consumer reads is addressed on each
  part and record present (a value, or `not_given`), the fields read from the schema's metadata,
  each with where it applies (`when`) and the fields one of which addresses it (`group`): among
  them a roof's springings and its rise or crown (or its stations), an opening's place on its face,
  a chimney's place and each section's level, a station's centre line, a lining's band of height
  and a wall's extent. It never asks what a field's type or its pattern's rule settles: a round
  port's or section's second dimension (its height, plan length or depth: its diameter, or its
  width, is it, final-fixes item 6; the prototypes' heights written the same as their diameters
  are gone), nor the place a ring or a row gives (a ring's members' x and y, a row's along its
  axis, which the pattern refuses on the opening, item 17).
- **Copies and `follows` (A4).** A copy's (`like`) inherited values rest on the copy's own source
  too, in its rank and in `facts()`, and reference mode asks each copy to state its basis. A copy
  renames its base to itself in every reference it takes (faces, paths, derivation inputs,
  `in.part`, joins), and is refused where a reference belongs to the base (c2-29); a mirrored
  copy's inherited place not given is mirrored not given, its candidates reflected (final-fixes
  item 11). A design may
  **follow** another beside it (a template, a version, a kit): read from its folder, it takes the
  other's values, each with its own source, under its own (parts field by field, tables entry by
  entry, `drop` leaving parts out), never the other's `reference`. A **borrowed** value must
  resolve: the design it names beside it, a value at its path, and the same value, or the design is
  refused; a link that can't be followed is no basis.
- **`solve`, `input` and `accepts` (A5).** `solve` is a value the tool finds on each run, by a
  named rule (its page, what it is worked from, the check it must pass, the owner's or user's
  words); the design stores no number. Solved now: the PNW kiln's cylinder count ("add cylinders
  until the cold-day check passes") and its breaker (NEC 210.20(A)'s 125 % on the owner's 48 A, in
  place of the 60 A revision 2 derived), and the electric car's element power (Olsen's methods,
  p.256). `input` marks a template's value each user sets, its value a proposal; `accepts` is the
  range the tool accepts, never worked as uncertainty. A band is always uncertainty about one value.
  An input may rest on a choice (`input_if: {path, equals}`): it is asked for only where the word
  at `path` is `equals`, and not while that choice is open; a path naming no value is a problem
  when the design is read. The gas chamber template asks the propane price where `lp.fuel` is
  propane and the butane price where it is butane, never both (the owner, 2026-11-27: "no reason
  to require two fuels if only one is used").
- **`confirm: pending` (A8).** A source awaiting a check names it (a blind reading, a question);
  `facts()` and the audit report every pending value, and reference mode refuses one that names no
  check. The readings agents made in revisions 2 and 3 that the record didn't hold are entered
  pending (pr-1 to pr-8: Hotchkiss's Fig 2-45 view, Ellington's Fig 4-96 view, Bidai's 20 in, 18 in
  and 73 in, Fujiwara's dogi floor and himitsu heights, the Kannofen's firebox outside and its low
  openings' role). Blind round 3 has read them
  (`docs/reviews/2026-11-18-designs/record/blind-round-3.yaml`), and Part C entered its answers:
  none is pending now. What Part C read on the scan awaits blind round 5, each mark naming it.
- **Readings with none taken.** A value may hold its readings with none taken, a conflict the
  record leaves open, naming the question that would settle it (`Sourced.open`). The resolver and
  `facts()` give every reading, and what each makes of every value worked from it
  (`Resolver.each`); a reader that needs one value refuses, naming the conflict
  (`OpenConflictError`); the translator takes the first reading of the best-ranked status and says
  so, while the record still takes none. Reference mode's place check works a place resting on an
  open conflict out on each reading, never reading it as not given (final-fixes 10 and 16:
  Singh's trench on its ring wall's thickness).

### Firing (A6)

- **End targets.** A zone's end target is its target with no `during`, or the one during the stage
  no other follows (stages ordered by `after`), never chosen by file order. A cone and a temperature
  for one zone at one place are one target, so two end targets at one place, or with no place, are
  refused. A target's place may be a position or a region along the kiln, or the whole kiln
  (`zone: kiln`, c1-16). **Where a zone has end targets at several places, v1 gets the hottest**,
  and the translator says so: the owner's decision of 2026-11-23, since the conversion is temporary
  and stops mattering once the engine reads designs directly.
- **`target_time` and `sized_for`.** `Firing.target_time` is the time, or band, the user wants, for
  which the engine solves the burners (the owner's 8–12 h, 4–6 h in the fast variant); it passes as
  v1's `firing.target_time`. `Firing.time` stays a recorded firing's time, a check. The burners'
  `sized_for` (slow or fast, sourced) passes as v1's `firing_speed`. Where both are given, the
  format never refuses one against the other, and brings in no threshold from a source the design
  doesn't cite: `facts()` reports both, for the engine to compare. Firing speed is adjustable (the
  owner's rule), and a refusal would refuse Olsen's own fast-fire, cone 10 in 3½ h (p.139); a
  firing's physics is the engine's.
- **A cone the book doesn't print for the kiln** is assumed only on a basis (A1); the re-entry
  borrows one from another kiln only where the book says the two are fired alike.
- **Logs and several firings** (B0.7). A moment (`When.at`) stands beside a span (`hours`); a log is
  rows of sourced observations (a temperature, cones by place with their state and series,
  openings' and dampers' settings, fuel added, notes); a design holds named firings (`runs`), the
  typical one named, each checked as the firing is, and a firing's results are observations by
  place (c3-11). v1 gets the typical firing; the others, and every log, are left out, said.

### The general mechanisms (B0)

Each kiln brought features the format lacked, and a field per feature never ends; so each of these
applies to every field of its kind.

1. **Readings on any value**, closed-list choices included (a draft read two ways, stoking faces, a
   cone printed 6 or 06); a value not given may list its `candidates`, each checked as a value its
   field takes.
2. **`varies`**: any length may vary along x, y, z, a bearing, the slope or through a wall, at
   sourced stations, straight or stepped between them (a tapering lining, a floor's thickness from
   crown to edge, a size printed at one height). A consumer that can't read it says so.
3. **Members** on any repeated thing (an opening's, a damper's, a flue's, a chimney section's flues,
   a floor's supports): a pattern's or a count's, each numbered once. A member may be named
   (`<part>.<name>`), lie in the gaps between another set's (`between`), or run round a closed loop.
4. **Outlines**: a plan or a section as named segments, straight or arcs, each end in the frame,
   chained by their ends, never by their order; a plan's gives the faces at each place and the
   area, a section's the crown. A polygon's plan by its sides, across its flats or its corners.
5. **Relations that name several parts**: a floor's `below`, a flue's `within`, a setting's
   `rests_on`, each part checked.
6. **A printed area or volume** beside the sizes, saying what it measures (`area_is`, `volume_is`,
   `to-springline` among them), compared with the sizes where both are given.
7. **Moments, logs and several firings**: under Firing, above.
8. **Fuel quantities of their own kind**: a mass, a stacked or a liquid volume, or a count of a unit
   with the unit's sourced mass; fuel per stoking with its interval.
9. **No forced fields**: a relation or a choice the book doesn't give is `not_given`, with what is
   known and its candidates (what a firebox fires, what a roof is over, what a wall stands between,
   a springing's face, an opening's surface, a target's zone, the burners' fires, fuel and supply, a
   damper's place, an addition's way in, the stoking faces; a bag wall's or a post's host, the
   elements' surfaces, a flue's joins, a restraint's holds, a shell's covers, a gas supply's fuel, a
   ledge's face, a sloped firebox roof's `rises_toward`, an oil drip's fuel, a roof's `floor_of`,
   what a moving part moves, a setting's chamber and a fuel use's fuel). The checks skip it, or
   check its candidates; nothing fills it. The scan of the schema finds 105 fields still forcing a
   value (119 before), each reviewed in a test: kinds, sources, names and ids, the not-given form
   itself, records whose values each take not given, and what a record is of or along.
10. **Relative placement**: a place not given is an unknown that cancels in a difference, so a part
    drawn apart keeps its own geometry (Kenzan's firebox: its 10½ in ash pit, its 8½ in over the
    grate) with no place invented. A position written not given no longer resolves to the origin.
11. **A size's named ends**: each end of a size may say what it is measured to (`ends`: the part's
    inner or outer face, a wall's centre, an open end, a step, not stated, or a named Wall part);
    `over-wall` is refused on a size, which names the wall instead. The resolver applies each end
    as named: an inner face, an open end and a step take nothing off; an outer face the part's own
    wall there, or the lining of a roof springing from its floor there (an arch from the floor is
    its own wall); a wall's centre half of it; not stated the band between; a named Wall part its
    thickness (57 in over a 9 in wall is 48 in inside). The ends' keys are the ends of the way the
    size's type says it runs (`values.Runs`), and a named wall stands at that end (its `between`,
    across or along), both checked when the design is read. Nothing is found by its place: a
    chamber's back no longer rests on the wall placed from it, so a row laid wall to wall loads.
12. **A lining's backing**: the earth, a hillside, the air or another part, apart from its layers,
    so an unbounded backing leaves the layers' total standing (the anagama's 9 in of fired clay).
13. **Shared scales**: a figure's scale is a banded constant (`constants`), and every value scaled
    off that figure derives from it, so their bands move together; a scale set against an assumed
    brick rests on the assumption. Any constant may be a band, each end sourced (A7), and
    derivations take powers, roots, rounding and a band's ends.
14. **Unidentified members**: a fact about one member of a set ("the largest of the seven
    chambers") stands on the set (`sets`), the member not given.
15. **Context parts**: a neighbouring structure (`neighbours`, a part's `of`) is context, fired
    apart and never v1's; a wall may face more than two spaces.

### The parts added

- **Posts** and piers, in a space or a wall, with their section, foot, top and head (c1-24).
- **Recesses**: an opening with a `depth` less than its host's wall there, which may taper (c2-57).
- **Bag-wall runs**: a straight bag wall runs along or across, with its two faces and its extent,
  its thickness their difference, checked (c2-31).
- **`serves`**: the opening, flue, chimney or member an opening serves (Breda's cone holes behind
  each exit, the Kannofen's salt ports into its top exit flue).
- **The oil drip** as a part: its plates per unit and in all, their spacing, length, overlap and
  lip, the channel face it stands in, the opening it fires through, its top plate's level, and its
  feed with the oil's head from its own datum (c3-12 to c3-14).
- **Door rings and leaves**: a door's arched head's ring (`head_ring`), its `reveals`, and what
  closes it, its `bricking` or its door `leaf`, each its own field; one `lining` on a door is
  refused (c4-10).
- **Mixes**: a user's castable mixes (`Design.mixes`, a layer's `mix`), each a recipe and its test
  pieces' measurements, every value sourced (c4-3).
- **The fuel spec**: what the book or the user says of a fuel, each sourced (its grade, dryness and
  moisture with their basis, heating value per mass or volume, net or gross, density or specific
  gravity, composition, one unit as burned), and the library entry the rest comes from, cited,
  never copied in; one spec for wood, coal, oil and gas, `Site.wood` among them (c2-6, c3-16, c4-4).
- **Also**: a firebox's top as one field by its roof's form, and its height its own (c2-41, c1-19);
  a floor's profile as a roof's, its thickness its lining's (c2-9, c2-10); fanned and brick-arch
  grates (c1-14); crossing roofs, a rise's springing, a vault's peak and a roof layer's role (c2-1,
  c3-19, r2-17, c4-24); a chimney section of several flues, the sections ordered by level (r2-14,
  c1-18); a burner's rating at its pressure (c3-20); a car carrying part of a part (c3-9); the side
  faces at each place along a changing plan (c1-3); A9's consistency checks and the mirror's fixes.
- **The small gaps** (final-fixes items 8, 12 and 19, and Part C's lists), each cheap and general,
  each fact a prototype's `not_modelled` named entered from its ledger row: a door's `leaf` as a
  face, for the openings through a hinged, hung or cased door (Kähler's spy holes, Kaneko's marks;
  a door with no leaf has none); a hole's `run` through its host where the book gives it apart
  from the host's thickness, never with a recess's `depth` (Kitade's flue inlet); a member's own
  `length` (Singh's far-side inlet flue); the role `flame-hole` (Bidai's); a cover's `porous`
  (Singh's shards); a damper's `reached_through`, the openings it is worked through (Breda's cone
  holes); a firebox roof's own `lining` (Hotchkiss's dome of tiles, not given); a layer's `unit`
  as laid, its shape and sizes (Tamba's tatami brick); a fuel unit's `thickness` (Fujiwara's wood
  by stage); a grate's bars' `spacers` (Hollyweird's broken shelves and wadding); a setting's
  `fill`, the share of its chamber (Fujiwara's kedo); an observation's `duration` (Hollyweird's
  1500 hours at top temperature); a setting's shelves given in part, a reference design addressing
  each field, the translator leaving out shelves not given in full. A ledge's face and a
  restraint's holds already took their not-given forms (B0.9): Breda's ledges and Kaneko's steel
  frame are entered on them, and a bag wall's openings join the space it stands in either side
  (Breda's). `final-fixes-done.yaml` (scratch) gives each item's outcome.

### The audit against the fact ledgers (A11)

- Each design is entered from, and checked against, its kiln's **fact ledger**, tracked in
  `docs/reviews/2026-11-18-designs/ledgers/<group>/<kiln>.tsv` (the coverage groups c1 to c4, the
  prototypes' p1 to p3), one fact a row. `ledger.py` reads it by the ledgers' grammar; a row it
  can't read is reported with why, never guessed, and a row number used twice can't be cited.
- A value (or a part, a position, a gap, a `not_modelled` entry) cites its rows on its source:
  `ledger: [<kiln>#<n>]`. A malformed or repeated citation is refused when the design is read, and
  so is one on a block of the `sources` table: a block is shared, and a row is one fact.
- `audit.ledger_problems` checks that every row that is a fact is cited, in the design or one of
  its variants; that each citation resolves; that a citing value equals its row, value by value
  (the row read through the value's field, units converted, each end within the row's rounding,
  half its last printed decimal or 0.5 %; bands as intervals; overlapping but unequal a check, apart
  an error); and that the statuses agree. The audit also asks for the findings the record leaves to
  the owner, and those filed on another kiln with this one in their `also`, to be cited. A plain
  field's own source and a qualifier's are compared by the field's words (a moment's `at` by its
  time), a not-given form citing its row as a value not given, and so is a question citing the row
  of the owner's question it asks (`Question.ledger`: Hollyweird's three, which stood in
  `not_modelled` while a question had no source). In user mode (final-fixes item 7) a row is cited
  only by a value that claims it: each citing value is compared with its row, and a row no value
  cites is no problem, nor a kiln with no ledger; `audit(..., kiln=)` names the record's kiln where
  the design has no reference (the PNW kiln's is `example-pnw-hybrid-crossdraft`: no error).
- **The record's conflicts as it leaves them** (final-fixes item 2): a conflict `conflicts.yaml`
  leaves open is entered as readings citing its findings, with a question citing them all; one it
  settles (`settled_by`) wants its settled value, citing its findings, and no question, the other
  readings beside it as notes, untaken; a settled conflict's value left open, none taken, is an
  error, unless an open conflict names its readings' findings too (one finding may stand in both,
  Kähler's g6-20). Hotchkiss's 'pointed' stand-in and the questions that stood in for the audit,
  asking nothing or saying the record settles them (Hotchkiss's head, Fujiwara's himichi, Breda's
  exit ring, Ellington's rise, Kähler's front circles), are gone with it. A question may cite a
  finding its conflict names, wherever the finding is filed (final-fixes item 13: the Church's
  crowns question cites the Fireworks kiln's g4-8); a value citing one is still refused.
- Part C re-entered the prototypes from their ledgers (2026-11-23), each value citing its row and
  every fact row cited. A test audits each reference prototype against the record: no error.
  Bidai's face not given cites its row 199 on its `not_given` (item 15), as do Tamba's dogi spy
  hole and doors, Fujiwara's himitsu hatch and Hotchkiss's door, whose `not_modelled` entries
  (a face not given had no source) are gone.

### The translator

The translator stays temporary, v1's bent copy until v2 reads designs directly (Phase 7). It
records every bend; where it refuses, it tries each section of v1's document on its own and names
every cause (A10). New in revision 3, it:

- gives v1 each zone's end target, the hottest of several places, saying which and why each other
  is left out, and passes `target_time` and `sized_for`;
- for a value the tool finds, hands v1 its own sizing where v1 has one (the elements' power and
  count), said, and otherwise refuses, naming the value;
- takes one reading of an open conflict, said;
- places a hole in a wall by v1's across alone, in a side wall too (r2-8);
- says v1's default air wherever no air inlet is given, each value it reads that varies, the typical
  firing taken and the others left out, the fuel left out (a check), a lining backed by the earth
  or a part as facing the air, a domed floor as level at its walls, an outline by its widths where
  its segments meet and on its arcs, a polygon as a round chamber, a chimney's several flues as one
  of their area, which face's lining a firebox's v1 lining is (its left's, else its front's), a
  rectangular chimney's inside worked from its walls face by face (r2-22), an arched door head
  whose profile isn't given as v1's arch, a round one (final-fixes 1), and what v1 has no place
  for (posts, oil drips, `serves`, context parts);
- never fills a relation the design doesn't give: a firebox whose chamber isn't given is refused,
  an opening with no surface is left out, and a door whose face isn't given takes the whole front
  wall, said.

### Left open

From the agents' reported limits, and the decisions not yet built:

- **B0.1's `rises_toward`.** A firebox roof's `rises_toward` and a ledge's face stay plain words
  without readings (each may be not given, with its candidates, B0.9, and each plain field may
  name its own source, `field_sources`).
- **`width_at` on a firebox doesn't set its faces.** It is checked (its keys are its axis's ends)
  and the translator reads it at the mouth, but a firebox's side faces come from its one width;
  only a chamber's stations, a width varying along x and an outline give side faces along the run.
- **Arcs between stations.** A chamber's side faces and plan area follow a station's arc to the
  next, but v1 gets it straight (said); a roof station's arc to the next (`curve`, `radius`) is
  held and read by nothing.
- **A library entry isn't resolved inside design2.** A fuel spec's `library`, like a layer's, is a
  cited name: the package is pure, so nothing in it checks that the entry exists or holds the
  property.
- **A1's fine print.** A drawing's `reason` stands in for `drawn`; an inference needs its evidence
  or its reason, not both; a derivation's rule-of-thumb constant must be sourced, but its `rule`
  isn't asked. *(Closed by revision 4's R4-2: a reason meets nothing.)*
- **v1 gets a cone whatever its series** (c3-15): reference mode asks the series, and the
  translator passes a Seger cone to v1 by its number.
- **`follows` is built but not yet used.** It resolves from the design's own folder; no template,
  PNW version, kit or test kiln follows another yet, and where the templates live (package data
  with the reference designs, or a generated copy checked by a test) isn't settled. A variant that
  is another kiln is audited against this kiln's ledger, not its own (c3-6).
- **A5's other cases.** Part C made the PNW kiln's exit flue (1:1 with the ports) and its chimney's
  height `solve`. The other cases the decisions name (the castable version's dome shell,
  olsen-32cuft's cylinders, the updraft tests' burner counts) wait for those designs to be entered.
- **The prototypes** were re-entered by Part C from their ledgers (2026-11-23) and follow the
  rules above: under the full checks, revision 3's among them, the 15 reference designs have no
  reference problem and no audit error, and the PNW kiln, in user mode, no problem. The final
  fixes removed Part C's workarounds: Tamba's tube width and the Kannofen's floor width are left
  open (oq-60, oq-33), their places worked out per reading; Hotchkiss's average width is entered
  once, its faces not stated.
- **An end not stated beside a Wall part.** Hotchkiss's 5 ft length stays two readings, inside
  taken: its front and back are Wall parts, the front one's thickness hidden, and a size's end
  can't be stated as either its inner face or a named Wall part's far face (B0.11's `not-stated`
  is the band to the part's own wall, which these chambers don't have there). With such a form,
  the first chamber's inside, and every place laid from it, would rest on the hidden wall.
- **The small gaps kept in `not_modelled`,** each with a true reason citing its probe: a wall's
  lean (Bidai, b05) and the flame blocks' pointed noses (b02; their sizes and places aren't
  printed either); a floor stretch's extent across (Kähler, k5); readings of two values tied to one
  another, a relation between two values not given (Hollyweird's steps and crowns); a hung door's
  beam, frame, latches and parked place (Kaneko); a size changing through the firing (the
  Kannofen, kno8); a profile changing between stations (Ellington, e4) and places across worked
  from an arch's flank (each row's y not given); the outer form of an outside roof (the Church,
  s03); a ditch or site works (Miravet, m03); a hood, an opening's frame, a flue's lengths in parts,
  a grate's place in words, a setting in a flue and a setting's several shelves (Hollyweird); a
  setting's channels as sizes, a stage ended by a flame's length, a reading's datum with a source
  of its own, a chamber's stoking faces and a setting's step levels (Fujiwara); a lining banded
  along a slope, a stage bringing up holes, not parts, stoking by segment in turn, and the whole
  kiln's load by count (Tamba: a setting is one chamber's, so no ware count is added); a layer's
  construction in words, a place inward from an unnamed end, a pattern in a wall's plane and a
  restraint's sizes (Hotchkiss). An addition through one member of a pattern isn't added either:
  the Kannofen doesn't print which.
- **`Row.follows: floor` is held, read by nothing.** No member's level is worked out at its own
  place along a row (a row's members share the opening's z), and the one kiln that follows its
  floor, Tamba, doesn't place its rows' first holes, so there is nothing to work it on.
- **The coverage note** (`coverage.yaml`) isn't re-assessed for revision 3: the next format
  adversary re-runs the coverage proofs.

## Revision 4 (2026-11-24)

The last format adversary (`phase3/format-adversary-r3.yaml`: 1 critical, 8 major and 10 minor
issues) found the frame, Offsets, named ends, readings, bands, the copies' renaming and most of B0
holding, and one lesson unlearnt: **a requirement met by free text isn't a requirement**. Revision 4
(`phase3/revision-4-decisions.md`, binding) makes every status requirement and every audit
comparison structural, and re-enters the prototypes' values it touches from their ledger rows, each
row fixed to match in both copies (the scratch sources and the record's), with blind round 6's two
outcomes (B6-01, Tamba's stoke holes 29.2–30.9 in over the floor line; B6-02, Kitade's back wall
straight on its firebox side, the wall below the inlet 3.5–3.6 in and 8.3–9.3 in above it).

### Requirements met by structured fields (R4-2)

Every status requirement is met by structured fields only: a page, a figure and the printed words;
`against` naming a sourced value; a rule (by key or inline); an owner's answer; a borrowed link
that resolves; ledger rows; a derivation. A `reason` or a `note` is commentary and meets nothing: a
drawing says what is drawn (`drawn`), an inference names its `evidence` (parts, paths, datums,
sources keys or ledger rows, each resolving, a row checked against the record by the audit), and an
assumed derivation rests on its constant's basis, never on its `rule` in words. A scaled point's
`spread` gives a number or says how it was found in words of its own ('none' no longer passes).
The prose guard stays a second scan, with the verdict, the kiln doc, phase 0, Part C and the old
dataset added. The prototypes' values resting on prose alone were re-sourced by script from their
ledger rows' book sources: Kitade's second air hole has no reading of Fig 8-11 of its own (its 71 in
a table's, row 99, now no basis), and every inference names its evidence.

### A rule is structured (R4-1)

A rule basis is its page, its words quoted as printed, its condition (the rule's own) and how this
kiln meets it (`meets`), by key in the design's new `rules` table or inline; a condition alone is
refused, and so is 'it seemed about right'. A rule whose words print a range gives it (`least`,
`most`), and a value resting on it is that band: a point chosen inside a printed range (its middle,
its top, a typical value) is no rule. A nominal stands only where a source gives one: its own source
(the book's or the owner's point, or a reading's or an inference's), or the rule's own words
(`nominal`); `nominal_why` is commentary. Bidai's air opening, Breda's dome rise and top cone, the
Church kiln's springline, firebox lengths and grate, Fujiwara's himichi, Hollyweird's side walls,
Miravet's floor and walls, Singh's mouth and Tamba's tube width lose theirs, and Breda's floor,
borrowed from Miravet's printed 13–15 in, is that band. A count printed as a range is a band count: the design
enters the least, a variant adds each larger count, none taken, with its question (Tamba's six
segments, the variants seven and eight; a variant may build `on` another, applied first). A rule
whose condition the kiln doesn't meet gives no basis, and the value is not given (its ledger row
assumed-no-basis): Tamba's vault on p.99's climbing-kiln wall and its K-26 on p.26's anagama,
Hotchkiss's troughs in chambers 2 to 6 on p.205 (a gap now), the p.18 bricks of Kitade, Singh,
Bidai, Miravet, Breda and the Church kiln (p.18's 'For a potter who works in the range of cone
10'), Singh's top band's least on outside sources, Ellington's earth holding its arch. Kitade's,
Fujiwara's, Hollyweird's and Breda's rises take their rules' bands (p.296's 4–6 in a foot of span,
p.51's), Bidai's and Hotchkiss's walls p.99's 9–10 in.

### The audit compares every row by its path (R4-3)

Each ledger row with a value names its paths in its field (`<path> ; <path> — words`, `none` where
no value holds it). The audit compares every such row with the design's value at its path, cited or
not, in the design or in the variant that holds it: a band's end by `.least`, `.most` or `.nominal`
(a row with no basis wants no end), a count of parts by `count:<kind>`, a plain field by its name;
a path naming nothing is reported, to be fixed in the ledger. The adversary's probes are errors
now: Singh's end target mistyped at either end (1427 °F, 2200 °F) and a third chamber copied into
Kitade (row 15, `count:chamber`). Every value that claims a status and cites no row is reported, as
a check (see Left open).

### Patterns, splays and hosts (R4-4, R4-5, R4-7)

A row or an evenly spread pattern along its face's own normal, or a grid or a ring (laid in plan) on
a wall's face, is refused: a pattern lies in its face's plane, and its first member on the face (A9).
`varies: {along: through}` places each station by its depth from the hot face (`depth`), a plain
length on no frame axis, so a door's splay and a wall's lean through its thickness load. A part fits
its host (c1-2): a firebox within a chamber, a setting in its chamber and an opening in its face are
refused where the part's least exceeds the host's most.

### An opening's states (R4-6)

A band on an open share is uncertainty about one state; 0–100 % is every state and is refused. The
firer's choice is a user's `input` with `accepts`, or in a reference design the book's words for each
stage, the share not given where the book gives none: the Church kiln's six air openings ('should be
able to be opened or closed as needed', p.180) and its steering shelves (p.179), Fujiwara's damper
(p.102), Miravet's corner flues in the wood-chips stage (p.158). The owner's 'report every state' is
an instruction for the engine's run, a run note on the firing (`Firing.run_notes`, naming the
openings and dampers it concerns and whose instruction it is), never a band: Bidai's and Fujiwara's
fire mouths (11-17-26-inputs.md §2), Kitade's and Hollyweird's front air (§3). Miravet's back corner
flues in the initial firing are the record's inferred 100 %, a point (row 54).

### The minors (r3-10 to r3-19)

- A copy renames references only, never a closed list's word: a fuel named `wood`, an opening named
  `mouth` or `vent` copies with its words as written.
- Two end targets at one place are refused unless one holds under a condition, which stands beside
  the zone's own (the translator leaves it out, said); a place is its words however cased or stopped.
- The translator says 'the hottest' only of targets it compared (cones with cones, temperatures
  with temperatures), says a temperature left out beside a cone, and puts a roof hole whose place
  isn't given at the chamber's centre, saying so, never 'at its place'.
- A roof's crown is worked from its springing and its rise (over `rise_from`'s springing where
  they differ), so a datum at a rise-only vault's crown resolves.
- The prototype ledgers' stale `prototype` and `match` columns are dropped, in both copies (their
  extras take status none); the reader takes the eight columns, every group's.
- A scaled point's spread, an inference's evidence (R4-2) and an owner's answer cited by key are
  checked: an answer names what it answers for (`about`) where an assumption rests on it, and a value
  outside it is refused (Kitade's rule 6 sizes the chimney's section, so the chimney's places, not
  given, source the drawing that shows none).
- The two untrue `not_modelled` reasons are corrected: Tamba's six to eight segments are a band count
  (R4-1); Hotchkiss's slots are placed from the arch form's end board as two readings, one from each
  end of the wall, none taken (the question slots-end).
- Descriptions now say what the code does: an observation is about parts or stages (a face is
  refused), a chimney's faces aren't worked out (place things by its centre), an opening's splay is
  `varies: {along: through}`, and an `input` is refused in a reference design (A5), which records
  the book's.
- The helpers' fidelity minors the record supports are corrected: Tamba's supporting wall holds what
  isn't said (row 46), its stoke holes' pitch is measured as not stated (row 106); Singh's question
  section-scale takes the record's decisions value by value (rows 50, 84, 89) and its firing's 'about
  six to seven hours' carries its `approx` (row 24).
- The translator's results (in "The translator (C1)" above) are regenerated from the tests'
  `REFUSED` list and each refusal's full text: Hollyweird alone translates, and each of the fifteen
  others is listed with its causes.

### Left open

- **Values citing no row** (R4-3): 412 values across the fifteen prototypes claim a status and cite
  no ledger row (an opening's role, its z_point, a count of one drawn, a material, a layer's
  mortar). They are reported as checks, not refused, because the record's ledgers hold no rows of
  their own for them; entering those rows is Phase 4's, and the check becomes an error once they
  exist. A position's and a part's own sources aren't asked to cite rows yet.
- **An owner's answer's relevance** is checked where the answer says what it is about: the three
  instructions assumptions rest on (Ellington's air, Kitade's rule 6, the PNW kiln's setting) do; the
  answers values of status owner rest on (209 citations) don't yet.
- **A rule's page may be a research file's section** (Fujiwara's `region-bizen`,
  'kiln-fuelwood-by-region.md, [K2]–[K4]'), whose digits a page reader may take for pages; a field of
  its own for a research citation is left for Phase 4 (r3-16's last point).
- **p.41's wall minimum** stands as Singh's assumed 9 in, a value judgment on a rule printed for
  straight walls tied header and stretcher, where Singh's is a ring; the record keeps it (row 89), and
  the section's readings stand beside it.
- **The helpers' measurements are second readings for Phase 5, not changes:** Kitade's riser
  (7.5–7.8 in at one height, the record 6.7–7.4), Singh's floor under the arrow (9.7–10.7 in, the
  record 10–12) and its inlet circle across (7.7–7.9 in), Tamba's dogi scales (the 3½' and the 6'
  share one scale), its tube's outer line on its own scale (82.5–86.3 in) and its stoke holes'
  spacing drawn between plumb lines (level).
- **What the record has no row for:** Hotchkiss's first chamber's `holds` cites the upper chambers'
  caption (Fig 2-47), and no row says what the first holds; its 5 ft length read outside can't be
  applied beside its Wall parts (as revision 3 left open). Tamba's draft kinds share one source, so
  'climbing' (row 139, drawing) can't cite its row beside 'cross' (row 138, printed).
- **The host fit** checks a firebox, a setting and an opening by its width; posts, bag walls and a
  setting's clearances aren't checked yet (r3-7's suggestion). A grid in a wall's plane (a lattice,
  c1-56) is refused rather than given a form.
- **The translator's other two drops** (r3-12 c, d): a lining not given is still said 'only its total
  thickness (None in) is given', and spy holes left to the tool become v1's default three.
- **The coverage note** isn't re-assessed for revision 4.

## Revision 5 (2026-11-24)

The verification adversary on Revision 4 (`phase3/format-adversary-r4.yaml`: 0 critical, 6 major
and 8 minor issues) found every named case fixed and fresh probes getting round each fix. Revision 5
(`phase3/revision-5-decisions.md`, binding) builds each check over every case of its kind, by the
type or by the ledger, never by the example, each with a test that enumerates its cases (every
wording, axis, holder and part kind), and takes in the gaps Phase 4's designs found while it ran.

### A rule's range is its words' (R5-1)

A rule's printed words are read as data, in the book's typography: a number as printed (9½in.,
1-½, a spelled six), a range in every wording Olsen uses (4 to 6in., 7in. (18cm) to 9in. (23cm),
from…to, between…and, or, six to eight, cone 9-10) and a limit (up to, cannot be higher than, at
least). A rules entry's least, most and nominal are numbers its words print; a nominal only where
they print a point of its own. A value resting on a ranged rule is the band, never a point inside
it, and a value at its rule's condition's own number is the condition read back, refused. A rule's
words print a number or a term the value uses, and the rule names the kiln's features its condition
is checked against (`on`). The electric car's front is the frame's own definition applied to
p.244's facts, an inference, no longer a rule citing this ADR.

### The parts and relations are ledger facts (R5-3, R5-11)

Every source that claims a status cites its rows, by type, with no exemptions: a part's, a copy's,
a position's, a datum's, a springing's, a surface's, a stage's, a variant's, a member's, a gap's and
the rest. A part's own source cites a row naming it, and a row naming a part is cited by it, so an
added part, a dropped one and a row left behind are each caught; a firebox's `fires`, an opening's
`joins` and `serves` and a part's `within` cite their rows on their own sources, compared word for
word; count rows (`count:<kind>[:<role>]`) are compared with the design's count of that kind. The
prototypes' ledgers took 528 rows for it, in both copies. In reference mode, a value a design takes
through `follows` cites a row of the follower's own ledger, is overridden or is dropped, so a fact
printed for the base alone never passes to its follower unseen.

### Every value compared, nominals and variants included (R5-4)

A band's nominal is part of its row (`9..10 in ~9.5`, in every kind of band): the design's nominal
is its row's, and where the row prints none the design gives none. A value that overlaps its row
but isn't the same within the row's rounding is an error, not a check, for numbers, cones and words
(a count is exact however many); a text's other words stay a check. A variant's value is compared
with its row like any other; a worked value is compared at its inputs' joint corners, the band a
record works by hand; a position agrees by its distance from any datum its datum rests on. The
prototypes' 46 rows whose words give a nominal take it, and 21 derived rows the record worked at
retired points are re-worked over their input rows.

### Patterns lie on their face, for every holder (R5-5)

A pattern lies in its face's plane on every holder (a chamber's or a firebox's walls and floor, a
roof's flanks and crown, a Wall part, a straight bag wall, a door's bricking or leaf, which lie in
the door's own face); a ring in plan lies on a curved wall's face. Every member lies within its
face's extent where the extent is given (a chamber's, a firebox's, a Wall part's and a straight bag
wall's faces, a plumb face up to the crown over it), and so does a lone opening's own height:
members above a wall's top, a ring bigger than its floor and members off a Wall part are refused.

### Host fit on every axis (R5-6)

A part fits its host by its place and its size on all three axes, refused where it certainly
passes. A firebox within a chamber has its six faces within the chamber's resolved inside, from the
chamber's lowest foot (its floor, or a wall standing lower: Ellington's front wall from its dug-out
firebox's floor) to the crown of the roof over it; one that lies outside never stands inside it. A
setting's top stands under the crown. A lone opening in a plumb wall has its edges on the wall
along the wall's own axis and its head under the springing of a roof springing from that wall,
else under the crown. A floor opening's width is read across y and its length along x, its centre
on the floor.

### A printed area within its own rounding (R5-8)

A printed area or volume holds half its last printed digit beside its sizes' tolerance: Singh's
38 sq ft holds its 7 ft circle's 38.48 sq ft. A book that disagrees with itself beyond that enters
the printed value and the worked one as readings, and one of them agreeing is enough (Kato's 30
sq ft floor and 5 sq ft grate). Phase 4's coal kilns take their `not_modelled` areas back in the
integration.

### follows, borrowing and open readings (R5-9, R5-10)

A borrowed value is checked wherever it sits, a variant's among them, and compared like with like;
`follows` merges by key at every depth and `drop` takes anything by its path; `follows`, `input`
and `accepts` take sources of their own, and an input may start with no value (`user-sets`). An
open-ended band carries through the band arithmetic soundly, and readings with none taken stand on
every field, closed lists, counts and relations included; a consumer needing one value refuses,
naming the open conflict.

### A copy is its value's meaning, its qualifiers applied once

A value written `same_as` a path read resolved is that value's resolved meaning, its qualifiers
applied there once (A2); its own are never applied again, so every reader (a path, a part's size,
a derivation, the facts) reads La Borne's chamber width, the same as its bag-wall station's 10 ft
with the faces not stated on both, as 8.5–10 ft, never 7–10 ft (Phase 5, c1c-B-38). A copy's own
qualifier may be what its field's rule applies as written (a size's inside, an opening's clear,
level) or its value's own again; one its rule would apply to the resolved number is refused, never
applied twice or dropped unsaid. `.written` reads the number as written, the copy's qualifiers
applied to it once (Tamba's segments, groundhog-basic's firebox).

### The prototypes' rule bounds (R5-2)

Ellington's front wall, the Kannofen's side walls and Singh's assumed reading stood at the least
p.41 allows. p.41 gives a limit, not a value, so each is not given, the limit noted on the value,
its row not given in both copies. Hollyweird's front grate gap rested on p.117's rule, which the
record gives to the side-stoke firebox (g2-29): not given, g2-adv-5's reading of it as the front's
noted. A sweep of every rule citation in the prototypes finds no other value at a rule's bound.

### The minors (R5-7)

- A band on an open share reaching within 5 % of both shut and open (0–95 %, 5–100 %) is the
  firer's choice and is refused as 0–100 % is, in a state and in a log row's settings.
- A length varying through a wall is an opening's or a wall's, each station from the wall's hot
  face to its cold face, the host's thickness on that face.
- A copy keeps a closed list's words in a list as it keeps one word (an opening named vent whose
  roles also list vent).
- A rules entry whose least is its most is written back as its words print it, so the design's
  variants apply.
- Two readings of one share cite two sources: two on one source are the firer's choice entered as
  a conflict, refused. A run note's source, whose instruction it is, is asked in a reference
  design.
- A scaled point's spread is a spread of its own (a ±, a band, its reach) or says why none was
  measured; the prose guard reads the work's own words (the review, the doc, a step's or an
  earlier table, an impression 'seemed'); an inference's evidence is never the value itself, its
  own part's source or another kiln's row. Twelve prototype spreads that named a scale say none
  was measured, and five chambers' `holds` rest on the kiln's type the book names.
- A target beside its zone's end target holds under a condition naming when it applies ('always'
  names none) or serves a purpose of its own (a maker's rated top); a place's words drop their
  punctuation; the translator says when all of a zone's end targets are conditional.
- The prototype ledgers' 79 stale `cannot` and `forced` flags, on rows a value now carries, are
  dropped in both copies, and Kitade's row 62 says its derivation as the design has it.
- A rule's page is checked as a source's page.

### Phase 4's gaps and Revision 6's, built

- The site's coal price (by its weight) and butane price (by the gallon), each sourced like the
  other prices, for the integration's templates.
- An angle times or over a plain number stays an angle (`tan(a / 4)` was refused).
- `frame.front_is` takes readings, the taken one placing the front.
- Two springings on one banded datum are one level: their difference is worked out at the
  inputs' joint corners.
- A run note concerns any part, not only openings and dampers.
- R5-5's extents for a roof's crown and flanks (a vault's, a dome's) and a door's bricking or
  leaf.
- Already built: the ledger grammar's decimals and fractions (R5-10), a ring on a round wall's
  face (R5-5), sources for `follows`, `input` and `accepts` and the audit's written names (R5-9),
  a follower's own rows (R5-11); the translator already says a site temperature it defaults.

### Step 7's adversary, the checks made stronger (r5a, 2026-11-28)

- **A page is well formed (r5a-1).** A cited page is the book's, written in its own form ('p.N',
  'pp.N–M', 'pp.N, M', a caption's page, a figure or table beside it, joined by ';', ',' or
  'and'), each page within the book's and a range running forward; or another document, named by
  its file ('kiln-fuels.md §5'). Any other words make the page no page at all: 'p.941 top' and
  'Plate 941' are refused, where any word of three letters once switched the bound off. Kit 24's
  front rule, the frame's definition entered as a rule with no page, is an inference on p.170's
  facts, as the electric car's is (R5-1).
- **`input_if` in both modes (r5a-2).** A reference design's checks ask it too: the path names a
  value, the value is a word, and `equals` is one of the words it can take (its field's closed
  list, or the words its value, readings and candidates name), so 'gas.feul' or 'propnae' is
  refused rather than leaving the price never asked. In a variant that drops the part the path
  names (Bowen's oil and wood options drop the gas), the input is simply never asked.
- **A cited page is its row's (r5a-6).** Where a source read off a page (printed, drawing,
  scaled) cites a row read off one, the source's page is among the row's pages, or its figure or
  table among the row's; else the audit asks for the page to be read again (a check, which the
  designs' test counts). A row with no basis or not given names the pages of what it isn't, so it
  is left out. The 50 such citations in the references were each resolved: a page read and added
  to its row where both pages hold the fact (a figure on one page, its caption or text on the
  next), the kits' floor-grade rows set to p.32's pair (Fig 6-67 prints no grade), and four
  not_modelled entries holding facts of two pages split, one source each.
- **Status `derived` works something out (r5a-7).** A source that isn't a `Valued` with a
  `derive` (a part's, a position's, a springing's, a constant's or a `not_modelled` entry's
  source) may not claim status `derived`; it is `inferred` with resolving `evidence` (or `assumed`
  with its basis). `sources.*` table blocks stay exempt and are checked at each citing node.
  Mathematical `pi` is built into derivation expressions (`MATH_CONSTANTS`), so designs no longer
  carry fake `3.14159265` constants of status `derived`.
- **Word fractions parse whole-and-fraction cleanly (r5a-3).** `rules._NUMBER` parses mixed word
  fractions (`four and a half`, `2 and a half`, `twenty-one and three-fourths`) and standalone
  compound word fractions (`one-half`, `two-thirds`, `three quarters`, `a quarter`, `a third of`)
  as single `Printed` numbers, rather than appending a loose `0.5` or matching bare ordinals like
  `the third chamber`. `every_number` keeps contextual bare `half` (`half the space allotted`)
  only when disjoint from `_read` matches and refuses hyphenated compounds (`a half-bat`) or
  non-measurement uses (`half right`).
- **The impression scan exempts only `Question.ask` and quoted `printed` text (r5a-4).** In
  `sources.text_problems`, `IMPRESSION` no longer skips `Question.meanwhile` or `Question.record`,
  and skips `printed` only when the text is enclosed in quotation marks (`"..."` or `“...”`).
  The four verbatim Olsen quotations using `seem`/`seems` (`p142-module` in `kit-24` and
  `fastfire`, `p174-require` in `kit-24`, `olsen-oil-drip`'s `obs.clearing`) are explicitly quoted.
- **Unused `rules` entries are reported (r5a-10).** `sources.rules_table_problems` reports any
  own `rules.<key>` entry that no value or variant in that design cites (inherited rules on a
  follower via `follows`, and `variant=True` checks where a variant drops/overrides a rule-citing
  value, stay exempt). Follower-only rules (`p81-flue`, `p174-equal`, `p174-twenty`,
  `p172-clearance`) moved to the follower designs that cite them, and unused rules table entries
  across 17 reference designs (including `meaders-cheever`'s `p112-thirds`) were dropped.
- **Bowen's observations moved out of `not_modelled` (r5a-9).** `bowen-mountain#159` and
  `bowen-mountain#162` moved into `firing.observations` (`salting-drop` and `longer-chamber`).
- **Every `not_given` in reference mode explains what the book shows (r5a-5).**
  `reference._not_given_problems` requires non-empty `says` on every `NotGiven` in a reference
  design and refuses bare kind-echoes (`not printed`, `not drawn`, etc.); user designs stay
  exempt. Populated all 486 missing reasons and 27 bare kind-echoes across the reference designs,
  and scaled Kato's fireboxes (`x_centre`), mouths (`mouth-left.x`), and ash pits (`pit-left.x`)
  against the printed 7 ft chamber length on Fig 5-4's plan (`kato-coal#80` updated to `scaled`
  in both ledger copies, `LEDGER_TALLY` adjusted cleanly).

### Left open

- **Kahler's floor exits** pass the side walls' faces by 1 in each (printed 9 in across, their
  centres scaled 11.5 in off the centre line of a 30 in floor). An exit at a wall's foot may run
  under it, so a floor opening's centre is checked against its floor, not its edges; the record
  should say whether these do.
- **A chimney section's extent:** the Resolver doesn't work out a chimney's faces (things are
  placed by its centre, R4), so its sections have no extent to check members against yet.
- **Phase 4's gaps not built, each with why:**
  - a mirror of a derived distance: reflecting a derivation takes each input's own reflection, a
    change to how copies are written, not a cheap one;
  - a part kind for a pit or a ditch dug outside the kiln: a new kind with its geometry and the
    translator's say; the coal kilns enter them as `not_modelled` meanwhile;
  - a chimney section's own source to cite a part row: a section is cited through its chimney's
    row, and its own would need the audit's part rows to reach sections;
  - a ledger row listing part faces: the words grammar reads parts' members; a list of faces wants
    its own case, judged with the template rows that need it;
  - p.142's 'fill the grate half full': a firing instruction with no field, waiting on the
    firing's fuel schedule;
  - the scratch runner's `kiln=` for user designs: a scratch tool, not the format.
- **Revision 6's list** (none blocking, each a new field or kind for one group's case, not cheap
  and general enough to build here): a lid's steel band and handle; a rating block (the translator
  drops Skutt's 2300 °F unsaid); sources on `Question.chooser` and `OwnerAnswer`; a gap of kind
  none citing a printed row gives a false check; a port area spread over several parts, a burner
  manifold, a rule between two areas, an exit's orientation in a crown, a door's hinge side; a run
  instruction; a layer's grade; a row over two readings; a chimney not shown (`stands` required);
  a design's name's source; a roof's lip and an opening's cap; an oil-drip unit's construction; a
  floor's own plan; burners' safety and ignition systems; a concrete platform; a layer's strength;
  a restraint's size and feet; firing options beyond openings and dampers; an observation's
  temperature drop; an addition as a rate per volume; a door head rising into the vault;
  `same_as` a value not given; `follows` mechanics the audit doesn't yet know.

## Migration

- **Phase 3 (now):** the format is reviewed adversarially against the other kilns, every confirmed
  fact enterable without distortion and read one way. The coverage note
  (`design2/coverage.yaml`) maps each of the 78 requirements to the fields that carry it: after
  revision 1, 56 in full and 22 in part (each saying what is missing), none not at all; the first
  round's 58 overstated it (fa-50 to fa-57).
- **Phase 4:** the 85 designs are re-entered value by value from the ledger and the book, the 52
  reference kilns first; the dataset's facts and the kiln docs generated from them. v1 and v2 read
  the translations meanwhile.
- **Phase 7:** v2 reads design2 directly, each field one way; v1's surfaces follow; `model.py` and
  the translator go then, not before.

## Implementation status (accepted, Waves 1–3, 2026-11-30)

- **Format verification and CI coverage gate:** all 52 built reference kilns (`mode: reference`)
  and all 85 `examples/design2/*.yaml` files resolve and validate with `0` faults
  (`DESIGN_FAULTS: dict[str, str] = {}` in `core/tests/test_design2.py`, and
  `test_all_52_reference_kilns_resolve_cleanly` in `core/tests/v2/test_spec.py`).
  `kilndesigner.design2` has reached **`98.64%`** combined branch+statement coverage across
  `1,072` tests (`core/tests/test_design2.py` and `core/tests/test_design2_coverage.py`), is no
  longer omitted in `[tool.coverage.run]` (`pyproject.toml`), and participates directly in the
  `98%` CI coverage gate (`test-design2` in `.github/workflows/ci.yml`).
- **V2-1 (`kilndesigner.v2.spec`, `core/src/kilndesigner/v2/spec.py`):** read-only banded SI
  contract (`KilnSpec`, `Band`, `MissingField`, and part specs) built from `design2` via
  `design2.derive.Resolver` (`load_spec`, `from_design`, `reference_specs`). Unknowns (`not_given`,
  open conflicts, and `solve` fields) remain recorded in `KilnSpec.missing` rather than filled
  with unprinted defaults.
- **V2-2 (`kilndesigner.v2.heat.from_spec`, `core/src/kilndesigner/v2/heat/from_spec.py`):** direct
  `KilnSpec -> v2/heat` builders (`fuel_from_spec`, `rated_fuel_from_spec`, `target_from_spec`,
  `geometry_summary_from_spec`, `cavity_from_spec`, `draft_inputs_from_spec`,
  `draft_path_from_spec`, `ground_from_spec`, `elements_from_spec`, `wall_layers_from_spec`,
  `heat_model_from_spec`, `series_model_from_spec`, `firing_time_from_spec`) plus
  `v2/heat/{setting,partial_lid,stacked}.py` that never import `kilndesigner.model` or
  `kilndesigner.designfile` and raise `NotModelledError` (`HeatNotModelledError`) when required
  design data are absent. Verified across all 52 reference kilns
  (`test_sweep_all_52_reference_specs` in `core/tests/v2/test_heat_from_spec.py`: 52/52 kilns
  handled cleanly with zero unhandled errors).
- **V2-3 (`kilndesigner.v2.statics.from_spec`, `core/src/kilndesigner/v2/statics/from_spec.py`):**
  direct `KilnSpec -> v2/statics` rigid-block limit-analysis adapter (`statics_from_spec`,
  `statics_band_from_spec`, cold and hot with optional `FaceThermalProfile`s from `v2.hot`)
  without importing `kilndesigner.model`. Missing geometry or unmodelled forms return honest
  `KilnStatics(..., missing=...)` refusals. Verified across all 52 reference kilns
  (`test_all_52_reference_specs_sweep` in `core/tests/v2/test_statics_from_spec.py`: 52/52 kilns
  handled with zero crashes and zero false collapses; `PASS=8 REFUSED=44 FAIL=0`).
- **Direct consumption across surfaces:** `design2` and `kilndesigner.v2.design_spec` are now
  consumed directly by:
  - **Engine front door (`kilndesigner.v2.report`):** `design_spec(spec) -> V2Report`,
    `heat_report_from_spec`, `V2StaticsReport`, `V2HeatReport` (re-exported on `kilndesigner.v2`),
    and guarded by the import-linter contracts in `pyproject.toml`.
  - **CLI (`kilndesigner_cli`):** `v2-check` and `v2-design` (`cli/src/kilndesigner_cli/main.py`).
  - **API (`kilndesigner_api`):** `GET /api/v2/examples`, `POST /api/v2/check`, and
    `POST /api/v2/design` (`api/src/kilndesigner_api/routes.py`, with regenerated TypeScript client
    in `packages/api-client`).
  - **MCP (`kilndesigner_mcp`):** `list_design2_examples`, `get_design2_example`,
    `validate_design2`, and `analyze_design2` (`mcp-server/src/kilndesigner_mcp/server.py`).
  - **Web UI (`@kilndesigner/web`):** `/v2` route (`V2Explorer` in
    `web/src/pages/V2Explorer.tsx` and factual no-flags `V2ReportView` in
    `web/src/components/V2ReportView.tsx`).
- **Transitional `C1` translator status:** `design2.translate` and legacy `model.Kiln` stay in the
  tree solely for legacy v1 commands/routes/workers (`build`, `simulation`, `bom`, `plans`,
  `/designs/*`, `/simulations/*`) until Wave 4 completes the remaining cutover and retires v1 heat
  physics and `examples/olsen/`.

## What it costs

From the requirements analyst's survey of what reads `model.py`
(`scratch/review-1118/phase3/coupling-digest.txt`):

- `model.py` itself, 3,122 lines; 45 of the engine's 68 top-level modules import it (35,570 lines,
  about 1,100 touches), among them the layout modules v2 may use (massing, firebox_parts, run_parts,
  openings, geometry, form, shape, shell, vault).
- v2: 12 of its 34 files import the model (12,813 lines, about 390 touches), paths.py, kiln.py and
  chamber.py most.
- The web form: `DesignForm.tsx` (2,555 lines) and its tests (`form.test.tsx`, 1,433 lines), about
  480 touches over 51 files; the API's routes and tasks; the CLI and the MCP server thinly.
- The tests: 56 of the core's 120 test files import the model (about 670 touches); every example
  and template is loaded by v1's tests, which now skip `examples/design2/`.

Until Phase 7 the two formats live side by side, joined by the translator: a cost in code and in
care, as every bend it records is something v1 and v2 compute differently from the design.

## Open question for the owner

Do the users' own designs and the templates move to the new format now, with the reference kilns in
Phase 4, or later, when v2 reads it (Phase 7)? Now keeps one format for every design and lets the
templates follow their reference kilns; later keeps the web form, the CLI and the API on today's
schema meanwhile, and the users' designs untouched until the engine can use the new one. Either
way the format can say them since revision 1: the owner's PNW kiln is entered in it (user mode),
its supplies, burners, elements, hand-over and shell included; its translation is refused, its
cylinder count being the tool's to find, which v1 can't size *(revision 3, A5)*.

## In an interview

"The designs were wrong in ways the schema invited: each field carried a hidden datum and an
implied frame, and a value's source lived in a comment that drifted from it. So the new format has
one stated frame, every height says what it's measured from, and every number carries where it
came from, as a band or as two readings side by side when the book disagrees with itself. The old
engine keeps running through a translator that writes down every approximation it makes."
