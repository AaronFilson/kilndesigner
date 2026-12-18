"""The resolved box gas kiln: the Kählers' salt kiln against Olsen's figures of it.

The printed figures are Figs 5-17 to 5-19 (The Kiln Book, 4th ed., p.136) and the text's 16 cu ft
of stacking space; the arch's seat on its skewbacks is p.53's (Figs 2-34 to 2-38).
docs/research/olsen-kilns.md, `kahler-salt`, records them.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import build123d as bd
import pytest
import yaml
from pydantic import ValidationError

from kilndesigner import library
from kilndesigner.resolved import box_gas_heat, firing, gas_path, heat
from kilndesigner.resolved.box_gas import BoxGasKiln, BoxGeometry, BoxSolid, build
from kilndesigner.resolved.box_gas_drawing import draw
from kilndesigner.resolved.box_gas_report import heat_chart, report
from kilndesigner.resolved.build import build_kiln, load
from kilndesigner.resolved.chimney import Settled
from kilndesigner.resolved.drawing import cut, extents
from kilndesigner.resolved.firing import Elements
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.resolved.solid import MM, overlaps, pieces

EXAMPLES = Path(__file__).parents[3] / "examples" / "resolved"
DESIGN = EXAMPLES / "kahler-salt.yaml"
IN = 0.0254
IN3 = IN**3
FT3 = 0.3048**3
BTU_HR = 0.29307107
RISE = 4.02
RADIUS = (15**2 + RISE**2) / (2 * RISE)  # in: a 30 in chord with the rise as its sagitta


def variant(**changes: Any) -> BoxGasKiln:
    """The Kähler kiln with values changed: 'arch__rise' to a new value; a list or a whole
    section given as it stands."""
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    for path, new in changes.items():
        section, key = path.split("__")
        if isinstance(new, list):
            items: list[Any] = new
            data[section][key] = [{"value": v, "choice": "a test's value"} for v in items]
        else:
            data[section][key] = {"value": new, "choice": "a test's value"}
    return BoxGasKiln.model_validate(data)


@pytest.fixture(scope="module")
def kiln() -> BoxGasKiln:
    loaded = load(DESIGN)
    assert isinstance(loaded, BoxGasKiln)
    return loaded


@pytest.fixture(scope="module")
def solid(kiln: BoxGasKiln) -> BoxSolid:
    return build(kiln)


# The model


def test_every_value_is_from_a_source_or_a_labelled_choice(kiln: BoxGasKiln) -> None:
    values = kiln.values()
    assert len(values) == 73
    assert all((v.source is None) != (v.choice is None) for _, v in values)
    chosen = [path for path, _ in kiln.choices()]
    assert len(chosen) == 49
    assert "hearth.base" not in chosen  # "All walls 7½ in thick", taken to cover the floor
    assert {"door.top_lap", "arch.cover", "arch.fill_material"} <= set(chosen)
    assert "spy_holes.wall_heights[1]" in chosen
    assert "burners.model" in chosen
    assert "arch.rise" in chosen
    assert "chimney.height" in chosen
    assert "spy_holes.heights[2]" in chosen
    assert "chamber.width" not in chosen
    assert "chamber.reveal" not in chosen  # Fig. 5-18 prints the 4½ in
    assert "burners.firing_rate" not in chosen  # Olsen's Rule 1
    assert "burners.left[0]" not in chosen  # the figure prints the burners' heights


def test_a_source_must_be_in_the_file() -> None:
    data = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["burners"]["left"][1]["source"] = "nowhere"
    with pytest.raises(ValidationError, match=r"burners.left\[1\]: source 'nowhere'"):
        BoxGasKiln.model_validate(data)


def test_a_file_is_read_as_the_kind_it_says(tmp_path: Path) -> None:
    assert isinstance(load(EXAMPLES / "skutt-km-1227-3.yaml"), RoundElectricKiln)
    odd = tmp_path / "odd.yaml"
    odd.write_text("schema: 3\nkind: bottle\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no kind of kiln 'bottle'"):
        load(odd)


# The geometry


def test_the_geometry_matches_the_figures(kiln: BoxGasKiln) -> None:
    g = BoxGeometry.of(kiln)
    assert g.outside_width / IN == pytest.approx(45.0)  # Fig 5-17 prints 45
    assert g.door_to_back / IN == pytest.approx(40.5)  # Fig 5-18 prints 40½: 36 and the 4½ reveal
    assert g.body_length / IN == pytest.approx(48.0)
    assert (g.face / IN, g.front / IN) == pytest.approx((-4.5, -9.0))  # the door hangs outside
    assert (g.back / IN, g.chimney_back / IN) == pytest.approx((43.5, 55.0))
    assert g.setting_volume / FT3 == pytest.approx(16.0)  # the text's 16 cu ft of stacking
    assert g.crown / IN == pytest.approx(48 + RISE + 4.5)
    # Figs 5-20 and 5-21: the top is squared 1½ in over the crown, and the flat-topped door
    # stops 2½ in over the opening's crown, 3½ in below the kiln's top
    assert g.top / IN == pytest.approx(48 + RISE + 6.0)
    assert g.door_top / IN == pytest.approx(48 + RISE + 2.5)
    assert (g.top - g.door_top) / IN == pytest.approx(3.5)
    assert g.bottom / IN == pytest.approx(-16.5)
    # Three 9 in channels with 2½ in webs: 32 in, so the outer two run 1 in under the walls
    assert g.channel_span / IN == pytest.approx(32.0)
    assert [x / IN for x in g.flue_centres] == pytest.approx([-11.5, 0.0, 11.5])
    # The chamber: the box to the arch line and the segment under the arch, door to back wall
    segment = RADIUS**2 * (g.half_angle - math.sin(g.half_angle) * math.cos(g.half_angle))
    assert g.segment_area / IN**2 == pytest.approx(segment)
    assert g.chamber_volume / IN3 == pytest.approx((30 * 48 + segment) * 40.5)
    assert g.chamber_volume / FT3 == pytest.approx(35.66, abs=0.005)
    assert [(p.wall, round(p.y / IN, 3), round(p.z / IN, 3)) for p in g.ports] == [
        ("left", 4.5, 18.0),  # the left wall's near the front
        ("left", 4.5, 39.0),
        ("right", 31.5, 9.0),  # the right wall's near the back
        ("right", 31.5, 28.0),
    ]
    # Fig. 5-18's "SPY HOLES": through the right wall just behind the chamber's front
    assert g.wall_spy_y / IN == pytest.approx(2.0)
    assert [z / IN for z in g.wall_spy_heights] == pytest.approx([12.0, 39.0])


def test_the_arch_is_olsens_sixty_degree_arch_on_skewbacks(kiln: BoxGasKiln) -> None:
    g = BoxGeometry.of(kiln)
    # 1.608 in to the foot of span (p.53): the radius is the span, the springings 30° from the crown
    assert g.rise / g.width * 12 == pytest.approx(1.608, abs=0.001)
    assert g.radius / IN == pytest.approx(30.0, abs=0.01)
    assert math.degrees(g.half_angle) == pytest.approx(30.0, abs=0.02)
    assert g.inside(0.0) / IN == pytest.approx(48 + RISE)
    assert g.inside(g.half) / IN == pytest.approx(48.0)
    # The skewback's face starts 2½ in back on the wall's top and lies on a radius of the arch
    assert (g.toe[0] / IN, g.toe[1] / IN) == pytest.approx((17.5, 48.0))
    centre = g.arch_centre
    assert math.atan2(g.toe[0], g.toe[1] - centre) == pytest.approx(g.skew_angle)
    assert math.atan2(g.heel[0], g.heel[1] - centre) == pytest.approx(g.skew_angle)
    assert math.hypot(g.heel[0], g.heel[1] - centre) == pytest.approx(g.radius + g.arch)
    # The ring's outside comes down to the outside top corners of the 7½ in walls, as Fig. 5-17
    outside = centre + math.sqrt((g.radius + g.arch) ** 2 - (g.outside_width / 2) ** 2)
    assert outside / IN == pytest.approx(48.0, abs=0.25)
    # The salt ports meet the arch's inside 2½ in from the right wall, 3 in from each end
    assert [(round(x / IN, 3), round(y / IN, 3)) for x, y, _ in g.salt_ports] == [
        (12.5, 3.0),
        (12.5, 33.0),
    ]
    assert all(z == pytest.approx(g.inside(12.5 * IN)) for _, _, z in g.salt_ports)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"arch__rise": "0 in"}, "rises more than nothing"),
        ({"arch__rise": "20 in"}, "no more than half its span"),
        ({"arch__lip": "0 in"}, "Olsen's bad design"),
        ({"arch__lip": "7.4 in"}, "skewback doesn't fit on the wall"),
        ({"arch__lip": "5 in", "arch__thickness": "1 in"}, "skewback doesn't fit on the wall"),
        ({"arch__cover": "-1 in"}, "fill over the arch"),
        ({"door__lap": "8 in"}, "no wider than its surround"),
        ({"door__lap": "0 in"}, "must lap the opening"),
        ({"door__top_lap": "0 in"}, "over the opening's crown"),
        ({"door__top_lap": "7 in"}, "no higher than the kiln's top"),
        ({"hearth__gap": "36 in"}, "leaves no slab"),
        ({"hearth__flues": 4}, "too far under the side walls"),
        ({"hearth__flues": 0}, "too far under the side walls"),
        ({"setting__width": "40 in"}, "bigger than the chamber"),
        ({"setting__depth": "40 in"}, "bigger than the chamber"),
        ({"burners__left": ["45 in"]}, "between the floor and the arch line"),
        ({"burners__right": ["4 in"]}, "between the floor and the arch line"),
        ({"burners__from_end": "3 in"}, "runs past the end of its wall"),
        ({"burners__block": "1 in"}, "smaller than its port"),
        ({"spy_holes__heights": ["48 in"]}, "spy hole must lie"),
        ({"spy_holes__wall_heights": ["48 in"]}, "wall spy hole must lie"),
        ({"spy_holes__wall_from_front": "0.5 in"}, "wall spy hole must open into the chamber"),
        (
            {"spy_holes__wall_from_front": "30 in", "spy_holes__wall_heights": ["12 in"]},
            "runs into a burner port's block",
        ),
        ({"salt_ports__inset": "16 in"}, "salt port must meet the arch's inside"),
        ({"chimney__height": "4 ft"}, "no higher than the arch"),
        ({"chimney__width": "40 in"}, "wider than the kiln"),
    ],
)
def test_geometry_that_can_not_be_built_is_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        BoxGeometry.of(variant(**change))


# The solid


@pytest.mark.geometry
def test_the_solid_is_the_kiln_part_by_part(solid: BoxSolid) -> None:
    g = solid.geometry
    volumes = {k: solid.volume(k) / IN3 for k in dict.fromkeys(p.kind for p in solid.parts)}
    assert list(volumes) == [
        "base",
        "floor",
        "wall",
        "port-block",
        "skewback",
        "arch",
        "fill",
        "surround",
        "door",
        "chimney",
        "damper",
        "steel",
    ]
    # In cubic inches, each from the figures' sizes. The base runs under the chimney; out of it
    # come three channels to the collecting channel, and on it stands the sill
    assert volumes["base"] == pytest.approx(
        45 * 59.5 * 12 - 3 * 9 * 43.5 * 4.5 - 32 * 7 * 4.5 + 30 * 4.5 * 4.5
    )
    assert volumes["floor"] == pytest.approx(30 * 31.5 * 4.5)  # short of the front by 4½
    block = 9 * 9 * 7.5
    left_bricks = sum(
        p.solid.volume / MM**3 / IN3 for p in solid.parts if p.name.startswith("left wall")
    )
    right_bricks = sum(
        p.solid.volume / MM**3 / IN3 for p in solid.parts if p.name.startswith("right wall")
    )
    back_bricks = sum(
        p.solid.volume / MM**3 / IN3
        for p in solid.parts
        if p.name.startswith(("back wall", "back gable"))
    )
    # The side walls start behind the door surround
    assert left_bricks == pytest.approx(7.5 * 36 * 52.5 - 2 * block, rel=1e-5)
    # The right wall is bored by its two 2 in spy holes
    assert right_bricks == pytest.approx(left_bricks - 2 * math.pi * 7.5, rel=1e-5)
    by_name = {p.name: p.solid.volume / MM**3 / IN3 for p in solid.parts}
    assert by_name["left port block 1"] == pytest.approx(block - math.pi * 1.0**2 * 7.5)
    # The back wall is built up under the arch
    assert back_bricks == pytest.approx(45 * 7.5 * 52.5 + g.segment_area / IN**2 * 7.5, rel=1e-5)
    # A skewback: level on the wall from its toe to the wall's outside, as high as its heel
    (tx, tz), (hx, hz) = g.toe, g.heel
    out = g.outside_width / 2
    skew = (hz - tz) * ((out - tx) + (out - hx)) / 2 * g.back
    assert by_name["left skewback"] * IN3 == pytest.approx(skew)
    assert by_name["right skewback"] == pytest.approx(by_name["left skewback"])
    # The door surround: the whole front, 45 in wide from the slab's underside to the square
    # top, 4½ in thick, less the opening (30 in wide down to the slab's underside, where the
    # sill is the base's) and the segment under the arch
    segment = g.segment_area / IN**2
    assert volumes["surround"] == pytest.approx(
        (45 * (4.5 + 48 + RISE + 6) - 30 * 52.5 - segment) * 4.5, rel=1e-5
    )
    # The door laps the opening by 4½ in each side and below and 2½ in over the crown, and is
    # bored by three spy holes
    assert volumes["door"] == pytest.approx(
        39 * 4.5 * (48 + RISE + 2.5 + 4.5) - 3 * math.pi * 0.75**2 * 4.5, rel=1e-5
    )
    # The chimney: a course over the collecting channel, the stack, its front wall above the
    # arch, less the flue and what the damper's slot takes of the brick
    assert volumes["chimney"] == pytest.approx(
        45 * 11.5 * 4.5
        + 18 * 11.5 * 132
        + 18 * 4.5 * (132 - 48 - RISE - 6)
        - 9 * 7 * 136.5
        - (13.5 * 11.5 - 9 * 7) * 1,
        rel=1e-5,
    )
    assert volumes["damper"] == pytest.approx(13.5 * 16 * 1)
    box = solid.compound.bounding_box()
    assert box.min.X / MM / IN < -22.5
    assert box.max.X / MM / IN > 22.5
    assert pytest.approx((-9.0, 66.5)) == (box.min.Y / MM / IN, box.max.Y / MM / IN)
    assert pytest.approx(-16.5) == box.min.Z / MM / IN
    assert pytest.approx(132.0) == box.max.Z / MM / IN
    assert solid.count("wall") > 50
    assert solid.count("arch") >= 7
    assert solid.count("door") > 20
    assert solid.count("chimney") > 30
    assert solid.count("port-block") == 4
    assert solid.count("skewback") == 2
    assert solid.count("steel") >= 10
    assert overlaps(solid) == []
    assert len(pieces([p.solid for p in solid.parts])) == 1


@pytest.mark.geometry
def test_the_arch_is_the_ring_between_its_skewbacks_with_its_feet_on_the_walls() -> None:
    """Without the salt ports' holes the arch's volume is a ring's sector less the two slivers
    under the walls' top: each the triangle centre-springing-toe less the sector under it."""
    plain = variant(salt_ports__diameter="0.001 in")
    g = BoxGeometry.of(plain)
    built = build(plain)
    r, outer = g.radius, g.radius + g.arch
    sliver = g.lip * r * math.cos(g.half_angle) / 2 - r**2 * (g.skew_angle - g.half_angle) / 2
    area = g.skew_angle * (outer**2 - r**2) - 2 * sliver
    assert built.volume("arch") / IN3 * IN3 == pytest.approx(area * g.back, rel=1e-5)
    # The fill squares the top: the rectangle from the skewbacks' tops to the top, less the
    # arch's outside above the heels (the outer circle's segment on the chord between them)
    fill = next(p for p in built.parts if p.name == "arch fill")
    t = g.skew_angle
    cap = outer**2 * (t - math.sin(t) * math.cos(t))
    section = g.outside_width * (g.top - g.heel[1]) - cap
    assert g.fill_area == pytest.approx(section)
    assert fill.solid.volume / MM**3 == pytest.approx(section * g.back, rel=1e-5)


@pytest.mark.geometry
def test_the_salt_ports_are_bored_through_the_arch(solid: BoxSolid) -> None:
    plain = variant(salt_ports__diameter="0.001 in")
    whole = build(plain).volume("arch")
    bored = solid.volume("arch")
    # Two 2 in holes on a 45° slope through a 4½ in ring: between its thickness and twice it
    each = (whole - bored) / 2 / IN3
    assert math.pi * 4.5 < each < math.pi * 9.0


# The drawings


@pytest.mark.geometry
def test_the_sections_are_cut_from_the_solid(solid: BoxSolid) -> None:
    g = solid.geometry
    across = bd.Plane(origin=(0, (g.depth / 2 + 0.003) * MM, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0))
    front = cut(solid, across)
    # The arch's curve is drawn as short chords, so its crown is held to a fiftieth of an inch
    assert extents(front) == pytest.approx((-24.5, 24.5, -16.5, 48 + RISE + 8), abs=0.02)
    # Across the middle: the base (one piece, notched by its three channels), the slab, the two
    # side walls (laid course by course), a skewback on each, the arch voussoirs, and steel ties
    assert {c.kind for c in front} == {
        "arch",
        "base",
        "fill",
        "floor",
        "skewback",
        "steel",
        "wall",
    }
    assert [len(c.loops) for c in front if c.kind == "base"] == [1]
    # Olsen p.53: the arch's feet rest on the walls' tops, from the inside edge to the skewback
    feet = sorted(
        {
            round(x, 2)
            for c in front
            if c.kind == "arch"
            for loop in c.loops
            for x, z in loop
            if abs(z - 48) < 0.002
        }
    )
    assert feet == [-17.5, -15.0, 15.0, 17.5]
    for skew in (c for c in front if c.kind == "skewback"):
        seat = sorted(abs(round(x, 2)) for x, z in skew.loops[0] if abs(z - 48) < 0.01)
        assert seat == [17.5, 22.5]  # level on the wall, out to its outside face
    side = cut(solid, bd.Plane.YZ.offset(0.003 * MM))
    assert extents(side) == pytest.approx((-9.0, 66.5, -16.5, 132.0))
    assert {c.kind for c in side} == {
        "base",
        "floor",
        "wall",
        "arch",
        "fill",
        "surround",
        "door",
        "chimney",
        "damper",
        "steel",
    }
    assert sum(len(c.loops) for c in side if c.kind == "door") >= 4
    # The door hangs outside: its inside face is 4½ in in front of the chamber and 40½ in from
    # the back wall, on the cut faces themselves
    door = [x for c in side if c.kind == "door" for loop in c.loops for x, _ in loop]
    back = [x for c in side if c.kind == "wall" for loop in c.loops for x, _ in loop]
    slab = [x for c in side if c.kind == "floor" for loop in c.loops for x, _ in loop]
    assert max(door) == pytest.approx(-4.5)
    assert min(back) - max(door) == pytest.approx(40.5)
    # The surround stands between the door and the chamber, from over the crown to the top;
    # the door's flat top is 3½ in below it
    surround = [p for c in side if c.kind == "surround" for loop in c.loops for p in loop]
    assert (min(y for y, _ in surround), max(y for y, _ in surround)) == pytest.approx(
        (-4.5, 0), abs=1e-6
    )
    assert max(z for _, z in surround) == pytest.approx(48 + RISE + 6)
    tops = [z for c in side if c.kind == "door" for loop in c.loops for _, z in loop]
    assert max(tops) == pytest.approx(48 + RISE + 2.5)
    # The elevation's cut, through the surround: brick courses round the opening, 45 in wide
    front_face = cut(
        solid, bd.Plane(origin=(0, -2.25 * IN * MM, 0), x_dir=(1, 0, 0), z_dir=(0, -1, 0))
    )
    assert "base" in {c.kind for c in front_face}
    assert "surround" in {c.kind for c in front_face}
    ring = [c for c in front_face if c.kind == "surround"]
    assert extents(ring) == pytest.approx((-22.5, 22.5, -4.5, 48 + RISE + 6), abs=0.02)
    assert min(slab) == pytest.approx(4.5)  # the slot across the front of the floor
    assert max(slab) == pytest.approx(36.0)  # and none at the back


@pytest.mark.geometry
def test_the_sheet_carries_its_dimensions_its_legend_and_its_choices(
    kiln: BoxGasKiln, solid: BoxSolid
) -> None:
    fig = draw(kiln, solid)
    words = " | ".join(t.get_text() for ax in fig.axes for t in ax.texts)
    assert "30 in (762) inside" in words
    assert "36 in (914) chamber" in words
    assert words.count("45 in (1143) outside") == 2  # the front section's and the plan's
    # The elevation, as Fig. 5-20: the surround, the opening and the door over it
    assert fig.axes[6].get_title(loc="left").startswith("FRONT ELEVATION D–D")
    assert "30 in (762) opening" in words
    assert "39 in (991) door" in words
    assert "45 in (1143) surround" in words
    assert "door 2½ in over the crown,\n3½ in below the top" in words
    assert "door laps 4½ in each side and below;\nsurround shows 3 in beside it" in words
    assert "filled level, 1½ in over the crown" in words
    assert words.count("64 in (1626)") == 2  # door to chimney: the side section's and the plan's
    assert "40½ in (1029) door to back wall" in words
    assert words.count("48 in (1219) to the arch line") == 2
    assert "3 exit flues 4½ in × 9 in under the slab, 2½ in webs" in words
    assert "burner, 18 in up,\nnear the front" in words
    assert "burner, 9 in up,\nnear the back" in words
    assert "with spy holes ⌀1½ in\n10, 24, 38 in up" in words
    assert "salt ports ⌀2 in,\nfront and back" in words
    assert "its feet rest 2½ in on the walls" in words
    assert words.count("chimney carries on to\n132 in (3353)\nabove the floor") == 2
    assert "damper,\ndrawn open" in words
    assert "burners.model = MB200" in " ".join(words.split())
    assert "18 in above the floor" in fig.axes[2].get_title(loc="left")
    assert fig.axes[3].get_title(loc="left") == "VIEW from the front right"
    legend = fig.axes[4].get_legend()
    assert legend is not None
    assert legend.get_title().get_text() == "LEGEND: Kähler salt kiln"
    entries = [t.get_text() for t in legend.get_texts()]
    assert entries[:11] == [
        "base, sill and channel webs: ifb-jm28",
        "floor slab: ifb-jm28",
        "walls: ifb-jm28",
        "burner port blocks: kaocrete-32-cm",
        "skewbacks: ifb-jm28",
        "arch: ifb-jm28",
        "fill over the arch: kaolite-2200",
        "door surround: ifb-jm28",
        "door: ifb-jm28",
        "chimney: firebrick-high-duty-jet-dp",
        "damper: firebrick-high-duty-jet-dp",
    ]
    assert "flame and gas path (schematic)" in entries
    assert "salt port off the section's plane" in entries
    assert "wall spy hole off the section's plane" in entries
    assert "spy holes ⌀2 in,\nnear the front" in words
    assert "the door, in front of the elevation" in entries
    assert "steel frame & tie rods: A36 steel" in entries
    assert len(entries) == 21


@pytest.mark.geometry
def test_the_plan_of_a_kiln_with_no_ports_is_cut_at_mid_height() -> None:
    bare = variant(burners__left=[], burners__right=[])
    fig = draw(bare, build(bare))
    assert "24 in above the floor" in fig.axes[2].get_title(loc="left")


# The heat


def test_the_shell_is_six_regions(kiln: BoxGasKiln) -> None:
    g = BoxGeometry.of(kiln)
    regions = {r.name: r for r in box_gas_heat.regions(kiln)}
    assert list(regions) == ["side walls", "port blocks", "back wall", "door", "arch", "base"]
    blocks = 4 * (9 * IN) ** 2
    # Each hot face is the chamber's own, door to back wall; each outside face reaches the
    # outside corners. The port blocks' faces come out of the side walls
    assert regions["side walls"].area(0.0) == pytest.approx(2 * g.door_to_back * g.height - blocks)
    assert regions["side walls"].area(g.wall) == pytest.approx(
        2 * g.body_length * (g.height + g.arch + g.base) - blocks
    )
    assert regions["port blocks"].area(0.0) == pytest.approx(blocks)
    assert regions["port blocks"].area(g.wall) == pytest.approx(blocks)
    assert regions["port blocks"].material.id == "kaocrete-32-cm"
    assert regions["back wall"].area(0.0) == pytest.approx(g.width * g.height + g.segment_area)
    assert regions["door"].thickness == pytest.approx(4.5 * IN)
    assert regions["door"].area(g.door) == pytest.approx(
        (g.width + 2 * g.lap) * (g.height + g.lap + g.top_lap) + g.segment_area
    )
    assert regions["arch"].thickness == pytest.approx(4.5 * IN)
    assert regions["arch"].area(0.0) == pytest.approx(g.arch_length * g.door_to_back)
    assert regions["base"].area(g.base) == pytest.approx(g.outside_width * g.body_length)


def test_the_steady_loss_by_hand(kiln: BoxGasKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    loss = box_gas_heat.steady_loss(kiln, rating)
    assert loss.total == pytest.approx(sum(r.heat_flow for r in loss.parts.values()))
    assert 10_000 < loss.total < 30_000
    assert box_gas_heat.steady_loss(kiln, rating - 300).total < loss.total
    # The thin door loses more through each square metre than the back wall behind it
    assert loss.parts["door"].heat_flow > loss.parts["back wall"].heat_flow
    # Dense port blocks leak far more for their size than the insulating brick round them
    walls, blocks = loss.parts["side walls"], loss.parts["port blocks"]
    regions = {r.name: r for r in box_gas_heat.regions(kiln)}
    assert blocks.heat_flow / regions["port blocks"].area(0.0) > 3 * (
        walls.heat_flow / regions["side walls"].area(0.0)
    )
    # A hand check of the back wall by its mean area and JM 28's mean k between its faces
    wall = loss.parts["back wall"]
    region = regions["back wall"]
    k_mean = region.material.k.integral(wall.surface, wall.hot_face) / (
        wall.hot_face - wall.surface
    )
    # Fourier's law through an area that grows with depth: q = k ΔT / ∫ dx / A(x)
    steps = 400
    dx = region.thickness / steps
    resistance = sum(dx / region.area((i + 0.5) * dx) for i in range(steps))
    by_hand = k_mean * (wall.hot_face - wall.surface) / resistance
    assert wall.heat_flow == pytest.approx(by_hand, rel=0.03)


def test_the_flame_keeps_less_the_hotter_the_gases_leave(kiln: BoxGasKiln) -> None:
    g = BoxGeometry.of(kiln)
    flame = box_gas_heat.flame(kiln)
    # Olsen's Rule 1: 10,000 BTU an hour for each cubic foot of chamber
    assert flame.gross / BTU_HR == pytest.approx(10_000 * g.chamber_volume / FT3, rel=1e-4)
    assert box_gas_heat.design_input(kiln) == pytest.approx(flame.gross)
    assert flame.fuel_rate * flame.products.fuel.hhv == pytest.approx(flame.gross)
    assert flame.products.fuel.name == "propane"
    # With the products cooled to 25 °C the kiln keeps the gas's net heat: propane's 46.3 of
    # its 50.3 MJ/kg gross (NIST), the water's latent heat lost
    assert flame.available(298.15) == pytest.approx(46.3 / 50.3, abs=0.004)
    rating = kiln.rating.temperature.kelvin()
    shares = [flame.available(t) for t in (298.15, 800.0, 1200.0, rating)]
    assert shares == sorted(shares, reverse=True)
    assert 0.25 < flame.available(rating) < 0.40
    assert flame.kept(rating) == pytest.approx(flame.gross * flame.available(rating))
    # More air through the kiln carries more heat up the flue
    lean = box_gas_heat.flame(variant(burners__air_ratio=1.5))
    assert lean.available(rating) < flame.available(rating)


def test_a_forced_air_burner_is_held_to_its_makers_rating(kiln: BoxGasKiln) -> None:
    # Ward's MB200: up to 270,000 BTU/hr, a 50 CFM blower (combustion-and-masonry.md §3.3)
    burner = box_gas_heat.power_burner("MB200")
    assert burner.most == pytest.approx(270_000 * BTU_HR)
    assert burner.blower == pytest.approx(50 * 0.3048**3 / 60)
    assert box_gas_heat.burner_count(kiln) == 4
    assert box_gas_heat.flame(kiln).gross / 4 < burner.most
    with pytest.raises(ValueError, match="no published rating for the forced-air burner 'Acme 9'"):
        box_gas_heat.flame(variant(burners__model="Acme 9"))
    # Four times Rule 1 would ask 357,000 BTU/hr of each burner
    with pytest.raises(ValueError, match="more than its rated 270,000"):
        box_gas_heat.flame(variant(burners__firing_rate="40000 Btu/hr/ft**3"))
    with pytest.raises(ValueError, match="no fuel 'wood'"):
        box_gas_heat.flame(variant(burners__fuel="wood"))
    with pytest.raises(ValueError, match="needs a burner"):
        box_gas_heat.flame(variant(burners__left=[], burners__right=[]))


def test_the_gas_path_from_the_ports_to_the_chimneys_top(kiln: BoxGasKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    path = gas_path.gas_path(kiln, rating)
    flame = box_gas_heat.flame(kiln)
    assert path.fuel == pytest.approx(flame.fuel_rate)
    assert path.air == pytest.approx(flame.fuel_rate * flame.products.air)
    assert path.air_ratio == pytest.approx(1.1)
    assert [leg.name for leg in path.legs] == [
        "round the setting",
        "the ports down to the floor",
        "into the floor's front slot",
        "the slot, past the slab",
        "turn under the slab",
        "into the channels",
        "channels under the floor",
        "the floor down to the channels",
        "collecting channel, each side",
        "up into the chimney",
        "chimney",
        "chimney, its height",
        "chimney top",
    ]
    # What the damper takes up is every column's lift less every loss
    lift = sum(leg.buoyancy for leg in path.legs)
    loss = sum(leg.loss for leg in path.legs)
    assert path.surplus == pytest.approx(lift - loss)
    assert path.surplus > 0
    # The chimney runs from the channels' middle to its top: its 11 ft and the drop to them.
    # Its front is the kiln's back wall up to the arch's top
    rho_gas = flame.products.props(rating)[0]
    rho_room = 101_325 * 28.85 / (8314.46 * kiln.site.ambient.kelvin())
    stack = (11 * 12 + 4.5 + 2.25) * IN
    up = gas_path.stack(kiln)
    assert up.height == pytest.approx(stack)
    assert (up.width / IN, up.depth / IN, up.thickness / IN) == pytest.approx((9.0, 7.0, 4.5))
    assert up.shared == pytest.approx(up.width)
    assert up.shared_to == pytest.approx(BoxGeometry.of(kiln).top + 6.75 * IN)
    assert up.material.id == "firebrick-high-duty-jet-dp"
    # Its gas cools on its own walls, so each piece lifts at its own temperature: by hand,
    # (ρ_room − ρ_gas) g over each piece's height; less than the uncooled column's
    rise = Settled(up, kiln.site.ambient.kelvin()).rise(flame.products, path.gas, rating)
    by_hand = sum((rho_room - flame.products.props(t)[0]) * 9.80665 * up.piece for t in rise.gas)
    chimney = next(leg for leg in path.legs if leg.name == "chimney, its height")
    assert chimney.buoyancy == pytest.approx(by_hand, rel=0.005)
    assert chimney.buoyancy < (rho_room - rho_gas) * 9.80665 * stack
    assert (path.stack, path.top) == pytest.approx((rise.mean, rise.leaving))
    # A narrow flue 11 ft tall: the gas leaves some 450 °C cooler than it came in
    assert rating > path.stack > path.top
    assert rating - path.top == pytest.approx(450, abs=40)
    # Downdraft: inside the kiln the hot gas is pushed down against its own buoyancy
    down = next(leg for leg in path.legs if leg.name == "the ports down to the floor")
    assert down.buoyancy == pytest.approx(-(rho_room - rho_gas) * 9.80665 * 23.5 * IN, rel=0.005)
    # All the gas passes every piece: ρ v A is the fuel and the air, slot, channels and chimney
    areas = {leg.name: leg.area / IN**2 for leg in path.legs}
    assert areas["the slot, past the slab"] == pytest.approx(30 * 4.5)
    assert areas["channels under the floor"] == pytest.approx(3 * 9 * 4.5)
    assert areas["chimney top"] == pytest.approx(9 * 7)
    cooled = {
        "chimney": flame.products.props(rise.mean)[0],
        up.zones[-1]: flame.products.props(rise.gas[-1])[0],
    }
    for leg in path.legs:
        if leg.area:
            rho = cooled.get(leg.zone, rho_gas)
            assert rho * leg.velocity * leg.area == pytest.approx(path.gas)
    # Each blower's air, by hand: the air's mass over the room's density and the four burners
    assert path.blower_air == pytest.approx(path.air / rho_room / 4, rel=0.005)
    assert path.blower_air < path.blower_rating
    # A cooler chamber: denser gas, slower through the same passages, longer in the chamber,
    # and less lift from the chimney
    cool = gas_path.gas_path(kiln, 900.0)
    assert cool.residence > path.residence
    assert cool.legs[-1].velocity < path.legs[-1].velocity
    cold = gas_path.gas_path(kiln, kiln.site.ambient.kelvin() + 100)
    assert cold.surplus < path.surplus
    # The chimney's brick cold, as when the kiln is lit: it takes more from the gas and lifts
    # less than warmed through, at any chamber temperature
    chilled = gas_path.gas_path(kiln, rating, cold=True)
    assert chilled.top < path.top - 200
    assert chilled.surplus < path.surplus
    assert gas_path.gas_path(kiln, cold.chamber, cold=True).surplus < cold.surplus


def test_the_flame_and_the_heat_it_gives_the_ware(kiln: BoxGasKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    path = gas_path.gas_path(kiln, rating)
    # Propane in 10 % excess air: an adiabatic flame near 2180 K (2267 K at no excess)
    assert 2140 < path.flame_temperature < 2220
    assert box_gas_heat.flame(kiln).kept(path.flame_temperature) == pytest.approx(0.0, abs=1e-3)
    # Round the setting the gas creeps: laminar between the setting and the wall, where the
    # Nusselt number is 7.541 on the hydraulic diameter (Lienhard Table 7.4)
    g = BoxGeometry.of(kiln)
    clearance = g.width * g.depth - g.setting_width * g.setting_depth
    wetted = 2 * (g.width + g.depth) + 2 * (g.setting_width + g.setting_depth)
    k_gas = box_gas_heat.flame(kiln).products.props(rating)[2]
    assert path.clearance_velocity < 1.0
    assert path.convection == pytest.approx(7.541 * k_gas / (4 * clearance / wetted))
    # The gas's own radiation, linearised: 4 ε σ T³, far more than its convection
    assert 0.03 < path.gas_emissivity < 0.2
    assert path.radiation == pytest.approx(4 * path.gas_emissivity * 5.670374419e-8 * rating**3)
    assert path.radiation > 10 * path.convection


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"burners__left": [], "burners__right": []}, "no burner ports has no gas path"),
        ({"setting__width": "30 in", "setting__depth": "36 in"}, "no way past it"),
    ],
)
def test_a_path_that_can_not_be_worked_is_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        gas_path.flues(variant(**change))


def test_a_shorter_chimney_pulls_less(kiln: BoxGasKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    stub = variant(chimney__height="5 ft")
    assert gas_path.gas_path(stub, rating).surplus < gas_path.gas_path(kiln, rating).surplus - 5


def test_the_floor_slab_takes_its_own_heat(kiln: BoxGasKiln) -> None:
    slab = box_gas_heat.floor_slab(kiln)
    density = 890.0  # JM 28, kg/m³ (the library)
    assert slab.mass == pytest.approx(30 * 31.5 * 4.5 * IN3 * density)
    unsourced = next(m.id for m in library.materials().values() if m.specific_heat is None)
    with pytest.raises(ValueError, match="so the slab can't be fired"):
        box_gas_heat.floor_slab(variant(hearth__material=unsourced))


@pytest.mark.slow
def test_the_firing_accounts_for_all_the_fuels_heat(kiln: BoxGasKiln) -> None:
    loaded = box_gas_heat.fire(kiln)
    empty = box_gas_heat.fire(kiln, loaded=False)
    assert loaded.reached
    assert empty.reached
    assert loaded.load_mass == pytest.approx((355 + 264) * 0.45359237)
    assert loaded.time_to_target is not None
    assert empty.time_to_target is not None
    assert loaded.time_to_target > empty.time_to_target
    for run in (loaded, empty):
        for point in run.points[1:]:
            # The fuel's heat goes to the brick, the room, the load and the flue, nowhere else
            total = point.stored + point.lost + point.load + point.flue
            assert total == pytest.approx(run.power, rel=1e-6)
        temps = [p.chamber for p in run.points]
        assert temps == sorted(temps)
    # The flue takes more of the fuel's heat as the chamber climbs
    assert loaded.points[-1].flue > loaded.points[10].flue
    assert all(p.load == 0.0 for p in empty.points)


def test_a_source_far_too_big_is_refused() -> None:
    round_kiln = load(EXAMPLES / "skutt-km-1227-3.yaml")
    assert isinstance(round_kiln, RoundElectricKiln)
    with pytest.raises(ValueError, match="the source is far too big"):
        firing.fire(heat.regions(round_kiln), Elements(1e12), ambient=294.0, target=1500.0)


# The report


@pytest.mark.slow
@pytest.mark.geometry
def test_the_report_checks_the_model_against_the_book(kiln: BoxGasKiln, solid: BoxSolid) -> None:
    result = report(kiln, solid)
    assert {c.name: c.verdict for c in result.checks} == {
        "Outside width": "agrees",
        "Stacking space": "agrees",
        "Door to the back wall's inside": "agrees",
    }
    assert {c.name: c.verdict for c in result.rules} == {
        "Burner input for the chamber's size": "agrees",
        "Burners within their rating": "agrees",
        "Holds its rated temperature": "agrees",
        "Reaches cone 10": "agrees",
        "Blowers bring the air": "agrees",
        "Chimney carries the gases away": "agrees",
        "Brick limit, walls": "agrees",
        "Brick limit, arch": "agrees",
        "Brick limit, door": "agrees",
        "Brick limit, hearth": "agrees",
        "Brick limit, port blocks": "agrees",
        "Steel frame & arch tie rods": "agrees",
    }
    data = json.loads(json.dumps(result.to_dict()))
    assert data["path"]["draft_left_over_Pa"] > 0
    assert data["path"]["blower_air_m3_per_s"] < data["path"]["blower_rating_m3_per_s"]
    assert data["path"]["legs"][0]["name"] == "round the setting"
    assert data["geometry"]["chamber_volume_m3"] == pytest.approx(35.66 * FT3, rel=1e-3)
    assert data["geometry"]["chimney_top_m"] == pytest.approx(11 * 0.3048)
    assert data["flame"]["kept_share_at_rating"] == pytest.approx(0.353, abs=0.01)
    assert data["firing"]["reached"] is True
    assert len(data["choices"]) == 49
    assert data["geometry"]["door_width_m"] == pytest.approx(39 * IN)
    assert data["geometry"]["door_height_m"] == pytest.approx((48 + RISE + 7) * IN)
    text = result.markdown()
    assert "## The gas's path at 2345 °F, burners full on" in text
    assert "| chimney top | 63 in² |" in text
    assert "| port blocks |" in text
    assert "each burner's blower brings 16 cu ft of air a minute, of the 50" in text
    assert "| Outside width | 45 in | 45 in | agrees |" in text
    assert "| Stacking space | 16 cu ft | 16 cu ft | agrees |" in text
    assert "| Door to the back wall's inside | 40.5 in | 40.5 in | agrees |" in text
    assert "10,000 BTU/cu ft/hr" in text
    assert "4 burners at 89,153 BTU/hr each, 33% of the rating" in text
    assert "BTU/hr (104.5 kW) of propane" in text
    assert "brings the kiln, with 619 lb of ware and shelves, to 2345 °F" in text
    assert len(heat_chart(kiln, result).axes) == 2


@pytest.mark.slow
@pytest.mark.geometry
def test_a_report_says_where_the_kiln_falls_short() -> None:
    """Too little fire, a brick below the rating, one with no limit, nothing printed."""
    unrated = next(
        m.id
        for m in library.materials().values()
        if m.max_service is None and m.specific_heat is not None
    )
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["burners"]["firing_rate"]["value"] = "3000 Btu/hr/ft**3"
    data["door"]["material"]["value"] = "ifb-k23"
    data["arch"]["material"]["value"] = unrated
    del data["printed"]
    weak = BoxGasKiln.model_validate(data)
    result = report(weak, build(weak))
    assert result.checks == ()
    assert {c.name: c.verdict for c in result.rules} == {
        "Burner input for the chamber's size": "differs",
        "Burners within their rating": "agrees",
        "Holds its rated temperature": "differs",
        "Reaches cone 10": "differs",
        "Blowers bring the air": "agrees",
        "Chimney carries the gases away": "agrees",
        "Brick limit, walls": "agrees",
        "Brick limit, door": "differs",  # K-23 to 2300 °F under a 2345 °F rating
        "Brick limit, hearth": "agrees",
        "Brick limit, port blocks": "agrees",
        "Steel frame & arch tie rods": "agrees",
    }
    text = result.markdown()
    assert "does not reach it" in text
    assert "does not bring the kiln, empty, to 2345 °F" in text


@pytest.mark.slow
@pytest.mark.geometry
def test_building_the_kiln_writes_its_files(tmp_path: Path) -> None:
    result, written = build_kiln(DESIGN, tmp_path / "out")
    assert result.kiln.name == "Kähler salt kiln"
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
