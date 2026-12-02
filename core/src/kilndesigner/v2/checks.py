"""Principled engineering checks over ``KilnSpec`` and verified ``V2Report`` (ADR 0017 Decision 3).

Inspects statics stand/fail outcomes, published material service temperature limits,
arch/dome rise-to-span proportions (Olsen p. 51), thermal firing completion, and
missing input coverage without altering solver physics or raising on incomplete kilns.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from kilndesigner.library import Material, materials
from kilndesigner.units import si
from kilndesigner.v2.geometry import GeometryPreview, geometry_preview_from_spec
from kilndesigner.v2.report import V2Report
from kilndesigner.v2.spec import KilnSpec, LayerSpec, LiningSpec

_SERVICE_TEMP_MARGIN_K = 50.0
_ARCH_MIN_RISE_SPAN = 0.08
_ARCH_MAX_RISE_SPAN = 0.55

_HOT_FACE_ROLES = frozenset({"hot-face", "hot_face", "lining", "ring"})
_BACKUP_ROLES = frozenset({"backup", "insulation", "overcoat", "casing", "load"})
_ARCH_FORMS = frozenset({"arch", "dome", "vault"})


@dataclass(frozen=True)
class V2CheckFinding:
    """One grounded engineering check finding for a v2 kiln report."""

    code: str
    severity: Literal["error", "warning", "info"]
    category: Literal["statics", "thermal", "materials", "geometry", "completeness"]
    title: str
    detail: str
    metric: str | None = None
    reference: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this check finding to a JSON-compatible dictionary."""
        return {
            "code": self.code,
            "severity": self.severity,
            "category": self.category,
            "title": self.title,
            "detail": self.detail,
            "metric": self.metric,
            "reference": self.reference,
        }


def _hot_face_layers(
    linings: Sequence[LiningSpec], *, roof: bool = False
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


def _resolve_library_material(
    layer: LayerSpec,
    mats: Mapping[str, Material],
) -> tuple[str, Material] | None:
    if layer.library is not None and layer.library in mats:
        return layer.library, mats[layer.library]
    if layer.material in mats:
        return layer.material, mats[layer.material]
    return None


def _collect_hot_face_materials(
    spec: KilnSpec,
    mats: Mapping[str, Material],
) -> dict[str, tuple[Material, list[str]]]:
    found: dict[str, tuple[Material, list[str]]] = {}

    def record(loc: str, layer: LayerSpec) -> None:
        resolved = _resolve_library_material(layer, mats)
        if resolved is None:
            return
        mat_id, mat_obj = resolved
        entry = found.setdefault(mat_id, (mat_obj, []))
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


def checks_from_report(
    spec: KilnSpec,
    report: V2Report,
    *,
    preview: GeometryPreview | None = None,
) -> tuple[V2CheckFinding, ...]:
    """Run grounded engineering checks over a ``KilnSpec`` and its ``V2Report``."""
    findings: list[V2CheckFinding] = []

    # 1. Statics stand / unmodelled checks.
    if report.statics is not None and any(v is False for v in report.statics.stands.values()):
        failed = [state for state, ok in report.statics.stands.items() if ok is False]
        findings.append(
            V2CheckFinding(
                code="STATICS_FAIL",
                severity="error",
                category="statics",
                title="Structural statics check failed",
                detail=(
                    f"{report.statics.kind} failed limit equilibrium in state(s): "
                    f"{', '.join(failed)}."
                ),
                metric=f"failed={','.join(failed)}",
                reference="kilndesigner.v2.statics (ADR 0017)",
            )
        )
    elif report.statics is None or report.statics.all_stand is None:
        reason = "statics could not be modelled from current inputs"
        if report.statics is not None and report.statics.missing:
            reason = report.statics.missing[0].reason
        findings.append(
            V2CheckFinding(
                code="STATICS_UNMODELLED",
                severity="info",
                category="statics",
                title="Statics unmodelled or incomplete",
                detail=f"Structural statics could not be verified ({reason}).",
                reference="kilndesigner.v2.statics (ADR 0017)",
            )
        )

    # 2. Material max service temperature vs target firing temperature.
    target_k = report.heat.numbers.get("target_temperature") if report.heat is not None else None
    if target_k is not None and math.isfinite(target_k):
        mats = materials()
        hot_mats = _collect_hot_face_materials(spec, mats)
        for mat_id, (mat_obj, locations) in hot_mats.items():
            max_q = mat_obj.max_service_temperature
            if max_q is None:
                continue
            max_k = float(si(max_q, "K"))
            target_c = target_k - 273.15
            max_c = max_k - 273.15
            loc_text = ", ".join(locations)
            if target_k > max_k:
                findings.append(
                    V2CheckFinding(
                        code="SERVICE_TEMP_EXCEEDED",
                        severity="error",
                        category="materials",
                        title=f"Service limit exceeded for {mat_id}",
                        detail=(
                            f"Target firing temperature {target_k:.1f} K ({target_c:.0f} °C) "
                            f"exceeds {mat_obj.name} max service limit {max_k:.1f} K "
                            f"({max_c:.0f} °C) on {loc_text}."
                        ),
                        metric=f"{target_k:.1f} K > {max_k:.1f} K",
                        reference=mat_obj.source,
                    )
                )
            elif target_k > max_k - _SERVICE_TEMP_MARGIN_K:
                margin_k = max_k - target_k
                findings.append(
                    V2CheckFinding(
                        code="SERVICE_TEMP_MARGIN",
                        severity="warning",
                        category="materials",
                        title=f"Narrow service temperature margin for {mat_id}",
                        detail=(
                            f"Target temperature {target_k:.1f} K ({target_c:.0f} °C) is within "
                            f"{margin_k:.1f} K of {mat_obj.name} limit {max_k:.1f} K "
                            f"({max_c:.0f} °C) on {loc_text}."
                        ),
                        metric=f"margin={margin_k:.1f} K (< 50 K)",
                        reference=mat_obj.source,
                    )
                )

    # 3. Arch / dome geometry proportions (Olsen p. 51).
    geom = preview if preview is not None else geometry_preview_from_spec(spec)
    for rf in geom.roofs:
        if rf.form not in _ARCH_FORMS or rf.span_m is None or rf.span_m <= 0.0 or rf.rise_m is None:
            continue
        ratio = rf.rise_m / rf.span_m
        if ratio < _ARCH_MIN_RISE_SPAN:
            findings.append(
                V2CheckFinding(
                    code="ARCH_FLAT_THRUST",
                    severity="warning",
                    category="geometry",
                    title=f"Low rise-to-span ratio on roof {rf.name!r}",
                    detail=(
                        f"Roof {rf.name!r} ({rf.form}) rise/span = {ratio:.3f} "
                        f"({rf.rise_m:.3f} m / {rf.span_m:.3f} m) is below 0.08, increasing "
                        "horizontal springing thrust on side restraints."
                    ),
                    metric=f"rise/span={ratio:.3f} (< 0.08)",
                    reference="Olsen, The Kiln Book, p. 51",
                )
            )
        elif ratio > _ARCH_MAX_RISE_SPAN:
            findings.append(
                V2CheckFinding(
                    code="ARCH_STEEP",
                    severity="warning",
                    category="geometry",
                    title=f"Steep rise-to-span ratio on roof {rf.name!r}",
                    detail=(
                        f"Roof {rf.name!r} ({rf.form}) rise/span = {ratio:.3f} "
                        f"({rf.rise_m:.3f} m / {rf.span_m:.3f} m) exceeds 0.55, increasing "
                        "steep-haunch brick/mortar slip risk during laying."
                    ),
                    metric=f"rise/span={ratio:.3f} (> 0.55)",
                    reference="Olsen, The Kiln Book, p. 51",
                )
            )

    # 4. Heat / firing completeness.
    if report.heat is None:
        findings.append(
            V2CheckFinding(
                code="HEAT_UNMODELLED",
                severity="info",
                category="thermal",
                title="Thermal model unmodelled",
                detail="No heat report could be computed from the available specification.",
                reference="kilndesigner.v2.heat (ADR 0017)",
            )
        )
    elif report.heat.completed is False:
        findings.append(
            V2CheckFinding(
                code="HEAT_INCOMPLETE",
                severity="warning",
                category="thermal",
                title="Transient firing did not complete",
                detail=report.heat.message
                or "Transient thermal simulation stopped before completion.",
                metric="completed=False",
                reference="kilndesigner.v2.heat.firing (ADR 0017)",
            )
        )

    # 5. Spec completeness summary.
    if report.missing:
        count = len(report.missing)
        sample = ", ".join(m.path for m in report.missing[:5])
        suffix = f" (+{count - 5} more)" if count > 5 else ""
        findings.append(
            V2CheckFinding(
                code="MISSING_INPUTS",
                severity="info",
                category="completeness",
                title=f"{count} missing or open design input(s)",
                detail=f"Unresolved design paths: {sample}{suffix}.",
                metric=f"missing={count}",
                reference="ADR 0018 missing-data ledger",
            )
        )

    return tuple(findings)


__all__ = ["V2CheckFinding", "checks_from_report"]
