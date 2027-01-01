"""Tests for pure-``KilnSpec`` BOM, castables, engineering checks, and build plans."""

from __future__ import annotations

import ast
import json
import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.library import materials
from kilndesigner.v2 import (
    BomItem,
    BomMaterialTotal,
    CastableItem,
    V2Bom,
    V2CheckFinding,
    V2HeatReport,
    V2Report,
    V2StaticsReport,
    bom_from_spec,
    build_plan_html,
    build_plan_svg,
    checks_from_report,
    design_spec,
    geometry_preview_from_spec,
)
from kilndesigner.v2.bom import (
    BRICK_HEIGHT_M,
    BRICK_LENGTH_M,
    BRICK_VOLUME_M3,
    BRICK_WIDTH_M,
    FIBRE_ROLL_AREA_M2,
    WASTE_FACTOR,
    _arch_arc_length,  # pyright: ignore[reportPrivateUsage]
    _band_point,  # pyright: ignore[reportPrivateUsage]
    _castable_dry_density_kg_m3,  # pyright: ignore[reportPrivateUsage]
    _chimney_perimeter,  # pyright: ignore[reportPrivateUsage]
    _polygon_area,  # pyright: ignore[reportPrivateUsage]
)
from kilndesigner.v2.geometry import GeometryPreview, PlanChamberPreview
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    BagWallSpec,
    Band,
    ChamberSpec,
    ChimneySectionSpec,
    ChimneySpec,
    FireboxSpec,
    FiringSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    MissingField,
    RoofSpec,
    SpringingSpec,
    TargetSpec,
    WallSpec,
    load_spec,
)
from kilndesigner.working import Step

ALL_DESIGN2_FILES = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))
SRC_V2 = Path(__file__).resolve().parents[2] / "src" / "kilndesigner" / "v2"


def _b(val: float) -> Band:
    return Band(lo=val, hi=val, nominal=val)


def _empty_spec(**overrides: Any) -> KilnSpec:
    defaults: dict[str, Any] = {
        "id": "synthetic-kiln",
        "name": "Synthetic Kiln",
        "mode": "user",
        "climb": None,
        "chambers": (),
        "roofs": (),
        "walls": (),
        "fireboxes": (),
        "openings": (),
        "bag_walls": (),
        "flues": (),
        "chimneys": (),
        "dampers": (),
        "restraints": (),
        "fuels": (),
        "burners": (),
        "elements": (),
        "oil_drips": (),
        "firing": None,
        "missing": (),
        "site": None,
        "shells": (),
    }
    defaults.update(overrides)
    return KilnSpec(**defaults)


def _yaml_id(path: Path) -> str:
    return path.stem


@pytest.mark.parametrize("yaml_path", ALL_DESIGN2_FILES, ids=_yaml_id)
def test_bom_checks_plans_never_raise_on_all_85_design2_files(yaml_path: Path) -> None:
    spec = load_spec(yaml_path)
    preview = geometry_preview_from_spec(spec)
    bom = bom_from_spec(spec, preview=preview)
    assert isinstance(bom, V2Bom)

    bom_dict = bom.to_dict()
    assert json.dumps(bom_dict, allow_nan=False)
    assert bom.total_bricks >= 0
    assert bom.total_bricks_with_waste >= bom.total_bricks
    assert bom.total_volume_m3 >= 0.0
    assert bom.total_mass_kg >= 0.0

    report = design_spec(spec)
    checks = checks_from_report(spec, report, preview=preview)
    assert isinstance(checks, tuple)
    assert json.dumps([c.to_dict() for c in checks], allow_nan=False)

    svg = build_plan_svg(spec, preview=preview, bom=bom)
    assert 'viewBox="0 0 1200 820"' in svg
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")

    html_doc = build_plan_html(spec, report=report, preview=preview, bom=bom, checks=checks)
    assert "<!DOCTYPE html>" in html_doc
    assert "@media print" in html_doc
    assert "<svg " in html_doc


def test_bom_constants_and_isolation_from_v1_and_surfaces() -> None:
    assert pytest.approx(0.2286) == BRICK_LENGTH_M
    assert pytest.approx(0.1143) == BRICK_WIDTH_M
    assert pytest.approx(0.0635) == BRICK_HEIGHT_M
    assert pytest.approx(0.2286 * 0.1143 * 0.0635) == BRICK_VOLUME_M3
    assert pytest.approx(1.10) == WASTE_FACTOR
    assert pytest.approx(7.2 * 0.61) == FIBRE_ROLL_AREA_M2

    forbidden_prefixes = (
        "kilndesigner.model",
        "kilndesigner.build",
        "kilndesigner.results",
        "kilndesigner_cli",
        "kilndesigner_api",
        "kilndesigner_worker",
        "kilndesigner_mcp",
        "build123d",
        "duckdb",
        "pyarrow",
    )
    for mod_name in ("bom.py", "checks.py", "plans.py"):
        tree = ast.parse((SRC_V2 / mod_name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes)
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith(forbidden_prefixes)


def test_bom_masonry_fibre_castables_walls_bagwalls_chimneys() -> None:
    # Rectangular chamber with specific-face brick lining, floor lining, vault roof with
    # fibre + castable, separating wall, bag walls, and chimney.
    brick_layer = LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), "hot-face", None)
    fibre_layer = LayerSpec(
        "kaowool-blanket-8pcf", "kaowool-blanket-8pcf", None, _b(0.0508), "backup", None
    )
    cast_lib_layer = LayerSpec(
        "kast-o-lite-26-li-plus", "kast-o-lite-26-li-plus", None, _b(0.10), "ring", None
    )
    floor_layer = LayerSpec(
        "firebrick-medium-duty-smithfield",
        "firebrick-medium-duty-smithfield",
        None,
        _b(0.0635),
        "floor",
        None,
    )

    ch = ChamberSpec(
        name="main",
        plan="rectangle",
        length=_b(2.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=_b(1.0),
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(1.0),
        stations=(),
        floor_surface="firebrick",
        floor_thickness=_b(0.0635),
        floor_below=(),
        walls=(
            LiningSpec(
                "sides",
                ("left", "right"),
                _b(0.0),
                _b(1.0),
                _b(0.1651),
                (brick_layer, fibre_layer),
                None,
                None,
            ),
            LiningSpec(
                "ends", ("front", "back"), None, None, _b(0.1143), (brick_layer,), None, None
            ),
        ),
        within=(),
        holds=None,
        volume=None,
        floor_lining=LiningSpec(
            "floor", ("floor",), None, None, _b(0.0635), (floor_layer,), None, None
        ),
    )
    rf = RoofSpec(
        name="arch",
        over=("main",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("left", "left", _b(1.0)),),
        rise=_b(0.20),
        z_crown=_b(1.20),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(
            LiningSpec("ring", ("roof",), None, None, _b(0.10), (cast_lib_layer,), None, None),
        ),
        crosses=None,
    )
    sep_wall = WallSpec(
        name="divider",
        between=("main",),
        runs="across",
        thickness=_b(0.2286),
        lining=LiningSpec(
            "div",
            ("all",),
            None,
            None,
            _b(0.2286),
            (LayerSpec("dense", "firebrick-high-duty-jet-dp", None, None, None, None),),
            None,
            None,
        ),
    )
    bw_straight = BagWallSpec(
        name="bw1",
        in_part="main",
        thickness=_b(0.1143),
        height=_b(0.635),
        role="bag-wall",
        plan="straight",
        runs="across",
        x_from=_b(0.3),
        x_to=None,
        y_from=_b(-0.4),
        y_to=_b(0.4),
        material="firebrick-medium-duty-smithfield",
    )
    bw_ring = BagWallSpec(
        name="bw_ring",
        in_part="main",
        thickness=_b(0.1143),
        height=_b(0.5),
        plan="ring",
        radius=_b(0.3),
        material=None,
    )
    chm = ChimneySpec(
        name="stack",
        rises_from="main",
        stands_over=None,
        stands="beside",
        profile="straight",
        z_foot=_b(0.0),
        z_top=_b(3.0),
        height=_b(3.0),
        sections=(ChimneySectionSpec("base", None, "square", _b(0.3), _b(0.3), None, None, None),),
        walls=(
            LiningSpec(
                "brick",
                ("all",),
                None,
                None,
                _b(0.1143),
                (
                    LayerSpec(
                        "building-brick-common",
                        "building-brick-common",
                        None,
                        _b(0.1143),
                        None,
                        None,
                    ),
                ),
                None,
                None,
            ),
        ),
        x_centre=_b(2.5),
        y_centre=_b(0.0),
    )

    spec = _empty_spec(
        chambers=(ch,),
        roofs=(rf,),
        walls=(sep_wall,),
        bag_walls=(bw_straight, bw_ring),
        chimneys=(chm,),
    )
    bom = bom_from_spec(spec)
    assert isinstance(bom, V2Bom)
    assert bom.total_bricks > 0
    assert bom.total_bricks_with_waste == sum(it.bricks_with_waste for it in bom.items)
    assert bom.total_mass_kg > 0.0
    assert len(bom.totals_by_material) >= 4

    # Check masonry courses on vertical walls vs None on floor
    side_brick = next(it for it in bom.items if it.part == "main.walls.sides.layer[0]")
    assert side_brick.area_m2 == pytest.approx(4.0)  # (2.0 + 2.0) * 1.0
    assert side_brick.courses == math.ceil(1.0 / BRICK_HEIGHT_M)
    assert side_brick.net_bricks == math.ceil(side_brick.volume_m3 / BRICK_VOLUME_M3)
    assert side_brick.bricks_with_waste == math.ceil(side_brick.net_bricks * WASTE_FACTOR)

    floor_item = next(it for it in bom.items if it.part == "main.floor")
    assert floor_item.area_m2 == pytest.approx(2.0)
    assert floor_item.courses is None

    # Check fibre rolls
    fibre_item = next(it for it in bom.items if it.part == "main.walls.sides.layer[1]")
    assert fibre_item.fibre_rolls == math.ceil(4.0 / FIBRE_ROLL_AREA_M2)

    # Check castable batch sheet
    assert len(bom.castables) == 1
    cast = bom.castables[0]
    assert cast.part == "arch"
    assert cast.material == "kast-o-lite-26-li-plus"
    assert cast.bags_25kg == math.ceil(cast.dry_mass_kg / 25.0)
    assert cast.water_liters_lo == pytest.approx(0.15 * cast.dry_mass_kg)
    assert cast.water_liters_hi == pytest.approx(0.20 * cast.dry_mass_kg)

    # Check steps include fibre and castable summaries
    step_names = {s.name for s in bom.steps}
    assert "Standard brick allowance" in step_names
    assert "Ceramic fibre roll count" in step_names
    assert "Castable batch summary" in step_names

    # JSON round-trip check
    dumped = json.loads(json.dumps(bom.to_dict(), allow_nan=False))
    assert dumped["total_bricks_with_waste"] == bom.total_bricks_with_waste
    assert len(dumped["castables"]) == 1
    assert isinstance(bom.items[0], BomItem)
    assert isinstance(bom.totals_by_material[0], BomMaterialTotal)
    assert isinstance(bom.castables[0], CastableItem)


def test_bom_castable_mix_ingredients_and_fallbacks() -> None:
    @dataclass
    class _IngPart:
        ingredient: str

    @dataclass
    class _MixObj:
        id: str
        ingredients: tuple[_IngPart, ...]

    # Test 1: mix matching spec.castables dict + ingredient by name/id in layer.material
    mix_layer = LayerSpec("mulcoa-70 blend", None, "diy-hot-face", _b(0.05), "hot-face", None)
    ing_density_layer = LayerSpec("kyanite", None, "kyanite", _b(0.05), "patch", None)
    ing_nodens_layer = LayerSpec("perlite", None, "perlite", _b(0.05), "backup", None)
    unmapped_mix_layer = LayerSpec("mystery-mix", None, "custom-mix", _b(0.05), "backup", None)

    ch = ChamberSpec(
        name="c",
        plan="rectangle",
        length=_b(1.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=_b(1.0),
        stations=(),
        floor_surface="earth",
        floor_thickness=_b(0.05),
        floor_below=(),
        walls=(
            LiningSpec(
                "w1",
                ("all",),
                None,
                None,
                None,
                (mix_layer, ing_density_layer, ing_nodens_layer, unmapped_mix_layer),
                None,
                None,
            ),
        ),
        within=(),
        holds=None,
        volume=None,
    )

    @dataclass(frozen=True)
    class _SpecWithCastables:
        base: KilnSpec
        castables: Any

        def __getattr__(self, item: str) -> Any:
            return getattr(self.base, item)

    base_spec = _empty_spec(chambers=(ch,))
    wrapped_dict = _SpecWithCastables(
        base=base_spec,
        castables={
            "diy-hot-face": _MixObj(
                "diy-hot-face",
                (_IngPart("greenstripe"), _IngPart("secar-71"), _IngPart("not-in-lib")),
            )
        },
    )
    bom_dict = bom_from_spec(wrapped_dict)  # type: ignore[arg-type]
    assert len(bom_dict.castables) == 4
    c0 = bom_dict.castables[0]
    assert any("greenstripe" in s for s in c0.ingredients)
    assert any("secar-71" in s for s in c0.ingredients)
    assert any("mulcoa-70" in s for s in c0.ingredients)
    assert c0.dry_mass_kg == 0.0  # no library density for custom mix without material_required
    assert any(m.path.endswith(".castable_density") for m in bom_dict.missing)

    c1 = bom_dict.castables[1]
    assert c1.dry_mass_kg > 0.0  # resolved from ingredients()["kyanite"].density

    # Sequence form of spec.castables + material without material_required density helper
    wrapped_seq = _SpecWithCastables(
        base=base_spec,
        castables=[_MixObj("diy-hot-face", (_IngPart("perlite"),))],
    )
    bom_seq = bom_from_spec(wrapped_seq)  # type: ignore[arg-type]
    assert any("perlite" in s for s in bom_seq.castables[0].ingredients)
    assert _castable_dry_density_kg_m3(materials()["ifb-k23"]) == pytest.approx(513.0)


def test_bom_roof_variants_and_missing_geometry_branches() -> None:
    # Roof variants: dome, catenary vault along, pointed vault, open with cover_share, flat cover
    # Plus missing geometries for chamber, wall, bag_wall, chimney, and layer thickness.
    ch_ok = ChamberSpec(
        name="ok",
        plan="circle",
        length=None,
        width=None,
        diameter=_b(1.2),
        sides=None,
        x_from=None,
        x_centre=_b(0.0),
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(1.0),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(
            LiningSpec(
                "w",
                ("unknown_face",),
                None,
                None,
                None,
                (
                    LayerSpec("ifb-k23", None, None, _b(0.1143), None, None),
                    LayerSpec("ifb-k23", None, None, None, None, None),
                ),
                None,
                None,
            ),
        ),
        within=(),
        holds=None,
        volume=None,
        floor_lining=LiningSpec("fl", ("floor",), None, None, None, (), None, None),
    )
    ch_no_geom = ChamberSpec(
        name="no_geom",
        plan="rectangle",
        length=None,
        width=None,
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
    )
    ch_no_height = ChamberSpec(
        name="no_h",
        plan="rectangle",
        length=_b(1.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(2.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(LiningSpec("w_no_h", ("all",), None, None, _b(0.11), (), None, None),),
        within=(),
        holds=None,
        volume=None,
    )

    ch_vaulted = ChamberSpec(
        name="vch",
        plan="rectangle",
        length=_b(1.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(4.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=_b(1.0),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(
            LiningSpec("w_unk", ("custom_face",), None, None, _b(0.11), (), None, None),
            LiningSpec("w_mixface", ("front", "other"), None, None, _b(0.11), (), None, None),
        ),
        within=(),
        holds=None,
        volume=None,
    )

    rf_dome = RoofSpec(
        name="dome_rf",
        over=("ok",),
        form="dome",
        floor_of=None,
        profile="circular-segment",
        spans=None,
        springings=(SpringingSpec("s", None, _b(1.0)),),
        rise=_b(0.3),
        z_crown=_b(1.3),
        x_crown=None,
        cover_thickness=_b(0.1143),
        cover_share=None,
        linings=(),
        crosses=None,
    )
    rf_cat = RoofSpec(
        name="cat_rf",
        over=("vch",),
        form="vault",
        floor_of=None,
        profile="catenary",
        spans="along",
        springings=(SpringingSpec("s", None, _b(1.0)),),
        rise=_b(0.6),
        z_crown=_b(1.6),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(
            LiningSpec(
                "l1",
                ("roof",),
                None,
                None,
                _b(0.1),
                (LayerSpec("ifb-jm26", "ifb-jm26", None, _b(0.1), None, None),),
                None,
                None,
            ),
            LiningSpec(
                "l2",
                ("roof",),
                None,
                None,
                _b(0.05),
                (
                    LayerSpec(
                        "kaowool-blanket-6pcf", "kaowool-blanket-6pcf", None, _b(0.05), None, None
                    ),
                ),
                None,
                None,
            ),
        ),
        crosses=None,
    )
    rf_pointed = RoofSpec(
        name="pt_rf",
        over=("vch",),
        form="vault",
        floor_of=None,
        profile="pointed",
        spans="across",
        springings=(SpringingSpec("s", None, _b(1.0)),),
        rise=_b(0.7),
        z_crown=_b(1.7),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(LiningSpec("l", ("roof",), None, None, _b(0.1), (), None, None),),
        crosses=None,
    )
    rf_stilted = RoofSpec(
        name="st_rf",
        over=("vch",),
        form="vault",
        floor_of=None,
        profile="stilted",
        spans="across",
        springings=(SpringingSpec("s", None, _b(1.0)),),
        rise=_b(0.7),
        z_crown=_b(1.7),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    rf_dome_norise = RoofSpec(
        name="dome_nr",
        over=("ok",),
        form="dome",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=_b(0.1),
        cover_share=None,
        linings=(),
        crosses=None,
    )
    rf_parabolic = RoofSpec(
        name="para_rf",
        over=("vch",),
        form="vault",
        floor_of=None,
        profile="parabolic",
        spans="across",
        springings=(SpringingSpec("s", None, _b(1.0)),),
        rise=_b(0.75),
        z_crown=_b(1.75),
        x_crown=None,
        cover_thickness=_b(0.1),
        cover_share=None,
        linings=(),
        crosses=None,
    )
    rf_vault_norise = RoofSpec(
        name="vnr_rf",
        over=("vch",),
        form="vault",
        floor_of=None,
        profile=None,
        spans="along",
        springings=(),
        rise=None,
        z_crown=_b(1.0),
        x_crown=None,
        cover_thickness=_b(0.1),
        cover_share=None,
        linings=(),
        crosses=None,
    )
    rf_open_partial = RoofSpec(
        name="open_partial",
        over=("vch",),
        form="open",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=_b(0.05),
        cover_share=_b(0.5),
        linings=(),
        crosses=None,
    )
    rf_open_bare = RoofSpec(
        name="open_bare",
        over=("vch",),
        form="open",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    rf_missing = RoofSpec(
        name="miss_rf",
        over=("no_geom",),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=_b(0.1),
        cover_share=None,
        linings=(),
        crosses=None,
    )

    wall_xy = WallSpec(
        name="w_xy",
        between=(),
        runs=None,
        thickness=_b(0.1143),
        lining=LiningSpec("l", ("all",), _b(0.0), _b(0.8), _b(0.1143), (), None, None),
        x_from=_b(0.0),
        x_to=_b(1.0),
        y_from=_b(0.0),
        y_to=_b(0.0),
    )
    wall_along = WallSpec(
        name="w_along",
        between=("unknown_ch", "ok"),
        runs="along",
        thickness=_b(0.1143),
        lining=LiningSpec("l", ("all",), None, None, _b(0.1143), (), None, None),
    )
    wall_zero_xy = WallSpec(
        name="w_zero",
        between=("ok",),
        runs=None,
        thickness=_b(0.1143),
        lining=LiningSpec("l", ("all",), None, None, _b(0.1143), (), None, None),
        x_from=_b(0.0),
        x_to=_b(0.0),
        y_from=_b(0.0),
        y_to=_b(0.0),
    )
    wall_x_only = WallSpec(
        name="w_x",
        between=("no_h", "ok"),
        runs=None,
        thickness=_b(0.1143),
        lining=LiningSpec("l", ("all",), None, None, _b(0.1143), (), None, None),
        x_from=_b(0.0),
        x_to=_b(1.0),
    )
    wall_y_only = WallSpec(
        name="w_y",
        between=("vch",),
        runs=None,
        thickness=_b(0.1143),
        lining=LiningSpec("l", ("all",), None, None, _b(0.1143), (), None, None),
        y_from=_b(0.0),
        y_to=_b(1.0),
    )
    wall_between_noruns = WallSpec(
        name="w_bnr",
        between=("vch",),
        runs=None,
        thickness=_b(0.1143),
        lining=LiningSpec("l", ("all",), None, None, _b(0.1143), (), None, None),
    )
    wall_missing = WallSpec(
        name="w_miss",
        between=("no_geom",),
        runs=None,
        thickness=None,
        lining=LiningSpec("l", ("all",), None, None, None, (), None, None),
    )
    bw_missing = BagWallSpec(name="bw_miss", in_part=None, thickness=None, height=None)
    bw_across_nothick = BagWallSpec(
        name="bw_ac",
        in_part="vch",
        thickness=None,
        height=None,
        runs="across",
        x_from=_b(4.1),
        x_to=_b(4.2),
        y_from=_b(-0.4),
        y_to=_b(0.4),
        z_foot=_b(0.0),
        z_top=_b(0.5),
    )
    bw_along_nothick = BagWallSpec(
        name="bw_al",
        in_part="vch",
        thickness=None,
        height=_b(0.5),
        runs="along",
        x_from=_b(4.1),
        x_to=_b(4.8),
        y_from=_b(0.1),
        y_to=_b(0.2),
    )
    bw_noruns = BagWallSpec(
        name="bw_nr",
        in_part="vch",
        thickness=_b(0.1),
        height=_b(0.5),
        runs=None,
        x_from=_b(4.1),
        x_to=_b(4.8),
        y_from=_b(0.1),
        y_to=_b(0.2),
    )
    chm_circle = ChimneySpec(
        name="chm_c",
        rises_from=None,
        stands_over=None,
        stands=None,
        profile=None,
        z_foot=_b(0.0),
        z_top=_b(2.0),
        height=_b(2.0),
        sections=(ChimneySectionSpec("s", None, "circle", None, None, _b(0.25), None, None),),
        walls=(LiningSpec("w", ("all",), None, None, _b(0.1), (), None, None),),
    )
    chm_w_only = ChimneySpec(
        name="chm_w",
        rises_from=None,
        stands_over=None,
        stands=None,
        profile=None,
        z_foot=_b(0.0),
        z_top=_b(2.0),
        height=_b(2.0),
        sections=(ChimneySectionSpec("s", None, "square", _b(0.3), None, None, None, None),),
        walls=(LiningSpec("w", ("all",), None, None, _b(0.1), (), None, None),),
    )
    chm_d_only = ChimneySpec(
        name="chm_d",
        rises_from=None,
        stands_over=None,
        stands=None,
        profile=None,
        z_foot=_b(0.0),
        z_top=_b(2.0),
        height=_b(2.0),
        sections=(ChimneySectionSpec("s", None, "square", None, _b(0.3), None, None, None),),
        walls=(LiningSpec("w", ("all",), None, None, _b(0.1), (), None, None),),
    )
    chm_missing = ChimneySpec(
        name="chm_miss",
        rises_from=None,
        stands_over=None,
        stands=None,
        profile=None,
        z_foot=None,
        z_top=None,
        height=None,
        sections=(),
        walls=(LiningSpec("w", ("all",), None, None, _b(0.1), (), None, None),),
    )
    chm_empty_walls = ChimneySpec(
        name="chm_empty",
        rises_from=None,
        stands_over=None,
        stands=None,
        profile=None,
        z_foot=None,
        z_top=None,
        height=None,
        sections=(),
        walls=(),
    )

    spec = _empty_spec(
        chambers=(ch_ok, ch_no_geom, ch_no_height, ch_vaulted),
        roofs=(
            rf_dome,
            rf_dome_norise,
            rf_cat,
            rf_pointed,
            rf_stilted,
            rf_parabolic,
            rf_vault_norise,
            rf_open_partial,
            rf_open_bare,
            rf_missing,
        ),
        walls=(
            wall_xy,
            wall_along,
            wall_zero_xy,
            wall_x_only,
            wall_y_only,
            wall_between_noruns,
            wall_missing,
        ),
        bag_walls=(bw_missing, bw_across_nothick, bw_along_nothick, bw_noruns),
        chimneys=(chm_circle, chm_w_only, chm_d_only, chm_missing, chm_empty_walls),
        missing=(MissingField("seed", "from spec"), MissingField("seed", "from spec")),
    )
    bom = bom_from_spec(spec)
    miss_paths = {m.path for m in bom.missing}
    assert "seed" in miss_paths
    assert "no_geom.geometry" in miss_paths
    assert "no_h.w_no_h.height" in miss_paths
    assert "ok.walls.w.layers[1].thickness" in miss_paths
    assert "ok.floor.thickness" in miss_paths
    assert "miss_rf.area" in miss_paths
    assert "w_miss.geometry" in miss_paths
    assert "bw_miss.geometry" in miss_paths
    assert "chm_miss.geometry" in miss_paths

    parts = {it.part for it in bom.items}
    assert "dome_rf" in parts
    assert "cat_rf.l1" in parts
    assert "cat_rf.l2" in parts
    assert "pt_rf" in parts
    assert "open_partial" in parts
    assert "open_bare" not in parts
    assert "w_xy" in parts
    assert "w_along" in parts
    assert "chm_c.walls.w" in parts

    # Direct helper edge cases + single-chamber implicit roof + degenerate floor + bag_wall
    assert _band_point(None) is None
    assert _band_point(Band(1.0, math.inf, None)) is None
    assert _band_point(Band(1.0, 3.0, None)) == pytest.approx(2.0)
    assert _polygon_area([(0.0, 0.0), (1.0, 0.0)]) == 0.0
    assert _chimney_perimeter(None) is None
    assert _arch_arc_length(0.0, 0.2, None) == 0.0
    assert _arch_arc_length(1.0, 0.0, None) == pytest.approx(1.0)
    assert _arch_arc_length(1.0, 0.7, "stilted") > 1.0

    single_ch = ChamberSpec(
        name="solo",
        plan="rectangle",
        length=_b(1.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=_b(1.0),
        stations=(),
        floor_surface=None,
        floor_thickness=_b(0.1),
        floor_below=(),
        walls=(),
        within=(),
        holds=None,
        volume=None,
        floor_lining=LiningSpec("fl", ("floor",), None, None, _b(0.1), (), None, None),
    )
    single_rf = RoofSpec(
        name="solo_rf",
        over=(),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=_b(1.0),
        x_crown=None,
        cover_thickness=_b(0.1),
        cover_share=None,
        linings=(),
        crosses=None,
    )
    solo_spec = _empty_spec(
        chambers=(single_ch,),
        roofs=(single_rf,),
        bag_walls=(
            BagWallSpec(
                name="bw_y",
                in_part=None,
                thickness=_b(0.1),
                height=_b(0.5),
                y_from=_b(0.0),
                y_to=_b(0.8),
            ),
        ),
    )
    empty_prev = GeometryPreview(
        id="solo",
        name="solo",
        chambers=(
            PlanChamberPreview(
                name="solo",
                plan="rectangle",
                x_min=0.0,
                x_max=0.0,
                y_min=0.0,
                y_max=1.0,
                z_floor=0.0,
                z_top=1.0,
                width_m=1.0,
                length_m=0.0,
                diameter_m=None,
                sides=None,
                polygon=(),
                wall_layers=(),
            ),
        ),
    )
    solo_bom = bom_from_spec(solo_spec, preview=empty_prev)
    assert any(m.path == "solo.floor.area" for m in solo_bom.missing)
    assert any(it.part == "bw_y" for it in solo_bom.items)
    # Also test floor_thickness branch (floor_lining=None) with degenerate polygon
    solo_spec_nothick = _empty_spec(
        chambers=(
            ChamberSpec(
                name="solo",
                plan="rectangle",
                length=_b(1.0),
                width=_b(1.0),
                diameter=None,
                sides=None,
                x_from=_b(0.0),
                x_centre=None,
                y_centre=None,
                z_floor=_b(0.0),
                z_top=_b(1.0),
                stations=(),
                floor_surface=None,
                floor_thickness=_b(0.1),
                floor_below=(),
                walls=(),
                within=(),
                holds=None,
                volume=None,
            ),
        ),
        roofs=(single_rf,),
    )
    solo_bom2 = bom_from_spec(solo_spec_nothick, preview=empty_prev)
    assert solo_bom2.items == ()
    # Implicit single chamber roof with valid chamber preview
    assert any(
        it.part == "solo_rf"
        for it in bom_from_spec(_empty_spec(chambers=(single_ch,), roofs=(single_rf,))).items
    )
    # Also cover roof with linings=[] and cover_thickness=None -> no roof item
    rf_empty_lin = RoofSpec(
        name="empty_rf",
        over=("solo",),
        form="flat",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=_b(1.0),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    assert not any(
        it.part == "empty_rf"
        for it in bom_from_spec(_empty_spec(chambers=(single_ch,), roofs=(rf_empty_lin,))).items
    )
    # Also cover roof with zero run_len (degenerate chamber polygon with length_m=0)
    rf_vault_deg = RoofSpec(
        name="v_deg",
        over=("solo",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("s", None, _b(1.0)),),
        rise=_b(0.2),
        z_crown=_b(1.2),
        x_crown=None,
        cover_thickness=_b(0.1),
        cover_share=None,
        linings=(),
        crosses=None,
    )
    assert any(
        m.path == "v_deg.area"
        for m in bom_from_spec(
            _empty_spec(chambers=(single_ch,), roofs=(rf_vault_deg,)), preview=empty_prev
        ).missing
    )


def test_checks_from_report_covers_all_rules_and_severities() -> None:
    hot_exceed = LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), "hot-face", None)
    backup_ok = LayerSpec(
        "kaowool-blanket-8pcf", "kaowool-blanket-8pcf", None, _b(0.05), "backup", None
    )
    margin_mat = LayerSpec(
        "ifb-jm28", "ifb-jm28", None, _b(0.1143), "ring", None
    )  # max_service 1540C = 1813.15 K
    no_max_mat = LayerSpec(
        "building-brick-common", "building-brick-common", None, _b(0.1143), "floor", None
    )

    ch = ChamberSpec(
        name="ch",
        plan="rectangle",
        length=_b(2.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=None,
        z_floor=_b(0.0),
        z_top=_b(1.0),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(
            LiningSpec("w", ("all",), None, None, _b(0.1643), (hot_exceed, backup_ok), None, None),
        ),
        within=(),
        holds=None,
        volume=None,
        floor_lining=LiningSpec(
            "fl", ("floor",), None, None, _b(0.1143), (no_max_mat,), None, None
        ),
    )
    rf_flat = RoofSpec(
        name="flat_arch",
        over=("ch",),
        form="vault",
        floor_of=None,
        profile="circular-segment",
        spans="across",
        springings=(SpringingSpec("s", None, _b(1.0)),),
        rise=_b(0.05),  # 0.05 / 1.0 = 0.05 < 0.08 -> ARCH_FLAT_THRUST
        z_crown=_b(1.05),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(LiningSpec("r", ("roof",), None, None, _b(0.1143), (margin_mat,), None, None),),
        crosses=None,
    )
    rf_steep = RoofSpec(
        name="steep_arch",
        over=("ch",),
        form="vault",
        floor_of=None,
        profile="catenary",
        spans="across",
        springings=(SpringingSpec("s", None, _b(1.0)),),
        rise=_b(0.80),  # 0.80 / 1.0 = 0.80 > 0.55 -> ARCH_STEEP
        z_crown=_b(1.80),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    spec = _empty_spec(chambers=(ch,), roofs=(rf_flat, rf_steep))

    # Target = 1780 K: exceeds ifb-k23 (1533.15 K) and is within 50 K of ifb-jm28 (1813.15 K)
    # Backup kaowool-blanket-8pcf (1366 K) must NOT trigger a false-positive error!
    report_err = V2Report(
        id=spec.id,
        name=spec.name,
        mode=spec.mode,
        statics=V2StaticsReport(kind="sprung arch", stands={"cold": True, "hot": False}),
        heat=V2HeatReport(
            kind="gas",
            completed=False,
            message="timed out",
            numbers={"target_temperature": 1780.0},
            units={"target_temperature": "K"},
        ),
        missing=tuple(MissingField(f"p{i}", "missing") for i in range(7)),
    )

    findings = checks_from_report(spec, report_err)
    assert all(isinstance(f, V2CheckFinding) for f in findings)
    codes = {f.code: f for f in findings}
    assert codes["STATICS_FAIL"].severity == "error"
    assert codes["SERVICE_TEMP_EXCEEDED"].severity == "error"
    assert "ifb-k23" in codes["SERVICE_TEMP_EXCEEDED"].title
    assert "kaowool" not in " ".join(f.title for f in findings)
    assert codes["SERVICE_TEMP_MARGIN"].severity == "warning"
    assert "ifb-jm28" in codes["SERVICE_TEMP_MARGIN"].title
    assert codes["ARCH_FLAT_THRUST"].severity == "warning"
    assert codes["ARCH_STEEP"].severity == "warning"
    assert codes["HEAT_INCOMPLETE"].severity == "warning"
    assert codes["MISSING_INPUTS"].severity == "info"
    assert "+2 more" in codes["MISSING_INPUTS"].detail

    payload = json.loads(json.dumps([f.to_dict() for f in findings], allow_nan=False))
    assert isinstance(payload, list)
    assert len(payload) == len(findings)

    # Unmodelled statics + unmodelled heat case + backup-only linings
    spec_backup_only = _empty_spec(
        chambers=(
            ChamberSpec(
                name="cb",
                plan="rectangle",
                length=_b(1.0),
                width=_b(1.0),
                diameter=None,
                sides=None,
                x_from=_b(0.0),
                x_centre=None,
                y_centre=None,
                z_floor=_b(0.0),
                z_top=_b(1.0),
                stations=(),
                floor_surface=None,
                floor_thickness=None,
                floor_below=(),
                walls=(LiningSpec("wb", ("all",), None, None, _b(0.05), (backup_ok,), None, None),),
                within=(),
                holds=None,
                volume=None,
            ),
        ),
        roofs=(
            RoofSpec(
                name="rb",
                over=("cb",),
                form="flat",
                floor_of=None,
                profile=None,
                spans=None,
                springings=(),
                rise=None,
                z_crown=_b(1.0),
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(
                    LiningSpec("rl", ("roof",), None, None, _b(0.05), (backup_ok,), None, None),
                ),
                crosses=None,
            ),
        ),
    )
    report_none = V2Report(
        id=spec.id,
        name=spec.name,
        mode=spec.mode,
        statics=None,
        heat=V2HeatReport(
            kind="gas",
            completed=True,
            message="ok",
            numbers={"target_temperature": 1780.0},
            units={"target_temperature": "K"},
        ),
        missing=(),
    )
    findings_none = checks_from_report(spec_backup_only, report_none)
    assert [f.code for f in findings_none] == ["STATICS_UNMODELLED"]

    # Safe temperature margin + empty lining + library=None material resolution + unknown material
    spec_safe = _empty_spec(
        chambers=(
            ChamberSpec(
                name="cs",
                plan="rectangle",
                length=_b(1.0),
                width=_b(1.0),
                diameter=None,
                sides=None,
                x_from=_b(0.0),
                x_centre=None,
                y_centre=None,
                z_floor=_b(0.0),
                z_top=_b(1.0),
                stations=(),
                floor_surface=None,
                floor_thickness=None,
                floor_below=(),
                walls=(
                    LiningSpec("w_empty", ("all",), None, None, None, (), None, None),
                    LiningSpec(
                        "w_mat",
                        ("all",),
                        None,
                        None,
                        _b(0.1),
                        (LayerSpec("ifb-k23", None, None, _b(0.1), None, None),),
                        None,
                        None,
                    ),
                    LiningSpec(
                        "w_unk",
                        ("all",),
                        None,
                        None,
                        _b(0.1),
                        (LayerSpec("unlisted-brick", None, None, _b(0.1), None, None),),
                        None,
                        None,
                    ),
                ),
                within=(),
                holds=None,
                volume=None,
            ),
        ),
        roofs=(
            RoofSpec(
                name="rs",
                over=("cs",),
                form="flat",
                floor_of=None,
                profile=None,
                spans=None,
                springings=(),
                rise=None,
                z_crown=_b(1.0),
                x_crown=None,
                cover_thickness=None,
                cover_share=None,
                linings=(
                    LiningSpec("r_empty", ("roof",), None, None, None, (), None, None),
                    LiningSpec(
                        "r_mat",
                        ("roof",),
                        None,
                        None,
                        _b(0.1),
                        (LayerSpec("ifb-k23", None, None, _b(0.1), None, None),),
                        None,
                        None,
                    ),
                ),
                crosses=None,
            ),
        ),
    )
    report_safe = V2Report(
        id="safe",
        name="safe",
        mode="user",
        statics=V2StaticsReport(kind="flat", stands={"cold": True}),
        heat=V2HeatReport(
            kind="electric",
            completed=True,
            message="ok",
            numbers={"target_temperature": 1100.0},
            units={"target_temperature": "K"},
        ),
        missing=(),
    )
    assert checks_from_report(spec_safe, report_safe) == ()

    report_unmod = V2Report(
        id=spec.id,
        name=spec.name,
        mode=spec.mode,
        statics=V2StaticsReport(
            kind="arch",
            stands={"cold": None},
            missing=(MissingField("statics.arch", "missing brick"),),
        ),
        heat=None,
        missing=(MissingField("heat", "not modelled"),),
    )
    findings_unmod = checks_from_report(spec, report_unmod)
    codes_none = {f.code: f for f in findings_unmod}
    assert codes_none["STATICS_UNMODELLED"].severity == "info"
    assert "missing brick" in codes_none["STATICS_UNMODELLED"].detail
    assert codes_none["HEAT_UNMODELLED"].severity == "info"
    assert codes_none["MISSING_INPUTS"].metric == "missing=1"


def test_plans_svg_and_html_escaping_overflow_and_empty_spec() -> None:
    # 1. Empty spec produces valid SVG & HTML with clean placeholders
    empty = _empty_spec(id="empty-1", name="Empty Kiln")
    empty_svg = build_plan_svg(empty)
    assert 'viewBox="0 0 1200 820"' in empty_svg
    assert "No plan geometry available" in empty_svg
    assert "No section geometry available" in empty_svg
    assert "No resolved dimensions" in empty_svg
    assert "No quantified lining layers" in empty_svg
    ET.fromstring(empty_svg)

    empty_html = build_plan_html(empty)
    assert "<!DOCTYPE html>" in empty_html
    assert "No lining layers quantified for BOM." in empty_html
    assert "No castable layers in this design." in empty_html

    # 2. XSS / escaping + many items/dimensions + circle chamber + firebox + bag wall + chimney
    xss_name = '<script>alert("xss")</script> & "Kiln\'s"'
    layers = tuple(
        LayerSpec("ifb-k23", "ifb-k23", None, _b(0.05), f"layer-{i}", None) for i in range(12)
    )
    ch = ChamberSpec(
        name="ch_<1>",
        plan="circle",
        length=None,
        width=None,
        diameter=_b(1.2),
        sides=None,
        x_from=None,
        x_centre=_b(0.0),
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(1.2),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(LiningSpec("wall", ("all",), None, None, _b(0.6), layers, None, None),),
        within=(),
        holds=None,
        volume=None,
    )
    rf = RoofSpec(
        name="dome<rf>",
        over=("ch_<1>",),
        form="dome",
        floor_of=None,
        profile="circular-segment",
        spans=None,
        springings=(SpringingSpec("s", None, _b(1.2)),),
        rise=_b(0.3),
        z_crown=_b(1.5),
        x_crown=None,
        cover_thickness=_b(0.1),
        cover_share=None,
        linings=(),
        crosses=None,
    )
    fb = FireboxSpec(
        name="fb<1>",
        fires=("ch_<1>",),
        role="main",
        lies="outside",
        within=None,
        shares=(),
        axis="along",
        stoking_faces=(),
        length=_b(0.5),
        width=_b(0.4),
        diameter=None,
        height=_b(0.5),
        x_from=_b(-1.2),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(0.5),
        grate_z=None,
        grate_area=None,
        bar_thickness=None,
        walls=(),
    )
    bw = BagWallSpec(
        name="bw<1>",
        in_part="ch_<1>",
        thickness=_b(0.1),
        height=_b(0.6),
        plan="straight",
        runs="across",
        x_from=_b(-0.4),
        x_to=None,
        y_from=_b(-0.3),
        y_to=_b(0.3),
        z_foot=_b(0.0),
        z_top=_b(0.6),
        material="firebrick-medium-duty-smithfield",
    )
    chm = ChimneySpec(
        name="stack<1>",
        rises_from="ch_<1>",
        stands_over=None,
        stands="beside",
        profile="straight",
        z_foot=_b(0.0),
        z_top=_b(3.0),
        height=_b(3.0),
        sections=(ChimneySectionSpec("s0", None, "circle", None, None, _b(0.3), None, None),),
        walls=(),
        x_centre=_b(1.8),
        y_centre=_b(0.0),
    )
    spec_rich = _empty_spec(
        id="xss&id",
        name=xss_name,
        chambers=(ch,),
        roofs=(rf,),
        fireboxes=(fb,),
        bag_walls=(bw,),
        chimneys=(chm,),
        firing=FiringSpec(
            draft_kinds=("updraft",),
            atmosphere="oxidation",
            time=_b(28800.0),
            time_is=None,
            targets=(TargetSpec("top", "ch_<1>", "6", None, True),),
            stages=(),
            settings=(),
            fuel_uses=(),
        ),
    )
    svg_rich = build_plan_svg(spec_rich)
    assert "<script>" not in svg_rich
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in svg_rich
    assert "+ 4 more BOM items" in svg_rich
    ET.fromstring(svg_rich)

    rep_rich = V2Report(
        id=spec_rich.id,
        name=spec_rich.name,
        mode=spec_rich.mode,
        statics=V2StaticsReport(
            kind="dome",
            stands={"cold": True, "hot": True},
            numbers={"thrust": 120.0},
            units={"thrust": "N/m"},
        ),
        heat=V2HeatReport(
            kind="wood",
            completed=True,
            message="ok",
            numbers={"volume": 1.2},
            bands={"setting_mass": Band(50.0, 100.0, 75.0)},
            units={"volume": "m**3", "setting_mass": "kg"},
        ),
        steps=(Step(name="Check<step>", value="1 & 2"),),
    )
    html_rich = build_plan_html(spec_rich, report=rep_rich)
    assert "<script>" not in html_rich
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in html_rich
    assert "PASS (all states stand)" in html_rich
    assert "50 – 100 (nom 75)" in html_rich

    # Also test HTML with statics.numbers={} and bag_wall without z_foot/z_top in section view
    bw_no_z = BagWallSpec(
        name="bw_nz",
        in_part=None,
        thickness=_b(0.1),
        height=None,
        plan="straight",
        runs="across",
        x_from=_b(-0.4),
        x_to=_b(-0.3),
        y_from=_b(-0.3),
        y_to=_b(0.3),
    )
    spec_nz = _empty_spec(chambers=(ch,), bag_walls=(bw_no_z,))
    rep_empty_nums = V2Report(
        id=spec_nz.id,
        name=spec_nz.name,
        mode=spec_nz.mode,
        statics=V2StaticsReport(kind="arch", stands={"cold": True}, numbers={}),
        heat=None,
    )
    html_nz = build_plan_html(spec_nz, report=rep_empty_nums)
    assert "PASS (all states stand)" in html_nz
    spec_many_ch = _empty_spec(
        chambers=tuple(
            ChamberSpec(
                name=f"c{i}",
                plan="rectangle",
                length=_b(1.0),
                width=_b(1.0),
                diameter=None,
                sides=None,
                x_from=_b(float(i) * 1.5),
                x_centre=None,
                y_centre=None,
                z_floor=_b(0.0),
                z_top=_b(1.0),
                stations=(),
                floor_surface=None,
                floor_thickness=None,
                floor_below=(),
                walls=(),
                within=(),
                holds=None,
                volume=None,
            )
            for i in range(4)
        )
    )
    svg_many_dim = build_plan_svg(spec_many_ch)
    assert "additional dimensions" in svg_many_dim
    ET.fromstring(svg_many_dim)

    # 3. Resolved Bidai climbing kiln SVG/HTML (hillside, walls, firebox polygon, wide chimney)
    from kilndesigner.v2.resolve import resolve_spec
    from kilndesigner.v2.spec import reference_specs

    bidai_res = resolve_spec(reference_specs()["bidai"])
    svg_bidai = build_plan_svg(bidai_res.spec, choices=bidai_res.choices)
    assert "hatch-brick" in svg_bidai
    assert "hatch-earth" in svg_bidai
    assert "flow-arrow" in svg_bidai
    ET.fromstring(svg_bidai)
    html_bidai = build_plan_html(bidai_res.spec, choices=bidai_res.choices)
    assert "hatch-earth" in html_bidai


def test_imperial_plan_svg_html_and_castable_dryout_table() -> None:
    from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, load_spec

    diy = load_spec(DEFAULT_DESIGN2_DIR / "example-diy-castable-test-kiln.yaml")
    svg_us = build_plan_svg(diy, units="imperial")
    assert "Units: US (in, ft, lb)" in svg_us
    assert "Inches (in)" in svg_us
    assert "Feet (ft)" in svg_us
    ET.fromstring(svg_us)

    html_us = build_plan_html(diy, units="imperial")
    assert "Thick (in)" in html_us
    assert "Mass (lb)" in html_us
    assert "Dry Mass (lb)" in html_us
    assert "Water Band (gal)" in html_us
    assert "Castable First-Fire Dry-Out Schedule (HWI UR-14)" in html_us
    assert "°F/hr" in html_us
