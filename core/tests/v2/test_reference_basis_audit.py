"""Reference-basis, purity, and zero-calibration audits for Engine v2 and ``examples/design2/``."""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest
import reference as ref
import yaml

from kilndesigner import design2
from kilndesigner.design2 import audit
from kilndesigner.design2.values import Rule, RuleEntry, Source
from kilndesigner.design2.walk import nodes
from kilndesigner.v2.spec import reference_specs

ROOT = Path(__file__).resolve().parents[3]
V2_SRC = ROOT / "core" / "src" / "kilndesigner" / "v2"
V2_TESTS = ROOT / "core" / "tests" / "v2"
DESIGN2_DIR = ROOT / "examples" / "design2"

_FORBIDDEN_IMPORTS = ("kilndesigner.model", "kilndesigner.designfile")
_FORBIDDEN_ROOT_NAMES = frozenset({"model", "designfile"})
_OLSEN_POSIX = "/".join(("examples", "olsen"))
_OLSEN_WIN = "\\".join(("examples", "olsen"))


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


def _assert_design2_reference_and_self_audit(des: design2.Design) -> None:
    assert design2.reference_problems(des) == []
    assert audit.relation_problems_(des) == []
    for _, variant_design in [("", des), *((v, des.with_variant(v)) for v in des.variants)]:
        for node in nodes(variant_design):
            val: Any = node.value
            if isinstance(val, Source | Rule | RuleEntry):
                page = getattr(val, "page", None)
                if page:
                    assert audit.page_problems(page) == []


def test_v2_source_and_tests_have_zero_v1_model_or_olsen_references() -> None:
    """Every Python file under ``v2`` source and tests has zero ``model`` / ``designfile`` imports
    and zero non-docstring string constants referencing legacy Olsen example paths; every YAML
    under ``v2`` has zero raw occurrences."""
    for folder in (V2_SRC, V2_TESTS):
        for py_path in sorted(folder.rglob("*.py")):
            source = py_path.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=str(py_path))
            doc_ids = _docstring_node_ids(tree)
            rel = py_path.relative_to(ROOT).as_posix()

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not alias.name.startswith(_FORBIDDEN_IMPORTS), (
                            f"{rel}:{node.lineno}: forbidden v1 import {alias.name!r}"
                        )
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    assert not mod.startswith(_FORBIDDEN_IMPORTS), (
                        f"{rel}:{node.lineno}: forbidden v1 import {mod!r}"
                    )
                    if mod == "kilndesigner":
                        imported = {alias.name for alias in node.names}
                        assert not (imported & _FORBIDDEN_ROOT_NAMES), (
                            f"{rel}:{node.lineno}: forbidden v1 import from kilndesigner: "
                            f"{sorted(imported & _FORBIDDEN_ROOT_NAMES)}"
                        )
                elif (
                    isinstance(node, ast.Constant)
                    and isinstance(node.value, str)
                    and id(node) not in doc_ids
                ):
                    assert _OLSEN_POSIX not in node.value, (
                        f"{rel}:{node.lineno}: forbidden legacy example path in string constant"
                    )
                    assert _OLSEN_WIN not in node.value, (
                        f"{rel}:{node.lineno}: forbidden legacy example path in string constant"
                    )

        for yaml_path in sorted(folder.rglob("*.yaml")):
            text = yaml_path.read_text(encoding="utf-8")
            rel = yaml_path.relative_to(ROOT).as_posix()
            assert _OLSEN_POSIX not in text, f"{rel}: forbidden legacy example path"
            assert _OLSEN_WIN not in text, f"{rel}: forbidden legacy example path"


def test_v2_solvers_contain_no_kiln_id_calibration_branches() -> None:
    """v2 statics and heat solvers contain zero comparisons against any reference kiln ID
    (ADR 0017 decision 4: physics and sourced data only)."""
    ref_ids = set(ref.load()["kilns"])
    assert len(ref_ids) == 52
    for solver_dir in (V2_SRC / "statics", V2_SRC / "heat"):
        for py_path in sorted(solver_dir.rglob("*.py")):
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            rel = py_path.relative_to(ROOT).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Compare):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                            assert sub.value not in ref_ids, (
                                f"{rel}:{node.lineno}: compares against reference kiln ID "
                                f"{sub.value!r}"
                            )


def test_reference_specs_matches_52_built_kilns_exclusively() -> None:
    """``examples/design2/`` holds exactly the 52 built ``mode: reference`` kilns matching
    ``reference_kilns.yaml``, excluding ``olsen-two-chamber`` and all ``example-*`` /
    ``template-*`` user files."""
    ref_files: set[str] = set()
    user_files: set[str] = set()
    for path in sorted(DESIGN2_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert isinstance(raw, dict)
        if raw.get("mode") == "reference":
            ref_files.add(path.stem)
        else:
            user_files.add(path.stem)

    dataset_ids = set(ref.load()["kilns"])
    assert len(ref_files) == 52
    assert ref_files == dataset_ids
    assert "olsen-two-chamber" not in ref_files
    assert "example-olsen-two-chamber" in user_files
    assert not any(k.startswith(("example-", "template-")) for k in ref_files)
    assert set(reference_specs()) == ref_files


def test_fast_fire_passes_design2_reference_and_audit() -> None:
    """Fast smoke: ``fast-fire.yaml`` passes ``reference_problems`` and self-contained audit
    checks (``relation_problems_`` and ``page_problems`` across all variants)."""
    des = design2.load(DESIGN2_DIR / "fast-fire.yaml")
    _assert_design2_reference_and_self_audit(des)


@pytest.mark.slow
def test_all_52_reference_designs_pass_reference_problems_and_audit() -> None:
    """All 52 ``mode: reference`` designs in ``examples/design2/`` pass ``reference_problems``,
    ``relation_problems_``, and ``page_problems`` across all variants."""
    checked = 0
    for path in sorted(DESIGN2_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("mode") != "reference":
            continue
        des = design2.load(path)
        _assert_design2_reference_and_self_audit(des)
        checked += 1
    assert checked == 52
