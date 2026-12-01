"""Parallel 52-kiln scoreboard for ``design2`` -> ``v2`` adapters."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import time
from collections import Counter
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DESIGN2_DIR = ROOT / "examples" / "design2"
OLSEN_DIR = ROOT / "examples" / "olsen"

DEFAULT_STAGES: tuple[str, ...] = (
    "spec",
    "statics",
    "heat-geom",
    "statics-spec",
    "heat-spec",
    "setting-spec",
    "draft-path-spec",
)

BENCH_STAGES: tuple[str, ...] = (
    "statics-spec-bench",
    "heat-spec-bench",
)

ALL_STAGES: tuple[str, ...] = (*DEFAULT_STAGES, *BENCH_STAGES)

BENCH_MATERIAL_MAP: dict[str, str] = {
    "dense firebrick, low and medium duty": "firebrick-medium-duty-smithfield",
    "medium-duty firebrick": "firebrick-medium-duty-smithfield",
    "intermediate-duty fire-clay brick": "firebrick-medium-duty-smithfield",
    "fire brick": "firebrick-medium-duty-smithfield",
    "brick": "building-brick-common",
    "bricks": "building-brick-common",
    "common building bricks used throughout Spain": "building-brick-common",
    "hard-burnt brick": "building-brick-common",
    "insulating brick": "ifb-k23",
    "castable": "kast-o-lite-26-li-plus",
}

# Must be set before importing numpy/scipy/trimesh in spawned workers
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")


@cache
def _wood_products() -> Any:
    from kilndesigner.v2.heat import gas

    return gas.products(gas.wood(0.12, 19.0e6), 1.0, 293.15)


@dataclass(frozen=True)
class Outcome:
    kiln: str
    stage: str
    status: str  # PASS | REFUSED | ERROR
    detail: str
    elapsed: float


def _reference_files() -> list[tuple[str, Path]]:
    rows: list[tuple[str, Path]] = []
    for path in sorted(DESIGN2_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("mode") != "reference":
            continue
        ref = raw.get("reference")
        kid = str(ref.get("kiln")) if isinstance(ref, dict) and ref.get("kiln") else path.stem
        rows.append((kid, path))
    return sorted(rows, key=lambda x: x[0])


def _normalize_reason(detail: str) -> str:
    line = detail.strip().splitlines()[0] if detail.strip() else "unknown"
    return line[:100] + ("..." if len(line) > 100 else "")


def _eval_kiln(task: tuple[str, Path, tuple[str, ...]]) -> list[Outcome]:
    kid, design2_path, stages = task
    out: list[Outcome] = []

    if "spec" in stages:
        from kilndesigner.v2.spec import load_spec

        t0 = time.perf_counter()
        try:
            spec = load_spec(design2_path)
            detail = f"chambers={len(spec.chambers)}, missing={len(spec.missing)}"
            out.append(Outcome(kid, "spec", "PASS", detail, time.perf_counter() - t0))
        except Exception as exc:
            out.append(
                Outcome(
                    kid, "spec", "ERROR", f"{type(exc).__name__}: {exc}", time.perf_counter() - t0
                )
            )

    v1_path = OLSEN_DIR / f"{kid}.yaml"
    if "statics" in stages:
        from kilndesigner.designfile import load_design
        from kilndesigner.v2.statics import kiln as st_kiln
        from kilndesigner.v2.statics.kiln import statics

        t0 = time.perf_counter()
        spec_fn = getattr(st_kiln, "statics_spec", None)
        try:
            if callable(spec_fn):
                from kilndesigner.v2.spec import load_spec

                res: Any = spec_fn(load_spec(design2_path))
            elif not v1_path.exists():
                out.append(
                    Outcome(kid, "statics", "REFUSED", "missing v1 file", time.perf_counter() - t0)
                )
                res = None
            else:
                res = statics(load_design(v1_path))
            if res is not None:
                if res.missing:
                    out.append(
                        Outcome(
                            kid, "statics", "REFUSED", str(res.missing), time.perf_counter() - t0
                        )
                    )
                elif res.all_stand is True:
                    out.append(Outcome(kid, "statics", "PASS", res.kind, time.perf_counter() - t0))
                else:
                    out.append(
                        Outcome(
                            kid,
                            "statics",
                            "REFUSED",
                            f"{res.kind}: stands={res.stands}",
                            time.perf_counter() - t0,
                        )
                    )
        except Exception as exc:
            out.append(
                Outcome(
                    kid,
                    "statics",
                    "ERROR",
                    f"{type(exc).__name__}: {exc}",
                    time.perf_counter() - t0,
                )
            )

    if "heat-geom" in stages:
        from kilndesigner.designfile import load_design
        from kilndesigner.v2.heat import chamber as ch_mod
        from kilndesigner.v2.heat import draft as dr_mod
        from kilndesigner.v2.heat import draft_kiln as dk_mod

        t0 = time.perf_counter()
        ch: Any = None
        pth: Any = None
        try:
            spec_ch = getattr(ch_mod, "chamber_spec", None)
            spec_path = getattr(dr_mod, "spec_path", None)
            if callable(spec_ch) and callable(spec_path):
                from kilndesigner.v2.spec import load_spec

                sp = load_spec(design2_path)
                ch = spec_ch(sp, path=True)
                pth = spec_path(sp)
            elif not v1_path.exists():
                out.append(
                    Outcome(
                        kid, "heat-geom", "REFUSED", "missing v1 file", time.perf_counter() - t0
                    )
                )
            else:
                k = load_design(v1_path)
                ch = ch_mod.chamber(k, path=True)
                pth = dk_mod.kiln_path(k)
            if ch is not None and pth is not None:
                out.append(
                    Outcome(
                        kid,
                        "heat-geom",
                        "PASS",
                        f"zones={len(ch.gas)}, elements={len(pth.elements)}",
                        time.perf_counter() - t0,
                    )
                )
        except (ch_mod.NotModelledError, dr_mod.NotModelledError, ValueError) as exc:
            out.append(Outcome(kid, "heat-geom", "REFUSED", str(exc), time.perf_counter() - t0))
        except Exception as exc:
            out.append(
                Outcome(
                    kid,
                    "heat-geom",
                    "ERROR",
                    f"{type(exc).__name__}: {exc}",
                    time.perf_counter() - t0,
                )
            )

    if "statics-spec" in stages:
        from kilndesigner.v2.spec import load_spec
        from kilndesigner.v2.statics.from_spec import statics_from_spec

        t0 = time.perf_counter()
        try:
            res = statics_from_spec(load_spec(design2_path))
            if res.missing:
                out.append(
                    Outcome(
                        kid, "statics-spec", "REFUSED", str(res.missing), time.perf_counter() - t0
                    )
                )
            elif res.all_stand is True:
                out.append(Outcome(kid, "statics-spec", "PASS", res.kind, time.perf_counter() - t0))
            else:
                out.append(
                    Outcome(
                        kid,
                        "statics-spec",
                        "REFUSED",
                        f"{res.kind}: stands={res.stands}",
                        time.perf_counter() - t0,
                    )
                )
        except Exception as exc:
            out.append(
                Outcome(
                    kid,
                    "statics-spec",
                    "ERROR",
                    f"{type(exc).__name__}: {exc}",
                    time.perf_counter() - t0,
                )
            )

    if "heat-spec" in stages:
        from kilndesigner.v2.errors import NotModelledError
        from kilndesigner.v2.report import heat_report_from_spec
        from kilndesigner.v2.spec import load_spec

        t0 = time.perf_counter()
        try:
            hr = heat_report_from_spec(load_spec(design2_path))
            if hr.missing:
                first = f"{hr.missing[0].path}: {hr.missing[0].reason}"
                out.append(Outcome(kid, "heat-spec", "REFUSED", first, time.perf_counter() - t0))
            else:
                out.append(Outcome(kid, "heat-spec", "PASS", hr.message, time.perf_counter() - t0))
        except NotModelledError as exc:
            out.append(Outcome(kid, "heat-spec", "REFUSED", str(exc), time.perf_counter() - t0))
        except Exception as exc:
            out.append(
                Outcome(
                    kid,
                    "heat-spec",
                    "ERROR",
                    f"{type(exc).__name__}: {exc}",
                    time.perf_counter() - t0,
                )
            )

    if "setting-spec" in stages:
        from kilndesigner.v2.errors import NotModelledError
        from kilndesigner.v2.heat.setting import load_from_spec
        from kilndesigner.v2.spec import load_spec

        t0 = time.perf_counter()
        try:
            sp = load_spec(design2_path)
            lo = load_from_spec(sp, end="least")
            nom = load_from_spec(sp, end="nominal")
            hi = load_from_spec(sp, end="most")
            vol = (nom.hi[0] - nom.lo[0]) * (nom.hi[1] - nom.lo[1]) * (nom.hi[2] - nom.lo[2])
            if not (0.0 < lo.mass < nom.mass < hi.mass) or vol <= 0.0:
                detail = (
                    f"invalid band/volume: {lo.mass:.2f}/{nom.mass:.2f}/{hi.mass:.2f}, "
                    f"vol={vol:.4f}"
                )
                out.append(Outcome(kid, "setting-spec", "ERROR", detail, time.perf_counter() - t0))
            else:
                detail = (
                    f"mass={lo.mass:.1f}-{hi.mass:.1f} kg (nom {nom.mass:.1f}), vol={vol:.2f} m^3"
                )
                out.append(Outcome(kid, "setting-spec", "PASS", detail, time.perf_counter() - t0))
        except NotModelledError as exc:
            out.append(Outcome(kid, "setting-spec", "REFUSED", str(exc), time.perf_counter() - t0))
        except Exception as exc:
            out.append(
                Outcome(
                    kid,
                    "setting-spec",
                    "ERROR",
                    f"{type(exc).__name__}: {exc}",
                    time.perf_counter() - t0,
                )
            )

    if "draft-path-spec" in stages:
        from kilndesigner.v2.errors import NotModelledError
        from kilndesigner.v2.heat import draft as dr
        from kilndesigner.v2.heat.from_spec import draft_path_from_spec
        from kilndesigner.v2.spec import load_spec

        t0 = time.perf_counter()
        try:
            path = draft_path_from_spec(load_spec(design2_path))
            wood = _wood_products()
            temps = dict.fromkeys(path.zones, 1200.0)
            flow = dr.draw(path, temps, wood)
            np_z = dr.neutral_plane(path, temps, flow.air, wood)
            if flow.air <= 0.0 or np_z is None or not math.isfinite(np_z):
                detail = (
                    f"non-positive flow or missing neutral plane (air={flow.air:.4f}, np={np_z})"
                )
                out.append(
                    Outcome(kid, "draft-path-spec", "REFUSED", detail, time.perf_counter() - t0)
                )
            else:
                detail = (
                    f"zones={len(path.zones)}, elements={len(path.elements)}, "
                    f"air={flow.air:.3f} kg/s, np={np_z:.2f} m"
                )
                out.append(
                    Outcome(kid, "draft-path-spec", "PASS", detail, time.perf_counter() - t0)
                )
        except NotModelledError as exc:
            out.append(
                Outcome(kid, "draft-path-spec", "REFUSED", str(exc), time.perf_counter() - t0)
            )
        except Exception as exc:
            out.append(
                Outcome(
                    kid,
                    "draft-path-spec",
                    "ERROR",
                    f"{type(exc).__name__}: {exc}",
                    time.perf_counter() - t0,
                )
            )

    if "statics-spec-bench" in stages:
        from kilndesigner.v2.spec import load_spec
        from kilndesigner.v2.statics.from_spec import statics_from_spec

        t0 = time.perf_counter()
        try:
            res = statics_from_spec(load_spec(design2_path), material_map=BENCH_MATERIAL_MAP)
            if res.missing:
                out.append(
                    Outcome(
                        kid,
                        "statics-spec-bench",
                        "REFUSED",
                        str(res.missing),
                        time.perf_counter() - t0,
                    )
                )
            elif res.all_stand is True:
                out.append(
                    Outcome(kid, "statics-spec-bench", "PASS", res.kind, time.perf_counter() - t0)
                )
            else:
                out.append(
                    Outcome(
                        kid,
                        "statics-spec-bench",
                        "REFUSED",
                        f"{res.kind}: stands={res.stands}",
                        time.perf_counter() - t0,
                    )
                )
        except Exception as exc:
            out.append(
                Outcome(
                    kid,
                    "statics-spec-bench",
                    "ERROR",
                    f"{type(exc).__name__}: {exc}",
                    time.perf_counter() - t0,
                )
            )

    if "heat-spec-bench" in stages:
        from kilndesigner.v2.errors import NotModelledError
        from kilndesigner.v2.heat import gas
        from kilndesigner.v2.report import heat_report_from_spec
        from kilndesigner.v2.spec import load_spec

        t0 = time.perf_counter()
        try:
            sp = load_spec(design2_path)
            kinds = {f.fuel_kind for f in sp.fuels if f.fuel_kind}
            fuel_override: Any = None
            if sp.burners and not kinds:
                fuel_override = gas.propane()
            elif "wood" in kinds:
                fuel_override = gas.wood(0.12, 19.0e6)
            hr = heat_report_from_spec(sp, wood=fuel_override)
            if hr.missing:
                first = f"{hr.missing[0].path}: {hr.missing[0].reason}"
                out.append(
                    Outcome(kid, "heat-spec-bench", "REFUSED", first, time.perf_counter() - t0)
                )
            else:
                out.append(
                    Outcome(kid, "heat-spec-bench", "PASS", hr.message, time.perf_counter() - t0)
                )
        except NotModelledError as exc:
            out.append(
                Outcome(kid, "heat-spec-bench", "REFUSED", str(exc), time.perf_counter() - t0)
            )
        except Exception as exc:
            out.append(
                Outcome(
                    kid,
                    "heat-spec-bench",
                    "ERROR",
                    f"{type(exc).__name__}: {exc}",
                    time.perf_counter() - t0,
                )
            )

    return out


def run_sweep(
    stages: tuple[str, ...], workers: int, kilns: tuple[str, ...] | None = None
) -> list[Outcome]:
    items = _reference_files()
    if kilns:
        wanted = set(kilns)
        items = [(kid, path) for kid, path in items if kid in wanted]
    tasks = [(kid, path, stages) for kid, path in items]
    outcomes: list[Outcome] = []
    if workers <= 1 or len(tasks) <= 1:
        for task in tasks:
            outcomes.extend(_eval_kiln(task))
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
            for chunk in pool.map(_eval_kiln, tasks):
                outcomes.extend(chunk)
    return outcomes


def _print_report(outcomes: list[Outcome], stages: tuple[str, ...], total_s: float) -> None:
    print(
        f"Adapter sweep completed in {total_s:.2f}s across {len({o.kiln for o in outcomes})} kilns"
    )
    for stage in stages:
        rows = [o for o in outcomes if o.stage == stage]
        counts = Counter(o.status for o in rows)
        print(
            f"\n[{stage}] PASS={counts['PASS']}  "
            f"REFUSED={counts['REFUSED']}  ERROR={counts['ERROR']}"
        )
        blockers: Counter[str] = Counter(
            _normalize_reason(o.detail) for o in rows if o.status != "PASS"
        )
        if blockers:
            print("  Top blockers:")
            for reason, n in blockers.most_common(10):
                print(f"    {n:2d}x {reason}")


def _compare(outcomes: list[Outcome], prev_path: Path) -> None:
    prev_raw = json.loads(prev_path.read_text(encoding="utf-8"))
    prev = {(r["stage"], r["kiln"]): r["status"] for r in prev_raw["outcomes"]}
    now = {(o.stage, o.kiln): o.status for o in outcomes}
    unblocked = sorted(k for k, st in now.items() if st == "PASS" and prev.get(k) != "PASS")
    regressed = sorted(k for k, st in now.items() if st != "PASS" and prev.get(k) == "PASS")
    print(f"\nDiff vs {prev_path}: +{len(unblocked)} unblocked, -{len(regressed)} regressed")
    for st, kid in unblocked:
        print(f"  + [{st}] {kid}")
    for st, kid in regressed:
        print(f"  - [{st}] {kid}")


def main(argv: list[str] | None = None) -> int:
    default_j = max(1, (os.cpu_count() or 4) // 2)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        choices=(*ALL_STAGES, "all"),
        default="all",
        help="Pipeline stage to sweep",
    )
    parser.add_argument(
        "--benchmark-assumptions",
        action="store_true",
        help="Also run opt-in benchmark stages with explicit caller-supplied fuel/material maps",
    )
    parser.add_argument("-j", "--workers", type=int, default=default_j, help="Worker processes")
    parser.add_argument("--kiln", nargs="+", help="Restrict sweep to specific kiln id(s)")
    parser.add_argument("--save", type=Path, help="Save JSON snapshot for later diffing")
    parser.add_argument("--compare", type=Path, help="Compare against a saved JSON snapshot")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    ns = parser.parse_args(argv)

    stages = (
        (*DEFAULT_STAGES, *BENCH_STAGES)
        if ns.stage == "all" and ns.benchmark_assumptions
        else (DEFAULT_STAGES if ns.stage == "all" else (ns.stage,))
    )
    t0 = time.perf_counter()
    outcomes = run_sweep(stages, workers=ns.workers, kilns=tuple(ns.kiln) if ns.kiln else None)
    elapsed = time.perf_counter() - t0
    payload = {
        "elapsed": elapsed,
        "stages": list(stages),
        "outcomes": [asdict(o) for o in outcomes],
    }

    if ns.save:
        ns.save.parent.mkdir(parents=True, exist_ok=True)
        ns.save.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    if ns.json:
        print(json.dumps(payload, indent=2))
        return 0

    _print_report(outcomes, stages, elapsed)
    if ns.compare:
        _compare(outcomes, ns.compare)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
