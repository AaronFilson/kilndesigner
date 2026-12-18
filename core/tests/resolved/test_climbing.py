"""Tests for multi-chamber climbing kilns, Kyoto Bidai (1962), XCAF metadata, and sheet clashes."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any, Literal

import build123d as bd
import pytest
from matplotlib.figure import Figure
from matplotlib.patches import Polygon

from kilndesigner.resolved import climbing, climbing_drawing, climbing_heat, climbing_report, laid
from kilndesigner.resolved.build import geometry, load, varied
from kilndesigner.resolved.climbing import ClimbingGeometry, ClimbingKiln, build, steel_weight
from kilndesigner.resolved.climbing_drawing import draw
from kilndesigner.resolved.drawing import geometry_label_clashes, inches, label_clashes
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
KAWAII = ROOT / "examples" / "resolved" / "kawaii.yaml"


def _load_climbing(path: Path) -> ClimbingKiln:
    loaded = load(path)
    assert isinstance(loaded, ClimbingKiln)
    return loaded


def test_bidai_geometry_and_printed_closures() -> None:
    bidai_kiln = _load_climbing(BIDAI)
    g = ClimbingGeometry.of(bidai_kiln)
    assert geometry(bidai_kiln) == g
    assert g.n_chambers == 3
    assert g.door_side == "both"
    assert g.door_count == 6
    assert g.spy_port_count == 6
    assert g.stoke_port_count == 6
    assert g.vapour_port_count == 12
    assert len(g.vapour_x_centers) == 4
    assert inches(g.spy_sills[1]) == pytest.approx(56.0)
    assert inches(g.width) == pytest.approx(73.0)
    assert inches(g.brick_length_total) == pytest.approx(233.0)
    assert inches(g.chimney_base_z) == pytest.approx(73.0)
    assert inches(g.chimney_top_z) == pytest.approx(123.0)
    assert inches(g.chimney_flue_width) == pytest.approx(9.0)
    assert len(g.chamber_volumes) == 3
    assert g.total_chamber_volume > 7.5
    assert sum(g.flue_counts) == 24
    assert len(g.flue_centers) == 4
    assert steel_weight(bidai_kiln) > 50.0


def test_climbing_geometry_refuses_unbuildable_designs() -> None:
    bad_cases: list[tuple[dict[str, Any], str]] = [
        ({"chambers.count": 1}, "at least 2 chambers"),
        ({"chambers.count": 4}, "per-chamber list must match"),
        ({"partitions.flue_counts": [4, 4]}, "partition thicknesses"),
        ({"ports.vapour_shares": ["0.8", "0.8"]}, "vapour_shares"),
        ({"ports.spy_sills": ["50 in", "56 in"]}, "spy_sills and ports.spy_shares"),
        ({"ports.spy_diameter": "0 in"}, "diameter must be positive"),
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
        ({"doors.side": "top"}, "doors.side"),
        ({"doors.width": "0 in"}, "door width"),
        ({"doors.offset_from_front": "30 in"}, "extends past"),
        ({"doors.height": "55 in"}, "exceeds chamber"),
        ({"ports.stoke_offset": "15 in"}, "overlaps doorway"),
        ({"ports.stoke_offset": "35 in"}, "outside chamber"),
        ({"ports.vapour_shares": ["0.3", "0.8", "0.8"]}, "back flank"),
        ({"ports.spy_sills": ["60 in", "56 in", "50 in"]}, "upper side wall"),
        (
            {
                "ports.spy_sills": ["20 in", "56 in", "50 in"],
                "ports.spy_shares": ["0.3", "0.76", "0.75"],
            },
            "overlaps chamber 1 doorway",
        ),
        (
            {
                "ports.spy_sills": ["50 in", "14 in", "50 in"],
                "ports.spy_shares": ["0.73", "0.65", "0.75"],
            },
            "overlaps chamber 2 stoke port",
        ),
        ({"chimney.web_thickness": "15 in"}, "exceed chamber inside width"),
        ({"firebox.side_stoke_width": "6 in"}, "all be set or all omitted"),
        (
            {
                "firebox.side_stoke_width": "0 in",
                "firebox.side_stoke_height": "4 in",
                "firebox.side_stoke_z": "24 in",
                "firebox.side_stoke_y": "38 in",
            },
            "outside upright dogi wall",
        ),
        (
            {
                "firebox.side_stoke_width": "6 in",
                "firebox.side_stoke_height": "4 in",
                "firebox.side_stoke_z": "38 in",
                "firebox.side_stoke_y": "38 in",
            },
            "outside upright dogi wall",
        ),
        (
            {
                "firebox.side_stoke_width": "6 in",
                "firebox.side_stoke_height": "4 in",
                "firebox.side_stoke_z": "24 in",
                "firebox.side_stoke_y": "8 in",
            },
            "outside upright dogi wall",
        ),
        ({"chambers.side_drops": ["10 in", "10 in"]}, "per-chamber list must match"),
        ({"chambers.side_drops": ["-1 in", "0 in", "0 in"]}, "insufficient side arch rise"),
        ({"chambers.side_drops": ["26 in", "0 in", "0 in"]}, "insufficient side arch rise"),
        ({"doors.head": "gothic"}, "doors.head"),
        ({"doors.head": "lintel", "doors.height": "55 in"}, "door lintel exceeds chamber"),
        ({"ports.stoke_host": "roof"}, "ports.stoke_host"),
        ({"ports.stoke_host": "door", "ports.stoke_height": "42 in"}, "outside door bricking"),
        ({"ports.vapour_per_chamber": 0}, "ports.vapour_shares"),
        (
            {
                "doors.head": "lintel",
                "doors.height": "32 in",
                "ports.spy_sills": ["20 in", "56 in", "50 in"],
                "ports.spy_shares": ["0.3", "0.76", "0.75"],
            },
            "overlaps chamber 1 doorway",
        ),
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


def _assert_probe_clear(solid: Solid[ClimbingGeometry], probe: bd.Part) -> None:
    """Assert a probe solid intersects zero parts (filtering by bounding box first)."""
    pbb = probe.bounding_box()
    for p in solid.parts:
        bb = p.solid.bounding_box()
        if (
            bb.max.X <= pbb.min.X + 1e-6
            or pbb.max.X <= bb.min.X + 1e-6
            or bb.max.Y <= pbb.min.Y + 1e-6
            or pbb.max.Y <= bb.min.Y + 1e-6
            or bb.max.Z <= pbb.min.Z + 1e-6
            or pbb.max.Z <= bb.min.Z + 1e-6
        ):
            continue
        inter = p.solid & probe
        assert sum(s.volume for s in inter.solids()) < 1.0  # mm^3


class TestBidaiSolid:
    """Tests sharing one 3-chamber Bidai OCCT build within a single worker scope."""

    @pytest.fixture(scope="class")
    @classmethod
    def bidai_kiln(cls) -> ClimbingKiln:
        return _load_climbing(BIDAI)

    @pytest.fixture(scope="class")
    @classmethod
    def bidai_solid(cls, bidai_kiln: ClimbingKiln) -> Solid[ClimbingGeometry]:
        return build(bidai_kiln)

    @pytest.fixture(scope="class")
    @classmethod
    def bidai_report(
        cls, bidai_kiln: ClimbingKiln, bidai_solid: Solid[ClimbingGeometry]
    ) -> climbing_report.ClimbingReport:
        return climbing_report.report(bidai_kiln, bidai_solid)

    @pytest.mark.geometry
    def test_bidai_solid_ports_spyholes_xcaf_and_connectivity(
        self, bidai_solid: Solid[ClimbingGeometry], tmp_path: Path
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
        assert bidai_solid.count(climbing.PLUG_KIND) == 6  # 6 brick-seated side stoke plugs
        assert bidai_solid.count(climbing.DOOR_KIND) > 30  # coursed bricking across 6 doors
        assert (
            bidai_solid.count(climbing.ARCH_KIND) > 250
        )  # staggered arch bricks, door rings & dome
        assert bidai_solid.count(climbing.FIREBOX_KIND) > 100  # coursed radial header firebox wall
        assert bidai_solid.volume(climbing.DOOR_KIND) > 0.1
        assert bidai_solid.count(climbing.STEEL_KIND) == 9
        assert overlaps(bidai_solid) == []
        assert len(pieces([p.solid for p in bidai_solid.parts])) == 1

        # Matching doorways & upper side-wall spyholes on BOTH sides, plus brick-seated stoke plugs
        g = bidai_solid.geometry
        left_doors = [p for p in bidai_solid.parts if p.name.startswith("door-") and "L " in p.name]
        right_doors = [
            p for p in bidai_solid.parts if p.name.startswith("door-") and "R " in p.name
        ]
        left_plugs = [p for p in bidai_solid.parts if "L stoke plug" in p.name]
        right_plugs = [p for p in bidai_solid.parts if "R stoke plug" in p.name]
        assert len(left_doors) > 30
        assert len(right_doors) > 30
        assert all(p.solid.bounding_box().max.X < 0.0 for p in left_doors)
        assert all(p.solid.bounding_box().min.X > 0.0 for p in right_doors)
        assert len(left_plugs) == 3
        assert len(right_plugs) == 3
        assert all(p.solid.bounding_box().max.X < 0.0 for p in left_plugs)
        assert all(p.solid.bounding_box().min.X > 0.0 for p in right_plugs)
        # Stoke plugs seat flush against brick side wall outer face (46 in + 2 cm collar)
        expected_plug_x = inches(g.width / 2 + g.wall_side + 0.02)
        for plug in (*left_plugs, *right_plugs):
            bb = plug.solid.bounding_box()
            assert max(abs(bb.min.X), abs(bb.max.X)) / IN == pytest.approx(expected_plug_x, abs=0.2)

        # Upper 56 in chamber-2 side-wall spy holes physically pierce both walls & overcoats cleanly
        spy_y = g.chamber_y0[1] + g.lengths[1] * g.spy_shares[1]
        spy_z = g.floors[1] + g.spy_sills[1] + g.spy_diameter / 2
        for sp_sign in (-1.0, 1.0):
            probe_bore = cylinder_at(
                (sp_sign * (g.width / 2 - 0.01), spy_y, spy_z),
                (sp_sign, 0.0, 0.0),
                g.spy_diameter * 0.35,
                g.wall_side + g.overcoat + 0.02,
            )
            _assert_probe_clear(bidai_solid, probe_bore)

        # Chamber 3 gable side walls & side overcoats close up to 126 in extrados (> 123 in chimney)
        ch3_side_max_z = max(
            p.solid.bounding_box().max.Z / IN
            for p in bidai_solid.parts
            if p.name.startswith(("left wall ch3", "right wall ch3"))
        )
        assert ch3_side_max_z == pytest.approx(126.0, abs=0.25)
        ch3_ov_l = next(p for p in bidai_solid.parts if p.name == "chamber-3 left overcoat")
        ch3_ov_r = next(p for p in bidai_solid.parts if p.name == "chamber-3 right overcoat")
        assert pytest.approx(126.0, abs=0.05) == ch3_ov_l.solid.bounding_box().max.Z / IN
        assert pytest.approx(126.0, abs=0.05) == ch3_ov_r.solid.bounding_box().max.Z / IN

        # Enclosed dogi dome in staggered tatami wedge bricks: front y = 0, crown 66 in
        dome_parts = [p for p in bidai_solid.parts if p.name.startswith("firebox dome brick")]
        assert len(dome_parts) >= 18
        assert all(p.material == "tatami-fireclay-brick" for p in dome_parts)
        ch1_arch_parts = [p for p in bidai_solid.parts if p.name.startswith("chamber-1 arch ring")]
        assert len(ch1_arch_parts) >= 14
        assert all(p.material == "tatami-fireclay-brick" for p in ch1_arch_parts)
        fb_wall_parts = [p for p in bidai_solid.parts if p.name.startswith("firebox wall ")]
        assert len(fb_wall_parts) > 0
        assert all(p.material == "firebrick-medium-duty-smithfield" for p in fb_wall_parts)
        ch1_wall_parts = [p for p in bidai_solid.parts if p.name.startswith("left wall ch1")]
        assert len(ch1_wall_parts) > 0
        assert all(p.material == "fireclay-brick-porous-norton" for p in ch1_wall_parts)
        assert min(p.solid.bounding_box().min.Y / IN for p in dome_parts) == pytest.approx(
            0.0, abs=0.05
        )
        assert max(p.solid.bounding_box().max.Z / IN for p in dome_parts) == pytest.approx(
            66.0, abs=0.05
        )

        # XCAF STEP export writes real part names and material colors
        for p in bidai_solid.parts[:20]:
            assert p.solid.label == p.name
            assert p.solid.color is not None
            assert PART_COLORS.get(p.kind) is not None
        step_out = tmp_path / "bidai.step"
        bd.export_step(bidai_solid.compound, str(step_out))
        step_text = step_out.read_text(encoding="utf-8", errors="replace")
        assert "firebox air/stoke lintel" in step_text
        assert "firebox dome brick" in step_text
        assert "flame-diffusing pier nose 1" in step_text
        assert "chimney top cover cap" in step_text

        # Elongated tangent (fb_length > cy) and clipped (fb_length < cy) D-plan fireboxes
        elongated = varied(BIDAI, {"firebox.front_wall": "6 in"})
        assert isinstance(elongated, ClimbingKiln)
        e_parts = climbing.firebox_parts(ClimbingGeometry.of(elongated), "brick")
        assert any("firebox dome collar" in p.name for p in e_parts)
        assert any("firebox wall L" in p.name for p in e_parts)

        clipped = varied(BIDAI, {"firebox.length": "42 in"})
        assert isinstance(clipped, ClimbingKiln)
        c_parts = climbing.firebox_parts(ClimbingGeometry.of(clipped), "brick")
        assert all(p.solid.bounding_box().max.Y <= 42.0 * IN + 1.0 for p in c_parts)

    @pytest.mark.geometry
    def test_bidai_drawing_and_label_clashes(
        self,
        bidai_kiln: ClimbingKiln,
        bidai_solid: Solid[ClimbingGeometry],
        bidai_report: climbing_report.ClimbingReport,
    ) -> None:
        fig = draw(bidai_kiln, bidai_solid)
        assert label_clashes(fig) == []
        assert geometry_label_clashes(fig) == []

        data = bidai_report.to_dict()
        assert len(data["unmodeled"]) >= 1
        assert "## Unmodeled observations" in bidai_report.markdown()
        empty_unmodeled = dataclasses.replace(
            bidai_report, kiln=bidai_kiln.model_copy(update={"unmodeled": ()})
        )
        assert "## Unmodeled observations" not in empty_unmodeled.markdown()

        # Synthetic clashing labels are detected reliably
        clash_fig = Figure(figsize=(4, 4), dpi=100)
        ax = clash_fig.add_subplot(111)
        ax.text(0.5, 0.5, "FIRST COLLIDING LABEL", fontsize=12)
        ax.text(0.5, 0.5, "SECOND COLLIDING LABEL", fontsize=12)
        assert len(label_clashes(clash_fig)) == 1

    @pytest.mark.geometry
    def test_bidai_heat_report_and_chart(
        self, bidai_kiln: ClimbingKiln, bidai_report: climbing_report.ClimbingReport
    ) -> None:
        assert all(c.verdict == "agrees" for c in bidai_report.checks)
        assert bidai_report.firing.reached
        assert bidai_report.paced.reached
        data = bidai_report.to_dict()
        assert inches(data["geometry"]["brick_length_total_m"]) == pytest.approx(233.0)
        md = bidai_report.markdown()
        assert "grate bar" in md
        assert "side-wall spy holes" in md
        assert "vault vapour ports" in md
        fig = climbing_report.heat_chart(bidai_kiln, bidai_report)
        assert len(fig.axes) == 2

        # Steady settled path & tatami dome/vault report breakdown
        assert "firebox walls" in bidai_report.loss.parts
        assert "firebox dome" in bidai_report.loss.parts
        assert any(r.name == "Brick limit, firebox dome" for r in bidai_report.rules)
        sp = climbing_heat.settled(bidai_kiln, bidai_kiln.rating.temperature.kelvin())
        assert sp.air > 0.0

        # Variant omitting arch/dome materials falls back to chamber/firebox material
        fallback_data = varied(BIDAI).model_dump(by_alias=True)
        fallback_data["chambers"]["arch_material"] = None
        fallback_data["firebox"]["dome_material"] = None
        fallback_kiln = ClimbingKiln.model_validate(fallback_data)
        fallback_solid = Solid(
            ClimbingGeometry.of(fallback_kiln),
            (
                *climbing.firebox_parts(
                    ClimbingGeometry.of(fallback_kiln), "fireclay-brick-porous-norton"
                ),
            ),
        )
        assert all(
            p.material == "fireclay-brick-porous-norton"
            for p in fallback_solid.parts
            if p.name.startswith("firebox dome brick")
        )
        fallback_rep = climbing_report.report(fallback_kiln, fallback_solid)
        assert not any(r.name == "Brick limit, firebox dome" for r in fallback_rep.rules)


class TestBidaiPeepVariant:
    """Isolated door cone-peep variant run in its own xdist worker."""

    @pytest.mark.geometry
    def test_bidai_door_cone_peeps(self) -> None:
        peep_data = varied(BIDAI).model_dump(by_alias=True)
        peep_data["ports"]["cone_peeps_per_door"] = {"value": 2, "choice": "test"}
        peep_data["ports"]["cone_peep_heights"] = [
            {"value": "12 in", "choice": "test"},
            {"value": "25 in", "choice": "test"},
        ]
        peep_kiln = ClimbingKiln.model_validate(peep_data)
        peep_solid = build(peep_kiln)
        assert peep_solid.count(climbing.PLUG_KIND) == 18
        assert "door cone peeps" in climbing_report.report(peep_kiln, peep_solid).markdown()


def _assert_single_sided_door(side_choice: Literal["left", "right"], sign: int) -> None:
    side_kiln = varied(BIDAI, {"doors.side": side_choice})
    assert isinstance(side_kiln, ClimbingKiln)
    side_solid = build(side_kiln)
    assert all(
        (p.solid.bounding_box().max.X < 0.0 if sign < 0 else p.solid.bounding_box().min.X > 0.0)
        for p in side_solid.parts
        if p.name.startswith("door-")
    )
    s_fig = Figure(figsize=(12, 6), dpi=100)
    climbing_drawing.section_across(s_fig.add_subplot(121), side_solid)
    climbing_drawing.plan_cut(s_fig.add_subplot(122), side_solid)
    assert label_clashes(s_fig) == []


class TestBidaiLeftDoorVariant:
    """Isolated left single-sided door build run in its own xdist worker."""

    @pytest.mark.geometry
    def test_bidai_single_sided_door_left(self) -> None:
        _assert_single_sided_door("left", -1)


class TestBidaiRightDoorVariant:
    """Isolated right single-sided door build run in its own xdist worker."""

    @pytest.mark.geometry
    def test_bidai_single_sided_door_right(self) -> None:
        _assert_single_sided_door("right", 1)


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


def test_kawaii_geometry_and_printed_closures() -> None:
    kawaii_kiln = _load_climbing(KAWAII)
    g = ClimbingGeometry.of(kawaii_kiln)
    assert g.n_chambers == 4
    assert inches(g.width) == pytest.approx(84.0)
    assert [inches(v) for v in g.lengths] == pytest.approx([48.0] * 4)
    assert [inches(v) for v in g.crowns] == pytest.approx([68.0] * 4)
    assert [inches(v) for v in g.side_drops] == pytest.approx([10.0] * 4)
    assert inches(g.fb_crown) == pytest.approx(60.0)
    assert g.door_side == "both"
    assert g.door_head == "lintel"
    assert g.door_count == 8
    assert g.stoke_host == "door"
    assert g.vapour_port_count == 0
    assert g.spy_port_count == 8
    assert g.stoke_port_count == 8
    assert g.fb_side_stoke is not None
    assert g.chimney_flues == 6
    assert inches(g.chimney_flue_width) == pytest.approx(9.0)
    stub = Solid(
        g,
        (
            KilnPart(
                "stub",
                climbing.WALL_KIND,
                "firebrick-medium-duty-smithfield",
                box((0.0, 0.0, 0.0), (0.2, 0.2, 0.2)),
            ),
        ),
    )
    assert label_clashes(draw(kawaii_kiln, stub)) == []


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


class TestKawaiiSolid:
    """Isolated 4-chamber Kawaii OCCT build run in its own xdist worker."""

    @pytest.fixture(scope="class")
    @classmethod
    def kawaii_kiln(cls) -> ClimbingKiln:
        return _load_climbing(KAWAII)

    @pytest.fixture(scope="class")
    @classmethod
    def kawaii_solid(cls, kawaii_kiln: ClimbingKiln) -> Solid[ClimbingGeometry]:
        return build(kawaii_kiln)

    @pytest.fixture(scope="class")
    @classmethod
    def kawaii_report(
        cls, kawaii_kiln: ClimbingKiln, kawaii_solid: Solid[ClimbingGeometry]
    ) -> climbing_report.ClimbingReport:
        return climbing_report.report(kawaii_kiln, kawaii_solid)

    @pytest.mark.geometry
    def test_kawaii_solid_side_domed_vaults_ports_and_connectivity(
        self,
        kawaii_kiln: ClimbingKiln,
        kawaii_solid: Solid[ClimbingGeometry],
        kawaii_report: climbing_report.ClimbingReport,
    ) -> None:
        g = kawaii_solid.geometry
        assert overlaps(kawaii_solid) == []
        assert len(pieces([p.solid for p in kawaii_solid.parts])) == 1
        assert kawaii_solid.count(climbing.STEEL_KIND) == 12
        assert kawaii_solid.count(climbing.PLUG_KIND) == 8
        assert all(
            p.material == "tatami-fireclay-brick"
            for p in kawaii_solid.parts
            if p.name.startswith(("chamber-1 arch ring", "firebox dome brick"))
        )
        assert "firebox walls" in kawaii_report.loss.parts
        assert "firebox dome" in kawaii_report.loss.parts
        assert any(r.name == "Brick limit, firebox dome" for r in kawaii_report.rules)
        left_plugs = [p for p in kawaii_solid.parts if "L stoke plug" in p.name]
        right_plugs = [p for p in kawaii_solid.parts if "R stoke plug" in p.name]
        assert len(left_plugs) == 4
        assert len(right_plugs) == 4
        assert all(p.solid.bounding_box().max.X < 0.0 for p in left_plugs)
        assert all(p.solid.bounding_box().min.X > 0.0 for p in right_plugs)
        for i in range(1, 5):
            for side_tag in ("L", "R"):
                assert any(p.name == f"door-{i}{side_tag} lintel slab" for p in kawaii_solid.parts)

        # Upper 45 in chamber-2 side-wall spyholes pierce both side walls & overcoats cleanly
        spy_y = g.chamber_y0[1] + g.lengths[1] * g.spy_shares[1]
        spy_z = g.floors[1] + g.spy_sills[1] + g.spy_diameter / 2
        for sp_sign in (-1.0, 1.0):
            probe_bore = cylinder_at(
                (sp_sign * (g.width / 2 - 0.01), spy_y, spy_z),
                (sp_sign, 0.0, 0.0),
                g.spy_diameter * 0.35,
                g.wall_side + g.overcoat + 0.02,
            )
            _assert_probe_clear(kawaii_solid, probe_bore)

        # Side-domed vault camber: centerline bricks rise noticeably above side edges
        ch1_crown_bricks = [
            p for p in kawaii_solid.parts if p.name.startswith("chamber-1 arch ring 8.")
        ]
        mid_max_z = max(
            p.solid.bounding_box().max.Z / IN
            for p in ch1_crown_bricks
            if p.solid.bounding_box().min.X <= 0.0 <= p.solid.bounding_box().max.X
        )
        edge_max_z = min(p.solid.bounding_box().max.Z / IN for p in ch1_crown_bricks)
        assert mid_max_z - edge_max_z > 5.0

        # Two open dogi side stoke ports pierce left & right dogi masonry cleanly
        assert g.fb_side_stoke is not None
        fsw, fsh, fsz, fsy = g.fb_side_stoke
        half = g.width / 2
        for s_sign in (-1.0, 1.0):
            x_lo, x_hi = sorted((s_sign * (half + 0.01), s_sign * (half + g.wall_side - 0.01)))
            probe_box = box(
                (x_lo, fsy - fsw * 0.35, fsz + fsh * 0.2),
                (x_hi, fsy + fsw * 0.35, fsz + fsh * 0.8),
            )
            _assert_probe_clear(kawaii_solid, probe_box)

        # Single-sided left and right lintel-door drawings annotate cleanly with zero clashes
        for side_choice in ("left", "right"):
            side_kawaii = varied(KAWAII, {"doors.side": side_choice})
            assert isinstance(side_kawaii, ClimbingKiln)
            side_solid = Solid(ClimbingGeometry.of(side_kawaii), (fresh(kawaii_solid.parts[0]),))
            s_fig = Figure(figsize=(12, 6), dpi=100)
            climbing_drawing.section_across(s_fig.add_subplot(121), side_solid)
            climbing_drawing.plan_cut(s_fig.add_subplot(122), side_solid)
            assert label_clashes(s_fig) == []

        fig = draw(kawaii_kiln, kawaii_solid)
        assert label_clashes(fig) == []
        assert geometry_label_clashes(fig) == []
        assert all(c.verdict == "agrees" for c in kawaii_report.checks)
        assert kawaii_report.firing.reached
        md = kawaii_report.markdown()
        assert "lintel doors" in md
        assert "2 dogi side stoke holes" in md
        assert "door-bricking stoke holes" in md
        assert len(kawaii_report.to_dict()["unmodeled"]) >= 1
        assert "## Unmodeled observations" in md


def test_geometry_label_clashes_direct() -> None:
    fig = Figure(figsize=(8, 4), dpi=100)
    # 1. Axes without hatched polygons
    ax_plain = fig.add_subplot(121)
    ax_plain.text(0.5, 0.5, "No hatch")

    # 2. Axes with U-shaped hatched polygon + tiny triangle
    ax = fig.add_subplot(122)
    ax.set_xlim(0.0, 100.0)
    ax.set_ylim(0.0, 100.0)
    u_poly = Polygon(
        [(10, 10), (90, 10), (90, 60), (75, 60), (75, 25), (25, 25), (25, 60), (10, 60)],
        closed=True,
        hatch="////",
        facecolor="#eee",
    )
    tiny = Polygon([(5, 85), (7, 85), (6, 87)], closed=True, hatch="////", facecolor="#eee")
    ax.add_patch(u_poly)
    ax.add_patch(tiny)

    ax.text(50.0, 50.0, "Plain text skipped")
    ax.annotate("", (15.0, 15.0), (50.0, 90.0))  # empty text skipped
    hidden = ax.annotate("Hidden", (15.0, 15.0), (15.0, 15.0))
    hidden.set_visible(False)

    # Inside the U hollow: bbox overlaps pbox, yet points & vertices sit clear -> no clash
    ax.annotate("Hollow safe", (50.0, 20.0), (50.0, 48.0), ha="center", va="center")
    # Outside above U with leader arrow into U masonry -> no clash
    ax.annotate(
        "Leader safe",
        (15.0, 45.0),
        (50.0, 92.0),
        ha="center",
        arrowprops={"arrowstyle": "-", "lw": 0.6},
    )
    # Overlaps hatched masonry text box -> clash
    ax.annotate("CLASH ON BRICK", (50.0, 17.0), (50.0, 17.0), ha="center", va="center")
    # Text box contains tiny polygon vertex -> clash
    ax.annotate("COVER TINY", (6.0, 86.0), (6.0, 86.0), ha="center", va="center")

    found = {lbl for lbl, _ in geometry_label_clashes(fig, min_overlap_px=12.0)}
    assert "CLASH ON BRICK" in found
    assert "COVER TINY" in found
    assert "Hollow safe" not in found
    assert "Leader safe" not in found
    # High min_overlap_px skips small overlap polygons
    assert [lbl for lbl, _ in geometry_label_clashes(fig, min_overlap_px=1e6)] == []
