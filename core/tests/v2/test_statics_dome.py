"""v2 statics: domes of revolution as rigid rings with hoop compression (dome.py), against
published least thicknesses (domes-over-doors.md §D1; engine-v2-negative-cases.md N2) and pure
``KilnSpec`` round kilns (``from_spec.py``)."""

import math
from dataclasses import replace

import pytest

from kilndesigner.v2.spec import DEFAULT_DESIGN2_DIR, Band, LayerSpec, load_spec
from kilndesigner.v2.statics.dome import (
    DomeShell,
    least_thickness,
    problem,
    section,
    springing_thrust,
    stand_ins,
    stands,
)
from kilndesigner.v2.statics.from_spec import statics_from_spec
from kilndesigner.v2.statics.rigid import Status, assemble, force_on, solve
from kilndesigner.v2.statics.sources import PSI
from kilndesigner.v2.statics.types import ON_STAND_IN

IN = 0.0254


def test_a_hemisphere_needs_four_per_cent() -> None:
    """With hoop compression the hemisphere needs t/R 0.0428 of its mid-surface radius: Heyman's
    0.042, Nodargi and Bisegna's refined 0.04284. Cracked into lunes the same: hoop compression is
    never active at the limit, and Heyman's 0.042 negated hoop forces (Lau's 0.069 is his
    program's conservative search edge, Lau 2006 p.55; masonry-statics.md M3)."""
    hoops = least_thickness(1.0, math.pi / 2, 2000.0, 0.6, True)
    assert hoops == pytest.approx(0.04284, abs=2e-4)
    assert least_thickness(1.0, math.pi / 2, 2000.0, 0.6, False) == pytest.approx(hoops, rel=1e-3)


def test_n2_a_hemisphere_a_inch_thick_falls() -> None:
    """N2: singh-coal's dome as a 1 in hemisphere, t/R 0.024, has no admissible state, with or
    without hoop force; t/R 0.10 stands, its least thrust 19.5 % of its weight (the TNA's 19.8 %,
    Lau's 'about 20 %', masonry-statics.md M2–M3)."""
    thin = DomeShell.hemisphere(1.0, 0.024, 2000.0)
    assert not stands(thin, 0.6, True)
    assert not stands(thin, 0.6, False)
    shell = DomeShell.hemisphere(1.0, 0.10, 2000.0)
    assert stands(shell, 0.6)
    assert springing_thrust(shell, 0.6) / shell.weight == pytest.approx(0.195, abs=0.005)
    assert math.isnan(springing_thrust(thin, 0.6))
    assert math.isnan(least_thickness(1.0, math.pi / 2, 2000.0, 0.05))  # slides at any thickness


def test_a_dome_on_a_wall_with_a_band() -> None:
    """A shallow cap (84 in across, 24 in rise, 9 in) on a 4½ in wall 60 in high doesn't stand;
    a band at the springline holds it, pulling the least it must."""
    shell = DomeShell.from_span_rise(84 * IN, 24 * IN, 9 * IN, 2050.0, rings=30)
    wall = (4.5 * IN, 60 * IN, 2050.0, 24)
    assert solve(problem(section(shell, True, wall), 0.6)).status is Status.INFEASIBLE
    banded = section(shell, True, wall, band=60 * IN)
    p = problem(banded, 0.6)
    pull = solve(p, force_on(assemble(p), banded, "band", 0), 1)
    assert pull.status is Status.OPTIMAL
    assert pull.value > 0  # the wall pushes out on the band: its tension per radian
    low = section(shell, True, wall, band=30 * IN)  # halfway down: the wall above it overturns
    assert solve(problem(low, 0.6)).status is Status.INFEASIBLE
    loaded = section(shell, True, overburden=[(2 * IN, 500.0)])
    assert all(len(b.loads) == 1 for b in loaded.bodies if b.tag == "ring")
    half = DomeShell.hemisphere(1.0, 0.1, 2000.0, rings=20)  # springs level from its wall's top
    level = section(half, True, (0.3, 0.5, 2000.0, 4))
    assert not any(b.tag == "skewback" for b in level.bodies)
    assert solve(problem(level, 0.6)).status is Status.OPTIMAL


def test_shells_need_their_sizes() -> None:
    with pytest.raises(ValueError, match="positive"):
        DomeShell(1.0, 0.0, 1.0, 2000.0)
    with pytest.raises(ValueError, match="equator"):
        DomeShell(1.0, 0.1, 2.0, 2000.0)
    with pytest.raises(ValueError, match="two rings"):
        DomeShell(1.0, 0.1, 1.0, 2000.0, rings=1)
    with pytest.raises(ValueError, match="rise"):
        DomeShell.from_span_rise(1.0, 0.6, 0.1, 2000.0)


def test_the_round_kilns_domes_stand() -> None:
    """singh-coal (84 in across, 24 in rise, 13½–14 in wall, pp.133–135) stands cold and hot as a
    dome of revolution; breda-bottle refuses honestly where its dome brick and thickness aren't
    given (ADR 0018); mixed-material round walls and unknown roofs are refused with their reason."""
    sc = load_spec(DEFAULT_DESIGN2_DIR / "singh-coal.yaml")
    r = statics_from_spec(sc)
    assert "dome" in r.kind
    assert r.all_stand is True
    assert r.stands == {"cold": True, "hot": True}
    assert r.missing is None
    assert r.numbers["springing push, cold"] > 0
    assert r.numbers["springing push, hot"] > 0
    assert r.steps[0].name == "Dome of revolution (cold)"

    bb = load_spec(DEFAULT_DESIGN2_DIR / "breda-bottle.yaml")
    r_bb = statics_from_spec(bb)
    assert "dome" in r_bb.kind
    assert r_bb.all_stand is None
    assert r_bb.stands == {"cold": None, "hot": None}
    assert "not mapped" in str(r_bb.missing)
    r_bb_mapped = statics_from_spec(
        bb, material_map={"dome.lining.0": "firebrick-medium-duty-smithfield"}
    )
    assert r_bb_mapped.all_stand is None
    assert "thickness" in str(r_bb_mapped.missing)

    ch = sc.chambers[0]
    wall = ch.walls[0]
    mixed_wall = replace(
        wall,
        layers=(
            replace(wall.layers[0], thickness=Band(13.5 * IN, 13.5 * IN, 13.5 * IN)),
            LayerSpec("ifb-k23", "ifb-k23", None, Band(4.5 * IN, 4.5 * IN, 4.5 * IN), None, None),
        ),
    )
    mixed = replace(sc, chambers=(replace(ch, walls=(mixed_wall,)),))
    r_mixed = statics_from_spec(mixed)
    assert r_mixed.kind == "dome"
    assert r_mixed.all_stand is None
    assert "several materials" in str(r_mixed.missing)

    r_unknown = statics_from_spec(replace(sc, roofs=(replace(sc.roofs[0], form=None),)))
    assert r_unknown.kind == "unknown roof"
    assert r_unknown.all_stand is None
    assert r_unknown.missing is not None


def test_hot_crushing_at_the_domes_joints() -> None:
    """Hot, each masonry joint takes the C16 stand-in of its bodies' materials as a stress block,
    its depth per radian the arc at its mean distance from the axis; the hoops and the band none.
    IFB's 10 psi and dense brick's 25 psi (C16's loads), a castable none."""
    dense = "firebrick-medium-duty-smithfield"
    assert stand_ins("ifb-k23", "ifb-k23") == {
        "ring": 10 * PSI, "skewback": 10 * PSI, "wall": 10 * PSI}  # fmt: skip
    assert stand_ins(dense, dense)["ring"] == pytest.approx(25 * PSI)
    assert set(stand_ins("kast-o-lite-26-li-plus", dense)) == {"skewback", "wall"}
    shell = DomeShell.from_span_rise(84 * IN, 24 * IN, 9 * IN, 2085.0, rings=20)
    wall = (13.5 * IN, 48 * IN, 2085.0, 19)
    sec = section(shell, True, wall)
    first = sec.joints[0]
    s = math.sin(shell.springing / 20)
    assert first.depth == pytest.approx((2 * shell.radius + shell.thickness) / 2 * s)
    beds = [j for j in sec.joints if sec.bodies[j.b].tag == "wall" and j.planar]
    x_in = shell.radius * math.sin(shell.springing)
    assert all(j.depth == pytest.approx(x_in + 13.5 * IN / 2) for j in beds)
    hot = problem(sec, 0.5, stand_ins(dense, dense))
    hoops = [k for k, j in enumerate(sec.joints) if sec.bodies[j.a].tag == "hoop"]
    assert all(hot.crush[k] is None for k in hoops)
    assert solve(hot).status is Status.OPTIMAL
    crushed = problem(sec, 0.5, {"ring": 1000.0})  # 1 kPa: the shell can't carry itself
    assert solve(crushed).status is Status.INFEASIBLE


def test_a_hot_dome_verdict_resting_on_the_stand_ins_alone_isnt_given() -> None:
    """A 50 ft hemisphere of dense firebrick, 18 in thick on a 36 in wall (singh-coal grown): it
    stands cold; hot, with the 25 psi C16 stand-in there is no admissible state, with compression
    unlimited one; the stand-in being a lower bound on the brick's hot strength, the hot verdict
    isn't given."""
    sc = load_spec(DEFAULT_DESIGN2_DIR / "singh-coal.yaml")
    dense = "firebrick-medium-duty-smithfield"
    ch = sc.chambers[0]
    rf = sc.roofs[0]
    wall = ch.walls[0]
    big = replace(
        sc,
        chambers=(
            replace(
                ch,
                diameter=Band(50 * 12 * IN, 50 * 12 * IN, 50 * 12 * IN),
                walls=(
                    replace(
                        wall,
                        layers=(
                            replace(
                                wall.layers[0],
                                material=dense,
                                library=dense,
                                thickness=Band(36 * IN, 36 * IN, 36 * IN),
                            ),
                        ),
                    ),
                ),
            ),
        ),
        roofs=(
            replace(
                rf,
                rise=Band(299 * IN, 299 * IN, 299 * IN),
                linings=(
                    replace(
                        rf.linings[0],
                        layers=(
                            replace(
                                rf.linings[0].layers[0],
                                material=dense,
                                library=dense,
                                thickness=Band(18 * IN, 18 * IN, 18 * IN),
                            ),
                        ),
                    ),
                ),
            ),
        ),
    )
    r = statics_from_spec(big)
    assert r.kind == "dome of revolution"
    assert r.stands == {"cold": True, "hot": None}
    assert r.all_stand is None
    assert r.missing == ON_STAND_IN
    assert "hot crushing strength" in str(r.missing)
