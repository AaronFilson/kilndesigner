"""Download one public file (a data sheet PDF) into scratch/sources/ so pdf.py can read it.

    uv.exe run python scripts/modeling/fetch.py <url> [name]

Prints the saved path, size and content type. Sends a generic client name and nothing else.
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    url = sys.argv[1]
    name = sys.argv[2] if len(sys.argv) > 2 else url.rstrip("/").rsplit("/", 1)[-1]
    out = ROOT / "scratch" / "sources"
    out.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (data-sheet reader)"})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            body = reply.read()
            kind = reply.headers.get("Content-Type", "?")
    except Exception as error:
        print(f"FAILED {url}: {error}")
        raise SystemExit(1) from error
    target = out / name
    target.write_bytes(body)
    print(f"{target} {len(body)} bytes {kind}")


if __name__ == "__main__":
    main()
