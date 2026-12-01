"""Tests for the pure leaf gas burner lookup helpers in ``kilndesigner.sizing``."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kilndesigner import sizing
from kilndesigner.sizing import gas_data, named_model

SRC_DIR = Path(__file__).parents[1] / "src" / "kilndesigner"

FORBIDDEN_V1_HEAT = frozenset(
    {"gas", "electric", "fire", "heatloss", "simulation", "target", "slow", "hybrid", "wood"}
)
FORBIDDEN_FOR_SIZING = FORBIDDEN_V1_HEAT | frozenset(
    {
        "model",
        "designfile",
        "kilndesigner_cli",
        "kilndesigner_api",
        "kilndesigner_worker",
        "kilndesigner_mcp",
        "mcp",
        "fastapi",
        "sqlalchemy",
        "arq",
        "typer",
    }
)


def _imported_modules(path: Path) -> set[str]:
    """Collect every imported module and ``from kilndesigner import <name>`` target via AST."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
            if node.module == "kilndesigner":
                for alias in node.names:
                    mods.add(f"kilndesigner.{alias.name}")
    return mods


def _forbidden_imports(mods: set[str], forbidden: frozenset[str]) -> set[str]:
    return {
        m
        for m in mods
        if any(
            m == name
            or m == f"kilndesigner.{name}"
            or m.startswith((f"kilndesigner.{name}.", f"{name}."))
            for name in forbidden
        )
    }


def test_all_exports() -> None:
    assert set(sizing.__all__) == {"gas_data", "named_model"}


@pytest.mark.parametrize(
    "module_name",
    ["sizing", "bom", "firing_holes", "hardware", "openings"],
)
def test_no_v1_heat_physics_imports(module_name: str) -> None:
    mods = _imported_modules(SRC_DIR / f"{module_name}.py")
    bad = _forbidden_imports(mods, FORBIDDEN_V1_HEAT)
    assert bad == set(), f"{module_name}.py imports forbidden v1 heat module(s): {sorted(bad)}"


def test_gas_data_and_named_model() -> None:
    data = gas_data()
    assert data is gas_data()
    assert {"venturi_burners", "power_burners", "vapour_pressure"} <= set(data)
    assert named_model("venturi", "MR100") == "GACO MR100"
    assert named_model("venturi", "GACO MR100") == "GACO MR100"
    assert named_model("power", "MB400") == "MB400"
    assert named_model("power", "Ward MB400") == "MB400"
    assert named_model("venturi", "NoSuchBurner") is None
    assert named_model("power", "NoSuchBurner") is None


def test_sizing_is_a_pure_leaf_module() -> None:
    mods = _imported_modules(SRC_DIR / "sizing.py")
    bad = _forbidden_imports(mods, FORBIDDEN_FOR_SIZING)
    assert bad == set(), f"sizing.py imports forbidden module(s): {sorted(bad)}"
    assert mods <= {
        "__future__",
        "functools",
        "importlib",
        "typing",
        "yaml",
    }
