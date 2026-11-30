"""Deterministic disk cache for slow band-corner test runs (``02-plan.md`` Item 4).

Cache entries are keyed by a caller-supplied string and invalidated automatically whenever any
module in ``core/src/kilndesigner/v2/heat/*.py`` changes (via :func:`engine_fingerprint`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

HEAT_SOURCE_DIR = Path(__file__).resolve().parents[2] / "src" / "kilndesigner" / "v2" / "heat"
ENV_VAR = "KILNDESIGNER_BAND_CACHE"
_FALSE_VALUES = frozenset({"", "0", "false", "off", "no", "disabled"})
_TRUE_VALUES = frozenset({"1", "true", "on", "yes", "enabled"})


def engine_fingerprint(paths: Sequence[Path] | None = None) -> str:
    """Return the SHA-256 hex digest over sorted ``v2/heat/*.py`` source files (or ``paths``)."""
    files = (
        sorted(HEAT_SOURCE_DIR.glob("*.py"), key=lambda p: p.name)
        if paths is None
        else sorted((Path(p) for p in paths), key=lambda p: p.as_posix())
    )
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()


def _resolve_cache_dir(cache_dir: Path | None, enabled: bool | None) -> Path | None:
    if enabled is False:
        return None
    if cache_dir is not None:
        return Path(cache_dir)
    raw = os.environ.get(ENV_VAR, "").strip()
    lower = raw.lower()
    if lower in _FALSE_VALUES:
        if enabled is True:
            return Path(tempfile.gettempdir()) / "kilndesigner_band_cache"
        return None
    if lower in _TRUE_VALUES:
        return Path(tempfile.gettempdir()) / "kilndesigner_band_cache"
    return Path(raw)


def _json_default(obj: Any) -> Any:
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _entry_path(root: Path, key: str, fp: str) -> Path:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", key).strip("_")[:48] or "entry"
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return root / f"{slug}_{key_hash}_{fp[:16]}.json"


def cached_band_result(
    key: str,
    compute: Callable[[], dict[str, Any]],
    *,
    cache_dir: Path | None = None,
    enabled: bool | None = None,
    fingerprint: str | None = None,
) -> dict[str, Any]:
    """Return cached band-corner dict when enabled and fingerprint matches, else compute.

    When disabled (``enabled=False`` or ``cache_dir is None`` and ``KILNDESIGNER_BAND_CACHE`` is
    unset/disabled), acts as a transparent pass-through calling ``compute()`` directly.
    """
    root = _resolve_cache_dir(cache_dir, enabled)
    if root is None:
        return compute()

    fp = engine_fingerprint() if fingerprint is None else fingerprint
    entry = _entry_path(root, key, fp)
    if entry.is_file():
        try:
            payload = json.loads(entry.read_text(encoding="utf-8"))
        except OSError, json.JSONDecodeError:
            payload = None
        if (
            isinstance(payload, dict)
            and payload.get("key") == key
            and payload.get("fingerprint") == fp
            and isinstance(payload.get("result"), dict)
        ):
            return dict(payload["result"])

    result = compute()
    root.mkdir(parents=True, exist_ok=True)
    body = json.dumps(
        {"key": key, "fingerprint": fp, "result": result},
        sort_keys=True,
        default=_json_default,
    )
    tmp_path = entry.with_suffix(".tmp")
    tmp_path.write_text(body, encoding="utf-8")
    os.replace(tmp_path, entry)
    return result
