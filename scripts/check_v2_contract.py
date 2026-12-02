"""AST migration & ``KilnSpec`` contract tracker for engine v2 (``design2`` -> ``v2``)."""

from __future__ import annotations

import argparse
import ast
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
V2_SRC = ROOT / "core" / "src" / "kilndesigner" / "v2"
V2_TESTS = ROOT / "core" / "tests" / "v2"
SPEC_PATH = V2_SRC / "spec.py"

LEGACY_MODULES = (
    "kilndesigner.model",
    "kilndesigner.designfile",
    "kilndesigner.combustion",
    "kilndesigner.heatloss",
    "kilndesigner.simulation",
    "kilndesigner.target",
    "kilndesigner.slow",
    "kilndesigner.gas",
    "kilndesigner.electric",
    "kilndesigner.fire",
    "kilndesigner.hybrid",
    "kilndesigner.frame",
    "kilndesigner.vault",
    "kilndesigner.band",
    "kilndesigner.thermal_bridge",
)


@dataclass(frozen=True)
class LegacyRef:
    area: str
    file: str
    line: int
    kind: str
    target: str


def _area_for(path: Path) -> str:
    rel = path.relative_to(ROOT).as_posix()
    if rel.startswith("core/src/kilndesigner/v2/heat"):
        return "v2/heat"
    if rel.startswith("core/src/kilndesigner/v2/statics"):
        return "v2/statics"
    if rel.startswith("core/src/kilndesigner/v2"):
        return "v2/root"
    return "tests/v2"


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            ids.add(id(node.body[0].value))
    return ids


def _scan_file_legacy(path: Path) -> list[LegacyRef]:
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(path))
    doc_ids = _docstring_node_ids(tree)
    area = _area_for(path)
    rel = path.relative_to(ROOT).as_posix()
    refs: list[LegacyRef] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                for leg in LEGACY_MODULES:
                    if alias.name == leg or alias.name.startswith(f"{leg}."):
                        refs.append(LegacyRef(area, rel, node.lineno, "import", alias.name))
        elif isinstance(node, ast.ImportFrom) and node.module:
            for leg in LEGACY_MODULES:
                if node.module == leg or node.module.startswith(f"{leg}."):
                    names = ", ".join(a.name for a in node.names)
                    refs.append(
                        LegacyRef(area, rel, node.lineno, "import", f"{node.module}: {names}")
                    )
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in doc_ids
        ):
            val = node.value
            if "examples/olsen" in val or "examples\\olsen" in val:
                refs.append(LegacyRef(area, rel, node.lineno, "olsen_path", val))
    return refs


def extract_spec_fields(spec_path: Path = SPEC_PATH) -> dict[str, list[str]]:
    """Return ``{ClassName: [field_name, ...]}`` for ``*Spec`` dataclasses in ``spec.py``."""
    tree = ast.parse(spec_path.read_text(encoding="utf-8"), filename=str(spec_path))
    out: dict[str, list[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name.endswith("Spec"):
            fields: list[str] = []
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    fields.append(stmt.target.id)
            out[node.name] = fields
    return out


def scan_attr_reads(paths: list[Path]) -> dict[str, set[str]]:
    """Map attribute name -> set of relative file paths reading ``obj.<attr>`` in adapters."""
    reads: dict[str, set[str]] = defaultdict(set)
    for path in paths:
        if path == SPEC_PATH or path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        rel = path.relative_to(ROOT).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
                reads[node.attr].add(rel)
    return reads


def run_scan() -> dict[str, Any]:
    src_files = sorted(V2_SRC.rglob("*.py"))
    test_files = sorted(V2_TESTS.rglob("*.py"))
    all_files = [*src_files, *test_files]

    refs: list[LegacyRef] = []
    for path in all_files:
        refs.extend(_scan_file_legacy(path))

    by_area_file: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    by_area_kind: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for ref in refs:
        by_area_file[ref.area][ref.file].append(asdict(ref))
        bucket = ref.target.split(":")[0] if ref.kind == "import" else "examples/olsen"
        if bucket.startswith("kilndesigner."):
            bucket = ".".join(bucket.split(".")[:2])
        by_area_kind[ref.area][bucket] += 1

    spec_classes = extract_spec_fields()
    heat_files = [p for p in src_files if _area_for(p) == "v2/heat"]
    statics_files = [p for p in src_files if _area_for(p) == "v2/statics"]
    heat_reads = scan_attr_reads(heat_files)
    statics_reads = scan_attr_reads(statics_files)
    spec_imports = {
        p.relative_to(ROOT).as_posix()
        for p in [*heat_files, *statics_files]
        if "kilndesigner.v2.spec" in p.read_text(encoding="utf-8")
        or "from kilndesigner.v2 import spec" in p.read_text(encoding="utf-8")
    }

    spec_usage: dict[str, list[dict[str, Any]]] = {}
    all_fields = 0
    wired_in_spec_importers = 0
    for cls_name, fields in spec_classes.items():
        rows: list[dict[str, Any]] = []
        for field_name in fields:
            all_fields += 1
            in_heat = sorted(f for f in heat_reads.get(field_name, ()) if f in spec_imports)
            in_statics = sorted(f for f in statics_reads.get(field_name, ()) if f in spec_imports)
            if in_heat or in_statics:
                wired_in_spec_importers += 1
            rows.append(
                {
                    "field": field_name,
                    "heat_spec_files": in_heat,
                    "statics_spec_files": in_statics,
                }
            )
        spec_usage[cls_name] = rows

    return {
        "legacy_ref_count": len(refs),
        "by_area_kind": {k: dict(v) for k, v in sorted(by_area_kind.items())},
        "by_area_file": {
            area: dict(sorted(files.items())) for area, files in sorted(by_area_file.items())
        },
        "spec_importers": sorted(spec_imports),
        "spec_total_fields": all_fields,
        "spec_wired_fields": wired_in_spec_importers,
        "spec_usage": spec_usage,
    }


def _print_summary(data: dict[str, Any]) -> None:
    print(f"Remaining legacy references in v2: {data['legacy_ref_count']}")
    for area, counts in data["by_area_kind"].items():
        files_n = len(data["by_area_file"][area])
        detail = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))
        print(f"  {area:<12s} ({files_n:2d} files): {detail}")
    print(
        f"Spec adapters importing v2.spec: {len(data['spec_importers'])} "
        f"({', '.join(data['spec_importers']) if data['spec_importers'] else 'none yet'})"
    )
    print(
        f"KilnSpec fields wired into v2.spec adapters: "
        f"{data['spec_wired_fields']}/{data['spec_total_fields']}"
    )


def _print_by_file(data: dict[str, Any]) -> None:
    for area, files in data["by_area_file"].items():
        print(f"\n=== {area} ({len(files)} files) ===")
        for rel, items in files.items():
            print(f"  {rel} ({len(items)} refs):")
            for item in items:
                print(f"    L{item['line']:<4d} [{item['kind']}] {item['target']}")


def _print_spec_usage(data: dict[str, Any]) -> None:
    print(
        f"Spec fields wired: {data['spec_wired_fields']}/{data['spec_total_fields']} "
        f"(importers: {len(data['spec_importers'])})"
    )
    for cls_name, rows in data["spec_usage"].items():
        wired = [r["field"] for r in rows if r["heat_spec_files"] or r["statics_spec_files"]]
        unwired = [
            r["field"] for r in rows if not r["heat_spec_files"] and not r["statics_spec_files"]
        ]
        print(
            f"  {cls_name:<20s} wired={len(wired):2d}/{len(rows):2d}  unwired={', '.join(unwired)}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", action="store_true", help="Print aggregate migration counts")
    parser.add_argument("--by-file", action="store_true", help="List every legacy ref per file")
    parser.add_argument("--spec-usage", action="store_true", help="List KilnSpec field wiring")
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    ns = parser.parse_args(argv)

    data = run_scan()
    if ns.json:
        print(json.dumps(data, indent=2))
        return 0
    if ns.by_file:
        _print_by_file(data)
        return 0
    if ns.spec_usage:
        _print_spec_usage(data)
        return 0
    _print_summary(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
