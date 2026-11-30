"""Audit ADR 0018 reference ``KilnSpec`` readiness for v2 heat and statics adapters."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, Band, KilnSpec, load_spec

FAILURE_KILNS = (
    "suzuki-kyoto",
    "tobe",
    "kyoto-climbing",
    "hotchkiss-raw-clay",
    "fujiwara-bizen",
    "anagama-hole",
    "falcone-pompeii",
)


def _load_one_spec(path: Path) -> KilnSpec:
    return load_spec(path)


def _reference_paths(folder: Path = DEFAULT_DESIGN2_DIR) -> list[Path]:
    paths: list[Path] = []
    for path in sorted(folder.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("mode") == "reference":
            paths.append(path)
    return paths


def load_reference_specs(
    folder: Path = DEFAULT_DESIGN2_DIR, workers: int | None = None
) -> dict[str, KilnSpec]:
    paths = _reference_paths(folder)
    # Single-process loading avoids cold `pint` UnitRegistry import per spawned worker on Windows;
    # callers can still opt into multiprocessing via `-j > 1`.
    max_workers = workers if workers is not None else 1
    specs: list[KilnSpec]
    if max_workers <= 1 or len(paths) <= 1:
        specs = [_load_one_spec(p) for p in paths]
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as pool:
            specs = list(pool.map(_load_one_spec, paths))
    return {s.id: s for s in sorted(specs, key=lambda x: x.id)}


def _fmt_band(b: Band | None, scale: float = 1.0, unit: str = "") -> str:
    if b is None:
        return "missing"
    suffix = f" {unit}" if unit else ""
    if b.exact:
        return f"{b.point * scale:.3g}{suffix}"
    return f"{b.lo * scale:.3g}..{b.hi * scale:.3g}{suffix}"


def _heat_sources(spec: KilnSpec) -> str:
    parts: list[str] = []
    if spec.fuels:
        parts.extend(sorted({f.fuel_kind or f.name for f in spec.fuels}))
    if spec.burners:
        parts.append("burners")
    if spec.elements:
        parts.append("elements")
    if spec.oil_drips:
        parts.append("oil_drip")
    return ",".join(parts) if parts else "none"


def _opening_area_note(spec: KilnSpec) -> list[str]:
    items: list[str] = []
    for op in spec.openings:
        extra = ""
        if op.states:
            st = ",".join(f"{s.stage or '?'}:{_fmt_band(s.open_share)}" for s in op.states)
            extra = f" states=[{st}]"
        items.append(
            f"{op.name}(role={op.role}, host={op.host}.{op.face}, "
            f"w={_fmt_band(op.width, 1000, 'mm')}, h={_fmt_band(op.height, 1000, 'mm')}, "
            f"area={_fmt_band(op.total_area or op.area, 1e4, 'cm2')}{extra})"
        )
    return items


def build_summary(specs: dict[str, KilnSpec]) -> dict[str, Any]:
    roof_forms: Counter[str] = Counter()
    arch_spans: Counter[str] = Counter()
    plan_shapes: Counter[str] = Counter()
    chamber_counts: Counter[int] = Counter()
    heat_kinds: Counter[str] = Counter()
    missing_cats: Counter[str] = Counter()
    staged_opening_kilns: list[str] = []
    climb_kilns: list[str] = []

    for kid, spec in specs.items():
        chamber_counts[len(spec.chambers)] += 1
        for ch in spec.chambers:
            plan_shapes[ch.plan or "unknown"] += 1
        for rf in spec.roofs:
            roof_forms[rf.form or "unknown"] += 1
            if rf.spans:
                arch_spans[rf.spans] += 1
        if spec.climb is not None:
            climb_kilns.append(kid)
        for src in _heat_sources(spec).split(","):
            heat_kinds[src] += 1
        if any(op.states for op in spec.openings):
            staged_opening_kilns.append(kid)
        for m in spec.missing:
            cat = ".".join(m.path.split(".")[-1:])
            missing_cats[cat] += 1

    return {
        "total_kilns": len(specs),
        "chamber_counts": dict(sorted(chamber_counts.items())),
        "plan_shapes": dict(plan_shapes.most_common()),
        "roof_forms": dict(roof_forms.most_common()),
        "arch_spans": dict(arch_spans.most_common()),
        "climb_kilns": climb_kilns,
        "heat_sources": dict(heat_kinds.most_common()),
        "staged_opening_kilns": staged_opening_kilns,
        "top_missing_fields": dict(missing_cats.most_common(15)),
    }


def print_summary(specs: dict[str, KilnSpec]) -> None:
    s = build_summary(specs)
    print(f"Reference KilnSpecs audited: {s['total_kilns']}")
    print(f"Chambers per kiln: {s['chamber_counts']}")
    print(f"Plan shapes: {s['plan_shapes']}")
    print(f"Roof forms: {s['roof_forms']}")
    print(f"Arch span directions: {s['arch_spans']}")
    print(f"Heat sources: {s['heat_sources']}")
    print(f"Climb angle kilns ({len(s['climb_kilns'])}): {', '.join(s['climb_kilns'])}")
    print(
        f"Staged openings ({len(s['staged_opening_kilns'])}): "
        f"{', '.join(s['staged_opening_kilns'])}"
    )
    print("Top missing field leaf names:")
    for field_name, count in s["top_missing_fields"].items():
        print(f"  {field_name:<24s} {count}")


def print_table(specs: dict[str, KilnSpec]) -> None:
    print(
        f"{'Kiln':<24s} {'Ch':>2s} {'Plan':<10s} {'Roof':<12s} {'Spans':<10s} "
        f"{'Heat':<14s} {'Miss':>4s}"
    )
    print("-" * 84)
    for kid, spec in specs.items():
        plan = spec.chambers[0].plan or "-" if spec.chambers else "-"
        roofs = ",".join(sorted({rf.form or "?" for rf in spec.roofs})) or "-"
        spans = ",".join(sorted({rf.spans for rf in spec.roofs if rf.spans})) or "-"
        print(
            f"{kid:<24s} {len(spec.chambers):>2d} {plan:<10s} {roofs:<12s} {spans:<10s} "
            f"{_heat_sources(spec):<14s} {len(spec.missing):>4d}"
        )


def print_kiln_detail(spec: KilnSpec) -> None:
    stages = len(spec.firing.stages) if spec.firing is not None else 0
    print(f"\n=== {spec.id} ({spec.name}) ===")
    print(
        f"chambers={len(spec.chambers)}, climb={_fmt_band(spec.climb_degrees, 1.0, 'deg')}, "
        f"stages={stages}, heat={_heat_sources(spec)}, missing={len(spec.missing)}"
    )
    print("  Fireboxes:")
    for fb in spec.fireboxes:
        print(
            f"    - {fb.name}: fires={fb.fires} within={fb.within} role={fb.role} "
            f"w={_fmt_band(fb.width, 1000, 'mm')} h={_fmt_band(fb.height, 1000, 'mm')} "
            f"grate_area={_fmt_band(fb.grate_area, 1e4, 'cm2')}"
        )
    print("  Openings:")
    for item in _opening_area_note(spec):
        print(f"    - {item}")
    print("  Flues:")
    for fl in spec.flues:
        print(
            f"    - {fl.name}: form={fl.form} joins={fl.joins} count={_fmt_band(fl.count)} "
            f"w={_fmt_band(fl.width, 1000, 'mm')} h={_fmt_band(fl.height, 1000, 'mm')} "
            f"area={_fmt_band(fl.area, 1e4, 'cm2')}"
        )
    print("  Chimneys:")
    for ch in spec.chimneys:
        secs = [
            f"{sc.name}(w={_fmt_band(sc.width, 1000, 'mm')}, d={_fmt_band(sc.depth, 1000, 'mm')})"
            for sc in ch.sections
        ]
        print(
            f"    - {ch.name}: rises_from={ch.rises_from} height={_fmt_band(ch.height, 1.0, 'm')} "
            f"sections={secs}"
        )
    if spec.firing is not None and spec.firing.stages:
        print("  Firing stages:")
        for st in spec.firing.stages:
            print(
                f"    - {st.name}: brings_up={st.brings_up} fires={st.fires} "
                f"duration={_fmt_band(st.duration, 1 / 3600, 'h')}"
            )
    if spec.missing:
        print("  Missing fields:")
        for m in spec.missing:
            print(f"    - {m.path}: {m.reason}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", action="store_true", help="Print aggregate readiness summary")
    parser.add_argument("--table", action="store_true", help="Print 1-line table for all 52 kilns")
    parser.add_argument("--failures", action="store_true", help="Inspect the 7 CI failure kilns")
    parser.add_argument("--kiln", nargs="+", help="Inspect specific kiln id(s)")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    parser.add_argument("-j", "--workers", type=int, default=None, help="Process workers")
    ns = parser.parse_args(argv)

    target_kids: tuple[str, ...] | None = None
    if ns.kiln:
        target_kids = tuple(ns.kiln)
    elif ns.failures and not (ns.table or ns.summary):
        target_kids = FAILURE_KILNS

    if target_kids is not None:
        specs: dict[str, KilnSpec] = {}
        for kid in target_kids:
            path = DEFAULT_DESIGN2_DIR / f"{kid}.yaml"
            if not path.exists():
                raise SystemExit(f"missing design2 YAML for {kid!r}: {path}")
            specs[kid] = _load_one_spec(path)
    else:
        specs = load_reference_specs(workers=ns.workers)

    if ns.json:
        if ns.failures:
            selected = {k: asdict(specs[k]) for k in FAILURE_KILNS if k in specs}
        elif ns.kiln or ns.table:
            selected = {k: asdict(v) for k, v in specs.items()}
        else:
            selected = build_summary(specs)
        print(json.dumps(selected, indent=2, default=str))
        return 0

    if ns.kiln:
        for kid in ns.kiln:
            print_kiln_detail(specs[kid])
        return 0

    if ns.failures:
        for kid in FAILURE_KILNS:
            if kid in specs:
                print_kiln_detail(specs[kid])
        return 0

    if ns.table:
        print_table(specs)
        return 0

    print_summary(specs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
