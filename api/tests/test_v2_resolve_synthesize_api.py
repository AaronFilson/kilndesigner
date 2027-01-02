"""API tests for explicit-choice resolution, reference facts, synthesis, and resolved CAD."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from kilndesigner_api.main import create_app

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).parents[2] / "examples"


@pytest.fixture
async def v2_client() -> AsyncIterator[httpx.AsyncClient]:
    app = create_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://test") as c:
        yield c


async def test_v2_design_and_geometry_with_resolve(v2_client: httpx.AsyncClient) -> None:
    fast = (EXAMPLES / "archive" / "design2" / "fast-fire.yaml").read_text(encoding="utf-8")

    # Strict default still reports missing heating value when running transient firing
    strict_res = await v2_client.post("/api/v2/design", json={"source": fast, "run_firing": True})
    assert strict_res.status_code == 200, strict_res.text
    strict_data = strict_res.json()
    assert strict_data["resolved"] is False
    assert strict_data.get("firing_summary") is None

    # Explicit resolution fills documented gaps, runs firing, scores benchmarks, and maps cones
    res = await v2_client.post(
        "/api/v2/design",
        json={"source": fast, "resolve": True, "run_firing": True, "firing_limit_s": 1800.0},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["resolved"] is True
    assert data["statics"]["all_stand"] is True
    assert data["choices"]
    assert data["benchmarks"]
    assert data["spatial_cones"] is not None
    assert data["firing_summary"] is not None
    assert data["firing_series"]


async def test_v2_reference_facts_and_synthesize_endpoints(v2_client: httpx.AsyncClient) -> None:
    ref = await v2_client.get("/api/v2/reference/fast-fire")
    assert ref.status_code == 200, ref.text
    ref_data = ref.json()
    assert ref_data["id"] == "fast-fire"
    assert ref_data["citation"]
    assert ref_data["facts"]
    assert any(k.startswith(("chamber.", "heat.")) for k in ref_data["facts"])
    assert "olsen-fast-fire" in ref_data["resolved_cad_ids"]

    elec_ref = await v2_client.get("/api/v2/reference/example-round-electric")
    assert elec_ref.status_code == 200, elec_ref.text
    assert "skutt-km-1227-3" in elec_ref.json()["resolved_cad_ids"]

    missing_ref = await v2_client.get("/api/v2/reference/does-not-exist-kiln")
    assert missing_ref.status_code == 404

    synth = await v2_client.post(
        "/api/v2/synthesize",
        json={
            "ware_volume_l": 180.0,
            "target_cone": "6",
            "fuel_kind": "electric",
            "draft_kind": "none",
            "atmosphere": "oxidation",
            "name": "API Electric Kiln",
            "run_firing": False,
        },
    )
    assert synth.status_code == 200, synth.text
    sdata = synth.json()
    assert sdata["name"] == "API Electric Kiln"
    assert "schema: 2" in sdata["yaml_text"]
    assert sdata["report"]["statics"]["all_stand"] is True
    assert len(sdata["precedents"]) == 3
    assert sdata["design_rationale"]


async def test_v2_resolved_cad_endpoints(
    v2_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from kilndesigner.resolved.surface import RESOLVED_TO_DESIGN2

    listing = await v2_client.get("/api/v2/resolved")
    assert listing.status_code == 200, listing.text
    items = listing.json()
    assert len(items) == len(RESOLVED_TO_DESIGN2)
    assert any(item["id"] == "bidai" for item in items)
    by_id = {item["id"]: item for item in items}
    assert by_id["kahler-salt"]["figure_count"] >= 1

    kahler = await v2_client.get("/api/v2/resolved/kahler-salt")
    assert kahler.status_code == 200, kahler.text
    kd = kahler.json()
    assert kd["figures"]
    assert kd["questions"]
    assert kd["unmodeled"]

    detail = await v2_client.get("/api/v2/resolved/skutt-km-1227-3")
    assert detail.status_code == 200, detail.text
    d = detail.json()
    assert d["id"] == "skutt-km-1227-3"
    assert d["part_count"] > 0
    assert d["values"]

    synth_elec = await v2_client.post(
        "/api/v2/synthesize/resolved",
        params={"tolerance_mm": 8.0},
        json={
            "ware_volume_l": 180.0,
            "target_cone": "6",
            "fuel_kind": "electric",
            "draft_kind": "none",
            "atmosphere": "oxidation",
            "name": "API CAD Electric",
            "run_firing": False,
        },
    )
    assert synth_elec.status_code == 200, synth_elec.text
    se = synth_elec.json()
    assert se["kind"] == "box-electric"
    assert se["part_count"] > 40
    assert se["mesh"]["parts"]
    assert "<svg" in se["sheet_svg"]

    synth_gas = await v2_client.post(
        "/api/v2/synthesize/resolved",
        params={"tolerance_mm": 8.0},
        json={
            "ware_volume_l": 320.0,
            "target_cone": "10",
            "fuel_kind": "propane",
            "draft_kind": "crossdraft",
            "atmosphere": "reduction",
            "name": "API CAD Crossdraft",
            "run_firing": False,
        },
    )
    assert synth_gas.status_code == 200, synth_gas.text
    sg = synth_gas.json()
    assert sg["kind"] == "crossdraft"
    assert sg["part_count"] > 40
    assert "schema: 3" in sg["yaml_text"]

    mesh = await v2_client.get(
        "/api/v2/resolved/skutt-km-1227-3/mesh", params={"tolerance_mm": 6.0}
    )
    assert mesh.status_code == 200, mesh.text
    m = mesh.json()
    assert m["id"] == "skutt-km-1227-3"
    assert m["parts"]

    svg = await v2_client.get("/api/v2/resolved/skutt-km-1227-3/sheet.svg")
    assert svg.status_code == 200, svg.text
    assert "<svg" in svg.text

    bom = await v2_client.get("/api/v2/resolved/skutt-km-1227-3/bom")
    assert bom.status_code == 200, bom.text
    bom_data = bom.json()
    assert bom_data["id"] == "skutt-km-1227-3"
    assert bom_data["totals"]["part_count"] > 50
    assert bom_data["totals"]["masonry_parts"] > 50
    assert bom_data["rows"]

    dxf_imp = await v2_client.get("/api/v2/resolved/skutt-km-1227-3/plan.dxf")
    assert dxf_imp.status_code == 200, dxf_imp.text
    assert dxf_imp.headers["content-type"] == "application/dxf"
    assert "AC1009" in dxf_imp.text
    assert "PLAN CUT (in)" in dxf_imp.text

    dxf_met = await v2_client.get(
        "/api/v2/resolved/skutt-km-1227-3/plan.dxf", params={"units": "metric"}
    )
    assert dxf_met.status_code == 200, dxf_met.text
    assert "PLAN CUT (mm)" in dxf_met.text

    bad_synth = await v2_client.post(
        "/api/v2/synthesize/resolved",
        json={
            "ware_volume_l": 320.0,
            "target_cone": "10",
            "fuel_kind": "propane",
            "draft_kind": "crossdraft",
            "atmosphere": "reduction",
            "target_firing_hours": 400.0,
            "run_firing": False,
        },
    )
    assert bad_synth.status_code == 422

    # Reference path oracle returns 404 identically for traversal attempts
    assert (await v2_client.get("/api/v2/reference/..%5c..%5ccompose")).status_code == 404

    assert (await v2_client.get("/api/v2/resolved/no-such-model")).status_code == 404
    missing_detail = (await v2_client.get("/api/v2/resolved/no-such-model")).json()["detail"]
    assert missing_detail == "no such resolved model"
    assert (await v2_client.get("/api/v2/resolved/no-such-model/mesh")).status_code == 404
    assert (await v2_client.get("/api/v2/resolved/no-such-model/sheet.svg")).status_code == 404
    assert (await v2_client.get("/api/v2/resolved/no-such-model/bom")).status_code == 404
    assert (await v2_client.get("/api/v2/resolved/no-such-model/plan.dxf")).status_code == 404

    monkeypatch.setenv("KILNDESIGNER_EXAMPLES", str(tmp_path / "missing"))
    from kilndesigner.resolved.surface import default_resolved_dir

    assert default_resolved_dir() == tmp_path / "missing" / "resolved"
    empty_listing = await v2_client.get("/api/v2/resolved")
    assert empty_listing.status_code == 200
    assert empty_listing.json() == []
    monkeypatch.delenv("KILNDESIGNER_EXAMPLES", raising=False)
    assert default_resolved_dir().name == "resolved"


async def test_schema3_first_class_api_and_tasks(
    v2_client: httpx.AsyncClient, tmp_path: Path
) -> None:
    from kilndesigner_api import routes, schemas, tasks

    resolved_src = (EXAMPLES / "resolved" / "skutt-km-1227-3.yaml").read_text(encoding="utf-8")
    ver, name, doc, src, key = routes.read_design(schemas.DesignInput(source=resolved_src))
    assert ver == 3
    assert name == "Skutt KM-1227-3"
    assert doc["schema"] == 3
    assert src == resolved_src
    assert key

    out_files, _ = tasks._build_v2_files(  # pyright: ignore[reportPrivateUsage]
        resolved_src, tmp_path / "build-s3"
    )
    assert "v2-report.json" in out_files

    des_resp = await v2_client.post("/api/v2/design", json={"source": resolved_src})
    assert des_resp.status_code == 200, des_resp.text

    bom_resp = await v2_client.post(
        "/api/v2/bom", json={"source": resolved_src, "include_cad": False}
    )
    assert bom_resp.status_code == 200, bom_resp.text
    assert bom_resp.json()["total_bricks"] > 0

    bad_s3 = await v2_client.post("/api/v2/design", json={"source": "schema: 3\nname: bad\n"})
    assert bad_s3.status_code == 422

    cad_ok = await v2_client.post(
        "/api/v2/resolved-cad", json={"source": resolved_src, "tolerance_mm": 8.0}
    )
    assert cad_ok.status_code == 200, cad_ok.text
    assert cad_ok.json()["part_count"] > 0

    cad_malformed = await v2_client.post(
        "/api/v2/resolved-cad", json={"source": "name: [unclosed\n"}
    )
    assert cad_malformed.status_code == 422

    cad_legacy = await v2_client.post(
        "/api/v2/resolved-cad",
        json={"source": "name: Legacy v1 kiln\nchamber:\n  width: 22.5 in\n"},
    )
    assert cad_legacy.status_code == 422

    cad_bad_s3 = await v2_client.post(
        "/api/v2/resolved-cad", json={"source": "schema: 3\nname: bad\n"}
    )
    assert cad_bad_s3.status_code == 422

    from fastapi import HTTPException
    from starlette.requests import Request as StarletteRequest

    app = create_app()

    async def _disconnect_receive() -> dict[str, str]:
        return {"type": "http.disconnect"}

    disc_req = StarletteRequest(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v2/resolved-cad",
            "headers": [],
            "client": ("127.0.0.1", 12345),
            "app": app,
        },
        receive=_disconnect_receive,
    )
    with pytest.raises(HTTPException) as exc_info:
        await routes.post_v2_resolved_cad(
            schemas.V2ResolvedCadRequest(source=resolved_src), disc_req
        )
    assert exc_info.value.status_code == 499
