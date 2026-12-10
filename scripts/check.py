"""All the repo's checks in one call, run side by side, with a short summary.

    uv.exe run python scripts/check.py                 quick: static checks + resolved tests
    uv.exe run python scripts/check.py quick <paths>   static checks + those tests
    uv.exe run python scripts/check.py full            static checks + the whole suite, --cov
    add  fix   to run `ruff check --fix` and `ruff format` first

Full logs go to scratch/check/<tool>.log as each check runs; only verdicts and failures are
printed, and what is printed is kept in scratch/check/summary.txt. `full` takes about 15
minutes: start it with run_in_background. A check still running after its limit (10 minutes
quick, 40 full) is stopped and reported as STOP, with the tests that had started and never
ended (the first on each worker is the one that hung).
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
# Seconds before a check is stopped: several times what it takes. Without it one stuck test
# holds the run open for ever (2026-12-04: a worker spun for ten hours in a thread's start).
LIMIT = {"quick": 10 * 60, "full": 40 * 60}
# Seconds before pytest writes the stack of a test that is still running into the log
STUCK = {"quick": 3 * 60, "full": 10 * 60}
TIMED_OUT = -1


def tool(name: str) -> str:
    return str(BIN / f"{name}.exe")


def run(name: str, command: list[str], limit: float) -> tuple[str, int, float, str]:
    """One check, its output written to its log as it runs, stopped after `limit` seconds."""
    start = time.time()
    log = LOGS / f"{name}.log"
    with log.open("wb") as out:
        child = subprocess.Popen(command, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
        try:
            code = child.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            # The whole tree: pytest's workers are grandchildren and outlive their parent
            subprocess.run(
                ["taskkill", "/PID", str(child.pid), "/T", "/F"], capture_output=True, check=False
            )
            child.wait()
            code = TIMED_OUT
    text = log.read_text(encoding="utf-8", errors="replace")
    return name, code, time.time() - start, text


def unfinished(lines: list[str]) -> list[str]:
    """The tests pytest named as started and never as ended: with ``-v`` under xdist a test's
    id is written alone on a line when it starts, and after its worker and verdict when it
    ends. The first of them on each worker is the one that hung; the rest waited behind it."""
    ended = {
        found.group(1)
        for line in lines
        if (
            found := re.search(
                r"\] (?:PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS) (\S+::.+?)\s*$", line
            )
        )
    }
    started = [line.strip() for line in lines if "::" in line and not line.startswith("[")]
    return [name for name in dict.fromkeys(started) if name not in ended]


def judged(name: str, code: int, text: str) -> int:
    """A check's exit code, made a failure where pytest ended well but says its coverage is
    under the floor: its own exit code doesn't always carry that (seen 2026-12-05, 97.95 %
    printed as FAIL beside an exit code of 0)."""
    missed = "Required test coverage" in text and "not reached" in text
    return 1 if name == "pytest" and code == 0 and missed else code


def digest(name: str, code: int, text: str) -> list[str]:
    lines = [line for line in text.splitlines() if line.strip()]
    if code == TIMED_OUT:
        # pytest's faulthandler has written the stack of each test that was still running;
        # where it couldn't (a freed thread state), the tests never ended say which
        stuck = [line.strip() for line in lines if re.search(r"line \d+ in test_", line)]
        if name == "pytest":
            stuck += [f"never ended: {test}" for test in unfinished(lines)[:12]]
        return list(dict.fromkeys([*stuck, *(line.strip() for line in lines[-3:])]))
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
    # -v: each test is named in the log as it starts and ends, so a stopped run says which hung
    pytest = [sys.executable, "-m", "pytest", "-v", "-n", WORKERS, "-p", "no:cacheprovider"]
    pytest += ["-o", f"faulthandler_timeout={STUCK[mode]}"]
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
    said: list[str] = []

    def say(line: str) -> None:
        print(line)
        said.append(line)

    with ThreadPoolExecutor(len(jobs)) as pool:
        limits = [LIMIT[mode]] * len(jobs)
        for name, ended, seconds, text in pool.map(run, jobs.keys(), jobs.values(), limits):
            code = judged(name, ended, text)
            failed += code != 0
            verdict = "PASS" if code == 0 else "STOP" if code == TIMED_OUT else "FAIL"
            say(f"{verdict}  {name:8} {seconds:6.0f} s")
            for line in digest(name, code, text):
                say("      " + line[:200])
    say("ALL PASS" if not failed else f"{failed} FAILED (logs in scratch/check/)")
    # What was printed, kept: a background run's output is not always there to read afterwards
    (LOGS / "summary.txt").write_text(f"{mode}\n" + "\n".join(said) + "\n", encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
