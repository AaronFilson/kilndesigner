from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from matplotlib.figure import Figure

from kilndesigner import library
from kilndesigner.resolved import downdraft_fuel_heat, downdraft_fuel_report
from kilndesigner.resolved.build import geometry, kind_of, load, solid
from kilndesigner.resolved.downdraft_fuel import (
    DowndraftFuelGeometry,
    DowndraftFuelKiln,
    build,
)
from kilndesigner.resolved.drawing import geometry_label_clashes, label_clashes
from kilndesigner.resolved.solid import overlaps, pieces

EXAMPLES = Path(__file__).resolve().parents[3] / "examples" / "resolved"
BLAKEBROUGH = EXAMPLES / "blakebrough-tasmania.yaml"
KATO = EXAMPLES / "kato-coal.yaml"
OLSEN_OIL = EXAMPLES / "olsen-oil-drip.yaml"


def _variant(base: Path, **changes: Any) -> DowndraftFuelKiln:
    raw = load(base).model_dump()
    for path_key, val in changes.items():
        cur: dict[str, Any] = raw
        parts = path_key.split("__")
        for seg in parts[:-1]:
            cur = cur[seg]
        cur[parts[-1]] = (
            {"value": val, "choice": "variant"} if isinstance(val, (str, int, float)) else val
        )
    return DowndraftFuelKiln.model_validate(raw)


def test_wave4_downdraft_fuel_kilns_and_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    """Blakebrough (gas), Kato (coal), & Olsen (oil-drip) downdrafts pass end-to-end."""
    for path in (BLAKEBROUGH, KATO, OLSEN_OIL):
        kiln = load(path)
        assert isinstance(kiln, DowndraftFuelKiln)
        kind = kind_of(kiln)
        g = geometry(kiln)
        assert isinstance(g, DowndraftFuelGeometry)
        built = build(kiln)
        if path in (BLAKEBROUGH, OLSEN_OIL):
            assert overlaps(built) == []
            masonry = [p.solid for p in built.parts if p.kind not in ("burner", "steel", "damper")]
            assert len(pieces(masonry)) == 1
        else:
            assert len(built.parts) == len(solid(kiln).parts)

        rep = kind.report(kiln, built)
        assert isinstance(rep, downdraft_fuel_report.DowndraftFuelReport)
        assert rep.firing.reached is True
        assert rep.empty.reached is True
        assert rep.loss.total > 0.0
        assert kind.draft is not None
        assert kind.draft(kiln, kiln.rating.temperature.kelvin()) > (
            -3.0 if path is BLAKEBROUGH else -1e-3
        )

        data = rep.to_dict()
        assert data["name"] == kiln.name
        assert data["firing"]["reached"] is True
        assert kiln.name in rep.markdown()

        fig = kind.sheet(kiln, built)
        try:
            assert isinstance(fig, Figure)
            assert label_clashes(fig) == []
            assert geometry_label_clashes(fig) == []
        finally:
            fig.clear()
        hc = kind.heat_chart(kiln, rep)
        hc.clear()

    # Variant exercising printed=None, no-door gas path, and differs rule branches
    no_pr = _variant(
        BLAKEBROUGH,
        door=None,
        printed__chamber_width=None,
        printed__chamber_length=None,
        printed__crown_height=None,
        printed__chimney_height=None,
        printed__exit_count=None,
        firing_system__input_each="50000 BTU/h",
    )
    rep_np = downdraft_fuel_report.report(no_pr, build(no_pr))
    assert rep_np.checks == ()
    assert any(r.verdict == "differs" for r in rep_np.rules)

    # Unsupported gas fuel & missing input_each guards
    bad_fuel = _variant(BLAKEBROUGH, firing_system__fuel="kerosene")
    with pytest.raises(ValueError, match="unsupported gas fuel"):
        downdraft_fuel_heat.fuel_model(bad_fuel)
    no_input = _variant(BLAKEBROUGH, firing_system__input_each=None)
    with pytest.raises(ValueError, match="input_each burner rating"):
        downdraft_fuel_heat.flame(no_input)

    # Missing sourced specific_heat guard (floor + bagwall)
    k_kiln = load(KATO)
    assert isinstance(k_kiln, DowndraftFuelKiln)
    fl_mat = library.material(k_kiln.chamber.floor_material.text())
    fb_mat = library.material(k_kiln.firing_system.material.text())

    def _no_fl_heat(_id: str) -> library.Material:
        return fl_mat.model_copy(update={"specific_heat": None})

    monkeypatch.setattr(library, "material", _no_fl_heat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        downdraft_fuel_heat.inside(k_kiln)

    def _no_bag_heat(mid: str) -> library.Material:
        m = fl_mat if mid == fl_mat.id else fb_mat
        if mid == fb_mat.id:
            return m.model_copy(update={"specific_heat": None})
        return m

    monkeypatch.setattr(library, "material", _no_bag_heat)
    with pytest.raises(ValueError, match="no sourced specific heat"):
        downdraft_fuel_heat.inside(k_kiln)
    monkeypatch.undo()

    # Geometry refusal guards
    for patch in (
        {"brick__length": "0 in"},
        {"chamber__width": "0 in"},
        {"chamber__roof_shape": "circular", "chamber__roof_rise": "0 in"},
        {"firing_system__count": 0},
        {"exits__hole_width": "0 in"},
        {"exits__rows_x": 1, "exits__rows_y": 1},
        {"chimney__height": "0 in"},
        {"setting__tiers": 0},
    ):
        with pytest.raises(ValueError, match=r".+"):
            DowndraftFuelGeometry.of(_variant(KATO, **patch))
