"""Tests for Design 3 brick-by-brick cross-draft kilns (geometry, solid, heat, report, drawing)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from kilndesigner.resolved import crossdraft_heat as heat
from kilndesigner.resolved import laid
from kilndesigner.resolved.build import build_kiln, load
from kilndesigner.resolved.crossdraft import (
    CrossdraftGeometry,
    CrossdraftKiln,
    build,
    cut_rect_opening,
)
from kilndesigner.resolved.crossdraft_drawing import draw
from kilndesigner.resolved.crossdraft_report import CrossdraftReport, report
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.solid import overlaps, pieces
from kilndesigner.units import si

ROOT = Path(__file__).parents[3]
MODELS = (
    "bowen-mountain",
    "chappell-domura",
    "olsen-crossdraft-36",
    "pnw-hybrid-crossdraft",
)


def _load_dict(stem: str) -> dict[str, Any]:
    path = ROOT / "examples" / "resolved" / f"{stem}.yaml"
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    return data


def _variant(stem: str, **updates: Any) -> CrossdraftKiln:
    data = _load_dict(stem)
    for dotted, val in updates.items():
        parts = dotted.split(".")
        target: dict[str, Any] = data
        for part in parts[:-1]:
            if part not in target or target[part] is None:
                target[part] = {}
            target = target[part]
        key = parts[-1]
        if val is None:
            target[key] = None
        elif isinstance(val, dict):
            target[key] = val
        else:
            target[key] = {"value": val, "choice": "test override"}
    return CrossdraftKiln.model_validate(data)


@pytest.mark.parametrize("stem", MODELS)
def test_all_crossdraft_models_build_clean_solids_and_sheets(stem: str) -> None:
    kiln = load(ROOT / "examples" / "resolved" / f"{stem}.yaml")
    assert isinstance(kiln, CrossdraftKiln)
    solid = build(kiln)
    assert len(solid.parts) > 200
    assert overlaps(solid) == []
    masonry = [
        p.solid
        for p in solid.parts
        if p.kind not in {"steel", "hardware", "burner", "manifold", "damper"}
    ]
    assert len(pieces(masonry)) == 1
    assert len(pieces([p.solid for p in solid.parts])) == 1
    fig = draw(kiln, solid)
    try:
        assert label_clashes(fig) == []
        assert geometry_label_clashes(fig) == []
    finally:
        fig.clear()


@pytest.mark.parametrize("stem", MODELS)
def test_all_crossdraft_models_fire_to_cone_10_and_report(stem: str, tmp_path: Path) -> None:
    kiln = load(ROOT / "examples" / "resolved" / f"{stem}.yaml")
    assert isinstance(kiln, CrossdraftKiln)
    solid = build(kiln)
    rep = report(kiln, solid)
    assert isinstance(rep, CrossdraftReport)
    assert rep.flame.kept(kiln.rating.temperature.kelvin()) >= rep.loss.total * 0.99
    assert rep.firing.points[-1].chamber > 1400.0
    if stem == "pnw-hybrid-crossdraft":
        assert rep.firing.reached
        assert rep.empty.reached
    assert rep.path.gas > rep.path.air > 0
    assert rep.path.surplus > -5.0
    md = rep.markdown()
    assert kiln.name in md
    d = rep.to_dict()
    assert d["name"] == kiln.name
    assert d["steady_loss"]["total_W"] > 0
    if stem == "pnw-hybrid-crossdraft":
        built_rep, files = build_kiln(ROOT / "examples" / "resolved" / f"{stem}.yaml", tmp_path)
        assert built_rep.firing.reached
        assert len(files) >= 6


def test_olsen_36_bare_dense_loses_more_heat_and_fails_cone_10() -> None:
    backed = load(ROOT / "examples" / "resolved" / "olsen-crossdraft-36.yaml")
    assert isinstance(backed, CrossdraftKiln)
    bare = _variant(
        "olsen-crossdraft-36",
        **{
            "chamber.backup": "0 in",
            "chamber.backup_material": None,
            "arch.backup": "0 in",
            "arch.backup_material": None,
            "floor.backup": "0 in",
            "floor.backup_material": None,
            "door.thickness": "4.5 in",
            "door.material": "firebrick-medium-duty-smithfield",
        },
    )
    rating = backed.rating.temperature.kelvin()
    assert heat.wall_cold_face(bare, rating) > heat.wall_cold_face(backed, rating)
    assert heat.steady_loss(bare, rating).total > heat.steady_loss(backed, rating).total * 2.0
    bare_fired = heat.fire(bare, limit_hours=15.0)
    assert not bare_fired.reached


def test_solid_variants_left_door_backup_pit_and_no_collection_box() -> None:
    # Left door with backup wythes + depressed pit floor + backup floor + no collection box
    left_pit = _variant(
        "bowen-mountain",
        **{
            "door.side": "left",
            "door.from_front": "36 in",
            "chamber.backup": "4.5 in",
            "chamber.backup_material": "ifb-k23",
            "floor.backup": "2.5 in",
            "floor.backup_material": "ifb-k23",
            "firebox.pit_depth": "12 in",
            "arch.backup": "2 in",
            "arch.backup_material": "kaowool-blanket-8pcf",
            "chimney.box_depth": "0 in",
            "frame": None,
        },
    )
    solid = build(left_pit)
    assert overlaps(solid) == []
    assert any(p.name.startswith("left pit backup") for p in solid.parts)
    assert any(p.name == "firebox pit backup" for p in solid.parts)
    assert any(p.kind == "door" for p in solid.parts)
    # Across arch without skewbacks overhang + shallow pit + odd ports_in_door + exact door height
    thin_across = _variant(
        "pnw-hybrid-crossdraft",
        **{
            "chamber.wall": "0.5 in",
            "chamber.backup": "0 in",
            "chamber.backup_material": None,
            "arch.rise": "14 in",
            "arch.thickness": "4.5 in",
            "arch.backup": "0 in",
            "arch.backup_material": None,
            "door.height": "40 in",
            "ports.burner_count": 5,
            "ports.port_z": "0.5 in",
            "ports.port_height": "1.5 in",
        },
    )
    assert len(build(thin_across).parts) > 50
    shallow_pit = _variant(
        "bowen-mountain",
        **{
            "arch.spans": "across",
            "arch.rise": "12 in",
            "firebox.pit_depth": "3 in",
            "ports.port_z": "-3 in",
            "door.height": "18 in",
        },
    )
    assert len(build(shallow_pit).parts) > 50
    # Draw and path with box_depth=0 & tight setting area fallback
    tight = _variant(
        "bowen-mountain",
        **{
            "chimney.box_depth": "0 in",
            "setting.width": "35 in",
            "setting.height": "17.9 in",
            "site.elevation": "6000 ft",
            "burners.rating_each": "45000 Btu/hr",
        },
    )
    sea = _variant("bowen-mountain", **{"burners.rating_each": "45000 Btu/hr"})
    gp_alt = heat.gas_path(tight, tight.rating.temperature.kelvin())
    gp_sea = heat.gas_path(sea, sea.rating.temperature.kelvin())
    assert gp_alt.surplus < gp_sea.surplus
    # Report with over-temperature brick material and deficit draft path
    hot_fail = _variant(
        "olsen-crossdraft-36",
        **{
            "chamber.material": "building-brick-common",
            "burners.firing_rate": None,
            "burners.rating_each": "60000 Btu/hr",
            "chimney.height": "4 ft",
            "chimney.width": "6 in",
            "chimney.depth": "6 in",
        },
    )
    rep_fail = report(hot_fail, build(hot_fail), limit_hours=6.0)
    assert any(r.verdict == "differs" for r in rep_fail.rules)
    assert "deficit" in rep_fail.markdown() or "surplus" in rep_fail.markdown()


def test_cut_rect_opening_sill_and_lintel_and_geometry_properties() -> None:
    shape = laid.Shape("test", 9.0 * laid.IN, 4.5 * laid.IN, 2.5 * laid.IN)
    bricks = laid.wall_courses("w", 4, "ifb-k23", "x", 0.0, 27.0 * laid.IN, 0.0, 0.0, shape=shape)
    cut_b = cut_rect_opening(
        bricks,
        (9.0 * laid.IN, -0.1, 3.5 * laid.IN),
        (13.5 * laid.IN, 5.0 * laid.IN, 6.5 * laid.IN),
        "x",
        "ifb-k23",
    )
    assert any(b.cut for b in cut_b)
    # Double-row ports when wide enough or dense ports (> 3 burners across narrow front)
    two_row = _variant(
        "pnw-hybrid-crossdraft",
        **{
            "ports.burner_count": 10,
            "ports.port_width": "3 in",
        },
    )
    g2 = CrossdraftGeometry.of(two_row)
    zs = {round(z, 4) for _, z in g2.port_centres}
    assert len(zs) == 5


def test_crossdraft_heat_venturi_and_error_branches() -> None:
    # Venturi natural-gas fixed model (no firing_rate or rating_each)
    v_nat = _variant(
        "olsen-crossdraft-36",
        **{
            "burners.model": "GACO MR750",
            "burners.firing_rate": None,
            "burners.rating_each": None,
            "burners.fuel": "natural-gas",
        },
    )
    assert heat.design_input(v_nat) > 0
    # Venturi propane with firing_rate exercises pressure_for branch
    v_prop = _variant(
        "bowen-mountain",
        **{
            "burners.model": "Ransome B3",
            "burners.fuel": "propane",
            "burners.rating_each": None,
            "burners.firing_rate": "8000 Btu/ft**3/hr",
        },
    )
    assert heat.flame(v_prop).gross > 0
    # Natural-gas venturi with firing_rate within limit vs over low-pressure limit
    v_ng_ok = _variant(
        "olsen-crossdraft-36",
        **{
            "burners.model": "GACO MR750",
            "burners.fuel": "natural-gas",
            "burners.rating_each": None,
            "burners.firing_rate": "6000 Btu/ft**3/hr",
        },
    )
    assert heat.flame(v_ng_ok).gross > 0
    v_ng_over = _variant(
        "olsen-crossdraft-36",
        **{
            "burners.model": "GACO MR750",
            "burners.fuel": "natural-gas",
            "burners.rating_each": None,
            "burners.firing_rate": "25000 Btu/ft**3/hr",
        },
    )
    with pytest.raises(ValueError, match="low-pressure limit"):
        heat.flame(v_ng_over)
    with pytest.raises(ValueError, match="no fuel"):
        heat.flame(_variant("bowen-mountain", **{"burners.fuel": "wood"}))
    with pytest.raises(ValueError, match="single natural-gas rating only"):
        heat.design_input(
            _variant(
                "bowen-mountain",
                **{
                    "burners.model": "Ransome B3",
                    "burners.fuel": "propane",
                    "burners.rating_each": None,
                    "burners.firing_rate": None,
                },
            )
        )
    with pytest.raises(ValueError, match="burners must supply"):
        heat.design_input(
            _variant(
                "bowen-mountain",
                **{"burners.model": None, "burners.rating_each": None, "burners.firing_rate": None},
            )
        )


@pytest.mark.parametrize(
    ("stem", "overrides", "match"),
    [
        ("bowen-mountain", {"brick.length": "0 in"}, "brick module"),
        ("bowen-mountain", {"chamber.width": "0 in"}, "chamber width"),
        (
            "bowen-mountain",
            {"chamber.backup": "4.5 in", "chamber.backup_material": None},
            "chamber.backup_material",
        ),
        ("bowen-mountain", {"arch.spans": "diagonal"}, "arch.spans"),
        ("bowen-mountain", {"arch.rise": "40 in"}, "arch rise"),
        ("bowen-mountain", {"arch.rings": 3}, "arch.rings"),
        (
            "bowen-mountain",
            {"arch.backup": "2 in", "arch.backup_material": None},
            "arch.backup_material",
        ),
        ("bowen-mountain", {"firebox.pit_depth": "-1 in"}, "cannot be negative"),
        ("bowen-mountain", {"firebox.depth": "58 in"}, "no ware chamber length"),
        (
            "bowen-mountain",
            {"firebox.bagwall_height": "5 in", "firebox.bagwall_thickness": "0 in"},
            "bagwall_thickness",
        ),
        ("bowen-mountain", {"floor.thickness": "0 in"}, "floor.thickness"),
        (
            "bowen-mountain",
            {"floor.backup": "2 in", "floor.backup_material": None},
            "floor.backup_material",
        ),
        ("bowen-mountain", {"door.side": "top"}, "door.side"),
        ("bowen-mountain", {"door.width": "0 in"}, "door dimensions"),
        ("bowen-mountain", {"door.width": "60 in"}, "wider than its wall"),
        ("bowen-mountain", {"door.from_front": "5 in"}, "runs off"),
        ("bowen-mountain", {"door.height": "36 in"}, "exceeds arch intrados"),
        ("pnw-hybrid-crossdraft", {"door.height": "46 in"}, "exceeds springing"),
        ("bowen-mountain", {"ports.burner_count": 0}, "at least 1 burner"),
        ("bowen-mountain", {"ports.in_door": 1}, "door.side='front'"),
        (
            "pnw-hybrid-crossdraft",
            {"ports.in_door": 0, "ports.port_z": "2 in"},
            "inside a front door",
        ),
        ("bowen-mountain", {"ports.port_z": "-20 in"}, "below firebox pit floor"),
        ("bowen-mountain", {"exits.count": 0}, "exits must have"),
        ("bowen-mountain", {"exits.width": "12 in"}, "don't fit"),
        ("bowen-mountain", {"exits.height": "20 in"}, "springing height"),
        ("bowen-mountain", {"chimney.width": "0 in"}, "chimney dimensions"),
        ("bowen-mountain", {"chimney.box_height": "2 in"}, "must clear exit flues"),
        ("bowen-mountain", {"setting.width": "50 in"}, "does not fit"),
    ],
)
def test_crossdraft_geometry_validation_errors(
    stem: str, overrides: dict[str, Any], match: str
) -> None:
    kiln = _variant(stem, **overrides)
    with pytest.raises(ValueError, match=match):
        CrossdraftGeometry.of(kiln)


def test_single_row_and_printed_fields_checks() -> None:
    # Exercise None branches when printed dimensions are omitted
    kiln = _variant(
        "bowen-mountain",
        **{
            "printed.volume": None,
            "printed.outside_width": None,
            "printed.outside_depth": None,
            "printed.exit_area": None,
            "printed.chimney_section": None,
            "printed.gas_input": None,
        },
    )
    rep = report(kiln, build(kiln))
    assert rep.checks == ()
    assert si(kiln.brick.length.quantity("[length]"), "in") == 9.0
