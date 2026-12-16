"""Tests for Design 3 brick-by-brick box and car electric kilns."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from kilndesigner.resolved import box_electric_heat as heat
from kilndesigner.resolved.box_electric import BoxElectricGeometry, BoxElectricKiln, build
from kilndesigner.resolved.box_electric_drawing import draw
from kilndesigner.resolved.box_electric_report import BoxElectricReport, heat_chart, report
from kilndesigner.resolved.build import build_kiln, kind_of, load
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.solid import overlaps, pieces

ROOT = Path(__file__).parents[3]
MODELS = ("example-electric-front-loader", "electric-car-45")


def _load_dict(stem: str) -> dict[str, Any]:
    path = ROOT / "examples" / "resolved" / f"{stem}.yaml"
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["schema_version"] = data.pop("schema")
    return data


def _variant(stem: str, **updates: Any) -> BoxElectricKiln:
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
        elif isinstance(val, (dict, list)):
            target[key] = val
        else:
            target[key] = {"value": val, "choice": "test override"}
    return BoxElectricKiln.model_validate(data)


@pytest.mark.parametrize("stem", MODELS)
def test_box_electric_models_build_fire_and_render(stem: str, tmp_path: Path) -> None:
    kiln = load(ROOT / "examples" / "resolved" / f"{stem}.yaml")
    assert isinstance(kiln, BoxElectricKiln)
    solid = build(kiln)
    assert len(solid.parts) > 100
    assert overlaps(solid) == []
    masonry = [p.solid for p in solid.parts if p.kind != "steel"]
    assert len(pieces(masonry)) == 1
    assert len(pieces([p.solid for p in solid.parts])) == 1

    fig = draw(kiln, solid)
    try:
        assert label_clashes(fig) == []
        assert geometry_label_clashes(fig) == []
    finally:
        fig.clear()

    rep = report(kiln, solid)
    assert isinstance(rep, BoxElectricReport)
    assert rep.firing.reached, f"{stem} failed to reach target cone"
    assert rep.empty.reached
    assert rep.design.surface_load_w_in2 <= 17.5
    assert 2.0 <= rep.design.pitch_ratio <= 4.0
    assert kind_of(kiln).surface_load is not None
    assert kind_of(kiln).surface_load(kiln) == pytest.approx(rep.design.surface_load_w_in2)  # type: ignore[misc]
    assert kiln.name in rep.markdown()
    assert rep.to_dict()["firing"]["reached"] is True

    hc = heat_chart(kiln, rep)
    hc.clear()
    built_rep, files = build_kiln(ROOT / "examples" / "resolved" / f"{stem}.yaml", tmp_path)
    assert built_rep.firing.reached
    assert len(files) >= 6


def test_box_electric_variants_no_backups_peeps_and_printed_checks() -> None:
    bare_peeps = _variant(
        "example-electric-front-loader",
        **{
            "chamber.backup": "0 in",
            "chamber.backup_material": None,
            "roof.backup": "0 in",
            "roof.backup_material": None,
            "floor.backup": "0 in",
            "floor.backup_material": None,
            "door.backup": "0 in",
            "door.backup_material": None,
            "peeps": {
                "count": {"value": 2, "choice": "test"},
                "diameter": {"value": "1 in", "choice": "test"},
            },
            "elements.power": "3000 W",
            "printed.volume": "7.03 ft**3",
            "printed.outside_width": "31.5 in",
            "printed.outside_depth": "31.5 in",
            "printed.power": "3000 W",
            "printed.breaker": {"value": 20, "choice": "test"},
        },
    )
    solid = build(bare_peeps)
    assert overlaps(solid) == []
    backed = load(ROOT / "examples" / "resolved" / "example-electric-front-loader.yaml")
    assert isinstance(backed, BoxElectricKiln)
    rating = backed.rating.temperature.kelvin()
    assert heat.wall_cold_face(bare_peeps, rating) > heat.wall_cold_face(backed, rating)
    rep = report(bare_peeps, solid, limit_hours=4.0)
    assert len(rep.checks) == 5
    assert any(r.verdict == "differs" for r in rep.rules)

    # Peephole variant with door backup + header wall + backup=0 with backup_material non-None
    peeps_bak = _variant(
        "example-electric-front-loader",
        **{
            "chamber.wall": "9 in",
            "chamber.backup": "0 in",
            "roof.backup": "0 in",
            "floor.backup": "0 in",
            "peeps": {
                "count": {"value": 1, "choice": "test"},
                "diameter": {"value": "1 in", "choice": "test"},
            },
            "chamber.material": "building-brick-common",
        },
    )
    rep_bak = report(peeps_bak, build(peeps_bak), limit_hours=2.0)
    assert any(r.verdict == "differs" for r in rep_bak.rules)


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"brick.length": "0 in"}, "brick module"),
        ({"chamber.width": "0 in"}, "chamber sizes"),
        ({"chamber.backup": "1 in", "chamber.backup_material": None}, "chamber.backup_material"),
        ({"roof.thickness": "0 in"}, "roof.thickness"),
        ({"roof.backup": "1 in", "roof.backup_material": None}, "roof.backup_material"),
        ({"floor.thickness": "0 in"}, "floor.thickness"),
        ({"floor.backup": "1 in", "floor.backup_material": None}, "floor.backup_material"),
        ({"door.width": "40 in"}, "fit chamber opening"),
        ({"door.backup": "1 in", "door.backup_material": None}, "door.backup_material"),
        ({"elements.phase": 2}, "phase must be 1 or 3"),
        ({"elements.count": 5}, "positive multiple"),
        ({"elements.phase": 3, "elements.count": 4, "elements.in_series": 2}, "divisible by 3"),
        ({"elements.heated_walls": [{"value": "top", "choice": "bad"}]}, "heated_walls"),
        (
            {
                "peeps": {
                    "count": {"value": 1, "choice": "test"},
                    "diameter": {"value": "0 in", "choice": "test"},
                }
            },
            "peeps.diameter",
        ),
    ],
)
def test_box_electric_validation_errors(overrides: dict[str, Any], match: str) -> None:
    kiln = _variant("example-electric-front-loader", **overrides)
    with pytest.raises(ValueError, match=match):
        BoxElectricGeometry.of(kiln)


def test_box_electric_wire_too_short_for_groove_raises() -> None:
    short_wire = _variant(
        "example-electric-front-loader",
        **{
            "elements.wire_gauge": 18,
            "elements.voltage": "120 V",
            "elements.power": "30000 W",
            "elements.count": 3,
            "elements.in_series": 1,
        },
    )
    with pytest.raises(ValueError, match="shorter than its groove run"):
        heat.design_elements(short_wire)
