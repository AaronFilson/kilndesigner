from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import yaml

from kilndesigner import results
from kilndesigner.design2.loader import read_yaml
from kilndesigner.v2 import KilnSpec, NotModelledError, v2_build_key
from kilndesigner.v2.report import V2Report
from kilndesigner_api import db, schemas
from kilndesigner_api.main import create_app
from kilndesigner_api.routes import InvalidDesignError, read_design
from kilndesigner_api.settings import Settings
from kilndesigner_api.tasks import (
    _build_v2_files,  # pyright: ignore[reportPrivateUsage]
    _simulate_v2_files,  # pyright: ignore[reportPrivateUsage]
    build_dir,
    refresh_build_keys,
    run_build,
    run_simulation,
    simulation_dir,
)
from kilndesigner_api.tasks import (
    _design2_dir as tasks_design2_dir,  # pyright: ignore[reportPrivateUsage]
)

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).parents[2] / "examples"
DESIGN2 = EXAMPLES / "design2"
FAST_FIRE = DESIGN2 / "fast-fire.yaml"
OLSEN_24 = DESIGN2 / "olsen-kit-24.yaml"
TEMPLATE_ELECTRIC = DESIGN2 / "template-round-electric.yaml"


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


class _FakeResult:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def all(self) -> list[Any]:
        return list(self._rows)


class _FakeStore:
    def __init__(self) -> None:
        self.designs: dict[uuid.UUID, db.Design] = {}
        self.versions: list[db.DesignVersion] = []
        self.builds: dict[str, db.Build] = {}
        self.simulations: dict[str, db.Simulation] = {}


class _FakeSession:
    def __init__(self, store: _FakeStore) -> None:
        self.store = store
        self.pending: list[object] = []

    def add(self, obj: object) -> None:
        self.pending.append(obj)

    async def commit(self) -> None:
        now = db.now()
        for raw_obj in self.pending:
            obj = cast(Any, raw_obj)
            if isinstance(raw_obj, db.Design):
                if obj.id is None:
                    obj.id = uuid.uuid4()
                if obj.created_at is None:
                    obj.created_at = now
                if obj.updated_at is None:
                    obj.updated_at = now
                self.store.designs[raw_obj.id] = raw_obj
            elif isinstance(raw_obj, db.DesignVersion):
                design = cast(Any, raw_obj.design)
                if design.id is None:
                    design.id = uuid.uuid4()
                if design.created_at is None:
                    design.created_at = now
                if design.updated_at is None:
                    design.updated_at = now
                self.store.designs[raw_obj.design.id] = raw_obj.design
                if obj.id is None:
                    obj.id = uuid.uuid4()
                if obj.created_at is None:
                    obj.created_at = now
                raw_obj.design_id = raw_obj.design.id
                self.store.versions.append(raw_obj)
            elif isinstance(raw_obj, db.Build):
                if obj.status is None:
                    obj.status = db.BuildStatus.queued
                if obj.created_at is None:
                    obj.created_at = now
                self.store.builds[raw_obj.key] = raw_obj
            elif isinstance(raw_obj, db.Simulation):
                if obj.status is None:
                    obj.status = db.BuildStatus.queued
                if obj.created_at is None:
                    obj.created_at = now
                self.store.simulations[raw_obj.key] = raw_obj
        self.pending.clear()

    async def refresh(self, raw_obj: object) -> None:
        now = db.now()
        obj = cast(Any, raw_obj)
        if isinstance(raw_obj, (db.Build, db.Simulation)) and obj.created_at is None:
            obj.created_at = now

    async def get(self, model: type[Any], pk: Any) -> Any:
        if model is db.Build:
            return self.store.builds.get(pk)
        if model is db.Simulation:
            return self.store.simulations.get(pk)
        return self.store.designs.get(pk)

    async def get_one(self, model: type[Any], pk: Any) -> Any:
        found = await self.get(model, pk)
        if found is None:
            raise LookupError(f"missing {model.__name__} {pk}")
        return found

    async def scalar(self, stmt: Any) -> Any:
        text = str(stmt)
        params = stmt.compile().params
        if "count(" in text.lower() and "design_version" in text:
            key = next(iter(params.values()))
            return sum(1 for v in self.store.versions if v.build_key == key)
        if "FROM design" in text:
            design_id = next(iter(params.values()))
            return self.store.designs.get(design_id)
        return None

    async def scalars(self, stmt: Any) -> list[Any]:
        text = str(stmt)
        if "FROM design_version" in text:
            return list(self.store.versions)
        return list(self.store.designs.values())

    async def execute(self, stmt: Any) -> _FakeResult:
        text = str(stmt)
        params = stmt.compile().params
        if text.upper().startswith("UPDATE"):
            new_key = params.get("build_key")
            vid = params.get("id_1")
            for v in self.store.versions:
                if v.id == vid and new_key is not None:
                    v.build_key = new_key
            return _FakeResult([])
        cols = [c.key for c in stmt.selected_columns]
        if "WHERE design_version.schema_version" in text:
            sv = next(iter(params.values()))
            matches = [
                tuple(getattr(v, col) for col in cols)
                for v in self.store.versions
                if v.schema_version == sv
            ]
            return _FakeResult(matches)
        key = next(iter(params.values()))
        matches = [
            tuple(getattr(v, col) for col in cols)
            for v in self.store.versions
            if v.build_key == key
        ]
        return _FakeResult(matches)


class _FakeRunner:
    def __init__(self) -> None:
        self.submitted_builds: list[str] = []
        self.submitted_simulations: list[str] = []

    async def submit_build(self, key: str) -> None:
        self.submitted_builds.append(key)

    async def submit_simulation(self, key: str) -> None:
        self.submitted_simulations.append(key)

    async def close(self) -> None:
        return None


def _make_sessions(store: _FakeStore) -> Any:
    @asynccontextmanager
    async def _ctx() -> AsyncGenerator[_FakeSession]:
        yield _FakeSession(store)

    return _ctx


@pytest.fixture
async def v2_client() -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def offline_app(
    tmp_path: Path,
) -> AsyncIterator[tuple[httpx.AsyncClient, _FakeStore, _FakeRunner, Path]]:
    store = _FakeStore()
    runner = _FakeRunner()
    settings = Settings(data_dir=tmp_path, jobs="inline")
    app = create_app(settings=settings, runner=runner)
    app.state.settings = settings
    app.state.runner = runner
    app.state.sessions = _make_sessions(store)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as c:
        yield c, store, runner, tmp_path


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


async def test_v2_templates_list_and_detail(
    v2_client: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = await v2_client.get("/api/v2/templates")
    assert response.status_code == 200
    items = response.json()
    by_id = {item["id"]: item["name"] for item in items}
    assert len(items) == 20
    assert all(item["id"].startswith("template-") for item in items)
    assert by_id["template-round-electric"] == "Round electric, 12 sides of 3 in brick (template)"
    assert "fast-fire" not in by_id

    detail = await v2_client.get("/api/v2/templates/template-round-electric")
    assert detail.status_code == 200, detail.text
    assert detail.json() == {
        "id": "template-round-electric",
        "name": "Round electric, 12 sides of 3 in brick (template)",
        "source": TEMPLATE_ELECTRIC.read_text(encoding="utf-8"),
    }

    # Inherited template parses cleanly through /api/v2/check with folder=examples/design2
    checked = await v2_client.post("/api/v2/check", json={"source": detail.json()["source"]})
    assert checked.status_code == 200, checked.text
    assert checked.json()["chambers"] == ["chamber"]

    # Non-template prefix, non-existent, non-user mode, and traversal are rejected with 404/422
    assert (await v2_client.get("/api/v2/templates/fast-fire")).status_code == 404
    assert (await v2_client.get("/api/v2/templates/template-does-not-exist")).status_code == 404
    for bad_id in (
        "..",
        "..%2Ftemplate-round-electric",
        "..%5Ctemplate-round-electric",
        "template-..%2Ffast-fire",
        "template-bad%00",
        "nested/template-round-electric",
    ):
        traversal = await v2_client.get(f"/api/v2/templates/{bad_id}")
        assert traversal.status_code in (404, 422), (bad_id, traversal.status_code)

    # Custom & missing folders
    d2 = tmp_path / "custom" / "design2"
    d2.mkdir(parents=True)
    (d2 / "template-ref.yaml").write_text("schema: 2\nmode: reference\n", encoding="utf-8")
    (d2 / "template-stem.yaml").write_text("schema: 2\nmode: user\n", encoding="utf-8")
    (d2 / "other-user.yaml").write_text("schema: 2\nname: Other\nmode: user\n", encoding="utf-8")
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "custom"))
    custom_list = await v2_client.get("/api/v2/templates")
    assert custom_list.status_code == 200
    assert custom_list.json() == [{"id": "template-stem", "name": "template-stem"}]
    assert (await v2_client.get("/api/v2/templates/template-ref")).status_code == 404

    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    assert (await v2_client.get("/api/v2/templates")).json() == []
    assert (await v2_client.get("/api/v2/templates/template-round-electric")).status_code == 404


async def test_v2_check_accepts_yaml_and_document(v2_client: httpx.AsyncClient) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")
    from_yaml = await v2_client.post("/api/v2/check", json={"source": fast_src})
    assert from_yaml.status_code == 200, from_yaml.text
    body = from_yaml.json()
    assert body["id"] == "fast-fire"
    assert body["name"] == "Olsen fast-fire wood kiln"
    assert body["mode"] == "reference"
    assert body["target_cone"] == "10"
    assert body["chambers"] == ["chamber"]
    assert body["roofs"] == ["arch"]
    assert body["fuels"] == ["wood"]
    assert isinstance(body["missing"], list)

    doc = read_yaml(fast_src)
    from_doc = await v2_client.post("/api/v2/check", json={"document": doc})
    assert from_doc.status_code == 200, from_doc.text
    assert from_doc.json()["id"] == "fast-fire"
    assert from_doc.json()["mode"] == "reference"
    assert from_doc.json()["target_cone"] == "10"
    assert from_doc.json()["chambers"] == body["chambers"]

    # Document with follows: also resolves via worked_in(document, folder)
    tmpl_doc = read_yaml(TEMPLATE_ELECTRIC.read_text(encoding="utf-8"))
    tmpl_from_doc = await v2_client.post("/api/v2/check", json={"document": tmpl_doc})
    assert tmpl_from_doc.status_code == 200, tmpl_from_doc.text
    assert tmpl_from_doc.json()["mode"] == "user"
    assert tmpl_from_doc.json()["target_cone"] == "8"
    assert tmpl_from_doc.json()["chambers"] == ["chamber"]

    singh_src = (DESIGN2 / "singh-lowfire.yaml").read_text(encoding="utf-8")
    singh = await v2_client.post("/api/v2/check", json={"source": singh_src})
    assert singh.status_code == 200, singh.text
    assert singh.json()["target_cone"] is None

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


async def test_v2_design_returns_v2_report_and_supports_run_firing(
    v2_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")
    r_fast = await v2_client.post("/api/v2/design", json={"source": fast_src})
    assert r_fast.status_code == 200, r_fast.text
    fast_report = r_fast.json()
    assert fast_report["id"] == "fast-fire"
    assert fast_report["statics"]["stands"] == {"cold": True, "hot": True}
    assert fast_report["heat"]["numbers"]["volume"] > 0
    assert fast_report["steps"]
    assert fast_report["units"]["temperature"] == "K"

    # Transient firing with run_firing=True and firing_limit_s override
    r_fired = await v2_client.post(
        "/api/v2/design",
        json={
            "source": _firable_v2_source(target_time="600 s"),
            "run_firing": True,
            "firing_limit_s": 120.0,
        },
    )
    assert r_fired.status_code == 200, r_fired.text
    fired_report = r_fired.json()
    assert fired_report["heat"]["completed"] is True
    assert fired_report["heat"]["numbers"]["firing_duration"] == pytest.approx(120.0)
    assert fired_report["heat"]["numbers"]["energy_input"] > 0

    # Firing refusal still returns 200 with heat.firing in missing
    r_refused = await v2_client.post(
        "/api/v2/design", json={"source": fast_src, "run_firing": True}
    )
    assert r_refused.status_code == 200, r_refused.text
    assert any(m["path"] == "heat.firing" for m in r_refused.json()["missing"])

    # Invalid firing_limit_s <= 0 rejected by V2DesignRequest
    bad_limit = await v2_client.post(
        "/api/v2/design", json={"source": fast_src, "run_firing": True, "firing_limit_s": 0}
    )
    assert bad_limit.status_code == 422

    olsen_src = OLSEN_24.read_text(encoding="utf-8")
    r_olsen = await v2_client.post("/api/v2/design", json={"source": olsen_src})
    assert r_olsen.status_code == 200, r_olsen.text
    olsen_report = r_olsen.json()
    assert olsen_report["id"] == "olsen-kit-24"
    assert olsen_report["statics"]["stands"] == {"cold": None, "hot": None}
    assert olsen_report["missing"]

    bad = await v2_client.post("/api/v2/design", json={"source": "schema: 2\nname: x\n"})
    assert bad.status_code == 422

    # Defensive NotModelledError catch in design_v2
    def _boom(*args: Any, **kwargs: Any) -> V2Report:
        raise NotModelledError("forced unmodelled")

    monkeypatch.setattr("kilndesigner_api.routes.design_spec", _boom)
    forced = await v2_client.post("/api/v2/design", json={"source": fast_src})
    assert forced.status_code == 422
    assert "forced unmodelled" in forced.json()["detail"][0]["msg"]


def test_read_design_enforces_schema_2() -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")
    v2_schema, v2_name, v2_doc, v2_out_src, v2_key = read_design(
        schemas.DesignInput(source=fast_src)
    )
    assert v2_schema == 2
    assert v2_name == "Olsen fast-fire wood kiln"
    assert v2_doc["schema"] == 2
    assert v2_out_src == fast_src
    assert v2_key == v2_build_key(fast_src)

    v2_doc_schema, v2_doc_name, v2_doc_out, v2_doc_src, v2_doc_key = read_design(
        schemas.DesignInput(document=v2_doc)
    )
    assert (v2_doc_schema, v2_doc_name) == (2, v2_name)
    assert v2_doc_out["schema"] == 2
    assert v2_doc_key == v2_build_key(v2_doc_src)

    tmpl_src = TEMPLATE_ELECTRIC.read_text(encoding="utf-8")
    t_schema, t_name, t_doc, _, t_key = read_design(schemas.DesignInput(source=tmpl_src))
    assert t_schema == 2
    assert "template" in t_name
    assert t_doc["schema"] == 2
    assert t_key == v2_build_key(tmpl_src)

    for bad_input in (
        schemas.DesignInput(source="name: [unclosed\n"),
        schemas.DesignInput(source="schema: 2\nname: x\n"),
        schemas.DesignInput(source="schema: 1\nname: Legacy\n"),
        schemas.DesignInput(document={"schema": 1, "name": "Legacy"}),
        schemas.DesignInput(document={"name": "Missing schema"}),
    ):
        with pytest.raises(InvalidDesignError):
            read_design(bad_input)


async def test_designs_routes_persist_schema_2_offline(
    offline_app: tuple[httpx.AsyncClient, _FakeStore, _FakeRunner, Path],
) -> None:
    client, store, _, _ = offline_app
    tmpl_src = TEMPLATE_ELECTRIC.read_text(encoding="utf-8")

    checked = await client.post("/api/designs/check", json={"source": tmpl_src})
    assert checked.status_code == 200, checked.text
    assert checked.json()["document"]["schema"] == 2
    assert checked.json()["source"] == tmpl_src

    created = await client.post("/api/designs", json={"source": tmpl_src})
    assert created.status_code == 201, created.text
    design = created.json()
    design_id = design["id"]
    assert design["latest"]["schema_version"] == 2
    assert design["latest"]["build_key"] == v2_build_key(tmpl_src)

    # Unchanged version save short-circuits
    unchanged = await client.post(f"/api/designs/{design_id}/versions", json={"source": tmpl_src})
    assert unchanged.status_code == 200
    assert len(unchanged.json()["versions"]) == 1

    # Updated version adds version 2
    updated_src = tmpl_src.replace(
        "Round electric, 12 sides of 3 in brick (template)",
        "Round electric custom",
    )
    saved = await client.post(f"/api/designs/{design_id}/versions", json={"source": updated_src})
    assert saved.status_code == 200, saved.text
    assert saved.json()["name"] == "Round electric custom"
    assert [v["number"] for v in saved.json()["versions"]] == [1, 2]
    assert len(store.versions) == 2


async def test_tasks_v2_build_simulate_and_rekey(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert tasks_design2_dir().name == "design2"

    # _build_v2_files builds template (with follows:) and replaces existing target cleanly
    tmpl_src = TEMPLATE_ELECTRIC.read_text(encoding="utf-8")
    b_target = tmp_path / "builds" / "k1"
    b_target.mkdir(parents=True)
    (b_target / "stale.txt").write_text("old", encoding="utf-8")

    files, notes = _build_v2_files(tmpl_src, b_target)
    assert files == ["v2-report.json"]
    assert notes == []
    assert not (b_target / "stale.txt").exists()
    assert (b_target / "v2-report.json").is_file()

    # _simulate_v2_files succeeds on firable v2 design
    firable_src = _firable_v2_source()
    s_target = tmp_path / "simulations" / "s1"
    summary = _simulate_v2_files(firable_src, s_target)
    assert summary["engine"] == "v2"
    assert summary["completed"] is True
    assert summary["duration_s"] == pytest.approx(120.0)
    assert cast(float, summary["peak_gas_k"]) > 290.0
    assert cast(float, summary["peak_setting_k"]) > 290.0
    assert cast(dict[str, float], summary["energy_j"])["fuel heat"] > 0.0
    assert (s_target / "v2-report.json").is_file()
    assert (s_target / results.V2_SUMMARY).is_file()
    assert (s_target / results.V2_SERIES).is_file()

    # _simulate_v2_files refuses unmodelled firing and leaves target absent
    fast_src = FAST_FIRE.read_text(encoding="utf-8")
    refused_target = tmp_path / "simulations" / "refused"
    with pytest.raises(NotModelledError, match="heating value"):
        _simulate_v2_files(fast_src, refused_target)
    assert not refused_target.exists()

    # Fallback refusal message when firing is None without heat.firing missing entry
    def _empty_firing(spec: KilnSpec, **kw: Any) -> tuple[V2Report, None]:
        return V2Report(id=spec.id, name=spec.name, mode=spec.mode), None

    monkeypatch.setattr("kilndesigner_api.tasks.design_spec_with_firing", _empty_firing)
    with pytest.raises(NotModelledError, match="v2 firing is not modelled for this design"):
        _simulate_v2_files(fast_src, refused_target)
    monkeypatch.undo()

    # Scratch directory cleaned up if error occurs inside _atomic_dir
    def _write_boom(*args: Any, **kwargs: Any) -> Any:
        raise OSError("disk full")

    monkeypatch.setattr("kilndesigner_api.tasks.results.write_v2_firing", _write_boom)
    boom_target = tmp_path / "simulations" / "boom"
    with pytest.raises(OSError, match="disk full"):
        _simulate_v2_files(firable_src, boom_target)
    assert not boom_target.exists()
    assert not list((tmp_path / "simulations").glob(".tmp-*"))
    monkeypatch.undo()

    # Full run_build, run_simulation, and refresh_build_keys against fake sessions
    store = _FakeStore()
    sessions = _make_sessions(store)
    key_ok = v2_build_key(firable_src)
    key_ref = v2_build_key(fast_src)
    d_ok = db.Design(id=uuid.uuid4(), name="Firable V2")
    d_ref = db.Design(id=uuid.uuid4(), name="Fast Fire")
    store.designs[d_ok.id] = d_ok
    store.designs[d_ref.id] = d_ref
    v_ok = db.DesignVersion(
        id=uuid.uuid4(),
        design_id=d_ok.id,
        design=d_ok,
        number=1,
        schema_version=2,
        document={"schema": 2},
        source=firable_src,
        build_key="stale-v2-key",
    )
    v_bad_v1 = db.DesignVersion(
        id=uuid.uuid4(),
        design_id=d_ref.id,
        design=d_ref,
        number=1,
        schema_version=0,
        document={"schema": 0},
        source="schema: 0\n",
        build_key="older-v0-key",
    )
    v_ref = db.DesignVersion(
        id=uuid.uuid4(),
        design_id=d_ref.id,
        design=d_ref,
        number=2,
        schema_version=2,
        document={"schema": 2},
        source=fast_src,
        build_key=key_ref,
    )
    store.versions.extend([v_ok, v_bad_v1, v_ref])

    assert await refresh_build_keys(sessions) == 1
    assert v_ok.build_key == key_ok
    assert v_bad_v1.build_key == "older-v0-key"
    assert await refresh_build_keys(sessions) == 0

    store.builds[key_ok] = db.Build(key=key_ok, files=[], notes=[])
    await run_build(sessions, tmp_path, key_ok)
    assert store.builds[key_ok].status == db.BuildStatus.done
    assert store.builds[key_ok].files == ["v2-report.json"]
    assert (build_dir(tmp_path, key_ok) / "v2-report.json").is_file()

    store.simulations[key_ok] = db.Simulation(key=key_ok)
    await run_simulation(sessions, tmp_path, key_ok)
    assert store.simulations[key_ok].status == db.BuildStatus.done
    sim_summary = store.simulations[key_ok].summary
    assert sim_summary is not None
    assert sim_summary["engine"] == "v2"
    assert (simulation_dir(tmp_path, key_ok) / results.V2_SUMMARY).is_file()

    store.simulations[key_ref] = db.Simulation(key=key_ref)
    await run_simulation(sessions, tmp_path, key_ref)
    assert store.simulations[key_ref].status == db.BuildStatus.failed
    sim_error = store.simulations[key_ref].error
    assert sim_error is not None
    assert "heating value" in sim_error

    # Early exits, missing design version, schema 1 dispatch, and build failure recording
    await run_build(sessions, tmp_path, "missing-build")
    await run_build(sessions, tmp_path, key_ok)  # already done -> noop
    await run_simulation(sessions, tmp_path, "missing-sim")
    await run_simulation(sessions, tmp_path, key_ok)  # already done -> noop

    store.builds["orphan"] = db.Build(key="orphan", files=[], notes=[])
    await run_build(sessions, tmp_path, "orphan")
    assert store.builds["orphan"].status == db.BuildStatus.failed
    assert "no design version" in (store.builds["orphan"].error or "")

    store.simulations["orphan"] = db.Simulation(key="orphan")
    await run_simulation(sessions, tmp_path, "orphan")
    assert store.simulations["orphan"].status == db.BuildStatus.failed
    assert "no design version" in (store.simulations["orphan"].error or "")

    # Legacy schema 1 row is skipped during rekey and refused on build/simulation
    v1_key = "legacy-v1-key"
    v_v1 = db.DesignVersion(
        id=uuid.uuid4(),
        design_id=d_ok.id,
        design=d_ok,
        number=2,
        schema_version=1,
        document={"schema": 1, "name": "Legacy"},
        source="schema: 1\nname: Legacy\n",
        build_key=v1_key,
    )
    store.versions.append(v_v1)
    assert await refresh_build_keys(sessions) == 0
    assert v_v1.build_key == v1_key

    store.builds[v1_key] = db.Build(key=v1_key, files=[], notes=[])
    await run_build(sessions, tmp_path, v1_key)
    assert store.builds[v1_key].status == db.BuildStatus.failed
    assert "v1 builds have been retired" in (store.builds[v1_key].error or "")

    store.simulations[v1_key] = db.Simulation(key=v1_key)
    await run_simulation(sessions, tmp_path, v1_key)
    assert store.simulations[v1_key].status == db.BuildStatus.failed
    assert "v1 simulation has been retired" in (store.simulations[v1_key].error or "")


async def test_v2_build_and_simulation_routes_offline(
    offline_app: tuple[httpx.AsyncClient, _FakeStore, _FakeRunner, Path],
) -> None:
    client, store, runner, data_dir = offline_app
    firable_src = _firable_v2_source()
    key = v2_build_key(firable_src)

    design = db.Design(id=uuid.uuid4(), name="Firable V2")
    store.designs[design.id] = design
    store.versions.append(
        db.DesignVersion(
            id=uuid.uuid4(),
            design_id=design.id,
            design=design,
            number=1,
            schema_version=2,
            document={"schema": 2},
            source=firable_src,
            build_key=key,
        )
    )

    # /api/builds/{key}/v2-report 404 cases
    assert (await client.get(f"/api/builds/{key}/v2-report")).status_code == 404
    store.builds[key] = db.Build(
        key=key, status=db.BuildStatus.done, files=["report.json"], notes=[]
    )
    (build_dir(data_dir, key)).mkdir(parents=True, exist_ok=True)
    (build_dir(data_dir, key) / "report.json").write_text("{}", encoding="utf-8")
    assert (await client.get(f"/api/builds/{key}/v2-report")).status_code == 404

    # Build v2 files and fetch /api/builds/{key}/v2-report
    files, _ = _build_v2_files(firable_src, build_dir(data_dir, key))
    store.builds[key] = db.Build(key=key, status=db.BuildStatus.done, files=files, notes=[])
    rep = await client.get(f"/api/builds/{key}/v2-report")
    assert rep.status_code == 200, rep.text
    assert rep.json()["heat"]["numbers"]["volume"] > 0

    # /api/simulations/{key} and /v2/* 404 before run
    assert (await client.get(f"/api/simulations/{key}")).status_code == 404
    assert (await client.get(f"/api/simulations/{key}/v2/result")).status_code == 404
    assert (await client.get(f"/api/simulations/{key}/v2/series")).status_code == 404

    # Queue via POST /api/simulations/{key}
    assert (await client.post("/api/simulations/unknown-key")).status_code == 404
    queued = await client.post(f"/api/simulations/{key}")
    assert queued.status_code == 202
    assert queued.json()["status"] == "queued"
    assert (await client.get(f"/api/simulations/{key}")).json()["status"] == "queued"
    assert (await client.post(f"/api/simulations/{key}")).json()["status"] == "queued"
    assert runner.submitted_simulations == [key]

    # A failed simulation can be re-queued via POST
    store.simulations[key].status = db.BuildStatus.failed
    store.simulations[key].error = "boom"
    retried = await client.post(f"/api/simulations/{key}")
    assert retried.status_code == 202
    assert retried.json()["status"] == "queued"
    assert retried.json()["error"] is None
    assert runner.submitted_simulations == [key, key]

    # Run v2 simulation into data_dir and mark done
    summary = _simulate_v2_files(firable_src, simulation_dir(data_dir, key))
    store.simulations[key].status = db.BuildStatus.done
    store.simulations[key].summary = summary

    # Re-POST when done + v2_firing.json exists returns done without re-queueing
    done = await client.post(f"/api/simulations/{key}")
    assert done.status_code == 202
    assert done.json()["status"] == "done"
    assert runner.submitted_simulations == [key, key]

    # Fetch /api/simulations/{key}/v2/result and /v2/series
    res = await client.get(f"/api/simulations/{key}/v2/result")
    assert res.status_code == 200, res.text
    assert res.json()["completed"] is True
    assert res.json()["duration_s"] == pytest.approx(120.0)

    series_resp = await client.get(f"/api/simulations/{key}/v2/series?max_points=10")
    assert series_resp.status_code == 200, series_resp.text
    points = series_resp.json()
    assert 2 <= len(points) <= 11
    assert points[-1]["time_s"] == pytest.approx(120.0)

    # Missing v2_series.parquet -> 404
    (simulation_dir(data_dir, key) / results.V2_SERIES).unlink()
    assert (await client.get(f"/api/simulations/{key}/v2/series")).status_code == 404

    # Missing v2_firing.json -> 404 on /v2/result and re-queues on POST
    (simulation_dir(data_dir, key) / results.V2_SUMMARY).unlink()
    assert (await client.get(f"/api/simulations/{key}/v2/result")).status_code == 404

    requeued = await client.post(f"/api/simulations/{key}")
    assert requeued.status_code == 202
    assert requeued.json()["status"] == "queued"
    assert runner.submitted_simulations == [key, key, key]


async def test_schema_library_and_health_offline(
    v2_client: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    health = await v2_client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    schema = (await v2_client.get("/api/schema")).json()
    assert schema["title"] == "Design"
    assert "schema" in schema["properties"]
    assert {"schema", "name", "mode", "frame", "parts"} <= set(schema["required"])

    library = (await v2_client.get("/api/library")).json()
    assert "ifb-k23" in {m["id"] for m in library["materials"]}
    assert "kyanite" in {i["id"] for i in library["ingredients"]}
    assert "kanthal-a1" in {a["id"] for a in library["alloys"]}
    assert "10" in library["cones"]
    assert "GACO MR750" in {b["id"] for b in library["burners"]}

    # Document without design2 folder still validates via _parse_v2_input
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    doc = read_yaml(FAST_FIRE.read_text(encoding="utf-8"))
    checked = await v2_client.post("/api/designs/check", json={"document": doc})
    assert checked.status_code == 200
    assert checked.json()["document"]["schema"] == 2


async def test_v2_catalog_list_and_detail(
    v2_client: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = await v2_client.get("/api/v2/catalog")
    assert response.status_code == 200, response.text
    items = response.json()
    assert len(items) == 85
    by_id = {item["id"]: item for item in items}

    assert sum(1 for item in items if item["category"] == "reference") == 52
    assert sum(1 for item in items if item["category"] == "template") == 20
    assert sum(1 for item in items if item["category"] == "user") == 13

    assert by_id["fast-fire"]["category"] == "reference"
    assert by_id["fast-fire"]["fuels"] == ["wood"]
    assert by_id["fast-fire"]["roof_forms"] == ["vault"]
    assert by_id["fast-fire"]["chamber_count"] == 1
    assert by_id["fast-fire"]["target_cone"] == "10"

    assert by_id["template-round-electric"]["category"] == "template"
    assert by_id["template-round-electric"]["fuels"] == ["electric"]
    assert by_id["template-round-electric"]["roof_forms"] == ["flat"]
    assert by_id["template-round-electric"]["target_cone"] == "8"

    assert by_id["example-olsen-two-chamber"]["category"] == "user"
    assert by_id["example-olsen-two-chamber"]["chamber_count"] == 2

    for item_id, expected_path in (
        ("fast-fire", FAST_FIRE),
        ("template-round-electric", TEMPLATE_ELECTRIC),
        ("example-olsen-two-chamber", DESIGN2 / "example-olsen-two-chamber.yaml"),
    ):
        detail = await v2_client.get(f"/api/v2/catalog/{item_id}")
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["id"] == item_id
        assert body["source"] == expected_path.read_text(encoding="utf-8")

    assert (await v2_client.get("/api/v2/catalog/does-not-exist")).status_code == 404
    for bad_id in (
        "..",
        "..%2Ffast-fire",
        "..%5Cfast-fire",
        "fast-fire%00",
        "nested/fast-fire",
    ):
        traversal = await v2_client.get(f"/api/v2/catalog/{bad_id}")
        assert traversal.status_code in (404, 422), (bad_id, traversal.status_code)

    # Custom directory edge cases: non-dict YAML, cycles, readings, during-stage fallback cone
    d2 = tmp_path / "custom" / "design2"
    d2.mkdir(parents=True)
    (d2 / "not-a-dict.yaml").write_text("- just\n- a list\n", encoding="utf-8")
    (d2 / "cycle-a.yaml").write_text("schema: 2\nmode: user\nfollows: cycle-b\n", encoding="utf-8")
    (d2 / "cycle-b.yaml").write_text("schema: 2\nmode: user\nfollows: cycle-a\n", encoding="utf-8")
    (d2 / "missing-parent.yaml").write_text(
        "schema: 2\nmode: user\nfollows: nope\n", encoding="utf-8"
    )
    (d2 / "bad-parent-follow.yaml").write_text(
        "schema: 2\nmode: user\nfollows: not-a-dict\nfiring: {draft: {kinds: [down]}}\n",
        encoding="utf-8",
    )
    (d2 / "readings-item.yaml").write_text(
        """schema: 2
mode: user
parts:
  ignored: not-a-dict
  c1: {kind: chamber}
  f1:
    kind: fuel
    fuel:
      readings:
      - {id: r1, value: coal}
      - {id: r2, taken: true, value: wood}
  f2:
    kind: fuel
    fuel:
      readings:
      - {id: r0}
      - {id: r1, value: gas}
  f3:
    kind: fuel
    fuel:
      readings: not-a-list
  r1:
    kind: roof
    form: vault
firing:
  targets:
    ignored: not-a-dict
    stage1:
      during: warm
      cone:
        readings:
        - {id: a, value: "06"}
    stage2:
      during: soak
      cone: "04"
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "custom"))
    custom_list = await v2_client.get("/api/v2/catalog")
    assert custom_list.status_code == 200
    custom_by_id = {entry["id"]: entry for entry in custom_list.json()}
    assert "not-a-dict" not in custom_by_id
    assert custom_by_id["bad-parent-follow"]["target_cone"] is None
    assert custom_by_id["readings-item"]["fuels"] == ["wood", "gas", "f3"]
    assert custom_by_id["readings-item"]["roof_forms"] == ["vault"]
    assert custom_by_id["readings-item"]["target_cone"] == "06"
    assert (await v2_client.get("/api/v2/catalog/not-a-dict")).status_code == 404

    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    assert (await v2_client.get("/api/v2/catalog")).json() == []
    assert (await v2_client.get("/api/v2/catalog/fast-fire")).status_code == 404


async def test_v2_catalog_caches_and_refreshes_on_change(
    v2_client: httpx.AsyncClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    d2 = tmp_path / "cached" / "design2"
    d2.mkdir(parents=True)
    (d2 / "a.yaml").write_text("schema: 2\nname: First Kiln\nmode: user\n", encoding="utf-8")
    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "cached"))

    first = await v2_client.get("/api/v2/catalog")
    second = await v2_client.get("/api/v2/catalog")
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()

    (d2 / "b.yaml").write_text("schema: 2\nname: Second Kiln\nmode: user\n", encoding="utf-8")
    updated = await v2_client.get("/api/v2/catalog")
    assert updated.status_code == 200
    assert [item["id"] for item in updated.json()] == ["a", "b"]


async def test_v2_geometry_returns_preview_and_rejects_invalid(
    v2_client: httpx.AsyncClient,
) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")
    resp = await v2_client.post("/api/v2/geometry", json={"source": fast_src})
    assert resp.status_code == 200, resp.text
    preview = schemas.V2GeometryPreview.model_validate(resp.json())
    assert preview.id == "fast-fire"
    assert preview.units == "m"
    assert preview.plan_bounds is not None
    assert preview.section_bounds is not None
    assert len(preview.chambers) == 1
    assert len(preview.roofs) == 1
    assert len(preview.fireboxes) == 2
    assert len(preview.bag_walls) == 4
    assert len(preview.chimneys) == 1
    assert preview.dimensions

    # JSON document input with follows:
    tmpl_doc = read_yaml(TEMPLATE_ELECTRIC.read_text(encoding="utf-8"))
    tmpl_resp = await v2_client.post("/api/v2/geometry", json={"document": tmpl_doc})
    assert tmpl_resp.status_code == 200, tmpl_resp.text
    tmpl_preview = schemas.V2GeometryPreview.model_validate(tmpl_resp.json())
    assert tmpl_preview.chambers[0].plan == "polygon"
    assert tmpl_preview.chambers[0].sides == 12

    bad_schema = await v2_client.post("/api/v2/geometry", json={"source": "schema: 2\nname: bad\n"})
    assert bad_schema.status_code == 422
    assert bad_schema.json()["detail"]


async def test_v2_bom_checks_and_plan_endpoints(v2_client: httpx.AsyncClient) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")

    bom_resp = await v2_client.post("/api/v2/bom", json={"source": fast_src})
    assert bom_resp.status_code == 200, bom_resp.text
    bom = schemas.V2BomResponse.model_validate(bom_resp.json())
    assert bom.id == "fast-fire"
    assert bom.total_bricks > 0
    assert bom.total_bricks_with_waste >= bom.total_bricks
    assert bom.totals_by_material
    assert bom.steps
    assert bom.exact_cad_bom is None

    # include_cad=True delegates to cad_bom_overlay_for_spec (both None and overlay paths).
    from unittest.mock import patch

    from kilndesigner.resolved.bom_bridge import (
        CadMasonrySummary,
        ExactCadBomOverlay,
    )

    sample_overlay = ExactCadBomOverlay(
        model_id="olsen-fast-fire",
        kind="fast-fire",
        part_count=120,
        total_volume_m3=0.42,
        masonry=CadMasonrySummary(
            whole_bricks=100,
            cut_bricks=15,
            special_bricks=5,
            castable_parts=0,
            gaskets=0,
            total_masonry_parts=120,
            counts_by_kind={"brick": 100},
        ),
        steel_cut_list=(),
        door_hardware=(),
        plumbing_train=(),
        delta=None,
    )
    with patch("kilndesigner_api.routes.cad_bom_overlay_for_spec", return_value=sample_overlay):
        cad_bom_resp = await v2_client.post(
            "/api/v2/bom", json={"source": fast_src, "include_cad": True}
        )
    assert cad_bom_resp.status_code == 200, cad_bom_resp.text
    cad_bom = schemas.V2BomResponse.model_validate(cad_bom_resp.json())
    assert cad_bom.exact_cad_bom is not None
    assert cad_bom.exact_cad_bom.model_id == "olsen-fast-fire"

    with patch("kilndesigner_api.routes.cad_bom_overlay_for_spec", return_value=None):
        no_cad_resp = await v2_client.post(
            "/api/v2/bom", json={"source": fast_src, "include_cad": True}
        )
    assert no_cad_resp.status_code == 200, no_cad_resp.text
    assert schemas.V2BomResponse.model_validate(no_cad_resp.json()).exact_cad_bom is None

    checks_resp = await v2_client.post("/api/v2/checks", json={"source": fast_src})
    assert checks_resp.status_code == 200, checks_resp.text
    checks = schemas.V2ChecksResponse.model_validate(checks_resp.json())
    assert checks.id == "fast-fire"
    assert isinstance(checks.findings, list)

    svg_resp = await v2_client.post("/api/v2/plan/svg", json={"source": fast_src})
    assert svg_resp.status_code == 200, svg_resp.text
    assert svg_resp.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in svg_resp.text

    html_resp = await v2_client.post("/api/v2/plan/html", json={"source": fast_src})
    assert html_resp.status_code == 200, html_resp.text
    assert html_resp.headers["content-type"].startswith("text/html")
    assert "Olsen fast-fire wood kiln" in html_resp.text
    assert "<svg" in html_resp.text

    for ep in ("/api/v2/bom", "/api/v2/checks", "/api/v2/plan/svg", "/api/v2/plan/html"):
        bad = await v2_client.post(ep, json={"source": "schema: 2\nname: bad\n"})
        assert bad.status_code == 422, ep

    # Resolved geometry preview + SVG/DXF/HTML with architectural choices & walls
    bidai_src = (
        Path(__file__).resolve().parents[2] / "examples" / "design2" / "bidai.yaml"
    ).read_text(encoding="utf-8")
    res_geom = await v2_client.post("/api/v2/geometry", json={"source": bidai_src, "resolve": True})
    assert res_geom.status_code == 200, res_geom.text
    res_preview = schemas.V2GeometryPreview.model_validate(res_geom.json())
    assert len(res_preview.chambers) == 3
    assert res_preview.walls
    assert res_preview.substructures
    assert res_preview.chosen_summary

    svg_res = await v2_client.post("/api/v2/plan/svg", json={"source": bidai_src, "resolve": True})
    assert svg_res.status_code == 200
    assert "hatch-brick" in svg_res.text
    dxf_res = await v2_client.post(
        "/api/v2/plan/dxf", json={"source": bidai_src, "units": "metric", "resolve": True}
    )
    assert dxf_res.status_code == 200
    assert "SUBSTRUCTURE" in dxf_res.text


async def test_v2_hardware_dxf_and_builder_endpoints(v2_client: httpx.AsyncClient) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")

    hw_resp = await v2_client.post("/api/v2/hardware", json={"source": fast_src})
    assert hw_resp.status_code == 200, hw_resp.text
    hw = schemas.V2HardwareResponse.model_validate(hw_resp.json())
    assert hw.id == "fast-fire"
    assert hw.steel is not None

    dxf_resp = await v2_client.post(
        "/api/v2/plan/dxf",
        json={"source": fast_src, "units": "imperial"},
    )
    assert dxf_resp.status_code == 200, dxf_resp.text
    assert dxf_resp.headers["content-type"].startswith("application/dxf")
    assert "AC1009" in dxf_resp.text
    assert "EOF" in dxf_resp.text

    extract_resp = await v2_client.post("/api/v2/builder/extract", json={"source": fast_src})
    assert extract_resp.status_code == 200, extract_resp.text
    draft = schemas.V2BuilderDraft.model_validate(extract_resp.json())
    assert draft.wall_layers

    render_resp = await v2_client.post("/api/v2/builder/render", json=draft.model_dump())
    assert render_resp.status_code == 200, render_resp.text
    rendered = schemas.V2BuilderRenderResponse.model_validate(render_resp.json())
    assert "schema: 2" in rendered.source

    check_roundtrip = await v2_client.post("/api/v2/check", json={"source": rendered.source})
    assert check_roundtrip.status_code == 200, check_roundtrip.text

    for ep in ("/api/v2/hardware", "/api/v2/plan/dxf", "/api/v2/builder/extract"):
        bad = await v2_client.post(ep, json={"source": "schema: 2\nname: bad\n"})
        assert bad.status_code == 422, ep


async def test_v2_phase_g_bricks_schedule_and_engineering_endpoints(
    v2_client: httpx.AsyncClient,
) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")

    bricks_resp = await v2_client.post("/api/v2/bricks", json={"source": fast_src})
    assert bricks_resp.status_code == 200, bricks_resp.text
    bricks = schemas.V2BrickScheduleResponse.model_validate(bricks_resp.json())
    assert bricks.id == "fast-fire"
    assert bricks.arches
    assert bricks.mortar.brick_count > 0

    presets_resp = await v2_client.get("/api/v2/schedules/presets")
    assert presets_resp.status_code == 200, presets_resp.text
    presets = [schemas.V2SchedulePreset.model_validate(p) for p in presets_resp.json()]
    assert any(p.id == "glaze_cone_10_reduction" for p in presets)

    sched_resp = await v2_client.post(
        "/api/v2/schedule",
        json={"preset": "bisque_cone_06", "source": fast_src},
    )
    assert sched_resp.status_code == 200, sched_resp.text
    sched = schemas.V2ScheduleResponse.model_validate(sched_resp.json())
    assert sched.schedule.peak_temp_c == pytest.approx(998.0)
    assert "KILN CONTROLLER PROGRAM" in sched.schedule.controller_program
    assert sched.furniture is not None
    assert sched.furniture.total_shelves >= 0

    custom_sched_resp = await v2_client.post(
        "/api/v2/schedule",
        json={
            "name": "Custom Ramp",
            "segments": [{"label": "Heat", "target_temp_c": 600.0, "rate_c_per_hr": 100.0}],
        },
    )
    assert custom_sched_resp.status_code == 200, custom_sched_resp.text
    assert custom_sched_resp.json()["furniture"] is None

    bad_preset = await v2_client.post("/api/v2/schedule", json={"preset": "does_not_exist"})
    assert bad_preset.status_code == 422

    bad_seg = await v2_client.post(
        "/api/v2/schedule",
        json={"segments": [{"label": "Bad", "target_temp_c": 600.0, "rate_c_per_hr": 0.0}]},
    )
    assert bad_seg.status_code == 422

    eng_resp = await v2_client.post("/api/v2/engineering", json={"source": fast_src})
    assert eng_resp.status_code == 200, eng_resp.text
    eng = schemas.V2EngineeringResponse.model_validate(eng_resp.json())
    assert eng.id == "fast-fire"
    assert isinstance(eng.check_sheets, list)
    assert all(cs.status != "error" for cs in eng.check_sheets)

    checks_resp = await v2_client.post("/api/v2/checks", json={"source": fast_src})
    assert checks_resp.status_code == 200, checks_resp.text
    checks = schemas.V2ChecksResponse.model_validate(checks_resp.json())
    assert isinstance(checks.sheets, list)

    for ep in ("/api/v2/bricks", "/api/v2/engineering"):
        bad = await v2_client.post(ep, json={"source": "schema: 2\nname: bad\n"})
        assert bad.status_code == 422, ep


async def test_v2_resolved_cad_endpoint(v2_client: httpx.AsyncClient) -> None:
    tmpl_src = TEMPLATE_ELECTRIC.read_text(encoding="utf-8")

    cad_resp = await v2_client.post(
        "/api/v2/resolved-cad",
        json={"source": tmpl_src, "tolerance_mm": 8.0},
    )
    assert cad_resp.status_code == 200, cad_resp.text
    cad = schemas.V2ResolvedCadResponse.model_validate(cad_resp.json())
    assert cad.part_count > 0
    assert cad.mesh.part_count > 0
    assert "<svg" in cad.sheet_svg
    assert cad.bom.totals.part_count > 0
    assert len(cad.snapping_notes) > 0

    bad = await v2_client.post(
        "/api/v2/resolved-cad",
        json={"source": "schema: 2\nname: bad\n", "tolerance_mm": 8.0},
    )
    assert bad.status_code == 422

    # tolerance_mm floor raised to 2.0
    too_fine = await v2_client.post(
        "/api/v2/resolved-cad",
        json={"source": tmpl_src, "tolerance_mm": 0.5},
    )
    assert too_fine.status_code == 422


async def test_public_launch_security_headers_slug_alias_and_compute_limiter(
    v2_client: httpx.AsyncClient,
) -> None:
    fast_src = FAST_FIRE.read_text(encoding="utf-8")

    # Standalone HTML/SVG endpoints carry strict sandbox CSP
    svg_resp = await v2_client.post("/api/v2/plan/svg", json={"source": fast_src})
    assert svg_resp.status_code == 200
    assert "default-src 'none'" in svg_resp.headers["content-security-policy"]

    html_resp = await v2_client.post("/api/v2/plan/html", json={"source": fast_src})
    assert html_resp.status_code == 200
    assert "default-src 'none'" in html_resp.headers["content-security-policy"]
    assert "Safety, Codes &amp; Refractory Handling Notice" in html_resp.text

    # Alias/anchor YAML rejected by _is_v2_input before validation
    alias_resp = await v2_client.post(
        "/api/designs/check", json={"source": "schema: 2\na: &x [1]\nb: *x\n"}
    )
    assert alias_resp.status_code == 422

    # follows: traversal rejected cleanly with 422 and no host path leak
    trav_resp = await v2_client.post(
        "/api/v2/check", json={"source": "schema: 2\nname: x\nmode: user\nfollows: ../secret\n"}
    )
    assert trav_resp.status_code == 422
    assert "invalid follows design name" in str(trav_resp.json())

    # Unicode/quoted spec_id produces header-safe ASCII Content-Disposition filename
    from kilndesigner_api.routes import _ascii_filename_slug  # pyright: ignore[reportPrivateUsage]

    assert _ascii_filename_slug('Kiln "Δ10" / test') == "Kiln-10-test"
    assert _ascii_filename_slug('"""') == "kiln"

    # Compute rate limiter enforces 429 on heavy anonymous POST endpoints
    app_state = create_app(Settings(compute_rate_limit_max=1))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_state), base_url="http://test"
    ) as limited:
        first_syn = await limited.post(
            "/api/v2/synthesize",
            json={"ware_volume_l": 100.0, "target_cone": "10", "run_firing": False},
        )
        assert first_syn.status_code == 200
        second_syn = await limited.post(
            "/api/v2/synthesize",
            json={"ware_volume_l": 100.0, "target_cone": "10", "run_firing": False},
        )
        assert second_syn.status_code == 429

        # Mesh tolerance floor >= 2.0
        bad_mesh = await limited.get("/api/v2/resolved/skutt-km-1227-3/mesh?tolerance_mm=1.0")
        assert bad_mesh.status_code == 422
