"""The API's routes: designs, their versions, builds, simulations, and v2 endpoints."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
import time
import unicodedata
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from functools import cache
from importlib import resources
from pathlib import Path, PurePath
from typing import Annotated, Any, Literal

import anyio
import anyio.to_thread
import yaml
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import ValidationError
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from kilndesigner import results
from kilndesigner.cones import cone_names, cone_rates
from kilndesigner.design2 import Design as Design2
from kilndesigner.design2 import parse as parse_design2
from kilndesigner.design2.follows import link, merged, own_paths
from kilndesigner.design2.loader import DesignFileError, read_yaml, safe_sibling_yaml, worked_in
from kilndesigner.ingredients import ingredients
from kilndesigner.library import alloys, materials
from kilndesigner.resolved.bom_bridge import cad_bom_overlay_for_spec
from kilndesigner.resolved.surface import (
    RESOLVED_TO_DESIGN2,
    list_resolved_models,
    resolved_bom,
    resolved_detail,
    resolved_dxf,
    resolved_mesh_3d,
    resolved_sheet_svg,
)
from kilndesigner.sheet import Check as V2CheckSheet
from kilndesigner.v2 import (
    BuilderDraft,
    BuilderWallLayer,
    KilnSpec,
    NotModelledError,
    ScheduleSegment,
    bom_from_spec,
    bricks_from_spec,
    build_plan_dxf,
    build_plan_html,
    build_plan_svg,
    check_sheets_from_report,
    checks_from_report,
    design_spec,
    design_spec_with_firing,
    door_headers_from_spec,
    draft_from_spec,
    envelope_from_spec,
    evaluate_schedule,
    foundation_from_spec,
    from_design,
    furniture_from_spec,
    hardware_from_spec,
    hybrid_from_spec,
    preset_schedules,
    studio_recipes,
    v2_build_key,
    yaml_from_draft,
)
from kilndesigner.v2.builder import BuilderMix, BuilderMixIngredient
from kilndesigner.v2.reference_data import kiln_entry
from kilndesigner.v2.resolve import resolve_spec
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR
from kilndesigner.v2.synthesize import KilnDesignBrief, synthesize_kiln
from kilndesigner_api import auth, db, schemas
from kilndesigner_api.jobs import JobRunner
from kilndesigner_api.settings import Settings
from kilndesigner_api.tasks import build_dir, simulation_dir

router = APIRouter(
    prefix="/api",
    responses={422: {"model": schemas.InvalidDesign, "description": "The design is not valid"}},
)

SANDBOX_DOC_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
_FILENAME_BAD_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _ascii_filename_slug(raw: str, fallback: str = "kiln") -> str:
    """Normalize a spec or model ID into a safe ASCII filename fragment for Content-Disposition."""
    ascii_text = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode("ascii")
    slug = _FILENAME_BAD_RE.sub("-", ascii_text).strip(".-_")[:80]
    return slug or fallback


class InvalidDesignError(Exception):
    def __init__(self, problems: list[schemas.Problem]) -> None:
        self.problems = problems


@cache
def _gas_data() -> dict[str, Any]:
    text = resources.files("kilndesigner.data").joinpath("gas.yaml").read_text(encoding="utf-8")
    data: dict[str, Any] = yaml.safe_load(text)
    return data


async def _session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as s:
        yield s


def _runner(request: Request) -> JobRunner:
    return request.app.state.runner


def _settings(request: Request) -> Settings:
    return request.app.state.settings


Session = Annotated[AsyncSession, Depends(_session)]
Runner = Annotated[JobRunner, Depends(_runner)]
AppSettings = Annotated[Settings, Depends(_settings)]


async def _optional_actor(request: Request, s: Session) -> db.AppUser | None:
    token = request.cookies.get(auth.SESSION_COOKIE)
    if not token:
        return None
    now = datetime.now(UTC)
    return await s.scalar(
        select(db.AppUser)
        .join(db.UserSession, db.UserSession.user_id == db.AppUser.id)
        .where(
            db.UserSession.token_hash == auth.hash_session_token(token),
            db.UserSession.expires_at > now,
        )
    )


def _require_actor(
    actor: Annotated[db.AppUser | None, Depends(_optional_actor)],
    settings: AppSettings,
) -> db.AppUser | None:
    if settings.auth_required and actor is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign in required")
    return actor


OptionalActor = Annotated[db.AppUser | None, Depends(_optional_actor)]
Actor = Annotated[db.AppUser | None, Depends(_require_actor)]


def _can_access_design(design: db.Design, actor: db.AppUser | None, auth_required: bool) -> bool:
    if auth_required:
        return actor is not None and design.owner_id == actor.id
    return design.owner_id is None or (actor is not None and design.owner_id == actor.id)


async def _ensure_key_access(
    s: AsyncSession,
    key: str,
    actor: db.AppUser | None,
    auth_required: bool,
    *,
    require_known: bool = False,
) -> None:
    if auth_required:
        assert actor is not None
        owned = await s.scalar(
            select(func.count())
            .select_from(db.DesignVersion)
            .join(db.Design, db.Design.id == db.DesignVersion.design_id)
            .where(db.DesignVersion.build_key == key, db.Design.owner_id == actor.id)
        )
        if not owned:
            msg = "no design version has this build key" if require_known else "not found"
            raise HTTPException(status.HTTP_404_NOT_FOUND, msg)
        return

    known = await s.scalar(
        select(func.count()).select_from(db.DesignVersion).where(db.DesignVersion.build_key == key)
    )
    if not known:
        if require_known:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no design version has this build key")
        return

    cond = db.Design.owner_id.is_(None)
    if actor is not None:
        cond = or_(db.Design.owner_id.is_(None), db.Design.owner_id == actor.id)
    accessible = await s.scalar(
        select(func.count())
        .select_from(db.DesignVersion)
        .join(db.Design, db.Design.id == db.DesignVersion.design_id)
        .where(db.DesignVersion.build_key == key, cond)
    )
    if not accessible:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no design version has this build key")


async def _load(
    s: AsyncSession,
    design_id: uuid.UUID,
    *,
    actor: db.AppUser | None = None,
    auth_required: bool = False,
) -> db.Design:
    design = await s.scalar(
        select(db.Design)
        .where(db.Design.id == design_id)
        .options(selectinload(db.Design.versions))
        .execution_options(populate_existing=True)  # pick up server defaults after a commit
    )
    if design is None or not _can_access_design(design, actor, auth_required):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such design")
    return design


def _out(design: db.Design) -> schemas.Design:
    return schemas.Design(
        id=design.id,
        name=design.name,
        created_at=design.created_at,
        updated_at=design.updated_at,
        versions=[schemas.VersionSummary.model_validate(v) for v in design.versions],
        latest=schemas.Version.model_validate(design.versions[-1]),
    )


FILES_MISSING = (
    "its files are no longer in the data folder (it was cleared, or another setup shares this "
    "database)"
)


async def _get_build(s: AsyncSession, settings: Settings, key: str) -> db.Build | None:
    """A build, marked failed if it finished but its files have gone, so it can be built again."""
    build = await s.get(db.Build, key)
    if build is not None and build.status == db.BuildStatus.done:
        folder = build_dir(settings.data_dir, key)
        if not all((folder / name).is_file() for name in build.files):
            build.status, build.error = db.BuildStatus.failed, FILES_MISSING
            await s.commit()
    return build


def _new_version(
    design: db.Design,
    number: int,
    schema_version: int,
    document: dict[str, Any],
    source: str,
    key: str,
) -> db.DesignVersion:
    return db.DesignVersion(
        design=design,
        number=number,
        schema_version=schema_version,
        document=document,
        source=source,
        build_key=key,
    )


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(request: Request, settings: AppSettings) -> JSONResponse:
    """Readiness probe verifying Postgres reachability (TTL-cached) and writable ``data_dir``."""
    db_status = "ok"
    data_status = "ok"
    sessions_obj = getattr(request.app.state, "sessions", None)
    cache_id, cache_expires = getattr(request.app.state, "ready_db_cache", (0, 0.0))
    now_mono = time.monotonic()
    db_cached = (
        sessions_obj is not None
        and settings.ready_cache_seconds > 0
        and cache_id == id(sessions_obj)
        and now_mono < cache_expires
    )
    if not db_cached:
        _check_analysis_rate_limit(request)
        try:
            if sessions_obj is None:
                raise RuntimeError("database sessions not initialized")

            async def _ping_db() -> None:
                async with sessions_obj() as s:
                    await s.execute(text("SELECT 1"))

            await asyncio.wait_for(_ping_db(), timeout=5.0)
            if settings.ready_cache_seconds > 0:
                request.app.state.ready_db_cache = (
                    id(sessions_obj),
                    time.monotonic() + settings.ready_cache_seconds,
                )
        except Exception:
            db_status = "unavailable"

    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            dir=settings.data_dir, prefix=".ready-", delete=True
        ) as tmp:
            tmp.write(b"ok")
            tmp.flush()
    except OSError:
        data_status = "unwritable"

    ok = db_status == "ok" and data_status == "ok"
    return JSONResponse(
        {
            "status": "ok" if ok else "unavailable",
            "database": db_status,
            "data_dir": data_status,
        },
        status_code=status.HTTP_200_OK if ok else status.HTTP_503_SERVICE_UNAVAILABLE,
    )


@router.get("/schema")
async def design_schema() -> dict[str, Any]:
    """The design file's JSON Schema: ADR 0018 (schema: 2)."""
    return Design2.model_json_schema(by_alias=True)


@router.get("/library")
async def library() -> schemas.Library:
    """What the forms offer: the materials library, alloys, cones and burners."""
    gas = _gas_data()
    burners = [
        schemas.LibraryEntry(id=name, name=f"{name} (venturi)")
        for name in gas["venturi_burners"]["models"]
    ] + [
        schemas.LibraryEntry(id=name, name=f"Ward {name} (power)")
        for name in gas["power_burners"]["models"]
    ]
    return schemas.Library(
        materials=[
            schemas.LibraryMaterial(
                id=m.id, name=m.name, kind=m.kind, max_service=m.max_service, density=m.density
            )
            for m in materials().values()
        ],
        ingredients=[
            schemas.LibraryIngredient(
                id=i.id, name=i.name, role=i.role, needs_density=i.density is None
            )
            for i in ingredients().values()
        ],
        alloys=[schemas.LibraryEntry(id=a.id, name=a.name) for a in alloys().values()],
        cones=list(cone_names()),
        cone_rates={c: list(cone_rates(c)) for c in cone_names()},
        burners=burners,
        studio_recipes=[
            schemas.LibraryStudioRecipe(
                id=r.id,
                name=r.name,
                parts=[
                    schemas.LibraryMixPart(
                        ingredient=p.ingredient,
                        mass_kg=p.mass_kg,
                        density_kg_m3=p.density_kg_m3,
                    )
                    for p in r.parts
                ],
                water_kg=r.water_kg,
                foam_pct=r.foam_pct,
                source=r.source,
            )
            for r in studio_recipes().values()
        ],
    )


@router.post("/designs/check")
async def check_design(body: schemas.DesignInput) -> schemas.CheckedDesign:
    """Check a design without saving it, and return it as both a document and YAML: the form and
    the YAML tab trade the design through here."""
    _, _, document, source, _ = await anyio.to_thread.run_sync(read_design, body)
    return schemas.CheckedDesign(document=document, source=source)


@router.get("/designs")
async def list_designs(
    s: Session, actor: Actor, settings: AppSettings
) -> list[schemas.DesignSummary]:
    stmt = select(db.Design)
    if settings.auth_required:
        assert actor is not None
        stmt = stmt.where(db.Design.owner_id == actor.id)
    elif actor is not None:
        stmt = stmt.where(or_(db.Design.owner_id.is_(None), db.Design.owner_id == actor.id))
    else:
        stmt = stmt.where(db.Design.owner_id.is_(None))
    rows = await s.scalars(stmt.order_by(db.Design.updated_at.desc()))
    return [schemas.DesignSummary.model_validate(d) for d in rows]


async def _find_orphaned_build_keys(s: AsyncSession, candidate_keys: set[str]) -> set[str]:
    cleaned = {k for k in candidate_keys if k}
    if not cleaned:
        return set()
    still_used = set(
        (
            await s.scalars(
                select(db.DesignVersion.build_key).where(db.DesignVersion.build_key.in_(cleaned))
            )
        ).all()
    )
    orphaned = {k for k in cleaned if k not in still_used}
    if not orphaned:
        return set()
    active_statuses = (db.BuildStatus.queued, db.BuildStatus.running)
    active_keys = set(
        (
            await s.scalars(
                select(db.Build.key)
                .where(db.Build.key.in_(orphaned), db.Build.status.in_(active_statuses))
                .union(
                    select(db.Simulation.key).where(
                        db.Simulation.key.in_(orphaned),
                        db.Simulation.status.in_(active_statuses),
                    )
                )
            )
        ).all()
    )
    purgeable = orphaned - active_keys
    if purgeable:
        await s.execute(delete(db.Simulation).where(db.Simulation.key.in_(purgeable)))
        await s.execute(delete(db.Build).where(db.Build.key.in_(purgeable)))
    return purgeable


def _delete_artifact_dirs(data_dir: Path, keys: set[str]) -> None:
    for key in keys:
        if not key or "/" in key or "\\" in key or ".." in key:
            continue
        shutil.rmtree(build_dir(data_dir, key), ignore_errors=True)
        shutil.rmtree(simulation_dir(data_dir, key), ignore_errors=True)


@router.post("/designs", status_code=status.HTTP_201_CREATED)
async def create_design(
    body: schemas.DesignInput, s: Session, actor: Actor, settings: AppSettings
) -> schemas.Design:
    schema_version, name, document, source, key = await anyio.to_thread.run_sync(read_design, body)
    if actor is not None and settings.max_designs_per_user > 0:
        await s.scalar(select(db.AppUser.id).where(db.AppUser.id == actor.id).with_for_update())
        count = (
            await s.scalar(
                select(func.count()).select_from(db.Design).where(db.Design.owner_id == actor.id)
            )
            or 0
        )
        if count >= settings.max_designs_per_user:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"design limit ({settings.max_designs_per_user}) reached; "
                "delete an unused design first",
            )
    design = db.Design(name=name, owner_id=actor.id if actor is not None else None)
    s.add(_new_version(design, 1, schema_version, document, source, key))
    await s.commit()
    return _out(
        await _load(
            s,
            design.id,
            actor=actor,
            auth_required=actor is not None and design.owner_id is not None,
        )
    )


@router.get("/designs/{design_id}")
async def get_design(
    design_id: uuid.UUID, s: Session, actor: Actor, settings: AppSettings
) -> schemas.Design:
    return _out(await _load(s, design_id, actor=actor, auth_required=settings.auth_required))


@router.delete("/designs/{design_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_design(
    design_id: uuid.UUID, s: Session, actor: Actor, settings: AppSettings
) -> None:
    design = await _load(s, design_id, actor=actor, auth_required=settings.auth_required)
    candidate_keys = {v.build_key for v in design.versions if v.build_key}
    await s.delete(design)
    await s.flush()
    orphaned = await _find_orphaned_build_keys(s, candidate_keys)
    await s.commit()
    _delete_artifact_dirs(settings.data_dir, orphaned)


@router.post("/designs/{design_id}/versions")
async def save_version(
    design_id: uuid.UUID,
    body: schemas.DesignInput,
    s: Session,
    actor: Actor,
    settings: AppSettings,
) -> schemas.Design:
    """Save a new version. Saving the latest version again, unchanged, adds nothing."""
    schema_version, name, document, source, key = await anyio.to_thread.run_sync(read_design, body)
    design = await _load(s, design_id, actor=actor, auth_required=settings.auth_required)
    latest = design.versions[-1]
    if source == latest.source:
        return _out(design)
    if (
        actor is not None
        and settings.max_versions_per_design > 0
        and len(design.versions) >= settings.max_versions_per_design
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"version limit ({settings.max_versions_per_design}) reached for this design",
        )
    design.name, design.updated_at = name, db.now()
    s.add(_new_version(design, latest.number + 1, schema_version, document, source, key))
    try:
        await s.commit()
    except IntegrityError:
        await s.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "concurrent version save detected; reload and retry",
        ) from None
    return _out(await _load(s, design_id, actor=actor, auth_required=settings.auth_required))


@router.get("/designs/{design_id}/versions/{number}")
async def get_version(
    design_id: uuid.UUID, number: int, s: Session, actor: Actor, settings: AppSettings
) -> schemas.Version:
    await _load(s, design_id, actor=actor, auth_required=settings.auth_required)
    version = await s.scalar(
        select(db.DesignVersion).where(
            db.DesignVersion.design_id == design_id, db.DesignVersion.number == number
        )
    )
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such version")
    return schemas.Version.model_validate(version)


def _is_stale_job(created_at: datetime | None, stale_seconds: int) -> bool:
    if stale_seconds <= 0 or created_at is None:
        return False
    ts = created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=UTC)
    return (datetime.now(UTC) - ts) >= timedelta(seconds=stale_seconds)


@router.post("/builds/{key}", status_code=status.HTTP_202_ACCEPTED)
async def start_build(
    key: str, s: Session, runner: Runner, settings: AppSettings, actor: Actor
) -> schemas.Build:
    """Build a design version by its build key. A build already made is returned as it is."""
    await _ensure_key_access(s, key, actor, settings.auth_required, require_known=True)
    build = await _get_build(s, settings, key)
    if build is None:
        build = db.Build(key=key, status=db.BuildStatus.queued, files=[], notes=[])
        s.add(build)
    elif build.status == db.BuildStatus.failed or (
        build.status in (db.BuildStatus.queued, db.BuildStatus.running)
        and _is_stale_job(build.created_at, settings.stale_job_seconds)
    ):
        build.status, build.error, build.finished_at = db.BuildStatus.queued, None, None
        build.created_at = db.now()
    else:
        return schemas.Build.model_validate(build)
    await s.commit()
    await s.refresh(build)
    queued = schemas.Build.model_validate(build)
    await runner.submit_build(key)
    return queued


@router.get("/builds/{key}")
async def get_build(key: str, s: Session, settings: AppSettings, actor: Actor) -> schemas.Build:
    await _ensure_key_access(s, key, actor, settings.auth_required)
    build = await _get_build(s, settings, key)
    if build is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not built")
    return schemas.Build.model_validate(build)


@router.get("/builds/{key}/v2-report")
async def build_v2_report(
    key: str, s: Session, settings: AppSettings, actor: Actor
) -> dict[str, Any]:
    """The v2 build's report, with statics, heat, units, missing fields, and working."""
    await _ensure_key_access(s, key, actor, settings.auth_required)
    build = await _get_build(s, settings, key)
    if build is None or build.status != db.BuildStatus.done or "v2-report.json" not in build.files:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no v2 report")
    path = build_dir(settings.data_dir, key) / "v2-report.json"
    data: dict[str, Any] = json.loads(path.read_bytes())
    return data


def _has_simulation_files(folder: Path) -> bool:
    return (folder / results.V2_SUMMARY).is_file()


async def _done_simulation(s: AsyncSession, settings: Settings, key: str) -> Path:
    """The folder of a finished simulation, or 404."""
    sim = await s.get(db.Simulation, key)
    folder = simulation_dir(settings.data_dir, key)
    if sim is None or sim.status != db.BuildStatus.done or not _has_simulation_files(folder):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no finished simulation")
    return folder


@router.post("/simulations/{key}", status_code=status.HTTP_202_ACCEPTED)
async def start_simulation(
    key: str, s: Session, runner: Runner, settings: AppSettings, actor: Actor
) -> schemas.Simulation:
    """Simulate a firing of a design version, by its build key. A finished run is returned."""
    await _ensure_key_access(s, key, actor, settings.auth_required, require_known=True)
    sim = await s.get(db.Simulation, key)
    if sim is not None and sim.status == db.BuildStatus.done:
        if _has_simulation_files(simulation_dir(settings.data_dir, key)):
            return schemas.Simulation.model_validate(sim)
        sim.status = db.BuildStatus.failed  # its files have gone: run it again
    if sim is None:
        sim = db.Simulation(key=key)
        s.add(sim)
    elif sim.status == db.BuildStatus.failed or (
        sim.status in (db.BuildStatus.queued, db.BuildStatus.running)
        and _is_stale_job(sim.created_at, settings.stale_job_seconds)
    ):
        sim.status, sim.error, sim.finished_at = db.BuildStatus.queued, None, None
        sim.created_at = db.now()
    else:
        return schemas.Simulation.model_validate(sim)
    await s.commit()
    await s.refresh(sim)
    queued = schemas.Simulation.model_validate(sim)
    await runner.submit_simulation(key)
    return queued


@router.get("/simulations/{key}")
async def get_simulation(
    key: str, s: Session, settings: AppSettings, actor: Actor
) -> schemas.Simulation:
    await _ensure_key_access(s, key, actor, settings.auth_required)
    sim = await s.get(db.Simulation, key)
    if sim is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not simulated")
    return schemas.Simulation.model_validate(sim)


@router.get("/simulations/{key}/v2/result")
async def simulation_v2_result(
    key: str, s: Session, settings: AppSettings, actor: Actor
) -> results.V2FiringSummary:
    """The v2 firing's summary, energy breakdown, events, and step count."""
    await _ensure_key_access(s, key, actor, settings.auth_required)
    return results.read_v2_summary(await _done_simulation(s, settings, key))


@router.get("/simulations/{key}/v2/series")
async def simulation_v2_series(
    key: str,
    s: Session,
    settings: AppSettings,
    actor: Actor,
    max_points: Annotated[int, Query(ge=2, le=20_000)] = 500,
) -> list[results.V2FiringPoint]:
    """The v2 firing through time, read from Parquet with DuckDB, thinned to ``max_points``."""
    await _ensure_key_access(s, key, actor, settings.auth_required)
    folder = await _done_simulation(s, settings, key)
    if not (folder / results.V2_SERIES).is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no v2 firing series")
    return results.read_v2_series(folder, max_points)


@router.get("/builds/{key}/files/{name:path}", response_class=FileResponse)
async def build_file(
    key: str, name: str, s: Session, settings: AppSettings, actor: Actor
) -> FileResponse:
    """A file the build wrote, by its path in the build: ``v2-report.json``.
    Only the paths the build recorded can be fetched."""
    await _ensure_key_access(s, key, actor, settings.auth_required)
    build = await _get_build(s, settings, key)
    if build is None or build.status != db.BuildStatus.done or name not in build.files:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such file")
    return FileResponse(build_dir(settings.data_dir, key) / name, filename=PurePath(name).name)


def _design2_dir() -> Path:
    configured = os.environ.get("KILNDESIGNER_EXAMPLES")
    if not configured:
        return DEFAULT_DESIGN2_DIR
    base = Path(configured)
    archived = base / "archive" / "design2"
    return archived if archived.is_dir() else base / "design2"


def _resolved_dir() -> Path | None:
    configured = os.environ.get("KILNDESIGNER_EXAMPLES")
    return Path(configured) / "resolved" if configured else None


def _parse_v2_example_meta(path: Path, text: str) -> tuple[str, str] | None:
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    raw = yaml.load(text, Loader=loader)
    if not isinstance(raw, dict) or raw.get("mode") != "reference":
        return None
    ref = raw.get("reference")
    kiln_id = ref.get("kiln") if isinstance(ref, dict) and ref.get("kiln") else path.stem
    name = raw.get("name")
    return str(kiln_id), name if isinstance(name, str) else path.stem


def _parse_v2_template_meta(path: Path, text: str) -> tuple[str, str] | None:
    if not path.name.startswith("template-"):
        return None
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    raw = yaml.load(text, Loader=loader)
    if not isinstance(raw, dict) or raw.get("mode") != "user":
        return None
    name = raw.get("name")
    return path.stem, name if isinstance(name, str) else path.stem


def _list_v2_files(
    folder: Path,
    meta_fn: Callable[[Path, str], tuple[str, str] | None],
) -> list[schemas.V2ExampleSummary]:
    if not folder.is_dir():
        return []
    out: list[schemas.V2ExampleSummary] = []
    for path in sorted(folder.glob("*.yaml")):
        meta = meta_fn(path, path.read_text(encoding="utf-8"))
        if meta is None:
            continue
        item_id, name = meta
        out.append(schemas.V2ExampleSummary(id=item_id, name=name))
    return out


def _get_v2_file(
    folder: Path,
    item_id: str,
    meta_fn: Callable[[Path, str], tuple[str, str] | None],
) -> schemas.V2ExampleDetail | None:
    if (
        not item_id
        or "/" in item_id
        or "\\" in item_id
        or ".." in item_id
        or "\x00" in item_id
        or not folder.is_dir()
    ):
        return None
    base = folder.resolve()
    candidate = (folder / f"{item_id}.yaml").resolve()
    if not candidate.is_relative_to(base) or candidate.parent != base or not candidate.is_file():
        return None
    source = candidate.read_text(encoding="utf-8")
    meta = meta_fn(candidate, source)
    if meta is None:
        return None
    parsed_id, name = meta
    return schemas.V2ExampleDetail(id=parsed_id, name=name, source=source)


def _list_v2_examples(folder: Path) -> list[schemas.V2ExampleSummary]:
    return _list_v2_files(folder, _parse_v2_example_meta)


def _get_v2_example(folder: Path, example_id: str) -> schemas.V2ExampleDetail | None:
    return _get_v2_file(folder, example_id, _parse_v2_example_meta)


def _list_v2_templates(folder: Path) -> list[schemas.V2ExampleSummary]:
    return _list_v2_files(folder, _parse_v2_template_meta)


def _get_v2_template(folder: Path, template_id: str) -> schemas.V2ExampleDetail | None:
    if not template_id.startswith("template-"):
        return None
    return _get_v2_file(folder, template_id, _parse_v2_template_meta)


def _taken_word(value: Any) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if "value" in value and value["value"] is not None:
            return str(value["value"])
        readings = value.get("readings")
        if isinstance(readings, list):
            for reading in readings:
                if isinstance(reading, dict) and reading.get("taken") and "value" in reading:
                    return str(reading["value"])
            for reading in readings:
                if (
                    isinstance(reading, dict)
                    and "value" in reading
                    and reading["value"] is not None
                ):
                    return str(reading["value"])
    return None


def _load_raw_yaml(path: Path, raw_cache: dict[Path, Any]) -> Any:
    if path not in raw_cache:
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        raw_cache[path] = yaml.load(path.read_text(encoding="utf-8"), Loader=loader)
    return raw_cache[path]


def _resolve_raw_follows(
    data: dict[str, Any],
    folder: Path,
    raw_cache: dict[Path, Any],
    busy: tuple[str, ...] = (),
) -> dict[str, Any]:
    found = link(data)
    if found is None:
        return data
    name, drop = found
    if name in busy:
        return data
    parent = safe_sibling_yaml(folder, name)
    if parent is None:
        return data
    parent_raw = _load_raw_yaml(parent, raw_cache)
    if not isinstance(parent_raw, dict):
        return data
    base = _resolve_raw_follows(parent_raw, folder, raw_cache, (*busy, name))
    return merged(base, data, name, drop)


def _catalog_entry_from_path(
    path: Path,
    folder: Path,
    raw_cache: dict[Path, Any],
    *,
    source: str | None = None,
) -> schemas.V2CatalogEntry | None:
    text = source if source is not None else path.read_text(encoding="utf-8")
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    raw = yaml.load(text, Loader=loader)
    raw_cache[path] = raw
    if not isinstance(raw, dict):
        return None
    resolved = _resolve_raw_follows(raw, folder, raw_cache)

    mode = resolved.get("mode")
    category: Literal["reference", "template", "user"]
    if mode == "reference":
        category = "reference"
    elif path.name.startswith("template-"):
        category = "template"
    else:
        category = "user"

    name = resolved.get("name")
    title = name if isinstance(name, str) else path.stem

    parts = resolved.get("parts")
    fuels: list[str] = []
    roof_forms: list[str] = []
    chamber_count = 0
    if isinstance(parts, dict):
        for part_name, part in parts.items():
            if not isinstance(part, dict):
                continue
            kind = part.get("kind")
            if kind == "chamber":
                chamber_count += 1
            elif kind == "fuel":
                fuel_label = _taken_word(part.get("fuel")) or str(part_name)
                if fuel_label not in fuels:
                    fuels.append(fuel_label)
            elif kind == "elements" and "electric" not in fuels:
                fuels.append("electric")
            elif kind == "roof":
                form_label = _taken_word(part.get("form"))
                if form_label and form_label not in roof_forms:
                    roof_forms.append(form_label)

    target_cone: str | None = None
    firing = resolved.get("firing")
    if isinstance(firing, dict):
        targets = firing.get("targets")
        if isinstance(targets, dict):
            fallback_cone: str | None = None
            for target in targets.values():
                if not isinstance(target, dict):
                    continue
                cone = _taken_word(target.get("cone"))
                if cone is None:
                    continue
                if target.get("during") is None:
                    target_cone = cone
                    break
                if fallback_cone is None:
                    fallback_cone = cone
            if target_cone is None:
                target_cone = fallback_cone

    return schemas.V2CatalogEntry(
        id=path.stem,
        name=title,
        category=category,
        fuels=fuels,
        roof_forms=roof_forms,
        chamber_count=chamber_count,
        target_cone=target_cone,
    )


@cache
def _list_v2_catalog_cached(
    folder_str: str,
    signature: tuple[tuple[str, int, int], ...],
) -> tuple[schemas.V2CatalogEntry, ...]:
    folder = Path(folder_str)
    raw_cache: dict[Path, Any] = {}
    out: list[schemas.V2CatalogEntry] = []
    for name, _, _ in signature:
        entry = _catalog_entry_from_path(folder / name, folder, raw_cache)
        if entry is not None:
            out.append(entry)
    return tuple(out)


def _list_v2_catalog(folder: Path) -> list[schemas.V2CatalogEntry]:
    if not folder.is_dir():
        return []
    paths = sorted(folder.glob("*.yaml"))
    signature = tuple((p.name, st.st_mtime_ns, st.st_size) for p in paths for st in (p.stat(),))
    return [
        entry.model_copy(deep=True)
        for entry in _list_v2_catalog_cached(str(folder.resolve()), signature)
    ]


def _get_v2_catalog_entry(folder: Path, item_id: str) -> schemas.V2CatalogDetail | None:
    if (
        not item_id
        or "/" in item_id
        or "\\" in item_id
        or ".." in item_id
        or "\x00" in item_id
        or not folder.is_dir()
    ):
        return None
    base = folder.resolve()
    candidate = (folder / f"{item_id}.yaml").resolve()
    if not candidate.is_relative_to(base) or candidate.parent != base or not candidate.is_file():
        return None
    source = candidate.read_text(encoding="utf-8")
    entry = _catalog_entry_from_path(candidate, folder, {}, source=source)
    if entry is None:
        return None
    return schemas.V2CatalogDetail(**entry.model_dump(), source=source)


def _target_cone_from_spec(spec: KilnSpec) -> str | None:
    targets = spec.firing.targets if spec.firing is not None else ()
    return next(
        (t.cone for t in targets if t.is_end and t.cone is not None),
        next((t.cone for t in targets if t.cone is not None), None),
    )


def _is_v2_input(body: schemas.DesignInput) -> bool:
    if body.document is not None:
        return body.document.get("schema") == 2
    assert body.source is not None
    try:
        raw = read_yaml(body.source)
    except (DesignFileError, yaml.YAMLError) as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=f"not valid YAML: {e}")]) from e
    return isinstance(raw, dict) and raw.get("schema") == 2


def _is_v3_input(body: schemas.DesignInput) -> bool:
    if body.document is not None:
        return body.document.get("schema") == 3
    assert body.source is not None
    try:
        raw = read_yaml(body.source)
    except (DesignFileError, yaml.YAMLError) as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=f"not valid YAML: {e}")]) from e
    return isinstance(raw, dict) and raw.get("schema") == 3


def _validate_v3_design(body: schemas.DesignInput) -> tuple[str, dict[str, Any], KilnSpec]:
    from kilndesigner.resolved import build as resolved_build
    from kilndesigner.resolved.to_spec import spec_from_resolved

    source = (
        body.source
        if body.source is not None
        else yaml.safe_dump(body.document, sort_keys=False, allow_unicode=True)
    )
    try:
        raw = read_yaml(source)
        if not isinstance(raw, dict):
            raise ValueError("schema: 3 design must be a YAML mapping")
        resolved_build.loads(source)
        spec = spec_from_resolved(source, is_yaml=True)
    except (DesignFileError, yaml.YAMLError) as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=f"not valid YAML: {e}")]) from e
    except (KeyError, ValueError) as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=str(e))]) from e
    return source, dict(raw), spec


def _parse_v2_input(body: schemas.DesignInput) -> Design2:
    """Parse and validate an ADR 0018 (design2) input from YAML or a JSON document."""
    d2 = _design2_dir()
    folder = d2 if d2.is_dir() else None
    if body.source is not None:
        return parse_design2(body.source, folder=folder)
    assert body.document is not None
    data = worked_in(body.document, folder)
    design = Design2.model_validate(data).read_from(folder)
    if folder is not None and link(body.document) is not None:
        design.owning(own_paths(body.document, data))
    return design


def _validate_v2_design(body: schemas.DesignInput) -> tuple[Design2, KilnSpec]:
    """Validate an ADR 0018 design input and resolve its ``KilnSpec``."""
    try:
        design = _parse_v2_input(body)
        spec = from_design(design)
    except yaml.YAMLError as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=f"not valid YAML: {e}")]) from e
    except ValidationError as e:
        problems = [schemas.Problem(loc=list(p["loc"]), msg=p["msg"]) for p in e.errors()]
        raise InvalidDesignError(problems) from e
    except ValueError as e:
        raise InvalidDesignError([schemas.Problem(loc=[], msg=str(e))]) from e
    return design, spec


def read_v2_design_with_choices(
    body: schemas.V2DesignInput, *, apply_resolve: bool = True
) -> tuple[KilnSpec, tuple[Any, ...]]:
    """Validate a ``schema: 2`` or ``schema: 3`` design and return ``(spec, resolved_choices)``."""
    if _is_v3_input(body):
        _, _, spec = _validate_v3_design(body)
        return spec, ()
    spec = _validate_v2_design(body)[1]
    if apply_resolve and body.resolve:
        res = resolve_spec(spec)
        return res.spec, res.choices
    return spec, ()


def read_v2_design(body: schemas.V2DesignInput, *, apply_resolve: bool = True) -> KilnSpec:
    """Validate a ``schema: 2`` or ``schema: 3`` design and resolve its ``KilnSpec``."""
    return read_v2_design_with_choices(body, apply_resolve=apply_resolve)[0]


def read_design(body: schemas.DesignInput) -> tuple[int, str, dict[str, Any], str, str]:
    """Validate a ``schema: 2`` or ``schema: 3`` design, returning
    ``(schema_version, name, document, source, build_key)``."""
    if _is_v3_input(body):
        source, raw, spec = _validate_v3_design(body)
        name = str(raw.get("name") or spec.name)
        return 3, name, raw, source, v2_build_key(source)
    if not _is_v2_input(body):
        raise InvalidDesignError(
            [
                schemas.Problem(
                    loc=["schema"],
                    msg="designs must use schema: 2 or schema: 3; schema 1 has been retired",
                )
            ]
        )
    design, _ = _validate_v2_design(body)
    document = design.model_dump(mode="json", by_alias=True, exclude_none=True, exclude_unset=True)
    source = body.source if body.source is not None else yaml.safe_dump(document, sort_keys=False)
    return 2, design.name, document, source, v2_build_key(source)


@router.get("/v2/examples")
async def list_v2_examples() -> list[schemas.V2ExampleSummary]:
    """List reference kiln IDs and names in ``examples/design2/``."""
    return await anyio.to_thread.run_sync(_list_v2_examples, _design2_dir())


@router.get("/v2/examples/{example_id}")
async def get_v2_example(example_id: str) -> schemas.V2ExampleDetail:
    """Return the YAML source of a reference kiln in ``examples/design2/``."""
    detail = await anyio.to_thread.run_sync(_get_v2_example, _design2_dir(), example_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such reference kiln")
    return detail


@router.get("/v2/templates")
async def list_v2_templates() -> list[schemas.V2ExampleSummary]:
    """List user-mode starter template IDs and names in ``examples/design2/``."""
    return await anyio.to_thread.run_sync(_list_v2_templates, _design2_dir())


@router.get("/v2/templates/{template_id}")
async def get_v2_template(template_id: str) -> schemas.V2ExampleDetail:
    """Return the YAML source of a user-mode starter template in ``examples/design2/``."""
    detail = await anyio.to_thread.run_sync(_get_v2_template, _design2_dir(), template_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such template")
    return detail


@router.get("/v2/catalog")
async def list_v2_catalog() -> list[schemas.V2CatalogEntry]:
    """List all ADR 0018 (design2) catalog entries across reference, template, and user kilns."""
    return await anyio.to_thread.run_sync(_list_v2_catalog, _design2_dir())


@router.get("/v2/catalog/{item_id}")
async def get_v2_catalog_entry(item_id: str) -> schemas.V2CatalogDetail:
    """Return metadata and YAML source for any design2 catalog item by its file stem."""
    detail = await anyio.to_thread.run_sync(_get_v2_catalog_entry, _design2_dir(), item_id)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such catalog design")
    return detail


@router.post("/v2/check")
async def check_v2_design(body: schemas.V2DesignInput) -> schemas.V2CheckResponse:
    """Validate an ADR 0018 (design2) design and return its resolved summary."""
    spec = await anyio.to_thread.run_sync(read_v2_design, body)
    return schemas.V2CheckResponse(
        id=spec.id,
        name=spec.name,
        mode=spec.mode,
        target_cone=_target_cone_from_spec(spec),
        chambers=[c.name for c in spec.chambers],
        roofs=[r.name for r in spec.roofs],
        fuels=[f.name for f in spec.fuels],
        missing=[schemas.V2MissingField(path=m.path, reason=m.reason) for m in spec.missing],
    )


@router.post("/v2/design")
async def design_v2(body: schemas.V2DesignRequest, request: Request) -> dict[str, Any]:
    """Validate an ADR 0018 (design2) design and run engine v2 statics and heat."""
    if body.run_firing:
        _check_compute_rate_limit(request)
    else:
        _check_analysis_rate_limit(request)

    def _run() -> dict[str, Any]:
        spec = read_v2_design(body, apply_resolve=False)
        try:
            if not body.run_firing and not body.resolve:
                report = design_spec(
                    spec,
                    run_firing=False,
                    firing_limit_s=body.firing_limit_s,
                )
                firing = None
            else:
                report, firing = design_spec_with_firing(
                    spec,
                    run_firing=body.run_firing,
                    firing_limit_s=body.firing_limit_s,
                    resolve=body.resolve,
                )
        except NotModelledError as e:
            raise InvalidDesignError([schemas.Problem(loc=[], msg=str(e))]) from e
        payload = report.to_dict()
        if firing is not None:
            summary, series = results.summarize_v2_firing_in_memory(firing)
            payload["firing_summary"] = summary.model_dump(mode="json")
            payload["firing_series"] = [pt.model_dump(mode="json") for pt in series]
        return payload

    return await anyio.to_thread.run_sync(_run)


@router.post("/v2/bom")
async def bom_v2(body: schemas.V2BomRequest) -> schemas.V2BomResponse:
    """Compute a pure-KilnSpec Bill of Materials and castable batch sheet."""

    def _run() -> schemas.V2BomResponse:
        spec = read_v2_design(body)
        bom = bom_from_spec(spec)
        payload = bom.to_dict()
        if body.include_cad:
            if body.source is not None and _is_v3_input(body):
                from kilndesigner.resolved.bom_bridge import exact_cad_bom_from_yaml

                overlay = exact_cad_bom_from_yaml(body.source, analytical_bom=bom)
            else:
                overlay = cad_bom_overlay_for_spec(spec.id, analytical_bom=bom)
            payload["exact_cad_bom"] = None if overlay is None else overlay.to_dict()
        return schemas.V2BomResponse.model_validate(payload)

    return await anyio.to_thread.run_sync(_run)


@router.post("/v2/checks")
async def checks_v2(body: schemas.V2DesignInput, request: Request) -> schemas.V2ChecksResponse:
    """Run principled Engine v2 engineering checks layered atop a verified V2Report."""
    _check_analysis_rate_limit(request)

    def _run() -> schemas.V2ChecksResponse:
        spec = read_v2_design(body)
        report = design_spec(spec)
        findings = checks_from_report(spec, report)
        sheets = [V2CheckSheet.model_validate(s) for s in check_sheets_from_report(spec, report)]
        return schemas.V2ChecksResponse(
            id=spec.id,
            name=spec.name,
            findings=[schemas.V2CheckFinding.model_validate(f.to_dict()) for f in findings],
            sheets=sheets,
        )

    return await anyio.to_thread.run_sync(_run)


@router.post(
    "/v2/plan/svg",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
async def plan_svg_v2(body: schemas.V2DxfRequest) -> Response:
    """Render a self-contained dimensioned SVG blueprint sheet from KilnSpec."""

    def _run() -> str:
        spec, choices = read_v2_design_with_choices(body)
        return build_plan_svg(spec, choices=choices, units=body.units)

    svg = await anyio.to_thread.run_sync(_run)
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Content-Security-Policy": SANDBOX_DOC_CSP},
    )


@router.post("/v2/plan/html", response_class=HTMLResponse)
async def plan_html_v2(body: schemas.V2DxfRequest, request: Request) -> HTMLResponse:
    """Render a standalone printable HTML engineering build packet from KilnSpec."""
    _check_analysis_rate_limit(request)

    def _run() -> str:
        spec, choices = read_v2_design_with_choices(body)
        report = design_spec(spec)
        hardware = hardware_from_spec(spec, report=report)
        return build_plan_html(
            spec, report=report, hardware=hardware, choices=choices, units=body.units
        )

    return HTMLResponse(
        content=await anyio.to_thread.run_sync(_run),
        headers={"Content-Security-Policy": SANDBOX_DOC_CSP},
    )


@router.post("/v2/hardware")
async def hardware_v2(body: schemas.V2HardwareRequest) -> schemas.V2HardwareResponse:
    """Compute structural steel restraint, electric supply, and gas tank sizing."""

    def _run() -> schemas.V2HardwareResponse:
        spec = read_v2_design(body)
        hw = hardware_from_spec(
            spec,
            ambient_temp_f=body.ambient_temp_f,
            voltage_v=body.voltage_v,
            phases=body.phases,
        )
        return schemas.V2HardwareResponse.model_validate(hw.to_dict())

    return await anyio.to_thread.run_sync(_run)


@router.post(
    "/v2/plan/dxf",
    response_class=Response,
    responses={200: {"content": {"application/dxf": {}}}},
)
async def plan_dxf_v2(body: schemas.V2DxfRequest) -> Response:
    """Render a pure-Python AutoCAD R12 ASCII DXF blueprint from KilnSpec."""

    def _run() -> tuple[str, str]:
        spec, choices = read_v2_design_with_choices(body)
        return spec.id, build_plan_dxf(spec, units=body.units, choices=choices)

    spec_id, dxf = await anyio.to_thread.run_sync(_run)
    safe_id = _ascii_filename_slug(spec_id)
    return Response(
        content=dxf,
        media_type="application/dxf",
        headers={"Content-Disposition": f'attachment; filename="{safe_id}-blueprint.dxf"'},
    )


@router.post("/v2/builder/extract")
async def builder_extract_v2(body: schemas.V2DesignInput) -> schemas.V2BuilderDraft:
    """Extract a structured form-builder draft from a schema-2 YAML/JSON design."""

    def _run() -> schemas.V2BuilderDraft:
        spec = read_v2_design(body)
        draft = draft_from_spec(spec)
        return schemas.V2BuilderDraft.model_validate(draft.to_dict())

    return await anyio.to_thread.run_sync(_run)


def _to_builder_layers(layers: list[schemas.V2BuilderWallLayer]) -> tuple[BuilderWallLayer, ...]:
    return tuple(
        BuilderWallLayer(
            material=la.material,
            thickness_m=la.thickness_m,
            role=la.role,
            library=la.library,
            mix=la.mix,
            construction=la.construction,
        )
        for la in layers
    )


def _to_builder_mixes(mixes: dict[str, schemas.V2BuilderMix]) -> dict[str, BuilderMix]:
    return {
        mid: BuilderMix(
            name=mix.name,
            ingredients=tuple(
                BuilderMixIngredient(
                    ingredient=ing.ingredient,
                    mass_kg=ing.mass_kg,
                    density_kg_m3=ing.density_kg_m3,
                    price_usd_per_kg=ing.price_usd_per_kg,
                )
                for ing in mix.ingredients
            ),
            water_kg=mix.water_kg,
            foam_pct=mix.foam_pct,
            measured_fired_density_kg_m3=mix.measured_fired_density_kg_m3,
            measured_shrinkage_pct=mix.measured_shrinkage_pct,
            measured_fired_to_c=mix.measured_fired_to_c,
        )
        for mid, mix in mixes.items()
    }


@router.post("/v2/builder/render")
async def builder_render_v2(body: schemas.V2BuilderDraft) -> schemas.V2BuilderRenderResponse:
    """Render a structured form-builder draft into valid schema-2 YAML source."""
    draft = BuilderDraft(
        id=body.id,
        name=body.name,
        preset=body.preset,
        shape=body.shape,
        mode=body.mode,
        units=body.units,
        length_unit=body.length_unit,
        notes=body.notes,
        follows=body.follows,
        length_m=body.length_m,
        width_m=body.width_m,
        diameter_m=body.diameter_m,
        sides=body.sides,
        height_m=body.height_m,
        roof_form=body.roof_form,
        roof_profile=body.roof_profile,
        roof_spans=body.roof_spans,
        arch_rise_m=body.arch_rise_m,
        crown_height_m=body.crown_height_m,
        is_car_kiln=body.is_car_kiln,
        wall_layers=_to_builder_layers(body.wall_layers),
        crown_layers=_to_builder_layers(body.crown_layers),
        floor_layers=_to_builder_layers(body.floor_layers),
        mixes=_to_builder_mixes(body.mixes),
        heating_kind=body.heating_kind,
        fuel_kind=body.fuel_kind,
        burner_type=body.burner_type,
        burner_model=body.burner_model,
        burner_count=body.burner_count,
        burner_rating_w=body.burner_rating_w,
        burner_pressure_pa=body.burner_pressure_pa,
        element_alloy=body.element_alloy,
        element_power_w=body.element_power_w,
        element_voltage_v=body.element_voltage_v,
        element_current_a=body.element_current_a,
        element_breaker_a=body.element_breaker_a,
        element_count=body.element_count,
        element_faces=tuple(body.element_faces),
        chimney_height_m=body.chimney_height_m,
        chimney_width_m=body.chimney_width_m,
        chimney_depth_m=body.chimney_depth_m,
        chimney_diameter_m=body.chimney_diameter_m,
        chimney_shape=body.chimney_shape,
        flue_width_m=body.flue_width_m,
        flue_height_m=body.flue_height_m,
        flue_area_m2=body.flue_area_m2,
        draft_kind=body.draft_kind,
        target_cone=body.target_cone,
        target_temp_c=body.target_temp_c,
        target_rate_c_per_hr=body.target_rate_c_per_hr,
        firing_time_hr=body.firing_time_hr,
        atmosphere=body.atmosphere,
        restraint_by=body.restraint_by,
        shell_finish=body.shell_finish,
        ambient_temp_c=body.ambient_temp_c,
        elevation_m=body.elevation_m,
        door_width_m=body.door_width_m,
        door_height_m=body.door_height_m,
        bag_wall_height_m=body.bag_wall_height_m,
        bag_wall_thickness_m=body.bag_wall_thickness_m,
        firebox_width_m=body.firebox_width_m,
        firebox_length_m=body.firebox_length_m,
    )
    source = await anyio.to_thread.run_sync(yaml_from_draft, draft)
    return schemas.V2BuilderRenderResponse(source=source)


@router.post("/v2/bricks")
async def bricks_v2(body: schemas.V2DesignInput) -> schemas.V2BrickScheduleResponse:
    """Compute arch/ring brick taper schedules, course layouts, and BNZ mortar estimates."""

    def _run() -> schemas.V2BrickScheduleResponse:
        spec = read_v2_design(body)
        sched = bricks_from_spec(spec)
        return schemas.V2BrickScheduleResponse.model_validate(sched.to_dict())

    return await anyio.to_thread.run_sync(_run)


@router.get("/v2/schedules/presets")
async def list_v2_schedule_presets() -> list[schemas.V2SchedulePreset]:
    """List standard ceramic firing schedule presets."""
    presets = preset_schedules()
    return [
        schemas.V2SchedulePreset(
            id=pid,
            name=pid.replace("_", " ").title(),
            segments=[schemas.V2ScheduleSegment.model_validate(s.to_dict()) for s in segs],
        )
        for pid, segs in presets.items()
    ]


@router.post("/v2/schedule")
async def schedule_v2(body: schemas.V2ScheduleRequest) -> schemas.V2ScheduleResponse:
    """Evaluate a custom or preset firing schedule and optional KilnSpec furniture layout."""

    def _run() -> schemas.V2ScheduleResponse:
        presets = preset_schedules()
        preset_key = body.preset or "glaze_cone_10_reduction"
        if body.segments is not None and len(body.segments) > 0:
            segs = tuple(
                ScheduleSegment(
                    label=s.label,
                    target_temp_c=s.target_temp_c,
                    rate_c_per_hr=s.rate_c_per_hr,
                    duration_hr=s.duration_hr,
                    hold_hr=s.hold_hr,
                    segment_type=s.segment_type,
                )
                for s in body.segments
            )
            sched_name = body.name or "Custom Schedule"
        elif preset_key in presets:
            segs = presets[preset_key]
            sched_name = body.name or preset_key.replace("_", " ").title()
        else:
            raise InvalidDesignError(
                [
                    schemas.Problem(
                        loc=["preset"], msg=f"unknown firing schedule preset {preset_key!r}"
                    )
                ]
            )

        try:
            sched = evaluate_schedule(segs, name=sched_name, ambient_c=body.ambient_c)
            furn_out: schemas.V2FurnitureLayout | None = None
            if body.source is not None or body.document is not None:
                spec = read_v2_design(
                    schemas.V2DesignInput(
                        source=body.source, document=body.document, resolve=body.resolve
                    )
                )
                furn = furniture_from_spec(
                    spec,
                    shelf_clearance_m=body.shelf_clearance_m,
                    ware_density_kg_m3=body.ware_density_kg_m3,
                )
                furn_out = schemas.V2FurnitureLayout.model_validate(furn.to_dict())
        except ValueError as e:
            raise InvalidDesignError([schemas.Problem(loc=[], msg=str(e))]) from e

        return schemas.V2ScheduleResponse(
            schedule=schemas.V2FiringSchedule.model_validate(sched.to_dict()),
            furniture=furn_out,
        )

    return await anyio.to_thread.run_sync(_run)


@router.post("/v2/engineering")
async def engineering_v2(
    body: schemas.V2EngineeringRequest, request: Request
) -> schemas.V2EngineeringResponse:
    """Compute foundation slab, door header, hybrid firing, and ADR 0013 check sheets."""
    _check_analysis_rate_limit(request)

    def _run() -> schemas.V2EngineeringResponse:
        spec = read_v2_design(body)
        geom = envelope_from_spec(spec)
        rep = design_spec(spec)
        found = foundation_from_spec(spec, preview=geom, report=rep, moisture_pct=body.moisture_pct)
        doors = door_headers_from_spec(spec, preview=geom)
        hyb = hybrid_from_spec(spec, handover_temp_c=body.handover_temp_c, report=rep)
        sheets = [
            V2CheckSheet.model_validate(s)
            for s in check_sheets_from_report(
                spec,
                rep,
                preview=geom,
                foundation=found,
                door_headers=doors,
                hybrid=hyb,
            )
        ]
        return schemas.V2EngineeringResponse(
            id=spec.id,
            name=spec.name,
            foundation=schemas.V2FoundationAnalysis.model_validate(found.to_dict()),
            door_headers=schemas.V2DoorHeaderAnalysis.model_validate(doors.to_dict()),
            hybrid=None
            if hyb is None
            else schemas.V2HybridFiringAnalysis.model_validate(hyb.to_dict()),
            check_sheets=sheets,
        )

    return await anyio.to_thread.run_sync(_run)


def _reference_facts_response(kiln_id: str) -> schemas.V2ReferenceFactsResponse:
    entry = kiln_entry(kiln_id)
    resolved_cad_ids = sorted(
        cad_id for cad_id, d2_id in RESOLVED_TO_DESIGN2.items() if d2_id == kiln_id
    )
    if entry is None:
        mapped_id = RESOLVED_TO_DESIGN2.get(kiln_id)
        if mapped_id is not None:
            entry = kiln_entry(mapped_id)
            if kiln_id not in resolved_cad_ids:
                resolved_cad_ids = sorted({*resolved_cad_ids, kiln_id})
        if entry is None:
            spec_path = safe_sibling_yaml(_design2_dir(), kiln_id)
            if spec_path is None and kiln_id not in RESOLVED_TO_DESIGN2:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "no such reference kiln")
            return schemas.V2ReferenceFactsResponse(
                id=kiln_id,
                citation=kiln_id,
                facts={},
                resolved_cad_ids=resolved_cad_ids,
            )
    citation = str(entry.get("book") or entry.get("reference") or kiln_id)
    facts: dict[str, schemas.V2ReferenceFact] = {}
    for group in (
        "chamber",
        "lining",
        "heat",
        "flow",
        "structure",
        "service",
        "statics",
        "geometry",
        "general",
    ):
        raw_items = entry.get(group)
        if not isinstance(raw_items, list):
            continue
        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                continue
            what = str(item.get("what") or f"item_{idx}")
            key = f"{group}.{what}"
            if key in facts:
                key = f"{group}.{what}_{idx}"
            val = item.get("value")
            low: float | None = None
            high: float | None = None
            if (
                isinstance(val, list)
                and len(val) == 2
                and all(isinstance(x, int | float) and not isinstance(x, bool) for x in val)
            ):
                low, high = float(val[0]), float(val[1])
            elif isinstance(val, int | float) and not isinstance(val, bool):
                low = high = float(val)
            notes = [
                str(item[k])
                for k in ("page", "firing", "printed", "note")
                if item.get(k) is not None and str(item.get(k)).strip()
            ]
            facts[key] = schemas.V2ReferenceFact(
                value=val,
                unit=None if item.get("unit") is None else str(item.get("unit")),
                low=low,
                high=high,
                basis=None if item.get("status") is None else str(item.get("status")),
                note=" | ".join(notes) if notes else None,
            )
    resolved_cad_ids = sorted(
        cad_id for cad_id, d2_id in RESOLVED_TO_DESIGN2.items() if d2_id == kiln_id
    )
    return schemas.V2ReferenceFactsResponse(
        id=kiln_id,
        citation=citation,
        facts=facts,
        resolved_cad_ids=resolved_cad_ids,
    )


@router.get("/v2/reference/{kiln_id}")
async def get_v2_reference_facts(kiln_id: str) -> schemas.V2ReferenceFactsResponse:
    """Return citation, printed facts, and linked schema-3 CAD IDs for a reference kiln."""
    return await anyio.to_thread.run_sync(_reference_facts_response, kiln_id)


@router.post("/v2/synthesize")
async def synthesize_v2(
    body: schemas.V2SynthesizeRequest, request: Request
) -> schemas.V2SynthesizeResponse:
    """Synthesize a buildable schema-2 kiln from an engineering brief and reference precedents."""
    _check_compute_rate_limit(request)

    def _run() -> schemas.V2SynthesizeResponse:
        brief = KilnDesignBrief(
            ware_volume_l=body.ware_volume_l,
            target_cone=body.target_cone,
            fuel_kind=body.fuel_kind,
            draft_kind=body.draft_kind,
            atmosphere=body.atmosphere,
            max_outer_width_m=body.max_outer_width_m,
            target_firing_hours=body.target_firing_hours,
            roof_preference=body.roof_preference,
            name=body.name,
        )
        synthesized = synthesize_kiln(brief, run_firing=body.run_firing)
        return schemas.V2SynthesizeResponse.model_validate(synthesized.to_dict())

    return await anyio.to_thread.run_sync(_run)


@router.post("/v2/synthesize/resolved")
async def post_v2_synthesize_resolved(
    body: schemas.V2SynthesizeRequest,
    request: Request,
    tolerance_mm: Annotated[float, Query(ge=2.0, le=20.0)] = 4.0,
) -> schemas.V2SynthesizeResolvedResponse:
    """Synthesize a ``schema: 3`` OpenCascade brick-by-brick CAD kiln directly from a brief."""
    _check_compute_rate_limit(request)

    def _run() -> schemas.V2SynthesizeResolvedResponse:
        from kilndesigner.resolved.synthesize import synthesize_resolved

        brief = KilnDesignBrief(
            ware_volume_l=body.ware_volume_l,
            target_cone=body.target_cone,
            fuel_kind=body.fuel_kind,
            draft_kind=body.draft_kind,
            atmosphere=body.atmosphere,
            max_outer_width_m=body.max_outer_width_m,
            target_firing_hours=body.target_firing_hours,
            roof_preference=body.roof_preference,
            name=body.name,
        )
        synthesized = synthesize_resolved(brief, tolerance_mm=tolerance_mm)
        return schemas.V2SynthesizeResolvedResponse.model_validate(synthesized.to_dict())

    return await anyio.to_thread.run_sync(_run)


@router.post("/v2/resolved-cad")
async def post_v2_resolved_cad(
    body: schemas.V2ResolvedCadRequest,
    request: Request,
) -> schemas.V2ResolvedCadResponse:
    """Build a ``schema: 3`` OpenCascade CAD model from ``schema: 3`` or ``schema: 2`` YAML."""
    _check_compute_rate_limit(request)

    def _run() -> schemas.V2ResolvedCadResponse:
        from kilndesigner.resolved.from_spec import (
            resolved_cad_from_source,
            resolved_cad_from_spec,
        )

        try:
            if body.source is not None:
                raw_doc = read_yaml(body.source)
                if isinstance(raw_doc, dict) and raw_doc.get("schema") == 3:
                    payload = resolved_cad_from_source(body.source, tolerance_mm=body.tolerance_mm)
                    return schemas.V2ResolvedCadResponse.model_validate(payload)
            spec = read_v2_design(body)
            built = resolved_cad_from_spec(spec, tolerance_mm=body.tolerance_mm)
            return schemas.V2ResolvedCadResponse.model_validate(built.to_dict())
        except (
            DesignFileError,
            yaml.YAMLError,
            ValidationError,
            ValueError,
            KeyError,
            TypeError,
            NotModelledError,
        ) as exc:
            raise InvalidDesignError([schemas.Problem(loc=[], msg=str(exc))]) from exc

    sem: anyio.Semaphore | None = getattr(request.app.state, "resolved_cad_sem", None)
    if sem is None:
        sem = anyio.Semaphore(1)
        request.app.state.resolved_cad_sem = sem
    async with sem:
        if await request.is_disconnected():
            raise HTTPException(status_code=499, detail="Client disconnected")
        return await anyio.to_thread.run_sync(_run)


@router.post("/v2/firing-log/compare")
async def compare_v2_firing_log(
    body: schemas.V2FiringLogCompareRequest,
    request: Request,
) -> schemas.V2FiringLogComparisonResponse:
    """Compare a measured controller firing log against Engine v2 and optionally calibrate."""
    if body.calibrate:
        _check_compute_rate_limit(request)
    else:
        _check_analysis_rate_limit(request)

    def _run() -> schemas.V2FiringLogComparisonResponse:
        from kilndesigner.v2.firing_logs import (
            compare_and_calibrate_firing_log,
            parse_firing_log,
        )

        spec = read_v2_design(body)
        try:
            parsed = parse_firing_log(body.log_text, format_hint=body.format_hint)
            comp = compare_and_calibrate_firing_log(spec, parsed, calibrate=body.calibrate)
        except (NotModelledError, ValueError) as exc:
            raise InvalidDesignError([schemas.Problem(loc=[], msg=str(exc))]) from exc
        return schemas.V2FiringLogComparisonResponse.model_validate(comp.to_dict())

    return await anyio.to_thread.run_sync(_run)


@router.get("/v2/resolved")
async def list_v2_resolved(response: Response) -> list[schemas.V2ResolvedSummary]:
    """List all ``schema: 3`` OpenCascade brick-by-brick CAD models."""
    items = await anyio.to_thread.run_sync(list_resolved_models, _resolved_dir())
    response.headers["Cache-Control"] = "public, max-age=300"
    return [schemas.V2ResolvedSummary.model_validate(it) for it in items]


_CANONICAL_MESH_TOLERANCES: tuple[float, ...] = (2.0, 4.0, 8.0)


@router.get("/v2/resolved/{model_id}")
async def get_v2_resolved_detail(
    model_id: str, response: Response
) -> schemas.V2ResolvedDetailResponse:
    """Return values ledger, B-rep solid part counts, and checks for one resolved CAD kiln."""

    def _run() -> schemas.V2ResolvedDetailResponse:
        try:
            detail = resolved_detail(model_id, resolved_dir=_resolved_dir())
        except FileNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such resolved model") from None
        return schemas.V2ResolvedDetailResponse.model_validate(detail)

    result = await anyio.to_thread.run_sync(_run)
    response.headers["Cache-Control"] = "public, max-age=300"
    return result


@router.get("/v2/resolved/{model_id}/mesh")
async def get_v2_resolved_mesh(
    model_id: str,
    response: Response,
    tolerance_mm: Annotated[float, Query(ge=2.0, le=20.0)] = 4.0,
) -> schemas.V2ResolvedMeshResponse:
    """Return tessellated OpenCascade B-rep triangles in SI meters for 3D WebGL/SVG viewing."""
    snapped_tol = min(_CANONICAL_MESH_TOLERANCES, key=lambda c: abs(c - tolerance_mm))

    def _run() -> schemas.V2ResolvedMeshResponse:
        try:
            payload = resolved_mesh_3d(
                model_id, tolerance_mm=snapped_tol, resolved_dir=_resolved_dir()
            )
        except FileNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such resolved model") from None
        return schemas.V2ResolvedMeshResponse.model_validate(payload)

    result = await anyio.to_thread.run_sync(_run)
    response.headers["Cache-Control"] = "public, max-age=300"
    return result


@router.get(
    "/v2/resolved/{model_id}/sheet.svg",
    response_class=Response,
    responses={200: {"content": {"image/svg+xml": {}}}},
)
async def get_v2_resolved_sheet_svg(model_id: str) -> Response:
    """Render the orthographic OpenCascade architectural cut-sheet as SVG."""

    def _run() -> str:
        try:
            return resolved_sheet_svg(model_id, resolved_dir=_resolved_dir())
        except FileNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such resolved model") from None

    svg = await anyio.to_thread.run_sync(_run)
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={
            "Cache-Control": "public, max-age=300",
            "Content-Security-Policy": SANDBOX_DOC_CSP,
        },
    )


@router.get(
    "/v2/resolved/{model_id}/bom",
    response_model=schemas.V2ResolvedBomResponse,
)
async def get_v2_resolved_bom(model_id: str, response: Response) -> schemas.V2ResolvedBomResponse:
    """Return the exact OpenCascade solid BOM (grouped by category and material)."""
    try:
        data = await anyio.to_thread.run_sync(
            lambda: resolved_bom(model_id, resolved_dir=_resolved_dir())
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="no such resolved model"
        ) from None
    response.headers["Cache-Control"] = "public, max-age=300"
    return schemas.V2ResolvedBomResponse.model_validate(data)


@router.get(
    "/v2/resolved/{model_id}/plan.dxf",
    response_class=Response,
    responses={200: {"content": {"application/dxf": {}}}},
)
async def get_v2_resolved_plan_dxf(
    model_id: str,
    units: Annotated[Literal["imperial", "metric"], Query()] = "imperial",
) -> Response:
    """Export an AutoCAD R12 DXF sheet projected from the ``schema: 3`` OpenCascade B-Rep."""
    try:
        dxf_text = await anyio.to_thread.run_sync(
            lambda: resolved_dxf(model_id, units=units, resolved_dir=_resolved_dir())
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="no such resolved model"
        ) from None
    safe_id = _ascii_filename_slug(model_id)
    return Response(
        content=dxf_text,
        media_type="application/dxf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_id}-resolved.dxf"',
            "Cache-Control": "public, max-age=300",
        },
    )


def is_https_request(request: Request, trust_proxy_hops: int = 0) -> bool:
    if request.url.scheme == "https":
        return True
    if trust_proxy_hops > 0:
        raw_xfp = request.headers.get("x-forwarded-proto", "")
        hops = [h.strip().lower() for h in raw_xfp.split(",") if h.strip()]
        if hops:
            return hops[-min(len(hops), trust_proxy_hops)] == "https"
    return False


def _is_https(request: Request) -> bool:
    app_settings: Settings | None = getattr(request.app.state, "settings", None)
    trust_hops = app_settings.trust_proxy_hops if app_settings is not None else 0
    return is_https_request(request, trust_hops)


def _client_ip(request: Request, trust_proxy_hops: int = 0) -> str:
    if trust_proxy_hops > 0:
        raw_xff = request.headers.get("x-forwarded-for", "")
        hops = [h.strip() for h in raw_xff.split(",") if h.strip()]
        if hops:
            return hops[-min(len(hops), trust_proxy_hops)]
    return request.client.host if request.client else "unknown"


def _check_auth_rate_limit(request: Request) -> None:
    limiter: auth.AuthRateLimiter | None = getattr(request.app.state, "auth_limiter", None)
    app_settings: Settings | None = getattr(request.app.state, "settings", None)
    trust_hops = app_settings.trust_proxy_hops if app_settings is not None else 0
    if limiter is not None and not limiter.allow(_client_ip(request, trust_hops)):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many authentication attempts; try again in a minute",
        )


def _check_compute_rate_limit(request: Request) -> None:
    limiter: auth.AuthRateLimiter | None = getattr(request.app.state, "compute_limiter", None)
    app_settings: Settings | None = getattr(request.app.state, "settings", None)
    trust_hops = app_settings.trust_proxy_hops if app_settings is not None else 0
    if limiter is not None and not limiter.allow(_client_ip(request, trust_hops)):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many compute requests; try again in a minute",
        )


def _check_analysis_rate_limit(request: Request) -> None:
    limiter: auth.AuthRateLimiter | None = getattr(request.app.state, "analysis_limiter", None)
    app_settings: Settings | None = getattr(request.app.state, "settings", None)
    trust_hops = app_settings.trust_proxy_hops if app_settings is not None else 0
    if limiter is not None and not limiter.allow(_client_ip(request, trust_hops)):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "too many analysis requests; try again in a minute",
        )


def _set_session_cookie(
    response: Response, request: Request, settings: Settings, token: str
) -> None:
    response.set_cookie(
        key=auth.SESSION_COOKIE,
        value=token,
        max_age=settings.session_ttl_days * 86400,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )


def _clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=auth.SESSION_COOKIE,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
        path="/",
    )


async def _issue_session(s: AsyncSession, settings: Settings, user: db.AppUser) -> str:
    await s.execute(delete(db.UserSession).where(db.UserSession.expires_at <= datetime.now(UTC)))
    token = auth.new_session_token()
    s.add(
        db.UserSession(
            user_id=user.id,
            token_hash=auth.hash_session_token(token),
            expires_at=auth.session_expiry(settings.session_ttl_days),
        )
    )
    await s.commit()
    return token


def _session_payload(user: db.AppUser | None, settings: Settings) -> schemas.AuthSessionResponse:
    return schemas.AuthSessionResponse(
        user=None if user is None else schemas.UserOut.model_validate(user),
        auth_required=settings.auth_required,
        site_label=settings.site_label,
    )


@router.get("/auth/session")
async def auth_session(
    request: Request, response: Response, actor: OptionalActor, settings: AppSettings
) -> schemas.AuthSessionResponse:
    """Return the signed-in user (if any) and deployment flags."""
    response.headers["Cache-Control"] = "no-store"
    if actor is None and request.cookies.get(auth.SESSION_COOKIE):
        _check_auth_rate_limit(request)
        _clear_session_cookie(response, request)
    return _session_payload(actor, settings)


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
async def auth_signup(
    body: schemas.SignUpInput,
    request: Request,
    response: Response,
    s: Session,
    settings: AppSettings,
) -> schemas.AuthSessionResponse:
    """Create a user account and start an HttpOnly session."""
    _check_auth_rate_limit(request)
    try:
        email = auth.normalize_email(body.email)
        password = auth.validate_password(body.password)
        display_name = auth.normalize_display_name(body.display_name, email)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    existing = await s.scalar(select(db.AppUser.id).where(db.AppUser.email == email))
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "an account with this email already exists")

    user = db.AppUser(
        email=email,
        display_name=display_name,
        password_hash=auth.hash_password(password),
    )
    s.add(user)
    try:
        await s.flush()
    except IntegrityError as exc:
        await s.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "an account with this email already exists"
        ) from exc

    token = await _issue_session(s, settings, user)
    await s.refresh(user)
    _set_session_cookie(response, request, settings, token)
    return _session_payload(user, settings)


@router.post("/auth/signin")
async def auth_signin(
    body: schemas.SignInInput,
    request: Request,
    response: Response,
    s: Session,
    settings: AppSettings,
) -> schemas.AuthSessionResponse:
    """Authenticate by email and password and start an HttpOnly session."""
    _check_auth_rate_limit(request)
    try:
        email = auth.normalize_email(body.email)
    except ValueError:
        auth.verify_password(body.password, auth.DUMMY_PASSWORD_HASH)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid email or password") from None

    user = await s.scalar(select(db.AppUser).where(db.AppUser.email == email))
    candidate_hash = user.password_hash if user is not None else auth.DUMMY_PASSWORD_HASH
    if not auth.verify_password(body.password, candidate_hash) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid email or password")

    token = await _issue_session(s, settings, user)
    _set_session_cookie(response, request, settings, token)
    return _session_payload(user, settings)


@router.post("/auth/signout")
async def auth_signout(
    request: Request, response: Response, s: Session, settings: AppSettings
) -> schemas.AuthSessionResponse:
    """Revoke the current session token (if any) and clear the session cookie."""
    token = request.cookies.get(auth.SESSION_COOKIE)
    if token:
        await s.execute(
            delete(db.UserSession).where(
                db.UserSession.token_hash == auth.hash_session_token(token)
            )
        )
        await s.commit()
    _clear_session_cookie(response, request)
    return _session_payload(None, settings)


@router.post("/auth/password")
async def auth_change_password(
    body: schemas.ChangePasswordInput,
    request: Request,
    response: Response,
    s: Session,
    actor: OptionalActor,
    settings: AppSettings,
) -> schemas.AuthSessionResponse:
    """Change the signed-in user's password and revoke all prior sessions."""
    _check_auth_rate_limit(request)
    if actor is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign in required")
    if not auth.verify_password(body.current_password, actor.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "current password is incorrect")
    try:
        new_pw = auth.validate_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    actor.password_hash = auth.hash_password(new_pw)
    await s.execute(delete(db.UserSession).where(db.UserSession.user_id == actor.id))
    token = await _issue_session(s, settings, actor)
    _set_session_cookie(response, request, settings, token)
    return _session_payload(actor, settings)


@router.delete("/auth/account")
async def auth_delete_account(
    body: schemas.DeleteAccountInput,
    request: Request,
    response: Response,
    s: Session,
    actor: OptionalActor,
    settings: AppSettings,
) -> schemas.AuthSessionResponse:
    """Delete the signed-in account, all owned designs/versions, and all sessions."""
    _check_auth_rate_limit(request)
    if actor is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign in required")
    if not auth.verify_password(body.password, actor.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid password")
    # Design.owner_id uses ondelete="SET NULL", so delete owned designs explicitly before user.
    owned_design_ids = select(db.Design.id).where(db.Design.owner_id == actor.id)
    candidate_keys = set(
        (
            await s.scalars(
                select(db.DesignVersion.build_key).where(
                    db.DesignVersion.design_id.in_(owned_design_ids),
                    db.DesignVersion.build_key.is_not(None),
                )
            )
        ).all()
    )
    await s.execute(delete(db.Design).where(db.Design.owner_id == actor.id))
    await s.flush()
    orphaned = await _find_orphaned_build_keys(s, candidate_keys)
    await s.delete(actor)
    await s.commit()
    _delete_artifact_dirs(settings.data_dir, orphaned)
    _clear_session_cookie(response, request)
    return _session_payload(None, settings)
