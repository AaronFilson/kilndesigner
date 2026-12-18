"""Tests for reference-backed parametric kiln synthesis (``v2.synthesize``)."""

from __future__ import annotations

import json

import pytest

from kilndesigner.v2.synthesize import (
    KilnDesignBrief,
    find_nearest_references,
    synthesize_kiln,
)


def test_find_nearest_references_ranks_matching_fuel_and_draft() -> None:
    elec = KilnDesignBrief(
        ware_volume_l=200.0,
        target_cone="8",
        fuel_kind="electric",
        draft_kind="none",
        atmosphere="oxidation",
    )
    top_elec = find_nearest_references(elec, top_k=3)
    assert len(top_elec) == 3
    assert any(p.fuel_kind == "electric" for p in top_elec)
    assert all(0.0 <= p.similarity_score <= 1.0 for p in top_elec)

    wood = KilnDesignBrief(
        ware_volume_l=1200.0,
        target_cone="10",
        fuel_kind="wood",
        draft_kind="crossdraft",
        atmosphere="reduction",
    )
    top_wood = find_nearest_references(wood, top_k=3)
    assert len(top_wood) == 3
    assert top_wood[0].fuel_kind == "wood"


@pytest.mark.parametrize(
    "brief",
    [
        KilnDesignBrief(
            ware_volume_l=180.0,
            target_cone="6",
            fuel_kind="electric",
            draft_kind="none",
            atmosphere="oxidation",
            name="Studio Electric",
        ),
        KilnDesignBrief(
            ware_volume_l=550.0,
            target_cone="10",
            fuel_kind="propane",
            draft_kind="downdraft",
            atmosphere="reduction",
            name="Studio Gas Downdraft",
        ),
        KilnDesignBrief(
            ware_volume_l=700.0,
            target_cone="10",
            fuel_kind="wood",
            draft_kind="crossdraft",
            atmosphere="reduction",
            name="Wood Crossdraft",
        ),
        KilnDesignBrief(
            ware_volume_l=500.0,
            target_cone="10",
            fuel_kind="hybrid_electric_gas",
            draft_kind="downdraft",
            atmosphere="salt_soda",
            max_outer_width_m=1.15,
            target_firing_hours=10.0,
            roof_preference="dome",
            name="Width-Constrained Hybrid Dome",
        ),
        KilnDesignBrief(
            ware_volume_l=450.0,
            target_cone="05",
            fuel_kind="propane",
            draft_kind="catenary",
            atmosphere="reduction",
            name="Catenary Cone 05 Gas",
        ),
    ],
)
def test_synthesize_kiln_builds_standing_and_firable_kilns(brief: KilnDesignBrief) -> None:
    res = synthesize_kiln(brief, run_firing=True)
    assert "schema: 2" in res.yaml_text
    assert res.report.statics is not None
    assert res.report.statics.all_stand is True
    assert res.report.heat is not None
    assert len(res.precedents) == 3
    assert res.firing_summary is not None
    peak_key = (
        "peak_setting_temperature"
        if "peak_setting_temperature" in res.firing_summary
        else "peak_setting_k"
    )
    assert res.firing_summary[peak_key] > 1200.0
    assert res.report.spatial_cones is not None
    if brief.max_outer_width_m is not None:
        ch = res.spec.chambers[0]
        assert ch.width is not None
        wall_t = float(ch.walls[0].known_thickness.point)  # type: ignore[union-attr]
        assert float(ch.width.point) + 2.0 * wall_t <= brief.max_outer_width_m + 0.05
    json.dumps(res.to_dict(), allow_nan=False)
