# 19. Design 3: unified schema: 3 evolved in place with a scan-to-CAD pipeline

- **Status:** accepted
- **Date:** 2026-12-15

## Context

Retrospective analysis of the Kyoto Bidai and Kawaii climbing-kiln modeling runs revealed structural faults in keeping `examples/design2/` (`schema: 2`) separate from `kilndesigner.resolved` (`schema: 3`):

1. **Inverted coordinate frames & handedness slips:** `design2` uses `+x` along draft and `+y` left, whereas all `resolved` CAD models use `x` across width (`-x` left, `+x` right) and `+y` along draft. Every manual transcription required a mental 90° rotation and sign flip, contributing to left/right door and spyhole errors.
2. **Schema gaps & silent `not_modelled` graveyards:** `design2` could not represent key climbing-kiln features (`side_drops` transverse vault crowning, slab lintel vs. arched doorway heads, bilateral opposite openings on `[left, right]`, brick-course doorway heights), and observations like `Fig. 4-36`'s opposite dashed doorways (`bidai#182`) and `Fig. 4-41`'s upper side-wall spyhole (`bidai#339`) were parked in `not_modelled` without surfacing to CAD modeling or open questions.
3. **Lossy ingestion & slow / manual visual verification:** `scripts/modeling/ingest.py` dropped `datums`, `answers`, `sources`, `face`, `x`/`y`/`z` coordinates, and `not_modelled`, while truncating `questions`. Meanwhile, unindexed $O(N^2)$ `solid.overlaps()` / `solid.pieces()` loops (~9 minutes on Kawaii's 3,382 parts), unrun `figfit` overlays, and disconnected photo checks meant defects reached human review before automated comparison caught them.

## Decision

Evolve `schema: 3` (`kilndesigner.resolved` + `examples/resolved/*.yaml`) **in place** into **Design 3**, freeze `examples/design2/` as a read-only archival corpus, and standardize a 3-command scan-to-finished pipeline.

### 1. Canonical CAD Coordinate Frame
All Design 3 geometry and records share one right-handed coordinate frame:
- **`x` across width:** `-x` left, `+x` right (standing at the firebox front looking toward the chimney).
- **`y` along draft:** `0` at the outer front brick face, increasing (`+y`) toward the rear/chimney.
- **`z` up (plumb):** `0` at the foundation/ash-pit base.

### 2. Structured Provenance in `kilndesigner.resolved.model`
Without breaking existing `schema: 3` files, `Resolved` and `Value` gain typed Design 3 provenance:
- **`Value`:** keeps compact `{value, source | choice}` and adds optional `band: [lo, hi]`, `courses: int`, `question: str`, and `status: printed | scaled | photo | owner | rule | choice`.
- **`figures:` (`FigureSpec`):** records every plate's `title`, `page`, optional `pdf`/`pdf_page`/`crop`, typed `kind` (`ortho-plan`, `ortho-section`, `ortho-elev`, `photo-finished`, `photo-in-progress`, `photo-interior`, `schematic`), `camera_side`, `state` (`finished`, `in-progress`, `interior`, `schematic`), and optional `anchors` / `readings` file paths. Explicitly separating `in-progress` photos (e.g., `Figs. 4-42, 4-43`) from `finished` views prevents modeling temporary construction states as completed geometry.
- **`questions:` (`QuestionSpec`):** stores structured open/resolved questions linked from `Value.question`.
- **`unmodeled:` (`UnmodeledItem`):** replaces silent omissions with an audited checklist (`fact`, `source`, `disposition: question | defer | out-of-scope`, `why`) surfaced in engineering reports and API/MCP payloads.

### 3. Three-Command Scan-to-Finished Pipeline
1. **`scripts/modeling/scan_pack.py <kiln_id>`:** Uses `docs/research/scan-index.yaml` to isolate and render 520 dpi crops + ruled pixel grids, performs lossless mining of frozen `design2` records (surfacing `datums`, `answers`, `not_modelled` triage, full `questions`, Design 2 → Design 3 axis translation, and handedness contradictions), and stubs `figures.yaml`.
2. **`scripts/modeling/probe.py <kiln.yaml> [solid]`:** Fast pre-flight checking arithmetic sums, sweep-and-prune `overlaps()`, `pieces()`, and structural-core connectivity (`without overcoat/fill/bank/hillside`) in seconds.
3. **`scripts/modeling/verify_pack.py <kiln.yaml>`:** Runs `overlaps`, full + structural connectivity, text-vs-text + text-vs-hatch sheet clash checks (`label_clashes` & `geometry_label_clashes`), `figfit` overlays, `photo` brick-ruler checks, and camera-matched `beside.py` contact sheets (`[book photo | CAD brickwork | CAD finished]`).

### 4. Migration Policy
- `examples/design2/` is frozen (no edits) as archival history while existing `v2` fallback benchmarks continue running on it.
- Existing `examples/resolved/*.yaml` files evolve in place as Design 3, starting with `bidai` and `kawaii`, followed by proving the accelerated workflow on new climbing kilns (`fujiwara-bizen`, etc.) before back-converting earlier monolithic `schema: 3` models.

## Consequences
- Zero breaking changes for API (`/api/v2/resolved/*`), Web (`/reference`), MCP, Docker pre-warm (`scripts/prewarm_resolved.py`), or `import-linter` contracts (`kilndesigner.resolved` stays isolated inside `core/src/kilndesigner/resolved/`).
- Every newly modeled or updated kiln produces machine-verified geometric, textual clash, and visual-overlay proof before human review.
