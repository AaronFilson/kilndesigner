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


def tool(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"modeling_tool_{name}", TOOLS / f"{name}.py")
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
    refused = sweep.fire((str(KAHLER), {"arch.rise": "0 in"}))
    assert refused["variant"] == "arch.rise=0 in"
    assert "rises more than nothing" in refused["refused"]
