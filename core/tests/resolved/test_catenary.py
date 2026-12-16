"""Tests for Design 3 brick-by-brick catenary gas kilns."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from kilndesigner.catenary import CatenaryCurve
from kilndesigner.resolved import catenary_heat as heat
from kilndesigner.resolved import laid
from kilndesigner.resolved.build import build_kiln, load
from kilndesigner.resolved.catenary import (
    CatenaryGeometry,
    CatenaryKiln,
    build,
    cut_rect_opening,
    inside_half_width,
)
from kilndesigner.resolved.catenary_drawing import draw
from kilndesigner.resolved.catenary_report import CatenaryReport, heat_chart, report
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.solid import overlaps, pieces

ROOT = Path(__file__).parents[3]
DESIGN = ROOT / "examples" / "resolved" / "example-catenary-gas-kiln.yaml"


def _load_dict() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(DESIGN.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    return data


def _variant(**updates: Any) -> CatenaryKiln:
    data = _load_dict()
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
    return CatenaryKiln.model_validate(data)


def test_catenary_example_builds_fires_and_renders_cleanly(tmp_path: Path) -> None:
    kiln = load(DESIGN)
    assert isinstance(kiln, CatenaryKiln)
    solid = build(kiln)
    assert len(solid.parts) > 300
    assert overlaps(solid) == []
    masonry = [p.solid for p in solid.parts if p.kind != "damper"]
    assert len(pieces(masonry)) == 1
    assert len(pieces([p.solid for p in solid.parts])) == 1

    fig = draw(kiln, solid)
    try:
        assert label_clashes(fig) == []
        assert geometry_label_clashes(fig) == []
    finally:
        fig.clear()

    rep = report(kiln, solid)
    assert isinstance(rep, CatenaryReport)
    assert rep.firing.reached
    assert rep.empty.reached
    assert rep.path.gas > rep.path.air > 0
    assert rep.path.surplus > 0
    assert kiln.name in rep.markdown()
    assert rep.to_dict()["firing"]["reached"] is True

    hc = heat_chart(kiln, rep)
    hc.clear()
    built_rep, files = build_kiln(DESIGN, tmp_path)
    assert built_rep.firing.reached
    assert len(files) >= 6


def test_catenary_helpers_and_solid_variants() -> None:
    curve = CatenaryCurve(1.0, 1.2)
    assert inside_half_width(curve, 0.0) == pytest.approx(0.5)
    assert inside_half_width(curve, 1.2) == 0.0

    # Two-ring bare vault, no backups, ports in front end wall, no collection box
    bare_ports_wall = _variant(
        **{
            "arch.rings": 2,
            "arch.backup": "0 in",
            "arch.backup_material": None,
            "end_walls.backup": "0 in",
            "end_walls.backup_material": None,
            "floor.backup": "0 in",
            "floor.backup_material": None,
            "door.thickness": "4.5 in",
            "door.width": "13.5 in",
            "door.height": "25 in",
            "ports.in_door": 0,
            "ports.burner_count": 3,
            "ports.port_z": "1.5 in",
            "ports.port_height": "2 in",
            "ports.port_spacing": None,
            "chimney.box_depth": "0 in",
            "setting.width": "24 in",
            "setting.height": "31 in",
            "shell.overcoat_emissivity": 0.85,
        }
    )
    solid = build(bare_ports_wall)
    assert overlaps(solid) == []
    rating = bare_ports_wall.rating.temperature.kelvin()
    backed = load(DESIGN)
    assert isinstance(backed, CatenaryKiln)
    assert heat.arch_cold_face(bare_ports_wall, rating) > heat.arch_cold_face(backed, rating)
    gp = heat.gas_path(bare_ports_wall, rating)
    assert gp.convection > 0
    rep_bare = report(bare_ports_wall, solid, limit_hours=4.0)
    assert rep_bare.loss.parts["catenary arch"].interfaces == ()

    # Printed checks populated + brick limit failure + deficit draft
    printed_fail = _variant(
        **{
            "arch.material": "building-brick-common",
            "burners.rating_each": "40000 Btu/hr",
            "chimney.height": "3 ft",
            "chimney.width": "5 in",
            "chimney.depth": "5 in",
            "printed.volume": "25 ft**3",
            "printed.outside_width": "53 in",
            "printed.outside_depth": "54 in",
            "printed.exit_area": "18 in**2",
            "printed.chimney_section": "25 in**2",
            "printed.gas_input": "80000 Btu/hr",
        }
    )
    rep_fail = report(printed_fail, build(printed_fail), limit_hours=6.0)
    assert len(rep_fail.checks) == 6
    assert any(r.verdict == "differs" for r in rep_fail.rules)
    assert "deficit" in rep_fail.markdown() or "surplus" in rep_fail.markdown()

    # Exercise sill & lintel split inside _cut_rect_opening
    shape = laid.Shape("test", 9.0 * laid.IN, 4.5 * laid.IN, 2.5 * laid.IN)
    bricks = laid.wall_courses(
        "w", 4, "ifb-jm26", "x", -9.0 * laid.IN, 9.0 * laid.IN, 0.0, 0.0, shape=shape
    )
    cut_b = cut_rect_opening(
        bricks,
        (-3.0 * laid.IN, -0.1, 3.5 * laid.IN),
        (3.0 * laid.IN, 5.0 * laid.IN, 6.5 * laid.IN),
        "ifb-jm26",
    )
    assert any(b.cut for b in cut_b)


def test_catenary_heat_venturi_and_error_branches() -> None:
    ng_fixed = _variant(
        **{
            "burners.model": "GACO MR750",
            "burners.fuel": "natural-gas",
            "burners.rating_each": None,
            "burners.firing_rate": None,
        }
    )
    assert heat.design_input(ng_fixed) > 0
    prop_rate = _variant(
        **{
            "burners.model": "Ransome B3",
            "burners.fuel": "propane",
            "burners.rating_each": None,
            "burners.firing_rate": "9500 Btu/ft**3/hr",
        }
    )
    assert heat.flame(prop_rate).gross > 0
    ng_rate = _variant(
        **{
            "burners.model": "GACO MR750",
            "burners.fuel": "natural-gas",
            "burners.rating_each": None,
            "burners.firing_rate": "5000 Btu/ft**3/hr",
        }
    )
    assert heat.flame(ng_rate).gross > 0
    ng_over = _variant(
        **{
            "burners.model": "GACO MR750",
            "burners.fuel": "natural-gas",
            "burners.rating_each": None,
            "burners.firing_rate": "25000 Btu/ft**3/hr",
        }
    )
    with pytest.raises(ValueError, match="low-pressure limit"):
        heat.flame(ng_over)
    with pytest.raises(ValueError, match="no fuel"):
        heat.flame(_variant(**{"burners.fuel": "wood"}))
    with pytest.raises(ValueError, match="single natural-gas rating only"):
        heat.design_input(
            _variant(
                **{
                    "burners.model": "Ransome B3",
                    "burners.rating_each": None,
                    "burners.firing_rate": None,
                }
            )
        )
    with pytest.raises(ValueError, match="burners must supply"):
        heat.design_input(
            _variant(
                **{"burners.model": None, "burners.rating_each": None, "burners.firing_rate": None}
            )
        )


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"brick.length": "0 in"}, "brick module"),
        ({"chamber.width": "0 in"}, "chamber width"),
        ({"arch.rings": 3}, "arch.rings"),
        ({"arch.backup": "2 in", "arch.backup_material": None}, "arch.backup_material"),
        ({"end_walls.thickness": "0 in"}, "end_walls.thickness"),
        (
            {"end_walls.backup": "2 in", "end_walls.backup_material": None},
            "end_walls.backup_material",
        ),
        ({"floor.thickness": "0 in"}, "floor.thickness"),
        ({"floor.backup": "2 in", "floor.backup_material": None}, "floor.backup_material"),
        ({"door.width": "0 in"}, "door dimensions"),
        ({"door.height": "48 in"}, "below inside crown"),
        ({"door.width": "38 in", "door.height": "36 in"}, "exceeds catenary half-width"),
        ({"ports.burner_count": 0}, "burner_count >= 1"),
        ({"ports.port_z": "29 in"}, "above door height"),
        ({"ports.port_spacing": "21 in"}, "exceeds door width"),
        ({"ports.in_door": 0, "ports.port_z": "47 in"}, "above catenary crown"),
        ({"exits.count": 0}, "exits must have"),
        ({"exits.height": "48 in"}, "above catenary crown"),
        ({"exits.width": "22 in"}, "back wall width"),
        ({"chimney.width": "0 in"}, "chimney dimensions"),
        ({"chimney.box_height": "1 in"}, "must clear exit flues"),
        ({"setting.depth": "40 in"}, "depth/height"),
        ({"setting.width": "38 in", "setting.height": "36 in"}, "collide with upper catenary"),
    ],
)
def test_catenary_geometry_validation_errors(overrides: dict[str, Any], match: str) -> None:
    kiln = _variant(**overrides)
    with pytest.raises(ValueError, match=match):
        CatenaryGeometry.of(kiln)
