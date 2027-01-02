"""Settings, read from ``KILNDESIGNER_*`` environment variables."""

from __future__ import annotations

from functools import cache
from pathlib import Path

from pydantic import Field, PositiveInt
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KILNDESIGNER_", env_file=".env", extra="ignore")

    # 127.0.0.1 rather than localhost: on Windows, localhost tries IPv6 first, and the compose
    # file publishes its ports on IPv4 only
    database_url: str = "postgresql+asyncpg://kilndesigner:kilndesigner@127.0.0.1:5432/kilndesigner"
    redis_url: str = "redis://127.0.0.1:6379/0"
    data_dir: Path = Path("data")
    """Where built files go: ``<data_dir>/builds/<build key>/``."""
    jobs: str = "arq"
    """``arq`` sends builds to the worker; ``inline`` runs them in the API process."""
    worker_jobs: PositiveInt = 10
    """How many builds the worker runs at once (10 is arq's default). Each one wants a CPU and a
    few hundred MB, so a small machine should run one at a time."""
    cors_origins: list[str] = ["http://localhost:5173"]
    domain: str | None = None
    """Public deployment hostname (``KILNDESIGNER_DOMAIN``) permitted on hosted ``/mcp``."""
    allowed_hosts: list[str] = Field(default_factory=list)
    """Additional exact hostnames or multi-label ``.domain.tld`` suffixes allowed on ``/mcp``."""
    static_dir: Path | None = None
    """Optional built ``web/dist`` directory served by FastAPI (Cloud Run single-container mode)."""
    basic_auth_user: str | None = None
    basic_auth_password: str | None = None
    auth_required: bool = False
    """Require a signed-in user for saved designs and builds (true on Cloud Run)."""
    site_label: str | None = None
    """Optional environment label exposed on /api/auth/session (e.g. ``staging``)."""
    session_ttl_days: int = 30
    auth_rate_limit_max: int = 30
    trust_proxy_hops: int = 0
    """Trusted reverse-proxy hops in ``X-Forwarded-For``; ``0`` uses ``request.client.host``."""
    stale_job_seconds: int = 600
    """Age (seconds) after which a stuck queued/running build or simulation may be re-queued."""
    max_request_body_bytes: int = 1_048_576
    """Maximum accepted HTTP request body size (bytes); excess returns 413."""
    inline_job_concurrency: int = 2
    """Maximum concurrent builds/simulations executed by ``InlineRunner``."""
    compute_rate_limit_max: int = 20
    """Per-IP requests per minute allowed on heavy anonymous compute POST endpoints."""
    analysis_rate_limit_max: int = 60
    """Per-IP requests per minute allowed on non-firing anonymous analysis POST endpoints."""
    ready_cache_seconds: int = 30
    """TTL (seconds) for caching healthy ``GET /api/ready`` DB probes (avoids waking Neon)."""
    max_designs_per_user: int = 100
    """Maximum saved designs per authenticated user (0 disables the quota)."""
    max_versions_per_design: int = 100
    """Maximum immutable versions per saved design for authenticated users (0 disables)."""


@cache
def get_settings() -> Settings:
    return Settings()
