"""Password hashing, opaque session tokens, email validation, and auth rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from collections import OrderedDict, deque
from datetime import UTC, datetime, timedelta

SESSION_COOKIE = "kilndesigner_session"

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_MAXMEM = 32 * 1024 * 1024

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(email: str) -> str:
    """Trim and lowercase an email address, rejecting malformed inputs."""
    cleaned = email.strip().lower()
    if not cleaned or len(cleaned) > 320 or not _EMAIL_RE.match(cleaned):
        raise ValueError("enter a valid email address")
    return cleaned


def normalize_display_name(display_name: str | None, email: str) -> str:
    """Use the trimmed display name, or fall back to the email's local part."""
    cleaned = (display_name or "").strip()
    if cleaned:
        return cleaned[:120]
    return email.split("@", 1)[0][:120]


def validate_password(password: str) -> str:
    """Enforce reasonable minimum and maximum lengths for scrypt passwords."""
    if len(password) < 8:
        raise ValueError("password must be at least 8 characters")
    if len(password) > 256:
        raise ValueError("password must be 256 characters or fewer")
    return password


def hash_password(password: str) -> str:
    """Hash a password with stdlib scrypt and a fresh 16-byte salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
        maxmem=_SCRYPT_MAXMEM,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time verification against a ``hash_password`` digest string."""
    parts = stored.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
    except ValueError:
        return False
    if n < 2 or r < 1 or p < 1 or not expected:
        return False
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
        maxmem=_SCRYPT_MAXMEM,
    )
    return hmac.compare_digest(derived, expected)


DUMMY_PASSWORD_HASH: str = hash_password("kilndesigner-dummy-timing-guard")


def new_session_token() -> str:
    """Generate a high-entropy opaque bearer token for the HttpOnly session cookie."""
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """Return the SHA-256 hex digest stored in ``user_session.token_hash``."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_expiry(ttl_days: int, *, now: datetime | None = None) -> datetime:
    """Compute the UTC expiration timestamp for a newly issued session."""
    base = now if now is not None else datetime.now(UTC)
    if base.tzinfo is None:
        base = base.replace(tzinfo=UTC)
    return base + timedelta(days=ttl_days)


class AuthRateLimiter:
    """In-memory per-client sliding-window rate limiter for auth endpoints."""

    def __init__(
        self,
        max_requests: int = 30,
        window_seconds: float = 60.0,
        *,
        max_keys: int = 4096,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max(1, max_keys)
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def _prune_expired(self, cutoff: float) -> None:
        stale = [k for k, bucket in self._hits.items() if not bucket or bucket[-1] <= cutoff]
        for k in stale:
            del self._hits[k]

    def allow(self, key: str) -> bool:
        """Record a hit for ``key`` if below ``max_requests`` in the active window."""
        if self.max_requests <= 0:
            return True
        now = time.monotonic()
        cutoff = now - self.window_seconds
        if len(self._hits) >= 1024:
            self._prune_expired(cutoff)
        bucket = self._hits.get(key)
        if bucket is None:
            while len(self._hits) >= self.max_keys:
                self._hits.popitem(last=False)
            bucket = deque()
            self._hits[key] = bucket
        else:
            self._hits.move_to_end(key)
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True

    def reset(self) -> None:
        """Clear recorded rate-limit buckets."""
        self._hits.clear()
