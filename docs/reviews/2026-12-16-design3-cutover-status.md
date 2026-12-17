# Design 3 Cutover & Old Model Cleanup Status (2026-12-16)

Summary of **Phase 1** ([ADR 0020](../adr/0020-retire-design2-procedural-models.md)) after all 52/52 built reference kilns (57 total `schema: 3` models across 19 kinds) merged into `main`.

---

## Completed in Phase 1

1. **Stale local artifact cleanup (`out/`):**
   - Purged temporary wave scratch directories (`out/_ref_w1` through `out/_ref_w5`) and obsolete alias build `out/olsen-50-updraft`.
2. **All 57 `schema: 3` CAD verification packs refreshed & audited (`scripts/modeling/verify_pack.py`):**
   - Built and verified the two previously unverified early models (`olsen-fast-fire`, `skutt-km-1227-3`), the 7 pre-brick/stale summary packs (`meaders-cheever`, `olsen-kit-16`, `olsen-kit-100`, `updraft-test-1..4`), and the 14 older packs missing `proof-6views.png`.
   - Every `examples/resolved/*.yaml` kiln now carries an up-to-date `verify/summary.md`, orthographic `sheet.png`, and `proof-6views.png` with `0` overlaps, `0` unintended enclosure leaks, connected masonry cores, and `0` sheet label clashes.
3. **Metadata, pre-warm ordering, and doc sync:**
   - Removed the stale `unmodeled:` steel-frame claim from `examples/resolved/olsen-fast-fire.yaml` (`fast_fire.py` already models the angle-iron frame).
   - Updated `HEAVY_FIRST` in `scripts/prewarm_resolved.py` to prioritize all `>1,500`-part models (`kaneko-car` through `meaders-groundhog`) during Docker/Cloud Run builds.
   - Updated stale status notes in `docs/modeling/process.md` and `docs/planning/12-11-26-faster-kilns.md`.
4. **`/reference` Web UI unified on Brick-by-Brick CAD (`web/src/pages/ReferenceBrowser.tsx`):**
   - Linked reference kilns render **only** `Brick CAD 3D` and `CAD Sheet` (plus variant selectors when multiple CAD IDs link to one catalog entry), suppressing procedural `2D`/`3D` toggles and skipping `POST /api/v2/geometry` fetches.
   - Added search and `kind` filter controls to `ResolvedCadPanel` (`Brick-by-Brick CAD (schema: 3)`) for browsing all 57 resolved models.

---

## Remaining Phased Cutover Backlog (Phases 2–4)

Per [ADR 0020](../adr/0020-retire-design2-procedural-models.md), the files below remain intentionally active in CI until Phases 2–4 complete:

- **Phase 2 (`schema: 3` user design & synthesis cutover):** Expand `kilndesigner.resolved.synthesize.synthesize_resolved` to cover all user wizard/editor presets, then migrate `/designs/new`, `/designs/$designId`, `/compare`, `/share`, and `scripts/cloud_run_smoke.py` off `POST /api/v2/geometry`.
- **Phase 3 (Procedural preview & FDS retirement):** Delete `core/src/kilndesigner/v2/geometry.py`, `web/src/components/KilnDrawing2D.tsx`, `web/src/geometryTypes.ts`, `buildKilnMesh` inside `web/src/mesh3d.ts` (retaining `buildResolvedCadMesh`, `orbitCameraMatrix`, and `projectMeshToSvgFaces` for `KilnViewer3D`), and legacy `scripts/modeling/fds.py` + `scripts/modeling/fds-image/`.
- **Phase 4 (`design2` corpus archival/removal):** Adapt `v2/statics/` & `v2/heat/` benchmark harnesses (`core/tests/v2/test_reference_basis_audit.py`, `scripts/sweep_v2_adapters.py`) onto `schema: 3`-derived `KilnSpec`s and retire `examples/design2/*.yaml` + `kilndesigner.design2`.
