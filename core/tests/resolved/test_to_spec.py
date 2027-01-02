"""Tests for ``schema: 3`` resolved YAML -> ``KilnSpec`` conversion and unified CAD routing."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest
import yaml

from kilndesigner.resolved import build
from kilndesigner.resolved.from_spec import resolved_cad_from_source
from kilndesigner.resolved.surface import default_resolved_dir
from kilndesigner.resolved.synthesize import synthesize_resolved
from kilndesigner.resolved.to_spec import resolved_specs, spec_from_resolved
from kilndesigner.v2.builder import BuilderDraft, yaml_from_draft
from kilndesigner.v2.report import design_spec
from kilndesigner.v2.spec import KilnSpec
from kilndesigner.v2.synthesize import KilnDesignBrief


def test_resolved_specs_loads_all_57_examples_across_all_kinds() -> None:
    specs = resolved_specs()
    assert len(specs) == 57
    yaml_files = sorted(default_resolved_dir().glob("*.yaml"))
    assert set(specs) == {p.stem for p in yaml_files}

    seen_kinds: set[str] = set()
    for model_id, spec in specs.items():
        assert isinstance(spec, KilnSpec)
        assert spec.id == model_id
        assert len(spec.chambers) == 1
        ch = spec.chambers[0]
        assert ch.volume is not None
        assert ch.volume.point > 0.0
        assert len(ch.walls) == 1
        assert ch.walls[0].layers
        assert spec.roofs
        assert spec.restraints
        assert spec.firing is not None
        assert spec.firing.targets

        raw_doc = yaml.safe_load(
            (default_resolved_dir() / f"{model_id}.yaml").read_text(encoding="utf-8")
        )
        seen_kinds.add(str(raw_doc["kind"]))

        # Verify design_spec runs cleanly and produces finite numbers for every model
        report = design_spec(spec)
        if report.heat is not None:
            for key, val in report.heat.numbers.items():
                assert math.isfinite(val), f"{model_id}.heat.{key} is non-finite: {val}"
        if report.statics is not None:
            for key, val in report.statics.numbers.items():
                assert math.isfinite(val), f"{model_id}.statics.{key} is non-finite: {val}"

    assert seen_kinds == set(build.KINDS)


def test_spec_from_resolved_by_model_id_properties() -> None:
    elec = spec_from_resolved("skutt-km-1227-3")
    assert elec.chambers[0].plan == "polygon"
    assert elec.chambers[0].sides == 12
    assert elec.elements
    assert elec.elements[0].power is not None
    assert elec.elements[0].power.point > 0.0
    assert elec.firing is not None
    assert elec.firing.draft_kinds == ("none",)

    cat = spec_from_resolved("example-catenary-gas-kiln")
    assert cat.roofs[0].profile == "catenary"
    assert cat.burners
    assert cat.chimneys

    car = spec_from_resolved("olsen-50-car")
    assert car.movings
    assert car.movings[0].form == "car"
    assert car.burners
    assert car.flues
    assert car.restraints[0].by == "steel-frame"

    coal = spec_from_resolved("singh-coal")
    assert coal.fuels
    assert coal.fuels[0].fuel_kind == "coal"
    assert coal.restraints[0].by == "iron-bands"

    kato = spec_from_resolved("kato-coal")
    assert kato.fuels
    assert kato.fuels[0].fuel_kind == "coal"
    assert kato.fireboxes

    oil = spec_from_resolved("olsen-oil-drip")
    assert oil.oil_drips
    assert oil.fuels[0].fuel_kind == "oil"


def test_spec_from_synthesized_updraft_car_yaml_and_resolved_cad_from_source() -> None:
    brief = KilnDesignBrief(
        ware_volume_l=600.0,
        target_cone="10",
        fuel_kind="natural_gas",
        draft_kind="updraft",
        atmosphere="oxidation",
        name="Synth Car Roundtrip",
    )
    synth = synthesize_resolved(brief, kind="updraft-car", tolerance_mm=12.0)
    spec = spec_from_resolved(synth.yaml_text, is_yaml=True)
    assert spec.mode == "user"
    assert spec.movings
    assert spec.movings[0].runs_on == "rails"
    assert spec.chambers[0].volume is not None
    assert spec.chambers[0].volume.point > 0.5
    report = design_spec(spec)
    assert report.heat is not None
    assert report.heat.numbers["volume"] > 0.5

    # Unified source router on schema: 3 YAML
    cad3 = resolved_cad_from_source(synth.yaml_text, tolerance_mm=12.0)
    assert cad3["kind"] == "updraft-car"
    assert cad3["part_count"] == synth.detail["part_count"]
    assert cad3["snapping_notes"] == []
    assert cad3["bom"]["totals"]["part_count"] == synth.detail["part_count"]
    assert "<svg" in cad3["sheet_svg"]
    json.dumps(cad3, allow_nan=False)

    # Unified source router on schema: 2 YAML
    draft = BuilderDraft(
        id="elec-s2",
        name="Schema 2 Box Electric",
        heating_kind="electric",
        draft_kind="none",
        shape="rectangle",
        roof_form="flat",
        width_m=0.68,
        length_m=0.68,
        height_m=0.76,
    )
    cad2 = resolved_cad_from_source(yaml_from_draft(draft), tolerance_mm=12.0, resolve=True)
    assert cad2["kind"] == "box-electric"
    assert cad2["part_count"] > 20
    assert cad2["snapping_notes"]
    assert "<svg" in cad2["sheet_svg"]
    json.dumps(cad2, allow_nan=False)


def test_to_spec_edge_cases_and_invalid_inputs(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="no such resolved model"):
        spec_from_resolved("does-not-exist-kiln")
    with pytest.raises(FileNotFoundError, match="no such resolved model"):
        spec_from_resolved("../olsen-50-car")
    with pytest.raises(ValueError, match="expected schema: 3"):
        spec_from_resolved("schema: 2\nkind: box-electric\n", is_yaml=True)
    with pytest.raises(ValueError, match="unknown resolved kind"):
        spec_from_resolved("schema: 3\nkind: mystery-kiln\n", is_yaml=True)
    with pytest.raises(ValueError, match="must decode to a mapping"):
        spec_from_resolved("- just\n- a\n- list\n", is_yaml=True)
    with pytest.raises(ValueError, match="must decode to a mapping"):
        resolved_cad_from_source("- not-a-dict\n")

    # resolved_specs skips non-schema-3 YAML files in a directory
    (tmp_path / "skip.yaml").write_text("schema: 2\nname: ignore\n", encoding="utf-8")
    good_text = (default_resolved_dir() / "example-electric-front-loader.yaml").read_text(
        encoding="utf-8"
    )
    (tmp_path / "custom-id.yaml").write_text(good_text, encoding="utf-8")
    loaded = resolved_specs(tmp_path)
    assert list(loaded) == ["custom-id"]
    assert loaded["custom-id"].id == "custom-id"
    assert loaded["custom-id"].mode == "reference"

    # Unknown material ID falls back with MissingField choice note
    mutated = good_text.replace("ifb-jm26", "nonexistent-brick-xyz", 1)
    mut_spec = spec_from_resolved(mutated, is_yaml=True)
    assert any("nonexistent-brick-xyz" in m.reason for m in mut_spec.missing)
