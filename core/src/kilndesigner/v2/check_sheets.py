"""ADR 0013 evaluable check sheets for v2 kiln reports, foundations, arches, and hybrids.

Builds ``kilndesigner.sheet.Sheet`` checks (inputs, formulas, requirements, and levers),
verifies every formula with ``kilndesigner.sheet.evaluate``, and serializes evaluated
``Check`` payloads to JSON-friendly dictionaries via ``check_sheets_from_report``.
"""

from __future__ import annotations

import math
from typing import Any

from kilndesigner.library import Material, materials
from kilndesigner.sheet import Check, Sheet, evaluate, parse
from kilndesigner.units import Quantity, si
from kilndesigner.v2.foundation import FoundationAnalysis, foundation_from_spec
from kilndesigner.v2.geometry import GeometryPreview, geometry_preview_from_spec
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
        s.given("T_peak", "peak hot-face temperature", Quantity(peak_c, "degC"), source=peak_source)
        s.given(
            "dT_margin",
            "advisory margin below service limit",
            Quantity(_SERVICE_TEMP_MARGIN_K, "K"),
            source="kilndesigner.v2.checks (_SERVICE_TEMP_MARGIN_K)",
        )
        s.given(
            "T_max",
            "library max service temperature",
            Quantity(max_c, "degC"),
            source=mat_obj.source,
        )
        s.let("T_warn", "advisory warning threshold", "T_max - dT_margin", "degC")
        s.let("margin_K", "margin below max service temperature", "T_max - T_peak", "K")
        s.require("T_peak", "<=", "T_warn", level="warning")
        s.require("T_peak", "<=", "T_max", level="error" if is_simulated else "warning")
        s.lever(
            "T_peak",
            Quantity(20.0, "degC"),
            Quantity(max(max_c + 200.0, peak_c + 100.0), "degC"),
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
        s.given("h", "arch rise", Quantity(rf.rise_m, "m"), source="geometry_preview_from_spec")
        s.given("S", "arch span", Quantity(rf.span_m, "m"), source="geometry_preview_from_spec")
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
        s.lever("h", Quantity(0.02 * rf.span_m, "m"), Quantity(0.80 * rf.span_m, "m"))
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
            Quantity(foundation.underside_temp_c, "degC"),
            source="foundation_from_spec",
        )
        s.given(
            "T_caution",
            "EN 1992-1-2 moisture evaporation peak onset",
            Quantity(100.0, "degC"),
            source="BS EN 1992-1-2:2004 §3.3.2",
        )
        s.given(
            "T_high",
            "EN 1992-1-2 moisture evaporation peak upper bound",
            Quantity(200.0, "degC"),
            source="BS EN 1992-1-2:2004 §3.3.2",
        )
        s.let("margin_caution", "margin below 100 °C spalling onset", "T_caution - T_slab", "K")
        s.require("T_slab", "<=", "T_caution", level="warning")
        s.require("T_slab", "<=", "T_high", level="error")
        s.lever("T_slab", Quantity(20.0, "degC"), Quantity(400.0, "degC"))

    if foundation.bearing_pressure_kpa is not None:
        s.given(
            "q_bear",
            "estimated masonry bearing pressure",
            Quantity(foundation.bearing_pressure_kpa, "kPa"),
            source="foundation_from_spec",
        )
        s.given(
            "fc_slab",
            "IRC R402.2 severe-weathering concrete strength",
            Quantity(3500.0, "psi"),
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
            s.lever("q_bear", Quantity(1.0, "kPa"), Quantity(15_000.0, "kPa"))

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
        Quantity(hybrid.handover_temp_c, "degC"),
        source="Finkelnburg 2022 (~900 °C) / user setting",
    )
    s.given(
        "dT_wire",
        "advisory margin below endothermic gas limit",
        Quantity(50.0, "K"),
        source="docs/research/hybrid-firing.md §1.2",
    )
    s.given(
        "T_endo",
        "Kanthal max temperature in endothermic gas",
        Quantity(hybrid.endothermic_limit_c, "degC"),
        source="Kanthal Handbook Table (1050 °C A-1/APM)",
    )
    s.let("T_endo_warn", "advisory handover warning threshold", "T_endo - dT_wire", "degC")
    s.let("margin_endo", "margin below endothermic gas limit", "T_endo - T_handover", "K")
    s.require("T_handover", "<=", "T_endo_warn", level="warning")
    s.require("T_handover", "<=", "T_endo", level="error")
    s.lever("T_handover", Quantity(500.0, "degC"), Quantity(1300.0, "degC"))
    return s.check()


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

    for chk in checks:
        _verify_sheet_consistency(chk)

    return [chk.model_dump(mode="json") for chk in checks]


__all__ = ["check_sheets_from_report"]
