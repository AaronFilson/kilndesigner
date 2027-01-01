"""Pure-``KilnSpec`` Bill of Materials & Castable Batch Sheet (ADR 0017 / ADR 0018).

Computes per-part masonry/fibre/castable quantities, standard 9x4.5x2.5 in brick counts
with 10% cutting/breakage waste, ceramic fibre roll counts, castable dry-mass/bag/water
batch sheets, and provenance ``Step`` records directly from ``KilnSpec`` and
``geometry_preview_from_spec`` without importing v1, OpenCascade, or surface packages.
"""

from __future__ import annotations

import contextlib
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from kilndesigner.catenary import CatenaryCurve
from kilndesigner.ingredients import ingredients as castable_ingredients
from kilndesigner.library import Material, materials
from kilndesigner.units import parse_quantity, si
from kilndesigner.v2.castables import (
    MAX_SINGLE_LAYER_DRYOUT_M,
    CastableError,
    CastableModel,
    CastableRecipe,
    model_castable_mix,
    studio_recipes,
)
from kilndesigner.v2.geometry import (
    BagWallPreview,
    ChimneyPreview,
    GeometryPreview,
    PlanChamberPreview,
    SectionRoofPreview,
    geometry_preview_from_spec,
)
from kilndesigner.v2.spec import (
    BagWallSpec,
    Band,
    CastableMixSpec,
    ChamberSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    MissingField,
    RoofSpec,
    WallSpec,
)
from kilndesigner.working import Step

# Standard 9 x 4.5 x 2.5 in refractory straight brick (Olsen, The Kiln Book, pp. 19-20).
BRICK_LENGTH_M = 0.2286
BRICK_WIDTH_M = 0.1143
BRICK_HEIGHT_M = 0.0635
BRICK_VOLUME_M3 = BRICK_LENGTH_M * BRICK_WIDTH_M * BRICK_HEIGHT_M
WASTE_FACTOR = 1.10

# Standard 24 in x 25 ft ceramic fibre blanket roll (~4.392 m^2); 24 in x 36 in board (~0.555 m^2).
FIBRE_ROLL_AREA_M2 = 7.2 * 0.61
FIBRE_BOARD_AREA_M2 = 0.61 * 0.91

_BAG_MASS_KG = 25.0
_CASTABLE_WATER_LO = 0.15
_CASTABLE_WATER_HI = 0.20

_BRICK_KINDS = frozenset({"insulating_firebrick", "dense_firebrick", "building_brick", "stone"})
_FIBRE_KINDS = frozenset({"fibre_blanket", "fibre_board"})
_CASTABLE_KINDS = frozenset({"insulating_castable", "dense_castable"})
_RECT_FACE_KEYS = frozenset({"left", "right", "front", "back"})


@dataclass(frozen=True)
class BomItem:
    """One quantified structural/lining layer in the kiln Bill of Materials."""

    part: str
    role: str | None
    material: str
    material_kind: str | None
    area_m2: float
    thickness_m: float
    volume_m3: float
    net_bricks: int
    bricks_with_waste: int
    courses: int | None
    fibre_rolls: int | None
    mass_kg: float | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this BOM line item to a JSON-compatible dictionary."""
        return {
            "part": self.part,
            "role": self.role,
            "material": self.material,
            "material_kind": self.material_kind,
            "area_m2": self.area_m2,
            "thickness_m": self.thickness_m,
            "volume_m3": self.volume_m3,
            "net_bricks": self.net_bricks,
            "bricks_with_waste": self.bricks_with_waste,
            "courses": self.courses,
            "fibre_rolls": self.fibre_rolls,
            "mass_kg": self.mass_kg,
        }


@dataclass(frozen=True)
class BomMaterialTotal:
    """Aggregated quantities grouped by material identifier."""

    material: str
    material_name: str | None
    material_kind: str | None
    area_m2: float
    volume_m3: float
    net_bricks: int
    bricks_with_waste: int
    mass_kg: float | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this material aggregate to a JSON-compatible dictionary."""
        return {
            "material": self.material,
            "material_name": self.material_name,
            "material_kind": self.material_kind,
            "area_m2": self.area_m2,
            "volume_m3": self.volume_m3,
            "net_bricks": self.net_bricks,
            "bricks_with_waste": self.bricks_with_waste,
            "mass_kg": self.mass_kg,
        }


@dataclass(frozen=True)
class CastableItem:
    """Castable batch requirement for one cast layer or DIY mix placement."""

    part: str
    material: str
    mix_name: str | None
    volume_m3: float
    dry_mass_kg: float
    bags_25kg: int
    water_liters_lo: float
    water_liters_hi: float
    ingredients: tuple[str, ...]
    dryout_schedule: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this castable batch item to a JSON-compatible dictionary."""
        return {
            "part": self.part,
            "material": self.material,
            "mix_name": self.mix_name,
            "volume_m3": self.volume_m3,
            "dry_mass_kg": self.dry_mass_kg,
            "bags_25kg": self.bags_25kg,
            "water_liters_lo": self.water_liters_lo,
            "water_liters_hi": self.water_liters_hi,
            "ingredients": list(self.ingredients),
            "dryout_schedule": self.dryout_schedule,
        }


@dataclass(frozen=True)
class V2Bom:
    """Complete Bill of Materials, Castable Batch Sheet, and provenance for a ``KilnSpec``."""

    id: str
    name: str
    items: tuple[BomItem, ...]
    totals_by_material: tuple[BomMaterialTotal, ...]
    castables: tuple[CastableItem, ...]
    total_bricks: int
    total_bricks_with_waste: int
    total_mass_kg: float
    total_volume_m3: float
    steps: tuple[Step, ...]
    missing: tuple[MissingField, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full BOM report to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "items": [item.to_dict() for item in self.items],
            "totals_by_material": [tot.to_dict() for tot in self.totals_by_material],
            "castables": [c.to_dict() for c in self.castables],
            "total_bricks": self.total_bricks,
            "total_bricks_with_waste": self.total_bricks_with_waste,
            "total_mass_kg": self.total_mass_kg,
            "total_volume_m3": self.total_volume_m3,
            "steps": [step.model_dump() for step in self.steps],
            "missing": [{"path": m.path, "reason": m.reason} for m in self.missing],
        }


def _band_point(band: Band | None) -> float | None:
    if band is None:
        return None
    if band.nominal is not None:
        return float(band.nominal) if math.isfinite(band.nominal) else None
    if math.isfinite(band.lo) and math.isfinite(band.hi):
        return float(band.point)
    return None


def _band_positive(band: Band | None) -> float | None:
    val = _band_point(band)
    return val if val is not None and val > 0.0 else None


def _polyline_length(pts: Sequence[tuple[float, float]]) -> float:
    return sum(math.dist(p0, p1) for p0, p1 in itertools.pairwise(pts))


def _polygon_area(pts: Sequence[tuple[float, float]]) -> float:
    if len(pts) < 3:
        return 0.0
    area2 = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in itertools.pairwise(pts))
    return 0.5 * abs(area2)


def _add_missing(
    missing: list[MissingField],
    seen: set[tuple[str, str]],
    path: str,
    reason: str,
) -> None:
    key = (path, reason)
    if key not in seen:
        seen.add(key)
        missing.append(MissingField(path=path, reason=reason))


def _resolve_material(
    layer: LayerSpec,
    mats: Mapping[str, Material],
) -> tuple[str, Material | None]:
    if layer.mix is not None and layer.library is None:
        return layer.material or layer.mix, None
    if layer.library is not None and layer.library in mats:
        return layer.library, mats[layer.library]
    if layer.material in mats:
        return layer.material, mats[layer.material]
    display = layer.library or layer.mix or layer.material or "unspecified"
    return display, None


def _material_density_kg_m3(mat: Material) -> float:
    return float(si(parse_quantity(mat.density), "kg/m**3"))


def _castable_dry_density_kg_m3(mat: Material) -> float:
    if mat.material_required is not None:
        return float(si(parse_quantity(mat.material_required), "kg/m**3"))
    return _material_density_kg_m3(mat)


def _match_ingredients(
    layer: LayerSpec,
    spec: KilnSpec,
) -> tuple[str, ...]:
    ing_lib = castable_ingredients()
    matched: list[str] = []
    seen_ids: set[str] = set()

    raw_castables = getattr(spec, "castables", None)
    mix_obj: Any = None
    if isinstance(raw_castables, Mapping) and layer.mix is not None:
        mix_obj = raw_castables.get(layer.mix)
    elif (
        isinstance(raw_castables, Sequence)
        and not isinstance(raw_castables, (str, bytes))
        and layer.mix is not None
    ):
        for candidate in raw_castables:
            if getattr(candidate, "id", None) == layer.mix:
                mix_obj = candidate
                break

    if mix_obj is not None:
        for part in getattr(mix_obj, "ingredients", ()) or ():
            ing_id = getattr(part, "ingredient", None)
            if isinstance(ing_id, str) and ing_id in ing_lib and ing_id not in seen_ids:
                seen_ids.add(ing_id)
                ing = ing_lib[ing_id]
                matched.append(f"{ing.id} ({ing.role}): {ing.name}")
    elif layer.mix is not None:
        preset = studio_recipes().get(layer.mix)
        if preset is not None:
            for part in preset.parts:
                ing_id = part.ingredient
                if ing_id in ing_lib and ing_id not in seen_ids:
                    seen_ids.add(ing_id)
                    ing = ing_lib[ing_id]
                    matched.append(f"{ing.id} ({ing.role}): {ing.name}")

    haystack = f"{layer.mix or ''} {layer.material or ''}".lower()
    for ing_id, ing in ing_lib.items():
        if ing_id in seen_ids:
            continue
        if ing_id in haystack or ing.name.lower() in haystack:
            seen_ids.add(ing_id)
            matched.append(f"{ing.id} ({ing.role}): {ing.name}")

    return tuple(matched)


def _resolve_modeled_mix(layer: LayerSpec, spec: KilnSpec) -> CastableModel | None:
    if layer.mix is None:
        return None
    raw_castables = getattr(spec, "castables", None)
    mix_obj: Any = None
    if isinstance(raw_castables, Mapping):
        mix_obj = raw_castables.get(layer.mix)
    elif isinstance(raw_castables, Sequence) and not isinstance(raw_castables, (str, bytes)):
        for candidate in raw_castables:
            if getattr(candidate, "id", None) == layer.mix:
                mix_obj = candidate
                break
    if isinstance(mix_obj, CastableMixSpec):
        try:
            return model_castable_mix(CastableRecipe.from_spec(mix_obj))
        except CastableError:
            return None
    preset = studio_recipes().get(layer.mix)
    if preset is not None:
        return model_castable_mix(preset)
    return None


def _emit_layer_item(
    *,
    part_label: str,
    area_m2: float,
    thickness_m: float,
    height_m: float | None,
    layer: LayerSpec,
    mats: Mapping[str, Material],
    spec: KilnSpec,
    items_out: list[BomItem],
    castables_out: list[CastableItem],
    missing_out: list[MissingField],
    seen_missing: set[tuple[str, str]],
) -> None:
    mat_label, mat_obj = _resolve_material(layer, mats)
    modeled_mix = _resolve_modeled_mix(layer, spec) if mat_obj is None else None
    mat_kind = (
        mat_obj.kind
        if mat_obj is not None
        else (modeled_mix.material_kind if modeled_mix is not None else None)
    )
    volume_m3 = area_m2 * thickness_m

    if mat_kind in _BRICK_KINDS:
        net_bricks = math.ceil(volume_m3 / BRICK_VOLUME_M3)
        bricks_with_waste = math.ceil(net_bricks * WASTE_FACTOR)
        courses = (
            math.ceil(height_m / BRICK_HEIGHT_M) if height_m is not None and height_m > 0 else None
        )
    else:
        net_bricks = 0
        bricks_with_waste = 0
        courses = None

    fibre_rolls = math.ceil(area_m2 / FIBRE_ROLL_AREA_M2) if mat_kind in _FIBRE_KINDS else None
    if mat_obj is not None:
        mass_kg: float | None = _material_density_kg_m3(mat_obj) * volume_m3
    elif modeled_mix is not None:
        mass_kg = modeled_mix.fired_density_kg_m3 * volume_m3
    else:
        mass_kg = None

    items_out.append(
        BomItem(
            part=part_label,
            role=layer.role,
            material=mat_label,
            material_kind=mat_kind,
            area_m2=area_m2,
            thickness_m=thickness_m,
            volume_m3=volume_m3,
            net_bricks=net_bricks,
            bricks_with_waste=bricks_with_waste,
            courses=courses,
            fibre_rolls=fibre_rolls,
            mass_kg=mass_kg,
        )
    )

    if mat_kind in _CASTABLE_KINDS or layer.mix is not None:
        dryout_dict: dict[str, Any] | None = None
        if modeled_mix is not None:
            shrink_vol_factor = max(
                0.10,
                (1.0 - modeled_mix.applied_linear_shrinkage_pct / 100.0) ** 3,
            )
            pour_volume_m3 = volume_m3 / shrink_vol_factor
            dry_mass_kg = modeled_mix.dry_mass_per_cast_m3_kg * pour_volume_m3
            bags_25kg = math.ceil(dry_mass_kg / _BAG_MASS_KG)
            water_lo = modeled_mix.water_liters_per_cast_m3 * pour_volume_m3
            water_hi = water_lo
            if 0.0 < thickness_m <= MAX_SINGLE_LAYER_DRYOUT_M + 1e-6:
                with contextlib.suppress(CastableError):
                    ds = modeled_mix.dryout_schedule(thickness_m)
                    dryout_dict = {
                        "thickness_m": ds.thickness_m,
                        "ramp_c_per_hr": round(ds.ramp_k_per_hour, 2),
                        "steam_hold_c": round(ds.steam_hold_temp_k - 273.15, 1),
                        "steam_hold_hours": round(ds.steam_hold_hours, 2),
                        "dehydration_hold_c": round(ds.dehydration_hold_temp_k - 273.15, 1),
                        "dehydration_hold_hours": round(ds.dehydration_hold_hours, 2),
                        "high_temp_hold_c": round(ds.high_temp_hold_temp_k - 273.15, 1),
                        "high_temp_hold_hours": round(ds.high_temp_hold_hours, 2),
                        "burnout_hold_c": (
                            None
                            if ds.burnout_hold_temp_k is None
                            else round(ds.burnout_hold_temp_k - 273.15, 1)
                        ),
                        "burnout_hold_hours": round(ds.burnout_hold_hours, 2),
                        "total_hours_to_600c": round(ds.total_hours_to_600c, 2),
                    }
        else:
            dry_density: float | None = None
            if mat_obj is not None:
                dry_density = _castable_dry_density_kg_m3(mat_obj)
            else:
                ing_lib = castable_ingredients()
                if layer.mix is not None and layer.mix in ing_lib:
                    ing = ing_lib[layer.mix]
                    if ing.density is not None:
                        dry_density = float(si(parse_quantity(ing.density), "kg/m**3"))

            if dry_density is None:
                _add_missing(
                    missing_out,
                    seen_missing,
                    f"{part_label}.castable_density",
                    f"no library material_required or density for castable {mat_label!r}",
                )
                dry_mass_kg = 0.0
                bags_25kg = 0
                water_lo = 0.0
                water_hi = 0.0
            else:
                dry_mass_kg = dry_density * volume_m3
                bags_25kg = math.ceil(dry_mass_kg / _BAG_MASS_KG)
                water_lo = _CASTABLE_WATER_LO * dry_mass_kg
                water_hi = _CASTABLE_WATER_HI * dry_mass_kg

        castables_out.append(
            CastableItem(
                part=part_label,
                material=mat_label,
                mix_name=layer.mix,
                volume_m3=volume_m3,
                dry_mass_kg=dry_mass_kg,
                bags_25kg=bags_25kg,
                water_liters_lo=water_lo,
                water_liters_hi=water_hi,
                ingredients=_match_ingredients(layer, spec),
                dryout_schedule=dryout_dict,
            )
        )


def _emit_lining(
    *,
    part_prefix: str,
    lining: LiningSpec,
    area_m2: float,
    height_m: float | None,
    fallback_thickness_m: float | None,
    mats: Mapping[str, Material],
    spec: KilnSpec,
    items_out: list[BomItem],
    castables_out: list[CastableItem],
    missing_out: list[MissingField],
    seen_missing: set[tuple[str, str]],
) -> None:
    if not lining.layers:
        total_t = _band_positive(lining.total_thickness) or fallback_thickness_m
        if total_t is None:
            _add_missing(
                missing_out,
                seen_missing,
                f"{part_prefix}.thickness",
                "lining thickness is not given",
            )
            return
        synthetic = LayerSpec(
            material=lining.name,
            library=None,
            mix=None,
            thickness=Band(total_t, total_t, total_t),
            role=None,
            bonded=None,
        )
        _emit_layer_item(
            part_label=part_prefix,
            area_m2=area_m2,
            thickness_m=total_t,
            height_m=height_m,
            layer=synthetic,
            mats=mats,
            spec=spec,
            items_out=items_out,
            castables_out=castables_out,
            missing_out=missing_out,
            seen_missing=seen_missing,
        )
        return

    for idx, layer in enumerate(lining.layers):
        t = _band_positive(layer.thickness)
        if t is None and len(lining.layers) == 1:
            t = _band_positive(lining.total_thickness) or fallback_thickness_m
        if t is None:
            _add_missing(
                missing_out,
                seen_missing,
                f"{part_prefix}.layers[{idx}].thickness",
                f"layer thickness is not given for {layer.material or 'unnamed layer'}",
            )
            continue
        label = part_prefix if len(lining.layers) == 1 else f"{part_prefix}.layer[{idx}]"
        _emit_layer_item(
            part_label=label,
            area_m2=area_m2,
            thickness_m=t,
            height_m=height_m,
            layer=layer,
            mats=mats,
            spec=spec,
            items_out=items_out,
            castables_out=castables_out,
            missing_out=missing_out,
            seen_missing=seen_missing,
        )


def _chamber_wall_length(ch_prev: PlanChamberPreview, faces: tuple[str, ...]) -> float:
    full_perim = _polyline_length(ch_prev.polygon)
    if not faces or any(f in ("all", "wall", "walls") for f in faces):
        return full_perim
    if (
        ch_prev.plan in (None, "rectangle", "square")
        and ch_prev.length_m is not None
        and ch_prev.width_m is not None
        and any(f in _RECT_FACE_KEYS for f in faces)
    ):
        total = 0.0
        for face in faces:
            if face in ("left", "right"):
                total += ch_prev.length_m
            elif face in ("front", "back"):
                total += ch_prev.width_m
        if total > 0.0:
            return total
    return full_perim


def _chamber_wall_height(
    spec: KilnSpec, ch: ChamberSpec, ch_prev: PlanChamberPreview, lin: LiningSpec
) -> float | None:
    zf = _band_point(lin.z_from)
    zt = _band_point(lin.z_to)
    if zf is not None and zt is not None and zt > zf:
        return zt - zf
    if ch_prev.z_top is not None and ch_prev.z_top > ch_prev.z_floor:
        return ch_prev.z_top - ch_prev.z_floor
    return _band_positive(spec.chamber_height(ch.name))


def _process_chambers(
    spec: KilnSpec,
    ch_prev_map: Mapping[str, PlanChamberPreview],
    mats: Mapping[str, Material],
    items_out: list[BomItem],
    castables_out: list[CastableItem],
    missing_out: list[MissingField],
    seen_missing: set[tuple[str, str]],
) -> None:
    for ch in spec.chambers:
        ch_prev = ch_prev_map.get(ch.name)
        if ch_prev is None:
            _add_missing(
                missing_out,
                seen_missing,
                f"{ch.name}.geometry",
                "chamber plan geometry is incomplete for BOM quantification",
            )
            continue

        for w in ch.walls:
            wall_len = _chamber_wall_length(ch_prev, w.faces)
            wall_h = _chamber_wall_height(spec, ch, ch_prev, w)
            if wall_len <= 0.0 or wall_h is None or wall_h <= 0.0:
                _add_missing(
                    missing_out,
                    seen_missing,
                    f"{ch.name}.{w.name}.height",
                    "chamber wall height is not given",
                )
                continue
            _emit_lining(
                part_prefix=f"{ch.name}.walls.{w.name}",
                lining=w,
                area_m2=wall_len * wall_h,
                height_m=wall_h,
                fallback_thickness_m=None,
                mats=mats,
                spec=spec,
                items_out=items_out,
                castables_out=castables_out,
                missing_out=missing_out,
                seen_missing=seen_missing,
            )

        floor_area = _polygon_area(ch_prev.polygon)
        if ch.floor_lining is not None:
            if floor_area <= 0.0:
                _add_missing(
                    missing_out,
                    seen_missing,
                    f"{ch.name}.floor.area",
                    "chamber floor area is not given",
                )
            else:
                _emit_lining(
                    part_prefix=f"{ch.name}.floor",
                    lining=ch.floor_lining,
                    area_m2=floor_area,
                    height_m=None,
                    fallback_thickness_m=_band_positive(ch.floor_thickness),
                    mats=mats,
                    spec=spec,
                    items_out=items_out,
                    castables_out=castables_out,
                    missing_out=missing_out,
                    seen_missing=seen_missing,
                )
        elif ch.floor_thickness is not None:
            ft = _band_positive(ch.floor_thickness)
            if ft is not None and floor_area > 0.0:
                floor_lin = LiningSpec(
                    name=ch.floor_surface or "floor",
                    faces=("floor",),
                    z_from=ch.z_floor,
                    z_to=ch.z_floor,
                    total_thickness=Band(ft, ft, ft),
                    layers=(),
                    backing_by=None,
                    backing_part=None,
                )
                _emit_lining(
                    part_prefix=f"{ch.name}.floor",
                    lining=floor_lin,
                    area_m2=floor_area,
                    height_m=None,
                    fallback_thickness_m=ft,
                    mats=mats,
                    spec=spec,
                    items_out=items_out,
                    castables_out=castables_out,
                    missing_out=missing_out,
                    seen_missing=seen_missing,
                )


def _arch_arc_length(span_m: float, rise_m: float, profile: str | None) -> float:
    if span_m <= 0.0:
        return 0.0
    if rise_m <= 0.0:
        return span_m
    half = 0.5 * span_m
    if profile == "catenary":
        curve = CatenaryCurve(span=span_m, height=rise_m)
        pts = [(-half + span_m * i / 32, curve.z(-half + span_m * i / 32)) for i in range(33)]
        return _polyline_length(pts)
    if profile == "pointed" and rise_m >= half - 1e-9:
        r = span_m / 4.0 + (rise_m * rise_m) / span_m
        alpha = math.atan2(rise_m, r - half)
        return 2.0 * r * alpha
    if profile == "stilted" and rise_m > half + 1e-9:
        return 2.0 * (rise_m - half) + math.pi * half
    if rise_m <= half + 1e-9:
        r = (half * half + rise_m * rise_m) / (2.0 * rise_m)
        half_theta = math.asin(min(1.0, half / r))
        return 2.0 * r * half_theta
    a = rise_m / (half * half)
    pts = [
        (-half + span_m * i / 32, rise_m - a * (-half + span_m * i / 32) ** 2) for i in range(33)
    ]
    return _polyline_length(pts)


def _roof_surface_area(
    rf: RoofSpec,
    rf_prev: SectionRoofPreview | None,
    covered: list[PlanChamberPreview],
) -> float | None:
    if not covered:
        return None
    base_area = sum(_polygon_area(ch.polygon) for ch in covered)
    x_span = max(ch.x_max for ch in covered) - min(ch.x_min for ch in covered)
    y_span = max((ch.y_max - ch.y_min) for ch in covered)

    if rf.form == "dome":
        if rf_prev is not None and len(rf_prev.intrados) >= 2 and x_span > 0.0:
            arc_len = _polyline_length(rf_prev.intrados)
            return base_area * max(1.0, arc_len / x_span)
        return base_area

    if rf.form == "vault":
        span = rf_prev.span_m if rf_prev is not None else None
        rise = rf_prev.rise_m if rf_prev is not None else _band_point(rf.rise)
        if span is not None and span > 0.0 and rise is not None and rise > 0.0:
            arc_len = _arch_arc_length(span, rise, rf.profile)
            if rf.spans == "along" or (
                rf.spans is None and len(covered) <= 1 and abs(span - x_span) < 1e-6
            ):
                run_len = y_span
            else:
                run_len = x_span
            if run_len > 0.0:
                return arc_len * run_len
        if rf_prev is not None and len(rf_prev.intrados) >= 2 and y_span > 0.0:
            return _polyline_length(rf_prev.intrados) * y_span
        return base_area if base_area > 0.0 else None

    if rf.form == "open":
        share = _band_positive(rf.cover_share) or 1.0
        return base_area * min(1.0, share) if base_area > 0.0 else None

    if rf_prev is not None and len(rf_prev.intrados) >= 2 and y_span > 0.0:
        return max(base_area, _polyline_length(rf_prev.intrados) * y_span)
    return base_area if base_area > 0.0 else None


def _process_roofs(
    spec: KilnSpec,
    ch_prev_map: Mapping[str, PlanChamberPreview],
    rf_prev_map: Mapping[str, SectionRoofPreview],
    mats: Mapping[str, Material],
    items_out: list[BomItem],
    castables_out: list[CastableItem],
    missing_out: list[MissingField],
    seen_missing: set[tuple[str, str]],
) -> None:
    all_chambers = list(ch_prev_map.values())
    for rf in spec.roofs:
        covered = [ch_prev_map[name] for name in rf.over if name in ch_prev_map]
        if not covered and not rf.over and len(all_chambers) == 1:
            covered = [all_chambers[0]]

        rf_prev = rf_prev_map.get(rf.name)
        cov_t = _band_positive(rf.cover_thickness)
        if rf.form == "open" and not rf.linings and cov_t is None:
            continue

        area = _roof_surface_area(rf, rf_prev, covered)
        if area is None or area <= 0.0:
            _add_missing(
                missing_out,
                seen_missing,
                f"{rf.name}.area",
                "roof surface area cannot be determined",
            )
            continue

        if rf.linings:
            for idx, lin in enumerate(rf.linings):
                prefix = rf.name if len(rf.linings) == 1 else f"{rf.name}.{lin.name or idx}"
                _emit_lining(
                    part_prefix=prefix,
                    lining=lin,
                    area_m2=area,
                    height_m=None,
                    fallback_thickness_m=cov_t,
                    mats=mats,
                    spec=spec,
                    items_out=items_out,
                    castables_out=castables_out,
                    missing_out=missing_out,
                    seen_missing=seen_missing,
                )
        elif cov_t is not None:
            cover_lin = LiningSpec(
                name="cover",
                faces=("roof",),
                z_from=None,
                z_to=None,
                total_thickness=Band(cov_t, cov_t, cov_t),
                layers=(),
                backing_by=None,
                backing_part=None,
            )
            _emit_lining(
                part_prefix=rf.name,
                lining=cover_lin,
                area_m2=area,
                height_m=None,
                fallback_thickness_m=cov_t,
                mats=mats,
                spec=spec,
                items_out=items_out,
                castables_out=castables_out,
                missing_out=missing_out,
                seen_missing=seen_missing,
            )


def _wall_length_and_height(
    w: WallSpec,
    ch_prev_map: Mapping[str, PlanChamberPreview],
) -> tuple[float | None, float | None]:
    x0, x1 = _band_point(w.x_from), _band_point(w.x_to)
    y0, y1 = _band_point(w.y_from), _band_point(w.y_to)
    length: float | None = None
    if x0 is not None and x1 is not None and y0 is not None and y1 is not None:
        dist = math.hypot(x1 - x0, y1 - y0)
        if dist > 0.0:
            length = dist
    elif x0 is not None and x1 is not None and abs(x1 - x0) > 0.0:
        length = abs(x1 - x0)
    elif y0 is not None and y1 is not None and abs(y1 - y0) > 0.0:
        length = abs(y1 - y0)
    else:
        for ch_name in w.between:
            if ch_name in ch_prev_map:
                ch_p = ch_prev_map[ch_name]
                if w.runs == "across":
                    length = ch_p.width_m
                elif w.runs == "along":
                    length = ch_p.length_m
                else:
                    length = ch_p.width_m or ch_p.length_m
                if length is not None and length > 0.0:
                    break

    zf = _band_point(w.z_foot) if w.z_foot is not None else _band_point(w.lining.z_from)
    zt = _band_point(w.z_top) if w.z_top is not None else _band_point(w.lining.z_to)
    height: float | None = None
    if zf is not None and zt is not None and zt > zf:
        height = zt - zf
    else:
        for ch_name in w.between:
            if ch_name in ch_prev_map:
                ch_p = ch_prev_map[ch_name]
                if ch_p.z_top is not None and ch_p.z_top > ch_p.z_floor:
                    height = ch_p.z_top - ch_p.z_floor
                    break
    return length, height


def _process_walls(
    spec: KilnSpec,
    ch_prev_map: Mapping[str, PlanChamberPreview],
    mats: Mapping[str, Material],
    items_out: list[BomItem],
    castables_out: list[CastableItem],
    missing_out: list[MissingField],
    seen_missing: set[tuple[str, str]],
) -> None:
    for w in spec.walls:
        length, height = _wall_length_and_height(w, ch_prev_map)
        if length is None or length <= 0.0 or height is None or height <= 0.0:
            _add_missing(
                missing_out,
                seen_missing,
                f"{w.name}.geometry",
                "separating wall length or height is not given",
            )
            continue
        _emit_lining(
            part_prefix=w.name,
            lining=w.lining,
            area_m2=length * height,
            height_m=height,
            fallback_thickness_m=_band_positive(w.thickness),
            mats=mats,
            spec=spec,
            items_out=items_out,
            castables_out=castables_out,
            missing_out=missing_out,
            seen_missing=seen_missing,
        )


def _bag_wall_dimensions(
    bw: BagWallSpec,
    bw_prev: BagWallPreview | None,
) -> tuple[float | None, float | None, float | None]:
    thick = _band_positive(bw.thickness)
    height = _band_positive(bw.height)
    if (
        height is None
        and bw_prev is not None
        and bw_prev.z_foot is not None
        and bw_prev.z_top is not None
        and bw_prev.z_top > bw_prev.z_foot
    ):
        height = bw_prev.z_top - bw_prev.z_foot

    length: float | None = None
    if bw.plan == "ring":
        rad = _band_positive(bw.radius)
        if rad is not None:
            length = 2.0 * math.pi * rad
    elif bw_prev is not None:
        dx = bw_prev.x_max - bw_prev.x_min
        dy = bw_prev.y_max - bw_prev.y_min
        if bw.runs == "across":
            length = dy if dy > 0.0 else None
            if thick is None and dx > 0.0:
                thick = dx
        elif bw.runs == "along":
            length = dx if dx > 0.0 else None
            if thick is None and dy > 0.0:
                thick = dy
        else:
            cand = max(dx, dy)
            length = cand if cand > 0.0 else None
    else:
        x0, x1 = _band_point(bw.x_from), _band_point(bw.x_to)
        y0, y1 = _band_point(bw.y_from), _band_point(bw.y_to)
        if x0 is not None and x1 is not None and abs(x1 - x0) > 0.0:
            length = abs(x1 - x0)
        elif y0 is not None and y1 is not None and abs(y1 - y0) > 0.0:
            length = abs(y1 - y0)
    return length, height, thick


def _process_bag_walls(
    spec: KilnSpec,
    bw_prev_map: Mapping[str, BagWallPreview],
    mats: Mapping[str, Material],
    items_out: list[BomItem],
    castables_out: list[CastableItem],
    missing_out: list[MissingField],
    seen_missing: set[tuple[str, str]],
) -> None:
    for bw in spec.bag_walls:
        length, height, thick = _bag_wall_dimensions(bw, bw_prev_map.get(bw.name))
        if length is None or height is None or thick is None:
            _add_missing(
                missing_out,
                seen_missing,
                f"{bw.name}.geometry",
                "bag wall length, height, or thickness is not given",
            )
            continue
        layer = LayerSpec(
            material=bw.material or "unspecified",
            library=bw.material if bw.material in mats else None,
            mix=None,
            thickness=Band(thick, thick, thick),
            role=bw.role or "bag-wall",
            bonded=None,
        )
        _emit_layer_item(
            part_label=bw.name,
            area_m2=length * height,
            thickness_m=thick,
            height_m=height,
            layer=layer,
            mats=mats,
            spec=spec,
            items_out=items_out,
            castables_out=castables_out,
            missing_out=missing_out,
            seen_missing=seen_missing,
        )


def _chimney_perimeter(chm_prev: ChimneyPreview | None) -> float | None:
    if chm_prev is None:
        return None
    if chm_prev.shape == "circle" and chm_prev.diameter_m is not None:
        return math.pi * chm_prev.diameter_m
    if chm_prev.width_m is not None and chm_prev.depth_m is not None:
        return 2.0 * (chm_prev.width_m + chm_prev.depth_m)
    if chm_prev.width_m is not None:
        return 4.0 * chm_prev.width_m
    if chm_prev.depth_m is not None:
        return 4.0 * chm_prev.depth_m
    return None


def _process_chimneys(
    spec: KilnSpec,
    chm_prev_map: Mapping[str, ChimneyPreview],
    mats: Mapping[str, Material],
    items_out: list[BomItem],
    castables_out: list[CastableItem],
    missing_out: list[MissingField],
    seen_missing: set[tuple[str, str]],
) -> None:
    for chm in spec.chimneys:
        if not chm.walls:
            continue
        chm_prev = chm_prev_map.get(chm.name)
        perim = _chimney_perimeter(chm_prev)
        height = chm_prev.height_m if chm_prev is not None else _band_positive(chm.height)
        if perim is None or perim <= 0.0 or height is None or height <= 0.0:
            _add_missing(
                missing_out,
                seen_missing,
                f"{chm.name}.geometry",
                "chimney perimeter or height is not given",
            )
            continue
        for idx, lin in enumerate(chm.walls):
            prefix = f"{chm.name}.walls.{lin.name or idx}"
            _emit_lining(
                part_prefix=prefix,
                lining=lin,
                area_m2=perim * height,
                height_m=height,
                fallback_thickness_m=None,
                mats=mats,
                spec=spec,
                items_out=items_out,
                castables_out=castables_out,
                missing_out=missing_out,
                seen_missing=seen_missing,
            )


def _aggregate_by_material(
    items: Sequence[BomItem],
    mats: Mapping[str, Material],
) -> tuple[BomMaterialTotal, ...]:
    grouped: dict[str, list[BomItem]] = {}
    for item in items:
        grouped.setdefault(item.material, []).append(item)

    totals: list[BomMaterialTotal] = []
    for mat_key, group in grouped.items():
        mat_obj = mats.get(mat_key)
        masses = [it.mass_kg for it in group if it.mass_kg is not None]
        totals.append(
            BomMaterialTotal(
                material=mat_key,
                material_name=mat_obj.name if mat_obj is not None else None,
                material_kind=group[0].material_kind,
                area_m2=sum(it.area_m2 for it in group),
                volume_m3=sum(it.volume_m3 for it in group),
                net_bricks=sum(it.net_bricks for it in group),
                bricks_with_waste=sum(it.bricks_with_waste for it in group),
                mass_kg=sum(masses) if masses else None,
            )
        )
    return tuple(totals)


def _build_steps(
    items: Sequence[BomItem],
    castables: Sequence[CastableItem],
    total_bricks: int,
    total_bricks_with_waste: int,
    total_volume_m3: float,
    total_mass_kg: float,
) -> tuple[Step, ...]:
    steps: list[Step] = [
        Step(
            name="Standard brick allowance",
            value=f"{total_bricks} net -> {total_bricks_with_waste} with 10% waste",
            formula="N_net = ceil(V / (0.2286 * 0.1143 * 0.0635)); N_waste = ceil(1.10 * N_net)",
            inputs={
                "brick_size": "228.6 x 114.3 x 63.5 mm (9 x 4.5 x 2.5 in)",
                "waste_factor": f"{WASTE_FACTOR:.2f}",
                "masonry_items": str(sum(1 for it in items if it.net_bricks > 0)),
            },
            reference="Olsen, The Kiln Book, pp. 19-20",
        ),
        Step(
            name="Total lining volume & mass",
            value=f"{total_volume_m3:.4f} m^3, {total_mass_kg:.1f} kg",
            formula="V = sum(A_i * t_i); M = sum(rho_i * V_i)",
            inputs={"line_items": str(len(items))},
            reference="kilndesigner.library.materials()",
        ),
    ]
    total_rolls = sum(it.fibre_rolls for it in items if it.fibre_rolls is not None)
    if total_rolls > 0:
        steps.append(
            Step(
                name="Ceramic fibre roll count",
                value=f"{total_rolls} roll(s)",
                formula="rolls = sum(ceil(A_i / (7.2 * 0.61)))",
                inputs={"roll_area_m2": f"{FIBRE_ROLL_AREA_M2:.3f}"},
                reference="Standard 24 in x 25 ft ceramic fibre blanket roll",
            )
        )
    if castables:
        total_dry = sum(c.dry_mass_kg for c in castables)
        total_bags = sum(c.bags_25kg for c in castables)
        total_w_lo = sum(c.water_liters_lo for c in castables)
        total_w_hi = sum(c.water_liters_hi for c in castables)
        steps.append(
            Step(
                name="Castable batch summary",
                value=(
                    f"{total_dry:.1f} kg dry ({total_bags} x 25 kg bags), "
                    f"water {total_w_lo:.1f}-{total_w_hi:.1f} L"
                ),
                formula=(
                    "M_dry = material_required * V; bags = ceil(M_dry / 25); "
                    "W = [0.15, 0.20] * M_dry"
                ),
                inputs={"castable_items": str(len(castables))},
                reference="kilndesigner.library.materials() / ingredients.py",
            )
        )
    return tuple(steps)


def bom_from_spec(spec: KilnSpec, preview: GeometryPreview | None = None) -> V2Bom:
    """Compute a complete Bill of Materials & Castable Batch Sheet from a ``KilnSpec``."""
    mats = materials()
    geom = preview if preview is not None else geometry_preview_from_spec(spec)

    missing_out: list[MissingField] = []
    seen_missing: set[tuple[str, str]] = set()
    for m in spec.missing:
        _add_missing(missing_out, seen_missing, m.path, m.reason)

    ch_prev_map = {ch.name: ch for ch in geom.chambers}
    rf_prev_map = {rf.name: rf for rf in geom.roofs}
    bw_prev_map = {bw.name: bw for bw in geom.bag_walls}
    chm_prev_map = {chm.name: chm for chm in geom.chimneys}

    items_out: list[BomItem] = []
    castables_out: list[CastableItem] = []

    _process_chambers(spec, ch_prev_map, mats, items_out, castables_out, missing_out, seen_missing)
    _process_roofs(
        spec, ch_prev_map, rf_prev_map, mats, items_out, castables_out, missing_out, seen_missing
    )
    _process_walls(spec, ch_prev_map, mats, items_out, castables_out, missing_out, seen_missing)
    _process_bag_walls(spec, bw_prev_map, mats, items_out, castables_out, missing_out, seen_missing)
    _process_chimneys(spec, chm_prev_map, mats, items_out, castables_out, missing_out, seen_missing)

    items = tuple(items_out)
    castables = tuple(castables_out)
    totals_by_material = _aggregate_by_material(items, mats)

    total_bricks = sum(it.net_bricks for it in items)
    total_bricks_with_waste = sum(it.bricks_with_waste for it in items)
    total_volume_m3 = sum(it.volume_m3 for it in items)
    total_mass_kg = sum(it.mass_kg for it in items if it.mass_kg is not None)

    steps = _build_steps(
        items, castables, total_bricks, total_bricks_with_waste, total_volume_m3, total_mass_kg
    )

    return V2Bom(
        id=spec.id,
        name=spec.name,
        items=items,
        totals_by_material=totals_by_material,
        castables=castables,
        total_bricks=total_bricks,
        total_bricks_with_waste=total_bricks_with_waste,
        total_mass_kg=total_mass_kg,
        total_volume_m3=total_volume_m3,
        steps=steps,
        missing=tuple(missing_out),
    )


__all__ = [
    "BRICK_HEIGHT_M",
    "BRICK_LENGTH_M",
    "BRICK_VOLUME_M3",
    "BRICK_WIDTH_M",
    "FIBRE_BOARD_AREA_M2",
    "FIBRE_ROLL_AREA_M2",
    "WASTE_FACTOR",
    "BomItem",
    "BomMaterialTotal",
    "CastableItem",
    "V2Bom",
    "bom_from_spec",
]
