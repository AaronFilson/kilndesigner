"""Direct ``schema: 3`` resolved YAML -> ``kilndesigner.v2.spec.KilnSpec`` adapter.

Derives SI banded geometry, lining layers (validated against ``kilndesigner.library``), roofs,
restraints, heating hardware, flues, chimneys, settings, and target cone/temperature directly from
``schema: 3`` YAML via ``kilndesigner.resolved.build`` without importing ``v2.geometry`` or
falling back to archived ``design2`` files.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import yaml

from kilndesigner import cones, library
from kilndesigner.resolved import build
from kilndesigner.resolved.surface import RESOLVED_TO_DESIGN2, default_resolved_dir
from kilndesigner.units import Q_, parse_quantity, si
from kilndesigner.v2.spec import (
    Band,
    BurnersSpec,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    ElementsSpec,
    FireboxSpec,
    FiringSpec,
    FlueSpec,
    FuelSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    MissingField,
    MovingSpec,
    OilDripSpec,
    OpeningSpec,
    RestraintSpec,
    RoofSpec,
    SettingSpec,
    ShellSpec,
    SiteSpec,
    SpringingSpec,
    TargetSpec,
)

_ELECTRIC_KINDS = frozenset({"box-electric", "round-electric"})
_UPDRAFT_KINDS = frozenset({"updraft-box", "updraft-car", "round-open", "vault-updraft"})
_DOWNDRAFT_KINDS = frozenset({"downdraft-fuel", "box-gas", "round-fuel", "round-downdraft"})
_ROUND_KINDS = frozenset({"round-fuel", "round-open", "round-downdraft"})
_EARTH_BANKED_KINDS = frozenset({"groundhog", "tube-kiln"})

_DEFAULT_HOT_MAT = "ifb-k26"
_DEFAULT_DENSE_MAT = "firebrick-medium-duty-smithfield"
_DEFAULT_CHIMNEY_MAT = "building-brick-common"
_FALLBACK_TEMP_K = 1558.15  # Cone 10 at 60 C/h


def _pt(value: float) -> Band:
    v = float(value)
    return Band(lo=v, hi=v, nominal=v)


def _slug(name: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-") or "resolved-kiln"


def _raw_val(section: dict[str, Any] | None, key: str) -> Any:
    if not isinstance(section, dict):
        return None
    entry = section.get(key)
    if isinstance(entry, dict) and "value" in entry:
        return entry["value"]
    return entry


def _qty_si(raw: Any, target_unit: str) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        return float(raw) if target_unit == "" else None
    text = str(raw).strip()
    if not text:
        return None
    try:
        q = parse_quantity(text)
        return float(si(q, target_unit))
    except Exception:
        return None


def _qty_temp_k(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        return float(raw)
    text = str(raw).strip()
    if not text:
        return None
    try:
        q = parse_quantity(text)
        return float(si(q, "K"))
    except Exception:
        return None


def _pos_float(geom: Any, *names: str) -> float | None:
    for name in names:
        val = getattr(geom, name, None)
        if (
            isinstance(val, int | float)
            and not isinstance(val, bool)
            and math.isfinite(val)
            and float(val) > 0.0
        ):
            return float(val)
    return None


def _nonneg_float(geom: Any, *names: str) -> float | None:
    for name in names:
        val = getattr(geom, name, None)
        if (
            isinstance(val, int | float)
            and not isinstance(val, bool)
            and math.isfinite(val)
            and float(val) >= 0.0
        ):
            return float(val)
    return None


def _mat_layer(
    raw_id: Any,
    thickness_m: float,
    role: str,
    missing: list[MissingField],
    path: str,
    *,
    default_id: str = _DEFAULT_HOT_MAT,
) -> LayerSpec:
    candidate = str(raw_id).strip() if raw_id is not None else ""
    if candidate:
        try:
            mat = library.material(candidate)
            return LayerSpec(
                material=mat.kind,
                library=candidate,
                mix=None,
                thickness=_pt(thickness_m),
                role=role,
                bonded=False,
            )
        except library.UnknownEntryError:
            missing.append(
                MissingField(
                    path=path,
                    reason=f"choice: unknown library material {candidate!r}, used {default_id!r}",
                )
            )
    else:
        missing.append(
            MissingField(
                path=path,
                reason=f"choice: material omitted in schema: 3 YAML, used {default_id!r}",
            )
        )
    fallback = library.material(default_id)
    return LayerSpec(
        material=fallback.kind,
        library=default_id,
        mix=None,
        thickness=_pt(thickness_m),
        role=role,
        bonded=False,
    )


def _lining_from_layers(
    name: str,
    faces: tuple[str, ...],
    layers: list[LayerSpec],
    *,
    z_from: float = 0.0,
    z_to: float | None = None,
    backing_by: str | None = None,
) -> LiningSpec:
    total = sum(ly.thickness.point for ly in layers if ly.thickness is not None)
    return LiningSpec(
        name=name,
        faces=faces,
        z_from=_pt(z_from),
        z_to=_pt(z_to) if z_to is not None else None,
        total_thickness=_pt(total) if total > 0.0 else None,
        layers=tuple(layers),
        backing_by=backing_by,
        backing_part=None,
    )


def _resolve_yaml_path(model_id: str, resolved_dir: Path | None = None) -> Path:
    if (
        not model_id
        or "\x00" in model_id
        or model_id.startswith(".")
        or "/" in model_id
        or "\\" in model_id
        or ".." in model_id
    ):
        raise FileNotFoundError(f"no such resolved model {model_id!r} (not found)")
    root = (resolved_dir or default_resolved_dir()).resolve()
    path = (root / f"{model_id}.yaml").resolve()
    if not path.is_relative_to(root) or path.parent != root or not path.is_file():
        raise FileNotFoundError(f"no such resolved model {model_id!r} (not found)")
    return path


def _chamber_geometry(
    kind: str, geom: Any
) -> tuple[str, float, float, float | None, int | None, float, str, str | None, float]:
    """Return ``(plan, length, width, diameter, sides, height, roof_form, roof_profile, rise)``."""
    if kind == "round-electric":
        sides = int(geom.sides)
        half_ang = math.pi / sides
        dia = 2.0 * (float(geom.face) / (2.0 * math.tan(half_ang)) - float(geom.wall))
        height = float(geom.courses) * float(geom.course)
        return "polygon", dia, dia, dia, sides, height, "flat", "flat", 0.0

    if kind in _ROUND_KINDS:
        dia = _pos_float(geom, "diameter") or 1.0
        height = _pos_float(geom, "height") or 1.0
        if kind == "round-open":
            cover = _nonneg_float(geom, "cover_thickness") or 0.0
            form = "flat" if cover > 0.0 else "open"
            return "circle", dia, dia, dia, None, height, form, form, 0.0
        rise = _pos_float(geom, "dome_rise") or (0.3 * dia)
        return "circle", dia, dia, dia, None, height, "dome", "dome-on-round-plan", rise

    if kind == "box-electric":
        w = _pos_float(geom, "width") or 0.6
        d = _pos_float(geom, "depth") or 0.6
        h = _pos_float(geom, "height") or 0.6
        return "rectangle", d, w, None, None, h, "flat", "flat", 0.0

    if kind == "catenary":
        w = _pos_float(geom, "width") or 1.0
        d = _pos_float(geom, "depth") or 1.0
        h = _pos_float(geom, "height") or 1.2
        return "rectangle", d, w, None, None, 0.0, "vault", "catenary", h

    if kind == "groundhog":
        w = _pos_float(geom, "width") or 2.0
        ln = (_pos_float(geom, "length") or 3.0) + (_nonneg_float(geom, "firebox") or 0.0)
        crown = _pos_float(geom, "crown") or (0.5 * w)
        return "rectangle", ln, w, None, None, 0.0, "vault", "semicircle", crown

    if kind in ("crossdraft", "box-gas", "updraft-box", "updraft-car"):
        w = _pos_float(geom, "width") or 1.0
        d = _pos_float(geom, "depth") or 1.2
        h = _pos_float(geom, "height") or 1.0
        rise = _pos_float(geom, "rise") or (0.2 * w)
        return "rectangle", d, w, None, None, h, "vault", "circular-segment", rise

    if kind == "downdraft-fuel":
        w = _pos_float(geom, "width") or 1.0
        ln = _pos_float(geom, "length") or 1.2
        h = _pos_float(geom, "height") or 1.2
        rise = _nonneg_float(geom, "roof_rise") or 0.0
        if rise > 0.0:
            return "rectangle", ln, w, None, None, h, "vault", "circular-segment", rise
        return "rectangle", ln, w, None, None, h, "flat", "flat", 0.0

    if kind == "fast-fire":
        w = _pos_float(geom, "width") or 1.0
        d = _pos_float(geom, "depth") or 1.0
        h = float(geom.wall_courses) * float(geom.thick)
        return "rectangle", d, w, None, None, h, "flat", "flat", 0.0

    if kind == "phoenix":
        w = _pos_float(geom, "width") or 1.0
        d = _pos_float(geom, "depth") or 1.0
        h = _pos_float(geom, "height") or 0.9
        rise = _pos_float(geom, "arch_rise") or (0.15 * w)
        return "rectangle", d, w, None, None, h, "vault", "circular-segment", rise

    if kind == "multi-directional":
        sz = _pos_float(geom, "size") or 2.0
        h = _nonneg_float(geom, "wall_height") or 0.5
        crown = _pos_float(geom, "crown_height") or (h + 0.6)
        return "rectangle", sz, sz, None, None, h, "vault", "circular-segment", max(0.1, crown - h)

    if kind == "tube-kiln":
        w = _pos_float(geom, "width_mid", "width_front") or 1.5
        ln = _pos_float(geom, "length") or 3.0
        h = _nonneg_float(geom, "wall_height") or 0.0
        crown = _pos_float(geom, "crown_mid", "crown_front") or max(0.6, h + 0.5 * w)
        return "rectangle", ln, w, None, None, h, "vault", "semicircle", max(0.1, crown - h)

    if kind == "vault-updraft":
        w = _pos_float(geom, "width") or 2.0
        ln = _pos_float(geom, "length") or 3.0
        h = _pos_float(geom, "height_front", "height_back") or 1.0
        crown = _pos_float(geom, "crown_front", "crown_back") or (h + 0.5 * w)
        return "rectangle", ln, w, None, None, h, "vault", "circular-segment", max(0.1, crown - h)

    if kind == "chamber-kiln":
        w = _pos_float(geom, "width") or 1.5
        cnt = max(1, int(getattr(geom, "count", 1)))
        d = (_pos_float(geom, "depth") or 1.2) * cnt
        h = _pos_float(geom, "height") or 1.2
        rise = _pos_float(geom, "arch_rise") or (0.25 * w)
        return "rectangle", d, w, None, None, h, "vault", "circular-segment", rise

    if kind == "climbing":
        w = _pos_float(geom, "width") or 1.8
        total_len = _pos_float(geom, "brick_length_total", "overall_length") or 5.0
        fb_len = _nonneg_float(geom, "fb_length") or 1.0
        ln = max(1.0, total_len - fb_len)
        h = max(0.4, _pos_float(geom, "fb_springing") or 1.0)
        crown = _pos_float(geom, "fb_crown") or (h + 0.4)
        return "rectangle", ln, w, None, None, h, "vault", "circular-segment", max(0.15, crown - h)

    # bizen
    w = _pos_float(geom, "ch1_width", "dogi_back_width") or 3.0
    total_len = _pos_float(geom, "brick_length_total") or 7.0
    dogi_len = _nonneg_float(geom, "dogi_outer_length") or 2.0
    ln = max(1.5, total_len - dogi_len)
    h = _pos_float(geom, "ch1_springing") or 0.9
    crown = _pos_float(geom, "ch1_crown") or (h + 0.5)
    return "rectangle", ln, w, None, None, h, "vault", "circular-segment", max(0.15, crown - h)


def _wall_layers(
    kind: str, data: dict[str, Any], geom: Any, missing: list[MissingField]
) -> list[LayerSpec]:
    ch_sec = data.get("chamber") if isinstance(data.get("chamber"), dict) else {}
    arch_sec = data.get("arch") if isinstance(data.get("arch"), dict) else {}
    ends_sec = data.get("end_walls") if isinstance(data.get("end_walls"), dict) else {}
    default_mat = _DEFAULT_HOT_MAT if kind in _ELECTRIC_KINDS else _DEFAULT_DENSE_MAT

    raw_hot = (
        _raw_val(ch_sec, "material")
        or _raw_val(ends_sec, "material")
        or _raw_val(arch_sec, "material")
    )
    hot_t = (
        _pos_float(
            geom,
            "wall",
            "wall_thickness",
            "arch_thickness",
            "end_wall",
            "ring",
            "wall_side",
            "thick",
        )
        or 0.1143
    )
    layers = [
        _mat_layer(raw_hot, hot_t, "face", missing, "chamber.material", default_id=default_mat)
    ]

    bak_t = _nonneg_float(geom, "backup", "arch_backup", "end_backup", "overcoat") or 0.0
    if bak_t > 0.0:
        raw_bak = (
            _raw_val(ch_sec, "backup_material")
            or _raw_val(ends_sec, "backup_material")
            or _raw_val(arch_sec, "backup_material")
            or _raw_val(data.get("overcoat"), "material")
        )
        layers.append(
            _mat_layer(
                raw_bak,
                bak_t,
                "insulation",
                missing,
                "chamber.backup_material",
                default_id="ifb-k23",
            )
        )
    return layers


def _roof_layers(
    kind: str,
    data: dict[str, Any],
    geom: Any,
    roof_form: str,
    missing: list[MissingField],
) -> list[LayerSpec]:
    if roof_form == "open":
        return []
    ch_sec = data.get("chamber") if isinstance(data.get("chamber"), dict) else {}
    roof_sec = (
        data.get("roof")
        or data.get("arch")
        or data.get("dome")
        or data.get("lid")
        or data.get("cap")
    )
    roof_dict = roof_sec if isinstance(roof_sec, dict) else {}
    default_mat = _DEFAULT_HOT_MAT if kind in _ELECTRIC_KINDS else _DEFAULT_DENSE_MAT

    raw_hot = (
        _raw_val(roof_dict, "material")
        or _raw_val(ch_sec, "roof_material")
        or _raw_val(ch_sec, "material")
    )
    hot_t = (
        _pos_float(
            geom,
            "roof_thickness",
            "arch_thickness",
            "arch",
            "dome_thickness",
            "lid",
            "ring",
            "cover_thickness",
            "vault",
            "wall",
        )
        or 0.1143
    )
    layers = [_mat_layer(raw_hot, hot_t, "ring", missing, "roof.material", default_id=default_mat)]

    bak_t = _nonneg_float(geom, "roof_backup", "arch_backup", "cover") or 0.0
    if bak_t > 0.0:
        raw_bak = _raw_val(roof_dict, "backup_material") or _raw_val(ch_sec, "backup_material")
        layers.append(
            _mat_layer(
                raw_bak,
                bak_t,
                "insulation",
                missing,
                "roof.backup_material",
                default_id="kaowool-blanket-8pcf",
            )
        )
    return layers


def _floor_layers(
    kind: str, data: dict[str, Any], geom: Any, missing: list[MissingField]
) -> list[LayerSpec]:
    ch_sec = data.get("chamber") if isinstance(data.get("chamber"), dict) else {}
    fl_sec = data.get("floor") or data.get("hearth")
    fl_dict = fl_sec if isinstance(fl_sec, dict) else {}
    default_mat = _DEFAULT_HOT_MAT if kind in _ELECTRIC_KINDS else _DEFAULT_DENSE_MAT

    raw_hot = (
        _raw_val(fl_dict, "material")
        or _raw_val(ch_sec, "floor_material")
        or _raw_val(ch_sec, "material")
    )
    hot_t = _pos_float(geom, "floor", "floor_thickness", "slab") or 0.1143
    layers = [_mat_layer(raw_hot, hot_t, "face", missing, "floor.material", default_id=default_mat)]

    bak_t = _nonneg_float(geom, "floor_backup", "base") or 0.0
    if bak_t > 0.0:
        raw_bak = _raw_val(fl_dict, "backup_material") or _raw_val(ch_sec, "backup_material")
        layers.append(
            _mat_layer(
                raw_bak,
                bak_t,
                "insulation",
                missing,
                "floor.backup_material",
                default_id="ifb-k23",
            )
        )
    return layers


def _restraints_from_data(kind: str, data: dict[str, Any]) -> tuple[RestraintSpec, ...]:
    if "frame" in data and isinstance(data["frame"], dict):
        size_raw = _raw_val(data["frame"], "corner") or _raw_val(data["frame"], "angle")
        return (
            RestraintSpec(
                name="steel-frame",
                holds=("chamber",),
                by="steel-frame",
                against=(),
                count=None,
                z_levels=(),
                size=str(size_raw) if size_raw else None,
            ),
        )
    if "bands" in data and isinstance(data["bands"], dict):
        cnt = _raw_val(data["bands"], "count")
        cnt_band = _pt(float(cnt)) if isinstance(cnt, int | float) else None
        return (
            RestraintSpec(
                name="iron-bands",
                holds=("chamber",),
                by="iron-bands",
                against=(),
                count=cnt_band,
                z_levels=(),
            ),
        )
    if "bank" in data or kind in _EARTH_BANKED_KINDS:
        return (
            RestraintSpec(
                name="earth-bank",
                holds=("chamber",),
                by="earth",
                against=(),
                count=None,
                z_levels=(),
            ),
        )
    if kind == "catenary":
        return (
            RestraintSpec(
                name="end-walls",
                holds=("chamber",),
                by="end-wall",
                against=(),
                count=None,
                z_levels=(),
            ),
        )
    return (
        RestraintSpec(
            name="masonry",
            holds=("chamber",),
            by="mortared-masonry",
            against=(),
            count=None,
            z_levels=(),
        ),
    )


def _heating_from_data(
    kind: str,
    data: dict[str, Any],
    geom: Any,
    volume_m3: float,
    missing: list[MissingField],
) -> tuple[
    tuple[FuelSpec, ...],
    tuple[BurnersSpec, ...],
    tuple[ElementsSpec, ...],
    tuple[OilDripSpec, ...],
    tuple[FireboxSpec, ...],
]:
    if kind in _ELECTRIC_KINDS:
        el_sec = data.get("elements") if isinstance(data.get("elements"), dict) else {}
        pwr = _qty_si(_raw_val(el_sec, "power"), "W") or _pos_float(geom, "power")
        volt = _qty_si(_raw_val(el_sec, "voltage"), "V") or _pos_float(geom, "voltage")
        cnt_raw = _raw_val(el_sec, "count")
        cnt = float(cnt_raw) if isinstance(cnt_raw, int | float) else _pos_float(geom, "coil_count")
        alloy_raw = _raw_val(el_sec, "alloy")
        return (
            (),
            (),
            (
                ElementsSpec(
                    name="elements",
                    surfaces=(("chamber", None),),
                    count=_pt(cnt) if cnt is not None else None,
                    power=_pt(pwr) if pwr is not None else None,
                    voltage=_pt(volt) if volt is not None else None,
                    current=None,
                    breaker=None,
                    alloy=str(alloy_raw) if alloy_raw else "kanthal-a1",
                ),
            ),
            (),
            (),
        )

    burners_sec = data.get("burners") if isinstance(data.get("burners"), dict) else None
    fs_sec = data.get("firing_system") if isinstance(data.get("firing_system"), dict) else None
    if burners_sec is not None:
        raw_fuel = str(_raw_val(burners_sec, "fuel") or "propane").lower().replace("_", "-")
        fuel_kind = "natural-gas" if "natural" in raw_fuel else raw_fuel
        cnt = _pos_float(geom, "burner_count") or (
            2.0 * float(_pos_float(geom, "per_side") or 0.0) or 4.0
        )
        rate_raw = _raw_val(burners_sec, "firing_rate")
        rating_w: float | None = None
        if rate_raw is not None:
            rate_val = _qty_si(rate_raw, "W/m**3")
            if rate_val is not None:
                rating_w = rate_val * max(volume_m3, 0.05) / max(cnt, 1.0)
        if rating_w is None:
            rating_w = 100_000.0 * max(volume_m3, 0.1) / max(cnt, 1.0)
            missing.append(
                MissingField(
                    path="burners.rating",
                    reason="choice: derived nominal burner power from chamber volume",
                )
            )
        model_raw = _raw_val(burners_sec, "model")
        return (
            (
                FuelSpec(
                    name=fuel_kind,
                    fuel_kind=fuel_kind,
                    burns_in=("chamber",),
                    moisture=None,
                    heating_value=None,
                    unit_mass=None,
                    form="gas",
                ),
            ),
            (
                BurnersSpec(
                    name="burners",
                    fires="chamber",
                    burner_type="venturi",
                    count=_pt(cnt),
                    rating=_pt(rating_w),
                    pressure=None,
                    ports=(),
                    fuel=fuel_kind,
                    model=str(model_raw) if model_raw else None,
                ),
            ),
            (),
            (),
            (),
        )

    if fs_sec is not None:
        mode = str(_raw_val(fs_sec, "mode") or "gas-venturi").lower()
        raw_fuel = str(_raw_val(fs_sec, "fuel") or "propane").lower().replace("_", "-")
        cnt = _pos_float(geom, "fb_count") or float(_raw_val(fs_sec, "count") or 4)
        if "oil" in mode or "oil" in raw_fuel:
            hv = _qty_si(_raw_val(fs_sec, "heating_value"), "J/kg") or 43.2e6
            return (
                (
                    FuelSpec(
                        name="oil",
                        fuel_kind="oil",
                        burns_in=("chamber",),
                        moisture=_pt(0.0),
                        heating_value=_pt(hv),
                        unit_mass=None,
                        form="liquid",
                    ),
                ),
                (),
                (),
                (
                    OilDripSpec(
                        name="oil-drip",
                        host="chamber",
                        through=None,
                        fuel="oil",
                        count=_pt(cnt),
                        rate=_pt(2.0 / 3600.0 / 1000.0),
                    ),
                ),
                (),
            )
        if "coal" in mode or "coal" in raw_fuel or "wood" in mode or "wood" in raw_fuel:
            fuel_kind = "coal" if ("coal" in mode or "coal" in raw_fuel) else "wood"
            moist_raw = _raw_val(fs_sec, "moisture")
            moist = float(moist_raw) if isinstance(moist_raw, int | float) else 0.05
            hv = _qty_si(_raw_val(fs_sec, "heating_value"), "J/kg") or (
                27.5e6 if fuel_kind == "coal" else 19.0e6
            )
            return (
                (
                    FuelSpec(
                        name=fuel_kind,
                        fuel_kind=fuel_kind,
                        burns_in=("chamber",),
                        moisture=_pt(moist),
                        heating_value=_pt(hv),
                        unit_mass=None,
                        form="solid",
                    ),
                ),
                (),
                (),
                (),
                (
                    FireboxSpec(
                        name="firebox",
                        fires=("chamber",),
                        role="primary",
                        lies=None,
                        within=None,
                        shares=(),
                        axis="x",
                        stoking_faces=("front",),
                        length=_pt(_pos_float(geom, "fb_depth") or 0.3),
                        width=_pt(_pos_float(geom, "fb_width") or 0.3),
                        diameter=None,
                        height=_pt(_pos_float(geom, "fb_height") or 0.4),
                        x_from=None,
                        x_centre=None,
                        y_centre=None,
                        z_floor=None,
                        z_top=None,
                        grate_z=None,
                        grate_area=None,
                        bar_thickness=None,
                        walls=(),
                    ),
                ),
            )
        input_each = _qty_si(_raw_val(fs_sec, "input_each"), "W") or (
            100_000.0 * max(volume_m3, 0.1) / max(cnt, 1.0)
        )
        fuel_kind = "natural-gas" if "natural" in raw_fuel else raw_fuel
        return (
            (
                FuelSpec(
                    name=fuel_kind,
                    fuel_kind=fuel_kind,
                    burns_in=("chamber",),
                    moisture=None,
                    heating_value=None,
                    unit_mass=None,
                    form="gas",
                ),
            ),
            (
                BurnersSpec(
                    name="burners",
                    fires="chamber",
                    burner_type="venturi",
                    count=_pt(cnt),
                    rating=_pt(input_each),
                    pressure=None,
                    ports=(),
                    fuel=fuel_kind,
                    model=None,
                ),
            ),
            (),
            (),
            (),
        )

    # Solid fuel (wood / coal)
    fire_raw = data.get("fire")
    fire_sec: dict[str, Any] = fire_raw if isinstance(fire_raw, dict) else {}
    raw_fuel = str(_raw_val(fire_sec, "fuel") or "").lower()
    hv_entry = fire_sec.get("heating_value")
    hv_source = str(hv_entry.get("source") or "").lower() if isinstance(hv_entry, dict) else ""
    hv_parsed = _qty_si(_raw_val(fire_sec, "heating_value"), "J/kg")
    is_coal = (
        "coal" in raw_fuel
        or "coal" in kind
        or "coal" in hv_source
        or (hv_parsed is not None and hv_parsed > 23.0e6)
    )
    fuel_kind = "coal" if is_coal else "wood"
    moist_raw = _raw_val(fire_sec, "moisture")
    moist = float(moist_raw) if isinstance(moist_raw, int | float) else (0.04 if is_coal else 0.15)
    hv = hv_parsed or (25.0e6 if is_coal else 19.0e6)
    fb_len = _pos_float(geom, "firebox", "fb_length", "fb_depth", "dogi_outer_length")
    fb_w = _pos_float(geom, "fb_width", "fb_diameter")
    fb_h = _pos_float(geom, "fb_height") or _nonneg_float(geom, "above_grate")
    firebox = FireboxSpec(
        name="firebox",
        fires=("chamber",),
        role="primary",
        lies=None,
        within=None,
        shares=(),
        axis="x",
        stoking_faces=("front",),
        length=_pt(fb_len) if fb_len is not None else None,
        width=_pt(fb_w) if fb_w is not None else None,
        diameter=None,
        height=_pt(fb_h) if fb_h is not None and fb_h > 0.0 else None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=None,
        z_top=None,
        grate_z=None,
        grate_area=None,
        bar_thickness=None,
        walls=(),
    )
    return (
        (
            FuelSpec(
                name=fuel_kind,
                fuel_kind=fuel_kind,
                burns_in=("chamber",),
                moisture=_pt(moist),
                heating_value=_pt(hv),
                unit_mass=None,
                form="solid",
            ),
        ),
        (),
        (),
        (),
        (firebox,),
    )


def _chimney_from_data(
    data: dict[str, Any], geom: Any, missing: list[MissingField]
) -> tuple[ChimneySpec, ...]:
    ch_sec = data.get("chimney")
    if not isinstance(ch_sec, dict):
        return ()
    h = _pos_float(geom, "chimney_height", "top_above_ch1")
    if h is None:
        h = _qty_si(_raw_val(ch_sec, "height"), "m")
    if h is None:
        return ()
    w = _pos_float(geom, "chimney_width", "chimney_inside", "width")
    d = _pos_float(geom, "chimney_depth", "chimney_inside") or w
    dia = _pos_float(geom, "bore_diameter", "chimney_pipe_diameter")
    wall_t = _pos_float(geom, "chimney_wall") or 0.1143
    raw_mat = _raw_val(ch_sec, "material") or _DEFAULT_CHIMNEY_MAT
    wall_layer = _mat_layer(
        raw_mat, wall_t, "face", missing, "chimney.material", default_id=_DEFAULT_CHIMNEY_MAT
    )
    shape = "circle" if dia is not None and w is None else "rectangle"
    area = (
        math.pi * (dia / 2.0) ** 2
        if shape == "circle" and dia is not None
        else (w * d if w is not None and d is not None else None)
    )
    sec = ChimneySectionSpec(
        name="stack",
        z=_pt(0.0),
        shape=shape,
        width=_pt(w) if w is not None else None,
        depth=_pt(d) if d is not None else None,
        diameter=_pt(dia) if dia is not None else None,
        area=_pt(area) if area is not None else None,
        count=_pt(1.0),
    )
    return (
        ChimneySpec(
            name="chimney",
            rises_from="chamber",
            stands_over=None,
            stands=None,
            profile="constant",
            z_foot=_pt(0.0),
            z_top=_pt(h),
            height=_pt(h),
            sections=(sec,),
            walls=(_lining_from_layers("chimney-wall", ("wall",), [wall_layer]),),
        ),
    )


def _flues_from_data(data: dict[str, Any], geom: Any) -> tuple[FlueSpec, ...]:
    fl_sec = data.get("flues") or data.get("exits") or data.get("exit")
    if not isinstance(fl_sec, dict):
        return ()
    w = _pos_float(geom, "flue_width", "exit_width", "hole_width")
    h = _pos_float(geom, "exit_height", "flue_length", "hole_length")
    cnt = _pos_float(geom, "flues", "exits_count", "exit_count") or 1.0
    if w is None and h is None:
        return ()
    area = (w * h) if (w is not None and h is not None) else None
    return (
        FlueSpec(
            name="exits",
            form="exit",
            joins=("chamber", "chimney"),
            within=("chamber",),
            axis="x",
            width=_pt(w) if w is not None else None,
            height=_pt(h) if h is not None else None,
            depth=None,
            diameter=None,
            area=_pt(area) if area is not None else None,
            length=None,
            count=_pt(cnt),
            z_floor=None,
            z_top=None,
        ),
    )


def _door_from_data(data: dict[str, Any], geom: Any) -> tuple[OpeningSpec, ...]:
    if not (isinstance(data.get("door"), dict) or isinstance(data.get("opening"), dict)):
        return ()
    w = _pos_float(geom, "door_width", "opening", "setting_width")
    h = _pos_float(geom, "door_height", "opening_height", "height")
    if w is None or h is None:
        return ()
    return (
        OpeningSpec(
            name="door",
            role="door",
            also=(),
            host="chamber",
            face="front",
            joins=("outside", "chamber"),
            shape="rectangle",
            width=_pt(w),
            height=_pt(h),
            length=None,
            diameter=None,
            area=_pt(w * h),
            total_area=_pt(w * h),
            count=_pt(1.0),
            x=None,
            y=None,
            z=None,
            z_point=None,
            z_foot=_pt(0.0),
            behaviour="closed",
            closure="door",
            states=(),
        ),
    )


def _target_and_setting(
    data: dict[str, Any],
    geom: Any,
    volume_m3: float,
    missing: list[MissingField],
) -> tuple[TargetSpec, SettingSpec]:
    rating = data.get("rating") if isinstance(data.get("rating"), dict) else {}
    cone_raw = _raw_val(rating, "cone")
    cone_str = str(cone_raw).strip() if cone_raw is not None else None
    temp_k = _qty_temp_k(_raw_val(rating, "temperature"))
    if temp_k is None and cone_str:
        try:
            temp_k = float(si(cones.cone_temperature(cones.normalise(cone_str)), "K"))
        except ValueError:
            temp_k = None
    if temp_k is None:
        temp_k = _FALLBACK_TEMP_K
        missing.append(
            MissingField(path="rating.temperature", reason="choice: defaulted to Cone 10 (1558 K)")
        )
    target = TargetSpec(
        name="target",
        zone="chamber",
        cone=cone_str,
        temperature=_pt(temp_k),
        is_end=True,
    )

    load_sec = data.get("load") if isinstance(data.get("load"), dict) else {}
    ware_kg = _qty_si(_raw_val(load_sec, "ware"), "kg") or 0.0
    shelves_kg = _qty_si(_raw_val(load_sec, "shelves"), "kg") or 0.0
    total_kg = ware_kg + shelves_kg
    if total_kg <= 0.0:
        total_kg = max(25.0, volume_m3 * 160.0)
        missing.append(
            MissingField(path="load.ware", reason="choice: estimated 160 kg/m3 setting mass")
        )
    setting = SettingSpec(
        name="setting",
        chamber="chamber",
        mass=_pt(total_kg),
        volume=_pt(max(0.02, volume_m3 * 0.55)),
        shelf_thickness=_pt(_pos_float(geom, "shelf_thickness") or 0.0254),
    )
    return target, setting


def _site_from_data(data: dict[str, Any]) -> SiteSpec:
    site = data.get("site") if isinstance(data.get("site"), dict) else {}
    amb_k = _qty_temp_k(_raw_val(site, "ambient")) or float(si(Q_(70.0, "degF"), "K"))
    elev_m = _qty_si(_raw_val(site, "elevation"), "m") or 0.0
    return SiteSpec(
        ambient=_pt(amb_k),
        coldest=None,
        elevation=_pt(elev_m),
        wood_species=None,
        wood_moisture=None,
        wood_moisture_basis=None,
        wood_heating_value=None,
        wood_heating_value_basis=None,
        wood_library=None,
    )


def _draft_kind(kind: str) -> str:
    if kind in _ELECTRIC_KINDS:
        return "none"
    if kind in _UPDRAFT_KINDS:
        return "up"
    if kind in _DOWNDRAFT_KINDS:
        return "down"
    return "cross"


def spec_from_resolved(model_id_or_yaml: str, *, is_yaml: bool = False) -> KilnSpec:
    """Convert any ``schema: 3`` resolved YAML string or model ID directly to a ``KilnSpec``."""
    if is_yaml:
        yaml_text = model_id_or_yaml
        raw = yaml.safe_load(yaml_text)
        if not isinstance(raw, dict):
            raise ValueError("resolved YAML must decode to a mapping")
        model_id = _slug(str(raw.get("name") or raw.get("kind") or "resolved-kiln"))
    else:
        path = _resolve_yaml_path(model_id_or_yaml)
        yaml_text = path.read_text(encoding="utf-8")
        raw = yaml.safe_load(yaml_text)
        if not isinstance(raw, dict):
            raise ValueError(f"{path.name}: resolved YAML must decode to a mapping")
        model_id = model_id_or_yaml
        # Reference provenance check without delegating to archived design2 files
        _ = RESOLVED_TO_DESIGN2.get(model_id_or_yaml)

    if raw.get("schema") != 3:
        raise ValueError(f"{model_id}: expected schema: 3 YAML, got {raw.get('schema')!r}")
    kind = raw.get("kind")
    if kind not in build.KINDS:
        raise ValueError(f"{model_id}: unknown resolved kind {kind!r}")

    kiln = build.loads(yaml_text, label=model_id)
    geom = build.geometry(kiln)
    missing: list[MissingField] = []

    plan, length, width, diameter, sides, height, roof_form, roof_profile, rise = _chamber_geometry(
        kind, geom
    )
    if plan == "circle" and diameter is not None:
        floor_area = math.pi * (diameter / 2.0) ** 2
    elif plan == "polygon" and diameter is not None and sides is not None:
        half_ang = math.pi / sides
        floor_area = sides * ((diameter / 2.0) ** 2) * math.tan(half_ang)
    else:
        floor_area = length * width
    eff_height = height if height > 0.0 else 0.65 * rise
    volume_m3 = max(0.01, floor_area * eff_height)

    wall_layers = _wall_layers(kind, raw, geom, missing)
    roof_layers = _roof_layers(kind, raw, geom, roof_form, missing)
    floor_layers = _floor_layers(kind, raw, geom, missing)

    wall_lining = _lining_from_layers(
        "chamber-walls",
        ("front", "back", "left", "right"),
        wall_layers,
        z_from=0.0,
        z_to=max(height, 0.0),
    )
    floor_lining = _lining_from_layers("floor", ("floor",), floor_layers, z_from=0.0, z_to=0.0)
    chamber = ChamberSpec(
        name="chamber",
        plan=plan,
        length=_pt(length),
        width=_pt(width),
        diameter=_pt(diameter) if diameter is not None else None,
        sides=sides,
        x_from=_pt(0.0),
        x_centre=_pt(length / 2.0),
        y_centre=_pt(0.0),
        z_floor=_pt(0.0),
        z_top=_pt(height),
        stations=(),
        floor_surface="brick",
        floor_thickness=floor_lining.total_thickness,
        floor_below=(),
        walls=(wall_lining,),
        within=(),
        holds="ware",
        volume=_pt(volume_m3),
        floor_lining=floor_lining,
    )

    springings: tuple[SpringingSpec, ...] = ()
    if roof_form == "vault":
        springings = (
            SpringingSpec(name="left", face="left", z=_pt(height)),
            SpringingSpec(name="right", face="right", z=_pt(height)),
        )
    roof_lining = _lining_from_layers("roof-lining", ("roof",), roof_layers, z_from=height)
    roof = RoofSpec(
        name="roof",
        over=("chamber",),
        form=roof_form,
        floor_of=None,
        profile=roof_profile,
        spans="across" if roof_form == "vault" else None,
        springings=springings,
        rise=_pt(rise),
        z_crown=_pt(height + rise),
        x_crown=_pt(length / 2.0),
        cover_thickness=None,
        cover_share=None,
        linings=(roof_lining,) if roof_layers else (),
        crosses=None,
    )

    restraints = _restraints_from_data(kind, raw)
    fuels, burners, elements, oil_drips, fireboxes = _heating_from_data(
        kind, raw, geom, volume_m3, missing
    )
    chimneys = _chimney_from_data(raw, geom, missing)
    flues = _flues_from_data(raw, geom)
    openings = _door_from_data(raw, geom)
    target, setting = _target_and_setting(raw, geom, volume_m3, missing)
    site = _site_from_data(raw)

    shell = ShellSpec(
        name="shell",
        covers=("chamber",),
        finish="painted" if "frame" in raw else "bare-brick",
        casing="steel" if "frame" in raw else None,
    )

    ch_sec = raw.get("chamber") if isinstance(raw.get("chamber"), dict) else {}
    has_car = kind == "updraft-car" or bool(_raw_val(ch_sec, "car"))
    movings: tuple[MovingSpec, ...] = (
        (
            MovingSpec(
                name="car",
                form="car",
                moves=("chamber",),
                runs_on="rails",
                carriers=None,
                width=_pt(_pos_float(geom, "opening", "width") or width),
                length=_pt(length),
            ),
        )
        if has_car
        else ()
    )

    firing = FiringSpec(
        draft_kinds=(_draft_kind(kind),),
        atmosphere="oxidation" if kind in _ELECTRIC_KINDS else "reduction",
        time=None,
        time_is=None,
        targets=(target,),
        stages=(),
        settings=(setting,),
        fuel_uses=(),
    )

    return KilnSpec(
        id=model_id,
        name=str(raw.get("name") or model_id),
        mode="reference" if not is_yaml else "user",
        climb=None,
        chambers=(chamber,),
        roofs=(roof,),
        walls=(),
        fireboxes=fireboxes,
        openings=openings,
        bag_walls=(),
        flues=flues,
        chimneys=chimneys,
        dampers=(),
        restraints=restraints,
        fuels=fuels,
        burners=burners,
        elements=elements,
        oil_drips=oil_drips,
        firing=firing,
        missing=tuple(missing),
        site=site,
        shells=(shell,),
        volume=_pt(volume_m3),
        movings=movings,
    )


def resolved_specs(resolved_dir: Path | None = None) -> dict[str, KilnSpec]:
    """Load all ``*.yaml`` models in ``resolved_dir`` (default ``examples/resolved``)."""
    root = default_resolved_dir() if resolved_dir is None else Path(resolved_dir)
    specs: dict[str, KilnSpec] = {}
    for path in sorted(root.glob("*.yaml")):
        text = path.read_text(encoding="utf-8")
        raw = yaml.safe_load(text)
        if not isinstance(raw, dict) or raw.get("schema") != 3:
            continue
        spec = spec_from_resolved(text, is_yaml=True)
        if spec.id != path.stem:
            from dataclasses import replace

            spec = replace(spec, id=path.stem, mode="reference")
        specs[path.stem] = spec
    return specs


__all__ = [
    "resolved_specs",
    "spec_from_resolved",
]
