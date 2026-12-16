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

from kilndesigner.resolved.build import load as load_kiln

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


# fds.py: a kiln's gas as a fluid, for NIST's Fire Dynamics Simulator


def test_an_fds_case_is_the_kiln_at_the_one_d_models_state(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fds = tool("fds")
    state = fds.write_case(GROUNDHOG, "hog", out=tmp_path)
    text = (tmp_path / "hog" / "hog.fds").read_text(encoding="ascii")
    lines = text.splitlines()
    # 81 in across (the 9 in side walls and a margin), 180 in along and 132 in up in cells of
    # 1½ by 3 by 1½ in: four meshes
    assert state["cell_count"] == 54 * 60 * 88
    assert sum(line.startswith("&MESH IJK=54,15,88") for line in lines) == 4
    # The openings are cut at the kiln's own areas: six inlets and seven exits
    assert state["inlets_sq_in"] == pytest.approx(243.0)
    assert state["exits_sq_in"] == pytest.approx(236.25)
    assert sum(line.startswith("&HOLE") for line in lines) == 13
    # The ware and the brick at cone 10; the chimney's faces as the 1-D model leaves them
    assert "&SURF ID='HOT', TMP_FRONT=1285.0, EMISSIVITY=0.93" in text
    assert [round(t) for t in state["stack_faces_K"]] == sorted(
        (round(t) for t in state["stack_faces_K"]), reverse=True
    )
    assert f"&SURF ID='STACK1', TMP_FRONT={state['stack_faces_K'][0] - 273.15:.1f}" in text
    # The wood gas carries the wood's water: 17.96 MJ a dry kilogram is 14.73 a wet one, and
    # the 1-D model's fuel is let off the firebox floor's 20 sq ft
    assert "&SPEC ID='WOOD GAS', FORMULA='CH2.0152O0.9526'" in text
    by_hand = (18.5 - 2.44 * 0.18 / 0.82) * 1000 / (1 + 0.18 / 0.82)
    assert f"HEAT_OF_COMBUSTION={by_hand:.1f}, SOOT_YIELD=0, CO_YIELD=0." in text
    assert by_hand == pytest.approx(14731, abs=1)
    flux = state["fuel_kg_s"] / 0.82 / (60 * 48 * 0.0254**2)
    assert f"MASS_FLUX(1)={flux:.6f}" in text
    assert state["air_ratio"] == 1.2
    assert state["air_kg_s"] * 3600 == pytest.approx(880, rel=0.01)
    assert "&RADI PATH_LENGTH=0.5 /" in text
    # The setting is its twenty pieces, each a square post 9 in wide on the grid's lines and
    # 3 in from the next, not one block: the gas has the gaps to go through. A square post
    # shows a quarter more face than the round piece it stands for. Each stands to 4 in of the
    # vault as the design has it, on the grid: the outer two of a row 13½ in, the middle two 24
    posts = [line for line in lines if line.startswith("&OBST") and "SURF_ID='WARE'" in line]
    assert len(posts) == state["pieces"] == 20
    assert state["piece_in"] == pytest.approx([9.0, 9.0, 24.0])
    assert state["gaps_in"] == pytest.approx([3.0, 3.0])
    row = ((-22.5, 13.5), (-10.5, 24.0), (1.5, 24.0), (13.5, 13.5))
    for post, (xa, tall) in zip(posts[:4], row, strict=True):
        cut = ",".join(f"{v * 0.0254:.5f}" for v in (xa, xa + 9.0, 57.0, 66.0, 0.0, tall))
        assert post == f"&OBST XB={cut}, SURF_ID='WARE' /"
    assert state["ware_faces_sq_ft"] == pytest.approx(
        10 * ((36 * 13.5 + 81) + (36 * 24.0 + 81)) / 144
    )
    assert state["ware_faces_sq_ft"] / state["kiln_ware_faces_sq_ft"] == pytest.approx(
        1.267, abs=0.005
    )
    # Where the gas goes at the middle row is measured: between the pieces, beside, over
    for where in ("between the pieces", "beside the setting on the left", "over the setting"):
        assert f"&DEVC ID='gas {where}'" in text
    # And by each file's own height, the outer pieces being lower than the middle ones: over
    # each file from its own top, its strip reaching half way across the 3 in lanes beside
    # it, and in each lane up to the lower of its two files

    def plane(name: str) -> list[float]:
        (line,) = [x for x in lines if x.startswith(f"&DEVC ID='gas {name}', XB=")]
        return [float(v) / 0.0254 for v in line.split("XB=")[1].split(",")[:6]]

    def ends(planes: list[list[float]], a: int) -> list[float]:
        return [v for p in planes for v in (p[a], p[a + 1])]

    def near(values: list[float]) -> Any:
        return pytest.approx(values, abs=1e-3)

    over = [plane(f"over file {i}") for i in (1, 2, 3, 4)]
    assert ends(over, 0) == near([-22.5, -12, -12, 0, 0, 12, 12, 22.5])
    assert ends(over, 4) == near([13.5, 30, 24, 30, 24, 30, 13.5, 30])
    between = [plane(f"between files {i} and {i + 1}") for i in (1, 2, 3)]
    assert ends(between, 0) == near([-13.5, -10.5, -1.5, 1.5, 10.5, 13.5])
    assert ends(between, 4) == near([0, 13.5, 0, 24, 0, 13.5])
    assert len({(p[2], p[3]) for p in over + between}) == 1  # all at the middle row
    # Which pieces take the heat: a device for each of the five rows and the four files
    assert sum(line.startswith("&DEVC ID='heat to ware row ") for line in lines) == 5
    assert sum(line.startswith("&DEVC ID='heat to ware file ") for line in lines) == 4
    # What the rows cost: the section's pressure a cell before the first and behind the last
    assert "&DEVC ID='p before the setting', XB=-0.76200,0.76200,1.37160,1.44780," in text
    assert "&DEVC ID='p behind the setting', XB=-0.76200,0.76200,2.97180,3.04800," in text
    # FDS refuses a device whose name holds a comma
    assert not [line for line in lines if line.startswith("&DEVC") and "," in line.split("'")[1]]
    assert lines[-1] == "&TAIL /"
    # Refined at the two ends: six meshes on four processes, the fine ones with halved cells
    # FDS's own noise and pressure solver unless asked: another seed is another run of the
    # same case, and UGLMAT is the solver that is exact where meshes meet
    assert "RND_SEED" not in text
    assert "&PRES" not in text
    assert (state["seed"], state["solver"]) == (None, "fft")
    fine = fds.write_case(
        GROUNDHOG,
        "fine",
        cells="1.5x3x1.5r",
        soot=0.015,
        radiation="wsgg",
        seed=2,
        solver="uglmat",
        out=tmp_path,
    )
    text = (tmp_path / "fine" / "fine.fds").read_text(encoding="ascii")
    assert "&MISC TMPA=21.11, RND_SEED=2 /" in text
    assert "&PRES SOLVER='UGLMAT' /" in text
    assert (fine["seed"], fine["solver"]) == (2, "uglmat")
    assert fine["cell_count"] == 2 * (108 * 12 * 72 + 54 * 12 * 52) + 2 * 54 * 18 * 88
    assert text.count("&MESH IJK=108,12,72") == 2
    assert "MPI_PROCESS=3 /" in text
    assert "SOOT_YIELD=0.015" in text
    assert "&RADI WSGG_MODEL=T /" in text
    # A point in the design's own firing: the ware at 500 °C, 4.8 h in at 100 °C an hour, a
    # small clear fire taking a fifth of the air the chimney would draw, its brick still cool
    mid = fds.write_case(GROUNDHOG, "mid", at=500.0, out=tmp_path)
    text = (tmp_path / "mid" / "mid.fds").read_text(encoding="ascii")
    assert mid["hours"] == pytest.approx(4.8, abs=0.1)
    assert mid["ware_K"] - 273.15 == pytest.approx(500.5, abs=1.0)
    assert mid["state"].startswith("4.8 h into the design's firing, the ware at 50")
    assert mid["air_ratio"] == 1.2
    assert 0.15 < mid["air_kg_s"] / mid["open_air_kg_s"] < 0.3
    assert mid["fuel_kg_s"] < state["fuel_kg_s"] / 3
    assert mid["gas_K"] > mid["stack_K"][0] > mid["stack_K"][-1] > mid["top_K"]
    assert max(mid["stack_faces_K"]) < min(state["stack_faces_K"]) - 300
    assert mid["to_chimney_W"] > 0
    assert f"&SURF ID='HOT', TMP_FRONT={mid['ware_K'] - 273.15:.1f}" in text
    # There the stoker holds the air back, and so does the case: the six inlets shut to the
    # room and the 1-D model's air blown in over their 243 sq in; only the exits are holes.
    # The chamber's gas changes in a little over a quarter of a minute at that flow
    assert (state["inlets"], mid["inlets"]) == ("open", "held")
    assert text.count("&HOLE") == 7
    speed = mid["air_kg_s"] / (101325 / (287.05 * mid["ambient_K"])) / (243 * 0.0254**2)
    assert f"&SURF ID='AIR', VEL={-speed:.5f}, TMP_FRONT=" in text
    assert text.count("SURF_ID='AIR' /") == 6
    assert mid["change_s"] == pytest.approx(17, abs=2)
    # A slow start's other ways, cut as they are built: a slab on the chimney's top with a
    # slot a tenth of the flue's 60 in, or the inlets bricked to a tenth of their area (four
    # rows of cells up the middle inlet), FDS left to find the air
    damped = fds.write_case(GROUNDHOG, "damped", at=500.0, inlets="open", damper=0.1, out=tmp_path)
    text = (tmp_path / "damped" / "damped.fds").read_text(encoding="ascii")
    assert (damped["flue_top_sq_in"], damped["kiln_flue_sq_in"]) == pytest.approx((54.0, 540.0))
    assert text.count("&HOLE") == 13
    assert text.count("2.43840,2.47650, SURF_ID='SHELL'") == 2
    bricked = fds.write_case(GROUNDHOG, "bricked", at=500.0, inlets="0.1", out=tmp_path)
    text = (tmp_path / "bricked" / "bricked.fds").read_text(encoding="ascii")
    assert bricked["inlets_sq_in"] == pytest.approx(27.0)
    assert (text.count("&HOLE"), text.count("SURF_ID='AIR'")) == (8, 0)
    # The third way, a small fire with everything open: the 1-D model's firing held by the
    # wood alone, a thin fire taking nearly all the chimney draws, and more wood than held
    wide = fds.write_case(GROUNDHOG, "wide", at=500.0, open_up=True, out=tmp_path)
    assert wide["inlets"] == "open"
    assert wide["state"].startswith("4.8 h into the design's firing with everything open")
    assert wide["air_ratio"] > 2
    assert 0.75 < wide["air_kg_s"] / wide["open_air_kg_s"] <= 1.0
    assert wide["fuel_kg_s"] > 1.5 * mid["fuel_kg_s"]
    # Past the end of the firing is its last minute
    assert fds.one_d(load_kiln(GROUNDHOG), 1.2, 5000.0)["hours"] == pytest.approx(12.7, abs=0.1)
    # More space over the chimney's top is more cells up, and nothing else
    tall = fds.write_case(GROUNDHOG, "tall", over=60.0, out=tmp_path)
    assert (tall["over_in"], state["over_in"]) == (60.0, 18.0)
    assert tall["cell_count"] == 54 * 60 * (88 + 28)
    # What can't be written is refused with its reason
    with pytest.raises(ValueError, match="for a groundhog or the fast-fire kiln only so far"):
        fds.write_case(KAHLER, "box", out=tmp_path)
    with pytest.raises(ValueError, match="'gray'"):
        fds.write_case(GROUNDHOG, "bad", radiation="bands", out=tmp_path)
    with pytest.raises(ValueError, match="solver 'exact': one of fft, uglmat"):
        fds.write_case(GROUNDHOG, "bad", solver="exact", out=tmp_path)
    with pytest.raises(ValueError, match="don't divide"):
        fds.write_case(GROUNDHOG, "odd", cells="7", out=tmp_path)
    with pytest.raises(ValueError, match="cells of 3 by 3 in close the setting's gaps"):
        fds.write_case(GROUNDHOG, "coarse", cells="3", out=tmp_path)
    with pytest.raises(ValueError, match="inlets 'ajar'"):
        fds.write_case(GROUNDHOG, "ajar", inlets="ajar", out=tmp_path)
    with pytest.raises(ValueError, match=r"inlets '1\.5'"):
        fds.write_case(GROUNDHOG, "wide", inlets="1.5", out=tmp_path)
    with pytest.raises(ValueError, match="damper 0"):
        fds.write_case(GROUNDHOG, "shut", damper=0.0, out=tmp_path)
    assert fds.snap(-27.25, 4.5, 1.5) == (-27.0, -22.5)
    assert fds.snap(0.2, 0.3, 1.5) == (0.0, 1.5)
    # Across the kiln a thing is placed by its middle, so that a pair the same distance each
    # side of the centre line is cut the same distance each side, ties going outward
    for middle, size in (
        (16.5, 4.5),
        (6.0, 4.5),
        (24.0, 4.5),
        (5.83, 9.0),
        (17.5, 9.0),
        (3.0, 1.0),
    ):
        low, high = fds.centred(middle, size, 1.5)
        assert fds.centred(-middle, size, 1.5) == (-high, -low)
        assert (high - low) / 1.5 == max(1, round(size / 1.5))
        assert abs((low + high) / 2 - middle) <= 0.75
    assert fds.centred(16.5, 4.5, 1.5) == (15.0, 19.5)  # three cells, a tie: outward
    assert fds.centred(14.5, 4.5, 1.5) == (12.0, 16.5)
    assert fds.centred(5.83, 9.0, 1.5) == (1.5, 10.5)  # six cells: its middle on a line
    assert fds.centred(-0.75, 4.5, 1.5) == (-3.0, 1.5)
    # The groundhog's exits as cut, 4½ in wide: three pairs the same distance each side, and
    # the middle one, three cells on a grid with a line down the centre, half a cell right
    holes = [line for line in lines if line.startswith("&HOLE")]
    assert [round(float(line.split("=")[1].split(",")[0]) / 0.0254, 2) for line in holes[-7:]] == [
        -27.0,
        -18.0,
        -9.0,
        -1.5,
        4.5,
        13.5,
        22.5,
    ]
    # FDS's answers, read back: a run whose every measurement reads its own row number
    names = ["Time", *(line.split("'")[1] for line in lines if line.startswith("&DEVC"))]
    rows = [",".join(["s"] * len(names)), ",".join(f'"{n}"' for n in names)]
    rows += [",".join(str(float(t)) for _ in names) for t in range(1, 11)]
    (tmp_path / "hog" / "hog_devc.csv").write_text("\n".join(rows) + "\n", encoding="ascii")
    burned = ["s,kW", '"Time","HRR"', *(f"{t}.0,650.0" for t in range(1, 11))]
    (tmp_path / "hog" / "hog_hrr.csv").write_text("\n".join(burned) + "\n", encoding="ascii")
    mean, spread, start, end = fds.averaged(tmp_path / "hog" / "hog_devc.csv", 0.5)
    assert (start, end) == (5.0, 10.0)
    assert mean["air in"] == pytest.approx(7.5)
    assert spread["air in"] == pytest.approx(math.sqrt(35 / 12))
    compared = {what: (ours, theirs) for what, ours, theirs in fds.compare(state, mean, 650.0)}
    # The air is the gas leaving less the fuel let in
    wet = state["fuel_kg_s"] / 0.82
    drawn = compared["air drawn, nothing held back, kg/h"]
    assert drawn == pytest.approx((880, (7.5 - wet) * 3600), rel=0.01)
    given = compared["the fuel's whole heat (given to both), kW"]
    assert given == pytest.approx((621.1, 621.1), rel=0.01)
    assert compared["burned in the kiln, kW"][0] == pytest.approx(621.1, rel=0.01)
    # FDS's whole fire is what burned anywhere it models, past the chimney's top too
    assert compared["burned anywhere modelled, kW"] == pytest.approx((621.1, 650.0), rel=0.01)
    # Short of air the 1-D model has no figure for what burned
    rich = {w: ours for w, ours, _ in fds.compare({**state, "air_ratio": 0.9}, mean, 650.0)}
    assert math.isnan(rich["burned in the kiln, kW"])
    assert math.isnan(rich["burned anywhere modelled, kW"])
    with pytest.raises(ValueError, match="only the fast-fire kiln's case takes where its grates"):
        fds.write_case(GROUNDHOG, "grated", grate="mouth", out=tmp_path)
    with pytest.raises(ValueError, match="only the fast-fire kiln's case takes how theirs"):
        fds.write_case(GROUNDHOG, "boxed", fireboxes="own", out=tmp_path)
    assert compared["kept: heat to brick and ware, kW"][1] == pytest.approx(22.5)
    # With the air held, FDS's air is set beside the air the 1-D model let in
    let_in = fds.compare(mid, mean, 650.0)[0]
    assert let_in[:2] == ("air let in, kg/h", pytest.approx(mid["air_kg_s"] * 3600))
    # Held by a damper or by bricks, FDS's air is set beside the air the 1-D model's fire takes
    for held_back in (damped, bricked):
        row = fds.compare(held_back, mean, 650.0)[0]
        assert row[:2] == ("air drawn as held back, kg/h", pytest.approx(mid["air_kg_s"] * 3600))
    assert fds.read("hog", 0.5, tmp_path) == 0
    out = capsys.readouterr().out
    assert "hog: David Meaders's groundhog, 285,120 cells of 1.5x3x1.5 in" in out
    assert "averaged 5.0 to 10.0 s" in out
    assert "held at: settled at the rating, air ratio 1.2" in out
    assert "  heat to ware front" in out
    assert "pressure solver" not in out  # no .out beside the numbers: nothing to say
    # What the run's own log says of its pressure solver over the same stretch: steps that
    # stopped at the cap, and the worst velocity error left
    log = [" Max pressure iterations:            10"]
    for time, done, error in ((2.5, 10, "0.28E+00"), (6.0, 10, "0.15E-01"), (9.0, 3, "0.24E-01")):
        log += [
            f"       Step Size:  0.218E-01 s, Total Time:    {time:.5f} s",
            f"       Pressure Iterations: {done}",
            f"       Maximum Velocity Error:  {error} on Mesh 1 at (44,15,2)",
        ]
    (tmp_path / "hog" / "hog.out").write_text("\n".join(log) + "\n", encoding="ascii")
    assert fds.pressure(tmp_path / "hog" / "hog.out", 5.0) == (10, 2, 1, 0.024)
    assert fds.read("hog", 0.5, tmp_path) == 0
    said = "pressure solver (fft): 1 of 2 printed steps stopped at the cap of 10 iterations"
    assert f"{said}; worst velocity error 0.024 m/s" in capsys.readouterr().out
    assert fds.series("hog", ("air in", "T exits"), tmp_path) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 11
    assert out[1].split() == ["1", "3600.0", "1.0"]
    assert fds.main([]) == 2


def test_a_laid_kilns_fds_case_is_cut_from_its_bricks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fds = tool("fds")
    state = fds.write_case(FAST_FIRE, "ff", air_ratio=0.9, out=tmp_path)
    text = (tmp_path / "ff" / "ff.fds").read_text(encoding="ascii")
    lines = text.splitlines()
    # Cells that divide the brick: 87 in across (21 in beside each mouth), 73½ in front to
    # back and 76¼ in up in three meshes, and a column 30 in square round the chimney above
    assert state["cells"] == "1.5x1.5x1.25"
    assert state["cell_count"] == 58 * 49 * 61 + 20 * 20 * 98
    meshes = [line.split(",")[0:3] for line in lines if line.startswith("&MESH")]
    assert [",".join(m) for m in meshes] == [
        "&MESH IJK=58,16,61",
        "&MESH IJK=58,16,61",
        "&MESH IJK=58,17,61",
        "&MESH IJK=20,20,98",
    ]
    assert state["state"] == "settled at the rating, air ratio 0.9"
    assert state["air_kg_s"] * 3600 == pytest.approx(284, rel=0.01)
    assert state["inlets"] == "open"
    # The openings as cut beside the kiln's own: the two mouths, the exit flue, the flue, the
    # inlet flues through the floor; the space under the first shelves is a cell's worth low
    for cut, own, area in (
        ("inlets_sq_in", "kiln_inlets_sq_in", 337.5),
        ("exits_sq_in", "kiln_exits_sq_in", 67.5),
        ("flue_top_sq_in", "kiln_flue_sq_in", 81.0),
        ("inlet_flues_sq_in", "kiln_inlet_flues_sq_in", 121.5),
    ):
        assert (state[cut], state[own]) == pytest.approx((area, area))
    assert state["exit_channel_sq_in"] == pytest.approx(18 * 3.75)
    assert state["kiln_exit_channel_sq_in"] == pytest.approx(19 * 4.5)
    # Every brick but the arch's is a block; the arch is steps; the liners are four walls to
    # each of the 1-D model's pieces; one hole, the exit flue through the liner's front
    blocks = [line for line in lines if line.startswith("&OBST")]
    assert state["blocks"] == len(blocks) == 573
    assert sum(line.startswith("&HOLE") for line in lines) == 1
    assert sum("SURF_ID='WARE'" in line for line in blocks) == state["pieces"] == 6
    assert state["piece_in"] == pytest.approx([24.0, 12.0, 1.25])
    # The first brick, at the foundation's front left corner: only the face that looks into
    # the front firebox is a firebox's, and unless told that face finds its own temperature
    # (it takes and gives nothing), starting at the ware's
    assert state["fireboxes"] == "own"
    assert "&SURF ID='FIREBOX', ADIABATIC=T, TMP_FRONT_INITIAL=1285.0" in text
    assert blocks[0] == (
        "&OBST XB=-0.57150,-0.34290,0.00000,0.11430,0.00000,0.06350, "
        "SURF_ID6='SHELL','SHELL','SHELL','FIREBOX','SHELL','SHELL' /"
    )
    # The bag walls' upper rows are open in one place each (Fig. 5-35): at the left 27 to
    # 30 in back, on the grid, and nothing is cut there over the first shelf
    left_rows = [line for line in blocks if line.startswith("&OBST XB=-0.30480,-0.22860,")]
    along = [tuple(line.split("XB=")[1].split(",")[2:4]) for line in left_rows]
    assert sorted(along) == sorted(
        [("0.26670", "0.49530"), ("0.49530", "0.72390"), ("0.72390", "0.87630")]
        + 2 * [("0.26670", "0.49530"), ("0.49530", "0.68580"), ("0.76200", "0.87630")]
    )
    # The arch's columns run between the piers and the back wall, hot below and shell above
    arch = [line for line in blocks if ",0.11430,0.91440," in line and "SURF_ID=" in line]
    hot = sum("SURF_ID='HOT'" in line for line in arch)
    assert hot == sum("SURF_ID='SHELL'" in line for line in arch) >= 24
    # (the platform's bricks under the flue look up into it: they are not the liners)
    under = "'SHELL','STACK1' /"
    stack = [line for line in blocks if "STACK" in line and not line.endswith(under)]
    assert len(stack) == 4 * len(state["stack_faces_K"])
    # The wood gas off the ground under the two grates' 24 by 12 in; the rest of each
    # firebox's ground takes no heat
    flux = state["fuel_kg_s"] / 0.88 / (2 * 24 * 12 * 0.0254**2)
    assert f"MASS_FLUX(1)={flux:.6f}" in text
    assert "&SURF ID='GROUND', ADIABATIC=T" in text
    assert sum("SURF_ID='GROUND'" in line for line in lines) == 4

    def fired(found: list[str]) -> list[str]:
        return [line.split("=")[1][:17] for line in found if "SURF_ID='FIRE' /" in line]

    # Where a grate rests along its firebox. Unless told, where p.204 prints it, "as far
    # back in the firebox as possible" (the owner, 2026-12-09: follow the book): against the
    # closed end, the front firebox's at the left and the back one's at the right
    at_back = lines
    assert state["grate"] == "closed"
    assert fired(at_back) == ["-0.45720,0.15240,", "-0.15240,0.45720,"]
    # Or midway along its 40½ in, as Fig. 5-36 draws it: the two the same distance each
    # side of the kiln's middle
    midway = fds.write_case(FAST_FIRE, "mid", air_ratio=0.9, grate="centre", out=tmp_path)
    centred = (tmp_path / "mid" / "mid.fds").read_text(encoding="ascii").splitlines()
    assert midway["grate"] == "centre"
    assert fired(centred) == ["-0.22860,0.38100,", "-0.38100,0.22860,"]
    assert sum("SURF_ID='GROUND'" in line for line in centred) == 6
    # Or just inside each mouth's wall, a foot nearer the mouth
    by_mouth = fds.write_case(FAST_FIRE, "mouth", air_ratio=0.9, grate="mouth", out=tmp_path)
    moved = (tmp_path / "mouth" / "mouth.fds").read_text(encoding="ascii").splitlines()
    assert by_mouth["grate"] == "mouth"
    assert fired(moved) == fired(at_back)[::-1]
    assert sum("SURF_ID='GROUND'" in line for line in moved) == 6
    with pytest.raises(ValueError, match="grate 'middle'"):
        fds.write_case(FAST_FIRE, "bad", grate="middle", out=tmp_path)
    names = [line.split("'")[1] for line in lines if line.startswith("&DEVC")]
    for name in (
        "air in at the right mouth",
        "air in at the left mouth",
        # What leaves by a mouth: gas, the heat it carries, and radiation at six points
        "gas out at the right mouth",
        "heat out of the left mouth",
        "glow at the right mouth 1",
        "glow at the left mouth 6",
        "T firebox faces most",
        "firebox faces area",
        "gas up the left flue",
        "gas up the right flue",
        "gas under the first shelves",
        "gas out of the chamber",
        "T under the arch",
        "T under the shelves",
        "heat to ware front",
        "total heat to brick",
        "p chamber",
        # The brick's heat apart for the fireboxes and the chamber, and what closes a
        # firebox's own balance: what burns in it and the heat its gas takes up the flue
        "heat to firebox faces",
        "radiated to firebox faces",
        "heat to chamber faces",
        "radiated to chamber faces",
        "burned in the fireboxes",
        "heat up the left flue",
        "heat up the right flue",
        "T front firebox",
        "T back firebox",
    ):
        assert name in names
    assert len(names) == len(set(names))
    # A plane along each firebox's middle, for the gas's temperature and where it burns
    assert sum(line.startswith("&SLCF PBY=") and "HRRPUV" in line for line in lines) == 2
    assert "CONVERSION_FACTOR=-1." in next(line for line in lines if "the right mouth" in line)

    # Read back as a groundhog's is, with the fast-fire's own measurements listed
    def readings(found: list[str]) -> str:
        """A run's readings, every one the time itself: ten seconds of them."""
        head = [",".join(["s"] * (len(found) + 1)), ",".join(f'"{n}"' for n in ["Time", *found])]
        body = [",".join(str(float(t)) for _ in range(len(found) + 1)) for t in range(1, 11)]
        return "\n".join(head + body) + "\n"

    (tmp_path / "ff" / "ff_devc.csv").write_text(readings(names), encoding="ascii")
    burned = ["s,kW", '"Time","HRR"', *(f"{t}.0,270.0" for t in range(1, 11))]
    (tmp_path / "ff" / "ff_hrr.csv").write_text("\n".join(burned) + "\n", encoding="ascii")
    assert fds.read("ff", 0.5, tmp_path) == 0
    out = capsys.readouterr().out
    assert "ff: Olsen's fast-fire wood kiln, 212,562 cells of 1.5x1.5x1.25 in" in out
    assert "air drawn, nothing held back, kg/h" in out
    assert "  air in at the right mouth, kg/h" in out
    assert "  gas up the left flue, kg/h" in out
    assert "  T under the arch" in out
    assert "  heat to firebox faces" in out
    assert "  burned in the fireboxes" in out
    assert "  gas out at the left mouth, kg/h" in out
    assert "  heat out of the right mouth" in out
    # The radiometers' mean over each mouth's open 13½ by 12½ in, and the faces' mean
    glow = 7.5 * 13.5 * 12.5 * 0.0254**2
    assert f"  radiated out of the right mouth, kW {glow:10.1f}" in out
    assert f"  {'T firebox faces, mean':32s} {1.0:10.1f}" in out
    # A kiln has the measurements it has: the fast-fire has no one "air in"
    assert fds.series("ff", fds.SHOWN, tmp_path) == 0
    assert "air in" not in capsys.readouterr().out.splitlines()[0]
    # Each mouth half covered from its lintel down and a damper half shut: bricks in the
    # mouths' plane, a slab across the flue, and the 1-D model's state through the same
    part = fds.write_case(
        FAST_FIRE, "part", air_ratio=0.9, inlets="0.5", damper=0.5, fireboxes="held", out=tmp_path
    )
    covered = (tmp_path / "part" / "part.fds").read_text(encoding="ascii").splitlines()
    assert (part["inlets"], part["damper"], part["fireboxes"]) == ("0.5", 0.5, "held")
    assert part["inlets_sq_in"] == pytest.approx(337.5 / 2)
    assert part["mouth_open_sq_in"] == pytest.approx([13.5 * 6.25] * 2)
    assert part["flue_top_sq_in"] == pytest.approx(81 / 2)
    assert part["air_kg_s"] * 3600 == pytest.approx(222, rel=0.01)
    assert part["blocks"] == state["blocks"] + 3
    assert "&OBST XB=0.53340,0.57150,0.11430,0.45720,0.15875,0.31750, SURF_ID6='HOT'" in "".join(
        covered
    )
    assert sum("SURF_ID='STACK2' /" in line and line.startswith("&OBST") for line in covered) == 1
    # Held at the ware's temperature, as the first runs were: no surface of their own
    assert not any("FIREBOX" in line for line in covered)
    held_names = [line.split("'")[1] for line in covered if line.startswith("&DEVC")]
    assert "T firebox faces most" not in held_names
    (tmp_path / "part" / "part_devc.csv").write_text(readings(held_names), encoding="ascii")
    (tmp_path / "part" / "part_hrr.csv").write_text("\n".join(burned) + "\n", encoding="ascii")
    assert fds.read("part", 0.5, tmp_path) == 0
    assert "air drawn through what is open, kg/h" in capsys.readouterr().out
    # A point in the book's logged firing, the damper at a share the grid cannot cut and FDS
    # given less than the 1-D model's fuel. The slab is cut in whole cells (a third of the
    # flue's six, for a quarter asked) and the 1-D model's path is drawn through what is cut
    logged = fds.write_case(
        FAST_FIRE, "logged", at=900.0, logged=True, damper=0.25, fuel=0.84, out=tmp_path
    )
    assert logged["state"] == "1.6 h into the book's logged firing, the ware at 900 C"
    assert (logged["asked"], logged["damper"]) == ([1.0, 0.25], pytest.approx(1 / 3))
    assert logged["flue_top_sq_in"] == pytest.approx(27.0)
    assert logged["same_openings"] is False
    # What the fire takes, what its path draws through the mouths and the damper as cut at
    # that minute's gas temperatures, and what it would draw with everything open
    took, through, wide = (logged[k] * 3600 for k in ("air_kg_s", "cut_air_kg_s", "open_air_kg_s"))
    assert (took, wide) == pytest.approx((211, 330), rel=0.01)
    assert through == pytest.approx(180, rel=0.01)  # under what the fire takes: too shut
    whole = logged["fuel_kg_s"] / 0.88 / (2 * 24 * 12 * 0.0254**2)
    text = (tmp_path / "logged" / "logged.fds").read_text(encoding="ascii")
    assert f"MASS_FLUX(1)={0.84 * whole:.6f}" in text
    names = [line.split("'")[1] for line in text.splitlines() if line.startswith("&DEVC")]
    (tmp_path / "logged" / "logged_devc.csv").write_text(readings(names), encoding="ascii")
    (tmp_path / "logged" / "logged_hrr.csv").write_text("\n".join(burned) + "\n", encoding="ascii")
    mean = fds.averaged(tmp_path / "logged" / "logged_devc.csv", 0.5)[0]
    rows = {what: (ours, theirs) for what, ours, theirs in fds.compare(logged, mean, 270.0)}
    wet = 0.84 * logged["fuel_kg_s"] + logged["water_kg_s"]
    assert rows["air drawn through what is open, kg/h"] == pytest.approx(
        (through, (7.5 - wet) * 3600)
    )
    heat = logged["heat_W"] / 1000
    assert rows["the fuel's whole heat, kW"] == pytest.approx((heat, 0.84 * heat))
    assert fds.read("logged", 0.5, tmp_path) == 0
    out = capsys.readouterr().out
    assert "the 1-D fire takes 211 kg/h of air; its path draws" in out
    assert "FDS is given 0.84 of the 1-D model's fuel" in out
    # The design's own firing is the other one a point is cut from
    own = fds.one_d(load_kiln(FAST_FIRE), 0.9, 900.0)
    assert own["state"] == "2.5 h into the design's firing, the ware at 903 C"
    with pytest.raises(ValueError, match="firing=logged: a point in the logged firing wants at="):
        fds.write_case(FAST_FIRE, "nowhere", logged=True, out=tmp_path)
    with pytest.raises(ValueError, match="fuel 0: the share of the 1-D model's fuel"):
        fds.write_case(FAST_FIRE, "none", fuel=0.0, out=tmp_path)
    with pytest.raises(ValueError, match="no firing of a groundhog is printed"):
        fds.write_case(GROUNDHOG, "followed", at=500.0, logged=True, out=tmp_path)
    with pytest.raises(ValueError, match="only the fast-fire kiln's case takes a share of the"):
        fds.write_case(GROUNDHOG, "lean", fuel=0.8, out=tmp_path)
    # Cells too tall for the arch's ring leave it one cell, hot below
    coarse = fds.write_case(FAST_FIRE, "coarse", air_ratio=0.9, cells="1.5x1.5x5", out=tmp_path)
    assert coarse["cell_count"] < state["cell_count"] / 3
    # What is not taken for this kiln yet is refused
    with pytest.raises(ValueError, match="the fast-fire kiln's case has no 'held'"):
        fds.write_case(FAST_FIRE, "held", inlets="held", out=tmp_path)
    with pytest.raises(ValueError, match="not cut with firing=open so far"):
        fds.write_case(FAST_FIRE, "opened", open_up=True, out=tmp_path)
    with pytest.raises(ValueError, match="fireboxes 'cold'"):
        fds.write_case(FAST_FIRE, "cold", fireboxes="cold", out=tmp_path)
    with pytest.raises(ValueError, match="damper 0: the share of the flue left open"):
        fds.write_case(FAST_FIRE, "shut", damper=0.0, out=tmp_path)
    with pytest.raises(ValueError, match="no refined cells so far"):
        fds.write_case(FAST_FIRE, "fine", cells="1.5x1.5x1.25r", out=tmp_path)
    with pytest.raises(ValueError, match="don't divide"):
        fds.write_case(FAST_FIRE, "odd", cells="7", out=tmp_path)
    assert fds.within(0.5, 0.5, [(0, 0), (1, 0), (1, 1), (0, 1)])
    assert not fds.within(1.5, 0.5, [(0, 0), (1, 0), (1, 1), (0, 1)])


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

    bidai_d2 = scan_pack.extract_design2(ROOT / "examples" / "design2" / "bidai.yaml")
    bidai_findings = scan_pack.audit_design2(bidai_d2)
    assert any(f["kind"] == "not_modelled" for f in bidai_findings)

    kawaii_d2 = scan_pack.extract_design2(ROOT / "examples" / "design2" / "kawaii.yaml")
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
