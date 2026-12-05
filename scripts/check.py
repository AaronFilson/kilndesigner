"""All the repo's checks in one call, run side by side, with a short summary.

    uv.exe run python scripts/check.py                 quick: static checks + resolved tests
    uv.exe run python scripts/check.py quick <paths>   static checks + those tests
    uv.exe run python scripts/check.py full            static checks + the whole suite, --cov
    add  fix   to run `ruff check --fix` and `ruff format` first

Full logs go to scratch/check/<tool>.log; only verdicts and failures are printed. `full` takes
about 15-20 minutes: start it with run_in_background.
"""

from __future__ import annotations

import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(sys.executable).parent
LOGS = ROOT / "scratch" / "check"
QUICK = ["core/tests/resolved", "cli/tests/test_cli.py::test_kiln_builds_a_resolved_kiln"]
WORKERS = "8"  # 4 cores, 8 threads


def tool(name: str) -> str:
    return str(BIN / f"{name}.exe")


def run(name: str, command: list[str]) -> tuple[str, int, float, str]:
    start = time.time()
    done = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    text = done.stdout + done.stderr
    (LOGS / f"{name}.log").write_text(text, encoding="utf-8")
    return name, done.returncode, time.time() - start, text


def digest(name: str, code: int, text: str) -> list[str]:
    lines = [line for line in text.splitlines() if line.strip()]
    if name == "pytest":
        keep = [
            line
            for line in lines
            if line.startswith(("FAILED", "ERROR")) or "Total coverage" in line
        ]
        tally = [line for line in lines if re.search(r"\d+ (passed|failed|error)", line)]
        return keep + tally[-1:]
    if code == 0:
        return lines[-1:]
    return lines[-25:]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    args = sys.argv[1:]
    fix = "fix" in args
    args = [a for a in args if a != "fix"]
    mode = args[0] if args and args[0] in ("quick", "full") else "quick"
    paths = [a for a in args if a not in ("quick", "full")] or QUICK
    LOGS.mkdir(parents=True, exist_ok=True)
    if fix:
        for command in (["check", "--fix", "."], ["format", "."]):
            subprocess.run([tool("ruff"), *command], cwd=ROOT, capture_output=True, check=False)
    pytest = [sys.executable, "-m", "pytest", "-q", "-n", WORKERS, "-p", "no:cacheprovider"]
    if mode == "full":
        pytest += ["-m", "not db and not compose", "--cov"]
    else:
        pytest += paths
    jobs = {
        "ruff": [tool("ruff"), "check", "."],
        "format": [tool("ruff"), "format", "--check", "."],
        "pyright": [tool("pyright")],
        "imports": [tool("lint-imports")],
        "pytest": pytest,
    }
    failed = 0
    with ThreadPoolExecutor(len(jobs)) as pool:
        for name, code, seconds, text in pool.map(run, jobs.keys(), jobs.values()):
            failed += code != 0
            print(f"{'PASS' if code == 0 else 'FAIL'}  {name:8} {seconds:6.0f} s")
            for line in digest(name, code, text):
                print("      " + line[:200])
    print("ALL PASS" if not failed else f"{failed} FAILED (logs in scratch/check/)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
