"""Exact OpenCascade ``schema: 3`` CAD BOM overlay bridge for analytical ``V2Bom`` reports.

Extracts part-level masonry breakdowns, steel fabrication cut lists, door hardware checks,
and burner plumbing BOMs from ``kilndesigner.resolved`` without importing API, CLI, or Web
layers, and computes brick/volume deltas against a pure analytical ``V2Bom``.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from kilndesigner.resolved.surface import (
    MM,
    RESOLVED_TO_DESIGN2,
    bom_from_solid,
    resolved_bom,
    resolved_detail,
)

if TYPE_CHECKING:
    from pathlib import Path

    from kilndesigner.v2.bom import V2Bom

_NON_MASONRY_KINDS = frozenset(
    {
        "steel",
        "rail",
        "hardware",
        "band",
        "plumbing",
        "burner",
        "manifold",
        "blower",
        "damper",
        "grate",
    }
)
_GASKET_KINDS = frozenset({"gasket"})
_SPECIAL_BRICK_KINDS = frozenset(
    {
        "arch",
        "face-arch",
        "skewback",
        "port-block",
        "peep-brick",
        "cap",
        "plug",
        "pier",
        "extension",
        "chimney-base",
    }
)
_CASTABLE_MAT_KINDS = frozenset({"insulating_castable", "dense_castable"})
_YAML_BUILD_LOCK = threading.RLock()
_SPECIAL_SHAPE_TOKENS = (
    "arch",
    "wedge",
    "key",
    "skew",
    "feather",
    "lintel",
    "radial",
    "circle",
)


@dataclass(frozen=True)
class CadMasonrySummary:
    """Masonry part breakdown derived from an OpenCascade ``schema: 3`` solid."""

    whole_bricks: int
    cut_bricks: int
    special_bricks: int
    castable_parts: int
    gaskets: int
    total_masonry_parts: int
    counts_by_kind: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        """Serialize this masonry summary to a JSON-compatible dictionary."""
        return {
            "whole_bricks": self.whole_bricks,
            "cut_bricks": self.cut_bricks,
            "special_bricks": self.special_bricks,
            "castable_parts": self.castable_parts,
            "gaskets": self.gaskets,
            "total_masonry_parts": self.total_masonry_parts,
            "counts_by_kind": dict(self.counts_by_kind),
        }


@dataclass(frozen=True)
class CadSteelCutItem:
    """One grouped steel member entry from a resolved fabrication cut list."""

    role: str
    section: str
    count: int
    length_m: float
    mass_kg: float

    def to_dict(self) -> dict[str, Any]:
        """Serialize this steel cut-list item to a JSON-compatible dictionary."""
        return {
            "role": self.role,
            "section": self.section,
            "count": self.count,
            "length_m": self.length_m,
            "mass_kg": self.mass_kg,
        }


@dataclass(frozen=True)
class CadDoorHardwareItem:
    """One quantified door weight, closure, or clearance entry from ``door_check``."""

    label: str
    quantity: float
    unit: str
    note: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this door hardware item to a JSON-compatible dictionary."""
        return {
            "label": self.label,
            "quantity": self.quantity,
            "unit": self.unit,
            "note": self.note,
        }


@dataclass(frozen=True)
class CadPlumbingItem:
    """One component row from a resolved burner plumbing train BOM."""

    label: str
    quantity: float
    unit: str
    spec: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize this plumbing train item to a JSON-compatible dictionary."""
        return {
            "label": self.label,
            "quantity": self.quantity,
            "unit": self.unit,
            "spec": self.spec,
        }


@dataclass(frozen=True)
class AnalyticalVsCadDelta:
    """Comparison of analytical ``V2Bom`` estimates against exact OpenCascade CAD totals."""

    analytical_bricks: int
    cad_brick_parts: int
    brick_ratio: float | None
    analytical_volume_m3: float
    cad_volume_m3: float
    volume_ratio: float | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize this analytical-vs-CAD delta to a JSON-compatible dictionary."""
        return {
            "analytical_bricks": self.analytical_bricks,
            "cad_brick_parts": self.cad_brick_parts,
            "brick_ratio": self.brick_ratio,
            "analytical_volume_m3": self.analytical_volume_m3,
            "cad_volume_m3": self.cad_volume_m3,
            "volume_ratio": self.volume_ratio,
        }


@dataclass(frozen=True)
class ExactCadBomOverlay:
    """Exact CAD BOM overlay combining masonry, ironwork, door, plumbing, and delta data."""

    model_id: str | None
    kind: str
    part_count: int
    total_volume_m3: float
    masonry: CadMasonrySummary
    steel_cut_list: tuple[CadSteelCutItem, ...]
    door_hardware: tuple[CadDoorHardwareItem, ...]
    plumbing_train: tuple[CadPlumbingItem, ...]
    delta: AnalyticalVsCadDelta | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full CAD BOM overlay to a JSON-compatible dictionary."""
        return {
            "model_id": self.model_id,
            "kind": self.kind,
            "part_count": self.part_count,
            "total_volume_m3": self.total_volume_m3,
            "masonry": self.masonry.to_dict(),
            "steel_cut_list": [item.to_dict() for item in self.steel_cut_list],
            "door_hardware": [item.to_dict() for item in self.door_hardware],
            "plumbing_train": [item.to_dict() for item in self.plumbing_train],
            "delta": None if self.delta is None else self.delta.to_dict(),
        }


def find_resolved_model_id(spec_id: str) -> str | None:
    """Reverse-lookup a ``schema: 3`` resolved model ID for a ``design2`` spec ID.

    Prefers an exact ``model_id == spec_id`` entry when mapped; otherwise returns the
    first sorted resolved model ID referencing ``spec_id``.
    """
    if not spec_id:
        return None
    if RESOLVED_TO_DESIGN2.get(spec_id) == spec_id:
        return spec_id
    for rid in sorted(RESOLVED_TO_DESIGN2):
        if RESOLVED_TO_DESIGN2[rid] == spec_id:
            return rid
    return None


def _is_castable_material(material_name: str) -> bool:
    from kilndesigner import library

    try:
        return library.material(material_name).kind in _CASTABLE_MAT_KINDS
    except library.UnknownEntryError:
        return "castable" in material_name.lower()


def _opt_pos_float(raw: object) -> float | None:
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0.0:
        return float(raw)
    return None


def _extract_masonry(
    counts_by_kind: Mapping[str, int],
    bom_rows: Sequence[Mapping[str, Any]],
    report: Mapping[str, Any],
) -> CadMasonrySummary:
    counts = {str(k): int(v) for k, v in counts_by_kind.items()}
    gaskets = sum(v for k, v in counts.items() if k in _GASKET_KINDS)
    total_masonry_parts = sum(
        v for k, v in counts.items() if k not in _NON_MASONRY_KINDS and k not in _GASKET_KINDS
    )

    whole_bricks = 0
    cut_bricks = 0
    special_bricks = 0
    castable_parts = 0

    for row in bom_rows:
        row_kind = str(row.get("kind", ""))
        row_count = int(row.get("part_count", 0))
        if row_kind in _NON_MASONRY_KINDS or row_kind in _GASKET_KINDS:
            continue
        if _is_castable_material(str(row.get("material", ""))):
            castable_parts += row_count

    raw_bill = report.get("bill")
    if isinstance(raw_bill, Sequence) and not isinstance(raw_bill, (str, bytes)) and raw_bill:
        for entry in raw_bill:
            if not isinstance(entry, Mapping):
                continue
            whole = int(entry.get("whole", 0))
            pieces = int(entry.get("pieces", 0))
            shape = str(entry.get("shape", "")).lower()
            if any(tok in shape for tok in _SPECIAL_SHAPE_TOKENS):
                special_bricks += whole + pieces
            else:
                whole_bricks += whole
                cut_bricks += pieces
    else:
        for row in bom_rows:
            row_kind = str(row.get("kind", ""))
            row_count = int(row.get("part_count", 0))
            if row_kind in _NON_MASONRY_KINDS or row_kind in _GASKET_KINDS:
                continue
            if _is_castable_material(str(row.get("material", ""))):
                continue
            if row_kind in _SPECIAL_BRICK_KINDS:
                special_bricks += row_count
            else:
                whole_bricks += row_count

    return CadMasonrySummary(
        whole_bricks=whole_bricks,
        cut_bricks=cut_bricks,
        special_bricks=special_bricks,
        castable_parts=castable_parts,
        gaskets=gaskets,
        total_masonry_parts=total_masonry_parts,
        counts_by_kind=counts,
    )


def _extract_steel_cut_list(report: Mapping[str, Any]) -> tuple[CadSteelCutItem, ...]:
    raw_rows: object = None
    frame = report.get("frame")
    if isinstance(frame, Mapping) and isinstance(frame.get("cut_list"), list):
        raw_rows = frame["cut_list"]
    elif isinstance(report.get("frame_check"), Mapping) and isinstance(
        report["frame_check"].get("cut_list"), list
    ):
        raw_rows = report["frame_check"]["cut_list"]
    elif isinstance(report.get("cut_list"), list):
        raw_rows = report["cut_list"]

    if not isinstance(raw_rows, list):
        return ()

    items: list[CadSteelCutItem] = []
    for entry in raw_rows:
        if not isinstance(entry, Mapping):
            continue
        count = int(entry.get("count", 0))
        if "total_length_m" in entry:
            length_m = float(entry["total_length_m"])
        else:
            length_m = float(entry.get("cut_length_m", 0.0)) * count
        mass_kg = float(entry.get("total_weight_kg", entry.get("mass_kg", 0.0)))
        items.append(
            CadSteelCutItem(
                role=str(entry.get("role", "")),
                section=str(entry.get("section", "")),
                count=count,
                length_m=length_m,
                mass_kg=mass_kg,
            )
        )
    return tuple(items)


def _extract_door_hardware(report: Mapping[str, Any]) -> tuple[CadDoorHardwareItem, ...]:
    door_check = report.get("door_check")
    if not isinstance(door_check, Mapping):
        return ()

    door_type = str(door_check.get("door_type", "door"))
    status = str(door_check.get("status", ""))
    items: list[CadDoorHardwareItem] = []

    masonry_kg = _opt_pos_float(door_check.get("masonry_weight_kg"))
    if masonry_kg is not None:
        items.append(CadDoorHardwareItem(f"{door_type} masonry", masonry_kg, "kg", status))

    steel_kg = _opt_pos_float(door_check.get("steel_weight_kg"))
    if steel_kg is not None:
        items.append(CadDoorHardwareItem(f"{door_type} steel frame", steel_kg, "kg", status))

    total_kg = _opt_pos_float(door_check.get("total_weight_kg"))
    if total_kg is not None:
        items.append(CadDoorHardwareItem(f"{door_type} total weight", total_kg, "kg", status))

    brick_count = _opt_pos_float(door_check.get("brick_count"))
    if brick_count is not None:
        courses = door_check.get("courses")
        note = f"{courses} courses" if courses is not None else status
        items.append(CadDoorHardwareItem(f"{door_type} bricks", brick_count, "bricks", note))

    slurry_kg = _opt_pos_float(door_check.get("slurry_dry_kg"))
    if slurry_kg is not None:
        items.append(CadDoorHardwareItem("Pitelka 4:6 slurry wash", slurry_kg, "kg", "dry mix"))

    swing_m = _opt_pos_float(door_check.get("swing_radius_m"))
    if swing_m is not None:
        items.append(CadDoorHardwareItem("door swing radius", swing_m, "m", "hinge clearance"))

    hinge_n = _opt_pos_float(door_check.get("hinge_combined_n"))
    if hinge_n is not None:
        h_util = door_check.get("hinge_utilization")
        note = (
            f"utilization {float(h_util):.2f}"
            if isinstance(h_util, (int, float)) and not isinstance(h_util, bool)
            else status
        )
        items.append(CadDoorHardwareItem("hinge resultant load", hinge_n, "N", note))

    rail_util = _opt_pos_float(door_check.get("rail_utilization"))
    if rail_util is not None:
        items.append(CadDoorHardwareItem("trolley rail utilization", rail_util, "ratio", status))

    return tuple(items)


def _extract_plumbing_train(report: Mapping[str, Any]) -> tuple[CadPlumbingItem, ...]:
    plumbing = report.get("plumbing_check")
    if not isinstance(plumbing, Mapping):
        return ()
    raw_bom = plumbing.get("bom")
    if not isinstance(raw_bom, Sequence) or isinstance(raw_bom, (str, bytes)):
        return ()
    items: list[CadPlumbingItem] = []
    for row in raw_bom:
        if not isinstance(row, Mapping):
            continue
        items.append(
            CadPlumbingItem(
                label=str(row.get("item", "")),
                quantity=float(row.get("qty", row.get("quantity", 0))),
                unit=str(row.get("unit", "ea")),
                spec=str(row.get("spec", row.get("specification", ""))),
            )
        )
    return tuple(items)


def _compute_delta(
    analytical_bom: V2Bom,
    masonry: CadMasonrySummary,
    total_volume_m3: float,
) -> AnalyticalVsCadDelta:
    analytical_bricks = int(analytical_bom.total_bricks)
    cad_brick_parts = masonry.whole_bricks + masonry.cut_bricks + masonry.special_bricks
    brick_ratio = (cad_brick_parts / analytical_bricks) if analytical_bricks > 0 else None
    analytical_volume_m3 = float(analytical_bom.total_volume_m3)
    cad_volume_m3 = float(total_volume_m3)
    volume_ratio = (cad_volume_m3 / analytical_volume_m3) if analytical_volume_m3 > 0.0 else None
    return AnalyticalVsCadDelta(
        analytical_bricks=analytical_bricks,
        cad_brick_parts=cad_brick_parts,
        brick_ratio=brick_ratio,
        analytical_volume_m3=analytical_volume_m3,
        cad_volume_m3=cad_volume_m3,
        volume_ratio=volume_ratio,
    )


def _build_overlay(
    *,
    model_id: str | None,
    detail: Mapping[str, Any],
    bom: Mapping[str, Any],
    analytical_bom: V2Bom | None,
) -> ExactCadBomOverlay:
    raw_counts = detail.get("counts_by_kind")
    counts_by_kind = raw_counts if isinstance(raw_counts, Mapping) else {}
    raw_rows = bom.get("rows")
    bom_rows = (
        [r for r in raw_rows if isinstance(r, Mapping)]
        if isinstance(raw_rows, Sequence) and not isinstance(raw_rows, (str, bytes))
        else []
    )
    raw_report = detail.get("report")
    report = raw_report if isinstance(raw_report, Mapping) else {}

    part_count = int(detail.get("part_count", bom.get("totals", {}).get("part_count", 0)))
    total_volume_m3 = float(
        detail.get("total_volume_m3", bom.get("totals", {}).get("total_volume_m3", 0.0))
    )
    masonry = _extract_masonry(counts_by_kind, bom_rows, report)
    delta = (
        None if analytical_bom is None else _compute_delta(analytical_bom, masonry, total_volume_m3)
    )
    return ExactCadBomOverlay(
        model_id=model_id,
        kind=str(detail.get("kind", bom.get("kind", ""))),
        part_count=part_count,
        total_volume_m3=total_volume_m3,
        masonry=masonry,
        steel_cut_list=_extract_steel_cut_list(report),
        door_hardware=_extract_door_hardware(report),
        plumbing_train=_extract_plumbing_train(report),
        delta=delta,
    )


def extract_exact_cad_bom_overlay(
    model_id: str,
    *,
    analytical_bom: V2Bom | None = None,
    resolved_dir: Path | None = None,
    cache_dir: Path | None = None,
) -> ExactCadBomOverlay:
    """Extract an exact CAD BOM overlay for a named ``schema: 3`` resolved model."""
    bom = resolved_bom(model_id, resolved_dir=resolved_dir, cache_dir=cache_dir)
    detail = resolved_detail(model_id, resolved_dir=resolved_dir, cache_dir=cache_dir)
    return _build_overlay(
        model_id=model_id,
        detail=detail,
        bom=bom,
        analytical_bom=analytical_bom,
    )


def exact_cad_bom_from_yaml(
    yaml_text: str,
    *,
    analytical_bom: V2Bom | None = None,
    model_id: str | None = None,
) -> ExactCadBomOverlay:
    """Build an exact CAD BOM overlay directly from any ``schema: 3`` YAML string."""
    from kilndesigner.resolved import build

    label = model_id or "inline"
    with _YAML_BUILD_LOCK:
        kiln = build.loads(yaml_text, label=label)
        kind = build.kind_of(kiln)
        solid = kind.solid(kiln)
        report = kind.report(kiln, solid).to_dict()
        bom = bom_from_solid(kiln, solid, model_id=model_id)

    by_kind: dict[str, int] = {}
    vol_by_kind: dict[str, float] = {}
    for part in solid.parts:
        by_kind[part.kind] = by_kind.get(part.kind, 0) + 1
        vol_by_kind[part.kind] = vol_by_kind.get(part.kind, 0.0) + (
            float(part.solid.volume) / (MM**3)
        )
    detail: dict[str, Any] = {
        "kind": str(getattr(kiln, "kind", "")),
        "part_count": len(solid.parts),
        "total_volume_m3": round(solid.volume(), 4),
        "counts_by_kind": by_kind,
        "volumes_by_kind_m3": {k: round(v, 4) for k, v in vol_by_kind.items()},
        "report": report,
    }
    return _build_overlay(
        model_id=model_id,
        detail=detail,
        bom=bom,
        analytical_bom=analytical_bom,
    )


def cad_bom_overlay_for_spec(
    spec_id: str,
    *,
    analytical_bom: V2Bom | None = None,
    resolved_dir: Path | None = None,
    cache_dir: Path | None = None,
) -> ExactCadBomOverlay | None:
    """Return the exact CAD BOM overlay linked to ``spec_id``, or ``None`` if unlinked."""
    model_id = find_resolved_model_id(spec_id)
    if model_id is None:
        return None
    return extract_exact_cad_bom_overlay(
        model_id,
        analytical_bom=analytical_bom,
        resolved_dir=resolved_dir,
        cache_dir=cache_dir,
    )
