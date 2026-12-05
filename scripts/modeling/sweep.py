"""Vary a resolved kiln's values and fire each variant, one process a core.

    uv.exe run python scripts/modeling/sweep.py examples/resolved/skutt-km-1227-3.yaml
        chamber.material=ifb-k23,ifb-k26 "lid.thickness=3 in,4 in"
        "rating.temperature=2300 degF,2350 degF"        (all on one line)

Each `path=v1,v2,...` is varied on its own about the design as written (add `grid` for every
combination). Prints one row a variant: steady loss at the rating, the loaded firing's time and
last-100-K rate, and the element surface load. Results also go to scratch/sweep/last.json.
Works on the round electric and the box gas kinds (a gas kiln has no surface load).
"""

from __future__ import annotations

import itertools
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def fire(job: tuple[str, dict[str, str]]) -> dict[str, Any]:
    from kilndesigner.resolved import elements, heat
    from kilndesigner.resolved.model import RoundElectricKiln
    from kilndesigner.resolved.round_electric import Geometry

    design, changes = job
    data: dict[str, Any] = yaml.safe_load(Path(design).read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    for path, new in changes.items():
        section, key = path.split(".")
        value: Any = new
        if isinstance(data[section][key]["value"], (int, float)):
            value = float(new) if "." in new else int(new)
        data[section][key] = {"value": value, "choice": "sweep"}
    row: dict[str, Any] = {"variant": ", ".join(f"{k}={v}" for k, v in changes.items()) or "base"}
    try:
        if data.get("kind") == "box-gas":
            from kilndesigner.resolved import box_gas_heat
            from kilndesigner.resolved.box_gas import BoxGasKiln

            gas = BoxGasKiln.model_validate(data)
            row["loss_W"] = box_gas_heat.steady_loss(gas, gas.rating.temperature.kelvin()).total
            climb = box_gas_heat.fire(gas)
            row["reached"] = climb.reached
            row["hours"] = (climb.time_to_target or float("nan")) / 3600
            row["final_K_per_h"] = climb.final_rate
            row["surface_W_in2"] = float("nan")  # no elements
            return row
        kiln = RoundElectricKiln.model_validate(data)
        g = Geometry.of(kiln)
        rating = kiln.rating.temperature.kelvin()
        row["loss_W"] = heat.steady_loss(kiln, rating).total
        firing = heat.fire_at_full_power(kiln)
        row["reached"] = firing.reached
        row["hours"] = (firing.time_to_target or float("nan")) / 3600
        row["final_K_per_h"] = firing.final_rate
        row["surface_W_in2"] = elements.design(kiln, g).surface_load_w_in2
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
    print(f"{'variant':52} {'loss W':>7} {'hours':>6} {'K/h':>5} {'W/in2':>6}")
    for r in rows:
        if "refused" in r:
            print(f"{r['variant'][:52]:52} refused: {r['refused']}")
            continue
        reach = f"{r['hours']:6.2f}" if r["reached"] else "  never"
        print(
            f"{r['variant'][:52]:52} {r['loss_W']:7.0f} {reach} {r['final_K_per_h']:5.0f} "
            f"{r['surface_W_in2']:6.1f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
