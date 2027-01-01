"""How the app is put together: where its builds run, and the command that serves it."""

from pathlib import Path

import httpx
import pytest
import uvicorn
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from uvicorn.importer import import_from_string

from kilndesigner_api.db import normalize_database_url
from kilndesigner_api.jobs import ArqRunner, InlineRunner
from kilndesigner_api.main import create_app, run
from kilndesigner_api.settings import Settings


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test")


@pytest.mark.anyio
@pytest.mark.db
async def test_with_inline_jobs_the_app_runs_builds_in_its_own_process(
    database_url: str, older_schema_key: str, tmp_path: Path
) -> None:
    app = create_app(Settings(database_url=database_url, data_dir=tmp_path, jobs="inline"))
    async with app.router.lifespan_context(app), _client(app) as client:
        runner = app.state.runner
        assert isinstance(runner, InlineRunner)
        assert (await client.post(f"/api/builds/{older_schema_key}")).status_code == 202
        await runner.wait()
        build = (await client.get(f"/api/builds/{older_schema_key}")).json()
    assert build["status"] == "failed"  # it ran, here, and recorded why it failed
    assert "v1 builds have been retired" in build["error"]
    assert not (tmp_path / "builds").exists()  # nothing written on failed legacy build


@pytest.mark.anyio
@pytest.mark.db
@pytest.mark.usefixtures("sessions")  # an empty database
async def test_with_arq_jobs_the_app_sends_builds_to_the_worker_through_valkey(
    database_url: str, redis_url: str, example: str, tmp_path: Path
) -> None:
    valkey = await create_pool(RedisSettings.from_dsn(redis_url))
    await valkey.flushdb()
    settings = Settings(
        database_url=database_url, redis_url=redis_url, data_dir=tmp_path, jobs="arq"
    )
    app = create_app(settings)
    try:
        async with app.router.lifespan_context(app), _client(app) as client:
            assert isinstance(app.state.runner, ArqRunner)
            design = (await client.post("/api/designs", json={"source": example})).json()
            key = design["latest"]["build_key"]
            queued = await client.post(f"/api/builds/{key}")
            assert queued.status_code == 202, queued.text
            assert queued.json()["status"] == "queued"
        jobs = await valkey.queued_jobs()
        assert [(j.function, j.args, j.job_id) for j in jobs] == [("build", (key,), f"build:{key}")]
        assert not (tmp_path / "builds").exists()  # nothing was built in the API process
    finally:
        await valkey.flushdb()
        await valkey.aclose()


def test_the_api_command_serves_the_app_factory_and_reloads_on_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    def serve(*args: object, **kwargs: object) -> None:
        calls.append((args, kwargs))

    monkeypatch.setattr(uvicorn, "run", serve)
    run()
    [(args, kwargs)] = calls
    assert args == ("kilndesigner_api.main:create_app",)
    assert kwargs == {"factory": True, "port": 8000, "reload": True}
    assert import_from_string(args[0]) is create_app


def test_normalize_database_url_rewrites_managed_postgres_urls() -> None:
    clean, args = normalize_database_url("postgres://u:p@ep-1.neon.tech/db")
    assert clean == "postgresql+asyncpg://u:p@ep-1.neon.tech/db"
    assert args == {}

    clean_neon, args_neon = normalize_database_url(
        "postgresql://u:p@ep-1.neon.tech/db?sslmode=require&channel_binding=require&application_name=kd"
    )
    assert clean_neon == "postgresql+asyncpg://u:p@ep-1.neon.tech/db?application_name=kd"
    assert args_neon == {"ssl": True}

    clean_dis, args_dis = normalize_database_url(
        "postgresql+asyncpg://u:p@localhost/db?sslmode=disable"
    )
    assert clean_dis == "postgresql+asyncpg://u:p@localhost/db"
    assert args_dis == {"ssl": False}

    clean_existing_ssl, args_existing_ssl = normalize_database_url(
        "postgresql://u:p@localhost/db?ssl=true&sslmode=require"
    )
    assert clean_existing_ssl == "postgresql+asyncpg://u:p@localhost/db?ssl=true"
    assert args_existing_ssl == {}


@pytest.mark.anyio
async def test_static_dir_serves_spa_assets_headers_and_preserves_api_404(
    tmp_path: Path,
) -> None:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><body>SPA</body></html>", encoding="utf-8"
    )
    (dist / "favicon.ico").write_bytes(b"ico")
    (assets / "app.js").write_text("console.log('kiln');\n" * 60, encoding="utf-8")
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret", encoding="utf-8")

    app = create_app(Settings(static_dir=dist))
    async with _client(app) as client:
        root_res = await client.get("/")
        assert root_res.status_code == 200
        assert "SPA" in root_res.text
        assert root_res.headers["cache-control"] == "no-cache"
        assert root_res.headers["x-content-type-options"] == "nosniff"
        assert root_res.headers["referrer-policy"] == "strict-origin-when-cross-origin"
        assert root_res.headers["x-frame-options"] == "DENY"
        assert "strict-transport-security" not in root_res.headers

        head_res = await client.head("/")
        assert head_res.status_code == 200

        deep_res = await client.get("/reference")
        assert deep_res.status_code == 200
        assert "SPA" in deep_res.text

        ico_res = await client.get("/favicon.ico")
        assert ico_res.status_code == 200
        assert ico_res.content == b"ico"

        asset_res = await client.get("/assets/app.js", headers={"Accept-Encoding": "gzip"})
        assert asset_res.status_code == 200
        assert asset_res.headers["cache-control"] == "public, max-age=31536000, immutable"
        assert asset_res.headers.get("content-encoding") == "gzip"

        api_missing = await client.get("/api/does-not-exist")
        assert api_missing.status_code == 404
        assert api_missing.json() == {"detail": "Not Found"}

        api_root = await client.get("/api")
        assert api_root.status_code == 404
        assert api_root.json() == {"detail": "Not Found"}

        traversal = await client.get("/%2e%2e/secret.txt")
        assert traversal.status_code == 200
        assert "top-secret" not in traversal.text
        assert "SPA" in traversal.text

    # Without assets subdirectory, SPA fallback still mounts cleanly
    minimal = tmp_path / "minimal"
    minimal.mkdir()
    (minimal / "index.html").write_text("<html>min</html>", encoding="utf-8")
    app_min = create_app(Settings(static_dir=minimal))
    async with _client(app_min) as client:
        assert (await client.get("/")).text == "<html>min</html>"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="https://test"
    ) as tls:
        tls_res = await tls.get("/")
        assert tls_res.headers["strict-transport-security"] == "max-age=31536000"


@pytest.mark.anyio
async def test_basic_auth_middleware_protects_routes_except_health() -> None:
    import base64

    with pytest.raises(ValueError, match="must both be set"):
        create_app(Settings(basic_auth_user="kiln"))
    with pytest.raises(ValueError, match="must both be set"):
        create_app(Settings(basic_auth_password="secret"))

    app = create_app(Settings(basic_auth_user="kiln", basic_auth_password="secret"))
    async with _client(app) as client:
        health_res = await client.get("/api/health")
        assert health_res.status_code == 200
        assert health_res.json() == {"status": "ok"}

        health_post = await client.post("/api/health")
        assert health_post.status_code == 401
        assert health_post.headers["x-frame-options"] == "DENY"

        # /api/ready is exempted from Basic Auth alongside /api/health
        ready_res = await client.get("/api/ready")
        assert ready_res.status_code in {200, 503}

        assert (await client.get("/api/schema")).status_code == 401
        r_bad_scheme = await client.get("/api/schema", headers={"Authorization": "Bearer tok"})
        assert r_bad_scheme.status_code == 401
        assert r_bad_scheme.headers["www-authenticate"] == 'Basic realm="Kilndesigner"'

        r_bad_b64 = await client.get("/api/schema", headers={"Authorization": "Basic ***"})
        assert r_bad_b64.status_code == 401

        no_colon = base64.b64encode(b"kiln-only").decode("ascii")
        assert (
            await client.get("/api/schema", headers={"Authorization": f"Basic {no_colon}"})
        ).status_code == 401

        wrong_pw = base64.b64encode(b"kiln:wrong").decode("ascii")
        assert (
            await client.get("/api/schema", headers={"Authorization": f"Basic {wrong_pw}"})
        ).status_code == 401

        good = base64.b64encode(b"kiln:secret").decode("ascii")
        ok_res = await client.get("/api/schema", headers={"Authorization": f"Basic {good}"})
        assert ok_res.status_code == 200


@pytest.mark.anyio
async def test_max_body_size_middleware_rejects_oversized_and_chunked(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path, max_request_body_bytes=64))
    async with _client(app) as client:
        # Declared Content-Length over limit
        over = await client.post("/api/v2/check", json={"source": "x" * 200})
        assert over.status_code == 413
        assert "exceeds 64 bytes" in over.json()["detail"]

        # Negative / malformed Content-Length rejected cleanly with security headers
        bad_cl = await client.post(
            "/api/v2/check",
            content=b"{}",
            headers={"Content-Length": "abc", "Content-Type": "application/json"},
        )
        assert bad_cl.status_code == 413
        assert bad_cl.headers["x-frame-options"] == "DENY"

        # Conflicting duplicate Content-Length headers rejected cleanly
        dup_cl = await client.post(
            "/api/v2/check",
            content=b"{}",
            headers=[
                ("Content-Length", "2"),
                ("Content-Length", "10"),
                ("Content-Type", "application/json"),
            ],
        )
        assert dup_cl.status_code == 413

        # Comma-separated conflicting Content-Length rejected cleanly
        comma_cl = await client.post(
            "/api/v2/check",
            content=b"{}",
            headers={"Content-Length": "2, 5", "Content-Type": "application/json"},
        )
        assert comma_cl.status_code == 413

        # Streamed body exceeding limit without Content-Length
        async def _chunks():
            yield b"a" * 40
            yield b"b" * 40

        streamed = await client.post(
            "/api/v2/check",
            content=_chunks(),
            headers={"Content-Type": "application/json"},
        )
        assert streamed.status_code == 413

        # Small request still passes through normally
        small = await client.get("/api/health")
        assert small.status_code == 200

    # Zero disables the limit
    unlimited = create_app(Settings(data_dir=tmp_path, max_request_body_bytes=0))
    async with _client(unlimited) as client:
        assert (await client.get("/api/health")).status_code == 200


@pytest.mark.anyio
async def test_basic_auth_runs_before_body_buffering_and_analysis_limiter(tmp_path: Path) -> None:
    app_ba = create_app(
        Settings(
            data_dir=tmp_path,
            basic_auth_user="kiln",
            basic_auth_password="secret",
            max_request_body_bytes=64,
        )
    )
    async with _client(app_ba) as client:
        # Unauthenticated oversized POST gets 401 before body-size buffering (413)
        res = await client.post("/api/v2/check", json={"source": "x" * 200})
        assert res.status_code == 401
        assert res.headers["x-frame-options"] == "DENY"

    # Analysis rate limiter throttles heavy anonymous POST endpoints
    app_rl = create_app(Settings(data_dir=tmp_path, analysis_rate_limit_max=1))
    async with _client(app_rl) as client:
        payload = {"source": "schema: 2\nmode: user\n"}
        r1 = await client.post("/api/v2/design", json=payload)
        assert r1.status_code in {200, 422}
        for path in (
            "/api/v2/design",
            "/api/v2/plan/html",
            "/api/v2/engineering",
            "/api/v2/checks",
        ):
            assert (await client.post(path, json=payload)).status_code == 429


@pytest.mark.anyio
async def test_spa_csp_header_and_ready_endpoint(tmp_path: Path) -> None:
    from collections.abc import AsyncGenerator
    from contextlib import asynccontextmanager
    from typing import Any

    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>SPA</html>", encoding="utf-8")

    # Healthy /api/ready
    @asynccontextmanager
    async def _ok_sessions() -> AsyncGenerator[Any]:
        class _Session:
            async def execute(self, *_args: Any) -> None:
                return None

        yield _Session()

    @asynccontextmanager
    async def _broken_sessions() -> AsyncGenerator[Any]:
        raise RuntimeError("db down")
        yield  # pragma: no cover

    data_dir = tmp_path / "data"
    ping_count = 0

    @asynccontextmanager
    async def _counting_ok_sessions() -> AsyncGenerator[Any]:
        nonlocal ping_count
        ping_count += 1

        class _Session:
            async def execute(self, *_args: Any) -> None:
                return None

        yield _Session()

    app = create_app(Settings(static_dir=dist, data_dir=data_dir, ready_cache_seconds=30))
    app.state.sessions = _counting_ok_sessions
    async with _client(app) as client:
        spa = await client.get("/")
        assert "default-src 'self'" in spa.headers["content-security-policy"]
        ready = await client.get("/api/ready")
        assert ready.status_code == 200
        assert ready.json() == {"status": "ok", "database": "ok", "data_dir": "ok"}
        assert ping_count == 1
        # Second poll hits TTL cache without re-running SELECT 1
        ready_cached = await client.get("/api/ready")
        assert ready_cached.status_code == 200
        assert ping_count == 1

    # Unhealthy DB -> 503
    app.state.sessions = _broken_sessions
    async with _client(app) as client:
        bad_db = await client.get("/api/ready")
        assert bad_db.status_code == 503
        assert bad_db.json()["database"] == "unavailable"
        assert bad_db.json()["data_dir"] == "ok"

    # Unwritable data_dir (regular file path) -> 503
    not_a_dir = tmp_path / "file-not-dir"
    not_a_dir.write_text("x", encoding="utf-8")
    app_bad_dir = create_app(Settings(data_dir=not_a_dir))
    app_bad_dir.state.sessions = _ok_sessions
    async with _client(app_bad_dir) as client:
        bad_dir = await client.get("/api/ready")
        assert bad_dir.status_code == 503
        assert bad_dir.json()["database"] == "ok"
        assert bad_dir.json()["data_dir"] == "unwritable"


@pytest.mark.anyio
async def test_inline_runner_enforces_max_concurrency(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import asyncio
    from typing import Any

    import kilndesigner_api.jobs as jobs_mod

    active = 0
    peak = 0

    async def _fake_run_build(*_args: Any, **_kwargs: Any) -> None:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.03)
        active -= 1

    monkeypatch.setattr(jobs_mod, "run_build", _fake_run_build)
    runner = InlineRunner(None, tmp_path, max_concurrency=2)  # type: ignore[arg-type]
    for i in range(5):
        await runner.submit_build(f"k-{i}")
    await runner.wait()
    assert peak == 2
