"""Olsen's fast-fire kiln's report and sheet (``resolved.fast_fire_report``,
``resolved.fast_fire_drawing``): the bricks against the figures' counts, the firings against
the book's, and the views cut from the bricks."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import build123d as bd
import pytest

from kilndesigner.resolved import fast_fire
from kilndesigner.resolved.build import build_kiln
from kilndesigner.resolved.drawing import across, cut, extents
from kilndesigner.resolved.fast_fire import FastFireGeometry, FastFireKiln, FastFireSolid
from kilndesigner.resolved.fast_fire_drawing import draw, plan_level, section_y, side_plane
from kilndesigner.resolved.fast_fire_report import (
    FastFireReport,
    count_checks,
    draft_rules,
    hours,
    laying_rules,
    report,
    shape_rules,
)
from kilndesigner.resolved.laid import IN
from kilndesigner.resolved.model import read
from kilndesigner.resolved.solid import MM

ROOT = Path(__file__).resolve().parents[3]
DESIGN = ROOT / "examples" / "resolved" / "olsen-fast-fire.yaml"
LB = 0.45359237


def variant(log: int | None = None, **changes: Any) -> FastFireKiln:
    data = read(DESIGN)
    for path, new in changes.items():
        section, key = path.split("__")
        data[section][key] = {"value": new, "choice": "a test's value"}
    if log is not None:
        data["printed"]["log"] = data["printed"]["log"][:log]
    return FastFireKiln.model_validate(data)


@pytest.fixture(scope="module")
def kiln() -> FastFireKiln:
    return variant()


@pytest.fixture(scope="module")
def solid(kiln: FastFireKiln) -> FastFireSolid:
    return fast_fire.build(kiln)


@pytest.fixture(scope="module")
def result(kiln: FastFireKiln, solid: FastFireSolid) -> FastFireReport:
    return report(kiln, solid)


def test_the_bricks_are_counted_against_the_figures(kiln: FastFireKiln) -> None:
    checks = count_checks(kiln, fast_fire.bricks(kiln))
    assert [(c.name, c.printed, c.model, c.verdict) for c in checks] == [
        ("Firebricks in the firebox foundation", "90", "90", "agrees"),
        # Six courses of eighteen are 108: the print's 109 is one more than any laying gives
        ("Firebricks with a course more", "109", "108", "differs"),
        ("Bricks in the chimney's platform", "40", "40", "agrees"),
    ]
    assert "A course is 18 bricks" in checks[1].note
    assert "chosen so that this count comes out" in checks[2].note


def test_the_books_own_kiln_against_its_rules(kiln: FastFireKiln) -> None:
    g = FastFireGeometry.of(kiln)
    checks = {c.name: c for c in (*draft_rules(g), *shape_rules(g))}
    assert [(name, c.verdict) for name, c in checks.items()] == [
        ("Inlet flues against the exit flue", "differs"),
        ("Chimney's section against the exit flue", "agrees"),
        ("Grates over the chimney's section", "agrees"),
        ("Chimney's height by the book's rule", "note"),
        ("Arch's rise to the foot of span", "agrees"),
    ]
    # Two flues of 4½ by 13½ in against one of 9 by 7½: the book's own kiln, off its own rule
    flues = checks["Inlet flues against the exit flue"]
    assert flues.model == "121.5 sq in of inlet, 67.5 sq in of exit"
    assert flues.note.startswith("+80%.")
    assert "widens to 101.2 sq in for altitude" in flues.note
    assert checks["Chimney's section against the exit flue"].model == "81 sq in, 1.2 times the exit"
    # Two grates of 24 by 12 in over the 9 in flue
    assert checks["Grates over the chimney's section"].model == "7.11 to 1"
    assert "576 sq in" in checks["Grates over the chimney's section"].note
    height = checks["Chimney's height by the book's rule"]
    assert height.printed == "14 ft (Fig. 5-36)"
    assert height.model == "12.2 ft read one way, 14.2 ft the other, before the level run"
    assert checks["Arch's rise to the foot of span"].model == "1.486 in"
    # A chimney smaller than the flue that enters it is said: 49 sq in on a 52½ sq in flue
    small = draft_rules(FastFireGeometry.of(variant(chimney__inside="7 in", exit__width="7 in")))
    assert small[1].verdict == "differs"


def test_the_laying_is_checked_as_a_mason_would(kiln: FastFireKiln) -> None:
    bricks = fast_fire.bricks(kiln)
    assert [(c.name, c.model, c.verdict) for c in laying_rules(bricks)] == [
        ("No two bricks in one place", "none", "agrees"),
        ("No brick hanging", "none", "agrees"),
        ("Every joint broken", "none", "agrees"),
    ]
    # A brick laid twice is found, and named by its part and course
    twice = laying_rules([*bricks, bricks[0]])[0]
    assert (twice.model, twice.verdict) == ("1: firebox course 1", "differs")
    many = laying_rules([*bricks, *bricks[:5]])[0]
    assert many.model.startswith("5: firebox course 1, firebox course 1, firebox course 1 and")
    # With nothing to span the exit flue the bricks over it hang
    g = FastFireGeometry.of(kiln)
    over = g.floor + g.exit_height
    open_flue = [
        b
        for b in bricks
        if not (b.part == fast_fire.WALL and b.shape.name == "13½ in straight")
        or abs(b.low[2] - over) > 1e-6
    ]
    assert laying_rules(open_flue)[1].verdict == "differs"


def test_a_time_is_written_as_the_book_writes_one() -> None:
    assert hours(3.5 * 3600) == "3 h 30 min"
    assert hours(115 * 60) == "1 h 55 min"
    assert hours(2 * 3600) == "2 h"


@pytest.mark.slow
@pytest.mark.geometry
def test_the_report_sets_the_kiln_beside_the_books_firings(result: FastFireReport) -> None:
    checks = {c.name: c for c in result.checks}
    assert [(name, c.verdict) for name, c in checks.items()] == [
        ("Firebricks in the firebox foundation", "agrees"),
        ("Firebricks with a course more", "differs"),
        ("Bricks in the chimney's platform", "agrees"),
        ("The setting's space", "agrees"),
        ("Cone 10 in 3 h 30 min on a quarter of a cord", "agrees"),
        ("Fastest firing of the design", "agrees"),
        ("Keeps to the logged firing", "agrees"),
        ("The log's damper", "note"),
    ]
    assert checks["The setting's space"].model == "13.9 cu ft"
    assert "the chamber itself is 28.2 cu ft" in checks["The setting's space"].note
    # p.139's 3½ hours on a quarter cord: the pace kept, on well under the lightest quarter
    paced = result.paced
    assert paced.reached
    assert paced.time_to_target == pytest.approx(3.52 * 3600, rel=0.01)
    water = 1 / (1 - 0.12)
    assert paced.fuel_burned * water / LB == pytest.approx(190, rel=0.03)
    assert (
        "on 190 lb of wood as stoked"
        in checks["Cone 10 in 3 h 30 min on a quarter of a cord"].model
    )
    # Flat out it beats the fastest firing the book records, as an upper bound should
    fastest = checks["Fastest firing of the design"]
    assert fastest.printed == "1 h 55 min to cone 10 flat, at 6000 ft"
    assert fastest.model == "flat out with its load: 1.48 h, at sea level"
    assert "it takes 0.77 of that time" in fastest.note
    # The logged firing is within the kiln: every reading kept, on a part of the air
    kept = checks["Keeps to the logged firing"]
    assert kept.printed == "17 readings, 190 °C at 5 min to 1285 °C at 4 h 5 min"
    assert kept.model.startswith("every reading after the first within 0 °C, on 27% to 64%")
    assert result.logged is not None
    assert result.logged.followed
    assert len(result.readings) == 17
    first, last = result.readings[0], result.readings[-1]
    assert first.stoke.share == pytest.approx(1.0)  # five minutes in it is still behind
    assert first.open == 1.0
    assert first.logged - first.stoke.chamber == pytest.approx(15, abs=5)
    assert last.stoke.chamber == pytest.approx(last.logged, abs=1.0)
    # The damper a quarter open at the start is near what the model's fire wants; later the
    # log's is wider than the model needs
    early = [r.open for r in result.readings[1:4]]
    assert min(early) == pytest.approx(0.20, abs=0.02)
    assert max(early) == pytest.approx(0.30, abs=0.02)
    late = [r.open for r in result.readings if r.time >= 200 * 60]
    assert max(late) < 0.35
    damper = checks["The log's damper"]
    assert damper.printed == "¾ closed from 0 min; ½ open from 80 min; ¾ open from 200 min"
    assert "¾ closed (0.25 open): 0.20 to 0.44; ½ open (0.5 open): 0.16 to 0.51" in damper.model

    rules = {c.name: c for c in result.rules}
    assert [name for name, c in rules.items() if c.verdict == "differs"] == [
        "Inlet flues against the exit flue",
        "Rate of draft",
        "Brick limit, walls and arch",
        "Brick limit, door",
    ]
    assert rules["Holds its rated temperature"].verdict == "agrees"
    assert "keeps 70.8 kW" in rules["Holds its rated temperature"].model
    # Olsen's 4 to 5 ft a second (p.79): wide open the model's gas goes its 27 ft at more
    # than twice that, so a kiln at the book's rate takes two fifths of the air
    assert rules["Rate of draft"].model == (
        "11.3 ft a second over 27 ft of path, nothing held back"
    )
    assert "takes about 40% of that air" in rules["Rate of draft"].note
    assert rules["Reaches cone 10"].verdict == "agrees"
    assert rules["Follows the design's firing"].verdict == "agrees"
    # The book's own brick, fired over its maker's rating: said, not passed
    limit = rules["Brick limit, walls and arch"]
    assert limit.model == "ifb-k23 to 2300 °F"
    assert "2300 IFB WALLS AND ARCH" in limit.note
    assert rules["Brick limit, firebox"].verdict == "agrees"
    assert "2300 IFB" not in rules["Brick limit, firebox"].note


@pytest.mark.slow
@pytest.mark.geometry
def test_the_report_carries_the_bill_and_the_log(result: FastFireReport) -> None:
    assert [(line.material, line.shape, line.bricks) for line in result.bill][:3] == [
        ("firebrick-medium-duty-smithfield", "9 in straight", 146),
        ("ifb-k23", "13½ in straight", 1),
        ("ifb-k23", "9 in 2 in brick", 7),
    ]
    assert dict(result.counts) == {
        "the firebox foundation": 90,
        "the chimney's platform": 40,
        "the bag walls": 16,
        "the chamber's walls": 249,
        "the door": 33,
        "the skewbacks": 14,
        "the arch": 60,
    }
    brick, shelves, liners = (w / LB for w in result.weights)
    assert brick == pytest.approx(1759, rel=0.01)
    assert shelves == pytest.approx(244, rel=0.01)
    assert liners == pytest.approx(307, rel=0.01)
    text = result.markdown()
    for heading in (
        "## Checked against what the source prints",
        "## Checked against published rules, its laying and its own rating",
        "## The bricks, as laid",
        "## Heat lost with the chamber held at 2345 °F",
        "## The fire at 2345 °F",
        "## The gas's path at 2345 °F",
        "## The mouths and the damper, at 2345 °F",
        "## The book's logged firing, followed",
        "## Fired from cold",
        "## Chosen, not from a source",
    ):
        assert heading in text
    assert "| ifb-k23 | 9 in straight | 256 | 84 | 298 |" in text
    assert "| 5 | 190 | 175 |" in text
    assert "| all | ¾ closed |" in text
    assert "| 245 | 1285 | 1285 |" in text
    assert "| ¾ open |" in text
    assert "- **Time in the chamber:**" in text
    assert "with 262 lb of ware and shelves" in text
    assert "- Along the logged firing wherever it can keep to it" in text
    assert "lb as stoked over the 4 h 5 min" in text
    assert text.count("- `") == 28
    assert "- **The frame:** 13 lengths of L2x2x3/16 angle, 44 ft and 108 lb in all" in text
    # The firer's two holds: sixteen rows, the wide-open kiln first. A cover on the mouths
    # costs almost no air; the damper does; the mouths' glow at its most is over what the
    # fire leaves unless they are half covered
    assert len(result.holds) == 16
    assert (result.holds[0].mouths, result.holds[0].damper) == (1.0, 1.0)
    assert result.holds[0].path.air == pytest.approx(result.path.air)
    assert "| 1 | 1 | 284 |" in text
    assert "| 0.25 | 1 | 280 |" in text
    assert "| 1 | 0.5 | 222 |" in text
    assert "The two mouths together are 5 times the exit flue" in text
    assert "only with the mouths 0.5 open or less" in text
    wide = replace(result, holds=tuple(h for h in result.holds if h.mouths == 1))
    assert "no cover tried here brings that most under" in wide.markdown()
    assert "## The mouths and the damper" not in replace(result, holds=()).markdown()
    data = result.to_dict()
    assert len(data["by_mouths_and_damper"]) == 16
    assert data["by_mouths_and_damper"][5]["mouths_open_share"] == 0.75
    assert data["name"] == "Olsen's fast-fire wood kiln"
    assert data["bricks_by_part"]["the door"] == 33
    assert len(data["logged_readings"]) == 17
    assert data["logged_readings"][0]["damper_open_share"] == 1.0
    assert data["firing_logged"]["reached"]
    assert data["geometry"]["chimney_area_m2"] == pytest.approx(81 * IN**2)
    assert len(data["path"]["legs"]) == len(result.path.legs)
    assert len(data["choices"]) == 28


@pytest.mark.slow
@pytest.mark.geometry
def test_a_kiln_given_no_time_says_what_it_does_not_reach(solid: FastFireSolid) -> None:
    # Six minutes, and a log of three readings: no firing reaches the cone, and the log's
    # later damper settings have no reading to set against
    short = report(variant(log=3), solid, limit_hours=0.1)
    checks = {c.name: c for c in short.checks}
    for name in (
        "Cone 10 in 3 h 30 min on a quarter of a cord",
        "Fastest firing of the design",
        "Keeps to the logged firing",
    ):
        assert checks[name].verdict == "differs"
    assert checks["Fastest firing of the design"].model == "does not reach it"
    assert checks["Cone 10 in 3 h 30 min on a quarter of a cord"].model == "does not reach it"
    assert checks["The log's damper"].model.count("open):") == 1
    rules = {c.name: c for c in short.rules}
    assert rules["Follows the design's firing"].model == "does not reach it"
    assert rules["Reaches cone 10"].verdict == "differs"
    text = short.markdown()
    assert "- The model does not reach the log's last reading." in text
    assert "does not reach 2345 °F in 0 h." in text


@pytest.mark.geometry
def test_the_sheets_dimensions_are_the_solids(solid: FastFireSolid) -> None:
    g = solid.geometry
    # The frame's angle stands 3/16 in off the brick and its rails' legs 2 in more
    t, leg = 0.1875, 2.0
    # Across the kiln through the first shelf: the side rails outside the walls, the ground
    # to the frame's top (over the arch's, at 62½ in)
    x0, x1, z0, z1 = extents(cut(solid, across(section_y(g))))
    assert (x0, x1) == pytest.approx((-22.5 - t - leg, 22.5 + t + leg))
    assert (z0, z1) == pytest.approx((0.0, 63.5))
    assert (g.crown + g.wide) / IN == pytest.approx(62.46, abs=0.01)
    assert section_y(g) / IN == pytest.approx(16.0)
    # Front to back: the front top rail to the platform's back, the ground to the chimney's top
    y0, y1, z0, z1 = extents(cut(solid, side_plane()))
    assert (y0, y1) == pytest.approx((-t - leg, 58.5))
    assert (z0, z1) == pytest.approx((0.0, 180.5))
    # The foundation's courses: 45 in by 40½ and the 18 in platform behind, with the four
    # uprights wrapping its corners
    for course in (1, 2):
        level = (course - 0.5) * g.thick
        x0, x1, y0, y1 = extents(cut(solid, bd.Plane.XY.offset(level * MM)))
        assert (x0, x1, y0, y1) == pytest.approx((-22.5 - t, 22.5 + t, -t, 58.5))
    # Just over the floor: the walls, the uprights and the liner behind them
    assert (plan_level(g) - g.floor) / IN == pytest.approx(3.75)
    x0, x1, y0, y1 = extents(cut(solid, bd.Plane.XY.offset(plan_level(g) * MM)))
    assert (x0, x1) == pytest.approx((-22.5 - t, 22.5 + t))
    assert (y0, y1) == pytest.approx((-t, 40.5 + g.chimney_outside / IN))


@pytest.mark.geometry
def test_the_sheet_is_the_kiln_as_its_bricks(kiln: FastFireKiln, solid: FastFireSolid) -> None:
    fig = draw(kiln, solid)
    words = " | ".join(t.get_text() for ax in fig.axes for t in ax.texts)
    titles = [ax.get_title(loc="left") for ax in fig.axes]
    assert titles[:6] == [
        "VIEW: from the front and the right, the arch and the door off",
        "SECTION A–A: across the kiln through the first shelf, looking back",
        "SECTION B–B: front to back, ½ in right of the centre line",
        "PLAN C–C: the firebox foundation, course 1",
        "PLAN D–D: the firebox foundation, course 2",
        "PLAN E–E: 3¾ in above the floor, through the exit flue",
    ]
    assert words.count("45 in (1143) over the walls") == 2
    assert "45 in (1143): 5 bricks" in words
    assert "40½ in (1029): 4.5 bricks" in words
    assert "40½ in (1029) over the walls" in words
    assert words.count("36 in (914) inside") == 2
    assert words.count("31½ in (800) inside") == 2
    assert words.count("13½ in firebox") == 4
    assert "12½ in firebox" in words
    assert "40 in (1016) walls" in words
    assert "27 in (686) door" in words
    assert "49½ in (1257) door" in words
    assert "63½ in (1613) back wall and piers" in words
    assert words.count("18 in platform") == 2
    assert "24 in shelf" in words
    assert words.count("6 in") >= 2  # between a side wall and the bag wall, twice
    assert "5½ in" in words  # before the first shelf
    assert "9 in flue" in words
    assert "it goes on to\n180½ in (4585) over the ground" in words
    assert "course 1 and every odd course: 18 bricks, as Fig. 5-37 draws them" in words
    assert "course 2 and every even course: 19 bricks" in words
    assert "exit flue 9 in × 7½ in" in words
    assert "inlet flue 4½ in × 13½ in" in words
    assert "door.courses = 11" in " ".join(words.split())
    # The view takes the arch and the door off a copy: the kiln's own solid is whole
    assert len(solid.compound.children) == 593
    legend = fig.axes[6].get_legend()
    assert legend is not None
    assert legend.get_title().get_text() == "LEGEND: Olsen's fast-fire wood kiln"
    assert [t.get_text() for t in legend.get_texts()][:10] == [
        "firebox foundation: firebrick-medium-duty-smithfield",
        "chimney's platform: firebrick-medium-duty-smithfield",
        "floor: shelves and pieces of shelf: mullite kiln shelf",
        "walls, front piers and back wall: ifb-k23",
        "skewbacks: a featheredge and a 2 in brick: ifb-k23",
        "arch: ifb-k23",
        "door, bricked up on edge: ifb-k23",
        "bag walls, on edge: firebrick-medium-duty-smithfield",
        "shelves, on the bag walls: mullite kiln shelf",
        "chimney: flue liners: firebrick-medium-duty-smithfield",
    ]


@pytest.mark.slow
@pytest.mark.geometry
def test_building_the_kiln_writes_its_files(tmp_path: Path) -> None:
    built, written = build_kiln(DESIGN, tmp_path / "out")
    assert built.kiln.name == "Olsen's fast-fire wood kiln"
    assert sorted(p.name for p in written) == [
        "drawing.pdf",
        "drawing.png",
        "drawing.svg",
        "heat.png",
        "kiln.step",
        "report.json",
        "report.md",
    ]
    assert all(p.stat().st_size > 1000 for p in written)
    assert (tmp_path / "out" / "kiln.step").stat().st_size > 100_000


@pytest.mark.slow
@pytest.mark.geometry
def test_anderson_report_and_empty_printed_branch(solid: FastFireSolid) -> None:
    from pathlib import Path

    from kilndesigner.resolved.fast_fire_report import firing_checks
    from kilndesigner.resolved.model import Value, read

    design = Path(__file__).parents[3] / "examples" / "resolved" / "fast-fire-anderson.yaml"
    anderson = fast_fire.FastFireKiln.model_validate(read(design))
    anderson_solid = fast_fire.build(anderson)
    res = report(anderson, anderson_solid)
    checks = {c.name: c for c in res.checks}
    assert checks["The setting's space"].verdict == "agrees"
    assert "The log's damper" not in checks
    assert res.logged is not None
    assert res.logged.reached
    assert len(res.readings) == 7
    assert "without damper positions" in res.markdown()
    assert res.to_dict()["firing_logged"] is not None

    with_fastest = anderson.model_copy(
        update={
            "printed": anderson.printed.model_copy(
                update={"fastest": Value(value="2 h", choice="test")}
            )
        }
    )
    elev_checks = firing_checks(with_fastest, res.firing, res.paced, res.logged, res.readings)
    fastest_check = next(c for c in elev_checks if c.name == "Fastest firing of the design")
    assert "at 8600 ft" in fastest_check.model

    bare = fast_fire.FastFireKiln.model_validate(read(DESIGN)).model_copy(
        update={"printed": fast_fire.FfPrinted()}
    )
    bare_res = report(bare, solid, limit_hours=0.1)
    assert bare_res.logged is None
    assert bare_res.readings == ()
    assert [c.name for c in bare_res.checks] == ["The setting's space"]
    assert "## The book's logged firing" not in bare_res.markdown()
    assert bare_res.to_dict()["firing_logged"] is None
