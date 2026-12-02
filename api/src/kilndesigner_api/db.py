"""The database: designs, their immutable versions, and builds (ADR 0006)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    type_annotation_map = {  # noqa: RUF012 (SQLAlchemy reads this class attribute)
        datetime: DateTime(timezone=True),
        dict[str, Any]: JSONB,
        list[str]: JSONB,
    }


class AppUser(Base):
    """A registered Kilndesigner user account."""

    __tablename__ = "app_user"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UserSession(Base):
    """A server-side session backing an HttpOnly session cookie."""

    __tablename__ = "user_session"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]


class Design(Base):
    """A design's identity. Its content lives in its versions."""

    __tablename__ = "design"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    versions: Mapped[list[DesignVersion]] = relationship(
        back_populates="design",
        order_by="DesignVersion.number",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class DesignVersion(Base):
    """One saved state of a design. Never updated: saving adds a version."""

    __tablename__ = "design_version"
    __table_args__ = (UniqueConstraint("design_id", "number"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    design_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("design.id", ondelete="CASCADE"))
    number: Mapped[int]
    schema_version: Mapped[int]
    document: Mapped[dict[str, Any]]
    """The design as JSON: the same shape as the YAML file."""
    source: Mapped[str] = mapped_column(Text)
    """The YAML as written, comments and all."""
    build_key: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    design: Mapped[Design] = relationship(back_populates="versions")


class BuildStatus(StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"


class Build(Base):
    """The files built from a design, shared by every version with the same build key."""

    __tablename__ = "build"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[BuildStatus] = mapped_column(String(16), default=BuildStatus.queued)
    files: Mapped[list[str]] = mapped_column(default=list)
    notes: Mapped[list[str]] = mapped_column(default=list)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]


class Simulation(Base):
    """A simulated firing of a design, by its build key. The results are Parquet files in the
    data folder; this row holds the run's status and its headline figures (ADR 0007)."""

    __tablename__ = "simulation"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[BuildStatus] = mapped_column(String(16), default=BuildStatus.queued)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    """Duration, energy, cost, whether the schedule was kept."""
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]


def normalize_database_url(url: str) -> tuple[str, dict[str, Any]]:
    """Normalize managed Postgres URLs (e.g. Neon) for SQLAlchemy + asyncpg."""
    parts = urlsplit(url)
    scheme = "postgresql+asyncpg" if parts.scheme in {"postgres", "postgresql"} else parts.scheme
    connect_args: dict[str, Any] = {}
    params: list[tuple[str, str]] = []
    has_ssl_param = False
    sslmode: str | None = None
    for key, val in parse_qsl(parts.query, keep_blank_values=True):
        if key == "sslmode":
            sslmode = val
        elif key == "channel_binding":
            continue
        else:
            if key == "ssl":
                has_ssl_param = True
            params.append((key, val))
    if sslmode is not None and not has_ssl_param:
        connect_args["ssl"] = sslmode.lower() != "disable"
    clean_url = urlunsplit((scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))
    return clean_url, connect_args


def make_engine(url: str) -> AsyncEngine:
    clean_url, connect_args = normalize_database_url(url)
    return create_async_engine(clean_url, pool_pre_ping=True, connect_args=connect_args)


def make_sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
