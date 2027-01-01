# Adversarial Review Remediation & Launch Seal Plan

_Drafted 2026-12-24 after the adversarial red-team audit of the uncommitted Plan 03 + Plan 04
working tree (`3,025` Python tests across CI shards, `153` Vitest tests at `98.54%` line
coverage)._

## Executive Summary & Validation Audit

All 12 adversarial findings held up on code inspection and are organized below into four PR-sized
tracks: P0 crash/UI/OpenCascade fixes first, then P1 Neon budget/rate-limit/proxy/middleware
hardening, then P2 path-oracle/quota/erasure/draft UX fixes, and finally P3 shareable compare URLs,
proxy header alignment, and deflate Huffman table validation.

### Key Architectural & Test-Compatibility Guardrails Discovered During Validation

1. **Multi-Day Wood Kiln Compatibility (`examples/design2/fujiwara-bizen.yaml:1187`):**
   Published Bizen wood firings run `7 d` (`604,800` s, and `816,480` s with `resolve=True`'s
   `1.35×` headroom). Engine-level `MAX_FIRING_DURATION_S` in `core/src/kilndesigner/v2/report.py`
   must be set to `21.0 * 86_400.0` (`1,814,400.0` s = 21 days, which at `sample = 600` s yields
   at most `3,024` sample points = 24 KB) paired with a hard `MAX_SPAN_SAMPLES = 10_000`
   sample-spacing floor in `core/src/kilndesigner/v2/heat/firing.py:373`—eliminating the 48 GB
   `np.arange` OOM crash while keeping every 7–14 day wood/anagama reference benchmark valid.
2. **HTTP Mesh Tolerance Snapping Compatibility
   (`api/tests/test_v2_resolve_synthesize_api.py:164`):**
   `test_v2_resolve_synthesize_api.py` calls
   `GET /api/v2/resolved/skutt-km-1227-3/mesh?tolerance_mm=6.0` and expects `200 OK`, while
   `core/tests/resolved/test_surface.py:356` calls Python `resolved_mesh_3d(..., tolerance_mm=6.0)`
   directly to test LRU keying. Keep exact float keying inside Python `resolved_mesh_3d`, while
   snapping HTTP `GET /api/v2/resolved/{model_id}/mesh` inputs (`[2.0, 20.0]`, default `4.0`) to
   the nearest canonical bucket in `(2.0, 4.0, 8.0)` so HTTP tests stay `200 OK` and arbitrary
   float cache-busting collapses onto 3 disk-backed keys.
3. **Bare `/compare` Signed-Out Test Contract (`web/src/pages/auth.test.tsx:250-268`):**
   When adding `?mode=catalog&left=...&right=...` URL state to `ComparePage.tsx`, keep default
   `mode = "saved"` whenever `search.mode !== "catalog"` so bare `/compare` fires zero
   `/api/v2/catalog` requests on mount and `screen.queryByText("Loading…")` remains `null`.
4. **Trusted `X-Forwarded-Proto` Hop Discipline (`api/tests/test_auth.py:137, 520`):**
   Reading `X-Forwarded-Proto` from the rightmost trusted hop only when `trust_proxy_hops > 0`
   (matching `_client_ip`) prevents plain-HTTP header spoofing; update `test_auth.py` proxy-header
   test cases to pass `trust_proxy_hops=1` when simulating a reverse proxy and assert spoofed
   `X-Forwarded-Proto` is ignored when `trust_proxy_hops=0`.

### Status of All 12 Adversarial Findings

| # | Area | Severity | Track | Status |
|---|---|---|---|---|
| 1 | 1-request `np.arange` OOM bypass via YAML `firing.target_time` / `target_firing_hours` | P0 | Track 1.1 | **Done** |
| 2 | `AccountManagement` (password change & delete) unreachable from UI once signed in | P0 | Track 1.2 | **Done** |
| 3 | Un-rate-limited `_OCCT_LOCK` float DoS, default `2.0` prewarm miss, read-only `.cache` & path leak | P0 | Track 1.3 | **Done** |
| 4 | Neon free-tier budget exhaustion via uncached `GET /api/ready` & dead session cookies | P1 | Track 2.1 | **Done** |
| 5 | Un-rate-limited heavy `design_spec` POSTs (`/v2/design`, `/v2/plan/html`, `/v2/engineering`, `/v2/checks`) | P1 | Track 2.2 | **Done** |
| 6 | Proxy IP collapse in `compose.yaml` (`0` -> `1`) and `compose.prod.yaml` (`2` hops) | P1 | Track 2.3 | **Done** |
| 7 | Middleware order, duplicate `Content-Length`, leftmost `X-Forwarded-Proto` & CSRF `Referer` gap | P1 | Track 2.4 | **Done** |
| 8 | Unsanitized `kiln_id` filesystem existence oracle in `GET /api/v2/reference/{kiln_id}` | P2 | Track 3.1 | **Done** |
| 9 | Quota TOCTOU race, concurrent `save_version` `500` & orphaned build/sim artifacts on delete | P2 | Track 3.2 | **Done** |
| 10 | Blank-tab `noopener` fork loss, `synthSeed` draft wipe, missing Clear button & stale check name | P2 | Track 3.3 | **Done** |
| 11 | Public Catalog compare mode on `/compare` not URL-addressable & resets on refresh | P3 | Track 4.1 | **Done** |
| 12 | Dead server-level CSP in `web/nginx.conf`, `Caddyfile` header drift & Kraft check in `deflateRaw.ts` | P3 | Track 4.2 | **Done** |

---

## Track 1 — P0 Exploit Closures, Account UI Reachability & OpenCascade Cache Integrity

_Addresses Findings #1, #2, and #3._

### 1.1 Close 1-Request `np.arange` OOM Bypass in Firing Duration Resolution
- `core/src/kilndesigner/v2/report.py` (`_resolve_firing_limit`, lines 396–416):
  - Define `MAX_FIRING_DURATION_S = 21.0 * 86_400.0` (`1,814,400.0` s = 21 days) and enforce it
    across both explicit `firing_limit_s` and YAML `firing_time_from_spec(spec)` (including after
    `resolve=True`'s `1.35×` headroom), raising `NotModelledError` when exceeded.
- `core/src/kilndesigner/v2/heat/firing.py` (`fire`, line 373):
  - Define `MAX_SPAN_SAMPLES = 10_000` and clamp
    `eff_sample = max(float(sample), (t1 - t0) / MAX_SPAN_SAMPLES)` before
    `np.arange(t0, t1, eff_sample)` so no direct caller can ever trigger a multi-GB allocation.
- `api/src/kilndesigner_api/schemas.py` (`V2SynthesizeRequest.target_firing_hours`, line 1061):
  - Add `le=336.0` (14 days).
  - Regenerate OpenAPI & client:
    `uv run kilndesigner-openapi packages/api-client/openapi.json` and `npm run generate`.

### 1.2 Expose `/account` Route & Clickable Signed-In Topbar Link
- `web/src/pages/AuthPage.tsx`:
  - Extend `mode` prop to `"signin" | "signup" | "account"`, rendering `<h1>Account</h1>` with
    `<AccountManagement />` when signed in (or a sign-in callout pointing to `/signin` when
    signed out).
- `web/src/router.tsx` (lines 76–91, 130–145):
  - Register `/account`, map `routeTitle("/account")` to `"Account · Kilndesigner"`, and replace
    the non-clickable signed-in `.topbar-user` `<span>` with
    `<Link to="/account" className="nav-link topbar-user" title={user.email}>`.

### 1.3 Snap HTTP Mesh `tolerance_mm` to Canonical Buckets, Fix `.cache` Ownership & Sanitize 404s
- `api/src/kilndesigner_api/routes.py` (`get_v2_resolved_mesh`, lines 1587–1607):
  - Change default `tolerance_mm` from `2.0` to `4.0` (matching `PREWARM_TOLERANCES=4.0`).
  - Snap incoming HTTP query values in `[2.0, 20.0]` to
    `min((2.0, 4.0, 8.0), key=lambda c: abs(c - tolerance_mm))` before calling `resolved_mesh_3d`
    (preserving `test_v2_resolve_synthesize_api.py`'s `tolerance_mm=6.0` test per Guardrail 2 while
    eliminating arbitrary-float `_OCCT_LOCK` cache-busting).
  - Return a generic `"no such resolved model"` detail on `FileNotFoundError` across all five
    `/v2/resolved/{model_id}*` routes (no internal path leak).
- `core/src/kilndesigner/resolved/surface.py` (`_resolve_yaml_path`, lines 210–217):
  - Reject `"\x00"`, verify `candidate.resolve().is_relative_to(base)` and
    `candidate.resolve().parent == base`, and omit host filesystem paths from `FileNotFoundError`.
- `Dockerfile` and `docker/cloud-run.Dockerfile`:
  - Add `mkdir -p /app/examples/resolved/.cache && chown -R kilndesigner:kilndesigner /app/examples/resolved/.cache`
    so runtime canonical meshes (`2.0`, `8.0`) and `plan-{units}.dxf` persist cleanly under
    `USER kilndesigner`.

### Track 1 Verification
- Unit tests verifying `_resolve_firing_limit` rejects `1e9 hours` (`NotModelledError`) while
  accepting 7-day `fujiwara-bizen`, `fire()` clamps `eff_sample` to `<= 10_000` points, and
  `V2SynthesizeRequest` rejects `target_firing_hours > 336`.
- Vitest asserting signed-in topbar links to `/account`, rendering `<h1>Account</h1>` with Change
  Password and Delete Account forms.
- API & core tests asserting HTTP `mesh?tolerance_mm=2.001..2.020` snap cleanly onto canonical
  bucket `2.0`, default is `4.0`, `_resolve_yaml_path` rejects `"\x00"` and symlink escapes, and
  404 responses contain no filesystem paths.

---

## Track 2 — P1 Neon Budget Protection, Analysis Rate Limits, Proxy Hops & Middleware Stack

_Addresses Findings #4, #5, #6, and #7._

### 2.1 Protect Neon Auto-Suspend (`GET /api/ready` TTL Cache & Dead Session-Cookie Cleanup)
- `api/src/kilndesigner_api/routes.py` (`auth_session`, line 1815):
  - When `auth.SESSION_COOKIE` is present in `request.cookies` but `actor is None`, call
    `_clear_session_cookie(response, request)` and charge `auth_limiter` so expired or bogus
    cookies cannot keep waking Neon Postgres on every anonymous page visit.
- `api/src/kilndesigner_api/routes.py` (`ready`, line 265), `settings.py`, and `main.py:130`:
  - Add `ready_cache_seconds: int = 30` and cache healthy DB probe results in app state so
    frequent uptime polls do not prevent Neon auto-suspend.
  - Rate-limit uncached `/api/ready` probes.
  - Replace `os.access(..., os.W_OK)` with a real temp-file write + unlink check inside
    `settings.data_dir`.
  - Exempt `GET /api/ready` alongside `GET /api/health` in `_install_basic_auth`.

### 2.2 Rate-Limit All `design_spec`-Backed Anonymous POST Endpoints
- `api/src/kilndesigner_api/settings.py`, `main.py`, and `routes.py`:
  - Add `analysis_rate_limit_max: int = 60` req/min (`app.state.analysis_limiter`) and helper
    `_check_analysis_rate_limit(request)`.
  - Apply `_check_analysis_rate_limit(request)` to `POST /api/v2/design` (non-firing),
    `POST /api/v2/plan/html`, `POST /api/v2/engineering`, and `POST /api/v2/checks` so 4-tab
    `/share?s=` browsing works smoothly while flood scripts hit `429`.
  - Keep the stricter `compute_rate_limit_max = 20` req/min on transient firing (`run_firing=True`)
    and OpenCascade B-Rep synthesis/CAD endpoints.

### 2.3 Fix `KILNDESIGNER_TRUST_PROXY_HOPS` Defaults in Compose Topologies
- `compose.yaml` (line 68):
  - Default `KILNDESIGNER_TRUST_PROXY_HOPS` to `1` because `api` has no host-published port and
    receives all traffic through the bundled `web` Nginx proxy.
- `compose.prod.yaml`:
  - Override `api.environment.KILNDESIGNER_TRUST_PROXY_HOPS` to
    `${KILNDESIGNER_TRUST_PROXY_HOPS:-2}` for the two-hop `caddy -> web -> api` chain.

### 2.4 Fix Middleware Ordering, Duplicate `Content-Length`, Trusted `X-Forwarded-Proto` & CSRF `Referer`
- `api/src/kilndesigner_api/main.py` and `routes.py`:
  - Centralize `is_https_request(request, trust_proxy_hops)`: ignore `X-Forwarded-Proto` when
    `trust_proxy_hops <= 0` and read the rightmost trusted hop otherwise (per Guardrail 4).
  - In `_MaxBodySizeMiddleware`: inspect **all** `content-length` headers (rejecting conflicting,
    negative, malformed, or `> max_bytes` values) and enforce streamed body limits across all HTTP
    methods.
  - Reorder middleware registration in `create_app` so `CORSMiddleware` and
    `_security_headers_middleware` wrap `_basic_auth_middleware`, `_MaxBodySizeMiddleware`, and
    `_csrf_middleware` (allowing `OPTIONS` preflights under Basic Auth, rejecting unauthenticated
    Basic Auth requests before buffering 1 MiB bodies, and ensuring `401`/`403`/`413` responses
    carry security and CORS headers).
  - In `_csrf_middleware`: when both `Origin` and `Sec-Fetch-Site` are absent on a
    cookie-authenticated mutating request, validate the `Referer` header's origin if present.

### Track 2 Verification
- API tests for `auth_session` clearing dead cookies and rate-limiting bogus cookies; `/api/ready`
  caching healthy results for `ready_cache_seconds`, real temp-file write check, and Basic Auth
  exemption; `analysis_limiter` returning `429` on `/v2/design`, `/v2/plan/html`, `/v2/engineering`,
  and `/v2/checks` bursts.
- Middleware tests verifying duplicate/conflicting `Content-Length` -> `413`, `413`/`403`/`401`
  responses include security headers, Basic Auth rejects oversized bodies before buffering,
  spoofed `X-Forwarded-Proto: https` is ignored at `trust_proxy_hops=0`, and foreign `Referer`
  triggers `403` when `Origin` and `Sec-Fetch-Site` are absent.
- Updated `api/tests/test_auth.py` proxy tests passing `trust_proxy_hops=1` per Guardrail 4.

---

## Track 3 — P2 Reference Path Oracle, Quota/Erasure Hygiene & Draft UX Fixes

_Addresses Findings #8, #9, and #10._

### 3.1 Close `GET /api/v2/reference/{kiln_id}` YAML Existence Oracle
- `api/src/kilndesigner_api/routes.py` (`_reference_facts_response`, line 1437):
  - Replace `spec_path = _design2_dir() / f"{kiln_id}.yaml"` / `spec_path.exists()` with
    `safe_sibling_yaml(_design2_dir(), kiln_id) is not None`.

### 3.2 Serialize Quota Checks, Handle Version Race `IntegrityError` & Purge Orphaned Artifacts
- `api/src/kilndesigner_api/routes.py` (`create_design`, `save_version`, `delete_design`,
  `auth_delete_account`):
  - Lock the owning `db.AppUser` row (`SELECT ... FOR UPDATE`) before counting designs against
    `max_designs_per_user`.
  - Wrap `save_version` commit in `try ... except IntegrityError` returning `409 Conflict` when
    concurrent saves collide on `UniqueConstraint("design_id", "number")`.
  - Add `_purge_unreferenced_build_keys(s, settings, keys)` that, after deleting a design or
    account, removes `db.Build` / `db.Simulation` rows no longer referenced by any `DesignVersion`
    and deletes their corresponding `<data_dir>/{builds,simulations}/<key>` directories.

### 3.3 Fix Blank-Tab Fork Handoff, `synthSeed` Draft Wipe, `"Clear draft"` Action & Stale Check Name
- `web/src/pages/NewDesign.tsx`, `SharePage.tsx`, `ReferenceBrowser.tsx`, and `testSetup.ts`:
  - Save pending fork drafts in a 30-minute-TTL `localStorage` entry
    (`kilndesigner.pendingFork.v1`) so `target="_blank" rel="noopener"` sign-in tabs can hydrate
    them cleanly on `/designs/new` (and clear `localStorage` pending fork key in `testSetup.ts`).
  - Avoid overwriting an existing `sessionStorage` draft when `/designs/new` mounts with
    `synthSeed` and `source === null`.
  - Add a `"Clear draft"` button in the `NewDesign.tsx` toolbar to discard unsaved drafts and
    clear `sessionStorage`.
  - Clear `checkResult` and `checkError` immediately whenever `source` changes via upload,
    starter selection, wizard, or edits so `"Download YAML"` and `"Copy share link"` never reuse
    the previous design's `checkResult.name`.

### Track 3 Verification
- API tests verifying `GET /api/v2/reference/..%5c..%5ccompose` returns `404` identically to
  missing IDs, `save_version` `IntegrityError` maps to `409`, and `delete_design` /
  `DELETE /api/auth/account` purge unreferenced `Build`/`Simulation` rows and disk folders while
  preserving shared build keys still referenced by another design.
- Vitest tests for `kilndesigner.pendingFork.v1` hydration & TTL expiry, `synthSeed` preserving
  prior drafts, `"Clear draft"` button clearing editor & storage, and immediate clearing of
  `checkResult` on starter switch/upload.

---

## Track 4 — P3 Shareable Catalog Compare URLs, Proxy CSP Cleanup & Deflate Kraft Check

_Addresses Findings #11 and #12._

### 4.1 Sync Public Catalog Compare Mode & Selections to URL Search Params
- `web/src/router.tsx` (`compareSearch`) and `web/src/pages/ComparePage.tsx`:
  - Extend `compareSearch` to accept `mode?: "saved" | "catalog"` alongside `left` and `right`.
  - Keep default `mode = "saved"` when `search.mode !== "catalog"` so bare `/compare` preserves
    `auth.test.tsx`'s signed-out `.auth-callout` contract (Guardrail 3).
  - Sync mode switches and left/right catalog kiln selections to URL search params via
    `navigate({ replace: true, search: ... })` so catalog comparisons survive refreshes and are
    shareable via `?mode=catalog&left=<id>&right=<id>`.

### 4.2 Align `web/nginx.conf` / `deploy/Caddyfile` Headers & Check Kraft's Inequality in `deflateRaw.ts`
- `web/nginx.conf` and `deploy/Caddyfile`:
  - Remove the dead server-level `add_header Content-Security-Policy ...` block in
    `web/nginx.conf`, align `X-Frame-Options: DENY` and `frame-ancestors 'none'` across
    `nginx.conf`, FastAPI, and `Caddyfile`, and ensure `Caddyfile` passes API/SPA CSP headers
    through intact.
- `web/src/deflateRaw.ts` (`buildHuffman`):
  - Validate Kraft's inequality (`left = 1; for len in 1..maxBits: left = (left << 1) - counts[len]; if left < 0 return null`) so over-subscribed dynamic Huffman code-length tables are rejected upfront.

### Track 4 Verification
- Vitest tests covering `/compare?mode=catalog&left=kiln-a&right=kiln-b` deep-linking & refresh
  persistence while bare `/compare` continues passing `auth.test.tsx` unchanged.
- `web/src/share.test.ts` test verifying `buildHuffman` rejects an over-subscribed dynamic Huffman
  table.
- Inspect `web/nginx.conf` and `deploy/Caddyfile` header alignment (`DENY` / `frame-ancestors 'none'`).

---

## Recommended Execution Order & Global Verification Gates

Execute Tracks **1 -> 2 -> 3 -> 4** sequentially in focused commits/PRs (with Track 1 and Track 2
completed before cutting the public launch commit).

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
