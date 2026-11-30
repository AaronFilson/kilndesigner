"""The design schema's fields for the reference kilns' measurements (2026-11-18): port shapes and
states, a row's arches across, sloped floors, chambers that differ in width and floor, flue sills,
and fireboxes placed by chamber."""

import math
from pathlib import Path

import pytest
from pydantic import ValidationError

from kilndesigner.designfile import load_design
from kilndesigner.model import (
    BetweenFlues,
    ChamberSize,
    Chimney,
    Damper,
    Firebox,
    OpenTop,
    Port,
    PortState,
    SprungArch,
    WidthAt,
)

EXAMPLES = Path(__file__).resolve().parents[2] / "examples" / "olsen"


def test_a_door_under_an_arch_from_the_floor() -> None:
    """Meaders David's 19½ × 25 in door, 5½ in left of the middle, under a half-circle springing
    from the floor (Fig 4-105): the front wall stands 25.8 in at its outer jamb, so it fits; 27 in
    doesn't."""
    k = load_design(EXAMPLES / "meaders-david.yaml")
    data = k.model_dump(mode="json", by_alias=True)
    data["loading"]["opening"] = {
        "width": "19.5 in",
        "height": "25 in",
        "across": "-5.5 in",
        "head": "flat",
    }
    assert type(k).model_validate(data).loading.opening is not None
    data["loading"]["opening"]["height"] = "27 in"
    with pytest.raises(ValidationError, match="above the wall's inside top"):
        type(k).model_validate(data)


def test_a_chimneys_height_as_a_band() -> None:
    c = Chimney.model_validate({"height": "73 in", "height_most": "119 in"})
    assert c.height_most is not None
    with pytest.raises(ValidationError):
        Chimney.model_validate({"height": "73 in", "height_most": "60 in"})


def test_stoke_holes_counted_and_timed() -> None:
    base = {"width": "10 ft", "length": "4 ft"}
    hole = {"width": "13.5 in", "height": "16 in"}
    assert Firebox.model_validate(base | {"stoke_hole": hole, "stoke_holes": 3}).stoke_holes == 3
    with pytest.raises(ValidationError):
        Firebox.model_validate(base | {"stoke_holes": 3})
    # Singh's: open hours 0–3, bricked up after (Olsen Table 5-1)
    p = Port.model_validate(
        hole
        | {
            "states": [
                {"hours": ["0 hour", "3 hour"], "least": "100 percent"},
                {"hours": ["3 hour", "20 hour"], "least": "0 percent"},
            ]
        }
    )
    assert p.states is not None
    for bad in (
        {"hours": ["3 hour", "1 hour"], "least": "0 percent"},
        {"hours": ["0 hour", "3 hour"], "stage": 1, "least": "0 percent"},
    ):
        with pytest.raises(ValidationError):
            PortState.model_validate(bad)


def test_an_open_tops_cover() -> None:
    # Singh's low-fire kiln: shards 3 in thick over 80 % of the top (the owner, 2026-11-18)
    top = OpenTop.model_validate({"type": "open", "cover": "3 in", "covered": "80 percent"})
    assert top.cover is not None
    assert OpenTop.model_validate({"type": "open"}).cover is None


@pytest.mark.parametrize(
    "spec",
    [
        {"covered": "80 percent"},
        {"cover": "0 in"},
        {"cover": "3 in", "covered": "0 percent"},
        {"cover": "3 in", "covered": "120 percent"},
    ],
)
def test_an_open_tops_cover_refused(spec: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        OpenTop.model_validate({"type": "open", **spec})


@pytest.mark.parametrize(
    ("spec", "area"),
    [
        ({"width": "12 in", "height": "18 in"}, 216.0),
        ({"diameter": "5 in"}, math.pi * 25 / 4),
        # Moveros' mouth, two stones leaning together (Olsen Fig 6-3): the dataset's 297 in²
        ({"width": "22 in", "height": "27 in", "shape": "triangle"}, 297.0),
        # Niñodaguia's 18 × 27 in round-headed mouth (Fig 6-14): the dataset's 451–486 in²
        ({"width": "18 in", "height": "27 in", "shape": "round_head"}, 18 * 18 + math.pi * 81 / 2),
        (
            {"width": "10 in", "height": "13 in", "shape": "pointed"},
            (13 - math.sqrt(3) / 2 * 10) * 10 + 100 * (math.pi / 3 - math.sqrt(3) / 4),
        ),
    ],
)
def test_a_ports_area_by_its_shape(spec: dict[str, str], area: float) -> None:
    assert Port.model_validate(spec).area_in2() == pytest.approx(area)


@pytest.mark.parametrize(
    "spec",
    [
        {"diameter": "5 in", "shape": "triangle"},
        {"width": "20 in", "height": "9 in", "shape": "round_head"},
        {"width": "10 in", "height": "8 in", "shape": "pointed"},
        {
            "width": "9 in",
            "height": "7 in",
            "states": [{"least": "0 percent"}, {"least": "100 percent"}],
        },
    ],
)
def test_a_port_that_cant_be(spec: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Port.model_validate(spec)


def test_a_ports_states_over_the_firing() -> None:
    """Kitade's fire mouth: open for chamber 1's stage, closed after (p.202)."""
    p = Port.model_validate(
        {
            "width": "12 in",
            "height": "18 in",
            "states": [{"stage": 1, "least": "100 percent"}, {"stage": 2, "least": "0 percent"}],
        }
    )
    assert p.states is not None
    assert [s.stage for s in p.states] == [1, 2]
    with pytest.raises(ValidationError):
        PortState.model_validate({"least": "60 percent", "most": "40 percent"})


def test_a_dampers_states_by_the_clock() -> None:
    """The fast-fire's log (Olsen p.309): ¾ closed at the start, fully open for the last half hour;
    no damper size printed."""
    d = Damper.model_validate(
        {
            "states": [
                {"hours": ["0 hour", "1.33 hour"], "least": "25 percent"},
                {"hours": ["4.33 hour", "4.83 hour"], "least": "100 percent"},
            ]
        }
    )
    assert d.states is not None
    assert d.port is None
    same = {"hours": ["0 hour", "1 hour"], "least": "25 percent"}
    with pytest.raises(ValidationError):
        Damper.model_validate({"states": [same, same]})


def test_a_tunnels_crown_and_floor_by_station() -> None:
    """Kannofen's level crown over its stepped floor (Fig 6-37)."""
    w = WidthAt.model_validate(
        {"at": "1.5 m", "width": "1.04 m", "crown": "1.69 m", "floor": "15 cm"}
    )
    assert w.crown is not None
    assert w.floor is not None
    assert WidthAt.model_validate({"at": "0 m", "width": "1 m"}).crown is None
    with pytest.raises(ValidationError):
        WidthAt.model_validate({"at": "0 m", "width": "1 m", "crown": "0 m"})


def test_a_rows_arches_across() -> None:
    assert SprungArch.model_validate({"rise": "24 in", "across": True}).across
    with pytest.raises(ValidationError):
        SprungArch.model_validate({"rise": "24 in", "across": True, "tube": True})


def test_a_chamber_of_its_own_width_and_floor() -> None:
    s = ChamberSize.model_validate(
        {"depth": "145 in", "width": "53 in", "step": "-6 in", "fall": "4 in"}
    )
    assert s.step is not None
    with pytest.raises(ValidationError):
        ChamberSize.model_validate({"depth": "1 ft", "width": "0 in"})
    with pytest.raises(ValidationError):
        ChamberSize.model_validate(
            {
                "depth": "1 ft",
                "width": "4 ft",
                "widths": [{"at": "0 in", "width": "4 ft"}, {"at": "1 ft", "width": "3 ft"}],
            }
        )


def test_a_chambers_own_arch_peak() -> None:
    """Bidai's arches peak 49, 62 and 56 % along their chambers (Fig 4-36, scaled)."""
    s = ChamberSize.model_validate({"depth": "46 in", "peak_at": "62 percent"})
    assert s.peak_at is not None
    for bad in ("0 percent", "100 percent"):
        with pytest.raises(ValidationError):
            ChamberSize.model_validate({"depth": "46 in", "peak_at": bad})


def test_flues_with_a_sill() -> None:
    f = BetweenFlues.model_validate(
        {"count": 3, "port": {"width": "12 in", "height": "11 in"}, "sill": "16 in"}
    )
    assert f.sill is not None


def test_fireboxes_placed_by_chamber() -> None:
    base = {"width": "9 in", "length": "4 ft"}
    assert Firebox.model_validate(base | {"count": 2, "chambers": [1, 2]}).chambers == [1, 2]
    with pytest.raises(ValidationError):
        Firebox.model_validate(base | {"count": 2, "chambers": [1]})
    with pytest.raises(ValidationError):
        Firebox.model_validate(base | {"count": 2, "chambers": [1, 1]})
