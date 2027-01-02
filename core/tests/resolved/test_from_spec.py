"""Tests for bridging ``schema: 2`` KilnSpec designs into ``schema: 3`` OpenCascade CAD."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.design2 import parse
from kilndesigner.resolved import from_spec as from_spec_mod
from kilndesigner.resolved.from_spec import (
    ResolvedFromSpec,
    clear_spec_cad_cache,
    resolved_cad_from_spec,
    select_resolved_kind,
    spec_to_resolved_doc,
)
from kilndesigner.v2.builder import BuilderDraft, yaml_from_draft
from kilndesigner.v2.spec import KilnSpec, from_design, load_spec

ROOT = Path(__file__).resolve().parents[3]
DESIGN2_DIR = ROOT / "examples" / "archive" / "design2"


def draft_to_spec(draft: BuilderDraft) -> KilnSpec:
    return from_design(parse(yaml_from_draft(draft)))


def _load_d2(filename: str) -> KilnSpec:
    return load_spec(DESIGN2_DIR / filename)


@pytest.mark.parametrize(
    ("draft", "expected_kind"),
    [
        (
            BuilderDraft(
                id="box-elec",
                name="Box Elec",
                heating_kind="electric",
                draft_kind="none",
                shape="rectangle",
                roof_form="flat",
                width_m=0.68,
                length_m=0.68,
                height_m=0.76,
            ),
            "box-electric",
        ),
        (
            BuilderDraft(
                id="poly-elec",
                name="Polygon Elec",
                heating_kind="electric",
                draft_kind="none",
                shape="polygon",
                roof_form="flat",
                diameter_m=0.72,
                height_m=0.68,
                sides=10,
            ),
            "round-electric",
        ),
        (
            BuilderDraft(
                id="cat-1",
                name="Catenary",
                heating_kind="gas",
                draft_kind="down",
                shape="rectangle",
                roof_form="vault",
                roof_profile="catenary",
                width_m=0.91,
                length_m=1.14,
                height_m=1.14,
            ),
            "catenary",
        ),
        (
            BuilderDraft(
                id="gh-1",
                name="Groundhog",
                heating_kind="wood",
                draft_kind="cross",
                shape="rectangle",
                roof_form="vault",
                width_m=1.14,
                length_m=2.40,
                height_m=0.25,
            ),
            "groundhog",
        ),
        (
            BuilderDraft(
                id="up-box",
                name="Updraft Box",
                heating_kind="gas",
                draft_kind="up",
                shape="rectangle",
                roof_form="vault",
                width_m=0.91,
                length_m=0.70,
                height_m=0.80,
                burner_count=4,
            ),
            "updraft-box",
        ),
        (
            BuilderDraft(
                id="box-gas",
                name="Box Gas Vault",
                heating_kind="gas",
                draft_kind="down",
                shape="rectangle",
                roof_form="vault",
                width_m=0.80,
                length_m=0.95,
                height_m=0.90,
            ),
            "box-gas",
        ),
        (
            BuilderDraft(
                id="gas-xd",
                name="Gas Crossdraft",
                heating_kind="gas",
                draft_kind="cross",
                shape="rectangle",
                roof_form="vault",
                width_m=0.75,
                length_m=1.10,
                height_m=0.75,
            ),
            "crossdraft",
        ),
        (
            BuilderDraft(
                id="gas-dd-dome",
                name="Gas Downdraft Dome",
                heating_kind="gas",
                draft_kind="down",
                shape="rectangle",
                roof_form="dome",
                fuel_kind="natural-gas",
                width_m=0.80,
                length_m=1.00,
                height_m=0.90,
                chimney_height_m=3.2,
            ),
            "downdraft-fuel",
        ),
        (
            BuilderDraft(
                id="oil-dd",
                name="Oil Downdraft",
                heating_kind="oil",
                draft_kind="down",
                shape="rectangle",
                roof_form="vault",
                width_m=0.95,
                length_m=1.15,
                height_m=0.95,
                arch_rise_m=0.22,
            ),
            "downdraft-fuel",
        ),
    ],
)
def test_select_resolved_kind_all_eight_kernels(draft: BuilderDraft, expected_kind: str) -> None:
    spec = draft_to_spec(draft)
    assert select_resolved_kind(spec, draft) == expected_kind


@pytest.mark.parametrize(
    ("filename", "expected_kind"),
    [
        ("template-electric-front-loader.yaml", "box-electric"),
        ("example-round-electric.yaml", "round-electric"),
        ("template-catenary-gas.yaml", "catenary"),
        ("groundhog-basic.yaml", "groundhog"),
        ("olsen-crossdraft-36.yaml", "crossdraft"),
        ("template-gas-updraft.yaml", "updraft-box"),
        ("olsen-oil-drip.yaml", "downdraft-fuel"),
    ],
)
def test_resolved_cad_from_real_design2_specs_zero_overlaps(
    filename: str, expected_kind: str
) -> None:
    clear_spec_cad_cache()
    spec = _load_d2(filename)
    res = resolved_cad_from_spec(spec, tolerance_mm=8.0)

    assert isinstance(res, ResolvedFromSpec)
    assert res.kind == expected_kind
    assert not any(n.get("parameter") == "overlap_guard_fallback" for n in res.snapping_notes), (
        f"{filename} unexpectedly fell back: {res.snapping_notes}"
    )
    assert res.detail["part_count"] > 0
    assert res.mesh["part_count"] > 0
    assert "<svg" in res.sheet_svg
    assert res.bom["totals"]["part_count"] > 0

    payload = res.to_dict()
    assert payload["kind"] == expected_kind
    assert payload["part_count"] == res.detail["part_count"]
    assert payload["snapping_notes"]


@pytest.mark.parametrize(
    ("name", "draft_kwargs", "expected_kind"),
    [
        (
            "Studio Box Gas",
            {
                "id": "studio-box-gas",
                "name": "Studio Box Gas",
                "heating_kind": "gas",
                "draft_kind": "down",
                "shape": "rectangle",
                "roof_form": "vault",
                "width_m": 0.70,
                "length_m": 0.80,
                "height_m": 0.80,
                "chimney_height_m": 3.1,
            },
            "box-gas",
        ),
        (
            "Studio Dome Gas DD",
            {
                "id": "studio-dome-gas-dd",
                "name": "Studio Dome Gas DD",
                "heating_kind": "gas",
                "draft_kind": "down",
                "shape": "rectangle",
                "roof_form": "dome",
                "fuel_kind": "natural-gas",
                "width_m": 0.80,
                "length_m": 1.00,
                "height_m": 0.90,
                "chimney_height_m": 3.0,
            },
            "downdraft-fuel",
        ),
    ],
)
def test_resolved_cad_box_gas_and_gas_downdraft_zero_overlaps(
    name: str, draft_kwargs: dict[str, Any], expected_kind: str
) -> None:
    clear_spec_cad_cache()
    spec = draft_to_spec(BuilderDraft(**draft_kwargs))
    res = resolved_cad_from_spec(spec, tolerance_mm=8.0)
    assert res.kind == expected_kind, name
    assert not any(n.get("parameter") == "overlap_guard_fallback" for n in res.snapping_notes)
    assert res.detail["part_count"] > 0


def test_custom_overrides_across_kernels() -> None:
    # 1. Large 3-phase box-electric (>= 36 in wide, > 18 kW)
    elec_3ph = draft_to_spec(
        BuilderDraft(
            id="large-box-elec",
            name="Large Box Electric",
            heating_kind="electric",
            draft_kind="none",
            shape="rectangle",
            roof_form="flat",
            width_m=0.95,
            length_m=0.95,
            height_m=0.95,
            element_power_w=24000.0,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(elec_3ph)
    assert kind == "box-electric"
    assert doc["elements"]["phase"]["value"] == 3
    assert doc["frame"]["angle"]["value"] == "L2-1/2x2-1/2x1/4"

    # 2. Round electric without explicit sides and extreme element power (hits gauge loop exit)
    round_auto = draft_to_spec(
        BuilderDraft(
            id="round-auto",
            name="Round Auto Sides",
            heating_kind="electric",
            draft_kind="none",
            shape="circle",
            roof_form="flat",
            diameter_m=0.75,
            height_m=0.70,
            element_power_w=50000.0,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(round_auto)
    assert kind == "round-electric"
    assert doc["chamber"]["sides"]["value"] in (8, 10, 12)

    # 3. Catenary with explicit door + chimney overrides
    cat_spec = draft_to_spec(
        BuilderDraft(
            id="custom-catenary",
            name="Custom Catenary",
            heating_kind="gas",
            draft_kind="catenary",
            shape="rectangle",
            roof_form="vault",
            roof_profile="catenary",
            width_m=0.95,
            length_m=1.15,
            height_m=1.20,
            door_width_m=0.50,
            door_height_m=0.65,
            chimney_height_m=3.6,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(cat_spec)
    assert kind == "catenary"
    assert doc["chimney"]["height"]["value"] == "12 ft"

    # 4. Wide groundhog (>= 54 in) & narrow groundhog (< 54 in)
    gh_wide = draft_to_spec(
        BuilderDraft(
            id="wide-groundhog",
            name="Wide Groundhog",
            heating_kind="wood",
            fuel_kind="wood",
            draft_kind="cross",
            shape="rectangle",
            roof_form="vault",
            width_m=1.55,
            length_m=2.80,
            height_m=0.28,
            firebox_length_m=1.10,
            door_width_m=0.45,
            door_height_m=0.65,
            chimney_height_m=4.0,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(gh_wide)
    assert kind == "groundhog"
    assert len(doc["exits"]["places"]) == 6
    assert doc["chimney"]["height"]["value"] == "13 ft"

    gh_narrow = draft_to_spec(
        BuilderDraft(
            id="narrow-groundhog",
            name="Narrow Groundhog",
            heating_kind="wood",
            fuel_kind="wood",
            draft_kind="cross",
            shape="rectangle",
            roof_form="vault",
            width_m=1.05,
            length_m=2.20,
            height_m=0.28,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(gh_narrow)
    assert kind == "groundhog"
    assert len(doc["exits"]["places"]) == 3

    # 5. Crossdraft with bag wall, door, burner_count, chimney overrides
    xd_spec = draft_to_spec(
        BuilderDraft(
            id="custom-crossdraft",
            name="Custom Crossdraft",
            heating_kind="wood",
            draft_kind="cross",
            shape="rectangle",
            roof_form="vault",
            width_m=0.92,
            length_m=1.35,
            height_m=0.90,
            door_width_m=0.55,
            door_height_m=0.70,
            bag_wall_height_m=0.35,
            bag_wall_thickness_m=0.23,
            burner_count=4,
            chimney_height_m=3.3,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(xd_spec)
    assert kind == "crossdraft"
    assert doc["firebox"]["bagwall_thickness"]["value"] == "9 in"
    assert doc["ports"]["burner_count"]["value"] == 4
    assert doc["chimney"]["height"]["value"] == "11 ft"

    # 6. Box gas wide (>= 31.5 in -> 3 flues), narrow (< 31.5 in -> 2), & small updraft-box
    wide_bg = draft_to_spec(
        BuilderDraft(
            id="wide-box-gas",
            name="Wide Box Gas",
            heating_kind="gas",
            draft_kind="down",
            shape="rectangle",
            roof_form="vault",
            width_m=0.92,
            length_m=1.05,
            height_m=0.95,
            arch_rise_m=0.20,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(wide_bg)
    assert kind == "box-gas"
    assert doc["hearth"]["flues"]["value"] == 3

    narrow_bg = draft_to_spec(
        BuilderDraft(
            id="narrow-box-gas",
            name="Narrow Box Gas",
            heating_kind="gas",
            draft_kind="down",
            shape="rectangle",
            roof_form="vault",
            width_m=0.65,
            length_m=0.75,
            height_m=0.75,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(narrow_bg)
    assert kind == "box-gas"
    assert doc["hearth"]["flues"]["value"] == 2

    small_up = draft_to_spec(
        BuilderDraft(
            id="small-up-box",
            name="Small Updraft Box",
            heating_kind="gas",
            draft_kind="up",
            shape="rectangle",
            roof_form="vault",
            width_m=0.70,
            length_m=0.65,
            height_m=0.75,
            burner_count=8,
        )
    )
    kind, doc, _, _ = spec_to_resolved_doc(small_up)
    assert kind == "updraft-box"
    assert doc["burners"]["per_side"]["value"] <= 2

    # 7. Oil downdraft honors bag_wall_height_m; wood downdraft note does not say gas-venturi
    oil_bw = draft_to_spec(
        BuilderDraft(
            id="oil-bagwall",
            name="Oil Bagwall Override",
            heating_kind="oil",
            fuel_kind="oil",
            draft_kind="down",
            shape="rectangle",
            roof_form="vault",
            width_m=0.95,
            length_m=1.15,
            height_m=0.95,
            bag_wall_height_m=0.50,
            bag_wall_thickness_m=0.114,
        )
    )
    kind, doc, _, notes = spec_to_resolved_doc(oil_bw)
    assert kind == "downdraft-fuel"
    assert doc["firing_system"]["bagwall_height"]["value"] == "19.7 in"
    assert any("oil-drip" in str(n.get("value", "")) for n in notes)

    wood_dd = draft_to_spec(
        BuilderDraft(
            id="wood-dd-note",
            name="Wood Downdraft Note",
            heating_kind="wood",
            fuel_kind="wood",
            draft_kind="down",
            shape="rectangle",
            roof_form="vault",
            width_m=0.91,
            length_m=0.76,
            height_m=0.96,
        )
    )
    kind, _, _, notes = spec_to_resolved_doc(wood_dd)
    assert kind == "downdraft-fuel"
    assert any("wood downdraft" in str(n.get("value", "")) for n in notes)
    assert not any("gas-venturi" in str(n.get("value", "")) for n in notes)

    # 8. Tall freestanding wood crossdraft -> crossdraft; earth-banked/hog -> groundhog
    tall_wood_xd = BuilderDraft(
        id="tall-wood-xd",
        name="Tall Wood Crossdraft",
        heating_kind="wood",
        fuel_kind="wood",
        draft_kind="cross",
        shape="rectangle",
        roof_form="vault",
        width_m=0.90,
        length_m=1.20,
        height_m=0.90,
    )
    assert select_resolved_kind(draft_to_spec(tall_wood_xd), tall_wood_xd) == "crossdraft"

    earth_wood_xd = BuilderDraft(
        id="earth-wood-xd",
        name="Earth Banked Wood Crossdraft",
        heating_kind="wood",
        fuel_kind="wood",
        draft_kind="cross",
        shape="rectangle",
        roof_form="vault",
        restraint_by="earth",
        width_m=0.90,
        length_m=1.60,
        height_m=0.75,
    )
    assert select_resolved_kind(draft_to_spec(earth_wood_xd), earth_wood_xd) == "groundhog"

    hog_named = BuilderDraft(
        id="tall-hog",
        name="Tall Hog Kiln",
        heating_kind="wood",
        fuel_kind="wood",
        draft_kind="cross",
        shape="rectangle",
        roof_form="vault",
        width_m=0.95,
        length_m=1.80,
        height_m=0.65,
    )
    assert select_resolved_kind(draft_to_spec(hog_named), hog_named) == "groundhog"

    low_wood_dd = BuilderDraft(
        id="low-wood-dd",
        name="Low Wood Kiln",
        heating_kind="wood",
        fuel_kind="wood",
        draft_kind="down",
        shape="rectangle",
        roof_form="vault",
        width_m=0.90,
        length_m=1.40,
        height_m=0.25,
    )
    assert select_resolved_kind(draft_to_spec(low_wood_dd), low_wood_dd) == "groundhog"


def test_brief_fallback_cache_eviction_and_overlap_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear_spec_cad_cache()

    # Exercise target_from_spec failure + < 1240 C + >= 1240 C cone fallback branches
    def _low_temp(_spec: KilnSpec) -> float:
        return 1200.0 + 273.15

    def _high_temp(_spec: KilnSpec) -> float:
        return 1280.0 + 273.15

    no_cone_spec = replace(_load_d2("template-electric-front-loader.yaml"), firing=None)
    monkeypatch.setattr(from_spec_mod, "target_from_spec", _low_temp)
    kind, _, _, _ = spec_to_resolved_doc(no_cone_spec)
    assert kind in ("box-electric", "round-electric", "box-gas", "downdraft-fuel")

    monkeypatch.setattr(from_spec_mod, "target_from_spec", _high_temp)
    kind, _, _, _ = spec_to_resolved_doc(no_cone_spec)
    assert kind in ("box-electric", "round-electric", "box-gas", "downdraft-fuel")

    def _boom(_spec: KilnSpec) -> float:
        raise RuntimeError("no cone target")

    monkeypatch.setattr(from_spec_mod, "target_from_spec", _boom)
    kind, doc, _, _ = spec_to_resolved_doc(no_cone_spec)
    assert kind in ("box-electric", "round-electric", "box-gas", "downdraft-fuel")
    assert doc["elements"]["count"]["value"] >= 1

    # Cache hit + LRU eviction + overlap_guard_fallback
    monkeypatch.setattr(from_spec_mod, "_MAX_SPEC_CAD_CACHE", 1)
    s1 = draft_to_spec(
        BuilderDraft(
            id="cache-test-1",
            name="Cache Test 1",
            heating_kind="electric",
            draft_kind="none",
            shape="rectangle",
            roof_form="flat",
            width_m=0.58,
            length_m=0.58,
            height_m=0.60,
        )
    )
    r1 = resolved_cad_from_spec(s1, tolerance_mm=10.0)
    r1_cached = resolved_cad_from_spec(s1, tolerance_mm=10.0)
    assert r1 is r1_cached

    s1_renamed = replace(s1, id="cache-test-1b", name="Cache Test Renamed")
    r1_renamed = resolved_cad_from_spec(s1_renamed, tolerance_mm=10.0)
    assert r1_renamed is not r1
    assert r1_renamed.detail["name"] == "Cache Test Renamed"
    assert r1_renamed.detail["id"] == "cache-test-1b"
    assert r1_renamed.mesh["name"] == "Cache Test Renamed"
    assert r1_renamed.bom["name"] == "Cache Test Renamed"
    assert "name: Cache Test Renamed" in r1_renamed.yaml_text

    # Force overlap error on custom build -> falls back cleanly to conservative baseline
    calls: list[str] = []

    def _fail_once(yaml_text: str, model_id: str, tolerance_mm: float) -> dict[str, Any]:
        calls.append(model_id)
        raise ValueError("synthetic overlap hit")

    monkeypatch.setattr(from_spec_mod, "_build_and_check_yaml", _fail_once)
    s2 = draft_to_spec(
        BuilderDraft(
            id="fallback-test-2",
            name="Fallback Test 2",
            heating_kind="electric",
            draft_kind="none",
            shape="rectangle",
            roof_form="flat",
            width_m=0.62,
            length_m=0.62,
            height_m=0.64,
        )
    )
    r2 = resolved_cad_from_spec(s2, tolerance_mm=10.0)
    assert calls == ["fallback-test-2"]
    assert any(n["parameter"] == "overlap_guard_fallback" for n in r2.snapping_notes)
    assert r2.detail["part_count"] > 0


def test_small_120v_test_kiln_and_lossy_snapping_notes() -> None:
    from dataclasses import replace

    from kilndesigner.v2.spec import MovingSpec

    # Small 120 V / 1800 W box electric test kiln preserves voltage & power floor
    tiny_spec = draft_to_spec(
        BuilderDraft(
            id="tiny-120v-test",
            name="Tiny 120V Test Kiln",
            heating_kind="electric",
            draft_kind="none",
            shape="rectangle",
            roof_form="flat",
            width_m=0.35,
            length_m=0.35,
            height_m=0.38,
            element_voltage_v=120.0,
            element_power_w=1800.0,
        )
    )
    kind_tiny, doc_tiny, _, _ = spec_to_resolved_doc(tiny_spec)
    assert kind_tiny == "box-electric"
    assert doc_tiny["elements"]["voltage"]["value"] == "120 V"
    assert doc_tiny["elements"]["power"]["value"] == "1800 W"
    tiny_cad = resolved_cad_from_spec(tiny_spec, tolerance_mm=10.0)
    assert tiny_cad.detail["part_count"] > 0
    assert not any(n["parameter"] == "overlap_guard_fallback" for n in tiny_cad.snapping_notes)

    # 208 V round electric kiln preserves 208 V
    round_208 = draft_to_spec(
        BuilderDraft(
            id="round-208v",
            name="Round 208V Kiln",
            heating_kind="electric",
            draft_kind="none",
            shape="circle",
            roof_form="flat",
            diameter_m=0.58,
            height_m=0.68,
            element_voltage_v=208.0,
            element_power_w=9500.0,
        )
    )
    kind_r, doc_r, _, _ = spec_to_resolved_doc(round_208)
    assert kind_r == "round-electric"
    assert doc_r["elements"]["voltage"]["value"] == "208 V"

    # Lossy approximations emit explicit snapping_notes
    base_spec = draft_to_spec(
        BuilderDraft(
            id="lossy-notes-test",
            name="Lossy Notes Kiln",
            heating_kind="hybrid",
            fuel_kind="propane",
            element_power_w=5000.0,
            burner_count=2,
            draft_kind="down",
            shape="circle",
            roof_form="dome",
            diameter_m=0.9,
            height_m=1.0,
            is_car_kiln=True,
        )
    )
    ch0 = base_spec.chambers[0]
    lining0 = ch0.walls[0]
    from kilndesigner.v2.spec import Band, LayerSpec

    cast_layer = LayerSpec(
        material="castable",
        library=None,
        mix="pitelka-perlite-portland-overcoat",
        thickness=Band(lo=0.114, hi=0.114, nominal=0.114),
        role="face",
        bonded=True,
        construction="cast",
    )
    lining_mod = replace(lining0, layers=(cast_layer,))
    ch_mod = replace(ch0, walls=(lining_mod, *ch0.walls[1:]))
    ch2 = replace(ch0, name="chamber-2")
    dome_roof = replace(base_spec.roofs[0], name="dome", form="dome")

    lossy_spec = replace(
        base_spec,
        chambers=(ch_mod, ch2),
        roofs=(dome_roof,),
        movings=(MovingSpec(name="car-1", form="car", moves=("chamber",)),),
    )
    _, _, _, notes = spec_to_resolved_doc(lossy_spec)
    note_params = {n["parameter"] for n in notes}
    assert "multi_chamber_approximation" in note_params
    assert "car_kiln_undercarriage" in note_params
    assert "monolithic_castable_approximation" in note_params
    assert "dome_arch_approximation" in note_params
    assert "hybrid_heating_approximation" in note_params
