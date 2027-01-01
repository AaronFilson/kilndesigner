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
from dataclasses import dataclass, replace
from typing import Any, Literal

import numpy as np
from fluids.atmosphere import ATMOSPHERE_1976  # pyright: ignore[reportMissingTypeStubs]

from kilndesigner.catenary import CatenaryCurve
from kilndesigner.cones import cone_temperature
from kilndesigner.library import UnknownEntryError, alloy, material
from kilndesigner.outline import Arc as OutlineArc
from kilndesigner.outline import Line as OutlineLine
from kilndesigner.outline import Outline
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.transient import HeatCapacity, Layer
from kilndesigner.units import Q_, parse_quantity, si
from kilndesigner.v2.castables import (
    CastableError,
    CastableRecipe,
    model_castable_mix,
    studio_recipes,
)
from kilndesigner.v2.errors import NotModelledError as _BaseNotModelledError
from kilndesigner.v2.heat import burners, gas, gasrad, rays
from kilndesigner.v2.heat import draft as dr
from kilndesigner.v2.heat import sources as src
from kilndesigner.v2.heat.ground import DRY, Ground, Soil, buried_fraction, ground
from kilndesigner.v2.heat.partial_lid import partial_lid
from kilndesigner.v2.heat.walls import CellWall, Outside, earth_wall, face_sides, grown, linear_area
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
    BurnersSpec,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    ElementsSpec,
    FlueSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    OpeningSpec,
    RoofSpec,
    WallSpec,
)
from kilndesigner.working import Step

type Emissivity = Literal["nominal", "low", "high"]
type Point3 = tuple[float, float, float]
type Tri = list[Point3]
type BandEnd = Literal["lo", "point", "hi"]

NOMINAL_WSGG_TEMP_K = 1558.15  # cone 10 at 60 C/h, matching v2/heat/kiln.py
DEFAULT_AMBIENT_K = 294.15  # 21 C, matching walls.Outside.t_ambient default
CONTINUOUS_FRACTION = 0.8  # NEC 210.20(A) continuous load limit (80% of breaker)
WALL_FACES = ("left", "right", "front", "back", "floor", "roof")
EARTH_BACKINGS = ("earth", "ground", "hillside", "soil")
BIG_REGION = 1e3  # m: gas zone region extent perpendicular to the run axis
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
    roof_profile: str | None = None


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


@dataclass(frozen=True)
class OpeningTwoWayFlow:
    """Buoyancy-driven two-way exchange across one rectangular opening on ``spec.openings``."""

    name: str
    role: str
    host: str | None
    face: str | None
    count: int
    width: float
    height: float
    z_sill: float
    z_neutral: float
    inflow_kg_s: float
    outflow_kg_s: float
    net_inflow_kg_s: float
    regime: Literal["inflow", "two-way", "outflow"]
    flow: dr.TwoWayFlow
    steps: tuple[Step, ...] = ()


def _band_val(band: Band | None, label: str, end: BandEnd = "point") -> float:
    if band is None:
        raise HeatNotModelledError(f"{label}: missing from KilnSpec")
    val = band.lo if end == "lo" else (band.hi if end == "hi" else band.point)
    if not math.isfinite(val):
        raise HeatNotModelledError(f"{label}: unbounded band [{band.lo}, {band.hi}]")
    return float(val)


def _point(band: Band | None, label: str) -> float:
    return _band_val(band, label, "point")


def _chamber(spec: KilnSpec, chamber_name: str | None = None) -> ChamberSpec:
    if not spec.chambers:
        raise HeatNotModelledError(f"{spec.id}: spec defines no chambers")
    if chamber_name is not None:
        try:
            return spec.chamber(chamber_name)
        except KeyError as exc:
            raise HeatNotModelledError(str(exc)) from None
    return spec.chambers[0]


def _default_ware_chamber(spec: KilnSpec) -> ChamberSpec:
    """Select the primary ware chamber for ``geometry_summary_from_spec``."""
    chambers = spec.chambers
    if not chambers:
        raise HeatNotModelledError(f"{spec.id}: spec defines no chambers")
    if len(chambers) == 1:
        return chambers[0]
    for ch in chambers:
        if (
            ch.holds != "fire"
            and not ch.within
            and _is_bounded_band(ch.z_floor, "point") is not None
        ):
            return ch
    for ch in chambers:
        if ch.holds != "fire" and _is_bounded_band(ch.z_floor, "point") is not None:
            return ch
    for ch in chambers:
        if ch.holds != "fire":
            return ch
    return chambers[0]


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


_GAS_FUEL_KINDS = frozenset({"gas", "propane", "natural-gas", "natural_gas", "methane"})


def _resolve_burner_fuel(spec: KilnSpec, wood: Any) -> gas.Fuel:
    fuel_names = {b.fuel for b in spec.burners if b.fuel is not None}
    matched = [f for f in spec.fuels if f.name in fuel_names] if fuel_names else list(spec.fuels)
    kinds = [f.fuel_kind for f in matched if f.fuel_kind is not None]
    if isinstance(wood, gas.Fuel):
        if wood.kind != "gas":
            known = ", ".join(sorted(str(k) for k in kinds)) if kinds else "gas"
            raise HeatNotModelledError(
                f"{spec.id}: spec burns {known}, the fuel given is {wood.kind}"
            )
        if not kinds:
            return wood
        expected_species = {
            "propane": "C3H8",
            "natural-gas": "CH4",
            "natural_gas": "CH4",
            "methane": "CH4",
        }
        if any(expected_species.get(k) == wood.species for k in kinds):
            return wood
        known = ", ".join(sorted(str(k) for k in kinds))
        raise HeatNotModelledError(f"{spec.id}: spec burns {known}, the fuel given is {wood.name}")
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


def _resolve_dual_fuel(spec: KilnSpec, wood: Wood | gas.Fuel | Any | None) -> gas.Fuel:
    if wood is None:
        raise HeatNotModelledError(f"{spec.id}: one kind of heat at a time: gas burners or a fire")
    fire_kinds = {
        f.fuel_kind
        for f in spec.fuels
        if f.fuel_kind is not None and f.fuel_kind not in _GAS_FUEL_KINDS
    }
    if isinstance(wood, gas.Fuel):
        if wood is gas.ELECTRIC:
            raise HeatNotModelledError(f"{spec.id}: dual-fuel fire cannot use electricity")
        if wood.kind == "gas":
            return _resolve_burner_fuel(spec, wood)
        if fire_kinds and wood.kind not in fire_kinds:
            known = ", ".join(sorted(fire_kinds))
            raise HeatNotModelledError(
                f"{spec.id}: spec burns {known}, the fuel given is {wood.kind}"
            )
        return wood
    if isinstance(wood, Wood) or (hasattr(wood, "moisture") and hasattr(wood, "net_dry")):
        if fire_kinds and "wood" not in fire_kinds:
            known = ", ".join(sorted(fire_kinds))
            raise HeatNotModelledError(f"{spec.id}: spec burns {known}, the fuel given is wood")
        return gas.wood(float(wood.moisture), float(wood.net_dry))
    raise HeatNotModelledError(f"{spec.id}: one kind of heat at a time: gas burners or a fire")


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
        return _resolve_dual_fuel(spec, wood)
    if has_burners:
        return _resolve_burner_fuel(spec, wood)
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


def _burner_watts_from_library(spec: KilnSpec, b: BurnersSpec, fuel: gas.Fuel) -> float | None:
    if b.model is None or b.pressure is None or fuel.kind != "gas":
        return None
    pressure_pa = _point(b.pressure, f"{spec.id}.{b.name}.pressure")
    psi = float(si(Q_(pressure_pa, "Pa"), "psi"))
    try:
        c = burners.curve(b.model)
        if fuel.species == "CH4":
            if c.natural_gas is None:
                return None
            in_wc, rating = c.natural_gas
            each_btu_hr = burners.carried(rating, in_wc / burners.IN_WC_PER_PSI, psi, "natural_gas")
        elif fuel.species == "C3H8":
            each_btu_hr = c.at(psi)
        else:
            return None
    except burners.BurnerError:
        return None
    return float(si(Q_(each_btu_hr, "BTU/hr"), "W"))


def rated_fuel_from_spec(spec: KilnSpec, fuel: gas.Fuel) -> float | None:
    """Rated burner fuel mass flow (kg/s) on the gas's HHV, or ``None`` if unrated."""
    if not spec.burners or fuel.hhv <= 0:
        return None
    total_watts = 0.0
    for b in spec.burners:
        if b.count is None:
            return None
        count = _point(b.count, f"{spec.id}.{b.name}.count")
        if b.rating is not None:
            rating = _point(b.rating, f"{spec.id}.{b.name}.rating")
        else:
            lib_watts = _burner_watts_from_library(spec, b, fuel)
            if lib_watts is None:
                return None
            rating = lib_watts
        total_watts += count * rating
    return total_watts / fuel.hhv


def layer_from_spec(layer: LayerSpec, spec: KilnSpec | None = None) -> Layer:
    """Build ``thermal.transient.Layer`` from a ``LayerSpec`` via ``library`` or ``spec.mixes``."""
    label = layer.library or layer.mix or layer.material
    if not label:
        raise HeatNotModelledError("lining layer has no material, library, or mix identifier")
    if layer.thickness is None:
        raise HeatNotModelledError(f"{label}: layer thickness is missing")
    thickness = _point(layer.thickness, f"{label}.thickness")
    if thickness <= 0:
        raise HeatNotModelledError(f"{label}: layer thickness must be > 0, got {thickness}")

    if layer.mix is not None:
        recipe: CastableRecipe | None = None
        if spec is not None:
            for mix_spec in spec.mixes:
                if mix_spec.id == layer.mix:
                    try:
                        recipe = CastableRecipe.from_spec(mix_spec)
                    except CastableError as exc:
                        raise HeatNotModelledError(str(exc)) from None
                    break
        if recipe is None:
            preset = studio_recipes().get(layer.mix)
            if preset is not None:
                recipe = preset
        if recipe is not None:
            try:
                return model_castable_mix(recipe).to_layer(thickness)
            except CastableError as exc:
                raise HeatNotModelledError(str(exc)) from None
        if layer.library is None:
            raise HeatNotModelledError(
                f"{layer.mix!r}: castable mix is not defined on KilnSpec.mixes"
            )

    mat_id = layer.library or layer.material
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


def wall_layers_from_spec(lining: LiningSpec, spec: KilnSpec | None = None) -> tuple[Layer, ...]:
    """Convert all layers of a ``LiningSpec`` into ``Layer`` objects (hot face first)."""
    if not lining.layers:
        raise HeatNotModelledError(f"{lining.name}: lining has no layers")
    return tuple(layer_from_spec(layer, spec=spec) for layer in lining.layers)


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


def _build_outline(spec: KilnSpec, ch: ChamberSpec) -> Outline:
    if not ch.outline:
        raise HeatNotModelledError(f"{spec.id}.{ch.name}.outline: chamber outline is missing")
    segs: list[OutlineLine | OutlineArc] = []
    prefix = f"{spec.id}.{ch.name}.outline"
    for seg in ch.outline:
        x0 = _point(seg.x_from, f"{prefix}.{seg.name}.x_from")
        y0 = _point(seg.y_from, f"{prefix}.{seg.name}.y_from")
        x1 = _point(seg.x_to, f"{prefix}.{seg.name}.x_to")
        y1 = _point(seg.y_to, f"{prefix}.{seg.name}.y_to")
        if seg.shape in ("line", "straight"):
            segs.append(OutlineLine((x0, y0), (x1, y1)))
        elif seg.shape == "arc":
            rad = _point(seg.radius, f"{prefix}.{seg.name}.radius")
            if rad <= 0.0:
                raise HeatNotModelledError(
                    f"{prefix}.{seg.name}.radius: must be positive, got {rad:g}"
                )
            chord = math.hypot(x1 - x0, y1 - y0)
            if chord < 1e-9:
                segs.append(OutlineArc((x0, y0), rad, 0.0, 2.0 * math.pi))
                continue
            half_c = chord / 2.0
            if rad < half_c - 1e-6:
                raise HeatNotModelledError(
                    f"{prefix}.{seg.name}: arc radius {rad:.3f} m is under half its chord"
                )
            h_sag = math.sqrt(max(rad * rad - half_c * half_c, 0.0))
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            nx, ny = -(y1 - y0) / chord, (x1 - x0) / chord
            inward = seg.bows in ("in", "left")
            sign = -1.0 if inward else 1.0
            cx, cy = mx + sign * h_sag * nx, my + sign * h_sag * ny
            a0 = math.atan2(y0 - cy, x0 - cx)
            a1 = math.atan2(y1 - cy, x1 - cx)
            sweep = -((a0 - a1) % (2.0 * math.pi)) if inward else ((a1 - a0) % (2.0 * math.pi))
            segs.append(OutlineArc((cx, cy), rad, a0, sweep))
        else:
            raise HeatNotModelledError(
                f"{prefix}.{seg.name}: unsupported outline segment shape {seg.shape!r}"
            )
    try:
        return Outline(tuple(segs))
    except ValueError as exc:
        raise HeatNotModelledError(f"{prefix}: invalid outline: {exc}") from None


def _plan_area(
    spec: KilnSpec, ch: ChamberSpec
) -> tuple[float, tuple[float, float] | None, float | None]:
    """Return ``(floor_area, (width_y, length_x) | None, diameter | None)``."""
    plan = ch.plan
    if plan == "outline" or (plan is None and ch.outline):
        outline = _build_outline(spec, ch)
        x0, x1, y0, y1 = outline.bounds
        return outline.area, (y1 - y0, x1 - x0), None
    if plan == "rectangle" or (plan is None and ch.stations):
        length = _point(ch.length, f"{spec.id}.{ch.name}.length")
        width = _point(ch.width, f"{spec.id}.{ch.name}.width")
        return length * width, (width, length), None
    if plan == "oval":
        if ch.length is not None and ch.width is not None:
            length = _point(ch.length, f"{spec.id}.{ch.name}.length")
            width = _point(ch.width, f"{spec.id}.{ch.name}.width")
        elif ch.diameter is not None:
            length = width = _point(ch.diameter, f"{spec.id}.{ch.name}.diameter")
        else:
            missing = "length" if ch.length is None else "width"
            raise HeatNotModelledError(f"{spec.id}.{ch.name}.{missing}: missing from KilnSpec")
        return math.pi * (0.5 * length) * (0.5 * width), (width, length), None
    if plan in ("circle", "polygon"):
        dia = (
            _point(ch.width, f"{spec.id}.{ch.name}.width")
            if plan == "polygon" and ch.diameter is None and ch.width is not None
            else _point(ch.diameter, f"{spec.id}.{ch.name}.diameter")
        )
        if plan == "polygon" and ch.sides is not None:
            if ch.sides < 3:
                raise HeatNotModelledError(
                    f"{spec.id}.{ch.name}.sides: polygon must have >= 3 sides, got {ch.sides}"
                )
            n = ch.sides
            r = 0.5 * dia
            area = n * r * r * math.tan(math.pi / n)
        else:
            area = math.pi * (0.5 * dia) ** 2
        return area, None, dia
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
        if ch.plan == "oval":
            a_out = math.pi * (0.5 * box_sides[0] + t) * (0.5 * box_sides[1] + t)
        else:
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


def _station_average(samples: list[tuple[float | None, float]]) -> float:
    with_x = sorted((x, val) for x, val in samples if x is not None)
    if len(with_x) == len(samples) and len(with_x) >= 2 and with_x[-1][0] > with_x[0][0] + 1e-12:
        total_x = with_x[-1][0] - with_x[0][0]
        integral = sum(
            0.5 * (v0 + v1) * (x1 - x0) for (x0, v0), (x1, v1) in itertools.pairwise(with_x)
        )
        return integral / total_x
    return sum(val for _, val in samples) / len(samples)


def _station_roof_height(
    spec: KilnSpec,
    ch: ChamberSpec,
    rf: RoofSpec,
    z0: float,
    fallback_wall_h: float | None,
) -> tuple[float | None, float | None]:
    wall_samples: list[tuple[float | None, float]] = []
    rise_samples: list[tuple[float | None, float]] = []
    for st in rf.stations:
        sp_vals: list[float] = []
        for sp in st.springings:
            if sp.z is not None:
                val = _is_bounded_band(sp.z, "point")
                if val is None:
                    sp_vals = []
                    break
                sp_vals.append(val)
        st_wall_h = (sum(sp_vals) / len(sp_vals) - z0) if sp_vals else fallback_wall_h
        if st_wall_h is None:
            continue
        st_rise = _is_bounded_band(st.rise, "point")
        if st_rise is None:
            z_crown = _is_bounded_band(st.z_crown, "point")
            if z_crown is None:
                continue
            st_rise = z_crown - z0 - st_wall_h
        if st_wall_h < 0.0 or st_rise < 0.0:
            raise HeatNotModelledError(
                f"{spec.id}.{ch.name}: station {st.name!r} height/rise must be non-negative "
                f"(wall_h={st_wall_h:g}, rise={st_rise:g})"
            )
        x_val = _is_bounded_band(st.x, "point")
        wall_samples.append((x_val, st_wall_h))
        rise_samples.append((x_val, st_rise))
    if not wall_samples:
        return None, None
    return _station_average(wall_samples), _station_average(rise_samples)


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

    rise: float | None = None
    if rf.rise is not None:
        rise = _point(rf.rise, f"{spec.id}.{rf.name}.rise")
        if wall_h is None and rf.z_crown is not None:
            wall_h = _point(rf.z_crown, f"{spec.id}.{rf.name}.z_crown") - z0_val - rise
    elif rf.z_crown is not None and wall_h is not None:
        rise = max(_point(rf.z_crown, f"{spec.id}.{rf.name}.z_crown") - z0_val - wall_h, 0.0)

    if (wall_h is None or rise is None) and rf.stations:
        st_wall_h, st_rise = _station_roof_height(spec, ch, rf, z0_val, wall_h)
        if wall_h is None:
            wall_h = st_wall_h
        if rise is None:
            rise = st_rise

    if rise is None:
        raise HeatNotModelledError(f"{spec.id}.{rf.name}.rise: roof rise is not given")
    if wall_h is None:
        raise HeatNotModelledError(f"{spec.id}.{ch.name}: wall/springline height is not given")

    return max(wall_h, 0.0), form, max(rise, 0.0)


def _arc_segment_area_and_length(
    span: float, rise: float, *, profile: str | None = None
) -> tuple[float, float]:
    """Cross-sectional area (m²) and arc length of a circular, catenary, or parabolic arch."""
    if rise <= 0.0:
        return 0.0, span
    if profile == "catenary":
        curve = CatenaryCurve(span, rise)
        return curve.area, curve.arc_length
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


def _vault_z(span: float, wall_h: float, rise: float, u: float) -> float:
    if rise <= 0.0:
        return wall_h
    uc = min(abs(u), span / 2.0)
    if rise <= 0.5 * span + 1e-12:
        r = (span * span / 4.0 + rise * rise) / (2.0 * rise)
        zc = wall_h + rise - r
        return zc + math.sqrt(max(0.0, r * r - uc * uc))
    a = 4.0 * rise / (span * span)
    return wall_h + rise - a * uc * uc


def _crossing_vaults_volume(
    length: float,
    width: float,
    wall_h_ac: float,
    rise_ac: float,
    wall_h_al: float,
    rise_al: float,
    n: int = 32,
) -> float:
    """Volume under ``max(z_across(y), z_along(x))`` on a rectangular plan via 2-D Simpson."""
    hx = 0.5 * length / n
    hy = 0.5 * width / n
    zx = [_vault_z(length, wall_h_al, rise_al, i * hx) for i in range(n + 1)]
    zy = [_vault_z(width, wall_h_ac, rise_ac, j * hy) for j in range(n + 1)]
    total = 0.0
    for i in range(n + 1):
        wx = 1.0 if i in (0, n) else (4.0 if i % 2 else 2.0)
        z_al = zx[i]
        row = 0.0
        for j in range(n + 1):
            wy = 1.0 if j in (0, n) else (4.0 if j % 2 else 2.0)
            row += wy * max(zy[j], z_al)
        total += wx * row
    return 4.0 * (hx / 3.0) * (hy / 3.0) * total


def _single_chamber_geometry(spec: KilnSpec, ch: ChamberSpec) -> ChamberGeometry:
    """Resolve one chamber's SI dimensions, roof rise, floor area, and volume."""
    floor_area, box_sides, dia = _plan_area(spec, ch)
    roofs = spec.roofs_over(ch.name)
    if len(roofs) == 2 and any(rf.crosses is not None for rf in roofs):
        r0, r1 = roofs
        s0, s1 = (r0.spans or "across"), (r1.spans or "across")
        linked = r0.crosses == r1.name or r1.crosses == r0.name
        if not (
            linked and r0.form == "vault" and r1.form == "vault" and {s0, s1} == {"across", "along"}
        ):
            raise HeatNotModelledError(
                f"{spec.id}: crossing or multi-part roofs over {ch.name!r} are not supported"
            )
        if box_sides is None or ch.plan not in ("rectangle", None) or ch.outline:
            raise HeatNotModelledError(
                f"{spec.id}.{ch.name}: crossing vaults require a rectangle plan"
            )
        width, length = box_sides
        wh0, _, rise0 = _wall_and_rise(spec, ch, r0)
        wh1, _, rise1 = _wall_and_rise(spec, ch, r1)
        wall_h_ac, rise_ac = (wh0, rise0) if s0 == "across" else (wh1, rise1)
        wall_h_al, rise_al = (wh1, rise1) if s0 == "across" else (wh0, rise0)
        vol = _crossing_vaults_volume(length, width, wall_h_ac, rise_ac, wall_h_al, rise_al)
        part_for_shell = next((rf.name for rf in roofs if spec.shells_covering(rf.name)), ch.name)
        return ChamberGeometry(
            chamber_name=ch.name,
            plan=ch.plan or "rectangle",
            length=length,
            width=width,
            diameter=None,
            sides=ch.sides,
            height=wall_h_ac,
            roof_form="crossing",
            roof_rise=max(rise_ac, rise_al),
            roof_spans=None,
            floor_area=floor_area,
            volume=vol,
            on_ground=_is_on_ground(ch),
            shell_emissivity=shell_emissivity_from_spec(spec, part_for_shell),
            ambient_k=ambient_from_spec(spec),
            elevation_m=elevation_from_spec(spec),
        )

    rf = _roof_for_chamber(spec, ch)
    wall_h, roof_form, roof_rise = _wall_and_rise(spec, ch, rf)
    if box_sides is not None:
        width, length = box_sides
        plan = ch.plan or ("outline" if ch.outline else "rectangle")
        if roof_form == "vault":
            spans = rf.spans or "across"
            span = width if spans == "across" else length
            run_len = length if spans == "across" else width
            seg_area, _ = _arc_segment_area_and_length(span, roof_rise, profile=rf.profile)
            cap = (math.pi / 4.0 * seg_area * run_len) if plan == "oval" else (seg_area * run_len)
            vol = floor_area * wall_h + cap
        elif roof_form == "dome":
            spans = None
            if plan == "oval":
                cap_vol = (math.pi * roof_rise / 6.0) * (
                    3.0 * (0.5 * width) * (0.5 * length) + roof_rise * roof_rise
                )
            else:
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
        roof_profile=rf.profile,
    )


def geometry_summary_from_spec(spec: KilnSpec, chamber_name: str | None = None) -> ChamberGeometry:
    """Resolve SI dimensions, roof rise, floor area, and volume for one or all chambers."""
    if chamber_name is not None or len(spec.chambers) <= 1:
        return _single_chamber_geometry(spec, _chamber(spec, chamber_name))
    if _is_bounded_band(spec.chambers[0].z_floor, "point") is None:
        return _single_chamber_geometry(spec, _default_ware_chamber(spec))
    geoms = tuple(_single_chamber_geometry(spec, ch) for ch in spec.chambers)
    g0 = geoms[0]
    return ChamberGeometry(
        chamber_name=f"{geoms[0].chamber_name}..{geoms[-1].chamber_name}",
        plan=g0.plan if all(g.plan == g0.plan for g in geoms) else "mixed",
        length=sum(g.length for g in geoms),
        width=max(g.width for g in geoms),
        diameter=g0.diameter if all(g.diameter == g0.diameter for g in geoms) else None,
        sides=g0.sides if all(g.sides == g0.sides for g in geoms) else None,
        height=max(g.height for g in geoms),
        roof_form=g0.roof_form if all(g.roof_form == g0.roof_form for g in geoms) else "mixed",
        roof_rise=max(g.roof_rise for g in geoms),
        roof_spans=g0.roof_spans if all(g.roof_spans == g0.roof_spans for g in geoms) else None,
        floor_area=sum(g.floor_area for g in geoms),
        volume=sum(g.volume for g in geoms),
        on_ground=any(g.on_ground for g in geoms),
        shell_emissivity=g0.shell_emissivity,
        ambient_k=g0.ambient_k,
        elevation_m=g0.elevation_m,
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


def _tri_area(tri: Tri) -> float:
    p0, p1, p2 = tri[0], tri[1], tri[2]
    ax, ay, az = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    bx, by, bz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    cx, cy, cz = ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)


def _nondegenerate_tris(tris: Sequence[Tri], min_area: float = 1e-9) -> list[Tri]:
    return [tri for tri in tris if _tri_area(tri) > min_area]


def _arch_profile(
    span: float,
    wall_h: float,
    rise: float,
    n_seg: int = 24,
    *,
    profile: str | None = None,
) -> list[tuple[float, float]]:
    """Points ``(u, z)`` along a circular, catenary, or parabolic arch."""
    us = np.linspace(-span / 2.0, span / 2.0, n_seg + 1)
    if rise <= 0.0:
        return [(float(u), wall_h) for u in us]
    if profile == "catenary":
        curve = CatenaryCurve(span, rise)
        return [(float(u), wall_h + curve.z(float(u))) for u in us]
    if rise <= 0.5 * span + 1e-12:
        r = (span * span / 4.0 + rise * rise) / (2.0 * rise)
        zc = wall_h + rise - r
        return [(float(u), zc + math.sqrt(max(0.0, r * r - float(u) * float(u)))) for u in us]
    a = 4.0 * rise / (span * span)
    return [(float(u), wall_h + rise - a * float(u) * float(u)) for u in us]


def _partial_lid_spec(spec: KilnSpec, rf: RoofSpec) -> tuple[float, float, Layer | None] | None:
    """Resolve ``(cover_share, thickness_m, custom_layer_or_None)`` for a partial open-top lid.

    Returns ``None`` when ``rf.form != 'open'`` or when the open top is bare (no cover fraction or
    cover thickness).
    """
    if rf.form != "open" or (rf.cover_share is None and rf.cover_thickness is None):
        return None
    if rf.cover_share is None:
        raise HeatNotModelledError(f"{spec.id}.{rf.name}.cover_share: missing from open-top cover")
    share = _point(rf.cover_share, f"{spec.id}.{rf.name}.cover_share")
    if not 0.0 < share <= 1.0:
        raise HeatNotModelledError(
            f"{spec.id}.{rf.name}.cover_share: must lie in (0, 1], got {share}"
        )

    custom_layer: Layer | None = None
    for lin in rf.linings:
        if lin.layers and (lin.layers[0].library or lin.layers[0].material or lin.layers[0].mix):
            ly = lin.layers[0]
            if ly.thickness is None and rf.cover_thickness is not None:
                from kilndesigner.v2.spec import LayerSpec as _LayerSpec

                ly = _LayerSpec(
                    ly.material, ly.library, ly.mix, rf.cover_thickness, ly.role, ly.bonded
                )
            custom_layer = layer_from_spec(ly, spec=spec)
            break

    if rf.cover_thickness is not None:
        thickness = _point(rf.cover_thickness, f"{spec.id}.{rf.name}.cover_thickness")
    elif custom_layer is not None:
        thickness = custom_layer.thickness
    else:
        raise HeatNotModelledError(
            f"{spec.id}.{rf.name}.cover_thickness: missing from open-top cover"
        )
    if thickness <= 0.0:
        raise HeatNotModelledError(
            f"{spec.id}.{rf.name}.cover_thickness: must be > 0, got {thickness}"
        )
    return share, thickness, custom_layer


def _box_zones(geom: ChamberGeometry, cover_share: float | None = None) -> tuple[rays.Zone, ...]:
    """Watertight, inward-wound triangles for a rectangular box (with optional vault/shard lid)."""
    hx, hy, h = geom.length / 2.0, geom.width / 2.0, geom.height
    floor = _quad((-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0))
    left = _quad((-hx, hy, 0.0), (hx, hy, 0.0), (hx, hy, h), (-hx, hy, h))
    right = _quad((-hx, -hy, 0.0), (-hx, -hy, h), (hx, -hy, h), (hx, -hy, 0.0))
    front = _quad((-hx, -hy, 0.0), (-hx, hy, 0.0), (-hx, hy, h), (-hx, -hy, h))
    back = _quad((hx, -hy, 0.0), (hx, -hy, h), (hx, hy, h), (hx, hy, 0.0))
    roof: list[Tri] = []
    extra_top: list[tuple[str, list[Tri]]] = []

    if geom.roof_form == "open" and cover_share is not None:
        if cover_share >= 1.0 - 1e-12:
            extra_top.append(
                ("shard cover", _quad((-hx, -hy, h), (-hx, hy, h), (hx, hy, h), (hx, -hy, h)))
            )
        else:
            x_split = -hx + cover_share * geom.length
            extra_top.append(
                (
                    "shard cover",
                    _quad((-hx, -hy, h), (-hx, hy, h), (x_split, hy, h), (x_split, -hy, h)),
                )
            )
            extra_top.append(
                (
                    "exhaust port",
                    _quad((x_split, -hy, h), (x_split, hy, h), (hx, hy, h), (hx, -hy, h)),
                )
            )
    elif geom.roof_form == "vault" and geom.roof_rise > 0.0:
        if geom.roof_spans == "along":
            arc = _arch_profile(geom.length, h, geom.roof_rise, profile=geom.roof_profile)
            for (x0, z0), (x1, z1) in itertools.pairwise(arc):
                roof.extend(_quad((x0, -hy, z0), (x0, hy, z0), (x1, hy, z1), (x1, -hy, z1)))
                if z0 > h + 1e-12 or z1 > h + 1e-12:
                    left.append([(0.0, hy, h), (x1, hy, z1), (x0, hy, z0)])
                    right.append([(0.0, -hy, h), (x0, -hy, z0), (x1, -hy, z1)])
        else:
            arc = _arch_profile(geom.width, h, geom.roof_rise, profile=geom.roof_profile)
            for (y0, z0), (y1, z1) in itertools.pairwise(arc):
                roof.extend(_quad((-hx, y0, z0), (-hx, y1, z1), (hx, y1, z1), (hx, y0, z0)))
                if z0 > h + 1e-12 or z1 > h + 1e-12:
                    front.append([(-hx, 0.0, h), (-hx, y1, z1), (-hx, y0, z0)])
                    back.append([(hx, 0.0, h), (hx, y0, z0), (hx, y1, z1)])
    else:
        roof.extend(_quad((-hx, -hy, h), (-hx, hy, h), (hx, hy, h), (hx, -hy, h)))

    raw: list[tuple[str, list[Tri]]] = [
        ("floor", floor),
        ("left", left),
        ("right", right),
        ("front", front),
        ("back", back),
    ]
    if extra_top:
        raw.extend(extra_top)
    else:
        roof_name = "open top" if geom.roof_form == "open" else "roof"
        raw.append((roof_name, roof))
    zones: list[rays.Zone] = []
    for name, tris in raw:
        clean = _nondegenerate_tris(tris)
        if clean:
            zones.append(rays.Zone(name, np.asarray(clean, dtype=np.float64)))
    return tuple(zones)


def _cylinder_zones(
    geom: ChamberGeometry, cover_share: float | None = None
) -> tuple[rays.Zone, ...]:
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

    top_zones: list[rays.Zone] = []
    if geom.roof_form == "open" and cover_share is not None:
        if cover_share >= 1.0 - 1e-12:
            cover_tris: list[Tri] = [
                [(0.0, 0.0, h), (x1, y1, h), (x0, y0, h)]
                for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy)
            ]
            top_zones.append(rays.Zone("shard cover", np.asarray(cover_tris, dtype=np.float64)))
        else:
            scale_in = math.sqrt(1.0 - cover_share)
            ring_in = [(x * scale_in, y * scale_in) for x, y in ring_xy]
            exh_tris: list[Tri] = [
                [(0.0, 0.0, h), (x1, y1, h), (x0, y0, h)]
                for (x0, y0), (x1, y1) in itertools.pairwise(ring_in)
            ]
            cov_tris: list[Tri] = []
            for (x0_i, y0_i), (x1_i, y1_i), (x0_o, y0_o), (x1_o, y1_o) in zip(
                ring_in[:-1], ring_in[1:], ring_xy[:-1], ring_xy[1:], strict=True
            ):
                cov_tris.extend(
                    _quad((x0_i, y0_i, h), (x1_i, y1_i, h), (x1_o, y1_o, h), (x0_o, y0_o, h))
                )
            top_zones.append(rays.Zone("shard cover", np.asarray(cov_tris, dtype=np.float64)))
            top_zones.append(rays.Zone("exhaust port", np.asarray(exh_tris, dtype=np.float64)))
    elif geom.roof_form == "dome" and geom.roof_rise > 0.0:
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
        roof: list[Tri] = []
        for r0, r1 in itertools.pairwise(rings[:-1]):
            for k in range(n_circ):
                roof.extend(_quad(r0[k], r1[k], r1[k + 1], r0[k + 1]))
        apex = rings[-1][0]
        top_ring = rings[-2]
        for k in range(n_circ):
            roof.append([top_ring[k], apex, top_ring[k + 1]])
        top_zones.append(rays.Zone("roof", np.asarray(roof, dtype=np.float64)))
    else:
        roof_flat: list[Tri] = [
            [(0.0, 0.0, h), (x1, y1, h), (x0, y0, h)]
            for (x0, y0), (x1, y1) in itertools.pairwise(ring_xy)
        ]
        roof_name = "open top" if geom.roof_form == "open" else "roof"
        top_zones.append(rays.Zone(roof_name, np.asarray(roof_flat, dtype=np.float64)))

    return (
        rays.Zone("floor", np.asarray(floor, dtype=np.float64)),
        rays.Zone("wall", np.asarray(wall, dtype=np.float64)),
        *top_zones,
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
    ch = _chamber(spec, chamber_name)
    geom = geometry_summary_from_spec(spec, ch.name)
    rf = _roof_for_chamber(spec, ch)
    lid_spec = _partial_lid_spec(spec, rf)
    cover_share = lid_spec[0] if lid_spec is not None else None
    if geom.plan == "rectangle":
        if geom.roof_form == "dome":
            raise HeatNotModelledError(
                f"{spec.id}.{geom.chamber_name}: rectangular chamber with dome roof is not "
                "built in pure cavity"
            )
        zones = _box_zones(geom, cover_share=cover_share)
    elif geom.plan in ("oval", "outline"):
        raise HeatNotModelledError(
            f"{spec.id}.{geom.chamber_name}: {geom.plan} chamber is not built in pure cavity"
        )
    else:
        zones = _cylinder_zones(geom, cover_share=cover_share)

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

    inlet_roles = {
        "air-inlet",
        "mouth",
        "inlet-flue",
        "burner-port",
        "stoke-hole",
        "ash-pit-mouth",
    }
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
    if material_id.startswith("mix:"):
        kind = "dense_castable" if material_id.endswith(":dense") else "insulating_castable"
    else:
        kind = material(material_id).kind
    keys, factor = EMISSIVITY_CLASS[cls]
    if kind not in keys:
        raise HeatNotModelledError(f"{material_id}: no hot-face emissivity sourced for {kind}")
    return line(keys[kind], factor)


hot_face_emissivity_line = _emissivity_line


def _face_linings(
    spec: KilnSpec, ch: ChamberSpec, rf: RoofSpec, face: str
) -> tuple[LiningSpec, ...]:
    if face == "floor":
        if ch.floor_lining is None:
            raise HeatNotModelledError(f"{spec.id}.{ch.name}.floor.lining: missing from KilnSpec")
        return (ch.floor_lining,)
    if face == "roof":
        if not rf.linings:
            raise HeatNotModelledError(f"{spec.id}.{rf.name}.lining: missing from KilnSpec")
        return (rf.linings[0],)
    matched = tuple(w for w in ch.walls if face in w.faces or "all" in w.faces)
    if not matched:
        raise HeatNotModelledError(f"{spec.id}.{ch.name}: no wall lining for face {face!r}")
    return matched


def _earth_backing(
    spec: KilnSpec,
    ch: ChamberSpec,
    geom: ChamberGeometry,
    face: str,
    linings: tuple[LiningSpec, ...],
    earth_duration: float | None,
) -> tuple[LiningSpec, float, float] | None:
    """Resolve ``(lining, buried_share, duration)`` when a face has earth/hillside backing."""
    earth_lin = next(
        (lin for lin in linings if lin.backing_by and lin.backing_by.lower() in EARTH_BACKINGS),
        None,
    )
    if earth_lin is None:
        return None
    dur = earth_duration if earth_duration is not None else firing_time_from_spec(spec)
    if dur is None:
        raise HeatNotModelledError(
            f"{spec.id}.{ch.name}.{face}: earth-backed wall requires firing duration "
            "(spec.firing.time or target_time)"
        )
    if dur <= 0.0:
        raise HeatNotModelledError(
            f"{spec.id}.{ch.name}.{face}: firing duration must be > 0, got {dur}"
        )
    if (
        face not in ("floor", "roof")
        and earth_lin.z_from is not None
        and earth_lin.z_to is not None
        and ch.z_floor is not None
        and geom.height > 0.0
    ):
        z0 = _point(ch.z_floor, f"{spec.id}.{ch.name}.z_floor")
        zf = _point(earth_lin.z_from, f"{spec.id}.{ch.name}.{earth_lin.name}.z_from")
        zt = _point(earth_lin.z_to, f"{spec.id}.{ch.name}.{earth_lin.name}.z_to")
        buried_h = max(0.0, min(zt, z0 + geom.height) - max(zf, z0))
        share = buried_fraction(buried_h, geom.height)
    else:
        share = 1.0
    return earth_lin, share, dur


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


_CLOSED_DURING_FIRING_ROLES = frozenset(
    {
        "door",
        "wicket",
        "spy-hole",
        "peephole",
        "salt-hole",
        "salt-port",
        "bung",
        "cleanout",
        "clean-out",
    }
)


def _is_closed_during_firing(spec_ops: Mapping[str, OpeningSpec], info: OpeningSummary) -> bool:
    """Return ``True`` for loading doors, wickets, and plugged ports shut during firing."""
    if info.role not in _CLOSED_DURING_FIRING_ROLES:
        return False
    op = spec_ops.get(info.name)
    if op is not None and op.states:
        return False
    active_roles = {"air-inlet", "mouth", "inlet-flue", "burner-port", "exit-flue", "flue", "vent"}
    return not (op is not None and bool(set(op.also) & active_roles))


def _patch_opening_kind(op_map: dict[str, OpeningSummary], name: str) -> Opening:
    info = op_map[name]
    if info.role in ("exit-flue", "flue"):
        return Opening(name, "flue", info.face or "")
    if info.role in ("inlet-flue", "burner-port", "mouth", "throat"):
        return Opening(name, "flame", zone=0)
    return Opening(name, "room")


def _build_face_wall(
    spec: KilnSpec,
    ch: ChamberSpec,
    rf: RoofSpec,
    geom: ChamberGeometry,
    base_face: str,
    surf_name: str,
    a_in: float,
    *,
    zone_idx: int,
    t_room: float,
    ground_soil: Soil,
    emissivity: Emissivity,
    under_firebox: bool,
    allow_ground: bool,
    earth_duration: float | None,
) -> tuple[Face, Ground | None, tuple[Step, ...]]:
    """Build a ``Face`` (and optional ``Ground`` + ``Step``s) for one chamber surface."""
    linings = _face_linings(spec, ch, rf, base_face)
    earth_info = _earth_backing(spec, ch, geom, base_face, linings, earth_duration)
    if earth_info is not None:
        earth_lin, buried_share, dur = earth_info
        layers = wall_layers_from_spec(earth_lin, spec=spec)
        t = sum(x.thickness for x in layers)
        a_out = _face_outside_area(geom, base_face, a_in, t)
        part_name = rf.name if (base_face == "roof" and spec.shells_covering(rf.name)) else ch.name
        eps_out = shell_emissivity_from_spec(spec, part_name)
        air_surf = _still_air_surface(geom, base_face, t, eps_out) if buried_share < 1.0 else None
        wall = earth_wall(
            surf_name,
            layers,
            linear_area(a_in, a_out, t),
            duration=dur,
            buried_share=buried_share,
            soil=ground_soil,
            air_surface=air_surf,
            t_ambient=t_room,
            earth_area=a_out,
        )
        return (
            Face(surf_name, wall, _emissivity_line(layers[0].name, emissivity), zone_idx),
            None,
            wall.steps,
        )

    layers = wall_layers_from_spec(linings[0], spec=spec)
    t = sum(x.thickness for x in layers)
    a_out = _face_outside_area(geom, base_face, a_in, t)
    soil: Ground | None = None
    if base_face == "floor" and geom.on_ground and allow_ground:
        soil = ground(a_out, ground_soil, max(8.0, 4.0 * math.sqrt(a_out / math.pi)))
        outside = Outside("ground", None, t_room)
    elif base_face == "floor" and (under_firebox or geom.on_ground):
        outside = Outside("adiabatic", None, t_room)
    else:
        part_name = rf.name if (base_face == "roof" and spec.shells_covering(rf.name)) else ch.name
        eps_out = shell_emissivity_from_spec(spec, part_name)
        outside = Outside("air", _still_air_surface(geom, base_face, t, eps_out), t_room)
    wall = CellWall(surf_name, layers, linear_area(a_in, a_out, t), outside)
    return Face(surf_name, wall, _emissivity_line(layers[0].name, emissivity), zone_idx), soil, ()


def _append_lid_or_wall(
    spec: KilnSpec,
    ch: ChamberSpec,
    rf: RoofSpec,
    geom: ChamberGeometry,
    base_face: str,
    surf_name: str,
    exhaust_name: str,
    area_map: dict[str, float],
    *,
    zone_idx: int,
    t_room: float,
    ground_soil: Soil,
    emissivity: Emissivity,
    under_firebox: bool,
    allow_ground: bool,
    earth_duration: float | None,
    faces: list[Face],
    openings: list[Opening],
    extra_steps: list[Step],
) -> Ground | None:
    if base_face == "open top":
        openings.append(Opening(surf_name, "room"))
        return None
    if base_face == "exhaust port":
        return None
    if base_face == "shard cover":
        lid_info = _partial_lid_spec(spec, rf)
        assert lid_info is not None
        share, thickness, custom_layer = lid_info
        open_area = area_map[surf_name] + area_map.get(exhaust_name, 0.0)
        lid = partial_lid(
            open_area,
            share,
            thickness,
            t_ambient=t_room,
            layer=custom_layer,
            zone=zone_idx,
            wall_name=surf_name,
            exhaust_name=exhaust_name,
        )
        faces.append(lid.face)
        if exhaust_name in area_map:
            openings.append(lid.exhaust)
        extra_steps.extend(lid.steps)
        return None
    face_obj, soil, wall_steps = _build_face_wall(
        spec,
        ch,
        rf,
        geom,
        base_face,
        surf_name,
        area_map[surf_name],
        zone_idx=zone_idx,
        t_room=t_room,
        ground_soil=ground_soil,
        emissivity=emissivity,
        under_firebox=under_firebox,
        allow_ground=allow_ground,
        earth_duration=earth_duration,
    )
    faces.append(face_obj)
    extra_steps.extend(wall_steps)
    return soil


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
    earth_duration: float | None = None,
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

    op_map = {o.name: o for o in cavity.openings}
    spec_op_map = {o.name: o for o in spec.openings_on(ch.name)}
    active_patches = tuple(
        p for p in cavity.patches if not _is_closed_during_firing(spec_op_map, op_map[p.name])
    )
    grey, pwc, _ = _grey(prod, wsgg)
    vol = max(cavity.volume - rays.box_volume(setting.lo, setting.hi), 1e-6)
    traced = rays.trace(
        [*cavity.zones, setting_box],
        active_patches,
        rays=n_rays,
        seed=seed,
        volume=vol,
    )
    exchange = gasrad.exchange_for(traced, grey, pwc)
    area_map = {n: float(a) for n, a in zip(traced.names, traced.areas, strict=True)}

    under_firebox = any(fb.lies == "under" or "under" in (fb.role or "") for fb in spec.fireboxes)
    faces: list[Face] = []
    openings: list[Opening] = []
    extra_steps: list[Step] = []
    soil: Ground | None = None

    for p in active_patches:
        openings.append(_patch_opening_kind(op_map, p.name))

    for face in cavity.face_names:
        got_soil = _append_lid_or_wall(
            spec,
            ch,
            rf,
            geom,
            face,
            face,
            "exhaust port",
            area_map,
            zone_idx=0,
            t_room=t_room,
            ground_soil=ground_soil,
            emissivity=emissivity,
            under_firebox=under_firebox,
            allow_ground=True,
            earth_duration=earth_duration,
            faces=faces,
            openings=openings,
            extra_steps=extra_steps,
        )
        if got_soil is not None:
            soil = got_soil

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
        *extra_steps,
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


# --- Direct draft Path builder --------------------------------------------------------------------


def _single_opening_geom(
    spec: KilnSpec, op: OpeningSpec, end: BandEnd
) -> tuple[float, float, float, bool]:
    """Return ``(width_m, height_m, area_each_m2, is_round)`` for one opening or raise."""
    if op.diameter is not None:
        dia = _band_val(op.diameter, f"{spec.id}.{op.name}.diameter", end)
        area = math.pi * (dia / 2.0) ** 2
        return dia, dia, area, True

    h_band = op.height if op.height is not None else op.length
    if op.width is not None and h_band is not None:
        w = _band_val(op.width, f"{spec.id}.{op.name}.width", end)
        h = _band_val(h_band, f"{spec.id}.{op.name}.height", end)
        rnd = op.shape in ("circle", "oval")
        area = (math.pi / 4.0 * w * h) if rnd else (w * h)
        return w, h, area, rnd

    if op.area is not None:
        area = _band_val(op.area, f"{spec.id}.{op.name}.area", end)
        side = math.sqrt(area)
        return side, side, area, False

    raise HeatNotModelledError(f"{spec.id}.{op.name}: opening width/height/diameter/area missing")


def _opening_dims(
    spec: KilnSpec, op: OpeningSpec, end: BandEnd
) -> tuple[int, float, float, float, bool]:
    """Return ``(count, width_m, height_m, area_each_m2, is_round)`` or raise."""
    has_single_dims = (
        op.diameter is not None
        or op.area is not None
        or (op.width is not None and (op.height is not None or op.length is not None))
    )
    if (
        not op.members
        and not has_single_dims
        and op.total_area is not None
        and _is_bounded_band(op.count, end) is None
    ):
        area = _band_val(op.total_area, f"{spec.id}.{op.name}.total_area", end)
        if area <= 0.0:
            raise HeatNotModelledError(
                f"{spec.id}.{op.name}.total_area: must be positive, got {area:g}"
            )
        side = math.sqrt(area)
        return 1, side, side, area, False

    if op.count is not None:
        count = round(_band_val(op.count, f"{spec.id}.{op.name}.count", end))
    elif op.members:
        count = sum(m.n for m in op.members)
    else:
        raise HeatNotModelledError(f"{spec.id}.{op.name}.count: missing from KilnSpec")
    if count <= 0:
        raise HeatNotModelledError(f"{spec.id}.{op.name}.count: must be >= 1, got {count}")

    if not has_single_dims and op.total_area is not None:
        area = _band_val(op.total_area, f"{spec.id}.{op.name}.total_area", end) / count
        side = math.sqrt(area)
        return count, side, side, area, False

    w, h, area, rnd = _single_opening_geom(spec, op, end)
    return count, w, h, area, rnd


def _flue_dims(spec: KilnSpec, fl: FlueSpec, end: BandEnd) -> tuple[int, float, float, float, bool]:
    """Return ``(count, width_m, height_m, area_each_m2, is_round)`` for a ``FlueSpec``."""
    count = (
        round(_band_val(fl.count, f"{spec.id}.{fl.name}.count", end)) if fl.count is not None else 1
    )
    if fl.diameter is not None:
        dia = _band_val(fl.diameter, f"{spec.id}.{fl.name}.diameter", end)
        return count, dia, dia, math.pi * (dia / 2.0) ** 2, True
    if fl.width is not None and fl.height is not None:
        w = _band_val(fl.width, f"{spec.id}.{fl.name}.width", end)
        h = _band_val(fl.height, f"{spec.id}.{fl.name}.height", end)
        return count, w, h, w * h, False
    if fl.area is not None:
        area = _band_val(fl.area, f"{spec.id}.{fl.name}.area", end)
        side = math.sqrt(area)
        return count, side, side, area, False
    raise HeatNotModelledError(f"{spec.id}.{fl.name}: flue dimensions missing from KilnSpec")


def _merge_columns(els: list[dr.Element]) -> list[dr.Element]:
    """Combine adjacent column elements in the same zone and drop zero-rise columns."""
    out: list[dr.Element] = []
    for e in els:
        if out and e.kind == "column" and out[-1].kind == "column" and out[-1].zone == e.zone:
            out[-1] = replace(e, rise=out[-1].rise + e.rise)
        else:
            out.append(e)
        if out[-1].kind == "column" and abs(out[-1].rise) < 1e-12:
            out.pop()
    return out


def _parallel_group(name: str, branches: Sequence[Sequence[dr.Element]]) -> list[dr.Element]:
    kept = [_merge_columns(list(b)) for b in branches]
    if len(kept) == 1:
        return kept[0]
    return [dr.Element(name, "parallel", "", parts=tuple(tuple(b) for b in kept))]


def _chamber_floor_z(
    spec: KilnSpec,
    idx: int,
    x_lo: float,
    x_origin: float,
    climb_slope: float,
    end: BandEnd,
) -> float:
    ch = spec.chambers[idx]
    if ch.z_floor is not None:
        return _band_val(ch.z_floor, f"{spec.id}.{ch.name}.z_floor", end)
    if idx == 0:
        return 0.0
    return (x_lo - x_origin) * climb_slope


def _chamber_x_positions(
    spec: KilnSpec, end: BandEnd
) -> tuple[list[float], list[float], list[float]]:
    """Return ``(x_lo, x_hi, t_between)`` for all chambers in ``spec``."""
    n = len(spec.chambers)
    x_lo: list[float] = []
    x_hi: list[float] = []
    t_bw: list[float] = []
    for k, ch in enumerate(spec.chambers):
        if ch.plan == "circle" or (ch.plan == "polygon" and ch.diameter is not None):
            length = _band_val(ch.diameter, f"{spec.id}.{ch.name}.diameter", end)
        else:
            length = _band_val(ch.length, f"{spec.id}.{ch.name}.length", end)
        if k == 0:
            x0 = _band_val(ch.x_from, f"{spec.id}.{ch.name}.x_from", end) if ch.x_from else 0.0
        elif ch.x_from is not None:
            x0 = _band_val(ch.x_from, f"{spec.id}.{ch.name}.x_from", end)
        else:
            x0 = x_hi[k - 1] + t_bw[k - 1]
        x_lo.append(x0)
        x_hi.append(x0 + length)
        if k < n - 1:
            nxt = spec.chambers[k + 1]
            bw = _find_between_wall(spec, ch.name, nxt.name)
            t_bw.append(_between_thickness(spec, ch, nxt, bw, end))
    return x_lo, x_hi, t_bw


def _find_between_wall(spec: KilnSpec, a: str, b: str) -> WallSpec | None:
    pair = {a, b}
    for w in spec.walls:
        if pair.issubset(set(w.between)):
            return w
    return None


def _between_thickness(
    spec: KilnSpec, ch_a: ChamberSpec, ch_b: ChamberSpec, bw: WallSpec | None, end: BandEnd
) -> float:
    if bw is not None:
        if bw.thickness is not None:
            return _band_val(bw.thickness, f"{spec.id}.{bw.name}.thickness", end)
        kt = bw.lining.known_thickness
        if kt is not None:
            return _band_val(kt, f"{spec.id}.{bw.name}.lining.thickness", end)
    if ch_a.x_from is not None and ch_a.length is not None and ch_b.x_from is not None:
        gap = _band_val(ch_b.x_from, f"{spec.id}.{ch_b.name}.x_from", end) - (
            _band_val(ch_a.x_from, f"{spec.id}.{ch_a.name}.x_from", end)
            + _band_val(ch_a.length, f"{spec.id}.{ch_a.name}.length", end)
        )
        if gap > 0.0:
            return gap
    if ch_a.name in ch_b.within or ch_b.name in ch_a.within:
        inner = ch_b if ch_a.name in ch_b.within else ch_a
        t_inner = _known_face_thickness(spec, inner, "wall", end)
        if t_inner is None:
            for w in inner.walls:
                kt = w.known_thickness
                if kt is not None:
                    t_inner = _band_val(kt, f"{spec.id}.{inner.name}.{w.name}.thickness", end)
                    break
        if t_inner is not None:
            return t_inner
    t_back = _known_face_thickness(spec, ch_a, "back", end, allow_all=False)
    t_front = _known_face_thickness(spec, ch_b, "front", end, allow_all=False)
    if t_back is not None and t_front is not None:
        return t_back if bw is not None else t_back + t_front
    if t_back is not None:
        return t_back
    if t_front is not None:
        return t_front
    raise HeatNotModelledError(
        f"{spec.id}: separating wall thickness between {ch_a.name!r} and {ch_b.name!r} is missing"
    )


def _known_face_thickness(
    spec: KilnSpec, ch: ChamberSpec, face: str | None, end: BandEnd, *, allow_all: bool = True
) -> float | None:
    if face is None:
        return None
    if face == "floor" and ch.floor_thickness is not None:
        return _band_val(ch.floor_thickness, f"{spec.id}.{ch.name}.floor_thickness", end)
    if face in ("roof", "crown", "surface"):
        roofs = spec.roofs_over(ch.name)
        if roofs and roofs[0].linings:
            kt = roofs[0].linings[0].known_thickness
            if kt is not None:
                return _band_val(kt, f"{spec.id}.{roofs[0].name}.thickness", end)
        return None
    for w in ch.walls:
        if face in w.faces or (allow_all and "all" in w.faces):
            kt = w.known_thickness
            if kt is not None:
                return _band_val(kt, f"{spec.id}.{ch.name}.{w.name}.thickness", end)
    return None


def _op_chamber_target(spec: KilnSpec, op: OpeningSpec) -> str | None:
    """Return the chamber name an opening serves, or ``None`` if outside/chimney only."""
    ch_names = {c.name for c in spec.chambers}
    fb_map = {fb.name: fb for fb in spec.fireboxes}
    op_map = {o.name: o for o in spec.openings}
    wall_map = {w.name: w for w in spec.walls}
    rf_map = {r.name: r for r in spec.roofs}
    cm_map = {c.name: c for c in spec.chimneys}
    seen: set[str] = set()
    queue: list[str | None] = [op.host, *op.joins]
    while queue:
        cand = queue.pop(0)
        if cand is None or cand in seen:
            continue
        seen.add(cand)
        if cand in ch_names:
            return cand
        if cand in fb_map:
            fb = fb_map[cand]
            if fb.within in ch_names:
                return fb.within
            if fb.fires and fb.fires[0] in ch_names:
                return fb.fires[0]
        if cand in wall_map:
            queue.extend(wall_map[cand].between)
        if cand in rf_map:
            queue.extend(rf_map[cand].over)
        if cand in cm_map:
            queue.extend((cm_map[cand].rises_from, cm_map[cand].stands_over))
        if cand in op_map:
            host_op = op_map[cand]
            queue.append(host_op.host)
            queue.extend(host_op.joins)
    if len(spec.chambers) == 1 and op.host is None and not op.joins:
        return spec.chambers[0].name
    return None


def _intake_branch_elements(
    label: str,
    zone_name: str,
    z_floor: float,
    w: float,
    h: float,
    area: float,
    rnd: bool,
    count: int,
    t_wall: float | None,
    z_foot_val: float | None,
    mouth_scale: float,
) -> list[dr.Element]:
    inlet_el = dr.inlet(label, area, count)
    if mouth_scale < 1.0:
        inlet_el = replace(inlet_el, k=inlet_el.k / (mouth_scale**2))
    branch: list[dr.Element] = [inlet_el]
    if t_wall is not None and t_wall > 0.0:
        branch.append(dr.duct(f"{label} passage", "room", w, h, t_wall, count, rnd=rnd))
    if z_foot_val is not None:
        z_in = z_foot_val + 0.5 * h
        branch.append(dr.column(f"{label} to {zone_name}", zone_name, z_floor - z_in))
    return branch


def _aggregate_burner_ports(
    spec: KilnSpec,
    burner_ops: Sequence[OpeningSpec],
    ch: ChamberSpec,
    zone_name: str,
    z_floor: float,
    end: BandEnd,
    mouth_scale: float,
) -> tuple[list[dr.Element] | None, str | None]:
    """Aggregate identical uncounted ``burner-port`` openings using ``spec.burners`` total count."""
    if not burner_ops:
        return None, None
    if any(op.count is not None or op.members for op in burner_ops):
        return None, None
    if not all(
        op.host == ch.name or ("outside" in op.joins and ch.name in op.joins) for op in burner_ops
    ):
        return None, None

    port_names = {op.name for op in burner_ops}
    matching_burners = [
        b
        for b in spec.burners
        if b.fires == ch.name or (b.fires is None and any(p in port_names for p in b.ports))
    ]
    if not matching_burners:
        return None, None

    try:
        geoms = [_single_opening_geom(spec, op, end) for op in burner_ops]
    except HeatNotModelledError as exc:
        return None, str(exc)

    w0, h0, area0, rnd0 = geoms[0]
    if not all(
        rnd == rnd0
        and math.isclose(w, w0, rel_tol=1e-9, abs_tol=1e-12)
        and math.isclose(h, h0, rel_tol=1e-9, abs_tol=1e-12)
        and math.isclose(area, area0, rel_tol=1e-9, abs_tol=1e-12)
        for w, h, area, rnd in geoms[1:]
    ):
        return None, f"{spec.id}.{ch.name}: burner-port dimensions differ across openings"

    total_count = 0
    for b in matching_burners:
        if b.count is None:
            return None, f"{spec.id}.{b.name}.count: missing from KilnSpec"
        try:
            c = round(_band_val(b.count, f"{spec.id}.{b.name}.count", end))
        except HeatNotModelledError as exc:
            return None, str(exc)
        if c <= 0:
            return None, f"{spec.id}.{b.name}.count: must be >= 1, got {c}"
        total_count += c

    t_walls = [_known_face_thickness(spec, ch, op.face, end) for op in burner_ops]
    t0 = t_walls[0]
    t_wall = (
        t0
        if t0 is not None
        and all(
            t is not None and math.isclose(t, t0, rel_tol=1e-9, abs_tol=1e-12) for t in t_walls[1:]
        )
        else None
    )

    try:
        z_feet = [
            _band_val(op.z_foot, f"{spec.id}.{op.name}.z_foot", end)
            if op.z_foot is not None
            else None
            for op in burner_ops
        ]
    except HeatNotModelledError as exc:
        return None, str(exc)
    z0 = z_feet[0]
    z_foot_val = (
        z0
        if z0 is not None
        and all(
            zf is not None and math.isclose(zf, z0, rel_tol=1e-9, abs_tol=1e-12)
            for zf in z_feet[1:]
        )
        else None
    )

    label = burner_ops[0].name if len(burner_ops) == 1 else f"{ch.name} burner-ports"
    return (
        _intake_branch_elements(
            label,
            zone_name,
            z_floor,
            w0,
            h0,
            area0,
            rnd0,
            total_count,
            t_wall,
            z_foot_val,
            mouth_scale,
        ),
        None,
    )


def _intake_branches(
    spec: KilnSpec,
    ops: Sequence[OpeningSpec],
    ch: ChamberSpec,
    zone_name: str,
    z_floor: float,
    end: BandEnd,
    mouth_scale: float = 1.0,
) -> tuple[list[dr.Element], list[str]]:
    """Build parallel/single intake elements for openings serving chamber ``ch``."""
    branches: list[list[dr.Element]] = []
    errors: list[str] = []

    burner_ops = [op for op in ops if op.role == "burner-port" or "burner-port" in op.also]
    agg_branch, agg_err = _aggregate_burner_ports(
        spec, burner_ops, ch, zone_name, z_floor, end, mouth_scale
    )
    if agg_branch is not None:
        branches.append(agg_branch)
        remaining_ops = [op for op in ops if op not in burner_ops]
    else:
        if agg_err is not None:
            errors.append(agg_err)
        remaining_ops = list(ops)

    for op in remaining_ops:
        try:
            count, w, h, area, rnd = _opening_dims(spec, op, end)
            t_wall = _known_face_thickness(spec, ch, op.face, end)
            z_foot_val = (
                _band_val(op.z_foot, f"{spec.id}.{op.name}.z_foot", end)
                if op.z_foot is not None
                else None
            )
            branch = _intake_branch_elements(
                op.name,
                zone_name,
                z_floor,
                w,
                h,
                area,
                rnd,
                count,
                t_wall,
                z_foot_val,
                mouth_scale,
            )
        except HeatNotModelledError as exc:
            errors.append(str(exc))
            continue
        branches.append(branch)
    if not branches:
        return [], errors
    return _parallel_group(f"{ch.name} air intakes", branches), errors


def _inter_chamber_flue_info(
    spec: KilnSpec,
    ch_a: ChamberSpec,
    ch_b: ChamberSpec,
    bw: WallSpec | None,
    end: BandEnd,
) -> tuple[int, float, float, float, bool, float | None] | None:
    """Return ``(count, w, h, area, rnd, z_foot)`` for sized flues between two chambers."""
    pair = {ch_a.name, ch_b.name}
    flue_roles = {"flue", "exit-flue", "inlet-flue"}
    for op in spec.openings:
        roles = {op.role, *op.also}
        if not (roles & flue_roles):
            continue
        if set(op.joins) == pair or (bw is not None and op.host == bw.name):
            count, w, h, area, rnd = _opening_dims(spec, op, end)
            zf = (
                _band_val(op.z_foot, f"{spec.id}.{op.name}.z_foot", end)
                if op.z_foot is not None
                else None
            )
            return count, w, h, area, rnd, zf
    for fl in spec.flues:
        if set(fl.joins) == pair:
            count, w, h, area, rnd = _flue_dims(spec, fl, end)
            zf = (
                _band_val(fl.z_floor, f"{spec.id}.{fl.name}.z_floor", end)
                if fl.z_floor is not None
                else None
            )
            return count, w, h, area, rnd, zf
    return None


def _chimney_dims(
    spec: KilnSpec, cm: ChimneySpec, z_last_floor: float, end: BandEnd
) -> tuple[float, float, float, float, float, bool, int, str | None]:
    """Return ``(z_base, z_top, cw, cd, area, rnd, count, left_out)`` for a ``ChimneySpec``."""
    z_base = (
        _band_val(cm.z_foot, f"{spec.id}.{cm.name}.z_foot", end)
        if cm.z_foot is not None
        else z_last_floor
    )
    if cm.height is not None:
        h_cm = _band_val(cm.height, f"{spec.id}.{cm.name}.height", end)
        z_top = z_base + h_cm
    elif cm.z_top is not None:
        z_top = _band_val(cm.z_top, f"{spec.id}.{cm.name}.z_top", end)
    else:
        raise HeatNotModelledError(f"{spec.id}.{cm.name}.height: chimney height is missing")

    if not cm.sections:
        raise HeatNotModelledError(f"{spec.id}.{cm.name}.sections: chimney sections are missing")
    for idx, sec in enumerate(cm.sections):
        prefix = f"{spec.id}.{cm.name}.{sec.name}"
        cnt = round(_band_val(sec.count, f"{prefix}.count", end)) if sec.count is not None else 1
        note = None if idx == 0 else f"{cm.name}.{cm.sections[0].name} section_area"
        if sec.diameter is not None:
            dia = _band_val(sec.diameter, f"{prefix}.diameter", end)
            return z_base, z_top, dia, dia, math.pi * (dia / 2.0) ** 2, True, cnt, note
        if sec.width is not None and sec.depth is not None:
            cw = _band_val(sec.width, f"{prefix}.width", end)
            cd = _band_val(sec.depth, f"{prefix}.depth", end)
            return z_base, z_top, cw, cd, cw * cd, False, cnt, note
        if sec.area is not None:
            area = _band_val(sec.area, f"{prefix}.area", end)
            side = math.sqrt(area)
            return z_base, z_top, side, side, area, False, cnt, note
    first_prefix = f"{spec.id}.{cm.name}.{cm.sections[0].name}"
    raise HeatNotModelledError(
        f"{first_prefix}: chimney section width/depth/diameter/area is missing"
    )


def _draft_chamber_chain(spec: KilnSpec) -> tuple[list[ChamberSpec], bool]:
    """Order chambers in draft flow order; return ``(chambers, vertical_stack)``."""
    ch_map = {ch.name: ch for ch in spec.chambers}
    stack_next: dict[str, str] = {}
    has_below: set[str] = set()
    for rf in spec.roofs:
        if rf.form == "floor-above" and rf.floor_of in ch_map and len(rf.over) == 1:
            low_name = rf.over[0]
            if low_name in ch_map and low_name != rf.floor_of:
                if low_name in stack_next or rf.floor_of in has_below:
                    raise HeatNotModelledError(
                        f"{spec.id}: branching floor-above chamber stacks are not supported"
                    )
                stack_next[low_name] = rf.floor_of
                has_below.add(rf.floor_of)
    if not stack_next:
        return list(spec.chambers), False
    roots = [ch.name for ch in spec.chambers if ch.name not in has_below]
    if len(roots) != 1 or len(stack_next) != len(spec.chambers) - 1:
        raise HeatNotModelledError(
            f"{spec.id}: non-linear or mixed floor-above chamber stacks are not supported"
        )
    ordered: list[ChamberSpec] = []
    cur: str | None = roots[0]
    seen: set[str] = set()
    while cur is not None and cur not in seen:
        seen.add(cur)
        ordered.append(ch_map[cur])
        cur = stack_next.get(cur)
    if len(ordered) != len(spec.chambers):
        raise HeatNotModelledError(
            f"{spec.id}: non-linear or mixed floor-above chamber stacks are not supported"
        )
    return ordered, True


def _floor_plan_area_and_thickness(
    spec: KilnSpec, low_ch: ChamberSpec, high_ch: ChamberSpec, end: BandEnd
) -> tuple[float | None, float | None]:
    """Return ``(floor_thickness_m, approach_plan_area_m2)`` for a vertically stacked pair."""
    t_floor: float | None = None
    if high_ch.floor_thickness is not None:
        t_floor = _band_val(
            high_ch.floor_thickness, f"{spec.id}.{high_ch.name}.floor_thickness", end
        )
    else:
        for rf in spec.roofs_over(low_ch.name):
            if rf.form == "floor-above" and rf.floor_of == high_ch.name and rf.linings:
                kt = rf.linings[0].known_thickness
                if kt is not None:
                    t_floor = _band_val(kt, f"{spec.id}.{rf.name}.thickness", end)
                    break

    app_area: float | None = None
    if low_ch.diameter is not None:
        dia = _band_val(low_ch.diameter, f"{spec.id}.{low_ch.name}.diameter", end)
        app_area = math.pi * (dia / 2.0) ** 2
    elif low_ch.width is not None and low_ch.length is not None:
        app_area = _band_val(low_ch.width, f"{spec.id}.{low_ch.name}.width", end) * _band_val(
            low_ch.length, f"{spec.id}.{low_ch.name}.length", end
        )
    return t_floor, app_area


def draft_path_from_spec(
    spec: KilnSpec,
    *,
    stage: int | None = None,
    mouth_open: float = 1.0,
    end: BandEnd = "point",
    segments: int = 1,
) -> dr.Path:
    """Build a ``v2/heat/draft.Path`` directly from a ``KilnSpec`` without ``kilndesigner.model``.

    Raises :class:`HeatNotModelledError` with an explicit missing reason when required intake
    areas, chimney geometry, or unbounded bands prevent constructing a complete path.
    """
    draft_kinds = spec.firing.draft_kinds if spec.firing is not None else ()
    if spec.elements and not spec.burners and not spec.fireboxes:
        raise HeatNotModelledError(f"{spec.id}: an electric kiln draws no air for its heat")
    if "none" in draft_kinds:
        raise HeatNotModelledError(f"{spec.id}: no-draft kiln draws no draft path")
    if not draft_kinds and not spec.chimneys:
        raise HeatNotModelledError(f"{spec.id}: firing.draft_kinds and chimneys are both missing")
    fb_names = {fb.name for fb in spec.fireboxes}
    burner_fed_firebox = (
        bool(spec.burners)
        and bool(spec.fireboxes)
        and not spec.oil_drips
        and all(b.fires in fb_names for b in spec.burners)
        and not any(f.fuel_kind in ("wood", "coal", "oil") for f in spec.fuels)
    )
    if spec.burners and (spec.oil_drips or (spec.fireboxes and not burner_fed_firebox)):
        raise HeatNotModelledError(f"{spec.id}: one kind of heat at a time: burners or fireboxes")
    if not 0.0 <= mouth_open <= 1.0:
        raise HeatNotModelledError(f"{spec.id}: mouth_open must lie in [0, 1], got {mouth_open}")
    if not spec.chambers:
        raise HeatNotModelledError(f"{spec.id}: spec defines no chambers")
    if segments < 1 or (segments > 1 and len(spec.chambers) > 1):
        raise HeatNotModelledError(
            f"{spec.id}: segments={segments} only supported for single-chamber kilns"
        )

    chambers, stacked = _draft_chamber_chain(spec)
    n_ch = len(chambers)
    n_nodes = segments if n_ch == 1 else n_ch
    if stage is not None and not 0 <= stage < n_nodes:
        raise HeatNotModelledError(f"{spec.id}: stage {stage} out of range for {n_nodes} zone(s)")

    t_room = (
        _band_val(spec.site.ambient, f"{spec.id}.site.ambient", end)
        if spec.site is not None and spec.site.ambient is not None
        else DEFAULT_AMBIENT_K
    )
    elev = (
        _band_val(spec.site.elevation, f"{spec.id}.site.elevation", end)
        if spec.site is not None and spec.site.elevation is not None
        else None
    )
    pressure = float(ATMOSPHERE_1976(elev).P) if elev is not None else gas.ATM

    def z_name(k: int) -> str:
        return f"chamber {k + 1}" if n_nodes > 1 else "chamber"

    climb_slope = _band_val(spec.climb, f"{spec.id}.climb", end) if spec.climb is not None else 0.0
    notes: list[str] = []
    left_out: list[str] = []
    alias_pairs: list[tuple[str, str]] = []
    seg_rise = 0.0

    if n_ch == 1:
        ch0 = chambers[0]
        z_f0 = (
            _band_val(ch0.z_floor, f"{spec.id}.{ch0.name}.z_floor", end)
            if ch0.z_floor is not None
            else 0.0
        )
        tube_len = (
            _band_val(ch0.length, f"{spec.id}.{ch0.name}.length", end)
            if ch0.length is not None
            else 0.0
        )
        if climb_slope > 0.0 and ch0.length is None:
            raise HeatNotModelledError(
                f"{spec.id}.{ch0.name}.length: sloped tube length is required for climb rise"
            )
        seg_rise = tube_len * climb_slope / n_nodes
        z_floors = [z_f0 + k * seg_rise for k in range(n_nodes)]
    elif stacked:
        z_floors = [_band_val(ch.z_floor, f"{spec.id}.{ch.name}.z_floor", end) for ch in chambers]
    else:
        x_lo, _, _ = _chamber_x_positions(spec, end)
        z_floors = [
            _chamber_floor_z(spec, k, x_lo[k], x_lo[0], climb_slope, end) for k in range(n_ch)
        ]

    inlet_roles = {"air-inlet", "mouth", "burner-port", "ash-pit-mouth", "stoke-hole"}
    port_names = {p for b in spec.burners for p in b.ports}
    port_hosts = {op.host for op in spec.openings if op.name in port_names and op.host is not None}
    intake_ops = [
        op
        for op in spec.openings
        if (op.name in port_names or op.role in inlet_roles or bool(set(op.also) & inlet_roles))
        and not (port_names and op.name not in port_names and op.name in port_hosts)
    ]
    by_ch: dict[str, list[OpeningSpec]] = {c.name: [] for c in chambers}
    for op in intake_ops:
        tgt = _op_chamber_target(spec, op)
        if tgt is not None:
            by_ch[tgt].append(op)

    front_active = stage is None or mouth_open > 0.0
    els: list[dr.Element] = []
    if front_active:
        front_scale = mouth_open if stage is not None else 1.0
        front_ops = by_ch[chambers[0].name]
        front_els, front_errs = _intake_branches(
            spec,
            front_ops,
            chambers[0],
            z_name(0),
            z_floors[0],
            end,
            mouth_scale=front_scale,
        )
        if not front_els:
            detail = f" ({'; '.join(front_errs)})" if front_errs else ""
            raise HeatNotModelledError(
                f"{spec.id}: front air intake area/count is missing or unbounded{detail}"
            )
        els.extend(front_els)
        if not any(op.z_foot is not None for op in front_ops):
            for fb in spec.fireboxes:
                if chambers[0].name not in fb.fires and fb.within != chambers[0].name:
                    continue
                z_fb = fb.grate_z if fb.grate_z is not None else fb.z_floor
                if z_fb is not None and math.isfinite(z_fb.point):
                    dz_fb = z_floors[0] - _band_val(z_fb, f"{spec.id}.{fb.name}.z_floor", end)
                    if abs(dz_fb) > 1e-9:
                        els.append(dr.column(f"{fb.name} rise", "firebox", dz_fb))
                        alias_pairs.append(("firebox", z_name(0)))
                        break
    else:
        notes.append("the front's intakes closed for the stage")

    # Series traversal across chambers or segments
    for k in range(n_nodes):
        ch_k = chambers[0] if n_ch == 1 else chambers[k]
        if stage == k and (k > 0 or not front_active):
            side_ops = by_ch[ch_k.name] if n_ch > 1 else ([] if k > 0 else by_ch[ch_k.name])
            side_els, side_errs = _intake_branches(
                spec, side_ops, ch_k, z_name(k), z_floors[k], end, mouth_scale=1.0
            )
            if side_els and front_active:
                els = _parallel_group(
                    f"chamber {k + 1}'s air inlets beside the front's path",
                    [els, side_els],
                )
            elif side_els:
                els = list(side_els)
            elif not front_active:
                detail = f" ({'; '.join(side_errs)})" if side_errs else ""
                raise HeatNotModelledError(
                    f"{spec.id}: chamber {k + 1} has no sized side air inlets with fire mouth "
                    f"shut{detail}"
                )

        if n_ch == 1 and climb_slope > 0.0 and (front_active or (stage is not None and k >= stage)):
            els.append(dr.column(f"{z_name(k)}, climb", z_name(k), seg_rise))
        elif n_ch > 1 and k < n_ch - 1 and (front_active or (stage is not None and k >= stage)):
            nxt = chambers[k + 1]
            bw = None if stacked else _find_between_wall(spec, ch_k.name, nxt.name)
            fl_info = _inter_chamber_flue_info(spec, ch_k, nxt, bw, end)
            if fl_info is not None:
                f_cnt, fw, fh, fa, _, z_foot = fl_info
                if stacked:
                    t_floor, app_area = _floor_plan_area_and_thickness(spec, ch_k, nxt, end)
                    z_flue_bot = (
                        z_foot if z_foot is not None else (z_floors[k + 1] - (t_floor or 0.0))
                    )
                    els.append(
                        dr.column(f"{z_name(k)} to flues", z_name(k), z_flue_bot - z_floors[k])
                    )
                    if (
                        t_floor is not None
                        and t_floor > 0.0
                        and app_area is not None
                        and app_area > 0.0
                    ):
                        jet, rub = dr.gaps(
                            f"flues {k + 1}-{k + 2}", z_name(k), f_cnt, fw, fh, t_floor, app_area
                        )
                        els.extend([jet, rub])
                    else:
                        els.append(dr.entrance(f"flues {k + 1}-{k + 2} in", z_name(k), fa, f_cnt))
                        els.append(dr.outlet(f"flues {k + 1}-{k + 2} out", z_name(k), fa, f_cnt))
                    els.append(
                        dr.column(
                            f"flues {k + 1}-{k + 2} rise",
                            z_name(k),
                            z_floors[k + 1] - z_flue_bot,
                        )
                    )
                else:
                    z_flue = (
                        (z_foot + 0.5 * fh) if z_foot is not None else (z_floors[k + 1] + 0.5 * fh)
                    )
                    els.append(dr.column(f"{z_name(k)} to flues", z_name(k), z_flue - z_floors[k]))
                    if bw is not None and ch_k.width is not None and ch_k.z_top is not None:
                        t_wall = _between_thickness(spec, ch_k, nxt, bw, end)
                        app_w = _band_val(ch_k.width, f"{spec.id}.{ch_k.name}.width", end)
                        app_h = (
                            _band_val(ch_k.z_top, f"{spec.id}.{ch_k.name}.z_top", end) - z_floors[k]
                        )
                        jet, rub = dr.gaps(
                            f"flues {k + 1}-{k + 2}",
                            z_name(k),
                            f_cnt,
                            fw,
                            fh,
                            t_wall,
                            app_w * app_h,
                        )
                        els.extend([jet, rub])
                    else:
                        els.append(dr.entrance(f"flues {k + 1}-{k + 2} in", z_name(k), fa, f_cnt))
                        els.append(dr.outlet(f"flues {k + 1}-{k + 2} out", z_name(k), fa, f_cnt))
                    els.append(
                        dr.column(
                            f"{z_name(k + 1)} from flues", z_name(k + 1), z_floors[k + 1] - z_flue
                        )
                    )
            else:
                els.append(dr.column(f"{z_name(k)} step", z_name(k), z_floors[k + 1] - z_floors[k]))
                left_out.append(f"flues between {ch_k.name} and {nxt.name}")

    # Exits and chimney
    last = n_nodes - 1
    last_ch = chambers[-1]
    last_zone = z_name(last)
    last_z = z_floors[last] + (seg_rise if n_ch == 1 and climb_slope > 0.0 else 0.0)
    last_rf_names = {rf.name for rf in spec.roofs_over(last_ch.name)}

    exit_roles = {"exit-flue", "flue"}
    last_exits = [
        op
        for op in spec.openings
        if (op.role in exit_roles or bool(set(op.also) & exit_roles))
        and (
            op.host == last_ch.name
            or op.host in last_rf_names
            or last_ch.name in op.joins
            or (op.host is not None and op.host.startswith("wall-") and last_ch.name in op.joins)
        )
    ]

    if spec.chimneys:
        cm = spec.chimneys[0]
        z_base, z_top, cw, cd, ca, rnd, c_cnt, cm_left_out = _chimney_dims(spec, cm, last_z, end)
        if cm_left_out is not None:
            left_out.append(cm_left_out)
        alias_pairs.append(("stack", last_zone))
        if last_exits:
            exit_branches: list[list[dr.Element]] = []
            exit_errs: list[str] = []
            for op in last_exits:
                try:
                    e_cnt, ew, eh, ea, ernd = _opening_dims(spec, op, end)
                except HeatNotModelledError as exc:
                    exit_errs.append(str(exc))
                    continue
                z_ex = (
                    _band_val(op.z_foot, f"{spec.id}.{op.name}.z_foot", end) + 0.5 * eh
                    if op.z_foot is not None
                    else last_z + 0.5 * eh
                )
                b_els: list[dr.Element] = [
                    dr.column(f"{last_zone} to {op.name}", last_zone, z_ex - last_z),
                    dr.entrance(f"{op.name} entrance", last_zone, ea, e_cnt),
                ]
                t_ex = _known_face_thickness(spec, last_ch, op.face, end)
                if t_ex is not None and t_ex > 0.0:
                    b_els.append(
                        dr.duct(f"{op.name} passage", last_zone, ew, eh, t_ex, e_cnt, rnd=ernd)
                    )
                b_els.append(
                    dr.expansion(f"{op.name} into stack", "stack", ea, ca * c_cnt / e_cnt, e_cnt)
                )
                b_els.append(dr.column("to stack base", "stack", z_base - z_ex))
                exit_branches.append(b_els)
            if not exit_branches:
                raise HeatNotModelledError(
                    f"{spec.id}: exit flue geometry missing ({'; '.join(exit_errs)})"
                )
            els.extend(_parallel_group("exit flues", exit_branches))
        elif cm.rises_from == last_ch.name:
            els.append(dr.column(f"{last_zone} to {cm.name}", last_zone, z_base - last_z))
            els.append(dr.entrance(f"{cm.name} base", "stack", ca, c_cnt))
        else:
            raise HeatNotModelledError(
                f"{spec.id}: exit flues from {last_ch.name!r} into {cm.name!r} are missing"
            )
        tall = max(z_top - z_base, 0.0)
        els.append(dr.column(cm.name, "stack", tall))
        els.append(dr.duct(cm.name, "stack", cw, cd, tall, c_cnt, rnd=rnd))
        els.append(dr.outlet(f"{cm.name} top", "stack", ca, c_cnt))
    else:
        last_rf_req = _roof_for_chamber(spec, last_ch)
        last_geom = geometry_summary_from_spec(spec, last_ch.name)
        if last_geom.roof_form == "open":
            lid_info = _partial_lid_spec(spec, last_rf_req)
            if lid_info is not None:
                share, _, _ = lid_info
                if share >= 1.0 - 1e-12:
                    raise HeatNotModelledError(
                        f"{spec.id}.{last_rf_req.name}: cover_share=1.0 leaves no open "
                        "exhaust aperture"
                    )
                exhaust_area = last_geom.floor_area * (1.0 - share)
                ex_name = "exhaust port"
            else:
                exhaust_area = last_geom.floor_area
                ex_name = "open top"
            els.append(dr.column(f"{last_zone} to {ex_name}", last_zone, last_geom.height))
            els.append(dr.outlet(ex_name, last_zone, exhaust_area, 1))
        elif "up" in draft_kinds or ("climbing" in draft_kinds and last_exits):
            if not last_exits:
                raise HeatNotModelledError(
                    f"{spec.id}: updraft exit flues for {last_ch.name!r} are missing"
                )
            up_branches: list[list[dr.Element]] = []
            up_errs: list[str] = []
            for op in last_exits:
                try:
                    e_cnt, ew, eh, ea, ernd = _opening_dims(spec, op, end)
                except HeatNotModelledError as exc:
                    up_errs.append(str(exc))
                    continue
                z_ex = (
                    _band_val(op.z_foot, f"{spec.id}.{op.name}.z_foot", end) + 0.5 * eh
                    if op.z_foot is not None
                    else last_z
                    + last_geom.height
                    + (last_geom.roof_rise if op.face == "crown" else 0.0)
                )
                b_up: list[dr.Element] = [
                    dr.column(f"{last_zone} to {op.name}", last_zone, z_ex - last_z),
                    dr.entrance(f"{op.name} entrance", last_zone, ea, e_cnt),
                ]
                t_ex = _known_face_thickness(spec, last_ch, op.face or "roof", end)
                if t_ex is not None and t_ex > 0.0:
                    b_up.append(
                        dr.duct(f"{op.name} passage", last_zone, ew, eh, t_ex, e_cnt, rnd=ernd)
                    )
                b_up.append(dr.outlet(f"{op.name} to room", last_zone, ea, e_cnt))
                up_branches.append(b_up)
            if not up_branches:
                raise HeatNotModelledError(
                    f"{spec.id}: updraft exit flue area/count missing ({'; '.join(up_errs)})"
                )
            els.extend(_parallel_group("updraft exits", up_branches))
        else:
            raise HeatNotModelledError(f"{spec.id}: chimney is missing from KilnSpec")

    merged = tuple(_merge_columns(els))
    step = Step(
        name="Direct draft path",
        value=f"{len(merged)} element(s) across {n_nodes} zone(s)",
        reference="KilnSpec direct builder; Idelchik hydraulic resistance (draft.py)",
        note="; ".join(notes) if notes else None,
    )
    return dr.Path(
        elements=merged,
        t_room=t_room,
        pressure=pressure,
        rough=dr.ROUGH,
        steps=(step,),
        alias=tuple(dict.fromkeys(alias_pairs)),
        left_out=tuple(dict.fromkeys(left_out)),
    )


def _is_bounded_band(band: Band | None, end: BandEnd) -> float | None:
    if band is None:
        return None
    val = band.lo if end == "lo" else (band.hi if end == "hi" else band.point)
    return float(val) if math.isfinite(val) else None


def _temps_dict(path: dr.Path, temps: Mapping[str, float] | Sequence[float]) -> Mapping[str, float]:
    if isinstance(temps, Mapping):
        return temps
    zones = path.zones
    if len(temps) == len(zones):
        return dict(zip(zones, temps, strict=True))
    aliased = dict(path.alias)
    primary = [z for z in zones if z not in aliased]
    if len(temps) == len(primary):
        return dict(zip(primary, temps, strict=True))
    raise HeatNotModelledError(
        f"expected {len(zones)} temperatures for zones {zones}, got {len(temps)}"
    )


def opening_two_way_flows(
    spec: KilnSpec,
    path: dr.Path,
    temps: Mapping[str, float] | Sequence[float],
    prod: gas.Products,
    *,
    fuel: float | None = None,
    cd: float = 0.61,
    z0: float = 0.0,
    end: BandEnd = "point",
) -> tuple[OpeningTwoWayFlow, ...]:
    """Compute buoyancy-driven two-way exchange across sized rectangular openings in ``spec``.

    Combines ``dr.draw``, ``dr.neutral_plane``, and ``dr.two_way_flow`` for every opening on
    ``spec.openings`` with printed rectangular width, height, and bounded sill elevation
    ``z_foot``. Returns ``()`` when ``path`` never crosses ambient pressure (no neutral plane).
    """
    temp_map = _temps_dict(path, temps)
    drawn = dr.draw(path, temp_map, prod, fuel)
    z_neutral = dr.neutral_plane(path, temp_map, drawn.air, prod, fuel, z0=z0)
    if z_neutral is None:
        return ()

    n_ch = len(spec.chambers)
    ch_to_zone = {
        ch.name: (f"chamber {k + 1}" if n_ch > 1 else "chamber")
        for k, ch in enumerate(spec.chambers)
    }
    fallback_temp = next(iter(temp_map.values()))
    rho_room = path.room_density
    results: list[OpeningTwoWayFlow] = []

    for op in spec.openings:
        if op.shape in ("circle", "oval"):
            continue
        w = _is_bounded_band(op.width, end)
        h = _is_bounded_band(op.height, end)
        z_sill = _is_bounded_band(op.z_foot, end)
        if w is None or h is None or z_sill is None or w <= 0.0 or h <= 0.0:
            continue
        if op.count is not None:
            cnt_val = _is_bounded_band(op.count, end)
            if cnt_val is None:
                continue
            cnt = round(cnt_val)
        elif op.members:
            cnt = sum(m.n for m in op.members)
        else:
            cnt = 1
        if cnt <= 0:
            continue

        tgt = _op_chamber_target(spec, op)
        zone_key = ch_to_zone.get(tgt) if tgt is not None else None
        t_gas = next(
            (
                temp_map[k]
                for k in (zone_key, op.host, "chamber", path.zones[0] if path.zones else None)
                if k is not None and k in temp_map
            ),
            fallback_temp,
        )

        rho_gas = prod.props(t_gas)[0] * path.pressure / gas.ATM
        tw = dr.two_way_flow(w, h, z_sill, z_neutral, rho_room, rho_gas, cd=cd)
        results.append(
            OpeningTwoWayFlow(
                name=op.name,
                role=op.role or "opening",
                host=op.host,
                face=op.face,
                count=cnt,
                width=w,
                height=h,
                z_sill=z_sill,
                z_neutral=z_neutral,
                inflow_kg_s=cnt * tw.inflow_kg_s,
                outflow_kg_s=cnt * tw.outflow_kg_s,
                net_inflow_kg_s=cnt * tw.net_inflow_kg_s,
                regime=tw.regime,
                flow=tw,
                steps=tw.steps,
            )
        )
    return tuple(results)


# --- Multi-chamber & sloped-tube ZoneModel builder -----------------------------------------------


def _sail_dome_tris(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    h: float,
    rise: float,
    n_grid: int = 8,
) -> tuple[list[Tri], list[Tri], list[Tri], list[Tri], list[Tri]]:
    """Watertight sail dome triangles + 4 gable fans over a possibly sloped rectangle."""
    lx, ly = x1 - x0, y1 - y0
    hx, hy = 0.5 * lx, 0.5 * ly
    xm, ym = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    r_sph = (hx * hx + hy * hy + rise * rise) / (2.0 * rise)
    zc_off = h + rise - r_sph

    def z_at(x: float, y: float) -> float:
        t = (x - x0) / lx if lx > 0 else 0.0
        zb = z0 + (z1 - z0) * t
        u, v = x - xm, y - ym
        return zb + zc_off + math.sqrt(max(0.0, r_sph * r_sph - u * u - v * v))

    xs = np.linspace(x0, x1, n_grid + 1)
    ys = np.linspace(y0, y1, n_grid + 1)
    roof: list[Tri] = []
    for i in range(n_grid):
        for j in range(n_grid):
            xa, xb = float(xs[i]), float(xs[i + 1])
            ya, yb = float(ys[j]), float(ys[j + 1])
            roof.extend(
                _quad(
                    (xa, ya, z_at(xa, ya)),
                    (xa, yb, z_at(xa, yb)),
                    (xb, yb, z_at(xb, yb)),
                    (xb, ya, z_at(xb, ya)),
                )
            )

    left_g: list[Tri] = []
    right_g: list[Tri] = []
    for i in range(n_grid):
        xa, xb = float(xs[i]), float(xs[i + 1])
        za_b = z0 + (z1 - z0) * (xa - x0) / lx + h
        zb_b = z0 + (z1 - z0) * (xb - x0) / lx + h
        if i == 0:
            left_g.append([(xa, y1, za_b), (xb, y1, zb_b), (xb, y1, z_at(xb, y1))])
            right_g.append([(xa, y0, za_b), (xb, y0, z_at(xb, y0)), (xb, y0, zb_b)])
        elif i == n_grid - 1:
            left_g.append([(xa, y1, za_b), (xb, y1, zb_b), (xa, y1, z_at(xa, y1))])
            right_g.append([(xa, y0, za_b), (xa, y0, z_at(xa, y0)), (xb, y0, zb_b)])
        else:
            left_g.extend(
                _quad(
                    (xa, y1, za_b), (xb, y1, zb_b), (xb, y1, z_at(xb, y1)), (xa, y1, z_at(xa, y1))
                )
            )
            right_g.extend(
                _quad(
                    (xa, y0, za_b), (xa, y0, z_at(xa, y0)), (xb, y0, z_at(xb, y0)), (xb, y0, zb_b)
                )
            )

    front_g: list[Tri] = []
    back_g: list[Tri] = []
    for j in range(n_grid):
        ya, yb = float(ys[j]), float(ys[j + 1])
        if j == 0:
            front_g.append([(x0, ya, z0 + h), (x0, yb, z0 + h), (x0, yb, z_at(x0, yb))])
            back_g.append([(x1, ya, z1 + h), (x1, yb, z_at(x1, yb)), (x1, yb, z1 + h)])
        elif j == n_grid - 1:
            front_g.append([(x0, ya, z0 + h), (x0, yb, z0 + h), (x0, ya, z_at(x0, ya))])
            back_g.append([(x1, ya, z1 + h), (x1, ya, z_at(x1, ya)), (x1, yb, z1 + h)])
        else:
            front_g.extend(
                _quad(
                    (x0, ya, z0 + h),
                    (x0, yb, z0 + h),
                    (x0, yb, z_at(x0, yb)),
                    (x0, ya, z_at(x0, ya)),
                )
            )
            back_g.extend(
                _quad(
                    (x1, ya, z1 + h),
                    (x1, ya, z_at(x1, ya)),
                    (x1, yb, z_at(x1, yb)),
                    (x1, yb, z1 + h),
                )
            )

    return roof, left_g, right_g, front_g, back_g


def _carved_wall_quads(
    x: float,
    hy: float,
    z_bot: float,
    z_top: float,
    holes: Sequence[tuple[float, float, float, float]],
    inward_sign: float,
) -> list[Tri]:
    """Build planar end wall at ``x`` with rectangular flue holes ``(y_lo, y_hi, z_lo, z_hi)``."""

    def oriented_rect(ya: float, yb: float, za: float, zb: float) -> list[Tri]:
        if inward_sign > 0:  # +x normal (front wall)
            return _quad((x, ya, za), (x, yb, za), (x, yb, zb), (x, ya, zb))
        return _quad((x, ya, za), (x, ya, zb), (x, yb, zb), (x, yb, za))

    if not holes:
        return oriented_rect(-hy, hy, z_bot, z_top)

    tris: list[Tri] = []
    zf_lo = holes[0][2]
    zf_hi = holes[0][3]
    if zf_lo > z_bot + 1e-9:
        tris.extend(oriented_rect(-hy, hy, z_bot, zf_lo))
    if z_top > zf_hi + 1e-9:
        tris.extend(oriented_rect(-hy, hy, zf_hi, z_top))
    y_cur = -hy
    for y_lo, y_hi, _, _ in holes:
        if y_lo > y_cur + 1e-9:
            tris.extend(oriented_rect(y_cur, y_lo, zf_lo, zf_hi))
        y_cur = y_hi
    if hy > y_cur + 1e-9:
        tris.extend(oriented_rect(y_cur, hy, zf_lo, zf_hi))
    return tris


def _flue_tunnel_tris(
    x0: float, x1: float, holes: Sequence[tuple[float, float, float, float]]
) -> list[Tri]:
    """Inward-wound tunnel walls for rectangular flues running from ``x0`` to ``x1``."""
    tris: list[Tri] = []
    for y0, y1, z0, z1 in holes:
        tris.extend(_quad((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)))  # bottom (+z)
        tris.extend(_quad((x0, y0, z1), (x0, y1, z1), (x1, y1, z1), (x1, y0, z1)))  # top (-z)
        tris.extend(_quad((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)))  # left (-y)
        tris.extend(_quad((x0, y0, z0), (x0, y0, z1), (x1, y0, z1), (x1, y0, z0)))  # right (+y)
    return tris


def _resolve_load_bounds(
    spec: KilnSpec,
    load: Load,
    label: str,
    x_lo: float,
    x_hi: float,
    hy: float,
    z_floor_at_x: Any,
    z_top_at_x: Any,
    allow_local_shift: bool,
) -> tuple[Point3, Point3]:
    lo = tuple(float(v) for v in load.lo)
    hi = tuple(float(v) for v in load.hi)
    if len(lo) != 3 or len(hi) != 3 or any(hi[i] <= lo[i] for i in range(3)):
        raise HeatNotModelledError(f"{spec.id}: load envelope for {label} must satisfy hi > lo")

    def fits(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
        z_f = max(z_floor_at_x(a[0]), z_floor_at_x(b[0]))
        z_t = min(z_top_at_x(a[0]), z_top_at_x(b[0]))
        return (
            a[0] >= x_lo - 1e-9
            and b[0] <= x_hi + 1e-9
            and a[1] >= -hy - 1e-9
            and b[1] <= hy + 1e-9
            and a[2] >= z_f - 1e-9
            and b[2] <= z_t + 1e-9
        )

    if fits(lo, hi):
        return (lo[0], lo[1], lo[2]), (hi[0], hi[1], hi[2])

    if allow_local_shift:
        xm = 0.5 * (x_lo + x_hi)
        zf0 = z_floor_at_x(x_lo)
        shifted_lo = (lo[0] + xm, lo[1], lo[2] + zf0)
        shifted_hi = (hi[0] + xm, hi[1], hi[2] + zf0)
        if fits(shifted_lo, shifted_hi):
            return shifted_lo, shifted_hi

    raise HeatNotModelledError(f"{spec.id}: load envelope {lo}..{hi} lies outside {label}")


def _box_chamber_tris(
    x0: float,
    x1: float,
    hy: float,
    z0: float,
    z1: float,
    geom: ChamberGeometry,
    front_holes: Sequence[tuple[float, float, float, float]] = (),
    back_holes: Sequence[tuple[float, float, float, float]] = (),
    *,
    include_front: bool = True,
    include_back: bool = True,
    cover_share: float | None = None,
) -> dict[str, list[Tri]]:
    """Build watertight face triangle lists for one box/vault/dome/open chamber or segment."""
    h = geom.height
    floor = _quad((x0, -hy, z0), (x1, -hy, z1), (x1, hy, z1), (x0, hy, z0))
    left = _quad((x0, hy, z0), (x1, hy, z1), (x1, hy, z1 + h), (x0, hy, z0 + h))
    right = _quad((x0, -hy, z0), (x0, -hy, z0 + h), (x1, -hy, z1 + h), (x1, -hy, z1))
    front = _carved_wall_quads(x0, hy, z0, z0 + h, front_holes, +1.0) if include_front else []
    back = _carved_wall_quads(x1, hy, z1, z1 + h, back_holes, -1.0) if include_back else []

    out: dict[str, list[Tri]] = {"floor": floor, "left": left, "right": right}
    if include_front:
        out["front"] = front
    if include_back:
        out["back"] = back

    lx = x1 - x0
    if geom.roof_form == "open" and cover_share is not None:
        if cover_share >= 1.0 - 1e-12:
            out["shard cover"] = _quad(
                (x0, -hy, z0 + h), (x0, hy, z0 + h), (x1, hy, z1 + h), (x1, -hy, z1 + h)
            )
        else:
            xs = x0 + cover_share * lx
            zs = z0 + cover_share * (z1 - z0)
            out["shard cover"] = _quad(
                (x0, -hy, z0 + h), (x0, hy, z0 + h), (xs, hy, zs + h), (xs, -hy, zs + h)
            )
            out["exhaust port"] = _quad(
                (xs, -hy, zs + h), (xs, hy, zs + h), (x1, hy, z1 + h), (x1, -hy, z1 + h)
            )
        return out

    roof: list[Tri] = []
    if geom.roof_form == "dome" and geom.roof_rise > 0.0:
        roof, lg, rg, fg, bg = _sail_dome_tris(x0, x1, -hy, hy, z0, z1, h, geom.roof_rise)
        left.extend(lg)
        right.extend(rg)
        if include_front:
            front.extend(fg)
        if include_back:
            back.extend(bg)
    elif geom.roof_form == "vault" and geom.roof_rise > 0.0:
        if geom.roof_spans == "along":
            arc = _arch_profile(lx, h, geom.roof_rise, profile=geom.roof_profile)
            xm = 0.5 * (x0 + x1)
            zm = 0.5 * (z0 + z1) + h
            for (u0, dz0), (u1, dz1) in itertools.pairwise(arc):
                xa, xb = xm + u0, xm + u1
                za_b = z0 + (z1 - z0) * ((xa - x0) / lx)
                zb_b = z0 + (z1 - z0) * ((xb - x0) / lx)
                roof.extend(
                    _quad(
                        (xa, -hy, za_b + dz0),
                        (xa, hy, za_b + dz0),
                        (xb, hy, zb_b + dz1),
                        (xb, -hy, zb_b + dz1),
                    )
                )
                if dz0 > h + 1e-12 or dz1 > h + 1e-12:
                    left.append([(xm, hy, zm), (xb, hy, zb_b + dz1), (xa, hy, za_b + dz0)])
                    right.append([(xm, -hy, zm), (xa, -hy, za_b + dz0), (xb, -hy, zb_b + dz1)])
        else:
            arc = _arch_profile(2.0 * hy, h, geom.roof_rise, profile=geom.roof_profile)
            for (y0, dz0), (y1, dz1) in itertools.pairwise(arc):
                roof.extend(
                    _quad(
                        (x0, y0, z0 + dz0),
                        (x0, y1, z0 + dz1),
                        (x1, y1, z1 + dz1),
                        (x1, y0, z1 + dz0),
                    )
                )
                if dz0 > h + 1e-12 or dz1 > h + 1e-12:
                    if include_front:
                        front.append([(x0, 0.0, z0 + h), (x0, y1, z0 + dz1), (x0, y0, z0 + dz0)])
                    if include_back:
                        back.append([(x1, 0.0, z1 + h), (x1, y0, z1 + dz0), (x1, y1, z1 + dz1)])
    else:
        roof.extend(_quad((x0, -hy, z0 + h), (x0, hy, z0 + h), (x1, hy, z1 + h), (x1, -hy, z1 + h)))

    roof_key = "open top" if geom.roof_form == "open" else "roof"
    out[roof_key] = roof
    return out


def series_model_from_spec(
    spec: KilnSpec,
    loads: Sequence[Load | Any],
    *,
    segments: int = 3,
    air_ratio: float = 1.1,
    wood: Wood | gas.Fuel | None = None,
    wsgg: Literal["bordbar2014", "dorigon2013", "transparent"] = "bordbar2014",
    n_rays: int = 5_000,
    seed: int = 20261110,
    ground_soil: Soil = DRY,
    emissivity: Emissivity = "nominal",
    wire: tuple[float, float, int] | None = None,
    phases: int = 1,
    earth_duration: float | None = None,
) -> ZoneModel:
    """Build a multi-zone ``v2/heat/zone.ZoneModel`` from ``KilnSpec`` for multi-chamber rows
    or sloped/segmented single tubes (matching ``v2/heat/series.py``)."""
    if not spec.chambers:
        raise HeatNotModelledError(f"{spec.id}: spec defines no chambers")
    n_ch = len(spec.chambers)
    if n_ch == 1:
        if segments < 1:
            raise HeatNotModelledError(f"{spec.id}: segments must be >= 1, got {segments}")
        if segments == 1:
            if len(loads) != 1:
                raise HeatNotModelledError(f"{spec.id}: expected 1 load, got {len(loads)}")
            return heat_model_from_spec(
                spec,
                loads[0],
                air_ratio=air_ratio,
                wood=wood,
                wsgg=wsgg,
                n_rays=n_rays,
                seed=seed,
                ground_soil=ground_soil,
                emissivity=emissivity,
                wire=wire,
                phases=phases,
                earth_duration=earth_duration,
            )

    n_zones = segments if n_ch == 1 else n_ch
    if len(loads) != n_zones:
        raise HeatNotModelledError(
            f"{spec.id}: expected {n_zones} loads (one per zone), got {len(loads)}"
        )

    fuel = fuel_from_spec(spec, wood)
    t_room = ambient_from_spec(spec)
    electric = fuel is gas.ELECTRIC
    prod = gas.still_air(t_room) if electric else gas.products(fuel, air_ratio, t_room)
    if electric:
        wsgg = "transparent"
    grey, pwc, _ = _grey(prod, wsgg)
    ks = gasrad.grey_ks(grey, pwc)

    under_firebox = any(fb.lies == "under" or "under" in (fb.role or "") for fb in spec.fireboxes)
    across = spec.firing is not None and "cross" in spec.firing.draft_kinds
    climb_slope = _point(spec.climb, f"{spec.id}.climb") if spec.climb is not None else 0.0

    ray_zones: list[rays.Zone] = []
    regions: list[rays.Region] = []
    gas_names = tuple(f"chamber {k + 1}" for k in range(n_zones))
    zone_bounds: list[tuple[float, float, float, float, float, float]] = []
    zone_geoms: list[tuple[ChamberSpec, RoofSpec, ChamberGeometry, float, float]] = []

    between_walls: list[WallSpec | None] = []
    between_holes: list[list[tuple[float, float, float, float]]] = []
    between_cuts: list[float] = []

    if n_ch == 1:
        ch0 = spec.chambers[0]
        rf0 = _roof_for_chamber(spec, ch0)
        geom0 = geometry_summary_from_spec(spec, ch0.name)
        if geom0.plan != "rectangle":
            raise HeatNotModelledError(
                f"{spec.id}.{ch0.name}: segmented tube requires rectangular plan, "
                f"got {geom0.plan!r}"
            )
        lid0 = _partial_lid_spec(spec, rf0)
        cov0 = lid0[0] if lid0 is not None else None
        hx, hy = geom0.length / 2.0, geom0.width / 2.0
        cuts = [-hx + geom0.length * k / n_zones for k in range(n_zones + 1)]
        seg_len = geom0.length / n_zones
        seg_geom = ChamberGeometry(
            chamber_name=geom0.chamber_name,
            plan=geom0.plan,
            length=seg_len,
            width=geom0.width,
            diameter=None,
            sides=None,
            height=geom0.height,
            roof_form=geom0.roof_form,
            roof_rise=geom0.roof_rise,
            roof_spans=geom0.roof_spans,
            floor_area=seg_len * geom0.width,
            volume=geom0.volume / n_zones,
            on_ground=geom0.on_ground,
            shell_emissivity=geom0.shell_emissivity,
            ambient_k=geom0.ambient_k,
            elevation_m=geom0.elevation_m,
            roof_profile=geom0.roof_profile,
        )
        for k in range(n_zones):
            x0, x1 = cuts[k], cuts[k + 1]
            # Segment along straight tube frame for exact radiation view factors;
            # climb slope is honoured on draft column and floor metadata.
            box_geom = replace(
                seg_geom,
                roof_rise=0.0 if geom0.roof_spans == "along" else geom0.roof_rise,
            )
            tris_map = _box_chamber_tris(
                x0,
                x1,
                hy,
                0.0,
                0.0,
                box_geom,
                include_front=(k == 0),
                include_back=(k == n_zones - 1),
                cover_share=cov0,
            )
            if geom0.roof_form == "vault" and geom0.roof_rise > 0.0 and geom0.roof_spans == "along":
                full_arc = _arch_profile(
                    geom0.length,
                    geom0.height,
                    geom0.roof_rise,
                    n_seg=24 * n_zones,
                    profile=geom0.roof_profile,
                )
                sub_arc = full_arc[k * 24 : (k + 1) * 24 + 1]
                roof_tris: list[Tri] = []
                for (xa, za), (xb, zb) in itertools.pairwise(sub_arc):
                    roof_tris.extend(
                        _quad((xa, -hy, za), (xa, hy, za), (xb, hy, zb), (xb, -hy, zb))
                    )
                    if za > geom0.height + 1e-12 or zb > geom0.height + 1e-12:
                        tris_map["left"].extend(
                            _quad(
                                (xa, hy, geom0.height),
                                (xb, hy, geom0.height),
                                (xb, hy, zb),
                                (xa, hy, za),
                            )
                        )
                        tris_map["right"].extend(
                            _quad(
                                (xa, -hy, geom0.height),
                                (xa, -hy, za),
                                (xb, -hy, zb),
                                (xb, -hy, geom0.height),
                            )
                        )
                tris_map["roof"] = roof_tris
            for base_face, tris in tris_map.items():
                clean = _nondegenerate_tris(tris)
                if clean:
                    ray_zones.append(
                        rays.Zone(f"{base_face} {k + 1}", np.asarray(clean, dtype=np.float64))
                    )
            rx0 = -BIG_REGION if k == 0 else x0
            rx1 = BIG_REGION if k == n_zones - 1 else x1
            regions.append(
                rays.Region(k, (rx0, -BIG_REGION, -BIG_REGION), (rx1, BIG_REGION, BIG_REGION))
            )
            zone_bounds.append((x0, x1, hy, 0.0, 0.0, seg_geom.volume))
            zone_geoms.append((ch0, rf0, seg_geom, 0.0, 0.0))
    else:
        for ch in spec.chambers:
            if ch.within:
                raise HeatNotModelledError(
                    f"{spec.id}.{ch.name}: nested chamber within {ch.within} is not a series row"
                )
        for ch in spec.chambers:
            geom = geometry_summary_from_spec(spec, ch.name)
            if geom.plan != "rectangle":
                raise HeatNotModelledError(
                    f"{spec.id}.{ch.name}: multi-chamber series requires rectangular chambers, "
                    f"got {geom.plan!r}"
                )
        x_lo, x_hi, _ = _chamber_x_positions(spec, "point")
        z_lo: list[float] = []
        z_hi: list[float] = []
        geoms: list[ChamberGeometry] = []
        roofs_list: list[RoofSpec] = []
        for k, ch in enumerate(spec.chambers):
            geom = geometry_summary_from_spec(spec, ch.name)
            rf = _roof_for_chamber(spec, ch)
            geoms.append(geom)
            roofs_list.append(rf)
            zf0 = _chamber_floor_z(spec, k, x_lo[k], x_lo[0], climb_slope, "point")
            z_lo.append(zf0)
            if (
                ch.floor_stretches
                and ch.floor_stretches[0].z is not None
                and ch.floor_stretches[0].z_end is not None
            ):
                zf_start = _point(ch.floor_stretches[0].z, f"{spec.id}.{ch.name}.floor.z")
                zf_end = _point(ch.floor_stretches[0].z_end, f"{spec.id}.{ch.name}.floor.z_end")
                zf1 = zf0 + (zf_end - zf_start)
            elif ch.floor_surface == "sloped" and climb_slope > 0.0:
                zf1 = zf0 + geom.length * climb_slope
            else:
                zf1 = zf0
            z_hi.append(zf1)

        for k in range(n_ch - 1):
            ch_a, ch_b = spec.chambers[k], spec.chambers[k + 1]
            bw = _find_between_wall(spec, ch_a.name, ch_b.name)
            between_walls.append(bw)
            between_cuts.append(0.5 * (x_hi[k] + x_lo[k + 1]))
            fl_info = _inter_chamber_flue_info(spec, ch_a, ch_b, bw, "point")
            holes: list[tuple[float, float, float, float]] = []
            if fl_info is not None:
                cnt, fw, fh, _, _, z_foot = fl_info
                w_min = min(geoms[k].width, geoms[k + 1].width)
                pitch = w_min / cnt
                if fw > pitch - 1e-6:
                    raise HeatNotModelledError(
                        f"{spec.id}: {cnt} flues of width {fw:.3f} m exceed shared width "
                        f"{w_min:.3f} m"
                    )
                z_shared_lo = max(z_hi[k], z_lo[k + 1])
                z_shared_hi = min(z_hi[k] + geoms[k].height, z_lo[k + 1] + geoms[k + 1].height)
                if z_shared_hi - z_shared_lo < fh - 1e-9:
                    raise HeatNotModelledError(
                        f"{spec.id}: insufficient flue room ({z_shared_hi - z_shared_lo:.3f} m) "
                        f"between {ch_a.name!r} and {ch_b.name!r}"
                    )
                zf_lo = (
                    max(z_shared_lo, min(z_foot, z_shared_hi - fh))
                    if z_foot is not None
                    else z_shared_lo
                )
                zf_hi = zf_lo + fh
                for j in range(cnt):
                    ym = -0.5 * w_min + (j + 0.5) * pitch
                    holes.append((ym - 0.5 * fw, ym + 0.5 * fw, zf_lo, zf_hi))
            between_holes.append(holes)

        for k, (ch, rf, geom) in enumerate(zip(spec.chambers, roofs_list, geoms, strict=True)):
            hy = 0.5 * geom.width
            f_holes = between_holes[k - 1] if k > 0 else ()
            b_holes = between_holes[k] if k < n_ch - 1 else ()
            lid_k = _partial_lid_spec(spec, rf)
            cov_k = lid_k[0] if lid_k is not None else None
            tris_map = _box_chamber_tris(
                x_lo[k],
                x_hi[k],
                hy,
                z_lo[k],
                z_hi[k],
                geom,
                front_holes=f_holes,
                back_holes=b_holes,
                cover_share=cov_k,
            )
            for base_face, tris in tris_map.items():
                clean = _nondegenerate_tris(tris)
                if clean:
                    ray_zones.append(
                        rays.Zone(f"{base_face} {k + 1}", np.asarray(clean, dtype=np.float64))
                    )
            if k > 0 and between_holes[k - 1]:
                t_in = _flue_tunnel_tris(between_cuts[k - 1], x_lo[k], between_holes[k - 1])
                ray_zones.append(rays.Zone(f"flues {k + 1} in", np.asarray(t_in, dtype=np.float64)))
            if k < n_ch - 1 and between_holes[k]:
                t_out = _flue_tunnel_tris(x_hi[k], between_cuts[k], between_holes[k])
                ray_zones.append(rays.Zone(f"flues {k + 1}", np.asarray(t_out, dtype=np.float64)))
            rx0 = -BIG_REGION if k == 0 else between_cuts[k - 1]
            rx1 = BIG_REGION if k == n_ch - 1 else between_cuts[k]
            regions.append(
                rays.Region(k, (rx0, -BIG_REGION, -BIG_REGION), (rx1, BIG_REGION, BIG_REGION))
            )
            zone_bounds.append((x_lo[k], x_hi[k], hy, z_lo[k], z_hi[k], geom.volume))
            zone_geoms.append((ch, rf, geom, z_lo[k], z_hi[k]))

    # Resolve and validate loads
    settings: list[Setting] = []
    setting_boxes: list[rays.Zone] = []
    settings_vol = 0.0
    for k, load in enumerate(loads):
        x0, x1, hy, z0, z1, _ = zone_bounds[k]
        ch, _, geom, _, _ = zone_geoms[k]

        def z_fl(
            x: float, x0_: float = x0, x1_: float = x1, z0_: float = z0, z1_: float = z1
        ) -> float:
            t = (x - x0_) / (x1_ - x0_) if x1_ > x0_ else 0.0
            return z0_ + (z1_ - z0_) * t

        def z_tp(
            x: float,
            x0_: float = x0,
            x1_: float = x1,
            z0_: float = z0,
            z1_: float = z1,
            h_: float = geom.height + geom.roof_rise,
        ) -> float:
            t = (x - x0_) / (x1_ - x0_) if x1_ > x0_ else 0.0
            return z0_ + (z1_ - z0_) * t + h_

        s_lo, s_hi = _resolve_load_bounds(
            spec,
            load,
            gas_names[k],
            x0,
            x1,
            hy,
            z_fl,
            z_tp,
            allow_local_shift=(n_ch > 1),
        )
        s_name = f"setting {k + 1}"
        gap = float(getattr(load, "gap", src.SETTING_GAP[1]))
        settings.append(
            Setting(
                float(load.mass),
                float(load.emissivity),
                s_lo,
                s_hi,
                fired_clay(),
                str(load.reference),
                s_name,
                k,
                gap,
            )
        )
        setting_boxes.append(rays.box_zone(s_name, s_lo, s_hi))
        settings_vol += rays.box_volume(s_lo, s_hi)

    total_vol = max(sum(b[5] for b in zone_bounds) - settings_vol, 1e-6)
    traced = rays.trace(
        [*ray_zones, *setting_boxes],
        (),
        rays=n_rays,
        seed=seed,
        volume=total_vol,
        regions=regions,
        gas=gas_names,
        ks=ks,
    )
    exchange = gasrad.exchange_zones(traced, grey, pwc)
    area_map = {n: float(a) for n, a in zip(traced.names, traced.areas, strict=True)}

    faces: list[Face] = []
    openings: list[Opening] = []
    extra_steps: list[Step] = []

    for k in range(n_zones):
        ch, rf, geom, _, _ = zone_geoms[k]
        tag = f" {k + 1}"
        for base_face in (
            "floor",
            "left",
            "right",
            "roof",
            "open top",
            "shard cover",
            "exhaust port",
        ):
            surf_name = f"{base_face}{tag}"
            if surf_name not in area_map:
                continue
            _append_lid_or_wall(
                spec,
                ch,
                rf,
                geom,
                base_face,
                surf_name,
                f"exhaust port{tag}",
                area_map,
                zone_idx=k,
                t_room=t_room,
                ground_soil=ground_soil,
                emissivity=emissivity,
                under_firebox=under_firebox,
                allow_ground=False,
                earth_duration=earth_duration,
                faces=faces,
                openings=openings,
                extra_steps=extra_steps,
            )
        if k == 0 and "front 1" in area_map:
            _append_lid_or_wall(
                spec,
                ch,
                rf,
                geom,
                "front",
                "front 1",
                "exhaust port 1",
                area_map,
                zone_idx=0,
                t_room=t_room,
                ground_soil=ground_soil,
                emissivity=emissivity,
                under_firebox=under_firebox,
                allow_ground=False,
                earth_duration=earth_duration,
                faces=faces,
                openings=openings,
                extra_steps=extra_steps,
            )
        if k == n_zones - 1 and f"back {n_zones}" in area_map:
            _append_lid_or_wall(
                spec,
                ch,
                rf,
                geom,
                "back",
                f"back {n_zones}",
                f"exhaust port {n_zones}",
                area_map,
                zone_idx=k,
                t_room=t_room,
                ground_soil=ground_soil,
                emissivity=emissivity,
                under_firebox=under_firebox,
                allow_ground=False,
                earth_duration=earth_duration,
                faces=faces,
                openings=openings,
                extra_steps=extra_steps,
            )

    # Shared inter-chamber walls and flue-hole walls
    for k in range(n_ch - 1):
        bw = between_walls[k]
        if bw is None:
            raise HeatNotModelledError(
                f"{spec.id}: no WallSpec separating {spec.chambers[k].name!r} and "
                f"{spec.chambers[k + 1].name!r}"
            )
        bw_layers = wall_layers_from_spec(bw.lining, spec=spec)
        t_wall = sum(x.thickness for x in bw_layers)
        back_name = f"back {k + 1}"
        front_name = f"front {k + 2}"
        bw_cell = CellWall(
            back_name,
            bw_layers,
            linear_area(area_map[back_name], area_map[front_name], t_wall),
            Outside("adiabatic", None, t_room),
        )
        faces.append(
            Face(
                back_name,
                bw_cell,
                _emissivity_line(bw_layers[0].name, emissivity),
                k,
                back=front_name,
                back_zone=k + 1,
                back_emissivity=_emissivity_line(bw_layers[-1].name, emissivity),
            )
        )
        for fl_name, fl_zone in ((f"flues {k + 1}", k), (f"flues {k + 2} in", k + 1)):
            if fl_name in area_map:
                a_fl = area_map[fl_name]
                fl_cell = CellWall(
                    fl_name,
                    bw_layers,
                    linear_area(a_fl, a_fl, t_wall),
                    Outside("adiabatic", None, t_room),
                )
                faces.append(
                    Face(fl_name, fl_cell, _emissivity_line(bw_layers[0].name, emissivity), fl_zone)
                )

    gases: list[Gas] = []
    for k in range(n_zones):
        _, _, geom, _, _ = zone_geoms[k]
        st = settings[k]
        if across:
            section = geom.volume / geom.length
            tall = geom.height if geom.height > 0 else section / geom.width
            flow = Flow(
                section,
                st.hi[0] - st.lo[0],
                _hydraulic(geom.width, section / geom.width),
                tall,
            )
        else:
            tall = geom.height if geom.height > 0 else geom.volume / (geom.width * geom.length)
            flow = Flow(
                geom.width * geom.length,
                st.hi[2] - st.lo[2],
                _hydraulic(geom.width, geom.length),
                tall,
            )
        gases.append(Gas(gas_names[k], flow))

    draft_path: dr.Path | None = None
    draft_table: dr.Table | None = None
    try:
        draft_path = draft_path_from_spec(spec, segments=(n_zones if n_ch == 1 else 1))
        draft_table = dr.table(draft_path, prod, fuel=rated_fuel_from_spec(spec, fuel))
        extra_steps.extend(draft_table.steps)
    except HeatNotModelledError as exc:
        extra_steps.append(Step(name="Draft path omitted", value=str(exc)))

    elements = (
        elements_from_spec(
            spec, spec.chambers[0].name, faces=faces, areas=area_map, wire=wire, phases=phases
        )
        if electric
        else None
    )
    steps = (
        *prod.steps,
        *traced.steps,
        *extra_steps,
        Step(name="Convection inside", value=CONVECTION, note=CONVECTION_NOTE),
    )
    return ZoneModel(
        products=prod,
        exchange=exchange,
        names=traced.names,
        faces=tuple(faces),
        settings=tuple(settings),
        openings=tuple(openings),
        gas=tuple(gases),
        t_room=t_room,
        draft=draft_table,
        steps=steps,
        path=draft_path,
        path_zones=tuple((gas_names[k], k) for k in range(n_zones)),
        elements=elements,
    )
