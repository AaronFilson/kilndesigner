"""Local multi-core task runner tuned for single-threaded BLAS per xdist worker."""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CI_PATH = ROOT / ".github" / "workflows" / "ci.yml"
BLAS_VARS = {
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
}
FAILURE_EXPR = (
    "(test_heat_reference_rows and (suzuki or tobe or kyoto or hotchkiss or "
    "fujiwaras_side_holes) and not bundle_weighs) or "
    "(test_heat_stages and fire_mouth_shut) or "
    "(test_heat_reference_single and (anagama-hole or falcones_fifteen_tons))"
)
SUITE_PRESETS: dict[str, list[str]] = {
    "design2": ["core/tests/test_design2.py", "--dist", "worksteal"],
    "statics": ["core/tests/v2", "-k", "statics", "--dist", "loadfile"],
    "heat-fast": ["core/tests/v2", "-k", "heat", "-m", "not slow", "--dist", "loadfile"],
    "spec": ["core/tests/v2/test_spec.py"],
    "leaf": [
        "core/tests",
        "--ignore=core/tests/v2",
        "--ignore=core/tests/test_design2.py",
        "--ignore=core/tests/test_design2_coverage.py",
        "--dist",
        "loadfile",
    ],
    "surfaces": [
        "api/tests",
        "worker/tests",
        "cli/tests",
        "mcp-server/tests",
        "--dist",
        "loadfile",
    ],
}


def default_workers() -> int:
    return max(1, (os.cpu_count() or 4) // 2)


def build_env(with_cov: bool = False) -> dict[str, str]:
    env = dict(os.environ)
    env.update(BLAS_VARS)
    if with_cov and "COVERAGE_FILE" not in env:
        cov_dir = Path(tempfile.gettempdir()) / "kilndesigner-cov"
        cov_dir.mkdir(parents=True, exist_ok=True)
        env["COVERAGE_FILE"] = str(cov_dir / f".coverage.{os.getpid()}")
    return env


def _run_step(name: str, cmd: list[str], env: dict[str, str]) -> tuple[str, int, float, str]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        cmd,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    elapsed = time.perf_counter() - t0
    output = "\n".join(part for part in (proc.stdout.strip(), proc.stderr.strip()) if part)
    return name, proc.returncode, elapsed, output


def cmd_gate(ns: argparse.Namespace) -> int:
    scripts_dir = Path(sys.executable).parent
    checks: list[tuple[str, list[str]]] = [
        ("ruff-check", [sys.executable, "-m", "ruff", "check", "."]),
        ("ruff-format", [sys.executable, "-m", "ruff", "format", "--check", "."]),
        ("pyright", [sys.executable, "-m", "pyright"]),
        ("lint-imports", [str(scripts_dir / "lint-imports")]),
        ("ci-shards", [sys.executable, str(ROOT / "scripts" / "check_ci_shards.py")]),
    ]
    env = build_env()
    t0 = time.perf_counter()
    failures: list[tuple[str, int, str]] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(checks)) as pool:
        futures = [pool.submit(_run_step, name, cmd, env) for name, cmd in checks]
        for fut in concurrent.futures.as_completed(futures):
            name, rc, elapsed, out = fut.result()
            status = "PASS" if rc == 0 else f"FAIL({rc})"
            print(f"[{status:8s}] {name:<14s} ({elapsed:.2f}s)")
            if rc != 0:
                failures.append((name, rc, out))

    print(f"Gate finished in {time.perf_counter() - t0:.2f}s")
    for name, rc, out in failures:
        print(f"\n=== {name} (exit {rc}) ===")
        print(out)
    return 1 if failures else 0


def _load_ci_shard_map() -> dict[str, list[str]]:
    data: dict[str, Any] = yaml.safe_load(CI_PATH.read_text(encoding="utf-8"))
    jobs: dict[str, Any] = data["jobs"]
    shards: dict[str, list[str]] = {}
    for job_name in ("test-surfaces", "test-design2"):
        if job_name not in jobs:
            continue
        for step in jobs[job_name].get("steps", []):
            run_block = step.get("run")
            if isinstance(run_block, str) and "pytest " in run_block:
                for raw in run_block.splitlines():
                    if "pytest " in raw:
                        _, _, rest = raw.partition("pytest ")
                        shards[job_name] = shlex.split(rest.strip())
                        break
    for entry in jobs["test-core"]["strategy"]["matrix"]["include"]:
        shards[str(entry["shard"])] = shlex.split(str(entry["args"]))
    return shards


def _run_pytest(args: list[str], workers: str, with_cov: bool, durations: int) -> int:
    clean: list[str] = []
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "-n":
            i += 2
            continue
        if tok.startswith("-n="):
            i += 1
            continue
        if not with_cov and tok.startswith("--cov"):
            i += 1
            continue
        clean.append(tok)
        i += 1

    cmd = [sys.executable, "-m", "pytest", *clean]
    if workers != "0":
        cmd.extend(["-n", workers])
    if not with_cov:
        cmd.append("--no-cov")
    if durations > 0 and not any(t.startswith("--durations") for t in clean):
        cmd.append(f"--durations={durations}")

    t0 = time.perf_counter()
    rc = subprocess.run(cmd, cwd=ROOT, env=build_env(with_cov=with_cov)).returncode
    print(f"\nElapsed: {time.perf_counter() - t0:.2f}s (exit {rc})")
    return rc


def cmd_shard(ns: argparse.Namespace) -> int:
    shards = _load_ci_shard_map()
    if ns.list or not ns.name:
        for name, tokens in shards.items():
            print(f"{name:<24s} {' '.join(tokens)}")
        return 0
    if ns.name not in shards:
        print(f"Unknown shard {ns.name!r}. Available: {', '.join(shards)}", file=sys.stderr)
        return 2
    return _run_pytest(shards[ns.name], ns.workers, ns.cov, ns.durations)


def cmd_failures(ns: argparse.Namespace) -> int:
    args = [
        "core/tests/v2/test_heat_reference_rows.py",
        "core/tests/v2/test_heat_stages.py",
        "core/tests/v2/test_heat_reference_single.py",
        "-k",
        FAILURE_EXPR,
        "--dist",
        "loadgroup",
    ]
    return _run_pytest(args, ns.workers, ns.cov, ns.durations)


def cmd_kiln(ns: argparse.Namespace) -> int:
    expr = " or ".join(ns.kids)
    args = [
        "core/tests/v2",
        "core/tests/test_design2.py",
        "-k",
        expr,
        "--dist",
        "loadgroup",
    ]
    return _run_pytest(args, ns.workers, ns.cov, ns.durations)


def cmd_suite(ns: argparse.Namespace) -> int:
    return _run_pytest(list(SUITE_PRESETS[ns.preset]), ns.workers, ns.cov, ns.durations)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_gate = sub.add_parser("gate", help="Run lint, format, pyright, lint-imports, and shard check")
    p_gate.set_defaults(func=cmd_gate)

    def add_common(p: argparse.ArgumentParser, default_durations: int = 20) -> None:
        p.add_argument(
            "-j",
            "--workers",
            default=str(default_workers()),
            help="xdist worker count or 'auto' (default: physical core estimate)",
        )
        p.add_argument("--cov", action="store_true", help="Enable branch coverage into temp dir")
        p.add_argument(
            "--durations", type=int, default=default_durations, help="pytest --durations"
        )

    p_shard = sub.add_parser("shard", help="Run or list CI shards locally")
    p_shard.add_argument("name", nargs="?", help="Shard name from .github/workflows/ci.yml")
    p_shard.add_argument("--list", action="store_true", help="List available CI shards")
    add_common(p_shard, default_durations=20)
    p_shard.set_defaults(func=cmd_shard)

    p_fail = sub.add_parser("failures", help="Run the 36 pre-existing failing v2/heat tests")
    add_common(p_fail, default_durations=15)
    p_fail.set_defaults(func=cmd_failures)

    p_kiln = sub.add_parser("kiln", help="Run v2 & design2 tests matching one or more kiln ids")
    p_kiln.add_argument("kids", nargs="+", help="Kiln id substring(s) for -k matching")
    add_common(p_kiln, default_durations=20)
    p_kiln.set_defaults(func=cmd_kiln)

    p_suite = sub.add_parser("suite", help="Run a preset test suite locally")
    p_suite.add_argument("preset", choices=sorted(SUITE_PRESETS))
    add_common(p_suite, default_durations=20)
    p_suite.set_defaults(func=cmd_suite)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    ns = parser.parse_args(argv)
    return int(ns.func(ns))


if __name__ == "__main__":
    raise SystemExit(main())
