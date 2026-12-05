"""The resolved updraft car kiln: Olsen's 50 cu ft car kiln against what is known of it.

The book prints one size for it, the exit flues' 90 sq in (The Kiln Book, 4th ed., p.174); the
widths are the owner's reading of the photograph, Fig. 6-61, the walls are Table 1-12's, and
the door arch is measured on the owner's photographs of that figure with a 9 in brick as the
ruler. docs/modeling/olsen-kit-50-figures.md records them.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from kilndesigner import library
from kilndesigner.resolved.updraft_car import CarGeometry, CarSolid, UpdraftCarKiln, build

DESIGN = Path(__file__).parents[3] / "examples" / "resolved" / "olsen-50-car.yaml"
IN = 0.0254
IN3 = IN**3
FT3 = 0.3048**3
COURSE = 2.625  # in: a 2½ in brick and its ⅛ in joint
SPRING = 15 * COURSE  # in: the door arch's springing, fifteen courses over the sill
HEIGHT = 16 * COURSE  # in: the chamber arch's springing
DEPTH = 67.5
OPEN = 36.5  # in: four 9 in bricks and their joints
WIDE = OPEN + 18  # in: the chamber, 9 in wider each side
OUT = WIDE + 14  # in: the brick's outside
RISE = WIDE / 8  # in: 1½ in to the foot
DOOR_RISE = OPEN / 8
TOP = HEIGHT + RISE + 7  # in: the springing, the rise, the arch and its backup
FRONT = SPRING + DOOR_RISE + 9  # in: the door arch's springing, its rise and its ring
DOOR_RADIUS = ((OPEN / 2) ** 2 + DOOR_RISE**2) / (2 * DOOR_RISE)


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
    assert len(values) == 50
    assert all((v.source is None) != (v.choice is None) for _, v in values)
    chosen = {path for path, _ in kiln.choices()}
    assert len(chosen) == 39
    # The owner's reading of the photograph, Table 1-12 and Olsen's Rule 1 are sources
    assert not chosen & {"chamber.width", "opening.width", "chamber.wall", "chamber.backup"}
    assert "burners.firing_rate" not in chosen
    # What the photograph can't show is chosen
    assert {"chamber.depth", "chamber.height", "opening.reveal", "flues.count"} <= chosen
    # What is measured on a photograph without dimensions is a choice too
    assert {"opening.height", "opening.rise", "opening.ring", "opening.skew"} <= chosen


def test_a_source_must_be_in_the_file() -> None:
    data = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["chamber"]["width"]["source"] = "nowhere"
    with pytest.raises(ValidationError, match=r"chamber\.width: source 'nowhere'"):
        UpdraftCarKiln.model_validate(data)


def test_the_materials_are_in_the_library(kiln: UpdraftCarKiln) -> None:
    held = {m.id for m in library.materials().values()}
    named = {v.text() for path, v in kiln.values() if path.endswith("material")}
    assert named <= held
    assert {"ifb-k26", "ifb-k23"} <= named  # Table 1-12's wall


def test_the_geometry_is_the_owners_reading(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    # The chamber is the 36½ in opening and 9 in a side; the walls are 7 in
    assert g.ledge / IN == pytest.approx(9)
    assert g.outside_width / IN == pytest.approx(OUT)
    # From the opening to the outside is 16 in: 9 in of bare jamb and the side wall's 7 in end,
    # which is what the door's extension covers
    assert (g.outside_width / 2 - g.half_opening) / IN == pytest.approx(9 + 7)
    assert g.extension == pytest.approx(g.wall_thickness)
    assert g.top / IN == pytest.approx(TOP)
    assert g.bottom / IN == pytest.approx(-7)
    assert (g.back - g.front) / IN == pytest.approx(7 + 9 + DEPTH + 7)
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
    throat = (OPEN * SPRING + segment(OPEN, DOOR_RISE)) * 9
    chamber = (WIDE * HEIGHT + segment(WIDE, RISE)) * DEPTH
    assert g.chamber_volume / IN3 == pytest.approx(chamber + throat)


def test_the_burner_ports_follow_olsens_spacing(kiln: UpdraftCarKiln) -> None:
    g = CarGeometry.of(kiln)
    rows = [y / IN for y in g.port_rows]
    assert rows[0] == pytest.approx(6)
    assert rows[-1] == pytest.approx(DEPTH - 6)
    assert rows[1] - rows[0] == pytest.approx(11.1)  # 9 to 12 in apart (p.171)
    assert g.port_x / IN == pytest.approx(OPEN / 2 + 4.5)
    pitch = DEPTH / 4
    assert [y / IN for y in g.flue_rows] == pytest.approx([(i + 0.5) * pitch for i in range(4)])
    one = CarGeometry.of(variant(burners__per_side=1))
    assert one.port_rows == pytest.approx((g.depth / 2,))


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"arch__rise": "0 in"}, "rises more than nothing"),
        ({"opening__rise": "20 in"}, "rises more than nothing"),
        ({"opening__width": "54.5 in"}, "narrower than the chamber"),
        ({"chamber__height": "39 in"}, "spring higher and rise more"),
        ({"opening__skew": 20}, "can't be steeper than the arch's own joint"),
        ({"opening__skew": 80, "opening__ring": "14 in"}, "spreads wider than the kiln's face"),
        ({"chamber__height": "60 in"}, "stand as high as the chamber arch's inside"),
        ({"arch__lip": "0 in"}, "first brick must rest on the wall"),
        ({"arch__lip": "6 in"}, "skewback doesn't fit"),
        ({"door__extension": "20 in"}, "lapping the opening"),
        ({"setting__height": "44 in"}, "rides in on the car"),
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
    assert len(solid.parts) == 22
    assert len({p.name for p in solid.parts}) == 22
    port = math.pi * 1.25**2
    tall, long = HEIGHT + 7, 9 + DEPTH + 7
    back = WIDE * tall + segment(WIDE, RISE)
    volumes = {
        # Two side walls from the face to the back, and the back wall up under the arch
        "wall": 2 * 4.5 * long * tall + back * 4.5,
        "wall-backup": 2 * 2.5 * long * tall + back * 2.5,
        # The car's deck from the face, and two hearths with six ports each
        "floor": OPEN * (9 + DEPTH) * 4.5 + 2 * (9 * DEPTH - 6 * port) * 4.5,
        "floor-backup": OPEN * (9 + DEPTH) * 2.5 + 2 * (9 * DEPTH - 6 * port) * 2.5,
        "door": (OUT - 7) * 7 * (COURSE + FRONT),
        "extension": 7 * 7 * (7 + FRONT),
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
    ring = (half * (outer**2 - DOOR_RADIUS**2) + 2 * beyond) * 9
    assert solid.volume("face-arch") / IN3 == pytest.approx(ring, rel=1e-6)
    # The two halves and the arch fill the front: the wall beside the opening, the wall across
    # the side walls' tops, and what stands over the opening's curve
    beside = 2 * 9 * 9 * tall + (OUT - OPEN) * 9 * (FRONT - HEIGHT)
    over = (OPEN * (FRONT - SPRING) - segment(OPEN, DOOR_RISE)) * 9
    assert solid.count("front") == 2
    assert (solid.volume("front") + solid.volume("face-arch")) / IN3 == pytest.approx(beside + over)


@pytest.mark.geometry
def test_the_arch_carries_the_flues_and_no_part_overlaps(solid: CarSolid) -> None:
    g = solid.geometry
    r = ((WIDE / 2) ** 2 + RISE**2) / (2 * RISE)
    skew = g.skew_angle
    # The hot ring between the skewbacks' faces, less four flues; the flues' curved ends are
    # small
    hot = skew * ((r + 4.5) ** 2 - r**2) * (DEPTH + 7)
    assert solid.volume("arch") / IN3 == pytest.approx(hot - 4 * 4.5 * 5 * 4.5, rel=0.01)
    assert solid.volume("arch") > solid.volume("arch-backup") > 0
    assert solid.count("skewback") == 2
    solids = [p.solid for p in solid.parts]
    for i, a in enumerate(solids):
        for b in solids[i + 1 :]:
            both = a & b
            assert both is None or both.volume == pytest.approx(0, abs=1e-3)
