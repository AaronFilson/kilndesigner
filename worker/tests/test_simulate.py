from pathlib import Path

import pytest
import yaml
from arq.connections import RedisSettings
from arq.worker import Worker
from sqlalchemy import text

from kilndesigner import results
from kilndesigner.design2.loader import read_yaml
from kilndesigner.v2 import v2_build_key
from kilndesigner_api import db
from kilndesigner_api.jobs import ArqRunner
from kilndesigner_api.settings import Settings
from kilndesigner_worker.main import WorkerSettings, shutdown, simulate, startup

pytestmark = [pytest.mark.anyio, pytest.mark.db]

DESIGN2 = Path(__file__).parents[2] / "examples" / "archive" / "design2"


def _firable_v2_source() -> str:
    raw = read_yaml((DESIGN2 / "example-electric-front-loader.yaml").read_text(encoding="utf-8"))
    raw["parts"]["elements"]["in"] = [
        {"part": "chamber", "face": "left"},
        {"part": "chamber", "face": "right"},
    ]
    raw["parts"]["elements"]["power"] = {"status": "user", "value": "8 kW"}
    raw["parts"]["elements"]["alloy"] = {"status": "user", "value": "kanthal-a1"}
    raw["firing"]["target_time"] = {"status": "user", "value": "120 s"}
    return yaml.safe_dump(raw, sort_keys=False)


async def test_a_simulation_sent_through_valkey_is_run_by_the_worker(
    database_url: str, redis_url: str, tmp_path: Path
) -> None:
    source = _firable_v2_source()
    key = v2_build_key(source)
    engine = db.make_engine(database_url)
    sessions = db.make_sessions(engine)
    async with sessions() as s:
        await s.execute(text("TRUNCATE design, design_version, build, simulation CASCADE"))
        s.add(
            db.DesignVersion(
                design=db.Design(name="Electric front-loader, cone 10"),
                number=1,
                schema_version=2,
                document={"schema": 2},
                source=source,
                build_key=key,
            )
        )
        s.add(db.Simulation(key=key))
        await s.commit()

    runner = await ArqRunner.connect(redis_url)
    await runner._pool.flushdb()  # pyright: ignore[reportPrivateUsage]
    await runner.submit_simulation(key)
    await runner.close()
    settings = Settings(database_url=database_url, redis_url=redis_url, data_dir=tmp_path)
    worker = Worker(
        functions=[simulate],
        on_startup=startup,
        on_shutdown=shutdown,
        redis_settings=RedisSettings.from_dsn(redis_url),
        ctx={"settings": settings},
        burst=True,
        poll_delay=0.1,
        keep_result=WorkerSettings.keep_result,
    )
    try:
        await worker.main()
    finally:
        await worker.close()
    assert (worker.jobs_complete, worker.jobs_failed) == (1, 0)
    async with sessions() as s:
        done = await s.get_one(db.Simulation, key)
    assert done.status == db.BuildStatus.done, done.error
    assert done.summary is not None
    assert done.summary["engine"] == "v2"
    assert (tmp_path / "simulations" / key / results.V2_SUMMARY).stat().st_size > 0
    assert (tmp_path / "simulations" / key / results.V2_SERIES).stat().st_size > 0
    await engine.dispose()
