# kilndesigner

Design your kiln, get plans, make pots.

Describe the kiln you want in a `schema: 2` (`design2`) YAML file — or build it with the guided
wizard, visual form editor, or Design from Spec synthesizer. Kilndesigner evaluates it with
Engine v2 (limit-analysis statics, transient heat transfer, combustion, natural draft, and 52-kiln
reference cohort benchmarking) and automatically bridges it into a brick-by-brick `schema: 3`
OpenCascade 3D CAD assembly with orthographic engineering blueprint sheets, bills of materials,
castable batch sheets, firing schedules, and printable build plans. Every number comes with its
working and its source, so you can check it.

**Try it online:** https://kilndesigner.glazecalcapp.com. No account is needed to try the builder
and browse the reference kilns; an account keeps your designs. The first page can take half a
minute to appear when the site has been idle.

**Where it stands:** an active engineering prototype.
- **85 archived `schema: 2` (`design2`) YAML specifications** in `examples/archive/design2/`, including
  **52 transcribed book/manual reference kilns** (all **52/52 standing** in Engine v2 limit analysis
  with zero evaluation errors), plus starter templates and user examples.
- **57 hand-resolved `schema: 3` CAD models** in `examples/resolved/` across **20 OpenCascade
  B-Rep kiln builders**.
- **Automatic user-design CAD bridging & synthesis** across **9 parameterized OpenCascade builders**,
  so new designs render real coursed brickwork, arches, steel buckstays, doors, and burner plumbing
  instead of blocky schematics.

Kilndesigner gives engineering guidance; see [Safety](#safety).

**Status:** Engine v2 and `schema: 2` cutover complete, with `schema: 3` brick CAD bridging and
reference cohort benchmarking live. See [the plan](docs/planning/02-plan.md), the
[market survey](docs/planning/01-market-survey.md), the
[reference consistency audit](docs/reviews/reference-consistency-audit.md), and the
[decision records](docs/adr/README.md) (especially [ADR 0017](docs/adr/0017-engine-v2.md) and
[ADR 0018](docs/adr/0018-design-format.md)).

## Try it

```
uv sync
uv run kilndesigner check examples/resolved/skutt-km-1227-3.yaml
uv run kilndesigner v2-design examples/archive/design2/template-electric-front-loader.yaml --resolve --run-firing --out out/front-loader
uv run kilndesigner v2-bom examples/resolved/skutt-km-1227-3.yaml
uv run kilndesigner v2-plan examples/archive/design2/template-electric-front-loader.yaml --out out/front-loader/build-plan.html
uv run kilndesigner v2-compare examples/archive/design2/pnw-hybrid-crossdraft.yaml examples/archive/design2/example-pnw-hybrid-crossdraft-budget.yaml
uv run kilndesigner calibrate-log examples/resolved/skutt-km-1227-3.yaml path/to/firing-log.csv
uv run kilndesigner export-burner-molds --out out/burner-molds
uv run kilndesigner kiln-bom skutt-km-1227-3
uv run kilndesigner kiln-dxf skutt-km-1227-3 --out out/skutt.dxf
```

### CLI commands

**Engine v2 (`schema: 2` & `schema: 3` YAML inputs):**
All `v2-*` commands accept both `schema: 3` (`examples/resolved/*.yaml`) and archived `schema: 2` (`examples/archive/design2/*.yaml`) files:
- `check` / `v2-check` — validate a design YAML (`schema: 2` or `schema: 3`).
- `schema` — emit the JSON schema.
- `v2-catalog` — browse and filter templates, reference kilns, and user examples.
- `v2-design` — write `v2-report.json` (statics, heat, cohort benchmarking, provenance steps, and
  explicit `missing` fields); `--run-firing` runs transient DAE simulation and feeds hot wall
  profiles into statics.
- `v2-simulate` — run transient firing and write Parquet time-series results queried via DuckDB.
- `v2-geometry` — extract internal 2D envelope preview and dimensions.
- `v2-bom` — generate brick, insulation, and hardware bills of materials plus castable batch sheets.
- `v2-bricks` — compute course-by-course running-bond brick schedules, arch tapers, and mortar.
- `v2-hardware` — size steel buckstays/bands, electric elements, and gas supply manifolds.
- `v2-schedule` — generate firing ramp schedules, furniture layouts, and controller programs.
- `v2-engineering` — evaluate foundation slab, door-header, hybrid firing, and check sheets.
- `v2-plan` — write printable SVG/HTML build plans combining drawings, BOMs, and checks.
- `v2-compare` — compare two designs side by side.
- `v2-synthesize` — synthesize a `schema: 2` (and brick-snapped `schema: 3`) design from a brief.
- `calibrate-log` — compare a measured controller firing log (`.json`/`.csv`) against Engine v2
  and fit bounded thermal wall/loss calibration scales.

**Resolved CAD (`schema: 3`), burner molds & audits:**
- `kiln` — build a hand-resolved `schema: 3` model's solid, drawings, heat chart, and report.
- `kiln-verify` — verify a resolved CAD solid for overlaps, connectivity, and dimensional checks.
- `kiln-bom` — compute the exact material-grouped BOM directly from the OpenCascade B-Rep solid.
- `kiln-dxf` — export plan and section cuts directly from the OpenCascade B-Rep solid to DXF.
- `export-burner-molds` — generate parametric `v4.3` cast Mizzou main `3+3` ribbon burner and
  zero-gap Ransome `P8SSC` pilot 3D-print mold kits (`.stl`, `.step`, README, `.zip`).
- `uv run python scripts/audit_reference_consistency.py --md <out.md> --json <out.json>` — audit
  all 52 `design2` reference kilns, all 57 `schema: 3` models, and `BuilderDraft` round-trips.
- `uv run python scripts/build_reference_cohort_catalog.py` — regenerate the packaged 52-kiln
  reference cohort catalog (`core/src/kilndesigner/data/reference_cohort_catalog.json`).

## How the system works

Kilndesigner connects five stages end to end while keeping unknowns explicit (`not_given`) and
never substituting hidden defaults:

1. **Authoring (`schema: 2` / `design2`)**
   - Designs can be started from the **3-step Guided Wizard** ("Build from scratch"), **Templates**,
     the **Design from Spec** synthesizer, a **Reference Kiln** fork, an uploaded YAML file, or
     direct YAML editing with live `/api/v2/check` validation.
   - The **Visual Form Editor** (`KilnFormEditor` / `kilndesigner.v2.builder`) round-trips
     single-chamber kilns — including chamber shape and lining layers, roof profile (supporting
     floor-springing `height_m = 0` catenaries), burners or electric elements, chimney and flues,
     and **Door, Bag Wall & Firebox** controls — plus a comment-preserving **QuickEditBar** (which
     handles both block-style and flow-style YAML).

2. **Physics & Limit Analysis (`Engine v2`)**
   - Strict `design2` YAML parsing produces a banded-SI `KilnSpec` (`exact`, `range`, `not_given`).
   - `resolve_spec` fills unprinted engineering fields using explicit, auditable choices recorded in
     the report (`choices[]` with basis and citation).
   - **Statics:** HiGHS linear-programming limit analysis for flat, sprung-arch, catenary, pointed,
     sail-dome, and crossing-vault roofs across cold and hot thermal wall profiles, checking wall
     stability and sliding.
   - **Heat, Combustion & Draft:** transient 1D walls (`k(T)`, `c_p(T)`), 2D FEM ground heat
     transfer, Monte Carlo enclosure radiation, WSGG gas radiation, equilibrium combustion across
     electric, gas, oil, wood, and coal kilns (including reduction `λ < 1` via Cantera),
     pressure-balanced natural draft, and 2.5D Oseen spatial cone uniformity.
   - **Honest sensitivities (no reference-time peeking):** firing simulations run purely from
     physical draft/burner physics; one-at-a-time sensitivities quantify draft inlet `K`, air-dry
     wood moisture (FAO UBET eq. 3), ASTM C680 wall thickness (`±15%` against net heating power),
     and energy-balance heat input (`±15%`).

3. **Reference Knowledge & Cohort Benchmarking**
   - A packaged 52-kiln catalog (`kilndesigner.v2.reference_cohort` +
     `reference_cohort_catalog.json`) benchmarks every design against similar built reference kilns
     across chamber volume, specific heat input (`kW/m³`), wall thickness, arch rise/span ratio,
     chimney/chamber height ratio, and firing duration.
   - Each metric is classified against the cohort P10–P90 envelope as `interpolated`,
     `near_envelope`, `extrapolated_low`, or `extrapolated_high`, displayed with P10–P90 range bars
     (logarithmic automatically when a cohort spans ≥ 10×) and the top nearest built precedents.
   - Reference kilns also show a **Reference Match Scorecard** comparing predicted outputs to
     printed book/manual facts with signed **`Δ (%)`** deltas in no-flags mode (ADR 0017); both the
     scorecard and cohort benchmark tables follow the active Metric (SI) / Imperial (US) unit
     selector.

4. **Brick-by-Brick OpenCascade CAD & Drawings (`schema: 3`)**
   - `kilndesigner.resolved.from_spec` (`POST /api/v2/resolved-cad`) translates arbitrary user
     `schema: 2` or `schema: 3` designs into overlap-checked OpenCascade B-Rep assemblies across
     9 parameterized builders: `box-electric`, `round-electric`, `catenary`, `groundhog`,
     `crossdraft`, `updraft-box`, `updraft-car`, `box-gas`, and `downdraft-fuel`.
   - Every generated solid runs an exact OpenCascade `overlaps()` guard with geometry-keyed
     caching and falls back to a conservative baseline brick grid only if user dimensions force a
     collision; all snapping adjustments are surfaced in the UI.
   - Hand-resolved reference models in `examples/resolved/` span all 20 OpenCascade builders
     (adding `bizen`, `chamber-kiln`, `climbing`, `fast-fire`, `multi-directional`, `phoenix`,
     `round-downdraft`, `round-fuel`, `round-open`, `tube-kiln`, and `vault-updraft`).
   - On `/designs/<id>`, user designs render interactive **Brick CAD 3D** (WebGL with SVG 3D
     fallback, cutaway planes, roof/door/steel/plumbing toggles, masonry/steel/plumbing counts,
     estimated mass, `schema: 3` YAML export, and blueprint SVG export) and multi-view orthographic
     **Engineering Blueprint Sheets** alongside BOMs, castables, DXF export, schedules, firing-log
     calibration, and interactive check sheets.

### Known limitations & honest boundaries

- **Solid-fuel firing duration:** natural-draft `MaxFire` represents a wide-open lower bound rather
  than human stoking cadence, so firing times on long wood/coal kilns are intentionally conservative
  lower bounds (and 3 of the 52 resolved reference kilns fall back to a fixed stoker `350 kW/m³`
  rate — see [`docs/reviews/reference-consistency-audit.md`](docs/reviews/reference-consistency-audit.md)).
- **Wood downdraft CAD bridging:** user wood downdraft designs without a bespoke firebox kernel
  currently bridge onto the `downdraft-fuel` masonry envelope (explicitly noted in the CAD bridge
  snapping notes).
- **Single-chamber Visual Form:** multi-chamber climbing kilns (`bidai`, `kyoto-climbing`, `tobe`,
  etc.) remain editable in YAML rather than the single-chamber Visual Form editor.
- **Printed stacking vs. gross cavity volume:** several reference books quote usable stacking
  volume while the physics cavity reports gross swept volume; the scorecard shows both values and
  the signed `Δ (%)` gap openly.

## Run the app

```
docker compose up
```

Then open http://localhost:8080. The first start builds the images, which takes a few minutes.
It needs Docker Engine 25 or later.
Designs are kept in Postgres and built files in the `data` volume, so both survive a restart.
Run this way the app is reachable from this machine only and asks for no sign-in. The hosted app
has accounts (`KILNDESIGNER_AUTH_REQUIRED=true`; see [docs/CLOUD_RUN.md](docs/CLOUD_RUN.md)).

To work on the app, run Postgres and Valkey in Docker and the rest on your machine:

```
docker compose up -d postgres valkey
uv run kilndesigner-migrate
uv run kilndesigner-api
uv run arq kilndesigner_worker.main.WorkerSettings
npm install
npm run dev
```

Then open http://localhost:5173.

### On a small machine

On an older laptop the app can take more CPU and memory than the computer can spare. Copy
`small-machine.env` to `.env` and adjust it: the worker then runs one build at a time, with its
CPUs and memory capped. On a Mac with Colima, start Docker's VM with `scripts/colima.sh start`,
which starts it at the size set there and at a low priority, and stop it with
`scripts/colima.sh stop` when you're done: the VM gives its memory back to macOS only when it
stops.

## How it's built

- `core/`: pure Python engineering & CAD engine — `design2` schema and parser, `v2` statics,
  transient heat/combustion, `reference_cohort` benchmarking, and `resolved` brick-by-brick
  OpenCascade B-Rep CAD (`build123d`/OCP, Pydantic, Pint, NumPy, SciPy/HiGHS, Cantera,
  DuckDB/PyArrow, trimesh/embreex, scikit-sundae, scikit-fem, fluids, ht).
- `cli/`: the `kilndesigner` CLI for both Engine v2 (`schema: 2`) and resolved CAD (`schema: 3`).
- `api/`: the FastAPI service — designs, versions, builds, simulations, Engine v2 analysis, and
  `POST /api/v2/resolved-cad` brick CAD generation.
- `worker/`: the arq worker running Engine v2 builds and transient firing simulations.
- `mcp-server/`: the `kilndesigner-mcp` Model Context Protocol server (`stdio` and hosted
  stateless Streamable HTTP `/mcp`, with registry metadata in `mcp-server/server.json`) for
  AI-assisted kiln validation, `schema: 3` CAD analysis, firing-log calibration, and mold kit
  descriptions.
- `web/` & `packages/api-client/`: the React 19 + TanStack Router + CodeMirror web app (interactive
  WebGL Brick CAD 3D viewer, orthographic Blueprint Sheets, Reference Cohort Benchmarking panel,
  Visual Form editor, Guided Wizard, BOM/castables, schedules, check sheets, and design comparison)
  backed by its OpenAPI-generated TypeScript client.
- `compose.yaml` runs the full stack locally; the hosted app uses the same compose architecture.

## Safety

Kilndesigner gives engineering guidance. It does not replace a licensed electrician, a gas
fitter, or your local codes, and its electrical and gas results say so.

## License

MIT

## Related pottery projects

Part of an open-source ceramics toolset built alongside [Updraft Pottery Studio](https://updraftpotterystudio.com) by Aaron Filson:

- **Studio & Pots:** [Updraft Pottery Studio](https://updraftpotterystudio.com) ([repo](https://github.com/AaronFilson/updraftwebsite)): live ceramics storefront in Tacoma, WA with static gallery pages and stock-aware Square checkout
- **Glaze & Clay Chemistry:**
  - [Glazecalc](https://glazecalcapp.com) ([repo](https://github.com/AaronFilson/glazecalc)): free web glaze chemistry calculator (UMF, limits, swaps, firing logs, 105 languages, MCP)
  - [`glazecalc-core`](https://github.com/AaronFilson/glazecalc-core): pure, stateless glaze and clay-body chemistry library powering Glazecalc and Glaze Vault
  - [`glazecalc-catalog`](https://github.com/AaronFilson/glazecalc-catalog): verified oxide, Orton/SK cone, limit formula, density, expansion, and material tables
  - [`glaze-vault`](https://github.com/AaronFilson/glaze-vault): encrypted offline desktop and mobile recipe vault built on Glazecalc's chemistry engine
  - [DCI Tailor](https://dci-tailor.glazecalcapp.com) ([repo](https://github.com/AaronFilson/detective-ceramic-ingredient-tailor)): field evaluation, OGC/WFS geology, EPA/USGS hazard screening, empirical studio testing, and lab-handoff guide for wild clays, rocks, and wood ash
- **Kiln Engineering:** [`kilnscrub`](https://github.com/AaronFilson/kilnscrub): exhaust scrubber designer, CAD/BOM build-packet exporter, and controller for wood, gas, soda, and salt kilns
- **Community Studio Ops:** [`studiomanager`](https://github.com/AaronFilson/studiomanager): operations platform for community pottery studios covering pieces, kiln queues, firing fees, ledger, and glaze books
