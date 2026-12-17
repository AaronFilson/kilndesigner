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

### Phase 2 — User design & synthesis cutover onto `schema: 3`
- **Exit criteria:**
  1. `kilndesigner.resolved.synthesize.synthesize_resolved` supports all user kiln archetypes (including electric top/front loaders, car kilns, cross-draft, and hybrid kilns) with interactive sub-second parameter updates or cached solid builds.
  2. `/designs/new` (`KilnWizard`, `KilnFormEditor`, `KilnSynthesizer`), `/designs/$designId`, `/compare`, and `/share` persist and preview `schema: 3` CAD meshes and cut sheets directly without calling `POST /api/v2/geometry`.
  3. All E2E (`web/e2e/designs.spec.ts`) and smoke (`scripts/cloud_run_smoke.py`) assertions verify `schema: 3` user workflows.

### Phase 3 — Remove `v2/geometry.py`, `KilnDrawing2D.tsx`, and `mesh3d.ts:buildKilnMesh`
- **Exit criteria:**
  1. Zero callers of `POST /api/v2/geometry` or `geometry_preview_from_spec` remain in `web/`, `cli/`, `mcp-server/`, or `api/` (OpenAPI client regenerated).
  2. Delete `core/src/kilndesigner/v2/geometry.py`, `web/src/components/KilnDrawing2D.tsx`, `web/src/geometryTypes.ts`, and `buildKilnMesh` inside `web/src/mesh3d.ts`, retaining `buildResolvedCadMesh`, `orbitCameraMatrix`, and `projectMeshToSvgFaces` for `KilnViewer3D`.
  3. Retire historical NIST FDS helper `scripts/modeling/fds.py` and `scripts/modeling/fds-image/` once its unit tests in `test_modeling_tools.py` are archived/removed.

### Phase 4 — Final `design2` archival / corpus cleanup
- **Exit criteria:**
  1. `v2` statics and transient thermal solvers (`v2/statics/`, `v2/heat/`, `v2/benchmarks.py`) read `KilnSpec` derived directly from `schema: 3` models (`kilndesigner.resolved`) or standalone minimal fixture specs rather than requiring the 85-file `examples/design2/` YAML corpus.
  2. Remove or archive `examples/design2/*.yaml` and `kilndesigner.design2` (`test-design2` CI shard retired) alongside updating `core/tests/v2/test_reference_basis_audit.py` and `scripts/sweep_v2_adapters.py` to run on `examples/resolved/`.

## Consequences

- Reference kiln browsing on `/reference` immediately eliminates contradictory procedural 2D/3D previews while preserving every active user design, benchmark, and CI contract.
- Subsequent cleanup work proceeds along explicit, testable seams with no big-bang breakage.
