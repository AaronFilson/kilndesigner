"""Tests for Engine v2 brick/mortar schedules, firing schedules, and kiln furniture layouts."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
import yaml

from kilndesigner.v2.bom import bom_from_spec
from kilndesigner.v2.bricks import (
    BRICK_HEIGHT_2_5_M,
    BRICK_HEIGHT_3_0_M,
    INCH_M,
    MORTAR_KG_PER_1000_HI,
    MORTAR_KG_PER_1000_LO,
    ArchBrickSchedule,
    CourseLayout,
    MortarEstimate,
    RingBrickSchedule,
    V2BrickSchedule,
    arch_brick_schedule,
    bricks_from_spec,
    estimate_mortar,
    load_brick_tables,
    ring_brick_schedule,
)
from kilndesigner.v2.geometry import geometry_preview_from_spec
from kilndesigner.v2.schedule import (
    FiringSchedule,
    FurnitureLayout,
    ScheduleSegment,
    evaluate_schedule,
    furniture_from_spec,
    preset_schedules,
)
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    BagWallSpec,
    Band,
    ChamberSpec,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    RoofSpec,
    WallSpec,
    load_spec,
)

ROOT = Path(__file__).resolve().parents[3]
RESEARCH_HWI_YAML = ROOT / "docs" / "research" / "hwi-ring-arch-tables.yaml"
ALL_DESIGN2_FILES = sorted(DEFAULT_DESIGN2_DIR.glob("*.yaml"))


def _b(val: float) -> Band:
    return Band(lo=val, hi=val, nominal=val)


def _empty_spec(**overrides: Any) -> KilnSpec:
    defaults: dict[str, Any] = {
        "id": "synthetic-brick-kiln",
        "name": "Synthetic Brick Kiln",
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


def test_packaged_brick_tables_parity_with_research_yaml() -> None:
    packaged = load_brick_tables()
    research = yaml.safe_load(RESEARCH_HWI_YAML.read_text(encoding="utf-8"))

    assert packaged["source"] == research["source"]
    assert packaged["rounding"] == research["rounding"]
    assert packaged["rings"] == research["rings"]
    assert packaged["arches"] == research["arches"]

    assert len(packaged["rings"]) == 7
    assert len(packaged["arches"]) == 8

    for table in packaged["rings"]:
        assert len(table["rows"]) == table["rows_transcribed"]
        for row in table["rows"]:
            assert sum(row["counts"].values()) == row["total"]

    for table in packaged["arches"]:
        assert len(table["rows"]) == table["rows_transcribed"]
        for row in table["rows"]:
            assert sum(row["counts"].values()) == row["total"]


def test_all_hwi_arch_rows_match_arch_brick_schedule() -> None:
    packaged = load_brick_tables()
    checked_rows = 0
    for table in packaged["arches"]:
        thick_m = float(table["arch_thickness_in"]) * INCH_M
        rise_per_ft = float(table["rise_in_per_ft"])
        for row in table["rows"]:
            span_in = float(row["span_in"])
            span_m = span_in * INCH_M
            geom_rise_in = (span_in / 12.0) * rise_per_ft
            printed_rise_in = float(row["rise_in"])
            rise_in = (
                geom_rise_in
                if row.get("printed_misprint") and abs(printed_rise_in - geom_rise_in) > 0.1
                else printed_rise_in
            )
            rise_m = rise_in * INCH_M
            sched = arch_brick_schedule(
                name=f"{table['id']}@{row['span']}",
                span_m=span_m,
                rise_m=rise_m,
                thickness_m=thick_m,
                brick_thickness_in=3.0,
            )
            assert sched.source_table == table["id"]
            assert sched.bricks_per_ring == row["counts"]
            assert sched.total_per_ring == row["total"]
            checked_rows += 1
    assert checked_rows == 538


def test_all_hwi_ring_rows_match_ring_brick_schedule() -> None:
    packaged = load_brick_tables()
    table_params = {
        "ir26-lining-4.5in-arch-brick-2.5in": (BRICK_HEIGHT_2_5_M, False),
        "ir27-28-lining-9in-wedge-brick-2.5in": (BRICK_HEIGHT_2_5_M, False),
        "ir29-lining-4.5in-arch-brick-3in": (BRICK_HEIGHT_3_0_M, False),
        "ir30-lining-4.5in-circle-brick-3in": (BRICK_HEIGHT_3_0_M, True),
        "ir34-36-lining-9in-wedge-brick-3in": (BRICK_HEIGHT_3_0_M, False),
    }
    checked_rows = 0
    for table in packaged["rings"]:
        tid = table["id"]
        if tid not in table_params:
            continue
        brick_h_m, prefer_circle = table_params[tid]
        thick_m = float(table["lining_in"]) * INCH_M
        for row in table["rows"]:
            d_m = float(row["inside_in"]) * INCH_M
            sched = ring_brick_schedule(
                name=f"{tid}@{row['inside']}",
                inside_diameter_m=d_m,
                thickness_m=thick_m,
                height_m=1.0,
                brick_height_m=brick_h_m,
                prefer_circle_brick=prefer_circle,
            )
            assert sched.source_table == tid
            assert sched.counts_per_course == row["counts"]
            assert sched.total_per_course == row["total"]
            checked_rows += 1
    assert checked_rows == 517


def test_ur28_arch_geometry_skewback_and_taper_fallback() -> None:
    # 60-deg arch (1.608 in/ft rise): inside radius == span, skewback == 60 deg
    span = 36.0 * INCH_M
    rise_60 = 3.0 * 1.608 * INCH_M
    a60 = arch_brick_schedule(
        name="arch-60",
        span_m=span,
        rise_m=rise_60,
        thickness_m=4.5 * INCH_M,
        run_length_m=0.9144,
    )
    assert a60.central_angle_deg == pytest.approx(60.0, abs=0.05)
    assert a60.skewback_angle_deg == pytest.approx(60.0, abs=0.05)
    assert a60.inside_radius_m == pytest.approx(span, rel=1e-3)
    assert a60.ring_count == 8
    assert a60.total_bricks == a60.total_per_ring * 8
    assert a60.source_table == "arch-4.5in-arch-brick-3in-rise-1.608"

    # 2.302 in/ft rise -> ~84 deg central angle, ~48 deg skewback angle
    rise_48 = 3.0 * 2.302 * INCH_M
    a48 = arch_brick_schedule(
        name="arch-48",
        span_m=span,
        rise_m=rise_48,
        thickness_m=9.0 * INCH_M,
    )
    assert a48.central_angle_deg == pytest.approx(84.0, abs=0.1)
    assert a48.skewback_angle_deg == pytest.approx(48.0, abs=0.1)

    # Arbitrary span/rise using 2.5 in brick triggers UR-28 taper fallback
    a_fb = arch_brick_schedule(
        name="custom-2.5in",
        span_m=1.15,
        rise_m=0.22,
        thickness_m=4.5 * INCH_M,
        brick_thickness_in=2.5,
    )
    assert a_fb.source_table == "UR-28 taper fallback"
    assert sum(a_fb.bricks_per_ring.values()) == a_fb.total_per_ring

    # Straight region in fallback (very flat arch)
    a_flat = arch_brick_schedule(
        name="flat-arch",
        span_m=3.5,
        rise_m=0.18,
        thickness_m=4.5 * INCH_M,
        brick_thickness_in=2.5,
    )
    assert a_flat.source_table == "UR-28 taper fallback"
    assert "Straight" in a_flat.bricks_per_ring
    assert sum(a_flat.bricks_per_ring.values()) == a_flat.total_per_ring

    # Gentle curves needing all Straight bricks (both t_req >= T and n_lo == 0)
    a_all_straight = arch_brick_schedule(
        name="gentle-straight",
        span_m=3.354,
        rise_m=0.001,
        thickness_m=4.5 * INCH_M,
        brick_thickness_in=3.0,
    )
    assert a_all_straight.bricks_per_ring == {"Straight": a_all_straight.total_per_ring}

    a_flat_zero_taper = arch_brick_schedule(
        name="flat-zero-taper",
        span_m=8.0,
        rise_m=0.01,
        thickness_m=4.5 * INCH_M,
        brick_thickness_in=3.0,
    )
    assert a_flat_zero_taper.bricks_per_ring == {"Straight": a_flat_zero_taper.total_per_ring}

    # Custom non-standard thickness (6 in) and super-tight arch cut
    a_custom = arch_brick_schedule(
        name="custom-6in",
        span_m=1.0,
        rise_m=0.25,
        thickness_m=6.0 * INCH_M,
    )
    assert a_custom.source_table == "UR-28 taper fallback"
    assert any("Custom taper" in k for k in a_custom.bricks_per_ring)

    a_tight = arch_brick_schedule(
        name="tight-cut",
        span_m=0.08,
        rise_m=0.04,
        thickness_m=4.5 * INCH_M,
    )
    assert a_tight.source_table == "UR-28 taper fallback"
    assert any("cut" in k for k in a_tight.bricks_per_ring)
    assert isinstance(a_tight, ArchBrickSchedule)

    # Catenary and stilted arch profiles
    a_cat = arch_brick_schedule(
        name="cat",
        span_m=1.2,
        rise_m=1.1,
        thickness_m=4.5 * INCH_M,
        profile="catenary",
    )
    assert a_cat.source_table == "UR-28 taper fallback"
    assert a_cat.arch_length_m > 2.0

    a_stilt = arch_brick_schedule(
        name="stilted",
        span_m=1.0,
        rise_m=0.9,
        thickness_m=4.5 * INCH_M,
        profile="stilted",
    )
    assert a_stilt.central_angle_deg == pytest.approx(180.0)
    assert a_stilt.skewback_angle_deg == pytest.approx(0.0)

    # Ring fallback for non-table diameter
    r_fb = ring_brick_schedule(
        name="ring-fb",
        inside_diameter_m=1.0,
        thickness_m=4.5 * INCH_M,
        height_m=0.8,
    )
    assert r_fb.source_table == "UR-28 taper fallback"
    assert isinstance(r_fb, RingBrickSchedule)
    assert sum(r_fb.counts_per_course.values()) == r_fb.total_per_course

    with pytest.raises(ValueError, match="positive"):
        arch_brick_schedule(name="bad", span_m=0.0, rise_m=0.2, thickness_m=0.1)
    with pytest.raises(ValueError, match="positive"):
        ring_brick_schedule(name="bad", inside_diameter_m=1.0, thickness_m=0.0, height_m=1.0)


def test_mortar_estimate_weights_and_bags() -> None:
    zero = estimate_mortar(0)
    assert zero.mortar_kg_lo == 0.0
    assert zero.mortar_kg_hi == 0.0
    assert zero.bags_25kg_lo == 0
    assert zero.bags_25kg_hi == 0

    m1000 = estimate_mortar(1000)
    assert isinstance(m1000, MortarEstimate)
    assert m1000.brick_count == 1000
    assert m1000.mortar_kg_lo == pytest.approx(90.7185, rel=1e-4)
    assert m1000.mortar_kg_hi == pytest.approx(181.437, rel=1e-4)
    assert m1000.mortar_kg_lo == MORTAR_KG_PER_1000_LO
    assert m1000.mortar_kg_hi == MORTAR_KG_PER_1000_HI
    assert m1000.bags_25kg_lo == 4
    assert m1000.bags_25kg_hi == 8
    assert "BNZ" in m1000.reference

    with pytest.raises(ValueError, match="non-negative"):
        estimate_mortar(-5)


def test_bricks_from_spec_handles_mixed_materials_rings_walls_and_non_brick() -> None:
    # 1) Rectangular chamber with multi-layer walls (IFB + fibre backup), catenary arch, dome note,
    #    separating wall, and rectangular bag wall.
    rect_wall = LiningSpec(
        name="shell",
        faces=("all",),
        z_from=_b(0.0),
        z_to=_b(1.0),
        total_thickness=_b(0.1651),
        layers=(
            LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), "hot-face", None),
            LayerSpec(
                "fibre-blanket", "ceramic-fibre-blanket-128", None, _b(0.0508), "backup", None
            ),
        ),
        backing_by=None,
        backing_part=None,
    )
    rect_roof_lining = LiningSpec(
        name="arch-brick",
        faces=("roof",),
        z_from=None,
        z_to=None,
        total_thickness=_b(0.1651),
        layers=(
            LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), "hot-face", None),
            LayerSpec("castable-backup", None, "diy-castable", _b(0.0508), "backup", None),
        ),
        backing_by=None,
        backing_part=None,
    )
    ch_rect = ChamberSpec(
        name="main",
        plan="rectangle",
        length=_b(1.2),
        width=_b(0.9144),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(1.0),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(rect_wall,),
        within=(),
        holds="ware",
        volume=None,
    )
    vault_roof = RoofSpec(
        name="main-vault",
        over=("main",),
        form="vault",
        floor_of=None,
        profile="catenary",
        spans="across",
        springings=(),
        rise=_b(0.45),
        z_crown=_b(1.45),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(rect_roof_lining,),
        crosses=None,
    )
    sep_wall = WallSpec(
        name="baffle",
        between=("main",),
        runs="across",
        thickness=_b(0.1143),
        lining=LiningSpec(
            name="dense-brick",
            faces=("all",),
            z_from=_b(0.0),
            z_to=_b(0.8),
            total_thickness=_b(0.1143),
            layers=(),
            backing_by=None,
            backing_part=None,
        ),
    )
    bw_rect = BagWallSpec(
        name="bag-left",
        in_part="main",
        thickness=_b(0.1143),
        height=_b(0.6),
        x_from=_b(0.1),
        x_to=_b(0.9),
        material="dense_firebrick",
    )
    bw_fibre = BagWallSpec(
        name="bag-fibre",
        in_part="main",
        thickness=_b(0.05),
        height=_b(0.5),
        y_from=_b(-0.2),
        y_to=_b(0.2),
        material="ceramic fibre board",
    )
    spec = _empty_spec(
        chambers=(ch_rect,),
        roofs=(vault_roof,),
        walls=(sep_wall,),
        bag_walls=(bw_rect, bw_fibre),
    )
    sched = bricks_from_spec(spec)
    assert isinstance(sched, V2BrickSchedule)
    assert json.dumps(sched.to_dict(), allow_nan=False)
    assert len(sched.arches) == 1
    assert any(
        c.part == "main.walls.shell.layer[0]" and isinstance(c, CourseLayout) for c in sched.courses
    )
    assert any(c.part == "baffle" for c in sched.courses)
    assert any(c.part == "bag-left" for c in sched.courses)
    assert any("non-brick" in n for n in sched.notes)
    assert any("catenary" in n for n in sched.notes)
    assert sched.mortar.brick_count > 0

    # 2) Circular chamber + ring bag wall + dome roof + fibre-only chamber
    circ_wall = LiningSpec(
        name="circ-brick",
        faces=("all",),
        z_from=None,
        z_to=None,
        total_thickness=_b(0.1143),
        layers=(LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), "hot-face", None),),
        backing_by=None,
        backing_part=None,
    )
    ch_circ = ChamberSpec(
        name="round",
        plan="circle",
        length=None,
        width=None,
        diameter=_b(36.0 * INCH_M),
        sides=None,
        x_from=None,
        x_centre=_b(0.0),
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(0.8),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(circ_wall,),
        within=(),
        holds="ware",
        volume=None,
    )
    dome_roof = RoofSpec(
        name="dome-cap",
        over=("round",),
        form="dome",
        floor_of=None,
        profile="dome-on-round-plan",
        spans=None,
        springings=(),
        rise=_b(0.3),
        z_crown=_b(1.1),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    bw_ring = BagWallSpec(
        name="ring-bag",
        in_part="round",
        thickness=_b(0.1143),
        height=_b(0.5),
        plan="ring",
        radius=_b(12.0 * INCH_M),
        material="ifb-k23",
    )
    circ_spec = _empty_spec(chambers=(ch_circ,), roofs=(dome_roof,), bag_walls=(bw_ring,))
    circ_sched = bricks_from_spec(circ_spec)
    assert len(circ_sched.rings) == 2
    assert circ_sched.rings[0].source_table == "ir26-lining-4.5in-arch-brick-2.5in"
    assert circ_sched.rings[1].source_table == "ir26-lining-4.5in-arch-brick-2.5in"
    assert any("dome roof" in n for n in circ_sched.notes)

    # 3) Non-brick fibre kiln has 0 scheduled bricks and 0 mortar cleanly
    fibre_wall = LiningSpec(
        name="fibre",
        faces=("all",),
        z_from=_b(0.0),
        z_to=_b(0.6),
        total_thickness=_b(0.10),
        layers=(LayerSpec("fibre", "ceramic-fibre-blanket-128", None, _b(0.10), "hot-face", None),),
        backing_by=None,
        backing_part=None,
    )
    fibre_spec = _empty_spec(
        chambers=(
            ChamberSpec(
                name="fibre-box",
                plan="rectangle",
                length=_b(0.8),
                width=_b(0.8),
                diameter=None,
                sides=None,
                x_from=_b(0.0),
                x_centre=None,
                y_centre=_b(0.0),
                z_floor=_b(0.0),
                z_top=_b(0.6),
                stations=(),
                floor_surface=None,
                floor_thickness=None,
                floor_below=(),
                walls=(fibre_wall,),
                within=(),
                holds="ware",
                volume=None,
            ),
        ),
        roofs=(
            RoofSpec(
                name="flat-fibre",
                over=("fibre-box",),
                form="flat",
                floor_of=None,
                profile=None,
                spans=None,
                springings=(),
                rise=None,
                z_crown=_b(0.6),
                x_crown=None,
                cover_thickness=_b(0.1),
                cover_share=None,
                linings=(),
                crosses=None,
            ),
        ),
    )
    fibre_sched = bricks_from_spec(fibre_spec)
    assert fibre_sched.arches == ()
    assert fibre_sched.rings == ()
    assert fibre_sched.courses == ()
    assert fibre_sched.mortar.brick_count == 0


def test_bricks_from_spec_edge_branches_for_incomplete_geometry() -> None:
    # Missing chamber geometry, missing wall height, missing vault rise, incomplete extra wall
    bad_wall = LiningSpec(
        name="side",
        faces=("left", "right"),
        z_from=None,
        z_to=None,
        total_thickness=_b(0.2286),
        layers=(LayerSpec("ifb-k23", "ifb-k23", None, None, None, None),),
        backing_by=None,
        backing_part=None,
    )
    ch_no_geom = ChamberSpec(
        name="ghost",
        plan=None,
        length=None,
        width=None,
        diameter=None,
        sides=None,
        x_from=None,
        x_centre=None,
        y_centre=None,
        z_floor=None,
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(bad_wall,),
        within=(),
        holds=None,
        volume=None,
    )
    ch_no_height = ChamberSpec(
        name="shortless",
        plan="rectangle",
        length=_b(1.0),
        width=_b(1.0),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(bad_wall,),
        within=(),
        holds=None,
        volume=None,
    )
    ch_circ_unmapped_layer = ChamberSpec(
        name="circ-mix",
        plan="circle",
        length=None,
        width=None,
        diameter=_b(1.0),
        sides=None,
        x_from=None,
        x_centre=_b(2.0),
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(0.8),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(
            LiningSpec(
                name="multi",
                faces=("all",),
                z_from=None,
                z_to=None,
                total_thickness=None,
                layers=(
                    LayerSpec("mystery", None, None, _b(0.05), None, None),
                    LayerSpec("ifb-k23", "ifb-k23", None, _b(0.1143), None, None),
                ),
                backing_by=None,
                backing_part=None,
            ),
        ),
        within=(),
        holds=None,
        volume=None,
    )
    vault_missing = RoofSpec(
        name="missing-vault",
        over=("shortless",),
        form="vault",
        floor_of=None,
        profile=None,
        spans="along",
        springings=(),
        rise=None,
        z_crown=None,
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    sep_diag = WallSpec(
        name="diag-wall",
        between=(),
        runs=None,
        thickness=_b(0.1143),
        lining=LiningSpec(
            name="castable-lining",
            faces=("all",),
            z_from=_b(0.0),
            z_to=_b(0.5),
            total_thickness=None,
            layers=(),
            backing_by=None,
            backing_part=None,
        ),
        x_from=_b(0.0),
        x_to=_b(0.6),
        y_from=_b(0.0),
        y_to=_b(0.8),
    )
    sep_x_only = WallSpec(
        name="x-wall",
        between=(),
        runs=None,
        thickness=None,
        lining=LiningSpec(
            name="brick",
            faces=("all",),
            z_from=_b(0.0),
            z_to=_b(0.5),
            total_thickness=_b(0.2286),
            layers=(),
            backing_by=None,
            backing_part=None,
        ),
        x_from=_b(0.0),
        x_to=_b(0.9),
    )
    sep_y_only = WallSpec(
        name="y-wall",
        between=("shortless",),
        runs=None,
        thickness=None,
        lining=LiningSpec(
            name="brick",
            faces=("all",),
            z_from=None,
            z_to=None,
            total_thickness=_b(0.1143),
            layers=(),
            backing_by=None,
            backing_part=None,
        ),
        y_from=_b(0.0),
        y_to=_b(0.5),
    )
    bw_incomplete = BagWallSpec(
        name="bw-no-h",
        in_part=None,
        thickness=_b(0.1),
        height=None,
    )
    bw_y = BagWallSpec(
        name="bw-y",
        in_part=None,
        thickness=_b(0.1143),
        height=_b(0.5),
        y_from=_b(0.0),
        y_to=_b(0.6),
        material="brick",
    )
    spec = _empty_spec(
        chambers=(ch_no_geom, ch_no_height, ch_circ_unmapped_layer),
        roofs=(vault_missing,),
        walls=(sep_diag, sep_x_only, sep_y_only),
        bag_walls=(bw_incomplete, bw_y),
    )
    sched = bricks_from_spec(spec)
    assert any("missing plan geometry" in n for n in sched.notes)
    assert any("missing length/height" in n for n in sched.notes)
    assert any("missing vault span or rise" in n for n in sched.notes)
    assert any("separating wall geometry incomplete" in n for n in sched.notes)
    assert any(c.part == "x-wall" and c.bond == "running/header" for c in sched.courses)
    assert any(c.part == "bw-y" for c in sched.courses)


@pytest.mark.parametrize("yaml_path", ALL_DESIGN2_FILES, ids=lambda p: p.stem)
def test_bricks_and_furniture_across_all_85_design2_files(yaml_path: Path) -> None:
    spec = load_spec(yaml_path)
    preview = geometry_preview_from_spec(spec)
    bom = bom_from_spec(spec, preview=preview)

    bsched = bricks_from_spec(spec, preview=preview, bom=bom)
    assert isinstance(bsched, V2BrickSchedule)
    assert json.dumps(bsched.to_dict(), allow_nan=False)
    assert bsched.mortar.brick_count >= 0
    assert bsched.mortar.mortar_kg_hi >= bsched.mortar.mortar_kg_lo

    furn = furniture_from_spec(spec, preview=preview)
    assert isinstance(furn, FurnitureLayout)
    assert json.dumps(furn.to_dict(), allow_nan=False)
    assert furn.total_shelves >= 0
    assert furn.post_count >= 0
    assert furn.total_thermal_load_kg >= 0.0


def test_preset_schedules_evaluate_cones_and_controller_format() -> None:
    presets = preset_schedules()
    expected_cones = {
        "bisque_cone_06": "06",
        "glaze_cone_6": "6",
        "glaze_cone_10_reduction": "10",
        "wood_slow_cone_10": "10",
        "fast_fire_cone_10": "10",
    }
    assert set(presets) == set(expected_cones)

    for key, segs in presets.items():
        res = evaluate_schedule(segs, name=key)
        assert isinstance(res, FiringSchedule)
        assert res.estimated_cone == expected_cones[key]
        assert res.total_duration_hr > 0.0
        assert res.points[0]["time_hr"] == 0.0
        assert res.points[-1]["time_hr"] == pytest.approx(res.total_duration_hr)
        assert "KILN CONTROLLER PROGRAM:" in res.controller_program
        assert "MODE: RAMP-HOLD" in res.controller_program
        assert "STEP 1 |" in res.controller_program
        assert "RA:" in res.controller_program
        assert "TGT:" in res.controller_program
        assert "HL:" in res.controller_program
        assert json.dumps(res.to_dict(), allow_nan=False)
        for seg in segs:
            assert json.dumps(seg.to_dict(), allow_nan=False)


def test_schedule_custom_segments_cones_and_validation_errors() -> None:
    # Duration-based ramp + cool + hold + low/high cone edge cases
    segs = (
        ScheduleSegment("Warm", target_temp_c=120.0, duration_hr=2.0),
        ScheduleSegment("Climb", target_temp_c=1840.0, rate_c_per_hr=100.0),
        ScheduleSegment("Soak", target_temp_c=1840.0, duration_hr=0.5, segment_type="hold"),
        ScheduleSegment("Cool", target_temp_c=1000.0, duration_hr=4.0, segment_type="cool"),
    )
    high = evaluate_schedule(segs, name="Refractory PCE")
    assert high.estimated_cone == "38"
    assert high.total_duration_hr == pytest.approx(2.0 + (1840.0 - 120.0) / 100.0 + 0.5 + 4.0)

    very_high = evaluate_schedule(
        (ScheduleSegment("Extreme", target_temp_c=2015.0, rate_c_per_hr=600.0),)
    )
    assert very_high.estimated_cone == "42"

    above_max = evaluate_schedule(
        (ScheduleSegment("TooHot", target_temp_c=2200.0, rate_c_per_hr=600.0),)
    )
    assert above_max.estimated_cone is None

    low_dry = evaluate_schedule((ScheduleSegment("Dry", target_temp_c=200.0, rate_c_per_hr=50.0),))
    assert low_dry.estimated_cone is None
    assert any("below Cone 022" in n for n in low_dry.notes)

    cone_gap = evaluate_schedule(
        (ScheduleSegment("Gap", target_temp_c=1928.0, rate_c_per_hr=600.0),)
    )
    assert cone_gap.estimated_cone is None

    downward_ramp = evaluate_schedule(
        (
            ScheduleSegment("Up", target_temp_c=600.0, rate_c_per_hr=100.0),
            ScheduleSegment("Down", target_temp_c=300.0, rate_c_per_hr=-50.0),
        )
    )
    assert downward_ramp.peak_temp_c == 600.0

    bad_cases: list[tuple[tuple[ScheduleSegment, ...], dict[str, Any]]] = [
        ((), {}),
        ((ScheduleSegment("Ok", 100.0, 50.0),), {"ambient_c": math.nan}),
        ((ScheduleSegment("NaN", math.nan, 50.0),), {}),
        ((ScheduleSegment("NegHold", 100.0, 50.0, hold_hr=-1.0),), {}),
        ((ScheduleSegment("BadType", 100.0, 50.0, segment_type="soak"),), {}),  # type: ignore[arg-type]
        ((ScheduleSegment("Hold0", 100.0, segment_type="hold"),), {}),
        ((ScheduleSegment("ZeroDur", 100.0, duration_hr=0.0),), {}),
        ((ScheduleSegment("CoolUp", 200.0, duration_hr=1.0, segment_type="cool"),), {}),
        ((ScheduleSegment("NoRate", 200.0),), {}),
        ((ScheduleSegment("ZeroRate", 200.0, rate_c_per_hr=0.0),), {}),
        ((ScheduleSegment("CoolUpRate", 200.0, rate_c_per_hr=50.0, segment_type="cool"),), {}),
        ((ScheduleSegment("CoolFlat", 20.0, rate_c_per_hr=50.0, segment_type="cool"),), {}),
        ((ScheduleSegment("NegHeat", 200.0, rate_c_per_hr=-50.0),), {}),
        (
            (
                ScheduleSegment("Up", 200.0, rate_c_per_hr=50.0),
                ScheduleSegment("DownPos", 100.0, rate_c_per_hr=50.0),
            ),
            {},
        ),
        ((ScheduleSegment("FlatRamp", 20.0, rate_c_per_hr=50.0),), {}),
    ]
    for seg_case, kwargs in bad_cases:
        with pytest.raises(ValueError, match=r"\S+"):
            evaluate_schedule(seg_case, **kwargs)


def test_furniture_from_spec_rectangular_circular_and_validation() -> None:
    ch_rect = ChamberSpec(
        name="rect",
        plan="rectangle",
        length=_b(0.9),
        width=_b(0.9),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(1.1),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds="ware",
        volume=None,
    )
    ch_firebox = ChamberSpec(
        name="firebox",
        plan="rectangle",
        length=_b(0.4),
        width=_b(0.4),
        diameter=None,
        sides=None,
        x_from=_b(-0.4),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(0.5),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds="fire",
        volume=None,
    )
    ch_small_circ = ChamberSpec(
        name="small-round",
        plan="circle",
        length=None,
        width=None,
        diameter=_b(0.75),
        sides=None,
        x_from=None,
        x_centre=_b(0.0),
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(0.7),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds="ware",
        volume=None,
    )
    ch_tiny = ChamberSpec(
        name="tiny",
        plan="circle",
        length=None,
        width=None,
        diameter=_b(0.30),
        sides=None,
        x_from=None,
        x_centre=_b(0.0),
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=_b(0.15),
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds="ware",
        volume=None,
    )
    ch_no_h = ChamberSpec(
        name="no-h",
        plan="rectangle",
        length=_b(0.8),
        width=_b(0.8),
        diameter=None,
        sides=None,
        x_from=_b(0.0),
        x_centre=None,
        y_centre=_b(0.0),
        z_floor=_b(0.0),
        z_top=None,
        stations=(),
        floor_surface=None,
        floor_thickness=None,
        floor_below=(),
        walls=(),
        within=(),
        holds="ware",
        volume=None,
    )

    rect_furn = furniture_from_spec(_empty_spec(chambers=(ch_rect, ch_firebox)))
    assert rect_furn.shelves_per_layer == 2
    assert rect_furn.shelf_layers == 4
    assert rect_furn.total_shelves == 8
    assert rect_furn.post_count == 32
    assert rect_furn.ware_mass_kg == pytest.approx(rect_furn.stacking_volume_m3 * 320.0)
    assert rect_furn.total_thermal_load_kg == pytest.approx(
        rect_furn.furniture_mass_kg + rect_furn.ware_mass_kg
    )

    circ_furn = furniture_from_spec(_empty_spec(chambers=(ch_small_circ,)))
    assert circ_furn.shelves_per_layer == 1
    assert any("12x12 in" in n for n in circ_furn.notes)

    tiny_furn = furniture_from_spec(_empty_spec(chambers=(ch_tiny, ch_no_h)))
    assert tiny_furn.total_shelves == 0
    assert any("missing chamber height" in n for n in tiny_furn.notes)
    assert any("too small" in n for n in tiny_furn.notes)

    custom_furn = furniture_from_spec(
        _empty_spec(chambers=(ch_rect,)),
        shelf_size_m=(0.30, 0.30),
        shelf_clearance_m=0.20,
        ware_density_kg_m3=250.0,
    )
    assert custom_furn.shelves_per_layer == 4
    assert custom_furn.ware_mass_kg == pytest.approx(custom_furn.stacking_volume_m3 * 250.0)

    with pytest.raises(ValueError, match="shelf_clearance_m"):
        furniture_from_spec(_empty_spec(), shelf_clearance_m=0.0)
    with pytest.raises(ValueError, match="ware_density_kg_m3"):
        furniture_from_spec(_empty_spec(), ware_density_kg_m3=-1.0)
    with pytest.raises(ValueError, match="shelf_size_m"):
        furniture_from_spec(_empty_spec(), shelf_size_m=(0.0, 0.3))
