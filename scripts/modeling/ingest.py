"""Print a concise schema: 3 ingestion dossier from a ``examples/design2/<id>.yaml`` record.

uv.exe run python scripts/modeling/ingest.py bidai
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _scalar(node: Any) -> str:
    """Render a design2 field or reading list concisely."""
    if isinstance(node, dict):
        if "value" in node:
            status = node.get("status", "")
            tag = f" [{status}]" if status else ""
            return f"{node['value']}{tag}"
        if "least" in node and "most" in node:
            return f"[{node['least']}, {node['most']}] (scaled)"
        if "readings" in node:
            vals = [_scalar(r) for r in node["readings"]]
            return "readings: " + " | ".join(vals)
        if "not_given" in node:
            return "not_given: " + str(node["not_given"].get("says", ""))
        if "derive" in node:
            return f"derive({node['derive'].get('expr', '')})"
    if isinstance(node, list):
        return ", ".join(_scalar(item) for item in node[:6])
    return str(node)


def summarize(record: dict[str, Any]) -> list[str]:
    """Return formatted dossier lines for a loaded design2 record."""
    lines: list[str] = [f"Name: {record.get('name', '?')}"]
    ref = record.get("reference")
    if isinstance(ref, dict):
        lines.append(
            f"Reference: {ref.get('book', '')} {ref.get('pages', '')} {ref.get('figures', '')}"
        )
    frame = record.get("frame")
    if isinstance(frame, dict):
        lines.append(f"Frame points ({len(frame)}):")
        for k, v in frame.items():
            at = v.get("at") if isinstance(v, dict) else None
            lines.append(f"  - {k}: {_scalar(at if at is not None else v)}")
    parts = record.get("parts")
    if isinstance(parts, dict):
        lines.append(f"Parts ({len(parts)}):")
        for k, v in parts.items():
            if not isinstance(v, dict):
                continue
            kind = v.get("kind", "?")
            role = _scalar(v.get("role", ""))
            lines.append(f"  - {k} ({kind}, role={role})")
            for field in ("width", "length", "height", "diameter", "count", "material"):
                if field in v:
                    lines.append(f"      {field}: {_scalar(v[field])}")
    questions = record.get("questions")
    if isinstance(questions, dict):
        lines.append(f"Open questions ({len(questions)}):")
        for qk, qv in questions.items():
            ask = qv.get("ask", "") if isinstance(qv, dict) else str(qv)
            lines.append(f"  - {qk}: {ask[:100]}")
    return lines


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    if len(sys.argv) < 2:
        print("Usage: python scripts/modeling/ingest.py <design2-id>", file=sys.stderr)
        return 2
    kiln_id = sys.argv[1]
    path = ROOT / "examples" / "design2" / f"{kiln_id}.yaml"
    if not path.is_file():
        print(f"Not found: {path}", file=sys.stderr)
        return 1
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    print("\n".join(summarize(data)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
