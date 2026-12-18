# Review of v2 Tools & Processes After Resolved CAD / Odd Shapes / Hardware Progress

**Date:** 2026-12-17  
**Scope:** Engine `kilndesigner.v2` (`core/src/kilndesigner/v2/`), brick-by-brick CAD (`kilndesigner.resolved`), modeling scripts (`scripts/`), CLI (`cli/`), API (`api/`), Web workbench (`web/`), and MCP server (`mcp-server/`).

---

## 1. Current State Inventory

- **Clean v1 isolation & benchmark bar:**
  - `scripts/check_v2_contract.py` reports **`0` remaining legacy v1 references** across `v2`.
  - Six `v2.spec` adapters (`v2/heat/burners.py`, `v2/heat/fem25d.py`, `v2/heat/from_spec.py`, `v2/heat/setting.py`, `v2/heat/stacked.py`, `v2/statics/from_spec.py`) drive **52 / 52** reference firing benchmarks (`v2/benchmarks.py`).
  - `309 / 408` `KilnSpec` fields are currently read by those six adapters (`99` fields remain unwired there).
- **Rich resolved CAD catalog (`schema: 3`) alongside `design2` (`schema: 2`):**
  - `resolved/surface.py` maps **`57` `RESOLVED_TO_DESIGN2` entries** across **17 kiln kinds** (`bizen`, `box-electric`, `box-gas`, `catenary`, `chamber-kiln`, `climbing`, `crossdraft`, `downdraft-fuel`, `fast-fire`, `groundhog`, `multi-directional`, `phoenix`, `round-downdraft`, `round-electric`, `round-fuel`, `round-open`, `tube-kiln`, `updraft-box`, `updraft-car`, `vault-updraft`).
  - Complex vernacular shapes (catenary vaults, oval/teardrop/ogive tube kilns, subterranean groundhogs, tatami-brick Japanese climbing kilns, castable slabs/arches, doors, structural ironwork, and burner plumbing trains) are now faithfully modeled at single-brick resolution in OpenCascade (`resolved/laid.py`, `resolved/bricks.py`).
- **Surface exposure (`19` MCP tools, API, CLI, Web):**
  - API (`/api/v2/*`), CLI (`kilndesigner`), Web workbench, and `mcp-server/src/kilndesigner_mcp/server.py` already expose `v2` statics, heat, transient firing, 2D preview, DXF/SVG/HTML plans, BOM, brick schedules, firing schedules/furniture, hardware, foundation/door/hybrid engineering, checks, and `schema: 3` CAD viewing/synthesis (`list_resolved_models`, `resolved_detail`).

---

## 2. Key Findings, Gaps & Recommended Consolidations

### Gap A — Duplicated Engineering Calculations & Split Feature Sets (`v2` vs. `resolved`)
The two engines recently grew complementary capabilities that are not yet shared:

| Capability | Present in `v2` (`schema: 2`) | Present in `resolved` (`schema: 3`) | Impact / Opportunity |
|---|---|---|---|
| Structural ironwork | `v2/hardware.py` (`_STRUCTURAL_SECTIONS`, `_UNC_TIE_RODS`, `_STEEL_BAND_BARS`, HWI 12,000 psi) | `resolved/steel.py` + `resolved/ironwork.py` (`steel_yield_factor`, `check_buckstay_frame`, `check_hoop_band`, `steel_cut_list`) | Same AISC tables & 12,000 psi limit duplicated twice; **`v2` lacks A36 elevated-temp yield derating**, while **`resolved` lacks BOM integration for tie rods/springs**. |
| Doors & closures | `v2/openings_hybrid.py` (BIA TN 31B / AISC 360-16 lintel sizing) | `resolved/doors.py` (hinge pin shear, frame moment, weld length, overhead trolley I-beam, bricked setback, gaskets) | **`v2` checks lintels above masonry openings but never checks hinged/trolley door hardware or gaskets**; **`resolved` does not run BIA TN 31B lintel sizing**. |
| Burner & gas plumbing | `v2/hardware.py` (gas orifice curves, cylinder/tank vaporization via `gas.yaml`) | `resolved/plumbing.py` (Dayton 1TDT8 blower P-Q, Air-in-RUN vs. BRANCH tee K, NFPA 54 pipe sizing, >787 °F galvanized check, Tier-2 interlocks, `pressure_in_wc`) | **`v2` cannot size blower ductwork, NFPA 54 headers, or check galvanized hazards / interlocks**; **`resolved` gas kilns lack NEC / electrical control supply sizing**. |
| Electrical & foundation | `v2/hardware.py` (NEC 210.20(A) breaker & Cu conductor sizing), `v2/foundation.py` (ACI 318/TMS spalling & thermal gradient) | Electric kilns size Kanthal coils (`resolved/elements.py`) and aluminum/tube stands (`round_electric.py`), no NEC breaker/wire check or floor-slab spalling check | **Bring NEC branch-circuit sizing and `v2/foundation.py` floor spalling checks into `resolved` reports**. |
| Firing schedule & furniture | `v2/schedule.py` (ramp/hold cones, shelf load/bending, furniture layout) | Each kiln specifies setting load; no Cone-schedule/ramp checker | **Reuse `v2/schedule.py` directly from `resolved` reports** via `KilnSpec` bridge or shared inputs. |

**Recommendation:** Extract pure, geometry-agnostic physics/standards helpers (`AISC` sections, HWI allowable stress, A36 yield derating, NFPA 54 tables, Dayton blower curve, NEC 210.20(A), BIA TN 31B lintels) into shared engine modules (e.g., `kilndesigner/codes/` or `v2/hardware.py` helpers imported cleanly under `import-linter`) so `v2` and `resolved` stay single-sourced.

---

### Gap B — `v2/bom.py` & `v2/bricks.py` Estimate From 2D Shells While `resolved` Already Lays Actual Bricks
- `v2/bom.py` (`1,100` lines) and `v2/bricks.py` (`1,005` lines) compute wall areas and 9×4.5×2.5 brick counts analytically (`BRICK_VOLUME_M3`, `1.10` waste, HWI ring/arch taper tables + UR-28 fallback) from `v2/geometry.py` (`GeometryPreview`).
- Meanwhile, **`57` resolved models already build the exact solid brick-by-brick courses in OpenCascade** (`laid.py`, `bricks.py`), including half-bats, skewbacks, tatami-sized bricks, castable pours, custom tube stations, and steel cut lists (`ironwork.steel_cut_list`).
- **Recommendation:**
  1. When a resolved `schema: 3` CAD model is available for a catalog/synthesized kiln (or linked via `RESOLVED_TO_DESIGN2`), allow `/api/v2/bom` and `/api/v2/bricks` (and Web **BOM & Build Plan** / **Masonry Courses**) to merge or compare **exact OpenCascade part/cut counts and `steel_cut_list`** alongside the `v2` analytical estimate.
  2. Run a parity benchmark comparing `v2/bom.py` brick & castable totals against the `57` resolved solids to tune `v2` analytical waste factors on odd shapes (catenaries, domes, sloped tubes, and tatami walls).

---

### Gap C — `99 / 408` Unwired `KilnSpec` Fields & Design2/Resolved Schema Drift
- `scripts/check_v2_contract.py` shows `309 / 408` fields wired in the six core `v2.spec` adapters (`~24%` unwired).
- Recent additions (`Door` hardware/gaskets in `resolved`, `PlumbingConfig` burner plumbing, `TrackRail` car tracks, `tatami` brick geometry, `castable` mix batches) live in `design2` / `resolved` YAML or `KilnSpec` fields with uneven wiring across `v2/hardware.py`, `v2/bricks.py`, and `v2/openings_hybrid.py`.
- **Recommendation:** Run an automated field-usage inventory over all `99` unwired `KilnSpec` fields, categorizing each as: (a) wire into `v2/hardware.py`, `v2/bom.py`, `v2/bricks.py`, or `v2/heat/setting.py`, (b) intentionally metadata-only (exempt cleanly in `check_v2_contract.py`), or (c) deprecate.

---

### Gap D — 2D/3D Geometry Preview (`v2/geometry.py` & `v2/dxf.py`) vs. OpenCascade B-Rep (`resolved/drawing.py`)
- `v2/geometry.py` is `3,200` lines and `v2/dxf.py` is `957` lines of analytical 2.5D polygon/section reconstruction. It excels at **sub-second live preview & DXF export** when editing arbitrary `schema: 2` YAML in the workbench.
- However, duplicating complex 3D forms (`sacred`/`odd` asymmetrical arches, tatami offsets, battered outer walls, multi-chamber stepped tunnels, car rails, blower trains) in analytical 2D math risks drift from OpenCascade solids.
- **Recommendation:**
  1. Keep `v2/geometry.py` explicitly scoped as the **fast interactive preview + freeform `schema: 2` estimator** (no need to re-implement every odd OpenCascade brick joint in TypeScript/2.5D polygons).
  2. Add direct **OpenCascade-to-DXF export** on `resolved/drawing.py` section/plan `cut()` wire loops so `schema: 3` kilns export dimensionally exact R12 DXF sheets directly from the 3D B-Rep.

---

### Gap E — Partial Synthesis Coverage (`4 / 17` Resolved Kinds) & MCP/CLI/Builder Parity
- `resolved/synthesize.py` (`980` lines) currently synthesizes only **`4` of `17` resolved kinds** (`box-electric`, `catenary`, `groundhog`, `crossdraft`). Common studio types — `round-electric`, `box-gas`, `updraft-box`, `updraft-car`, and `downdraft-fuel` — still synthesize `schema: 2` only unless manually authored in `schema: 3`.
- `mcp-server/src/kilndesigner_mcp/server.py` exposes `19` `@mcp.tool` functions, largely centered on `schema: 2` (`design2`), with only `list_resolved_models` and `resolved_detail` for `schema: 3`. Neither `synthesize_resolved` nor `resolved` CAD overlap/plumbing/ironwork verification tools are exposed to MCP or `cli` (`kilndesigner`), while API `/api/v2/synthesize/resolved` already exists!
- Similarly, `v2/builder.py` (`BuilderDraft`) has `6` presets targeting `schema: 2` YAML only, without an optional "upgrade / export to `schema: 3` brick CAD" bridge.
- **Recommendation:**
  1. Expand `resolved/synthesize.py` to cover **`round-electric`**, **`box-gas`**, **`updraft-box`**, and **`updraft-car`** (with `doors`, `ironwork`, and `plumbing` wired by default).
  2. Add MCP & CLI parity for `synthesize_resolved`, resolved CAD checks (overlaps, connectivity, cut list, door mechanics, burner plumbing hydraulics), and OpenCascade B-Rep DXF export.

---

### Gap F — Script Monolith & Validation Feedback Loop
- `scripts/modeling/performance_study.py` has grown to **`34,384` lines** in one module, making maintenance and targeted execution harder.
- `scripts/check_ci_shards.py` existed locally (and inside `scripts/run_local.py`), so shard mismatches were not automatically enforced in CI on PRs until wired into `.github/workflows/ci.yml`.
- We lack a continuous **cross-model parity suite** checking that for all **`57` paired models**, `v2` (`KilnSpec`) and `resolved` agree on interior volume, wall thickness, thermal loss, and brick counts within defined tolerances.

---

## 3. Prioritized Next Steps

1. **P0 — Safeguards & Quick Parity Wins**
   - Keep `check_ci_shards.py` running in CI `lint` on every PR.
   - Add a fast cross-engine parity test across representative `RESOLVED_TO_DESIGN2` pairs verifying volume, loss, and brick-count agreement (`v2` vs. `resolved`).
   - Expose `synthesize_resolved` and resolved hardware/door/plumbing reports in `kilndesigner_mcp` and `kilndesigner_cli`.
2. **P1 — Unify Shared Engineering Codes & Exact BOM**
   - Consolidate steel (`steel.py`/`ironwork.py` <-> `v2/hardware.py`), door hardware & lintels (`doors.py` <-> `v2/openings_hybrid.py`), and burner plumbing (`plumbing.py` <-> `v2/hardware.py`).
   - Wire exact OpenCascade brick/cut counts & steel cut lists into BOM/Build Plan responses when a `schema: 3` model is linked.
   - Audit & classify the remaining `99` unwired `KilnSpec` fields.
3. **P2 — Expand Synthesis, Direct B-Rep DXF, & Modularize Studies**
   - Add `round-electric`, `box-gas`, `updraft-box`, and `updraft-car` generators to `resolved/synthesize.py`.
   - Export R12 DXF directly from `resolved/drawing.py` B-Rep `cut()` contours.
   - Split `scripts/modeling/performance_study.py` into focused wave/sweep modules under `scripts/modeling/`.
