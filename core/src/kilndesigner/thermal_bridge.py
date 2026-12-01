"""V1 sizing-vs-physics thermal seam (ADR 0017, module review item 4).

Exposes the leaf burner-port table, thin temperature / heat-input accessors, and a self-contained
steady-wall heat-loss solve built directly on :mod:`kilndesigner.thermal.wall` and
:mod:`kilndesigner.thermal.surface`, without importing v1 thermal physics (``heatloss``,
``heatloss_checks``, ``simulation``, ``target``, ``slow``, ``gas``, ``electric``, ``fire``,
``hybrid``, or ``report``).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

from pydantic import BaseModel, ConfigDict

from kilndesigner import cones
from kilndesigner.castable import resolve_material
from kilndesigner.foundation import CONCRETE_K, CONCRETE_K_SOURCE
from kilndesigner.model import Face, Kiln
from kilndesigner.shape import chamber_shape
from kilndesigner.thermal.surface import FixedSurface, StillAirSurface, Surface
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import Q_, Quantity, parse_quantity, si
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.heat.constants import CONTINUOUS_FRACTION
from kilndesigner.working import Finding, Step, show

# CIBSE Guide C Table C3.7 (electric-and-thermal.md §4.7, [S52])
EMISSIVITY: dict[str, float] = {
    "painted": 0.95,
    "oxidised_steel": 0.79,
    "rolled_steel_sheet": 0.6,
}
EMISSIVITY_SOURCE = "CIBSE Guide C Table C3.7; electric-and-thermal.md §4.7 [S52]"
# Dry mineral soil, Lienhard Table A.2 (masonry-materials.md [M1]); soil under a hot floor dries
SOIL_K = 1.0  # W/(m·K)
GROUND_SOURCE = (
    "Incropera Table 4.1 case 10, a disk on a semi-infinite medium, S = 2D; dry soil k from "
    "Lienhard Table A.2; thermal-properties.md §8 [T39] [T40]"
)
METHOD_SOURCE = (
    "Layered wall with k(T), iterated surface temperature, as ASTM C680; natural convection by "
    "Churchill–Chu and Lloyd–Moran; electric-and-thermal.md §6"
)


class LayerResult(BaseModel):
    """Steady-state solved temperatures across one lining layer."""

    model_config = ConfigDict(frozen=True)

    material: str
    thickness: str
    hot_side: str
    cold_side: str
    hot_side_k: float
    cold_side_k: float


class FaceResult(BaseModel):
    """Steady-state solved heat loss and layer temperatures for one kiln face."""

    model_config = ConfigDict(frozen=True)

    face: Face
    inside_area: str
    outside_area: str
    heat_loss: str
    surface_temperature: str
    layers: list[LayerResult]


class HeatLoss(BaseModel):
    """Whole-kiln steady-state heat loss result."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    top_temperature: str
    ambient: str
    total: str
    total_watts: float
    faces: list[FaceResult]
    working: list[Step]
    findings: list[Finding]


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


def _solve_steady_heat_loss(
    kiln: Kiln,
    *,
    ambient: Quantity | None = None,
    inside: Quantity | None = None,
) -> HeatLoss:
    """Solve steady-state wall conduction for each face on :mod:`kilndesigner.thermal.wall`."""
    if inside is not None:
        top = inside
        top_step = Step(name="Inside temperature", value=show(inside))
    else:
        top, source = _firing_top_temperature(kiln)
        top_step = Step(name="Top temperature", value=show(top), reference=source)

    air = ambient if ambient is not None else kiln.site.ambient
    t_in, t_air = si(top, "K"), si(air, "K")
    emissivity = EMISSIVITY[kiln.shell.finish]
    temp_unit, area_unit, len_unit = (
        ("degF", "ft**2", "in") if kiln.units == "us" else ("degC", "m**2", "mm")
    )

    working: list[Step] = [
        top_step,
        Step(name="Air around the kiln", value=show(air, temp_unit)),
        Step(
            name="Shell emissivity",
            value=show(emissivity),
            inputs={"finish": kiln.shell.finish},
            reference=EMISSIVITY_SOURCE,
        ),
    ]
    findings: list[Finding] = []
    faces: list[FaceResult] = []
    total = 0.0

    fire = kiln.heat.fire
    over_fire = fire is not None and any(fb.position == "under" for fb in fire.fireboxes)
    found = kiln.chamber.foundation
    grounded = (kiln.chamber.on_ground or found is not None) and not over_fire

    for shape in chamber_shape(kiln).faces():
        floor = shape.face == "floor"
        if over_fire and floor:
            # Fire on both sides: floor heat stays in the firing and isn't counted.
            continue

        layers = kiln.lining.for_face(shape.face, door_face=kiln.door_face)
        materials = [resolve_material(kiln, layer.material) for layer in layers]
        slabs = [
            Slab(m.id, si(layer.thickness, "m"), m.k)
            for m, layer in zip(materials, layers, strict=True)
        ]

        platform = found if floor else None
        on_slab = False
        if platform is not None and platform.thickness is not None:
            on_slab = True
            slabs.append(Slab("platform", si(platform.thickness, "m"), CONCRETE_K))
            working.append(
                Step(
                    name="Platform under the floor",
                    value=f"{show(platform.thickness, len_unit)} of {platform.material}, on soil",
                    formula="λ = 1.36 − 0.136(θ/100) + 0.0057(θ/100)² W/(m·K), θ in °C",
                    reference=CONCRETE_K_SOURCE,
                )
            )

        thickness = sum(s.thickness for s in slabs)
        ground_surface = grounded and floor
        if ground_surface:
            # Incropera Table 4.1 case 10: disk on a semi-infinite medium, S = 2D -> h = 8k/(πD).
            ground_d = math.sqrt(4 * shape.area_at(thickness) / math.pi)
            ground_h = 8 * SOIL_K / (math.pi * ground_d)
            surface: Surface = FixedSurface(ground_h)
            working.append(
                Step(
                    name="Ground under the floor",
                    value=show(Q_(ground_h, "W/(m**2*K)"), "W/(m**2*K)"),
                    formula="h = 8k/(πD), D = √(4A/π): a disk on a semi-infinite solid, S = 2D",
                    inputs={
                        "soil k (dry mineral soil)": f"{SOIL_K:g} W/(m·K)",
                        "D": show(Q_(ground_d, "m"), len_unit),
                    },
                    reference=GROUND_SOURCE,
                )
            )
        else:
            surface = StillAirSurface(
                shape.orientation, shape.characteristic_length(thickness), emissivity
            )

        result = solve_wall(slabs, t_in, t_air, surface, area=shape.area_at)
        total += result.heat_flow
        temps = result.temperatures[: len(layers) + 1]
        layer_results = [
            LayerResult(
                material=m.id,
                thickness=show(layer.thickness, len_unit),
                hot_side=show(Q_(temps[i], "K"), temp_unit),
                cold_side=show(Q_(temps[i + 1], "K"), temp_unit),
                hot_side_k=temps[i],
                cold_side_k=temps[i + 1],
            )
            for i, (m, layer) in enumerate(zip(materials, layers, strict=True))
        ]
        faces.append(
            FaceResult(
                face=shape.face,
                inside_area=show(Q_(shape.inside_area, "m**2"), area_unit),
                outside_area=show(Q_(result.outside_area, "m**2"), area_unit),
                heat_loss=show(Q_(result.heat_flow, "W"), "W"),
                surface_temperature=show(Q_(result.surface, "K"), temp_unit),
                layers=layer_results,
            )
        )
        working.append(
            Step(
                name=f"Heat loss, {shape.face}",
                value=show(Q_(result.heat_flow, "W"), "W"),
                formula="Q = A_out·h(Ts)·(Ts − T∞); ∫k dT across each layer = Q·∫dx/A(x)",
                inputs={
                    "outside surface": show(Q_(result.surface, "K"), temp_unit),
                    "surface coefficient h": show(
                        Q_(result.surface_coefficient, "W/(m**2*K)"), "W/(m**2*K)"
                    ),
                    "outside area": show(Q_(result.outside_area, "m**2"), area_unit),
                },
                reference=METHOD_SOURCE,
            )
        )
        if ground_surface:
            working.append(
                Step(
                    name="The ground's top face under the " + ("platform" if on_slab else "floor"),
                    value=show(Q_(result.surface, "K"), temp_unit),
                    formula="T_s from Q = A_out·h_g·(T_s − T∞), h_g the ground's (above)",
                    reference=GROUND_SOURCE,
                    note=(
                        "Where the "
                        + ("platform's underside" if on_slab else "floor's outside")
                        + " meets the soil, at steady state in dry soil."
                    ),
                )
            )

    if kiln.firing.chamber_cones is not None and inside is None:
        from kilndesigner.shell import chamber_cones_loss

        total, step = chamber_cones_loss(kiln, total, air)
        working.append(step)

    total_q = Q_(total, "W")
    if found is not None and found.thickness is not None and not over_fire:
        floor_note = "The floor loses heat through its platform into the ground."
    elif grounded:
        floor_note = "The floor loses heat into the ground."
    elif over_fire:
        floor_note = "The floor stands over its fireboxes and isn't counted."
    else:
        floor_note = (
            "The floor is taken as a hot plate facing down in open air, as on a stand; "
            "on a slab it would lose less."
        )
    working.append(
        Step(
            name="Total heat loss at top temperature",
            value=f"{show(total_q, 'kW')} ({show(total_q, 'BTU/hr', 3)})",
            formula=(
                "each chamber's share at its own cone (above)"
                if kiln.firing.chamber_cones is not None and inside is None
                else f"sum of the {len(faces)} faces"
            ),
            note=(
                "Conduction through the lining only, in steady state: air leaking at the door and "
                "spy holes, the flue gases and the heat stored in the walls and ware are not in "
                "it. " + floor_note
            ),
        )
    )
    if grounded:
        findings.append(
            Finding(
                level="info",
                message=(
                    "The floor is built on the ground: its loss is worked out as a disk on dry "
                    "soil at steady state."
                    + (
                        " The platform's thickness isn't given, so its own layer is left out."
                        if found is not None and found.thickness is None
                        else ""
                    )
                ),
                reference=GROUND_SOURCE,
            )
        )

    return HeatLoss(
        top_temperature=show(top, temp_unit),
        ambient=show(air, temp_unit),
        total=show(total_q, "kW"),
        total_watts=total,
        faces=faces,
        working=working,
        findings=findings,
    )


def steady_heat_loss(
    kiln: Kiln,
    *,
    loss: HeatLoss | None = None,
    ambient: Quantity | None = None,
    inside: Quantity | None = None,
) -> HeatLoss:
    """Return steady-state heat loss solved directly on :mod:`kilndesigner.thermal.wall`."""
    if loss is not None:
        return loss
    return _solve_steady_heat_loss(kiln, ambient=ambient, inside=inside)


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
    "FaceResult",
    "HeatLoss",
    "LayerResult",
    "hot_face_temperature",
    "input_watts",
    "outside_face_temperature_k",
    "steady_heat_loss",
    "top_temperature_quantity",
]
