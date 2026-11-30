"""Differential parity oracle comparing ``examples/olsen/`` (v1) vs ``examples/design2/`` (v2)."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import yaml

from kilndesigner.designfile import load_design
from kilndesigner.model import (
    CatenaryArch,
    Dome,
    FlatRoof,
    Kiln,
    OpenTop,
    SprungArch,
    arches_along,
)
from kilndesigner.units import si
from kilndesigner.v2.spec import Band, KilnSpec, load_spec

ROOT = Path(__file__).resolve().parents[1]
DESIGN2_DIR = ROOT / "examples" / "design2"
OLSEN_DIR = ROOT / "examples" / "olsen"

PLAN_ALIAS = {"box": "rectangle", "round": "circle", "tube": "rectangle", "cross": "outline"}


@dataclass(frozen=True)
class FieldDiff:
    field: str
    status: str  # MATCH | DELTA | MISSING_V2 | MISSING_V1 | BOTH_MISSING
    v1: str
    v2: str
    pct_diff: float | None = None


def _fmt_num(val: float | None, scale: float = 1.0, unit: str = "") -> str:
    if val is None:
        return "None"
    suf = f" {unit}" if unit else ""
    return f"{val * scale:.4g}{suf}"


def _fmt_band(b: Band | None, scale: float = 1.0, unit: str = "") -> str:
    if b is None:
        return "None"
    suf = f" {unit}" if unit else ""
    if b.exact:
        return f"{b.point * scale:.4g}{suf}"
    return f"[{b.lo * scale:.4g}, {b.hi * scale:.4g}]{suf}"


def _cmp_band(
    field: str, v1_val: float | None, v2_band: Band | None, scale: float = 1.0, unit: str = ""
) -> FieldDiff:
    if v1_val is None and v2_band is None:
        return FieldDiff(field, "BOTH_MISSING", "None", "None")
    if v2_band is None:
        return FieldDiff(field, "MISSING_V2", _fmt_num(v1_val, scale, unit), "None")
    if v1_val is None:
        return FieldDiff(field, "MISSING_V1", "None", _fmt_band(v2_band, scale, unit))

    lo_tol = v2_band.lo * 0.98 - 1e-6
    hi_tol = v2_band.hi * 1.02 + 1e-6
    denom = v2_band.point if abs(v2_band.point) > 1e-12 else 1.0
    pct = 100.0 * (v1_val - v2_band.point) / denom
    if lo_tol <= v1_val <= hi_tol:
        return FieldDiff(
            field,
            "MATCH",
            _fmt_num(v1_val, scale, unit),
            _fmt_band(v2_band, scale, unit),
            pct,
        )
    return FieldDiff(
        field,
        "DELTA",
        _fmt_num(v1_val, scale, unit),
        _fmt_band(v2_band, scale, unit),
        pct,
    )


def _cmp_sym(field: str, v1_val: str | int | None, v2_val: str | int | None) -> FieldDiff:
    if v1_val is None and v2_val is None:
        return FieldDiff(field, "BOTH_MISSING", "None", "None")
    if v2_val is None:
        return FieldDiff(field, "MISSING_V2", str(v1_val), "None")
    if v1_val is None:
        return FieldDiff(field, "MISSING_V1", "None", str(v2_val))
    status = "MATCH" if v1_val == v2_val else "DELTA"
    return FieldDiff(field, status, str(v1_val), str(v2_val))


def _v1_roof_form(roof: Any) -> str | None:
    if isinstance(roof, SprungArch):
        return "vault"
    if isinstance(roof, Dome):
        return "dome"
    if isinstance(roof, OpenTop):
        return "open"
    if isinstance(roof, FlatRoof):
        return "flat"
    if isinstance(roof, CatenaryArch):
        return "catenary"
    return None


def _v2_wall_thickness(spec: KilnSpec) -> Band | None:
    if spec.chambers:
        for lining in spec.chambers[0].walls:
            if lining.known_thickness is not None:
                return lining.known_thickness
    for wall in spec.walls:
        if wall.lining.known_thickness is not None:
            return wall.lining.known_thickness
    return None


def compare_kiln(kid: str, spec: KilnSpec, v1: Kiln | None) -> list[FieldDiff]:
    if v1 is None:
        return [FieldDiff("v1_file", "MISSING_V1", "None", kid)]

    ch0 = spec.chambers[0] if spec.chambers else None
    rf0 = spec.roofs[0] if spec.roofs else None

    v1_plan = PLAN_ALIAS.get(v1.chamber.shape, v1.chamber.shape)
    v2_plan = ch0.plan if ch0 else None

    v1_w = si(v1.chamber.width, "m") if v1.chamber.width is not None else None
    v1_d = si(v1.chamber.depth, "m") if v1.chamber.depth is not None else None
    v1_h = si(v1.chamber.height, "m") if v1.chamber.height is not None else None

    v1_rise = getattr(v1.roof, "rise", None)
    v1_rise_m = si(v1_rise, "m") if v1_rise is not None else None

    v1_spans = (
        ("along" if arches_along(v1) else "across") if isinstance(v1.roof, SprungArch) else None
    )
    v2_spans = rf0.spans if rf0 else None

    wall_layers = v1.lining.for_face("walls")
    v1_wall = sum(si(layer.thickness, "m") for layer in wall_layers) if wall_layers else None

    v1_climb = si(v1.chamber.slope, "degree") if v1.chamber.slope is not None else None

    v1_fb_count = (
        sum(fb.count for fb in v1.heat.fire.fireboxes) if v1.heat.fire is not None else None
    )
    v2_fb_count = len(spec.fireboxes) if spec.fireboxes else None

    v1_chim_h = (
        si(v1.draft.chimney.height, "m")
        if v1.draft is not None
        and v1.draft.chimney is not None
        and v1.draft.chimney.height is not None
        else None
    )
    v2_chim_h = spec.chimneys[0].height if spec.chimneys else None

    v1_b_count = v1.heat.gas.burners.count if v1.heat.gas and v1.heat.gas.burners else None
    v2_b_count = spec.burners[0].count if spec.burners else None

    v1_b_rating = (
        si(v1.heat.gas.burners.rating, "watt")
        if v1.heat.gas and v1.heat.gas.burners and v1.heat.gas.burners.rating is not None
        else None
    )
    v2_b_rating = spec.burners[0].rating if spec.burners else None

    v1_fuel: str | None = None
    if v1.heat.fire is not None:
        v1_fuel = v1.heat.fire.fuel
    elif v1.heat.gas is not None:
        v1_fuel = v1.heat.gas.fuel
    elif v1.heat.electric is not None:
        v1_fuel = "electric"

    v2_fuel: str | None = None
    if spec.fuels:
        v2_fuel = spec.fuels[0].fuel_kind or spec.fuels[0].name
    elif spec.elements:
        v2_fuel = "electric"

    return [
        _cmp_sym("chambers", v1.chamber.chambers, len(spec.chambers)),
        _cmp_sym("plan", v1_plan, v2_plan),
        _cmp_band("width", v1_w, ch0.width if ch0 else None, 1000.0, "mm"),
        _cmp_band("depth", v1_d, ch0.length if ch0 else None, 1000.0, "mm"),
        _cmp_band("height", v1_h, spec.chamber_height(ch0.name) if ch0 else None, 1000.0, "mm"),
        _cmp_band(
            "diameter",
            v1_w if v1_plan == "circle" else None,
            ch0.diameter if ch0 else None,
            1000.0,
            "mm",
        ),
        _cmp_sym("roof_form", _v1_roof_form(v1.roof), rf0.form if rf0 else None),
        _cmp_band("roof_rise", v1_rise_m, rf0.rise if rf0 else None, 1000.0, "mm"),
        _cmp_sym("roof_spans", v1_spans, v2_spans),
        _cmp_band("wall_thickness", v1_wall, _v2_wall_thickness(spec), 1000.0, "mm"),
        _cmp_band("climb_deg", v1_climb, spec.climb_degrees, 1.0, "deg"),
        _cmp_sym("fireboxes", v1_fb_count, v2_fb_count),
        _cmp_band("chimney_h", v1_chim_h, v2_chim_h, 1.0, "m"),
        _cmp_band(
            "burner_count", float(v1_b_count) if v1_b_count is not None else None, v2_b_count
        ),
        _cmp_band("burner_kw", v1_b_rating, v2_b_rating, 1e-3, "kW"),
        _cmp_sym("fuel", v1_fuel, v2_fuel),
    ]


def collect_diffs(kilns: list[str] | None = None) -> dict[str, list[FieldDiff]]:
    wanted = set(kilns) if kilns else None
    results: dict[str, list[FieldDiff]] = {}
    for path in sorted(DESIGN2_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("mode") != "reference":
            continue
        ref = raw.get("reference")
        kid = str(ref.get("kiln")) if isinstance(ref, dict) and ref.get("kiln") else path.stem
        if wanted is not None and kid not in wanted:
            continue
        spec = load_spec(path)
        v1_path = OLSEN_DIR / f"{kid}.yaml"
        v1 = load_design(v1_path) if v1_path.exists() else None
        results[kid] = compare_kiln(kid, spec, v1)
    return dict(sorted(results.items()))


def _print_summary(results: dict[str, list[FieldDiff]]) -> None:
    by_field: dict[str, Counter[str]] = {}
    kiln_deltas: Counter[str] = Counter()
    for kid, diffs in results.items():
        for d in diffs:
            by_field.setdefault(d.field, Counter())[d.status] += 1
            if d.status == "DELTA":
                kiln_deltas[kid] += 1

    print(f"V1 (olsen) vs V2 (design2 KilnSpec) parity across {len(results)} reference kilns:")
    print(f"{'Field':<16s} {'MATCH':>6s} {'DELTA':>6s} {'MISS_V2':>8s} {'MISS_V1':>8s}")
    print("-" * 48)
    for field, counts in by_field.items():
        print(
            f"{field:<16s} {counts['MATCH']:>6d} {counts['DELTA']:>6d} "
            f"{counts['MISSING_V2']:>8d} {counts['MISSING_V1']:>8d}"
        )
    if kiln_deltas:
        print("\nKilns with most DELTAs:")
        for kid, n in kiln_deltas.most_common(12):
            print(f"  {kid:<24s} {n} deltas")


def _print_deltas(results: dict[str, list[FieldDiff]]) -> None:
    for kid, diffs in results.items():
        deltas = [d for d in diffs if d.status == "DELTA"]
        if not deltas:
            continue
        print(f"\n=== {kid} ({len(deltas)} deltas) ===")
        for d in deltas:
            pct = f" ({d.pct_diff:+.1f}%)" if d.pct_diff is not None else ""
            print(f"  {d.field:<16s} v1={d.v1:<14s} v2={d.v2}{pct}")


def _print_kilns(results: dict[str, list[FieldDiff]]) -> None:
    for kid, diffs in results.items():
        print(f"\n=== {kid} ===")
        for d in diffs:
            if d.status == "BOTH_MISSING":
                continue
            print(f"  {d.field:<16s} [{d.status:<10s}] v1={d.v1:<14s} v2={d.v2}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", action="store_true", help="Aggregate parity table (default)")
    parser.add_argument("--deltas", action="store_true", help="Print all DELTAs grouped by kiln")
    parser.add_argument("--kiln", nargs="+", help="Detailed side-by-side diff for kiln id(s)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    ns = parser.parse_args(argv)

    results = collect_diffs(ns.kiln)
    if ns.json:
        print(json.dumps({k: [asdict(d) for d in v] for k, v in results.items()}, indent=2))
        return 0
    if ns.kiln:
        _print_kilns(results)
        return 0
    if ns.deltas:
        _print_deltas(results)
        return 0
    _print_summary(results)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
