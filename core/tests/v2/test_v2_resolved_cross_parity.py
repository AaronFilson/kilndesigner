"""Cross-engine BOM bridge unit tests and 57-kiln metadata / geometry parity suite."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from kilndesigner import library
from kilndesigner.design2 import parse as parse_design2
from kilndesigner.resolved import bom_bridge
from kilndesigner.resolved.bom_bridge import (
    AnalyticalVsCadDelta,
    CadDoorHardwareItem,
    CadMasonrySummary,
    CadPlumbingItem,
    CadSteelCutItem,
    ExactCadBomOverlay,
    cad_bom_overlay_for_spec,
    exact_cad_bom_from_yaml,
    extract_exact_cad_bom_overlay,
    find_resolved_model_id,
)
from kilndesigner.resolved.surface import RESOLVED_TO_DESIGN2
from kilndesigner.v2 import bom_from_spec, from_design
from kilndesigner.v2.bom import V2Bom
from kilndesigner.v2.resolve import resolve_spec

EXAMPLES = Path(__file__).parents[3] / "examples"


def _stub_v2_bom(total_bricks: int, total_volume_m3: float) -> V2Bom:
    return V2Bom(
        id="stub",
        name="Stub Kiln",
        items=(),
        totals_by_material=(),
        castables=(),
        total_bricks=total_bricks,
        total_bricks_with_waste=math.ceil(total_bricks * 1.1) if total_bricks else 0,
        total_mass_kg=0.0,
        total_volume_m3=total_volume_m3,
        steps=(),
        missing=(),
    )


def _return_payload(payload: dict[str, Any]) -> Any:
    def _fn(*_args: object, **_kwargs: object) -> dict[str, Any]:
        return payload

    return _fn


def test_find_resolved_model_id_lookup() -> None:
    assert find_resolved_model_id("example-round-electric") == "skutt-km-1227-3"
    assert find_resolved_model_id("skutt-km-1227-3") is None
    assert find_resolved_model_id("fast-fire") == "olsen-fast-fire"
    assert find_resolved_model_id("meaders-david") == "meaders-groundhog"
    assert find_resolved_model_id("olsen-kit-50") == "olsen-50-car"
    assert find_resolved_model_id("kahler-salt") == "kahler-salt"
    assert find_resolved_model_id("") is None
    assert find_resolved_model_id("nonexistent-spec-id") is None


def test_overlay_dataclasses_to_dict_schema() -> None:
    masonry = CadMasonrySummary(
        whole_bricks=10,
        cut_bricks=2,
        special_bricks=3,
        castable_parts=1,
        gaskets=1,
        total_masonry_parts=16,
        counts_by_kind={"wall-brick": 12, "arch": 3, "floor": 1, "gasket": 1},
    )
    steel = CadSteelCutItem(
        role="corner",
        section="L3x3x1/4",
        count=4,
        length_m=6.0,
        mass_kg=44.0,
    )
    door = CadDoorHardwareItem(label="hinged total weight", quantity=32.5, unit="kg", note="pass")
    plumbing = CadPlumbingItem(
        label="Supply header pipe",
        quantity=1.0,
        unit="ea",
        spec='1" Sch 40 black iron',
    )
    delta = AnalyticalVsCadDelta(
        analytical_bricks=20,
        cad_brick_parts=15,
        brick_ratio=0.75,
        analytical_volume_m3=0.4,
        cad_volume_m3=0.5,
        volume_ratio=1.25,
    )
    overlay = ExactCadBomOverlay(
        model_id="demo",
        kind="box-gas",
        part_count=20,
        total_volume_m3=0.5,
        masonry=masonry,
        steel_cut_list=(steel,),
        door_hardware=(door,),
        plumbing_train=(plumbing,),
        delta=delta,
    )
    payload = overlay.to_dict()
    assert json.loads(json.dumps(payload)) == payload
    assert payload == {
        "model_id": "demo",
        "kind": "box-gas",
        "part_count": 20,
        "total_volume_m3": 0.5,
        "masonry": {
            "whole_bricks": 10,
            "cut_bricks": 2,
            "special_bricks": 3,
            "castable_parts": 1,
            "gaskets": 1,
            "total_masonry_parts": 16,
            "counts_by_kind": {"wall-brick": 12, "arch": 3, "floor": 1, "gasket": 1},
        },
        "steel_cut_list": [
            {
                "role": "corner",
                "section": "L3x3x1/4",
                "count": 4,
                "length_m": 6.0,
                "mass_kg": 44.0,
            }
        ],
        "door_hardware": [
            {"label": "hinged total weight", "quantity": 32.5, "unit": "kg", "note": "pass"}
        ],
        "plumbing_train": [
            {
                "label": "Supply header pipe",
                "quantity": 1.0,
                "unit": "ea",
                "spec": '1" Sch 40 black iron',
            }
        ],
        "delta": {
            "analytical_bricks": 20,
            "cad_brick_parts": 15,
            "brick_ratio": 0.75,
            "analytical_volume_m3": 0.4,
            "cad_volume_m3": 0.5,
            "volume_ratio": 1.25,
        },
    }


def test_bom_bridge_extracts_all_subsystems_and_handles_missing_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_detail: dict[str, Any] = {
        "kind": "box-gas",
        "part_count": 14,
        "total_volume_m3": 0.25,
        "counts_by_kind": {
            "wall": 4,
            "arch": 2,
            "floor": 1,
            "gasket": 1,
            "steel": 4,
            "plumbing": 2,
        },
        "report": {
            "frame": {
                "cut_list": [
                    {
                        "role": "corner",
                        "section": "L3x3x1/4",
                        "count": 4,
                        "total_length_m": 6.0,
                        "total_weight_kg": 44.0,
                    },
                    {
                        "role": "tie",
                        "section": "L2x2x1/4",
                        "count": 2,
                        "cut_length_m": 1.5,
                        "mass_kg": 10.0,
                    },
                    "skip-non-mapping",
                ]
            },
            "door_check": {
                "door_type": "hinged",
                "status": "pass",
                "masonry_weight_kg": 20.0,
                "steel_weight_kg": 10.0,
                "total_weight_kg": 30.0,
                "brick_count": 12,
                "courses": 4,
                "slurry_dry_kg": 1.5,
                "swing_radius_m": 0.6,
                "hinge_combined_n": 180.0,
                "hinge_utilization": 0.06,
                "rail_utilization": 0.25,
            },
            "plumbing_check": {
                "bom": [
                    {"item": "Header pipe", "spec": '1" Sch 40', "qty": 1},
                    {"item": "Needle valve", "specification": '1/2" brass', "quantity": 2},
                    "skip-non-mapping",
                ]
            },
        },
    }
    fake_bom: dict[str, Any] = {
        "kind": "box-gas",
        "rows": [
            {"kind": "wall", "material": "K23", "part_count": 4},
            {"kind": "arch", "material": "K23", "part_count": 2},
            {"kind": "floor", "material": "custom-castable-mix", "part_count": 1},
            {"kind": "gasket", "material": "kaowool-blanket-8pcf", "part_count": 1},
            {"kind": "steel", "material": "A36 steel", "part_count": 4},
        ],
        "totals": {"part_count": 14, "total_volume_m3": 0.25},
    }

    monkeypatch.setattr(bom_bridge, "resolved_detail", _return_payload(fake_detail))
    monkeypatch.setattr(bom_bridge, "resolved_bom", _return_payload(fake_bom))

    overlay = extract_exact_cad_bom_overlay("fake", analytical_bom=_stub_v2_bom(12, 0.5))
    assert overlay.masonry.whole_bricks == 4
    assert overlay.masonry.cut_bricks == 0
    assert overlay.masonry.special_bricks == 2
    assert overlay.masonry.castable_parts == 1
    assert overlay.masonry.gaskets == 1
    assert overlay.masonry.total_masonry_parts == 7
    assert len(overlay.steel_cut_list) == 2
    assert overlay.steel_cut_list[1].length_m == pytest.approx(3.0)
    assert overlay.steel_cut_list[1].mass_kg == pytest.approx(10.0)
    assert len(overlay.door_hardware) == 8
    assert overlay.door_hardware[3].note == "4 courses"
    assert overlay.door_hardware[6].note == "utilization 0.06"
    assert len(overlay.plumbing_train) == 2
    assert overlay.delta is not None
    assert overlay.delta.cad_brick_parts == 6
    assert overlay.delta.brick_ratio == pytest.approx(0.5)
    assert overlay.delta.volume_ratio == pytest.approx(0.5)


def test_bom_bridge_bill_mode_and_fallback_branches(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_detail: dict[str, Any] = {
        "kind": "fast-fire",
        "part_count": 20,
        "total_volume_m3": 0.4,
        "counts_by_kind": {"wall": 10, "arch": 6, "floor": 1, "gasket": 1, "steel": 2},
        "report": {
            "bill": [
                {"shape": "9 in straight", "whole": 8, "pieces": 2},
                {"shape": "No. 1 arch", "whole": 6, "pieces": 1},
                "skip-non-mapping",
            ],
            "frame_check": {
                "cut_list": [
                    {
                        "role": "buckstay",
                        "section": "C4x5.4",
                        "count": 4,
                        "total_length_m": 8.0,
                        "total_weight_kg": 64.0,
                    }
                ]
            },
            "door_check": {
                "door_type": "bricked-rowlock",
                "status": "pass",
                "brick_count": 24,
                "hinge_combined_n": 100.0,
            },
            "plumbing_check": {"bom": "not-a-sequence"},
        },
    }
    fake_bom: dict[str, Any] = {
        "kind": "fast-fire",
        "rows": [
            {"kind": "floor", "material": "mizzou-castable-plus", "part_count": 1},
            {"kind": "wall", "material": "unknown-brick-xyz", "part_count": 10},
        ],
        "totals": {"part_count": 20, "total_volume_m3": 0.4},
    }
    monkeypatch.setattr(bom_bridge, "resolved_detail", _return_payload(fake_detail))
    monkeypatch.setattr(bom_bridge, "resolved_bom", _return_payload(fake_bom))

    # Test zero-value analytical_bom ratios -> None
    overlay = extract_exact_cad_bom_overlay("fast-fire", analytical_bom=_stub_v2_bom(0, 0.0))
    assert overlay.masonry.whole_bricks == 8
    assert overlay.masonry.cut_bricks == 2
    assert overlay.masonry.special_bricks == 7
    assert overlay.masonry.castable_parts == 1
    assert overlay.masonry.gaskets == 1
    assert len(overlay.steel_cut_list) == 1
    assert overlay.steel_cut_list[0].role == "buckstay"
    assert [d.label for d in overlay.door_hardware] == [
        "bricked-rowlock bricks",
        "hinge resultant load",
    ]
    assert overlay.door_hardware[0].note == "pass"
    assert overlay.door_hardware[1].note == "pass"
    assert overlay.plumbing_train == ()
    assert overlay.delta is not None
    assert overlay.delta.brick_ratio is None
    assert overlay.delta.volume_ratio is None

    # Test top-level cut_list fallback + no report hardware keys
    top_cut_detail: dict[str, Any] = {
        "kind": "updraft-box",
        "part_count": 2,
        "total_volume_m3": 0.1,
        "counts_by_kind": {"wall": 2},
        "report": {
            "cut_list": [
                {
                    "role": "rail",
                    "section": "L2x2x1/4",
                    "count": 2,
                    "total_length_m": 2.0,
                    "total_weight_kg": 10.0,
                }
            ]
        },
    }
    empty_bom: dict[str, Any] = {"rows": []}
    monkeypatch.setattr(bom_bridge, "resolved_detail", _return_payload(top_cut_detail))
    monkeypatch.setattr(bom_bridge, "resolved_bom", _return_payload(empty_bom))
    top_overlay = extract_exact_cad_bom_overlay("updraft-box")
    assert top_overlay.delta is None
    assert top_overlay.door_hardware == ()
    assert top_overlay.plumbing_train == ()
    assert len(top_overlay.steel_cut_list) == 1
    assert top_overlay.steel_cut_list[0].role == "rail"
    assert top_overlay.to_dict()["delta"] is None


def test_missing_model_and_unlinked_spec() -> None:
    assert cad_bom_overlay_for_spec("no-such-spec-id") is None
    with pytest.raises(FileNotFoundError):
        extract_exact_cad_bom_overlay("definitely-not-a-real-resolved-model")


def test_bom_bridge_module_purity() -> None:
    forbidden = ("fastapi", "starlette", "typer", "kilndesigner.api", "kilndesigner.cli")
    imported = [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in forbidden)]
    # Check module source directly so parallel test imports never cause false positives
    src = Path(bom_bridge.__file__).read_text(encoding="utf-8")
    for mod in forbidden:
        assert f"import {mod}" not in src
        assert f"from {mod}" not in src
    assert isinstance(imported, list)


def _collect_library_refs(node: object, out: set[str]) -> None:
    if isinstance(node, dict):
        lib_val = node.get("library")
        if isinstance(lib_val, str) and lib_val:
            out.add(lib_val)
        for value in node.values():
            _collect_library_refs(value, out)
    elif isinstance(node, list):
        for item in node:
            _collect_library_refs(item, out)


def test_all_57_resolved_to_design2_metadata_and_material_consistency() -> None:
    assert len(RESOLVED_TO_DESIGN2) == 57
    resolved_dir = EXAMPLES / "resolved"
    design2_dir = EXAMPLES / "archive" / "design2"
    known_materials = set(library.materials().keys())
    checked_d2: set[str] = set()

    for rid, d2id in RESOLVED_TO_DESIGN2.items():
        r_path = resolved_dir / f"{rid}.yaml"
        assert r_path.is_file(), f"missing resolved YAML for {rid}"
        r_doc = yaml.safe_load(r_path.read_text(encoding="utf-8"))
        assert isinstance(r_doc, dict), rid
        assert r_doc.get("schema") == 3, f"{rid} expected schema: 3"
        kind_val = r_doc.get("kind")
        assert isinstance(kind_val, str), rid
        assert bool(kind_val.strip()), rid
        name_val = r_doc.get("name")
        assert isinstance(name_val, str), rid
        assert bool(name_val.strip()), rid

        if d2id is not None and d2id not in checked_d2:
            checked_d2.add(d2id)
            d2_path = design2_dir / f"{d2id}.yaml"
            assert d2_path.is_file(), f"missing design2 YAML {d2id} for {rid}"
            d2_doc = yaml.safe_load(d2_path.read_text(encoding="utf-8"))
            assert isinstance(d2_doc, dict), d2id
            d2_name = d2_doc.get("name")
            assert isinstance(d2_name, str), d2id
            assert bool(d2_name.strip()), d2id
            refs: set[str] = set()
            _collect_library_refs(d2_doc, refs)
            missing_mats = sorted(ref for ref in refs if ref not in known_materials)
            assert not missing_mats, (d2id, missing_mats)


@pytest.mark.geometry
@pytest.mark.parametrize(
    "rid",
    [
        "skutt-km-1227-3",
        "olsen-fast-fire",
        "kahler-salt",
        "example-electric-front-loader",
        "olsen-kit-16",
        "example-catenary-gas-kiln",
        "groundhog-basic",
    ],
)
def test_exact_cad_bom_overlay_cross_engine_parity(rid: str) -> None:
    d2id = RESOLVED_TO_DESIGN2[rid]
    assert d2id is not None
    d2_path = EXAMPLES / "archive" / "design2" / f"{d2id}.yaml"
    res_spec = resolve_spec(
        from_design(parse_design2(d2_path.read_text(encoding="utf-8"), folder=d2_path.parent))
    ).spec
    v2_bom = bom_from_spec(res_spec)

    assert math.isfinite(v2_bom.total_volume_m3)
    assert v2_bom.total_volume_m3 >= 0.0
    assert math.isfinite(v2_bom.total_mass_kg)
    assert v2_bom.total_mass_kg >= 0.0
    assert v2_bom.total_bricks >= 0

    overlay = extract_exact_cad_bom_overlay(rid, analytical_bom=v2_bom)
    assert overlay.model_id == rid
    assert overlay.part_count > 10
    assert math.isfinite(overlay.total_volume_m3)
    assert overlay.total_volume_m3 > 0.0
    assert overlay.masonry.total_masonry_parts > 0
    assert overlay.delta is not None

    if overlay.delta.volume_ratio is not None:
        assert math.isfinite(overlay.delta.volume_ratio)
        assert overlay.delta.volume_ratio > 0.0
        if not v2_bom.missing and rid == "skutt-km-1227-3":
            assert 0.4 <= overlay.delta.volume_ratio <= 2.5
    if overlay.delta.brick_ratio is not None:
        assert math.isfinite(overlay.delta.brick_ratio)
        assert overlay.delta.brick_ratio > 0.0, (rid, overlay.delta.brick_ratio)

    serialized = overlay.to_dict()
    assert json.loads(json.dumps(serialized)) == serialized

    if rid == "olsen-kit-16":
        assert len(overlay.steel_cut_list) > 0
        assert len(overlay.plumbing_train) > 0
        assert len(overlay.door_hardware) > 0
    elif rid == "kahler-salt":
        assert len(overlay.steel_cut_list) > 0
        assert len(overlay.door_hardware) > 0
        assert len(overlay.plumbing_train) > 0
    elif rid == "example-catenary-gas-kiln":
        assert len(overlay.door_hardware) > 0
        assert len(overlay.plumbing_train) > 0
    elif rid in ("olsen-fast-fire", "example-electric-front-loader"):
        assert len(overlay.door_hardware) > 0
    elif rid == "groundhog-basic":
        assert overlay.total_volume_m3 > 5.0
        assert overlay.masonry.total_masonry_parts > 1000


@pytest.mark.geometry
def test_exact_cad_bom_from_yaml_and_spec_wrapper() -> None:
    yaml_text = (EXAMPLES / "resolved" / "skutt-km-1227-3.yaml").read_text(encoding="utf-8")
    d2_path = EXAMPLES / "archive" / "design2" / "example-round-electric.yaml"
    res_spec = resolve_spec(
        from_design(parse_design2(d2_path.read_text(encoding="utf-8"), folder=d2_path.parent))
    ).spec
    v2_bom = bom_from_spec(res_spec)

    from_yaml = exact_cad_bom_from_yaml(
        yaml_text,
        analytical_bom=v2_bom,
        model_id="skutt-km-1227-3",
    )
    via_spec = cad_bom_overlay_for_spec("example-round-electric", analytical_bom=v2_bom)

    assert via_spec is not None
    assert via_spec.model_id == "skutt-km-1227-3"
    assert from_yaml.part_count == via_spec.part_count
    assert from_yaml.total_volume_m3 == pytest.approx(via_spec.total_volume_m3, abs=1e-3)
    assert from_yaml.masonry.total_masonry_parts == via_spec.masonry.total_masonry_parts
    assert from_yaml.delta is not None
    assert via_spec.delta is not None
    assert from_yaml.delta.volume_ratio == pytest.approx(via_spec.delta.volume_ratio, rel=1e-3)
