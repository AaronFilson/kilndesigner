"""Build a resolved kiln and print a short summary, with what changed since the last build.

    uv.exe run python scripts/modeling/kiln.py examples/resolved/skutt-km-1227-3.yaml

Writes the same files as `kilndesigner kiln` to out/<design name>/. The full report is
out/<name>/report.md; read it only when the summary isn't enough.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from kilndesigner.resolved.build import build_kiln, kind_of, load, solid
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes

ROOT = Path(__file__).resolve().parents[2]


def flatten(node: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for key, value in node.items():
            out |= flatten(value, f"{prefix}{key}.")
        return out
    if isinstance(node, list):
        out = {}
        for i, value in enumerate(node):
            key = value.get("name", value.get("path", i)) if isinstance(value, dict) else i
            out |= flatten(value, f"{prefix}{key}.")
        return out
    return {prefix[:-1]: node}


def differs(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) > 1e-6 * max(abs(a), abs(b), 1e-12)
    return a != b


def show(value: Any) -> str:
    return f"{value:.5g}" if isinstance(value, float) else str(value)[:70]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    design = Path(sys.argv[1])
    out = ROOT / "out" / design.stem
    old_file = out / "report.json"
    old = flatten(json.loads(old_file.read_text(encoding="utf-8"))) if old_file.exists() else None
    result, _ = build_kiln(design, out)
    data = result.to_dict()
    print(data["name"])
    for group in ("checks", "rules"):
        for c in data[group]:
            mark = {"agrees": "ok  ", "differs": "DIFF"}.get(c["verdict"], "note")
            print(f"  {mark} {c['name']}: {c['printed']} | {c['model']}")
    loss = data["steady_loss"]
    print(f"  loss at rating {loss['total_W']:.0f} W")
    for key in ("firing", "firing_empty"):
        f = data[key]
        hours = f["time_to_target_s"] / 3600 if f["time_to_target_s"] else float("nan")
        print(
            f"  {key}: {f['load_kg']:.0f} kg, reached={f['reached']}, {hours:.2f} h, "
            f"final {f['final_rate_K_per_h']:.0f} K/h"
        )
    print(f"  {len(data['choices'])} choices; files in {out.relative_to(ROOT)}")
    kiln = load(design)
    sheet = kind_of(kiln).sheet(kiln, solid(kiln))
    t_clashes = label_clashes(sheet)
    g_clashes = geometry_label_clashes(sheet)
    print(f"  sheet clashes: {len(t_clashes)} text, {len(g_clashes)} geometry")
    if old is not None:
        new = flatten(data)
        changed = [k for k in new if k in old and differs(old[k], new[k])]
        added = [k for k in new if k not in old]
        gone = [k for k in old if k not in new]
        skip = (".note", ".working.", ".why")
        changed = [k for k in changed if not any(s in k for s in skip)]
        print(f"  changed since last build: {len(changed)} (+{len(added)} new, -{len(gone)} gone)")
        for k in changed[:40]:
            print(f"    {k}: {show(old[k])} -> {show(new[k])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
