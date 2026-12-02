"""Engine v2: heat and statics rebuilt from first principles (ADR 0017).

v2 computes and reports numbers, each with its working; it raises no error or warning on any kiln
until it works as a whole (ADR 0017, decision 3). The reference kilns validate it and are never
fitted (decision 4).
"""

from __future__ import annotations

from kilndesigner.v2.bom import BomItem, BomMaterialTotal, CastableItem, V2Bom, bom_from_spec
from kilndesigner.v2.builder import BuilderDraft, BuilderWallLayer, draft_from_spec, yaml_from_draft
from kilndesigner.v2.checks import V2CheckFinding, checks_from_report
from kilndesigner.v2.dxf import build_plan_dxf
from kilndesigner.v2.errors import NotModelledError, OutOfRangeError
from kilndesigner.v2.geometry import GeometryPreview, geometry_preview_from_spec
from kilndesigner.v2.hardware import (
    ElectricSizing,
    GasSupplySizing,
    SteelSizing,
    V2HardwareSizing,
    hardware_from_spec,
)
from kilndesigner.v2.heat.draft import TwoWayFlow, two_way_flow
from kilndesigner.v2.heat.from_spec import draft_path_from_spec, series_model_from_spec
from kilndesigner.v2.heat.setting import load_from_spec, loads_from_spec
from kilndesigner.v2.heat.stacked import VerticalSpread, stacked_model_from_spec, top_bottom_spread
from kilndesigner.v2.hot import FaceThermalProfile, hot_profiles
from kilndesigner.v2.plans import build_plan_html, build_plan_svg
from kilndesigner.v2.report import (
    V2_ENGINE_VERSION,
    V2HeatReport,
    V2Report,
    V2StaticsReport,
    design_spec,
    design_spec_with_firing,
    v2_build_key,
)
from kilndesigner.v2.spec import Band, KilnSpec, MissingField, from_design, load_spec
from kilndesigner.v2.statics.from_spec import statics_band_from_spec

__all__ = [
    "V2_ENGINE_VERSION",
    "Band",
    "BomItem",
    "BomMaterialTotal",
    "BuilderDraft",
    "BuilderWallLayer",
    "CastableItem",
    "ElectricSizing",
    "FaceThermalProfile",
    "GasSupplySizing",
    "GeometryPreview",
    "KilnSpec",
    "MissingField",
    "NotModelledError",
    "OutOfRangeError",
    "SteelSizing",
    "TwoWayFlow",
    "V2Bom",
    "V2CheckFinding",
    "V2HardwareSizing",
    "V2HeatReport",
    "V2Report",
    "V2StaticsReport",
    "VerticalSpread",
    "bom_from_spec",
    "build_plan_dxf",
    "build_plan_html",
    "build_plan_svg",
    "checks_from_report",
    "design_spec",
    "design_spec_with_firing",
    "draft_from_spec",
    "draft_path_from_spec",
    "from_design",
    "geometry_preview_from_spec",
    "hardware_from_spec",
    "hot_profiles",
    "load_from_spec",
    "load_spec",
    "loads_from_spec",
    "series_model_from_spec",
    "stacked_model_from_spec",
    "statics_band_from_spec",
    "top_bottom_spread",
    "two_way_flow",
    "v2_build_key",
    "yaml_from_draft",
]
