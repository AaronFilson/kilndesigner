# Design 3 Cutover & Old Model Cleanup Status (2026-12-16)

Summary of **Phases 1–4** ([ADR 0020](../adr/0020-retire-design2-procedural-models.md)) after all 52/52 built reference kilns (57 total `schema: 3` models across 19 kinds) merged into `main` and legacy procedural previews were retired.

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

## Completed in Phases 2–4

- **Phase 2 (`schema: 3` user design & synthesis cutover):**
  - Added `to_spec.py` and `updraft-car` synthesis coverage so user designs translate cleanly onto `schema: 3` OpenCascade assemblies.
  - Migrated all five web pages (`NewDesign.tsx`, `DesignPage.tsx`, `ComparePage.tsx`, `SharePage.tsx`, `ReferenceBrowser.tsx`) onto `useV2ResolvedCad` (`Brick CAD 3D` and `CAD Sheet` / `Blueprint Sheet`), with zero calls to `POST /api/v2/geometry`.
  - Updated `web/e2e/designs.spec.ts` to use `examples/archive/design2/fast-fire.yaml` and verify `schema: 3` CAD views.
- **Phase 3 (Procedural preview & FDS retirement):**
  - Moved `core/src/kilndesigner/v2/geometry.py` to internal `core/src/kilndesigner/v2/envelope.py`.
  - Removed `POST /api/v2/geometry` from OpenAPI and `@kilndesigner/api-client`, removed `fetchV2Geometry` / `useV2Geometry` from `web/src/api.ts`, and exported `V2ResolvedCadResponse` / `V2ResolvedMeshResponse` directly from `web/src/api.ts`.
  - Deleted `web/src/components/KilnDrawing2D.tsx`, `web/src/geometryTypes.ts`, and `buildKilnMesh` (plus procedural preview helpers) from `web/src/mesh3d.ts`, retaining `buildResolvedCadMesh`, `orbitCameraMatrix`, and `projectMeshToSvgFaces` for `KilnViewer3D`.
  - Retired `scripts/modeling/fds.py` and `scripts/modeling/fds-image/`.
- **Phase 4 (`design2` corpus archival):**
  - Archived `examples/design2/` to `examples/archive/design2/`.
  - Updated `web/` tests, mocks, and comments to remove all remaining references to `examples/design2/`, `KilnDrawing2D`, `geometryTypes`, `buildKilnMesh`, and `/api/v2/geometry`.
