"""The build and simulation tasks, run by the worker (or inline in the API process).

A build is keyed by the design's v2 build key, so it is idempotent: building the same design
twice returns the first build's files (ADR 0008).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import anyio.to_thread
import yaml
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kilndesigner import results
from kilndesigner.design2 import parse as parse_design2
from kilndesigner.v2 import (
    KilnSpec,
    NotModelledError,
    design_spec,
    design_spec_with_firing,
    from_design,
    v2_build_key,
)
from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR
from kilndesigner_api.db import Build, BuildStatus, DesignVersion, Simulation, now


def _design2_dir() -> Path:
    configured = os.environ.get("KILNDESIGNER_EXAMPLES")
    if not configured:
        return DEFAULT_DESIGN2_DIR
    base = Path(configured)
    archived = base / "archive" / "design2"
    return archived if archived.is_dir() else base / "design2"


def _spec_from_saved_source(source: str) -> KilnSpec:
    raw = yaml.safe_load(source)
    if isinstance(raw, dict) and raw.get("schema") == 3:
        from kilndesigner.resolved.to_spec import spec_from_resolved

        return spec_from_resolved(source, is_yaml=True)
    d2 = _design2_dir()
    design = parse_design2(source, folder=d2 if d2.is_dir() else None)
    return from_design(design)


@contextmanager
def _atomic_dir(target: Path) -> Generator[Path]:
    """Write into a sibling scratch folder and atomically replace ``target`` on exit."""
    target.parent.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(dir=target.parent, prefix=".tmp-"))
    try:
        yield scratch
        if target.exists():
            shutil.rmtree(target)
        scratch.rename(target)
    except BaseException:
        shutil.rmtree(scratch, ignore_errors=True)
        raise


def build_dir(data_dir: Path, key: str) -> Path:
    return data_dir / "builds" / key


async def refresh_build_keys(sessions: async_sessionmaker[AsyncSession]) -> int:
    """Re-key every saved schema 2 version for the engine running now, so that after an engine
    change a design is built afresh rather than shown with its old results. Returns how many
    changed."""
    changed = 0
    async with sessions() as session:
        rows = (
            await session.execute(
                select(DesignVersion.id, DesignVersion.source, DesignVersion.build_key).where(
                    DesignVersion.schema_version.in_((2, 3))
                )
            )
        ).all()
        for vid, source, build_key in rows:
            key = v2_build_key(source)
            if key != build_key:
                await session.execute(
                    update(DesignVersion).where(DesignVersion.id == vid).values(build_key=key)
                )
                changed += 1
        if changed:
            await session.commit()
    return changed


async def recover_orphaned_inline_jobs(sessions: async_sessionmaker[AsyncSession]) -> int:
    """Mark any queued/running Build or Simulation rows orphaned by an inline restart as failed."""
    message = "interrupted by server restart; retry"
    finished = now()
    stuck = (BuildStatus.queued, BuildStatus.running)
    recovered = 0
    async with sessions() as session:
        build_res = await session.execute(
            update(Build)
            .where(Build.status.in_(stuck))
            .values(status=BuildStatus.failed, error=message, finished_at=finished)
        )
        sim_res = await session.execute(
            update(Simulation)
            .where(Simulation.status.in_(stuck))
            .values(status=BuildStatus.failed, error=message, finished_at=finished)
        )
        recovered = int(getattr(build_res, "rowcount", 0) or 0) + int(
            getattr(sim_res, "rowcount", 0) or 0
        )
        if recovered:
            await session.commit()
    return recovered


def _build_v2_files(source: str, target: Path) -> tuple[list[str], list[str]]:
    """Build a schema 2 or schema 3 design into a temporary folder, then move it into place."""
    report = design_spec(_spec_from_saved_source(source))
    with _atomic_dir(target) as scratch:
        (scratch / "v2-report.json").write_text(
            json.dumps(report.to_dict(), indent=2), encoding="utf-8"
        )
    return ["v2-report.json"], []


def simulation_dir(data_dir: Path, key: str) -> Path:
    return data_dir / "simulations" / key


def _simulate_v2_files(source: str, target: Path) -> dict[str, object]:
    """Simulate a schema 2 or schema 3 design into a temporary folder, then move it into place."""
    report, firing = design_spec_with_firing(_spec_from_saved_source(source), run_firing=True)
    if firing is None:
        reason = next(
            (m.reason for m in report.missing if m.path == "heat.firing"),
            "v2 firing is not modelled for this design",
        )
        raise NotModelledError(reason)
    with _atomic_dir(target) as scratch:
        (scratch / "v2-report.json").write_text(
            json.dumps(report.to_dict(), indent=2), encoding="utf-8"
        )
        results.write_v2_firing(firing, scratch, run_id=target.name)
        summary = results.read_v2_summary(scratch)
    return {
        "engine": "v2",
        "completed": firing.completed,
        "duration_s": summary.duration_s,
        "peak_gas_k": summary.peak_gas_k,
        "peak_setting_k": summary.peak_setting_k,
        "energy_j": dict(summary.energy_j),
    }


async def run_simulation(
    sessions: async_sessionmaker[AsyncSession], data_dir: Path, key: str
) -> None:
    async with sessions() as session:
        sim = await session.get(Simulation, key)
        if sim is None or sim.status == BuildStatus.done:
            return
        row = (
            await session.execute(
                select(DesignVersion.schema_version, DesignVersion.source)
                .where(DesignVersion.build_key == key)
                .limit(1)
            )
        ).first()
        sim.status = BuildStatus.running
        await session.commit()
    try:
        if row is None:
            raise LookupError(f"no design version has the build key {key}")
        schema_version, source = row
        if schema_version != 2:
            raise NotModelledError(
                "transient firing requires a schema: 2 (design2) design; "
                "v1 simulation has been retired"
            )
        target = simulation_dir(data_dir, key)
        summary = await anyio.to_thread.run_sync(_simulate_v2_files, source, target)
    except Exception as e:  # recorded on the run and shown to the user, as a build's is
        async with sessions() as session:
            sim = await session.get_one(Simulation, key)
            sim.status, sim.error, sim.finished_at = BuildStatus.failed, str(e), now()
            await session.commit()
        return
    async with sessions() as session:
        sim = await session.get_one(Simulation, key)
        sim.status, sim.summary, sim.error, sim.finished_at = BuildStatus.done, summary, None, now()
        await session.commit()


async def run_build(sessions: async_sessionmaker[AsyncSession], data_dir: Path, key: str) -> None:
    async with sessions() as session:
        build = await session.get(Build, key)
        if build is None or build.status == BuildStatus.done:
            return
        row = (
            await session.execute(
                select(DesignVersion.schema_version, DesignVersion.source)
                .where(DesignVersion.build_key == key)
                .limit(1)
            )
        ).first()
        build.status = BuildStatus.running
        await session.commit()

    try:
        if row is None:
            raise LookupError(f"no design version has the build key {key}")
        schema_version, source = row
        if schema_version != 2:
            raise NotModelledError(
                "builds require a schema: 2 (design2) design; v1 builds have been retired"
            )
        target = build_dir(data_dir, key)
        files, notes = await anyio.to_thread.run_sync(_build_v2_files, source, target)
    except Exception as e:  # any failure is recorded on the build and shown to the user
        async with sessions() as session:
            build = await session.get_one(Build, key)
            build.status, build.error, build.finished_at = BuildStatus.failed, str(e), now()
            await session.commit()
        return

    async with sessions() as session:
        build = await session.get_one(Build, key)
        build.status, build.files, build.notes = BuildStatus.done, files, notes
        build.error, build.finished_at = None, now()
        await session.commit()
