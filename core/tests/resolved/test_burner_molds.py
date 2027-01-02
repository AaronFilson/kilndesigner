"""Unit and OpenCASCADE geometry tests for ``kilndesigner.resolved.burner_molds``."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any, cast

import pytest
from OCP.BRepCheck import BRepCheck_Analyzer  # pyright: ignore[reportAttributeAccessIssue]

from kilndesigner.resolved.burner_molds import (
    BurnerMoldExportManifest,
    BurnerMoldKit,
    BurnerMoldPartRecord,
    ExportBed,
    ExportKind,
    MoldBed,
    build_main_3plus3_mold_kit,
    build_pilot_p8ssc_mold_kit,
    export_burner_mold_kit,
)


def test_input_validation_rejects_unknown_kind_and_bed(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unsupported bed"):
        build_main_3plus3_mold_kit(cast(MoldBed, "xl_400mm"))
    with pytest.raises(ValueError, match="Unsupported bed"):
        build_pilot_p8ssc_mold_kit(cast(MoldBed, "mini_100mm"))
    with pytest.raises(ValueError, match="Unsupported kind"):
        export_burner_mold_kit(tmp_path, kind=cast(ExportKind, "side"))
    with pytest.raises(ValueError, match="Unsupported bed"):
        export_burner_mold_kit(tmp_path, bed=cast(ExportBed, "xl_400mm"))


def test_manifest_to_dict_is_json_serializable() -> None:
    record = BurnerMoldPartRecord(
        name="mold_front",
        kit_kind="main",
        bed="standard",
        qty_note="1 (reusable)",
        size_mm=(199.0, 157.7, 59.2),
        volume_cm3=610.5,
        est_filament_g=439.1,
        overhang_pct=0.0,
        stl_path="/tmp/mold_front.stl",
        step_path="/tmp/mold_front.step",
    )
    manifest = BurnerMoldExportManifest(
        out_dir="/tmp/out",
        kind="main",
        bed="standard",
        kits=("main_standard",),
        files=("/tmp/mold_front.stl", "/tmp/mold_front.step", "/tmp/README_PRINT_AND_POUR.txt"),
        readme_path="/tmp/README_PRINT_AND_POUR.txt",
        zip_path=None,
        max_footprints_mm={"main_standard": (199.0, 157.7, 62.7)},
        assembly_overlaps_mm3={"main_standard": 0.0},
        parts=(record,),
    )
    payload: dict[str, Any] = json.loads(json.dumps(manifest.to_dict()))
    assert payload["kind"] == "main"
    assert payload["bed"] == "standard"
    assert payload["zip_path"] is None
    assert payload["max_footprints_mm"]["main_standard"] == [199.0, 157.7, 62.7]
    assert payload["parts"][0]["name"] == "mold_front"
    assert payload["parts"][0]["size_mm"] == [199.0, 157.7, 59.2]


def _assert_kit_valid(
    kit: BurnerMoldKit,
    *,
    expected_count: int,
    max_x: float,
    max_y: float,
    overlap_tol: float,
) -> None:
    assert len(kit.parts) == expected_count
    assert kit.assembly_overlap_mm3 <= overlap_tol
    assert kit.max_footprint_mm[0] <= max_x
    assert kit.max_footprint_mm[1] <= max_y
    for name, part in kit.parts.items():
        assert BRepCheck_Analyzer(part.wrapped).IsValid(), f"Invalid B-Rep: {name}"
        assert len(part.solids()) == 1, f"Expected 1 solid for {name}"
        assert len(part.shells()) == 1, f"Expected 1 shell for {name}"
        assert float(part.volume) > 0.0, f"Non-positive volume for {name}"
        bb = part.bounding_box()
        assert abs(float(bb.min.Z)) < 1e-3, f"Part {name} not seated on Z=0"
        assert float(bb.size.X) <= max_x, f"{name} X={bb.size.X:.2f} > {max_x}"
        assert float(bb.size.Y) <= max_y, f"{name} Y={bb.size.Y:.2f} > {max_y}"


@pytest.mark.geometry
def test_main_3plus3_standard_and_compact_kits() -> None:
    std = build_main_3plus3_mold_kit("standard")
    assert std.kind == "main"
    assert std.bed == "standard"
    _assert_kit_valid(std, expected_count=8, max_x=202.0, max_y=158.0, overlap_tol=0.01)

    compact = build_main_3plus3_mold_kit("compact_180mm")
    assert compact.kind == "main"
    assert compact.bed == "compact_180mm"
    _assert_kit_valid(compact, expected_count=11, max_x=158.0, max_y=133.0, overlap_tol=0.01)


@pytest.mark.geometry
def test_pilot_p8ssc_standard_and_compact_kits() -> None:
    std = build_pilot_p8ssc_mold_kit("standard")
    assert std.kind == "pilot"
    assert std.bed == "standard"
    _assert_kit_valid(std, expected_count=4, max_x=202.0, max_y=158.0, overlap_tol=0.5)

    compact = build_pilot_p8ssc_mold_kit("compact_180mm")
    assert compact.kind == "pilot"
    assert compact.bed == "compact_180mm"
    _assert_kit_valid(compact, expected_count=7, max_x=158.0, max_y=133.0, overlap_tol=0.5)


@pytest.mark.geometry
def test_export_burner_mold_kit_all_and_no_zip(tmp_path: Path) -> None:
    out_all = tmp_path / "all_kits"
    manifest = export_burner_mold_kit(out_all, kind="all", bed="both", write_zip=True)
    assert manifest.kits == (
        "main_standard",
        "main_compact_180mm",
        "pilot_standard",
        "pilot_compact_180mm",
    )
    assert len(manifest.parts) == 8 + 11 + 4 + 7
    readme = Path(manifest.readme_path)
    assert readme.is_file()
    readme_text = readme.read_text(encoding="utf-8")
    assert "HWI MIZZOU CASTABLE PLUS" in readme_text
    assert "SUPPORTS = OFF" in readme_text

    assert manifest.zip_path is not None
    zip_file = Path(manifest.zip_path)
    assert zip_file.is_file()
    with zipfile.ZipFile(zip_file, "r") as zf:
        names = set(zf.namelist())
    assert "README_PRINT_AND_POUR.txt" in names
    assert any(n.endswith(".step") for n in names)
    assert any(n.endswith(".stl") for n in names)

    for rec in manifest.parts:
        assert Path(rec.stl_path).is_file()
        assert Path(rec.step_path).is_file()
        assert rec.volume_cm3 > 0.0
        assert rec.est_filament_g > 0.0
        if "sacrificial" not in rec.name:
            assert rec.overhang_pct < 0.15, f"{rec.name} overhang={rec.overhang_pct}%"

    serialized = json.loads(json.dumps(manifest.to_dict()))
    assert len(serialized["parts"]) == 30

    out_no_zip = tmp_path / "main_no_zip"
    manifest_no_zip = export_burner_mold_kit(
        out_no_zip, kind="main", bed="standard", write_zip=False
    )
    assert manifest_no_zip.zip_path is None
    assert manifest_no_zip.kits == ("main_standard",)
    assert len(manifest_no_zip.parts) == 8
