# 17. Engine v2: heat and statics rebuilt from first principles on the reference kilns

- **Status:** accepted
- **Date:** 2026-11-09
- **Survey:** The software survey reported on 2026-11-09
  (`docs/research/statics-software.md`, with pairs of tools in `statics-combinations.md`); the
  statics design starts from it.

## Context

The user asked for the heat and static-forces engine to be rebuilt from Olsen's reference kilns
(*The Kiln Book*, 4th ed.). Every one of them was built and fired, and many print how much energy
and time a firing took. (2026-11-18: all but one. `olsen-two-chamber` is Olsen's proposed
improvement of Kitade's kiln, pp.202 and 206, never built (the owner, 2026-11-17 and
2026-11-18). It is out of the reference set and kept as a design; the 52 built kilns are the set,
`docs/planning/11-17-26-inputs.md` §8.)

The first pass is in three places:
- `docs/engine-v2/problem-set.md`;
- `core/tests/v2/reference_kilns.yaml`: what the book prints about each of the 53 kilns, with its
  page and status (52 since 2026-11-17, decision 17);
- `docs/research/engine-v2-negative-cases.md`.

It found:

- **v1 simulates only the 15 gas and electric kilns.** It refuses the 38 wood, coal and oil
  kilns, which hold most of the book's fuel figures (problem set §8).
- **v1's statics is too permissive, as well as too strict in places.**
  - It has no ring check on a roof arch across the width.
  - A dome too thin to stand gets only an info note.
  - `buttressed: true` is taken on trust.
  - Three Olsen kilns altered past a published collapse limit were reported to pass it (negative
    cases §3; not re-run).
- **The physics reviews rank v1's other weaknesses**
  (`docs/reviews/2026-11-physics-review-heat.md`, `-structure.md`):
  - heat: one lumped chamber temperature; flue gas taken at the chamber's temperature; fixed
    excess air; draft without losses; a steady ground;
  - statics: a fixed hinge line; cold-only catenary feet and end walls; one expansion rate for
    every material.

The user, on v1's warnings and errors: "these have been so wrong for the whole time".

## Decisions (the user, 2026-11-09)

### The engine

1. **v2 replaces v1 now.** In the user's words: "all tests are invalid until it is rebuilt".
   - v1's tests no longer count as evidence that the engine is right.
   - v1's code stays in the tree only so the CLI, API, web and MCP server keep running until v2
     can stand in.
   - No more work goes into v1's physics. The radiation coupling planned for v1
     (`docs/planning/11-09-26.md` §G part 2) is dropped.
2. **Engine v2 is the focus until it works as a whole.**
3. **No flags until it's done.** v2 computes and reports numbers, each with its working
   (`kilndesigner.working`). It raises no error or warning on any kiln until the engine is
   complete and validated. The levels are then designed afresh.
4. **First principles, nothing fitted.**
   - Every quantity comes from physics and sourced data.
   - Nothing is calibrated to the reference kilns: they only validate.
   - A quantity no source gives is carried as a stated band.

### Order

5. **Statics first**, once the software survey (`docs/research/statics-software.md`) reports. The
   heat model follows.

### Statics

6. **Start over.** The first draft's statics design (thrust lines and wall blocks as linear
   programs, and its error and warning levels) is set aside until the survey reports.
7. **Walls and buttresses are computed, not trusted.**
   - Whatever holds a wall is modelled, and its equilibrium worked out: another wall, the next
     chamber, an earth bank or a frame.
   - That gives the resultant's place in each base and the friction each bed joint needs.
   - In the user's words: "this should not be hard".
   - `buttressed: true` no longer stands in for the check.

### Heat

8. **The gas path, not a flue-loss figure.** The combustion gas gives up much of its heat in the
   chamber before it leaves. How much is worked out along its path; it is not taken as a
   flue-loss fraction at the chamber's temperature.
9. **Excess air from the air intakes and the draft.** λ is worked out from the fireboxes' air
   intakes, sized from the reference material on them, and from the draft. It varies through the
   firing, and many kilns are fired in reduction (λ < 1).
10. **Radiation between faces goes into v2 only.** It uses:
    - `thermal/radiation.py`: view factors and the grey enclosure;
    - the hot-face emissivities in `docs/research/radiation-exchange.md` §5, extrapolated past
      their measured range (the user's decision, recorded there in §5.5);
    - gas radiation (§6), once its correlations are in hand.
11. **The ware load is required.** No heat result without a load in the design.
12. **Each kiln's own fuel.** The fuel is matched to the kiln: the wood species or coal it
    burned, with that fuel's composition and heating value looked up from a source.
13. **Burners are sized, not assumed.** Where the book gives a choice, the engine picks the
    burner that sizes best from the burner charts, the spacing and the gas system. Olsen's kits,
    for example, use the Gas Appliance MR-750 or MR-100 (p.222).

### The reference data

14. **Olsen's kits are sized as stacking space** (pp.169–170, p.173). Their design files are to be
    resized from it; today they take that volume as the whole chamber.
15. **Tobe's "40 tons of wood"** (p.90) is for the whole kiln.
16. **The No. 32 orifice passage** (pp.220–221) is the book's general example of orifice sizing,
    not the kit 24's burner.

### Validation

17. **The bar v2 must meet:**
    - the book's printed figures fall inside v2's bands, carried from the uncertainty of the
      inputs;
    - every must-fail case, N1–N6 (`docs/research/engine-v2-negative-cases.md` §6), fails in the
      numbers;
    - all 52 reference kilns as built stand. (53 until 2026-11-17: the owner took out Olsen's
      two-chamber kiln, pp.202, 206, his proposed improvement of Kitade's, which the book doesn't
      say was built. It stays as a design, `examples/olsen-two-chamber.yaml`;
      `docs/planning/11-17-26-inputs.md` §8.)

    **Amended (the owner, 2026-11-17): a reference kiln's own unknowns are worked back from it
    standing.** "The reference kiln is truth. Whatever it was made of, it took the temp and the
    pressure, so work backwards to find the properties." Where a kiln's verdict turns on a
    property of its own material that no source can give (a historic kiln's hot crushing
    strength), the kiln having stood gives it:
    - the least value at which v2 finds the kiln standing, recorded as **inferred**, with the
      geometry it holds for;
    - not a withheld verdict, and no search for a printed value.
    Decision 4 still holds for the engine: its physics and its sourced data aren't fitted to the
    reference kilns. Only that kiln's own unknown property is inferred, and only from it standing.
    Tobe's hot strength is the first case (`docs/planning/11-17-26-inputs.md` §12).

## The heat model's starting design

Carried from the first draft and amended by the decisions above. Each part is sourced before it
is built.

| Part | Method | Source | Status |
|---|---|---|---|
| H1 Zones in series | a well-stirred zone per chamber or tube segment, from the firebox to the chimney; the gas leaves each zone at that zone's temperature | Hottel's well-stirred furnace (heat review #2; Hottel and Sarofim 1967, not read) | an open source is needed first |
| H2 Combustion | equilibrium products at the local λ, their enthalpy carried along the path | Cantera, GRI-Mech 3.0 thermodynamics (ADR 0012) | NASA polynomials, 200–3500 K |
| H3 Fuels | each kiln's own fuel (decision 12) | to be looked up for each kiln | – |
| H4 Unburnt fuel in reduction | equilibrium CO and H₂ below λ 1; soot not counted | `cantera-tespy-review.md` §2 | equilibrium, as ADR 0012 |
| H5 Radiation between faces | the grey enclosure with exact view factors | `thermal/radiation.py`; `radiation-exchange.md` §1–3 | box, sprung arch and sail dome; other shapes refused |
| H6 Gas radiation | Hottel's framework, mean beam length | `radiation-exchange.md` §6 (Lienhard §10.5; Alberti et al.) | the correlations are still to get |
| H7 Hot emissivities | each face's material, at its own temperature | `radiation-exchange.md` §5 | extrapolated past the measured range (the user's decision), said so in the working |
| H8 Walls | v1's transient wall per face, k(T) and c_p(T); edge and corner shape factors | ADR 0015; Incropera Table 4.1 (to read) | – |
| H9 Ground | two-dimensional transient soil under a grounded floor | Kiva's method (`energyplus-review.md` §5) | – |
| H10 Ware | a node per zone with c_p(T), and its lag; the load is required (decision 11) | heat review #1 | the clay's reaction heats aren't sourced |
| H11 Heat input | burners sized (decision 13); elements' power changing with temperature; fuel stoked at the rate the schedule needs, within the air the draft allows | Olsen ch. 8; Kanthal | – |
| H12 Draft and air | a pressure balance round the gas path: the buoyancy of each hot column less friction and fittings; the air intakes sized from the reference material (decision 9) | Moody 1944; Idelchik (pages to record) | – |
| H13 Openings | spy holes and flues as surfaces at the room's temperature; the firebox and chimney walls as transient faces of their zones | `radiation-exchange.md` §1.3 | – |

Status since (2026-11-17): H6's correlations are in. v2 uses Bordbar 2014's WSGG, with Dorigon 2013
as the alternative (`v2/heat/gasrad.py`; `docs/planning/11-17-26-inputs.md` §14).

## Where v2 lives

**Placement.**
- v2 is built as `kilndesigner.v2` in `core/` (`v2/heat/`, `v2/statics/`), tested in
  `core/tests/v2/`, so the app keeps running meanwhile.
- It may use v1's leaf modules: units, working, sheet, model, shape, library, cones, combustion,
  `thermal.*`.
- When v2 works as a whole, the CLI, API, web and MCP server switch to it, and v1's heat and
  statics modules are removed.

**Amended 2026-11-18 (the owner, on the module review's item 3).**
- **v1's heat and physics are discarded.** In the owner's words: "discard all of v1 as it relates
  to heat and physics". That covers the steady loss, the flue-loss combustion, the simulation, the
  target and slow-firing physics, and v1's statics.
- **Everything else is reworked around v2:** plans, masonry, castables, the bill, hardware, the
  frame, movement, foundations and the surfaces. "This is part of the work to make the new
  engine, things will not be fully put together until it is done."
- **v2 may also use v1's layout modules**, which the plans and masonry keep anyway: massing,
  firebox_parts, run_parts, crossing, groin, openings, geometry, form, outline, common_wall and
  numeric ("Listing modules is fine").
- **v1's sizing may stay meanwhile** (burner and chimney sizing, the parts' layout rules), but it
  is never trusted over v2's measurements. "Sizing is probably ok, but again is not to be trusted
  over the new measurements."
- **What matters now** is the reference kilns measured and v2 started well, with the tools the
  rest of the system needs. Tests come second until then ("Tests are not important, the only thing
  that matters right now is getting the reference kilns measured and the v2 engine on a good start,
  with the right tools to make the rest of the system work").

**Amended 2026-11-30 (sizing-vs-physics split, leaf-module boundary, and Wave 1–3 architecture).**
- **Amended leaf-module list:** v2 adapters and core entry points may import `units`, `working`,
  `sheet`, `library`, `cones`, `combustion`, `thermal.*`, `design2.*`, `v2.errors`
  (`NotModelledError`, `OutOfRangeError`), `v2.sources` (`Sourced`, `hydraulic`), `v2.heat.constants`
  (`CONTINUOUS_FRACTION`, `CONTINUOUS_SOURCE`, `kiln_top_in`), `v2.spec` (`KilnSpec`, `Band`,
  `MissingField`, `from_design`, `load_spec`, `reference_specs`), and the approved layout modules
  (`massing`, `firebox_parts`, `run_parts`, `crossing`, `groin`, `openings`, `geometry`, `form`,
  `outline`, `common_wall`, `numeric`, `shape`).
- **V1 sizing-vs-physics thermal seam (`kilndesigner.thermal_bridge`):** exposes the leaf
  `BURNER_PORTS` table (matching `gas.BURNER_PORTS`), `OIL_BTU_PER_GAL`,
  `hot_face_temperature(kiln, face="walls", *, report=None)` (in K, from `V2Report`/`V2HeatReport`,
  V1 `Report`/`HeatLoss`, or `kiln.firing` via `cones`), and `input_watts(kiln, *, report=None)`
  (in W, from V2/V1 reports or explicit electric/gas/oil ratings on `kiln.heat`, raising
  `NotModelledError` when unrated). Kept sizing, layout, and movement modules (`firebox_parts`,
  `hardware`, `movement`, `castable`, `bom`) consume this seam without importing `heatloss`,
  `gas`, `electric`, `fire`, `simulation`, `target`, or `slow`. (`movement.py` also shares the HWI
  2005 Fig. 3.4 `fireclay_growth_in_per_ft` piecewise-linear curve with `v2/statics/sources.py`.)

### Wave 1–3 architecture (2026-11-30)

- **Pure contract (`v2.spec`):** read-only banded SI geometry and firing contract (`KilnSpec`,
  `Band`, `MissingField`, part dataclasses, `from_design`, `load_spec`, `reference_specs`)
  resolved directly from `kilndesigner.design2` with zero `model.py` or v1 physics imports. Unknowns
  (`not_given`, open conflicts, `solve`) stay explicit in `KilnSpec.missing`.
- **Front door (`v2.report.design_spec`):** unified entry point `design_spec(spec) -> V2Report`
  (with `heat_report_from_spec`, `V2StaticsReport`, `V2HeatReport`, re-exported on
  `kilndesigner.v2`). Runs `v2.statics.from_spec` and `v2.heat.from_spec` in factual no-flags mode
  (decision 3), catching `NotModelledError` cleanly into `V2Report.missing` and serializing via
  `to_dict()`.
- **Shared errors and provenance (`v2.errors`, `v2.sources`):** unified `NotModelledError` and
  `OutOfRangeError` (`v2/errors.py`) across both `v2/heat` and `v2/statics`, and shared `Sourced`
  and `hydraulic` helpers (`v2/sources.py`).
- **Heat-to-statics thermal bridge (`v2.hot`):** `FaceThermalProfile`, `profile_for_wall`, and
  `hot_profiles(model, firing, ...)` extract per-face through-thickness node temperatures, layer
  thicknesses, and thickness-weighted mean temperatures from a solved `ZoneModel` and `Firing`.
  Wired into `v2/statics/{from_spec,section,row}.py` and `v2/statics/sources.py`
  (`profile_growth` and `profile_crushing_limit`) so hot statics uses the firing's real thermal
  gradient rather than uniform hot-face temperatures.
- **Direct heat modules (`v2.heat.{constants,setting,from_spec,partial_lid,stacked}`):**
  - `v2.heat.constants`: decoupled `CONTINUOUS_FRACTION`, `CONTINUOUS_SOURCE`, and `kiln_top_in`
    with no `kilndesigner.electric`, `gas`, `heatloss`, or `model` imports.
  - `v2.heat.setting`: sourced setting-band rules (`load_from_spec`, `loads_from_spec`, `MassBand`,
    `Envelope`, 60–260 kg/m³ EU BREF ware density, Olsen shelves and clearances).
  - `v2.heat.from_spec`: direct `KilnSpec -> v2/heat` builders (`fuel_from_spec`,
    `rated_fuel_from_spec`, `target_from_spec`, `geometry_summary_from_spec`, `cavity_from_spec`,
    `draft_inputs_from_spec`, `draft_path_from_spec`, `ground_from_spec`, `elements_from_spec`,
    `wall_layers_from_spec`, `heat_model_from_spec`, `series_model_from_spec`,
    `firing_time_from_spec`), including buried earth-backed walls and multi-chamber/sloped-tube
    paths.
  - `v2.heat.partial_lid`: open-top partial ceramic shard cover (`PartialLid`,
    `ShardOuterSurface`, `LidExchange`, `partial_lid`) splitting open area between a porous
    fireclay `CellWall` shield and an open exhaust `Opening`.
  - `v2.heat.stacked`: vertically stratified single-chamber gas zones (`stacked_model_from_spec`,
    `top_bottom_spread`, `VerticalSpread`) sharing one closed Monte Carlo radiation cavity across
    `levels >= 2` stacked tiers.
- **Two-way opening flow and fuel-rich reduction:**
  - `v2.heat.draft.two_way_flow` (`TwoWayFlow`, re-exported on `kilndesigner.v2`): integrates
    hydrostatic orifice inflow and outflow across the neutral plane `z_neutral` (Karlsson &
    Quintiere / Drysdale).
  - `v2.heat.gas`: extends equilibrium products into fuel-rich reduction down to
    `LAMBDA_MIN = 0.6` (`0.6 <= λ < 1.0`) using Cantera GRI-Mech 3.0 with continuous transition at
    `λ = 1.0` and tabulated `x_co`, `x_h2`, `x_o2`, `x_n2` (soot/solid carbon below `0.6` remains
    out of scope per ADR 0009).
- **Direct statics (`v2.statics.from_spec`):** `statics_from_spec` and `statics_band_from_spec`
  support cold and hot states (with optional `FaceThermalProfile`s), sprung and pointed arches,
  sail domes, crossing vaults, castable mix densities, and must-fail collapse cases N1–N6 without
  importing `model.py`.
- **Concrete thermal properties (`thermal.concrete`):** `concrete_cp`, `concrete_cp_step`, and
  `CONCRETE_CP_SOURCE` implementing BS EN 1992-1-2:2004 §3.3.2(1)–(2) specific heat `c_p(θ)` for
  dry and moist siliceous/calcareous concrete pads and foundations (`20–1200 °C`, `0–10 %`
  moisture).
- **Architectural boundary enforcement (3 import-linter contracts, `3 kept, 0 broken` in `pyproject.toml`):**
  1. `"The engine never imports a surface (ADR 0002)"` — `kilndesigner` forbids `kilndesigner_cli`,
     `kilndesigner_api`, `kilndesigner_worker`, `kilndesigner_mcp`, `mcp`, `fastapi`, `sqlalchemy`,
     `arq`, `typer`.
  2. `"The design format imports no engine, surface or database (ADR 0018)"` —
     `kilndesigner.design2` forbids all engine modules except `kilndesigner.units` and all surface
     packages (`ignore_imports = ["kilndesigner.design2.translate -> kilndesigner.model"]`).
  3. `"Pure v2 spec/report/from_spec adapters never import v1 model or physics (ADR 0017/0018)"` —
     `v2.spec`, `v2.report`, `v2.errors`, `v2.sources`, `v2.hot`, `v2.heat.constants`,
     `v2.heat.setting`, `v2.heat.from_spec`, `v2.heat.stacked`, and `v2.statics.from_spec` forbid
     direct imports of `model`, `designfile`, `heatloss`, `simulation`, `target`, `slow`, `gas`,
     `electric`, `fire`, `hybrid`, `frame`, `vault`, and `band` (`allow_indirect_imports = true`
     while transitional `v2/heat/{chamber,draft,kiln,paths,zone}.py` and
     `v2/statics/{cross_vault,dome,frame,kiln,row,sail,section,spread}.py` still retain legacy
     `model.py` links).

**Engine rules that still hold:**
- the engine stays pure (ADR 0002);
- Pint at the boundary and SI floats in the solvers (ADR 0004);
- every result carries its working;
- outside the range a method was checked to, v2 refuses (ADR 0009), except where the user has
  decided otherwise, as for the emissivities.

## What v2 leaves out for now

- fluid dynamics, flame shape and burner aerodynamics;
- combustion kinetics (equilibrium only);
- soot radiation, until sourced;
- salt and soda chemistry;
- the ware's reaction heats (not sourced);
- fibre anchoring;
- thermal stress, creep, spalling, hot modulus of rupture and hot cohesion, which have no data
  (`refractory-movement-and-mortar.md` §3). The survey kept this: the software is there, the
  data isn't (`statics-software.md` §16).

Each is said in the working where it would matter.

## Consequences

- v1's results aren't to be relied on. The app shows them only until v2 stands in.
- The book's printed figures become tests that v2 can fail.
- v2 needs data v1 never had:
  - each kiln's own fuel;
  - the firebox air-intake sizing;
  - the gas-radiation correlations;
  - the IFB emissivity above 1077 °C;
  - the kits' chambers resized from their stacking space.
- From the stopped first pass, the dataset, the problem set and the negative cases were kept. The
  v1 baseline was dropped with v1.

## In an interview

"The old engine passed every historical kiln I gave it, and also passed kilns I'd made thinner
than the published collapse limit: a test set of kilns that stood can't catch an engine that
lets everything stand. So I rebuilt it from first principles, with nothing fitted to the kilns
it's judged against. They're a check, not a calibration. It flags nothing until it works as a
whole, and the must-fail cases come from the limit-analysis literature."

## Cutover Completion Addendum (2026-12-01)

The v1-to-v2 cutover is complete across the engine, surfaces, and tests:

- **Legacy v1 removal and dependency cleanup:** All legacy v1 physics and `model.Kiln` adapters
  (`model`, `designfile`, `heatloss`, `simulation`, `target`, `slow`, `gas`, `electric`, `fire`,
  `hybrid`, `combustion`, `frame`, `vault`, `band`, `thermal_bridge`, and the old layout/CAD
  bridges) have been retired along with `build123d`, `Typst`, `xlsxwriter`, and `pynitefea`
  dependencies and all `examples/olsen/` test references. All examples and tests run directly on
  `schema: 2` (`examples/design2/`) via `KilnSpec`.
- **Import-linter boundaries (`3 kept, 0 broken`):** `pyproject.toml` enforces that `kilndesigner`
  never imports any surface (`kilndesigner_cli`, `kilndesigner_api`, `kilndesigner_worker`,
  `kilndesigner_mcp`, `mcp`, `fastapi`, `sqlalchemy`, `arq`, `typer`), `kilndesigner.design2`
  imports only `kilndesigner.units` from the engine (zero ignored imports), and
  `["kilndesigner.v2"]` enforces `allow_indirect_imports = false` against `kilndesigner.results`,
  `duckdb`, and `pyarrow`.
- **Pure-`KilnSpec` deliverables and Web UI:**
  - 2D SVG architectural plan and cross-section previews in `v2/geometry.py` rendered in the
    unified `schema: 2` React web app (replacing the retired 3D/React Three Fiber viewer).
  - Pure-`KilnSpec` bill of materials, castable batch sheets, and printable SVG/HTML build plans
    (`v2/bom.py`, `v2/plans.py`).
  - Principled engineering checks (`v2/checks.py`) layered cleanly atop verified Engine v2 numbers
    without modifying the underlying factual `V2Report` outputs (Decision 3).
