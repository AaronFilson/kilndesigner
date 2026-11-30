"""Tests for the V2-1 shared contract (``kilndesigner.v2.spec``)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from kilndesigner.design2 import parse
from kilndesigner.v2.spec import (
    DEFAULT_DESIGN2_DIR,
    Band,
    KilnSpec,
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
    assert spec.chimneys[0].height is None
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
