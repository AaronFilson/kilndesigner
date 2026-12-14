"""Tests for ``kilndesigner.resolved.surface`` adapter exposing the 6 CAD models."""

from __future__ import annotations

import json

import pytest

from kilndesigner.resolved.surface import (
    RESOLVED_TO_DESIGN2,
    list_resolved_models,
    resolved_detail,
    resolved_mesh_3d,
    resolved_sheet_svg,
)


def test_list_and_detail_resolved_models() -> None:
    items = list_resolved_models()
    assert len(items) == len(RESOLVED_TO_DESIGN2)
    ids = {it["id"] for it in items}
    assert ids == set(RESOLVED_TO_DESIGN2)
    assert "bidai" in ids

    detail = resolved_detail("kahler-salt")
    assert detail["id"] == "kahler-salt"
    assert detail["design2_id"] == "kahler-salt"
    assert detail["part_count"] > 10
    assert detail["total_volume_m3"] > 0.0
    assert len(detail["values"]) > 5
    json.dumps(detail, allow_nan=False)


def test_resolved_mesh_3d_and_sheet_svg() -> None:
    mesh1 = resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=6.0)
    mesh2 = resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=6.0)
    assert mesh1 is mesh2
    assert mesh1["units"] == "m"
    assert mesh1["part_count"] > 5
    first_part = mesh1["parts"][0]
    assert len(first_part["positions"]) >= 9
    assert len(first_part["indices"]) >= 3
    json.dumps(mesh1, allow_nan=False)

    svg = resolved_sheet_svg("skutt-km-1227-3")
    assert "<svg" in svg


def test_resolved_surface_rejects_invalid_ids() -> None:
    with pytest.raises(FileNotFoundError):
        resolved_detail("../escape")
    with pytest.raises(FileNotFoundError):
        resolved_detail("does-not-exist")
