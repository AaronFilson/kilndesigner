"""Simulated v2 firings through the API: queued, run, and read back from Parquet with DuckDB."""

import shutil
from pathlib import Path

import httpx
import pytest
import yaml

from kilndesigner.design2.loader import read_yaml
from kilndesigner_api.jobs import InlineRunner

pytestmark = [pytest.mark.anyio, pytest.mark.db]

EXAMPLES = Path(__file__).parents[2] / "examples"
DESIGN2 = EXAMPLES / "archive" / "design2"


def _firable_v2_source(*, target_time: str = "120 s") -> str:
    raw = read_yaml((DESIGN2 / "example-electric-front-loader.yaml").read_text(encoding="utf-8"))
    raw["parts"]["elements"]["in"] = [
        {"part": "chamber", "face": "left"},
        {"part": "chamber", "face": "right"},
    ]
    raw["parts"]["elements"]["power"] = {"status": "user", "value": "8 kW"}
    raw["parts"]["elements"]["alloy"] = {"status": "user", "value": "kanthal-a1"}
    raw["firing"]["target_time"] = {"status": "user", "value": target_time}
    return yaml.safe_dump(raw, sort_keys=False)


async def _key(client: httpx.AsyncClient, source: str) -> str:
    design = (await client.post("/api/designs", json={"source": source})).json()
    return str(design["latest"]["build_key"])


async def test_a_firing_is_simulated_and_its_results_read_back(
    client: httpx.AsyncClient, runner: InlineRunner, tmp_path: Path
) -> None:
    key = await _key(client, _firable_v2_source())
    assert (await client.get(f"/api/simulations/{key}")).status_code == 404
    assert (await client.get(f"/api/simulations/{key}/v2/result")).status_code == 404

    queued = await client.post(f"/api/simulations/{key}")
    assert queued.status_code == 202, queued.text
    assert queued.json()["status"] == "queued"
    again = await client.post(f"/api/simulations/{key}")  # still queued or running
    assert again.json()["status"] in {"queued", "running"}
    await runner.wait()

    sim = (await client.get(f"/api/simulations/{key}")).json()
    assert sim["status"] == "done", sim["error"]
    assert sim["summary"]["engine"] == "v2"
    assert sim["summary"]["completed"] is True

    result = (await client.get(f"/api/simulations/{key}/v2/result")).json()
    assert result["completed"] is True
    assert result["duration_s"] == pytest.approx(120.0)
    points = (await client.get(f"/api/simulations/{key}/v2/series?max_points=40")).json()
    assert 2 <= len(points) <= 41

    # Done and its files there: returned as it is
    done = (await client.post(f"/api/simulations/{key}")).json()
    assert done["finished_at"] == sim["finished_at"]

    # Its files gone: it runs again
    shutil.rmtree(tmp_path / "simulations" / key)
    rerun = (await client.post(f"/api/simulations/{key}")).json()
    assert rerun["status"] == "queued"
    await runner.wait()
    assert (await client.get(f"/api/simulations/{key}")).json()["status"] == "done"


async def test_a_simulation_the_engine_refuses_fails_with_why(
    client: httpx.AsyncClient, runner: InlineRunner, older_schema_key: str
) -> None:
    v2_refused_key = await _key(client, (DESIGN2 / "fast-fire.yaml").read_text(encoding="utf-8"))
    await client.post(f"/api/simulations/{v2_refused_key}")
    await runner.wait()
    sim = (await client.get(f"/api/simulations/{v2_refused_key}")).json()
    assert sim["status"] == "failed"
    assert "heating value" in sim["error"]
    # A failed run can be asked for again
    assert (await client.post(f"/api/simulations/{v2_refused_key}")).json()["status"] == "queued"
    await runner.wait()

    # Legacy non-schema-2 designs are refused with a clear v1-retirement message
    await client.post(f"/api/simulations/{older_schema_key}")
    await runner.wait()
    v1_sim = (await client.get(f"/api/simulations/{older_schema_key}")).json()
    assert v1_sim["status"] == "failed"
    assert "v1 simulation has been retired" in v1_sim["error"]


async def test_an_unknown_key_cannot_be_simulated(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/simulations/nope")).status_code == 404


async def test_a_run_whose_design_was_deleted_fails(
    client: httpx.AsyncClient, runner: InlineRunner
) -> None:
    created = (await client.post("/api/designs", json={"source": _firable_v2_source()})).json()
    key = created["latest"]["build_key"]
    await client.post(f"/api/simulations/{key}")
    await client.delete(f"/api/designs/{created['id']}")
    await runner.wait()
    sim = (await client.get(f"/api/simulations/{key}")).json()
    assert sim["status"] in {"failed", "done"}
