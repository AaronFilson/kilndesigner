"""Direct ``KilnSpec`` -> ``v2/heat`` builders without ``kilndesigner.model`` or ``designfile``.

Translates ADR 0018 banded SI specifications (``KilnSpec``) into ``v2/heat`` primitives
(``gas.Fuel``, ``thermal.transient.Layer``, ``ground.Ground``, ``zone.Elements``, ``rays.Zone``,
``zone.Face``, ``zone.Opening``, ``zone.Flow``, and single-chamber ``zone.ZoneModel``).

Per ADR 0017 / ADR 0018, unprinted or open design data are never fabricated: missing required
fields raise :class:`HeatNotModelledError` naming the absent datum.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from fluids.atmosphere import ATMOSPHERE_1976  # pyright: ignore[reportMissingTypeStubs]

from kilndesigner.cones import cone_temperature
from kilndesigner.library import UnknownEntryError, alloy, material
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.errors import NotModelledError as _BaseNotModelledError
from kilndesigner.v2.heat import gas, gasrad, rays
from kilndesigner.v2.heat import sources as src
from kilndesigner.v2.heat.ground import DRY, Ground, Soil, ground
from kilndesigner.v2.heat.walls import CellWall, Outside, face_sides, grown, linear_area
from kilndesigner.v2.heat.zone import (
    CONVECTION,
    CONVECTION_NOTE,
    Elements,
    Face,
    Flow,
    Gas,
    Line,
    Opening,
    Setting,
    ZoneModel,
    fired_clay,
    line,
)
from kilndesigner.v2.spec import (
    Band,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    ElementsSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OpeningSpec,
    RoofSpec,
)
from kilndesigner.working import Step

type Emissivity = Literal["nominal", "low", "high"]
type Point3 = tuple[float, float, float]
type Tri = list[Point3]

NOMINAL_WSGG_TEMP_K = 1558.15  # cone 10 at 60 C/h, matching v2/heat/kiln.py
DEFAULT_AMBIENT_K = 294.15  # 21 C, matching walls.Outside.t_ambient default
CONTINUOUS_FRACTION = 0.8  # NEC 210.20(A) continuous load limit (80% of breaker)
WALL_FACES = ("left", "right", "front", "back", "floor", "roof")
CASTABLES = ("insulating_castable", "dense_castable")
EMISSIVITY_CLASS: dict[str, tuple[dict[str, str], float]] = {
    "nominal": (
        {
            "insulating_firebrick": "ifb-mpk125",
            "dense_firebrick": "dense-medium",
            "fibre_blanket": "fibre-normal",
            "insulating_castable": "ifb-mpk125",
            "dense_castable": "dense-medium",
            "stone": "dense-medium",
            "building_brick": "dense-medium",
        },
        src.HEMISPHERICAL.value,
    ),
    "low": (
        {
            "insulating_firebrick": "ifb-mpk140",
            "dense_firebrick": "dense-medium",
            "fibre_blanket": "fibre-parallel",
            "insulating_castable": "ifb-mpk140",
            "dense_castable": "dense-medium",
            "stone": "dense-medium",
            "building_brick": "dense-medium",
        },
        0.95,
    ),
    "high": (
        {
            "insulating_firebrick": "ifb-mpk125",
            "dense_firebrick": "dense-low",
            "fibre_blanket": "fibre-normal",
            "insulating_castable": "dense-low",
            "dense_castable": "dense-low",
            "stone": "dense-low",
            "building_brick": "dense-low",
        },
        1.0,
    ),
}
SHELL_FINISH_EMISSIVITY: dict[str, float] = {
    "painted": src.SHELL_EMISSIVITY["painted"],
    "oxidised-steel": src.SHELL_EMISSIVITY["oxidised_steel"],
    "oxidised_steel": src.SHELL_EMISSIVITY["oxidised_steel"],
    "rolled-steel-sheet": src.SHELL_EMISSIVITY["rolled_steel_sheet"],
    "rolled_steel_sheet": src.SHELL_EMISSIVITY["rolled_steel_sheet"],
    "bare-brick": src.HEMISPHERICAL.value,
    "plastered": src.HEMISPHERICAL.value,
    "earth": src.HEMISPHERICAL.value,
}


class HeatNotModelledError(_BaseNotModelledError):
    """Raised when a ``KilnSpec`` lacks required data or uses geometry/physics not yet modelled."""


NotModelledError = HeatNotModelledError


@dataclass(frozen=True)
class Load:
    """Setting envelope (m), mass (kg), surface emissivity, provenance, and ware passage gap (m)."""

    mass: float
    lo: Point3
    hi: Point3
    emissivity: float
    reference: str
    gap: float = src.SETTING_GAP[1]


@dataclass(frozen=True)
class Wood:
    """Wood as fired: wet-basis moisture fraction and net dry heating value (J/kg)."""

    moisture: float
    net_dry: float
    reference: str


@dataclass(frozen=True)
class ChamberGeometry:
    """Resolved SI geometry summary for a single chamber."""

    chamber_name: str
    plan: str
    length: float
    width: float
    diameter: float | None
    sides: int | None
    height: float
    roof_form: str
    roof_rise: float
    roof_spans: str | None
    floor_area: float
    volume: float
    on_ground: bool
    shell_emissivity: float
    ambient_k: float
    elevation_m: float | None


@dataclass(frozen=True)
class OpeningSummary:
    """Resolved SI summary of an opening (or opening array) in a ``KilnSpec``."""

    name: str
    role: str
    host: str | None
    face: str | None
    count: int | None
    width: float | None
    height: float | None
    diameter: float | None
    area_each: float | None
    total_area: float | None
    z_foot: float | None
    has_pattern: bool
    has_states: bool


@dataclass(frozen=True)
class CavitySpec:
    """Closed radiation cavity geometry built directly from a ``KilnSpec``."""

    chamber: ChamberGeometry
    zones: tuple[rays.Zone, ...]
    patches: tuple[rays.Patch, ...]
    face_names: tuple[str, ...]
    openings: tuple[OpeningSummary, ...]
    unplaced_openings: tuple[str, ...]
    volume: float


@dataclass(frozen=True)
class ChimneySummary:
    """Resolved SI summary of a chimney in a ``KilnSpec``."""

    name: str
    height: float | None
    profile: str | None
    section_shape: str | None
    width: float | None
    depth: float | None
    diameter: float | None
    area: float | None
    count: int


@dataclass(frozen=True)
class DraftInputs:
    """Pure ``v2/heat`` draft inputs extracted from a ``KilnSpec``."""

    draft_kinds: tuple[str, ...]
    ambient_k: float
    elevation_m: float | None
    pressure_pa: float
    inlets: tuple[OpeningSummary, ...]
    exits: tuple[OpeningSummary, ...]
    chimneys: tuple[ChimneySummary, ...]
    missing: tuple[str, ...]


def _point(band: Band | None, label: str) -> float:
    if band is None:
        raise HeatNotModelledError(f"{label}: missing from KilnSpec")
    val = band.point
    if not math.isfinite(val):
        raise HeatNotModelledError(f"{label}: unbounded band [{band.lo}, {band.hi}]")
    return float(val)


def _chamber(spec: KilnSpec, chamber_name: str | None = None) -> ChamberSpec:
    if not spec.chambers:
        raise HeatNotModelledError(f"{spec.id}: spec defines no chambers")
    if chamber_name is not None:
        try:
            return spec.chamber(chamber_name)
        except KeyError as exc:
            raise HeatNotModelledError(str(exc)) from None
    return spec.chambers[0]


def ambient_from_spec(spec: KilnSpec) -> float:
    """Ambient temperature (K) from ``spec.site.ambient`` or ``DEFAULT_AMBIENT_K``."""
    if spec.site is not None and spec.site.ambient is not None:
        return _point(spec.site.ambient, f"{spec.id}.site.ambient")
    return DEFAULT_AMBIENT_K


def elevation_from_spec(spec: KilnSpec) -> float | None:
    """Site elevation (m) from ``spec.site.elevation`` if given and bounded, else ``None``."""
    if spec.site is None or spec.site.elevation is None:
        return None
    return _point(spec.site.elevation, f"{spec.id}.site.elevation")


def shell_emissivity_from_spec(spec: KilnSpec, part: str | None = None) -> float:
    """Exterior shell emissivity from ``spec.shells_covering(part)`` or ``spec.shells``."""
    shells = spec.shells_covering(part) if part is not None else spec.shells
    if not shells:
        return src.SHELL_EMISSIVITY["oxidised_steel"]
    for sh in shells:
        if sh.finish is None:
            continue
        eps = SHELL_FINISH_EMISSIVITY.get(sh.finish)
        if eps is None:
            raise HeatNotModelledError(
                f"{spec.id}.{sh.name}.finish: unsupported shell finish {sh.finish!r}"
            )
        return eps
    return src.SHELL_EMISSIVITY["oxidised_steel"]


def _solid_from_spec(spec: KilnSpec, f: FuelSpec) -> gas.Fuel | None:
    """Build ``gas.solid`` from a complete ``FuelSpec`` when analysis, moisture, and NHV exist."""
    comp_map = {k.lower(): v for k, v in f.composition if v is not None}
    if not comp_map or f.moisture is None or f.heating_value is None:
        return None
    if f.heating_value_basis == "gross":
        return None
    if "c" not in comp_map or "h" not in comp_map or "o" not in comp_map:
        return None
    c = _point(comp_map["c"], f"{spec.id}.{f.name}.composition.c")
    h = _point(comp_map["h"], f"{spec.id}.{f.name}.composition.h")
    o = _point(comp_map["o"], f"{spec.id}.{f.name}.composition.o")
    n = _point(comp_map["n"], f"{spec.id}.{f.name}.composition.n") if "n" in comp_map else 0.0
    s = _point(comp_map["s"], f"{spec.id}.{f.name}.composition.s") if "s" in comp_map else 0.0
    ash = (
        _point(comp_map["ash"], f"{spec.id}.{f.name}.composition.ash") if "ash" in comp_map else 0.0
    )
    moist = _point(f.moisture, f"{spec.id}.{f.name}.moisture")
    nhv = _point(f.heating_value, f"{spec.id}.{f.name}.heating_value")
    kind = f.fuel_kind
    if kind not in ("wood", "coal", "oil"):
        return None
    return gas.solid(f.name, kind, (c, h, o, n, s, ash), moist, nhv, f"{spec.id}.{f.name}")


def fuel_from_spec(spec: KilnSpec, wood: Wood | gas.Fuel | Any | None = None) -> gas.Fuel:
    """Resolve ``v2/heat/gas.Fuel`` from a ``KilnSpec`` (or explicit ``Wood`` / ``gas.Fuel``)."""
    has_electric = bool(spec.elements)
    has_burners = bool(spec.burners)
    has_oil_drips = bool(spec.oil_drips)
    has_fire = bool(spec.fireboxes) or has_oil_drips
    if has_electric and (has_burners or has_fire or spec.fuels):
        raise HeatNotModelledError(
            f"{spec.id}: elements beside burners or a fire (a hybrid) aren't modelled yet"
        )
    if has_electric:
        return gas.ELECTRIC
    if has_burners and has_fire:
        raise HeatNotModelledError(f"{spec.id}: one kind of heat at a time: gas burners or a fire")
    if has_burners:
        fuel_names = {b.fuel for b in spec.burners if b.fuel is not None}
        matched = (
            [f for f in spec.fuels if f.name in fuel_names] if fuel_names else list(spec.fuels)
        )
        kinds = [f.fuel_kind for f in matched if f.fuel_kind is not None]
        if not kinds:
            raise HeatNotModelledError(
                f"{spec.id}: gas fuel kind (propane or natural-gas) is not given in the spec"
            )
        kind = kinds[0]
        if kind == "propane":
            return gas.propane()
        if kind in ("natural-gas", "natural_gas", "methane"):
            return gas.natural_gas()
        raise HeatNotModelledError(
            f"{spec.id}: burner fuel {kind!r} is not modelled (only propane and natural-gas)"
        )
    if not spec.fuels:
        if has_oil_drips:
            if isinstance(wood, gas.Fuel) and wood.kind == "oil":
                return wood
            raise HeatNotModelledError(
                f"{spec.id}: oil: give the fuel's analysis, moisture and net dry heating value"
            )
        raise HeatNotModelledError(f"{spec.id}: no fuel or elements specified in KilnSpec")

    spec_kinds = {f.fuel_kind for f in spec.fuels}
    if isinstance(wood, gas.Fuel):
        if wood.kind not in spec_kinds:
            known = ", ".join(sorted(k or "unspecified" for k in spec_kinds))
            raise HeatNotModelledError(
                f"{spec.id}: spec burns {known}, the fuel given is {wood.kind}"
            )
        return wood

    if len(spec_kinds) > 1:
        raise HeatNotModelledError(
            f"{spec.id}: multiple fuel kinds {sorted(str(k) for k in spec_kinds)}; "
            "pass an explicit gas.Fuel"
        )
    kind = next(iter(spec_kinds))
    if kind is None:
        raise HeatNotModelledError(f"{spec.id}: fuel kind is not given in KilnSpec")
    if kind != "wood":
        for f in spec.fuels:
            built = _solid_from_spec(spec, f)
            if built is not None:
                return built
        raise HeatNotModelledError(
            f"{spec.id}: {kind}: give the fuel's analysis, moisture and net dry heating value "
            "(gas.solid); the spec lacks complete fuel data"
        )

    if wood is not None:
        return gas.wood(float(wood.moisture), float(wood.net_dry))

    for f in spec.fuels:
        built = _solid_from_spec(spec, f)
        if built is not None:
            return built
        if f.moisture is not None and f.heating_value is not None:
            if f.heating_value_basis == "gross":
                raise HeatNotModelledError(
                    f"{spec.id}.{f.name}: gross heating value without ultimate analysis "
                    "cannot be converted to net dry"
                )
            return gas.wood(
                _point(f.moisture, f"{spec.id}.{f.name}.moisture"),
                _point(f.heating_value, f"{spec.id}.{f.name}.heating_value"),
            )
        if f.library is not None:
            raise HeatNotModelledError(
                f"{spec.id}.{f.name}: wood library lookup {f.library!r} has no wood entry yet"
            )

    if (
        spec.site is not None
        and spec.site.wood_moisture is not None
        and spec.site.wood_heating_value is not None
    ):
        if spec.site.wood_heating_value_basis == "gross":
            raise HeatNotModelledError(
                f"{spec.id}.site.wood_heating_value: gross heating value without analysis "
                "cannot be converted to net dry"
            )
        return gas.wood(
            _point(spec.site.wood_moisture, f"{spec.id}.site.wood_moisture"),
            _point(spec.site.wood_heating_value, f"{spec.id}.site.wood_heating_value"),
        )

    raise HeatNotModelledError(
        f"{spec.id}: wood moisture and net dry heating value are not given in the spec or site"
    )


def rated_fuel_from_spec(spec: KilnSpec, fuel: gas.Fuel) -> float | None:
    """Rated burner fuel mass flow (kg/s) on the gas's HHV, or ``None`` if unrated."""
    if not spec.burners or fuel.hhv <= 0:
        return None
    total_watts = 0.0
    for b in spec.burners:
        if b.count is None or b.rating is None:
            return None
        count = _point(b.count, f"{spec.id}.{b.name}.count")
        rating = _point(b.rating, f"{spec.id}.{b.name}.rating")
        total_watts += count * rating
    return total_watts / fuel.hhv


def layer_from_spec(layer: LayerSpec) -> Layer:
    """Build ``thermal.transient.Layer`` from a ``LayerSpec`` via ``library.material``."""
    mat_id = layer.library or layer.material
    if not mat_id:
        raise HeatNotModelledError("lining layer has no material or library identifier")
    if layer.thickness is None:
        raise HeatNotModelledError(f"{mat_id}: layer thickness is missing")
    thickness = _point(layer.thickness, f"{mat_id}.thickness")
    if thickness <= 0:
        raise HeatNotModelledError(f"{mat_id}: layer thickness must be > 0, got {thickness}")
    try:
        m = material(mat_id)
    except UnknownEntryError:
        raise HeatNotModelledError(f"{mat_id!r}: unknown material in library") from None

    rho = si(parse_quantity(m.density), "kg/m**3")
    if m.specific_heat is None and m.kind in CASTABLES:
        cls = material(src.CASTABLE_CP_FROM).specific_heat
        assert cls is not None
        ts, cs = cls.to_points()
        cp = HeatCapacity(tuple(ts), tuple(cs))
    elif m.specific_heat is None:
        raise HeatNotModelledError(f"{mat_id}: no specific heat in library")
    else:
        ts, cs = m.specific_heat.to_points()
        if m.kind == "dense_firebrick" and ts[0] > src.FIRED_CLAY_AT:
            ts, cs = (src.FIRED_CLAY_AT, *ts), (src.FIRED_CLAY_CP.value, *cs)
        cp = HeatCapacity(tuple(ts), tuple(cs))
    return Layer(m.id, thickness, m.k, rho, cp)


def wall_layers_from_spec(lining: LiningSpec) -> tuple[Layer, ...]:
    """Convert all layers of a ``LiningSpec`` into ``Layer`` objects (hot face first)."""
    if not lining.layers:
        raise HeatNotModelledError(f"{lining.name}: lining has no layers")
    return tuple(layer_from_spec(layer) for layer in lining.layers)


def target_from_spec(
    spec: KilnSpec, chamber_name: str | None = None, final_rate: int = 60
) -> float:
    """Target firing temperature (K) from ``spec.firing.targets`` via temperature or Orton cone."""
    if spec.firing is None or not spec.firing.targets:
        raise HeatNotModelledError(f"{spec.id}: firing targets are not given")
    ch_name = (
        chamber_name
        if chamber_name is not None
        else (spec.chambers[0].name if spec.chambers else None)
    )
    candidates = [t for t in spec.firing.targets if ch_name is None or t.zone == ch_name]
    if not candidates:
        candidates = list(spec.firing.targets)
    end_targets = [t for t in candidates if t.is_end]
    pool = end_targets if end_targets else candidates
    for t in pool:
        if t.temperature is not None:
            return _point(t.temperature, f"{spec.id}.firing.targets.{t.name}.temperature")
    for t in pool:
        if t.cone is not None:
            try:
                q = cone_temperature(str(t.cone), final_rate)
            except ValueError as exc:
                raise HeatNotModelledError(f"{spec.id}: {exc}") from None
            return float(si(q, "K"))
    raise HeatNotModelledError(
        f"{spec.id}: firing target temperature and cone are both missing for zone {ch_name!r}"
    )


def firing_time_from_spec(spec: KilnSpec) -> float | None:
    """Documented firing duration (s) from ``spec.firing.time`` or ``target_time``, if given."""
    if spec.firing is None:
        return None
    if spec.firing.time is not None:
        return _point(spec.firing.time, f"{spec.id}.firing.time")
    if spec.firing.target_time is not None:
        return _point(spec.firing.target_time, f"{spec.id}.firing.target_time")
    return None


def _select_elements(spec: KilnSpec, chamber_name: str | None) -> ElementsSpec:
    if not spec.elements:
        raise HeatNotModelledError(f"{spec.id}: spec has no electric elements")
    if chamber_name is None:
        return spec.elements[0]
    for el in spec.elements:
        if any(part == chamber_name for part, _ in el.surfaces):
            return el
    raise HeatNotModelledError(f"{spec.id}: no elements on chamber {chamber_name!r}")


def elements_from_spec(
    spec: KilnSpec,
    chamber_name: str | None = None,
    *,
    faces: Sequence[Face] | None = None,
    areas: Mapping[str, float] | None = None,
    wire: tuple[float, float, int] | None = None,
    phases: int = 1,
    continuous_fraction: float = CONTINUOUS_FRACTION,
    final_rate: int = 60,
) -> Elements | None:
    """Build ``zone.Elements`` from ``spec.elements`` + ``library.alloy`` + continuous limit."""
    if not spec.elements:
        return None
    el = _select_elements(spec, chamber_name)
    target_ch = (
        chamber_name
        if chamber_name is not None
        else (spec.chambers[0].name if spec.chambers else None)
    )
    wall_names = [
        face_name
        for part, face_name in el.surfaces
        if (target_ch is None or part == target_ch) and face_name is not None
    ]
    if not wall_names:
        raise HeatNotModelledError(f"{spec.id}.{el.name}: element surfaces/walls are not given")
    if el.alloy is None:
        raise HeatNotModelledError(f"{spec.id}.{el.name}: element alloy is not given")
    try:
        a = alloy(el.alloy)
    except UnknownEntryError:
        raise HeatNotModelledError(f"{spec.id}.{el.name}: unknown alloy {el.alloy!r}") from None
    if el.voltage is None:
        raise HeatNotModelledError(f"{spec.id}.{el.name}: element supply voltage is not given")
    volts = _point(el.voltage, f"{spec.id}.{el.name}.voltage")

    phase_factor = 3**0.5 if phases == 3 else 1.0
    if el.power is not None:
        power = _point(el.power, f"{spec.id}.{el.name}.power")
        power_src = "the design's power"
    elif el.current is not None:
        curr = _point(el.current, f"{spec.id}.{el.name}.current")
        power = phase_factor * volts * curr
        power_src = "the design's current"
    elif el.breaker is not None:
        brk = _point(el.breaker, f"{spec.id}.{el.name}.breaker")
        power = phase_factor * volts * continuous_fraction * brk
        power_src = f"{continuous_fraction:.0%} of the {brk:g} A breaker"
    else:
        raise HeatNotModelledError(
            f"{spec.id}.{el.name}: element power, current, and breaker are all missing"
        )

    top_k = target_from_spec(spec, chamber_name=target_ch, final_rate=final_rate)
    ct = tuple((t + 273.15, c) for t, c in a.ct)

    if faces is not None and areas is not None:
        wanted = set(wall_names)
        lined = [k for k, f in enumerate(faces) if f.name.split(" ")[0] in wanted]
        if not lined:
            raise HeatNotModelledError(
                f"{spec.id}.{el.name}: element walls {sorted(wanted)} are not among chamber faces"
            )
        total = sum(areas[faces[k].name] for k in lined)
        shares = tuple((k, areas[faces[k].name] / total) for k in lined)
    else:
        shares = tuple((k, 1.0 / len(wall_names)) for k in range(len(wall_names)))

    return Elements(
        faces=shares,
        power=power,
        design=top_k,
        ct=ct,
        voltage=volts,
        phases=phases,
        wire=wire,
        reference=f"{a.name}: {a.source}; {power_src}",
    )


def _is_on_ground(ch: ChamberSpec) -> bool:
    return any(b in ("ground", "foundation", "earth", "soil") for b in ch.floor_below)


def _floor_thickness(ch: ChamberSpec) -> float | None:
    if ch.floor_thickness is not None and math.isfinite(ch.floor_thickness.point):
        return ch.floor_thickness.point
    for w in ch.walls:
        t = w.known_thickness
        if t is not None and math.isfinite(t.point):
            return t.point
    return None


def _plan_area(
    spec: KilnSpec, ch: ChamberSpec
) -> tuple[float, tuple[float, float] | None, float | None]:
    """Return ``(floor_area, (width_y, length_x) | None, diameter | None)``."""
    plan = ch.plan
    if plan == "circle" or (plan == "polygon" and ch.diameter is not None):
        dia = _point(ch.diameter, f"{spec.id}.{ch.name}.diameter")
        if plan == "polygon" and ch.sides is not None and ch.sides >= 3:
            n = ch.sides
            r = dia / 2.0
            area = n * r * r * math.tan(math.pi / n)
        else:
            area = math.pi * (dia / 2.0) ** 2
        return area, None, dia
    if plan == "rectangle":
        length = _point(ch.length, f"{spec.id}.{ch.name}.length")
        width = _point(ch.width, f"{spec.id}.{ch.name}.width")
        return length * width, (width, length), None
    raise HeatNotModelledError(f"{spec.id}.{ch.name}: unsupported or unsized chamber plan {plan!r}")


def ground_from_spec(spec: KilnSpec, soil: Soil = DRY, chamber_name: str | None = None) -> Ground:
    """Build ``v2/heat/ground.Ground`` for a chamber whose floor rests on the ground."""
    ch = _chamber(spec, chamber_name)
    if not ch.floor_below:
        raise HeatNotModelledError(f"{spec.id}.{ch.name}.floor_below: not given")
    if not _is_on_ground(ch):
        raise HeatNotModelledError(
            f"{spec.id}.{ch.name}: floor rests on {ch.floor_below}, not on ground"
        )
    a_in, box_sides, dia = _plan_area(spec, ch)
    t = _floor_thickness(ch) or 0.0
    if box_sides is not None:
        a_out = (box_sides[0] + 2.0 * t) * (box_sides[1] + 2.0 * t)
    else:
        assert dia is not None
        a_out = a_in * ((dia + 2.0 * t) / dia) ** 2
    return ground(a_out, soil, max(8.0, 4.0 * math.sqrt(a_out / math.pi)))


def _roof_for_chamber(spec: KilnSpec, ch: ChamberSpec) -> RoofSpec:
    roofs = spec.roofs_over(ch.name)
    if len(roofs) == 0:
        raise HeatNotModelledError(f"{spec.id}: no roof defined over chamber {ch.name!r}")
    if len(roofs) > 1:
        raise HeatNotModelledError(
            f"{spec.id}: crossing or multi-part roofs over {ch.name!r} are not supported"
        )
    rf = roofs[0]
    if rf.crosses is not None:
        raise HeatNotModelledError(
            f"{spec.id}: crossing roof {rf.name!r} over {ch.name!r} is not supported"
        )
    return rf


def _wall_and_rise(spec: KilnSpec, ch: ChamberSpec, rf: RoofSpec) -> tuple[float, str, float]:
    """Resolve ``(wall_height, roof_form, roof_rise)`` honestly from ``KilnSpec``."""
    if rf.form is None:
        raise HeatNotModelledError(f"{spec.id}.{rf.name}.form: roof form is not given")
    form = rf.form
    z0 = ch.z_floor
    if z0 is None:
        raise HeatNotModelledError(f"{spec.id}.{ch.name}.z_floor: floor datum is not given")
    z0_val = _point(z0, f"{spec.id}.{ch.name}.z_floor")

    if form in ("flat", "open", "floor-above"):
        h_band = spec.chamber_height(ch.name)
        h = _point(h_band, f"{spec.id}.{ch.name}.height")
        return h, form, 0.0

    if form not in ("vault", "dome"):
        raise HeatNotModelledError(f"{spec.id}.{rf.name}.form: unsupported roof form {form!r}")

    # For arched/domed roofs, chamber_height() falls back to crown height when springings
    # and wall tops are absent, so inspect the explicit springline sources first.
    wall_h: float | None = None
    if ch.z_top is not None:
        wall_h = _point(ch.z_top, f"{spec.id}.{ch.name}.z_top") - z0_val
    elif any(sp.z is not None for sp in rf.springings):
        sp_vals = [
            _point(sp.z, f"{spec.id}.{rf.name}.springings.{sp.name}.z")
            for sp in rf.springings
            if sp.z is not None
        ]
        wall_h = sum(sp_vals) / len(sp_vals) - z0_val
    elif any(w.z_to is not None for w in ch.walls):
        w_vals = [
            _point(w.z_to, f"{spec.id}.{ch.name}.walls.{w.name}.z_to")
            for w in ch.walls
            if w.z_to is not None
        ]
        wall_h = sum(w_vals) / len(w_vals) - z0_val

    if rf.rise is not None:
        rise = _point(rf.rise, f"{spec.id}.{rf.name}.rise")
        if wall_h is None:
            if rf.z_crown is None:
                raise HeatNotModelledError(
                    f"{spec.id}.{ch.name}: wall/springline height is not given"
                )
            wall_h = _point(rf.z_crown, f"{spec.id}.{rf.name}.z_crown") - z0_val - rise
        return max(wall_h, 0.0), form, rise

    if rf.z_crown is not None and wall_h is not None:
        crown_h = _point(rf.z_crown, f"{spec.id}.{rf.name}.z_crown") - z0_val
        return max(wall_h, 0.0), form, max(crown_h - wall_h, 0.0)

    raise HeatNotModelledError(f"{spec.id}.{rf.name}.rise: roof rise is not given")


def _arc_segment_area_and_length(span: float, rise: float) -> tuple[float, float]:
    """Cross-sectional area (m²) and arc length (m) of a circular or parabolic segment."""
    if rise <= 0.0:
        return 0.0, span
    if rise <= 0.5 * span + 1e-12:
        r = (span * span / 4.0 + rise * rise) / (2.0 * rise)
        half_theta = math.asin(min(1.0, span / (2.0 * r)))
        arc = 2.0 * r * half_theta
        seg = r * r * half_theta - 0.5 * span * (r - rise)
        return seg, arc
    a = 4.0 * rise / (span * span)
    arc = _parabola_arc_length(span, a)
    return (2.0 / 3.0) * span * rise, arc


def _parabola_arc_length(span: float, a: float) -> float:
    u = a * span
    return 0.5 * span * math.sqrt(1.0 + u * u) + math.asinh(u) / (2.0 * a)


def _dome_cap_area_and_volume(radius: float, rise: float) -> tuple[float, float]:
    if rise <= 0.0:
        return math.pi * radius * radius, 0.0
    area = math.pi * (radius * radius + rise * rise)
    vol = (math.pi * rise / 6.0) * (3.0 * radius * radius + rise * rise)
    return area, vol


def geometry_summary_from_spec(spec: KilnSpec, chamber_name: str | None = None) -> ChamberGeometry:
    """Resolve a single chamber's SI dimensions, roof rise, floor area, and volume."""
    ch = _chamber(spec, chamber_name)
    floor_area, box_sides, dia = _plan_area(spec, ch)
    rf = _roof_for_chamber(spec, ch)
    wall_h, roof_form, roof_rise = _wall_and_rise(spec, ch, rf)
    if box_sides is not None:
        width, length = box_sides
        plan = "rectangle"
        if roof_form == "vault":
            spans = rf.spans or "across"
            span = width if spans == "across" else length
            run_len = length if spans == "across" else width
            seg_area, _ = _arc_segment_area_and_length(span, roof_rise)
            vol = floor_area * wall_h + seg_area * run_len
        elif roof_form == "dome":
            spans = None
            _, cap_vol = _dome_cap_area_and_volume(min(width, length) / 2.0, roof_rise)
            vol = floor_area * wall_h + cap_vol
        else:
            spans = None
            vol = floor_area * wall_h
    else:
        assert dia is not None
        width = length = dia
        plan = ch.plan or "circle"
        spans = None
        _, cap_vol = _dome_cap_area_and_volume(dia / 2.0, roof_rise if roof_form == "dome" else 0.0)
        vol = floor_area * wall_h + cap_vol

    part_for_shell = rf.name if spec.shells_covering(rf.name) else ch.name
    return ChamberGeometry(
        chamber_name=ch.name,
        plan=plan,
        length=length,
        width=width,
        diameter=dia,
        sides=ch.sides,
        height=wall_h,
        roof_form=roof_form,
        roof_rise=roof_rise,
        roof_spans=spans,
        floor_area=floor_area,
        volume=vol,
        on_ground=_is_on_ground(ch),
        shell_emissivity=shell_emissivity_from_spec(spec, part_for_shell),
        ambient_k=ambient_from_spec(spec),
        elevation_m=elevation_from_spec(spec),
    )


def _opening_summary(spec: KilnSpec, op: OpeningSpec) -> OpeningSummary:
    role = op.role or "opening"
    if op.count is not None:
        count_val: int | None = (
            round(_point(op.count, f"{spec.id}.{op.name}.count"))
            if math.isfinite(op.count.point)
            else None
        )
    else:
        count_val = sum(m.n for m in op.members) if op.members else 1
    w = _point(op.width, f"{spec.id}.{op.name}.width") if op.width is not None else None
    h = _point(op.height, f"{spec.id}.{op.name}.height") if op.height is not None else None
    dia = _point(op.diameter, f"{spec.id}.{op.name}.diameter") if op.diameter is not None else None
    area_each: float | None = None
    if op.area is not None:
        area_each = _point(op.area, f"{spec.id}.{op.name}.area")
    elif dia is not None:
        area_each = math.pi * (dia / 2.0) ** 2
    elif w is not None and h is not None:
        area_each = (math.pi / 4.0 * w * h) if op.shape in ("circle", "oval") else (w * h)
    elif op.total_area is not None and count_val is not None and count_val > 0:
        area_each = _point(op.total_area, f"{spec.id}.{op.name}.total_area") / count_val

    total_area: float | None = None
    if op.total_area is not None:
        total_area = _point(op.total_area, f"{spec.id}.{op.name}.total_area")
    elif area_each is not None and count_val is not None:
        total_area = area_each * count_val

    z_foot = _point(op.z_foot, f"{spec.id}.{op.name}.z_foot") if op.z_foot is not None else None
    return OpeningSummary(
        name=op.name,
        role=role,
        host=op.host,
        face=op.face,
        count=count_val,
        width=w,
        height=h,
        diameter=dia,
        area_each=area_each,
        total_area=total_area,
        z_foot=z_foot,
        has_pattern=op.pattern is not None,
        has_states=bool(op.states),
    )


def _quad(p0: Point3, p1: Point3, p2: Point3, p3: Point3) -> list[Tri]:
    """Two inward-wound triangles for quad (p0, p1, p2, p3) in right-handed order."""
    return [[p0, p1, p2], [p0, p2, p3]]


def _arch_profile(
    span: float, wall_h: float, rise: float, n_seg: int = 24
) -> list[tuple[float, float]]:
    """Points ``(u, z)`` from ``-span/2`` to ``+span/2`` along a circular or parabolic arch."""
    us = np.linspace(-span / 2.0, span / 2.0, n_seg + 1)
    if rise <= 0.0:
        return [(float(u), wall_h) for u in us]
    if rise <= 0.5 * span + 1e-12:
        r = (span * span / 4.0 + rise * rise) / (2.0 * rise)
        zc = wall_h + rise - r
        return [(float(u), zc + math.sqrt(max(0.0, r * r - float(u) * float(u)))) for u in us]
    a = 4.0 * rise / (span * span)
    return [(float(u), wall_h + rise - a * float(u) * float(u)) for u in us]


def _box_zones(geom: ChamberGeometry) -> tuple[rays.Zone, ...]:
    """Watertight, inward-wound triangles for a rectangular box (with optional vault roof)."""
    hx, hy, h = geom.length / 2.0, geom.width / 2.0, geom.height
    floor = _quad((-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0))
    left = _quad((-hx, hy, 0.0), (hx, hy, 0.0), (hx, hy, h), (-hx, hy, h))
    right = _quad((-hx, -hy, 0.0), (-hx, -hy, h), (hx, -hy, h), (hx, -hy, 0.0))
    front = _quad((-hx, -hy, 0.0), (-hx, hy, 0.0), (-hx, hy, h), (-hx, -hy, h))
    back = _quad((hx, -hy, 0.0), (hx, -hy, h), (hx, hy, h), (hx, hy, 0.0))
    roof: list[Tri] = []

    if geom.roof_form == "vault" and geom.roof_rise > 0.0:
        if geom.roof_spans == "along":
            arc = _arch_profile(geom.length, h, geom.roof_rise)
            for (x0, z0), (x1, z1) in itertools.pairwise(arc):
                roof.extend(_quad((x0, -hy, z0), (x0, hy, z0), (x1, hy, z1), (x1, -hy, z1)))
                if z0 > h + 1e-12 or z1 > h + 1e-12:
                    left.append([(0.0, hy, h), (x1, hy, z1), (x0, hy, z0)])
                    right.append([(0.0, -hy, h), (x0, -hy, z0), (x1, -hy, z1)])
        else:
            arc = _arch_profile(geom.width, h, geom.roof_rise)
            for (y0, z0), (y1, z1) in itertools.pairwise(arc):
                roof.extend(_quad((-hx, y0, z0), (-hx, y1, z1), (hx, y1, z1), (hx, y0, z0)))
                if z0 > h + 1e-12 or z1 > h + 1e-12:
                    front.append([(-hx, 0.0, h), (-hx, y1, z1), (-hx, y0, z0)])
                    back.append([(hx, 0.0, h), (hx, y0, z0), (hx, y1, z1)])
    else:
        roof.extend(_quad((-hx, -hy, h), (-hx, hy, h), (hx, hy, h), (hx, -hy, h)))

    roof_name = "open top" if geom.roof_form == "open" else "roof"
    raw = [
        ("floor", floor),
        ("left", left),
        ("right", right),
        ("front", front),
        ("back", back),
        (roof_name, roof),
    ]
    return tuple(rays.Zone(name, np.asarray(tris, dtype=np.float64)) for name, tris in raw)


def _cylinder_zones(geom: ChamberGeometry) -> tuple[rays.Zone, ...]:
    """Watertight, inward-wound triangles for a cylindrical/polygonal chamber."""
    assert geom.diameter is not None
    n_circ = geom.sides if (geom.plan == "polygon" and geom.sides and geom.sides >= 3) else 36
    r = geom.diameter / 2.0
    if geom.plan == "polygon" and geom.sides and geom.sides >= 3:
        r = r / math.cos(math.pi / n_circ)
    h = geom.height
    angles = np.linspace(0.0, 2.0 * math.pi, n_circ + 1)
    ring_xy = [(r * math.cos(float(a)), r * math.sin(float(a))) for a in angles]

    floor: list[Tri] = [
        [(0.0, 0.0, 0.0), (x0, y0, 0.0), (x1, y1, 0.0)]
        for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy)
    ]
    wall: list[Tri] = []
    for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy):
        wall.extend(_quad((x0, y0, 0.0), (x0, y0, h), (x1, y1, h), (x1, y1, 0.0)))

    roof: list[Tri] = []
    if geom.roof_form == "dome" and geom.roof_rise > 0.0:
        r_base = geom.diameter / 2.0
        rise = geom.roof_rise
        r_sph = (r_base * r_base + rise * rise) / (2.0 * rise)
        zc = h + rise - r_sph
        phi_max = math.asin(min(1.0, r_base / r_sph))
        n_rings = 12
        phis = np.linspace(phi_max, 0.0, n_rings + 1)
        rings: list[list[Point3]] = []
        for idx, phi in enumerate(phis):
            if idx == 0:
                rings.append([(x, y, h) for x, y in ring_xy])
            elif idx == n_rings:
                rings.append([(0.0, 0.0, h + rise)])
            else:
                rad = r_sph * math.sin(float(phi))
                zp = zc + r_sph * math.cos(float(phi))
                rings.append(
                    [(rad * math.cos(float(a)), rad * math.sin(float(a)), zp) for a in angles]
                )
        for r0, r1 in itertools.pairwise(rings[:-1]):
            for k in range(n_circ):
                roof.extend(_quad(r0[k], r1[k], r1[k + 1], r0[k + 1]))
        apex = rings[-1][0]
        top_ring = rings[-2]
        for k in range(n_circ):
            roof.append([top_ring[k], apex, top_ring[k + 1]])
    else:
        roof = [
            [(0.0, 0.0, h), (x1, y1, h), (x0, y0, h)]
            for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy)
        ]

    roof_name = "open top" if geom.roof_form == "open" else "roof"
    return (
        rays.Zone("floor", np.asarray(floor, dtype=np.float64)),
        rays.Zone("wall", np.asarray(wall, dtype=np.float64)),
        rays.Zone(roof_name, np.asarray(roof, dtype=np.float64)),
    )


def _patch_on_box(
    op: OpeningSpec, summary: OpeningSummary, geom: ChamberGeometry
) -> rays.Patch | None:
    """Build a ``rays.Patch`` if a single opening has size and position on a flat box face."""
    if (
        geom.plan != "rectangle"
        or summary.count != 1
        or summary.width is None
        or summary.height is None
    ):
        return None
    if summary.face not in ("front", "back", "left", "right"):
        return None
    hx, hy, h = geom.length / 2.0, geom.width / 2.0, geom.height
    hw, hh = summary.width / 2.0, summary.height / 2.0
    if summary.face in ("front", "back"):
        if summary.z_foot is None:
            return None
        y = _point(op.y, f"{op.name}.y") if op.y is not None else 0.0
        zc = summary.z_foot + hh
        x = -hx if summary.face == "front" else hx
        if abs(y) + hw > hy + 1e-9 or summary.z_foot < -1e-9 or zc + hh > h + 1e-9:
            return None
        u = (0.0, 1.0, 0.0) if summary.face == "front" else (0.0, -1.0, 0.0)
        return rays.Patch(op.name, summary.face, (x, y, zc), u, (0.0, 0.0, 1.0), (hw, hh))
    if summary.z_foot is None or op.x is None:
        return None
    xc = _point(op.x, f"{op.name}.x") - hx
    zc = summary.z_foot + hh
    y = hy if summary.face == "left" else -hy
    if abs(xc) + hw > hx + 1e-9 or summary.z_foot < -1e-9 or zc + hh > h + 1e-9:
        return None
    u = (1.0, 0.0, 0.0) if summary.face == "left" else (-1.0, 0.0, 0.0)
    return rays.Patch(op.name, summary.face, (xc, y, zc), u, (0.0, 0.0, 1.0), (hw, hh))


def cavity_from_spec(spec: KilnSpec, chamber_name: str | None = None) -> CavitySpec:
    """Build closed ``rays.Zone`` triangles and ``rays.Patch`` openings from ``KilnSpec``."""
    geom = geometry_summary_from_spec(spec, chamber_name)
    if geom.plan == "rectangle":
        if geom.roof_form == "dome":
            raise HeatNotModelledError(
                f"{spec.id}.{geom.chamber_name}: rectangular chamber with dome roof is not "
                "built in pure cavity"
            )
        zones = _box_zones(geom)
    else:
        zones = _cylinder_zones(geom)

    ch_openings = spec.openings_on(geom.chamber_name)
    summaries = tuple(_opening_summary(spec, op) for op in ch_openings)
    patches: list[rays.Patch] = []
    unplaced: list[str] = []
    for op, summary in zip(ch_openings, summaries, strict=True):
        patch = _patch_on_box(op, summary, geom)
        if patch is not None:
            patches.append(patch)
        else:
            unplaced.append(op.name)

    return CavitySpec(
        chamber=geom,
        zones=zones,
        patches=tuple(patches),
        face_names=tuple(z.name for z in zones),
        openings=summaries,
        unplaced_openings=tuple(unplaced),
        volume=geom.volume,
    )


def _chimney_summary(spec: KilnSpec, cm: ChimneySpec) -> ChimneySummary:
    height = _point(cm.height, f"{spec.id}.{cm.name}.height") if cm.height is not None else None
    sec: ChimneySectionSpec | None = cm.sections[0] if cm.sections else None
    if sec is None:
        return ChimneySummary(cm.name, height, cm.profile, None, None, None, None, None, 1)
    prefix = f"{spec.id}.{cm.name}.{sec.name}"
    cnt = round(_point(sec.count, f"{prefix}.count")) if sec.count is not None else 1
    w = _point(sec.width, f"{prefix}.width") if sec.width is not None else None
    d = _point(sec.depth, f"{prefix}.depth") if sec.depth is not None else None
    dia = _point(sec.diameter, f"{prefix}.diameter") if sec.diameter is not None else None
    area = _point(sec.area, f"{prefix}.area") if sec.area is not None else None
    if area is None:
        if dia is not None:
            area = math.pi * (dia / 2.0) ** 2
        elif w is not None and d is not None:
            area = w * d
    return ChimneySummary(cm.name, height, cm.profile, sec.shape, w, d, dia, area, cnt)


def draft_inputs_from_spec(spec: KilnSpec) -> DraftInputs:
    """Extract pure draft inputs (ambient, pressure, inlets, exits, chimneys) from ``KilnSpec``."""
    draft_kinds = spec.firing.draft_kinds if spec.firing is not None else ()
    if spec.elements and not spec.burners and not spec.fireboxes:
        raise HeatNotModelledError(f"{spec.id}: an electric kiln draws no air for its heat")
    if "none" in draft_kinds:
        raise HeatNotModelledError(f"{spec.id}: no-draft kiln draws no draft path")
    if not draft_kinds and not spec.chimneys:
        raise HeatNotModelledError(f"{spec.id}: firing.draft_kinds and chimneys are both missing")

    t_room = ambient_from_spec(spec)
    elev = elevation_from_spec(spec)
    pressure = float(ATMOSPHERE_1976(elev).P) if elev is not None else gas.ATM

    inlet_roles = {"air-inlet", "mouth", "inlet-flue", "burner-port", "stoke-hole"}
    exit_roles = {"exit-flue", "flue"}
    inlets = tuple(
        _opening_summary(spec, op)
        for op in spec.openings
        if op.role in inlet_roles or bool(set(op.also) & inlet_roles)
    )
    exits = tuple(
        _opening_summary(spec, op)
        for op in spec.openings
        if op.role in exit_roles or bool(set(op.also) & exit_roles)
    )
    chimneys = tuple(_chimney_summary(spec, cm) for cm in spec.chimneys)

    missing: list[str] = []
    if not exits:
        missing.append("exit flues")
    if not chimneys:
        missing.append("chimney")
    for op in (*inlets, *exits):
        if op.count is None:
            missing.append(f"{op.name}.count")
    for cm in chimneys:
        if cm.height is None:
            missing.append(f"{cm.name}.height")
        if cm.area is None:
            missing.append(f"{cm.name}.section_area")

    return DraftInputs(
        draft_kinds=draft_kinds,
        ambient_k=t_room,
        elevation_m=elev,
        pressure_pa=pressure,
        inlets=inlets,
        exits=exits,
        chimneys=chimneys,
        missing=tuple(missing),
    )


def _emissivity_line(material_id: str, cls: Emissivity = "nominal") -> Line:
    kind = material(material_id).kind
    keys, factor = EMISSIVITY_CLASS[cls]
    if kind not in keys:
        raise HeatNotModelledError(f"{material_id}: no hot-face emissivity sourced for {kind}")
    return line(keys[kind], factor)


def _lining_for_face(spec: KilnSpec, ch: ChamberSpec, rf: RoofSpec, face: str) -> LiningSpec:
    if face == "floor":
        if ch.floor_lining is None:
            raise HeatNotModelledError(f"{spec.id}.{ch.name}.floor.lining: missing from KilnSpec")
        return ch.floor_lining
    if face == "roof":
        if not rf.linings:
            raise HeatNotModelledError(f"{spec.id}.{rf.name}.lining: missing from KilnSpec")
        return rf.linings[0]
    for w in ch.walls:
        if face in w.faces or "all" in w.faces:
            return w
    raise HeatNotModelledError(f"{spec.id}.{ch.name}: no wall lining for face {face!r}")


def _face_outside_area(geom: ChamberGeometry, face: str, a_in: float, thickness: float) -> float:
    if geom.plan == "rectangle":
        sides = face_sides(face, geom.width, geom.length, geom.height, geom.roof_rise)
        return grown(a_in, sides, thickness)
    assert geom.diameter is not None
    r = geom.diameter / 2.0
    if face == "floor":
        return math.pi * (r + thickness) ** 2
    if face == "wall":
        return a_in * (r + thickness) / r
    if geom.roof_form == "dome" and geom.roof_rise > 0.0:
        cap_in, _ = _dome_cap_area_and_volume(r, geom.roof_rise)
        cap_out, _ = _dome_cap_area_and_volume(r + thickness, geom.roof_rise + thickness)
        return a_in * (cap_out / cap_in)
    return math.pi * (r + thickness) ** 2


def _still_air_surface(
    geom: ChamberGeometry, face: str, thickness: float, shell_eps: float
) -> StillAirSurface:
    if geom.plan == "rectangle":
        sides = face_sides(face, geom.width, geom.length, geom.height, geom.roof_rise)
        o0, o1 = sides[0] + 2.0 * thickness, sides[1] + 2.0 * thickness
        if face == "roof":
            return StillAirSurface("facing_up", o0 * o1 / (2.0 * (o0 + o1)), shell_eps)
        if face == "floor":
            return StillAirSurface("facing_down", min(o0, o1) / 2.0, shell_eps)
        return StillAirSurface("vertical", o1, shell_eps)
    assert geom.diameter is not None
    d_out = geom.diameter + 2.0 * thickness
    if face == "roof":
        return StillAirSurface("facing_up", d_out / 4.0, shell_eps)
    if face == "floor":
        return StillAirSurface("facing_down", d_out / 4.0, shell_eps)
    return StillAirSurface("vertical", geom.height, shell_eps)


def _grey(
    prod: gas.Products, wsgg: Literal["bordbar2014", "dorigon2013", "transparent"]
) -> tuple[gasrad.WSGG | None, float, float]:
    if prod.fuel is gas.ELECTRIC:
        return None, 0.0, math.nan
    pwc, mr = prod.radiating(NOMINAL_WSGG_TEMP_K)
    if wsgg == "bordbar2014":
        return gasrad.bordbar2014(min(max(mr, 0.01), 4.0)), pwc, mr
    if wsgg == "dorigon2013":
        return gasrad.dorigon2013(mr), pwc, mr
    return None, pwc, mr


def _hydraulic(a: float, b: float) -> float:
    return 2.0 * a * b / (a + b)


def _patch_opening_kind(op_map: dict[str, OpeningSummary], name: str) -> Opening:
    info = op_map[name]
    if info.role in ("exit-flue", "flue"):
        return Opening(name, "flue", info.face or "")
    if info.role in ("inlet-flue", "burner-port"):
        return Opening(name, "flame", zone=0)
    return Opening(name, "room")


def heat_model_from_spec(
    spec: KilnSpec,
    load: Load | Any,
    air_ratio: float = 1.1,
    wood: Wood | gas.Fuel | Any | None = None,
    wsgg: Literal["bordbar2014", "dorigon2013", "transparent"] = "bordbar2014",
    n_rays: int = 20_000,
    seed: int = 20261110,
    ground_soil: Soil = DRY,
    emissivity: Emissivity = "nominal",
    wire: tuple[float, float, int] | None = None,
    phases: int = 1,
) -> ZoneModel:
    """Build a single-chamber ``v2/heat/zone.ZoneModel`` directly from a ``KilnSpec``."""
    if len(spec.chambers) != 1:
        raise HeatNotModelledError(
            f"{spec.id}: heat_model_from_spec supports single-chamber kilns, "
            f"got {len(spec.chambers)}"
        )
    ch = spec.chambers[0]
    rf = _roof_for_chamber(spec, ch)
    fuel = fuel_from_spec(spec, wood)
    t_room = ambient_from_spec(spec)
    electric = fuel is gas.ELECTRIC
    prod = gas.still_air(t_room) if electric else gas.products(fuel, air_ratio, t_room)
    if electric:
        wsgg = "transparent"

    cavity = cavity_from_spec(spec, ch.name)
    geom = cavity.chamber
    lo = tuple(float(v) for v in load.lo)
    hi = tuple(float(v) for v in load.hi)
    if len(lo) != 3 or len(hi) != 3 or any(hi[i] <= lo[i] for i in range(3)):
        raise HeatNotModelledError(f"{spec.id}: load envelope must satisfy hi > lo in all 3 axes")
    hx, hy = geom.length / 2.0, geom.width / 2.0
    if (
        lo[0] < -hx - 1e-9
        or hi[0] > hx + 1e-9
        or lo[1] < -hy - 1e-9
        or hi[1] > hy + 1e-9
        or lo[2] < -1e-9
        or hi[2] > geom.height + geom.roof_rise + 1e-9
    ):
        raise HeatNotModelledError(f"{spec.id}: load envelope {lo}..{hi} lies outside chamber")

    gap = float(getattr(load, "gap", src.SETTING_GAP[1]))
    setting = Setting(
        float(load.mass),
        float(load.emissivity),
        (lo[0], lo[1], lo[2]),
        (hi[0], hi[1], hi[2]),
        fired_clay(),
        str(load.reference),
        "setting",
        0,
        gap,
    )
    setting_box = rays.box_zone("setting", setting.lo, setting.hi)

    grey, pwc, _ = _grey(prod, wsgg)
    vol = max(cavity.volume - rays.box_volume(setting.lo, setting.hi), 1e-6)
    traced = rays.trace(
        [*cavity.zones, setting_box],
        cavity.patches,
        rays=n_rays,
        seed=seed,
        volume=vol,
    )
    exchange = gasrad.exchange_for(traced, grey, pwc)
    area_map = {n: float(a) for n, a in zip(traced.names, traced.areas, strict=True)}

    under_firebox = any(fb.lies == "under" or "under" in (fb.role or "") for fb in spec.fireboxes)
    faces: list[Face] = []
    openings: list[Opening] = []
    soil: Ground | None = None

    op_map = {o.name: o for o in cavity.openings}
    for p in cavity.patches:
        openings.append(_patch_opening_kind(op_map, p.name))

    for face in cavity.face_names:
        if face == "open top":
            openings.append(Opening("open top", "room"))
            continue
        lining = _lining_for_face(spec, ch, rf, face)
        layers = wall_layers_from_spec(lining)
        t = sum(x.thickness for x in layers)
        a_in = area_map[face]
        a_out = _face_outside_area(geom, face, a_in, t)
        if face == "floor" and geom.on_ground:
            soil = ground(a_out, ground_soil, max(8.0, 4.0 * math.sqrt(a_out / math.pi)))
            outside = Outside("ground", None, t_room)
        elif face == "floor" and under_firebox:
            outside = Outside("adiabatic", None, t_room)
        else:
            part_name = rf.name if (face == "roof" and spec.shells_covering(rf.name)) else ch.name
            eps_out = shell_emissivity_from_spec(spec, part_name)
            outside = Outside("air", _still_air_surface(geom, face, t, eps_out), t_room)
        wall = CellWall(face, layers, linear_area(a_in, a_out, t), outside)
        faces.append(Face(face, wall, _emissivity_line(layers[0].name, emissivity), 0))

    across = spec.firing is not None and "cross" in spec.firing.draft_kinds
    if geom.plan != "rectangle":
        assert geom.diameter is not None
        flow = Flow(math.pi * geom.diameter**2 / 4.0, hi[2] - lo[2], geom.diameter, geom.height)
    elif across:
        section = cavity.volume / geom.length
        tall = geom.height if geom.height > 0 else section / geom.width
        flow = Flow(section, hi[0] - lo[0], _hydraulic(geom.width, section / geom.width), tall)
    else:
        tall = geom.height if geom.height > 0 else cavity.volume / (geom.width * geom.length)
        flow = Flow(
            geom.width * geom.length, hi[2] - lo[2], _hydraulic(geom.width, geom.length), tall
        )

    elements = (
        elements_from_spec(spec, ch.name, faces=faces, areas=area_map, wire=wire, phases=phases)
        if electric
        else None
    )
    steps = (
        *prod.steps,
        *traced.steps,
        Step(name="Convection inside", value=CONVECTION, note=CONVECTION_NOTE),
    )
    return ZoneModel(
        products=prod,
        exchange=exchange,
        names=traced.names,
        faces=tuple(faces),
        settings=(setting,),
        openings=tuple(openings),
        gas=(Gas("chamber", flow),),
        t_room=t_room,
        steps=steps,
        ground=soil,
        elements=elements,
    )
