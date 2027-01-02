"""The FastAPI app.

Self-hosted defaults to single-user local mode; set KILNDESIGNER_AUTH_REQUIRED=true for multi-user
sign-in.
"""

from __future__ import annotations

import base64
import hmac
import os
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from kilndesigner_api import auth, db, schemas
from kilndesigner_api.jobs import ArqRunner, InlineRunner, JobRunner
from kilndesigner_api.mcp_mount import create_mcp_asgi, mcp_lifespan
from kilndesigner_api.routes import InvalidDesignError, is_https_request, router
from kilndesigner_api.settings import Settings, get_settings
from kilndesigner_api.tasks import recover_orphaned_inline_jobs, refresh_build_keys

SPA_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self'; "
    "worker-src 'self' blob:; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _content_length_error(scope: Scope, max_bytes: int) -> bool:
    seen: set[int] = set()
    for key, value in scope.get("headers", ()):
        if key.lower() != b"content-length":
            continue
        raw = value.decode("latin-1")
        for part in raw.split(","):
            token = part.strip()
            try:
                declared = int(token)
            except ValueError:
                return True
            if declared < 0 or declared > max_bytes:
                return True
            seen.add(declared)
    return len(seen) > 1


class _MaxBodySizeMiddleware:
    """Reject HTTP requests whose declared or streamed body exceeds ``max_bytes`` with 413."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self.max_bytes <= 0:
            await self.app(scope, receive, send)
            return

        if _content_length_error(scope, self.max_bytes):
            response = JSONResponse(
                {"detail": f"request body exceeds {self.max_bytes} bytes"},
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            )
            await response(scope, receive, send)
            return

        chunks: list[bytes] = []
        received = 0
        while True:
            message = await receive()
            if message["type"] != "http.request":
                break
            chunk = message.get("body", b"")
            received += len(chunk)
            if received > self.max_bytes:
                response = JSONResponse(
                    {"detail": f"request body exceeds {self.max_bytes} bytes"},
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                )
                await response(scope, receive, send)
                return
            if chunk:
                chunks.append(chunk)
            if not message.get("more_body", False):
                break

        body = b"".join(chunks)
        sent = False

        async def _replay() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, _replay, send)


async def _invalid_design(_: Request, e: Exception) -> JSONResponse:
    assert isinstance(e, InvalidDesignError)
    body = schemas.InvalidDesign(detail=e.problems)
    return JSONResponse(body.model_dump(), status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)


def _basic_auth_valid(header: str | None, user: str, password: str) -> bool:
    if not header or not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8")
    except ValueError, UnicodeDecodeError:
        return False
    if ":" not in decoded:
        return False
    got_user, got_password = decoded.split(":", 1)
    return hmac.compare_digest(got_user, user) and hmac.compare_digest(got_password, password)


def _install_basic_auth(app: FastAPI, user: str, password: str) -> None:
    @app.middleware("http")
    async def _basic_auth_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path in {"/api/health", "/api/ready"} and request.method == "GET":
            return await call_next(request)
        if not _basic_auth_valid(request.headers.get("Authorization"), user, password):
            return Response(
                content="Authentication required",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers={"WWW-Authenticate": 'Basic realm="Kilndesigner"'},
            )
        return await call_next(request)


def _install_static_spa(app: FastAPI, static_root: Path) -> None:
    resolved_root = static_root.resolve()
    index_file = resolved_root / "index.html"
    assets_dir = resolved_root / "assets"
    app.add_middleware(GZipMiddleware, minimum_size=500)
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="web-assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def _spa(full_path: str) -> Response:
        if full_path in {"api", "mcp"} or full_path.startswith(("api/", "mcp/")):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
        if full_path:
            candidate = (resolved_root / full_path).resolve()
            if candidate.is_relative_to(resolved_root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})


def _install_csrf_protection(app: FastAPI, settings: Settings) -> None:
    """Block cross-origin / sibling-subdomain mutating requests carrying a session cookie."""
    configured = {origin.rstrip("/") for origin in settings.cors_origins}

    @app.middleware("http")
    async def _csrf_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method in _MUTATING_METHODS and auth.SESSION_COOKIE in request.cookies:
            scheme = (
                "https"
                if is_https_request(request, settings.trust_proxy_hops)
                else request.url.scheme
            )
            host = request.headers.get("host") or request.url.netloc
            allowed = configured | {f"{scheme}://{host}".rstrip("/")}
            origin = request.headers.get("origin")
            sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
            if origin is not None:
                if origin.rstrip("/") not in allowed:
                    return JSONResponse(
                        {"detail": "cross-origin session request blocked"},
                        status_code=status.HTTP_403_FORBIDDEN,
                    )
            elif sec_fetch_site in {"cross-site", "same-site"}:
                return JSONResponse(
                    {"detail": "cross-origin session request blocked"},
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            else:
                referer = request.headers.get("referer")
                if referer is not None:
                    parts = urlsplit(referer)
                    ref_origin = f"{parts.scheme}://{parts.netloc}".rstrip("/")
                    if not parts.scheme or not parts.netloc or ref_origin not in allowed:
                        return JSONResponse(
                            {"detail": "cross-origin session request blocked"},
                            status_code=status.HTTP_403_FORBIDDEN,
                        )
        return await call_next(request)


def _install_security_headers(
    app: FastAPI, settings: Settings, *, serve_spa_csp: bool = False
) -> None:
    @app.middleware("http")
    async def _security_headers_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if is_https_request(request, settings.trust_proxy_hops):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if (settings.site_label or "").strip().lower() == "staging":
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        if request.url.path.startswith("/assets/"):
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        if (
            serve_spa_csp
            and not request.url.path.startswith("/api/")
            and response.headers.get("content-type", "").startswith("text/html")
        ):
            response.headers.setdefault("Content-Security-Policy", SPA_CSP)
        return response


def _mcp_allowed_hosts(settings: Settings) -> set[str]:
    hosts = set(settings.allowed_hosts)
    if settings.domain:
        hosts.add(settings.domain)
    if os.environ.get("K_SERVICE"):
        hosts.add(".run.app")
    return hosts


def create_app(settings: Settings | None = None, runner: JobRunner | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        engine = db.make_engine(settings.database_url)
        sessions = db.make_sessions(engine)
        app.state.settings, app.state.sessions = settings, sessions
        await refresh_build_keys(sessions)
        if runner is None and settings.jobs == "inline":
            await recover_orphaned_inline_jobs(sessions)
        if runner is not None:
            app.state.runner = runner
        elif settings.jobs == "inline":
            app.state.runner = InlineRunner(
                sessions,
                settings.data_dir,
                max_concurrency=settings.inline_job_concurrency,
            )
        else:
            app.state.runner = await ArqRunner.connect(settings.redis_url)
        async with mcp_lifespan():
            yield
        await app.state.runner.close()
        await engine.dispose()

    app = FastAPI(title="Kilndesigner", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.auth_limiter = auth.AuthRateLimiter(max_requests=settings.auth_rate_limit_max)
    app.state.compute_limiter = auth.AuthRateLimiter(max_requests=settings.compute_rate_limit_max)
    app.state.analysis_limiter = auth.AuthRateLimiter(max_requests=settings.analysis_rate_limit_max)
    app.state.ready_db_cache = (0, 0.0)
    app.add_exception_handler(InvalidDesignError, _invalid_design)
    app.include_router(router)
    mcp_asgi = create_mcp_asgi(
        allowed_origins=set(settings.cors_origins),
        limiter=app.state.compute_limiter,
        trust_proxy_hops=settings.trust_proxy_hops,
        allowed_hosts=_mcp_allowed_hosts(settings),
    )
    app.router.routes.append(
        Route("/mcp", endpoint=mcp_asgi, methods=["GET", "POST", "DELETE", "OPTIONS"])
    )
    static_root = (
        settings.static_dir
        if settings.static_dir is not None and (settings.static_dir / "index.html").is_file()
        else None
    )
    if bool(settings.basic_auth_user) != bool(settings.basic_auth_password):
        raise ValueError(
            "KILNDESIGNER_BASIC_AUTH_USER and KILNDESIGNER_BASIC_AUTH_PASSWORD must both be set"
        )
    # Starlette wraps middlewares LIFO (last registered runs outermost).
    # Runtime order: SecurityHeaders -> CORS -> BasicAuth -> MaxBodySize -> CSRF -> GZip -> Router.
    if static_root is not None:
        _install_static_spa(app, static_root)
    _install_csrf_protection(app, settings)
    app.add_middleware(_MaxBodySizeMiddleware, max_bytes=settings.max_request_body_bytes)
    if settings.basic_auth_user and settings.basic_auth_password:
        _install_basic_auth(app, settings.basic_auth_user, settings.basic_auth_password)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    _install_security_headers(app, settings, serve_spa_csp=static_root is not None)
    return app


def run() -> None:
    import uvicorn

    uvicorn.run("kilndesigner_api.main:create_app", factory=True, port=8000, reload=True)
