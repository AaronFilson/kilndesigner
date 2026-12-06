"""Vary a resolved kiln's values and fire each variant, one process a core.

    uv.exe run python scripts/modeling/sweep.py examples/resolved/skutt-km-1227-3.yaml
        chamber.material=ifb-k23,ifb-k26 "lid.thickness=3 in,4 in"
        "rating.temperature=2300 degF,2350 degF"        (all on one line)

Each `path=v1,v2,...` is varied on its own about the design as written (add `grid` for every
combination). Prints one row a variant: steady loss at the rating, the loaded firing's time and
last-100-K rate, the element surface load, and for a gas kiln what its draft has left over at
the rating, burners full on (negative: it can't carry the gases). Results also go to
scratch/sweep/last.json. Works on every kind (a gas kiln has no surface load).
"""

from __future__ import annotations

import itertools
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def fire(job: tuple[str, dict[str, str]]) -> dict[str, Any]:
    from kilndesigner.resolved.build import kind_of, varied

    design, changes = job
    row: dict[str, Any] = {"variant": ", ".join(f"{k}={v}" for k, v in changes.items()) or "base"}
    try:
        kiln: Any = varied(Path(design), changes, "sweep")
        kind = kind_of(kiln)
        rating = kiln.rating.temperature.kelvin()
        row["loss_W"] = kind.loss(kiln, rating).total
        firing = kind.fire(kiln)
        row["reached"] = firing.reached
        row["hours"] = (firing.time_to_target or float("nan")) / 3600
        row["final_K_per_h"] = firing.final_rate
        # An electric kiln has elements and no draft; a fuel kiln the other way about
        nothing = float("nan")
        row["surface_W_in2"] = kind.surface_load(kiln) if kind.surface_load else nothing
        if kind.draft is not None:
            row["draft_Pa"] = kind.draft(kiln, rating)
    except Exception as error:  # a refusal is a result too
        row["refused"] = str(error)[:120]
    return row


def main() -> int:
    args = sys.argv[1:]
    grid = "grid" in args
    args = [a for a in args if a != "grid"]
    design = args[0]
    axes = {a.split("=", 1)[0]: a.split("=", 1)[1].split(",") for a in args[1:]}
    variants: list[dict[str, str]] = [{}]
    if grid:
        variants += [
            dict(zip(axes, combo, strict=True)) for combo in itertools.product(*axes.values())
        ]
    else:
        variants += [{path: v.strip()} for path, values in axes.items() for v in values]
    workers = max(1, (os.cpu_count() or 2) // 2)
    with ProcessPoolExecutor(workers) as pool:
        rows = list(pool.map(fire, [(design, v) for v in variants]))
    out = ROOT / "scratch" / "sweep"
    out.mkdir(parents=True, exist_ok=True)
    (out / "last.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"{'variant':52} {'loss W':>7} {'hours':>6} {'K/h':>5} {'W/in2':>6} {'draft Pa':>8}")
    for r in rows:
        if "refused" in r:
            print(f"{r['variant'][:52]:52} refused: {r['refused']}")
            continue
        reach = f"{r['hours']:6.2f}" if r["reached"] else "  never"
        print(
            f"{r['variant'][:52]:52} {r['loss_W']:7.0f} {reach} {r['final_K_per_h']:5.0f} "
            f"{r['surface_W_in2']:6.1f} {r.get('draft_Pa', float('nan')):8.1f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
