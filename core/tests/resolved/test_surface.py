"""Tests for ``kilndesigner.resolved.surface`` adapter exposing the schema: 3 CAD models."""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from kilndesigner.resolved import surface
from kilndesigner.resolved.surface import (
    RESOLVED_TO_DESIGN2,
    clear_resolved_caches,
    default_resolved_cache_dir,
    default_resolved_dir,
    list_resolved_models,
    prewarm_model,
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
    assert "kawaii" in ids
    assert "fujiwara-bizen" in ids

    detail = resolved_detail("kahler-salt")
    assert detail["id"] == "kahler-salt"
    assert detail["design2_id"] == "kahler-salt"
    assert detail["part_count"] > 10
    assert detail["total_volume_m3"] > 0.0
    assert len(detail["values"]) > 5
    json.dumps(detail, allow_nan=False)
    # In-memory detail cache hit
    assert resolved_detail("kahler-salt") is detail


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
    assert resolved_sheet_svg("skutt-km-1227-3") is svg


def test_resolved_surface_rejects_invalid_ids() -> None:
    with pytest.raises(FileNotFoundError):
        resolved_detail("../escape")
    with pytest.raises(FileNotFoundError):
        resolved_detail("does-not-exist")


def test_resolved_disk_cache_and_prewarm_skip_opencascade(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    resolved_root = tmp_path / "resolved"
    resolved_root.mkdir()
    src = default_resolved_dir() / "skutt-km-1227-3.yaml"
    (resolved_root / "skutt-km-1227-3.yaml").write_text(
        src.read_text(encoding="utf-8"), encoding="utf-8"
    )
    assert default_resolved_cache_dir(resolved_root) is None
    cache_dir = resolved_root / ".cache"

    summary = prewarm_model(
        "skutt-km-1227-3",
        resolved_dir=resolved_root,
        cache_dir=cache_dir,
        tolerances=(4.0,),
    )
    assert summary["id"] == "skutt-km-1227-3"
    assert summary["part_count"] > 5
    assert default_resolved_cache_dir(resolved_root) == cache_dir

    monkeypatch.setenv("KILNDESIGNER_RESOLVED_CACHE", str(cache_dir))
    assert default_resolved_cache_dir(resolved_root) == cache_dir

    clear_resolved_caches()

    def _fail_occt(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("OpenCascade build should not run on a pre-warmed disk cache hit")

    monkeypatch.setattr(surface, "_load_or_build_solid", _fail_occt)
    detail = resolved_detail("skutt-km-1227-3", resolved_dir=resolved_root)
    mesh = resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=4.0, resolved_dir=resolved_root)
    svg = resolved_sheet_svg("skutt-km-1227-3", resolved_dir=resolved_root)
    assert detail["part_count"] == summary["part_count"]
    assert mesh["part_count"] > 5
    assert "<svg" in svg


def test_single_flight_concurrent_solid_and_bounded_eviction(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from kilndesigner.resolved import build as resolved_build

    clear_resolved_caches()
    real_kind_of = resolved_build.kind_of
    build_calls = 0
    count_lock = threading.Lock()

    def _counting_kind_of(kiln: object) -> object:
        kind = real_kind_of(kiln)  # type: ignore[arg-type]
        real_solid = kind.solid

        class _KindProxy:
            def __getattr__(self, name: str) -> object:
                return getattr(kind, name)

            def solid(self, k: object) -> object:
                nonlocal build_calls
                with count_lock:
                    build_calls += 1
                time.sleep(0.05)
                return real_solid(k)

        return _KindProxy()

    monkeypatch.setattr(resolved_build, "kind_of", _counting_kind_of)
    no_cache = tmp_path / "ro-cache"

    # Two concurrent callers per endpoint wait behind _OCCT_LOCK, exercising both
    # single-flight solid reuse and post-lock cache hits (lines 169, 232, 315).
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        f1a = pool.submit(resolved_detail, "skutt-km-1227-3", cache_dir=no_cache)
        f1b = pool.submit(resolved_detail, "skutt-km-1227-3", cache_dir=no_cache)
        f2a = pool.submit(resolved_mesh_3d, "skutt-km-1227-3", 6.0, None, cache_dir=no_cache)
        f2b = pool.submit(resolved_mesh_3d, "skutt-km-1227-3", 6.0, None, cache_dir=no_cache)
        f3a = pool.submit(resolved_sheet_svg, "skutt-km-1227-3", None, cache_dir=no_cache)
        f3b = pool.submit(resolved_sheet_svg, "skutt-km-1227-3", None, cache_dir=no_cache)
        assert f1a.result()["id"] == f1b.result()["id"] == "skutt-km-1227-3"
        assert f2a.result()["id"] == f2b.result()["id"] == "skutt-km-1227-3"
        assert "<svg" in f3a.result()
        assert "<svg" in f3b.result()

    assert build_calls == 1

    # Sequentially building 3 distinct models keeps _SOLID_CACHE bounded to _MAX_SOLID_CACHE (2)
    resolved_detail("kahler-salt", cache_dir=no_cache)
    resolved_detail("olsen-fast-fire", cache_dir=no_cache)
    assert len(surface._SOLID_CACHE) <= 2  # pyright: ignore[reportPrivateUsage]


def test_resolved_mesh_handles_empty_and_tuple_vertices(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clear_resolved_caches()

    def _fake_load(
        verts_tris: list[tuple[list[object], list[tuple[int, int, int]]]],
    ) -> tuple[Any, Any, Any]:
        class _DummyBody:
            def __init__(self, vt: tuple[list[object], list[tuple[int, int, int]]]) -> None:
                self._vt = vt

            def tessellate(self, _tol: float) -> tuple[list[object], list[tuple[int, int, int]]]:
                return self._vt

        parts = [
            SimpleNamespace(name=f"p{i}", kind="wall", material="brick", solid=_DummyBody(vt))
            for i, vt in enumerate(verts_tris)
        ]
        return SimpleNamespace(name="Dummy"), None, SimpleNamespace(parts=parts)

    def _empty_load(_path: Path, _mtime: int) -> tuple[Any, Any, Any]:
        return _fake_load([([], [])])

    def _tuple_load(_path: Path, _mtime: int) -> tuple[Any, Any, Any]:
        return _fake_load(
            [([(0.0, 0.0, 0.0), (1000.0, 0.0, 0.0), (0.0, 1000.0, 0.0)], [(0, 1, 2)])]
        )

    empty_cache = tmp_path / "empty-c"
    tuple_cache = tmp_path / "tuple-c"
    monkeypatch.setattr(surface, "_load_or_build_solid", _empty_load)
    empty_res = resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=5.0, cache_dir=empty_cache)
    assert empty_res["part_count"] == 0
    assert empty_res["bounds"] == {"min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 1.0]}

    clear_resolved_caches()
    monkeypatch.setattr(surface, "_load_or_build_solid", _tuple_load)
    tuple_res = resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=5.0, cache_dir=tuple_cache)
    assert tuple_res["part_count"] == 1
    assert tuple_res["bounds"] == {"min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 0.0]}
    clear_resolved_caches()


def test_prewarm_script_on_subset_directory(tmp_path: Path) -> None:
    path = Path(__file__).parents[3] / "scripts" / "prewarm_resolved.py"
    resolved_sub = tmp_path / "resolved"
    resolved_sub.mkdir()
    for name in ("skutt-km-1227-3.yaml", "kahler-salt.yaml"):
        src = default_resolved_dir() / name
        (resolved_sub / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, str(path), str(resolved_sub), str(resolved_sub / ".cache")],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[prewarm] 2 models cached" in proc.stdout

    files = list((resolved_sub / ".cache").glob("*"))
    assert any("skutt-km-1227-3-" in f.name and f.name.endswith("-detail.json") for f in files)
    assert any("kahler-salt-" in f.name and f.name.endswith("-mesh-4.json") for f in files)

    env_one = {**os.environ, "PREWARM_MODELS": "skutt-km-1227-3"}
    one_cache = tmp_path / "one_cache"
    one = subprocess.run(
        [sys.executable, str(path), str(resolved_sub), str(one_cache)],
        env=env_one,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[prewarm] 1 models cached" in one.stdout
    assert len(list(one_cache.glob("skutt-km-1227-3-*.json"))) == 3

    env_two_tol = {
        **os.environ,
        "PREWARM_MODELS": "skutt-km-1227-3",
        "PREWARM_TOLERANCES": "4.0,2.0",
    }
    two_cache = tmp_path / "two_cache"
    two = subprocess.run(
        [sys.executable, str(path), str(resolved_sub), str(two_cache)],
        env=env_two_tol,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[prewarm] 1 models cached" in two.stdout
    assert len(list(two_cache.glob("skutt-km-1227-3-*.json"))) == 4
    assert len(list(one_cache.glob("skutt-km-1227-3-*.svg"))) == 1
    assert list(one_cache.glob("kahler-salt-*.json")) == []

    env_none = {**os.environ, "PREWARM_MODELS": "none"}
    none_cache = tmp_path / "none_cache"
    skip_proc = subprocess.run(
        [sys.executable, str(path), str(resolved_sub), str(none_cache)],
        env=env_none,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[prewarm] skipped" in skip_proc.stdout
    assert list(none_cache.glob("*")) == []

    bad = subprocess.run(
        [sys.executable, str(path), str(resolved_sub), str(tmp_path / "bad_cache")],
        env={**os.environ, "PREWARM_MODELS": "no-such-model"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 1
    assert "Unknown PREWARM_MODELS" in bad.stderr


def test_design3_surface_metadata() -> None:
    by_id = {it["id"]: it for it in list_resolved_models()}
    assert by_id["bidai"]["figure_count"] >= 5
    assert by_id["kawaii"]["figure_count"] >= 5
    assert by_id["fujiwara-bizen"]["figure_count"] >= 5
    for stem in (
        "kahler-salt",
        "meaders-groundhog",
        "olsen-50-car",
        "olsen-50-patent",
        "skutt-km-1227-3",
        "olsen-fast-fire",
    ):
        assert by_id[stem]["figure_count"] >= 1


@pytest.mark.parametrize(
    ("kiln_id", "expected_kind"),
    [("bidai", "climbing"), ("kawaii", "climbing"), ("fujiwara-bizen", "bizen")],
)
def test_design3_surface_detail_metadata(kiln_id: str, expected_kind: str) -> None:
    detail = resolved_detail(kiln_id)
    assert detail["kind"] == expected_kind
    assert len(detail["figures"]) >= 5
    assert len(detail["questions"]) >= 2
    assert len(detail["unmodeled"]) >= 1
    assert all("status" in v for v in detail["values"])
    assert any("band" in v or "courses" in v or "question" in v for v in detail["values"])
    json.dumps(detail, allow_nan=False)


def test_resolved_mesh_articulations_and_cache_default(tmp_path: Path) -> None:
    clear_resolved_caches()
    patent_mesh = resolved_mesh_3d("olsen-50-patent", tolerance_mm=8.0, cache_dir=tmp_path)
    patent_arts = patent_mesh["articulations"]
    assert len(patent_arts) == 1
    assert patent_arts[0]["mode"] == "hinge"
    assert patent_arts[0]["target"] == "door"
    assert patent_arts[0]["name_prefix"] == "door"
    assert patent_arts[0]["angle_deg"] == -105.0

    car_mesh = resolved_mesh_3d("olsen-50-car", tolerance_mm=8.0, cache_dir=tmp_path)
    car_arts = car_mesh["articulations"]
    assert {a.get("kind") or a.get("name_prefix") for a in car_arts} == {"door", "car deck"}
    assert all(a["mode"] == "translate" and a["offset"] == [0.0, -0.8, 0.0] for a in car_arts)

    ecar_mesh = resolved_mesh_3d("electric-car-45", tolerance_mm=8.0, cache_dir=tmp_path)
    assert ecar_mesh["articulations"] == [
        {"mode": "translate", "target": "door", "kind": "door", "offset": [0.0, -0.65, 0.0]}
    ]

    disk_file = next(tmp_path.glob("electric-car-45-*.json"))
    legacy = json.loads(disk_file.read_text(encoding="utf-8"))
    legacy.pop("articulations", None)
    disk_file.write_text(json.dumps(legacy), encoding="utf-8")
    clear_resolved_caches()
    reloaded = resolved_mesh_3d("electric-car-45", tolerance_mm=8.0, cache_dir=tmp_path)
    assert reloaded["articulations"] == []
    clear_resolved_caches()


def test_mesh_cache_tolerance_keying_and_lru_eviction(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clear_resolved_caches()
    monkeypatch.setattr(surface, "_MAX_MESH_CACHE", 2)
    m4 = resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=4.0, cache_dir=tmp_path)
    m8 = resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=8.0, cache_dir=tmp_path)
    assert m4 is not m8
    assert len(surface._MESH_CACHE) == 2  # pyright: ignore[reportPrivateUsage]

    # Adding a third entry evicts the least-recently-used key (4.0 mm)
    resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=6.0, cache_dir=tmp_path)
    assert len(surface._MESH_CACHE) == 2  # pyright: ignore[reportPrivateUsage]
    tols_cached = {k[1] for k in surface._MESH_CACHE}  # pyright: ignore[reportPrivateUsage]
    assert tols_cached == {8.0, 6.0}

    # KILNDESIGNER_CAD_CACHE_MAX overrides the in-memory cap
    monkeypatch.undo()
    monkeypatch.setenv("KILNDESIGNER_CAD_CACHE_MAX", "1")
    resolved_mesh_3d("skutt-km-1227-3", tolerance_mm=10.0, cache_dir=tmp_path)
    assert len(surface._MESH_CACHE) == 1  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setenv("KILNDESIGNER_CAD_CACHE_MAX", "bad")
    assert surface._effective_cache_max(12) == 12  # pyright: ignore[reportPrivateUsage]
    clear_resolved_caches()


def test_prewarm_persistent_cache_round_trip(tmp_path: Path) -> None:
    path = Path(__file__).parents[3] / "scripts" / "prewarm_resolved.py"
    resolved_sub = tmp_path / "resolved"
    resolved_sub.mkdir()
    src = default_resolved_dir() / "skutt-km-1227-3.yaml"
    (resolved_sub / "skutt-km-1227-3.yaml").write_text(
        src.read_text(encoding="utf-8"), encoding="utf-8"
    )
    persist_dir = tmp_path / "persist"
    cache_a = tmp_path / "cache_a"
    cache_b = tmp_path / "cache_b"
    env = {
        **os.environ,
        "PREWARM_MODELS": "skutt-km-1227-3",
        "PREWARM_TOLERANCES": "4.0",
        "PREWARM_PERSISTENT_CACHE": str(persist_dir),
    }
    first = subprocess.run(
        [sys.executable, str(path), str(resolved_sub), str(cache_a)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[prewarm] saved" in first.stdout

    second = subprocess.run(
        [sys.executable, str(path), str(resolved_sub), str(cache_b)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[prewarm] restored" in second.stdout
    assert len(list(cache_b.glob("skutt-km-1227-3-*.json"))) == 3
    assert len(list(cache_b.glob("skutt-km-1227-3-*.svg"))) == 1


def test_list_cache_bom_dxf_disk_cache_and_non_canonical_mesh(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from kilndesigner.resolved import build as resolved_build
    from kilndesigner.resolved.surface import resolved_bom, resolved_dxf

    resolved_root = tmp_path / "resolved"
    resolved_root.mkdir()
    src = default_resolved_dir() / "skutt-km-1227-3.yaml"
    (resolved_root / "skutt-km-1227-3.yaml").write_text(
        src.read_text(encoding="utf-8"), encoding="utf-8"
    )
    cache_dir = resolved_root / ".cache"
    clear_resolved_caches()

    # list_resolved_models memoizes on directory signature
    load_calls = 0
    real_load = resolved_build.load

    def _counting_load(p: Path) -> Any:
        nonlocal load_calls
        load_calls += 1
        return real_load(p)

    monkeypatch.setattr(resolved_build, "load", _counting_load)
    first_list = list_resolved_models(resolved_root)
    second_list = list_resolved_models(resolved_root)
    assert first_list == second_list
    assert load_calls == 1
    monkeypatch.setattr(resolved_build, "load", real_load)

    # Non-canonical tolerance_mm serves from memory only and does NOT write to disk
    m_non = resolved_mesh_3d(
        "skutt-km-1227-3", tolerance_mm=3.5, resolved_dir=resolved_root, cache_dir=cache_dir
    )
    assert m_non["part_count"] > 0
    assert list(cache_dir.glob("*mesh-3.5.json")) == []

    # BOM and DXF populate and hit disk cache cleanly without rebuilding OpenCascade
    bom_first = resolved_bom("skutt-km-1227-3", resolved_dir=resolved_root, cache_dir=cache_dir)
    dxf_first = resolved_dxf(
        "skutt-km-1227-3", units="imperial", resolved_dir=resolved_root, cache_dir=cache_dir
    )
    assert any(p.name.endswith("-bom.json") for p in cache_dir.iterdir())
    assert any(p.name.endswith("-plan-imperial.dxf") for p in cache_dir.iterdir())

    # In-memory hit
    assert (
        resolved_bom("skutt-km-1227-3", resolved_dir=resolved_root, cache_dir=cache_dir)
        is bom_first
    )
    assert (
        resolved_dxf(
            "skutt-km-1227-3", units="imperial", resolved_dir=resolved_root, cache_dir=cache_dir
        )
        is dxf_first
    )

    # Disk-cache hit after memory clear
    clear_resolved_caches()

    def _fail_occt(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("OpenCascade build should not run on disk cache hit")

    monkeypatch.setattr(surface, "_load_or_build_solid", _fail_occt)
    bom_disk = resolved_bom("skutt-km-1227-3", resolved_dir=resolved_root, cache_dir=cache_dir)
    dxf_disk = resolved_dxf(
        "skutt-km-1227-3", units="imperial", resolved_dir=resolved_root, cache_dir=cache_dir
    )
    assert bom_disk == bom_first
    assert dxf_disk == dxf_first
    clear_resolved_caches()


def test_resolve_yaml_path_rejects_null_dot_and_hides_paths(tmp_path: Path) -> None:
    for bad_id in ("", ".hidden", "bad\x00id", "../escape", "a/b", "a\\b", "missing-id"):
        with pytest.raises(FileNotFoundError) as exc_info:
            surface._resolve_yaml_path(bad_id, resolved_dir=tmp_path)  # pyright: ignore[reportPrivateUsage]
        msg = str(exc_info.value)
        assert "no such resolved model" in msg
        assert str(tmp_path) not in msg
