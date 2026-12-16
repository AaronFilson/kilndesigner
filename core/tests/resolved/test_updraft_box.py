"""The resolved updraft box kiln: Olsen's 50 cu ft kit on the frame of his design patent.

The patent (US Des. 251,248) draws the frame: a fixed floor on joists and one hinged door that
is the kiln's whole front. It prints no sizes. The maker's page prints the outside (5 ft wide,
6 ft front to back, 6½ ft tall), the shelves, the gas and the shipping weights; the book the
frame's angles (p.174), the door's seat, hinges and locks (pp.175-176) and the exit flues'
90 sq in (p.174). docs/modeling/olsen-50-patent-figures.md records them.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from kilndesigner import library
from kilndesigner.resolved import steel
from kilndesigner.resolved import updraft_heat as heat
from kilndesigner.resolved import updraft_path as way
from kilndesigner.resolved.build import build_kiln, load
from kilndesigner.resolved.solid import overlaps, pieces
from kilndesigner.resolved.updraft_box import (
    BoxGeometry,
    BoxSolid,
    UpdraftBoxKiln,
    build,
    door_members,
    frame_members,
    swung,
)
from kilndesigner.resolved.updraft_box_drawing import draw
from kilndesigner.resolved.updraft_kinds import all_steel, geometry
from kilndesigner.resolved.updraft_report import (
    UpdraftReport,
    brick_weight,
    door_rules,
    kit_checks,
    report,
)

DESIGN = Path(__file__).parents[3] / "examples" / "resolved" / "olsen-50-patent.yaml"
IN = 0.0254
IN3 = IN**3
FT3 = 0.3048**3
LB = 0.45359237
BTU_HR = 0.29307107
WIDE = 45.5  # in: the 36 in of shelves and 4¾ in a side
DEPTH = 57.5  # in: the 48 in of shelves and 4¾ in at each end
HEIGHT = 48.0  # in: to the springing
WALL = 7.0  # in: Table 1-12's 4½ in and 2½ in; the door is as thick
OUT = WIDE + 2 * WALL  # in: the brick's outside; the posts' ¼ in each side make the maker's 5 ft
LONG = DEPTH + 2 * WALL  # in: the door's outside to the back wall's
RISE = WIDE / 8  # in: 1½ in to the foot
STAND = 10.3125  # in: the floor's underside over the ground
TOP = HEIGHT + RISE + WALL  # in: the springing, the rise, the arch and its backup
DOOR_WIDE = OUT - 2 * (2.5 + 0.5 + 0.25)  # in: the door's brick, between the backup's returns
DOOR_LOW = 0.25 + 0.25  # in: the sill gap and the bottom rail's steel
DOOR_HIGH = TOP - 2 - 0.25 - 0.25  # in: under the top tie, the gap and the top rail's steel
PORT = math.pi * 1.25**2  # sq in


def variant(**changes: Any) -> UpdraftBoxKiln:
    """The Olsen 50 with values changed: 'arch__rise' to a new value."""
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    for path, new in changes.items():
        section, key = path.split("__")
        data[section][key] = {"value": new, "choice": "a test's value"}
    return UpdraftBoxKiln.model_validate(data)


def segment(span: float, rise: float) -> float:
    """The area between a chord and its arc (the units of the span, squared)."""
    r = (span**2 / 4 + rise**2) / (2 * rise)
    t = math.asin(span / (2 * r))
    return r**2 * (t - math.sin(t) * math.cos(t))


@pytest.fixture(scope="module")
def kiln() -> UpdraftBoxKiln:
    return variant()


@pytest.fixture(scope="module")
def solid(kiln: UpdraftBoxKiln) -> BoxSolid:
    return build(kiln)


def test_a_file_is_read_as_an_updraft_box_kiln() -> None:
    read = load(DESIGN)
    assert isinstance(read, UpdraftBoxKiln)
    assert isinstance(geometry(read), BoxGeometry)


def test_every_value_is_from_a_source_or_a_labelled_choice(kiln: UpdraftBoxKiln) -> None:
    values = kiln.values()
    assert len(values) == 77
    assert all((v.source is None) != (v.choice is None) for _, v in values)
    chosen = {path for path, _ in kiln.choices()}
    assert len(chosen) == 50
    # A proportion read off a drawing that prints no size is a choice, and says so
    assert "hardware.latch_from_end" in chosen
    # The patent draws the frame and sizes none of it: every section is a choice, and so is
    # everything about the door's brick, which it doesn't draw
    assert {p for p in chosen if p.startswith("frame.")} == {
        f"frame.{k}" for k in type(kiln.frame).model_fields
    }
    assert {"door.thickness", "door.side_gap", "door.sill_gap", "hardware.hinges"} <= chosen
    # What it does show is a source, with what the book prints of hinges and locks
    sourced = {"hardware.latches", "hardware.hinge_length", "hardware.latch_sleeve"}
    assert not chosen & sourced
    assert kiln.hardware.latches.source == "patent"
    # The maker's shelves are the setting's plan; its outside is a check, so the chamber is chosen
    assert not chosen & {"setting.width", "setting.depth", "chamber.wall", "rating.cone"}
    assert {"chamber.width", "chamber.depth", "chamber.height", "setting.height"} <= chosen
    assert not [p for p in chosen if p.startswith("printed.")]
    assert kiln.burners.firing_rate is None


def test_a_source_must_be_in_the_file() -> None:
    data = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["hardware"]["latches"]["source"] = "nowhere"
    with pytest.raises(ValidationError, match=r"hardware\.latches: source 'nowhere'"):
        UpdraftBoxKiln.model_validate(data)


def test_the_materials_are_in_the_library(kiln: UpdraftBoxKiln) -> None:
    held = {m.id for m in library.materials().values()}
    named = {v.text() for path, v in kiln.values() if path.endswith("material")}
    assert named <= held
    assert {"ifb-k26", "ifb-bnz20"} <= named


def test_the_envelope_closes_on_the_makers_outside(kiln: UpdraftBoxKiln) -> None:
    g = BoxGeometry.of(kiln)
    # 5 ft: the shelves, 4¾ in a side, 7 in walls and the posts' ¼ in of steel
    assert g.space / IN == pytest.approx((WIDE - 36) / 2)
    assert g.outside_width / IN == pytest.approx(OUT)
    assert g.frame_width / IN == pytest.approx(60)
    # 6 ft: the door, the chamber, the back wall and the steel; the door is flush with the posts
    assert (g.face, g.front / IN, g.back / IN) == pytest.approx((0.0, -WALL, DEPTH + WALL))
    assert g.frame_depth / IN == pytest.approx(72)
    # 6½ ft: a burner under the floor, the floor, the chamber, the rise and the arch
    assert g.top / IN == pytest.approx(TOP)
    assert g.frame_top == pytest.approx(g.top)
    assert g.ground / IN == pytest.approx(-7 - STAND)
    assert g.frame_height / IN == pytest.approx(78)
    assert g.stand - (g.tip_below + g.burner_length + g.manifold) == pytest.approx(IN / 16)
    # Olsen's No. 1 arch, its heel on the wall
    assert g.rise / g.width == pytest.approx(1.5 / 12)
    assert g.toe[0] / IN == pytest.approx(WIDE / 2 + 2.5)
    assert g.half < g.heel[0] < g.outside_width / 2
    # The maker's six shelves, 36 by 48 in, stacked to his 50 cu ft: the arch's inside is
    # 50.2 in up over their edges, so 50 in stands under it though it springs at 48
    assert (g.setting_width / IN, g.setting_depth / IN) == pytest.approx((36, 48))
    assert g.setting_volume / FT3 == pytest.approx(50)
    assert g.height < g.setting_height < g.curve.inside(g.setting_width / 2)
    assert g.curve.inside(g.setting_width / 2) / IN == pytest.approx(50.21, abs=0.01)
    assert g.chamber_volume / IN3 == pytest.approx((WIDE * HEIGHT + segment(WIDE, RISE)) * DEPTH)
    assert g.flue_area / IN**2 == pytest.approx(90)  # p.174


def test_the_door_is_the_whole_front_and_can_swing(kiln: UpdraftBoxKiln) -> None:
    g = BoxGeometry.of(kiln)
    # Between the walls' backup carried forward each side: a ½ in gap and ¼ in of steel
    assert 2 * g.door_edge / IN == pytest.approx(DOOR_WIDE)
    assert pytest.approx(53) == DOOR_WIDE
    assert (g.door_bottom / IN, g.door_top / IN) == pytest.approx((DOOR_LOW, DOOR_HIGH))
    assert g.front_top / IN == pytest.approx(DOOR_HIGH + 0.25)
    # It covers the chamber to 4½ in over the crown's inside: the hot ring's end
    assert (g.door_top - g.curve.inside(0.0)) / IN == pytest.approx(4.5)
    # It laps 3¾ in of each wall's 4½ in hot face, and from the hot face to its frame's steel
    # is that and the 4 in of its edge the frame's 3 in leg leaves bare
    assert g.door_lap / IN == pytest.approx(3.75)
    assert g.seal_distance / IN == pytest.approx(3.75 + 4)
    # The hinges' line is in the ¼ in between the left post's leg and the door's steel, a
    # ½ in pin standing on the steel's face
    assert g.hinge_x / IN == pytest.approx(-(27 + 26.75) / 2)
    assert g.hardware_y / IN == pytest.approx(-7 - 0.25 - 0.5)
    # About that line the door's far back corner sweeps 0.56 in wide of the brick's own edge;
    # the gap and the frame's steel give it ¾ in
    reach = 26.5 + 26.875
    assert g.door_swing / IN == pytest.approx(math.hypot(reach, 7.75) - reach)
    assert g.door_swing / IN == pytest.approx(0.56, abs=0.005)
    assert g.door_swing < g.side_gap + g.door_frame.thickness
    tall = DOOR_HIGH - DOOR_LOW
    assert [z / IN for z in g.hinge_levels] == pytest.approx(
        [DOOR_LOW + tall * f for f in (1 / 6, 1 / 2, 5 / 6)]
    )
    # The patent's two latches, a tenth of the door's height from its top and its bottom
    assert [z / IN for z in g.latch_levels] == pytest.approx(
        [DOOR_LOW + tall * 0.1, DOOR_LOW + tall * 0.9]
    )
    one = BoxGeometry.of(variant(hardware__latches=1))
    assert one.latch_levels == pytest.approx(((g.door_bottom + g.door_top) / 2,))
    three = BoxGeometry.of(variant(hardware__latches=3))
    assert three.latch_levels[1] == pytest.approx(one.latch_levels[0])


def test_the_ports_stand_a_brick_apart_with_a_joist_between_each_pair(
    kiln: UpdraftBoxKiln,
) -> None:
    g = BoxGeometry.of(kiln)
    rows = [y / IN for y in g.port_rows]
    assert rows == pytest.approx([1.75 + 9 * i for i in range(7)])
    assert g.port_pitch / IN == pytest.approx(9)  # Olsen's 9 to 12 in (p.171)
    assert g.port_x / IN == pytest.approx(WIDE / 2 - (WIDE - 36) / 4)
    assert g.port_area / IN**2 == pytest.approx(14 * PORT)
    joists = [y / IN for y in g.joist_rows]
    assert joists == pytest.approx([6.25 + 9 * i for i in range(6)])
    # Each joist's 2 in leg is 2¼ in clear of the ports either side of it
    assert min(abs(j - p) for j in joists for p in rows) - 1 - 1.25 == pytest.approx(2.25)
    alone = BoxGeometry.of(variant(burners__per_side=1))
    assert alone.joist_rows == ()
    assert alone.port_rows == pytest.approx((g.depth / 2,))


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"arch__rise": "0 in"}, "rises more than nothing"),
        ({"arch__lip": "0 in"}, "first brick must rest on the wall"),
        ({"arch__lip": "6 in"}, "skewback doesn't fit"),
        ({"burners__from_end": "1 in"}, "open into the chamber"),
        ({"flues__count": 14}, "don't fit along the crown"),
        ({"flues__width": "30 in"}, "key-brick row"),
        ({"frame__stand": "10 in"}, "stand the floor high enough for a burner"),
        ({"setting__height": "51 in"}, "its top corners under the arch"),
        ({"setting__width": "45.5 in"}, "must stand inside the chamber"),
        ({"setting__depth": "58 in"}, "must stand inside the chamber"),
        ({"burners__head": "5 in"}, "don't fit the floor beside the setting"),
        ({"burners__per_side": 0}, "don't fit the floor beside the setting"),
        ({"burners__per_side": 14}, "a port would open over steel"),
        ({"door__side_gap": "5 in"}, "must lap the walls' ends"),
        ({"door__side_gap": "0.25 in"}, "can't swing"),
        ({"door__sill_gap": "5 in"}, "cover the chamber's whole front"),
        ({"frame__door_frame": "L3x3x3/8"}, "must be one thickness"),
        ({"hardware__hinges": 0}, "hinges don't fit"),
        ({"hardware__hinges": 7}, "hinges don't fit"),
        ({"hardware__latches": 0}, "a rod through a pipe sleeve"),
        ({"hardware__rod": "2 in"}, "a rod through a pipe sleeve"),
        ({"frame__corner": "L4x4x1/4"}, "post's leg reaches across the door's steel"),
        ({"hardware__latch_reach": "0.25 in"}, "rod doesn't reach the door's frame"),
        ({"hardware__latch_from_end": 0.5}, "a share of its height under a half"),
        ({"hardware__latch_from_end": 0}, "a share of its height under a half"),
        ({"frame__floor_joist": "L2x2"}, "no angle 'L2x2'"),
    ],
)
def test_a_kiln_that_cannot_be_built_is_refused(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        BoxGeometry.of(variant(**change))


@pytest.mark.geometry
def test_the_solid_is_the_brickwork(solid: BoxSolid) -> None:
    # Coursed brickwork + radial arch voussoirs + 30 steel angles + 5 bars + 14 burners/manifolds
    assert len(solid.parts) == len({p.name for p in solid.parts})
    assert len(solid.parts) > 200
    assert solid.count("wall") > 50
    assert solid.count("wall-backup") > 50
    assert solid.count("arch") >= 7
    assert solid.count("door") > 20
    back = WIDE * (HEIGHT + 7) + segment(WIDE, RISE)
    # A side wall from the door's back to the back wall's outside, and its foot under the door
    side = (DEPTH + WALL) * (HEIGHT + 7) + WALL * 7
    volumes = {
        "wall": 2 * 4.5 * side + back * 4.5,
        "wall-backup": 2 * 2.5 * side + back * 2.5,
        # The backup carried forward beside the door, from the floor's top to the springing
        "extension": 2 * 2.5 * WALL * HEIGHT,
        # One floor from the door's outside to the back wall, with seven ports each side
        "floor": (WIDE * (WALL + DEPTH) - 14 * PORT) * 4.5,
        "floor-backup": (WIDE * (WALL + DEPTH) - 14 * PORT) * 2.5,
        "door": DOOR_WIDE * WALL * (DOOR_HIGH - DOOR_LOW),
        "damper": 9 * DEPTH * 1,
        # Three 9 in hinges of 1 in round; two latches, a 4½ in sleeve of 1 in and its ¾ in
        # rod standing 1 in out of each end
        "hardware": 3 * math.pi * 0.5**2 * 9
        + 2 * (math.pi * 0.5**2 * 4.5 + 2 * math.pi * 0.375**2 * 1),
        "burner": 14 * PORT * 8,
        "manifold": 2 * 1.25**2 * (54 + 2.5),
    }
    for kind, cubic_inches in volumes.items():
        assert solid.volume(kind) / IN3 == pytest.approx(cubic_inches, rel=1e-6), kind
    assert solid.count("extension") >= 2
    assert all("return" in p.name for p in solid.parts if p.kind == "extension")
    everything = solid.compound.bounding_box()
    assert pytest.approx(solid.geometry.ground) == everything.min.Z / 1000


@pytest.mark.geometry
def test_the_arch_carries_the_flues_and_no_part_overlaps(solid: BoxSolid) -> None:
    g = solid.geometry
    r = ((WIDE / 2) ** 2 + RISE**2) / (2 * RISE)
    skew = g.skew_angle
    half = math.asin(WIDE / 2 / r)
    foot = 2.5 * r * math.cos(half) / 2 - r**2 * (skew - half) / 2
    # The hot ring from the door's back to the back wall's outside, less its feet and four flues
    hot = (skew * ((r + 4.5) ** 2 - r**2) - 2 * foot) * (DEPTH + WALL)
    assert solid.volume("arch") / IN3 == pytest.approx(hot - 4 * 4.5 * 5 * 4.5, rel=0.002)
    assert solid.volume("arch") > solid.volume("arch-backup") > 0
    assert solid.count("skewback") == 2
    # Brick, steel, hardware, burners and manifolds: no two parts in the same place. This is
    # what holds the door's steel clear of the posts', and the joists clear of the burners
    assert overlaps(solid) == []


@pytest.mark.geometry
def test_the_solid_stands_outside_the_posts_where_the_model_says(solid: BoxSolid) -> None:
    """The maker's 5 ft by 6 ft is met over the posts. What stands outside them is said, and
    is what the solid's own extent shows: nothing else does."""
    g = solid.geometry
    box = solid.compound.bounding_box()
    # Each side's skewback brace: a 2 in leg off the brick, 1¾ in past the posts' ¼ in
    assert g.brace_proud / IN == pytest.approx(1.75)
    assert pytest.approx(-(30 + 1.75)) == box.min.X / 1000 / IN
    # On the right the latches pass the corner further: 4½ in of sleeve and 1 in of rod from
    # the tip of the post's 3 in leg
    assert g.latch_proud / IN == pytest.approx(4.5 + 1 - 3)
    assert pytest.approx(30 + 2.5) == box.max.X / 1000 / IN
    assert g.overall_width / IN == pytest.approx(64.25)
    assert pytest.approx(g.overall_width) == (box.max.X - box.min.X) / 1000
    # Behind, the back top tie's and the back skewback brace's 2 in legs; in front, the door
    # brace's 2 in leg off the door's face (the hinges' and latches' 1 in round is inside it)
    assert pytest.approx(DEPTH + WALL + 2) == box.max.Y / 1000 / IN
    assert pytest.approx(-WALL - 2) == box.min.Y / 1000 / IN
    assert g.overall_depth / IN == pytest.approx(72 + 1.75 + 1.75)
    assert pytest.approx(g.overall_depth) == (box.max.Y - box.min.Y) / 1000
    # A fatter round than the brace's leg stands furthest forward instead
    fat = BoxGeometry.of(variant(hardware__pipe="2.5 in", hardware__rod="1 in"))
    assert fat.overall_depth / IN == pytest.approx(72 + 1.75 + 2.5)
    # Over the frame's top there is only the damper slab on the crown
    assert pytest.approx(g.frame_top + g.damper) == box.max.Z / 1000


# The steel


def test_the_frame_is_the_patents_layout_round_this_kiln(kiln: UpdraftBoxKiln) -> None:
    g = BoxGeometry.of(kiln)
    members = frame_members(g)
    roles = [m.role for m in members]
    # The patent: four posts; a ring at the top, one round the floor and one at the ground, each
    # on all four sides; a second ring behind the skewbacks on three, the front being the door;
    # joists across the kiln
    assert {r: roles.count(r) for r in dict.fromkeys(roles)} == {
        "corner": 4,
        "top tie": 4,
        "floor perimeter": 4,
        "bottom tie": 4,
        "skewback brace": 3,
        "floor joist": 6,
    }
    by_name = {m.name: m for m in members}
    out, t = OUT / 2 * IN, 0.25 * IN
    # Every post wraps a corner of the brick from the ground to the frame's top, its heel ¼ in
    # outside; the front two wrap the backup brick carried forward beside the door
    assert by_name["front left post"].heel == pytest.approx((-out - t, g.front - t, g.ground))
    assert by_name["front left post"].legs == (1, 1)
    assert by_name["back right post"].heel == pytest.approx((out + t, g.back + t, g.ground))
    assert by_name["back right post"].legs == (-1, -1)
    assert by_name["back right post"].length / IN == pytest.approx(78)
    # A side's members run between the posts' legs, 66 in; across, 54 in between the posts'
    # legs, 52 in for the floor angle between the 4 in side ones
    assert by_name["left top tie"].length / IN == pytest.approx(LONG + 0.5 - 2 * 3)
    assert by_name["front top tie"].length / IN == pytest.approx(54)
    assert by_name["front floor angle"].length / IN == pytest.approx(52)
    # The top ring is level with the arch's crown; the front tie's level leg lies over the door
    assert by_name["front top tie"].heel[2] / IN == pytest.approx(TOP - 2)
    assert by_name["front top tie"].legs == (1, 1)
    assert by_name["front top tie"].heel[2] - g.front_top == pytest.approx(g.sill_gap)
    # The second ring is at the springing, its upright leg against the brick
    assert by_name["back skewback brace"].heel == pytest.approx((-27 * IN, g.back, g.height))
    assert by_name["right skewback brace"].heel[0] == pytest.approx(out)
    assert "front skewback brace" not in by_name
    # The floor angle's level leg is under the brick, and the joists' level legs are flush
    # with it, between the side angles' legs
    assert by_name["front floor angle"].heel[2] / IN == pytest.approx(-7.25)
    joist = by_name["floor joist 1"]
    assert joist.heel == pytest.approx((-26 * IN, (6.25 - 1) * IN, g.bottom))
    assert (joist.length / IN, joist.legs) == (pytest.approx(52), (1, -1))
    # By hand, in inches at AISC's lb/ft
    posts = 4 * 78 * 4.90
    twos = (2 * 3 * 66 + 2 * 54 + 2 * 54 + 54 + 6 * 52) * 3.19
    fours = (2 * 66 + 2 * 52) * 6.60
    assert steel.weight(members) / LB == pytest.approx((posts + twos + fours) / 12, rel=1e-6)
    assert steel.weight(members) / LB == pytest.approx(517.2, abs=0.05)


def test_the_door_has_its_own_frame_and_one_brace(kiln: UpdraftBoxKiln) -> None:
    g = BoxGeometry.of(kiln)
    members = door_members(g)
    assert [(m.name, m.role) for m in members] == [
        ("door hinge stile", "door frame"),
        ("door latch stile", "door frame"),
        ("door top rail", "door frame"),
        ("door bottom rail", "door frame"),
        ("door brace", "door brace"),
    ]
    stile, _, rail, _, brace = members
    # The steel is ¼ in outside the brick all round, its face flush with the posts'
    assert isinstance(stile, steel.Member)
    assert stile.heel == pytest.approx((-26.75 * IN, -7.25 * IN, 0.25 * IN))
    assert stile.length / IN == pytest.approx(DOOR_HIGH - DOOR_LOW + 0.5)
    assert rail.length / IN == pytest.approx(53.5 - 2 * 3)
    # The brace runs from the hinge side's top to the latch side's bottom, inside the frame's
    # 3 in legs (the patent's Figs 1 and 4)
    assert isinstance(brace, steel.Diagonal)
    assert brace.start == pytest.approx((-23.75 * IN, (DOOR_HIGH + 0.25 - 3) * IN))
    assert brace.end == pytest.approx((23.75 * IN, (0.25 + 3) * IN))
    across, down = 47.5, DOOR_HIGH - 6
    assert brace.length / IN == pytest.approx(math.hypot(across, down))
    frame = (2 * (DOOR_HIGH - DOOR_LOW + 0.5) + 2 * 47.5) * 4.90
    by_hand = (frame + math.hypot(across, down) * 3.19) / 12
    assert steel.weight(members) / LB == pytest.approx(by_hand, rel=1e-6)
    assert steel.weight(all_steel(g)) / LB == pytest.approx(622.3, abs=0.05)
    assert len(all_steel(g)) == 30


@pytest.mark.geometry
def test_a_brace_is_an_angle_laid_aslant_and_mitred_to_its_frame() -> None:
    section = steel.angle("L2x2x1/4")
    wide, tall = 40.0, 30.0
    brace = steel.Diagonal(
        "brace",
        "door brace",
        section,
        (0.0, tall * IN),
        (wide * IN, 0.0),
        0.0,
        -1,
        ((0.0, 0.0), (wide * IN, tall * IN)),
    )
    assert brace.length / IN == pytest.approx(50)
    assert brace.weight / LB == pytest.approx(3.19 * 50 / 12)

    def beyond(offset: float) -> float:
        """The corner of the rectangle cut off by a line that far to one side of its diagonal."""
        return (wide - offset * 50 / tall) * (tall - offset * 50 / wide) / 2

    # The flat leg is the rectangle less the two corners beyond its edges, 1 in each side of the
    # diagonal; the standing leg the strip between ¾ in and 1 in to one side
    flat = wide * tall - 2 * beyond(1.0)
    standing = beyond(0.75) - beyond(1.0)
    assert brace.solid.volume / 1000**3 / IN3 == pytest.approx(flat * 0.25 + standing * 1.75)
    box = brace.solid.bounding_box()
    assert pytest.approx((0.0, -2 * IN, 0.0)) == (
        box.min.X / 1000,
        box.min.Y / 1000,
        box.min.Z / 1000,
    )
    assert pytest.approx((wide * IN, 0.0, tall * IN)) == (
        box.max.X / 1000,
        box.max.Y / 1000,
        box.max.Z / 1000,
    )


@pytest.mark.geometry
def test_the_frame_is_one_piece_and_the_door_another(kiln: UpdraftBoxKiln) -> None:
    """A member that touches no other steel is a mistake in the layout. The door's steel hangs
    on the hinges, so it is its own piece, a hair from the posts."""
    g = BoxGeometry.of(kiln)
    frame, door = frame_members(g), door_members(g)
    assert pieces([m.solid for m in frame]) == [list(range(len(frame)))]
    assert pieces([m.solid for m in door]) == [list(range(len(door)))]
    # Together they are two pieces, the frame's 25 members first
    assert [len(p) for p in pieces([m.solid for m in (*frame, *door)])] == [25, 5]
    post = next(m for m in frame if m.name == "front left post")
    stile = door[0]
    assert post.solid.distance_to(stile.solid) / 1000 / IN == pytest.approx(0.25)
    assert g.hinge_gap / IN == pytest.approx(0.25)
    # The post's leg ends 3 in in from the kiln's corner; the door's steel ¼ in short of it
    assert g.post_leg / IN == pytest.approx(OUT / 2 + 0.25 - 3)
    assert (g.door_edge + g.door_frame.thickness) / IN == pytest.approx(OUT / 2 - 2.5 - 0.5)


@pytest.mark.geometry
def test_the_door_clears_the_brick_beside_it_as_it_swings(solid: BoxSolid) -> None:
    """The swing the model works out is the kernel's: the door turned to where its back corner
    on the latch side stands widest reaches just that far, and on its way passes through
    nothing but the latches' rods, which hold it shut until they are drawn."""
    g = solid.geometry
    reach = g.door_edge - g.hinge_x
    widest = math.degrees(math.atan2(-g.hardware_y, reach))
    assert widest == pytest.approx(8.26, abs=0.01)
    closed_max_x = max(p.solid.bounding_box().max.X for p in solid.parts if p.kind == "door")
    assert pytest.approx(g.door_edge) == closed_max_x / 1000
    opened = swung(solid, widest)
    brick_max_x = max(p.solid.bounding_box().max.X for p in opened.parts if p.kind == "door")
    assert brick_max_x / 1000 - g.door_edge == pytest.approx(g.door_swing, abs=1e-6)
    # The right wall's return starts ¾ in from the door's brick: the ½ in gap and the steel
    edge_min_x = min(
        p.solid.bounding_box().min.X for p in opened.parts if p.name.startswith("right return")
    )
    assert pytest.approx(0.75 - 0.56, abs=0.005) == (edge_min_x - brick_max_x) / 1000 / IN
    latches = {p.name for p in solid.parts if p.name.startswith("latch")}
    for degrees in (0.5, widest, 30.0):
        struck = overlaps(swung(solid, degrees))
        assert [pair for pair in struck if not latches & set(pair[:2])] == [], degrees
    assert {b for _, b, _ in overlaps(swung(solid, 0.5))} == latches
    assert overlaps(swung(solid, 90.0)) == []


@pytest.mark.geometry
def test_the_hinges_and_latches_stand_on_the_steels_face(solid: BoxSolid) -> None:
    g = solid.geometry
    by_name = {p.name: p for p in solid.parts}
    assert solid.count("steel") == 30
    assert solid.count("hardware") == 5
    hinge = by_name["hinge 1"].solid.bounding_box()
    # In the gap between the left post's leg and the door's steel, proud of the face
    assert pytest.approx((-26.875 - 0.5, -26.875 + 0.5)) == (
        hinge.min.X / 1000 / IN,
        hinge.max.X / 1000 / IN,
    )
    assert pytest.approx((-8.25, -7.25)) == (hinge.min.Y / 1000 / IN, hinge.max.Y / 1000 / IN)
    assert pytest.approx(9) == (hinge.max.Z - hinge.min.Z) / 1000 / IN
    # A latch's sleeve starts at the right post's leg and runs outward past the post; its rod
    # reaches 1 in back over the door's steel (Fig. 6-74)
    latch = by_name["latch 2"].solid.bounding_box()
    assert pytest.approx((27 - 1, 27 + 4.5 + 1)) == (
        latch.min.X / 1000 / IN,
        latch.max.X / 1000 / IN,
    )
    assert g.door_edge + g.door_frame.thickness > latch.min.X / 1000
    assert pytest.approx(g.latch_levels[1]) == (latch.min.Z + latch.max.Z) / 2000
    assert by_name["latch 1"].material == "steel pipe and rod"
    # A latch's sleeve lies on the right post's face; its ¾ in rod, through a 1 in sleeve,
    # passes ⅛ in clear of the door's stile (the cam end that bears on it is not modelled).
    # A hinge's 1 in round stands over the ¼ in gap, a hair off the edge of the steel each side
    over_gap = math.hypot(0.125, 0.5) - 0.5
    for name, carrier, inches in (
        ("latch 1", "front right post", 0.0),
        ("latch 2", "front right post", 0.0),
        ("latch 1", "door latch stile", 0.125),
        ("hinge 1", "front left post", over_gap),
        ("hinge 3", "door hinge stile", over_gap),
    ):
        apart = by_name[name].solid.distance_to(by_name[carrier].solid) / 1000 / IN
        assert apart == pytest.approx(inches, abs=1e-4), (name, carrier)


@pytest.mark.geometry
def test_the_door_swings_open_without_taking_the_kiln_apart(solid: BoxSolid) -> None:
    g = solid.geometry
    before = len(solid.compound.children)
    opened = swung(solid, 90.0)
    assert (
        len(opened.compound.children) == len(solid.compound.children) == before == len(solid.parts)
    )
    closed = {p.name: p.solid.bounding_box() for p in solid.parts}
    for part in opened.parts:
        box, was = part.solid.bounding_box(), closed[part.name]
        if part.name.startswith("door"):
            continue
        assert pytest.approx((was.min.X, was.max.Y, was.max.Z)) == (box.min.X, box.max.Y, box.max.Z)
    # Square open, the door stands out in front of the left post: its brick's far edge is as
    # far forward of the hinges' line as it was to the right of it
    door_min_y = min(p.solid.bounding_box().min.Y for p in opened.parts if p.kind == "door")
    door_max_x = max(p.solid.bounding_box().max.X for p in opened.parts if p.kind == "door")
    reach = g.door_edge - g.hinge_x
    assert pytest.approx(g.hardware_y - reach) == door_min_y / 1000
    assert door_max_x / 1000 < 0 < solid.geometry.half
    assert opened.volume("door") == pytest.approx(solid.volume("door"))


# The heat and the gas's path


def test_the_shell_is_five_regions_and_the_door_is_the_front(kiln: UpdraftBoxKiln) -> None:
    g = BoxGeometry.of(kiln)
    regions = {r.name: r for r in heat.regions(kiln)}
    assert list(regions) == ["side walls", "back wall", "door", "arch", "floor"]
    wall = WALL * IN
    section = g.width * g.height + segment(WIDE, RISE) * IN**2
    assert g.section_area == pytest.approx(section)
    sides = regions["side walls"]
    assert sides.area(0.0) == pytest.approx(2 * g.depth * g.height)
    assert sides.area(wall) == pytest.approx(2 * (g.depth + 2 * wall) * (g.height + 2 * wall))
    # The door and the back wall face each other, each the chamber's section growing to the
    # outside corners; the door is one layer, the back wall two
    outside = g.outside_width * (g.height + 2 * wall) + segment(WIDE, RISE) * IN**2
    door, back = regions["door"], regions["back wall"]
    assert (door.area(0.0), door.area(wall)) == pytest.approx((section, outside))
    assert (back.area(0.0), back.area(wall)) == pytest.approx((section, outside))
    assert (door.material.id, door.depth, door.behind) == ("ifb-k26", pytest.approx(wall), ())
    assert [(b.material.id, b.thickness) for b in back.behind] == [
        ("ifb-bnz20", pytest.approx(2.5 * IN))
    ]
    assert regions["arch"].area(0.0) == pytest.approx(g.arch_length * g.depth)
    assert regions["floor"].area(0.0) == pytest.approx(g.width * g.depth)
    assert regions["floor"].area(wall) == pytest.approx(g.outside_width * (g.depth + 2 * wall))


def test_the_steady_loss_and_the_burners(kiln: UpdraftBoxKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    loss = heat.steady_loss(kiln, rating)
    assert loss.total == pytest.approx(sum(r.heat_flow for r in loss.parts.values()))
    assert loss.total == pytest.approx(18_914, rel=0.01)
    # The door: one layer whose area grows, so the same heat crosses every slice of it
    door = next(r for r in heat.regions(kiln) if r.name == "door")
    part = loss.parts["door"]
    steps = 400
    dx = door.thickness / steps
    resistance = sum(dx / door.area((i + 0.5) * dx) for i in range(steps))
    assert part.heat_flow * resistance == pytest.approx(
        door.material.k.integral(part.surface, rating), rel=1e-3
    )
    # One layer of hot-face brick loses more through each unit of its outside than the walls do
    back = loss.parts["back wall"]
    assert part.heat_flow / part.outside_area > back.heat_flow / back.outside_area
    # Full fire is fourteen burners at their rating: the maker's 1,050,000 BTU
    assert heat.burner_count(kiln) == 14
    assert heat.design_input(kiln) / BTU_HR == pytest.approx(1_050_000)
    ruled = variant(burners__firing_rate="10000 Btu/hr/ft**3")
    volume = BoxGeometry.of(kiln).chamber_volume / FT3
    assert heat.design_input(ruled) / BTU_HR == pytest.approx(10_000 * volume)
    sample = heat.wall_sample(kiln, 1500.0)
    assert sample.cold_face < sample.interface < 1500.0


def test_the_gas_path_from_the_ports_to_the_exit_flues(kiln: UpdraftBoxKiln) -> None:
    g = BoxGeometry.of(kiln)
    rating = kiln.rating.temperature.kelvin()
    path = way.gas_path(kiln, rating)
    assert [leg.name for leg in path.legs][:2] == [
        "into the burner ports",
        "burner ports, through the hearths",
    ]
    assert path.leg(way.PORTS).area == pytest.approx(g.port_area)
    assert path.leg(way.FLUES).area == pytest.approx(g.flue_area)
    clearance = g.width * g.depth - g.setting_width * g.setting_depth
    assert path.leg(way.CLEARANCE).area == pytest.approx(clearance)
    # At full fire the chamber's own draft is 2.6 Pa short of the path's losses: it carries
    # 92 % of the gases, as the car kiln's model found of the same flues
    assert path.surplus == pytest.approx(-2.6, abs=0.2)
    assert path.carried == pytest.approx(0.92, abs=0.01)
    assert path.air_ratio == pytest.approx(1.1)


# The report


@pytest.fixture(scope="module")
def result(kiln: UpdraftBoxKiln, solid: BoxSolid) -> UpdraftReport:
    return report(kiln, solid)


def test_the_door_against_what_olsen_prints(kiln: UpdraftBoxKiln) -> None:
    lap, seal, hinges = door_rules(BoxGeometry.of(kiln))
    assert (lap.printed, lap.model, lap.verdict) == ("4.5 to 9 in", "3.75 in", "differs")
    assert (seal.printed, seal.model, seal.verdict) == ("12 in", "7.75 in", "differs")
    assert "How he measures it isn't said" in seal.note
    assert hinges.verdict == "agrees"
    assert hinges.model == "3 of 9 in, for a door 53.5 in wide and 58.2 in tall"
    # Two hinges, or shorter ones, are under his least
    assert door_rules(BoxGeometry.of(variant(hardware__hinges=2)))[2].verdict == "differs"
    short = variant(hardware__hinge_length="6 in")
    assert door_rules(BoxGeometry.of(short))[2].verdict == "differs"
    # A door with no steel up its edge is sealed from the hot face by its whole thickness
    assert BoxGeometry.of(variant(door__thickness="2.5 in")).seal_distance / IN == pytest.approx(
        3.75
    )


@pytest.mark.geometry
def test_the_kit_is_weighed_and_measured_against_its_makers_page(
    kiln: UpdraftBoxKiln, solid: BoxSolid
) -> None:
    hot = ("wall", "floor", "skewback", "arch", "door")
    cold = ("wall-backup", "floor-backup", "arch-backup", "extension")
    by_hand = 657 * sum(solid.volume(k) for k in hot) + 577 * sum(solid.volume(k) for k in cold)
    assert brick_weight(solid) == pytest.approx(by_hand)
    assert brick_weight(solid) / LB == pytest.approx(3162, abs=5)
    checks = {c.name: c for c in kit_checks(kiln, solid, heat.design_input(kiln))}
    assert [(name, c.verdict) for name, c in checks.items()] == [
        ("Outside width", "agrees"),
        ("Outside, front to back", "agrees"),
        ("Outside height", "agrees"),
        ("Setting's width", "agrees"),
        ("Setting's depth", "agrees"),
        ("Gas at full fire", "agrees"),
        ("Insulating brick", "differs"),
        ("Frame, burners and the rest", "differs"),
    ]
    assert checks["Outside, front to back"].note == (
        "+0.0%. Over the posts' steel; the closed door's steel is flush with the front posts'. "
        "The brick without the door is 64.5 in. Over everything it is 75.5 in: the back's "
        "upper members' level legs stand behind the posts, the door brace's leg and the hinges "
        "and latches in front."
    )
    assert checks["Outside width"].note.endswith(
        "Over everything it is 64.25 in: the skewback braces' level legs stand outside the "
        "posts, and the latches pass the right corner."
    )
    assert checks["Outside height"].note.endswith("the damper slab lies 1 in over that.")
    assert checks["Setting's width"].note == "+0.0%. The shelves abreast."
    assert checks["Frame, burners and the rest"].model == "622 lb"
    assert (
        "for the car kiln, with its cart and tracks" in checks["Frame, burners and the rest"].note
    )


@pytest.mark.slow
@pytest.mark.geometry
def test_the_report_says_where_the_kit_is_met_and_where_it_is_not(result: UpdraftReport) -> None:
    checks = {c.name: c for c in (*result.checks, *result.rules)}
    differing = [name for name, c in checks.items() if c.verdict == "differs"]
    assert differing == [
        "Wall's heat loss at a 2350 °F hot face",
        "Wall's cold face at a 2350 °F hot face",
        "Insulating brick",
        "Frame, burners and the rest",
        "Burner input for the chamber's size",
        "Circulation space at the setting's ends",
        "Draft carries the gases away",
        "Door's lap on the walls' ends",
        "Hot face to the door frame's steel",
    ]
    assert checks["Stacking space"].note.endswith(
        "The setting on the floor, its top corners under the arch. The whole chamber holds 78.5."
    )
    assert checks["Burner ports apart"].model == "9 in"
    assert checks["Frame angle, floor joist"].verdict == "agrees"
    assert checks["Frame angle, door frame"].model == "L3x3x1/4, 4.90 lb/ft"
    assert checks["Steel under the floor"].verdict == "agrees"
    assert result.firing.reached
    text = result.markdown()
    assert "| floor joist | L2x2x1/4 | 6 | 26.0 ft | 83 lb |" in text
    assert "| door brace | L2x2x1/4 | 1 | 5.9 ft | 19 lb |" in text
    assert "| total | | 30 | " in text
    assert "The layout is the frame of Olsen's design patent (US Des. 251,248)" in text
    assert "The 6 joists stand midway between the burner ports" in text
    assert "Drawn but not weighed: 3 hinges and 2 latches" in text
    assert "- `hardware.hinges` = 3: Olsen's least" in text
    data = result.to_dict()
    assert data["geometry"]["frame_height_m"] == pytest.approx(78 * IN)
    assert len(data["frame"]["members"]) == 30
    assert data["frame"]["weight_kg"] / LB == pytest.approx(622.3, abs=0.05)


# The sheet


@pytest.mark.geometry
def test_the_sheet_is_the_patents_views_with_its_dimensions(
    kiln: UpdraftBoxKiln, solid: BoxSolid
) -> None:
    fig = draw(kiln, solid)
    words = " | ".join(t.get_text() for ax in fig.axes for t in ax.texts)
    titles = [ax.get_title(loc="left") for ax in fig.axes]
    assert titles[:5] == [
        "VIEW: the patent's Fig. 1, door open",
        "PLAN C–C: the patent's Fig. 2, 25 in above the floor",
        "FRONT ELEVATION: the patent's Fig. 3, door shut",
        "SIDE SECTION B–B: the patent's Fig. 5, door to the right",
        "FRONT SECTION A–A: across the chamber's middle",
    ]
    assert words.count("60 in (1524) over the posts") == 2  # the plan's and the elevation's
    assert "72 in (1829) over the posts" in words
    assert "72 in (1829)" in words
    assert "78 in (1981) ground to the frame's top" in words
    assert "53½ in (1359) door" in words
    assert words.count("45½ in (1156) inside") == 2
    assert words.count("48 in (1219) to the springing") == 2
    assert words.count("57½ in (1460) chamber") == 2
    assert "36 in (914) setting" in words
    assert "48 in (1219) setting" in words
    assert "59½ in (1511) brick" in words
    assert "FRONT: the door, lapping 3¾ in over each wall's end" in words
    assert "burner ports ⌀2½ in,\n7 a side, 9 in apart,\nin the 4¾ in beside the setting" in words
    assert "6 joists of L2x2x1/4 under the floor, one midway\nbetween each pair" in words
    assert "3 hinges on the left post, 2 latches on the right;" in words
    assert "hardware.pipe = 1 in" in " ".join(words.split())
    # The solid drawn is still the whole kiln after the view has opened its door
    assert len(solid.compound.children) == len(solid.parts)
    legend = fig.axes[5].get_legend()
    assert legend is not None
    assert legend.get_title().get_text() == "LEGEND: Olsen 50 cu ft updraft, patent"
    entries = [t.get_text() for t in legend.get_texts()]
    assert entries[:14] == [
        "floor: ifb-k26",
        "floor's backup: ifb-bnz20",
        "walls' hot face: ifb-k26",
        "walls' backup: ifb-bnz20",
        "walls' backup carried forward beside the door: ifb-bnz20",
        "skewbacks: ifb-k26",
        "arch: ifb-k26",
        "arch's backup: ifb-bnz20",
        "door: ifb-k26",
        "damper: firebrick-high-duty-jet-dp",
        "frame, joists and the door's frame: angle iron",
        "hinges and latches: steel pipe and rod",
        "burners: GACO MR750",
        "manifolds: steel tube",
    ]
    assert len(entries) == 19


@pytest.mark.slow
@pytest.mark.geometry
def test_building_the_kiln_writes_its_files(tmp_path: Path) -> None:
    built, written = build_kiln(DESIGN, tmp_path / "out")
    assert built.kiln.name == "Olsen 50 cu ft updraft, patent"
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
    # The door-open view shares no body with the closed kiln, so the solid written is whole
    assert (tmp_path / "out" / "kiln.step").stat().st_size > 200_000


@pytest.mark.slow
@pytest.mark.geometry
@pytest.mark.parametrize(
    ("stem", "stacking_ft3", "flue_in2"),
    [
        ("olsen-kit-16", 16.0, 40.5),
        ("olsen-kit-24", 24.0, 45.0),
        ("olsen-kit-100", 100.0, 130.5),
        ("updraft-test-1", 30.0, 45.0),
        ("updraft-test-2", 24.0, 45.0),
        ("updraft-test-3", 45.0, 60.75),
        ("updraft-test-4", 80.0, 76.5),
    ],
)
def test_olsen_kits_16_24_100_build_and_reach_cone_10(
    stem: str, stacking_ft3: float, flue_in2: float
) -> None:
    kiln = load(DESIGN.with_name(f"{stem}.yaml"))
    assert isinstance(kiln, UpdraftBoxKiln)
    built = build(kiln)
    assert overlaps(built) == []
    assert built.geometry.setting_volume / FT3 == pytest.approx(stacking_ft3, rel=1e-3)
    assert built.geometry.flue_area / IN**2 == pytest.approx(flue_in2, rel=1e-3)
    res = report(kiln, built)
    assert res.firing.reached
    checks = {c.name: c for c in res.checks}
    if "Exit flues" in checks:
        assert checks["Exit flues"].verdict == "agrees"
    assert checks["Stacking space"].verdict == "agrees"
