"""Pre-warm schema: 3 OpenCascade resolved CAD caches (detail, 3D mesh, SVG) on disk.

Intended for Docker image builds (``Dockerfile`` and ``docker/cloud-run.Dockerfile``) so
all schema: 3 models — especially multi-thousand-part kilns like ``kawaii`` and ``bidai`` —
serve from disk in milliseconds without live OpenCascade contention.
"""

from __future__ import annotations

import concurrent.futures
import contextlib
import hashlib
import os
import shutil
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from kilndesigner import resolved as resolved_pkg
from kilndesigner.resolved.surface import default_resolved_dir, prewarm_model

HEAVY_FIRST = (
    "kaneko-car",
    "kawaii",
    "kitade-tojilo",
    "tobe",
    "olsen-three-chamber",
    "fujiwara-bizen",
    "kyoto-climbing",
    "bidai",
    "fireworks-edmonton",
    "olsen-kit-100",
    "miravet",
    "suzuki-kyoto",
    "groundhog-basic",
    "updraft-test-4",
    "falcone-pompeii",
    "hotchkiss-raw-clay",
    "church-skaelskor",
    "olsen-50-car",
    "updraft-test-3",
    "olsen-50-patent",
    "meaders-groundhog",
)


def _requested_tolerances() -> tuple[float, ...]:
    raw = os.environ.get("PREWARM_TOLERANCES", "4.0").strip()
    if not raw:
        return (4.0,)
    return tuple(float(tok.strip()) for tok in raw.split(",") if tok.strip())


def _warm_one(args: tuple[str, str, str, tuple[float, ...]]) -> tuple[str, int, float]:
    model_id, resolved_dir, cache_dir, tolerances = args
    t0 = time.monotonic()
    info = prewarm_model(
        model_id,
        resolved_dir=Path(resolved_dir),
        cache_dir=Path(cache_dir),
        tolerances=tolerances,
    )
    return model_id, int(info["part_count"]), time.monotonic() - t0


def _requested_models(models: Sequence[str] | None) -> tuple[bool, list[str] | None]:
    """Return ``(skip_all, filter_ids)`` from ``models`` or ``PREWARM_MODELS`` env var."""
    if models is not None:
        return False, list(models)
    raw = os.environ.get("PREWARM_MODELS", "all").strip()
    if not raw or raw.lower() == "all":
        return False, None
    if raw.lower() == "none":
        return True, []
    return False, [m.strip() for m in raw.split(",") if m.strip()]


def _resolved_engine_digest() -> str:
    pkg_dir = Path(resolved_pkg.__file__).resolve().parent
    h = hashlib.sha256()
    for py_file in sorted(pkg_dir.glob("*.py")):
        h.update(py_file.name.encode("utf-8"))
        h.update(b"\0")
        h.update(py_file.read_bytes())
        h.update(b"\0")
    return h.hexdigest()[:12]


def _model_sha16(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _sync_from_persistent(
    ordered: Sequence[str],
    resolved_dir: Path,
    cache_dir: Path,
    persist_bucket: Path,
) -> int:
    restored = 0
    for model_id in ordered:
        sha16 = _model_sha16(resolved_dir / f"{model_id}.yaml")
        for src in persist_bucket.glob(f"{model_id}-{sha16}-*"):
            dst = cache_dir / src.name
            if not dst.is_file():
                with contextlib.suppress(OSError):
                    shutil.copy2(src, dst)
                    restored += 1
    return restored


def _sync_to_persistent(
    ordered: Sequence[str],
    resolved_dir: Path,
    cache_dir: Path,
    persist_bucket: Path,
) -> int:
    saved = 0
    for model_id in ordered:
        sha16 = _model_sha16(resolved_dir / f"{model_id}.yaml")
        for src in cache_dir.glob(f"{model_id}-{sha16}-*"):
            dst = persist_bucket / src.name
            if not dst.is_file():
                with contextlib.suppress(OSError):
                    shutil.copy2(src, dst)
                    saved += 1
    return saved


def prewarm_all(
    resolved_dir: Path,
    cache_dir: Path,
    max_workers: int | None = None,
    models: Sequence[str] | None = None,
) -> int:
    """Pre-warm selected (or all) ``*.yaml`` models in ``resolved_dir`` into ``cache_dir``."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    skip_all, requested = _requested_models(models)
    if skip_all:
        print("[prewarm] skipped (PREWARM_MODELS=none)")
        return 0
    available = sorted(p.stem for p in resolved_dir.glob("*.yaml"))
    if requested is not None:
        missing = sorted(set(requested) - set(available))
        if missing:
            print(f"Unknown PREWARM_MODELS id(s): {', '.join(missing)}", file=sys.stderr)
            return 1
        wanted = set(requested)
        available = [m for m in available if m in wanted]
    ordered = [m for m in HEAVY_FIRST if m in available] + [
        m for m in available if m not in HEAVY_FIRST
    ]
    if not ordered:
        print(f"No resolved YAML models found in {resolved_dir}", file=sys.stderr)
        return 1
    raw_persist = os.environ.get("PREWARM_PERSISTENT_CACHE", "").strip()
    persist_bucket: Path | None = None
    if raw_persist:
        persist_bucket = Path(raw_persist) / _resolved_engine_digest()
        persist_bucket.mkdir(parents=True, exist_ok=True)
        restored = _sync_from_persistent(ordered, resolved_dir, cache_dir, persist_bucket)
        if restored:
            print(f"[prewarm] restored {restored} cached file(s) from {persist_bucket}")
    workers = max_workers or min(4, len(ordered), os.cpu_count() or 2)
    tolerances = _requested_tolerances()
    jobs = [(m, str(resolved_dir), str(cache_dir), tolerances) for m in ordered]
    t_total = time.monotonic()
    with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
        for model_id, part_count, elapsed in pool.map(_warm_one, jobs):
            print(f"[prewarm] {model_id}: {part_count} parts in {elapsed:.1f}s")
    if persist_bucket is not None:
        saved = _sync_to_persistent(ordered, resolved_dir, cache_dir, persist_bucket)
        if saved:
            print(f"[prewarm] saved {saved} cached file(s) to {persist_bucket}")
    print(f"[prewarm] {len(ordered)} models cached in {time.monotonic() - t_total:.1f}s")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    resolved_dir = Path(args[0]) if len(args) >= 1 else default_resolved_dir()
    cache_dir = Path(args[1]) if len(args) >= 2 else (resolved_dir / ".cache")
    return prewarm_all(resolved_dir, cache_dir)


if __name__ == "__main__":
    raise SystemExit(main())
