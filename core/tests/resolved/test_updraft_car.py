"""The resolved updraft car kiln: Olsen's 50 cu ft car kiln against what is known of it.

The kit as its maker sells it: the maker's page prints the outside (5 ft wide, 6 ft front to
back, 6½ ft tall), the shelves' layout, the gas and the shipping weights, and the book the exit
flues' 90 sq in (The Kiln Book, 4th ed., p.174). The front is the owner's reading of the book's
photograph, Fig. 6-61, fitted to those sizes; the walls are Table 1-12's with the maker's
20-class backup brick. docs/modeling/olsen-50-car-figures.md records them.
"""

from __future__ import annotations

import json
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
from kilndesigner.resolved.firing import Backing, Region
from kilndesigner.resolved.solid import overlaps, pieces
from kilndesigner.resolved.updraft_car import (
    CarGeometry,
    CarSolid,
    UpdraftCarKiln,
    build,
    frame_members,
)
from kilndesigner.resolved.updraft_car_drawing import draw
from kilndesigner.resolved.updraft_report import (
    UpdraftReport,
    brick_weight,
    flue_rule,
    heat_chart,
    kit_checks,
    pressure_text,
    report,
    wall_checks,
)
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.heat import draft
from kilndesigner.v2.heat.burners import BurnerError

DESIGN = Path(__file__).parents[3] / "examples" / "resolved" / "olsen-50-car.yaml"
IN = 0.0254
IN3 = IN**3
FT3 = 0.3048**3
BTU_HR = 0.29307107
IN_WC = 249.0889
PSI = 6894.757293168361
BTU_FT2_HR = 3.15459075
BTU_FT2 = 11356.5267
COURSE = 2.625  # in: a 2½ in brick and its ⅛ in joint
SPRING = 19 * COURSE  # in: the door arch's springing, the first course to pass the setting
HEIGHT = 20 * COURSE  # in: the chamber arch's springing
DEPTH = 53.0  # in: what the maker's 6 ft leaves between the back wall and the front wall
OPEN = 36.5  # in: four 9 in bricks and their joints
LEDGE = 4.5  # in: the hearth each side of the car
WIDE = OPEN + 2 * LEDGE  # in: the chamber
OUT = WIDE + 14  # in: the brick's outside; the posts' ¼ in each side make the maker's 5 ft
REVEAL = 4.5  # in: the front wall
EXTENSION = 2.5  # in: the door's extension, across the kiln
STAND = 10.5  # in: the floor's underside over the ground
RISE = WIDE / 8  # in: 1½ in to the foot
DOOR_RISE = OPEN / 8
TOP = HEIGHT + RISE + 7  # in: the springing, the rise, the arch and its backup
FRONT = SPRING + DOOR_RISE + 9  # in: the door arch's springing, its rise and its ring
DOOR_RADIUS = ((OPEN / 2) ** 2 + DOOR_RISE**2) / (2 * DOOR_RISE)
RATE = "Btu/hr/ft**3"


def variant(**changes: Any) -> UpdraftCarKiln:
    """The Olsen 50 with values changed: 'arch__rise' to a new value."""
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    for path, new in changes.items():
        section, key = path.split("__")
        data[section][key] = {"value": new, "choice": "a test's value"}
    return UpdraftCarKiln.model_validate(data)


def segment(span: float, rise: float) -> float:
    """The area between a chord and its arc (the units of the span, squared)."""
    r = (span**2 / 4 + rise**2) / (2 * rise)
    t = math.asin(span / (2 * r))
    return r**2 * (t - math.sin(t) * math.cos(t))


@pytest.fixture(scope="module")
def kiln() -> UpdraftCarKiln:
    return variant()


@pytest.fixture(scope="module")
def solid(kiln: UpdraftCarKiln) -> CarSolid:
    return build(kiln)


def test_every_value_is_from_a_source_or_a_labelled_choice(kiln: UpdraftCarKiln) -> None:
    values = kiln.values()
    assert len(values) == 71
    assert all((v.source is None) != (v.choice is None) for _, v in values)
    chosen = {path for path, _ in kiln.choices()}
    assert len(chosen) == 48
    # Olsen's frame sizes are for a smaller kiln, so here they are choices; the burner's size is
    # a retailer's
    assert {"frame.corner", "frame.stand", "burners.tip_below", "burners.manifold"} <= chosen
    assert not chosen & {"burners.length", "burners.head"}
    # No burner is printed for the 50, and the gas is the customer's choice
    assert {"burners.model", "burners.fuel", "burners.per_side"} <= chosen
    # The owner's reading of the photograph, Table 1-12 and the maker's page are sources
    assert not chosen & {"opening.width", "chamber.wall", "chamber.backup", "setting.depth"}
    assert "rating.cone" not in chosen
    assert not [p for p in chosen if p.startswith("printed.")]
    # No firing rate: full fire is every burner at its published rating
    assert kiln.burners.firing_rate is None
    # The chamber's size is worked from the maker's outside, which is a check, so it is chosen;
    # the maker's K-20 backup brick has no data sheet, so the brick standing for it is too
    assert {"chamber.width", "chamber.depth", "chamber.backup_material"} <= chosen
    # What neither shows is chosen
    assert {"chamber.height", "opening.reveal", "flues.count"} <= chosen
    # What is measured on a photograph without dimensions is a choice too
    assert {"opening.height", "opening.rise", "opening.ring", "opening.skew"} <= chosen


def test_a_source_must_be_in_the_file() -> None:
    data = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["opening"]["width"]["source"] = "nowhere"
    with pytest.raises(ValidationError, match=r"opening\.width: source 'nowhere'"):
        UpdraftCarKiln.model_validate(data)


def test_the_materials_are_in_the_library(kiln: UpdraftCarKiln) -> None:
    held = {m.id for m in library.materials().values()}
    named = {v.text() for path, v in kiln.values() if path.endswith("material")}
    assert named <= held
    assert {"ifb-k26", "ifb-bnz20"} <= named  # Table 1-12's hot face, the maker's backup class
    # BNZ-20 as its sheet prints it (ifb-20-class.md), but for the limit: the class's 2000 °F
    backup = library.material("ifb-bnz20")
    density = parse_quantity(backup.density, "[mass] / [length] ** 3")
    assert si(density, "kg/m**3") == pytest.approx(577)
    limit = backup.max_service_temperature
    assert limit is not None
    assert si(limit, "K") == pytest.approx((2000 - 32) / 1.8 + 273.15)
    at_1000f = (1000 - 32) / 1.8 + 273.15
    assert backup.k.k(at_1000f) == pytest.approx(1.2 * 0.1442279, rel=1e-4)  # Btu·in/ft²·h·°F


def test_the_geometry_is_the_makers_kit(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    # The maker's 5 ft: the 36½ in car, 4½ in a side, 7 in walls and the posts' ¼ in of steel
    assert g.ledge / IN == pytest.approx(LEDGE)
    assert g.outside_width / IN == pytest.approx(OUT)
    assert g.frame_width / IN == pytest.approx(60)
    # From the opening to the outside is 11½ in: 9 in of bare jamb, as the photograph shows,
    # and the side wall's 2½ in of backup, which is what the door's extension covers
    assert (g.outside_width / 2 - g.half_opening) / IN == pytest.approx(9 + EXTENSION)
    assert g.extension == pytest.approx(g.backup)
    assert g.top / IN == pytest.approx(TOP)
    assert g.bottom / IN == pytest.approx(-7)
    # The maker's 6 ft with the door closed: the back wall, the chamber, the front wall, the door
    assert (g.back - g.front) / IN == pytest.approx(7 + DEPTH + REVEAL + 7)
    assert g.frame_depth / IN == pytest.approx(72)
    # The maker's 6½ ft is not met: this front and a burner under the floor stand 5 in over it
    assert g.frame_height / IN == pytest.approx(STAND + 7 + FRONT + 2)
    assert g.frame_height / IN == pytest.approx(78 + 4.94, abs=0.01)
    # The springings are whole courses of 2½ in brick with a ⅛ in joint
    assert g.opening_height / IN == pytest.approx(SPRING)
    assert g.height / IN == pytest.approx(HEIGHT)
    # The chamber's arch springs higher than the door's and its crown is higher
    assert g.curve.inside(0.0) / IN == pytest.approx(HEIGHT + RISE)
    assert g.door_curve.inside(0.0) / IN == pytest.approx(SPRING + DOOR_RISE)
    assert g.curve.inside(g.half) == pytest.approx(g.height)
    # The front wall's top is the door arch's ring's; the chamber arch's backup mounds over it
    assert g.front_top / IN == pytest.approx(FRONT)
    assert g.curve.inside(0.0) < g.front_top < g.top
    # The skewback's heel is on the wall
    assert g.toe[0] / IN == pytest.approx(WIDE / 2 + 2.5)
    assert g.half < g.heel[0] < g.outside_width / 2


def test_the_door_arch_is_olsens_number_one_arch(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    c = g.door_curve
    assert g.opening_rise / g.opening == pytest.approx(1.5 / 12)  # 1½ in to the foot (p.170)
    assert c.radius / IN == pytest.approx(DOOR_RADIUS)
    # The seat runs from the opening's top corner along the arch's own joint there: 28.1° from
    # plumb, 9 in long, to the ring's outside
    assert math.degrees(c.half_angle) == pytest.approx(28.1, abs=0.05)
    x, z = g.ring_corner
    assert math.atan2(x - g.half_opening, z - g.opening_height) == pytest.approx(g.door_skew)
    assert math.hypot(x - g.half_opening, z - g.opening_height) / IN == pytest.approx(9, abs=0.01)
    assert math.hypot(x, z - c.centre) == pytest.approx(c.radius + g.ring)
    assert g.half_opening < x < g.outside_width / 2
    # Nineteen 2½ in arch bricks, as counted on the photograph, go round the ring's outside
    outside = 2 * c.half_angle * (c.radius + g.ring) / IN
    assert outside / 19 == pytest.approx(2.5, abs=0.1)


def test_the_model_meets_what_olsen_prints(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    flues = kiln.printed.exit_flue_area
    stacking = kiln.printed.stacking
    assert flues is not None
    assert stacking is not None
    assert g.flue_area / IN**2 == pytest.approx(90)  # p.174
    assert flues.value == "90 in**2"
    assert g.setting_volume / FT3 == pytest.approx(50, abs=0.2)
    assert stacking.value == "50 ft**3"
    # The maker's six shelves, three abreast and two deep, on the owner's 36½ in car
    assert (g.setting_width / IN, g.setting_depth / IN) == pytest.approx((36.5, 48))
    assert g.setting_height < g.opening_height
    assert (g.opening_height - g.setting_height) / IN < COURSE  # the first course that passes it
    throat = (OPEN * SPRING + segment(OPEN, DOOR_RISE)) * REVEAL
    chamber = (WIDE * HEIGHT + segment(WIDE, RISE)) * DEPTH
    assert g.chamber_volume / IN3 == pytest.approx(chamber + throat)


def test_the_burner_ports_stand_closer_than_olsens_spacing(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    rows = [y / IN for y in g.port_rows]
    assert rows[0] == pytest.approx(2)
    assert rows[-1] == pytest.approx(DEPTH - 2)
    assert len(rows) == 7
    # Seven in 53 in: 8⅙ in apart, under Olsen's 9 to 12 in (p.171); the report says so
    assert rows[1] - rows[0] == pytest.approx(49 / 6)
    assert g.port_pitch / IN == pytest.approx(49 / 6)
    assert g.port_x / IN == pytest.approx(OPEN / 2 + LEDGE / 2)
    # Fourteen 2½ in ports: the inlet the 90 sq in of exit is 31 % larger than (p.174)
    assert g.port_area / IN**2 == pytest.approx(14 * math.pi * 1.25**2)
    assert g.flue_area / g.port_area == pytest.approx(1.31, abs=0.005)
    pitch = DEPTH / 4
    assert [y / IN for y in g.flue_rows] == pytest.approx([(i + 0.5) * pitch for i in range(4)])
    one = CarGeometry.of(variant(burners__per_side=1))
    assert one.port_rows == pytest.approx((g.depth / 2,))
    assert one.port_pitch == 0.0


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"arch__rise": "0 in"}, "rises more than nothing"),
        ({"opening__rise": "20 in"}, "rises more than nothing"),
        ({"opening__width": "45.5 in"}, "narrower than the chamber"),
        ({"chamber__height": "49 in"}, "spring higher and rise more"),
        ({"opening__skew": 20}, "can't be steeper than the arch's own joint"),
        ({"opening__skew": 80, "opening__ring": "14 in"}, "spreads wider than the kiln's face"),
        ({"chamber__height": "60 in"}, "stand as high as the chamber arch's inside"),
        ({"arch__lip": "0 in"}, "first brick must rest on the wall"),
        ({"arch__lip": "6 in"}, "skewback doesn't fit"),
        ({"door__extension": "20 in"}, "lapping the opening"),
        ({"setting__height": "52 in"}, "rides in on the car"),
        ({"burners__port_diameter": "9 in"}, "don't fit the hearth"),
        ({"burners__from_end": "1 in"}, "open into the chamber"),
        ({"flues__count": 14}, "don't fit along the crown"),
        ({"flues__width": "30 in"}, "key-brick row"),
    ],
)
def test_a_kiln_that_cannot_be_built_is_refused(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        CarGeometry.of(variant(**change))


@pytest.mark.geometry
def test_the_solid_is_the_brickwork(solid: CarSolid) -> None:
    # Coursed brickwork + radial arch voussoirs + 16 lengths of angle + 14 burners + 2 manifolds
    assert len(solid.parts) == len({p.name for p in solid.parts})
    assert len(solid.parts) > 200
    assert solid.count("wall") > 50
    assert solid.count("wall-backup") > 50
    assert solid.count("arch") >= 7
    assert solid.count("arch-backup") >= 7
    assert solid.count("face-arch") >= 7
    port = math.pi * 1.25**2
    tall, long = HEIGHT + 7, REVEAL + DEPTH + 7
    back = WIDE * tall + segment(WIDE, RISE)
    volumes = {
        # Two side walls from the face to the back, and the back wall up under the arch
        "wall": 2 * 4.5 * long * tall + back * 4.5,
        "wall-backup": 2 * 2.5 * long * tall + back * 2.5,
        # The car's deck from the face, and two hearths with seven ports each
        "floor": OPEN * (REVEAL + DEPTH) * 4.5 + 2 * (LEDGE * DEPTH - 7 * port) * 4.5,
        "floor-backup": OPEN * (REVEAL + DEPTH) * 2.5 + 2 * (LEDGE * DEPTH - 7 * port) * 2.5,
        # The door, less the ¼ in its back is relieved over the front left post's 3 in leg
        "door": ((OUT - EXTENSION) * 7 - 2.75 * 0.25) * (COURSE + FRONT),
        "extension": EXTENSION * 7 * (7 + FRONT),
        "damper": 9 * DEPTH * 1,
    }
    for kind, cubic_inches in volumes.items():
        assert solid.volume(kind) / IN3 == pytest.approx(cubic_inches, rel=1e-6), kind
    # The face arch: the 9 in ring between the seats, which are the joints at the springings
    # but for the 28.1° the file rounds them to (a sector of the outside circle less the
    # triangle centre, corner, seat's end, each side)
    g = solid.geometry
    outer, half = DOOR_RADIUS + 9, math.asin(OPEN / 2 / DOOR_RADIUS)
    x, z = g.ring_corner
    spread = math.atan2(x, z - g.door_curve.centre) - half
    beyond = outer**2 * spread / 2 - DOOR_RADIUS * outer * math.sin(spread) / 2
    ring = (half * (outer**2 - DOOR_RADIUS**2) + 2 * beyond) * REVEAL
    assert solid.volume("face-arch") / IN3 == pytest.approx(ring, rel=1e-6)
    # The two halves and the arch fill the front: the wall beside the opening, the wall across
    # the side walls' tops, and what stands over the opening's curve
    beside = 2 * LEDGE * REVEAL * tall + (OUT - OPEN) * REVEAL * (FRONT - HEIGHT)
    over = (OPEN * (FRONT - SPRING) - segment(OPEN, DOOR_RISE)) * REVEAL
    assert solid.count("front") >= 2
    assert (solid.volume("front") + solid.volume("face-arch")) / IN3 == pytest.approx(beside + over)


@pytest.mark.geometry
def test_the_arch_carries_the_flues_and_no_part_overlaps(solid: CarSolid) -> None:
    g = solid.geometry
    r = ((WIDE / 2) ** 2 + RISE**2) / (2 * RISE)
    skew = g.skew_angle
    # The hot ring between the skewbacks' faces, less its feet, which are cut level on the
    # walls (each the triangle centre, springing, toe less the inside circle's sector between
    # them), less four flues; the flues' curved ends are small
    half = math.asin(WIDE / 2 / r)
    foot = 2.5 * r * math.cos(half) / 2 - r**2 * (skew - half) / 2
    hot = (skew * ((r + 4.5) ** 2 - r**2) - 2 * foot) * (DEPTH + 7)
    assert solid.volume("arch") / IN3 == pytest.approx(hot - 4 * 4.5 * 5 * 4.5, rel=0.002)
    assert solid.volume("arch") > solid.volume("arch-backup") > 0
    assert solid.count("skewback") == 2
    # Brick, steel, burners and manifolds: no two parts in the same place
    assert overlaps(solid) == []
    # The maker's 5 ft by 6 ft is met over the posts; over everything the kiln is wider by the
    # skewback braces' 2 in legs each side, less the posts' ¼ in, and deeper by the back top
    # tie's. The solid's own extent is what the model says, and no more
    g = solid.geometry
    box = solid.compound.bounding_box()
    assert g.overall_width / IN == pytest.approx(60 + 2 * 1.75)
    assert g.overall_depth / IN == pytest.approx(72 + 1.75)
    assert pytest.approx(g.overall_width) == (box.max.X - box.min.X) / 1000
    assert pytest.approx(g.overall_depth) == (box.max.Y - box.min.Y) / 1000


# The steel, the burners and the manifolds


def test_an_angle_is_read_by_its_name() -> None:
    post = steel.angle("L3x3x1/4")
    # AISC: 4.90 lb/ft (kiln-hardware.md §4.7.1)
    assert (post.leg / IN, post.thickness / IN) == pytest.approx((3, 0.25))
    assert post.weight / steel.LB_PER_FT == pytest.approx(4.90)
    assert post.at_least(steel.angle("L2x2x1/4"))
    assert post.at_least(steel.angle("L3x3x3/16"))
    assert not post.at_least(steel.angle("L4x4x1/4"))  # a shorter leg
    assert not post.at_least(steel.angle("L3x3x3/8"))  # a thinner one
    with pytest.raises(ValueError, match="no angle 'L9x9x9'; the sections held are: L2x2x3/16"):
        steel.angle("L9x9x9")


@pytest.mark.geometry
@pytest.mark.parametrize(
    ("axis", "legs", "low", "high"),
    [
        ("z", (1, 1), (0, 0, 0), (3, 3, 40)),
        ("z", (-1, 1), (-3, 0, 0), (0, 3, 40)),
        ("y", (1, -1), (0, 0, -3), (3, 40, 0)),
        ("x", (-1, -1), (0, -3, -3), (40, 0, 0)),
    ],
)
def test_a_member_is_an_angle_laid_along_an_axis(
    axis: steel.Axis, legs: tuple[int, int], low: tuple[int, ...], high: tuple[int, ...]
) -> None:
    section = steel.angle("L3x3x1/4")
    member = steel.Member("post", "corner", section, (0.0, 0.0, 0.0), axis, 40 * IN, legs)
    # Two legs less the corner they share, by the length
    assert member.solid.volume / 1000**3 / IN3 == pytest.approx((2 * 3 * 0.25 - 0.25**2) * 40)
    box = member.solid.bounding_box()
    assert pytest.approx([v * IN * 1000 for v in low]) == (box.min.X, box.min.Y, box.min.Z)
    assert pytest.approx([v * IN * 1000 for v in high]) == (box.max.X, box.max.Y, box.max.Z)
    assert member.weight == pytest.approx(4.90 * 40 / 12 * 0.45359237)
    assert steel.weight((member, member)) == pytest.approx(2 * member.weight)


def test_the_frame_is_olsens_layout_round_this_kiln(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    members = frame_members(g)
    assert len(members) == 16
    roles = [m.role for m in members]
    # Fig. 6-69: four corner braces and ties between them. The front has only its top tie, as
    # the car rolls out below; the skewback braces run along the sides
    assert {r: roles.count(r) for r in dict.fromkeys(roles)} == {
        "corner": 4,
        "top tie": 4,
        "floor perimeter": 3,
        "bottom tie": 3,
        "skewback brace": 2,
    }
    by_name = {m.name: m for m in members if isinstance(m, steel.Member)}
    # The frame stands the floor 10½ in off the ground and tops out 2 in over the front wall,
    # where Fig. 6-61 shows an angle across the face
    assert g.ground / IN == pytest.approx(-7 - STAND)
    assert g.frame_top / IN == pytest.approx(FRONT + 2)
    post = by_name["back right post"]
    assert post.length / IN == pytest.approx(FRONT + 2 + 7 + STAND)
    assert post.section.name == "L3x3x1/4"
    # Every post wraps a corner of the brick, its heel ¼ in outside it: the front left one the
    # corner of the face, behind the door (the patent's frame), the front right one the door's
    # extension
    out, t = OUT / 2 * IN, 0.25 * IN
    assert by_name["front left post"].heel == pytest.approx((-out - t, g.face - t, g.ground))
    assert by_name["front left post"].legs == (1, 1)
    assert by_name["front right post"].heel == pytest.approx((out + t, g.front - t, g.ground))
    # A side's members run between the posts' legs on that face: on the right from the door's
    # extension, on the left from the face
    right, left = by_name["right top tie"], by_name["left top tie"]
    assert right.length / IN == pytest.approx((7 + REVEAL + DEPTH + 7) - 2 * 2.75)
    assert left.length / IN == pytest.approx((REVEAL + DEPTH + 7) - 2 * 2.75)
    assert by_name["right skewback brace"].heel[2] / IN == pytest.approx(HEIGHT)
    assert by_name["left floor angle"].heel[2] / IN == pytest.approx(-7.25)  # under the brick
    assert by_name["back bottom tie"].heel[2] == pytest.approx(g.ground)
    # The front top tie stands on the front wall's top, from the left post (at the brick's
    # edge) to the level leg of the right side's tie, 1¾ in inside the other edge
    front = by_name["front top tie"]
    assert front.heel == pytest.approx((-OUT / 2 * IN, g.face, g.front_top))
    assert front.length / IN == pytest.approx(OUT - 1.75)
    assert by_name["back top tie"].length / IN == pytest.approx(OUT - 2 * 2.75)
    # By hand, in inches at AISC's lb/ft. The sides' members are 66 in on the right and 59 in
    # on the left; the back's 54 in, but 52 in for the floor angle between the 4 in side ones
    posts = 4 * (FRONT + 2 + 7 + STAND) * 4.90
    twos = ((57.75 + 54 + 66 + 59) + (54 + 66 + 59) + (66 + 59)) * 3.19
    floor = (52 + 66 + 59) * 6.60
    by_hand = (posts + twos + floor) / 12
    assert steel.weight(members) / 0.45359237 == pytest.approx(by_hand, rel=1e-4)
    assert by_hand == pytest.approx(376.6, abs=0.5)  # lb


@pytest.mark.geometry
def test_every_frame_member_is_joined_to_the_rest(kiln: UpdraftCarKiln) -> None:
    """A member that touches no other steel is a mistake in the layout, whatever it rests on."""
    members = frame_members(CarGeometry.of(kiln))
    assert pieces([m.solid for m in members]) == [list(range(len(members)))]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"frame__stand": "10 in"}, "stand the floor high enough for a burner"),
        ({"burners__head": "9 in"}, "burners don't fit under the hearth"),
        ({"frame__corner": "L3x3"}, "no angle 'L3x3'"),
    ],
)
def test_hardware_that_cannot_be_fitted_is_refused(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        CarGeometry.of(variant(**change))


@pytest.mark.geometry
def test_the_steel_and_the_burners_are_parts_of_the_solid(solid: CarSolid) -> None:
    g = solid.geometry
    assert (solid.count("steel"), solid.count("burner"), solid.count("manifold")) == (16, 14, 2)
    by_section = sum(
        (2 * m.section.leg * m.section.thickness - m.section.thickness**2) * m.length
        for m in frame_members(g)
        if isinstance(m, steel.Member)
    )
    assert solid.volume("steel") == pytest.approx(by_section, rel=1e-6)
    # An MR-750 under each port, 8 in long and 2½ in across, its tip 1 in below the hearth
    assert solid.volume("burner") / IN3 == pytest.approx(14 * math.pi * 1.25**2 * 8)
    burner = next(p for p in solid.parts if p.name == "left burner 1")
    box = burner.solid.bounding_box()
    assert pytest.approx((-16, -8)) == (box.min.Z / 1000 / IN, box.max.Z / 1000 / IN)
    assert pytest.approx(-g.port_x) == (box.min.X + box.max.X) / 2 / 1000
    assert burner.material == "GACO MR750"
    # A 1¼ in square manifold under each row, from 1¼ in before the first burner to past the last
    assert solid.volume("manifold") / IN3 == pytest.approx(2 * 1.25**2 * (49 + 2.5))
    everything = solid.compound.bounding_box()
    assert pytest.approx(g.ground) == everything.min.Z / 1000


# The heat


def unsourced() -> str:
    """A library material no source gives a specific heat for."""
    return next(m.id for m in library.materials().values() if m.specific_heat is None)


def test_a_file_is_read_as_an_updraft_car_kiln() -> None:
    assert isinstance(load(DESIGN), UpdraftCarKiln)


def test_the_shell_is_six_regions_with_their_layers(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    regions = {r.name: r for r in heat.regions(kiln)}
    assert list(regions) == ["side walls", "back wall", "front wall", "door", "arch", "floor"]
    wall, front = 7 * IN, 11.5 * IN  # Table 1-12's wall; the 4½ in front wall and the 7 in door
    section = g.width * g.height + segment(WIDE, RISE) * IN**2
    opening = (OPEN * SPRING + segment(OPEN, DOOR_RISE)) * IN**2
    assert g.section_area == pytest.approx(section)
    assert g.opening_area == pytest.approx(opening)
    # Each hot face is the chamber's own; each outside face reaches the outside corners
    sides = regions["side walls"]
    assert sides.area(0.0) == pytest.approx(2 * g.depth * g.height)
    assert sides.area(wall) == pytest.approx(2 * (g.depth + wall + front) * (g.height + 2 * wall))
    assert regions["back wall"].area(0.0) == pytest.approx(section)
    assert regions["back wall"].area(wall) == pytest.approx(
        g.outside_width * (g.height + 2 * wall) + segment(WIDE, RISE) * IN**2
    )
    # The front wall stands beside the opening, with the door's 7 in closed on its face (the
    # strip of the walls' brick at the right, the door's extension, is counted as door)
    assert regions["front wall"].area(0.0) == pytest.approx(section - opening)
    assert regions["front wall"].depth == pytest.approx(front)
    assert [(b.material.id, b.thickness) for b in regions["front wall"].behind] == [
        ("ifb-k26", pytest.approx(7 * IN))
    ]
    # The door over the opening: its own thickness, straight through
    door = regions["door"]
    assert (door.area(0.0), door.area(door.depth)) == pytest.approx((opening, opening))
    assert door.behind == ()
    assert door.depth == pytest.approx(7 * IN)
    assert regions["arch"].area(0.0) == pytest.approx(g.arch_length * g.depth)
    assert regions["floor"].area(0.0) == pytest.approx(g.width * g.depth)
    assert regions["floor"].area(wall) == pytest.approx(g.outside_width * (g.depth + wall + front))
    # Table 1-12's build-up, 4½ in of K-26 with 2½ in behind it: the maker's 20-class backup
    for name in ("side walls", "back wall", "arch", "floor"):
        region = regions[name]
        assert (region.material.id, region.thickness) == ("ifb-k26", pytest.approx(4.5 * IN))
        assert [(b.material.id, b.thickness) for b in region.behind] == [
            ("ifb-bnz20", pytest.approx(2.5 * IN))
        ]
        assert [s.thickness for s in region.slabs] == pytest.approx([4.5 * IN, 2.5 * IN])
        assert len(region.layers) == 2
    assert [s.name for s in sides.slabs] == ["side walls: ifb-k26", "side walls: ifb-bnz20"]
    assert [s.name for s in door.slabs] == ["door"]


def test_a_layer_with_no_specific_heat_cannot_be_fired() -> None:
    k26 = library.material("ifb-k26")
    bare = library.material(unsourced())
    surface = StillAirSurface("vertical", 1.0, 0.9)
    region = Region("wall", k26, 0.1, lambda x: 1.0, surface, (Backing(bare, 0.05),))
    assert len(region.slabs) == 2  # the steady loss needs only its conductivity
    with pytest.raises(ValueError, match=f"{bare.id} has no sourced specific heat"):
        _ = region.layers
    with pytest.raises(ValueError, match="so the heat it holds isn't worked"):
        heat.wall_sample(variant(chamber__backup_material=bare.id), 1500.0)


def test_the_steady_loss_by_hand(kiln: UpdraftCarKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    loss = heat.steady_loss(kiln, rating)
    assert loss.total == pytest.approx(sum(r.heat_flow for r in loss.parts.values()))
    assert loss.total == pytest.approx(18_824, rel=0.01)
    assert heat.steady_loss(kiln, rating - 300).total < loss.total
    regions = {r.name: r for r in heat.regions(kiln)}
    # The door: one layer, the same area all through, so Fourier's law with the exact ∫k dT
    door, part = regions["door"], loss.parts["door"]
    by_hand = door.area(0.0) * door.material.k.integral(part.surface, rating) / door.thickness
    assert part.heat_flow == pytest.approx(by_hand, rel=1e-6)
    assert part.interfaces == ()
    # The back wall: the same heat crosses both layers, Q ∫dx/A = ∫k dT in each
    back, wall = regions["back wall"], loss.parts["back wall"]
    (between,) = wall.interfaces
    steps = 400

    def resistance(x0: float, x1: float) -> float:
        dx = (x1 - x0) / steps
        return sum(dx / back.area(x0 + (i + 0.5) * dx) for i in range(steps))

    k26, k20 = back.material.k, back.behind[0].material.k
    hot_layer = wall.heat_flow * resistance(0.0, back.thickness)
    backup = wall.heat_flow * resistance(back.thickness, back.depth)
    assert hot_layer == pytest.approx(k26.integral(between, rating), rel=1e-3)
    assert backup == pytest.approx(k20.integral(wall.surface, between), rel=1e-3)
    assert wall.surface < between < rating
    # 11½ in of front wall and door lose less through each square metre of outside face than
    # the 7 in door alone, and that face is cooler
    front = loss.parts["front wall"]
    assert front.heat_flow / front.outside_area < part.heat_flow / part.outside_area
    assert front.surface < part.surface


def test_the_wall_against_olsens_table(kiln: UpdraftCarKiln) -> None:
    """Table 1-12 (p.39): 4½ in K-26 and 2½ in K-23 at a 2350 °F hot face: a 227 °F cold face,
    360.19 BTU/ft²·h lost, 8,674.6 BTU/ft² stored. The model's wall, K-26 on Morgan's current
    sheet backed by a 20-class brick that conducts like K-23, loses a quarter more
    (kiln-reference.md §5; with K-23 behind it the model's wall lost 449)."""
    printed = kiln.printed.wall_hot_face
    assert printed is not None
    hot = printed.kelvin()
    sample = heat.wall_sample(kiln, hot)
    assert sample.hot_face == pytest.approx((2350 - 32) / 1.8 + 273.15)
    assert sample.loss / BTU_FT2_HR == pytest.approx(452.4, abs=2)
    assert (sample.cold_face - 273.15) * 1.8 + 32 == pytest.approx(247, abs=1.5)
    assert sample.stored / BTU_FT2 == pytest.approx(9480, rel=0.01)
    as_tabled = heat.wall_sample(variant(chamber__backup_material="ifb-k23"), hot)
    assert as_tabled.loss / BTU_FT2_HR == pytest.approx(449.3, abs=2)
    assert sample.cold_face < sample.interface < hot
    # The heat held, by hand: each layer at the mean of its faces, which a k that rises with
    # temperature bends a little upward
    room = kiln.site.ambient.kelvin()
    c = 1210.0  # J/(kg·K), the library's one figure for a 26-class brick
    flat = c * (
        657 * 4.5 * IN * ((hot + sample.interface) / 2 - room)
        + 577 * 2.5 * IN * ((sample.interface + sample.cold_face) / 2 - room)
    )
    assert flat < sample.stored < 1.03 * flat


def test_the_burners_against_their_published_ratings(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    burners = heat.burners(kiln)
    assert (burners.model, burners.count) == ("GACO MR750", 14)
    assert heat.burner_count(kiln) == 14
    # No firing rate in the file: full fire is fourteen burners at their published rating,
    # 75,000 BTU/hr at 8 in w.c. (p.222), which is the maker's 1,050,000 BTU
    assert heat.design_input(kiln) / BTU_HR == pytest.approx(14 * 75_000)
    assert burners.each / BTU_HR == pytest.approx(75_000)
    assert burners.pressure / IN_WC == pytest.approx(8, rel=1e-4)
    assert burners.most / BTU_HR == pytest.approx(75_000 * math.sqrt(11 / 8), rel=1e-3)
    assert burners.most_pressure / IN_WC == pytest.approx(11, rel=1e-3)
    assert "Olsen p.222" in burners.basis
    # A design that gives a rate fires at it over the chamber, and the input goes as the square
    # root of the pressure: Olsen's Rule 1 here asks each burner for less than its rating
    ruled = variant(burners__firing_rate=f"10000 {RATE}")
    assert heat.design_input(ruled) / BTU_HR == pytest.approx(10_000 * g.chamber_volume / FT3)
    less = heat.burners(ruled)
    assert less.each == pytest.approx(heat.design_input(ruled) / 14)
    assert less.pressure / IN_WC == pytest.approx(8 * (less.each / BTU_HR / 75_000) ** 2, rel=1e-4)
    assert less.pressure < burners.pressure
    # Twelve at 13,000 BTU a cubic foot would each need more than low pressure gives
    with pytest.raises(ValueError, match=r"would have to give 90,\d+ BTU/hr, more than 87,945"):
        heat.burners(variant(burners__per_side=6, burners__firing_rate=f"13000 {RATE}"))
    with pytest.raises(BurnerError, match="no published ratings for 'Acme 9'"):
        heat.burners(variant(burners__model="Acme 9"))
    # A burner with no rating on natural gas: nothing to fire at, with a rate or without
    with pytest.raises(ValueError, match="Ransome B3: no rating on natural gas is published"):
        heat.burners(variant(burners__model="Ransome B3", burners__firing_rate=f"10000 {RATE}"))
    with pytest.raises(ValueError, match="Ransome B3 has one published rating only on natural"):
        heat.burners(variant(burners__model="Ransome B3"))
    with pytest.raises(ValueError, match="no fuel 'wood'"):
        heat.flame(variant(burners__fuel="wood"))


def test_burners_on_propane_keep_to_their_published_curve(kiln: UpdraftCarKiln) -> None:
    # On propane a burner's ratings are a range of pressures, so the design must give a rate
    with pytest.raises(ValueError, match=r"on another gas the design must give burners\.firing"):
        heat.burners(variant(burners__fuel="propane"))
    # The MR-750's propane ratings on one orifice run from 76,840 BTU/hr at 2 psi to 243,150 at 20
    propane = {"burners__fuel": "propane", "burners__firing_rate": f"12000 {RATE}"}
    volume = CarGeometry.of(kiln).chamber_volume / FT3
    twelve = heat.burners(variant(**propane, burners__per_side=6))
    assert twelve.each / BTU_HR == pytest.approx(12_000 * volume / 12)
    assert 2 < twelve.pressure / PSI < 5
    assert twelve.most / BTU_HR == pytest.approx(243_150)
    assert twelve.most_pressure / PSI == pytest.approx(20)
    assert pressure_text(twelve.pressure).endswith(" psi")
    assert pressure_text(8 * IN_WC) == "8.0 in w.c."
    with pytest.raises(ValueError, match="below its published propane ratings"):
        heat.burners(variant(**propane))
    with pytest.raises(ValueError, match="more than 243,150, the most its ratings cover"):
        heat.burners(variant(**propane, burners__per_side=1))
    assert heat.flame(variant(**propane, burners__per_side=6)).products.fuel.name == "propane"


def test_the_flame_keeps_less_the_hotter_the_gases_leave(kiln: UpdraftCarKiln) -> None:
    flame = heat.flame(kiln)
    assert flame.gross == pytest.approx(heat.design_input(kiln))
    assert flame.gross / BTU_HR == pytest.approx(1_050_000)
    assert flame.fuel_rate * flame.products.fuel.hhv == pytest.approx(flame.gross)
    assert flame.products.fuel.name == "natural gas (methane)"
    rating = kiln.rating.temperature.kelvin()
    shares = [flame.available(t) for t in (298.15, 800.0, 1200.0, rating)]
    assert shares == sorted(shares, reverse=True)
    assert flame.available(rating) == pytest.approx(0.325, abs=0.01)


def test_the_exit_flue_rule_has_a_gap_between_forty_and_fifty_cubic_feet() -> None:
    # Olsen: equal to the inlet or slightly under up to 40 cu ft of stacking, about 20 % larger
    # from 50 (pp.173-174). The 50's 90 sq in over fourteen 2½ in ports is 31 % larger
    assert flue_rule(CarGeometry.of(variant())).verdict == "agrees"
    between = flue_rule(CarGeometry.of(variant(setting__height="44 in")))  # 45 cu ft
    assert (between.printed, between.model, between.verdict) == (
        "no rule printed",
        "31 % larger",
        "note",
    )
    small = flue_rule(CarGeometry.of(variant(setting__height="36 in")))  # 37 cu ft
    assert (small.printed, small.verdict) == ("-10 to 0 % larger", "differs")


@pytest.mark.geometry
def test_the_kit_is_weighed_and_measured_against_its_makers_page(
    kiln: UpdraftCarKiln, solid: CarSolid
) -> None:
    # The brick by hand: each kind's volume at its maker's density; the damper slab is a shelf
    hot = ("wall", "floor", "front", "face-arch", "skewback", "arch", "extension", "door")
    cold = ("wall-backup", "floor-backup", "arch-backup")
    by_hand = 657 * sum(solid.volume(k) for k in hot) + 577 * sum(solid.volume(k) for k in cold)
    assert brick_weight(solid) == pytest.approx(by_hand)
    assert brick_weight(solid) / 0.45359237 == pytest.approx(3407, abs=5)  # lb
    checks = {c.name: c for c in kit_checks(kiln, solid, heat.design_input(kiln))}
    assert list(checks) == [
        "Outside width",
        "Outside, front to back",
        "Outside height",
        "Setting's width",
        "Gas at full fire",
        "Insulating brick",
        "Frame, burners and the rest",
    ]
    assert checks["Outside height"].model == "82.94 in"
    assert checks["Insulating brick"].printed == "about 4,000 lb"
    # A design that gives a firing rate is held to the maker's gas all the same
    ruled = variant(burners__firing_rate=f"10000 {RATE}")
    gas = {c.name: c for c in kit_checks(ruled, solid, heat.design_input(ruled))}[
        "Gas at full fire"
    ]
    over_the_chamber = 10_000 * solid.geometry.chamber_volume / FT3
    assert (gas.model, gas.verdict) == (f"{over_the_chamber:,.0f} BTU/hr", "differs")
    assert gas.note == "-20.3%. The model's is the design's firing rate over the chamber."
    # And one that prints the shelves' depth is checked on it
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["printed"] = {"setting_depth": {"value": "48 in", "source": "kits-page"}}
    deep = kit_checks(UpdraftCarKiln.model_validate(data), solid, 0.0)
    assert [(c.name, c.verdict) for c in deep] == [("Setting's depth", "agrees")]


def test_only_the_printed_wall_figures_are_checked() -> None:
    """A source that prints the hot face and nothing measured at it gives nothing to check."""
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["printed"] = {"wall_hot_face": data["printed"]["wall_hot_face"]}
    bare = UpdraftCarKiln.model_validate(data)
    sample = heat.wall_sample(bare, 1500.0)
    assert wall_checks(bare, sample) == []
    full = wall_checks(variant(), sample)
    assert [c.name.split(" at ")[0] for c in full] == [
        "Wall's heat loss",
        "Wall's cold face",
        "Wall's stored heat",
    ]


# The gas's path


def test_the_gas_path_from_the_ports_to_the_exit_flues(kiln: UpdraftCarKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    path = way.gas_path(kiln, rating)
    flame = heat.flame(kiln)
    assert path.fuel == pytest.approx(flame.fuel_rate)
    assert path.air == pytest.approx(flame.fuel_rate * flame.products.air)
    assert path.gas == pytest.approx(path.fuel + path.air)
    assert path.air_ratio == pytest.approx(1.1)
    assert [leg.name for leg in path.legs] == [
        "into the burner ports",
        "burner ports, through the hearths",
        "out of the ports into the channel",
        "round the setting",
        "the floor up to the flues' tops",
        "into the exit flues",
        "exit flues, through the arch",
        "out of the flues",
    ]
    lift = sum(leg.buoyancy for leg in path.legs)
    loss = sum(leg.loss for leg in path.legs)
    assert path.surplus == pytest.approx(lift - loss)
    # The chamber is its own chimney: (ρ_room − ρ_gas) g H from the floor to the crown's outside
    rho_gas = flame.products.props(rating)[0]
    rho_room = 101_325 * 28.85 / (8314.46 * kiln.site.ambient.kelvin())
    assert lift == pytest.approx((rho_room - rho_gas) * 9.80665 * TOP * IN, rel=0.005)
    assert path.leg("the floor up to the flues' tops").buoyancy == pytest.approx(lift)
    # The air comes in cold through fourteen ports; all the products leave by four flues
    areas = {leg.name: leg.area / IN**2 for leg in path.legs}
    assert areas[way.PORTS] == pytest.approx(14 * math.pi * 1.25**2)
    assert areas[way.FLUES] == pytest.approx(90)
    assert areas[way.CLEARANCE] == pytest.approx(WIDE * DEPTH - OPEN * 48)
    for leg in path.legs:
        if leg.zone == "room":
            assert rho_room * leg.velocity * leg.area == pytest.approx(path.air, rel=0.005)
        elif leg.area:
            assert rho_gas * leg.velocity * leg.area == pytest.approx(path.gas)
    # With every burner at its rating the path loses a little more than the chamber lifts: the
    # draft alone carries just under full fire, and draws less air than the design burns with
    assert path.surplus == pytest.approx(-1.4, abs=0.3)
    assert path.carried == pytest.approx(0.96, abs=0.02)
    assert path.open_air_ratio == pytest.approx(1.05, abs=0.02)
    assert path.open_air_ratio < path.air_ratio
    # The four flues are most of what the path loses
    flues = sum(path.leg(n).loss for n in ("into the exit flues", way.FLUES, "out of the flues"))
    assert 0.75 * loss < flues < lift
    # A cooler chamber: denser gas, longer in the chamber, less lift
    cool = way.gas_path(kiln, 900.0)
    assert cool.residence > path.residence
    assert cool.leg("the floor up to the flues' tops").buoyancy < lift


def test_less_fire_or_more_flue_leaves_the_draft_something_over(kiln: UpdraftCarKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    base = way.gas_path(kiln, rating)
    # Rule 1's least, 7,000 BTU/cu ft/hr: the draft carries it all and draws air to spare
    less = way.gas_path(variant(burners__firing_rate=f"7000 {RATE}"), rating)
    assert less.surplus > 0 > base.surplus
    assert less.carried == 1.0
    assert less.open_air_ratio > less.air_ratio
    longer = way.gas_path(variant(flues__length="7 in"), rating)
    assert longer.surplus > 0
    # More air through the same flues: more to carry
    lean = way.gas_path(variant(burners__air_ratio=1.25), rating)
    assert lean.surplus < base.surplus
    # The share carried is where lift and loss meet
    route, flame = way.route(kiln), heat.flame(kiln)
    left = draft.pressure(
        route,
        base.carried * base.air,
        {"chamber": rating},
        flame.products,
        base.carried * base.fuel,
    )
    assert left == pytest.approx(0.0, abs=1e-6)


def test_the_flame_and_the_heat_it_gives_the_ware(kiln: UpdraftCarKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    path = way.gas_path(kiln, rating)
    # Methane in 10 % excess air: an adiabatic flame near 2140 K
    assert 2100 < path.flame_temperature < 2180
    # Round the setting the gas has 4½ in each side and 2½ in at each end to rise through
    assert path.clearance_velocity == pytest.approx(1.19, abs=0.05)
    assert 0.05 < path.gas_emissivity < 0.2
    assert path.radiation == pytest.approx(4 * path.gas_emissivity * 5.670374419e-8 * rating**3)
    assert path.radiation > 10 * path.convection


# The firing


@pytest.mark.slow
def test_the_firing_accounts_for_all_the_fuels_heat(kiln: UpdraftCarKiln) -> None:
    loaded = heat.fire(kiln)
    empty = heat.fire(kiln, loaded=False)
    assert loaded.reached
    assert empty.reached
    assert loaded.load_mass == pytest.approx((840 + 792) * 0.45359237)
    assert loaded.time_to_target is not None
    assert empty.time_to_target is not None
    assert loaded.time_to_target > empty.time_to_target
    assert loaded.time_to_target / 3600 == pytest.approx(2.43, abs=0.1)
    for run in (loaded, empty):
        for point in run.points[1:]:
            # The fuel's heat goes to the brick, the room, the load and the flues, nowhere else
            total = point.stored + point.lost + point.load + point.flue
            assert total == pytest.approx(run.power, rel=1e-6)
        temps = [p.chamber for p in run.points]
        assert temps == sorted(temps)
    assert loaded.points[-1].flue > loaded.points[10].flue
    assert all(p.load == 0.0 for p in empty.points)


# The report


@pytest.fixture(scope="module")
def result(kiln: UpdraftCarKiln, solid: CarSolid) -> UpdraftReport:
    return report(kiln, solid)


@pytest.mark.slow
@pytest.mark.geometry
def test_the_report_checks_the_model_against_the_book(
    kiln: UpdraftCarKiln, result: UpdraftReport
) -> None:
    assert {c.name: c.verdict for c in result.checks} == {
        "Exit flues": "agrees",
        "Stacking space": "agrees",
        # Table 1-12's wall, against the same wall on its maker's current data
        "Wall's heat loss at a 2350 °F hot face": "differs",
        "Wall's cold face at a 2350 °F hot face": "differs",
        "Wall's stored heat at a 2350 °F hot face": "agrees",
        # The maker's page. The plan and the gas are met
        "Outside width": "agrees",
        "Outside, front to back": "agrees",
        "Gas at full fire": "agrees",
        # 5 in over 6½ ft: a 49⅜ in setting under an arched door with a 9 in ring, over a floor
        # with burners under it
        "Outside height": "differs",
        "Setting's width": "differs",  # the owner's four bricks and joints against three shelves
        "Insulating brick": "differs",  # 15 % under the shipping weight
        "Frame, burners and the rest": "differs",  # the frame's angle alone is modelled
    }
    assert {c.name: c.verdict for c in result.rules} == {
        # Every burner at its rating is 12,550 BTU a cubic foot of chamber, over Rule 1's 10,000
        "Burner input for the chamber's size": "differs",
        "Burners against their ratings": "agrees",
        "Exit flues against the burner ports": "agrees",
        "Burner ports apart": "differs",  # seven in 53 in: 8⅙ in, under 9
        "End ports from the corners": "agrees",
        "Combustion space beside the setting": "agrees",  # 4½ in, the least
        "Circulation space at the setting's ends": "agrees",  # 2½ in, in 2 to 4½
        "Holds its rated temperature": "agrees",
        "Reaches cone 10": "agrees",
        # The 90 sq in of exit passes 96 % of full fire on the chamber's own draft
        "Draft carries the gases away": "differs",
        "Brick limit, walls": "agrees",
        "Brick limit, arch": "agrees",
        "Brick limit, floor": "agrees",
        "Brick limit, door": "agrees",
        "Brick limit, walls' backup": "agrees",
        "Brick limit, arch's backup": "agrees",
        "Brick limit, floor's backup": "agrees",
        # Olsen's least sizes (p.174), and his warning about heat under the floor (p.239)
        "Frame angle, corner": "agrees",
        "Frame angle, top tie": "agrees",
        "Frame angle, bottom tie": "agrees",
        "Frame angle, floor perimeter": "agrees",
        "Frame angle, skewback brace": "agrees",
        "Steel under the floor": "agrees",
    }
    data = json.loads(json.dumps(result.to_dict()))
    assert data["frame"]["weight_kg"] == pytest.approx(376.6 * 0.45359237, rel=1e-3)
    assert len(data["frame"]["members"]) == 16
    assert data["frame"]["members"][0]["section"] == "L3x3x1/4"
    assert data["name"] == "Olsen 50 cu ft updraft, car"
    assert data["geometry"]["chamber_volume_m3"] == pytest.approx(83.66 * FT3, rel=1e-3)
    assert data["geometry"]["exit_flue_area_m2"] == pytest.approx(90 * IN**2)
    assert data["geometry"]["frame_width_m"] == pytest.approx(60 * IN)
    assert data["geometry"]["frame_depth_m"] == pytest.approx(72 * IN)
    assert data["geometry"]["frame_height_m"] == pytest.approx(82.9375 * IN)
    assert data["steady_loss"]["total_W"] == pytest.approx(18_824, rel=0.01)
    assert len(data["steady_loss"]["between_layers_K"]["side walls"]) == 1
    assert data["steady_loss"]["between_layers_K"]["door"] == []
    assert data["wall_sample"]["loss"] / BTU_FT2_HR == pytest.approx(452.4, abs=2)
    assert data["burners"]["count"] == 14
    assert data["path"]["draft_left_over_Pa"] < 0
    assert data["path"]["share_of_full_fire_carried"] < 1
    assert data["path"]["legs"][0]["name"] == "into the burner ports"
    assert data["path_cold"]["chamber_K"] == pytest.approx(kiln.site.ambient.kelvin() + 100)
    assert data["flame"]["kept_share_at_rating"] == pytest.approx(0.325, abs=0.01)
    assert data["firing"]["reached"] is True
    assert len(data["choices"]) == 48
    text = result.markdown()
    assert "## The steel frame" in text
    assert "| corner | L3x3x1/4 | 4 | 27.6 ft | 135 lb |" in text
    assert "| total | | 16 |" in text
    assert "| no smaller than L4x4x1/4 | L4x4x1/4, 6.60 lb/ft | agrees |" in text
    assert "the floor's underside at 258 °F, the chamber at its rating | agrees |" in text
    assert "| Exit flues | 90 sq in | 90 sq in | agrees |" in text
    assert "| 360.2 BTU/ft²·h | 452.4 BTU/ft²·h | differs | +26%." in text
    assert "The model's wall is ifb-k26 backed by ifb-bnz20, each on its maker's" in text
    assert "| 227 °F | 247 °F | differs | +13% of its rise over the room." in text
    assert "| Outside width | 60 in | 60 in | agrees |" in text
    assert "| Outside, front to back | 72 in | 72 in | agrees |" in text
    assert "| Outside height | 78 in | 82.94 in | differs | +6.3%." in text
    assert "| Gas at full fire | 1,050,000 BTU/hr | 1,050,000 BTU/hr | agrees | +0.0%." in text
    assert "| Insulating brick | about 4,000 lb | 3,407 lb | differs | -15%." in text
    assert "| Frame, burners and the rest | about 1,250 lb | 377 lb | differs | -70%." in text
    assert "| 7000 to 10000 BTU/cu ft/hr | 12,551 BTU/cu ft/hr | differs |" in text
    assert "Full fire here is every burner at its published rating, 1,050,000 BTU/hr" in text
    assert "| 20 to 40 % larger | 31 % larger | agrees |" in text
    assert "14 GACO MR750 burners at 75,000 BTU/hr each, 8.0 in w.c. of gas at the burner" in text
    assert "## The gas's path at 2345 °F, burners full on, damper off" in text
    assert "| exit flues, through the arch | 90 in² |" in text
    assert "On its own draft the kiln carries 96% of full fire's gases" in text
    assert "| side walls | 6841 W | 217 °F | 1149 °F |" in text
    assert "| door | 2014 W | 263 °F | one layer |" in text
    assert "brings the kiln, with 1632 lb of ware and shelves, to 2345 °F" in text
    assert "`burners.model` = GACO MR750" in text
    assert len(heat_chart(kiln, result).axes) == 2


@pytest.mark.slow
@pytest.mark.geometry
def test_a_report_says_where_the_kiln_falls_short() -> None:
    """Too little fire, a brick below the rating, one with no limit, a small setting, nothing
    printed."""
    unrated = next(
        m.id
        for m in library.materials().values()
        if m.max_service is None and m.specific_heat is not None
    )
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["burners"]["firing_rate"] = {"value": f"1500 {RATE}", "choice": "a test's value"}
    data["burners"]["from_end"]["value"] = "15 in"
    data["door"]["material"]["value"] = "ifb-k23"
    data["arch"]["material"]["value"] = unrated
    data["setting"]["depth"]["value"] = "30 in"
    data["setting"]["width"]["value"] = "37.5 in"  # 4 in beside it, in a 45½ in chamber
    data["opening"]["width"]["value"] = "37.5 in"
    data["frame"]["corner"]["value"] = "L2x2x1/4"
    del data["printed"]
    weak = UpdraftCarKiln.model_validate(data)
    solid = build(weak)
    result = report(weak, solid)
    assert result.checks == ()
    assert kit_checks(weak, solid, result.flame.gross) == []
    assert result.sample is None
    assert "Full fire here is the design's firing rate, " in result.rules[0].note
    verdicts = {c.name: c.verdict for c in result.rules}
    assert verdicts == {
        "Burner input for the chamber's size": "differs",
        "Burners against their ratings": "agrees",
        # Up to 40 cu ft of stacking the exit equals the inlet or is slightly under (p.174)
        "Exit flues against the burner ports": "differs",
        "Burner ports apart": "differs",
        "End ports from the corners": "differs",
        "Combustion space beside the setting": "differs",
        "Circulation space at the setting's ends": "differs",  # 11½ in each end
        "Holds its rated temperature": "differs",
        "Reaches cone 10": "differs",
        "Draft carries the gases away": "agrees",
        "Brick limit, walls": "agrees",
        "Brick limit, floor": "agrees",
        "Brick limit, door": "differs",  # K-23 to 2300 °F under a 2345 °F rating
        "Brick limit, walls' backup": "agrees",
        "Brick limit, arch's backup": "agrees",
        "Brick limit, floor's backup": "agrees",
        "Frame angle, corner": "differs",  # 2 in posts where Olsen's least is 3 in
        "Frame angle, top tie": "agrees",
        "Frame angle, bottom tie": "agrees",
        "Frame angle, floor perimeter": "agrees",
        "Frame angle, skewback brace": "agrees",
        "Steel under the floor": "agrees",
    }
    assert result.to_dict()["wall_sample"] is None
    text = result.markdown()
    assert "| -10 to 0 % larger |" in text
    assert "more than the path loses at this flow; the damper takes that up" in text
    assert "does not bring the kiln, empty, to 2345 °F" in text


# The sheet


@pytest.mark.geometry
def test_the_sheet_carries_its_dimensions_its_legend_and_its_choices(
    kiln: UpdraftCarKiln, solid: CarSolid
) -> None:
    fig = draw(kiln, solid)
    words = " | ".join(t.get_text() for ax in fig.axes for t in ax.texts)
    titles = [ax.get_title(loc="left") for ax in fig.axes]
    assert titles[:5] == [
        "FRONT ELEVATION D–D: through the front wall, door dashed",
        "FRONT SECTION A–A: across the chamber's middle",
        "SIDE SECTION B–B: on the centre line, door to the left",
        "PLAN: section C–C, 24.7 in above the floor",
        "VIEW from the front right, door off",
    ]
    assert "36½ in (927) opening and car" in words
    assert words.count("59½ in (1511) outside") == 3  # the elevation's, the section's, the plan's
    assert "49⅞ in (1267) to the door arch" in words
    assert "9 in ring" in words
    assert "front wall 4½ in thick, its jambs' courses turned one by one;" in words
    assert words.count("45½ in (1156) inside") == 2
    assert words.count("52½ in (1334) to the springing") == 2
    assert "53 in (1346) chamber" in words
    assert words.count("71½ in (1816)") == 2  # door to back: the side section's and the plan's
    assert "36½ in (927) setting, on the car" in words
    assert "48 in (1219) setting" in words
    assert "burner ports ⌀2½ in,\n7 a side, 8.17 in apart,\nin 4½ in hearths" in words
    assert "4 exit flues 4½ in × 5 in\nin the key-brick row;\ndamper drawn open" in words
    assert "its feet rest\n2½ in on the walls" in words
    assert "walls: 4½ in hot face,\n2½ in backup" in words
    assert "door 7 in thick, flush at the left,\nclosing inside the extension" in words
    assert "burners.model = GACO MR750" in " ".join(words.split())
    legend = fig.axes[5].get_legend()
    assert legend is not None
    assert legend.get_title().get_text() == "LEGEND: Olsen 50 cu ft updraft, car"
    entries = [t.get_text() for t in legend.get_texts()]
    assert entries[:12] == [
        "floor: the car's deck and the hearths: ifb-k26",
        "floor's backup: ifb-bnz20",
        "walls' hot face: ifb-k26",
        "walls' backup: ifb-bnz20",
        "front wall: ifb-k26",
        "door arch: ifb-k26",
        "skewbacks: ifb-k26",
        "arch: ifb-k26",
        "arch's backup: ifb-bnz20",
        "door's extension: ifb-k26",
        "door: ifb-k26",
        "damper: firebrick-high-duty-jet-dp",
    ]
    assert entries[12:15] == [
        "frame: angle iron",
        "burners: GACO MR750",
        "manifolds: steel tube",
    ]
    assert "flame and gas path (schematic)" in entries
    assert len(entries) == 22
    assert words.count("10½ in stand") == 2
    assert "a burner under each port,\nits tip 1 in below;\na 1¼ in manifold\nunder each row" in (
        words
    )
    # The view with the door off is drawn from copies: the kiln's own solid is still whole
    assert len(solid.compound.children) == len(solid.parts)


@pytest.mark.slow
@pytest.mark.geometry
def test_building_the_kiln_writes_its_files(tmp_path: Path) -> None:
    built, written = build_kiln(DESIGN, tmp_path / "out")
    assert built.kiln.name == "Olsen 50 cu ft updraft, car"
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
    # The sheet's view takes the door off a copy: the solid written is the whole kiln (the door
    # alone is 25 kB)
    assert (tmp_path / "out" / "kiln.step").stat().st_size > 200_000


@pytest.mark.slow
@pytest.mark.geometry
def test_kaneko_car_builds_and_reaches_cone_10() -> None:
    kiln = load(DESIGN.with_name("kaneko-car.yaml"))
    assert isinstance(kiln, UpdraftCarKiln)
    built = build(kiln)
    assert overlaps(built) == []
    assert built.geometry.setting_volume / FT3 == pytest.approx(485.3, rel=0.02)
    res = report(kiln, built)
    assert res.firing.reached
    rules = {c.name: c for c in res.rules}
    assert rules["Circulation space at the setting's ends"].verdict == "agrees"
    checks = {c.name: c for c in res.checks}
    assert checks["Stacking space"].verdict == "differs"
