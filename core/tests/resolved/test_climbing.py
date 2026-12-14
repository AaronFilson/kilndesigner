"""Tests for multi-chamber climbing kilns, Kyoto Bidai (1962), XCAF metadata, and sheet clashes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import build123d as bd
import pytest
from matplotlib.figure import Figure

from kilndesigner.resolved import climbing, climbing_heat, climbing_report, laid
from kilndesigner.resolved.build import geometry, load, varied
from kilndesigner.resolved.climbing import ClimbingGeometry, ClimbingKiln, build, steel_weight
from kilndesigner.resolved.climbing_drawing import draw
from kilndesigner.resolved.drawing import inches, label_clashes
from kilndesigner.resolved.solid import (
    MM,
    PART_COLORS,
    AsymmetricArch,
    KilnPart,
    Solid,
    along_profile,
    box,
    cylinder_at,
    fresh,
    overlaps,
    pieces,
)
from kilndesigner.working import IN

ROOT = Path(__file__).parents[3]
BIDAI = ROOT / "examples" / "resolved" / "bidai.yaml"


@pytest.fixture(scope="module")
def bidai_kiln() -> ClimbingKiln:
    loaded = load(BIDAI)
    assert isinstance(loaded, ClimbingKiln)
    return loaded


@pytest.fixture(scope="module")
def bidai_solid(bidai_kiln: ClimbingKiln) -> Solid[ClimbingGeometry]:
    return build(bidai_kiln)


@pytest.fixture(scope="module")
def bidai_report(
    bidai_kiln: ClimbingKiln, bidai_solid: Solid[ClimbingGeometry]
) -> climbing_report.ClimbingReport:
    return climbing_report.report(bidai_kiln, bidai_solid)


def test_bidai_geometry_and_printed_closures(bidai_kiln: ClimbingKiln) -> None:
    g = ClimbingGeometry.of(bidai_kiln)
    assert geometry(bidai_kiln) == g
    assert g.n_chambers == 3
    assert inches(g.width) == pytest.approx(73.0)
    assert inches(g.brick_length_total) == pytest.approx(233.0)
    assert inches(g.chimney_base_z) == pytest.approx(73.0)
    assert inches(g.chimney_top_z) == pytest.approx(123.0)
    assert inches(g.chimney_flue_width) == pytest.approx(9.0)
    assert len(g.chamber_volumes) == 3
    assert g.total_chamber_volume > 7.5
    assert sum(g.flue_counts) == 24
    assert len(g.flue_centers) == 4
    assert len(g.spy_x_centers) == 4
    assert steel_weight(bidai_kiln) > 50.0


def test_climbing_geometry_refuses_unbuildable_designs() -> None:
    bad_cases: list[tuple[dict[str, Any], str]] = [
        ({"chambers.count": 1}, "at least 2 chambers"),
        ({"chambers.count": 4}, "per-chamber list must match"),
        ({"partitions.flue_counts": [4, 4]}, "partition thicknesses"),
        ({"ports.spy_shares": ["0.8", "0.8"]}, "spy_shares"),
        ({"ports.cone_peep_heights": ["12 in"]}, "cone_peep_heights"),
        ({"firebox.pit_length": "38 in"}, "sloped mound"),
        ({"firebox.stoke_height": "30 in"}, "past springing"),
        ({"firebox.crown": "35 in"}, "firebox crown must exceed springing"),
        ({"firebox.crown": "50 in"}, "above chamber 1 inlet flues"),
        (
            {"partitions.flue_widths": ["11 in", "7 in", "6.5 in", "9 in"]},
            "fit under enclosed firebox dome",
        ),
        ({"chambers.crowns": ["35 in", "65 in", "59 in"]}, "crown must exceed"),
        ({"chambers.peak_shares": ["0.1", "0.6", "0.6"]}, "out of"),
        ({"chambers.floors": ["42 in", "38 in", "61 in"]}, "not drop below"),
        ({"partitions.flue_widths": ["15 in", "7 in", "6.5 in", "9 in"]}, "no pier"),
        ({"partitions.flue_height": "40 in"}, "above lower springing"),
        ({"doors.height": "40 in"}, "exceeds chamber"),
        ({"ports.spy_shares": ["0.3", "0.8", "0.8"]}, "back flank"),
        ({"chimney.web_thickness": "15 in"}, "exceed chamber inside width"),
    ]
    for changes, pattern in bad_cases:
        data = varied(BIDAI).model_dump(by_alias=True)
        for path, val in changes.items():
            sec, key = path.split(".")
            if isinstance(val, list):
                data[sec][key] = [{"value": item, "choice": "bad test"} for item in val]
            else:
                data[sec][key] = {"value": val, "choice": "bad test"}
        with pytest.raises(ValueError, match=pattern):
            ClimbingGeometry.of(ClimbingKiln.model_validate(data))


@pytest.mark.geometry
def test_bidai_solid_ports_spyholes_xcaf_and_connectivity(
    bidai_solid: Solid[ClimbingGeometry], tmp_path: Path
) -> None:
    kinds = {p.kind for p in bidai_solid.parts}
    assert {
        climbing.HILL_KIND,
        climbing.FIREBOX_KIND,
        climbing.PORT_KIND,
        climbing.GRATE_KIND,
        climbing.WALL_KIND,
        climbing.PIER_KIND,
        climbing.DOOR_KIND,
        climbing.ARCH_KIND,
        climbing.OVERCOAT_KIND,
        climbing.PLUG_KIND,
        climbing.SHELF_KIND,
        climbing.POST_KIND,
        climbing.CHIMNEY_KIND,
        climbing.CAP_KIND,
        climbing.STEEL_KIND,
    } <= kinds
    assert bidai_solid.count(climbing.GRATE_KIND) == 8
    assert bidai_solid.count(climbing.PIER_KIND) == 3
    assert bidai_solid.count(climbing.PLUG_KIND) == 9  # 6 cone spy plugs + 3 side stoke plugs
    assert bidai_solid.count(climbing.DOOR_KIND) == 3
    assert bidai_solid.volume(climbing.DOOR_KIND) > 0.05
    assert bidai_solid.count(climbing.STEEL_KIND) == 9
    assert overlaps(bidai_solid) == []
    assert len(pieces([p.solid for p in bidai_solid.parts])) == 1

    # Enclosed dogi dome (Fig. 4-45): closed in front down to y = 0 and up to 66 in brick crown
    dome_parts = {p.name: p for p in bidai_solid.parts if p.name.startswith("firebox ")}
    assert "firebox brick dome" in dome_parts
    assert "firebox dome overcoat" in dome_parts
    dome_slice = bd.section(dome_parts["firebox brick dome"].solid, bd.Plane.YZ)
    assert dome_slice is not None
    dome_bb = dome_slice.bounding_box()
    dome_y0 = dome_bb.min.Y / IN
    dome_z1 = dome_bb.max.Z / IN
    assert dome_y0 == pytest.approx(0.0, abs=0.05)
    assert dome_z1 == pytest.approx(66.0, abs=0.05)

    # XCAF STEP export writes real part names and material colors
    for p in bidai_solid.parts[:20]:
        assert p.solid.label == p.name
        assert p.solid.color is not None
        assert PART_COLORS.get(p.kind) is not None
    step_out = tmp_path / "bidai.step"
    bd.export_step(bidai_solid.compound, str(step_out))
    step_text = step_out.read_text(encoding="utf-8", errors="replace")
    assert "firebox air/stoke lintel" in step_text
    assert "firebox brick dome" in step_text
    assert "flame-diffusing pier nose 1" in step_text
    assert "chimney top cover cap" in step_text


@pytest.mark.geometry
def test_stage1b_solid_and_laid_helpers() -> None:
    # along_profile & cylinder_at
    slab = along_profile([(0.0, 0.0), (1.0, 0.0), (1.0, 0.5), (0.0, 0.5)], -0.2, 0.3)
    bb = slab.bounding_box()
    min_x = bb.min.X / 1000.0
    max_x = bb.max.X / 1000.0
    assert min_x == pytest.approx(-0.2)
    assert max_x == pytest.approx(0.3)
    cyl = cylinder_at((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), 0.05, 0.4)
    assert cyl.volume > 0.0

    # AsymmetricArch endpoints & inside()
    arch = AsymmetricArch(1.0, 0.5, 0.4, 0.6)
    assert arch.inside(0.0) == pytest.approx(0.5)
    assert arch.inside(0.6) == pytest.approx(0.9)
    assert arch.inside(1.0) == pytest.approx(0.5)
    assert arch.segment_area == pytest.approx(3.141592653589793 * 0.4 / 4.0)

    # fresh() preserves XCAF label and color while keeping body detached
    orig = KilnPart("test brick", "wall", "brick", box((0.0, 0.0, 0.0), (0.2, 0.1, 0.1)))
    _ = Solid(None, (orig,))
    copy_part = fresh(orig)
    assert copy_part.solid.parent is None
    assert copy_part.solid.label == "test brick"
    assert copy_part.solid.color is not None

    # laid.wall_courses breaks joints cleanly and cuts openings
    bricks = laid.wall_courses(
        "test",
        3,
        "brick",
        "x",
        -0.5,
        0.5,
        0.0,
        0.0,
        openings=[((-0.1, -0.01, 0.0), (0.1, 0.2, 2.5 * IN / MM))],
    )
    assert laid.overlaps(bricks) == []
    assert laid.stacked(bricks) == []


@pytest.mark.geometry
def test_bidai_drawing_and_label_clashes(
    bidai_kiln: ClimbingKiln, bidai_solid: Solid[ClimbingGeometry]
) -> None:
    fig = draw(bidai_kiln, bidai_solid)
    assert label_clashes(fig) == []

    # Synthetic clashing labels are detected reliably
    clash_fig = Figure(figsize=(4, 4), dpi=100)
    ax = clash_fig.add_subplot(111)
    ax.text(0.5, 0.5, "FIRST COLLIDING LABEL", fontsize=12)
    ax.text(0.5, 0.5, "SECOND COLLIDING LABEL", fontsize=12)
    assert len(label_clashes(clash_fig)) == 1


@pytest.mark.geometry
def test_bidai_heat_report_and_chart(
    bidai_kiln: ClimbingKiln, bidai_report: climbing_report.ClimbingReport
) -> None:
    assert all(c.verdict == "agrees" for c in bidai_report.checks)
    assert bidai_report.firing.reached
    assert bidai_report.paced.reached
    data = bidai_report.to_dict()
    assert inches(data["geometry"]["brick_length_total_m"]) == pytest.approx(233.0)
    md = bidai_report.markdown()
    assert "grate bar" in md
    assert "cone spy holes" in md
    assert "vault spy/vapour ports" in md
    fig = climbing_report.heat_chart(bidai_kiln, bidai_report)
    assert len(fig.axes) == 2

    # Steady settled path
    sp = climbing_heat.settled(bidai_kiln, bidai_kiln.rating.temperature.kelvin())
    assert sp.air > 0.0


def test_ingest_script_bidai(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import importlib.util
    import sys

    path = ROOT / "scripts" / "modeling" / "ingest.py"
    spec = importlib.util.spec_from_file_location("ingest", path)
    assert spec is not None
    assert spec.loader is not None
    ingest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ingest)

    monkeypatch.setattr(sys, "argv", ["ingest.py", "bidai"])
    assert ingest.main() == 0
    captured = capsys.readouterr()
    assert "Kyoto Bidai climbing kiln" in captured.out
    assert "Open questions" in captured.out
