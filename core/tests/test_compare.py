"""Tests for side-by-side design comparison rows in ``kilndesigner.compare``."""

from __future__ import annotations

from pathlib import Path

from kilndesigner import load_design
from kilndesigner.compare import COMPARED, comparison_rows
from kilndesigner.report import design_report

EXAMPLES = Path(__file__).parents[2] / "examples"


def test_compared_excludes_v1_thermal_rows() -> None:
    assert COMPARED == ("Chamber volume", "Materials (priced)", "Errors / warnings")
    for retired in (
        "Heat loss at top",
        "Hottest outside face",
        "Installed power",
        "Burner input",
        "Propane supply keeps up",
        "Switch to burners at",
    ):
        assert retired not in COMPARED


def test_comparison_rows_covers_bom_variants_and_omits_thermal_rows() -> None:
    # BOM with unpriced item, and with all items priced
    electric = design_report(load_design(EXAMPLES / "electric-front-loader.yaml"))
    electric_rows = comparison_rows(electric)
    assert set(electric_rows) == {"Chamber volume", "Materials (priced)", "Errors / warnings"}
    assert electric_rows["Materials (priced)"].endswith(" + unpriced items")
    assert [k for k in COMPARED if k in electric_rows] == list(electric_rows)

    assert electric.bom is not None
    priced_only = electric.bom.model_copy(
        update={"lines": [line for line in electric.bom.lines if line.cost is not None]}
    )
    priced_rows = comparison_rows(electric.model_copy(update={"bom": priced_only}))
    assert "Materials (priced)" in priced_rows
    assert not priced_rows["Materials (priced)"].endswith(" + unpriced items")

    # No BOM
    gas = design_report(load_design(EXAMPLES / "gas-crossdraft.yaml"))
    gas_rows = comparison_rows(gas)
    assert set(gas_rows) == {"Chamber volume", "Materials (priced)", "Errors / warnings"}

    no_bom_rows = comparison_rows(gas.model_copy(update={"bom": None}))
    assert "Chamber volume" in no_bom_rows
    assert "Materials (priced)" not in no_bom_rows
    assert "Errors / warnings" in no_bom_rows
    assert [k for k in COMPARED if k in no_bom_rows] == list(no_bom_rows)
