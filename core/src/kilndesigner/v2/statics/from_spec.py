"""Direct adapter from ADR 0018 ``KilnSpec`` to ``v2/statics`` rigid-block limit analysis.

Replaces the v1 ``kilndesigner.model.Kiln`` boundary for ``v2/statics`` without importing
``kilndesigner.model``. Geometry bands, lining layers, restraints, and material properties are
resolved from ``KilnSpec`` and ``sources.py``; missing or unbounded geometry or unmapped library
materials produce an honest ``KilnStatics(..., missing=...)`` refusal rather than fabricated
numbers (ADR 0009, ADR 0017, ADR 0018).
"""

from __future__ import annotations

import bisect
import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass, replace
from functools import cache
from typing import Any, Literal

import numpy as np
from scipy import sparse
from scipy.optimize import linprog

from kilndesigner.ingredients import WATER_DENSITY
from kilndesigner.ingredients import ingredients as castable_ingredients
from kilndesigner.library import materials
from kilndesigner.outline import Arc, Line, Outline, half_width, moved, rectangle, regular_polygon
from kilndesigner.units import Q_, parse_quantity, si
from kilndesigner.v2.castables import (
    CastableError,
    CastableRecipe,
    model_castable_mix,
    studio_recipes,
)
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.hot import FaceThermalProfile
from kilndesigner.v2.spec import (
    Band,
    CastableMixSpec,
    ChamberSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    RoofSpec,
    SpringingSpec,
    WallSpec,
)
from kilndesigner.v2.statics import arch, dome, rigid, sources
from kilndesigner.v2.statics.types import ON_STAND_IN, STATES, G, KilnStatics
from kilndesigner.working import Step

_BUTTRESS_RESTRAINTS = frozenset(
    {"buttresses", "battered-walls", "earth", "hillside", "bracing", "mortared-masonry"}
)
_CIRCULAR_PROFILES = frozenset({"circular-segment", "semicircle", "stilted"})
_SAIL_STRIPS = 16
_CROSS_SLICES = 9
_CROSS_CREASE = 1.2
_CROSS_SAMPLES = 12
_CROSS_END = "wall"


@cache
def _known_materials() -> frozenset[str]:
    return frozenset(materials())


@dataclass(frozen=True)
class _LayerData:
    material_id: str
    thickness: float
    density: float


@dataclass(frozen=True)
class _RoofLining:
    ring_material: str
    ring_thickness: float
    ring_density: float
    overburden: tuple[arch.Overburden, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class _WallLining:
    thickness: float
    density: float
    materials: tuple[str, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class _RowChamber:
    chamber: ChamberSpec
    roof: RoofSpec
    span: float
    rise: float
    z_floor: float
    z_spring: float
    lining: _RoofLining
    held: str


def _springing_tokens(springings: Sequence[SpringingSpec]) -> set[str]:
    tokens: set[str] = set()
    for sp in springings:
        tokens.add(sp.name)
        if sp.face is not None:
            tokens.add(sp.face)
    return tokens


def _infer_vault_spans(rf: RoofSpec) -> str | None:
    if rf.spans is not None:
        return rf.spans
    tokens = _springing_tokens(rf.springings)
    has_lr = {"left", "right"} <= tokens
    has_fb = {"front", "back"} <= tokens
    if has_lr and not has_fb:
        return "across"
    if has_fb and not has_lr:
        return "along"
    if has_lr and has_fb:
        return None
    if rf.stations:
        has_x = all(st.x is not None for st in rf.stations)
        st_lr = all({"left", "right"} <= _springing_tokens(st.springings) for st in rf.stations)
        if has_x and st_lr:
            return "across"
    return None


def statics_from_spec(
    spec: KilnSpec,
    *,
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
    allow_flat_roof: bool = False,
) -> KilnStatics:
    """Run ``v2/statics`` directly on a read-only ``KilnSpec`` (cold and hot).

    When ``profiles`` is supplied (e.g. from ``kilndesigner.v2.hot.hot_profiles``), matching
    roof/wall faces use through-thickness thermal expansion (``sources.profile_growth``) and
    cooler-backing crushing limits (``sources.profile_crushing_limit``) instead of uniform
    hot-face assumptions.

    When ``material_map`` is supplied, layers with ``library is None`` resolve through
    ``material_map`` (matching ``"<part>.<lining>.<idx>"`` or ``layer.material``, exact or
    ``.strip().lower()``) to a validated library material ID. Default ``None`` enforces strict
    ``library``/``mix``-only resolution (ADR 0018).

    When ``allow_flat_roof`` is True, flat/suspended roofs evaluate vertical wall self-weight
    crushing cold and hot instead of refusing unmodelled fibre hangers.
    """
    roofs, err = _primary_roofs(spec)
    if err is not None:
        return _refused("no roof", err)

    missing_form = next((rf for rf in roofs if rf.form is None), None)
    if missing_form is not None:
        return _refused(
            "unknown roof",
            f"roof {missing_form.name!r} has no resolved form (not given or open conflict)",
        )

    if any(rf.crosses is not None for rf in roofs):
        return _crossing_vault(spec, roofs, profiles, material_map)

    if all(rf.form == "flat" for rf in roofs):
        if not allow_flat_roof:
            return _refused(
                "flat roof",
                "a flat roof here is fibre hung in a steel frame or a slab: not masonry the limit "
                "analysis takes; fibre anchoring is left out of v2 (ADR 0017)",
            )
        return _flat_roof_statics(spec, roofs[0], profiles, material_map)

    if all(rf.form == "open" for rf in roofs):
        return _open_top(spec, roofs[0], profiles, material_map)

    if allow_flat_roof and all(rf.form in ("flat", "open") for rf in roofs):
        return _flat_roof_statics(spec, roofs[0], profiles, material_map)

    if allow_flat_roof and any(rf.form in ("flat", "open") for rf in roofs):
        roofs = [rf for rf in roofs if rf.form not in ("flat", "open")]

    if any(rf.form == "dome" for rf in roofs):
        return _dome(spec, [rf for rf in roofs if rf.form == "dome"], profiles, material_map)

    vaults = [rf for rf in roofs if rf.form == "vault"]
    if not vaults:
        forms = ", ".join(sorted({str(rf.form) for rf in roofs}))
        return _refused("unknown roof", f"unsupported roof form(s): {forms}")

    if any(rf.profile == "catenary" for rf in vaults):
        if len(vaults) > 1:
            return _refused(
                "catenary arch", "multiple catenary vaults in one spec are not modelled together"
            )
        return _catenary(spec, vaults[0], profiles, material_map)

    vaults = [
        rf if rf.spans is not None else replace(rf, spans=_infer_vault_spans(rf)) for rf in vaults
    ]
    unspanned = next((rf for rf in vaults if rf.spans not in ("across", "along")), None)
    if unspanned is not None:
        return _refused(
            "sprung arch",
            f"vault {unspanned.name!r} span direction ('across' or 'along') is not given",
        )

    across = [rf for rf in vaults if rf.spans == "across"]
    along = [rf for rf in vaults if rf.spans == "along"]
    if across and not along:
        return _across_vaults(spec, across, profiles, material_map)
    if along and not across:
        return _row_vaults(spec, along, profiles, material_map)
    return _mixed_vaults(spec, across, along, profiles, material_map)


def _collapse_bands(obj: Any, corner: Literal["lo", "hi"]) -> Any:
    if isinstance(obj, Band):
        if math.isfinite(obj.lo) and math.isfinite(obj.hi):
            val = obj.lo if corner == "lo" else obj.hi
            return Band(val, val, val)
        return obj
    if is_dataclass(obj) and not isinstance(obj, type):
        return replace(
            obj,
            **{
                f.name: _collapse_bands(getattr(obj, f.name), corner) for f in fields(obj) if f.init
            },
        )
    if isinstance(obj, tuple):
        return tuple(_collapse_bands(item, corner) for item in obj)
    return obj


def statics_band_from_spec(
    spec: KilnSpec,
    *,
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
    allow_flat_roof: bool = False,
) -> dict[str, KilnStatics]:
    """Evaluate ``statics_from_spec`` at the ``"lo"``, ``"point"``, and ``"hi"`` band corners."""
    return {
        "lo": statics_from_spec(
            _collapse_bands(spec, "lo"),
            profiles=profiles,
            material_map=material_map,
            allow_flat_roof=allow_flat_roof,
        ),
        "point": statics_from_spec(
            spec,
            profiles=profiles,
            material_map=material_map,
            allow_flat_roof=allow_flat_roof,
        ),
        "hi": statics_from_spec(
            _collapse_bands(spec, "hi"),
            profiles=profiles,
            material_map=material_map,
            allow_flat_roof=allow_flat_roof,
        ),
    }


def _refused(kind: str, why: str) -> KilnStatics:
    return KilnStatics(
        kind,
        dict.fromkeys(STATES),
        missing=why,
        steps=(Step(name="Not modelled", value=why),),
    )


def _primary_roofs(spec: KilnSpec) -> tuple[list[RoofSpec], str | None]:
    if not spec.roofs:
        return [], "the spec has no roofs"
    non_sub = [rf for rf in spec.roofs if rf.form != "floor-above"]
    if not non_sub:
        return [], "only floor-above sub-chamber roofs are present"
    within_chambers = {ch.name for ch in spec.chambers if ch.within}
    outer = [rf for rf in non_sub if not rf.over or any(p not in within_chambers for p in rf.over)]
    return (outer or non_sub), None


def _finite_band(
    band: Band | None, label: str, *, positive: bool = True, signed: bool = False
) -> tuple[float | None, str | None]:
    if band is None:
        return None, f"{label} is not given"
    if not (math.isfinite(band.lo) and math.isfinite(band.hi) and math.isfinite(band.point)):
        return None, f"{label} has an unbounded/open band"
    if positive and (band.lo <= 0.0 or band.point <= 0.0):
        return None, f"{label} must be positive (got lo={band.lo:g})"
    if not positive and not signed and band.point < 0.0:
        return None, f"{label} must be non-negative (got {band.point:g})"
    return band.point, None


def _lookup_material_map(
    material_map: Mapping[str, str],
    layer: LayerSpec,
    layer_path: str | None = None,
) -> str | None:
    norm_map = {k.strip().lower(): v for k, v in material_map.items()}
    candidates: list[str] = []
    if layer_path is not None:
        candidates.append(layer_path)
    if layer.material.strip():
        candidates.append(layer.material)
    for key in candidates:
        if key in material_map:
            return material_map[key]
        norm = key.strip().lower()
        if norm in norm_map:
            return norm_map[norm]
    return None


def _material_id(
    layer: LayerSpec,
    material_map: Mapping[str, str] | None = None,
    layer_path: str | None = None,
) -> str | None:
    known = _known_materials()
    if layer.library is not None:
        return layer.library if layer.library in known else None
    if layer.material in known:
        return layer.material
    if material_map is not None:
        mapped = _lookup_material_map(material_map, layer, layer_path)
        if mapped is not None and mapped in known:
            return mapped
    return None


def _castable_mixes(spec: KilnSpec | None) -> dict[str, Any]:
    raw = getattr(spec, "castables", None) if spec is not None else None
    if raw is None:
        return {}
    if isinstance(raw, Mapping):
        return {str(k): v for k, v in raw.items()}
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        return {str(m.id): m for m in raw if hasattr(m, "id")}
    return {}


def _resolve_mix_density(mix_obj: Any, mix_id: str) -> tuple[float | None, str | None]:
    if isinstance(mix_obj, CastableMixSpec):
        if mix_obj.measured is not None and mix_obj.measured.fired_density is not None:
            return _finite_band(
                mix_obj.measured.fired_density, f"castable mix {mix_id!r} fired density"
            )
        try:
            modeled = model_castable_mix(CastableRecipe.from_spec(mix_obj))
        except CastableError as exc:
            return None, str(exc)
        return modeled.fired_density_kg_m3, None
    measured = getattr(mix_obj, "measured", None)
    if measured is not None and getattr(measured, "fired_density", None) is not None:
        return float(si(measured.fired_density, "kg/m**3")), None
    direct = getattr(mix_obj, "fired_density", None)
    if isinstance(direct, Band):
        return _finite_band(direct, f"castable mix {mix_id!r} fired density")
    if isinstance(direct, (int, float)):
        if not math.isfinite(direct) or direct <= 0.0:
            return None, f"castable mix {mix_id!r} fired density must be positive"
        return float(direct), None
    parts = getattr(mix_obj, "ingredients", None)
    water_q = getattr(mix_obj, "water", None)
    if not parts or water_q is None:
        return None, f"castable mix {mix_id!r} has no recipe or measured fired density"
    lib = castable_ingredients()
    solid_vol = 0.0
    fired_mass = 0.0
    for p in parts:
        ing_id = p.ingredient
        if ing_id not in lib:
            return None, f"castable mix {mix_id!r} references unknown ingredient {ing_id!r}"
        ing = lib[ing_id]
        m = float(si(p.mass, "kg"))
        if p.density is not None:
            d = float(si(p.density, "kg/m**3"))
        elif ing.density is not None:
            d = float(si(parse_quantity(ing.density), "kg/m**3"))
        else:
            return None, f"castable mix {mix_id!r} ingredient {ing_id!r} has no particle density"
        solid_vol += m / d
        fired_mass += m * (1.0 - ing.loi)
    water = float(si(water_q, "kg"))
    air = float(getattr(mix_obj, "foam", None) or 0.0) / 100.0
    if air < 0.0 or air >= 1.0:
        return None, f"castable mix {mix_id!r} foam share must be in [0, 100) %"
    cast_vol = (solid_vol + water / WATER_DENSITY) / (1.0 - air)
    shrink = (
        float((getattr(measured, "linear_shrinkage", None) or 0.0) / 100.0) if measured else 0.0
    )
    fired_vol = cast_vol * (1.0 - shrink) ** 3
    if fired_vol <= 0.0:
        return None, f"castable mix {mix_id!r} produces non-positive fired volume"
    return fired_mass / fired_vol, None


def _resolve_layer_material(
    layer: LayerSpec,
    spec: KilnSpec | None,
    label: str,
    material_map: Mapping[str, str] | None = None,
    layer_path: str | None = None,
) -> tuple[str | None, float | None, str | None]:
    if layer.library is None and material_map is not None:
        mapped = _lookup_material_map(material_map, layer, layer_path)
        if mapped is not None:
            if mapped not in _known_materials():
                return (
                    None,
                    None,
                    f"{label} mapped material {mapped!r} is not a known library material",
                )
            return mapped, sources.density(mapped), None
    if layer.mix is not None and layer.library is None:
        mixes = _castable_mixes(spec)
        if layer.mix in mixes:
            rho, err = _resolve_mix_density(mixes[layer.mix], layer.mix)
            if err is not None:
                return None, None, err
            assert rho is not None
            return f"mix:{layer.mix}", rho, None
        preset = studio_recipes().get(layer.mix)
        if preset is not None:
            return f"mix:{layer.mix}", model_castable_mix(preset).fired_density_kg_m3, None
        return None, None, f"{label} mix ({layer.mix!r}) is not defined on spec.castables"
    mat_id = _material_id(layer, material_map, layer_path)
    if mat_id is not None:
        return mat_id, sources.density(mat_id), None
    if layer.mix is not None:
        mixes = _castable_mixes(spec)
        if layer.mix in mixes:
            rho, err = _resolve_mix_density(mixes[layer.mix], layer.mix)
            if err is not None:
                return None, None, err
            assert rho is not None
            return f"mix:{layer.mix}", rho, None
        preset = studio_recipes().get(layer.mix)
        if preset is not None:
            return f"mix:{layer.mix}", model_castable_mix(preset).fired_density_kg_m3, None
        return None, None, f"{label} mix ({layer.mix!r}) is not defined on spec.castables"
    return None, None, None


def _resolve_chamber(spec: KilnSpec, rf: RoofSpec) -> tuple[ChamberSpec | None, str | None]:
    if not rf.over:
        if len(spec.chambers) == 1:
            return spec.chambers[0], None
        return None, f"roof {rf.name!r} does not name the chamber it covers"
    by_name = {ch.name: ch for ch in spec.chambers}
    for name in rf.over:
        if name in by_name:
            return by_name[name], None
    return None, f"roof {rf.name!r} references unknown chamber(s): {', '.join(rf.over)}"


def _extract_roof_lining(
    rf: RoofSpec,
    spec: KilnSpec | None = None,
    material_map: Mapping[str, str] | None = None,
) -> tuple[_RoofLining | None, str | None]:
    indexed = [
        (f"{rf.name}.{lin.name}.{i}", la) for lin in rf.linings for i, la in enumerate(lin.layers)
    ]
    if not indexed:
        return None, f"roof {rf.name!r} has no lining layers"

    if any(la.role == "ring" for _, la in indexed):
        acting = [(p, la) for p, la in indexed if la.role == "ring"]
        over = [(p, la) for p, la in indexed if la.role != "ring"]
    else:
        acting = [indexed[0]]
        for item in indexed[1:]:
            if item[1].bonded is True:
                acting.append(item)
            else:
                break
        over = indexed[len(acting) :]

    acting_data: list[_LayerData] = []
    for idx, (layer_path, la) in enumerate(acting):
        label = f"roof {rf.name!r} acting layer {idx + 1}"
        mat_id, rho, mat_err = _resolve_layer_material(
            la, spec, label, material_map=material_map, layer_path=layer_path
        )
        if mat_err is not None:
            return None, mat_err
        if mat_id is None:
            desc = la.material or "not given"
            return (
                None,
                f"{label} material ({desc}) is not mapped to a library material",
            )
        assert rho is not None
        thick, err = _finite_band(la.thickness, f"roof {rf.name!r} ring thickness")
        if err is not None:
            return None, err
        assert thick is not None
        acting_data.append(_LayerData(mat_id, thick, rho))

    if len({d.material_id for d in acting_data}) > 1:
        return None, f"roof {rf.name!r} acting ring has bonded layers of different materials"

    overburden: list[arch.Overburden] = []
    notes: list[str] = []
    for layer_path, la in over:
        if la.thickness is None:
            notes.append(f"outer layer ({la.material or 'unnamed'}) thickness unprinted, left out")
            continue
        thick, err = _finite_band(la.thickness, f"roof {rf.name!r} outer layer thickness")
        if err is not None:
            return None, err
        assert thick is not None
        label = f"roof {rf.name!r} outer layer"
        mat_id, rho, mat_err = _resolve_layer_material(
            la, spec, label, material_map=material_map, layer_path=layer_path
        )
        if mat_err is not None:
            return None, mat_err
        if mat_id is None:
            return (
                None,
                f"{label} material ({la.material or 'not given'}) has "
                "thickness but is not mapped to a library material",
            )
        assert rho is not None
        overburden.append(arch.Overburden(thick, rho))

    ring_mat = acting_data[0].material_id
    return (
        _RoofLining(
            ring_mat,
            sum(d.thickness for d in acting_data),
            acting_data[0].density,
            tuple(overburden),
            tuple(notes),
        ),
        None,
    )


def _extract_lining_layers(
    lining: LiningSpec,
    label: str,
    spec: KilnSpec | None = None,
    material_map: Mapping[str, str] | None = None,
    part_name: str | None = None,
) -> tuple[list[_LayerData], list[str], str | None]:
    if not lining.layers:
        return [], [], f"{label} has no layers"
    resolved: list[_LayerData] = []
    notes: list[str] = []
    for idx, la in enumerate(lining.layers):
        layer_path = f"{part_name}.{lining.name}.{idx}" if part_name is not None else None
        mat_id, rho, mat_err = _resolve_layer_material(
            la, spec, label, material_map=material_map, layer_path=layer_path
        )
        if mat_err is not None:
            return [], [], mat_err
        if mat_id is None and idx == 0:
            desc = la.material or "not given"
            return (
                [],
                [],
                f"{label} primary layer material ({desc}) is not mapped to a library material",
            )
        if mat_id is None:
            notes.append(f"{label} outer layer ({la.material or 'unnamed'}) unmapped, left out")
            continue
        assert rho is not None
        if la.thickness is None:
            if idx == 0:
                return [], [], f"{label} thickness is not given"
            notes.append(f"{label} outer layer ({mat_id}) thickness unprinted, left out")
            continue
        thick, err = _finite_band(la.thickness, f"{label} thickness")
        if err is not None:
            return [], [], err
        assert thick is not None
        resolved.append(_LayerData(mat_id, thick, rho))
    return resolved, notes, None


def _extract_wall_lining(
    ch: ChamberSpec,
    faces: tuple[str, ...],
    spec: KilnSpec | None = None,
    material_map: Mapping[str, str] | None = None,
) -> tuple[_WallLining | None, str | None]:
    matching = [
        w for w in ch.walls if not w.faces or "all" in w.faces or any(f in w.faces for f in faces)
    ]
    if not matching:
        return None, f"chamber {ch.name!r} has no wall lining for {', '.join(faces)}"

    last_err: str | None = None
    for w in matching:
        resolved, notes, err = _extract_lining_layers(
            w,
            f"chamber {ch.name!r} wall {w.name!r}",
            spec,
            material_map=material_map,
            part_name=ch.name,
        )
        if err is not None:
            last_err = err
            continue
        total_t = sum(d.thickness for d in resolved)
        mean_rho = sum(d.density * d.thickness for d in resolved) / total_t
        return (
            _WallLining(total_t, mean_rho, tuple(d.material_id for d in resolved), tuple(notes)),
            None,
        )

    return None, last_err


def _restraint_kind(spec: KilnSpec, rf: RoofSpec, ch: ChamberSpec, height: float) -> str:
    if height <= 1e-6:
        return "none"
    relevant = [
        re
        for re in spec.restraints
        if not re.holds
        or any(h == rf.name or h == ch.name or h.startswith(f"{ch.name}.") for h in re.holds)
    ]
    if any(re.by in _BUTTRESS_RESTRAINTS for re in relevant):
        return "buttress"
    if any(w.backing_by in ("earth", "ground", "hillside") for w in ch.walls):
        return "buttress"
    return "frame"


def _springing_pair_heights(
    spec: KilnSpec,
    rf: RoofSpec,
    ch: ChamberSpec,
    z_floor: float,
    springings: Sequence[SpringingSpec],
    ends: tuple[str, str] | tuple[()],
    label: str,
) -> tuple[tuple[float, float] | None, str | None]:
    if springings:
        zs: list[float] = []
        for sp in springings:
            z_val, sp_err = _finite_band(
                sp.z, f"{label} springing {sp.name!r} level", positive=False
            )
            if sp_err is not None:
                return None, sp_err
            assert z_val is not None
            if z_val - z_floor < -1e-6:
                return None, f"{label} springing is below chamber {ch.name!r} floor"
            zs.append(z_val)
        z_min, z_max = min(zs), max(zs)
        if z_max - z_min <= 1e-9:
            h = max(0.0, zs[0] - z_floor)
            return (h, h), None
        if ends and len(springings) == 2:
            by_end: dict[str, float] = {}
            for sp, z_val in zip(springings, zs, strict=True):
                if sp.name in ends:
                    by_end[sp.name] = z_val
                elif sp.face in ends:
                    by_end[sp.face] = z_val
            if set(by_end) == set(ends):
                return (
                    max(0.0, by_end[ends[0]] - z_floor),
                    max(0.0, by_end[ends[1]] - z_floor),
                ), None
        if z_max - z_min <= 1e-3:
            h = max(0.0, zs[0] - z_floor)
            return (h, h), None
        return None, f"{label} has uneven springings ({z_min:.3f} to {z_max:.3f} m)"

    h_band = spec.chamber_height(ch.name)
    height, h_err = _finite_band(h_band, f"chamber {ch.name!r} wall height", positive=False)
    if h_err is not None:
        return None, h_err
    assert height is not None
    return (height, height), None


def _springing_height(
    spec: KilnSpec, rf: RoofSpec, ch: ChamberSpec
) -> tuple[float | None, float | None, str | None]:
    z_floor, err = _finite_band(ch.z_floor, f"chamber {ch.name!r} floor level", positive=False)
    if err is not None:
        return None, None, err
    assert z_floor is not None
    pair, sp_err = _springing_pair_heights(
        spec, rf, ch, z_floor, rf.springings, (), f"roof {rf.name!r}"
    )
    if sp_err is not None:
        return None, None, sp_err
    assert pair is not None
    return z_floor, pair[0], None


def _uneven_crown_height(
    rf: RoofSpec,
    z_floor: float,
    h_left: float,
    h_right: float,
    ends: tuple[str, str],
    *,
    rise_band: Band | None = None,
    z_crown_band: Band | None = None,
    label_prefix: str = "",
) -> tuple[float | None, str | None]:
    prefix = label_prefix or f"roof {rf.name!r}"
    zc_b = z_crown_band if z_crown_band is not None else rf.z_crown
    rb = rise_band if rise_band is not None else rf.rise
    if zc_b is not None:
        zc, err = _finite_band(zc_b, f"{prefix} crown level", positive=False)
        if err is not None:
            return None, err
        assert zc is not None
        h_crown = zc - z_floor
    elif rb is not None and rf.rise_from in ends:
        r_val, err = _finite_band(rb, f"{prefix} rise")
        if err is not None:
            return None, err
        assert r_val is not None
        h_ref = h_left if rf.rise_from == ends[0] else h_right
        h_crown = h_ref + r_val
    elif rb is not None:
        z_lo = z_floor + min(h_left, h_right)
        z_hi = z_floor + max(h_left, h_right)
        return (
            None,
            f"{prefix} has uneven springings ({z_lo:.3f} to {z_hi:.3f} m) "
            "without z_crown or rise_from",
        )
    else:
        return None, f"{prefix} crown level is not given"

    if h_crown <= max(h_left, h_right) + 1e-9:
        zc_abs = z_floor + h_crown
        return (
            None,
            f"{prefix} crown ({zc_abs:.3f} m) is not above both springings "
            f"({z_floor + h_left:.3f} m, {z_floor + h_right:.3f} m)",
        )
    return h_crown, None


def _solve_uneven_circular_arc(
    span: float, a: float, b: float
) -> tuple[tuple[float, float, float, float] | None, str | None]:
    """Solve circular arc through (-S/2, -a), (+S/2, -b) with horizontal tangent at crown."""
    r_min = max(a, b)

    def arc_span(r: float) -> float:
        return math.sqrt(max(2.0 * r * a - a * a, 0.0)) + math.sqrt(max(2.0 * r * b - b * b, 0.0))

    s_min = arc_span(r_min)
    if s_min > span + 1e-9:
        return (
            None,
            f"uneven circular arch crown exceeds span {span:.3f} m "
            f"(min circular span {s_min:.3f} m)",
        )
    if abs(s_min - span) <= 1e-9:
        r = r_min
    else:
        lo = r_min
        hi = r_min * 2.0
        while arc_span(hi) < span:
            hi *= 2.0
        for _ in range(80):
            mid = 0.5 * (lo + hi)
            if arc_span(mid) < span:
                lo = mid
            else:
                hi = mid
        r = 0.5 * (lo + hi)
    u_crown = math.sqrt(max(2.0 * r * a - a * a, 0.0)) - span / 2.0
    psi_left = math.asin(min(1.0, max(0.0, (u_crown + span / 2.0) / r)))
    psi_right = math.asin(min(1.0, max(0.0, (span / 2.0 - u_crown) / r)))
    return (r, u_crown, psi_left, psi_right), None


def _check_crown_position(
    rf: RoofSpec,
    ch: ChamberSpec,
    span: float,
    spans: str,
    u_crown: float,
    label_prefix: str = "",
) -> str | None:
    crown_band = rf.x_crown if spans == "along" else rf.y_crown
    if crown_band is None:
        return None
    prefix = label_prefix or f"roof {rf.name!r}"
    pos, err = _finite_band(crown_band, f"{prefix} crown position", positive=False, signed=True)
    if err is not None:
        return err
    assert pos is not None
    if spans == "across":
        mid = (
            ch.y_centre.point
            if (ch.y_centre is not None and math.isfinite(ch.y_centre.point))
            else 0.0
        )
    elif ch.x_from is not None and math.isfinite(ch.x_from.point):
        mid = ch.x_from.point + span / 2.0
    elif ch.x_centre is not None and math.isfinite(ch.x_centre.point):
        mid = ch.x_centre.point
    else:
        return None
    u_spec = pos - mid
    if abs(u_spec - u_crown) > max(1e-3, 1e-3 * span):
        return (
            f"{prefix} crown position ({pos:.3f} m) does not match circular arc "
            f"crown ({mid + u_crown:.3f} m)"
        )
    return None


def _arch_rise(
    rf: RoofSpec,
    z_floor: float,
    height: float,
    *,
    rise_band: Band | None = None,
    z_crown_band: Band | None = None,
    label_prefix: str = "",
) -> tuple[float | None, str | None]:
    prefix = label_prefix or f"roof {rf.name!r}"
    rb = rise_band if rise_band is not None else rf.rise
    if rb is not None:
        return _finite_band(rb, f"{prefix} rise")
    zc_b = z_crown_band if z_crown_band is not None else rf.z_crown
    if zc_b is not None:
        zc, err = _finite_band(zc_b, f"{prefix} crown level", positive=False)
        if err is not None:
            return None, err
        assert zc is not None
        rise = zc - (z_floor + height)
        if rise <= 0.0:
            return None, f"{prefix} crown ({zc:.3f} m) is not above springline"
        return rise, None
    return None, f"{prefix} rise is not given"


def _crushing_of(material_id: str) -> sources.Sourced | None:
    if material_id not in _known_materials():
        return None
    return sources.crushing(material_id)


def _growth_of(material_id: str) -> tuple[float, float, sources.Sourced] | None:
    if material_id not in _known_materials():
        return None
    return sources.growth(material_id)


def _wall_crushing(wall_mats: tuple[str, ...]) -> float | None:
    vals = [c.value for m in wall_mats if (c := _crushing_of(m)) is not None]
    return min(vals) if vals else None


def _profile_weights(prof: FaceThermalProfile) -> tuple[float, ...] | None:
    if len(prof.layer_thicknesses_m) == len(prof.node_temps_k):
        return prof.layer_thicknesses_m
    return None


def _match_profile(
    profiles: Mapping[str, FaceThermalProfile] | None, names: Sequence[str]
) -> FaceThermalProfile | None:
    if not profiles:
        return None
    for name in names:
        if name in profiles:
            return profiles[name]
    return None


def _match_wall_profiles(
    profiles: Mapping[str, FaceThermalProfile] | None, faces: Sequence[str]
) -> dict[str, FaceThermalProfile]:
    if not profiles:
        return {}
    matched = {f: profiles[f] for f in faces if f in profiles}
    if not matched and "wall" in profiles:
        return {"wall": profiles["wall"]}
    return matched


def _profile_steps(prof: FaceThermalProfile | None, *extra: Step | None) -> tuple[Step, ...]:
    out: list[Step] = list(prof.steps) if prof is not None else []
    out.extend(s for s in extra if s is not None)
    return tuple(out)


def _profile_crushing_of(
    material_id: str, profile: FaceThermalProfile | None
) -> tuple[float | None, Step | None]:
    if material_id not in _known_materials():
        return None, None
    if profile is None:
        c = sources.crushing(material_id)
        return (c.value if c is not None else None), None
    return sources.profile_crushing_limit(
        material_id, profile.node_temps_k, _profile_weights(profile)
    )


def _resolve_wall_crushing(
    wall_mats: tuple[str, ...],
    wall_profs: Mapping[str, FaceThermalProfile],
) -> tuple[float | None, dict[str, float | None], tuple[Step, ...]]:
    if not wall_profs:
        return _wall_crushing(wall_mats), {}, ()
    unique_mats = tuple(dict.fromkeys(wall_mats))
    steps: list[Step] = []
    by_face: dict[str, float | None] = {}
    for face, prof in wall_profs.items():
        steps.extend(prof.steps)
        vals: list[float] = []
        for mat in unique_mats:
            lim, st = _profile_crushing_of(mat, prof)
            if st is not None:
                steps.append(st)
            if lim is not None:
                vals.append(lim)
        by_face[face] = min(vals) if vals else None
    all_vals = [v for v in by_face.values() if v is not None]
    return (min(all_vals) if all_vals else None), by_face, tuple(steps)


def _resolve_frame_growth(
    held: str,
    ring_mat: str,
    roof_prof: FaceThermalProfile | None = None,
) -> tuple[float | None, str | None, Step | None, str | None]:
    if held != "frame":
        return None, None, None, None
    missing_msg = (
        f"thermal growth is not sourced for {ring_mat!r} (required for steel frame hot check)"
    )
    if roof_prof is None:
        g = _growth_of(ring_mat)
        if g is None:
            return None, None, None, missing_msg
        return g[1], g[2].reference, None, None
    if ring_mat not in _known_materials():
        return None, None, None, missing_msg
    try:
        strain, step = sources.profile_growth(
            ring_mat, roof_prof.node_temps_k, _profile_weights(roof_prof)
        )
    except NotModelledError as exc:
        return None, None, None, str(exc)
    return strain, step.reference, step, None


# -------------------------------------------------------------------------------------- open top


def _open_top(
    spec: KilnSpec,
    rf: RoofSpec,
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    ch, err = _resolve_chamber(spec, rf)
    if err is not None:
        return _refused("no roof", err)
    assert ch is not None

    h, h_err = _finite_band(spec.chamber_height(ch.name), f"chamber {ch.name!r} height")
    if h_err is not None:
        return _refused("no roof", h_err)
    assert h is not None

    faces = ("wall",) if ch.plan == "circle" else ("left", "right", "front", "back")
    wl, w_err = _extract_wall_lining(ch, faces, spec, material_map=material_map)
    if w_err is not None:
        return _refused("no roof", w_err)
    assert wl is not None

    base_stress = wl.density * G * h
    base_load = base_stress * wl.thickness
    wall_profs = _match_wall_profiles(profiles, faces)
    hot_crush, _, wall_steps = _resolve_wall_crushing(wl.materials, wall_profs)
    hot_stands: bool | None = True
    missing: str | None = None
    if hot_crush is not None and base_stress > hot_crush:
        hot_stands = None
        missing = ON_STAND_IN

    stands: dict[str, bool | None] = {"cold": True, "hot": hot_stands}
    steps = (
        Step(
            name="No roof: the walls under their own weight",
            value=f"the base bed joint carries {base_load:.4g} N a metre of wall at its middle; "
            "nothing pushes the walls, so every bed joint's resultant is at its middle",
            formula="N = Σ ρ g t h; e = 0",
            inputs={
                "height": f"{h:.4g} m",
                "wall thickness": f"{wl.thickness:.4g} m",
                "mean density": f"{wl.density:.0f} kg/m³",
            },
            note="; ".join(wl.notes) if wl.notes else None,
        ),
        *wall_steps,
    )
    return KilnStatics("no roof", stands, {"base load": base_load}, missing, steps)


def _flat_roof_statics(
    spec: KilnSpec,
    rf: RoofSpec,
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    """Evaluate vertical wall self-weight crushing safety for a flat/suspended roof kiln."""
    open_res = _open_top(spec, rf, profiles=profiles, material_map=material_map)
    if open_res.missing is not None and open_res.missing != ON_STAND_IN:
        return KilnStatics(
            "flat roof",
            open_res.stands,
            open_res.numbers,
            open_res.missing,
            open_res.steps,
        )
    return KilnStatics(
        "flat roof",
        open_res.stands,
        open_res.numbers,
        open_res.missing,
        (
            Step(
                name="Flat / suspended roof",
                value="vertical wall self-weight check; zero lateral arch thrust",
                formula="N = Σ ρ g t h; e = 0",
                reference="ADR 0017 / resolved flat-roof wall check",
            ),
            *open_res.steps,
        ),
    )


# -------------------------------------------------------------------------------------- catenary


def _catenary(
    spec: KilnSpec,
    rf: RoofSpec,
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    ch, err = _resolve_chamber(spec, rf)
    if err is not None:
        return _refused("catenary arch", err)
    assert ch is not None

    lining, l_err = _extract_roof_lining(rf, spec, material_map=material_map)
    if l_err is not None:
        return _refused("catenary arch", l_err)
    assert lining is not None

    if rf.spans not in ("across", "along"):
        return _refused("catenary arch", f"catenary roof {rf.name!r} span direction is not given")

    span_band = ch.length if rf.spans == "along" else ch.width
    span, s_err = _finite_band(span_band, f"chamber {ch.name!r} span")
    if s_err is not None:
        return _refused("catenary arch", s_err)
    assert span is not None

    z_floor, height, sp_err = _springing_height(spec, rf, ch)
    if sp_err is not None:
        return _refused("catenary arch", sp_err)
    assert z_floor is not None
    assert height is not None
    if height > 1e-3:
        return _refused(
            "catenary arch",
            f"catenary arch springing {height:.3f} m above floor is not modelled on fixed feet",
        )

    crown_h, c_err = _arch_rise(rf, z_floor, 0.0)
    if c_err is not None:
        return _refused("catenary arch", c_err)
    assert crown_h is not None

    roof_prof = _match_profile(profiles, (rf.name, "roof"))
    ring_crush, ring_crush_step = _profile_crushing_of(lining.ring_material, roof_prof)
    sec = arch.catenary_ring(span, crown_h, lining.ring_thickness, lining.ring_density, 1.0, 40)
    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    on_stand_in = False
    for state in STATES:
        mu = (sources.MU_COLD if state == "cold" else sources.MU_HOT).value
        crush = ring_crush if state == "hot" else None
        n = len(sec.joints)
        p = rigid.Problem(sec, (mu,) * n, (crush,) * n if crush is not None else ())
        sol = rigid.solve(
            p, rigid.force_on(rigid.assemble(p), sec, arch.SUPPORT, 0, outward=True), 1
        )
        ok = sol.status is rigid.Status.OPTIMAL
        if (
            state == "hot"
            and not ok
            and crush is not None
            and rigid.solve(rigid.Problem(sec, (mu,) * n)).status is rigid.Status.OPTIMAL
        ):
            on_stand_in = True
            stands[state] = None
        else:
            stands[state] = ok
        numbers[f"least push at the feet, {state}"] = sol.value / 2 if ok else math.nan

    steps = (
        Step(
            name="The catenary ring",
            value=f"{span:.3f} m wide at the floor, {crown_h:.3f} m to the crown, "
            f"{lining.ring_material} {lining.ring_thickness:.4f} m thick, "
            "40 voussoirs on fixed feet",
            formula="z = h + a − a·cosh(x/a); joints normal to the curve",
            reference="combustion-and-masonry.md §6.6; the LP of rigid.py",
            note="; ".join(lining.notes) if lining.notes else None,
        ),
        Step(
            name="An admissible state, cold and hot",
            value=", ".join(f"{s}: {'found' if v else 'none'}" for s, v in stands.items()),
            inputs={
                k: f"{v:.4g} N/m ({si(Q_(v, 'N/m'), 'lbf/ft'):.4g} lbf/ft)"
                for k, v in numbers.items()
                if not math.isnan(v)
            },
        ),
        *_profile_steps(roof_prof, ring_crush_step),
    )
    return KilnStatics(
        "catenary arch", stands, numbers, ON_STAND_IN if on_stand_in else None, steps
    )


# ------------------------------------------------------------------------------ round & sail domes


@dataclass(frozen=True)
class _SailShell:
    name: str
    plan: Outline
    radius: float
    springline: float
    rise: float
    lining: _RoofLining
    wall: _WallLining | None
    ring_crush: float | None = None
    wall_crush: float | None = None


def _build_outline(ch: ChamberSpec) -> tuple[Outline | None, str | None]:
    if not ch.outline:
        return None, f"chamber {ch.name!r} has no outline segments"
    segs: list[Line | Arc] = []
    for seg in ch.outline:
        x0, ex0 = _finite_band(
            seg.x_from, f"outline {seg.name!r} x_from", positive=False, signed=True
        )
        if ex0 is not None:
            return None, ex0
        y0, ey0 = _finite_band(
            seg.y_from, f"outline {seg.name!r} y_from", positive=False, signed=True
        )
        if ey0 is not None:
            return None, ey0
        x1, ex1 = _finite_band(seg.x_to, f"outline {seg.name!r} x_to", positive=False, signed=True)
        if ex1 is not None:
            return None, ex1
        y1, ey1 = _finite_band(seg.y_to, f"outline {seg.name!r} y_to", positive=False, signed=True)
        if ey1 is not None:
            return None, ey1
        assert x0 is not None
        assert y0 is not None
        assert x1 is not None
        assert y1 is not None
        if seg.shape in ("line", "straight"):
            segs.append(Line((x0, y0), (x1, y1)))
        elif seg.shape == "arc":
            rad, er = _finite_band(seg.radius, f"outline {seg.name!r} radius")
            if er is not None:
                return None, er
            assert rad is not None
            chord = math.hypot(x1 - x0, y1 - y0)
            if chord < 1e-9:
                segs.append(Arc((x0, y0), rad, 0.0, 2.0 * math.pi))
                continue
            half_c = chord / 2.0
            if rad < half_c - 1e-6:
                return None, f"outline {seg.name!r} radius {rad:.3f} m is under half its chord"
            h_sag = math.sqrt(max(rad * rad - half_c * half_c, 0.0))
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            nx, ny = -(y1 - y0) / chord, (x1 - x0) / chord
            inward = seg.bows in ("in", "left")
            sign = -1.0 if inward else 1.0
            cx, cy = mx + sign * h_sag * nx, my + sign * h_sag * ny
            a0 = math.atan2(y0 - cy, x0 - cx)
            a1 = math.atan2(y1 - cy, x1 - cx)
            sweep = -((a0 - a1) % (2.0 * math.pi)) if inward else ((a1 - a0) % (2.0 * math.pi))
            segs.append(Arc((cx, cy), rad, a0, sweep))
        else:
            return None, f"outline {seg.name!r} shape {seg.shape!r} is not modelled"
    try:
        raw = Outline(tuple(segs))
    except ValueError as exc:
        return None, f"chamber {ch.name!r} outline is invalid: {exc}"
    ox0, ox1, oy0, oy1 = raw.bounds
    return moved(raw, -(ox0 + ox1) / 2.0, -(oy0 + oy1) / 2.0), None


def _sail_plan_and_wall(
    spec: KilnSpec,
    ch: ChamberSpec,
    height: float,
    material_map: Mapping[str, str] | None = None,
) -> tuple[Outline | None, _WallLining | None, str | None]:
    if ch.plan in ("rectangle", "square"):
        w_band = ch.width or (ch.length if ch.plan == "square" else None)
        l_band = ch.length or (ch.width if ch.plan == "square" else None)
        w, w_err = _finite_band(w_band, f"chamber {ch.name!r} width")
        if w_err is not None:
            return None, None, w_err
        length, l_err = _finite_band(l_band, f"chamber {ch.name!r} length")
        if l_err is not None:
            return None, None, l_err
        assert w is not None
        assert length is not None
        if height <= 1e-6:
            return rectangle(min(w, length), max(w, length)), None, None
        primary = (("left", "right"), w, length) if w <= length else (("front", "back"), length, w)
        secondary = (
            (("front", "back"), length, w) if w <= length else (("left", "right"), w, length)
        )
        wl, err1 = _extract_wall_lining(ch, primary[0], spec, material_map=material_map)
        if wl is not None:
            return rectangle(primary[1], primary[2]), wl, None
        wl2, _ = _extract_wall_lining(ch, secondary[0], spec, material_map=material_map)
        if wl2 is not None:
            return rectangle(secondary[1], secondary[2]), wl2, None
        return None, None, err1

    if ch.plan == "polygon":
        if ch.sides is None or ch.sides < 3:
            return None, None, f"chamber {ch.name!r} polygon sides must be >= 3"
        size_band = ch.diameter or ch.width
        size, s_err = _finite_band(size_band, f"chamber {ch.name!r} polygon diameter/width")
        if s_err is not None:
            return None, None, s_err
        assert size is not None
        wl: _WallLining | None = None
        if height > 1e-6:
            wl, w_err = _extract_wall_lining(
                ch, ("wall", "left", "right", "front", "back"), spec, material_map=material_map
            )
            if w_err is not None:
                return None, None, w_err
        return regular_polygon(ch.sides, size / 2.0), wl, None

    if ch.plan == "outline":
        plan, o_err = _build_outline(ch)
        if o_err is not None:
            return None, None, o_err
        assert plan is not None
        wl_out: _WallLining | None = None
        if height > 1e-6:
            wl_out, w_err = _extract_wall_lining(
                ch, ("left", "right", "wall"), spec, material_map=material_map
            )
            if w_err is not None:
                return None, None, w_err
        return plan, wl_out, None

    return None, None, f"a dome over a {ch.plan} plan is not modelled"


def _sail_strip_sections(shell: _SailShell) -> list[tuple[float, rigid.Section, str]]:
    _, _, y0, y1 = shell.plan.bounds
    eps = 1e-4 * (y1 - y0)
    ats = [
        y0 + eps,
        *(y0 + (y1 - y0) * (k + 0.5) / _SAIL_STRIPS for k in range(_SAIL_STRIPS)),
        y1 - eps,
    ]
    r, t = shell.radius, shell.lining.ring_thickness
    cz = shell.springline + shell.rise - r
    out: list[tuple[float, rigid.Section, str]] = []
    for at in ats:
        hw = half_width(shell.plan, at)
        r_in = math.sqrt(max(r * r - at * at, 0.0))
        if hw <= 1e-6 or hw >= r_in:
            continue
        r_out = math.sqrt((r + t) ** 2 - at * at)
        over: list[arch.Overburden] = []
        rim = r + t
        for ob in shell.lining.overburden:
            outer = math.sqrt((rim + ob.thickness) ** 2 - at * at)
            over.append(arch.Overburden(outer - math.sqrt(rim * rim - at * at), ob.density))
            rim += ob.thickness
        phi = math.asin(hw / r_in)
        ring = arch.ArchRing(
            r_in, r_out - r_in, phi, shell.lining.ring_density, 1.0, 40, tuple(over)
        )
        springing = cz + math.sqrt(r_in * r_in - hw * hw)
        if springing <= 1e-6 or shell.wall is None:
            sec = ring.section(
                centre_z=cz if shell.wall is None else -ring.radius * math.cos(ring.half_angle)
            )
            out.append((at, sec, arch.SUPPORT))
        else:
            courses = max(1, round(springing / sources.COURSE.value))
            sec = arch.on_walls(
                ring, shell.wall.thickness, springing, shell.wall.density, courses, "buttress"
            )
            out.append((at, sec, "buttress"))
    return out


def _solve_sail_strip(
    sec: rigid.Section,
    sup_tag: str,
    ring_crush: float | None,
    wall_crush: float | None,
    state: str,
    *,
    crushing: bool,
) -> tuple[bool, float]:
    mu = (sources.MU_COLD if state == "cold" else sources.MU_HOT).value
    ring_c = ring_crush if (state == "hot" and crushing) else None
    wall_c = wall_crush if (state == "hot" and crushing) else None
    mus: list[float] = []
    crushes: list[float | None] = []
    for j in sec.joints:
        tags = (sec.bodies[j.a].tag, sec.bodies[j.b].tag)
        at_sup = any(t.startswith(("buttress", arch.SUPPORT)) for t in tags)
        mus.append(0.0 if at_sup else mu)
        limits: list[float] = []
        if state == "hot" and not at_sup and crushing:
            for t in tags:
                if t == arch.VOUSSOIR and ring_c is not None:
                    limits.append(ring_c)
                elif t.startswith(("wall", "skewback")) and wall_c is not None:
                    limits.append(wall_c)
        crushes.append(min(limits) if limits else None)
    has_crush = state == "hot" and any(c is not None for c in crushes)
    p = rigid.Problem(sec, tuple(mus), tuple(crushes) if has_crush else ())
    cost = rigid.force_on(rigid.assemble(p), sec, sup_tag, 0, outward=True)
    sol = rigid.solve(p, cost, 1)
    ok = sol.status is rigid.Status.OPTIMAL
    return ok, (sol.value / 2.0 if ok else math.nan)


def _sail_domes(
    spec: KilnSpec,
    domes: list[RoofSpec],
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    kind = "sail dome"
    shells: list[_SailShell] = []
    notes: list[str] = []
    profile_steps: list[Step] = []
    for rf in domes:
        if rf.profile == "catenary":
            return _refused(
                kind, f"catenary dome profile on {rf.name!r} is not modelled as a sail dome"
            )
        ch, _ = _resolve_chamber(spec, rf)
        assert ch is not None

        lining, l_err = _extract_roof_lining(rf, spec, material_map=material_map)
        if l_err is not None:
            return _refused(kind, l_err)
        assert lining is not None

        z_floor, height, sp_err = _springing_height(spec, rf, ch)
        if sp_err is not None:
            return _refused(kind, sp_err)
        assert z_floor is not None
        assert height is not None

        rise, r_err = _arch_rise(rf, z_floor, height)
        if r_err is not None:
            return _refused(kind, r_err)
        assert rise is not None

        plan, wall, p_err = _sail_plan_and_wall(spec, ch, height, material_map=material_map)
        if p_err is not None:
            return _refused(kind, p_err)
        assert plan is not None

        roof_prof = _match_profile(profiles, (rf.name, "roof"))
        ring_crush, ring_crush_step = _profile_crushing_of(lining.ring_material, roof_prof)
        profile_steps.extend(_profile_steps(roof_prof, ring_crush_step))
        wall_crush: float | None = None
        if wall is not None:
            wall_profs = _match_wall_profiles(profiles, ("wall", "left", "right", "front", "back"))
            wall_crush, _, wall_steps = _resolve_wall_crushing(wall.materials, wall_profs)
            profile_steps.extend(wall_steps)

        far = plan.farthest((0.0, 0.0))
        radius = (far * far + rise * rise) / (2.0 * rise)
        shells.append(
            _SailShell(rf.name, plan, radius, height, rise, lining, wall, ring_crush, wall_crush)
        )
        notes.extend(lining.notes)
        if wall is not None:
            notes.extend(wall.notes)

    strip_sets = [(sh, _sail_strip_sections(sh)) for sh in shells]
    if any(not sts for _, sts in strip_sets):
        return _refused(kind, "dome sphere does not span the chamber plan")

    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    steps: list[Step] = []
    any_si = False
    for state in STATES:
        state_stands = True
        rescued = True
        least = 0.0
        total_strips = 0
        for sh, sts in strip_sets:
            for _, sec, sup_tag in sts:
                total_strips += 1
                ok, val = _solve_sail_strip(
                    sec, sup_tag, sh.ring_crush, sh.wall_crush, state, crushing=True
                )
                if not ok:
                    state_stands = False
                    if state == "hot":
                        free_ok, _ = _solve_sail_strip(
                            sec, sup_tag, sh.ring_crush, sh.wall_crush, state, crushing=False
                        )
                        rescued = rescued and free_ok
                    else:
                        rescued = False
                elif val > least:
                    least = val
        on_si = state == "hot" and not state_stands and rescued
        if on_si:
            any_si = True
        stands[state] = None if on_si else state_stands
        numbers[f"least on the walls' buttress, {state}"] = least if state_stands else math.nan
        steps.append(
            Step(
                name=f"The dome in strips ({state})",
                value=f"{total_strips} strips across the width: "
                + ("every one stands" if state_stands else "a strip has no admissible state"),
                formula="each strip between √(R² − v²) and √((R + T)² − v²) about the sphere's "
                "centre, springing where the sphere meets the walls' inside faces",
                note="; ".join(dict.fromkeys(notes)) or None,
            )
        )

    steps.extend(profile_steps)
    return KilnStatics(kind, stands, numbers, ON_STAND_IN if any_si else None, tuple(steps))


def _dome(
    spec: KilnSpec,
    domes: list[RoofSpec],
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    chambers: list[ChamberSpec] = []
    for rf in domes:
        ch, err = _resolve_chamber(spec, rf)
        if err is not None:
            return _refused("dome", err)
        assert ch is not None
        chambers.append(ch)

    if any(ch.plan is None for ch in chambers):
        missing_p = next(ch for ch in chambers if ch.plan is None)
        return _refused("dome", f"chamber {missing_p.name!r} plan is not given")

    all_circle = all(ch.plan == "circle" for ch in chambers)
    none_circle = all(ch.plan != "circle" for ch in chambers)
    if none_circle:
        return _sail_domes(spec, domes, profiles, material_map)
    if not all_circle:
        return _refused("dome", "mixed round and sail domes in one spec are not modelled together")
    if len(domes) > 1:
        return _refused("dome", "multiple round domes in one spec are not modelled together")

    rf, ch = domes[0], chambers[0]
    span, s_err = _finite_band(ch.diameter, f"chamber {ch.name!r} diameter")
    if s_err is not None:
        return _refused("dome", s_err)
    assert span is not None

    z_floor, height, sp_err = _springing_height(spec, rf, ch)
    if sp_err is not None:
        return _refused("dome", sp_err)
    assert z_floor is not None
    assert height is not None

    rise, r_err = _arch_rise(rf, z_floor, height)
    if r_err is not None:
        return _refused("dome", r_err)
    assert rise is not None
    if rise > span / 2 + 1e-9:
        return _refused(
            "dome", f"dome rise {rise:.3f} m exceeds half the diameter {span / 2:.3f} m"
        )
    rise = min(rise, span / 2)

    lining, l_err = _extract_roof_lining(rf, spec, material_map=material_map)
    if l_err is not None:
        return _refused("dome", l_err)
    assert lining is not None

    wall_arg: tuple[float, float, float, int] | None = None
    wall_mat_for_crush = lining.ring_material
    wall_notes: tuple[str, ...] = ()
    if height > 1e-6:
        wl, w_err = _extract_wall_lining(ch, ("wall",), spec, material_map=material_map)
        if w_err is not None:
            return _refused("dome", w_err)
        assert wl is not None
        if len(set(wl.materials)) > 1:
            return _refused("dome", "a round wall of several materials isn't built")
        courses = max(1, round(height / sources.COURSE.value))
        wall_arg = (wl.thickness, height, wl.density, courses)
        wall_mat_for_crush = wl.materials[0]
        wall_notes = wl.notes

    roof_prof = _match_profile(profiles, (rf.name, "roof"))
    ring_crush, ring_crush_step = _profile_crushing_of(lining.ring_material, roof_prof)
    wall_profs = _match_wall_profiles(profiles, ("wall",)) if height > 1e-6 else {}
    wall_crush, _, wall_steps = (
        _resolve_wall_crushing((wall_mat_for_crush,), wall_profs)
        if wall_profs
        else (
            ring_crush if height <= 1e-6 else _profile_crushing_of(wall_mat_for_crush, None)[0],
            {},
            (),
        )
    )

    over = [(ob.thickness, ob.density) for ob in lining.overburden]
    shell = dome.DomeShell.from_span_rise(
        span, rise, lining.ring_thickness, lining.ring_density, rings=40
    )
    r_s = shell.radius * math.sin(shell.springing)

    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    steps: list[Step] = []
    any_stand_in = False
    for state in STATES:
        mu = sources.MU_COLD if state == "cold" else sources.MU_HOT
        crush_d: dict[str, float] = {}
        if state == "hot":
            if ring_crush is not None:
                crush_d[dome.RING] = ring_crush
            if wall_crush is not None:
                crush_d[dome.SKEWBACK] = wall_crush
                crush_d[dome.WALL] = wall_crush
        crush = crush_d if state == "hot" else None
        sec = dome.section(shell, True, wall_arg, overburden=over)
        ok = rigid.solve(dome.problem(sec, mu.value, crush)).status is rigid.Status.OPTIMAL
        on_stand_in = (
            not ok
            and crush is not None
            and rigid.solve(dome.problem(sec, mu.value)).status is rigid.Status.OPTIMAL
        )
        if on_stand_in:
            any_stand_in = True
        stands[state] = None if on_stand_in else ok

        ground = dome.section(shell, True, overburden=over)
        p_g = dome.problem(ground, mu.value, crush)
        least = rigid.solve(p_g, rigid.force_on(rigid.assemble(p_g), ground, dome.GROUND, 0), 1)
        thrust = least.value / r_s if least.status is rigid.Status.OPTIMAL else math.nan
        numbers[f"springing push, {state}"] = thrust

        steps.append(
            Step(
                name=f"Dome of revolution ({state})",
                value=("found" if ok else "none")
                + (f"; thrust {thrust:.4g} N/m" if not math.isnan(thrust) else ""),
                formula="R = (D²/4 + h²)/(2h); conical joints with hoop compression",
                reference=mu.reference,
                note="; ".join((*lining.notes, *wall_notes)) or mu.note,
            )
        )

    steps.extend(_profile_steps(roof_prof, ring_crush_step, *wall_steps))
    return KilnStatics(
        "dome of revolution",
        stands,
        numbers,
        ON_STAND_IN if any_stand_in else None,
        tuple(steps),
    )


# --------------------------------------------------------------------------- across-width arches


@dataclass(frozen=True)
class _AcrossStation:
    name: str
    span: float
    rise: float
    h_left: float
    h_right: float
    h_crown: float | None
    profile: str | None


def _resolve_across_stations(
    spec: KilnSpec,
    rf: RoofSpec,
    ch: ChamberSpec,
    z_floor: float,
    base_hl: float,
    base_hr: float,
) -> tuple[list[_AcrossStation], str | None]:
    if rf.stations:
        out: list[_AcrossStation] = []
        for st in rf.stations:
            prof = st.profile or rf.profile
            span, s_err = _finite_band(st.span or ch.width, f"station {st.name!r} span")
            if s_err is not None:
                return [], s_err
            assert span is not None
            st_hl, st_hr = base_hl, base_hr
            if st.springings:
                pair, sp_err = _springing_pair_heights(
                    spec, rf, ch, z_floor, st.springings, ("left", "right"), f"station {st.name!r}"
                )
                if sp_err is not None:
                    return [], sp_err
                assert pair is not None
                st_hl, st_hr = pair
            if abs(st_hl - st_hr) > 1e-9:
                h_crown, c_err = _uneven_crown_height(
                    rf,
                    z_floor,
                    st_hl,
                    st_hr,
                    ("left", "right"),
                    rise_band=st.rise,
                    z_crown_band=st.z_crown,
                    label_prefix=f"station {st.name!r}",
                )
                if c_err is not None:
                    return [], c_err
                assert h_crown is not None
                out.append(
                    _AcrossStation(
                        st.name,
                        span,
                        h_crown - max(st_hl, st_hr),
                        st_hl,
                        st_hr,
                        h_crown,
                        prof,
                    )
                )
            else:
                rise, r_err = _arch_rise(
                    rf,
                    z_floor,
                    st_hl,
                    rise_band=st.rise,
                    z_crown_band=st.z_crown,
                    label_prefix=f"station {st.name!r}",
                )
                if r_err is not None:
                    return [], r_err
                assert rise is not None
                out.append(_AcrossStation(st.name, span, rise, st_hl, st_hl, None, prof))
        return out, None

    base_span, s_err = _finite_band(ch.width, f"chamber {ch.name!r} width")
    if s_err is not None:
        return [], s_err
    assert base_span is not None
    if abs(base_hl - base_hr) > 1e-9:
        h_crown, c_err = _uneven_crown_height(rf, z_floor, base_hl, base_hr, ("left", "right"))
        if c_err is not None:
            return [], c_err
        assert h_crown is not None
        if len(ch.stations) > 1:
            out = []
            for cst in ch.stations:
                w_val, w_err = _finite_band(cst.width, f"plan station {cst.name!r} width")
                if w_err is not None:
                    return [], w_err
                assert w_val is not None
                out.append(
                    _AcrossStation(
                        cst.name,
                        w_val,
                        h_crown - max(base_hl, base_hr),
                        base_hl,
                        base_hr,
                        h_crown,
                        rf.profile,
                    )
                )
            return out, None
        return [
            _AcrossStation(
                "",
                base_span,
                h_crown - max(base_hl, base_hr),
                base_hl,
                base_hr,
                h_crown,
                rf.profile,
            )
        ], None

    base_rise, r_err = _arch_rise(rf, z_floor, base_hl)
    if r_err is not None:
        return [], r_err
    assert base_rise is not None

    if len(ch.stations) > 1:
        out = []
        for cst in ch.stations:
            w_val, w_err = _finite_band(cst.width, f"plan station {cst.name!r} width")
            if w_err is not None:
                return [], w_err
            assert w_val is not None
            out.append(
                _AcrossStation(
                    cst.name,
                    w_val,
                    base_rise * (w_val / base_span),
                    base_hl,
                    base_hl,
                    None,
                    rf.profile,
                )
            )
        return out, None

    return [_AcrossStation("", base_span, base_rise, base_hl, base_hl, None, rf.profile)], None


def _arc_points(
    cx: float, radius: float, a0: float, a1: float, steps: int, centre_z: float
) -> list[tuple[float, float]]:
    return [
        (cx + radius * math.cos(a), centre_z + radius * math.sin(a))
        for a in (a0 + (a1 - a0) * i / steps for i in range(steps + 1))
    ]


def _pointed_ring_section(
    span: float,
    rise: float,
    thickness: float,
    density: float,
    overburden: tuple[arch.Overburden, ...] = (),
    depth: float = 1.0,
    voussoirs: int = 40,
    centre_z: float = 0.0,
) -> rigid.Section:
    half_n = max(2, voussoirs // 2)
    n = 2 * half_n
    half_s = span / 2.0
    r = span / 4.0 + (rise * rise) / span
    ro = r + thickness
    cx_r = half_s - r
    alpha = math.atan2(rise, r - half_s)
    alpha_o = math.acos(max(-1.0, min(1.0, (r - half_s) / ro)))

    right_v: list[
        tuple[float, tuple[float, float], tuple[tuple[float, float, float, float], ...]]
    ] = []
    for k in range(half_n):
        t0 = alpha * k / half_n
        t1 = alpha * (k + 1) / half_n
        loads: list[tuple[float, float, float, float]] = []
        if k < half_n - 1:
            w, lx, lz = arch.sector(r, ro, t0, t1, density * G * depth)
            cen = (cx_r + lx, centre_z + lz)
            inner = ro
            for ob in overburden:
                ow, ox, oz = arch.sector(
                    inner, inner + ob.thickness, t0, t1, ob.density * G * depth
                )
                loads.append((cx_r + ox, centre_z + oz, 0.0, -ow))
                inner += ob.thickness
        else:
            poly = _arc_points(cx_r, r, t0, alpha, 12, centre_z) + _arc_points(
                cx_r, ro, alpha_o, t0, 12, centre_z
            )
            area, cx, cz = _polygon_area_centroid(poly)
            w = density * G * depth * area
            cen = (cx, cz)
            inner = ro
            for ob in overburden:
                r_out_ob = inner + ob.thickness
                a_in = math.acos(max(-1.0, min(1.0, (r - half_s) / inner)))
                a_out = math.acos(max(-1.0, min(1.0, (r - half_s) / r_out_ob)))
                ob_poly = _arc_points(cx_r, inner, t0, a_in, 12, centre_z) + _arc_points(
                    cx_r, r_out_ob, a_out, t0, 12, centre_z
                )
                oa, ox, oz = _polygon_area_centroid(ob_poly)
                loads.append((ox, oz, 0.0, -ob.density * G * depth * oa))
                inner = r_out_ob
        right_v.append((w, cen, tuple(loads)))

    bodies: list[rigid.Body] = []
    for k, (w, cen, v_loads) in enumerate(right_v):
        bodies.append(rigid.Body(f"voussoir {k + 1}", w, cen, False, arch.VOUSSOIR, None, v_loads))
    for k, (w, cen, v_loads) in enumerate(reversed(right_v)):
        m_loads = tuple((-lx, lz, -fx, fz) for lx, lz, fx, fz in v_loads)
        bodies.append(
            rigid.Body(
                f"voussoir {half_n + k + 1}",
                w,
                (-cen[0], cen[1]),
                False,
                arch.VOUSSOIR,
                None,
                m_loads,
            )
        )
    bodies.append(rigid.Body("support R", 0.0, (half_s + thickness, centre_z), True, arch.SUPPORT))
    bodies.append(rigid.Body("support L", 0.0, (-half_s - thickness, centre_z), True, arch.SUPPORT))

    joints: list[rigid.Joint] = [
        rigid.Joint(
            n,
            0,
            ((half_s, centre_z), (half_s + thickness, centre_z)),
            ((0.0, 1.0),) * 2,
            depth,
        )
    ]
    for k in range(1, half_n):
        th = alpha * k / half_n
        c, s = math.cos(th), math.sin(th)
        pts = ((cx_r + r * c, centre_z + r * s), (cx_r + ro * c, centre_z + ro * s))
        joints.append(rigid.Joint(k - 1, k, pts, ((-s, c),) * 2, depth))
    joints.append(
        rigid.Joint(
            half_n - 1,
            half_n,
            ((0.0, centre_z + rise), (0.0, centre_z + ro * math.sin(alpha_o))),
            ((-1.0, 0.0),) * 2,
            depth,
        )
    )
    for k in range(half_n + 1, n):
        m = n - k
        th = alpha * m / half_n
        c, s = math.cos(th), math.sin(th)
        pts = ((-(cx_r + r * c), centre_z + r * s), (-(cx_r + ro * c), centre_z + ro * s))
        joints.append(rigid.Joint(k - 1, k, pts, ((-s, -c),) * 2, depth))
    joints.append(
        rigid.Joint(
            n - 1,
            n + 1,
            ((-half_s, centre_z), (-half_s - thickness, centre_z)),
            ((0.0, -1.0),) * 2,
            depth,
        )
    )
    return rigid.Section(tuple(bodies), tuple(joints), depth)


def _pointed_on_walls(
    arch_sec: rigid.Section,
    span: float,
    height: float,
    wall_t: float,
    wall_rho: float,
    held: str,
) -> rigid.Section:
    n_v = len(arch_sec.bodies) - 2
    bodies: list[rigid.Body] = list(arch_sec.bodies[:n_v])
    joints: list[rigid.Joint] = list(arch_sec.joints[1:-1])
    ground_idx = len(bodies)
    bodies.append(rigid.Body("ground", 0.0, (0.0, -0.05), True, "ground"))

    half_s = span / 2.0
    r_recs = _subdivide_wall_courses(
        half_s, half_s + wall_t, 0.0, height, [], wall_rho, "wall right", bodies, joints, ground_idx
    )
    l_recs = _subdivide_wall_courses(
        -half_s - wall_t,
        -half_s,
        0.0,
        height,
        [],
        wall_rho,
        "wall left",
        bodies,
        joints,
        ground_idx,
    )
    j_r = arch_sec.joints[0]
    joints.append(rigid.Joint(r_recs[-1][2], j_r.b, j_r.points, j_r.normals, arch_sec.depth))
    j_l = arch_sec.joints[-1]
    joints.append(rigid.Joint(j_l.a, l_recs[-1][2], j_l.points, j_l.normals, arch_sec.depth))

    for side, sign, recs, x_out in (
        ("right", 1.0, r_recs, half_s + wall_t),
        ("left", -1.0, l_recs, -half_s - wall_t),
    ):
        sup_idx = len(bodies)
        bodies.append(rigid.Body(f"{held} {side}", 0.0, (x_out + sign * 0.05, height), True, held))
        targets = recs if held == "buttress" else [recs[-1]]
        for za, zb, idx in targets:
            joints.append(
                rigid.Joint(
                    sup_idx,
                    idx,
                    ((x_out, za), (x_out, zb)),
                    ((-sign, 0.0),) * 2,
                    arch_sec.depth,
                )
            )
    return rigid.Section(tuple(bodies), tuple(joints), arch_sec.depth)


def _build_across_section(
    span: float,
    rise: float,
    height: float,
    profile: str | None,
    lining: _RoofLining,
    wall: _WallLining | None,
    held: str,
) -> tuple[rigid.Section | None, str | None]:
    if profile == "pointed":
        if rise < span / 2.0 - 1e-9:
            return None, f"pointed arch rise {rise:.3f} m is below half the span {span / 2:.3f} m"
        asec = _pointed_ring_section(
            span,
            rise,
            lining.ring_thickness,
            lining.ring_density,
            overburden=lining.overburden,
            depth=1.0,
            voussoirs=40,
            centre_z=height,
        )
        if height <= 1e-6:
            return asec, None
        assert wall is not None
        return _pointed_on_walls(asec, span, height, wall.thickness, wall.density, held), None

    if profile is not None and profile not in _CIRCULAR_PROFILES:
        return None, f"arch profile {profile!r} is not modelled as a circular ring"

    eff_rise = rise
    eff_height = height
    if rise > span / 2 + 1e-9:
        if profile != "stilted":
            return None, f"arch rise {rise:.3f} m exceeds half the span {span / 2:.3f} m"
        eff_height += rise - span / 2
        eff_rise = span / 2

    ring = arch.ArchRing.from_span_rise(
        span,
        min(eff_rise, span / 2),
        lining.ring_thickness,
        lining.ring_density,
        depth=1.0,
        voussoirs=40,
        overburden=lining.overburden,
    )
    if eff_height <= 1e-6:
        return ring.section(centre_z=-ring.radius * math.cos(ring.half_angle)), None

    assert wall is not None
    courses = max(1, round(eff_height / sources.COURSE.value))
    return arch.on_walls(ring, wall.thickness, eff_height, wall.density, courses, held), None


def _build_uneven_circular_section(
    span: float,
    h_left: float,
    h_right: float,
    h_crown: float,
    profile: str | None,
    lining: _RoofLining,
    wall_left: _WallLining | None,
    wall_right: _WallLining | None,
    held: str,
    ends: tuple[str, str] = ("left", "right"),
    voussoirs: int = 40,
    depth: float = 1.0,
) -> tuple[rigid.Section | None, float | None, str | None]:
    if profile is not None and profile not in _CIRCULAR_PROFILES:
        return None, None, f"arch profile {profile!r} with uneven springings is not modelled"

    arc_res, arc_err = _solve_uneven_circular_arc(span, h_crown - h_left, h_crown - h_right)
    if arc_err is not None:
        return None, None, arc_err
    assert arc_res is not None
    r, u_crown, psi_left, psi_right = arc_res
    ro = r + lining.ring_thickness
    x_c, z_c = u_crown, h_crown - r
    theta_r = math.pi / 2.0 - psi_right
    theta_l = math.pi / 2.0 + psi_left
    thetas = [theta_r + (theta_l - theta_r) * k / voussoirs for k in range(voussoirs + 1)]

    bodies: list[rigid.Body] = []
    for i in range(voussoirs):
        t0, t1 = thetas[i], thetas[i + 1]
        weight, lx, lz = arch.sector(r, ro, t0, t1, lining.ring_density * G * depth)
        loads: list[tuple[float, float, float, float]] = []
        inner = ro
        for ob in lining.overburden:
            ow, ox, oz = arch.sector(inner, inner + ob.thickness, t0, t1, ob.density * G * depth)
            loads.append((x_c + ox, z_c + oz, 0.0, -ow))
            inner += ob.thickness
        bodies.append(
            rigid.Body(
                f"voussoir {i + 1}",
                weight,
                (x_c + lx, z_c + lz),
                False,
                arch.VOUSSOIR,
                None,
                tuple(loads),
            )
        )

    joints: list[rigid.Joint] = []
    for k in range(1, voussoirs):
        th = thetas[k]
        c, sn = math.cos(th), math.sin(th)
        pts = ((x_c + r * c, z_c + r * sn), (x_c + ro * c, z_c + ro * sn))
        normal = (-sn, c)
        joints.append(rigid.Joint(k - 1, k, pts, (normal, normal), depth))

    half_s = span / 2.0
    ground_idx: int | None = None
    end_specs = (
        (1.0, psi_right, theta_r, h_right, wall_right, ends[1], 0, True),
        (-1.0, psi_left, theta_l, h_left, wall_left, ends[0], voussoirs - 1, False),
    )
    for s, psi_s, theta_s, h_s, wall_s, side_name, v_idx, spring_from_wall in end_specs:
        c, sn = math.cos(theta_s), math.sin(theta_s)
        sp_pts = ((x_c + r * c, z_c + r * sn), (x_c + ro * c, z_c + ro * sn))
        sp_norm = (-sn, c)
        if h_s <= 1e-6:
            holder = len(bodies)
            bodies.append(
                rigid.Body(f"support {side_name}", 0.0, (x_c + s * ro, z_c), True, arch.SUPPORT)
            )
        else:
            assert wall_s is not None
            if ground_idx is None:
                ground_idx = len(bodies)
                bodies.append(rigid.Body("ground", 0.0, (0.0, -0.05), True, "ground"))
            x_in, x_out = s * half_s, s * (half_s + wall_s.thickness)
            lo, hi = min(x_in, x_out), max(x_in, x_out)
            courses = max(1, round(h_s / sources.COURSE.value))
            dh = h_s / courses
            unit_w = wall_s.density * G * depth
            skewed = psi_s < math.pi / 2.0 - 1e-9
            first = len(bodies)
            top_face: tuple[tuple[float, float], ...] = ((x_out, h_s - dh), (x_out, h_s))
            if skewed:
                x_e = x_c + ro * c
                z_e = z_c + ro * sn
                if s * x_e < s * x_out:
                    poly = [(x_in, h_s), (x_e, z_e), (x_out, z_e), (x_out, h_s)]
                    z_top_out = z_e
                else:
                    z_top_out = h_s + (z_e - h_s) * (wall_s.thickness / max(abs(x_e - x_in), 1e-12))
                    poly = [(x_in, h_s), (x_out, z_top_out), (x_out, h_s)]
                area, sk_cx, sk_cz = _polygon_area_centroid(poly)
                sk_tag = f"skewback {side_name}"
                bodies.append(rigid.Body(sk_tag, unit_w * area, (sk_cx, sk_cz), False, sk_tag))
                top_face = ((x_out, h_s), (x_out, z_top_out))
            course0 = len(bodies)
            for k in range(courses):
                bodies.append(
                    rigid.Body(
                        f"{side_name} wall, course {k + 1}",
                        unit_w * wall_s.thickness * dh,
                        ((lo + hi) / 2.0, (k + 0.5) * dh),
                        False,
                        f"wall {side_name}",
                    )
                )
            joints.append(
                rigid.Joint(ground_idx, course0, ((lo, 0.0), (hi, 0.0)), ((0.0, 1.0),) * 2, depth)
            )
            for k in range(1, courses + (1 if skewed else 0)):
                above = course0 + k if k < courses else first
                z_j = k * dh
                joints.append(
                    rigid.Joint(
                        course0 + k - 1, above, ((lo, z_j), (hi, z_j)), ((0.0, 1.0),) * 2, depth
                    )
                )
            holder = first if skewed else course0 + courses - 1
            if held in ("frame", "buttress"):
                sup_idx = len(bodies)
                bodies.append(
                    rigid.Body(
                        f"{held} {side_name}",
                        0.0,
                        (s * (half_s + wall_s.thickness + 0.05), h_s),
                        True,
                        held,
                    )
                )
                if held == "frame":
                    joints.append(rigid.Joint(sup_idx, holder, top_face, ((-s, 0.0),) * 2, depth))
                else:
                    for k in range(courses):
                        joints.append(
                            rigid.Joint(
                                sup_idx,
                                course0 + k,
                                ((x_out, k * dh), (x_out, (k + 1) * dh)),
                                ((-s, 0.0),) * 2,
                                depth,
                            )
                        )
                    if skewed:
                        joints.append(
                            rigid.Joint(sup_idx, first, top_face, ((-s, 0.0),) * 2, depth)
                        )
        a_idx, b_idx = (holder, v_idx) if spring_from_wall else (v_idx, holder)
        joints.append(rigid.Joint(a_idx, b_idx, sp_pts, (sp_norm, sp_norm), depth))

    return rigid.Section(tuple(bodies), tuple(joints), depth), u_crown, None


def _extract_pair_walls(
    ch: ChamberSpec,
    ends: tuple[str, str],
    need_left: bool,
    need_right: bool,
    uneven: bool,
    spec: KilnSpec,
    material_map: Mapping[str, str] | None,
) -> tuple[tuple[_WallLining | None, _WallLining | None] | None, str | None]:
    if not need_left and not need_right:
        return (None, None), None
    if not uneven:
        wall, w_err = _extract_wall_lining(ch, ends, spec, material_map=material_map)
        if w_err is not None:
            return None, w_err
        return (wall, wall), None
    w_l: _WallLining | None = None
    w_r: _WallLining | None = None
    if need_left:
        w_l, err_l = _extract_wall_lining(ch, (ends[0],), spec, material_map=material_map)
        if err_l is not None:
            return None, err_l
    if need_right:
        w_r, err_r = _extract_wall_lining(ch, (ends[1],), spec, material_map=material_map)
        if err_r is not None:
            return None, err_r
    return (w_l, w_r), None


def _resolve_pair_wall_crushing(
    ends: tuple[str, str],
    wall_left: _WallLining | None,
    wall_right: _WallLining | None,
    wall_profs: Mapping[str, FaceThermalProfile],
) -> tuple[float | None, dict[str, float | None], tuple[Step, ...]]:
    if wall_left is wall_right:
        mats = wall_left.materials if wall_left is not None else ()
        return _resolve_wall_crushing(mats, wall_profs)
    steps: list[Step] = []
    by_face: dict[str, float | None] = {}
    for face, wl in zip(ends, (wall_left, wall_right), strict=True):
        if wl is None:
            continue
        prof = wall_profs.get(face) or wall_profs.get("wall")
        if prof is None:
            by_face[face] = _wall_crushing(wl.materials)
        else:
            lim, face_map, face_steps = _resolve_wall_crushing(wl.materials, {face: prof})
            by_face[face] = face_map.get(face, lim)
            steps.extend(face_steps)
    vals = [v for v in by_face.values() if v is not None]
    return (min(vals) if vals else None), by_face, tuple(steps)


def _solve_arch_section(
    sec: rigid.Section,
    held: str,
    ring_crush: float | None,
    wall_crush: float | None,
    state: str,
    wall_crush_by_face: Mapping[str, float | None] | None = None,
) -> tuple[bool, float, float, bool]:
    mu = (sources.MU_COLD if state == "cold" else sources.MU_HOT).value
    by_face = wall_crush_by_face or {}

    mus: list[float] = []
    crushes: list[float | None] = []
    for j in sec.joints:
        tags = (sec.bodies[j.a].tag, sec.bodies[j.b].tag)
        at_sup = any(t.startswith(("frame", "buttress")) for t in tags)
        mus.append(0.0 if at_sup else mu)
        limits: list[float] = []
        if state == "hot" and not at_sup:
            for t in tags:
                if t == arch.VOUSSOIR and ring_crush is not None:
                    limits.append(ring_crush)
                elif t.startswith(("wall", "skewback")):
                    wc = by_face.get(t.split()[-1], wall_crush)
                    if wc is not None:
                        limits.append(wc)
        crushes.append(min(limits) if limits else None)

    has_crush = state == "hot" and any(c is not None for c in crushes)
    p = rigid.Problem(sec, tuple(mus), tuple(crushes) if has_crush else ())

    if held == arch.SUPPORT:
        sol = rigid.solve(p)
        ok = sol.status is rigid.Status.OPTIMAL
        on_stand_in = (
            state == "hot"
            and not ok
            and has_crush
            and rigid.solve(rigid.Problem(sec, tuple(mus))).status is rigid.Status.OPTIMAL
        )
        return ok, (0.0 if ok else math.nan), (0.0 if ok else math.nan), on_stand_in

    cost = rigid.force_on(rigid.assemble(p), sec, held, 0, outward=True)
    lo = rigid.solve(p, cost, 1)
    ok = lo.status is rigid.Status.OPTIMAL
    on_stand_in = (
        state == "hot"
        and not ok
        and has_crush
        and rigid.solve(rigid.Problem(sec, tuple(mus))).status is rigid.Status.OPTIMAL
    )
    n_sup = max(1, len(sec.tagged(held)))
    least = lo.value / n_sup / sec.depth if ok else math.nan
    hi = rigid.solve(p, cost, -1)
    most = hi.value / n_sup / sec.depth if hi.status is rigid.Status.OPTIMAL else hi.value
    return ok, least, most, on_stand_in


def _across_vaults(
    spec: KilnSpec,
    roofs: list[RoofSpec],
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    stands: dict[str, bool | None] = dict.fromkeys(STATES, True)
    numbers: dict[str, float] = {}
    steps: list[Step] = []
    any_stand_in = False

    for rf in roofs:
        ch, err = _resolve_chamber(spec, rf)
        if err is not None:
            return _refused("sprung arch", err)
        assert ch is not None
        if ch.plan not in ("rectangle", None):
            return _refused(
                "sprung arch",
                f"a sprung arch over a {ch.plan} plan isn't cut into a plane section",
            )

        lining, l_err = _extract_roof_lining(rf, spec, material_map=material_map)
        if l_err is not None:
            return _refused("sprung arch", l_err)
        assert lining is not None

        z_floor, f_err = _finite_band(
            ch.z_floor, f"chamber {ch.name!r} floor level", positive=False
        )
        if f_err is not None:
            return _refused("sprung arch", f_err)
        assert z_floor is not None

        if (
            not rf.springings
            and rf.stations
            and all(st.springings for st in rf.stations)
            and spec.chamber_height(ch.name) is None
        ):
            base_hl = base_hr = 0.0
        else:
            pair, sp_err = _springing_pair_heights(
                spec, rf, ch, z_floor, rf.springings, ("left", "right"), f"roof {rf.name!r}"
            )
            if sp_err is not None:
                return _refused("sprung arch", sp_err)
            assert pair is not None
            base_hl, base_hr = pair

        stations, st_err = _resolve_across_stations(spec, rf, ch, z_floor, base_hl, base_hr)
        if st_err is not None:
            return _refused("sprung arch", st_err)

        need_left = any(
            st.h_left > 1e-6
            or (st.h_crown is None and st.profile != "pointed" and st.rise > st.span / 2 + 1e-9)
            for st in stations
        )
        need_right = any(
            st.h_right > 1e-6
            or (st.h_crown is None and st.profile != "pointed" and st.rise > st.span / 2 + 1e-9)
            for st in stations
        )
        any_uneven = any(abs(st.h_left - st.h_right) > 1e-9 for st in stations)
        walls_pair, w_err = _extract_pair_walls(
            ch, ("left", "right"), need_left, need_right, any_uneven, spec, material_map
        )
        if w_err is not None:
            return _refused("sprung arch", w_err)
        assert walls_pair is not None
        wall_left, wall_right = walls_pair

        max_h = max(max(st.h_left, st.h_right) for st in stations)
        held = _restraint_kind(spec, rf, ch, max_h)
        if max_h <= 1e-6 and not (need_left or need_right):
            held = "none"
            support_tag = arch.SUPPORT
        else:
            support_tag = held

        roof_prof = _match_profile(profiles, (rf.name, "roof"))
        wall_profs = (
            _match_wall_profiles(profiles, ("left", "right"))
            if (wall_left is not None or wall_right is not None)
            else {}
        )
        growth_strain, growth_ref, growth_step, g_err = _resolve_frame_growth(
            held, lining.ring_material, roof_prof
        )
        if g_err is not None:
            return _refused("sprung arch", g_err)

        ring_crush, ring_crush_step = _profile_crushing_of(lining.ring_material, roof_prof)
        roof_prefix = f"{rf.name}: " if len(roofs) > 1 else ""
        wall_crush, wall_crush_by_face, wall_steps = _resolve_pair_wall_crushing(
            ("left", "right"), wall_left, wall_right, wall_profs
        )
        wall_notes = tuple(
            dict.fromkeys(
                (
                    *(wall_left.notes if wall_left is not None else ()),
                    *(wall_right.notes if wall_right is not None else ()),
                )
            )
        )
        for st in stations:
            where = f" at {st.name}" if st.name else ""
            if st.h_crown is not None:
                sec, u_crown, sec_err = _build_uneven_circular_section(
                    st.span,
                    st.h_left,
                    st.h_right,
                    st.h_crown,
                    st.profile,
                    lining,
                    wall_left,
                    wall_right,
                    held,
                    ends=("left", "right"),
                )
                if sec_err is not None:
                    return _refused("sprung arch", sec_err)
                assert u_crown is not None
                pos_err = _check_crown_position(
                    rf, ch, st.span, "across", u_crown, label_prefix=f"roof {rf.name!r}{where}"
                )
                if pos_err is not None:
                    return _refused("sprung arch", pos_err)
                geom_desc = (
                    f"span {st.span:.3f} m, springlines {st.h_left:.3f}/{st.h_right:.3f} m, "
                    f"crown {st.h_crown:.3f} m"
                )
            else:
                if st.profile != "pointed":
                    pos_err = _check_crown_position(
                        rf, ch, st.span, "across", 0.0, label_prefix=f"roof {rf.name!r}{where}"
                    )
                    if pos_err is not None:
                        return _refused("sprung arch", pos_err)
                sec, sec_err = _build_across_section(
                    st.span, st.rise, st.h_left, st.profile, lining, wall_left, held
                )
                if sec_err is not None:
                    return _refused("sprung arch", sec_err)
                geom_desc = (
                    f"span {st.span:.3f} m, rise {st.rise:.3f} m, springline {st.h_left:.3f} m"
                )
            assert sec is not None

            for state in STATES:
                ok, least, most, on_si = _solve_arch_section(
                    sec,
                    support_tag,
                    ring_crush,
                    wall_crush,
                    state,
                    wall_crush_by_face=wall_crush_by_face,
                )
                if on_si:
                    any_stand_in = True
                    stands[state] = None
                elif stands[state] is not None:
                    stands[state] = bool(stands[state]) and ok

                if support_tag != arch.SUPPORT:
                    numbers[f"{roof_prefix}least on the {held}{where}, {state}"] = least
                    if state == "hot":
                        numbers[f"{roof_prefix}most on the {held}{where}, hot"] = most
                else:
                    numbers[f"{roof_prefix}least push at the feet{where}, {state}"] = least

            if growth_strain is not None:
                numbers[f"{roof_prefix}ring thermal growth{where}, hot"] = st.span * growth_strain

            steps.append(
                Step(
                    name=f"Across-draft arch ({rf.name}{where})",
                    value=f"{geom_desc}, ring {lining.ring_material} "
                    f"{lining.ring_thickness:.4f} m, held by {held}",
                    formula="rigid-block limit analysis on arch ring and coursed walls",
                    reference=growth_ref,
                    note="; ".join((*lining.notes, *wall_notes)) or None,
                )
            )
        steps.extend(_profile_steps(roof_prof, growth_step, ring_crush_step, *wall_steps))

    return KilnStatics(
        "cross-section",
        stands,
        numbers,
        ON_STAND_IN if any_stand_in else None,
        tuple(steps),
    )


# ------------------------------------------------------------------------ along-draft / row arches


def _find_between_wall(spec: KilnSpec, ch_a: ChamberSpec, ch_b: ChamberSpec) -> WallSpec | None:
    pair = {ch_a.name, ch_b.name}
    for w in spec.walls:
        if pair <= set(w.between):
            return w
    return None


def _subdivide_wall_courses(
    s_lo: float,
    s_hi: float,
    foot: float,
    top: float,
    keys: list[float],
    wall_rho: float,
    tag: str,
    bodies: list[rigid.Body],
    joints: list[rigid.Joint],
    ground_idx: int,
) -> list[tuple[float, float, int]]:
    """Build level masonry courses between ``foot`` and ``top``, split at ``keys``."""
    marks = [foot, *sorted({k for k in keys if foot + 1e-4 < k < top - 1e-4}), top]
    levels: list[float] = [foot]
    for za, zb in itertools.pairwise(marks):
        n = max(1, round((zb - za) / sources.COURSE.value))
        levels.extend(za + (zb - za) * i / n for i in range(1, n + 1))

    width = s_hi - s_lo
    s_mid = (s_lo + s_hi) / 2.0
    course_records: list[tuple[float, float, int]] = []
    for k, (za, zb) in enumerate(itertools.pairwise(levels)):
        dz = zb - za
        idx = len(bodies)
        bodies.append(
            rigid.Body(
                f"{tag}, course {k + 1}",
                wall_rho * G * width * dz,
                (s_mid, (za + zb) / 2.0),
                False,
                tag,
            )
        )
        course_records.append((za, zb, idx))
        prev = ground_idx if k == 0 else course_records[k - 1][2]
        joints.append(rigid.Joint(prev, idx, ((s_lo, za), (s_hi, za)), ((0.0, 1.0),) * 2, 1.0))
    return course_records


def _course_at(records: list[tuple[float, float, int]], z: float) -> int:
    return min(records, key=lambda r: abs(0.5 * (r[0] + r[1]) - z))[2]


def _polygon_area_centroid(pts: list[tuple[float, float]]) -> tuple[float, float, float]:
    a = cx = cz = 0.0
    for (x0, z0), (x1, z1) in zip(pts, pts[1:] + pts[:1], strict=True):
        c = x0 * z1 - x1 * z0
        a += c
        cx += (x0 + x1) * c
        cz += (z0 + z1) * c
    a /= 2.0
    return abs(a), cx / (6.0 * a), cz / (6.0 * a)


def _add_end_skewback(
    side: str,
    s_in: float,
    s_out: float,
    s_e: float,
    z_spring: float,
    z_e: float,
    wall_density: float,
    wall_tag: str,
    top_course_idx: int,
    bodies: list[rigid.Body],
    joints: list[rigid.Joint],
) -> tuple[int, tuple[tuple[float, float], ...]]:
    poly = [(s_in, z_spring), (s_e, z_e), (s_out, z_e), (s_out, z_spring)]
    area, cx, cz = _polygon_area_centroid(poly)
    sk_idx = len(bodies)
    bodies.append(
        rigid.Body(f"skewback {side}", wall_density * G * area, (cx, cz), False, wall_tag)
    )
    lo_s, hi_s = min(s_in, s_out), max(s_in, s_out)
    joints.append(
        rigid.Joint(
            top_course_idx,
            sk_idx,
            ((lo_s, z_spring), (hi_s, z_spring)),
            ((0.0, 1.0),) * 2,
            1.0,
        )
    )
    return sk_idx, ((s_out, z_spring), (s_out, z_e))


def _row_vaults(
    spec: KilnSpec,
    roofs: list[RoofSpec],
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    kind = "arches along the draft"
    if len(roofs) == 1:
        rf = roofs[0]
        ch, err = _resolve_chamber(spec, rf)
        if err is not None:
            return _refused(kind, err)
        assert ch is not None
        if rf.profile is not None and rf.profile not in (*_CIRCULAR_PROFILES, "pointed"):
            return _refused(kind, f"arch profile {rf.profile!r} is not modelled along the draft")
        span, s_err = _finite_band(ch.length, f"chamber {ch.name!r} length")
        if s_err is not None:
            return _refused(kind, s_err)
        assert span is not None
        z_floor, f_err = _finite_band(
            ch.z_floor, f"chamber {ch.name!r} floor level", positive=False
        )
        if f_err is not None:
            return _refused(kind, f_err)
        assert z_floor is not None
        pair, sp_err = _springing_pair_heights(
            spec, rf, ch, z_floor, rf.springings, ("front", "back"), f"roof {rf.name!r}"
        )
        if sp_err is not None:
            return _refused(kind, sp_err)
        assert pair is not None
        h_front, h_back = pair
        h_crown: float | None = None
        if abs(h_front - h_back) > 1e-9:
            if rf.profile is not None and rf.profile not in _CIRCULAR_PROFILES:
                return _refused(
                    kind, f"arch profile {rf.profile!r} with uneven springings is not modelled"
                )
            h_crown, c_err = _uneven_crown_height(rf, z_floor, h_front, h_back, ("front", "back"))
            if c_err is not None:
                return _refused(kind, c_err)
            assert h_crown is not None
            eff_rise = h_crown - max(h_front, h_back)
        else:
            rise, r_err = _arch_rise(rf, z_floor, h_front)
            if r_err is not None:
                return _refused(kind, r_err)
            assert rise is not None
            if rf.profile == "pointed":
                if rise < span / 2.0 - 1e-9:
                    return _refused(
                        kind,
                        f"pointed arch rise {rise:.3f} m is below half the span {span / 2:.3f} m",
                    )
                eff_rise = rise
            else:
                if rise > span / 2 + 1e-9:
                    return _refused(
                        kind, f"arch rise {rise:.3f} m exceeds half the span {span / 2:.3f} m"
                    )
                eff_rise = min(rise, span / 2)
                pos_err = _check_crown_position(rf, ch, span, "along", 0.0)
                if pos_err is not None:
                    return _refused(kind, pos_err)
        lining, l_err = _extract_roof_lining(rf, spec, material_map=material_map)
        if l_err is not None:
            return _refused(kind, l_err)
        assert lining is not None
        held = _restraint_kind(spec, rf, ch, max(h_front, h_back))
        return _single_along_chamber(
            spec,
            rf,
            ch,
            span,
            eff_rise,
            h_front,
            h_back,
            h_crown,
            lining,
            held,
            kind,
            profiles,
            material_map,
        )

    items: list[_RowChamber] = []
    for rf in roofs:
        ch, err = _resolve_chamber(spec, rf)
        if err is not None:
            return _refused(kind, err)
        assert ch is not None
        if rf.profile is not None and rf.profile not in (*_CIRCULAR_PROFILES, "pointed"):
            return _refused(kind, f"arch profile {rf.profile!r} is not modelled along the draft")
        span, s_err = _finite_band(ch.length, f"chamber {ch.name!r} length")
        if s_err is not None:
            return _refused(kind, s_err)
        assert span is not None
        z_floor, height, sp_err = _springing_height(spec, rf, ch)
        if sp_err is not None:
            return _refused(kind, sp_err)
        assert z_floor is not None
        assert height is not None
        rise, r_err = _arch_rise(rf, z_floor, height)
        if r_err is not None:
            return _refused(kind, r_err)
        assert rise is not None
        if rf.profile == "pointed":
            if rise < span / 2.0 - 1e-9:
                return _refused(
                    kind, f"pointed arch rise {rise:.3f} m is below half the span {span / 2:.3f} m"
                )
            eff_rise = rise
        else:
            if rise > span / 2 + 1e-9:
                return _refused(
                    kind, f"arch rise {rise:.3f} m exceeds half the span {span / 2:.3f} m"
                )
            eff_rise = min(rise, span / 2)
        lining, l_err = _extract_roof_lining(rf, spec, material_map=material_map)
        if l_err is not None:
            return _refused(kind, l_err)
        assert lining is not None
        held = _restraint_kind(spec, rf, ch, height)
        items.append(_RowChamber(ch, rf, span, eff_rise, z_floor, z_floor + height, lining, held))

    return _solve_multi_chamber_row(spec, items, kind, profiles, material_map)


def _single_along_chamber(
    spec: KilnSpec,
    rf: RoofSpec,
    ch: ChamberSpec,
    span: float,
    rise: float,
    h_front: float,
    h_back: float,
    h_crown: float | None,
    lining: _RoofLining,
    held: str,
    kind: str,
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    uneven = h_crown is not None
    need_front = h_front > 1e-6
    need_back = h_back > 1e-6
    walls_pair, w_err = _extract_pair_walls(
        ch, ("front", "back"), need_front, need_back, uneven, spec, material_map
    )
    if w_err is not None:
        return _refused(kind, w_err)
    assert walls_pair is not None
    wall_front, wall_back = walls_pair

    max_h = max(h_front, h_back)
    eff_held = "none" if max_h <= 1e-6 else held
    roof_prof = _match_profile(profiles, (rf.name, "roof"))
    wall_profs = (
        _match_wall_profiles(profiles, ("front", "back"))
        if (wall_front is not None or wall_back is not None)
        else {}
    )
    growth_strain, growth_ref, growth_step, g_err = _resolve_frame_growth(
        eff_held, lining.ring_material, roof_prof
    )
    if g_err is not None:
        return _refused(kind, g_err)
    ring_crush, ring_crush_step = _profile_crushing_of(lining.ring_material, roof_prof)
    wall_crush, wall_crush_by_face, wall_steps = _resolve_pair_wall_crushing(
        ("front", "back"), wall_front, wall_back, wall_profs
    )
    if h_crown is not None:
        sec, u_crown, sec_err = _build_uneven_circular_section(
            span,
            h_front,
            h_back,
            h_crown,
            rf.profile,
            lining,
            wall_front,
            wall_back,
            eff_held,
            ends=("front", "back"),
        )
        if sec_err is not None:
            return _refused(kind, sec_err)
        assert u_crown is not None
        pos_err = _check_crown_position(rf, ch, span, "along", u_crown)
        if pos_err is not None:
            return _refused(kind, pos_err)
        geom_desc = (
            f"span {span:.3f} m, springlines {h_front:.3f}/{h_back:.3f} m, crown {h_crown:.3f} m"
        )
    else:
        sec, sec_err = _build_across_section(
            span, rise, h_front, rf.profile, lining, wall_front, eff_held
        )
        assert sec_err is None
        geom_desc = f"span {span:.3f} m, rise {rise:.3f} m"
    assert sec is not None
    support_tag = arch.SUPPORT if eff_held == "none" else eff_held
    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    any_si = False
    for state in STATES:
        ok, least, most, on_si = _solve_arch_section(
            sec,
            support_tag,
            ring_crush,
            wall_crush,
            state,
            wall_crush_by_face=wall_crush_by_face,
        )
        if on_si:
            any_si = True
            stands[state] = None
        else:
            stands[state] = ok
        if support_tag != arch.SUPPORT:
            numbers[f"least on the {eff_held}, {state}"] = least
            if state == "hot":
                numbers[f"most on the {eff_held}, hot"] = most
        else:
            numbers[f"least push at the feet, {state}"] = least
    if growth_strain is not None:
        numbers["ring thermal growth, hot"] = span * growth_strain
    steps = (
        Step(
            name="Along-draft arch",
            value=f"{geom_desc}, held by {eff_held}",
            formula="rigid-block limit analysis along the draft",
            reference=growth_ref,
            note="; ".join(lining.notes) if lining.notes else None,
        ),
        *_profile_steps(roof_prof, growth_step, ring_crush_step, *wall_steps),
    )
    return KilnStatics(kind, stands, numbers, ON_STAND_IN if any_si else None, steps)


def _resolve_row_walls(
    spec: KilnSpec,
    items: list[_RowChamber],
    material_map: Mapping[str, str] | None = None,
) -> tuple[list[_WallLining] | None, str | None]:
    front_w, f_err = _extract_wall_lining(
        items[0].chamber, ("front",), spec, material_map=material_map
    )
    if f_err is not None:
        return None, f_err
    assert front_w is not None
    walls = [front_w]
    for a, b in itertools.pairwise(items):
        shared = _find_between_wall(spec, a.chamber, b.chamber)
        if shared is None:
            return (
                None,
                f"no shared wall defined between {a.chamber.name!r} and {b.chamber.name!r}",
            )
        resolved, notes, w_err = _extract_lining_layers(
            shared.lining,
            f"shared wall {shared.name!r}",
            spec,
            material_map=material_map,
            part_name=shared.name,
        )
        if w_err is not None:
            return None, w_err
        total_t = sum(d.thickness for d in resolved)
        mean_rho = sum(d.density * d.thickness for d in resolved) / total_t
        walls.append(
            _WallLining(total_t, mean_rho, tuple(d.material_id for d in resolved), tuple(notes))
        )
    back_w, b_err = _extract_wall_lining(
        items[-1].chamber, ("back",), spec, material_map=material_map
    )
    if b_err is not None:
        return None, b_err
    assert back_w is not None
    walls.append(back_w)
    return walls, None


def _solve_multi_chamber_row(
    spec: KilnSpec,
    items: list[_RowChamber],
    kind: str,
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    walls, w_err = _resolve_row_walls(spec, items, material_map=material_map)
    if w_err is not None:
        return _refused(kind, w_err)
    assert walls is not None

    held = "buttress" if any(it.held == "buttress" for it in items) else "frame"
    profile_steps: list[Step] = []
    ring_crushes: dict[str, float | None] = {}
    for i, it in enumerate(items):
        roof_prof = _match_profile(profiles, (it.roof.name, "roof"))
        _, _, growth_step, g_err = _resolve_frame_growth(held, it.lining.ring_material, roof_prof)
        if g_err is not None:
            return _refused(kind, g_err)
        rc, rc_step = _profile_crushing_of(it.lining.ring_material, roof_prof)
        ring_crushes[f"voussoir {i}"] = rc
        profile_steps.extend(_profile_steps(roof_prof, growth_step, rc_step))

    bodies: list[rigid.Body] = [rigid.Body("ground", 0.0, (0.0, -0.1), True, "ground")]
    joints: list[rigid.Joint] = []
    ground_idx = 0

    wall_s: list[tuple[float, float]] = []
    cur = 0.0
    for idx, wl in enumerate(walls):
        wall_s.append((cur, cur + wl.thickness))
        cur += wl.thickness
        if idx < len(items):
            cur += items[idx].span
    shift = cur / 2.0

    wall_courses: list[list[tuple[float, float, int]]] = []
    wall_crushes: dict[str, float | None] = {}
    for k, wl in enumerate(walls):
        s_lo, s_hi = wall_s[k][0] - shift, wall_s[k][1] - shift
        adj = (
            [items[0]] if k == 0 else ([items[-1]] if k == len(items) else [items[k - 1], items[k]])
        )
        foot = min(it.z_floor for it in adj)
        springs = [it.z_spring for it in adj]
        top = max(max(springs), foot + sources.COURSE.value)
        tag = f"wall {k}"
        w_faces: tuple[str, ...] = ("front",) if k == 0 else (("back",) if k == len(items) else ())
        w_profs = _match_wall_profiles(profiles, w_faces) if w_faces else {}
        wc, _, w_steps = _resolve_wall_crushing(wl.materials, w_profs)
        wall_crushes[tag] = wc
        profile_steps.extend(w_steps)
        wall_courses.append(
            _subdivide_wall_courses(
                s_lo, s_hi, foot, top, springs, wl.density, tag, bodies, joints, ground_idx
            )
        )

    end_holders: dict[str, list[tuple[int, tuple[tuple[float, float], ...]]]] = {
        "front": [],
        "back": [],
    }
    for i, it in enumerate(items):
        s_mid = (wall_s[i][1] - shift) + it.span / 2.0
        if it.roof.profile == "pointed":
            asec = _pointed_ring_section(
                it.span,
                it.rise,
                it.lining.ring_thickness,
                it.lining.ring_density,
                overburden=it.lining.overburden,
                depth=1.0,
                voussoirs=30,
                centre_z=it.z_spring,
            )
            n_v = len(asec.bodies) - 2
            skewed = False
            ro = 0.0
            zc = it.z_spring
            half_angle = math.pi / 2.0
        else:
            ring = arch.ArchRing.from_span_rise(
                it.span,
                it.rise,
                it.lining.ring_thickness,
                it.lining.ring_density,
                depth=1.0,
                voussoirs=30,
                overburden=it.lining.overburden,
            )
            zc = it.z_spring - ring.radius * math.cos(ring.half_angle)
            asec = ring.section(centre_z=zc)
            n_v = ring.voussoirs
            skewed = ring.half_angle < math.pi / 2 - 1e-9
            ro = ring.radius + ring.thickness
            half_angle = ring.half_angle

        v_tag = f"voussoir {i}"
        v_offset = len(bodies)
        for b in asec.bodies[:n_v]:
            loads = tuple((lx + s_mid, lz, fx, fz) for lx, lz, fx, fz in b.loads)
            bodies.append(
                rigid.Body(
                    f"ch{i + 1} {b.name}",
                    b.weight,
                    (b.centroid[0] + s_mid, b.centroid[1]),
                    False,
                    v_tag,
                    loads=loads,
                )
            )
        for j in asec.joints[1:-1]:
            pts = tuple((px + s_mid, pz) for px, pz in j.points)
            joints.append(rigid.Joint(j.a + v_offset, j.b + v_offset, pts, j.normals, 1.0))

        j_front = asec.joints[-1]
        f_pts = tuple((px + s_mid, pz) for px, pz in j_front.points)
        front_holder = _course_at(wall_courses[i], it.z_spring)
        if i == 0 and skewed and abs(it.z_spring - wall_courses[0][-1][1]) < 1e-4:
            s_lo0, s_hi0 = wall_s[0][0] - shift, wall_s[0][1] - shift
            s_e = max(s_lo0, s_mid - ro * math.sin(half_angle))
            z_e = zc + ro * math.cos(half_angle)
            front_holder, face = _add_end_skewback(
                "front",
                s_hi0,
                s_lo0,
                s_e,
                it.z_spring,
                z_e,
                walls[0].density,
                "wall 0",
                wall_courses[0][-1][2],
                bodies,
                joints,
            )
            end_holders["front"].append((front_holder, face))
        joints.append(rigid.Joint(j_front.a + v_offset, front_holder, f_pts, j_front.normals, 1.0))

        j_back = asec.joints[0]
        b_pts = tuple((px + s_mid, pz) for px, pz in j_back.points)
        back_holder = _course_at(wall_courses[i + 1], it.z_spring)
        if i == len(items) - 1 and skewed and abs(it.z_spring - wall_courses[-1][-1][1]) < 1e-4:
            s_lom, s_him = wall_s[-1][0] - shift, wall_s[-1][1] - shift
            s_e = min(s_him, s_mid + ro * math.sin(half_angle))
            z_e = zc + ro * math.cos(half_angle)
            back_holder, face = _add_end_skewback(
                "back",
                s_lom,
                s_him,
                s_e,
                it.z_spring,
                z_e,
                walls[-1].density,
                f"wall {len(items)}",
                wall_courses[-1][-1][2],
                bodies,
                joints,
            )
            end_holders["back"].append((back_holder, face))
        joints.append(rigid.Joint(back_holder, j_back.b + v_offset, b_pts, j_back.normals, 1.0))

    s_front_out = wall_s[0][0] - shift
    s_back_out = wall_s[-1][1] - shift
    if held == "buttress":
        end_holders["front"] = [
            (idx, ((s_front_out, za), (s_front_out, zb))) for za, zb, idx in wall_courses[0]
        ] + end_holders["front"]
        end_holders["back"] = [
            (idx, ((s_back_out, za), (s_back_out, zb))) for za, zb, idx in wall_courses[-1]
        ] + end_holders["back"]
    else:
        for end, recs, s_out in (
            ("front", wall_courses[0], s_front_out),
            ("back", wall_courses[-1], s_back_out),
        ):
            if not end_holders[end]:
                za, zb, idx = recs[-1]
                end_holders[end].append((idx, ((s_out, za), (s_out, zb))))

    for end, x_pos, nx in (("front", s_front_out - 0.1, 1.0), ("back", s_back_out + 0.1, -1.0)):
        sup_idx = len(bodies)
        bodies.append(
            rigid.Body(f"{held} {end}", 0.0, (x_pos, items[0].z_spring), True, f"{held} {end}")
        )
        for target_idx, pts in end_holders[end]:
            joints.append(rigid.Joint(sup_idx, target_idx, pts, ((nx, 0.0),) * 2, 1.0))

    sec = rigid.Section(tuple(bodies), tuple(joints), 1.0)
    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    any_si = False
    for state in STATES:
        mu = (sources.MU_COLD if state == "cold" else sources.MU_HOT).value
        mus: list[float] = []
        crushes: list[float | None] = []
        for j in sec.joints:
            ta, tb = sec.bodies[j.a].tag, sec.bodies[j.b].tag
            at_sup = ta.startswith(("frame", "buttress")) or tb.startswith(("frame", "buttress"))
            mus.append(0.0 if at_sup else mu)
            limits: list[float] = []
            if state == "hot" and not at_sup:
                for t in (ta, tb):
                    if t in ring_crushes and (rc := ring_crushes[t]) is not None:
                        limits.append(rc)
                    elif t in wall_crushes and (wc := wall_crushes[t]) is not None:
                        limits.append(wc)
            crushes.append(min(limits) if limits else None)

        has_crush = state == "hot" and any(c is not None for c in crushes)
        p = rigid.Problem(sec, tuple(mus), tuple(crushes) if has_crush else ())
        asm = rigid.assemble(p)
        ends = {
            end: rigid.force_on(asm, sec, f"{held} {end}", 0, outward=True)
            for end in ("front", "back")
        }
        cost = ends["front"] + ends["back"]
        lo = rigid.solve(p, cost, 1)
        ok = lo.status is rigid.Status.OPTIMAL
        on_si = (
            state == "hot"
            and not ok
            and has_crush
            and rigid.solve(rigid.Problem(sec, tuple(mus))).status is rigid.Status.OPTIMAL
        )
        if on_si:
            any_si = True
            stands[state] = None
        else:
            stands[state] = ok
        for end, cvec in ends.items():
            numbers[f"least on the {held} at the {end}, {state}"] = (
                float(cvec @ lo.x) if lo.x is not None else math.nan
            )
        if state == "hot":
            hi = rigid.solve(p, cost, -1)
            for end, cvec in ends.items():
                numbers[f"most on the {held} at the {end}, hot"] = (
                    float(cvec @ hi.x) if hi.x is not None else hi.value
                )

    steps = (
        Step(
            name="Section along the row",
            value=f"{len(items)} chambers along the draft, held at the ends by {held}",
            formula="coupled rigid-block LP across all chamber arches and shared walls",
        ),
        *profile_steps,
    )
    return KilnStatics(kind, stands, numbers, ON_STAND_IN if any_si else None, steps)


def _mixed_vaults(
    spec: KilnSpec,
    across: list[RoofSpec],
    along: list[RoofSpec],
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    r_across = _across_vaults(spec, across, profiles, material_map)
    if r_across.missing is not None and r_across.all_stand is None:
        return r_across
    r_along = _row_vaults(spec, along, profiles, material_map)
    if r_along.missing is not None and r_along.all_stand is None:
        return r_along

    stands: dict[str, bool | None] = {}
    for s in STATES:
        va, vb = r_across.stands[s], r_along.stands[s]
        stands[s] = None if va is None or vb is None else bool(va) and bool(vb)
    numbers = {**r_across.numbers, **r_along.numbers}
    missing = r_across.missing or r_along.missing
    return KilnStatics(
        "mixed across/along vaults",
        stands,
        numbers,
        missing,
        (*r_across.steps, *r_along.steps),
    )


# --------------------------------------------------------------------------------- crossing vaults


@dataclass(frozen=True)
class _CrossTube:
    span: float
    rise: float
    springline: float

    @property
    def radius(self) -> float:
        return (self.span * self.span / 4.0 + self.rise * self.rise) / (2.0 * self.rise)

    @property
    def centre_z(self) -> float:
        return self.springline + self.rise - self.radius


@dataclass(frozen=True)
class _CrossVaults:
    main: _CrossTube
    cross: _CrossTube
    shell: float
    over: tuple[arch.Overburden, ...]
    density: float
    material: str

    @property
    def crown(self) -> float:
        return max(t.springline + t.rise for t in (self.main, self.cross)) + self.shell

    def _circle(self, tube: _CrossTube, u: float, out: float) -> float:
        under = (tube.radius + out) ** 2 - u * u
        return tube.centre_z + math.sqrt(under) if under > 0.0 else -math.inf

    def top(self, x: float, y: float, out: float = 0.0) -> float:
        return max(self._circle(self.main, x, out), self._circle(self.cross, y, out))

    def own(self, family: int, x: float, y: float) -> bool:
        zm = self._circle(self.main, x, 0.0)
        zc = self._circle(self.cross, y, 0.0)
        return zm >= zc if family == 0 else zc > zm


@dataclass(frozen=True)
class _CrossSlice:
    family: int
    at: float
    width: float
    loads: tuple[tuple[float, float], ...]
    joints: tuple[tuple[tuple[float, float], tuple[float, float]], ...]


def _cut_cross_slice(v: _CrossVaults, family: int, at: float, width: float) -> _CrossSlice:
    tube = v.main if family == 0 else v.cross
    h, t = v.main.springline, v.shell

    def point(s: float) -> tuple[float, float]:
        return (s, at) if family == 0 else (at, s)

    def lower(s: float) -> float:
        return max(v.top(*point(s)), h)

    def upper(s: float, out: float = t) -> float:
        return v.top(*point(s), out)

    def joint(s: float) -> tuple[tuple[float, float], tuple[float, float]]:
        z0 = lower(s)
        if not v.own(family, *point(s)):
            return (s, z0), (s, upper(s))
        dx, dz = s, z0 - tube.centre_z
        n = math.hypot(dx, dz)
        dx, dz = dx / n, dz / n
        lo, hi = 0.0, (v.crown - z0) / dz
        for _ in range(60):
            mid = (lo + hi) / 2.0
            lo, hi = (mid, hi) if z0 + mid * dz < upper(s + mid * dx) else (lo, mid)
        return (s, z0), (s + hi * dx, z0 + hi * dz)

    a, b = -tube.span / 2.0, tube.span / 2.0
    grid = np.linspace(a, b, 2001)
    owns = [v.own(family, *point(float(s))) for s in grid]
    creases = [
        float(grid[i] + grid[i + 1]) / 2.0 for i in range(len(grid) - 1) if owns[i] != owns[i + 1]
    ]
    m = max(2, round((b - a) / sources.COURSE.value))
    stations = [a + (b - a) * j / m for j in range(m + 1)]
    keep = [
        a,
        *(s for s in stations[1:-1] if all(abs(s - c) > _CROSS_CREASE * t for c in creases)),
        b,
    ]
    joints = tuple(joint(s) for s in keep)
    loads: list[tuple[float, float]] = []
    for (lo_a, up_a), (lo_b, up_b) in itertools.pairwise(joints):
        below = [(float(s), lower(float(s))) for s in np.linspace(lo_a[0], lo_b[0], _CROSS_SAMPLES)]
        above = [(float(s), upper(float(s))) for s in np.linspace(up_b[0], up_a[0], _CROSS_SAMPLES)]
        outline = [*below, up_b, *above[1:-1], up_a]
        area, cs, _ = _polygon_area_centroid(outline)
        parts = [(v.density * area, cs)]
        rim = t
        for ob in v.over:
            ss = np.linspace(up_a[0], up_b[0], _CROSS_SAMPLES)
            layer = [
                *((float(s), upper(float(s), rim)) for s in ss),
                *((float(s), upper(float(s), rim + ob.thickness)) for s in ss[::-1]),
            ]
            o_area, o_cs, _ = _polygon_area_centroid(layer)
            parts.append((ob.density * o_area, o_cs))
            rim += ob.thickness
        mass = sum(p for p, _ in parts)
        loads.append((mass * G * width / 2.0, sum(p * s for p, s in parts) / mass))
    return _CrossSlice(family, at, width, tuple(loads), joints)


def _cross_slice_problem(
    sl: _CrossSlice, material: str, state: str, crushing: bool, ring_crush: float | None = None
) -> rigid.Problem:
    bodies = [
        rigid.Body(
            f"voussoir {k + 1} of the slice at {sl.at:.3f} m", w, (s, 0.0), material=material
        )
        for k, (w, s) in enumerate(sl.loads)
    ]
    (first, _), (last, _) = sl.joints[0], sl.joints[-1]
    bodies.append(
        rigid.Body("the wall at the low end", 0.0, (first[0] - 0.1, first[1]), True, _CROSS_END)
    )
    bodies.append(
        rigid.Body("the wall at the high end", 0.0, (last[0] + 0.1, last[1]), True, _CROSS_END)
    )
    nv = len(sl.loads)
    joints: list[rigid.Joint] = []
    for j, (lo, up) in enumerate(sl.joints):
        ln = math.hypot(up[0] - lo[0], up[1] - lo[1])
        normal = ((up[1] - lo[1]) / ln, (lo[0] - up[0]) / ln)
        joints.append(
            rigid.Joint(
                nv if j == 0 else j - 1,
                nv + 1 if j == nv else j,
                (lo, up),
                (normal, normal),
                sl.width,
            )
        )
    mu = (sources.MU_COLD if state == "cold" else sources.MU_HOT).value
    crush: tuple[float | None, ...] = ()
    if state == "hot" and ring_crush is not None and crushing:
        crush = (ring_crush / 2.0,) * len(joints)
    return rigid.Problem(
        rigid.Section(tuple(bodies), tuple(joints), sl.width), (mu,) * len(joints), crush
    )


def _cross_holding(sl: _CrossSlice, s: float) -> int:
    k = bisect.bisect_right([lo[0] for lo, _ in sl.joints], s) - 1
    return min(max(k, 0), len(sl.loads) - 1)


def _solve_cross_grid(
    sls: list[_CrossSlice],
    material: str,
    state: str,
    crushing: bool,
    ring_crush: float | None = None,
) -> tuple[bool, float]:
    probs = [_cross_slice_problem(sl, material, state, crushing, ring_crush) for sl in sls]
    asms = [rigid.assemble(p) for p in probs]
    cols = [0, *itertools.accumulate(a.nvar for a in asms)]
    rows = [0, *itertools.accumulate(len(a.b_eq) for a in asms)]
    across = [k for k, sl in enumerate(sls) if sl.family == 0]
    along = [k for k, sl in enumerate(sls) if sl.family == 1]
    r: list[int] = []
    c: list[int] = []
    v: list[float] = []
    for k, (i, j) in enumerate(itertools.product(across, along)):
        x, y = sls[j].at, sls[i].at
        ri, rj = rows[i] + 3 * _cross_holding(sls[i], x), rows[j] + 3 * _cross_holding(sls[j], y)
        r += [ri + 1, ri + 2, rj + 1, rj + 2]
        c += [k] * 4
        v += [1.0, x, -1.0, -y]
    nc = len(across) * len(along)
    extra = nc + 1
    eq: Any = sparse.block_diag([a.a_eq for a in asms], format="csr")
    couple = sparse.csr_array((v, (r, c)), shape=(rows[-1], extra))
    a_eq: Any = sparse.hstack([eq, couple], format="csr")
    pr: list[int] = []
    pc: list[int] = []
    pv: list[float] = []
    for k, (sl, p, a) in enumerate(zip(sls, probs, asms, strict=True)):
        push = rigid.force_on(a, p.section, _CROSS_END, 0, outward=True) / sl.width / 2.0
        for col in np.flatnonzero(push):
            pr.append(k)
            pc.append(cols[k] + int(col))
            pv.append(float(push[col]))
        pr.append(k)
        pc.append(cols[-1] + nc)
        pv.append(-1.0)
    ub: Any = sparse.block_diag([a.a_ub for a in asms], format="csr")
    peak = sparse.csr_array((pv, (pr, pc)), shape=(len(sls), cols[-1] + extra))
    a_ub: Any = sparse.vstack(
        [sparse.hstack([ub, sparse.csr_array((ub.shape[0], extra))]), peak], format="csr"
    )
    b_ub = np.concatenate([*(a.b_ub for a in asms), np.zeros(len(sls))])
    b_eq = np.concatenate([a.b_eq for a in asms])
    bounds: list[tuple[float | None, float | None]] = [
        bound for a in asms for bound in [(0.0, None), (None, None)] * len(a.points)
    ]
    bounds += [(None, None)] * nc + [(0.0, None)]
    cost = np.zeros(cols[-1] + extra)
    cost[-1] = 1.0
    res: Any = linprog(
        cost, A_ub=a_ub, b_ub=b_ub, A_eq=a_eq, b_eq=b_eq, bounds=bounds, method="highs"
    )
    ok = int(res.status) == 0
    return ok, float(res.x[-1]) if ok else math.nan


def _crossing_vault(
    spec: KilnSpec,
    roofs: list[RoofSpec],
    profiles: Mapping[str, FaceThermalProfile] | None = None,
    material_map: Mapping[str, str] | None = None,
) -> KilnStatics:
    kind = "crossing vault"
    if len(roofs) != 2:
        return _refused(kind, "a crossing vault requires exactly two intersecting vaults")
    cross_refs = [rf for rf in roofs if rf.crosses is not None]
    if len(cross_refs) != 1:
        return _refused(kind, "exactly one vault must name the crossing vault via 'crosses'")
    rf_a = cross_refs[0]
    rf_b = next((rf for rf in roofs if rf.name == rf_a.crosses), None)
    if rf_b is None:
        return _refused(kind, f"crossing target {rf_a.crosses!r} not found among spec roofs")
    if rf_a.form != "vault" or rf_b.form != "vault":
        return _refused(kind, "both crossing roofs must have form 'vault'")

    ch_a, err_a = _resolve_chamber(spec, rf_a)
    if err_a is not None:
        return _refused(kind, err_a)
    ch_b, err_b = _resolve_chamber(spec, rf_b)
    if err_b is not None:
        return _refused(kind, err_b)
    assert ch_a is not None
    assert ch_b is not None
    if ch_a.name != ch_b.name:
        return _refused(kind, "crossing vaults must cover the same chamber")
    if ch_a.plan not in ("rectangle", None):
        return _refused(kind, f"a crossing vault over a {ch_a.plan} plan is not modelled")

    if {rf_a.spans, rf_b.spans} != {"across", "along"}:
        return _refused(kind, "crossing vaults must span orthogonally ('across' and 'along')")
    rf_across, rf_along = (rf_a, rf_b) if rf_a.spans == "across" else (rf_b, rf_a)
    for rf in (rf_across, rf_along):
        if rf.profile is not None and rf.profile not in _CIRCULAR_PROFILES:
            return _refused(kind, f"crossing vault profile {rf.profile!r} is not circular")

    width, w_err = _finite_band(ch_a.width, f"chamber {ch_a.name!r} width")
    if w_err is not None:
        return _refused(kind, w_err)
    length, len_err = _finite_band(ch_a.length, f"chamber {ch_a.name!r} length")
    if len_err is not None:
        return _refused(kind, len_err)
    assert width is not None
    assert length is not None

    zf_ac, h_ac, sp_err_ac = _springing_height(spec, rf_across, ch_a)
    if sp_err_ac is not None:
        return _refused(kind, sp_err_ac)
    zf_al, h_al, sp_err_al = _springing_height(spec, rf_along, ch_a)
    if sp_err_al is not None:
        return _refused(kind, sp_err_al)
    assert zf_ac is not None
    assert h_ac is not None
    assert zf_al is not None
    assert h_al is not None
    if abs(h_ac - h_al) > 1e-3:
        return _refused(kind, "crossing vaults with different springlines are not modelled")

    if h_ac > 1e-6 and _restraint_kind(spec, rf_across, ch_a, h_ac) != "buttress":
        return _refused(
            kind, "a crossing vault held by a frame isn't modelled: no frame holds the caps"
        )

    rise_ac, r_err_ac = _arch_rise(rf_across, zf_ac, h_ac)
    if r_err_ac is not None:
        return _refused(kind, r_err_ac)
    rise_al, r_err_al = _arch_rise(rf_along, zf_al, h_al)
    if r_err_al is not None:
        return _refused(kind, r_err_al)
    assert rise_ac is not None
    assert rise_al is not None
    if rise_ac > width / 2.0 + 1e-9:
        return _refused(kind, f"across rise {rise_ac:.3f} m exceeds half width {width / 2:.3f} m")
    if rise_al > length / 2.0 + 1e-9:
        return _refused(kind, f"along rise {rise_al:.3f} m exceeds half length {length / 2:.3f} m")

    lin_ac, l_err_ac = _extract_roof_lining(rf_across, spec, material_map=material_map)
    if l_err_ac is not None:
        return _refused(kind, l_err_ac)
    lin_al, l_err_al = _extract_roof_lining(rf_along, spec, material_map=material_map)
    if l_err_al is not None:
        return _refused(kind, l_err_al)
    assert lin_ac is not None
    assert lin_al is not None
    if (
        lin_ac.ring_material != lin_al.ring_material
        or abs(lin_ac.ring_thickness - lin_al.ring_thickness) > 1e-6
    ):
        return _refused(
            kind, "crossing vaults with differing shell materials or thicknesses are not modelled"
        )

    vaults = _CrossVaults(
        _CrossTube(width, min(rise_ac, width / 2.0), h_ac),
        _CrossTube(length, min(rise_al, length / 2.0), h_ac),
        lin_ac.ring_thickness,
        lin_ac.overburden,
        lin_ac.ring_density,
        lin_ac.ring_material,
    )
    sls: list[_CrossSlice] = []
    for family, other_span in ((0, length), (1, width)):
        sw = other_span / _CROSS_SLICES
        for k in range(_CROSS_SLICES):
            sls.append(_cut_cross_slice(vaults, family, -other_span / 2.0 + (k + 0.5) * sw, sw))

    roof_prof = _match_profile(profiles, (rf_across.name, rf_along.name, "roof"))
    ring_crush, ring_crush_step = _profile_crushing_of(lin_ac.ring_material, roof_prof)
    stands: dict[str, bool | None] = {}
    numbers: dict[str, float] = {}
    steps: list[Step] = []
    any_si = False
    notes = "; ".join(dict.fromkeys((*lin_ac.notes, *lin_al.notes)))
    for state in STATES:
        ok, peak = _solve_cross_grid(
            sls, lin_ac.ring_material, state, crushing=True, ring_crush=ring_crush
        )
        on_si = (
            not ok
            and state == "hot"
            and _solve_cross_grid(
                sls, lin_ac.ring_material, state, crushing=False, ring_crush=ring_crush
            )[0]
        )
        if on_si:
            any_si = True
        stands[state] = None if on_si else ok
        numbers[f"least peak push on the walls, {state}"] = peak
        steps.append(
            Step(
                name=f"The crossing vault in slices both ways ({state})",
                value=f"{_CROSS_SLICES} slices each way, {sum(len(s.loads) for s in sls)} "
                f"voussoirs: " + ("an admissible state" if ok else "none"),
                formula="orthogonal groin slices coupled at crossings "
                "(Heyman 1966; Avelino et al. 2020)",
                note=notes or None,
            )
        )

    steps.extend(_profile_steps(roof_prof, ring_crush_step))
    return KilnStatics(kind, stands, numbers, ON_STAND_IN if any_si else None, tuple(steps))
