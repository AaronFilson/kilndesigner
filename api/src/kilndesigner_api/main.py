"""The FastAPI app.

Self-hosted defaults to single-user local mode; set KILNDESIGNER_AUTH_REQUIRED=true for multi-user
sign-in.
"""

from __future__ import annotations

import base64
import hmac
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from kilndesigner_api import auth, db, schemas
from kilndesigner_api.jobs import ArqRunner, InlineRunner, JobRunner
from kilndesigner_api.routes import InvalidDesignError, router
from kilndesigner_api.settings import Settings, get_settings
from kilndesigner_api.tasks import refresh_build_keys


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
        if request.url.path == "/api/health" and request.method == "GET":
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
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not Found")
        if full_path:
            candidate = (resolved_root / full_path).resolve()
            if candidate.is_relative_to(resolved_root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index_file, headers={"Cache-Control": "no-cache"})


def _install_security_headers(app: FastAPI, settings: Settings) -> None:
    @app.middleware("http")
    async def _security_headers_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if request.url.scheme == "https" or forwarded_proto == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if (settings.site_label or "").strip().lower() == "staging":
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        if request.url.path.startswith("/assets/"):
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        return response


def create_app(settings: Settings | None = None, runner: JobRunner | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        engine = db.make_engine(settings.database_url)
        sessions = db.make_sessions(engine)
        app.state.settings, app.state.sessions = settings, sessions
        await refresh_build_keys(sessions)
        if runner is not None:
            app.state.runner = runner
        elif settings.jobs == "inline":
            app.state.runner = InlineRunner(sessions, settings.data_dir)
        else:
            app.state.runner = await ArqRunner.connect(settings.redis_url)
        yield
        await app.state.runner.close()
        await engine.dispose()

    app = FastAPI(title="Kilndesigner", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.auth_limiter = auth.AuthRateLimiter(max_requests=settings.auth_rate_limit_max)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_exception_handler(InvalidDesignError, _invalid_design)
    app.include_router(router)
    static_root = (
        settings.static_dir
        if settings.static_dir is not None and (settings.static_dir / "index.html").is_file()
        else None
    )
    if bool(settings.basic_auth_user) != bool(settings.basic_auth_password):
        raise ValueError(
            "KILNDESIGNER_BASIC_AUTH_USER and KILNDESIGNER_BASIC_AUTH_PASSWORD must both be set"
        )
    if static_root is not None:
        _install_static_spa(app, static_root)
    if settings.basic_auth_user and settings.basic_auth_password:
        _install_basic_auth(app, settings.basic_auth_user, settings.basic_auth_password)
    if static_root is not None or (settings.site_label or "").strip().lower() == "staging":
        _install_security_headers(app, settings)
    return app


def run() -> None:
    import uvicorn

    uvicorn.run("kilndesigner_api.main:create_app", factory=True, port=8000, reload=True)
