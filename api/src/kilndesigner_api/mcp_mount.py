"""Hosted Streamable HTTP MCP mount with Host/Origin checks and rate limiting (ADR 0016)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from kilndesigner_api.auth import AuthRateLimiter
from kilndesigner_mcp.server import build_streamable_http_asgi_app, mcp

_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})


def _parse_origin(raw: str) -> tuple[str, str] | None:
    """Return ``(normalized_origin, hostname)`` for a valid http/https origin, else ``None``."""
    cleaned = raw.strip().rstrip("/")
    if not cleaned:
        return None
    try:
        parts = urlsplit(cleaned)
        _ = parts.port
    except ValueError:
        return None
    if (
        parts.scheme.lower() not in {"http", "https"}
        or not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.path
        or parts.query
        or parts.fragment
    ):
        return None
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    return f"{scheme}://{netloc}", parts.hostname.lower()


def _parse_host_header(raw: str) -> tuple[str, str] | None:
    """Return ``(normalized_netloc, hostname)`` for a valid HTTP Host header, else ``None``."""
    cleaned = raw.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        return None
    try:
        parts = urlsplit(f"//{cleaned}")
        _ = parts.port
    except ValueError:
        return None
    if (
        not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.path
        or parts.query
        or parts.fragment
    ):
        return None
    return parts.netloc.lower(), parts.hostname.lower()


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", ()):
        if key.lower() == name:
            return value.decode("latin-1")
    return None


def _request_scheme(scope: Scope, trust_proxy_hops: int) -> str:
    base = str(scope.get("scheme") or "http").lower()
    if base == "https":
        return "https"
    if trust_proxy_hops > 0:
        raw_xfp = _header(scope, b"x-forwarded-proto") or ""
        hops = [h.strip().lower() for h in raw_xfp.split(",") if h.strip()]
        if hops:
            return "https" if hops[-min(len(hops), trust_proxy_hops)] == "https" else "http"
    return base


def _client_ip_from_scope(scope: Scope, trust_proxy_hops: int) -> str:
    if trust_proxy_hops > 0:
        raw_xff = _header(scope, b"x-forwarded-for") or ""
        hops = [h.strip() for h in raw_xff.split(",") if h.strip()]
        if hops:
            return hops[-min(len(hops), trust_proxy_hops)]
    client = scope.get("client")
    if isinstance(client, tuple) and client:
        return str(client[0])
    return "unknown"


class HostOriginRateLimitMcpMiddleware:
    """Protect a mounted MCP Streamable HTTP ASGI app against DNS rebinding, CSRF, and floods."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        allowed_origins: set[str] | None = None,
        allowed_hosts: set[str] | None = None,
        limiter: AuthRateLimiter | None = None,
        trust_proxy_hops: int = 0,
        streamable_http_path: str = "/mcp",
    ) -> None:
        self.app = app
        self.limiter = limiter
        self.trust_proxy_hops = trust_proxy_hops
        self.streamable_http_path = streamable_http_path

        norm_origins: set[str] = set()
        origin_hosts: set[str] = set()
        for raw_origin in allowed_origins or ():
            parsed = _parse_origin(raw_origin)
            if parsed is not None:
                norm_origins.add(parsed[0])
                origin_hosts.add(parsed[1])
        self.allowed_origins: frozenset[str] = frozenset(norm_origins)

        hosts: set[str] = set(_LOOPBACK_HOSTS) | origin_hosts
        host_suffixes: set[str] = set()
        for raw_host in allowed_hosts or ():
            stripped = raw_host.strip().lower()
            if stripped.startswith(".") and len(stripped) > 1:
                parsed_sub = _parse_host_header(stripped[1:])
                if parsed_sub is not None and "." in parsed_sub[1]:
                    host_suffixes.add(f".{parsed_sub[1]}")
                continue
            parsed_host = _parse_host_header(raw_host)
            if parsed_host is not None:
                hosts.add(parsed_host[1])
        self.allowed_hosts: frozenset[str] = frozenset(hosts)
        self.allowed_host_suffixes: tuple[str, ...] = tuple(sorted(host_suffixes))

    def _host_allowed(self, hostname: str) -> bool:
        if hostname in self.allowed_hosts:
            return True
        return any(
            hostname.endswith(suffix) and len(hostname) > len(suffix)
            for suffix in self.allowed_host_suffixes
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw_host = _header(scope, b"host")
        parsed_host = _parse_host_header(raw_host) if raw_host is not None else None
        if parsed_host is None or not self._host_allowed(parsed_host[1]):
            response = JSONResponse(
                {"detail": "disallowed Host header"},
                status_code=403,
            )
            await response(scope, receive, send)
            return

        netloc, _hostname = parsed_host
        raw_origin = _header(scope, b"origin")
        if raw_origin is not None:
            parsed_origin = _parse_origin(raw_origin)
            scheme = _request_scheme(scope, self.trust_proxy_hops)
            same_origin = f"{scheme}://{netloc}"
            if parsed_origin is None or (
                parsed_origin[0] not in self.allowed_origins and parsed_origin[0] != same_origin
            ):
                response = JSONResponse(
                    {"detail": "disallowed Origin header"},
                    status_code=403,
                )
                await response(scope, receive, send)
                return

        if self.limiter is not None:
            ip = _client_ip_from_scope(scope, self.trust_proxy_hops)
            if not self.limiter.allow(ip):
                response = JSONResponse(
                    {"detail": "too many MCP requests; try again in a minute"},
                    status_code=429,
                )
                await response(scope, receive, send)
                return

        if scope.get("path") in ("", "/", "/mcp", "/mcp/"):
            rewritten = dict(scope)
            rewritten["root_path"] = ""
            rewritten["path"] = self.streamable_http_path
            rewritten["raw_path"] = self.streamable_http_path.encode("latin-1")
            await self.app(rewritten, receive, send)
            return

        await self.app(scope, receive, send)


def create_mcp_asgi(
    allowed_origins: set[str],
    limiter: AuthRateLimiter | None,
    trust_proxy_hops: int = 0,
    *,
    allowed_hosts: set[str] | None = None,
) -> HostOriginRateLimitMcpMiddleware:
    """Create the stateless JSON-response ``/mcp`` ASGI app with security middleware."""
    # HostOriginRateLimitMcpMiddleware enforces Host/Origin validation (including configured
    # production origins and loopback), so disable the SDK's localhost-only auto-policy.
    inner = build_streamable_http_asgi_app(
        streamable_http_path="/mcp",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return HostOriginRateLimitMcpMiddleware(
        inner,
        allowed_origins=allowed_origins,
        allowed_hosts=allowed_hosts,
        limiter=limiter,
        trust_proxy_hops=trust_proxy_hops,
        streamable_http_path="/mcp",
    )


@asynccontextmanager
async def mcp_lifespan() -> AsyncGenerator[None]:
    """Start and stop the active MCP Streamable HTTP session manager inside FastAPI lifespan."""
    async with mcp.session_manager.run():
        yield
