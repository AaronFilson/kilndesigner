"""Lossless pre-modeling summary of a frozen ``examples/design2/<id>.yaml`` record.

    uv.exe run python scripts/modeling/ingest.py bidai

Delegates to ``scripts/modeling/scan_pack.py`` so no ``datums``, ``answers``, ``face``,
``z``, ``not_modelled``, or ``questions`` text is lost or truncated.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
DESIGN2_DIR = ROOT / "examples" / "archive" / "design2"


def _scan_pack() -> ModuleType:
    path = Path(__file__).with_name("scan_pack.py")
    spec = importlib.util.spec_from_file_location("modeling_tool_scan_pack", path)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def summary(kiln_id: str) -> str:
    """Return a complete, lossless dossier for ``examples/design2/<kiln_id>.yaml``."""
    sp = _scan_pack()
    target = DESIGN2_DIR / f"{kiln_id}.yaml"
    if not target.exists():
        raise FileNotFoundError(f"Not found: {target}")
    extracted = sp.extract_design2(target)
    findings = sp.audit_design2(extracted)
    return str(sp.render_dossier_markdown(extracted, findings))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    if len(sys.argv) < 2:
        print("Usage: python scripts/modeling/ingest.py <kiln_id>")
        return 1
    print(summary(sys.argv[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
