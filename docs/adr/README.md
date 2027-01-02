# Architecture decision records

Short records of the decisions that shape Kilndesigner: what was decided, why, and what it costs.
Each one is written once; a later change gets a new record that replaces the old one.

| No. | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | accepted | 2026-10-21 |
| [0002](0002-a-pure-engine-package.md) | The engine is a pure Python package; every surface sits on top of it | accepted | 2026-10-21 |
| [0003](0003-one-codebase-three-ways-to-run.md) | One codebase, three ways to run: CLI, self-hosted, hosted | accepted | 2026-10-21 |
| [0004](0004-units-with-pint.md) | Quantities carry units (Pint); the engine works in SI | accepted | 2026-10-21 |
| [0005](0005-geometry-in-python-served-as-gltf.md) | Geometry is built only in Python (build123d) and served as glTF | superseded (by [ADR 0017](0017-engine-v2.md), [ADR 0019](0019-design3-format.md), and [ADR 0020](0020-retire-design2-procedural-models.md)) | 2026-10-21 |
| [0006](0006-designs-as-versioned-documents-in-postgres.md) | Designs are versioned JSON documents in Postgres | accepted | 2026-10-21 |
| [0007](0007-simulation-results-in-parquet-and-duckdb.md) | Simulation results are Parquet files, queried with DuckDB | accepted | 2026-10-21 |
| [0008](0008-background-jobs-with-arq.md) | Slow work runs as jobs on Valkey and arq, or in process for the CLI | accepted | 2026-10-21 |
| [0009](0009-physics-checked-against-published-references.md) | The physics is checked against published references, in CI | accepted | 2026-10-21 |
| [0010](0010-react-and-react-three-fiber.md) | The web app is React with React Three Fiber | superseded (by [ADR 0017](0017-engine-v2.md), [ADR 0019](0019-design3-format.md), and [ADR 0020](0020-retire-design2-procedural-models.md)) | 2026-10-21 |
| [0011](0011-hosted-on-one-ec2-instance.md) | The hosted app is the self-hosted compose file on one EC2 instance | superseded in production by Cloud Run (docs/CLOUD_RUN.md); self-hosted Compose retained | 2026-10-21 |
| [0012](0012-combustion-with-cantera.md) | Combustion is modelled with Cantera, not a rule of thumb | accepted | 2026-10-21 |
| [0013](0013-checks-as-evaluable-sheets.md) | Every warning and error is a sheet of formulas you can edit | accepted | 2026-10-28 |
| [0014](0014-built-kilns-are-the-reference.md) | Built kilns are the reference: a rule that fails one is the rule's fault | accepted | 2026-10-29 |
| [0015](0015-firing-simulation.md) | The firing simulation: implicit finite volumes per face, the chamber as one node | superseded by [ADR 0017](0017-engine-v2.md) | 2026-10-29 |
| [0016](0016-mcp-server.md) | AI assistants reach the engine through an MCP server that returns the working | accepted | 2026-11-06 |
| [0017](0017-engine-v2.md) | Engine v2 replaces v1: heat and statics rebuilt from first principles on the reference kilns, statics first | accepted | 2026-11-09 |
| [0018](0018-design-format.md) | A new design format: every value with its source, every part placed in one frame; a translator to today's Kiln meanwhile | accepted | 2026-11-19 |
| [0019](0019-design3-format.md) | Design 3: unified schema: 3 evolved in place with a scan-to-CAD pipeline | accepted | 2026-12-15 |
| [0020](0020-retire-design2-procedural-models.md) | Phased retirement of legacy procedural `design2` / `v2` geometry and archival corpus | accepted | 2026-12-16 |
