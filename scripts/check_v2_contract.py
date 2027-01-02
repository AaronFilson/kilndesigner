"""AST migration & ``KilnSpec`` contract tracker for engine v2 (``design2`` -> ``v2``)."""

from __future__ import annotations

import argparse
import ast
import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

ROOT = Path(__file__).resolve().parents[1]
V2_SRC = ROOT / "core" / "src" / "kilndesigner" / "v2"
V2_TESTS = ROOT / "core" / "tests" / "v2"
SPEC_PATH = V2_SRC / "spec.py"

FieldCategory = Literal[
    "wired_in_v2_root",
    "metadata_or_provenance",
    "deprecated_or_unused",
    "future_candidate",
]

# Explicit classification for every *Spec field not read directly in v2/heat or
# v2/statics spec importers. Format: (ClassName, field_name) -> (category, rationale).
DOCUMENTED_UNWIRED_FIELDS: dict[tuple[str, str], tuple[FieldCategory, str]] = {
    # --- LayerSpec / LiningSpec ---
    ("LayerSpec", "construction"): (
        "wired_in_v2_root",
        "Read in v2/builder.py to preserve layer construction mode (brick/cast/fiber).",
    ),
    ("LiningSpec", "total_thickness"): (
        "wired_in_v2_root",
        "Read in v2/bom.py, bricks.py, builder.py, geometry.py, reference_cohort.py, resolve.py.",
    ),
    ("LiningSpec", "backing_part"): (
        "future_candidate",
        "Names the structural part backing a lining; ready for thermal-bridge/contact wiring.",
    ),
    # --- StateSpec (dampers / openings operating states) ---
    ("StateSpec", "stage"): (
        "future_candidate",
        "Firing-stage trigger for scheduled damper/spy-hole states.",
    ),
    ("StateSpec", "hours"): (
        "future_candidate",
        "Elapsed-time window [start, end] (s) for damper/opening state schedules.",
    ),
    ("StateSpec", "open_share"): (
        "future_candidate",
        "Fractional opening area during a firing state (planned dynamic draft control).",
    ),
    ("StateSpec", "says"): (
        "metadata_or_provenance",
        "Verbatim source annotation describing an opening/damper state.",
    ),
    # --- FloorStretchSpec ---
    ("FloorStretchSpec", "surface"): (
        "future_candidate",
        "Per-stretch floor finish (AST .surface hits in v2/root are unrelated objects).",
    ),
    # --- ChamberSpec ---
    ("ChamberSpec", "across"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py to orient regular-polygon cross-sections.",
    ),
    ("ChamberSpec", "written_length"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py and v2/resolve.py for stated nominal length fallback.",
    ),
    ("ChamberSpec", "written_width"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py and v2/resolve.py for stated nominal width fallback.",
    ),
    ("ChamberSpec", "written_diameter"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py and v2/resolve.py for stated nominal diameter fallback.",
    ),
    # --- WallSpec ---
    ("WallSpec", "runs"): (
        "wired_in_v2_root",
        "Read in v2/bom.py, bricks.py, and geometry.py for wall orientation (along/across).",
    ),
    ("WallSpec", "x_face"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py to position wall inner/outer X plane.",
    ),
    ("WallSpec", "y_face"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py to position wall inner/outer Y plane.",
    ),
    # --- FireboxSpec ---
    ("FireboxSpec", "shares"): (
        "future_candidate",
        "Shared-firebox topology link (heat/draft.py and zone.py .shares are draft objects).",
    ),
    ("FireboxSpec", "axis"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py and v2/resolve.py to orient firebox along/across axes.",
    ),
    ("FireboxSpec", "stoking_faces"): (
        "metadata_or_provenance",
        "Records which faces are stoked; informs ergonomics/plan annotations.",
    ),
    ("FireboxSpec", "grate_area"): (
        "future_candidate",
        "Primary grate free area (m^2) for air-flow resistance and wood-loading checks.",
    ),
    ("FireboxSpec", "bar_thickness"): (
        "future_candidate",
        "Grate bar width (m) for open-area ratio and thermal-stress checks.",
    ),
    ("FireboxSpec", "roof_z_springing"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py to set arched firebox wall top elevation.",
    ),
    ("FireboxSpec", "roof_z_crown"): (
        "deprecated_or_unused",
        "Folded into FireboxSpec.z_top during from_design() for arched firebox roofs.",
    ),
    # --- PostSpec / MovingSpec ---
    ("PostSpec", "in_part"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py and v2/resolve.py to bind support posts to host chamber.",
    ),
    ("MovingSpec", "moves"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py to associate moving cars/doors with their chambers.",
    ),
    ("MovingSpec", "runs_on"): (
        "future_candidate",
        "Track/rail/caster support type for rolling-car mechanics and BOM.",
    ),
    ("MovingSpec", "carriers"): (
        "future_candidate",
        "Count of wheels/rails/carriers supporting a movable kiln car or door.",
    ),
    # --- PatternSpec ---
    ("PatternSpec", "axis"): (
        "future_candidate",
        "Row/evenly pattern axis (v2/root .axis hits are fb.axis or dimension lines).",
    ),
    ("PatternSpec", "first"): (
        "future_candidate",
        "First member offset along pattern axis (statics/rigid.py .first is unrelated).",
    ),
    ("PatternSpec", "pitch"): (
        "future_candidate",
        "Center-to-center spacing for repeated openings, flues, or dampers.",
    ),
    ("PatternSpec", "follows"): (
        "future_candidate",
        "Reference part/edge a row pattern tracks (builder.py .follows is design lineage).",
    ),
    ("PatternSpec", "start"): (
        "future_candidate",
        "Start coordinate for evenly-spaced patterns.",
    ),
    ("PatternSpec", "end"): (
        "future_candidate",
        "End coordinate for evenly-spaced patterns.",
    ),
    ("PatternSpec", "radius_to"): (
        "metadata_or_provenance",
        "Qualifier recording whether ring radius measures to center or edge.",
    ),
    ("PatternSpec", "phase"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py as op.pattern.phase to rotate ring opening arrays.",
    ),
    ("PatternSpec", "phase_face"): (
        "metadata_or_provenance",
        "Named reference face for loop pattern angular/linear phase datum.",
    ),
    ("PatternSpec", "first_x"): (
        "future_candidate",
        "Grid pattern first X coordinate for repeated ports/flues.",
    ),
    ("PatternSpec", "first_y"): (
        "future_candidate",
        "Grid pattern first Y coordinate for repeated ports/flues.",
    ),
    ("PatternSpec", "pitch_x"): (
        "future_candidate",
        "Grid pattern X spacing for repeated ports/flues.",
    ),
    ("PatternSpec", "pitch_y"): (
        "future_candidate",
        "Grid pattern Y spacing for repeated ports/flues.",
    ),
    ("PatternSpec", "along_x"): (
        "future_candidate",
        "Grid pattern member count along X.",
    ),
    ("PatternSpec", "along_y"): (
        "future_candidate",
        "Grid pattern member count along Y.",
    ),
    ("PatternSpec", "around"): (
        "future_candidate",
        "Perimeter host referenced by loop patterns.",
    ),
    ("PatternSpec", "inset"): (
        "future_candidate",
        "Edge inset distance for loop patterns.",
    ),
    ("PatternSpec", "of"): (
        "future_candidate",
        "Paired target part referenced by between-patterns.",
    ),
    # --- MemberSpec / OpeningSpec ---
    ("MemberSpec", "bearing"): (
        "future_candidate",
        "Per-member lintel bearing (v2/root .bearing reads OpeningSpec.bearing, not MemberSpec).",
    ),
    ("OpeningSpec", "z_point"): (
        "wired_in_v2_root",
        "Read in v2/openings_hybrid.py to interpret z as sill vs head datum.",
    ),
    ("OpeningSpec", "behaviour"): (
        "metadata_or_provenance",
        "Qualitative opening behavior tag (fixed/removable/hinged/sliding).",
    ),
    ("OpeningSpec", "closure"): (
        "future_candidate",
        "Closure hardware/plug type for door, spy-hole, and damper loss modeling.",
    ),
    ("OpeningSpec", "serves"): (
        "metadata_or_provenance",
        "Documentary list of parts/functions served by an opening.",
    ),
    ("OpeningSpec", "run"): (
        "future_candidate",
        "Through-wall throat run length for non-orthogonal openings.",
    ),
    ("OpeningSpec", "head_rise"): (
        "future_candidate",
        "Arched opening head rise (m) for doorway voussoir/opening geometry.",
    ),
    ("OpeningSpec", "bearing"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py and v2/openings_hybrid.py for lintel bearing length.",
    ),
    ("OpeningSpec", "fill"): (
        "future_candidate",
        "Door/plug fill material (heat/firing.py .fill is a residual-fill method).",
    ),
    ("OpeningSpec", "head_ring"): (
        "future_candidate",
        "Arch/ring lining above an opening for detailed brick takeoff.",
    ),
    ("OpeningSpec", "bricking"): (
        "future_candidate",
        "Temporary brick-up lining specification for doorways during firing.",
    ),
    ("OpeningSpec", "reveals"): (
        "future_candidate",
        "Jamb/reveal lining specification for door-frame heat-loss and brick counts.",
    ),
    ("OpeningSpec", "leaf"): (
        "future_candidate",
        "Hinged/removable door leaf lining specification for thermal mass & BOM.",
    ),
    # --- BagWallSpec / FlueSpec / ChimneySpec ---
    ("BagWallSpec", "in_part"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py and v2/resolve.py to anchor bag wall to host chamber.",
    ),
    ("BagWallSpec", "runs"): (
        "wired_in_v2_root",
        "Read in v2/bom.py, bricks.py, and geometry.py for bag wall orientation.",
    ),
    ("FlueSpec", "axis"): (
        "future_candidate",
        "Flue flow-axis tag (v2/root .axis hits are fb.axis or SVG dimension lines).",
    ),
    ("ChimneySpec", "cap"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py to flag chimney rain-cap presence.",
    ),
    # --- RestraintSpec / ShellSpec ---
    ("RestraintSpec", "against"): (
        "metadata_or_provenance",
        "Records reacting structural member/abutment resisting restraint loads.",
    ),
    ("RestraintSpec", "z_levels"): (
        "future_candidate",
        "Elevation bands (z) of steel bands/tie-rods for buckstay bending checks.",
    ),
    ("ShellSpec", "covers"): (
        "future_candidate",
        "List of parts wrapped by a shell (helper KilnSpec.shells_covering exists).",
    ),
    ("ShellSpec", "casing"): (
        "metadata_or_provenance",
        "Descriptive casing material/type note (e.g. stainless wrap, steel sheet).",
    ),
    # --- SiteSpec ---
    ("SiteSpec", "coldest"): (
        "future_candidate",
        "Design worst-case cold ambient temperature (K) for peak-power sizing.",
    ),
    ("SiteSpec", "wood_species"): (
        "metadata_or_provenance",
        "Site default wood species label for provenance and wood-library lookup.",
    ),
    ("SiteSpec", "wood_moisture_basis"): (
        "metadata_or_provenance",
        "Moisture basis (wet/dry) qualifying SiteSpec.wood_moisture.",
    ),
    ("SiteSpec", "wood_library"): (
        "metadata_or_provenance",
        "Catalog identifier for site default wood property source.",
    ),
    # --- FuelSpec ---
    ("FuelSpec", "burns_in"): (
        "metadata_or_provenance",
        "Maps fuel record to target firebox/burner part names.",
    ),
    ("FuelSpec", "unit_mass"): (
        "future_candidate",
        "Mass per stoke/bundle/piece (kg) for stoking-cadence modeling.",
    ),
    ("FuelSpec", "grade"): (
        "metadata_or_provenance",
        "Commercial fuel grade qualifier (e.g. LP HD-5, #2 oil).",
    ),
    ("FuelSpec", "dryness"): (
        "metadata_or_provenance",
        "Qualitative dryness descriptor (e.g. seasoned, kiln-dried, green).",
    ),
    ("FuelSpec", "moisture_basis"): (
        "metadata_or_provenance",
        "Wet/dry basis qualifier for FuelSpec.moisture.",
    ),
    ("FuelSpec", "heating_value_volume"): (
        "future_candidate",
        "Volumetric heating value (J/m^3) for metered gas/liquid fuels.",
    ),
    ("FuelSpec", "heating_value_state"): (
        "metadata_or_provenance",
        "Reference state qualifier (STP/NTP) for FuelSpec.heating_value_volume.",
    ),
    ("FuelSpec", "composition_basis"): (
        "metadata_or_provenance",
        "Mass vs molar basis qualifier for FuelSpec.composition.",
    ),
    # --- BurnersSpec / OilDripSpec ---
    ("BurnersSpec", "burner_type"): (
        "wired_in_v2_root",
        "Read in v2/builder.py, hardware.py, and plans.py for burner selection.",
    ),
    ("OilDripSpec", "through"): (
        "metadata_or_provenance",
        "Names the port/opening through which oil drip feeds into the kiln.",
    ),
    ("OilDripSpec", "rate"): (
        "wired_in_v2_root",
        "Read in v2/reference_cohort.py and v2/report.py for oil-drip input power.",
    ),
    # --- StageSpec / SettingSpec / FuelUseSpec / FiringSpec ---
    ("StageSpec", "after"): (
        "future_candidate",
        "Predecessor stage link for multi-stage firing schedules.",
    ),
    ("StageSpec", "brings_up"): (
        "future_candidate",
        "Target zones heated during a named firing stage.",
    ),
    ("StageSpec", "duration"): (
        "future_candidate",
        "Planned stage duration in s (heat/ground.py .duration is soil penetration time).",
    ),
    ("SettingSpec", "shelves_per_layer"): (
        "future_candidate",
        "Furniture count per tier (schedule.py hit is on its own schedule dataclass).",
    ),
    ("SettingSpec", "shelf_layers"): (
        "future_candidate",
        "Number of shelf tiers (geometry/schedule hits are on their own dataclasses).",
    ),
    ("SettingSpec", "shelf_length"): (
        "future_candidate",
        "Kiln shelf length (m) for furniture thermal-mass and stacking checks.",
    ),
    ("SettingSpec", "shelf_width"): (
        "future_candidate",
        "Kiln shelf width (m) for furniture thermal-mass and stacking checks.",
    ),
    ("SettingSpec", "shelf_thickness"): (
        "future_candidate",
        "Kiln shelf thickness (m) for bending and thermal-mass calculations.",
    ),
    ("SettingSpec", "shelf_material"): (
        "future_candidate",
        "Kiln shelf material ID (cordierite/SiC) for cp and sagging limits.",
    ),
    ("SettingSpec", "ware_ratio"): (
        "future_candidate",
        "Ware-to-furniture mass ratio for refined thermal-load modeling.",
    ),
    ("FuelUseSpec", "amount"): (
        "future_candidate",
        "Measured mass of fuel consumed (kg) for benchmark calibration/reporting.",
    ),
    ("FuelUseSpec", "unit"): (
        "metadata_or_provenance",
        "Original reporting unit for fuel use (AST .unit hits in v2/root are unrelated).",
    ),
    ("FiringSpec", "atmosphere"): (
        "wired_in_v2_root",
        "Read in v2/builder.py, checks.py, and synthesize.py for redox/salt rules.",
    ),
    ("FiringSpec", "time_is"): (
        "metadata_or_provenance",
        "Qualifies whether FiringSpec.time is logged total, active firing, or target.",
    ),
    ("FiringSpec", "stages"): (
        "future_candidate",
        "Ordered multi-stage firing plan tuple for staged transient solvers.",
    ),
    ("FiringSpec", "fuel_uses"): (
        "future_candidate",
        "Logged fuel consumption records for cohort calibration and energy audits.",
    ),
    # --- CastableMixSpec family ---
    ("MixIngredientSpec", "price"): (
        "wired_in_v2_root",
        "Read in v2/builder.py and v2/castables.py for castable batch costing.",
    ),
    ("MixMeasuredSpec", "shrinkage"): (
        "wired_in_v2_root",
        "Read in v2/builder.py and v2/castables.py to override predicted shrinkage.",
    ),
    ("MixMeasuredSpec", "fired_to"): (
        "wired_in_v2_root",
        "Read in v2/builder.py and v2/castables.py to record test-bar firing temp.",
    ),
    ("CastableMixSpec", "ingredients"): (
        "wired_in_v2_root",
        "Read in v2/bom.py, builder.py, castables.py, and plans.py.",
    ),
    ("CastableMixSpec", "water"): (
        "wired_in_v2_root",
        "Read in v2/bom.py, builder.py, castables.py, and plans.py.",
    ),
    ("CastableMixSpec", "foam"): (
        "wired_in_v2_root",
        "Read in v2/builder.py and v2/castables.py for foamed-castable density.",
    ),
    # --- KilnSpec root ---
    ("KilnSpec", "mode"): (
        "wired_in_v2_root",
        "Read in v2/builder.py, dxf.py, openings_hybrid.py, plans.py, and report.py.",
    ),
    ("KilnSpec", "dampers"): (
        "wired_in_v2_root",
        "Read in v2/openings_hybrid.py for damper layout/draft analysis.",
    ),
    ("KilnSpec", "posts"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py to emit support-post geometry.",
    ),
    ("KilnSpec", "movings"): (
        "wired_in_v2_root",
        "Read in v2/geometry.py to emit moving car/door geometry.",
    ),
}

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


def _imports_v2_spec(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    return "kilndesigner.v2.spec" in text or "from kilndesigner.v2 import spec" in text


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
    root_files = [
        p
        for p in src_files
        if _area_for(p) == "v2/root" and p != SPEC_PATH and p.name != "__init__.py"
    ]
    heat_reads = scan_attr_reads(heat_files)
    statics_reads = scan_attr_reads(statics_files)
    root_reads = scan_attr_reads(root_files)
    spec_imports = {
        p.relative_to(ROOT).as_posix() for p in [*heat_files, *statics_files] if _imports_v2_spec(p)
    }
    root_spec_imports = {p.relative_to(ROOT).as_posix() for p in root_files if _imports_v2_spec(p)}

    spec_usage: dict[str, list[dict[str, Any]]] = {}
    field_classifications: dict[str, dict[str, Any]] = {}
    unclassified_fields: list[list[str]] = []
    all_fields = 0
    wired_in_spec_importers = 0
    wired_in_any_v2 = 0
    for cls_name, fields in spec_classes.items():
        rows: list[dict[str, Any]] = []
        for field_name in fields:
            all_fields += 1
            in_heat = sorted(f for f in heat_reads.get(field_name, ()) if f in spec_imports)
            in_statics = sorted(f for f in statics_reads.get(field_name, ()) if f in spec_imports)
            in_root = sorted(f for f in root_reads.get(field_name, ()) if f in root_spec_imports)
            if in_heat or in_statics:
                wired_in_spec_importers += 1
                wired_in_any_v2 += 1
            else:
                if in_root:
                    wired_in_any_v2 += 1
                entry = DOCUMENTED_UNWIRED_FIELDS.get((cls_name, field_name))
                if entry is None:
                    unclassified_fields.append([cls_name, field_name])
                else:
                    category, rationale = entry
                    field_classifications[f"{cls_name}.{field_name}"] = {
                        "category": category,
                        "rationale": rationale,
                        "root_spec_files": in_root,
                    }
            rows.append(
                {
                    "field": field_name,
                    "heat_spec_files": in_heat,
                    "statics_spec_files": in_statics,
                    "root_spec_files": in_root,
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
        "root_spec_files": sorted(root_spec_imports),
        "spec_total_fields": all_fields,
        "spec_wired_fields": wired_in_spec_importers,
        "all_v2_wired_fields": wired_in_any_v2,
        "field_classifications": field_classifications,
        "unclassified_fields": unclassified_fields,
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
    print(f"v2/root files importing v2.spec: {len(data['root_spec_files'])}")
    print(
        f"KilnSpec fields wired into heat/statics v2.spec adapters: "
        f"{data['spec_wired_fields']}/{data['spec_total_fields']}"
    )
    print(
        f"KilnSpec fields with reads in any v2.spec importer (heat/statics/root): "
        f"{data['all_v2_wired_fields']}/{data['spec_total_fields']}"
    )
    by_cat: dict[str, int] = defaultdict(int)
    for meta in data["field_classifications"].values():
        by_cat[meta["category"]] += 1
    cat_detail = ", ".join(f"{k}={v}" for k, v in sorted(by_cat.items()))
    print(f"Unwired heat/statics classifications: {cat_detail}")
    print(f"Unclassified fields: {len(data['unclassified_fields'])}")


def _print_by_file(data: dict[str, Any]) -> None:
    for area, files in data["by_area_file"].items():
        print(f"\n=== {area} ({len(files)} files) ===")
        for rel, items in files.items():
            print(f"  {rel} ({len(items)} refs):")
            for item in items:
                print(f"    L{item['line']:<4d} [{item['kind']}] {item['target']}")


def _print_spec_usage(data: dict[str, Any]) -> None:
    print(
        f"Spec fields wired (heat/statics): "
        f"{data['spec_wired_fields']}/{data['spec_total_fields']} "
        f"(heat/statics importers: {len(data['spec_importers'])}, "
        f"v2/root importers: {len(data['root_spec_files'])})"
    )
    print(
        f"Spec fields read in any v2.spec importer: "
        f"{data['all_v2_wired_fields']}/{data['spec_total_fields']} "
        f"(unclassified: {len(data['unclassified_fields'])})"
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
