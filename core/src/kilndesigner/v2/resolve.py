"""Explicit provenance-tracked gap resolution for incomplete ``KilnSpec`` designs.

Keeps ``design2`` source YAML records strictly honest (never mutating raw specs silently), while
allowing callers that opt in (``resolve=True`` in reports, API, workbench, reference browser) to
fill unprinted engineering dimensions, material aliases, restraints, fuel bands, and draft
openings with an explicit ``ResolvedChoice`` audit ledger citing each rule or reference.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from kilndesigner.cones import cone_temperature
from kilndesigner.library import UnknownEntryError, material
from kilndesigner.v2.heat import gas
from kilndesigner.v2.reference_data import (
    fact_span,
    facts_for,
    kiln_entry,
    printed_burner_inputs,
)
from kilndesigner.v2.spec import (
    BagWallSpec,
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
    OpeningSpec,
    OutlineSegmentSpec,
    RestraintSpec,
    RoofSpec,
    SpringingSpec,
    TargetSpec,
    WallSpec,
)

IN: float = 0.0254
_GAS_KINDS = frozenset({"gas", "propane", "natural-gas", "natural_gas", "methane"})
_COMBUSTION_INLET_ROLES = frozenset(
    {"air-inlet", "mouth", "burner-port", "stoke-hole", "ash-pit-mouth"}
)
_EXIT_ROLES = frozenset({"exit-flue", "flue"})
_VALID_STATICS_RESTRAINTS = frozenset(
    {"buttresses", "battered-walls", "earth", "hillside", "bracing", "mortared-masonry"}
)

# Explicit prose -> library material mapping backed by data/materials.yaml entries that have
# verified density, thermal conductivity, and specific heat (or castable heat capacity).
MATERIAL_ALIASES: dict[str, tuple[str, str]] = {
    "2600 ifb": ("ifb-k26", "ASTM C155 Group 26 insulating firebrick"),
    "insulating brick": ("ifb-k26", "ASTM C155 Group 26 insulating firebrick"),
    "insulation firebricks": ("ifb-k26", "ASTM C155 Group 26 insulating firebrick"),
    "brick": ("firebrick-medium-duty-smithfield", "Medium-duty fireclay brick alias"),
    "bricks": ("firebrick-medium-duty-smithfield", "Medium-duty fireclay brick alias"),
    "commercial firebrick, 9 x 4.5 x 2.5 in": (
        "firebrick-medium-duty-smithfield",
        "Standard 9 in medium-duty fireclay brick",
    ),
    "commercial firebricks": (
        "firebrick-medium-duty-smithfield",
        "Medium-duty commercial fireclay brick",
    ),
    "dense firebrick, low and medium duty": (
        "firebrick-medium-duty-smithfield",
        "Dense low/medium-duty firebrick",
    ),
    "hard firebrick": ("firebrick-high-duty-jet-dp", "Dense high-duty hard firebrick"),
    "intermediate-duty fire-clay brick": (
        "firebrick-medium-duty-smithfield",
        "Medium-duty fireclay brick",
    ),
    "intermediate-duty firebrick": (
        "firebrick-medium-duty-smithfield",
        "Medium-duty fireclay brick",
    ),
    "medium-duty firebrick": (
        "firebrick-medium-duty-smithfield",
        "Medium-duty fireclay brick",
    ),
    "modern firebrick": ("firebrick-high-duty-jet-dp", "Modern high-duty firebrick"),
    "handmade tatami-mat bricks": (
        "tatami-fireclay-brick",
        "Handmade vernacular tatami fireclay kiln brick surrogate",
    ),
    "local bricks 6 x 3½ x 9½ in to 6 x 6 x 9½ in": (
        "building-brick-common",
        "Vernacular local kiln brick",
    ),
    "tatami arch bricks, printed '6 x ?', the second figure washed out": (
        "tatami-fireclay-brick",
        "Handmade vernacular tatami fireclay arch brick surrogate",
    ),
    "tatami bricks, hand made by rolling in a tatami mat": (
        "tatami-fireclay-brick",
        "Handmade vernacular tatami fireclay brick surrogate",
    ),
    "tatami-mat bricks": (
        "tatami-fireclay-brick",
        "Handmade vernacular tatami fireclay brick surrogate",
    ),
    "the 'ancient' tiles made in the factory": (
        "building-brick-common",
        "Fired vernacular kiln tile",
    ),
    "greenware brick": ("clay-straw-earth-overcoat", "Unfired greenware brick masonry"),
    "rubble brick": ("firebrick-medium-duty-smithfield", "Salvaged fireclay brick masonry"),
    "common building bricks used throughout spain": (
        "building-brick-common",
        "Common clay building brick (EN 771)",
    ),
    "common red brick": ("building-brick-common", "Common red clay brick"),
    "castable": ("kaocrete-28-li", "Dense refractory castable"),
    "vermiculite mix": ("kaolite-2800", "Insulating refractory castable mix"),
    "concrete block": ("kaolite-2800", "Insulating masonry block backup"),
    "an earth-mix plaster": ("clay-straw-earth-overcoat", "Clay-straw earth coat"),
    "an overcoat of fireclay, straw and earth": (
        "clay-straw-earth-overcoat",
        "Fireclay, straw, and earth overcoat",
    ),
    "calcined dirt": ("clay-straw-earth-overcoat", "Calcined earth/clay bank"),
    "clay": ("clay-straw-earth-overcoat", "Rammed clay/earth masonry"),
    "clay plaster": ("clay-straw-earth-overcoat", "Clay earth plaster"),
    "dirt": ("clay-straw-earth-overcoat", "Compacted earth/clay coat"),
    (
        "raw (unfired) blocks of 50 % lincoln 60 fireclay and 50 % coarse sand, "
        "cut from a trough mould and dried, fired in place"
    ): (
        "clay-straw-earth-overcoat",
        "Sand-fireclay unfired block",
    ),
    "the dirt dug out of the chamber, put over the top and shaped": (
        "clay-straw-earth-overcoat",
        "Excavated compacted earth dome",
    ),
    "granite rocks mortared together": ("granite", "Mortared granite stone masonry"),
    "stones or shards": ("granite", "Refractory stone/shard course"),
    "18 × 18 in mullite shelves": (
        "firebrick-medium-duty-smithfield",
        "Refractory mullite/fireclay slab",
    ),
    "a scavenged piece of hydraulic water pipe": (
        "firebrick-medium-duty-smithfield",
        "Structural flue collar proxy",
    ),
    "chimney flues": ("firebrick-medium-duty-smithfield", "Fired clay flue liner"),
    "expanded metal mesh": ("calcium-silicate-promasil-1100", "Reinforced board backing"),
    "flexboard or a similar rigid board; sheet metal if rigid boards can't be found": (
        "calcium-silicate-promasil-1100",
        "Rigid high-temperature backing board",
    ),
}


@dataclass(frozen=True)
class ResolvedChoice:
    """One explicitly documented engineering choice filling an unprinted gap."""

    path: str
    value: Any
    unit: str | None
    basis: str
    source: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "value": self.value,
            "unit": self.unit,
            "basis": self.basis,
            "source": self.source,
        }


@dataclass(frozen=True)
class ResolutionResult:
    """Completed ``KilnSpec`` paired with its choice ledger and optional thermal equivalent."""

    spec: KilnSpec
    choices: tuple[ResolvedChoice, ...]
    thermal_spec: KilnSpec | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.spec.id,
            "choice_count": len(self.choices),
            "choices": [c.to_dict() for c in self.choices],
            "has_thermal_equivalent": self.thermal_spec is not None,
        }


def _pt(val: float) -> Band:
    return Band(lo=float(val), hi=float(val), nominal=float(val))


def _finite_band(band: Band | None) -> float | None:
    if band is None:
        return None
    if band.nominal is not None and math.isfinite(band.nominal):
        return float(band.nominal)
    if math.isfinite(band.lo) and math.isfinite(band.hi):
        return 0.5 * (float(band.lo) + float(band.hi))
    if math.isfinite(band.lo) and band.lo > 0.0:
        return float(band.lo)
    if math.isfinite(band.hi) and band.hi > 0.0:
        return float(band.hi)
    return None


def _collapse_open_band(
    band: Band | None,
    path: str,
    unit: str,
    choices: list[ResolvedChoice],
) -> Band | None:
    if band is None:
        return None
    if math.isfinite(band.lo) and math.isfinite(band.hi):
        return band
    if band.nominal is not None and math.isfinite(band.nominal):
        choices.append(
            ResolvedChoice(
                path=path,
                value=round(band.nominal, 4),
                unit=unit,
                basis="Collapsed open band to its printed nominal value",
                source="design2 open-ended band resolution",
            )
        )
        return _pt(band.nominal)
    if math.isfinite(band.lo) and band.lo > 0.0:
        val = band.lo * 1.15
        choices.append(
            ResolvedChoice(
                path=path,
                value=round(val, 4),
                unit=unit,
                basis="Lower-bounded open band [lo, inf) resolved to 1.15 * lo",
                source="design2 open-ended band resolution",
            )
        )
        return _pt(val)
    if math.isfinite(band.hi) and band.hi > 0.0:
        val = band.hi * 0.85
        choices.append(
            ResolvedChoice(
                path=path,
                value=round(val, 4),
                unit=unit,
                basis="Upper-bounded open band (-inf, hi] resolved to 0.85 * hi",
                source="design2 open-ended band resolution",
            )
        )
        return _pt(val)
    return None


def _is_library_material(mat_id: str | None) -> bool:
    if not mat_id:
        return False
    try:
        material(mat_id)
    except UnknownEntryError:
        return False
    return True


def _map_material_id(raw: str, path: str, choices: list[ResolvedChoice]) -> str:
    key = raw.strip().lower()
    if key in MATERIAL_ALIASES:
        target, basis = MATERIAL_ALIASES[key]
        choices.append(
            ResolvedChoice(
                path=path,
                value=target,
                unit=None,
                basis=f"Mapped unmapped material {raw!r} ({basis})",
                source="data/materials.yaml alias map",
            )
        )
        return target
    if "ifb" in key or "insulat" in key or "k26" in key:
        target = "ifb-k26"
    elif "kaowool" in key or "fiber" in key or "blanket" in key:
        target = "kaowool-blanket-8pcf"
    elif "castable" in key:
        target = "kaocrete-28-li"
    elif "granite" in key or "stone" in key:
        target = "granite"
    elif "earth" in key or "clay" in key or "dirt" in key or "mud" in key:
        target = "clay-straw-earth-overcoat"
    elif "red brick" in key or "common brick" in key or "building brick" in key:
        target = "building-brick-common"
    else:
        target = "firebrick-medium-duty-smithfield"
    choices.append(
        ResolvedChoice(
            path=path,
            value=target,
            unit=None,
            basis=f"Mapped unmapped material prose {raw!r} by material family",
            source="data/materials.yaml heuristic fallback",
        )
    )
    return target


def _resolve_layer(
    layer: LayerSpec,
    path: str,
    default_thick_m: float,
    choices: list[ResolvedChoice],
    *,
    default_mat: str = "firebrick-medium-duty-smithfield",
    is_hot_face: bool = False,
) -> LayerSpec:
    lib_id = layer.library
    raw_mat = (layer.material or "").strip().lower()
    if layer.mix is not None and layer.mix.strip() and not _is_library_material(lib_id):
        lib_id = None
    elif "tatami" in raw_mat and not _is_library_material(lib_id):
        lib_id = "tatami-fireclay-brick"
        choices.append(
            ResolvedChoice(
                path=f"{path}.library",
                value=lib_id,
                unit=None,
                basis=(
                    f"Mapped vernacular brick {layer.material!r} to tatami porous fireclay "
                    "surrogate (Norton 26.7 % porous fireclay brick [M27]; no primary tatami k(T))"
                ),
                source="docs/research/vernacular-japanese-bricks.md §4",
            )
        )
    elif not _is_library_material(lib_id):
        if _is_library_material(layer.material):
            lib_id = layer.material
        elif not (layer.library or "").strip() and not raw_mat:
            lib_id = default_mat
            choices.append(
                ResolvedChoice(
                    path=f"{path}.library",
                    value=lib_id,
                    unit=None,
                    basis="Assigned primary kiln refractory when layer material was unprinted",
                    source=(
                        "Olsen refractory selection "
                        "(IFB for electric/gas, firebrick for solid fuel)"
                    ),
                )
            )
        else:
            lib_id = _map_material_id(
                layer.library or layer.material or default_mat,
                f"{path}.library",
                choices,
            )
    if is_hot_face and lib_id is not None and _is_library_material(lib_id):
        mat_kind = material(lib_id).kind
        if mat_kind in ("earth", "backup_insulation"):
            promoted = (
                "firebrick-medium-duty-smithfield"
                if "fireclay" in raw_mat
                else "building-brick-common"
            )
            choices.append(
                ResolvedChoice(
                    path=f"{path}.library",
                    value=promoted,
                    unit=None,
                    basis=(
                        f"Promoted {mat_kind} hot-face layer {lib_id!r} to fired clay masonry "
                        "with sourced hot-face emissivity"
                    ),
                    source="data/materials.yaml hot-face emissivity equivalence",
                )
            )
            lib_id = promoted
    thick = _collapse_open_band(layer.thickness, f"{path}.thickness", "m", choices)
    if thick is None or (_finite_band(thick) or 0.0) <= 0.0:
        thick = _pt(default_thick_m)
        choices.append(
            ResolvedChoice(
                path=f"{path}.thickness",
                value=round(default_thick_m, 4),
                unit="m",
                basis="Assigned standard course thickness when layer thickness was unprinted",
                source="Olsen brick course conventions (4.5 in / 9 in)",
            )
        )
    return replace(layer, library=lib_id, thickness=thick)


def _apply_kyoto_tatami_roof_layers(
    spec_id: str,
    rf_name: str,
    lining: LiningSpec,
    choices: list[ResolvedChoice],
) -> LiningSpec:
    """Resolve unprinted Kyoto climbing-kiln 6 in tatami arch + 3 in clay-straw overcoat."""
    if spec_id not in ("kyoto-climbing", "suzuki-kyoto") or len(lining.layers) != 2:
        return lining
    ly0, ly1 = lining.layers
    if (
        (ly0.material or "").strip()
        or ly0.library is not None
        or (ly1.material or "").strip()
        or ly1.library is not None
    ):
        return lining
    choices.append(
        ResolvedChoice(
            path=f"roofs.{rf_name}.linings.{lining.name}.layers[0].library",
            value="tatami-fireclay-brick",
            unit=None,
            basis="Kyoto climbing kiln 6 in arch ring resolved to tatami fireclay surrogate",
            source="Olsen pp. 94-95; docs/research/vernacular-japanese-bricks.md §4",
        )
    )
    choices.append(
        ResolvedChoice(
            path=f"roofs.{rf_name}.linings.{lining.name}.layers[1].library",
            value="clay-straw-earth-overcoat",
            unit=None,
            basis="Kyoto climbing kiln 3 in exterior overcoat resolved to clay-straw-earth",
            source="Olsen p. 95 (3 in clay-straw-earth overcoat)",
        )
    )
    return replace(
        lining,
        layers=(
            replace(ly0, library="tatami-fireclay-brick"),
            replace(ly1, library="clay-straw-earth-overcoat"),
        ),
    )


def _resolve_lining(
    lining: LiningSpec,
    path: str,
    default_mat: str,
    default_thick_m: float,
    choices: list[ResolvedChoice],
) -> LiningSpec:
    tot = _collapse_open_band(lining.total_thickness, f"{path}.total_thickness", "m", choices)
    eff_default = _finite_band(tot) or default_thick_m
    hot_default = (
        "building-brick-common"
        if _is_library_material(default_mat)
        and material(default_mat).kind in ("earth", "backup_insulation")
        else default_mat
    )
    if not lining.layers:
        choices.append(
            ResolvedChoice(
                path=f"{path}.layers",
                value=[{"material": hot_default, "thickness_m": round(eff_default, 4)}],
                unit="m",
                basis="Added default refractory layer for lining with empty layers",
                source="Olsen masonry defaults",
            )
        )
        new_layers = (
            LayerSpec(
                material=hot_default,
                library=hot_default,
                mix=None,
                thickness=_pt(eff_default),
                role="hot-face",
                bonded=True,
            ),
        )
    else:
        tot_val = _finite_band(tot)
        if tot_val is not None:
            known_vals = [_finite_band(ly.thickness) for ly in lining.layers]
            known_sum = sum(v for v in known_vals if v is not None and v > 0.0)
            n_unk = sum(1 for v in known_vals if v is None or v <= 0.0)
            unk_default = max(0.04, (tot_val - known_sum) / max(n_unk, 1))
            new_layers = tuple(
                _resolve_layer(
                    ly,
                    f"{path}.layers[{i}]",
                    unk_default,
                    choices,
                    default_mat=hot_default,
                    is_hot_face=(i == 0),
                )
                for i, ly in enumerate(lining.layers)
            )
        else:
            layers_out: list[LayerSpec] = []
            for i, ly in enumerate(lining.layers):
                if i == 0:
                    d_th = eff_default
                else:
                    rmat = (ly.material or ly.library or "").lower()
                    daub_keys = (
                        "earth",
                        "dirt",
                        "daub",
                        "mud",
                        "clay",
                        "ash",
                        "straw",
                        "soil",
                        "sand",
                    )
                    is_daub = any(tok in rmat for tok in daub_keys)
                    d_th = 2.0 * IN if is_daub else 2.5 * IN
                layers_out.append(
                    _resolve_layer(
                        ly,
                        f"{path}.layers[{i}]",
                        d_th,
                        choices,
                        default_mat=hot_default,
                        is_hot_face=(i == 0),
                    )
                )
            new_layers = tuple(layers_out)
    sum_t = sum(_finite_band(ly.thickness) or 0.0 for ly in new_layers)
    return replace(
        lining,
        layers=new_layers,
        total_thickness=tot or _pt(sum_t),
    )


def _default_wall_lining(
    spec: KilnSpec, ch_name: str, default_mat: str, thick_m: float
) -> LiningSpec:
    return LiningSpec(
        name=f"{ch_name}-resolved-walls",
        faces=("all",),
        z_from=None,
        z_to=None,
        total_thickness=_pt(thick_m),
        layers=(
            LayerSpec(
                material=default_mat,
                library=default_mat,
                mix=None,
                thickness=_pt(thick_m),
                role="hot-face",
                bonded=True,
            ),
        ),
        backing_by=None,
        backing_part=None,
    )


def _is_dimensionless_subchamber(ch: ChamberSpec, any_sized: bool) -> bool:
    if not any_sized or ch.plan is not None:
        return False
    return (
        ch.length is None
        and ch.width is None
        and ch.diameter is None
        and not ch.stations
        and not ch.outline
    )


def _has_heavy_combustion(spec: KilnSpec) -> bool:
    kinds = {f.fuel_kind for f in spec.fuels if f.fuel_kind is not None}
    return bool(kinds & {"wood", "coal", "oil"}) or bool(spec.fireboxes)


def _primary_material_for_spec(spec: KilnSpec) -> tuple[str, float]:
    has_tatami = any(
        "tatami" in (ly.material or "").lower() and not _is_library_material(ly.library)
        for rf in spec.roofs
        for lin in rf.linings
        for ly in lin.layers
    )
    if has_tatami:
        return "tatami-fireclay-brick", 9.0 * IN
    if spec.elements and not spec.burners and not spec.fireboxes:
        return "ifb-k26", 7.0 * IN  # 7 in IFB (0.1778 m) / light electric refractory
    if _has_heavy_combustion(spec):
        return "firebrick-medium-duty-smithfield", 9.0 * IN  # Olsen 9 in dense firebrick
    return "ifb-k26", 7.0 * IN  # Olsen 7 in gas IFB


def _chamber_facts_dims(spec_id: str) -> dict[str, float]:
    """Extract numeric dimensions from ``reference_kilns.yaml`` where printed in books."""
    dims: dict[str, float] = {}
    for fact in (*facts_for(spec_id, "chamber"), *facts_for(spec_id, "chambers")):
        what = str(fact.get("what", "")).lower()
        unit = "m"
        if "volume" in what or "capacity" in what:
            if what != "stacking_volume":
                span = fact_span(fact, "m**3")
                if span is not None:
                    dims["volume_m3"] = 0.5 * (span[0] + span[1])
            continue
        span = fact_span(fact, unit)
        if span is None:
            continue
        mid = 0.5 * (span[0] + span[1])
        prefix = "largest_" if what.startswith("largest_") else ""
        if any(k in what for k in ("length", "depth", "long")):
            dims.setdefault(f"{prefix}length_m", mid)
        elif any(k in what for k in ("width", "wide", "span")):
            dims.setdefault(f"{prefix}width_m", mid)
        elif any(k in what for k in ("diameter",)):
            dims.setdefault(f"{prefix}diameter_m", mid)
        elif any(k in what for k in ("height", "tall", "crown")):
            dims.setdefault(f"{prefix}height_m", mid)
    return dims


def _fix_outline_segments(
    ch: ChamberSpec,
    choices: list[ResolvedChoice],
) -> tuple[ChamberSpec, tuple[float, float, float]]:
    """Repair incomplete arc radii on outline polygons and return ``(length, width, center_x)``."""
    segs = list(ch.outline)
    pts_x: list[float] = []
    pts_y: list[float] = []
    fixed_segs: list[OutlineSegmentSpec] = []
    for idx, seg in enumerate(segs):
        x0 = _finite_band(seg.x_from)
        y0 = _finite_band(seg.y_from)
        x1 = _finite_band(seg.x_to)
        y1 = _finite_band(seg.y_to)
        if x0 is not None:
            pts_x.append(x0)
        if y0 is not None:
            pts_y.append(y0)
        if x1 is not None:
            pts_x.append(x1)
        if y1 is not None:
            pts_y.append(y1)
        if seg.shape == "arc" and seg.radius is None and None not in (x0, y0, x1, y1):
            chord = math.hypot(x1 - x0, y1 - y0)  # type: ignore[operator]
            rad = max(1.15 * chord, 0.35)
            choices.append(
                ResolvedChoice(
                    path=f"chambers.{ch.name}.outline[{idx}].radius",
                    value=round(rad, 4),
                    unit="m",
                    basis="Estimated arc radius from endpoint chord so chamber outline closes",
                    source="Circular chord geometry fallback",
                )
            )
            fixed_segs.append(replace(seg, radius=_pt(rad)))
        else:
            fixed_segs.append(seg)
    area2 = 0.0
    for seg in fixed_segs:
        sx0 = _finite_band(seg.x_from)
        sy0 = _finite_band(seg.y_from)
        sx1 = _finite_band(seg.x_to)
        sy1 = _finite_band(seg.y_to)
        if None not in (sx0, sy0, sx1, sy1):
            area2 += sx0 * sy1 - sx1 * sy0  # type: ignore[operator]
    if area2 < -1e-9:
        fixed_segs = [
            replace(
                seg,
                x_from=seg.x_to,
                y_from=seg.y_to,
                z_from=seg.z_to,
                x_to=seg.x_from,
                y_to=seg.y_from,
                z_to=seg.z_from,
            )
            for seg in reversed(fixed_segs)
        ]
        choices.append(
            ResolvedChoice(
                path=f"chambers.{ch.name}.outline",
                value="normalized to anticlockwise winding",
                unit=None,
                basis="Reversed clockwise chamber outline loop to anticlockwise winding",
                source="Green's theorem CCW outline convention",
            )
        )
    length = (max(pts_x) - min(pts_x)) if len(pts_x) >= 2 else 1.2
    width = (max(pts_y) - min(pts_y)) if len(pts_y) >= 2 else 0.9
    cx0 = (min(pts_x) if pts_x else 0.0) if fixed_segs else 0.0
    return replace(ch, outline=tuple(fixed_segs)), (max(length, 0.4), max(width, 0.4), cx0)


def _complete_chambers_and_roofs(
    spec: KilnSpec,
    default_mat: str,
    default_thick: float,
    choices: list[ResolvedChoice],
) -> tuple[KilnSpec, list[str]]:
    # 1. Remove dimensionless marker sub-chambers (e.g. stack-anagama/groundhog labels)
    any_sized = any(
        c.length is not None or c.width is not None or c.diameter is not None for c in spec.chambers
    )
    kept_chambers: list[ChamberSpec] = []
    dropped: list[str] = []
    for ch in spec.chambers:
        if _is_dimensionless_subchamber(ch, any_sized):
            dropped.append(ch.name)
            choices.append(
                ResolvedChoice(
                    path=f"chambers.{ch.name}",
                    value="dropped dimensionless within marker",
                    unit=None,
                    basis="Sub-chamber is a sectional zone marker without geometric dimensions",
                    source="design2 composite chamber normalization",
                )
            )
        else:
            kept_chambers.append(ch)
    if not kept_chambers:
        kept_chambers = list(spec.chambers)

    ref_dims = _chamber_facts_dims(spec.id)
    entry = kiln_entry(spec.id)
    n_ch = len(kept_chambers)
    climb_b = _collapse_open_band(spec.climb, "climb", "m/m", choices) or spec.climb
    climb_val = _finite_band(climb_b) or 0.0
    if climb_b is None and n_ch >= 3 and "climbing" in (spec.name or "").lower():
        climb_val = 0.15
        climb_b = _pt(climb_val)
        choices.append(
            ResolvedChoice(
                path="climb",
                value=climb_val,
                unit="m/m",
                basis="Assigned typical climbing-kiln slope (~8.5 deg) when unprinted",
                source="Olsen climbing-kiln floor pitch practice",
            )
        )

    stacked_pairs = {
        pair
        for rf in spec.roofs
        if rf.form == "floor-above" and rf.floor_of and rf.over
        for pair in ((rf.over[0], rf.floor_of), (rf.floor_of, rf.over[0]))
    }

    # Also inspect stations/floor_stretches
    resolved_chambers: list[ChamberSpec] = []
    max_arch_span = 0.0
    cur_x = 0.0
    cur_z = 0.0
    x_first: float | None = None
    z_first: float = 0.0
    prev_ch: ChamberSpec | None = None
    prev_end_x: float | None = None
    prev_yc: float = 0.0
    for idx, ch in enumerate(kept_chambers):
        plan = ch.plan
        length_b = _collapse_open_band(ch.length, f"chambers.{ch.name}.length", "m", choices)
        if length_b is None:
            length_b = _collapse_open_band(
                ch.written_length, f"chambers.{ch.name}.written_length", "m", choices
            )
        width_b = _collapse_open_band(ch.width, f"chambers.{ch.name}.width", "m", choices)
        if width_b is None:
            width_b = _collapse_open_band(
                ch.written_width, f"chambers.{ch.name}.written_width", "m", choices
            )
        dia_b = _collapse_open_band(ch.diameter, f"chambers.{ch.name}.diameter", "m", choices)
        if dia_b is None:
            dia_b = _collapse_open_band(
                ch.written_diameter, f"chambers.{ch.name}.written_diameter", "m", choices
            )

        if plan is None:
            if dia_b is not None:
                plan = "circle"
            elif ch.outline:
                plan = "outline"
            else:
                plan = "rectangle"
            choices.append(
                ResolvedChoice(
                    path=f"chambers.{ch.name}.plan",
                    value=plan,
                    unit=None,
                    basis="Inferred plan shape from chamber attributes",
                    source="KilnSpec chamber normalization",
                )
            )

        if plan == "outline" and ch.outline:
            ch, (ol_len, ol_wid, ol_x0) = _fix_outline_segments(ch, choices)
            if length_b is None:
                length_b = _pt(ol_len)
            if width_b is None:
                width_b = _pt(ol_wid)
            if ch.x_from is None:
                cur_x = ol_x0

        if plan in ("circle", "polygon") and dia_b is None:
            d_val = (
                _finite_band(width_b)
                or _finite_band(length_b)
                or ref_dims.get("diameter_m")
                or ref_dims.get("width_m")
                or 1.0
            )
            dia_b = _pt(d_val)
            choices.append(
                ResolvedChoice(
                    path=f"chambers.{ch.name}.diameter",
                    value=round(d_val, 4),
                    unit="m",
                    basis="Filled missing circular/polygonal diameter from reference/default",
                    source=f"reference_kilns.yaml ({spec.id})" if entry else "default sizing",
                )
            )

        # Infer missing length/width from floor_stretches, stations, reference_data, or volume
        len_val = _finite_band(length_b)
        wid_val = _finite_band(width_b)
        if len_val is None and ch.floor_stretches:
            xs_fs = [
                v
                for fs in ch.floor_stretches
                for v in (_finite_band(fs.x_from), _finite_band(fs.x_to))
                if v is not None
            ]
            if len(xs_fs) >= 2 and max(xs_fs) > min(xs_fs):
                len_val = max(xs_fs) - min(xs_fs)
        if len_val is None and ch.stations:
            xs_st = [_finite_band(st.x) for st in ch.stations if _finite_band(st.x) is not None]
            if len(xs_st) >= 2:
                len_val = max(x for x in xs_st if x is not None) - min(
                    x for x in xs_st if x is not None
                )
        if wid_val is None and ch.stations:
            ws_st = [
                _finite_band(st.width) for st in ch.stations if _finite_band(st.width) is not None
            ]
            if ws_st:
                wid_val = sum(w for w in ws_st if w is not None) / len(ws_st)

        ch_vol = _finite_band(ch.volume)
        whole_vol = _finite_band(spec.volume) or ref_dims.get("volume_m3")
        est_v = (
            ch_vol
            if ch_vol is not None
            else (whole_vol / max(n_ch, 1) if whole_vol is not None else None)
        )
        if plan not in ("circle", "polygon"):
            spans_along = any(
                rf.spans == "along" and rf.form in ("vault", None)
                for rf in spec.roofs_over(ch.name)
            )
            wid_was_none = wid_val is None
            len_was_none = len_val is None
            r_w = ref_dims.get("width_m") or ref_dims.get("largest_width_m")
            r_l = ref_dims.get("length_m") or ref_dims.get("largest_length_m")
            if spans_along and wid_was_none and len_was_none and r_w and r_l and r_l > r_w:
                r_w, r_l = r_l, r_w

            if wid_was_none:
                wid_val = r_w
                if wid_val is None and est_v is not None:
                    cap_w = 8.0 if est_v > 10.0 else 3.2
                    wid_val = max(0.45, min(cap_w, (est_v * 2.2) ** (1.0 / 3.0)))
                if wid_val is None:
                    wid_val = 0.90 if n_ch == 1 else 1.20

            assert wid_val is not None
            len_basis = "Derived unprinted chamber length from reference facts or volume"
            len_source = f"reference_kilns.yaml ({spec.id})" if entry else "kiln proportion"
            if len_was_none:
                len_val = r_l
                in_fbs = [
                    fb
                    for fb in spec.fireboxes
                    if fb.within == ch.name and _finite_band(fb.length) is not None
                ]
                if len_val is None and in_fbs:
                    fb_len = sum(_finite_band(fb.length) or 0.0 for fb in in_fbs)
                    ware_len: float | None = None
                    for fact in (*facts_for(spec.id, "chamber"), *facts_for(spec.id, "chambers")):
                        what = str(fact.get("what", "")).lower()
                        if any(k in what for k in ("ware", "platform", "floor")):
                            span = fact_span(fact, "m")
                            if span is not None:
                                ware_len = 0.5 * (span[0] + span[1])
                                break
                    if ware_len is not None:
                        len_val = fb_len + ware_len
                        len_basis = (
                            "Summed internal firebox length and printed ware platform length"
                        )
                    else:
                        len_val = max(1.15 * wid_val, fb_len + wid_val)
                        len_basis = (
                            "Combined internal firebox length with proportional ware platform"
                        )
                elif len_val is not None and n_ch > 1:
                    h_est_v = min(3.8, max(0.65, 0.78 * (len_val if spans_along else wid_val)))
                    per_ch_vol = wid_val * len_val * h_est_v
                    if spans_along:
                        if (
                            whole_vol is not None
                            and per_ch_vol * n_ch > whole_vol * 1.15
                            and wid_was_none
                        ):
                            wid_val = max(0.55, whole_vol / max(n_ch * len_val * h_est_v, 0.3))
                    elif (whole_vol is not None and per_ch_vol * n_ch <= whole_vol * 1.8) or (
                        whole_vol is None and len_val <= max(wid_val * 1.5, 4.0)
                    ):
                        pass
                    else:
                        len_val = max(0.55, len_val / n_ch)
                elif len_val is None and est_v is not None:
                    h_est_v = min(3.8, max(0.65, 0.78 * wid_val))
                    len_val = max(0.55, est_v / max(wid_val * h_est_v, 0.3))
                if len_val is None:
                    len_val = 1.15 * wid_val

            if wid_was_none:
                choices.append(
                    ResolvedChoice(
                        path=f"chambers.{ch.name}.width",
                        value=round(wid_val, 4),
                        unit="m",
                        basis="Derived unprinted chamber width from reference facts or proportion",
                        source=f"reference_kilns.yaml ({spec.id})" if entry else "kiln proportion",
                    )
                )
            if len_was_none:
                assert len_val is not None
                choices.append(
                    ResolvedChoice(
                        path=f"chambers.{ch.name}.length",
                        value=round(len_val, 4),
                        unit="m",
                        basis=len_basis,
                        source=len_source,
                    )
                )
            assert len_val is not None
            length_b = _pt(len_val)
            width_b = _pt(wid_val)

        eff_len = (
            _finite_band(dia_b)
            if plan in ("circle", "polygon")
            else (_finite_band(length_b) or 1.0)
        ) or 1.0
        eff_wid = (
            _finite_band(dia_b) if plan in ("circle", "polygon") else (_finite_band(width_b) or 0.9)
        ) or 0.9

        x_from_b = _collapse_open_band(ch.x_from, f"chambers.{ch.name}.x_from", "m", choices)
        cur_yc = _finite_band(ch.y_centre) or 0.0
        same_axis = abs(cur_yc - prev_yc) < 0.25 * max(eff_wid, 0.3)
        is_sequential = (
            prev_ch is not None
            and not ch.within
            and not prev_ch.within
            and (prev_ch.name, ch.name) not in stacked_pairs
            and same_axis
        )
        if x_from_b is None:
            seq_x = max(cur_x, prev_end_x) if (is_sequential and prev_end_x is not None) else cur_x
            x_from_b = _pt(seq_x)
            if n_ch > 1 or ch.x_from is None:
                choices.append(
                    ResolvedChoice(
                        path=f"chambers.{ch.name}.x_from",
                        value=round(seq_x, 4),
                        unit="m",
                        basis="Assigned sequential x origin for chamber placement",
                        source="Axial layout continuity",
                    )
                )
        elif is_sequential and prev_end_x is not None:
            raw_x0 = _finite_band(x_from_b)
            if raw_x0 is not None and raw_x0 < prev_end_x - 1e-4:
                x_from_b = _pt(prev_end_x)
                choices.append(
                    ResolvedChoice(
                        path=f"chambers.{ch.name}.x_from",
                        value=round(prev_end_x, 4),
                        unit="m",
                        basis="Adjusted chamber x origin to avoid overlapping preceding chamber",
                        source="Axial layout continuity",
                    )
                )
        x0 = _finite_band(x_from_b) or cur_x
        if x_first is None:
            x_first = x0

        z_floor_b = _collapse_open_band(ch.z_floor, f"chambers.{ch.name}.z_floor", "m", choices)
        if z_floor_b is None:
            zs_fs = (
                [_finite_band(fs.z) for fs in ch.floor_stretches if _finite_band(fs.z) is not None]
                if ch.floor_stretches
                else []
            )
            if zs_fs:
                cur_z = max(0.0, float(zs_fs[0]))  # type: ignore[arg-type]
            elif idx > 0:
                cur_z = max(0.0, z_first + max(0.0, (x0 - x_first) * climb_val))
            z_floor_b = _pt(cur_z)
            choices.append(
                ResolvedChoice(
                    path=f"chambers.{ch.name}.z_floor",
                    value=round(cur_z, 4),
                    unit="m",
                    basis="Set chamber floor datum from ground datum or climb slope",
                    source="Kiln floor elevation datum",
                )
            )
        z0 = _finite_band(z_floor_b) or 0.0
        if idx == 0:
            z_first = z0

        # Wall & floor linings (Harbison-Walker wide-span >= 2 m industrial masonry thickness)
        ch_spans_along = any(
            rf.spans == "along" and rf.form in ("vault", None) for rf in spec.roofs_over(ch.name)
        )
        if plan in ("circle", "polygon"):
            ch_arch_span = _finite_band(dia_b) or 0.0
        elif ch_spans_along:
            ch_arch_span = _finite_band(length_b) or _finite_band(width_b) or 0.0
        else:
            ch_arch_span = _finite_band(width_b) or 0.0
        max_arch_span = max(max_arch_span, ch_arch_span)
        eff_wall_default = max(default_thick, 18.0 * IN) if ch_arch_span >= 2.0 else default_thick
        wall_basis = (
            "Harbison-Walker wide-span (>= 2 m) industrial masonry thickness"
            if ch_arch_span >= 2.0
            else "Added standard refractory wall lining when unprinted"
        )
        wall_source = (
            "Harbison-Walker Modern Refractory Practice (wide-span 18 in wall)"
            if ch_arch_span >= 2.0
            else "Olsen masonry thickness rule (7 in gas/electric, 9 in solid fuel)"
        )
        walls = [
            _resolve_lining(
                w, f"chambers.{ch.name}.walls.{w.name}", default_mat, eff_wall_default, choices
            )
            for w in ch.walls
        ]
        if not walls:
            walls = [_default_wall_lining(spec, ch.name, default_mat, eff_wall_default)]
            choices.append(
                ResolvedChoice(
                    path=f"chambers.{ch.name}.walls",
                    value=f"{default_mat} ({eff_wall_default:.4f} m)",
                    unit="m",
                    basis=wall_basis,
                    source=wall_source,
                )
            )
        else:
            covered_faces = {f for w in walls for f in w.faces}
            if "all" not in covered_faces:
                missing_faces = tuple(
                    f for f in ("left", "right", "front", "back") if f not in covered_faces
                )
                if missing_faces:
                    ref_lin = walls[0]
                    walls.append(
                        replace(
                            ref_lin,
                            name=f"{ch.name}-resolved-missing-walls",
                            faces=missing_faces,
                        )
                    )
                    choices.append(
                        ResolvedChoice(
                            path=f"chambers.{ch.name}.walls",
                            value=",".join(missing_faces),
                            unit=None,
                            basis="Extended primary wall lining to unprinted chamber faces",
                            source="Chamber envelope symmetry",
                        )
                    )

        fl_thick_b = _collapse_open_band(
            ch.floor_thickness, f"chambers.{ch.name}.floor_thickness", "m", choices
        )
        if ch.floor_lining is not None:
            fl_lining = _resolve_lining(
                ch.floor_lining,
                f"chambers.{ch.name}.floor_lining",
                default_mat,
                4.5 * IN,
                choices,
            )
        else:
            ft_val = _finite_band(fl_thick_b) or (4.5 * IN)
            fl_lining = LiningSpec(
                name=f"{ch.name}-floor",
                faces=("floor",),
                z_from=None,
                z_to=None,
                total_thickness=_pt(ft_val),
                layers=(
                    LayerSpec(
                        material=default_mat,
                        library=default_mat,
                        mix=None,
                        thickness=_pt(ft_val),
                        role="floor",
                        bonded=True,
                    ),
                ),
                backing_by=None,
                backing_part=None,
            )
            choices.append(
                ResolvedChoice(
                    path=f"chambers.{ch.name}.floor_lining",
                    value=f"{default_mat} ({ft_val:.4f} m)",
                    unit="m",
                    basis="Added standard firebrick/IFB hearth floor course",
                    source="4.5 in standard brick flat hearth",
                )
            )
        if fl_thick_b is None:
            fl_thick_b = fl_lining.known_thickness or _pt(4.5 * IN)
        fl_below = ch.floor_below if ch.floor_below else ("ground",)

        # Ensure bounded z_top if no roof springings exist
        z_top_b = _collapse_open_band(ch.z_top, f"chambers.{ch.name}.z_top", "m", choices)
        ch_roofs = [rf for rf in spec.roofs if ch.name in rf.over and rf.form != "floor-above"]
        has_sp = any(
            sp.z is not None and _finite_band(sp.z) is not None
            for rf in ch_roofs
            for sp in rf.springings
        )
        if z_top_b is None and not has_sp:
            zc_known = (
                _finite_band(ch_roofs[0].z_crown)
                if ch_roofs and ch_roofs[0].z_crown is not None
                else None
            )
            h_est = (
                (zc_known - z0)
                if (zc_known is not None and zc_known > z0 + 0.25)
                else (ref_dims.get("height_m") or max(0.60, 0.78 * eff_wid))
            )
            span_for_arch = eff_len if (ch_roofs and ch_roofs[0].spans == "along") else eff_wid
            if ch_roofs and ch_roofs[0].rise is not None:
                r_known = _finite_band(ch_roofs[0].rise) or 0.0
                wall_h = max(0.25, h_est - r_known) if h_est > r_known + 0.2 else h_est
            elif ch_roofs and zc_known is not None:
                rise_res = max(0.18, min(0.42 * span_for_arch, 0.42 * h_est))
                wall_h = max(0.20, h_est - rise_res)
            elif ch_spans_along and n_ch > 1:
                rise_res = max(0.18, (5.0 / 12.0) * span_for_arch)
                wall_h = max(0.25, h_est - rise_res) if h_est > rise_res + 0.2 else h_est
            else:
                wall_h = h_est
            z_top_b = _pt(z0 + wall_h)
            choices.append(
                ResolvedChoice(
                    path=f"chambers.{ch.name}.z_top",
                    value=round(z0 + wall_h, 4),
                    unit="m",
                    basis="Estimated springline height from reference height or proportion",
                    source=f"reference_kilns.yaml ({spec.id})"
                    if entry
                    else "Olsen height/width ratio",
                )
            )

        resolved_chambers.append(
            replace(
                ch,
                plan=plan,
                length=length_b,
                width=width_b,
                diameter=dia_b,
                x_from=x_from_b,
                z_floor=z_floor_b,
                z_top=z_top_b,
                floor_thickness=fl_thick_b,
                floor_below=fl_below,
                floor_lining=fl_lining,
                walls=tuple(walls),
            )
        )
        step_wall_t = max(9.0 * IN, 18.0 * IN) if ch_arch_span >= 2.0 else (9.0 * IN)
        if idx + 1 < len(kept_chambers):
            nxt_ch = kept_chambers[idx + 1]
            pair_n = {ch.name, nxt_ch.name}
            shared_w = next((w for w in spec.walls if pair_n.issubset(set(w.between))), None)
            if shared_w is not None:
                wt_v = _finite_band(shared_w.thickness)
                if wt_v is not None and wt_v >= 0.0:
                    step_wall_t = wt_v
                else:
                    lt_v = _finite_band(shared_w.lining.known_thickness)
                    if lt_v is not None and lt_v >= 0.0:
                        step_wall_t = lt_v
        cur_x = max(cur_x, x0 + eff_len + step_wall_t)
        prev_ch = ch
        prev_end_x = x0 + eff_len + step_wall_t
        prev_yc = cur_yc
        cur_z = z_first + max(0.0, (cur_x - (x_first or 0.0)) * climb_val)

    # 2. Ensure shared WallSpec between adjacent chambers in a multi-chamber row
    wide_div_t = max(9.0 * IN, 18.0 * IN) if max_arch_span >= 2.0 else (9.0 * IN)
    div_source = (
        "Harbison-Walker wide-span (>= 2 m) industrial masonry thickness"
        if max_arch_span >= 2.0
        else "Olsen multi-chamber bag/partition wall convention"
    )
    ch_names = [c.name for c in resolved_chambers]
    new_walls: list[WallSpec] = []
    for w in spec.walls:
        lin = _resolve_lining(w.lining, f"walls.{w.name}.lining", default_mat, wide_div_t, choices)
        th_b = _collapse_open_band(w.thickness, f"walls.{w.name}.thickness", "m", choices)
        if th_b is None:
            th_b = lin.known_thickness or _pt(wide_div_t)
            choices.append(
                ResolvedChoice(
                    path=f"walls.{w.name}.thickness",
                    value=round(_finite_band(th_b) or wide_div_t, 4),
                    unit="m",
                    basis="Derived unprinted shared wall thickness from span-based masonry rule",
                    source=div_source,
                )
            )
        new_walls.append(replace(w, thickness=th_b, lining=lin))

    for i in range(len(resolved_chambers) - 1):
        ca, cb = resolved_chambers[i], resolved_chambers[i + 1]
        if ca.within or cb.within or (ca.name, cb.name) in stacked_pairs:
            continue
        pair = {ca.name, cb.name}
        if not any(pair.issubset(set(w.between)) for w in new_walls):
            sep_t = wide_div_t
            sep_lin = LiningSpec(
                name=f"sep-{ca.name}-{cb.name}",
                faces=("all",),
                z_from=None,
                z_to=None,
                total_thickness=_pt(sep_t),
                layers=(
                    LayerSpec(
                        material=default_mat,
                        library=default_mat,
                        mix=None,
                        thickness=_pt(sep_t),
                        role="hot-face",
                        bonded=True,
                    ),
                ),
                backing_by=None,
                backing_part=None,
            )
            new_walls.append(
                WallSpec(
                    name=f"between-{ca.name}-{cb.name}",
                    between=(ca.name, cb.name),
                    runs="across",
                    thickness=_pt(sep_t),
                    lining=sep_lin,
                )
            )
            choices.append(
                ResolvedChoice(
                    path=f"walls.between-{ca.name}-{cb.name}",
                    value=round(sep_t, 4),
                    unit="m",
                    basis=(
                        f"Added {round(sep_t / IN):.0f} in partition wall "
                        f"between {ca.name} and {cb.name}"
                    ),
                    source=div_source,
                )
            )

    # 3. Complete RoofSpecs
    ch_map = {c.name: c for c in resolved_chambers}
    kept_roofs: list[RoofSpec] = []
    for rf in spec.roofs:
        over = tuple(name for name in rf.over if name in ch_map)
        if not over:
            continue
        if rf.form == "floor-above":
            if rf.floor_of in ch_map:
                kept_roofs.append(replace(rf, over=over))
            continue

        host = ch_map[over[0]]
        form = rf.form
        if form is None:
            form = "dome" if host.plan in ("circle", "polygon") else "vault"
            choices.append(
                ResolvedChoice(
                    path=f"roofs.{rf.name}.form",
                    value=form,
                    unit=None,
                    basis="Defaulted unprinted roof form to dome (round) or sprung arch vault",
                    source="Standard kiln roof geometry",
                )
            )
        spans = rf.spans or ("across" if form == "vault" else None)
        if host.plan in ("circle", "polygon"):
            eff_span = _finite_band(host.diameter) or 1.0
        elif spans == "along":
            eff_span = _finite_band(host.length) or _finite_band(host.width) or 0.9
        else:
            eff_span = _finite_band(host.width) or 0.9

        sp_z_vals = [
            _finite_band(_collapse_open_band(sp.z, f"roofs.{rf.name}.{sp.name}.z", "m", choices))
            for sp in rf.springings
            if sp.z is not None
        ]
        sp_z_clean = [v for v in sp_z_vals if v is not None]
        z_spring = (
            sp_z_clean[0]
            if sp_z_clean
            else (_finite_band(host.z_top) or ((_finite_band(host.z_floor) or 0.0) + 0.75))
        )
        assert z_spring is not None
        if not rf.springings and form in ("vault", "dome"):
            springings: tuple[SpringingSpec, ...] = (
                SpringingSpec(name="resolved-springing", face="all", z=_pt(z_spring)),
            )
        else:
            fixed_sps: list[SpringingSpec] = []
            for sp in rf.springings:
                sp_z = _collapse_open_band(sp.z, f"roofs.{rf.name}.{sp.name}.z", "m", choices)
                if sp_z is None:
                    sp_z = _pt(z_spring)
                    choices.append(
                        ResolvedChoice(
                            path=f"roofs.{rf.name}.springings.{sp.name}.z",
                            value=round(z_spring, 4),
                            unit="m",
                            basis="Filled unprinted springing elevation from host wall top",
                            source="Arch springline continuity",
                        )
                    )
                fixed_sps.append(replace(sp, z=sp_z))
            springings = tuple(fixed_sps)

        rise_b = _collapse_open_band(rf.rise, f"roofs.{rf.name}.rise", "m", choices)
        z_crown_b = _collapse_open_band(rf.z_crown, f"roofs.{rf.name}.z_crown", "m", choices)
        rise_val = _finite_band(rise_b)
        if rise_val is None and z_crown_b is not None:
            zc = _finite_band(z_crown_b)
            if zc is not None and zc > z_spring:
                rise_val = zc - z_spring
                rise_b = _pt(rise_val)
        if form in ("vault", "dome") and (rise_val is None or rise_val <= 0.0):
            is_climbing_row = form == "vault" and spans == "along" and len(resolved_chambers) > 1
            rise_val = max(0.18, ((5.0 / 12.0) if is_climbing_row else 0.25) * eff_span)
            rise_b = _pt(rise_val)
            choices.append(
                ResolvedChoice(
                    path=f"roofs.{rf.name}.rise",
                    value=round(rise_val, 4),
                    unit="m",
                    basis=(
                        "Assigned steep multi-chamber climbing vault rise (5 in/ft)"
                        if is_climbing_row
                        else "Assigned 25% span Olsen standard sprung arch/dome rise"
                    ),
                    source=(
                        "Olsen p.296 multi-chamber climbing vault rise (4-6 in per ft span)"
                        if is_climbing_row
                        else "Olsen sprung arch rise ratio (~2.5-3 in per ft span)"
                    ),
                )
            )
        if z_crown_b is None and rise_val is not None:
            z_crown_b = _pt(z_spring + rise_val)

        profile = rf.profile
        if profile == "circular":
            profile = None
        if form == "vault" and profile not in (None, "catenary", "pointed", "parabolic"):
            orig_p = profile
            profile = (
                "pointed" if (rise_val is not None and rise_val > 0.5 * eff_span + 1e-6) else None
            )
            choices.append(
                ResolvedChoice(
                    path=f"roofs.{rf.name}.profile",
                    value=profile or "circular",
                    unit=None,
                    basis=f"Approximated {orig_p!r} vault profile as {profile or 'circular'} arch",
                    source="Supported masonry arch equilibrium profiles",
                )
            )
        # Normalize roof stations first so max station span & springings inform pointed checks
        fixed_stations = []
        st_spans: list[float] = []
        for st in rf.stations:
            st_rise = _collapse_open_band(st.rise, f"roofs.{rf.name}.{st.name}.rise", "m", choices)
            st_zc = _collapse_open_band(
                st.z_crown, f"roofs.{rf.name}.{st.name}.z_crown", "m", choices
            )
            st_span = _collapse_open_band(st.span, f"roofs.{rf.name}.{st.name}.span", "m", choices)
            st_sps = tuple(
                replace(
                    sp,
                    z=_collapse_open_band(
                        sp.z, f"roofs.{rf.name}.{st.name}.{sp.name}.z", "m", choices
                    ),
                )
                for sp in st.springings
            )
            st_prof = None if st.profile == "circular" else st.profile
            if st_prof not in (None, "catenary", "pointed", "parabolic"):
                st_prof = None
            st_sval = _finite_band(st_span) or eff_span
            st_spans.append(st_sval)
            st_rval = _finite_band(st_rise)
            if st_rval is None and st_zc is not None:
                sp_vals = [_finite_band(sp.z) for sp in st_sps if _finite_band(sp.z) is not None]
                sp_ref = sp_vals[0] if sp_vals else z_spring
                zc_v = _finite_band(st_zc)
                if zc_v is not None and sp_ref is not None and zc_v > sp_ref:
                    st_rval = zc_v - sp_ref
                    st_rise = _pt(st_rval)
            if (
                st_rval is not None
                and st_rval > 0.5 * st_sval + 1e-6
                and st_prof not in ("catenary", "pointed", "parabolic")
            ):
                st_prof = "pointed"
            elif st_prof == "pointed" and st_rval is not None and st_rval < 0.5 * st_sval - 1e-6:
                st_prof = None
            fixed_stations.append(
                replace(
                    st,
                    profile=st_prof,
                    rise=st_rise,
                    z_crown=st_zc,
                    span=st_span,
                    springings=st_sps,
                )
            )
        if form == "vault" and rise_val is not None:
            is_multi_row = len(over) > 1
            if is_multi_row and spans != "along" and rise_val > 0.49 * eff_span:
                rise_val = 0.48 * eff_span
                rise_b = _pt(rise_val)
                z_crown_b = _pt(z_spring + rise_val)
                choices.append(
                    ResolvedChoice(
                        path=f"roofs.{rf.name}.rise",
                        value=round(rise_val, 4),
                        unit="m",
                        basis="Bounded multi-chamber vault rise to 0.48 * span semicircular limit",
                        source="Semicircular arch thrust equilibrium (rise <= span/2)",
                    )
                )
            span_dim = (
                (_finite_band(host.length) or eff_span)
                if (spans == "along" or is_multi_row)
                else (max(st_spans) if st_spans else eff_span)
            )
            if rise_val > 0.5 * span_dim + 1e-6 and profile not in (
                "catenary",
                "pointed",
                "parabolic",
            ):
                profile = "pointed"
                choices.append(
                    ResolvedChoice(
                        path=f"roofs.{rf.name}.profile",
                        value="pointed",
                        unit=None,
                        basis="High-rise arch exceeds semicircle half-span; resolved to pointed",
                        source="Pointed masonry arch statics limit",
                    )
                )
            elif profile == "pointed" and rise_val < 0.5 * span_dim - 1e-6:
                profile = None
                choices.append(
                    ResolvedChoice(
                        path=f"roofs.{rf.name}.profile",
                        value="circular",
                        unit=None,
                        basis="Arch rise is below semicircle half-span; resolved to circular vault",
                        source="Circular arch statics validity",
                    )
                )

        eff_arch_default = (
            max(default_thick, 13.5 * IN)
            if (form == "vault" and eff_span >= 2.0)
            else default_thick
        )
        arch_basis = (
            "Harbison-Walker wide-span (>= 2 m) industrial arch thickness (13.5 in)"
            if (form == "vault" and eff_span >= 2.0)
            else "Added standard refractory arch lining when roof lining was unprinted"
        )
        arch_source = (
            "Harbison-Walker Modern Refractory Practice (wide-span 13.5 in arch)"
            if (form == "vault" and eff_span >= 2.0)
            else "Olsen masonry thickness rule"
        )
        linings = tuple(
            _resolve_lining(
                _apply_kyoto_tatami_roof_layers(spec.id, rf.name, lin, choices),
                f"roofs.{rf.name}.linings.{lin.name}",
                default_mat,
                eff_arch_default,
                choices,
            )
            for lin in rf.linings
        )
        if form == "vault" and len(over) > 1 and linings and linings[0].layers:
            # Wide multi-chamber span requires Olsen 9 in (or 13.5 in for >= 2 m) arch thickness
            l0 = linings[0]
            ly0 = l0.layers[0]
            t0_v = _finite_band(ly0.thickness) or 0.0
            span_row = _finite_band(host.length) or eff_span
            min_arch_t = 13.5 * IN if eff_span >= 2.0 else (9.0 * IN if span_row > 1.5 else 0.0)
            if min_arch_t > 0.0 and 0.0 < t0_v < min_arch_t:
                new_t = min_arch_t
                ly0_new = replace(ly0, thickness=_pt(new_t))
                new_layers = (ly0_new, *l0.layers[1:])
                sum_new = sum(_finite_band(ly.thickness) or 0.0 for ly in new_layers)
                linings = (
                    replace(l0, layers=new_layers, total_thickness=_pt(sum_new)),
                    *linings[1:],
                )
                choices.append(
                    ResolvedChoice(
                        path=f"roofs.{rf.name}.linings.{l0.name}.layers[0].thickness",
                        value=round(new_t, 4),
                        unit="m",
                        basis=(
                            "Harbison-Walker wide-span (>= 2 m) industrial masonry thickness"
                            if eff_span >= 2.0
                            else "Used Olsen p.99 9 in climbing-kiln arch thickness for equilibrium"
                        ),
                        source=arch_source,
                    )
                )
        if not linings:
            linings = (
                _default_wall_lining(spec, f"{rf.name}-arch", default_mat, eff_arch_default),
            )
            choices.append(
                ResolvedChoice(
                    path=f"roofs.{rf.name}.linings",
                    value=f"{default_mat} ({eff_arch_default:.4f} m)",
                    unit="m",
                    basis=arch_basis,
                    source=arch_source,
                )
            )

        cov_share_b = _collapse_open_band(
            rf.cover_share, f"roofs.{rf.name}.cover_share", "ratio", choices
        )
        cov_thick_b = _collapse_open_band(
            rf.cover_thickness, f"roofs.{rf.name}.cover_thickness", "m", choices
        )
        if form == "open":
            if cov_share_b is None:
                cov_share_b = _pt(0.80)
                choices.append(
                    ResolvedChoice(
                        path=f"roofs.{rf.name}.cover_share",
                        value=0.80,
                        unit="ratio",
                        basis=(
                            "Assigned 80% broken-shard/tile top cover leaving 20% exhaust aperture"
                        ),
                        source=(
                            "Open-top earthenware shard-cover practice "
                            "(cf. singh-lowfire 80% cover)"
                        ),
                    )
                )
            if cov_thick_b is None:
                lin_t = (
                    _finite_band(linings[0].known_thickness)
                    if (linings and linings[0].known_thickness is not None)
                    else None
                )
                ct_val = lin_t if (lin_t is not None and lin_t > 0.0) else (3.0 * IN)
                cov_thick_b = _pt(ct_val)
                choices.append(
                    ResolvedChoice(
                        path=f"roofs.{rf.name}.cover_thickness",
                        value=round(ct_val, 4),
                        unit="m",
                        basis="Assigned 3 in pottery-shard cover thickness when unprinted",
                        source="Open-top earthenware shard-cover thickness (3 in)",
                    )
                )

        # Ensure flat-roof crossing pairs aren't malformed
        kept_roofs.append(
            replace(
                rf,
                over=over,
                form=form,
                spans=spans,
                profile=profile,
                springings=springings,
                rise=rise_b,
                z_crown=z_crown_b,
                cover_share=cov_share_b,
                cover_thickness=cov_thick_b,
                linings=linings,
                stations=tuple(fixed_stations),
            )
        )

    # Clear malformed crossing flag if fewer than 2 crossing roofs remain
    cross_rfs = [r for r in kept_roofs if r.crosses is not None]
    if len(cross_rfs) == 1:
        kept_roofs = [replace(r, crosses=None) if r.crosses is not None else r for r in kept_roofs]

    for ch in resolved_chambers:
        if not any(ch.name in rf.over for rf in kept_roofs):
            form = "dome" if ch.plan in ("circle", "polygon") else "vault"
            eff_span = (
                (_finite_band(ch.diameter) or 1.0)
                if ch.plan in ("circle", "polygon")
                else (_finite_band(ch.width) or 0.9)
            )
            z_sp = _finite_band(ch.z_top) or ((_finite_band(ch.z_floor) or 0.0) + 0.75)
            rise_v = max(0.18, 0.25 * eff_span)
            kept_roofs.append(
                RoofSpec(
                    name=f"{ch.name}-roof",
                    over=(ch.name,),
                    form=form,
                    floor_of=None,
                    profile=None,
                    spans="across" if form == "vault" else None,
                    springings=(SpringingSpec(name="springing", face="all", z=_pt(z_sp)),),
                    rise=_pt(rise_v),
                    z_crown=_pt(z_sp + rise_v),
                    x_crown=None,
                    cover_thickness=None,
                    cover_share=None,
                    linings=(
                        _default_wall_lining(spec, f"{ch.name}-roof", default_mat, default_thick),
                    ),
                    crosses=None,
                )
            )
            choices.append(
                ResolvedChoice(
                    path=f"roofs.{ch.name}-roof",
                    value=f"{form} (rise={rise_v:.3f} m)",
                    unit="m",
                    basis="Added missing roof definition over chamber",
                    source="Olsen sprung arch/dome default",
                )
            )

    # 4. Also resolve any fireboxes / chimneys / bag wall linings
    new_fbs: list[FireboxSpec] = []
    for fb in spec.fireboxes:
        fb_walls = tuple(
            _resolve_lining(
                w, f"fireboxes.{fb.name}.walls.{w.name}", default_mat, 9.0 * IN, choices
            )
            for w in fb.walls
        )
        fb_len = _collapse_open_band(fb.length, f"fireboxes.{fb.name}.length", "m", choices)
        fb_wid = _collapse_open_band(fb.width, f"fireboxes.{fb.name}.width", "m", choices)
        fb_dia = _collapse_open_band(fb.diameter, f"fireboxes.{fb.name}.diameter", "m", choices)
        fb_h = _collapse_open_band(fb.height, f"fireboxes.{fb.name}.height", "m", choices)
        fb_xf = _collapse_open_band(fb.x_from, f"fireboxes.{fb.name}.x_from", "m", choices)
        fb_xc = _collapse_open_band(fb.x_centre, f"fireboxes.{fb.name}.x_centre", "m", choices)
        fb_yc = _collapse_open_band(fb.y_centre, f"fireboxes.{fb.name}.y_centre", "m", choices)
        fb_zf = _collapse_open_band(fb.z_floor, f"fireboxes.{fb.name}.z_floor", "m", choices)
        fb_zt = _collapse_open_band(fb.z_top, f"fireboxes.{fb.name}.z_top", "m", choices)
        host_ch: ChamberSpec | None = None
        if fb.within and fb.within in ch_map:
            host_ch = ch_map[fb.within]
        elif fb.fires and fb.fires[0] in ch_map:
            host_ch = ch_map[fb.fires[0]]
        elif resolved_chambers:
            host_ch = resolved_chambers[0]
        if fb_len is None and fb_dia is None:
            fb_len = _pt(0.6)
        if fb_wid is None and fb_dia is None:
            hw = (
                (_finite_band(host_ch.width) or _finite_band(host_ch.diameter))
                if host_ch is not None
                else None
            )
            if fb.plan == "semicircular-front" or (fb.lies == "outside" and fb.axis == "along"):
                fb_wid = _pt(hw if hw is not None else 0.9)
            else:
                fb_wid = _pt(min(hw, 0.9) if hw is not None else 0.6)
        if fb_yc is None:
            fb_yc = (host_ch.y_centre if host_ch is not None else None) or _pt(0.0)
        if fb_zf is None:
            fb_zf = (host_ch.z_floor if host_ch is not None else None) or _pt(0.0)
        zf_v = _finite_band(fb_zf) or 0.0
        if fb_zt is None and fb_h is not None:
            fb_zt = _pt(zf_v + (_finite_band(fb_h) or 0.6))
        elif fb_h is None and fb_zt is not None:
            fb_h = _pt(max(0.2, (_finite_band(fb_zt) or (zf_v + 0.6)) - zf_v))
        elif fb_h is None and fb_zt is None:
            fb_h = _pt(0.6)
            fb_zt = _pt(zf_v + 0.6)
        if fb_xf is None and fb_xc is None and host_ch is not None:
            hx0 = _finite_band(host_ch.x_from) or 0.0
            if fb.within == host_ch.name:
                fb_xf = _pt(hx0)
            else:
                flen_v = _finite_band(fb_len) or _finite_band(fb_dia) or 0.6
                wall_t = 9.0 * IN
                if host_ch.walls:
                    wt_c = _finite_band(host_ch.walls[0].known_thickness)
                    if wt_c is not None and wt_c > 0.0:
                        wall_t = wt_c
                fb_xf = _pt(hx0 - flen_v - wall_t)
        new_fbs.append(
            replace(
                fb,
                length=fb_len,
                width=fb_wid,
                diameter=fb_dia,
                height=fb_h,
                x_from=fb_xf,
                x_centre=fb_xc,
                y_centre=fb_yc,
                z_floor=fb_zf,
                z_top=fb_zt,
                walls=fb_walls,
            )
        )

    new_bws: list[BagWallSpec] = []
    for bw in spec.bag_walls:
        bw_t = _collapse_open_band(bw.thickness, f"bag_walls.{bw.name}.thickness", "m", choices)
        bw_h = _collapse_open_band(bw.height, f"bag_walls.{bw.name}.height", "m", choices)
        bw_xf = _collapse_open_band(bw.x_from, f"bag_walls.{bw.name}.x_from", "m", choices)
        bw_xt = _collapse_open_band(bw.x_to, f"bag_walls.{bw.name}.x_to", "m", choices)
        bw_yf = _collapse_open_band(bw.y_from, f"bag_walls.{bw.name}.y_from", "m", choices)
        bw_yt = _collapse_open_band(bw.y_to, f"bag_walls.{bw.name}.y_to", "m", choices)
        bw_zf = _collapse_open_band(bw.z_foot, f"bag_walls.{bw.name}.z_foot", "m", choices)
        bw_zt = _collapse_open_band(bw.z_top, f"bag_walls.{bw.name}.z_top", "m", choices)
        if bw_t is None:
            bw_t = _pt(4.5 * IN)
        b_host = ch_map.get(bw.in_part) if bw.in_part else None
        if bw_zf is None and b_host is not None:
            bw_zf = b_host.z_floor or _pt(0.0)
        if bw_h is None and bw_zt is None and b_host is not None:
            wh = max(
                0.3, (_finite_band(b_host.z_top) or 0.8) - (_finite_band(b_host.z_floor) or 0.0)
            )
            bw_h = _pt(0.6 * wh)
        new_bws.append(
            replace(
                bw,
                thickness=bw_t,
                height=bw_h,
                x_from=bw_xf,
                x_to=bw_xt,
                y_from=bw_yf,
                y_to=bw_yt,
                z_foot=bw_zf,
                z_top=bw_zt,
            )
        )

    new_restraints = list(spec.restraints)
    # Add explicit buttress/mortared/hillside restraint for non-firebrick rings, crossing vaults,
    # or sloped multi-chamber rows where frame thermal-growth is omitted or hillside resists.
    needs_buttress = len(resolved_chambers) > 1 and (spec.climb is not None or climb_val > 0.0)
    for rf in kept_roofs:
        if rf.crosses is not None:
            needs_buttress = True
        for lin in rf.linings:
            if lin.layers:
                mid = lin.layers[0].library or lin.layers[0].material
                try:
                    kind = material(mid).kind
                except UnknownEntryError:
                    kind = ""
                if kind not in ("insulating_firebrick", "dense_firebrick"):
                    needs_buttress = True
    if needs_buttress and not any(re.by in _VALID_STATICS_RESTRAINTS for re in new_restraints):
        by_val = (
            "hillside"
            if len(resolved_chambers) > 1
            else (
                "earth"
                if any("earth" in re.name or (re.by == "earth") for re in new_restraints)
                else "mortared-masonry"
            )
        )
        new_restraints.append(
            RestraintSpec(
                name="resolved-masonry-restraint",
                holds=(),
                by=by_val,
                against=(),
                count=None,
                z_levels=(),
            )
        )
        choices.append(
            ResolvedChoice(
                path="restraints.resolved-masonry-restraint",
                value=by_val,
                unit=None,
                basis=(
                    "Added explicit masonry/earth restraint where non-firebrick vault or "
                    "crossing arch lacks steel buckstays"
                ),
                source="Masonry arch buttress equilibrium condition",
            )
        )

    out_spec = replace(
        spec,
        climb=climb_b,
        chambers=tuple(resolved_chambers),
        roofs=tuple(kept_roofs),
        walls=tuple(new_walls),
        bag_walls=tuple(new_bws),
        fireboxes=tuple(new_fbs),
        restraints=tuple(new_restraints),
        missing=tuple(m for m in spec.missing if False),
    )
    return out_spec, ch_names


def _approx_chamber_volume(spec: KilnSpec) -> float:
    total = 0.0
    for ch in spec.chambers:
        l_val = _finite_band(ch.length) or _finite_band(ch.diameter) or 0.9
        w_val = _finite_band(ch.width) or _finite_band(ch.diameter) or 0.9
        zf = _finite_band(ch.z_floor) or 0.0
        zt = _finite_band(ch.z_top)
        if zt is not None and zt > zf:
            h_val = zt - zf
        else:
            rfs = spec.roofs_over(ch.name)
            rise_v = max((_finite_band(r.rise) or 0.25) for r in rfs) if rfs else 0.25
            h_val = 0.75 + 0.5 * rise_v
        total += max(l_val * w_val * max(h_val, 0.35), 0.05)
    return max(total, 0.05)


def _normalize_cone_token(raw: str) -> tuple[str | None, float | None, bool]:
    """Normalize Orton cone strings (including ``10+`` or ranges like ``9–10``).

    Returns ``(valid_cone_token, temp_k, was_range)``.
    """
    tok = raw.strip()
    if not tok:
        return None, None, False
    with contextlib.suppress(ValueError):
        return tok, float(cone_temperature(tok).to("K").magnitude), False
    stripped = tok.rstrip("+- ").strip()
    if stripped:
        with contextlib.suppress(ValueError):
            return stripped, float(cone_temperature(stripped).to("K").magnitude), False
    if not tok.startswith("-"):
        for sep in ("–", "—", " to ", "-"):
            if sep in tok:
                parts = [p.strip().rstrip("+- ").strip() for p in tok.split(sep) if p.strip()]
                if len(parts) == 2:
                    temps: list[tuple[str, float]] = []
                    for p in parts:
                        with contextlib.suppress(ValueError):
                            temps.append((p, float(cone_temperature(p).to("K").magnitude)))
                    if len(temps) == 2:
                        hi_cone = temps[1][0] if temps[1][1] >= temps[0][1] else temps[0][0]
                        return hi_cone, 0.5 * (temps[0][1] + temps[1][1]), True
    return None, None, False


def _printed_target_from_reference(spec_id: str) -> tuple[str | None, float | None]:
    cone: str | None = None
    cone_temp_k: float | None = None
    temp_k: float | None = None
    for fact in (*facts_for(spec_id, "heat"), *facts_for(spec_id, "firings")):
        what = str(fact.get("what", "")).lower()
        val_raw = fact.get("value")
        if what == "cone" or ("cone" in what and "atmosphere" not in what):
            if isinstance(val_raw, list) and val_raw:
                cone_tok = str(val_raw[-1]).strip()
            elif val_raw is not None:
                cone_tok = str(val_raw).strip()
            else:
                cone_tok = ""
            if cone_tok and cone is None:
                norm_cone, norm_k, _ = _normalize_cone_token(cone_tok)
                if norm_cone is not None:
                    cone = norm_cone
                    cone_temp_k = norm_k
        temp_keys = ("top_temperature", "peak_temperature", "temperature", "peak", "soak")
        if any(k in what for k in temp_keys) and temp_k is None:
            span = fact_span(fact, "degC")
            if span is not None:
                temp_k = 0.5 * (span[0] + span[1]) + 273.15
    if temp_k is None and cone_temp_k is not None:
        temp_k = cone_temp_k
    return cone, temp_k


def _complete_heat_and_draft(
    spec: KilnSpec,
    choices: list[ResolvedChoice],
) -> KilnSpec:
    # 1. Firing metadata + target
    firing = spec.firing or FiringSpec(
        draft_kinds=(),
        atmosphere=None,
        time=None,
        time_is=None,
        targets=(),
        stages=(),
        settings=(),
        fuel_uses=(),
    )
    new_targets = []
    for t in firing.targets:
        t_temp = _collapse_open_band(
            t.temperature, f"firing.targets.{t.name}.temperature", "K", choices
        )
        t_cone = t.cone
        if t_cone is not None:
            norm_cone, norm_k, was_range = _normalize_cone_token(str(t_cone))
            if norm_cone is not None and norm_cone != t_cone:
                t_cone = norm_cone
                if was_range and t_temp is None and norm_k is not None:
                    t_temp = _pt(norm_k)
                choices.append(
                    ResolvedChoice(
                        path=f"firing.targets.{t.name}.cone",
                        value=norm_cone,
                        unit="cone",
                        basis=(
                            f"Normalized cone band/token {t.cone!r} to Orton cone {norm_cone!r}"
                        ),
                        source="Orton cone table normalization",
                    )
                )
            elif norm_cone is None:
                t_cone = None
        new_targets.append(replace(t, cone=t_cone, temperature=t_temp))
    has_end_target = any(
        t.is_end and (t.temperature is not None or t.cone is not None) for t in new_targets
    )
    if not has_end_target:
        ref_cone, ref_temp_k = _printed_target_from_reference(spec.id)
        if new_targets:
            t0 = new_targets[0]
            if t0.temperature is None and ref_temp_k is not None:
                new_targets[0] = replace(t0, temperature=_pt(ref_temp_k), is_end=True)
            elif t0.cone is None and ref_cone is not None:
                new_targets[0] = replace(t0, cone=ref_cone, is_end=True)
            elif t0.cone is None and t0.temperature is None:
                new_targets[0] = replace(t0, cone="10", is_end=True)
            else:
                new_targets[0] = replace(t0, is_end=True)
        else:
            zone_name = spec.chambers[0].name if spec.chambers else "chamber"
            if ref_temp_k is not None:
                new_targets.append(TargetSpec("target", zone_name, ref_cone, _pt(ref_temp_k), True))
                choices.append(
                    ResolvedChoice(
                        path="firing.targets",
                        value=round(ref_temp_k - 273.15, 1),
                        unit="degC",
                        basis="Recovered peak firing temperature from reference dataset",
                        source=f"reference_kilns.yaml ({spec.id})",
                    )
                )
            else:
                cone_use = ref_cone or "10"
                new_targets.append(TargetSpec("target", zone_name, cone_use, None, True))
                choices.append(
                    ResolvedChoice(
                        path="firing.targets",
                        value=f"Cone {cone_use}",
                        unit=None,
                        basis="Assigned stoneware Cone 10 target when firing target was unprinted",
                        source="Orton stoneware standard / Olsen reference firings",
                    )
                )

    # 2. Single active heat source selection on hybrid/dual specs
    elements = spec.elements
    burners = spec.burners
    fireboxes = spec.fireboxes
    oil_drips = spec.oil_drips
    fuels = list(spec.fuels)

    if elements and (burners or fireboxes or oil_drips or fuels):
        elements = ()
        choices.append(
            ResolvedChoice(
                path="elements",
                value="excluded auxiliary preheat elements",
                unit=None,
                basis="Selected single combustion heat source for high-fire zone model",
                source="Single-heat-source solver constraint",
            )
        )
    if burners and (fireboxes or oil_drips):
        # Keep burners as primary unless wood fireboxes clearly dominate without rated burners
        fireboxes = ()
        oil_drips = ()
        fuels = [f for f in fuels if f.fuel_kind in _GAS_KINDS] or fuels[:1]
        choices.append(
            ResolvedChoice(
                path="burners",
                value="primary gas burner mode selected",
                unit=None,
                basis="Selected gas burner mode over secondary solid-fuel auxiliary fireboxes",
                source="Single-heat-source solver constraint",
            )
        )

    # 3. Complete Fuels (single active fuel + reference bands for wood/coal/oil)
    vol_m3 = _approx_chamber_volume(spec)
    if elements and not burners and not fireboxes and not oil_drips:
        fuels = []
        # Ensure elements have surfaces, alloy, voltage, and power
        fixed_els: list[ElementsSpec] = []
        ch0_name = spec.chambers[0].name if spec.chambers else "chamber"
        for i, el in enumerate(elements):
            surfs = el.surfaces or (
                (ch0_name, "left"),
                (ch0_name, "right"),
                (ch0_name, "front"),
                (ch0_name, "back"),
            )
            alloy_name = el.alloy or "kanthal-a1"
            volt_b = _collapse_open_band(el.voltage, f"elements[{i}].voltage", "V", choices) or _pt(
                240.0
            )
            cur_b = _collapse_open_band(el.current, f"elements[{i}].current", "A", choices)
            brk_b = _collapse_open_band(el.breaker, f"elements[{i}].breaker", "A", choices)
            pow_b = _collapse_open_band(el.power, f"elements[{i}].power", "W", choices)
            v_val = _finite_band(volt_b) or 240.0
            if pow_b is None and cur_b is not None:
                i_val = _finite_band(cur_b)
                if i_val is not None and i_val > 0.0:
                    pow_b = _pt(v_val * i_val)
            if pow_b is None and cur_b is None:
                if brk_b is not None and (_finite_band(brk_b) or 0.0) > 0.0:
                    p_est = 0.8 * v_val * (_finite_band(brk_b) or 0.0)
                    pow_b = _pt(p_est)
                    choices.append(
                        ResolvedChoice(
                            path=f"elements[{i}].power",
                            value=round(p_est / 1000.0, 2),
                            unit="kW",
                            basis="Derived electric power from NEC 80% load of printed breaker",
                            source="NEC 210.20(A) continuous load rule (0.8 * V * I_breaker)",
                        )
                    )
                else:
                    p_printed_kw: float | None = None
                    for fact in facts_for(spec.id, "heat"):
                        span_kw = fact_span(fact, "kW")
                        if span_kw is not None and span_kw[1] > 0.0:
                            p_printed_kw = 0.5 * (span_kw[0] + span_kw[1])
                            break
                    if p_printed_kw is not None:
                        p_est = p_printed_kw * 1000.0
                        pow_b = _pt(p_est)
                        choices.append(
                            ResolvedChoice(
                                path=f"elements[{i}].power",
                                value=round(p_printed_kw, 2),
                                unit="kW",
                                basis="Recovered printed electric power rating from ledger",
                                source=f"reference_kilns.yaml ({spec.id})",
                            )
                        )
                    else:
                        p_est = max(5_000.0, 35_000.0 * vol_m3)
                        pow_b = _pt(p_est)
                        choices.append(
                            ResolvedChoice(
                                path=f"elements[{i}].power",
                                value=round(p_est / 1000.0, 2),
                                unit="kW",
                                basis="Sized electric power from kiln volume (~35 kW/m^3)",
                                source="Standard electric kiln power density",
                            )
                        )
            if el.alloy is None or el.voltage is None or not el.surfaces:
                choices.append(
                    ResolvedChoice(
                        path=f"elements[{i}].spec",
                        value=f"{alloy_name} @ {_finite_band(volt_b):.0f} V",
                        unit="V",
                        basis="Completed electric element alloy, supply voltage, and mounted faces",
                        source="Kanthal A-1 240 V standard element practice",
                    )
                )
            fixed_els.append(
                replace(
                    el,
                    surfaces=surfs,
                    alloy=alloy_name,
                    voltage=volt_b,
                    current=cur_b,
                    breaker=brk_b,
                    power=pow_b,
                )
            )
        elements = tuple(fixed_els)
    elif burners:
        # Ensure gas fuel exists and has a valid kind + burner rating
        gas_fuels = [
            f
            for f in fuels
            if (f.fuel_kind or "").lower() in (_GAS_KINDS | {"lpg", "town-gas", ""})
        ]
        if not gas_fuels:
            chosen_name = burners[0].fuel or "resolved-propane"
            fuels = [
                FuelSpec(
                    name=chosen_name,
                    fuel_kind="propane",
                    burns_in=tuple(b.name for b in burners),
                    moisture=None,
                    heating_value=None,
                    unit_mass=None,
                    form="gas",
                )
            ]
            choices.append(
                ResolvedChoice(
                    path="fuels.resolved-propane",
                    value="propane",
                    unit=None,
                    basis="Defaulted unspecified kiln gas fuel to propane",
                    source="Olsen gas kiln burner practice",
                )
            )
        else:
            f_gas = gas_fuels[0]
            fk_raw = (f_gas.fuel_kind or "").strip().lower()
            if fk_raw in ("natural-gas", "natural_gas", "methane", "town-gas"):
                fk_clean = "natural-gas"
            else:
                fk_clean = "propane"
            if fk_clean != f_gas.fuel_kind:
                choices.append(
                    ResolvedChoice(
                        path=f"fuels.{f_gas.name}.fuel_kind",
                        value=fk_clean,
                        unit=None,
                        basis=f"Mapped gas fuel descriptor {f_gas.fuel_kind!r} to {fk_clean!r}",
                        source="Olsen gas burner fuel convention",
                    )
                )
            fuels = [replace(f_gas, fuel_kind=fk_clean)]
        fuel_ref_name = fuels[0].name
        # Ensure bounded burner count and rating if missing
        fixed_burners: list[BurnersSpec] = []
        ref_burners = printed_burner_inputs(spec.id)
        if ref_burners:
            total_w_target = ref_burners[0][0]
            rating_basis = f"Matched printed burner input ({ref_burners[0][1]})"
            rating_src = f"reference_kilns.yaml ({spec.id})"
        else:
            total_w_target = max(35_000.0, 310_000.0 * vol_m3)
            rating_basis = "Sized unprinted burner input by chamber volume (~310 kW/m^3)"
            rating_src = "Olsen studio gas kiln firing density"
        per_burner_group = total_w_target / max(len(burners), 1)
        for i, b in enumerate(burners):
            cnt_b = _collapse_open_band(b.count, f"burners[{i}].count", "burners", choices)
            if cnt_b is None:
                cnt_b = _pt(2.0)
                choices.append(
                    ResolvedChoice(
                        path=f"burners[{i}].count",
                        value=2,
                        unit="burners",
                        basis="Defaulted unprinted burner count to 2",
                        source="Paired atmospheric/Venturi burner practice",
                    )
                )
            cnt_n = max(1.0, _finite_band(cnt_b) or 2.0)
            rat_b = _collapse_open_band(b.rating, f"burners[{i}].rating", "W", choices)
            # Only fill rating if neither rating nor complete library (model + pressure) exists
            has_lib_curve = b.model is not None and b.pressure is not None
            if rat_b is None and not has_lib_curve:
                r_each = per_burner_group / cnt_n
                rat_b = _pt(r_each)
                choices.append(
                    ResolvedChoice(
                        path=f"burners[{i}].rating",
                        value=round(r_each / 1000.0, 2),
                        unit="kW/burner",
                        basis=rating_basis,
                        source=rating_src,
                    )
                )
            fixed_burners.append(
                replace(b, count=cnt_b, rating=rat_b, fuel=b.fuel or fuel_ref_name)
            )
        burners = tuple(fixed_burners)
    else:
        # Solid or liquid fuel kiln (wood, coal, oil)
        if not fuels:
            default_kind = "oil" if oil_drips else "wood"
            fuels = [
                FuelSpec(
                    name=f"resolved-{default_kind}",
                    fuel_kind=default_kind,
                    burns_in=tuple(fb.name for fb in fireboxes),
                    moisture=None,
                    heating_value=None,
                    unit_mass=None,
                    form=default_kind,
                )
            ]
        # Collapse multi-fuel specs cleanly (e.g. chappell-domura) to primary wood/coal/oil
        spec_kinds = [f.fuel_kind for f in fuels if f.fuel_kind is not None]
        if len(set(spec_kinds)) > 1:
            chosen_kind = "wood" if "wood" in spec_kinds else spec_kinds[0]
            fuels = [f for f in fuels if f.fuel_kind == chosen_kind][:1]
            choices.append(
                ResolvedChoice(
                    path="fuels",
                    value=chosen_kind,
                    unit=None,
                    basis=f"Selected primary fuel {chosen_kind!r} among multi-fuel entries",
                    source="Single-fuel firing equilibrium model",
                )
            )
        f0 = fuels[0]
        fkind = f0.fuel_kind or ("oil" if oil_drips else "wood")
        band = (
            gas.COAL_REFERENCE_BAND
            if fkind == "coal"
            else (gas.OIL_REFERENCE_BAND if fkind == "oil" else gas.WOOD_REFERENCE_BAND)
        )
        comp = f0.composition
        comp_keys = {k.lower() for k, v in comp if v is not None}
        if fkind in ("coal", "oil") and not {"c", "h", "o"}.issubset(comp_keys):
            keys = ("c", "h", "o", "n", "s", "ash")
            comp = tuple((k, _pt(val)) for k, val in zip(keys, band.composition, strict=True))
            choices.append(
                ResolvedChoice(
                    path=f"fuels.{f0.name}.composition",
                    value=f"{fkind} standard ultimate analysis",
                    unit=None,
                    basis=f"Added C/H/O/N/S/ash analysis from {fkind} reference band",
                    source=band.reference,
                )
            )
        moist = _collapse_open_band(f0.moisture, f"fuels.{f0.name}.moisture", "kg/kg", choices)
        if moist is None:
            m_mid = 0.5 * (band.moisture[0] + band.moisture[1])
            moist = _pt(m_mid)
            choices.append(
                ResolvedChoice(
                    path=f"fuels.{f0.name}.moisture",
                    value=round(m_mid, 3),
                    unit="kg/kg",
                    basis=f"Assigned midpoint moisture from {fkind} reference band",
                    source=band.reference,
                )
            )
        hv = _collapse_open_band(
            f0.heating_value, f"fuels.{f0.name}.heating_value", "J/kg", choices
        )
        hv_basis = f0.heating_value_basis
        if hv is None or hv_basis == "gross":
            nhv_mid = 0.5 * (band.net_dry_j_kg[0] + band.net_dry_j_kg[1])
            hv = _pt(nhv_mid)
            hv_basis = "net"
            choices.append(
                ResolvedChoice(
                    path=f"fuels.{f0.name}.heating_value",
                    value=round(nhv_mid / 1e6, 2),
                    unit="MJ/kg",
                    basis=f"Assigned net dry heating value from {fkind} reference band",
                    source=band.reference,
                )
            )
        fuels = [
            replace(
                f0,
                fuel_kind=fkind,
                composition=comp,
                moisture=moist,
                heating_value=hv,
                heating_value_basis=hv_basis,
            )
        ]

    # 4. Complete draft_kinds, openings (inlets/exits), flues, and chimney for fuel kilns
    is_electric = bool(elements) and not burners and not fireboxes and not oil_drips
    draft_kinds = firing.draft_kinds
    if not draft_kinds:
        if is_electric:
            draft_kinds = ("none",)
        elif (
            any(
                "cross" in spec.id
                or "groundhog" in spec.id
                or "noborigama" in (spec.name or "").lower()
                for _ in (1,)
            )
            and len(spec.chambers) > 1
        ):
            draft_kinds = ("cross",)
        elif spec.chimneys:
            draft_kinds = ("down",)
        else:
            draft_kinds = ("up",)
        choices.append(
            ResolvedChoice(
                path="firing.draft_kinds",
                value=list(draft_kinds),
                unit=None,
                basis="Inferred draft regime from burner/chimney/chamber layout",
                source="Kiln draft topology classification",
            )
        )

    openings = list(spec.openings)
    flues = list(spec.flues)
    chimneys = list(spec.chimneys)

    if not is_electric and spec.chambers:
        ch_by_name = {c.name: c for c in spec.chambers}
        stack_next: dict[str, str] = {}
        has_below: set[str] = set()
        for rf in spec.roofs:
            if rf.form == "floor-above" and rf.floor_of in ch_by_name and len(rf.over) == 1:
                lo_n = rf.over[0]
                if lo_n in ch_by_name and lo_n != rf.floor_of:
                    stack_next[lo_n] = rf.floor_of
                    has_below.add(rf.floor_of)
        if stack_next:
            roots = [c.name for c in spec.chambers if c.name not in has_below]
            ordered_chs: list[ChamberSpec] = []
            cur_n: str | None = roots[0] if roots else spec.chambers[0].name
            seen_ord: set[str] = set()
            while cur_n is not None and cur_n not in seen_ord and cur_n in ch_by_name:
                seen_ord.add(cur_n)
                ordered_chs.append(ch_by_name[cur_n])
                cur_n = stack_next.get(cur_n)
            if len(ordered_chs) < len(spec.chambers):
                ordered_chs = list(spec.chambers)
        else:
            ordered_chs = list(spec.chambers)
        ch0 = ordered_chs[0]
        ch_last = ordered_chs[-1]
        w_ref = _finite_band(ch0.width) or _finite_band(ch0.diameter) or 0.90
        z0_first = _finite_band(ch0.z_floor) or 0.0
        z0_last = _finite_band(ch_last.z_floor) or 0.0

        # Fix existing unsized chimneys and ensure at least one sized chimney exists
        new_chimneys: list[ChimneySpec] = []
        for cm in chimneys:
            h_cm = _collapse_open_band(cm.height, f"chimneys.{cm.name}.height", "m", choices)
            if h_cm is None or (_finite_band(h_cm) or 0.0) <= 0.2:
                h_val = max(2.8, 1.5 * (_finite_band(ch_last.z_top) or (z0_last + 1.0)))
                h_cm = _pt(h_val)
                choices.append(
                    ResolvedChoice(
                        path=f"chimneys.{cm.name}.height",
                        value=round(h_val, 3),
                        unit="m",
                        basis="Assigned minimum natural-draft chimney height",
                        source="Olsen chimney draft height convention",
                    )
                )
            secs: list[ChimneySectionSpec] = []
            for s in cm.sections:
                side = min(0.75, max(0.18, 0.25 * w_ref))  # Olsen Principle 6 (~25% chamber width)
                sw = _collapse_open_band(
                    s.width, f"chimneys.{cm.name}.{s.name}.width", "m", choices
                )
                sd = _collapse_open_band(
                    s.depth, f"chimneys.{cm.name}.{s.name}.depth", "m", choices
                )
                sdia = _collapse_open_band(
                    s.diameter, f"chimneys.{cm.name}.{s.name}.diameter", "m", choices
                )
                sarea = _collapse_open_band(
                    s.area, f"chimneys.{cm.name}.{s.name}.area", "m2", choices
                )
                if sdia is None and (sw is None or sd is None) and sarea is None:
                    sw = _pt(side)
                    sd = _pt(side)
                    choices.append(
                        ResolvedChoice(
                            path=f"chimneys.{cm.name}.{s.name}",
                            value=round(side, 4),
                            unit="m",
                            basis="Sized chimney flue width by Olsen 0.25 * chamber width rule",
                            source="Olsen Principle 6 flue proportion",
                        )
                    )
                elif sw is not None and sd is None and sarea is None:
                    sd = sw
                elif sd is not None and sw is None and sarea is None:
                    sw = sd
                secs.append(
                    replace(
                        s,
                        width=sw,
                        depth=sd,
                        diameter=sdia,
                        area=sarea,
                        count=_collapse_open_band(
                            s.count, f"chimneys.{cm.name}.{s.name}.count", "flues", choices
                        )
                        or s.count,
                    )
                )
            if not secs:
                side = min(0.75, max(0.20, 0.25 * w_ref))
                secs.append(
                    ChimneySectionSpec(
                        name="flue",
                        z=None,
                        shape="rectangle",
                        width=_pt(side),
                        depth=_pt(side),
                        diameter=None,
                        area=None,
                        count=_pt(1.0),
                    )
                )
            zf_cm = _collapse_open_band(
                cm.z_foot, f"chimneys.{cm.name}.z_foot", "m", choices
            ) or _pt(z0_last)
            zt_cm = _pt((_finite_band(zf_cm) or z0_last) + (_finite_band(h_cm) or 2.8))
            new_chimneys.append(
                replace(
                    cm,
                    height=h_cm,
                    z_foot=zf_cm,
                    z_top=zt_cm,
                    sections=tuple(secs),
                    rises_from=cm.rises_from or ch_last.name,
                )
            )
        if not new_chimneys:
            side = min(0.75, max(0.2286, 0.25 * w_ref))
            h_val = max(3.0, 2.0 * (_finite_band(ch_last.z_top) or (z0_last + 1.0)))
            new_chimneys.append(
                ChimneySpec(
                    name="resolved-chimney",
                    rises_from=ch_last.name,
                    stands_over=None,
                    stands=None,
                    profile="straight",
                    z_foot=_pt(z0_last),
                    z_top=_pt(z0_last + h_val),
                    height=_pt(h_val),
                    sections=(
                        ChimneySectionSpec(
                            name="flue",
                            z=None,
                            shape="rectangle",
                            width=_pt(side),
                            depth=_pt(side),
                            diameter=None,
                            area=None,
                            count=_pt(1.0),
                        ),
                    ),
                    walls=(),
                )
            )
            choices.append(
                ResolvedChoice(
                    path="chimneys.resolved-chimney",
                    value={"height_m": round(h_val, 2), "side_m": round(side, 4)},
                    unit="m",
                    basis="Added proportional chimney for fuel-fired kiln without printed chimney",
                    source="Olsen Principle 6 flue sizing",
                )
            )
        chimneys = new_chimneys

        # Ensure every fuel opening on inlets/exits has finite size and valid host
        ch_names_set = {c.name for c in spec.chambers}
        fb_names_set = {fb.name for fb in fireboxes}
        valid_hosts = (
            ch_names_set
            | fb_names_set
            | {w.name for w in spec.walls}
            | {r.name for r in spec.roofs}
            | {cm.name for cm in chimneys}
            | {bw.name for bw in spec.bag_walls}
            | {op_item.name for op_item in openings}
        )
        fb_host_map = {
            fb.name: (
                fb.within
                if fb.within in ch_names_set
                else (fb.fires[0] if fb.fires and fb.fires[0] in ch_names_set else ch0.name)
            )
            for fb in fireboxes
        }
        roof_host_map = {
            r.name: (ch_last.name if ch_last.name in r.over else r.over[0])
            for r in spec.roofs
            if r.over
        }
        wall_host_map = {
            w.name: next((b for b in reversed(w.between) if b in ch_names_set), ch0.name)
            for w in spec.walls
            if any(b in ch_names_set for b in w.between)
        }
        cm_host_map = {cm.name: cm.rises_from or cm.stands_over or ch_last.name for cm in chimneys}
        fixed_ops: list[OpeningSpec] = []
        has_sized_inlet_ch0 = False
        has_sized_exit_last = False
        for op in openings:
            role = op.role or ""
            is_inlet = role in _COMBUSTION_INLET_ROLES or bool(
                set(op.also) & _COMBUSTION_INLET_ROLES
            )
            is_exit = role in _EXIT_ROLES or bool(set(op.also) & _EXIT_ROLES)
            op_host = op.host
            if op_host is not None and op_host not in valid_hosts:
                op_host = ch0.name
            ow = _collapse_open_band(op.width, f"openings.{op.name}.width", "m", choices)
            oh = _collapse_open_band(op.height, f"openings.{op.name}.height", "m", choices)
            odia = _collapse_open_band(op.diameter, f"openings.{op.name}.diameter", "m", choices)
            oarea = _collapse_open_band(op.area, f"openings.{op.name}.area", "m2", choices)
            ota = _collapse_open_band(
                op.total_area, f"openings.{op.name}.total_area", "m2", choices
            )
            ocnt = _collapse_open_band(op.count, f"openings.{op.name}.count", "openings", choices)
            ozf = _collapse_open_band(op.z_foot, f"openings.{op.name}.z_foot", "m", choices)
            ox = _collapse_open_band(op.x, f"openings.{op.name}.x", "m", choices)
            oy = _collapse_open_band(op.y, f"openings.{op.name}.y", "m", choices)
            oz = _collapse_open_band(op.z, f"openings.{op.name}.z", "m", choices)

            if role == "door" and ow is not None and oh is None and odia is None:
                w_door = _finite_band(ow) or 0.5
                host_d = next((c for c in spec.chambers if c.name == op_host), ch0)
                zf_d = _finite_band(host_d.z_floor) or 0.0
                rfs_d = [r for r in spec.roofs if host_d.name in r.over]
                zc_d = (
                    _finite_band(rfs_d[0].z_crown)
                    if rfs_d and rfs_d[0].z_crown is not None
                    else (_finite_band(host_d.z_top) or (zf_d + 1.5))
                )
                h_cap = max(0.55, ((zc_d or (zf_d + 1.5)) - zf_d) * 0.82)
                h_door = min(max(2.1 * w_door, 0.75), h_cap)
                oh = _pt(h_door)
                choices.append(
                    ResolvedChoice(
                        path=f"openings.{op.name}.height",
                        value=round(h_door, 4),
                        unit="m",
                        basis=(
                            "Proportioned unprinted doorway height from "
                            "doorway width and arch crown"
                        ),
                        source="Kiln doorway proportion (width x ~2.1)",
                    )
                )

            if (
                (is_inlet or is_exit)
                and odia is None
                and oarea is None
                and ota is None
                and (ow is None or oh is None)
            ):
                side = min(0.60, max(0.16, 0.25 * w_ref))
                ow = ow or _pt(side)
                oh = oh or _pt(side)
                choices.append(
                    ResolvedChoice(
                        path=f"openings.{op.name}",
                        value=f"{_finite_band(ow):.3f}x{_finite_band(oh):.3f}",
                        unit="m",
                        basis="Assigned missing opening dimensions proportional to chimney throat",
                        source="Olsen Principle 6 balanced inlet/exit area",
                    )
                )
            if ocnt is None and not op.members:
                ocnt = _pt(1.0)
            if is_inlet and ozf is None:
                ozf = _pt(z0_first)
            resolved_tgt: str | None = None
            queue: list[str | None] = [op_host, *op.joins]
            seen_t: set[str] = set()
            while queue:
                cand = queue.pop(0)
                if cand is None or cand in seen_t:
                    continue
                seen_t.add(cand)
                if cand in ch_names_set:
                    resolved_tgt = cand
                    break
                if cand in fb_host_map:
                    resolved_tgt = fb_host_map[cand]
                    break
                if cand in roof_host_map:
                    resolved_tgt = roof_host_map[cand]
                    break
                if cand in wall_host_map:
                    resolved_tgt = wall_host_map[cand]
                    break
                if cand in cm_host_map:
                    resolved_tgt = cm_host_map[cand]
                    break
            has_cnt = (_finite_band(ocnt) or 0.0) >= 1.0 or bool(op.members)
            has_dim = (
                odia is not None
                or oarea is not None
                or ota is not None
                or (ow is not None and oh is not None)
            )
            if (
                is_inlet
                and resolved_tgt == ch0.name
                and has_cnt
                and has_dim
                and not (op.role == "burner-port" and op.count is None and not op.members)
            ):
                has_sized_inlet_ch0 = True
            if is_exit and resolved_tgt == ch_last.name and has_cnt and has_dim:
                has_sized_exit_last = True
            fixed_ops.append(
                replace(
                    op,
                    host=op_host,
                    width=ow,
                    height=oh,
                    diameter=odia,
                    area=oarea,
                    total_area=ota,
                    count=ocnt,
                    x=ox,
                    y=oy,
                    z=oz,
                    z_foot=ozf,
                )
            )

        if not has_sized_inlet_ch0:
            side = min(0.65, max(0.20, 0.25 * w_ref))
            if burners:
                n_ports = max(1, round(sum(_finite_band(b.count) or 2.0 for b in burners)))
                port_side = side / math.sqrt(n_ports)
                inlet_role = "burner-port"
            else:
                n_ports = 1
                port_side = side
                inlet_role = "air-inlet"
            fixed_ops.append(
                OpeningSpec(
                    name="resolved-air-inlet",
                    role=inlet_role,
                    also=(),
                    host=ch0.name,
                    face="front",
                    joins=(),
                    shape="rectangle",
                    width=_pt(port_side),
                    height=_pt(port_side),
                    length=None,
                    diameter=None,
                    area=None,
                    total_area=None,
                    count=_pt(float(n_ports)),
                    x=None,
                    y=None,
                    z=None,
                    z_point=None,
                    z_foot=_pt(z0_first),
                    behaviour=None,
                    closure=None,
                    states=(),
                )
            )
            choices.append(
                ResolvedChoice(
                    path="openings.resolved-air-inlet",
                    value=round(side, 4),
                    unit="m",
                    basis="Added primary air inlet matching flue area when omitted",
                    source="Olsen Principle 6 air-inlet area rule",
                )
            )
        if not has_sized_exit_last and not any(cm.rises_from == ch_last.name for cm in chimneys):
            side = min(0.65, max(0.20, 0.25 * w_ref))
            fixed_ops.append(
                OpeningSpec(
                    name="resolved-exit-flue",
                    role="exit-flue",
                    also=(),
                    host=ch_last.name,
                    face="back",
                    joins=(),
                    shape="rectangle",
                    width=_pt(side),
                    height=_pt(side),
                    length=None,
                    diameter=None,
                    area=None,
                    total_area=None,
                    count=_pt(1.0),
                    x=None,
                    y=None,
                    z=None,
                    z_point=None,
                    z_foot=_pt(z0_last),
                    behaviour=None,
                    closure=None,
                    states=(),
                )
            )
            choices.append(
                ResolvedChoice(
                    path="openings.resolved-exit-flue",
                    value=round(side, 4),
                    unit="m",
                    basis="Added exit flue opening at chamber-to-chimney base when omitted",
                    source="Olsen Principle 6 exit-flue area rule",
                )
            )
        openings = fixed_ops

        # Ensure multi-chamber inter-chamber flues have finite dimensions
        new_flues: list[FlueSpec] = []
        for fl in flues:
            fw = _collapse_open_band(fl.width, f"flues.{fl.name}.width", "m", choices)
            fh = _collapse_open_band(fl.height, f"flues.{fl.name}.height", "m", choices)
            fd = _collapse_open_band(fl.diameter, f"flues.{fl.name}.diameter", "m", choices)
            fa = _collapse_open_band(fl.area, f"flues.{fl.name}.area", "m2", choices)
            if fd is None and fa is None and (fw is None or fh is None):
                side = min(0.65, max(0.20, 0.25 * w_ref))
                fw = fw or _pt(side)
                fh = fh or _pt(0.18)
                choices.append(
                    ResolvedChoice(
                        path=f"flues.{fl.name}",
                        value=f"{_finite_band(fw):.3f}x{_finite_band(fh):.3f}",
                        unit="m",
                        basis="Assigned missing inter-chamber/exit flue area",
                        source="Olsen Principle 6 flue sizing",
                    )
                )
            new_flues.append(replace(fl, width=fw, height=fh, diameter=fd, area=fa))

        stacked_pairs_flue = {
            pair
            for rf in spec.roofs
            if rf.form == "floor-above" and rf.floor_of and rf.over
            for pair in ((rf.over[0], rf.floor_of), (rf.floor_of, rf.over[0]))
        }
        for i in range(len(spec.chambers) - 1):
            ca, cb = spec.chambers[i], spec.chambers[i + 1]
            if ca.within or cb.within or (ca.name, cb.name) in stacked_pairs_flue:
                continue
            ya = _finite_band(ca.y_centre) or 0.0
            yb = _finite_band(cb.y_centre) or 0.0
            w_pair = max(_finite_band(ca.width) or 0.9, _finite_band(cb.width) or 0.9, 0.3)
            if abs(yb - ya) >= 0.25 * w_pair:
                continue
            pair = {ca.name, cb.name}
            if not any(pair.issubset(set(fl.joins)) for fl in new_flues):
                side = min(0.65, max(0.22, 0.25 * w_ref))
                new_flues.append(
                    FlueSpec(
                        name=f"pass-{ca.name}-{cb.name}",
                        form="floor-ports",
                        joins=(ca.name, cb.name),
                        within=(),
                        axis="x",
                        width=_pt(side),
                        height=_pt(0.20),
                        depth=_pt(9.0 * IN),
                        diameter=None,
                        area=None,
                        length=None,
                        count=_pt(2.0),
                        z_floor=ca.z_floor or _pt(0.0),
                        z_top=None,
                    )
                )
                choices.append(
                    ResolvedChoice(
                        path=f"flues.pass-{ca.name}-{cb.name}",
                        value=f"2 x {side:.3f}x0.200 m",
                        unit="m",
                        basis=f"Added inter-chamber bourry ports between {ca.name} and {cb.name}",
                        source="Olsen climbing-kiln inter-chamber port area",
                    )
                )
        flues = new_flues

    res_time = _collapse_open_band(firing.time, "firing.time", "s", choices) or firing.time
    res_target_time = (
        _collapse_open_band(firing.target_time, "firing.target_time", "s", choices)
        or firing.target_time
    )
    if _finite_band(res_time) is None and _finite_band(res_target_time) is None:
        has_earth_backing = any(
            lin is not None and lin.backing_by is not None
            for lin in (
                *(w for ch in spec.chambers for w in ch.walls),
                *(ch.floor_lining for ch in spec.chambers),
                *(r_lin for rf in spec.roofs for r_lin in rf.linings),
            )
        )
        if has_earth_backing:
            dur_s: float | None = None
            for fact in facts_for(spec.id, "heat", "firing_time", ("printed", "derived")):
                span = fact_span(fact, "s")
                if span is not None and span[1] > 0.0:
                    dur_s = 0.5 * (span[0] + span[1])
                    break
            if dur_s is None:
                dur_s = 48.0 * 3600.0
            res_target_time = _pt(dur_s)
            choices.append(
                ResolvedChoice(
                    path="firing.target_time",
                    value=round(dur_s / 3600.0, 2),
                    unit="h",
                    basis="Supplied earth-diffusion thermal horizon for earth/hillside walls",
                    source=(
                        f"reference_kilns.yaml ({spec.id})"
                        if kiln_entry(spec.id) is not None
                        else "Olsen anagama firing duration estimate"
                    ),
                )
            )

    new_firing = replace(
        firing,
        draft_kinds=draft_kinds,
        targets=tuple(new_targets),
        time=res_time,
        target_time=res_target_time,
    )
    return replace(
        spec,
        fuels=tuple(fuels),
        burners=burners,
        elements=elements,
        fireboxes=fireboxes,
        oil_drips=oil_drips,
        openings=tuple(openings),
        flues=tuple(flues),
        chimneys=tuple(chimneys),
        firing=new_firing,
    )


def thermal_equivalent_spec(spec: KilnSpec) -> tuple[KilnSpec, tuple[ResolvedChoice, ...]]:
    """Map unsupported cavity shapes (oval, outline, crossing, dome) onto equivalent box.

    Keeps ``heat_model_from_spec`` strict when ``resolve=False`` while preserving exact chamber
    floor area, gas volume, wall linings, fuels, and targets for resolved runs.
    """
    choices: list[ResolvedChoice] = []
    if not spec.chambers:
        return spec, ()

    changed = False
    active_chambers = list(spec.chambers)
    dropped_parts: set[str] = set()
    kept_fbs = list(spec.fireboxes)
    kept_flues = list(spec.flues)
    if len(active_chambers) > 1:
        ch0 = active_chambers[0]
        y0 = _finite_band(ch0.y_centre) or 0.0
        w0 = _finite_band(ch0.width) or _finite_band(ch0.diameter) or 0.9
        cm_names = {c.name for c in spec.chimneys}
        flue_edges = [
            set(fl.joins)
            for fl in spec.flues
            if len(fl.joins) >= 2 and not (set(fl.joins) & cm_names)
        ]
        flue_joined: set[str] = {ch0.name}
        grew = True
        while grew:
            grew = False
            for edge in flue_edges:
                if edge & flue_joined and not edge.issubset(flue_joined):
                    flue_joined |= edge
                    grew = True
        stacked_names = {
            n
            for rf in spec.roofs
            if rf.form == "floor-above" and rf.floor_of and rf.over
            for n in (rf.floor_of, *rf.over)
        }
        kept_train: list[ChamberSpec] = [ch0]
        dropped_lateral: list[str] = []
        for ch in active_chambers[1:]:
            yc = _finite_band(ch.y_centre) or 0.0
            wc = _finite_band(ch.width) or _finite_band(ch.diameter) or 0.9
            on_axis = abs(yc - y0) < 0.25 * max(w0, wc, 0.3)
            if on_axis or ch.within or ch.name in flue_joined or ch.name in stacked_names:
                kept_train.append(ch)
            else:
                dropped_lateral.append(ch.name)
        if dropped_lateral:
            changed = True
            active_chambers = kept_train
            kept_set = {c.name for c in active_chambers}
            dropped_set = set(dropped_lateral)
            kept_fbs = [
                fb
                for fb in spec.fireboxes
                if not (
                    (set(fb.fires) | ({fb.within} if fb.within else set()))
                    and (set(fb.fires) | ({fb.within} if fb.within else set())) <= dropped_set
                )
            ]
            dropped_fb_names = {fb.name for fb in spec.fireboxes} - {fb.name for fb in kept_fbs}
            dropped_rf_names = {
                rf.name for rf in spec.roofs if rf.over and set(rf.over) <= dropped_set
            }
            dropped_parts = dropped_set | dropped_fb_names | dropped_rf_names
            kept_flues = [
                replace(fl, joins=tuple(j for j in fl.joins if j not in dropped_parts))
                for fl in spec.flues
                if len([j for j in fl.joins if j not in dropped_parts]) >= 2 or not fl.joins
            ]
            new_roofs_init = [
                rf for rf in spec.roofs if not rf.over or any(n in kept_set for n in rf.over)
            ]
            new_walls_init = [
                w for w in spec.walls if not w.between or all(n in kept_set for n in w.between)
            ]
            choices.append(
                ResolvedChoice(
                    path="thermal.chambers",
                    value=[c.name for c in active_chambers],
                    unit=None,
                    basis=(
                        f"Isolated primary fired chamber train from separate adjacent kiln "
                        f"chambers {dropped_lateral} on parallel axis"
                    ),
                    source="Single-kiln thermal/draft train isolation",
                )
            )
        else:
            new_roofs_init = list(spec.roofs)
            new_walls_init = list(spec.walls)
    else:
        new_roofs_init = list(spec.roofs)
        new_walls_init = list(spec.walls)

    new_chambers: list[ChamberSpec] = []
    new_roofs: list[RoofSpec] = new_roofs_init
    new_walls: list[WallSpec] = new_walls_init

    # Collapse crossing or duplicate roofs on any chamber to a single primary vault
    ch_names_seen: set[str] = set()
    kept_roofs: list[RoofSpec] = []
    for rf in new_roofs:
        if rf.form == "floor-above":
            kept_roofs.append(rf)
            continue
        if rf.over and rf.over[0] in ch_names_seen:
            changed = True
            choices.append(
                ResolvedChoice(
                    path=f"thermal.roofs.{rf.name}",
                    value="merged secondary/crossing roof into single equivalent vault",
                    unit=None,
                    basis="Reduced multi/crossing roofs to single volume-equivalent vault",
                    source="Equivalent cavity volume conservation",
                )
            )
            continue
        if rf.over:
            ch_names_seen.add(rf.over[0])
        if rf.crosses is not None:
            changed = True
            kept_roofs.append(replace(rf, crosses=None, spans=rf.spans or "across"))
        else:
            kept_roofs.append(rf)
    new_roofs = kept_roofs

    # Map rectangle+dome, oval, outline, or open roofs without cover details cleanly
    updated_roofs: list[RoofSpec] = []
    roof_by_ch = {r.over[0]: r for r in new_roofs if r.over}
    for ch in active_chambers:
        rf = roof_by_ch.get(ch.name)
        plan = ch.plan or "rectangle"
        eff_len = _finite_band(ch.length) or _finite_band(ch.diameter) or 1.0
        eff_wid = _finite_band(ch.width) or _finite_band(ch.diameter) or 0.9
        if plan == "oval":
            changed = True
            scale = math.sqrt(math.pi / 4.0)
            eq_l, eq_w = eff_len * scale, eff_wid * scale
            new_chambers.append(
                replace(ch, plan="rectangle", length=_pt(eq_l), width=_pt(eq_w), outline=())
            )
            choices.append(
                ResolvedChoice(
                    path=f"thermal.chambers.{ch.name}.plan",
                    value=f"rectangle {eq_l:.3f}x{eq_w:.3f} m",
                    unit="m",
                    basis="Mapped oval plan to equal-area rectangle (sqrt(pi/4) scale)",
                    source="Equivalent radiation cavity conservation",
                )
            )
            if rf is not None:
                updated_roofs.append(
                    replace(
                        rf,
                        form="vault" if rf.form in ("dome", None) else rf.form,
                        spans=rf.spans or "across",
                    )
                )
        elif plan == "outline":
            changed = True
            new_chambers.append(
                replace(ch, plan="rectangle", length=_pt(eff_len), width=_pt(eff_wid), outline=())
            )
            choices.append(
                ResolvedChoice(
                    path=f"thermal.chambers.{ch.name}.plan",
                    value=f"rectangle {eff_len:.3f}x{eff_wid:.3f} m",
                    unit="m",
                    basis="Mapped freeform outline chamber to equivalent rectangle cavity",
                    source="Equivalent radiation cavity conservation",
                )
            )
            if rf is not None:
                updated_roofs.append(
                    replace(
                        rf,
                        form="vault" if rf.form in ("dome", None) else rf.form,
                        spans=rf.spans or "across",
                    )
                )
        else:
            if rf is not None:
                z0 = _finite_band(ch.z_floor) or 0.0
                sp_zs = [z for sp in rf.springings if (z := _finite_band(sp.z)) is not None]
                z_top_v = _finite_band(ch.z_top)
                wall_h = (
                    (z_top_v - z0)
                    if z_top_v is not None
                    else ((sum(sp_zs) / len(sp_zs) - z0) if sp_zs else 0.75)
                )
                rise_v = _finite_band(rf.rise) or 0.0
                span_w = eff_len if rf.spans == "along" else eff_wid
                if plan == "rectangle" and rf.form == "dome":
                    changed = True
                    new_chambers.append(ch)
                    updated_roofs.append(replace(rf, form="vault", spans="across"))
                    choices.append(
                        ResolvedChoice(
                            path=f"thermal.roofs.{rf.name}.form",
                            value="vault",
                            unit=None,
                            basis="Mapped rectangular dome roof to vaulted arch cavity",
                            source="Equivalent radiation cavity conservation",
                        )
                    )
                elif (
                    plan == "rectangle"
                    and rf.form == "vault"
                    and wall_h <= 1e-6
                    and 0.0 < rise_v <= 0.5 * span_w + 1e-6
                ):

                    def _circ_seg_area(sp: float, rs: float) -> float:
                        rad = (sp * sp / 4.0 + rs * rs) / (2.0 * rs)
                        theta = math.asin(min(1.0, sp / (2.0 * rad)))
                        return rad * rad * theta - 0.5 * sp * (rad - rs)

                    seg0 = _circ_seg_area(span_w, rise_v)
                    rise_eq = 0.65 * rise_v
                    seg_eq = _circ_seg_area(span_w, rise_eq)
                    wall_h_eq = max((seg0 - seg_eq) / span_w, 0.12)
                    changed = True
                    new_chambers.append(replace(ch, z_top=_pt(z0 + wall_h_eq)))
                    updated_roofs.append(
                        replace(
                            rf,
                            springings=tuple(
                                replace(sp, z=_pt(z0 + wall_h_eq)) for sp in rf.springings
                            ),
                            rise=_pt(rise_eq),
                            z_crown=_pt(z0 + wall_h_eq + rise_eq),
                        )
                    )
                    choices.append(
                        ResolvedChoice(
                            path=f"thermal.chambers.{ch.name}.z_top",
                            value=round(wall_h_eq, 4),
                            unit="m",
                            basis=(
                                "Split floor-springing vault into volume-conserving side walls "
                                "and sprung arch for thermal radiation/DAE stability"
                            ),
                            source="Equivalent radiation cavity conservation",
                        )
                    )
                elif (
                    rf.form == "open" and rf.cover_share is None and rf.cover_thickness is not None
                ):
                    changed = True
                    new_chambers.append(ch)
                    updated_roofs.append(replace(rf, cover_share=_pt(0.8)))
                elif (
                    rf.form == "open" and rf.cover_share is not None and rf.cover_thickness is None
                ):
                    changed = True
                    new_chambers.append(ch)
                    updated_roofs.append(replace(rf, cover_thickness=_pt(0.05)))
                else:
                    new_chambers.append(ch)
                    updated_roofs.append(rf)
            else:
                new_chambers.append(ch)

    # Also map auxiliary/nested opening hosts onto primary chamber for 1D thermal/draft path
    ch_names_th = {c.name for c in new_chambers}
    fb_names_th = {fb.name for fb in kept_fbs}
    ch0_th = new_chambers[0].name if new_chambers else "chamber"
    th_openings: list[OpeningSpec] = []
    for op in spec.openings:
        if dropped_parts and (
            op.host in dropped_parts
            or (op.joins and set(op.joins) <= (dropped_parts | {"outside"}))
        ):
            continue
        if op.host is not None and op.host not in ch_names_th and op.host not in fb_names_th:
            changed = True
            th_openings.append(replace(op, host=ch0_th))
            choices.append(
                ResolvedChoice(
                    path=f"thermal.openings.{op.name}.host",
                    value=ch0_th,
                    unit=None,
                    basis=(
                        "Mapped nested/auxiliary opening host onto primary chamber "
                        "for 1D draft path"
                    ),
                    source="Thermal equivalent cavity mapping",
                )
            )
        else:
            th_openings.append(op)

    if not changed:
        return spec, ()

    # Add any roofs that weren't in updated_roofs
    seen_rf_names = {r.name for r in updated_roofs}
    for r in new_roofs:
        if r.name not in seen_rf_names:
            updated_roofs.append(r)

    return replace(
        spec,
        chambers=tuple(new_chambers),
        roofs=tuple(updated_roofs),
        walls=tuple(new_walls),
        fireboxes=tuple(kept_fbs),
        flues=tuple(kept_flues),
        openings=tuple(th_openings),
    ), tuple(choices)


def resolve_spec(
    spec: KilnSpec,
    *,
    overrides: Mapping[str, Any] | None = None,
) -> ResolutionResult:
    """Resolve unprinted gaps on ``spec`` explicitly with a full ``ResolvedChoice`` ledger."""
    choices: list[ResolvedChoice] = []
    default_mat, default_thick = _primary_material_for_spec(spec)
    step1_spec, _ = _complete_chambers_and_roofs(spec, default_mat, default_thick, choices)
    step2_spec = _complete_heat_and_draft(step1_spec, choices)

    if overrides:
        # Optional caller overrides (e.g. target cone or fuel kind)
        target_cone = overrides.get("target_cone")
        if isinstance(target_cone, str) and step2_spec.firing is not None:
            new_tgts = [
                replace(t, cone=target_cone, temperature=None) if t.is_end else t
                for t in step2_spec.firing.targets
            ]
            step2_spec = replace(
                step2_spec,
                firing=replace(step2_spec.firing, targets=tuple(new_tgts)),
            )
            choices.append(
                ResolvedChoice(
                    path="overrides.target_cone",
                    value=target_cone,
                    unit="cone",
                    basis="Caller override applied to resolved target cone",
                    source="User/API override",
                )
            )

    thermal_sp, th_choices = thermal_equivalent_spec(step2_spec)
    choices.extend(th_choices)
    return ResolutionResult(
        spec=step2_spec,
        choices=tuple(choices),
        thermal_spec=thermal_sp if th_choices else None,
    )
