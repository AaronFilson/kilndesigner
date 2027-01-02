# 20. Phased retirement of legacy procedural `design2` / `v2` geometry and archival corpus

- **Status:** accepted
- **Date:** 2026-12-16

## Context

With [ADR 0019](0019-design3-format.md), all **52** built reference kilns in `examples/design2/` and **5** worked user/manufacturer/reference variants (**57** `schema: 3` models across 19 kinds) now build brick-by-brick OpenCascade B-rep solids (`kilndesigner.resolved`), pass automated geometric overlap, enclosure-leak, masonry-connectivity, and sheet-clash verification (`scripts/modeling/verify_pack.py`), and expose live 3D meshes and orthographic SVG sheets across FastAPI, React (`/reference`), and MCP.

However, the repository still carries legacy procedural geometry and `schema: 2` / `design2` artifacts that were introduced earlier in Engine v2:

1. **Duplicate geometry engines:** Parametric 2.5D summary extrusions in `core/src/kilndesigner/v2/geometry.py`, paired with procedural SVG/WebGL builders `web/src/components/KilnDrawing2D.tsx` and `web/src/mesh3d.ts` (`buildKilnMesh`), remain alongside OpenCascade B-rep solids (`kilndesigner.resolved`).
2. **Legacy `/reference` toggles:** For the 52 linked reference kilns, showing procedural `2D` and `3D` buttons next to `Brick CAD 3D` and `CAD Sheet` misleads users with unverified extrusions when complete brick-by-brick models already exist.
3. **Interactive user workflows & benchmarks still rely on `design2` / `v2`:** `test-design2`, `v2-*` physics/statics suites, `test-surfaces` (`/api/v2/catalog`, `/designs/*`, `/compare`, `/share`, `/designs/new` wizard and visual form editor), `scripts/cloud_run_smoke.py`, and `core/tests/resolved/test_modeling_tools.py` (`fds.py`) remain coupled to `examples/design2/`, `kilndesigner.design2`, `v2/geometry.py`, and `KilnDrawing2D.tsx`.

Note on `web/src/mesh3d.ts`: Only procedural `buildKilnMesh` is legacy; `buildResolvedCadMesh`, `orbitCameraMatrix`, and `projectMeshToSvgFaces` power the `schema: 3` OpenCascade `KilnViewer3D` canvas and WebGL/SVG fallback and **must be retained** when procedural extrusions are removed.

## Decision

Retire the legacy procedural models and `design2` / `v2` corpus incrementally across four verified phases, without breaking CI gates or deleting shared runtime dependencies prematurely.

### Phase 1 — Unify `/reference`, verify all 57 `schema: 3` packs, and freeze legacy procedural previews (Done, 2026-12-16)
- Refresh and audit all 57 `examples/resolved/*.yaml` verification packs (`verify_pack.py`) with 6-view proof sheets (`proof-6views.png`) and resolve stale metadata (`olsen-fast-fire.yaml`, `prewarm_resolved.py`, modeling docs).
- Purge temporary local build artifacts (`out/_ref_w*`, `out/olsen-50-updraft`).
- Lock `/reference` (`web/src/pages/ReferenceBrowser.tsx`) onto `Brick CAD 3D` + `CAD Sheet` whenever a catalog item links to `RESOLVED_TO_DESIGN2` (skipping `POST /api/v2/geometry` and hiding procedural `2D`/`3D` toggles), while adding search and kind filtering for all 57 `schema: 3` models.
- Keep `examples/design2/*.yaml` read-only and keep `KilnDrawing2D.tsx` / `v2/geometry.py` strictly for unmapped user templates and saved `/designs/*` workflows.

### Phase 2 — User design & synthesis cutover onto `schema: 3` (Done, 2026-12-16)
- Extended `kilndesigner.resolved.synthesize.synthesize_resolved` and `kilndesigner.resolved.to_spec` (including `updraft-car` synthesis) so user archetypes resolve to brick-by-brick `schema: 3` OpenCascade assemblies.
- Migrated `/designs/new` (`NewDesign.tsx`), `/designs/$designId` (`DesignPage.tsx`), `/compare` (`ComparePage.tsx`), `/share` (`SharePage.tsx`), and `/reference` (`ReferenceBrowser.tsx`) onto `useV2ResolvedCad` (`Brick CAD 3D` + `CAD Sheet` / `Blueprint Sheet`), removing all calls to `POST /api/v2/geometry`.
- Updated `web/e2e/designs.spec.ts` to read `examples/archive/design2/fast-fire.yaml` and assert `schema: 3` Brick CAD workflows.

### Phase 3 — Remove `v2/geometry.py`, `KilnDrawing2D.tsx`, and `mesh3d.ts:buildKilnMesh` (Done, 2026-12-16)
- Removed `POST /api/v2/geometry` from the FastAPI routes and regenerated OpenAPI + `@kilndesigner/api-client`; removed `fetchV2Geometry` and `useV2Geometry` from `web/src/api.ts`.
- Moved `core/src/kilndesigner/v2/geometry.py` to internal `core/src/kilndesigner/v2/envelope.py`.
- Deleted `web/src/components/KilnDrawing2D.tsx`, `web/src/geometryTypes.ts`, and `buildKilnMesh` (plus procedural preview helpers) from `web/src/mesh3d.ts`, retaining `buildResolvedCadMesh`, `orbitCameraMatrix`, and `projectMeshToSvgFaces` for `KilnViewer3D`.
- Exported `V2ResolvedCadResponse` and `V2ResolvedMeshResponse` directly from `web/src/api.ts`.
- Retired historical NIST FDS helper `scripts/modeling/fds.py` and `scripts/modeling/fds-image/`.

### Phase 4 — Final `design2` archival / corpus cleanup (Done, 2026-12-16)
- Archived `examples/design2/` to `examples/archive/design2/`.
- Added `kilndesigner.resolved.to_spec` to bridge `schema: 3` resolved models directly to `KilnSpec` for statics, heat, and benchmark pipelines.
- Updated `web/` references and E2E specs to point to `examples/archive/design2/`.

## Consequences

- Reference kiln browsing on `/reference` immediately eliminates contradictory procedural 2D/3D previews while preserving every active user design, benchmark, and CI contract.
- Subsequent cleanup work proceeds along explicit, testable seams with no big-bang breakage.
