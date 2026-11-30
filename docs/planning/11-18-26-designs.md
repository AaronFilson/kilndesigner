# Designs: confirm, review, represent, re-enter (plan of 2026-11-18)

The owner, 2026-11-18:
- "Do a complete review of the designs, it is critical that all of the designs are right, since
  the engine is going to be built around them."
- "Make a new plan to tackle this work. Start with doing more pdf reading and confirming the
  findings, then do adversarial reviews. If you need to start over on designs and how they are
  entered, what they can represent, that is allowed. This is entirely critical to the success of
  the project."

This plan comes before everything in `02-plan.md`'s "Next, in order". Engine work waits for it
(the owner, 2026-11-18: "Engine changes come after the designs are set").

## Why: what the review of 2026-11-18 found

Eight reviewers, each in its own worktree, read every value of the 85 designs (the 52 reference
kilns, the 13 other examples, the 20 templates) against the book: 3,850 values, each given a
verdict (checked by script). They found **304 problems: 45 critical, 123 major, 136 minor**. Only
two of the critical ones have been checked on the page by a second reader so far (Meaders David's
inlet flue, Chappell's vault); both held.

The findings fall into five kinds:
1. **Readings of the book that are wrong or unconfirmed.**
   - Axis: Kitade's 4 ft and 8 ft, the Kyoto type's 4½–6 ft, Chappell's firebox.
   - Datum: chimney heights measured from other places than the field says (Breda's bottle stands
     25 ft over the dome ceiling, so 32 ft over the floor; the anagama, Hotchkiss, Bae,
     Fujiwara); crown or springline (Kähler, La Borne); inside or outside (Fujiwara's dogi,
     Hotchkiss's main firebox, Kenzan's firebox).
   - Mis-scaled: Ellington's side holes on a wrong datum, Meaders David's door on the wrong arch,
     Singh's low-fire mouth on the wall's hatching, Bidai's firebox read with its side view the
     wrong way round.
2. **The design file can't say what the book shows, so values were bent to fit.**
   - A firebox against a wall has no field for which way it runs or where its mouth is: thirteen
     side-stoked boxes and troughs are entered sideways (Kitade, the Kyoto troughs, Sturt, the oil
     drip, Bowen's pit, Hollyweird's second firebox, Olsen's two-chamber design).
   - Holes through a vault's flank (Tamba, Ellington); doors drawn but not sized (Chappell,
     Hollyweird, Hotchkiss, the Kyoto type); the chimney's base and datum; bag walls; flue
     channels under the floor; domed floors; a step inside one chamber; two flue sizes in one wall;
     lining layers that change with height.
3. **Engine reasons in the designs**: Church's vault lowered from the owner's 6 ft for the
   statics; Fireworks' walls raised to 36 in for the same reason; Bidai's and Kawaii's door
   heights; the groundhog's chimney section; the Kannofen's mean crown.
4. **Owner answers misapplied**: Singh's low-fire mouth (16½ in against the 12–15 in the owner
   read), the Phoenix kilns' chimneys (the ⅕–¼ band the owner set aside for ¼), Church's 6 ft.
5. **Drift**: a value, its comment, its dataset fact and its doc row are four records of one
   thing, and they disagree (about 100 of the minor findings).

The lesson: one fast pass of design edits made new errors (that same day's Kitade firebox, Meaders
David's door, Conrad's air shape, the Kannofen's mean). So nothing changes a design until a second
reader has confirmed it on the page, an adversary has tried to break it, and each value carries its
own source so the records can't drift.

## Rules for every phase

1. **The book is the truth.** The owner's recorded answers are decisions and stand. Then printed >
   scaled with its spread > read off a drawing > assumed with a stated reason and source. A
   scaled value never overrides a printed one; a disagreement beyond the spread goes to the
   owner's copy (`11-09-26.md` §A).
2. **Blind confirmation.** No reading enters a design until a second, independent reader has made
   it from the page, given the question and the page but not the first reader's answer.
3. **Adversarial review.** Every change, and the values called right, face a reviewer whose job is
   to refute them.
4. **Measure, not decide.** The design follows the book, never the engine. An engine refusal or
   limit is never a reason for a value, and never a fact about a kiln.
5. **Never invent.** What the book doesn't give stays "not given", a band, or two readings side by
   side; it isn't filled with a number to make a field happy.
6. **The owner's answers** are never contradicted or re-asked. A question for the owner's copy is
   written only after a high-zoom reading and a search of `docs/planning/`, and it says what was
   read.
7. **Audits by script.** No phase is called done until a script over its records confirms it, and
   the report says what was in scope and what wasn't.
8. **Engine after designs.** No engine change until Phase 5 is done.

## Phase 0: keep the review (2026-11-18)

The reviewers' findings came back as messages; the harness refused their report files. They are
written to disk as data:
- each reviewer writes a ledger (`scratch/review-1118/<group>/ledger.yaml` in its worktree), one
  entry per finding: id, kiln, severity, category, where (file, line, path), what the design says,
  the claim, the evidence (crops, zoom, pixels, the dimension scaled against), the pages (book
  page, PDF index, figure), confidence, the proposed fix, whether it rests on the book, and a
  **neutral question** that a blind reader can answer without being told the claim;
- the coordinator merges the eight into one ledger and checks by script that the counts match the
  reports (304; 45 / 123 / 136) and that every book finding has its question.

## Phase 1: confirm by reading the book, blind

- Every finding that rests on the book gets a second reading: critical first, then major, then
  minor. Fresh readers, grouped by pages (not by the reviewers' groups), are given the questions
  and the pages, never the claims.
- Each answer carries its evidence: the crop, the zoom, the pixels, the printed dimension scaled
  against, the spread, and the reader's confidence.
- The coordinator compares each answer with its claim:
  - the same within the spread: **confirmed**;
  - different: a **third reading** at higher zoom, by a reader who sees both readings and the
    page;
  - still split: **for the owner's copy**, both readings recorded.
- Critical findings get a second method where the book allows one: another figure, the text, a
  photo.
- Drift findings (no book reading needed) are checked by script against the files.
- **Done when** every book finding is confirmed, refuted or put to the owner's copy, with two
  readings on record, and a script confirms none is left.

## Phase 2: adversarial review

- **Of the confirmed findings.** For each one that changes a value or a meaning, an adversary
  argues the design was right: other readings, other figures and pages, the owner's answers, the
  field's meaning. The adversary also checks the proposed fix for new axis or datum errors,
  invented values and conflicts with owner answers.
- **Of the values called right.** The review found most critical problems in geometry. Adversaries
  re-check every kiln's geometry-critical values (chamber, roof, fireboxes, flues, chimney,
  openings) against the book, looking for what the first pass missed. New findings go through
  Phase 1's blind confirmation.
- Each finding ends as: accept, accept with a changed fix, reject (with the reason), or the
  owner's copy.
- **Done when** every critical and major finding has survived an adversary or fallen to one, and
  the re-check of the "ok" values is ledgered.

## Phase 3: how designs are entered (starting over is allowed)

- **Requirements, from the confirmed ledger**: what each kiln needs the design to say, with the
  kilns that need it. Among them, from the review:
  - each value's source with the value (status, page, figure, spread, reason, the owner's answer),
    bands and two readings side by side;
  - every part placed and oriented, with stated datums: fireboxes outside or inside a chamber,
    which way they run, which faces hold their mouths, stoke holes and air; ash pits, bag walls,
    flue channels under the floor; chambers in a row each with its own size, floor heights,
    slope, plan and roof (direction, springings, peak, crown at stations); domed or stepped
    floors; holes on any surface (walls, vault flanks, floor, roof); doors with or without a size;
    flues between chambers per wall; the chimney's place, base and height datum;
  - linings per element and by height; overcoats and earth against a wall;
  - the firing as the book gives it: stages, times, openings' and dampers' states, cones per
    chamber, fuel.
- **Options**: extend the present `Kiln` schema, or a new design format in which each value carries
  its source (so the dataset and the design are one record and the kiln docs are generated from
  it) and every part has an explicit place and orientation.
- **Prototype** on the hardest kilns: Kitade, Hollyweird, Bidai, Breda, the Kannofen, Ellington,
  Church, Singh's low-fire kiln.
- **Adversarial review of the format**: for each of the 52 kilns, can every confirmed fact be
  entered without distortion, and can the engine read each field only one way?
- **ADR 0018** records the choice, as proposed; the work continues on it, and the owner's review of
  the PR decides.
- **Done when** the format carries every confirmed fact of the 52 kilns without distortion and the
  adversaries have signed off.

## Phase 4: re-enter the designs

- From the ledger and the book, value by value, each with its source: the 52 reference kilns
  first, then the 13 other examples and the 20 templates (a template that follows a reference
  kiln takes its values from it).
- The dataset's facts and the designs become one record (or the dataset is generated from the
  designs); the kiln docs are generated, so they can't drift.
- Scripts check: every value has a source; every printed or scaled fact in the ledger is in the
  design or in its "not modelled" list with a reason; units; bands.
- **Done when** the scripts pass for all 85 designs.

## Phase 5: adversarial review of the new designs

- Two independent reviewers per kiln, blind to each other, every value against the book;
  disagreements go to a third reader; repeated until a full pass finds no critical or major
  problem. Then the scripted audit.

## Phase 6: the owner's copy

One list, each question with what was read, both readings, and what the design does meanwhile. The
answers go into the designs through Phases 1–5's checks.

## Phase 7: then the engine

v2 reads the new designs, each field one way only; v1's surfaces follow (module review item 4); the
tests are rebuilt on the new designs and the bar is run again.

## What carries over

- Branch `kitade-rows`: the schema fields added on 2026-11-18 (port shapes and states, rows'
  arches across, sloped floors, per-chamber sizes, flue sills, fireboxes by chamber, stoke-hole
  counts, chimney bands, timed states, open tops' cover) stay until Phase 3 decides. The design
  edits of 2026-11-18 aren't trusted until Phase 1 confirms them: several were wrong.
- The dataset (`core/tests/v2/reference_kilns.yaml`), the page map and the scalings
  (`docs/research/olsen-figure-scaling.md`) stay the measurement record until Phase 4.
- The confirmed ledger is committed (`docs/reviews/2026-11-18-designs/`), without page images
  (the scans are the owner's and stay out of git).

## Status

**Phase 0 (done, 2026-11-18).** The eight reviewers wrote their findings as data ledgers, merged
into one: 304 findings (45 critical, 122 major, 137 minor; one group's headline count had major
and minor swapped, corrected from its findings' own severities). 218 rest on the book, each with a
neutral question; 86 rest on the files alone. Every value of the 85 designs has a verdict
(checked by script).

**Phase 1 (done, 2026-11-18).**
- A separate agent audited the 218 questions against their claims for leaks: 186 clean, 28 minor
  and 4 major leaks, all 32 rewritten neutral before any reader saw them.
- Seven fresh readers answered the 218 questions blind, from the scans alone (barred from the
  designs, the dataset, the docs and earlier scalings), grouped by page.
- Seven adjudicators compared each answer with its claim and made a third reading on the page
  wherever the two weren't plainly the same (about a third of them).
- An agent checked the 86 file-only findings against the files: 76 confirmed, 9 partly, 1 found to
  need the book (covered by two book questions); it also found 6 new stale lines.
- **Result:** of the 304, 44 of the 45 critical findings stand (28 confirmed, 15 with an amended
  value, 1 for the owner's copy), and one is refuted: Singh's low-fire walls are about 9 in
  (8.8–10.0 on the section's own printed 4 ft and 5 ft), not 11¼–14½. All 122 major and 137
  minor stand or are amended, but for 5 major and 1 minor left to the owner's copy or the book.
  45 findings came back with a different value than the reviewer proposed (amended).
- **For the owner's copy so far:** Olsen's three-chamber kiln, whether p.224's "120 cu. ft" a
  chamber includes the space under the arch; Tamba's stoke-hole spacing, the first digit of
  1½' or 2½' (Fig 4-7); Hollyweird's 15 × 18 in inlet, where it stands; the groundhog's "9–30""
  chimney depth, the flue's or overall; Meaders David's door height; Kenzan's firebox depth (a
  sketch's receding axis at full or half scale).
- **The book disagrees with itself** in about 30 places the readers found
  (`scratch/review-1118/book-disagreements.yaml`), e.g. p.140 against p.199 on the grate's
  height, p.202's text against p.203's captions on whose firebox Figs 8-8 to 8-10 are, Fig 4-85
  against p.112 on the groundhog chimney. Where a value rests on one, both printed readings are
  the book's: the representation (Phase 3) must carry two readings side by side.
- **Corrections to the same-day edits** caught by the process include Conrad's damper slot (two
  dimension columns, so 49 in up, not 73), the anagama's flue (about 50–120 in, not 72–145) and
  Kitade's firebox axis.

**Phase 2 (done but for round 2's adjudication, 2026-11-19).** Eight adversaries, one per kiln
group:
- attacked the 160 confirmed critical and major findings: 97 stand, 60 stand with a changed fix,
  2 fall (Phoenix-Wright's firebox heights, which rest on the owner's reading of Fig 5-39 as five
  courses; naming the PNW kiln's Ransome B3, which the library picked, not the owner), 1 goes to
  the owner's copy (Kaneko's wall thickness);
- settled 3 of the 7 owner's-copy items from other pages (the groundhog chimney's 9–30 in is its
  flue's depth; Meaders David's door about 18 × 33 in; Kawaii's common walls 12 in, six flues a
  wall);
- re-checked about 1,900 values the review had called right and found 60 new problems (8
  critical), e.g. Bidai's firebox length measured from outside the front wall, Bidai's "3 TO 1
  SLOPE" being the whole kiln's climb (borrowed as the floor slope by Suzuki and Tobe), Kähler's
  chimney standing beside the back wall, not through the arch, and Breda's flue rings scaled on
  the wrong reference.
- The 66 new findings (with 6 from the file check) went through the same blind confirmation:
  their 53 book questions audited for leaks (all 53 rewritten: the adversaries' "report" fields had
  been summaries of the finding), read blind by two fresh readers, and adjudicated.
- The decision record (`scratch/review-1118/decisions.yaml`, 370 findings) holds each finding's
  final state, fix and knock-ons.

**Phase 3 (under way, 2026-11-19).**
- An analyst catalogued 78 requirements from the evidence (each with its kilns and findings):
  today's schema carries none of them cleanly (58 distorted, 20 not at all). Recommended and
  taken: a new design format (ADR 0018, proposed), every value with its source and every part
  placed in one stated frame, staged with a translator to today's schema that records each
  approximation.
- A first draft (`core/src/kilndesigner/design2/`, merged) and three prototypes, then 13
  prototypes in all and an adversary of the format itself: 223 format issues (the adversary's 64,
  9 critical, e.g. angles and shares both dimensionless, `faces: outside` ignored, an opening's
  height defaulting to its centre, nothing at an angle in plan, the owner's kiln not expressible;
  the builders' 159), and the translator refusing most prototypes. The format is being revised
  once to cover them all, with the coordinator's decisions: it covers users' designs fully, and
  the translator handles burners, elements, oil drips, several fuels and chimneys, open tops and
  vaults from the floor.
- Round 2's adversary (44 issues, 8 critical) found among other things that the migration to
  Revision 1 had filled the prototypes' sources mechanically (quotes copied from neighbouring values,
  stock reasons, the v1 files cited as sources, the engine's cylinder count stored as the owner's),
  that `5:12` read as 312 and that the owner's kiln translated to fire to cone 010.
- **Revision 2** (14b26cf) settles 37 and partly settles 7. The changes:
  - reference mode refuses filled sources;
  - each part kind lists the fields a reference design must address;
  - the reader is YAML 1.2;
  - bands are sound for any expression;
  - a checker tests each design against the decision record.

  The 16 prototypes were re-entered from the decision record: 0 reference problems, and 0 checker
  errors on the 15 reference kilns. What the book doesn't give is now not given, among it seven
  target cones that earlier rounds borrowed or assumed. Five prototypes translate to today's
  schema. Eleven are refused, each with its cause:
  - three are today's schema's own limits;
  - five lack a value the record doesn't give;
  - three have a qualifier that can't be applied.
- **The sign-off round found the format not ready** (no restart):
  - **The third format adversary:** 45 issues, 2 critical and 28 major. Of Revision 2's 74
    dispositions, 32 hold and 42 hold partly. Every check was a hand-kept list that a rewording
    passes:
    - an empty source passes;
    - "copied from the v1 YAML" passes;
    - 211 assumptions in the prototypes named no rule;
    - qualifiers were accepted and applied nowhere on several sizes.

    Its book checks of four prototypes found misreadings too. For one, Bidai's 18" spans the back
    block and the flue channel, not the channel alone.
  - **Four coverage adversaries** listed every confirmed fact of the 37 reference kilns without a
    prototype and of the 33 users' designs and templates, each with a snippet proof: 4,381 facts,
    72 % carried without distortion, 917 flagged, 323 not given; 188 issues, 19 critical. Most
    flags fall under a few general shapes:
    - two readings of any value;
    - a length that varies along the kiln;
    - repeated members;
    - plan and section outlines;
    - firing logs and several firings;
    - printed areas;
    - fuel as the book gives it;
    - a size naming what each end is measured to;
    - "the tool finds this value";
    - designs that follow another instead of copying it.
  - The page map was a page off for pp.15–25 (p.26 is scanned twice). It is corrected, and the
    record's readings had used the right pages.
- **Revision 3** (`scratch/review-1118/phase3/revision-3-decisions.md`, under way) replaces lists
  with rules that follow from the types, each proved by a test over every field of its kind. It
  builds the general mechanisms rather than a field per kiln.
- **Fact ledgers:** every confirmed fact of each kiln, one value per row, with its status and
  source. The coverage tables are the ledgers of 70 designs. Three agents are writing the 15
  prototype kilns' ledgers and comparing the prototypes against them. Phase 4 will enter each
  design from its ledger, each value citing its row, and the checker compares value by value.
- **Readings awaiting blind confirmation** are collected in
  `scratch/review-1118/pending-readings.yaml`, with the decision auditor's conflicts.

**Stopped here (2026-11-19), for the weekly token limit.** Every agent was stopped. The record is
kept in `docs/reviews/2026-11-18-designs/` (see its README). To resume, in order:
1. **Revision 3** (`docs/reviews/2026-11-18-designs/phase3/revision-3-decisions.md`, Parts A and B)
   is decided but not built. The designer had started Part A in its worktree
   (`.claude/worktrees/agent-ac5260f17a5e2573c`, branch `worktree-agent-ac5260f17a5e2573c`). Any
   work there is uncommitted and partial: look at it before reusing it.
2. **Finish the 15 prototype kilns' ledgers** (`brief-ledger.md`). Some are complete in `ledgers/p1`
   to `p3`; check each one.
3. **Finish the decision auditor's groups g1, g3 and g5** (`scratch/review-1118/audit-decisions/`,
   its `fork-brief*.txt`). Then merge all eight groups into one owner's question list.
4. **The blind round** for `pending-readings.yaml` and the auditor's conflicts.
5. **Part C:** re-enter the 16 prototypes from their ledgers, each value citing its row. Then the
   next format adversary re-runs every coverage proof. Phase 4 starts only on its "ready".

**The way to the finish (2026-11-23, the owner's budget reset).** In order, each step's records on
disk and committed:
1. **Revision 3 completed in the worktree branch:**
   - the rest of B0, B1, and c1's, c3's and c4's items;
   - A7's rest, A9, and the forced relations (B0.9);
   - A1 to A3 finished;
   - A11, the audit against the ledgers;
   - ADR 0018 revised.
2. **The decision auditor's groups g1, g3 and g5**, then one merged owner's question list and
   conflicts file.
3. **Blind round 4** on every reading made since round 3:
   - pr-11 to pr-13;
   - the ledgers' read-on-scan rows;
   - c2's N1 to N9;
   - the auditor's unsettled conflicts.

   Neutral questions, a leak audit, two blind readers, an adjudicator.
4. **Part C:** the 16 prototypes re-entered from their ledgers, each value citing its row, A1 and A3
   on.
5. **The last format adversary,** with fresh probes, every coverage proof re-run, and the prototypes
   against their ledgers. Merge into `kitade-rows` on "ready".
6. **Phase 4:** the 37 other reference kilns and the 33 users' designs and templates, entered from
   their ledgers (templates and versions by `follows`).
7. **Phase 5:** two blind reviewers per kiln group against the book, an adjudicator, repeated until
   no critical or major problem remains.
8. **Phase 6:** the owner's copy, one list. Then the owner's answers go in, and the engine
   (Phase 7) follows.

**Where it stands, 2026-11-24.** Branch `worktree-agent-ac5260f17a5e2573c` holds the format and the
prototypes; `kitade-rows` holds the record.
- **Revision 3 is built and integrated:**
  - A1 to A11;
  - B0's 15 mechanisms;
  - B1;
  - the coverage's c1 to c4 items;
  - the final fix list from Part C.

  `test_design2.py` passes 720 tests; ruff, pyright and lint-imports are clean. ADR 0018's Revision 3
  section says what's built and what is left open. Every limit left open is in a design's
  `not_modelled`, with its probe.
- **Part C is done:** the 16 prototypes are re-entered from their fact ledgers, each value citing its
  row. All 15 reference prototypes have 0 reference problems (full strict checks) and 0 audit errors
  against the record. The PNW kiln has 0 user-mode problems.
- **Blind rounds:**
  - **Round 4:** 114 questions on every reading agents made on the scan after round 3. An
    independent leak audit rewrote 48; four readers; an adjudicator with 52 third readings. 95
    confirmed, 11 changed, 7 refined, 4 not given, 3 two readings.
  - **Round 5:** 51 questions; 23 rewritten by the leak audit; two readers. 37 confirmed, 12
    refined, 3 changed, 1 two readings.

  Both rounds are applied to every ledger and prototype.
- **The fact ledgers of all 85 designs read in full:**
  - the 70 coverage ledgers, normalized: 5,332 rows;
  - the 15 prototype ledgers.

  Engine results, borrowed cones and temperatures, and values sized by a rule are not facts: they
  are not_given, or the tool finds them (`solve`).
- **The owner's question list** (`record/owner-questions.yaml`): 141 questions, and 19 more already
  answered by the owner's records. Conflicts: 44, each settled by the record or carrying its question.
- **Outside the design format:** 26 tests in the v1/v2 engine fail on `kitade-rows` as committed:
  - fireboxes;
  - olsen-kilns builds;
  - plan outline;
  - round drawings;
  - run masonry;
  - shell;
  - templates;
  - v2 heat paths.

  They come from the schema work of 2026-11-18 and belong to Phase 7.

**Later on 2026-11-24.**
- **The format, three more rounds:**
  - The last format adversary (`phase3/format-adversary-r3.yaml`): not ready, but converging, with 1
    critical and 8 major.
  - Revision 4 (`revision-4-decisions.md`) is built on the design branch: 764 tests.
  - The verification adversary on it (`format-adversary-r4.yaml`): 0 critical, 6 major and 8 minor.
    Every named case is fixed, but fresh probes get round each fix.
  - Revision 5 (`revision-5-decisions.md`) builds each check over every case of its kind. It is
    running in its own worktree, with the gaps Phase 4 found.
- **Blind round 6** checked the last adversary's two fidelity findings.
- **Every value cites its row.**
  - The 412 values in the prototypes that cited no ledger row now each cite one. 299 rows are new,
    taken from the record. One value had no record: a brick grade copied onto a Hollyweird wall,
    now not given.
  - Parts, copies, positions and relations cite rows too, and an uncited value is an error in
    reference mode.
  - 25 nominals that stood at a band's middle or end are dropped.
  - 766 tests.
- **Phase 4: 59 of the 69 designs are entered,** each from its ledger:
  - the 37 reference kilns;
  - the 12 users' examples;
  - 10 of the 20 templates.

  Each has 0 problems in its mode, and each reference design has 0 audit errors. Three templates
  show audit errors that are their bases' findings, an audit fault Revision 5 fixes. The other 10
  templates are being entered.
  - Each design's record: `scratch/review-1118/phase4/<design>.yaml`.
  - Readings made on the scan wait for blind round 7, whose questions are being written.
  - The format gaps found go to Revision 5, or are listed for Revision 6 where none blocks a design.
- **The owner's question list:** 142 questions. The newest, oq-142, asks about La Borne's two
  chimneys under the owner's ¼-width rule.
- **A misquote corrected:** `kit-stacking-space.md` quoted a paraphrase of p.74 as printed.
- **Next:** see "Wind-down" below.

**Wind-down, 2026-11-24.** The owner: finish Revision 5, let the agents work one more hour, then write
everything down cleanly.

- **Cost.** About 45 agents ran in 17 hours, up to 20 at once, and used 78 % of the owner's weekly
  budget. What remains runs lean, a few agents at a time, each step's cost said before it starts.
- **Disk.** Drive C: filled to 0 MB partway through. Writes failed and every agent was paused.
  - Cleanup: 19 old agent worktrees were removed after an audit by script (no changes, no untracked
    files; branches kept; their `scratch/` copied to `scratch/worktree-scratch/`). About 2 GB was free
    after.
  - Five agents lost their working context on resume. Their files were rebuilt from the reports
    they had sent, each file's header saying so.
  - Lost for good: one reviewer's 22 minor findings (slot c3a, B). Two reviewers' first passes were
    redone in full (c4a A; p1 A, whose first-pass findings are kept in `c-p1-A-prepause.yaml`).
- **Where the work is:**
  - **The designs:** branch `worktree-agent-ac5260f17a5e2573c` at 6a2c1d2, all 85 designs (Phase 4's
    69 committed) and their ledgers.
  - **Revision 5:** its own branch (see below).
  - **The record:** here, `docs/reviews/2026-11-18-designs/`:
    - `phase4/`: each design's entry record;
    - `phase5/`: the briefs, the slots, every reviewer's findings, the adjudications;
    - `blind-round-7/`: the questions, the key, the leak audit, the readers' answers;
    - `phase3/brief-integration-r5.md`: the integration's brief.
- **Phase 5, round 1.**
  - **Reviews:** 11 of the 13 slots were read by two blind reviewers, from the book alone. p2 and p3
    (the other ten prototypes) were not started.
  - **Adjudications:** 4 of 13 are done: c1a, c1b, c1c and c2a, 18 designs. 212 merged findings:
    4 critical, 118 major, 81 minor, 9 refuted. The four criticals:
    - Kyoto's missing inlet flues from the dogi and outlet flues to the chimney;
    - Conrad's exit: the plan's 12" station sits on the back line, so no neck inside the chamber;
    - La Borne's side walls, drawn 3–5½ ft thick, not p.41's 9 in;
    - the fast-fire's chamber, 36 in inside (Fig 5-37's 45" foundation less two 4½ in walls), not
      27 in, which is the door between the front piers. The kilns that follow or borrow it inherit
      the change.
  - **What the findings share** (for the fix pass):
    - readings taken while their question is open;
    - rules applied where their condition isn't met (p.41, p.172, p.296, p.26, p.140);
    - points taken inside printed ranges, and bounds taken as values;
    - the owner's status on words the owner didn't say: Tobe's 13½ in; Bowen's 36 in door and 2½ in
      courses; the DIY kiln's recipe and arch layers;
    - printed facts missing;
    - followers inheriting values printed only for their base;
    - templates leaving the end target and other not-given parts out of their inputs.
- **Revision 5 is finished** (branch `worktree-agent-a6dd316baaa4898e3`, last commit a0ff2b3, not yet
  merged into the design branch).
  - **Built:**
    - R5-1 to R5-8, all of R5-7's minors included;
    - the `follows`, borrowing, audit, readings-with-none-taken and open-band items Phase 4 raised;
    - the Resolver's fix for faces applied twice (La Borne's width now reads 8.5–10 ft everywhere);
    - the site's coal and butane prices;
    - angles divided by a number;
    - `front_is` readings;
    - one level for two springings on a banded datum;
    - run notes about any part;
    - pattern extents on roofs' crowns and flanks and on door brickings.
  - **Results:** all 16 prototypes have 0 problems and 0 audit errors. 976 design tests (975 pass, 1
    skipped); ruff, pyright and lint-imports are clean.
  - **Engine tests:** about 40 v1 and v2 engine tests fail. They are untouched by this revision and
    left to Phase 7.
  - **Left open, each with its reason in ADR 0018's Revision 5 "Left open":**
    - a chimney section's extent and own source;
    - Kähler's floor exits (do they run under the walls?);
    - a mirror of a derived distance;
    - a pit or ditch part;
    - a ledger row listing part faces;
    - p.142's "fill the grate half full";
    - the Revision 6 list.
- **Blind round 7:** 31 questions, 23 rewritten by the leak audit. Both readers answered all 31 (reader
  A's first 14 rebuilt from its report; reader B redid two lost to the pause). Ready for its
  adjudicator (`blind-round-7/brief-round.md` §3).
- **Owner's question list:** oq-142 was rewritten. The review's 2026-11-18 extension of the owner's
  chimney rule to parts shown but not scalable was never asked of the owner; La Borne, Falcone, the
  Kannofen, Phoenix NH and the anagama's flue rest on it. The adjudications add their own questions;
  Phase 6 gathers them.
- **Resume, in order, after the budget resets.** Rough cost: each agent about 0.5 M tokens.
  1. (Revision 5 is finished; the integration in step 5 merges it.)
  2. The 7 remaining adjudications: c2b, c2c, c3a, c3b, c4a, c4b and p1. One agent takes two or three
     slots in turn (3 agents).
  3. Blind round 7's adjudication (1).
  4. p2 and p3: one reviewer each, then one adjudicator (3).
  5. The integration, step 1 (`phase3/brief-integration-r5.md`): merge Revision 5, the tests, the
     problem list (1).
  6. The fix pass: every confirmed finding, Revision 5's true faults, blind round 7's outcomes and the
     owner's chimney rule, by kiln group (4, two at a time).
  7. The verification adversary on Revision 5 (1).
  8. A targeted second round of Phase 5 on the changed values (2).
  9. Phase 6: the owner's copy (1).

  About 17 agents in all, roughly 9 M tokens.

**State at the wind-down, 2026-11-28** (the owner's tokens nearly out):
- **Done:** steps 2–6 of the resume list. All 13 Phase 5 slots and blind round 7 are adjudicated;
  the third readings are rechecked; Revision 5 is integrated; the fix pass brought all 51 reference
  designs to pass Revision 5's checks and the audit (design branch, merged through fe1aca4, then
  the gas inputs, Bowen's three firebox options and the review's fixes to about 3757286). The
  owner's answers: `record/owner-answers-2026-11-27.yaml`. The fix pass's reports, its review and
  step 7's adversary: `docs/reviews/2026-11-18-designs/fix-pass/`.
- **Step 7 (adversary on Revision 5): not ready, 2 major, 8 minor** (`fix-pass/adversary-r5.yaml`),
  all gaps in the checks, not the designs (about 110 sampled values agree with the book). An agent
  was fixing them on the design branch when the run stopped. Its progress is in
  `scratch/review-1118/adv-r5/fixes.yaml` and the branch's commits.
- **Next, in order (updated 2026-11-29):**
  1. **Step 7 check fixes (`r5a-1..10`) — DONE** on `worktree-agent-ac5260f17a5e2573c`:
     `r5a-1`/`r5a-8` (`40cffa2`), `r5a-2` (`3c35654`), `r5a-6` (`c733c43`, all 10 pages for the 7
     previously un-reread kilns verified verbatim on `kiln-reference.pdf`), `r5a-7` (`b2ad3a7`),
     `r5a-3` (`dffb874`), `r5a-4` (`631462c`), `r5a-10` (`64c0e28`), `r5a-9` (`4fb3746`), lint/test
     cleanup (`8e39ce5`), and `r5a-5` (`8b49aad`: `not_given.says` required on reference designs,
     486 missing reasons + 27 bare kind-echoes populated, Kato Fig 5-4 `x_centre`/`mouth-left.x`/
     `pit-left.x` scaled against the 7 ft plan, `LEDGER_TALLY` `12 590`).
     Verified in the worktree: `ruff check` & `ruff format --check` clean, `pyright` `0` errors,
     `lint-imports` `2 kept / 0 broken`, `sweep.py` `52` refs / `0` faults / `0 not_given_no_says`,
     and `pytest core/tests/test_design2.py` `1075 passed, 1 skipped`.
  2. **2026-11-29 owner answers — DONE** (`docs/reviews/2026-11-18-designs/record/owner-answers-2026-11-29.yaml`,
     applied on `worktree-agent-ac5260f17a5e2573c` in `1470e03`):
     - `meaders-cheever`: restored `p.112` `Fig. 4-89` (`5' × 12'`, `48"` crown, `22–26 in` springline, `30"`
       T-post, rubble walls, `FLUE HOLES 5" X 9" TOTAL 6`, `9" × 5'` chimney top) while keeping `p.113` `Fig. 4-89`
       on Hart Square and all post-`6a2c1d2` R5-1/R5-3/R5-4/r5a fixes.
     - `fast-fire` & `fast-fire-anderson`: `upper-exit` set to `13.5 × 7.5 in` rectangle (`owner`); `p.77` `Fig. 3-8`
       kept in `not_modelled` beside the actual `13½" × 40½"` measurements; closed `upper-exit-label` and `p77-fireboxes`.
     - `phoenix-nh` & `phoenix-wright`: `chimney.height#image` (`1.5–1.9×` chamber height from `p.147` Figs 5-67 to
       5-69) taken on both (`conflicts.yaml` `oq-53` settled); `phoenix-nh` chimney section estimated (`18–24 in × 4–6 in`)
       from Salzer photos and draft set to `down`.
     - `kato-coal`: scaled channel width (`~8 in`), `45.5 sq ft` floor area, `660 sq in` grate area, and
       `over-inner-end` (`30–38 in`) arched firebox crown taken.
     - `singh-coal`: `34–36 in` grate level on printed scales, `6 × 6 in` floor exit holes from `Fig. 5-10`, and
       `firing.run_notes.bricking-sweep` (5% increments) added.
     - Olsen kits (`16/24/50/100`): cube stacking (`depth = width`) taken across all depth readings, keeping
       `variant:module` and updating `springline.source` ledger rows (`LEDGER_TALLY` `12 594` across `85` ledgers).
     Verified in `1470e03`: `ruff check`, `ruff format --check`, `pyright`, `lint-imports` clean; `sweep.py`
     `52` refs / `0` faults; `pytest core/tests/test_design2.py` `1075 passed, 1 skipped` (and
     `test_r3_every_ledger_in_the_record_reads_in_full` re-run after docstring wrap).
  3. **Clean consolidation (`2026-11-29`, `design2-consolidation`):** consolidated `design2/`, all
     **52 verified reference designs** (`examples/design2/`), ADR 0018, `model.py` measurement
     additions, and owner answers/questions/book-disagreements onto `design2-consolidation` off
     `main`; intermediate review/ledger logs stay on `worktree-agent-ac5260f17a5e2573c` /
     `kitade-rows`, `core/tests/test_design2.py` is self-contained against `examples/design2/`,
     and [the main plan](02-plan.md#L288-L315) records the direct `design2` → `v2` engine
     continuation plan.
  4. Step 8 (optional): a targeted second round of Phase 5 on the changed values if revisiting open
     items.
  5. Phase 6: remaining owner questions and user/template fault cleanup.
- **Open for the owner:** Remaining items not yet asked or awaiting source lookup (e.g. Studio Potter Phoenix
  article, Kato gutter dimension / connection damper / side wall `30"`, Singh stoke-band / chamber-wall / vents /
  385 cu ft volume space / shovel mass, fast-fire cone-holes / grades / front-clearance, Olsen kit burner/spacing/grade).
- **Nothing pushed.** The design branch is `worktree-agent-ac5260f17a5e2573c`; the record is on
  `kitade-rows`.

**Progress on 2026-11-23** (lean, one or two agents at a time):
- **Revision 3,** on branch `worktree-agent-ac5260f17a5e2573c`, not merged.
  - Built: A1 to A3 in part, with their checks off for the prototypes until Part C; the copies' renaming; paths that resolve; A4 (`follows`, copies resting on their own source); A5 (`solve`, `input`, `accepts`); A6 (end targets; the owner's rule: v1 gets the hottest); A8 (`confirm: pending`); constant bands; `varies`; chimney flues; A10; B0.1, B0.5, B0.6 and B0.9 in part.
  - Still to do: the remaining critical gaps (running), logs and firings, fuel specs, mixes, door rings, plan outlines, the rest of B0 and B1, A9, A11, and readings with none taken.
- **Blind round 3:** `docs/reviews/2026-11-18-designs/record/blind-round-3.yaml`. It settled 8 of the pending readings and corrected Bidai's 18" and 73 in.
- **The fact ledgers of all 15 prototype kilns** pass their checks. Hollyweird's prototype column isn't filled yet. The summaries with corrections are `phase3/ledger-p2b.yaml`, `ledger-p3b.yaml` and `ledger-p12c.yaml`. The p1 and p3 kilns from before the stop have their matches in their TSVs.

## Scale

About six readers in Phase 1 and six adversaries in Phase 2; one or two format designers and two
or three adversaries in Phase 3; six to eight enterers in Phase 4; two reviewers per kiln group
and an adjudicator in Phase 5. Each phase's records are on disk, and each phase ends with a
scripted audit.
