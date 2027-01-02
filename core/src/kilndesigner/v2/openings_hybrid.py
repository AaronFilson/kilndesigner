"""Door header lintel sizing (BIA TN 31B / AISC 360-16) and hybrid electric+combustion analysis.

Door headers follow ``docs/research/door-headers.md`` (§D1–D2, §D7): effective span ``L``,
45° arching triangle (``W = 0.25·ρ·g·t·L²``, ``M = WL/6``) vs full-wall unarched loading
(``M = wL²/8``), required section modulus ``Sx`` at A36 ``Fb = 22,000 psi``, and standard AISC
angle/channel selection with an explicit cold-masonry caveat.

Hybrid firing follows ``docs/research/hybrid-firing.md`` (§1–§2): combined electric kW + burner
BTU/hr input, peak input share, late-firing delivered heat share via Cantera/GRI-Mech 3.0
available heat, Kanthal A-1/APM ``1050 °C`` endothermic gas limit, and advisory handover guidance.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any, Literal

import yaml

from kilndesigner.library import Alloy, Material, alloys, materials
from kilndesigner.units import Q_, parse_quantity, si
from kilndesigner.v2.codes import (
    BrickedDoorSetback,
    HingedDoorMechanics,
    check_bricked_door_setback,
    check_hinged_door_mechanics,
)
from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.geometry import GeometryPreview, PlanChamberPreview, geometry_preview_from_spec
from kilndesigner.v2.heat import burners, gas
from kilndesigner.v2.heat.constants import CONTINUOUS_FRACTION
from kilndesigner.v2.heat.from_spec import (
    fuel_from_spec,
    geometry_summary_from_spec,
    target_from_spec,
)
from kilndesigner.v2.report import V2Report
from kilndesigner.v2.spec import (
    Band,
    ChamberSpec,
    ElementsSpec,
    KilnSpec,
    LiningSpec,
    MissingField,
    OpeningSpec,
)

type LoadModel = Literal["arching_triangle", "full_wall", "unmodelled"]

_GRAVITY_M_S2 = 9.80665
_DEFAULT_BEARING_M = 0.1016  # 4 in minimum end bearing (BIA TN 31B / TMS 402-16 §5.2.1.3)
_ARCHING_APEX_CLEARANCE_M = 0.2032  # 8 in above 45° triangle apex (CMHA TEK 17-01D / BIA TN 31B)
_ALLOWABLE_FB_PA = 22_000.0 * 6_894.757_293_168_361  # 22,000 psi A36 braced (BIA TN 31B)
_IN3_TO_M3 = 1.6387064e-5
_M3_TO_FT3 = 35.314_666_721_488_59
_KW_PER_BTU_HR = 1.0 / 3_412.141_633_127_942
_DEFAULT_PROPANE_PSI = 10.0
_DEFAULT_TARGET_K = 1558.15  # Cone 10 at 60 °C/h
_DEFAULT_AMBIENT_K = 294.15

# Standard AISC lintel angles and channels ordered by geometric-axis Sx (in³)
# from docs/research/door-headers.md (§D1.6, §D2) and kiln-hardware.md §4.7.1.
_LINTEL_SECTIONS: tuple[tuple[str, float], ...] = (
    ("L2.5x2.5x1/4", 0.39),
    ("L3x3x1/4", 0.569),
    ("L3.5x3.5x1/4", 0.79),
    ("L4x4x1/4", 1.03),
    ("C4x5.4", 1.92),
    ("C5x6.7", 2.99),
    ("C6x8.2", 4.35),
    ("C8x11.5", 8.14),
)

_BIA_CAVEAT = (
    "BIA TN 31B and AISC 360-16 lintel formulas apply to cold building brick in "
    "portland-cement-lime mortar; dry-laid or hot refractory masonry arching and high-temperature "
    "steel creep are outside BIA test data."
)

_GAS_FUEL_KINDS = frozenset({"propane", "natural-gas", "natural_gas", "methane", "lp", "butane"})
_NATURAL_GAS_KINDS = frozenset({"natural-gas", "natural_gas", "methane"})
_HINGED_CLOSURE_TOKENS = frozenset(
    {"hinged", "double-hinged", "double_hinged", "swing", "swings", "pivoting", "leaf"}
)


@dataclass(frozen=True)
class DoorHeaderItem:
    """BIA TN 31B / AISC 360-16 lintel analysis for one door opening."""

    name: str
    host: str | None
    face: str | None
    shape: str | None
    clear_span_m: float | None
    bearing_m: float | None
    effective_span_m: float | None
    wall_thickness_m: float | None
    wall_above_m: float | None
    arching_applies: bool | None
    load_model: LoadModel
    total_load_n: float | None
    max_moment_nm: float | None
    required_sx_in3: float | None
    recommended_section: str | None
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize this door header item to a JSON-compatible dictionary."""
        return {
            "name": self.name,
            "host": self.host,
            "face": self.face,
            "shape": self.shape,
            "clear_span_m": self.clear_span_m,
            "bearing_m": self.bearing_m,
            "effective_span_m": self.effective_span_m,
            "wall_thickness_m": self.wall_thickness_m,
            "wall_above_m": self.wall_above_m,
            "arching_applies": self.arching_applies,
            "load_model": self.load_model,
            "total_load_n": self.total_load_n,
            "max_moment_nm": self.max_moment_nm,
            "required_sx_in3": self.required_sx_in3,
            "recommended_section": self.recommended_section,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class DoorHeaderAnalysis:
    """Aggregated door header analysis across all door openings in a ``KilnSpec``."""

    id: str
    name: str
    doors: tuple[DoorHeaderItem, ...]
    missing: tuple[MissingField, ...]
    notes: tuple[str, ...]
    door_checks: tuple[HingedDoorMechanics | BrickedDoorSetback, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize the door header analysis to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "doors": [d.to_dict() for d in self.doors],
            "door_checks": [c.to_dict() for c in self.door_checks],
            "missing": [{"path": m.path, "reason": m.reason} for m in self.missing],
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class HybridFiringAnalysis:
    """Hybrid electric + combustion firing heat-share and handover analysis."""

    id: str
    name: str
    alloy_id: str
    alloy_name: str
    endothermic_limit_c: float
    handover_temp_c: float
    electric_kw: float | None
    burner_btu_hr: float | None
    burner_kw: float | None
    total_peak_input_kw: float | None
    electric_peak_share: float | None
    late_available_heat_fraction: float | None
    late_burner_delivered_kw: float | None
    late_electric_share: float | None
    target_temp_c: float | None
    fuel_kinds: tuple[str, ...]
    missing: tuple[MissingField, ...]
    notes: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize the hybrid firing analysis to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "alloy_id": self.alloy_id,
            "alloy_name": self.alloy_name,
            "endothermic_limit_c": self.endothermic_limit_c,
            "handover_temp_c": self.handover_temp_c,
            "electric_kw": self.electric_kw,
            "burner_btu_hr": self.burner_btu_hr,
            "burner_kw": self.burner_kw,
            "total_peak_input_kw": self.total_peak_input_kw,
            "electric_peak_share": self.electric_peak_share,
            "late_available_heat_fraction": self.late_available_heat_fraction,
            "late_burner_delivered_kw": self.late_burner_delivered_kw,
            "late_electric_share": self.late_electric_share,
            "target_temp_c": self.target_temp_c,
            "fuel_kinds": list(self.fuel_kinds),
            "missing": [{"path": m.path, "reason": m.reason} for m in self.missing],
            "notes": list(self.notes),
        }


def _band_point(band: Band | None) -> float | None:
    if band is None:
        return None
    val = band.nominal if band.nominal is not None else band.point
    return float(val) if math.isfinite(val) else None


def _band_positive(band: Band | None) -> float | None:
    val = _band_point(band)
    return val if val is not None and val > 0.0 else None


def _is_door_opening(op: OpeningSpec) -> bool:
    if op.role == "door" or "door" in op.also:
        return True
    return op.role is None and "door" in op.name.lower()


def _select_wall_lining(ch: ChamberSpec, face: str | None) -> LiningSpec | None:
    if not ch.walls:
        return None
    if face is not None:
        for w in ch.walls:
            if face in w.faces:
                return w
    for w in ch.walls:
        if "all" in w.faces or not w.faces:
            return w
    return ch.walls[0]


def _estimate_density_from_text(material_text: str) -> float:
    low = material_text.lower()
    if "ifb" in low or "insulating" in low:
        return 550.0
    if "fibre" in low or "fiber" in low or "blanket" in low:
        return 128.0
    if "dense" in low or "firebrick" in low or "fireclay" in low or "brick" in low:
        return 2100.0
    return 1800.0


def _wall_thickness_and_density(
    ch: ChamberSpec | None,
    ch_prev: PlanChamberPreview | None,
    face: str | None,
    mats: dict[str, Material],
    notes: list[str],
) -> tuple[float | None, float | None]:
    if ch is not None:
        lin = _select_wall_lining(ch, face)
        if lin is not None:
            if lin.layers:
                total_t = 0.0
                total_mass = 0.0
                used_fallback = False
                for layer in lin.layers:
                    t = _band_positive(layer.thickness)
                    if t is None:
                        continue
                    mat_obj: Material | None = None
                    if layer.library is not None and layer.library in mats:
                        mat_obj = mats[layer.library]
                    elif layer.material in mats:
                        mat_obj = mats[layer.material]
                    if mat_obj is not None:
                        rho = float(si(parse_quantity(mat_obj.density), "kg/m**3"))
                    else:
                        rho = _estimate_density_from_text(layer.material)
                        used_fallback = True
                    total_t += t
                    total_mass += rho * t
                if total_t > 0.0:
                    if used_fallback:
                        notes.append(
                            "Host wall material is not in library; masonry density estimated "
                            "from layer description."
                        )
                    return total_t, total_mass / total_t
            kt = _band_positive(lin.known_thickness)
            if kt is not None:
                notes.append("Wall layers unspecified; assumed 1800 kg/m³ masonry density.")
                return kt, 1800.0

    if ch_prev is not None and ch_prev.wall_thickness_m > 0.0:
        notes.append("Wall density unspecified; assumed 1800 kg/m³ masonry density.")
        return ch_prev.wall_thickness_m, 1800.0
    return None, None


def _wall_above_door(
    spec: KilnSpec,
    op: OpeningSpec,
    ch: ChamberSpec | None,
    ch_prev: PlanChamberPreview | None,
) -> float | None:
    z_floor = (
        ch_prev.z_floor
        if ch_prev is not None
        else ((_band_point(ch.z_floor) if ch is not None else None) or 0.0)
    )
    z_top: float | None = ch_prev.z_top if ch_prev is not None else None
    if z_top is None and ch is not None:
        z_top = _band_point(ch.z_top)
        if z_top is None:
            h_band = spec.chamber_height(ch.name)
            h_ch = _band_positive(h_band)
            if h_ch is not None:
                z_top = z_floor + h_ch
    if z_top is None:
        return None

    z_head: float | None = None
    if op.z_point == "head":
        z_head = _band_point(op.z)
    if z_head is None:
        door_h = _band_positive(op.height)
        if door_h is None:
            return None
        z_sill = _band_point(op.z_foot)
        if z_sill is None and op.z_point in (None, "foot", "sill"):
            z_sill = _band_point(op.z)
        if z_sill is None:
            z_sill = z_floor
        z_head = z_sill + door_h
    return max(0.0, z_top - z_head)


def _select_lintel_section(req_sx_in3: float) -> tuple[str, bool]:
    for name, sx in _LINTEL_SECTIONS:
        if sx >= req_sx_in3:
            return name, False
    return _LINTEL_SECTIONS[-1][0], True


def _door_leaf_thickness_and_density(
    op: OpeningSpec,
    wall_t: float,
    wall_rho: float,
    mats: dict[str, Material],
) -> tuple[float, float]:
    leaf = op.leaf
    if leaf is not None:
        if leaf.layers:
            total_t = 0.0
            total_mass = 0.0
            for layer in leaf.layers:
                t = _band_positive(layer.thickness)
                if t is None:
                    continue
                mat_obj = (
                    mats.get(layer.library) if layer.library is not None else None
                ) or mats.get(layer.material)
                rho = (
                    float(si(parse_quantity(mat_obj.density), "kg/m**3"))
                    if mat_obj is not None
                    else _estimate_density_from_text(layer.material)
                )
                total_t += t
                total_mass += rho * t
            if total_t > 0.0:
                return total_t, total_mass / total_t
        kt = _band_positive(leaf.known_thickness)
        if kt is not None:
            return kt, wall_rho
    return wall_t, wall_rho


def door_headers_from_spec(
    spec: KilnSpec,
    *,
    preview: GeometryPreview | None = None,
) -> DoorHeaderAnalysis:
    """Analyze door openings in ``spec.openings`` using BIA TN 31B and AISC 360-16."""
    geom = preview if preview is not None else geometry_preview_from_spec(spec)
    ch_map = {ch.name: ch for ch in spec.chambers}
    ch_prev_map = {ch.name: ch for ch in geom.chambers}
    mats = materials()

    door_specs = [op for op in spec.openings if _is_door_opening(op)]
    if not door_specs:
        return DoorHeaderAnalysis(
            id=spec.id,
            name=spec.name,
            doors=(),
            missing=(),
            notes=("No door openings defined in KilnSpec.",),
            door_checks=(),
        )

    items: list[DoorHeaderItem] = []
    door_checks: list[HingedDoorMechanics | BrickedDoorSetback] = []
    missing: list[MissingField] = []

    for op in door_specs:
        item_notes: list[str] = [_BIA_CAVEAT]
        host_name = op.host or (spec.chambers[0].name if spec.chambers else None)
        ch = ch_map.get(host_name) if host_name is not None else None
        ch_prev = ch_prev_map.get(host_name) if host_name is not None else None

        clear_span = _band_positive(op.width) or _band_positive(op.diameter)
        bearing = _band_positive(op.bearing) or _DEFAULT_BEARING_M
        if op.bearing is None:
            item_notes.append(
                "End bearing not specified; assumed 4 in (101.6 mm) per BIA TN 31B / TMS 402-16."
            )

        wall_t, wall_rho = _wall_thickness_and_density(ch, ch_prev, op.face, mats, item_notes)
        wall_above = _wall_above_door(spec, op, ch, ch_prev)

        if op.shape in ("arched", "round-head", "segmental-head"):
            item_notes.append(
                f"Opening shape is {op.shape!r} (masonry arch head); steel lintel sizing below is "
                "reported as an equivalent BIA steel-header reference."
            )

        missing_here = False
        if clear_span is None:
            missing.append(MissingField(f"{op.name}.width", "door clear width is not given"))
            missing_here = True
        if wall_t is None or wall_rho is None:
            missing.append(MissingField(f"{op.name}.host_wall", "host wall thickness is not given"))
            missing_here = True
        if wall_above is None:
            missing.append(
                MissingField(
                    f"{op.name}.wall_above",
                    "door height or wall top elevation is not given",
                )
            )
            missing_here = True

        if missing_here:
            items.append(
                DoorHeaderItem(
                    name=op.name,
                    host=host_name,
                    face=op.face,
                    shape=op.shape,
                    clear_span_m=clear_span,
                    bearing_m=bearing if clear_span is not None else None,
                    effective_span_m=(clear_span + bearing) if clear_span is not None else None,
                    wall_thickness_m=wall_t,
                    wall_above_m=wall_above,
                    arching_applies=None,
                    load_model="unmodelled",
                    total_load_n=None,
                    max_moment_nm=None,
                    required_sx_in3=None,
                    recommended_section=None,
                    notes=tuple(item_notes),
                )
            )
            continue

        assert clear_span is not None
        assert wall_t is not None
        assert wall_rho is not None
        assert wall_above is not None

        eff_span = clear_span + bearing
        min_arch_height = 0.5 * eff_span + _ARCHING_APEX_CLEARANCE_M
        arching = wall_above >= min_arch_height

        if arching:
            load_model: LoadModel = "arching_triangle"
            total_load_n = 0.25 * wall_rho * _GRAVITY_M_S2 * wall_t * (eff_span**2)
            max_moment_nm = total_load_n * eff_span / 6.0
            item_notes.append(
                f"Wall above ({wall_above:.3f} m) ≥ L/2 + 8 in ({min_arch_height:.3f} m): "
                "BIA 45° arching triangle applies (W = 0.25·ρ·g·t·L², M = WL/6)."
            )
        else:
            load_model = "full_wall"
            w_n_per_m = wall_rho * _GRAVITY_M_S2 * wall_t * wall_above
            total_load_n = w_n_per_m * eff_span
            max_moment_nm = w_n_per_m * (eff_span**2) / 8.0
            item_notes.append(
                f"Wall above ({wall_above:.3f} m) < L/2 + 8 in ({min_arch_height:.3f} m): "
                "full unarched wall weight applies (M = wL²/8)."
            )

        req_sx_m3 = max_moment_nm / _ALLOWABLE_FB_PA
        req_sx_in3 = req_sx_m3 / _IN3_TO_M3
        section, capped = _select_lintel_section(req_sx_in3)
        if capped:
            item_notes.append(
                f"Required Sx ({req_sx_in3:.2f} in³) exceeds {_LINTEL_SECTIONS[-1][0]} "
                "(8.14 in³); consider built-up or double channels."
            )

        items.append(
            DoorHeaderItem(
                name=op.name,
                host=host_name,
                face=op.face,
                shape=op.shape,
                clear_span_m=clear_span,
                bearing_m=bearing,
                effective_span_m=eff_span,
                wall_thickness_m=wall_t,
                wall_above_m=wall_above,
                arching_applies=arching,
                load_model=load_model,
                total_load_n=total_load_n,
                max_moment_nm=max_moment_nm,
                required_sx_in3=req_sx_in3,
                recommended_section=section,
                notes=tuple(item_notes),
            )
        )

        door_h = _band_positive(op.height)
        if door_h is not None:
            door_t, door_rho = _door_leaf_thickness_and_density(op, wall_t, wall_rho, mats)
            closure_low = (op.closure or "").strip().lower()
            beh_low = (op.behaviour or "").strip().lower()
            is_hinged = closure_low in _HINGED_CLOSURE_TOKENS or beh_low in _HINGED_CLOSURE_TOKENS
            if is_hinged:
                door_checks.append(
                    check_hinged_door_mechanics(
                        door_width_m=clear_span,
                        door_height_m=door_h,
                        door_thickness_m=door_t,
                        density_kg_m3=door_rho,
                        double_leaf="double" in closure_low or "double" in beh_low,
                        seal_distance_m=wall_t,
                    )
                )
            else:
                setback_m = _band_positive(op.depth) or door_t
                door_checks.append(
                    check_bricked_door_setback(
                        opening_width_m=clear_span,
                        opening_height_m=door_h,
                        door_thickness_m=door_t,
                        jamb_thickness_m=wall_t,
                        setback_m=setback_m,
                        density_kg_m3=door_rho,
                    )
                )

    return DoorHeaderAnalysis(
        id=spec.id,
        name=spec.name,
        doors=tuple(items),
        missing=tuple(missing),
        notes=(_BIA_CAVEAT,),
        door_checks=tuple(door_checks),
    )


# ---- Hybrid firing analysis ---------------------------------------------------------------------


@cache
def _gas_data() -> dict[str, Any]:
    text = resources.files("kilndesigner.data").joinpath("gas.yaml").read_text(encoding="utf-8")
    loaded: dict[str, Any] = yaml.safe_load(text)
    return loaded


def _is_hybrid_spec(spec: KilnSpec) -> bool:
    if not spec.elements:
        return False
    has_gas = bool(spec.burners) or any(f.fuel_kind in _GAS_FUEL_KINDS for f in spec.fuels)
    return (
        has_gas
        or bool(spec.fireboxes)
        or bool(spec.oil_drips)
        or any(f.fuel_kind not in (None, "electric") for f in spec.fuels)
    )


def _resolve_alloy(alloy_name: str | None, notes: list[str]) -> tuple[str, Alloy]:
    table = alloys()
    if alloy_name is None:
        notes.append("Element alloy not specified; defaulted to Kanthal A-1.")
        return "kanthal-a1", table["kanthal-a1"]
    if alloy_name in table:
        return alloy_name, table[alloy_name]
    norm = alloy_name.strip().lower().replace("_", "-").replace(" ", "-")
    for aid, obj in table.items():
        if aid == norm or obj.name.lower().replace(" ", "-") == norm:
            return aid, obj
    notes.append(f"Unknown alloy {alloy_name!r}; defaulted to Kanthal A-1.")
    return "kanthal-a1", table["kanthal-a1"]


def _resolve_electric_kw(
    el: ElementsSpec,
    missing: list[MissingField],
) -> float | None:
    if el.power is not None and (p := _band_positive(el.power)) is not None:
        return p / 1000.0
    volts = _band_positive(el.voltage)
    if volts is not None:
        if el.current is not None and (curr := _band_positive(el.current)) is not None:
            return volts * curr / 1000.0
        if el.breaker is not None and (brk := _band_positive(el.breaker)) is not None:
            return volts * CONTINUOUS_FRACTION * brk / 1000.0
    missing.append(
        MissingField(
            path=f"{el.name}.power",
            reason="element power, current, or breaker rating is not given",
        )
    )
    return None


def _match_burner_model(
    model_name: str | None,
    venturi_models: dict[str, Any],
    power_models: dict[str, Any],
) -> tuple[str | None, str | None]:
    if not model_name:
        return None, None
    if model_name in venturi_models:
        return "venturi", model_name
    if model_name in power_models:
        return "power", model_name
    norm = model_name.upper().replace("-", "").replace(" ", "")
    for m in venturi_models:
        m_norm = m.upper().replace("-", "").replace(" ", "")
        if m_norm == norm or m_norm.endswith(norm):
            return "venturi", m
    for m in power_models:
        if m.upper().replace("-", "").replace(" ", "") == norm:
            return "power", m
    return None, model_name


def _resolve_burner_btu_hr(
    spec: KilnSpec,
    report: V2Report | None,
    missing: list[MissingField],
    notes: list[str],
) -> float | None:
    if not spec.burners:
        missing.append(
            MissingField(
                path="hybrid.burners",
                reason="no rated gas burners specified; solid/wood firing input rate is unmodelled",
            )
        )
        return None

    try:
        inp = burners.burners_input_from_spec(spec)
    except burners.BurnerError:
        pass
    else:
        return float(inp.total)

    data = _gas_data()
    venturi_models: dict[str, Any] = data["venturi_burners"]["models"]
    power_models: dict[str, Any] = data["power_burners"]["models"]

    total_btu = 0.0
    for b in spec.burners:
        count = _band_positive(b.count)
        if count is None:
            missing.append(MissingField(f"{b.name}.count", "burner count is not given"))
            return None
        if b.rating is not None and (r_w := _band_positive(b.rating)) is not None:
            total_btu += count * float(si(Q_(r_w, "W"), "BTU/hr"))
            continue

        matched_kind, matched_model = _match_burner_model(b.model, venturi_models, power_models)
        if matched_kind == "power" and matched_model is not None:
            total_btu += count * float(power_models[matched_model]["btu_hr"])
            continue
        if matched_kind == "venturi" and matched_model is not None:
            curve = burners.curve(matched_model)
            is_ng = any(f.fuel_kind in _NATURAL_GAS_KINDS for f in spec.fuels)
            if is_ng and curve.natural_gas is not None:
                total_btu += count * curve.natural_gas[1]
                notes.append(
                    f"Burner {matched_model} rated at natural-gas line rating "
                    f"({curve.natural_gas[0]:g} in. w.c.)."
                )
                continue
            p_psi = (
                float(si(Q_(b.pressure.point, "Pa"), "psi"))
                if b.pressure is not None and _band_positive(b.pressure) is not None
                else _DEFAULT_PROPANE_PSI
            )
            if b.pressure is None:
                notes.append(
                    f"Burner pressure not given for {matched_model}; evaluated at "
                    f"{_DEFAULT_PROPANE_PSI:g} psi propane."
                )
            p_clamped = min(max(p_psi, curve.psi[0]), curve.psi[-1])
            total_btu += count * curve.at(p_clamped)
            continue

        # Fallback: Ward 10,000 BTU/ft³/hr if chamber volume is known.
        vol_m3 = (
            report.heat.numbers.get("volume")
            if report is not None and report.heat is not None
            else None
        )
        if vol_m3 is None:
            try:
                vol_m3 = geometry_summary_from_spec(spec).volume
            except NotModelledError:
                vol_m3 = None
        if vol_m3 is not None and math.isfinite(vol_m3) and vol_m3 > 0.0:
            est_btu = max(30_000.0, vol_m3 * _M3_TO_FT3 * 10_000.0)
            notes.append(
                "Burner rating/model unspecified; estimated peak burner input from Ward "
                "10,000 BTU/ft³/hr IFB guideline."
            )
            return est_btu

        missing.append(
            MissingField(
                path=f"{b.name}.rating",
                reason="burner rating, library model, or chamber volume is not given",
            )
        )
        return None
    return total_btu


def _resolve_combustion_fuel(spec: KilnSpec) -> gas.Fuel:
    # Build a fuel-only view (without elements) so fuel_from_spec resolves the combustion fuel.
    fuel_only = KilnSpec(
        id=spec.id,
        name=spec.name,
        mode=spec.mode,
        climb=spec.climb,
        chambers=spec.chambers,
        roofs=spec.roofs,
        walls=spec.walls,
        fireboxes=spec.fireboxes,
        openings=spec.openings,
        bag_walls=spec.bag_walls,
        flues=spec.flues,
        chimneys=spec.chimneys,
        dampers=spec.dampers,
        restraints=spec.restraints,
        fuels=spec.fuels,
        burners=spec.burners,
        elements=(),
        oil_drips=spec.oil_drips,
        firing=spec.firing,
        missing=spec.missing,
        site=spec.site,
        shells=spec.shells,
    )
    try:
        return fuel_from_spec(fuel_only)
    except NotModelledError:
        if any(f.fuel_kind in _NATURAL_GAS_KINDS for f in spec.fuels):
            return gas.natural_gas()
        return gas.propane()


def _late_available_heat(
    spec: KilnSpec,
    t_target_k: float,
    t_ambient_k: float,
    notes: list[str],
) -> float:
    fuel = _resolve_combustion_fuel(spec)
    t_clamped = min(max(t_target_k, gas.T_MIN + 50.0), gas.T_MAX - 50.0)
    prod = gas.products(fuel, 1.0, t_ambient_k)
    denom = fuel.hhv if fuel.hhv > 0.0 else prod.net_heat
    avail = prod.released(t_clamped) / denom
    notes.append(
        f"Available heat fraction ({avail:.1%}) at {t_clamped - 273.15:.0f} °C computed for "
        f"{fuel.name} at stoichiometric air (λ = 1.0) via Cantera GRI-Mech 3.0."
    )
    return min(max(avail, 0.0), 1.0)


def hybrid_from_spec(
    spec: KilnSpec,
    *,
    handover_temp_c: float = 900.0,
    report: V2Report | None = None,
) -> HybridFiringAnalysis | None:
    """Analyze a hybrid electric + combustion kiln, or return ``None`` if not hybrid."""
    if not _is_hybrid_spec(spec):
        return None

    missing: list[MissingField] = []
    notes: list[str] = []

    el = spec.elements[0]
    alloy_id, alloy_obj = _resolve_alloy(el.alloy, notes)
    endo_limit_c = float(si(alloy_obj.max_reducing_temperature, "degC"))

    electric_kw: float | None = 0.0
    for item in spec.elements:
        kw = _resolve_electric_kw(item, missing)
        if kw is None:
            electric_kw = None
            break
        electric_kw += kw

    burner_btu_hr = _resolve_burner_btu_hr(spec, report, missing, notes)
    burner_kw = burner_btu_hr * _KW_PER_BTU_HR if burner_btu_hr is not None else None

    total_peak_kw: float | None = None
    electric_peak_share: float | None = None
    if electric_kw is not None and burner_kw is not None:
        total_peak_kw = electric_kw + burner_kw
        if total_peak_kw > 0.0:
            electric_peak_share = electric_kw / total_peak_kw

    t_target_k: float | None = None
    if report is not None and report.heat is not None:
        cand = report.heat.numbers.get("target_temperature")
        if cand is not None and math.isfinite(cand) and cand > 0.0:
            t_target_k = float(cand)
    if t_target_k is None:
        try:
            t_target_k = float(target_from_spec(spec))
        except NotModelledError:
            t_target_k = _DEFAULT_TARGET_K
            notes.append("Target firing temperature unspecified; evaluated at cone 10 (1285 °C).")

    t_ambient_k = _DEFAULT_AMBIENT_K
    if report is not None and report.heat is not None:
        amb = report.heat.numbers.get("ambient_temperature")
        if amb is not None and math.isfinite(amb) and amb > 0.0:
            t_ambient_k = float(amb)

    avail_frac = _late_available_heat(spec, t_target_k, t_ambient_k, notes)
    late_burner_kw: float | None = None
    late_electric_share: float | None = None
    if burner_kw is not None:
        late_burner_kw = burner_kw * avail_frac
        if electric_kw is not None and (electric_kw + late_burner_kw) > 0.0:
            late_electric_share = electric_kw / (electric_kw + late_burner_kw)

    notes.append(
        f"Advisory handover at {handover_temp_c:.0f} °C (Finkelnburg secondary reference ~900 °C): "
        f"switch elements off before heavy reduction; {alloy_obj.name} is rated to "
        f"{endo_limit_c:.0f} °C element temperature in endothermic gas (CO/H2)."
    )
    if handover_temp_c >= endo_limit_c:
        notes.append(
            f"Handover temperature {handover_temp_c:.0f} °C meets or exceeds {alloy_obj.name} "
            f"endothermic gas limit ({endo_limit_c:.0f} °C), and wire temperature exceeds kiln "
            "temperature."
        )

    fuel_kinds_set: set[str] = {f.fuel_kind for f in spec.fuels if f.fuel_kind is not None}
    if spec.burners and not spec.fuels:
        fuel_kinds_set.add("gas")
    if spec.fireboxes and not spec.fuels:
        fuel_kinds_set.add("solid")
    fuel_kinds = tuple(sorted(fuel_kinds_set))

    return HybridFiringAnalysis(
        id=spec.id,
        name=spec.name,
        alloy_id=alloy_id,
        alloy_name=alloy_obj.name,
        endothermic_limit_c=endo_limit_c,
        handover_temp_c=float(handover_temp_c),
        electric_kw=electric_kw,
        burner_btu_hr=burner_btu_hr,
        burner_kw=burner_kw,
        total_peak_input_kw=total_peak_kw,
        electric_peak_share=electric_peak_share,
        late_available_heat_fraction=avail_frac,
        late_burner_delivered_kw=late_burner_kw,
        late_electric_share=late_electric_share,
        target_temp_c=t_target_k - 273.15,
        fuel_kinds=fuel_kinds,
        missing=tuple(missing),
        notes=tuple(notes),
    )


__all__ = [
    "DoorHeaderAnalysis",
    "DoorHeaderItem",
    "HybridFiringAnalysis",
    "door_headers_from_spec",
    "hybrid_from_spec",
]
