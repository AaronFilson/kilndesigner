"""Adapter exposing the ``schema: 3`` OpenCascade brick-by-brick CAD models to API/UI/MCP."""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from types import ModuleType

MM: float = 1000.0

RESOLVED_TO_DESIGN2: dict[str, str | None] = {
    "bidai": "bidai",
    "kahler-salt": "kahler-salt",
    "kawaii": "kawaii",
    "meaders-groundhog": "meaders-david",
    "olsen-50-car": "olsen-kit-50",
    "olsen-50-patent": "olsen-kit-50",
    "olsen-fast-fire": "fast-fire",
    "skutt-km-1227-3": "example-round-electric",
}

# (mtime_ns, tolerance_mm) -> tessellated payload
_MESH_CACHE: dict[str, tuple[tuple[int, float], dict[str, Any]]] = {}
_SVG_CACHE: dict[str, tuple[int, str]] = {}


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


def _resolve_yaml_path(model_id: str, resolved_dir: Path | None = None) -> Path:
    if not model_id or "/" in model_id or "\\" in model_id or ".." in model_id:
        raise FileNotFoundError(f"invalid resolved model id {model_id!r}")
    root = resolved_dir or default_resolved_dir()
    path = root / f"{model_id}.yaml"
    if not path.is_file():
        raise FileNotFoundError(f"resolved model {model_id!r} not found at {path}")
    return path


def list_resolved_models(resolved_dir: Path | None = None) -> list[dict[str, Any]]:
    """List available ``schema: 3`` resolved CAD kiln models with metadata."""
    root = resolved_dir or default_resolved_dir()
    if not root.is_dir():
        return []
    items: list[dict[str, Any]] = []
    build = _build_module()
    for path in sorted(root.glob("*.yaml")):
        model_id = path.stem
        kiln = build.load(path)
        items.append(
            {
                "id": model_id,
                "name": str(getattr(kiln, "name", model_id)),
                "kind": str(getattr(kiln, "kind", "")),
                "design2_id": RESOLVED_TO_DESIGN2.get(model_id),
                "source_count": len(getattr(kiln, "sources", {}) or {}),
                "value_count": len(kiln.values()),
            }
        )
    return items


def resolved_detail(model_id: str, resolved_dir: Path | None = None) -> dict[str, Any]:
    """Build full values ledger, solid summary, and engineering checks for ``model_id``."""
    path = _resolve_yaml_path(model_id, resolved_dir)
    build = _build_module()
    kiln = build.load(path)
    kind = build.kind_of(kiln)
    solid = kind.solid(kiln)
    report = kind.report(kiln, solid)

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
        }
        for vp, val in kiln.values()
    ]
    return {
        "id": model_id,
        "name": str(getattr(kiln, "name", model_id)),
        "kind": str(getattr(kiln, "kind", "")),
        "design2_id": RESOLVED_TO_DESIGN2.get(model_id),
        "part_count": len(solid.parts),
        "total_volume_m3": round(solid.volume(), 4),
        "counts_by_kind": by_kind,
        "volumes_by_kind_m3": {k: round(v, 4) for k, v in vol_by_kind.items()},
        "values": values_ledger,
        "report": report.to_dict(),
        "report_markdown": report.markdown(),
        "source": path.read_text(encoding="utf-8"),
    }


def resolved_mesh_3d(
    model_id: str,
    tolerance_mm: float = 2.0,
    resolved_dir: Path | None = None,
) -> dict[str, Any]:
    """Tessellate OpenCascade B-rep ``Solid.parts`` into SI-meter Three.js buffer geometry."""
    path = _resolve_yaml_path(model_id, resolved_dir)
    mtime_ns = path.stat().st_mtime_ns
    cache_key = str(path.resolve())
    cached = _MESH_CACHE.get(cache_key)
    if cached is not None and cached[0] == (mtime_ns, tolerance_mm):
        return cached[1]

    build = _build_module()
    kiln = build.load(path)
    kind = build.kind_of(kiln)
    solid = kind.solid(kiln)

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
    payload = {
        "id": model_id,
        "name": str(getattr(kiln, "name", model_id)),
        "units": "m",
        "part_count": len(parts_payload),
        "bounds": bounds,
        "parts": parts_payload,
    }
    _MESH_CACHE[cache_key] = ((mtime_ns, tolerance_mm), payload)
    return payload


def resolved_sheet_svg(model_id: str, resolved_dir: Path | None = None) -> str:
    """Render the orthographic CAD architectural drawing sheet as SVG."""
    path = _resolve_yaml_path(model_id, resolved_dir)
    cache_key = str(path.resolve())
    mtime_ns = path.stat().st_mtime_ns
    cached = _SVG_CACHE.get(cache_key)
    if cached is not None and cached[0] == mtime_ns:
        return cached[1]
    build = _build_module()
    kiln = build.load(path)
    kind = build.kind_of(kiln)
    solid = kind.solid(kiln)
    fig = kind.sheet(kiln, solid)
    try:
        buf = io.StringIO()
        fig.savefig(buf, format="svg", bbox_inches="tight")
        svg_text = buf.getvalue()
    finally:
        fig.clear()
    _SVG_CACHE[cache_key] = (mtime_ns, svg_text)
    return svg_text
