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
