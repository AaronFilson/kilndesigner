"""Live HTTP smoke checks for Kilndesigner on Google Cloud Run (docs/CLOUD_RUN.md).

Uses only the Python standard library so CI jobs can verify candidate and
production URLs with zero npm/Playwright setup and no GCP credentials.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Sequence


def _auth_header(user: str | None, password: str | None) -> dict[str, str]:
    if user and password:
        token = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
        return {"Authorization": f"Basic {token}"}
    return {}


def _request(
    base_url: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, object] | None = None,
    timeout: float = 60.0,
) -> tuple[int, dict[str, str], bytes]:
    url = base_url.rstrip("/") + path
    req_headers = dict(headers or {})
    data: bytes | None = None
    method = "GET"
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, {k.lower(): v for k, v in err.headers.items()}, err.read()


def run_smoke(
    base_url: str,
    *,
    user: str | None = None,
    password: str | None = None,
    expected_site_label: str | None = None,
    resolved_models: Sequence[str] | None = None,
) -> None:
    """Run all smoke assertions against ``base_url`` and raise AssertionError on failure."""
    auth = _auth_header(user, password)

    # 1. Health & readiness endpoints (also measures cold-start response time on a new revision)
    t0 = time.monotonic()
    st, _, body = _request(base_url, "/api/health")
    elapsed = time.monotonic() - t0
    assert st == 200, f"GET /api/health returned {st}: {body!r}"
    assert json.loads(body) == {"status": "ok"}, f"Unexpected /api/health payload: {body!r}"
    print(f"[ok] GET /api/health -> 200 in {elapsed:.2f}s")

    st_r, _, r_body = _request(base_url, "/api/ready", headers=auth)
    assert st_r == 200, f"GET /api/ready returned {st_r}: {r_body!r}"
    ready_payload = json.loads(r_body)
    assert ready_payload.get("status") == "ok", f"Unexpected /api/ready payload: {ready_payload!r}"
    print("[ok] GET /api/ready -> 200 (database & data_dir ok)")

    # 2. SPA HTML shell + security headers + hashed JS asset discovery
    st, hdrs, body = _request(base_url, "/", headers=auth)
    assert st == 200, f"GET / returned {st}"
    html = body.decode("utf-8")
    assert '<div id="root">' in html, "Root HTML missing #root container"
    assert hdrs.get("x-content-type-options") == "nosniff", f"Bad nosniff header: {hdrs}"
    assert hdrs.get("x-frame-options") == "DENY", f"Bad X-Frame-Options header: {hdrs}"
    assert "default-src 'self'" in hdrs.get("content-security-policy", ""), (
        f"Missing SPA Content-Security-Policy header: {hdrs}"
    )
    if expected_site_label == "staging":
        robots = hdrs.get("x-robots-tag", "").lower()
        assert "noindex" in robots, f"Expected X-Robots-Tag noindex on staging, got {hdrs}"
    match = re.search(r'(?:src|href)="(/assets/[^"]+\.js)"', html)
    assert match is not None, f"Could not find /assets/*.js reference in HTML: {html[:500]!r}"
    asset_path = match.group(1)
    print(f"[ok] GET / -> 200 (asset {asset_path})")

    # 3. Hashed JS asset served compressed and immutably cacheable
    st, asset_hdrs, asset_body = _request(
        base_url, asset_path, headers={**auth, "Accept-Encoding": "gzip"}
    )
    assert st == 200, f"GET {asset_path} returned {st}"
    assert len(asset_body) > 0, f"GET {asset_path} returned empty body"
    assert "immutable" in asset_hdrs.get("cache-control", ""), (
        f"Expected immutable Cache-Control on {asset_path}, got {asset_hdrs.get('cache-control')!r}"
    )
    assert "gzip" in asset_hdrs.get("content-encoding", ""), (
        f"Expected gzip Content-Encoding on {asset_path}, "
        f"got {asset_hdrs.get('content-encoding')!r}"
    )
    print(f"[ok] GET {asset_path} -> 200 gzip immutable")

    # 4. Deep SPA route fallback + auth routes + missing /api/* JSON 404 isolation
    for spa_route in ("/reference", "/signin", "/signup"):
        st, _, spa_body = _request(base_url, spa_route, headers=auth)
        assert st == 200, f"GET {spa_route} returned {st}"
        assert '<div id="root">' in spa_body.decode("utf-8"), (
            f"GET {spa_route} did not return SPA shell"
        )
    st, _, missing_api = _request(base_url, "/api/does-not-exist", headers=auth)
    assert st == 404, f"Expected 404 for /api/does-not-exist, got {st}"
    assert json.loads(missing_api).get("detail") == "Not Found"
    st_rob, rob_hdrs, rob_body = _request(base_url, "/robots.txt", headers=auth)
    assert st_rob == 200, f"GET /robots.txt returned {st_rob}"
    assert "text/plain" in rob_hdrs.get("content-type", "").lower(), (
        f"Expected text/plain Content-Type for /robots.txt, got {rob_hdrs}"
    )
    assert "Disallow: /api/" in rob_body.decode("utf-8"), (
        f"Unexpected /robots.txt body: {rob_body!r}"
    )
    print("[ok] SPA fallback, /robots.txt (text/plain), and /api/* 404 isolation")

    # 5. Auth session metadata + Postgres check + Engine v2 catalog/geometry
    st, _, sess_body = _request(base_url, "/api/auth/session", headers=auth)
    assert st == 200, f"GET /api/auth/session returned {st}: {sess_body!r}"
    sess = json.loads(sess_body)
    if expected_site_label is not None:
        assert sess.get("site_label") == expected_site_label, (
            f"Expected site_label={expected_site_label!r}, got {sess!r}"
        )

    st, _, cat_body = _request(base_url, "/api/v2/catalog", headers=auth)
    assert st == 200, f"GET /api/v2/catalog returned {st}"
    items = json.loads(cat_body)
    assert any(item.get("id") == "fast-fire" for item in items), "fast-fire missing from catalog"

    st, _, ff_body = _request(base_url, "/api/v2/catalog/fast-fire", headers=auth)
    assert st == 200, f"GET /api/v2/catalog/fast-fire returned {st}"
    ff_source = json.loads(ff_body)["source"]

    st, _, designs_body = _request(base_url, "/api/designs", headers=auth)
    if sess.get("auth_required"):
        assert st == 401, (
            f"Expected 401 from GET /api/designs when auth_required=true, "
            f"got {st}: {designs_body!r}"
        )
        # Exercise Postgres app_user table without writing any test rows.
        st_in, _, signin_body = _request(
            base_url,
            "/api/auth/signin",
            headers=auth,
            json_body={"email": "smoke-probe@invalid.example", "password": "smoke-probe-password"},
        )
        assert st_in == 401, (
            f"POST /api/auth/signin probe returned {st_in} (Postgres/0003 issue?): {signin_body!r}"
        )
    else:
        assert st == 200, (
            f"GET /api/designs returned {st} (Postgres/migrations issue?): {designs_body!r}"
        )
        assert isinstance(json.loads(designs_body), list), (
            "GET /api/designs did not return a JSON list"
        )

    st, _, bom_body = _request(
        base_url, "/api/v2/bom", headers=auth, json_body={"source": ff_source}
    )
    assert st == 200, f"POST /api/v2/bom returned {st}: {bom_body!r}"
    bom = json.loads(bom_body)
    assert bom.get("total_bricks", 0) > 0, f"Unexpected BOM payload: {bom!r}"
    print("[ok] /api/auth/session, /api/v2/catalog, Postgres check, and /api/v2/bom passed")

    # 6. Reference facts + OpenCascade resolved CAD models (verifies libGL/X11 & examples/resolved)
    st, _, ref_body = _request(base_url, "/api/v2/reference/fast-fire", headers=auth)
    assert st == 200, f"GET /api/v2/reference/fast-fire returned {st}: {ref_body!r}"
    ref = json.loads(ref_body)
    assert "olsen-fast-fire" in ref.get("resolved_cad_ids", []), (
        f"Expected olsen-fast-fire in resolved_cad_ids, got {ref!r}"
    )

    st, _, res_body = _request(base_url, "/api/v2/resolved", headers=auth)
    assert st == 200, f"GET /api/v2/resolved returned {st}: {res_body!r}"
    resolved_items = json.loads(res_body)
    resolved_ids = {item.get("id") for item in resolved_items}
    assert {"olsen-fast-fire", "skutt-km-1227-3", "bidai", "kawaii"} <= resolved_ids, (
        f"Expected resolved CAD models in /api/v2/resolved, got {resolved_ids!r}"
    )

    target_models = sorted(resolved_ids)
    if resolved_models:
        requested = sorted({m.strip() for m in resolved_models if m.strip()})
        missing = sorted(set(requested) - resolved_ids)
        assert not missing, f"Requested smoke models missing from /api/v2/resolved: {missing}"
        target_models = requested

    for model_id in target_models:
        st_d, _, d_body = _request(base_url, f"/api/v2/resolved/{model_id}", headers=auth)
        assert st_d == 200, f"GET /api/v2/resolved/{model_id} returned {st_d}: {d_body!r}"
        part_count = json.loads(d_body).get("part_count", 0)
        assert part_count > 0, f"Unexpected {model_id} detail: {d_body!r}"
        if model_id == "kawaii":
            assert part_count >= 3000, f"Unexpected kawaii part count: {part_count}"

        st_m, _, m_body = _request(
            base_url, f"/api/v2/resolved/{model_id}/mesh?tolerance_mm=4", headers=auth
        )
        assert st_m == 200, f"GET /api/v2/resolved/{model_id}/mesh returned {st_m}"
        assert json.loads(m_body).get("part_count", 0) > 0, f"Unexpected {model_id} mesh payload"

        st_s, s_hdrs, s_body = _request(
            base_url, f"/api/v2/resolved/{model_id}/sheet.svg", headers=auth
        )
        assert st_s == 200, f"GET /api/v2/resolved/{model_id}/sheet.svg returned {st_s}"
        assert "default-src 'none'" in s_hdrs.get("content-security-policy", ""), (
            f"Missing sandbox CSP on {model_id} sheet.svg: {s_hdrs}"
        )
        assert "<svg" in s_body.decode("utf-8"), f"Unexpected {model_id} sheet.svg payload"

    print(
        f"[ok] /api/v2/reference/fast-fire and {len(target_models)}/{len(resolved_items)} "
        "/api/v2/resolved models (detail, mesh, sheet.svg)"
    )

    # 7. Hosted Streamable HTTP MCP endpoint (/mcp)
    st_mcp, _, mcp_body = _request(
        base_url,
        "/mcp",
        headers={**auth, "Accept": "application/json, text/event-stream"},
        json_body={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert st_mcp == 200, f"POST /mcp tools/list returned {st_mcp}: {mcp_body!r}"
    mcp_tools = {
        t.get("name")
        for t in json.loads(mcp_body).get("result", {}).get("tools", [])
        if isinstance(t, dict)
    }
    assert {
        "analyze_resolved_kiln",
        "compare_firing_log",
        "describe_cast_burner_mold_kits",
    } <= mcp_tools, f"Missing expected MCP tools in /mcp tools/list: {mcp_tools!r}"
    print(f"[ok] POST /mcp tools/list -> 200 ({len(mcp_tools)} tools)")


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SMOKE_URL", "")
    if not url:
        print("Usage: python scripts/cloud_run_smoke.py <BASE_URL>", file=sys.stderr)
        return 2
    user = os.environ.get("SMOKE_USER") or None
    password = os.environ.get("SMOKE_PASSWORD") or None
    expected_site_label = os.environ.get("SMOKE_SITE_LABEL") or None
    raw_models = os.environ.get("SMOKE_RESOLVED_MODELS", "").strip()
    resolved_models = [m.strip() for m in raw_models.split(",") if m.strip()] or None
    run_smoke(
        url,
        user=user,
        password=password,
        expected_site_label=expected_site_label,
        resolved_models=resolved_models,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
