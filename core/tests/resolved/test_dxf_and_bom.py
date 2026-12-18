"""Tests for direct OpenCascade B-Rep DXF export, exact CAD BOM, and model verification."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kilndesigner.resolved import dxf as resolved_dxf_mod
from kilndesigner.resolved import surface
from kilndesigner.resolved.build import kind_of, load
from kilndesigner.resolved.dxf import (
    _BrepDxfWriter,  # pyright: ignore[reportPrivateUsage]
    solid_to_dxf,
)
from kilndesigner.resolved.solid import KilnPart, Solid, box

ROOT = Path(__file__).resolve().parents[3]
SKUTT_YAML = ROOT / "examples" / "resolved" / "skutt-km-1227-3.yaml"


def test_solid_to_dxf_imperial_metric_and_guards() -> None:
    kiln = load(SKUTT_YAML)
    built = kind_of(kiln).solid(kiln)

    imp = solid_to_dxf(built, title=kiln.name, kind="round-electric", units="imperial")
    assert "AC1009" in imp
    assert "$MEASUREMENT\n 70\n0" in imp
    assert "PLAN CUT (in)" in imp
    assert "FRONT SECTION (in)" in imp
    assert "SIDE SECTION (in)" in imp
    assert "POLYLINE" in imp
    assert "KILN_WALL" in imp
    assert imp.rstrip().endswith("EOF")

    met = solid_to_dxf(built, title="Metric\nTitle", kind="", units="metric")
    assert "$MEASUREMENT\n 70\n1" in met
    assert "Metric Title (resolved)" in met
    assert "PLAN CUT (mm)" in met

    with pytest.raises(ValueError, match="unsupported DXF units"):
        solid_to_dxf(built, title="Bad", units="feet")  # type: ignore[arg-type]

    # Exercise empty solid / degenerate writer branches cleanly
    writer = _BrepDxfWriter()
    assert writer.extents() == (0.0, 0.0, 100.0, 100.0)
    writer.polyline("KILN_WALL", [(0.0, 0.0), (1.0, 0.0)])  # < 3 pts skipped
    writer.text("TEXT", 0.0, 0.0, "   \n ", 1.0)  # blank text skipped
    assert writer.entities == []

    # Empty section cuts hit _cut_bounds empty fallback
    part = KilnPart("p", "wall", "ifb-k23", box((0, 0, 0), (1, 1, 1)))
    small = Solid(geometry=None, parts=(part,))
    tiny_dxf = solid_to_dxf(small, title="Tiny", kind="box", units="imperial")
    assert "Tiny (box)" in tiny_dxf


def test_resolved_bom_dxf_and_verify_surface() -> None:
    surface.clear_resolved_caches()
    bom = surface.resolved_bom("skutt-km-1227-3")
    assert bom["id"] == "skutt-km-1227-3"
    assert bom["totals"]["part_count"] > 50
    assert bom["totals"]["masonry_parts"] > 50
    assert bom["totals"]["steel_parts"] >= 0
    assert bom["totals"]["total_volume_m3"] > 0.0
    assert bom["totals"]["estimated_mass_kg"] is not None

    dxf_txt = surface.resolved_dxf("skutt-km-1227-3", units="metric")
    assert "AC1009" in dxf_txt
    assert "PLAN CUT (mm)" in dxf_txt

    verified = surface.verify_resolved_model("kahler-salt")
    assert verified["kind"] == "box-gas"
    assert verified["overlaps_count"] == 0
    assert verified["connected_components"] == 1
    assert verified["frame"]["structural_check"]["status"] in ("pass", "warn", "warning")
    assert verified["door_check"]["status"] in ("pass", "warn", "warning")
    assert verified["plumbing_check"]["status"] in ("pass", "warn", "warning")
    assert verified["bom"]["totals"]["steel_parts"] > 0

    yaml_text = SKUTT_YAML.read_text(encoding="utf-8")
    verified_yaml = surface.verify_resolved_model(yaml_text, is_yaml=True)
    assert verified_yaml["kind"] == "round-electric"
    assert verified_yaml["overlaps_count"] == 0

    # Synthetic solid testing steel, plumbing, and unknown-density branches in bom_from_solid
    fake_solid = SimpleNamespace(
        parts=(
            KilnPart("frame", "steel", "A36 steel", box((0, 0, 0), (0.1, 0.1, 0.1))),
            KilnPart("pipe", "plumbing", "Sch 40 black iron", box((0, 0, 0), (0.1, 0.05, 0.05))),
            KilnPart("mystery", "wall", "unlisted-material", box((0, 0, 0), (0.05, 0.05, 0.05))),
            KilnPart("mortar", "wall", "air", box((0, 0, 0), (0.04, 0.04, 0.04))),
        )
    )
    fake_kiln = SimpleNamespace(name="Custom Synthetic", kind="custom")
    syn_bom = surface.bom_from_solid(fake_kiln, fake_solid)
    assert syn_bom["totals"]["steel_parts"] == 1
    assert syn_bom["totals"]["plumbing_parts"] == 1
    assert syn_bom["totals"]["masonry_parts"] == 2
    by_mat = {r["material"]: r for r in syn_bom["rows"]}
    assert by_mat["A36 steel"]["mass_kg"] is not None
    assert by_mat["Sch 40 black iron"]["mass_kg"] is not None
    assert by_mat["unlisted-material"]["mass_kg"] is None

    no_mass_solid = SimpleNamespace(
        parts=(KilnPart("x", "wall", "unlisted-material", box((0, 0, 0), (0.05, 0.05, 0.05))),)
    )
    assert surface.bom_from_solid(fake_kiln, no_mass_solid)["totals"]["estimated_mass_kg"] is None

    with pytest.raises(FileNotFoundError, match=r"not found|invalid"):
        surface.resolved_bom("no-such-kiln")
    with pytest.raises(FileNotFoundError, match=r"not found|invalid"):
        surface.resolved_dxf("no-such-kiln")

    # Sanity check unused import reference to module docstring
    assert resolved_dxf_mod.solid_to_dxf is solid_to_dxf


def test_cut_bounds_empty_fallback() -> None:
    assert resolved_dxf_mod._cut_bounds([], 1.0) == (0.0, 0.0, 10.0, 10.0)  # pyright: ignore[reportPrivateUsage]


def test_codes_error_guards_and_fallback() -> None:
    from kilndesigner.v2 import codes

    with pytest.raises(ValueError, match="orifice area"):
        codes.orifice_flow_cfh(0.0, 11.0)
    with pytest.raises(ValueError, match="target_btu_hr"):
        codes.size_orifice_drill(0.0, 11.0)
    with pytest.raises(ValueError, match="static_in_wc"):
        codes.dayton_1tdt8_cfm(-1.0)
    with pytest.raises(ValueError, match="burner inputs"):
        codes.check_forced_air_blower(0.0, 2)
    with pytest.raises(ValueError, match="length_ft"):
        codes.nfpa54_pipe_capacity_btu_hr('1"', 0.0)
    with pytest.raises(ValueError, match="unknown nominal pipe size"):
        codes.nfpa54_pipe_capacity_btu_hr('99"', 10.0)
    assert codes.select_nfpa54_pipe(10_000_000.0, 100.0) == "2"
