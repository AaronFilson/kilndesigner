# Working in this repo

## Commands

Call uv by its full path, `C:/Users/bellows/.local/bin/uv.exe` on Windows (or `~/.local/bin/uv` on Linux); below, `uv` means that.

- One command per shell call: no `&&` chains, no shell variables such as `$U`, no `cd`.
- Read, search and edit files with the built-in tools, not the shell.
- Don't read or write outside this repo.

| Task | Command |
|---|---|
| Install or update the environment | `uv sync` |
| Tests | `uv run pytest` (`-m "not geometry"` skips the slower OpenCascade tests, `-m "not slow"` the long firing simulations and target-time solves; `-m "not geometry and not slow"` both. CI and the coverage run keep them all) |
| Coverage | `uv run pytest --cov` (branch coverage; fails under 98%). Use `--cov`, not `--cov=kilndesigner.module`: numpy can't be loaded twice in one process. The web: `npm run coverage --workspace @kilndesigner/web` (lines; fails under 98%) |
| Lint and format | `uv run ruff check --fix .` then `uv run ruff format .` |
| Types (strict) | `uv run pyright` |
| The engine stays pure (ADR 0002) | `uv run lint-imports` |
| The CLI | `uv run kilndesigner v2-design examples/archive/design2/template-electric-front-loader.yaml --out out/front-loader` |
| The MCP server (ADR 0016) | `uv run kilndesigner-mcp` (stdio, for Claude Code: `claude mcp add kilndesigner -- <uv> run --directory <repo> kilndesigner-mcp`); `--http` serves stateless Streamable HTTP on 127.0.0.1:8000/mcp |

Run all five checks before committing; CI runs the same ones.

## Where things are

- `core/`: the `kilndesigner` engine package. No web, database or CLI imports, ever.
- `cli/`: the `kilndesigner` command (Typer).
- `mcp-server/`: the MCP server for AI assistants (ADR 0016).
- `examples/`: design files. Every example is loaded, round-tripped and built by the tests.
- `docs/planning/02-plan.md`: the plan and milestones. `docs/adr/`: decisions.
- `docs/research/`: cited reference data. Every number in the materials library and every
  rule of thumb in the engine must trace to a source there or in a data sheet.

## Rules for the engine

- Every physical value in a design is a Pint quantity, written with its unit (ADR 0004).
  Solvers take plain SI floats through `units.si()`.
- Every calculated result carries its working: a list of steps with the formula, the inputs,
  the value and the reference (`kilndesigner.working`).
- Never invent engineering data. If a value isn't in `docs/research/` or a cited data sheet,
  leave it out and say so.
- The one exception (the owner, December 2026): a resolved kiln model (`kilndesigner.resolved`) must
  be complete to be drawn and fired, so where no source gives a value it takes a labelled choice:
  `choice:` with the reason, never dressed as a source. Every choice is listed in the report and
  printed on the drawing. Physical constants, material properties and rules still need a source.
- Outside the range that has been checked, refuse with a reason rather than guess (ADR 0009).
