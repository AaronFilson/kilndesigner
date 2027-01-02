"""The modelling tools in scripts/modeling: what they work out, not what they draw.

They are scripts, not a package, so each is loaded from its file. PyMuPDF is not in the lock
file; the tools load it only when they open a PDF, and nothing here does.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).parents[3]
TOOLS = ROOT / "scripts" / "modeling"
READINGS = ROOT / "docs" / "modeling" / "olsen-50-car-readings.yaml"
GROUNDHOG = ROOT / "examples" / "resolved" / "meaders-groundhog.yaml"
FAST_FIRE = ROOT / "examples" / "resolved" / "olsen-fast-fire.yaml"
KAHLER = ROOT / "examples" / "resolved" / "kahler-salt.yaml"
OLSEN_50 = ROOT / "examples" / "resolved" / "olsen-50-car.yaml"
PATENT = ROOT / "examples" / "resolved" / "olsen-50-patent.yaml"
SKUTT = ROOT / "examples" / "resolved" / "skutt-km-1227-3.yaml"


def tool(name: str, folder: Path = TOOLS) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"modeling_tool_{name}", folder / f"{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up by name
    spec.loader.exec_module(module)
    return module


# photo.py: a photograph measured by its bricks


def seen(position: float) -> float:
    """Where a mark at ``position`` along a wall lands in a picture taken from one side."""
    return 1000 * position / (40 + 0.3 * position)


def test_equal_bricks_keep_their_cross_ratio_in_any_perspective() -> None:
    photo = tool("photo")
    level = [0.0, 9.0, 18.0, 27.0, 36.0]
    assert photo.cross_ratios(level) == pytest.approx([4 / 3, 4 / 3])
    marks = [seen(x) for x in level]
    assert marks[1] - marks[0] > 1.3 * (marks[4] - marks[3])  # nothing like equal in the picture
    assert photo.cross_ratios(marks) == pytest.approx([4 / 3, 4 / 3])
    short = [seen(x) for x in (0.0, 9.0, 18.0, 27.0, 33.0)]  # the last brick a 6 in bat
    assert photo.cross_ratios(short)[1] == pytest.approx(1.25)
    assert photo.cross_ratios([0.0, 9.0, 18.0]) == []


def test_the_readings_rule_out_a_three_inch_course(capsys: pytest.CaptureFixture[str]) -> None:
    photo = tool("photo")
    assert photo.measure(READINGS) == 0
    out = capsys.readouterr().out
    # The sill's four bricks are equal, and grow toward the camera's side
    assert out.count("against 1.333: equal") == 2
    assert "NOT equal" not in out
    assert "(grows +11% along the row)" in out
    # A level 9 in brick bounds a course from above: 2½ in with a joint fits, 3 in can't
    assert "at most 2.81 in by 'right jamb stretcher'" in out
    assert "2.625 in: face seen 21.0 deg off square" in out
    assert "3.000 in: impossible" in out
    assert "right jamb bare" in out


def test_a_row_with_an_odd_brick_is_called_out(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    photo = tool("photo")
    readings = tmp_path / "readings.yaml"
    readings.write_text(
        "rulers:\n  - {name: row, axis: x, unit: 9, marks: [0, 90, 180, 270, 330]}\n",
        encoding="utf-8",
    )
    assert photo.measure(readings) == 0
    out = capsys.readouterr().out
    assert "marks 1-4: cross-ratio 1.333 against 1.333: equal" in out
    assert "marks 2-5: cross-ratio 1.250 against 1.333: NOT equal, or a mark is off" in out


def test_the_model_is_set_against_the_photograph(capsys: pytest.CaptureFixture[str]) -> None:
    """The Olsen 50 is its maker's kit since 2026-12-05, and differs from the book's photograph
    where the kit is narrower and its setting taller. Built from the photograph alone it was
    2 in the other way at the corner: the span no size was built from is the one that tells."""
    photo = tool("photo")
    assert photo.check(READINGS, OLSEN_50) == 0
    out = capsys.readouterr().out
    assert "opening at the sill                  photo  34.93  model  36.50   +1.57  agrees" in out
    assert "right jamb bare                      photo   9.00  model   9.00   +0.00  agrees" in out
    assert "opening to the right corner          photo  14.22  model  11.75   -2.47  DIFFERS" in out
    assert (
        "sill to springing                    photo at most  42.91  model  49.88  TOO TALL" in out
    )
    assert "door arch rise                       photo at most   4.48  model   4.56  fits" in out
    assert "2 of 6 differ" in out


def test_a_model_size_is_arithmetic_on_the_designs_values(tmp_path: Path) -> None:
    photo = tool("photo")
    values = photo.design_values(OLSEN_50)
    # Lengths in inches, plain numbers as they are; a material or a temperature is not a size
    assert values["chamber.width"] == pytest.approx(45.5)
    assert values["burners.per_side"] == 7
    assert "chamber.material" not in values
    assert "site.ambient" not in values
    beside = "(chamber.width - opening.width) / 2 + chamber.wall + chamber.backup"
    assert photo.worked(beside, values) == pytest.approx(11.5)
    assert photo.worked("-opening.rise * 2", values) == pytest.approx(-9.125)
    with pytest.raises(ValueError, match=r"chamber\.material is not a length or a number"):
        photo.worked("chamber.material + 1", values)
    with pytest.raises(ValueError, match=r"only numbers, section\.key names"):
        photo.worked("abs(chamber.width)", values)
    readings = tmp_path / "readings.yaml"
    readings.write_text("model:\n  - {reading: nothing, is: '1 + 1'}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no span or upright reading is named 'nothing'"):
        photo.check(readings, OLSEN_50)


# pdf.py: a render's file name


def test_a_render_is_named_by_its_resolution_too() -> None:
    pdf = tool("pdf")
    assert pdf.crop_name(160, 150, None) == "p160-150dpi.png"
    coarse = pdf.crop_name(7, 100, "0,0.63,0.3,0.97")
    fine = pdf.crop_name(7, 520, "0,0.63,0.3,0.97")
    assert coarse == "p007-0_0.63_0.3_0.97-100dpi.png"
    assert coarse != fine  # a coarse render no longer overwrites a fine one


# figfit.py: a figure's frame from its printed dimensions


def figure(**extra: Any) -> dict[str, Any]:
    """A figure drawn at 10 px/in across and 12 px/in up, its origin at pixel (100, 900)."""
    return {
        "origin": {"px": [100, 900], "at": [0, 0]},
        "dimensions": [
            {"text": "30", "inches": 30, "axis": "x", "a": [100, 950], "b": [400, 950]},
            {"text": "48", "inches": 48, "axis": "z", "a": [60, 900], "b": [60, 324]},
            *extra.get("more", []),
        ],
    }


def test_a_figures_frame_comes_from_its_printed_dimensions() -> None:
    pytest.importorskip("scipy")
    figfit = tool("figfit")
    frame, rows = figfit.frame_of(figure())
    assert math.hypot(*frame.u) == pytest.approx(10)
    assert math.hypot(*frame.v) == pytest.approx(12)  # a stretched page: each axis its own scale
    assert frame.px(30, 0) == pytest.approx((400, 900))
    assert frame.px(0, 48) == pytest.approx((100, 324))  # up the page is fewer pixels
    assert [row["off"] for row in rows] == pytest.approx([0, 0])
    # A dimension drawn a fifth too long for its number stands out against its axis
    odd = {"text": "20", "inches": 20, "axis": "x", "a": [100, 990], "b": [340, 990]}
    _, rows = figfit.frame_of(figure(more=[odd]))
    assert rows[2]["off"] == pytest.approx(0.2)
    assert abs(rows[2]["off"]) > figfit.SCALE_OFF
    with pytest.raises(ValueError, match="no printed dimension along z"):
        figfit.frame_of({"origin": figure()["origin"], "dimensions": figure()["dimensions"][:1]})


def test_a_line_is_found_where_the_figure_draws_it() -> None:
    np = pytest.importorskip("numpy")
    pytest.importorskip("scipy")
    figfit = tool("figfit")
    frame, _ = figfit.frame_of(figure())
    ink = np.zeros((1000, 600), dtype=bool)
    ink[300:900, 198:203] = True  # an upright drawn at X = 10 in
    line = {"kind": "v", "from": 2.0, "to": 46.0, "parts": ["wall"]}
    assert figfit.judge(ink, frame, {**line, "where": 10.0})["verdict"] == "here"
    moved = figfit.judge(ink, frame, {**line, "where": 13.0})
    assert moved["verdict"] == "moved"
    assert moved["shift"] == pytest.approx(-3.0, abs=0.3)
    assert figfit.judge(ink, frame, {**line, "where": 25.0})["verdict"] == "not drawn"
    assert figfit.judge(ink, frame, {**line, "where": 80.0})["verdict"] == "off the figure"


# sweep.py: one variant fired


@pytest.mark.slow
def test_a_sweep_fires_a_gas_kiln_and_reports_a_refusal() -> None:
    sweep = tool("sweep")
    base = sweep.fire((str(KAHLER), {}))
    assert base["variant"] == "base"
    assert base["reached"]
    assert base["loss_W"] == pytest.approx(19494, rel=0.01)
    assert base["hours"] == pytest.approx(6.03, abs=0.1)
    assert base["draft_Pa"] > 0  # its chimney pulls more than the path loses
    refused = sweep.fire((str(KAHLER), {"arch.rise": "0 in"}))
    assert refused["variant"] == "arch.rise=0 in"
    assert "rises more than nothing" in refused["refused"]


@pytest.mark.slow
def test_a_sweep_fires_an_updraft_car_kiln() -> None:
    sweep = tool("sweep")
    base = sweep.fire((str(OLSEN_50), {}))
    assert base["reached"]
    assert base["loss_W"] == pytest.approx(18824, rel=0.01)
    # Less fire and the same exit flues: the draft has something left over. The file gives no
    # firing rate (its burners fire at their rating), so the sweep sets one it leaves out
    less = sweep.fire((str(OLSEN_50), {"burners.firing_rate": "7000 Btu/hr/ft^3"}))
    assert less["draft_Pa"] > 0 > base["draft_Pa"]
    assert less["hours"] > base["hours"]
    # A whole number is read as one
    few = sweep.fire(
        (str(OLSEN_50), {"burners.per_side": "6", "burners.firing_rate": "13000 Btu/hr/ft^3"})
    )
    assert "more than 87,945" in few["refused"]


@pytest.mark.slow
def test_a_sweep_fires_an_electric_kiln() -> None:
    sweep = tool("sweep")
    base = sweep.fire((str(SKUTT), {}))
    assert base["reached"]
    assert base["surface_W_in2"] > 0
    assert "draft_Pa" not in base  # no fuel, no draft


# probe.py: a first look at a kiln


def test_a_probe_prints_the_envelope_before_anything_is_built(
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = tool("probe")
    assert probe.look(PATENT, {}, False) == 0
    out = capsys.readouterr().out
    assert out.startswith("Olsen 50 cu ft updraft, patent\n")
    # A length in inches, a count as it is, an area, a volume and a row of places
    assert "  frame_width               60.0000 in" in out
    assert "  per_side                        7" in out
    assert "  flue_area                   90.00 sq in" in out
    assert "  setting_volume             50.000 cu ft" in out
    assert "  joist_rows             6.250, 15.250, 24.250, 33.250, 42.250, 51.250 in" in out
    assert "parts" not in out
    # A value changed for this look only
    assert probe.look(PATENT, {"door.thickness": "6 in"}, False) == 0
    assert "  frame_depth               71.0000 in" in capsys.readouterr().out
    # What can't be built is refused here as it is by the build: a 9 in door can't swing
    with pytest.raises(ValueError, match="can't swing"):
        probe.look(PATENT, {"door.thickness": "9 in"}, False)
    assert probe.shown("skew_angle", 0.5) == "       0.5"
    assert probe.density("angle iron") is None
    assert probe.density("ifb-k26") == pytest.approx(657, abs=1)


@pytest.mark.geometry
def test_a_probe_of_the_solid_says_what_overlaps_and_what_floats(
    capsys: pytest.CaptureFixture[str],
) -> None:
    probe = tool("probe")
    assert probe.look(PATENT, {}, True) == 0
    out = capsys.readouterr().out
    assert "1552 parts" in out
    assert "  door           156      21402.1 cu in       508 lb  ifb-k26" in out
    assert "  steel           30       2191.4 cu in          -  angle iron" in out
    assert "overlaps: 0" in out
    # The kiln's frame is one piece and the hinged door's steel another
    assert "steel: 30 parts in 2 piece(s)" in out
    assert "  apart from the first: door hinge stile, door latch stile, door top rail" in out
    # The latches and the skewback braces' legs stand outside the posts' 60 in
    assert "extent (in): x -31.75 to 32.50, y -9.00 to 66.50, z -17.31 to 61.69" in out


# check.py: a stopped run names what never ended


def test_a_stopped_run_names_the_tests_that_never_ended() -> None:
    check = tool("check", ROOT / "scripts")
    log = [
        "core/tests/test_a.py::test_one ",
        "[gw0] [ 25%] PASSED core/tests/test_a.py::test_one ",
        "core/tests/test_a.py::test_hangs[a case-with spaces] ",
        "core/tests/test_b.py::test_two ",
        "[gw1] [ 50%] FAILED core/tests/test_b.py::test_two ",
        "core/tests/test_b.py::test_waits ",
        "[gw1] [ 75%] SKIPPED core/tests/test_b.py::test_waits ",
        "Timeout (0:10:00)!",
        "<freed thread state>",
    ]
    assert check.unfinished(log) == ["core/tests/test_a.py::test_hangs[a case-with spaces]"]
    said = check.digest("pytest", check.TIMED_OUT, "\n".join(log))
    assert said[0] == "never ended: core/tests/test_a.py::test_hangs[a case-with spaces]"
    assert said[-1] == "<freed thread state>"
    # A run that ended says its failures and its tally, not every test's line
    done = "\n".join(
        [*log[:7], "FAILED core/tests/test_b.py::test_two - assert 1 == 2", "1 failed, 2 passed"]
    )
    assert check.digest("pytest", 1, done) == [
        "FAILED core/tests/test_b.py::test_two - assert 1 == 2",
        "1 failed, 2 passed",
    ]
    assert check.digest("ruff", 0, "one\nAll checks passed!\n") == ["All checks passed!"]


def test_coverage_under_the_floor_fails_the_check_whatever_pytest_exits_with() -> None:
    check = tool("check", ROOT / "scripts")
    under = "FAIL Required test coverage of 98.0% not reached. Total coverage: 97.95%\n9 passed"
    over = "Required test coverage of 98.0% reached. Total coverage: 99.02%\n9 passed"
    assert check.judged("pytest", 0, under) == 1
    assert check.judged("pytest", 0, over) == 0
    # Its own failures and a stopped run stay what they were; other checks aren't read for it
    assert check.judged("pytest", 2, under) == 2
    assert check.judged("pytest", check.TIMED_OUT, under) == check.TIMED_OUT
    assert check.judged("ruff", 0, under) == 0
    assert check.digest("pytest", 1, under) == [under.splitlines()[0], "9 passed"]


def test_scan_pack_and_ingest_design3(tmp_path: Path) -> None:
    scan_pack = tool("scan_pack")
    ingest = tool("ingest")

    index = scan_pack.load_scan_index()
    assert scan_pack.resolve_book_page(20, index) == ("docs/research/kiln-reference.pdf", 35)
    assert scan_pack.resolve_book_page(46, index) == ("docs/research/kiln-reference.pdf", 8)
    assert scan_pack.resolve_book_page(97, index) == ("docs/research/kiln-reference.pdf", 83)
    assert scan_pack.resolve_book_page(201, index) == ("docs/research/kiln-reference.pdf", 185)
    assert scan_pack.resolve_book_page(74, index) == (
        "docs/research/Scanned_20261025-1022.pdf",
        3,
    )
    assert scan_pack.resolve_book_page(233, index) == (
        "docs/research/Scanned_20261025-1022.pdf",
        5,
    )
    assert scan_pack.resolve_book_page(10, index) is None
    assert scan_pack.parse_page_spec("pp. 94-96, p. 200") == [94, 95, 96, 200]
    assert scan_pack.parse_figure_tokens(["Fig 4-36", "Figs. 8-5 to 8-7"]) == {
        "4-36",
        "8-5",
        "8-7",
    }

    bidai_d2 = scan_pack.extract_design2(ROOT / "examples" / "archive" / "design2" / "bidai.yaml")
    bidai_findings = scan_pack.audit_design2(bidai_d2)
    assert any(f["kind"] == "not_modelled" for f in bidai_findings)

    kawaii_d2 = scan_pack.extract_design2(ROOT / "examples" / "archive" / "design2" / "kawaii.yaml")
    kawaii_findings = scan_pack.audit_design2(kawaii_d2)
    assert any(
        f["kind"] == "handedness" and "chamber-2:spy-2" in f["target"] for f in kawaii_findings
    )
    dossier = scan_pack.render_dossier_markdown(kawaii_d2, kawaii_findings)
    assert "Axis Translation Banner" in dossier
    assert "chamber-2:spy-2" in dossier

    pack_dir = scan_pack.build_scan_pack("kawaii", out_root=tmp_path, render_pdfs=False)
    assert (pack_dir / "dossier.md").is_file()
    assert (pack_dir / "figures.yaml").is_file()
    assert (pack_dir / "starter.yaml").is_file()

    assert "chamber-2:spy-2" in ingest.summary("kawaii")


def test_figfit_plan_and_photo_list_indexing() -> None:
    import types

    figfit = tool("figfit")
    photo = tool("photo")

    fake_geom = types.SimpleNamespace(
        width=1.0,
        count=3,
        flag=True,
        lengths=(1.0, 2.0),
        counts=(2, 4),
    )
    inches_map = figfit.geometry_inches(fake_geom)
    assert inches_map["lengths"] == pytest.approx([1.0 / 0.0254, 2.0 / 0.0254])
    assert inches_map["counts"] == [2, 4]
    assert "flag" not in inches_map

    pl = figfit.plane_of({"kind": "plan", "at": 50.0}, fake_geom)
    pl_flip = figfit.plane_of({"kind": "plan", "at": 50.0, "flip_y": True}, fake_geom)
    assert pl.z_dir.Z > 0
    assert pl_flip.z_dir.Z < 0

    kawaii_path = ROOT / "examples" / "resolved" / "kawaii.yaml"
    vals = photo.design_values(kawaii_path)
    assert vals["chambers.crowns"][1] == pytest.approx(68.0)
    assert photo.worked("chambers.crowns[1] - chambers.floors[1]", vals) == pytest.approx(12.5)
    with pytest.raises(ValueError, match="index it with \\[i\\]"):
        photo.worked("chambers.crowns", vals)
    with pytest.raises(ValueError, match="not a list"):
        photo.worked("doors.height[0]", vals)
    assert photo.check(ROOT / "docs" / "modeling" / "kawaii-readings.yaml", kawaii_path) == 0


def test_verify_pack_and_probe_design3(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from kilndesigner.resolved.solid import KilnPart, Solid, box

    verify_pack = tool("verify_pack")
    probe = tool("probe")

    passed, summary_path = verify_pack.verify_kiln(
        SKUTT, out_dir=tmp_path, skip_pdf=True, render_proof=True
    )
    assert passed is True
    assert summary_path.is_file()
    assert (tmp_path / "sheet.png").is_file()
    assert (tmp_path / "proof-6views.png").is_file()
    assert "**Verdict:** **PASS**" in summary_path.read_text(encoding="utf-8")
    assert "Enclosure leaks:** 0" in summary_path.read_text(encoding="utf-8")

    # Open-top and open-side synthetic chambers must both be caught by check_enclosure
    open_top = Solid(
        None,
        (
            KilnPart("wL", "wall", "b", box((-0.5, 0.0, 0.0), (-0.4, 1.0, 1.0))),
            KilnPart("wR", "wall", "b", box((0.4, 0.0, 0.0), (0.5, 1.0, 1.0))),
            KilnPart("wF", "wall", "b", box((-0.4, 0.0, 0.0), (0.4, 0.1, 1.0))),
            KilnPart("wB", "wall", "b", box((-0.4, 0.9, 0.0), (0.4, 1.0, 1.0))),
        ),
    )
    top_leaks = verify_pack.check_enclosure(open_top)
    assert any(lk.startswith("open top") for lk in top_leaks)

    open_side = Solid(
        None,
        (
            KilnPart("floor", "floor", "b", box((-0.5, 0.0, 0.0), (0.5, 1.0, 0.1))),
            KilnPart("roof", "arch", "b", box((-0.5, 0.0, 0.9), (0.5, 1.0, 1.0))),
        ),
    )
    side_leaks = verify_pack.check_enclosure(open_side)
    assert any("open left side" in lk or "open right side" in lk for lk in side_leaks)

    assert probe.look(SKUTT, {}, with_solid=True) == 0
    assert "overlaps: 0" in capsys.readouterr().out

    assert probe.look(ROOT / "examples" / "resolved" / "bidai.yaml", {}, with_solid=False) == 0
    assert "Kyoto Bidai climbing kiln" in capsys.readouterr().out
