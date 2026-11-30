"""V1 sizing-vs-physics thermal seam (ADR 0017, module review item 4).

Exposes the leaf burner-port table, thin temperature / heat-input accessors, and the isolated
steady heat-loss seam needed by kept sizing modules without directly importing v1 thermal physics
(``simulation``, ``target``, ``slow``, ``gas``, ``electric``, ``fire``, ``hybrid``, or ``report``).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

from kilndesigner import cones
from kilndesigner.heatloss import HeatLoss, heat_loss
from kilndesigner.model import Kiln
from kilndesigner.units import Q_, Quantity, parse_quantity, si
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat.constants import CONTINUOUS_FRACTION

# #2 diesel at 100 psi, Olsen p.214 (kiln-reference / fire.py)
OIL_BTU_PER_GAL = 132_000.0

# Burner ports by model: ("round", diameter, diameter) or ("rect", width, height) in inches,
# optional burner body (diameter, length) in inches, and source citation.
BURNER_PORTS: dict[str, tuple[tuple[str, float, float], tuple[float, float] | None, str]] = {
    "GACO MR750": (
        ("round", 3.5, 3.5),
        (2.5, 8.0),
        "Ward's port, an inch wider than the 2.5 in head; the same as Robinson's 3½ in "
        "hole for MR-750s (kiln-hardware.md §1.1 [S1] [S30] [S6], derived)",
    ),
    "GACO MR100": (
        ("rect", 4.5, 5.0),
        None,
        "4½ × 5 in, half a brick by two courses, as Pitelka built for MR-100s "
        "(kiln-hardware.md §1.1 [S4] [S5]). The burner's size is not sourced.",
    ),
}
_RANSOME = {
    "Ransome B1": (8.5, 1.875),
    "Ransome B2": (10.5, 2.75),
    "Ransome B3": (12.0, 3.25),
    "Ransome B4": (17.0, 3.75),
    "Ransome B5": (21.0, 5.0),
}
for _model, (_length, _end) in _RANSOME.items():
    BURNER_PORTS[_model] = (
        ("round", _end + 1, _end + 1),
        (_end, _length),
        f"Ward's port, an inch wider than the burner's {_end:g} in larger end, taken as the head; "
        "the catalogue doesn't say which end is the head (kiln-hardware.md §1.1, §1.2 [S1] [S9], "
        "derived)",
    )


def _firing_top_temperature(kiln: Kiln) -> tuple[Quantity, str]:
    firing = kiln.firing
    if firing.top_temperature is not None:
        return firing.top_temperature, "kiln.firing.top_temperature"
    if firing.cone is not None:
        return cones.cone_temperature(firing.cone, firing.final_rate), cones.CONE_SOURCE
    raise NotModelledError("kiln.firing has neither top_temperature nor cone")


def top_temperature_quantity(kiln: Kiln, *, report: Any = None) -> tuple[Quantity, str]:
    """Return top firing temperature as a Pint ``Quantity`` and its provenance string.

    Precedence:
    1. V2 report (``V2Report.heat.numbers`` or ``V2HeatReport.numbers``) ``target_temperature``.
    2. V1 report (``Report.heat_loss`` or ``HeatLoss``) parsed ``top_temperature``.
    3. ``kiln.firing.top_temperature`` or ``cones.cone_temperature(cone, final_rate)``.
    """
    if report is not None:
        heat = getattr(report, "heat", None) if hasattr(report, "heat") else report
        numbers = getattr(heat, "numbers", None)
        if isinstance(numbers, Mapping) and "target_temperature" in numbers:
            return Q_(float(numbers["target_temperature"]), "K"), "v2 report target_temperature"

        loss = getattr(report, "heat_loss", None) if hasattr(report, "heat_loss") else report
        top_text = getattr(loss, "top_temperature", None)
        if isinstance(top_text, str) and top_text.strip():
            return parse_quantity(top_text), "v1 report top_temperature"

    return _firing_top_temperature(kiln)


def steady_heat_loss(
    kiln: Kiln,
    *,
    loss: HeatLoss | None = None,
    ambient: Quantity | None = None,
    inside: Quantity | None = None,
) -> HeatLoss:
    """Return steady-state heat loss for ``kiln`` (isolating ``kilndesigner.heatloss``)."""
    if loss is not None:
        return loss
    return heat_loss(kiln, ambient=ambient, inside=inside)


def outside_face_temperature_k(
    kiln: Kiln,
    faces: Iterable[str],
    *,
    loss: HeatLoss | None = None,
) -> float:
    """Return the hottest outside surface temperature in Kelvin across ``faces``."""
    face_set = frozenset(faces)
    if not face_set:
        raise NotModelledError("faces must contain at least one face name")
    solved = steady_heat_loss(kiln, loss=loss)
    cold_temps = [
        float(face_res.layers[-1].cold_side_k)
        for face_res in solved.faces
        if face_res.face in face_set and face_res.layers
    ]
    if not cold_temps:
        requested = ", ".join(sorted(face_set))
        raise NotModelledError(f"no solved outside face temperatures for {requested}")
    return max(cold_temps)


def hot_face_temperature(kiln: Kiln, face: str = "walls", *, report: Any = None) -> float:
    """Return hot-face temperature in Kelvin from a V1/V2 report or ``kiln.firing``.

    Precedence:
    1. V2 report (``V2Report.heat.numbers`` or ``V2HeatReport.numbers``) for ``face`` or
       ``target_temperature``.
    2. V1 report (``Report.heat_loss`` or ``HeatLoss``) matching ``face``'s first layer
       ``hot_side_k``, or parsed ``top_temperature``.
    3. ``kiln.firing.top_temperature`` or ``cones.cone_temperature(cone, final_rate)``.
    """
    if report is not None:
        heat = getattr(report, "heat", None) if hasattr(report, "heat") else report
        numbers = getattr(heat, "numbers", None)
        if isinstance(numbers, Mapping):
            for key in (f"{face}_hot_face_temperature", f"hot_face_{face}", "target_temperature"):
                if key in numbers:
                    return float(numbers[key])

        loss = getattr(report, "heat_loss", None) if hasattr(report, "heat_loss") else report
        for face_res in getattr(loss, "faces", ()) or ():
            if getattr(face_res, "face", None) == face and getattr(face_res, "layers", ()):
                return float(face_res.layers[0].hot_side_k)
        top_text = getattr(loss, "top_temperature", None)
        if isinstance(top_text, str) and top_text.strip():
            return float(si(parse_quantity(top_text), "K"))

    return float(si(_firing_top_temperature(kiln)[0], "K"))


def input_watts(kiln: Kiln, *, report: Any = None) -> float:
    """Return installed electric power or burner/oil input rate in Watts.

    Precedence when ``report`` is given:
    1. V2 report ``heat.numbers`` (``input_watts`` or ``installed_watts``).
    2. V1 report ``electric.installed_watts``, ``gas.design_input_btu_hr``, or
       ``fire.full_fire_btu_hr``.
    3. Explicit ratings on ``kiln.heat`` (``electric.power`` or NEC 210.20(A) continuous circuit
       limit, explicit ``gas.burners.rating * count``, or oil ``oil_burners * oil_rate``).
    """
    if report is not None:
        heat = getattr(report, "heat", None) if hasattr(report, "heat") else report
        numbers = getattr(heat, "numbers", None)
        if isinstance(numbers, Mapping):
            for key in ("input_watts", "installed_watts"):
                if key in numbers:
                    return float(numbers[key])

        electric_res = getattr(report, "electric", None)
        if electric_res is not None:
            return float(electric_res.installed_watts)
        gas_res = getattr(report, "gas", None)
        if gas_res is not None:
            return float(si(Q_(gas_res.design_input_btu_hr, "BTU/hr"), "W"))
        fire_res = getattr(report, "fire", None)
        if fire_res is not None and fire_res.full_fire_btu_hr > 0:
            return float(si(Q_(fire_res.full_fire_btu_hr, "BTU/hr"), "W"))

    electric = kiln.heat.electric
    if electric is not None:
        if electric.power is not None:
            return float(si(electric.power, "W"))
        supply = electric.supply
        root3 = math.sqrt(3) if supply.phase == 3 else 1.0
        return float(
            root3 * si(supply.voltage, "V") * CONTINUOUS_FRACTION * si(supply.breaker, "A")
        )

    gas = kiln.heat.gas
    if gas is not None:
        if gas.burners.rating is not None and gas.burners.count is not None:
            return float(si(gas.burners.rating, "W") * gas.burners.count)
        raise NotModelledError(
            "gas input watts requires a report or explicit burners.rating and burners.count"
        )

    fire = kiln.heat.fire
    if (
        fire is not None
        and fire.fuel == "oil"
        and fire.oil_burners is not None
        and fire.oil_rate is not None
    ):
        btu_hr = fire.oil_burners * si(fire.oil_rate, "gallon/hour") * OIL_BTU_PER_GAL
        return float(si(Q_(btu_hr, "BTU/hr"), "W"))

    raise NotModelledError("heat input watts is not modelled without a report or explicit rating")


__all__ = [
    "BURNER_PORTS",
    "OIL_BTU_PER_GAL",
    "HeatLoss",
    "hot_face_temperature",
    "input_watts",
    "outside_face_temperature_k",
    "steady_heat_loss",
    "top_temperature_quantity",
]
