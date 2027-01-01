# Review Remediation & Imperial Designer Plan

_Drafted 2026-12-22 after auditing all 17 review findings against ADRs 0001–0020, `import-linter`
contracts, the 3,008-test Python suite, and the 145-test Vitest suite._

## Executive Summary & Validation Audit

All 17 findings from the repository review held up on code inspection and are scoped below into four
PR-sized engineering tracks. **Finding #17 (Documentation & Quickstart Drift, plus the obsolete v1
Python snippet in `core/README.md`) is already fixed** alongside this plan.

### Key Architectural Guardrails Discovered During Validation

1. **ADR 0018 / `import-linter` Contract 2 (`pyproject.toml:144-166`):**
   `kilndesigner.design2` is strictly forbidden from importing `kilndesigner.v2` or
   `kilndesigner.data`. Therefore, `studio_recipes()` **must not** be imported into
   `design2/design.py`. Instead:
   - Inserting a studio castable preset from the Library Drawer or Visual Form Editor materializes a
     self-contained `CastableMix` entry directly into top-level `design.mixes` (keeping every
     `design2` YAML file self-contained per ADR 0018).
   - `v2/statics/from_spec.py`, `v2/bom.py` (`_resolve_modeled_mix` and `_match_ingredients`), and
     `v2/check_sheets.py` gain `studio_recipes()` lookup parity alongside `v2/heat/from_spec.py`.
2. **Hosted Privacy Guardrail on Share Links:**
   `GET /api/designs/<id>` must remain owner-scoped when `KILNDESIGNER_AUTH_REQUIRED=true` (never
   expose private user designs anonymously by UUID). `buildSharePath` must emit
   `/share?s=<token>` (`ShareSnapshotPage`), compressing larger payloads with deflate-raw
   (`s=z.<base64url>`) while staying within safe URL limits, plus backward-compatible `?snapshot=`
   hydration on `/designs/new`.
3. **OpenAPI Regeneration Discipline:**
   Any schema change in `api/src/kilndesigner_api/schemas.py` (such as extending `V2BuilderDraft` in
   Track 1) requires running `uv run kilndesigner-openapi packages/api-client/openapi.json` and
   `npm run generate` so `api/tests/test_openapi.py` and the TypeScript client stay in sync.
4. **Vitest Backwards Compatibility for Default Units:**
   Keep `DEFAULT_UNITS = "metric"` when `localStorage` is unset in `web/src/units.ts` so existing
   Vitest tests continue passing without fixture churn, while exposing an explicit inline
   **`in` | `ft` | `m`** unit switcher across `KilnWizard`, `KilnFormEditor`, and
   `KilnSynthesizer`.

### Status of All 17 Findings

| # | Area | Severity | Track | Status |
|---|---|---|---|---|
| 1 | `resolve_spec` clobbers `layer.mix` with fallback `library` | High | Track 1.1 | **Done** |
| 2 | `BuilderDraft` / `yaml_from_draft` strips `layer.mix`, `construction`, and `mixes` | High | Track 1.2 | **Done** |
| 3 | Broken "Copy share link" (`buildSharePath` -> owner-only `/designs/<id>` or ignored `?snapshot=`) | High | Track 3.1 | **Done** |
| 4 | `studio_recipes()` lookup missing in `statics`, `bom`, and Library/MCP (ADR 0018 compliant fix) | Medium | Track 1.1 / 1.3 | **Done** |
| 5 | `web/nginx.conf` overwrites `X-Forwarded-Proto` & uses 60s default timeout | High | Track 4.4 | **Done** |
| 6 | Stale `V2_ENGINE_VERSION = "2.0.0"` + heavy `refresh_build_keys` cold-start ORM load | Medium | Track 4.5 | **Done** |
| 7 | Orphaned `InlineRunner` jobs stuck in `queued`/`running` on Cloud Run restart | High | Track 4.5 | **Done** |
| 8 | Unbounded `_DETAIL_CACHE`/`_MESH_CACHE`/`_SVG_CACHE` + missing `tolerance_mm` in cache key | High | Track 4.3 | **Done** |
| 9 | Cloud Run Docker 57-model prewarm layer invalidated on every Python edit | Medium | Track 4.3 | **Done** |
| 10 | `AuthRateLimiter` trusts spoofable leftmost `X-Forwarded-For` & never evicts keys / expired sessions | High | Track 4.6 | **Done** |
| 11 | Missed PR #51 castable surface integrations (`service_limit_sheet`, `burnout_exotherm_sheet`, `DryoutSchedule`, MCP) | Medium | Track 1.3 | **Done** |
| 12 | `resolve` parity across UI/CLI/MCP & `report.sensitivity` gated on `resolve=True` | Medium | Track 3.2 | **Done** |
| 13 | `resolved/from_spec.py` CAD bridge fidelity (`120 V`/`208 V`, test-kiln floor, `snapping_notes`) | Medium | Track 3.3 | **Done** |
| 14 | Undebounced `useV2ResolvedCad` on `NewDesign.tsx` & missing `AbortSignal` in `web/src/api.ts` | Medium | Track 4.2 | **Done** |
| 15 | `KilnViewer3D.tsx` recompiles WebGL shaders and re-uploads GPU buffers every frame | High | Track 4.1 | **Done** |
| 16 | Hardcoded Metric designer inputs/plans, `V2BomView` priced qty / CSV safety, Vitest timeout & `jsdom` shim | High | Track 2 & Track 4.6 | **Done** |
| 17 | Broken `README.md` quickstart/ADR link, obsolete `core/README.md` v1 snippet, stale auth docs | Medium | **Done** | **Done** |

---

## Track 1 — Castable Physics, `BuilderDraft` Round-Trip & PR #51 Surface Integration

_Addresses Findings #1, #2, #4, and #11._

### 1.1 Preserve `layer.mix` in `resolve_spec` & Enforce `mix`-Before-Fallback Precedence
- `core/src/kilndesigner/v2/resolve.py` (`_resolve_layer`, lines 318–385):
  - Early-return `(layer, ())` when `layer.mix is not None` (mirroring `layer.library is not None`)
    so prose `layer.material` never injects `library="ifb-k26"` or `"clay-straw-earth-overcoat"`
    onto a castable mix layer.
- `core/src/kilndesigner/v2/heat/from_spec.py` (`_resolve_layer_material`, line 586),
  `core/src/kilndesigner/v2/statics/from_spec.py` (`_layer_density_and_limit`, line 405), and
  `core/src/kilndesigner/v2/bom.py` (`_estimate_lining_layer`, lines 335–336):
  - Check explicit `la.mix` **before** `la.library` when `la.mix is not None`, ensuring castable
    layers always evaluate `model_castable_mix` (`example-diy-castable-test-kiln.yaml`,
    `template-castable-test.yaml`).
- Add `studio_recipes()` fallback in `v2/statics/from_spec.py:414` and
  `v2/bom.py:_match_ingredients` (lines 260–289, converting `CastableRecipe.parts` into
  `MixIngredientSpec` items so `CastableItem` batch sheets are generated for preset recipes too).
- **ADR 0018 guardrail:** Do **not** import `kilndesigner.v2` or `kilndesigner.data` from
  `kilndesigner.design2`.

### 1.2 Full Castable Round-Trip in `BuilderDraft` & `KilnFormEditor`
- `core/src/kilndesigner/v2/builder.py`:
  - Extend `BuilderWallLayer` (line 78) with `mix: str | None = None` and
    `construction: str | None = None`.
  - Extend `BuilderDraft` (line 111) with `mixes: dict[str, dict[str, Any]] = field(default_factory=dict)`
    preserving top-level `design.mixes` across `draft_from_spec` / `yaml_from_draft`.
  - Update `_layer_dicts` (lines 599–626) to emit `"mix": la.mix` and
    `"construction": la.construction` (defaulting `"cast"` when `la.mix` is set) and omit
    `"library"` when `la.mix` is active.
- `api/src/kilndesigner_api/schemas.py` (`V2BuilderWallLayer`, `V2BuilderDraft`):
  - Add `mix`, `construction`, and `mixes` fields.
  - Regenerate OpenAPI & client:
    `uv run kilndesigner-openapi packages/api-client/openapi.json` and `npm run generate`.
- `web/src/components/KilnFormEditor.tsx`:
  - Allow each wall/floor/roof/door layer to switch between **Brick / Fiber Library** (`library`)
    and **Castable Mix** (`mix`), select from `draft.mixes` or materialize a `studio_recipes()`
    preset into `draft.mixes`, and edit/add custom ingredient mixes.

### 1.3 Surface ADR 0013 Castable Check Sheets, `DryoutSchedule` & Library/MCP Endpoints
- `core/src/kilndesigner/v2/check_sheets.py` (lines 198–242):
  - Inspect `la.mix` layers across `walls`, `floor`, `roof`, and `doors`, appending
    `service_limit_sheet(cm, hot_face_c=..., label=...)`, `burnout_exotherm_sheet(cm, thickness_m=..., label=...)`
    (when burnout fraction > 0), and `check_castable_layer` findings.
- `core/src/kilndesigner/v2/bom.py`, `core/src/kilndesigner/v2/plans.py`, and
  `web/src/components/V2BomView.tsx`:
  - Attach `dryout_schedule: DryoutSchedule` to `CastableItem` / `V2Bom` (segments, total hours, max
    thickness, hold rationale from `v2/castables.py`).
  - Render a printable **Castable Dryout & First-Fire Schedule** table in `plans.py` and
    `V2BomView.tsx`, and include castable batch + dryout rows in `buildBomCsv`.
- `api/src/kilndesigner_api/routes.py` (`GET /api/library`),
  `web/src/components/LibraryDrawer.tsx`, and
  `mcp-server/src/kilndesigner_mcp/tools.py` (`list_materials`):
  - Expose `ingredients` and `studio_recipes`, with one-click "Insert mix into YAML / Form" in
    `LibraryDrawer.tsx` that materializes the recipe into top-level `mixes:`.

### Track 1 Verification
- New tests asserting `design_spec(..., resolve=True)` on `example-diy-castable-test-kiln.yaml` and
  `template-castable-test.yaml` evaluates `CastableModel` (no silent `ifb-k26` substitution).
- Round-trip test asserting `yaml_from_draft(draft_from_spec(spec))` preserves `mixes`,
  `layer.mix`, and `construction: cast`.
- `uv run lint-imports` (`3/3` contracts kept), `uv run pytest api/tests/test_openapi.py`, and
  Vitest tests covering `KilnFormEditor` castable editing and `V2BomView` dryout table.

---

## Track 2 — Designer Inch / Foot (`in` / `ft`) Options & End-to-End Imperial Support

_Addresses the explicit user mandate for `in` / `ft` designer support plus Finding #16._

### 2.1 Unit State Architecture (`web/src/units.ts`)
- Extend `UnitsProvider` while keeping `DEFAULT_UNITS = "metric"` when `localStorage` is unset:
  - Keep `units: UnitSystem` (`"metric" | "imperial"`).
  - Add `lengthUnit: "m" | "in" | "ft"` (persisted under `kilndesigner.lengthUnit.v1`; defaults to
    `"m"` when `units === "metric"`, `"in"` when `units === "imperial"`; selecting `"in"` or `"ft"`
    sets `units = "imperial"`, selecting `"m"` sets `units = "metric"`).
- Add bidirectional conversion & formatting helpers:
  - Length: `mToLength`, `lengthToM` (`1 in = 0.0254 m`, `1 ft = 0.3048 m`), `lengthStep`
    (`"0.25"` for `in`, `"0.05"` for `ft`, `"0.01"` for `m`), `formatLength`.
  - Area: `m2ToArea`, `areaToM2` (`in²` when `in`, `ft²` when `ft`, `m²` when `m`).
  - Volume: `litersToFt3` / `ft3ToLiters` (`1 ft³ = 28.316846592 L`) and `m3ToFt3`.
  - Temperature & Ramp Rate: `cToF`, `fToC`, `cPerHrToFPerHr`, `fPerHrToCPerHr`
    (`Δ°F/hr = Δ°C/hr * 1.8`, no `+ 32` offset).
  - Pressure: `paToInWc`, `inWcToPa` (`1 in WC = 249.0889 Pa`) plus `kpaToPsf` / `psi`.
  - Power: `kW` for electric in both systems; `BTU/hr` alongside `kW` for fuel burners in
    Imperial (`1 W = 3.412141633 BTU/hr`).

### 2.2 Focus-Safe `<UnitNumberInput>` Component (`web/src/components/UnitNumberInput.tsx`)
- Avoids cursor jumping, floating-point drift (`4.499999`), and eating trailing decimals (`"4."`)
  when editing converted SI values (`0.1143 m <-> 4.5 in`).
- Retains a local draft string while focused, parses & commits SI to `BuilderDraft` on valid
  change/blur, and reformats only when `valueSI` changes externally or the user toggles
  `in` / `ft` / `m`.

### 2.3 Prominent Inline `in` | `ft` | `m` Switcher in Every Designer Entry Point
- **`web/src/components/KilnWizard.tsx`:**
  - Segmented **`in` | `ft` | `m`** (and **`°F` | `°C`**) toggle bar in Steps 1 & 2, synced with
    `UnitsProvider` and updating `draft.units` (`"us"` for `in`/`ft`, `"metric"` for `m`).
  - Convert internal width/depth/height, hot-face/backup thicknesses, target temp, and summary
    preview dimensions + ware volume (`ft³` + `L`).
- **`web/src/components/KilnFormEditor.tsx` (all 20+ numeric inputs across lines 433–1455):**
  - Sticky top-right segmented **`in` | `ft` | `m`** switcher in the Visual Form toolbar.
  - Route every dimension and engineering input through `<UnitNumberInput>`: chamber geometry &
    arch rise, wall/floor/roof/door layer thicknesses (optional `in` lock for brick/fiber
    thicknesses even when chamber dimensions are shown in `ft`), doors/flues, firebox & air areas
    (`in²`/`ft²`/`m²`), chimney height/size (`ft`/`in`/`m`), draft pressure (`in WC`/`Pa`),
    temperatures (`°F`/`°C`), heating rates (`°F/hr`/`°C/hr`), burner rating (`BTU/hr`/`W`), and
    electric power (`kW`/`W`).
- **`web/src/components/KilnSynthesizer.tsx` ("Design from Spec"):**
  - Add **`ft³` | `L`** ware volume mode and **`in` | `ft` | `m`** max outer width mode, and render
    synthesized dimensions, outer footprint, CAD volume (`ft³`/`m³`), and shell temp (`°F`/`°C`) in
    the active unit system.
- **`web/src/components/QuickEditBar.tsx` & `web/src/yamlQuickEdit.ts`:**
  - Honor `lengthUnit` (`in` / `ft` / `m`) when displaying and writing quick-edit YAML dimensions.

### 2.4 US-Unit YAML Serialization (`core/src/kilndesigner/v2/builder.py`)
- Currently `yaml_from_draft` (lines 604, 629–920) ignores `draft.units` and always writes `"m"` and
  `"degC"`.
- Add optional `length_unit: Literal["m", "in", "ft"] | None = None` on `BuilderDraft` (defaulting
  to `"in"` when `draft.units == "us"` and `"m"` when `draft.units == "metric"`).
- When `draft.units == "us"`:
  - Emit lengths in `"in"` (or `"ft"` when `length_unit == "ft"`, keeping lining thicknesses in
    `"in"`, e.g. `"4.5 in"`, `"2.5 in"`), areas in `"in**2"` / `"ft**2"`, temperatures in `"degF"`,
    pressures in accepted Pint units (`"in_H2O"` or `"Pa"`, verified against
    `design2/quantities.py`), and burner ratings in `"Btu/hr"` (`"kW"` for electric).
  - Verify round-trip tolerance: `draft_from_spec(from_design(parse_design(yaml_from_draft(d))))`
    within `< 1e-4 m` and `< 0.05 K`.

### 2.5 Printable Blueprint Plans, Secondary Views & BOM Clarity
- Thread `units: Literal["metric", "imperial"] = "metric"` through
  `core/src/kilndesigner/v2/plans.py` (`build_plan_svg`, `build_plan_html`),
  `api/src/kilndesigner_api/routes.py` (`/api/v2/plan/svg`, `/api/v2/plan/html`),
  `cli/src/kilndesigner_cli/v2.py` (`v2-plan --units metric|imperial`), and download links in
  `DesignPage.tsx` / `NewDesign.tsx` (matching `build_plan_dxf`).
- Complete Imperial conversions in `DesignPage.tsx:552` (`kg` -> `formatMass`),
  `ReferenceBrowser.tsx:182-189` (`m³` -> `ft³`), `V2ScheduleView.tsx` (`°C`, `°C/hr`, `mm`),
  `V2SheetChecksView.tsx`, and `V2HardwareView.tsx`.
- In `web/src/components/V2BomView.tsx`: add a visible **Priced Qty** column matching
  `pricing.ts` (`bricks_with_waste` / `mass_kg`), escape formula-injection prefixes (`=`, `+`, `-`,
  `@`, `\t`, `\r`) in `buildBomCsv`, and include castable rows in CSV export.

### Track 2 Verification
- Python tests for `yaml_from_draft` in `"metric"`, `"us"` (`"in"` & `"ft"`), Pint round-trip
  fidelity, and `plans.py` Imperial SVG/HTML blueprints.
- Vitest tests toggling `m -> in -> ft -> m` across `KilnWizard`, `KilnFormEditor`, and
  `KilnSynthesizer` verifying focus stability and zero SI drift.

---

## Track 3 — Share Links, `resolve` Parity & CAD Bridge Fidelity

_Addresses Findings #3, #12, and #13._

### 3.1 Fix "Copy share link" (`web/src/share.ts`, `SharePage.tsx`, `NewDesign.tsx`)
- Change `buildSharePath` (`web/src/share.ts:121-138`) to always return `/share?s=<token>` when the
  snapshot fits, using deflate-raw base64url compression (`z.<payload>`) via `CompressionStream` for
  larger specs, and return `null` with an explicit user-facing message when a document exceeds safe
  URL limits (never emit a dead owner-only `/designs/<id>` URL).
- Support reading `?snapshot=<token>` on `NewDesign.tsx` for backward compatibility.
- Update `ShareViewer` (`SharePage.tsx`) to honor `unitsHint`, add `Brick CAD 3D` and
  `Blueprint Sheet` tabs via `useV2ResolvedCad`, and add an **"Open in Editor"** action seeding
  `/designs/new?snapshot=...`.

### 3.2 Unconditional `report.sensitivity` & `resolve` Parity Across UI, CLI & MCP
- `core/src/kilndesigner/v2/report.py:1030-1034`: compute `_compute_choice_sensitivity` whenever
  transient firing ran (`if firing is not None:`), perturbing explicit spec thicknesses/inputs even
  when `resolve=False` (and including resolved choices when `res is not None`).
- `web/src/pages/DesignPage.tsx` & `SharePage.tsx`: add a single explicit **"Resolve missing fields
  (`resolve`)"** toggle (clearly badged when active) and pass that flag consistently to
  `useV2Design`, `useV2Geometry`, `useV2ResolvedCad`, `useV2Bom`, `useV2Bricks`, `useV2Hardware`,
  `useV2Engineering`, and plan download URLs.
- `cli/src/kilndesigner_cli/v2.py` (`v2-geometry`, `v2-bom`, `v2-bricks`, `v2-hardware`,
  `v2-engineering`, `v2-plan`) & `mcp-server/src/kilndesigner_mcp/tools.py`: add
  `--resolve / --no-resolve` (`resolve: bool = False`) parity.

### 3.3 `resolved/from_spec.py` CAD Bridge Fidelity & Honest `snapping_notes`
- `core/src/kilndesigner/resolved/from_spec.py`:
  - Support `120 V` (`110–130 V`), `208 V` (`200–215 V`), `240 V`, and `480 V` electric specs, and
    lower the power clamp floor from `6000 W` to `1200 W` so small `120 V` / test kilns preserve
    their true ratings in `schema: 3` CAD metadata.
  - Emit structured `snapping_notes` warnings (and display a banner above `Brick CAD 3D` /
    `Blueprint Sheet` in the UI) whenever the CAD bridge approximates unsupported geometry:
    multi-chamber kilns (previewing chamber 1 only), `is_car_kiln` undercarriage omission,
    monolithic `construction: cast` or `dome` roof approximation, and hybrid electric+fuel routing.

### Track 3 Verification
- Unit tests for `share.ts` (raw + compressed round-trip, oversized fallback returning `null`),
  `SharePage.tsx` rendering, `report.sensitivity` with `resolve=False`, CLI/MCP `--resolve` flags,
  and `resolved/from_spec.py` `120 V`/low-power and `snapping_notes` assertions.

---

## Track 4 — UI & Server Performance, Proxy Hardening, Job Recovery & Test Stability

_Addresses Findings #5, #6, #7, #8, #9, #10, #14, #15, and the test stability items in #16._

### 4.1 `KilnViewer3D.tsx` Persistent WebGL Program & GPU Buffers
- `web/src/components/KilnViewer3D.tsx` (lines 110–205):
  - Compile shaders and link the WebGL program once on mount (storing program + attribute/uniform
    locations in refs; clean up on unmount or `webglcontextlost`).
  - Upload per-part triangle VBOs and memoized wireframe edge VBOs only when `mesh` changes.
  - On orbit/pan/zoom pointer frames (`camera` or `hiddenGroups` change), only update
    `gl.uniformMatrix4fv(uViewProjection, ...)` and redraw visible buffers.

### 4.2 Debounced `/designs/new` CAD Rebuilds & `AbortSignal` Cancellation
- Thread `signal?: AbortSignal` through `web/src/api.ts` and hooks (`useV2Check`, `useV2Geometry`,
  `useV2ResolvedCad`, `useV2Bom`, `useV2Bricks`, `useV2Hardware`, `useV2Schedule`,
  `useV2Engineering`) so in-flight requests abort immediately on edit or tab switch.
- Debounce `cadSource` (500 ms) on `web/src/pages/NewDesign.tsx:169` before invoking
  `useV2ResolvedCad`.

### 4.3 Bounded LRU Resolved-CAD Caches & Docker Prewarm Optimization
- `core/src/kilndesigner/resolved/surface.py` (lines 80–85, 439–459):
  - Include `round(float(tolerance_mm), 3)` in `_MESH_CACHE` keys so `2.0 mm` and `4.0 mm` meshes
    never collide.
  - Replace unbounded `dict`s (`_DETAIL_CACHE`, `_MESH_CACHE`, `_SVG_CACHE`) with thread-safe
    bounded `OrderedDict` LRU caches (`maxsize=12` for B-Rep `_DETAIL_CACHE`, `maxsize=24` for
    `_MESH_CACHE` and `_SVG_CACHE`, tunable via `KILNDESIGNER_CAD_CACHE_MAX`).
- `docker/cloud-run.Dockerfile`, `Dockerfile`, and `scripts/prewarm_resolved.py`:
  - Prewarm the default UI mesh tolerance (`4.0 mm`) + SVG cuts (or parallelize with
    `ProcessPoolExecutor` and hash-manifest skipping backed by BuildKit `--mount=type=cache` / GHA
    cache) so Python edits do not rebuild all 57 OpenCascade models from scratch.

### 4.4 `web/nginx.conf` Proxy Headers, Timeouts & Security Headers
- Preserve upstream `X-Forwarded-Proto` via `map $http_x_forwarded_proto $forwarded_proto { default $http_x_forwarded_proto; "" $scheme; }`
  so Caddy's `https` is preserved and session cookies get `Secure`.
- Set `proxy_read_timeout 300s; proxy_send_timeout 300s;` on `/api/` so synchronous transient firing
  and synthesis do not `504` at 60 seconds.
- Add `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, and
  `X-Frame-Options: SAMEORIGIN`.

### 4.5 Engine Cache Invalidation & Orphaned `InlineRunner` Job Recovery
- `core/src/kilndesigner/v2/report.py:38`: bump `V2_ENGINE_VERSION = "2.1.0"`.
- `api/src/kilndesigner_api/tasks.py:55-69` (`refresh_build_keys`): skip loading full JSONB
  `document` columns when `build_key` prefix already matches `V2_ENGINE_VERSION` (stream lightweight
  column projections in batches).
- `api/src/kilndesigner_api/jobs.py`, `main.py`, and `routes.py`: on `InlineRunner` lifespan
  startup, mark orphaned `queued`/`running` `Build` and `Simulation` rows as `failed`
  (`"Interrupted by container restart; retry build"`), and allow re-running stale jobs older than
  `KILNDESIGNER_STALE_JOB_SECONDS` (default `600s`).

### 4.6 `AuthRateLimiter` Hardening, Session Pruning & Vitest Stability
- `api/src/kilndesigner_api/routes.py:1545-1549` & `settings.py`: stop trusting the spoofable
  leftmost `X-Forwarded-For` header; use `request.client.host` by default and select the `N`-th
  rightmost hop when `KILNDESIGNER_TRUST_PROXY_HOPS` (`int`, default `0`, `1` behind Cloud Run /
  Caddy) is configured.
- `api/src/kilndesigner_api/auth.py:110-134`: evict expired entries when `len(_hits) > 1024` (cap
  at `4096` keys via LRU/oldest eviction), and opportunistically delete expired `UserSession` rows
  (`expires_at < now`) during `create_session` / startup.
- `web/vite.config.ts`, `web/src/testSetup.ts`, and `web/src/components/v2.test.tsx:496`: set
  `testTimeout: 15_000`, polyfill `Range.prototype.getClientRects` / `getBoundingClientRect` to
  eliminate CodeMirror `jsdom` stderr warnings, and split the monolithic 8-mount `DesignPage` test
  into focused cases.

### Track 4 Verification
- Unit tests for `_MESH_CACHE` tolerance keying & LRU eviction, `InlineRunner` startup recovery,
  `AuthRateLimiter` rightmost-hop IP resolution & key eviction, expired `UserSession` pruning,
  `AbortSignal` cancellation, and `KilnViewer3D` buffer reuse.
- `nginx -t` / config check (when available in Docker/CI) and full Vitest run without `jsdom`
  `getClientRects` stderr noise.

---

## Recommended Execution Order & Global Verification Gates

1. **Track 1** — Castable Physics, `BuilderDraft` Round-Trip & PR #51 Surface Integration
2. **Track 2** — Designer Inch / Foot (`in` / `ft`) Options & End-to-End Imperial Support
3. **Track 3** — Share Links, `resolve` Parity & CAD Bridge Fidelity
4. **Track 4** — UI & Server Performance, Proxy Hardening, Job Recovery & Test Stability

**Global verification gates after each track:**
- `uv run ruff check .`
- `uv run ruff format --check .`
- `uv run pyright`
- `uv run lint-imports`
- `uv run python scripts/check_ci_shards.py`
- `uv run python scripts/check_v2_contract.py`
- `uv run pytest api/tests/test_openapi.py` (+ track-specific pytest suites)
- `npm run check`
- `npm run coverage --workspace @kilndesigner/web`
