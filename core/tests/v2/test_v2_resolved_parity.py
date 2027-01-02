"""Cross-engine parity checks between analytical v2 (schema: 2) and OpenCascade (schema: 3)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.design2 import parse as parse_design2
from kilndesigner.resolved.surface import (
    RESOLVED_TO_DESIGN2,
    resolved_bom,
    resolved_detail,
)
from kilndesigner.v2 import bom_from_spec, design_spec, from_design
from kilndesigner.v2.resolve import resolve_spec

EXAMPLES = Path(__file__).parents[3] / "examples"


def _resolved_chamber_volume_m3(report: dict[str, Any]) -> float | None:
    for candidate in (
        report.get("volume_m3"),
        report.get("chamber_volume_m3"),
        (report.get("chamber") or {}).get("volume_m3")
        if isinstance(report.get("chamber"), dict)
        else None,
    ):
        if isinstance(candidate, (int, float)) and candidate > 0:
            return float(candidate)
    return None


def test_all_resolved_to_design2_pairs_exist() -> None:
    assert len(RESOLVED_TO_DESIGN2) >= 50
    for rid, d2id in RESOLVED_TO_DESIGN2.items():
        assert (EXAMPLES / "resolved" / f"{rid}.yaml").is_file(), rid
        assert (EXAMPLES / "archive" / "design2" / f"{d2id}.yaml").is_file(), d2id


@pytest.mark.parametrize(
    "rid",
    ["skutt-km-1227-3", "kahler-salt", "olsen-kit-24", "olsen-oil-drip"],
)
def test_v2_vs_resolved_parity_across_kiln_families(rid: str) -> None:
    d2_path = EXAMPLES / "archive" / "design2" / f"{RESOLVED_TO_DESIGN2[rid]}.yaml"
    spec = from_design(parse_design2(d2_path.read_text(encoding="utf-8"), folder=d2_path.parent))
    res_spec = resolve_spec(spec).spec
    v2_rep = design_spec(res_spec)
    v2_bom = bom_from_spec(res_spec)

    detail = resolved_detail(rid)
    cad_bom = resolved_bom(rid)

    assert cad_bom["totals"]["part_count"] == detail["part_count"]
    assert abs(cad_bom["totals"]["total_volume_m3"] - detail["total_volume_m3"]) <= 2e-3
    assert cad_bom["totals"]["masonry_parts"] > 20
    assert cad_bom["totals"]["estimated_mass_kg"] is not None
    assert cad_bom["totals"]["estimated_mass_kg"] > 50.0

    # Compare solid volume against v2 analytical wall/floor/roof BOM volume where modeled
    if v2_bom.total_volume_m3 > 0.0:
        bom_ratio = cad_bom["totals"]["total_volume_m3"] / v2_bom.total_volume_m3
        assert math.isfinite(bom_ratio)
        assert bom_ratio > 0.0
        if not v2_bom.missing and rid == "skutt-km-1227-3":
            assert 0.4 <= bom_ratio <= 2.5

    # Compare heat cavity volume when both engines expose it
    v2_vol = v2_rep.heat.numbers.get("volume") if v2_rep.heat is not None else None
    cad_vol = _resolved_chamber_volume_m3(detail["report"])
    if isinstance(v2_vol, (int, float)) and v2_vol > 0 and cad_vol is not None:
        assert 0.5 <= (cad_vol / float(v2_vol)) <= 2.0
