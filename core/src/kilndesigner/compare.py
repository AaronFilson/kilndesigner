"""Designs side by side: the headline numbers of each design's report, in one order.

The numbers are the report's own, as it shows them; nothing here calculates. The command line's
``compare`` and the MCP server's ``compare_designs`` both set designs out with these rows.
"""

from __future__ import annotations

from kilndesigner.report import Report

COMPARED = (
    "Chamber volume",
    "Materials (priced)",
    "Errors / warnings",
)
"""The rows of a comparison, in the order they're shown."""


def comparison_rows(report: Report) -> dict[str, str]:
    """The headline numbers of a design, for comparing designs side by side."""
    rows = {
        "Chamber volume": report.chamber_volume,
    }
    if report.bom is not None:
        unpriced = any(line.cost is None for line in report.bom.lines)
        rows["Materials (priced)"] = f"${report.bom.total:,.0f}" + (
            " + unpriced items" if unpriced else ""
        )
    levels = [f.level for f in report.findings]
    rows["Errors / warnings"] = f"{levels.count('error')} / {levels.count('warning')}"
    return rows
