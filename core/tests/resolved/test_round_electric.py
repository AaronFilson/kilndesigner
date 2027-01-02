"""The resolved round electric kiln: Skutt's KM-1227-3 against its maker's figures.

The geometry numbers are docs/research/electric-kiln-survey.md's (its table "Derived: sides, brick
thickness and inside diameter"); the electrical ones are the Skutt manual's table, p.46.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import build123d as bd
import pytest
import yaml
from matplotlib.patches import Circle
from pydantic import ValidationError

from kilndesigner import library
from kilndesigner.resolved import elements, heat
from kilndesigner.resolved.build import build_kiln
from kilndesigner.resolved.drawing import cut, draw, extents, inches, label, project
from kilndesigner.resolved.model import RoundElectricKiln, Value, load
from kilndesigner.resolved.report import heat_chart, report
from kilndesigner.resolved.round_electric import MM, Geometry, KilnSolid, build

DESIGN = Path(__file__).parents[3] / "examples" / "resolved" / "skutt-km-1227-3.yaml"
IN = 0.0254


def variant(**changes: Any) -> RoundElectricKiln:
    """The KM-1227-3 with values changed: 'chamber.depth' to a new value, a section to None."""
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    for path, new in changes.items():
        *sections, last = path.split("__")
        node = data
        for section in sections:
            node = node[section]
        if new is None:
            del node[last]
        elif sections:
            node[last] = {"value": new, "choice": "a test's value"}
        else:
            node[last] = new
    return RoundElectricKiln.model_validate(data)


@pytest.fixture(scope="module")
def kiln() -> RoundElectricKiln:
    return load(DESIGN)


@pytest.fixture(scope="module")
def solid(kiln: RoundElectricKiln) -> KilnSolid:
    return build(kiln)


# The model


def test_every_value_is_from_a_source_or_a_labelled_choice(kiln: RoundElectricKiln) -> None:
    values = kiln.values()
    assert len(values) == 36
    assert all((v.source is None) != (v.choice is None) for _, v in values)
    chosen = [path for path, _ in kiln.choices()]
    assert "chamber.material" in chosen
    assert "chamber.depth" not in chosen


def test_a_value_needs_exactly_one_basis() -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        Value(value="3 in")
    with pytest.raises(ValidationError, match="exactly one"):
        Value(value="3 in", source="a", choice="b")


def test_a_source_must_be_in_the_file() -> None:
    data = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["chamber"]["depth"]["source"] = "nowhere"
    with pytest.raises(ValidationError, match="'nowhere' is not in the file's sources"):
        RoundElectricKiln.model_validate(data)


def test_a_count_is_a_whole_number() -> None:
    assert Value(value=12, choice="x").count() == 12
    for bad in (12.5, "12"):
        with pytest.raises(ValueError, match="not a whole number"):
            Value(value=bad, choice="x").count()


# The geometry


def test_the_ring_matches_the_survey(kiln: RoundElectricKiln) -> None:
    g = Geometry.of(kiln)
    assert g.across_flats(g.inner_apothem) / IN == pytest.approx(27.59, abs=0.005)
    assert g.across_corners(g.inner_apothem) / IN == pytest.approx(28.56, abs=0.005)
    assert g.opening / IN == pytest.approx(28.07, abs=0.01)
    assert g.courses == 6
    assert g.wall_bricks == 72
    assert g.height / IN == pytest.approx(33.0)
    assert [z / IN for z in g.peep_levels] == pytest.approx([2.25 + 4.5 * k for k in range(6)])
    assert g.peep_courses == (0, 1, 2, 3, 4, 5)
    # Skutt's "elements every 2.25 in" (catalog p.3): two rounds of groove in each course
    assert g.groove_spacing / IN == pytest.approx(2.25)
    assert [z / IN for z in g.groove_levels] == pytest.approx([1.125 + 2.25 * k for k in range(12)])
    # AWG 11 is 2.305 mm; the coil 6 of those across; the groove 1.25 coils (Olsen p.247)
    assert g.groove * 1000 == pytest.approx(1.25 * 6 * 2.305)
    three = Geometry.of(variant(peepholes__count=3))
    assert three.peep_courses == (1, 3, 5)
    one = Geometry.of(variant(grooves__per_course=1, peepholes__count=0))
    assert [z / IN for z in one.groove_levels] == pytest.approx([2.25 + 4.5 * k for k in range(6)])


def test_the_grooves_make_up_the_makers_volume(kiln: RoundElectricKiln) -> None:
    """The owner's question, 2026-12-02. Two rounds of groove a course add 0.29 cu ft to the
    polygon's 9.56: 9.85 against the maker's 9.9. The groove's size follows a chosen wire."""
    g = Geometry.of(kiln)
    cubic_foot = 0.3048**3
    assert g.chamber_volume / cubic_foot == pytest.approx(9.56, abs=0.005)
    assert g.groove_volume / cubic_foot == pytest.approx(0.29, abs=0.005)
    assert (g.chamber_volume + g.groove_volume) / cubic_foot == pytest.approx(9.85, abs=0.005)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"chamber__depth": "28 in"}, "whole number of courses"),
        ({"chamber__sides": 2}, "at least three sides"),
        ({"peepholes__count": 4}, "don't divide"),
        ({"chamber__wall": "20 in"}, "no chamber is left"),
        ({"peepholes__diameter": "5 in"}, "peephole must fit within one course"),
        ({"grooves__per_course": 0}, "at least one element groove"),
        ({"grooves__per_course": 8}, "wider than their spacing"),
        ({"chamber__wall": "0.5 in"}, "as deep as the wall"),
        ({"peepholes__height_in_course": "1.2 in"}, "runs into an element groove"),
    ],
)
def test_geometry_that_can_not_be_built_is_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Geometry.of(variant(**change))


def test_a_kiln_with_no_peepholes() -> None:
    assert Geometry.of(variant(peepholes__count=0)).peep_levels == ()


# The solid


@pytest.mark.geometry
def test_the_solid_is_the_kiln_brick_by_brick(solid: KilnSolid) -> None:
    g = solid.geometry
    assert len(solid.parts) == 74
    assert solid.count("wall-brick") == 66
    assert solid.count("peep-brick") == 6
    assert solid.count("floor") == solid.count("lid") == 1
    shell = g.plan_area(g.outer_apothem) * g.height - g.chamber_volume
    bores = g.peep_count * math.pi * (g.peep_diameter / 2) ** 2 * g.wall
    assert solid.volume() == pytest.approx(shell - bores - g.groove_volume, rel=1e-6)
    # One plain brick: its mitred block less its length of groove
    block = 0.5 * (g.face + 2 * g.inner_apothem * math.tan(g.half_angle)) * g.wall * g.course
    plain = next(p for p in solid.parts if p.kind == "wall-brick")
    assert plain.solid.volume / MM**3 == pytest.approx(
        block - g.groove_volume / g.wall_bricks, rel=1e-9
    )
    assert solid.volume("lid") == pytest.approx(g.plan_area(g.outer_apothem) * g.lid, rel=1e-9)
    size = solid.compound.bounding_box().size
    assert pytest.approx(g.height) == size.Z / MM
    assert pytest.approx(g.across_flats(g.outer_apothem)) == size.Y / MM


@pytest.mark.geometry
def test_no_two_parts_overlap(solid: KilnSolid) -> None:
    """Bricks only touch: the parts' volumes add up to their union's."""
    course = [p.solid for p in solid.parts if p.name.startswith("course 2,")]
    union = course[0]
    for brick in course[1:]:
        union = union + brick
    assert union.volume == pytest.approx(sum(b.volume for b in course), rel=1e-9)


# The drawings


@pytest.mark.geometry
def test_the_section_is_cut_from_the_solid_and_its_dimensions_match(solid: KilnSolid) -> None:
    g = solid.geometry
    cuts = cut(solid, bd.Plane.YZ)
    left, right, bottom, top = extents(cuts)
    assert left == pytest.approx(-inches(g.outer_apothem))
    assert right == pytest.approx(inches(g.outer_apothem))
    assert bottom == pytest.approx(-inches(g.floor))
    assert top == pytest.approx(inches(g.depth + g.lid))
    # Twelve bricks are cut (six a side); a brick cut through its peephole falls in two
    assert [len(c.loops) for c in cuts if c.kind == "peep-brick"] == [2] * 6
    assert sum(1 for c in cuts if c.kind == "wall-brick") == 6
    # Each back brick's cut face shows its groove: a notch to the groove's depth, at its level
    for course, brick in enumerate(c for c in cuts if c.kind == "wall-brick"):
        (loop,) = brick.loops
        bottom_of_groove = [
            y for x, y in loop if x == pytest.approx(inches(g.inner_apothem + g.groove))
        ]
        half = inches(g.groove) / 2
        levels = [inches(z) for z in g.groove_levels[2 * course : 2 * course + 2]]
        assert sorted(bottom_of_groove) == pytest.approx(
            [edge for middle in levels for edge in (middle - half, middle + half)]
        )
    # The clear inside, measured on the cut faces themselves
    inner = [
        x
        for c in cuts
        if c.kind != "floor" and c.kind != "lid"
        for loop in c.loops
        for x, _ in loop
    ]
    assert min(abs(x) for x in inner) == pytest.approx(inches(g.inner_apothem))


@pytest.mark.geometry
def test_the_plan_is_cut_through_a_peephole(solid: KilnSolid) -> None:
    g = solid.geometry
    cuts = cut(solid, bd.Plane.XY.offset(g.peep_levels[1] * MM))
    assert len(cuts) == g.sides
    left, right, front, back = extents(cuts)
    assert right - left == pytest.approx(inches(g.across_flats(g.outer_apothem)))
    assert back - front == pytest.approx(inches(g.across_flats(g.outer_apothem)))
    assert [len(c.loops) for c in cuts if c.kind == "peep-brick"] == [2]


@pytest.mark.geometry
def test_the_elevation_shows_the_peepholes(solid: KilnSolid) -> None:
    g = solid.geometry
    lines = project(solid, (0.0, 1.0, 0.0))
    curved = [line for line in lines if len(line) > 2]
    assert len(curved) >= g.peep_count
    heights = sorted({round(sum(y for _, y in line) / len(line), 1) for line in curved})
    assert heights == pytest.approx([inches(z) for z in g.peep_levels], abs=0.15)
    # Square on to the front flat, the outline is as wide as the kiln is across its flats: the
    # elevation's own dimension, held to the projection
    xs = [x for line in lines for x, _ in line]
    assert max(xs) - min(xs) == pytest.approx(inches(2 * g.outer_apothem), abs=0.01)


@pytest.mark.geometry
def test_the_sheet_carries_its_dimensions_and_its_choices(
    kiln: RoundElectricKiln, solid: KilnSolid
) -> None:
    fig = draw(kiln, solid)
    words = " | ".join(t.get_text() for ax in fig.axes for t in ax.texts)
    assert "27 in (686) inside" in words
    assert "33 in (838) body" in words
    assert "4½ in (114) course" in words
    assert "27.6 in (701) inside, across flats" in words
    assert "peephole ⌀1 in, 2¼ in up" in words
    assert "24¾ in up" in words
    assert "element coil ⌀0.54 in in a" in words
    assert "every 2¼ in up the wall" in words
    assert "9.85 with its element grooves" in words
    # A coil in every groove the section cuts, each inside its groove
    section = fig.axes[1]
    coils = [p for p in section.patches if isinstance(p, Circle)]
    assert len(coils) == 2 * 2 * solid.geometry.courses
    g = solid.geometry
    for patch in coils:
        y, z = patch.center
        assert abs(y) == pytest.approx(inches(g.inner_apothem + g.groove / 2))
        assert patch.radius * 2 < inches(g.groove)
        assert any(z == pytest.approx(inches(level)) for level in g.groove_levels)
    assert words.count("33.6 in (853) outside, across flats") == 2  # the plan's and the elevation's
    assert "chamber.material = ifb-k23" in words
    assert label(0.0762) == "3 in (76)"


@pytest.mark.geometry
def test_the_sheet_of_a_kiln_with_no_peepholes() -> None:
    plain = variant(peepholes__count=0)
    fig = draw(plain, build(plain))
    assert "13½ in above the floor" in fig.axes[0].get_title(loc="left")


@pytest.mark.geometry
def test_the_back_coil_of_an_odd_sided_kiln_sits_in_its_corner() -> None:
    odd = variant(chamber__sides=11, elements__wire_gauge=13)
    g = Geometry.of(odd)
    fig = draw(odd, build(odd))
    centres = sorted({round(p.center[0], 6) for p in fig.axes[1].patches if isinstance(p, Circle)})
    middle = inches(g.inner_apothem + g.groove / 2)
    assert centres == pytest.approx([-middle, middle / math.cos(g.half_angle)])


# The heat


def test_the_three_regions_fill_the_shell_exactly(kiln: RoundElectricKiln) -> None:
    g = Geometry.of(kiln)
    total = 0.0
    for region in heat.regions(kiln):
        steps = 2000
        dx = region.thickness / steps
        total += sum(region.area((i + 0.5) * dx) for i in range(steps)) * dx
    shell = g.plan_area(g.outer_apothem) * g.height - g.chamber_volume
    assert total == pytest.approx(shell, rel=1e-6)


def test_the_steady_loss_at_the_rating_is_within_the_elements_power(
    kiln: RoundElectricKiln,
) -> None:
    rating = kiln.rating.temperature.kelvin()
    loss = heat.steady_loss(kiln, rating)
    assert set(loss.parts) == {"wall", "lid", "floor"}
    assert loss.total == pytest.approx(sum(r.heat_flow for r in loss.parts.values()))
    assert 0.5 * 11520 < loss.total < 11520
    assert heat.steady_loss(kiln, rating - 300).total < loss.total
    # A hand check of the wall by the mean area and a mean k of K-23 between its faces
    wall = loss.parts["wall"]
    region = heat.regions(kiln)[0]
    k_mean = region.material.k.integral(wall.surface, wall.hot_face) / (
        wall.hot_face - wall.surface
    )
    a_mean = 0.5 * (region.area(0.0) + region.area(region.thickness))
    by_hand = k_mean * a_mean * (wall.hot_face - wall.surface) / region.thickness
    assert wall.heat_flow == pytest.approx(by_hand, rel=0.03)


@pytest.mark.slow
def test_the_firing_keeps_its_energy_balance_and_reaches_the_rating(
    kiln: RoundElectricKiln,
) -> None:
    firing = heat.fire_at_full_power(kiln, loaded=False)
    assert firing.reached
    assert firing.load_mass == 0.0
    assert firing.time_to_target is not None
    assert 1.0 < firing.time_to_target / 3600 < 4.0
    assert firing.final_rate > 60
    for point in firing.points[1:]:
        assert point.load == 0.0
        assert point.stored + point.lost == pytest.approx(firing.power, rel=1e-6)
    temps = [p.chamber for p in firing.points]
    assert temps == sorted(temps)


@pytest.mark.slow
def test_the_load_takes_its_heat_and_slows_the_climb(kiln: RoundElectricKiln) -> None:
    held = heat.charge(kiln)
    assert held.mass == pytest.approx(255 * 0.45359237)
    firing = heat.fire_at_full_power(kiln)
    empty = heat.fire_at_full_power(kiln, loaded=False)
    assert firing.reached
    assert firing.load_mass == held.mass
    assert firing.time_to_target is not None
    assert empty.time_to_target is not None
    assert firing.time_to_target > 2 * empty.time_to_target
    assert firing.final_rate < empty.final_rate
    # Every minute the elements' power goes to the brick, the room and the load, and nowhere else
    for point in firing.points[1:]:
        assert point.stored + point.lost + point.load == pytest.approx(firing.power, rel=1e-6)
    # All the load took is its own heat between the room and the end, by its enthalpy
    start, end = firing.points[0].chamber, firing.points[-1].chamber
    took = sum(p.load for p in firing.points) * heat.STEP_SECONDS
    assert took == pytest.approx(held.taken(start, end), rel=1e-9)
    # A hand check of that heat: VDI's fireclay runs 956 to 1054 J/(kg·K) over the firing
    assert 950 * held.mass * (end - start) < took < 1060 * held.mass * (end - start)


def test_a_load_needs_a_sourced_specific_heat() -> None:
    unsourced = next(m.id for m in library.materials().values() if m.specific_heat is None)
    with pytest.raises(ValueError, match="to stand for the load"):
        heat.charge(variant(load__material=unsourced))


@pytest.mark.slow
def test_elements_too_small_never_reach_the_rating() -> None:
    weak = variant(elements__power="4000 W")
    firing = heat.fire_at_full_power(weak, loaded=False, limit_hours=30.0)
    assert not firing.reached
    assert firing.time_to_target is None
    assert firing.points[-1].lost == pytest.approx(4000, rel=0.03)


def test_a_target_met_in_one_step_has_no_rate() -> None:
    firing = heat.fire_at_full_power(variant(rating__temperature="75 degF"), loaded=False)
    assert len(firing.points) == 2
    assert firing.final_rate == 0.0


def test_a_brick_with_no_sourced_specific_heat_can_not_be_fired() -> None:
    unsourced = next(m.id for m in library.materials().values() if m.specific_heat is None)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        heat.fire_at_full_power(variant(lid__material=unsourced))


# The report


@pytest.mark.slow
@pytest.mark.geometry
def test_the_report_checks_the_model_against_the_makers_figures(
    kiln: RoundElectricKiln, solid: KilnSolid
) -> None:
    result = report(kiln, solid)
    verdicts = {c.name: c.verdict for c in result.checks}
    assert verdicts == {
        "Opening width": "agrees",
        "Chamber volume": "agrees",  # the maker's 9.9 cu ft against 9.85 with the grooves
        "Wall bricks": "differs",  # 71 in a search extract of the parts list against 72
        "Current": "agrees",
        "Breaker": "agrees",
        "Holds its rated temperature": "agrees",
        "Reaches cone 8": "agrees",
        "Brick limit, walls": "agrees",
        "Brick limit, lid": "agrees",
        "Brick limit, floor": "agrees",
    }
    assert {c.name: c.verdict for c in result.rules} == {
        "Element surface load": "agrees",
        "Coil pitch": "agrees",
        "Coil diameter": "agrees",
        "Wire diameter": "agrees",
        "Alloy limit": "agrees",
        "NEC branch circuit": "agrees",
    }
    assert result.nec_circuit is not None
    assert result.slab_spalling is not None
    data = json.loads(json.dumps(result.to_dict()))
    assert data["nec_circuit"]["breaker_amps"] == 60
    assert data["slab_spalling"]["spalling_risk"] in {"none", "caution", "high"}
    assert data["geometry"]["wall_bricks"] == 72
    assert data["firing"]["reached"] is True
    assert data["firing"]["time_to_target_s"] > data["firing_empty"]["time_to_target_s"]
    assert data["elements"]["amps"] == pytest.approx(16.0)
    assert len(data["elements"]["working"]) == 6
    assert len(data["choices"]) == 17
    assert data["elements"]["rounds_of_groove_each"] == 2
    text = result.markdown()
    assert "NEC branch circuit:" in text
    assert "## Concrete slab spalling check" in text
    assert "| Current | 48 A | 48 A | agrees |" in text
    assert "brings the kiln, with 255 lb of ware and shelves, to 2300 °F" in text
    assert "brings the kiln, empty, to 2300 °F" in text
    assert "| Chamber volume | 9.9 cu ft | 9.85" in text
    assert "the polygon's 9.56 and the element grooves' 0.29" in text
    assert "## The elements: 6 of Kanthal A-1, 3 branches of 2 in series" in text
    assert len(heat_chart(kiln, result).axes) == 2


@pytest.mark.slow
@pytest.mark.geometry
def test_a_report_says_where_the_model_and_the_print_part() -> None:
    """A breaker too small, elements too weak, a brick with no limit, nothing else printed."""
    unrated = next(
        m.id
        for m in library.materials().values()
        if m.max_service is None and m.specific_heat is not None
    )
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["elements"]["power"]["value"] = "3000 W"
    data["floor"]["material"]["value"] = unrated
    data["printed"] = {
        "current": {"value": "12.5 A", "source": "skutt-manual"},
        "breaker": {"value": "5 A", "source": "skutt-manual"},
    }
    weak = RoundElectricKiln.model_validate(data)
    result = report(weak, build(weak))
    verdicts = {c.name: c.verdict for c in result.checks}
    assert verdicts == {
        "Current": "agrees",  # 3000 / 240 = 12.5 A
        "Breaker": "differs",
        "Holds its rated temperature": "differs",
        "Reaches cone 8": "differs",
        "Brick limit, walls": "agrees",
        "Brick limit, lid": "agrees",
    }
    # So little power in AWG 12 is a long wire: too many turns for one round of groove
    rules = {c.name: c.verdict for c in result.rules}
    assert rules["Coil pitch"] == "differs"
    assert rules["Element surface load"] == "agrees"
    text = result.markdown()
    assert "does not bring the kiln, with 255 lb of ware and shelves, to 2300 °F" in text
    assert "does not bring the kiln, empty, to 2300 °F" in text
    assert result.to_dict()["firing"]["time_to_target_s"] is None


# The elements


def test_the_wire_reproduces_kanthals_worked_example() -> None:
    """Kanthal's example (electric-and-thermal.md §1.7): 20 kW at 220 V in 5.0 mm Kanthal AF at
    1200 °C is 2.420 Ω hot, 2.283 Ω cold, 32.25 m, and 3.95 W/cm² (Kanthal's own figure)."""
    worked = elements.wire(library.alloy("kanthal-af"), 20_000, 220, 0.005, 1200 + 273.15)
    assert worked.factor == pytest.approx(1.06)
    assert worked.resistance_hot == pytest.approx(2.420, abs=0.0005)
    assert worked.resistance_cold == pytest.approx(2.283, abs=0.0005)
    assert worked.length == pytest.approx(32.25, abs=0.005)
    assert worked.surface_load / 1e4 == pytest.approx(3.948, abs=0.0005)


def test_the_elements_are_worked_from_the_supply_and_the_wire(kiln: RoundElectricKiln) -> None:
    g = Geometry.of(kiln)
    wound = elements.design(kiln, g)
    assert (wound.count, wound.in_series, wound.branches) == (6, 2, 3)
    assert wound.power == pytest.approx(1920)
    assert wound.volts == pytest.approx(120)
    assert wound.branches * wound.amps == pytest.approx(48)  # the maker's 48 A
    assert wound.resistance_hot == pytest.approx(7.5)
    assert wound.resistance_cold == pytest.approx(7.5 / 1.04)
    d = 2.305e-3  # AWG 11
    assert wound.wire_length == pytest.approx(7.5 / 1.04 * math.pi * 2.305**2 / 4 / 1.45)
    assert wound.surface_load == pytest.approx(1920 / (math.pi * d * wound.wire_length))
    assert wound.surface_load_w_in2 == pytest.approx(8.2, abs=0.05)
    # The coil is the wire's whole length, wound on its mean diameter and drawn out to the groove
    turn = math.hypot(math.pi * (wound.coil.outside - d), wound.pitch)
    assert wound.turns * turn == pytest.approx(wound.wire_length)
    assert wound.turns * wound.pitch == pytest.approx(wound.groove_length)
    # Each element lies in both grooves of its course
    assert wound.rounds == 2
    assert wound.groove_length == pytest.approx(2 * g.perimeter(g.inner_apothem + g.groove / 2))
    assert wound.pitch_ratio == pytest.approx(3.58, abs=0.005)
    assert wound.steps[0].name == "Each element's power and voltage"
    assert all(s.formula for s in wound.steps)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"elements__phase": 3}, "three-phase"),
        ({"elements__in_series": 4}, "can't be joined in branches of 4"),
        ({"elements__count": 8}, "don't fill 12 grooves"),
        ({"elements__power": "200 kW"}, "can't be coiled"),
    ],
)
def test_elements_that_can_not_be_made_are_refused(change: dict[str, Any], message: str) -> None:
    changed = variant(**change)
    with pytest.raises(ValueError, match=message):
        elements.design(changed, Geometry.of(changed))


@pytest.mark.slow
@pytest.mark.geometry
def test_building_a_kiln_writes_its_files(tmp_path: Path) -> None:
    result, written = build_kiln(DESIGN, tmp_path / "out")
    assert result.kiln.name == "Skutt KM-1227-3"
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
