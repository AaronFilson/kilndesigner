"""Tests for side-by-side design comparison rows in ``kilndesigner.compare``."""

from __future__ import annotations

from pathlib import Path

from kilndesigner import load_design, parse_design
from kilndesigner.compare import COMPARED, comparison_rows
from kilndesigner.report import design_report

EXAMPLES = Path(__file__).parents[2] / "examples"


def test_compared_excludes_v1_hybrid_row() -> None:
    assert "Switch to burners at" not in COMPARED


def test_comparison_rows_covers_electric_gas_line_and_bom_variants() -> None:
    # Electric + BOM with unpriced item, and with all items priced
    electric = design_report(load_design(EXAMPLES / "electric-front-loader.yaml"))
    electric_rows = comparison_rows(electric)
    assert "Installed power" in electric_rows
    assert "Burner input" not in electric_rows
    assert "Propane supply keeps up" not in electric_rows
    assert electric_rows["Materials (priced)"].endswith(" + unpriced items")
    assert [k for k in COMPARED if k in electric_rows] == list(electric_rows)

    assert electric.bom is not None
    priced_only = electric.bom.model_copy(
        update={"lines": [line for line in electric.bom.lines if line.cost is not None]}
    )
    priced_rows = comparison_rows(electric.model_copy(update={"bom": priced_only}))
    assert "Materials (priced)" in priced_rows
    assert not priced_rows["Materials (priced)"].endswith(" + unpriced items")

    # Dual electric + propane + unpriced items in BOM
    hybrid = design_report(load_design(EXAMPLES / "pnw-hybrid-crossdraft.yaml"))
    hybrid_rows = comparison_rows(hybrid)
    assert "Installed power" in hybrid_rows
    assert "Burner input" in hybrid_rows
    assert hybrid_rows["Propane supply keeps up"] == "in 3 of 3 cases"
    assert hybrid_rows["Materials (priced)"].endswith(" + unpriced items")

    # Natural gas line (no supply cases) + no BOM
    ng_text = (
        (EXAMPLES / "gas-crossdraft.yaml")
        .read_text(encoding="utf-8")
        .replace("  gas:\n", "  gas:\n    fuel: natural_gas\n")
        .replace("type: cylinders\n      count: 4", "type: line\n      pressure: 0.3 psi")
    )
    ng_report = design_report(parse_design(ng_text)).model_copy(update={"bom": None})
    ng_rows = comparison_rows(ng_report)
    assert "Burner input" in ng_rows
    assert "Propane supply keeps up" not in ng_rows
    assert "Materials (priced)" not in ng_rows
    assert "Errors / warnings" in ng_rows
