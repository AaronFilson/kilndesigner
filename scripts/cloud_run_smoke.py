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


def run_smoke(base_url: str, *, user: str | None = None, password: str | None = None) -> None:
    """Run all smoke assertions against ``base_url`` and raise AssertionError on failure."""
    auth = _auth_header(user, password)

    # 1. Health endpoint (also measures cold-start response time on a new revision)
    t0 = time.monotonic()
    st, _, body = _request(base_url, "/api/health")
    elapsed = time.monotonic() - t0
    assert st == 200, f"GET /api/health returned {st}: {body!r}"
    assert json.loads(body) == {"status": "ok"}, f"Unexpected /api/health payload: {body!r}"
    print(f"[ok] GET /api/health -> 200 in {elapsed:.2f}s")

    # 2. SPA HTML shell + security headers + hashed JS asset discovery
    st, hdrs, body = _request(base_url, "/", headers=auth)
    assert st == 200, f"GET / returned {st}"
    html = body.decode("utf-8")
    assert '<div id="root">' in html, "Root HTML missing #root container"
    assert hdrs.get("x-content-type-options") == "nosniff", f"Bad nosniff header: {hdrs}"
    assert hdrs.get("x-frame-options") == "DENY", f"Bad X-Frame-Options header: {hdrs}"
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

    # 4. Deep SPA route fallback + missing /api/* JSON 404 isolation
    st, _, ref_body = _request(base_url, "/reference", headers=auth)
    assert st == 200, f"GET /reference returned {st}"
    assert '<div id="root">' in ref_body.decode("utf-8"), "GET /reference did not return SPA shell"
    st, _, missing_api = _request(base_url, "/api/does-not-exist", headers=auth)
    assert st == 404, f"Expected 404 for /api/does-not-exist, got {st}"
    assert json.loads(missing_api).get("detail") == "Not Found"
    print("[ok] SPA fallback and /api/* 404 isolation")

    # 5. Catalog + Postgres-backed /api/designs + Engine v2 geometry computation
    st, _, cat_body = _request(base_url, "/api/v2/catalog", headers=auth)
    assert st == 200, f"GET /api/v2/catalog returned {st}"
    items = json.loads(cat_body)
    assert any(item.get("id") == "fast-fire" for item in items), "fast-fire missing from catalog"

    st, _, ff_body = _request(base_url, "/api/v2/catalog/fast-fire", headers=auth)
    assert st == 200, f"GET /api/v2/catalog/fast-fire returned {st}"
    ff_source = json.loads(ff_body)["source"]

    st, _, designs_body = _request(base_url, "/api/designs", headers=auth)
    assert st == 200, (
        f"GET /api/designs returned {st} (Postgres/migrations issue?): {designs_body!r}"
    )
    assert isinstance(json.loads(designs_body), list), "GET /api/designs did not return a JSON list"

    st, _, geom_body = _request(
        base_url, "/api/v2/geometry", headers=auth, json_body={"source": ff_source}
    )
    assert st == 200, f"POST /api/v2/geometry returned {st}: {geom_body!r}"
    geom = json.loads(geom_body)
    assert geom.get("chambers"), f"Unexpected geometry payload: {geom!r}"
    print("[ok] /api/v2/catalog, /api/designs (Postgres), and /api/v2/geometry passed")


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("SMOKE_URL", "")
    if not url:
        print("Usage: python scripts/cloud_run_smoke.py <BASE_URL>", file=sys.stderr)
        return 2
    user = os.environ.get("SMOKE_USER") or None
    password = os.environ.get("SMOKE_PASSWORD") or None
    run_smoke(url, user=user, password=password)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
