# Engine v2 & ADR 0018 Cutover Status (2026-11-30)

Post-Wave 4 integration snapshot (`docs/adr/0017-engine-v2.md`, `docs/adr/0018-design-format.md` & `docs/adr/README.md` now **accepted**).

---

## Executive Summary

Waves 1–4 established a complete, verified pure `design2 -> v2.spec -> v2` analysis pipeline (`v2.design_spec(..., run_firing=True)` closing heat firing -> `hot_profiles` -> through-thickness `statics_from_spec`) and wired it directly through the CLI, REST API (including `GET /api/v2/examples/{example_id}`), OpenAPI TypeScript client, MCP server, and Web UI (`/v2` click-to-load explorer + Playwright E2E `web/e2e/v2.spec.ts`) without calling legacy `v1` heat physics or fabricating unprinted design inputs. `kilndesigner.design2` has reached **`98.64%`** combined branch+statement coverage and participates directly in the `98%` CI coverage gate (Wave 3 `388ad90` passed `15/15` GitHub CI checks on PR #15).

Legacy `v1` heat physics (`heatloss`, `simulation`, `target`, `slow`, `fire`, `hybrid`), `model.Kiln`, `design2.translate`, and `examples/olsen/` remain in the tree solely to support legacy `build`, `bom`, `plans`, `worker` simulation jobs, and `/designs/*` routes until the final cutover checklist below is executed after owner sign-off.

---

## Verified Wave 1–4 Metrics

| Check / Suite | Verified Result | Notes / Scope |
|---|---|---|
| `kilndesigner.design2` coverage | **`98.64%`** branch+statement (`1,072` tests) | `core/tests/test_design2.py` + `core/tests/test_design2_coverage.py`; `omit = []` in `pyproject.toml`; `test-design2` enforces coverage in CI |
| Web UI (`@kilndesigner/web`) | **`360` tests passed, `99.44%` line coverage** | Includes `/v2` (`V2Explorer`, `V2ReportView`), clickable `/api/v2/examples/{id}`, and `web/e2e/v2.spec.ts` (`tsc` clean) |
| Surfaces (`api`, `worker`, `cli`, `mcp-server`) | **`170` passed in CI / `65` passed non-DB locally** | Covers `api/tests` (incl. `test_openapi.py`, `test_v2_api.py`), `worker/tests`, `cli/tests`, `mcp-server/tests` |
| `scripts/run_local.py gate` | **`5/5 PASS`** | `ruff-check`, `ruff-format`, `pyright`, `lint-imports` (`3 kept, 0 broken`), `ci-shards` (`0` overlaps) |
| `scripts/run_local.py failures` | **`4 passed, 32 xfailed`** | All 36 pre-existing `v2/heat` CI failures cleared; 32 honest refusals/xfails remain for unprinted openings/shut-mouth stages/out-of-scope cases |
| Core Wave-4 integrated suite | **`174` passed** | Covers `test_v2_report.py` (`v2/report.py` `100%`), `test_v2_reference_bar.py`, `test_heat_from_spec.py` (`from_spec.py` `98%`), `test_thermal_bridge.py` (`thermal_bridge.py` `100%`), `shell`, `castable`, `foundation`, `band`, `concrete` |
| `examples/design2/` reference sweep | **`52/52` reference kilns, `0` faults** | `statics-spec` `PASS=8 REFUSED=44 FAIL=0`, `setting-spec` `PASS=29 REFUSED=23 ERROR=0`, `draft-path-spec` `PASS=12 REFUSED=40 ERROR=0` |

### Phase A Integration Updates (`v2-cutover-phase-a`)
- **Kept `core/` decoupling complete for geometry, BOM, hardware, openings, frame, and plans:**
  - `thermal_bridge.py` (`100%` branch+statement cov) gained `outside_face_temperature_k` so `frame.py` no longer imports `heatloss` or `gas`.
  - Pure leaf modules `sizing.py` (`100%`, holding `GasDesign`, `ElectricDesign`, `FireDesign`, `BurnerOption`, `SupplyCase`, `ElementResult`, `FLUE_SOURCE`, `SLIGHTLY_UNDER`) and `hybrid_types.py` (`100%`, holding `CostPoint`, `HybridAnalysis`) were extracted and re-exported cleanly from `gas.py`, `electric.py`, `fire.py`, and `hybrid.py`.
  - `bom.py` (`100%`), `firing_holes.py` (`99%`), `hardware.py` (`98%`), `openings.py`, `frame.py`, and `plans.py` (`98%`) now have zero direct imports from `v1` heat-physics modules.
- **`v2` Parquet results persistence (`results.py`):** added `write_v2_firing`, `read_v2_summary`, and `read_v2_series` (`V2FiringPoint`, `V2FiringSummary`, `v2_firing.json`, `v2_series.parquet`).
- **52-kiln spec adapter expansion (`0` faults):** added crossing barrel-vault setting (`church-skaelskor`, `setting-spec` `28 -> 29/52`) in `v2/heat/setting.py` and vertical `floor-above` chamber stack support (`miravet`, `draft-path-spec` `11 -> 12/52`) in `v2/heat/from_spec.py`.
- **`scripts/check_v2_contract.py` & Import-Linter:** legacy references in `v2` dropped `127 -> 119` (`examples/olsen` `30 -> 24`, `kilndesigner.designfile` `22 -> 17` across owned `core/tests/v2/` suites); `pyproject.toml` now enforces **4 import-linter contracts (`4 kept, 0 broken`)** including Contract 4 blocking kept `sizing`, `hybrid_types`, `frame`, `bom`, `firing_holes`, `hardware`, `openings`, and `plans` from directly importing `v1` heat physics.
- **Integrated verification:** `scripts/run_local.py gate` **`5/5 PASS`**; Phase A 26-module core run **`1,492 passed, 1 skipped, 60 deselected`**; non-DB surface tests (`cli`, `mcp-server`, `worker`, `api`) **`64 passed, 107 skipped`**.

### Phase B Integration Updates (`v2-cutover-phase-b`, Additive Surface Parity)
- **Core helper (`v2/report.py`, `v2/__init__.py`):** added `V2_ENGINE_VERSION = "2.0.0"`, `v2_build_key(source_or_design)`, and `design_spec_with_firing(...) -> tuple[V2Report, Firing | None]` so worker and CLI run transient firing once and persist `v2-report.json` + `v2_firing.json` + `v2_series.parquet`.
- **API & Worker (`kilndesigner_api`, `packages/api-client`):**
  - Exposed `GET /api/v2/templates` & `/api/v2/templates/{template_id}` (`20` `template-*.yaml`), added `run_firing` / `firing_limit_s` on `POST /api/v2/design`, and fixed `follows:` folder inheritance in `read_v2_design` / `tasks.py`.
  - Enabled `schema: 2` persistence on `/api/designs*`, `refresh_build_keys`, `run_build` (`v2-report.json`), and `run_simulation` (`v2_firing.json` + `v2_series.parquet`), plus `GET /api/builds/{key}/v2-report`, `GET /api/simulations/{key}/v2/result`, and `GET /api/simulations/{key}/v2/series`.
- **CLI (`kilndesigner_cli`):** added `--run-firing` / `--firing-limit` on `v2-design`, `v2-simulate`, and `schema: 2` auto-dispatch in `check` (`37 passed`, `99%` branch+stmt cov on `main.py`).
- **MCP (`kilndesigner_mcp`):** added `list_design2_templates`, `get_design2_template`, `follows:` folder support, and `run_firing` / `firing_limit_s` on `analyze_design2` (`25 passed`, `99%` branch+stmt cov).
- **Web UI (`@kilndesigner/web`):** added `useV2Templates`, `fetchV2Template`, `useV2BuildReport`, `useV2Firing`, `web/src/components/V2FiringChart.tsx`, Template/Reference pickers + `Run transient firing` toggle + `Save as design` on `/v2`, and `schema_version === 2` reporting + async firing chart on `/designs/$designId` (**`363` Vitest tests passed, `99.41%` line coverage**, `tsc --noEmit` + `e2e` clean).

### Phase C1 Integration Updates (`v2-cutover-phase-c1`, Retire V1 Firing & `design2.translate`)
- **Deleted `design2.translate` (`core/src/kilndesigner/design2/translate.py`):** Contract 2 now enforces **`0` ignored imports** (`kilndesigner.design2` is 100% decoupled from `model.py`); `kilndesigner.design2` coverage measured at **`99.03%`** (`1,009 passed, 1 skipped`).
- **Deleted core `v1` firing/slow/target/wood/hybrid modules:** removed `simulation.py`, `slow.py`, `target.py`, `wood.py`, `hybrid.py`, `hybrid_types.py` (and `test_{simulation,slow,target,wood,hybrid}.py`), trimmed `v1` persistence from `results.py`, removed `hybrid`/`target` from `report.py`, `plans.py`, `data/plans.typ`, and `compare.py`, and moved `gas_data` + `named_model` into `sizing.py` (`sizing.py`, `results.py`, `report.py`, `compare.py`, `furniture.py` all **`100%`** branch+statement coverage; `164 passed`).
- **Retired `v1` firing surfaces & Web UI:**
  - **CLI:** removed `simulate` and `slow` (and `cli/tests/test_simulate.py`), leaving `v2-simulate` & `v2-design --run-firing` (`cli/main.py` **`100%`**).
  - **MCP:** removed `simulate_firing` tool (`15 -> 14` tools, `server.py` **`100%`**; `cli` + `mcp-server` **`51 passed`**).
  - **API & Worker:** switched `routes.py` `gas_data`/`named_model` to `kilndesigner.sizing`, removed `/simulations/{key}/{result,series,heatmap,switchover,slow}`, `SlowFiringRequest`, and `_simulate_files`, and regenerated `packages/api-client` (`openapi.json` & `schema.d.ts`, `test_openapi.py` **`2 passed`**).
  - **Web UI:** deleted `FiringPanel.tsx`, `SlowFiringPanel.tsx`, `WallHeatmap.tsx`, `heatmap.fixture.ts`, `firing.test.tsx`, `slow.test.tsx`, `heatmap.test.tsx`, and `web/e2e/firing.spec.ts`; removed v1 `firing` tab & `hybrid` card from `BuildPanel.tsx`, `ReportView.tsx`, and `api.ts` (**`347` Vitest tests passed, `99.49%` line coverage**, `tsc --noEmit` + `e2e` clean).

### Phase C2-A Integration Updates (`v2-cutover-phase-c2`, Hermetic `v2` Runtime Isolation)
- **Pure leaf extractions (`core/src/kilndesigner/`):** extracted `ingredients.py` (`WATER_DENSITY`, `Ingredient`, `ingredients()`) from `castable.py` and `catenary.py` (`CatenaryCurve`) from `shape.py` (re-exported cleanly in `castable.py` and `shape.py`, and added to Contract 2's forbidden list), decoupling `v2/statics/from_spec.py` and `v2/statics/arch.py`.
- **`v2` pure solver/types vs `model.Kiln` adapter splits:** moved `STATES`/`ON_STAND_IN`/`KilnStatics` to `v2/statics/types.py`, moved `kiln_not_modelled`/`DomeResult`/`kiln_dome` from `v2/statics/dome.py` to `v2/statics/dome_kiln.py`, and moved `kiln_path` from `v2/heat/draft.py` to `v2/heat/draft_kiln.py` (updating callers including `scripts/sweep_v2_adapters.py`).
- **Strict Contract 3 (`pyproject.toml`):** tightened **`allow_indirect_imports = false`** across all **16** pure `v2` modules (`v2.{spec,report,errors,sources,hot}`, `v2.heat.{constants,setting,from_spec,stacked,firing,zone,draft}`, `v2.statics.{from_spec,arch,dome,types}`), leaving all 52 `examples/olsen/` reference tests intact.
- **Verified metrics:** `scripts/run_local.py gate` **`5/5 PASS`** (`lint-imports` `4 kept, 0 broken`, **`0` ignored imports**); targeted 15-file core run **`286 passed`**; branch-coverage run **`140 passed`** (**`100%`** branch+statement coverage on `ingredients.py`, `catenary.py`, `v2/statics/{types,dome,dome_kiln}.py`, `v2/heat/draft_kiln.py`, and `v2/report.py`, **`99%`** across the 8 measured files); non-DB surface tests **`66 passed, 102 skipped, 2 deselected`**.

---

## What Has Already Cut Over (Waves 1–3)

### 1. Design Format & Shared Contract (`design2` -> `v2.spec`)
- `kilndesigner.design2` accepted (`docs/adr/0018-design-format.md`) and gated at `>= 98%` branch coverage.
- `kilndesigner.v2.spec` (`KilnSpec`, `Band`, `MissingField`, `from_design`, `load_spec`, `reference_specs`) provides a read-only banded SI contract with zero `model.py` or `v1` physics imports.

### 2. Core Engine v2 Modules & Physics Additions
- **Front door & shared primitives:** `v2.report` (`design_spec`, `heat_report_from_spec`, `V2Report`, `V2StaticsReport`, `V2HeatReport`), `v2.errors` (`NotModelledError`, `OutOfRangeError`), and `v2.sources` (`Sourced`, `hydraulic`).
- **Direct heat adapters:** `v2.heat.constants` (`CONTINUOUS_FRACTION`, `CONTINUOUS_SOURCE`, `kiln_top_in`), `v2.heat.setting` (`load_from_spec`, `loads_from_spec`), `v2.heat.from_spec` (direct single-chamber, buried earth-backed walls, `draft_path_from_spec`, and multi-chamber/sloped-tube `series_model_from_spec`), `v2.heat.partial_lid` (open-top partial ceramic shard cover), and `v2.heat.stacked` (`stacked_model_from_spec`, `top_bottom_spread`).
- **Two-way opening flow & fuel-rich reduction:** `v2.heat.draft.two_way_flow` (`TwoWayFlow` hydrostatic orifice integral across `z_neutral`) and `v2.heat.gas` equilibrium reduction down to `LAMBDA_MIN = 0.6` (`0.6 <= λ < 1.0`, Cantera GRI-Mech 3.0 continuous at `λ = 1.0`).
- **Heat-to-statics thermal bridge:** `v2.hot` (`FaceThermalProfile`, `hot_profiles`, `profile_for_wall`) wired into `v2.statics.{from_spec,section,row}` and `v2.statics.sources` (`profile_growth`, `profile_crushing_limit`).
- **Direct statics:** `v2.statics.from_spec` (`statics_from_spec`, `statics_band_from_spec`) supporting cold and hot profiles, sprung/pointed arches, sail domes, crossing vaults, castable mix densities, and must-fail collapse cases N1–N6.
- **Concrete & test acceleration:** `thermal.concrete` (EN 1992-1-2:2004 §3.3.2 `concrete_cp`), `core/tests/v2/band_cache.py` SHA-256 disk cache, and `bands` pytest marker.

### 3. Decoupling Seam & Architectural Contracts
- **`kilndesigner.thermal_bridge`:** exposes `BURNER_PORTS`, `OIL_BTU_PER_GAL`, `hot_face_temperature`, and `input_watts`; consumed by `firebox_parts.py`, `hardware.py`, and `movement.py` (alongside HWI Fig. 3.4 `fireclay_growth_in_per_ft`).
- **4 import-linter contracts (`4 kept, 0 broken`, `0` ignored imports in `pyproject.toml`):**
  1. Engine never imports a surface (ADR 0002).
  2. `kilndesigner.design2` never imports engine (save `units`), surface, or DB modules (ADR 0018).
  3. Pure `v2` runtime/adapter modules (`v2.{spec,report,errors,sources,hot}`, `v2.heat.{constants,setting,from_spec,stacked,firing,zone,draft}`, `v2.statics.{from_spec,arch,dome,types}`) never directly or transitively (`allow_indirect_imports = false`) import `model`, `designfile`, or `v1` physics modules (`heatloss`, `gas`, `electric`, `fire`, `frame`, `vault`, `band`).
  4. Kept geometry/sizing/BOM/hardware/plan modules (`sizing`, `frame`, `bom`, `firing_holes`, `hardware`, `openings`, `plans`) never directly import `v1` heat-physics solvers.

### 4. Surfaces Consuming `design2` & `v2.design_spec`
- **CLI (`kilndesigner_cli`):** `v2-check` and `v2-design` (`cli/src/kilndesigner_cli/main.py`).
- **API (`kilndesigner_api`):** `GET /api/v2/examples`, `POST /api/v2/check`, `POST /api/v2/design` (`api/src/kilndesigner_api/routes.py`, plus regenerated TypeScript client in `packages/api-client`).
- **MCP (`kilndesigner_mcp`):** `list_design2_examples`, `get_design2_example`, `validate_design2`, `analyze_design2` (`mcp-server/src/kilndesigner_mcp/server.py`).
- **Web UI (`@kilndesigner/web`):** `/v2` route (`V2Explorer` in `web/src/pages/V2Explorer.tsx` and factual no-flags `V2ReportView` in `web/src/components/V2ReportView.tsx`).

---

## Remaining Cutover Checklist (Retiring `v1` Heat Physics & `examples/olsen/`)

To delete `heatloss`, `simulation`, `target`, `slow`, `fire`, `hybrid` (plus physics halves of `gas`/`electric`, `design2.translate`, and the `53` legacy files in `examples/olsen/`), the following concrete steps remain:

- [x] **1. Decouple remaining kept `core/` modules from `v1` heat modules (except `report.py`):**
  - `shell.py`, `castable.py`, `foundation.py`, `band.py`, `movement.py`, `firebox_parts.py`, and `frame.py` (`outside_face_temperature_k`, `top_temperature_quantity`) are now isolated behind `kilndesigner.thermal_bridge` (`100%` branch coverage); zero kept geometry/frame modules import `heatloss` directly.
  - Migrated `firing_holes.py`, `openings.py`, `frame.py`, `bom.py`, and `hardware.py` off `kilndesigner.gas` / `kilndesigner.electric` / `kilndesigner.fire` via `v2.heat.constants.kiln_top_in` and `kilndesigner.sizing` (`100%`), and decoupled `plans.py` off `hybrid` via `kilndesigner.hybrid_types` (`100%`), enforced by Contract 4 (`4 kept, 0 broken`).
  - Added `V2FiringPoint` / `V2FiringSummary` Parquet persistence (`write_v2_firing`, `read_v2_summary`, `read_v2_series`) in `results.py` alongside `v1` until Phase B cuts surfaces & worker off `v1` `report.py` / `simulation`.
- [ ] **2. Cut remaining legacy surface entry points and worker over to `v2`** *(Phase B additive `schema: 2` parity + Phase C1 firing retirement complete; only `schema: 1` 3D CAD/plans/BOM `build` & `ReportView` endpoints remain until `heatloss`/`gas`/`electric`/`fire` move off v1)*:
  - **CLI (`cli/src/kilndesigner_cli/main.py`):** ~~retire `simulate`, `slow`, `target`~~ **DONE in C1**; `compare`/`build` remain for `schema: 1` CAD/plans/BOM.
  - **API & Worker (`api/src/kilndesigner_api/{routes,tasks}.py`, `worker/src/kilndesigner_worker/main.py`):** ~~retire `/simulations/*` v1 simulation & `/slow` routes~~ **DONE in C1** (all transient firing now runs `design2` + Engine v2); `run_build` & `/designs/*` keep `schema: 1` CAD/plans/BOM alongside `schema: 2` until Phase C2.
  - **MCP (`mcp-server/src/kilndesigner_mcp/server.py`):** ~~retire `simulate_firing`~~ **DONE in C1**; `build_design`/`compare_designs` remain for `schema: 1` CAD/BOM until Phase C2.
  - **Web UI:** ~~retire `FiringPanel.tsx`, `SlowFiringPanel.tsx`, `WallHeatmap.tsx`~~ **DONE in C1**; `DesignForm.tsx` & `ReportView.tsx` remain for `schema: 1` builds until Phase C2.
- [~] **3. Isolate pure `v2/` runtime from transitional `model.py` adapters:** *(Hermetic runtime isolation complete in Phase C2-A under strict `allow_indirect_imports = false` for Contract 3; remaining `model.py` imports live strictly in explicit legacy adapter modules `v2/heat/{chamber,draft_kiln,kiln,paths}` and `v2/statics/{cross_vault,dome_kiln,frame,kiln,row,sail,section,spread}` supporting `core/tests/v2/` 52-kiln `model.Kiln` tests until remaining tests port to `KilnSpec`.)*
- [ ] **4. Expand 52-kiln `from_spec` coverage & complete parity sign-off:**
  - Resolve remaining `from_spec` `REFUSED` cases across the 52 reference kilns where `examples/design2/` facts and geometry already support modelling (without fabricating unprinted inputs), and sign off `v2` vs `v1` parity on all active user workflows.
- [ ] **5. Delete `v1` heat physics, `design2.translate`, and `examples/olsen/`:**
  - Migrate all remaining test/fixture dependencies off the `53` files in `examples/olsen/` onto `examples/design2/` (`85` files).
  - ~~Remove `kilndesigner.design2.translate` (and the `ignore_imports` exception in Contract 2 of `pyproject.toml`)~~ **DONE in C1 (`0` ignored imports)**.
  - ~~Delete `simulation.py`, `target.py`, `slow.py`, `hybrid.py`, `wood.py`~~ **DONE in C1**; remaining for Phase C2 once `build`/`Report` cut over: `heatloss.py`, `heatloss_checks.py`, `fire.py`, `fire_checks.py`, physics halves of `gas.py`/`electric.py` (`gas_checks.py`/`electric_checks.py`), and corresponding `core-v1` tests.
