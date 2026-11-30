"""Verify that CI test shards in ``.github/workflows/ci.yml`` partition every test cleanly."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shlex
import subprocess
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
BASELINE_TARGETS = ("api/tests", "worker/tests", "cli/tests", "mcp-server/tests", "core/tests")
BASELINE_MARKERS = "not compose"


@dataclass(frozen=True)
class ShardSpec:
    name: str
    args: tuple[str, ...]
    marker_expr: str | None = BASELINE_MARKERS


@dataclass(frozen=True)
class CollectionResult:
    name: str
    node_ids: frozenset[str]
    elapsed: float


def _strip_runtime_flags(tokens: list[str]) -> tuple[str, ...]:
    out: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok in {"-n", "--dist"}:
            i += 2
            continue
        if tok.startswith(("--dist=", "-n=", "--cov")):
            i += 1
            continue
        out.append(tok)
        i += 1
    return tuple(out)


def _extract_pytest_tokens(run_block: str) -> list[str]:
    for raw_line in run_block.splitlines():
        line = raw_line.strip()
        if "pytest " in line:
            _, _, rest = line.partition("pytest ")
            return shlex.split(rest)
    raise ValueError(f"no `pytest` invocation found in run block: {run_block!r}")


def load_ci_shards(ci_path: Path = CI_PATH) -> list[ShardSpec]:
    data: dict[str, Any] = yaml.safe_load(ci_path.read_text(encoding="utf-8"))
    jobs: dict[str, Any] = data["jobs"]
    shards: list[ShardSpec] = []

    for job_name in ("test-surfaces", "test-design2"):
        if job_name not in jobs:
            continue
        for step in jobs[job_name].get("steps", []):
            run_block = step.get("run")
            if isinstance(run_block, str) and "pytest " in run_block:
                tokens = _extract_pytest_tokens(run_block)
                shards.append(ShardSpec(job_name, _strip_runtime_flags(tokens)))
                break

    for entry in jobs["test-core"]["strategy"]["matrix"]["include"]:
        tokens = shlex.split(str(entry["args"]))
        shards.append(ShardSpec(str(entry["shard"]), _strip_runtime_flags(tokens)))

    return shards


def _child_env() -> dict[str, str]:
    env = dict(os.environ)
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("MKL_NUM_THREADS", "1")
    env.setdefault(
        "KILNDESIGNER_TEST_DATABASE_URL", "postgresql+asyncpg://unused:unused@localhost/u"
    )
    env.setdefault("KILNDESIGNER_TEST_REDIS_URL", "redis://localhost:6379/15")
    return env


def collect_tests(spec: ShardSpec, root: Path = ROOT) -> CollectionResult:
    cmd = [sys.executable, "-m", "pytest", *spec.args]
    if spec.marker_expr and "-m" not in spec.args:
        cmd.extend(["-m", spec.marker_expr])
    cmd.extend(["--collect-only", "-q", "--no-cov"])
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=root,
        env=_child_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    elapsed = time.perf_counter() - t0
    if proc.returncode != 0:
        raise RuntimeError(
            f"collection failed for {spec.name} ({proc.returncode}):\n"
            f"cmd: {' '.join(cmd)}\n{proc.stdout}\n{proc.stderr}"
        )
    node_ids = frozenset(
        line.strip()
        for line in proc.stdout.splitlines()
        if "::" in line and not line.lstrip().startswith(("=", "<"))
    )
    return CollectionResult(spec.name, node_ids, elapsed)


def check_partition(
    ci_path: Path = CI_PATH, workers: int | None = None
) -> tuple[bool, dict[str, Any]]:
    shards = load_ci_shards(ci_path)
    baseline = ShardSpec("baseline", BASELINE_TARGETS, BASELINE_MARKERS)
    tasks = [baseline, *shards]
    max_workers = workers or min(len(tasks), max(2, os.cpu_count() or 4))

    results: dict[str, CollectionResult] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {pool.submit(collect_tests, task): task.name for task in tasks}
        for fut in concurrent.futures.as_completed(future_map):
            res = fut.result()
            results[res.name] = res

    expected = results["baseline"].node_ids
    seen_in: dict[str, list[str]] = defaultdict(list)
    shard_rows: list[dict[str, Any]] = []
    for shard in shards:
        res = results[shard.name]
        shard_rows.append({"shard": shard.name, "tests": len(res.node_ids), "elapsed": res.elapsed})
        for node_id in res.node_ids:
            seen_in[node_id].append(shard.name)

    union = frozenset(seen_in)
    missing = sorted(expected - union)
    extra = sorted(union - expected)
    overlaps = {nid: names for nid, names in sorted(seen_in.items()) if len(names) > 1}
    ok = not missing and not extra and not overlaps

    payload = {
        "ok": ok,
        "baseline_count": len(expected),
        "baseline_elapsed": results["baseline"].elapsed,
        "shard_sum": sum(row["tests"] for row in shard_rows),
        "union_count": len(union),
        "shards": shard_rows,
        "missing": missing,
        "extra": extra,
        "overlaps": overlaps,
    }
    return ok, payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ci", type=Path, default=CI_PATH, help="Path to workflow YAML")
    parser.add_argument("-j", "--workers", type=int, default=None, help="Parallel collectors")
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    ns = parser.parse_args(argv)

    ok, report = check_partition(ns.ci, workers=ns.workers)
    if ns.json:
        print(json.dumps(report, indent=2))
        return 0 if ok else 1

    print(f"{'Shard':<24} {'Tests':>7} {'Time (s)':>9}")
    print("-" * 42)
    for row in report["shards"]:
        print(f"{row['shard']:<24} {row['tests']:>7d} {row['elapsed']:>9.2f}")
    print("-" * 42)
    print(
        f"{'Union / Baseline':<24} {report['union_count']:>3d}/{report['baseline_count']:<3d} "
        f"{report['baseline_elapsed']:>9.2f}"
    )
    print(
        f"missing={len(report['missing'])} extra={len(report['extra'])} "
        f"overlaps={len(report['overlaps'])}"
    )

    if report["missing"]:
        print("\nMissing tests:")
        for nid in report["missing"]:
            print(f"  - {nid}")
    if report["extra"]:
        print("\nExtra tests:")
        for nid in report["extra"]:
            print(f"  + {nid}")
    if report["overlaps"]:
        print("\nOverlapping tests:")
        for nid, owners in report["overlaps"].items():
            print(f"  * {nid}: {', '.join(owners)}")

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
