# Public Launch Hardening, Visitor UX & Production Readiness Plan

_Drafted 2026-12-24 after completing the second, public-launch-focused review of `kilndesigner`
(`kilndesigner.glazecalcapp.com` on Cloud Run with `KILNDESIGNER_AUTH_REQUIRED=true`, plus
self-hosted Docker Compose/Nginx) against `03-remediation-and-imperial-plan.md` (3,016 Python
tests, 149 Vitest tests at 99.06% line coverage)._

## Executive Summary & Validation Audit

All 15 public-launch findings held up on code inspection and are organized below into four
PR-sized engineering tracks: P0 security and DoS hardening first, then auth lifecycle/CSRF/quotas/CSP,
then signed-out visitor UX and share-link polish, and finally crawlers, life-safety disclaimers, and
production readiness probes.

### Key Architectural Guardrails Discovered During Validation

1. **Smoke-Test & `httpx` Test Compatibility for CSRF Checks:**
   `scripts/cloud_run_smoke.py` (`POST /api/auth/signin`) and 70+ `httpx` API tests send `POST`
   requests without `Origin` or `Sec-Fetch-Site` headers and without session cookies. CSRF
   validation must activate **only when a `kilndesigner_session` cookie is present on a mutating
   method (`POST`, `PUT`, `PATCH`, `DELETE`)**, rejecting requests whose `Origin` header is not
   in `{*settings.cors_origins, request_origin}`, or whose `Sec-Fetch-Site` is `"cross-site"` or
   `"same-site"` without a matching `Origin`.
2. **Signed-Out UX Contract Preservation (`web/src/pages/auth.test.tsx:250-296`):**
   Existing Vitest assertions expect signed-out `/compare` to render `.auth-callout` (`"Compare
   sets two of your saved designs..."`) and signed-out `"Save and build"` on `/designs/new` to
   trigger `ErrorAlert` (`"This needs an account"` with `target="_blank"` `/signin` and `/signup`
   links). Track 3 preserves both exact flows while adding `window`-focus session refresh,
   `sessionStorage` draft persistence, zero-account `Download YAML` / `Copy share link` /
   `Open full analysis` actions on `/designs/new`, and a public **Catalog & Reference Kiln
   Comparison** mode alongside saved-design compare on `/compare`.
3. **ADR 0002 & ADR 0018 `import-linter` Layering:**
   `follows:` and `borrowed` path-traversal checks live strictly inside
   `core/src/kilndesigner/design2/loader.py` using stdlib `Path`/`re` only (zero engine or surface
   imports), preserving all three `import-linter` contracts.
4. **Zero-Migration Account Deletion (`api/src/kilndesigner_api/db.py:64`):**
   Because `Design.owner_id` uses `ondelete="SET NULL"`, `DELETE /api/auth/account` must explicitly
   delete `db.Design` rows owned by `actor.id` (cascading to `DesignVersion`) before deleting
   `db.AppUser` (cascading to `UserSession`) in a single transaction—preventing orphaned private
   designs without requiring a new Alembic migration.

### Status of All 15 Findings

| # | Area | Severity | Track | Status |
|---|---|---|---|---|
| 1 | Path traversal (`CWE-22`) via `follows:` / `borrowed` in `design2/loader.py`, API, CLI & MCP | P0 | Track 1.1 | **Done** |
| 2 | Unbounded request bodies on direct-Uvicorn Cloud Run + `yaml.safe_load` alias-bomb OOM | P0 | Track 1.2 | **Done** |
| 3 | Proxy IP spoofing (`--forwarded-allow-ips="*"` + `TRUST_PROXY_HOPS=0`) vs global auth lockout | P0 | Track 1.3 | **Done** |
| 4 | Unauthenticated compute/disk-write amplification (`tolerance_mm`, `firing_limit_s`, `InlineRunner`, live rebuilds) | P0 | Track 1.4 | **Done** |
| 5 | Sibling-subdomain CSRF risk on `*.glazecalcapp.com` (`SameSite=Lax` + cookie-authenticated POSTs) | P1 | Track 2.1 | **Done** |
| 6 | No per-user storage quotas (Neon 0.5 GB free tier) & missing password/email `max_length` caps | P1 | Track 2.2 | **Done** |
| 7 | Missing account self-service (`password`, `account` delete, admin reset CLI) & signup privacy note | P1 | Track 2.3 | **Done** |
| 8 | `500 UnicodeEncodeError` / header injection on `POST /api/v2/plan/dxf` `Content-Disposition` | P1 | Track 2.4 | **Done** |
| 9 | Missing `Content-Security-Policy` on standalone HTML/SVG endpoints and SPA shell | P1 | Track 2.4 | **Done** |
| 10 | Signed-out visitor draft loss / raw `401` on `NewDesign`, `SharePage` & `ReferenceBrowser` | P2 | Track 3.1 | **Done** |
| 11 | `/compare` locked behind saved accounts only — needs public Catalog & Reference Kiln compare | P2 | Track 3.2 | **Done** |
| 12 | Uncompressed `/share?s=` URLs (`web/src/share.ts`) run 3k–10k+ chars | P2 | Track 3.3 | **Done** |
| 13 | Missing `/robots.txt` (`200 text/html` fallback), `og:image`/`twitter:card`, and route titles | P3 | Track 4.1 | **Done** |
| 14 | Life-safety, code-compliance & refractory disclaimers missing from HTML plans, share & footer | P3 | Track 4.2 | **Done** |
| 15 | Shallow `GET /api/health`; needs DB-checking `GET /api/ready` & expanded Cloud Run smoke test | P3 | Track 4.3 | **Done** |

---

## Track 1 — P0 Security, Proxy IP Integrity & Compute/Disk DoS Hardening

_Addresses Findings #1, #2, #3, and #4._

### 1.1 Block `follows:` & `borrowed` Path Traversal (`CWE-22`)
- `core/src/kilndesigner/design2/loader.py` (lines 145–150, 172–178):
  - Validate `follows:` and `borrowed` reference names against
    `^[A-Za-z0-9][A-Za-z0-9._-]*$` before resolving against the base folder.
  - Resolve candidate paths with `candidate = (folder / ref).resolve()` and reject any path
    where `not candidate.is_relative_to(folder.resolve())` or
    `candidate.parent != folder.resolve()`, raising `DesignFileError`.
- `api/src/kilndesigner_api/routes.py` (lines 846–855), `cli/src/kilndesigner_cli/main.py`, and
  `mcp-server/src/kilndesigner_mcp/server.py`:
  - Ensure all callers route YAML loading through the hardened loader and map `DesignFileError`
    cleanly to `400 Bad Request` (API) or structured validation errors (CLI/MCP) without leaking
    host filesystem paths.
- **ADR 0002 & ADR 0018 guardrail:** Use stdlib `Path`/`re` only inside `design2/loader.py`.

### 1.2 Enforce Request Body Size Limits & Safe YAML Pre-Checks
- `api/src/kilndesigner_api/main.py` & `api/src/kilndesigner_api/settings.py`:
  - Add `max_request_body_bytes: int = 1_048_576` (1 MiB) and an ASGI body-size middleware that
    rejects oversized requests (checking both `Content-Length` and streamed byte count for chunked
    uploads) with `413 Payload Too Large` before Pydantic/YAML parsing on direct-Uvicorn Cloud Run.
- `api/src/kilndesigner_api/schemas.py`:
  - Cap `DesignInput.source` at `max_length=262_144` (256 KiB).
  - Cap `V2DesignRequest.firing_limit_s` at `le=172_800.0` (48 hours; line 177).
  - Cap `V2ScheduleRequest.segments` at `max_length=64`.
- `api/src/kilndesigner_api/routes.py` (`_is_v2_input`, lines 837–843):
  - Replace raw `yaml.safe_load` (vulnerable to YAML alias-bomb memory amplification) with
    `kilndesigner.design2.loader.read_yaml`, catching both `DesignFileError` and `yaml.YAMLError`.

### 1.3 Fix Proxy Header Trust & Client IP Attribution
- `docker/cloud-run-entrypoint.sh` (lines 25–26):
  - Remove `--proxy-headers --forwarded-allow-ips="*"` so untrusted leftmost `X-Forwarded-For`
    entries cannot spoof client IPs into Uvicorn or the rate limiter.
- `.github/workflows/deploy-cloud-run.yml` (line 126) and
  `.github/workflows/deploy-staging.yml` (line 85):
  - Set `KILNDESIGNER_TRUST_PROXY_HOPS=1` so the rightmost-hop `_client_ip` extractor added in Plan
    03 reads the real Cloud Run ingress client address instead of collapsing all users onto a single
    proxy IP (global auth lockout) or trusting spoofed client headers.
- `docs/deployment.md` and `compose.yaml`:
  - Document `KILNDESIGNER_TRUST_PROXY_HOPS` sizing (0 direct, 1 single reverse proxy / Cloud Run,
    2 CDN + load balancer) and add explicit default commentary in `compose.yaml`.

### 1.4 Bound Anonymous Compute, Mesh Disk Cache & Concurrency
- `core/src/kilndesigner/resolved/surface.py` (lines 173–196, 486):
  - Raise `/api/v2/resolved/{model_id}/mesh` `tolerance_mm` lower bound from `0.5` to `2.0`.
  - Persist `mesh-<tol>.json` to disk **only** for canonical prewarmed tolerances `(2.0, 4.0, 8.0)`;
    serve any other valid tolerance from the bounded in-memory LRU cache only to stop unbounded disk
    writes on `max-instances=1` Cloud Run.
  - Memoize `list_resolved_models` (invalidate on directory mtime/signature change) and return
    `Cache-Control: public, max-age=300` from the catalog listing endpoint.
  - Disk-cache `resolved_bom` (writing `bom.json` inside `prewarm_model`) and `resolved_dxf`
    alongside prewarmed artifacts so repeat requests avoid live B-Rep rebuilds.
- `api/src/kilndesigner_api/routes.py` (`get_v2_resolved_bom`, `get_v2_resolved_plan_dxf`):
  - Pass `resolved_dir=_resolved_dir()` consistently so prewarmed/disk-cached artifacts are hit
    instead of triggering live CAD kernel rebuilds.
- `api/src/kilndesigner_api/jobs.py` (lines 43–64) & `api/src/kilndesigner_api/settings.py`:
  - Add `inline_job_concurrency: int = 2` and guard `InlineRunner` execution with
    `asyncio.Semaphore(settings.inline_job_concurrency)` so concurrent jobs cannot exhaust Cloud Run
    RAM/CPU.
- `api/src/kilndesigner_api/routes.py` & `api/src/kilndesigner_api/settings.py`:
  - Add a bounded per-IP `compute_limiter` (`compute_rate_limit_max: int = 20` requests per minute,
    reusing the bounded `AuthRateLimiter` pattern) on anonymous heavy POST routes:
    `/api/v2/resolved-cad`, `/api/v2/synthesize*`, and `/api/v2/design` when `run_firing=True`.

### Track 1 Verification
- Unit tests for `follows: ../secret.yaml`, `follows: /etc/passwd`, `borrowed: sub/x.yaml`, and
  symlink escapes in `core/tests/design2/test_loader.py` and `api/tests/test_v2_api.py`.
- API tests verifying `413` on oversized JSON/chunked payloads, alias-bomb YAML rejection in
  `_is_v2_input`, `tolerance_mm < 2.0` rejection, non-canonical tolerance skipping disk write,
  `bom.json`/`resolved_dxf` cache hits, `InlineRunner` semaphore cap, and `429` on `compute_limiter`
  bursts.
- Verify `docker/cloud-run-entrypoint.sh`, `.github/workflows/deploy-cloud-run.yml`, and
  `.github/workflows/deploy-staging.yml` match `KILNDESIGNER_TRUST_PROXY_HOPS=1` with no
  `--forwarded-allow-ips="*"`.

---

## Track 2 — Auth Lifecycle, Subdomain CSRF, Storage Quotas & Security Headers

_Addresses Findings #5, #6, #7, #8, and #9._

### 2.1 Cookie-Gated CSRF Protection for Sibling Subdomains
- `api/src/kilndesigner_api/main.py` (or `auth.py` middleware):
  - Because `SameSite=Lax` treats every `*.glazecalcapp.com` subdomain as same-site, validate
    `Origin` and `Sec-Fetch-Site` on mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`) **only
    when the `kilndesigner_session` cookie is present** (preserving `scripts/cloud_run_smoke.py` and
    cookie-less `httpx` tests).
  - Allow the request if `Origin` is in `{*settings.cors_origins, request_origin}`; otherwise
    reject with `403 Forbidden` when `Origin` is mismatched or `Sec-Fetch-Site` is `"cross-site"` or
    `"same-site"` without a matching `Origin`.

### 2.2 Per-User Storage Quotas & Credential Input Bounds
- `api/src/kilndesigner_api/settings.py` & `api/src/kilndesigner_api/routes.py`:
  - Add `max_designs_per_user: int = 100` and `max_versions_per_design: int = 100` to protect Neon's
    0.5 GB free tier; enforce inside `create_design` and `save_version` returning `409 Conflict`
    (or `403`/`422` matching API conventions) with a clear actionable message.
- `api/src/kilndesigner_api/schemas.py` (`SignInInput`, `SignUpInput`, lines 1011–1018, 1278–1284):
  - Add `max_length=256` on `password` and `max_length=320` on `email` to prevent Argon2/hash DoS on
    arbitrarily large password strings.

### 2.3 Account Self-Service, Admin Reset Helper & Privacy Disclosure
- `api/src/kilndesigner_api/routes.py` & `api/src/kilndesigner_api/schemas.py`:
  - Add `POST /api/auth/password` (authenticated): verify `current_password`, validate
    `new_password` (`min_length`, `max_length=256`), update password hash, and revoke other
    `UserSession` rows (keep current or rotate session cookie cleanly).
  - Add `DELETE /api/auth/account` (authenticated, requiring password or explicit confirmation):
    within a single transaction, explicitly delete `db.Design` rows where `owner_id == actor.id`
    (cascading to `DesignVersion`) **before** deleting `db.AppUser` (cascading to `UserSession`),
    clear the `kilndesigner_session` cookie, and avoid orphaned private designs (no Alembic
    migration needed per Guardrail 4).
  - Regenerate OpenAPI & TypeScript client:
    `uv run kilndesigner-openapi packages/api-client/openapi.json` and `npm run generate`.
- `api/src/kilndesigner_api/admin.py` (or existing CLI entrypoint):
  - Add a documented admin password-reset CLI helper for locked-out users while email recovery is
    out of scope.
- `web/src/pages/AuthPage.tsx`:
  - Add signed-in account management controls (Change Password form and Delete Account confirmation
    flow).
  - Add a concise signup privacy & session-cookie disclosure note explaining what is stored (email,
    hashed password, saved designs, essential `HttpOnly` session cookie; no third-party ad tracking).

### 2.4 Header-Safe `Content-Disposition` & Content-Security-Policy Headers
- `api/src/kilndesigner_api/routes.py` (`plan_dxf_v2`, lines 1134–1144, and
  `get_v2_resolved_plan_dxf`):
  - Slugify `spec_id` to safe ASCII (`[A-Za-z0-9._-]+`, fallback `"kiln"`) before constructing
    `Content-Disposition: attachment; filename="..."` to eliminate `500 UnicodeEncodeError` and
    quote/header injection on Unicode or punctuation-heavy spec IDs.
- `api/src/kilndesigner_api/main.py`:
  - Emit strict sandbox CSP (`default-src 'none'; style-src 'unsafe-inline'; img-src data:;`) on
    standalone HTML/SVG responses: `/api/v2/plan/html`, `/api/v2/plan/svg`, and
    `/api/v2/resolved/{id}/sheet.svg`.
  - Emit an SPA-compatible `Content-Security-Policy` header on HTML shell responses in both
    `api/src/kilndesigner_api/main.py` and `web/nginx.conf` (allowing self scripts/styles/workers,
    `blob:`/`data:` for CAD previews/downloads, and inline styles required by the UI without
    breaking Vite bundles or WebGL).

### Track 2 Verification
- `api/tests/test_auth.py`: CSRF tests (cookie + bad `Origin` -> `403`, cookie +
  `Sec-Fetch-Site: same-site` without matching `Origin` -> `403`, cookie-less smoke-test `POST` ->
  allowed), storage quota enforcement, `password`/`email` `max_length` validation,
  `POST /api/auth/password`, and `DELETE /api/auth/account` verifying zero orphaned `Design` rows.
- `api/tests/test_v2_api.py` & `api/tests/test_app.py`: Unicode/quoted `spec_id` on
  `POST /api/v2/plan/dxf` returns `200` with ASCII filename; CSP headers present on
  `/api/v2/plan/html`, `/api/v2/plan/svg`, `/api/v2/resolved/{id}/sheet.svg`, and `/`.
- `api/tests/test_openapi.py` passes after OpenAPI/client regeneration.

---

## Track 3 — Public Signed-Out Visitor UX, Catalog Compare & Compact Share URLs

_Addresses Findings #10, #11, and #12._

### 3.1 Eliminate Signed-Out Draft Loss & Add Zero-Account Actions
- `web/src/pages/NewDesign.tsx` (lines 404–420):
  - Persist unsaved editor drafts in `sessionStorage` under `kilndesigner.newDesignDraft.v1` and
    restore on return (including after opening `/signin` or `/signup` in a new tab).
  - Add zero-account action buttons: **Download YAML**, **Copy share link** (`/share?s=...`), and
    **Open full analysis** (navigating to `/share?s=...` for read-only inspection without signing in).
  - Preserve the existing signed-out `"Save and build"` `ErrorAlert` contract (`"This needs an
    account"` with `target="_blank"` `/signin` and `/signup` links) asserted by
    `web/src/pages/auth.test.tsx:250-296`.
- `web/src/auth.ts` (or `useAuthSession` hook):
  - Enable `refetchOnWindowFocus: true` so signing in inside the new tab automatically updates the
    parent tab's session state when the user switches back.
- `web/src/pages/SharePage.tsx` (lines 90–101) and `web/src/pages/ReferenceBrowser.tsx`
  (lines 417–428):
  - Preserve pending fork intent/YAML across sign-in instead of dropping the visitor on a raw `401`
    error state; offer clear sign-in guidance alongside zero-account local download/open-in-editor.

### 3.2 Add Public Catalog & Reference Kiln Comparison Mode on `/compare`
- `web/src/pages/ComparePage.tsx`:
  - Preserve the existing signed-out `.auth-callout` (`"Compare sets two of your saved designs..."`)
    required by `web/src/pages/auth.test.tsx:250-296`.
  - Add a public **Catalog & Reference Kilns** comparison mode usable without an account so
    first-time visitors can compare prebuilt reference designs and catalog specs side-by-side
    (dimensions, fuel/voltage, capacity, firing curve, BOM/CAD highlights) before signing up.

### 3.3 Compress `/share?s=` URLs with Deflate-Raw
- `web/src/share.ts`:
  - Encode share payloads using browser-native `CompressionStream('deflate-raw')` prefixed as
    `?s=z.<base64url>` (falling back gracefully when `CompressionStream` is unavailable, e.g., in
    minimal test environments), shrinking typical 3k–10k+ character tokens substantially.
  - Keep decoding strictly backward compatible with existing uncompressed `v: 1` `?s=<base64url>`
    tokens and legacy `?snapshot=` links.

### Track 3 Verification
- `web/src/pages/auth.test.tsx` continues passing all existing signed-out contracts verbatim.
- New Vitest tests for `sessionStorage` draft restore, `Download YAML` / `Copy share link` /
  `Open full analysis` on `NewDesign.tsx`, `refetchOnWindowFocus` config, pending-fork handling on
  `SharePage.tsx`/`ReferenceBrowser.tsx`, public Catalog & Reference Kiln compare on
  `ComparePage.tsx`, and deflate-raw round-trip + `v: 1` backward compatibility in `share.ts`.
- `npm run check`, `npm run coverage --workspace @kilndesigner/web` (stays `>= 98%` line coverage),
  and `npm run build --workspace @kilndesigner/web`.

---

## Track 4 — Crawlers/SEO, Life-Safety Disclaimers & Cloud Run Readiness Probe

_Addresses Findings #13, #14, and #15._

### 4.1 Add `/robots.txt`, Open Graph Metadata & Per-Route Document Titles
- `web/public/robots.txt`:
  - Add a real static `robots.txt` (allowing public marketing/catalog/reference pages, disallowing
    `/api/` and private `/designs/` routes) so crawlers receive `200 text/plain` instead of the SPA
    `200 text/html` fallback.
- `web/public/og-card.png` & `web/index.html`:
  - Add a clean static `og-card.png` social preview asset and wire `og:title`, `og:description`,
    `og:image`, `og:type`, and `twitter:card` (`summary_large_image`) tags in `web/index.html`.
- `web/src/router.tsx` (or route effect helper):
  - Set concise per-route `document.title` values across Landing, Designer, Reference Catalog,
    Compare, Share, Auth, and Design pages.

### 4.2 Surface Life-Safety, Code-Compliance & Refractory Handling Disclaimers
- `web/src/router.tsx`:
  - Add a compact global site footer noting that KilnDesigner outputs are engineering estimates, not
    stamped drawings or code certifications, and linking to safety/electrical/venting reminders.
- `web/src/components/V2HardwareView.tsx`:
  - Display a clear NEC/NFPA electrical, high-voltage, GFCI/disconnect, and gas-combustion venting
    compliance reminder alongside hardware and wiring outputs.
- `core/src/kilndesigner/v2/plans.py` (`build_plan_html`, lines 1400–1470) and
  `web/src/pages/SharePage.tsx`:
  - Include a printed **Safety, Codes & Refractory Handling Notice** (crystalline silica / ceramic
    fiber dust PPE, local electrical/fire/building permits, thermal clearance & kiln venting, and
    engineer/licensed-trade review before build/firing).

### 4.3 Add DB-Checking `GET /api/ready` & Expand Cloud Run Smoke Test
- `api/src/kilndesigner_api/routes.py` (lines 259–261):
  - Keep `GET /api/health` completely DB-free so Cloud Run liveness probes and Neon auto-suspend
    continue to behave cleanly.
  - Add `GET /api/ready` verifying `SELECT 1` with a short timeout and writability/existence of
    `data_dir`, returning `503 Service Unavailable` with diagnostic fields on failure.
- `scripts/cloud_run_smoke.py`:
  - Extend smoke verification to check `GET /api/ready` (`200`), `GET /robots.txt`
    (`200` with `text/plain` content type), and `Content-Security-Policy` headers on both the SPA
    shell and standalone HTML/SVG endpoints.

### Track 4 Verification
- `api/tests/test_app.py`: `/api/health` stays DB-free, `/api/ready` returns `200` when healthy and
  `503` on DB failure or missing `data_dir`.
- `core/tests/v2/test_v2_report.py` (or plans test): `build_plan_html` contains the Safety, Codes
  & Refractory Handling Notice.
- Vitest checks for per-route `document.title`, global footer, `V2HardwareView` NEC/NFPA notice, and
  `SharePage` disclaimer.
- `npm run build --workspace @kilndesigner/web` confirms `dist/robots.txt` and `dist/og-card.png`
  are emitted.

---

## Recommended Execution Order & Global Verification Gates

Execute Tracks **1 -> 2 -> 3 -> 4** sequentially in separate reviewable commits/PRs (with Track 1
merged before any public traffic is pointed at `kilndesigner.glazecalcapp.com`).

Run after every track (and as the final release gate):

1. `uv run ruff check .`
2. `uv run ruff format --check .`
3. `uv run pyright`
4. `uv run lint-imports`
5. `uv run python scripts/check_v2_contract.py`
6. `uv run python scripts/check_ci_shards.py`
7. Targeted pytest suites for touched packages + `api/tests/test_openapi.py`
8. `npm run check`
9. `npm run coverage --workspace @kilndesigner/web` (threshold `98%` lines)
10. `npm run build --workspace @kilndesigner/web`
