"""Structured form builder round-tripper for ADR 0018 (``schema: 2``) kilns.

Provides :class:`BuilderWallLayer`, :class:`BuilderDraft`, :func:`draft_from_spec`, and
:func:`yaml_from_draft` covering all six kiln presets (``sprung_arch``, ``catenary``,
``box_electric``, ``round_electric``, ``dome``, ``car_kiln``) and every geometry/fuel
variant in ``examples/design2/``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Literal

from kilndesigner.design2.writer import dump as dump_design_yaml
from kilndesigner.library import materials
from kilndesigner.v2.castables import studio_recipes
from kilndesigner.v2.geometry import GeometryPreview, geometry_preview_from_spec
from kilndesigner.v2.spec import (
    Band,
    ChamberSpec,
    KilnSpec,
    LiningSpec,
    RoofSpec,
)

_GAS_FUEL_KINDS = frozenset({"propane", "natural-gas", "natural_gas", "methane", "lp", "butane"})

_VALID_ROOF_PROFILES = frozenset(
    {
        "circular-segment",
        "semicircle",
        "catenary",
        "pointed",
        "stilted",
        "round-head-on-legs",
        "two-arc",
        "sail-dome",
        "dome-on-level-walls",
        "dome-on-round-plan",
        "flat",
        "teardrop",
        "ogive",
        "points",
    }
)
_VALID_DRAFT_KINDS = frozenset(
    {"cross", "down", "up", "climbing", "tunnel", "multi-directional", "muffle", "none"}
)
_DRAFT_ALIAS = {
    "downdraft": "down",
    "updraft": "up",
    "crossdraft": "cross",
}
_VALID_ATMOSPHERES = frozenset({"oxidation", "reduction", "neutral", "varied"})
_VALID_FUEL_KINDS = frozenset(
    {"wood", "coal", "oil", "propane", "butane", "lp", "natural-gas", "charcoal", "sawdust"}
)
_VALID_BURNER_TYPES = frozenset({"atmospheric", "venturi", "forced", "power"})
_VALID_RESTRAINTS = frozenset(
    {
        "earth",
        "hillside",
        "buttresses",
        "battered-walls",
        "mortared-masonry",
        "iron-bands",
        "bracing",
        "steel-frame",
        "tie-rods",
        "building-frame",
        "wedges",
        "end-wall",
        "not-shown",
    }
)
_VALID_SHELL_FINISHES = frozenset(
    {"painted", "oxidised-steel", "rolled-steel-sheet", "bare-brick", "plastered", "earth"}
)
_VALID_LAYER_ROLES = {"face": 0, "ring": 1, "load": 2, "insulation": 3}
_VALID_CONSTRUCTIONS = frozenset(
    {
        "stretchers",
        "headers",
        "rowlocks",
        "soldiers",
        "cast",
        "rammed",
        "folded-fibre",
        "blanket",
        "rolled-tatami",
        "raw-blocks",
        "stone",
        "plaster",
        "earth",
    }
)
_VALID_FACES = frozenset({"front", "back", "left", "right", "floor", "wall"})

_M_PER_IN = 0.0254
_M_PER_FT = 0.3048
_PA_PER_IN_H2O = 249.0889
_BTU_HR_PER_W = 3.412141633
_KG_PER_LB = 0.45359237

PRESET_NAMES: tuple[str, ...] = (
    "sprung_arch",
    "catenary",
    "box_electric",
    "round_electric",
    "dome",
    "car_kiln",
)


@dataclass(frozen=True)
class BuilderMixIngredient:
    """One batched ingredient inside a castable mix on a :class:`BuilderDraft`."""

    ingredient: str
    mass_kg: float
    density_kg_m3: float | None = None
    price_usd_per_kg: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this mix ingredient to a JSON-compatible dictionary."""
        return {
            "ingredient": self.ingredient,
            "mass_kg": self.mass_kg,
            "density_kg_m3": self.density_kg_m3,
            "price_usd_per_kg": self.price_usd_per_kg,
        }


@dataclass(frozen=True)
class BuilderMix:
    """One castable mix recipe carried on a :class:`BuilderDraft`."""

    name: str
    ingredients: tuple[BuilderMixIngredient, ...]
    water_kg: float
    foam_pct: float = 0.0
    measured_fired_density_kg_m3: float | None = None
    measured_shrinkage_pct: float | None = None
    measured_fired_to_c: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this castable mix to a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "ingredients": [ing.to_dict() for ing in self.ingredients],
            "water_kg": self.water_kg,
            "foam_pct": self.foam_pct,
            "measured_fired_density_kg_m3": self.measured_fired_density_kg_m3,
            "measured_shrinkage_pct": self.measured_shrinkage_pct,
            "measured_fired_to_c": self.measured_fired_to_c,
        }


@dataclass(frozen=True)
class BuilderWallLayer:
    """One lining layer in a structured form builder draft (hot face first)."""

    material: str
    thickness_m: float
    role: str | None = None
    library: str | None = None
    mix: str | None = None
    construction: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this layer to a JSON-compatible dictionary."""
        return {
            "material": self.material,
            "thickness_m": self.thickness_m,
            "role": self.role,
            "library": self.library,
            "mix": self.mix,
            "construction": self.construction,
        }


@dataclass(frozen=True)
class BuilderDraft:
    """Structured form-builder representation for a ``schema: 2`` kiln design."""

    id: str
    name: str
    preset: str = "sprung_arch"
    shape: Literal["rectangle", "circle", "polygon", "oval", "outline"] = "rectangle"
    mode: Literal["user", "reference"] = "user"
    units: Literal["us", "metric"] = "metric"
    length_unit: Literal["m", "in", "ft"] | None = None
    notes: str = ""
    follows: str | None = None
    length_m: float | None = 0.9
    width_m: float | None = 0.7
    diameter_m: float | None = None
    sides: int | None = None
    height_m: float | None = 0.9
    roof_form: Literal["vault", "dome", "flat", "open"] = "vault"
    roof_profile: str | None = "circular-segment"
    roof_spans: Literal["across", "along"] | None = "across"
    arch_rise_m: float | None = None
    crown_height_m: float | None = None
    is_car_kiln: bool = False
    wall_layers: tuple[BuilderWallLayer, ...] = ()
    crown_layers: tuple[BuilderWallLayer, ...] = ()
    floor_layers: tuple[BuilderWallLayer, ...] = ()
    mixes: dict[str, BuilderMix] = field(default_factory=dict)
    heating_kind: Literal["gas", "electric", "wood", "oil", "hybrid", "solid", "none"] = "gas"
    fuel_kind: str | None = "propane"
    burner_type: str | None = "venturi"
    burner_model: str | None = None
    burner_count: int | None = None
    burner_rating_w: float | None = None
    burner_pressure_pa: float | None = None
    element_alloy: str | None = None
    element_power_w: float | None = None
    element_voltage_v: float | None = None
    element_current_a: float | None = None
    element_breaker_a: float | None = None
    element_count: int | None = None
    element_faces: tuple[str, ...] = ()
    chimney_height_m: float | None = None
    chimney_width_m: float | None = None
    chimney_depth_m: float | None = None
    chimney_diameter_m: float | None = None
    chimney_shape: Literal["rectangle", "circle"] | None = None
    flue_width_m: float | None = None
    flue_height_m: float | None = None
    flue_area_m2: float | None = None
    draft_kind: str = "down"
    target_cone: str | None = "10"
    target_temp_c: float | None = None
    target_rate_c_per_hr: int = 60
    firing_time_hr: float | None = None
    atmosphere: str | None = "oxidation"
    restraint_by: str | None = None
    shell_finish: str | None = None
    ambient_temp_c: float | None = None
    elevation_m: float | None = None
    door_width_m: float | None = None
    door_height_m: float | None = None
    bag_wall_height_m: float | None = None
    bag_wall_thickness_m: float | None = None
    firebox_width_m: float | None = None
    firebox_length_m: float | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this builder draft to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "preset": self.preset,
            "shape": self.shape,
            "mode": self.mode,
            "units": self.units,
            "length_unit": self.length_unit,
            "notes": self.notes,
            "follows": self.follows,
            "length_m": self.length_m,
            "width_m": self.width_m,
            "diameter_m": self.diameter_m,
            "sides": self.sides,
            "height_m": self.height_m,
            "roof_form": self.roof_form,
            "roof_profile": self.roof_profile,
            "roof_spans": self.roof_spans,
            "arch_rise_m": self.arch_rise_m,
            "crown_height_m": self.crown_height_m,
            "is_car_kiln": self.is_car_kiln,
            "wall_layers": [la.to_dict() for la in self.wall_layers],
            "crown_layers": [la.to_dict() for la in self.crown_layers],
            "floor_layers": [la.to_dict() for la in self.floor_layers],
            "mixes": {k: v.to_dict() for k, v in self.mixes.items()},
            "heating_kind": self.heating_kind,
            "fuel_kind": self.fuel_kind,
            "burner_type": self.burner_type,
            "burner_model": self.burner_model,
            "burner_count": self.burner_count,
            "burner_rating_w": self.burner_rating_w,
            "burner_pressure_pa": self.burner_pressure_pa,
            "element_alloy": self.element_alloy,
            "element_power_w": self.element_power_w,
            "element_voltage_v": self.element_voltage_v,
            "element_current_a": self.element_current_a,
            "element_breaker_a": self.element_breaker_a,
            "element_count": self.element_count,
            "element_faces": list(self.element_faces),
            "chimney_height_m": self.chimney_height_m,
            "chimney_width_m": self.chimney_width_m,
            "chimney_depth_m": self.chimney_depth_m,
            "chimney_diameter_m": self.chimney_diameter_m,
            "chimney_shape": self.chimney_shape,
            "flue_width_m": self.flue_width_m,
            "flue_height_m": self.flue_height_m,
            "flue_area_m2": self.flue_area_m2,
            "draft_kind": self.draft_kind,
            "target_cone": self.target_cone,
            "target_temp_c": self.target_temp_c,
            "target_rate_c_per_hr": self.target_rate_c_per_hr,
            "firing_time_hr": self.firing_time_hr,
            "atmosphere": self.atmosphere,
            "restraint_by": self.restraint_by,
            "shell_finish": self.shell_finish,
            "ambient_temp_c": self.ambient_temp_c,
            "elevation_m": self.elevation_m,
            "door_width_m": self.door_width_m,
            "door_height_m": self.door_height_m,
            "bag_wall_height_m": self.bag_wall_height_m,
            "bag_wall_thickness_m": self.bag_wall_thickness_m,
            "firebox_width_m": self.firebox_width_m,
            "firebox_length_m": self.firebox_length_m,
        }


def _b_pos(band: Band | None) -> float | None:
    if band is None:
        return None
    val = band.nominal if band.nominal is not None else band.mid
    if not math.isfinite(val) or val <= 0.0:
        return None
    return float(val)


def _b_fin(band: Band | None) -> float | None:
    if band is None:
        return None
    val = band.nominal if band.nominal is not None else band.mid
    return float(val) if math.isfinite(val) else None


def _layers_from_lining(lining: LiningSpec | None) -> tuple[BuilderWallLayer, ...]:
    if lining is None:
        return ()
    out: list[BuilderWallLayer] = []
    for layer in lining.layers:
        t = _b_pos(layer.thickness)
        if t is None:
            continue
        mat = layer.material.strip() if layer.material else (layer.library or "ifb-k23")
        out.append(
            BuilderWallLayer(
                material=mat or "ifb-k23",
                thickness_m=t,
                role=layer.role,
                library=layer.library,
                mix=layer.mix,
                construction=layer.construction,
            )
        )
    if not out and (tot := _b_pos(lining.total_thickness)) is not None:
        out.append(BuilderWallLayer(material=lining.name or "ifb-k23", thickness_m=tot))
    return tuple(out)


def _pick_wall_layers(ch: ChamberSpec | None) -> tuple[BuilderWallLayer, ...]:
    if ch is None or not ch.walls:
        return ()
    for pref in ("all", "wall", "left", "right"):
        for w in ch.walls:
            if pref in w.faces or not w.faces:
                got = _layers_from_lining(w)
                if got:
                    return got
    for w in ch.walls:
        got = _layers_from_lining(w)
        if got:
            return got
    return ()


def _pick_primary_chamber(spec: KilnSpec) -> ChamberSpec | None:
    if not spec.chambers:
        return None
    for ch in spec.chambers:
        if ch.holds != "fire" and not ch.within:
            return ch
    return spec.chambers[0]


def _pick_primary_roof(spec: KilnSpec, ch: ChamberSpec | None) -> RoofSpec | None:
    non_sub = [rf for rf in spec.roofs if rf.form != "floor-above"]
    if not non_sub:
        return spec.roofs[0] if spec.roofs else None
    if ch is not None:
        for rf in non_sub:
            if ch.name in rf.over:
                return rf
    return non_sub[0]


def _classify_preset(
    spec: KilnSpec,
    shape: str,
    roof_form: str,
    roof_profile: str | None,
    heating_kind: str,
    is_car: bool,
) -> str:
    if is_car:
        return "car_kiln"
    if heating_kind == "electric":
        return "round_electric" if shape in ("circle", "polygon") else "box_electric"
    if roof_form == "dome":
        return "dome"
    if roof_profile == "catenary":
        return "catenary"
    return "sprung_arch"


def _normalize_shape(
    plan: str | None,
) -> Literal["rectangle", "circle", "polygon", "oval", "outline"]:
    if plan in ("circle", "polygon", "oval", "outline"):
        return plan
    return "rectangle"


def _normalize_roof_form(form: str | None) -> Literal["vault", "dome", "flat", "open"]:
    if form in ("vault", "dome", "flat", "open"):
        return form
    return "vault"


def _normalize_draft_kind(spec: KilnSpec, heating_kind: str) -> str:
    if spec.firing is not None and spec.firing.draft_kinds:
        raw = spec.firing.draft_kinds[0].strip().lower()
        mapped = _DRAFT_ALIAS.get(raw, raw)
        if mapped in _VALID_DRAFT_KINDS:
            return mapped
    return "none" if heating_kind == "electric" else "down"


def _heating_from_spec(
    spec: KilnSpec,
) -> Literal["gas", "electric", "wood", "oil", "hybrid", "solid", "none"]:
    has_el = bool(spec.elements)
    has_gas = bool(spec.burners) or any(f.fuel_kind in _GAS_FUEL_KINDS for f in spec.fuels)
    has_solid = any(
        (f.fuel_kind or "").lower() in ("coal", "charcoal", "sawdust") for f in spec.fuels
    )
    has_wood = any(f.fuel_kind == "wood" for f in spec.fuels) or (
        bool(spec.fireboxes) and not has_solid
    )
    has_oil = bool(spec.oil_drips) or any(f.fuel_kind == "oil" for f in spec.fuels)
    if has_el and (has_gas or has_wood or has_oil):
        return "hybrid"
    if has_el:
        return "electric"
    if has_gas:
        return "gas"
    if has_oil:
        return "oil"
    if has_wood:
        return "wood"
    if spec.fuels:
        return "solid"
    return "none"


def draft_from_spec(
    spec: KilnSpec,
    *,
    preview: GeometryPreview | None = None,
) -> BuilderDraft:
    """Convert a resolved ``KilnSpec`` into a structured :class:`BuilderDraft`."""
    geom = preview if preview is not None else geometry_preview_from_spec(spec)
    ch = _pick_primary_chamber(spec)
    ch_prev = geom.chambers[0] if geom.chambers else None
    rf = _pick_primary_roof(spec, ch)
    rf_prev = geom.roofs[0] if geom.roofs else None

    raw_plan = (ch.plan if ch and ch.plan else None) or (ch_prev.plan if ch_prev else None)
    shape = _normalize_shape(raw_plan)
    sides = (ch.sides if ch else None) or (ch_prev.sides if ch_prev else None)

    length_m = _b_pos(ch.length) if ch else None
    if length_m is None and ch_prev is not None:
        length_m = ch_prev.length_m
    width_m = _b_pos(ch.width) if ch else None
    if width_m is None and ch_prev is not None:
        width_m = ch_prev.width_m
    diameter_m = _b_pos(ch.diameter) if ch else None
    if diameter_m is None and ch_prev is not None:
        diameter_m = ch_prev.diameter_m

    roof_form = _normalize_roof_form(
        (rf.form if rf else None) or (rf_prev.form if rf_prev else None)
    )
    roof_profile = (rf.profile if rf else None) or (rf_prev.profile if rf_prev else None)
    if roof_profile is None and roof_form == "vault":
        roof_profile = "circular-segment"
    elif roof_profile is None and roof_form == "dome":
        roof_profile = "dome-on-round-plan" if shape in ("circle", "polygon") else "sail-dome"

    roof_spans: Literal["across", "along"] | None = None
    if rf is not None and rf.spans in ("across", "along"):
        roof_spans = rf.spans
    elif roof_form == "vault":
        roof_spans = "across"

    arch_rise_m = (_b_pos(rf.rise) if rf else None) or (rf_prev.rise_m if rf_prev else None)
    crown_height_m = (_b_pos(rf.z_crown) if rf else None) or (rf_prev.z_crown if rf_prev else None)

    z0 = (_b_fin(ch.z_floor) if ch is not None else None) or (
        ch_prev.z_floor if ch_prev is not None else 0.0
    )
    height_m: float | None = None
    if roof_form in ("vault", "dome"):
        if ch is not None and (zt := _b_fin(ch.z_top)) is not None:
            height_m = max(zt - z0, 0.0)
        elif rf is not None and any(sp.z is not None for sp in rf.springings):
            sp_zs = [val for sp in rf.springings if (val := _b_fin(sp.z)) is not None]
            if sp_zs:
                height_m = max(sum(sp_zs) / len(sp_zs) - z0, 0.0)
        if height_m is None and rf_prev is not None and rf_prev.z_springing is not None:
            height_m = max(rf_prev.z_springing - z0, 0.0)
        if height_m is None and arch_rise_m is not None and crown_height_m is not None:
            height_m = max(crown_height_m - z0 - arch_rise_m, 0.0)
    if height_m is None and ch is not None:
        height_m = _b_fin(spec.chamber_height(ch.name))
    if height_m is None and ch_prev is not None and ch_prev.z_top is not None:
        diff = ch_prev.z_top - ch_prev.z_floor
        if diff >= 0.0:
            height_m = diff

    wall_layers = _pick_wall_layers(ch)
    crown_layers: tuple[BuilderWallLayer, ...] = ()
    if rf is not None and rf.linings:
        crown_layers = _layers_from_lining(rf.linings[0])
    floor_layers = _layers_from_lining(ch.floor_lining if ch else None)

    mixes_out: dict[str, BuilderMix] = {}
    for mix_spec in spec.mixes:
        ings: list[BuilderMixIngredient] = []
        for item in mix_spec.ingredients:
            m_kg = _b_pos(item.mass)
            if not item.ingredient or m_kg is None:
                continue
            ings.append(
                BuilderMixIngredient(
                    ingredient=item.ingredient,
                    mass_kg=m_kg,
                    density_kg_m3=_b_pos(item.density),
                    price_usd_per_kg=_b_pos(item.price),
                )
            )
        w_kg = _b_pos(mix_spec.water)
        if not ings or w_kg is None:
            continue
        foam_pct = 0.0
        if mix_spec.foam is not None and (fv := _b_fin(mix_spec.foam)) is not None:
            foam_pct = max(0.0, fv * 100.0)
        m_fd: float | None = None
        m_sh: float | None = None
        m_ft_c: float | None = None
        if mix_spec.measured is not None:
            m_fd = _b_pos(mix_spec.measured.fired_density)
            if (sv := _b_fin(mix_spec.measured.shrinkage)) is not None:
                m_sh = sv * 100.0
            if (ftv := _b_pos(mix_spec.measured.fired_to)) is not None:
                m_ft_c = ftv - 273.15
        mixes_out[mix_spec.id] = BuilderMix(
            name=mix_spec.name or mix_spec.id,
            ingredients=tuple(ings),
            water_kg=w_kg,
            foam_pct=foam_pct,
            measured_fired_density_kg_m3=m_fd,
            measured_shrinkage_pct=m_sh,
            measured_fired_to_c=m_ft_c,
        )

    heating_kind = _heating_from_spec(spec)
    fuel_kind = next((f.fuel_kind for f in spec.fuels if f.fuel_kind is not None), None)
    if fuel_kind is None and heating_kind in ("gas", "hybrid"):
        fuel_kind = "propane"

    b0 = spec.burners[0] if spec.burners else None
    burner_type = b0.burner_type if b0 else None
    burner_model = b0.model if b0 else None
    b_cnt = _b_pos(b0.count) if b0 else None
    burner_count = round(b_cnt) if b_cnt is not None else None
    burner_rating_w = _b_pos(b0.rating) if b0 else None
    burner_pressure_pa = _b_pos(b0.pressure) if b0 else None

    el0 = spec.elements[0] if spec.elements else None
    element_alloy = el0.alloy if el0 else None
    element_power_w = _b_pos(el0.power) if el0 else None
    element_voltage_v = _b_pos(el0.voltage) if el0 else None
    element_current_a = _b_pos(el0.current) if el0 else None
    element_breaker_a = _b_pos(el0.breaker) if el0 else None
    el_cnt = _b_pos(el0.count) if el0 else None
    element_count = round(el_cnt) if el_cnt is not None else None
    element_faces = tuple(face for _, face in (el0.surfaces if el0 else ()) if face in _VALID_FACES)

    chm0 = geom.chimneys[0] if geom.chimneys else None
    chimney_height_m = chm0.height_m if chm0 else None
    chimney_width_m = chm0.width_m if chm0 else None
    chimney_depth_m = chm0.depth_m if chm0 else None
    chimney_diameter_m = chm0.diameter_m if chm0 else None
    chimney_shape: Literal["rectangle", "circle"] | None = None
    if chm0 is not None and chm0.shape in ("rectangle", "circle"):
        chimney_shape = chm0.shape

    fl0 = spec.flues[0] if spec.flues else None
    flue_width_m = _b_pos(fl0.width) if fl0 else None
    flue_height_m = _b_pos(fl0.height) if fl0 else None
    flue_area_m2 = _b_pos(fl0.area) if fl0 else None

    target_cone: str | None = None
    target_temp_c: float | None = None
    if spec.firing is not None and spec.firing.targets:
        end_t = [t for t in spec.firing.targets if t.is_end] or list(spec.firing.targets)
        for t in end_t:
            if t.cone is not None and target_cone is None:
                target_cone = t.cone
            if t.temperature is not None and target_temp_c is None:
                tk = _b_pos(t.temperature)
                if tk is not None:
                    target_temp_c = tk - 273.15

    firing_time_hr: float | None = None
    if spec.firing is not None:
        ts = _b_pos(spec.firing.time) or _b_pos(spec.firing.target_time)
        if ts is not None:
            firing_time_hr = ts / 3600.0

    atmosphere = (
        spec.firing.atmosphere
        if spec.firing is not None and spec.firing.atmosphere in _VALID_ATMOSPHERES
        else None
    )
    draft_kind = _normalize_draft_kind(spec, heating_kind)

    restraint_by = next((r.by for r in spec.restraints if r.by in _VALID_RESTRAINTS), None)
    shell_finish = next(
        (sh.finish for sh in spec.shells if sh.finish in _VALID_SHELL_FINISHES), None
    )
    ambient_temp_c: float | None = None
    elevation_m: float | None = None
    if spec.site is not None:
        if (amb_k := _b_fin(spec.site.ambient)) is not None:
            ambient_temp_c = amb_k - 273.15
        elevation_m = _b_fin(spec.site.elevation)

    door_op = next((op for op in spec.openings if op.role == "door"), None)
    door_width_m = _b_pos(door_op.width) if door_op is not None else None
    door_height_m = _b_pos(door_op.height) if door_op is not None else None
    bw0 = spec.bag_walls[0] if spec.bag_walls else None
    bag_wall_height_m = _b_pos(bw0.height) if bw0 is not None else None
    bag_wall_thickness_m = _b_pos(bw0.thickness) if bw0 is not None else None
    fb0 = spec.fireboxes[0] if spec.fireboxes else None
    firebox_width_m = _b_pos(fb0.width) if fb0 is not None else None
    firebox_length_m = _b_pos(fb0.length) if fb0 is not None else None

    is_car = (
        "car" in spec.id.lower()
        or "car" in spec.name.lower()
        or any("car" in op.name.lower() for op in spec.openings)
    )
    preset = _classify_preset(spec, shape, roof_form, roof_profile, heating_kind, is_car)

    return BuilderDraft(
        id=spec.id,
        name=spec.name,
        preset=preset,
        shape=shape,
        mode="user",
        units="metric",
        notes="",
        follows=spec.id if spec.mode == "reference" else None,
        length_m=length_m,
        width_m=width_m,
        diameter_m=diameter_m,
        sides=sides,
        height_m=height_m,
        roof_form=roof_form,
        roof_profile=roof_profile,
        roof_spans=roof_spans,
        arch_rise_m=arch_rise_m,
        crown_height_m=crown_height_m,
        is_car_kiln=is_car,
        wall_layers=wall_layers,
        crown_layers=crown_layers,
        floor_layers=floor_layers,
        mixes=mixes_out,
        heating_kind=heating_kind,
        fuel_kind=fuel_kind,
        burner_type=burner_type,
        burner_model=burner_model,
        burner_count=burner_count,
        burner_rating_w=burner_rating_w,
        burner_pressure_pa=burner_pressure_pa,
        element_alloy=element_alloy,
        element_power_w=element_power_w,
        element_voltage_v=element_voltage_v,
        element_current_a=element_current_a,
        element_breaker_a=element_breaker_a,
        element_count=element_count,
        element_faces=element_faces,
        chimney_height_m=chimney_height_m,
        chimney_width_m=chimney_width_m,
        chimney_depth_m=chimney_depth_m,
        chimney_diameter_m=chimney_diameter_m,
        chimney_shape=chimney_shape,
        flue_width_m=flue_width_m,
        flue_height_m=flue_height_m,
        flue_area_m2=flue_area_m2,
        draft_kind=draft_kind,
        target_cone=target_cone,
        target_temp_c=target_temp_c,
        firing_time_hr=firing_time_hr,
        atmosphere=atmosphere,
        restraint_by=restraint_by,
        shell_finish=shell_finish,
        ambient_temp_c=ambient_temp_c,
        elevation_m=elevation_m,
        door_width_m=door_width_m,
        door_height_m=door_height_m,
        bag_wall_height_m=bag_wall_height_m,
        bag_wall_thickness_m=bag_wall_thickness_m,
        firebox_width_m=firebox_width_m,
        firebox_length_m=firebox_length_m,
    )


def _not_given(says: str) -> dict[str, Any]:
    return {"not_given": {"kind": "undecided", "says": says}}


def _fmt_num(val: float, decimals: int = 4) -> str:
    text = f"{val:.{decimals}f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _fmt_len(val_m: float, units: Literal["us", "metric"], length_unit: str) -> str:
    if units == "us":
        if length_unit == "ft":
            return f"{_fmt_num(val_m / _M_PER_FT, 4)} ft"
        return f"{_fmt_num(val_m / _M_PER_IN, 4)} in"
    return f"{val_m:.4f} m"


def _fmt_thick(val_m: float, units: Literal["us", "metric"]) -> str:
    if units == "us":
        return f"{_fmt_num(val_m / _M_PER_IN, 4)} in"
    return f"{val_m:.4f} m"


def _fmt_temp(val_c: float, units: Literal["us", "metric"]) -> str:
    if units == "us":
        return f"{_fmt_num(val_c * 9.0 / 5.0 + 32.0, 1)} degF"
    return f"{val_c:.1f} degC"


def _fmt_mass(val_kg: float, units: Literal["us", "metric"]) -> str:
    if units == "us":
        return f"{_fmt_num(val_kg / _KG_PER_LB, 3)} lb"
    return f"{_fmt_num(val_kg, 4)} kg"


def _fmt_burner_rating(val_w: float, units: Literal["us", "metric"]) -> str:
    if units == "us":
        return f"{_fmt_num(val_w * _BTU_HR_PER_W, 1)} BTU/hour"
    return f"{val_w:.1f} W"


def _fmt_pressure(val_pa: float, units: Literal["us", "metric"]) -> str:
    if units == "us":
        return f"{_fmt_num(val_pa / _PA_PER_IN_H2O, 3)} inch_H2O"
    return f"{val_pa:.1f} Pa"


def _serialize_mix(mix: BuilderMix, units: Literal["us", "metric"]) -> dict[str, Any]:
    ings: list[dict[str, Any]] = []
    for ing in mix.ingredients:
        entry: dict[str, Any] = {
            "ingredient": ing.ingredient,
            "mass": _fmt_mass(ing.mass_kg, units),
        }
        if ing.density_kg_m3 is not None and ing.density_kg_m3 > 0.0:
            entry["density"] = f"{_fmt_num(ing.density_kg_m3, 1)} kg/m**3"
        if ing.price_usd_per_kg is not None and ing.price_usd_per_kg >= 0.0:
            if units == "us":
                entry["price"] = f"{_fmt_num(ing.price_usd_per_kg * _KG_PER_LB, 3)} USD/lb"
            else:
                entry["price"] = f"{_fmt_num(ing.price_usd_per_kg, 3)} USD/kg"
        ings.append(entry)
    out: dict[str, Any] = {
        "name": mix.name,
        "ingredients": ings,
        "water": _fmt_mass(mix.water_kg, units),
    }
    if mix.foam_pct > 0.0:
        out["foam"] = f"{_fmt_num(mix.foam_pct, 2)} percent"
    measured: dict[str, Any] = {}
    if mix.measured_fired_density_kg_m3 is not None and mix.measured_fired_density_kg_m3 > 0.0:
        measured["fired_density"] = f"{_fmt_num(mix.measured_fired_density_kg_m3, 1)} kg/m**3"
    if mix.measured_shrinkage_pct is not None:
        measured["shrinkage"] = f"{_fmt_num(mix.measured_shrinkage_pct, 2)} percent"
    if mix.measured_fired_to_c is not None and mix.measured_fired_to_c > 0.0:
        measured["fired_to"] = _fmt_temp(mix.measured_fired_to_c, units)
    if measured:
        out["measured"] = measured
    return out


def _layer_dicts(
    layers: tuple[BuilderWallLayer, ...],
    *,
    units: Literal["us", "metric"] = "metric",
    allow_roles: bool = False,
) -> list[dict[str, Any]]:
    known_mats = materials()
    out: list[dict[str, Any]] = []
    last_rank = -1
    for la in layers:
        if la.thickness_m <= 0.0 or not math.isfinite(la.thickness_m):
            continue
        item: dict[str, Any] = {
            "material": la.material or la.mix or "ifb-k23",
            "thickness": _fmt_thick(la.thickness_m, units),
        }
        if la.mix:
            item["mix"] = la.mix
            item["construction"] = (
                la.construction if la.construction in _VALID_CONSTRUCTIONS else "cast"
            )
        else:
            lib = (
                la.library
                if la.library in known_mats
                else (la.material if la.material in known_mats else None)
            )
            if lib is not None:
                item["library"] = lib
            if la.construction in _VALID_CONSTRUCTIONS:
                item["construction"] = la.construction
        if allow_roles and la.role in _VALID_LAYER_ROLES:
            rank = _VALID_LAYER_ROLES[la.role]
            if rank >= last_rank:
                item["role"] = la.role
                last_rank = rank
        out.append(item)
    return out


def yaml_from_draft(draft: BuilderDraft) -> str:
    """Serialize a :class:`BuilderDraft` into valid ADR 0018 (``schema: 2``) YAML."""
    u = draft.units
    lu = (draft.length_unit if draft.length_unit in ("in", "ft") else "in") if u == "us" else "m"

    def _fmt_m(val: float) -> str:
        return _fmt_len(val, u, lu)

    is_round = draft.shape in ("circle", "polygon")
    datums: dict[str, Any] = {
        "floor": {"axis": "z", "is": "the floor top", "at": "origin"},
    }

    floor_dicts = _layer_dicts(draft.floor_layers, units=u)
    chamber: dict[str, Any] = {
        "kind": "chamber",
        "floor": {
            "stretches": {"floor": {"z": "floor", "z_end": "floor"}},
            "below": _not_given("floor support not specified"),
            "lining": (
                {"layers": floor_dicts}
                if floor_dicts
                else {"thickness": _not_given("floor lining thickness not specified")}
            ),
        },
    }
    if draft.notes:
        chamber["says"] = draft.notes

    if is_round:
        chamber["plan"] = draft.shape
        if draft.shape == "polygon":
            chamber["sides"] = max(3, draft.sides or 12)
            chamber["across"] = "flats"
        chamber["diameter"] = (
            _fmt_m(draft.diameter_m)
            if draft.diameter_m is not None and draft.diameter_m > 0.0
            else _not_given("chamber diameter not specified")
        )
        chamber["x_centre"] = "origin"
        chamber["y_centre"] = "origin"
    else:
        chamber["plan"] = "rectangle"
        chamber["length"] = (
            _fmt_m(draft.length_m)
            if draft.length_m is not None and draft.length_m > 0.0
            else _not_given("chamber length not specified")
        )
        chamber["width"] = (
            _fmt_m(draft.width_m)
            if draft.width_m is not None and draft.width_m > 0.0
            else _not_given("chamber width not specified")
        )
        chamber["x_from"] = "origin"
        chamber["y_centre"] = "origin"

    wall_layer_dicts = _layer_dicts(draft.wall_layers, units=u)
    wall_face = "wall" if is_round else "all"
    if wall_layer_dicts:
        chamber["walls"] = {wall_face: {"faces": [wall_face], "layers": wall_layer_dicts}}
    else:
        chamber["walls"] = {
            wall_face: {
                "faces": [wall_face],
                "thickness": _not_given("wall lining not specified"),
            }
        }

    parts: dict[str, Any] = {"chamber": chamber}

    # Roof part
    spring_h = draft.height_m if draft.height_m is not None and draft.height_m >= 0.0 else 0.9
    crown_h = (
        draft.crown_height_m
        if draft.crown_height_m is not None and draft.crown_height_m > 0.0
        else spring_h
    )
    if draft.roof_form == "open":
        if draft.height_m is not None and draft.height_m > 0.0:
            chamber["z_top"] = {"from": "floor", "by": _fmt_m(draft.height_m)}
        parts["roof"] = {
            "kind": "roof",
            "over": ["chamber"],
            "form": "open",
        }
    elif draft.roof_form == "flat":
        crown_dicts = _layer_dicts(draft.crown_layers, units=u, allow_roles=True)
        roof_part: dict[str, Any] = {
            "kind": "roof",
            "over": ["chamber"],
            "form": "flat",
            "z_crown": {"from": "floor", "by": _fmt_m(crown_h)},
            "lining": (
                {"layers": crown_dicts}
                if crown_dicts
                else {"thickness": _not_given("roof lining not specified")}
            ),
        }
        parts["roof"] = roof_part
    else:
        is_catenary = draft.roof_form == "vault" and draft.roof_profile == "catenary"
        sp_h = 0.0 if is_catenary and draft.height_m is None else spring_h
        datums["springline"] = {
            "axis": "z",
            "is": "the roof springing level",
            "at": "floor" if sp_h <= 1e-6 else {"from": "floor", "by": _fmt_m(sp_h)},
        }
        default_prof = (
            ("dome-on-round-plan" if is_round else "sail-dome")
            if draft.roof_form == "dome"
            else "circular-segment"
        )
        prof_name = (
            draft.roof_profile if draft.roof_profile in _VALID_ROOF_PROFILES else default_prof
        )
        roof_part = {
            "kind": "roof",
            "over": ["chamber"],
            "form": draft.roof_form,
            "profile": {"name": prof_name},
        }
        if draft.roof_form == "vault":
            spans = draft.roof_spans or "across"
            roof_part["spans"] = spans
            if spans == "along":
                roof_part["springings"] = {
                    "front": {"face": "front", "z": "springline"},
                    "back": {"face": "back", "z": "springline"},
                }
            else:
                roof_part["springings"] = {
                    "left": {"face": "left", "z": "springline"},
                    "right": {"face": "right", "z": "springline"},
                }
        else:
            if is_round:
                roof_part["springings"] = {"wall": {"face": "wall", "z": "springline"}}
            else:
                roof_part["springings"] = {
                    "front": {"face": "front", "z": "springline"},
                    "back": {"face": "back", "z": "springline"},
                    "left": {"face": "left", "z": "springline"},
                    "right": {"face": "right", "z": "springline"},
                }

        if draft.arch_rise_m is not None and draft.arch_rise_m > 0.0:
            roof_part["rise"] = _fmt_m(draft.arch_rise_m)
        elif draft.crown_height_m is not None and draft.crown_height_m > sp_h:
            roof_part["z_crown"] = {"from": "floor", "by": _fmt_m(draft.crown_height_m)}
        else:
            roof_part["rise"] = _not_given("arch/dome rise not specified")

        crown_dicts = _layer_dicts(draft.crown_layers, units=u, allow_roles=True)
        roof_part["lining"] = (
            {"layers": crown_dicts}
            if crown_dicts
            else {"thickness": _not_given("roof lining not specified")}
        )
        parts["roof"] = roof_part

    # Heating / fuel / burners / elements
    has_gas = draft.heating_kind in ("gas", "hybrid") or draft.burner_count is not None
    has_el = draft.heating_kind in ("electric", "hybrid") or any(
        x is not None for x in (draft.element_power_w, draft.element_voltage_v, draft.element_alloy)
    )
    if has_gas or draft.heating_kind in ("wood", "oil", "solid"):
        fk = (
            draft.fuel_kind
            if draft.fuel_kind in _VALID_FUEL_KINDS
            else (
                "wood"
                if draft.heating_kind == "wood"
                else (
                    "coal"
                    if draft.heating_kind == "solid"
                    else ("oil" if draft.heating_kind == "oil" else "propane")
                )
            )
        )
        parts["fuel"] = {"kind": "fuel", "fuel": fk, "burns_in": ["chamber"]}

    if has_gas:
        burner_part: dict[str, Any] = {
            "kind": "burners",
            "fires": "chamber",
            "fuel": "fuel",
            "type": draft.burner_type if draft.burner_type in _VALID_BURNER_TYPES else "venturi",
        }
        if draft.burner_count is not None and draft.burner_count > 0:
            burner_part["count"] = int(draft.burner_count)
        if draft.burner_model:
            burner_part["model"] = draft.burner_model
        if draft.burner_rating_w is not None and draft.burner_rating_w > 0.0:
            burner_part["rating"] = _fmt_burner_rating(draft.burner_rating_w, u)
        if draft.burner_pressure_pa is not None and draft.burner_pressure_pa > 0.0:
            burner_part["pressure"] = _fmt_pressure(draft.burner_pressure_pa, u)
        parts["burners"] = burner_part

    if has_el:
        faces = [f for f in draft.element_faces if f in _VALID_FACES]
        in_val: Any = (
            [{"part": "chamber", "face": f} for f in faces]
            if faces
            else _not_given("element wall placement not specified")
        )
        el_part: dict[str, Any] = {"kind": "elements", "in": in_val}
        if draft.element_count is not None and draft.element_count > 0:
            el_part["count"] = int(draft.element_count)
        if draft.element_power_w is not None and draft.element_power_w > 0.0:
            el_part["power"] = f"{draft.element_power_w:.1f} W"
        if draft.element_alloy:
            el_part["alloy"] = draft.element_alloy
        if draft.element_voltage_v is not None and draft.element_voltage_v > 0.0:
            supply: dict[str, Any] = {"voltage": f"{draft.element_voltage_v:.1f} V"}
            if draft.element_current_a is not None and draft.element_current_a > 0.0:
                supply["current"] = f"{draft.element_current_a:.2f} A"
            if draft.element_breaker_a is not None and draft.element_breaker_a > 0.0:
                supply["breaker"] = f"{draft.element_breaker_a:.1f} A"
            el_part["supply"] = supply
        parts["elements"] = el_part

    # Chimney
    has_chimney = any(
        x is not None and x > 0.0
        for x in (
            draft.chimney_height_m,
            draft.chimney_diameter_m,
            draft.chimney_width_m,
            draft.chimney_depth_m,
        )
    )
    if has_chimney:
        sec: dict[str, Any] = {"z": "floor"}
        if draft.chimney_shape == "circle" or (
            draft.chimney_diameter_m is not None and draft.chimney_diameter_m > 0.0
        ):
            sec["shape"] = "circle"
            sec["diameter"] = _fmt_m(draft.chimney_diameter_m or 0.25)
        else:
            sec["shape"] = "rectangle"
            sec["width"] = _fmt_m(draft.chimney_width_m or 0.23)
            sec["depth"] = _fmt_m(draft.chimney_depth_m or 0.23)
        parts["chimney"] = {
            "kind": "chimney",
            "stands": "beside",
            "x_centre": _fmt_m((draft.length_m or 1.0) + 0.5),
            "y_centre": "origin",
            "z_foot": "floor",
            "height": (
                _fmt_m(draft.chimney_height_m)
                if draft.chimney_height_m is not None and draft.chimney_height_m > 0.0
                else _not_given("chimney height not specified")
            ),
            "sections": {"base": sec},
            "walls": {
                "all": {
                    "faces": ["all"],
                    "thickness": _not_given("chimney wall thickness not specified"),
                }
            },
        }

    # Door opening, bag wall, and wood/solid firebox (when sized)
    if (
        not is_round
        and draft.door_width_m is not None
        and draft.door_height_m is not None
        and draft.door_width_m > 0.0
        and draft.door_height_m > 0.0
    ):
        max_dw = (
            draft.width_m - 1e-4
            if (draft.width_m is not None and draft.width_m > 0.05)
            else draft.door_width_m
        )
        dw = min(draft.door_width_m, max_dw)
        front_spring_only = draft.roof_form == "dome" or (
            draft.roof_form == "vault" and (draft.roof_spans or "across") == "along"
        )
        if draft.roof_form == "flat":
            max_dh = crown_h
        elif front_spring_only:
            max_dh = spring_h
        elif draft.arch_rise_m is not None and draft.arch_rise_m > 0.0:
            max_dh = spring_h + draft.arch_rise_m
        elif draft.crown_height_m is not None and draft.crown_height_m > spring_h:
            max_dh = draft.crown_height_m
        else:
            max_dh = spring_h
        dh = min(draft.door_height_m, max(0.0, max_dh - 1e-4))
        if dw >= 0.15 and dh >= 0.15:
            parts["door"] = {
                "kind": "opening",
                "role": "door",
                "in": {"part": "chamber", "face": "front"},
                "joins": ["outside", "chamber"],
                "shape": "rectangle",
                "width": _fmt_m(dw),
                "height": _fmt_m(dh),
                "z": "floor",
                "z_point": "foot",
            }
    if (
        not is_round
        and draft.bag_wall_height_m is not None
        and draft.bag_wall_thickness_m is not None
        and draft.bag_wall_height_m > 0.0
        and draft.bag_wall_thickness_m > 0.0
    ):
        bw_x0 = round(min(0.25, 0.25 * (draft.length_m or 1.0)), 4)
        bw_x1 = round(bw_x0 + draft.bag_wall_thickness_m, 4)
        bw_half_y = round(0.42 * (draft.width_m or 0.7), 4)
        parts["bag-wall"] = {
            "kind": "bag-wall",
            "role": "bag-wall",
            "in": "chamber",
            "plan": "straight",
            "runs": "across",
            "x_from": {"from": "origin", "by": _fmt_m(bw_x0)},
            "x_to": {"from": "origin", "by": _fmt_m(bw_x1)},
            "y_from": {"from": "origin", "by": _fmt_m(-bw_half_y)},
            "y_to": {"from": "origin", "by": _fmt_m(bw_half_y)},
            "z_foot": "floor",
            "height": _fmt_m(draft.bag_wall_height_m),
            "thickness": _fmt_m(round(bw_x1 - bw_x0, 4)),
        }
    if (
        not is_round
        and draft.heating_kind in ("wood", "solid", "oil")
        and draft.firebox_width_m is not None
        and draft.firebox_length_m is not None
        and draft.firebox_width_m > 0.0
        and draft.firebox_length_m > 0.0
    ):
        fits_inside = (
            draft.length_m is not None
            and draft.width_m is not None
            and draft.firebox_length_m <= draft.length_m - 1e-4
            and draft.firebox_width_m <= draft.width_m - 1e-4
        )
        if fits_inside:
            parts["firebox"] = {
                "kind": "firebox",
                "fires": ["chamber"],
                "role": "main",
                "lies": "inside",
                "within": "chamber",
                "shares": ["front"],
                "axis": "along",
                "stoking": {"faces": ["front"]},
                "length": _fmt_m(draft.firebox_length_m),
                "width": _fmt_m(draft.firebox_width_m),
                "x_from": "origin",
                "y_centre": "origin",
                "z_floor": "floor",
            }
        else:
            fb_wall_gap = sum(la.thickness_m for la in draft.wall_layers) or 0.2286
            fb_x0 = -(draft.firebox_length_m + fb_wall_gap)
            parts["firebox"] = {
                "kind": "firebox",
                "fires": ["chamber"],
                "role": "main",
                "lies": "outside",
                "axis": "along",
                "stoking": {"faces": ["front"]},
                "length": _fmt_m(draft.firebox_length_m),
                "width": _fmt_m(draft.firebox_width_m),
                "x_from": {"from": "origin", "by": _fmt_m(fb_x0)},
                "y_centre": "origin",
                "z_floor": "floor",
            }

    # Restraint & Shell
    if draft.restraint_by in _VALID_RESTRAINTS:
        parts["restraint"] = {"kind": "restraint", "holds": ["roof"], "by": draft.restraint_by}
    if draft.shell_finish in _VALID_SHELL_FINISHES:
        parts["shell"] = {
            "kind": "shell",
            "covers": ["chamber", "roof"],
            "finish": draft.shell_finish,
        }

    # Firing
    dk = draft.draft_kind if draft.draft_kind in _VALID_DRAFT_KINDS else "none"
    firing: dict[str, Any] = {"draft": {"kinds": [dk]}}
    if draft.atmosphere in _VALID_ATMOSPHERES:
        firing["atmosphere"] = draft.atmosphere
    if draft.firing_time_hr is not None and draft.firing_time_hr > 0.0:
        firing["time"] = f"{draft.firing_time_hr:.2f} hr"
    if draft.target_cone or (draft.target_temp_c is not None and draft.target_temp_c > 0.0):
        tgt: dict[str, Any] = {"zone": "chamber"}
        if draft.target_cone:
            tgt["cone"] = str(draft.target_cone)
        if draft.target_temp_c is not None and draft.target_temp_c > 0.0:
            tgt["temperature"] = _fmt_temp(draft.target_temp_c, u)
        firing["targets"] = {"top": tgt}

    mixes_payload: dict[str, Any] = {mid: _serialize_mix(m, u) for mid, m in draft.mixes.items()}
    presets = studio_recipes()
    for la in (*draft.wall_layers, *draft.crown_layers, *draft.floor_layers):
        if la.mix and la.mix not in mixes_payload and la.mix in presets:
            recipe = presets[la.mix]
            bm = BuilderMix(
                name=recipe.name,
                ingredients=tuple(
                    BuilderMixIngredient(
                        ingredient=p.ingredient,
                        mass_kg=p.mass_kg,
                        density_kg_m3=p.density_kg_m3,
                        price_usd_per_kg=p.price_usd_per_kg,
                    )
                    for p in recipe.parts
                ),
                water_kg=recipe.water_kg,
                foam_pct=recipe.foam_pct,
            )
            mixes_payload[la.mix] = _serialize_mix(bm, u)

    payload: dict[str, Any] = {
        "schema": 2,
        "name": draft.name.strip() or "Untitled Kiln",
        "mode": "user",
        "units": draft.units,
        "frame": {
            "origin": "on the centre line, at the floor top",
            "zero": {
                "x": "chamber.x_centre" if is_round else "chamber.front",
                "y": "chamber.y_centre",
                "z": "floor",
            },
            "front": "the front face",
        },
        "datums": datums,
        "parts": parts,
        "firing": firing,
    }
    if mixes_payload:
        payload["mixes"] = mixes_payload

    site: dict[str, Any] = {}
    if draft.ambient_temp_c is not None and math.isfinite(draft.ambient_temp_c):
        site["ambient"] = _fmt_temp(draft.ambient_temp_c, u)
    if draft.elevation_m is not None and math.isfinite(draft.elevation_m):
        site["elevation"] = _fmt_m(draft.elevation_m)
    if site:
        payload["site"] = site

    header = f"Kilndesigner v2 builder draft ({draft.preset})"
    if draft.follows:
        header += f"\nfollows: {draft.follows}"
    return dump_design_yaml(payload, header=header)


__all__ = [
    "PRESET_NAMES",
    "BuilderDraft",
    "BuilderMix",
    "BuilderMixIngredient",
    "BuilderWallLayer",
    "draft_from_spec",
    "yaml_from_draft",
]
