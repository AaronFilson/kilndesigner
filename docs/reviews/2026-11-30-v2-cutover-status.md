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
| `examples/design2/` reference sweep | **`52/52` reference kilns, `0` faults** | `statics-spec` `PASS=8 REFUSED=44 FAIL=0`, `setting-spec` `PASS=28 REFUSED=24 ERROR=0`, `draft-path-spec` `PASS=11 REFUSED=41 ERROR=0` |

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
- **3 import-linter contracts (`3 kept, 0 broken` in `pyproject.toml`):**
  1. Engine never imports a surface (ADR 0002).
  2. `kilndesigner.design2` never imports engine (save `units` and `design2.translate -> model`), surface, or DB modules (ADR 0018).
  3. Pure `v2` contract/adapter modules (`v2.spec`, `v2.report`, `v2.errors`, `v2.sources`, `v2.hot`, `v2.heat.{constants,setting,from_spec,stacked}`, `v2.statics.from_spec`) never directly import `model`, `designfile`, or `v1` physics modules (`heatloss`, `simulation`, `target`, `slow`, `gas`, `electric`, `fire`, `hybrid`, `frame`, `vault`, `band`).

### 4. Surfaces Consuming `design2` & `v2.design_spec`
- **CLI (`kilndesigner_cli`):** `v2-check` and `v2-design` (`cli/src/kilndesigner_cli/main.py`).
- **API (`kilndesigner_api`):** `GET /api/v2/examples`, `POST /api/v2/check`, `POST /api/v2/design` (`api/src/kilndesigner_api/routes.py`, plus regenerated TypeScript client in `packages/api-client`).
- **MCP (`kilndesigner_mcp`):** `list_design2_examples`, `get_design2_example`, `validate_design2`, `analyze_design2` (`mcp-server/src/kilndesigner_mcp/server.py`).
- **Web UI (`@kilndesigner/web`):** `/v2` route (`V2Explorer` in `web/src/pages/V2Explorer.tsx` and factual no-flags `V2ReportView` in `web/src/components/V2ReportView.tsx`).

---

## Remaining Cutover Checklist (Retiring `v1` Heat Physics & `examples/olsen/`)

To delete `heatloss`, `simulation`, `target`, `slow`, `fire`, `hybrid` (plus physics halves of `gas`/`electric`, `design2.translate`, and the `53` legacy files in `examples/olsen/`), the following concrete steps remain:

- [ ] **1. Decouple remaining kept `core/` modules from `v1` heat modules:**
  - `shell.py`, `castable.py`, `foundation.py`, `band.py`, `movement.py`, `firebox_parts.py`, and `hardware.py` (`BURNER_PORTS`/`kiln_top_in`) are now isolated behind `kilndesigner.thermal_bridge` (`100%` branch coverage); only `frame.py` still imports `heatloss` / `kiln_top_in` directly among kept modules.
  - Migrate `firing_holes.py`, `openings.py`, `frame.py`, `bom.py`, and `hardware.py` off `kilndesigner.gas` / `kilndesigner.electric` / `kilndesigner.fire` (`kiln_top_in` -> `v2.heat.constants`; burner/element sizing metadata separated from `v1` heat physics).
  - Retire or migrate `plans.py`, `report.py`, and `results.py` off `hybrid`, `simulation`, `target`, `heatloss`, `fire`, `gas`, `electric` onto `V2Report` / `v2.heat.firing.Firing` Parquet serialization.
- [ ] **2. Cut remaining legacy surface entry points and worker over to `v2`:**
  - **CLI (`cli/src/kilndesigner_cli/main.py`):** migrate or retire legacy `report`, `simulate`, `slow`, `target` commands that import `simulation`, `slow`, `target`.
  - **API & Worker (`api/src/kilndesigner_api/{routes,tasks}.py`, `worker/src/kilndesigner_worker/main.py`):** migrate `run_build` / `run_simulation` and `/designs/*`, `/simulations/*` off `v1` `Kiln`, `simulation`, `slow`, `gas` onto `design2` + `v2` async execution (including firing-time timeout/progress handling).
  - **MCP (`mcp-server/src/kilndesigner_mcp/server.py`):** retire legacy `v1` simulation tools alongside `*design2*`.
  - **Web UI (`DesignForm.tsx`, `DesignPage.tsx`, `ReportView.tsx`, `FiringPanel.tsx`, `SlowFiringPanel.tsx`):** cut `/designs/*` editing/reporting flows off `v1` `DesignForm` and `ReportView` onto `design2` and `V2ReportView` (including firing series & band charts).
- [ ] **3. Remove transitional `model.py` links inside `v2/`:**
  - Port remaining legacy callers/tests of `v2/heat/{chamber,draft,kiln,paths,zone}.py` and `v2/statics/{cross_vault,dome,frame,kiln,row,sail,section,spread}.py` to `KilnSpec`, remove `kilndesigner.model` imports from `v2/`, and tighten Contract 3 in `pyproject.toml` to `allow_indirect_imports = false`.
- [ ] **4. Expand 52-kiln `from_spec` coverage & complete parity sign-off:**
  - Resolve remaining `from_spec` `REFUSED` cases across the 52 reference kilns where `examples/design2/` facts and geometry already support modelling (without fabricating unprinted inputs), and sign off `v2` vs `v1` parity on all active user workflows.
- [ ] **5. Delete `v1` heat physics, `design2.translate`, and `examples/olsen/`:**
  - Migrate all remaining test/fixture dependencies off the `53` files in `examples/olsen/` onto `examples/design2/` (`85` files).
  - Remove `kilndesigner.design2.translate` (and the `ignore_imports` exception in Contract 2 of `pyproject.toml`) once `model.py` is no longer needed.
  - Delete `heatloss.py`, `heatloss_checks.py`, `simulation.py`, `target.py`, `slow.py`, `fire.py`, `fire_checks.py`, `hybrid.py`, `wood.py`, the physics halves of `gas.py`/`electric.py` (and `gas_checks.py`/`electric_checks.py`), and the corresponding legacy `core/tests/` (`core-v1` shard).
