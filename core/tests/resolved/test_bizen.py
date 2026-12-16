"""Tests for Kei Fujiwara's Bizen kiln (`bizen`), geometry, CAD, heat, drawing, and report."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import build123d as bd
import pytest

from kilndesigner.resolved import bizen, bizen_drawing, bizen_heat, bizen_report, laid
from kilndesigner.resolved.bizen import BizenGeometry, BizenKiln, BizenPrinted, build
from kilndesigner.resolved.build import geometry, load, varied
from kilndesigner.resolved.drawing import geometry_label_clashes, inches, label_clashes
from kilndesigner.resolved.solid import MM, PART_COLORS, Solid, box, cylinder_at, overlaps, pieces

ROOT = Path(__file__).parents[3]
BIZEN = ROOT / "examples" / "resolved" / "fujiwara-bizen.yaml"


@pytest.fixture(scope="module")
def fujiwara_kiln() -> BizenKiln:
    loaded = load(BIZEN)
    assert isinstance(loaded, BizenKiln)
    return loaded


@pytest.fixture(scope="module")
def fujiwara_solid(fujiwara_kiln: BizenKiln) -> Solid[BizenGeometry]:
    return build(fujiwara_kiln)


@pytest.fixture(scope="module")
def fujiwara_report(
    fujiwara_kiln: BizenKiln, fujiwara_solid: Solid[BizenGeometry]
) -> bizen_report.BizenReport:
    return bizen_report.report(fujiwara_kiln, fujiwara_solid)


def _assert_probe_clear(solid: Solid[BizenGeometry], probe: bd.Part) -> None:
    """Assert a probe solid intersects zero parts (filtering by bounding box first)."""
    pbb = probe.bounding_box()
    for p in solid.parts:
        bb = p.solid.bounding_box()
        if (
            bb.max.X <= pbb.min.X + 1e-6
            or pbb.max.X <= bb.min.X + 1e-6
            or bb.max.Y <= pbb.min.Y + 1e-6
            or pbb.max.Y <= bb.min.Y + 1e-6
            or bb.max.Z <= pbb.min.Z + 1e-6
            or pbb.max.Z <= bb.min.Z + 1e-6
        ):
            continue
        inter = p.solid & probe
        assert sum(s.volume for s in inter.solids()) < 1.0  # mm^3


def test_bizen_geometry_and_printed_closures(fujiwara_kiln: BizenKiln) -> None:
    g = BizenGeometry.of(fujiwara_kiln)
    assert geometry(fujiwara_kiln) == g
    assert inches(g.dogi_outer_length) == pytest.approx(96.0)
    assert inches(g.dogi_back_width) == pytest.approx(120.0)
    assert inches(g.dogi_crown) == pytest.approx(108.0)
    assert inches(g.wall_in) == pytest.approx(12.0)
    assert inches(g.himitsu_length) == pytest.approx(11.0)
    assert inches(g.himitsu_height) == pytest.approx(24.0)
    assert inches(g.ch1_length) == pytest.approx(54.0)
    assert inches(g.ch1_width) == pytest.approx(138.0)
    assert inches(g.ch1_crown) == pytest.approx(60.0)
    assert inches(g.kedo_length) == pytest.approx(34.0)
    assert inches(g.kedo_width) == pytest.approx(120.0)
    assert inches(g.kedo_crown) == pytest.approx(48.0)
    assert inches(g.kedo_step) == pytest.approx(13.5)
    assert inches(g.stack_length) == pytest.approx(42.0)
    assert inches(g.top_above_ch1) == pytest.approx(300.0)
    assert inches(g.bore_diameter) == pytest.approx(10.0)
    assert inches(g.outer_width) == pytest.approx(161.0)
    assert inches(g.overall_width) == pytest.approx(167.0)
    assert inches(g.overall_length) == pytest.approx(313.0)

    # Analytical curves cover every axial zone
    assert g.dogi_half_width(0.0) == pytest.approx(g.dogi_front_width / 2)
    assert g.dogi_half_width(g.dogi_outer_length) == pytest.approx(g.dogi_back_width / 2)
    assert g.dogi_crown_z(g.y_front) == pytest.approx(g.dogi_front_crown)
    assert g.dogi_crown_z(g.y_front + 0.55 * (g.y_dh0 - g.y_front)) == pytest.approx(g.dogi_crown)
    assert g.dogi_crown_z(g.y_dh0) == pytest.approx(g.dogi_back_crown)
    assert g.dogi_floor_z(0.1) == pytest.approx(0.0)
    assert 0.0 < g.dogi_floor_z(0.5 * (g.dogi_hearth_length + g.y_dh0)) < g.ch1_floor
    assert g.dogi_floor_z(g.y_dh0 + 0.1) == pytest.approx(g.ch1_floor)
    assert g.stack_half_width(g.y_kexit1) == pytest.approx(g.kedo_width / 2)
    assert g.stack_half_width(g.y_stack1) == pytest.approx(g.bore_diameter / 2)

    assert g.ch1_arch.rise == pytest.approx(g.ch1_crown - g.ch1_springing)
    assert g.kedo_arch.rise == pytest.approx(g.kedo_crown - g.kedo_springing)
    assert g.himitsu_in_area > 0.0
    assert g.himitsu_out_area > 0.0
    assert g.ch1_exit_area > 0.0
    assert g.kedo_exit_area > 0.0
    assert g.chimney_bore_area > 0.0
    assert g.total_volume > 15.0


def test_bizen_geometry_refuses_unbuildable_designs() -> None:
    bad_cases: list[tuple[dict[str, Any], str]] = [
        ({"brick.length": "0 in"}, "brick module"),
        ({"chambers.wall_thickness": "0 in"}, "wall, arch, and floor"),
        ({"overcoat.thickness": "-1 in"}, "wall, arch, and floor"),
        ({"dogi.front_wall": "0 in"}, "inside dogi outer length"),
        ({"dogi.front_width": "36 in"}, "clear door width"),
        ({"dogi.front_crown": "20 in"}, "exceed dogi door height"),
        ({"dogi.back_crown": "90 in"}, "wall-d-h top"),
        ({"dogi.door_brick": "12 in"}, "exceed dogi front wall"),
        ({"dogi.air_width": "42 in"}, "fit inside dogi door width"),
        ({"dogi.fire_height": "20 in"}, "exceed dogi door crown"),
        ({"dogi.step_tiers": 0}, "step tiers"),
        ({"himitsu.in_flue_count": 0}, "himitsu entrance flues"),
        ({"himitsu.out_flue_count": 0}, "himitsu exit flues"),
        ({"himitsu.height": "6 in"}, "clear both entrance and exit"),
        ({"himitsu.hatch_width": "20 in"}, "side crawl hatch"),
        ({"chambers.ch1_width": "100 in"}, "least as wide as dogi"),
        ({"chambers.ch1_crown": "30 in"}, "exceed springing"),
        ({"chambers.ch1_door_offset": "0 in"}, "1st chamber doorway exceeds"),
        ({"chambers.ch1_spy_offset": "25 in"}, "mempo ana conflicts"),
        ({"chambers.ch1_spy_height_up": "40 in"}, "mempo ana exceeds"),
        ({"chambers.ch1_takiguchi_height": "35 in"}, "1st chamber takiguchi"),
        ({"chambers.mid_flue_count": 0}, "partition 1-kedo flues"),
        ({"chambers.kedo_door_offset": "0 in"}, "kedo doorway exceeds"),
        ({"chambers.kedo_spy_offset": "15 in"}, "kedo spy hole conflicts"),
        ({"chambers.kedo_spy_height_up": "36 in"}, "kedo spy hole exceeds"),
        ({"stack.exit_flue_count": 0}, "kedo exit flues"),
        ({"stack.damper_offset": "1 in"}, "damper slot"),
        ({"stack.damper_height": "10 in"}, "damper plate"),
        ({"chimney.base_width": "14 in"}, "chimney base width"),
        ({"chimney.top_above_ch1": "60 in"}, "chimney top"),
        ({"setting.himichi_width": "50 in"}, "himichi trough"),
    ]
    for changes, pattern in bad_cases:
        data = varied(BIZEN).model_dump(by_alias=True)
        for path, val in changes.items():
            sec, key = path.split(".")
            data[sec][key] = {"value": val, "choice": "bad test"}
        with pytest.raises(ValueError, match=pattern):
            BizenGeometry.of(BizenKiln.model_validate(data))


@pytest.mark.geometry
def test_bizen_solid_ports_overcoat_and_connectivity(
    fujiwara_solid: Solid[BizenGeometry], tmp_path: Path
) -> None:
    g = fujiwara_solid.geometry
    kinds = {p.kind for p in fujiwara_solid.parts}
    assert {
        bizen.HILL_KIND,
        bizen.FLOOR_KIND,
        bizen.FIREBOX_KIND,
        bizen.WALL_KIND,
        bizen.DOOR_KIND,
        bizen.ARCH_KIND,
        bizen.OVERCOAT_KIND,
        bizen.PLUG_KIND,
        bizen.SHELF_KIND,
        bizen.POST_KIND,
        bizen.CHIMNEY_KIND,
        bizen.CHIMNEY_BASE_KIND,
        bizen.CAP_KIND,
        bizen.DAMPER_KIND,
    } <= kinds
    assert overlaps(fujiwara_solid) == []
    assert len(pieces([p.solid for p in fujiwara_solid.parts])) == 1
    masonry = [
        p.solid
        for p in fujiwara_solid.parts
        if p.kind not in (bizen.OVERCOAT_KIND, bizen.HILL_KIND)
    ]
    assert len(pieces(masonry)) == 1

    # Gable lunettes close BOTH left (-x) and right (+x) arches on chamber-1 and kedo
    assert (
        max(
            p.solid.bounding_box().max.Z / MM
            for p in fujiwara_solid.parts
            if p.name.startswith("chamber-1 wall L")
        )
        > g.ch1_floor + g.ch1_springing + 0.4
    )
    assert (
        max(
            p.solid.bounding_box().max.Z / MM
            for p in fujiwara_solid.parts
            if p.name.startswith("chamber-1 wall R")
        )
        > g.ch1_floor + g.ch1_springing + 0.4
    )
    assert (
        max(
            p.solid.bounding_box().max.Z / MM
            for p in fujiwara_solid.parts
            if p.name.startswith("kedo wall L")
        )
        > g.kedo_floor + g.kedo_springing + 0.25
    )
    assert (
        max(
            p.solid.bounding_box().max.Z / MM
            for p in fujiwara_solid.parts
            if p.name.startswith("kedo wall R")
        )
        > g.kedo_floor + g.kedo_springing + 0.25
    )

    # Dogi vault crown rings meet flush without stair-step slits and close against wall-d-h
    for r_idx in range(1, 8):
        ring_a = next(p for p in fujiwara_solid.parts if p.name == f"dogi ring {r_idx}.7.1")
        ring_b = next(p for p in fujiwara_solid.parts if p.name == f"dogi ring {r_idx + 1}.7.1")
        assert ring_a.solid.distance_to(ring_b.solid) < 1e-3
    assert g.dogi_back_crown <= g.ch1_floor + g.himitsu_height + g.himitsu_roof

    # First dogi mempo port clears curved dogi vault + overcoat cleanly
    ym1 = g.y_front + 0.45 * (g.y_dh0 - g.y_front)
    zm1 = 0.42 * g.dogi_crown
    hw_m1 = g.dogi_half_width(ym1)
    x_in_m1 = hw_m1 * (1.0 - (zm1 / g.dogi_crown_z(ym1)) ** 2) ** 0.5
    _assert_probe_clear(
        fujiwara_solid,
        box(
            (x_in_m1 - 0.01, ym1 - g.mempo_size * 0.25, zm1 - g.mempo_size * 0.25),
            (
                hw_m1 + g.arch_thickness + g.overcoat + 0.01,
                ym1 + g.mempo_size * 0.25,
                zm1 + g.mempo_size * 0.25,
            ),
        ),
    )

    # Doors and takiguchi plugs sit strictly on the right (+x) side for ch1 & kedo
    side_doors = [p for p in fujiwara_solid.parts if p.name.startswith(("ch1-door", "kedo-door"))]
    assert len(side_doors) > 10
    assert all(p.solid.bounding_box().min.X > 0.0 for p in side_doors)
    assert fujiwara_solid.count(bizen.PLUG_KIND) == 2
    assert fujiwara_solid.count(bizen.DAMPER_KIND) == 1

    # Open clearance probes across front intake, himitsu/chamber flues, spyholes & chimney bore
    air_probe = box(
        (-g.air_width * 0.35, -0.02, 0.02),
        (g.air_width * 0.35, g.y_front - 0.005, g.air_height - 0.02),
    )
    _assert_probe_clear(fujiwara_solid, air_probe)
    z_fire = g.air_height + g.lintel
    fire_probe = box(
        (-g.fire_width * 0.35, -0.02, z_fire + 0.02),
        (g.fire_width * 0.35, g.y_front + 0.02, z_fire + g.fire_height - 0.02),
    )
    _assert_probe_clear(fujiwara_solid, fire_probe)

    in_x = bizen._flue_x_centers(g.dogi_back_width, g.in_flue_count, g.in_flue_width)[3]  # pyright: ignore[reportPrivateUsage]
    _assert_probe_clear(
        fujiwara_solid,
        box(
            (in_x - 0.01, g.y_dh0 - 0.02, g.ch1_floor + 0.02),
            (in_x + 0.01, g.y_dh1 + 0.02, g.ch1_floor + g.in_flue_height - 0.02),
        ),
    )
    out_x = bizen._flue_x_centers(g.dogi_back_width, g.out_flue_count, g.out_flue_width)[0]  # pyright: ignore[reportPrivateUsage]
    _assert_probe_clear(
        fujiwara_solid,
        box(
            (out_x - 0.02, g.y_him1 - 0.02, g.ch1_floor + 0.02),
            (out_x + 0.02, g.y_h1_1 + 0.02, g.ch1_floor + g.out_flue_height - 0.02),
        ),
    )
    mid_x = bizen._flue_x_centers(g.kedo_width, g.mid_flue_count, g.mid_flue_width)[0]  # pyright: ignore[reportPrivateUsage]
    _assert_probe_clear(
        fujiwara_solid,
        box(
            (mid_x - 0.02, g.y_ch1_1 - 0.02, g.kedo_floor + 0.02),
            (mid_x + 0.02, g.y_mid1 + 0.02, g.kedo_floor + g.mid_flue_height - 0.02),
        ),
    )
    exit_x = bizen._flue_x_centers(g.kedo_width, g.exit_flue_count, g.exit_flue_width)[0]  # pyright: ignore[reportPrivateUsage]
    _assert_probe_clear(
        fujiwara_solid,
        box(
            (exit_x - 0.02, g.y_kedo1 - 0.02, g.kedo_floor + 0.02),
            (exit_x + 0.02, g.y_kexit1 + 0.02, g.kedo_floor + g.exit_flue_height - 0.02),
        ),
    )

    # Right-side ch1 mempo ana & kedo spy hole pierce wall + overcoat cleanly
    hw_1 = g.ch1_width / 2
    _assert_probe_clear(
        fujiwara_solid,
        box(
            (
                hw_1 - 0.01,
                g.y_h1_1 + g.ch1_spy_offset - g.ch1_spy_width * 0.3,
                g.ch1_floor + g.ch1_spy_height_up - g.ch1_spy_height * 0.3,
            ),
            (
                hw_1 + g.wall_thickness + g.overcoat + 0.01,
                g.y_h1_1 + g.ch1_spy_offset + g.ch1_spy_width * 0.3,
                g.ch1_floor + g.ch1_spy_height_up + g.ch1_spy_height * 0.3,
            ),
        ),
    )
    hw_k = g.kedo_width / 2
    _assert_probe_clear(
        fujiwara_solid,
        box(
            (
                hw_k - 0.01,
                g.y_mid1 + g.kedo_spy_offset - g.kedo_spy_width * 0.3,
                g.kedo_floor + g.kedo_spy_height_up - g.kedo_spy_height * 0.3,
            ),
            (
                hw_k + g.wall_thickness + g.overcoat + 0.01,
                g.y_mid1 + g.kedo_spy_offset + g.kedo_spy_width * 0.3,
                g.kedo_floor + g.kedo_spy_height_up + g.kedo_spy_height * 0.3,
            ),
        ),
    )
    # 25 ft chimney vertical bore is completely unobstructed
    _assert_probe_clear(
        fujiwara_solid,
        cylinder_at(
            (0.0, g.y_chimney_center, g.kedo_floor + 0.02),
            (0.0, 0.0, 1.0),
            g.bore_diameter * 0.38,
            g.chimney_top_z - g.kedo_floor,
        ),
    )

    # XCAF labels/colors & STEP export
    for p in fujiwara_solid.parts[:20]:
        assert p.solid.label == p.name
        assert p.solid.color is not None
        assert PART_COLORS.get(p.kind) is not None
    step_out = tmp_path / "bizen.step"
    bd.export_step(fujiwara_solid.compound, str(step_out))
    step_text = step_out.read_text(encoding="utf-8", errors="replace")
    assert "flue damper plate" in step_text
    assert "chimney base" in step_text
    assert "himitsu roof slab" in step_text

    # Helper branch variants: no-brick door assembly & zero-overcoat build & fine dogi steps
    open_cut, open_parts = bizen._door_assembly(  # pyright: ignore[reportPrivateUsage]
        "open-test",
        "brick",
        "brick",
        hw_k,
        g.wall_thickness,
        g.overcoat,
        g.door_brick,
        g.door_arch,
        g.y_mid1 + g.kedo_door_offset,
        g.kedo_door_width,
        g.kedo_door_height,
        g.kedo_floor,
        laid.Shape("b", g.brick_length, g.brick_width, g.brick_thickness),
        g.y_mid1 + g.kedo_takiguchi_offset,
        g.kedo_floor + g.kedo_takiguchi_height,
        g.kedo_takiguchi_diameter,
        has_door_brick=False,
    )
    assert open_cut.volume > 0.0
    assert all(p.kind == bizen.ARCH_KIND for p in open_parts)

    bare_kiln = varied(BIZEN, {"overcoat.thickness": "0 in"})
    assert isinstance(bare_kiln, BizenKiln)
    bare_g = BizenGeometry.of(bare_kiln)
    assert bare_g.overcoat == 0.0
    bare_overcoat = bizen._hillside_and_overcoat(bare_g, (open_cut,))  # pyright: ignore[reportPrivateUsage]
    assert all(p.kind == bizen.HILL_KIND for p in bare_overcoat)

    many_steps_kiln = varied(BIZEN, {"dogi.step_tiers": "10"})
    assert isinstance(many_steps_kiln, BizenKiln)
    dg_fine, _ = bizen._dogi_parts(BizenGeometry.of(many_steps_kiln), many_steps_kiln)  # pyright: ignore[reportPrivateUsage]
    assert any(p.name == "dogi step floor 10" for p in dg_fine)


@pytest.mark.geometry
def test_bizen_drawing_and_label_clashes(
    fujiwara_kiln: BizenKiln, fujiwara_solid: Solid[BizenGeometry]
) -> None:
    fig = bizen_drawing.draw(fujiwara_kiln, fujiwara_solid)
    assert label_clashes(fig) == []
    assert geometry_label_clashes(fig) == []


@pytest.mark.geometry
def test_bizen_heat_report_and_chart(
    fujiwara_kiln: BizenKiln, fujiwara_report: bizen_report.BizenReport
) -> None:
    assert len(fujiwara_report.checks) == 13
    assert all(c.verdict == "agrees" for c in fujiwara_report.checks)
    data = fujiwara_report.to_dict()
    assert inches(data["geometry"]["brick_length_total_m"]) == pytest.approx(310.0)
    assert len(data["unmodeled"]) == 3
    json.dumps(data, allow_nan=False)

    md = fujiwara_report.markdown()
    assert "## Unmodeled observations" in md
    assert "himitsu" in md
    assert "takiguchi" in md

    fig = bizen_report.heat_chart(fujiwara_kiln, fujiwara_report)
    assert len(fig.axes) == 2

    sp = bizen_heat.settled(fujiwara_kiln, fujiwara_kiln.rating.temperature.kelvin())
    assert sp.air > 0.0

    # Empty unmodeled list omits Unmodeled observations section cleanly
    no_unmodeled = dataclasses.replace(
        fujiwara_report, kiln=fujiwara_kiln.model_copy(update={"unmodeled": ()})
    )
    assert "## Unmodeled observations" not in no_unmodeled.markdown()

    # No-overcoat region variant and missing specific-heat guard
    bare_kiln = varied(BIZEN, {"overcoat.thickness": "0 in"})
    assert isinstance(bare_kiln, BizenKiln)
    assert len(bizen_heat.regions(bare_kiln)) == 5
    with pytest.raises(ValueError, match="has no sourced specific heat"):
        bizen_heat._charge("kast-o-lite-26-li-plus", 0.1)  # pyright: ignore[reportPrivateUsage]

    # Low-rating wider-chimney real solve exercises agreed heat check & None printed fields
    easy_kiln = varied(
        BIZEN,
        {"chimney.bore_diameter": "16 in", "rating.temperature": "1500 degF"},
    ).model_copy(update={"printed": BizenPrinted()})
    assert isinstance(easy_kiln, BizenKiln)
    easy_rep = bizen_report.report(easy_kiln, object())
    assert easy_rep.checks == ()
    assert easy_rep.rules[0].verdict == "agrees"
    assert easy_rep.firing.reached
