"""ADR 0013 evaluable check sheets for v2 kiln reports, foundations, arches, and hybrids.

Builds ``kilndesigner.sheet.Sheet`` checks (inputs, formulas, requirements, and levers),
verifies every formula with ``kilndesigner.sheet.evaluate``, and serializes evaluated
``Check`` payloads to JSON-friendly dictionaries via ``check_sheets_from_report``.
"""

from __future__ import annotations

import contextlib
import math
from typing import Any

from kilndesigner.ingredients import ingredients
from kilndesigner.library import Material, materials
from kilndesigner.sheet import Check, Sheet, evaluate, parse
from kilndesigner.thermal.surface import StillAirSurface
from kilndesigner.thermal.wall import Slab, solve_wall
from kilndesigner.units import Q_, si
from kilndesigner.v2.bom import bom_from_spec
from kilndesigner.v2.castables import (
    CastableError,
    CastableModel,
    CastableRecipe,
    burnout_exotherm_sheet,
    model_castable_mix,
    service_limit_sheet,
    studio_recipes,
)
from kilndesigner.v2.foundation import FoundationAnalysis, foundation_from_spec
from kilndesigner.v2.geometry import GeometryPreview, geometry_preview_from_spec
from kilndesigner.v2.heat.from_spec import (
    HeatNotModelledError,
    ambient_from_spec,
    layer_from_spec,
    target_from_spec,
)
from kilndesigner.v2.openings_hybrid import (
    DoorHeaderAnalysis,
    HybridFiringAnalysis,
    hybrid_from_spec,
)
from kilndesigner.v2.report import V2Report, design_spec
from kilndesigner.v2.spec import KilnSpec, LayerSpec, LiningSpec

_SERVICE_TEMP_MARGIN_K = 50.0
_ARCH_MIN_RISE_SPAN = 0.08
_ARCH_MAX_RISE_SPAN = 0.55

_HOT_FACE_ROLES = frozenset({"hot-face", "hot_face", "lining", "ring"})
_BACKUP_ROLES = frozenset({"backup", "insulation", "overcoat", "casing", "load"})
_ARCH_FORMS = frozenset({"arch", "dome", "vault"})


def _hot_face_layers(
    linings: tuple[LiningSpec, ...], *, roof: bool = False
) -> list[tuple[str, LayerSpec]]:
    if roof:
        tagged = [
            (lin.name or "roof", la)
            for lin in linings
            for la in lin.layers
            if la.role in _HOT_FACE_ROLES
        ]
        if tagged:
            return tagged
        for lin in linings:
            if lin.layers:
                first = lin.layers[0]
                if first.role not in _BACKUP_ROLES:
                    return [(lin.name or "roof", first)]
                return []
        return []

    out: list[tuple[str, LayerSpec]] = []
    for lin in linings:
        if not lin.layers:
            continue
        tagged = [(lin.name, la) for la in lin.layers if la.role in _HOT_FACE_ROLES]
        if tagged:
            out.extend(tagged)
        elif lin.layers[0].role not in _BACKUP_ROLES:
            out.append((lin.name, lin.layers[0]))
    return out


def _collect_hot_face_materials(
    spec: KilnSpec,
    mats: dict[str, Material],
) -> dict[str, tuple[Material, list[str]]]:
    found: dict[str, tuple[Material, list[str]]] = {}

    def record(loc: str, layer: LayerSpec) -> None:
        mat_id: str | None = None
        if layer.library is not None and layer.library in mats:
            mat_id = layer.library
        elif layer.material in mats:
            mat_id = layer.material
        if mat_id is None:
            return
        entry = found.setdefault(mat_id, (mats[mat_id], []))
        if loc not in entry[1]:
            entry[1].append(loc)

    for ch in spec.chambers:
        for lin_name, layer in _hot_face_layers(ch.walls, roof=False):
            record(f"{ch.name}.walls.{lin_name}", layer)
        if ch.floor_lining is not None:
            for _, layer in _hot_face_layers((ch.floor_lining,), roof=False):
                record(f"{ch.name}.floor", layer)

    for rf in spec.roofs:
        for _, layer in _hot_face_layers(rf.linings, roof=True):
            record(rf.name, layer)

    return found


def _parse_kelvin_input(raw: str | None) -> float | None:
    if not raw:
        return None
    head = raw.strip().split()[0]
    try:
        val = float(head)
    except ValueError:
        return None
    return val if math.isfinite(val) and val > 0.0 else None


def _resolve_hot_face_peak_k(report: V2Report) -> tuple[float | None, bool, str]:
    if report.heat is None:
        return None, False, ""

    # 1. Prefer transient hot-face temperature from wall profiles if firing ran.
    wall_hot_ks = [
        t_k
        for step in report.heat.steps
        if "t_hot" in step.inputs and (t_k := _parse_kelvin_input(step.inputs.get("t_hot")))
    ]
    if wall_hot_ks:
        return max(wall_hot_ks), True, "v2 transient firing wall hot-face peak"

    # 2. Next prefer peak_setting_temperature from transient firing.
    peak_set = report.heat.numbers.get("peak_setting_temperature")
    if peak_set is not None and math.isfinite(peak_set) and peak_set > 0.0:
        return float(peak_set), True, "v2 transient firing peak setting temperature"

    # 3. Fallback to firing target temperature (not yet verified by transient firing).
    target_k = report.heat.numbers.get("target_temperature")
    if target_k is not None and math.isfinite(target_k) and target_k > 0.0:
        return float(target_k), False, "firing target temperature (transient hot-face unsimulated)"

    return None, False, ""


def _hot_face_sheets(spec: KilnSpec, report: V2Report) -> list[Check]:
    peak_k, is_simulated, peak_source = _resolve_hot_face_peak_k(report)
    if peak_k is None:
        return []

    mats = materials()
    hot_mats = _collect_hot_face_materials(spec, mats)
    candidates: list[tuple[float, str, Material, list[str]]] = []
    for mat_id, (mat_obj, locations) in hot_mats.items():
        max_q = mat_obj.max_service_temperature
        if max_q is None:
            continue
        max_k = float(si(max_q, "K"))
        candidates.append((max_k, mat_id, mat_obj, locations))
    candidates.sort(key=lambda item: (item[0], item[1]))

    peak_c = peak_k - 273.15
    checks: list[Check] = []
    for idx, (max_k, mat_id, mat_obj, locations) in enumerate(candidates):
        max_c = max_k - 273.15
        sheet_id = "hot-face-material" if idx == 0 else f"hot-face-material.{mat_id}"
        s = Sheet(
            sheet_id,
            f"Hot-face service limit ({mat_obj.name})",
            reference=mat_obj.source,
        )
        s.fact("material", f"{mat_obj.name} ({mat_id}) on {', '.join(locations)}")
        s.given("T_peak", "peak hot-face temperature", Q_(peak_c, "degC"), source=peak_source)
        s.given(
            "dT_margin",
            "advisory margin below service limit",
            Q_(_SERVICE_TEMP_MARGIN_K, "K"),
            source="kilndesigner.v2.checks (_SERVICE_TEMP_MARGIN_K)",
        )
        s.given(
            "T_max",
            "library max service temperature",
            Q_(max_c, "degC"),
            source=mat_obj.source,
        )
        s.let("T_warn", "advisory warning threshold", "T_max - dT_margin", "degC")
        s.let("margin_K", "margin below max service temperature", "T_max - T_peak", "K")
        s.require("T_peak", "<=", "T_warn", level="warning")
        s.require("T_peak", "<=", "T_max", level="error" if is_simulated else "warning")
        s.lever(
            "T_peak",
            Q_(20.0, "degC"),
            Q_(max(max_c + 200.0, peak_c + 100.0), "degC"),
        )
        checks.append(s.check())
    return checks


def _arch_proportion_sheets(geom: GeometryPreview) -> list[Check]:
    checks: list[Check] = []
    arched = [
        rf
        for rf in geom.roofs
        if rf.form in _ARCH_FORMS
        and rf.span_m is not None
        and rf.span_m > 0.0
        and rf.rise_m is not None
    ]
    for idx, rf in enumerate(arched):
        assert rf.span_m is not None
        assert rf.rise_m is not None
        sheet_id = "arch-proportion" if idx == 0 else f"arch-proportion.{rf.name}"
        s = Sheet(
            sheet_id,
            f"Arch rise-to-span proportion ({rf.name})",
            reference="Olsen, The Kiln Book, p. 51",
        )
        s.fact("roof", f"{rf.name} ({rf.form})")
        s.given("h", "arch rise", Q_(rf.rise_m, "m"), source="geometry_preview_from_spec")
        s.given("S", "arch span", Q_(rf.span_m, "m"), source="geometry_preview_from_spec")
        s.let("r", "rise-to-span ratio", "h / S")
        s.given(
            "r_min",
            "minimum rise-to-span ratio (flat thrust limit)",
            _ARCH_MIN_RISE_SPAN,
            source="Olsen, The Kiln Book, p. 51",
        )
        s.given(
            "r_max",
            "maximum rise-to-span ratio (steep haunch slip)",
            _ARCH_MAX_RISE_SPAN,
            source="Olsen, The Kiln Book, p. 51",
        )
        s.require("r", ">=", "r_min", level="warning")
        s.require("r", "<=", "r_max", level="warning")
        s.lever("h", Q_(0.02 * rf.span_m, "m"), Q_(0.80 * rf.span_m, "m"))
        checks.append(s.check())
    return checks


def _foundation_slab_sheet(foundation: FoundationAnalysis) -> Check | None:
    if not foundation.is_concrete_slab:
        return None
    if foundation.underside_temp_c is None and foundation.bearing_pressure_kpa is None:
        return None

    s = Sheet(
        "foundation-slab",
        "Concrete slab foundation thermal & bearing check",
        reference="BS EN 1992-1-2:2004 §3.3.2; 2025 IRC Table R402.2; AISC 360-16 §J8",
    )
    s.fact("floor_below", foundation.floor_below or "concrete slab")

    if foundation.underside_temp_c is not None:
        s.given(
            "T_slab",
            "concrete slab interface temperature",
            Q_(foundation.underside_temp_c, "degC"),
            source="foundation_from_spec",
        )
        s.given(
            "T_caution",
            "EN 1992-1-2 moisture evaporation peak onset",
            Q_(100.0, "degC"),
            source="BS EN 1992-1-2:2004 §3.3.2",
        )
        s.given(
            "T_high",
            "EN 1992-1-2 moisture evaporation peak upper bound",
            Q_(200.0, "degC"),
            source="BS EN 1992-1-2:2004 §3.3.2",
        )
        s.let("margin_caution", "margin below 100 °C spalling onset", "T_caution - T_slab", "K")
        s.require("T_slab", "<=", "T_caution", level="warning")
        s.require("T_slab", "<=", "T_high", level="error")
        s.lever("T_slab", Q_(20.0, "degC"), Q_(400.0, "degC"))

    if foundation.bearing_pressure_kpa is not None:
        s.given(
            "q_bear",
            "estimated masonry bearing pressure",
            Q_(foundation.bearing_pressure_kpa, "kPa"),
            source="foundation_from_spec",
        )
        s.given(
            "fc_slab",
            "IRC R402.2 severe-weathering concrete strength",
            Q_(3500.0, "psi"),
            source="2025 IRC Table R402.2",
        )
        s.let(
            "q_allow",
            "AISC 360-16 §J8 allowable bearing (0.85·f'c / 2.31)",
            "0.85 * fc_slab / 2.31",
            "kPa",
            source="AISC 360-16 §J8 (ASD Ωc = 2.31)",
        )
        s.require("q_bear", "<=", "q_allow", level="error")
        if foundation.underside_temp_c is None:
            s.lever("q_bear", Q_(1.0, "kPa"), Q_(15_000.0, "kPa"))

    return s.check()


def _hybrid_elements_sheet(hybrid: HybridFiringAnalysis | None) -> Check | None:
    if hybrid is None:
        return None
    s = Sheet(
        "hybrid-elements",
        f"Hybrid element atmosphere handover ({hybrid.alloy_name})",
        reference="docs/research/hybrid-firing.md §1.2; Kanthal Handbook [S9]",
    )
    s.fact("alloy", f"{hybrid.alloy_name} ({hybrid.alloy_id})")
    s.given(
        "T_handover",
        "element switch-off / handover temperature",
        Q_(hybrid.handover_temp_c, "degC"),
        source="Finkelnburg 2022 (~900 °C) / user setting",
    )
    s.given(
        "dT_wire",
        "advisory margin below endothermic gas limit",
        Q_(50.0, "K"),
        source="docs/research/hybrid-firing.md §1.2",
    )
    s.given(
        "T_endo",
        "Kanthal max temperature in endothermic gas",
        Q_(hybrid.endothermic_limit_c, "degC"),
        source="Kanthal Handbook Table (1050 °C A-1/APM)",
    )
    s.let("T_endo_warn", "advisory handover warning threshold", "T_endo - dT_wire", "degC")
    s.let("margin_endo", "margin below endothermic gas limit", "T_endo - T_handover", "K")
    s.require("T_handover", "<=", "T_endo_warn", level="warning")
    s.require("T_handover", "<=", "T_endo", level="error")
    s.lever("T_handover", Q_(500.0, "degC"), Q_(1300.0, "degC"))
    return s.check()


_BURNOUT_SPAN_K = 310.0


def _resolve_castable_models(spec: KilnSpec) -> dict[str, CastableModel]:
    out: dict[str, CastableModel] = {}
    for mix_spec in spec.mixes:
        with contextlib.suppress(CastableError):
            out[mix_spec.id] = model_castable_mix(CastableRecipe.from_spec(mix_spec))
    presets = studio_recipes()
    for ch in spec.chambers:
        for lin in (*ch.walls, *(() if ch.floor_lining is None else (ch.floor_lining,))):
            for ly in lin.layers:
                if ly.mix is not None and ly.mix not in out and ly.mix in presets:
                    out[ly.mix] = model_castable_mix(presets[ly.mix])
    for rf in spec.roofs:
        for lin in rf.linings:
            for ly in lin.layers:
                if ly.mix is not None and ly.mix not in out and ly.mix in presets:
                    out[ly.mix] = model_castable_mix(presets[ly.mix])
    return out


def _castable_interface_profile(
    lining: LiningSpec,
    spec: KilnSpec,
    t_inside_k: float,
    t_ambient_k: float,
) -> tuple[tuple[float, ...], float | None]:
    try:
        slabs = [
            Slab(f"l{idx}", ly.thickness, ly.conductivity)
            for idx, ly in enumerate(layer_from_spec(la, spec=spec) for la in lining.layers)
        ]
        surf = StillAirSurface("vertical", 1.0, 0.90)
        res_top = solve_wall(slabs, t_inside_k, t_ambient_k, surf)
        flux_400 = (
            solve_wall(slabs, 673.15, t_ambient_k, surf).heat_flow if t_ambient_k < 673.15 else None
        )
        return res_top.temperatures, flux_400
    except HeatNotModelledError, ValueError:
        n = max(1, len(lining.layers))
        step = (t_inside_k - t_ambient_k) / n
        return tuple(t_inside_k - i * step for i in range(n + 1)), None


def _castable_sheets(spec: KilnSpec, report: V2Report, geom: GeometryPreview) -> list[Check]:
    mix_models = _resolve_castable_models(spec)
    if not mix_models:
        return []

    target_k = _resolve_hot_face_peak_k(report)[0]
    if target_k is None or not math.isfinite(target_k):
        with contextlib.suppress(HeatNotModelledError):
            target_k = target_from_spec(spec)
    if target_k is None or not math.isfinite(target_k):
        target_k = 1273.15

    t_ambient_k = ambient_from_spec(spec)
    bom = bom_from_spec(spec, preview=geom)
    vol_by_mix: dict[str, float] = {}
    total_lining_area_m2 = max(1.0, sum(it.area_m2 for it in bom.items))
    for c_item in bom.castables:
        if c_item.mix_name is not None:
            vol_by_mix[c_item.mix_name] = vol_by_mix.get(c_item.mix_name, 0.0) + c_item.volume_m3

    linings: list[LiningSpec] = []
    for ch in spec.chambers:
        linings.extend(ch.walls)
        if ch.floor_lining is not None:
            linings.append(ch.floor_lining)
    for rf in spec.roofs:
        linings.extend(rf.linings)

    max_hot_by_mix: dict[str, float] = {}
    loss_400_by_mix: dict[str, float] = {}
    for lining in linings:
        if not any(la.mix in mix_models for la in lining.layers):
            continue
        temps, flux_400 = _castable_interface_profile(lining, spec, target_k, t_ambient_k)
        loss_w = (flux_400 * total_lining_area_m2) if flux_400 is not None else 2500.0
        for idx, la in enumerate(lining.layers):
            if la.mix is None or la.mix not in mix_models:
                continue
            t_hot = temps[min(idx, len(temps) - 1)]
            if la.mix not in max_hot_by_mix or t_hot > max_hot_by_mix[la.mix]:
                max_hot_by_mix[la.mix] = t_hot
            if la.mix not in loss_400_by_mix:
                loss_400_by_mix[la.mix] = loss_w

    catalog = ingredients()
    checks: list[Check] = []
    seen_ids: set[str] = set()
    for mix_id, max_t_hot in max_hot_by_mix.items():
        model = mix_models[mix_id]
        if model.max_service_temperature_k is not None and model.limiting_ingredient_id is not None:
            lim_ing = catalog[model.limiting_ingredient_id]
            chk = service_limit_sheet(
                mix_id=mix_id,
                ingredient_id=lim_ing.id,
                exposure_temp_k=max_t_hot,
                limit_temp_k=model.max_service_temperature_k,
                source=lim_ing.source,
            )
            if chk.id not in seen_ids:
                seen_ids.add(chk.id)
                checks.append(chk)

        cast_vol = vol_by_mix.get(mix_id, 0.0)
        if cast_vol > 0.0 and model.organic_burnout_kg_per_m3 > 1.0 and max_t_hot > 573.15:
            org_kg = model.organic_burnout_kg_per_m3 * cast_vol
            eff_hhv_mj = model.organic_heat_mj_per_m3 / model.organic_burnout_kg_per_m3
            has_secar = any(p.ingredient == "secar-71" for p in model.recipe.parts if p.mass_kg > 0)
            clay_share = model.role_mass_shares.get("clay", 0.0)
            dense_low_perm = (has_secar and model.total_skeletal_porosity < 0.45) or (
                clay_share >= 0.40 and model.total_skeletal_porosity < 0.40
            )
            ramp_k_h = (30.0 * 5.0 / 9.0) if dense_low_perm else (50.0 * 5.0 / 9.0)
            burn_window_h = _BURNOUT_SPAN_K / ramp_k_h
            chk_burn = burnout_exotherm_sheet(
                mix_id=mix_id,
                organic_mass_kg=org_kg,
                wall_loss_at_burnout_w=loss_400_by_mix.get(mix_id, 2500.0),
                burnout_window_hours=burn_window_h,
                hhv_mj_per_kg=eff_hhv_mj,
            )
            if chk_burn.id not in seen_ids:
                seen_ids.add(chk_burn.id)
                checks.append(chk_burn)

    return checks


def _verify_sheet_consistency(check: Check) -> None:
    env: dict[str, float] = {}
    for cell in check.cells:
        if cell.expr is not None:
            got = evaluate(parse(cell.expr), env)
            assert cell.value is not None
            assert math.isclose(got, cell.value, rel_tol=1e-9, abs_tol=1e-12)
            env[cell.symbol] = got
        elif cell.value is not None:
            env[cell.symbol] = cell.value


def check_sheets_from_report(
    spec: KilnSpec,
    report: V2Report | None = None,
    *,
    preview: GeometryPreview | None = None,
    foundation: FoundationAnalysis | None = None,
    door_headers: DoorHeaderAnalysis | None = None,
    hybrid: HybridFiringAnalysis | None = None,
) -> list[dict[str, Any]]:
    """Build and serialize ADR 0013 evaluable check sheets for a ``KilnSpec`` and ``V2Report``."""
    _ = door_headers  # reserved for future door-header sheets without breaking signature
    rep = report if report is not None else design_spec(spec)
    geom = preview if preview is not None else geometry_preview_from_spec(spec)
    found = (
        foundation
        if foundation is not None
        else foundation_from_spec(spec, preview=geom, report=rep)
    )
    hyb = hybrid if hybrid is not None else hybrid_from_spec(spec, report=rep)

    checks: list[Check] = []
    checks.extend(_hot_face_sheets(spec, rep))
    checks.extend(_arch_proportion_sheets(geom))

    slab_check = _foundation_slab_sheet(found)
    if slab_check is not None:
        checks.append(slab_check)

    hybrid_check = _hybrid_elements_sheet(hyb)
    if hybrid_check is not None:
        checks.append(hybrid_check)

    checks.extend(_castable_sheets(spec, rep, geom))

    for chk in checks:
        _verify_sheet_consistency(chk)

    return [chk.model_dump(mode="json") for chk in checks]


__all__ = ["check_sheets_from_report"]
