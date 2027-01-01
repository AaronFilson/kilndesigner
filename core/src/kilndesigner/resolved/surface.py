"""Adapter exposing the ``schema: 3`` OpenCascade brick-by-brick CAD models to API/UI/MCP."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import threading
from collections import OrderedDict
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from types import ModuleType

MM: float = 1000.0
CANONICAL_MESH_TOLERANCES: frozenset[float] = frozenset({2.0, 4.0, 8.0})
_MAX_DETAIL_CACHE = 12
_MAX_MESH_CACHE = 24
_MAX_SVG_CACHE = 24
_MAX_BOM_CACHE = 24
_MAX_DXF_CACHE = 12
_MAX_SOLID_CACHE = 2


def _effective_cache_max(default: int) -> int:
    raw = os.environ.get("KILNDESIGNER_CAD_CACHE_MAX", "").strip()
    if raw:
        with contextlib.suppress(ValueError):
            parsed = int(raw)
            if parsed > 0:
                return parsed
    return default


def _lru_get[K, V](cache: OrderedDict[K, V], key: K) -> V | None:
    value = cache.get(key)
    if value is not None:
        cache.move_to_end(key)
    return value


def _lru_set[K, V](cache: OrderedDict[K, V], key: K, value: V, max_size: int) -> None:
    if key in cache:
        cache.move_to_end(key)
    else:
        while len(cache) >= max_size:
            cache.popitem(last=False)
    cache[key] = value


RESOLVED_TO_DESIGN2: dict[str, str | None] = {
    "anagama-hole": "anagama-hole",
    "bae-gilgama": "bae-gilgama",
    "bidai": "bidai",
    "blakebrough-sturt": "blakebrough-sturt",
    "blakebrough-tasmania": "blakebrough-tasmania",
    "bowen-mountain": "bowen-mountain",
    "breda-bottle": "breda-bottle",
    "chappell-domura": "chappell-domura",
    "church-skaelskor": "church-skaelskor",
    "conrad-teardrop": "conrad-teardrop",
    "electric-car-45": "electric-car-45",
    "ellington-new-hog": "ellington-new-hog",
    "example-catenary-gas-kiln": "example-catenary-gas-kiln",
    "example-electric-front-loader": "example-electric-front-loader",
    "falcone-pompeii": "falcone-pompeii",
    "fast-fire-anderson": "fast-fire-anderson",
    "fireworks-edmonton": "fireworks-edmonton",
    "fujiwara-bizen": "fujiwara-bizen",
    "groundhog-basic": "groundhog-basic",
    "hollyweird": "hollyweird",
    "hotchkiss-raw-clay": "hotchkiss-raw-clay",
    "kahler-salt": "kahler-salt",
    "kaneko-car": "kaneko-car",
    "kannofen": "kannofen",
    "kato-coal": "kato-coal",
    "kawaii": "kawaii",
    "kenzan-muffle": "kenzan-muffle",
    "kitade-tojilo": "kitade-tojilo",
    "kyoto-climbing": "kyoto-climbing",
    "la-borne": "la-borne",
    "meaders-cheever": "meaders-cheever",
    "meaders-groundhog": "meaders-david",
    "miravet": "miravet",
    "moveros-umbrella": "moveros-umbrella",
    "ninodaguia": "ninodaguia",
    "olsen-50-car": "olsen-kit-50",
    "olsen-50-patent": "olsen-kit-50",
    "olsen-crossdraft-36": "olsen-crossdraft-36",
    "olsen-fast-fire": "fast-fire",
    "olsen-kit-16": "olsen-kit-16",
    "olsen-kit-24": "olsen-kit-24",
    "olsen-kit-100": "olsen-kit-100",
    "olsen-oil-drip": "olsen-oil-drip",
    "olsen-three-chamber": "olsen-three-chamber",
    "phoenix-nh": "phoenix-nh",
    "phoenix-wright": "phoenix-wright",
    "pnw-hybrid-crossdraft": "pnw-hybrid-crossdraft",
    "singh-coal": "singh-coal",
    "singh-lowfire": "singh-lowfire",
    "skutt-km-1227-3": "example-round-electric",
    "suzuki-kyoto": "suzuki-kyoto",
    "tamba": "tamba",
    "tobe": "tobe",
    "updraft-test-1": "updraft-test-1",
    "updraft-test-2": "updraft-test-2",
    "updraft-test-3": "updraft-test-3",
    "updraft-test-4": "updraft-test-4",
}

_OCCT_LOCK = threading.RLock()
_DETAIL_CACHE: OrderedDict[str, tuple[int, dict[str, Any]]] = OrderedDict()
# (cache_key, rounded tolerance_mm) -> (mtime_ns, tessellated payload)
_MESH_CACHE: OrderedDict[tuple[str, float], tuple[int, dict[str, Any]]] = OrderedDict()
_SVG_CACHE: OrderedDict[str, tuple[int, str]] = OrderedDict()
_BOM_CACHE: OrderedDict[str, tuple[int, dict[str, Any]]] = OrderedDict()
_DXF_CACHE: OrderedDict[tuple[str, str], tuple[int, str]] = OrderedDict()
_LIST_CACHE: dict[str, tuple[tuple[tuple[str, int, int], ...], list[dict[str, Any]]]] = {}
# Bounded cache of recent (mtime_ns, kiln, kind, solid) tuples shared across detail/mesh/svg
_SOLID_CACHE: OrderedDict[str, tuple[int, Any, Any, Any]] = OrderedDict()


def _build_module() -> ModuleType:
    """Import ``kilndesigner.resolved.build`` lazily so API cold start skips OpenCascade."""
    from kilndesigner.resolved import build

    return build


def default_resolved_dir() -> Path:
    """Locate ``examples/resolved`` via ``KILNDESIGNER_EXAMPLES`` or repository root."""
    configured = os.environ.get("KILNDESIGNER_EXAMPLES")
    return (
        Path(configured) / "resolved"
        if configured
        else Path(__file__).resolve().parents[4] / "examples" / "resolved"
    )


def default_resolved_cache_dir(resolved_dir: Path | None = None) -> Path | None:
    """Locate pre-warmed resolved cache directory via env or ``examples/resolved/.cache``."""
    configured = os.environ.get("KILNDESIGNER_RESOLVED_CACHE")
    if configured:
        return Path(configured)
    subdir = (resolved_dir or default_resolved_dir()) / ".cache"
    return subdir if subdir.is_dir() else None


def _source_sha16(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _disk_target(
    path: Path, suffix: str, resolved_dir: Path | None, cache_dir: Path | None
) -> Path | None:
    active = cache_dir if cache_dir is not None else default_resolved_cache_dir(resolved_dir)
    if active is None:
        return None
    return active / f"{path.stem}-{_source_sha16(path)}-{suffix}"


def _write_atomic_text(target: Path | None, text: str) -> None:
    if target is None:
        return
    with contextlib.suppress(OSError):
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, target)


def _load_or_build_solid(path: Path, mtime_ns: int) -> tuple[Any, Any, Any]:
    """Single-flight build of OpenCascade ``(kiln, kind, solid)`` protected by ``_OCCT_LOCK``."""
    cache_key = str(path.resolve())
    cached = _lru_get(_SOLID_CACHE, cache_key)
    if cached is not None and cached[0] == mtime_ns:
        return cached[1], cached[2], cached[3]
    build = _build_module()
    kiln = build.load(path)
    kind = build.kind_of(kiln)
    solid = kind.solid(kiln)
    _lru_set(_SOLID_CACHE, cache_key, (mtime_ns, kiln, kind, solid), _MAX_SOLID_CACHE)
    return kiln, kind, solid


def clear_resolved_caches() -> None:
    """Clear in-memory detail, mesh, SVG, BOM, DXF, listing, and solid caches."""
    with _OCCT_LOCK:
        _DETAIL_CACHE.clear()
        _MESH_CACHE.clear()
        _SVG_CACHE.clear()
        _BOM_CACHE.clear()
        _DXF_CACHE.clear()
        _SOLID_CACHE.clear()
        _LIST_CACHE.clear()


def _resolve_yaml_path(model_id: str, resolved_dir: Path | None = None) -> Path:
    if (
        not model_id
        or "\x00" in model_id
        or model_id.startswith(".")
        or "/" in model_id
        or "\\" in model_id
        or ".." in model_id
    ):
        raise FileNotFoundError(f"no such resolved model {model_id!r}")
    root = (resolved_dir or default_resolved_dir()).resolve()
    path = (root / f"{model_id}.yaml").resolve()
    if not path.is_relative_to(root) or path.parent != root or not path.is_file():
        raise FileNotFoundError(f"no such resolved model {model_id!r}")
    return path


def list_resolved_models(resolved_dir: Path | None = None) -> list[dict[str, Any]]:
    """List available ``schema: 3`` resolved CAD kiln models with metadata."""
    root = resolved_dir or default_resolved_dir()
    if not root.is_dir():
        return []
    paths = sorted(root.glob("*.yaml"))
    signature = tuple((p.name, st.st_mtime_ns, st.st_size) for p in paths for st in (p.stat(),))
    root_key = str(root.resolve())
    with _OCCT_LOCK:
        cached = _LIST_CACHE.get(root_key)
        if cached is not None and cached[0] == signature:
            return [dict(it) for it in cached[1]]
    items: list[dict[str, Any]] = []
    build = _build_module()
    for path in paths:
        model_id = path.stem
        kiln = build.load(path)
        items.append(
            {
                "id": model_id,
                "name": str(getattr(kiln, "name", model_id)),
                "kind": str(getattr(kiln, "kind", "")),
                "design2_id": RESOLVED_TO_DESIGN2.get(model_id),
                "source_count": len(getattr(kiln, "sources", {}) or {}),
                "figure_count": len(getattr(kiln, "figures", {}) or {}),
                "value_count": len(kiln.values()),
            }
        )
    with _OCCT_LOCK:
        _LIST_CACHE[root_key] = (signature, items)
    return [dict(it) for it in items]


def _detail_payload(
    model_id: str,
    kiln: Any,
    solid: Any,
    report: Any,
    source_text: str,
    *,
    design2_id: str | None = None,
) -> dict[str, Any]:
    by_kind: dict[str, int] = {}
    vol_by_kind: dict[str, float] = {}
    for part in solid.parts:
        by_kind[part.kind] = by_kind.get(part.kind, 0) + 1
        vol_by_kind[part.kind] = vol_by_kind.get(part.kind, 0.0) + (
            float(part.solid.volume) / (MM**3)
        )

    values_ledger = [
        {
            "path": vp,
            "value": str(val.value),
            "source": val.source,
            "choice": val.choice,
            "status": val.resolved_status(),
            **({"band": [str(b) for b in val.band]} if val.band is not None else {}),
            **({"courses": val.courses} if val.courses is not None else {}),
            **({"question": val.question} if val.question is not None else {}),
        }
        for vp, val in kiln.values()
    ]
    figures_payload = {fk: fig.model_dump(exclude_none=True) for fk, fig in kiln.figures.items()}
    questions_payload = {qk: q.model_dump(exclude_none=True) for qk, q in kiln.questions.items()}
    unmodeled_payload = [u.model_dump(exclude_none=True) for u in kiln.unmodeled]
    return {
        "id": model_id,
        "name": str(getattr(kiln, "name", model_id)),
        "kind": str(getattr(kiln, "kind", "")),
        "design2_id": design2_id,
        "part_count": len(solid.parts),
        "total_volume_m3": round(solid.volume(), 4),
        "counts_by_kind": by_kind,
        "volumes_by_kind_m3": {k: round(v, 4) for k, v in vol_by_kind.items()},
        "values": values_ledger,
        "figures": figures_payload,
        "questions": questions_payload,
        "unmodeled": unmodeled_payload,
        "report": report.to_dict(),
        "report_markdown": report.markdown(),
        "source": source_text,
    }


def _articulations_payload(solid: Any) -> list[dict[str, Any]]:
    """Optional door/car kinematics metadata used by the 3D viewer's Open doors & plugs toggle."""
    articulations: list[dict[str, Any]] = []
    geom = getattr(solid, "geometry", None)
    if geom is not None and hasattr(geom, "hinge_x") and hasattr(geom, "hardware_y"):
        articulations.append(
            {
                "mode": "hinge",
                "target": "door",
                "name_prefix": "door",
                "pivot": [
                    round(float(geom.hinge_x), 5),
                    round(float(geom.hardware_y), 5),
                    0.0,
                ],
                "axis": [0.0, 0.0, 1.0],
                "angle_deg": -105.0,
            }
        )
    elif any(p.name.startswith("car deck") for p in getattr(solid, "parts", ())):
        for selector in ({"kind": "door"}, {"name_prefix": "car deck"}):
            articulations.append(
                {
                    "mode": "translate",
                    "target": "door",
                    **selector,
                    "offset": [0.0, -0.8, 0.0],
                }
            )
    elif bool(getattr(geom, "car", False)):
        articulations.append(
            {
                "mode": "translate",
                "target": "door",
                "kind": "door",
                "offset": [0.0, -0.65, 0.0],
            }
        )
    return articulations


def _mesh_payload(model_id: str, kiln: Any, solid: Any, tolerance_mm: float) -> dict[str, Any]:
    parts_payload: list[dict[str, Any]] = []
    min_pt = [float("inf"), float("inf"), float("inf")]
    max_pt = [float("-inf"), float("-inf"), float("-inf")]

    for part in solid.parts:
        verts, tris = part.solid.tessellate(tolerance_mm)
        if not verts or not tris:
            continue
        positions: list[float] = []
        for v in verts:
            if hasattr(v, "X"):
                vx = float(v.X) / MM
                vy = float(v.Y) / MM
                vz = float(v.Z) / MM
            else:
                v_any: Any = v
                vx = float(v_any[0]) / MM
                vy = float(v_any[1]) / MM
                vz = float(v_any[2]) / MM
            positions.extend((round(vx, 5), round(vy, 5), round(vz, 5)))
            min_pt[0] = min(min_pt[0], vx)
            min_pt[1] = min(min_pt[1], vy)
            min_pt[2] = min(min_pt[2], vz)
            max_pt[0] = max(max_pt[0], vx)
            max_pt[1] = max(max_pt[1], vy)
            max_pt[2] = max(max_pt[2], vz)
        indices = [int(i) for tri in tris for i in tri]
        parts_payload.append(
            {
                "name": part.name,
                "kind": part.kind,
                "material": part.material,
                "positions": positions,
                "indices": indices,
            }
        )

    bounds = (
        {
            "min": [round(v, 4) for v in min_pt],
            "max": [round(v, 4) for v in max_pt],
        }
        if parts_payload
        else {"min": [0.0, 0.0, 0.0], "max": [1.0, 1.0, 1.0]}
    )
    return {
        "id": model_id,
        "name": str(getattr(kiln, "name", model_id)),
        "units": "m",
        "part_count": len(parts_payload),
        "bounds": bounds,
        "parts": parts_payload,
        "articulations": _articulations_payload(solid),
    }


def _sheet_svg(kiln: Any, kind: Any, solid: Any) -> str:
    fig = kind.sheet(kiln, solid)
    try:
        buf = io.StringIO()
        fig.savefig(buf, format="svg", bbox_inches="tight")
        return buf.getvalue()
    finally:
        fig.clear()


def resolved_preview_from_yaml(
    yaml_text: str,
    *,
    model_id: str = "synthesized",
    tolerance_mm: float = 4.0,
) -> dict[str, Any]:
    """Build detail, 3D mesh, and orthographic SVG directly from a ``schema: 3`` YAML string."""
    build = _build_module()
    with _OCCT_LOCK:
        kiln = build.loads(yaml_text, label=model_id)
        kind = build.kind_of(kiln)
        solid = kind.solid(kiln)
        report = kind.report(kiln, solid)
        detail = _detail_payload(model_id, kiln, solid, report, yaml_text)
        mesh = _mesh_payload(model_id, kiln, solid, tolerance_mm)
        sheet_svg = _sheet_svg(kiln, kind, solid)
    return {
        "kiln": kiln,
        "solid": solid,
        "detail": detail,
        "mesh": mesh,
        "sheet_svg": sheet_svg,
    }


def resolved_detail(
    model_id: str,
    resolved_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Build full values ledger, solid summary, and engineering checks for ``model_id``."""
    path = _resolve_yaml_path(model_id, resolved_dir)
    mtime_ns = path.stat().st_mtime_ns
    cache_key = str(path.resolve())
    with _OCCT_LOCK:
        cached = _lru_get(_DETAIL_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
    disk_file = _disk_target(path, "detail.json", resolved_dir, cache_dir)
    if disk_file is not None and disk_file.is_file():
        payload: dict[str, Any] = json.loads(disk_file.read_text(encoding="utf-8"))
        with _OCCT_LOCK:
            _lru_set(
                _DETAIL_CACHE,
                cache_key,
                (mtime_ns, payload),
                _effective_cache_max(_MAX_DETAIL_CACHE),
            )
        return payload

    with _OCCT_LOCK:
        cached = _lru_get(_DETAIL_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
        kiln, kind, solid = _load_or_build_solid(path, mtime_ns)
        report = kind.report(kiln, solid)
        detail = _detail_payload(
            model_id,
            kiln,
            solid,
            report,
            path.read_text(encoding="utf-8"),
            design2_id=RESOLVED_TO_DESIGN2.get(model_id),
        )
        _write_atomic_text(disk_file, json.dumps(detail))
        _lru_set(
            _DETAIL_CACHE,
            cache_key,
            (mtime_ns, detail),
            _effective_cache_max(_MAX_DETAIL_CACHE),
        )
        return detail


def resolved_mesh_3d(
    model_id: str,
    tolerance_mm: float = 2.0,
    resolved_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Tessellate OpenCascade B-rep ``Solid.parts`` into SI-meter Three.js buffer geometry."""
    path = _resolve_yaml_path(model_id, resolved_dir)
    mtime_ns = path.stat().st_mtime_ns
    tol_key = round(float(tolerance_mm), 3)
    cache_key = (str(path.resolve()), tol_key)
    with _OCCT_LOCK:
        cached = _lru_get(_MESH_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
    is_canonical = tol_key in CANONICAL_MESH_TOLERANCES
    disk_file = (
        _disk_target(path, f"mesh-{tolerance_mm:g}.json", resolved_dir, cache_dir)
        if is_canonical
        else None
    )
    if disk_file is not None and disk_file.is_file():
        disk_payload: dict[str, Any] = json.loads(disk_file.read_text(encoding="utf-8"))
        disk_payload.setdefault("articulations", [])
        with _OCCT_LOCK:
            _lru_set(
                _MESH_CACHE,
                cache_key,
                (mtime_ns, disk_payload),
                _effective_cache_max(_MAX_MESH_CACHE),
            )
        return disk_payload

    with _OCCT_LOCK:
        cached = _lru_get(_MESH_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
        kiln, _kind, solid = _load_or_build_solid(path, mtime_ns)
        payload = _mesh_payload(model_id, kiln, solid, tolerance_mm)
        _write_atomic_text(disk_file, json.dumps(payload))
        _lru_set(
            _MESH_CACHE,
            cache_key,
            (mtime_ns, payload),
            _effective_cache_max(_MAX_MESH_CACHE),
        )
        return payload


def resolved_sheet_svg(
    model_id: str,
    resolved_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
) -> str:
    """Render the orthographic CAD architectural drawing sheet as SVG."""
    path = _resolve_yaml_path(model_id, resolved_dir)
    cache_key = str(path.resolve())
    mtime_ns = path.stat().st_mtime_ns
    with _OCCT_LOCK:
        cached = _lru_get(_SVG_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
    disk_file = _disk_target(path, "sheet.svg", resolved_dir, cache_dir)
    if disk_file is not None and disk_file.is_file():
        svg_cached = disk_file.read_text(encoding="utf-8")
        with _OCCT_LOCK:
            _lru_set(
                _SVG_CACHE,
                cache_key,
                (mtime_ns, svg_cached),
                _effective_cache_max(_MAX_SVG_CACHE),
            )
        return svg_cached

    with _OCCT_LOCK:
        cached = _lru_get(_SVG_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
        kiln, kind, solid = _load_or_build_solid(path, mtime_ns)
        svg_text = _sheet_svg(kiln, kind, solid)
        _write_atomic_text(disk_file, svg_text)
        _lru_set(
            _SVG_CACHE,
            cache_key,
            (mtime_ns, svg_text),
            _effective_cache_max(_MAX_SVG_CACHE),
        )
        return svg_text


def prewarm_model(
    model_id: str,
    resolved_dir: Path | None = None,
    cache_dir: Path | None = None,
    tolerances: tuple[float, ...] = (4.0, 2.0),
) -> dict[str, Any]:
    """Pre-compute detail, BOM, mesh(es), and orthographic SVG on disk for fast API responses."""
    root = resolved_dir or default_resolved_dir()
    out_dir = cache_dir if cache_dir is not None else (root / ".cache")
    out_dir.mkdir(parents=True, exist_ok=True)
    detail = resolved_detail(model_id, resolved_dir=root, cache_dir=out_dir)
    resolved_bom(model_id, resolved_dir=root, cache_dir=out_dir)
    for tol in tolerances:
        resolved_mesh_3d(model_id, tolerance_mm=tol, resolved_dir=root, cache_dir=out_dir)
    resolved_sheet_svg(model_id, resolved_dir=root, cache_dir=out_dir)
    with _OCCT_LOCK:
        _SOLID_CACHE.clear()
    return {"id": model_id, "part_count": detail["part_count"]}


_STEEL_BOM_KINDS = frozenset({"steel", "rail", "hardware", "band"})
_PLUMBING_BOM_KINDS = frozenset({"plumbing", "burner", "manifold", "blower"})
_STEEL_DENSITY_KG_M3 = 7850.0


def _part_density_kg_m3(kind: str, material_name: str) -> float | None:
    from kilndesigner import library
    from kilndesigner.units import parse_quantity, si

    try:
        mat = library.material(material_name)
    except library.UnknownEntryError:
        low = material_name.lower()
        if kind in _STEEL_BOM_KINDS or "steel" in low or "iron" in low:
            return _STEEL_DENSITY_KG_M3
        return None
    return float(si(parse_quantity(mat.density), "kg/m**3"))


def bom_from_solid(kiln: Any, solid: Any, *, model_id: str | None = None) -> dict[str, Any]:
    """Aggregate exact CAD part counts, volumes, and masses grouped by kind and material."""
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    masonry_parts = 0
    steel_parts = 0
    plumbing_parts = 0
    total_vol = 0.0
    total_mass = 0.0
    has_mass = False

    for part in solid.parts:
        vol_m3 = float(part.solid.volume) / (MM**3)
        total_vol += vol_m3
        if part.kind in _STEEL_BOM_KINDS:
            steel_parts += 1
        elif part.kind in _PLUMBING_BOM_KINDS:
            plumbing_parts += 1
        else:
            masonry_parts += 1

        entry = grouped.setdefault(
            (part.kind, part.material),
            {"kind": part.kind, "material": part.material, "part_count": 0, "volume_m3": 0.0},
        )
        entry["part_count"] += 1
        entry["volume_m3"] += vol_m3

    rows: list[dict[str, Any]] = []
    for (kind, mat_name), item in sorted(grouped.items()):
        vol = float(item["volume_m3"])
        dens = _part_density_kg_m3(kind, mat_name)
        mass = round(vol * dens, 2) if dens is not None else None
        if mass is not None:
            total_mass += mass
            has_mass = True
        rows.append(
            {
                "kind": kind,
                "material": mat_name,
                "part_count": int(item["part_count"]),
                "volume_m3": round(vol, 5),
                "mass_kg": mass,
            }
        )

    return {
        "id": model_id or str(getattr(kiln, "name", "resolved")).lower().replace(" ", "-"),
        "name": str(getattr(kiln, "name", model_id or "Resolved Kiln")),
        "kind": str(getattr(kiln, "kind", "")),
        "rows": rows,
        "totals": {
            "part_count": len(solid.parts),
            "masonry_parts": masonry_parts,
            "steel_parts": steel_parts,
            "plumbing_parts": plumbing_parts,
            "total_volume_m3": round(total_vol, 4),
            "estimated_mass_kg": round(total_mass, 1) if has_mass else None,
        },
    }


def resolved_bom(
    model_id: str,
    resolved_dir: Path | None = None,
    *,
    cache_dir: Path | None = None,
) -> dict[str, Any]:
    """Build exact part-level BOM counts, volumes, and masses for a ``schema: 3`` model."""
    path = _resolve_yaml_path(model_id, resolved_dir)
    mtime_ns = path.stat().st_mtime_ns
    cache_key = str(path.resolve())
    with _OCCT_LOCK:
        cached = _lru_get(_BOM_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
    disk_file = _disk_target(path, "bom.json", resolved_dir, cache_dir)
    if disk_file is not None and disk_file.is_file():
        payload: dict[str, Any] = json.loads(disk_file.read_text(encoding="utf-8"))
        with _OCCT_LOCK:
            _lru_set(
                _BOM_CACHE,
                cache_key,
                (mtime_ns, payload),
                _effective_cache_max(_MAX_BOM_CACHE),
            )
        return payload
    with _OCCT_LOCK:
        cached = _lru_get(_BOM_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
        kiln, _kind, solid = _load_or_build_solid(path, mtime_ns)
        bom_payload = bom_from_solid(kiln, solid, model_id=model_id)
        _write_atomic_text(disk_file, json.dumps(bom_payload))
        _lru_set(
            _BOM_CACHE,
            cache_key,
            (mtime_ns, bom_payload),
            _effective_cache_max(_MAX_BOM_CACHE),
        )
        return bom_payload


def resolved_dxf(
    model_id: str,
    *,
    units: Literal["imperial", "metric"] = "imperial",
    resolved_dir: Path | None = None,
    cache_dir: Path | None = None,
) -> str:
    """Export an AutoCAD R12 B-Rep DXF sheet for ``model_id``."""
    from kilndesigner.resolved.dxf import solid_to_dxf

    path = _resolve_yaml_path(model_id, resolved_dir)
    mtime_ns = path.stat().st_mtime_ns
    cache_key = (str(path.resolve()), units)
    with _OCCT_LOCK:
        cached = _lru_get(_DXF_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
    disk_file = _disk_target(path, f"plan-{units}.dxf", resolved_dir, cache_dir)
    if disk_file is not None and disk_file.is_file():
        dxf_cached = disk_file.read_text(encoding="utf-8")
        with _OCCT_LOCK:
            _lru_set(
                _DXF_CACHE,
                cache_key,
                (mtime_ns, dxf_cached),
                _effective_cache_max(_MAX_DXF_CACHE),
            )
        return dxf_cached
    with _OCCT_LOCK:
        cached = _lru_get(_DXF_CACHE, cache_key)
        if cached is not None and cached[0] == mtime_ns:
            return cached[1]
        kiln, _kind, solid = _load_or_build_solid(path, mtime_ns)
        dxf_text = solid_to_dxf(
            solid,
            title=str(getattr(kiln, "name", model_id)),
            kind=str(getattr(kiln, "kind", "")),
            units=units,
        )
        _write_atomic_text(disk_file, dxf_text)
        _lru_set(
            _DXF_CACHE,
            cache_key,
            (mtime_ns, dxf_text),
            _effective_cache_max(_MAX_DXF_CACHE),
        )
        return dxf_text


def verify_resolved_model(
    source_or_id: str,
    *,
    is_yaml: bool = False,
    resolved_dir: Path | None = None,
) -> dict[str, Any]:
    """Verify overlaps, connectivity, report checks/rules/subsystems, and BOM for a kiln."""
    from kilndesigner.resolved.solid import overlaps, pieces

    build = _build_module()
    with _OCCT_LOCK:
        if is_yaml:
            kiln = build.loads(source_or_id)
            kind = build.kind_of(kiln)
            solid = kind.solid(kiln)
            model_id = str(getattr(kiln, "name", "inline")).lower().replace(" ", "-")
        else:
            path = _resolve_yaml_path(source_or_id, resolved_dir)
            kiln, kind, solid = _load_or_build_solid(path, path.stat().st_mtime_ns)
            model_id = source_or_id

        ov = overlaps(solid)
        comps = pieces([p.solid for p in solid.parts])
        rep = kind.report(kiln, solid)
        rep_dict = rep.to_dict()
        by_kind: dict[str, int] = {}
        for part in solid.parts:
            by_kind[part.kind] = by_kind.get(part.kind, 0) + 1
        out: dict[str, Any] = {
            "id": model_id,
            "name": str(getattr(kiln, "name", model_id)),
            "kind": str(getattr(kiln, "kind", "")),
            "part_count": len(solid.parts),
            "counts_by_kind": by_kind,
            "overlaps_count": len(ov),
            "connected_components": len(comps),
            "checks": rep_dict.get("checks", []),
            "rules": rep_dict.get("rules", []),
            "bom": bom_from_solid(kiln, solid, model_id=model_id),
        }
        for extra_key in ("frame", "frame_check", "door_check", "plumbing_check"):
            if rep_dict.get(extra_key) is not None:
                out[extra_key] = rep_dict[extra_key]
        return out
