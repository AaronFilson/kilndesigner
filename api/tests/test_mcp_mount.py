"""Tests for the hosted Streamable HTTP /mcp ASGI mount and security middleware."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import anyio
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from kilndesigner_api.auth import AuthRateLimiter
from kilndesigner_api.mcp_mount import (
    HostOriginRateLimitMcpMiddleware,
    create_mcp_asgi,
    mcp_lifespan,
)

_MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}
_INIT_PAYLOAD: dict[str, Any] = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "1.0"},
    },
}
_LIST_TOOLS_PAYLOAD: dict[str, Any] = {
    "jsonrpc": "2.0",
    "id": 2,
    "method": "tools/list",
    "params": {},
}


async def _call_asgi(
    app: HostOriginRateLimitMcpMiddleware,
    scope: Scope,
) -> tuple[int, dict[str, Any]]:
    messages: list[dict[str, Any]] = []

    async def recv() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg: Any) -> None:
        messages.append(dict(msg))

    await app(scope, recv, send)
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    import json

    return int(start["status"]), json.loads(body.decode("utf-8")) if body else {}


def test_host_origin_and_proxy_validation_via_asgi() -> None:
    seen_paths: list[str] = []

    async def ok_app(scope: Scope, receive: Receive, send: Send) -> None:
        seen_paths.append(str(scope["path"]))
        resp = JSONResponse({"ok": True})
        await resp(scope, receive, send)

    mw = HostOriginRateLimitMcpMiddleware(
        ok_app,
        allowed_origins={
            "https://kilndesigner.glazecalcapp.com/",
            "http://LocalHost:5173",
            "not-an-origin",
        },
        allowed_hosts={"custom.internal", "bad host ignored"},
        limiter=AuthRateLimiter(max_requests=2),
        trust_proxy_hops=1,
    )

    def make_scope(
        *,
        host: str | None = "localhost:8080",
        origin: str | None = None,
        scheme: str = "http",
        extra_headers: list[tuple[bytes, bytes]] | None = None,
        client: tuple[str, int] | None = ("10.0.0.1", 1234),
        path: str = "/mcp",
    ) -> Scope:
        headers: list[tuple[bytes, bytes]] = []
        if host is not None:
            headers.append((b"host", host.encode("latin-1")))
        if origin is not None:
            headers.append((b"origin", origin.encode("latin-1")))
        if extra_headers:
            headers.extend(extra_headers)
        scope: Scope = {
            "type": "http",
            "method": "POST",
            "scheme": scheme,
            "path": path,
            "headers": headers,
        }
        if client is not None:
            scope["client"] = client
        return scope

    async def run_checks() -> None:
        # Bad Host headers are rejected with 403
        for bad_host in (
            None,
            "",
            "bad host",
            "user@localhost",
            "localhost:abc",
            "localhost/path",
            "localhost?q=1",
            "localhost#f",
            "evil.example.com",
        ):
            status_code, _ = await _call_asgi(mw, make_scope(host=bad_host))
            assert status_code == 403, f"expected 403 for Host={bad_host!r}"

        # Bad Origin headers are rejected with 403
        for bad_origin in (
            "",
            "   ",
            "null",
            "ftp://localhost",
            "http://localhost/path",
            "http://user@localhost",
            "http://localhost:notaport",
            "http://localhost?a=1",
            "http://localhost#frag",
            "https://evil.example.com",
        ):
            status_code, _ = await _call_asgi(mw, make_scope(origin=bad_origin))
            assert status_code == 403, f"expected 403 for Origin={bad_origin!r}"

        # Valid hosts, IPv6 loopback, HTTPS scheme, X-Forwarded-Proto, and client IP fallback
        status_code, _ = await _call_asgi(
            mw,
            make_scope(
                host="[::1]:8080",
                origin="https://kilndesigner.glazecalcapp.com",
                scheme="https",
                client=None,
            ),
        )
        assert status_code == 200

        status_code, _ = await _call_asgi(
            mw,
            make_scope(
                host="kilndesigner.glazecalcapp.com",
                origin="https://kilndesigner.glazecalcapp.com",
                extra_headers=[(b"x-forwarded-proto", b"http, https")],
                client=None,
            ),
        )
        assert status_code == 200

        # Same client="unknown" bucket is now exhausted (2 allowed)
        status_code, body = await _call_asgi(mw, make_scope(host="[::1]:8080", client=None))
        assert status_code == 429
        assert "too many MCP requests" in body["detail"]

        # Empty x-forwarded-proto and x-forwarded-for fall back cleanly
        status_code, _ = await _call_asgi(
            mw,
            make_scope(
                host="localhost:8080",
                origin="http://localhost:8080",
                extra_headers=[(b"x-forwarded-proto", b""), (b"x-forwarded-for", b"198.51.100.7")],
            ),
        )
        assert status_code == 200

        status_code, _ = await _call_asgi(
            mw,
            make_scope(
                host="localhost:8080",
                extra_headers=[(b"x-forwarded-for", b" , ")],
                client=("198.51.100.9", 4321),
            ),
        )
        assert status_code == 200

        # Non-MCP path passes through unchanged
        status_code, _ = await _call_asgi(
            mw,
            make_scope(
                host="custom.internal:9000",
                path="/other",
                extra_headers=[(b"x-forwarded-for", b"198.51.100.8")],
            ),
        )
        assert status_code == 200
        assert seen_paths[-1] == "/other"

        # trust_proxy_hops=0 ignores spoofed x-forwarded-proto
        mw_direct = HostOriginRateLimitMcpMiddleware(
            ok_app,
            allowed_origins=set(),
            limiter=None,
            trust_proxy_hops=0,
        )
        status_code, _ = await _call_asgi(
            mw_direct,
            make_scope(
                host="localhost:8080",
                origin="https://localhost:8080",
                extra_headers=[(b"x-forwarded-proto", b"https")],
            ),
        )
        assert status_code == 403

    anyio.run(run_checks)


def test_mounted_in_fastapi_with_composed_lifespan() -> None:
    mcp_asgi = create_mcp_asgi(
        allowed_origins={"https://kilndesigner.glazecalcapp.com"},
        limiter=AuthRateLimiter(max_requests=20),
        trust_proxy_hops=1,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        async with mcp_lifespan():
            yield

    app = FastAPI(lifespan=lifespan)
    app.router.routes.append(
        Route("/mcp", endpoint=mcp_asgi, methods=["GET", "POST", "DELETE", "OPTIONS"])
    )

    with TestClient(app, base_url="http://localhost:8080") as client:
        init_resp = client.post("/mcp", json=_INIT_PAYLOAD, headers=_MCP_HEADERS)
        assert init_resp.status_code == 200
        assert init_resp.json()["result"]["serverInfo"]["name"] == "kilndesigner"

        tools_resp = client.post("/mcp", json=_LIST_TOOLS_PAYLOAD, headers=_MCP_HEADERS)
        assert tools_resp.status_code == 200
        names = {t["name"] for t in tools_resp.json()["result"]["tools"]}
        assert "analyze_resolved_kiln" in names
        assert "get_resolved_kiln_sheet_svg" in names

        # Same-origin and configured origin both pass
        same_origin = client.post(
            "/mcp",
            json=_INIT_PAYLOAD,
            headers={**_MCP_HEADERS, "Origin": "http://localhost:8080"},
        )
        assert same_origin.status_code == 200

        prod_origin = client.post(
            "/mcp",
            json=_INIT_PAYLOAD,
            headers={
                **_MCP_HEADERS,
                "Host": "kilndesigner.glazecalcapp.com",
                "Origin": "https://kilndesigner.glazecalcapp.com",
                "X-Forwarded-Proto": "https",
            },
        )
        assert prod_origin.status_code == 200

        # Cross-origin and arbitrary Host headers are rejected with 403
        bad_origin = client.post(
            "/mcp",
            json=_INIT_PAYLOAD,
            headers={**_MCP_HEADERS, "Origin": "https://evil.example.com"},
        )
        assert bad_origin.status_code == 403

        bad_host = client.post(
            "/mcp",
            json=_INIT_PAYLOAD,
            headers={**_MCP_HEADERS, "Host": "evil.example.com"},
        )
        assert bad_host.status_code == 403


def test_mounted_via_app_mount_rewrites_root_path() -> None:
    mcp_asgi = create_mcp_asgi(
        allowed_origins={"https://kilndesigner.glazecalcapp.com"},
        limiter=None,
        allowed_hosts={"custom.internal"},
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        async with mcp_lifespan():
            yield

    app = FastAPI(lifespan=lifespan)
    app.mount("/mcp", mcp_asgi)

    with TestClient(app, base_url="http://127.0.0.1:8080") as client:
        resp = client.post("/mcp/", json=_INIT_PAYLOAD, headers=_MCP_HEADERS)
        assert resp.status_code == 200
        assert resp.json()["result"]["serverInfo"]["name"] == "kilndesigner"

        resp_custom = client.post(
            "/mcp/",
            json=_INIT_PAYLOAD,
            headers={**_MCP_HEADERS, "Host": "custom.internal:9000"},
        )
        assert resp_custom.status_code == 200


def test_rate_limit_and_non_http_passthrough() -> None:
    mcp_asgi = create_mcp_asgi(
        allowed_origins={"https://kilndesigner.glazecalcapp.com"},
        limiter=AuthRateLimiter(max_requests=2),
        trust_proxy_hops=1,
    )
    with TestClient(mcp_asgi, base_url="http://127.0.0.1:8000") as client:
        h_a = {**_MCP_HEADERS, "X-Forwarded-For": "198.51.100.1"}
        h_b = {**_MCP_HEADERS, "X-Forwarded-For": "198.51.100.2"}
        assert client.post("/mcp", json=_INIT_PAYLOAD, headers=h_a).status_code == 200
        assert client.post("/mcp", json=_INIT_PAYLOAD, headers=h_a).status_code == 200
        exhausted = client.post("/mcp", json=_INIT_PAYLOAD, headers=h_a)
        assert exhausted.status_code == 429
        assert "too many MCP requests" in exhausted.json()["detail"]

        # Distinct IP keeps its own bucket
        assert client.post("/mcp", json=_INIT_PAYLOAD, headers=h_b).status_code == 200

        # Non-MCP path passes through middleware to Starlette router (404)
        assert client.get("/other").status_code == 404

    seen: list[str] = []

    async def dummy(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(str(scope["type"]))

    mw = HostOriginRateLimitMcpMiddleware(dummy)

    async def run_non_http() -> None:
        async def recv() -> dict[str, Any]:
            return {"type": "lifespan.startup"}

        async def send(_msg: Any) -> None:
            return None

        await mw({"type": "lifespan"}, recv, send)

    anyio.run(run_non_http)
    assert seen == ["lifespan"]


def test_host_suffix_matching_and_mcp_allowed_hosts(monkeypatch: Any) -> None:
    from kilndesigner_api.main import _mcp_allowed_hosts  # pyright: ignore[reportPrivateUsage]
    from kilndesigner_api.settings import Settings

    async def ok_app(scope: Scope, receive: Receive, send: Send) -> None:
        resp = JSONResponse({"ok": True})
        await resp(scope, receive, send)

    mw = HostOriginRateLimitMcpMiddleware(
        ok_app,
        allowed_hosts={".run.app", ".com", ".", "custom.internal"},
    )
    assert mw.allowed_host_suffixes == (".run.app",)
    assert "custom.internal" in mw.allowed_hosts

    def scope_for(host: str) -> Scope:
        return {
            "type": "http",
            "method": "POST",
            "scheme": "https",
            "path": "/mcp",
            "headers": [(b"host", host.encode("latin-1"))],
        }

    async def run_suffix_checks() -> None:
        status_ok, _ = await _call_asgi(mw, scope_for("candidate---kilndesigner-123.a.run.app:443"))
        assert status_ok == 200
        status_bare, _ = await _call_asgi(mw, scope_for("run.app"))
        assert status_bare == 403
        status_tld, _ = await _call_asgi(mw, scope_for("evil.com"))
        assert status_tld == 403
        status_exact, _ = await _call_asgi(mw, scope_for("custom.internal"))
        assert status_exact == 200

    anyio.run(run_suffix_checks)

    monkeypatch.delenv("K_SERVICE", raising=False)
    s_plain = Settings(domain="kiln.example.com", allowed_hosts=["extra.example.com"])
    assert _mcp_allowed_hosts(s_plain) == {"kiln.example.com", "extra.example.com"}

    monkeypatch.setenv("K_SERVICE", "kilndesigner")
    s_cloud = Settings()
    assert _mcp_allowed_hosts(s_cloud) == {".run.app"}
