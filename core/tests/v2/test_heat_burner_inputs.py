"""The burners the book prints, at their supply pressure (ADR 0017 decision 13; `burners.py`;
`docs/research/burner-inputs.md`): the design's burners from the published charts, and the printed
orifices by Olsen's orifice equation (p.216), checked against the book's own printed figures."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kilndesigner.units import parse_quantity
from kilndesigner.v2.heat import burners as bu


def _gas_kiln(
    *,
    fuel: str = "natural_gas",
    wanted: int | None = 10,
    model: str | None = "GACO MR750",
    rating: str | None = None,
    pressure: str | None = "8 inch_H2O",
    has_gas: bool = True,
    has_pressure_attr: bool = True,
) -> SimpleNamespace:
    if not has_gas:
        return SimpleNamespace(heat=SimpleNamespace(gas=None))
    supply = (
        SimpleNamespace(pressure=parse_quantity(pressure) if pressure is not None else None)
        if has_pressure_attr
        else SimpleNamespace(type="tank", gallons=500)
    )
    burners = SimpleNamespace(
        wanted=wanted,
        model=model,
        rating=parse_quantity(rating) if rating is not None else None,
    )
    return SimpleNamespace(
        heat=SimpleNamespace(gas=SimpleNamespace(fuel=fuel, burners=burners, supply=supply))
    )


def test_the_orifice_equation_gives_the_books_figures() -> None:
    """Olsen's orifice equation at K 0.80 (p.216) on each table's gas: Ward's #38 at 7 in. w.c. on
    natural gas, 35,424 BTU/hr (p.230, his worked example); his propane #38 at 11 in., 71,990
    (p.232); Gas Appliance's #32 on natural gas at 8 in., 54,000 (p.220–221, on Fig 8-39's
    1,100 BTU/ft³); Table 8-7's #18 at 10 in., about 191,000 on propane and 211,700 on butane
    (olsen-kilns.md, the three-chamber kiln's note)."""
    assert bu.orifice(38, 7.0, "natural_gas") == pytest.approx(35_424, rel=0.005)
    assert bu.orifice(38, 11.0, "propane") == pytest.approx(71_990, rel=0.005)
    assert bu.orifice(32, 8.0, "natural_gas_1100") == pytest.approx(54_000, rel=0.005)
    assert bu.orifice(18, 10.0, "propane") == pytest.approx(191_000, rel=0.005)
    assert bu.orifice(18, 10.0, "butane") == pytest.approx(211_700, rel=0.01)
    with pytest.raises(bu.BurnerError, match="no size"):
        bu.orifice(99, 8.0, "propane")
    with pytest.raises(bu.BurnerError, match="low pressure"):
        bu.orifice(32, 2 * bu.IN_WC_PER_PSI, "propane")


def test_the_kit_24s_burners() -> None:
    """Olsen's 24 kit: ten burners (p.174), MR-750 or MR-100 at 75,000 or 100,000 BTU/hr on
    natural gas at 8 in. w.c. (p.222): 750,000 or 1,000,000 BTU/hr; its printed propane firing
    through the #32 natural-gas orifices at most 4 in. w.c. (p.221, the general example of orifice
    sizing, ADR 0017 decision 16): 56,700 BTU/hr each, 567,000 for ten."""
    kit = bu.design_input(_gas_kiln(fuel="natural_gas", wanted=10, model="GACO MR750"))
    assert kit.count == 10
    assert kit.total == pytest.approx(750_000, rel=1e-5)  # Pint's in. w.c. against 27.68 a psi

    mr100_at_10 = bu.design_input(
        _gas_kiln(fuel="natural_gas", wanted=10, model="GACO MR100", pressure="10 inch_H2O")
    )
    assert mr100_at_10.count == 10
    assert mr100_at_10.each == pytest.approx(100_000 * (10 / 8) ** 0.5, rel=1e-4)

    mr100 = bu.carried(100_000, 8 / bu.IN_WC_PER_PSI, 8 / bu.IN_WC_PER_PSI, "natural_gas")
    assert 10 * mr100 == pytest.approx(1_000_000)
    assert 10 * bu.orifice(32, 4.0, "propane") == pytest.approx(567_000, rel=0.002)


def test_the_printed_burners_of_the_other_gas_kilns() -> None:
    """The three-chamber kiln: six Eclipse TR-80s, 214,200 BTU/hr each at 10 in. w.c. on a #18
    (p.224), 1,285,200 at peak (the design's rating); Bowen Mountain's eight MR-750s on propane at
    11 in. w.c. (assumed: p.215, p.227), GACO's published 72,000 each on its low-pressure orifice,
    576,000; W16's four burners, a #34 at 8 in. w.c. on natural gas (p.228): 45,400 each by the
    orifice equation, 181,500, against the 50,000 each (200,000) printed and Rule 4's 45 ft³/hr a
    burner (p.227–228)."""
    three = bu.design_input(
        _gas_kiln(
            fuel="propane",
            wanted=6,
            model=None,
            rating="214200 BTU/hr",
            pressure="10 inch_H2O",
        )
    )
    assert three.total == pytest.approx(1_285_200)
    assert bu.orifice(18, 10.0, "propane") < three.each < bu.orifice(18, 10.0, "butane") * 1.01

    bowen = bu.design_input(
        _gas_kiln(fuel="propane", wanted=8, model="GACO MR750", pressure="11 inch_H2O")
    )
    assert (bowen.count, bowen.each) == (8, 72_000)
    assert "low-pressure orifice" in bowen.how

    w16 = bu.orifice(34, 8.0, "natural_gas")
    assert w16 == pytest.approx(45_380, rel=0.005)
    assert 4 * w16 < 200_000


def test_a_library_burner_on_propane_and_what_isnt_given() -> None:
    """A library burner on propane above 2 psi reads its published curve (the MR-750 at 5 psi,
    121,570 BTU/hr); refused where no source gives the input: no gas burners, no rating and no
    library burner, no count, no pressure at the burners, unknown model, a burner with no
    natural-gas rating on natural gas, or out-of-range pressures."""
    assert bu.design_input(
        _gas_kiln(fuel="propane", model="GACO MR750", pressure="5 psi")
    ).each == pytest.approx(121_570, rel=1e-6)

    with pytest.raises(bu.BurnerError, match="outside its published"):
        bu.design_input(_gas_kiln(fuel="propane", model="GACO MR750", pressure="25 psi"))

    with pytest.raises(bu.BurnerError, match="no gas burners"):
        bu.design_input(_gas_kiln(has_gas=False))

    with pytest.raises(bu.BurnerError, match="how many"):
        bu.design_input(_gas_kiln(wanted=None))

    with pytest.raises(bu.BurnerError, match="isn't sourced"):
        bu.design_input(_gas_kiln(model=None, rating=None))

    with pytest.raises(bu.BurnerError, match="no pressure"):
        bu.design_input(_gas_kiln(fuel="propane", has_pressure_attr=False))

    with pytest.raises(bu.BurnerError, match="no pressure"):
        bu.design_input(_gas_kiln(fuel="propane", pressure=None))

    with pytest.raises(bu.BurnerError, match="no published ratings"):
        bu.design_input(_gas_kiln(fuel="propane", model="Unknown Burner", pressure="5 psi"))

    with pytest.raises(bu.BurnerError, match="no natural-gas rating"):
        bu.design_input(_gas_kiln(fuel="natural_gas", model="Ransome B3"))

    with pytest.raises(bu.BurnerError, match="low pressure only"):
        bu.design_input(_gas_kiln(fuel="natural_gas", model="GACO MR750", pressure="15 inch_H2O"))
