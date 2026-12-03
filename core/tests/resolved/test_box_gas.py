"""The resolved box gas kiln: the Kählers' salt kiln against Olsen's two sections of it.

The printed figures are Figs 5-17 and 5-18 (The Kiln Book, 4th ed., p.136) and the text's 16 cu ft
of stacking space; docs/research/olsen-kilns.md, `kahler-salt`, records them.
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
from kilndesigner.resolved.drawing import cut, extents
from kilndesigner.resolved.firing import Elements
from kilndesigner.resolved.model import RoundElectricKiln
from kilndesigner.resolved.solid import MM

EXAMPLES = Path(__file__).parents[3] / "examples" / "resolved"
DESIGN = EXAMPLES / "kahler-salt.yaml"
IN = 0.0254
IN3 = IN**3
FT3 = 0.3048**3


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
    assert len(values) == 50
    assert all((v.source is None) != (v.choice is None) for _, v in values)
    chosen = [path for path, _ in kiln.choices()]
    assert len(chosen) == 26
    assert "burners.model" in chosen
    assert "flue.route" in chosen
    assert "spy_holes.heights[2]" in chosen
    assert "chamber.width" not in chosen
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
    assert (g.depth + g.door) / IN == pytest.approx(40.5)  # Fig 5-18 prints 40½
    assert g.outside_depth / IN == pytest.approx(48.0)
    assert g.setting_volume / FT3 == pytest.approx(16.0)  # the text's 16 cu ft of stacking
    # A 3¾ in rise on a 30 in span: R = (15² + 3.75²) / (2 × 3.75)
    assert g.radius / IN == pytest.approx(31.875)
    assert g.half_angle == pytest.approx(math.asin(15 / 31.875))
    assert g.crown / IN == pytest.approx(56.25)
    assert g.bottom / IN == pytest.approx(-16.5)
    assert [x / IN for x in g.flue_centres] == pytest.approx([-10.0, 0.0, 10.0])
    # The chamber: the box to the arch line and the segment under the arch
    segment = 31.875**2 * (g.half_angle - math.sin(g.half_angle) * math.cos(g.half_angle))
    assert g.segment_area / IN**2 == pytest.approx(segment)
    assert g.chamber_volume / IN3 == pytest.approx((30 * 48 + segment) * 36)
    assert g.chamber_volume / FT3 == pytest.approx(31.58, abs=0.005)
    assert [(p.wall, round(p.y / IN, 3), round(p.z / IN, 3)) for p in g.ports] == [
        ("left", -13.5, 18.0),
        ("left", -13.5, 39.0),
        ("right", 13.5, 9.0),
        ("right", 13.5, 28.0),
    ]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"arch__rise": "0 in"}, "rises more than nothing"),
        ({"arch__rise": "20 in"}, "no more than half its span"),
        ({"hearth__gap": "18 in"}, "leave no slab"),
        ({"hearth__flues": 4}, "exit flues don't fit"),
        ({"hearth__flues": 0}, "exit flues don't fit"),
        ({"setting__width": "40 in"}, "bigger than the chamber"),
        ({"setting__depth": "40 in"}, "bigger than the chamber"),
        ({"burners__left": ["47 in"]}, "between the floor and the arch line"),
        ({"burners__right": ["1 in"]}, "between the floor and the arch line"),
        ({"burners__from_end": "1 in"}, "runs into an end wall"),
        ({"spy_holes__heights": ["48 in"]}, "spy hole must lie"),
    ],
)
def test_geometry_that_can_not_be_built_is_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        BoxGeometry.of(variant(**change))


# The solid


@pytest.mark.geometry
def test_the_solid_is_the_kiln_part_by_part(solid: BoxSolid) -> None:
    g = solid.geometry
    volumes = {p.name: p.solid.volume / MM**3 / IN3 for p in solid.parts}
    assert list(volumes) == [
        "base",
        "floor slab",
        "left wall",
        "right wall",
        "back wall",
        "door",
        "arch",
    ]
    # In cubic inches, each from the figures' sizes
    assert volumes["base"] == pytest.approx(45 * 48 * 12 - 3 * 9 * 36 * 4.5)
    assert volumes["floor slab"] == pytest.approx(30 * 27 * 4.5)
    assert volumes["left wall"] == pytest.approx(7.5 * 36 * 52.5 - 2 * 4.5 * 5 * 7.5)
    assert volumes["right wall"] == pytest.approx(volumes["left wall"])
    assert volumes["back wall"] == pytest.approx(45 * 7.5 * 60.75)
    assert volumes["door"] == pytest.approx(45 * 4.5 * 60.75 - 3 * math.pi * 0.75**2 * 4.5)
    # The arch: the ring's sector between the springings' radial lines, the chamber's depth long
    assert volumes["arch"] * IN3 == pytest.approx(g.arch_volume, rel=1e-6)
    assert g.arch_volume / IN3 == pytest.approx(g.half_angle * (36.375**2 - 31.875**2) * 36)
    size = solid.compound.bounding_box().size
    assert pytest.approx(45.0) == size.X / MM / IN
    assert pytest.approx(48.0) == size.Y / MM / IN
    assert pytest.approx(72.75) == size.Z / MM / IN
    assert solid.count("wall") == 3


# The drawings


@pytest.mark.geometry
def test_the_sections_are_cut_from_the_solid(solid: BoxSolid) -> None:
    front = cut(solid, bd.Plane.XZ)
    # The arch's curve is drawn as short chords, so its crown is held to a fiftieth of an inch
    assert extents(front) == pytest.approx((-22.5, 22.5, -16.5, 56.25), abs=0.02)
    # Across the middle: the base (one piece, notched by its three flues), the slab, the two
    # side walls and the arch; the end walls lie off the plane
    assert sorted(c.kind for c in front) == ["arch", "base", "floor", "wall", "wall"]
    assert [len(c.loops) for c in front if c.kind == "base"] == [1]
    side = cut(solid, bd.Plane.YZ)
    assert extents(side) == pytest.approx((-22.5, 25.5, -16.5, 56.25))
    # The door is cut through its three spy holes: four pieces
    assert [len(c.loops) for c in side if c.kind == "door"] == [4]
    # The clear inside between the door and the back wall, on the cut faces themselves
    door = [x for c in side if c.kind == "door" for loop in c.loops for x, _ in loop]
    back = [x for c in side if c.kind == "wall" for loop in c.loops for x, _ in loop]
    assert min(back) - max(door) == pytest.approx(36.0)


@pytest.mark.geometry
def test_the_sheet_carries_its_dimensions_and_its_choices(
    kiln: BoxGasKiln, solid: BoxSolid
) -> None:
    fig = draw(kiln, solid)
    words = " | ".join(t.get_text() for ax in fig.axes for t in ax.texts)
    assert "30 in (762) inside" in words
    assert "36 in (914) inside" in words
    assert words.count("45 in (1143) outside") == 2  # the front section's and the plan's
    assert words.count("48 in (1219) outside") == 2  # the side section's and the plan's
    assert "40½ in (1029)" in words
    assert words.count("48 in (1219) to the arch line") == 2
    assert "72¾ in (1848)" in words
    assert "3 exit flues 4½ in × 9 in under the slab" in words
    assert "burner port\n18 in up,\nnear the front" in words
    assert "burner port\n9 in up,\nnear the back" in words
    assert "spy hole ⌀1½ in, 11 in up" in words
    assert "burners.model = GACO MR750" in " ".join(words.split())
    assert "gas path (schematic)" in words
    assert "riser and chimney\n9 in × 7 in,\nto " in words
    assert "9 in above the floor" in fig.axes[2].get_title(loc="left")


@pytest.mark.geometry
def test_the_plan_of_a_kiln_with_no_ports_is_cut_at_mid_height() -> None:
    bare = variant(burners__left=[], burners__right=[])
    fig = draw(bare, build(bare))
    assert "24 in above the floor" in fig.axes[2].get_title(loc="left")


# The heat


def test_the_shell_is_five_regions(kiln: BoxGasKiln) -> None:
    g = BoxGeometry.of(kiln)
    regions = {r.name: r for r in box_gas_heat.regions(kiln)}
    assert list(regions) == ["side walls", "back wall", "door", "arch", "base"]
    # Each hot face is the chamber's own; each outside face reaches the outside corners
    assert regions["side walls"].area(0.0) == pytest.approx(2 * g.depth * g.height)
    assert regions["side walls"].area(g.wall) == pytest.approx(
        2 * g.outside_depth * (g.height + g.arch + g.base)
    )
    assert regions["back wall"].area(0.0) == pytest.approx(g.width * g.height + g.segment_area)
    assert regions["door"].thickness == pytest.approx(4.5 * IN)
    assert regions["arch"].area(0.0) == pytest.approx(g.arch_length * g.depth)
    assert regions["base"].area(g.base) == pytest.approx(g.outside_width * g.outside_depth)


def test_the_steady_loss_by_hand(kiln: BoxGasKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    loss = box_gas_heat.steady_loss(kiln, rating)
    assert loss.total == pytest.approx(sum(r.heat_flow for r in loss.parts.values()))
    assert 10_000 < loss.total < 30_000
    assert box_gas_heat.steady_loss(kiln, rating - 300).total < loss.total
    # The thin door loses more through each square metre than the back wall behind it
    assert loss.parts["door"].heat_flow > loss.parts["back wall"].heat_flow
    # A hand check of the back wall by its mean area and JM 28's mean k between its faces
    wall = loss.parts["back wall"]
    region = box_gas_heat.regions(kiln)[1]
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
    flame = box_gas_heat.flame(kiln)
    # Four MR-750s at the 75,000 BTU/hr Olsen gives them on natural gas at 8 in w.c. (p.222)
    assert flame.gross == pytest.approx(300_000 * 0.29307107, rel=1e-4)
    assert flame.fuel_rate * flame.products.fuel.hhv == pytest.approx(flame.gross)
    # With the products cooled to 25 °C the kiln keeps the gas's net heat: methane's 50.0 of
    # its 55.5 MJ/kg gross (NIST), the water's latent heat lost
    assert flame.available(298.15) == pytest.approx(50.0 / 55.5, abs=0.003)
    rating = kiln.rating.temperature.kelvin()
    shares = [flame.available(t) for t in (298.15, 800.0, 1200.0, rating)]
    assert shares == sorted(shares, reverse=True)
    assert 0.25 < flame.available(rating) < 0.40
    assert flame.kept(rating) == pytest.approx(flame.gross * flame.available(rating))
    # More air through the kiln carries more heat up the flue
    lean = box_gas_heat.flame(variant(burners__air_ratio=1.5))
    assert lean.available(rating) < flame.available(rating)


def test_a_fuel_that_is_not_worked_is_refused() -> None:
    with pytest.raises(ValueError, match="no fuel 'wood'"):
        box_gas_heat.flame(variant(burners__fuel="wood"))


def test_a_burners_rating_is_its_makers_at_the_designs_pressure() -> None:
    btu_hr = 0.29307107
    # Natural gas at half the rated pressure, through the same orifice: √½ of the rating
    low = variant(burners__pressure="4 inH2O")
    assert box_gas_heat.burner_rating(low) == pytest.approx(
        75_000 * math.sqrt(0.5) * btu_hr, rel=1e-4
    )
    # Propane, by Ward's published curve: 121,570 BTU/hr at 5 psi
    propane = variant(burners__fuel="propane", burners__pressure="5 psi")
    assert box_gas_heat.burner_rating(propane) == pytest.approx(121_570 * btu_hr, rel=1e-4)
    assert box_gas_heat.flame(propane).products.fuel.name == "propane"
    with pytest.raises(ValueError, match="no published ratings for 'Acme 9'"):
        box_gas_heat.burner_rating(variant(burners__model="Acme 9"))
    with pytest.raises(ValueError, match="Ransome B1 has no published rating on natural gas"):
        box_gas_heat.burner_rating(variant(burners__model="Ransome B1"))
    with pytest.raises(ValueError, match="outside its published"):
        box_gas_heat.burner_rating(variant(burners__fuel="propane"))  # 8 in w.c. of propane


def test_the_chimney_draws_more_air_than_the_burners_need(kiln: BoxGasKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    path = gas_path.gas_path(kiln, rating)
    flame = box_gas_heat.flame(kiln)
    assert path.fuel == pytest.approx(flame.fuel_rate)
    assert path.air == pytest.approx(flame.fuel_rate * flame.products.air)
    assert path.air_ratio == pytest.approx(1.1)
    # The draft left over is every column's lift less every loss, and the damper's to take up
    lift = sum(leg.buoyancy for leg in path.legs)
    loss = sum(leg.loss for leg in path.legs)
    assert path.surplus == pytest.approx(lift - loss)
    assert path.surplus > 0
    assert path.most_air_ratio > path.air_ratio
    # The chimney's lift by hand: (ρ_room − ρ_gas) g H over its 11 ft and the drop to the channels
    rho_gas = flame.products.props(rating)[0]
    rho_room = 101_325 * 28.85 / (8314.46 * kiln.site.ambient.kelvin())
    stack = (11 * 12 + 4.5 + 2.25) * IN
    chimney = next(leg for leg in path.legs if leg.name == "riser and chimney, its height")
    assert chimney.buoyancy == pytest.approx((rho_room - rho_gas) * 9.80665 * stack, rel=0.005)
    # Downdraft: inside the kiln the hot gas is drawn down against its own buoyancy
    down = next(leg for leg in path.legs if leg.name == "the ports down to the floor")
    assert down.buoyancy < 0
    # All the gas goes up the one chimney: ρ v A there is the fuel and the air
    top = path.legs[-1]
    assert top.name == "chimney top"
    assert rho_gas * top.velocity * top.area == pytest.approx(path.gas)
    assert top.area == pytest.approx(9 * 7 * IN**2)
    # It divides between the two floor gaps, a little more by the back, the shorter way
    assert 0.40 < path.front_share < 0.50
    gaps = [leg for leg in path.legs if "floor gap, past the slab" in leg.name]
    assert sum(rho_gas * leg.velocity * leg.area for leg in gaps) == pytest.approx(path.gas)
    # A cooler chamber: denser gas, slower through the same passages, longer in the chamber
    cool = gas_path.gas_path(kiln, 900.0)
    assert cool.residence > path.residence
    assert cool.legs[-1].velocity < top.velocity


def test_the_flame_and_the_heat_it_gives_the_ware(kiln: BoxGasKiln) -> None:
    rating = kiln.rating.temperature.kelvin()
    path = gas_path.gas_path(kiln, rating)
    # Methane in 10 % excess air: an adiabatic flame near 2140 K (2226 K at no excess)
    assert 2100 < path.flame_temperature < 2180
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
        ({"flue__route": "side"}, "no flue route 'side'"),
        ({"burners__left": [], "burners__right": []}, "no burner ports has no gas path"),
        ({"setting__width": "30 in", "setting__depth": "36 in"}, "no way past it"),
    ],
)
def test_a_path_that_can_not_be_worked_is_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        gas_path.flues(variant(**change))


def test_a_chimney_too_short_draws_too_little_air() -> None:
    stub = variant(flue__chimney_height="1 ft")
    path = gas_path.gas_path(stub, stub.rating.temperature.kelvin())
    assert path.most_air_ratio < path.air_ratio
    assert path.surplus < 0


def test_the_floor_slab_takes_its_own_heat(kiln: BoxGasKiln) -> None:
    slab = box_gas_heat.floor_slab(kiln)
    density = 890.0  # JM 28, kg/m³ (the library)
    assert slab.mass == pytest.approx(30 * 27 * 4.5 * IN3 * density)
    unsourced = next(m.id for m in library.materials().values() if m.specific_heat is None)
    with pytest.raises(ValueError, match="so the slab can't be fired"):
        box_gas_heat.floor_slab(variant(hearth__material=unsourced))


@pytest.mark.slow
def test_the_firing_accounts_for_all_the_fuels_heat(kiln: BoxGasKiln) -> None:
    loaded = box_gas_heat.fire(kiln)
    empty = box_gas_heat.fire(kiln, loaded=False)
    assert loaded.reached
    assert empty.reached
    assert loaded.load_mass == pytest.approx((315 + 264) * 0.45359237)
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
        "Holds its rated temperature": "agrees",
        # Orton tabulates cone 10 at 60 °C/h only; the loaded kiln ends its climb slower
        "Reaches cone 10": "differs",
        "Chimney draws the burners' air": "agrees",
        "Brick limit, walls": "agrees",
        "Brick limit, arch": "agrees",
        "Brick limit, door": "agrees",
        "Brick limit, hearth": "agrees",
    }
    data = json.loads(json.dumps(result.to_dict()))
    assert data["path"]["most_air_ratio"] > 1.1
    assert data["path"]["legs"][0]["name"] == "burner ports"
    assert "## The gas's path at 2345 °F, burners full on" in result.markdown()
    assert "| chimney top | 63 in² |" in result.markdown()
    assert data["geometry"]["chamber_volume_m3"] == pytest.approx(31.58 * FT3, rel=1e-3)
    assert data["flame"]["kept_share_at_rating"] == pytest.approx(0.325, abs=0.01)
    assert data["firing"]["reached"] is True
    assert len(data["choices"]) == 26
    text = result.markdown()
    assert "| Outside width | 45 in | 45 in | agrees |" in text
    assert "| Stacking space | 16 cu ft | 16 cu ft | agrees |" in text
    assert "9,499 BTU/cu ft/hr" in text
    assert "BTU/hr (87.9 kW) of natural gas (methane)" in text
    assert "brings the kiln, with 579 lb of ware and shelves, to 2345 °F" in text
    assert len(heat_chart(kiln, result).axes) == 2


@pytest.mark.slow
@pytest.mark.geometry
def test_a_report_says_where_the_kiln_falls_short() -> None:
    """Burners too small, a brick below the rating, one with no limit, nothing printed."""
    unrated = next(
        m.id
        for m in library.materials().values()
        if m.max_service is None and m.specific_heat is not None
    )
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    data["burners"]["pressure"]["value"] = "1 inH2O"  # 26,500 BTU/hr a burner
    data["door"]["material"]["value"] = "ifb-k23"
    data["arch"]["material"]["value"] = unrated
    del data["printed"]
    weak = BoxGasKiln.model_validate(data)
    result = report(weak, build(weak))
    assert result.checks == ()
    assert {c.name: c.verdict for c in result.rules} == {
        "Burner input for the chamber's size": "differs",
        "Holds its rated temperature": "differs",
        "Reaches cone 10": "differs",
        "Chimney draws the burners' air": "agrees",
        "Brick limit, walls": "agrees",
        "Brick limit, door": "differs",  # K-23 to 2300 °F under a 2345 °F rating
        "Brick limit, hearth": "agrees",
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
