"""Engine v2: heat and statics rebuilt from first principles (ADR 0017).

v2 computes and reports numbers, each with its working; it raises no error or warning on any kiln
until it works as a whole (ADR 0017, decision 3). The reference kilns validate it and are never
fitted (decision 4).
"""

from __future__ import annotations

from kilndesigner.v2.errors import NotModelledError
from kilndesigner.v2.report import V2HeatReport, V2Report, V2StaticsReport, design_spec
from kilndesigner.v2.spec import Band, KilnSpec, MissingField, from_design, load_spec

__all__ = [
    "Band",
    "KilnSpec",
    "MissingField",
    "NotModelledError",
    "V2HeatReport",
    "V2Report",
    "V2StaticsReport",
    "design_spec",
    "from_design",
    "load_spec",
]
