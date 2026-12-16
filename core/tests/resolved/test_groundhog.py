"""The resolved groundhog: David Meaders's kiln as Olsen draws it (p.115, Fig. 4-105).

The figure prints the width (5'), the crown (30"), the ware floor's length (6'), the firebox's
(4'), the step (18"), the chimney's height (8') and depth (9" inside) and the two flue sizes
(9 by 4½, 7½ by 4½). docs/modeling/meaders-groundhog-figures.md records the reading; the
brick, the cone and the wood are choices.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from kilndesigner import library
from kilndesigner.resolved import groundhog_heat as heat
from kilndesigner.resolved import stoked
from kilndesigner.resolved.build import build_kiln, load
from kilndesigner.resolved.groundhog import GroundhogKiln, HogGeometry, HogSolid, build
from kilndesigner.resolved.groundhog_drawing import draw
from kilndesigner.resolved.groundhog_report import (
    HogReport,
    brick_weight,
    draft_rules,
    report,
    stone_weight,
    type_rules,
    vault_rule,
)
from kilndesigner.resolved.solid import overlaps
from kilndesigner.v2.heat import draft, ground

DESIGN = Path(__file__).parents[3] / "examples" / "resolved" / "meaders-groundhog.yaml"
IN = 0.0254
IN3 = IN**3
FT3 = 0.3048**3
LB = 0.45359237
WIDE = 60.0  # in: the printed 5'
WARE = 72.0  # in: the printed 6'
FIREBOX = 48.0  # in: the printed 4'
STEP = 18.0  # in
RING = 4.5  # in: the vault's ring, the riser and the chimney's walls
VAULT = 7.0  # in: the ring and the 2½ in course laid over it
WALL = 9.0  # in: each side wall under the vault's foot
BANK = 18.0  # in: the stone banked against each side wall, out from its face
END = 9.0  # in: each end wall
FLOOR = 2.5  # in
HALF_DISC = math.pi * 30**2 / 2  # sq in under the vault
DEEP = STEP + FLOOR  # in: the ware floor's top down to the ground
LONG = END + FIREBOX + WARE + END  # in: over the two end walls


def variant(**changes: Any) -> GroundhogKiln:
    """The kiln with values changed: 'chamber__crown' to a new value."""
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    for path, new in changes.items():
        section, key = path.split("__")
        data[section][key] = {"value": new, "choice": "a test's value"}
    return GroundhogKiln.model_validate(data)


def places(*inches: float) -> GroundhogKiln:
    """The kiln with its exit flues at other places."""
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["exits"]["places"] = [{"value": f"{x} in", "choice": "a test's value"} for x in inches]
    return GroundhogKiln.model_validate(data)


@pytest.fixture(scope="module")
def kiln() -> GroundhogKiln:
    return variant()


@pytest.fixture(scope="module")
def solid(kiln: GroundhogKiln) -> HogSolid:
    return build(kiln)


def test_a_file_is_read_as_a_groundhog() -> None:
    assert isinstance(load(DESIGN), GroundhogKiln)


def test_every_value_is_from_a_source_or_a_labelled_choice(kiln: GroundhogKiln) -> None:
    values = kiln.values()
    assert len(values) == 58
    assert all((v.source is None) != (v.choice is None) for _, v in values)
    chosen = {path for path, _ in kiln.choices()}
    # 28 of the kiln and its firing, the bank's three and the setting's six
    assert len(chosen) == 37
    assert kiln.door.left.source == "owner-centred"
    # The stone at the sides is the owner's answer; no source sizes it
    assert {p for p in chosen if p.startswith("bank.")} == {
        "bank.height",
        "bank.width",
        "bank.material",
    }
    assert "'Low, as a buttress only'" in (kiln.bank.height.choice or "")
    # Nothing of the setting is drawn: the rows' space and the pieces in it are all choice
    assert {p for p in chosen if p.startswith("setting.")} == {
        "setting.width",
        "setting.depth",
        "setting.under",
        "setting.piece",
        "setting.across",
        "setting.along",
    }
    # How the kiln is fired is all choice: nothing is printed of any firing of it
    assert {p for p in chosen if p.startswith("fire.")} == {
        "fire.moisture",
        "fire.heating_value",
        "fire.air_ratio",
        "fire.reducing_ratio",
        "fire.reduce_from",
        "fire.climb",
    }
    # What the figure prints is a source: the eight sizes and the two flues
    printed = {
        "chamber.width",
        "chamber.length",
        "chamber.crown",
        "firebox.length",
        "firebox.step",
        "chimney.depth",
        "inlets.width",
        "inlets.height",
        "exits.width",
        "exits.height",
    }
    assert not chosen & printed
    assert all(kiln.sources[v.source or ""] for p, v in values if p in printed)
    # The exits' seven places are the record's scaled row, moved 1 in to stand the same on
    # both sides: one value each, on the owner's word as the door's place is
    spots = [(p, v) for p, v in values if p.startswith("exits.places[")]
    assert [p for p, _ in spots] == [f"exits.places[{i}]" for i in range(7)]
    assert all(v.source == "owner-centred" for _, v in spots)
    assert "'Centred'" in kiln.sources["owner-centred"]
    # The owner counted the inlets; where they stand along the wall is a choice
    assert (kiln.inlets.count.source, kiln.inlets.in_door.source) == ("owner", "owner")
    assert "inlets.spacing" in chosen
    # Nothing is printed of the brick, the cone, the wood or the chimney's foot
    assert {
        "chamber.vault",
        "chamber.over",
        "chamber.material",
        "rating.cone",
        "fire.moisture",
        "fire.heating_value",
        "fire.air_ratio",
        "chimney.height",
        "door.height",
        "floor.ground_hours",
    } <= chosen


def test_a_source_must_be_in_the_file() -> None:
    data = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["exits"]["places"][2] = {"value": "-7 in", "source": "nowhere"}
    with pytest.raises(ValidationError, match=r"exits\.places\[2\]: source 'nowhere'"):
        GroundhogKiln.model_validate(data)


def test_the_materials_are_in_the_library(kiln: GroundhogKiln) -> None:
    held = {m.id for m in library.materials().values()}
    named = {v.text() for path, v in kiln.values() if path.endswith("material")}
    assert named <= held
    assert named == {"firebrick-medium-duty-smithfield", "building-brick-common", "granite"}


def test_the_geometry_is_the_figures(kiln: GroundhogKiln) -> None:
    g = HogGeometry.of(kiln)
    # 30 in on 5 ft is a half-circle springing at the ware floor
    c = g.curve
    assert (c.radius / IN, c.centre, c.half_angle) == pytest.approx((30, 0.0, math.pi / 2))
    assert g.arch_length / IN == pytest.approx(math.pi * 30)
    assert (c.inside(0.0) / IN, c.inside(g.half)) == pytest.approx((30, 0.0), abs=1e-9)
    assert g.section_area / IN**2 == pytest.approx(HALF_DISC)
    assert g.firebox_section / IN**2 == pytest.approx(HALF_DISC + WIDE * STEP)
    # 58.9 cu ft over the ware floor, 69.3 over the firebox
    assert g.chamber_volume / FT3 == pytest.approx(HALF_DISC * WARE / 1728)
    assert g.chamber_volume / FT3 == pytest.approx(58.9, abs=0.05)
    assert g.firebox_volume / FT3 == pytest.approx(69.3, abs=0.05)
    # Along the kiln: the front wall's inside is 0, the riser 4 ft back, the back wall 10 ft
    assert (g.front / IN, g.back_inside / IN, g.back / IN) == pytest.approx((-9, 120, 129))
    assert g.flue_back / IN == pytest.approx(138)
    # The vault is its 4½ in ring and the 2½ in course over it (the owner, 2026-12-08)
    assert (g.ring / IN, g.vault / IN) == pytest.approx((RING, VAULT))
    assert (g.pit / IN, g.bottom / IN, g.top / IN) == pytest.approx((-18, -DEEP, 30 + VAULT))
    assert g.headroom(0.0) / IN == pytest.approx(48)  # the front arch over the firebox floor
    # Six inlets and seven exits are nearly one area; the chimney is 2.3 times either
    assert g.inlet_area / IN**2 == pytest.approx(6 * 9 * 4.5)
    assert g.exit_area / IN**2 == pytest.approx(7 * 4.5 * 7.5)
    assert g.chimney_area / IN**2 == pytest.approx(540)
    assert g.firebox_floor_area / IN**2 == pytest.approx(2880)
    # Over everything: the side walls and the stone banked against them, the front wall to
    # the chimney's back, the ground to the chimney's top
    assert g.outside_width / IN == pytest.approx(WIDE + 2 * WALL)
    assert g.overall_width / IN == pytest.approx(WIDE + 2 * (WALL + BANK))
    assert g.overall_depth / IN == pytest.approx(LONG + 9 + RING)
    assert g.overall_height / IN == pytest.approx(96 + DEEP)
    # With no bank it is the walls, or the chimney where its own walls reach further
    bare = HogGeometry.of(variant(bank__width="0 in"))
    assert bare.overall_width / IN == pytest.approx(78)
    wide = HogGeometry.of(variant(bank__width="0 in", chimney__wall="13.5 in"))
    assert wide.overall_width / IN == pytest.approx(87)


def test_the_door_and_the_inlets_along_the_front_walls_foot(kiln: GroundhogKiln) -> None:
    g = HogGeometry.of(kiln)
    # An 18 in door on the centre line (the owner, 2026-12-08), 33 in over the firebox floor
    assert [x / IN for x in g.door_edges] == pytest.approx([-9, 9])
    assert g.door_top / IN == pytest.approx(-18 + 33)
    # Its two inlets stand at its jambs
    assert [x / IN for x in g.door_inlets] == pytest.approx([-6.75, 6.75])
    # The wall's four, two a side, evenly between the door and the vault's feet: 21 in of
    # wall a side takes two 4½ in inlets and three gaps of 4 in
    assert [x / IN for x in g.wall_inlets] == pytest.approx([-23.75, -15.25, 15.25, 23.75])
    # The exits and the inlets are the same on both sides of the centre line
    for row in (g.exit_places, (*g.door_inlets, *g.wall_inlets)):
        assert sorted(-x for x in row) == pytest.approx(sorted(row))
    # A door drawn off the centre line takes its inlets with it: 2¾ in left, as the figure
    # scales, leaves 18¼ in of wall at the left (three gaps of 3.08 in) and 23¾ in at the
    # right (three of 4.92)
    aside = HogGeometry.of(variant(door__left="2.75 in"))
    assert [x / IN for x in aside.door_edges] == pytest.approx([-11.75, 6.25])
    assert [x / IN for x in aside.door_inlets] == pytest.approx([-11.75 + 2.25, 6.25 - 2.25])
    left, right = (18.25 - 9) / 3, (23.75 - 9) / 3
    assert [x / IN for x in aside.wall_inlets] == pytest.approx(
        [
            -30 + left + 2.25,
            -30 + 2 * left + 6.75,
            6.25 + right + 2.25,
            6.25 + 2 * right + 6.75,
        ]
    )
    # Other counts: one in the door stands in its middle, three evenly; none, none
    one = HogGeometry.of(variant(inlets__in_door=1, inlets__count=5))
    assert [x / IN for x in one.door_inlets] == pytest.approx([0.0])
    three = HogGeometry.of(variant(inlets__in_door=3, inlets__count=5))
    assert [x / IN for x in three.door_inlets] == pytest.approx([-6.75, 0.0, 6.75])
    assert len(three.wall_inlets) == 2
    none = HogGeometry.of(variant(inlets__in_door=0, inlets__count=2))
    assert none.door_inlets == ()
    assert HogGeometry.of(variant(inlets__in_door=2, inlets__count=2)).wall_inlets == ()
    # The setting stands midway on the ware floor behind the riser
    assert g.setting_front / IN == pytest.approx(48 + 4.5 + 3.75)


def test_the_setting_is_pieces_standing_apart_not_a_block(kiln: GroundhogKiln) -> None:
    g = HogGeometry.of(kiln)
    # Twenty round pieces 9 in across: four side by side in 44 in, five rows in 60 in, the
    # outer ones at the edges of the rows' space
    assert (g.setting_pieces, g.setting_across, g.setting_along) == (20, 4, 5)
    side, between = g.setting_gaps
    assert (side / IN, between / IN) == pytest.approx(((44 - 36) / 3, (60 - 45) / 4))
    spots = g.setting_places
    assert len(spots) == 20
    assert [x / IN for x, _ in spots[:4]] == pytest.approx(
        [-17.5, -17.5 + 35 / 3, 17.5 - 35 / 3, 17.5]
    )
    assert sorted({round(y / IN, 4) for _, y in spots}) == pytest.approx(
        [56.25 + 4.5 + i * 12.75 for i in range(5)]
    )
    # Each stands to 4 in of the vault (the owner, 2026-12-08: "most kilns will have ware to
    # 4 in"), measured along the vault's radius to its top's outer corner: the two outer
    # pieces of a row short, the two middle ones tall
    low, high = math.sqrt(26**2 - 22**2), math.sqrt(26**2 - (35 / 6 + 4.5) ** 2)
    assert (low, high) == pytest.approx((13.86, 23.86), abs=0.005)
    assert [h / IN for h in g.setting_heights] == pytest.approx([low, high, high, low])
    assert g.setting_height / IN == pytest.approx(high)
    for (x, _), tall in zip(spots[:4], g.setting_heights, strict=True):
        assert math.hypot(abs(x) + g.setting_piece / 2, tall) / IN == pytest.approx(30 - 4)
    # The pieces take two fifths of the rows' own space to the tallest's top: the rest is
    # the gas's
    row = 2 * (low + high)  # the four pieces' heights together
    disc = math.pi * 4.5**2
    assert g.setting_volume / IN3 == pytest.approx(5 * disc * row)
    assert g.setting_open == pytest.approx(1 - 5 * disc * row / (44 * 60 * high))
    assert g.setting_open == pytest.approx(0.619, abs=0.001)
    # Each shows the gas its side and its top
    assert g.setting_faces / IN**2 == pytest.approx(5 * (math.pi * 9 * row + 4 * disc))
    # At a row the chamber's section is open but for four pieces: the gas's way through and
    # past it, wetted by the vault, the floor left bare and each piece's sides and top
    area, edge = g.clearance
    assert area / IN**2 == pytest.approx(HALF_DISC - 9 * row)
    assert area / g.section_area == pytest.approx(0.52, abs=0.005)
    assert edge / IN == pytest.approx(math.pi * 30 + (60 - 36) + 2 * row + 4 * 9)
    # More room under the vault is shorter ware; a flatter vault's centre is below the floor
    assert max(HogGeometry.of(variant(setting__under="6 in")).setting_heights) < g.setting_height
    flat = HogGeometry.of(variant(chamber__crown="25 in", setting__under="4 in"))
    assert flat.curve.centre < 0 < min(flat.setting_heights) < max(flat.setting_heights) < 21 * IN
    # One piece alone stands in the middle and has no gap to give
    alone = HogGeometry.of(variant(setting__across=1, setting__along=1))
    assert alone.setting_gaps == (0.0, 0.0)
    assert [(x / IN, y / IN) for x, y in alone.setting_places] == [pytest.approx((0.0, 56.25 + 30))]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"chamber__crown": "0 in"}, "rises more than nothing"),
        ({"chamber__crown": "31 in"}, "no more than half its span"),
        ({"chamber__vault": "0 in"}, "vault's foot must stand on the wall"),
        ({"chamber__over": "-1 in"}, "vault's foot must stand on the wall"),
        ({"firebox__wall": "4.5 in"}, "vault's ring and the course laid over it"),
        ({"bank__width": "-1 in"}, "no less than nothing out from the wall"),
        ({"bank__height": "40 in"}, "its top below the vault's crown"),
        ({"firebox__step": "0 in"}, "each more than nothing"),
        ({"firebox__riser": "72 in"}, "leaves no ware floor"),
        ({"door__width": "0 in"}, "door must stand in the front wall"),
        ({"door__left": "25 in"}, "door must stand in the front wall"),
        ({"door__height": "47 in"}, "door's head must stand under the vault"),
        ({"inlets__count": 0}, "at least one"),
        ({"inlets__in_door": 7}, "those in the door no more than all"),
        ({"inlets__count": 5}, "the same number each side"),
        ({"inlets__in_door": 6}, "wider than the door"),
        ({"inlets__count": 12}, "don't fit the front wall beside the door"),
        ({"inlets__height": "20 in"}, "no higher than the firebox's low wall"),
        ({"inlets__spacing": "as drawn"}, "the inlets are set 'even'"),
        ({"exits__width": "9 in"}, "two exit flues stand in one place"),
        ({"exits__height": "15 in"}, "must stand in the back wall, under the vault"),
        ({"chimney__depth": "0 in"}, "each more than nothing"),
        ({"chimney__height": "30 in"}, "must stand above the vault"),
        ({"setting__width": "60 in"}, "between the vault's feet"),
        ({"setting__depth": "70 in"}, "must stand on the ware floor"),
        ({"setting__under": "0 in"}, "room over them: more than nothing"),
        ({"setting__under": "9 in"}, "the outer pieces have no height left"),
        ({"setting__piece": "0 in"}, "at least one across and one row"),
        ({"setting__across": 0}, "at least one across and one row"),
        ({"setting__across": 5}, "no more of them than stand side by side"),
        ({"setting__along": 7}, "no more of them than stand side by side"),
    ],
)
def test_a_kiln_that_cannot_be_built_is_refused(change: dict[str, Any], reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        HogGeometry.of(variant(**change))


def test_exit_flues_that_cannot_be_cut_are_refused() -> None:
    with pytest.raises(ValueError, match="no exit flue can't draw"):
        HogGeometry.of(places())
    with pytest.raises(ValueError, match="must stand in the back wall"):
        HogGeometry.of(places(-29.0, 0.0))
    assert HogGeometry.of(places(0.0)).exit_area / IN**2 == pytest.approx(4.5 * 7.5)


@pytest.mark.geometry
def test_the_solid_is_the_brickwork(solid: HogSolid) -> None:
    g = solid.geometry
    assert list(dict.fromkeys(p.kind for p in solid.parts)) == [
        "floor",
        "fill",
        "wall",
        "bank",
        "front",
        "door",
        "arch",
        "chimney",
    ]
    assert solid.count("wall") > 50
    assert solid.count("front") > 50
    assert solid.count("door") > 10
    assert solid.count("arch") >= 9
    assert solid.count("chimney") > 50
    assert solid.count("bank") == 2
    behind = WARE - RING  # the ware floor behind the riser
    end = (HALF_DISC + WIDE * DEEP) * END  # an end wall whole
    opening = 4.5 * 9 * END  # an inlet through it
    out = 30 + VAULT  # the vault's outside radius

    def under_vault(x: float) -> float:
        """The vault's outside half-disc from its middle out to x (sq in)."""
        return (x * math.sqrt(out**2 - x**2) + out**2 * math.asin(x / out)) / 2

    # A bank's section: beside the wall from the ground to 12 in over the vault's foot, and
    # over the wall's top in to the vault's outside (a 12 in strip of the half-disc less)
    reach = 30 + WALL
    strip = (12 * math.sqrt(out**2 - 12**2) + out**2 * math.asin(12 / out)) / 2
    bank = BANK * (DEEP + 12) + reach * 12 - strip
    volumes = {
        "floor": WIDE * FIREBOX * FLOOR + WIDE * behind * FLOOR,
        "fill": WIDE * behind * STEP,
        # The riser, and a side wall the kiln's whole length, each down to the ground
        "wall": WIDE * RING * DEEP + 2 * WALL * LONG * DEEP,
        # The stone each side, the kiln's length less the chimney's own front wall
        "bank": 2 * bank * (LONG - RING),
        # The front wall less the door's opening and four inlets; the back less seven exits
        "front": 2 * end - 18 * 33 * END - 4 * opening - 7 * 4.5 * 7.5 * END,
        "door": 18 * 33 * END - 2 * opening,
        # The ring and the course over it, between 30 and 37 in, over both end walls
        "arch": math.pi / 2 * (out**2 - 30**2) * LONG,
        # Two sides and a back round a 60 by 9 in flue, and a front that stands on the vault's
        # end: a 4½ in wall less what the vault fills of it, which is wider than the chimney
        "chimney": (69 * 13.5 - 60 * 9) * 96 + (69 * 96 - 2 * under_vault(34.5)) * RING,
    }
    for kind, cubic_inches in volumes.items():
        assert solid.volume(kind) / IN3 == pytest.approx(cubic_inches, rel=1e-6), kind
    assert overlaps(solid) == []
    # Nothing stands outside what the geometry says
    box = solid.compound.bounding_box()
    assert pytest.approx(g.overall_width) == (box.max.X - box.min.X) / 1000
    assert pytest.approx(g.overall_depth) == (box.max.Y - box.min.Y) / 1000
    assert pytest.approx(g.overall_height) == (box.max.Z - box.min.Z) / 1000
    assert pytest.approx(g.bottom) == box.min.Z / 1000
    # The brick at its makers' densities: firebrick at 130.2 lb/cu ft, the chimney's common
    # brick at 1600 kg/m³; the fill is earth and isn't weighed
    firebrick = sum(volumes[k] for k in ("floor", "wall", "front", "door", "arch")) / 1728
    common = volumes["chimney"] * IN3 * 1600 / LB
    assert brick_weight(solid) / LB == pytest.approx(firebrick * 130.2 + common, rel=1e-4)
    assert brick_weight(solid) / LB == pytest.approx(19_828, abs=5)
    # The stone is weighed apart, as solid granite at 2640 kg/m³: the most a heap could be
    assert stone_weight(solid) / LB == pytest.approx(volumes["bank"] * IN3 * 2640 / LB, rel=1e-4)
    assert stone_weight(solid) / LB == pytest.approx(15_710, abs=5)
    # With no width the bank is not built
    assert build(variant(bank__width="0 in")).count("bank") == 0


# The heat and the fire


def test_the_shell_is_five_regions_and_the_floors_lie_on_the_ground(
    kiln: GroundhogKiln,
) -> None:
    g = HogGeometry.of(kiln)
    regions = {r.name: r for r in heat.regions(kiln)}
    assert list(regions) == ["vault", "front wall", "firebox walls", "firebox floor", "ware floor"]
    vault = regions["vault"]
    # Its inside over the firebox and the ware floor; its outside over both end walls too
    assert vault.area(0.0) / IN**2 == pytest.approx(math.pi * 30 * (FIREBOX + WARE))
    assert vault.thickness / IN == pytest.approx(VAULT)  # the ring and the course over it
    assert vault.area(g.vault) / IN**2 == pytest.approx(math.pi * (30 + VAULT) * LONG)
    assert regions["front wall"].area(0.0) / IN**2 == pytest.approx(HALF_DISC + WIDE * STEP)
    assert regions["firebox walls"].area(0.0) / IN**2 == pytest.approx(2 * FIREBOX * STEP)
    assert regions["firebox floor"].area(0.0) / IN**2 == pytest.approx(WIDE * FIREBOX)
    assert regions["ware floor"].area(0.0) / IN**2 == pytest.approx(WIDE * WARE)
    assert {r.material.id for r in regions.values()} == {"firebrick-medium-duty-smithfield"}
    # Dry mineral soil twelve hours into a firing: Holman's k / √(π α t), well over the
    # steady disc's 8k / (π D) for these floors' 50 sq ft
    earth = regions["ware floor"].surface
    assert isinstance(earth, ground.EarthSurface)
    alpha = 1.0 / (1500 * 1840)
    by_hand = 1.0 / math.sqrt(math.pi * alpha * 12 * 3600)
    assert earth.coefficient(900.0, 294.0) == pytest.approx(by_hand)
    assert by_hand == pytest.approx(4.51, abs=0.01)
    disc = math.sqrt(4 * g.width * (g.firebox + g.length) / math.pi)
    assert by_hand > 8 * 1.0 / (math.pi * disc)
    # A longer firing's ground takes less
    week = heat.regions(variant(floor__ground_hours="168 h"))[4].surface
    assert week.coefficient(900.0, 294.0) < by_hand / 3


def test_the_steady_loss_is_mostly_the_bare_vault(kiln: GroundhogKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    loss = heat.steady_loss(kiln, rating)
    assert loss.total == pytest.approx(sum(r.heat_flow for r in loss.parts.values()))
    assert loss.total == pytest.approx(102_900, rel=0.01)
    assert loss.parts["vault"].heat_flow / loss.total == pytest.approx(0.63, abs=0.01)
    # The 2½ in course over the ring saves a quarter of the kiln's loss: the ring alone, on
    # the walls it stood on, lost 135 kW
    ring = heat.steady_loss(variant(chamber__over="0 in", firebox__wall="4.5 in"), rating)
    assert ring.total == pytest.approx(135_200, rel=0.01)
    # A floor's heat is what its brick conducts down to the ground under it: 2½ in of brick
    # over soil that takes 4.5 W/(m²·K)
    floor = loss.parts["ware floor"]
    area = WIDE * WARE * IN**2
    assert floor.heat_flow == pytest.approx(4.51 * area * (floor.surface - 294.26), rel=0.01)
    assert floor.surface > loss.parts["vault"].surface
    # The back wall stands in the gas both sides: no loss, only its own heat to take
    wall = heat.back_wall(kiln)
    assert wall.mass / LB == pytest.approx((HALF_DISC - 7 * 4.5 * 7.5) * END / 1728 * 130.2)
    bare = next(m.id for m in library.materials().values() if m.specific_heat is None)
    with pytest.raises(ValueError, match="no sourced specific heat, so the wall can't be fired"):
        heat.back_wall(variant(ends__material=bare))


def test_the_chimney_and_the_chamber_as_the_fire_sees_them(kiln: GroundhogKiln) -> None:
    up = heat.stack(kiln)
    assert (up.height / IN, up.width / IN, up.depth / IN) == pytest.approx((96.0, WIDE, 9.0))
    assert (up.thickness / IN, up.material.id) == (pytest.approx(RING), "building-brick-common")
    # Its front is the kiln's back wall up to that wall's mean height: the half disc spread
    # over the width, and the vault's thickness over it
    assert up.shared / IN == pytest.approx(WIDE)
    assert up.shared_to / IN == pytest.approx(HALF_DISC / WIDE + VAULT)
    round_it = 2 * (WIDE + 9.0)
    covered = (HALF_DISC / WIDE + VAULT - 24.0) / 24.0
    assert [up.losing(i) / IN for i in range(4)] == pytest.approx(
        [round_it - WIDE, round_it - WIDE * covered, round_it, round_it]
    )
    # The chamber as its gas sees it: every brick face, and each piece's side and top
    long = FIREBOX + WARE
    brick = (
        math.pi * 30 * long  # the vault
        + WIDE * long  # the two floors
        + (HALF_DISC + WIDE * STEP)  # the front wall
        + HALF_DISC  # the back wall
        + 2 * FIREBOX * STEP  # the firebox's low walls
        + WIDE * STEP  # the riser's face
    )
    # A row's four pieces stand to 4 in of the vault: their heights together
    tall = 2 * (math.sqrt(26**2 - 22**2) + math.sqrt(26**2 - (35 / 6 + 4.5) ** 2))
    setting = 5 * (math.pi * 9 * tall + 4 * math.pi * 4.5**2)
    seen = heat.hearth(kiln)
    assert seen.area / IN**2 == pytest.approx(brick + setting)
    # The pieces show the gas half as much again as a block round the tallest would
    assert setting > 1.5 * (44 * 60 + 2 * 24 * 60 + 2 * 44 * 24)
    pieces = 5 * math.pi * 4.5**2 * tall
    gas_space = HALF_DISC * WARE + (HALF_DISC + WIDE * STEP) * FIREBOX - pieces
    assert seen.volume / IN3 == pytest.approx(gas_space)
    open_area, wetted = HALF_DISC - 9 * tall, math.pi * 30 + 24 + 2 * tall + 36
    assert seen.way[0] / IN**2 == pytest.approx(open_area)
    assert seen.way[1] / IN == pytest.approx(wetted)
    assert seen.way[2] / IN == pytest.approx(60.0)
    assert seen.emissivity == 0.93
    # The rows in the gas's way: each a thick grid across the chamber (Idelchik 8-4), 52 %
    # open, a piece's width deep. The band is one row's loss to all five's; five is drawn
    row = heat.rows(HogGeometry.of(kiln))
    f = open_area / HALF_DISC
    depth = 9 / (4 * open_area / wetted)
    tau = draft.grid_tau(depth)
    one = (0.5 + tau * math.sqrt(1 - f)) * (1 - f) + (1 - f) ** 2 + 0.02 * depth
    assert (row.k_lo, row.k) == pytest.approx((one, 5 * one))
    assert one == pytest.approx(0.59, abs=0.005)
    assert (row.kind, row.zone, row.name) == ("fitting", "chamber", heat.CLEARANCE)
    assert row.area == pytest.approx(seen.way[0])
    assert "5 rows, from one's loss to all of them" in row.note
    # Fewer rows, or fewer pieces in a row, stand less in the gas's way
    assert heat.rows(HogGeometry.of(variant(setting__along=2))).k == pytest.approx(2 * one)
    two = heat.rows(HogGeometry.of(variant(setting__across=2)))
    assert two.coefficient(True) < 0.6 * one
    # How the design fires: clear to 900 °C, reducing from there, 100 °C an hour
    fired = heat.atmosphere(kiln)
    assert (fired.clear, fired.reducing, fired.turn) == (1.2, 0.9, pytest.approx(1173.15))
    assert heat.pace(kiln) * 3600 == pytest.approx(100.0)
    # The path's hot columns: the inlets' middle up to the exits', then up the chimney
    path = heat.route(kiln)
    columns = [e for e in path.elements if e.kind == "column"]
    assert [e.zone for e in columns] == ["chamber", *up.zones]
    assert columns[0].rise / IN == pytest.approx(STEP - 4.5 + 3.75)
    assert sum(e.rise for e in columns[1:]) / IN == pytest.approx(96 - 3.75)
    burning = heat.stoker(kiln)
    assert burning.fuel.kind == "wood"
    assert burning.ambient == pytest.approx(294.26, abs=0.01)
    assert [part.mass for part in burning.inside] == [heat.back_wall(kiln).mass]


def test_the_fire_at_the_rating_is_the_stokers_on_the_chimneys_air(kiln: GroundhogKiln) -> None:
    g = HogGeometry.of(kiln)
    rating = kiln.rating.temperature.kelvin()
    path = heat.gas_path(kiln, rating)
    assert [leg.name for leg in path.legs] == [
        "into the inlets",
        "inlets, through the front wall",
        "out of the inlets into the firebox",
        "over the riser",
        "through and past the setting's rows",
        "the inlets up to the exit flues",
        "into the exit flues",
        "exit flues, through the back wall",
        "up into the chimney",
        "chimney, its flue",
        "chimney, its height",
        "chimney top",
    ]
    assert path.leg(heat.INLETS).area == pytest.approx(g.inlet_area)
    assert path.leg(heat.EXITS).area == pytest.approx(g.exit_area)
    assert path.leg(heat.CHIMNEY).area == pytest.approx(g.chimney_area)
    assert path.leg(heat.CLEARANCE).area == pytest.approx(g.clearance[0])
    # The design reduces here: a tenth less air than the wood needs
    assert path.air_ratio == 0.9
    drawn = heat.settled(kiln, rating)
    prod = drawn.products
    assert (path.air, path.fuel, path.gas) == pytest.approx((drawn.air, drawn.fuel, drawn.flow))
    assert path.fuel == pytest.approx(path.air / prod.air)
    assert path.gas == pytest.approx(path.air * prod.mass / prod.air)
    # The losses take all the lift: that is what sets the flow
    assert path.left_over == pytest.approx(0.0, abs=1e-4)
    assert path.lift == pytest.approx(26.7, abs=0.2)
    assert path.lift == pytest.approx(drawn.lift)
    # The gas runs hotter than the ware it heats, and cools on its way up the chimney
    assert path.chamber == rating
    assert path.gas_temperature - rating == pytest.approx(75, abs=5)
    assert path.gas_temperature > path.stack > path.top > rating - 60
    assert (path.gas_temperature, path.stack, path.top) == pytest.approx(
        (drawn.gas, drawn.rise.mean, drawn.rise.leaving)
    )
    # The inlets carry the air cold, the exits the products at the chamber gas's heat
    room = heat.route(kiln).room_density
    rho = prod.props(path.gas_temperature)[0]
    assert path.leg(heat.INLETS).velocity == pytest.approx(path.air / (room * g.inlet_area))
    assert path.leg(heat.EXITS).velocity == pytest.approx(path.gas / (rho * g.exit_area))
    assert path.clearance_velocity == pytest.approx(path.leg(heat.CLEARANCE).velocity)
    assert path.residence == pytest.approx(g.chamber_volume * rho / path.gas)
    assert path.flame_temperature > path.gas_temperature
    assert 0.1 < path.gas_emissivity < 0.4
    assert path.radiation > path.convection > 0
    # 840 kg of air an hour burns 158 kg of dry wood, 791 kW, of which the kiln keeps a quarter
    assert path.air * 3600 == pytest.approx(840, rel=0.01)
    assert path.fuel * 3600 == pytest.approx(158.5, rel=0.01)
    assert path.heat == pytest.approx(path.fuel * (18.5 - 2.44 * 0.18 / 0.82) * 1e6)
    assert path.heat / 1000 == pytest.approx(790.7, rel=0.01)
    assert path.kept / 1000 == pytest.approx(191.9, rel=0.01)
    # The rows take a tenth of the lift at their most: with the rows behind sheltered by the
    # first, the band's other end, the chimney draws a little more
    rows = path.leg(heat.CLEARANCE)
    assert rows.loss == pytest.approx(2.54, abs=0.05)
    assert rows.loss / path.lift == pytest.approx(0.10, abs=0.01)
    burning = heat.stoker(kiln)
    freer = stoked.settled(replace(burning, path=burning.path.most()), rating, None)
    assert path.air < freer.air < 1.2 * path.air
    assert path.kept == pytest.approx(drawn.kept)
    assert path.kept > heat.steady_loss(kiln, rating).total


def test_the_air_ratio_is_how_the_kiln_is_fired_not_what_it_can_do(kiln: GroundhogKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    loss = heat.steady_loss(kiln, rating).total
    kept = {ratio: heat.gas_path(kiln, rating, ratio).kept for ratio in (0.8, 0.9, 1.0, 1.2)}
    # Neutral keeps the most; reducing, unburnt gas leaves with its heat; with spare air, the
    # spare leaves hot. Fired any of these ways the kiln holds its heat
    assert kept[1.0] > kept[0.9] > kept[0.8]
    assert kept[1.0] > kept[1.2]
    assert kept[1.0] / 1000 == pytest.approx(227, rel=0.02)
    assert min(kept.values()) > loss
    # A stoker who let twice the air through the fire would cool this kiln at cone 10, for
    # that flame is colder than the ware. That is the stoker's doing: the same chimney, the
    # same air, and wood enough to use it, keeps 226 kW
    lean = heat.gas_path(kiln, rating, 2.0)
    assert lean.flame_temperature < rating
    assert lean.gas_temperature < rating
    assert lean.kept < 0
    assert lean.radiation == 0.0
    assert lean.air == pytest.approx(heat.gas_path(kiln, rating, 1.0).air, rel=0.15)


def test_the_chimneys_build_changes_what_it_draws(kiln: GroundhogKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    base = heat.gas_path(kiln, rating)
    short = heat.gas_path(variant(chimney__height="5 ft"), rating)
    tall = heat.gas_path(variant(chimney__height="12 ft"), rating)
    assert short.lift < base.lift < tall.lift
    assert short.air * 3600 == pytest.approx(672, rel=0.02)
    assert tall.air * 3600 == pytest.approx(1009, rel=0.02)
    assert short.kept < base.kept < tall.kept
    # The taller chimney's gas has further to cool
    assert tall.top < base.top < short.top
    # Half the flue, front to back, draws less through the same exits
    assert heat.gas_path(variant(chimney__depth="4.5 in"), rating).air < 0.8 * base.air
    # An insulating chimney warmed through keeps its gas hotter than the red brick one
    assert heat.gas_path(variant(chimney__material="ifb-k23"), rating).top > base.top + 50
    # Wetter wood gives less for each dry kilogram burned
    assert heat.stoker(variant(fire__moisture=0.25)).heat_of_fuel < heat.stoker(kiln).heat_of_fuel


# The report


def test_the_kiln_against_olsens_groundhogs(kiln: GroundhogKiln) -> None:
    g = HogGeometry.of(kiln)
    checks = {c.name: c for c in (*type_rules(g), *draft_rules(g), vault_rule(g))}
    assert [(name, c.verdict) for name, c in checks.items()] == [
        ("Chamber's height", "agrees"),
        ("Chamber's width", "agrees"),
        ("Kiln's length inside", "differs"),
        ("Firebox's share of the plan", "note"),
        ("Rise from the firebox to the ware floor", "differs"),
        ("Chimney's height", "agrees"),
        ("Chimney inside, front to back", "agrees"),
        ("Inlets against the exit flues", "agrees"),
        ("Chimney's section against the exit flues", "agrees"),
        ("Firebox floor over the chimney's section", "agrees"),
        ("Vault's ring against a half-circle's least", "agrees"),
    ]
    assert checks["Kiln's length inside"].model == "10 ft"
    assert checks["Firebox's share of the plan"].model == "40%: 4 ft of 10"
    assert checks["Rise from the firebox to the ware floor"].model == "18 in"
    assert checks["Inlets against the exit flues"].note.startswith("+3%. Olsen p.78")
    assert checks["Firebox floor over the chimney's section"].model == "5.33 to 1"
    # 4½ in on a centre line of 32¼ in: 0.140, 1.30 times the least
    ring = checks["Vault's ring against a half-circle's least"]
    assert ring.model == "0.140: 4.5 in on a radius of 30 in"
    assert "1.30 times the least" in ring.note
    # The course laid over the ring is load, not arch: the rule holds the ring alone
    assert vault_rule(HogGeometry.of(variant(chamber__over="0 in"))).model == ring.model
    # A 3 in ring is under the least; a flatter vault is not the rule's arch at all
    thin = HogGeometry.of(variant(chamber__vault="3 in"))
    assert vault_rule(thin).verdict == "differs"
    flat = HogGeometry.of(variant(chamber__crown="25 in"))
    assert vault_rule(flat).verdict == "note"
    assert flat.curve.centre < 0 < flat.curve.inside(0.0)
    # Half the inlets, or exits bigger than the chimney, and the flue rule is broken
    few = draft_rules(HogGeometry.of(variant(inlets__count=2, inlets__in_door=2)))
    assert few[0].verdict == "differs"
    slot = draft_rules(HogGeometry.of(variant(chimney__depth="3 in")))
    assert slot[1].verdict == "differs"


@pytest.fixture(scope="module")
def result(kiln: GroundhogKiln, solid: HogSolid) -> HogReport:
    return report(kiln, solid)


@pytest.mark.slow
@pytest.mark.geometry
def test_the_report_says_what_the_kiln_does_and_what_nothing_prints(result: HogReport) -> None:
    assert [c.verdict for c in result.checks] == ["note"]
    assert "58.9 cu ft over the ware floor" in result.checks[0].model
    assert "19,828 lb of brick; the stone banked at its sides under 15,710 lb" in (
        result.checks[0].model
    )
    checks = {c.name: c for c in result.rules}
    assert [name for name, c in checks.items() if c.verdict == "differs"] == [
        "Kiln's length inside",
        "Rise from the firebox to the ware floor",
        "Rate of draft",
    ]
    # Olsen's 4 to 5 ft a second (p.79): with nothing held back the model's gas goes the
    # 18 ft from the firebox's front to the chimney's top at twice that
    rate = checks["Rate of draft"]
    assert rate.model == "9.5 ft a second over 18 ft of path, nothing held back"
    assert "takes about 47% of that air" in rate.note
    assert checks["Holds its rated temperature"].verdict == "agrees"
    assert "air ratio 0.9" in checks["Holds its rated temperature"].printed
    assert "Fired neutral it would keep 227.4" in checks["Holds its rated temperature"].note
    assert checks["Reaches cone 10"].verdict == "agrees"
    assert checks["Follows the design's firing"].verdict == "agrees"
    assert checks["Brick limit, vault and walls"].verdict == "agrees"
    # Flat out: nothing held back from the first minute
    assert result.firing.reached
    assert result.empty.reached
    assert result.firing.pace is None
    assert result.firing.time_to_target == pytest.approx(4.1 * 3600, rel=0.05)
    assert (result.empty.time_to_target or 0) < (result.firing.time_to_target or 0)
    assert all(s.share == pytest.approx(1.0) for s in result.firing.stokes)
    # Held to 100 °C an hour: a twelve-hour firing, the chimney's pull tripling as it warms,
    # the fire taking a few hundredths of its air at first and nearly all of it by the end.
    # (With the vault its 4½ in ring alone the kiln lost a third more and took all of it.)
    paced = result.paced
    assert paced.reached
    assert paced.time_to_target == pytest.approx(12.7 * 3600, rel=0.03)
    first, last = paced.stokes[0], paced.stokes[-1]
    assert first.share < 0.05
    assert last.share == pytest.approx(0.95, abs=0.02)
    assert first.lift == pytest.approx(8.4, abs=1.0)
    assert last.lift == pytest.approx(26.6, abs=0.5)
    assert last.stack > first.stack + 1000
    lifts = [s.lift for s in paced.stokes]
    assert all(b >= a - 0.05 for a, b in itertools.pairwise(lifts))
    # By weight the chimney would draw the most air early, its gas a few hundred degrees
    most = max(paced.stokes, key=lambda s: s.most_air)
    assert most.most_air > 1.2 * last.most_air
    assert 450 < most.stack < 750
    # The stoker fires clear to 900 °C and reduces from there
    assert {s.air_ratio for s in paced.stokes if s.chamber < 1170} == {1.2}
    assert {s.air_ratio for s in paced.stokes if s.chamber > 1180} == {0.9}
    # The slower firing burns more wood, the shell losing heat for three times as long
    assert paced.fuel_burned == pytest.approx(672, rel=0.03)
    assert result.firing.fuel_burned == pytest.approx(632, rel=0.03)
    assert [p.air_ratio for p in result.airs] == [0.8, 0.9, 1.0, 1.2]
    assert result.path is result.airs[1]
    text = result.markdown()
    assert "## The fire at 2345 °F" in text
    assert "| 0.9, reducing | 840 kg/h |" in text
    assert "| 1, neutral |" in text
    assert "| 0.8, hard reduction |" in text
    assert "| 1.2, clear |" in text
    assert "158.5 kg of oven-dry wood" in text
    # The ware is pieces standing apart and up to the vault, and the report says how it is
    # taken
    assert (
        "- **The setting** is 20 round pieces 9 in across, 4 side by side in 5 rows, each "
        "standing to 4 in of the vault: 13.9, 23.9, 23.9, 13.9 in tall across a row. They "
        "stand 2.7 in apart in a row and 3.8 in between rows, with 8 in clear at each side on "
        "the floor and 6.1 in over the tallest to the crown. 62% of the rows' own space is "
        "open, and at a row 52% of the chamber's section"
    ) in text
    assert "The pieces show the gas 83 sq ft. The load's 590 lb is 30 lb a piece." in text
    assert "- **The rows' loss**, 2.54 Pa, is every row's as if it stood alone" in text
    assert "it is one part in 5 of that. At its most it is 10% of the lift" in text
    assert "the stone banked against the sides, to 12 in over the vault's foot, is left out" in text
    assert "| chimney, its height | |  | +22.4 | 0.00 |" in text
    assert "The loaded kiln climbed at 100 °C an hour from cold" in text
    assert checks["Follows the design's firing"].printed == "100 °C an hour to 2345 °F"
    assert "is all taken up by the path's losses at this flow" in text
    assert "## The chimney through a firing" in text
    # How far the stoker shuts the kiln to hold that firing: the inlets' 243 sq in to about
    # 11 in the first hour, or a damper's gap on the chimney's 540 to about 16; nearly all
    # open at the end, where the fire takes 95 % of what the chimney draws
    assert "A groundhog is held back three ways, and all are used" in text
    assert (
        "| Of what it would draw | Inlets open, sq in | Or damper gap, sq in | Air ratio |" in text
    )
    assert "| 14.4 | 102 | 9% | 11 | 16 | 1.2 | 39 |" in text
    assert "| 95% | 217 | all | 0.9 |" in text
    assert "The pull grows as the chimney heats" in text
    assert "The reserve never runs out:** the fire takes at most 95% of the air" in text
    assert (
        "- Held to 100 °C an hour where it can do better, the air held to the fire's need, "
        "with 590 lb of ware: 2345 °F in 12.7 h"
    ) in text
    # The third way to go slowly: a small fire with everything open, twice the wood to 900 °C
    assert "### A small fire with everything open" in text
    assert "| 1.0 | 250 °F | 1291 | 5.4 | 652 °F | 108 | 39 |" in text
    assert "1,542 lb as stoked against 764 lb with the air held, 2.0 times as much" in text
    assert "by the wood alone with everything open until the fire reduces, with 590 lb" in text
    assert "- Flat out, empty: 2345 °F in" in text
    assert "of a cord by the wood's weight to the cord" in text
    assert "taken as dry mineral soil at the age the design gives (12 h)" in text
    assert "- `fire.air_ratio` = 1.2: The air ratio while the fire is kept clear" in text
    data = result.to_dict()
    assert data["name"] == "David Meaders's groundhog"
    assert data["geometry"]["overall_depth_m"] == pytest.approx(151.5 * IN)
    assert data["path"]["lift_Pa"] == pytest.approx(result.path.lift)
    assert len(data["path"]["legs"]) == 12
    assert (data["geometry"]["setting_pieces"], data["geometry"]["setting_open_share"]) == (
        20,
        pytest.approx(0.619, abs=0.001),
    )
    assert data["geometry"]["setting_faces_m2"] == pytest.approx(82.9 * 0.3048**2, rel=0.01)
    assert [row["air_ratio"] for row in data["by_air_ratio"]] == [0.8, 0.9, 1.0, 1.2]
    assert "legs" not in data["by_air_ratio"][0]
    assert len(data["choices"]) == 37
    assert data["firing"]["reached"]
    assert data["firing"]["pace_K_per_h"] is None
    assert data["firing_paced"]["pace_K_per_h"] == pytest.approx(100.0)
    assert data["firing_paced"]["largest_air_share"] == pytest.approx(0.95, abs=0.02)
    assert data["firing_paced"]["dry_fuel_kg"] == pytest.approx(paced.fuel_burned)
    assert data["firing_open"]["dry_fuel_kg"] == pytest.approx(962, abs=15)
    assert result.opened.fuel_burned > 1.3 * paced.fuel_burned


@pytest.mark.slow
@pytest.mark.geometry
def test_a_fire_that_cant_hold_the_heat_says_so_and_what_the_kiln_could(solid: HogSolid) -> None:
    # Stoked so hard that a third of the wood's air is missing, the unburnt gas takes the
    # heat with it. The report says the firing fails, and that the kiln fired neutral holds
    rich = report(variant(fire__reducing_ratio=0.65), solid, limit_hours=2.0)
    checks = {c.name: c for c in rich.rules}
    held = checks["Holds its rated temperature"]
    assert held.verdict == "differs"
    assert "air ratio 0.65" in held.printed
    assert "Fired neutral it would keep 227.4" in held.note
    assert [p.air_ratio for p in rich.airs] == [0.65, 0.8, 0.9, 1.0, 1.2]
    assert checks["Reaches cone 10"].verdict == "differs"
    assert checks["Follows the design's firing"].model == "does not reach it"
    assert not rich.firing.reached
    text = rich.markdown()
    assert "does not reach 2345 °F in 2 h" in text
    assert "| 0.65, hard reduction |" in text
    # A firing that never needs all the chimney's air says that too
    assert "The reserve never runs out" in text
    # Held to a faster climb than the chimney's air can keep up to the end, the reserve runs
    # out, and the report says where: from there the climb is the chimney's
    fast = report(variant(fire__climb="200 delta_degC/hour"), solid)
    assert fast.paced.stokes[-1].share == pytest.approx(1.0)
    assert "- **The reserve runs out** at " in fast.markdown()
    assert "| 100% | all | all | 0.9 |" in fast.markdown()
    # Common brick at a hot face has no rated limit to hold it to: said, not passed
    red = report(variant(floor__material="building-brick-common"), solid, limit_hours=0.1)
    limit = next(c for c in red.rules if c.name == "Brick limit, floors")
    assert (limit.verdict, limit.model) == ("note", "building-brick-common: no rated limit")
    cool = report(variant(rating__temperature="2750 degF", rating__cone="10"), solid, 0.1)
    hot = next(c for c in cool.rules if c.name == "Brick limit, end walls")
    assert hot.verdict == "differs"


# The sheet


@pytest.mark.geometry
def test_the_sheet_is_the_figures_view_and_the_sections(
    kiln: GroundhogKiln, solid: HogSolid
) -> None:
    fig = draw(kiln, solid)
    words = " | ".join(t.get_text() for ax in fig.axes for t in ax.texts)
    titles = [ax.get_title(loc="left") for ax in fig.axes]
    assert titles[:5] == [
        "VIEW: as Fig. 4-105, the vault lifted off",
        "SIDE SECTION B–B: on the centre line, firebox to the left",
        "FRONT WALL D–D: looking in, door bricked up",
        "SECTION A–A: across the ware floor, looking back",
        "PLAN C–C: 3¾ in above the ware floor",
    ]
    # The firebox's 4 ft in the side section and the plan; the front arch's 48 in over its floor
    assert words.count("48 in (1219) firebox") == 3
    assert words.count("48 in (1219) firebox floor to crown") == 1
    assert words.count("72 in (1829) ware floor") == 2
    assert words.count("60 in (1524) inside") == 2
    assert "18 in step" in words
    assert "30 in to the crown" in words
    assert "96 in (2438) chimney" in words
    assert "9 in inside" in words
    assert "151½ in (3848) over all" in words
    assert "78 in (1981) over the walls" in words
    assert "114 in (2896) over all" in words  # the plan's, over the stone at the sides
    assert "7 in thick: a 4½ in ring and 2½ in laid over it" in words
    assert "to 4 in of the vault" in words
    assert "18 in door" in words
    assert "33 in (838) door" in words
    assert "6 inlets 9 in × 4½ in\non the firebox floor,\n2 of them in the door" in words
    assert "7 exit flues 7½ in × 4½ in" in words
    assert "44 in (1118) setting" in words
    assert "fire.air_ratio = 1.2" in " ".join(words.split())
    # The view lifts the vault off a copy: the kiln's own solid is whole afterwards
    assert len(solid.compound.children) == len(solid.parts)
    legend = fig.axes[5].get_legend()
    assert legend is not None
    assert legend.get_title().get_text() == "LEGEND: David Meaders's groundhog"
    assert [t.get_text() for t in legend.get_texts()][:8] == [
        "floors: firebrick-medium-duty-smithfield",
        "fill behind the riser: earth fill",
        "side walls and riser: firebrick-medium-duty-smithfield",
        "stone banked at the sides: granite",
        "end walls: firebrick-medium-duty-smithfield",
        "door, bricked up: firebrick-medium-duty-smithfield",
        "vault: firebrick-medium-duty-smithfield",
        "chimney: building-brick-common",
    ]


@pytest.mark.slow
@pytest.mark.geometry
def test_building_the_kiln_writes_its_files(tmp_path: Path) -> None:
    built, written = build_kiln(DESIGN, tmp_path / "out")
    assert built.kiln.name == "David Meaders's groundhog"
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
@pytest.mark.parametrize("stem", ["groundhog-basic", "meaders-cheever"])
def test_groundhog_siblings_build_and_reach_cone_10(stem: str) -> None:
    kiln = load(DESIGN.with_name(f"{stem}.yaml"))
    assert isinstance(kiln, GroundhogKiln)
    built = build(kiln)
    assert overlaps(built) == []
    res = report(kiln, built)
    assert res.firing.reached
