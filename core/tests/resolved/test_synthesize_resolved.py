"""Tests for direct v2-brief-to-schema-3 brick-by-brick kiln CAD synthesis."""

from __future__ import annotations

import json

import pytest

from kilndesigner.resolved import build, laid
from kilndesigner.resolved.solid import box, cylinder_at, less
from kilndesigner.resolved.surface import resolved_preview_from_yaml
from kilndesigner.resolved.synthesize import synthesize_resolved
from kilndesigner.v2.synthesize import KilnDesignBrief


@pytest.mark.parametrize(
    ("brief", "expected_kind"),
    [
        (
            KilnDesignBrief(
                ware_volume_l=180.0,
                target_cone="6",
                fuel_kind="electric",
                draft_kind="none",
                atmosphere="oxidation",
                name="Studio Electric 180L",
            ),
            "box-electric",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=650.0,
                target_cone="10",
                fuel_kind="electric",
                draft_kind="none",
                atmosphere="oxidation",
                max_outer_width_m=1.4,
                target_firing_hours=7.0,
                name="Large 3-Phase Electric",
            ),
            "box-electric",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=320.0,
                target_cone="10",
                fuel_kind="propane",
                draft_kind="catenary",
                atmosphere="reduction",
                name="Catenary Propane 320L",
            ),
            "catenary",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=900.0,
                target_cone="06",
                fuel_kind="natural_gas",
                draft_kind="downdraft",
                roof_preference="catenary",
                atmosphere="oxidation",
                max_outer_width_m=1.7,
                target_firing_hours=9.5,
                name="Large Catenary NG",
            ),
            "catenary",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=200.0,
                target_cone="10",
                fuel_kind="wood",
                draft_kind="crossdraft",
                atmosphere="reduction",
                max_outer_width_m=1.55,
                name="Small Wood Groundhog",
            ),
            "groundhog",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=1100.0,
                target_cone="10",
                fuel_kind="wood",
                draft_kind="crossdraft",
                atmosphere="oxidation",
                name="Large Wood Groundhog",
            ),
            "groundhog",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=350.0,
                target_cone="10",
                fuel_kind="propane",
                draft_kind="crossdraft",
                atmosphere="reduction",
                name="Crossdraft Studio",
            ),
            "crossdraft",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=480.0,
                target_cone="04",
                fuel_kind="natural_gas",
                draft_kind="downdraft",
                atmosphere="salt_soda",
                max_outer_width_m=1.6,
                target_firing_hours=10.0,
                name="Salt Crossdraft",
            ),
            "crossdraft",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=300.0,
                target_cone="unknown",
                fuel_kind="oil",
                draft_kind="crossdraft",
                atmosphere="oxidation",
                name="Oil Crossdraft",
            ),
            "crossdraft",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=300.0,
                target_cone="8",
                fuel_kind="hybrid_electric_gas",
                draft_kind="downdraft",
                atmosphere="oxidation",
                name="Hybrid Gas+Electric",
            ),
            "crossdraft",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=140.0,
                target_cone="8",
                fuel_kind="electric",
                draft_kind="none",
                roof_preference="flat",
                atmosphere="oxidation",
                name="Studio Round Electric 140L",
            ),
            "round-electric",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=500.0,
                target_cone="10",
                fuel_kind="natural_gas",
                draft_kind="updraft",
                atmosphere="oxidation",
                name="Updraft Studio 500L",
            ),
            "updraft-box",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=450.0,
                target_cone="10",
                fuel_kind="propane",
                draft_kind="downdraft",
                roof_preference="vault",
                atmosphere="reduction",
                max_outer_width_m=1.45,
                name="Box Gas Vault 450L",
            ),
            "box-gas",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=500.0,
                target_cone="10",
                fuel_kind="propane",
                draft_kind="downdraft",
                atmosphere="reduction",
                max_outer_width_m=1.35,
                name="Downdraft Fiber Gas 500L",
            ),
            "downdraft-fuel",
        ),
        (
            KilnDesignBrief(
                ware_volume_l=420.0,
                target_cone="10",
                fuel_kind="oil",
                draft_kind="downdraft",
                atmosphere="reduction",
                name="Oil Drip Downdraft 420L",
            ),
            "downdraft-fuel",
        ),
    ],
)
def test_synthesize_resolved_builds_valid_brick_cad(
    brief: KilnDesignBrief, expected_kind: str
) -> None:
    res = synthesize_resolved(brief, tolerance_mm=8.0)
    assert res.kind == expected_kind
    assert f"kind: {expected_kind}" in res.yaml_text
    assert res.detail["part_count"] > 20
    assert res.detail["total_volume_m3"] > 0.0
    assert res.mesh["parts"]
    assert "<svg" in res.sheet_svg
    assert len(res.precedents) == 3
    assert res.design_rationale
    payload = res.to_dict()
    json.dumps(payload, allow_nan=False)


def test_synthesize_resolved_kind_override_and_width_caps() -> None:
    tight_round = KilnDesignBrief(
        ware_volume_l=400.0,
        target_cone="10",
        fuel_kind="electric",
        draft_kind="none",
        roof_preference="flat",
        atmosphere="oxidation",
        max_outer_width_m=0.30,
        name="Clamped Round",
    )
    res_round = synthesize_resolved(tight_round, tolerance_mm=10.0)
    assert res_round.kind == "round-electric"
    assert res_round.detail["part_count"] > 20

    updraft_wide = KilnDesignBrief(
        ware_volume_l=950.0,
        target_cone="10",
        fuel_kind="propane",
        draft_kind="updraft",
        atmosphere="reduction",
        max_outer_width_m=1.6,
        name="Wide Updraft Override",
    )
    res_up = synthesize_resolved(updraft_wide, tolerance_mm=10.0, kind="updraft-box")
    assert res_up.kind == "updraft-box"
    assert res_up.detail["part_count"] > 20


def test_synthesize_resolved_updraft_car_with_rails_and_plumbing() -> None:
    car_brief = KilnDesignBrief(
        ware_volume_l=800.0,
        target_cone="10",
        fuel_kind="natural_gas",
        draft_kind="updraft",
        atmosphere="oxidation",
        max_outer_width_m=2.0,
        name="Studio Car 800L",
    )
    res = synthesize_resolved(car_brief, kind="updraft-car", tolerance_mm=12.0)
    assert res.kind == "updraft-car"
    assert "kind: updraft-car" in res.yaml_text
    assert "car_rails:" in res.yaml_text
    assert res.detail["part_count"] > 200
    assert res.detail["counts_by_kind"].get("burner", 0) >= 8
    assert res.detail["counts_by_kind"].get("plumbing", 0) == 1
    assert res.detail["counts_by_kind"].get("steel", 0) >= 16
    assert res.detail["total_volume_m3"] > 0.0
    assert any(p["name"].endswith("car rail") for p in res.mesh["parts"])
    json.dumps(res.to_dict(), allow_nan=False)

    small_propane = KilnDesignBrief(
        ware_volume_l=200.0,
        target_cone="6",
        fuel_kind="propane",
        draft_kind="updraft",
        atmosphere="reduction",
        name="Small Propane Car",
    )
    res_lp = synthesize_resolved(small_propane, kind="updraft-car", tolerance_mm=12.0)
    assert res_lp.kind == "updraft-car"
    assert "fuel:" in res_lp.yaml_text
    assert "propane" in res_lp.yaml_text
    assert res_lp.detail["part_count"] > 100


def test_resolved_preview_from_yaml_round_trip() -> None:
    brief = KilnDesignBrief(
        ware_volume_l=120.0,
        target_cone="6",
        fuel_kind="electric",
        draft_kind="none",
        atmosphere="oxidation",
        name="RT Check",
    )
    res = synthesize_resolved(brief, tolerance_mm=10.0)
    preview = resolved_preview_from_yaml(res.yaml_text, model_id="rt-check", tolerance_mm=10.0)
    assert preview["detail"]["id"] == "rt-check"
    assert preview["detail"]["part_count"] == res.detail["part_count"]


def test_synthesize_resolved_large_electric_900l() -> None:
    brief = KilnDesignBrief(
        ware_volume_l=900.0,
        target_cone="6",
        fuel_kind="electric",
        draft_kind="none",
        atmosphere="oxidation",
        name="Large Electric 900L",
    )
    res = synthesize_resolved(brief, tolerance_mm=10.0)
    assert res.kind == "box-electric"
    assert res.detail["part_count"] > 100
    assert res.detail["total_volume_m3"] > 0.0


def test_build_loads_and_laid_helpers_edge_cases() -> None:
    with pytest.raises(ValueError, match="no kind of kiln"):
        build.loads("schema: 3\nkind: nonexistent-kind\n", label="bad.yaml")

    # Exercise mask miss, cutter miss/hit, and split-brick pieces in coursed_wall_parts
    miss_mask = box((10.0, 10.0, 10.0), (11.0, 11.0, 11.0))
    assert (
        laid.coursed_wall_parts(
            "empty", "wall", "ifb-k23", (0.0, 0.0, 0.0), (0.4, 0.1, 0.2), "x", mask=miss_mask
        )
        == []
    )
    split_cutter = box((0.08, -0.1, 0.0), (0.14, 0.2, 0.2))
    miss_cutter = box((5.0, 5.0, 5.0), (5.5, 5.5, 5.5))
    bricks = laid.coursed_wall_parts(
        "split",
        "wall",
        "ifb-k23",
        (0.0, 0.0, 0.0),
        (0.2286, 0.1143, 0.0635),
        "x",
        cutters=[split_cutter, miss_cutter],
    )
    assert len(bricks) == 2
    assert any("." in p.name for p in bricks)

    # Full-volume cutter followed by another triggers early break in _cut_pieces
    full_cutter = box((-1.0, -1.0, -1.0), (1.0, 1.0, 1.0))
    assert (
        laid.coursed_wall_parts(
            "gone",
            "wall",
            "ifb-k23",
            (0.0, 0.0, 0.0),
            (0.2286, 0.1143, 0.0635),
            "x",
            cutters=[full_cutter, miss_cutter],
        )
        == []
    )

    # Semicircular arch ring with even max_voussoirs and a cutter splitting the central keystone
    import math

    outer = cylinder_at((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), 0.30, 0.20)
    inner = cylinder_at((0.0, -0.01, 0.0), (0.0, 1.0, 0.0), 0.20, 0.22)
    lower = box((-0.4, -0.01, -0.4), (0.4, 0.21, 0.0))
    ring = less(less(outer, inner), lower)
    splitter = box((-0.2, 0.08, 0.18), (0.2, 0.12, 0.32))
    arch_parts = laid.radial_arch_parts(
        "arch",
        "arch",
        "ifb-k23",
        ring,
        centre_z=0.0,
        sweep_angle=math.pi / 2,
        outer_radius=0.30,
        y0=0.0,
        y1=0.20,
        max_voussoirs=8,
        max_y_rings=1,
        cutters=[splitter],
    )
    assert len(arch_parts) >= 8
    assert any("." in p.name for p in arch_parts)
