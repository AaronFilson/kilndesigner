from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from kilndesigner.design2.loader import read_yaml
from kilndesigner_api.main import create_app

pytestmark = pytest.mark.anyio

DESIGN2 = Path(__file__).parents[2] / "examples" / "design2"
FAST_FIRE = DESIGN2 / "fast-fire.yaml"
OLSEN_24 = DESIGN2 / "olsen-kit-24.yaml"


@pytest.fixture
async def v2_client() -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as c:
        yield c


async def test_v2_examples_lists_reference_kilns(v2_client: httpx.AsyncClient) -> None:
    response = await v2_client.get("/api/v2/examples")
    assert response.status_code == 200
    items = response.json()
    by_id = {item["id"]: item["name"] for item in items}
    assert by_id["fast-fire"] == "Olsen fast-fire wood kiln"
    assert by_id["olsen-kit-24"] == "Olsen 24 kit"
    assert "template-round-electric" not in by_id


async def test_v2_examples_handles_missing_and_custom_folder(
    v2_client: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    missing_resp = await v2_client.get("/api/v2/examples")
    assert missing_resp.status_code == 200
    assert missing_resp.json() == []

    d2 = tmp_path / "custom" / "design2"
    d2.mkdir(parents=True)
    (d2 / "user-only.yaml").write_text("schema: 2\nname: User\nmode: user\n", encoding="utf-8")
    (d2 / "stem-ref.yaml").write_text("schema: 2\nmode: reference\n", encoding="utf-8")
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "custom"))
    custom_resp = await v2_client.get("/api/v2/examples")
    assert custom_resp.status_code == 200
    assert custom_resp.json() == [{"id": "stem-ref", "name": "stem-ref"}]


async def test_v2_example_detail_loads_reference_and_rejects_invalid(
    v2_client: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fast = await v2_client.get("/api/v2/examples/fast-fire")
    assert fast.status_code == 200, fast.text
    assert fast.json() == {
        "id": "fast-fire",
        "name": "Olsen fast-fire wood kiln",
        "source": FAST_FIRE.read_text(encoding="utf-8"),
    }

    non_ref = await v2_client.get("/api/v2/examples/template-round-electric")
    assert non_ref.status_code == 404

    missing = await v2_client.get("/api/v2/examples/does-not-exist")
    assert missing.status_code == 404

    for bad_id in ("..", "..%2Ffast-fire", "..%5Cfast-fire", "fast-fire%00", "nested/fast-fire"):
        traversal = await v2_client.get(f"/api/v2/examples/{bad_id}")
        assert traversal.status_code in (404, 422), (bad_id, traversal.status_code)

    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    no_dir = await v2_client.get("/api/v2/examples/fast-fire")
    assert no_dir.status_code == 404


async def test_v2_check_accepts_yaml_and_document(v2_client: httpx.AsyncClient) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")
    from_yaml = await v2_client.post("/api/v2/check", json={"source": fast_src})
    assert from_yaml.status_code == 200, from_yaml.text
    body = from_yaml.json()
    assert body["id"] == "fast-fire"
    assert body["name"] == "Olsen fast-fire wood kiln"
    assert body["chambers"] == ["chamber"]
    assert body["roofs"] == ["arch"]
    assert body["fuels"] == ["wood"]
    assert isinstance(body["missing"], list)

    doc = read_yaml(fast_src)
    from_doc = await v2_client.post("/api/v2/check", json={"document": doc})
    assert from_doc.status_code == 200, from_doc.text
    assert from_doc.json()["id"] == "fast-fire"
    assert from_doc.json()["chambers"] == body["chambers"]

    olsen_src = OLSEN_24.read_text(encoding="utf-8")
    olsen = await v2_client.post("/api/v2/check", json={"source": olsen_src})
    assert olsen.status_code == 200, olsen.text
    assert olsen.json()["id"] == "olsen-kit-24"


async def test_v2_check_rejects_invalid_yaml_schema_and_values(
    v2_client: httpx.AsyncClient,
) -> None:
    bad_yaml = await v2_client.post("/api/v2/check", json={"source": "name: [unclosed\n"})
    assert bad_yaml.status_code == 422
    assert "YAML" in bad_yaml.json()["detail"][0]["msg"]

    bad_schema = await v2_client.post("/api/v2/check", json={"source": "schema: 2\nname: x\n"})
    assert bad_schema.status_code == 422
    assert bad_schema.json()["detail"]

    dup_key = await v2_client.post(
        "/api/v2/check", json={"source": "schema: 2\nname: x\nname: y\n"}
    )
    assert dup_key.status_code == 422
    assert "twice" in dup_key.json()["detail"][0]["msg"]

    neither = await v2_client.post("/api/v2/check", json={})
    assert neither.status_code == 422


async def test_v2_design_returns_v2_report(v2_client: httpx.AsyncClient) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")
    r_fast = await v2_client.post("/api/v2/design", json={"source": fast_src})
    assert r_fast.status_code == 200, r_fast.text
    fast_report = r_fast.json()
    assert fast_report["id"] == "fast-fire"
    assert fast_report["statics"]["stands"] == {"cold": True, "hot": True}
    assert fast_report["heat"]["numbers"]["volume"] > 0
    assert fast_report["steps"]
    assert fast_report["units"]["temperature"] == "K"

    olsen_src = OLSEN_24.read_text(encoding="utf-8")
    r_olsen = await v2_client.post("/api/v2/design", json={"source": olsen_src})
    assert r_olsen.status_code == 200, r_olsen.text
    olsen_report = r_olsen.json()
    assert olsen_report["id"] == "olsen-kit-24"
    assert olsen_report["statics"]["stands"] == {"cold": None, "hot": None}
    assert olsen_report["missing"]

    bad = await v2_client.post("/api/v2/design", json={"source": "schema: 2\nname: x\n"})
    assert bad.status_code == 422
