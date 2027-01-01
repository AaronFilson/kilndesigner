"""Tests for password hashing, session tokens, rate limiting, auth endpoints, and ownership."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from kilndesigner_api import auth, main
from kilndesigner_api.settings import Settings


def test_email_and_display_name_normalization() -> None:
    assert auth.normalize_email("  Maker@Example.COM ") == "maker@example.com"
    assert auth.normalize_display_name("  Ada Lovelace ", "ada@example.com") == "Ada Lovelace"
    assert auth.normalize_display_name("   ", "ada@example.com") == "ada"
    assert auth.normalize_display_name(None, "potter@kiln.org") == "potter"
    assert len(auth.normalize_display_name("x" * 200, "a@b.com")) == 120

    for bad in ["", "   ", "not-an-email", "a@b", "a b@c.com", f"{'x' * 315}@b.com"]:
        with pytest.raises(ValueError, match="valid email"):
            auth.normalize_email(bad)


def test_password_validation_and_scrypt_hashing() -> None:
    assert auth.validate_password("kiln-pass-8") == "kiln-pass-8"
    with pytest.raises(ValueError, match="at least 8"):
        auth.validate_password("short7")
    with pytest.raises(ValueError, match="256"):
        auth.validate_password("a" * 257)

    h1 = auth.hash_password("correct-horse-battery")
    h2 = auth.hash_password("correct-horse-battery")
    assert h1 != h2
    assert h1.startswith("scrypt$")
    assert auth.verify_password("correct-horse-battery", h1) is True
    assert auth.verify_password("wrong-password", h1) is False
    assert auth.verify_password("wrong-password", auth.DUMMY_PASSWORD_HASH) is False

    # Malformed stored digests always return False rather than raising.
    for malformed in [
        "",
        "bcrypt$1$2$3$4$5",
        "scrypt$bad$8$1$00$00",
        "scrypt$1$8$1$00$00",
        "scrypt$16$0$1$00$00",
        "scrypt$16$8$0$00$00",
        "scrypt$16$8$1$00$",
        "scrypt$16$8$1$zz$00",
    ]:
        assert auth.verify_password("anything", malformed) is False


def test_session_tokens_and_expiry() -> None:
    tok1 = auth.new_session_token()
    tok2 = auth.new_session_token()
    assert tok1 != tok2
    assert len(tok1) >= 32
    assert len(auth.hash_session_token(tok1)) == 64

    naive = datetime(2026, 12, 1, 12, 0, 0)
    exp = auth.session_expiry(10, now=naive)
    assert exp.tzinfo == UTC
    assert exp == datetime(2026, 12, 11, 12, 0, 0, tzinfo=UTC)

    default_exp = auth.session_expiry(1)
    assert default_exp > datetime.now(UTC) + timedelta(hours=23)


def test_rate_limiter_window_and_disable(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [100.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock[0])

    limiter = auth.AuthRateLimiter(max_requests=2, window_seconds=10.0)
    assert limiter.allow("1.2.3.4") is True
    assert limiter.allow("1.2.3.4") is True
    assert limiter.allow("1.2.3.4") is False
    assert limiter.allow("5.6.7.8") is True

    clock[0] += 11.0
    assert limiter.allow("1.2.3.4") is True

    limiter.reset()
    assert limiter.allow("1.2.3.4") is True
    assert limiter.allow("1.2.3.4") is True
    assert limiter.allow("1.2.3.4") is False

    unlimited = auth.AuthRateLimiter(max_requests=0)
    assert unlimited.allow("1.2.3.4") is True


def test_staging_robots_header_and_rate_limited_auth_routes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    @asynccontextmanager
    async def _no_session() -> AsyncGenerator[Any]:
        class _FakeSession:
            async def scalar(self, *_args: Any, **_kwargs: Any) -> Any:
                return None

            async def execute(self, *_args: Any, **_kwargs: Any) -> Any:
                return None

            async def commit(self) -> None:
                return None

        yield _FakeSession()

    async def _noop_refresh(*_args: Any, **_kwargs: Any) -> None:
        return None

    monkeypatch.setattr(main, "refresh_build_keys", _noop_refresh)
    monkeypatch.setattr(main, "recover_orphaned_inline_jobs", _noop_refresh)
    app = main.create_app(
        Settings(
            auth_required=True,
            site_label="staging",
            auth_rate_limit_max=2,
            jobs="inline",
        )
    )

    with TestClient(app) as client:
        app.state.sessions = _no_session

        sess = client.get("/api/auth/session")
        assert sess.status_code == 200
        assert sess.headers.get("X-Robots-Tag") == "noindex, nofollow"
        assert sess.headers.get("Cache-Control") == "no-store"
        assert sess.json() == {"user": None, "auth_required": True, "site_label": "staging"}

        # Protected designs route rejects anonymous requests when auth_required=True.
        assert client.get("/api/designs").status_code == 401

        # Validation error on signup (count = 1), invalid signin (count = 2), then 429 (count = 3).
        r1 = client.post(
            "/api/auth/signup",
            json={"email": "bad-email", "password": "valid-password"},
            headers={"x-forwarded-for": "10.0.0.5", "x-forwarded-proto": "https"},
        )
        assert r1.status_code == 422

        r2 = client.post(
            "/api/auth/signin",
            json={"email": "missing@example.com", "password": "wrong-password"},
            headers={"x-forwarded-for": "10.0.0.5"},
        )
        assert r2.status_code == 401

        r3 = client.post(
            "/api/auth/signin",
            json={"email": "missing@example.com", "password": "wrong-password"},
            headers={"x-forwarded-for": "10.0.0.5"},
        )
        assert r3.status_code == 429

        # Signout without cookie succeeds cleanly and preserves Secure flag on forwarded https.
        out = client.post("/api/auth/signout", headers={"x-forwarded-proto": "https"})
        assert out.status_code == 200
        assert out.json()["user"] is None


@pytest.mark.anyio
@pytest.mark.db
async def test_auth_lifecycle_and_design_ownership(
    database_url: str, sessions: Any, example: str, tmp_path: Any
) -> None:
    app = main.create_app(
        Settings(
            database_url=database_url,
            data_dir=tmp_path,
            jobs="inline",
            auth_required=True,
            site_label="staging",
            auth_rate_limit_max=50,
        )
    )
    async with app.router.lifespan_context(app):
        app.state.sessions = sessions

        transport_a = ASGITransport(app=app)
        transport_b = ASGITransport(app=app)
        async with (
            AsyncClient(transport=transport_a, base_url="http://test") as client_a,
            AsyncClient(transport=transport_b, base_url="http://test") as client_b,
        ):
            # Anonymous users see session metadata + public endpoints, blocked on saved designs.
            anon_sess = await client_a.get("/api/auth/session")
            assert anon_sess.status_code == 200
            assert anon_sess.json() == {
                "user": None,
                "auth_required": True,
                "site_label": "staging",
            }
            assert (await client_a.get("/api/health")).status_code == 200
            assert (await client_a.get("/api/designs")).status_code == 401
            assert (
                await client_a.post("/api/designs", json={"source": example})
            ).status_code == 401

            # User A signs up -> duplicate signup yields 409 -> User A creates a design.
            up_a = await client_a.post(
                "/api/auth/signup",
                json={
                    "email": "Alice@Studio.org",
                    "password": "kiln-password-1",
                    "display_name": "Alice",
                },
            )
            assert up_a.status_code == 201
            assert up_a.json()["user"]["email"] == "alice@studio.org"
            assert up_a.json()["user"]["display_name"] == "Alice"
            assert "httponly" in up_a.headers.get("set-cookie", "").lower()

            dup = await client_a.post(
                "/api/auth/signup",
                json={"email": "alice@studio.org", "password": "kiln-password-2"},
            )
            assert dup.status_code == 409

            created = await client_a.post("/api/designs", json={"source": example})
            assert created.status_code == 201
            design_id = created.json()["id"]
            build_key = created.json()["latest"]["build_key"]

            list_a = await client_a.get("/api/designs")
            assert [d["id"] for d in list_a.json()] == [design_id]

            # User B signs up -> cannot see or mutate User A's design/version/build/simulation.
            up_b = await client_b.post(
                "/api/auth/signup",
                json={"email": "bob@studio.org", "password": "kiln-password-3"},
            )
            assert up_b.status_code == 201
            assert (await client_b.get("/api/designs")).json() == []
            assert (await client_b.get(f"/api/designs/{design_id}")).status_code == 404
            assert (await client_b.get(f"/api/designs/{design_id}/versions/1")).status_code == 404
            assert (
                await client_b.post(f"/api/designs/{design_id}/versions", json={"source": example})
            ).status_code == 404
            assert (await client_b.delete(f"/api/designs/{design_id}")).status_code == 404
            assert (await client_b.post(f"/api/builds/{build_key}")).status_code == 404
            assert (await client_b.post(f"/api/simulations/{build_key}")).status_code == 404

            # Random design ID returns 404 for signed-in user too.
            assert (await client_b.get(f"/api/designs/{uuid.uuid4()}")).status_code == 404

            # User A signs out -> anonymous again -> signs back in with wrong then right password.
            assert (await client_a.post("/api/auth/signout")).status_code == 200
            assert (await client_a.get("/api/auth/session")).json()["user"] is None
            assert (await client_a.get("/api/designs")).status_code == 401

            bad_in = await client_a.post(
                "/api/auth/signin",
                json={"email": "alice@studio.org", "password": "wrong-password"},
            )
            assert bad_in.status_code == 401

            good_in = await client_a.post(
                "/api/auth/signin",
                json={"email": "alice@studio.org", "password": "kiln-password-1"},
            )
            assert good_in.status_code == 200
            assert good_in.json()["user"]["email"] == "alice@studio.org"
            assert len((await client_a.get("/api/designs")).json()) == 1


def test_client_ip_rightmost_hop_and_rate_limiter_bound() -> None:
    from starlette.requests import Request

    from kilndesigner_api.routes import _client_ip  # pyright: ignore[reportPrivateUsage]

    def _req(xff: str | None) -> Request:
        headers = [(b"x-forwarded-for", xff.encode("latin-1"))] if xff is not None else []
        scope: dict[str, Any] = {
            "type": "http",
            "method": "GET",
            "path": "/api/auth/signin",
            "headers": headers,
            "client": ("10.0.0.5", 12345),
        }
        return Request(scope)

    # trust_proxy_hops=0 ignores X-Forwarded-For completely
    assert _client_ip(_req("1.2.3.4, 203.0.113.9"), trust_proxy_hops=0) == "10.0.0.5"
    # trust_proxy_hops=1 picks the rightmost trusted hop (non-spoofable)
    assert _client_ip(_req("1.2.3.4, 203.0.113.9"), trust_proxy_hops=1) == "203.0.113.9"
    assert _client_ip(_req("1.2.3.4, 203.0.113.9"), trust_proxy_hops=2) == "1.2.3.4"
    assert _client_ip(_req(None), trust_proxy_hops=1) == "10.0.0.5"

    limiter = auth.AuthRateLimiter(max_requests=2, window_seconds=60.0, max_keys=3)
    for ip in ("a", "b", "c", "d"):
        assert limiter.allow(ip) is True
    assert len(limiter._hits) == 3  # pyright: ignore[reportPrivateUsage]
    assert "a" not in limiter._hits  # pyright: ignore[reportPrivateUsage]


@pytest.mark.anyio
@pytest.mark.db
async def test_csrf_quotas_password_change_account_delete_and_admin_reset(
    database_url: str, sessions: Any, example: str, tmp_path: Any
) -> None:
    from sqlalchemy import func, select

    from kilndesigner_api import admin, db

    app = main.create_app(
        Settings(
            database_url=database_url,
            data_dir=tmp_path,
            jobs="inline",
            auth_required=True,
            cors_origins=["https://kilndesigner.glazecalcapp.com"],
            auth_rate_limit_max=50,
            max_designs_per_user=1,
            max_versions_per_design=1,
        )
    )
    async with app.router.lifespan_context(app):
        app.state.sessions = sessions
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Credential max_length bounds reject oversized passwords with 422
            too_long = await client.post(
                "/api/auth/signup",
                json={"email": "long@studio.org", "password": "x" * 257},
            )
            assert too_long.status_code == 422

            # Cookie-less POST passes CSRF check (smoke test compatibility)
            up = await client.post(
                "/api/auth/signup",
                json={"email": "owner@studio.org", "password": "password-one-8"},
            )
            assert up.status_code == 201

            # Cookie + foreign Origin -> 403
            bad_origin = await client.post(
                "/api/designs",
                json={"source": example},
                headers={"Origin": "https://evil.example.com"},
            )
            assert bad_origin.status_code == 403

            # Cookie + Sec-Fetch-Site: same-site without Origin (sibling subdomain) -> 403
            bad_sfs = await client.post(
                "/api/designs",
                json={"source": example},
                headers={"Sec-Fetch-Site": "same-site"},
            )
            assert bad_sfs.status_code == 403

            # Cookie + allowed Origin -> 201
            created = await client.post(
                "/api/designs",
                json={"source": example},
                headers={"Origin": "https://kilndesigner.glazecalcapp.com"},
            )
            assert created.status_code == 201
            design_id = created.json()["id"]

            # Design quota enforced (max_designs_per_user=1 -> 409)
            over_designs = await client.post(
                "/api/designs",
                json={"source": example},
                headers={"Origin": "http://test"},
            )
            assert over_designs.status_code == 409

            # Seed Build/Simulation rows and disk artifacts for this design's build key
            build_key = created.json()["latest"]["build_key"]
            b_dir = tmp_path / "builds" / build_key
            s_dir = tmp_path / "simulations" / build_key
            b_dir.mkdir(parents=True, exist_ok=True)
            s_dir.mkdir(parents=True, exist_ok=True)
            (b_dir / "v2_report.json").write_text("{}", encoding="utf-8")
            (s_dir / "summary.json").write_text("{}", encoding="utf-8")
            async with sessions() as s:
                s.add(
                    db.Build(
                        key=build_key,
                        status=db.BuildStatus.done,
                        files=["v2_report.json"],
                        notes=[],
                    )
                )
                s.add(db.Simulation(key=build_key, status=db.BuildStatus.done))
                await s.commit()

            # A second user sharing the same build_key keeps Build alive when one design is deleted
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://test"
            ) as other_client:
                up2 = await other_client.post(
                    "/api/auth/signup",
                    json={"email": "peer@studio.org", "password": "password-peer-8"},
                )
                assert up2.status_code == 201
                shared = await other_client.post(
                    "/api/designs",
                    json={"source": example},
                    headers={"Origin": "http://test"},
                )
                assert shared.status_code == 201
                shared_id = shared.json()["id"]
                assert shared.json()["latest"]["build_key"] == build_key
                # Deleting peer's design leaves shared Build & Simulation intact
                assert (await other_client.delete(f"/api/designs/{shared_id}")).status_code == 204
                async with sessions() as s:
                    assert await s.get(db.Build, build_key) is not None
                    assert await s.get(db.Simulation, build_key) is not None
                assert b_dir.is_dir()
                # Clean up peer account so final assertions see zero AppUser rows
                assert (
                    await other_client.request(
                        "DELETE", "/api/auth/account", json={"password": "password-peer-8"}
                    )
                ).status_code == 200

            # Version quota enforced (max_versions_per_design=1 -> 409)
            modified = example.replace("name: ", "name: Modified ", 1)
            over_versions = await client.post(
                f"/api/designs/{design_id}/versions",
                json={"source": modified},
                headers={"Origin": "http://test"},
            )
            assert over_versions.status_code == 409

            # Password change rejects wrong current password and short new password
            bad_pw = await client.post(
                "/api/auth/password",
                json={"current_password": "wrong", "new_password": "password-two-8"},
            )
            assert bad_pw.status_code == 401
            short_pw = await client.post(
                "/api/auth/password",
                json={"current_password": "password-one-8", "new_password": "short"},
            )
            assert short_pw.status_code == 422

            # Valid password change succeeds and rotates session
            ok_pw = await client.post(
                "/api/auth/password",
                json={"current_password": "password-one-8", "new_password": "password-two-8"},
            )
            assert ok_pw.status_code == 200
            assert ok_pw.json()["user"]["email"] == "owner@studio.org"

            # Admin CLI reset works and revokes existing sessions
            await admin.reset_user_password(database_url, "owner@studio.org", "password-three-8")
            assert (await client.get("/api/designs")).status_code == 401

            # Delete account & change password require auth (401)
            assert (
                await client.post(
                    "/api/auth/password",
                    json={"current_password": "a", "new_password": "password-four-8"},
                )
            ).status_code == 401
            assert (
                await client.request(
                    "DELETE", "/api/auth/account", json={"password": "password-three-8"}
                )
            ).status_code == 401

            signed_in = await client.post(
                "/api/auth/signin",
                json={"email": "owner@studio.org", "password": "password-three-8"},
            )
            assert signed_in.status_code == 200

            bad_del = await client.request(
                "DELETE", "/api/auth/account", json={"password": "wrong"}
            )
            assert bad_del.status_code == 401

            deleted = await client.request(
                "DELETE", "/api/auth/account", json={"password": "password-three-8"}
            )
            assert deleted.status_code == 200
            assert deleted.json()["user"] is None

        # Zero orphaned designs, versions, builds, simulations, or disk artifacts remain
        async with sessions() as s:
            from kilndesigner_api import routes

            assert (await s.scalar(select(func.count()).select_from(db.Design))) == 0
            assert (await s.scalar(select(func.count()).select_from(db.DesignVersion))) == 0
            assert (await s.scalar(select(func.count()).select_from(db.AppUser))) == 0
            assert await s.get(db.Build, build_key) is None
            assert await s.get(db.Simulation, build_key) is None
            assert (
                await routes._find_orphaned_build_keys(s, set())  # pyright: ignore[reportPrivateUsage]
                == set()
            )
            routes._delete_artifact_dirs(tmp_path, {"", "../escape"})  # pyright: ignore[reportPrivateUsage]
        assert not b_dir.exists()
        assert not s_dir.exists()


@pytest.mark.anyio
async def test_save_version_integrity_error_returns_409(
    monkeypatch: pytest.MonkeyPatch, example: str
) -> None:
    from fastapi import HTTPException
    from sqlalchemy.exc import IntegrityError

    from kilndesigner_api import db, routes, schemas

    rolled_back = False

    class _ConflictSession:
        def add(self, _obj: object) -> None:
            return None

        async def commit(self) -> None:
            raise IntegrityError("dup", {}, Exception("unique violation"))

        async def rollback(self) -> None:
            nonlocal rolled_back
            rolled_back = True

    design = db.Design(id=uuid.uuid4(), name="Orig", updated_at=db.now())
    design.versions = [
        db.DesignVersion(
            number=1,
            schema_version=2,
            document={},
            source=example,
            build_key="k1",
        )
    ]

    async def _fake_load(*_args: Any, **_kwargs: Any) -> Any:
        return design

    monkeypatch.setattr(routes, "_load", _fake_load)
    modified = example.replace("name: ", "name: Race ", 1)
    with pytest.raises(HTTPException) as exc:
        await routes.save_version(
            design.id,
            schemas.DesignInput(source=modified),
            _ConflictSession(),  # type: ignore[arg-type]
            None,
            Settings(),
        )
    assert exc.value.status_code == 409
    assert "concurrent version save" in str(exc.value.detail)
    assert rolled_back is True


def test_admin_cli_paths(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import io

    from kilndesigner_api import admin

    # Missing password returns 2
    monkeypatch.delenv("KILNDESIGNER_RESET_PASSWORD", raising=False)
    assert admin.main(["reset-password", "--email", "a@b.com"]) == 2
    assert "Provide the new password" in capsys.readouterr().err

    # Successful --password-stdin path
    called: list[tuple[str, str, str]] = []

    async def _fake_reset(url: str, email: str, pw: str) -> None:
        called.append((url, email, pw))

    monkeypatch.setattr(admin, "reset_user_password", _fake_reset)
    monkeypatch.setattr(admin.sys, "stdin", io.StringIO("new-secret-8\n"))
    rc = admin.main(
        [
            "reset-password",
            "--email",
            "User@Example.com",
            "--password-stdin",
            "--database-url",
            "postgresql+asyncpg://u:p@localhost/db",
        ]
    )
    assert rc == 0
    assert called == [("postgresql+asyncpg://u:p@localhost/db", "User@Example.com", "new-secret-8")]
    assert "user@example.com" in capsys.readouterr().out

    # LookupError returns 1
    async def _missing_reset(_url: str, _email: str, _pw: str) -> None:
        raise LookupError("no account found for nobody@example.com")

    monkeypatch.setattr(admin, "reset_user_password", _missing_reset)
    monkeypatch.setenv("KILNDESIGNER_RESET_PASSWORD", "new-secret-8")
    assert admin.main(["reset-password", "--email", "nobody@example.com"]) == 1
    assert "no account found" in capsys.readouterr().err


@pytest.mark.anyio
async def test_csrf_middleware_and_admin_reset_unit(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from kilndesigner_api import admin, db

    @asynccontextmanager
    async def _no_session() -> AsyncGenerator[Any]:
        class _FakeSession:
            async def scalar(self, *_args: Any, **_kwargs: Any) -> Any:
                return None

            async def execute(self, *_args: Any, **_kwargs: Any) -> Any:
                return None

            async def commit(self) -> None:
                return None

        yield _FakeSession()

    async def _noop_refresh(*_args: Any, **_kwargs: Any) -> None:
        return None

    monkeypatch.setattr(main, "refresh_build_keys", _noop_refresh)
    monkeypatch.setattr(main, "recover_orphaned_inline_jobs", _noop_refresh)
    app = main.create_app(
        Settings(auth_required=True, jobs="inline", auth_rate_limit_max=50, trust_proxy_hops=1)
    )
    app.state.sessions = _no_session
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # Dead session cookie on /api/auth/session is cleared cleanly
        client.cookies.set(auth.SESSION_COOKIE, "stale-tok")
        sess = await client.get("/api/auth/session")
        assert sess.status_code == 200
        assert "max-age=0" in sess.headers.get("set-cookie", "").lower()

        client.cookies.set(auth.SESSION_COOKIE, "tok")
        assert (
            await client.post("/api/auth/signout", headers={"Origin": "https://evil.example.com"})
        ).status_code == 403
        assert (
            await client.post("/api/auth/signout", headers={"Sec-Fetch-Site": "same-site"})
        ).status_code == 403
        assert (
            await client.post("/api/auth/signout", headers={"Sec-Fetch-Site": "same-origin"})
        ).status_code == 200
        assert (
            await client.post(
                "/api/auth/signout",
                headers={"Origin": "https://testserver", "x-forwarded-proto": "https"},
            )
        ).status_code == 200
        # Missing Origin & Sec-Fetch-Site falls back to Referer origin validation
        assert (
            await client.post(
                "/api/auth/signout",
                headers={"Referer": "https://evil.example.com/page"},
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/auth/signout",
                headers={"Referer": "http://testserver/designs"},
            )
        ).status_code == 200
        assert (
            await client.post(
                "/api/auth/signout",
                headers={"Referer": "not-a-valid-referer"},
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/auth/password",
                json={"current_password": "old", "new_password": "new-password-8"},
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 401
        assert (
            await client.request(
                "DELETE",
                "/api/auth/account",
                json={"password": "old"},
                headers={"Origin": "http://testserver"},
            )
        ).status_code == 401

    # Untrusted X-Forwarded-Proto is ignored when trust_proxy_hops=0
    app_direct = main.create_app(
        Settings(auth_required=True, jobs="inline", auth_rate_limit_max=50, trust_proxy_hops=0)
    )
    app_direct.state.sessions = _no_session
    async with AsyncClient(
        transport=ASGITransport(app=app_direct), base_url="http://testserver"
    ) as direct_client:
        spoofed = await direct_client.get("/api/health", headers={"x-forwarded-proto": "https"})
        assert "strict-transport-security" not in spoofed.headers
        direct_client.cookies.set(auth.SESSION_COOKIE, "tok")
        assert (
            await direct_client.post(
                "/api/auth/signout",
                headers={"Origin": "https://testserver", "x-forwarded-proto": "https"},
            )
        ).status_code == 403

    # Multi-hop X-Forwarded-Proto picks the rightmost trusted hop
    app_2hop = main.create_app(
        Settings(auth_required=True, jobs="inline", auth_rate_limit_max=50, trust_proxy_hops=2)
    )
    app_2hop.state.sessions = _no_session
    async with AsyncClient(
        transport=ASGITransport(app=app_2hop), base_url="http://testserver"
    ) as hop_client:
        res_http = await hop_client.get(
            "/api/health", headers={"x-forwarded-proto": "https, http, https"}
        )
        assert "strict-transport-security" not in res_http.headers
        res_https = await hop_client.get(
            "/api/health", headers={"x-forwarded-proto": "http, https, http"}
        )
        assert res_https.headers.get("strict-transport-security") == "max-age=31536000"

    # admin.reset_user_password: missing user -> LookupError, existing user -> hash rotated
    state: dict[str, Any] = {"user": None, "executed": 0, "committed": 0, "disposed": 0}

    class _FakeEngine:
        async def dispose(self) -> None:
            state["disposed"] += 1

    class _FakeAdminSession:
        async def scalar(self, *_args: Any, **_kwargs: Any) -> Any:
            return state["user"]

        async def execute(self, *_args: Any, **_kwargs: Any) -> None:
            state["executed"] += 1

        async def commit(self) -> None:
            state["committed"] += 1

    @asynccontextmanager
    async def _admin_session_ctx() -> AsyncGenerator[_FakeAdminSession]:
        yield _FakeAdminSession()

    def _make_fake_engine(_url: str) -> _FakeEngine:
        return _FakeEngine()

    def _make_fake_sessions(_eng: object) -> Any:
        return _admin_session_ctx

    monkeypatch.setattr(db, "make_engine", _make_fake_engine)
    monkeypatch.setattr(db, "make_sessions", _make_fake_sessions)

    with pytest.raises(LookupError, match="no account found"):
        await admin.reset_user_password(
            "postgresql+asyncpg://u:p@localhost/db", "a@b.com", "pass-1234"
        )
    assert state["disposed"] == 1

    fake_user = SimpleNamespace(id=uuid.uuid4(), password_hash="old-hash")
    state["user"] = fake_user
    await admin.reset_user_password("postgresql+asyncpg://u:p@localhost/db", "a@b.com", "pass-1234")
    assert auth.verify_password("pass-1234", fake_user.password_hash) is True
    assert state["executed"] == 1
    assert state["committed"] == 1
    assert state["disposed"] == 2

    # admin.cli() exits with main()'s return code
    monkeypatch.setattr(admin, "main", lambda: 0)
    with pytest.raises(SystemExit) as exc:
        admin.cli()
    assert exc.value.code == 0

    # Trigger _prune_expired sweep when >= 1024 buckets exist
    big_limiter = auth.AuthRateLimiter(max_requests=5, window_seconds=0.0, max_keys=2048)
    for i in range(1025):
        assert big_limiter.allow(f"ip-{i}") is True
    assert len(big_limiter._hits) == 1  # pyright: ignore[reportPrivateUsage]
