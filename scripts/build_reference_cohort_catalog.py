"""Build packaged ``core/src/kilndesigner/data/reference_cohort_catalog.json`` from specs."""

from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import yaml


def _build_one(yaml_path: str) -> dict[str, Any]:
    from kilndesigner.v2.reference_cohort import build_reference_profile
    from kilndesigner.v2.spec import load_spec

    spec = load_spec(Path(yaml_path))
    return build_reference_profile(spec).to_dict()


def main(argv: list[str] | None = None) -> int:
    _ = argv
    t0 = time.perf_counter()
    from kilndesigner.v2.reference_data import reference_kiln_ids
    from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR

    ref_ids = set(reference_kiln_ids())
    paths: list[str] = []
    for p in sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml")):
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("mode") != "reference":
            continue
        ref = raw.get("reference")
        if isinstance(ref, dict) and ref.get("kiln") in ref_ids:
            paths.append(str(p))

    profiles: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_build_one, path) for path in paths]
        for fut in as_completed(futs):
            profiles.append(fut.result())

    profiles.sort(key=lambda item: str(item["kiln_id"]))
    out_path = (
        Path(__file__).resolve().parents[1]
        / "core"
        / "src"
        / "kilndesigner"
        / "data"
        / "reference_cohort_catalog.json"
    )
    payload = {"schema": 1, "count": len(profiles), "profiles": profiles}
    out_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        f"Wrote {len(profiles)} reference profiles to {out_path} in {time.perf_counter() - t0:.2f}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
