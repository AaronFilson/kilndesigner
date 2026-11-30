"""Tests for the V2-1 shared contract (``kilndesigner.v2.spec``)."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.design2 import parse
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    KilnSpec,
    LayerSpec,
    LiningSpec,
    RoofSpec,
    from_design,
    load_spec,
    reference_facts,
    reference_specs,
)


def _walk_bands(obj: Any) -> list[Band]:
    if isinstance(obj, Band):
        return [obj]
    if isinstance(obj, tuple | list):
        out: list[Band] = []
        for item in obj:  # pyright: ignore[reportUnknownVariableType]
            out.extend(_walk_bands(item))
        return out
    if hasattr(obj, "__dataclass_fields__"):
        out = []
        for field_name in obj.__dataclass_fields__:
            out.extend(_walk_bands(getattr(obj, field_name)))
        return out
    return []


def test_band_properties_and_validation() -> None:
    b_exact = Band(lo=1.0, hi=1.0)
    assert b_exact.exact
    assert b_exact.mid == pytest.approx(1.0)
    assert b_exact.point == pytest.approx(1.0)

    b_nom = Band(lo=1.0, hi=3.0, nominal=1.5)
    assert not b_nom.exact
    assert b_nom.mid == pytest.approx(2.0)
    assert b_nom.point == pytest.approx(1.5)

    b_inf = Band(lo=-math.inf, hi=2.0)
    assert not b_inf.exact

    with pytest.raises(ValueError, match="exceeds upper bound"):
        Band(lo=2.0, hi=1.0)
    with pytest.raises(ValueError, match="exceeds upper bound"):
        Band(lo=math.inf, hi=2.0)


def test_all_52_reference_kilns_resolve_cleanly() -> None:
    specs = reference_specs()
    assert len(specs) == 52
    for kid, spec in specs.items():
        assert isinstance(spec, KilnSpec)
        assert spec.id == kid
        assert spec.mode == "reference"
        assert len(spec.chambers) >= 1
        for b in _walk_bands(spec):
            if math.isfinite(b.lo) and math.isfinite(b.hi):
                assert b.lo <= b.hi + 1e-12

    fast = specs["fast-fire"]
    fch = fast.chamber("chamber")
    assert fch.floor_lining is not None
    assert len(fch.floor_lining.layers) >= 1
    assert len(fch.floor_stretches) >= 1
    assert len(fast.bag_walls) >= 1
    assert fast.bag_walls[0].plan is not None
    assert fast.chimneys[0].y_centre is not None
    assert any(ch.x_centre is not None for sp in specs.values() for ch in sp.chimneys)
    assert any(re.size is not None for re in fast.restraints)

    church = specs["church-skaelskor"]
    assert len(church.shells) >= 1
    assert church.shells[0].finish is not None
    assert len(church.shells_covering("vault-anagama")) >= 1

    anderson = specs["fast-fire-anderson"]
    assert anderson.site is not None
    assert anderson.site.elevation is not None
    assert anderson.site.elevation.point == pytest.approx(2621.28, abs=1.0)

    conrad = specs["conrad-teardrop"]
    assert len(conrad.chamber("chamber").outline) >= 1
    assert len(conrad.roofs[0].stations) >= 1
    assert any(op.head_ring is not None for op in conrad.openings)

    breda = specs["breda-bottle"]
    assert any(op.head_rise is not None for op in breda.openings)
    assert any(op.bearing is not None for op in breda.openings)
    assert any(op.pattern is not None and op.pattern.kind == "ring" for op in breda.openings)

    bowen = specs["bowen-mountain"]
    assert any(op.bricking is not None for op in bowen.openings)

    oil = specs["olsen-oil-drip"]
    assert oil.fuels[0].heating_value_volume is not None
    assert len(oil.fuels[0].composition) >= 1

    assert any(
        op.pattern is not None and op.pattern.kind == "evenly" for op in specs["bidai"].openings
    )
    assert any(
        op.pattern is not None and op.pattern.kind == "grid"
        for op in specs["falcone-pompeii"].openings
    )
    assert any(
        op.pattern is not None and op.pattern.kind == "row"
        for op in specs["ellington-new-hog"].openings
    )

    tamba = specs["tamba"]
    assert tamba.walls[0].z_foot is not None
    assert any(
        w.x_face is not None and w.z_top is not None for sp in specs.values() for w in sp.walls
    )


def test_load_spec_and_reference_facts() -> None:
    fast = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    assert fast.id == "fast-fire"
    assert len(fast.chambers) == 1
    w = fast.chamber("chamber").width
    assert w is not None
    assert w.point == pytest.approx(0.9144, abs=1e-3)
    with pytest.raises(KeyError, match="no chamber named"):
        fast.chamber("nonexistent")

    assert len(fast.roofs_over("chamber")) == 1
    assert len(fast.fireboxes_for("chamber")) == 2
    assert len(fast.restraints_on("chamber")) >= 1
    assert len(fast.openings_on("chamber", "exit-flue")) >= 1
    assert len(fast.openings_on("chamber")) >= len(fast.openings_on("chamber", "exit-flue"))
    assert fast.firing is not None
    assert len(fast.firing.targets) >= 1

    facts = reference_facts(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    assert len(facts) > 100


@pytest.mark.parametrize(
    ("kid", "chambers", "roof_form"),
    [
        ("fast-fire", 1, "vault"),
        ("kitade-tojilo", 2, "vault"),
        ("tamba", 6, "vault"),
        ("singh-lowfire", 1, "open"),
        ("olsen-kit-24", 1, "vault"),
        ("electric-car-45", 1, None),
        ("olsen-oil-drip", 1, None),
        ("breda-bottle", 1, "dome"),
        ("fujiwara-bizen", 4, "vault"),
        ("kenzan-muffle", 2, "open"),
        ("miravet", 2, "dome"),
    ],
)
def test_representative_reference_kilns_across_categories(
    kid: str, chambers: int, roof_form: str | None
) -> None:
    spec = load_spec(DEFAULT_DESIGN2_DIR / f"{kid}.yaml")
    assert len(spec.chambers) == chambers
    assert any(rf.form == roof_form for rf in spec.roofs)


def test_special_kiln_structures_preserved() -> None:
    singh = load_spec(DEFAULT_DESIGN2_DIR / "singh-lowfire.yaml")
    assert singh.roofs[0].cover_thickness is not None
    assert singh.roofs[0].cover_share is not None
    assert singh.firing is not None
    assert singh.firing.targets[0].temperature is not None

    kit24 = load_spec(DEFAULT_DESIGN2_DIR / "olsen-kit-24.yaml")
    assert len(kit24.burners) == 1
    assert any("fuel" in m.path for m in kit24.missing)

    ecar = load_spec(DEFAULT_DESIGN2_DIR / "electric-car-45.yaml")
    assert len(ecar.elements) == 1
    assert ecar.elements[0].surfaces == (("chamber", "left"), ("chamber", "right"))
    assert any("elements.power" in m.path for m in ecar.missing)

    oil = load_spec(DEFAULT_DESIGN2_DIR / "olsen-oil-drip.yaml")
    assert len(oil.oil_drips) == 1
    assert oil.oil_drips[0].count is not None

    tamba = load_spec(DEFAULT_DESIGN2_DIR / "tamba.yaml")
    assert tamba.climb is not None
    assert len(tamba.walls) >= 1


def test_missing_not_given_and_open_conflict_recorded(tmp_path: Path) -> None:
    yaml_text = (
        "schema: 2\n"
        "name: Minimal Spec Kiln\n"
        "mode: user\n"
        "frame:\n"
        "  origin: floor corner\n"
        "  front: stoking side\n"
        "parts:\n"
        "  chamber:\n"
        "    kind: chamber\n"
        "    plan: rectangle\n"
        "    length: 36 in\n"
        "    width: 30 in\n"
        "    x_from:\n"
        "      from: origin\n"
        "      by: 0 in\n"
        "    y_centre:\n"
        "      from: origin\n"
        "      by: 0 in\n"
        "    floor:\n"
        "      stretches:\n"
        "        main:\n"
        "          z:\n"
        "            from: origin\n"
        "            by: 0 in\n"
        "          z_end:\n"
        "            from: origin\n"
        "            by: 0 in\n"
        "      below: ground\n"
        "  wall-mid:\n"
        "    kind: wall\n"
        "    between: [chamber, outside]\n"
        "    runs: across\n"
        "    x_face:\n"
        "      from: chamber.back\n"
        "      by: 0 in\n"
        "    y_from:\n"
        "      from: chamber.right\n"
        "      by: 0 in\n"
        "    y_to:\n"
        "      from: chamber.left\n"
        "      by: 0 in\n"
        "    z_foot:\n"
        "      from: origin\n"
        "      by: 0 in\n"
        "    z_top:\n"
        "      from: origin\n"
        "      by: 36 in\n"
        "    lining:\n"
        "      not_given:\n"
        "        kind: not-printed\n"
        "        says: thickness unknown\n"
        "  chim:\n"
        "    kind: chimney\n"
        "    stands: beside\n"
        "    height:\n"
        "      readings:\n"
        "        - id: r1\n"
        "          value: 8 ft\n"
        "          taken: false\n"
        "        - id: r2\n"
        "          value: 10 ft\n"
        "          taken: false\n"
        "      question: h-q\n"
        "questions:\n"
        "  h-q:\n"
        "    ask: chimney height\n"
    )
    f = tmp_path / "min.yaml"
    f.write_text(yaml_text, encoding="utf-8")
    spec = from_design(parse(yaml_text))
    assert spec.id == "minimal spec kiln"
    assert spec.firing is None
    assert len(spec.walls) == 1
    assert spec.walls[0].thickness is None
    assert len(spec.chimneys) == 1
    assert spec.chimneys[0].height is not None
    assert spec.chimneys[0].height.lo == pytest.approx(8 * 0.3048)
    assert spec.chimneys[0].height.hi == pytest.approx(10 * 0.3048)
    assert spec.chimneys[0].height.nominal is None
    assert spec.chamber_height("chamber") is None
    reasons = " | ".join(m.reason for m in spec.missing)
    assert "not given" in reasons
    assert (
        "readings" in reasons
        or "conflict" in reasons
        or "chim.height" in " ".join(m.path for m in spec.missing)
    )
    # Non-reference file in folder is skipped cleanly by reference_specs
    (tmp_path / "other.yaml").write_text("schema: 2\nname: Skip\nmode: user\n", encoding="utf-8")
    assert reference_specs(tmp_path) == {}


def test_conflict_envelopes_and_derived_dimensions() -> None:
    fast = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    fast_ch = fast.chamber("chamber")
    assert fast_ch.length is not None
    assert fast_ch.length.nominal is None
    assert fast_ch.length.lo < fast_ch.length.hi
    fast_h = fast.chamber_height("chamber")
    assert fast_h is not None
    assert fast_h.lo > 0.5
    sides = next(w for w in fast_ch.walls if w.name == "sides")
    assert sides.total_thickness is None
    assert sides.known_thickness is not None
    assert sides.known_thickness.point == pytest.approx(0.1143, abs=1e-4)

    anagama = load_spec(DEFAULT_DESIGN2_DIR / "anagama-hole.yaml")
    assert anagama.chimneys[0].height is not None
    assert anagama.climb_degrees is not None
    assert anagama.climb_degrees.point == pytest.approx(25.0, abs=0.2)

    kato = load_spec(DEFAULT_DESIGN2_DIR / "kato-coal.yaml")
    assert kato.roofs[0].rise is not None
    assert kato.roofs[0].rise.lo > 0.0


def test_derived_property_fallbacks() -> None:
    lin_total = LiningSpec(
        name="wall",
        faces=(),
        z_from=None,
        z_to=None,
        total_thickness=Band(lo=0.2, hi=0.2, nominal=0.2),
        layers=(),
        backing_by=None,
        backing_part=None,
    )
    assert lin_total.known_thickness == Band(lo=0.2, hi=0.2, nominal=0.2)

    lin_unknown = LiningSpec(
        name="wall",
        faces=(),
        z_from=None,
        z_to=None,
        total_thickness=None,
        layers=(
            LayerSpec(
                material="brick",
                library=None,
                mix=None,
                thickness=None,
                role=None,
                bonded=None,
            ),
        ),
        backing_by=None,
        backing_part=None,
    )
    assert lin_unknown.known_thickness is None

    fast = load_spec(DEFAULT_DESIGN2_DIR / "fast-fire.yaml")
    assert replace(fast, climb=None).climb_degrees is None

    ch = fast.chambers[0]
    z0 = Band(lo=0.0, hi=0.0, nominal=0.0)

    no_floor = replace(fast, chambers=(replace(ch, z_floor=None), *fast.chambers[1:]))
    assert no_floor.chamber_height(ch.name) is None

    with_top = replace(
        fast,
        chambers=(
            replace(ch, z_floor=z0, z_top=Band(lo=1.5, hi=1.5, nominal=1.5)),
            *fast.chambers[1:],
        ),
    )
    h_top = with_top.chamber_height(ch.name)
    assert h_top is not None
    assert h_top.point == pytest.approx(1.5)

    wall_with_z_to = replace(ch.walls[0], z_to=Band(lo=1.2, hi=1.2, nominal=1.2))
    from_walls = replace(
        fast,
        chambers=(replace(ch, z_floor=z0, z_top=None, walls=(wall_with_z_to,)), *fast.chambers[1:]),
        roofs=(),
    )
    h_walls = from_walls.chamber_height(ch.name)
    assert h_walls is not None
    assert h_walls.point == pytest.approx(1.2)

    crown_roof = RoofSpec(
        name="crown",
        over=(ch.name,),
        form="catenary",
        floor_of=None,
        profile=None,
        spans=None,
        springings=(),
        rise=None,
        z_crown=Band(lo=1.8, hi=1.8, nominal=1.8),
        x_crown=None,
        cover_thickness=None,
        cover_share=None,
        linings=(),
        crosses=None,
    )
    from_crown = replace(
        fast,
        chambers=(replace(ch, z_floor=z0, z_top=None, walls=()), *fast.chambers[1:]),
        roofs=(crown_roof,),
    )
    h_crown = from_crown.chamber_height(ch.name)
    assert h_crown is not None
    assert h_crown.point == pytest.approx(1.8)

    empty_h = replace(
        fast,
        chambers=(replace(ch, z_floor=z0, z_top=None, walls=()), *fast.chambers[1:]),
        roofs=(),
    )
    assert empty_h.chamber_height(ch.name) is None


def test_user_site_target_time_and_patterns() -> None:
    cat = load_spec(DEFAULT_DESIGN2_DIR / "example-catenary-gas-kiln.yaml")
    assert cat.site is not None
    assert cat.site.coldest is not None
    assert cat.site.coldest.point == pytest.approx(266.48, abs=0.5)

    pw = load_spec(DEFAULT_DESIGN2_DIR / "example-olsen-32cuft-propane-wood-fastfire.yaml")
    assert pw.firing is not None
    assert pw.firing.target_time is not None
    assert pw.site is not None
    assert pw.site.wood_library is not None

    up = load_spec(DEFAULT_DESIGN2_DIR / "updraft-test-1.yaml")
    assert any(op.pattern is not None and op.pattern.kind == "loop" for op in up.openings)

    between_yaml = (
        "schema: 2\n"
        "name: Between Pattern Test\n"
        "mode: user\n"
        "frame: {origin: corner, front: firebox}\n"
        "datums:\n"
        "  floor: {axis: z, is: floor, at: origin}\n"
        "site:\n"
        "  elevation: 500 m\n"
        "parts:\n"
        "  chamber:\n"
        "    kind: chamber\n"
        "    plan: rectangle\n"
        "    length: 36 in\n"
        "    width: 30 in\n"
        "    x_from: {from: origin, by: 0 in}\n"
        "    y_centre: {from: origin, by: 0 in}\n"
        "    floor:\n"
        "      stretches:\n"
        "        main: {z: {from: origin, by: 0 in}, z_end: {from: origin, by: 0 in}}\n"
        "      below: ground\n"
        "  ports:\n"
        "    kind: opening\n"
        "    role: spy-hole\n"
        "    in: {part: chamber, face: left}\n"
        "    width: 2 in\n"
        "    height: 2 in\n"
        "    count: 3\n"
        "    z: {from: origin, by: 12 in}\n"
        "    z_point: foot\n"
        "    pattern: {type: row, axis: x, first: {from: chamber.front, by: 6 in}, pitch: 9 in}\n"
        "    members: [{n: 1}, {n: 2}, {n: 3}]\n"
        "  gaps-flue:\n"
        "    kind: flue\n"
        "    form: channel\n"
        "    joins: [chamber, outside]\n"
        "    axis: y\n"
        "    width: 3 in\n"
        "    height: 3 in\n"
        "    count: 2\n"
        "    pattern: {type: between, of: ports}\n"
        "    members: [{n: 1}, {n: 2}]\n"
    )
    sp = from_design(parse(between_yaml))
    assert sp.site is not None
    assert sp.site.elevation is not None
    assert sp.site.elevation.point == pytest.approx(500.0)
    assert sp.flues[0].pattern is not None
    assert sp.flues[0].pattern.kind == "between"
    assert sp.flues[0].pattern.of == "ports"
    assert len(sp.flues[0].members) == 2
