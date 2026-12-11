# kilndesigner

Design your kiln, get plans, make pots.

Describe the kiln you want in a `schema: 2` (`design2`) YAML file: what it fires, the size of the
chamber, the lining, the fuel or the power supply. Kilndesigner checks the design with Engine v2:
limit-analysis statics, transient heat transfer and combustion, 2D SVG architectural blueprints,
bills of materials and castable batch sheets, and printable build plans. Every number comes with
its working and its source, so you can check it.

**Try it online:** https://kilndesigner.glazecalcapp.com. No account is needed to try the builder
and browse the reference kilns; an account keeps your designs. The first page can take half a
minute to appear when the site has been idle.

**Where it stands:** an early version. The builder (New design, "Build from scratch") gives the
fullest result today: drawings, a brick count and bill of materials, and a check that the roof
stands. Many of the template and reference kilns are transcribed from books and leave values
open, and each report lists what is missing. Kilndesigner gives engineering guidance; see
[Safety](#safety).

**Status:** Engine v2 and `schema: 2` cutover complete. See [the plan](docs/planning/02-plan.md),
the [market survey](docs/planning/01-market-survey.md), and the
[decision records](docs/adr/README.md) (especially [ADR 0017](docs/adr/0017-engine-v2.md) and
[ADR 0018](docs/adr/0018-design2.md)).

## Try it

```
uv sync
uv run kilndesigner check examples/design2/template-electric-front-loader.yaml
uv run kilndesigner v2-design examples/design2/template-electric-front-loader.yaml --run-firing --out out/front-loader
uv run kilndesigner v2-geometry examples/design2/template-electric-front-loader.yaml --out out/front-loader
uv run kilndesigner v2-bom examples/design2/template-electric-front-loader.yaml --out out/front-loader
uv run kilndesigner v2-plan examples/design2/template-electric-front-loader.yaml --out out/front-loader
uv run kilndesigner v2-compare examples/design2/pnw-hybrid-crossdraft.yaml examples/design2/example-pnw-hybrid-crossdraft-budget.yaml
```

Engine v2 commands work directly from `KilnSpec` (`schema: 2`):
- `v2-design` writes `v2-report.json` (statics, heat, provenance steps, and explicit `missing` fields);
  `--run-firing` runs the transient DAE simulation and feeds hot wall profiles into statics.
- `v2-simulate` runs transient firing and writes Parquet time-series results queried via DuckDB.
- `v2-geometry` extracts 2D plan and cross-section SVG previews and dimensions.
- `v2-bom` generates brick/insulation/hardware bills of materials and castable batch sheets.
- `v2-plan` writes printable SVG/HTML build plans with drawings, BOMs, and engineering checks.
- `v2-compare` compares two `schema: 2` designs side by side.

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

## What it does today

- **`schema: 2` (`design2`) format**: explicit banded quantities (`exact`, `range`, `not_given`),
  parameterized kiln templates, and resolved `KilnSpec` contracts with zero hidden defaults.
- **Statics**: first-principles limit analysis (HiGHS LP) for flat, sprung-arch, catenary, pointed,
  sail-dome, and crossing-vault roofs, cold and hot thermal profiles, wall stability, and sliding.
- **Heat & combustion**: transient 1D walls (`k(T)`, `c_p(T)`), 2D finite-element ground heat
  transfer, Monte Carlo enclosure radiation, WSGG gas radiation, equilibrium combustion across
  electric, gas, oil, wood, and coal kilns (including reduction `λ < 1` via Cantera), and
  pressure-balanced natural draft.
- **2D blueprints & build plans**: pure-`KilnSpec` 2D plan and cross-section SVG drawings, brick
  and lining bills of materials, castable batch sheets, and printable SVG/HTML build plans.
- **Engineering checks & comparison**: sourced advisory checks layered cleanly over Engine v2
  numbers, plus side-by-side design comparison in the CLI and Web UI.

## How it's built

- `core/`: the pure Python engine and `design2` schema (Pydantic, Pint, NumPy, SciPy/HiGHS,
  Cantera, DuckDB/PyArrow, trimesh/embreex, scikit-sundae, scikit-fem, fluids, ht).
- `cli/`: the `kilndesigner` command (`check`, `schema`, `v2-check`, `v2-design`, `v2-simulate`,
  `v2-geometry`, `v2-bom`, `v2-plan`, `v2-compare`).
- `api/`: the FastAPI service: designs, versions, builds, and Engine v2 endpoints in Postgres.
- `worker/`: the arq worker, which runs Engine v2 builds and transient firing simulations.
- `mcp-server/`: the `kilndesigner-mcp` Model Context Protocol server for AI-assisted kiln
  validation and analysis.
- `web/` & `packages/api-client/`: the React + TanStack Router + CodeMirror web app (live 2D SVG
  blueprints, BOM/castables, printable build plans, and design comparison) with its OpenAPI-generated
  TypeScript client.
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
