"""The build task and re-keying, run straight against the database and a data folder."""

import json
from pathlib import Path

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kilndesigner.design2 import parse as parse_design2
from kilndesigner.v2 import v2_build_key
from kilndesigner_api import db
from kilndesigner_api.tasks import build_dir, refresh_build_keys, run_build

pytestmark = [pytest.mark.anyio, pytest.mark.db]

DESIGN2 = Path(__file__).parents[2] / "examples" / "archive" / "design2"
EXAMPLE = DESIGN2 / "fast-fire.yaml"


async def _save(sessions: async_sessionmaker[AsyncSession], *, queue: bool) -> str:
    """Save the example as a schema 2 design version, optionally with its build queued."""
    source = EXAMPLE.read_text(encoding="utf-8")
    design_obj = parse_design2(source, folder=DESIGN2)
    document = design_obj.model_dump(
        mode="json", by_alias=True, exclude_none=True, exclude_unset=True
    )
    key = v2_build_key(source)
    async with sessions() as s:
        s.add(
            db.DesignVersion(
                design=db.Design(name=design_obj.name),
                number=1,
                schema_version=2,
                document=document,
                source=source,
                build_key=key,
            )
        )
        if queue:
            s.add(db.Build(key=key, files=[], notes=[]))
        await s.commit()
    return key


async def _keys(sessions: async_sessionmaker[AsyncSession]) -> set[str]:
    async with sessions() as s:
        return set(await s.scalars(select(db.DesignVersion.build_key)))


async def test_rekeying_changes_only_keys_the_engine_would_now_make_differently(
    sessions: async_sessionmaker[AsyncSession],
    older_schema_key: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = await _save(sessions, queue=False)
    assert await refresh_build_keys(sessions) == 0
    assert await _keys(sessions) == {current, older_schema_key}

    def _changed_key(_source: str) -> str:
        return "changed-v2-key"

    monkeypatch.setattr("kilndesigner_api.tasks.v2_build_key", _changed_key)
    assert await refresh_build_keys(sessions) == 1
    keys = await _keys(sessions)
    assert current not in keys
    assert older_schema_key in keys  # non-2 row keeps the key it had


async def test_a_build_of_a_version_saved_under_an_older_schema_fails_and_writes_nothing(
    sessions: async_sessionmaker[AsyncSession], older_schema_key: str, tmp_path: Path
) -> None:
    async with sessions() as s:
        s.add(db.Build(key=older_schema_key, files=[], notes=[]))
        await s.commit()

    await run_build(sessions, tmp_path, older_schema_key)

    async with sessions() as s:
        build = await s.get_one(db.Build, older_schema_key)
    assert build.status == db.BuildStatus.failed
    assert build.error is not None
    assert "v1 builds have been retired" in build.error
    assert build.finished_at is not None
    assert build.files == []
    assert not (tmp_path / "builds").exists()


async def test_a_build_whose_design_was_deleted_while_it_waited_fails_with_why(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    key = await _save(sessions, queue=True)
    async with sessions() as s:
        await s.execute(delete(db.Design))
        await s.commit()

    await run_build(sessions, tmp_path, key)

    async with sessions() as s:
        build = await s.get_one(db.Build, key)
    assert build.status == db.BuildStatus.failed
    assert build.error == f"no design version has the build key {key}"
    assert build.finished_at is not None
    assert not build_dir(tmp_path, key).exists()


async def test_a_build_not_queued_or_already_done_is_left_as_it_is(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    await run_build(sessions, tmp_path, "never-queued")
    async with sessions() as s:
        assert await s.get(db.Build, "never-queued") is None

    key = await _save(sessions, queue=False)
    async with sessions() as s:
        s.add(db.Build(key=key, status=db.BuildStatus.done, files=["v2-report.json"], notes=[]))
        await s.commit()
    await run_build(sessions, tmp_path, key)
    async with sessions() as s:
        build = await s.get_one(db.Build, key)
    assert (build.status, build.files, build.finished_at) == (
        db.BuildStatus.done,
        ["v2-report.json"],
        None,
    )
    assert not (tmp_path / "builds").exists()


async def test_a_rebuild_replaces_the_old_folder_rather_than_mixing_into_it(
    sessions: async_sessionmaker[AsyncSession], tmp_path: Path
) -> None:
    key = await _save(sessions, queue=True)
    old = build_dir(tmp_path, key)
    old.mkdir(parents=True)
    (old / "stale.txt").write_text("from an earlier build", encoding="utf-8")
    (old / "v2-report.json").write_text("{}", encoding="utf-8")

    await run_build(sessions, tmp_path, key)

    async with sessions() as s:
        build = await s.get_one(db.Build, key)
    assert build.status == db.BuildStatus.done, build.error
    assert build.files == ["v2-report.json"]
    assert sorted(p.name for p in (tmp_path / "builds").iterdir()) == [key]  # no scratch left
    assert not (old / "stale.txt").exists()
    report = json.loads((old / "v2-report.json").read_text(encoding="utf-8"))
    assert report["name"] == "Olsen fast-fire wood kiln"
    assert all((old / name).is_file() for name in build.files)


async def test_recover_orphaned_inline_jobs_and_stale_check(
    sessions: async_sessionmaker[AsyncSession],
) -> None:
    from datetime import UTC, datetime, timedelta

    from kilndesigner_api.routes import _is_stale_job  # pyright: ignore[reportPrivateUsage]
    from kilndesigner_api.tasks import recover_orphaned_inline_jobs

    k_build = await _save(sessions, queue=True)
    async with sessions() as s:
        s.add(db.Simulation(key=k_build, status=db.BuildStatus.running))
        await s.commit()

    recovered = await recover_orphaned_inline_jobs(sessions)
    assert recovered == 2
    async with sessions() as s:
        b = await s.get_one(db.Build, k_build)
        sim = await s.get_one(db.Simulation, k_build)
    assert b.status == db.BuildStatus.failed
    assert b.error == "interrupted by server restart; retry"
    assert sim.status == db.BuildStatus.failed
    assert sim.error == "interrupted by server restart; retry"

    old_ts = datetime.now(UTC) - timedelta(seconds=601)
    fresh_ts = datetime.now(UTC) - timedelta(seconds=10)
    assert _is_stale_job(old_ts, 600) is True
    assert _is_stale_job(fresh_ts, 600) is False
    assert _is_stale_job(old_ts, 0) is False
    assert _is_stale_job(None, 600) is False
