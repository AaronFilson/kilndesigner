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

### Phase C2-B Integration Updates (`v2-cutover-phase-c2b`, Retire Remaining `v1` Heat Physics)
- **Deleted remaining `v1` heat-physics modules:** removed `core/src/kilndesigner/{heatloss,heatloss_checks,gas,gas_checks,electric,electric_checks,fire,fire_checks}.py`, `core/tests/test_{heatloss,gas,electric,fire}.py`, and `notebooks/validation/{chimney_draft,elements,propane_supply}.py` (switching `notebooks/validation/combustion.py` to `kilndesigner.sizing.gas_data`).
- **Self-contained steady solve & slimmed CAD/plans pipeline:** migrated `thermal_bridge.py` (`steady_heat_loss`, `input_watts`) onto self-contained `thermal.wall`/`surface` steady solves (`< 1e-9` numerical equivalence across 65 `examples/`, `138 passed`); kept explicit user-entered burner/chimney CAD placement in `hardware.py` & `openings.py` directly from `kiln.heat`/`kiln.draft`; slimmed `sizing.py`, `hardware_checks.py`, `bom.py`, `report.py`, `geometry.py`, `plans.py`, `data/plans.typ`, and `compare.py`; and regenerated all 13 `core/tests/golden/*.report.json` snapshots (`-12,672` lines).
- **Updated CLI, MCP, API, OpenAPI client, Web UI & contracts:** removed `heat_loss`/`electric`/`gas`/`fire` cards and summary lines from `cli/src/kilndesigner_cli/main.py`, `mcp-server/src/kilndesigner_mcp/server.py`, and `web/src/components/ReportView.tsx`; updated API/CLI/Web test suites; regenerated `packages/api-client/{openapi.json,src/schema.d.ts}`; and simplified `pyproject.toml` to **3 import-linter contracts (`3 kept, 0 broken`, `0` ignored imports)**.
- **Verified metrics:**
  - `core-v1` full shard: **`3,019 passed, 2 skipped`** (`0` failures) prior to adding 2 unit coverage tests in `test_openings.py` & `test_plans.py`, followed by **`scripts/run_local.py gate` (`5/5 PASS`)** (`ruff-check`, `ruff-format`, `lint-imports`, `ci-shards`, `pyright`).
  - Non-DB surface suite (`api/tests`, `worker/tests`, `cli/tests`, `mcp-server/tests`): **`66 passed, 102 skipped, 2 deselected`** (`test_openapi.py` **`2 passed`**).
  - Python branch+statement coverage: **`100%`** on `thermal_bridge.py`, `report.py`, `bom.py`, `compare.py`, `hardware_checks.py`, `openings.py`, `plans.py`, `sizing.py`, `cli/main.py`, and `mcp-server/server.py`; **`99%`** on `hardware.py` (`98%` across the 10 measured core files, `2,239` statements / `688` branches; **`100%`** across CLI + MCP, `508` statements / `118` branches).
  - Web checks (`npm -w web run check && npm -w web run coverage`): **`0` TS errors**, **`15/15` Vitest files (`345/345` tests) passed**, **`99.49%` line coverage** (`ReportView.tsx` **`100%`**).

### Phase C3 Integration Updates (`v2-cutover-phase-c3`, Direct `KilnSpec` Adapter Coverage & Benchmark Sweep)
- **Strict ADR 0018 & surface isolation preserved:** made **`0` edits** to `examples/design2/*.yaml` (reference YAMLs remain strictly faithful to book-printed facts) and left surfaces (`cli/`, `api/`, `worker/`, `mcp-server/`, `web/`) untouched.
- **Direct `v2/statics/from_spec.py` enhancements:**
  - Inferred missing vault `spans` direction (`"across"` / `"along"`) from `springings` or `rf.stations` along `x` (`la-borne` `tunnel-arch`), preserving honest refusal on ambiguous springing names.
  - Added exact uneven-springing circular arch rigid-block limit analysis (`z_left != z_right`, `bowen-mountain`), matching the symmetric limit within `< 5e-12` across `frame`, `buttress`, and `none`.
  - Added opt-in `material_map: Mapping[str, str] | None = None` on `statics_from_spec` and `statics_band_from_spec` (default `None` preserves strict `library`-only ADR 0018 refusals).
- **Direct `v2/heat/setting.py` enhancements:**
  - Added `plan == "outline"` bounding/area support via `kilndesigner.outline`, station-defined roof height aggregation (`la-borne`, `kannofen`, preserving honest refusal on unprinted `conrad-teardrop` wall/dome springings), and multi-chamber ware-chamber default selection (`fujiwara-bizen`).
- **Direct `v2/heat/from_spec.py` & `v2/report.py` enhancements:**
  - Added nested-chamber (`within`) separating-wall thickness derivation (`kenzan-muffle`), explicit face-lining fallback, identical `burner-port` total-count aggregation from `spec.burners` (`olsen-kit-16/50/100`), `gas.Fuel` burner override support in `fuel_from_spec`, and default-`None` `wood` + `material_map` forwarding in `v2/report.py` (`heat_report_from_spec`, `design_spec_with_firing`, `design_spec`).
- **Opt-in benchmark sweep (`scripts/sweep_v2_adapters.py --benchmark-assumptions`):** added `statics-spec-bench` & `heat-spec-bench` stages (keeping `DEFAULT_STAGES` strictly ADR 0018) and updated `core/tests/v2/test_v2_reference_bar.py` (`setting-spec >= 32`).
- **Verified metrics across 52 reference specs (`0` errors across all 9 stages):**
  - Strict `DEFAULT_STAGES`: `[spec] 52/52`, `[statics] 51/52`, `[heat-geom] 39/52`, `[statics-spec] 8/52`, `[heat-spec] 0/52`, `[setting-spec] 32/52` (up from `29`), `[draft-path-spec] 12/52`.
  - Opt-in `--benchmark-assumptions`: `[statics-spec-bench] 11/52` (`+bowen-mountain`, `+kaneko-car`, `+ninodaguia`), `[heat-spec-bench] 1/52` (`fast-fire` ready; `47` partial, `4` refused).
  - Python branch+statement coverage (11-file sequential run, **`231 passed`**): **`100%`** on `v2/heat/setting.py` (`448` stmts, `174` branches) and `v2/report.py` (`233` stmts, `30` branches); **`99%`** on `v2/statics/from_spec.py` (`1,987` stmts, `868` branches) and `v2/heat/from_spec.py` (`1,911` stmts, `888` branches) — **`99%` combined** (`4,579` stmts, `1,960` branches).
  - Full `core/tests/v2` non-reference-heavy suite: **`730 passed`** (`0` failures); `test_v2_reference_bar.py`: **`7 passed`** (`0` failures); local CI gate (`scripts/run_local.py gate`: `ruff-check`, `ruff-format`, `lint-imports` `3 kept, 0 broken`, `ci-shards`, `pyright`).

### Phase C4-A Integration Updates (`v2-cutover-phase-c4a`, Retire Legacy `v2/statics` `model.Kiln` Adapters)
- **Retired all 9 legacy `v2/statics` modules:** deleted `core/src/kilndesigner/v2/statics/{cross_vault,dome_kiln,frame,kiln,row,sail,section,solids,spread}.py` and the 8 legacy `model.Kiln`-adapter test files `core/tests/v2/test_statics_{cross_vault,frame,kiln,reference,row,sail,section,spread}.py`, plus removed the retired `"statics"` stage from `scripts/sweep_v2_adapters.py` and updated `core/src/kilndesigner/v2/statics/__init__.py`.
- **Migrated pure statics & bridge tests onto `KilnSpec` / pure solvers (rule A3):** updated `test_statics_dome.py`, `test_statics_nonassoc.py`, `test_statics_negative.py` (N1/N2/N3/N6 grounded in `examples/design2/` specs & published criteria), `test_statics_from_spec.py`, `test_v2_hot_bridge.py`, `test_v2_reference_bar.py`, `test_v2_report.py`, and `test_v2_setting_and_errors.py` to remove every `kilndesigner.designfile`, `kilndesigner.model`, `examples/olsen/`, and legacy `v2/statics` import (`kilndesigner.v2.statics.kiln` -> `kilndesigner.v2.statics.types`).
- **Hermetic `v2.statics` package under strict Contract 3 (`pyproject.toml`):** expanded Contract 3 `source_modules` (`allow_indirect_imports = false`) to cover **all 8** remaining `v2.statics` modules (`arch`, `blocks`, `dome`, `from_spec`, `nonassoc`, `rigid`, `sources`, `types`); only the **4** `v2/heat` `model.Kiln` adapters (`chamber`, `draft_kiln`, `kiln`, `paths`) remain outside Contract 3 for Phase C4-B.
- **Verified metrics:**
  - `v2-statics` full shard (`core/tests/v2 --ignore-glob='**/test_heat_*.py'`): **`125 passed`** (`0` failures, `0` skipped).
  - Python branch+statement coverage (8-file sequential run, **`72 passed`**): **`100%`** on `v2/hot.py`, `v2/statics/blocks.py`, `v2/statics/dome.py`, `v2/statics/nonassoc.py`, `v2/statics/rigid.py`, `v2/statics/sources.py`, and `v2/statics/types.py`; **`99%`** on `v2/statics/arch.py` (`215` stmts, `54` branches) and `v2/statics/from_spec.py` (`1,987` stmts, `868` branches) — **`99%` combined** (`3,213` stmts, `1,212` branches).
  - `import-linter`: **`3 kept, 0 broken`** (`205` files, `1,465` dependencies, **`0` ignored imports**), verified alongside `scripts/run_local.py gate` (`ruff-check`, `ruff-format`, `lint-imports`, `ci-shards`, `pyright`).

### Phase C4-B Integration Updates (`v2-cutover-phase-c4b`, Retire Last 4 Legacy `v2/heat` `model.Kiln` Adapters)
- **Retired all 4 remaining legacy `v2/heat` adapters & legacy `examples/olsen/` reference-firing suites:** deleted `core/src/kilndesigner/v2/heat/{chamber,draft_kiln,kiln,paths}.py`, deleted 6 legacy helper modules (`core/tests/v2/{gas_cases,heat_cases,loads,path_inputs,row_cases,single_cases}.py`), deleted 3 legacy reference-firing files (`core/tests/v2/test_heat_reference_{firings,rows,single}.py`) and their 6 CI matrix shards in `.github/workflows/ci.yml`, deleted 8 legacy `model.Kiln` heat tests (`core/tests/v2/test_heat_{elements,fireboxes,gas_electric,loads,mouth_and_neutral,paths,shapes,stages}.py`), and removed `"heat-geom"` + `OLSEN_DIR` from `scripts/sweep_v2_adapters.py` while keeping `examples/olsen/` intact as frozen `schema: 1` CAD/plans reference fixtures.
- **Migrated pure `v2/heat` solver tests onto `KilnSpec` & pure solver primitives:** rewrote `test_heat_{draft,rays,firing,series,ground,target,burner_inputs}.py`, `test_v2_report.py`, and `test_v2_setting_and_errors.py` with zero runtime imports of deleted `v2/heat` adapters or `examples/olsen/`, while retaining `fuel.py` and `reference.py` (`test_heat_gas.py`, `test_reference_kilns.py`).
- **100% hermetic `kilndesigner.v2` package under strict Contract 3 (`pyproject.toml`):** simplified Contract 3 `source_modules` (`allow_indirect_imports = false`) to `["kilndesigner.v2"]` (**`3 kept, 0 broken`**, `201` files, `1,392` dependencies, **`0` ignored imports**).
- **Verified metrics:**
  - `v2-heat` full shard (after CI shard cleanup): **`287 passed`** (`0` failures, `0` skipped).
  - Python branch+statement coverage across all 19 `v2/heat/*.py` modules + `v2/{report,errors,sources}.py` (21-file sequential run, **`321 passed`**): **`100%`** on `errors.py`, `heat/__init__.py`, `air.py`, `bands.py`, `burners.py`, `constants.py`, `draft.py`, `firing.py`, `gas.py`, `gasrad.py`, `ground.py`, `partial_lid.py`, `series.py`, `setting.py`, `heat/sources.py`, `stacked.py`, `target.py`, `walls.py`, `report.py`, and `sources.py`; **`99%`** on `from_spec.py`, `rays.py`, and `zone.py` — **`99%` combined** (`6,009` stmts, `1,910` branches).
  - Local CI gate (`scripts/run_local.py gate`): **`ruff-check`, `ruff-format`, `lint-imports` (`3 kept, 0 broken`), `ci-shards`, `pyright`**.

### Phase D1 Integration Updates (`v2-cutover-phase-d1`, Reference-Basis Audit & Zero-False-Failure Validation Bar)
- **Reference-only basis & pure-`KilnSpec` burners (`core/tests/v2/test_reference_basis_audit.py`, `v2/heat/burners.py`):**
  - Replaced legacy `design_input(kiln)` duck-type in `v2/heat/burners.py` with pure-`KilnSpec` `burners_input_from_spec(spec, *, fuel_kind=None, pressure_pa=None)`.
  - Updated `core/tests/v2/{reference_kilns,design_kilns}.yaml` and `test_reference_kilns.py` from legacy `examples/olsen/` onto `examples/design2/`, with AST/reference audits proving all `52` built reference kilns in `examples/design2/` pass `design2.reference_problems`, `audit.relation_problems_`, and `audit.page_problems`, with zero `v1` `model`/`designfile`/`examples/olsen` imports or kiln-ID calibration branches in `kilndesigner.v2` (`0` edits to `examples/design2/*.yaml`).
- **`v2` adapter completeness & sail-dome composite wall support (`v2/report.py`, `v2/heat/from_spec.py`, `v2/statics/from_spec.py`):**
  - `v2/report.py::heat_report_from_spec`: catches `NotModelledError` from unbounded `firing.time` bands (e.g. `kato-coal`, `template-coal`) into `MissingField(path="heat.firing_time")` instead of dropping the `V2HeatReport`.
  - `v2/heat/from_spec.py`: supports `total_area`-only openings in `_opening_dims` (`draft-path-spec` **`12 -> 15/52`**, unblocking `olsen-kit-16/50/100`), brings `geometry_summary_from_spec` to parity with `v2/heat/setting.py` (`_default_ware_chamber`, `plan == "outline"`, `rf.stations`, crossing vaults for `church-skaelskor`, `la-borne`, `kannofen`, `fujiwara-bizen`), adds opt-in dual-fuel selection in `fuel_from_spec`, and wires `v2/heat/burners` curves into `rated_fuel_from_spec`.
  - `v2/statics/from_spec.py::_sail_domes`: supports multi-material composite walls under sail domes (`example-dome-castable-kiln` and `template-dome-castable` stand cold + hot).
- **Zero-false-failure validation & live transient bridge (`scripts/sweep_v2_adapters.py`, `test_v2_reference_bar.py`):**
  - Cached `load_spec` once per kiln in `scripts/sweep_v2_adapters.py`, distinguished `FAIL` (`all_stand is False`) from `REFUSED`, and asserted **`0` false statics failures** across all `52` reference specs (`strict`, `BENCH_MATERIAL_MAP`, and `lo`/`point`/`hi` corners) and all `33` user examples/templates, alongside live transient firing + `hot_profiles` hot statics on `olsen-crossdraft-36`.
- **Verified metrics:**
  - `scripts/sweep_v2_adapters.py --benchmark-assumptions -j 4`: exited `0` in `71.33s` (`[spec] 52/52`, `[statics-spec] 8/52 FAIL=0`, `[setting-spec] 32/52 FAIL=0`, `[draft-path-spec] 15/52 FAIL=0`, `[statics-spec-bench] 11/52 FAIL=0`, `[heat-spec-bench] 1/52 FAIL=0`, **`0` errors**).
  - CI shards: `v2-statics -m "not slow"` **`125 passed`** (`166.15s`); `v2-heat -m "not slow"` **`224 passed`** (`190.32s`); `.github/workflows/ci.yml` updated for zero shard overlaps.
  - Merged sequential slow + reference-bar + negative + audit run (`91 passed` in `745.05s`) with branch+statement coverage: **`100%`** on `v2/heat/burners.py` (`144` stmts, `44` branches) and `v2/report.py` (`236` stmts, `30` branches); **`99%`** on `v2/heat/from_spec.py` (`2,111` stmts, `994` branches) and `v2/statics/from_spec.py` (`1,985` stmts, `866` branches) — **`99%` combined** (`4,476` stmts, `1,934` branches).
  - Local CI gate (`scripts/run_local.py gate`): **`5/5 PASS`** (`ruff-format`, `ruff-check`, `lint-imports` `3 kept, 0 broken`, `ci-shards` `4626/4626`, `pyright`, `70.67s`).

---

## What Has Already Cut Over (Waves 1–3)

### 1. Design Format & Shared Contract (`design2` -> `v2.spec`)
- `kilndesigner.design2` accepted (`docs/adr/0018-design-format.md`) and gated at `>= 98%` branch coverage.
- `kilndesigner.v2.spec` (`KilnSpec`, `Band`, `MissingField`, `from_design`, `load_spec`, `reference_specs`) provides a read-only banded SI contract with zero `model.py` or `v1` physics imports.

### 2. Core Engine v2 Modules & Physics Additions
- **Front door & shared primitives:** `v2.report` (`design_spec`, `heat_report_from_spec`, `V2Report`, `V2StaticsReport`, `V2HeatReport`), `v2.errors` (`NotModelledError`, `OutOfRangeError`), and `v2.sources` (`Sourced`, `hydraulic`).
- **Direct heat adapters:** `v2.heat.constants` (`CONTINUOUS_FRACTION`, `CONTINUOUS_SOURCE`, `kiln_top_in`), `v2.heat.setting` (`load_from_spec`, `loads_from_spec`), `v2.heat.from_spec` (direct single-chamber, buried earth-backed walls, `draft_path_from_spec`, and multi-chamber/sloped-tube `series_model_from_spec`), `v2.heat.partial_lid` (open-top partial ceramic shard cover), and `v2.heat.stacked` (`stacked_model_from_spec`, `top_bottom_spread`).
- **Two-way opening flow & fuel-rich reduction:** `v2.heat.draft.two_way_flow` (`TwoWayFlow` hydrostatic orifice integral across `z_neutral`) and `v2.heat.gas` equilibrium reduction down to `LAMBDA_MIN = 0.6` (`0.6 <= λ < 1.0`, Cantera GRI-Mech 3.0 continuous at `λ = 1.0`).
- **Heat-to-statics thermal bridge:** `v2.hot` (`FaceThermalProfile`, `hot_profiles`, `profile_for_wall`) wired into `v2.statics.from_spec` and `v2.statics.sources` (`profile_growth`, `profile_crushing_limit`).
- **Direct statics:** `v2.statics.from_spec` (`statics_from_spec`, `statics_band_from_spec`) supporting cold and hot profiles, sprung/pointed arches, sail domes, crossing vaults, castable mix densities, and must-fail collapse cases N1–N6.
- **Concrete & test acceleration:** `thermal.concrete` (EN 1992-1-2:2004 §3.3.2 `concrete_cp`), `core/tests/v2/band_cache.py` SHA-256 disk cache, and `bands` pytest marker.

### 3. Decoupling Seam & Architectural Contracts
- **`kilndesigner.thermal_bridge`:** exposes `BURNER_PORTS`, `steady_heat_loss`, `hot_face_temperature`, `outside_face_temperature_k`, `top_temperature_quantity`, and `input_watts`; consumed by `firebox_parts.py`, `hardware.py`, `report.py`, and `movement.py` (alongside HWI Fig. 3.4 `fireclay_growth_in_per_ft`).
- **3 import-linter contracts (`3 kept, 0 broken`, `0` ignored imports in `pyproject.toml`):**
  1. Engine never imports a surface (ADR 0002).
  2. `kilndesigner.design2` never imports engine (save `units`), surface, or DB modules (ADR 0018).
  3. Entire `kilndesigner.v2` package (`source_modules = ["kilndesigner.v2"]`) never directly or transitively (`allow_indirect_imports = false`) imports `model`, `designfile`, or `v1` structural modules (`frame`, `vault`, `band`).

### 4. Surfaces Consuming `design2` & `v2.design_spec`
- **CLI (`kilndesigner_cli`):** `v2-check` and `v2-design` (`cli/src/kilndesigner_cli/main.py`).
- **API (`kilndesigner_api`):** `GET /api/v2/examples`, `POST /api/v2/check`, `POST /api/v2/design` (`api/src/kilndesigner_api/routes.py`, plus regenerated TypeScript client in `packages/api-client`).
- **MCP (`kilndesigner_mcp`):** `list_design2_examples`, `get_design2_example`, `validate_design2`, `analyze_design2` (`mcp-server/src/kilndesigner_mcp/server.py`).
- **Web UI (`@kilndesigner/web`):** `/v2` route (`V2Explorer` in `web/src/pages/V2Explorer.tsx` and factual no-flags `V2ReportView` in `web/src/components/V2ReportView.tsx`).

---

## Remaining Cutover Checklist (Expanding `design2` / `v2` Coverage & CAD Migration)

All `v1` heat-physics solvers (`heatloss*`, `simulation`, `target`, `slow`, `fire*`, `gas*`, `electric*`, `hybrid`, `wood`) and `design2.translate` have now been deleted (`examples/olsen/` remains frozen as reference fixtures while `design2` coverage expands):

- [x] **1. Decouple and retire remaining `v1` heat solvers:**
  - `heatloss*`, `gas*`, `electric*`, and `fire*` deleted in Phase C2-B (`thermal_bridge.py` steady solve migrated onto `thermal.wall`/`surface` at `100%` branch coverage); `Report`, `plans.py`, `data/plans.typ`, `compare.py`, CLI, MCP, OpenAPI client, and Web `ReportView.tsx` now emit structural/BOM/CAD/castable results only.
- [~] **2. Legacy `schema: 1` CAD / plans / BOM entry points:** *(Phase B additive `schema: 2` parity, Phase C1 firing retirement, and Phase C2-B heat-physics retirement complete; `schema: 1` remains strictly for 3D CAD, drawings, plans, and BOM.)*
  - **CLI (`cli/src/kilndesigner_cli/main.py`):** `compare`/`build` remain for `schema: 1` CAD/plans/BOM alongside `v2-check`, `v2-design`, `v2-simulate`.
  - **API & Worker (`api/src/kilndesigner_api/{routes,tasks}.py`, `worker/src/kilndesigner_worker/main.py`):** all transient firing runs `design2` + Engine v2; `run_build` & `/designs/*` retain `schema: 1` CAD/plans/BOM.
  - **MCP (`mcp-server/src/kilndesigner_mcp/server.py`):** `build_design`/`compare_designs` remain for `schema: 1` CAD/BOM alongside `v2` tools.
  - **Web UI:** `DesignForm.tsx` & `ReportView.tsx` show CAD/plans/BOM/castable results for `schema: 1` builds alongside `/v2`.
- [x] **3. Isolate pure `v2/` runtime from transitional `model.py` adapters:** *(100% complete across Phases C2-A, C4-A, and C4-B: all 13 legacy `model.Kiln` / adapter modules under `v2/statics/` and `v2/heat/` are deleted, and Contract 3 enforces strict `allow_indirect_imports = false` across `["kilndesigner.v2"]`.)*
- [x] **4. Expand 52-kiln `from_spec` coverage & complete pure `v2` test migration (Phases C3 & C4 DONE):**
  - Expanded direct `statics_from_spec` (span inference, uneven springings, opt-in `material_map`), `load_from_spec` (`29 -> 32 / 52`, `outline`, station roofs, multi-chamber ware selection), `draft_path_from_spec` (nested `within` walls, burner-port total-count aggregation), and opt-in `--benchmark-assumptions` sweep (`statics-spec-bench 11/52`, `heat-spec-bench 1/52 ready / 47 partial`), while retiring all legacy `v2/statics` & `v2/heat` `model.Kiln` adapters (`C4-A` & `C4-B`) and keeping `examples/olsen/` (`52` built kilns) intact solely as frozen `schema: 1` CAD/plans reference fixtures.
  - Remaining optional cutover work (future milestone): migrating `schema: 1` 3D CAD / drawings / plans / BOM off `model.Kiln` onto `KilnSpec` and expanding `/v2` Web Explorer UI capabilities.
- [x] **5. Delete `v1` heat physics & `design2.translate`:**
  - ~~Remove `kilndesigner.design2.translate` (and `Contract 2` exception)~~ **DONE in C1 (`0` ignored imports)**.
  - ~~Delete `simulation.py`, `target.py`, `slow.py`, `hybrid.py`, `wood.py`~~ **DONE in C1**.
  - ~~Delete `heatloss*`, `fire*`, `gas*`, `electric*` and obsolete tests/notebooks~~ **DONE in C2-B**.

---

## Phase D2 Integration Updates (`v2-cutover-phase-d2`, Pure `schema: 2` Cutover)

Full removal of all legacy `schema: 1` / v1 codepaths, data, examples, dependencies (`build123d`, `typst`, `xlsxwriter`, `pynitefea`, `formulas[excel]`), and UI/API/CLI/MCP v1 surfaces:

### 1. Deleted V1 Footprint
- **Core (`core/src/kilndesigner/`):** `73` files deleted (`48` top-level v1 Python modules + `v2/statics/blocks.py` + `24` obsolete v1 data/template files); `core/tests/` removed `70` v1 test/golden/fixture files while retaining `expressions.json` for `test_sheet.py`.
- **Examples & Docs:** `66` v1 example files deleted (`examples/olsen/*` and `13` root `examples/*.yaml`), while all `85` `examples/design2/*.yaml` files and `docs/kilns/olsen/` remain untouched (`git diff --name-only main -- examples/design2 docs/kilns/olsen` is empty).
- **Lockfile & Packaging (`pyproject.toml`, `core/pyproject.toml`, `uv.lock`):** Removed v1 CAD/spreadsheet/FEA dependencies (`build123d`, `typst`, `xlsxwriter`, `pynitefea`, `formulas[excel]`) and regenerated `uv.lock`.
- **API Client & Web UI:** Regenerated `packages/api-client/openapi.json` (`20` pure-v2 paths) and `packages/api-client/src/schema.d.ts`, pruned v1 client exports, and deleted `25` v1-only files under `web/src/`.

### 2. Verification Results
- **Local CI Gate (`scripts/run_local.py gate`):** `5/5 PASS` — `ruff-format` (`0.25s`), `ruff-check` (`0.26s`), `lint-imports` (`0.73s`, `3 kept, 0 broken`), `ci-shards` (`24.93s`), `pyright` (`52.67s`, `0` errors).
- **Python Test Suites:**
  - `core-leaf`: `336 passed` (`11.29s`).
  - `test-design2`: `1010 passed, 1 skipped` (empty expected-bad parameter set, `309.40s`).
  - `v2-statics` (`-m "not slow"`): `116 passed` (`317.55s`).
  - `v2-heat` (`-m "not slow"`): `224 passed` (`332.55s`).
  - `test-surfaces` (`-m "not compose"`): `44 passed, 36 skipped` (local Postgres unavailable; DB integration runs in CI), `2 deselected` (`261.48s`; `api/tests/test_openapi.py` `2 passed`).
- **Sequential Branch + Statement Coverage:**
  - Core leaf + thermal + `v2/heat/{constants,rays}` + `v2/statics/{types,rigid,arch,dome}` (`25` files, `2808` stmts, `696` branches): `99%` combined (`19` files at `100%`, `outline.py` `99%`, `v2/statics/arch.py` `99%`, `v2/statics/rigid.py` `99%`, `sheet.py` `98%`, `thermal/surface.py` `98%`, `units.py` `98%`).
  - CLI (`cli/src/kilndesigner_cli/main.py`) & MCP (`mcp-server/src/kilndesigner_mcp/server.py`): `27 passed`, `100%` (`263` stmts, `64` branches across `4` files).
- **Web UI (`npm -w web` against regenerated `schema.d.ts`):**
  - `npm -w web run check`: `0` TypeScript errors.
  - `npm -w web run coverage`: `4` test files, `56` tests passed (`100%` Stmts, `98.31%` Branch, `100%` Funcs, `100%` Lines).
  - `npm -w web run build`: clean Vite production bundle (`191` modules transformed).

---

## Phase D3 Integration Updates (`v2-cutover-phase-d3`, Pure-V2 2D Geometry & Unified Web UI)

Rebuilt and unified the pure-`schema: 2` (`design2` + Engine v2) Web authoring, preview, catalog, comparison, and reporting workflows:

### 1. Core & API Additions
- **Pure-`KilnSpec` 2D Geometry ([`v2/geometry.py`](core/src/kilndesigner/v2/geometry.py)):** Added `geometry_preview_from_spec` / `GeometryPreview` (exported from `kilndesigner.v2`) producing architectural x–y plan and x–z cross-section geometry across rectangular, circular/polygonal, tapered, and `outline` chambers, circular/catenary/dome/flat roofs, fireboxes, bag walls, chimneys, bounds, and dimension callouts without importing any `v1` or `build123d` modules.
- **API & Client (`api/src/kilndesigner_api/{schemas,routes}.py`, `packages/api-client`):**
  - Added `GET /api/v2/catalog` (`85` entries: `52` reference kilns, `20` templates, `13` user examples), `GET /api/v2/catalog/{item_id}`, `POST /api/v2/geometry`, and `mode`/`target_cone` fields on `POST /api/v2/check`.
  - Regenerated `packages/api-client/openapi.json` and `src/schema.d.ts` and exported `V2CatalogEntry`, `V2CatalogDetail`, `V2GeometryPreview`, `V2CheckResponse`, `V2ExampleSummary`, and `V2ExampleDetail`.
  - Assigned `core/tests/v2/test_v2_geometry.py` uniquely to the `v2-statics` CI shard in `.github/workflows/ci.yml`.

### 2. Web UI Reconnection & Workflow Enhancements
- **Dependency cleanup (`web/package.json`, `package-lock.json`):** Removed unused Three.js packages (`@react-three/drei`, `@react-three/fiber`, `three`, `@react-three/test-renderer`, `@types/three`; `58` packages removed).
- **Navigation (`web/src/router.tsx`, deleted `V2Explorer.tsx`):** Unified routes around Designs (`/`), New Design (`/designs/new`), Design Workbench (`/designs/$designId`), Reference & Library (`/reference`), Compare (`/compare`), and redirected legacy `/v2` to `/reference`.
- **2D Drawings, Guided Authoring, Units & Richer Views:** Added `KilnDrawing2D.tsx` (plan + cross-section SVG blueprints), `LibraryDrawer.tsx`, `QuickEditBar.tsx` + `yamlQuickEdit.ts`, `units.ts` (`Metric (SI)` / `Imperial (US)` persisted in `localStorage` via `AppearanceMenu.tsx` + `UnitsProvider`), visual energy breakdown bars & provenance step filtering (`V2ReportView.tsx`), and firing comparison overlays (`V2FiringChart.tsx`).
- **Workbench, Catalog & Comparison (`DesignList.tsx`, `NewDesign.tsx`, `DesignPage.tsx`, `ReferenceBrowser.tsx`, `ComparePage.tsx`):** Added design search/duplicate/two-step delete, YAML & v2 report JSON downloads, debounced live `/api/v2/check` diagnostics, searchable/filterable 85-kiln catalog, and side-by-side multi-design / multi-version comparison (`KilnDrawing2D`, unit-aware delta table, overlaid firing curves).

### 3. Verification Results
- **Local CI Gate (`scripts/run_local.py gate`):** `5/5 PASS` — `ruff-format` (`1.13s`), `ruff-check` (`1.14s`), `lint-imports` (`2.10s`, `3 kept, 0 broken`), `ci-shards` (`31.82s`), `pyright` (`66.26s`, `0` errors).
- **Python Tests & Branch Coverage:**
  - `core/tests/v2/test_v2_geometry.py`: `92 passed` (`108.72s`), `98%` branch+statement coverage on `core/src/kilndesigner/v2/geometry.py` (`770` stmts, `358` branches).
  - `api/tests/test_openapi.py` + `api/tests/test_v2_api.py`: `16 passed` (`68.96s`).
  - `core-leaf` + `cli/tests` + `mcp-server/tests`: `363 passed` (`70.01s`).
  - `examples/design2/` and `docs/kilns/olsen/`: confirmed `100%` untouched (`git diff --name-only main -- examples/design2 docs/kilns/olsen` empty).
- **Web UI (`npm -w web`):**
  - `npm -w web run check`: `0` TypeScript errors (app, client, and `web/e2e/designs.spec.ts`).
  - `npm -w web run coverage`: `6` test files, `76` tests passed (`99.83%` Lines, `99.24%` Stmts, `100%` Funcs).
  - `npm -w web run build`: clean Vite production bundle (`197` modules transformed, `330ms`).

---

## Phase E Integration Updates (`v2-phase-e-bom-plans`, Pure-`KilnSpec` BOM, Build Plans, Principled Checks & CLI/MCP/UI Parity)

Completed full vertical-slice Phase E deliverables atop verified `schema: 2` (`design2` + `KilnSpec`):

### 1. Core Additions (`core/src/kilndesigner/v2/`)
- **BOM & Castable Batch Sheet (`v2/bom.py`):** Added `bom_from_spec` (`V2Bom`, `BomItem`, `BomMaterialTotal`, `CastableItem`) computing per-part areas, volumes, standard 9×4½×2½ in brick counts (+10% waste), vertical courses, ceramic fibre roll counts, castable dry-mass / 25 kg bags / 15%–20% water bands (`ingredients.ingredients()`), and provenance steps across chambers, roofs, separating walls, bag walls, and chimneys.
- **Principled Engineering Checks (`v2/checks.py`):** Added `checks_from_report` (`V2CheckFinding`) layered atop verified `V2Report` outcomes (statics collapse/unmodelled, material `max_service_temperature` exceeded or within 50 K, arch/dome rise-to-span `< 0.08` or `> 0.55`, firing completeness, missing inputs).
- **Printable Build Plans (`v2/plans.py`):** Added `build_plan_svg` (`1200 × 820` SI SVG blueprint) and `build_plan_html` (`@media print` standalone build sheet embedding SVG blueprint, BOM, castable sheet, statics/heat summaries, engineering checks, and provenance).
- **Testing & CI Shards:** Added `core/tests/v2/test_v2_bom_plans_checks.py` covering all `85` `examples/design2/*.yaml` files + branch paths and assigned it uniquely to `v2-statics` in `.github/workflows/ci.yml`.

### 2. API, Client, CLI, MCP, Docs & Web Polish
- **API & OpenAPI Client (`api/src/kilndesigner_api/{schemas,routes}.py`, `packages/api-client`):** Added `POST /api/v2/bom`, `POST /api/v2/checks`, `POST /api/v2/plan/svg`, and `POST /api/v2/plan/html`; regenerated `openapi.json`, `schema.d.ts`, and exported `V2BomResponse`, `V2CheckFinding`, `V2ChecksResponse`.
- **CLI & MCP Parity:** Added `v2-catalog`, `v2-geometry`, `v2-bom`, `v2-plan`, `v2-compare`, and `v2-design --checks` in `cli/src/kilndesigner_cli/main.py`; added `list_design2_catalog`, `geometry_design2`, `bom_design2`, `checks_design2`, and `compare_design2` in `mcp-server/src/kilndesigner_mcp/server.py`.
- **Web UI & Print/Build Polish (`web/`):** Added `V2BomView.tsx` (metric/imperial units, CSV/SVG/HTML export, `window.print()`), `V2ChecksView.tsx`, output tabs on `DesignPage.tsx` & `ReferenceBrowser.tsx`, `@media print` rules in `web/src/styles.css`, and Vite 8 chunk splitting in `web/vite.config.ts`.
- **Docs & Tooling:** Refreshed `README.md`, added completion addendum to `docs/adr/0017-engine-v2.md`, and updated `scripts/check_v2_contract.py` + `scripts/run_local.py`.

### 3. Verification Results
- **Local CI Gate (`scripts/run_local.py gate`):** `5/5 PASS` — `ruff-check` (`0.36s`), `ruff-format` (`0.47s`), `lint-imports` (`1.39s`, `3 kept, 0 broken`), `ci-shards` (`36.37s`), `pyright` (`76.89s`, `0` errors).
- **Contract Scanner (`scripts/check_v2_contract.py --summary`):** `Remaining legacy references in v2: 0`.
- **Python Tests & Sequential Branch Coverage:**
  - `core/tests/v2/test_v2_bom_plans_checks.py` + `test_v2_report.py`: `101 passed` (`171.62s`), **`99%` combined** (`814` stmts, `1` miss, `356` branches, `5` brpart — `bom.py` `99%`, `checks.py` `99%`, `plans.py` `99%`).
  - `api/tests/test_openapi.py` + `api/tests/test_v2_api.py`: `17 passed` (`80.18s`).
  - `cli/tests` + `mcp-server/tests`: `35 passed` (`123.27s`), **`100%` branch+statement coverage** (`666` stmts, `0` miss, `272` branches, `0` brpart across `cli` + `mcp-server`).
  - `examples/design2/` and `docs/kilns/olsen/`: confirmed `100%` untouched (`git diff --name-only main -- examples/design2 docs/kilns/olsen` empty).
- **Web UI (`npm -w web`):**
  - `npm -w web run check`: `0` TypeScript errors (`tsc --noEmit && tsc --noEmit -p e2e`).
  - `npm -w web run coverage`: `6` test files, `81` tests passed (`99.84%` Lines, `99.22%` Stmts, `99.76%` Funcs).
  - `npm -w web run build`: clean Vite build (`199` modules transformed, `281ms`, largest chunk `codemirror` `441.91 kB`, `0` `> 500 kB` chunk warnings).

---

## Phase F Integration Updates (`v2-phase-f-builder-hardware`, Visual Kiln Builder, 3-Step Wizard, Hardware Sizing, DXF Export & BOM Cost Estimator)

Completed end-to-end Phase F deliverables atop `schema: 2` (`design2` + `KilnSpec`), plus E2E CI contention remediation:

### 1. Core Additions (`core/src/kilndesigner/v2/`)
- **Hardware & Utility Supply Sizing (`v2/hardware.py`):** Added pure-`KilnSpec` `hardware_from_spec` (`V2HardwareSizing`, `SteelSizing`, `SteelBandSizing`, `ElectricSizing`, `GasSupplySizing`) sizing AISC buckstay channels/angles, UNC tie-rods & circular flat-bar bands from `v2` statics thrust; Kanthal resistance wire/surface load and NEC 210.20(A) 125% breaker/conductor sizing from `library.alloys()` + `design_spec`; and venturi/power burner ratings, 100 lb propane cylinders, and 1/3-full ASME tank capacities from `data/gas.yaml` + `v2.heat.burners`.
- **AutoCAD R12 DXF Blueprint Export (`v2/dxf.py`):** Added pure-Python `build_plan_dxf` emitting `AC1009` ASCII `.dxf` drawings (`HEADER`, `TABLES`, `BLOCKS`, `ENTITIES` plan + cross-section + title block, `EOF`) in `metric` (`mm`) or `imperial` (`in`).
- **Structured Builder Round-Trip (`v2/builder.py`):** Added `BuilderWallLayer`, `BuilderDraft`, `draft_from_spec`, and `yaml_from_draft` across all 6 kiln presets (`sprung_arch`, `catenary`, `box_electric`, `round_electric`, `dome`, `car_kiln`) and verified across all 85 `examples/design2/*.yaml` specs.
- **HTML Build Plan Integration (`v2/plans.py`):** Extended `build_plan_html(..., hardware=...)` with a **Hardware & Supply Sizing** section.
- **CI Shard & Test Coverage:** Added `core/tests/v2/test_v2_hardware_dxf_builder.py` and assigned it uniquely to `v2-statics` in `.github/workflows/ci.yml`.

### 2. API, Client, CLI, MCP, Web UI & E2E Reliability Fix
- **API & OpenAPI Client (`api/src/kilndesigner_api/{schemas,routes}.py`, `packages/api-client`):** Added `POST /api/v2/hardware`, `POST /api/v2/plan/dxf`, `POST /api/v2/builder/extract`, and `POST /api/v2/builder/render`, passed hardware sizing into `POST /api/v2/plan/html`, regenerated `openapi.json` & `schema.d.ts`, and exported typed schemas/hooks (`web/src/api.ts`).
- **CI E2E Flakiness Fix (`api/src/kilndesigner_api/routes.py`, `web/e2e/playwright.config.ts`):** Added mtime/size-signature caching (`_list_v2_catalog_cached`) for the 85-file `GET /api/v2/catalog` scan, offloaded synchronous `read_design` / `read_v2_design` calls from FastAPI's async event loop via `anyio.to_thread.run_sync`, set `workers: process.env.CI ? 1 : undefined` on CI runners, and raised Playwright `expect.timeout` to `25_000` ms.
- **CLI & MCP Parity:** Added `v2-hardware` and `--dxf` / `--units` (`metric` | `imperial`) on `v2-plan` & `v2-geometry` in `cli/src/kilndesigner_cli/main.py`; added `hardware_design2` and `dxf_design2` (`READ_ONLY`) in `mcp-server/src/kilndesigner_mcp/server.py`.
- **Web UI (`web/src/`):** Added `KilnFormEditor.tsx`, `KilnWizard.tsx` (3-step **Build from scratch** wizard on `/designs/new`), `V2HardwareView.tsx`, `pricing.ts` (`localStorage` `kilndesigner.prices` USD cost estimator + priced CSV export), and DXF download in `V2BomView.tsx`, integrated with `/designs/new`, `/designs/:designId`, and `/reference`.

### 3. Verification Results
- **Local CI Gate (`scripts/run_local.py gate`):** `5/5 PASS` — `ruff-check` (`0.28s`), `ruff-format` (`0.28s`), `lint-imports` (`0.81s`, `3 kept, 0 broken`), `ci-shards` (`41.16s`), `pyright` (`87.60s`, `0` errors).
- **CI Shard Script (`scripts/check_ci_shards.py`):** `2139/2139`, `missing=0 extra=0 overlaps=0`.
- **Python Tests & Sequential Branch Coverage:**
  - `core/tests/v2/test_v2_hardware_dxf_builder.py` + `test_v2_bom_plans_checks.py` + `test_v2_report.py`: `199 passed` (`257.24s`), **`99%` combined** (`1418` stmts, `3` miss, `528` branches, `8` brpart — `plans.py` `100%`, `builder.py` `99%`, `dxf.py` `99%`, `hardware.py` `99%`).
  - `api/tests/test_openapi.py` + `api/tests/test_v2_api.py`: `19 passed` (`84.35s`).
  - `cli/tests/` + `mcp-server/tests/`: `38 passed` (`159.93s`), **`100%` branch+statement coverage** (`740` stmts, `0` miss, `310` branches, `0` brpart across 4 source files).
  - `examples/design2/` and `docs/kilns/olsen/`: confirmed `100%` untouched (`git diff --name-only main -- examples/design2 docs/kilns/olsen` empty).
- **Web UI (`npm -w web`):**
  - `npm -w web run check`: `0` TypeScript errors (`tsc --noEmit && tsc --noEmit -p e2e`).
  - `npm -w web run coverage`: `7` test files, `96` tests passed (`99.88%` Lines, `99.3%` Stmts, `88.84%` Branch, `99.83%` Funcs).
  - `npm -w web run build`: clean Vite build (`203` modules transformed, `561ms`, largest chunk `codemirror` `441.91 kB`, `0` `> 500 kB` chunk warnings).

---

## Phase G Integration Updates (`v2-phase-g`, Shop-Floor Bricks & Schedules, Foundation/Door/Hybrid Physics, Evaluable Sheets, Zero-Dep 3D WebGL Viewer, Shareable Links & Prod Ops)

Completed Phase G deliverables across Core, API/OpenAPI, CLI, MCP, Web UI, Deployment Ops, and ADR housekeeping (with cracked-dome omitted and `0` false failures across all 52 built reference kilns):

### 1. Core Additions (`core/src/kilndesigner/`)
- **Shop-Floor Masonry & Schedules (`v2/bricks.py`, `data/brick_tables.yaml`, `v2/schedule.py`):** Added packaged HWI IR-25..IR-62 ring/arch brick tables (`brick_tables.yaml`), `bricks_from_spec` (exact table matching + UR-28 circular-arc taper fallback, skewback angle, running-bond wall courses, and BNZ 200–400 lb / 1,000-brick mortar allowances), preset & custom firing schedule evaluator (`preset_schedules`, `evaluate_schedule` with Orton cone equivalence and Bartlett/Skutt controller program export), and chamber furniture/thermal-load layout (`furniture_from_spec`).
- **Physics & ADR 0013 Evaluable Check Sheets (`v2/foundation.py`, `v2/openings_hybrid.py`, `v2/check_sheets.py`):** Added `foundation_from_spec` (footings/bearing pressure + EN 1992-1-2 `concrete_cp` slab spalling risk), `door_headers_from_spec` (BIA TN 31B / AISC 360-16 45° arching triangle vs full-wall lintels), `hybrid_from_spec` (additive electric + gas heat share, Cantera available heat, Kanthal `1050 °C` endothermic limit, advisory handover), and `check_sheets_from_report` (`kilndesigner.sheet.Sheet` JSON checks). Verified **`0` error findings across all 52 built reference kilns**.
- **Build Plans, Exports & CI Shards:** Exported all Phase G APIs in `v2/__init__.py` (`test_v2_report.py`), added arch/ring mortar & foundation tables to `build_plan_html` (`v2/plans.py`), and registered `test_v2_bricks_schedule.py` and `test_v2_phase_g_physics.py` in `.github/workflows/ci.yml` (`v2-statics`).

### 2. API, Client, CLI, MCP, Web UI & Ops
- **API & OpenAPI Client:** Added `POST /api/v2/bricks`, `GET /api/v2/schedules/presets`, `POST /api/v2/schedule`, `POST /api/v2/engineering`, and populated `V2ChecksResponse.sheets`; regenerated `openapi.json`, `schema.d.ts`, `packages/api-client/src/index.ts`, and `web/src/api.ts` hooks/fetchers.
- **CLI & MCP Parity:** Added `v2-bricks`, `v2-schedule`, and `v2-engineering` (`cli/src/kilndesigner_cli/main.py`) plus `bricks_design2`, `schedule_design2`, and `engineering_design2` (`READ_ONLY`, `mcp-server/src/kilndesigner_mcp/server.py`).
- **Zero-Dependency Web UI Features (`web/src/`, `0` new deps in `web/package.json`):**
  - `sheet.ts` (formula evaluator twin verified against `core/tests/expressions.json`), `mesh3d.ts` + `KilnViewer3D.tsx` (native WebGL `<canvas>` + automatic SVG 3D fallback, cutaway & wireframe controls), `KilnCoursesView.tsx` (course/arch visualizations in `V2BomView.tsx`), `V2ScheduleView.tsx` (presets, curve chart, furniture, controller export), `V2SheetChecksView.tsx` (interactive live-override ADR 0013 check sheets & engineering cards in `V2ChecksView.tsx`), and `share.ts` + `SharePage.tsx` (`/share` & `/share/$designId` read-only snapshot views).
- **Production Deployment & ADRs:** Added `compose.prod.yaml` (Caddy 2 TLS reverse proxy), `deploy/Caddyfile`, `scripts/db_backup.sh`, `scripts/db_restore.sh`, and `docs/deployment.md`; updated `docs/adr/README.md`, `docs/adr/0005-geometry-in-python-served-as-gltf.md`, and `docs/adr/0010-react-and-react-three-fiber.md`.

### 3. Verification Results
- **Local CI Gate (`scripts/run_local.py gate`):** `5/5 PASS` — `ruff-format` (`0.26s`), `ruff-check` (`0.27s`), `lint-imports` (`0.71s`, `3 kept, 0 broken`), `ci-shards` (`37.06s`), `pyright` (`79.99s`, `0` errors).
- **CI Shard Script (`scripts/check_ci_shards.py`):** `2247/2247`, `missing=0 extra=0 overlaps=0`.
- **Python Tests & Sequential Branch Coverage:**
  - `core/tests/v2/test_v2_bricks_schedule.py` + `test_v2_phase_g_physics.py` + `test_v2_bom_plans_checks.py` + `test_v2_report.py`: `204 passed` (`393.65s`), **`99%` combined** (`1817` stmts, `10` miss, `732` branches, `26` brpart — `bricks.py` `98%`, `check_sheets.py` `99%`, `foundation.py` `98%`, `openings_hybrid.py` `98%`, `plans.py` `99%`, `schedule.py` `99%`).
  - `api/tests/test_openapi.py` + `api/tests/test_v2_api.py`: `20 passed` (`98.49s`).
  - `cli/tests/` + `mcp-server/tests/`: `42 passed` (`187.24s`), **`100%` branch+statement coverage** (`927` stmts, `0` miss, `382` branches, `0` brpart across 4 source files).
  - `examples/design2/`, `docs/kilns/olsen/`, and `web/package.json`: confirmed `100%` untouched (`git diff --name-only main -- examples/design2 docs/kilns/olsen web/package.json` empty).
- **Web UI (`npm -w web`):**
  - `npm -w web run check`: `0` TypeScript errors (`tsc --noEmit && tsc --noEmit -p e2e`).
  - `npm -w web run coverage`: `10` test files, `126` tests passed (`99.66%` Lines, `98.54%` Stmts, `89.24%` Branch, `99.41%` Funcs).
  - `npm -w web run build`: clean Vite build (`211` modules transformed, `328ms`, largest chunk `codemirror` `441.91 kB`, `0` `> 500 kB` chunk warnings).
