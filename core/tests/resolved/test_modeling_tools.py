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
    assert "67 parts" in out
    assert "  door             1      21402.1 cu in       508 lb  ifb-k26" in out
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
